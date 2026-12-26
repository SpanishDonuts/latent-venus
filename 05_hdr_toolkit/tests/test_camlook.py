# SPDX-License-Identifier: MIT
import numpy as np

from venus_hdr.camlook import LensWarp, Lut3D, ToneMatrix


def _texture(h, w, seed=0):
    rng = np.random.default_rng(seed)
    x = rng.random((h // 8 + 2, w // 8 + 2)).astype(np.float32)
    x = np.kron(x, np.ones((8, 8), np.float32))[:h, :w]           # blocky texture, many edges
    return np.repeat((0.02 + 0.5 * x)[..., None], 3, axis=2)


def test_lens_warp_is_recovered():
    h, w = 1000, 1500
    truth = LensWarp(np.array([-0.012, 0.015, -0.006, 0.2, -0.3]), (h, w), 0.0)
    src = _texture(h, w)
    warped = truth.apply(src, (h, w))
    est = LensWarp.measure(src, warped ** (1 / 2.2), tile=96, step=110)
    assert est is not None
    ys, xs = np.mgrid[0:h:50, 0:w:50]
    for wp in (truth, est):          # compare displacement fields, not raw coefficients
        a1, a2, s, ty, tx = wp.coef
        rr = np.hypot(h / 2, w / 2)
        u, v = (xs - w / 2) / rr, (ys - h / 2) / rr
        f = (a1 * (u * u + v * v) + a2 * (u * u + v * v) ** 2 + s) * rr
        wp.field = np.stack([u * f + tx, v * f + ty])
    err = np.abs(est.field - truth.field)
    assert err.mean() < 0.15 and err.max() < 0.5        # px, on shifts of up to ~4 px


def test_tone_matrix_and_lut_learn_a_look():
    rng = np.random.default_rng(1)
    lin = rng.random((200, 300, 3)).astype(np.float32) ** 3 * 0.8
    M = np.array([[1.3, -0.2, -0.1], [-0.1, 1.2, -0.1], [0.0, -0.3, 1.3]])
    look = np.clip(np.einsum("ij,...j->...i", M, lin), 0, None)
    disp = np.clip(look / (look + 0.18), 0, 1) ** 0.8             # a filmic-ish curve on a matrix
    prior = ToneMatrix.fit(lin, disp)
    lut = Lut3D().fit(lin, disp, prior)
    assert np.abs(lut(lin) - disp).mean() < 0.01
    assert np.abs(prior(lin) - disp).mean() < 0.05
