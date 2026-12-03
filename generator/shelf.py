#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Ernest Neijenhuis
# SPDX-License-Identifier: CC-BY-NC-4.0
"""
minirack-raspberrypi-shelf - 1U shelf for a Raspberry Pi 4/5 in the minirack.

Front panel, left to right: blue display button, 128x32 OLED (centred), red
reset/power button, then the Pi's USB/Ethernet ports. The Pi sits on the right,
ports flush with the panel front; the 5 V input board sits behind the Pi with its
screw terminal facing the open rear. Structure is 4 mm laser-cut plywood; only the
OLED holder is printed (0.91" OLED modules have no mounting holes): an L-shaped
bracket whose foot is bolted to the floor, pressing the module against the panel.

Two front-panel variants are generated:
  std   bare Pi 4 / Pi 5 on standoffs (node2, node3, node4)
  nvme  Pi 5 raised on an NVMe base board under the Pi (node1)

Generates:
  ../laser/*.svg, *.dxf      cut files (each part + nested 600 x 400 sheets), kerf-compensated
  ../print/*.stl             printed parts in print orientation
  ../assembly/*.stl          the shelf assembled (std variant), plus the node1 variant front panel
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
from manifold3d import CrossSection, Manifold, OpType, JoinType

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
MAX_DEPTH = 150.0                    # owner: total depth incl. front panel (the button caps may stick out in front)
MAX_CAP_OUT = 8.0                    # owner accepted the button caps 7 mm in front of the panel

DEFAULTS = dict(
    thickness=4.0,         # measured thickness of the 4 mm plywood        <-- MEASURE YOURS
    kerf=0.15,             # laser kerf for 4 mm ply
    slot_clear=0.15,       # extra play in mortises
    body_w=214.0,          # floor width (must pass between the rails: <= 214.5)
    body_d=143.0,          # floor depth behind the rail plane (+ panel = 147; button caps stick out 7 more)
    floor_z=3.0,           # underside of the floor (screw heads stay inside our U)
    wall_inset=2.5,        # side walls sit this far inside the floor edge (2.5: room for node4's USB disk)
    wall_h_front=24.0,     # side wall height above the floor, at the front
    wall_h_rear=12.0,      # ... and at the rear
    # Raspberry Pi
    pi_x0=37.5,            # left edge of the Pi board (ports face the front)
    pi_lift=5.0,           # floor top -> Pi PCB underside, bare Pi on M2.5 x 5 standoffs
    pi_lift_nvme=14.0,     # same for node1: Pi 5 on its NVMe base board        <-- MEASURE
    port_overhang=3.0,     # USB/Ethernet stick out this far past the PCB edge <-- MEASURE
    port_recess=1.1,       # port faces sit this far behind the panel front (PCB edge just behind the panel)
    port_h=16.0,           # tallest port (stacked USB-A) above the PCB top
    gpio_plug_h=16.5,      # top of the Dupont housings on the GPIO header, above the PCB top
    cooler_h=11.0,         # heatsink / Pi 5 Active Cooler above the PCB top
    # OLED 0.91" 128x32 module (pins on the right end, towards the Pi)
    oled_pcb_w=39.0,       # module PCB (owner: 38 measured, 1 mm too tight in the first print)
    oled_pcb_h=12.0,
    oled_active_w=22.4,    # lit area
    oled_active_h=5.6,
    oled_active_dx=-3.5,   # lit-area centre relative to the PCB centre (- = away from the pins); the extra mm is on the pin side <-- MEASURE
    oled_stack=2.8,        # glass + PCB thickness
    oled_glass_w=30.0,     # glass width; starts 1.8 mm from the PCB end away from the pins <-- MEASURE
    # buttons TRU COMPONENTS TC-MT250ABL (blue) / TC-MT250ART (red), M7 thread
    # The buttons are mounted only in the holder; the panel has clearance holes.
    btn_hole=7.2,          # M7 hole through the thin web at the front of the holder plate
    btn_web=1.5,           # plate left at each button: the switches clamp material up to 2 mm thick
    btn_cbore=11.0,        # counterbore from the back, for the switch body (printed 2026-12-01); 0 = max(10, body + 1)
    btn_panel_hole=12.0,   # clearance hole in the front panel (owner's choice)
    btn_x=0.0,             # |x| of both buttons; 0 = side by side, btn_gap apart
    btn_gap=3.0,           # panel between the two button holes
    btn_z=0.0,             # button height; 0 = lowest that clears the holder foot (buttons below the display)
    oled_z=0.0,            # display (lit area) height; 0 = just high enough above the button holes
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
    board_y0=98.0,         # front edge (towards the Pi)
    board_standoff=8.0,    # M2.5 nylon standoffs (clear the solder-side bridges)
    # quantities to cut
    vent_hex=10.0,         # floor vents: hexagon across the flats (as the minirack's top panel)
    vent_web=3.5,          # web between the hexagons
    floor_tabs=4,          # floor fingers into the front panel, spread evenly between the side walls
    # USB disk (node4): front left, connector through the front panel, printed clamp
    disk_w=82.0,           # width (along x)
    disk_d=111.0,          # depth (along y)
    disk_h=15.0,           # height
    disk_conn_w=18.0,      # connector on the front face: width
    disk_conn_h=10.0,      # ... height
    disk_conn_dx=22.0,     # disk's right side -> nearest edge of the connector (seen from the front)
    disk_conn_dz=7.5,      # connector centre above the disk's underside                   <-- MEASURE
    disk_hole_w=18.0,      # front-panel hole for the USB plug (owner: 18 x 10)
    disk_hole_h=10.0,
    disk_front_gap=0.3,    # disk front face behind the panel back
    shelves_std=2,         # node2, node3
    shelves_disk=1,        # node4 (std Pi + USB disk)
    shelves_nvme=1,        # node1
)

M25_CLEAR = 2.9                      # all fasteners are M2.5
M25_NUT_AF, M25_NUT_T = 5.0, 2.0     # M2.5 nut: across flats, thickness
TRAP_PLAY = 0.3                      # printed nut traps: AF + 0.3, depth nut + 0.2
PI_L, PI_W, PI_T = 85.0, 56.0, 1.5
PORT_Y0, PORT_Y1 = 2.2, 53.75                                     # port span across the board (Pi 4 + Pi 5)
SD_Y0, SD_Y1 = 22.0, 34.0                                         # microSD card across the board (Pi 4 + Pi 5)
PI_HOLES = [(3.5, 3.5), (61.5, 3.5), (3.5, 52.5), (61.5, 52.5)]   # Pi drawing coords (X along length, Y across)
BOARD_L, BOARD_W = 15 * 2.54, 11 * 2.54                           # input board: length along y, width along x
HOLDER_WALL = 1.0                    # holder wall around the OLED pocket
HOLDER_RIM = 1.5                     # rim above the pocket ramp, at the front face
HOLDER_FOOT_D, HOLDER_FOOT_T = 19.0, 4.0  # foot depth (along y) and thickness on the floor
HOLDER_BOLT_Y = 14.0                 # M2.5 bolts through the floor, outside the buttons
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
        # OLED: lit area centred at x = 0
        self.oled_cx = -self.oled_active_dx
        # holder: one plate, as thick as the pocket body, out to the buttons
        self.holder_d = self.oled_stack + 0.1 + 1.8 + 1.6                   # pocket + relief + back
        self.pocket_x0 = self.oled_cx - (self.oled_pcb_w + 0.4) / 2 - HOLDER_WALL
        self.pocket_x1 = self.oled_cx + (self.oled_pcb_w + 0.4) / 2 + HOLDER_WALL
        self.cavity_x0 = self.pocket_x0 + HOLDER_WALL                       # OLED pocket cavity edges
        self.cavity_x1 = self.pocket_x1 - HOLDER_WALL
        self.btn_keep_r = self.btn_keep_d / 2
        # buttons: a counterbore from the back leaves a thin web (btn_web) for the switch to clamp
        if not self.btn_cbore:
            self.btn_cbore = max(10.0, self.btn_body_d + 1.0)
        # layout: buttons below the display, under the ends of the window
        ph = self.oled_pcb_h + 0.4
        if not self.btn_x:
            self.btn_x = (self.btn_panel_hole + self.btn_gap) / 2
        # OLED window: at least the lit area + 0.8 mm, widened so its ends line up
        # with the outer edges of the button holes below it
        self.window_w = max(self.oled_active_w + 1.6, 2 * self.btn_x + self.btn_panel_hole)
        self.window_h = self.oled_active_h + 1.6
        self.glass_x0 = self.oled_cx - self.oled_pcb_w / 2 + 1.8
        self.glass_x1 = self.glass_x0 + self.oled_glass_w
        if not self.btn_z:   # lowest: the counterbore for the switch body clears the holder foot
            self.btn_z = round(self.floor_top + HOLDER_FOOT_T + self.btn_cbore / 2 + 0.2, 1)
        if not self.oled_z:  # the 12 mm panel holes stay below the OLED pocket
            self.oled_z = math.ceil((self.btn_z + self.btn_panel_hole / 2 + 0.5 + ph / 2) * 2) / 2
        bz = self.btn_x + max(self.btn_keep_r, self.btn_panel_hole / 2, self.btn_cbore / 2) + 1.5  # plate fills the panel holes
        # plate and foot have the same width (owner's choice), set by the pocket and the buttons
        self.holder_x0 = min(self.pocket_x0, -bz)
        self.holder_x1 = max(self.pocket_x1, bz)
        # floor bolts: as far out as the foot allows (1.5 mm around the nut traps); they
        # sit under the button bodies' edges, the nuts flush with the foot top below them
        trap_r = (M25_NUT_AF + TRAP_PLAY) / math.sqrt(3)
        self.bolt_dx = math.floor((min(-self.holder_x0, self.holder_x1) - trap_r - 1.5) * 10) / 10
        self.holder_bolts = [(sx * self.bolt_dx, HOLDER_BOLT_Y) for sx in (-1, 1)]
        self.foot_x0, self.foot_x1 = self.holder_x0, self.holder_x1
        self.holder_w = self.holder_x1 - self.holder_x0
        # printed standing on its foot: the pocket ceiling is a 45 degree ramp up to the
        # front face, and the rim above it is HOLDER_RIM thick at the front
        self.pocket_top = self.oled_z + ph / 2
        self.holder_top = self.pocket_top + self.oled_stack + 0.1 + HOLDER_RIM   # top of the upright plate
        # input board
        # microSD access: a lane behind the card, card width + sd_lane each side, kept free
        self.sd_x0, self.sd_x1 = self.pi_x0 + SD_Y0, self.pi_x0 + SD_Y1
        self.lane_x0, self.lane_x1 = self.sd_x0 - self.sd_lane, self.sd_x1 + self.sd_lane
        if not self.board_x:   # input board just left of the lane
            self.board_x = round(self.lane_x0 - 0.5 - BOARD_W / 2, 1)
        self.board_x0 = self.board_x - BOARD_W / 2
        self.board_mounts = [(self.board_x0 + 1.27 + 2.54 * r, self.board_y0 + 1.27 + 2.54 * 12) for r in (1, 9)]
        # USB disk: front left, centred in the gap between the left wall and the OLED holder
        gap = self.holder_x0 + self.wi
        self.disk_play = (gap - self.disk_w) / 2
        self.disk_x1 = self.holder_x0 - self.disk_play
        self.disk_x0 = self.disk_x1 - self.disk_w
        self.disk_y0 = self.disk_front_gap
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
    """(x, z), seen from the front. disk: node4's panel with the USB plug hole."""
    s = rrect(0, PANEL_H / 2, PANEL_W, PANEL_H, 2.0)
    cuts = [stadium(sx * HOLE_SPACING / 2, U / 2 - 0.4, 10.0, 6.6) for sx in (-1, 1)]
    # OLED window over the lit area (the holder is bolted to the floor, not the panel)
    cuts.append(rrect(0, c.oled_z, c.window_w, c.window_h, 0.6))
    # buttons
    for sx in (-1, 1):
        cuts.append(circle(sx * c.btn_x, c.btn_z, c.btn_panel_hole))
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
    return union([rrect(0, c.oled_z, c.window_w, c.window_h, 0.6),
                  circle(-c.btn_x, c.btn_z, c.btn_panel_hole), circle(c.btn_x, c.btn_z, c.btn_panel_hole),
                  rrect((x0 + x1) / 2, (z0 + z1) / 2, x1 - x0, z1 - z0, 1.0)] + ([disk_hole(c)] if disk else []))


