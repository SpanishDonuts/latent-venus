# -*- coding: utf-8 -*-
"""ARM64 S9AUTO 自启补丁加载器源码（S9C1，配合 A:\\S9PRMR.DAT 实现 prores + alli）。

特点：
1. 调用固件 ALLOC(0x11CA5EEE0) 申请 0x1000 字节堆缓冲 x23，不触碰非零区 0x11E5B4000..0x11E5B6000
   与原厂控制块 0x11E5AAA00；
2. CARD_READ("A:\\S9PRMR.DAT", x23, 0xF00) 直接落地进已分配堆区并做 PMR1 四校验；
3. 两遍扫描 + 强制落笔顺序：① dc cvac 刷表 -> ② 写 5 门禁并回读/刷 I-Cache ->
   ③ 最后写 12 数据指针并回读/刷缓存 -> ④ 指针槽写 LOADER_SUB；
4. 成功时保留 x23 常驻并在 x23+0xF00 复制一份 96 B 持久化报告；预检/校验失败时
   零字节写入且 FREE(x23)。
"""
from __future__ import annotations

import os
import sys
from typing import Dict, List, Tuple

SRC_DIR = os.path.dirname(os.path.abspath(__file__))
PACK_ROOT = os.path.dirname(SRC_DIR)
PROJECT_ROOT = os.path.dirname(os.path.dirname(PACK_ROOT))
BASE_DIR = os.path.join(PROJECT_ROOT, "01_state8_base")

if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import format_spec as fs  # noqa: E402
from kit.s9mod import card  # noqa: E402

NAME = "S9AUTO"
VERSION = "0250"

CARD_INIT = 0x11CB2ABE0
CARD_READ = 0x11CB246A0
ALLOC = 0x11CA5EEE0
FREE = 0x11CA5EF00
POINTER = 0x11F60B908
LOADER_SUB = 0x11E5AA494

MAX_S9C1_BODY = 0x7E0
NAME_HEX = "413a5c533950524d522e444154000000"  # "A:\\S9PRMR.DAT\0\0\0" (16 B)

