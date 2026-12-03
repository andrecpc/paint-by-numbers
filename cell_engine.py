"""Region-first cleanup. ID geometry and display ink are separate data layers."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).parent/'.deps'))
import hashlib
import json
import time
import numpy as np
import networkx as nx
from PIL import Image,ImageDraw,ImageFont
from scipy import ndimage as ndi
from skimage import color,segmentation,graph,measure
from build_cells_v1 import merge_color,weight_color
from repo_paths import repo_rel

def palette_kmeans(means,weights,k):
    """Several starts and balanced weights retain bright, less frequent accents."""
    weights=weights**.8;k=min(k,len(means));best=None
    for seed in range(6):
        rng=np.random.default_rng(13+seed)
        centers=[means[np.argmax(weights)]]
        for _ in range(1,k):
            d=np.min(np.sum((means[:,None]-np.array(centers)[None])**2,axis=2),axis=1)
            p=weights*d
            if p.sum()<1e-10: break
            centers.append(means[rng.choice(len(means),p=p/p.sum())])
        centers=np.array(centers)
        for _ in range(50):
            d=np.sum((means[:,None]-centers[None])**2,axis=2);ids=np.argmin(d,axis=1)
            updated=centers.copy()
            for i in range(len(centers)):
                use=ids==i
                if use.any(): updated[i]=np.average(means[use],axis=0,weights=weights[use])
            change=np.max(np.abs(updated-centers));centers=updated
            if change<.01: break
        d=np.sum((means[:,None]-centers[None])**2,axis=2);ids=np.argmin(d,axis=1)
        error=float(np.sum(weights*d[np.arange(len(means)),ids]))
        if best is None or error<best[0]: best=(error,centers,ids)
    return best[1:]

def protected_region_ids(labels,protected,ink,areas,radii):
    overlap=np.bincount(labels[protected & ~ink],minlength=int(labels.max())+1)
    threshold=np.maximum(5,np.minimum(30,areas*.2))
    # Protection must not keep unclickable AA slivers or fully covered fragments.
    return set(np.flatnonzero((overlap>=threshold)&(areas>=16)&(radii>=1.5)))

def compact(labels):
    return np.unique(labels,return_inverse=True)[1].reshape(labels.shape).astype(np.int32)+1

def detect_stroke_ink(rgb,threshold=42,max_stroke_radius=3.5):
    """Only thin dark strokes are ink. Large black fills stay normal color cells."""
    dark=rgb.max(axis=2)<threshold
    if not dark.any() or dark.all():
        return np.zeros(dark.shape,dtype=bool)
    dist=ndi.distance_transform_edt(dark)
    thick=dist>max_stroke_radius
    components, _=ndi.label(dark)
    areas=np.bincount(components.ravel());areas[0]=0
    # Anything bigger than a stroke fragment is a fill (e.g. black water).
    max_ink_area=max(500,int(dark.size*.0015))
    large=areas[components]>max_ink_area
    ink=dark & ~thick & ~large
    parts,_=ndi.label(ink);counts=np.bincount(parts.ravel())
    ink&=counts[parts]>=3
    return ink

def detect_outline_ink(rgb,threshold=48,max_chroma=28):
    """All near-neutral black pixels are contours.

    Contract for outline-ink sources: pure black is reserved for outlines only;
    filled regions stay clearly lighter/more colorful than #000000.
    """
    mx=rgb.max(axis=2).astype(np.int16)
    mn=rgb.min(axis=2).astype(np.int16)
    dark=(mx<threshold)&((mx-mn)<=max_chroma)
    if not dark.any() or dark.all():
        return np.zeros(dark.shape,dtype=bool)
    # Close 1px gaps so programmatic outlines stay continuous barriers.
    ink=ndi.binary_closing(dark,iterations=1)
    parts,_=ndi.label(ink);counts=np.bincount(parts.ravel())
    ink&=counts[parts]>=2
    return ink

def detect_ink(rgb,mode='stroke',threshold=42,max_stroke_radius=3.5):
    mode=(mode or 'stroke').lower()
    if mode=='outline':
        return detect_outline_ink(rgb,threshold=max(threshold,40))
    return detect_stroke_ink(rgb,threshold,max_stroke_radius)

def initial_regions(rgb,ink,args):
    ink_mode=getattr(args,'ink_mode','stroke')
    key=hashlib.sha256(json.dumps([str(args.input.resolve()),args.input.stat().st_mtime_ns,
        args.scale,args.merge_delta,args.ink_threshold,f'ink-{ink_mode}-v1',
        getattr(args,'ink_stroke_radius',3.5),4],sort_keys=True).encode()).hexdigest()[:16]
    cache=args.cache_dir/(key+'.npz')
    if cache.exists():
        return np.load(cache)['labels']
    work_ink=ndi.binary_dilation(ink,iterations=2)
    if work_ink.all(): work_ink=ink
    nearest=ndi.distance_transform_edt(work_ink,return_distances=False,return_indices=True)
    filled=rgb[tuple(nearest)]
    segments=segmentation.felzenszwalb(filled,scale=args.scale,sigma=.7,min_size=32)
    if np.unique(segments).size==1:
        labels=np.ones(ink.shape,dtype=np.int32)
    else:
        lab=color.rgb2lab(filled).astype(np.float32)
        rag=graph.rag_mean_color(lab,segments,mode='distance',connectivity=1)
        merged=graph.merge_hierarchical(segments,rag,thresh=args.merge_delta,rag_copy=False,
            in_place_merge=True,merge_func=merge_color,weight_func=weight_color)
        seeds=measure.label(np.where(ink,0,merged+1),connectivity=1,background=0)
        nearest=ndi.distance_transform_edt(seeds==0,return_distances=False,return_indices=True)
        # Partition under the ink; a black stroke is never another outlined cell.
        labels=compact(seeds[tuple(nearest)])
    cache.parent.mkdir(parents=True,exist_ok=True)
    np.savez_compressed(cache,labels=labels)
    return labels

def smooth_partition(labels,sigma,protected=None):
    """Competing masks: one winner per pixel, without gaps or overlaps."""
    if sigma<=0: return labels
    radius=int(np.ceil(3*sigma))+1
    strength=np.zeros(labels.shape,dtype=np.float32)
    winner=labels.copy();h,w=labels.shape
    for id,box in enumerate(ndi.find_objects(labels),1):
        if box is None: continue
        y0,y1=max(0,box[0].start-radius),min(h,box[0].stop+radius)
        x0,x1=max(0,box[1].start-radius),min(w,box[1].stop+radius)
        mask=(labels[y0:y1,x0:x1]==id).astype(np.float32)
        soft=ndi.gaussian_filter(mask,sigma,mode='nearest')+mask*.015
        best=strength[y0:y1,x0:x1];take=soft>best
        winner[y0:y1,x0:x1][take]=id;best[take]=soft[take]
    # Protected accent cores survive curvature smoothing; their outside edge can
    # still be smoothed. This keeps thin connected embroidery from disappearing.
    if protected is not None:
        winner[protected]=labels[protected]
    # Any bridge severed by smoothing produces separate connected cells.
    return compact(measure.label(winner,background=0,connectivity=1))

def geometry(labels,ink,line_width=2.4):
    # Size tests use the actual rendered stroke, not an approximate binary edge.
    blocked=render_lines(labels,ink,line_width)>=128
    usable=~blocked;n=int(labels.max())
    areas=np.bincount(labels[usable],minlength=n+1)
    distance=ndi.distance_transform_edt(usable)
    radii=np.r_[0,ndi.maximum(distance,labels,index=np.arange(1,n+1))]
    return areas,radii,blocked,distance

def make_rag(labels,lab,ink,protected,line_width=2.4):
    n=int(labels.max());valid=~ndi.binary_dilation(ink,iterations=1)
    counts=np.bincount(labels[valid],minlength=n+1).astype(float)
    sums=np.stack([np.bincount(labels[valid],weights=lab[...,c][valid],minlength=n+1)
                   for c in range(3)],axis=1)
    areas,radii,_,_=geometry(labels,ink,line_width)
    protected_ids=protected_region_ids(labels,protected,ink,areas,radii)
    g=nx.Graph()
    for i in range(1,n+1):
        g.add_node(i,count=counts[i],total=sums[i],mean=sums[i]/max(counts[i],1),
            area=int(areas[i]),radius=float(radii[i]),protected=i in protected_ids,labels=[i])
    encoded=[]
    for a,b in [(labels[:,:-1],labels[:,1:]),(labels[:-1,:],labels[1:,:])]:
        changed=a!=b
        lo=np.minimum(a[changed],b[changed]).astype(np.int64)
        hi=np.maximum(a[changed],b[changed]).astype(np.int64)
        encoded.append(lo*(n+1)+hi)
    keys,lengths=np.unique(np.concatenate(encoded),return_counts=True)
    for key,length in zip(keys,lengths):
        g.add_edge(int(key//(n+1)),int(key%(n+1)),length=int(length))
    return g,areas,radii

def cleanup(labels,lab,ink,protected,min_area,min_radius,max_passes=12,line_width=2.4):
    history=[]
    for step in range(max_passes):
        g,areas,radii=make_rag(labels,lab,ink,protected,line_width)
        candidates=[i for i in g if not g.nodes[i]['protected'] and
                    (areas[i]<min_area or radii[i]<min_radius)]
        if not candidates: break
        frozen=set();merged_count=0
        for src in sorted(candidates,key=lambda i:areas[i]):
            if src not in g or src in frozen: continue
            neighbors=list(g.neighbors(src))
            if not neighbors: continue
            s=g.nodes[src];perimeter=sum(g[src][j]['length'] for j in neighbors)
            def cost(j):
                t=g.nodes[j]
                delta=np.linalg.norm(s['mean']-t['mean']) if s['count'] and t['count'] else 0
                return delta+18*(1-g[src][j]['length']/max(1,perimeter))
            dst=min(neighbors,key=cost);t=g.nodes[dst]
            t['count']+=s['count'];t['total']+=s['total'];t['mean']=t['total']/max(1,t['count'])
            t['labels']+=s['labels'];t['area']+=s['area']
            for neighbor in neighbors:
                if neighbor==dst: continue
                length=g[src][neighbor]['length']
                if g.has_edge(dst,neighbor): g[dst][neighbor]['length']+=length
                else: g.add_edge(dst,neighbor,length=length)
            g.remove_node(src);frozen.add(dst);merged_count+=1
        if not merged_count: break
        lookup=np.zeros(int(labels.max())+1,dtype=np.int32)
        for i,node in enumerate(g,1): lookup[g.nodes[node]['labels']]=i
        labels=lookup[labels]
        history.append({'pass':step+1,'merged':merged_count,'remaining':len(g)})
    return labels,history

def render_lines(labels,ink,line_width,supersample=6,edge_softness=.85,
                 use_source_ink=False,source_ink_strength=.35):
    """Smooth AA strokes from region borders; optionally bake source outline ink."""
    h,w=labels.shape;ss=max(2,int(supersample))
    big=np.repeat(np.repeat(labels,ss,axis=0),ss,axis=1)
    edge=np.zeros(big.shape,dtype=np.float32)
    horiz=big[:,1:]!=big[:,:-1];vert=big[1:,:]!=big[:-1,:]
    edge[:,1:][horiz]=1;edge[:,:-1][horiz]=1;edge[1:,:][vert]=1;edge[:-1,:][vert]=1
    # Blur the ridge so jagged cell edges become rounder strokes.
    soft=ndi.gaussian_filter(edge,max(.5,edge_softness*ss/2),mode='nearest')
    ridge=soft>=.1
    distance=ndi.distance_transform_edt(~ridge)
    half=line_width*ss*.5
    region_alpha=np.clip((half+1.1-distance)/1.8,0,1).astype(np.float32)
    region_alpha=np.asarray(Image.fromarray(np.rint(region_alpha*255).astype(np.uint8)).resize(
        (w,h),Image.Resampling.LANCZOS),dtype=np.float32)/255
    # Extra light blur removes remaining stair-steps on white coloring pages.
    region_alpha=ndi.gaussian_filter(region_alpha,.35)
    alpha=np.clip(region_alpha,0,1)
    # Optional bake of source ink. Outline mode uses full strength so black
    # authoring lines appear on the printable coloring sheet.
    if use_source_ink and ink is not None and ink.any():
        strength=float(np.clip(source_ink_strength,0,1))
        blur=0.55 if strength>=0.9 else 1.2
        ink_field=ndi.gaussian_filter(ink.astype(np.float32),blur)
        if strength>=0.9:
            ink_alpha=np.clip(ink_field/0.45,0,1)*strength
        else:
            ink_alpha=np.clip((ink_field-.25)/.5,0,1)*strength
        alpha=np.maximum(alpha,ink_alpha)
    alpha[[0,-1],:]=np.maximum(alpha[[0,-1],:],.85)
    alpha[:,[0,-1]]=np.maximum(alpha[:,[0,-1]],.85)
    return np.rint(alpha*255).astype(np.uint8)

def merge_same_palette(labels,palette_ids,ink):
    """Remove redundant color boundaries while respecting original ink dividers."""
    n=int(labels.max());lookup=np.r_[-1,palette_ids]
    barrier=ndi.binary_dilation(ink,iterations=1)
    all_pairs=[];free_pairs=[]
    for a,b,ia,ib in [(labels[:,:-1],labels[:,1:],barrier[:,:-1],barrier[:,1:]),
                       (labels[:-1,:],labels[1:,:],barrier[:-1,:],barrier[1:,:])]:
        same=(a!=b)&(lookup[a]==lookup[b])
        encoded=np.minimum(a,b).astype(np.int64)*(n+1)+np.maximum(a,b)
        all_pairs.append(encoded[same]);free_pairs.append(encoded[same & ~ia & ~ib])
    keys,total=np.unique(np.concatenate(all_pairs),return_counts=True)
    fk,fc=np.unique(np.concatenate(free_pairs),return_counts=True);free=dict(zip(fk,fc))
    parent=np.arange(n+1)
    def root(i):
        while parent[i]!=i:
            parent[i]=parent[parent[i]];i=parent[i]
        return i
    for key,length in zip(keys,total):
        open_length=free.get(key,0)
        if open_length>=3 and open_length/length>=.3:
            a,b=root(int(key//(n+1))),root(int(key%(n+1)))
            if a!=b: parent[a]=b
    roots=np.array([root(i) for i in range(1,n+1)])
    unique,new=np.unique(roots,return_inverse=True)
    mapping=np.r_[0,new+1]
    return mapping[labels].astype(np.int32),palette_ids[unique-1],n-len(unique)

def topology_errors(labels,blocked):
    h,w=labels.shape;total=0
    for dy,dx in [(0,1),(1,0),(1,1),(1,-1)]:
        a=(slice(0,h-dy),slice(max(0,-dx),w-max(0,dx)))
        b=(slice(dy,h),slice(max(0,dx),w-max(0,-dx)))
        total+=int(((labels[a]!=labels[b]) & ~blocked[a] & ~blocked[b]).sum())
    return total

def compare_panel(original,flat,bw,baseline,out,box):
    """Side-by-side: source, flat fills (no contours), line sheet."""
    font=ImageFont.truetype('C:/Windows/Fonts/arial.ttf',20)
    panels=[('Source',original)]
    if baseline:
        base=baseline/'color_flat.png'
        if not base.exists(): base=baseline/'color.png'
        panels.append(('Version 1',Image.open(base).convert('RGB')))
    panels.extend([('Coloring without outlines',flat),('Outlines',bw)])
    crops=[(title,img.crop(box)) for title,img in panels];pw,ph=crops[0][1].size
    board=Image.new('RGB',(pw*len(crops),ph+42),'#f2f2f2');d=ImageDraw.Draw(board)
    for i,(title,img) in enumerate(crops):
        d.text((i*pw+10,9),title,font=font,fill='#151515');board.paste(img,(i*pw,42))
    board.save(out/'comparison.png')
    thumbs=[]
    for title,img in panels:
        img=img.copy();img.thumbnail((400,580),Image.Resampling.LANCZOS);thumbs.append((title,img))
    board=Image.new('RGB',(400*len(thumbs),max(im.height for _,im in thumbs)+42),'#f2f2f2');d=ImageDraw.Draw(board)
    for i,(title,img) in enumerate(thumbs):
        d.text((i*400+10,9),title,font=font,fill='#151515');board.paste(img,(i*400,42))
    board.save(out/'overview.png')

def build_v2(args):
    start=time.perf_counter();out=args.out;out.mkdir(parents=True,exist_ok=True)
    original=Image.open(args.input).convert('RGB');rgb=np.asarray(original);h,w=rgb.shape[:2]
    ink_mode=getattr(args,'ink_mode','stroke')
    # stroke: only thin dark strokes are ink (legacy).
    # outline: all near-black authoring lines are ink (Gemini / paint-by-numbers masters).
    ink=detect_ink(rgb,ink_mode,args.ink_threshold,getattr(args,'ink_stroke_radius',3.5))
    Image.fromarray((ink*255).astype(np.uint8)).save(out/'source_ink_mask.png')
    lab=color.rgb2lab(rgb).astype(np.float32);protected=np.zeros((h,w),dtype=bool)
    if args.protect_mask:
        pm=np.asarray(Image.open(args.protect_mask).convert('L'))
        if pm.shape!=(h,w): raise ValueError('Protection mask dimensions differ from input.')
        protected |= pm>127
    for x0,y0,x1,y1 in args.protect_box:
        if not (0<=x0<x1<=w and 0<=y0<y1<=h): raise ValueError('Protection box outside image.')
        protected[y0:y1,x0:x1]=True
    print('Segmenting',args.input.name,w,h,flush=True)
    labels=initial_regions(rgb,ink,args);initial_n=int(labels.max())
    labels=smooth_partition(labels,args.smooth_sigma,protected)
    labels,pre_history=cleanup(labels,lab,ink,protected,24,1.25,line_width=args.line_width)
    labels,history=cleanup(labels,lab,ink,protected,args.min_visible_area,args.min_interior_radius,line_width=args.line_width)
    labels=smooth_partition(labels,args.smooth_sigma*.65,protected)
    labels,final_history=cleanup(labels,lab,ink,protected,args.min_visible_area,args.min_interior_radius,line_width=args.line_width)
    n=int(labels.max());valid=~ndi.binary_dilation(ink,iterations=1)
    counts=np.bincount(labels[valid],minlength=n+1).astype(float)
    means=np.stack([np.bincount(labels[valid],weights=lab[...,c][valid],minlength=n+1)
                    /np.maximum(counts,1) for c in range(3)],axis=1)
    centers,palette_ids=palette_kmeans(means[1:],counts[1:],args.colors)
    palette=np.clip(np.rint(color.lab2rgb(centers[None])[0]*255),0,255).astype(np.uint8)
    labels,palette_ids,palette_merges=merge_same_palette(labels,palette_ids,ink)
    # Final edge polish, then mop up any slivers the polish creates.
    labels=smooth_partition(labels,max(args.smooth_sigma,args.boundary_smooth),protected)
    labels,polish_history=cleanup(labels,lab,ink,protected,args.min_visible_area,args.min_interior_radius,
                                  line_width=args.line_width)
    n=int(labels.max())
    # Re-bind palette ids after polish/cleanup (nearest mean in Lab).
    valid=~ndi.binary_dilation(ink,iterations=1)
    counts=np.bincount(labels[valid],minlength=n+1).astype(float)
    means=np.stack([np.bincount(labels[valid],weights=lab[...,c][valid],minlength=n+1)
                    /np.maximum(counts,1) for c in range(3)],axis=1)
    d=np.sum((means[1:,None]-centers[None])**2,axis=2)
    palette_ids=np.argmin(d,axis=1)
    labels,palette_ids,extra_merges=merge_same_palette(labels,palette_ids,ink)
    palette_merges+=extra_merges;n=int(labels.max())
    color_index=np.r_[0,palette_ids];flat=palette[color_index[labels]]
    line_rgb=np.array(args.line_rgb,dtype=np.float32)
    # Native alpha for hit-testing / topology; hi-res composite for smooth visible strokes.
    use_source_ink=bool(getattr(args,'use_source_ink',False)) or ink_mode=='outline'
    source_ink_strength=1.0 if ink_mode=='outline' else float(getattr(args,'source_ink_strength',0.35))
    if ink_mode=='outline':
        # Outline masters: black authoring lines must print as pure black contours.
        line_rgb=np.array([0,0,0],dtype=np.float32)
    alpha=render_lines(labels,ink,args.line_width,edge_softness=args.line_softness,
                       use_source_ink=use_source_ink,source_ink_strength=source_ink_strength)
    display_scale=2
    labels_hi=np.repeat(np.repeat(labels,display_scale,axis=0),display_scale,axis=1)
    flat_hi=np.repeat(np.repeat(flat,display_scale,axis=0),display_scale,axis=1)
    ink_hi=np.repeat(np.repeat(ink,display_scale,axis=0),display_scale,axis=1)
    alpha_hi=render_lines(labels_hi,ink_hi,args.line_width*display_scale,
                          supersample=3,edge_softness=args.line_softness,
                          use_source_ink=use_source_ink,source_ink_strength=source_ink_strength)
    a_hi=alpha_hi[...,None].astype(np.float32)/255
    lined_hi=np.rint(flat_hi*(1-a_hi)+line_rgb*a_hi).astype(np.uint8)
    bw_hi=np.rint(255*(1-a_hi)+line_rgb*a_hi).astype(np.uint8)
    flat_img=Image.fromarray(flat)
    lined=Image.fromarray(lined_hi).resize((w,h),Image.Resampling.LANCZOS)
    bw=Image.fromarray(bw_hi).resize((w,h),Image.Resampling.LANCZOS)
    alpha_view=np.asarray(Image.fromarray(alpha_hi).resize((w,h),Image.Resampling.LANCZOS))
    id_rgb=np.stack([labels&255,(labels>>8)&255,(labels>>16)&255],axis=-1).astype(np.uint8)
    Image.fromarray(id_rgb).save(out/'cell_ids.png');np.save(out/'cell_ids.npy',labels.astype(np.uint32))
    # color.png = flat fills only; color_lined.png keeps optional preview with contours.
    flat_img.save(out/'color.png');flat_img.save(out/'color_flat.png')
    lined.save(out/'color_lined.png');bw.save(out/'coloring.png')
    overlay=np.empty((h,w,4),dtype=np.uint8);overlay[...,:3]=np.rint(line_rgb).astype(np.uint8)
    overlay[...,3]=alpha_view
    Image.fromarray(overlay).save(out/'lines.png')
    Image.fromarray(alpha_view).save(out/'line_alpha.png',optimize=True)
    areas,radii,blocked,distance=geometry(labels,ink,args.line_width)
    Image.fromarray((blocked*255).astype(np.uint8)).save(out/'line_mask.png')
    errors=topology_errors(labels,blocked);actual_errors=topology_errors(labels,alpha>=128)
    positions=ndi.maximum_position(distance,labels,index=np.arange(1,n+1))
    protected_ids=protected_region_ids(labels,protected,ink,areas,radii)
    region_areas=np.bincount(labels.ravel(),minlength=n+1);regions=[]
    for i,box in enumerate(ndi.find_objects(labels),1):
        y,x=positions[i-1]
        regions.append({'id':i,'paletteIndex':int(palette_ids[i-1]),'area':int(region_areas[i]),
            'visibleArea':int(areas[i]),'maxInteriorRadius':round(float(radii[i]),2),
            'anchor':[int(x),int(y)],'protected':i in protected_ids,
            'bbox':[box[1].start,box[0].start,box[1].stop,box[0].stop]})
    small=(areas[1:]<args.min_visible_area)|(radii[1:]<args.min_interior_radius)
    unprotected_small=[i+1 for i,bad in enumerate(small) if bad and i+1 not in protected_ids]
    stats={'version':2,'input':repo_rel(args.input),'width':w,'height':h,'cells':n,
        'paletteColors':len(palette),'initialCells':initial_n,
        'samePaletteMerges':palette_merges,
        'minVisibleArea':args.min_visible_area,'minInteriorRadius':args.min_interior_radius,
        'cellsWithInteriorRadiusBelow3px':int((radii[1:]<3).sum()),
        'belowSizeThreshold':int(small.sum()),'unprotectedBelowSizeThreshold':len(unprotected_small),
        'protectedCells':len(protected_ids),'invisibleCells':int((areas[1:]==0).sum()),
        'protectionMask':repo_rel(args.protect_mask) if args.protect_mask else None,
        'inkMode':ink_mode,
        'inkThreshold':args.ink_threshold,
        'inkStrokeRadius':float(getattr(args,'ink_stroke_radius',3.5)),
        'sourceInkStrength':source_ink_strength,
        'lineWidth':float(args.line_width),
        'lineRgb':[int(x) for x in line_rgb],'lineSoftness':args.line_softness,
        'boundarySmooth':args.boundary_smooth,
        'unprotectedCrossIdAdjacencies':errors,'visibleLineCoverageErrors':actual_errors,
        'cleanupPasses':pre_history+history+final_history+polish_history,
        'seconds':round(time.perf_counter()-start,2),
        'limitations':['ID map covers the image under ink; merged regions may share decorative strokes.',
            ('Near-black pixels are treated as outlines only.' if ink_mode=='outline'
             else 'Original near-black solid shadows remain fill cells unless thin strokes.'),
            'No semantic face or text recognition.',
            'ID data needs lossless storage and nearest-neighbor sampling.']}
    (out/'regions.json').write_text(json.dumps({'palette':palette.tolist(),'regions':regions,'stats':stats},
        ensure_ascii=False,indent=2),encoding='utf-8')
    (out/'stats.json').write_text(json.dumps(stats,ensure_ascii=False,indent=2),encoding='utf-8')
    box=tuple(args.crop) if args.crop else (int(w*.6),int(h*.54),w,int(h*.91))
    compare_panel(original,flat_img,bw,args.baseline,out,box)
    assert errors==0,stats
    assert actual_errors==0,stats
    assert not unprotected_small,stats
    assert not (areas[1:]==0).any(),stats
    print(json.dumps(stats,ensure_ascii=False),flush=True)
    return stats