def floor_vents(c: Cfg, disk=False):
    """Hexagon vents (honeycomb) over the floor, minus every hexagon that comes too
    close to an edge, a wall mortise, a fastener hole or the holder foot."""
    T = c.T
    inner = rect(-c.hw + 6, 6, c.hw - 6, c.body_d - 6)                                   # 6 mm from the edges
    keep = []
    for sx in (-1, 1):
        a, b = sorted((sx * c.wi, sx * c.wo))
        keep.append(rect(a - 3, 0, b + 3, c.body_d))                                     # 3 mm from the side walls (full length)
    holes = [c.pi_xy(X, Y) for X, Y in PI_HOLES] + c.board_mounts + c.holder_bolts + (c.disk_bolts if disk else [])
    keep += [circle(x, y, M25_CLEAR + 8) for x, y in holes]                               # 4 mm from holes
    keep.append(rect(c.foot_x0 - 2, 0, c.foot_x1 + 2, HOLDER_FOOT_D + 2))                # not under the holder foot
    keep = union(keep)
    # honeycomb like the minirack's top/bottom panels: pointy-top hexagons (a corner
    # along the depth), every other row shifted half a pitch, centred on x = 0
    r = c.vent_hex / math.sqrt(3)
    px = c.vent_hex + c.vent_web
    py = px * math.sqrt(3) / 2
    slots = []
    ny = int((c.body_d - 2 * r) // py) + 1
    y_first = (c.body_d - (ny - 1) * py) / 2
    for j in range(ny):
        y = y_first + j * py
        off = px / 2 if j % 2 else 0.0
        k = int(c.hw // px) + 1
        for i in range(-k, k + 1):
            x = i * px + off
            h = CrossSection.circle(r, 6).rotate(30).translate((x, y))
            if (h - inner).area() < 0.01 and (h ^ keep).area() < 0.01:
                slots.append(h)
    return slots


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
    Upright plate: pocket for the module (glass against the panel), relief for the
    parts on its back, slot for the pin header; below it the two buttons, each
    clamped in a thin web at the front of the plate (counterbored from the back for
    the nut; the panel only has clearance holes). Foot: on the floor, as wide as the
    plate, 2 M2.5 bolts outside the buttons, from under the floor, nuts on top.
    Fillets along the inside corner stiffen the L; they are cut away behind the
    buttons. It prints standing on its foot: the pocket and relief ceilings are
    45 degree ramps and the button holes are round, so nothing needs support."""
    pw, ph = c.oled_pcb_w + 0.4, c.oled_pcb_h + 0.4
    d_pocket, d_relief = c.oled_stack + 0.1, 1.8
    D = c.holder_d
    cx, oz, bz = c.oled_cx, c.oled_z, c.btn_z
    hx0, hx1, px0, px1 = c.holder_x0, c.holder_x1, c.pocket_x0, c.pocket_x1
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
    fil -= munion([box(sx * c.btn_x - gap, -1, z0, sx * c.btn_x + gap, D + 6, bz + gap) for sx in (-1, 1)])
    m = munion([plate, foot, fil])
    m -= ramp_cut(cx - pw / 2, cx + pw / 2, 0, d_pocket, oz - ph / 2, oz + ph / 2)
    m -= ramp_cut(cx - pw / 2 + 2, cx + pw / 2 - 2, d_pocket - 0.01, d_pocket + d_relief, oz - ph / 2 + 2, oz + ph / 2 - 2)
    # pin header slot at the right end (4 pins, vertical row), through the back; 45 degree roof
    sx0, sx1 = cx + pw / 2 - 4.2, cx + pw / 2 - 0.6
    roof = polygon([(sx0, oz - 5.6), (sx1, oz - 5.6), (sx1, oz + 5.6), ((sx0 + sx1) / 2, oz + 5.6 + (sx1 - sx0) / 2),
                    (sx0, oz + 5.6)])
    m -= Manifold.extrude(roof, D + 6 - d_pocket + 0.01).transform([[1, 0, 0, 0], [0, 0, 1, d_pocket - 0.01], [0, 1, 0, 0]])
    for sx in (-1, 1):   # round holes (owner's choice): thread hole through the web, counterbore behind it
        m -= cyl(c.btn_hole, D + 2, 64).rotate((-90, 0, 0)).translate((sx * c.btn_x, -1, bz))
        m -= cyl(c.btn_cbore, D + 2, 64).rotate((-90, 0, 0)).translate((sx * c.btn_x, c.btn_web, bz))
    # bolts from under the floor; the nuts drop into hex traps on top of the foot
    # (open upwards, so they print without a roof).
    trap_af, trap_d = M25_NUT_AF + TRAP_PLAY, M25_NUT_T + 0.2
    for x, y in c.holder_bolts:
        m -= cyl(M25_CLEAR, ft + 2).translate((x, y, z0 - 1))
        hexa = CrossSection.circle(trap_af / math.sqrt(3), 6).rotate(90).translate((x, y))
        m -= Manifold.extrude(hexa, trap_d + 1).translate((0, 0, z0 + ft - trap_d))
    return m


def oled_holder_print(c: Cfg):
    """Standing on its foot, as installed: the pocket, relief and pin-slot ceilings
    are 45 degree ramps; the round button holes bridge their own tops, so no
    supports are needed."""
    m = oled_holder(c)
    b = m.bounding_box()
    return m.translate((-b[0], -b[1], -b[2]))


# --------------------------------------------------------------------------- #
# Printed parts: USB disk clamp (node4)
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


def print_pose(m: Manifold):
    b = m.bounding_box()
    return m.translate((-b[0], -b[1], -b[2]))


# --------------------------------------------------------------------------- #
# Assembly
# --------------------------------------------------------------------------- #

def pi_model(c: Cfg, nvme):
    """Pi 4 / Pi 5 envelope: PCB, port blocks, GPIO header, microSD, standoffs,
    and for node1 the NVMe base under the Pi."""
    z = c.pi_z(nvme)
    zt = z + PI_T
    x0, y0 = c.pi_x0, c.pi_y0
    parts = [box(x0, y0, z, x0 + PI_W, y0 + PI_L, zt)]
    # ports (Pi 4 layout; the Pi 5 swaps Ethernet and USB, same envelope)
    py = y0 - c.port_overhang
    for yc, w, h, l in ((9.0, 13.2, c.port_h, 17.5), (27.0, 13.2, c.port_h, 17.5), (45.75, 16.0, 13.5, 21.0)):
        parts.append(box(x0 + yc - w / 2, py, zt, x0 + yc + w / 2, py + l, zt + h))
    # GPIO header (2 x 20 pins along the right long edge) with plugged Dupont housings
    hx = x0 + 52.5
    parts.append(box(hx - 2.6, y0 + PI_L - 58.0, zt, hx + 2.6, y0 + PI_L - 7.0, zt + 8.5))
    parts.append(box(hx - 2.6, y0 + PI_L - 23.0, zt + 8.5, hx + 2.6, y0 + PI_L - 7.0, zt + c.gpio_plug_h))
    parts.append(box(hx - 2.6, y0 + PI_L - 58.0, zt + 8.5, hx + 2.6, y0 + PI_L - 53.0, zt + c.gpio_plug_h))
    # heatsink / Active Cooler over the SoC
    parts.append(box(x0 + 5.0, y0 + PI_L - 62.0, zt, x0 + 45.0, y0 + PI_L - 22.0, zt + c.cooler_h))
    # microSD sticking out at the rear, under the board
    parts.append(box(x0 + SD_Y0, y0 + PI_L - 3.0, z - 1.5, x0 + SD_Y1, y0 + PI_L + 2.5, z))
    stand = []
    for X, Y in PI_HOLES:
        x, y = c.pi_xy(X, Y)
        stand.append(cyl(5.0, z - c.floor_top, 6).translate((x, y, c.floor_top)))
    if nvme:   # NVMe base under the Pi: board + drives, same footprint (envelope)
        parts.append(box(x0, y0 + 2, c.floor_top + 2, x0 + PI_W, y0 + PI_L, z - 6) -
                     munion([cyl(7, 40).translate((*c.pi_xy(X, Y), 0)) for X, Y in PI_HOLES]))
    return munion(parts), munion(stand)


def assemble(c: Cfg, nvme=False, disk=False):
    """{key: Manifold} in unit coordinates."""
    T = c.T
    A = {}
    A["front_panel"] = ext_xz(front_panel(c, nvme, disk), -T, 0)
    A["floor"] = ext_xy(floor_plate(c, disk), c.floor_z, c.floor_top)
    w = side_wall(c)
    A["side_walls"] = munion([ext_yz(w, -c.wo, -c.wi), ext_yz(w, c.wi, c.wo)])
    A["oled_holder"] = oled_holder(c)
    # --- bought parts ---
    pi, stand = pi_model(c, nvme)
    A["pi"] = pi
    A["pi_standoffs"] = stand
    cx, zc = c.oled_cx, c.oled_z
    pw, ph = c.oled_pcb_w, c.oled_pcb_h
    A["oled"] = munion([
        box(c.glass_x0, 0.01, zc - ph / 2 + 0.3, c.glass_x1, 1.4, zc + ph / 2 - 0.3),                      # glass
        box(cx - pw / 2, 1.4, zc - ph / 2, cx + pw / 2, c.oled_stack, zc + ph / 2),                          # PCB
        box(cx + pw / 2 - 3.8, c.oled_stack, zc - 5.2, cx + pw / 2 - 1.0, c.oled_stack + 14.0, zc + 5.2),  # header + plug
    ])
    btn = []
    for sx in (-1, 1):
        x = sx * c.btn_x
        bz = c.btn_z
        # switch inserted from the back: shoulder against the back of the web (y = btn_web),
        # thread forwards through the web, nut on the front inside the panel hole, then
        # plunger + cap
        tf = c.btn_web - c.btn_thread                                                          # thread end (front)
        btn.append(cyl(7.0, c.btn_thread).rotate((-90, 0, 0)).translate((x, tf, bz)))          # M7 thread
        btn.append(cyl(c.btn_cap_d, c.btn_front_h).rotate((-90, 0, 0)).translate((x, tf - c.btn_front_h, bz)))  # plunger + cap
        btn.append(cyl(c.btn_body_d, c.btn_depth).rotate((-90, 0, 0)).translate((x, c.btn_web, bz)))  # body + lugs
        btn.append(cyl(c.btn_keep_d, c.btn_nut_t, 6).rotate((-90, 0, 0)).translate((x, -c.btn_nut_t, bz)))  # nut on the front
    A["buttons"] = munion(btn)
    bz = c.floor_top + c.board_standoff
    x0, y0 = c.board_x0, c.board_y0
    A["input_board"] = munion([
        box(x0, y0, bz, x0 + BOARD_W, y0 + BOARD_L, bz + 1.6),
        box(c.board_x - 5.1 - 2.5, y0 + 2.54 * 10.4, bz + 1.6, c.board_x + 5.1 + 2.5, y0 + BOARD_L + 0.6, bz + 1.6 + 10.0),  # J1
        cyl(10.0, 20.0).translate((c.board_x, y0 + 1.27 + 2.54 * 8, bz + 1.6)),                                            # C1
    ])
    A["board_standoffs"] = munion([cyl(5.0, c.board_standoff, 6).translate((x, y, c.floor_top))
                                   for x, y in c.board_mounts])
    if disk:
        A["disk_cradles"] = munion([disk_cradle(c, False), disk_cradle(c, True)])
        A["disk_bars"] = munion([disk_bar(c, y) for y in c.cradle_y])
        A["usb_disk"] = box(c.disk_x0, c.disk_y0, c.disk_z0, c.disk_x1, c.disk_y1, c.disk_z1) - \
            box(c.conn_x0, c.disk_y0 - 1, c.conn_z - c.disk_conn_h / 2, c.conn_x1, c.disk_y0 + 6, c.conn_z + c.disk_conn_h / 2)
    return A


BOUGHT = ("pi", "pi_standoffs", "oled", "buttons", "input_board", "board_standoffs")
# pairs that touch by design (glass against the panel, nut on the panel, standoffs on the floor ...)
TOUCHING = {("front_panel", "buttons"), ("floor", "pi_standoffs"), ("pi", "pi_standoffs"),
            ("floor", "board_standoffs"), ("input_board", "board_standoffs"), ("oled_holder", "oled"),
            ("oled_holder", "floor"), ("oled_holder", "front_panel"),
            ("oled_holder", "buttons"), ("disk_cradles", "floor"), ("usb_disk", "disk_cradles"),
            ("usb_disk", "disk_bars"), ("disk_bars", "disk_cradles")}


# --------------------------------------------------------------------------- #
# Output writers (same formats as minirack / minirack-topfan)
# --------------------------------------------------------------------------- #

def kerf_comp(cs, c: Cfg):
    return cs.offset(c.kerf / 2, JoinType.Miter, 2.0) if c.kerf > 0 else cs


def write_svg(path, placed, w, h, title=""):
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
    out.append("</g></svg>")
    with open(path, "w") as f:
        f.write("\n".join(out))


def write_dxf(path, placed):
    import ezdxf
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4
    doc.layers.add("CUT", color=1)
    msp = doc.modelspace()
    for cs, dx, dy in placed:
        for poly in cs.translate((dx, dy)).to_polygons():
            msp.add_lwpolyline([(float(x), float(y)) for x, y in np.asarray(poly)], close=True,
                               dxfattribs={"layer": "CUT"})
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
                        sh["parts"].append((name, cc, shelf[2] - x0, shelf[0] - y0))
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
                        sh["parts"].append((name, cc, margin - x0, y - y0))
                        done = True
                        break
            if done:
                break
        if not done:
            for cc, w, h, x0, y0, t in cands(cs):
                if margin + h <= ymax and margin + w <= xmax:
                    sheets.append({"shelves": [[margin, h, margin + w + gap]], "next_y": margin + h + gap,
                                   "parts": [(name, cc, margin - x0, margin - y0)]})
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
    ("floor", "Floor", "#d8b48a", "laser", (0, 0, -40), False),
    ("side_walls", "Side walls", "#cfa77a", "laser", (0, 0, -15), False),
    ("oled_holder", "OLED holder", "#3d7fb8", "print", (0, -45, 0), False),
    ("oled", "OLED 0.91\" 128x32", "#1c2a44", "buy", (0, -62, 0), False),
    ("buttons", "Buttons (blue / red)", "#8a8f96", "buy", (0, -100, 0), True),
    ("pi", "Raspberry Pi 4 / 5", "#2f7d46", "buy", (0, 0, 45), False),
    ("pi_standoffs", "M2.5 standoffs", "#c8a54a", "buy", (0, 0, 20), True),
    ("input_board", "5 V input board", "#a8873f", "buy", (0, 40, 35), False),
    ("board_standoffs", "M2.5 nylon standoffs", "#eeeeee", "buy", (0, 40, 15), False),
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
VIEW_VARIANTS = [  # key, button label, note
    ("std", "Plain", "node2, node3: bare Pi on standoffs."),
    ("nvme", "NVMe", "node1: Pi 5 raised on its NVMe base; port opening higher."),
    ("disk", "Disk", "node4: USB disk front left in a printed clamp; USB hole in the panel."),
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
        "floor": (floor_plate(c), c.shelves_std + c.shelves_nvme),
        "floor_disk": (floor_plate(c, True), c.shelves_disk),
        "side_wall": (side_wall(c), 2 * (c.shelves_std + c.shelves_disk + c.shelves_nvme)),
    }
    for name, (cs, _) in parts.items():
        k = kerf_comp(cs, c)
        x0, y0, x1, y1 = k.bounds()
        placed = [(k, -x0 + 5, -y0 + 5)]
        write_svg(os.path.join(laser, f"part_{name}.svg"), placed, round(x1 - x0 + 10, 2), round(y1 - y0 + 10, 2), name)
        write_dxf(os.path.join(laser, f"part_{name}.dxf"), placed)
    items = [(n, kerf_comp(cs, c)) for n, (cs, q) in parts.items() for _ in range(q)]
    sheets, misfits = nest(items)
    sheet_lines = []
    for i, ps in enumerate(sheets, 1):
        sname = f"sheet_4mm_{i}"
        placed = [(cs, dx, dy) for _, cs, dx, dy in ps]
        write_svg(os.path.join(laser, f"{sname}.svg"), placed, SHEET_W, SHEET_H, sname)
        write_dxf(os.path.join(laser, f"{sname}.dxf"), placed)
        names = [n for n, *_ in ps]
        sheet_lines.append(f"- {sname}: " + ", ".join(f"{names.count(n)} x {n}" for n in dict.fromkeys(names)))
    for n in misfits:
        sheet_lines.append(f"- {n}: DOES NOT FIT a 600 x 400 sheet")
        problems.append(f"{n} does not fit the laser")

    hp = oled_holder_print(c)
    write_stl(os.path.join(printd, "oled_holder.stl"), hp)
    prints = {"disk_cradle_front": print_pose(disk_cradle(c, False)),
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
    write_stl(os.path.join(asm, "asm_pi_nvme.stl"), AN["pi"])
    AD = assemble(c, False, True)
    for k in ("front_panel", "floor", "disk_cradles", "disk_bars", "usb_disk"):
        write_stl(os.path.join(asm, f"asm_disk_{k}.stl"), AD[k])
    allm = munion(list(A.values()))
    write_stl(os.path.join(asm, "shelf_assembly.stl"), allm)
    bb = allm.bounding_box()

    # internal interference
    internal = []
    for vname, V in (("std", A), ("nvme", AN), ("disk", AD)):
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
        b = munion([m for k, m in parts.items() if k != "buttons"]).bounding_box()
        return b[4] - b[1]
    cap_out = c.btn_thread + c.btn_front_h - c.btn_web - c.T
    rule(depth_wo_caps(A) <= MAX_DEPTH + 0.01,
         f"overall depth incl. bought parts, without the button caps {depth_wo_caps(A):.1f} mm <= {MAX_DEPTH:g} mm "
         f"(with the caps {depth:.1f} mm)")
    rule(cap_out <= MAX_CAP_OUT, f"button caps {cap_out:.1f} mm in front of the panel (owner accepts <= {MAX_CAP_OUT:g})")
    bn = munion(list(AN.values())).bounding_box()
    rule(bb[2] >= 0 and bb[5] <= U_TOP, f"std: everything inside its own U: z {bb[2]:.1f} ... {bb[5]:.1f} (0 ... {U_TOP:.2f})")
    rule(bn[2] >= 0 and bn[5] <= U_TOP, f"nvme: everything inside its own U: z {bn[2]:.1f} ... {bn[5]:.1f} (0 ... {U_TOP:.2f})")
    for nv, label in ((False, "std"), (True, "nvme")):
        top = c.pi_z(nv) + PI_T + c.gpio_plug_h
        rule(U_TOP - top >= 4.0, f"{label}: {U_TOP - top:.1f} mm above the GPIO plugs for the wires to bend (>= 4)")
    for nv, dk, label in ((False, False, "std"), (True, False, "nvme"), (False, True, "disk")):
        holes = panel_openings(c, nv, dk)
        tight = [x for x in c.floor_front_tabs
                 if (rect(x - 10 - 4, c.floor_z - 4, x + 10 + 4, c.floor_top + 4) ^ holes).area() > 0.01]
        rule(not tight, f"{label}: >= 4 mm panel between every floor finger slot and the panel holes"
                        + (f" (too close: x = {tight})" if tight else ""))
    pitches = [b - a for a, b in zip(c.floor_front_tabs, c.floor_front_tabs[1:])]
    rule(max(pitches) - min(pitches) < 0.01 and abs(c.floor_front_tabs[0] + c.floor_front_tabs[-1]) < 0.01,
         f"floor fingers evenly spread: x = {', '.join(f'{x:.3f}' for x in c.floor_front_tabs)}")
    rule(c.floor_z >= 2.0, f"M2.5 screw heads under the floor stay in our U (floor underside {c.floor_z:g} mm)")
    # USB disk (node4)
    bd = munion(list(AD.values())).bounding_box()
    rule(bd[2] >= 0 and bd[5] <= U_TOP and depth_wo_caps(AD) <= MAX_DEPTH + 0.01,
         f"disk: everything inside its own U and <= {MAX_DEPTH:g} mm deep without the button caps "
         f"(z {bd[2]:.1f} ... {bd[5]:.1f}, depth {depth_wo_caps(AD):.1f})")
    rule(c.disk_play >= 0.5, f"disk: {c.disk_play:.2f} mm play to the left side wall and to the OLED holder (>= 0.5)")
    rule(c.disk_z0 >= c.floor_top + HOLDER_FOOT_T + 0.5,
         f"disk: {c.disk_z0 - c.floor_top - HOLDER_FOOT_T:.1f} mm above the OLED holder foot")
    rule(c.conn_x0 >= c.disk_x0 + 1 and c.conn_z + c.disk_conn_h / 2 <= c.disk_z1 - 0.5,
         f"disk: connector on the front face, hole at x {c.conn_x0:.1f} ... {c.conn_x1:.1f}, z {c.conn_z:.1f}")
    lig = min(c.conn_z - c.disk_hole_h / 2 - c.floor_top, -c.btn_x - c.btn_panel_hole / 2 - c.conn_x1)
    rule(lig >= 4.0, f"disk: >= 4 mm panel around the USB hole ({lig:.1f} mm)")
    rule(c.disk_y1 + 3.3 <= c.body_d - 6, "disk: rear stop on the floor")
    rule(c.disk_x1 <= c.board_x0 - 5 and c.disk_x1 <= c.pi_x0 - 5, "disk clear of the input board and the Pi")
    rule(c.post_x1 + CRADLE_FLANGE <= -c.btn_x - c.btn_body_d / 2 + 0.01 or min(c.cradle_y) - CRADLE_W / 2 >= c.btn_depth + 2,
         "disk cradles clear of the button bodies")
    for nv, label in ((False, "std"), (True, "nvme")):
        x0, z0, x1, z1 = c.opening(nv)
        rule(PANEL_H - z1 >= 4.0, f"{label}: material above the port opening {PANEL_H - z1:.1f} mm >= 4")
        rule(x1 <= OPENING_MAX_X, f"{label}: port opening inside the rail opening (x <= {OPENING_MAX_X:g})")
        rule(c.wi - x1 >= 4.0, f"{label}: panel between port opening and side-wall mortise {c.wi - x1:.1f} mm >= 4")
    keep = c.btn_keep_d / 2
    hole_r = c.btn_panel_hole / 2
    cav_z0 = c.oled_z - (c.oled_pcb_h + 0.4) / 2
    rule(c.btn_z + hole_r <= cav_z0 - 0.5,
         f"panel holes stay below the OLED pocket, showing the holder face ({cav_z0 - (c.btn_z + hole_r):.1f} mm)")
    rule(c.holder_x0 <= -c.btn_x - hole_r - 1 and c.holder_x1 >= c.btn_x + hole_r + 1 and c.btn_z - hole_r >= c.floor_top + 1,
         "the holder fills the panel holes all round")
    rule(2 * c.btn_x - c.btn_panel_hole >= 3.0, f"panel between the two button holes {2 * c.btn_x - c.btn_panel_hole:.1f} mm >= 3")
    rule(2 * c.btn_x - c.btn_keep_d >= 1.0, f"the two button nuts clear each other ({2 * c.btn_x - c.btn_keep_d:.1f} mm)")
    rule(abs(c.window_w / 2 - (c.btn_x + hole_r)) < 0.01,
         f"OLED window ends line up with the outer edges of the button holes (x = +/-{c.window_w / 2:.1f})")
    rule(c.glass_x0 <= -c.window_w / 2 - 0.3 and c.window_w / 2 + 0.3 <= c.glass_x1,
         f"OLED window inside the glass ({-c.window_w / 2 - c.glass_x0:.1f} / {c.glass_x1 - c.window_w / 2:.1f} mm to spare)")
    rule(c.btn_z - hole_r >= c.floor_top, "button holes above the floor")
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
    rule(2 * c.btn_x - c.btn_cbore >= 1.5, f"plate between the two counterbores {2 * c.btn_x - c.btn_cbore:.1f} mm >= 1.5")
    rule(c.btn_z + c.btn_cbore / 2 <= cav_z0 - 0.8,
         f"counterbores clear of the OLED pocket ({cav_z0 - c.btn_z - c.btn_cbore / 2:.1f} mm)")
    rule(c.btn_z - c.btn_cbore / 2 >= c.floor_top + HOLDER_FOOT_T,
         f"counterbores above the foot ({c.btn_z - c.btn_cbore / 2 - c.floor_top - HOLDER_FOOT_T:.1f} mm)")
    rule(c.foot_x0 == c.holder_x0 and c.foot_x1 == c.holder_x1, "holder plate and foot equally wide")
    rule(max(c.holder_x1, c.foot_x1) <= c.pi_x0 - 1.0,
         f"holder clear of the Pi ({c.pi_x0 - max(c.holder_x1, c.foot_x1):.1f} mm)")
    rule(c.bolt_dx >= c.btn_x + c.btn_hole / 2 + 0.5,
         f"floor bolts outside the button holes (x = +/-{c.bolt_dx:.1f}); M2.5 nuts go into the traps before the buttons")
    body_gap = c.btn_z - c.btn_body_d / 2 - (c.floor_top + HOLDER_FOOT_T)
    rule(body_gap >= 0.5,
         f"floor-bolt nuts and bolt ends (flush with the foot top) below the switch bodies ({body_gap:.1f} mm); "
         f"the bodies keep the nuts in their traps")
    trap_r = (M25_NUT_AF + TRAP_PLAY) / math.sqrt(3)
    rule(c.bolt_dx + trap_r <= min(-c.foot_x0, c.foot_x1) - 1.5,
         f"nut traps >= 1.5 mm inside the foot's ends ({min(-c.foot_x0, c.foot_x1) - c.bolt_dx - trap_r:.1f} mm)")
    for nv, label in ((False, "std"), (True, "nvme")):
        lig = c.opening(nv)[0] - (c.btn_x + hole_r)
        rule(lig >= 3.0, f"{label}: panel between the red button hole and the port opening {lig:.1f} mm >= 3")
    plate_d = c.oled_stack + 0.1 + 1.8 + 1.6
    nut_r = 5.0 / math.sqrt(3)                       # M2.5 nut, across corners / 2
    rule(min(y for _, y in c.holder_bolts) - nut_r >= plate_d + 4.0 + 0.5,
         "OLED holder nuts clear of the corner fillet")
    rule(min(y for _, y in c.holder_bolts) >= 4 + M25_CLEAR / 2 and HOLDER_BOLT_Y + nut_r <= HOLDER_FOOT_D,
         "OLED holder bolts in solid floor and on the foot")
    trap_r = (M25_NUT_AF + TRAP_PLAY) / math.sqrt(3)              # corner radius, corner along y
    rule(HOLDER_BOLT_Y + trap_r <= HOLDER_FOOT_D - 1.5 and HOLDER_BOLT_Y - trap_r >= c.holder_d + 4.0,
         f"nut traps inside the foot, clear of the fillet ({HOLDER_FOOT_D - HOLDER_BOLT_Y - trap_r:.1f} mm wall at the back)")
    rule(HOLDER_FOOT_T - (M25_NUT_T + 0.2) >= 1.5,
         f"foot under the nut traps {HOLDER_FOOT_T - M25_NUT_T - 0.2:.1f} mm >= 1.5")
    vents = floor_vents(c)
    va = sum(v.area() for v in vents)
    rule(c.vent_web >= 3.0,
         f"floor vents: {len(vents)} hexagons of {c.vent_hex:g} mm, {va / 100:.0f} cm2 open; web {c.vent_web:g} mm (>= 3)")
    rule(c.oled_z - 5.2 >= c.btn_z + c.btn_body_d / 2 + 0.5, "OLED plug clear of the switch bodies")
    rule(c.holder_top <= PANEL_H - 2.0, f"holder top at z {c.holder_top:.1f}, below the panel top")
    rule(PANEL_H - (c.oled_z + (c.oled_active_h + 1.6) / 2) >= 5.0,
         f"panel above the OLED window {PANEL_H - (c.oled_z + (c.oled_active_h + 1.6) / 2):.1f} mm >= 5")
    rule(c.board_y0 >= c.pi_y0 + PI_L + 3 + 2, "input board behind the Pi's microSD")
    bx1 = c.board_x0 + BOARD_W
    rule(bx1 <= c.lane_x0 or c.board_x0 >= c.lane_x1,
         f"microSD card reachable from the rear: lane x {c.lane_x0:.1f} ... {c.lane_x1:.1f} free "
         f"(input board x {c.board_x0:.1f} ... {bx1:.1f})")
    rule(c.board_x0 >= -c.wi + 2 and bx1 <= c.wi - 2, "input board between the side walls")
    rule(c.board_y0 + BOARD_L <= c.body_d, "input board on the floor; J1 faces the open rear")

    fit_lines, fit_problems, sample = fit_check(c, {"std": A, "nvme (node1)": AN, "disk (node4)": AD})
    problems += fit_problems
    if sample:
        mr, rc, R = sample
        for k, m in R.items():
            write_stl(os.path.join(asm, f"rack_{k}.stl"), m)
        for k, m in A.items():
            write_stl(os.path.join(asm, f"rack_unit_{k}.stl"), place_in_rack(m, mr, rc, VIEW_U))

    write_viewer(c, {"std": A, "nvme": AN, "disk": AD}, sample, os.path.join(asm, "viewer.html"), depth)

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
            f"| Buttons (panel hole {c.btn_panel_hole:g}, mounted in the holder) | blue x = {-c.btn_x:g}, red x = {c.btn_x:g}, z {c.btn_z:.2f} |",
            f"| OLED + button holder | plate and foot x {c.holder_x0:.1f} ... {c.holder_x1:.1f}, z up to {c.holder_top:.1f}, {c.holder_d:.1f} thick; buttons in a {c.btn_web:g} mm web, {c.btn_cbore:g} mm counterbore; floor bolts x = +/-{c.bolt_dx:.1f} |",
            f"| Port opening std (x0, z0, x1, z1) | {ps[0]:.1f}, {ps[1]:.1f}, {ps[2]:.1f}, {ps[3]:.1f} |",
            f"| Port opening nvme / node1 | {pn[0]:.1f}, {pn[1]:.1f}, {pn[2]:.1f}, {pn[3]:.1f} |",
            f"| Pi PCB underside above the floor top: std / node1 | {c.pi_lift:g} / {c.pi_lift_nvme:g} |",
            f"| Holder floor bolts | M2.5 x {c.T + HOLDER_FOOT_T:g} from under the floor, nut in the hex trap on top of the foot |",
            f"| USB disk (node4) | x {c.disk_x0:.2f} ... {c.disk_x1:.2f}, y {c.disk_y0:.1f} ... {c.disk_y1:.1f}, z {c.disk_z0:.1f} ... {c.disk_z1:.1f}; play {c.disk_play:.2f} each side |",
            f"| USB hole in node4's panel | {c.disk_hole_w:g} x {c.disk_hole_h:g} at x {(c.conn_x0 + c.conn_x1) / 2:.2f}, z {c.conn_z:.1f} |",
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
