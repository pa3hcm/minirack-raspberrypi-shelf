# AGENTS.md: minirack-raspberrypi-shelf design rules

Instructions for anyone (human or AI agent) changing this project. [README.md](README.md) is the builder's guide.

This is a **separate project** from `../minirack`. Never modify anything in `../minirack`; this project only *reads* its generator for the fit check. Never change anything on the owner's Pis themselves without the owner's explicit go-ahead.

## 1. Sources of truth

| What | Source | Output |
|---|---|---|
| Case geometry, laser/print files, assembly, viewer, fit report | [generator/shelf.py](generator/shelf.py) + [generator/viewer_template.html](generator/viewer_template.html) | `laser/`, `print/`, `assembly/` |
| README pictures of the case (Pi 4 iso at the top with the other three versions small below it; all four fronts in §7, in the version order) | [generator/render_png.py](generator/render_png.py) | `docs/img/shelf_*.png`, `in_rack.png` |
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
| Depth ≤ 160 mm, button caps excluded (owner; raised from 150 so the 5 V plug is protected) | panel 4 + floor 153 = 157; the plug in J1 ends ≥ 2 mm inside the floor; the caps stick out 7 mm more (`MAX_CAP_OUT` 8); rules in the fit report |
| No extra vents in the added depth (owner) | vents only within `vent_depth` (143): the honeycomb grid is laid out over that area, so the pattern is identical to the 143 mm floor |
| Printed spacers (owner) | 6 per shelf, 5 mm high, Ø6 with a 3 mm hole (`spacer()`, `print/spacer.stl`): 4 under the Pi, 2 under the input board (`board_standoff` = `pi_lift` = 5). M2.5 × 14 from under the floor, nut on top |
| Pluggable 5 V input (owner) | J1 = Phoenix 1759017 (MSTB 2,5/2-G-5,08) right-angle header on the input board, mating face to the rear; Phoenix 1757019 (MSTB 2,5/2-ST-5,08) screw plug on the PSU cable. Only the Pi shelves (owner); the PSU shelf keeps its screw terminals |
| Input board accessible from the rear | board behind the Pi, J1 facing the open rear (no rear wall) |
| Front panel: display centred horizontally, the buttons in a column **right of** the display, black on top, red below (owner, 2026-12-11); Pi ports on the right | OLED lit area at x = 0, z = `oled_z`; buttons at x = `btn_x`, z = `btn_z_top` / `btn_z_bot` (0 → computed); Pi at `pi_x0` |
| Buttons: TRU COMPONENTS MT250 series, black (display; replaced the blue TC-MT250ABL, owner), TC-MT250ART (red, reset), M7; made for panels up to 2 mm | 7.2 mm hole through a `btn_web` (1.5 mm) web at the front of the holder plate; the switch goes in from the back, its Ø9.5 body in a counterbore `btn_cbore` (11 mm as printed; ≥ 10 mm and ≥ body + 0.6); the nut goes on the front and sits inside the 12 mm panel hole (owner) |
| Red button resets the Pi | Pi 4: J2 RUN + GND. Pi 5 has no RUN pin: J2 power-button pads (owner agreed) |
| Pi powered over GPIO from the rack 5 V PSU | input board → pins 2, 4 (5 V), 6, 14 (GND) |
| 0.96" 128x64 OLED only (owner, 2026-12-11; replaced the 0.91" 128x32, which failed within days) | software (8 lines of 21 characters) and holder are 128x64 only |
| 4 mm plywood first, prints only when needed | only the OLED + button holder (and the disk clamp, spacers) are printed |
| OLED holder is L-shaped and bolted to the floor | upright plate with the module pocket against the panel back; foot behind the plate, bolted through the floor (2 × M2.5, one at each end; owner: the floor bolts may move); no screws through the front panel. Plate and foot are equally wide (owner's choice) |
| The OLED is held, never pressed against the panel | the board sits on 4 printed pegs through its mounting holes; the glass stays `oled_gap` (0.3 mm) behind the panel; the pegs reach further in front of the board than that, so the panel keeps it on them |
| OLED holder prints without supports | printed standing on its foot (as installed). The pocket and relief ceilings are 45° ramps rising to the front (the rim above the pocket widens towards the top, `HOLDER_RIM` thick at the front); the pegs are diamonds (45° flanks); the header notch is open at the top; the button holes and counterbores stay round (owner's choice) |
| Buttons mount **only** in the holder | the holder plate carries the buttons (switch from the back, nut on the front); the front panel has 12 mm clearance holes (`btn_panel_hole`) for the caps. Buttons sit one above the other right of the window, `btn_gap` (3 mm) of panel between their holes and between the holes and the window |
| Front-panel lettering (owner) | engraved in Poppins (owner): top right "HCM" bold + "rack" italic; top left the shelf title in italic with the Pi model (owner), e.g. "Raspberry Pi 4 Shelf with USB storage"; `{pi}` in `title_*` is filled from `pi_std` / `pi_disk` / `pi_nvme`, so title and port labels always agree; "Status" right of the black button, "Pwr/Rst" right of the red one; "USB 2.0" / "USB 3.0" / "Ethernet" below the Pi's ports; "USB storage" below the disk's USB hole; engraved lines: vertical over the side walls, horizontal through the top line, no line where text is. All lettering shows in the renders and the viewer |
| The Pi 4 with USB storage shelf carries a USB disk (82 × 111 × 15 mm, no mounting holes) | front left, beside the OLED holder, connector face 0.3 mm behind the panel; 18 × 10 mm panel hole in front of the connector (right edge 22 mm from the disk's right side); printed clamp: 2 cradles bolted to the floor + 2 clamp bars; side walls moved 1.5 mm out (`wall_inset` 2.5) to make room (owner's choice) |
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
  - Order and names (owner), everywhere in docs, reports, renders and the viewer: **Pi 4**, **Pi 4 with USB storage**, **Pi 5**, **Pi 5 with NVMe**. Code keys: `std`, `disk`, `std5`, `nvme`.
  - `std` (Pi 4): bare Pi on printed spacers (`pi_lift`).
  - `disk` (Pi 4 with USB storage): `std` plus the USB disk. It has its own front panel and floor.
  - `std5` (Pi 5, owner): the plain shelf with a bare Pi 5, "Raspberry Pi 5 Shelf". Same cut-outs as `std`; its own front panel only for the lettering (Pi 5 title and port order), `shelves_std5` (1) to cut. Code: `pi=5` passed to `assemble()` / `engraving()`.
  - `nvme` (Pi 5 with NVMe): Pi 5 on its NVMe base (`pi_lift_nvme`); only the front panel differs.
  - **No hostnames** (owner) in the documentation, reports, renders or viewer: name shelves by version only.
  - All four are checked (overlaps, rules, lettering, every U of every rack height).

## 4. Design rules (all in the fit report)

- **Floor underside:** `floor_z` ≥ 2 mm, so screw heads under the floor stay in our U.
- **Panel cut-outs:**
  - ≥ 4 mm of panel above the port opening
  - ≥ 4 mm between the port opening and the side-wall mortise
- **Buttons:**
  - The 12 mm panel holes are filled all round by the holder plate.
  - ≥ 3 mm of panel between the OLED window and the button holes, between the two button holes, and between a button hole and the port opening.
  - The two button nuts clear each other (≥ 1 mm).
  - The red button sits as low as allowed: ≥ 4 mm of panel above the floor finger slots, its switch body ≥ 0.5 mm above the foot; this sets `btn_z_bot`. The corner fillet is cut away under the button bodies.
  - The button nuts (front) fit inside the panel holes: across corners + 1 ≤ `btn_panel_hole`, thickness ≤ panel.
  - The floor bolts sit at the ends of the foot (nut traps ≥ 1.5 mm inside its ends); the right one is under the button bodies. Their nuts and bolt ends (flush with the foot top) stay ≥ 0.5 mm below the switch bodies. The M2.5 nuts go into their traps before the buttons; the switch bodies then keep them there.
  - The web is 1–2 mm (the switches' clamping range); the counterbore is ≥ 10 mm, takes the switch body (`btn_body_d` + 0.6), keeps ≥ 1.5 mm between the two, stays ≥ 0.8 mm beside the OLED pocket and inside the plate.
  - ≥ 5 mm of panel above the OLED window.
  - The cap passes the panel hole and reaches through the panel; it sticks out ≤ `MAX_CAP_OUT` (8 mm) in front.
  - Thread ≥ web + nut + 0.5 mm.
  - The holder stays ≥ 1 mm from the Pi.
- **OLED holder:**
  - Plate and foot are equally wide; the plate width is set by the OLED pocket and the button column.
  - The pocket starts `HOLDER_WALL` above the floor (the foot is behind the plate), which sets `oled_z`; the plate stays ≥ 2 mm below the panel top.
  - The window (lit area + 0.8 mm all round) lies on the glass with ≥ 0.3 mm to spare.
  - Pegs: diamonds 0.3 mm thinner than the holes (≥ 1.4 mm), clear of the glass, tips behind the panel; the relief behind the board stays between the peg rows; the header notch clears the pegs.
  - The nuts on the foot clear the corner fillet.
  - The bolts sit in solid floor.
  - The foot clears the floor vents.
  - The OLED plug clears the foot.
- **Ports:** the port faces sit `port_recess` behind the panel front; the PCB edge stays behind the panel. The opening is 1 mm around the port span of a Pi 4 and a Pi 5 (`PORT_Y0` … `PORT_Y1`).
- **GPIO plugs:** ≥ 4 mm between the top of the Dupont plugs and the next U, so the wires can bend.
- **Floor vents** (`floor_vents()`): a honeycomb like the minirack's top/bottom panels (owner's choice): pointy-top hexagons `vent_hex` (10 mm across the flats), `vent_web` (3.5 mm, ≥ 3), every other row shifted half a pitch, centred on x = 0. A hexagon is kept only when it lies fully inside the floor, ≥ 6 mm from its edges, ≥ 3 mm from the side walls over their full length (not just their mortises), ≥ 4 mm from every fastener hole, ≥ `vent_web` from the microSD finger hole, and not under the holder foot. The owner left out the row nearest the front panel (`vent_skip_front` = 1: the first rows that contain vents are dropped) and the area behind the Pi, right of the input board (rear right corner, next to the microSD finger hole). Never place vents by hand.
- **Floor fingers** into the front panel: `floor_tabs` (4) fingers, 20 mm wide, spread evenly between the side walls. Every finger slot keeps ≥ 4 mm of panel to the button holes, OLED window and port opening (both variants).
- **USB disk (Pi 4 with USB storage):**
  - `disk_side_gap` (0.65) from the left wall; this fixes the USB hole in the cut panel, so don't change it.
  - Beside the OLED holder (≥ 0.5 mm), the disk sits `disk_front_gap` behind the panel. If it overlaps the holder in x, it sits ≥ 0.5 mm behind the holder plate (`disk_holder_gap`), the fit report states how far the USB plug must reach, and the holder's corner fillet is cut away under the disk.
  - The disk sits ≥ 0.5 mm above the holder foot (`CRADLE_T` 6 mm, so the M2.5 × 10 floor bolts end flush under the disk).
  - ≥ 4 mm of panel around the USB hole.
  - The rear stop stays on the floor.
  - The disk stays clear of the input board, the Pi and the button bodies.
  - Cradle nut traps follow the print rules; the post's nut slot is a flat-roofed bridge, opening to the flange side.
- **Input board:**
  - It sits behind the Pi, on the floor, with J1 at the rear.
  - It stays out of the microSD access lane: the card (`SD_Y0` … `SD_Y1`) plus `sd_lane` (6 mm) on each side, from the card to the open rear.
- **microSD finger hole** (owner: swapping the card was hard): a rounded hole in the floor, `sd_hole_w` × `sd_hole_d` (25 × 26, owner: 25 wide), centred on the card, starting `sd_hole_under` (8 mm) under the card's end. It may be 0.5 mm wider than the access lane on each side (the lane keeps the input board clear above the floor; widening the lane would move the board's floor holes). Rules: ≥ 18 mm wide, ≥ 5 mm under the card, ≥ 15 mm behind it, centred on the card, ≥ 4 mm from fastener holes, mortises and edges on both floors.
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
  - Front-panel lettering: filled outlines, SVG group `engrave` (black fill), DXF layer `ENGRAVE`; not kerf-compensated; turned with its panel when nested. ≥ 0.6 mm from every cut edge and inside the rail opening (checked).
  - Fonts: Poppins Bold and Italic in `generator/fonts/` with their `OFL.txt` (SIL OFL 1.1, named in README §8; keep the license file with them). Outlines come from the font files via `fontTools` (installed with `ezdxf`). Missing fonts are a FAIL.
  - The top line is sized by cap height (`engrave_h`); all labels share one size, set by the ink height of the taller button label (`label_h`, slash included). Button labels are centred between the button hole and the window.
  - Port labels follow the Pi model behind each panel (`pi_std` / `pi_disk` / `pi_nvme`, `PI_PORTS`; the Pi 5 swaps Ethernet and USB 2.0; the 3D Pi uses the same layout). They go `label_gap` below the port opening (owner: port labels below the ports). "USB storage" goes `label_gap` below the disk's USB hole.
  - Frame (owner): `frame_w` lines; vertical just outside the side walls' outer faces (owner: the line stays visible after cutting), `frame_cut` (0.4) outside their slots so they run unbroken from the panel bottom up to the top line's mid-height; horizontal at that height between them, with `frame_gap` around the title and the brand; `frame_stub` of line between each corner and the text. Lines are clipped `frame_cut` from every cut; text keeps ≥ 0.6 mm. Both checked.
  - Lettering items stay ≥ 1 mm apart (checked).
  - 3D model: the lettering is a dark part (`engraving`) in a flush `ENGRAVE_D` (0.3 mm) recess in the panel face, so the renders, the in-rack picture and the viewer show it. Keep it in every image and viewer version.
  - Kerf is applied once, at export.
  - Parts are auto-nested on 600 × 400 sheets in the quantities `shelves_std` / `shelves_disk` / `shelves_std5` / `shelves_nvme`.
- **Print files:**
  - STL in print orientation, no supports.
  - Nut traps are M2.5 nut AF + 0.3 (`TRAP_PLAY`), nut thickness + 0.2 deep, with ≥ 1.5 mm of material around them.
  - Traps lying on their side in print orientation get a corner pointing up, so the roof supports itself.
  - No overhang steeper than 45° except short flat bridges (≤ 5 mm) anchored on both sides and round horizontal holes ≤ 12 mm (the OLED holder's button holes stay round, owner's choice).
- **Fit report:** any FAIL gives exit code 1.
- **Viewer:**
  - Self-contained.
  - Loads only three.js r128 (cdnjs) and OrbitControls 0.128.0 (jsDelivr).
  - Has a version switch: Pi 4 / Pi 4 with USB storage / Pi 5 / Pi 5 with NVMe (`VIEW_VARIANTS`), with `#std`, `#disk`, `#std5` or `#nvme` in the URL.
  - Parts with the same geometry in every version are stored once; others are stored per distinct geometry, tagged with their versions (`vs`).
  - One list entry per part. Entries that don't exist in the current version are hidden.
  - Also shows the shelf in U3 of the 8U minirack.
- **Colours in images and the viewer:** the button caps are separate parts in their real colours, `btn_cap_black` (display, top) and `btn_cap_red` (reset, below); thread, nut and body stay metal (`buttons`). Keep them in sync with the bought buttons.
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

- **OLED module (0.96" 128x64):** all typical values, none measured yet: PCB 27.3 × 27.8 mm, glass 26.7 × 19.3 mm (1.6 mm incl. adhesive) centred on the PCB, lit area 21.74 × 10.86 mm, 2 mm above the PCB centre, glass + PCB 2.8 mm, mounting holes Ø2 mm at 23.3 × 23.8 mm, pin row 1.6 mm below the top edge (`OLED_HDR_DZ`). Print one holder and test-fit a module before cutting panels.
- **Buttons:** inserted from the back, nut on the front (owner). Clamping range up to 2 mm (owner). From [Conrad's drawing](https://www.conrad.com/en/p/tru-components-tc-15283060-pushbutton-250-v-ac-1-a-1-x-off-on-momentary-o-x-h-9-5-mm-x-29-mm-1-pc-s-bulk-3820765.html) of the TC-15283060 (same series, assumed identical to the black/red ones): M7 × 0.75 thread 6 mm in front of the shoulder, Ø9.5 body 10 mm + solder lugs 6.5 mm behind it, Ø6 plunger 3.5 + cap 3 mm in front of the thread, panel cut-out 7 mm. Still to measure: the nut (assumed 10.4 mm across corners, 2 mm thick).
- **Pi:** the ports stick out 3.0 mm past the PCB edge; tallest port 16 mm.
- **J1 mated length:** header body `j1_pin_back` (3 mm) in front of its pins, plug overlapping the header by `j1_engage` (7.5 mm); datasheet: header 12 × 10.16 × 8.6, plug 18.3 × 10.16 × 15.
- **Pi 5 with NVMe:** the Pi's underside sits 14 mm above the shelf floor on the NVMe base.
- **Pi 4 with USB storage:** assumed to be a bare Pi 4 (std Pi height, `pi_disk` = 4 for the title and port labels).
- **USB disk:** connector centre 7.5 mm above the disk's underside (`disk_conn_dz`), i.e. centred.
