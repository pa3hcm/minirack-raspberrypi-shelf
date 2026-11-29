# SPDX-FileCopyrightText: 2026 Ernest Neijenhuis
# SPDX-License-Identifier: CC-BY-NC-4.0
"""Front-panel push button: GPIO -> GND, internal pull-up, via libgpiod v2.

The GPIO chip is found by label, so the same code works on the Pi 4
(pinctrl-bcm2711) and the Pi 5 (pinctrl-rp1), whatever gpiochip number the
kernel gives it.
"""

from __future__ import annotations

import glob
import logging
import queue
import threading
import time

log = logging.getLogger(__name__)

SHORT, LONG = "short", "long"
CHIP_LABELS = ("pinctrl-rp1", "pinctrl-bcm2711", "pinctrl-bcm2835")
DEBOUNCE_S = 0.03


def find_chip(gpiod) -> str | None:
    for path in sorted(glob.glob("/dev/gpiochip*")):
        try:
            with gpiod.Chip(path) as chip:
                if chip.get_info().label in CHIP_LABELS:
                    return path
        except OSError:
            continue
    return None


class PressDetector:
    """Turns debounced pressed/released levels into SHORT/LONG events.

    LONG fires while the button is still held, as soon as `long_s` passes;
    the release after a LONG is swallowed.
    """

    def __init__(self, long_s: float = 1.5):
        self.long_s = long_s
        self.down_at: float | None = None
        self.long_sent = False

    def update(self, pressed: bool, now: float) -> str | None:
        if pressed and self.down_at is None:
            self.down_at, self.long_sent = now, False
        elif pressed and not self.long_sent and now - self.down_at >= self.long_s:
            self.long_sent = True
            return LONG
        elif not pressed and self.down_at is not None:
            was_long = self.long_sent
            self.down_at = None
            if not was_long:
                return SHORT
        return None


class Button:
    def __init__(self, gpio: int, long_s: float = 1.5):
        self.gpio = gpio
        self.events: queue.Queue[str] = queue.Queue()
        self.detector = PressDetector(long_s)
        self._thread: threading.Thread | None = None

    def start(self) -> bool:
        try:
            import gpiod
        except ImportError:
            log.warning("python gpiod (libgpiod v2) not installed; button disabled")
            return False
        path = find_chip(gpiod)
        if path is None:
            log.warning("no Raspberry Pi GPIO chip found (is /dev/gpiochip* passed in?); button disabled")
            return False
        self._thread = threading.Thread(target=self._run, args=(gpiod, path), daemon=True, name="button")
        self._thread.start()
        log.info("button on GPIO%d (%s)", self.gpio, path)
        return True

    def _run(self, gpiod, path: str) -> None:
        from gpiod.line import Bias, Direction, Edge, Value

        settings = gpiod.LineSettings(direction=Direction.INPUT, bias=Bias.PULL_UP, edge_detection=Edge.BOTH)
        try:
            with gpiod.request_lines(path, consumer="oled-status", config={self.gpio: settings}) as req:
                while True:
                    if req.wait_edge_events(0.05):
                        req.read_edge_events()
                        time.sleep(DEBOUNCE_S)  # let contacts settle, then read the level
                    pressed = req.get_value(self.gpio) == Value.INACTIVE  # pulled up: pressed = low
                    ev = self.detector.update(pressed, time.monotonic())
                    if ev:
                        self.events.put(ev)
        except Exception:  # noqa: BLE001
            log.exception("button thread stopped")

    def poll(self) -> list[str]:
        out = []
        while True:
            try:
                out.append(self.events.get_nowait())
            except queue.Empty:
                return out
