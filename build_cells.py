"""Generated flat illustration -> clean digital paint cells (v2).

python build_cells.py INPUT.png --out OUTPUT_DIRECTORY
Outputs: lossless RGB ID map, lines, colors, region metadata and validation.
id = R + 256*G + 65536*B. IDs cover the image beneath drawing ink.
Size thresholds are in source pixels. --protect-box retains intentional detail.
"""
from pathlib import Path
import argparse
from cell_engine import build_v2

def parser():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('input',type=Path)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--baseline',type=Path)
    p.add_argument('--colors',type=int,default=16)
    p.add_argument('--scale',type=float,default=160)
    p.add_argument('--merge-delta',type=float,default=10)
    p.add_argument('--ink-threshold',type=int,default=42)
    p.add_argument('--ink-mode',choices=['stroke','outline'],default='stroke',
                   help='stroke=thin dark strokes only; outline=all near-black authoring lines are contours.')
    p.add_argument('--ink-stroke-radius',type=float,default=3.5,
                   help='Dark pixels thicker than this are color fills, not ink strokes (stroke mode).')
    p.add_argument('--use-source-ink',action='store_true',
                   help='Blend source ink into contours (forced on for outline mode).')
    p.add_argument('--min-visible-area',type=int,default=100)
    p.add_argument('--min-interior-radius',type=float,default=4)
    p.add_argument('--smooth-sigma',type=float,default=1.15)
    p.add_argument('--boundary-smooth',type=float,default=1.35,
                   help='Final region-edge polish before drawing contours.')
    p.add_argument('--line-width',type=float,default=2.4)
    p.add_argument('--line-softness',type=float,default=.85,
                   help='How much to round jagged contour strokes.')
    p.add_argument('--line-rgb',type=int,nargs=3,default=[130,130,132],
                   help='Contour ink color (default medium gray).')
    p.add_argument('--protect-box',type=int,nargs=4,action='append',default=[])
    p.add_argument('--protect-mask',type=Path,help='White pixels protect intentional small accents.')
    p.add_argument('--crop',type=int,nargs=4)
    p.add_argument('--cache-dir',type=Path,default=Path(__file__).parent/'cache')
    return p

if __name__=='__main__':
    args=parser().parse_args()
    if not (2<=args.colors<=256 and args.min_visible_area>0 and args.min_interior_radius>0
            and args.smooth_sigma>=0 and args.boundary_smooth>=0 and args.line_width>=1
            and args.line_softness>=0 and args.ink_stroke_radius>0
            and all(0<=c<=255 for c in args.line_rgb)):
        raise SystemExit('Invalid palette, size, smoothing or line parameters.')
    build_v2(args)
