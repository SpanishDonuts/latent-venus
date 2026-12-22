# SPDX-License-Identifier: MIT
"""Legend image for a false color LUT: a neutral V-Log ramp through the LUT."""

from __future__ import annotations

import numpy as np

from . import vlog
from .falsecolor import VENUS_STOPS, Palette, apply_lut, false_color, make_lut


def _font(size: int):
    from PIL import ImageFont

    for path in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "DejaVuSans.ttf", "Arial.ttf"):
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


def legend_image(path: str, size: int = 33, palette: Palette = VENUS_STOPS, width: int = 1800):
    """Two bars over stops -8..+8: exact zones on top, 33-point LUT result below."""
    from PIL import Image, ImageDraw

    lo, hi = -8.0, 8.0
    margin, bar_h, top = 40, 70, 70
    stops = np.linspace(lo, hi, width - 2 * margin)
    codes = vlog.stops_to_code(stops)
    rgb = np.repeat(codes[:, None], 3, axis=1)
    exact = false_color(rgb, palette)
    lut_res = apply_lut(make_lut(size, palette), rgb)
    h = top + 2 * bar_h + 110
    img = Image.new("RGB", (width, h), (24, 24, 24))
    arr = np.asarray(img).copy()
    arr[top:top + bar_h, margin:width - margin] = (exact[None, :, :] * 255).astype(np.uint8)
    arr[top + bar_h + 6:top + 2 * bar_h + 6, margin:width - margin] = (lut_res[None, :, :] * 255).astype(np.uint8)
    img = Image.fromarray(arr)
    d = ImageDraw.Draw(img)
    f, fs = _font(26), _font(20)
    d.text((margin, 18), f"{palette.name}: stops from 18 % grey, V-Log input", fill=(235, 235, 235), font=f)
    y = top + 2 * bar_h + 14
    for s in range(int(lo), int(hi) + 1):
        x = margin + (s - lo) / (hi - lo) * (width - 2 * margin - 1)
        d.line([(x, top + 2 * bar_h + 6), (x, y)], fill=(200, 200, 200), width=2)
        d.text((x - 14, y + 2), f"{s:+d}", fill=(235, 235, 235), font=fs)
        d.text((x - 24, y + 28), f"{float(vlog.stops_to_code(s)):.3f}", fill=(150, 150, 150), font=_font(15))
    d.text((width - margin - 520, h - 26), f"top: exact zones   bottom: {size}-point LUT as the camera interpolates it",
           fill=(150, 150, 150), font=_font(15))
    img.save(path)
    return img
