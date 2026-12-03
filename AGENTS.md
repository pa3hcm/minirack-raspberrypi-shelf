# AGENTS.md: minirack-raspberrypi-shelf design rules

Instructions for anyone (human or AI agent) changing this project. [README.md](README.md) is the builder's guide.

This is a **separate project** from `../minirack`. Never modify anything in `../minirack`; this project only *reads* its generator for the fit check. Never change anything on the Pis themselves (pooky, jon, vpn, rbackup) without the owner's explicit go-ahead.

## 1. Sources of truth

| What | Source | Output |
|---|---|---|
| Case geometry, laser/print files, assembly, viewer, fit report | [generator/shelf.py](generator/shelf.py) + [generator/viewer_template.html](generator/viewer_template.html) | `laser/`, `print/`, `assembly/` |
| README pictures of the case | [generator/render_png.py](generator/render_png.py) | `docs/img/shelf_*.png`, `in_rack.png` |
| Wiring diagram | [generator/wiring.py](generator/wiring.py) (stdlib only) | `docs/img/wiring.svg` |
| Input board build drawing | [generator/input_board.py](generator/input_board.py) (stdlib only) | `docs/img/input_board.svg` |
| Display software | [software/](software/) + [.github/workflows/oled-status.yml](.github/workflows/oled-status.yml) | Docker image `pa3hcm/oled-status` on Docker Hub (arm64 + arm/v7) |

- **Never hand-edit generated files.** Regenerate (README §7):
  ```bash
  cd generator && .venv/bin/python shelf.py && .venv/bin/python render_png.py ../assembly ../docs/img && python3 wiring.py && python3 input_board.py
  ```
