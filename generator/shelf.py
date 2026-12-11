#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Ernest Neijenhuis
# SPDX-License-Identifier: CC-BY-NC-4.0
"""
minirack-raspberrypi-shelf - 1U shelf for a Raspberry Pi 4/5 in the minirack.

Front panel, left to right: 128x64 OLED (centred), a column of two buttons (black
display button on top, red reset/power button below), then the Pi's USB/Ethernet
ports. The Pi sits on the right, ports flush with the panel front; the 5 V input
board sits behind the Pi with its J1 plug facing the open rear. Structure is 4 mm
laser-cut plywood; only the OLED + button holder is printed: an L-shaped bracket
whose foot is bolted to the floor. The OLED board sits on pegs through its
mounting holes, its glass just behind the panel (never pressed against it).

Two front-panel variants are generated:
  std   Pi 4: bare Pi on standoffs
  disk  Pi 4 with USB storage: std + a USB disk front left (own front panel and floor)
  std5  Pi 5: as std, Pi 5 lettering
  nvme  Pi 5 with NVMe: Pi 5 raised on an NVMe base board under the Pi

Generates:
  ../laser/*.svg, *.dxf      cut files (each part + nested 600 x 400 sheets), kerf-compensated;
                             front-panel lettering as filled shapes (SVG black fill, DXF layer ENGRAVE)
  ../print/*.stl             printed parts in print orientation
  ../assembly/*.stl          the shelf assembled (std variant), plus the other versions' differing parts
  ../assembly/viewer.html    interactive 3D viewer
  ../assembly/fit_report.md  dimensions, design rules, fit in the minirack at every U

Requirements:  pip install manifold3d numpy ezdxf
Usage:         python3 shelf.py [--thickness 4.0] [--kerf 0.15] [--pi-lift-nvme 14] ...

Unit coordinates (mm), same as minirack-topfan:
  x = width, 0 = rack centre line (+ = right when seen from the front)
  y = depth, 0 = rail mounting plane (back face of the front panel), + = backwards
  z = height, 0 = bottom edge of the front panel (= U boundary + 0.4 mm)
"""
import argparse
import importlib.util
import math
import os
import struct
import sys

import numpy as np
from manifold3d import CrossSection, FillRule, Manifold, OpType, JoinType

# --------------------------------------------------------------------------- #
# 10" rack standard and the minirack interface
# --------------------------------------------------------------------------- #
U = 44.45
PANEL_W, PANEL_H = 254.0, 43.66      # 1U front panel
HOLE_SPACING = 236.5                 # 10" rack hole centres
RAIL_OPENING = 220.5                 # minirack: clear width between the rails
U_TOP = U - 0.4                      # z of the next U boundary above
OPENING_MAX_X = 104.0                # front-panel cut-outs stay inside the rail opening
SHEET_W, SHEET_H, SHEET_MARGIN, SHEET_GAP = 600.0, 400.0, 10.0, 6.0
MAX_DEPTH = 160.0                    # owner: total depth incl. front panel (the button caps may stick out in front); 160 so the 5 V plug is protected
MAX_CAP_OUT = 8.0                    # owner accepted the button caps 7 mm in front of the panel

DEFAULTS = dict(
    thickness=4.0,         # measured thickness of the 4 mm plywood        <-- MEASURE YOURS
    kerf=0.15,             # laser kerf for 4 mm ply
    slot_clear=0.15,       # extra play in mortises
    body_w=214.0,          # floor width (must pass between the rails: <= 214.5)
    body_d=153.0,          # floor depth behind the rail plane (+ panel = 157; button caps stick out 7 more)
    vent_depth=143.0,      # floor vents only in the first 143 mm (owner: no extra vents when the floor grew to 153)
    floor_z=3.0,           # underside of the floor (screw heads stay inside our U)
    wall_inset=2.5,        # side walls sit this far inside the floor edge (2.5: room for the USB disk)
    wall_h_front=24.0,     # side wall height above the floor, at the front
    wall_h_rear=12.0,      # ... and at the rear
    # Raspberry Pi
    pi_x0=37.5,            # left edge of the Pi board (ports face the front)
    pi_lift=5.0,           # floor top -> Pi PCB underside, bare Pi on M2.5 x 5 standoffs
    pi_lift_nvme=14.0,     # same for the Pi 5 with NVMe, on its NVMe base board       <-- MEASURE
    port_overhang=3.0,     # USB/Ethernet stick out this far past the PCB edge <-- MEASURE
    port_recess=1.1,       # port faces sit this far behind the panel front (PCB edge just behind the panel)
    port_h=16.0,           # tallest port (stacked USB-A) above the PCB top
    gpio_plug_h=16.5,      # top of the Dupont housings on the GPIO header, above the PCB top
    cooler_h=11.0,         # heatsink / Pi 5 Active Cooler above the PCB top
    # OLED 0.96" 128x64 SSD1306 module: 4 mounting holes in the corners, 4-pin header on
    # the top edge (pins out of the back). Typical values until measured.
    oled_pcb_w=27.3,       # module PCB                                                    <-- MEASURE
    oled_pcb_h=27.8,       #                                                               <-- MEASURE
    oled_active_w=21.74,   # lit area                                                      <-- MEASURE
    oled_active_h=10.86,   #                                                               <-- MEASURE
    oled_active_dx=0.0,    # lit-area centre relative to the PCB centre, + = right
    oled_active_dz=2.0,    # ... + = up (the lit area sits above the PCB centre)          <-- MEASURE
    oled_stack=2.8,        # glass front -> back of the PCB, incl. solder joints           <-- MEASURE
    oled_glass_t=1.6,      # glass (+ its adhesive) in front of the PCB                    <-- MEASURE
    oled_glass_w=26.7,     # display glass, centred on the lit area across                 <-- MEASURE
    oled_glass_h=19.3,     #                                                               <-- MEASURE
    oled_glass_dz=0.0,     # glass centre relative to the PCB centre, + = up               <-- MEASURE
    oled_hole_dx=23.3,     # mounting holes: centre distance across                        <-- MEASURE
    oled_hole_dz=23.8,     # ... and up/down                                               <-- MEASURE
    oled_hole_d=2.0,       # ... hole diameter (the holder's pegs are 0.3 mm thinner)      <-- MEASURE
    oled_gap=0.3,          # glass front -> panel back: the display is never pressed against the panel
    # buttons TRU COMPONENTS MT250 series, black (display, top) / TC-MT250ART (red, below), M7 thread,
    # in a column to the right of the display. The buttons are mounted only in the holder; the
    # panel has clearance holes.
    btn_hole=7.2,          # M7 hole through the thin web at the front of the holder plate
    btn_web=1.5,           # plate left at each button: the switches clamp material up to 2 mm thick
    btn_cbore=11.0,        # counterbore from the back, for the switch body (printed 2026-12-01); 0 = max(10, body + 1)
    btn_panel_hole=12.0,   # clearance hole in the front panel (owner's choice)
    btn_x=0.0,             # x of the button column; 0 = btn_gap of panel right of the OLED window
    btn_gap=3.0,           # panel between the two button holes, and between the window and the holes
    btn_z_bot=0.0,         # red button height; 0 = lowest the floor fingers and the holder foot allow
    btn_z_top=0.0,         # black button height; 0 = btn_gap of panel above the red one
    oled_z=0.0,            # display (lit area) height; 0 = OLED pocket as low as the holder allows
    btn_cap_d=6.0,         # plunger / cap diameter (Conrad drawing)
    btn_front_h=6.5,       # plunger 3.5 + cap 3, in front of the thread end (Conrad drawing)
    btn_keep_d=10.4,       # nut across corners (the nut sits in front, in the panel hole) <-- MEASURE
    btn_body_d=9.5,        # switch body / shoulder diameter behind the mounting face (Conrad drawing)
    btn_depth=16.5,        # body 10 + solder lugs 6.5 behind the mounting face (Conrad drawing)
    btn_thread=6.0,        # M7 x 0.75 thread in front of the shoulder (Conrad drawing)
    btn_nut_t=2.0,         # M7 nut thickness                                           <-- MEASURE
    # input board (perfboard 15 x 11 holes), behind the Pi
    board_x=0.0,           # centre x; 0 = just left of the microSD access lane
    sd_lane=6.0,           # free room for fingers on each side of the microSD card
    sd_hole_w=25.0,        # finger hole in the floor at the microSD card: width (x) (owner: 25)
    sd_hole_d=26.0,        # ... length along y
    sd_hole_under=8.0,     # ... starts this far under the card's end (in front of it)
    board_y0=98.0,         # front edge (towards the Pi)
    board_standoff=5.0,    # printed spacer under the input board (owner: same 5 mm spacers as under the Pi)
    spacer_d=6.0,          # printed spacers: outer diameter (Pi mounting pads are 6 mm)
    spacer_hole=3.0,       # printed spacers: hole (owner: 3 mm; M2.5 bolts)
    # J1: Phoenix Contact 1759017 (MSTB 2,5/2-G-5,08, right-angle header) + 1757019 plug (MSTB 2,5/2-ST-5,08)
    j1_pin_back=3.0,       # header body behind its pin row (towards the Pi)                 <-- MEASURE
    j1_engage=7.5,         # plug overlaps the header when mated                              <-- MEASURE
    # quantities to cut
    vent_hex=10.0,         # floor vents: hexagon across the flats (as the minirack's top panel)
    vent_web=3.5,          # web between the hexagons
    vent_skip_front=1,     # vent rows left out nearest the front panel (owner)
    floor_tabs=4,          # floor fingers into the front panel, spread evenly between the side walls
    # USB disk (Pi 4 with USB storage): front left, connector through the front panel, printed clamp
    disk_w=82.0,           # width (along x)
    disk_d=111.0,          # depth (along y)
    disk_h=15.0,           # height
    disk_conn_w=18.0,      # connector on the front face: width
    disk_conn_h=10.0,      # ... height
    disk_conn_dx=22.0,     # disk's right side -> nearest edge of the connector (seen from the front)
    disk_conn_dz=7.5,      # connector centre above the disk's underside                   <-- MEASURE
    disk_hole_w=18.0,      # front-panel hole for the USB plug (owner: 18 x 10)
    disk_hole_h=10.0,
    disk_front_gap=0.3,    # disk front face behind the panel back, where the OLED holder leaves room
    disk_side_gap=0.65,    # disk's left side -> left side wall (keeps the USB hole where it was cut)
    disk_holder_gap=0.5,   # disk front face behind the OLED holder plate, where they overlap in x
    # engraving on the front panels: Poppins (SIL OFL 1.1, in generator/fonts/)
    font_bold="Poppins-Bold.ttf",      # bold font: file name in generator/fonts/, or a path
    font_italic="Poppins-Italic.ttf",  # italic font (regular weight)
    brand_bold="HCM",      # top right: bold part ...
    brand_italic="rack",   # ... followed by the italic part
    title_std="Raspberry Pi {pi} Shelf",               # top left, italic; {pi} = the panel's Pi model (pi_std ...)
    title_disk="Raspberry Pi {pi} Shelf with USB storage",
    title_nvme="Raspberry Pi {pi} Shelf with NVMe",
    label_black="Status",  # right of the black button, italic
    label_red="Pwr/Rst",   # right of the red button
    label_btn_gap=1.0,     # button hole edge -> its label
    engrave_h=2.4,         # cap height of the top line
    engrave_top=1.0,       # panel top edge -> top of the tallest letter
    frame_w=0.4,           # engraved lines: width; vertical lines just outside the side walls, horizontal at the top line
    frame_gap=1.5,         # gap in the line around the text
    frame_stub=3.0,        # line between the corner and the text
    frame_cut=0.4,         # lines -> nearest cut edge (they pass the side-wall slots unbroken)
    label_h=2.0,           # labels (buttons, ports, disk): ink height of the taller button label (incl. the slash)
    label_gap=1.0,         # port / disk labels: hole edge -> lettering (below the hole)
    label_disk="USB storage",  # below the disk's USB hole
    pi_std=4,              # Pi model behind each panel, for the port labels (4 or 5; the Pi 5 swaps Ethernet and USB 2.0)
    pi_disk=4,             # Pi 4 with USB storage
    pi_nvme=5,             # Pi 5 with NVMe
    shelves_std=2,         # Pi 4
    shelves_std5=1,        # plain shelf with a Pi 5 ("Raspberry Pi 5 Shelf"; same cut-outs as std, Pi 5 lettering)
    shelves_disk=1,        # Pi 4 with USB storage
    shelves_nvme=1,        # Pi 5 with NVMe
)

M25_CLEAR = 2.9                      # all fasteners are M2.5
M25_NUT_AF, M25_NUT_T = 5.0, 2.0     # M2.5 nut: across flats, thickness
TRAP_PLAY = 0.3                      # printed nut traps: AF + 0.3, depth nut + 0.2
PI_L, PI_W, PI_T = 85.0, 56.0, 1.5
PORT_Y0, PORT_Y1 = 2.2, 53.75                                     # port span across the board (Pi 4 + Pi 5)
SD_Y0, SD_Y1 = 22.0, 34.0                                         # microSD card across the board (Pi 4 + Pi 5)
SD_OUT = 2.5                                                      # card end behind the board's rear edge
# port centres across the board (drawing Y), seen from the front left to right
PI_PORTS = {4: [("USB 2.0", 9.0), ("USB 3.0", 27.0), ("Ethernet", 45.75)],
            5: [("Ethernet", 10.2), ("USB 3.0", 29.1), ("USB 2.0", 47.0)]}
