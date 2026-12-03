"""Proof of concept: a generated flat illustration -> explicit digital paint cells.

Usage: python build_cells.py INPUT.png --out OUTPUT_DIRECTORY
Dependencies: numpy, Pillow, scipy, scikit-image (also looks in sibling .deps).
This deliberately keeps existing dark ink. It is not a photo-to-art model.
"""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).parent / '.deps'))

import argparse
import json
import time
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage as ndi
from skimage import color, segmentation, graph, measure

from repo_paths import repo_rel


def merge_color(g, src, dst):
    g.nodes[dst]['total color'] += g.nodes[src]['total color']
    g.nodes[dst]['pixel count'] += g.nodes[src]['pixel count']
    g.nodes[dst]['mean color'] = g.nodes[dst]['total color'] / g.nodes[dst]['pixel count']


def weight_color(g, src, dst, n):
    return {'weight': float(np.linalg.norm(g.nodes[dst]['mean color'] - g.nodes[n]['mean color']))}


def absorb_slivers(labels, lab, min_area, min_radius):
    """Merge AA transition bands as whole regions instead of splitting them spatially."""
    rag = graph.rag_mean_color(lab, labels, mode='distance', connectivity=1)
    boundary = segmentation.find_boundaries(labels, connectivity=1, mode='thick')
    radius = ndi.maximum(ndi.distance_transform_edt(~boundary), labels,
                         index=np.arange(int(labels.max())+1))
    for node in rag:
        rag.nodes[node]['radius'] = float(radius[node])
    for node in sorted(list(rag), key=lambda x:rag.nodes[x]['pixel count']):
        if node not in rag:
            continue
        info = rag.nodes[node]
        if info['pixel count'] >= min_area and info['radius'] >= min_radius:
            continue
        neighbors = list(rag.neighbors(node))
        if not neighbors:
            continue
        dst = min(neighbors, key=lambda j:np.linalg.norm(info['mean color'] - rag.nodes[j]['mean color']))
        radius_dst = max(info['radius'],rag.nodes[dst]['radius'])
        merge_color(rag,node,dst)
        rag.nodes[dst]['radius'] = radius_dst
        rag.merge_nodes(node,dst,weight_func=weight_color,in_place=True)
    lookup = np.zeros(int(labels.max())+1,dtype=np.int32)
    for i,node in enumerate(rag):
        for old in rag.nodes[node]['labels']:
            lookup[old] = i
    return lookup[labels]


def palette_kmeans(means, weights, k):
    rng = np.random.default_rng(13)
    k = min(k, len(means))
    centers = [means[np.argmax(weights)]]
    for _ in range(1, k):
        d = np.min(np.sum((means[:, None] - np.array(centers)[None]) ** 2, axis=2), axis=1)
        p = weights * d
        if p.sum() <= 1e-12:
            break
        centers.append(means[rng.choice(len(means), p=p/p.sum())])
    centers = np.array(centers)
    for _ in range(40):
        ids = np.argmin(np.sum((means[:, None] - centers[None]) ** 2, axis=2), axis=1)
        new = centers.copy()
        for i in range(len(centers)):
            keep = ids == i
            if keep.any():
                new[i] = np.average(means[keep], axis=0, weights=weights[keep])
        if np.max(np.abs(new-centers)) < 0.01:
            centers = new
            break
        centers = new
    ids = np.argmin(np.sum((means[:, None] - centers[None]) ** 2, axis=2), axis=1)
    return centers, ids


