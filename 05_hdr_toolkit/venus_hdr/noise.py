# SPDX-License-Identifier: MIT
"""Estimate the raw noise model variance = g * level + s2 from one frame.

g is the shot-noise slope (DN of variance per DN of signal, i.e. the
conversion gain in DN per electron) and s2 the read-noise variance in DN^2.
The merge only needs these for relative weights, so an estimate within
20-30 % is plenty; a measured profile can be passed in instead.

Method: for each CFA plane, take differences of non-overlapping horizontal
pairs of same-colour pixels (removes the signal, keeps 2x the noise
variance), group them in 8x8 tiles, and keep a low quantile of tile
variances per brightness bin so that texture does not count as noise. The
quantile bias is undone with the Wilson-Hilferty chi-square approximation.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

_Z25 = -0.6744897501960817  # standard normal quantile at p = 0.25


@dataclass
class NoiseModel:
    g: float
    s2: float
    tiles: int = 0

    def variance(self, level):
        return self.g * np.maximum(level, 0) + self.s2


def _chi2_quantile_over_k(k: int, z: float = _Z25) -> float:
    a = 2.0 / (9.0 * k)
    return (1.0 - a + z * np.sqrt(a)) ** 3


def estimate_noise(lin: np.ndarray, saturation: float, tile: int = 8, bins: int = 32) -> NoiseModel:
    """Fit the noise model on a black-subtracted mosaic."""
    levels, variances = [], []
    for oy in (0, 1):
        for ox in (0, 1):
            p = lin[oy::2, ox::2].astype(np.float64)
            a, b = p[:, 0::2], p[:, 1::2]
            w = min(a.shape[1], b.shape[1])
            d = (b[:, :w] - a[:, :w])
            m = 0.5 * (b[:, :w] + a[:, :w])
            mx = np.maximum(b[:, :w], a[:, :w])
            th, tw = d.shape[0] // tile, d.shape[1] // tile
            if th == 0 or tw == 0:
                continue
            sl = (slice(0, th * tile), slice(0, tw * tile))
            shp = (th, tile, tw, tile)
            d4 = d[sl].reshape(shp)
            lv = m[sl].reshape(shp).mean(axis=(1, 3))
            top = mx[sl].reshape(shp).max(axis=(1, 3))
            dv = d4.var(axis=(1, 3), ddof=1) / 2.0
            keep = top < 0.9 * saturation
            levels.append(lv[keep].ravel())
            variances.append(dv[keep].ravel())
    if not levels:
        raise ValueError("frame too small for noise estimation")
    lv = np.concatenate(levels)
    vr = np.concatenate(variances)
    order = np.argsort(lv)
    lv, vr = lv[order], vr[order]
    n = lv.size
    if n < bins * 20:
        bins = max(2, n // 20)
    corr = _chi2_quantile_over_k(tile * tile - 1)
    xs, ys = [], []
    for chunk_l, chunk_v in zip(np.array_split(lv, bins), np.array_split(vr, bins)):
        if chunk_l.size < 20:
            continue
        xs.append(np.median(chunk_l))
        ys.append(np.quantile(chunk_v, 0.25) / corr)
    x, y = np.array(xs), np.array(ys)
    wts = 1.0 / np.maximum(y, 1e-6)
    A = np.stack([x, np.ones_like(x)], axis=1) * wts[:, None]
    (g, s2), *_ = np.linalg.lstsq(A, y * wts, rcond=None)
    if g <= 0:
        g = max(float(np.median(y / np.maximum(x, 1.0))), 1e-4)
    s2 = max(float(s2), 1e-3)
    return NoiseModel(g=float(g), s2=s2, tiles=int(n))