PI_HOLES = [(3.5, 3.5), (61.5, 3.5), (3.5, 52.5), (61.5, 52.5)]   # Pi drawing coords (X along length, Y across)
BOARD_L, BOARD_W = 15 * 2.54, 11 * 2.54                           # input board: length along y, width along x
J1_ROW = 12                                                       # J1's pin row (holes from the board's front edge)
J1_HDR_L, J1_HDR_W, J1_HDR_H = 12.0, 10.16, 8.6                   # Phoenix 1759017 header (datasheet)
J1_PLUG_L, J1_PLUG_W, J1_PLUG_H = 18.3, 10.16, 15.0               # Phoenix 1757019 plug (datasheet)
ENGRAVE_D = 0.3                      # 3D model only: depth of the engraved lettering
HOLDER_WALL = 1.0                    # holder wall around the OLED pocket
HOLDER_RIM = 1.5                     # rim above the pocket ramp, at the front face
HOLDER_FOOT_D, HOLDER_FOOT_T = 19.0, 4.0  # foot: back edge (y) and thickness; it starts behind the plate
HOLDER_BOLT_Y = 14.0                 # M2.5 bolts through the floor, at both ends of the foot
HOLDER_RELIEF = 1.8                  # relief behind the OLED board for its parts
HOLDER_BACK = 1.6                    # plate behind the relief
OLED_HDR_DZ = 1.6                    # OLED pin row below the board's top edge
OLED_HDR_W, OLED_HDR_T = 10.16, 2.5  # 4-pin header spacer (x) and its height (z); Dupont plug the same
OLED_PLUG_L = 14.0                   # Dupont plug + bent wires behind the board
CRADLE_T = 6.0                       # disk cradle thickness: M2.5 x 10 from under the floor ends flush on top
CRADLE_W = 14.0                      # cradle / clamp bar width along y
CRADLE_POST = 7.0                    # post width (x) at the disk's right side
CRADLE_FLANGE = 9.0                  # flange to the right of the post, carries the second bolt
BAR_T = 4.0                          # clamp bar thickness
BAR_REACH = 25.0                     # clamp bar overlap on the disk's top


class Cfg:
    def __init__(self, **kw):
        p = dict(DEFAULTS)
        p.update({k: v for k, v in kw.items() if v is not None})
        self.__dict__.update(p)
        T = self.T = self.thickness
        self.hw = self.body_w / 2
        self.wo = self.hw - self.wall_inset            # side wall outer face |x|
        self.wi = self.wo - T                          # side wall inner face |x|
        self.floor_top = self.floor_z + T
        self.zmid = PANEL_H / 2
        # floor fingers (20 wide) into the front panel, evenly spread between the side walls
        pitch = 2 * self.wi / self.floor_tabs
        self.floor_front_tabs = [-self.wi + pitch * (i + 0.5) for i in range(self.floor_tabs)]
        self.wall_bottom_tabs = [(20.0, 50.0), (self.body_d - 50.0, self.body_d - 20.0)]
        self.wall_front_tab = (3.0, 13.0)              # z range above the floor top
        # Pi: drawing X (towards the ports) -> -y, drawing Y -> +x
        self.pi_y0 = -T + self.port_overhang + self.port_recess   # PCB front edge
        self.pi_x1 = self.pi_x0 + PI_W
        # OLED: lit area centred at x = 0; the board sits in a pocket in the holder plate,
        # on 4 pegs through its mounting holes, the glass oled_gap behind the panel
        self.oled_cx = -self.oled_active_dx                                  # PCB centre x
        pw, ph = self.oled_pcb_w + 0.4, self.oled_pcb_h + 0.4               # pocket cavity
        self.d_pocket = self.oled_gap + self.oled_stack                     # pocket depth (board back)
        self.holder_d = self.d_pocket + HOLDER_RELIEF + HOLDER_BACK         # plate thickness
        self.pcb_y0 = self.oled_gap + self.oled_glass_t                     # board front face
        self.peg_y0 = self.oled_gap + self.oled_glass_t / 2                  # peg tips: through the board, behind the panel
        self.pocket_x0 = self.oled_cx - pw / 2 - HOLDER_WALL
        self.pocket_x1 = self.oled_cx + pw / 2 + HOLDER_WALL
        self.cavity_x0 = self.pocket_x0 + HOLDER_WALL                       # OLED pocket cavity edges
        self.cavity_x1 = self.pocket_x1 - HOLDER_WALL
        if not self.oled_z:  # lowest: the pocket HOLDER_WALL above the floor (the foot starts behind the plate)
            self.oled_z = round(self.floor_top + HOLDER_WALL + ph / 2 + self.oled_active_dz, 2)
        self.pcb_z = self.oled_z - self.oled_active_dz                       # PCB centre z
        self.pocket_z0, self.pocket_top = self.pcb_z - ph / 2, self.pcb_z + ph / 2
        # printed standing on its foot: the pocket ceiling is a 45 degree ramp up to the
        # front face, and the rim above it is HOLDER_RIM thick at the front
        self.holder_top = self.pocket_top + self.d_pocket + HOLDER_RIM      # top of the upright plate
        self.oled_holes = [(self.oled_cx + sx * self.oled_hole_dx / 2, self.pcb_z + sz * self.oled_hole_dz / 2)
                           for sx in (-1, 1) for sz in (-1, 1)]
        self.hdr_z = self.pcb_z + self.oled_pcb_h / 2 - OLED_HDR_DZ          # OLED pin row
        # OLED window: the lit area + 0.8 mm all round, on the glass
        self.window_w = self.oled_active_w + 1.6
        self.window_h = self.oled_active_h + 1.6
        self.glass_x0 = -self.oled_active_dx - self.oled_glass_w / 2   # glass centred on the lit area across
        self.glass_x1 = self.glass_x0 + self.oled_glass_w
        self.glass_z0 = self.pcb_z + self.oled_glass_dz - self.oled_glass_h / 2
        self.glass_z1 = self.glass_z0 + self.oled_glass_h
        self.btn_keep_r = self.btn_keep_d / 2
        # buttons: a counterbore from the back leaves a thin web (btn_web) for the switch to clamp
        if not self.btn_cbore:
            self.btn_cbore = max(10.0, self.btn_body_d + 1.0)
        # layout: one column right of the display, black on top, red below. x: btn_gap of
        # panel right of the window, and the counterbores clear of the OLED pocket
        r = self.btn_panel_hole / 2
        if not self.btn_x:
            self.btn_x = math.ceil(max(self.window_w / 2 + self.btn_gap + r,
                                       self.cavity_x1 + 0.8 + self.btn_cbore / 2) * 2) / 2
        if not self.btn_z_bot:   # >= 4 mm panel above the floor finger slots; switch bodies 0.5 over the foot
            self.btn_z_bot = math.ceil(max(self.floor_top + 4.0 + r,
                                           self.floor_top + HOLDER_FOOT_T + self.btn_body_d / 2 + 0.5,
                                           self.floor_top + HOLDER_WALL + self.btn_cbore / 2) * 2) / 2
        if not self.btn_z_top:
            self.btn_z_top = self.btn_z_bot + self.btn_panel_hole + self.btn_gap
        self.buttons = [(self.btn_x, self.btn_z_top), (self.btn_x, self.btn_z_bot)]   # black, red
        bz = self.btn_x + max(self.btn_keep_r, r, self.btn_cbore / 2) + 1.5  # plate fills the panel holes
        # plate and foot have the same width (owner's choice), set by the pocket and the buttons
        self.holder_x0 = min(self.pocket_x0, self.btn_x - (bz - self.btn_x))
        self.holder_x1 = max(self.pocket_x1, bz)
        self.foot_x0, self.foot_x1 = self.holder_x0, self.holder_x1
        self.holder_w = self.holder_x1 - self.holder_x0
        # floor bolts: one at each end of the foot (1.5 mm around the nut traps); the
        # right one sits under the button bodies, its nut flush with the foot top below them
        trap_r = (M25_NUT_AF + TRAP_PLAY) / math.sqrt(3)
        self.holder_bolts = [(math.ceil((self.foot_x0 + trap_r + 1.5) * 10) / 10, HOLDER_BOLT_Y),
                             (math.floor((self.foot_x1 - trap_r - 1.5) * 10) / 10, HOLDER_BOLT_Y)]
        # input board
        # microSD access: a lane behind the card, card width + sd_lane each side, kept free
        self.sd_x0, self.sd_x1 = self.pi_x0 + SD_Y0, self.pi_x0 + SD_Y1
        self.lane_x0, self.lane_x1 = self.sd_x0 - self.sd_lane, self.sd_x1 + self.sd_lane
        # finger hole in the floor: centred on the card, from under its end back into the lane
        self.sd_end = self.pi_y0 + PI_L + SD_OUT
        self.sd_hole = ((self.sd_x0 + self.sd_x1) / 2 - self.sd_hole_w / 2, self.sd_end - self.sd_hole_under,
                        (self.sd_x0 + self.sd_x1) / 2 + self.sd_hole_w / 2, self.sd_end - self.sd_hole_under + self.sd_hole_d)
        if not self.board_x:   # input board just left of the lane
            self.board_x = round(self.lane_x0 - 0.5 - BOARD_W / 2, 1)
        self.board_x0 = self.board_x - BOARD_W / 2
        self.j1_y = self.board_y0 + 1.27 + 2.54 * J1_ROW                    # J1 pin row
        self.j1_plug_y0 = self.j1_y - self.j1_pin_back + J1_HDR_L - self.j1_engage
        self.j1_plug_y1 = self.j1_plug_y0 + J1_PLUG_L
        self.board_mounts = [(self.board_x0 + 1.27 + 2.54 * r, self.board_y0 + 1.27 + 2.54 * 12) for r in (1, 9)]
        # USB disk: front left, disk_side_gap from the left wall (this fixes the USB hole in
        # the disk panel). Where it overlaps the OLED holder in x, it sits behind the plate.
        self.disk_x0 = -self.wi + self.disk_side_gap
        self.disk_x1 = self.disk_x0 + self.disk_w
        self.disk_beside_holder = self.disk_x1 <= self.holder_x0 - 0.5
        self.disk_y0 = self.disk_front_gap if self.disk_beside_holder else self.holder_d + self.disk_holder_gap
        self.disk_y1 = self.disk_y0 + self.disk_d
        self.disk_z0 = self.floor_top + CRADLE_T
        self.disk_z1 = self.disk_z0 + self.disk_h
        self.conn_x1 = self.disk_x1 - self.disk_conn_dx
        self.conn_x0 = self.conn_x1 - self.disk_conn_w
        self.conn_z = self.disk_z0 + self.disk_conn_dz
        # two cradles (front, rear); the rear one has a stop behind the disk
        self.cradle_y = [35.0, self.disk_y1 - 10.0]
        self.post_x0 = self.disk_x1 + 0.5
        self.post_x1 = self.post_x0 + CRADLE_POST
        self.cradle_x0 = self.disk_x0 + 1.0
        self.cradle_x1 = self.post_x1 + CRADLE_FLANGE
        self.post_top = self.disk_z1 - 0.3          # bar presses the disk, not the post
        self.disk_bolts = [(x, y) for y in self.cradle_y for x in (self.disk_x0 + 8.0, self.post_x1 + CRADLE_FLANGE / 2)]

    def pi_z(self, nvme):
        return self.floor_top + (self.pi_lift_nvme if nvme else self.pi_lift)

    def pi_xy(self, X, Y):
        return self.pi_x0 + Y, self.pi_y0 + (PI_L - X)

    def opening(self, nvme):
        """Port opening in the front panel, 1 mm around the ports of a Pi 4 and a
        Pi 5 (Y 2.2 ... 53.75 across the board): (x0, z0, x1, z1)."""
        zt = self.pi_z(nvme) + PI_T
        return (self.pi_x0 + PORT_Y0 - 1.0, zt - 0.5, self.pi_x0 + PORT_Y1 + 1.0, zt + self.port_h + 0.75)


# --------------------------------------------------------------------------- #
# 2D helpers
# --------------------------------------------------------------------------- #

def union(items):
    items = [i for i in items if i is not None]
    return CrossSection.batch_boolean(items, OpType.Add) if items else CrossSection()


def rect(x0, y0, x1, y1):
    return CrossSection.square((x1 - x0, y1 - y0)).translate((x0, y0))


def circle(cx, cy, d, seg=None):
    return CrossSection.circle(d / 2, seg or max(24, int(d * 5))).translate((cx, cy))


def stadium(cx, cy, length, width, angle=0.0):
    c = CrossSection.circle(width / 2, 24)
    off = (length - width) / 2
    return CrossSection.batch_hull([c.translate((-off, 0)), c.translate((off, 0))]).rotate(angle).translate((cx, cy))


