# Skeleton in moss / memento mori — v6 clean-ink

Reference: sketchbook gouache — skull + ribs, moss, magenta flowers (nature reclaiming).
**Do not copy** the frame 1:1 — new composition in the same vibe.

Base: `PROMPT_v6_clean_ink.md` → after generation `--ink-mode outline`

## 1) A human skull and upper ribcage resting diagonally in a forest hollow…

```
Create an ORIGINAL adult paint-by-numbers finished illustration.

Use the attached reference image only for atmosphere and emotional tone. Do not copy its exact pose, layout, handwriting, sketchbook page, or photo framing.

FEELING FIRST (CRITICAL):
- One emotional sentence dominates: Nature gently reclaims what the world forgot — melancholy beauty, quiet memento mori, life blooming through bone.
- Soulful storybook / folk-tale / graphic-novel plate — not sterile vector clipart, not empty minimal poster, not soft painterly concept art, not a photographed sketchbook page.

Subject: A human skull and upper ribcage resting diagonally in a forest hollow, jaw slightly open as if mid-breath; thick moss blankets the bones; a few LARGE magenta-pink flower heads and broad green leaves grow through the ribs and around the skull; a dark stone ledge behind the head; quiet overgrowth reclaiming the remains.

MEDIUM-RICH DETAIL (CRITICAL — the balance):
Fill the frame with INTERESTING MEDIUM shapes. Do NOT leave huge empty monoliths.
Do NOT fill with micro-petals, gravel, wires, or hair-thin decoration.

Subdivide large planes into paintable medium regions:
- bones: skull plates, cheek, jaw, teeth as a few chunky shapes, clavicle, 6–10 LARGE rib bands (readable arcs, not a dense needle cage);
- moss: 5–10 broad moss pads in 2–3 green tones (not a speckled texture field);
- flowers: 4–8 LARGE flower heads max, each as a simple closed blossom with a few big petals (NOT dozens of tiny florets);
- leaves: several BROAD leaves with simple shade bands;
- stone behind skull: 3–6 large rock facets;
- ground: a few soil/leaf-litter shapes, large and clear.

FORBIDDEN MICRO-NOISE (hard ban):
crumbs, seeds, rivets, chainmail rings, ant grids, decorative dots, rain needles, eyelash/hair strand needles, speckles, gravel texture, dense hydrangea micro-petals, lace, embroidery stitches, hundreds of tiny moss flecks, bone pores, individual grass blades.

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
- NO gray fringe / glow / blur around black lines;
- black is reserved for outlines ONLY — bone cavities, eye sockets, mouth interior, rib gaps, and shadows must NOT be #000; use indigo, deep moss-green, warm umber, or charcoal-blue fills instead;
- moss and flower edges need crisp #000 contours — never fuzzy gouache bleed without a hard line.

COLOR AND SHAPE RULES:
- flat closed cells; 2–3 cel-shade tones per main object (bone light/mid/shade; moss light/mid/deep; flower pink/magenta/shadow);
- no gradients, grain, watercolor blooms, brush-texture noise, photoreal blur, film grain;
- neighboring colors must meet cleanly at the black outline.

COLOR ENERGY (CRITICAL):
- luminous conflict: ivory bones vs electric moss greens vs vivid magenta-pink blooms on a quieter cool background;
- FORBIDDEN: muted dusty pastel oatmeal AND also flat dead empty fields of one beige;
- REQUIRED: "I want to color this tonight" — beautiful, bittersweet, and engaging.

ANTI-CLICHE:
- no Halloween cartoon skeleton joke;
- no gore / blood / horror movie realism;
- no photographed notebook / handwriting / page curl;
- no vast blank wall/floor deserts.

Composition: portrait 3:4, clear hero (skull + ribs), layered depth, intentional diagonal asymmetry. Background is a designed forest hollow (stone + a few large foliage shapes), not empty white paper and not a photo of a sketchbook.

Palette: ivory and warm bone beige; lime-to-forest greens for moss; magenta / hot pink / deep rose for flowers; indigo-green shadow; cool stone slate; soft cool background greens — never pure black fills.

SCENE DIRECTION:
- KEEP: open-jaw skull, readable large ribs, broad moss pads, a few big pink flower heads, broad leaves, stone ledge, quiet nature-reclaiming mood;
- OMIT: micro-petals, speckled moss texture, thick black outline ribbons, gray AA lines, handwritten text, sketchbook margins, photo angle, empty white page as the whole background.

DO NOT INCLUDE:
micro-noise list; empty monolith backgrounds; thick black outline ribbons; doubled/ghost contours; gray/anti-aliased outlines; black fills/shadows inside sockets or ribs; text/logos/handwriting; photoreal/grain/watercolor soft edges; copying the reference exactly.

Generate ideally 4K, portrait 3:4 format — but keep shapes LARGE as if drawn for 2K paint-by-numbers (do not use extra pixels to add tiny detail).
```
