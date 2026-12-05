#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Ernest Neijenhuis
# SPDX-License-Identifier: CC-BY-NC-4.0
"""
Build drawing of the 5 V input board -> ../docs/img/input_board.svg

The board is perfboard with a 2.54 mm hole grid, COLS x ROWS holes. Every part
sits on real holes, given as (column, row) from the top-left hole of the
component side. Two views:
  - component side (top), as you look at it while placing parts
  - solder side (bottom), flipped left-to-right, with the tinned-wire bridges

Usage: python3 input_board.py [output.svg]
Standard library only. Keep it consistent with wiring.py (nets, part values).
"""
import os
import sys

COLS, ROWS = 15, 11
P = 30                      # pixels per 2.54 mm hole pitch
W, H = 1340, 720
BG, INK, MUTED = "#ffffff", "#1d231f", "#5d6860"
RED, BLACK = "#d62728", "#222222"
FONT = "font-family='IBM Plex Sans, Helvetica, Arial, sans-serif'"
MONO = "font-family='IBM Plex Mono, Menlo, Consolas, monospace'"

# ---------------------------------------------------------------- layout (col, row)
J1_POS, J1_NEG = (12, 4), (12, 6)          # Phoenix 1759017 right-angle header, 5.08 mm = 2 holes (drill 1.4 mm)
C1_POS, C1_NEG = (8, 4), (8, 6)            # radial 10 mm, 5 mm lead pitch
D1_K, D1_A = (4, 4), (4, 8)                # axial DO-15 lying flat, band (cathode) at +5 V
OUT_5V = [(1, 3), (1, 4)]                  # wires to Pi pins 2 and 4
OUT_GND = [(1, 6), (1, 7)]                 # wires to Pi pins 6 and 14
MOUNT = [(12, 1), (12, 9)]                 # M2.5 mounting holes, drilled to 2.9 mm, either side of J1
MOUNT_R = 1.45 / 2.54 * P                  # 2.9 mm hole
HEAD_R = 3.0 / 2.54 * P                    # 6 mm printed spacer: keep-out

# bottom-side bridges (tinned wire), per net: list of (from, to) hole pairs
BRIDGES = {
    RED: [((1, 4), (12, 4)), ((1, 3), (1, 4))],
    BLACK: [((1, 6), (12, 6)), ((1, 6), (1, 7)), ((4, 6), (4, 8))],
}
LEADS = [J1_POS, J1_NEG, C1_POS, C1_NEG, D1_K, D1_A, *OUT_5V, *OUT_GND]

out = []


def text(x, y, s, size=13, anchor="start", weight="400", color=INK, mono=False):
    out.append(f"<text x='{x:.1f}' y='{y:.1f}' font-size='{size}' text-anchor='{anchor}' font-weight='{weight}' "
               f"fill='{color}' {MONO if mono else FONT}>{s}</text>")


class View:
    def __init__(self, ox, oy, mirror):
        self.ox, self.oy, self.mirror = ox, oy, mirror

    def xy(self, c, r):
        c = (COLS - 1 - c) if self.mirror else c
        return self.ox + c * P, self.oy + r * P

    def board(self):
        x0, y0 = self.ox - 0.7 * P, self.oy - 0.7 * P
        w, h = (COLS - 1 + 1.4) * P, (ROWS - 1 + 1.4) * P
        out.append(f"<rect x='{x0}' y='{y0}' width='{w}' height='{h}' rx='4' fill='#e9d8a6' stroke='#9b844a' stroke-width='1.5'/>")
        for c in range(COLS):
            for r in range(ROWS):
                x, y = self.xy(c, r)
                if (c, r) in MOUNT:
                    out.append(f"<circle cx='{x}' cy='{y}' r='{HEAD_R}' fill='none' stroke='{MUTED}' "
                               f"stroke-width='1' stroke-dasharray='3 3'/>"
                               f"<circle cx='{x}' cy='{y}' r='{MOUNT_R}' fill='#ffffff' stroke='#8a7440' stroke-width='1.5'/>")
                    continue
                if self.mirror:  # copper pads on the solder side
                    out.append(f"<circle cx='{x}' cy='{y}' r='7' fill='#d7a95a' stroke='#a87a32' stroke-width='1'/>")
                out.append(f"<circle cx='{x}' cy='{y}' r='3' fill='#6b5a2e'/>")
        # grid labels: columns 1..15 above, rows A..I on the left
        for c in range(COLS):
            x, _ = self.xy(c, 0)
            text(x, self.oy - 0.95 * P, str(c + 1), 10, "middle", color=MUTED, mono=True)
        for r in range(ROWS):
            _, y = self.xy(0, r)
            edge = self.ox - 1.05 * P
            text(edge, y + 4, "ABCDEFGHIJK"[r], 10, "middle", color=MUTED, mono=True)

    def wire_line(self, color, a, b, width=7):
        (x1, y1), (x2, y2) = self.xy(*a), self.xy(*b)
        out.append(f"<line x1='{x1}' y1='{y1}' x2='{x2}' y2='{y2}' stroke='{color}' stroke-width='{width}' "
                   f"stroke-linecap='round'/>")

    def joint(self, c, r):
        x, y = self.xy(c, r)
        out.append(f"<circle cx='{x}' cy='{y}' r='7.5' fill='#c8ccd0' stroke='#7d8288' stroke-width='1.5'/>")

    def lead(self, c, r):
        x, y = self.xy(c, r)
        out.append(f"<circle cx='{x}' cy='{y}' r='3.6' fill='#9aa0a6' stroke='#5f656b' stroke-width='1'/>")


