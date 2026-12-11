# SPDX-FileCopyrightText: 2026 Ernest Neijenhuis
# SPDX-License-Identifier: CC-BY-NC-4.0
"""Render every page (128x64) with sample data into one contact
sheet (white-on-black, scaled up), for checking layouts without hardware.

    python tools/preview.py [out.png]
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.collectors.checks import DiskUse, DnsResult, IfaceRate, MdArray, StorageResult, VpnResult  # noqa: E402
from app.collectors.docker_status import DockerStatus, Problem  # noqa: E402
from app.collectors.host import HostStatus  # noqa: E402
from app.pages import PAGES, SIZE, Snapshot, render  # noqa: E402

G = 1 << 30
HOST = HostStatus(
    hostname="pi-node1.example.net", ip="192.168.42.123", model="Pi 5 Model B 1.0", os_name="Alpine Linux v3.22",
    kernel="6.12.34-0-rpi", uptime_s=12 * 86400 + 4 * 3600 + 120, load=(0.12, 0.30, 0.25), cpu_pct=7.4,
    temp_c=52.3, mem_used=int(1.2 * G), mem_total=int(7.8 * G), disk_used=12 * G, disk_total=29 * G)
NOW = 1795342800.0  # fixed clock so previews are stable
CASES = {
    "healthy": DockerStatus(True, None, "28.3.2", 12, 12, []),
    "problems": DockerStatus(True, None, "28.3.2", 11, 13, [
        Problem("nginx-proxy", "unhealthy"), Problem("grafana", "restarting")]),
    "many": DockerStatus(True, None, "28.3.2", 9, 14, [
        Problem("nginx-proxy", "unhealthy"), Problem("grafana", "restarting"),
        Problem("backup-job", "exited(1)"), Problem("mqtt", "dead")]),
    "no docker": DockerStatus(False, "ConnectionError"),
}
T = 1 << 40
CHECKS = {
    "": {
        "dns": DnsResult("127.0.0.1", [("local", True, 1.2, "OK"), ("internet", True, 18.4, "OK")]),
        "storage": StorageResult([MdArray("md1", "raid1", "UU", None, None)],
                                 [DiskUse("nextcloud", int(0.4 * T), int(0.49 * T)), DiskUse("shares", 81 * G, 98 * G)],
                                 [33.9, 32.9]),
        "vpn": VpnResult(True, True, ["laptop", "phone"], [IfaceRate("wg0", True, 1.3e6, 42e3), IfaceRate("tun0", True, 0.0, 0.0)]),
    },
    "failing": {
        "dns": DnsResult("127.0.0.1", [("local", True, 1.0, "OK"), ("internet", False, 2000, "SERVFAIL")]),
        "storage": StorageResult([MdArray("md1", "raid1", "U_", "recovery", 12.5)],
                                 [DiskUse("nextcloud", int(0.46 * T), int(0.49 * T)), DiskUse("shares", 81 * G, 98 * G)], [61.0, 58.0]),
        "vpn": VpnResult(True, False, [], [IfaceRate("wg0", True, 0.0, 120.0), IfaceRate("tun0", False)]),
    },
}
ALERTS = ["md1 degraded [U_]", "nextcloud 94% full", "DNS internet SERVFAIL", "OpenVPN DOWN", "tun0 DOWN"]
SCALE, PAD = 4, 12


def frames():
    for page in PAGES:
        if page == "docker":
            cases = {k: (v, {}, []) for k, v in CASES.items()}
        elif page in ("dns", "storage", "vpn"):
            cases = {k: (CASES["healthy"], v, []) for k, v in CHECKS.items()}
        elif page == "alerts":
            cases = {"": (CASES["healthy"], {}, ALERTS[:2]), "many": (CASES["healthy"], {}, ALERTS)}
        else:
            cases = {"": (CASES["healthy"], {}, [])}
        for case, (dk, checks, alerts) in cases.items():
            img = render(PAGES[page](Snapshot(HOST, dk, NOW, checks, alerts)))
            yield f"{page} {case}".strip(), img


def main(out: str) -> None:
    items = list(frames())
    cell_w, cell_h = SIZE[0] * SCALE + 2 * PAD, SIZE[1] * SCALE + 2 * PAD + 14
    per_row = 2
    rows = (len(items) + per_row - 1) // per_row
    sheet = Image.new("RGB", (cell_w * per_row, cell_h * rows), (40, 40, 44))
    d = ImageDraw.Draw(sheet)
    for i, (label, img) in enumerate(items):
        x, y = i % per_row * cell_w + PAD, i // per_row * cell_h + PAD
        d.text((x, y), label, fill=(200, 200, 200))
        # the app's 1-bit Bitmap -> Pillow (this dev tool still uses Pillow; the app doesn't)
        lit = Image.frombytes("L", img.size, bytes(255 if v else 0 for v in img.px))  # lit pixels white
        big = lit.resize((img.width * SCALE, img.height * SCALE), Image.NEAREST).convert("RGB")
        d.rectangle([x - 2, y + 12, x + big.width + 1, y + 14 + big.height + 1], outline=(90, 90, 100))
        sheet.paste(big, (x, y + 14))
    sheet.save(out)
    print(f"wrote {out} ({len(items)} frames)")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "preview.png")
