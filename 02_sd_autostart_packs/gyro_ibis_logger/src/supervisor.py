# -*- coding: utf-8 -*-
"""常驻监督程序 / the supervisor: everything the serial console did, plus the checks it could not do.

It runs in front of the unmodified logger:
  tick   ~1 Hz on the logger's scheduler hook: waits for P09, installs the other two hooks, selects the JSONL page
         of the clip about to be written, asks for a status file.
  frame  in front of the logger's frame hook: first/last time and count of each clip's frames = its frame rate.
  job    in the camera's worker task: memory check and A:\\S9GYRO.TXT.
In CHECK mode no logger is installed; tick and job are all that runs.
"""
from __future__ import annotations

import functools

import layout as L
from s9auto_gyro import _bytes, assemble, call, mov64

g = L.g

STATES = ("logger ready",
          "waiting for the video module, nothing is logged yet",
          "a hook site has unknown contents, nothing is logged",
          "a hook was overwritten after installing, logging stopped",
          "memory check only, nothing is logged")

LINES = {
    "head": "S9GYRO %s for DC-S9 FW 0210\r\n" % L.VERSION,
    "mode": "mode %u (0 CHECK, 1 GCSV, 2 6K30, 3 4K24, 4 AUTO)\r\n",
    "badcfg": "S9GYRO.CFG missing or not understood, using CHECK\r\n",
    "state": "state: ",
    "time": "seconds since start, about %u; recordings seen %u\r\n",
    "p09": "video module ready at start %u; ready after about %u s\r\n",
    "check": "memory checks %u, changed blocks %u, first changed block %d\r\n",
    "bits": "at start: cleared bits per million %u, per block min %u max %u\r\n",
    "data": "at start: words that look like data %u in %u blocks, first block %d\r\n",
    "worst": "at start: most cleared bits in one word %u, offset %u\r\n",
    "dump": "S9GYRO.BIN parts written %u of %u\r\n",
    "pass": "RESULT: PASS\r\n",
    "stop": "RESULT: STOP, do not log, send S9GYRO.TXT and .BIN\r\n",
    "more": "RESULT: not finished, go on and record\r\n",
    "clips": "clips written %u, waiting %u, not logged %u, lost %u\r\n",
    "last": "last clip: folder %u file %u, start measured %u\r\n",
    "rate": "last clip: frame rate x1000 %u, JSONL written %u\r\n",
    "errors": "status writes failed %u, last logger file error %d\r\n",
}


