#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Ernest Neijenhuis
# SPDX-License-Identifier: CC-BY-NC-4.0
"""
Wiring diagram for minirack-raspberrypi-shelf -> ../docs/img/wiring.svg

Pictorial schematic: the Pi's 40-pin GPIO header with its real pin order (pin 1
top left, odd pins left, even pins right), the front-panel OLED and buttons on
the left, and the 5 V input board on the right. Every wire is colour-coded per
net. Crossing wires get a white halo and no dot; connections have a dot.

Usage: python3 wiring.py [output.svg]
Standard library only. Pin numbers here must match software/docker-compose.yml
(BUTTON_GPIO) and the README.
"""
import os
import sys

W, H = 1600, 1000
NET = {  # net: (colour, legend)
    "5V": ("#d62728", "+5 V from the rack PSU (pins 2, 4)"),
    "GND": ("#222222", "GND (pins 6, 14 power; 9 OLED; 39 black button; J2)"),
    "3V3": ("#f28e00", "+3.3 V from the Pi (pin 1), OLED supply"),
    "SDA": ("#1f6fd1", "I2C SDA, GPIO2 (pin 3)"),
    "SCL": ("#b8a000", "I2C SCL, GPIO3 (pin 5)"),
    "BTN": ("#8e44ad", "black button (display), GPIO26 (pin 37), internal pull-up"),
    "RUN": ("#8b1a1a", "red button: Pi 4 RUN (J2) / Pi 5 power button (J2)"),
}
BG = "#ffffff"
INK = "#1d231f"
MUTED = "#5d6860"
FONT = "font-family='IBM Plex Sans, Helvetica, Arial, sans-serif'"
MONO = "font-family='IBM Plex Mono, Menlo, Consolas, monospace'"

wires, dots, parts, labels = [], [], [], []

PIN_NAMES = {
    1: "3V3", 2: "5V", 3: "GPIO2 SDA", 4: "5V", 5: "GPIO3 SCL", 6: "GND", 7: "GPIO4", 8: "GPIO14 TXD",
    9: "GND", 10: "GPIO15 RXD", 11: "GPIO17", 12: "GPIO18", 13: "GPIO27", 14: "GND", 15: "GPIO22",
    16: "GPIO23", 17: "3V3", 18: "GPIO24", 19: "GPIO10", 20: "GND", 21: "GPIO9", 22: "GPIO25",
    23: "GPIO11", 24: "GPIO8", 25: "GND", 26: "GPIO7", 27: "ID_SD", 28: "ID_SC", 29: "GPIO5", 30: "GND",
    31: "GPIO6", 32: "GPIO12", 33: "GPIO13", 34: "GND", 35: "GPIO19", 36: "GPIO16", 37: "GPIO26",
    38: "GPIO20", 39: "GND", 40: "GPIO21",
}
USED = {1: "3V3", 2: "5V", 3: "SDA", 4: "5V", 5: "SCL", 6: "GND", 9: "GND", 14: "GND", 37: "BTN", 39: "GND"}

# GPIO header geometry
HX = 760                 # centre line
HX0, HX1 = HX - 150, HX + 150
PITCH = 24
HY = 176                 # y of pin 1/2


def pin_y(n):
    return HY + (n - 1) // 2 * PITCH


def text(x, y, s, size=13, anchor="start", weight="400", color=INK, mono=False, layer=None):
    (layer if layer is not None else labels).append(
        f"<text x='{x}' y='{y}' font-size='{size}' text-anchor='{anchor}' font-weight='{weight}' "
        f"fill='{color}' {MONO if mono else FONT}>{s}</text>")


def wire(net, *pts):
    col = NET[net][0]
    d = "M" + " L".join(f"{x},{y}" for x, y in pts)
    wires.append(f"<path d='{d}' fill='none' stroke='{BG}' stroke-width='9' stroke-linejoin='round'/>"
                 f"<path d='{d}' fill='none' stroke='{col}' stroke-width='3.2' stroke-linejoin='round' "
                 f"stroke-linecap='round'/>")


