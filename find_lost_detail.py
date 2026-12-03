"""Find zones where flat cell coloring lost detail vs the source illustration.

python find_lost_detail.py results/koi-2k
Writes: lost_detail_mask.png, lost_detail_heatmap.png, lost_detail.json
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage as ndi
from skimage import color, measure

from repo_paths import ROOT, repo_rel


def find_lost(folder: Path, delta_threshold: float = 12.0, min_area: int = 18,
              write_prefix: str = "lost_detail") -> dict:
    meta = json.loads((folder / "regions.json").read_text(encoding="utf-8"))
    src_path = Path(meta["stats"]["input"])
    if not src_path.is_absolute():
        src_path = ROOT / src_path
    source = np.asarray(Image.open(src_path).convert("RGB"))
    flat_path = folder / "color_flat.png"
    if not flat_path.exists():
        flat_path = folder / "color.png"
    flat = np.asarray(Image.open(flat_path).convert("RGB"))
    if flat.shape != source.shape:
        flat = np.asarray(Image.fromarray(flat).resize(source.shape[1::-1], Image.Resampling.NEAREST))

    src_lab = color.rgb2lab(source.astype(np.float64) / 255.0)
    flat_lab = color.rgb2lab(flat.astype(np.float64) / 255.0)
    delta = np.linalg.norm(src_lab - flat_lab, axis=-1)

    # Lost detail: source differs from flat fill (ignore near-identical areas).
    raw = delta >= delta_threshold
    raw = ndi.binary_opening(raw, iterations=1)
    labeled = measure.label(raw, connectivity=1)
    keep = np.zeros_like(raw)
    regions = []
    for prop in measure.regionprops(labeled):
        if prop.area < min_area:
            continue
        keep[labeled == prop.label] = True
        y0, x0, y1, x1 = prop.bbox
        regions.append({
            "area": int(prop.area),
            "meanDelta": round(float(delta[labeled == prop.label].mean()), 2),
            "bbox": [int(x0), int(y0), int(x1), int(y1)],
            "centroid": [int(prop.centroid[1]), int(prop.centroid[0])],
        })
    # Protect a bit more than the exact error core so cleanup won't erase accents.
    protect = ndi.binary_dilation(keep, iterations=2)

    heat = np.clip(delta / max(delta_threshold * 2.5, 1), 0, 1)
    heat_rgb = np.zeros((*delta.shape, 3), dtype=np.uint8)
    heat_rgb[..., 0] = np.rint(255 * heat).astype(np.uint8)
    heat_rgb[..., 2] = np.rint(180 * (1 - heat)).astype(np.uint8)
    overlay = source.copy()
    overlay[protect] = np.rint(overlay[protect] * 0.45 + np.array([255, 60, 40]) * 0.55).astype(np.uint8)

    Image.fromarray((protect * 255).astype(np.uint8)).save(folder / f"{write_prefix}_mask.png")
    Image.fromarray(heat_rgb).save(folder / f"{write_prefix}_heatmap.png")
    Image.fromarray(overlay).save(folder / f"{write_prefix}_overlay.png")

    report = {
        "deltaThreshold": delta_threshold,
        "minArea": min_area,
        "lostPixels": int(keep.sum()),
        "protectPixels": int(protect.sum()),
        "meanDeltaAll": round(float(delta.mean()), 3),
        "meanDeltaLost": round(float(delta[keep].mean()), 3) if keep.any() else 0,
        "regions": sorted(regions, key=lambda r: -r["meanDelta"])[:80],
        "mask": repo_rel(folder / f"{write_prefix}_mask.png"),
    }
    (folder / f"{write_prefix}.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--delta", type=float, default=12.0)
    p.add_argument("--min-area", type=int, default=18)
    p.add_argument("--prefix", default="lost_detail")
    args = p.parse_args()
    print(json.dumps(find_lost(args.folder, args.delta, args.min_area, args.prefix), ensure_ascii=False))


if __name__ == "__main__":
    main()
