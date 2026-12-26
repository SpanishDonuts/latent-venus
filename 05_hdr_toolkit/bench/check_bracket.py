# SPDX-License-Identifier: MIT
"""Check that bracket files are what the test asked for, before merging them.

For each raw file: exposure, bit depth the camera wrote (RW2 tag 0x0A), black
and white level, clipped share, measured noise, and whether 14-bit values are
real or 12-bit values shifted up by two bits.

Run: python bench/check_bracket.py A1.RW2 A2.RW2 A3.RW2 [B1.RW2 ...]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from venus_hdr.noise import estimate_noise  # noqa: E402
from venus_hdr.rawio import load_raw  # noqa: E402
from venus_hdr.tiffmeta import _Tiff  # noqa: E402

TAG_RW2_BITS = 0x000A


def rw2_bits(buf: bytes) -> int | None:
    """Bits per sample from an RW2's first IFD, None for other files."""
    if buf[:4] != b"IIU\x00":
        return None
    t = _Tiff(buf)
    tags, _ = t.read_ifd(t.first_ifd)
    return int(t.value(tags[TAG_RW2_BITS])[0]) if TAG_RW2_BITS in tags else None


def multiple_of_four_share(data: np.ndarray, white: float) -> float:
    """Share of unclipped values with both low bits equal to the commonest pair.

    About 0.25 when the two low bits carry data, 1.0 for padded 12-bit data.
    """
    v = data[data < 0.95 * white]
    if v.size == 0:
        return float("nan")
    return float(np.bincount(v & 3, minlength=4).max() / v.size)


def verdict(bits: int | None, white: float, share: float) -> str:
    if white < 8192:
        return "12-bit"
    if np.isnan(share):
        return "14-bit range, but fully clipped: cannot tell"
    if share > 0.9:
        return "14-bit container with PADDED 12-bit data"
    if bits not in (None, 14):
        return f"14-bit range, but the bit depth tag says {bits}"
    return "real 14-bit"


def check(path: Path) -> dict:
    f = load_raw(path)
    share = multiple_of_four_share(f.data, f.white)
    bits = rw2_bits(path.read_bytes())
    try:
        nm = estimate_noise(f.linear(), f.saturation)
        read_noise = float(np.sqrt(nm.s2))
    except ValueError:
        read_noise = float("nan")
    return {"file": path.name, "time": f.exposure_time, "iso": f.iso, "fnumber": f.fnumber, "bits": bits,
            "black": float(f.black.max()), "white": f.white, "peak": int(f.data.max()),
            "clipped": float((f.data >= 0.98 * f.white).mean()),
            "read_noise_dn": read_noise, "verdict": verdict(bits, f.white, share)}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+", type=Path)
    a = ap.parse_args()
    for p in a.files:
        r = check(p)
        t = r["time"]
        shutter = "?" if not t else (f"1/{1 / t:.0f}" if t < 0.3 else f"{t:.1f}")
        print(f"{r['file']:>16}  {shutter:>7} s  ISO {r['iso'] or 0:.0f}  f/{r['fnumber'] or 0:.1f}  tag {r['bits']}  "
              f"black {r['black']:.0f}  white {r['white']:.0f}  peak {r['peak']}  clipped {r['clipped']:.2%}  "
              f"read noise {r['read_noise_dn']:.2f} DN  {r['verdict']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
