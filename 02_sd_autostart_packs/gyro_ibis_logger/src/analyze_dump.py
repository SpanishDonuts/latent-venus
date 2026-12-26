# -*- coding: utf-8 -*-
"""分析 S9GYRO.BIN / Is the memory in S9GYRO.BIN power-on noise or data?

    python src/analyze_dump.py <path to S9GYRO.BIN>

Needs only the Python standard library.  The file is the logger's whole memory area, written once by MODE=CHECK.
"""
from __future__ import annotations

import collections
import math
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import layout as L  # noqa: E402


def analyze(data: bytes) -> dict:
    if len(data) != L.REGION_END - L.REGION:
        raise ValueError("expected %d bytes, got %d: the file is not complete" % (L.REGION_END - L.REGION, len(data)))
    histogram, blocks, suspects = collections.Counter(), [], []
    values = collections.Counter()
    for b in range(L.BLOCKS):
        base, bits, heavy = b * L.BLOCK, 0, 0
        for i, (word,) in enumerate(struct.iter_unpack("<Q", data[base:base + L.checked_bytes(b)])):
            n = 64 - word.bit_count()
            histogram[n] += 1
            bits += n
            if n >= L.DATA_BITS:
                heavy += 1
                suspects.append((base + 8 * i, word))
                values[word] += 1
        blocks.append((bits, heavy))
    words = sum(histogram.values())
    p = sum(n * c for n, c in histogram.items()) / (64 * words)
    # what independent single-bit noise of the same density would give
    expected = words * sum(math.comb(64, k) * p ** k * (1 - p) ** (64 - k) for k in range(L.DATA_BITS, 65))
    return {"words": words, "p": p, "histogram": histogram, "blocks": blocks, "suspects": suspects, "values": values, "expected": expected}


def runs(offsets: list) -> list:
    """Neighbouring data-like words (gaps up to 64 bytes) as (start, end, words)."""
    out = []
    for o in offsets:
        if out and o - out[-1][1] <= 64:
            out[-1][1:] = [o + 8, out[-1][2] + 1]
        else:
            out.append([o, o + 8, 1])
    return out


def report(data: bytes) -> str:
    r = analyze(data)
    bits = [b for b, _h in r["blocks"]]
    lines = ["cleared bits: %.4f %% of all, per 8 KB block min %d max %d" % (100 * r["p"], min(bits), max(bits)),
             "cleared bits per 64-bit word: " + ", ".join("%d: %d" % kv for kv in sorted(r["histogram"].items())),
             "words with %d or more cleared bits: %d (random noise of this density: about %.2g)" % (L.DATA_BITS, len(r["suspects"]), r["expected"])]
    found = runs([o for o, _w in r["suspects"]])
    for start, end, count in sorted(found, key=lambda x: -x[2])[:20]:
        lines.append("  0x%X..0x%X  %d words, first:" % (L.REGION + start, L.REGION + end, count))
        lines += ["    0x%X  %016x" % (L.REGION + o, w) for o, w in [s for s in r["suspects"] if start <= s[0] < end][:4]]
    if len(found) > 20:
        lines.append("  ... %d areas in total" % len(found))
    if r["suspects"]:
        lines.append("most frequent of these words: " + ", ".join("%016x x%d" % kv for kv in r["values"].most_common(5)))
        lines.append("RESULT: not explained by single-bit noise, look at the areas above")
    else:
        lines.append("RESULT: only single-bit noise, no data found")
    return "\n".join(lines)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    with open(sys.argv[1], "rb") as handle:
        print(report(handle.read()))
