# SPDX-License-Identifier: MIT
"""venus_hdr: computer-side prototype of the LUMIX S9 bracket merge.

Modules
-------
bayer      small numpy helpers for Bayer mosaics and 2x2 block grids
tiffmeta   minimal TIFF/EXIF reader (exposure time, ISO) for RW2 and DNG
rawio      load raw frames (RW2, DNG) through rawpy into a RawFrame
noise      estimate the sensor noise model (variance = g * level + s2)
align      global translation alignment that keeps the CFA phase
merge      noise-weighted merge of a bracket on the Bayer data
dng        minimal DNG writer for merged mosaics
vlog       Panasonic V-Log / V-Gamut maths
falsecolor stop-based false color for V-Log, written as a LUMIX .cube LUT
simulate   synthetic scenes and brackets used by the tests and benches
"""

__version__ = "0.1.0"
