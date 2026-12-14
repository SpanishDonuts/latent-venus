# -*- coding: utf-8 -*-
"""机内 flash 读 + FNV-1a 32 蹦床的源码：S9FREAD。

**它把「机内读 flash」和「机内算 FNV-1a 32」合成一次原生调用。**

实验脚本 build/_fread.py 已经把这 312 字节 / 78 条指令的蹦床在真机上跑通了三块整块
校验（docs/61），本模块是它的正式化：源码逐条照抄，字节与 sha256
`e7dbcff779ec4748f4952a2d7b40e4653db913384dde7073a7aa88a95a1919ed` 钉死，
主机侧流程在 kit/s9mod/blockfnv.py。

**参数块布局**（基址 STATE = 0x11E5AAA00 = core.RECORD_STATE_BASE，0x28 字节）::

    +0x00  src     u64  flash 源地址（跳进本模块之前由主机写好）
    +0x08  length  u64  要处理的字节数，必须是 PAGE=0x100 的整数倍
    +0x10  fnv     u32  FNV-1a 32 状态：进模块时是初值（默认 0x811C9DC5，
                       链式调用时是上一段的终值），出模块时是终值
    +0x18  dest    u64  拷贝目的地；0 = 只算 FNV 不拷贝
    +0x20  done    u64  出参：已处理的字节数（失败时是出错那一刻的偏移）

**见证区布局**（基址 WITNESS = 0x11E5AA800 = core.HOOK_CHAIN.witness，本模块自定）::

    +0x00  魔数      0x31445246   'F','R','D','1' 小端读作 FRD1
    +0x04  阶段      1 进入 / 2 完成 / 0xFF 失败
    +0x08  lastret   失败时写 flash 读 API 的 w0；成功路径不写

**魔数与哨兵为什么是这两个值。** 0x31445246 是实验脚本里已经实测跑通的值，
与既有模块写进同一见证槽的魔数（codex_boot / codex_autorun 的 0x4F545541、
arm/probe.py 的 0x5250524F、codex_tramp 的 0x504D5254、codex_mover 的 0x564F4D53）
都不等；返回值哨兵 0x53394600 是状态字族 0x5339xxxx 里的新值，全仓 grep 只有
build/_fread.py 与 docs/61 命中（那两处就是本模块自己）。**这两个值都不能改**：
改了 sha256 就对不上真机实测的那份字节。

**flash 读 API 的调用约定**（0x11CB45340，docs/61 实测）：x0=源地址、x1=缓冲、
x2=长度（实测 256 字节/页），w0=0 成功。每页调一次，页缓冲 PAGEBUF=0x11E5AA400。
机内读 flash 不会掉 CDC（此前列为 UNCERTAIN，已关闭）。

**装载址必须参数化。** build_source() 不含装载址——蹦床里没有一个字节依赖自己被装
在哪里（全部是绝对地址立即数 + PC 相对分支），所以主机侧可以把它写到任意已证可执行
的空地。默认 0x11F503000（ramstub.LANDING_BASE，postboot5 镜像里 512 字节全 0、
已证可执行）；主控正在扫可执行空地，换址时只需改 blockfnv.plan(load=...)，
本模块不需要重新编译。装载址由 blockfnv.validate() 统一把关：8 字节对齐、落在
core.RAM_WINDOW、不压状态区 / 见证区 / 指针槽 / stage 基址 / EEPROM 禁区。

**体积。** 代码体 312 字节（0x138），远小于加载器上限 0x7E0；末条是 ret。
栈帧 0x60，保存 x19..x26 与 x29/x30。

UNCERTAIN
---------
* 装载址 0x11F503000 在第二轮取证里出现过「别人的代码」（docs/61 末尾记的是 mover 的
  0x11F503480 一带），所以主机侧必须能在换址后重跑，不能把 0x11F503000 当成永久安全。
* length 不是 PAGE 整数倍时本模块不做任何事：最后一页会被整页读进来并整页计入 FNV，
  多算的字节会让 FNV 与主机对不上。主机侧 plan() 因此只发 PAGE 的整数倍长度。
* 失败路径只写 lastret 与 done，不写 fnv：此时 +0x10 是「进模块时的初值」，不是终值。
"""

