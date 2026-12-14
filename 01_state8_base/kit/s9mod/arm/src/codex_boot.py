# -*- coding: utf-8 -*-
"""机内启动模块的源码：S9AUTO 的身位（卡上第一个被加载器执行的模块）。

**这一版按原厂 res/card/S9AUTO.BIN 的调用契约逐条重写**（docs/82）。原厂 S9AUTO
的职责不是「被加载」，而是「把真正的固件体从卡上搬进 RAM 并转交」：加载器只把它
读进一个 0x800 的临时缓冲并校验 magic/tag/len/FNV，真正的二级模块要由它自己用
0x10F9597A0 打开、0x10F959C60 读块、再用 CARD_READ 把 S9QL45.BIN 拉进来调用。

本模块复刻的调用序列（与原厂逐条对应）::

    入口        单一栈帧 sub sp,sp,#0xa0 + 六个 stp，全部出口统一回 __leave
    见证区      magic / phase / ctx / 最近一次返回值（x10 形，基址放 x27）
    CARD_INIT   返回 1 才继续
    phase 2     FILE_OPEN(x0=栈上 0x28 记录副本, x1=模块内模板, w2=0x28)
                FILE_READ(w0=句柄, w1=0x50000, x2=&8 字节结构, w3=0) → w0==0 才成功
                P = 结构首 qword；x26=(P+0x113F)&~0xFFF；H=x26-0x40
                CARD_READ("A:\\S9QL45.BIN", dst=H, want=0x40000)
                块头四校验（magic / tag / 描述区全零 / length / FNV-1a32）
                调二级入口(x0=phase, x1=ctx, x2=ctx)，返回码原样传出去
                指针槽 0x11F60B908 写 0x11E5AA494（LOADER_SUB）

**八条缺陷的修法**（逐条对应 docs/72 §6.1）::

    1  失败路径不还 sp      → 单一栈帧，所有出口走 __leave，x30 永远从栈上恢复
    2  文件层用错族        → 0x10F9597A0 / 0x10F959C60 / 0x10F9598E0 / 0x10F959E00
    3  FILE_OPEN 契约      → 0x28 记录副本 + 模块内模板 + 模块内字节拷贝助手
    4  FILE_READ 契约      → 8 字节结构（先清零），w0==0 才成功，数据指针取首 qword
    5  模块基址算法        → (P+0x113F)&~0xFFF（4 KB 粒度），块头 H / tag H+0xC / length H+4
    6  33 位状态字         → 全部 32 位，落在 0x53395Bxx（全仓未用）
    7  指针槽              → 写 LOADER_SUB，不再还原 0x11C758BE0
    8  不加载二级模块      → CARD_READ 拉 S9QL45.BIN 并调用其入口

**见证区**（0x11E5AA800，16 字节，自定布局，退出条件全部可回读）::

    +0x00  魔数 0x4F545541   'AUTO' 小端
    +0x04  阶段号
    +0x08  ctx 指针低 32 位
    +0x0C  最近一次返回值（退出时是本模块的返回码）

**卡读约定**（docs/43 §3 逐指令证据）::

    x0 = 卡上文件名字符串的地址（不是栈上缓冲！）
    x1 = 目标缓冲
    w2 = 最大字节数
    返回 w0 = 实际读到的字节数，负数即错误

**adr 位移为什么要两遍求。** keystone 的单行接口不带符号表，card.assemble 只把
cbz/b/bl/b.<cond> 的标号改写成绝对目标，`adr xN, __label` 会被当成外部符号直接
汇编失败。所以本模块用 `adr xN, #<数值位移>`，位移由 build_source() 先按 0 渲染
一遍、量出 adr 指令自身偏移与两段数据的偏移，再渲染真实位移——两遍长度必须相等，
否则直接抛错，绝不让「模板落在别处」这种错悄悄上卡。
"""

from __future__ import annotations

from typing import List, Tuple

from ... import card

__all__ = ["NAME", "VERSION", "SOURCE", "build_source", "expected_words",
           "RECORD_HEX", "STAGE2_NAME_HEX"]

NAME = "S9AUTO"
VERSION = "0220"