def rrect(cx, cy, w, h, r):
    c = CrossSection.circle(r, 32)
    dx, dy = w / 2 - r, h / 2 - r
    return CrossSection.batch_hull([c.translate((sx * dx + cx, sy * dy + cy)) for sx in (-1, 1) for sy in (-1, 1)])


def polygon(pts):
    return CrossSection([pts])


def mortise(x0, y0, x1, y1, c: Cfg):
    k = c.slot_clear / 2
    return rect(x0 - k, y0 - k, x1 + k, y1 + k)


# --------------------------------------------------------------------------- #
# Laser parts (all 4 mm plywood)
# --------------------------------------------------------------------------- #

def front_panel(c: Cfg, nvme=False, disk=False):
    """(x, z), seen from the front. disk: the Pi 4 with USB storage panel, with the USB plug hole."""
    s = rrect(0, PANEL_H / 2, PANEL_W, PANEL_H, 2.0)
    cuts = [stadium(sx * HOLE_SPACING / 2, U / 2 - 0.4, 10.0, 6.6) for sx in (-1, 1)]
    # OLED window over the lit area (the holder is bolted to the floor, not the panel)
    cuts.append(rrect(0, c.oled_z, c.window_w, c.window_h, 0.6))
    # buttons
    for x, z in c.buttons:
        cuts.append(circle(x, z, c.btn_panel_hole))
    # Pi ports
    x0, z0, x1, z1 = c.opening(nvme)
    cuts.append(rrect((x0 + x1) / 2, (z0 + z1) / 2, x1 - x0, z1 - z0, 1.0))
    if disk:
        cuts.append(disk_hole(c))
    # joinery
    for x in c.floor_front_tabs:
        cuts.append(mortise(x - 10, c.floor_z, x + 10, c.floor_top, c))
    for sx in (-1, 1):
        a, b = sorted((sx * c.wi, sx * c.wo))
        cuts.append(mortise(a, c.floor_top + c.wall_front_tab[0], b, c.floor_top + c.wall_front_tab[1], c))
    return s - union(cuts)


def disk_hole(c: Cfg):
    """Front-panel hole in front of the USB disk's connector."""
    return rrect((c.conn_x0 + c.conn_x1) / 2, c.conn_z, c.disk_hole_w, c.disk_hole_h, 1.0)


def panel_openings(c: Cfg, nvme=False, disk=False):
    """The front-panel holes that the joinery must keep clear of: OLED window,
    button holes, port opening (and the USB disk hole)."""
    x0, z0, x1, z1 = c.opening(nvme)
    return union([rrect(0, c.oled_z, c.window_w, c.window_h, 0.6)] +
                 [circle(x, z, c.btn_panel_hole) for x, z in c.buttons] +
                 [rrect((x0 + x1) / 2, (z0 + z1) / 2, x1 - x0, z1 - z0, 1.0)] + ([disk_hole(c)] if disk else []))


# --------------------------------------------------------------------------- #
# Engraving: text outlines from the font files (fontTools comes with ezdxf)
# --------------------------------------------------------------------------- #

FONT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")   # Poppins + its OFL.txt


def find_font(name):
    """Font file: a file name in FONT_DIR, or a path. None if it doesn't exist."""
    for p in (os.path.join(FONT_DIR, name), name):
        if name and os.path.isfile(p):
            return p
    return None


_FONTS = {}


def load_font(path):
    from fontTools.ttLib import TTFont
    if path not in _FONTS:
        _FONTS[path] = TTFont(path)
    return _FONTS[path]


def cap_ratio(font):
    """Cap height / em: OS/2 sCapHeight, else the height of the H."""
    upm = font["head"].unitsPerEm
    cap = getattr(font["OS/2"], "sCapHeight", 0) if "OS/2" in font else 0
    if not cap:
        from fontTools.pens.boundsPen import BoundsPen
        gs = font.getGlyphSet()
        bp = BoundsPen(gs)
        gs[font.getBestCmap()[ord("H")]].draw(bp)
        cap = bp.bounds[3]
    return cap / upm


def text_outline(runs, em):
    """[(font, text), ...] set one after the other at em size (mm): CrossSection,
    baseline at y = 0, pen starting at x = 0. Curves flattened to 0.05 mm steps."""
    from fontTools.pens.basePen import BasePen

    class Flat(BasePen):
        def __init__(self, gs, k, dx):
            super().__init__(gs)
            self.k, self.dx, self.polys, self.cur = k, dx, [], []

        def _pt(self, p):
            self.cur.append((p[0] * self.k + self.dx, p[1] * self.k))

        def _moveTo(self, p):
            self.cur = []
            self._pt(p)

        def _lineTo(self, p):
            self._pt(p)

        def _curveToOne(self, p1, p2, p3):
            p0 = self._getCurrentPoint()
            n = max(4, int(math.dist(p0, p3) * self.k / 0.05))
            for i in range(1, n + 1):
                t = i / n
                u = 1 - t
                self._pt(tuple(u**3 * a + 3 * u * u * t * b + 3 * u * t * t * cc + t**3 * d
                               for a, b, cc, d in zip(p0, p1, p2, p3)))

        def _qCurveToOne(self, p1, p2):
            p0 = self._getCurrentPoint()
            n = max(4, int(math.dist(p0, p2) * self.k / 0.05))
            for i in range(1, n + 1):
                t = i / n
                u = 1 - t
                self._pt(tuple(u * u * a + 2 * u * t * b + t * t * d for a, b, d in zip(p0, p1, p2)))

        def _closePath(self):
            if len(self.cur) >= 3:
                self.polys.append(self.cur)
            self.cur = []

        _endPath = _closePath

    polys, x = [], 0.0
    for font, txt in runs:
        k = em / font["head"].unitsPerEm
        gs, cmap, hmtx = font.getGlyphSet(), font.getBestCmap(), font["hmtx"]
        for ch in txt:
            g = cmap.get(ord(ch), ".notdef")
            pen = Flat(gs, k, x)
            gs[g].draw(pen)
            polys += pen.polys
            x += hmtx[g][0] * k
    return CrossSection(polys, FillRule.NonZero) if polys else CrossSection()


def place_text(cs, x=None, x1=None, xc=None, zb=None, zc=None):
    """Move an outline: left ink edge to x, right ink edge to x1 or ink centre to xc;
    baseline to zb or ink centre (vertically) to zc."""
    b = cs.bounds()
    dx = (x - b[0]) if x is not None else (x1 - b[2]) if x1 is not None else xc - (b[0] + b[2]) / 2
    dz = zb if zb is not None else zc - (b[1] + b[3]) / 2
    return cs.translate((dx, dz))


def pi_of(c: Cfg, nvme=False, disk=False, pi=None):
    """Pi model behind a panel: pi if given, else the variant's setting."""
    return pi or (c.pi_nvme if nvme else c.pi_disk if disk else c.pi_std)


def engraving(c: Cfg, nvme=False, disk=False, pi=None):
    """Lettering on a front panel (x, z, seen from the front), or None without the
    fonts. See engraving_items()."""
    items = engraving_items(c, nvme, disk, pi)
    return union([cs for _, cs in items]) if items else None


def engraving_items(c: Cfg, nvme=False, disk=False, pi=None):
    """[(name, outline)]: brand top right (bold + italic), shelf title top left
    (italic), a label right of each button hole, centred on it; the port names under the Pi's ports and the USB storage label under
    the disk's USB hole. All labels italic, one size. A frame of lines: vertical over
    the side walls, joined by a horizontal line at the top line's mid-height that
    leaves a gap around the text; lines stop 0.8 mm from every cut. [] without the fonts."""
    fb, fi = find_font(c.font_bold), find_font(c.font_italic)
    if not fb or not fi:
        return []
    b, i = load_font(fb), load_font(fi)
    em = c.engrave_h / cap_ratio(b)
    brand = text_outline([(b, c.brand_bold), (i, c.brand_italic)], em)
    pi = pi_of(c, nvme, disk, pi)
    title = text_outline([(i, (c.title_nvme if nvme else c.title_disk if disk else c.title_std).format(pi=pi))], em)
    top = max(brand.bounds()[3], title.bounds()[3])           # tallest letter above the baseline
    zb = PANEL_H - c.engrave_top - top
    xs = c.wo + c.slot_clear / 2 + c.frame_cut + c.frame_w / 2  # just outside the walls' outer faces and their slots
    ex = xs - c.frame_w / 2 - c.frame_stub - c.frame_gap        # outer ends of the text
    out = [("brand", place_text(brand, x1=ex, zb=zb)), ("title", place_text(title, x=-ex, zb=zb))]
    labels = [text_outline([(i, txt)], 1.0) for txt in (c.label_black, c.label_red)]   # at 1 mm em
    k = c.label_h / max(t.bounds()[3] - t.bounds()[1] for t in labels)
    for (x, z), txt, t in zip(c.buttons, (c.label_black, c.label_red), labels):   # right of each button hole
        out.append((txt, place_text(t.scale((k, k)), x=x + c.btn_panel_hole / 2 + c.label_btn_gap, zc=z)))

    def label(txt):
        return text_outline([(i, txt)], k)
    # ports: one line under the opening, each name under its port
    x0, z0, x1, z1 = c.opening(nvme)
    ports = [(txt, label(txt), c.pi_x0 + y) for txt, y in PI_PORTS[pi]]
    hi = max(t.bounds()[3] for _, t, _ in ports)
    out += [(txt, place_text(t, xc=x, zb=z0 - c.label_gap - hi)) for txt, t, x in ports]
    if disk:
        t = label(c.label_disk)
        out.append((c.label_disk, place_text(t, xc=(c.conn_x0 + c.conn_x1) / 2,
                                             zb=c.conn_z - c.disk_hole_h / 2 - c.label_gap - t.bounds()[3])))
    # frame: vertical lines over the side walls, horizontal line through the top
    # line's mid-height, with gaps around the brand and the title
    w = c.frame_w
    zl = zb + c.engrave_h / 2
    tb, bb = out[1][1].bounds(), out[0][1].bounds()
    segs = [(-xs, tb[0] - c.frame_gap), (tb[2] + c.frame_gap, bb[0] - c.frame_gap), (bb[2] + c.frame_gap, xs)]
    lines = [rect(a - w / 2, zl - w / 2, b + w / 2, zl + w / 2) for a, b in segs if b > a]
    lines += [rect(sx * xs - w / 2, 0, sx * xs + w / 2, zl + w / 2) for sx in (-1, 1)]
    cuts = rect(-PANEL_W, -PANEL_H, PANEL_W, 2 * PANEL_H) - front_panel(c, nvme, disk)
    out.append(("frame", union(lines) - cuts.offset(c.frame_cut, JoinType.Miter, 2.0)))
    return out


def sd_hole(c: Cfg):
    """Finger hole in the floor under and behind the microSD card's end."""
    x0, y0, x1, y1 = c.sd_hole
    return rrect((x0 + x1) / 2, (y0 + y1) / 2, x1 - x0, y1 - y0, min(8.0, (x1 - x0) / 2 - 0.01))


