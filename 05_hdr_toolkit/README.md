# 05_hdr_toolkit: computer-side HDR bracket merge and V-Log false color

Prototype tools for the LUMIX S9 HDR feature, run on a computer first so
the method can be proven before any of it moves into the camera:

- **`venus_hdr` merge**: takes an exposure bracket of RW2 (or DNG) files and
  writes one linear raw mosaic. It keeps the shortest frame's highlights and
  the longest frame's clean shadows, with no tone mapping and no "HDR look".
  For now the output is DNG. The target is a native RW2 that the camera's
  RAW Processing and real-time LUTs accept (see *Next steps*).
- **RW2 writer** (`--rw2`): puts the merge back into a copy of the
  reference frame's own RW2, encoded exactly the way the S9 encodes it, so
  the camera's RAW Processing can open it (on-camera test pending).
- **Venus Stops false color**: a 33-point `.cube` LUT for V-Log that paints
  each stop from 18 % grey in its own colour. The camera can load it as a
  real-time LUT.

Pure Python + numpy. `rawpy` (LibRaw) reads raw files and Pillow draws the
images. Writing RW2 also needs a C++17 compiler for the vendored encoder. No camera access is needed and nothing here touches the firmware.

## Quick start

```bash
cd 05_hdr_toolkit
pip install -r requirements.txt
python -m pytest -q tests                      # 24 tests, about 2 s (+3 RW2 tests with a sample)

# merge a bracket (any order, any count >= 2)
python -m venus_hdr merge P1000293.RW2 P1000294.RW2 P1000295.RW2 -o merged.dng \
    --report merged.json --weights-png weights.png

# false color LUT for the camera, plus a legend image
python -m venus_hdr lut -o VSTOPS.cube --legend VSTOPS_legend.png

# the same merge, also written as an RW2 on the reference frame's file
# (build the encoder once: see third_party/lumet/README.md)
python -m venus_hdr merge P1000293.RW2 P1000294.RW2 P1000295.RW2 -o merged.dng \
    --rw2 P1009003.RW2 --rw2-previews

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

## Writing the merge as an RW2

`venus_hdr/rw2.py` takes the bracket's reference RW2 as a template and keeps
every tag, the MakerNote, the lens tables and the codec parameters. It
replaces only the raw stripes, and optionally the two embedded JPEG previews.

- **What the S9 writes** (RawFormat 8, measured on P1000294):
  - two stripes, 3168 + 2848 px wide, delta + Huffman coded with the table
    in tag 0x40, and identity linearisation
  - 4 rows of zeros after the 4016 image rows in each stripe
  - stripes aligned to 32 bytes, with exact bit counts in tag 0x46, and the
    file padded to 512 bytes
  - the file's own size in bytes, in tag 0x122 of the small IFD that tag
    0x64 points to. Playback ignores it, but RAW Processing refuses a file
    whose size doesn't match (first camera test, 2026-12-22)
- **Encoder:** Lumet's MIT Pana8 encoder, vendored in `third_party/lumet`.
  With the camera's table and stripe layout plus the 4 zero rows, it
  reproduces the camera's raw data byte for byte. Re-encoding P1000294
  unchanged differs from the original only in padding bytes.
- **Previews:** with `--rw2-previews`, the 1920x1280 preview (which carries
  the EXIF block and its thumbnail) and the 6000x4000 preview are rendered
  from the merge. `venus_hdr/camlook.py` learns how the camera rendered the
  reference frame, from that frame's own preview: the Photo Style or LUT the
  camera applied (a 3x3 matrix and tone curve, refined by a 25^3 3D LUT),
  and the camera's lens correction (a radial model fitted to tile shifts).
  Because the merge sits on the reference's scale, the same look applies to
  it. On P1000294, the rebuilt preview is within about 1 level of the
  camera's own, and lines up with it to 0.1-0.2 px. Learned on P1000294, it
  predicts the camera's previews of P1000293/295 within 1.5-2.1 levels, and
  the camera's RAW Processing of the merge within 1.8 levels.
- **Control file:** `bench/rw2_mark_test.py` writes a copy of a camera RW2
  with a visible text mark in its raw data. If the camera's RAW Processing
  shows the mark, it decoded the rewritten data.
- **Tests:** `tests/test_rw2.py` needs a camera RW2, which is not in the
  repo. Run it with `VENUS_RW2_SAMPLE=/path/to/file.RW2`.

The merge goes into the reference frame's 12-bit container, so the
"12-bit RW2" column below applies until a 14-bit container is possible.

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
| `venus_hdr/rw2.py` | RW2 rewriter (Pana8 stripes, previews, EXIF thumbnail) |
| `venus_hdr/camlook.py` | learns the camera's look and lens correction from a preview |
| `third_party/lumet/` | Lumet's Pana8 encoder source (MIT), built locally |
| `bench/rw2_mark_test.py` | control RW2 with a visible mark in its raw data |
| `venus_hdr/vlog.py`, `falsecolor.py`, `legend.py` | V-Log/V-Gamut maths, LUT generator, legend |
| `venus_hdr/simulate.py` | synthetic scenes and brackets for the tests and benches |
| `bench/check_bracket.py` | checks a bracket's files before merging: exposure, real or padded 14-bit, clipping, noise |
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
- RW2 output works on the camera (2026-12-22): RAW Processing opens the
  rewritten files, shows a mark drawn into the raw data, and renders the
  merge with 30-50% less shadow noise than the single frame at +2 EV.
  Highlights are the shortest frame's, so a plain brightness raise clips
  them as before: use Highlight/Shadow or i.Dynamic Range in RAW Processing.
- Output is limited to the template's own 12-bit container. A 14-bit
  container (or 14-bit values companded into 12-bit codes with the Pana8
  decoder curve, tags 0x39/0x3A) is on hold: LibRaw reads the curve tags
  differently from the decoder code it ships, and fails on code differences
  of 4096 or more, so a real 14-bit S9 RW2 is needed to settle the format.

## Next steps

1. **14-bit RW2.** Get one 14-bit RW2 from the S9 (lumix-s9-mod's 14-bit
   stills) to learn how the camera codes 14-bit data, then write the merge
   in that container.
2. A **base-ISO tripod bracket** (ideally 5 shots, 1 EV, plus the same scene
   with the 14-bit mod) to replace the assumed sensor numbers.
3. **Camera side, read-only:** find where the camera's RW2 writer takes its
   bit depth, to make a 14-bit container possible.

Licence: MIT, as chosen for this project's new code (each file carries an
SPDX tag).
