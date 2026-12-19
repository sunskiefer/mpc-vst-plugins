# Realistic 3D skins with Blender

How to build a native MPC skin (`TUI.json`, `Q-Links.json` and their PNGs) that looks like real hardware, from a 3D model
rendered in Blender plus a few overlays drawn in Python. Each feature names plugins that already do it, so their files
can be opened as a working example. For the same look without a 3D tool, see `docs/SKIN_STUDIO.md`, "Realistic
hardware skins".

Status (2026-12-19, offline): written from the reference plugins' code and design records; nothing here was rendered
for this doc.

What you get:

- a panel plate with real materials, printed legends, wells and shadows;
- knobs, sliders, buttons and lamps that turn, slide and light like the real parts, in every position;
- optionally, a three-quarter product shot of the whole unit for a cover page or the catalog.

## Pipeline at a glance

1. **Layout**: every control's position, in one file both sides read.
2. **Print**: the panel's legends drawn flat at 2x in Pillow.
3. **Blender scene**: geometry, materials and lights, built by a script.
4. **Camera**: the one choice that splits the route:
   - straight down (working pages): render the plate and every moving part in every state, over a shadow catcher;
   - three-quarter (hero shot, pedal): bake the plate once, export `anchors.json`, then draw the moving parts as 2D
     overlays in the render's perspective.
5. **Assemble**: film strips, `TUI.json`, Q-Links (and a control deck for an angled view), from the same layout.
6. **Check and ship**: three-frame test, compare sheet, offline previews, then the device.

## Layout: one source of positions

Keep every control's position in one place that both Blender and the skin script read. If the two disagree, a frame
lands off its spot on the device.

- **Screen-pixel layout file.** A Python script lays out each page in MPC pixels (1280 x 628) and writes a JSON file
  listing every knob, slider slot, button hole and well. Blender builds from it; the same script later writes
  `TUI.json` from it. Reference: JUPE6 (`tools/make_tui.py` writes `build/skin/layout.json`), Weasel-208 (the same).
- **Physical-units geometry module.** For a model built to real dimensions (inches), a shared Python module holds every
  position and both sides import it. Reference: Spacez (`tools/face_geom.py`); Juicez uses flat pixels, 100 px = 1 unit
  (`tools/panel_geom.py`).
- **Measure from the real unit.** Take control sizes and spacing from photos or the manual, by eye against known parts
  (a knob's diameter, a slider's travel). Record what you couldn't read. Reference: JUPE6 (slider pitch about 1.3 cap
  widths, noted in `make_tui.py`).
- **Positions from a reference photo.** Map photo pixels to page pixels with a scale about the unit's centre line
  (`PX`, `PY`), and share the resulting `LAYOUT` with the skin script. The photo stays a private reference. Reference:
  Pedal Rack (`tools/blender/dst1_page.py`, `ts808_page.py`).

## Print: the panel ink as a texture

Draw the printed legends flat in Pillow at 2x, then hand them to Blender as an image with alpha. The print then picks
up the panel's lighting and grain like real ink.

- **What goes in the ink:** legends, section bands, scale ticks and numbers, glyphs (wave shapes), brackets, the
  wordmark. Reference: JUPE6 (`build/skin/ink_*.png`), Spacez (`tools/face_paint.py`), Juicez (`tools/panel_paint.py`).
- **Ink as its own material:** mix the ink in by its alpha as a slightly glossier, lighter finish than the paint, so
  legends catch the light a little. Reference: JUPE6 (`printed_panel()` in `tools/blender/jp6_panel.py`).
- **Readable at screen size:** print larger than the real panel does where needed. Embolden a thin face with Pillow's
  `stroke_width`. Reference: Spacez (lettering enlarged; wordmark moved from Light to Regular so it reads).
- **Aged print and patina.** Generate wear as textures from a fixed seed, so every run shows the same well-used unit: a
  grime map (yellowed patches, dirt in steps and seams, rubbed rings round knobs), a wear map (R pale scratches and
  rubbed edges, G dark chips, B roughness) and the lettering thinned where hands go. One `AMOUNT` sets how worn.
  Reference: Acid-303 (`tools/patina.py`, fed to `tools/blender/case.py`).

## Model and materials in Blender

Build the model in a Python script run by headless Blender (`blender -b -P script.py`), not by hand in the GUI. The
scene then rebuilds from the layout every time, and all geometry, materials and lighting stay original work.

- **Geometry from code.** Make parts with `bmesh` and small helpers (`box`, `cyl`, `knob`), finished with bevel
  modifiers and auto smooth so edges catch light. Reference: Spacez (`knob(..., ribs=44)` for ribbed caps, `box`, `cyl`
  in `tools/render_pedal.py`); JUPE6 (`tools/blender/lib.py` helpers, `bevel`, `smooth`).
