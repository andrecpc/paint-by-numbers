# AGENTS.md — instructions for AI coding agents

Working copy: **`prototype_v3`**.

Sibling folders such as `prototype` / `prototype_v2` may exist as backups — **do not modify them** unless the user explicitly asks.

---

## Product goal

Build a **paint-by-numbers** coloring book:

1. Input: illustration with clean `#000` outlines (often Gemini, or hand-inked).
2. Pipeline segments closed color cells and places numbers.
3. Output: `paint.html` + print assets.
4. Approved sheets assemble into a 4-PDF print package.

---

## Hard repo boundaries

| Do | Do not without asking |
|----|------------------------|
| Work inside `prototype_v3` | Touch backup sibling folders |
| Put experiments in `results/` | Treat `results/` as the book canon |
| Import into `book/sheets/` | Write PDFs into `results/print_book` (obsolete) |
| Edit `BOOK_ORDER` / `TITLES` in `make_print_book.py` | Commit secrets or casually delete user results |
| Update prompts in `sources/gemini_generated/` | Commit `.venv/` / `.deps/` |

**Book canon:** `book/sheets/<slug>/`  
**Pipeline drafts:** `results/`  
**Print PDFs:** `book/print/`

---

## Main commands

Prefer `.venv\Scripts\python.exe` from the project root.

### One sheet

```text
python run_standard.py <INPUT> --out results/<slug>-2k --colors 16 --ink-mode outline
```

- For Gemini / author black contours: **`--ink-mode outline` is required**.
- `--out` must not exist yet.
- After success, check `compare.png`, `paint.html`, `stats.json` (`cells`, `inkMode`).

### Manual cell edit (level A)

```text
python cell_edit.py book/sheets/<slug>
```

Opens `http://127.0.0.1:8765`: recolor / absorb / merge cells, palette merge, Save → `export_print` + `paint.html`.  
First-Save rollback: `book/edit_rollback/<slug>_<stamp>/`.

### Into the book

```text
python make_print_book.py --import-slugs <slug>-2k
# edit TITLES + BOOK_ORDER in make_print_book.py
python make_print_book.py
```

Import flags:

- `--move-import` — move from `results/` (do not copy)
- `--overwrite-import` — replace an existing slug in `book/sheets/`
- `--import-book-order` — all slugs from `BOOK_ORDER`
- `--import-only` — import only, skip PDF build

### Build PDFs

```text
python make_print_book.py
```

Contents and palette indexes are multi-page when needed — every sheet must appear. Do not return a truncated single-page TOC.

Print outputs (English filenames):

- `0_cover_COLOR.pdf`
- `1_pages_BW.pdf` (starts with contents; B&W art pages)
- `2_answers_COLOR.pdf`
- `3_palettes_COLOR.pdf`
- `HOW_TO_PRINT.txt`, `CHECKLIST.txt`, `BOOK_REPORT.md`

---

## Pipeline (how it works)

`run_standard.py` roughly:

1. Scale to ~2K long side (`sources/_2k` cache if present).
2. `build_cells.py` — segmentation, palette, lines.
3. `find_lost_detail.py` — lost-detail mask.
4. Optional second `build_cells` with `--protect-mask` (`*-pass1` folder).
5. `carve_micro_details.py` — micro accents as separate cells.
6. `compact_palette.py` — near-merge + prune tiny area colors.
7. `export_print.py` + `make_paint_app.py` + `compare.png`.

For Gemini masters, outlines come from the source (`--use-source-ink` in outline mode).

Book-wide palette pass: `python compact_palette.py --book` (rollback under `book/palette_rollback/`).

---

## Prompts and image quality

- Canonical base: `sources/gemini_generated/PROMPT_v6_clean_ink.md`
- Subject packs: `PROMPTS_*.md` in the same folder
- Closed-cell visual rules: `closed_color_cells_guide.md`

v6 balance:

- no micro-noise (crumbs, needles, ant-grids, micro-petals)
- no empty monolith walls/floors — medium shapes
- regions roughly ≥ 24–40 px on ~1800×2400; target ~140–220 cells
- outlines **thin single** pure `#000` (~2–4 px @2K), no AA gray halo, no thick ribbons
- fills not black (shadows = indigo/navy, etc.)
- portrait 3:4

When writing new prompts, keep the **full** FEELING → Subject → MEDIUM-RICH → CLEAN INK → Size → Color → DO NOT INCLUDE format.

---

## Book (`make_print_book.py`)

- Sheet source: **only** `book/sheets/`
- If a `BOOK_ORDER` slug exists in `results/` but not in `book/sheets/`, the script may auto-copy on build
- On add: `TITLES[slug]` (English human name) + append to `BOOK_ORDER`

---

## Windows / shell

- PowerShell; for long batches log to a file; request elevated permissions if the sandbox blocks I/O
- No interactive git (`-i` forbidden)
- Commits only when the user asks

---

## Checklist before saying “done” on a sheet

1. `stats.json`: `inkMode == outline`, has `cells`
2. Has `paint.html` and `compare.png`
3. If “into the book” — slug in `book/sheets/`, in `TITLES` and `BOOK_ORDER`, PDFs rebuilt in `book/print/`
4. Contents / palettes list **all** sheets (not truncated)

---

## Key file map

```
prototype_v3/
  README.md                 # humans
  AGENTS.md                 # agents (this file)
  run_standard.py           # pipeline entry
  make_print_book.py        # book + TITLES/BOOK_ORDER
  build_cells.py
  export_print.py
  make_paint_app.py
  cell_edit.py              # manual cell edit (A)
  sources/gemini_generated/ # prompts + book source images
  results/                  # drafts
  book/sheets/              # canon
  book/print/               # PDFs
```
