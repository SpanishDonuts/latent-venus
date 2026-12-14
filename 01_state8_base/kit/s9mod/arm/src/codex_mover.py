# -*- coding: utf-8 -*-
r"""ctx 无关的卡模块搬运蹦床：S9MOVE。

**它要回答的问题只有一个：自写模块体能不能第一次真正被执行。**

codex_tramp（S9TRMP）只写见证区就返回，证明的是「加载器会执行我们写进 RAM 的
代码」。但那不是搬运——原厂 S9AUTO 的职责是把卡上的固件体读进 RAM、校验、再
转交。本模块把那条路径的最小闭环补齐，而且**不依赖任何入参**：

* 不读 x0 / x1（ctx 与 phase 一律不看），所以入口约定猜错也不会让实验失败；
* 不建 ctx、不碰任何 ctx 相对偏移，全部用绝对地址；
* 打开记录在**栈上自己构**，文件名是模块常量，不依赖调用方给缓冲。

**流程**（每推进一步都改写见证区 +0x04 的阶段字，主机据此看出停在哪一步）::

    阶段 1  写见证区（魔数 / 阶段 / 清零错误码）→ 调卡初始化
    阶段 2  卡初始化通过 → 栈上构 0x28 字节打开记录 + 文件名 → 调文件打开
    阶段 3  打开成功 → 调读块把整份卡模块（16 字节头 + 体）读进 RAM 目标区
            → 立刻调关闭
    阶段 4  读成功 → 四校验：magic（按族）/ tag / len / FNV-1a 32
    阶段 5  校验全过 → 页对齐 + dc cvac + dsb sy
    阶段 6  跳到 模块体 = 目标区 + 0x10 执行（用 blr，模块体的 ret 回到本模块）

**见证区布局**（基址 0x11E5AA800 = core.HOOK_CHAIN.witness，本模块自定）::

    +0x00  魔数          0x564F4D53   'S','M','O','V' 小端（不是探针的 0x504D5254）
    +0x04  阶段字        1..6，每推进一步改写成不同的值
    +0x08  错误/返回码   成功路径写状态字 0x53396D00；失败路径写 0x53396D01..07
    +0x0C  最近一次固件 API 的返回值（卡初始化 / 打开 / 读块）
    +0x10  读块实际读到的字节数
    +0x14  关闭调用的返回值

失败时**阶段字停在出错的那一步**，所以「+0x04 是几」+「+0x08 是哪个错误码」
两个数就能定位到具体哪一次调用或哪一项校验挂了。

**状态字。** 成功返回 w0 = 0x53396D00，失败返回 0x53396D01..0x53396D07，全部
落在 0x5339xxxx 状态字族里，且全仓 grep 零命中（已用过的值：docs/52 的
0x53394250 / 0x53395201 / 0x53395031、navigator 的 0x53395100 / 0x53395501 /
0x53395201 / 0x53395500 / 0x53394C01 / 0x53394C02 / 0x53390000、stockcard 的
0x53395201 / 0x53395031、codex_boot 的 0x533955xx、codex_persist 的 0x53394E5x、
codex_tramp 的 0x53395A00）。0x53396Dxx 一个都没被用过。

**卡上文件名。** 默认 "A:\S9PERS.BIN"，写成模块常量（用 movz/movk + str 逐个
8 字节落进栈上的记录尾部），build_source(name=...) 可替换。

**RAM 目标区 0x11F504000。** 落在 core.RAM_WINDOW（0x10F926000..0x120000000）
之内，页对齐，因此「16 字节头 + 不超过 0x7E0 的体」整份落在一页里，一条
dc cvac 就够。它避开了：开机会被清成 0xFF 的 0x11E5AA400..0x11E5AB000、原点
下载区 0x11F959000..0x11F95A000、指针槽 0x11F60B908、状态区 0x11E5AAA00、
见证区 0x11E5AA800、stage 基址 0x11F600000、以及探针 codex_tramp 的
RAM_LOAD 0x11F503000（连同 ramstub 的 dumpreg_isp 槽 0x11F503260..0x11F503464
一起避开）。**UNCERTAIN**：0x11F504000 这一页的「可执行」属性没有实机证据——
已证可执行的只有 ramstub.LANDING_BASE 那一页 0x11F503000..0x11F503200，而它
被探针占着。若真机拒绝执行，build_source(target=...) 可换址（首选
ramstub.LANDING_BASE，前提是同一次开机不装探针）。

**栈帧纪律。** 入口 sub sp, sp, #0xC0 之后：x29/x30 在 +0x00/+0x08，x19..x28
在 +0x10..+0x6F（12 个被保存寄存器正好占满 0x10..0x6F），0x28 字节打开记录
在 +0x70，文件名紧跟其后在 +0x98（上限 0x28 字节，0x98+0x28 = 0xC0 正好封顶）。
暂存一律放在 0x70 以上，绝不覆盖已保存寄存器——这个 bug 刚修过一次。

**跨 blr 的值全在 x19..x28。** x19 = 见证区、x20 = 目标区、x21 = 句柄、
x22 = 读到的字节数、x23..x27 = 校验与 FNV 的工作寄存器、x28 = 模块体入口。
x0..x18 是调用者保存的，只在两次 blr 之间当临时用。本模块**不保证** x0..x18
的现场（返回时只有 w0 有意义），这一点与原厂蹦床一致。

**四校验的口径（与 kit/s9mod/card.py 对齐）。**

* magic：只认 S9C1 0x31433953 / S9M1 0x314D3953 / S9A2 0x32413953。
* tag（头部第四字）：S9C1 与 S9A2 是 0x210，S9M1 是 1（= card.TAG_BY_FAMILY）。
* len（头部第二字 = 代码体字节数）：1..0x7DF 且 4 字节对齐；另外要求「读到的
  字节数 >= len + 0x10」，即整份文件真的到齐了。
* FNV-1a 32：basis 0x811C9DC5 / prime 0x01000193。覆盖区间按
  card._fingerprint_for / card.check_body 的**实际代码**（不是它 docstring 写的
  「取 header.length 字节」）：source = 文件去掉 16 字节头之后的全部字节，
  skip = 描述区大小（S9C1 为 0，S9A2/S9M1 为 0x30），**skip >= len(source) 时
  skip 归零**，然后对 source[skip:] 一直到**文件尾**求值。我们自己打包的模块
  没有尾部，所以「到文件尾」与「到 header.length」两种口径给出同一个值；
  本模块按代码的实际行为实现（覆盖到读块读到的最后一个字节）。
  **UNCERTAIN**：原厂第三方大模块的 raw_body 比 header.length 长 skip 字节，
  本模块只按「读块读到的字节数」定尾，若某天目标文件带尾部，两种口径会分叉。

**打开记录（0x28 字节）的取证。** docs/43 §6.4 给了字段表，本模块按 res/card/
S9AUTO.BIN 的**原始字节**（body 偏移 0x7A0，file offset 0x7B0）逐字节复刻：

    +0x00  8  45 4C 39 53 00 00 00 00   u64 0x53394C45（字节序 'S','9','L','E'）
    +0x08  8  40 00 00 00 00 00 05 00   u64 0x0005000000000040
    +0x10  8  全 0                        保留
    +0x18  12 "S9CODE11" + 4 个 0          子标识
    +0x24  4  全 0                        补齐到 0x28
    +0x28  —  文件名（以 NUL 结尾）        紧跟在结构之后

**UNCERTAIN（记录字段）**：

1. +0x08 的语义：低 32 位 0x40、高 32 位 0x50000，docs/43 标为「预期长度 +
   标志位」。本模块**原样照抄原厂字节**，不按「模块大小」改写——因为没有证据
   说明固件会不会用它做长度校验。
2. docs/43 写子标识在 +0x1C、宽 12 字节；按原厂字节实测它起于 **+0x18**
   （+0x1C 会让 12 字节的尾巴越过 +0x28）。本模块按字节证据取 +0x18，
   docs 的偏移按笔误处理。
3. +0x00 的 0x53394C45 是不是「记录类型标签」仍是反推（docs/43 §6.4 已标
   UNCERTAIN）；本模块只保证字节与原厂一致。
4. 0x11F9597A0 / 0x11F959C60 / 0x11F9598E0 的符号名是按调用形态命名的，
   固件无符号（docs/43 §5.3 已标 UNCERTAIN）。
5. 读块的 w1 语义（标志 or 长度）：原厂传 0x50000，本模块传 0x800（= 读取
   上限）。**UNCERTAIN**：若 w1 其实是标志位而长度由记录里的 +0x08 决定，
   0x800 会被当成非法标志；真机若读回 0 就把 READ_MAX 换成 0x50000 再试。
6. 卡读 0x11CB246A0 的 x0 语义（路径串 vs 句柄）docs/43 §5.2 标 UNCERTAIN，
   本模块**完全不用卡读**，只走 文件打开 / 读块 / 关闭 这条有 0x28 记录证据的路。
7. 目标页 0x11F504000 的可执行性（见上文）。
8. 阶段 5 只做 dc cvac + dsb sy（与原厂 S9AUTO 的 VA 0x3C8/0x3D4 一致），
   没有做 ic ivau / isb。**UNCERTAIN**：若目标页的 I-cache 与 D-cache 不一致，
   跳过去会执行到旧内容；原厂这么写并且能跑，所以本模块照抄。

**跳转用 blr 而不是 br。** br 会把模块体的 ret 直接交给加载器，本模块就没机会
写成功状态字；blr 让模块体的 ret 回到本模块，状态字与阶段字都能落盘。副作用是
x30 被模块体覆盖——入口已经把 x30 存进栈里，离场时恢复，所以不影响本模块自己的
返回。**注意**：跳过去之前 w0 已经装好成功状态字并写进见证区 +0x08，因此即使
模块体不返回（自己跳走），主机也能看到「四校验全过、已交接」。

**体积。** 全部由 movz/movk/ldr/str/cmp/分支/dc/dsb/blr/ret 组成，远小于
加载器上限 0x7E0（实测值见交付报告）。
"""

