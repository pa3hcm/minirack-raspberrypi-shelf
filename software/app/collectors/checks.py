# SPDX-FileCopyrightText: 2026 Ernest Neijenhuis
# SPDX-License-Identifier: CC-BY-NC-4.0
"""Role-specific checks, each enabled by its own environment variable(s).

Every check returns (data, alerts). `data` feeds its page; `alerts` are short
strings that go on the alerts page and wake the display when they are new.

| Check     | Enabled by           | Page    |
|-----------|----------------------|---------|
| DNS       | DNS_CHECK            | dns     |
| Storage   | RAID_CHECK / DISKS   | storage |
| VPN       | OPENVPN_STATUS / VPN_IFACES | vpn |
| Nextcloud | NEXTCLOUD_URL        | (alerts only) |
"""

from __future__ import annotations

import json
import os
import random
import re
import socket
import struct
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from .host import HostPaths


def parse_pairs(spec: str) -> list[tuple[str, str]]:
    """'a=x,b=y' -> [('a','x'), ('b','y')]; a bare 'x' gets label 'x'."""
    out = []
    for item in spec.split(","):
        item = item.strip()
        if item:
            label, sep, value = item.partition("=")
            out.append((label.strip(), value.strip()) if sep else (item, item))
    return out


# ------------------------------------------------------------------ DNS

