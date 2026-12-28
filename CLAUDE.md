# Salsa3D

Pipeline that turns text prompts or images into 3D-printable files with the Meshy AI API.
To generate a model, follow the `/print-model` skill (`.claude/skills/print-model/SKILL.md`).
When the user brings a photo, follow `/photo-to-print` (`.claude/skills/photo-to-print/SKILL.md`).

## Layout

- `meshy3d/client.py`: Meshy REST client (auth, task polling with `Retry-After`, 429 retries, downloads).
- `meshy3d/pipeline.py`: generate -> analyze printability (free) -> repair if verdict is `error` -> local prep. Writes `manifest.json`.
- `meshy3d/printing.py`: Meshy multi-color 3MF and auto split into parts.
- `meshy3d/presets.py`: Creative Lab photo presets (table `PRESETS`), prototype -> build, per-preset post-processing.
- `meshy3d/printprep.py`: local, credit-free: GLB (meters, Y-up) -> Z-up, scaled to mm, on the bed; multi-part layout; STL/3MF export; preview render.
- `meshy3d/cli.py`: `python -m meshy3d {balance,text,image,multi-image,generate-image,edit-image,prep,multicolor,split,preset}`. JSON result on stdout, progress on stderr.
- `meshy3d/images.py`: Meshy 2D images: `edit-image` (per-photo cleanup) and `generate-image` (text and/or up to
  5 reference photos, optional 3-view sheet); generated images feed 3D via `--from-image-task`.
- `meshy3d/bambu3mf.py`: write/read multi-part Bambu Studio 3MF files with one filament per part
  (`write`: one object; `write_plate`: several objects, per-object supports, printer/profile overrides).
- `cad/`: parametric models built from scratch (no Meshy), e.g. `python -m cad.isolator`. Constants at the top of
  each file are the dimensions; output goes to `output/cad-<name>/` with a color render, print preview and checks
  (watertight parts, no overlaps between colors).
- `cad/figure_base.py`: put a painted multi-color figure 3MF on a plain CAD base (extra filament slot), filling
  small gaps under floating features. `bambu3mf.repaint` rewrites per-triangle paint codes (e.g. recolor a region).
- `cad/name_tag.py` + `cad/pixelfont.py`: Minecraft-style round name tag (pixel font drawn in-repo; add glyphs to
  `GLYPHS` for new letters). `python -m cad.name_tag --line1 ... --line2 ...`.
- `cad/rack_mount_10in.py`: 2U 10" rack shelf for a mini PC (default GMKtec M3 Pro 114x106x42.5 mm, user-confirmed)
  plus a JetKVM pass-through beside it (44x25 mm opening for its 43x24 mm body; the 31 mm screen head stays out
  front and is the stop, per the maker's drawing; zip-tie slots behind it, 12 mm between the bays); slotted mount holes cover
  233-241 mm spacing (user's rack measured ~237 mm); prints face-down without supports.
- `cad/rack_sign_drawer.py`: 1U 10" rack frame (same 233-241 mm rack slots) with a sleeve and a drawer whose front reads
  "Salsa Homelab" as a flush two-color inlay (DejaVu Sans Bold from matplotlib); 200 mm deep behind the panel.
  `python -m cad.rack_sign_drawer [--text1 --text2]`.
- `cad/coloring_ornaments.py` + `cad/ornament_trace.py`: color-in tree ornaments (1.0 mm white back, black lines
  0.4 mm proud, like the user's reference). Concept art from Meshy (`output/ornament-art/`) is traced with
  `python -m cad.ornament_trace IMAGE NAME`: lines thickened to >= 1.6 mm, spaces a 4 mm marker tip can't enter
  filled black, 76 mm ball. `coloring_ornaments` holds the code-drawn drafts and the marker-tip `check`;
  `cad/ornament_fixes.py` holds per-image hand edits applied before tracing (gift lid, reindeer antlers).
  `python -m cad.ornament_svg`: SVGs of the art for Fusion (lines / back / both, mm, 100 mm ball), made colorable:
  lines >= 1.6 mm, every white space fits a 1 mm marker tip (checked in report.json). `--line 1.2 gift` redraws the
  strokes at an even width from their centerlines (round solid dots stay solid); `--perfect-dots` turns polka dots
  into exact outlined circles (Hough search on the centerlines), `--solid-ring` fills the hanging ring black.
- `cad/gift_ornament.py`: stand-alone gift box color-in ornament drawn as exact geometry (no tracing): ~91 x 95 mm,
  1.2 mm lines, perfect outlined polka dots, V-notched bow tails, hook hole through the solid knot; SVGs + 2-color 3MF (1.0 mm back, lines +0.4 mm).
- `cad/puzzle_soldier.py`: kids' tray puzzle of the Framingham Shoppers World soldier (8 in tall, traced from the
  user's front photo, widened 1.5x). 8 pieces with small colors as flush inlays; the board floor is colored under
  each piece. One plate (256 mm bed), 8 filaments. `python -m cad.puzzle_soldier`.
- `cad/soldier_figure.py`: 12 in standing Framingham soldier in 5 snap-together pieces (hat, head, torso, legs + base,
  rifle), 8 colors, for the user's Bambu Lab H3C (330x320x325 mm, 9 toolheads). Dimensions were solved from the user's
  four photos with perspective removed. Plugs point up, sockets down; grip is `RIDGE - CLEAR`. Writes an all-pieces plate, one
  3MF per piece and `fit-test.3mf` (joints only). `python -m cad.soldier_figure`.
  Options: `pieces(gender, held)` with a female head and a candy cane that fits the rifle's peg hole and hand grip.
  Personalized base (one 3MF, for shop orders): `--front "..." --top "..." --back "..."`.
- `cad/soldier_viewer.py` + `shopify/`: 3D viewer of that soldier for the user's Shopify store (gender, skin tone, rifle or
  candy cane; syncs with the product page's variant picker). Rebuild and install steps: `shopify/README.md`.
- `cad/wizard_staff.py`: 5 ft gnarled-wood wizard's staff in 6 upright prints (H2D, <300 mm each): keyed spigot/socket
  joints, 22.6 mm bore for a hidden 1/2" Sch 40 PVC core (closed foot), head with a cup for a bubble maker
  (`WAND_*` are placeholders until the wand is measured). `python -m cad.wizard_staff`.
- `tests/`: offline tests against a fake Meshy API (`tests/fakes.py`). No key or credits needed.

## Conventions

- API key comes from the `MESHY_API_KEY` env var. Never print it, log it, or write it to files.
- Anything that calls Meshy costs credits except `balance` and print analysis. Validate inputs before the
  first paid call so a bad combination never wastes credits. Use `--dry-run` and
  confirm with the user before spending.
- API reference: https://docs.meshy.ai/llms.txt and the OpenAPI spec at https://docs.meshy.ai/openapi.json.
  Creative Lab endpoints are not in the OpenAPI spec; use https://docs.meshy.ai/api/creative-lab-<name>.md.
  Check them before adding endpoints or parameters; prices in `pipeline.py` are from the docs and may drift.
- Run tests: `python -m pytest -q`. Lint: `ruff check meshy3d tests`.
