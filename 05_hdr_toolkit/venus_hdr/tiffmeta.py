# SPDX-License-Identifier: MIT
"""Minimal TIFF/EXIF reader for exposure metadata in RW2 and DNG files.

rawpy (LibRaw) exposes the pixels but not the shutter speed, so this reads
ExposureTime, ISO and FNumber straight from the TIFF structure. Panasonic
RW2 files use the TIFF layout with magic 0x55 instead of 42 and keep the
EXIF block inside the embedded JPEG (tag 0x002E, JpgFromRaw); both cases are
handled. Only what the merge needs is parsed.
"""

from __future__ import annotations

import struct
from pathlib import Path

TAG_EXPOSURE_TIME = 0x829A
TAG_FNUMBER = 0x829D
TAG_ISO = 0x8827
TAG_EXIF_IFD = 0x8769
TAG_SUBIFDS = 0x014A
TAG_PANASONIC_ISO = 0x0017
TAG_PANASONIC_JPG_FROM_RAW = 0x002E

_TYPE_SIZES = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8, 13: 4}


class _Tiff:
    def __init__(self, buf: bytes, base: int = 0):
        self.buf = buf
        self.base = base
        order = buf[base : base + 2]
        if order == b"II":
            self.e = "<"
        elif order == b"MM":
            self.e = ">"
        else:
            raise ValueError("not a TIFF structure")
        (self.first_ifd,) = struct.unpack_from(self.e + "I", buf, base + 4)

    def _u(self, fmt: str, off: int):
        return struct.unpack_from(self.e + fmt, self.buf, self.base + off)

    def read_ifd(self, off: int):
        """Return ({tag: (type, count, value_offset_or_inline_pos)}, next_ifd)."""
        if off <= 0 or self.base + off + 2 > len(self.buf):
            return {}, 0
        (n,) = self._u("H", off)
        tags = {}
        for i in range(n):
            pos = off + 2 + 12 * i
            if self.base + pos + 12 > len(self.buf):
                break
            tag, typ, count = self._u("HHI", pos)
            size = _TYPE_SIZES.get(typ, 1) * count
            data_off = pos + 8 if size <= 4 else self._u("I", pos + 8)[0]
            tags[tag] = (typ, count, data_off)
        nxt_pos = off + 2 + 12 * n
        nxt = self._u("I", nxt_pos)[0] if self.base + nxt_pos + 4 <= len(self.buf) else 0
        return tags, nxt

    def value(self, entry):
        typ, count, off = entry
        if typ in (5, 10):
            fmt = "I" if typ == 5 else "i"
            vals = []
            for i in range(count):
                num, den = self._u(fmt + fmt, off + 8 * i)
                vals.append(num / den if den else 0.0)
            return vals
        if typ == 3:
            return list(self._u(f"{count}H", off))
        if typ == 4:
            return list(self._u(f"{count}I", off))
        if typ in (1, 7):
            return self.buf[self.base + off : self.base + off + count]
        if typ == 2:
            return self.buf[self.base + off : self.base + off + count].split(b"\0")[0].decode("ascii", "replace")
        return None


def _walk(t: _Tiff, out: dict, depth: int = 0) -> None:
    seen = set()
    off = t.first_ifd
    while off and off not in seen and depth < 4:
        seen.add(off)
        tags, nxt = t.read_ifd(off)
        _collect(t, tags, out, depth)
        off = nxt


def _collect(t: _Tiff, tags: dict, out: dict, depth: int) -> None:
    for key, tag in (("exposure_time", TAG_EXPOSURE_TIME), ("fnumber", TAG_FNUMBER), ("iso", TAG_ISO)):
        if tag in tags and out.get(key) is None:
            v = t.value(tags[tag])
            if v:
                out[key] = float(v[0])
    if TAG_PANASONIC_ISO in tags and out.get("iso") is None and tags[TAG_PANASONIC_ISO][0] == 3:
        out["iso_panasonic"] = float(t.value(tags[TAG_PANASONIC_ISO])[0])
    if TAG_EXIF_IFD in tags and depth < 4:
        sub, _ = t.read_ifd(t.value(tags[TAG_EXIF_IFD])[0])
        _collect(t, sub, out, depth + 1)
    if TAG_SUBIFDS in tags and depth < 4:
        for sub_off in t.value(tags[TAG_SUBIFDS]):
            sub, _ = t.read_ifd(sub_off)
            _collect(t, sub, out, depth + 1)
    if TAG_PANASONIC_JPG_FROM_RAW in tags and out.get("exposure_time") is None:
        blob = t.value(tags[TAG_PANASONIC_JPG_FROM_RAW])
        if isinstance(blob, (bytes, bytearray)):
            _from_jpeg(bytes(blob), out)


def _from_jpeg(jpg: bytes, out: dict) -> None:
    i = jpg.find(b"Exif\x00\x00")
    if i < 0:
        return
    try:
        _walk(_Tiff(jpg, i + 6), out, 1)
    except (ValueError, struct.error):
        pass


def read_exposure_info(path: str | Path) -> dict:
    """Return {'exposure_time', 'iso', 'fnumber'} (None where missing)."""
    buf = Path(path).read_bytes()
    out: dict = {"exposure_time": None, "iso": None, "fnumber": None}
    try:
        _walk(_Tiff(buf), out)
    except (ValueError, struct.error):
        return out
    if out.get("iso") is None and "iso_panasonic" in out:
        out["iso"] = out["iso_panasonic"]
    out.pop("iso_panasonic", None)
    return out
