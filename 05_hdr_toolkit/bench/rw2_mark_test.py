# SPDX-License-Identifier: MIT
"""Make a control RW2: a camera file whose raw data carries a visible text mark.

The embedded previews are kept, so the camera's playback still shows the
original picture. If the camera's RAW Processing shows the text, it decoded
the rewritten raw data.

Run: python bench/rw2_mark_test.py IN.RW2 OUT.RW2 [--text "VENUS RW2 TEST"]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from venus_hdr.rw2 import rewrite_rw2  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src"); ap.add_argument("out")
    ap.add_argument("--text", default="VENUS RW2 TEST")
    ap.add_argument("--black", type=float, default=128.0)
    a = ap.parse_args()
    import rawpy

    with rawpy.imread(a.src) as r:
        raw = r.raw_image.copy()
    h, w = raw.shape
    mask = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(mask)
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", h // 9)
    except OSError:
        font = ImageFont.load_default()
    box = d.textbbox((0, 0), a.text, font=font)
    tw, th = box[2] - box[0], box[3] - box[1]
    d.text(((w - tw) // 2 - box[0], (h - th) // 2 - box[1]), a.text, fill=255, font=font)
    m = np.asarray(mask) > 127
    out = raw.astype(np.float32)
    out[m] = a.black + (out[m] - a.black) * 0.15     # 2.7 stops darker inside the letters
    out = np.clip(np.rint(out), 0, 4095).astype(np.uint16)
    info = rewrite_rw2(a.src, out, a.out)
    with rawpy.imread(a.out) as r:
        assert np.array_equal(r.raw_image, out)
    print(f"wrote {a.out}: {int(m.sum())} marked pixels, {info['bytes']} bytes, decodes back exactly")


if __name__ == "__main__":
    main()
