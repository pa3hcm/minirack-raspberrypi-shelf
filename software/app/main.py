# SPDX-FileCopyrightText: 2026 Ernest Neijenhuis
# SPDX-License-Identifier: CC-BY-NC-4.0
"""oled-status: show Pi and Docker status on a small SSD1306 OLED.

All settings are environment variables (see README.md, "Configuration").
"""

from __future__ import annotations

import logging
import os
import signal
import sys
import time
from dataclasses import dataclass, field

from .button import LONG, SHORT, Button
from .collectors.checks import enabled_checks
from .collectors.docker_status import DockerCollector
from .collectors.host import HostCollector
from .display import Display
from .pages import BASE_PAGES, COLS, PAGES, ROWS, SIZE, Line, Snapshot, render

log = logging.getLogger("oled-status")
TICK = 0.1


def env_int(name: str, default: int) -> int:
    v = os.environ.get(name, "").strip()
    return int(v, 0) if v else default


def env_bool(name: str, default: bool) -> bool:
    v = os.environ.get(name, "").strip().lower()
    return default if not v else v in ("1", "true", "yes", "on")


def parse_hours(spec: str) -> tuple[int, int] | None:
    """'22-7' -> (22, 7); '' -> None."""
    if not spec.strip():
        return None
    a, b = spec.split("-")
    return int(a), int(b)


def in_hours(hour: int, span: tuple[int, int] | None) -> bool:
    if span is None:
        return False
    a, b = span
    return a <= hour < b if a <= b else hour >= a or hour < b


@dataclass
class Config:
    driver: str = field(default_factory=lambda: os.environ.get("OLED_DRIVER", "ssd1306"))
    bus: int = field(default_factory=lambda: env_int("I2C_BUS", 1))
    address: int = field(default_factory=lambda: env_int("I2C_ADDR", 0x3C))
    rotate: int = field(default_factory=lambda: env_int("OLED_ROTATE", 2))  # 0..3, x90 degrees
    pages: list[str] = field(default_factory=lambda: [p.strip() for p in os.environ.get("PAGES", "").split(",") if p.strip()])
    page_s: int = field(default_factory=lambda: env_int("PAGE_SECONDS", 5))
    poll_s: int = field(default_factory=lambda: env_int("POLL_SECONDS", 5))
    timeout_s: int = field(default_factory=lambda: env_int("SCREEN_TIMEOUT", 120))  # 0 = always on
    shift_s: int = field(default_factory=lambda: env_int("SHIFT_SECONDS", 60))
    contrast: int = field(default_factory=lambda: env_int("CONTRAST", 64))
    night_contrast: int = field(default_factory=lambda: env_int("NIGHT_CONTRAST", 1))
    night: tuple[int, int] | None = field(default_factory=lambda: parse_hours(os.environ.get("NIGHT_HOURS", "22-7")))
    alert_wake: bool = field(default_factory=lambda: env_bool("ALERT_WAKE", True))
    button_gpio: int | None = field(default_factory=lambda: env_int("BUTTON_GPIO", 26) if os.environ.get("BUTTON_GPIO", "26").strip() else None)
    long_press_s: float = field(default_factory=lambda: float(os.environ.get("LONG_PRESS_SECONDS", "1.5")))
    png_dir: str = field(default_factory=lambda: os.environ.get("PNG_DIR", "preview"))
    temp_alert: float = field(default_factory=lambda: float(os.environ.get("TEMP_ALERT", "75")))
    disk_alert_pct: float = field(default_factory=lambda: float(os.environ.get("DISK_ALERT_PCT", "90")))

    def __post_init__(self):
        unknown = [p for p in self.pages if p not in PAGES]
        if unknown:
            raise SystemExit(f"unknown page(s) in PAGES: {unknown}; choose from {list(PAGES)}")


