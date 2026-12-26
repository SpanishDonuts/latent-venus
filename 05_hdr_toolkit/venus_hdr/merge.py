# SPDX-License-Identifier: MIT
"""Noise-weighted merge of an exposure bracket on the Bayer data.

The result is a linear mosaic on the scale of the shortest exposure, so it
keeps that frame's highlights and gains the longer frames' clean shadows.
Steps, all on the 2x2 block grid except the final weighted sum:

1. Order frames by brightness; the darkest is the reference (output scale,
   motion reference, never shifted).
2. Align the other frames to it in whole blocks (optional).
3. Measure each exposure ratio from the pixels, chaining neighbours in the
   bracket, instead of trusting EXIF shutter values.
4. Soft clip mask per block: full weight below clip_lo x saturation, none
   above clip_hi, widened by one block so demosaicing never mixes clipped
   samples in.
5. Inverse-variance weights from the noise model,
   w_i = mask_i * k_i^2 / (g * k_i * x + s2),
   with x a smoothed preliminary estimate so weights do not correlate with
   each pixel's own noise (that would bias shadows).
6. Ghost test against the reference with a noise-aware z score; frames that
   disagree beyond the noise are faded out locally.
7. Weighted mean of the scaled frames, per pixel.

Encoding back to integers adds +-0.5 DN uniform dither before rounding so
deep shadows carry no quantisation steps or bias.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

import numpy as np

from .align import estimate_shift, residual
from .bayer import block_max, block_mean, box_mean, min_filter3, take_shifted, tile_cfa, upsample2
from .noise import NoiseModel, estimate_noise
from .rawio import RawFrame


@dataclass
class MergeParams:
    align: bool = True
    max_shift: int = 64          # blocks (2 px each)
    min_align_confidence: float = 12.0  # correlation peak in std devs; below it, stay put
    clip_lo: float = 0.80        # fraction of saturation where weight starts to fall
    clip_hi: float = 0.95        # fraction of saturation where weight reaches 0
    ghost: bool = True
    ghost_radius: int = 2        # blocks; 5x5 blocks = 100 pixels per comparison
    ghost_z_lo: float = 3.0
    ghost_z_hi: float = 6.0
    ghost_rel_tol: float = 0.02  # allowed relative mismatch (ratio error, flicker)
    noise: tuple[float, float] | None = None  # (g, s2) in raw DN, else estimated
    min_ratio_blocks: int = 500


@dataclass
class MergeReport:
    order: list[int] = field(default_factory=list)
    reference: int = 0
    ratios: list[float] = field(default_factory=list)
    black_offsets: list[float] = field(default_factory=list)
    exif_ratios: list[float | None] = field(default_factory=list)
    shifts_px: list[tuple[int, int]] = field(default_factory=list)
    align_confidence: list[float | None] = field(default_factory=list)
    noise_g: float = 0.0
    noise_s2: float = 0.0
    weight_share: list[float] = field(default_factory=list)
    clipped_fraction: list[float] = field(default_factory=list)
    ghost_fraction: list[float] = field(default_factory=list)
    shadow_gain_vs_reference_stops: float = 0.0
    shadow_gain_vs_middle_stops: float = 0.0
    highlight_gain_vs_middle_stops: float = 0.0

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class MergeResult:
    linear: np.ndarray            # float32 mosaic, black-subtracted, reference DN
    report: MergeReport
    weights: np.ndarray | None = None  # (n, H/2, W/2) normalised block weights


def _exposure_value(f: RawFrame) -> float | None:
    if not f.exposure_time:
        return None
    v = f.exposure_time
    if f.iso:
        v *= f.iso
    if f.fnumber:
        v /= f.fnumber ** 2
    return v


def estimate_ratio(b_long, m_long, sat_long, b_short, m_short, sat_short, valid, g, s2,
                   min_blocks: int = 500) -> tuple[float, float]:
    """Fit b_long = k * b_short + c on static blocks unclipped in both frames.

    k is the exposure ratio. c (in b_long DN) absorbs a black-level mismatch
    between the frames; the S9's 12-bit files show 0.4 to 1.7 DN. k comes
    from a ratio of sums over bright blocks, c from the mean residual over
    dark ones; both are unbiased under zero-mean noise. Blocks that disagree
    beyond the noise (moving objects) are dropped first.
    """
    ok = valid & (m_long < 0.85 * sat_long) & (m_short < 0.85 * sat_short)
    sd_short = np.sqrt((g * np.maximum(b_short, 0) + s2) / 4.0)
    for k_sigma in (20.0, 8.0, 3.0):
        hi = ok & (b_short > k_sigma * sd_short) & (b_short > 1e-4 * sat_short)
        if hi.sum() >= min_blocks:
            break
    if hi.sum() < 16:
        raise ValueError("not enough overlapping unclipped pixels to measure the exposure ratio")
    k = float(np.median(b_long[hi] / b_short[hi]))
    # drop blocks that disagree beyond noise + 5 % (motion, flicker bands)
    resid = b_long - k * b_short
    sd = np.sqrt((g * np.maximum(b_long, 0) + s2) / 4.0 + k * k * sd_short ** 2)
    inl = ok & (np.abs(resid) < 6.0 * sd + 0.05 * k * np.abs(b_short))
    # select dark/bright by a smoothed level so selection does not follow the noise
    lvl = box_mean(b_short, 4)
    dark = inl & (lvl < max(30.0 * np.sqrt(s2), 0.005 * sat_short))
    bright = inl & (lvl > 20.0 * np.sqrt(s2))
    if bright.sum() < 16:
        bright = inl
    c = 0.0
    bl, bs = b_long.astype(np.float64), b_short.astype(np.float64)
    for _ in range(4):
        k = float((bl[bright] - c).sum() / max(bs[bright].sum(), 1e-9))
        if dark.sum() >= min_blocks:
            c = float((bl[dark] - k * bs[dark]).mean())
    return k, c


def _calibrate_z(z: np.ndarray, level: np.ndarray, usable: np.ndarray, bins: int = 16) -> np.ndarray:
    """Rescale z so that its median is that of a standard normal, per brightness bin.

    Most of a bracket is static, so |z| there should follow a half-normal
    (median 0.674). Real raw noise is spatially correlated (the S9's 12-bit
    files show about 0.27 between same-colour neighbours), which makes the
    textbook variance of a box mean too small; this measures the excess
    instead of guessing it. Scales never go below 1, so true motion still
    stands out.
    """
    if usable.sum() < 1000:
        return z
    lv = level[usable]
    edges = np.quantile(lv, np.linspace(0, 1, bins + 1))
    edges[-1] = np.inf
    idx = np.clip(np.searchsorted(edges, level, side="right") - 1, 0, bins - 1)
    scale = np.ones(bins, dtype=np.float32)
    zu, iu = z[usable], idx[usable]
    for b in range(bins):
        sel = zu[iu == b]
        if sel.size > 200:
            scale[b] = max(1.0, float(np.median(sel)) / 0.6745)
    return z / scale[idx]


def merge_frames(frames: list[RawFrame], params: MergeParams | None = None,
                 keep_weights: bool = False) -> MergeResult:
    p = params or MergeParams()
    n = len(frames)
    if n < 2:
        raise ValueError("need at least two frames")
    shape = frames[0].data.shape
    for f in frames:
        if f.data.shape != shape or f.cfa != frames[0].cfa:
            raise ValueError("frames differ in size or CFA pattern")

    lin = [f.linear() for f in frames]
    sat = [f.saturation for f in frames]
    blk = [block_mean(a) for a in lin]
    bmx = [block_max(a) for a in lin]
    valid = [np.ones(blk[0].shape, dtype=bool) for _ in range(n)]

    # 1. order by brightness (robust to clipping: clip every frame at its own 95 %)
    bright = [float(np.mean(np.minimum(b, 0.95 * s))) for b, s in zip(blk, sat)]
    order = [int(i) for i in np.argsort(bright)]
    ref = order[0]

    noise = NoiseModel(*p.noise) if p.noise else estimate_noise(lin[ref], sat[ref])
    g, s2 = noise.g, noise.s2

    # 2. alignment
    shifts = [(0, 0)] * n
    conf: list[float | None] = [None] * n
    if p.align:
        for i in order[1:]:
            both = (bmx[i] < 0.85 * sat[i]) & (blk[ref] > 3 * np.sqrt(s2))
            k_rough = float(blk[i][both].sum() / max(blk[ref][both].sum(), 1e-6)) if both.any() else bright[i] / max(bright[ref], 1e-6)
            k_rough = max(k_rough, 1e-3)
            lo = max(3.0 * np.sqrt(s2), 1e-4 * sat[ref])
            hi = 0.9 * sat[i] / k_rough
            hi = max(hi, lo * 2)
            mov = blk[i] / k_rough
            dy, dx, c = estimate_shift(blk[ref], mov, lo, hi, p.max_shift)
            # keep the camera still unless the shift clearly fits better
            if c < p.min_align_confidence:
                dy, dx = 0, 0
            if (dy, dx) != (0, 0):
                r_shift = residual(blk[ref], mov, dy, dx, lo, hi)
                r_zero = residual(blk[ref], mov, 0, 0, lo, hi)
                if not r_shift < 0.97 * r_zero:
                    dy, dx = 0, 0
            conf[i] = c
            if (dy, dx) != (0, 0):
                shifts[i] = (2 * dy, 2 * dx)
                lin[i], _ = take_shifted(lin[i], 2 * dy, 2 * dx)
                blk[i], valid[i] = take_shifted(blk[i], dy, dx)
                bmx[i], _ = take_shifted(bmx[i], dy, dx, fill=np.inf)

    # 3. exposure ratios, chained through the bracket
    # Fit frame_i = r * (prev - off_prev) + off_i, so frame_i - off_i = k_i * ref.
    k = [1.0] * n
    off = [0.0] * n
    prev = ref
    for i in order[1:]:
        r, off[i] = estimate_ratio(blk[i], bmx[i], sat[i], blk[prev] - np.float32(off[prev]), bmx[prev],
                                   sat[prev], valid[i] & valid[prev], g, s2, p.min_ratio_blocks)
        k[i] = k[prev] * r
        prev = i
    # remove each frame's black-level mismatch (frame DN) before anything else uses it
    for i in order[1:]:
        lin[i] = lin[i] - np.float32(off[i])
        blk[i] = blk[i] - np.float32(off[i])
    ev_ref = _exposure_value(frames[ref])
    exif = [(_exposure_value(f) / ev_ref) if (ev_ref and _exposure_value(f)) else None for f in frames]

    # 4. soft clip masks
    span = max(p.clip_hi - p.clip_lo, 1e-6)
    cw = []
    for i in range(n):
        c = np.clip((p.clip_hi * sat[i] - bmx[i]) / (span * sat[i]), 0.0, 1.0).astype(np.float32)
        c = min_filter3(c) * valid[i]
        cw.append(c)

    # 5. noise-optimal weights from a smoothed preliminary estimate
    xb = [blk[i] / k[i] for i in range(n)]
    w0 = [cw[i] * k[i] ** 2 for i in range(n)]
    s0 = np.sum(w0, axis=0)
    x0 = np.where(s0 > 0, np.sum([w0[i] * xb[i] for i in range(n)], axis=0) / np.maximum(s0, 1e-12), xb[ref])
    x0s = np.maximum(box_mean(x0, 2), 0.0)
    var = [(g * k[i] * x0s + s2) / k[i] ** 2 for i in range(n)]
    w = [cw[i] / var[i] for i in range(n)]

    # 6. ghost rejection against the reference
    ghost_frac = [0.0] * n
    if p.ghost:
        r_ = p.ghost_radius
        area = (2 * r_ + 1) ** 2
        for i in order[1:]:
            m = ((cw[i] > 0) & (cw[ref] > 0)).astype(np.float32)
            frac = box_mean(m, r_)
            diff = box_mean(m * (xb[i] - xb[ref]), r_) / np.maximum(frac, 1e-6)
            n_eff = np.maximum(4.0 * area * frac, 1.0)
            vd = (var[i] + var[ref]) / n_eff + (p.ghost_rel_tol * x0s) ** 2
            z = np.abs(diff) / np.sqrt(vd)
            z = _calibrate_z(z, x0s, (cw[i] > 0.5) & (cw[ref] > 0.5))
            gw = np.clip((p.ghost_z_hi - z) / (p.ghost_z_hi - p.ghost_z_lo), 0.0, 1.0)
            gw = np.where(cw[ref] > 0, gw, 1.0).astype(np.float32)
            gw = min_filter3(gw)
            usable = cw[i] > 0.5
            ghost_frac[i] = float(((gw < 0.5) & usable).sum() / max(usable.sum(), 1))
            w[i] = w[i] * gw

    tot = np.sum(w, axis=0)
    empty = tot <= 0
    if empty.any():
        w[ref] = np.where(empty, 1.0, w[ref])
        tot = np.sum(w, axis=0)
    wn = [wi / tot for wi in w]

    # 7. weighted mean at pixel level
    out = np.zeros(shape, dtype=np.float32)
    for i in range(n):
        out += upsample2(wn[i].astype(np.float32)) * (lin[i] / np.float32(k[i]))

    mid = order[n // 2] if n % 2 else order[n // 2 - 1]
    ksq = float(sum(ki ** 2 for ki in k))
    rep = MergeReport(
        order=order, reference=ref, ratios=[float(x) for x in k], black_offsets=[float(x) for x in off],
        exif_ratios=exif,
        shifts_px=shifts, align_confidence=conf, noise_g=g, noise_s2=s2,
        weight_share=[float(x.mean()) for x in wn],
        clipped_fraction=[float((c < 1).mean()) for c in cw],
        ghost_fraction=ghost_frac,
        shadow_gain_vs_reference_stops=0.5 * np.log2(ksq),
        shadow_gain_vs_middle_stops=0.5 * np.log2(ksq) - np.log2(k[mid]),
        highlight_gain_vs_middle_stops=float(np.log2(k[mid])),
    )
    return MergeResult(linear=out, report=rep, weights=np.stack(wn) if keep_weights else None)


@dataclass
class Container:
    black: np.ndarray   # (2, 2)
    white: float
    scale: float


def container_for(ref: RawFrame, kind: str = "same", black=None, white=None) -> Container:
    """Output container.

    same : the reference frame's own black/white (what the camera's RW2
           writer would hold)
    16bit: same black/white scaled by the largest power of two that fits
           in 16 bits (for DNG; keeps the merged shadows' extra precision)
    custom: give black (scalar or 2x2) and white
    """
    sat = ref.saturation
    if kind == "same":
        return Container(ref.black.astype(np.float32), float(ref.white), 1.0)
    if kind == "16bit":
        s = float(2 ** np.floor(np.log2(65535.0 / ref.white)))
        return Container((ref.black * s).astype(np.float32), float(ref.black.max() * s + sat * s), s)
    if kind == "custom":
        b = np.broadcast_to(np.asarray(black, dtype=np.float32), (2, 2)).copy()
        return Container(b, float(white), float((white - b.max()) / sat))
    raise ValueError(kind)


def encode_mosaic(linear: np.ndarray, cont: Container, dither: bool = True, seed: int | None = 0) -> np.ndarray:
    """Scale, add black, dither by +-0.5 DN, round, clip to [0, white]."""
    y = linear * np.float32(cont.scale) + tile_cfa(cont.black, linear.shape)
    if dither:
        rng = np.random.default_rng(seed)
        y += rng.random(y.shape, dtype=np.float32) - np.float32(0.5)
    return np.clip(np.rint(y), 0, cont.white).astype(np.uint16)
