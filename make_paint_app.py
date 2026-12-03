"""Build a standalone interactive paint-by-numbers HTML next to a result folder.

python make_paint_app.py results/umbrella-street
Opens locally: results/umbrella-street/paint.html
"""
from __future__ import annotations

import argparse
import base64
import json
from pathlib import Path

from repo_paths import repo_rel

LABELS = "123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Paint by Numbers — __TITLE__</title>
<style>
  :root {
    --bg: #f3efe6;
    --ink: #1c1a17;
    --panel: #fffdf8;
    --line: #d7d0c4;
    --accent: #b3392b;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; font-family: "Segoe UI", "Trebuchet MS", sans-serif;
    background:
      radial-gradient(circle at 20% 0%, #fff8e8 0%, transparent 45%),
      radial-gradient(circle at 90% 20%, #e8eef5 0%, transparent 40%),
      var(--bg);
    color: var(--ink);
  }
  main {
    max-width: 980px; margin: 0 auto; padding: 20px 16px 40px;
    display: grid; gap: 16px;
  }
  h1 { margin: 0; font-size: 1.45rem; font-weight: 700; letter-spacing: -.02em; }
  .sub { color: #5c564c; font-size: .95rem; }
  .layout {
    display: grid; gap: 16px;
    grid-template-columns: minmax(0, 1fr) 220px;
  }
  @media (max-width: 800px) { .layout { grid-template-columns: 1fr; } }
  .stage {
    background: var(--panel); border: 1px solid var(--line); border-radius: 14px;
    padding: 12px; box-shadow: 0 10px 30px rgba(40,30,10,.06);
  }
  canvas {
    display: block; width: 100%; height: auto; touch-action: manipulation;
    border-radius: 8px; background: #fff; cursor: crosshair;
  }
  .side {
    background: var(--panel); border: 1px solid var(--line); border-radius: 14px;
    padding: 14px; display: grid; gap: 12px; align-content: start;
  }
  .palette {
    display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px;
  }
  .swatch {
    aspect-ratio: 1; border-radius: 10px; border: 2px solid #2a2a2a;
    cursor: pointer; position: relative; font-weight: 700; color: #fff;
    text-shadow: 0 1px 2px rgba(0,0,0,.55); display: grid; place-items: center;
  }
  .swatch[aria-pressed="true"] { outline: 3px solid var(--accent); outline-offset: 2px; }
  .swatch .count {
    position: absolute; right: 4px; bottom: 3px; font-size: .65rem;
    background: rgba(0,0,0,.35); padding: 1px 4px; border-radius: 6px;
  }
  button, select {
    font: inherit; border-radius: 10px; border: 1px solid var(--line);
    background: #fff; padding: 8px 10px; cursor: pointer;
  }
  button.primary { background: var(--accent); color: #fff; border-color: #8e2a1f; }
  .status { min-height: 1.3em; font-size: .92rem; color: #4d473e; }
  .row { display: flex; gap: 8px; flex-wrap: wrap; }
  label.chk { display: flex; gap: 8px; align-items: center; font-size: .92rem; }
</style>
</head>
<body>
<main>
  <div>
    <h1>__TITLE__</h1>
    <div class="sub">Pick a color in the legend and click cells with that number. Progress is saved in the browser.</div>
  </div>
  <div class="layout">
    <div class="stage">
      <canvas id="canvas" width="__WIDTH__" height="__HEIGHT__" aria-label="Coloring canvas"></canvas>
    </div>
    <aside class="side">
      <div class="status" id="status">Loading…</div>
      <div class="palette" id="palette"></div>
      <label class="chk"><input type="checkbox" id="outlines" checked> Show outlines</label>
      <label class="chk"><input type="checkbox" id="numbers" checked> Show numbers</label>
      <div class="row">
        <button type="button" id="hint">Highlight selected color</button>
        <button type="button" id="reset">Reset</button>
      </div>
      <a id="printLink" href="print_page.png" target="_blank">Open print sheet</a>
    </aside>
  </div>
</main>
<script type="application/json" id="data">__DATA__</script>
<script>
(() => {
  const data = JSON.parse(document.getElementById('data').textContent);
  const canvas = document.getElementById('canvas');
  const ctx = canvas.getContext('2d', { willReadFrequently: true });
  const status = document.getElementById('status');
  const paletteEl = document.getElementById('palette');
  const outlines = document.getElementById('outlines');
  const numbers = document.getElementById('numbers');
  const storageKey = 'paint:' + data.id;
  let selected = 0;
  let painted = new Set(JSON.parse(localStorage.getItem(storageKey) || '[]'));
  let ids, alpha, ready = false, hint = false;

  const load = src => new Promise((resolve, reject) => {
    const im = new Image(); im.onload = () => resolve(im); im.onerror = reject; im.src = src;
  });
  const pixels = (im, w, h) => {
    const c = document.createElement('canvas'); c.width = w; c.height = h;
    const x = c.getContext('2d', { willReadFrequently: true });
    x.drawImage(im, 0, 0); return x.getImageData(0, 0, w, h).data;
  };

  data.palette.forEach((rgb, i) => {
    const b = document.createElement('button');
    b.type = 'button'; b.className = 'swatch'; b.style.background = `rgb(${rgb})`;
    b.textContent = data.labels[i];
    b.dataset.index = i;
    b.setAttribute('aria-pressed', i === selected ? 'true' : 'false');
    const count = document.createElement('span'); count.className = 'count'; count.dataset.count = i;
    b.appendChild(count);
    b.addEventListener('click', () => {
      selected = i; hint = false;
      [...paletteEl.children].forEach((el, j) => el.setAttribute('aria-pressed', j === i ? 'true' : 'false'));
      render();
    });
    paletteEl.appendChild(b);
  });

  function remainingFor(colorIndex) {
    let total = 0, done = 0;
    for (const r of data.regions) {
      if (r.paletteIndex !== colorIndex) continue;
      total++;
      if (painted.has(r.id)) done++;
    }
    return { total, done };
  }

  function updateCounts() {
    paletteEl.querySelectorAll('[data-count]').forEach(el => {
      const { total, done } = remainingFor(Number(el.dataset.count));
      el.textContent = `${done}/${total}`;
    });
  }

  function save() {
    localStorage.setItem(storageKey, JSON.stringify([...painted]));
  }

  function render() {
    if (!ready) return;
    const img = ctx.createImageData(data.width, data.height);
    const px = img.data;
    const showLines = outlines.checked;
    for (let i = 0; i < ids.length; i++) {
      const id = ids[i], p = i * 4;
      const region = data.regionById[id];
      let fill = [255, 255, 255];
      if (region) {
        const paintedCell = painted.has(id);
        const isSelectedColor = region.paletteIndex === selected;
        if (paintedCell) fill = data.palette[region.paletteIndex];
        else if (hint && isSelectedColor) fill = [255, 236, 180];
      }
      const a = showLines ? alpha[i] / 255 : 0;
      const lr = data.lineRgb || [130, 130, 132];
      px[p] = Math.round(fill[0] * (1 - a) + lr[0] * a);
      px[p + 1] = Math.round(fill[1] * (1 - a) + lr[1] * a);
      px[p + 2] = Math.round(fill[2] * (1 - a) + lr[2] * a);
      px[p + 3] = 255;
    }
    ctx.putImageData(img, 0, 0);
    if (numbers.checked) {
      ctx.save();
      ctx.fillStyle = '#666';
      const base = Math.max(18, Math.round(data.width / 56));
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      for (const r of data.regions) {
        if (painted.has(r.id)) continue;
        if (selected !== null && r.paletteIndex !== selected && hint) continue;
        const size = Math.max(14, Math.min(base, Math.round((r.maxInteriorRadius || 14) * 1.45)));
        ctx.font = `600 ${size}px Segoe UI, sans-serif`;
        ctx.fillText(data.labels[r.paletteIndex], r.anchor[0] + .5, r.anchor[1] + .5);
      }
      ctx.restore();
    }
    const done = painted.size;
    const rem = remainingFor(selected);
    status.textContent = `Filled ${done} of ${data.regions.length} · color ${data.labels[selected]}: ${rem.done}/${rem.total}`;
    updateCounts();
  }

  canvas.addEventListener('click', e => {
    if (!ready) return;
    const rect = canvas.getBoundingClientRect();
    const x = Math.min(data.width - 1, Math.max(0, Math.floor((e.clientX - rect.left) * data.width / rect.width)));
    const y = Math.min(data.height - 1, Math.max(0, Math.floor((e.clientY - rect.top) * data.height / rect.height)));
    const i = y * data.width + x;
    if (outlines.checked && alpha[i] >= 128) {
      status.textContent = 'That is a line. Click inside a cell.';
      return;
    }
    const id = ids[i];
    const region = data.regionById[id];
    if (!region) return;
    if (region.paletteIndex !== selected) {
      status.textContent = `This cell is color ${data.labels[region.paletteIndex]}; selected is ${data.labels[selected]}.`;
      return;
    }
    painted.add(id);
    save();
    render();
  });

  outlines.addEventListener('change', render);
  numbers.addEventListener('change', render);
  document.getElementById('hint').addEventListener('click', () => { hint = !hint; render(); });
  document.getElementById('reset').addEventListener('click', () => {
    if (!confirm('Reset the whole coloring?')) return;
    painted = new Set(); save(); hint = false; render();
  });

  Promise.all([load(data.ids), load(data.alpha)]).then(([idImg, alphaImg]) => {
    const raw = pixels(idImg, data.width, data.height);
    const a = pixels(alphaImg, data.width, data.height);
    ids = new Uint32Array(data.width * data.height);
    alpha = new Uint8Array(ids.length);
    for (let i = 0; i < ids.length; i++) {
      ids[i] = raw[i * 4] + (raw[i * 4 + 1] << 8) + (raw[i * 4 + 2] << 16);
      alpha[i] = a[i * 4];
    }
    ready = true;
    render();
  }).catch(() => { status.textContent = 'Failed to load cell maps.'; });
})();
</script>
</body>
</html>
"""


def embed(path: Path) -> str:
    mime = "image/png"
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def build(folder: Path, title: str) -> Path:
    meta = json.loads((folder / "regions.json").read_text(encoding="utf-8"))
    labels = list(LABELS[: len(meta["palette"])])
    region_by_id = {0: None}
    compact_regions = []
    for r in meta["regions"]:
        compact_regions.append(
            {
                "id": r["id"],
                "paletteIndex": r["paletteIndex"],
                "anchor": r["anchor"],
                "maxInteriorRadius": r.get("maxInteriorRadius", 12),
            }
        )
        region_by_id[r["id"]] = {
            "paletteIndex": r["paletteIndex"],
            "anchor": r["anchor"],
            "maxInteriorRadius": r.get("maxInteriorRadius", 12),
        }

    # Prefer external assets when opening as file:// may block; embed for reliability.
    payload = {
        "id": repo_rel(folder) or folder.name,
        "title": title,
        "width": meta["stats"]["width"],
        "height": meta["stats"]["height"],
        "palette": meta["palette"],
        "labels": labels,
        "regions": compact_regions,
        "regionById": {str(k): v for k, v in region_by_id.items() if k},
        "ids": embed(folder / "cell_ids.png"),
        "alpha": embed(folder / "line_alpha.png"),
    }
    # regionById as object with numeric keys via JS: rebuild from regions for simplicity
    html = (
        TEMPLATE.replace("__TITLE__", title)
        .replace("__WIDTH__", str(payload["width"]))
        .replace("__HEIGHT__", str(payload["height"]))
        .replace(
            "__DATA__",
            json.dumps(
                {
                    "id": payload["id"],
                    "width": payload["width"],
                    "height": payload["height"],
                    "palette": payload["palette"],
                    "labels": payload["labels"],
                    "lineRgb": meta.get("stats", {}).get("lineRgb", [130, 130, 132]),
                    "regions": payload["regions"],
                    "regionById": {
                        r["id"]: {
                            "paletteIndex": r["paletteIndex"],
                            "anchor": r["anchor"],
                            "maxInteriorRadius": r.get("maxInteriorRadius", 12),
                        }
                        for r in compact_regions
                    },
                    "ids": payload["ids"],
                    "alpha": payload["alpha"],
                },
                ensure_ascii=False,
                separators=(",", ":"),
            ),
        )
    )
    out = folder / "paint.html"
    out.write_text(html, encoding="utf-8")
    return out


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--title", default="Paint by Numbers")
    args = p.parse_args()
    out = build(args.folder, args.title)
    print(out)


if __name__ == "__main__":
    main()