from __future__ import annotations

from typing import List

__all__ = ["NAME", "VERSION", "SOURCE", "build_source", "expected_words",
           "WITNESS", "MAGIC", "RAM_TARGET", "DEFAULT_NAME", "READ_MAX",
           "CARD_INIT", "FILE_OPEN", "FILE_READ", "FILE_CLOSE",
           "MAGIC_OFFSET", "STAGE_OFFSET", "CODE_OFFSET", "LASTRET_OFFSET",
           "READBYTES_OFFSET", "CLOSERET_OFFSET",
           "STAGE_ENTER", "STAGE_CARD_OK", "STAGE_OPEN_OK", "STAGE_READ_OK",
           "STAGE_VERIFIED", "STAGE_HANDOFF",
           "ST_OK", "ST_CARD", "ST_OPEN", "ST_READ", "ST_MAGIC", "ST_TAG",
           "ST_LEN", "ST_FNV",
           "FRAME_BYTES", "RECORD_SP", "NAME_SP", "NAME_MAX",
           "RECORD_TAG", "RECORD_LEN_FLAGS", "RECORD_SUBID",
           "FNV_BASIS", "FNV_PRIME", "FNV_MASK",
           "MAGIC_C1", "MAGIC_M1", "MAGIC_A2",
           "DESC_C1", "DESC_M1", "DESC_A2", "TAG_C1", "TAG_M1", "TAG_A2",
           "LEN_MAX", "LEN_MAX_MINUS_ONE"]