SOURCE = """
; ---- 入口：单一栈帧，所有出口统一回 __leave ------------------------------
        sub     sp, sp, #0xa0
        stp     x29, x30, [sp, #0x40]
        stp     x28, x27, [sp, #0x50]
        stp     x26, x25, [sp, #0x60]
        stp     x24, x23, [sp, #0x70]
        stp     x22, x21, [sp, #0x80]
        stp     x20, x19, [sp, #0x90]
        mov     x29, sp
        mov     x19, x1                     ; ctx
        mov     w20, w0                     ; phase
        mov     w21, #%(st_ok)#x            ; 默认状态字
        mov     x22, xzr                    ; dat_read
        mov     x23, xzr                    ; alloc_buf (未分配)
        adr     x26, #%(report_disp)#x      ; 模块自身 96 B 报告区基址

; ---- 清零并初始化 96 B 报告区 --------------------------------------------
        stp     xzr, xzr, [x26, #0x00]
        stp     xzr, xzr, [x26, #0x10]
        stp     xzr, xzr, [x26, #0x20]
        stp     xzr, xzr, [x26, #0x30]
        stp     xzr, xzr, [x26, #0x40]
        stp     xzr, xzr, [x26, #0x50]
        mov     w11, #%(rep_magic0)#x
        movk    w11, #%(rep_magic1)#x, lsl #16
        str     w11, [x26, #0x00]
        str     w20, [x26, #0x04]
        mov     w9, #0xffff
        movk    w9, #0xffff, lsl #16
        str     w9, [x26, #0x48]            ; fail_idx = 0xFFFFFFFF
        cbz     x19, __bad_phase
        str     w19, [x26, #0x08]           ; ctx_low32

; ---- 卡初始化：返回 1 才算可用 -------------------------------------------
        ldr     x12, #%(card_init)#x
        blr     x12
        str     w0, [x26, #0x0c]
        cmp     w0, #1
        b.ne    __card_fail

; ---- phase 闸门：只在 phase==2 时装载与打补丁 -----------------------------
        cmp     w20, #2
        b.ne    __bad_phase

; ---- 动态申请持久化堆缓冲：ALLOC(0x1000) -> x23 --------------------------
        mov     w0, #%(alloc_size)#x
        ldr     x9, #%(alloc)#x
        blr     x9
        mov     x23, x0
        cbz     x23, __alloc_fail
        str     x23, [x26, #0x20]

; ---- CARD_READ：直接读 A:\\S9PRMR.DAT 到 x23 -----------------------------
        adr     x0, #%(name_disp)#x
        mov     x1, x23
        mov     w2, #%(dat_max_read)#x
        ldr     x9, #%(card_read)#x
        blr     x9
        mov     w22, w0
        str     w22, [x26, #0x14]
        str     w22, [x26, #0x0c]
        cmp     w22, #%(header_size)#x
        b.lt    __dat_read_fail
        mov     w11, #%(dat_max_read)#x
        cmp     w22, w11
        b.hi    __dat_read_fail

; ---- 校验 S9PRMR.DAT 四联：magic / fw_tag / len / FNV-1a32 ---------------
        ldr     w9, [x23, #0x00]
        mov     w11, #%(pmr_magic0)#x
        movk    w11, #%(pmr_magic1)#x, lsl #16
        cmp     w9, w11
        b.ne    __dat_magic_fail

        ldr     w9, [x23, #0x0c]
        mov     w11, #%(fw_tag)#x
        cmp     w9, w11
        b.ne    __dat_tag_fail

        ldr     w9, [x23, #0x04]            ; payload_len
        str     w9, [x26, #0x18]
        cmp     w9, #0x30
        b.lo    __dat_len_fail
        mov     w11, #%(max_payload_len)#x
        cmp     w9, w11
        b.hi    __dat_len_fail
        and     w11, w9, #3
        cbnz    w11, __dat_len_fail
        add     w11, w9, #0x10
        cmp     w22, w11
        b.ne    __dat_len_fail

        ldr     w8, [x23, #0x10]            ; flags
        str     w8, [x26, #0x5c]

        mov     w10, #0x9dc5
        movk    w10, #0x811c, lsl #16
        mov     w11, #0x193
        movk    w11, #0x100, lsl #16
        ldr     w12, [x23, #0x04]
        add     x24, x23, #0x10
__fnv_loop:
        cbz     w12, __fnv_done
        ldrb    w13, [x24], #1
        sub     w12, w12, #1
        eor     w10, w10, w13
        mul     w10, w10, w11
        b       __fnv_loop
__fnv_done:
        str     w10, [x26, #0x1c]
        ldr     w13, [x23, #0x08]
        cmp     w10, w13
        b.ne    __dat_fnv_fail

; ---- 记录动态表基址 prores_va / alli_va ----------------------------------
        ldr     w9, [x23, #0x24]
        add     x9, x23, x9
        str     x9, [x26, #0x28]
        ldr     w9, [x23, #0x2c]
        add     x9, x23, x9
        str     x9, [x26, #0x30]

; ---- 第一遍 a：只读预检全部门禁（全核通过才允许写）-----------------------
        ldr     w14, [x23, #0x14]           ; gate_off
        ldr     w27, [x23, #0x18]           ; gate_count
        add     x24, x23, x14
        mov     w25, wzr
__pg_loop:
        cmp     w25, w27
        b.hs    __pg_done
        ldr     x9, [x24, #0x00]            ; va
        ldr     x10, [x24, #0x08]           ; stock
        ldr     x11, [x24, #0x10]           ; patch
        ldr     w12, [x24, #0x18]           ; flags
        ldr     x13, [x9]                   ; current qword
        cmp     x13, x10
        b.eq    __pg_next
        cmp     x13, x11
        b.eq    __pg_next
        and     w8, w12, #%(flag_optional)#x
        cbnz    w8, __pg_next
        str     w25, [x26, #0x48]
        str     x13, [x26, #0x50]
        b       __precheck_gate_fail
__pg_next:
        add     x24, x24, #0x20
        add     w25, w25, #1
        b       __pg_loop
__pg_done:

; ---- 第一遍 b：只读预检全部数据指针 ---------------------------------------
        ldr     w14, [x23, #0x1c]           ; ptr_off
        ldr     w27, [x23, #0x20]           ; ptr_count
        add     x24, x23, x14
        mov     w25, wzr
__pp_loop:
        cmp     w25, w27
        b.hs    __pp_done
        ldr     x9, [x24, #0x00]            ; va
        ldr     x10, [x24, #0x08]           ; stock
        ldr     x11, [x24, #0x10]           ; table_off
        add     x11, x23, x11               ; 动态 table VA
        ldr     x13, [x9]                   ; current qword
        cmp     x13, x10
        b.eq    __pp_next
        cmp     x13, x11
        b.eq    __pp_next
        add     w8, w25, #0x100
        str     w8, [x26, #0x48]
        str     x13, [x26, #0x50]
        b       __precheck_ptr_fail
__pp_next:
        add     x24, x24, #0x20
        add     w25, w25, #1
        b       __pp_loop
__pp_done:

; ---- ① 刷 x23 整段数据表缓存（dc cvac + dsb sy，按 ctr_el0 行宽） --------
        mrs     x16, ctr_el0
        ubfx    x17, x16, #16, #4
        mov     x28, #4
__line_calc:
        cbz     x17, __line_done
        add     x28, x28, x28
        sub     x17, x17, #1
        b       __line_calc
__line_done:
        str     w28, [x26, #0x4c]
        neg     x12, x28
        and     x16, x23, x12
        add     x17, x23, x22
__dc_tbl_loop:
        cmp     x16, x17
        b.hs    __dc_tbl_done
        dc      cvac, x16
        add     x16, x16, x28
        b       __dc_tbl_loop
__dc_tbl_done:
        dsb     sy

; ---- ② 写门禁 + 回读校验 + 刷 I/D 缓存 -----------------------------------
        ldr     w14, [x23, #0x14]           ; gate_off
        ldr     w27, [x23, #0x18]           ; gate_count
        add     x24, x23, x14
        mov     w25, wzr
__ag_loop:
        cmp     w25, w27
        b.hs    __ag_done
        ldr     x9, [x24, #0x00]
        ldr     x10, [x24, #0x08]
        ldr     x11, [x24, #0x10]
        ldr     w12, [x24, #0x18]
        ldr     x13, [x9]
        cmp     x13, x11
        b.eq    __ag_already
        cmp     x13, x10
        b.ne    __ag_skipped
        str     x11, [x9]
        ldr     x13, [x9]
        cmp     x13, x11
        b.ne    __verify_gate_fail
        dc      cvac, x9
        dsb     sy
        and     w8, w12, #%(flag_icache)#x
        cbz     w8, __ag_no_ic
        ic      ivau, x9
        dsb     sy
        isb
__ag_no_ic:
        ldr     w8, [x26, #0x38]            ; gate_written++
        add     w8, w8, #1
        str     w8, [x26, #0x38]
        b       __ag_next
__ag_already:
        ldr     w8, [x26, #0x40]            ; already_cnt++
        add     w8, w8, #1
        str     w8, [x26, #0x40]
        b       __ag_next
__ag_skipped:
        ldr     w8, [x26, #0x44]            ; skip_cnt++
        add     w8, w8, #1
        str     w8, [x26, #0x44]
__ag_next:
        add     x24, x24, #0x20
        add     w25, w25, #1
        b       __ag_loop
__ag_done:

; ---- ③ 最后写数据指针 + 回读校验 + 刷缓存 -------------------------------
        ldr     w14, [x23, #0x1c]           ; ptr_off
        ldr     w27, [x23, #0x20]           ; ptr_count
        add     x24, x23, x14
        mov     w25, wzr
__ap_loop:
        cmp     w25, w27
        b.hs    __ap_done
        ldr     x9, [x24, #0x00]
        ldr     x10, [x24, #0x08]
        ldr     x11, [x24, #0x10]
        ldr     w12, [x24, #0x18]
        add     x11, x23, x11               ; 动态 table VA
        ldr     x13, [x9]
        cmp     x13, x11
        b.eq    __ap_already
        str     x11, [x9]
        ldr     x13, [x9]
        cmp     x13, x11
        b.ne    __verify_ptr_fail
        dc      cvac, x9
        dsb     sy
        and     w8, w12, #%(flag_icache)#x
        cbz     w8, __ap_no_ic
        ic      ivau, x9
        dsb     sy
        isb
__ap_no_ic:
        ldr     w8, [x26, #0x3c]            ; ptr_written++
        add     w8, w8, #1
        str     w8, [x26, #0x3c]
        b       __ap_next
__ap_already:
        ldr     w8, [x26, #0x40]            ; already_cnt++
        add     w8, w8, #1
        str     w8, [x26, #0x40]
__ap_next:
        add     x24, x24, #0x20
        add     w25, w25, #1
        b       __ap_loop
__ap_done:

; ---- ④ 指针槽写 LOADER_SUB（保留 x23 常驻不释放）-------------------------
__pointer:
        ldr     x9, #%(pointer)#x
        ldr     x10, #%(loader_sub)#x
        str     x10, [x9]
        dc      cvac, x9
        dsb     sy
        mov     w21, #%(st_ok)#x
        b       __leave

; ---- 失败出口 -------------------------------------------------------------
__card_fail:
        mov     w21, #%(st_card)#x
        b       __leave
__bad_phase:
        mov     w21, #%(st_bad_phase)#x
        b       __leave
__alloc_fail:
        mov     w21, #%(st_alloc_fail)#x
        b       __leave
__dat_read_fail:
        mov     w21, #%(st_dat_read)#x
        b       __free_and_leave
__dat_magic_fail:
        mov     w21, #%(st_dat_magic)#x
        b       __free_and_leave
__dat_tag_fail:
        mov     w21, #%(st_dat_tag)#x
        b       __free_and_leave
__dat_len_fail:
        mov     w21, #%(st_dat_len)#x
        b       __free_and_leave
__dat_fnv_fail:
        mov     w21, #%(st_dat_fnv)#x
        b       __free_and_leave
__precheck_gate_fail:
        mov     w21, #%(st_precheck_gate)#x
        b       __free_and_leave
__precheck_ptr_fail:
        mov     w21, #%(st_precheck_ptr)#x
        b       __free_and_leave

__free_and_leave:
        mov     x0, x23
        ldr     x9, #%(free)#x
        blr     x9
        mov     w8, #1
        str     w8, [x26, #0x58]            ; alloc_freed = 1
        b       __leave

__verify_gate_fail:
        str     w25, [x26, #0x48]
        str     x13, [x26, #0x50]
        mov     w21, #%(st_verify_fail)#x
        b       __leave

__verify_ptr_fail:
        add     w8, w25, #0x100
        str     w8, [x26, #0x48]
        str     x13, [x26, #0x50]
        mov     w21, #%(st_verify_fail)#x

; ---- 统一出口：写状态字，若 x23 未释放则复制一份 96 B 持久化报告 -------
__leave:
        mov     w0, w21
        str     w0, [x26, #0x0c]
        str     w0, [x26, #0x10]

        cbz     x23, __done_persist
        ldr     w8, [x26, #0x58]
        cbnz    w8, __done_persist
        mov     w10, #%(persist_report_off)#x
        add     x9, x23, x10
        mov     x10, x26
        mov     w11, #%(report_bytes)#x
__copy_rep:
        cbz     w11, __copy_rep_done
        ldr     x12, [x10]
        str     x12, [x9]
        add     x10, x10, #8
        add     x9, x9, #8
        sub     w11, w11, #8
        b       __copy_rep
__copy_rep_done:
        mov     w10, #%(persist_report_off)#x
        add     x9, x23, x10
        dc      cvac, x9
        add     x9, x9, #0x20
        dc      cvac, x9
        add     x9, x9, #0x20
        dc      cvac, x9
        add     x9, x9, #0x18
        dc      cvac, x9
        dsb     sy
__done_persist:
        dc      cvac, x26
        add     x9, x26, #0x20
        dc      cvac, x9
        add     x9, x26, #0x40
        dc      cvac, x9
        add     x9, x26, #0x58
        dc      cvac, x9
        dsb     sy
        mov     w0, w21
        ldp     x20, x19, [sp, #0x90]
        ldp     x22, x21, [sp, #0x80]
        ldp     x24, x23, [sp, #0x70]
        ldp     x26, x25, [sp, #0x60]
        ldp     x28, x27, [sp, #0x50]
        ldp     x29, x30, [sp, #0x40]
        add     sp, sp, #0xa0
        ret

%(align_pad)s
; ---- 模块内数据：卡上文件名 "A:\\S9PRMR.DAT\\0" -------------------------
__name:
%(name_words)s
; ---- 模块内数据：96 字节报告区（运行时写，卡上是全零）-------------------
__report:
%(report_words)s
"""