def floor_vents(c: Cfg, disk=False):
    """Hexagon vents (honeycomb) over the floor, minus every hexagon that comes too
    close to an edge, a wall mortise, a fastener hole or the holder foot."""
    T = c.T
    inner = rect(-c.hw + 6, 6, c.hw - 6, min(c.body_d, c.vent_depth) - 6)               # 6 mm from the edges
    keep = []
    for sx in (-1, 1):
        a, b = sorted((sx * c.wi, sx * c.wo))
        keep.append(rect(a - 3, 0, b + 3, c.body_d))                                     # 3 mm from the side walls (full length)
    holes = [c.pi_xy(X, Y) for X, Y in PI_HOLES] + c.board_mounts + c.holder_bolts + (c.disk_bolts if disk else [])
    keep += [circle(x, y, M25_CLEAR + 8) for x, y in holes]                               # 4 mm from holes
    keep.append(rect(c.foot_x0 - 2, 0, c.foot_x1 + 2, HOLDER_FOOT_D + 2))                # not under the holder foot
    keep.append(sd_hole(c).offset(c.vent_web, JoinType.Round, 2.0, 48))                  # a web's width from the SD finger hole
    keep.append(rect(c.board_x0 + BOARD_W, c.pi_y0 + PI_L, c.hw, c.body_d))              # none behind the Pi, right of the input board (owner)
    keep.append(rect(-c.hw, c.vent_depth - 6.0, c.hw, c.body_d))                         # none in the extra depth (owner)
    keep = union(keep)
    # honeycomb like the minirack's top/bottom panels: pointy-top hexagons (a corner
    # along the depth), every other row shifted half a pitch, centred on x = 0
    r = c.vent_hex / math.sqrt(3)
    px = c.vent_hex + c.vent_web
    py = px * math.sqrt(3) / 2
    slots = []
    gd = min(c.body_d, c.vent_depth)                    # grid laid out over the vent area only (owner: no extra vents)
    ny = int((gd - 2 * r) // py) + 1
    y_first = (gd - (ny - 1) * py) / 2
    rows = []
    for j in range(ny):
        y = y_first + j * py
        off = px / 2 if j % 2 else 0.0
        k = int(c.hw // px) + 1
        row = []
        for i in range(-k, k + 1):
            x = i * px + off
            h = CrossSection.circle(r, 6).rotate(30).translate((x, y))
            if (h - inner).area() < 0.01 and (h ^ keep).area() < 0.01:
                row.append(h)
        if row:
            rows.append(row)
    # owner: no vents in the row(s) nearest the front panel
    return [h for row in rows[c.vent_skip_front:] for h in row]


def floor_plate(c: Cfg, disk=False):
    """(x, y). Front tabs into the panel, mortises for the walls, Pi, board and
    holder bolt holes, vent slots on a grid."""
    T = c.T
    s = union([rect(-c.hw, 0, c.hw, c.body_d)] + [rect(x - 10, -T, x + 10, 0.01) for x in c.floor_front_tabs])
    cuts = []
    for sx in (-1, 1):
        a, b = sorted((sx * c.wi, sx * c.wo))
        for y0, y1 in c.wall_bottom_tabs:
            cuts.append(mortise(a, y0, b, y1, c))
    for X, Y in PI_HOLES:
        cuts.append(circle(*c.pi_xy(X, Y), M25_CLEAR))
    for x, y in c.board_mounts + c.holder_bolts + (c.disk_bolts if disk else []):
        cuts.append(circle(x, y, M25_CLEAR))
    cuts.append(sd_hole(c))
    cuts += floor_vents(c, disk)
    return s - union(cuts)


def side_wall(c: Cfg):
    """(y, z). Tapered gusset; same part for both sides (flip one over)."""
    T = c.T
    z0 = c.floor_top
    body = polygon([(0, z0), (c.body_d, z0), (c.body_d, z0 + c.wall_h_rear), (0, z0 + c.wall_h_front)])
    tabs = [rect(a, c.floor_z, b, z0 + 0.01) for a, b in c.wall_bottom_tabs]
    tabs.append(rect(-T, z0 + c.wall_front_tab[0], 0.01, z0 + c.wall_front_tab[1]))
    return union([body] + tabs)


# --------------------------------------------------------------------------- #
# 3D helpers
# --------------------------------------------------------------------------- #

def box(x0, y0, z0, x1, y1, z1):
    return Manifold.cube((x1 - x0, y1 - y0, z1 - z0)).translate((x0, y0, z0))


def cyl(d, h, seg=40):
    return Manifold.cylinder(h, d / 2, d / 2, seg)


def munion(items):
    return Manifold.batch_boolean([i for i in items if i is not None], OpType.Add)


def ext_xy(cs, z0, z1):
    return Manifold.extrude(cs, z1 - z0).translate((0, 0, z0))


def ext_xz(cs, y0, y1):
    """CrossSection in (x, z) extruded along y from y0 to y1."""
    return Manifold.extrude(cs, y1 - y0).rotate((90, 0, 0)).translate((0, y1, 0))


def ext_yz(cs, x0, x1):
    """CrossSection in (y, z) extruded along x from x0 to x1."""
    return Manifold.extrude(cs, x1 - x0).transform([[0, 0, 1, x0], [1, 0, 0, 0], [0, 1, 0, 0]])


# --------------------------------------------------------------------------- #
# Printed part: OLED holder
# --------------------------------------------------------------------------- #

def oled_holder(c: Cfg):
    """L-shaped holder in assembly position, front face against the panel back (y = 0).
    Upright plate: pocket for the OLED module, open to the front. The board sits on
    4 pegs through its mounting holes, the glass oled_gap behind the panel: nothing
    presses on the glass. Relief behind the board for its parts, a notch open at the
    top for the pin header and its plug. Right of the pocket the button column, each
    switch clamped in a thin web at the front of the plate (counterbored from the
    back for the body; the nut sits on the front, in the panel hole). Foot: on the
    floor behind the plate (so the pocket reaches down to the floor), as wide as the
    plate, an M2.5 bolt at each end from under the floor, nuts on top. A fillet along
    the inside corner stiffens the L; it is cut away under the button bodies. It
    prints standing on its foot: the pocket and relief ceilings are 45 degree ramps,
    the pegs are diamonds, the header notch is open at the top and the button holes
    are round, so nothing needs support."""
    pw, ph = c.oled_pcb_w + 0.4, c.oled_pcb_h + 0.4
    d_pocket, D = c.d_pocket, c.holder_d
    cx, pz = c.oled_cx, c.pcb_z
    hx0, hx1 = c.holder_x0, c.holder_x1
    z0, ft = c.floor_top, HOLDER_FOOT_T

    def fillet(y, xa, xb):
        if xb <= xa:
            return None
        return Manifold.extrude(polygon([(y - 0.01, z0 + ft - 0.01), (y + 4.0, z0 + ft - 0.01), (y - 0.01, z0 + ft + 4.0)]),
                                xb - xa).transform([[0, 0, 1, xa], [1, 0, 0, 0], [0, 1, 0, 0]])

    def ramp_cut(xa, xb, y0, y1, za, zb):
        """Cavity y0..y1, x xa..xb, from za up to a ceiling at zb at the back (y1)
        that rises at 45 degrees towards the front (y0); open at the front."""
        prof = polygon([(y0 - 1, za), (y1, za), (y1, zb), (y0, zb + (y1 - y0)), (y0 - 1, zb + (y1 - y0) + 1)])
        return Manifold.extrude(prof, xb - xa).transform([[0, 0, 1, xa], [1, 0, 0, 0], [0, 1, 0, 0]])

    plate = box(hx0, 0, z0, hx1, D, c.holder_top)
    foot = box(c.foot_x0, 0, z0, c.foot_x1, HOLDER_FOOT_D, z0 + ft)
    fil = fillet(D, hx0, hx1)
    gap = c.btn_cbore / 2 + 0.5
    fil -= box(c.btn_x - gap, -1, z0, c.btn_x + gap, D + 6, c.btn_z_bot + gap)
    if not c.disk_beside_holder:   # USB storage: the disk passes just behind the plate, over the foot
        fil -= box(hx0 - 1, -1, c.disk_z0 - 0.5, c.disk_x1 + 0.5, D + 6, z0 + ft + 5)
    m = munion([plate, foot, fil])
    # pocket for the board; relief behind it, between the peg rows
    m -= ramp_cut(cx - pw / 2, cx + pw / 2, 0, d_pocket, c.pocket_z0, c.pocket_top)
    rz = c.oled_hole_dz / 2 - c.oled_hole_d / 2 - 1.5
    m -= ramp_cut(cx - pw / 2 + 2, cx + pw / 2 - 2, d_pocket - 0.01, d_pocket + HOLDER_RELIEF, pz - rz, pz + rz)
    # pin header (4 pins in a row along the top edge, out of the back) and its plug:
    # a notch through the plate behind the board, open at the top
    hw = OLED_HDR_W / 2 + 0.5
    m -= box(cx - hw, d_pocket - 0.01, c.hdr_z - OLED_HDR_T / 2 - 0.5, cx + hw, D + 1, c.holder_top + 1)
    for x, z in c.buttons:   # round holes (owner's choice): thread hole through the web, counterbore behind it
        m -= cyl(c.btn_hole, D + 2, 64).rotate((-90, 0, 0)).translate((x, -1, z))
        m -= cyl(c.btn_cbore, D + 2, 64).rotate((-90, 0, 0)).translate((x, c.btn_web, z))
    # bolts from under the floor; the nuts drop into hex traps on top of the foot
    # (open upwards, so they print without a roof).
    trap_af, trap_d = M25_NUT_AF + TRAP_PLAY, M25_NUT_T + 0.2
    for x, y in c.holder_bolts:
        m -= cyl(M25_CLEAR, ft + 2).translate((x, y, z0 - 1))
        hexa = CrossSection.circle(trap_af / math.sqrt(3), 6).rotate(90).translate((x, y))
        m -= Manifold.extrude(hexa, trap_d + 1).translate((0, 0, z0 + ft - trap_d))
    # pegs through the board's mounting holes: diamonds (45 degree flanks print without
    # support), from the pocket back to just in front of the board, behind the panel
    s = (c.oled_hole_d - 0.3) / math.sqrt(2)
    peg = CrossSection.square((s, s), True).rotate(45)
    m += munion([ext_xz(peg.translate((x, z)), c.peg_y0, d_pocket + 0.5) for x, z in c.oled_holes])
    return m


def oled_holder_print(c: Cfg):
    """Standing on its foot, as installed: the pocket and relief ceilings are 45
    degree ramps, the pegs diamonds and the header notch open at the top; the round
    button holes bridge their own tops, so no supports are needed."""
    m = oled_holder(c)
    b = m.bounding_box()
    return m.translate((-b[0], -b[1], -b[2]))


# --------------------------------------------------------------------------- #
# Printed parts: USB disk clamp (Pi 4 with USB storage)
# --------------------------------------------------------------------------- #

def nut_trap_top(x, y, z_top):
    """Hex nut trap opening upwards at z_top (corner along y)."""
    af, d = M25_NUT_AF + TRAP_PLAY, M25_NUT_T + 0.2
    return Manifold.extrude(CrossSection.circle(af / math.sqrt(3), 6).rotate(90).translate((x, y)), d + 1) \
        .translate((0, 0, z_top - d))


def disk_cradle(c: Cfg, rear=False):
    """Cradle in assembly position: plate under the disk (raises it over the OLED
    holder foot), post at the disk's right side, flange with the second floor bolt.
    Both bolts come from under the floor, nuts in traps on top. The post takes the
    clamp bar's screw (nut slides into a slot from the right). The rear cradle has
    a stop behind the disk."""
    yc = c.cradle_y[1] if rear else c.cradle_y[0]
    y0, y1 = yc - CRADLE_W / 2, yc + CRADLE_W / 2
    z0, zt = c.floor_top, c.floor_top + CRADLE_T
    parts = [box(c.cradle_x0, y0, z0, c.cradle_x1, y1, zt),
             box(c.post_x0, y0, z0, c.post_x1, y1, c.post_top)]
    if rear:
        sy0 = c.disk_y1 + 0.3
        parts += [box(c.cradle_x0, y0, z0, c.post_x1, sy0 + 3.0, zt),
                  box(c.cradle_x0, sy0, zt - 0.01, c.disk_x1, sy0 + 3.0, zt + 6.0)]
    m = munion(parts)
    for x, y in c.disk_bolts:
        if abs(y - yc) < 0.01:
            m -= cyl(M25_CLEAR, CRADLE_T + 2).translate((x, y, z0 - 1))
            m -= nut_trap_top(x, y, zt)
    # clamp-bar screw: vertical hole in the post, nut slot from the right side
    px = (c.post_x0 + c.post_x1) / 2
    m -= cyl(M25_CLEAR, 9.0).translate((px, yc, c.post_top - 8.0))
    nz = c.post_top - 5.0
    m -= box(px - (M25_NUT_AF + TRAP_PLAY) / math.sqrt(3) / 2 - 0.5, yc - (M25_NUT_AF + TRAP_PLAY) / 2, nz - 1.1,
             c.post_x1 + 1, yc + (M25_NUT_AF + TRAP_PLAY) / 2, nz + 1.1)
    return m


def disk_bar(c: Cfg, yc):
    """Clamp bar in assembly position: lies on the disk's top near its right edge
    and on the post, one M2.5 x 10 screw into the post's nut."""
    m = box(c.disk_x1 - BAR_REACH, yc - CRADLE_W / 2, c.disk_z1, c.post_x1, yc + CRADLE_W / 2, c.disk_z1 + BAR_T)
    return m - cyl(M25_CLEAR, BAR_T + 2).translate(((c.post_x0 + c.post_x1) / 2, yc, c.disk_z1 - 1))


def spacer(c: Cfg):
    """Printed spacer under the Pi and the input board: a tube, bolted through with M2.5."""
    return cyl(c.spacer_d, c.pi_lift, 48) - cyl(c.spacer_hole, c.pi_lift + 2, 32).translate((0, 0, -1))


def print_pose(m: Manifold):
    b = m.bounding_box()
    return m.translate((-b[0], -b[1], -b[2]))


# --------------------------------------------------------------------------- #
# Assembly
# --------------------------------------------------------------------------- #

def pi_model(c: Cfg, nvme, disk=False, pi=None):
    """Pi 4 / Pi 5 envelope: PCB, port blocks, GPIO header, microSD, standoffs,
    and for the Pi 5 with NVMe the NVMe base under the Pi."""
    z = c.pi_z(nvme)
    zt = z + PI_T
    x0, y0 = c.pi_x0, c.pi_y0
    parts = [box(x0, y0, z, x0 + PI_W, y0 + PI_L, zt)]
    # ports: Pi 4 or Pi 5 layout (the Pi 5 swaps Ethernet and USB 2.0)
    py = y0 - c.port_overhang
    for name, yc in PI_PORTS[pi_of(c, nvme, disk, pi)]:
        w, h, l = (16.0, 13.5, 21.0) if name == "Ethernet" else (13.2, c.port_h, 17.5)
        parts.append(box(x0 + yc - w / 2, py, zt, x0 + yc + w / 2, py + l, zt + h))
    # GPIO header (2 x 20 pins along the right long edge) with plugged Dupont housings
    hx = x0 + 52.5
    parts.append(box(hx - 2.6, y0 + PI_L - 58.0, zt, hx + 2.6, y0 + PI_L - 7.0, zt + 8.5))
    parts.append(box(hx - 2.6, y0 + PI_L - 23.0, zt + 8.5, hx + 2.6, y0 + PI_L - 7.0, zt + c.gpio_plug_h))
    parts.append(box(hx - 2.6, y0 + PI_L - 58.0, zt + 8.5, hx + 2.6, y0 + PI_L - 53.0, zt + c.gpio_plug_h))
    # heatsink / Active Cooler over the SoC
    parts.append(box(x0 + 5.0, y0 + PI_L - 62.0, zt, x0 + 45.0, y0 + PI_L - 22.0, zt + c.cooler_h))
    # microSD sticking out at the rear, under the board
    parts.append(box(x0 + SD_Y0, y0 + PI_L - 3.0, z - 1.5, x0 + SD_Y1, y0 + PI_L + SD_OUT, z))
    stand = []
    for X, Y in PI_HOLES:
        x, y = c.pi_xy(X, Y)
        stand.append(spacer(c).translate((x, y, c.floor_top)))                            # printed 5 mm spacer
        if z - c.floor_top > c.pi_lift + 0.01:                                             # NVMe base: its own standoffs above
            stand.append(cyl(5.0, z - c.floor_top - c.pi_lift, 6).translate((x, y, c.floor_top + c.pi_lift)))
    if nvme:   # NVMe base under the Pi: board + drives, same footprint (envelope)
        parts.append(box(x0, y0 + 2, c.floor_top + 2, x0 + PI_W, y0 + PI_L, z - 6) -
                     munion([cyl(7, 40).translate((*c.pi_xy(X, Y), 0)) for X, Y in PI_HOLES]))
    return munion(parts), munion(stand)


def assemble(c: Cfg, nvme=False, disk=False, pi=None):
    """{key: Manifold} in unit coordinates."""
    T = c.T
    A = {}
    A["front_panel"] = ext_xz(front_panel(c, nvme, disk), -T, 0)
    e = engraving(c, nvme, disk, pi)
    if e is not None:   # lettering: dark fill in a shallow recess in the panel face (flush)
        A["front_panel"] -= ext_xz(e, -T - 1, -T + ENGRAVE_D)
        A["engraving"] = ext_xz(e, -T, -T + ENGRAVE_D)
    A["floor"] = ext_xy(floor_plate(c, disk), c.floor_z, c.floor_top)
    w = side_wall(c)
    A["side_walls"] = munion([ext_yz(w, -c.wo, -c.wi), ext_yz(w, c.wi, c.wo)])
    A["oled_holder"] = oled_holder(c)
    # --- bought parts ---
    A["pi"], stand = pi_model(c, nvme, disk, pi)
    A["pi_standoffs"] = stand
    cx, pz = c.oled_cx, c.pcb_z
    pw, ph = c.oled_pcb_w, c.oled_pcb_h
    hw = OLED_HDR_W / 2
    pcb = box(cx - pw / 2, c.pcb_y0, pz - ph / 2, cx + pw / 2, c.oled_gap + c.oled_stack, pz + ph / 2)
    pcb -= munion([cyl(c.oled_hole_d, 10, 24).rotate((-90, 0, 0)).translate((x, 0, z)) for x, z in c.oled_holes])
    A["oled"] = munion([
        box(c.glass_x0, c.oled_gap, c.glass_z0, c.glass_x1, c.pcb_y0, c.glass_z1),                         # glass
        pcb,                                                                                               # PCB
        box(cx - hw, c.d_pocket, c.hdr_z - OLED_HDR_T / 2, cx + hw, c.d_pocket + OLED_PLUG_L,               # header + plug
            c.hdr_z + OLED_HDR_T / 2),
    ])
    btn, caps = [], {}
    for i, (x, bz) in enumerate(c.buttons):
        sx = -1 if i == 0 else 1          # caps: -1 black (top), 1 red (below)
        # switch inserted from the back: shoulder against the back of the web (y = btn_web),
        # thread forwards through the web, nut on the front inside the panel hole, then
        # plunger + cap
        tf = c.btn_web - c.btn_thread                                                          # thread end (front)
        btn.append(cyl(7.0, c.btn_thread).rotate((-90, 0, 0)).translate((x, tf, bz)))          # M7 thread
        caps[sx] = cyl(c.btn_cap_d, c.btn_front_h).rotate((-90, 0, 0)).translate((x, tf - c.btn_front_h, bz))  # plunger + cap
        btn.append(cyl(c.btn_body_d, c.btn_depth).rotate((-90, 0, 0)).translate((x, c.btn_web, bz)))  # body + lugs
        btn.append(cyl(c.btn_keep_d, c.btn_nut_t, 6).rotate((-90, 0, 0)).translate((x, -c.btn_nut_t, bz)))  # nut on the front
    A["buttons"] = munion(btn)
    A["btn_cap_black"], A["btn_cap_red"] = caps[-1], caps[1]       # black (display) on top, red (reset) below
    bz = c.floor_top + c.board_standoff
    x0, y0 = c.board_x0, c.board_y0
    A["input_board"] = munion([
        box(x0, y0, bz, x0 + BOARD_W, y0 + BOARD_L, bz + 1.6),
        box(c.board_x - J1_HDR_W / 2, c.j1_y - c.j1_pin_back, bz + 1.6,                                                   # J1 header
            c.board_x + J1_HDR_W / 2, c.j1_y - c.j1_pin_back + J1_HDR_L, bz + 1.6 + J1_HDR_H),
        cyl(10.0, 20.0).translate((c.board_x, y0 + 1.27 + 2.54 * 8, bz + 1.6)),                                            # C1
    ])
    A["j1_plug"] = box(c.board_x - J1_PLUG_W / 2, c.j1_plug_y0, bz + 1.6,
                       c.board_x + J1_PLUG_W / 2, c.j1_plug_y1, bz + 1.6 + J1_PLUG_H)
    A["board_standoffs"] = munion([spacer(c).translate((x, y, c.floor_top))
                                   for x, y in c.board_mounts])
    if disk:
        A["disk_cradles"] = munion([disk_cradle(c, False), disk_cradle(c, True)])
        A["disk_bars"] = munion([disk_bar(c, y) for y in c.cradle_y])
        A["usb_disk"] = box(c.disk_x0, c.disk_y0, c.disk_z0, c.disk_x1, c.disk_y1, c.disk_z1) - \
            box(c.conn_x0, c.disk_y0 - 1, c.conn_z - c.disk_conn_h / 2, c.conn_x1, c.disk_y0 + 6, c.conn_z + c.disk_conn_h / 2)
    return A


BOUGHT = ("pi", "pi_standoffs", "oled", "buttons", "btn_cap_black", "btn_cap_red", "input_board", "board_standoffs")
# pairs that touch by design (glass against the panel, nut on the panel, standoffs on the floor ...)
TOUCHING = {("front_panel", "buttons"), ("buttons", "btn_cap_black"), ("buttons", "btn_cap_red"), ("floor", "pi_standoffs"), ("pi", "pi_standoffs"),
            ("floor", "board_standoffs"), ("input_board", "board_standoffs"), ("input_board", "j1_plug"), ("oled_holder", "oled"),
            ("oled_holder", "floor"), ("oled_holder", "front_panel"), ("front_panel", "engraving"),
            ("oled_holder", "buttons"), ("disk_cradles", "floor"), ("usb_disk", "disk_cradles"),
            ("usb_disk", "disk_bars"), ("disk_bars", "disk_cradles")}


# --------------------------------------------------------------------------- #
# Output writers (same formats as minirack / minirack-topfan)
# --------------------------------------------------------------------------- #

def kerf_comp(cs, c: Cfg):
    return cs.offset(c.kerf / 2, JoinType.Miter, 2.0) if c.kerf > 0 else cs


def write_svg(path, placed, w, h, title="", engrave=()):
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}mm" height="{h}mm" viewBox="0 0 {w} {h}">',
           f'<title>{title}</title>',
           f'<rect x="0" y="0" width="{w}" height="{h}" fill="none" stroke="#0000ff" stroke-width="0.1" '
           'id="sheet-outline-DO-NOT-CUT"/>',
           '<g id="cut" fill="none" stroke="#ff0000" stroke-width="0.1">']
    for cs, dx, dy in placed:
        d = []
        for poly in cs.translate((dx, dy)).to_polygons():
            d.append("M" + " L".join(f"{x:.3f},{h - y:.3f}" for x, y in np.asarray(poly)) + " Z")
        out.append(f'<path d="{" ".join(d)}"/>')
    out.append("</g>" if engrave else "</g></svg>")
    if engrave:
        out.append('<g id="engrave" fill="#000000" stroke="none" fill-rule="evenodd">')
        for cs, dx, dy in engrave:
            d = []
            for poly in cs.translate((dx, dy)).to_polygons():
                d.append("M" + " L".join(f"{x:.3f},{h - y:.3f}" for x, y in np.asarray(poly)) + " Z")
            out.append(f'<path d="{" ".join(d)}"/>')
        out.append("</g></svg>")
    with open(path, "w") as f:
        f.write("\n".join(out))


