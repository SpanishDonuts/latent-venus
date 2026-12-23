# -*- coding: utf-8 -*-
"""S9AUTO.BIN：装载器（S9C1，<= 2016 B）/ the loader run by fw21-loader at phase 2.

Order: firmware words and hook sites -> S9GYRO.CFG -> S9GYRO.DAT, pass 1 (length, tag, FNV) -> pass 2 (copy, caches,
FNV again) -> supervisor init -> scheduler hook.  Nothing outside its own buffer is written before pass 1 is good.
Position independent: it runs from the State 8 loader's temporary 0x800-byte buffer.

It allocates nothing.  The firmware's ALLOC (0x11CA5EEE0) serves a pool of only 0x4000 bytes, so version 1.0, which
asked for 0x5900, always failed.  Exactly the announced number of sectors is read: a further read, which version 1.1
used to find the end of the file, is an error in this firmware (0x8000000B).  File data goes through SECTOR bytes in the unused end of that 0x800-byte buffer.
"""
from __future__ import annotations

import functools

import layout as L
from kit.s9mod import card

MODULE_BUFFER, CFG_MAX = 0x800, 0x100
#: body + a 64-byte aligned sector buffer that shares no cache line with the code or with the next heap block
MAX_BODY = MODULE_BUFFER - 0x10 - 63 - L.SECTOR - 48

ST_OK = 0x53394700
E_CARD, E_FIRMWARE, E_SITE, _E_ALLOC, E_READ, E_HEADER, E_FNV, E_VERIFY, E_PHASE = range(1, 10)
MESSAGE = b"S9GYRO %s: NOT INSTALLED, ERROR 0, DETAIL 00000000, SECTOR 00000000, CONFIG 00000000. See README.\r\n" % L.VERSION.encode()
MESSAGE_DIGIT, MESSAGE_DETAIL, MESSAGE_STEP = MESSAGE.index(b"0, D"), MESSAGE.index(b"00000000"), 17
#: stack frame.  DETAIL: last value a check looked at.  PLACE: pass (1, 2) << 28 | call (1 open, 2 read) << 24 | sector.
#: CONFIG: what CARD_READ returned for S9GYRO.CFG.  The message shows the three in this order.
FRAME, OBJECT, DETAIL, PLACE, CONFIG = 0xA0, 0x60, 0x90, 0x94, 0x98


def mov64(reg: str, value: int) -> str:
    return L.g._mov64(reg, value)


def call(addr: int) -> str:
    return "%s\n    blr x16" % mov64("x16", addr)


def _tag(name: str) -> int:
    return int.from_bytes(name[:4].encode(), "little")


def _bytes(data: bytes) -> str:
    return ".byte " + ", ".join(str(b) for b in data)