def dot(net, x, y):
    dots.append(f"<circle cx='{x}' cy='{y}' r='5' fill='{NET[net][0]}' stroke='{BG}' stroke-width='1.5'/>")


def box(x0, y0, x1, y1, fill, stroke="#444", r=6, sw=1.5, dash=None):
    d = f" stroke-dasharray='{dash}'" if dash else ""
    parts.append(f"<rect x='{x0}' y='{y0}' width='{x1-x0}' height='{y1-y0}' rx='{r}' fill='{fill}' "
                 f"stroke='{stroke}' stroke-width='{sw}'{d}/>")


def pad(x, y, label, side):
    """Pin pad on a module edge; side = which edge the wire leaves from ('l' or 'r')."""
    parts.append(f"<circle cx='{x}' cy='{y}' r='4.5' fill='#d9b44a' stroke='#7a5d12' stroke-width='1'/>")
    if side == "r":
        text(x - 10, y + 4.5, label, 12, "end", mono=True, color="#f4f4f4", layer=parts)
    else:
        text(x + 10, y + 4.5, label, 12, mono=True, color="#f4f4f4", layer=parts)


# ---------------------------------------------------------------- GPIO header
def draw_header():
    box(HX0, HY - 34, HX1, pin_y(39) + 26, "#1f5131", "#0f2a19", r=8)
    text(HX, HY - 52, "Raspberry Pi 4 / 5 — 40-pin GPIO header", 15, "middle", "600", layer=parts)
    box(HX - 26, HY - 16, HX + 26, pin_y(39) + 14, "#111", "#000", r=3, sw=1)
    for n in range(1, 41):
        y = pin_y(n)
        odd = n % 2 == 1
        x = HX - 12 if odd else HX + 12
        net = USED.get(n)
        fill = NET[net][0] if net else "#8a8a8a"
        ring = "#ffffff" if net else "#d9b44a"
        shape = (f"<rect x='{x-5}' y='{y-5}' width='10' height='10' fill='{fill}' stroke='{ring}' stroke-width='1.5'/>"
                 if n == 1 else
                 f"<circle cx='{x}' cy='{y}' r='5' fill='{fill}' stroke='{ring}' stroke-width='1.5'/>")
        parts.append(shape)
        col = "#ffffff" if net else "#9bb3a3"
        wt = "600" if net else "400"
        num_x, name_x = (HX - 34, HX - 58) if odd else (HX + 34, HX + 58)
        text(num_x, y + 4, str(n), 11, "end" if odd else "start", wt, col, mono=True, layer=parts)
        text(name_x, y + 4, PIN_NAMES[n], 11, "end" if odd else "start", wt, col, mono=True, layer=parts)
    text(HX, pin_y(39) + 46, "top view · pin 1 = square pad, at the end away from the USB/Ethernet ports", 12,
         "middle", color=MUTED)
    text(HX, pin_y(39) + 62, "odd pins: inner row · even pins: outer row (board edge)", 12, "middle", color=MUTED)


def to_header(net, n, *via):
    """Wire from `via` points into header pin n (from its own side), dot at the header edge."""
    y = pin_y(n)
    edge = HX0 if n % 2 else HX1
    wire(net, *via, (edge, y))
    dot(net, edge, y)