from __future__ import annotations

from typing import List

__all__ = [
    "NAME", "VERSION", "SOURCE", "build_source", "expected_words",
    "WITNESS", "STATE", "PAGEBUF", "FLASH_READ", "RAM_LOAD",
    "MAGIC", "SENTINEL", "PAGE", "FNV_BASIS", "FNV_PRIME", "FRAME",
    "MAX_BODY", "PARAM_BLOCK_BYTES",
    "SRC_OFFSET", "LENGTH_OFFSET", "FNV_OFFSET", "DEST_OFFSET", "DONE_OFFSET",
    "MAGIC_OFFSET", "STAGE_OFFSET", "LASTRET_OFFSET",
    "STAGE_ENTER", "STAGE_DONE", "STAGE_FAIL",
    "EXPECTED_SHA256", "EXPECTED_BYTES", "EXPECTED_INSTRUCTIONS",
]

NAME = "S9FREAD"
VERSION = "0220"

WITNESS = 0x11E5AA800
"""见证区基址（= core.HOOK_CHAIN.witness）。"""

STATE = 0x11E5AAA00
"""参数块基址（= core.RECORD_STATE_BASE），0x28 字节。"""

PAGEBUF = 0x11E5AA400
"""页缓冲：flash 读 API 一次写 256 字节进来。"""

FLASH_READ = 0x11CB45340
"""固件 flash 读 API：x0=源 x1=缓冲 x2=长度，w0=0 成功。"""

RAM_LOAD = 0x11F503000
"""默认装载址（= ramstub.LANDING_BASE，已证可执行的 512 字节空地）。

主机侧可以覆盖：blockfnv.plan(load=...) 会重新校验。本模块的字节与装载址无关。
"""

MAGIC = 0x31445246
"""见证区首字：'F','R','D','1' 小端。实验脚本实测值，不可改（sha256 钉死）。"""

SENTINEL = 0x53394600
"""返回值 w0：0x5339xxxx 状态字族里的新值，全仓只有本模块用。"""

PAGE = 0x100
"""一次 flash 读的长度（256 字节/页，实测）。"""

FNV_BASIS = 0x811C9DC5
"""FNV-1a 32 初值。"""

FNV_PRIME = 0x01000193
"""FNV-1a 32 乘数。"""

FRAME = 0x60
"""栈帧大小：保存 x19..x26 与 x29/x30。"""

MAX_BODY = 0x7E0
"""加载器接受的模块体上限。"""

PARAM_BLOCK_BYTES = 0x28
"""参数块长度（src/length/fnv+pad/dest/done）。"""

SRC_OFFSET = 0x00
LENGTH_OFFSET = 0x08
FNV_OFFSET = 0x10
DEST_OFFSET = 0x18
DONE_OFFSET = 0x20
"""参数块里五个字段的偏移。"""

MAGIC_OFFSET = 0x00
STAGE_OFFSET = 0x04
LASTRET_OFFSET = 0x08
"""见证区里三个字段的偏移。"""

STAGE_ENTER = 1
STAGE_DONE = 2
STAGE_FAIL = 0xFF
"""见证区 +0x04 的三个取值。"""

EXPECTED_SHA256 = (
    "e7dbcff779ec4748f4952a2d7b40e4653db913384dde7073a7aa88a95a1919ed")
"""真机实测那份字节的 sha256（312 字节 / 78 条）。"""

EXPECTED_BYTES = 312
EXPECTED_INSTRUCTIONS = 78

