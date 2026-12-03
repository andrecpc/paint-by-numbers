"""Carve tiny lost accents (eyes, ripples, thin strokes) into their own cells.

Runs after the main / protect rebuild. Finds small high-delta blobs that
protection alone still missed, cuts them out of the ID map, keeps their
source colors, and re-exports color / lines / regions.

python carve_micro_details.py results/koi-2k
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage as ndi
from skimage import color, filters, measure

from cell_engine import (
    compact,
    detect_ink,
    geometry,
    render_lines,
    topology_errors,
)
from repo_paths import ROOT


def load_rgb(path: Path) -> np.ndarray:
    return np.asarray(Image.open(path).convert("RGB"))


def save_image(img: Image.Image, path: Path, **kwargs) -> None:
    """Atomic-ish save; avoids Windows Errno 22 on locked overwrite."""
    path = Path(path).resolve()
    tmp = path.with_name(path.name + ".tmp")
    fmt = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG"}.get(path.suffix.lower(), "PNG")
    for attempt in range(5):
        try:
            if tmp.exists():
                tmp.unlink()
            img.save(tmp, format=fmt, **kwargs)
            tmp.replace(path)
            return
        except OSError:
            if attempt == 4:
                raise
            import time
            time.sleep(0.25 * (attempt + 1))


def find_micro_mask(source: np.ndarray, flat: np.ndarray, unit: float,
                    delta_threshold: float, min_area: int, max_area: int,
                    max_dots: int = 24, max_ribbons: int = 36,
                    max_specks: int = 16) -> tuple[np.ndarray, list]:
    src_lab = color.rgb2lab(source.astype(np.float64) / 255)
    flat_lab = color.rgb2lab(flat.astype(np.float64) / 255)
    delta = np.linalg.norm(src_lab - flat_lab, axis=-1)
    gray = color.rgb2gray(source.astype(np.float64) / 255)
    contrast = filters.sobel(gray)

    # Strong local mismatch only — keep noise out of the carve set.
    raw = ((delta >= delta_threshold) & (contrast >= 0.07)) | (delta >= delta_threshold + 10)
    labeled = measure.label(raw, connectivity=1)
    candidates: list[dict] = []
    for prop in measure.regionprops(labeled, intensity_image=delta):
        if prop.area < min_area or prop.area > max_area:
            continue
        mean_delta = float(prop.mean_intensity)
        ecc = float(prop.eccentricity)
        solidity = float(prop.solidity)
        minor = float(prop.axis_minor_length) if prop.axis_minor_length else 0.0
        major = float(prop.axis_major_length) if prop.axis_major_length else 0.0
        perim = float(prop.perimeter) if prop.perimeter else 0.0
        circ = (4.0 * np.pi * prop.area / (perim * perim)) if perim > 0 else 0.0
        aspect = (major / minor) if minor > 0.5 else 0.0

        # Eyes / pupils: compact, high circularity, strong error.
        is_dot = (
            prop.area <= 20 * unit
            and circ >= 0.35
            and solidity >= 0.6
            and mean_delta >= delta_threshold + 5
        )
        # Thin ripples / whiskers: long and narrow, not just any edge crumb.
        is_ribbon = (
            not is_dot
            and aspect >= 4.0
            and minor <= 3.2 * unit
            and prop.area <= 55 * unit
            and mean_delta >= delta_threshold + 6
        )
        # Specks: tiny high-contrast leftovers (glints).
        is_speck = (
            not is_dot and not is_ribbon
            and prop.area <= 7 * unit
            and mean_delta >= delta_threshold + 9
        )
        if not (is_dot or is_ribbon or is_speck):
            continue
        kind = "dot" if is_dot else ("ribbon" if is_ribbon else "speck")
        y0, x0, y1, x1 = prop.bbox
        candidates.append({
            "label": int(prop.label),
            "area": int(prop.area),
            "meanDelta": round(mean_delta, 2),
            "eccentricity": round(ecc, 3),
            "kind": kind,
            "bbox": [int(x0), int(y0), int(x1), int(y1)],
            "centroid": [int(prop.centroid[1]), int(prop.centroid[0])],
        })

    # Quotas: prefer the strongest mismatches so the sheet stays paint-friendly.
    selected: list[dict] = []
    for kind, limit in (("dot", max_dots), ("ribbon", max_ribbons), ("speck", max_specks)):
        pool = sorted((c for c in candidates if c["kind"] == kind),
                      key=lambda c: -c["meanDelta"])[:limit]
        selected.extend(pool)

    keep = np.zeros_like(raw, dtype=bool)
    for c in selected:
        keep[labeled == c["label"]] = True
    regions = [{k: v for k, v in c.items() if k != "label"} for c in selected]

    # Minimal grow so carved cells stay clickable without merging neighbors.
    mask = ndi.binary_dilation(keep, iterations=1) if keep.any() else keep
    return mask, sorted(regions, key=lambda r: -r["meanDelta"])


def carve(folder: Path, unit: float = 2.0, delta_threshold: float = 10.0,
          min_area: int | None = None, max_area: int | None = None) -> dict:
    meta = json.loads((folder / "regions.json").read_text(encoding="utf-8"))
    stats = meta["stats"]
    src_path = Path(stats["input"])
    if not src_path.is_absolute():
        src_path = ROOT / src_path
    source = load_rgb(src_path)
    flat_path = folder / "color_flat.png"
    if not flat_path.exists():
        flat_path = folder / "color.png"
    flat = load_rgb(flat_path)
    if flat.shape != source.shape:
        flat = np.asarray(Image.fromarray(flat).resize(source.shape[1::-1], Image.Resampling.NEAREST))

    labels = np.load(folder / "cell_ids.npy").astype(np.int32)
    if labels.shape != source.shape[:2]:
        raise ValueError("cell_ids size does not match source")

    min_area = min_area if min_area is not None else max(4, int(round(4 * unit)))
    # Cap hard: eyes / thin ripples only — not large lost patches (those use protect-mask).
    max_area = max_area if max_area is not None else max(40, int(round(45 * unit)))
    micro_mask, micro_regions = find_micro_mask(
        source, flat, unit, delta_threshold, min_area, max_area)

    Image.fromarray((micro_mask * 255).astype(np.uint8)).save(folder / "micro_detail_mask.png")
    overlay = source.copy()
    overlay[micro_mask] = np.rint(overlay[micro_mask] * 0.4 + np.array([40, 180, 255]) * 0.6).astype(np.uint8)
    Image.fromarray(overlay).save(folder / "micro_detail_overlay.png")

    if not micro_mask.any():
        report = {"carvedCells": 0, "microRegions": [], "note": "No micro accents found."}
        (folder / "micro_detail.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        return report

    ink_mode = stats.get("inkMode", "stroke")
    ink = detect_ink(
        source,
        ink_mode,
        stats.get("inkThreshold", 42),
        float(stats.get("inkStrokeRadius", 3.5 * unit)),
    )
    line_width = float(stats.get("lineWidth", 1.55 * unit))
    line_softness = float(stats.get("lineSoftness", 1.35))
    line_rgb = np.array(stats.get("lineRgb", [0, 0, 0] if ink_mode == "outline" else [145, 145, 148]),
                        dtype=np.float32)
    use_source_ink = ink_mode == "outline"
    source_ink_strength = 1.0 if ink_mode == "outline" else 0.35

    # Carve each connected micro blob into its own cell.
    components = measure.label(micro_mask, connectivity=1)
    next_id = int(labels.max()) + 1
    carved = 0
    new_means = []
    src_lab = color.rgb2lab(source.astype(np.float64) / 255).astype(np.float32)
    for comp_id in range(1, int(components.max()) + 1):
        pix = components == comp_id
        if pix.sum() < min_area:
            continue
        labels[pix] = next_id
        mean = src_lab[pix].mean(axis=0)
        new_means.append(mean)
        next_id += 1
        carved += 1

    labels = compact(labels)
    n = int(labels.max())

    # Rebuild palette: keep old colors, append distinctive micro colors.
    old_palette = np.asarray(meta["palette"], dtype=np.uint8)
    old_lab = color.rgb2lab(old_palette[None].astype(np.float64) / 255)[0]
    palette_lab = list(old_lab)
    for mean in new_means:
        if not palette_lab:
            palette_lab.append(mean)
            continue
        d = np.linalg.norm(np.asarray(palette_lab) - mean, axis=1)
        if d.min() > 8.0 and len(palette_lab) < 28:
            palette_lab.append(mean)
    palette_lab = np.asarray(palette_lab, dtype=np.float64)
    palette = np.clip(np.rint(color.lab2rgb(palette_lab[None])[0] * 255), 0, 255).astype(np.uint8)

    # Assign every cell to nearest palette color by its visible mean.
    valid = ~ndi.binary_dilation(ink, iterations=1)
    counts = np.bincount(labels[valid], minlength=n + 1).astype(float)
    means = np.stack([
        np.bincount(labels[valid], weights=src_lab[..., c][valid], minlength=n + 1) / np.maximum(counts, 1)
        for c in range(3)
    ], axis=1)
    d = np.sum((means[1:, None] - palette_lab[None]) ** 2, axis=2)
    palette_ids = np.argmin(d, axis=1)
    color_index = np.r_[0, palette_ids]
    flat_out = palette[color_index[labels]]

    alpha = render_lines(labels, ink, line_width, edge_softness=line_softness,
                         use_source_ink=use_source_ink, source_ink_strength=source_ink_strength)
    display_scale = 2
    labels_hi = np.repeat(np.repeat(labels, display_scale, 0), display_scale, 1)
    flat_hi = np.repeat(np.repeat(flat_out, display_scale, 0), display_scale, 1)
    ink_hi = np.repeat(np.repeat(ink, display_scale, 0), display_scale, 1)
    alpha_hi = render_lines(labels_hi, ink_hi, line_width * display_scale,
                            supersample=3, edge_softness=line_softness,
                            use_source_ink=use_source_ink, source_ink_strength=source_ink_strength)
    a_hi = alpha_hi[..., None].astype(np.float32) / 255
    lined_hi = np.rint(flat_hi * (1 - a_hi) + line_rgb * a_hi).astype(np.uint8)
    bw_hi = np.rint(255 * (1 - a_hi) + line_rgb * a_hi).astype(np.uint8)
    flat_img = Image.fromarray(flat_out)
    lined = Image.fromarray(lined_hi).resize(flat_out.shape[1::-1], Image.Resampling.LANCZOS)
    bw = Image.fromarray(bw_hi).resize(flat_out.shape[1::-1], Image.Resampling.LANCZOS)
    alpha_view = np.asarray(Image.fromarray(alpha_hi).resize(flat_out.shape[1::-1], Image.Resampling.LANCZOS))

    areas, radii, blocked, distance = geometry(labels, ink, line_width)
    errors = topology_errors(labels, blocked)
    actual_errors = topology_errors(labels, alpha >= 128)
    if errors or actual_errors:
        raise RuntimeError(f"Topology broken after micro carve: {errors=} {actual_errors=}")

    positions = ndi.maximum_position(distance, labels, index=np.arange(1, n + 1))
    region_areas = np.bincount(labels.ravel(), minlength=n + 1)
    regions = []
    for i, box in enumerate(ndi.find_objects(labels), 1):
        y, x = positions[i - 1]
        regions.append({
            "id": i,
            "paletteIndex": int(palette_ids[i - 1]),
            "area": int(region_areas[i]),
            "visibleArea": int(areas[i]),
            "maxInteriorRadius": round(float(radii[i]), 2),
            "anchor": [int(x), int(y)],
            "protected": bool(micro_mask[y, x]) if 0 <= y < micro_mask.shape[0] and 0 <= x < micro_mask.shape[1] else False,
            "bbox": [box[1].start, box[0].start, box[1].stop, box[0].stop],
        })

    folder = Path(folder).resolve()
    id_rgb = np.stack([labels & 255, (labels >> 8) & 255, (labels >> 16) & 255], axis=-1).astype(np.uint8)
    save_image(Image.fromarray(id_rgb), folder / "cell_ids.png")
    np.save(folder / "cell_ids.npy", labels.astype(np.uint32))
    save_image(flat_img, folder / "color.png")
    save_image(flat_img, folder / "color_flat.png")
    save_image(lined, folder / "color_lined.png")
    save_image(bw, folder / "coloring.png")
    overlay = np.empty((*labels.shape, 4), dtype=np.uint8)
    overlay[..., :3] = np.rint(line_rgb).astype(np.uint8)
    overlay[..., 3] = alpha_view
    save_image(Image.fromarray(overlay), folder / "lines.png")
    save_image(Image.fromarray(alpha_view), folder / "line_alpha.png", optimize=True)
    save_image(Image.fromarray((blocked * 255).astype(np.uint8)), folder / "line_mask.png")

    stats = dict(stats)
    stats.update({
        "cells": n,
        "paletteColors": int(len(palette)),
        "microCarvedCells": carved,
        "protectedCells": int(sum(1 for r in regions if r["protected"])),
        "unprotectedCrossIdAdjacencies": int(errors),
        "visibleLineCoverageErrors": int(actual_errors),
    })
    (folder / "regions.json").write_text(
        json.dumps({"palette": palette.tolist(), "regions": regions, "stats": stats},
                   ensure_ascii=False, indent=2), encoding="utf-8")
    (folder / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")

    report = {
        "carvedCells": carved,
        "cellsAfter": n,
        "paletteColors": int(len(palette)),
        "microRegionsDetected": len(micro_regions),
        "microRegions": micro_regions[:60],
        "deltaThreshold": delta_threshold,
        "minArea": min_area,
        "maxArea": max_area,
    }
    (folder / "micro_detail.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--unit", type=float, default=2.0, help="Resolution scale vs 1024px masters.")
    p.add_argument("--delta", type=float, default=10.0)
    p.add_argument("--min-area", type=int, default=None)
    p.add_argument("--max-area", type=int, default=None)
    args = p.parse_args()
    print(json.dumps(carve(args.folder, args.unit, args.delta, args.min_area, args.max_area), ensure_ascii=False))


if __name__ == "__main__":
    main()
