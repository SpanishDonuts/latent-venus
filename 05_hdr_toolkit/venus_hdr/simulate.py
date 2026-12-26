# SPDX-License-Identifier: MIT
"""Synthetic scenes and brackets for tests and benches.

The sensor numbers below are assumptions for an IMX410-class full-frame
sensor (the S9's), not measurements: about 50k electrons full well at base
ISO and a few electrons of read noise. Replace them with values measured
from real S9 files (venus_hdr.noise.estimate_noise) when those exist.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .bayer import tile_cfa
from .rawio import RawFrame


@dataclass
class SensorModel:
    black: float = 512.0
    white: float = 16319.0      # S9 14-bit stills (lumix-s9-mod S14 profile)
    e_per_dn: float = 3.2       # assumed; ~50k e- full well over ~15.8k DN
    read_dn: float = 1.6        # assumed read noise, DN rms
    cfa: str = "RGGB"
    channel_gain: tuple[float, float, float] = (0.55, 1.0, 0.70)  # R, G, B response to a grey

    @property
    def saturation(self) -> float:
        return self.white - self.black

    @property
    def full_well_e(self) -> float:
        return self.saturation * self.e_per_dn


S9_14BIT = SensorModel()
S9_12BIT = SensorModel(black=128.0, white=4095.0, e_per_dn=12.6, read_dn=0.9)


def cfa_gain_map(shape, sensor: SensorModel) -> np.ndarray:
    lut = {"R": sensor.channel_gain[0], "G": sensor.channel_gain[1], "B": sensor.channel_gain[2]}
    g2 = np.array([[lut[sensor.cfa[0]], lut[sensor.cfa[1]]], [lut[sensor.cfa[2]], lut[sensor.cfa[3]]]])
    return tile_cfa(g2, shape)


def capture(scene_e: np.ndarray, t: float, sensor: SensorModel, rng: np.random.Generator,
            shift: tuple[int, int] = (0, 0)) -> RawFrame:
    """Expose a mosaic of expected electrons (at t = 1) for relative time t."""
    s = scene_e
    if shift != (0, 0):
        s = np.roll(s, shift, axis=(0, 1))
    lam = np.clip(s * t, 0, 4 * sensor.full_well_e)
    e = rng.poisson(lam).astype(np.float64)
    dn = e / sensor.e_per_dn + rng.normal(0.0, sensor.read_dn, size=e.shape) + sensor.black
    raw = np.clip(np.rint(dn), 0, sensor.white).astype(np.uint16)
    return RawFrame(data=raw, cfa=sensor.cfa, black=np.full((2, 2), sensor.black, dtype=np.float32),
                    white=sensor.white, exposure_time=t, iso=100.0, fnumber=4.0,
                    make="Synthetic", model="IMX410-like")


def bracket(scene_e: np.ndarray, evs, sensor: SensorModel, seed: int = 0, shifts=None) -> list[RawFrame]:
    rng = np.random.default_rng(seed)
    shifts = shifts or [(0, 0)] * len(evs)
    return [capture(scene_e, 2.0 ** ev, sensor, rng, sh) for ev, sh in zip(evs, shifts)]


def gradient_scene(h: int, w: int, sensor: SensorModel, stops: float = 16.0, top: float = 1.0,
                   texture: float = 0.15) -> np.ndarray:
    """Horizontal log ramp over `stops` stops ending at `top` x full well, with a
    periodic texture (a hard case for alignment, an easy one for everything else)."""
    x = np.linspace(-stops, 0.0, w)[None, :]
    base = np.repeat(2.0 ** x, h, axis=0)
    yy, xx = np.mgrid[0:h, 0:w]
    tex = 1.0 + texture * np.sin(xx / 7.0) * np.cos(yy / 11.0)
    lum = base * tex * top * sensor.full_well_e
    return lum * cfa_gain_map((h, w), sensor)


def wedge_scene(rows: int, cols: int, patch: int, stops_lo: float, stops_hi: float,
                sensor: SensorModel, top: float = 1.0) -> tuple[np.ndarray, np.ndarray]:
    """Grid of flat grey patches; returns (scene_e mosaic, patch stop values)."""
    n = rows * cols
    stops = np.linspace(stops_hi, stops_lo, n)
    lum = np.zeros((rows * patch, cols * patch))
    for i, s in enumerate(stops):
        r, c = divmod(i, cols)
        lum[r * patch:(r + 1) * patch, c * patch:(c + 1) * patch] = 2.0 ** s
    lum *= top * sensor.full_well_e
    return lum * cfa_gain_map(lum.shape, sensor), stops


def natural_scene(h: int, w: int, sensor: SensorModel, stops: float = 14.0, top: float = 1.0,
                  shapes: int = 120, grain: float = 0.1, seed: int = 0) -> np.ndarray:
    """Non-periodic test scene: a log ramp under random rectangles and discs.

    Values span about `stops` stops and peak near `top` x full well, so a
    bracket sees clipped highlights, clean mid-tones and noisy shadows.
    `grain` adds per-pixel scene texture (in stops); set it to 0 when testing
    noise estimation, since no single-frame method can tell such texture
    from sensor noise.
    """
    rng = np.random.default_rng(seed)
    logl = np.repeat(np.linspace(-stops * 0.6, 0.0, w)[None, :], h, axis=0)
    yy, xx = np.mgrid[0:h, 0:w]
    for _ in range(shapes):
        v = rng.uniform(-stops * 0.5, stops * 0.3)
        cy, cx = rng.integers(0, h), rng.integers(0, w)
        r = rng.integers(4, max(6, min(h, w) // 6))
        if rng.random() < 0.5:
            m = (np.abs(yy - cy) < r) & (np.abs(xx - cx) < rng.integers(4, r + 5))
        else:
            m = (yy - cy) ** 2 + (xx - cx) ** 2 < r * r
        logl[m] = 0.5 * logl[m] + 0.5 * v
    if grain:
        logl += grain * rng.standard_normal((h, w))
    logl = np.minimum(logl - logl.max(), 0.0)
    lum = 2.0 ** logl * top * sensor.full_well_e
    return lum * cfa_gain_map((h, w), sensor)
