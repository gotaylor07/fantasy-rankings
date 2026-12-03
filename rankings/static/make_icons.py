"""Draw the home-screen icons (PNG, no dependencies). Run once after changing the design:

    python3 rankings/static/make_icons.py

The PNGs are committed next to this file and copied into site/ by every build.
"""
from __future__ import annotations

import struct
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOP_LEFT = (0x1D, 0x63, 0xED)      # the site's blue accent
BOTTOM_RIGHT = (0x0E, 0xA5, 0xA4)  # and its teal second accent
SS = 4                             # supersampling per axis, for smooth edges


def _rounded_rect(x, y, x0, y0, x1, y1, r):
    if not (x0 <= x <= x1 and y0 <= y <= y1):
        return False
    cx = min(max(x, x0 + r), x1 - r)
    cy = min(max(y, y0 + r), y1 - r)
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r


# Three rising bars (a ranking ladder), in units of the icon's width.
BARS = [(0.22, 0.56), (0.42, 0.40), (0.62, 0.24)]   # (left, top); all end at the same baseline
BAR_W, BASE = 0.16, 0.76


def _pixel(u, v, corner, glyph_scale):
    """RGBA at (u, v) in 0..1. corner: background corner radius (0 = full bleed)."""
    if corner and not _rounded_rect(u, v, 0, 0, 1, 1, corner):
        return None
    # Glyph drawn in a centred box scaled by glyph_scale (smaller for maskable safe zone).
    gu = (u - 0.5) / glyph_scale + 0.5
    gv = (v - 0.5) / glyph_scale + 0.5
    for left, top in BARS:
        if _rounded_rect(gu, gv, left, top, left + BAR_W, BASE, 0.035):
            return (255, 255, 255)
    t = (u + v) / 2
    return tuple(round(a + (b - a) * t) for a, b in zip(TOP_LEFT, BOTTOM_RIGHT))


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
