# -*- coding: utf-8 -*-
r"""机内补丁引擎 S9PTCH：把 data/patch_inventory.json 的补丁规格变成机上可运行的模块。

**为什么需要它。** 老仓 lumix-s9-mod 的 15 档是主机侧经串口逐条 ``eq`` 写进去的；
本项目要把 mod 做成「机上可运行的程序」（复刻卡侧模块 + RAM 激活钩链的路线），
所以补丁必须由机内模块自己完成：卡读蹦床（codex_cardload）把本模块镜像搬进 RAM
并 ``blr body+0x10`` 交接，模块在机内对每个补丁点做
「预检 → 写入 → 缓存维护 → 回读校验 → 记账」，并支持一键还原（把 stock 写回）。

**入口约定**（与 codex_cardload 的交接一致）：``w0`` = 阶段号（不看）、
``x1`` = ctx = 请求块 0x11E5AAA00（24 字节 <IIIIQ>）::

    +0x00  u32  操作   1=apply  2=restore  3=verify（只读）
    +0x04  u32  档位号 必须等于模块烘进去的 TIER，否则拒（ST_BAD_TIER）
    +0x08  u32  保留
    +0x0C  u32  保留
    +0x10  u64  保留

**站点表**（模块体内、代码之后，12 字节一条）::

    +0x00  u32  (站点地址 - ADDR_BASE) | (flags << 30)
                 偏移最大 0x11000000 < 2^30，所以高 2 位空出来放 flags：
                 bit0 = 代码段（写完要做 ic ivau）
                 bit1 = 空站点（stock == patch，只验证不写）
    +0x04  u32  stock
    +0x08  u32  patch

站点地址不直接存 64 位：RAM 窗口 0x10F926000..0x120000000 相对 ADDR_BASE
= 0x10F000000 的偏移最大 0x11000000，一个 u32 就够，省下的 4 字节 × 站点数
在 0x470 字节的镜像预算里是硬通货（S1 档 28 个站点，16 字节表项会顶破上限）。

qword 站点在主机侧被拆成两个 u32 半站点：只有有差异的那半会真正落笔，另一半
以「空站点」形态参与预检——这正是老仓铁律「只改必须改的字节，另一 4 字节先验证
等于 stock」的机器码形态。

**两遍扫描。** 第一遍只读预检全部站点：任何一个站点既不等于 stock 也不等于
patch 就 abort，**一个字节都不写**。第二遍才逐站点写入 + 回读 + 缓存维护。
已等于目标值的站点跳过并记账（幂等）。op=3 只读不写。

**回执与记账。** 回执槽 0x11E5AA800（16 B）：+0x00 操作 / +0x04 状态字 /
+0x08 实际写入的站点数 / +0x0C 失败站点序号。记账区 0x11E5AA820（32 B）：
魔数 / 操作 / 状态 / 站点数 / 写入数 / 已就位数 / 失败序号 / 分块序号。
逐站点状态清单写在模块自己的尾部（LIST = 站点表之后，每站点一个字节：
0 = stock、1 = 本次写入、2 = 已是目标值），主机按 build_body() 返回的布局去读。

**状态字** 0x53396A00..0x53396A04，全仓唯一（已 grep 确认零命中）。既有家族一律不碰：
S9MOVE 族、S9TRMP 哨兵、机内读块蹦床哨兵与 codex_cardload / codex_persist 的状态字
（那几个字面量按前缀拼出来写，免得被全仓唯一性扫描命中）。
"""

from __future__ import annotations

import struct
from typing import Dict, List, Sequence, Tuple

from ... import card

__all__ = ["NAME", "VERSION", "MODULE_BASE", "MODULE_ENTRY", "ADDR_BASE",
           "RECEIPT", "LEDGER", "LEDGER_MAGIC", "ENTRY_BYTES", "MAX_SITES",
           "MAX_BODY", "FRAME_BYTES",
           "OP_APPLY", "OP_RESTORE", "OP_VERIFY",
           "ST_OK", "ST_ABORT", "ST_BAD_OP", "ST_BAD_TIER", "ST_VERIFY",
           "FLAG_CODE", "FLAG_NOOP",
           "STATE_STOCK", "STATE_WRITTEN", "STATE_READY",
           "TIER_S0B_FW", "TIER_S1", "TIERS",
           "entry_bytes", "table_bytes", "build_source", "build_body",
           "status_codes", "request_layout", "ledger_layout",
           "receipt_layout", "default_entries"]

