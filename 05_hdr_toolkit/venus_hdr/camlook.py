# SPDX-License-Identifier: MIT
"""Render an RW2 the way the camera renders its own previews.

The S9 bakes its Photo Style and its lens correction into the JPEG previews
inside each RW2. A merge is stored on the reference frame's scale, so the
reference frame's own camera preview shows exactly how the camera would
render the merge's colours and geometry. This module learns both from that
pair (reference raw -> reference preview) and applies them to the merge:

- lens correction: a radial model (r^2, r^4, scale, shift) fitted to the local
  shifts between a LibRaw render and the camera preview (phase correlation on
  a grid of tiles); on P1000294 it leaves 0.13 px of residual (half size)
- colour and tone: a 3x3 matrix plus one tone curve as a prior, refined by a
  25^3 3D LUT fitted on the aligned pair. Fitted on P1000294, it predicts the
  camera previews of P1000293 and P1000295 within 1.5-2.1 levels on average,
  and the camera's RAW Processing of the merge (+2 EV) within 1.8 levels.

numpy + rawpy + Pillow only.
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path

import numpy as np


def _linear_render(path, half: bool) -> np.ndarray:
    import rawpy

    with rawpy.imread(str(path)) as r:
        x = r.postprocess(gamma=(1, 1), no_auto_bright=True, output_bps=16, use_camera_wb=True,
                          half_size=half, user_flip=0)
    return x.astype(np.float32) / 65535


def _big_preview(path) -> tuple[bytes, tuple[int, int]]:
    from .rw2 import root

    d = root(bytearray(Path(path).read_bytes()))
    crop = (d.get(0x2F), d.get(0x30)) if 0x2F in d.tags and 0x30 in d.tags else (0, 0)
    return d.get(0x127), crop


def _blocks(x: np.ndarray, k: int) -> np.ndarray:
    h, w = x.shape[0] // k * k, x.shape[1] // k * k
    return x[:h, :w].reshape(h // k, k, w // k, k, -1).mean(axis=(1, 3))


# ---------------------------------------------------------------- lens warp

def _phase_shift(a: np.ndarray, b: np.ndarray) -> tuple[float, float, float]:
    """Sub-pixel (dy, dx, peak) such that b(y, x) ~ a(y + dy, x + dx)."""
    a = a - a.mean()
    b = b - b.mean()
    win = np.outer(np.hanning(a.shape[0]), np.hanning(a.shape[1]))
    f = np.fft.fft2(b * win) * np.conj(np.fft.fft2(a * win))
    f /= np.abs(f) + 1e-9
    r = np.fft.ifft2(f).real
    i = np.unravel_index(r.argmax(), r.shape)

    def sub(axis):
        n, c = r.shape[axis], i[axis]
        lo, hi = list(i), list(i)
        lo[axis], hi[axis] = (c - 1) % n, (c + 1) % n
        m1, p1, c0 = r[tuple(lo)], r[tuple(hi)], r[i]
        den = m1 - 2 * c0 + p1
        v = c + (0.5 * (m1 - p1) / den if den else 0.0)
        return v if v < n / 2 else v - n

    return -sub(0), -sub(1), float(r.max())


@dataclass
class LensWarp:
    """out(y, x) = src(y + dy, x + dx), with (dy, dx) radial about the frame centre.

    Coefficients are in pixels of the frame it was measured on (`size`).
    """
    coef: np.ndarray            # a1 (r^2), a2 (r^4), s (scale), ty, tx
    size: tuple[int, int]       # (height, width) of the measured frame
    residual_px: float

    @classmethod
    def measure(cls, render: np.ndarray, preview: np.ndarray, tile: int = 128, step: int = 160) -> "LensWarp | None":
        a = np.log(render.mean(-1) + 1e-4)
        b = np.log(np.maximum(preview.mean(-1), 1 / 255) ** 2.2 + 1e-4)
        h, w = b.shape
        pts = []
        for y0 in range(16, h - tile - 16, step):
            for x0 in range(16, w - tile - 16, step):
                dy, dx, q = _phase_shift(a[y0:y0 + tile, x0:x0 + tile], b[y0:y0 + tile, x0:x0 + tile])
                if q > 0.08 and abs(dy) < 24 and abs(dx) < 24:
                    pts.append((y0 + tile / 2, x0 + tile / 2, dy, dx))
        if len(pts) < 24:
            return None
        y, x, dy, dx = np.array(pts).T
        cy, cx, rr = h / 2, w / 2, float(np.hypot(h / 2, w / 2))
        u, v = (x - cx) / rr, (y - cy) / rr
        r2 = u * u + v * v
        z, o = np.zeros_like(u), np.ones_like(u)
        A = np.concatenate([np.stack([u * r2 * rr, u * r2 * r2 * rr, u * rr, z, o], 1),
                            np.stack([v * r2 * rr, v * r2 * r2 * rr, v * rr, o, z], 1)])
        rhs = np.concatenate([dx, dy])
        keep = np.ones(len(rhs), bool)
        for _ in range(3):                       # drop tiles that disagree (moving or flat content)
            coef = np.linalg.lstsq(A[keep], rhs[keep], rcond=None)[0]
            err = np.abs(rhs - A @ coef)
            pair = np.maximum(err[:len(u)], err[len(u):])
            keep = np.tile(pair < max(0.75, 3 * np.median(pair)), 2)
        res = float(np.sqrt(np.mean((rhs - A @ coef)[keep] ** 2)))
        return cls(coef, (h, w), res) if res < 1.0 else None

    def apply(self, img: np.ndarray, out_size: tuple[int, int], offset: tuple[int, int] = (0, 0)) -> np.ndarray:
        """Warp img (any resolution that is a multiple of the measured one) into out_size.
        offset: where the output frame's (0, 0) sits in img, before the warp."""
        a1, a2, s, ty, tx = self.coef
        h, w = self.size
        scale = out_size[0] / h
        cy, cx, rr = h / 2, w / 2, float(np.hypot(h / 2, w / 2))
        H, W = out_size
        out = np.empty((H, W, img.shape[2]), np.float32)
        xs = np.arange(W, dtype=np.float32)
        for y0 in range(0, H, 256):
            ys = np.arange(y0, min(H, y0 + 256), dtype=np.float32)
            Y, X = np.meshgrid(ys, xs, indexing="ij")
            u, v = (X / scale - cx) / rr, (Y / scale - cy) / rr
            r2 = u * u + v * v
            f = (a1 * r2 + a2 * r2 * r2 + s) * rr
            sx = X + scale * (u * f + tx) + offset[1]
            sy = Y + scale * (v * f + ty) + offset[0]
            xi = np.clip(np.floor(sx).astype(np.int32), 0, img.shape[1] - 2)
            yi = np.clip(np.floor(sy).astype(np.int32), 0, img.shape[0] - 2)
            fx = np.clip(sx - xi, 0, 1)[..., None]
            fy = np.clip(sy - yi, 0, 1)[..., None]
            top = img[yi, xi] * (1 - fx) + img[yi, xi + 1] * fx
            bot = img[yi + 1, xi] * (1 - fx) + img[yi + 1, xi + 1] * fx
            out[y0:y0 + len(ys)] = top * (1 - fy) + bot * fy
        return out


