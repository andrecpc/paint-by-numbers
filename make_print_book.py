"""Build print package: 4 PDFs + instructions.

Book sheet source: book/sheets/<slug>/
Pipeline drafts stay in results/.

python make_print_book.py
python make_print_book.py --import-slugs gemini-abc123-2k
python make_print_book.py --day 2026-11-15

Output in book/print/:
  0_cover_COLOR.pdf
  1_pages_BW.pdf
  2_answers_COLOR.pdf
  3_palettes_COLOR.pdf
  HOW_TO_PRINT.txt
  CHECKLIST.txt
  preview/
"""
from __future__ import annotations

import argparse
import json
import shutil
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as pdfcanvas

from export_print import LABELS, load_font, number_font_size, palette_labels

ROOT = Path(__file__).parent
RESULTS = ROOT / "results"
BOOK_SHEETS = ROOT / "book" / "sheets"
OUT = ROOT / "book" / "print"
PREVIEW = OUT / "preview"

# TOC layout (mm).
TOC_Y0 = 255.0
TOC_Y_MIN = 20.0
TOC_STEP = 8.4
PALETTE_TOC_Y0 = 246.0
PALETTE_TOC_Y_MIN = 24.0
PALETTE_TOC_STEP = 7.2

# --- page layout (mm) ---
PAGE_W = 210.0
PAGE_H = 297.0
LEFT = 16.0   # binding margin (coil)
RIGHT = 12.0
TOP = 8.0
BOTTOM = 10.0
HEADER_H = 14.0
FOOTER_H = 10.0
ART_X = LEFT
ART_Y = BOTTOM + FOOTER_H
ART_W = PAGE_W - LEFT - RIGHT
ART_H = PAGE_H - TOP - HEADER_H - ART_Y
PT = 72.0 / 25.4
PX = 5.0  # preview PNG scale

BOOK_TITLE = "Homemade AI Paint-by-Numbers"
BOOK_SUB = "page by page"
MECHANIC = "paint by numbers"

# Human-readable sheet titles (only current book + a few legacy keys).
TITLES: dict[str, str] = {
    "greenhouse-2k": "Greenhouse in the Rain",
    "gemini-1box-2k": "Cafe by the Canal",
    "gemini-cqvq-2k": "Night Street",
    "gemini-e84eiw-2k": "Whale in the Clouds",
    "gemini-5a4qzd-2k": "Night Onsen",
    "gemini-7coh5y-2k": "Pottery Studio",
    "gemini-fxmarw-2k": "Bosch Garden",
    "gemini-abxqzu-2k": "Paella",
    "gemini-60ijpd-2k": "Morning Bedroom",
    "gemini-i8b0e9-2k": "Rabbit on the Train",
    "gemini-apg99h-2k": "Sea Buckthorn",
    "gemini-3kbi9b-2k": "Night Side Table",
    "gemini-egen4d-2k": "Santorini",
    "gemini-w86kol-2k": "Sneaker Vase",
    "gemini-3udj0f-2k": "Still Life with Light",
    "gemini-fq0oz6-2k": "Artist's Desk",
    "gemini-j9q5fy-2k": "Flower Bouquet",
    "gemini-9sg5f1-2k": "Night Pottery",
    "gemini-l0kd41-2k": "Medieval Kitchen",
    "gemini-jx08xv-2k": "Schoolgirl at Sunset",
    "gemini-qmtuwn-2k": "Gothic Library",
    "gemini-k8logd-2k": "Black Cat",
    "gemini-j2eorn-2k": "Cat in the Kitchen",
    "gemini-kvoys0-2k": "Star in the Palm",
    "gemini-kwh9f1-2k": "Blue Door",
    "gemini-yn0360-2k": "Breakfast Icons",
    "gemini-m9des8-2k": "Breakfast on Checks",
    "gemini-ccay63-2k": "Cat and Banana",
    "gemini-pdr9nw-2k": "Egg on a String",
    "gemini-hms970-2k": "Paper Boat",
    "gemini-qmku6l-2k": "Winter Fisherman",
    "gemini-bztg93-2k": "Glossy Mosaic",
    "gemini-epcfkf-2k": "Ocean Hair",
    "gemini-m4158x-2k": "Skyscrapers from Below",
    "gemini-elgzp1-2k": "House in the Snow",
    "gemini-5g6b9x-2k": "Night Fountain",
    "gemini-gfc46i-2k": "Sakura Patterns",
    "gemini-49oyeu-2k": "Branch and Moon",
    "gemini-24a0os-2k": "Coffee Still Life",
    "gemini-3wik56-2k": "Sushi and Fuji",
    "gemini-8ciwo3-2k": "Goose with Headphones",
    "gemini-puox5c-2k": "Coastal Train",
    "peeinr-2k": "Skeleton in Moss",
}

# Curated book order.
BOOK_ORDER = [
    "greenhouse-2k",
    "gemini-1box-2k",
    "gemini-cqvq-2k",
    "gemini-e84eiw-2k",
    "gemini-5a4qzd-2k",
    "gemini-7coh5y-2k",
    "gemini-fxmarw-2k",
    "gemini-abxqzu-2k",
    "gemini-60ijpd-2k",
    "gemini-i8b0e9-2k",
    "gemini-apg99h-2k",
    "gemini-3kbi9b-2k",
    "gemini-egen4d-2k",
    "gemini-w86kol-2k",
    "gemini-3udj0f-2k",
    "gemini-fq0oz6-2k",
    "gemini-j9q5fy-2k",
    "gemini-9sg5f1-2k",
    "gemini-l0kd41-2k",
    "gemini-jx08xv-2k",
    "gemini-qmtuwn-2k",
    "gemini-k8logd-2k",
    "gemini-j2eorn-2k",
    "gemini-kvoys0-2k",
    "gemini-kwh9f1-2k",
    "gemini-yn0360-2k",
    "gemini-m9des8-2k",
    "gemini-ccay63-2k",
    "gemini-pdr9nw-2k",
    "gemini-hms970-2k",
    "gemini-qmku6l-2k",
    "gemini-bztg93-2k",
    "gemini-epcfkf-2k",
    "gemini-m4158x-2k",
    "gemini-elgzp1-2k",
    "gemini-5g6b9x-2k",
    "gemini-gfc46i-2k",
    "gemini-49oyeu-2k",
    "gemini-24a0os-2k",
    "gemini-3wik56-2k",
    "gemini-8ciwo3-2k",
    "gemini-puox5c-2k",
    "peeinr-2k",
]

