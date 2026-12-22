# SPDX-License-Identifier: MIT
"""Minimal DNG writer for a merged Bayer mosaic.

Writes one uncompressed 16-bit CFA image in IFD 0 with the colour metadata
a raw converter needs (black/white level, CFA pattern, ColorMatrix1,
AsShotNeutral, BaselineExposure). No preview is embedded. The output is
meant for checking merges on a computer (LibRaw/rawpy, RawTherapee,
darktable, Lightroom); the camera-native target is RW2, written later by the
camera itself or by an RW2 rewriter.
"""

from __future__ import annotations

import struct
from fractions import Fraction
from pathlib import Path

import numpy as np

BYTE, ASCII, SHORT, LONG, RATIONAL, SRATIONAL = 1, 2, 3, 4, 5, 10
_CFA_CODES = {"R": 0, "G": 1, "B": 2}


def _rational(x: float, signed: bool) -> tuple[int, int]:
    f = Fraction(float(x)).limit_denominator(1_000_000)
    num, den = f.numerator, f.denominator
    lim = 2**31 - 1 if signed else 2**32 - 1
    while abs(num) > lim or den > 2**32 - 1:
        num //= 2
        den //= 2
    return num, max(den, 1)


def _pack(typ: int, values) -> tuple[int, bytes]:
    if typ == ASCII:
        data = values.encode("ascii") + b"\0"
        return len(data), data
    vals = list(values) if np.iterable(values) and not isinstance(values, (bytes, str)) else [values]
    if typ == BYTE:
        return len(vals), bytes(int(v) & 0xFF for v in vals)
    if typ == SHORT:
        return len(vals), struct.pack(f"<{len(vals)}H", *[int(v) for v in vals])
    if typ == LONG:
        return len(vals), struct.pack(f"<{len(vals)}I", *[int(v) for v in vals])
    if typ in (RATIONAL, SRATIONAL):
        fmt = "i" if typ == SRATIONAL else "I"
        parts = []
        for v in vals:
            parts.append(struct.pack("<" + fmt + fmt, *_rational(v, typ == SRATIONAL)))
        return len(vals), b"".join(parts)
    raise ValueError(f"unsupported TIFF type {typ}")


def build_tiff(entries: list[tuple[int, int, object]], image: bytes | None = None,
               image_offset_tag: int | None = None) -> bytes:
    """Build a little-endian single-IFD TIFF.

    entries: (tag, type, value). If image is given, its offset is written
    into the LONG entry whose tag is image_offset_tag (value is ignored).
    """
    packed = sorted(((tag, typ, *_pack(typ, val)) for tag, typ, val in entries), key=lambda e: e[0])
    n = len(packed)
    ifd_off = 8
    data_off = ifd_off + 2 + 12 * n + 4
    blobs = []
    cursor = data_off
    placed = []
    for tag, typ, count, data in packed:
        if len(data) > 4:
            if cursor % 2:
                blobs.append(b"\0")
                cursor += 1
            placed.append((tag, typ, count, struct.pack("<I", cursor)))
            blobs.append(data)
            cursor += len(data)
        else:
            placed.append((tag, typ, count, data.ljust(4, b"\0")))
    pad = (-cursor) % 16
    image_off = cursor + pad
    out = bytearray(b"II*\0" + struct.pack("<I", ifd_off) + struct.pack("<H", n))
    for tag, typ, count, field in placed:
        if image is not None and tag == image_offset_tag:
            field = struct.pack("<I", image_off)
        out += struct.pack("<HHI", tag, typ, count) + field
    out += struct.pack("<I", 0)
    out += b"".join(blobs)
    if image is not None:
        out += b"\0" * pad + image
    return bytes(out)


def write_dng(path: str | Path, mosaic: np.ndarray, cfa: str, black, white: int,
              color_matrix=None, as_shot_neutral=None, baseline_exposure: float = 0.0,
              make: str = "Unknown", model: str = "Unknown", exposure_time: float | None = None,
              iso: float | None = None, software: str = "venus_hdr") -> None:
    """Write a 16-bit uncompressed CFA DNG.

    mosaic: (H, W) integer array. cfa: 4 letters for the 2x2 pattern in
    row-major order, e.g. "RGGB". black: scalar or 2x2 per CFA position.
    color_matrix: 3x3 XYZ(D65) -> camera matrix (rawpy rgb_xyz_matrix[:3]).
    as_shot_neutral: camera RGB of a neutral, e.g. 1 / white-balance gains.
    """
    m = np.ascontiguousarray(np.clip(mosaic, 0, 65535).astype("<u2"))
    h, w = m.shape
    cfa = cfa.upper()
    if len(cfa) != 4 or any(c not in _CFA_CODES for c in cfa):
        raise ValueError(f"bad CFA pattern {cfa!r}")
    b = np.broadcast_to(np.asarray(black, dtype=np.float64), (2, 2)).ravel()
    if color_matrix is None:
        color_matrix = np.eye(3)
    cm = np.asarray(color_matrix, dtype=np.float64).reshape(3, 3)
    if as_shot_neutral is None:
        as_shot_neutral = (1.0, 1.0, 1.0)
    unique = f"{make} {model}".strip()
    entries = [
        (254, LONG, 0),                       # NewSubfileType: main image
        (256, LONG, w),
        (257, LONG, h),
        (258, SHORT, 16),
        (259, SHORT, 1),                      # no compression
        (262, SHORT, 32803),                  # CFA
        (271, ASCII, make),
        (272, ASCII, model),
        (273, LONG, 0),                       # StripOffsets, patched below
        (274, SHORT, 1),
        (277, SHORT, 1),
        (278, LONG, h),
        (279, LONG, m.nbytes),
        (284, SHORT, 1),
        (305, ASCII, software),
        (33421, SHORT, (2, 2)),               # CFARepeatPatternDim
        (33422, BYTE, [_CFA_CODES[c] for c in cfa]),
        (50706, BYTE, (1, 4, 0, 0)),          # DNGVersion
        (50707, BYTE, (1, 1, 0, 0)),          # DNGBackwardVersion
        (50708, ASCII, unique),               # UniqueCameraModel
        (50710, BYTE, (0, 1, 2)),             # CFAPlaneColor
        (50711, SHORT, 1),                    # CFALayout
        (50713, SHORT, (2, 2)),               # BlackLevelRepeatDim
        (50714, RATIONAL, list(b)),           # BlackLevel
        (50717, LONG, int(white)),            # WhiteLevel
        (50721, SRATIONAL, list(cm.ravel())), # ColorMatrix1
        (50728, RATIONAL, list(as_shot_neutral)),
        (50730, SRATIONAL, float(baseline_exposure)),
        (50778, SHORT, 21),                   # CalibrationIlluminant1 = D65
    ]
    if exposure_time:
        entries.append((33434, RATIONAL, float(exposure_time)))
    if iso:
        entries.append((34855, SHORT, int(round(iso))))
    Path(path).write_bytes(build_tiff(entries, m.tobytes(), image_offset_tag=273))
