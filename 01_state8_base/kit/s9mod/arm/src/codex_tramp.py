# -*- coding: utf-8 -*-
"""机内 ABI 探针蹦床的源码：S9TRMP。

**它只回答两个问题，而且只花一次开机。**

1. 我们用 `eq` 写进 RAM 的自写 ARM64 代码，固件到底会不会执行？
2. 原生分派（avio_lut_read_test 那条通路）调用目标函数时，x0..x3 里到底是什么？

所以这个模块是整个工具链里最「笨」的一段：进门的第一个动作就是把答案写进见证区，
写完立刻返回哨兵值。它**不读 ctx、不碰卡、不调任何固件 API、不建栈帧、不解引用
x0..x3**——四个入参只当数值原样存起来。这样任何入口约定猜错了都不会让实验失败，
而失败本身（见证区没变 / 见证区变了但参数不对）恰好就是那两个问题的答案。

**见证区布局**（基址 0x11E5AA800 = core.HOOK_CHAIN.witness，本模块自定，逐字节钉死）::

    +0x00  魔数      0x504D5254   'T','R','M','P' 小端读作 TRMP
    +0x04  步骤计数  6            六条 str 全部落盘之后才写；读到 6 = 写完整了
    +0x08  保留      不写（留给别的模块，本模块绝不碰）
    +0x0C  保留      不写
    +0x10  x0 低 32 位
    +0x14  x1 低 32 位
    +0x18  x2 低 32 位
    +0x1C  x3 低 32 位

**魔数为什么不撞车。** 既有模块写进同一个见证槽的魔数只有两个：
codex_boot / codex_autorun 的 0x4F545541（'AUTO'）与 arm/probe.py 的 0x5250524F
（'ORPR'）。本模块取 0x504D5254（'TRMP'），与两者都不等，也不在 codex_menu /
codex_persist 写的动态状态字里出现过，所以「见证区首字 == 0x504D5254」是本模块
被真正执行过的唯一充分证据。魔数用 movz + movk 两段装（高低半字都非零），
一次写盘，不存在「拼到一半」的中间态。

**步骤计数为什么放最后写。** 魔数与四个入参先落，步骤计数 6 最后落。于是
「首字是魔数但 +0x04 不是 6」直接说明中途被打断（多半是 cache/总线异常），
而不是被别的模块覆盖——这两种失败以前在见证区里长得一模一样。

**返回值。** w0 = 0x53395A00，状态字族 0x5339xxxx 里的新值。已用过的值逐条核对过
（docs/52 的 0x53394250 / 0x53395201 / 0x53395031、navigator.py 的 0x53395100 /
0x53395501 / 0x53395201 / 0x53395500 / 0x53394C01 / 0x53394C02 / 0x53390000、
stockcard.py 的 0x53395201 / 0x53395031、codex_boot 的 0x533955xx、
codex_persist 的 0x53394E5x），0x53395A00 不在其中，全仓 grep 无命中。

**RAM_LOAD 选 0x11F503000 的理由。** 它是 ramstub.LANDING_BASE：postboot5 镜像里
同一页 0x11F503000..0x11F503200 是 512 字节全 0 的空地，**已证可执行**
（ramstub 的 docstring 记了实测结论：scratch 区 0x11E5AA900 / 0x11E5B6000 写进去
能回读但跳过去控制台就静默，不可执行——所以本模块绝不选那两块）。它同时满足：
落在 core.RAM_WINDOW（0x10F926000..0x120000000）之内；0x1000 对齐（当然 4 字节
对齐）；不在开机会被清成 0xFF 的 0x11E5AA400..0x11E5AB000；不在 EEPROM 禁区
0x10F810000..0x10F9163FF；不是指针槽 0x11F60B908、状态区 0x11E5AAA00、见证区
0x11E5AA800、stage 基址 0x11F600000；不落在原点下载区 0x11F959000..0x11F95A000；
也不与 codex_boot 的 RAM_LOAD 0x11E5AB000 或 dumpreg_isp 槽位 0x11F503260 重叠。
本模块体 68 字节，远小于那 512 字节空地。

**体积。** 代码体 68 字节（< 0x100），全部由 movz/movk/str/dc/dsb/ret 组成。
"""

from __future__ import annotations

from typing import List

__all__ = ["NAME", "VERSION", "SOURCE", "build_source", "expected_words",
           "WITNESS", "RAM_LOAD", "MAGIC", "STEP_COUNT", "SENTINEL",
           "ARG_OFFSETS", "STEP_OFFSET", "MAGIC_OFFSET"]

NAME = "S9TRMP"
VERSION = "0220"

WITNESS = 0x11E5AA800
"""见证区基址（= core.HOOK_CHAIN.witness）。"""

RAM_LOAD = 0x11F503000
"""本模块被写进 RAM 的位置（= ramstub.LANDING_BASE，已证可执行的 512 字节空地）。"""

MAGIC = 0x504D5254
"""见证区首字：'T','R','M','P' 小端。与 0x4F545541 / 0x5250524F 都不撞车。"""

STEP_COUNT = 6
"""见证区 +0x04：六条 str 全部落盘后写入的步骤计数。"""

SENTINEL = 0x53395A00
"""返回值 w0：0x5339xxxx 状态字族里的新值，全仓未用过。"""

MAGIC_OFFSET = 0x00
STEP_OFFSET = 0x04
ARG_OFFSETS = (0x10, 0x14, 0x18, 0x1C)
"""x0..x3 低 32 位在见证区里的偏移，顺序即寄存器顺序。"""

SOURCE = """; ---- ABI 探针蹦床：进门先落见证区，落完立刻返回哨兵 ------------------------
; 硬约束：不读 ctx、不碰卡、不调固件 API（无 blr / bl / br）、不用 sp、
; 不解引用 x0..x3（只把它们当数值存起来）。
; 见证区 0x11E5AA800：+0x00 魔数 / +0x04 步骤计数 / +0x10..+0x1C 四个入参低 32 位
        ldr     x10, #%(witness)#x
        movz    w11, #%(magic_lo)#x
        movk    w11, #%(magic_hi)#x, lsl #16
        str     w11, [x10]
        str     w0, [x10, #0x10]
        str     w1, [x10, #0x14]
        str     w2, [x10, #0x18]
        str     w3, [x10, #0x1c]
        movz    w11, #%(step_count)#x
        str     w11, [x10, #4]
        dc      cvac, x10
        dsb     sy
        movz    w0, #%(sentinel_lo)#x
        movk    w0, #%(sentinel_hi)#x, lsl #16
        ret
"""


def build_source(extra: str = "") -> str:
    """生成汇编源（占位符换成真实地址与常量）。

    Args:
        extra: 追加在末尾的额外语句，测试用。

    Returns:
        完整汇编源。
    """
    values = {
        "witness": WITNESS,
        "magic_lo": MAGIC & 0xFFFF,
        "magic_hi": (MAGIC >> 16) & 0xFFFF,
        "step_count": STEP_COUNT,
        "sentinel_lo": SENTINEL & 0xFFFF,
        "sentinel_hi": (SENTINEL >> 16) & 0xFFFF,
    }
    text = SOURCE % values
    if extra:
        text = text.rstrip("\n") + "\n" + extra.strip("\n") + "\n"
    return text


def expected_words() -> List[int]:
    """见证区里本模块能确定下来的两个字。

    x0..x3 是被测调用方给的，本模块无从预知，所以不在这里断言。

    Returns:
        [魔数, 步骤计数]。
    """
    return [MAGIC, STEP_COUNT]