_FONTS_READY = False


def ensure_fonts() -> None:
    global _FONTS_READY
    if _FONTS_READY:
        return
    pdfmetrics.registerFont(TTFont("Arial", r"C:\Windows\Fonts\arial.ttf"))
    pdfmetrics.registerFont(TTFont("Arial-Bold", r"C:\Windows\Fonts\arialbd.ttf"))
    for candidate in (
        r"C:\Windows\Fonts\seguisym.ttf",
        r"C:\Windows\Fonts\SegoeIcons.ttf",
        r"C:\Windows\Fonts\symbol.ttf",
    ):
        if Path(candidate).exists():
            try:
                pdfmetrics.registerFont(TTFont("Scissors", candidate))
                break
            except Exception:
                continue
    _FONTS_READY = True


def rgb_to_hex(rgb: list[int] | tuple[int, int, int]) -> str:
    r, g, b = (int(rgb[0]), int(rgb[1]), int(rgb[2]))
    return f"#{r:02X}{g:02X}{b:02X}"


def _wrap(text: str, width_mm: float, size_pt: float) -> list[str]:
    ensure_fonts()
    limit = width_mm / 0.352778
    words = text.split()
    lines, cur = [], ""
    for word in words:
        trial = (cur + " " + word).strip()
        if pdfmetrics.stringWidth(trial, "Arial", size_pt) <= limit:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


@dataclass
class Sheet:
    folder: Path
    slug: str
    title: str
    cells: int
    colors: int
    labels: list[str]
    palette: list[list[int]]
    line_image: Path
    color_image: Path
    min_r_px: float
    med_r_px: float  # median inradius (number readability)


def folder_day(folder: Path) -> date:
    for name in ("paint.html", "print_page.png", "stats.json"):
        path = folder / name
        if path.exists():
            return datetime.fromtimestamp(path.stat().st_mtime).date()
    return datetime.fromtimestamp(folder.stat().st_mtime).date()


def is_outline_result(folder: Path) -> bool:
    if folder.name.endswith("-pass1"):
        return False
    stats_path = folder / "stats.json"
    if not stats_path.exists():
        return False
    stats = json.loads(stats_path.read_text(encoding="utf-8"))
    if stats.get("inkMode") != "outline":
        return False
    return list(stats.get("lineRgb") or []) == [0, 0, 0]


def import_sheets_from_results(
    slugs: list[str],
    *,
    overwrite: bool = False,
    move: bool = False,
) -> list[Path]:
    """Move or copy finished runs from results/ into book/sheets/."""
    BOOK_SHEETS.mkdir(parents=True, exist_ok=True)
    done: list[Path] = []
    for name in slugs:
        src = RESULTS / name
        dst = BOOK_SHEETS / name
        if not src.is_dir():
            if dst.is_dir() and is_outline_result(dst):
                print(f"  already in book (missing in results): {name}", flush=True)
                done.append(dst)
                continue
            raise SystemExit(f"Missing results/{name}")
        if not is_outline_result(src):
            raise SystemExit(f"Not an outline result: {name}")
        if dst.exists():
            if not overwrite:
                print(f"  already in book: {name}", flush=True)
                done.append(dst)
                continue
            shutil.rmtree(dst)
        verb = "moving" if move else "copying"
        print(f"  {verb} into book/sheets: {name}", flush=True)
        if move:
            shutil.move(str(src), str(dst))
        else:
            shutil.copytree(src, dst)
        done.append(dst)
    return done


def discover(day: date | None, slugs: list[str] | None = None) -> list[Path]:
    """Curated BOOK_ORDER or explicit --slugs. Source: book/sheets/."""
    wanted = list(slugs) if slugs else list(BOOK_ORDER)
    ordered: list[Path] = []
    for name in wanted:
        folder = BOOK_SHEETS / name
        if not folder.is_dir():
            # Auto-copy from results on first build / new sheet.
            src = RESULTS / name
            if src.is_dir() and is_outline_result(src):
                print(f"  book/sheets/{name} missing — copying from results/", flush=True)
                import_sheets_from_results([name])
                folder = BOOK_SHEETS / name
            else:
                raise SystemExit(
                    f"Missing book/sheets/{name}. "
                    f"Run the pipeline into results/, then: "
                    f"python make_print_book.py --import-slugs {name}"
                )
        if not is_outline_result(folder):
            raise SystemExit(f"Not an outline result: {name}")
        if day is not None and folder_day(folder) != day:
            # Curated keep-list is not filtered by day when slug is explicit.
            if slugs is None:
                continue
        ordered.append(folder)
    if not ordered and day is not None and slugs is None:
        # Fallback: same slugs without date filter.
        return discover(None, wanted)
    return ordered