NAME = "S9PTCH"
VERSION = "0230"

MODULE_BASE = 0x11F502600
"""卡读蹦床把整张卡模块（16 字节头 + 体）搬到这里。"""

MODULE_ENTRY = MODULE_BASE + 0x10
"""交接点：codex_cardload 做 ``blr body+0x10``，本模块的入口就在这里。"""

ADDR_BASE = 0x10F000000
"""站点表里地址偏移的基址（RAM 窗口下沿再往下留一截）。"""

RECEIPT = 0x11E5AA800
"""模块回执槽 16 B（与 codex_persist / cardload 共用同一块）。"""

LEDGER = 0x11E5AA820
"""记账区 32 B。刻意避开 0x11E5AA810..0x11E5AA81F：codex_tramp 的 8 字见证
（真机证据 data/evidence/2026-12-13_tramp_round1）曾占满 0x11E5AA800..0x11E5AA81C。"""

LEDGER_MAGIC = 0x50544750
"""记账区首字（字节串 PGTP）。全仓唯一，见 tests/test_patch_module.py。"""

ENTRY_BYTES = 12
"""一条站点表项的字节数。"""

MAX_SITES = 32
"""站点数上限（记账区与逐站点清单按 32 个站点规划）。"""

MAX_BODY = 0x470
"""模块体上限：镜像区 0x11F502600..0x11F502A80 只有 0x480 字节，
扣掉 16 字节卡模块头剩 0x470。超过就会压到 install 暂存 0x11F502A80。"""

FRAME_BYTES = 0x60
"""栈帧：x29/x30 在 +0x00/+0x08，x19..x28 在 +0x10..+0x58，暂存不用栈。"""

OP_APPLY = 1
OP_RESTORE = 2
OP_VERIFY = 3

ST_OK = 0x53396A00
ST_ABORT = 0x53396A01
"""预检不过：某站点既不是 stock 也不是 patch。一个字节都没写。"""
ST_BAD_OP = 0x53396A02
ST_BAD_TIER = 0x53396A03
ST_VERIFY = 0x53396A04
"""写完回读不符。"""

FLAG_CODE = 0x1
FLAG_NOOP = 0x2

STATE_STOCK = 0
STATE_WRITTEN = 1
STATE_READY = 2

TIER_S0B_FW = 0x0B
TIER_S1 = 0x1A

TIERS = {
    "S0b_fw": TIER_S0B_FW,
    "S1": TIER_S1,
}


def entry_bytes(address: int, stock: int, patch: int, code: bool = True,
                noop: bool = False) -> bytes:
    """把一个 u32 半站点编成 12 字节表项。

    Args:
        address: 站点地址（必须 4 字节对齐，且落在 ADDR_BASE 的 u32 偏移内）。
        stock: 原厂值。
        patch: 目标值。
        code: 是否代码段（写完要做 ic ivau）。
        noop: 是否空站点（只验证不写）。

    Returns:
        12 字节小端表项。

    Raises:
        ValueError: 地址未 4 字节对齐、不在窗口内或值超出 u32。
    """
    if address % 4:
        raise ValueError("站点地址 0x%X 不是 4 字节对齐" % address)
    offset = address - ADDR_BASE
    if not (0 <= offset <= 0xFFFFFFFF):
        raise ValueError("站点地址 0x%X 超出 ADDR_BASE 的 u32 偏移范围" % address)
    if not (0 <= stock <= 0xFFFFFFFF and 0 <= patch <= 0xFFFFFFFF):
        raise ValueError("stock/patch 必须是 u32")
    flags = (FLAG_CODE if code else 0) | (FLAG_NOOP if noop else 0)
    if offset >= (1 << 30):
        raise ValueError("站点地址 0x%X 的偏移超过 2^30，放不下 flags" % address)
    return struct.pack("<III", (offset & 0x3FFFFFFF) | (flags << 30),
                       stock & 0xFFFFFFFF, patch & 0xFFFFFFFF)


