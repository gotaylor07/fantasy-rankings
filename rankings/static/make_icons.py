"""Draw the home-screen icons (PNG, no dependencies). Run once after changing the design:

    python3 rankings/static/make_icons.py

The PNGs are committed next to this file and copied into site/ by every build.
"""
from __future__ import annotations

import struct
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKGROUND = (0x1F, 0x1B, 0x16)    # warm charcoal, the dark theme's ink
BARS_INK = (0xF3, 0xED, 0xE2)      # paper
MARKER = (0xEF, 0x6A, 0x5A)        # the marker red that underlines the active tab
SS = 4                             # supersampling per axis, for smooth edges


def _rounded_rect(x, y, x0, y0, x1, y1, r):
    if not (x0 <= x <= x1 and y0 <= y <= y1):
        return False
    cx = min(max(x, x0 + r), x1 - r)
    cy = min(max(y, y0 + r), y1 - r)
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r


# Three rising bars (a ranking ladder) over a hand-drawn marker stroke, in units of the icon's width.
BARS = [(0.22, 0.52), (0.42, 0.36), (0.62, 0.20)]   # (left, top); all end at the same baseline
BAR_W, BASE = 0.16, 0.70
STROKE = (0.19, 0.81, 0.034)                         # marker: from u, to u, half thickness


def _marker(u, v):
    """A slightly wavy marker line under the bars, with round ends."""
    import math
    x0, x1, half = STROKE
    mid = lambda x: 0.80 + 0.018 * math.sin((x - x0) / (x1 - x0) * 2.6 * math.pi + 0.4)
    if x0 <= u <= x1:
        return abs(v - mid(u)) <= half
    end = x0 if u < x0 else x1
    return (u - end) ** 2 + (v - mid(end)) ** 2 <= half * half


def _pixel(u, v, corner, glyph_scale):
    """RGBA at (u, v) in 0..1. corner: background corner radius (0 = full bleed)."""
    if corner and not _rounded_rect(u, v, 0, 0, 1, 1, corner):
        return None
    # Glyph drawn in a centred box scaled by glyph_scale (smaller for maskable safe zone).
    gu = (u - 0.5) / glyph_scale + 0.5
    gv = (v - 0.5) / glyph_scale + 0.5
    for left, top in BARS:
        if _rounded_rect(gu, gv, left, top, left + BAR_W, BASE, 0.03):
            return BARS_INK
    if _marker(gu, gv):
        return MARKER
    return BACKGROUND


def draw(size, corner=0.0, glyph_scale=1.0, alpha=True):
    rows = []
    n = SS * SS
    for py in range(size):
        row = bytearray([0])
        for px in range(size):
            r = g = b = a = 0
            for sy in range(SS):
                for sx in range(SS):
                    c = _pixel((px + (sx + 0.5) / SS) / size, (py + (sy + 0.5) / SS) / size, corner, glyph_scale)
                    if c is not None:
                        r += c[0]; g += c[1]; b += c[2]; a += 1
            if alpha:
                row += bytes((r // a, g // a, b // a, 255 * a // n) if a else (0, 0, 0, 0))
            else:
                row += bytes((r // n, g // n, b // n))
        rows.append(bytes(row))
    return _png(size, b"".join(rows), alpha)


def _png(size, raw, alpha):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    header = struct.pack(">IIBBBBB", size, size, 8, 6 if alpha else 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


if __name__ == "__main__":
    icons = {
        "icon-192.png": dict(size=192, corner=0.22),
        "icon-512.png": dict(size=512, corner=0.22),
        # Maskable: full bleed, glyph inside the 80% safe zone the OS may crop to.
        "icon-maskable-512.png": dict(size=512, glyph_scale=0.8, alpha=False),
        # iOS rounds the corners itself and shows transparency as black.
        "apple-touch-icon.png": dict(size=180, glyph_scale=0.9, alpha=False),
    }
    for name, opts in icons.items():
        (HERE / name).write_bytes(draw(**opts))
        print("wrote", name)
