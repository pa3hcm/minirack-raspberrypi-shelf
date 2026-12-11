# SPDX-FileCopyrightText: 2026 Ernest Neijenhuis
# SPDX-License-Identifier: CC-BY-NC-4.0
"""SSD1306 output with burn-in protection, or PNG files for previews without
hardware (OLED_DRIVER=png).

The SSD1306 is driven directly over /dev/i2c-N (stdlib only: no luma.oled,
no smbus), which keeps the container small.
"""

from __future__ import annotations

import fcntl
import logging
import os
from pathlib import Path

from .bitmap import Bitmap

log = logging.getLogger(__name__)

# Lossless offsets: every glyph cell has an empty right column and bottom row.
SHIFTS = [(0, 0), (1, 0), (1, 1), (0, 1)]

I2C_SLAVE = 0x0703


class SSD1306:
    """Minimal SSD1306 driver over Linux i2c-dev (horizontal addressing)."""

    def __init__(self, bus: int, address: int, width: int, height: int, flip: bool = False):
        self.width, self.height = width, height
        self.fd = os.open(f"/dev/i2c-{bus}", os.O_RDWR)
        try:
            fcntl.ioctl(self.fd, I2C_SLAVE, address)
            seg, com = (0xA0, 0xC0) if flip else (0xA1, 0xC8)   # flip = rotate 180 degrees
            self.command(
                0xAE,                          # display off
                0xD5, 0x80,                    # clock
                0xA8, height - 1,              # multiplex
                0xD3, 0x00,                    # display offset
                0x40,                          # start line 0
                0x8D, 0x14,                    # charge pump on
                0x20, 0x00,                    # horizontal addressing
                seg, com,
                0xDA, 0x02 if height == 32 else 0x12,   # COM pins
                0x81, 0xCF,                    # contrast
                0xD9, 0xF1,                    # pre-charge
                0xDB, 0x40,                    # VCOMH
                0xA4, 0xA6,                    # follow RAM, normal (not inverted)
            )
            self.clear()
            self.command(0xAF)                 # display on
        except OSError:
            os.close(self.fd)
            raise

    def command(self, *cmds: int) -> None:
        os.write(self.fd, bytes([0x00, *cmds]))

    def data(self, buf: bytes) -> None:
        self.command(0x21, 0, self.width - 1, 0x22, 0, self.height // 8 - 1)
        os.write(self.fd, b"\x40" + buf)

    def clear(self) -> None:
        self.data(bytes(self.width * self.height // 8))

    def contrast(self, level: int) -> None:
        self.command(0x81, max(0, min(255, level)))

    def show(self) -> None:
        self.command(0xAF)

    def hide(self) -> None:
        self.command(0xAE)

    def close(self) -> None:
        os.close(self.fd)


class Display:
    def __init__(self, width: int, height: int, driver: str = "ssd1306", bus: int = 1,
                 address: int = 0x3C, rotate: int = 0, png_dir: str = "preview"):
        self.size = (width, height)
        self.driver = driver
        self.bus, self.address, self.rotate = bus, address, rotate
        self.png_dir = Path(png_dir)
        self.dev: SSD1306 | None = None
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
            if self.driver != "ssd1306":
                raise ValueError(f"unknown OLED_DRIVER {self.driver!r} (use ssd1306 or png)")
            if self.rotate not in (0, 2):
                raise ValueError(f"OLED_ROTATE {self.rotate} not supported on a {self.size[0]}x{self.size[1]} display (use 0 or 2)")
            self.dev = SSD1306(self.bus, self.address, *self.size, flip=self.rotate == 2)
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
            self._io(self.dev.contrast, level)
        self.contrast_level = level

    def power(self, on: bool) -> None:
        if on == self.on:
            return
        self.on = on
        if self.dev is not None:
            self._io(self.dev.show if on else self.dev.hide)

    def show(self, img: Bitmap, name: str = "frame") -> None:
        dx, dy = SHIFTS[self.shift_idx]
        out = Bitmap(*self.size)
        out.paste(img, (dx, dy))
        if self.driver == "png":
            out.save(self.png_dir / f"{name}.png")
            return
        if self.dev is not None:
            self._io(self.dev.data, out.ssd1306_pages())

    def _io(self, fn, *args) -> None:
        try:
            fn(*args)
        except OSError as e:  # I2C glitch / unplugged: reconnect next tick
            log.warning("OLED write failed: %s", e)
            self._drop()

    def _drop(self) -> None:
        if self.dev is not None:
            try:
                self.dev.close()
            except OSError:
                pass
        self.dev = None

    def close(self) -> None:
        if self.dev is not None:
            try:
                self.dev.clear()
                self.dev.hide()
            except OSError:
                pass
            self._drop()
