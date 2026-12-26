# -*- coding: utf-8 -*-
"""gyro_ibis_logger 离线测试 / Offline tests.  Run: python tests/test_gyro_ibis_logger_pack.py"""
from __future__ import annotations

import os
import re
import struct
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from camera_model import CARD_ERROR, EEPROM, FILES, HEAP, HEAP_SIZE, L, MANIFEST, Camera, br, build_pack, card, damaged, extension, g, power_on_noise, supervisor  # noqa: E402
from unicorn import UC_HOOK_MEM_READ  # noqa: E402
import analyze_dump  # noqa: E402
import s9auto_gyro as loader  # noqa: E402

OK = loader.ST_OK
T30, T24, T60 = L.frame_ticks(1), L.frame_ticks(2), 400_400
KW30 = dict(zip(("fps", "frame", "crop", "readout_ms"), L.VIDEO[1]))
KW24 = dict(zip(("fps", "frame", "crop", "readout_ms"), L.VIDEO[2]))
KW6K24 = dict(zip(("fps", "frame", "crop", "readout_ms"), L.VIDEO[4]))


def path(file, ext="GCSV"):
    return g.expected_path(103, file, ext)


def files_of(cam, file):
    """Extensions of the files written for a clip."""
    return sorted(p.rsplit(".", 1)[1] for p in cam.out if p.startswith(path(file, "")))


ONE, RAW = ["JSONL"], ["GCSV", "IBS", "TXT"]


class Static(unittest.TestCase):
    def test_committed_files_are_up_to_date(self):
        self.assertEqual(build_pack.differences(), [])

    def test_upstream_is_pinned(self):
        self.assertEqual(L.upstream_problems(), [])

    def test_one_instruction_of_the_logger_changes(self):
        image = L.logger_image()
        changed = [g.CODE_ADDR + i for i in range(0, len(image), 4) if image[i:i + 4] != g.LOGGER_CODE[i:i + 4]]
        self.assertEqual((len(image), changed), (len(g.LOGGER_CODE), [L.W_GCSV]))

    def test_loader_file(self):
        module = card.parse(FILES["S9AUTO.BIN"])
        self.assertEqual(card.verify(module), [])
        self.assertLessEqual(len(module.body), loader.MAX_BODY)

    def test_default_config_is_the_memory_check(self):
        self.assertTrue(FILES["S9GYRO.CFG"].startswith(b"MODE=CHECK\r\n"))

    def test_memory_map(self):
        used = [(a, a + len(d), n) for n, a, d, _f in L.segments(supervisor.code(), extension.code())]
        used += [(L.STATE, L.STATE_END, "state"), (g.TEXT_ADDR, g.TEXT_ADDR + g.TEXT_SIZE, "text"),
                 (g.RING_ADDR, max(L.ibis_layout()["end"], L.gcsv_layout()["end"]), "samples")]
        used.sort()
        for (_a, end, n), (start, _e, m) in zip(used, used[1:]):
            self.assertLessEqual(end, start, "%s overlaps %s" % (n, m))
        self.assertGreaterEqual(used[0][0], L.REGION)                  # above State 8 and its reserved page
        self.assertLessEqual(used[-1][1], L.REGION_END)
        for _n, a, _o, _w in L.SITES:
            self.assertEqual(a % 8, 0)                                 # one store changes the whole instruction pair
        self.assertLessEqual(L.S_ZERO + 8, L.CLIP_TAB - L.STATE)
        self.assertLessEqual(L.SUMS + 4 * L.BLOCKS, L.TEXT)

    def test_only_the_first_instruction_of_a_site_changes(self):
        for _n, _a, original, armed in L.SITES:
            self.assertEqual(original >> 32, armed >> 32)

    def test_status_text_fits(self):
        check = {"check", "bits", "data", "worst", "dump", "pass", "stop", "more"}
        logging = {"clips", "last", "rate"}
        size = lambda v: len(re.sub(r"%0?8?[udx]", "4294967295", v))
        for skip, extra in ((logging, {}), (check, extension.LINES)):  # the two kinds of status file
            text = sum(size(v) for k, v in supervisor.LINES.items() if k not in skip) + sum(map(size, extra.values()))
            self.assertLess(text + max(map(len, supervisor.STATES)) + 3, L.TEXT_MAX)

    def test_no_forbidden_address_in_the_code(self):
        for blob in (FILES["S9AUTO.BIN"], FILES["S9GYRO.DAT"]):
            for i in range(0, len(blob) - 7, 4):
                v = struct.unpack_from("<Q", blob, i)[0]
                self.assertFalse(EEPROM[0] <= v < EEPROM[1])


