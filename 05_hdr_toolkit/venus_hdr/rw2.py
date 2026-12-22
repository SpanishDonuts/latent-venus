# SPDX-License-Identifier: MIT
"""Rewrite the raw data of a Panasonic RW2 (RawFormat 8, as the S9 writes it).

The template RW2 (normally the bracket's reference frame) supplies every
tag, the MakerNote, the lens tables and the codec parameters. Only the
encoded stripes change, plus optionally the two embedded JPEG previews.

What the S9 does, measured on P1000294.RW2 (12-bit):
- RawFormat (tag 0x2D) 8, two stripes 3168 + 2848 px wide, 4016 rows,
  identity linearisation (0x39/0x3A), predictor tags 0x41 all zero
- each stripe is delta + Huffman coded (Huffman table in tag 0x40) and carries
  4 extra rows of zeros below the declared height
- stripes are 32-byte aligned (offsets in 0x44, exact bit counts in 0x46,
  0x118 = first stripe) and the file is padded to 512 bytes
- the 1920x1280 preview (0x2E) carries the EXIF APP1 block with a 160x120
  thumbnail; the 6000x4000 preview (0x127) has no APP segments; both sit
  before the raw data, 512-byte aligned
- tag 0x64 points to a small IFD whose tag 0x122 holds the file's own size
  in bytes. Playback ignores it, but RAW Processing refuses a file whose
  size does not match (seen on camera, 2026-12-22)

Encoding uses Lumet's MIT Pana8 encoder (third_party/lumet), which with the
camera's table, stripes and zero rows reproduces the camera's raw data byte
for byte.
"""

from __future__ import annotations

import io
import os
import struct
import subprocess
import tempfile
from pathlib import Path

import numpy as np

_SIZES = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 7: 1, 9: 4, 10: 8, 11: 4, 12: 8}
ENCODER_ENV = "VENUS_PANA8_ENCODER"


class IFD:
    """Minimal little-endian IFD view on a mutable buffer."""

    def __init__(self, buf: bytearray, start: int, base: int = 0):
        self.b, self.base, self.tags = buf, base, {}
        n = struct.unpack_from("<H", buf, start)[0]
        if n > 1000 or start + 2 + 12 * n + 4 > len(buf):
            raise ValueError("bad IFD")
        for i in range(n):
            e = start + 2 + 12 * i
            t, typ, c, v = struct.unpack_from("<HHII", buf, e)
            size = _SIZES.get(typ, 1) * c
            self.tags[t] = (e, typ, c, e + 8 if size <= 4 else base + v, size)
        self.next = struct.unpack_from("<I", buf, start + 2 + 12 * n)[0]

    def get(self, t):
        e, typ, c, p, size = self.tags[t]
        if typ in (3, 4) and c == 1:
            return struct.unpack_from("<" + {3: "H", 4: "I"}[typ], self.b, p)[0]
        return bytes(self.b[p:p + size])

    def set_int(self, t, value: int):
        e, typ, c, p, size = self.tags[t]
        if typ not in (3, 4) or c != 1:
            raise ValueError(f"tag {t:#x} is not a single integer")
        struct.pack_into("<" + {3: "H", 4: "I"}[typ], self.b, p, int(value))

    def array(self, t, fmt: str):
        """Panasonic counted arrays: uint16 count, then values."""
        v = self.get(t)
        n = struct.unpack_from("<H", v)[0]
        return list(struct.unpack_from("<" + fmt * n, v, 2))

    def set_array(self, t, fmt: str, values):
        e, typ, c, p, size = self.tags[t]
        n = struct.unpack_from("<H", self.b, p)[0]
        if n != len(values):
            raise ValueError(f"tag {t:#x}: {len(values)} values for {n} slots")
        struct.pack_into("<" + fmt * n, self.b, p + 2, *values)

    def blob_pointer(self, t, offset: int, size: int):
        e, typ, _, _, _ = self.tags[t]
        if typ != 7:
            raise ValueError(f"tag {t:#x} is not a blob")
        struct.pack_into("<II", self.b, e + 4, size, offset - self.base)


def root(buf: bytearray, base: int = 0) -> IFD:
    return IFD(buf, base + struct.unpack_from("<I", buf, base + 4)[0], base)


