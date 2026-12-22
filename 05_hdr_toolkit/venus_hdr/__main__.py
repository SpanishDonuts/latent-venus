# SPDX-License-Identifier: MIT
"""Command line: python -m venus_hdr {merge,lut,noise,info} ..."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np


def _cmd_merge(a) -> int:
    from .dng import write_dng
    from .merge import MergeParams, container_for, encode_mosaic, merge_frames
    from .rawio import as_shot_neutral, load_raw

    t0 = time.time()
    frames = [load_raw(p) for p in a.inputs]
    params = MergeParams(align=not a.no_align, ghost=not a.no_ghost)
    if a.noise:
        g, s2 = (float(v) for v in a.noise.split(","))
        params.noise = (g, s2)
    res = merge_frames(frames, params, keep_weights=bool(a.weights_png))
    rep = res.report
    ref = frames[rep.reference]
    cont = container_for(ref, a.container)
    mosaic = encode_mosaic(res.linear, cont, dither=not a.no_dither, seed=a.seed)
    order = rep.order
    mid = order[len(order) // 2] if len(order) % 2 else order[len(order) // 2 - 1]
    baseline = 0.0 if a.no_baseline else float(np.log2(rep.ratios[mid]))
    write_dng(a.output, mosaic, ref.cfa, cont.black, cont.white, color_matrix=ref.color_matrix,
              as_shot_neutral=as_shot_neutral(ref), baseline_exposure=baseline,
              make=a.make, model=a.model, exposure_time=ref.exposure_time, iso=ref.iso,
              software="venus_hdr merge")
    info = rep.as_dict()
    info.update(inputs=[str(p) for p in a.inputs], output=str(a.output), container=a.container,
                container_black=cont.black.tolist(), container_white=cont.white, container_scale=cont.scale,
                baseline_exposure=baseline, seconds=round(time.time() - t0, 2))
    if a.report:
        Path(a.report).write_text(json.dumps(info, indent=2, default=float))
    if a.weights_png and res.weights is not None:
        from PIL import Image

        w = res.weights
        # red = shortest, green = middle, blue = longest exposure
        pick = [order[0], order[len(order) // 2], order[-1]]
        rgb = np.stack([w[i] for i in pick], axis=-1)[::4, ::4]
        Image.fromarray((np.clip(rgb, 0, 1) * 255).astype(np.uint8)).save(a.weights_png)
    names = [Path(p).name for p in a.inputs]
    print(f"reference (output scale): {names[rep.reference]}")
    for i in order:
        ex = rep.exif_ratios[i]
        print(f"  {names[i]:>20}  ratio {rep.ratios[i]:7.4f}  (EXIF {ex if ex is None else round(ex, 4)})"
              f"  black offset {rep.black_offsets[i]:+.2f} DN  shift {rep.shifts_px[i]}"
              f"  weight {rep.weight_share[i]:.2f}  ghosted {rep.ghost_fraction[i]:.3f}")
    print(f"noise model: var = {rep.noise_g:.4f} * level + {rep.noise_s2:.3f} DN^2")
    print(f"expected gain vs middle frame: highlights +{rep.highlight_gain_vs_middle_stops:.2f} stops, "
          f"shadows +{rep.shadow_gain_vs_middle_stops:.2f} stops (before container rounding)")
    print(f"wrote {a.output} ({a.container}: black {cont.black.max():.0f}, white {cont.white:.0f}) "
          f"in {time.time() - t0:.1f} s")
    if a.rw2:
        from .rw2 import rewrite_rw2

        same = container_for(ref, "same")
        rw2_mosaic = encode_mosaic(res.linear, same, dither=not a.no_dither, seed=a.seed)
        info = rewrite_rw2(ref.path, rw2_mosaic, a.rw2)
        if a.rw2_previews:
            from .camlook import CameraLook

            look = CameraLook.learn(ref.path)       # the reference's own preview shows the camera's look
            info = rewrite_rw2(ref.path, rw2_mosaic, a.rw2, previews=look.render(a.rw2))
        print(f"wrote {a.rw2} (template {Path(ref.path).name}, previews {'rebuilt' if a.rw2_previews else 'kept'}, "
              f"{info['bytes']} bytes)")
    return 0


def _cmd_lut(a) -> int:
    from .falsecolor import cube_text

    text = cube_text(size=a.size, photo_style=None if a.no_photo_style else "VLOG")
    Path(a.output).write_text(text, newline="\n")
    print(f"wrote {a.output} ({a.size}^3)")
    if a.legend:
        from .legend import legend_image

        legend_image(a.legend, size=a.size)
        print(f"wrote {a.legend}")
    return 0


def _cmd_noise(a) -> int:
    from .noise import estimate_noise
    from .rawio import load_raw

    for p in a.inputs:
        f = load_raw(p)
        nm = estimate_noise(f.linear(), f.saturation)
        print(f"{Path(p).name}: g {nm.g:.4f}  s2 {nm.s2:.3f} DN^2  (read noise {np.sqrt(nm.s2):.2f} DN, {nm.tiles} tiles)")
    return 0


def _cmd_info(a) -> int:
    from .rawio import load_raw

    for p in a.inputs:
        f = load_raw(p)
        print(json.dumps({"file": str(p), "shape": list(f.data.shape), "cfa": f.cfa, "black": f.black.tolist(),
                          "white": f.white, "exposure_time": f.exposure_time, "iso": f.iso,
                          "fnumber": f.fnumber, "wb": f.wb}, default=float))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m venus_hdr", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    m = sub.add_parser("merge", help="merge a bracket of raw files into one linear DNG")
    m.add_argument("inputs", nargs="+")
    m.add_argument("-o", "--output", required=True)
    m.add_argument("--container", choices=["same", "16bit"], default="16bit",
                   help="same: the shortest frame's black/white (what an RW2 would hold); "
                        "16bit: scaled into 16 bits (default, keeps the merged shadow precision)")
    m.add_argument("--report", help="write a JSON report here")
    m.add_argument("--weights-png", help="write a map of which frame was used where (R short, G middle, B long)")
    m.add_argument("--noise", help="override the noise model as 'g,s2' in raw DN")
    m.add_argument("--no-align", action="store_true")
    m.add_argument("--no-ghost", action="store_true")
    m.add_argument("--no-dither", action="store_true")
    m.add_argument("--no-baseline", action="store_true", help="do not set DNG BaselineExposure")
    m.add_argument("--seed", type=int, default=0)
    m.add_argument("--rw2", help="also write an RW2: the reference frame's file with the merged raw data "
                                   "(same container as the reference)")
    m.add_argument("--rw2-previews", action="store_true",
                   help="rebuild the RW2's embedded JPEG previews from the merge (default: keep the reference's)")
    m.add_argument("--make", default="Panasonic")
    m.add_argument("--model", default="DC-S9")
    m.set_defaults(fn=_cmd_merge)

    lt = sub.add_parser("lut", help="write the V-Log stop false color .cube LUT")
    lt.add_argument("-o", "--output", default="VSTOPS.cube")
    lt.add_argument("--size", type=int, default=33)
    lt.add_argument("--legend", help="also write a legend PNG")
    lt.add_argument("--no-photo-style", action="store_true", help="omit the #LUMIXPHOTOSTYLE VLOG line")
    lt.set_defaults(fn=_cmd_lut)

    nz = sub.add_parser("noise", help="estimate the noise model of raw files")
    nz.add_argument("inputs", nargs="+")
    nz.set_defaults(fn=_cmd_noise)

    inf = sub.add_parser("info", help="print what the loader sees in raw files")
    inf.add_argument("inputs", nargs="+")
    inf.set_defaults(fn=_cmd_info)

    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
