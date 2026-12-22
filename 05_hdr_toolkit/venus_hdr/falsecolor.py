# SPDX-License-Identifier: MIT
"""Stop-based false color for V-Log footage, as a LUMIX real-time LUT.

Every grid point of a 3D LUT is decoded from V-Log/V-Gamut to linear,
reduced to luminance, expressed in stops from 18 % grey, and painted with
the colour of the nearest whole stop. Middle grey is painted neutral grey,
under-exposure runs through blues, over-exposure through yellows and reds,
and anything beyond the outer stops gets the "under"/"over" colours.

The idea follows stop-based exposure tools used on cinema sets (for example
Ed Lachman's EL Zone System, a licensed product with its own palette); this
palette and the name "Venus Stops" are this project's own.

LUMIX notes (DC-S9 operating instructions, LUT pages):
- .cube files up to 33 points; up to 39 LUTs can be registered
- the line under TITLE may carry "#LUMIXPHOTOSTYLE VLOG" to set the base style
- full-range LUTs are recommended
- on FAT32 cards the file name is limited to 8 characters plus extension

A 3D LUT interpolates between grid points, so band edges blend over about
0.4 stop at 33 points. That is fine for judging exposure; for exact band
edges, use the image-domain function `false_color` on a computer.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from . import vlog


@dataclass
class Palette:
    name: str
    colors: dict[int, tuple[float, float, float]]   # whole stop -> RGB (0..1)
    under: tuple[float, float, float]
    over: tuple[float, float, float]
    notes: dict[int, str] = field(default_factory=dict)

    @property
    def low(self) -> int:
        return min(self.colors)

    @property
    def high(self) -> int:
        return max(self.colors)


def _hex(h: str) -> tuple[float, float, float]:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


VENUS_STOPS = Palette(
    name="Venus Stops",
    colors={
        -6: _hex("#2a0a4a"),
        -5: _hex("#3b1c8c"),
        -4: _hex("#1f3fbf"),
        -3: _hex("#1a75d1"),
        -2: _hex("#1fa3b8"),
        -1: _hex("#6dbf9a"),
        0: _hex("#808080"),
        1: _hex("#c9c48a"),
        2: _hex("#f0d23c"),
        3: _hex("#f5a524"),
        4: _hex("#ec6a1e"),
        5: _hex("#d6262b"),
        6: _hex("#f07ac0"),
    },
    under=_hex("#0b0612"),
    over=_hex("#ffffff"),
    notes={0: "18 % grey"},
)


def zone_of_stops(stops: np.ndarray, palette: Palette = VENUS_STOPS) -> np.ndarray:
    """Whole-stop zone index; palette.low-1 means under, palette.high+1 over."""
    z = np.rint(np.asarray(stops, dtype=np.float64)).astype(np.int64)
    return np.clip(z, palette.low - 1, palette.high + 1)


def _color_table(palette: Palette) -> tuple[int, np.ndarray]:
    lo = palette.low - 1
    rows = [palette.under] + [palette.colors[s] for s in range(palette.low, palette.high + 1)] + [palette.over]
    return lo, np.array(rows, dtype=np.float64)


def false_color(rgb_vlog: np.ndarray, palette: Palette = VENUS_STOPS) -> np.ndarray:
    """Exact (non-interpolated) false color of V-Log/V-Gamut RGB (..., 3)."""
    lo, table = _color_table(palette)
    z = zone_of_stops(vlog.luminance_stops(rgb_vlog), palette)
    return table[z - lo]


def make_lut(size: int = 33, palette: Palette = VENUS_STOPS) -> np.ndarray:
    """(size, size, size, 3) LUT indexed [b, g, r] (cube file order)."""
    t = np.linspace(0.0, 1.0, size)
    b, g, r = np.meshgrid(t, t, t, indexing="ij")
    rgb = np.stack([r, g, b], axis=-1)
    return false_color(rgb, palette)


def cube_text(size: int = 33, palette: Palette = VENUS_STOPS, title: str | None = None,
              photo_style: str | None = "VLOG") -> str:
    """Text of a .cube file; red varies fastest, as the format requires."""
    lut = make_lut(size, palette)
    lines = [f'TITLE "{title or palette.name} V-Log"']
    if photo_style:
        lines.append(f"#LUMIXPHOTOSTYLE {photo_style}")
    lines.append(f"# {palette.name}: stop-based false color for V-Log, 0 = 18 % grey")
    for s in range(palette.low, palette.high + 1):
        r, g, b = (int(round(c * 255)) for c in palette.colors[s])
        note = palette.notes.get(s, "")
        lines.append(f"#   {s:+d} stop  #{r:02x}{g:02x}{b:02x}  V-Log {float(vlog.stops_to_code(s)):.3f}  {note}".rstrip())
    lines.append(f"LUT_3D_SIZE {size}")
    lines.append("DOMAIN_MIN 0.0 0.0 0.0")
    lines.append("DOMAIN_MAX 1.0 1.0 1.0")
    flat = lut.reshape(-1, 3)
    lines.extend(f"{r:.6f} {g:.6f} {b:.6f}" for r, g, b in flat)
    return "\n".join(lines) + "\n"


def parse_cube(text: str) -> np.ndarray:
    """Read a .cube 3D LUT into a (n, n, n, 3) array indexed [b, g, r]."""
    size = None
    vals = []
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("#") or s.startswith("TITLE") or s.startswith("DOMAIN_"):
            continue
        if s.startswith("LUT_3D_SIZE"):
            size = int(s.split()[1])
            continue
        vals.append([float(v) for v in s.split()[:3]])
    if size is None:
        raise ValueError("no LUT_3D_SIZE")
    a = np.array(vals, dtype=np.float64)
    return a.reshape(size, size, size, 3)


def apply_lut(lut: np.ndarray, rgb: np.ndarray) -> np.ndarray:
    """Trilinear interpolation, as a camera applies a 3D LUT (rgb in 0..1)."""
    n = lut.shape[0]
    x = np.clip(np.asarray(rgb, dtype=np.float64), 0.0, 1.0) * (n - 1)
    i0 = np.minimum(np.floor(x).astype(np.int64), n - 2)
    f = x - i0
    r0, g0, b0 = i0[..., 0], i0[..., 1], i0[..., 2]
    fr, fg, fb = f[..., 0:1], f[..., 1:2], f[..., 2:3]
    out = 0.0
    for db, wb in ((0, 1 - fb), (1, fb)):
        for dg, wg in ((0, 1 - fg), (1, fg)):
            for dr, wr in ((0, 1 - fr), (1, fr)):
                out = out + wb * wg * wr * lut[b0 + db, g0 + dg, r0 + dr]
    return out
