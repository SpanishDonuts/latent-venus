# SPDX-License-Identifier: MIT
"""Side-by-side figure: single frames vs the merged DNG, rendered with LibRaw.

Rows: full frame at the middle frame's brightness (same tone curve on both),
a 100 % highlight crop pulled 2 stops down (longest frame vs merge), and a
100 % shadow crop lifted 5 stops (shortest frame vs merge).

Run: python bench/compare_figure.py SHORT.RW2 MIDDLE.RW2 LONG.RW2 MERGED.dng REPORT.json OUT.jpg
     [--pin X Y]   pixel position of the highlight crop centre (default: brightest area)
"""

from __future__ import annotations

import argparse
import json

import numpy as np
from PIL import Image, ImageDraw, ImageFont


def render(path):
    import rawpy

    with rawpy.imread(path) as r:
        return r.postprocess(gamma=(1, 1), no_auto_bright=True, output_bps=16, use_camera_wb=True,
                             demosaic_algorithm=rawpy.DemosaicAlgorithm.AHD).astype(np.float32) / 65535.0


def srgb(x):
    x = np.clip(x, 0, 1)
    return np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(x, 1 / 2.4) - 0.055)


def to8(x):
    return Image.fromarray((srgb(x) * 255 + 0.5).astype(np.uint8))


def rolloff(x, w):
    return x * (1 + x / (w * w)) / (1 + x)


def font(size):
    try:
        return ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", size)
    except OSError:
        return ImageFont.load_default()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("short"); ap.add_argument("middle"); ap.add_argument("long")
    ap.add_argument("merged"); ap.add_argument("report"); ap.add_argument("out")
    ap.add_argument("--pin", nargs=2, type=int)
    ap.add_argument("--display-gain", type=float, default=8.0)
    a = ap.parse_args()
    rep = json.load(open(a.report))
    names = [a.short, a.middle, a.long]
    ins = rep["inputs"]
    k = {p: rep["ratios"][ins.index(p)] for p in names}
    R = {p: render(p) for p in names}
    M = render(a.merged)
    F, Fs = font(30), font(22)
    W = 1200

    def label(img, text):
        d = ImageDraw.Draw(img)
        d.rectangle([0, 0, img.width, 44], fill=(0, 0, 0))
        d.text((12, 6), text, fill=(255, 255, 255), font=F)
        return img

    h, w = M.shape[:2]
    rows = []
    g = a.display_gain

    def full(x, gain):
        y = x[::5, ::5] * gain * g
        return to8(rolloff(y, 24.0)).resize((W, int(W * h / w)))

    rows.append(("Full frame at the middle frame's brightness, same tone curve on both",
                 label(full(R[a.middle], 1.0), "Middle frame alone"), label(full(M, k[a.middle]), "Merged")))
    if a.pin:
        cx, cy = a.pin
    else:
        lum = M[::8, ::8].mean(axis=2)
        iy, ix = np.unravel_index(np.argmax(lum), lum.shape)
        cy, cx = iy * 8, ix * 8
    cy = int(np.clip(cy, 400, h - 400)); cx = int(np.clip(cx, 600, w - 600))
    sl = np.s_[cy - 400:cy + 400, cx - 600:cx + 600]
    rows.append(("Highlight, 100 % crop, pulled 2 stops down",
                 label(to8(R[a.long][sl] * 0.25), "Longest frame alone"), label(to8(M[sl] * k[a.long] * 0.25), "Merged")))
    lum = M[::8, ::8].mean(axis=2)
    target = 0.12 / 32
    best = None
    for y in range(0, h - 800, 200):
        for x in range(0, w - 1200, 200):
            m = lum[y // 8:(y + 800) // 8, x // 8:(x + 1200) // 8].mean()
            s = abs(np.log2(max(m, 1e-9) / target))
            if best is None or s < best[0]:
                best = (s, y, x)
    _, y0, x0 = best
    sl = np.s_[y0:y0 + 800, x0:x0 + 1200]
    rows.append(("Shadows, 100 % crop, both lifted 5 stops from the shortest frame",
                 label(to8(rolloff(R[a.short][sl] * 32, 6)), "Shortest frame alone"), label(to8(rolloff(M[sl] * 32, 6)), "Merged")))
    H = sum(44 + r[1].height for r in rows) + 60
    canvas = Image.new("RGB", (2 * W + 10, H), (20, 20, 20))
    d = ImageDraw.Draw(canvas)
    y = 0
    for title, left, right in rows:
        d.text((12, y + 8), title, fill=(230, 230, 230), font=F)
        y += 44
        canvas.paste(left, (0, y)); canvas.paste(right, (W + 10, y))
        y += left.height
    ratios = " : ".join(f"{k[p]:.3f}" for p in names)
    d.text((12, y + 16), f"Measured ratios {ratios}. Merge: venus_hdr. Rendered with LibRaw, camera WB.",
           fill=(170, 170, 170), font=Fs)
    canvas.save(a.out, quality=90)


if __name__ == "__main__":
    main()
