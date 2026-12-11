# SPDX-FileCopyrightText: 2026 Ernest Neijenhuis
# SPDX-License-Identifier: CC-BY-NC-4.0
"""Host-side tests (no OLED, GPIO or Docker needed):  python -m pytest tests"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from app.button import LONG, SHORT, PressDetector  # noqa: E402
from app.collectors.checks import (  # noqa: E402
    DiskUse, DnsCheck, DnsResult, IfaceRate, MdArray, StorageCheck, StorageResult, VpnCheck, VpnResult,
    nextcloud_alerts, parse_mdstat, parse_openvpn_status, parse_pairs)
from app.collectors.docker_status import DockerStatus, Problem, classify, summarize  # noqa: E402
from app.collectors.host import HostCollector, HostPaths, HostStatus, parse_cpu_times, parse_meminfo, parse_os_release, short_model  # noqa: E402
from app.main import App, Config, in_hours, parse_hours  # noqa: E402
from app.pages import COLS, PAGES, ROWS, Snapshot, fmt_bytes, fmt_rate, fmt_uptime, render  # noqa: E402


# ------------------------------------------------------------------ docker

def c(name, state, status, labels=None):
    return {"Names": [f"/{name}"], "State": state, "Status": status, "Labels": labels or {}}


@pytest.mark.parametrize("item,kind", [
    (c("a", "running", "Up 3 hours (healthy)"), None),
    (c("a", "running", "Up 3 hours"), None),
    (c("a", "running", "Up 5 minutes (unhealthy)"), "unhealthy"),
    (c("a", "restarting", "Restarting (1) 4 seconds ago"), "restarting"),
    (c("a", "exited", "Exited (0) 2 hours ago"), None),
    (c("a", "exited", "Exited (137) 2 hours ago"), "exited(137)"),
    (c("a", "dead", "Dead"), "dead"),
    (c("a", "created", "Created"), None),
])
def test_classify(item, kind):
    assert classify(item) == kind


def test_summarize_ignores_and_sorts():
    items = [
        c("web", "running", "Up 1 hour"),
        c("zz", "exited", "Exited (1) 1 hour ago"),
        c("db", "running", "Up 1 hour (unhealthy)"),
        c("noisy", "exited", "Exited (2) 1 day ago", {"oled-status.ignore": "true"}),
        c("skipme", "restarting", "Restarting (1)"),
    ]
    running, total, problems = summarize(items, ignore={"skipme"})
    assert (running, total) == (2, 3)
    assert [(p.name, p.kind) for p in problems] == [("db", "unhealthy"), ("zz", "exited(1)")]


# ------------------------------------------------------------------ host

def test_parsers():
    assert parse_meminfo("MemTotal: 1000 kB\nMemFree: 100 kB\nMemAvailable: 400 kB\n") == (600 * 1024, 1000 * 1024)
    assert parse_os_release('NAME="Alpine Linux"\nVERSION_ID=3.22.1\nPRETTY_NAME="Alpine Linux v3.22"\n') == "Alpine Linux v3.22"
    assert parse_cpu_times("cpu  10 0 10 70 10 0 0 0 0 0\ncpu0 1 2 3 4\n") == (80, 100)
    assert short_model("Raspberry Pi 4 Model B Rev 1.5\x00") == "Pi 4 Model B 1.5"


def test_host_collector_fake_tree(tmp_path):
    proc, sys_, root = tmp_path / "proc", tmp_path / "sys", tmp_path / "root"
    for d in (proc / "sys/kernel", sys_ / "class/thermal/thermal_zone0", sys_ / "firmware/devicetree/base", root / "etc"):
        d.mkdir(parents=True)
    (proc / "uptime").write_text("3725.1 100.0\n")
    (proc / "loadavg").write_text("0.50 0.40 0.30 1/200 1234\n")
    (proc / "stat").write_text("cpu  10 0 10 70 10 0 0 0 0 0\n")
    (proc / "meminfo").write_text("MemTotal: 2000 kB\nMemAvailable: 500 kB\n")
    (proc / "sys/kernel/osrelease").write_text("6.12.34-0-rpi\n")
    (sys_ / "class/thermal/thermal_zone0/temp").write_text("48250\n")
    (sys_ / "firmware/devicetree/base/model").write_text("Raspberry Pi 5 Model B Rev 1.0\x00")
    (root / "etc/hostname").write_text("pi-node1\n")
    (root / "etc/os-release").write_text('PRETTY_NAME="Alpine Linux v3.22"\n')
    hc = HostCollector(HostPaths(proc, sys_, root, None))
    st = hc.collect()
    assert st.hostname == "pi-node1" and st.model == "Pi 5 Model B 1.0" and st.os_name == "Alpine Linux v3.22"
    assert st.temp_c == 48.25 and st.load == (0.5, 0.4, 0.3) and st.uptime_s == 3725.1
    assert st.mem_used == 1500 * 1024 and st.cpu_pct is None  # needs two samples
    (proc / "stat").write_text("cpu  20 0 20 140 20 0 0 0 0 0\n")
    assert hc.collect().cpu_pct == pytest.approx(20.0)


# ------------------------------------------------------------------ formatting / pages

def test_formatting():
    assert fmt_uptime(59) == "0m" and fmt_uptime(3725) == "1h02m" and fmt_uptime(2 * 86400 + 3600) == "2d01h"
    assert fmt_bytes(1536 << 20) == "1.5G" and fmt_bytes(500 << 20) == "500M" and fmt_bytes(None) == "?"
    assert fmt_rate(None) == "-" and fmt_rate(512) == "512" and fmt_rate(1.5 * 1024 * 1024) == "1.5M" and fmt_rate(42e3) == "41K"


LONG_CHECKS = {
    "dns": DnsResult("127.0.0.1", [("a-long-label-name", False, 2000, "SERVFAIL")] * 4),
    "storage": StorageResult([MdArray("md127", "raid1", "UUUU_", "recovery", 1.5)],
                             [DiskUse("a-very-long-volume-name", 10, 100)] * 4, [40.0] * 6),
    "vpn": VpnResult(True, True, ["client-with-long-name"] * 5, [IfaceRate("wg0", True, 9e9, 9e9)]),
}


@pytest.mark.parametrize("page", list(PAGES))
def test_pages_fit(page):
    host = HostStatus(hostname="a-very-long-hostname-indeed.example.net", ip="192.168.100.200")
    dk = DockerStatus(True, None, "28.3.2", 1, 9, [Problem(f"container-{i}", "unhealthy") for i in range(5)])
    alerts = [f"alert number {i} with a long text" for i in range(6)]
    for snap in (Snapshot(host, dk, 0.0, LONG_CHECKS, alerts), Snapshot(host, DockerStatus(False, "X"), 0.0)):
        lines = PAGES[page](snap)
        assert len(lines) == ROWS == 8
        assert all(len(line.text) <= COLS for line in lines), [line.text for line in lines]
        assert render(lines).size == (128, 64)


def test_long_lists_say_how_many_are_left_out():
    host = HostStatus(hostname="pi")
    dk = DockerStatus(True, None, "28.3.2", 1, 20, [Problem(f"c{i}", "dead") for i in range(12)])
    lines = [line.text for line in PAGES["docker"](Snapshot(host, dk, 0.0))]
    assert lines[0].startswith("DOCKER") and lines[-1] == "+6 more" and sum("c" in t and "dead" in t for t in lines) == 6
    alerts = [f"alert {i}" for i in range(8)]
    assert [line.text for line in PAGES["alerts"](Snapshot(host, dk, 0.0, {}, alerts))][-1].endswith("alert 7")
    alerts.append("alert 8")
    assert [line.text for line in PAGES["alerts"](Snapshot(host, dk, 0.0, {}, alerts))][-1] == "+2 more"


def test_vpn_clients_leave_room_for_the_interfaces():
    r = VpnResult(True, True, [f"client-{i}" for i in range(30)], [IfaceRate("wg0", True, 1.0, 1.0), IfaceRate("tun0", False)])
    lines = [line.text for line in PAGES["vpn"](Snapshot(HostStatus(), DockerStatus(), 0.0, {"vpn": r}))]
    assert lines[0].startswith("OpenVPN") and lines[-3] == "..." and lines[-2].startswith("wg0") and "tun0 DOWN" in lines[-1]


def test_system_page_bars():
    h = HostStatus(cpu_pct=50.0, mem_used=1, mem_total=4, disk_used=None, disk_total=None)
    lines = [line.text for line in PAGES["system"](Snapshot(h, DockerStatus(), 0.0))]
    assert lines[1] == "█" * 10 + "-" * 11 and lines[4] == "█" * 5 + "-" * 16 and lines[6] == ""


def test_short_hostname_on_host_page():
    lines = PAGES["host"](Snapshot(HostStatus(hostname="pooky.utreg.net"), DockerStatus(), 0.0))
    assert lines[0].text.startswith("pooky ")


# ------------------------------------------------------------------ button / schedule

def test_press_detector():
    d = PressDetector(long_s=1.5)
    assert d.update(True, 0.0) is None and d.update(False, 0.2) == SHORT
    assert d.update(True, 1.0) is None and d.update(True, 2.0) is None
    assert d.update(True, 2.6) == LONG and d.update(True, 3.0) is None
    assert d.update(False, 3.5) is None  # release after long is swallowed


def test_night_hours():
    span = parse_hours("22-7")
    assert in_hours(23, span) and in_hours(3, span) and not in_hours(7, span) and not in_hours(12, span)
    assert in_hours(13, parse_hours("12-14")) and not in_hours(14, parse_hours("12-14"))
    assert parse_hours("") is None


# ------------------------------------------------------------------ app state machine

class FakeHost:
    def collect(self):
        return HostStatus(hostname="pi", ip="10.0.0.2")


class FakeDocker:
    def __init__(self):
        self.status = DockerStatus(True, None, "28", 3, 3, [])

    def collect(self):
        return self.status


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("OLED_DRIVER", "png")
    monkeypatch.setenv("PNG_DIR", str(tmp_path))
    monkeypatch.setenv("BUTTON_GPIO", "")
    monkeypatch.setenv("SCREEN_TIMEOUT", "30")
    monkeypatch.setenv("NIGHT_HOURS", "")
    # The timers start at time.monotonic() (uptime). Pin it far above the test
    # times, so the tests don't depend on how long the machine has been up
    # (a fresh CI runner is often up < 1000 s).
    import app.main as main_mod
    with monkeypatch.context() as m:
        m.setattr(main_mod.time, "monotonic", lambda: 1e6)
        a = App(Config())
    a.host, a.docker = FakeHost(), FakeDocker()
    a.disp.open()
    return a


def test_button_press_is_logged(app, caplog):
    caplog.set_level(logging.INFO, logger="oled-status")
    t = 1000.0
    app.awake_until = t + 30
    app.step(t)
    app.on_button(SHORT, t + 1)
    app.on_button(LONG, t + 2)
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("button:")]
    assert lines == [f"button: short press, next page: {app.pages()[1]}", "button: long press, display always on"]


def test_timeout_button_and_alert(app):
    t = 1000.0
    app.awake_until = t + 30
    app.step(t)
    assert app.disp.on and (Path(app.cfg.png_dir) / "host.png").exists()

    app.step(t + 31)                      # timed out
    assert not app.disp.on

    app.on_button(SHORT, t + 32)          # first press only wakes
    assert app.disp.on and app.page == 0
    app.on_button(SHORT, t + 33)          # second press: next page
    assert app.page == 1

    app.on_button(LONG, t + 34)           # stay-on mode survives the timeout
    app.step(t + 500)
    assert app.disp.on
    app.on_button(LONG, t + 501)
    app.step(t + 600)
    assert not app.disp.on

    app.docker.status = DockerStatus(True, None, "28", 2, 3, [Problem("db", "unhealthy")])
    app.next_poll = 0
    app.step(t + 601)                     # new problem wakes and jumps to the docker page
    assert app.disp.on and app.cfg.pages[app.page] == "docker"

    app.step(t + 700)                     # same problem again: no re-wake after timeout
    app.next_poll = 0
    app.step(t + 701)
    assert not app.disp.on


# ------------------------------------------------------------------ checks

MDSTAT_JON = """Personalities : [raid0] [raid1] [raid4] [raid5] [raid6] [raid10]
md1 : active raid1 nvme1n1p2[1] nvme0n1p2[0]
      1999216640 blocks super 1.2 [2/2] [UU]
      bitmap: 1/4 pages [16KB], 65536KB chunk

