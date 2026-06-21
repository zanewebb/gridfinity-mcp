---
name: gridfinity
description: >-
  Design and generate 3D-printable Gridfinity bins, baseplates, and drawer
  spacers through the gridfinity MCP, and fit them to real, measured drawers —
  including odd drawers whose dimensions are NOT multiples of 42 mm, using a
  custom square pitch. Use this whenever someone wants to organize a drawer,
  toolbox, or shelf with Gridfinity; generate Gridfinity STL/STEP files; fit
  bins around an existing organizer; match a bin's height to an existing
  container; split a part too big for the print bed; or sanity-check that
  printed parts will actually fit before wasting filament. Trigger on
  "gridfinity", "drawer organizer", "bin/baseplate", "3D print storage",
  "toolbox insert", "custom drawer insert", or a request to fill a measured
  space with printed bins — even if the user never says the word "gridfinity".
---

# Gridfinity (via the gridfinity MCP)

This skill drives the **gridfinity MCP** (tools `gridfinity_generate_box`,
`gridfinity_generate_baseplate`, `gridfinity_generate_drawer_spacer`) to design
storage that actually fits a real drawer. The hard-won lesson baked into this
skill: a standard 42 mm grid almost never fits a real drawer cleanly, so the
default move for a measured space is a **custom square pitch**, followed by an
**STL measurement pass** before printing.

If the MCP tools aren't available, the same approach works against the
`cqgridfinity` Python library directly (`GridfinityBox`, `GridfinityBaseplate`,
`GridfinityDrawerSpacer` with `.save_stl_file()`); set the pitch as in
`scripts/` or the MCP's `_grid_pitch` helper.

## The system in one paragraph

Gridfinity is a grid of square cells. Standard pitch is **42 mm** (X/Y); height
comes in **7 mm** Z units. A bin has a profiled foot that drops into a
matching baseplate, plus a ~4.4 mm stacking lip on top. Bins and baseplates
must share the **same pitch and origin** to mate. The pitch can be changed
(12–70 mm) to fit odd widths; when you do, the foot profile and the 7 mm Z
stay the same, so a custom-pitch family is internally consistent but **not**
interchangeable with standard 42 mm parts.

## Tools and key parameters

- `gridfinity_generate_box` — a bin. `length_u`, `width_u` (cells), `height_u`
  (7 mm units, **may be fractional** to hit a target depth), `grid_mm` (pitch,
  default 42), `length_div`/`width_div` (internal dividers), `holes`, `scoops`,
  `labels`, `no_lip`, `export_format`, `filename_prefix`.
- `gridfinity_generate_baseplate` — `length_u`, `width_u`, `grid_mm`,
  `corner_screws`, `ext_depth`.
- `gridfinity_generate_drawer_spacer` — perimeter fillers for a standard 42 mm
  layout: `drawer_width_mm`, `drawer_depth_mm`.

Outer size = `cells × grid_mm`. A bin auto-sizes ~0.5 mm under its baseplate
footprint (so it drops in), and two neighboring bins leave ~1 mm between them.

## Workflow: fit a measured drawer

1. **Measure and zone.** Get the drawer interior (W × D × usable height in mm).
   List existing fixed objects (e.g., a 257.5 × 355 mm organizer). Subtract them
   to get the empty **zones** to fill. Sketch which zone goes where.

2. **Pick a pitch per zone.** Each zone usually has one *critical* dimension
   (the tight one — often a width set by leftover space). Choose the pitch so
   that critical dimension is an integer number of cells, **minus a fit buffer**:

   `grid_mm = (critical_mm − buffer) / N`  for an integer N giving `grid_mm` in
   12–70 mm. Aim for ~1–2 mm total buffer so the part drops in despite print
   expansion. Cells being square, the *other* axis won't divide evenly — pick
   the cell count that gets closest under the zone and let a thin non-slip liner
   absorb the few-mm residue.

   **Why pitch, not cell count:** the cell count under a bin is inconsequential
   to function (grip/seating). What matters is that bin and baseplate share a
   pitch, and that `cells × pitch` reaches the drawer edge. Pitch is the single
   dial that sets both the grid and the outer size — that's why you tune it.

3. **Match a target height.** To make a bin the same height as an existing
   container, use a fractional `height_u`:
   `height_u = (target_height_mm − 3.8) / 7` (the 3.8 mm is the stacking lip;
   e.g. 50 mm → 6.6). Z is independent of pitch.

4. **Split for the bed.** Any part longer than the printer bed must be split
   into segments (e.g., two 13×N pieces). Keep each segment ≤ bed and aim for a
   combined length a few mm under the drawer so the row wedges without jamming.

5. **Generate.** For each zone, generate a baseplate and a bin **at the same
   `grid_mm`**, with descriptive `filename_prefix`s that encode the zone and
   pitch (e.g. `spatula_bp_g19_`).

## Validate before printing (do not skip)

Tool summaries report *nominal* sizes; always confirm the **exported mesh**.
Run the bundled checker against the output folder:

```
python3 scripts/check_fit.py <stl_dir> --drawer 335x500x73.5
```

It measures every STL's bounding box, pairs each bin with its baseplate by
filename prefix, and verifies: (a) bin and baseplate share a pitch and the bin
is ~0.5 mm under the plate (seats correctly); (b) each part fits the bed; and
it prints per-part dimensions so you can total them per your layout and confirm
**every drawer axis has positive clearance**. Treat zero or negative clearance
on any axis as a fail — shrink the offending pitch and regenerate.

A good result looks like: every bin "OK" against its plate, and width/depth/
height stacks each a millimeter or more under the drawer interior.

## Principles and gotchas

- **Custom pitch ≠ standard Gridfinity.** Same-pitch parts interoperate; mixing
  pitches (or with off-the-shelf 42 mm parts) won't. For a fixed drawer that's
  fine; for a system you'll expand or buy parts for, keep 42 mm and absorb the
  edge gaps with `gridfinity_generate_drawer_spacer` instead.
- **Square cells can't fill a non-square rectangle exactly.** Expect one axis
  short per zone; cover it with a liner, not by forcing the geometry.
- **Leave a fit buffer.** Sizing a part to exactly equal the available space
  fails once print tolerance is added. ~1–2 mm per axis is the sweet spot.
- **Fractional heights don't stack** under standard lids (off the 7 mm grid) —
  irrelevant for a fixed drawer, worth flagging if the user wants to stack.
- **Heavy installs:** the engine (cqgridfinity → CadQuery → OpenCascade) must be
  a version-matched pair; if rendering throws `'...' object has no attribute
  'HashCode'`, the CadQuery/OpenCascade versions are mismatched.

## Worked example (the pattern to imitate)

Drawer 335 × 500 × 73.5 mm with an existing 257.5 × 355 mm organizer left a
77.5 mm-wide strip plus front/back pockets. Solution: catch-all at 50 mm pitch
(5×2 = 250 × 100), back at 42.92 mm pitch (6×1 = 257.5 wide), spatula strip at
19 mm pitch (4 cells = 76 mm wide, two 13-cell segments = 494 mm) — sized 76
not 77.5 to leave 1.5 mm beside the organizer. All bins 6.6 height-units = 50 mm
to match the organizer. Verified with `check_fit.py`: every axis +1.5 mm or
more of clearance.
