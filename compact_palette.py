"""Compact a finished sheet palette: near-duplicates + drop tiny-area colors.

Used by:
  - run_standard.py (after carve, before export/paint)
  - manually on the book: python compact_palette.py --book

Steps:
  1) near-merge: merge colors with CIEDE2000 <= threshold
  2) prune-tiny: replace colors with area share < tiny-frac by nearest
     "mass" color (share >= mass-frac), then drop empty palette slots

Rollback with --book: book/palette_rollback/<stamp>/
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image
from skimage.color import deltaE_ciede2000, rgb2lab

ROOT = Path(__file__).parent
BOOK_SHEETS = ROOT / "book" / "sheets"
ROLLBACK_ROOT = ROOT / "book" / "palette_rollback"

DUOTONE_SLUGS = {
    "gemini-j2eorn-2k",
    "gemini-i8b0e9-2k",
}

NEAR_DE_DEFAULT = 5.0
TINY_FRAC_DEFAULT = 0.002   # 0.2% area — almost invisible
MASS_FRAC_DEFAULT = 0.01    # 1%+ counts as a real palette color
DUOTONE_LIGHT_K = 4
DUOTONE_SHADOW_K = 4

BACKUP_NAMES = (
    "regions.json",
    "stats.json",
    "print_legend.json",
    "color.png",
    "color_flat.png",
    "color_lined.png",
    "paint.html",
    "print_page.png",
    "print_key.png",
    "compare.png",
)


def python_exe() -> Path:
    venv = ROOT / ".venv" / "Scripts" / "python.exe"
    return venv if venv.exists() else Path(sys.executable)


def to_lab(palette: list[list[int]]) -> np.ndarray:
    arr = np.asarray(palette, dtype=np.float64).reshape(-1, 1, 3) / 255.0
    return rgb2lab(arr).reshape(-1, 3)


def de_between(a_rgb: list[int], b_rgb: list[int]) -> float:
    la = to_lab([a_rgb])[0]
    lb = to_lab([b_rgb])[0]
    return float(
        deltaE_ciede2000(la.reshape(1, 1, 3), lb.reshape(1, 1, 3)).reshape(())
    )


def palette_areas(regions: list[dict], n_pal: int) -> np.ndarray:
    w = np.zeros(n_pal, dtype=np.float64)
    for r in regions:
        w[int(r["paletteIndex"])] += float(r.get("visibleArea") or r.get("area") or 0.0)
    return w


def union_find_merge(n: int, pairs: list[tuple[int, int]]) -> list[int]:
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for a, b in pairs:
        union(a, b)
    return [find(i) for i in range(n)]


def compress_by_roots(
    palette: list[list[int]],
    regions: list[dict],
    roots: list[int],
) -> tuple[list[list[int]], list[int], list[dict]]:
    n = len(palette)
    areas = palette_areas(regions, n)
    areas = np.maximum(areas, 1e-6)
    groups: dict[int, list[int]] = {}
    for i, r in enumerate(roots):
        groups.setdefault(r, []).append(i)
    ordered = sorted(groups.items(), key=lambda kv: min(kv[1]))
    new_palette: list[list[int]] = []
    old_to_new = [-1] * n
    merges: list[dict] = []
    for new_idx, (_rep, members) in enumerate(ordered):
        members = sorted(members)
        w = areas[members]
        cols = np.asarray([palette[m] for m in members], dtype=np.float64)
        avg = (cols * w[:, None]).sum(axis=0) / w.sum()
        rgb = [max(0, min(255, int(round(x)))) for x in avg.tolist()]
        new_palette.append(rgb)
        for m in members:
            old_to_new[m] = new_idx
        if len(members) > 1:
            merges.append(
                {
                    "newIndex": new_idx,
                    "newRgb": rgb,
                    "mergedOldIndexes": members,
                    "mergedOldRgb": [palette[m] for m in members],
                }
            )
    return new_palette, old_to_new, merges


def apply_index_map(regions: list[dict], old_to_new: list[int]) -> list[dict]:
    out = []
    for r in regions:
        rr = dict(r)
        rr["paletteIndex"] = int(old_to_new[int(r["paletteIndex"])])
        out.append(rr)
    return out


def merge_near(palette: list[list[int]], regions: list[dict], de_thr: float):
    n = len(palette)
    if n <= 1:
        return palette, regions, {"merges": [], "oldCount": n, "newCount": n}
    lab = to_lab(palette)
    rgb = np.asarray(palette, dtype=np.float64)
    pairs = []
    for i in range(n):
        for j in range(i + 1, n):
            de = float(
                deltaE_ciede2000(
                    lab[i].reshape(1, 1, 3), lab[j].reshape(1, 1, 3)
                ).reshape(())
            )
            if de <= de_thr and float(np.linalg.norm(rgb[i] - rgb[j])) <= 40:
                pairs.append((i, j))
    if not pairs:
        return palette, regions, {"merges": [], "oldCount": n, "newCount": n, "pairCount": 0}
    roots = union_find_merge(n, pairs)
    new_pal, mapping, merges = compress_by_roots(palette, regions, roots)
    return new_pal, apply_index_map(regions, mapping), {
        "merges": merges,
        "oldCount": n,
        "newCount": len(new_pal),
        "pairCount": len(pairs),
        "deThreshold": de_thr,
    }


def duotone_cluster(palette: list[list[int]], regions: list[dict], k_light: int, k_shadow: int):
    n = len(palette)
    rgb = np.asarray(palette, dtype=np.float64)
    luma = 0.2126 * rgb[:, 0] + 0.7152 * rgb[:, 1] + 0.0722 * rgb[:, 2]
    c0, c1 = float(luma.min()), float(luma.max())
    light_mask = np.ones(n, dtype=bool)
    for _ in range(24):
        d0 = np.abs(luma - c0)
        d1 = np.abs(luma - c1)
        light_mask = d0 <= d1
        if light_mask.all() or not light_mask.any():
            med = float(np.median(luma))
            light_mask = luma >= med
        c0 = float(luma[light_mask].mean()) if light_mask.any() else c0
        c1 = float(luma[~light_mask].mean()) if (~light_mask).any() else c1
    if c0 < c1:
        light_mask = ~light_mask

    def agglom(indices: list[int], k: int) -> list[list[int]]:
        if not indices:
            return []
        if len(indices) <= k:
            return [[i] for i in indices]
        clusters = [[i] for i in indices]
        while len(clusters) > k:
            best = None
            best_d = 1e9
            means = [np.mean([palette[i] for i in cl], axis=0) for cl in clusters]
            mean_lab = to_lab([m.tolist() for m in means])
            for a in range(len(clusters)):
                for b in range(a + 1, len(clusters)):
                    de = float(
                        deltaE_ciede2000(
                            mean_lab[a].reshape(1, 1, 3),
                            mean_lab[b].reshape(1, 1, 3),
                        ).reshape(())
                    )
                    if de < best_d:
                        best_d = de
                        best = (a, b)
            a, b = best
            clusters[a] = clusters[a] + clusters[b]
            clusters.pop(b)
        return clusters

    light_idx = [i for i in range(n) if light_mask[i]]
    shadow_idx = [i for i in range(n) if not light_mask[i]]
    if not light_idx or not shadow_idx:
        return merge_near(palette, regions, NEAR_DE_DEFAULT)

    groups = agglom(light_idx, min(k_light, len(light_idx))) + agglom(
        shadow_idx, min(k_shadow, len(shadow_idx))
    )
    roots = list(range(n))
    for g in groups:
        rep = min(g)
        for i in g:
            roots[i] = rep
    new_pal, mapping, merges = compress_by_roots(palette, regions, roots)
    return new_pal, apply_index_map(regions, mapping), {
        "merges": merges,
        "oldCount": n,
        "newCount": len(new_pal),
        "mode": "duotone",
        "lightIndexes": light_idx,
        "shadowIndexes": shadow_idx,
    }


def prune_tiny(
    palette: list[list[int]],
    regions: list[dict],
    tiny_frac: float,
    mass_frac: float,
) -> tuple[list[list[int]], list[dict], dict]:
    n = len(palette)
    areas = palette_areas(regions, n)
    total = float(areas.sum()) or 1.0
    fracs = areas / total

    mass = [i for i in range(n) if fracs[i] >= mass_frac]
    if not mass:
        # fallback: take colors until cumulative ~95% or at least top 2
        order = list(np.argsort(-areas))
        mass = []
        cum = 0.0
        for i in order:
            mass.append(int(i))
            cum += fracs[i]
            if cum >= 0.95 and len(mass) >= 2:
                break
        if len(mass) < 2:
            mass = [int(x) for x in order[: max(1, min(2, n))]]

    mass_set = set(mass)
    tiny = [i for i in range(n) if i not in mass_set and fracs[i] < tiny_frac]
    # also treat zero-area non-mass as tiny
    tiny += [i for i in range(n) if i not in mass_set and areas[i] <= 0 and i not in tiny]
    tiny = sorted(set(tiny))

    if not tiny:
        return palette, regions, {
            "pruned": [],
            "oldCount": n,
            "newCount": n,
            "massIndexes": mass,
            "tinyFrac": tiny_frac,
            "massFrac": mass_frac,
        }

    # remap each tiny index -> nearest mass by Lab ΔE
    remap = list(range(n))
    pruned_log = []
    for t in tiny:
        best = None
        best_d = 1e9
        for m in mass:
            d = de_between(palette[t], palette[m])
            if d < best_d:
                best_d = d
                best = m
        assert best is not None
        remap[t] = best
        pruned_log.append(
            {
                "oldIndex": t,
                "oldRgb": palette[t],
                "areaFrac": float(fracs[t]),
                "area": float(areas[t]),
                "toIndex": best,
                "toRgb": palette[best],
                "de": best_d,
            }
        )

    # apply remap on regions
    new_regions = []
    for r in regions:
        rr = dict(r)
        rr["paletteIndex"] = int(remap[int(r["paletteIndex"])])
        new_regions.append(rr)

    # drop unused palette slots
    used = sorted({int(r["paletteIndex"]) for r in new_regions})
    old_to_new = {old: i for i, old in enumerate(used)}
    new_palette = [palette[old] for old in used]
    final_regions = []
    for r in new_regions:
        rr = dict(r)
        rr["paletteIndex"] = old_to_new[int(r["paletteIndex"])]
        final_regions.append(rr)

    return new_palette, final_regions, {
        "pruned": pruned_log,
        "oldCount": n,
        "newCount": len(new_palette),
        "massIndexes": mass,
        "tinyFrac": tiny_frac,
        "massFrac": mass_frac,
    }


def rebuild_colors(folder: Path, palette: list[list[int]], regions: list[dict]) -> None:
    ids = np.load(folder / "cell_ids.npy")
    id_to_pal = {int(r["id"]): int(r["paletteIndex"]) for r in regions}
    max_id = int(ids.max())
    lut = np.zeros((max_id + 1, 3), dtype=np.uint8)
    for cid, pidx in id_to_pal.items():
        lut[cid] = palette[pidx]
    flat = lut[ids]
    img = Image.fromarray(flat, mode="RGB")
    img.save(folder / "color.png", optimize=True)
    img.save(folder / "color_flat.png", optimize=True)
    if (folder / "lines.png").exists():
        lines = Image.open(folder / "lines.png").convert("RGBA")
        lined = Image.alpha_composite(img.convert("RGBA"), lines)
        lined.convert("RGB").save(folder / "color_lined.png", optimize=True)


def write_meta(folder: Path, palette: list[list[int]], regions: list[dict], meta: dict) -> None:
    meta = dict(meta)
    meta["palette"] = palette
    meta["regions"] = regions
    if isinstance(meta.get("stats"), dict):
        meta["stats"] = dict(meta["stats"])
        meta["stats"]["paletteColors"] = len(palette)
    (folder / "regions.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    stats_path = folder / "stats.json"
    if stats_path.exists():
        stats = json.loads(stats_path.read_text(encoding="utf-8"))
        stats["paletteColors"] = len(palette)
        stats_path.write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")


def refresh_exports(folder: Path) -> None:
    py = python_exe()
    subprocess.check_call([str(py), str(ROOT / "export_print.py"), str(folder), "--scale", "1"])
    title = folder.name.replace("-", " ").replace("_", " ")
    subprocess.check_call([str(py), str(ROOT / "make_paint_app.py"), str(folder), "--title", title])


def compact_folder(
    folder: Path,
    *,
    near: bool = True,
    prune: bool = True,
    duotone: bool | None = None,
    de_thr: float = NEAR_DE_DEFAULT,
    tiny_frac: float = TINY_FRAC_DEFAULT,
    mass_frac: float = MASS_FRAC_DEFAULT,
    refresh: bool = True,
    dry_run: bool = False,
) -> dict:
    """Apply palette compaction to one results/ or book/sheets/ folder."""
    folder = Path(folder)
    meta = json.loads((folder / "regions.json").read_text(encoding="utf-8"))
    palette = [list(map(int, c)) for c in meta["palette"]]
    regions = list(meta["regions"])
    start_n = len(palette)
    report: dict = {"slug": folder.name, "steps": []}

    is_duo = DUOTONE_SLUGS.__contains__(folder.name) if duotone is None else duotone

    if near:
        if is_duo:
            palette, regions, info = duotone_cluster(
                palette, regions, DUOTONE_LIGHT_K, DUOTONE_SHADOW_K
            )
            info["mode"] = "duotone"
        else:
            palette, regions, info = merge_near(palette, regions, de_thr)
            info["mode"] = "near"
        report["steps"].append({"step": "near_or_duotone", **info})

    if prune:
        palette, regions, info = prune_tiny(palette, regions, tiny_frac, mass_frac)
        info["mode"] = "prune_tiny"
        report["steps"].append({"step": "prune_tiny", **info})

    report["oldColors"] = start_n
    report["newColors"] = len(palette)
    report["reducedBy"] = start_n - len(palette)
    report["changed"] = report["reducedBy"] > 0 or any(
        s.get("pruned") or s.get("merges") for s in report["steps"]
    )

    if dry_run or not report["changed"]:
        # still mark prune-only remaps that kept count same? rare
        if dry_run:
            return report
        if report["reducedBy"] == 0 and not any(s.get("pruned") for s in report["steps"]):
            return report

    write_meta(folder, palette, regions, meta)
    rebuild_colors(folder, palette, regions)
    if refresh:
        refresh_exports(folder)
    (folder / "palette_compact.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return report


def backup_sheet(folder: Path, stamp_dir: Path) -> None:
    dest = stamp_dir / folder.name
    dest.mkdir(parents=True, exist_ok=True)
    for name in BACKUP_NAMES:
        src = folder / name
        if src.exists():
            shutil.copy2(src, dest / name)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", nargs="?", type=Path, help="One sheet folder (results/... or book/sheets/...)")
    p.add_argument("--book", action="store_true", help="All book/sheets/ folders")
    p.add_argument("--slugs", type=str, default="", help="Comma-separated slug list (with --book)")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--no-near", action="store_true")
    p.add_argument("--no-prune", action="store_true")
    p.add_argument("--de", type=float, default=NEAR_DE_DEFAULT)
    p.add_argument("--tiny-frac", type=float, default=TINY_FRAC_DEFAULT)
    p.add_argument("--mass-frac", type=float, default=MASS_FRAC_DEFAULT)
    p.add_argument("--no-refresh", action="store_true", help="Do not call export_print/paint")
    args = p.parse_args()

    if args.book:
        if args.slugs:
            folders = [BOOK_SHEETS / s.strip() for s in args.slugs.split(",") if s.strip()]
        else:
            folders = sorted(
                d for d in BOOK_SHEETS.iterdir() if d.is_dir() and (d / "regions.json").exists()
            )
    elif args.folder:
        folders = [args.folder]
    else:
        raise SystemExit("Pass a folder or --book")

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    stamp_dir = ROLLBACK_ROOT / stamp
    if args.book and not args.dry_run:
        stamp_dir.mkdir(parents=True, exist_ok=True)
        (stamp_dir / "README.txt").write_text(
            "Rollback after compact_palette.\n"
            "Copy files from the slug subfolder back into book/sheets/<slug>/,\n"
            "then: python export_print.py ... && python make_paint_app.py ...\n"
            "and python make_print_book.py\n",
            encoding="utf-8",
        )

    reports = []
    for folder in folders:
        if not folder.exists():
            raise SystemExit(f"No folder {folder}")
        print(f"... {folder.name}", flush=True)
        if args.book and not args.dry_run:
            backup_sheet(folder, stamp_dir)
        rep = compact_folder(
            folder,
            near=not args.no_near,
            prune=not args.no_prune,
            de_thr=args.de,
            tiny_frac=args.tiny_frac,
            mass_frac=args.mass_frac,
            refresh=not args.no_refresh and not args.dry_run,
            dry_run=args.dry_run,
        )
        reports.append(rep)
        print(
            f"  {rep['oldColors']} -> {rep['newColors']} (-{rep['reducedBy']})"
            + (" [dry-run]" if args.dry_run else ""),
            flush=True,
        )
        if not args.dry_run and args.book:
            (stamp_dir / folder.name).mkdir(parents=True, exist_ok=True)
            (stamp_dir / folder.name / "compact_report.json").write_text(
                json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8"
            )

    summary = {
        "dryRun": args.dry_run,
        "rollback": None if args.dry_run or not args.book else str(stamp_dir),
        "changed": [r for r in reports if r["reducedBy"] > 0],
        "unchanged": [r["slug"] for r in reports if r["reducedBy"] == 0],
        "all": reports,
    }
    out = (
        (stamp_dir / "compact_report.json")
        if (args.book and not args.dry_run)
        else (ROOT / "book" / "compact_report_dry_run.json")
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "changed": len(summary["changed"]),
                "unchanged": len(summary["unchanged"]),
                "report": str(out),
                "rollback": summary["rollback"],
            },
            ensure_ascii=False,
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
