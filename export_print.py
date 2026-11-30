"""Export a printable paint-by-numbers sheet from a build_cells result folder.

python export_print.py results/umbrella-street
Outputs: print_page.png (numbered outline + legend), print_key.png (swatches only).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


LABELS = "123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def palette_labels(n: int) -> list[str]:
    if n > len(LABELS):
        raise ValueError(f"Need at most {len(LABELS)} palette colors, got {n}")
    return list(LABELS[:n])


def load_font(size: int) -> ImageFont.ImageFont:
    for name in ("arial.ttf", "segoeui.ttf", "calibri.ttf"):
        path = Path(r"C:\Windows\Fonts") / name
        if path.exists():
            return ImageFont.truetype(str(path), size)
    return ImageFont.load_default()


def number_font_size(width: int, height: int, scale: int, radius: float, number_scale: float) -> int:
    """Sized for A4/A5 print of ~2K masters: readable, not oversized."""
    # ~34-40 px on 2048 ≈ 8-10 pt when printed on A4.
    base = max(22, int(min(width, height) * scale / 56 * number_scale))
    fit = max(16, int(radius * scale * 1.45 * number_scale))
    return int(max(16, min(base, fit)))


def export(folder: Path, scale: int = 1, legend_height: int = 160, number_scale: float = 1.05) -> dict:
    meta = json.loads((folder / "regions.json").read_text(encoding="utf-8"))
    palette = meta["palette"]
    regions = meta["regions"]
    labels = palette_labels(len(palette))
    w = meta["stats"]["width"]
    h = meta["stats"]["height"]

    lines = Image.open(folder / "lines.png").convert("RGBA")
    page_w, page_h = w * scale, h * scale + legend_height
    page = Image.new("RGB", (page_w, page_h), "white")
    canvas = Image.new("RGBA", (w * scale, h * scale), (255, 255, 255, 255))
    lines_big = lines.resize((w * scale, h * scale), Image.Resampling.LANCZOS)
    canvas.alpha_composite(lines_big)
    page.paste(canvas.convert("RGB"), (0, 0))

    draw = ImageDraw.Draw(page)
    # Numbers stay mid-gray so they remain readable over black outline masters.
    ink = (90, 90, 90)
    font_cache: dict[int, ImageFont.ImageFont] = {}
    for region in regions:
        label = labels[region["paletteIndex"]]
        size = number_font_size(w, h, scale, float(region["maxInteriorRadius"]), number_scale)
        font = font_cache.get(size) or load_font(size)
        font_cache[size] = font
        ax, ay = region["anchor"]
        x, y = ax * scale, ay * scale
        bbox = draw.textbbox((0, 0), label, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        draw.text((x - tw / 2, y - th / 2), label, fill=ink, font=font)

    # Legend strip
    legend_top = h * scale
    draw.rectangle((0, legend_top, page_w, page_h), fill=(248, 248, 248))
    draw.line((0, legend_top, page_w, legend_top), fill=(40, 40, 40), width=2)
    sw = min(64, max(36, (page_w - 40) // max(len(palette), 1) - 10))
    gap = 10
    total = len(palette) * (sw + gap) - gap
    x0 = max(20, (page_w - total) // 2)
    y0 = legend_top + (legend_height - sw - 28) // 2
    key_font = load_font(max(18, int(min(w, h) * scale / 70)))
    for i, color in enumerate(palette):
        x = x0 + i * (sw + gap)
        draw.rectangle((x, y0, x + sw, y0 + sw), fill=tuple(color), outline=(30, 30, 30), width=2)
        label = labels[i]
        bbox = draw.textbbox((0, 0), label, font=key_font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        draw.text((x + (sw - tw) / 2, y0 + sw + 4), label, fill=(20, 20, 20), font=key_font)

    out = folder / "print_page.png"
    page.save(out, optimize=True)

    # Standalone key card
    key = Image.new("RGB", (max(320, total + 40), sw + 50), "white")
    kd = ImageDraw.Draw(key)
    for i, color in enumerate(palette):
        x = 20 + i * (sw + gap)
        kd.rectangle((x, 12, x + sw, 12 + sw), fill=tuple(color), outline=(30, 30, 30), width=2)
        label = labels[i]
        bbox = kd.textbbox((0, 0), label, font=key_font)
        tw = bbox[2] - bbox[0]
        kd.text((x + (sw - tw) / 2, 12 + sw + 4), label, fill=(20, 20, 20), font=key_font)
    key_path = folder / "print_key.png"
    key.save(key_path, optimize=True)

    mapping = {labels[i]: palette[i] for i in range(len(palette))}
    (folder / "print_legend.json").write_text(
        json.dumps({"labels": labels, "palette": palette, "mapping": mapping}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return {"page": str(out), "key": str(key_path), "cells": len(regions), "colors": len(palette)}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--scale", type=int, default=1, help="Extra print upscale. 2K masters usually keep 1.")
    p.add_argument("--number-scale", type=float, default=1.05, help="Multiply label size for A4/A5 print.")
    args = p.parse_args()
    if not (args.folder / "regions.json").exists():
        raise SystemExit(f"No regions.json in {args.folder}")
    print(json.dumps(export(args.folder, scale=args.scale, number_scale=args.number_scale), ensure_ascii=False))


if __name__ == "__main__":
    main()