#: 固件里的固定地址（全部来自 docs/43 与 res/card/S9AUTO.BIN 的逐指令证据）
CARD_INIT = 0x11CB2ABE0      # 卡初始化，返回 1 才算可用（三个独立调用方一致）
CARD_READ = 0x11CB246A0      # 卡读：x0=文件名 x1=缓冲 w2=最大字节
FILE_OPEN = 0x10F9597A0      # 文件打开：x0=0x28 字节记录副本 x1=模板 w2=0x28
FILE_READ = 0x10F959C60      # 读块：w0=句柄 w1=字节数 x2=&8 字节结构 w3=0，w0==0 成功
FILE_CLOSE = 0x10F9598E0     # 关闭：w0=句柄（原厂成功路径不关，保留常量不调用）
FILE_FOURTH = 0x10F959E00    # 文件层 +0x660（原厂 close 助手先调 +0x5E0 再调本族）

#: 本模块被读进 RAM 的位置（加载器把模块体放在 RAM_LOAD 并跳过来）。
#: test_tramp 用它推「开机会被清成 0xFF 的区间」，所以这个常量必须保持原值。
RAM_LOAD = 0x11E5AB000
#: 指针槽：原厂 S9AUTO 在成功路径把它写成 LOADER_SUB
POINTER = 0x11F60B908
#: 指针槽原厂值（= ENTRY）。**本模块不再写它**——还原它等于拆掉 loader 的分派指针
POINTER_STOCK = 0x11C758BE0
#: 原厂写进指针槽的值：loader 的二级分派入口
LOADER_SUB = 0x11E5AA494

WITNESS = 0x11E5AA800        # 见证区（自定布局，见模块 docstring）
CTX_COMMAND = 0x10           # ctx+0x10 是命令串指针（原厂 autorun 同款）

MAGIC_WORDS = (0x5541, 0x4F54)   # 'A','U','T','O'
CHUNK = 0x50000                  # FILE_READ 一次要的字节数（原厂同值）
STAGE2_WANT = 0x40000            # CARD_READ 申请二级模块的字节数（原厂同值）
STAGE2_BIAS = 0x113F             # 原厂基址算法里的常数
PAGE_MASK = 0xFFFFFFFFFFFFF000   # 4 KB 粒度（原厂用的是 ~0xfff，不是 1 MB）
S9A2_MAGIC = 0x32413953          # 二级模块文件头 'S9A2'
S9A2_TAG = 0x210

#: 状态字（返回码族 0x5339xxxx）。**全部 32 位**——loader 与宿主只取 w0，
#: 33 位的 0x5339552Ex 落到宿主眼里只剩 0x339552Ex。0x53395Bxx 全仓未用
#: mover / tramp 哨兵 / fread / persist / patch 各自占用的 0x5339xxxx 族一律不碰。
#: （刻意不抄它们的具体数值——别的模块的唯一性扫描连注释里的字面量都算撞车；
#: 数值层面的把关在 tests/test_arm.py::test_boot_status_words_are_32_bit。）
ST_OK = 0x53395B00
ST_CARD = 0x53395B01
ST_OPEN = 0x53395B02
ST_BAD_PHASE = 0x53395B03
ST_READ = 0x53395B04
ST_HEADER = 0x53395B05
ST_HDRLEN = 0x53395B06
ST_TAIL = 0x53395B07
ST_POINTER = 0x53395B08
ST_STAGE = 0x53395B09
ST_FNV = 0x53395B0A

#: FILE_OPEN 的 0x28 字节记录模板（逐字节取自原厂 res/card/S9AUTO.BIN body+0x7A0）：
#:   +0x00 0x53394C45 'S9LE'  +0x04 0  +0x08 0x40  +0x0C 0x50000
#:   +0x10..+0x1B 全零       +0x1C 'S9CODE11'（跨 +0x1C..+0x23）  +0x24 0
RECORD_HEX = ("454c3953000000004000000000000500"
              "000000000000000000000000"
              "5339434f4445313100000000")

#: 二级模块在卡上的文件名（原厂 body+0x7D8 的 "A:\S9QL45.BIN\0"，补齐到 16 字节）
STAGE2_NAME_HEX = "413a5c5339514c34352e42494e000000"