SOURCE = """; ---- 机内 flash 读 + FNV-1a 32 蹦床 ------------------------------------
; 逐条照抄 build/_fread.py 的实测版本：字节、顺序、立即数一个都不许动。
; 参数块 STATE：+0x00 src / +0x08 length / +0x10 fnv / +0x18 dest / +0x20 done
; 见证区 WITNESS：+0x00 魔数 / +0x04 阶段 / +0x08 lastret
        sub     sp, sp, #0x60
        stp     x19, x20, [sp, #0x00]
        stp     x21, x22, [sp, #0x10]
        stp     x23, x24, [sp, #0x20]
        stp     x25, x26, [sp, #0x30]
        stp     x29, x30, [sp, #0x40]

        ldr     x19, #%(state)#x
        ldr     x20, [x19, #0x00]
        ldr     x21, [x19, #0x08]
        ldr     w22, [x19, #0x10]
        ldr     x25, [x19, #0x18]
        mov     x23, xzr
        ldr     x24, #%(witness)#x
        ldr     x26, #%(pagebuf)#x
        mov     w9, #%(magic_lo)#x
        movk    w9, #%(magic_hi)#x, lsl #16
        str     w9, [x24, #0x00]
        mov     w9, #1
        str     w9, [x24, #0x04]

__loop:
        cmp     x23, x21
        b.hs    __done
        add     x0, x20, x23
        mov     x1, x26
        mov     w2, #%(page)#x
        ldr     x9, #%(flash_read)#x
        blr     x9
        cbnz    w0, __fail

        mov     x10, xzr
        mov     w13, #0x193
        movk    w13, #0x100, lsl #16
__fnv:
        ldrb    w12, [x26, x10]
        eor     w22, w22, w12
        mul     w22, w22, w13
        add     x10, x10, #1
        cmp     x10, #%(page)#x
        b.lo    __fnv

        cbz     x25, __next
        mov     x10, xzr
__copy:
        add     x11, x26, x10
        add     x12, x25, x23
        add     x12, x12, x10
        ldp     x13, x14, [x11]
        ldp     x15, x16, [x11, #0x10]
        stp     x13, x14, [x12]
        stp     x15, x16, [x12, #0x10]
        add     x10, x10, #0x20
        cmp     x10, #%(page)#x
        b.lo    __copy

__next:
        add     x23, x23, #%(page)#x
        b       __loop

__done:
        str     w22, [x19, #0x10]
        str     x23, [x19, #0x20]
        mov     w9, #2
        str     w9, [x24, #0x04]
        mov     w0, #%(sentinel_lo)#x
        movk    w0, #%(sentinel_hi)#x, lsl #16
        b       __leave

__fail:
        str     w0, [x24, #0x08]
        str     x23, [x19, #0x20]
        mov     w9, #0xFF
        str     w9, [x24, #0x04]
        mov     w0, #%(sentinel_lo)#x
        movk    w0, #%(sentinel_hi)#x, lsl #16

__leave:
        ldp     x19, x20, [sp, #0x00]
        ldp     x21, x22, [sp, #0x10]
        ldp     x23, x24, [sp, #0x20]
        ldp     x25, x26, [sp, #0x30]
        ldp     x29, x30, [sp, #0x40]
        add     sp, sp, #0x60
        ret
"""


def build_source(extra: str = "") -> str:
    """生成汇编源（占位符换成真实地址与常量）。

    装载址不出现在源码里：本模块的字节与它被装在哪里无关。

    Args:
        extra: 追加在末尾的额外语句，测试用（默认空 = 逐字节等于实测版本）。

    Returns:
        完整汇编源。
    """
    values = {
        "state": STATE,
        "witness": WITNESS,
        "pagebuf": PAGEBUF,
        "flash_read": FLASH_READ,
        "page": PAGE,
        "magic_lo": MAGIC & 0xFFFF,
        "magic_hi": (MAGIC >> 16) & 0xFFFF,
        "sentinel_lo": SENTINEL & 0xFFFF,
        "sentinel_hi": (SENTINEL >> 16) & 0xFFFF,
    }
    text = SOURCE % values
    if extra:
        text = text.rstrip("\n") + "\n" + extra.strip("\n") + "\n"
    return text


def expected_words() -> List[int]:
    """成功路径上见证区里能确定下来的两个字。

    lastret 只在失败路径写，成功时不写，所以不在这里断言。

    Returns:
        [魔数, 阶段=完成]。
    """
    return [MAGIC, STAGE_DONE]
