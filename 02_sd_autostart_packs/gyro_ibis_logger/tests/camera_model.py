# -*- coding: utf-8 -*-
"""离线相机模型 / Offline camera: runs the real ARM64 bytes (State 8 wrapper + loader, S9AUTO, supervisor, logger).

Firmware functions are stubs, time is virtual.  Everything the stubs assume is listed in the README.
"""
from __future__ import annotations

import os
import random
import re
import struct
import sys

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(TESTS), "src"))

import layout as L  # noqa: E402
import build_pack  # noqa: E402
import extension  # noqa: E402
import supervisor  # noqa: E402
from kit.s9mod import bootrehearsal as br  # noqa: E402
from kit.s9mod import card  # noqa: E402
from unicorn import UC_ARCH_ARM64, UC_HOOK_CODE, UC_HOOK_MEM_WRITE, UC_MODE_ARM, UC_PROT_ALL, Uc  # noqa: E402
from unicorn import arm64_const as R  # noqa: E402

g = L.g
RET = struct.pack("<I", 0xD65F03C0)
SENTINEL, STACK, STACK_SIZE, HEAP, HEAP_SIZE = 0x140000000, 0x141000000, 0x80000, 0x142000000, 0x100000
MS = 24_000
FILES, MANIFEST = build_pack.build()
CARD_ERROR = 0xFFFFFFFF
#: A read that starts at the end of the file is an error, not 0 (lower layer 0xA407, both file systems).  A read that starts
#: before the end returns what is left.  The second camera run stopped here: version 1.1 read on to find the end.
READ_AT_END = 0x8000000B
#: The firmware's ALLOC serves one pool of 0x4000 bytes; each block costs 0x10 more, sizes are rounded up to 0x10.
#: The first camera run stopped here: version 1.0 asked for 0x5900.
POOL_SIZE, POOL_OVERHEAD = 0x4000, 0x10
FLUSH_ICACHE = 0x11C339188                          # called by the logger's bootstrap
EEPROM = (0x10F810000, 0x10F916400)


def power_on_noise(size: int, density: float, seed: int = 9) -> bytes:
    """Unused RAM as seen on the camera: 0xFF with single bits cleared at random."""
    rng = random.Random(seed)
    value = bytearray(b"\xff" * size)
    for _ in range(round(size * 8 * density)):
        bit = rng.randrange(size * 8)
        value[bit >> 3] &= ~(1 << (bit & 7))
    return bytes(value)


def c_printf(fmt: bytes, args: list) -> bytes:
    out, i = [], 0
    for tok in re.split(rb"(%0?\d*[dux])", fmt):
        m = re.fullmatch(rb"%(0?)(\d*)([dux])", tok)
        if not m:
            assert b"%" not in tok, fmt
            out.append(tok)
            continue
        v = args[i] & 0xFFFFFFFF
        i += 1
        if m.group(3) == b"d" and v & 0x80000000:
            v -= 1 << 32
        out.append((b"%x" % v if m.group(3) == b"x" else str(v).encode()).rjust(int(m.group(2) or 0), b"0" if m.group(1) else b" "))
    return b"".join(out)


