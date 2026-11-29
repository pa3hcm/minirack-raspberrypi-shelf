# SPDX-FileCopyrightText: 2026 Ernest Neijenhuis
# SPDX-License-Identifier: CC-BY-NC-4.0
"""Page layouts for the 128x32 OLED: 4 lines of 21 characters per page."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from PIL import Image

from .collectors.docker_status import DockerStatus
from .collectors.host import HostStatus
from .font import CELL_H, CELL_W, WARN, draw_text

SIZE = (128, 32)
COLS = SIZE[0] // CELL_W  # 21


@dataclass
class Line:
    text: str


@dataclass
class Snapshot:
    host: HostStatus
    docker: DockerStatus
    now: float
    checks: dict[str, Any] = field(default_factory=dict)  # page name -> check data
    alerts: list[str] = field(default_factory=list)       # from checks and host limits


# ---------------------------------------------------------------- formatting

def fmt_bytes(n: int | None) -> str:
    if n is None:
        return "?"
    for unit, div in (("T", 1 << 40), ("G", 1 << 30), ("M", 1 << 20)):
        if n >= div:
            v = n / div
            return f"{v:.1f}{unit}" if v < 100 else f"{v:.0f}{unit}"
    return f"{n >> 10}K"


def fmt_uptime(s: float | None) -> str:
    if s is None:
        return "?"
    s = int(s)
    d, h, m = s // 86400, s % 86400 // 3600, s % 3600 // 60
    if d:
        return f"{d}d{h:02d}h"
    if h:
        return f"{h}h{m:02d}m"
    return f"{m}m"


def fmt_rate(bps: float | None) -> str:
    if bps is None:
        return "-"
    for unit, div in (("M", 1 << 20), ("K", 1 << 10)):
        if bps >= div:
            v = bps / div
            return f"{v:.1f}{unit}" if v < 10 else f"{v:.0f}{unit}"
    return f"{bps:.0f}"


def short_host(name: str) -> str:
    return name.split(".")[0]


def pct(used: int | None, total: int | None) -> str:
    if not used or not total:
        return "?%"
    return f"{100 * used / total:.0f}%"


def fit(text: str, cols: int = COLS) -> str:
    return text if len(text) <= cols else text[: cols - 1] + "~"


def lr(left: str, right: str, cols: int = COLS) -> str:
    """Left text and right-aligned text on one line; left is cut to make room."""
    room = cols - len(right) - 1
    return f"{fit(left, room):<{room}} {right}" if room > 0 else fit(right, cols)


# ---------------------------------------------------------------- pages

def page_host(s: Snapshot) -> list[Line]:
    h = s.host
    clock = time.strftime("%H:%M", time.localtime(s.now))
    return [Line(lr(short_host(h.hostname), clock)), Line(h.ip or "no network"), Line(h.model or ""),
            Line(f"up {fmt_uptime(h.uptime_s)}")]


def page_docker(s: Snapshot) -> list[Line]:
    d = s.docker
    if not d.ok:
        return [Line("DOCKER n/a"), Line(d.error or "")]
    head = f"DOCKER ▶{d.running}/{d.total}"
    if d.problems:
        head = lr(head, f"{WARN}{len(d.problems)}")
    lines = [Line(head)]
    if not d.problems:
        lines.append(Line("all OK" if d.total else "no containers"))
    else:
        shown = d.problems if len(d.problems) <= 3 else d.problems[:2]
        lines += [Line(lr(f"{WARN} {p.name}", p.kind)) for p in shown]
        if len(d.problems) > 3:
            lines.append(Line(f"+{len(d.problems) - 2} more"))
    return lines


def page_system(s: Snapshot) -> list[Line]:
    h = s.host
    temp = f"{h.temp_c:.1f}°C" if h.temp_c is not None else "?°C"
    cpu = f"{h.cpu_pct:.0f}%" if h.cpu_pct is not None else "?%"
    load = " ".join(f"{x:.2f}" for x in h.load) if h.load else "?"
    return [
        Line(lr(f"CPU {cpu:>4}", temp)),
        Line(f"LOAD {load}"),
        Line(lr(f"MEM {fmt_bytes(h.mem_used)}/{fmt_bytes(h.mem_total)}", pct(h.mem_used, h.mem_total))),
        Line(lr(f"DSK {fmt_bytes(h.disk_used)}/{fmt_bytes(h.disk_total)}", pct(h.disk_used, h.disk_total))),
    ]


def page_info(s: Snapshot) -> list[Line]:
    h = s.host
    return [
        Line(h.os_name or "?"),
        Line(f"kernel {h.kernel or '?'}"),
        Line(f"docker {s.docker.version or 'n/a'}"),
        Line(time.strftime("%Y-%m-%d %H:%M", time.localtime(s.now))),
    ]


def page_dns(s: Snapshot) -> list[Line]:
    r = s.checks.get("dns")
    if r is None:
        return [Line("DNS ...")]
    lines = [Line(f"DNS {r.server}")]
    for label, ok, ms, text in r.results[:3]:
        lines.append(Line(lr(label, f"{ms:.0f}ms") if ok else lr(f"{WARN}{label}", text)))
    return lines


def page_storage(s: Snapshot) -> list[Line]:
    r = s.checks.get("storage")
    if r is None:
        return [Line("storage ...")]
    lines = []
    for a in r.arrays:
        if a.degraded and a.action:
            state = f"{WARN}rebuild {a.progress:.0f}%"
        elif a.degraded:
            state = f"{WARN}DEGRADED"
        elif a.action:
            state = f"{a.action} {a.progress:.0f}%"
        else:
            state = "OK"
        lines.append(Line(lr(f"{a.name} [{a.status}]", state)))
    for d in r.disks:
        right = f"{fmt_bytes(d.total - d.used):>6} {d.pct:>3.0f}%" if d.pct is not None else "?"  # free, % used
        lines.append(Line(lr(d.label, right)))
    if r.nvme_temps:
        lines.append(Line("NVMe " + " ".join(f"{t:.0f}°C" for t in r.nvme_temps)))
    return lines


def page_vpn(s: Snapshot) -> list[Line]:
    r = s.checks.get("vpn")
    if r is None:
        return [Line("VPN ...")]
    lines = []
    if r.openvpn:
        if not r.openvpn_up:
            lines.append(Line(f"{WARN} OpenVPN DOWN"))
        else:
            n = len(r.clients)
            lines.append(Line(lr("OpenVPN", f"{n} client{'s' if n != 1 else ''}")))
            if r.clients:
                lines.append(Line(", ".join(r.clients)))
    for i in r.ifaces:
        if i.up:
            lines.append(Line(lr(i.name, f"↓{fmt_rate(i.rx_bps)} ↑{fmt_rate(i.tx_bps)}")))
        else:
            lines.append(Line(f"{WARN} {i.name} DOWN"))
    return lines


def page_alerts(s: Snapshot) -> list[Line]:
    alerts = s.alerts
    if not alerts:
        return [Line("no alerts")]
    shown = alerts if len(alerts) <= 4 else alerts[:3]
    lines = [Line(f"{WARN}{a}") for a in shown]
    if len(alerts) > 4:
        lines.append(Line(f"+{len(alerts) - 3} more"))
    return lines


def _fitted(fn):
    """Every page returns exactly 4 lines, each cut to the display width."""
    def page(s: Snapshot) -> list[Line]:
        return ([Line(fit(line.text)) for line in fn(s)] + [Line("")] * 4)[:4]
    page.__name__ = fn.__name__
    return page


PAGES = {name: _fitted(fn) for name, fn in {
    "host": page_host, "docker": page_docker, "system": page_system, "info": page_info,
    "dns": page_dns, "storage": page_storage, "vpn": page_vpn, "alerts": page_alerts}.items()}
BASE_PAGES = ["host", "docker", "system", "info"]


def render(lines: list[Line]) -> Image.Image:
    """Draw 4 lines into a 1-bit 128x32 image."""
    img = Image.new("1", SIZE, 0)
    for i, line in enumerate(lines[: SIZE[1] // CELL_H]):
        draw_text(img, 0, i * CELL_H, fit(line.text))
    return img