def _words(blob: bytes, per_line: int = 2) -> str:
    """把字节串渲染成 .word 伪指令行。"""
    if len(blob) % 4 != 0:
        raise ValueError("数据段长度必须是 4 的倍数，实际 %d" % len(blob))
    values = [int.from_bytes(blob[i:i + 4], "little")
              for i in range(0, len(blob), 4)]
    lines = []
    for start in range(0, len(values), per_line):
        chunk = values[start:start + per_line]
        lines.append("        .word   " + ", ".join("0x%08x" % item for item in chunk))
    return "\n".join(lines)


def _render(name_disp: int, report_disp: int, align_pad: str = "") -> str:
    """按给定 adr 位移和对齐填充渲染汇编源码。"""
    values = {
        "card_init": CARD_INIT,
        "card_read": CARD_READ,
        "alloc": ALLOC,
        "free": FREE,
        "pointer": POINTER,
        "loader_sub": LOADER_SUB,
        "alloc_size": fs.ALLOC_SIZE,
        "dat_max_read": fs.DAT_MAX_READ,
        "header_size": fs.HEADER_SIZE,
        "max_payload_len": fs.DAT_MAX_READ - 0x10,
        "persist_report_off": fs.PERSIST_REPORT_OFF,
        "report_bytes": fs.REPORT_BYTES,
        "pmr_magic0": fs.PMR1_MAGIC & 0xFFFF,
        "pmr_magic1": (fs.PMR1_MAGIC >> 16) & 0xFFFF,
        "fw_tag": fs.FW_TAG_0210,
        "rep_magic0": fs.REPORT_MAGIC & 0xFFFF,
        "rep_magic1": (fs.REPORT_MAGIC >> 16) & 0xFFFF,
        "flag_icache": fs.FLAG_ICACHE,
        "flag_optional": fs.FLAG_OPTIONAL,
        "st_ok": fs.ST_OK,
        "st_card": fs.ST_CARD,
        "st_bad_phase": fs.ST_BAD_PHASE,
        "st_alloc_fail": fs.ST_ALLOC_FAIL,
        "st_dat_read": fs.ST_DAT_READ,
        "st_dat_magic": fs.ST_DAT_MAGIC,
        "st_dat_tag": fs.ST_DAT_TAG,
        "st_dat_len": fs.ST_DAT_LEN,
        "st_dat_fnv": fs.ST_DAT_FNV,
        "st_precheck_gate": fs.ST_PRECHECK_GATE,
        "st_precheck_ptr": fs.ST_PRECHECK_PTR,
        "st_verify_fail": fs.ST_VERIFY_FAIL,
        "name_disp": name_disp,
        "report_disp": report_disp,
        "align_pad": align_pad,
        "name_words": _words(bytes.fromhex(NAME_HEX)),
        "report_words": _words(b"\x00" * fs.REPORT_BYTES),
    }
    return SOURCE % values