- **Cut-ins, not lines.** Slider slots, button wells and vents are thin boxes sunk into the plate, dark floor and a hint
  of wall on the lit side. Reference: JUPE6 (`well` and `vents` in `jp6_panel.py`).
- **Materials from Principled BSDF with noise.** Base colour, roughness, metallic, coat, plus a noise texture into bump
  for grain and a slow noise into roughness for mottle. Examples to copy:
  - charcoal satin paint with fine grain and mottle, translucent buttons that glow red when lit, LED windows: JUPE6
    (`satin_paint`, `glow_plastic`, `led_mat`);
  - worn painted steel: grain, mottle, fine scratches, convex edges rubbed lighter (Geometry Pointiness), grime where
    occluded: Pedal Rack (`worn_paint()` in `tools/blender/lib.py`, the DST-1 and TS808 bodies);
  - brushed silver aluminium with blue print, slim coloured lever caps, bat toggles with coloured tips, collet knobs,
    banana plugs, a gold-contact edge connector: Weasel-208 (`tools/blender/wz_panel.py`);
  - black powder-coated steel face between oiled oak cheeks that throw shadows on it: Pedal Rack BBD-104
    (`tools/blender/common.py`, `panel.py`);
  - black brushed aluminium plate, grey cast chassis, chrome footswitches, soft-black knob caps, smoked display lens:
    Spacez (`material()` table in `tools/render_pedal.py`);
  - textured black steel programmer box with brick-red bands, spun-aluminium knob caps: Juicez
    (`tools/render_plates.py`).
- **Lighting.** A dim studio world plus area lights: a warm key softbox high on the left, a front fill, a cool edge
  light and a warm back strip. Keep the key light top-left, the same light the hand-drawn route assumes (SKIN_STUDIO's
  `LIGHT = -45`), so mixed skins agree. Reference: Spacez (four `area()` lights).

## Camera: straight down, tilted or three-quarter

Pick the camera first: it decides what can be rendered per frame and how the page is laid out.

| Camera | Use it for | Gets you | Costs you | Reference |
|---|---|---|---|---|
| Orthographic, straight down, 1 Blender unit = 100 screen px | Working pages people touch | Controls at their true screen position and size; every moving part can be rendered per frame; the panel fills the page | Reads as a flat panel, less of a product | JUPE6 (`cam_d.type = "ORTHO"`, `ortho_scale` from the page width, `tools/blender/lib.py`); Weasel-208, Pedal Rack |
| Orthographic, tilted a few degrees (13°) | A box or case whose front edge should show, on a working page | Depth from the visible edge, while the face still maps exactly onto layout pixels (y scaled by 1/cos tilt), so drawn controls line up | Only a small tilt works; controls stay flat-on | Acid-303 (`TILT` and `Y()` in `tools/blender/case.py`) |
| Perspective, three-quarter view of the whole unit | Hero shots, cover or patch pages, catalog screenshots; a whole page if you accept the costs | A product photo: chassis, depth, lens, reflections | Touch areas distorted; parts hidden behind knobs; moving parts must be overlays; Q-Links need a separate deck | Spacez (`PERSP`, 55.5 mm lens), Juicez (lens fitted to the page width) |

A plugin can mix them: straight-down working pages and one three-quarter hero page.

## Render: the plate and the moving parts

Render the panel once as the page background, then render every moving part in every state on its own, so each frame
carries its own light and shadow.

- **Plate.** Render the page with no moving parts: the background the MPC draws first. Cycles with denoising; 48
  samples is enough for a cached top-down render, 200 to 260 for a checked-in hero bake. Reference: JUPE6
  (`<page>_bg.png`, `SAMPLES` default 48); Spacez (260 samples, 24 with `--draft`).
- **Parts over a shadow catcher.** Build one part at the origin over a plane set as a shadow catcher in the panel's
  paint, with a transparent film. The frame then holds the part plus the shadow it throws, and lands on the plate
  wherever MPC draws it. Turn on `film_transparent_glass` so clear parts let the panel show through. Reference: JUPE6
  (`render_part()` and `run("parts")` in `tools/blender/lib.py` and `jp6_panel.py`).
- **One render per state:**
  - knobs turned to each frame's angle, lights fixed, so highlights stay put and only the pointer and knurls turn
    (JUPE6, `knob_angles`, `turn()`);
  - slider caps (JUPE6);
  - buttons and lamps lit and unlit, lit ones pressed a hair lower (JUPE6, `button(style, lit)`);
  - two-position switches as two renders, cut into small patches of whole screen pixels (Juicez,
    `sw_<param>_<0|1>.png`);
  - lever caps, bat toggles and collet knobs, each rendered in every position (Weasel-208, `wz_panel.py`).