NAME = "S9MOVE"
VERSION = "0220"

#: 固件 API（全部来自 docs/43 的逐指令证据）
CARD_INIT = 0x11CB2ABE0
"""卡初始化：无参，返回 1 才算卡可用。"""

FILE_OPEN = 0x11F9597A0
"""文件打开：x0 = 0x28 字节请求记录指针，返回 w0 >= 1 为句柄。"""

FILE_READ = 0x11F959C60
"""读块：w0 = 句柄，w1 = 标志或长度，x2 = 目标指针，w3 = 0。"""

FILE_CLOSE = 0x11F9598E0
"""关闭：w0 = 句柄。"""

WITNESS = 0x11F503800
"""本模块自己的见证区基址。

**不能是 0x11E5AA800。** 被加载的模块（codex_persist）把回执写在那里
（+0x04 状态字 / +0x08 长度 / +0x0C 源地址），交接之后会把本模块的阶段字、
错误码、最近一次返回值全部盖掉，主机就分不清「停在哪一步」和「模块说了什么」。
同理不能落在 0x11E5AA840（固件全局 CARD_STATE_BLOCK，见 tools/arm_disasm.py）
附近。默认取探针页内 0x11F503800：与建议加载址 MOVER_LOAD=0x11F503480 同页
（该页已证可执行），且在 ramstub 的 dumpreg_isp 槽（0x11F503260..0x11F503464）之后。
"""

