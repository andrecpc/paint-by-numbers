"""Manual cell editor (level A): recolor / absorb / merge colors + re-export.

UI:
  python cell_edit.py book/sheets/<slug>
  → http://127.0.0.1:8765

CLI:
  python cell_edit.py book/sheets/<slug> --recolor 12,15 --color 3 --save
  python cell_edit.py book/sheets/<slug> --absorb 88 --save
  python cell_edit.py book/sheets/<slug> --merge-color 5 3 --save
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import threading
import webbrowser
from copy import deepcopy
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

from cell_engine import geometry, render_lines
from repo_paths import repo_rel
from compact_palette import rebuild_colors, refresh_exports, write_meta
from export_print import LABELS

ROOT = Path(__file__).parent
DEFAULT_PORT = 8765

BACKUP_NAMES = (
    "regions.json",
    "stats.json",
    "print_legend.json",
    "cell_ids.npy",
    "cell_ids.png",
    "color.png",
    "color_flat.png",
    "color_lined.png",
    "lines.png",
    "line_alpha.png",
    "line_mask.png",
    "paint.html",
    "print_page.png",
    "print_key.png",
)


# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------


class SheetEditor:
    def __init__(self, folder: Path):
        self.folder = Path(folder)
        if not (self.folder / "regions.json").exists():
            raise SystemExit(f"No regions.json in {self.folder}")
        if not (self.folder / "cell_ids.npy").exists():
            raise SystemExit(f"No cell_ids.npy in {self.folder}")
        self.meta = json.loads((self.folder / "regions.json").read_text(encoding="utf-8"))
        self.palette = [list(map(int, c)) for c in self.meta["palette"]]
        self.regions = [dict(r) for r in self.meta["regions"]]
        self.labels = np.load(self.folder / "cell_ids.npy").astype(np.uint32)
        self.stats = dict(self.meta.get("stats") or {})
        if (self.folder / "stats.json").exists():
            self.stats.update(json.loads((self.folder / "stats.json").read_text(encoding="utf-8")))
        self.ink = self._load_ink()
        self.line_width = float(self.stats.get("lineWidth", 2.4))
        self.line_softness = float(self.stats.get("lineSoftness", 0.85))
        self.source_ink_strength = float(self.stats.get("sourceInkStrength", 1.0))
        ink_mode = str(self.stats.get("inkMode", "outline"))
        self.use_source_ink = ink_mode == "outline" or bool(self.stats.get("useSourceInk"))
        self.line_rgb = [int(x) for x in self.stats.get("lineRgb", [0, 0, 0])]
        self.dirty_lines = False
        self._preview_alpha: np.ndarray | None = None
        self.history: list[dict] = []
        self.saved_once = False
        self._region_index = {int(r["id"]): r for r in self.regions}

    def _load_ink(self) -> np.ndarray:
        h, w = self.labels.shape
        for name in ("source_ink_mask.png", "line_mask.png"):
            path = self.folder / name
            if path.exists():
                arr = np.asarray(Image.open(path).convert("L").resize((w, h), Image.Resampling.NEAREST))
                return arr >= 128
        return np.zeros((h, w), dtype=bool)

    def snapshot(self) -> None:
        self.history.append(
            {
                "labels": self.labels.copy(),
                "palette": deepcopy(self.palette),
                "regions": deepcopy(self.regions),
                "dirty_lines": self.dirty_lines,
            }
        )
        if len(self.history) > 40:
            self.history.pop(0)

    def undo(self) -> bool:
        if not self.history:
            return False
        snap = self.history.pop()
        self.labels = snap["labels"]
        self.palette = snap["palette"]
        self.regions = snap["regions"]
        self.dirty_lines = snap["dirty_lines"]
        self._preview_alpha = None
        self._region_index = {int(r["id"]): r for r in self.regions}
        return True

    def summary(self, *, include_regions: bool = True) -> dict:
        out = {
            "folder": repo_rel(self.folder) or self.folder.name,
            "slug": self.folder.name,
            "width": int(self.labels.shape[1]),
            "height": int(self.labels.shape[0]),
            "cells": len(self.regions),
            "colors": len(self.palette),
            "palette": self.palette,
            "labels": list(LABELS[: len(self.palette)]),
            "undoDepth": len(self.history),
            "dirtyLines": self.dirty_lines,
        }
        if include_regions:
            out["regions"] = [
                {
                    "id": int(r["id"]),
                    "paletteIndex": int(r["paletteIndex"]),
                    "anchor": r["anchor"],
                    "area": int(r.get("visibleArea") or r.get("area") or 0),
                    "maxInteriorRadius": float(r.get("maxInteriorRadius") or 0),
                }
                for r in self.regions
            ]
        return out

    def _cli_result(self, extra: dict | None = None) -> dict:
        base = self.summary(include_regions=False)
        if extra:
            base.update(extra)
        return base

    def region_by_id(self, cell_id: int) -> dict | None:
        return self._region_index.get(int(cell_id))

    def recolor(self, cell_ids: list[int], palette_index: int) -> dict:
        if not (0 <= palette_index < len(self.palette)):
            raise ValueError(f"paletteIndex {palette_index} out of range")
        self.snapshot()
        changed = 0
        for cid in cell_ids:
            r = self._region_index.get(int(cid))
            if r is None:
                continue
            r["paletteIndex"] = int(palette_index)
            changed += 1
        return {"changed": changed, **self.summary()}

    def set_swatch(self, palette_index: int, rgb: list[int]) -> dict:
        if not (0 <= palette_index < len(self.palette)):
            raise ValueError(f"paletteIndex {palette_index} out of range")
        if len(rgb) != 3 or not all(0 <= int(c) <= 255 for c in rgb):
            raise ValueError("rgb must be 3 ints 0..255")
        self.snapshot()
        self.palette[palette_index] = [int(c) for c in rgb]
        return self.summary()

    def merge_colors(self, src_index: int, dst_index: int) -> dict:
        if src_index == dst_index:
            raise ValueError("src and dst palette indexes are the same")
        if not (0 <= src_index < len(self.palette) and 0 <= dst_index < len(self.palette)):
            raise ValueError("palette index out of range")
        self.snapshot()
        for r in self.regions:
            if int(r["paletteIndex"]) == src_index:
                r["paletteIndex"] = dst_index
        self._compact_palette_slots()
        return self.summary()

    def _compact_palette_slots(self) -> None:
        used = sorted({int(r["paletteIndex"]) for r in self.regions})
        old_to_new = {old: i for i, old in enumerate(used)}
        self.palette = [self.palette[old] for old in used]
        for r in self.regions:
            r["paletteIndex"] = old_to_new[int(r["paletteIndex"])]

    def neighbors(self, cell_id: int) -> list[tuple[int, int]]:
        """Adjacent cell ids with shared border length (4-connected)."""
        cid = int(cell_id)
        lab = self.labels
        mask = lab == cid
        if not mask.any():
            return []
        counts: dict[int, int] = {}
        for a, b in (
            (lab[:, :-1], lab[:, 1:]),
            (lab[:-1, :], lab[1:, :]),
        ):
            edge = (a == cid) & (b != cid) & (b != 0)
            if edge.any():
                for other, n in zip(*np.unique(b[edge], return_counts=True)):
                    counts[int(other)] = counts.get(int(other), 0) + int(n)
            edge = (b == cid) & (a != cid) & (a != 0)
            if edge.any():
                for other, n in zip(*np.unique(a[edge], return_counts=True)):
                    counts[int(other)] = counts.get(int(other), 0) + int(n)
        return sorted(counts.items(), key=lambda kv: -kv[1])

    def absorb(self, cell_id: int, into_id: int | None = None) -> dict:
        cid = int(cell_id)
        if self._region_index.get(cid) is None:
            raise ValueError(f"unknown cell {cid}")
        neigh = self.neighbors(cid)
        if into_id is None:
            if not neigh:
                raise ValueError(f"cell {cid} has no neighbors")
            into_id = neigh[0][0]
        into_id = int(into_id)
        if into_id == cid:
            raise ValueError("cannot absorb into itself")
        if self._region_index.get(into_id) is None:
            raise ValueError(f"unknown target cell {into_id}")
        self.snapshot()
        src = self._region_index[cid]
        self.labels[self.labels == cid] = into_id
        dest = self._region_index[into_id]
        dest["area"] = int(dest.get("area") or 0) + int(src.get("area") or 0)
        dest["visibleArea"] = int(dest.get("visibleArea") or 0) + int(
            src.get("visibleArea") or src.get("area") or 0
        )
        self.regions = [r for r in self.regions if int(r["id"]) != cid]
        self._region_index = {int(r["id"]): r for r in self.regions}
        self.dirty_lines = True
        self._preview_alpha = None
        # Full geometry/anchors on Save (else absorb takes tens of seconds).
        return {"absorbed": cid, "into": into_id, **self.summary()}

    def merge_cells(self, src_ids: list[int], into_id: int) -> dict:
        into_id = int(into_id)
        if self._region_index.get(into_id) is None:
            raise ValueError(f"unknown target cell {into_id}")
        srcs = [int(x) for x in src_ids if int(x) != into_id and int(x) in self._region_index]
        if not srcs:
            raise ValueError("no valid source cells")
        self.snapshot()
        dest = self._region_index[into_id]
        for cid in srcs:
            src = self._region_index[cid]
            self.labels[self.labels == cid] = into_id
            dest["area"] = int(dest.get("area") or 0) + int(src.get("area") or 0)
            dest["visibleArea"] = int(dest.get("visibleArea") or 0) + int(
                src.get("visibleArea") or src.get("area") or 0
            )
        drop = set(srcs)
        self.regions = [r for r in self.regions if int(r["id"]) not in drop]
        self._region_index = {int(r["id"]): r for r in self.regions}
        self.dirty_lines = True
        self._preview_alpha = None
        return {"merged": srcs, "into": into_id, **self.summary()}

    def recompute_all_geometry(self) -> None:
        labels_i = self.labels.astype(np.int32)
        areas, radii, _blocked, distance = geometry(labels_i, self.ink, self.line_width)
        n = int(labels_i.max())
        positions = ndi.maximum_position(distance, labels_i, index=np.arange(1, n + 1))
        boxes = ndi.find_objects(labels_i)
        region_areas = np.bincount(labels_i.ravel(), minlength=n + 1)
        old_pal = {int(r["id"]): int(r["paletteIndex"]) for r in self.regions}
        old_prot = {int(r["id"]): bool(r.get("protected")) for r in self.regions}
        new_regions = []
        for cid in range(1, n + 1):
            if region_areas[cid] == 0:
                continue
            y, x = positions[cid - 1]
            box = boxes[cid - 1] if boxes is not None else None
            new_regions.append(
                {
                    "id": cid,
                    "paletteIndex": old_pal.get(cid, 0),
                    "area": int(region_areas[cid]),
                    "visibleArea": int(areas[cid]) if cid < len(areas) else 0,
                    "maxInteriorRadius": round(float(radii[cid]), 2) if cid < len(radii) else 0.0,
                    "anchor": [int(x), int(y)],
                    "protected": old_prot.get(cid, False),
                    "bbox": [
                        box[1].start,
                        box[0].start,
                        box[1].stop,
                        box[0].stop,
                    ]
                    if box is not None
                    else [0, 0, 1, 1],
                }
            )
        self.regions = new_regions
        self._region_index = {int(r["id"]): r for r in self.regions}

    def compact_ids(self) -> None:
        """Renumber cell ids to dense 1..N (keeps paletteIndex)."""
        used = sorted(int(i) for i in np.unique(self.labels) if int(i) > 0)
        if used == list(range(1, len(used) + 1)):
            return
        mapping = np.zeros(int(self.labels.max()) + 1, dtype=np.uint32)
        for new_id, old_id in enumerate(used, 1):
            mapping[old_id] = new_id
        self.labels = mapping[self.labels]
        remapped = []
        for r in self.regions:
            oid = int(r["id"])
            if oid not in mapping or mapping[oid] == 0:
                continue
            rr = dict(r)
            rr["id"] = int(mapping[oid])
            remapped.append(rr)
        self.regions = remapped
        self._region_index = {int(r["id"]): r for r in self.regions}
        self.dirty_lines = True

    def _backup(self) -> Path:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        dest = ROOT / "book" / "edit_rollback" / f"{self.folder.name}_{stamp}"
        dest.mkdir(parents=True, exist_ok=False)
        for name in BACKUP_NAMES:
            src = self.folder / name
            if src.exists():
                shutil.copy2(src, dest / name)
        (dest / "README.txt").write_text(
            f"cell_edit rollback for {self.folder}\n"
            f"Copy these files back into the sheet folder.\n",
            encoding="utf-8",
        )
        return dest

    def _write_id_map(self) -> None:
        labels = self.labels.astype(np.uint32)
        id_rgb = np.stack(
            [labels & 255, (labels >> 8) & 255, (labels >> 16) & 255],
            axis=-1,
        ).astype(np.uint8)
        Image.fromarray(id_rgb).save(self.folder / "cell_ids.png")
        np.save(self.folder / "cell_ids.npy", labels)

    def _rebuild_lines(self) -> None:
        # supersample=3 instead of default 6: edit rebuild must stay interactive.
        alpha = render_lines(
            self.labels.astype(np.int32),
            self.ink,
            self.line_width,
            supersample=3,
            edge_softness=self.line_softness,
            use_source_ink=self.use_source_ink,
            source_ink_strength=self.source_ink_strength,
        )
        line_rgb = np.array(self.line_rgb, dtype=np.uint8)
        overlay = np.empty((*alpha.shape, 4), dtype=np.uint8)
        overlay[..., :3] = line_rgb
        overlay[..., 3] = alpha
        Image.fromarray(overlay).save(self.folder / "lines.png")
        Image.fromarray(alpha).save(self.folder / "line_alpha.png", optimize=True)
        Image.fromarray(((alpha >= 128) * 255).astype(np.uint8)).save(
            self.folder / "line_mask.png", optimize=True
        )
        # coloring.png = white + lines
        bw = np.full((*alpha.shape, 3), 255, dtype=np.uint8)
        a = alpha.astype(np.float32)[..., None] / 255.0
        bw = np.rint(bw * (1 - a) + line_rgb.astype(np.float32) * a).astype(np.uint8)
        Image.fromarray(bw).save(self.folder / "coloring.png", optimize=True)
        self.dirty_lines = False

    def save(self, *, refresh: bool = True, backup: bool = True) -> dict:
        if backup and not self.saved_once:
            print("  backup…", flush=True)
            bak = self._backup()
            self.saved_once = True
        else:
            bak = None

        if self.dirty_lines:
            print("  compact + geometry…", flush=True)
            self.compact_ids()
            self.recompute_all_geometry()
            print("  rebuild lines…", flush=True)
            self._rebuild_lines()

        print("  write id map + meta…", flush=True)
        self._write_id_map()
        write_meta(self.folder, self.palette, self.regions, self.meta)
        stats_path = self.folder / "stats.json"
        if stats_path.exists():
            stats = json.loads(stats_path.read_text(encoding="utf-8"))
            stats["cells"] = len(self.regions)
            stats["paletteColors"] = len(self.palette)
            stats_path.write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
            self.meta["stats"] = stats
            (self.folder / "regions.json").write_text(
                json.dumps(
                    {"palette": self.palette, "regions": self.regions, "stats": stats},
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

        print("  rebuild colors…", flush=True)
        rebuild_colors(self.folder, self.palette, self.regions)
        if refresh:
            print("  export_print + paint.html…", flush=True)
            refresh_exports(self.folder)
        return {
            "ok": True,
            "backup": str(bak) if bak else None,
            "cells": len(self.regions),
            "colors": len(self.palette),
            "refreshed": refresh,
        }


# ---------------------------------------------------------------------------
# HTML UI
# ---------------------------------------------------------------------------


EDITOR_HTML = r"""<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Cell edit — __SLUG__</title>
<style>
  :root {
    --bg: #1a1d23; --panel: #242830; --ink: #e8eaed; --muted: #9aa0a6;
    --line: #3c4048; --accent: #4c8bf5; --danger: #d93025; --ok: #1e8e3e;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; font-family: "Segoe UI", system-ui, sans-serif;
    background: var(--bg); color: var(--ink);
  }
  header {
    display: flex; gap: 12px; align-items: center; flex-wrap: wrap;
    padding: 10px 14px; border-bottom: 1px solid var(--line); background: var(--panel);
  }
  header h1 { margin: 0; font-size: 1rem; font-weight: 600; }
  header .sub { color: var(--muted); font-size: .85rem; }
  .tools { display: flex; gap: 6px; flex-wrap: wrap; margin-left: auto; }
  button, select {
    font: inherit; border-radius: 8px; border: 1px solid var(--line);
    background: #30343c; color: var(--ink); padding: 7px 10px; cursor: pointer;
  }
  button:hover { border-color: #5f6368; }
  button.primary { background: var(--accent); border-color: #3b78e7; color: #fff; }
  button.danger { background: #5c1e1a; border-color: var(--danger); }
  button[aria-pressed="true"] { outline: 2px solid var(--accent); outline-offset: 1px; }
  main { display: grid; grid-template-columns: 1fr 280px; min-height: calc(100vh - 52px); }
  @media (max-width: 900px) { main { grid-template-columns: 1fr; } }
  .stage { padding: 12px; overflow: auto; }
  canvas {
    display: block; max-width: 100%; height: auto; background: #fff;
    border-radius: 8px; cursor: crosshair; image-rendering: pixelated;
  }
  aside {
    border-left: 1px solid var(--line); background: var(--panel);
    padding: 12px; display: grid; gap: 12px; align-content: start;
  }
  .status { min-height: 2.4em; font-size: .9rem; color: var(--muted); white-space: pre-wrap; }
  .palette { display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; }
  .swatch {
    aspect-ratio: 1; border-radius: 8px; border: 2px solid #111;
    cursor: pointer; position: relative; display: grid; place-items: center;
    font-weight: 700; color: #fff; text-shadow: 0 1px 2px #000;
  }
  .swatch[aria-pressed="true"] { outline: 2px solid #fff; outline-offset: 2px; }
  .swatch .n { font-size: .75rem; }
  label.chk { display: flex; gap: 8px; align-items: center; font-size: .9rem; color: var(--muted); }
  .hint { font-size: .8rem; color: var(--muted); line-height: 1.35; }
  input[type="color"] { width: 100%; height: 34px; border: none; background: none; cursor: pointer; }
</style>
</head>
<body>
<header>
  <div>
    <h1>Cell edit · __SLUG__</h1>
    <div class="sub" id="statsLine">…</div>
  </div>
  <div class="tools">
    <button type="button" data-mode="recolor" aria-pressed="true">Recolor</button>
    <button type="button" data-mode="absorb">Absorb</button>
    <button type="button" data-mode="merge">Merge→</button>
    <button type="button" id="undo">Undo</button>
    <button type="button" class="primary" id="save">Save + print</button>
  </div>
</header>
<main>
  <div class="stage"><canvas id="canvas"></canvas></div>
  <aside>
    <div class="status" id="status">Loading…</div>
    <div class="palette" id="palette"></div>
    <label>Swatch color <input type="color" id="pickRgb"></label>
    <button type="button" id="applyRgb">Apply RGB to selected</button>
    <button type="button" id="mergeColor">Merge selected color → target</button>
    <label class="chk"><input type="checkbox" id="showLines" checked> Outlines</label>
    <label class="chk"><input type="checkbox" id="showNumbers" checked> Numbers</label>
    <label class="chk"><input type="checkbox" id="showFill" checked> Fill</label>
    <p class="hint" id="modeHint"></p>
    <p class="hint">First Save rollback: book/edit_rollback/…</p>
  </aside>
</main>
<script>
(() => {
  const canvas = document.getElementById('canvas');
  const ctx = canvas.getContext('2d', { willReadFrequently: true });
  const status = document.getElementById('status');
  const statsLine = document.getElementById('statsLine');
  const paletteEl = document.getElementById('palette');
  const modeHint = document.getElementById('modeHint');
  const pickRgb = document.getElementById('pickRgb');

  let sheet = null;
  let mode = 'recolor';
  let selectedColor = 0;
  let mergeTargetColor = null;
  let mergeFromCell = null;
  let ids = null;
  let alpha = null;
  let ready = false;

  const HINTS = {
    recolor: 'Click a cell → assign the selected palette color.',
    absorb: 'Click → merge cell into its largest neighbor (border rebuilds on Save).',
    merge: 'First click = source, second = destination (must be neighbors).',
  };

  function setMode(m) {
    mode = m;
    mergeFromCell = null;
    document.querySelectorAll('[data-mode]').forEach(b => b.setAttribute('aria-pressed', b.dataset.mode === m ? 'true' : 'false'));
    modeHint.textContent = HINTS[m];
  }
  document.querySelectorAll('[data-mode]').forEach(b => b.addEventListener('click', () => setMode(b.dataset.mode)));
  setMode('recolor');

  function rgbCss(rgb) { return `rgb(${rgb[0]},${rgb[1]},${rgb[2]})`; }
  function toHex(rgb) {
    return '#' + rgb.map(c => c.toString(16).padStart(2,'0')).join('');
  }
  function fromHex(hex) {
    const h = hex.replace('#','');
    return [parseInt(h.slice(0,2),16), parseInt(h.slice(2,4),16), parseInt(h.slice(4,6),16)];
  }

  async function api(path, body) {
    const opt = body === undefined ? {} : {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    };
    const res = await fetch(path, opt);
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || res.statusText);
    return data;
  }

  function renderPalette() {
    paletteEl.innerHTML = '';
    sheet.palette.forEach((rgb, i) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'swatch';
      b.style.background = rgbCss(rgb);
      b.innerHTML = `<span class="n">${sheet.labels[i]}</span>`;
      b.setAttribute('aria-pressed', i === selectedColor ? 'true' : 'false');
      b.title = `${sheet.labels[i]} ${toHex(rgb)} — click: select; Shift+click: color-merge target`;
      b.addEventListener('click', (e) => {
        if (e.shiftKey) {
          mergeTargetColor = i;
          status.textContent = `Color-merge target: ${sheet.labels[i]}`;
          return;
        }
        selectedColor = i;
        pickRgb.value = toHex(rgb);
        renderPalette();
      });
      paletteEl.appendChild(b);
    });
  }

  function updateStats() {
    statsLine.textContent = `${sheet.cells} cells · ${sheet.colors} colors · undo ${sheet.undoDepth}` +
      (sheet.dirtyLines ? ' · lines dirty' : '');
  }

  function render() {
    if (!ready || !sheet) return;
    const w = sheet.width, h = sheet.height;
    const img = ctx.createImageData(w, h);
    const d = img.data;
    const showFill = document.getElementById('showFill').checked;
    const showLines = document.getElementById('showLines').checked;
    for (let i = 0; i < ids.length; i++) {
      const id = ids[i];
      const o = i * 4;
      let r = 255, g = 255, b = 255;
      if (showFill && id && sheet.regionById[id]) {
        const rgb = sheet.palette[sheet.regionById[id].paletteIndex];
        r = rgb[0]; g = rgb[1]; b = rgb[2];
      }
      if (showLines && alpha[i] > 40) {
        const a = alpha[i] / 255;
        r = Math.round(r * (1 - a));
        g = Math.round(g * (1 - a));
        b = Math.round(b * (1 - a));
      }
      d[o] = r; d[o+1] = g; d[o+2] = b; d[o+3] = 255;
    }
    ctx.putImageData(img, 0, 0);
    if (document.getElementById('showNumbers').checked) {
      ctx.fillStyle = '#333';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      for (const r of sheet.regions) {
        const fs = Math.max(10, Math.min(28, r.maxInteriorRadius * 1.3));
        ctx.font = `600 ${fs}px Segoe UI, sans-serif`;
        ctx.fillText(sheet.labels[r.paletteIndex], r.anchor[0], r.anchor[1]);
      }
    }
  }

  function applySheet(data) {
    sheet = data;
    sheet.regionById = {};
    for (const r of data.regions) sheet.regionById[r.id] = r;
    canvas.width = data.width;
    canvas.height = data.height;
    renderPalette();
    pickRgb.value = toHex(sheet.palette[selectedColor] || [0,0,0]);
    updateStats();
    render();
  }

  function loadPixels(url) {
    return new Promise((resolve, reject) => {
      const img = new Image();
      img.onload = () => {
        const c = document.createElement('canvas');
        c.width = sheet.width; c.height = sheet.height;
        const g = c.getContext('2d', { willReadFrequently: true });
        g.drawImage(img, 0, 0);
        resolve(g.getImageData(0, 0, sheet.width, sheet.height).data);
      };
      img.onerror = reject;
      img.src = url + '?t=' + Date.now();
    });
  }

  async function reloadMaps() {
    const [idPix, aPix] = await Promise.all([
      loadPixels('/asset/cell_ids.png'),
      loadPixels('/asset/line_alpha.png'),
    ]);
    ids = new Uint32Array(sheet.width * sheet.height);
    alpha = new Uint8Array(ids.length);
    for (let i = 0; i < ids.length; i++) {
      ids[i] = idPix[i*4] + (idPix[i*4+1] << 8) + (idPix[i*4+2] << 16);
      alpha[i] = aPix[i*4];
    }
    ready = true;
    render();
  }

  async function boot() {
    const data = await api('/api/sheet');
    applySheet(data);
    await reloadMaps();
    status.textContent = 'Ready. Pick a tool.';
  }

  function cellAtEvent(e) {
    const rect = canvas.getBoundingClientRect();
    const x = Math.floor((e.clientX - rect.left) / rect.width * sheet.width);
    const y = Math.floor((e.clientY - rect.top) / rect.height * sheet.height);
    if (x < 0 || y < 0 || x >= sheet.width || y >= sheet.height) return 0;
    return ids[y * sheet.width + x] || 0;
  }

  canvas.addEventListener('click', async (e) => {
    if (!ready) return;
    const cid = cellAtEvent(e);
    if (!cid) { status.textContent = 'Empty / line'; return; }
    const reg = sheet.regionById[cid];
    try {
      if (mode === 'recolor') {
        const data = await api('/api/recolor', { cellIds: [cid], paletteIndex: selectedColor });
        applySheet(data);
        status.textContent = `Cell ${cid} → color ${sheet.labels[selectedColor]}`;
      } else if (mode === 'absorb') {
        const data = await api('/api/absorb', { cellId: cid });
        applySheet(data);
        status.textContent = `Absorb ${data.absorbed} → ${data.into}. Save will rebuild outlines.`;
        await reloadMaps();
      } else if (mode === 'merge') {
        if (!mergeFromCell) {
          mergeFromCell = cid;
          status.textContent = `Source ${cid}. Click the target cell.`;
        } else if (mergeFromCell === cid) {
          mergeFromCell = null;
          status.textContent = 'Selection cleared.';
        } else {
          const data = await api('/api/merge', { srcIds: [mergeFromCell], intoId: cid });
          mergeFromCell = null;
          applySheet(data);
          status.textContent = `Merge ${data.merged.join(',')} → ${data.into}`;
          await reloadMaps();
        }
      }
    } catch (err) {
      status.textContent = 'Error: ' + err.message;
    }
  });

  document.getElementById('undo').addEventListener('click', async () => {
    try {
      const data = await api('/api/undo', {});
      applySheet(data);
      await reloadMaps();
      status.textContent = 'Undo';
    } catch (err) { status.textContent = err.message; }
  });

  document.getElementById('save').addEventListener('click', async () => {
    status.textContent = 'Saving and exporting…';
    try {
      const data = await api('/api/save', { refresh: true });
      const sheet2 = await api('/api/sheet');
      applySheet(sheet2);
      await reloadMaps();
      status.textContent = `Saved. Cells ${data.cells}, colors ${data.colors}` +
        (data.backup ? `\nbackup: ${data.backup}` : '');
    } catch (err) { status.textContent = 'Error: ' + err.message; }
  });

  document.getElementById('applyRgb').addEventListener('click', async () => {
    try {
      const data = await api('/api/set_swatch', { paletteIndex: selectedColor, rgb: fromHex(pickRgb.value) });
      applySheet(data);
      status.textContent = `Swatch RGB ${sheet.labels[selectedColor]} updated`;
    } catch (err) { status.textContent = err.message; }
  });

  document.getElementById('mergeColor').addEventListener('click', async () => {
    if (mergeTargetColor === null) {
      status.textContent = 'Shift+click a target swatch, then this button (merge selected → target).';
      return;
    }
    try {
      const data = await api('/api/merge_colors', { srcIndex: selectedColor, dstIndex: mergeTargetColor });
      selectedColor = Math.min(selectedColor, data.colors - 1);
      mergeTargetColor = null;
      applySheet(data);
      status.textContent = 'Colors merged. Save will refresh print files.';
    } catch (err) { status.textContent = err.message; }
  });

  ['showLines','showNumbers','showFill'].forEach(id => {
    document.getElementById(id).addEventListener('change', render);
  });

  boot().catch(err => { status.textContent = 'Boot: ' + err.message; });
})();
</script>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------


def make_handler(editor: SheetEditor):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args) -> None:
            sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

        def _send(self, code: int, body: bytes, content_type: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, obj: dict) -> None:
            raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self._send(code, raw, "application/json; charset=utf-8")

        def _read_json(self) -> dict:
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0:
                return {}
            return json.loads(self.rfile.read(n).decode("utf-8"))

        def do_GET(self) -> None:  # noqa: N802
            path = unquote(urlparse(self.path).path)
            try:
                if path in ("/", "/edit", "/edit.html"):
                    html = EDITOR_HTML.replace("__SLUG__", editor.folder.name)
                    self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")
                    return
                if path == "/api/sheet":
                    self._json(200, editor.summary())
                    return
                if path.startswith("/asset/"):
                    name = path[len("/asset/") :]
                    if "/" in name or ".." in name:
                        self._json(400, {"error": "bad asset"})
                        return
                    # live maps from memory for id/alpha when dirty? Prefer disk;
                    # after absorb we rewrite npy in memory only — serve live id map.
                    if name == "cell_ids.png":
                        labels = editor.labels.astype(np.uint32)
                        id_rgb = np.stack(
                            [labels & 255, (labels >> 8) & 255, (labels >> 16) & 255],
                            axis=-1,
                        ).astype(np.uint8)
                        from io import BytesIO

                        buf = BytesIO()
                        Image.fromarray(id_rgb).save(buf, format="PNG")
                        self._send(200, buf.getvalue(), "image/png")
                        return
                    if name == "line_alpha.png":
                        disk = editor.folder / "line_alpha.png"
                        if disk.exists() and not editor.dirty_lines:
                            self._send(200, disk.read_bytes(), "image/png")
                            return
                        if editor._preview_alpha is None:
                            editor._preview_alpha = render_lines(
                                editor.labels.astype(np.int32),
                                editor.ink,
                                editor.line_width,
                                supersample=2,
                                edge_softness=editor.line_softness,
                                use_source_ink=editor.use_source_ink,
                                source_ink_strength=editor.source_ink_strength,
                            )
                        from io import BytesIO

                        buf = BytesIO()
                        Image.fromarray(editor._preview_alpha).save(buf, format="PNG")
                        self._send(200, buf.getvalue(), "image/png")
                        return
                    file_path = editor.folder / name
                    if not file_path.exists():
                        self._json(404, {"error": "missing"})
                        return
                    ctype = "image/png" if name.endswith(".png") else "application/octet-stream"
                    self._send(200, file_path.read_bytes(), ctype)
                    return
                self._json(404, {"error": "not found"})
            except Exception as exc:  # noqa: BLE001
                self._json(500, {"error": str(exc)})

        def do_POST(self) -> None:  # noqa: N802
            path = unquote(urlparse(self.path).path)
            try:
                body = self._read_json()
                if path == "/api/recolor":
                    self._json(
                        200,
                        editor.recolor(
                            list(body.get("cellIds") or []),
                            int(body["paletteIndex"]),
                        ),
                    )
                    return
                if path == "/api/absorb":
                    into = body.get("intoId")
                    self._json(
                        200,
                        editor.absorb(int(body["cellId"]), None if into is None else int(into)),
                    )
                    return
                if path == "/api/merge":
                    self._json(
                        200,
                        editor.merge_cells(list(body.get("srcIds") or []), int(body["intoId"])),
                    )
                    return
                if path == "/api/merge_colors":
                    self._json(
                        200,
                        editor.merge_colors(int(body["srcIndex"]), int(body["dstIndex"])),
                    )
                    return
                if path == "/api/set_swatch":
                    self._json(
                        200,
                        editor.set_swatch(int(body["paletteIndex"]), list(body["rgb"])),
                    )
                    return
                if path == "/api/undo":
                    if not editor.undo():
                        self._json(400, {"error": "nothing to undo"})
                        return
                    self._json(200, editor.summary())
                    return
                if path == "/api/save":
                    self._json(
                        200,
                        editor.save(refresh=bool(body.get("refresh", True))),
                    )
                    return
                self._json(404, {"error": "not found"})
            except Exception as exc:  # noqa: BLE001
                self._json(400, {"error": str(exc)})

    return Handler


def serve(editor: SheetEditor, host: str, port: int, open_browser: bool) -> None:
    handler = make_handler(editor)
    httpd = ThreadingHTTPServer((host, port), handler)
    url = f"http://{host}:{port}/"
    print(f"Cell edit: {editor.folder}", flush=True)
    print(f"Open {url}", flush=True)
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nstop", flush=True)
        httpd.shutdown()


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path, help="results/<slug> or book/sheets/<slug>")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=DEFAULT_PORT)
    p.add_argument("--no-browser", action="store_true")
    p.add_argument("--recolor", help="CSV cell ids")
    p.add_argument("--color", type=int, help="palette index for --recolor")
    p.add_argument("--absorb", type=int, help="cell id to absorb into largest neighbor")
    p.add_argument("--into", type=int, help="optional target for --absorb")
    p.add_argument("--merge-color", nargs=2, type=int, metavar=("SRC", "DST"))
    p.add_argument("--set-rgb", nargs=4, metavar=("IDX", "R", "G", "B"))
    p.add_argument("--save", action="store_true", help="write to disk and refresh print/paint")
    p.add_argument("--no-refresh", action="store_true")
    args = p.parse_args()

    editor = SheetEditor(args.folder)
    did = False
    if args.recolor is not None:
        if args.color is None:
            raise SystemExit("--color required with --recolor")
        ids = [int(x) for x in args.recolor.split(",") if x.strip()]
        editor.recolor(ids, args.color)
        print(json.dumps(editor._cli_result({"recolored": ids, "color": args.color}), ensure_ascii=False), flush=True)
        did = True
    if args.absorb is not None:
        info = editor.absorb(args.absorb, args.into)
        print(
            json.dumps(
                editor._cli_result({"absorbed": info["absorbed"], "into": info["into"]}),
                ensure_ascii=False,
            ),
            flush=True,
        )
        did = True
    if args.merge_color is not None:
        src, dst = args.merge_color
        editor.merge_colors(src, dst)
        print(json.dumps(editor._cli_result({"mergedColors": [src, dst]}), ensure_ascii=False), flush=True)
        did = True
    if args.set_rgb is not None:
        idx, r, g, b = (int(x) for x in args.set_rgb)
        editor.set_swatch(idx, [r, g, b])
        print(json.dumps(editor._cli_result({"setRgb": [idx, r, g, b]}), ensure_ascii=False), flush=True)
        did = True
    if args.save:
        print("saving…", flush=True)
        print(
            json.dumps(
                editor.save(refresh=not args.no_refresh),
                ensure_ascii=False,
            ),
            flush=True,
        )
        did = True
    if did:
        return
    serve(editor, args.host, args.port, open_browser=not args.no_browser)


if __name__ == "__main__":
    main()
