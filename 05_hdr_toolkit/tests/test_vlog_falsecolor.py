# SPDX-License-Identifier: MIT
import numpy as np

from venus_hdr import falsecolor as fc
from venus_hdr import vlog


def test_vlog_grey_and_round_trip():
    assert abs(float(vlog.encode(0.18)) - 0.4233) < 1e-4          # 433 / 1023
    L = np.concatenate([np.linspace(0, 0.01, 50), np.geomspace(0.01, 40, 200)])
    # Panasonic's published constants leave a ~6e-8 seam at cut1, hence the tolerance
    assert np.allclose(vlog.decode(vlog.encode(L)), L, atol=1e-7, rtol=1e-6)
    assert abs(float(vlog.encode(0.01 - 1e-9)) - float(vlog.encode(0.01))) < 1e-6


def test_vgamut_luminance_of_neutral_is_reflectance():
    assert abs(vlog.VGAMUT_Y.sum() - 1.0) < 1e-6
    for s in (-4, 0, 3):
        v = float(vlog.stops_to_code(s))
        assert abs(float(vlog.luminance_stops(np.array([v, v, v]))) - s) < 1e-6


def test_cube_header_and_size():
    text = fc.cube_text(size=17)
    lines = text.splitlines()
    assert lines[0].startswith("TITLE ")
    assert lines[1] == "#LUMIXPHOTOSTYLE VLOG"                  # must sit right under TITLE
    assert "LUT_3D_SIZE 17" in lines
    lut = fc.parse_cube(text)
    assert lut.shape == (17, 17, 17, 3)
    assert lut.min() >= 0 and lut.max() <= 1


def test_red_varies_fastest_in_cube():
    lut = fc.make_lut(5)
    flat = lut.reshape(-1, 3)
    # entry 1 is (r=1/4, g=0, b=0); compare with direct evaluation
    expect = fc.false_color(np.array([[0.25, 0.0, 0.0]]))[0]
    assert np.allclose(flat[1], expect)


def test_zones_land_on_their_colours():
    lut = fc.parse_cube(fc.cube_text(size=33))
    pal = fc.VENUS_STOPS
    for s in range(-3, 6):                                          # mid range: LUT matches exact zones
        v = float(vlog.stops_to_code(s))
        exact = fc.false_color(np.array([v, v, v]))
        assert np.allclose(exact, pal.colors[s])
        got = fc.apply_lut(lut, np.array([v, v, v]))
        assert np.abs(got - exact).max() < 0.2, s
    assert np.allclose(fc.false_color(np.array([1.0, 1.0, 1.0])), pal.over)
    assert np.allclose(fc.false_color(np.array([0.125, 0.125, 0.125])), pal.under)


def test_apply_lut_identity():
    n = 9
    t = np.linspace(0, 1, n)
    b, g, r = np.meshgrid(t, t, t, indexing="ij")
    ident = np.stack([r, g, b], axis=-1)
    x = np.random.default_rng(0).random((100, 3))
    assert np.allclose(fc.apply_lut(ident, x), x, atol=1e-12)