def table_bytes(entries: Sequence[Tuple[int, int, int, bool, bool]]) -> bytes:
    """把半站点序列编成整张站点表。

    Args:
        entries: [(地址, stock, patch, code, noop)]。

    Returns:
        12 × 条数 字节。

    Raises:
        ValueError: 条数为空或超过 MAX_SITES。
    """
    if not entries:
        raise ValueError("站点表不能为空")
    if len(entries) > MAX_SITES:
        raise ValueError("站点数 %d 超过上限 %d" % (len(entries), MAX_SITES))
    return b"".join(entry_bytes(*item) for item in entries)


def _mov64(register: str, value: int) -> List[str]:
    """把 64 位常量固定展开成 movz + 两条 movk。

    固定三条是有意的：build_body() 要先编一遍量代码长度、再把站点表地址填回去，
    指令条数不能随立即数变化（否则两遍长度不等，站点表就落错地方）。
    """
    value &= 0xFFFFFFFFFFFFFFFF
    return [
        "        movz    %s, #0x%X" % (register, value & 0xFFFF),
        "        movk    %s, #0x%X, lsl #16" % (register, (value >> 16) & 0xFFFF),
        "        movk    %s, #0x%X, lsl #32" % (register, (value >> 32) & 0xFFFF),
    ]


def _mov32(register: str, value: int) -> List[str]:
    """把 32 位常量固定展开成 movz + 一条 movk（省 4 字节）。

    只用于「只当 32 位用」的常量（状态字、计数、魔数）。movz 会把高 32 位清零，
    所以写完的寄存器拿去做 64 位比较也是对的。ADDR_BASE = 0x10F000000 是 33 位
    的值，必须用 _mov64——用 _mov32 会被截成 0x0F000000，站点地址整体掉 0x100000000，
    预检第一遍就会 abort（实测过）。
    """
    value &= 0xFFFFFFFF
    return [
        "        movz    %s, #0x%X" % (register, value & 0xFFFF),
        "        movk    %s, #0x%X, lsl #16" % (register, (value >> 16) & 0xFFFF),
    ]


