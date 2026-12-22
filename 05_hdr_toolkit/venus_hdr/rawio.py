# SPDX-License-Identifier: MIT
"""Load raw frames (RW2, DNG, anything LibRaw reads) into RawFrame objects."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .bayer import even_crop
from .tiffmeta import read_exposure_info


@dataclass
class RawFrame:
    """One Bayer frame and the metadata the merge needs.

    data   : (H, W) uint16 mosaic, visible area, even-cropped
    cfa    : 4 letters, row-major 2x2 pattern, e.g. "RGGB"
    black  : (2, 2) black level per CFA position (DN)
    white  : saturation level (DN, absolute, black included)
    """

    data: np.ndarray
    cfa: str
    black: np.ndarray
    white: float
    exposure_time: float | None = None
    iso: float | None = None
    fnumber: float | None = None
    wb: tuple[float, float, float] | None = None
    color_matrix: np.ndarray | None = None
    make: str = "Unknown"
    model: str = "Unknown"
    path: str | None = None
    extra: dict = field(default_factory=dict)

    @property
    def saturation(self) -> float:
        """Usable range above black (DN)."""
        return float(self.white - self.black.max())

    def linear(self) -> np.ndarray:
        """Black-subtracted float32 mosaic (values below black are kept)."""
        from .bayer import tile_cfa

        return self.data.astype(np.float32) - tile_cfa(self.black, self.data.shape)



def load_raw(path: str | Path) -> RawFrame:
    """Read a raw file with rawpy and its exposure metadata with tiffmeta."""
    import rawpy  # optional dependency, only needed for real files

    path = str(path)
    with rawpy.imread(path) as raw:
        data = even_crop(raw.raw_image_visible.copy())
        desc = raw.color_desc.decode("ascii")
        pat = raw.raw_pattern
        cfa = "".join(desc[int(pat[y, x])] for y in range(2) for x in range(2))
        cfa = cfa.replace("g", "G")
        blk = np.array(raw.black_level_per_channel, dtype=np.float32)
        black = np.array([[blk[int(pat[y, x])] for x in range(2)] for y in range(2)], dtype=np.float32)
        white = float(raw.white_level)
        wb = tuple(float(v) for v in raw.camera_whitebalance[:3])
        cm = np.array(raw.rgb_xyz_matrix[:3], dtype=np.float64)
    meta = read_exposure_info(path)
    frame = RawFrame(
        data=data, cfa=cfa, black=black, white=white,
        exposure_time=meta.get("exposure_time"), iso=meta.get("iso"), fnumber=meta.get("fnumber"),
        wb=wb if all(v > 0 for v in wb) else None,
        color_matrix=cm if np.any(cm) else None,
        path=path,
    )
    return frame


def as_shot_neutral(frame: RawFrame) -> tuple[float, float, float]:
    """DNG AsShotNeutral from the frame's white-balance multipliers."""
    if not frame.wb:
        return (1.0, 1.0, 1.0)
    r, g, b = frame.wb
    return (g / r, 1.0, g / b)