def toc_rows_per_page(y0: float, y_min: float, step: float) -> int:
    return max(1, int((y0 - y_min) // step) + 1)


def contents_page_count(n_entries: int) -> int:
    """Two columns on each contents page."""
    rows = toc_rows_per_page(TOC_Y0, TOC_Y_MIN, TOC_STEP)
    per_page = rows * 2
    return max(1, (n_entries + per_page - 1) // per_page)


def build_line_sheet(folder: Path, cache: Path) -> Path:
    """White page + outlines + gray numbers (legend lives in palettes PDF)."""
    cache.mkdir(parents=True, exist_ok=True)
    out = cache / f"{folder.name}_line.png"
    meta = json.loads((folder / "regions.json").read_text(encoding="utf-8"))
    palette = meta["palette"]
    regions = meta["regions"]
    labels = palette_labels(len(palette))
    w = meta["stats"]["width"]
    h = meta["stats"]["height"]

    lines = Image.open(folder / "lines.png").convert("RGBA")
    page = Image.new("RGBA", (w, h), (255, 255, 255, 255))
    page.alpha_composite(lines)
    page = page.convert("RGB")
    draw = ImageDraw.Draw(page)
    ink = (90, 90, 90)
    font_cache: dict[int, ImageFont.ImageFont] = {}
    for region in regions:
        label = labels[region["paletteIndex"]]
        size = number_font_size(w, h, 1, float(region["maxInteriorRadius"]), 1.05)
        font = font_cache.get(size) or load_font(size)
        font_cache[size] = font
        ax, ay = region["anchor"]
        bbox = draw.textbbox((0, 0), label, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        draw.text((ax - tw / 2, ay - th / 2), label, fill=ink, font=font)
    page.save(out, optimize=True)
    return out


def load_sheet(folder: Path, cache: Path) -> Sheet:
    stats = json.loads((folder / "stats.json").read_text(encoding="utf-8"))
    legend_path = folder / "print_legend.json"
    if legend_path.exists():
        legend = json.loads(legend_path.read_text(encoding="utf-8"))
        labels = legend["labels"]
        palette = legend["palette"]
    else:
        meta = json.loads((folder / "regions.json").read_text(encoding="utf-8"))
        palette = meta["palette"]
        labels = palette_labels(len(palette))
    regions = json.loads((folder / "regions.json").read_text(encoding="utf-8"))["regions"]
    radii = sorted(float(r["maxInteriorRadius"]) for r in regions) or [0.0]
    min_r = radii[0]
    med_r = radii[len(radii) // 2]
    color = folder / "color_lined.png"
    if not color.exists():
        color = folder / "color.png"
    return Sheet(
        folder=folder,
        slug=folder.name,
        title=TITLES.get(folder.name, folder.name),
        cells=int(stats.get("cells", len(regions))),
        colors=int(stats.get("paletteColors", len(palette))),
        labels=labels,
        palette=palette,
        line_image=build_line_sheet(folder, cache),
        color_image=color,
        min_r_px=min_r,
        med_r_px=med_r,
    )


# --- ops: text/images in mm, Y up ---

def chrome_ops(title: str, page_no: int) -> list:
    """Title, frame, and page number only — no howto footer."""
    return [
        ("text", LEFT, PAGE_H - TOP - 5, title, 13, 0.22, "left"),
        ("text", PAGE_W - RIGHT, BOTTOM + 3.8, f"{page_no}", 12, 0.3, "right"),
        ("rect", ART_X, ART_Y, ART_W, ART_H, None, "#B5B5B5", 0.15),
    ]


def art_image_ops(image_path: Path) -> list:
    return [("image", str(image_path), ART_X, ART_Y, ART_W, ART_H)]


def page_ops(sheet: Sheet, page_no: int, pages: int) -> list:
    return chrome_ops(sheet.title, page_no) + art_image_ops(sheet.line_image)


def front_contents_pages(entries: list[tuple[int, str]]) -> list[list]:
    """Two-column TOC: sheet number + title."""
    if not entries:
        return [[("text", LEFT, PAGE_H - 22, "Contents", 18, 0.2, "left")]]
    rows = toc_rows_per_page(TOC_Y0, TOC_Y_MIN, TOC_STEP)
    per_page = rows * 2
    col_gap = 6.0
    col_w = (PAGE_W - LEFT - RIGHT - col_gap) / 2
    pages: list[list] = []
    for page_idx, start in enumerate(range(0, len(entries), per_page)):
        chunk = entries[start : start + per_page]
        heading = "Contents" if page_idx == 0 else "Contents (continued)"
        ops: list = [("text", LEFT, PAGE_H - 22, heading, 18, 0.2, "left")]
        mid = (len(chunk) + 1) // 2
        columns = [(LEFT, chunk[:mid]), (LEFT + col_w + col_gap, chunk[mid:])]
        for col_x, col_entries in columns:
            y = TOC_Y0
            for number, title in col_entries:
                ops.append(("text", col_x, y, f"{number:02d}", 9.5, 0.35, "left"))
                ops.append(("text", col_x + 12, y, title, 9.5, 0.22, "left"))
                y -= TOC_STEP
        pages.append(ops)
    return pages


def _cover_simple_house(
    cx: float,
    cy: float,
    scale: float,
    *,
    body_fill: str | None = None,
    roof_fill: str | None = None,
    door_fill: str | None = None,
    show_numbers: bool = False,
) -> list:
    """Tiny house: body / roof / door. cy is bottom of the body."""
    s = scale
    body_w, body_h = 16.0 * s, 14.0 * s
    roof_h = 10.0 * s
    dw, dh = 4.5 * s, 7.0 * s
    x0 = cx - body_w / 2
    y0 = cy
    stroke = "#222222"
    ops: list = [
        # body (1)
        (
            "poly",
            [
                (x0, y0),
                (x0 + body_w, y0),
                (x0 + body_w, y0 + body_h),
                (x0, y0 + body_h),
            ],
            [],
            body_fill,
            stroke,
            0.4,
        ),
        # roof (2)
        (
            "poly",
            [
                (x0 - 2.0 * s, y0 + body_h),
                (cx, y0 + body_h + roof_h),
                (x0 + body_w + 2.0 * s, y0 + body_h),
            ],
            [],
            roof_fill,
            stroke,
            0.4,
        ),
        # door (3)
        (
            "poly",
            [
                (cx - dw / 2, y0),
                (cx + dw / 2, y0),
                (cx + dw / 2, y0 + dh),
                (cx - dw / 2, y0 + dh),
            ],
            [],
            door_fill,
            stroke,
            0.35,
        ),
    ]
    if show_numbers:
        # numbers on parts: body=1, roof=2, door=3
        ops.append(("text", cx, y0 + body_h * 0.62, "1", 10, 0.18, "center", True))
        ops.append(("text", cx, y0 + body_h + roof_h * 0.38, "2", 9, 0.18, "center", True))
        ops.append(("text", cx, y0 + dh * 0.55, "3", 7, 0.18, "center", True))
    return ops


def _cover_howto_diagram(ox: float, oy: float) -> list:
    """Diagram: numbers on parts → palette → multi-color house."""
    ops: list = []
    box_w, box_h = 40.0, 50.0
    gap = 12.0
    c1, c2, c3 = "#E85D75", "#3D8B6E", "#F2C14E"  # body / roof / door

    def arrow(x0: float, y_mid: float) -> None:
        x1 = x0 + gap - 3.5
        ops.append(("line", x0, y_mid, x1, y_mid, "#666666", 0.4))
        ops.append(
            (
                "poly",
                [(x1, y_mid), (x1 - 4.5, y_mid + 2.2), (x1 - 4.5, y_mid - 2.2)],
                [],
                "#666666",
                None,
                0,
            )
        )

    def card_frame(x: float, y: float, step: str, caption: str) -> None:
        ops.append(
            (
                "poly",
                [(x, y), (x + box_w, y), (x + box_w, y + box_h), (x, y + box_h)],
                [],
                "#FFFFFF",
                "#444444",
                0.35,
            )
        )
        ops.append(("text", x + box_w / 2, y + box_h + 5, step, 8, 0.35, "center"))
        ops.append(("text", x + box_w / 2, y - 5.5, caption, 8, 0.28, "center"))

    house_cy = oy + 11

    # 1) outline with numbers 1/2/3
    card_frame(ox, oy, "1", "see the number")
    ops.extend(_cover_simple_house(ox + box_w / 2, house_cy, 1.0, show_numbers=True))

    arrow(ox + box_w + 1.5, oy + box_h / 2)

    # 2) palette
    px = ox + box_w + gap
    card_frame(px, oy, "2", "find the color")
    sw = 8.0
    colors = [(c1, "1"), (c2, "2"), (c3, "3")]
    total_w = 3 * sw + 2 * 3.5
    sx0 = px + (box_w - total_w) / 2
    sy = oy + 16
    for i, (hex_color, lab) in enumerate(colors):
        sx = sx0 + i * (sw + 3.5)
        ops.append(
            (
                "poly",
                [(sx, sy), (sx + sw, sy), (sx + sw, sy + sw), (sx, sy + sw)],
                [],
                hex_color,
                "#555555",
                0.2,
            )
        )
        ops.append(("text", sx + sw / 2, sy + sw + 5, lab, 9, 0.22, "center", True))

    arrow(px + box_w + 1.5, oy + box_h / 2)

    # 3) house filled by numbers
    qx = px + box_w + gap
    card_frame(qx, oy, "3", "fill it in")
    ops.extend(
        _cover_simple_house(
            qx + box_w / 2,
            house_cy,
            1.0,
            body_fill=c1,
            roof_fill=c2,
            door_fill=c3,
        )
    )
    return ops


def cover_ops(sheets: list[Sheet]) -> list:
    ops = []
    swatches = []
    for sheet in sheets:
        for rgb in sheet.palette:
            swatches.append(rgb_to_hex(rgb))
            if len(swatches) >= 24:
                break
        if len(swatches) >= 24:
            break
    if not swatches:
        swatches = ["#E8E8E8"]
    band = PAGE_H / len(swatches)
    stripe = 28
    for i, hex_color in enumerate(swatches):
        y = i * band
        ops.append(("poly", [(0, y), (stripe, y), (stripe, y + band + 0.4), (0, y + band + 0.4)], [], hex_color, None, 0))
    # Single title line (wraps as one headline if needed).
    ops.append(("wrap", 46, 228, BOOK_TITLE, 16, 0.16, 148, 7.2))
    n = len(sheets)
    word = "picture" if n % 10 == 1 and n % 100 != 11 else (
        "pictures" if 2 <= n % 10 <= 4 and not (12 <= n % 100 <= 14) else "pictures"
    )
    ops.append(("text", 46, 200, f"{n} {word} inside", 12, 0.3, "left"))
    ops.extend(_cover_howto_diagram(46, 100))
    return ops


def answer_sheets(indexed: list[tuple[int, Sheet]]) -> list[list]:
    """Dense 3×3 answer grid, left binding margin, no Answers header."""
    sheets_out: list[list] = []
    cols, rows = 3, 3
    per = cols * rows
    top = PAGE_H - 8.0
    bottom = 8.0
    gap_x, gap_y = 3.0, 3.0
    label_h = 6.5
    usable_w = PAGE_W - LEFT - RIGHT
    usable_h = top - bottom
    cell_w = (usable_w - (cols - 1) * gap_x) / cols
    cell_h = (usable_h - (rows - 1) * gap_y) / rows
    img_h = cell_h - label_h - 1.0
    img_w = img_h * (ART_W / ART_H)
    if img_w > cell_w:
        img_w = cell_w
        img_h = img_w * (ART_H / ART_W)

    for start in range(0, len(indexed), per):
        chunk = indexed[start : start + per]
        ops: list = []
        for i, (page_no, sheet) in enumerate(chunk):
            r, c = divmod(i, cols)
            cell_x = LEFT + c * (cell_w + gap_x)
            cell_top = top - r * (cell_h + gap_y)
            img_x = cell_x + (cell_w - img_w) / 2
            img_y = cell_top - label_h - img_h
            ops.append(
                ("text", cell_x, cell_top - 1.5, f"{page_no:02d}  {sheet.title}", 9, 0.22, "left", True)
            )
            ops.append(("image", str(sheet.color_image), img_x, img_y, img_w, img_h))
        sheets_out.append(ops)
    return sheets_out


# Compact palettes + cut-out dashed frames.
PALETTE_COLS = 9
PALETTE_SW = 6.5
PALETTE_ROW_H = 11.0
PALETTE_HEADER_H = 5.5
PALETTE_PAD = 2.0          # padding inside dashed frame
PALETTE_BLOCK_GAP = 4.0
PALETTE_BOTTOM = 10.0
PALETTE_CUT_INSET = 0.8


def _palette_block_height(n_colors: int) -> float:
    rows = max(1, (n_colors + PALETTE_COLS - 1) // PALETTE_COLS)
    return PALETTE_PAD * 2 + PALETTE_HEADER_H + rows * PALETTE_ROW_H


def palette_sheets(indexed: list[tuple[int, Sheet]]) -> list[list]:
    """Dense palettes with cut-out dashes and left binding margin."""
    sheets_out: list[list] = []
    usable_w = PAGE_W - LEFT - RIGHT
    inner_w = usable_w - 2 * PALETTE_PAD
    col_w = inner_w / PALETTE_COLS

    def new_page(page_idx: int) -> tuple[list, float]:
        heading = "Palettes" if page_idx == 0 else "Palettes (continued)"
        ops: list = [("text", LEFT, PAGE_H - 10, heading, 13, 0.2, "left")]
        y = PAGE_H - 16
        if page_idx == 0:
            ops.append(
                (
                    "wrap",
                    LEFT,
                    y - 1,
                    "Cut out the palette you need along the dashed line and keep it next to the page.",
                    8,
                    0.35,
                    usable_w,
                    3.4,
                )
            )
            y -= 11
        else:
            y -= 4
        return ops, y

    page_idx = 0
    ops, y = new_page(0)

    for page_no, sheet in indexed:
        block_h = _palette_block_height(len(sheet.palette))
        if y - block_h < PALETTE_BOTTOM:
            sheets_out.append(ops)
            page_idx += 1
            ops, y = new_page(page_idx)

        # Dashed frame + scissors (cut-out block).
        box_x = LEFT
        box_y = y - block_h
        ops.append(
            (
                "dashrect",
                box_x,
                box_y,
                usable_w,
                block_h,
                "#888888",
                0.25,
                1.2,
                0.9,
            )
        )
        ops.append(("scissors", box_x + usable_w - 4.5, box_y + block_h - 1.2, 8))

        text_y = y - PALETTE_PAD - 1.0
        ops.append(("text", LEFT + PALETTE_PAD, text_y, f"{page_no:02d}  {sheet.title}", 8.5, 0.22, "left"))
        ops.append(
            (
                "text",
                PAGE_W - RIGHT - PALETTE_PAD,
                text_y,
                f"{sheet.colors} colors · {sheet.cells} cells",
                7,
                0.4,
                "right",
            )
        )
        y_swatch_top = text_y - PALETTE_HEADER_H + 1.0
        items = list(zip(sheet.labels, sheet.palette))
        n_rows = max(1, (len(items) + PALETTE_COLS - 1) // PALETTE_COLS)
        for index, (label, rgb) in enumerate(items):
            row = index // PALETTE_COLS
            col = index % PALETTE_COLS
            x = LEFT + PALETTE_PAD + col * col_w
            sw_top = y_swatch_top - row * PALETTE_ROW_H
            sw_bot = sw_top - PALETTE_SW
            hex_color = rgb_to_hex(rgb)
            ops.append(
                (
                    "poly",
                    [
                        (x, sw_bot),
                        (x + PALETTE_SW, sw_bot),
                        (x + PALETTE_SW, sw_top),
                        (x, sw_top),
                    ],
                    [],
                    hex_color,
                    "#666666",
                    0.1,
                )
            )
            ops.append(("text", x + PALETTE_SW + 0.9, sw_bot + 5.0, str(label), 9, 0.18, "left", True))
            ops.append(("text", x + PALETTE_SW + 0.9, sw_bot + 1.1, hex_color, 5, 0.45, "left"))

        y = box_y - PALETTE_BLOCK_GAP

    sheets_out.append(ops)
    return sheets_out


def play_pdf(c, ops, force_gray: bool = False) -> None:
    ensure_fonts()

    def luma(hex_color: str) -> float:
        h = hex_color.lstrip("#")
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        return (0.299 * r + 0.587 * g + 0.114 * b) / 255.0

    for op in ops:
        kind = op[0]
        if kind == "poly":
            _, exterior, holes, fill, stroke, width = op
            path = c.beginPath()
            path.moveTo(exterior[0][0] * PT, exterior[0][1] * PT)
            for x, y in exterior[1:]:
                path.lineTo(x * PT, y * PT)
            path.close()
            for hole in holes:
                path.moveTo(hole[0][0] * PT, hole[0][1] * PT)
                for x, y in hole[1:]:
                    path.lineTo(x * PT, y * PT)
                path.close()
            if fill:
                if force_gray:
                    c.setFillGray(luma(fill))
                else:
                    from reportlab.lib.colors import HexColor

                    c.setFillColor(HexColor(fill))
            if stroke:
                if force_gray:
                    c.setStrokeGray(luma(stroke))
                else:
                    from reportlab.lib.colors import HexColor

                    c.setStrokeColor(HexColor(stroke))
                c.setLineWidth(width * PT)
                c.setLineJoin(1)
                c.setLineCap(1)
            c.drawPath(path, stroke=1 if stroke else 0, fill=1 if fill else 0, fillMode=1)
        elif kind == "rect":
            _, x, y, w, h, fill, stroke, width = op
            if stroke:
                if force_gray:
                    c.setStrokeGray(luma(stroke))
                else:
                    from reportlab.lib.colors import HexColor

                    c.setStrokeColor(HexColor(stroke))
                c.setLineWidth(width * PT)
            c.rect(x * PT, y * PT, w * PT, h * PT, stroke=1 if stroke else 0, fill=0)
        elif kind == "line":
            _, x1, y1, x2, y2, stroke, width = op
            if force_gray:
                c.setStrokeGray(luma(stroke))
            else:
                from reportlab.lib.colors import HexColor

                c.setStrokeColor(HexColor(stroke))
            c.setDash()
            c.setLineWidth(width * PT)
            c.setLineCap(1)
            c.line(x1 * PT, y1 * PT, x2 * PT, y2 * PT)
        elif kind == "dashrect":
            _, x, y, w, h, stroke, width, dash_on, dash_off = op
            if force_gray:
                c.setStrokeGray(luma(stroke))
            else:
                from reportlab.lib.colors import HexColor

                c.setStrokeColor(HexColor(stroke))
            c.setDash(dash_on * PT, dash_off * PT)
            c.setLineWidth(width * PT)
            c.setLineCap(1)
            c.rect(x * PT, y * PT, w * PT, h * PT, stroke=1, fill=0)
            c.setDash()
        elif kind == "scissors":
            _, x, y, size = op
            c.setFillGray(0.35)
            font_name = "Scissors" if "Scissors" in pdfmetrics.getRegisteredFontNames() else "Arial"
            glyph = "✂" if font_name == "Scissors" else ">"
            c.setFont(font_name, size)
            c.drawCentredString(x * PT, (y - size * 0.35 * 0.352778) * PT, glyph)
        elif kind == "text":
            # ("text", x, y, text, size, gray, align[, bold])
            bold = bool(op[7]) if len(op) > 7 else False
            _, x, y, text, size, gray, align = op[:7]
            c.setFillGray(gray)
            c.setFont("Arial-Bold" if bold else "Arial", size)
            draw = {"left": c.drawString, "center": c.drawCentredString, "right": c.drawRightString}[align]
            draw(x * PT, (y - size * 0.35 * 0.352778) * PT, text)
        elif kind == "wrap":
            _, x, y, text, size, gray, width, leading = op
            c.setFillGray(gray)
            c.setFont("Arial", size)
            for i, line in enumerate(_wrap(text, width, size)):
                baseline = y - i * leading - size * 0.35 * 0.352778
                c.drawString(x * PT, baseline * PT, line)
        elif kind == "image":
            _, src, x, y, w, h = op
            tile = Image.open(src)
            if force_gray:
                # BW book uses line sheets; color images must not go through force_gray.
                tile = tile.convert("L").convert("RGB")
            else:
                tile = tile.convert("RGB")
            c.drawImage(
                ImageReader(tile),
                x * PT,
                y * PT,
                w * PT,
                h * PT,
                preserveAspectRatio=False,
                mask="auto",
            )


def play_pil(ops: list, path: Path) -> None:
    image = Image.new("RGB", (int(PAGE_W * PX), int(PAGE_H * PX)), "white")
    draw = ImageDraw.Draw(image)
    font_cache: dict[tuple[int, bool], ImageFont.ImageFont] = {}

    def font(size_pt: float, bold: bool = False):
        px = max(7, int(round(size_pt * 0.352778 * PX)))
        key = (px, bold)
        if key not in font_cache:
            face = r"C:\Windows\Fonts\arialbd.ttf" if bold else r"C:\Windows\Fonts\arial.ttf"
            font_cache[key] = ImageFont.truetype(face, px)
        return font_cache[key]

    def xy(x, y):
        return x * PX, (PAGE_H - y) * PX

    def hex_rgb(value: str):
        value = value.lstrip("#")
        return tuple(int(value[i : i + 2], 16) for i in (0, 2, 4))

    for op in ops:
        kind = op[0]
        if kind == "poly":
            _, exterior, holes, fill, stroke, width = op
            if fill:
                mask = Image.new("L", image.size, 0)
                md = ImageDraw.Draw(mask)
                md.polygon([xy(x, y) for x, y in exterior], fill=255)
                for hole in holes:
                    md.polygon([xy(x, y) for x, y in hole], fill=0)
                plate = Image.new("RGB", image.size, hex_rgb(fill))
                image.paste(plate, mask=mask)
                draw = ImageDraw.Draw(image)
            if stroke and width:
                draw.line([xy(x, y) for x, y in exterior], fill=hex_rgb(stroke), width=max(1, int(width * PX)))
        elif kind == "rect":
            _, x, y, w, h, fill, stroke, width = op
            box = [xy(x, y + h), xy(x + w, y)]
            draw.rectangle(box, outline=hex_rgb(stroke) if stroke else None, width=max(1, int((width or 0.2) * PX)))
        elif kind == "line":
            _, x1, y1, x2, y2, stroke, width = op
            draw.line([xy(x1, y1), xy(x2, y2)], fill=hex_rgb(stroke), width=max(1, int(width * PX)))
        elif kind == "dashrect":
            _, x, y, w, h, stroke, width, dash_on, dash_off = op
            color = hex_rgb(stroke)
            lw = max(1, int(width * PX))
            period = max(0.5, dash_on + dash_off)
            on = max(0.3, dash_on)

            def dash_segment(x1, y1, x2, y2):
                length = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
                if length < 0.2:
                    return
                dx, dy = (x2 - x1) / length, (y2 - y1) / length
                t = 0.0
                while t < length:
                    t2 = min(length, t + on)
                    draw.line(
                        [xy(x1 + dx * t, y1 + dy * t), xy(x1 + dx * t2, y1 + dy * t2)],
                        fill=color,
                        width=lw,
                    )
                    t += period

            dash_segment(x, y, x + w, y)
            dash_segment(x + w, y, x + w, y + h)
            dash_segment(x + w, y + h, x, y + h)
            dash_segment(x, y + h, x, y)
        elif kind == "scissors":
            _, x, y, size = op
            try:
                sc_font = ImageFont.truetype(r"C:\Windows\Fonts\seguisym.ttf", max(8, int(size * 0.352778 * PX)))
                draw.text(xy(x, y), "✂", font=sc_font, fill=(90, 90, 90), anchor="mm")
            except Exception:
                draw.text(xy(x, y), ">", font=font(size), fill=(90, 90, 90), anchor="mm")
        elif kind == "text":
            bold = bool(op[7]) if len(op) > 7 else False
            _, x, y, text, size, gray, align = op[:7]
            shade = int(gray * 255)
            anchor = {"left": "lm", "center": "mm", "right": "rm"}[align]
            draw.text(xy(x, y), text, font=font(size, bold=bold), fill=(shade, shade, shade), anchor=anchor)
        elif kind == "wrap":
            _, x, y, text, size, gray, width, leading = op
            shade = int(gray * 255)
            for i, line in enumerate(_wrap(text, width, size)):
                draw.text(xy(x, y - i * leading), line, font=font(size), fill=(shade, shade, shade), anchor="lm")
        elif kind == "image":
            _, src, x, y, w, h = op
            tile = Image.open(src).convert("RGB").resize(
                (max(1, int(w * PX)), max(1, int(h * PX))), Image.Resampling.LANCZOS
            )
            image.paste(tile, (int(x * PX), int((PAGE_H - (y + h)) * PX)))
            draw = ImageDraw.Draw(image)
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, "PNG")


def write_bw(path: Path, sheets: list[list]) -> None:
    ensure_fonts()
    c = pdfcanvas.Canvas(str(path), pagesize=(PAGE_W * PT, PAGE_H * PT))
    c.setTitle(f"{BOOK_TITLE} — pages")
    for ops in sheets:
        play_pdf(c, ops, force_gray=True)
        c.showPage()
    c.save()


def write_color(path: Path, sheets: list[list], title: str) -> None:
    ensure_fonts()
    c = pdfcanvas.Canvas(str(path), pagesize=(PAGE_W * PT, PAGE_H * PT))
    c.setTitle(title)
    for ops in sheets:
        play_pdf(c, ops, force_gray=False)
        c.showPage()
    c.save()


def write_book_report(sheets: list[Sheet], indexed: list[tuple[int, Sheet]], palette_pages: int = 0) -> Path:
    """Book quality report: stats + attention flags."""
    px_per_mm = 2400 / ART_H
    rows = []
    for page_no, sheet in indexed:
        med_mm = sheet.med_r_px / px_per_mm
        flags = []
        if sheet.cells >= 500:
            flags.append("many_cells")
        elif sheet.cells >= 350:
            flags.append("dense")
        if sheet.cells <= 180:
            flags.append("calm")
        if sheet.colors <= 3:
            flags.append("few_colors")
        if sheet.colors >= 24:
            flags.append("many_colors")
        if med_mm < 0.9:
            flags.append("narrow_cells")
        elif med_mm < 1.1:
            flags.append("tiny_numbers?")
        rows.append(
            {
                "page": page_no,
                "title": sheet.title,
                "slug": sheet.slug,
                "cells": sheet.cells,
                "colors": sheet.colors,
                "min_r_px": round(sheet.min_r_px, 2),
                "med_r_px": round(sheet.med_r_px, 2),
                "med_r_mm": round(med_mm, 2),
                "flags": flags,
            }
        )

    cells = [r["cells"] for r in rows]
    colors = [r["colors"] for r in rows]
    # Attention flags — ignore dense/calm noise
    attention = {
        "many_cells",
        "many_colors",
        "narrow_cells",
        "few_colors",
        "tiny_numbers?",
    }
    flagged = [r for r in rows if attention.intersection(r["flags"])]

    lines = [
        f"# Book report: {BOOK_TITLE}",
        "",
        f"Sheets: **{len(rows)}** · palette pages: **{palette_pages or '—'}**",
        "",
        "## Summary",
        "",
        f"- Cells: min **{min(cells)}**, median **{sorted(cells)[len(cells)//2]}**, "
        f"max **{max(cells)}**, avg **{sum(cells)/len(cells):.0f}**",
        f"- Colors: min **{min(colors)}**, median **{sorted(colors)[len(colors)//2]}**, "
        f"max **{max(colors)}**, avg **{sum(colors)/len(colors):.1f}**",
        f"- Attention flags: **{len(flagged)}** of {len(rows)}",
        "",
        "### Guidelines",
        "",
        "- Comfortable to color: about **150–250** cells, **8–20** colors.",
        "- `many_cells` (≥500): dense page, longer to finish, smaller numbers.",
        "- `narrow_cells`: median inradius < 0.9 mm.",
        "- `few_colors` (≤3): fine for duotone / poster looks.",
        "",
        "## Flags (check first)",
        "",
    ]
    if not flagged:
        lines.append("_No flagged sheets._")
        lines.append("")
    else:
        for r in sorted(flagged, key=lambda x: (-x["cells"], x["page"])):
            att = [f for f in r["flags"] if f in attention]
            lines.append(
                f"- **{r['page']:02d} {r['title']}** — {r['cells']} cells, {r['colors']} colors, "
                f"medR≈{r['med_r_mm']} mm · `{', '.join(att)}`"
            )
        lines.append("")

    lines += ["## Top by cell density", ""]
    for r in sorted(rows, key=lambda x: -x["cells"])[:8]:
        lines.append(f"- {r['page']:02d} {r['title']}: **{r['cells']}** cells, {r['colors']} colors")
    lines += ["", "## Top by color count", ""]
    for r in sorted(rows, key=lambda x: -x["colors"])[:8]:
        lines.append(f"- {r['page']:02d} {r['title']}: **{r['colors']}** colors, {r['cells']} cells")
    lines += [
        "",
        "## All sheets",
        "",
        "| page | title | cells | colors | medR mm | flags |",
        "|---:|---|---:|---:|---:|---|",
    ]
    for r in rows:
        lines.append(
            f"| {r['page']:02d} | {r['title']} | {r['cells']} | {r['colors']} | "
            f"{r['med_r_mm']} | {', '.join(r['flags']) or '—'} |"
        )
    lines.append("")

    md_path = OUT / "BOOK_REPORT.md"
    md_path.write_text("\n".join(lines), encoding="utf-8")
    (OUT / "BOOK_REPORT.json").write_text(
        json.dumps(
            {
                "title": BOOK_TITLE,
                "sheets": len(rows),
                "palette_pages": palette_pages,
                "cells": {"min": min(cells), "max": max(cells), "avg": sum(cells) / len(cells)},
                "colors": {"min": min(colors), "max": max(colors), "avg": sum(colors) / len(colors)},
                "rows": rows,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return md_path


def write_guides(sheets: list[Sheet], indexed: list[tuple[int, Sheet]], palette_pages: int = 0) -> None:
    (OUT / "HOW_TO_PRINT.txt").write_text(
        f"""HOW TO PRINT

All files are A4 portrait.
Print at 100% scale (actual size).
Do not use fit-to-page.
Black outlines are intentional — do not boost contrast or lighten them.
Left binding margin is already {LEFT:.0f} mm. Do not crop it.
Coil / spiral binding on the left.

1. 0_cover_COLOR.pdf
   Color cover (card stock optional).

2. 1_pages_BW.pdf
   Black-and-white, SINGLE-SIDED.
   Paper 160–200 gsm, matte.
   Starts with contents, then numbered art pages.

3. 2_answers_COLOR.pdf
   Color answer thumbnails (end of book or separate).

4. 3_palettes_COLOR.pdf
   Color palettes — bind at the end of the book.
   Dashed blocks can be cut out and kept next to the page being colored.

Pictures: {len(sheets)}.
Quality report: BOOK_REPORT.md
""",
        encoding="utf-8",
    )

    lines = [f"Sheet checklist — {BOOK_TITLE}", ""]
    # ~mm: frame height ~ ART_H mm at 2400 px
    px_per_mm = 2400 / ART_H
    for page_no, sheet in indexed:
        min_r_mm = sheet.min_r_px / px_per_mm
        lines.append(f"{page_no:02d}. {sheet.title} ({sheet.slug})")
        lines.append(
            f"  cells: {sheet.cells}, colors: {sheet.colors}, "
            f"narrowest inradius: {sheet.min_r_px:.1f} px ≈ {min_r_mm:.2f} mm"
        )
        if min_r_mm < 1.5:
            lines.append("  ! very narrow cells — numbers may be tiny")
        else:
            lines.append("  ok to color: numbers inside, outlines closed")
        lines.append("")
    (OUT / "CHECKLIST.txt").write_text("\n".join(lines), encoding="utf-8")
    write_book_report(sheets, indexed, palette_pages=palette_pages)


def build(day: date | None, slugs: list[str] | None = None) -> dict:
    folders = discover(day, slugs=slugs)
    if not folders:
        raise SystemExit(f"No outline results{f' for {day}' if day else ''}")

    if OUT.exists():
        # Clean rebuild: drop stale previews/PDFs from rejected sheets.
        for child in OUT.iterdir():
            if child.name == "_line_cache":
                continue
            if child.is_dir():
                shutil.rmtree(child)
            else:
                child.unlink()
    OUT.mkdir(parents=True, exist_ok=True)
    PREVIEW.mkdir(parents=True, exist_ok=True)
    cache = OUT / "_line_cache"

    print(f"Sheets: {len(folders)} (from {BOOK_SHEETS})", flush=True)
    sheets = []
    for folder in folders:
        print(f"  preparing {folder.name}…", flush=True)
        sheets.append(load_sheet(folder, cache))

    # Contents (2-col) + art pages. Cover is a separate color PDF.
    n_toc = contents_page_count(len(sheets))
    planned: list[tuple[str, Sheet | None]] = []
    for _ in range(n_toc):
        planned.append(("contents", None))
    for sheet in sheets:
        planned.append(("art", sheet))

    entries: list[tuple[int, str]] = []
    pictures: list[tuple[int, Sheet]] = []
    for art_i, sheet in enumerate(sheets, start=1):
        entries.append((art_i, sheet.title))
        pictures.append((art_i, sheet))
    total = len(sheets)
    contents_pages = front_contents_pages(entries)
    if len(contents_pages) != n_toc:
        raise SystemExit(
            f"Contents: expected {n_toc} page(s), built {len(contents_pages)} "
            f"(entries {len(entries)})"
        )

    bw: list[list] = []
    toc_i = 0
    art_no = 0
    for kind, sheet in planned:
        if kind == "contents":
            bw.append(contents_pages[toc_i])
            toc_i += 1
        else:
            assert sheet is not None
            art_no += 1
            ops = page_ops(sheet, art_no, total)
            bw.append(ops)
            print(f"  preview {sheet.slug}", flush=True)
            play_pil(ops, PREVIEW / f"{art_no:02d}_{sheet.slug}_line.png")
            color_ops = chrome_ops(sheet.title, art_no) + art_image_ops(sheet.color_image)
            play_pil(color_ops, PREVIEW / f"{art_no:02d}_{sheet.slug}_color.png")

    write_bw(OUT / "1_pages_BW.pdf", bw)
    write_color(OUT / "0_cover_COLOR.pdf", [cover_ops(sheets)], f"{BOOK_TITLE} — cover")
    write_color(OUT / "2_answers_COLOR.pdf", answer_sheets(pictures), f"{BOOK_TITLE} — answers")
    palette_ops = palette_sheets(pictures)
    write_color(OUT / "3_palettes_COLOR.pdf", palette_ops, f"{BOOK_TITLE} — palettes")
    play_pil(cover_ops(sheets), PREVIEW / "00_cover.png")
    for i, ops in enumerate(contents_pages):
        play_pil(ops, PREVIEW / f"00_contents_{i + 1:02d}.png")
    write_guides(sheets, pictures, palette_pages=len(palette_ops))

    # Remind if legacy print path still exists.
    legacy_print = RESULTS / "print_book"
    if legacy_print.exists():
        print(
            f"Legacy folder {legacy_print} is unused (now {OUT}). "
            "You can delete it manually.",
            flush=True,
        )

    report = {
        "out": str(OUT),
        "sheets_root": str(BOOK_SHEETS),
        "sheets": len(sheets),
        "bw_pages": len(bw),
        "toc_pages": n_toc,
        "palette_pages": len(palette_ops),
        "pdfs": [
            str(OUT / "0_cover_COLOR.pdf"),
            str(OUT / "1_pages_BW.pdf"),
            str(OUT / "2_answers_COLOR.pdf"),
            str(OUT / "3_palettes_COLOR.pdf"),
        ],
    }
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)
    return report


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--day", type=str, default="all", help="YYYY-MM-DD or all (curated list)")
    p.add_argument(
        "--slugs",
        type=str,
        default="",
        help="Comma-separated book/sheets/<slug> list (else BOOK_ORDER)",
    )
    p.add_argument(
        "--import-slugs",
        type=str,
        default="",
        help="Copy slugs from results/ into book/sheets/ (optionally with build)",
    )
    p.add_argument(
        "--import-book-order",
        action="store_true",
        help="Copy entire BOOK_ORDER from results/ into book/sheets/",
    )
    p.add_argument(
        "--overwrite-import",
        action="store_true",
        help="Overwrite existing book/sheets/ folders on import",
    )
    p.add_argument(
        "--move-import",
        action="store_true",
        help="Move folders from results/ on import (else copy)",
    )
    p.add_argument(
        "--import-only",
        action="store_true",
        help="Import into book/sheets/ only, skip PDF build",
    )
    args = p.parse_args()

    import_list: list[str] = []
    if args.import_book_order:
        import_list.extend(BOOK_ORDER)
    if args.import_slugs:
        import_list.extend(s.strip() for s in args.import_slugs.split(",") if s.strip())
    if import_list:
        # unique, keep order
        seen: set[str] = set()
        uniq = []
        for s in import_list:
            if s not in seen:
                seen.add(s)
                uniq.append(s)
        import_sheets_from_results(
            uniq,
            overwrite=args.overwrite_import,
            move=args.move_import,
        )
        if args.import_only:
            print(json.dumps({"imported": uniq, "dest": str(BOOK_SHEETS)}, ensure_ascii=False), flush=True)
            return

    day = None if args.day.lower() == "all" else date.fromisoformat(args.day)
    slugs = [s.strip() for s in args.slugs.split(",") if s.strip()] or None
    build(day, slugs=slugs)


if __name__ == "__main__":
    main()