unused devices: <none>
"""
MDSTAT_REBUILD = """Personalities : [raid1]
md1 : active raid1 nvme1n1p2[2] nvme0n1p2[0]
      1999216640 blocks super 1.2 [2/1] [U_]
      [==>..................]  recovery = 12.6% (252000000/1999216640) finish=95.1min speed=306000K/sec

md2 : active (auto-read-only) raid1 sda1[0] sdb1[1]
      1000 blocks [2/2] [UU]
        resync=PENDING

unused devices: <none>
"""


def test_parse_mdstat():
    (a,) = parse_mdstat(MDSTAT_JON)
    assert (a.name, a.level, a.status, a.degraded, a.action) == ("md1", "raid1", "UU", False, None)
    a, b = parse_mdstat(MDSTAT_REBUILD)
    assert a.degraded and a.action == "recovery" and a.progress == 12.6
    assert b.name == "md2" and b.status == "UU" and not b.degraded


def test_storage_check(tmp_path):
    (tmp_path / "proc").mkdir()
    (tmp_path / "proc/mdstat").write_text(MDSTAT_REBUILD)
    hw = tmp_path / "sys/class/hwmon/hwmon2"
    hw.mkdir(parents=True)
    (hw / "name").write_text("nvme\n")
    (hw / "temp1_input").write_text("33850\n")
    chk = StorageCheck(True, [("tmp", str(tmp_path)), ("gone", str(tmp_path / "missing"))], 101,
                       HostPaths(tmp_path / "proc", tmp_path / "sys", tmp_path, None))
    res, alerts = chk.collect()
    assert res.nvme_temps == [33.85] and res.disks[0].pct is not None
    assert alerts == ["md1 degraded [U_]", "gone unreadable"]
    chk.alert_pct = 0
    assert "tmp" in " ".join(chk.collect()[1])


OVPN_V1 = """OpenVPN CLIENT LIST
Updated,2026-11-22 13:27:01
Common Name,Real Address,Bytes Received,Bytes Sent,Connected Since
laptop,203.0.113.5:51820,1000,2000,2026-11-22 10:00:00
phone,198.51.100.7:40000,10,20,2026-11-22 11:00:00
ROUTING TABLE
Virtual Address,Common Name,Real Address,Last Ref
192.168.48.130,laptop,203.0.113.5:51820,2026-11-22 13:27:00
GLOBAL STATS
Max bcast/mcast queue length,0
END
"""
OVPN_V1_EMPTY = """OpenVPN CLIENT LIST
Updated,2026-11-22 13:27:01
Common Name,Real Address,Bytes Received,Bytes Sent,Connected Since
ROUTING TABLE
Virtual Address,Common Name,Real Address,Last Ref
GLOBAL STATS
END
"""
OVPN_V2 = """TITLE,OpenVPN 2.6
HEADER,CLIENT_LIST,Common Name,Real Address
CLIENT_LIST,laptop,203.0.113.5:51820,192.168.48.130
END
"""


def test_parse_openvpn_status():
    assert parse_openvpn_status(OVPN_V1) == ["laptop", "phone"]
    assert parse_openvpn_status(OVPN_V1_EMPTY) == []
    assert parse_openvpn_status(OVPN_V2) == ["laptop"]
    assert parse_openvpn_status(OVPN_V2.replace(",", "\t")) == ["laptop"]
    assert parse_openvpn_status("garbage") is None


def test_vpn_check(tmp_path):
    proc, sys_ = tmp_path / "proc", tmp_path / "sys"
    (proc / "4242").mkdir(parents=True)
    stats = sys_ / "class/net/wg0/statistics"
    stats.mkdir(parents=True)
    (stats / "rx_bytes").write_text("1000")
    (stats / "tx_bytes").write_text("500")
    status, pid = tmp_path / "status.log", tmp_path / "openvpn.pid"
    status.write_text(OVPN_V1)
    pid.write_text("4242\n")
    chk = VpnCheck(str(status), str(pid), ["wg0", "tun0"], paths=HostPaths(proc, sys_, tmp_path, None))
    res, alerts = chk.collect()
    assert res.openvpn_up and res.clients == ["laptop", "phone"] and alerts == ["tun0 DOWN"]
    assert res.ifaces[0].up and res.ifaces[0].rx_bps is None  # first sample: no rate yet
    (stats / "rx_bytes").write_text("3000")
    res, _ = chk.collect()
    assert res.ifaces[0].rx_bps > 0
    pid.write_text("99999\n")  # process gone
    res, alerts = chk.collect()
    assert not res.openvpn_up and "OpenVPN DOWN" in alerts


def test_dns_check_against_fake_server():
    import socket
    import struct
    import threading

    srv = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    srv.bind(("127.0.0.1", 0))
    port = srv.getsockname()[1]

    def answer():
        for rcode in (0, 3, 2):
            data, addr = srv.recvfrom(512)
            flags = 0x8180 | rcode
            srv.sendto(data[:2] + struct.pack(">H", flags) + data[4:], addr)

    threading.Thread(target=answer, daemon=True).start()
    chk = DnsCheck(f"127.0.0.1:{port}", [("ok", "a.example"), ("nx", "b.example"), ("bad", "c.example")])
    res, alerts = chk.collect()
    assert [(label, ok, text) for label, ok, _, text in res.results] == [
        ("ok", True, "OK"), ("nx", True, "NXDOMAIN"), ("bad", False, "SERVFAIL")]
    assert alerts == ["DNS bad SERVFAIL"]
    srv.close()
    res, alerts = DnsCheck(f"127.0.0.1:{port}", [("x", "x.example")]).collect()
    assert not res.results[0][1]


def test_nextcloud_and_pairs():
    ok = {"installed": True, "maintenance": False, "needsDbUpgrade": False}
    assert nextcloud_alerts(ok) == []
    assert nextcloud_alerts({**ok, "maintenance": True}) == ["Nextcloud maintenance"]
    assert parse_pairs("local=jon.utreg.net, internet=example.com,x") == [
        ("local", "jon.utreg.net"), ("internet", "example.com"), ("x", "x")]


def test_alerts_page_appears_and_wakes(app):
    class FailingCheck:
        page = None
        fail = False

        def collect(self):
            return None, (["boom"] if self.fail else [])

    chk = FailingCheck()
    app.checks = [chk]
    t = 5000.0
    app.awake_until = t + 30
    app.next_poll = 0
    app.step(t)
    assert "alerts" not in app.pages()
    app.step(t + 100)
    assert not app.disp.on
    chk.fail = True
    app.next_poll = 0
    app.step(t + 101)
    assert app.disp.on and app.page_name() == "alerts" and app.snapshot.alerts == ["boom"]


def test_button_rotation_and_blanking(app):
    """Day: pages rotate every 5 s; a press shows the next page; blank after 2 min."""
    app.cfg.page_s, app.cfg.timeout_s = 5, 120
    t = 20000.0
    app.next_page = t + 5
    app.wake(t)
    app.step(t)
    assert app.page_name() == "host"
    app.step(t + 5)                        # no press: rotates after 5 s
    assert app.page_name() == "docker"
    app.on_button(SHORT, t + 6)            # visible: press = next page, full 5 s on it
    assert app.page_name() == "system" and app.next_page == t + 11
    app.step(t + 6 + 119)
    assert app.disp.on                     # 2 min counts from the last press
    app.step(t + 6 + 121)
    assert not app.disp.on                 # blank
    page = app.page
    app.on_button(SHORT, t + 200)          # blank: press only wakes, same page
    app.step(t + 200)
    assert app.disp.on and app.page == page and app.disp.contrast_level == app.cfg.contrast


def test_button_undims_at_night(app, monkeypatch):
    monkeypatch.setattr(app, "is_night", lambda: True)
    t = 30000.0
    app.wake(t)
    app.next_page = t + 5
    app.step(t)
    assert app.disp.on and app.disp.contrast_level == app.cfg.night_contrast   # dimmed
    app.step(t + 0.5)
    page = app.page
    app.cfg.page_s = 5
    app.next_page = t + 0.6
    app.step(t + 0.6)                      # dimmed, no press: still rotates
    assert app.page == page + 1 and app.disp.contrast_level == app.cfg.night_contrast
    page = app.page
    app.on_button(SHORT, t + 1)            # dimmed: press = full brightness, same page
    app.step(t + 1)
    assert app.page == page and app.disp.contrast_level == app.cfg.contrast
    app.on_button(SHORT, t + 2)            # now visible: press = next page
    assert app.page == page + 1
    app.step(t + 2 + app.cfg.timeout_s + 1)
    assert not app.disp.on and not app.bright
    app.cfg.alert_wake = True
    app.wake(t + 500)                      # e.g. an alert wakes it: dimmed again at night
    app.step(t + 500)
    assert app.disp.contrast_level == app.cfg.night_contrast


# ------------------------------------------------------------------ bitmap + SSD1306 packing (no Pillow)
def test_bitmap_ssd1306_pages_and_paste(tmp_path):
    from app.bitmap import Bitmap

    bm = Bitmap(128, 32)
    px = bm.load()
    px[0, 0] = 1      # page 0, column 0, bit 0
    px[5, 9] = 1      # page 1, column 5, bit 1
    px[127, 31] = 1   # page 3, column 127, bit 7
    pages = bm.ssd1306_pages()
    assert len(pages) == 512
    assert pages[0] == 0x01 and pages[128 + 5] == 0x02 and pages[3 * 128 + 127] == 0x80
    assert sum(1 for b in pages if b) == 3

    out = Bitmap(128, 32)
    out.paste(bm, (1, 1))                  # burn-in shift: the corner pixel falls off
    assert out[1, 1] == 1 and out[6, 10] == 1 and sum(out.px) == 2
    assert bm.rotated180()[127, 31] == 1

    p = tmp_path / "f.png"
    bm.save(p)
    data = p.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n" and b"IHDR" in data and data.endswith(b"IEND\xaeB`\x82")


# ------------------------------------------------------------------ Docker API client (stdlib, no SDK)
def _fake_docker_api(handler_cls_base):
    import json as _json

    class H(handler_cls_base):
        def do_GET(self):  # noqa: N802
            body = {"/version": {"Version": "29.9.3"},
                    "/containers/json?all=1": [
                        {"Names": ["/web"], "State": "running", "Status": "Up 1 hour"},
                        {"Names": ["/db"], "State": "running", "Status": "Up 2 hours (unhealthy)"}],
                    }.get(self.path)
            self.send_response(200 if body is not None else 404)
            self.end_headers()
            if body is not None:
                self.wfile.write(_json.dumps(body).encode())

        def log_message(self, *a):
            pass
    return H


def test_docker_collector_over_tcp():
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    from app.collectors.docker_status import DockerCollector

    srv = HTTPServer(("127.0.0.1", 0), _fake_docker_api(BaseHTTPRequestHandler))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        st = DockerCollector(base_url=f"tcp://127.0.0.1:{srv.server_address[1]}", ignore=set()).collect()
        assert st.ok and st.version == "29.9.3" and (st.running, st.total) == (2, 2)
        assert [(p.name, p.kind) for p in st.problems] == [("db", "unhealthy")]
    finally:
        srv.shutdown()


def test_docker_collector_over_unix_socket(tmp_path):
    import socketserver
    import threading
    from http.server import BaseHTTPRequestHandler

    from app.collectors.docker_status import DockerCollector

    class UnixHTTP(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
        daemon_threads = True

    class Handler(_fake_docker_api(BaseHTTPRequestHandler)):
        def address_string(self):
            return "unix"

    sock = str(tmp_path / "docker.sock")
    srv = UnixHTTP(sock, Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        st = DockerCollector(base_url=f"unix://{sock}", ignore=set()).collect()
        assert st.ok and (st.running, st.total) == (2, 2)
    finally:
        srv.shutdown()
    bad = DockerCollector(base_url="unix:///nonexistent.sock", ignore=set()).collect()
    assert not bad.ok and bad.error


def test_ssd1306_driver_writes(monkeypatch):
    """The stdlib I2C driver: init sequence, 512-byte frame, contrast, rotate 180."""
    from app import display as d
    from app.bitmap import Bitmap

    writes, ioctls = [], []
    monkeypatch.setattr(d.os, "open", lambda path, flags: 7)
    monkeypatch.setattr(d.os, "write", lambda fd, b: writes.append(bytes(b)) or len(b))
    monkeypatch.setattr(d.os, "close", lambda fd: None)
    monkeypatch.setattr(d.fcntl, "ioctl", lambda fd, req, arg: ioctls.append((req, arg)))

    disp = d.Display(128, 64, "ssd1306", 1, 0x3C, 0)
    assert disp.open() and ioctls == [(d.I2C_SLAVE, 0x3C)]
    init = writes[0]
    assert init[0] == 0x00 and init[1] == 0xAE and bytes([0xA8, 63]) in init and bytes([0xA1, 0xC8]) in init
    assert bytes([0xDA, 0x12]) in init                     # COM pins: alternative, for 64 rows
    assert writes[-1] == b"\x00\xaf"                       # display on after clearing
    writes.clear()
    img = Bitmap(128, 64)
    img.load()[0, 0] = 1
    disp.show(img)
    assert writes[0] == bytes([0x00, 0x21, 0, 127, 0x22, 0, 7])
    assert writes[1][0] == 0x40 and len(writes[1]) == 1025 and writes[1][1] == 0x01
    disp.contrast(40)
    assert writes[-1] == bytes([0x00, 0x81, 40])

    writes.clear()
    flipped = d.Display(128, 64, "ssd1306", 1, 0x3C, 2)
    assert flipped.open() and bytes([0xA0, 0xC0]) in writes[0]
    assert not d.Display(128, 64, "ssd1306", 1, 0x3C, 1).open()   # 90 degrees: not supported
