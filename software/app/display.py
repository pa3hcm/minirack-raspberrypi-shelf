# SPDX-FileCopyrightText: 2026 Ernest Neijenhuis
# SPDX-License-Identifier: CC-BY-NC-4.0
"""SSD1306 output (via luma.oled) with burn-in protection, or PNG files for
previews without hardware (OLED_DRIVER=png).
"""

from __future__ import annotations

import logging
from pathlib import Path

from PIL import Image

log = logging.getLogger(__name__)

# Lossless offsets: every glyph cell has an empty right column and bottom row.
SHIFTS = [(0, 0), (1, 0), (1, 1), (0, 1)]


class Display:
    def __init__(self, width: int, height: int, driver: str = "ssd1306", bus: int = 1,
                 address: int = 0x3C, rotate: int = 0, png_dir: str = "preview"):
        self.size = (width, height)
        self.driver = driver
        self.bus, self.address, self.rotate = bus, address, rotate
        self.png_dir = Path(png_dir)
        self.dev = None
        self.on = True
        self.contrast_level: int | None = None
        self.shift_idx = 0
        self.frame = 0

    def open(self) -> bool:
        """Connect to the OLED. Returns False (and logs) if it isn't there yet."""
        if self.driver == "png":
            self.png_dir.mkdir(parents=True, exist_ok=True)
            return True
        try:
            from luma.core.interface.serial import i2c
            from luma.oled.device import ssd1306

            if self.driver != "ssd1306":
                raise ValueError(f"unknown OLED_DRIVER {self.driver!r} (use ssd1306 or png)")
            serial = i2c(port=self.bus, address=self.address)
            self.dev = ssd1306(serial, width=self.size[0], height=self.size[1], rotate=self.rotate)
            self.on = True
            self.contrast_level = None
            log.info("OLED %s %dx%d on i2c-%d @0x%02X", self.driver, *self.size, self.bus, self.address)
            return True
        except Exception as e:  # noqa: BLE001
            log.warning("OLED not available on i2c-%d @0x%02X: %s", self.bus, self.address, e)
            self.dev = None
            return False

    @property
    def ready(self) -> bool:
        return self.driver == "png" or self.dev is not None

    def next_shift(self) -> None:
        self.shift_idx = (self.shift_idx + 1) % len(SHIFTS)

    def contrast(self, level: int) -> None:
        if level != self.contrast_level and self.dev is not None:
            self.dev.contrast(level)
        self.contrast_level = level

    def power(self, on: bool) -> None:
        if on == self.on:
            return
        self.on = on
        if self.dev is not None:
            self.dev.show() if on else self.dev.hide()

    def show(self, img: Image.Image, name: str = "frame") -> None:
        dx, dy = SHIFTS[self.shift_idx]
        out = Image.new("1", self.size, 0)
        out.paste(img, (dx, dy))
        if self.driver == "png":
            out.save(self.png_dir / f"{name}.png")
            return
        try:
            self.dev.display(out)
        except OSError as e:  # I2C glitch / unplugged: reconnect next tick
            log.warning("OLED write failed: %s", e)
            self.dev = None

    def close(self) -> None:
        if self.dev is not None:
            try:
                self.dev.clear()
                self.dev.hide()
            except OSError:
                pass