class App:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.disp = Display(*SIZE, cfg.driver, cfg.bus, cfg.address, cfg.rotate, cfg.png_dir)
        self.host = HostCollector()
        self.docker = DockerCollector()
        self.checks = enabled_checks()
        if not cfg.pages:  # default: shared pages, then one page per enabled check
            cfg.pages = BASE_PAGES + [c.page for c in self.checks if c.page]
        self.button = Button(cfg.button_gpio, cfg.long_press_s) if cfg.button_gpio is not None else None
        self.page = 0
        self.stay_on = cfg.timeout_s == 0
        self.bright = False  # full contrast at night after a button press, until the display blanks
        self.snapshot: Snapshot | None = None
        self.last_problems: frozenset[str] = frozenset()
        self.last_alerts: frozenset[str] = frozenset()
        self.toast: tuple[str, float] | None = None
        self.last_frame: bytes | None = None
        now = time.monotonic()
        self.awake_until = now + max(cfg.timeout_s, 1)
        self.next_poll = self.next_page = self.next_shift = self.next_reconnect = now

    # -- state changes
    def wake(self, now: float) -> None:
        self.awake_until = now + self.cfg.timeout_s
        self.disp.power(True)

    def awake(self, now: float) -> bool:
        return self.stay_on or now < self.awake_until

    def is_night(self) -> bool:
        return in_hours(time.localtime().tm_hour, self.cfg.night)

    def dimmed(self) -> bool:
        return self.is_night() and not self.bright

    def pages(self) -> list[str]:
        """Configured pages, plus the alerts page while there are alerts."""
        pages = list(self.cfg.pages)
        if self.snapshot and self.snapshot.alerts and "alerts" not in pages:
            pages.append("alerts")
        return pages

    def goto(self, name: str, now: float) -> None:
        pages = self.pages()
        if name in pages:
            self.page = pages.index(name)
            self.next_page = now + self.cfg.page_s

    def host_alerts(self, h) -> list[str]:
        out = []
        if h.temp_c is not None and h.temp_c >= self.cfg.temp_alert:
            out.append(f"CPU {h.temp_c:.0f}°C hot")
        if h.disk_total and h.disk_used is not None and 100 * h.disk_used / h.disk_total >= self.cfg.disk_alert_pct:
            out.append(f"root disk {100 * h.disk_used / h.disk_total:.0f}% full")
        return out

    def on_button(self, ev: str, now: float) -> None:
        if ev == SHORT:
            if not self.disp.on or not self.awake(now) or self.dimmed():
                # blank or dimmed: show the display fully, stay on this page
                self.bright = True
                action = "wake"
            else:
                self.page = (self.page + 1) % len(self.pages())
                action = f"next page: {self.pages()[self.page]}"
            self.next_page = now + self.cfg.page_s  # the shown page gets its full time
            self.wake(now)
        elif ev == LONG:
            self.stay_on = not self.stay_on
            self.toast = ("display: always on" if self.stay_on else "display: auto off", now + 2)
            self.wake(now)
            action = "display always on" if self.stay_on else "display auto off"
        else:
            return
        log.info("button: %s press, %s", ev, action)

    def poll(self, now: float) -> None:
        host = self.host.collect()
        checks, alerts = {}, self.host_alerts(host)
        for c in self.checks:
            try:
                data, check_alerts = c.collect()
            except Exception as e:  # noqa: BLE001 - a broken check must not stop the display
                log.exception("check %s failed", type(c).__name__)
                data, check_alerts = None, [f"{type(c).__name__[:-5]} error: {type(e).__name__}"]
            checks[c.page or type(c).__name__.lower()] = data
            alerts += check_alerts
        self.snapshot = Snapshot(host, self.docker.collect(), time.time(), checks, alerts)
        new_alerts = frozenset(alerts) - self.last_alerts
        self.last_alerts = frozenset(alerts)
        if self.cfg.alert_wake and new_alerts:
            log.info("new alert(s): %s", ", ".join(sorted(new_alerts)))
            self.wake(now)
            self.goto("alerts", now)
        problems = frozenset(f"{p.name}:{p.kind}" for p in self.snapshot.docker.problems)
        if self.cfg.alert_wake and problems - self.last_problems:
            log.info("new docker problem(s): %s", ", ".join(sorted(problems - self.last_problems)))
            self.wake(now)
            self.goto("docker", now)
        self.last_problems = problems

    def frame(self, now: float) -> list[Line]:
        if self.toast and now < self.toast[1]:
            return [Line("")] * (ROWS // 2 - 1) + [Line(self.toast[0][:COLS])]
        self.toast = None
        return PAGES[self.page_name()](self.snapshot)

    def page_name(self) -> str:
        pages = self.pages()
        self.page %= len(pages)
        return pages[self.page]

    # -- main loop
    def step(self, now: float) -> None:
        cfg = self.cfg
        if not self.disp.ready and now >= self.next_reconnect:
            self.next_reconnect = now + 10
            if self.disp.open():
                self.last_frame = None
        if self.button:
            for ev in self.button.poll():
                self.on_button(ev, now)
        if now >= self.next_poll or self.snapshot is None:
            self.next_poll = now + cfg.poll_s
            self.poll(now)
        if now >= self.next_page:
            self.next_page = now + cfg.page_s
            self.page = (self.page + 1) % len(self.pages())
        if now >= self.next_shift:
            self.next_shift = now + cfg.shift_s
            self.disp.next_shift()
            self.last_frame = None

        if not self.disp.ready:
            return
        if not self.awake(now):
            self.disp.power(False)
            self.bright = False
            return
        self.disp.power(True)
        self.disp.contrast(cfg.night_contrast if self.dimmed() else cfg.contrast)

        img = render(self.frame(now))
        key = img.tobytes() + bytes([self.disp.shift_idx])
        if key != self.last_frame:
            self.disp.show(img, name=self.page_name())
            self.last_frame = key

    def run(self) -> None:
        if self.button:
            self.button.start()
        self.disp.open()
        while True:
            self.step(time.monotonic())
            time.sleep(TICK)


def main() -> None:
    logging.basicConfig(stream=sys.stdout, level=os.environ.get("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    app = App(Config())

    def stop(signum, _frame):
        log.info("signal %d, clearing display", signum)
        app.disp.close()
        sys.exit(0)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    log.info("pages %s, every %ds; screen timeout %ss; checks: %s", app.cfg.pages, app.cfg.page_s,
             app.cfg.timeout_s or "off", ", ".join(type(c).__name__ for c in app.checks) or "none")
    app.run()


if __name__ == "__main__":
    main()