def callout(x, y, tx, ty, lines, anchor="start"):
    out.append(f"<path d='M{x},{y} L{tx},{ty}' stroke='{MUTED}' stroke-width='1' fill='none'/>"
               f"<circle cx='{x}' cy='{y}' r='2.5' fill='{MUTED}'/>")
    dy = -4 - 15 * (len(lines) - 1) / 2
    for i, (s, weight) in enumerate(lines):
        text(tx + (6 if anchor == "start" else -6), ty + dy + 15 * i + 8, s, 12, anchor, weight)


def top_view(v):
    v.board()
    # output wires to the Pi, leaving to the left
    for (c, r), col in [(OUT_5V[0], RED), (OUT_5V[1], RED), (OUT_GND[0], BLACK), (OUT_GND[1], BLACK)]:
        x, y = v.xy(c, r)
        out.append(f"<path d='M{x},{y} L{x - P},{y} L{x - 2.4 * P},{y + (r - 5) * 6}' stroke='{col}' stroke-width='5' "
                   f"fill='none' stroke-linecap='round' stroke-linejoin='round'/>")
    for c, r in OUT_5V + OUT_GND:
        v.lead(c, r)

    # D1: axial, lying along column 4 between rows 3 and 7
    (kx, ky), (ax, ay) = v.xy(*D1_K), v.xy(*D1_A)
    out.append(f"<line x1='{kx}' y1='{ky}' x2='{ax}' y2='{ay}' stroke='#9aa0a6' stroke-width='2.5'/>")
    by0, by1 = ky + 0.55 * P, ay - 0.55 * P
    out.append(f"<rect x='{kx - 0.32 * P}' y='{by0}' width='{0.64 * P}' height='{by1 - by0}' rx='5' fill='#2b2b2b'/>")
    out.append(f"<rect x='{kx - 0.32 * P}' y='{by0 + 4}' width='{0.64 * P}' height='6' fill='#d0d0d0'/>")
    v.lead(*D1_K)
    v.lead(*D1_A)

    # C1: radial, 10 mm, + at row 3
    (px, py), (nx, ny) = v.xy(*C1_POS), v.xy(*C1_NEG)
    cx, cy, rad = px, (py + ny) / 2, 1.97 * P
    out.append(f"<circle cx='{cx}' cy='{cy}' r='{rad}' fill='#2b4c8c' stroke='#14284d' stroke-width='1.5'/>")
    # minus stripe on the GND side
    out.append(f"<path d='M{cx - rad * 0.8},{cy + rad * 0.6} A{rad},{rad} 0 0 0 {cx + rad * 0.8},{cy + rad * 0.6} Z' "
               f"fill='#b9c6e0'/>")
    text(cx, cy + rad * 0.86, "− − −", 12, "middle", "700", "#2b4c8c")
    out.append(f"<circle cx='{cx}' cy='{cy}' r='{rad * 0.45}' fill='none' stroke='#5d79b3' stroke-width='1'/>")
    text(px, py - 8, "+", 15, "middle", "700", "#ffffff")
    text(cx, cy + 5, "1000µF", 11, "middle", "600", "#ffffff")

    # J1: right-angle pluggable header, mating face at the right edge (the rear); the plug carries the wires
    (jx, jy1), (_, jy2) = v.xy(*J1_POS), v.xy(*J1_NEG)
    bx0, bx1, by0, by1 = jx - 1.15 * P, jx + 1.85 * P, jy1 - 1.0 * P, jy2 + 1.0 * P
    out.append(f"<rect x='{bx0}' y='{by0}' width='{bx1 - bx0}' height='{by1 - by0}' rx='3' fill='#2f8f4e' stroke='#155e2c' stroke-width='1.5'/>")
    for y, col, lab in ((jy1, RED, "+5V"), (jy2, BLACK, "0V")):
        out.append(f"<rect x='{jx - 0.22 * P}' y='{y - 0.22 * P}' width='{0.44 * P}' height='{0.44 * P}' "
                   f"fill='#d8c27a' stroke='#7a6420' stroke-width='1'/>")
        out.append(f"<rect x='{bx1 - 6}' y='{y - 8}' width='8' height='16' fill='#0d3a1a'/>")
        out.append(f"<path d='M{bx1 + 2},{y} L{bx1 + 2.4 * P},{y}' stroke='{col}' stroke-width='6' stroke-linecap='round'/>")
        text(bx1 + 2.5 * P, y + 5, lab, 13, weight="700", color=col)

    # callouts
    callout(*v.xy(1, 3), v.ox - 2.6 * P, v.oy - 2.0 * P,
            [("to Pi pins 2 + 4 (+5 V)", "600"), ("22 AWG, red", "400")], "end")
    callout(*v.xy(1, 7), v.ox - 2.6 * P, v.oy + 11.6 * P,
            [("to Pi pins 6 + 14 (GND)", "600"), ("22 AWG, black", "400")], "end")
    callout(kx, (by0 + by1) / 2 + 0.6 * P, v.ox + 1.2 * P, v.oy + 12.6 * P,
            [("D1  P6KE6.8A TVS", "600"), ("band (cathode) in row E (+5 V), other lead in row I", "400")])
    callout(cx - rad * 0.7, cy - rad * 0.7, v.ox + 4.5 * P, v.oy - 2.2 * P,
            [("C1  1000 µF 10 V", "600"), ("long leg (+) in row E, stripe (−) in row G", "400")])
    callout(jx + HEAD_R * 0.7, v.xy(*MOUNT[0])[1] - HEAD_R * 0.7, v.ox + 12.6 * P, v.oy - 2.2 * P,
            [("2 × M2.5 mounting hole, drill 2.9 mm", "600"), ("dashed: 6 mm keep-out for the printed spacer", "400")])
    callout(bx1 - 6, by1 - 6, v.ox + 15.2 * P, v.oy + 11.4 * P,
            [("J1  Phoenix 1759017 header (MSTB 2,5/2-G-5,08)", "600"), ("drill both holes to 1.4 mm (1 × 1 mm pins)", "400"),
             ("PSU cable: Phoenix 1757019 plug, 0.75 mm²", "400")])