def build(args):
    start = time.perf_counter()
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    original = Image.open(args.input).convert('RGB')
    rgb = np.asarray(original)
    h, w = rgb.shape[:2]
    # Keep the existing drawing as one overlay; dark solid shadows remain solid.
    ink = rgb.max(axis=2) < args.ink_threshold
    ink = ndi.binary_fill_holes(ink) if args.fill_ink_holes else ink
    if ink.all():
        raise ValueError('The ink threshold classified the entire image as ink.')
    # Remove antialias fringe from the segmentation input as well as the dark core.
    work_ink = ndi.binary_dilation(ink, iterations=2)
    nearest = ndi.distance_transform_edt(work_ink, return_distances=False, return_indices=True)
    filled = rgb[tuple(nearest)]
    print('Segmenting', w, h, flush=True)
    segments = segmentation.felzenszwalb(filled, scale=args.scale, sigma=0.7, min_size=args.min_area)
    lab = color.rgb2lab(filled).astype(np.float32)
    rag = graph.rag_mean_color(lab, segments, mode='distance', connectivity=1)
    merged = graph.merge_hierarchical(segments, rag, thresh=args.merge_delta,
        rag_copy=False, in_place_merge=True, merge_func=merge_color, weight_func=weight_color)
    merged = absorb_slivers(merged, lab, args.min_area, args.min_radius)
    # Split disconnected pieces, even when they have the same region/color label.
    cells = measure.label(np.where(ink, 0, merged+1), connectivity=1, background=0)
    # Removing original ink can create disconnected flecks along its edge. Treat
    # those flecks as part of the ink, rather than fake paintable micro-regions.
    count = np.bincount(cells.ravel())
    tiny = count < 12
    tiny[0] = False
    ink = ink | tiny[cells]
    cells[ink] = 0
    cells = measure.label(cells, connectivity=1, background=0)
    n = int(cells.max())
    count = np.bincount(cells.ravel(), minlength=n+1)
    mean_lab = np.stack([np.bincount(cells.ravel(), weights=lab[...,c].ravel(), minlength=n+1)
                         / np.maximum(count,1) for c in range(3)], axis=1)
    centers, palette_ids = palette_kmeans(mean_lab[1:], count[1:].astype(float), args.colors)
    palette = np.clip(np.rint(color.lab2rgb(centers[None])[0]*255), 0, 255).astype(np.uint8)
    color_ids = np.r_[0, palette_ids+1]
    rgb_lookup = np.vstack([[15,15,17], palette]).astype(np.uint8)
    flat = rgb_lookup[color_ids[cells]]
    # Every different neighboring label receives a line, independent of contrast.
    boundaries = segmentation.find_boundaries(cells, connectivity=2, mode='thick')
    lines = ink | boundaries
    lines[:2] = True
    lines[-2:] = True
    lines[:, :2] = True
    lines[:, -2:] = True
    if args.extra_line_radius:
        lines = ndi.binary_dilation(lines, iterations=args.extra_line_radius)
    # An area fully covered by drawing ink is not an interactive cell.
    visible_before = np.bincount(cells[~lines], minlength=n+1)
    active = np.flatnonzero(visible_before[1:] > 0) + 1
    remap = np.zeros(n+1, dtype=np.int32)
    remap[active] = np.arange(1,len(active)+1)
    cells = remap[cells]
    palette_ids = palette_ids[active-1]
    n = len(active)
    count = np.bincount(cells.ravel(), minlength=n+1)
    alpha = ndi.gaussian_filter(lines.astype(np.float32), sigma=0.55)[...,None]
    rendered = np.rint(flat*(1-alpha)+np.array([15,15,17])*alpha).astype(np.uint8)
    bw = np.rint(255*(1-alpha)+np.array([15,15,17])*alpha).astype(np.uint8)
    # Hit testing uses this exact ID map, never a flood fill of the visible image.
    id_rgb = np.stack([cells & 255, (cells >> 8) & 255, (cells >> 16) & 255], axis=-1).astype(np.uint8)
    Image.fromarray(id_rgb).save(out/'cell_ids.png')
    np.save(out/'cell_ids.npy', cells.astype(np.uint32))
    Image.fromarray(rendered).save(out/'color.png')
    Image.fromarray(bw).save(out/'coloring.png')
    Image.fromarray((lines*255).astype(np.uint8)).save(out/'line_mask.png')
    overlay = np.zeros((h,w,4), dtype=np.uint8)
    overlay[...,:3] = [15,15,17]
    overlay[...,3] = np.rint(alpha[...,0]*255).astype(np.uint8)
    Image.fromarray(overlay).save(out/'lines.png')
    rng = np.random.default_rng(7)
    random_colors = rng.integers(65,245,(n+1,3), dtype=np.uint8)
    random_colors[0] = [15,15,17]
    label_preview = random_colors[cells]
    label_preview[lines] = [15,15,17]
    Image.fromarray(label_preview).save(out/'cells_preview.png')
    distance = ndi.distance_transform_edt(~lines)
    max_radius = ndi.maximum(distance, cells, index=np.arange(1,n+1))
    visible = np.bincount(cells[~lines], minlength=n+1)
    # A raster topology check: there can be no unprotected cross-ID adjacency,
    # including diagonal neighbors (the common source of bucket-fill leaks).
    unprotected = 0
    for dy, dx in [(0,1),(1,0),(1,1),(1,-1)]:
        a = (slice(0,h-dy), slice(max(0,-dx), w-max(0,dx)))
        b = (slice(dy,h), slice(max(0,dx), w-max(0,-dx)))
        bad = (cells[a] != cells[b]) & ~lines[a] & ~lines[b]
        unprotected += int(bad.sum())
    records = []
    boxes = ndi.find_objects(cells)
    for i, box in enumerate(boxes, 1):
        if box is None:
            continue
        records.append({'id':i, 'paletteIndex':int(palette_ids[i-1]),
            'area':int(count[i]), 'visibleArea':int(visible[i]),
            'maxInteriorRadius':round(float(max_radius[i-1]),2),
            'bbox':[box[1].start,box[0].start,box[1].stop,box[0].stop]})
    stats = {'input':repo_rel(args.input), 'width':w, 'height':h,
        'cells':n, 'paletteColors':len(palette),
        'unprotectedCrossIdAdjacencies':unprotected,
        'invisibleCells':int((visible[1:]==0).sum()),
        'cellsWithInteriorRadiusBelow3px':int((max_radius<3).sum()),
        'seconds':round(time.perf_counter()-start,2),
        'limitations':['Existing near-black shapes are retained as ink, including solid shadows.',
            'Segmentation is color-based, not semantic; inspect faces, text and narrow details.',
            'ID raster is lossless data: no interpolation, JPEG compression or color management.',
            'A zero leak count validates separation, not artistic correctness.']}
    (out/'regions.json').write_text(json.dumps({'palette':palette.tolist(),'regions':records,'stats':stats},
        ensure_ascii=False,indent=2), encoding='utf-8')
    (out/'stats.json').write_text(json.dumps(stats,ensure_ascii=False,indent=2), encoding='utf-8')
    assert unprotected == 0, stats
    # One crop makes missing outline repairs directly comparable at native scale.
    box = tuple(args.crop) if args.crop else (int(w*.60),int(h*.54),w,int(h*.91))
    panels = [original.crop(box), Image.fromarray(rendered).crop(box), Image.fromarray(bw).crop(box)]
    pw,ph = panels[0].size
    board = Image.new('RGB',(pw*3,ph+44),'#f3f3f3')
    draw = ImageDraw.Draw(board)
    try:
        font = ImageFont.truetype('C:/Windows/Fonts/arial.ttf',20)
    except OSError:
        font = ImageFont.load_default()
    for i,(panel,title) in enumerate(zip(panels,['After segmentation','Neighbor merge','Final lines'])):
        draw.text((i*pw+12,10),title,font=font,fill='#171717')
        board.paste(panel,(i*pw,44))
    board.save(out/'comparison.png')
    print(json.dumps(stats,ensure_ascii=False),flush=True)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('input',type=Path)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--colors',type=int,default=16)
    p.add_argument('--scale',type=float,default=160)
    p.add_argument('--merge-delta',type=float,default=10)
    p.add_argument('--min-area',type=int,default=40)
    p.add_argument('--min-radius',type=float,default=1.5)
    p.add_argument('--ink-threshold',type=int,default=42)
    p.add_argument('--extra-line-radius',type=int,default=0)
    p.add_argument('--fill-ink-holes',action='store_true')
    p.add_argument('--crop',type=int,nargs=4)
    build(p.parse_args())