# ---------------------------------------------------------------- front panel: OLED + button
def draw_front():
    box(60, 110, 76, 960, "#e8dcc4", "#b9a57c", r=2, sw=1)
    text(52, 535, "front panel", 13, "middle", color=MUTED, layer=parts)
    parts[-1] = parts[-1].replace("<text ", "<text transform='rotate(-90 52 535)' ")

    # OLED module (0.96" 128x64; drawn with its pins on the right edge, common order GND VCC SCL SDA)
    ox0, oy0, ox1, oy1 = 96, 150, 330, 300
    box(ox0, oy0, ox1, oy1, "#1d3a6e", "#0c1d3a")
    box(ox0 + 16, oy0 + 52, ox0 + 166, oy0 + 92, "#05070a", "#333", r=2, sw=1)
    text(ox0 + 91, oy0 + 77, "128x64", 13, "middle", color="#6fd0ff", mono=True, layer=parts)
    text(ox0 + 14, oy0 + 24, "OLED 0.96\" SSD1306 I2C", 13, weight="600", color="#ffffff", layer=parts)
    text(ox0 + 14, oy0 + 40, "address 0x3C", 11, color="#c8d6ee", layer=parts)
    text(ox0 + 14, oy1 - 16, "pin order varies: check the silkscreen", 11, color="#c8d6ee", layer=parts)
    oled = {"GND": oy0 + 30, "VCC": oy0 + 60, "SCL": oy0 + 90, "SDA": oy0 + 120}
    for name, y in oled.items():
        pad(ox1 - 12, y, name, "r")
    # routes, each with its own bend column
    to_header("3V3", 1, (ox1 - 12, oled["VCC"]), (470, oled["VCC"]), (470, pin_y(1)))
    to_header("SDA", 3, (ox1 - 12, oled["SDA"]), (500, oled["SDA"]), (500, pin_y(3)))
    to_header("SCL", 5, (ox1 - 12, oled["SCL"]), (530, oled["SCL"]), (530, pin_y(5)))
    to_header("GND", 9, (ox1 - 12, oled["GND"]), (440, oled["GND"]), (440, pin_y(9)))
    text(400, oy1 + 30, "1×5 Dupont housing on pins 1–9 (pin 7 empty)", 12, "middle", color=MUTED)

    # push button
    bx0, by0, bx1, by1 = 96, 690, 330, 790
    box(bx0, by0, bx1, by1, "#3a3a3a", "#111")
    parts.append(f"<circle cx='{bx0 + 50}' cy='{by0 + 50}' r='26' fill='#151515' stroke='#9a9a9a' stroke-width='2'/>")
    text(bx0 + 92, by0 + 26, "black button", 13, weight="600", color="#fff", layer=parts)
    text(bx0 + 92, by0 + 42, "MT250 black · display", 11, color="#ddd", layer=parts)
    b = {"1": by0 + 64, "2": by0 + 86}
    for name, y in b.items():
        pad(bx1 - 12, y, name, "r")
    to_header("BTN", 37, (bx1 - 12, b["1"]), (500, b["1"]), (500, pin_y(37)))
    to_header("GND", 39, (bx1 - 12, b["2"]), (530, b["2"]), (530, pin_y(39)))
    text(400, by1 + 26, "1×2 Dupont housing on pins 37 + 39", 12, "middle", color=MUTED)


