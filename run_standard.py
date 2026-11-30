"""Standard 2K paint-by-numbers build with detail + micro-accent recovery.

python run_standard.py sources/koi.jpg --out results/koi-2k --colors 16

Default pipeline:
  1) build cells at 2K
  2) protect macro lost zones and rebuild
  3) carve micro accents (eyes, ripples, thin strokes) into their own cells
  4) compact palette (near-duplicate merge + drop invisible tiny colors)
  5) export print sheet + paint app
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from compact_palette import compact_folder

ROOT = Path(__file__).parent
TARGET = 2048


def python_exe() -> Path:
    venv = ROOT / ".venv" / "Scripts" / "python.exe"
    return venv if venv.exists() else Path(sys.executable)


def ensure_2k(src: Path, cache: Path) -> tuple[Path, float]:
    im = Image.open(src).convert("RGB")
    w, h = im.size
    long_side = max(w, h)
    if long_side >= TARGET:
        return src, long_side / 1024
    scale = TARGET / long_side
    out = cache / f"{src.stem}-{TARGET}.png"
    cache.mkdir(parents=True, exist_ok=True)
    im.resize((int(round(w * scale)), int(round(h * scale))), Image.Resampling.LANCZOS).save(out)
    return out, (long_side * scale) / 1024


def with_deps_disabled(fn):
    deps = ROOT / ".deps"
    bak = ROOT / ".deps.bak"
    renamed = False
    if deps.exists() and not bak.exists():
        deps.rename(bak)
        renamed = True
    try:
        return fn()
    finally:
        if renamed and bak.exists() and not deps.exists():
            bak.rename(deps)


def build_cells(py: Path, work: Path, out: Path, colors: int, unit: float,
                protect_mask: Path | None = None, merge_delta: float | None = None,
                ink_mode: str = "stroke") -> None:
    min_area = max(80, int(round(80 * unit)))
    min_radius = round(3.2 * unit, 2)
    smooth = round(1.35 * unit, 2)
    boundary = round(1.8 * unit, 2)
    line_width = round(1.55 * unit, 2)
    ink_stroke = round(3.5 * unit, 2)
    line_rgb = ("0", "0", "0") if ink_mode == "outline" else ("145", "145", "148")
    cmd = [
        str(py), str(ROOT / "build_cells.py"), str(work), "--out", str(out),
        "--colors", str(colors),
        "--min-visible-area", str(min_area),
        "--min-interior-radius", str(min_radius),
        "--smooth-sigma", str(smooth),
        "--boundary-smooth", str(boundary),
        "--line-softness", "1.35",
        "--line-width", str(line_width),
        "--line-rgb", *line_rgb,
        "--ink-stroke-radius", str(ink_stroke),
        "--ink-mode", ink_mode,
    ]
    if ink_mode == "outline":
        cmd.append("--use-source-ink")
    if merge_delta is not None:
        cmd += ["--merge-delta", str(merge_delta)]
    if protect_mask is not None:
        cmd += ["--protect-mask", str(protect_mask)]
    print("Running", " ".join(cmd), flush=True)
    with_deps_disabled(lambda: subprocess.check_call(cmd))


def write_compare(work: Path, out: Path) -> None:
    src_img = Image.open(work).convert("RGB")
    flat = Image.open(out / "color.png").convert("RGB")
    bw = Image.open(out / "coloring.png").convert("RGB")
    panels = []
    for title_i, im in (("Source", src_img), ("Coloring", flat), ("Outlines", bw)):
        thumb = im.copy()
        thumb.thumbnail((360, 480), Image.Resampling.LANCZOS)
        panels.append((title_i, thumb))
    h = max(im.height for _, im in panels)
    board = Image.new("RGB", (360 * 3, h + 42), "#f2f2f2")
    draw = ImageDraw.Draw(board)
    try:
        font = ImageFont.truetype(r"C:\Windows\Fonts\arial.ttf", 18)
    except OSError:
        font = ImageFont.load_default()
    for i, (title_i, im) in enumerate(panels):
        draw.text((i * 360 + 8, 10), title_i, fill="#151515", font=font)
        board.paste(im, (i * 360, 42))
    board.save(out / "compare.png")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--colors", type=int, default=16)
    p.add_argument("--ink-mode", choices=["stroke", "outline"], default="stroke",
                   help="outline = pure black authoring lines are contours (Gemini masters).")
    p.add_argument("--skip-build", action="store_true")
    p.add_argument("--recover-detail", dest="recover_detail", action="store_true", default=True,
                   help="Protect lost zones, rebuild, then carve micro accents (default).")
    p.add_argument("--no-recover-detail", dest="recover_detail", action="store_false")
    p.add_argument("--delta", type=float, default=11.0, help="Lab delta for macro lost-detail mask.")
    p.add_argument("--micro-delta", type=float, default=10.0, help="Lab delta for micro accent carve (eyes / thin ripples).")
    p.add_argument("--compact-palette", dest="compact_palette", action="store_true", default=True,
                   help="Merge near-duplicate colors and drop tiny-area colors (default).")
    p.add_argument("--no-compact-palette", dest="compact_palette", action="store_false")
    args = p.parse_args()
    py = python_exe()
    work, unit = ensure_2k(args.input, ROOT / "sources" / "_2k")

    if not args.skip_build:
        if args.out.exists():
            raise SystemExit(f"Output exists: {args.out}. Choose a new folder.")
        build_cells(py, work, args.out, args.colors, unit, ink_mode=args.ink_mode)

        if args.recover_detail:
            subprocess.check_call([
                str(py), str(ROOT / "find_lost_detail.py"), str(args.out),
                "--delta", str(args.delta), "--min-area", str(max(12, int(14 * unit))),
            ])
            report = json.loads((args.out / "lost_detail.json").read_text(encoding="utf-8"))
            print("Lost detail protect pixels:", report.get("protectPixels"), flush=True)
            if report.get("protectPixels", 0) > 0:
                tmp = args.out.parent / (args.out.name + "-pass1")
                if tmp.exists():
                    shutil.rmtree(tmp)
                args.out.rename(tmp)
                build_cells(
                    py, work, args.out,
                    colors=min(24, args.colors + 4),
                    unit=unit,
                    protect_mask=tmp / "lost_detail_mask.png",
                    merge_delta=8.0,
                    ink_mode=args.ink_mode,
                )
                for name in ("lost_detail_mask.png", "lost_detail_heatmap.png",
                             "lost_detail_overlay.png", "lost_detail.json"):
                    src = tmp / name
                    if src.exists():
                        shutil.copy2(src, args.out / name)

            # Always carve remaining micro accents (eyes, ripples, thin strokes).
            print("Carving micro accents…", flush=True)
            with_deps_disabled(lambda: subprocess.check_call([
                str(py), str(ROOT / "carve_micro_details.py"), str(args.out),
                "--unit", str(round(unit, 3)),
                "--delta", str(args.micro_delta),
            ]))
            subprocess.check_call([
                str(py), str(ROOT / "find_lost_detail.py"), str(args.out),
                "--delta", str(args.delta), "--min-area", str(max(12, int(14 * unit))),
            ])

    if args.compact_palette:
        print("Compacting palette (near-duplicates + tiny areas)…", flush=True)
        # refresh=False: export/paint are rebuilt below anyway
        compact_report = compact_folder(args.out, refresh=False)
        print(
            f"Palette: {compact_report['oldColors']} -> {compact_report['newColors']} "
            f"(-{compact_report['reducedBy']})",
            flush=True,
        )

    subprocess.check_call([str(py), str(ROOT / "export_print.py"), str(args.out), "--scale", "1"])
    title = args.out.name.replace("-", " ").replace("_", " ")
    subprocess.check_call([str(py), str(ROOT / "make_paint_app.py"), str(args.out), "--title", title])
    write_compare(work, args.out)

    stats = json.loads((args.out / "stats.json").read_text(encoding="utf-8"))
    micro = {}
    micro_path = args.out / "micro_detail.json"
    if micro_path.exists():
        micro = json.loads(micro_path.read_text(encoding="utf-8"))
    print(json.dumps({
        "out": str(args.out),
        "width": stats["width"],
        "height": stats["height"],
        "cells": stats["cells"],
        "microCarvedCells": micro.get("carvedCells", 0),
        "paint": str(args.out / "paint.html"),
        "compare": str(args.out / "compare.png"),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
