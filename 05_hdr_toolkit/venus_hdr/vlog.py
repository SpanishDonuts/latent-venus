# SPDX-License-Identifier: MIT
"""Panasonic V-Log transfer function and V-Gamut luminance.

Constants from Panasonic's "V-Log/V-Gamut Reference Manual" as published in
colour-science (colour.models.rgb.transfer_functions.panasonic_v_log):
cut1 = 0.01, cut2 = 0.181, b = 0.00873, c = 0.241514, d = 0.598206.
L is scene reflectance (0.18 = middle grey); V is the code value
normalised to 0..1 over the full 10-bit range (433/1023 = 0.4233 for grey),
which is what a full-range LUT on a LUMIX camera receives.
"""

from __future__ import annotations

import numpy as np

CUT1 = 0.01
CUT2 = 0.181
B = 0.00873
C = 0.241514
D = 0.598206

GREY = 0.18

# V-Gamut -> CIE XYZ (D65), row 2 gives luminance Y from linear V-Gamut RGB.
VGAMUT_TO_XYZ = np.array([
    [0.679644, 0.152211, 0.118600],
    [0.260686, 0.774894, -0.035580],
    [-0.009310, -0.004612, 1.102980],
])
VGAMUT_Y = VGAMUT_TO_XYZ[1]


def encode(L):
    """Linear reflectance -> V-Log code value (0..1)."""
    L = np.asarray(L, dtype=np.float64)
    return np.where(L < CUT1, 5.6 * L + 0.125, C * np.log10(np.maximum(L, CUT1) + B) + D)


def decode(V):
    """V-Log code value (0..1) -> linear reflectance."""
    V = np.asarray(V, dtype=np.float64)
    return np.where(V < CUT2, (V - 0.125) / 5.6, 10.0 ** ((V - D) / C) - B)


def stops_to_code(stops):
    """V-Log code value of a neutral that is `stops` above (or below) grey."""
    return encode(GREY * 2.0 ** np.asarray(stops, dtype=np.float64))


def code_to_stops(V, floor: float = 1e-6):
    """Stops relative to 18 % grey for neutral V-Log code values."""
    return np.log2(np.maximum(decode(V), floor) / GREY)


def luminance_stops(rgb_vlog, floor: float = 1e-6):
    """Stops relative to grey of V-Log/V-Gamut RGB triplets (..., 3)."""
    lin = decode(rgb_vlog)
    Y = lin @ VGAMUT_Y
    return np.log2(np.maximum(Y, floor) / GREY)