def codec_layout(d: IFD) -> dict:
    """Check the template is a RawFormat 8 file this writer understands."""
    if d.get(0x2D) != 8:
        raise ValueError("not Panasonic RawFormat 8")
    if d.get(0x3B) != 65535 or any(d.get(t) for t in range(0x3C, 0x40)) or any(d.array(0x41, "H")):
        raise ValueError("unsupported Pana8 prediction mode")
    if any(v & 31 for v in d.array(0x39, "I")) or any(d.array(0x3A, "I")):
        raise ValueError("non-identity Pana8 linearisation")
    widths, lefts, heights = d.array(0x47, "H"), d.array(0x45, "I"), d.array(0x48, "H")
    w, h = d.get(0x2), d.get(0x3)
    if sum(widths) != w or any(x != h for x in heights) or lefts != [sum(widths[:i]) for i in range(len(widths))]:
        raise ValueError("unexpected stripe layout")
    return {"width": w, "height": h, "bits": d.get(0xA), "widths": widths, "lefts": lefts,
            "huffman": d.array(0x40, "I")}


def size_tag(d: IFD) -> IFD | None:
    """The IFD (pointed to by tag 0x64) whose tag 0x122 is the file size, if present."""
    if 0x64 not in d.tags:
        return None
    sub = IFD(d.b, d.get(0x64))
    return sub if 0x122 in sub.tags else None


def find_encoder() -> Path:
    here = Path(__file__).resolve().parents[1] / "third_party" / "lumet" / "encode_pana8"
    for cand in (os.environ.get(ENCODER_ENV), str(here)):
        if cand and Path(cand).is_file():
            return Path(cand)
    raise FileNotFoundError(
        "Pana8 encoder not built: c++ -std=c++17 -O3 -pthread third_party/lumet/encode_pana8.cpp "
        f"-o third_party/lumet/encode_pana8 (or set {ENCODER_ENV})")