MOVER_LOAD = 0x11F503480
"""建议加载址（主机侧 tramp / blockflow 用；本模块源码自身不引用它）。"""

MODULE_CTX = 0x11E5AAA00
"""交给被加载模块的 ctx = core.RECORD_STATE_BASE：主机在触发前把请求块写在这里。"""

MODULE_PHASE = 9
"""交给被加载模块的阶段号：codex_persist 的阶段守卫只接受 9..16。"""

MAGIC = 0x564F4D53
"""见证区首字：'S','M','O','V' 小端。与探针的 0x504D5254、boot 的 0x4F545541、
probe 的 0x5250524F 都不撞车。"""

RAM_TARGET = 0x11F504000
"""读进来的卡模块落在哪里（页对齐，避开全部禁区，见模块 docstring）。"""

READ_MAX = 0x800
"""读块时传给 w1 的最大字节数（16 字节头 + 0x7E0 体 = 0x7F0 < 0x800）。"""

DEFAULT_NAME = "A:\\S9PERS.BIN"
"""卡上文件名常量（build_source(name=...) 可替换）。"""

#: 见证区偏移
MAGIC_OFFSET = 0x00
STAGE_OFFSET = 0x04
CODE_OFFSET = 0x08
LASTRET_OFFSET = 0x0C
READBYTES_OFFSET = 0x10
CLOSERET_OFFSET = 0x14
MODRET_OFFSET = 0x18

#: 阶段字（每推进一步一个不同的值）
STAGE_ENTER = 1
STAGE_CARD_OK = 2
STAGE_OPEN_OK = 3
STAGE_READ_OK = 4
STAGE_VERIFIED = 5
STAGE_HANDOFF = 6

#: 状态字（0x5339xxxx 族，全仓未用）
ST_OK = 0x53396D00
ST_CARD = 0x53396D01
ST_OPEN = 0x53396D02
ST_READ = 0x53396D03
ST_MAGIC = 0x53396D04
ST_TAG = 0x53396D05
ST_LEN = 0x53396D06
ST_FNV = 0x53396D07

#: 栈帧
FRAME_BYTES = 0xC0
RECORD_SP = 0x70
NAME_SP = 0x98
NAME_MAX = 0x28

#: 打开记录常量（res/card/S9AUTO.BIN body 0x7A0 的原始字节）
RECORD_TAG = 0x53394C45
RECORD_LEN_FLAGS = 0x0005000000000040
RECORD_SUBID = 0x313145444F433953
"""'S','9','C','O','D','E','1','1' 小端。"""

#: FNV-1a 32
FNV_BASIS = 0x811C9DC5
FNV_PRIME = 0x01000193
FNV_MASK = 0xFFFFFFFF

#: 头部 magic 与族参数
MAGIC_C1 = 0x31433953
MAGIC_M1 = 0x314D3953
MAGIC_A2 = 0x32413953
DESC_C1 = 0x0
DESC_M1 = 0x30
DESC_A2 = 0x30
TAG_C1 = 0x210
TAG_M1 = 0x1
TAG_A2 = 0x210

#: 长度上限（加载器约束 0x7E0，len 字段 1..0x7DF 且 4 对齐）
LEN_MAX = 0x7DF
LEN_MAX_MINUS_ONE = LEN_MAX - 1