def _offsets(align_pad: str = "") -> Tuple[int, int]:
    """返回 (name_off, report_off)。"""
    body = card.assemble(_render(0, 0, align_pad=align_pad))
    report_off = len(body) - fs.REPORT_BYTES
    name_off = report_off - 16
    return name_off, report_off


def _layout(align_pad: str = "") -> Tuple[int, int]:
    """测量 adr x0 与 adr x26 到数据段的精确位移。"""
    body = card.assemble(_render(0, 0, align_pad=align_pad))
    name_off, report_off = _offsets(align_pad=align_pad)
    adrs: Dict[str, int] = {}
    for row in card.disassemble(body):
        if row["mnemonic"] != "adr":
            continue
        addr = int(row["address"], 16)
        if addr >= name_off:
            continue
        reg = row["op_str"].split(",", 1)[0].strip().lower()
        adrs[reg] = addr
    for reg in ("x0", "x26"):
        if reg not in adrs:
            raise card.CardError("未量到 adr %s: %r" % (reg, sorted(adrs)))
    return name_off - adrs["x0"], report_off - adrs["x26"]


def data_offset() -> int:
    """代码区结束（__name 起始）在模块体中的字节偏移。"""
    name_off, _ = _offsets("")
    align_pad = "        nop" if (name_off % 8) else ""
    return _offsets(align_pad)[0]