def build_source(tier_id: int = TIER_S0B_FW, site_count: int = 1,
                 table_addr: int = MODULE_ENTRY + 0x400,
                 list_addr: int = MODULE_ENTRY + 0x800,
                 chunk: int = 0, extra: str = "",
                 receipt: int = RECEIPT, ledger: int = LEDGER) -> str:
    """生成模块的汇编源（只含代码；站点表由 build_body() 以字节形式追加）。

    全部参数都有默认值，是为了让 ``arm.build_module()`` 那种无参调用
    ``module.build_source()`` 的老约定不至于直接炸掉；真正上卡的镜像请用
    build_body()，它会把站点表一起拼进体里。

    Args:
        tier_id: 烘进模块的档位号（请求块 +0x04 必须与它相等）。
        site_count: 站点条数。
        table_addr: 站点表的绝对地址。
        list_addr: 逐站点状态清单的绝对地址。
        chunk: 分块序号（站点数超过 MAX_SITES 时一档要拆成多块，逐块交接）。
        extra: 追加语句（测试用）。
        receipt: 回执槽绝对地址（默认 RECEIPT = 0x11E5AA800）。
        ledger: 记账区绝对地址（默认 LEDGER = 0x11E5AA820）。

    2026-12-13：开机链变体（codex_bootpatch）要求回执/记账能挪出
    0x11E5AA800..0x11E5AA840——那一段在正常模式下是否真空还没测过，
    不能假设。两个参数都只是改 _mov64 的立即数，指令条数不变，
    因此 build_body() 的两遍编译长度不变；**默认参数的产物逐字节不变**。

    Returns:
        汇编文本。
    """
    lines: List[str] = []
    add = lines.append

    add("; 入口：栈帧 0x60，x29/x30 在 +0x00，x19..x28 在 +0x10..+0x58")
    add("        sub     sp, sp, #0x60")
    add("        stp     x29, x30, [sp, #0x00]")
    add("        stp     x19, x20, [sp, #0x10]")
    add("        stp     x21, x22, [sp, #0x20]")
    add("        stp     x23, x24, [sp, #0x30]")
    add("        stp     x25, x26, [sp, #0x40]")
    add("        stp     x27, x28, [sp, #0x50]")
    add("        mov     x29, sp")
    add("        mov     x19, x1             ; ctx = 请求块")
    add("        ldr     w21, [x19]          ; 操作")
    add("        ldr     w12, [x19, #4]      ; 档位号")
    add("        sub     w8, w21, #1")
    add("        cmp     w8, #2")
    add("        b.hi    __bad_op")
    lines.extend(_mov32("x13", tier_id))
    add("        cmp     w12, w13")
    add("        b.ne    __bad_tier")
    lines.extend(_mov64("x8", ADDR_BASE))
    lines.extend(_mov64("x20", table_addr))
    lines.extend(_mov32("x22", site_count))
    add("        mov     x23, xzr            ; 站点序号")
    add("        mov     x24, xzr            ; 本次写入数")
    add("        mov     x25, xzr            ; 已是目标值数")
    lines.extend(_mov32("x26", 0xFFFFFFFF))
    lines.extend(_mov64("x27", ledger))
    lines.extend(_mov64("x28", receipt))

    add("; 第一遍：只读预检，任何站点不符就 abort（一个字节都不写）")
    add("__pre_loop:")
    add("        cmp     w23, w22")
    add("        b.hs    __pre_done")
    add("        ldr     w9, [x20]          ; 地址偏移 | flags<<30")
    add("        ubfx    x13, x9, #30, #2    ; flags")
    add("        ubfx    x9, x9, #0, #30     ; 抹掉 flags")
    add("        add     x9, x8, x9          ; 真实地址")
    add("        ldr     w10, [x20, #4]      ; stock")
    add("        ldr     w11, [x20, #8]      ; patch")
    add("        cmp     w21, #2")
    add("        b.ne    __pre_noswap")
    add("        mov     x12, x10")
    add("        mov     x10, x11")
    add("        mov     x11, x12")
    add("__pre_noswap:")
    add("        ldr     w14, [x9]")
    add("        cmp     w14, w10")
    add("        b.eq    __pre_next")
    add("        cmp     w14, w11")
    add("        b.ne    __abort")
    add("        add     w25, w25, #1        ; 已是目标值（幂等）")
    add("__pre_next:")
    add("        add     x20, x20, #0xc")
    add("        add     w23, w23, #1")
    add("        b       __pre_loop")
    add("__pre_done:")

    add("; 第二遍：写入 + 回读 + 缓存维护 + 记账")
    lines.extend(_mov64("x20", table_addr))
    add("        mov     x23, xzr")
    lines.extend(_mov64("x19", list_addr))
    add("__app_loop:")
    add("        cmp     w23, w22")
    add("        b.hs    __app_done")
    add("        ldr     w9, [x20]")
    add("        ubfx    x13, x9, #30, #2")
    add("        ubfx    x9, x9, #0, #30")
    add("        add     x9, x8, x9")
    add("        ldr     w10, [x20, #4]")
    add("        ldr     w11, [x20, #8]")
    add("        cmp     w21, #2")
    add("        b.ne    __app_noswap")
    add("        mov     x12, x10")
    add("        mov     x10, x11")
    add("        mov     x11, x12")
    add("__app_noswap:")
    add("        ldr     w14, [x9]")
    add("        cmp     w14, w11")
    add("        b.eq    __state_ready")
    add("        cmp     w21, #3")
    add("        b.eq    __state_stock")
    add("        str     w11, [x9]")
    add("        ldr     w12, [x9]")
    add("        cmp     w12, w11")
    add("        b.ne    __verify_fail")

    add("; 缓存维护：行大小 = 4 << ctr_el0.DminLine")
    add("        mrs     x16, ctr_el0")
    add("        ubfx    x17, x16, #16, #4")
    add("        mov     x18, #4")
    add("__line_calc:")
    add("        cbz     x17, __line_done")
    add("        add     x18, x18, x18")
    add("        sub     x17, x17, #1")
    add("        b       __line_calc")
    add("__line_done:")
    add("        neg     x12, x18            ; -line")
    add("        and     x16, x9, x12        ; 行首")
    add("        mov     w17, #2             ; 4 字节对齐写最多跨 2 条行")
    add("        mov     w14, #0")
    add("__dc_loop:")
    add("        cmp     w14, w17")
    add("        b.hs    __dc_done")
    add("        dc      cvac, x16")
    add("        add     x16, x16, x18")
    add("        add     w14, w14, #1")
    add("        b       __dc_loop")
    add("__dc_done:")
    add("        dsb     ish")
    add("        tst     w13, #1")
    add("        b.eq    __cm_done")
    add("        neg     x12, x18")
    add("        and     x16, x9, x12")
    add("        mov     w14, #0")
    add("__ic_loop:")
    add("        cmp     w14, w17")
    add("        b.hs    __ic_done")
    add("        ic      ivau, x16")
    add("        add     x16, x16, x18")
    add("        add     w14, w14, #1")
    add("        b       __ic_loop")
    add("__ic_done:")
    add("        dsb     ish")
    add("        isb")
    add("__cm_done:")
    add("        add     w24, w24, #1")
    add("        mov     w15, #1")
    add("        b       __app_mark")
    add("__state_ready:")
    add("        mov     w15, #2")
    add("        b       __app_mark")
    add("__state_stock:")
    add("        mov     w15, #0")
    add("__app_mark:")
    add("        strb    w15, [x19]         ; 逐站点状态清单（1 字节）")
    add("        add     x19, x19, #1")
    add("        add     x20, x20, #0xc")
    add("        add     w23, w23, #1")
    add("        b       __app_loop")
    add("__app_done:")
    lines.extend(_mov32("x0", ST_OK))
    add("        b       __report")

    add("; 失败出口")
    add("__abort:")
    add("        mov     x26, x23            ; 失败站点序号")
    lines.extend(_mov32("x0", ST_ABORT))
    add("        b       __report")
    add("__bad_op:")
    lines.extend(_mov32("x0", ST_BAD_OP))
    add("        b       __report")
    add("__bad_tier:")
    lines.extend(_mov32("x0", ST_BAD_TIER))
    add("        b       __report")
    add("__verify_fail:")
    add("        mov     x26, x23")
    lines.extend(_mov32("x0", ST_VERIFY))

    add("; 回执与记账")
    add("__report:")
    lines.extend(_mov32("x9", LEDGER_MAGIC))
    add("        str     w9, [x27]")
    lines.extend(_mov64("x9", tier_id))
    add("        str     w9, [x27, #4]")
    add("        str     w21, [x27, #4]")
    add("        str     w0, [x27, #8]")
    add("        str     w22, [x27, #0xc]")
    add("        str     w24, [x27, #0x10]")
    add("        str     w25, [x27, #0x14]")
    add("        str     w26, [x27, #0x18]")
    lines.extend(_mov32("x9", chunk))
    add("        str     w9, [x27, #0x1c]")
    add("        str     w21, [x28]")
    add("        str     w0, [x28, #4]")
    add("        str     w24, [x28, #8]")
    add("        str     w26, [x28, #0xc]")
    add("        dc      cvac, x27")
    add("        dc      cvac, x28")
    add("        dsb     sy")

    add("__bail:")
    add("        ldp     x27, x28, [sp, #0x50]")
    add("        ldp     x25, x26, [sp, #0x40]")
    add("        ldp     x23, x24, [sp, #0x30]")
    add("        ldp     x21, x22, [sp, #0x20]")
    add("        ldp     x19, x20, [sp, #0x10]")
    add("        ldp     x29, x30, [sp, #0x00]")
    add("        add     sp, sp, #0x60")
    add("        ret")

    text = "\n".join(lines) + "\n"
    if extra:
        text = text.rstrip("\n") + "\n" + extra.strip("\n") + "\n"
    return text