SOURCE = """; ---- S9MOVE：ctx 无关的卡模块搬运蹦床 --------------------------------------
; 不读 x0/x1 入参、不碰 ctx，全部绝对地址。
; 见证区 0x11E5AA800：+0x00 魔数 / +0x04 阶段字 / +0x08 错误或返回码 /
; +0x0C 最近一次 API 返回 / +0x10 读到的字节数 / +0x14 关闭返回值。
; 栈帧 0xC0：x29/x30 在 +0x00/+0x08，x19..x28 在 +0x10..+0x6F，
; 0x28 字节打开记录在 +0x70，文件名在 +0x98（上限 0x28 字节）。
        sub     sp, sp, #%(frame)#x
        str     x29, [sp, #0x00]
        str     x30, [sp, #0x08]
        str     x19, [sp, #0x10]
        str     x20, [sp, #0x18]
        str     x21, [sp, #0x20]
        str     x22, [sp, #0x28]
        str     x23, [sp, #0x30]
        str     x24, [sp, #0x38]
        str     x25, [sp, #0x40]
        str     x26, [sp, #0x48]
        str     x27, [sp, #0x50]
        str     x28, [sp, #0x58]
        mov     x29, sp

; ---- 阶段 1：见证区 + 卡初始化 ---------------------------------------------
        ldr     x19, #%(witness)#x
        movz    w9, #%(magic_lo)#x
        movk    w9, #%(magic_hi)#x, lsl #16
        str     w9, [x19]
        movz    w9, #%(stage_enter)#x
        str     w9, [x19, #0x04]
        str     wzr, [x19, #0x08]
        str     wzr, [x19, #0x0c]
        str     wzr, [x19, #0x10]
        str     wzr, [x19, #0x14]
        ldr     x9, #%(card_init)#x
        blr     x9
        str     w0, [x19, #0x0c]
%(card_gate)s
        movz    w9, #%(stage_card_ok)#x
        str     w9, [x19, #0x04]

; ---- 阶段 2：栈上构 0x28 字节打开记录 + 文件名 ------------------------------
        add     x10, sp, #%(record_sp)#x
        movz    x9, #%(rec_tag_lo)#x
        movk    x9, #%(rec_tag_hi)#x, lsl #16
        str     x9, [x10]
%(rec_len_lines)s
        str     x9, [x10, #0x08]
        str     xzr, [x10, #0x10]
        movz    x9, #%(subid0)#x
        movk    x9, #%(subid1)#x, lsl #16
        movk    x9, #%(subid2)#x, lsl #32
        movk    x9, #%(subid3)#x, lsl #48
        str     x9, [x10, #0x18]
        str     wzr, [x10, #0x20]
        str     wzr, [x10, #0x24]
%(name_lines)s
        mov     x0, x10
        ldr     x9, #%(file_open)#x
        blr     x9
        str     w0, [x19, #0x0c]
        cmp     w0, #1
        b.lo    __open_fail
        mov     w21, w0
        movz    w9, #%(stage_open_ok)#x
        str     w9, [x19, #0x04]

; ---- 阶段 3：读块进 RAM 目标区，然后立刻关闭 --------------------------------
        mov     w0, w21
        movz    w1, #%(read_max_lo)#x
        movk    w1, #%(read_max_hi)#x, lsl #16
        ldr     x20, #%(target)#x
        mov     x2, x20
        mov     w3, wzr
        ldr     x9, #%(file_read)#x
        blr     x9
        str     w0, [x19, #0x10]
        str     w0, [x19, #0x0c]
        mov     w22, w0
        ldr     x9, #%(file_close)#x
        mov     w0, w21
        blr     x9
        str     w0, [x19, #0x14]
        cmp     w22, #0x10
        b.lo    __read_fail
        movz    w9, #%(stage_read_ok)#x
        str     w9, [x19, #0x04]

; ---- 阶段 4：四校验 magic（按族）/ tag / len / FNV-1a 32 --------------------
        ldr     w23, [x20]
        movz    w9, #%(c1_lo)#x
        movk    w9, #%(c1_hi)#x, lsl #16
        cmp     w23, w9
        b.eq    __family_c1
        movz    w9, #%(m1_lo)#x
        movk    w9, #%(m1_hi)#x, lsl #16
        cmp     w23, w9
        b.eq    __family_m1
        movz    w9, #%(a2_lo)#x
        movk    w9, #%(a2_hi)#x, lsl #16
        cmp     w23, w9
        b.ne    __magic_fail
        movz    w24, #%(desc_a2)#x
        movz    w25, #%(tag_a2)#x
        b       __tag_check
__family_c1:
        mov     w24, wzr
        movz    w25, #%(tag_c1)#x
        b       __tag_check
__family_m1:
        movz    w24, #%(desc_m1)#x
        movz    w25, #%(tag_m1)#x
__tag_check:
        ldr     w9, [x20, #0x0c]
        cmp     w9, w25
        b.ne    __tag_fail
        ldr     w26, [x20, #0x04]
        sub     w9, w26, #1
        movz    w10, #%(len_max_m1)#x
        cmp     w9, w10
        b.hi    __len_fail
        and     w9, w26, #3
        cbnz    w9, __len_fail
        add     w9, w26, #0x10
        cmp     w22, w9
        b.lo    __len_fail

; ---- FNV-1a 32：覆盖 文件体[skip:] 到读到的最后一个字节 ---------------------
        sub     w9, w22, #0x10
        cmp     w24, w9
        b.hs    __skip_zero
        b       __fnv_setup
__skip_zero:
        mov     w24, wzr
__fnv_setup:
        add     x23, x20, x24
        add     x23, x23, #0x10
        sub     w24, w9, w24
        movz    x25, #%(fnv_basis_lo)#x
        movk    x25, #%(fnv_basis_hi)#x, lsl #16
        movz    x26, #%(fnv_prime_lo)#x
        movk    x26, #%(fnv_prime_hi)#x, lsl #16
        movz    x27, #%(fnv_mask_lo)#x
        movk    x27, #%(fnv_mask_hi)#x, lsl #16
__fnv_loop:
        ldrb    w10, [x23], #1
        eor     x25, x25, x10
        mul     x25, x25, x26
        and     x25, x25, x27
        sub     w24, w24, #1
        cbnz    w24, __fnv_loop
        ldr     w9, [x20, #0x08]
        cmp     w9, w25
        b.ne    __fnv_fail

; ---- 阶段 5：页对齐 + 刷 cache ----------------------------------------------
        movz    w9, #%(stage_verified)#x
        str     w9, [x19, #0x04]
        add     x28, x20, #0x10
        and     x9, x28, #~0xfff
        dc      cvac, x9
        dsb     sy

; ---- 阶段 6：交接给模块体（先落成功状态字，再 blr 过去） --------------------
        movz    w0, #%(ok_lo)#x
        movk    w0, #%(ok_hi)#x, lsl #16
        str     w0, [x19, #0x08]
        movz    w9, #%(stage_handoff)#x
        str     w9, [x19, #0x04]
        ldr     x1, #%(module_ctx)#x
        movz    w0, #%(module_phase)#x
        blr     x28
        ldr     x19, #%(witness)#x
        str     w0, [x19, #0x18]
        movz    w0, #%(ok_lo)#x
        movk    w0, #%(ok_hi)#x, lsl #16
        b       __leave

; ---- 失败离场：每个错误一个自己的状态字，阶段字停在出错的那一步 ------------
__card_fail:
        movz    w0, #%(st_card_lo)#x
        movk    w0, #%(st_card_hi)#x, lsl #16
        b       __fail
__open_fail:
        movz    w0, #%(st_open_lo)#x
        movk    w0, #%(st_open_hi)#x, lsl #16
        b       __fail
__read_fail:
        movz    w0, #%(st_read_lo)#x
        movk    w0, #%(st_read_hi)#x, lsl #16
        b       __fail
__magic_fail:
        movz    w0, #%(st_magic_lo)#x
        movk    w0, #%(st_magic_hi)#x, lsl #16
        b       __fail
__tag_fail:
        movz    w0, #%(st_tag_lo)#x
        movk    w0, #%(st_tag_hi)#x, lsl #16
        b       __fail
__len_fail:
        movz    w0, #%(st_len_lo)#x
        movk    w0, #%(st_len_hi)#x, lsl #16
        b       __fail
__fnv_fail:
        movz    w0, #%(st_fnv_lo)#x
        movk    w0, #%(st_fnv_hi)#x, lsl #16

__fail:
        str     w0, [x19, #0x08]

__leave:
        dc      cvac, x19
        dsb     sy
        ldr     x19, [sp, #0x10]
        ldr     x20, [sp, #0x18]
        ldr     x21, [sp, #0x20]
        ldr     x22, [sp, #0x28]
        ldr     x23, [sp, #0x30]
        ldr     x24, [sp, #0x38]
        ldr     x25, [sp, #0x40]
        ldr     x26, [sp, #0x48]
        ldr     x27, [sp, #0x50]
        ldr     x28, [sp, #0x58]
        ldr     x29, [sp, #0x00]
        ldr     x30, [sp, #0x08]
        add     sp, sp, #%(frame)#x
        ret
"""