class Camera:
    def __init__(self, mode="AUTO", files=None, p09=True):
        self.files = dict(FILES)
        if mode is not None:
            self.files["S9GYRO.CFG"] = b"MODE=%s\r\n" % mode.encode()
        self.files.update(files or {})
        self.files = {k: v for k, v in self.files.items() if v is not None}
        self.X = [getattr(R, "UC_ARM64_REG_X%d" % i) for i in range(31)]
        self.uc = uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
        for a in (0x10F825000, 0x10FA4C000, 0x116AEA000, 0x11644B000, 0x116347000, 0x11F60B000, 0x1E009000, SENTINEL,
                  0x11C337000, 0x11C43D000, 0x11C873000, 0x11C9E6000, 0x11CA58000, 0x11CA59000, 0x11CA5E000, 0x11CAAB000,
                  0x11CB23000, 0x11CB24000, 0x11CB2A000, 0x11CBE9000, 0x11EE2A000, 0x11F0ED000):
            uc.mem_map(a, 0x1000, UC_PROT_ALL)
        for a, n in ((0x11E5A0000, 0x16000), (L.REGION, L.REGION_END - L.REGION), (STACK, STACK_SIZE), (HEAP, HEAP_SIZE)):
            uc.mem_map(a, n, UC_PROT_ALL)
        uc.mem_map(FLUSH_ICACHE & ~0xFFF, 0x1000, UC_PROT_ALL)
        uc.mem_write(FLUSH_ICACHE, RET)
        for site in (s[1] for s in L.SITES):
            try:
                uc.mem_read(site, 8)
            except Exception:
                uc.mem_map(site & ~0xFFF, 0x1000, UC_PROT_ALL)
        for name, where in (("fw21-wrapper.bin", br.WRAPPER), ("fw21-loader.bin", br.LOADER)):
            with open(os.path.join(br.ARCHIVE_CARD, name), "rb") as handle:
                uc.mem_write(where, handle.read())
        uc.mem_write(br.HOOK_SITE, struct.pack("<I", 0x94000000 | ((br.WRAPPER - br.HOOK_SITE) >> 2 & 0x3FFFFFF)))
        uc.mem_write(br.POINTER_SLOT, struct.pack("<Q", 0x11C758BE0))
        uc.mem_write(L.REGION, b"\xff" * (L.REGION_END - L.REGION))
        for a, v in L.FW_ANCHORS:
            uc.mem_write(a, struct.pack("<I", v))
        for a, stock, _new in (w for m in L.VIDEO_SPECS for w in L.video_words(m)):
            try:
                uc.mem_read(a, 8)
            except Exception:
                uc.mem_map(a & ~0xFFF, 0x1000, UC_PROT_ALL)
            uc.mem_write(a, struct.pack("<Q", stock))
        for name, a, original, _armed in L.SITES[:2]:
            uc.mem_write(a, struct.pack("<Q", original))
        uc.mem_write(g.DRIVE_BYTE, b"a")
        uc.mem_write(g.BIS_GLOBAL, struct.pack("<Q", g.BIS_STRUCT))
        if p09:
            self.unpack_p09()
        # behaviour the tests change
        self.card_init, self.post_result = 1, 0
        self.heap_shift, self.allocs, self.open_file, self.reads, self.on_read = 0, [], None, [], lambda count: None
        self.on_io = lambda kind, path, n: None
        self.heap, self.live_blocks, self.jobs, self.io, self.out, self.loader_result = HEAP, {}, [], [], {}, None
        self.now, self.next_tick, self.frame_period, self.next_frame, self.k = 10_000 * MS, 0, 0, None, 0
        self.stray, self.flushed = [], set()
        stubs = {br.CARD_INIT: self._card_init, br.CARD_READ: self._card_read, L.FILE_OPEN: self._open, L.FILE_READ: self._read,
                 L.FILE_CLOSE: self._close, br.ALLOC: self._alloc, br.FREE: self._free,
                 br.PRINTF: lambda a: 0, br.SLEEP: lambda a: 0, br.ORIGINAL_ENTRY: lambda a: 0, g.SPRINTF: self._sprintf,
                 g.JOB_POST: self._post, g.WRITE_FILE: lambda a: self._write("write", a),
                 g.APPEND_FILE: lambda a: self._write("append", a)}
        for a, fn in stubs.items():
            uc.mem_write(a, RET)
            uc.hook_add(UC_HOOK_CODE, self._stub, begin=a, end=a, user_data=fn)
        for blob, base in ((g.LOGGER_CODE, g.CODE_ADDR), (supervisor.code(), L.SUP_CODE)):
            for off in range(0, len(blob), 4):
                if struct.unpack_from("<I", blob, off)[0] & ~0x1F == 0xD53BE040:       # mrs xN, cntvct_el0
                    uc.hook_add(UC_HOOK_CODE, self._clock, begin=base + off, end=base + off)
        uc.hook_add(UC_HOOK_CODE, self._ic, begin=HEAP, end=HEAP + HEAP_SIZE - 1)
        uc.hook_add(UC_HOOK_CODE, self._ic, begin=L.EXT_CODE, end=L.REGION_END - 1)
        uc.hook_add(UC_HOOK_MEM_WRITE, self._stray, begin=0, end=L.REGION - 1)
        uc.hook_add(UC_HOOK_MEM_WRITE, self._stray, begin=L.REGION_END, end=SENTINEL)

    # ---- hooks ----
    def _clock(self, uc, address, size, user):
        word = struct.unpack("<I", uc.mem_read(address, 4))[0]
        if word & ~0x1F == 0xD53BE040:
            uc.reg_write(self.X[word & 0x1F], self.now)
            uc.reg_write(R.UC_ARM64_REG_PC, address + 4)

    def _ic(self, uc, address, size, user):
        word = struct.unpack("<I", uc.mem_read(address, 4))[0]
        if word & ~0x1F == 0xD50B7520:                                                  # ic ivau, xN
            self.flushed.add(uc.reg_read(self.X[word & 0x1F]) & ~63)

    def _stray(self, uc, access, address, size, value, user):
        self.stray.append((address, size, value & 0xFFFFFFFFFFFFFFFF))

    def _stub(self, uc, address, size, fn):
        a = [uc.reg_read(r) for r in self.X[:8]]
        ret = fn(a)
        for r in self.X[1:18]:
            uc.reg_write(r, 0xDEADBEEF00000000)
        uc.reg_write(self.X[0], ret & 0xFFFFFFFFFFFFFFFF)

    def cstr(self, p: int) -> bytes:
        return bytes(self.uc.mem_read(p, 400)).split(b"\0")[0]

    def _card_init(self, a):
        return self.card_init

    def _card_read(self, a):
        data = self.files.get(self.cstr(a[0]).decode().upper().replace("A:\\", ""))
        if data is None:
            return CARD_ERROR
        if not data:
            return READ_AT_END
        data = data[:a[2] & 0xFFFFFFFF]
        self._into_block(a[1], a[2] & 0xFFFFFFFF)
        self.uc.mem_write(a[1], data)
        return len(data)

    def _into_block(self, start, size):
        """File data may only go into the loader's block, behind the module's code, sharing no cache line with either end."""
        (block, length), = self.live_blocks.items()
        code_end = block + (0 if start == block else len(self.files["S9AUTO.BIN"]))
        assert code_end <= start and start + size <= block + length, "read outside the buffer"
        assert start == block or (start % 64 == 0 and start + size <= (block + length) & ~63)

    def _open(self, a):
        assert a[2:4] == [2, 0] and self.open_file is None
        data = self.files.get(self.cstr(a[1]).decode().upper().replace("A:\\", ""))
        if data is None:
            return 0x80000012
        self.open_file = [a[0], data, 0]
        self.uc.mem_write(a[0], b"\x01" * L.FILE_OBJECT)
        return 0

    def _read(self, a):
        obj, data, pos = self.open_file
        size = a[2] & 0xFFFFFFFF
        assert obj == a[0]
        self._into_block(a[1], size)
        self.reads.append(size)
        forced = self.on_read(len(self.reads))
        if forced is not None:
            return forced
        if pos >= len(data):
            return READ_AT_END
        part = data[pos:pos + size]
        self.uc.mem_write(a[1], part)
        self.open_file[2] = pos + len(part)
        return len(part)

    def _close(self, a):
        assert self.open_file[0] == a[0]
        self.open_file = None
        return 0

    def _alloc(self, a):
        size = a[0] & 0xFFFFFFFF
        self.allocs.append(size)
        used = sum((s + 15 & ~15) + POOL_OVERHEAD for s in list(self.live_blocks.values()) + [size])
        if used > POOL_SIZE:
            return 0
        p, self.heap = self.heap + self.heap_shift, self.heap + 0x1000
        self.uc.mem_write(p, b"\xa5" * size)
        self.live_blocks[p] = size
        return p

    def _free(self, a):
        self.uc.mem_write(a[0], b"\xdd" * self.live_blocks.pop(a[0]))
        return 0

    def _sprintf(self, a):
        s = c_printf(self.cstr(a[1]), a[2:8])
        self.uc.mem_write(a[0], s + b"\0")
        return len(s)

    def _post(self, a):
        if self.post_result:
            return self.post_result
        assert self.cstr(a[3]) == b"" and a[1] == a[2] == 0
        self.jobs.append(a[0])
        return 0

    def _write(self, kind, a):
        path, n = self.cstr(a[0]).decode(), a[2] & 0xFFFFFFFF
        ret = self.on_io(kind, path, n)
        if ret is None:
            data, ret = bytes(self.uc.mem_read(a[1], n)), n
            self.out[path] = (b"" if kind == "write" else self.out[path]) + data
        self.io.append((kind, path, ret, self.recording()))
        return ret

    # ---- memory ----
    def rd(self, a, n):
        return bytes(self.uc.mem_read(a, n))

    def u32(self, a):
        return struct.unpack("<I", self.uc.mem_read(a, 4))[0]

    def state(self, off):
        return self.u32(L.STATE + off)

    def site(self, index):
        _n, a, original, armed = L.SITES[index]
        v = struct.unpack("<Q", self.rd(a, 8))[0]
        return "original" if v == original else "armed" if v == armed else "other"

    def video(self, mode=L.M_4KOG60):
        """How many of the video mode's words are (stock, new)."""
        words = L.video_words(mode)
        now = [struct.unpack("<Q", self.rd(a, 8))[0] for a, _s, _n in words]
        return sum(v == s for v, (_a, s, _n) in zip(now, words)), sum(v == n for v, (_a, _s, n) in zip(now, words))

    def sites(self):
        return [self.site(i) for i in range(3)]

    def unpack_p09(self, frame=None):
        self.uc.mem_write(L.P09_ANCHOR, struct.pack("<Q", L.P09_ANCHOR_QWORD))
        self.uc.mem_write(L.SITES[2][1], struct.pack("<Q", L.SITES[2][2] if frame is None else frame))

    # ---- running code ----
    def _go(self, start, end, sp, count):
        self.uc.reg_write(R.UC_ARM64_REG_SP, sp)
        self.uc.emu_start(start, end, count=count)
        pc = self.uc.reg_read(R.UC_ARM64_REG_PC)
        assert pc == end, "stopped at %#x instead of %#x" % (pc, end)

    def boot(self):
        """HOOK -> wrapper -> loader -> S9AUTO -> ... -> back in the firmware."""
        sp = STACK + STACK_SIZE - 0x1000
        for r in self.X:
            self.uc.reg_write(r, 0)
        end = br.HOOK_SITE + 4
        self._go(br.HOOK_SITE, end, sp, 60_000_000)
        assert self.uc.reg_read(R.UC_ARM64_REG_SP) == sp
        assert not self.live_blocks and self.open_file is None, "heap block not freed or file not closed"
        self.loader_result = self.u32(0x11E5AAA04)
        return self

    def hook(self, index, resume, free):
        """Run one hook site; every register the original instruction would leave must be the same."""
        _n, a, original, _armed = L.SITES[index]
        regs = [0x1111 * (i + 1) for i in range(31)]
        sp = STACK + 0x20000
        for r, v in zip(self.X, regs):
            self.uc.reg_write(r, v)
        self._go(a, resume, sp, 3_000_000)
        got = [self.uc.reg_read(r) for r in self.X]
        frame = {0: 0x50, 1: 0, 2: 0x40}[index]
        assert self.uc.reg_read(R.UC_ARM64_REG_SP) == sp - frame, "sp after %s" % _n
        for i in range(31):
            if i not in free:
                assert got[i] == regs[i], "x%d changed by the %s hook" % (i, _n)
        if index == 1:
            assert got[1] == g.IBIS_SITE & ~0xFFF

    def job(self, entry):
        sp = STACK + 0x60000
        for i in range(19, 30):
            self.uc.reg_write(self.X[i], 0x5000 + i)
        self.uc.reg_write(self.X[0], 0)
        self.uc.reg_write(self.X[30], SENTINEL)
        self._go(entry, SENTINEL, sp, 80_000_000)
        assert self.uc.reg_read(R.UC_ARM64_REG_SP) == sp
        assert [self.uc.reg_read(self.X[i]) for i in range(19, 30)] == [0x5000 + i for i in range(19, 30)]

    def tick(self, n=1):
        for _ in range(n):
            self.hook(0, g.IMU_RESUME, range(9, 18))
            jobs, self.jobs = self.jobs, []
            for entry in jobs:
                self.job(entry)
            self.now += 1000 * MS

    # ---- recording ----
    def recording(self):
        return self.rd(g.REC_SIGNAL[0], 1)[0] == g.REC_SIGNAL[2]

    def set_rec(self, on):
        self.uc.mem_write(g.REC_SIGNAL[0], bytes([g.REC_SIGNAL[2] if on else 0]))

    def number(self, file, folder=103):
        self.uc.mem_write(g.CLIPNUM_ADDR, struct.pack("<HH", folder, file))

    def live(self):
        k = self.k
        self.k += 1
        raw = (4096 * ((k * 7) % 900 - 450), -4096 * ((k * 3) % 500), 1000 * k - 99)
        pos = (128 * ((k * 5) % 3000 - 1500), -128 * ((k * 11) % 2500) + 700, 256 * (k % 700) - 9000)
        self.uc.mem_write(g.BIS_STRUCT + g.BIS_LIVE_GYRO, struct.pack("<iii", *raw))
        self.uc.mem_write(g.BIS_STRUCT + 0x2FC, struct.pack("<iii", *pos))
        self.uc.mem_write(g.BIS_STRUCT + 0x4FC, struct.pack("<I", 343003))
        self.hook(1, g.IBIS_RESUME, [1] + list(range(9, 18)))
        return tuple(g.pack_sample(v) for v in raw), tuple(g.pack_sample(v, g.IBIS_SHIFT) for v in pos)

    def record(self, file, samples, frame_ticks, first_ms=503.2, tick_every=500):
        """One clip: 500 Hz samples, video frames from first_ms on, scheduler every second.  -> (gyro, ibis, lag ms)"""
        self.number(file - 1)
        self.live()
        self.set_rec(True)
        self.now += 2 * MS
        t0, gyro, ibis, due = self.now, [], [], None if first_ms is None else round(first_ms * MS)
        for i in range(samples):
            self.now = t0 + i * 2 * MS
            a, b = self.live()
            gyro.append(a)
            ibis.append(b)
            while due is not None and due <= i * 2 * MS + 2 * MS - 1:
                self.now = t0 + due
                self.hook(2, L.SITES[2][1] + 4, range(9, 18))
                due += frame_ticks
            if i % tick_every == tick_every - 1:
                now = self.now
                self.tick()
                self.now = now
        self.now = t0 + samples * 2 * MS
        self.set_rec(False)
        self.live()
        self.number(file)
        self.live()
        lag = None if first_ms is None else (round(first_ms * MS) - g.FRAME_LEAD_TICKS) / MS
        return gyro, ibis, lag

    def status(self) -> str:
        return self.out.get("a:\\S9GYRO.TXT", b"").decode()


def damaged(offset, value=0x5A):
    b = bytearray(FILES["S9GYRO.DAT"])
    b[offset] ^= value
    return bytes(b)