# ---------------------------------------------------------------- 5 V input board
def draw_power():
    px0, py0, px1, py1 = 1010, 130, 1380, 440
    box(px0, py0, px1, py1, "#e9d8a6", "#9b844a", r=4)
    # perfboard hole grid
    for gx in range(px0 + 12, px1 - 6, 16):
        for gy in range(py0 + 12, py1 - 6, 16):
            parts.append(f"<circle cx='{gx}' cy='{gy}' r='1.6' fill='#b59f62'/>")
    text(px0 + 12, py0 - 12, "5 V input board (perfboard)", 15, weight="600", layer=parts)

    rail5, railg = 262, 400
    out = {2: pin_y(2), 4: pin_y(4), 6: pin_y(6), 14: pin_y(14)}
    # output pads on the left edge, 1:1 with the header rows
    for n, y in out.items():
        parts.append(f"<circle cx='{px0 + 14}' cy='{y}' r='4.5' fill='#d9b44a' stroke='#7a5d12' stroke-width='1'/>")
    # 5 V: pads 2, 4 joined, down to the rail
    wire("5V", (px0 + 14, out[2]), (px0 + 60, out[2]), (px0 + 60, rail5))
    wire("5V", (px0 + 14, out[4]), (px0 + 60, out[4]))
    dot("5V", px0 + 60, out[4])
    wire("5V", (px0 + 60, rail5), (px1 - 40, rail5))
    # GND: pads 6, 14 joined, down to the rail
    wire("GND", (px0 + 14, out[6]), (px0 + 40, out[6]), (px0 + 40, railg))
    wire("GND", (px0 + 14, out[14]), (px0 + 40, out[14]))
    dot("GND", px0 + 40, out[14])
    wire("GND", (px0 + 40, railg), (px1 - 40, railg))

    # C1 bulk capacitor
    cx = 1100
    wire("5V", (cx, rail5), (cx, 296))
    wire("GND", (cx, 326), (cx, railg))
    dot("5V", cx, rail5)
    dot("GND", cx, railg)
    parts.append(f"<rect x='{cx-22}' y='296' width='44' height='30' rx='4' fill='#2b4c8c' stroke='#14284d' stroke-width='1.3'/>")
    text(cx, 315, "+", 14, "middle", "700", "#fff", layer=parts)
    text(cx + 30, 307, "C1", 12, weight="600")
    text(cx + 30, 322, "1000 µF 10 V", 11)

    # D1 TVS
    dx = 1240
    wire("5V", (dx, rail5), (dx, 298))
    wire("GND", (dx, 326), (dx, railg))
    dot("5V", dx, rail5)
    dot("GND", dx, railg)
    parts.append(f"<polygon points='{dx-12},{326} {dx+12},{326} {dx},{304}' fill='#333'/>")
    parts.append(f"<path d='M{dx-12},298 L{dx+12},298 M{dx-12},298 L{dx-16},293 M{dx+12},298 L{dx+16},303' "
                 f"stroke='#333' stroke-width='2.5' fill='none'/>")
    text(dx + 22, 307, "D1 TVS", 12, weight="600")
    text(dx + 22, 322, "P6KE6.8A", 11)
    text(dx + 22, 337, "band → +5 V", 11, color=MUTED)

    # J1 pluggable header on the right edge (Phoenix 1759017 + 1757019 plug)
    jx = px1 - 26
    box(jx - 16, rail5 - 26, jx + 16, railg + 26, "#2f8f4e", "#155e2c", r=3)
    for y, net, lab in ((rail5, "5V", "+5V"), (railg, "GND", "GND")):
        parts.append(f"<circle cx='{jx}' cy='{y}' r='9' fill='#c9c9c9' stroke='#555' stroke-width='1.5'/>")
        parts.append(f"<path d='M{jx-6},{y} L{jx+6},{y}' stroke='#555' stroke-width='2'/>")
        wire(net, (px1 - 40, y), (jx - 9, y))
    text(px1, py1 + 22, "J1  Phoenix 1759017 header + 1757019 plug, 5.08 mm", 12, "end", "600")

    # incoming supply
    for y, net, lab in ((rail5, "5V", "+5 V"), (railg, "GND", "0 V")):
        wire(net, (jx + 9, y), (1530, y))
        text(1534, y + 4, lab, 13, weight="600", color=NET[net][0])
    box(1430, 150, 1444, 470, "#e8dcc4", "#b9a57c", r=2, sw=1)
    text(1437, 140, "rear panel", 12, "middle", color=MUTED)
    text(1500, 300, "from the", 12, "middle", color=MUTED)
    text(1500, 316, "rack 5 V PSU", 12, "middle", color=MUTED)
    text(1500, 332, "0.75 mm²", 12, "middle", color=MUTED)

    # header cable
    for n, y in out.items():
        net = USED[n]
        wire(net, (HX1, y), (px0 + 14, y))
    text(px0, py1 + 48, "To the Pi: 1×7 Dupont housing on pins 2–14", 12, color=MUTED)
    text(px0, py1 + 64, "(8, 10, 12 empty), 22 AWG, pins 2+4 and 6+14 doubled for current", 12, color=MUTED)