def _word16(value: int, index: int) -> int:
    """取 64 位值的第 index 个 16 位半字。

    Args:
        value: 64 位值。
        index: 0..3。

    Returns:
        16 位半字。
    """
    return (value >> (16 * index)) & 0xFFFF


def _const_lines(register: str, value: int) -> List[str]:
    """把一个 64 位常量拆成 movz + movk 序列（绝不用 64 位大立即数 mov）。

    Args:
        register: 目标寄存器名，如 "x9"。
        value: 64 位值。

    Returns:
        汇编行列表。
    """
    lines = ["        movz    %s, #0x%X" % (register, _word16(value, 0))]
    for index in range(1, 4):
        chunk = _word16(value, index)
        if chunk:
            lines.append("        movk    %s, #0x%X, lsl #%d"
                         % (register, chunk, 16 * index))
    return lines


def _name_lines(name: str) -> List[str]:
    """把文件名做成「逐个 8 字节写进打开记录尾部」的指令序列。

    文件名以 NUL 结尾并补齐到 8 字节边界，写在记录 +0x28 起的位置（栈上
    sp+0x98），不占模块体的数据段。

    Args:
        name: 卡上文件名，必须是 ASCII。

    Returns:
        汇编行列表。

    Raises:
        ValueError: 文件名不是 ASCII，或超过 NAME_MAX 字节。
    """
    try:
        raw = name.encode("ascii")
    except UnicodeEncodeError as exc:
        raise ValueError("文件名必须是 ASCII：%r" % name) from exc
    raw = raw + b"\x00"
    if len(raw) > NAME_MAX:
        raise ValueError("文件名 %d 字节，超过上限 %d" % (len(raw), NAME_MAX))
    raw = raw + b"\x00" * ((8 - len(raw) % 8) % 8)
    lines: List[str] = []
    for offset in range(0, len(raw), 8):
        value = int.from_bytes(raw[offset:offset + 8], "little")
        lines.extend(_const_lines("x9", value))
        lines.append("        str     x9, [x10, #0x%X]" % (0x28 + offset))
    return lines