SOURCE = """
; ---- 入口：单一栈帧（与原厂同形），所有出口统一回 __leave -------------------
        sub     sp, sp, #0xa0
        stp     x29, x30, [sp, #0x40]
        stp     x28, x27, [sp, #0x50]
        stp     x26, x25, [sp, #0x60]
        stp     x24, x23, [sp, #0x70]
        stp     x22, x21, [sp, #0x80]
        stp     x20, x19, [sp, #0x90]
        mov     x29, sp
        mov     x19, x1              ; ctx
        mov     w20, w0              ; phase
        ldr     x27, #%(witness)#x   ; 见证区基址放 callee-saved，跨调用不丢
        mov     w21, #%(st_ok)#x     ; 返回值寄存器：默认成功

; ---- 见证区：magic / phase / ctx / 最近返回值 ------------------------------
        mov     x10, x27
        mov     w11, #%(magic0)#x
        movk    w11, #%(magic1)#x, lsl #16
        str     w11, [x10]
        str     w20, [x10, #4]
        mov     w9, wzr
        str     w9, [x10, #0xc]
        cbz     x19, __leave
        str     w19, [x10, #8]

; ---- 卡初始化：返回 1 才算可用 ---------------------------------------------
        ldr     x12, #%(card_init)#x
        blr     x12
        mov     x10, x27
        str     w0, [x10, #0xc]
        cmp     w0, #1
        b.ne    __card_fail

; ---- 只有 phase 2 才搬二级模块 ----------------------------------------------
        cmp     w20, #2
        b.ne    __leave

; ---- FILE_OPEN：x0=栈上 0x28 记录副本 x1=模块内模板 w2=0x28 -----------------
        adr     x1, #%(template_disp)#x
        add     x0, sp, #0x18
        mov     w2, #0x28
        bl      __copy
        ldr     x9, #%(file_open)#x
        blr     x9
        mov     x10, x27
        str     w0, [x10, #0xc]
        cmp     w0, #1
        b.lt    __open_fail
        mov     w21, w0              ; 句柄

; ---- FILE_READ：w0=句柄 w1=0x50000 x2=&8 字节结构 w3=0；w0==0 才成功 --------
        str     xzr, [sp, #0x10]
        add     x2, sp, #0x10
        mov     w0, w21
        mov     w1, #%(chunk)#x
        mov     w3, wzr
        ldr     x9, #%(file_read)#x
        blr     x9
        cbnz    w0, __read_fail
        ldr     x24, [sp, #0x10]     ; P：数据指针取结构首 qword
        cbz     x24, __read_fail

; ---- 模块基址：x24=(P+0x113F)&~0xfff（4 KB 粒度），H=x23=x24-0x40 ----------
        mov     w9, #%(stage2_bias)#x
        add     x24, x24, x9
        and     x24, x24, #%(page_mask)#x
        sub     x23, x24, #0x40      ; H：二级模块文件起点

; ---- CARD_READ：把 S9QL45.BIN 拉进 H ----------------------------------------
        adr     x0, #%(name_disp)#x
        mov     x1, x23
        mov     w2, #%(stage2_want)#x
        ldr     x9, #%(card_read)#x
        blr     x9
        mov     w22, w0
        mov     x10, x27
        str     w0, [x10, #0xc]
        cmp     w22, #0x40
        b.lt    __stage_fail

; ---- 块头校验：magic 在 H、tag 在 H+0xC、length 在 H+4 ----------------------
        ldr     w9, [x23]
        mov     w11, #0x3953
        movk    w11, #0x3241, lsl #16
        cmp     w9, w11
        b.ne    __header_fail
        ldr     w9, [x23, #0xc]
        cmp     w9, #%(s9a2_tag)#x
        b.ne    __header_fail

; ---- 描述区 [H+0x10, H+0x40) 必须全零 --------------------------------------
        add     x9, x23, #0x10
__zero_loop:
        cmp     x9, x24
        b.hs    __zero_ok
        ldr     w11, [x9]
        cbnz    w11, __header_fail
        add     x9, x9, #4
        b       __zero_loop
__zero_ok:

; ---- length：4 字节对齐、(len-1)>>12<=0x3E、卡读返回值 == length+0x40 -------
        ldr     w9, [x23, #4]
        sub     w11, w9, #1
        lsr     w11, w11, #0xc
        cmp     w11, #0x3e
        b.hi    __len_fail
        and     w11, w9, #3
        cbnz    w11, __len_fail
        add     w11, w9, #0x40
        cmp     w22, w11
        b.ne    __len_fail

; ---- FNV-1a32 覆盖 [H+0x40, +length)，与 [H+8] 比 ---------------------------
        mov     w9, #0x9dc5
        movk    w9, #0x811c, lsl #16
        mov     w11, #0x193
        movk    w11, #0x100, lsl #16
        ldr     w12, [x23, #4]
        add     x25, x23, #0x40
__fnv_loop:
        cbz     w12, __fnv_done
        ldrb    w13, [x25], #1
        sub     w12, w12, #1
        eor     w9, w9, w13
        mul     w9, w9, w11
        b       __fnv_loop
__fnv_done:
        ldr     w13, [x23, #8]
        cmp     w9, w13
        b.ne    __fnv_fail

; ---- 调二级模块入口：x0=phase x1=ctx x2=ctx（原厂 0x11F20064C 的语义）------
        dc      cvau, x24
        dsb     sy
        ic      ivau, x24
        dsb     sy
        isb
        mov     w8, #1
        str     w8, [x19, #0x24]
        mov     w0, w20
        mov     x1, x19
        mov     x2, x19
        blr     x24
        mov     w22, w0
        mov     w8, #2
        stp     w8, w0, [x19, #0x24]

; ---- 指针槽写 LOADER_SUB（缺陷 7：不再还原 POINTER_STOCK）------------------
        ldr     x9, #%(pointer)#x
        ldr     x10, #%(loader_sub)#x
        str     x10, [x9]
        dc      cvac, x9
        dsb     sy
        mov     w21, w22             ; 二级模块的返回码原样传出去
        b       __leave

; ---- 失败出口：统一设状态字后回 __leave（sp 与 x30 永远由 __leave 恢复）----
__card_fail:
        mov     w21, #%(st_card)#x
        b       __leave
__open_fail:
        mov     w21, #%(st_open)#x
        b       __leave
__read_fail:
        mov     w21, #%(st_read)#x
        b       __leave
__header_fail:
        mov     w21, #%(st_header)#x
        b       __leave
__len_fail:
        mov     w21, #%(st_hdrlen)#x
        b       __leave
__fnv_fail:
        mov     w21, #%(st_fnv)#x
        b       __leave
__stage_fail:
        mov     w21, #%(st_stage)#x
        b       __leave

; ---- 字节拷贝助手：x0=目标 x1=源 x2=长度（与原厂 0x11F20062C 逐条同形）-----
__copy:
        mov     x8, xzr
__copy_loop:
        cmp     x2, x8
        b.eq    __copy_done
        ldrb    w9, [x1, x8]
        strb    w9, [x0, x8]
        add     x8, x8, #1
        b       __copy_loop
__copy_done:
        ret

; ---- 统一出口：写回返回值，恢复现场，ret -----------------------------------
__leave:
        mov     w0, w21
        mov     x10, x27
        str     w0, [x10, #0xc]
        dc      cvac, x10
        dsb     sy
        ldp     x20, x19, [sp, #0x90]
        ldp     x22, x21, [sp, #0x80]
        ldp     x24, x23, [sp, #0x70]
        ldp     x26, x25, [sp, #0x60]
        ldp     x28, x27, [sp, #0x50]
        ldp     x29, x30, [sp, #0x40]
        add     sp, sp, #0xa0
        ret

; ---- 模块内数据：FILE_OPEN 的 0x28 记录模板（逐字节取自原厂 body+0x7A0）-----
__template:
%(record_words)s
; ---- 模块内数据：二级模块文件名 "A:\\S9QL45.BIN\\0" ------------------------
__name:
%(name_words)s
"""