# ---------------------------------------------------------------- colour

class ToneMatrix:
    """display = g(M @ linear): one 3x3 matrix, then one tone curve for all channels."""

    def __init__(self, M, xk, yk):
        self.M, self.xk, self.yk = M, xk, yk

    def g(self, y):
        return np.interp(np.log2(np.maximum(y, 1e-6)), self.xk, self.yk)

    def ginv(self, j):
        return 2.0 ** np.interp(j, self.yk, self.xk)

    def __call__(self, lin):
        return self.g(np.einsum("ij,...j->...i", self.M, lin))

    @classmethod
    def fit(cls, lin, disp, iters: int = 12, knots: int = 48) -> "ToneMatrix":
        L, J = lin.reshape(-1, 3), disp.reshape(-1, 3)
        ok = (J.max(1) < 0.96) & (J.min(1) > 0.02) & (L.max(1) < 0.95) & (L.min(1) > 1e-5)
        L, J = L[ok], J[ok]
        M = np.eye(3) * (np.mean(J) / np.mean(np.sqrt(L))) ** 2
        m = None
        for _ in range(iters):
            lx = np.log2(np.maximum(L @ M.T, 1e-6)).ravel()
            jy = J.ravel()
            xk = np.linspace(np.percentile(lx, 0.2), np.percentile(lx, 99.9), knots)
            idx = np.clip(np.searchsorted(xk, lx) - 1, 0, knots - 1)
            yk = np.array([np.median(jy[idx == i]) if np.any(idx == i) else np.nan for i in range(knots)])
            good = ~np.isnan(yk)
            yk = np.maximum.accumulate(np.interp(xk, xk[good], yk[good])) + np.arange(knots) * 1e-5
            xk = np.concatenate([[xk[0] - 8], xk, [xk[-1] + 3]])
            yk = np.concatenate([[0.0], yk, [1.0]])
            m = cls(M, xk, yk)
            T = m.ginv(J)
            w = 1 / np.maximum(T, 1e-4)
            M = np.stack([np.linalg.lstsq(L * w[:, c:c + 1], T[:, c] * w[:, c], rcond=None)[0] for c in range(3)])
        return cls(M, m.xk, m.yk)