def write_dxf(path, placed, engrave=()):
    import ezdxf
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4
    doc.layers.add("CUT", color=1)
    if engrave:
        doc.layers.add("ENGRAVE", color=7)
    msp = doc.modelspace()
    for layer, items in (("CUT", placed), ("ENGRAVE", engrave)):
        for cs, dx, dy in items:
            for poly in cs.translate((dx, dy)).to_polygons():
                msp.add_lwpolyline([(float(x), float(y)) for x, y in np.asarray(poly)], close=True,
                                   dxfattribs={"layer": layer})
    doc.saveas(path)


def write_stl(path, m: Manifold):
    mesh = m.to_mesh()
    v = np.asarray(mesh.vert_properties)[:, :3].astype(np.float32)
    t = np.asarray(mesh.tri_verts)
    tri = v[t]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    ln = np.linalg.norm(n, axis=1, keepdims=True)
    n = np.where(ln > 0, n / np.maximum(ln, 1e-12), 0).astype(np.float32)
    rec = np.zeros(len(t), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
    rec["n"], rec["v"] = n, tri
    with open(path, "wb") as f:
        f.write(b"minirack-raspberrypi-shelf".ljust(80, b" "))
        f.write(struct.pack("<I", len(t)))
        f.write(rec.tobytes())


def nest(items, margin=SHEET_MARGIN, gap=SHEET_GAP):
    """Shelf packing on 600 x 400 sheets; parts may turn 90 degrees."""
    def cands(cs):
        out = []
        for t, cc in ((False, cs), (True, cs.rotate(90))):
            x0, y0, x1, y1 = cc.bounds()
            out.append((cc, x1 - x0, y1 - y0, x0, y0, t))
        return out

    def area(cs):
        x0, y0, x1, y1 = cs.bounds()
        return (x1 - x0) * (y1 - y0)

    sheets, misfits = [], []
    xmax, ymax = SHEET_W - margin, SHEET_H - margin
    for name, cs in sorted(items, key=lambda it: -area(it[1])):
        done = False
        for sh in sheets:
            for shelf in sh["shelves"]:
                for cc, w, h, x0, y0, t in cands(cs):
                    if h <= shelf[1] and shelf[2] + w <= xmax:
                        sh["parts"].append((name, cc, shelf[2] - x0, shelf[0] - y0, t))
                        shelf[2] += w + gap
                        done = True
                        break
                if done:
                    break
            if not done:
                for cc, w, h, x0, y0, t in cands(cs):
                    y = sh["next_y"]
                    if y + h <= ymax and margin + w <= xmax:
                        sh["shelves"].append([y, h, margin + w + gap])
                        sh["next_y"] = y + h + gap
                        sh["parts"].append((name, cc, margin - x0, y - y0, t))
                        done = True
                        break
            if done:
                break
        if not done:
            for cc, w, h, x0, y0, t in cands(cs):
                if margin + h <= ymax and margin + w <= xmax:
                    sheets.append({"shelves": [[margin, h, margin + w + gap]], "next_y": margin + h + gap,
                                   "parts": [(name, cc, margin - x0, margin - y0, t)]})
                    done = True
                    break
        if not done:
            misfits.append(name)
    return [s["parts"] for s in sheets], misfits


# --------------------------------------------------------------------------- #
# Fit check inside the minirack (read-only import of ../../minirack)
# --------------------------------------------------------------------------- #

MINIRACK_FITOUTS = ("shelf_1u", "vent_1u", "blank_1u", "laser_blank_1u", "laser_vent_1u", "brackets")


def load_minirack():
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.normpath(os.path.join(here, "..", "..", "minirack", "generator", "minirack.py"))
    if not os.path.exists(path):
        return None
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("minirack_gen", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def place_in_rack(m: Manifold, mr, rc, u):
    """Unit coordinates -> minirack global coordinates for U number u (1 = bottom)."""
    z0 = rc.rail_z0 + (u - 1) * mr.U + 0.4
    return m.translate((rc.W_OUT / 2, rc.rail_face_y, z0))


def fit_check(c: Cfg, variants):
    mr = load_minirack()
    if mr is None:
        return ["- minirack project not found next to this folder: fit check skipped"], [], None
    lines, problems, sample = [], [], None
    for n in mr.ALLOWED_UNITS:
        rc = mr.Cfg(units=n)
        R = {k: v for k, v in mr.assemble(rc).items() if k not in MINIRACK_FITOUTS}
        for vname, A in variants.items():
            whole = munion(list(A.values()))
            bad = []
            for u in range(1, n + 1):
                pm = place_in_rack(whole, mr, rc, u)
                for rk, rm in R.items():
                    v = Manifold.batch_boolean([pm, rm], OpType.Intersect).volume()
                    if v > 0.5:
                        bad.append(f"U{u} x {rk}: {v:.1f} mm3")
            ok = not bad
            lines.append(f"- {n}U rack, {vname}: " + ("OK in every U (U1-U%d)" % n if ok else "PROBLEM"))
            lines += [f"  - overlap {h}" for h in bad]
            if not ok:
                problems.append(f"{vname} does not fit the {n}U minirack")
        if n == 8:
            sample = (mr, rc, R)
    return lines, problems, sample


# --------------------------------------------------------------------------- #
# Interactive viewer (self-contained HTML, three.js)
# --------------------------------------------------------------------------- #

VIEW_PARTS = [  # key, label, colour, source, explode vector (mm), metallic
    ("front_panel", "Front panel", "#c99a66", "laser", (0, -80, 0), False),
    ("engraving", "Engraved lettering", "#2b1d12", "laser", (0, -80, 0), False),
    ("floor", "Floor", "#d8b48a", "laser", (0, 0, -40), False),
    ("side_walls", "Side walls", "#cfa77a", "laser", (0, 0, -15), False),
    ("oled_holder", "OLED holder", "#3d7fb8", "print", (0, -45, 0), False),
    ("oled", "OLED 0.91\" 128x32", "#1c2a44", "buy", (0, -62, 0), False),
    ("buttons", "Buttons: thread, nut, body", "#8a8f96", "buy", (0, -100, 0), True),
    ("btn_cap_black", "Button cap, black (display)", "#1b1b1b", "buy", (0, -100, 0), False),
    ("btn_cap_red", "Button cap, red (reset / power)", "#c0392b", "buy", (0, -100, 0), False),
    ("pi", "Raspberry Pi 4 / 5", "#2f7d46", "buy", (0, 0, 45), False),
    ("pi_standoffs", "Spacers under the Pi (printed, 5 mm)", "#3d7fb8", "print", (0, 0, 20), False),
    ("input_board", "5 V input board", "#a8873f", "buy", (0, 40, 35), False),
    ("board_standoffs", "Spacers under the input board (printed, 5 mm)", "#3d7fb8", "print", (0, 40, 15), False),
    ("j1_plug", "5 V plug (Phoenix 1757019)", "#2f9a5a", "buy", (0, 70, 35), False),
    ("usb_disk", "USB disk", "#4a4f57", "buy", (0, 0, 55), False),
    ("disk_bars", "Disk clamp bars", "#2f6fb0", "print", (0, 0, 85), False),
    ("disk_cradles", "Disk cradles", "#3d7fb8", "print", (0, 0, 20), False),
]
RACK_PARTS = [
    ("side_left", "Side panel L", "#d8b48a"), ("side_right", "Side panel R", "#d8b48a"),
    ("top", "Top panel", "#e2c29b"), ("bottom", "Bottom panel", "#e2c29b"), ("rear", "Rear panel", "#cfa77a"),
    ("rail_left", "Rail L", "#2b2d2f"), ("rail_right", "Rail R", "#2b2d2f"),
    ("clips", "Rear panel clips", "#3d7fb8"), ("feet", "Feet", "#3d7fb8"),
]
VIEW_U = 3   # the shelf is shown in U3 of the 8U minirack
VNAME = {"std": "Pi 4", "disk": "Pi 4 with USB storage", "std5": "Pi 5", "nvme": "Pi 5 with NVMe"}   # owner's order
BARE = "Pi 4 / Pi 4 with USB storage / Pi 5"                    # the bare-Pi versions (same Pi height)
VIEW_VARIANTS = [  # key, button label, note
    ("std", "Pi 4", "Bare Pi 4 on standoffs."),
    ("disk", "Pi 4 with USB storage", "USB disk front left in a printed clamp; USB hole in the panel."),
    ("std5", "Pi 5", "Bare Pi 5 on standoffs; same cut-outs as the Pi 4, Pi 5 lettering."),
    ("nvme", "Pi 5 with NVMe", "Pi 5 raised on its NVMe base; port opening higher."),
]


def _encode(m: Manifold):
    import base64
    mesh = m.to_mesh()
    v = np.asarray(mesh.vert_properties)[:, :3].astype(np.float64)
    t = np.asarray(mesh.tri_verts).astype(np.uint32).ravel()
    lo = v.min(axis=0)
    ext = np.maximum(v.max(axis=0) - lo, 1e-6)
    q = np.round((v - lo) / ext * 65535).astype("<u2")
    idx = t.astype("<u2") if len(v) < 65536 else t.astype("<u4")
    return dict(s=[float(x) / 65535 for x in ext], n=int(len(v)), w=2 if idx.dtype.itemsize == 2 else 4,
                v=base64.b64encode(q.tobytes()).decode(), i=base64.b64encode(idx.tobytes()).decode()), \
        [float(x) for x in lo]


def write_viewer(c: Cfg, variants, sample, path, depth):
    """variants: {variant key: assembly dict}. A part whose geometry is the same in
    every version is stored once; otherwise one copy per distinct geometry, tagged
    with the versions (vs) it belongs to."""
    import hashlib
    import json
    geos, parts = {}, []

    def add(key, m, **kw):
        rec, off = _encode(m)
        gid = f"g{len(geos)}"
        geos[gid] = rec
        parts.append(dict(key=key, g=gid, o=off, **kw))
    names = [k for k, *_ in VIEW_VARIANTS]
    for key, label, colour, src, ex, metal in VIEW_PARTS:
        groups = {}                                   # geometry hash -> (manifold, [variants])
        for vk in names:
            m = variants[vk].get(key)
            if m is None:
                continue
            mesh = m.to_mesh()
            h = hashlib.sha1(np.asarray(mesh.vert_properties).round(4).tobytes() +
                             np.asarray(mesh.tri_verts).tobytes()).hexdigest()
            groups.setdefault(h, (m, []))[1].append(vk)
        for m, vs in groups.values():
            add(key, m, name=label, color=colour, src=src, explode=ex, metal=metal, group="unit",
                vs=None if len(vs) == len(names) else vs)
    rack_center = [0, 125, 22]
    if sample:
        mr, rc, R = sample
        z0 = rc.rail_z0 + (VIEW_U - 1) * mr.U + 0.4
        to_unit = (-rc.W_OUT / 2, -rc.rail_face_y, -z0)
        for key, label, colour in RACK_PARTS:
            if key in R:
                add("rack_" + key, R[key].translate(to_unit), name=label, color=colour, src="minirack",
                    explode=(0, 0, 0), metal=key.startswith("rail"), group="rack")
        rack_center = [0, rc.D / 2 - rc.rail_face_y, rc.H_SIDE / 2 - z0]
    data = dict(
        unit_center=[0, c.body_d / 2 - 10, PANEL_H / 2], rack_center=rack_center,
        dims=[["front", f"{PANEL_W:g} x {PANEL_H:g}"], ["depth", f"{depth:.0f}"],
              ["floor", f"{c.body_w:g} x {c.body_d:g}"], ["ply", f"{c.T:g} mm"]],
        variants=[dict(key=k, label=l, note=n) for k, l, n in VIEW_VARIANTS],
        parts=parts, geos=geos)
    tpl = os.path.join(os.path.dirname(os.path.abspath(__file__)), "viewer_template.html")
    with open(tpl) as f:
        body = f.read().replace("/*__DATA__*/null", json.dumps(data, separators=(",", ":")))
    with open(path, "w") as f:
        f.write('<!doctype html>\n<html lang="en"><head><meta charset="utf-8">'
                '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">'
                '</head><body>\n' + body + "\n</body></html>\n")


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #

def build(c: Cfg, root):
    laser, printd, asm = (os.path.join(root, d) for d in ("laser", "print", "assembly"))
    for d in (laser, printd, asm):
        os.makedirs(d, exist_ok=True)
        for f in os.listdir(d):
            if f.startswith(("sheet_", "asm_", "rack_")):
                os.remove(os.path.join(d, f))
    problems = []

    parts = {
        "front_panel_std": (front_panel(c, False), c.shelves_std),
        "front_panel_disk": (front_panel(c, False, True), c.shelves_disk),
        "front_panel_nvme": (front_panel(c, True), c.shelves_nvme),
        "front_panel_std5": (front_panel(c, False), c.shelves_std5),
        "floor": (floor_plate(c), c.shelves_std + c.shelves_std5 + c.shelves_nvme),
        "floor_disk": (floor_plate(c, True), c.shelves_disk),
        "side_wall": (side_wall(c), 2 * (c.shelves_std + c.shelves_std5 + c.shelves_disk + c.shelves_nvme)),
    }
    engr = {"front_panel_std": engraving(c), "front_panel_disk": engraving(c, False, True),
            "front_panel_nvme": engraving(c, True), "front_panel_std5": engraving(c, pi=5)}
    engr = {k: v for k, v in engr.items() if v is not None}
    for name, (cs, _) in parts.items():
        k = kerf_comp(cs, c)
        x0, y0, x1, y1 = k.bounds()
        placed = [(k, -x0 + 5, -y0 + 5)]
        eng = [(engr[name], -x0 + 5, -y0 + 5)] if name in engr else []
        write_svg(os.path.join(laser, f"part_{name}.svg"), placed, round(x1 - x0 + 10, 2), round(y1 - y0 + 10, 2), name, eng)
        write_dxf(os.path.join(laser, f"part_{name}.dxf"), placed, eng)
    items = [(n, kerf_comp(cs, c)) for n, (cs, q) in parts.items() for _ in range(q)]
    sheets, misfits = nest(items)
    sheet_lines = []
    for i, ps in enumerate(sheets, 1):
        sname = f"sheet_4mm_{i}"
        placed = [(cs, dx, dy) for _, cs, dx, dy, _ in ps]
        eng = [(engr[n].rotate(90) if t else engr[n], dx, dy) for n, _, dx, dy, t in ps if n in engr]
        write_svg(os.path.join(laser, f"{sname}.svg"), placed, SHEET_W, SHEET_H, sname, eng)
        write_dxf(os.path.join(laser, f"{sname}.dxf"), placed, eng)
        names = [n for n, *_ in ps]
        sheet_lines.append(f"- {sname}: " + ", ".join(f"{names.count(n)} x {n}" for n in dict.fromkeys(names)))
    for n in misfits:
        sheet_lines.append(f"- {n}: DOES NOT FIT a 600 x 400 sheet")
        problems.append(f"{n} does not fit the laser")

    hp = oled_holder_print(c)
    write_stl(os.path.join(printd, "oled_holder.stl"), hp)
    prints = {"spacer": spacer(c),
              "disk_cradle_front": print_pose(disk_cradle(c, False)),
              "disk_cradle_rear": print_pose(disk_cradle(c, True)),
              "disk_clamp_bar": print_pose(disk_bar(c, 0.0))}
    for k, m in prints.items():
        write_stl(os.path.join(printd, f"{k}.stl"), m)
    hb = hp.bounding_box()

    A = assemble(c, False)
    AN = assemble(c, True)
    for k, m in A.items():
        write_stl(os.path.join(asm, f"asm_{k}.stl"), m)
    write_stl(os.path.join(asm, "asm_front_panel_nvme.stl"), AN["front_panel"])
    if "engraving" in AN:
        write_stl(os.path.join(asm, "asm_engraving_nvme.stl"), AN["engraving"])
    write_stl(os.path.join(asm, "asm_pi_nvme.stl"), AN["pi"])
    AD = assemble(c, False, True)
    A5 = assemble(c, pi=5)
    for k in ("front_panel", "engraving", "pi"):
        if k in A5:
            write_stl(os.path.join(asm, f"asm_std5_{k}.stl"), A5[k])
    for k in ("front_panel", "engraving", "pi", "floor", "disk_cradles", "disk_bars", "usb_disk"):
        if k in AD:
            write_stl(os.path.join(asm, f"asm_disk_{k}.stl"), AD[k])
    allm = munion(list(A.values()))
    write_stl(os.path.join(asm, "shelf_assembly.stl"), allm)
    bb = allm.bounding_box()

    # internal interference
    internal = []
    for vname, V in ((VNAME["std"], A), (VNAME["disk"], AD), (VNAME["std5"], A5), (VNAME["nvme"], AN)):
        keys = list(V)
        for i in range(len(keys)):
            for j in range(i + 1, len(keys)):
                if (keys[i], keys[j]) in TOUCHING or (keys[j], keys[i]) in TOUCHING:
                    continue
                v = Manifold.batch_boolean([V[keys[i]], V[keys[j]]], OpType.Intersect).volume()
                if v > 0.5:
                    internal.append(f"{vname}: {keys[i]} x {keys[j]}: {v:.1f} mm3")
    problems += [f"internal overlap {p}" for p in internal]

    # design rules
    checks = []

    def rule(ok, text):
        checks.append(("PASS" if ok else "FAIL") + ": " + text)
        if not ok:
            problems.append(text)
    depth = bb[4] - bb[1]
    rule(c.body_w <= RAIL_OPENING - 2, f"floor {c.body_w:g} mm passes between the rails ({RAIL_OPENING} mm, 1 mm per side)")
    rule(c.body_d + c.T <= MAX_DEPTH, f"depth incl. front panel {c.body_d + c.T:g} mm <= {MAX_DEPTH:g} mm")
    def depth_wo_caps(parts):
        b = munion([m for k, m in parts.items() if k not in ("buttons", "btn_cap_black", "btn_cap_red")]).bounding_box()
        return b[4] - b[1]
    cap_out = c.btn_thread + c.btn_front_h - c.btn_web - c.T
    rule(depth_wo_caps(A) <= MAX_DEPTH + 0.01,
         f"overall depth incl. bought parts and the 5 V plug, without the button caps {depth_wo_caps(A):.1f} mm <= {MAX_DEPTH:g} mm "
         f"(with the caps {depth:.1f} mm)")
    rule(cap_out <= MAX_CAP_OUT, f"button caps {cap_out:.1f} mm in front of the panel (owner accepts <= {MAX_CAP_OUT:g})")
    bn = munion(list(AN.values())).bounding_box()
    rule(bb[2] >= 0 and bb[5] <= U_TOP, f"{VNAME['std']}: everything inside its own U: z {bb[2]:.1f} ... {bb[5]:.1f} (0 ... {U_TOP:.2f})")
    rule(bn[2] >= 0 and bn[5] <= U_TOP, f"{VNAME['nvme']}: everything inside its own U: z {bn[2]:.1f} ... {bn[5]:.1f} (0 ... {U_TOP:.2f})")
    for nv, label in ((False, BARE), (True, VNAME["nvme"])):
        top = c.pi_z(nv) + PI_T + c.gpio_plug_h
        rule(U_TOP - top >= 4.0, f"{label}: {U_TOP - top:.1f} mm above the GPIO plugs for the wires to bend (>= 4)")
    for nv, dk, label in ((False, False, f"{VNAME['std']} / {VNAME['std5']}"), (False, True, VNAME["disk"]), (True, False, VNAME["nvme"])):
        holes = panel_openings(c, nv, dk)
        tight = [x for x in c.floor_front_tabs
                 if (rect(x - 10 - 4, c.floor_z - 4, x + 10 + 4, c.floor_top + 4) ^ holes).area() > 0.01]
        rule(not tight, f"{label}: >= 4 mm panel between every floor finger slot and the panel holes"
                        + (f" (too close: x = {tight})" if tight else ""))
    pitches = [b - a for a, b in zip(c.floor_front_tabs, c.floor_front_tabs[1:])]
    rule(max(pitches) - min(pitches) < 0.01 and abs(c.floor_front_tabs[0] + c.floor_front_tabs[-1]) < 0.01,
         f"floor fingers evenly spread: x = {', '.join(f'{x:.3f}' for x in c.floor_front_tabs)}")
    rule(c.floor_z >= 2.0, f"M2.5 screw heads under the floor stay in our U (floor underside {c.floor_z:g} mm)")
    # USB disk (Pi 4 with USB storage)
    bd = munion(list(AD.values())).bounding_box()
    rule(bd[2] >= 0 and bd[5] <= U_TOP and depth_wo_caps(AD) <= MAX_DEPTH + 0.01,
         f"{VNAME['disk']}: everything inside its own U and <= {MAX_DEPTH:g} mm deep without the button caps "
         f"(z {bd[2]:.1f} ... {bd[5]:.1f}, depth {depth_wo_caps(AD):.1f})")
    rule(c.disk_side_gap >= 0.5, f"disk: {c.disk_side_gap:.2f} mm play to the left side wall (>= 0.5)")
    rule(c.disk_beside_holder or (c.disk_y0 >= c.holder_d + 0.5),
         "disk: beside the OLED holder, or behind its plate (>= 0.5 mm)"
         + ("" if c.disk_beside_holder else f": front face at y {c.disk_y0:.1f}, "
            f"the USB plug reaches {c.disk_y0 + c.T:.1f} mm behind the panel front"))
    rule(c.disk_z0 >= c.floor_top + HOLDER_FOOT_T + 0.5,
         f"disk: {c.disk_z0 - c.floor_top - HOLDER_FOOT_T:.1f} mm above the OLED holder foot")
    rule(c.conn_x0 >= c.disk_x0 + 1 and c.conn_z + c.disk_conn_h / 2 <= c.disk_z1 - 0.5,
         f"disk: connector on the front face, hole at x {c.conn_x0:.1f} ... {c.conn_x1:.1f}, z {c.conn_z:.1f}")
    lig = min(c.conn_z - c.disk_hole_h / 2 - c.floor_top, -c.window_w / 2 - c.conn_x1)
    rule(lig >= 4.0, f"disk: >= 4 mm panel around the USB hole ({lig:.1f} mm)")
    rule(c.disk_y1 + 3.3 <= c.body_d - 6, "disk: rear stop on the floor")
    rule(c.disk_x1 <= c.board_x0 - 5 and c.disk_x1 <= c.pi_x0 - 5, "disk clear of the input board and the Pi")
    rule(c.post_x1 + CRADLE_FLANGE <= c.btn_x - c.btn_body_d / 2 + 0.01 or min(c.cradle_y) - CRADLE_W / 2 >= c.btn_depth + 2,
         "disk cradles clear of the button bodies")
    for nv, label in ((False, BARE), (True, VNAME["nvme"])):
        x0, z0, x1, z1 = c.opening(nv)
        rule(PANEL_H - z1 >= 4.0, f"{label}: material above the port opening {PANEL_H - z1:.1f} mm >= 4")
        rule(x1 <= OPENING_MAX_X, f"{label}: port opening inside the rail opening (x <= {OPENING_MAX_X:g})")
        rule(c.wi - x1 >= 4.0, f"{label}: panel between port opening and side-wall mortise {c.wi - x1:.1f} mm >= 4")
    rule(len(engr) == 4, f"front-panel lettering on all four panels (fonts {c.font_bold}, {c.font_italic} "
                         "in generator/fonts/)")
    for nv, dk, key, label, pv in ((False, False, "front_panel_std", VNAME["std"], None), (False, True, "front_panel_disk", VNAME["disk"], None),
                                   (False, False, "front_panel_std5", VNAME["std5"], 5), (True, False, "front_panel_nvme", VNAME["nvme"], None)):
        if key not in engr:
            continue
        e, panel = engr[key], front_panel(c, nv, dk)
        items = engraving_items(c, nv, dk, pv)

        def gap(cs):
            for i in range(30, 0, -1):
                if (cs.offset(i / 10, JoinType.Round, 2.0, 24) - panel).area() < 0.001:
                    return i / 10
            return 0.0
        g = gap(union([t for n, t in items if n != "frame"]))
        frame = dict(items)["frame"]
        fg = 0.0
        for i in range(30, 0, -1):
            if (frame.offset(i / 20, JoinType.Miter, 2.0) - panel).area() < 0.001:
                fg = i / 20
                break
        xs = c.wo + c.slot_clear / 2 + c.frame_cut + c.frame_w / 2
        whole = all(abs((frame ^ rect(sx * xs - 0.1, 2.0, sx * xs + 0.1, c.floor_top + 20)).area() - 0.2 * (c.floor_top + 18))
                    < 0.01 for sx in (-1, 1))
        rule(fg >= c.frame_cut - 0.01 and whole,
             f"{label}: engraved lines {fg:.2f} mm from every cut edge (>= {c.frame_cut:g}), unbroken past the side-wall slots")
        close = [f"{a} / {b}" for n, (a, ea) in enumerate(items) for b, eb_ in items[n + 1:]
                 if (ea.offset(0.5, JoinType.Round, 2.0, 24) ^ eb_.offset(0.5, JoinType.Round, 2.0, 24)).area() > 0]
        rule(not close, f"{label}: lettering items >= 1 mm apart" + (f" (too close: {', '.join(close)})" if close else ""))
        eb = e.bounds()
        rule(g >= 0.6 and max(-eb[0], eb[2]) <= RAIL_OPENING / 2 - 1,
             f"{label}: lettering {g:.1f} mm from every cut edge (>= 0.6), inside the rail opening "
             f"(x {eb[0]:.1f} ... {eb[2]:.1f}, z {eb[1]:.1f} ... {eb[3]:.1f})")
    hole_r = c.btn_panel_hole / 2
    (bx, zt), (_, zb) = c.buttons                  # black (top), red (below)
    rule(c.holder_x1 >= bx + hole_r + 1 and zb - hole_r >= c.floor_top + 1 and zt + hole_r <= c.holder_top - 1,
         "the holder fills the panel holes all round")
    lw = bx - hole_r - c.window_w / 2
    rule(lw >= c.btn_gap - 0.01, f"panel between the OLED window and the button holes {lw:.1f} mm >= {c.btn_gap:g}")
    rule(zt - zb - c.btn_panel_hole >= 3.0, f"panel between the two button holes {zt - zb - c.btn_panel_hole:.1f} mm >= 3")
    rule(zt - zb - c.btn_keep_d >= 1.0, f"the two button nuts clear each other ({zt - zb - c.btn_keep_d:.1f} mm)")
    wz0, wz1 = c.oled_z - c.window_h / 2, c.oled_z + c.window_h / 2
    spare = min(-c.window_w / 2 - c.glass_x0, c.glass_x1 - c.window_w / 2, wz0 - c.glass_z0, c.glass_z1 - wz1)
    rule(spare >= 0.3, f"OLED window {c.window_w:.1f} x {c.window_h:.1f} on the glass ({spare:.1f} mm of glass round it, >= 0.3)")
    rule(zb - hole_r >= c.floor_top, "button holes above the floor")
    rule(c.btn_cap_d <= c.btn_panel_hole - 1.0, f"button cap {c.btn_cap_d:g} mm passes the {c.btn_panel_hole:g} mm panel hole")
    cap_out = c.btn_thread + c.btn_front_h - c.btn_web - c.T
    rule(cap_out > 0, f"button cap reaches through the panel ({cap_out:.1f} mm in front)")
    rule(c.btn_web + c.btn_nut_t + 0.5 <= c.btn_thread,
         f"button thread {c.btn_thread:g} mm holds web {c.btn_web:g} + nut {c.btn_nut_t:g} (buttons mount in the holder only)")
    rule(1.0 <= c.btn_web <= 2.0, f"button web {c.btn_web:g} mm: within the switches' 2 mm clamping range, >= 1")
    rule(c.btn_cbore >= 10.0 and c.btn_cbore >= c.btn_body_d + 0.6,
         f"button counterbore {c.btn_cbore:g} mm >= 10 and takes the {c.btn_body_d:g} mm switch body")
    rule(c.btn_keep_d + 1.0 <= c.btn_panel_hole and c.btn_nut_t <= c.T,
         f"button nut ({c.btn_keep_d:g} mm, {c.btn_nut_t:g} thick) fits inside the {c.btn_panel_hole:g} mm panel hole")
    rule(zt - zb - c.btn_cbore >= 1.5, f"plate between the two counterbores {zt - zb - c.btn_cbore:.1f} mm >= 1.5")
    cg = bx - c.btn_cbore / 2 - c.cavity_x1
    rule(cg >= 0.8, f"counterbores clear of the OLED pocket ({cg:.1f} mm)")
    cb0, cb1 = zb - c.btn_cbore / 2 - c.floor_top, c.holder_top - zt - c.btn_cbore / 2
    rule(cb0 >= HOLDER_WALL and cb1 >= 1.0,
         f"counterbores inside the plate ({cb0:.1f} mm above the floor, {cb1:.1f} mm below the plate top)")
    rule(c.foot_x0 == c.holder_x0 and c.foot_x1 == c.holder_x1, "holder plate and foot equally wide")
    rule(max(c.holder_x1, c.foot_x1) <= c.pi_x0 - 1.0,
         f"holder clear of the Pi ({c.pi_x0 - max(c.holder_x1, c.foot_x1):.1f} mm)")
    trap_r = (M25_NUT_AF + TRAP_PLAY) / math.sqrt(3)
    (bl, _), (br, _) = c.holder_bolts
    ends = min(bl - trap_r - c.foot_x0, c.foot_x1 - br - trap_r)
    rule(ends >= 1.5 - 0.01,
         f"floor bolts at both ends of the foot (x = {bl:.1f}, {br:.1f}), nut traps {ends:.1f} mm inside its ends (>= 1.5); "
         "M2.5 nuts go into the traps before the buttons")
    body_gap = zb - c.btn_body_d / 2 - (c.floor_top + HOLDER_FOOT_T)
    rule(body_gap >= 0.5,
         f"floor-bolt nuts and bolt ends (flush with the foot top) below the switch bodies ({body_gap:.1f} mm); "
         f"the bodies keep the nuts in their traps")
    for nv, label in ((False, BARE), (True, VNAME["nvme"])):
        lig = c.opening(nv)[0] - (bx + hole_r)
        rule(lig >= 3.0, f"{label}: panel between the button holes and the port opening {lig:.1f} mm >= 3")
    nut_r = 5.0 / math.sqrt(3)                       # M2.5 nut, across corners / 2
    rule(min(y for _, y in c.holder_bolts) - nut_r >= c.holder_d + 4.0 + 0.5,
         "OLED holder nuts clear of the corner fillet")
    rule(min(y for _, y in c.holder_bolts) >= 4 + M25_CLEAR / 2 and HOLDER_BOLT_Y + nut_r <= HOLDER_FOOT_D,
         "OLED holder bolts in solid floor and on the foot")
    rule(HOLDER_BOLT_Y + trap_r <= HOLDER_FOOT_D - 1.5 and HOLDER_BOLT_Y - trap_r >= c.holder_d + 4.0,
         f"nut traps inside the foot, clear of the fillet ({HOLDER_FOOT_D - HOLDER_BOLT_Y - trap_r:.1f} mm wall at the back)")
    rule(HOLDER_FOOT_T - (M25_NUT_T + 0.2) >= 1.5,
         f"foot under the nut traps {HOLDER_FOOT_T - M25_NUT_T - 0.2:.1f} mm >= 1.5")
    vents = floor_vents(c)
    va = sum(v.area() for v in vents)
    rule(c.vent_web >= 3.0,
         f"floor vents: {len(vents)} hexagons of {c.vent_hex:g} mm, {va / 100:.0f} cm2 open; web {c.vent_web:g} mm (>= 3)")
    # OLED: held on pegs, never pressed against the panel
    rule(c.pocket_z0 >= c.floor_top + HOLDER_WALL - 0.01,
         f"OLED pocket {c.pocket_z0 - c.floor_top:.1f} mm above the floor (the foot starts behind the plate)")
    rule(c.oled_gap >= 0.2, f"OLED glass {c.oled_gap:g} mm behind the panel (>= 0.2): nothing presses on it")
    peg_d = c.oled_hole_d - 0.3
    reach = c.pcb_y0 - c.peg_y0
    rule(peg_d >= 1.4 and c.peg_y0 > 0.2 and reach >= c.oled_gap + 0.3,
         f"OLED pegs: {peg_d:.1f} mm diamonds (>= 1.4) in the {c.oled_hole_d:g} mm holes, tips {c.peg_y0:.1f} mm behind the "
         f"panel, {reach:.1f} mm in front of the board (the board can only move {c.oled_gap:g} mm forwards)")
    pr = peg_d / 2
    clear = min(max(c.glass_z0 - (z + pr), (z - pr) - c.glass_z1, c.glass_x0 - (x + pr), (x - pr) - c.glass_x1)
                for x, z in c.oled_holes)
    rule(clear >= 0.3, f"OLED pegs clear of the glass ({clear:.1f} mm)")
    rz = c.oled_hole_dz / 2 - c.oled_hole_d / 2 - 1.5
    rule(rz >= 3.0, f"relief behind the OLED board between the peg rows: {2 * rz:.1f} mm high")
    nw = OLED_HDR_W / 2 + 0.5
    rule(c.oled_hole_dx / 2 - pr - nw >= 1.0,
         f"header notch ({2 * nw:.1f} wide) clear of the pegs ({c.oled_hole_dx / 2 - pr - nw:.1f} mm)")
    rule(c.oled_cx + nw + 0.5 <= bx - c.btn_body_d / 2, "OLED plug clear of the switch bodies")
    rule(c.holder_top <= PANEL_H - 2.0, f"holder top at z {c.holder_top:.1f}, below the panel top")
    rule(PANEL_H - wz1 >= 5.0, f"panel above the OLED window {PANEL_H - wz1:.1f} mm >= 5")
    rule(c.board_y0 >= c.pi_y0 + PI_L + 3 + 2, "input board behind the Pi's microSD")
    bx1 = c.board_x0 + BOARD_W
    rule(bx1 <= c.lane_x0 or c.board_x0 >= c.lane_x1,
         f"microSD card reachable from the rear: lane x {c.lane_x0:.1f} ... {c.lane_x1:.1f} free "
         f"(input board x {c.board_x0:.1f} ... {bx1:.1f})")
    rule(c.board_x0 >= -c.wi + 2 and bx1 <= c.wi - 2, "input board between the side walls")
    hx0, hy0, hx1, hy1 = c.sd_hole
    rule(c.sd_hole_w >= 18.0 and hy1 - c.sd_end >= 15.0 and c.sd_hole_under >= 5.0,
         f"microSD finger hole {c.sd_hole_w:g} x {c.sd_hole_d:g} mm (>= 18 wide): {c.sd_hole_under:g} mm under the card's "
         f"end, {hy1 - c.sd_end:.1f} mm behind it")
    rule(abs((hx0 + hx1) / 2 - (c.sd_x0 + c.sd_x1) / 2) < 0.01,
         f"microSD finger hole centred on the card (x {hx0:.1f} ... {hx1:.1f}; access lane {c.lane_x0:.1f} ... {c.lane_x1:.1f})")
    for dk, label in ((False, "floor"), (True, "floor_disk")):
        fix = [c.pi_xy(X, Y) for X, Y in PI_HOLES] + c.board_mounts + c.holder_bolts + (c.disk_bolts if dk else [])
        others = union([circle(x, y, M25_CLEAR) for x, y in fix] +
                       [rect(-500, -500, 500, 500) - rect(-c.hw, 0, c.hw, c.body_d)] +
                       [rect(a, y0, b, y1) for sx in (-1, 1) for a, b in [sorted((sx * c.wi, sx * c.wo))]
                        for y0, y1 in c.wall_bottom_tabs])
        g = 0.0
        for i in range(100, 0, -1):
            if (sd_hole(c).offset(i / 10, JoinType.Round, 2.0, 48) ^ others).area() < 0.01:
                g = i / 10
                break
        rule(g >= 4.0, f"{label}: microSD finger hole {g:.1f} mm from fastener holes, mortises and edges (>= 4)")
    rule(c.board_y0 + BOARD_L <= c.body_d, "input board on the floor; J1 faces the open rear")
    hdr_y1 = c.j1_y - c.j1_pin_back + J1_HDR_L
    rule(hdr_y1 >= c.board_y0 + BOARD_L and c.j1_y - c.j1_pin_back >= c.board_y0,
         f"J1 header (Phoenix 1759017) on the board, its mating face {hdr_y1 - c.board_y0 - BOARD_L:.1f} mm past the board's rear edge")
    rule(c.j1_plug_y1 <= c.body_d - 2.0,
         f"5 V plug (Phoenix 1757019) protected: it ends {c.body_d - c.j1_plug_y1:.1f} mm in front of the floor's rear edge (>= 2)")
    rule(c.board_standoff == c.pi_lift and c.spacer_hole >= M25_CLEAR and c.spacer_d - c.spacer_hole >= 2.4,
         f"printed spacers {c.spacer_d:g} x {c.pi_lift:g} mm, {c.spacer_hole:g} mm hole: 4 under the Pi, 2 under the input board "
         f"(walls {(c.spacer_d - c.spacer_hole) / 2:.1f} mm)")
    vmax = max((h.bounds()[3] for h in floor_vents(c)), default=0)
    rule(vmax <= c.vent_depth - 6.0 + 0.01, f"no vents in the extra floor depth (last vent ends at y {vmax:.1f} <= {c.vent_depth - 6:g})")

    fit_lines, fit_problems, sample = fit_check(c, {VNAME["std"]: A, VNAME["disk"]: AD, VNAME["std5"]: A5, VNAME["nvme"]: AN})
    problems += fit_problems
    if sample:
        mr, rc, R = sample
        for k, m in R.items():
            write_stl(os.path.join(asm, f"rack_{k}.stl"), m)
        for k, m in A.items():
            write_stl(os.path.join(asm, f"rack_unit_{k}.stl"), place_in_rack(m, mr, rc, VIEW_U))

    write_viewer(c, {"std": A, "disk": AD, "std5": A5, "nvme": AN}, sample, os.path.join(asm, "viewer.html"), depth)

    ps, pn = c.opening(False), c.opening(True)
    rep = ["# minirack-raspberrypi-shelf - dimensions and fit report\n",
           "Generated by `generator/shelf.py`. Do not edit; re-run the generator.\n",
           "## Parameters\n", "| parameter | value |", "|---|---|"]
    rep += [f"| `{k}` | {getattr(c, k)} |" for k in DEFAULTS]
    rep += ["\n## Shelf\n", "| | mm |", "|---|---|",
            f"| Front panel | {PANEL_W} x {PANEL_H} x {c.T:g} |",
            f"| Floor (W x D) | {c.body_w:g} x {c.body_d:g} |",
            f"| Overall incl. bought parts (W x D x H) | {bb[3]-bb[0]:.1f} x {depth:.1f} x {bb[5]-bb[2]:.1f} |",
            f"| OLED window (lit area centred on x = 0) | {c.window_w:.1f} x {c.window_h:.1f} at z {c.oled_z:.2f} (panel middle {c.zmid:.2f}) |",
            f"| Buttons (panel hole {c.btn_panel_hole:g}, mounted in the holder), right of the display | x = {c.btn_x:g}; black z {c.btn_z_top:.2f}, red z {c.btn_z_bot:.2f} |",
            f"| OLED module (PCB centre; glass {c.oled_gap:g} behind the panel) | x {c.oled_cx + 0.0:g}, z {c.pcb_z:.2f}; on 4 pegs at x +/-{c.oled_hole_dx / 2:g}, z +/-{c.oled_hole_dz / 2:g} |",
            f"| Front-panel lettering (engrave) | " + (f"top line cap height {c.engrave_h:g}, button labels {c.label_h:g} high; fonts "
              f"{os.path.basename(find_font(c.font_bold))} / {os.path.basename(find_font(c.font_italic))} |"
              if engr else "left out: font files not found |"),
            f"| OLED + button holder | plate and foot x {c.holder_x0:.1f} ... {c.holder_x1:.1f}, z up to {c.holder_top:.1f}, {c.holder_d:.1f} thick; buttons in a {c.btn_web:g} mm web, {c.btn_cbore:g} mm counterbore; floor bolts x = {c.holder_bolts[0][0]:.1f}, {c.holder_bolts[1][0]:.1f} |",
            f"| Port opening {BARE} (x0, z0, x1, z1) | {ps[0]:.1f}, {ps[1]:.1f}, {ps[2]:.1f}, {ps[3]:.1f} |",
            f"| Port opening {VNAME['nvme']} | {pn[0]:.1f}, {pn[1]:.1f}, {pn[2]:.1f}, {pn[3]:.1f} |",
            f"| Pi PCB underside above the floor top: bare Pi / {VNAME['nvme']} | {c.pi_lift:g} / {c.pi_lift_nvme:g} |",
            f"| microSD finger hole in the floor | {c.sd_hole_w:g} x {c.sd_hole_d:g} at x {c.sd_hole[0]:.1f} ... {c.sd_hole[2]:.1f}, y {c.sd_hole[1]:.1f} ... {c.sd_hole[3]:.1f} (card end at y {c.sd_end:.1f}) |",
            f"| Holder floor bolts | M2.5 x {c.T + HOLDER_FOOT_T:g} from under the floor, nut in the hex trap on top of the foot |",
            f"| USB disk ({VNAME['disk']}) | x {c.disk_x0:.2f} ... {c.disk_x1:.2f}, y {c.disk_y0:.1f} ... {c.disk_y1:.1f}, z {c.disk_z0:.1f} ... {c.disk_z1:.1f}; {c.disk_side_gap:.2f} from the left wall |",
            f"| USB hole in the {VNAME['disk']} panel | {c.disk_hole_w:g} x {c.disk_hole_h:g} at x {(c.conn_x0 + c.conn_x1) / 2:.2f}, z {c.conn_z:.1f} |",
            f"| Disk cradles (y) / bolts | front {c.cradle_y[0]:.1f}, rear {c.cradle_y[1]:.1f} / 4 x M2.5 x 10 from under the floor + 2 x M2.5 x 10 bar screws |",
            f"| OLED holder print size | {hb[3]-hb[0]:.1f} x {hb[4]-hb[1]:.1f} x {hb[5]-hb[2]:.1f} |",
            "\n## Laser sheets (4 mm plywood, 600 x 400)\n"] + sheet_lines
    rep += ["\n## Internal fit\n"] + ([f"- {p}" for p in internal] or ["- no overlapping parts"])
    rep += ["\n## Design rules\n"] + [f"- {x}" for x in checks]
    rep += ["\n## Fit in the minirack (every U, rack fit-outs removed)\n"] + fit_lines
    rep += ["\n## Result\n", "- " + ("PASS" if not problems else "FAIL: " + "; ".join(problems))]
    with open(os.path.join(asm, "fit_report.md"), "w") as f:
        f.write("\n".join(rep) + "\n")
    print("\n".join(rep))
    return problems


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for k, v in DEFAULTS.items():
        ap.add_argument("--" + k.replace("_", "-"), type=type(v), default=None)
    ap.add_argument("--out", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    a = vars(ap.parse_args())
    out = os.path.abspath(a.pop("out"))
    problems = build(Cfg(**a), out)
    if problems:
        sys.exit(1)


if __name__ == "__main__":
    main()