def _words(blob: bytes, per_line: int = 2) -> str:
    """把一段字节渲染成 .word 行。

    Args:
        blob: 字节串，长度必须是 4 的倍数。
        per_line: 每行几个字。

    Returns:
        可交给 card.assemble 的 .word 文本。
    """
    if len(blob) % 4:
        raise ValueError("数据段长度必须是 4 的倍数，实际 %d" % len(blob))
    values = [int.from_bytes(blob[index:index + 4], "little")
              for index in range(0, len(blob), 4)]
    lines = []
    for start in range(0, len(values), per_line):
        chunk = values[start:start + per_line]
        lines.append("        .word   " + ", ".join("0x%08x" % item
                                                   for item in chunk))
    return "\n".join(lines)


def _render(template_disp: int, name_disp: int) -> str:
    """按给定 adr 位移渲染源码。

    Args:
        template_disp: 模板 adr 指令到模板数据的位移。
        name_disp: 文件名 adr 指令到文件名数据的位移。

    Returns:
        完整汇编源。
    """
    values = {
        "witness": WITNESS,
        "magic0": MAGIC_WORDS[0],
        "magic1": MAGIC_WORDS[1],
        "card_init": CARD_INIT,
        "card_read": CARD_READ,
        "file_open": FILE_OPEN,
        "file_read": FILE_READ,
        "chunk": CHUNK,
        "stage2_want": STAGE2_WANT,
        "stage2_bias": STAGE2_BIAS,
        "page_mask": PAGE_MASK,
        "s9a2_tag": S9A2_TAG,
        "pointer": POINTER,
        "loader_sub": LOADER_SUB,
        "st_ok": ST_OK,
        "st_card": ST_CARD,
        "st_open": ST_OPEN,
        "st_read": ST_READ,
        "st_header": ST_HEADER,
        "st_hdrlen": ST_HDRLEN,
        "st_fnv": ST_FNV,
        "st_stage": ST_STAGE,
        "template_disp": template_disp,
        "name_disp": name_disp,
        "record_words": _words(bytes.fromhex(RECORD_HEX)),
        "name_words": _words(bytes.fromhex(STAGE2_NAME_HEX)),
    }
    return SOURCE % values