class Boot(unittest.TestCase):
    """HOOK -> State 8 wrapper -> loader -> S9AUTO -> S9GYRO.DAT -> supervisor."""

    def nothing_installed(self, cam, code):
        self.assertEqual(cam.loader_result, OK + code)
        # not one byte outside heap, stack and State 8's own words
        self.assertEqual(cam.rd(L.REGION, L.REGION_END - L.REGION), b"\xff" * (L.REGION_END - L.REGION))
        self.assertEqual([s for s in cam.stray if not 0x11E5AA000 <= s[0] < 0x11E5AB000], [])
        self.assertRegex(cam.status(), r"^S9GYRO %s: NOT INSTALLED, ERROR %d, DETAIL [0-9A-F]{8}, SECTOR [0-9A-F]{8}, CONFIG [0-9A-F]{8}\. See README\.\r\n$" % (L.VERSION, code))

    def test_normal_start(self):
        cam = Camera().boot()
        self.assertEqual(cam.loader_result, OK)
        self.assertEqual(cam.sites(), ["armed", "original", "original"])
        self.assertEqual([s[0] for s in cam.stray if not 0x11E5AA000 <= s[0] < 0x11E5AB000], [L.SITES[0][1]])
        for name, a, data, _f in L.segments(supervisor.code(), extension.code()):
            self.assertEqual(cam.rd(a, len(data)), data, name)
            if name in ("supervisor", "bootstrap", "logger"):
                self.assertLessEqual(set(range(a & ~63, a + len(data), 64)), cam.flushed, name)
        self.assertIn(L.SITES[0][1] & ~63, cam.flushed)
        cam.tick(L.READY_TICKS - 1)
        self.assertEqual(cam.sites(), ["armed", "original", "original"])
        cam.tick(1)
        self.assertEqual(cam.sites(), ["armed"] * 3)
        cam.tick(8)
        self.assertIn("state: logger ready", cam.status())
        self.assertNotIn("not understood", cam.status())

    def test_repository_rehearsal(self):
        """The same start in the repository's own rehearsal machine (bootrehearsal.py)."""
        self.assertEqual(br.scan_unsupported(card.disassemble(loader.body()[:loader.code_size()], base=HEAP)), [])
        words = {}
        for a, v in L.FW_ANCHORS:
            words[a] = v
        for _n, a, original, _w in L.SITES:
            words[a], words[a + 4] = original & 0xFFFFFFFF, original >> 32
        block, starts, sizes, position = 0x11F200000, [], [], [0]

        def alloc(m):
            sizes.append(m.get(0) & 0xFFFFFFFF)
            return block

        def rewind(m):
            position[0] = 0
            return 0

        def read(m):
            part = FILES["S9GYRO.DAT"][position[0]:position[0] + (m.get(2) & 0xFFFFFFFF)]
            self.assertEqual(len(part), L.SECTOR)                      # never at or past the end
            position[0] += len(part)
            m.mem.write_bytes(m.get(1), part)
            return len(part)

        def init(m):
            starts.append(m.get(0))
            return 0
        done = br.rehearse(dict(FILES), firmware_words=words, alloc_base=block, limit=2_000_000, extra_hooks={
            br.ALLOC: ("ALLOC", alloc), br.FREE: ("FREE", lambda m: 0), L.FILE_OPEN: ("FILE_OPEN", rewind),
            L.FILE_READ: ("FILE_READ", read), L.FILE_CLOSE: ("FILE_CLOSE", lambda m: 0), L.E_INIT: ("SUPERVISOR_INIT", init)})
        self.assertEqual((done.unknown, done.lr_mismatches, starts), ([], [], [L.M_CHECK]))
        self.assertEqual(set(sizes), {loader.MODULE_BUFFER})
        self.assertEqual(done.memory.read(L.SITES[0][1], 8), L.SITES[0][3])
        self.assertEqual(done.memory.read(0x11E5AAA04, 4), OK)

    def test_missing_data_file(self):
        cam = Camera(files={"S9GYRO.DAT": None}).boot()
        self.nothing_installed(cam, 5)
        self.assertIn("DETAIL 80000012, SECTOR 11000000, CONFIG 0000000B.", cam.status())                 # the firmware's own error code

    def test_damaged_data_file(self):
        good = FILES["S9GYRO.DAT"]
        for blob, code in ((good[:-16], 6), (good[:-L.SECTOR], 5), (good[:L.SECTOR], 5), (damaged(0), 6), (damaged(12), 6), (damaged(4), 6), (damaged(8), 7),
                           (damaged(0x20), 7), (damaged(L.SECTOR), 7), (damaged(0x2000), 7), (damaged(len(good) - 1), 7), (good[:16], 6), (b"", 5)):
            with self.subTest(size=len(blob), code=code):
                self.nothing_installed(Camera(files={"S9GYRO.DAT": blob}).boot(), code)

    def test_no_memory_is_requested(self):
        """First camera run, version 1.0: ALLOC(0x5900) returned 0, because the firmware's pool has only 0x4000 bytes."""
        cam = Camera()
        cam.live_blocks = {}
        self.assertEqual(cam._alloc([0x5900]), 0)
        for shift in (0, 16, 32, 48):                                  # the pool aligns to 16 bytes only
            cam = Camera()
            cam.heap_shift = shift
            cam.boot()
            self.assertEqual((cam.loader_result, set(cam.allocs)), (OK, {loader.MODULE_BUFFER}))
            self.assertEqual(set(cam.reads), {L.SECTOR})
            for name, a, data, _f in L.segments(supervisor.code(), extension.code()):
                self.assertEqual(cam.rd(a, len(data)), data, name)

    def test_the_file_is_never_read_past_its_end(self):
        """Second camera run, version 1.1: a read that starts at the end of the file fails with 0x8000000B."""
        cam = Camera().boot()
        self.assertEqual((cam.loader_result, len(cam.reads)), (OK, 2 * len(FILES["S9GYRO.DAT"]) // L.SECTOR))
        cam = Camera()
        cam.live_blocks = {HEAP: loader.MODULE_BUFFER}
        cam.uc.mem_write(HEAP, b"A:\\S9GYRO.DAT\0")
        cam._open([HEAP + 64, HEAP, 2, 0])
        results = [cam._read([HEAP + 64, HEAP + 0x5C0, L.SECTOR]) for _ in range(len(FILES["S9GYRO.DAT"]) // L.SECTOR + 1)]
        self.assertEqual((set(results[:-1]), results[-1]), ({L.SECTOR}, 0x8000000B))     # the model does what the firmware does

    def test_data_after_the_announced_end_is_ignored(self):
        for extra in (b"\0", bytes(L.SECTOR)):
            self.assertEqual(Camera(files={"S9GYRO.DAT": FILES["S9GYRO.DAT"] + extra}).boot().loader_result, OK)

    def test_read_error_while_checking(self):
        for at in (1, 2, 20):
            cam = Camera()
            cam.on_read = lambda count: 0x8000000B if count == at else None
            self.nothing_installed(cam.boot(), 5)
            self.assertIn("DETAIL 8000000B, SECTOR 120000%02X, " % (at - 1), cam.status())

    def test_read_error_or_changed_file_while_copying(self):
        sectors = len(FILES["S9GYRO.DAT"]) // L.SECTOR
        for at in (1, 2, 20):
            cam = Camera()
            cam.on_read = lambda count: 0x8000000B if count == sectors + at else None
            cam.boot()
            self.assertEqual((cam.loader_result, cam.sites()), (OK + 5, ["original"] * 3))
            self.assertIn("DETAIL 8000000B, SECTOR 220000%02X, " % (at - 1), cam.status())
        cam = Camera()

        def swap(count):
            if count == sectors + 4:
                cam.open_file[1] = damaged(0x3000)
        cam.on_read = swap
        cam.boot()
        self.assertEqual((cam.loader_result, cam.sites()), (OK + 7, ["original"] * 3))

    def test_changed_hook_site(self):
        for i in range(3):
            for delta in (1, 1 << 40):
                with self.subTest(site=L.SITES[i][0], delta=delta):
                    cam = Camera()
                    _n, a, original, _w = L.SITES[i]
                    cam.uc.mem_write(a, struct.pack("<Q", original ^ delta))
                    cam.boot()
                    if i < 2:
                        self.nothing_installed(cam, 3)
                        continue
                    self.assertEqual(cam.loader_result, OK)            # P09 may still be arriving: decided later
                    cam.tick(12)
                    self.assertEqual(cam.sites(), ["armed", "original", "other"])
                    self.assertIn("a hook site has unknown contents", cam.status())

    def test_the_serial_version_is_armed(self):
        cam = Camera()
        cam.uc.mem_write(L.small.IMU_HOOK_ADDR, struct.pack("<Q", L.small.armed_hook_qword()))
        self.nothing_installed(cam.boot(), 3)

    def test_osd_or_other_firmware(self):
        for a, v in L.FW_ANCHORS:
            cam = Camera()
            cam.uc.mem_write(a, struct.pack("<I", v ^ 0x100))
            self.nothing_installed(cam.boot(), 2)
            self.assertIn("DETAIL %08X" % (v ^ 0x100), cam.status())

    def test_card_failure(self):
        cam = Camera()
        cam.card_init = 0                                              # State 8's loader already stops here
        cam.boot()
        self.assertEqual((cam.sites(), cam.out), (["original"] * 3, {}))

    def test_config(self):
        for text, mode, bad in ((b"MODE=CHECK", 0, 0), (b"MODE=GCSV\n", 1, 0), (b"MODE=6K30\r\nx", 2, 0), (b"MODE=4K24", 3, 0),
                                (b"MODE=AUTO", 4, 0), (b"MODE=4KOG60\r\n", 5, 0), (b"MODE=6KOG\r\n", 6, 0), (b"MODE=6KOG", 6, 0), (b"MODE=6K65\r\n", 7, 0), (b"MODE=6K\r\n", 0, 1), (b"MODE=6K24\r\n", 0, 1), (b"MODE=4K60", 0, 1), (b"\xef\xbb\xbfMODE=AUTO", 4, 0), (None, 0, 1), (b"", 0, 1), (b"MODE=8K30", 0, 1),
                                (b"mode=AUTO", 0, 1), (b"MODE AUTO", 0, 1), (b"MODE=AU", 0, 1), (b"x" * 5000, 0, 1),
                                (FILES["S9GYRO.CFG"], 0, 0)):
            with self.subTest(text=text and text[:12]):
                cam = Camera(mode=None, files={"S9GYRO.CFG": text}).boot()
                self.assertEqual((cam.loader_result, cam.state(L.S_MODE), cam.state(L.S_CFG_BAD)), (OK, mode, bad))
                cam.tick(12)
                self.assertEqual("not understood" in cam.status(), bool(bad))


class LateVideoModule(unittest.TestCase):
    def test_p09_arrives_later(self):
        for garbage in (0, L.SITES[2][2]):                             # hook site not there yet, or there before the anchor
            cam = Camera(p09=False)
            cam.uc.mem_write(L.SITES[2][1], struct.pack("<Q", garbage))
            cam.boot()
            cam.tick(40)
            self.assertEqual(cam.sites()[:2], ["armed", "original"])
            self.assertIn("waiting for the video module", cam.status())
            cam.unpack_p09()
            cam.tick(L.READY_TICKS)
            self.assertEqual(cam.sites(), ["armed"] * 3)
            cam.tick(8)
            self.assertIn("ready at start 0; ready after about 41 s", cam.status())
            gyro, ibis, lag = cam.record(7704, 700, T30)
            cam.tick(4)
            self.assertEqual(cam.out[path(7704, "JSONL")], g.expected_jsonl(gyro, ibis[::2], 2, lag_ms=lag, **KW30))

    def test_p09_never_arrives(self):
        cam = Camera(p09=False).boot()
        cam.tick(L.WAIT_TICKS + 30)
        self.assertEqual(cam.sites()[:2], ["armed", "original"])
        self.assertIn("nothing is logged", cam.status())
        self.assertEqual(sum(p.endswith("TXT") for _k, p, _r, _rec in cam.io), 2)

    def test_not_installed_during_a_recording(self):
        cam = Camera().boot()
        cam.set_rec(True)
        cam.tick(20)
        self.assertEqual(cam.sites(), ["armed", "original", "original"])
        self.assertEqual(cam.io, [])
        cam.set_rec(False)
        cam.tick(1)
        self.assertEqual(cam.sites(), ["armed"] * 3)


class Clips(unittest.TestCase):
    def ready(self, mode, **kw):
        cam = Camera(mode, **kw).boot()
        cam.tick(12)
        self.assertEqual(cam.sites(), ["armed"] * 3)
        return cam

    def test_known_modes(self):
        for mode, ticks, kw in (("6K30", T30, KW30), ("4K24", T24, KW24), ("AUTO", T30, KW30), ("AUTO", T24, KW24),
                                ("6KOG", T30, KW30), ("6KOG", T24, KW6K24)):
            with self.subTest(mode=mode, fps=kw["fps"]):
                cam = self.ready(mode)
                gyro, ibis, lag = cam.record(7704, 1600, ticks)
                cam.tick(12)
                self.assertEqual(files_of(cam, 7704), ONE)
                self.assertEqual(cam.out[path(7704, "JSONL")], g.expected_jsonl(gyro, ibis[::2], 2, lag_ms=lag, **kw))
                self.assertIn("folder 103 file 7704, start measured 1", cam.status())
                self.assertRegex(cam.status(), r"frame rate x1000 (2997\d|2397\d), JSONL written 1")
                self.assertFalse(any(rec for *_x, rec in cam.io))

    def test_mode_follows_the_clip(self):
        cam = self.ready("AUTO")
        for k, (ticks, kw) in enumerate(((T30, KW30), (T24, KW24), (T30, KW30))):
            gyro, ibis, lag = cam.record(7704 + k, 900 + 100 * k, ticks)
            cam.tick(4)
            self.assertEqual(cam.out[path(7704 + k, "JSONL")], g.expected_jsonl(gyro, ibis[::2], 2, lag_ms=lag, **kw))

    def test_queued_clips_of_different_modes(self):
        cam = self.ready("AUTO")
        a = cam.record(7704, 900, T24)
        b = cam.record(7705, 900, T30)
        cam.tick(8)
        for file, (gyro, ibis, lag), kw in ((7704, a, KW24), (7705, b, KW30)):
            self.assertEqual(cam.out[path(file, "JSONL")], g.expected_jsonl(gyro, ibis[::2], 2, lag_ms=lag, **kw))

    def test_6kog(self):
        """Both 6K open gate rates in one mode, also when clips of both wait for the writer."""
        self.assertEqual((KW6K24["fps"], KW6K24["frame"], KW6K24["crop"], KW6K24["readout_ms"]), ("23.98", (5952, 3968), (5952, 3968), 25.0))
        self.assertEqual(L.VIDEO[2], ("23.98", (3840, 2160), (5952, 3348), 20.3))      # 4K24 and AUTO keep theirs
        cam, clips = self.ready("6KOG"), []
        for file, ticks, kw in ((7704, T24, KW6K24), (7705, T30, KW30), (7706, T24, KW6K24), (7707, 960_000, None), (7708, T30, KW30)):
            clips.append((file, kw, cam.record(file, 900, ticks, first_ms=528.8 + 17.5 if ticks == T24 else 503.2)))
        self.assertNotIn(path(7708), cam.out)                          # still queued: every page is chosen after the next recordings
        cam.tick(20)
        for file, kw, (gyro, ibis, lag) in clips:
            if kw is None:                                             # 25p in between: no JSONL, and no effect on its neighbours
                self.assertNotIn(path(file, "JSONL"), cam.out)
                self.assertEqual(cam.out[path(file, "TXT")], L.NO_JSONL)
                self.assertEqual(cam.out[path(file)], g.expected_gcsv(gyro, lag_ms=lag))
                self.assertEqual(files_of(cam, file), RAW)
                continue
            self.assertEqual(cam.out[path(file, "JSONL")], g.expected_jsonl(gyro, ibis[::2], 2, lag_ms=lag, **kw))
            self.assertEqual(files_of(cam, file), ONE)
        self.assertIn("clips written 5, waiting 0, not logged 0, lost 0", cam.status())

    def test_no_jsonl_when_the_frame_rate_does_not_fit(self):
        t25, t24, t60 = 960_000, 1_000_000, 400_400
        for mode, ticks, samples in (("6K30", T24, 900), ("4K24", T30, 900), ("AUTO", t25, 900), ("AUTO", t60, 900), ("4K24", t25, 900),
                                     ("6KOG", t25, 900), ("6KOG", t60, 900), ("6KOG", 480_480, 900), ("6KOG", 800_000, 6000), ("6KOG", t24, 6000),
                                     ("AUTO", 800_000, 6000), ("4K24", t24, 6000)):       # 30.00 and 24.00 need a longer clip
            with self.subTest(mode=mode, ticks=ticks):
                cam = self.ready(mode)
                gyro, _ibis, lag = cam.record(7704, samples, ticks)
                cam.tick(12)
                self.assertEqual(files_of(cam, 7704), RAW)
                self.assertEqual(cam.out[path(7704, "IBS")][:8], g.IBIS_MAGIC)
                self.assertEqual(cam.out[path(7704, "TXT")], L.NO_JSONL)
                self.assertEqual(cam.out[path(7704)], g.expected_gcsv(gyro, lag_ms=lag))
                self.assertIn("JSONL written 0", cam.status())

    def test_short_clip_or_missing_frames(self):
        for samples, first in ((520, 503.2), (900, None), (900, 1700.0)):  # < 24 frames; no frame seen; first frame too late
            cam = self.ready("AUTO")
            cam.record(7704, samples, T30, first)
            cam.tick(12)
            self.assertIn(path(7704), cam.out)
            self.assertIn(path(7704, "IBS"), cam.out)
            self.assertNotIn(path(7704, "JSONL"), cam.out)
            self.assertIn("JSONL written 0", cam.status())

    def test_no_known_start_keeps_the_raw_files(self):
        """The writer itself makes no JSONL then, so the raw files must not be skipped."""
        cam = self.ready("6KOG")
        cam.uc.mem_write(L.W_GCSV - 4, struct.pack("<I", 0x52800015))   # mov w21, #0 instead of the store before the branch
        cam.record(7704, 900, T30)
        cam.tick(12)
        self.assertIn("JSONL written 1", cam.status())                 # what choose_page expected
        self.assertEqual(files_of(cam, 7704), ["GCSV", "IBS"])

    def test_card_error_is_tried_again(self):
        cam, count = self.ready("6KOG"), []

        def on_io(kind, p, n):
            if p.endswith(".JSONL"):
                count.append(kind)
                return -5 if len(count) == 2 else None
        cam.on_io = on_io
        gyro, ibis, lag = cam.record(7704, 1600, T30)
        cam.tick(30)
        self.assertEqual(count.count("write"), 2)
        self.assertEqual(files_of(cam, 7704), ONE)
        self.assertEqual(cam.out[path(7704, "JSONL")], g.expected_jsonl(gyro, ibis[::2], 2, lag_ms=lag, **KW30))

    def test_gcsv_mode(self):
        cam = self.ready("GCSV")
        gyro, _i, lag = cam.record(7704, 1200, T24)
        cam.tick(12)
        self.assertEqual(cam.out[path(7704)], g.expected_gcsv(gyro, lag_ms=lag))
        self.assertEqual(sorted(cam.out), sorted([path(7704), "a:\\S9GYRO.TXT"]))
        self.assertEqual(cam.u32(g.CTRL_ADDR + g.C_CAP), 500 * L.GCSV_SECONDS)

    def test_status_file_never_disturbs_a_recording(self):
        cam = self.ready("AUTO")
        for k in range(3):
            cam.record(7704 + k, 800, T30, tick_every=50)
        cam.tick(30)
        self.assertFalse(any(rec for *_x, rec in cam.io))
        self.assertIn("clips written 3, waiting 0, not logged 0, lost 0", cam.status())
        writes = len(cam.io)
        cam.tick(200)
        self.assertEqual(len(cam.io), writes)                          # idle: no card access

    def test_status_waits_after_a_recording(self):
        cam = self.ready("AUTO")
        cam.uc.mem_write(g.DRIVE_BYTE, b"b")                           # other card slot: not logged, so the logger stays idle
        cam.record(7704, 600, T30)
        cam.io.clear()
        cam.tick(2)
        self.assertEqual(cam.io, [])
        cam.tick(6)
        self.assertIn("clips written 0, waiting 0, not logged 1", cam.status())

    def test_status_file_errors(self):
        cam = self.ready("AUTO")
        cam.on_io = lambda kind, p, n: -5 if p.endswith("S9GYRO.TXT") else None
        cam.record(7704, 800, T30)
        cam.tick(300)
        failed = [x for x in cam.io if x[2] == -5]
        self.assertEqual(len(failed), L.MAX_WERR)                      # then it gives up until the next recording
        self.assertIn(path(7704, "JSONL"), cam.out)
        cam.on_io = lambda *a: None
        cam.record(7705, 800, T30)
        cam.tick(12)
        self.assertIn("clips written 2", cam.status())

    def test_worker_queue_refuses(self):
        cam = Camera("AUTO").boot()
        cam.post_result = 5
        cam.tick(20)
        self.assertEqual((cam.io, cam.state(L.S_JBUSY)), ([], 0))
        cam.post_result = 0
        cam.tick(2)
        self.assertIn("logger ready", cam.status())

    def test_hook_lost_later(self):
        cam = self.ready("AUTO")
        cam.uc.mem_write(L.SITES[1][1], struct.pack("<Q", L.SITES[1][2]))
        cam.tick(8)
        self.assertIn("a hook was overwritten", cam.status())
        self.assertEqual(cam.site(1), "original")                      # reported, not fought over


class FullHeight65(unittest.TestCase):
    """MODE=6K65: 20 firmware words and a tile table for 4768x3968, with a complete JSONL at 29.97p and 23.98p."""
    M, N = L.M_6K65, 20
    KW = {T30: dict(KW30, frame=(4768, 3968), crop=(4768, 3968)), T24: dict(KW6K24, frame=(4768, 3968), crop=(4768, 3968))}

    def test_word_list(self):
        words = L.video_words(self.M)
        other = {a for _n, a, _o, _w in L.SITES} | {a & ~7 for a, _v in L.FW_ANCHORS} | {L.P09_ANCHOR} | {a for a, _s, _n in L.video_words()}
        self.assertEqual((len(words), len({a for a, _s, _n in words})), (self.N, self.N))
        for a, stock, new in words:
            self.assertTrue(a % 8 == 0 and 0x11C336000 <= a < 0x11E5AA000 and stock != new and a not in other, hex(a))
            self.assertFalse(L.REGION <= new < L.REGION_END and new != L.TILES_65, hex(a))        # nothing points at the logger
        self.assertEqual([a for a, _s, new in words if new == L.TILES_65], [0x11D627E18])
        self.assertEqual((struct.unpack_from("<2H", L.TILES_65_DATA), 75 * 32 % 96), ((2, 75), 0))

    def test_applied(self):
        cam = Camera("6K65").boot()
        self.assertEqual((cam.loader_result, cam.video(self.M), cam.video(), cam.state(L.S_VID)), (OK, (0, self.N), (31, 0), extension.V_APPLIED))
        outside = {s[0] for s in cam.stray if not 0x11E5AA000 <= s[0] < 0x11E5AB000}
        self.assertEqual(outside, {a for a, _s, _n in L.video_words(self.M)} | {L.SITES[0][1]})
        for a in (0x11C7844F0, 0x11CA8E048, 0x11CA8E058):              # the words that are code
            self.assertIn(a & ~63, cam.flushed)
        cam.tick(20)
        self.assertEqual(cam.sites(), ["armed"] * 3)
        self.assertIn("6K full height 6:5, 4768x3968: applied, %d of %d firmware words in place now" % (self.N, self.N), cam.status())
        self.assertNotIn("4K open gate 59.94p: ", cam.status())
        self.assertNotIn("not measured", cam.status())
        cam.record(7704, 3000, T30)
        cam.tick(20)
        self.assertEqual(cam.rd(L.TILES_65, 0x40), L.TILES_65_DATA)    # the logger never touches the tile table

    def test_clips(self):
        cam, clips = Camera("6K65").boot(), []
        cam.tick(12)
        for file, ticks in ((7704, T30), (7705, T24), (7706, 960_000), (7707, T30)):
            clips.append((file, ticks, cam.record(file, 1600, ticks)))
        cam.tick(20)
        for file, ticks, (gyro, ibis, lag) in clips:
            if ticks not in self.KW:                                   # 25p
                self.assertEqual(cam.out[path(file, "TXT")], L.NO_JSONL)
                self.assertNotIn(path(file, "JSONL"), cam.out)
                continue
            self.assertEqual(cam.out[path(file, "JSONL")], g.expected_jsonl(gyro, ibis[::2], 2, lag_ms=lag, **self.KW[ticks]))
            self.assertEqual(files_of(cam, file), ONE)
            self.assertIn(b'"cropX":592,"cropY":0,"cropWidth":4768,"cropHeight":3968', cam.out[path(file, "JSONL")])
        self.assertIn("clips written 4, waiting 0, not logged 0, lost 0", cam.status())

    def test_one_unknown_word_and_nothing_is_written(self):
        """Then the camera records stock 6K, so the JSONL must describe stock 6K."""
        for i, (a, stock, _new) in enumerate(L.video_words(self.M)):
            cam = Camera("6K65")
            cam.uc.mem_write(a, struct.pack("<Q", stock ^ 1 << 40))
            cam.boot()
            self.assertEqual((cam.video(self.M), cam.state(L.S_VID)), ((self.N - 1, 0), extension.V_REFUSED), i)
            self.assertEqual({s[0] for s in cam.stray if not 0x11E5AA000 <= s[0] < 0x11E5AB000}, {L.SITES[0][1]})
        cam.tick(20)
        self.assertIn("6:5, 4768x3968: NOT applied, nothing changed: 1 of %d words are not stock, first %x = %016x" % (self.N, a, stock ^ 1 << 40), cam.status())
        gyro, ibis, lag = cam.record(7704, 1600, T30)
        cam.tick(12)
        self.assertEqual(cam.out[path(7704, "JSONL")], g.expected_jsonl(gyro, ibis[::2], 2, lag_ms=lag, **KW30))

    def test_a_word_that_does_not_keep_its_value(self):
        cam, reads = Camera("6K65"), []
        a = L.video_words(self.M)[9][0]

        def on_read(uc, access, address, size, value, user):
            reads.append(address)
            if len(reads) == 3:
                uc.mem_write(a, struct.pack("<Q", 0x1234))
        cam.uc.hook_add(UC_HOOK_MEM_READ, on_read, begin=a, end=a + 7)
        cam.boot()
        self.assertEqual((cam.video(self.M), cam.state(L.S_VID)), ((self.N, 0), extension.V_FAILED))
        self.assertEqual(cam.rd(L.VARIANTS + L.VARIANT_SIZE, L.VARIANT_SIZE), L.variant_page(1))
        cam.tick(20)
        self.assertIn("1 of %d words did not keep the new value, first %x = %016x; undone" % (self.N, a, 0x1234), cam.status())

    def test_warm_restart(self):
        cam = Camera("6K65").boot()
        cam.boot()
        self.assertEqual((cam.video(self.M), cam.state(L.S_VID)), ((0, self.N), extension.V_APPLIED))
        cam.tick(12)
        gyro, ibis, lag = cam.record(7704, 1600, T30)
        cam.tick(12)
        self.assertEqual(cam.out[path(7704, "JSONL")], g.expected_jsonl(gyro, ibis[::2], 2, lag_ms=lag, **self.KW[T30]))


class OpenGate60(unittest.TestCase):
    """MODE=4KOG60: 31 firmware words, checked first; GCSV + IBS, no JSONL."""

    def test_word_list(self):
        words = L.video_words()
        other = {a for _n, a, _o, _w in L.SITES} | {a & ~7 for a, _v in L.FW_ANCHORS} | {L.P09_ANCHOR}
        self.assertEqual((len(words), len({a for a, _s, _n in words})), (31, 31))
        for a, stock, new in words:
            self.assertTrue(a % 8 == 0 and 0x11C336000 <= a < 0x11E5AA000 and stock != new and a not in other, hex(a))

    def test_applied(self):
        cam = Camera("4KOG60").boot()
        self.assertEqual((cam.loader_result, cam.video(), cam.state(L.S_VID)), (OK, (0, 31), extension.V_APPLIED))
        outside = {s[0] for s in cam.stray if not 0x11E5AA000 <= s[0] < 0x11E5AB000}
        self.assertEqual(outside, {a for a, _s, _n in L.video_words()} | {L.SITES[0][1]})
        self.assertIn(0x11CA8E130 & ~63, cam.flushed)                  # the one word that is code
        cam.tick(20)
        self.assertEqual(cam.sites(), ["armed"] * 3)
        self.assertIn("applied, 31 of 31 firmware words in place now", cam.status())
        self.assertIn("no JSONL", cam.status())
        cam.uc.mem_write(L.video_words()[3][0], bytes(8))              # overwritten later: the next status file shows it
        cam.record(7704, 600, T60)
        cam.tick(12)
        self.assertIn("applied, 30 of 31 firmware words", cam.status())

    def test_one_unknown_word_and_nothing_is_written(self):
        for i, (a, stock, _new) in enumerate(L.video_words()):
            cam = Camera("4KOG60")
            cam.uc.mem_write(a, struct.pack("<Q", stock ^ 1 << 40))
            cam.boot()
            self.assertEqual((cam.video(), cam.state(L.S_VID)), ((30, 0), extension.V_REFUSED), i)
            self.assertEqual({s[0] for s in cam.stray if not 0x11E5AA000 <= s[0] < 0x11E5AB000}, {L.SITES[0][1]})
        cam.tick(20)
        self.assertIn("NOT applied, nothing changed: 1 of 31 words are not stock, first %x = %016x" % (a, stock ^ 1 << 40), cam.status())
        self.assertIn("state: logger ready", cam.status())             # logging itself still works

    def test_a_word_that_does_not_keep_its_value(self):
        cam, reads = Camera("4KOG60"), []
        a = L.video_words()[9][0]

        def on_read(uc, access, address, size, value, user):
            reads.append(address)
            if len(reads) == 3:                                        # compare with new, with stock, write, compare again
                uc.mem_write(a, struct.pack("<Q", 0x1234))
        cam.uc.hook_add(UC_HOOK_MEM_READ, on_read, begin=a, end=a + 7)
        cam.boot()
        self.assertEqual((cam.video(), cam.state(L.S_VID)), ((31, 0), extension.V_FAILED))
        cam.tick(20)
        self.assertIn("1 of 31 words did not keep the new value, first %x = %016x; undone" % (a, 0x1234), cam.status())

    def test_warm_restart(self):
        cam = Camera("4KOG60").boot()
        cam.boot()
        self.assertEqual((cam.video(), cam.state(L.S_VID)), ((0, 31), extension.V_APPLIED))
        a, stock, _new = L.video_words()[0]
        cam.uc.mem_write(a, struct.pack("<Q", stock))                  # a mixture is not accepted
        cam.boot()
        self.assertEqual((cam.video(), cam.state(L.S_VID), cam.state(L.S_VN)), ((1, 30), extension.V_REFUSED, 30))

    def test_other_modes_leave_the_words_alone(self):
        for mode, number in L.MODES.items():
            if number in L.VIDEO_SPECS:
                continue
            cam = Camera(mode)
            for a, _s, _n in L.video_words() + L.video_words(L.M_6K65):
                cam.uc.mem_write(a, struct.pack("<Q", 0x55))           # whatever they hold
            cam.boot()
            cam.tick(20)
            self.assertEqual({s[0] for s in cam.stray if 0x11CA8E130 <= s[0] < 0x11E5AA000 and s[0] not in [x[1] for x in L.SITES]}, set())
            self.assertNotIn("59.94p", cam.status())
            self.assertNotIn("6:5", cam.status())

    def test_clip(self):
        for ticks, rate in ((T60, "5994\\d"), (T30, "2997\\d")):        # no JSONL either way
            cam = Camera("4KOG60").boot()
            cam.tick(12)
            gyro, _i, lag = cam.record(7704, 1600, ticks)
            cam.tick(12)
            self.assertEqual(cam.out[path(7704)], g.expected_gcsv(gyro, lag_ms=lag))
            self.assertEqual(cam.out[path(7704, "IBS")][:8], g.IBIS_MAGIC)
            self.assertNotIn(path(7704, "JSONL"), cam.out)
            self.assertEqual(cam.out[path(7704, "TXT")], L.NO_JSONL_4KOG60)
            self.assertRegex(cam.status(), r"frame rate x1000 %s, JSONL written 0" % rate)
            self.assertIn("start measured 1", cam.status())

    def test_frame_numbers_at_59_94p(self):
        """The logger's own JSONL writer at this rate, with made-up timing: ready for the day the timing is known."""
        kw = dict(fps="59.94", frame=(3840, 2160), crop=(5952, 3968), readout_ms=15.0)
        cam = Camera("4KOG60").boot()
        cam.tick(12)
        page = g.build_ctrl(L.ibis_layout(), readout_ms=15.0)
        at = L.VARIANTS + 3 * L.VARIANT_SIZE
        cam.uc.mem_write(at, page[g.C_HEADER:g.C_QUEUE] + g.build_json_page(**kw) + page[g.C_HDR_LEN:g.C_HDR_LEN + 8])
        gyro, ibis, lag = cam.record(7704, 5000, T60)
        cam.tick(12)
        text = cam.out[path(7704, "JSONL")]
        self.assertEqual(text, g.expected_jsonl(gyro, ibis[::2], 2, lag_ms=lag, **kw))
        self.assertGreater(text.count(b"\n"), 550)


class WarmRestart(unittest.TestCase):
    """The power switch can leave RAM and hooks in place; the loader then runs again."""

    def test_restart(self):
        for mode in ("AUTO", "CHECK"):
            cam = Camera("AUTO").boot()
            cam.tick(12)
            cam.record(7704, 400, T30)                                 # not written yet: lost, as documented
            cam.files["S9GYRO.CFG"] = b"MODE=%s" % mode.encode()
            cam.boot()
            self.assertEqual((cam.loader_result, cam.sites()), (OK, ["armed", "original", "original"]))
            cam.tick(12)
            self.assertEqual(files_of(cam, 7704), [])
            if mode == "AUTO":
                gyro, ibis, lag = cam.record(7705, 900, T30)
                cam.tick(4)
                self.assertEqual(cam.out[path(7705, "JSONL")], g.expected_jsonl(gyro, ibis[::2], 2, lag_ms=lag, **KW30))
            else:
                self.assertIn("memory check only", cam.status())

    def test_restart_with_a_bad_card_leaves_the_running_logger(self):
        cam = Camera("AUTO").boot()
        cam.tick(12)
        cam.files["S9GYRO.DAT"] = damaged(0x3000)
        cam.boot()
        self.assertEqual((cam.loader_result, cam.sites()), (OK + 7, ["armed"] * 3))


class CheckMode(unittest.TestCase):
    def test_clean_memory(self):
        cam = Camera("CHECK").boot()
        before = cam.rd(L.REGION, L.REGION_END - L.REGION)
        for start, end in ((0, L.STATE - L.REGION), (L.STATE_END - L.REGION, L.SUP_CODE - L.REGION),
                           (L.SUP_CODE + 0x1000 - L.REGION, len(before))):
            self.assertEqual(before[start:end], b"\xff" * (end - start))   # only the supervisor and its state were written
        cam.tick(25)
        cam.set_rec(True)
        checks = cam.state(L.S_CHECKS)
        cam.tick(40)
        self.assertGreater(cam.state(L.S_CHECKS), checks)              # it also checks while recording
        cam.set_rec(False)
        cam.tick(20)
        self.assertEqual(cam.sites(), ["armed", "original", "original"])
        self.assertIn("recordings seen 1", cam.status())
        self.assertIn("words that look like data 0 in 0 blocks, first block -1", cam.status())
        self.assertIn("RESULT: not finished", cam.status())            # no 20 checks yet
        cam.tick(200)
        self.assertIn("RESULT: PASS\r\n", cam.status())
        self.assertRegex(cam.status(), r"memory checks \d+, changed blocks 0, first changed block -1")
        self.assertFalse(any(rec for *_x, rec in cam.io))
        after = cam.rd(L.REGION, len(before))
        self.assertEqual(after[L.SUP_CODE + 0x1000 - L.REGION:], before[L.SUP_CODE + 0x1000 - L.REGION:])

    def test_every_part_is_watched(self):
        for a in (L.REGION, L.STATE - 8, g.TEXT_ADDR, L.SUP_CODE - 1, g.CTRL_ADDR, g.RING_ADDR + 0x50001, L.VARIANTS, L.REGION_END - 1):
            cam = Camera("CHECK").boot()
            cam.tick(5)
            cam.uc.mem_write(a, b"\x7e")
            cam.tick(20)
            self.assertIn("changed blocks 1, first changed block %d\r\n" % ((a - L.REGION) // L.BLOCK), cam.status(), hex(a))

    def test_memory_in_use_before_the_start(self):
        cam = Camera("CHECK")
        cam.uc.mem_write(L.REGION + 0x60010, bytes(0x2000))
        cam.boot()
        cam.tick(20)
        self.assertIn("changed blocks 0", cam.status())
        self.assertIn("words that look like data 1024 in 2 blocks, first block 48\r\n", cam.status())
        self.assertIn("RESULT: STOP", cam.status())

    def finish(self, cam):
        cam.tick(20)
        cam.set_rec(True)
        cam.tick(20)
        cam.set_rec(False)
        cam.tick(190)
        return cam.status()

    def test_power_on_noise_passes(self):
        """Third camera run: every block differed from 0xFF.  Up to the density of the worst sample read back (6 bits of 128)."""
        for density in (0.0001, 0.016, 0.047):
            cam = Camera("CHECK")
            noise = power_on_noise(L.REGION_END - L.REGION, density)
            cam.uc.mem_write(L.REGION, noise)
            status = self.finish(cam.boot())
            self.assertIn("RESULT: PASS\r\n", status)
            want = analyze_dump.analyze(cam.out["a:\\S9GYRO.BIN"])
            bits = sum(b for b, _h in want["blocks"])
            self.assertIn("cleared bits per million %u, per block min %u max %u\r\n" % (
                bits * 1_000_000 // L.CHECKED_BITS, min(want["blocks"])[0], max(want["blocks"])[0]), status)
            worst = int(re.search(r"one word (\d+), offset (\d+)", status)[1])
            offset = int(re.search(r"one word (\d+), offset (\d+)", status)[2])
            self.assertEqual(worst, max(want["histogram"]))
            self.assertEqual(64 - struct.unpack_from("<Q", noise, offset)[0].bit_count(), worst)
            self.assertIn("RESULT: only single-bit noise", analyze_dump.report(cam.out["a:\\S9GYRO.BIN"]))

    def test_data_hidden_in_noise_is_found(self):
        noise = power_on_noise(L.REGION_END - L.REGION, 0.016)
        for data in (struct.pack("<Q", 0x11F0ED7D0), struct.pack("<Q", 7), b"DCIM\\103", bytes(8), struct.pack("<hhhh", 300, -20, 5, 1000)):
            for a in (L.REGION + 0x100, L.STATE - 8, L.SUP_CODE - 8, g.CTRL_ADDR, L.REGION_END - 8):
                cam = Camera("CHECK")
                cam.uc.mem_write(L.REGION, noise)
                cam.uc.mem_write(a, data)
                cam.boot()
                self.assertEqual((cam.state(L.S_DATA), cam.state(L.S_DBLK), cam.state(L.S_DFIRST)), (1, 1, (a - L.REGION) // L.BLOCK))
        status = self.finish(cam)
        self.assertIn("RESULT: STOP", status)
        text = analyze_dump.report(cam.out["a:\\S9GYRO.BIN"])
        self.assertIn("0x%X  %s" % (a, data[::-1].hex()), text)

    def test_a_change_gives_stop(self):
        cam = Camera("CHECK").boot()
        cam.tick(20)
        cam.uc.mem_write(L.REGION + 0x40000, b"\xfe")
        self.assertIn("RESULT: STOP", self.finish(cam))

    def test_pass_needs_a_recording_and_the_video_module(self):
        cam = Camera("CHECK").boot()
        cam.tick(230)
        self.assertIn("RESULT: not finished", cam.status())
        self.assertIn("RESULT: not finished", self.finish(Camera("CHECK", p09=False).boot()))

    def test_dump_is_the_region_and_is_written_once(self):
        cam = Camera("CHECK")
        cam.uc.mem_write(L.REGION, power_on_noise(L.REGION_END - L.REGION, 0.01))
        cam.boot()
        cam.tick(10)
        dump = cam.out["a:\\S9GYRO.BIN"]
        self.assertEqual(len(dump), L.REGION_END - L.REGION)
        self.assertEqual(dump[0x10000:], cam.rd(L.REGION + 0x10000, len(dump) - 0x10000))
        self.assertIn("S9GYRO.BIN parts written 32 of 32", cam.status())
        cam.tick(100)
        self.assertEqual(sum(p.endswith("BIN") for _k, p, _r, _rec in cam.io), L.DUMP_CHUNKS)

    def test_dump_stops_for_a_recording_and_gives_up_on_errors(self):
        cam = Camera("CHECK").boot()
        cam.on_io = lambda kind, p, n: cam.set_rec(True) if len(cam.io) == 7 else None
        cam.tick(10)
        self.assertEqual((len(cam.io), any(rec for *_x, rec in cam.io[:7])), (8, False))
        cam.on_io = lambda *a: None
        cam.set_rec(False)
        cam.tick(20)
        self.assertEqual(len(cam.out["a:\\S9GYRO.BIN"]), L.REGION_END - L.REGION)
        cam = Camera("CHECK").boot()
        cam.on_io = lambda kind, p, n: -5 if p.endswith("BIN") else None
        cam.tick(150)
        self.assertEqual(sum(p.endswith("BIN") for _k, p, _r, _rec in cam.io), L.MAX_DUMP_FAILS)
        self.assertIn("parts written 0 of 32", cam.status())

    def test_a_change_that_goes_away_is_remembered(self):
        cam = Camera("CHECK").boot()
        cam.uc.mem_write(L.REGION + 0x40000, bytes(0x5000))
        cam.set_rec(True)
        cam.tick(12)
        cam.uc.mem_write(L.REGION + 0x40000, b"\xff" * 0x5000)
        cam.tick(12)
        cam.set_rec(False)
        cam.tick(15)
        self.assertIn("changed blocks 3, first changed block 32", cam.status())


if __name__ == "__main__":
    unittest.main(warnings="ignore")
