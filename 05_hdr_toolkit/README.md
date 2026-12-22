# 05_hdr_toolkit: computer-side HDR bracket merge and V-Log false color

Prototype tools for the LUMIX S9 HDR feature, run on a computer first so
the method can be proven before any of it moves into the camera:

- **`venus_hdr` merge**: takes an exposure bracket of RW2 (or DNG) files and
  writes one linear raw mosaic. It keeps the shortest frame's highlights and
  the longest frame's clean shadows, with no tone mapping and no "HDR look".
  For now the output is DNG. The target is a native RW2 that the camera's
  RAW Processing and real-time LUTs accept (see *Next steps*).
- **Venus Stops false color**: a 33-point `.cube` LUT for V-Log that paints
  each stop from 18 % grey in its own colour. The camera can load it as a
  real-time LUT.

Pure Python + numpy. `rawpy` (LibRaw) reads raw files and Pillow draws the
images. No camera access is needed and nothing here touches the firmware.

## Quick start

```bash
cd 05_hdr_toolkit
pip install -r requirements.txt
python -m pytest -q tests                      # 20 tests, about 1 s

# merge a bracket (any order, any count >= 2)
python -m venus_hdr merge P1000293.RW2 P1000294.RW2 P1000295.RW2 -o merged.dng \
    --report merged.json --weights-png weights.png

# false color LUT for the camera, plus a legend image
python -m venus_hdr lut -o VSTOPS.cube --legend VSTOPS_legend.png

# what the loader and the noise estimator see in a file
python -m venus_hdr info P1000295.RW2
python -m venus_hdr noise P1000294.RW2
```

## How the merge works

Everything except the final weighted sum runs on the grid of 2x2 Bayer
blocks, so frames are compared like with like and the CFA is never resampled.

1. **Reference.** The darkest frame sets the output scale (its highlights
   survive) and is the motion reference. It is never moved.
2. **Alignment.** Each other frame is aligned to the reference with
   band-passed phase correlation in whole blocks (even pixel counts). A shift
   is applied only if the correlation is confident and the shift lowers the
   residual. Handheld rotation is not handled yet.
3. **Measured exposure ratios and black offsets.** Each frame is fitted as
   `frame = k * reference + c` on static blocks that are unclipped in both
   frames, chaining neighbours through the bracket. `k` comes from a ratio of
   sums over bright blocks and `c` from the mean residual over dark ones, so
   noise biases neither. EXIF shutter values are only reported.
4. **Soft clip mask.** A frame's weight fades from full at 80 % of
   saturation to zero at 95 %, widened by one block. This leaves no seam where
   the merge hands over from one frame to the next.
5. **Noise-optimal weights.** `w_i = mask_i * k_i^2 / (g * k_i * x + s2)`,
   with `x` a smoothed first-pass estimate, so a pixel's weight does not
   depend on its own noise (that would darken the shadows). `g` and `s2` are
   estimated from the reference frame, or can be passed with `--noise`.
6. **Ghost rejection.** Each frame is compared with the reference in 5x5
   block windows using a noise-aware z score. The scale of that score is
   calibrated per brightness level on the image itself, because real raw noise
   is spatially correlated. Frames that disagree beyond the noise fade out
   locally.
7. **Encoding.** Before rounding, the result gets +-0.5 DN of uniform dither,
   so deep shadows show no quantisation steps or bias. Values below black are
   kept and only [0, white] is clipped.

## First real S9 bracket (P1000293-295, 2026-12-22)

Stock 12-bit RW2, ISO 4000, f/4.5, 1/100 + 1/50 + 1/25 s:

| | 1/100 s (reference) | 1/50 s | 1/25 s |
| --- | --- | --- | --- |
| Measured ratio | 1 | **1.906** (EXIF 2) | **4.061** (EXIF 4) |
| Black offset vs reference | 0 | +0.47 DN | +1.75 DN |
| Shift found | 0 | 6 px across | 2 px down, 4 px across |
| Share of final weight | 13 % | 26 % | 61 % |

- On this body, shutter speeds are not exact powers of two. The black level
  also drifts between frames by about the same amount in every CFA channel.
  Without measuring both, the shadows came out blotchy and the ghost test
  tripped all over the dark areas.
- The highlight on the wall that clips in the 1/25 s frame (and partly in
  1/50 s) is intact in the merge, and shadows lifted 5 stops are clearly
  cleaner. Figure: `bench/compare_figure.py`.
- File facts: 6016x4016, RGGB, black 128, LibRaw white 4079 (the raw goes up
  to 4095), Panasonic RawFormat tag 0x2D = 8. That is the compressed format
  the open-source Lumet project (MIT) can already encode.
- Noise at ISO 4000: `var = 0.281 * level + 0.82 DN^2`. A frame-to-frame
  measurement agreed within 7 %.