def _layout() -> Tuple[int, int]:
    """量出两条 adr 指令到两段数据的位移。

    adr 的编码长度与位移无关，所以先按位移 0 渲染一遍、量出 adr 指令自身的偏移
    和数据段的偏移，再算出真实位移。两遍长度必须相等，否则直接抛错。

    Returns:
        (模板位移, 文件名位移)。
    """
    body = card.assemble(_render(0, 0))
    record = bytes.fromhex(RECORD_HEX)
    name = bytes.fromhex(STAGE2_NAME_HEX)
    name_off = len(body) - len(name)
    record_off = name_off - len(record)
    adrs = {}
    for row in card.disassemble(body):
        if row["mnemonic"] != "adr":
            continue
        # 数据段是线性反汇编的，模板/文件名里的字节偶尔会被解成一条像模像样的
        # 指令（实测文件名第二字被解成 cbz）。只认代码段里的 adr。
        if int(row["address"], 16) >= record_off:
            continue
        register = row["op_str"].split(",", 1)[0].strip().lower()
        adrs[register] = int(row["address"], 16)
    if "x1" not in adrs or "x0" not in adrs:
        raise card.CardError("没量到两条 adr 指令：%r" % (sorted(adrs),))
    return record_off - adrs["x1"], name_off - adrs["x0"]


def data_offset() -> int:
    """模块内数据段的起始偏移（FILE_OPEN 记录模板的起点）。

    线性反汇编会把数据段里的字节解成指令，所以测试要按这个偏移把代码段和数据段
    切开（否则数据里解出来的假分支会冒充落点）。

    Returns:
        数据段第一个字节在代码体里的偏移。
    """
    body = card.assemble(_render(0, 0))
    return (len(body) - len(bytes.fromhex(STAGE2_NAME_HEX))
            - len(bytes.fromhex(RECORD_HEX)))


def build_source(extra: str = "") -> str:
    """生成汇编源（占位符换成真实地址，adr 位移两遍求）。

    Args:
        extra: 追加在末尾的额外语句，测试用（落在数据段之后，不会被执行）。

    Returns:
        完整汇编源。

    Raises:
        card.CardError: 两遍汇编长度不一致，或模板没落在量出来的偏移上。
    """
    template_disp, name_disp = _layout()
    text = _render(template_disp, name_disp)
    body = card.assemble(text)
    if len(body) != len(card.assemble(_render(0, 0))):
        raise card.CardError("adr 位移两遍汇编长度不一致")
    record = bytes.fromhex(RECORD_HEX)
    name = bytes.fromhex(STAGE2_NAME_HEX)
    if body[len(body) - len(name) - len(record):
            len(body) - len(name)] != record:
        raise card.CardError("FILE_OPEN 记录模板没落在量出来的偏移上")
    if body[len(body) - len(name):] != name:
        raise card.CardError("二级模块文件名没落在量出来的偏移上")
    if extra:
        text = text.rstrip("\n") + "\n" + extra.strip("\n") + "\n"
    return text


def expected_words() -> List[int]:
    """见证区在正常路径下应出现的四个字。

    Returns:
        [魔数, 阶段号, ctx 的低 32 位, 退出时的返回值]。第三个字是 `str w19` 存
        下去的低 32 位：ctx = 0x11E5AA790 是 33 位地址，落进见证区的只有
        0x1E5AA790。退出时的返回值是二级模块的返回码：彩排里我们的 S9QL45 因
        ctx[0] 是 "s9_boot" 返回 -0x73B（0xFFFFF8C5）。
    """
    return [0x4F545541, 2, 0x1E5AA790, 0xFFFFF8C5]
