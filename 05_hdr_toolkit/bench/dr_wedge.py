# SPDX-License-Identifier: MIT
"""How much dynamic range does a merged bracket gain, per output container?

Simulates a grey step wedge (0.5-stop patches plus a black patch) through
three sensor models and two stock S9 bracket settings, merges with
venus_hdr, and measures on the encoded output:

  usable range: stops from the clip point down to where SNR falls to 1

(Engineering DR, saturation over the noise of a black patch, is not used:
the +-0.5 DN dither leaves an exactly-black patch at exactly black, so it
would flatter the integer containers.)

for the middle frame alone and for the merge written into each container.
"Usable range" runs from the clip point down to the SNR=1 floor, at 0.25
stop resolution; "Gain" compares it with the middle frame alone.
"same" is the shortest frame's own container (what an RW2 from the camera's
writer would hold), "16bit" is the DNG container, "14bit" puts a 12-bit
merge into a 14-bit RW2-style container (black 512, white 16319).

Sensor numbers: the ISO 4000 row uses the noise model measured on Luis's
P1000294.RW2; the base-ISO rows are assumptions (see venus_hdr.simulate).

Run: python bench/dr_wedge.py [--md out.md]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from venus_hdr import simulate as sim  # noqa: E402
from venus_hdr.merge import MergeParams, container_for, encode_mosaic, merge_frames  # noqa: E402

PATCH = 64

SENSORS = {
    "S9 12-bit, ISO 4000 (measured on P1000294)": sim.SensorModel(black=128, white=4079, e_per_dn=1 / 0.2813, read_dn=0.906),
    "S9 12-bit, base ISO (assumed)": sim.S9_12BIT,
    "S9 14-bit mod, base ISO (assumed)": sim.S9_14BIT,
}
BRACKETS = {"3 shots, 1 EV": [-1, 0, 1], "5 shots, 1 EV": [-2, -1, 0, 1, 2]}


def wedge(sensor: sim.SensorModel, t_min: float):
    stops = np.arange(0.0, -20.25, -0.25)
    n = stops.size + 1
    cols = 8
    rows = int(np.ceil(n / cols))
    lum = np.zeros((rows * PATCH, cols * PATCH))
    boxes = []
    for i in range(n):
        r, c = divmod(i, cols)
        sl = np.s_[r * PATCH:(r + 1) * PATCH, c * PATCH:(c + 1) * PATCH]
        boxes.append(sl)
        if i < stops.size:
            lum[sl] = 2.0 ** stops[i]
    # brightest patch sits at 95 % of full well in the shortest frame
    scene = lum * 0.95 * sensor.full_well_e / t_min * sim.cfa_gain_map(lum.shape, sensor)
    return scene, stops, boxes


def green(a, sl, cfa="RGGB"):
    patch = a[sl][4:-4, 4:-4]                     # stay clear of patch edges
    return patch[0::2, 1::2].astype(np.float64)  # one green plane


def measure(values, black, sat, stops, boxes):
    zero = green(values, boxes[-1]) - black
    edr = np.log2(sat / zero.std())
    snr = []
    for i, s in enumerate(stops):
        g = green(values, boxes[i]) - black
        snr.append(g.mean() / max(g.std(), 1e-9))
    snr = np.array(snr)
    below = np.where(snr < 1.0)[0]
    snr1 = -stops[below[0]] if below.size else -stops[-1]
    return edr, snr1


def run(md_path=None):
    lines = ["| Sensor | Bracket | Output | Clip (stops vs middle frame) | SNR=1 floor | Usable range (stops) | Gain |",
             "| --- | --- | --- | --- | --- | --- | --- |"]
    for sname, sensor in SENSORS.items():
        for bname, evs in BRACKETS.items():
            shift = -min(evs)                      # the merge clips this many stops above the middle frame
            scene, stops, boxes = wedge(sensor, 2.0 ** min(evs))
            frames = sim.bracket(scene, evs, sensor, seed=7)
            mid = frames[len(frames) // 2]
            edr_m, snr_m = measure(mid.data, sensor.black, sensor.saturation, stops, boxes)
            range_m = snr_m - shift                # wedge stops are counted from the merge's clip
            lines.append(f"| {sname} | {bname} | middle frame alone | 0 | {-range_m:+.2f} | {range_m:.2f} | 0 |")
            res = merge_frames(frames, MergeParams(align=False))
            ref = frames[res.report.reference]
            kinds = ["same", "16bit"] + (["14bit"] if sensor.white < 8192 else [])
            for kind in kinds:
                if kind == "14bit":
                    cont = container_for(ref, "custom", black=512, white=16319)
                    label = "merge, 14-bit RW2-style container"
                elif kind == "same":
                    cont = container_for(ref, "same")
                    label = f"merge, same {round(np.log2(sensor.white))}-bit container as the input"
                else:
                    cont = container_for(ref, "16bit")
                    label = "merge, 16-bit DNG"
                enc = encode_mosaic(res.linear, cont, seed=3)
                edr, snr1 = measure(enc, cont.black.max(), cont.white - cont.black.max(), stops, boxes)
                lines.append(f"| {sname} | {bname} | {label} | +{shift} | {shift - snr1:+.2f} | {snr1:.2f} | "
                             f"{snr1 - range_m:+.2f} |")
    text = "\n".join(lines)
    print(text)
    if md_path:
        Path(md_path).write_text(text + "\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--md")
    run(ap.parse_args().md)