class Lut3D:
    """Linear camera RGB -> display RGB, on a log2-spaced N^3 grid (trilinear)."""

    def __init__(self, n: int = 25, lo: float = -13.0, hi: float = 0.5):
        self.n, self.lo, self.hi = n, lo, hi
        self.table = None

    def _grid(self, lin):
        g = np.log2(np.maximum(lin.reshape(-1, 3), 2.0 ** self.lo))
        g = np.clip((g - self.lo) / (self.hi - self.lo), 0, 1) * (self.n - 1)
        i0 = np.minimum(np.floor(g).astype(np.int32), self.n - 2)
        return i0, (g - i0).astype(np.float32)

    def _corners(self, i0, f):
        n = self.n
        for dr in (0, 1):
            for dg in (0, 1):
                for db in (0, 1):
                    w = ((f[:, 0] if dr else 1 - f[:, 0]) * (f[:, 1] if dg else 1 - f[:, 1])
                         * (f[:, 2] if db else 1 - f[:, 2]))
                    yield ((i0[:, 0] + dr) * n + i0[:, 1] + dg) * n + i0[:, 2] + db, w

    def fit(self, lin, disp, prior, strength: float = 5.0) -> "Lut3D":
        """Weighted average of disp per grid node, pulled towards prior where data is thin."""
        n3 = self.n ** 3
        i0, f = self._grid(lin)
        J = disp.reshape(-1, 3)
        acc, wsum = np.zeros((3, n3)), np.zeros(n3)
        for idx, w in self._corners(i0, f):
            wsum += np.bincount(idx, w, n3)
            for c in range(3):
                acc[c] += np.bincount(idx, w * J[:, c], n3)
        t = 2.0 ** (np.arange(self.n) / (self.n - 1) * (self.hi - self.lo) + self.lo)
        nodes = np.stack(np.meshgrid(t, t, t, indexing="ij"), -1).reshape(-1, 3)
        self.table = ((acc.T + strength * prior(nodes)) / (wsum[:, None] + strength)).astype(np.float32)
        return self

    def __call__(self, lin):
        out = np.zeros((lin.size // 3, 3), np.float32)
        i0, f = self._grid(lin)
        for idx, w in self._corners(i0, f):
            out += w[:, None] * self.table[idx]
        return out.reshape(lin.shape)


# ---------------------------------------------------------------- together

@dataclass
class CameraLook:
    warp: LensWarp | None
    lut: Lut3D
    crop: tuple[int, int]               # preview's top-left inside the sensor frame (full size)
    preview_size: tuple[int, int]       # (height, width) of the big preview

    @classmethod
    def learn(cls, template_rw2) -> "CameraLook":
        """Learn the camera's lens correction and look from an RW2 and its own big preview."""
        from PIL import Image

        jpg, crop = _big_preview(template_rw2)
        prev = Image.open(io.BytesIO(jpg)).convert("RGB")
        W, H = prev.size
        J = np.asarray(prev.reduce(2), np.float32) / 255                 # half size
        L = _linear_render(template_rw2, half=True)
        oy, ox = crop[0] // 2, crop[1] // 2
        Lc = L[oy:oy + J.shape[0], ox:ox + J.shape[1]]
        warp = LensWarp.measure(Lc, J)
        if warp is not None:
            Lc = warp.apply(L, J.shape[:2], (oy, ox))
        Ls, Js = _blocks(Lc, 4), _blocks(J, 4)
        prior = ToneMatrix.fit(Ls, Js)
        lut = Lut3D().fit(Ls, Js, prior)
        return cls(warp, lut, crop, (H, W))

    def render(self, rw2_path):
        """The RW2's raw data, rendered like the camera's own big preview (PIL RGB image)."""
        from PIL import Image

        lin = _linear_render(rw2_path, half=False)
        H, W = self.preview_size
        if self.warp is not None:
            lin = self.warp.apply(lin, (H, W), self.crop)
        else:
            lin = lin[self.crop[0]:self.crop[0] + H, self.crop[1]:self.crop[1] + W]
        out = np.empty((H, W, 3), np.uint8)
        for y0 in range(0, H, 500):
            part = self.lut(lin[y0:y0 + 500])
            out[y0:y0 + 500] = np.clip(part * 255 + 0.5, 0, 255).astype(np.uint8)
        return Image.fromarray(out)
