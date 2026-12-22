# SPDX-License-Identifier: MIT
import struct

import numpy as np
import pytest

from venus_hdr.dng import RATIONAL, SHORT, build_tiff, write_dng
from venus_hdr.tiffmeta import read_exposure_info


def test_dng_metadata_round_trip(tmp_path):
    m = (np.arange(64 * 96, dtype=np.uint32) % 4000 + 512).astype(np.uint16).reshape(64, 96)
    p = tmp_path / "t.dng"
    write_dng(p, m, "RGGB", 512, 16319, exposure_time=1 / 250, iso=200)
    meta = read_exposure_info(p)
    assert abs(meta["exposure_time"] - 0.004) < 1e-9 and meta["iso"] == 200


def test_dng_pixels_round_trip_with_libraw(tmp_path):
    rawpy = pytest.importorskip("rawpy")
    rng = np.random.default_rng(0)
    m = rng.integers(500, 16000, size=(64, 96), dtype=np.uint16)
    p = tmp_path / "t.dng"
    write_dng(p, m, "GRBG", [[510, 512], [512, 514]], 16319, color_matrix=np.eye(3),
              as_shot_neutral=(0.5, 1.0, 0.6))
    with rawpy.imread(str(p)) as r:
        assert np.array_equal(r.raw_image_visible, m)
        assert r.white_level == 16319
        desc = r.color_desc.decode()
        assert "".join(desc[i] for i in r.raw_pattern.ravel()) == "GRBG"
        assert sorted(r.black_level_per_channel) == [510, 512, 512, 514]


def test_rw2_style_exif_inside_embedded_jpeg(tmp_path):
    # EXIF TIFF with ExposureTime 1/100 and ISO 4000, wrapped in a JPEG APP1 segment
    exif = build_tiff([(33434, RATIONAL, 0.01), (34855, SHORT, 4000)])
    app1 = b"Exif\x00\x00" + exif
    jpeg = b"\xff\xd8\xff\xe1" + struct.pack(">H", len(app1) + 2) + app1 + b"\xff\xd9"
    # Panasonic-style IFD0 by hand: magic 0x55, ISO in tag 0x0017, JPEG in tag 0x002E
    n = 2
    ifd = struct.pack("<H", n)
    data_off = 8 + 2 + 12 * n + 4
    ifd += struct.pack("<HHI", 0x0017, 3, 1) + struct.pack("<HH", 4000, 0)
    ifd += struct.pack("<HHII", 0x002E, 7, len(jpeg), data_off)
    ifd += struct.pack("<I", 0)
    rw2 = b"IIU\x00" + struct.pack("<I", 8) + ifd + jpeg
    p = tmp_path / "x.rw2"
    p.write_bytes(rw2)
    meta = read_exposure_info(p)
    assert abs(meta["exposure_time"] - 0.01) < 1e-12
    assert meta["iso"] == 4000