def build_source(extra: str = "") -> str:
    """生成完成两遍 adr 位移与 8 字节数据对齐的最终汇编源码。"""
    probe_name_off, _ = _offsets("")
    align_pad = "        nop" if (probe_name_off % 8) else ""
    name_disp, report_disp = _layout(align_pad=align_pad)
    text = _render(name_disp, report_disp, align_pad=align_pad)
    body = card.assemble(text)
    probe = card.assemble(_render(0, 0, align_pad=align_pad))
    if len(body) != len(probe):
        raise card.CardError("adr 两遍汇编长度不一致: %d vs %d" % (len(body), len(probe)))
    name_off, report_off = _offsets(align_pad=align_pad)
    if name_off % 8 != 0 or report_off % 8 != 0:
        raise card.CardError("数据段未 8 字节对齐: name=0x%X report=0x%X"
                             % (name_off, report_off))
    if len(body) > MAX_S9C1_BODY:
        raise card.CardError("S9AUTO 代码体超出 loader 0x%X 上限: %d" % (MAX_S9C1_BODY, len(body)))
    if len(body) % 4 != 0:
        raise card.CardError("S9AUTO 代码体未 4 字节对齐: %d" % len(body))
    if body[-fs.REPORT_BYTES:] != b"\x00" * fs.REPORT_BYTES:
        raise card.CardError("报告区未落在预期尾部偏移")
    if body[-fs.REPORT_BYTES - 16:-fs.REPORT_BYTES] != bytes.fromhex(NAME_HEX):
        raise card.CardError("文件名未落在预期偏移")
    if extra:
        text = text.rstrip("\n") + "\n" + extra.strip("\n") + "\n"
    return text


