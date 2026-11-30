# Gemini prompt v6 — medium-rich + clean ink

Date: 2026-11-23  
Inherits the v5 balance (no micro-noise / no empty monoliths), but harder on what breaks the pipeline:

1. **Thick black outlines → double lines** at segmentation;
2. **Gray AA / soft edges → color worms** instead of ink;
3. **Tiny petals / wires / gravel → hundreds of cells**.

After generation:
`ash
python run_standard.py INPUT --out results/... --colors 16 --ink-mode outline
`

Selection: generate several candidates; put into the book only if the checklist at the bottom passes.

---

## Size rule (same as v5)

| Bad | Good | Bad |
|-----|------|-----|
| crumbs, needles, ant-grid, 100 petals | panels, wide planks, large tiles, folds, frames, broad leaves, 4–8 windows | whole wall/floor as one flat color |

At ~1800×2400: detail **≥ ~24–40 px** across / **≥ ~500–800 px²**.  
Target: **140–220** medium closed regions (not 400–800).

---

## Full v6 prompt template

`
Create an ORIGINAL adult paint-by-numbers finished illustration.

Use the attached reference images only for atmosphere and emotional tone. Do not copy their subjects or layouts.

FEELING FIRST (CRITICAL):
- One emotional sentence dominates: <FEELING>.
- Soulful storybook / folk-tale / graphic-novel plate — not sterile vector clipart, not empty minimal poster, not soft painterly concept art.

Subject: <SUBJECT — specific place + moment>

MEDIUM-RICH DETAIL (CRITICAL — the balance):
Fill the frame with INTERESTING MEDIUM shapes. Do NOT leave huge empty monoliths.
Do NOT fill with micro-petals, gravel, wires, or hair-thin decoration.

WALLS / FLOORS / LARGE PLANES MUST BE SUBDIVIDED into paintable medium regions, for example:
- walls: paneling bands, large wallpaper motifs (3–8 big shapes), picture frames, thick molding, a shelf with a few chunky objects, door with panels;
- floors: 5–10 wide plank bands OR 6–12 LARGE tiles (never a micro grid; never one single flat slab);
- furniture: a few broad wood-grain bands, cushion patterns as large shapes, table apron / legs as clear parts;
- windows: thick muntins making 2–6 medium panes + a simplified outdoor view of a few LARGE shapes;
- fabric: 2–5 broad fold/shade bands per cloth;
- foliage: several BROAD leaves or 3–8 LARGE flower heads max (not dozens of tiny petals).

FORBIDDEN MICRO-NOISE (hard ban):
crumbs, seeds, rivets, clothespins, chainmail rings, brick-by-brick ant grids, decorative dots on every pot, rain needle streaks, hundreds of individual book spines, eyelash/hair strand needles, tiny buttons, speckles, gravel/ballast texture, dense hydrangea micro-petals, thin power-line nests, lace, embroidery stitches, foam speckles on water.

SIZE FLOOR (pipeline):
Assume ~1800×2400 px portrait (4K is fine if it keeps the SAME large shapes — resolution must NOT add micro-detail).
- every region preferably ≥ ~24–40 px across / ≥ 500–800 px² (absolute floor ~20 px / 300 px²);
- TARGET COMPLEXITY: about 140–220 medium/large closed regions.

CLEAN INK CONTOURS (CRITICAL — pipeline contract):
This image will be segmented by an automatic paint-by-numbers pipeline that treats near-black as contour barriers.
- outlines ONLY in pure solid #000000 (RGB 0,0,0) — never dark gray, navy-as-line, brown-as-line, or soft anti-aliased edges;
- preferred outline thickness: 2–4 px at ~2K (about 4–8 px at 4K). NOT marker-thick 8–14 px ribbons;
- each contour is ONE continuous centerline stroke, not a filled black band / sausage / tube;
- NO doubled, ghost, offset, or parallel twin outlines;
- NO gray fringe / glow / blur around black lines (no anti-alias haze that reads as a second color);
- black is reserved for outlines ONLY — fills, shadows, undercarriages, pupils, and text must NOT be #000; use indigo, navy, charcoal-blue, deep green, warm brown instead;
- cloud / sky / soft object edges still need a crisp #000 contour OR clear flat color abutments — never fuzzy painterly edges without a hard line.

COLOR AND SHAPE RULES:
- flat closed cells; 2–3 cel-shade tones per main object;
- no gradients, grain, watercolor blooms, photoreal blur, film grain;
- neighboring colors must meet cleanly at the black outline.

COLOR ENERGY (CRITICAL):
- decisive emotional color with warm/cool conflict or a luminous accent;
- FORBIDDEN: muted dusty pastel oatmeal AND also flat dead empty fields of one beige;
- REQUIRED: "I want to color this tonight" — beautiful and engaging, not a sparse icon.

ANTI-CLICHE:
- no pine-window breakfast postcard;
- no beige oatmeal lifestyle stock;
- no endless identical product aisles;
- no vast blank wall/floor deserts.

Composition: portrait 3:4, clear hero, layered depth, intentional asymmetry. Background planes are DESIGNED (subdivided), not empty filler.

Palette: <PALETTE>.

SCENE DIRECTION:
- KEEP: <medium-rich anchors — few, large, readable>
- OMIT: micro-noise, thick black ribbons, gray AA lines, pointless empty slabs.

DO NOT INCLUDE:
micro-noise list; empty monolith walls/floors; thick black outline ribbons; doubled/ghost contours; gray/anti-aliased outlines; black fills/shadows; text/logos; photoreal/grain/watercolor soft edges; copying refs.

Generate ideally 4K, portrait 3:4 format — but keep shapes LARGE as if drawn for 2K paint-by-numbers (do not use extra pixels to add tiny detail).
`

---

## Checklist before accepting a generation

- [ ] Pure #000 outlines only (pipeline outline mode)
- [ ] No thick black ribbons / doubled ghosts / gray AA fringe
- [ ] No #000 fills in sockets/shadows
- [ ] Medium shapes, ~140–220 cells expected
- [ ] No micro-petal / gravel / ant-grid noise