def source() -> str:
    S = L.STATE
    strings = "\n".join("t_%s:\n    %s" % (k, _bytes(v.encode() + b"\0")) for k, v in LINES.items())
    states = "\n".join("n_%d:\n    %s" % (i, _bytes(v.encode() + b"\r\n\0")) for i, v in enumerate(STATES))
    pick = "\n".join("    adr x9, n_%d\n    cmp w10, #%d\n    b.eq j_state" % (i, i) for i in range(len(STATES)))
    gl = L.gcsv_layout()

    def put(name: str) -> str:
        return "adr x1, t_%s\n    bl put" % name

    def ld(reg: str, off: int) -> str:
        return "ldr %s, [x19, #%#x]" % (reg, off)

    def st(reg: str, off: int) -> str:
        return "str %s, [x19, #%#x]" % (reg, off)

    (_, sched, _, _), (_, live, live_o, live_a), (_, frame, frame_o, frame_a) = L.SITES
    return f"""
    b init
    b tick
    b frame_stub
    b job

    // ==== init(w0 mode | 0x100 config not understood), called once by the loader ====
init:
    stp x29, x30, [sp, #-0x20]!
    stp x19, x20, [sp, #0x10]
    {mov64('x19', S)}
    mov x9, x19
    {mov64('x10', L.STATE_END)}
i_zero:
    stp xzr, xzr, [x9], #16
    cmp x9, x10
    b.lo i_zero
    and w9, w0, #0xff
    {st('w9', L.S_MODE)}
    lsr w10, w0, #8
    {st('w10', L.S_CFG_BAD)}
    mov w10, #-1
    {st('w10', L.S_FIRST)}
    {st('w10', L.S_DFIRST)}
    {st('w10', L.S_BMIN)}
    mov w10, #1
    {st('w10', L.S_DIRTY)}
    bl p09_ready
    {st('w0', L.S_P09_BOOT)}
    {ld('w9', L.S_MODE)}
    cbz w9, i_check
    cmp w9, #{L.M_GCSV}
    b.ne i_done
    {mov64('x10', g.CTRL_ADDR)}        // gyro only: no IBIS log, more seconds
    {mov64('x11', gl['capacity'])}
    str w11, [x10, #{g.C_CAP:#x}]
    str wzr, [x10, #{g.C_I_CAP:#x}]
    mov w11, #1
    str w11, [x10, #{g.C_DECIM:#x}]
    str xzr, [x10, #{g.C_I_RING:#x}]
    b i_done
i_check:
    mov w20, #0
i_sum:
    mov w0, w20
    bl block_sum
    add x9, x19, #{L.SUMS - S:#x}
    str w0, [x9, w20, uxtw #2]
    mov w0, w20
    bl block_look
    add w20, w20, #1
    cmp w20, #{L.BLOCKS}
    b.lo i_sum
i_done:
    dsb sy
    ldp x19, x20, [sp, #0x10]
    ldp x29, x30, [sp], #0x20
    ret

block_range:                           // w0 block -> x0 start, x2 end.  Uses x0-x3
    mov w2, #{L.BLOCK:#x}
    cmp w0, #{(L.SUP_CODE - L.REGION) // L.BLOCK}
    mov w3, #0x1000                    // without the supervisor's page
    csel w2, w3, w2, eq
    cmp w0, #0
    mov w3, #{S - L.REGION:#x}         // without the state block
    csel w2, w3, w2, eq
    {mov64('x1', L.REGION)}
    add x0, x1, x0, lsl #{L.BLOCK.bit_length() - 1}
    add x2, x0, w2, uxtw
    ret

block_look:                            // w0 block: what did it hold at the start?  After block_sum.  Uses x0-x13
    mov x13, x30
    mov w12, w0
    bl block_range
    mov w3, #0                         // cleared bits
    mov w4, #0                         // words that look like data
    mov x5, #0x5555555555555555
    mov x6, #0x3333333333333333
    mov x7, #0x0f0f0f0f0f0f0f0f
    mov x8, #0x0101010101010101
o_word:
    ldr x9, [x0]
    mvn x9, x9
    and x10, x5, x9, lsr #1            // count the bits
    sub x9, x9, x10
    and x10, x6, x9, lsr #2
    and x9, x9, x6
    add x9, x9, x10
    add x9, x9, x9, lsr #4
    and x9, x9, x7
    mul x9, x9, x8
    lsr x9, x9, #56
    add w3, w3, w9
    cmp w9, #{L.DATA_BITS}
    cinc w4, w4, hs
    {ld('w10', L.S_WMAX)}
    cmp w9, w10
    b.ls o_next
    {st('w9', L.S_WMAX)}
    {mov64('x10', L.REGION)}
    sub x10, x0, x10
    {st('w10', L.S_WOFF)}
o_next:
    add x0, x0, #8
    cmp x0, x2
    b.lo o_word
    {ld('w9', L.S_BITS)}
    add w9, w9, w3
    {st('w9', L.S_BITS)}
    {ld('w9', L.S_BMIN)}
    cmp w3, w9
    csel w9, w3, w9, lo
    {st('w9', L.S_BMIN)}
    {ld('w9', L.S_BMAX)}
    cmp w3, w9
    csel w9, w3, w9, hi
    {st('w9', L.S_BMAX)}
    cbz w4, o_out
    {ld('w9', L.S_DATA)}
    add w9, w9, w4
    {st('w9', L.S_DATA)}
    {ld('w9', L.S_DBLK)}
    add w9, w9, #1
    {st('w9', L.S_DBLK)}
    cmp w9, #1
    b.ne o_out
    {st('w12', L.S_DFIRST)}
o_out:
    ret x13

block_sum:                             // w0 block -> w0 sum; reads memory, not stale cache.  Uses x0-x6
    mov x6, x30
    bl block_range
    mov x1, x0
b_clean:
    dc civac, x1
    add x1, x1, #64
    cmp x1, x2
    b.lo b_clean
    dsb sy
    mov x3, #0
    {mov64('x4', 0x100000001B3)}
b_add:
    ldr x5, [x0], #8
    eor x3, x3, x5
    mul x3, x3, x4
    eor x3, x3, x3, lsr #29
    cmp x0, x2
    b.lo b_add
    eor x0, x3, x3, lsr #32
    mov w0, w0
    ret x6

p09_ready:                             // -> w0 1 once P09 holds its code.  Uses x0, x9, x10
    {mov64('x9', L.P09_ANCHOR)}
    ldr x9, [x9]
    {mov64('x10', L.P09_ANCHOR_QWORD)}
    cmp x9, x10
    cset w0, eq
    ret

is_recording:                          // -> w0.  Uses x0
    {mov64('x0', g.REC_SIGNAL[0])}
    ldrb w0, [x0]
    cmp w0, #{g.REC_SIGNAL[2]}
    cset w0, eq
    ret

patch:                                 // x0 site, x1 qword
    str x1, [x0]
    dc civac, x0
    dsb ish
    ic ivau, x0
    dsb ish
    isb
    ret

    // ==== scheduler hook, ~1 Hz.  x19 state, w20 recording, x21 logger control page ====
tick:
    sub sp, sp, #0xd0
    stp x0, x1, [sp]
    stp x2, x3, [sp, #0x10]
    stp x4, x5, [sp, #0x20]
    stp x6, x7, [sp, #0x30]
    stp x8, x9, [sp, #0x40]
    stp x10, x11, [sp, #0x50]
    stp x12, x13, [sp, #0x60]
    stp x14, x15, [sp, #0x70]
    stp x16, x17, [sp, #0x80]
    stp x18, x30, [sp, #0x90]
    stp x19, x20, [sp, #0xa0]
    stp x21, x22, [sp, #0xb0]
    str x29, [sp, #0xc0]
    {mov64('x19', S)}
    {mov64('x21', g.CTRL_ADDR)}
    {ld('w9', L.S_TICKS)}
    add w9, w9, #1
    {st('w9', L.S_TICKS)}
    bl p09_ready
    {ld('w9', L.S_P09_TICK)}
    cbnz w9, k_rec
    cbz w0, k_rec
    {ld('w9', L.S_TICKS)}
    {st('w9', L.S_P09_TICK)}
k_rec:
    bl is_recording
    mov w20, w0
    {ld('w9', L.S_REC)}
    {st('w20', L.S_REC)}
    cbz w20, k_idle
    {st('wzr', L.S_SETTLE)}
    b k_mode
k_idle:
    {ld('w10', L.S_SETTLE)}
    add w10, w10, #1
    {st('w10', L.S_SETTLE)}
    cbz w9, k_mode
    {ld('w10', L.S_RECS)}              // a recording has just ended
    add w10, w10, #1
    {st('w10', L.S_RECS)}
    mov w10, #1
    {st('w10', L.S_DIRTY)}
    {st('wzr', L.S_WERR)}
k_mode:
    {ld('w9', L.S_MODE)}
    cbz w9, k_check
    bl install
    bl choose_page
    // ---- status file: only while the logger has nothing to do ----
    ldr w9, [x21, #{g.C_CLIPS:#x}]
    ldr w10, [x21, #{g.C_LOST:#x}]
    add w9, w9, w10
    ldr w10, [x21, #{g.C_SKIPPED:#x}]
    add w9, w9, w10
    {ld('w10', L.S_SEEN)}
    cmp w9, w10
    b.eq k_same
    {st('w9', L.S_SEEN)}
    mov w10, #1
    {st('w10', L.S_DIRTY)}
k_same:
    {ld('w9', L.S_DIRTY)}
    cbz w9, k_out
    ldr w9, [x21, #{g.C_BUSY:#x}]
    cbnz w9, k_out
    ldr w9, [x21, #{g.C_HEAD:#x}]
    ldr w10, [x21, #{g.C_TAIL:#x}]
    cmp w9, w10
    b.ne k_out
    {ld('w9', L.S_SETTLE)}
    cmp w9, #3
    b.lo k_out
    {ld('w9', L.S_WERR)}
    cmp w9, #{L.MAX_WERR}
    b.hs k_out
    {ld('w9', L.S_TICKS)}
    {ld('w10', L.S_LAST_W)}
    sub w9, w9, w10
    cmp w9, #5
    b.lo k_out
    b k_post
k_check:
    {ld('w9', L.S_TICKS)}
    {ld('w10', L.S_LAST_C)}
    sub w9, w9, w10
    cmp w9, #{L.CHECK_EVERY}
    b.lo k_out
k_post:
    {ld('w9', L.S_JBUSY)}
    cbnz w9, k_out
    mov w9, #1
    {st('w9', L.S_JBUSY)}
    dmb ish
    adr x0, job
    mov x1, #0
    mov x2, #0
    add x3, x19, #{L.S_ZERO:#x}
    {call(g.JOB_POST)}
    cbz w0, k_out
    {st('wzr', L.S_JBUSY)}
k_out:
    {ld('w9', L.S_MODE)}
    cmp w9, #0                         // the flags survive the loads below
    ldp x0, x1, [sp]
    ldp x2, x3, [sp, #0x10]
    ldp x4, x5, [sp, #0x20]
    ldp x6, x7, [sp, #0x30]
    ldp x8, x9, [sp, #0x40]
    ldp x10, x11, [sp, #0x50]
    ldp x12, x13, [sp, #0x60]
    ldp x14, x15, [sp, #0x70]
    ldp x16, x17, [sp, #0x80]
    ldp x18, x30, [sp, #0x90]
    ldp x19, x20, [sp, #0xa0]
    ldp x21, x22, [sp, #0xb0]
    ldr x29, [sp, #0xc0]
    add sp, sp, #0xd0
    b.eq k_plain
    b #{g.BOOTSTRAP_ADDR:#x}           // the camera-proven path: bootstrap, then the logger's scheduler
k_plain:
    stp x19, x20, [sp, #-0x50]!        // displaced instruction
    b #{g.IMU_RESUME:#x}

    // ---- install the live and frame hooks once P09 is there; afterwards watch them ----
install:
    stp x29, x30, [sp, #-0x10]!
    {ld('w9', L.S_INST)}
    cmp w9, #1
    b.hi h_ret
    {mov64('x11', live)}
    ldr x11, [x11]
    {mov64('x12', frame)}
    ldr x12, [x12]
    cbz w9, h_wait
    {mov64('x13', live_a)}
    {mov64('x14', frame_a)}
    cmp x11, x13
    b.ne h_lost
    cmp x12, x14
    b.eq h_ret
h_lost:
    mov w9, #3
    b h_state
h_wait:
    {ld('w9', L.S_TICKS)}
    cmp w9, #{L.WAIT_TICKS}
    b.ne h_look
    mov w9, #1                         // still waiting: say so in the status file
    {st('w9', L.S_DIRTY)}
h_look:
    bl p09_ready
    cbz w0, h_reset
    {ld('w9', L.S_READY)}
    add w9, w9, #1
    {st('w9', L.S_READY)}
    cmp w9, #{L.READY_TICKS}
    b.lo h_ret
    {mov64('x13', live_o)}
    {mov64('x14', frame_o)}
    cmp x11, x13
    b.ne h_changed
    cmp x12, x14
    b.ne h_changed
    cbnz w20, h_ret                    // not in the middle of a recording
    {mov64('x0', frame)}
    {mov64('x1', frame_a)}
    bl patch
    {mov64('x0', live)}
    {mov64('x1', live_a)}
    bl patch
    mov w9, #1
    b h_state
h_changed:
    mov w9, #2
h_state:
    {st('w9', L.S_INST)}
    mov w9, #1
    {st('w9', L.S_DIRTY)}
    b h_ret
h_reset:
    {st('wzr', L.S_READY)}
h_ret:
    ldp x29, x30, [sp], #0x10
    ret

    // ---- before a clip is written: does its measured frame rate fit the declared mode? ----
choose_page:
    stp x29, x30, [sp, #-0x10]!
    ldr w9, [x21, #{g.C_BUSY:#x}]
    cbnz w9, p_ret
    ldr w9, [x21, #{g.C_TAIL:#x}]
    ldr w10, [x21, #{g.C_HEAD:#x}]
    cmp w9, w10
    b.eq p_ret
    and w9, w9, #{g.QUEUE - 1}
    add x10, x21, #{g.C_QUEUE:#x}
    add x10, x10, x9, lsl #6          // the logger's clip entry
    add x11, x19, #{L.CLIP_TAB - S:#x}
    add x11, x11, x9, lsl #5          // our frame times
    ldr w9, [x10]
    cmp w9, #3
    b.ne p_ret
    mov w8, #0                         // page
    mov x7, #0                         // frame rate x 1000
    ldr x12, [x10, #{g.D_FRAME:#x}]
    cbz x12, p_have
    ldr x13, [x10, #{g.D_T_FIRST:#x}]
    sub x12, x12, x13
    {mov64('x13', g.FRAME_MAX_TICKS)}
    cmp x12, x13
    b.hi p_have
    ldp x12, x13, [x11]
    ldr w14, [x11, #16]
    cmp w14, #24                       // too few frames to tell
    b.lo p_have
    sub x12, x13, x12                  // ticks between the first and the last frame
    cbz x12, p_have
    sub w14, w14, #1                   // frame intervals
    {mov64('x7', g.COUNTER_HZ * 1000)}
    mul x7, x7, x14
    udiv x7, x7, x12
    mov w15, #{L.frame_ticks(1) & 0xFFFF:#x}
    movk w15, #{L.frame_ticks(1) >> 16:#x}, lsl #16
    bl rate_fits
    {ld('w9', L.S_MODE)}
    cmp w9, #{L.M_4K24}
    ccmp w0, #0, #4, ne                // 6K30 and AUTO accept 29.97p
    b.eq p_24
    mov w8, #1
    b p_have
p_24:
    mov w15, #{L.frame_ticks(2) & 0xFFFF:#x}
    movk w15, #{L.frame_ticks(2) >> 16:#x}, lsl #16
    bl rate_fits
    cbz w0, p_have
    {ld('w9', L.S_MODE)}
    cmp w9, #{L.M_4K24}                // 4K24 and AUTO accept 23.98p
    b.lo p_have
    mov w8, #2
p_have:
    {st('w7', L.S_FPS)}
    ldr w9, [x10, #{g.D_I_N:#x}]       // no IBIS log, no JSONL
    cmp w9, #2
    csel w9, w8, wzr, hs
    cmp w9, #0
    cset w9, ne
    ldr w12, [x10, #{g.D_EDGE_OK:#x}]
    and w9, w9, w12
    {st('w9', L.S_JSONL)}
    {ld('w9', L.S_VAR)}
    cmp w9, w8
    b.eq p_ret
    {st('w8', L.S_VAR)}
    {mov64('x9', L.VARIANTS)}
    mov w12, #{L.VARIANT_SIZE:#x}
    umaddl x9, w8, w12, x9
    add x10, x21, #{g.C_HEADER:#x}
    add x11, x21, #{g.C_QUEUE:#x}
p_header:
    ldp x12, x13, [x9], #16
    stp x12, x13, [x10], #16
    cmp x10, x11
    b.lo p_header
    add x10, x21, #{g.JSON_PAGE - g.CTRL_ADDR:#x}
    add x11, x10, #{g.JSON_PAGE_SIZE:#x}
p_json:
    ldp x12, x13, [x9], #16
    stp x12, x13, [x10], #16
    cmp x10, x11
    b.lo p_json
    ldr x12, [x9]
    str x12, [x21, #{g.C_HDR_LEN:#x}]
    dmb ish
p_ret:
    ldp x29, x30, [sp], #0x10
    ret
rate_fits:                             // x12 ticks, w14 intervals, w15 ticks per frame -> w0.  Uses x0, x1
    umull x0, w14, w15
    subs x0, x12, x0
    cneg x0, x0, mi
    {mov64('x1', 72_000)}              // 3 ms + 0.05 %: 23.98 and 24.00 differ by 0.1 %
    add x1, x1, x12, lsr #11
    cmp x0, x1
    cset w0, ls
    ret

    // ==== frame hook, once per recorded frame; then the logger's own.  Uses x9-x13 only ====
frame_stub:
    {mov64('x9', g.CTRL_ADDR)}
    ldr w10, [x9, #{g.C_CUR:#x}]
    cbz w10, v_out
    ldr w10, [x9, #{g.C_HEAD:#x}]
    sub w10, w10, #1
    and w10, w10, #{g.QUEUE - 1}
    add x11, x9, #{g.C_QUEUE:#x}
    add x11, x11, x10, lsl #6
    {mov64('x12', L.CLIP_TAB)}
    add x12, x12, x10, lsl #5
    mrs x13, cntvct_el0
    ldr x11, [x11, #{g.D_FRAME:#x}]
    cbnz x11, v_next
    stp x13, x13, [x12]                // the logger has not accepted a first frame yet: (re)start here
    mov w11, #1
    str w11, [x12, #16]
    b v_out
v_next:
    str x13, [x12, #8]
    ldr w11, [x12, #16]
    add w11, w11, #1
    str w11, [x12, #16]
v_out:
    b #{g.frame_entry_addr(g.LOGGER_CODE):#x}

    // ==== worker job.  x19 state, x20 end of the text, x21 control page ====
job:
    stp x29, x30, [sp, #-0x30]!
    stp x19, x20, [sp, #0x10]
    stp x21, x22, [sp, #0x20]
    {mov64('x19', S)}
    {mov64('x21', g.CTRL_ADDR)}
    {ld('w9', L.S_MODE)}
    cbnz w9, j_write
    mov w20, #0                        // block
    mov w22, #0                        // changed blocks
j_block:
    mov w0, w20
    bl block_sum
    add x9, x19, #{L.SUMS - S:#x}
    ldr w9, [x9, w20, uxtw #2]
    cmp w0, w9
    b.eq j_same
    add w22, w22, #1
    {ld('w9', L.S_FIRST)}
    cmp w20, w9
    b.hs j_same
    {st('w20', L.S_FIRST)}
j_same:
    add w20, w20, #1
    cmp w20, #{L.BLOCKS}
    b.lo j_block
    {ld('w9', L.S_CHANGED)}            // keep the worst result
    cmp w22, w9
    b.ls j_checked
    {st('w22', L.S_CHANGED)}
    mov w9, #1
    {st('w9', L.S_DIRTY)}
j_checked:
    {ld('w9', L.S_CHECKS)}
    add w9, w9, #1
    {st('w9', L.S_CHECKS)}
    cmp w9, #{L.PASS_CHECKS}
    b.ne j_dump
    {st('w9', L.S_DIRTY)}
    // ---- once: the whole region as a file, so that the bytes themselves can be judged ----
j_dump:
    {ld('w9', L.S_SETTLE)}
    cmp w9, #3
    b.lo j_dumped
    {ld('w9', L.S_DUMP)}
    cmp w9, #{L.DUMP_CHUNKS}
    b.eq j_dumped
    {ld('w9', L.S_DFAIL)}
    cmp w9, #{L.MAX_DUMP_FAILS}
    b.hs j_dumped
    mov w22, #0                        // parts written; always from the beginning
j_part:
    {st('w22', L.S_DUMP)}
    mov w9, #1
    {st('w9', L.S_DIRTY)}
    cmp w22, #{L.DUMP_CHUNKS}
    b.eq j_dumped
    bl is_recording
    cbnz w0, j_dumped                  // later again
    mov w2, #{L.DUMP_CHUNK:#x}
    {mov64('x1', L.REGION)}
    umaddl x1, w22, w2, x1
    adr x0, t_dump_path
    {mov64('x16', g.WRITE_FILE)}
    {mov64('x9', g.APPEND_FILE)}
    cmp w22, #0
    csel x16, x16, x9, eq
    blr x16
    add w22, w22, #1
    cmp w0, #{L.DUMP_CHUNK:#x}
    b.eq j_part
    {st('w0', L.S_IO)}
    {ld('w9', L.S_DFAIL)}
    add w9, w9, #1
    {st('w9', L.S_DFAIL)}
j_dumped:
    {ld('w10', L.S_TICKS)}
    {st('w10', L.S_LAST_C)}
    {ld('w9', L.S_LAST_W)}
    sub w9, w10, w9
    cmp w9, #{L.REWRITE_EVERY}
    b.hs j_settled
    {ld('w9', L.S_DIRTY)}
    cbz w9, j_out
j_settled:
    {ld('w9', L.S_SETTLE)}             // not while recording, nor right after
    cmp w9, #3
    b.lo j_out
j_write:
    {st('wzr', L.S_DIRTY)}
    {mov64('x20', L.TEXT)}
    {put('head')}
    {ld('w2', L.S_MODE)}
    {put('mode')}
    {ld('w9', L.S_CFG_BAD)}
    cbz w9, j_cfg_ok
    {put('badcfg')}
j_cfg_ok:
    {put('state')}
    {ld('w9', L.S_MODE)}
    mov w10, #4
    cbz w9, j_pick
    {ld('w9', L.S_INST)}               // 0 waiting, 1 installed, 2 changed, 3 lost
    cmp w9, #1
    csinc w10, w9, wzr, hi
    csel w10, wzr, w10, eq
j_pick:
{pick}
j_state:
    mov x1, x9
    bl put
    {ld('w2', L.S_TICKS)}
    {ld('w3', L.S_RECS)}
    {put('time')}
    {ld('w2', L.S_P09_BOOT)}
    {ld('w3', L.S_P09_TICK)}
    {put('p09')}
    {ld('w9', L.S_MODE)}
    cbnz w9, j_logger
    {ld('w2', L.S_CHECKS)}
    {ld('w3', L.S_CHANGED)}
    {ld('w4', L.S_FIRST)}
    {put('check')}
    {ld('w2', L.S_BITS)}
    {mov64('x9', 1_000_000)}
    umull x2, w2, w9
    {mov64('x9', L.CHECKED_BITS)}
    udiv x2, x2, x9
    {ld('w3', L.S_BMIN)}
    {ld('w4', L.S_BMAX)}
    {put('bits')}
    {ld('w2', L.S_DATA)}
    {ld('w3', L.S_DBLK)}
    {ld('w4', L.S_DFIRST)}
    {put('data')}
    {ld('w2', L.S_WMAX)}
    {ld('w3', L.S_WOFF)}
    {put('worst')}
    {ld('w2', L.S_DUMP)}
    mov w3, #{L.DUMP_CHUNKS}
    {put('dump')}
    adr x1, t_stop
    {ld('w9', L.S_CHANGED)}
    {ld('w10', L.S_DATA)}
    orr w9, w9, w10
    cbnz w9, j_result
    adr x1, t_more
    {ld('w9', L.S_CHECKS)}
    cmp w9, #{L.PASS_CHECKS}
    b.lo j_result
    {ld('w9', L.S_RECS)}
    cbz w9, j_result
    {ld('w9', L.S_P09_TICK)}
    cbz w9, j_result
    adr x1, t_pass
j_result:
    bl put
    {ld('w2', L.S_WERR)}
    mov w3, #0
    b j_last
j_logger:
    ldr w2, [x21, #{g.C_CLIPS:#x}]
    ldr w3, [x21, #{g.C_HEAD:#x}]
    ldr w9, [x21, #{g.C_TAIL:#x}]
    sub w3, w3, w9
    ldr w4, [x21, #{g.C_SKIPPED:#x}]
    ldr w5, [x21, #{g.C_LOST:#x}]
    {put('clips')}
    ldr w3, [x21, #{g.C_LAST_FILE:#x}]
    cbz w3, j_no_clip
    and w2, w3, #0xffff
    lsr w3, w3, #16
    ldr w4, [x21, #{g.C_MEASURED:#x}]
    {put('last')}
    {ld('w2', L.S_FPS)}
    {ld('w3', L.S_JSONL)}
    {put('rate')}
j_no_clip:
    {ld('w2', L.S_WERR)}
    ldr w3, [x21, #{g.C_LAST_ERR:#x}]
j_last:
    {put('errors')}
    bl is_recording
    cbnz w0, j_failed                  // not an error: try again later
    dsb sy
    adr x0, t_path
    {mov64('x1', L.TEXT)}
    sub w2, w20, w1
    mov w22, w2
    {call(g.WRITE_FILE)}
    {st('w0', L.S_IO)}
    cmp w0, w22
    b.eq j_ok
    {ld('w9', L.S_WERR)}
    add w9, w9, #1
    {st('w9', L.S_WERR)}
j_failed:
    mov w9, #1
    {st('w9', L.S_DIRTY)}
    b j_stamp
j_ok:
    {ld('w9', L.S_WRITES)}
    add w9, w9, #1
    {st('w9', L.S_WRITES)}
j_stamp:
    {ld('w9', L.S_TICKS)}
    {st('w9', L.S_LAST_W)}
j_out:
    dmb ish
    {st('wzr', L.S_JBUSY)}
    ldp x19, x20, [sp, #0x10]
    ldp x21, x22, [sp, #0x20]
    ldp x29, x30, [sp], #0x30
    mov w0, #0
    ret
put:                                   // x1 format, w2-w5 values: append a line at x20
    stp x29, x30, [sp, #-0x10]!
    mov x0, x20
    {call(g.SPRINTF)}
    add x20, x20, w0, uxtw
    ldp x29, x30, [sp], #0x10
    ret
t_path:
    {_bytes(b"a:" + bytes([92]) + b"S9GYRO.TXT" + bytes(1))}
t_dump_path:
    {_bytes(b"a:" + bytes([92]) + b"S9GYRO.BIN" + bytes(1))}
{strings}
{states}
    .balign 4
"""


@functools.lru_cache(maxsize=1)
def code() -> bytes:
    out = assemble(source(), L.SUP_CODE)
    if len(out) > L.SUP_CODE_MAX:
        raise ValueError("the supervisor does not fit: %d bytes" % len(out))
    return out
