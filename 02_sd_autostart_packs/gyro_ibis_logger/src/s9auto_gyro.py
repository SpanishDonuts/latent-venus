# -*- coding: utf-8 -*-
"""S9AUTO.BIN：装载器（S9C1，<= 2016 B）/ the loader run by fw21-loader at phase 2.

Order: firmware words and hook sites -> S9GYRO.CFG -> S9GYRO.DAT (length, tag, FNV) -> copy -> caches ->
supervisor init -> scheduler hook.  Nothing outside its own heap buffer is written before every check has passed.
Position independent: it runs from the State 8 loader's temporary buffer.
"""
from __future__ import annotations

import functools

import layout as L
from kit.s9mod import card

MAX_BODY = 0x7E0
CFG_MAX = 0x100
ALLOC_SIZE = L.DAT_MAX + CFG_MAX

ST_OK = 0x53394700
E_CARD, E_FIRMWARE, E_SITE, E_ALLOC, E_READ, E_HEADER, E_FNV, E_VERIFY, E_PHASE = range(1, 10)
MESSAGE = b"S9GYRO: NOT INSTALLED, ERROR 0. See README.\r\n"
MESSAGE_DIGIT = MESSAGE.index(b"0.")


def mov64(reg: str, value: int) -> str:
    return L.g._mov64(reg, value)


def call(addr: int) -> str:
    return "%s\n    blr x16" % mov64("x16", addr)


def _tag(name: str) -> int:
    return int.from_bytes(name[:4].encode(), "little")


def _bytes(data: bytes) -> str:
    return ".byte " + ", ".join(str(b) for b in data)


def source() -> str:
    cfg_cases = "\n".join("""    %s
    cmp w10, w11
    mov w12, #%d
    b.eq cfg_known""" % (mov64("x11", _tag(n)), v) for n, v in L.MODES.items())
    sites = "\n".join("    .quad %#x, %#x, %#x" % s[1:] for s in L.SITES)
    anchors = "\n".join("    .quad %#x, %#x" % a for a in L.FW_ANCHORS)
    return f"""
    sub sp, sp, #0x60
    stp x29, x30, [sp]
    stp x19, x20, [sp, #0x10]
    stp x21, x22, [sp, #0x20]
    stp x23, x24, [sp, #0x30]
    stp x25, x26, [sp, #0x40]
    mov x29, sp
    mov x19, #0                        // heap buffer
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
    mov w21, #{E_ALLOC}
    mov w0, #{ALLOC_SIZE:#x}
    {call(L.ALLOC)}
    cbz x0, fail
    mov x19, x0
    // ---- S9GYRO.CFG.  Missing or not understood = memory check only ----
    add x24, x19, #{L.DAT_MAX >> 12}, lsl #12
    add x24, x24, #{L.DAT_MAX & 0xFFF:#x}
    stp xzr, xzr, [x24]
    adr x0, cfg_name
    mov x1, x24
    mov w2, #{CFG_MAX:#x}
    {call(L.CARD_READ)}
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
{cfg_cases}
    b cfg_done
cfg_known:
    mov w20, w12
cfg_done:
    // ---- S9GYRO.DAT ----
    mov w21, #{E_READ}
    adr x0, dat_name
    mov x1, x19
    mov w2, #{L.DAT_MAX:#x}
    {call(L.CARD_READ)}
    cmp w0, #{L.DAT_HEADER:#x}
    b.le fail
    mov w21, #{E_HEADER}
    ldp w9, w10, [x19]
    ldp w11, w12, [x19, #8]
    {mov64('x13', L.DAT_MAGIC)}
    cmp w9, w13
    b.ne fail
    cmp w12, #{L.FW_TAG:#x}
    b.ne fail
    add w13, w10, #{L.DAT_HEADER:#x}
    cmp w13, w0
    b.ne fail
    mov w21, #{E_FNV}
    add x22, x19, #{L.DAT_HEADER:#x}
    {mov64('x9', 0x811C9DC5)}
    {mov64('x13', 0x01000193)}
    mov x14, x22
f_loop:
    ldrb w15, [x14], #1
    eor w9, w9, w15
    mul w9, w9, w13
    subs w10, w10, #1
    b.ne f_loop
    cmp w9, w11
    b.ne fail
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
    // ---- copy the segments ----
    ldr w25, [x19, #16]
    mov x24, x22
c_loop:
    ldr x9, [x24]
    ldp w10, w11, [x24, #8]
    ldr w12, [x24, #16]
    tst w12, #{L.F_LOGGER}
    b.eq c_copy
    tst w20, #0xff                     // CHECK mode: only the supervisor
    b.eq c_next
c_copy:
    add x10, x22, x10
    add x11, x9, x11
c_words:
    ldp x12, x13, [x10], #16
    stp x12, x13, [x9]
    dc civac, x9
    dsb ish
    ic ivau, x9
    add x9, x9, #16
    cmp x9, x11
    b.lo c_words
c_next:
    add x24, x24, #{L.SEGMENT}
    subs w25, w25, #1
    b.ne c_loop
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
    cmp x9, x1
    b.ne fail
    mov w21, #0
    b done
fail:
    adr x1, message
    add w9, w21, #0x30
    strb w9, [x1, #{MESSAGE_DIGIT}]
    adr x0, txt_name
    mov w2, #{len(MESSAGE)}
    {call(L.g.WRITE_FILE)}
done:
    cbz x19, no_free
    mov x0, x19
    {call(L.FREE)}
no_free:
    {mov64('x0', ST_OK)}
    add w0, w0, w21
    ldp x19, x20, [sp, #0x10]
    ldp x21, x22, [sp, #0x20]
    ldp x23, x24, [sp, #0x30]
    ldp x25, x26, [sp, #0x40]
    ldp x29, x30, [sp]
    add sp, sp, #0x60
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
cfg_name:
    {_bytes(b"A:" + bytes([92]) + b"S9GYRO.CFG" + bytes(1))}
dat_name:
    {_bytes(b"A:" + bytes([92]) + b"S9GYRO.DAT" + bytes(1))}
txt_name:
    {_bytes(b"a:" + bytes([92]) + b"S9GYRO.TXT" + bytes(1))}
message:
    {_bytes(MESSAGE)}
    .balign 4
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