def build_body() -> bytes:
    """编译出 S9AUTO 代码体（不含 16 B S9C1 头）。"""
    return card.assemble(build_source())


def card_bytes() -> bytes:
    """构建完整 S9AUTO.BIN（16 B 头 + 代码体）。"""
    module = card.build(build_body(), kind="autorun")
    return card.pack(module)


def report_layout() -> List[Tuple[int, int, str]]:
    """96 字节报告区字段表。"""
    return [
        (0x00, 4, "magic"),
        (0x04, 4, "phase"),
        (0x08, 4, "ctx_low32"),
        (0x0C, 4, "last_return"),
        (0x10, 4, "status"),
        (0x14, 4, "dat_read"),
        (0x18, 4, "payload_len"),
        (0x1C, 4, "dat_fnv"),
        (0x20, 8, "alloc_buf"),
        (0x28, 8, "prores_va"),
        (0x30, 8, "alli_va"),
        (0x38, 4, "gate_written"),
        (0x3C, 4, "ptr_written"),
        (0x40, 4, "already_cnt"),
        (0x44, 4, "skip_cnt"),
        (0x48, 4, "fail_idx"),
        (0x4C, 4, "cache_line"),
        (0x50, 8, "fail_val"),
        (0x58, 4, "alloc_freed"),
        (0x5C, 4, "dat_flags"),
    ]