## How much range a bracket buys, per output container

`python bench/dr_wedge.py` simulates a grey step wedge and measures, on the
encoded output, the usable range from the clip point down to SNR = 1. Full
table: [bench/dr_wedge_results.md](bench/dr_wedge_results.md). Gains are in
stops over the middle frame alone:

| Bracket (stock menu) | Written back into a 12-bit RW2 | 14-bit RW2-style container | 16-bit DNG |
| --- | --- | --- | --- |
| 3 shots, 1 EV, 12-bit frames | +1.0 to +1.25 | +2.0 to +2.25 | +2.25 |
| 5 shots, 1 EV, 12-bit frames | +0.75 to +1.25 | +2.75 to +3.25 | +3.75 to +4.25 |
| 3 shots, 1 EV, 14-bit mod frames | +1.5 (same 14-bit container) | | +2.0 |
| 5 shots, 1 EV, 14-bit mod frames | +1.75 (same 14-bit container) | | +3.5 |

The output container's bit depth is what limits the result. A 12-bit RW2
cannot hold more than about 13 usable stops, however many frames go in. So
for the native-RW2 goal, the most valuable camera-side step is **writing the
merge as a 14-bit RW2**, even if the bracket itself is shot in the faster
12-bit mode. The ISO 4000 rows use the noise model measured on P1000294. The
base-ISO rows use assumed sensor numbers (`venus_hdr/simulate.py`) until a
base-ISO bracket arrives.

## Venus Stops false color

![legend](luts/VSTOPS_legend.png)

- `luts/VSTOPS.cube`: a 33-point LUT. The line under `TITLE` is
  `#LUMIXPHOTOSTYLE VLOG`, so the camera uses V-Log as its base style. Full
  range, as the S9 manual recommends. The name fits the 8-character FAT32
  limit.
- Each grid point is decoded from V-Log/V-Gamut to linear, reduced to
  luminance, and painted with the colour of its nearest whole stop. Grey is
  neutral, under-exposure runs through blues, over-exposure through yellows
  and reds, and anything beyond +-6.5 stops is near-black or white.
- A 3D LUT interpolates between grid points, so band edges blend over about
  0.4 stop (the lower bar in the legend). In deep shadows the blend is wider,
  because V-Log spends few code values there.
- This is a stop-based exposure tool in the spirit of Ed Lachman's EL Zone
  System, which is a licensed product with its own palette and name. The
  palette and the name here are this project's own.
- To install: copy `VSTOPS.cube` to the card root, then load it into a LUT
  slot from the camera's LUT library. Whether the S9 can show it on the
  monitor only (as a view assist) for stills is still to be checked on the
  camera.

## Files

| Path | What |
| --- | --- |
| `venus_hdr/merge.py` | the merge, the output containers and dithered encoding |
| `venus_hdr/align.py`, `noise.py`, `bayer.py` | alignment, noise model, Bayer block helpers |
| `venus_hdr/rawio.py`, `tiffmeta.py` | loading RW2/DNG; EXIF exposure from RW2 (inside the embedded JPEG) and DNG |
| `venus_hdr/dng.py` | minimal 16-bit CFA DNG writer (LibRaw reads it back bit-exact) |
| `venus_hdr/vlog.py`, `falsecolor.py`, `legend.py` | V-Log/V-Gamut maths, LUT generator, legend |
| `venus_hdr/simulate.py` | synthetic scenes and brackets for the tests and benches |
| `bench/dr_wedge.py` | dynamic range per container (table above) |
| `bench/compare_figure.py` | single frames vs merge, rendered with LibRaw |
| `luts/` | generated LUT and legend |

## Limitations

- Only global translation in whole 2x2 blocks. Handheld brackets with
  rotation, or odd-pixel shifts, lean on ghost rejection at edges. That works,
  but those edges stay at the reference frame's noise.
- The noise estimate is single-frame and spatial. Fine texture reads as
  noise, which only makes the weights a little more conservative.
- The DNG carries the reference frame's colour matrix (from LibRaw) and white
  balance. It has no embedded preview and no lens corrections.
- The output is a DNG, not an RW2 yet.

## Next steps

1. **RW2 rewrite test.** Encode the merge in Panasonic raw format 8 (Lumet's
   MIT `encode_pana8` is the starting point), splice it into a copy of the
   reference RW2, and check that the camera's RAW Processing and real-time
   LUTs open it. If so, a 12-bit RW2 output is possible today.
2. A **base-ISO tripod bracket** (ideally 5 shots, 1 EV, plus the same scene
   with the 14-bit mod) to replace the assumed sensor numbers.
3. **Camera side, read-only:** find where the camera's RW2 writer takes its
   bit depth, to make a 14-bit container possible.

Licence: MIT, as chosen for this project's new code (each file carries an
SPDX tag).