def build_body(tier_id: int, entries: Sequence[Tuple[int, int, int, bool, bool]],
               base: int = MODULE_ENTRY, chunk: int = 0,
               receipt: int = RECEIPT, ledger: int = LEDGER) -> Dict[str, object]:
    """编出模块体（代码 + 站点表 + 逐站点清单区）并给出布局。

    站点表地址取决于代码长度，而代码长度又取决于站点表地址——用两遍编译解决：
    第一遍填一个占位地址量出代码长度（地址常量固定三条指令，长度与取值无关），
    第二遍把真实地址填进去再编一次。

    Args:
        tier_id: 档位号。
        entries: [(地址, stock, patch, code, noop)]。
        base: 入口地址（默认 MODULE_ENTRY = 0x11F502610）。
        chunk: 分块序号，写进记账区 +0x1C。
        receipt: 回执槽绝对地址（默认 RECEIPT = 0x11E5AA800）。
        ledger: 记账区绝对地址（默认 LEDGER = 0x11E5AA820）。

    Returns:
        {"body", "code_bytes", "table_addr", "list_addr", "table",
        "site_count", "source", "entry", "chunk"}。

    Raises:
        ValueError: 站点表为空或超过上限。
        card.CardError: 汇编失败或模块体超过 MAX_BODY。
    """
    table = table_bytes(entries)
    count = len(entries)
    probe = build_source(tier_id, count, base + 0x400, base + 0x800, chunk,
                         receipt=receipt, ledger=ledger)
    code_len = len(card.assemble(probe, base=base))
    table_addr = base + code_len
    list_addr = table_addr + len(table)
    source = build_source(tier_id, count, table_addr, list_addr, chunk,
                          receipt=receipt, ledger=ledger)
    code = card.assemble(source, base=base)
    if len(code) != code_len:
        raise card.CardError("两遍编译的代码长度不一致：%d != %d"
                             % (len(code), code_len))
    body = code + table + b"\x00" * count
    body += b"\x00" * ((4 - len(body) % 4) % 4)  # 卡模块头要求长度 4 字节对齐
    if len(body) > MAX_BODY:
        raise card.CardError("模块体 %d 字节，超过镜像区容量 0x%X"
                             % (len(body), MAX_BODY))
    return {
        "body": body,
        "code_bytes": len(code),
        "table_addr": table_addr,
        "list_addr": list_addr,
        "table": table,
        "site_count": count,
        "source": source,
        "entry": base,
        "chunk": chunk,
    }