def dns_query(server: str, name: str, port: int = 53, timeout: float = 2.0) -> tuple[bool, float, str]:
    """Send one A query. Returns (ok, milliseconds, 'OK'|'NXDOMAIN'|error).

    NOERROR and NXDOMAIN both mean the server answered properly.
    """
    qid = random.randint(0, 0xFFFF)
    qname = b"".join(bytes([len(p)]) + p.encode() for p in name.strip(".").split(".")) + b"\0"
    packet = struct.pack(">HHHHHH", qid, 0x0100, 1, 0, 0, 0) + qname + struct.pack(">HH", 1, 1)
    s = socket.socket(socket.AF_INET6 if ":" in server else socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(timeout)
    t0 = time.monotonic()
    try:
        s.sendto(packet, (server, port))
        while True:
            data, _ = s.recvfrom(512)
            if len(data) >= 12 and struct.unpack(">H", data[:2])[0] == qid:
                break
    except socket.timeout:
        return False, timeout * 1000, "timeout"
    except OSError as e:
        return False, 0.0, e.strerror or type(e).__name__
    finally:
        s.close()
    ms = (time.monotonic() - t0) * 1000
    rcode = data[3] & 0x0F
    names = {0: "OK", 2: "SERVFAIL", 3: "NXDOMAIN", 5: "REFUSED"}
    return rcode in (0, 3), ms, names.get(rcode, f"rcode{rcode}")


@dataclass
class DnsResult:
    server: str
    results: list[tuple[str, bool, float, str]]  # label, ok, ms, text


class DnsCheck:
    page = "dns"

    def __init__(self, server: str, names: list[tuple[str, str]]):
        host, _, port = server.rpartition(":") if server.count(":") == 1 else (server, "", "")
        self.server, self.port = host or server, int(port or 53)
        self.names = names or [("dns", "localhost")]

    @classmethod
    def from_env(cls):
        server = os.environ.get("DNS_CHECK", "").strip()
        if not server:
            return None
        return cls(server, parse_pairs(os.environ.get("DNS_CHECK_NAMES", "example.com")))

    def collect(self):
        results = [(label, *dns_query(self.server, name, self.port)) for label, name in self.names]
        alerts = [f"DNS {label} {text}" for label, ok, _, text in results if not ok]
        return DnsResult(self.server, results), alerts


# ------------------------------------------------------------------ storage

@dataclass
class MdArray:
    name: str
    level: str
    status: str             # e.g. 'UU', 'U_'
    action: str | None      # resync / recovery / check / reshape
    progress: float | None  # percent

    @property
    def degraded(self) -> bool:
        return "_" in self.status


def parse_mdstat(text: str) -> list[MdArray]:
    arrays: list[MdArray] = []
    cur: dict | None = None
    for line in text.splitlines():
        m = re.match(r"^(md\w+)\s*:\s*\w+\s+(?:\([^)]*\)\s+)?(raid\d+|linear)", line)
        if m:
            cur = {"name": m.group(1), "level": m.group(2), "status": "?", "action": None, "progress": None}
            arrays.append(cur)  # type: ignore[arg-type]
            continue
        if cur is None:
            continue
        s = re.search(r"\[([U_]+)\]", line)
        if s:
            cur["status"] = s.group(1)
        a = re.search(r"(resync|recovery|check|reshape)\s*=\s*([\d.]+)%", line)
        if a:
            cur["action"], cur["progress"] = a.group(1), float(a.group(2))
        if not line.strip():
            cur = None
    return [MdArray(**a) for a in arrays]  # type: ignore[arg-type]


@dataclass
class DiskUse:
    label: str
    used: int | None
    total: int | None

    @property
    def pct(self) -> float | None:
        return 100 * self.used / self.total if self.used is not None and self.total else None


@dataclass
class StorageResult:
    arrays: list[MdArray] = field(default_factory=list)
    disks: list[DiskUse] = field(default_factory=list)
    nvme_temps: list[float] = field(default_factory=list)


def disk_use(label: str, path: str) -> DiskUse:
    try:
        v = os.statvfs(path)
        return DiskUse(label, (v.f_blocks - v.f_bfree) * v.f_frsize, v.f_blocks * v.f_frsize)
    except OSError:
        return DiskUse(label, None, None)


class StorageCheck:
    page = "storage"

    def __init__(self, raid: bool, disks: list[tuple[str, str]], alert_pct: float, paths: HostPaths | None = None):
        self.p = paths or HostPaths()
        self.raid, self.disks, self.alert_pct = raid, disks, alert_pct

    @classmethod
    def from_env(cls):
        raid = os.environ.get("RAID_CHECK", "").strip().lower() in ("1", "true", "yes", "on")
        disks = parse_pairs(os.environ.get("DISKS", ""))
        if not raid and not disks:
            return None
        return cls(raid, disks, float(os.environ.get("DISK_ALERT_PCT", "90")))

    def nvme_temps(self) -> list[float]:
        temps = []
        for d in sorted((self.p.sys / "class/hwmon").glob("hwmon*")):
            try:
                if (d / "name").read_text().strip() == "nvme":
                    temps.append(int((d / "temp1_input").read_text()) / 1000)
            except (OSError, ValueError):
                pass
        return temps

    def collect(self):
        res = StorageResult()
        alerts = []
        if self.raid:
            try:
                res.arrays = parse_mdstat((self.p.proc / "mdstat").read_text())
            except OSError:
                alerts.append("RAID mdstat unreadable")
            for a in res.arrays:
                if a.degraded:
                    alerts.append(f"{a.name} degraded [{a.status}]")
                elif a.action in ("recovery", "reshape"):
                    alerts.append(f"{a.name} {a.action}")
        for label, path in self.disks:
            du = disk_use(label, path)
            res.disks.append(du)
            if du.pct is None:
                alerts.append(f"{label} unreadable")
            elif du.pct >= self.alert_pct:
                alerts.append(f"{label} {du.pct:.0f}% full")
        res.nvme_temps = self.nvme_temps()
        return res, alerts


# ------------------------------------------------------------------ VPN

def parse_openvpn_status(text: str) -> list[str] | None:
    """Common names of connected clients; handles status-version 1, 2 and 3.
    Returns None if the text isn't an OpenVPN status file."""
    lines = text.splitlines()
    if any(line.startswith(("CLIENT_LIST", "HEADER")) for line in lines):  # v2 (comma) / v3 (tab)
        out = []
        for line in lines:
            parts = re.split(r"[,\t]", line)
            if parts[0] == "CLIENT_LIST" and len(parts) > 1:
                out.append(parts[1])
        return out
    if not any(line.startswith("OpenVPN CLIENT LIST") for line in lines):
        return None
    out, in_list = [], False
    for line in lines:
        if line.startswith("Common Name,"):
            in_list = True
            continue
        if line.startswith("ROUTING TABLE"):
            break
        if in_list and line.strip():
            out.append(line.split(",")[0])
    return out


@dataclass
class IfaceRate:
    name: str
    up: bool
    rx_bps: float | None = None
    tx_bps: float | None = None


@dataclass
class VpnResult:
    openvpn: bool = False             # configured
    openvpn_up: bool | None = None
    clients: list[str] = field(default_factory=list)
    ifaces: list[IfaceRate] = field(default_factory=list)


class VpnCheck:
    page = "vpn"

    def __init__(self, status_file: str | None, pid_file: str | None, ifaces: list[str],
                 stale_s: int = 900, paths: HostPaths | None = None):
        self.p = paths or HostPaths()
        self.status_file = Path(status_file) if status_file else None
        self.pid_file = Path(pid_file) if pid_file else None
        self.ifaces, self.stale_s = ifaces, stale_s
        self._prev: dict[str, tuple[float, int, int]] = {}

    @classmethod
    def from_env(cls):
        status = os.environ.get("OPENVPN_STATUS", "").strip()
        ifaces = [i.strip() for i in os.environ.get("VPN_IFACES", "").split(",") if i.strip()]
        if not status and not ifaces:
            return None
        return cls(status or None, os.environ.get("OPENVPN_PID", "").strip() or None, ifaces,
                   int(os.environ.get("OPENVPN_STALE_SECONDS", "900")))

    def _openvpn(self, res: VpnResult, alerts: list[str]) -> None:
        res.openvpn = True
        up = True
        if self.pid_file is not None:
            try:
                pid = int(self.pid_file.read_text().strip())
                up = (self.p.proc / str(pid)).exists()
            except (OSError, ValueError):
                up = False
        try:
            st = self.status_file.stat()
            clients = parse_openvpn_status(self.status_file.read_text(errors="replace"))
            if clients is None:
                alerts.append("OpenVPN status unreadable")
            else:
                res.clients = clients
            if time.time() - st.st_mtime > self.stale_s:
                up = False
        except OSError:
            alerts.append("OpenVPN status unreadable")
        res.openvpn_up = up
        if not up:
            alerts.append("OpenVPN DOWN")

    def collect(self):
        res, alerts = VpnResult(), []
        if self.status_file is not None:
            self._openvpn(res, alerts)
        now = time.monotonic()
        for name in self.ifaces:
            base = self.p.sys / "class/net" / name / "statistics"
            try:
                rx = int((base / "rx_bytes").read_text())
                tx = int((base / "tx_bytes").read_text())
            except (OSError, ValueError):
                res.ifaces.append(IfaceRate(name, False))
                alerts.append(f"{name} DOWN")
                continue
            rate = IfaceRate(name, True)
            prev = self._prev.get(name)
            if prev and now > prev[0]:
                dt = now - prev[0]
                rate.rx_bps = max(0, rx - prev[1]) / dt
                rate.tx_bps = max(0, tx - prev[2]) / dt
            self._prev[name] = (now, rx, tx)
            res.ifaces.append(rate)
        return res, alerts


# ------------------------------------------------------------------ Nextcloud

def nextcloud_alerts(status: dict) -> list[str]:
    alerts = []
    if not status.get("installed", True):
        alerts.append("Nextcloud not installed")
    if status.get("maintenance"):
        alerts.append("Nextcloud maintenance")
    if status.get("needsDbUpgrade"):
        alerts.append("Nextcloud needs DB upgrade")
    return alerts


class NextcloudCheck:
    page = None  # alerts only

    def __init__(self, url: str, host_header: str | None = None):
        self.url, self.host_header = url, host_header

    @classmethod
    def from_env(cls):
        url = os.environ.get("NEXTCLOUD_URL", "").strip()
        return cls(url, os.environ.get("NEXTCLOUD_HOST", "").strip() or None) if url else None

    def collect(self):
        req = urllib.request.Request(self.url, headers={"Host": self.host_header} if self.host_header else {})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                status = json.loads(r.read(4096))
        except Exception:  # noqa: BLE001
            return None, ["Nextcloud unreachable"]
        return status, nextcloud_alerts(status)


def enabled_checks() -> list:
    return [c for c in (DnsCheck.from_env(), StorageCheck.from_env(), VpnCheck.from_env(), NextcloudCheck.from_env()) if c]
