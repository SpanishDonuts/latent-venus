# SPDX-License-Identifier: MIT
"""Numpy helpers for Bayer mosaics and their 2x2 block grid.

Every Bayer mosaic is handled as a grid of 2x2 blocks (one R, two G, one B
sample). Shifting by whole blocks keeps the CFA phase, and statistics taken
per block compare like with like across frames of the same camera.
"""

from __future__ import annotations

import numpy as np


def even_crop(a: np.ndarray) -> np.ndarray:
    """Crop a mosaic to even height and width."""
    return a[: a.shape[0] // 2 * 2, : a.shape[1] // 2 * 2]


def _as_blocks(a: np.ndarray) -> np.ndarray:
    h, w = a.shape
    return a.reshape(h // 2, 2, w // 2, 2)


def block_mean(a: np.ndarray) -> np.ndarray:
    """Mean of each 2x2 block, as float32 (H/2, W/2)."""
    return _as_blocks(a).mean(axis=(1, 3), dtype=np.float64).astype(np.float32)


def block_max(a: np.ndarray) -> np.ndarray:
    """Maximum of each 2x2 block (H/2, W/2)."""
    return _as_blocks(a).max(axis=(1, 3))


def upsample2(b: np.ndarray) -> np.ndarray:
    """Repeat every block value onto its 2x2 pixels."""
    return np.repeat(np.repeat(b, 2, axis=0), 2, axis=1)


def tile_cfa(values2x2: np.ndarray, shape: tuple[int, int]) -> np.ndarray:
    """Tile a 2x2 per-CFA-position array over a mosaic of the given shape."""
    v = np.asarray(values2x2, dtype=np.float32).reshape(2, 2)
    h, w = shape
    return np.tile(v, (h // 2 + 1, w // 2 + 1))[:h, :w]


def box_mean(a: np.ndarray, r: int) -> np.ndarray:
    """Mean over a (2r+1)x(2r+1) window; edges are reflected."""
    if r <= 0:
        return a.astype(np.float32, copy=True)
    h, w = a.shape
    k = 2 * r + 1
    p = np.pad(a.astype(np.float64), r, mode="reflect")
    s = np.zeros((h + k, w + k), dtype=np.float64)
    np.cumsum(np.cumsum(p, axis=0), axis=1, out=s[1:, 1:])
    tot = s[k:, k:] - s[:-k, k:] - s[k:, :-k] + s[:-k, :-k]
    return (tot / (k * k)).astype(np.float32)


def min_filter3(a: np.ndarray) -> np.ndarray:
    """Minimum over each 3x3 neighbourhood (separable, edges replicated)."""
    p = np.pad(a, 1, mode="edge")
    rows = np.minimum(np.minimum(p[:-2], p[1:-1]), p[2:])
    return np.minimum(np.minimum(rows[:, :-2], rows[:, 1:-1]), rows[:, 2:])


def take_shifted(a: np.ndarray, dy: int, dx: int, fill: float = 0.0):
    """Return (out, valid) with out[y, x] = a[y + dy, x + dx] where in bounds."""
    h, w = a.shape
    out = np.full_like(a, fill)
    valid = np.zeros((h, w), dtype=bool)
    ys, ye = max(0, -dy), min(h, h - dy)
    xs, xe = max(0, -dx), min(w, w - dx)
    if ys < ye and xs < xe:
        out[ys:ye, xs:xe] = a[ys + dy : ye + dy, xs + dx : xe + dx]
        valid[ys:ye, xs:xe] = True
    return out, valid