- **Generator dependencies:** only `manifold3d`, `numpy`, `ezdxf` and the standard library.
- **Display software:** keep the container small and light on memory (owner). The app uses only the Python standard library at runtime, plus `gpiod` (libgpiod v2) for the button; the image is Alpine + `python3`, `py3-libgpiod`, `tzdata`, with no pip. The SSD1306 is driven directly over `/dev/i2c-N` (`app/display.py`), the Docker API is plain HTTP (`app/collectors/docker_status.py`), and pages draw on `app/bitmap.py`, not Pillow. Pillow is only a dev dependency of `tools/preview.py`.
- **Container workflow:** [.github/workflows/oled-status.yml](.github/workflows/oled-status.yml) runs the tests, then builds `linux/arm64,linux/arm/v7` and pushes to Docker Hub `pa3hcm/oled-status` (secret `DOCKERHUB_TOKEN`). Actions are pinned to commit SHAs with the version in a comment; check it with actionlint.
- **Parameters:** builder measurements and preferences go in `DEFAULTS`, each with a CLI flag. Derived values are computed in `Cfg`.
- **License:** the whole repository is CC BY-NC 4.0 (owner's decision). `LICENSE` holds the official legal code exactly as Creative Commons publishes it; don't edit it, and put the copyright line in README §8 instead. GitHub shows this license as "Other" because it doesn't auto-detect CC BY-NC; that is expected, so don't try to fix it by changing `LICENSE`. Hand-written source files (Python, Dockerfile, compose) start with `SPDX-FileCopyrightText` and `SPDX-License-Identifier: CC-BY-NC-4.0` comments. Don't copy third-party files into the repository unless their license allows it under these terms, and name them in README §8.
- **Public repository:** this repo is public on GitHub (`pa3hcm/minirack-raspberrypi-shelf`). Never commit secrets (passwords, tokens, keys, `software/host.env`); host-specific `.env` files in `software/hosts/` hold only check settings. Keep host details (versions, services, storage, survey results) out of the repository: the owner considers them private. The fit check expects `../minirack` (github.com/pa3hcm/minirack) checked out next to this repository.

## 2. Hard requirements (from the owner)

| Requirement | How it is met |
|---|---|
| 10" rack, 1U, fits the minirack | 254 × 43.66 mm panel; the fit check passes in **every U** of 4/6/8/10/12U |
| Depth ≤ 150 mm, button caps excluded (owner) | panel 4 + floor 143 = 147; the caps stick out 7 mm more (`MAX_CAP_OUT` 8); rules in the fit report |
| Input board accessible from the rear | board behind the Pi, J1 facing the open rear (no rear wall) |
| Front panel: display centred horizontally, blue button left, red button right, both **below** the display (owner accepted the display ~8 mm above mid-height); Pi ports on the right | OLED lit area at x = 0, z = `oled_z`; buttons at ±`btn_x`, z = `btn_z` (0 → computed); Pi at `pi_x0` |
| Buttons: TC-MT250ABL (blue, display), TC-MT250ART (red, reset), M7; made for panels up to 2 mm | 7.2 mm hole through a `btn_web` (1.5 mm) web at the front of the holder plate; the switch goes in from the back, its Ø9.5 body in a counterbore `btn_cbore` (11 mm as printed; ≥ 10 mm and ≥ body + 0.6); the nut goes on the front and sits inside the 12 mm panel hole (owner) |
| Red button resets the Pi | Pi 4: J2 RUN + GND. Pi 5 has no RUN pin: J2 power-button pads (owner agreed) |
| Pi powered over GPIO from the rack 5 V PSU | input board → pins 2, 4 (5 V), 6, 14 (GND) |
| 128x32 OLED only | software and holder are 128x32 only |
| 4 mm plywood first, prints only when needed | only the OLED holder is printed: 0.91" modules have no mounting holes |
| OLED holder is L-shaped and bolted to the floor | upright plate with the module pocket against the panel back; foot bolted through the floor (2 × M2.5); no screws through the front panel. Plate and foot are equally wide (owner's choice) |
| OLED holder prints without supports | printed standing on its foot (as installed). The pocket, relief and pin-slot ceilings are 45° ramps rising to the front (the rim above the pocket widens towards the top, `HOLDER_RIM` thick at the front); the button holes and counterbores stay round (owner's choice) |
| Buttons mount **only** in the holder | the holder plate carries the buttons (switch from the back, nut on the front); the front panel has 12 mm clearance holes (`btn_panel_hole`) for the caps. Buttons sit side by side below the window, `btn_gap` (3 mm) of panel between their holes |
| Panel holes line up with the OLED window | the window is widened (`window_w` = 2·`btn_x` + hole) so its ends line up with the holes' outer edges; it must stay inside the OLED glass |
| rbackup carries a USB disk (82 × 111 × 15 mm, no mounting holes) | front left, connector face against the front panel; 18 × 10 mm panel hole in front of the connector (right edge 22 mm from the disk's right side); printed clamp: 2 cradles bolted to the floor + 2 clamp bars; side walls moved 1.5 mm out (`wall_inset` 2.5) to make room (owner's choice) |
| All fasteners M2.5 | Pi, input board and OLED holder all use M2.5 (2.9 mm clearance, `M25_CLEAR`); don't introduce other sizes |

## 3. Coordinates and interface

- **Unit coordinates (mm)**, same as minirack-topfan:
  - x: 0 = rack centre line
  - y: 0 = back face of the front panel; + is backwards
  - z: 0 = bottom edge of the front panel, 0.4 mm above the U boundary
- **In the minirack:** global = (`W_OUT/2 + x`, `rail_face_y + y`, `rail_z0 + (u−1)·U + 0.4 + z`).
- **Interface constants** (re-check them if the minirack changes):
  - rail opening 220.5 mm, so the floor is ≤ 218.5 mm wide
  - panel cut-outs stay within |x| ≤ 104
  - nothing above z = 44.05 (the next U)
- **Variants:**
  - `std`: pooky, vpn (bare Pi, `pi_lift`).
  - `disk`: rbackup, `std` plus the USB disk. It has its own front panel and floor.
  - `nvme`: jon (`pi_lift_nvme`); only the front panel differs.
  - All three are checked (overlaps, rules, every U of every rack height).

## 4. Design rules (all in the fit report)

- **Floor underside:** `floor_z` ≥ 2 mm, so screw heads under the floor stay in our U.
- **Panel cut-outs:**
  - ≥ 4 mm of panel above the port opening
  - ≥ 4 mm between the port opening and the side-wall mortise
- **Buttons:**
  - The 12 mm panel holes stay below the OLED pocket (≥ 0.5 mm) and are filled all round by the holder plate.
  - ≥ 3 mm of panel between the two button holes, and between a button hole and the port opening.
  - The two button nuts clear each other (≥ 1 mm).
  - The window ends line up with the holes' outer edges, and the window stays ≥ 0.3 mm inside the glass.
  - The counterbores clear the holder foot; this sets `btn_z` (foot top + counterbore/2 + 0.2). The corner fillet is cut away behind the buttons.
  - The button nuts (front) fit inside the panel holes: across corners + 1 ≤ `btn_panel_hole`, thickness ≤ panel.
  - The floor bolts sit outside the button holes, as far out as the foot allows (nut traps ≥ 1.5 mm inside its ends). Their nuts and bolt ends (flush with the foot top) stay ≥ 0.5 mm below the switch bodies. The M2.5 nuts go into their traps before the buttons; the switch bodies then keep them there.
  - The web is 1–2 mm (the switches' clamping range); the counterbore is ≥ 10 mm, takes the switch body (`btn_body_d` + 0.6), keeps ≥ 1.5 mm between the two, stays ≥ 0.8 mm below the OLED pocket and above the foot.
  - ≥ 5 mm of panel above the OLED window.
  - The cap passes the panel hole and reaches through the panel; it sticks out ≤ `MAX_CAP_OUT` (8 mm) in front.
  - Thread ≥ web + nut + 0.5 mm.
  - The holder stays ≥ 1 mm from the Pi.
- **OLED holder:**
  - Plate and foot are equally wide; the plate width is set by the OLED pocket and the buttons (widening it would take the USB disk's play on rbackup).
  - The nuts on the foot clear the corner fillet.
  - The bolts sit in solid floor.
  - The foot clears the floor vents.
  - The OLED plug clears the foot.
- **Ports:** the port faces sit `port_recess` behind the panel front; the PCB edge stays behind the panel. The opening is 1 mm around the port span of a Pi 4 and a Pi 5 (`PORT_Y0` … `PORT_Y1`).
- **GPIO plugs:** ≥ 4 mm between the top of the Dupont plugs and the next U, so the wires can bend.
- **Floor vents** (`floor_vents()`): a honeycomb like the minirack's top/bottom panels (owner's choice): pointy-top hexagons `vent_hex` (10 mm across the flats), `vent_web` (3.5 mm, ≥ 3), every other row shifted half a pitch, centred on x = 0. A hexagon is kept only when it lies fully inside the floor, ≥ 6 mm from its edges, ≥ 3 mm from the side walls over their full length (not just their mortises), ≥ 4 mm from every fastener hole, and not under the holder foot. Never place vents by hand.
- **Floor fingers** into the front panel: `floor_tabs` (4) fingers, 20 mm wide, spread evenly between the side walls. Every finger slot keeps ≥ 4 mm of panel to the button holes, OLED window and port opening (both variants).
- **USB disk (rbackup):**
  - ≥ 0.5 mm play to the left wall and the OLED holder (`disk_play`).
  - The disk sits ≥ 0.5 mm above the holder foot (`CRADLE_T` 6 mm, so the M2.5 × 10 floor bolts end flush under the disk).
  - ≥ 4 mm of panel around the USB hole.
  - The rear stop stays on the floor.
  - The disk stays clear of the input board, the Pi and the button bodies.
  - Cradle nut traps follow the print rules; the post's nut slot is a flat-roofed bridge, opening to the flange side.
- **Input board:**
  - It sits behind the Pi, on the floor, with J1 at the rear.
  - It stays out of the microSD access lane: the card (`SD_Y0` … `SD_Y1`) plus `sd_lane` (6 mm) on each side, from the card to the open rear.
  - With `board_x` = 0 it is placed just left of that lane.
- **Assembly:**
  - Glued: panel, floor and side walls.
  - Screwed: Pi, input board, OLED holder (to the floor).
  - Visible tab ends on the front are accepted.
- **Overlaps:** internal overlaps are only allowed for pairs in `TOUCHING`, which touch by design.

## 5. Output rules

- **Laser files:**
  - SVG with red `#ff0000` 0.1 mm cut lines and a blue do-not-cut sheet outline.
  - DXF R2010 in mm, layer `CUT`.
  - Kerf is applied once, at export.
  - Parts are auto-nested on 600 × 400 sheets in the quantities `shelves_std` / `shelves_disk` / `shelves_nvme`.
- **Print files:**
  - STL in print orientation, no supports.
  - Nut traps are M2.5 nut AF + 0.3 (`TRAP_PLAY`), nut thickness + 0.2 deep, with ≥ 1.5 mm of material around them.
  - Traps lying on their side in print orientation get a corner pointing up, so the roof supports itself.
  - No overhang steeper than 45° except short flat bridges (≤ 5 mm) anchored on both sides and round horizontal holes ≤ 12 mm (the OLED holder's button holes stay round, owner's choice).
- **Fit report:** any FAIL gives exit code 1.
- **Viewer:**
  - Self-contained.
  - Loads only three.js r128 (cdnjs) and OrbitControls 0.128.0 (jsDelivr).
  - Has a version switch: Plain / NVMe / Disk (`VIEW_VARIANTS`), with `#std`, `#nvme` or `#disk` in the URL.
  - Parts with the same geometry in every version are stored once; others are stored per distinct geometry, tagged with their versions (`vs`).
  - One list entry per part. Entries that don't exist in the current version are hidden.
  - Also shows the shelf in U3 of the 8U minirack.
- **Diagrams:** after every change, look at the rendered SVG. Check for overlapping labels, and that nothing is off the canvas.
- **Wiring:** the diagram's pin numbers must match `software/` (`BUTTON_GPIO` = 26) and the README.

## 6. Verification checklist

1. `.venv/bin/python shelf.py` exits 0, and `assembly/fit_report.md` says **PASS**.
2. Re-render, then look at `docs/img/shelf_*.png`, `laser/sheet_4mm_*.svg`, `wiring.svg` and `input_board.svg`.
3. Screenshot `assembly/viewer.html` in a headless browser:
   ```bash
   google-chrome --headless=new --use-angle=swiftshader --enable-unsafe-swiftshader --screenshot=… file://…/assembly/viewer.html
   ```
4. Software: `python -m pytest tests` in `software/`.
5. Update README.md and this file if a decision changed.

## 7. Open assumptions (MEASURE)

- **OLED module:** PCB 39 × 12 mm (measured 38, but the first print was 1 mm too tight; widened on the pin side so the glass and window stay put). Still to measure: glass 30 mm wide starting 1.8 mm from the PCB end away from the pins, lit area 22.4 × 5.6 mm, lit-area centre 16 mm from the PCB end away from the pins, glass + PCB 2.8 mm.
- **Buttons:** inserted from the back, nut on the front (owner). Clamping range up to 2 mm (owner). From [Conrad's drawing](https://www.conrad.com/en/p/tru-components-tc-15283060-pushbutton-250-v-ac-1-a-1-x-off-on-momentary-o-x-h-9-5-mm-x-29-mm-1-pc-s-bulk-3820765.html) of the TC-15283060 (same series, assumed identical to the blue/red ones): M7 × 0.75 thread 6 mm in front of the shoulder, Ø9.5 body 10 mm + solder lugs 6.5 mm behind it, Ø6 plunger 3.5 + cap 3 mm in front of the thread, panel cut-out 7 mm. Still to measure: the nut (assumed 10.4 mm across corners, 2 mm thick).
- **Pi:** the ports stick out 3.0 mm past the PCB edge; tallest port 16 mm.
- **jon:** the Pi's underside sits 14 mm above the shelf floor on the NVMe base.
- **rbackup:** not surveyed yet; assumed to be a bare Pi (std Pi height) with the USB disk.
- **USB disk:** connector centre 7.5 mm above the disk's underside (`disk_conn_dz`), i.e. centred.