- **Alternate prints.** When the same plate needs different legends (a second bank's numbers), render it again with the
  other ink. Reference: Juicez (`--bank-b`, `plate_seq_b.png`).
- **Close-up checks.** Render a zoomed crop of one area to inspect materials before a full run. Reference: JUPE6
  (`look` mode).
- **The whole object in a scene.** Render the unit where it lives: a pedal on a carpeted pedalboard with patch cables
  running off it, straight down and scaled so the footswitch fits the page. Render the bare board too, for a setup
  page. Reference: Pedal Rack (`dst1_page.py`, `ts808_page.py`, `BOARD_ONLY=1` in `tools/blender/render_pages.sh`).
- **Hybrid: render the case, keep drawn controls.** Render only the enclosure in Blender, with print and wear, then lay
  an existing skin's 2D knobs, keycaps and toggles on top. A quick way to give an existing skin a real body. Reference:
  Acid-303 (`tools/make_acid_skin.py` lays the earlier skin's knobs and keycaps and Model-72's toggle on the case
  render); Pedal Rack BBD-104 (Model-72 control pictures on the rendered case).
- **Soft shadow edges.** A low light can throw a part's shadow to its frame's edge, where it would end in a straight
  line; fade the outer 10 % of each frame's alpha when stacking the strip. Reference: Pedal Rack
  (`tools/blender/collect.py`).

## Overlays in perspective: anchors, display warp, lamp glow

With a three-quarter camera, parts can't be rendered per frame in place, so draw them in 2D and project them into the
render's perspective. The same tricks work on a top-down page for anything cheaper to draw than to render.

- **Anchor export.** After the bake, project each control's centre and its local x, y and z axis tips to screen pixels
  with `world_to_camera_view`, and save them as `anchors.json`. Any later 2D drawing can then be placed in the render's
  perspective without Blender. Reference: Spacez (`pixel()`, `anchors.json` with `c`, `ex`, `ey`, `ez`); Juicez
  (`anchors_<page>.json`).
- **Pointers on the cap's plane.** For each frame, draw the pointer as points `c + ex·ρ·sin θ + ey·ρ·cos θ` on the cap,
  at 2x, then downsample. The baked knob body never moves. Works only for round knobs with a printed line. Reference:
  Spacez (`face_pointer_strip()` in `tools/make_skin.py`, 127 frames over 300°).
- **Display warped onto the lens.** Draw each display frame flat (text, dot matrix), then map it onto the lens's
  projected corners with a homography. Reference: Spacez (`_homography()`, `warp_display()`, one frame per algorithm).
- **Lamp glow.** Add LED and lamp light as a 2D glow over the plate, one image per state. Reference: Spacez
  (`tools/led_glow.py`).

## Assemble: film strips, TUI.json, Q-Links, control deck

A last Python step turns the renders into the files the MPC reads, from the same layout as the render.

- **Film strips.** Stack each part's frames into one tall PNG per control, frame size from the layout. Reference: JUPE6
  (`make_tui.py` assembles strips from `build/skin/render`); Pedal Rack (`collect.py`); Spacez (127-frame pointer
  strips).
- **Skin files.** Write `TUI.json` and `Q-Links.json` from the layout, so every control sits on its rendered spot.
  Reference: JUPE6 (`make_tui.py`), Spacez and Juicez (`make_skin.py`).
- **Q-Links as columns of four.** Group each Q-Link bank as one vertical column that matches a panel section, read top
  to bottom. Reference: Juicez (FILTER, DCO, MOD, PLAY pages: one section per column).
- **Control deck for angled views.** When a three-quarter unit can't hold Q-Link columns, put a flat deck beside it
  carrying them, styled in the unit's own materials, with a small map of the unit over each column that lights the
  knobs it turns. Touching a knob on the unit selects its column. Reference: Spacez (REVERB, CHARACTER, TONE + OUTPUT
  columns).
- **Live text in a window.** Use the plugin's own value text in display-style windows rather than per-mode labels, and
  size the windows for the longest string. Reference: Spacez (198 px windows; the longest value text runs a few pixels
  over).

## Build, caching and checks

Keep Blender out of the everyday build, and check the result against the real unit before it goes to a device.

Build and caching:

- **Pin Blender in Docker.** Run the render script in a fixed image so every machine gets the same result. Reference:
  JUPE6 (`analogspice-blender`, called from `make_tui.py`).
- **One Blender image for a family of plugins.** Build the image once and share it, with the scene library, across
  plugins. Reference: Pedal Rack, Weasel-208 and JUPE6 share `lib.py` and run in the `analogspice-blender` image; its
  Dockerfile (Blender 4.2.3 LTS) ships in Pedal Rack, Weasel-208 and Acid-303 (`tools/blender/Dockerfile`).
- **Cache by layout.** Re-render only when the layout changes or a flag forces it. Reference: JUPE6
  (`build/skin/render`, `RENDER=1`, `SAMPLES`).
- **Or bake once and check in.** Commit the baked plates and anchors, so a normal build needs only Pillow. Reference:
  Spacez, Juicez (`tools/chassis/`).
- **Draft mode.** A low-sample flag for quick looks. Reference: Spacez and Juicez (`--draft`, 24 samples).
- **Re-lay without re-rendering.** A flag that keeps the last renders and only redraws the 2D layers on top, for quick
  iteration on controls and print. Reference: Acid-303 (`make_acid_skin.py mock --reuse`, plus `--draft`).

Checks:

- **Three frames side by side** (minimum, middle, maximum) for each knob: highlights stay put, only the pointer and
  facets move (SKIN_STUDIO).
- **Parts-against-reference table** in the design record: every part of the real unit, the skin's version, and why any
  difference exists. Reference: Spacez, Juicez, Junkz (`docs/DESIGN.md`).
- **Compare sheet:** the render beside the reference photo. Reference: Spacez (`face_compare.py`, named in its design
  record).
- **Text widths:** measure the longest value text against its window. Reference: Spacez found a 202 px string in a
  198 px window this way.
- **Offline preview, then the device:** previews of every page in the repo (`docs/skin-preview/`) before installing.

Rules:

- Draw and model everything yourself. Use photos only as a reference to measure against; keep them out of the repo and
  the release. Reference: Junkz (photos in a git-ignored `briefs/` folder).
- No maker's name, logo or trademark on the panel; use the plugin's own mark (PORTING "Skin", `catalog/README.md`).
  Reference: Spacez (its own wordmark and logo in the maker's spot).
- Record each font's licence; keep the OFL text beside the font files. Reference: Spacez (`tools/fonts/OFL-*.txt`).
- Never commit Akai's stock skin art.

## Reference plugins

| Plugin | Look | Study it for | Key files |
|---|---|---|---|
| [JUPE6](https://github.com/sd88me/mpc-vst-jupe6) | Synth panel, straight down | One layout for render and skin; satin paint and printed-ink materials; every knob, slider and button rendered per frame over a shadow catcher; Docker Blender with render cache | `tools/make_tui.py`, `tools/blender/lib.py`, `tools/blender/jp6_panel.py` |
| [Weasel-208](https://github.com/sd88me/mpc-vst-weasel208) | Synth panel, straight down | Brushed aluminium and Buchla-style parts (lever caps, bat toggles, collet knobs, banana plugs), all modelled and rendered per state; the shared scene library | `tools/blender/wz_panel.py`, `tools/blender/lib.py`, `tools/make_tui.py` |
| [Pedal Rack](https://github.com/sd88me/mpc-vst-pedalrack) | Pedals on a pedalboard, straight down; a rack case | Whole object in a scene; worn paint; positions from a reference photo; bare-board page; soft shadow edges in strips; hybrid case with drawn controls (BBD-104) | `tools/blender/lib.py`, `dst1_page.py`, `ts808_page.py`, `collect.py`, `panel.py`, `render_pages.sh` |
| [Acid-303](https://github.com/sd88me/mpc-vst-acid303) | Moulded case, tilted orthographic | Tilted camera that keeps layout pixels; seeded patina (grime, wear, aged print); hybrid case with the earlier skin's controls; `--reuse` iteration | `tools/blender/case.py`, `tools/patina.py`, `tools/make_acid_skin.py` |
| [Spacez](https://github.com/GreasyCratez/Spacez) | Pedal, three-quarter | Product-shot camera and lighting; metal, cast and glass materials; anchor export; pointers in perspective; display warp; lamp glow; Q-Link control deck | `tools/render_pedal.py`, `tools/make_skin.py`, `tools/face_geom.py`, `tools/led_glow.py`, `docs/DESIGN.md` |
| [Juicez](https://github.com/GreasyCratez/Juicez) | Synth pages, angled plates | Several pages from one script; two-position switches as pixel patches; alternate-legend renders; Q-Link columns per panel section | `tools/render_plates.py`, `tools/panel_geom.py`, `tools/panel_paint.py`, `tools/make_skin.py` |
| [Junkz](https://github.com/GreasyCratez/Junkz) | Pedal, three-quarter | Where this pedal route started (0.2.0); reference photos kept out of the repo | `tools/render_pedal.py`, `docs/DESIGN.md`, `.gitignore` |
| [Howlz](https://github.com/GreasyCratez/Howlz), [Chirpz](https://github.com/GreasyCratez/Chirpz) | Pedals, three-quarter | More examples of the pedal route with different enclosures | `tools/render_pedal.py`, `docs/DESIGN.md` |
| Model-72, Model-303 | Panels, hand-drawn | The route without Blender: fixed-light knob bodies, 3D module look | `skin/make_skin.py`; method in `docs/SKIN_STUDIO.md` |