def build_source(extra: str = "", name: str = DEFAULT_NAME,
                 target: int = RAM_TARGET, witness: int = WITNESS,
                 ctx: int = MODULE_CTX, phase: int = MODULE_PHASE,
                 gate_card_init: bool = True) -> str:
    r"""生成汇编源（占位符换成真实地址与常量）。

    Args:
        extra: 追加在末尾的额外语句，测试用。
        name: 卡上文件名，默认 "A:\S9PERS.BIN"。
        target: RAM 目标区地址，默认 RAM_TARGET。
        gate_card_init: 是否把卡初始化的返回值当闸门。默认 True，与原厂三个
            调用方一致（只认 1）。False 时去掉 `cmp w0,#1 / b.ne __card_fail`
            两条指令，其余**逐字节相同**——这是诊断变体：真机第一轮卡初始化
            返回 2（它是纯状态查询，读 P+0x15C26 的半字），用它回答「卡到底
            能不能打开」，而不是被闸门挡在第一步。

    Returns:
        完整汇编源。
    """
    if gate_card_init:
        gate = "        cmp     w0, #1\n        b.ne    __card_fail"
    else:
        gate = ""
    values = {
        "frame": FRAME_BYTES,
        "witness": witness,
        "module_ctx": ctx,
        "module_phase": phase,
        "magic_lo": MAGIC & 0xFFFF,
        "magic_hi": (MAGIC >> 16) & 0xFFFF,
        "stage_enter": STAGE_ENTER,
        "stage_card_ok": STAGE_CARD_OK,
        "stage_open_ok": STAGE_OPEN_OK,
        "stage_read_ok": STAGE_READ_OK,
        "stage_verified": STAGE_VERIFIED,
        "stage_handoff": STAGE_HANDOFF,
        "card_init": CARD_INIT,
        "card_gate": gate,
        "file_open": FILE_OPEN,
        "file_read": FILE_READ,
        "file_close": FILE_CLOSE,
        "record_sp": RECORD_SP,
        "rec_tag_lo": RECORD_TAG & 0xFFFF,
        "rec_tag_hi": (RECORD_TAG >> 16) & 0xFFFF,
        "rec_len_lines": "\n".join(_const_lines("x9", RECORD_LEN_FLAGS)),
        "subid0": _word16(RECORD_SUBID, 0),
        "subid1": _word16(RECORD_SUBID, 1),
        "subid2": _word16(RECORD_SUBID, 2),
        "subid3": _word16(RECORD_SUBID, 3),
        "name_lines": "\n".join(_name_lines(name)),
        "read_max_lo": READ_MAX & 0xFFFF,
        "read_max_hi": (READ_MAX >> 16) & 0xFFFF,
        "target": target,
        "c1_lo": MAGIC_C1 & 0xFFFF,
        "c1_hi": (MAGIC_C1 >> 16) & 0xFFFF,
        "m1_lo": MAGIC_M1 & 0xFFFF,
        "m1_hi": (MAGIC_M1 >> 16) & 0xFFFF,
        "a2_lo": MAGIC_A2 & 0xFFFF,
        "a2_hi": (MAGIC_A2 >> 16) & 0xFFFF,
        "desc_a2": DESC_A2,
        "desc_m1": DESC_M1,
        "tag_a2": TAG_A2,
        "tag_c1": TAG_C1,
        "tag_m1": TAG_M1,
        "len_max_m1": LEN_MAX_MINUS_ONE,
        "fnv_basis_lo": FNV_BASIS & 0xFFFF,
        "fnv_basis_hi": (FNV_BASIS >> 16) & 0xFFFF,
        "fnv_prime_lo": FNV_PRIME & 0xFFFF,
        "fnv_prime_hi": (FNV_PRIME >> 16) & 0xFFFF,
        "fnv_mask_lo": FNV_MASK & 0xFFFF,
        "fnv_mask_hi": (FNV_MASK >> 16) & 0xFFFF,
        "ok_lo": ST_OK & 0xFFFF,
        "ok_hi": (ST_OK >> 16) & 0xFFFF,
        "st_card_lo": ST_CARD & 0xFFFF,
        "st_card_hi": (ST_CARD >> 16) & 0xFFFF,
        "st_open_lo": ST_OPEN & 0xFFFF,
        "st_open_hi": (ST_OPEN >> 16) & 0xFFFF,
        "st_read_lo": ST_READ & 0xFFFF,
        "st_read_hi": (ST_READ >> 16) & 0xFFFF,
        "st_magic_lo": ST_MAGIC & 0xFFFF,
        "st_magic_hi": (ST_MAGIC >> 16) & 0xFFFF,
        "st_tag_lo": ST_TAG & 0xFFFF,
        "st_tag_hi": (ST_TAG >> 16) & 0xFFFF,
        "st_len_lo": ST_LEN & 0xFFFF,
        "st_len_hi": (ST_LEN >> 16) & 0xFFFF,
        "st_fnv_lo": ST_FNV & 0xFFFF,
        "st_fnv_hi": (ST_FNV >> 16) & 0xFFFF,
    }
    text = SOURCE % values
    if extra:
        text = text.rstrip("\n") + "\n" + extra.strip("\n") + "\n"
    return text


def expected_words() -> List[int]:
    """正常路径下见证区里能确定下来的三个字。

    +0x0C / +0x10 / +0x14 取决于固件与卡上文件的实际返回值，本模块无从预知，
    所以不在这里断言。

    Returns:
        [魔数, 阶段字(交接), 返回码]。
    """
    return [MAGIC, STAGE_HANDOFF, ST_OK]
