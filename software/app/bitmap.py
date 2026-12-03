# SPDX-FileCopyrightText: 2026 Ernest Neijenhuis
# SPDX-License-Identifier: CC-BY-NC-4.0
"""A tiny 1-bit canvas (stdlib only), so the container needs no Pillow.

It offers the few things the app uses: pixel access, paste with an offset,
raw bytes (for change detection), SSD1306 page packing and PNG output.
"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path


class Bitmap:
    def __init__(self, width: int, height: int, fill: int = 0):
        self.size = (width, height)
        self.width, self.height = width, height
        self.px = bytearray([1 if fill else 0]) * (width * height)

    # Pillow-style pixel access: px = bm.load(); px[x, y] = 1
    def load(self) -> "Bitmap":
        return self

    def __setitem__(self, xy: tuple[int, int], v: int) -> None:
        x, y = xy
        self.px[y * self.width + x] = 1 if v else 0

    def __getitem__(self, xy: tuple[int, int]) -> int:
        x, y = xy
        return self.px[y * self.width + x]

    def getpixel(self, xy: tuple[int, int]) -> int:
        return self[xy]

    def paste(self, other: "Bitmap", offset: tuple[int, int] = (0, 0)) -> None:
        dx, dy = offset
        for y in range(other.height):
            ty = y + dy
            if not 0 <= ty < self.height:
                continue
            x0, x1 = max(0, -dx), min(other.width, self.width - dx)
            if x1 > x0:
                s = y * other.width
                t = ty * self.width + dx
                self.px[t + x0:t + x1] = other.px[s + x0:s + x1]

    def tobytes(self) -> bytes:
        return bytes(self.px)

    def rotated180(self) -> "Bitmap":
        out = Bitmap(self.width, self.height)
        out.px = bytearray(reversed(self.px))
        return out

    def ssd1306_pages(self) -> bytes:
        """Pack into SSD1306 RAM order: 8-pixel-high pages, one byte per column,
        bit 0 = top row of the page."""
        w, h = self.width, self.height
        out = bytearray(w * ((h + 7) // 8))
        i = 0
        for page in range(0, h, 8):
            rows = [self.px[(page + b) * w:(page + b + 1) * w] if page + b < h else bytes(w) for b in range(8)]
            for x in range(w):
                v = 0
                for b in range(8):
                    if rows[b][x]:
                        v |= 1 << b
                out[i] = v
                i += 1
        return bytes(out)

    def save(self, path: str | Path, scale: int = 1) -> None:
        """Write a greyscale PNG (lit pixels white), optionally scaled up."""
        w, h = self.width * scale, self.height * scale
        raw = bytearray()
        for y in range(self.height):
            row = bytearray()
            for v in self.px[y * self.width:(y + 1) * self.width]:
                row += bytes([255 if v else 0]) * scale
            raw += (b"\x00" + row) * scale

        def chunk(tag: bytes, data: bytes) -> bytes:
            return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

        png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0)) \
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b"")
        Path(path).write_bytes(png)