def source() -> str:
    names = "\n".join("    .word %#x" % _tag(n) for n, _v in sorted(L.MODES.items(), key=lambda m: m[1]))
    sites = "\n".join("    .quad %#x, %#x, %#x" % s[1:] for s in L.SITES)
    anchors = "\n".join("    .quad %#x, %#x" % a for a in L.FW_ANCHORS)
    return f"""
    sub sp, sp, #{FRAME:#x}
    stp x29, x30, [sp]
    stp x19, x20, [sp, #0x10]
    stp x21, x22, [sp, #0x20]
    stp x23, x24, [sp, #0x30]
    stp x25, x26, [sp, #0x40]
    stp x27, x28, [sp, #0x50]
    stp wzr, wzr, [sp, #{DETAIL:#x}]
    str wzr, [sp, #{CONFIG:#x}]
    adr x19, body_end                  // sector buffer
    add x19, x19, #63
    and x19, x19, #0xffffffffffffffc0
    mov w21, #{E_PHASE}
    cmp w0, #2
    b.ne done
    mov w21, #{E_CARD}
    {call(L.CARD_INIT)}
    cmp w0, #1
    b.ne done
    // ---- firmware words, then the hook sites: original, or left over from this pack (warm restart) ----
    mov w21, #{E_FIRMWARE}
    adr x9, anchors
    mov w10, #{len(L.FW_ANCHORS)}
a_loop:
    ldp x11, x12, [x9], #16
    ldr w11, [x11]
    str w11, [sp, #{DETAIL:#x}]
    cmp w11, w12
    b.ne fail
    subs w10, w10, #1
    b.ne a_loop
    mov w21, #{E_SITE}
    adr x23, sites
    mov w10, #0
    mov x9, x23
s_loop:
    ldp x11, x12, [x9]
    ldr x13, [x9, #16]
    ldr x11, [x11]
    str w11, [sp, #{DETAIL:#x}]
    cmp x11, x12
    b.eq s_ok
    cmp x11, x13
    b.eq s_ok
    cmp w10, #2                        // the frame site is in P09, which may not be unpacked yet
    b.ne fail
s_ok:
    add x9, x9, #24
    add w10, w10, #1
    cmp w10, #3
    b.ne s_loop
    // ---- S9GYRO.CFG.  Missing or not understood = memory check only ----
    mov x24, x19
    stp xzr, xzr, [x24]
    adr x0, cfg_name
    mov x1, x24
    mov w2, #{CFG_MAX:#x}
    {call(L.CARD_READ)}
    str w0, [sp, #{CONFIG:#x}]
    mov w20, #{L.M_CHECK | 0x100:#x}
    cmp w0, #9
    b.lt cfg_done
    ldrb w9, [x24]
    cmp w9, #0xef                      // UTF-8 mark written by some editors
    b.ne cfg_nomark
    add x24, x24, #3
cfg_nomark:
    ldr w9, [x24]
    {mov64('x11', _tag('MODE'))}
    cmp w9, w11
    b.ne cfg_done
    ldrb w9, [x24, #4]
    cmp w9, #0x3d
    b.ne cfg_done
    ldur w10, [x24, #5]
    adr x11, names                     // in the order of the mode numbers
    mov w12, #0
c_loop:
    ldr w13, [x11], #4
    cmp w10, w13
    b.eq cfg_known
    add w12, w12, #1
    cmp w12, #{len(L.MODES)}
    b.ne c_loop
    b cfg_done
cfg_known:
    mov w20, w12
cfg_done:
    mov w26, #0x10000000               // pass 1: only check
    bl stream
    cbnz w21, fail
    // ---- every check has passed.  First undo hooks that survived a warm restart (frame, live, scheduler) ----
    add x24, x23, #48
    mov w25, #3
u_loop:
    ldp x0, x1, [x24]
    ldr x9, [x24, #16]
    ldr x10, [x0]
    cmp x10, x9
    b.ne u_next
    bl patch
u_next:
    sub x24, x24, #24
    subs w25, w25, #1
    b.ne u_loop
    mov w26, #0x20000000               // pass 2: copy
    bl stream
    cbnz w21, fail
    dsb ish
    isb
    mov w0, w20
    {mov64('x16', L.E_INIT)}
    blr x16
    mov w21, #{E_VERIFY}
    ldr x0, [x23]
    ldr x1, [x23, #16]
    bl patch
    ldr x9, [x0]
    str w9, [sp, #{DETAIL:#x}]
    cmp x9, x1
    b.ne fail
    mov w21, #0
    b done
fail:
    adr x1, message
    add w9, w21, #0x30
    strb w9, [x1, #{MESSAGE_DIGIT}]
    add x15, sp, #{DETAIL:#x}
    add x10, x1, #{MESSAGE_DETAIL + 7}
    mov w17, #3
h_value:
    ldr w9, [x15], #4
    mov w11, #8
h_loop:
    and w12, w9, #15
    add w13, w12, #0x30
    add w14, w12, #0x37
    cmp w12, #10
    csel w12, w13, w14, lo
    strb w12, [x10], #-1
    lsr w9, w9, #4
    subs w11, w11, #1
    b.ne h_loop
    add x10, x10, #{MESSAGE_STEP + 8}
    subs w17, w17, #1
    b.ne h_value
    adr x0, txt_name
    mov w2, #{len(MESSAGE)}
    {call(L.g.WRITE_FILE)}
done:
    {mov64('x0', ST_OK)}
    add w0, w0, w21
    ldp x19, x20, [sp, #0x10]
    ldp x21, x22, [sp, #0x20]
    ldp x23, x24, [sp, #0x30]
    ldp x25, x26, [sp, #0x40]
    ldp x27, x28, [sp, #0x50]
    ldp x29, x30, [sp]
    add sp, sp, #{FRAME:#x}
    ret

stream:                                // reads S9GYRO.DAT sector by sector; w26 pass 2: copies too.  -> w21 0 or the error
    mov x28, x30
    mov w21, #{E_READ}
    mov w22, #0                        // sectors read
    orr w9, w26, #0x1000000
    str w9, [sp, #{PLACE:#x}]
    {mov64('x25', 0x811C9DC5)}
    add x0, sp, #{OBJECT:#x}
    adr x1, dat_name
    mov w2, #2
    mov w3, #0
    {call(L.FILE_OPEN)}
    str w0, [sp, #{DETAIL:#x}]
    tbnz w0, #31, t_ret
t_next:
    orr w9, w26, #0x2000000
    orr w9, w9, w22
    str w9, [sp, #{PLACE:#x}]
    add x0, sp, #{OBJECT:#x}
    mov x1, x19
    mov w2, #{L.SECTOR:#x}
    {call(L.FILE_READ)}
    str w0, [sp, #{DETAIL:#x}]
    cmp w0, #{L.SECTOR:#x}
    b.ne t_end
    mov x9, x19
    add x10, x19, #{L.SECTOR:#x}
    cbnz w22, t_sum
    mov w21, #{E_HEADER}
    ldp w9, w24, [x19]                 // magic, length
    ldp w27, w12, [x19, #8]            // checksum, firmware
    {mov64('x13', L.DAT_MAGIC)}
    cmp w9, w13
    b.ne t_close
    cmp w12, #{L.FW_TAG:#x}
    b.ne t_close
    tst w24, #{L.SECTOR - 1:#x}
    b.ne t_close
    lsr w24, w24, #9                   // sectors after this one
    cbz w24, t_close
    add x9, x19, #0x10
t_sum:
    {mov64('x13', 0x01000193)}
t_byte:
    ldrb w12, [x9], #1
    eor w25, w25, w12
    mul w25, w25, w13
    cmp x9, x10
    b.lo t_byte
    tbz w26, #29, t_done
    cbz w22, t_done
    ldr x9, [x19]                      // destination
    ldp w11, w12, [x19, #8]            // length, flags
    tst w12, #{L.F_LOGGER}
    b.eq t_copy
    tst w20, #0xff                     // CHECK mode: only the supervisor
    b.eq t_done
t_copy:
    add x10, x19, #{L.RECORD_HEADER}
    add x11, x9, x11                   // the 32-bit load cleared the upper half
t_words:
    ldp x12, x13, [x10], #16
    stp x12, x13, [x9]
    dc civac, x9
    dsb ish
    ic ivau, x9
    add x9, x9, #16
    cmp x9, x11
    b.lo t_words
t_done:
    cmp w22, w24                       // was that the last one?  Never read on: that is an error
    add w22, w22, #1
    b.lo t_next
    str w25, [sp, #{DETAIL:#x}]
    mov w21, #0
    cmp w25, w27
    b.eq t_close
    mov w21, #{E_FNV}
    b t_close
t_end:                                 // the sector did not arrive whole
    mov w21, #{E_READ}
    tbnz w0, #31, t_close
    mov w21, #{E_HEADER}
t_close:
    add x0, sp, #{OBJECT:#x}
    {call(L.FILE_CLOSE)}
t_ret:
    mov x30, x28
    ret

patch:                                 // one aligned store, then both caches; keeps x0 and x1
    str x1, [x0]
    dc civac, x0
    dsb ish
    ic ivau, x0
    dsb ish
    isb
    ret
    .balign 8
sites:
{sites}
anchors:
{anchors}
names:
{names}
cfg_name:
    {_bytes(b"A:" + bytes([92]) + b"S9GYRO.CFG" + bytes(1))}
dat_name:
    {_bytes(b"A:" + bytes([92]) + b"S9GYRO.DAT" + bytes(1))}
txt_name:
    {_bytes(b"a:" + bytes([92]) + b"S9GYRO.TXT" + bytes(1))}
message:
    {_bytes(MESSAGE)}
    .balign 4
body_end:
"""


def assemble(text: str, addr: int) -> bytes:
    from keystone import KS_ARCH_ARM64, KS_MODE_LITTLE_ENDIAN, Ks
    text = "\n".join(line.split("//")[0] for line in text.splitlines())
    code, _ = Ks(KS_ARCH_ARM64, KS_MODE_LITTLE_ENDIAN).asm(text, addr=addr)
    return bytes(code)


@functools.lru_cache(maxsize=1)
def body() -> bytes:
    return assemble(source(), 0)


def code_size() -> int:
    """Bytes before the data section (which starts with the scheduler site's address)."""
    return body().index(L.SITES[0][1].to_bytes(8, "little"))


def card_bytes() -> bytes:
    return card.pack(card.build(body()))