def bottom_view(v):
    v.board()
    for color, pairs in BRIDGES.items():
        for a, b in pairs:
            v.wire_line(color, a, b)
    for c, r in LEADS:
        v.joint(c, r)
    # wires to the Pi leave on the (now right-hand) side
    for (c, r), col in [(OUT_5V[0], RED), (OUT_5V[1], RED), (OUT_GND[0], BLACK), (OUT_GND[1], BLACK)]:
        x, y = v.xy(c, r)
        out.append(f"<path d='M{x + 8},{y} L{x + 1.4 * P},{y}' stroke='{col}' stroke-width='5' stroke-opacity='0.35' "
                   f"stroke-linecap='round'/>")
    lab = [((12, 4), "J1 +"), ((12, 6), "J1 −"), ((8, 4), "C1 +"), ((8, 6), "C1 −"), ((4, 4), "D1 band"),
           ((4, 8), "D1")]
    for (c, r), s in lab:
        x, y = v.xy(c, r)
        text(x, y + (-13 if r in (4,) else 22), s, 10, "middle", "600", MUTED)
    callout(*v.xy(6, 4), v.ox + 5 * P, v.oy - 2.0 * P,
            [("+5 V: tinned wire along row E", "600"), ("plus a short link to the 2nd red wire", "400")])
    callout(*v.xy(6, 6), v.ox + 5 * P, v.oy + 12.6 * P,
            [("GND: tinned wire along row G", "600"), ("links to the 2nd black wire and to D1", "400")])


def main(path):
    out.append(f"<rect width='{W}' height='{H}' fill='{BG}'/>")
    text(40, 46, "5 V input board — build drawing", 22, weight="700")
    text(40, 70, f"Perfboard, 2.54 mm grid, {COLS} × {ROWS} holes (cut to about 40 × 30 mm). "
         "Drawn to scale; hole positions as on the board.", 14, color=MUTED)

    top = View(270, 210, mirror=False)
    text(top.ox + (COLS - 1) * P / 2, 120, "Component side (top)", 16, "middle", "700")
    top_view(top)

    bot = View(890, 210, mirror=True)
    text(bot.ox + (COLS - 1) * P / 2, 120, "Solder side (bottom, flipped)", 16, "middle", "700")
    bottom_view(bot)

    notes = [
        "Seen from the solder side the board is flipped left-to-right: J1 is now on the left, the Pi wires on the right.",
        "Keep row F free of solder: it separates the +5 V and GND wires. Check with a multimeter: no short between J1 + and −.",
        "Use 0.6–0.8 mm tinned copper wire for the bridges; they carry up to 5 A on a Pi 5.",
    ]
    for i, s in enumerate(notes):
        text(40, H - 66 + i * 20, s, 13, color=MUTED)

    svg = [f"<svg xmlns='http://www.w3.org/2000/svg' width='{W}' height='{H}' viewBox='0 0 {W} {H}'>", *out, "</svg>"]
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(svg))
    print(f"wrote {path}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "..", "docs", "img", "input_board.svg"))