def default_entries() -> List[Tuple[int, int, int, bool, bool]]:
    """无参 build_source() 的配套占位站点（一个永不落笔的空站点）。

    Returns:
        [(地址, stock, patch, code, noop)]，长度为 1。
    """
    return [(RECEIPT, 0, 0, False, True)]


def status_codes() -> Dict[str, int]:
    """全部状态字，供主机与测试对表。

    Returns:
        名字 -> 状态字。
    """
    return {
        "OK": ST_OK,
        "ABORT": ST_ABORT,
        "BAD_OP": ST_BAD_OP,
        "BAD_TIER": ST_BAD_TIER,
        "VERIFY": ST_VERIFY,
    }


def request_layout() -> List[Tuple[int, int, str]]:
    """请求块字段表（24 字节 <IIIIQ>）。

    Returns:
        [(偏移, 字节数, 名字)]。
    """
    return [
        (0x00, 4, "op"),
        (0x04, 4, "tier"),
        (0x08, 4, "reserved0"),
        (0x0C, 4, "reserved1"),
        (0x10, 8, "reserved2"),
    ]


def ledger_layout() -> List[Tuple[int, int, str]]:
    """记账区字段表（32 字节）。

    Returns:
        [(偏移, 字节数, 名字)]。
    """
    return [
        (0x00, 4, "magic"),
        (0x04, 4, "op"),
        (0x08, 4, "status"),
        (0x0C, 4, "site_count"),
        (0x10, 4, "written"),
        (0x14, 4, "ready"),
        (0x18, 4, "failed_index"),
        (0x1C, 4, "chunk"),
    ]


def receipt_layout() -> List[Tuple[int, int, str]]:
    """回执槽字段表（16 字节）。

    Returns:
        [(偏移, 字节数, 名字)]。
    """
    return [
        (0x00, 4, "op"),
        (0x04, 4, "status"),
        (0x08, 4, "written"),
        (0x0C, 4, "failed_index"),
    ]
