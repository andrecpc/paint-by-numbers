# Closed color cells — illustration rules for paint-by-numbers

## Goal

Turn a source image into a stylized **color coloring page** made of large flat color planes bounded by clear dark outlines.

**Core principle: the image must consist only of closed outline regions, each filled with one perfectly flat color.**

This is not ordinary comic art, posterization, or soft cel shading. Every tone — including light, midtone, and shadow — is its own closed cell with a visible outline boundary.

## 1. Absolute outline rule

**Every transition between two different colors or shades MUST be separated by a visible dark outline.**

No exceptions:

- Between different base colors
- Between light and dark shades of the same color
- Between base and midtone / base and shadow
- Between two close shades
- Between colors of different objects
- Between background color patches
- Between light, shadow, and local color on skin, hair, clothes, etc.

**Color transitions without a separating dark outline are forbidden.**

Even tiny shade differences need a full outline. If you cannot draw an outline between two patches, merge them into one color.

## 2. Every color region is closed

Each color patch is a self-contained closed region (stained-glass / paint-by-numbers cell).

Required:

1. Continuous closed outline around every region
2. No broken outlines inside the image
3. Neighboring different colors share a dark boundary
4. No open “soft” color islands

## 3. Flat fills only

- No gradients, grain, watercolor blooms, brush texture, photoreal blur, or film grain
- Neighboring colors meet cleanly at the black outline
- Prefer 2–3 cel-shade tones per main object

## 4. Black is for outlines only

- Outlines: pure `#000000`
- Shadows and cavities: indigo / deep green / warm umber / charcoal-blue — **not** `#000` fills
- No gray anti-aliased outline fringes

## 5. Size and complexity (pipeline)

Assume ~1800×2400 portrait (4K only if shapes stay large):

- Prefer regions ≥ ~24–40 px across / ≥ ~500–800 px²
- Target about **140–220** medium/large closed regions
- Ban micro-noise: crumbs, seeds, ant grids, micro-petals, lace, speckles, hair-thin needles

## 6. Composition

Clear hero, readable medium shapes, intentional asymmetry. Avoid empty monolith backgrounds and cluttered micro-detail fields.
