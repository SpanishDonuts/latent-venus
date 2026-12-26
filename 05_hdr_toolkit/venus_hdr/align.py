# SPDX-License-Identifier: MIT
"""Global translation alignment on the 2x2 block grid.

A tripod bracket usually moves by a few pixels at most (mirror-less shutter
shock, a touched tripod). Shifts are estimated on block means by phase
correlation and applied in whole blocks, i.e. even pixel counts, so the CFA
phase never changes and no pixel is resampled. Handheld bursts need
tile-wise alignment, which is not done here.
"""

from __future__ import annotations

import numpy as np


def _hann(n: int) -> np.ndarray:
    return 0.5 - 0.5 * np.cos(2 * np.pi * np.arange(n) / max(n - 1, 1))


def _prep(img: np.ndarray, lo: float, hi: float) -> np.ndarray:
    """Log, then high-pass: smooth ramps and vignetting carry no shift signal."""
    from .bayer import box_mean

    a = np.log(np.clip(img, lo, hi)).astype(np.float32)
    a = a - box_mean(a, 8)
    return (a - a.mean()).astype(np.float64)


def estimate_shift(ref_b: np.ndarray, mov_b: np.ndarray, lo: float, hi: float,
                   max_shift: int = 64, lowpass: float = 0.15) -> tuple[int, int, float]:
    """Return (dy, dx, confidence) in blocks with mov[y+dy, x+dx] ~ ref[y, x].

    Both inputs should be on the same brightness scale; values are clipped
    to [lo, hi] and compared in log space, which ignores any leftover gain.
    confidence is the correlation peak in standard deviations above the mean.
    The whitened cross-power spectrum is low-passed (Gaussian, `lowpass` x
    Nyquist) so that sensor noise, which is white, cannot outvote the scene.
    """
    a = _prep(ref_b, lo, hi)
    b = _prep(mov_b, lo, hi)
    h, w = a.shape
    win = _hann(h)[:, None] * _hann(w)[None, :]
    fa = np.fft.rfft2(a * win)
    fb = np.fft.rfft2(b * win)
    r = fa * np.conj(fb)
    r /= np.abs(r) + 1e-12
    fy = np.fft.fftfreq(h)[:, None]
    fx = np.fft.rfftfreq(w)[None, :]
    r *= np.exp(-(fy ** 2 + fx ** 2) / (2 * (0.5 * lowpass) ** 2))
    corr = np.fft.irfft2(r, s=(h, w))
    ys = np.r_[0 : max_shift + 1, h - max_shift : h] % h
    xs = np.r_[0 : max_shift + 1, w - max_shift : w] % w
    sub = corr[np.ix_(ys, xs)]
    iy, ix = np.unravel_index(np.argmax(sub), sub.shape)
    py, px = int(ys[iy]), int(xs[ix])
    py = py - h if py > h // 2 else py
    px = px - w if px > w // 2 else px
    conf = float((sub[iy, ix] - corr.mean()) / (corr.std() + 1e-12))
    return -py, -px, conf


def residual(ref_b: np.ndarray, mov_b: np.ndarray, dy: int, dx: int, lo: float, hi: float) -> float:
    """Median absolute log difference after applying the shift (lower is better)."""
    from .bayer import take_shifted

    m, ok = take_shifted(mov_b, dy, dx)
    a = np.log(np.clip(ref_b[ok], lo, hi))
    b = np.log(np.clip(m[ok], lo, hi))
    inside = (ref_b[ok] > lo) & (ref_b[ok] < hi)
    if inside.sum() < 100:
        return float("inf")
    return float(np.median(np.abs(a - b)[inside]))