def draw_reset():
    """Red button to the Pi's J2 header (not on the 40-pin header)."""
    bx0, by0, bx1, by1 = 96, 850, 330, 950
    box(bx0, by0, bx1, by1, "#3a3a3a", "#111")
    parts.append(f"<circle cx='{bx0 + 50}' cy='{by0 + 50}' r='26' fill='#c0392b' stroke='#7b1e15' stroke-width='2'/>")
    text(bx0 + 92, by0 + 26, "red button", 13, weight="600", color="#fff", layer=parts)
    text(bx0 + 92, by0 + 42, "TC-MT250ART · reset", 11, color="#ddd", layer=parts)
    b = {"1": by0 + 64, "2": by0 + 86}
    for name, y in b.items():
        pad(bx1 - 12, y, name, "r")
    # J2 on the Pi board
    jx0, jy0, jx1, jy1 = 610, 820, 910, 950
    box(jx0, jy0, jx1, jy1, "#1f5131", "#0f2a19", r=8)
    text(jx0 + 14, jy0 + 22, "J2 on the Pi board (not the GPIO header)", 13, weight="600", color="#fff", layer=parts)
    pads = {"RUN": jy0 + 50, "GND": jy0 + 74, "GLOBAL_EN": jy0 + 98}
    for name, y in pads.items():
        parts.append(f"<circle cx='{jx0 + 24}' cy='{y}' r='5' fill='{'#8a8a8a' if name == 'GLOBAL_EN' else '#d9b44a'}' "
                     f"stroke='#d9b44a' stroke-width='1.5'/>")
        text(jx0 + 38, y + 4, name, 11, weight="600",
             color="#ffffff" if name != "GLOBAL_EN" else "#9bb3a3", mono=True, layer=parts)
    text(jx0 + 170, jy0 + 54, "Pi 4: J2, 3 pins below", 11, color="#c8e0cf", layer=parts)
    text(jx0 + 170, jy0 + 70, "the Raspberry Pi logo.", 11, color="#c8e0cf", layer=parts)
    text(jx0 + 170, jy0 + 90, "Pi 5: J2 = 2 pads next to", 11, color="#c8e0cf", layer=parts)
    text(jx0 + 170, jy0 + 106, "USB-C (power button).", 11, color="#c8e0cf", layer=parts)
    text(jx0 + 170, jy0 + 122, "GLOBAL_EN: leave free.", 11, color="#c8e0cf", layer=parts)
    wire("RUN", (bx1 - 12, b["1"]), (470, b["1"]), (470, pads["RUN"]), (jx0, pads["RUN"]))
    dot("RUN", jx0, pads["RUN"])
    wire("GND", (bx1 - 12, b["2"]), (500, b["2"]), (500, pads["GND"]), (jx0, pads["GND"]))
    dot("GND", jx0, pads["GND"])
    text(400, by1 + 24, "Pi 4: reset (RUN to GND) · Pi 5: short press = power on / clean shutdown, hold = hard off",
         12, "middle", color=MUTED)


def draw_legend():
    lx, ly = 1010, 560
    text(lx, ly, "Nets", 14, weight="600")
    for i, (net, (col, lab)) in enumerate(NET.items()):
        y = ly + 24 + i * 24
        labels.append(f"<line x1='{lx}' y1='{y-4}' x2='{lx+34}' y2='{y-4}' stroke='{col}' stroke-width='4' stroke-linecap='round'/>")
        text(lx + 46, y, lab, 13)
    notes = [
        "No fuse on the board; the rack PSU's own current limit protects the wiring.",
        "Reversed supply: D1 conducts and shorts the PSU until it is corrected.",
        "Never connect USB-C power at the same time as the GPIO supply.",
    ]
    for i, n in enumerate(notes):
        text(lx, ly + 200 + i * 20, n, 12, color=MUTED)


def main(path):
    draw_header()
    draw_front()
    draw_power()
    draw_reset()
    draw_legend()
    svg = [f"<svg xmlns='http://www.w3.org/2000/svg' width='{W}' height='{H}' viewBox='0 0 {W} {H}'>",
           f"<rect width='{W}' height='{H}' fill='{BG}'/>",
           f"<text x='40' y='52' font-size='22' font-weight='700' fill='{INK}' {FONT}>"
           "minirack-raspberrypi-shelf — wiring</text>",
           f"<text x='40' y='76' font-size='14' fill='{MUTED}' {FONT}>"
           "Pi powered through the GPIO header from the rack 5 V PSU · OLED and buttons on the front panel</text>",
           *parts, *wires, *dots, *labels, "</svg>"]
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(svg))
    print(f"wrote {path}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "..", "docs", "img", "wiring.svg"))
