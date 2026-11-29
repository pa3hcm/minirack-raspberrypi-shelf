# SPDX-FileCopyrightText: 2026 Ernest Neijenhuis
# SPDX-License-Identifier: CC-BY-NC-4.0
"""Host metrics, read from the host's /proc, /sys and root filesystem.

In the container these are bind-mounted read-only under /host/... (see
docker-compose.yml). Outside a container the same code reads the real paths,
so it also runs directly on a Pi for testing.
"""

from __future__ import annotations

import os
import socket
import time
from dataclasses import dataclass, field
from pathlib import Path


def _first_existing(*paths: str) -> Path:
    for p in paths:
        if Path(p).exists():
            return Path(p)
    return Path(paths[-1])


@dataclass
class HostPaths:
    proc: Path = field(default_factory=lambda: Path(os.environ.get("HOST_PROC") or _first_existing("/host/proc", "/proc")))
    sys: Path = field(default_factory=lambda: Path(os.environ.get("HOST_SYS") or _first_existing("/host/sys", "/sys")))
    root: Path = field(default_factory=lambda: Path(os.environ.get("HOST_ROOT") or _first_existing("/host/root", "/")))
    # filesystem for the DSK line; defaults to the host root. On diskless Alpine
    # the root is a tmpfs, so point this at e.g. /host/root/media/mmcblk0p2.
    disk: Path | None = field(default_factory=lambda: Path(os.environ["DISK_PATH"]) if os.environ.get("DISK_PATH") else None)


@dataclass
class HostStatus:
    hostname: str = "?"
    ip: str | None = None
    model: str | None = None
    os_name: str | None = None
    kernel: str | None = None
    uptime_s: float | None = None
    load: tuple[float, float, float] | None = None
    cpu_pct: float | None = None
    temp_c: float | None = None
    mem_used: int | None = None   # bytes
    mem_total: int | None = None  # bytes
    disk_used: int | None = None  # bytes
    disk_total: int | None = None  # bytes


def _read(path: Path) -> str | None:
    try:
        return path.read_text(errors="replace")
    except OSError:
        return None


def parse_meminfo(text: str) -> tuple[int, int] | None:
    """Return (used, total) in bytes from /proc/meminfo text."""
    vals = {}
    for line in text.splitlines():
        key, _, rest = line.partition(":")
        parts = rest.split()
        if parts:
            try:
                vals[key] = int(parts[0]) * 1024
            except ValueError:
                pass
    total = vals.get("MemTotal")
    avail = vals.get("MemAvailable")
    if total is None or avail is None:
        return None
    return total - avail, total


def parse_os_release(text: str) -> str | None:
    fields = {}
    for line in text.splitlines():
        key, sep, val = line.partition("=")
        if sep:
            fields[key.strip()] = val.strip().strip('"')
    if "PRETTY_NAME" in fields:
        return fields["PRETTY_NAME"]
    if "NAME" in fields:
        return f"{fields['NAME']} {fields.get('VERSION_ID', '')}".strip()
    return None


def parse_cpu_times(stat_text: str) -> tuple[int, int] | None:
    """Return (idle, total) jiffies from the aggregate 'cpu' line of /proc/stat."""
    for line in stat_text.splitlines():
        if line.startswith("cpu "):
            nums = [int(x) for x in line.split()[1:]]
            idle = nums[3] + (nums[4] if len(nums) > 4 else 0)  # idle + iowait
            return idle, sum(nums[:8])
    return None


def short_model(model: str) -> str:
    """'Raspberry Pi 5 Model B Rev 1.0' -> 'Pi 5 Model B 1.0'."""
    m = model.replace("\x00", "").strip()
    m = m.replace("Raspberry Pi", "Pi").replace(" Rev ", " ")
    return m


def primary_ip() -> str | None:
    """IP of the interface that holds the default route (no packet is sent)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


class HostCollector:
    def __init__(self, paths: HostPaths | None = None):
        self.p = paths or HostPaths()
        self._prev_cpu: tuple[int, int] | None = None
        self._static: dict | None = None

    def _static_info(self) -> dict:
        if self._static is None:
            model = _read(self.p.sys / "firmware/devicetree/base/model") or _read(self.p.proc / "device-tree/model")
            osr = _read(self.p.root / "etc/os-release")
            kernel = _read(self.p.proc / "sys/kernel/osrelease")
            self._static = {
                "model": short_model(model) if model else None,
                "os_name": parse_os_release(osr) if osr else None,
                "kernel": kernel.strip() if kernel else None,
            }
        return self._static

    def _hostname(self) -> str:
        name = _read(self.p.root / "etc/hostname")
        if name and name.strip():
            return name.strip()
        return socket.gethostname()

    def collect(self) -> HostStatus:
        st = HostStatus(hostname=self._hostname(), ip=primary_ip(), **self._static_info())

        up = _read(self.p.proc / "uptime")
        if up:
            st.uptime_s = float(up.split()[0])

        la = _read(self.p.proc / "loadavg")
        if la:
            a, b, c = la.split()[:3]
            st.load = (float(a), float(b), float(c))

        stat = _read(self.p.proc / "stat")
        cur = parse_cpu_times(stat) if stat else None
        if cur and self._prev_cpu:
            d_idle = cur[0] - self._prev_cpu[0]
            d_total = cur[1] - self._prev_cpu[1]
            if d_total > 0:
                st.cpu_pct = max(0.0, min(100.0, 100.0 * (1 - d_idle / d_total)))
        self._prev_cpu = cur

        t = _read(self.p.sys / "class/thermal/thermal_zone0/temp")
        if t and t.strip().lstrip("-").isdigit():
            st.temp_c = int(t) / 1000.0

        mi = _read(self.p.proc / "meminfo")
        mem = parse_meminfo(mi) if mi else None
        if mem:
            st.mem_used, st.mem_total = mem

        try:
            vfs = os.statvfs(self.p.disk or self.p.root)
            st.disk_total = vfs.f_blocks * vfs.f_frsize
            st.disk_used = (vfs.f_blocks - vfs.f_bfree) * vfs.f_frsize
        except OSError:
            pass

        return st


if __name__ == "__main__":
    c = HostCollector()
    c.collect()
    time.sleep(0.5)
    print(c.collect())
