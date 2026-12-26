# SPDX-License-Identifier: MIT
"""RW2 rewrite tests. They need a real S9 RW2 (not in the repo) and the built
encoder: set VENUS_RW2_SAMPLE=/path/to/P1000294.RW2 to run them."""
import os

import numpy as np
import pytest

from venus_hdr import rw2

SAMPLE = os.environ.get("VENUS_RW2_SAMPLE")
pytestmark = pytest.mark.skipif(not SAMPLE, reason="set VENUS_RW2_SAMPLE to a camera RW2")


def _encoder_or_skip():
    try:
        rw2.find_encoder()
    except FileNotFoundError as e:
        pytest.skip(str(e))


def test_reencoding_reproduces_the_camera_raw_data(tmp_path):
    _encoder_or_skip()
    rawpy = pytest.importorskip("rawpy")
    with rawpy.imread(SAMPLE) as r:
        raw = r.raw_image.copy()
    out = tmp_path / "same.RW2"
    rw2.rewrite_rw2(SAMPLE, raw, out)
    a, b = open(SAMPLE, "rb").read(), out.read_bytes()
    assert len(a) == len(b)
    d = rw2.root(bytearray(a))
    for off, bits in zip(d.array(0x44, "I"), d.array(0x46, "I")):
        n = (bits + 7) // 8
        assert a[off:off + n] == b[off:off + n]          # stripes byte-identical


def test_new_pixels_and_previews_round_trip(tmp_path):
    _encoder_or_skip()
    rawpy = pytest.importorskip("rawpy")
    from PIL import Image

    with rawpy.imread(SAMPLE) as r:
        raw = r.raw_image.copy()
    new = np.clip(raw.astype(np.int32) + 7, 0, 4095).astype(np.uint16)
    out = tmp_path / "new.RW2"
    rw2.rewrite_rw2(SAMPLE, new, out, previews=Image.new("RGB", (6000, 4000), (90, 80, 70)))
    with rawpy.imread(str(out)) as r:
        assert np.array_equal(r.raw_image, new)
    size = out.stat().st_size
    assert size % 512 == 0
    assert rw2.size_tag(rw2.root(bytearray(out.read_bytes()))).get(0x122) == size   # RAW Processing checks it


def test_camera_look_reproduces_the_camera_preview():
    """Learn the look from a camera RW2, render that same RW2: it should match its own preview."""
    import io

    from PIL import Image

    from venus_hdr.camlook import CameraLook

    look = CameraLook.learn(SAMPLE)
    assert look.warp is not None and look.warp.residual_px < 0.5
    ours = np.asarray(look.render(SAMPLE).reduce(8), np.float32)
    jpg = rw2.root(bytearray(open(SAMPLE, "rb").read())).get(0x127)
    cam = np.asarray(Image.open(io.BytesIO(jpg)).convert("RGB").reduce(8), np.float32)
    assert np.abs(ours - cam)[cam.max(-1) < 245].mean() < 3.0
