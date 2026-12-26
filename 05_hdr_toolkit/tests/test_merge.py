# SPDX-License-Identifier: MIT
import numpy as np
import pytest

from venus_hdr import simulate as sim
from venus_hdr.merge import MergeParams, container_for, encode_mosaic, merge_frames
from venus_hdr.noise import estimate_noise

S = sim.S9_14BIT


@pytest.fixture(scope="module")
def ramp():
    scene = sim.gradient_scene(384, 768, S, stops=16, top=1.0)
    frames = sim.bracket(scene, [-1, 0, 1], S, seed=1)
    return scene, frames, merge_frames(frames)


def test_ratios_and_order(ramp):
    _, frames, res = ramp
    rep = res.report
    assert rep.order == [0, 1, 2] and rep.reference == 0
    assert abs(rep.ratios[1] - 2.0) < 2e-3
    assert abs(rep.ratios[2] - 4.0) < 4e-3
    assert rep.exif_ratios == [1.0, 2.0, 4.0]


def test_merge_is_unbiased_and_cleaner(ramp):
    scene, frames, res = ramp
    truth = scene * 0.5 / S.e_per_dn                      # expected DN of the reference frame
    x = np.linspace(-16, 0, scene.shape[1])
    ref = frames[0].linear()
    for lo in (-16, -12, -8, -4):
        cols = (x >= lo) & (x < lo + 2)
        e_ref = (ref - truth)[:, cols]
        e_m = (res.linear - truth)[:, cols]
        assert abs(e_m.mean()) < 0.05 * max(1.0, truth[:, cols].mean()) + 0.05
        assert e_m.std() < e_ref.std() / 2.4               # theory: sqrt(1+4+16) = 4.6x in read-noise land
    # where the long frames clip, the result still follows the reference without bias
    cols = x > -1
    rel = (res.linear - truth)[:, cols].mean() / truth[:, cols].mean()
    assert abs(rel) < 2e-3


def test_black_offset_is_measured_and_removed():
    scene = sim.natural_scene(256, 384, S, seed=3)
    frames = sim.bracket(scene, [-1, 0, 1], S, seed=2)
    frames[2].data = (frames[2].data.astype(np.int32) + 2).astype(np.uint16)   # +2 DN black drift
    res = merge_frames(frames)
    assert abs(res.report.black_offsets[2] - 2.0) < 0.3
    assert abs(res.report.black_offsets[1]) < 0.3
    assert abs(res.report.ratios[2] - 4.0) < 0.02


def test_ghosts_are_rejected():
    scene = sim.gradient_scene(256, 512, S, stops=12, top=1.0)
    rng = np.random.default_rng(3)
    frames = [sim.capture(scene, 2.0 ** ev, S, rng) for ev in (-1, 0, 1)]
    moved = scene.copy()
    moved[100:150, 250:300] *= 8                          # something bright walks into the long frame
    frames[2] = sim.capture(moved, 2.0, S, np.random.default_rng(9))
    res = merge_frames(frames)
    truth = scene * 0.5 / S.e_per_dn
    sl = np.s_[100:150, 250:300]
    assert abs((res.linear[sl] - truth[sl]).mean() / truth[sl].mean()) < 0.02
    no_ghost = merge_frames(frames, MergeParams(ghost=False))
    assert (no_ghost.linear[sl] - truth[sl]).mean() / truth[sl].mean() > 0.5


@pytest.mark.parametrize("shift", [(4, -6), (-10, 8), (0, 2)])
def test_alignment_recovers_even_shifts(shift):
    scene = sim.natural_scene(256, 384, S, seed=2)
    frames = sim.bracket(scene, [-1, 0, 1], S, seed=5, shifts=[(0, 0), shift, (0, 0)])
    res = merge_frames(frames)
    assert tuple(res.report.shifts_px[1]) == shift
    assert tuple(res.report.shifts_px[2]) == (0, 0)


@pytest.mark.parametrize("kind", ["wedge", "ramp"])
def test_noise_estimate_is_close(kind):
    # Smooth content only: edges and fine texture read as extra noise to any
    # single-frame estimator (on the real S9 bracket it agreed within 7 % with
    # a frame-to-frame measurement).
    if kind == "wedge":
        scene, _ = sim.wedge_scene(8, 12, 64, -12, 0, S)
    else:
        scene = sim.gradient_scene(512, 768, S, stops=10, texture=0.0)
    f = sim.capture(scene, 0.5, S, np.random.default_rng(1))
    nm = estimate_noise(f.linear(), f.saturation)
    assert 0.85 < nm.g / (1 / S.e_per_dn) < 1.15
    assert 0.8 < nm.s2 / S.read_dn ** 2 < 1.25


def test_encode_dither_is_unbiased():
    x = np.full((200, 200), 3.3, dtype=np.float32)
    f = sim.capture(np.zeros((4, 4)), 1.0, S, np.random.default_rng(0))
    cont = container_for(f, "same")
    out = encode_mosaic(x, cont, dither=True, seed=1).astype(np.float64) - S.black
    assert abs(out.mean() - 3.3) < 0.01
    plain = encode_mosaic(x, cont, dither=False).astype(np.float64) - S.black
    assert np.all(plain == 3.0)


def test_16bit_container_scales_black_and_white():
    f = sim.capture(np.zeros((4, 4)), 1.0, S, np.random.default_rng(0))
    c = container_for(f, "16bit")
    assert c.scale == 4.0 and c.black.max() == 4 * S.black
    assert c.white == 4 * S.black + 4 * (S.white - S.black) <= 65535
