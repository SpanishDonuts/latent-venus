# SPDX-License-Identifier: MIT
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bench"))

from check_bracket import check  # noqa: E402

from venus_hdr.dng import write_dng  # noqa: E402
from venus_hdr.merge import merge_frames  # noqa: E402
from venus_hdr.rawio import load_raw  # noqa: E402
from venus_hdr.simulate import S9_12BIT, S9_14BIT, bracket, natural_scene  # noqa: E402

pytest.importorskip("rawpy")


def _write(path, data, sensor, t=0.01):
    write_dng(path, data, "RGGB", sensor.black, sensor.white, color_matrix=np.eye(3),
              as_shot_neutral=(0.5, 1.0, 0.6), exposure_time=t, iso=100)
    return path


def test_tells_real_14_bit_from_padded_and_12_bit(tmp_path):
    s14 = bracket(natural_scene(256, 256, S9_14BIT), [0], S9_14BIT)[0].data
    s12 = bracket(natural_scene(256, 256, S9_12BIT), [0], S9_12BIT)[0].data
    padded = np.minimum(s12 * 4, 16319).astype(np.uint16)
    assert check(_write(tmp_path / "a.dng", s14, S9_14BIT))["verdict"] == "real 14-bit"
    assert check(_write(tmp_path / "b.dng", s12, S9_12BIT))["verdict"] == "12-bit"
    assert "PADDED" in check(_write(tmp_path / "c.dng", padded, S9_14BIT))["verdict"]


def test_14_bit_bracket_merges_from_files(tmp_path):
    evs = [0, -1, 1]
    shots = bracket(natural_scene(512, 512, S9_14BIT), evs, S9_14BIT)
    frames = [load_raw(_write(tmp_path / f"{i}.dng", f.data, S9_14BIT, 0.01 * 2.0 ** ev))
              for i, (f, ev) in enumerate(zip(shots, evs))]
    rep = merge_frames(frames).report
    assert rep.reference == 1
    assert np.allclose([rep.ratios[i] for i in rep.order], [1, 2, 4], rtol=0.02)
