# Homemade AI Paint-by-Numbers

Turn an illustration with clean black outlines into numbered cells, an interactive browser coloring page, and a print-ready book (4 PDFs).

Working folder: **`prototype_v3`**.

---

## What you get

1. Input: flat-color illustration with pure `#000` outlines (often Gemini, or hand-inked in Photoshop).
2. `run_standard.py` segments closed color cells, assigns numbers, builds a palette.
3. Outputs per sheet: `paint.html`, outlines/color previews, print assets.
4. Approved sheets live in `book/sheets/` and assemble into PDFs via `make_print_book.py`.

---

## Quick start

```powershell
cd path\to\prototype_v3

python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt

.\.venv\Scripts\python.exe run_standard.py `
  sources\gemini_generated\Gemini_Generated_Image_XXXX.jfif `
  --out results\my-sheet-2k `
  --colors 16 `
  --ink-mode outline
```

Open `results\my-sheet-2k\paint.html` and `compare.png`.

For Gemini / author black contours, **`--ink-mode outline` is required**.

---

## Folder map

| Path | Role |
|------|------|
| `run_standard.py` | Main pipeline entry |
| `build_cells.py` / `cell_engine.py` | Segmentation |
| `find_lost_detail.py` | Lost-detail mask for a second pass |
| `carve_micro_details.py` | Micro accents as separate cells |
| `compact_palette.py` | Near-merge + tiny-area prune |
| `export_print.py` | Numbered print sheet |
| `make_paint_app.py` | Interactive `paint.html` |
| `cell_edit.py` | Manual cell editor (recolor / absorb / merge) |
| `make_print_book.py` | Book PDFs + `BOOK_ORDER` / `TITLES` |
| `sources/gemini_generated/` | Source images + Gemini prompts |
| `results/` | Pipeline drafts (not the book canon) |
| `book/sheets/<slug>/` | Canonical sheets in the current book |
| `book/print/` | Print PDFs + instructions |
| `closed_color_cells_guide.md` | Closed-cell illustration rules |
| `AGENTS.md` | Instructions for AI coding agents |

---

## Typical workflow

### 1. Prompt / art

Canonical prompt base: `sources/gemini_generated/PROMPT_v6_clean_ink.md`.

Target (~1800×2400 portrait): about **140–220** medium cells, thin pure `#000` outlines, no micro-noise, no empty monoliths, shadows not black fills.

### 2. Pipeline one sheet

```text
python run_standard.py <INPUT> --out results/<slug>-2k --colors 16 --ink-mode outline
```

`--out` must not already exist. Check `stats.json` (`inkMode`, `cells`), `compare.png`, `paint.html`.

### 3. Optional manual edit

```text
python cell_edit.py book/sheets/<slug>
```

Opens `http://127.0.0.1:8765`. Save refreshes print + `paint.html`.

### 4. Into the book

```text
python make_print_book.py --import-slugs <slug>-2k
# edit TITLES + BOOK_ORDER in make_print_book.py
python make_print_book.py
```

Useful flags: `--move-import`, `--overwrite-import`, `--import-only`.

### 5. Print package (`book/print/`)

| File | Contents |
|------|----------|
| `0_cover_COLOR.pdf` | Color cover |
| `1_pages_BW.pdf` | Contents + B&W numbered pages (single-sided) |
| `2_answers_COLOR.pdf` | Color answer thumbnails |
| `3_palettes_COLOR.pdf` | Cut-out palettes |
| `HOW_TO_PRINT.txt` | Print shop notes |
| `CHECKLIST.txt` / `BOOK_REPORT.md` | QA |

Left coil margin is already ~16 mm.

---

## Current book

43 sheets listed in `BOOK_ORDER` inside `make_print_book.py` (titles in English).

---

## Requirements

- Python 3.10+ recommended
- See `requirements.txt`
- Prefer `.venv\Scripts\python.exe` on Windows

Do not commit secrets, `.venv/`, or `.deps/`.
