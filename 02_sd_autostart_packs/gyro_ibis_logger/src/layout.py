# -*- coding: utf-8 -*-
"""gyro_ibis_logger 的地址、模式与数据文件格式 / Addresses, video modes and the S9GYRO.DAT format.

The logger itself is not written here: its bytes and page builders come from the pinned copy in
spec/upstream (lumix-s9-mod, see spec/upstream.json).
"""
from __future__ import annotations

import hashlib
import json
import os
import struct
import sys

SRC_DIR = os.path.dirname(os.path.abspath(__file__))
PACK_ROOT = os.path.dirname(SRC_DIR)
SPEC_DIR = os.path.join(PACK_ROOT, "spec")
BASE_DIR = os.path.join(os.path.dirname(os.path.dirname(PACK_ROOT)), "01_state8_base")
for _p in (SPEC_DIR, BASE_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from kit.s9mod import card  # noqa: E402
from upstream import camera_probe as small  # noqa: E402
from upstream import gyro_logger as g  # noqa: E402

VERSION = "1.7"
FW_TAG = 0x210

# ---- memory --------------------------------------------------------------------
REGION, REGION_END = 0x11E5B6000, 0x11E676000   # everything the logger may use
SUP_CODE, SUP_CODE_MAX = 0x11E5BF000, 0x1000    # between the logger's text buffer and its control page
STATE, STATE_END = 0x11E5B7600, 0x11E5B7F00     # behind the logger's code
CLIP_TAB, SUMS, TEXT = STATE + 0x100, STATE + 0x200, STATE + 0x380
TEXT_MAX = STATE_END - TEXT
VARIANTS, VARIANT_SIZE = 0x11E671000, 0xC00     # per-mode pages, behind the shortened sample memory
IBIS_HZ, IBIS_SECONDS, GCSV_SECONDS = 250, 144, 240
BLOCK, BLOCKS = 0x2000, (REGION_END - REGION) // 0x2000



def checked_bytes(block: int) -> int:
    """Bytes of a block the memory check looks at: not the state block, not the supervisor's own page."""
    return STATE - REGION if block == 0 else BLOCK - SUP_CODE_MAX if block == (SUP_CODE - REGION) // BLOCK else BLOCK


CHECKED_BITS = 8 * sum(checked_bytes(b) for b in range(BLOCKS))
#: Is a 64-bit word data or power-on noise?  Unused RAM powers up as 0xFF with single bits cleared at random.  Pointers, counters,
#: text, zeros and samples clear many bits of one word.  With 5 % of all bits cleared, noise gives about 0.01 words of 97,472
#: with DATA_BITS or more; random data stays below DATA_BITS in 1 word of 80,000.
DATA_BITS = 16
PASS_CHECKS = 20                                # memory checks before the status file may say PASS
DUMP_CHUNK = 0x6000                             # the logger's writes go up to 0x7000
DUMP_CHUNKS, MAX_DUMP_FAILS = (REGION_END - REGION) // DUMP_CHUNK, 5


# ---- state words (offsets from STATE) --------------------------------------------
(S_MODE, S_CFG_BAD, S_TICKS, S_P09_BOOT, S_P09_TICK, S_INST, S_READY, S_REC, S_RECS, S_SETTLE, S_DIRTY, S_JBUSY,
 S_LAST_W, S_WERR, S_WRITES, S_LAST_C, S_CHECKS, S_CHANGED, S_FIRST, S_VAR, S_FPS, S_JSONL, S_SEEN, S_IO,
 S_BITS, S_BMIN, S_BMAX, S_DATA, S_DBLK, S_DFIRST, S_WMAX, S_WOFF, S_DUMP, S_DFAIL,
 S_VID, S_VN, S_VADDR, S_VLO, S_VHI, S_ZERO) = range(0, 160, 4)

# ---- firmware ----------------------------------------------------------------------
CARD_INIT, CARD_READ = 0x11CB2ABE0, 0x11CB246A0
#: What CARD_READ itself calls: open(object, name, 2, 0), read(object, buffer, size), close(object).  A read continues where
#: the last one ended; the firmware's console prints whole files that way in steps of 0x40 bytes.  A read that starts at the
#: end of the file fails with 0x8000000B instead of returning 0, so a reader must know the length and stop there.
FILE_OPEN, FILE_READ, FILE_CLOSE, FILE_OBJECT = 0x11CB23F70, 0x11CB23BF0, 0x11CB23F30, 0x28
P09_ANCHOR, P09_ANCHOR_QWORD = 0x11F0ED7D0, 0xA9015BF5A9BD53F3    # the OSD pack waits for the same words
#: P06 words this repository already relies on (sd_playback_fix, OSD key hook). An active OSD changes the last one.
FW_ANCHORS = ((0x11C873F00, 0xD10883FF), (0x11C873F20, 0x52800A00), (0x11C9E6D90, 0x97FCC734),
              (0x11CB246C0, 0x97FFFE2C), (0x11CB246D8, 0x97FFFD46), (0x11CB246E4, 0x97FFFE13))   # CARD_READ's three calls

READY_TICKS, WAIT_TICKS, CHECK_EVERY, REWRITE_EVERY, MAX_WERR = 5, 120, 10, 60, 20

# ---- video modes ---------------------------------------------------------------------
M_CHECK, M_GCSV, M_6K30, M_4K24, M_AUTO, M_4KOG60, M_6KOG, M_6K65 = range(8)
MODES = {"CHECK": M_CHECK, "GCSV": M_GCSV, "6K30": M_6K30, "4K24": M_4K24, "AUTO": M_AUTO, "4KOG60": M_4KOG60, "6KOG": M_6KOG, "6K65": M_6K65}     # the loader compares 4 letters
#: page variant -> (fps, frame, crop, readout ms); variant 0 = mode unknown, no JSONL
VIDEO = {1: ("29.97", (5952, 3968), (5952, 3968), 25.0), 2: ("23.98", (3840, 2160), (5952, 3348), 20.3),
         4: ("23.98", (5952, 3968), (5952, 3968), 25.0)}      # readout carried over from 29.97p, not measured at 23.98p


VARIANT_4KOG60, VARIANT_6K24, VARIANT_COUNT = 3, 4, 5            # 3 = like 0, but its .TXT says that this mode is not measured


#: modes that also install a video mode -> its word list
VIDEO_SPECS = {M_4KOG60: "video_4kog60.json", M_6K65: "video_6k65.json"}
FULL_HEIGHT_65 = (4768, 3968)                                     # MODE=6K65: frame and sensor crop, 1:1


def video_words(mode: int = M_4KOG60) -> list[tuple[int, int, int]]:
    """(address, stock value, new value) of every firmware word of a camera-proven video mode."""
    with open(os.path.join(SPEC_DIR, VIDEO_SPECS[mode]), encoding="utf-8") as handle:
        return [(int(w["va"], 16), int(w["stock"], 16), int(w["patch"], 16)) for w in json.load(handle)["firmware_words"]]


def frame_ticks(variant: int) -> int:
    num, den = g.FRAME_RATES[VIDEO[variant][0]]
    ticks, rest = divmod(g.COUNTER_HZ * den, num)
    assert rest == 0
    return ticks


NO_JSONL = (b"No JSONL was written for this clip.\r\n"
            b"Its measured frame rate does not fit the MODE in A:\\S9GYRO.CFG, or its first frame was not seen.\r\n"
            b"The .GCSV is valid for IBIS-off clips. The .IBS holds the raw IBIS log.\r\n")

NO_JSONL_4KOG60 = (b"No JSONL was written for this clip.\r\n"
                   b"MODE=4KOG60: start delay and readout time of this video mode are not measured yet.\r\n"
                   b"The .GCSV is for IBIS-off clips, its start may be some ms off. The .IBS holds the raw IBIS log.\r\n")

# ---- hook sites -------------------------------------------------------------------------
E_INIT, E_TICK, E_FRAME, E_JOB, E_PUT = (SUP_CODE + 4 * i for i in range(5))     # branch table at the start of the supervisor


#: Second code block, only loaded when logging: behind the per-mode pages.
EXT_CODE, EXT_CODE_MAX = 0x11E674C00, 0x13C0
#: MODE=6K65: HEVC tile columns (count, width of the first in 32-pixel blocks), alone in the last cache line of the region
TILES_65, TILES_65_DATA = 0x11E675FC0, struct.pack("<2H", 2, 75).ljust(0x40, b"\0")
X_VIDEO, X_PAGE, X_STATUS, X_ONE_FILE = (EXT_CODE + 4 * i for i in range(4))

#: Two steps of the logger's writer, with their first instruction.  The first becomes a branch to X_ONE_FILE, which goes on to
#: either step, so a clip that gets a JSONL gets no .GCSV and .IBS.  Nothing else in the logger changes.
W_GCSV, W_GCSV_WORD = 0x11E5B6A54, 0xB9402E84      # ldr w4, [x20, #D_NUM]
W_JSONL, W_JSONL_WORD = 0x11E5B6C1C, 0x340015B5    # cbz w21, w_success


def logger_image() -> bytes:
    """The pinned logger with the one changed instruction."""
    code = bytearray(g.LOGGER_CODE)
    for site, word in ((W_GCSV, W_GCSV_WORD), (W_JSONL, W_JSONL_WORD)):
        if struct.unpack_from("<I", code, site - g.CODE_ADDR)[0] != word:
            raise RuntimeError("the logger's writer is not the expected one at 0x%X" % site)
    struct.pack_into("<I", code, W_GCSV - g.CODE_ADDR, g.branch_word(W_GCSV, X_ONE_FILE))
    return bytes(code)


def _armed(site: int, original: int, target: int) -> int:
    return (original & 0xFFFFFFFF00000000) | g.branch_word(site, target)


#: (name, site, original qword, armed qword)
SITES = (
    ("scheduler", small.IMU_HOOK_ADDR, small.IMU_HOOK_ORIGINAL_QWORD, _armed(small.IMU_HOOK_ADDR, small.IMU_HOOK_ORIGINAL_QWORD, E_TICK)),
    ("live", g.IBIS_SITE, g.IBIS_ORIGINAL_QWORD, g.live_armed_qword()),
    ("frame", g.FRAME_SITE, g.FRAME_ORIGINAL_QWORD, _armed(g.FRAME_SITE, g.FRAME_ORIGINAL_QWORD, E_FRAME)),
)

# ---- pages --------------------------------------------------------------------------------
V_HDR_LEN, V_HDR_T0 = 0xB00, 0xB04


def ibis_layout() -> dict:
    return g.layout(IBIS_HZ, IBIS_SECONDS)


def gcsv_layout() -> dict:
    return g.layout(0, GCSV_SECONDS)


def variant_page(variant: int) -> bytes:
    """GCSV header (0x400) + JSONL page (0x700) + the two header words that belong to it."""
    readout = VIDEO[variant][3] if variant in VIDEO else None
    note = NO_JSONL_4KOG60 if variant == VARIANT_4KOG60 else NO_JSONL
    ctrl = g.build_ctrl(ibis_layout(), readout_ms=readout)
    if variant in VIDEO:
        fps, frame, crop, readout = VIDEO[variant]
        page = g.build_json_page(fps=fps, frame=frame, crop=crop, readout_ms=readout)
    else:
        # The writer always creates its third file. Here that is a short .TXT: an "IBIS offset" beyond any clip
        # makes it stop before the first frame.
        p = bytearray(g.build_json_page())
        assert len(note) <= g.J_PRE - g.J
        p[:g.J_PRE - g.J] = note.ljust(g.J_PRE - g.J, b"\0")
        name = g.FMT_JSONL.replace(b".JSONL", b".TXT")
        p[g.J_FMT_PATH - g.J:g.J_NUM - g.J] = name.ljust(g.J_NUM - g.J_FMT_PATH, b"\0")
        struct.pack_into("<II", p, g.J_LATE - g.J, 0x7FFFFFFF, len(note))
        page = bytes(p)
    out = ctrl[g.C_HEADER:g.C_QUEUE] + page + ctrl[g.C_HDR_LEN:g.C_HDR_LEN + 8]
    return out.ljust(VARIANT_SIZE, b"\0")


def pages_65() -> list[tuple[int, bytes]]:
    """MODE=6K65: (offset, bytes) that turn both 6K pages (variants 1 and 4) into pages for the 4768-wide crop.

    Same sensor readout and full height, so only the frame width and the crop differ, not the readout time.
    """
    found = []
    for variant in (1, VARIANT_6K24):
        old = variant_page(variant)
        fps, _frame, _crop, readout = VIDEO[variant]
        new = bytearray(old)
        new[0x400:0x400 + g.JSON_PAGE_SIZE] = g.build_json_page(fps=fps, frame=FULL_HEIGHT_65, readout_ms=readout)
        fmt = 0x400 + g.J_FRAME - g.J                              # the per-frame text; the first line is before it
        parts = []
        for lo, hi in ((0, fmt), (fmt, len(old))):
            at = [i for i in range(lo, hi) if old[i] != new[i]]
            parts.append((at[0], bytes(new[at[0]:at[-1] + 1])))
        found.append(parts)
    assert found[0] == found[1]
    return found[0]


def control_image() -> bytes:
    """Control page and JSONL page as installed: IBIS on, video mode unknown."""
    p = bytearray(0x1000)
    ctrl = g.build_ctrl(ibis_layout())
    p[:len(ctrl)] = ctrl
    off = g.JSON_PAGE - g.CTRL_ADDR
    p[off:off + g.JSON_PAGE_SIZE] = variant_page(0)[0x400:0x400 + g.JSON_PAGE_SIZE]
    return bytes(p)


# ---- S9GYRO.DAT -----------------------------------------------------------------------------
#: The loader reads the file in SECTOR-sized steps, so every sector stands alone.
#: sector 0: magic, bytes after this sector, FNV-1a32 of the file from offset 0x10, fw tag, zeros
#: others:   u64 destination, u32 length (multiple of 16), u32 flags, data
DAT_MAGIC, SECTOR, RECORD_HEADER = 0x32525947, 0x200, 0x10     # 'GYR2'
RECORD_DATA = SECTOR - RECORD_HEADER
F_LOGGER = 1                                                   # not copied in CHECK mode


def segments(supervisor: bytes, extension: bytes) -> list[tuple[str, int, bytes, int]]:
    return [("supervisor", SUP_CODE, supervisor, 0),
            ("bootstrap", g.BOOTSTRAP_ADDR, g.BOOTSTRAP_CODE, F_LOGGER),
            ("logger", g.CODE_ADDR, logger_image(), F_LOGGER),
            ("control", g.CTRL_ADDR, control_image(), F_LOGGER),
            ("modes", VARIANTS, b"".join(variant_page(v) for v in range(VARIANT_COUNT)), F_LOGGER),
            ("extension", EXT_CODE, extension, F_LOGGER),
            ("tiles", TILES_65, TILES_65_DATA, F_LOGGER)]


def build_dat(supervisor: bytes, extension: bytes) -> bytes:
    body = b""
    for _name, dst, data, flags in segments(supervisor, extension):
        data = data.ljust((len(data) + 15) & ~15, b"\0")
        for off in range(0, len(data), RECORD_DATA):
            part = data[off:off + RECORD_DATA]
            body += (struct.pack("<QII", dst + off, len(part), flags) + part).ljust(SECTOR, b"\0")
    pad = bytes(SECTOR - 0x10)
    return struct.pack("<4I", DAT_MAGIC, len(body), card.fnv1a32(pad + body), FW_TAG) + pad + body


def default_config() -> bytes:
    with open(os.path.join(SPEC_DIR, "S9GYRO.CFG"), "rb") as handle:
        return handle.read().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")


# ---- pinned upstream ----------------------------------------------------------------------------
def lf_sha256(data: bytes) -> str:
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def upstream_problems() -> list[str]:
    """Compare the vendored files and the bytes taken from them with spec/upstream.json."""
    with open(os.path.join(SPEC_DIR, "upstream.json"), encoding="utf-8") as handle:
        pin = json.load(handle)
    out = []
    for name, want in pin["files"].items():
        with open(os.path.join(SPEC_DIR, "upstream", name), "rb") as handle:
            if lf_sha256(handle.read()) != want:
                out.append("spec/upstream/%s differs from the pinned commit" % name)
    for name, data in (("logger_code", g.LOGGER_CODE), ("bootstrap_code", g.BOOTSTRAP_CODE)):
        if hashlib.sha256(data).hexdigest() != pin["blobs"][name]["sha256"]:
            out.append("%s differs from the camera-proven bytes" % name)
    return out