def encode_stripes(mosaic: np.ndarray, layout: dict, extra_rows: int = 4) -> list[tuple[bytes, int]]:
    """Return [(stripe bytes, exact bit count)] for a (height, width) uint16 mosaic."""
    h, w = mosaic.shape
    if (w, h) != (layout["width"], layout["height"]):
        raise ValueError(f"mosaic {w}x{h} does not match template {layout['width']}x{layout['height']}")
    if mosaic.max() >= (1 << layout["bits"]):
        raise ValueError(f"mosaic exceeds {layout['bits']} bits")
    full = np.concatenate([mosaic, np.zeros((extra_rows, w), dtype=np.uint16)]) if extra_rows else mosaic
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        (tmp / "huff.txt").write_text("".join(f"{v & 65535} {v >> 16}\n" for v in layout["huffman"]))
        (tmp / "params.txt").write_text(f"{w} {h + extra_rows}\n{len(layout['widths'])}\n" +
                                        "".join(f"{l} {s}\n" for l, s in zip(layout["lefts"], layout["widths"])))
        np.ascontiguousarray(full, dtype="<u2").tofile(tmp / "mosaic.u16")
        outs = []
        for i in range(len(layout["widths"])):
            outs += [tmp / f"{i}.bin", tmp / f"{i}.bits"]
        r = subprocess.run([str(find_encoder()), "--encode", str(tmp / "mosaic.u16"), str(tmp / "params.txt"),
                            str(tmp / "huff.txt"), *map(str, outs)], capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError("Pana8 encoder failed: " + r.stderr.strip())
        res = []
        for i in range(len(layout["widths"])):
            nbits = int((tmp / f"{i}.bits").read_text())
            res.append(((tmp / f"{i}.bin").read_bytes()[: (nbits + 7) // 8], nbits))
    return res


def _pad(b: bytearray, align: int) -> None:
    b.extend(b"\0" * ((-len(b)) % align))


def replace_thumbnail(app1: bytes, image) -> bytes:
    """Swap the 160x120 thumbnail inside an EXIF APP1 payload (in place, same space)."""
    buf = bytearray(app1)
    if buf[:6] != b"Exif\0\0":
        return bytes(buf)
    d0 = root(buf, 6)
    if not d0.next:
        return bytes(buf)
    d1 = IFD(buf, 6 + d0.next, 6)
    if 0x201 not in d1.tags or 0x202 not in d1.tags:
        return bytes(buf)
    start, limit = 6 + d1.get(0x201), d1.get(0x202)
    thumb = image.copy()
    thumb.thumbnail((160, 120))
    for q in (85, 75, 65, 55, 45, 35, 25):
        out = io.BytesIO()
        thumb.save(out, format="JPEG", quality=q)
        data = out.getvalue()
        if len(data) <= limit:
            break
    else:
        return bytes(buf)
    buf[start:start + limit] = data + b"\0" * (limit - len(data))
    d1.set_int(0x202, len(data))
    return bytes(buf)


def _jpeg_segments(jpg: bytes):
    i, segs = 2, []
    while i + 4 <= len(jpg) and jpg[i] == 0xFF and jpg[i + 1] not in (0xDA, 0xD9):
        n = struct.unpack(">H", jpg[i + 2:i + 4])[0]
        segs.append((jpg[i + 1], jpg[i:i + 2 + n]))
        i += 2 + n
    return segs


def build_previews(template: bytes, d: IFD, image) -> tuple[bytes, bytes]:
    """New (small with the template's EXIF APP1, big) JPEGs from a PIL RGB image (6000x4000)."""
    small_old = d.get(0x2E)
    app1 = next((seg for m, seg in _jpeg_segments(small_old) if m == 0xE1), None)
    small = image.copy()
    small.thumbnail((1920, 1280))
    out = io.BytesIO()
    small.save(out, format="JPEG", quality=92)
    s = out.getvalue()
    if app1 is not None:
        payload = replace_thumbnail(app1[4:], image)
        s = s[:2] + b"\xff\xe1" + struct.pack(">H", len(payload) + 2) + payload + s[2:]
    out = io.BytesIO()
    image.save(out, format="JPEG", quality=92)
    return s, out.getvalue()


def rewrite_rw2(template_path: str | Path, mosaic: np.ndarray, out_path: str | Path, previews=None) -> dict:
    """Write out_path: template RW2 with new raw data (and optionally new previews).

    previews: None keeps the template's JPEGs; a PIL RGB image (the size of the
    big preview) replaces both.
    """
    tb = Path(template_path).read_bytes()
    d = root(bytearray(tb))
    layout = codec_layout(d)
    stripes = encode_stripes(np.asarray(mosaic, dtype=np.uint16), layout)
    sized = size_tag(d)
    if sized is not None and sized.get(0x122) != len(tb):
        raise ValueError("tag 0x122 is not the template's file size: unknown layout")
    small_pos, big_pos = d.tags[0x2E][3], d.tags[0x127][3]
    if not small_pos < big_pos < d.get(0x118):
        raise ValueError("unexpected order of previews and raw data")
    if previews is None:
        big_old = d.get(0x127)
        blobs = [(0x2E, d.get(0x2E)), (0x127, big_old[: big_old.rfind(b"\xff\xd9") + 2])]
    else:
        small, big = build_previews(tb, d, previews)
        blobs = [(0x2E, small), (0x127, big)]
    b = bytearray(tb[:small_pos])
    d = root(b)
    for tag, data in blobs:
        _pad(b, 512)
        start = len(b)
        b.extend(data)
        size = len(data) if tag == 0x2E else len(data) + (-len(data)) % 512
        d.blob_pointer(tag, start, size)
    offsets, bits = [], []
    for data, nbits in stripes:
        _pad(b, 512 if not offsets else 32)
        offsets.append(len(b))
        bits.append(nbits)
        b.extend(data)
    d.set_array(0x44, "I", offsets)
    d.set_array(0x46, "I", bits)
    d.set_int(0x118, offsets[0])
    _pad(b, 512)
    if sized is not None:
        size_tag(d).set_int(0x122, len(b))
    Path(out_path).write_bytes(bytes(b))
    return {"bytes": len(b), "stripe_offsets": offsets, "stripe_bits": bits}


def render_preview(rw2_path: str | Path, match_jpeg: bytes | None = None, size=(6000, 4000)):
    """Render an RW2 with LibRaw into a preview image, brightness matched to a JPEG.

    LibRaw's linear render is scaled until its mean display value matches the
    template's own camera preview, then a soft shoulder keeps highlights from
    clipping. Crops the centre to `size` (the S9 preview is 6000x4000 of 6016x4016).
    """
    import rawpy
    from PIL import Image

    with rawpy.imread(str(rw2_path)) as r:
        lin = r.postprocess(gamma=(1, 1), no_auto_bright=True, output_bps=16, use_camera_wb=True).astype(np.float32) / 65535
    h, w = lin.shape[:2]
    y0, x0 = (h - size[1]) // 2, (w - size[0]) // 2
    lin = lin[y0:y0 + size[1], x0:x0 + size[0]]

    def display(x, s):
        y = x * s
        y = y * (1 + y / 16.0) / (1 + y)          # soft shoulder, white point 4
        y = np.clip(y * (1 + 1 / 4.0), 0, 1)
        return np.where(y <= 0.0031308, 12.92 * y, 1.055 * np.power(y, 1 / 2.4) - 0.055)

    target = 0.35
    if match_jpeg is not None:
        target = float(np.asarray(Image.open(io.BytesIO(match_jpeg)).convert("L").reduce(8), dtype=np.float32).mean() / 255)
    small = lin[::8, ::8].mean(axis=2)
    lo, hi = 0.01, 1000.0
    for _ in range(40):
        mid = (lo * hi) ** 0.5
        if display(small, mid).mean() < target:
            lo = mid
        else:
            hi = mid
    out = (display(lin, (lo * hi) ** 0.5) * 255 + 0.5).astype(np.uint8)
    return Image.fromarray(out)
