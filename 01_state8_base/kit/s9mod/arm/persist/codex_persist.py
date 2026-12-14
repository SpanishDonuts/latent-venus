# -*- coding: utf-8 -*-
"""机内持久化执行器的源码：S9PERS（在相机内部代我们写 flash 的那只手）。

**为什么必须有它。** 从主通路（串口）读 flash 会把 CDC 打掉，写 flash 更是
连门都没有——实测 eq 写 flash 窗口直接让端口掉线。而固件自己有两把钥匙::

    0x11CB45060   flash 写：x0=目标地址 x1=缓冲 x2=256 字节
    0x11CB45340   flash 读：x0=源地址   x1=缓冲 x2=256 字节

本模块就是一个「按请求干活」的执行器：宿主把一条请求放进 STATE 记录区，
模块被调用时读它、执行、把结果写回见证区。请求格式（24 字节）::

    +0x00  u32  操作    1=写扇区 2=读扇区 3=探测
    +0x04  u32  扇区号  0..6（白名单，见 core.FLASH_SECTORS）
    +0x08  u32  字节数  写/读的字节数，上限 512
    +0x0C  u32  保留
    +0x10  u64  数据指针（写：源缓冲；读：目标缓冲）

**为什么坚持白名单而不是「算一下地址合不合法」。** 七个允许改写的扇区是
取证出来的（docs/44 §2），它们落在三块 128 KB 记录的正文里，四周是原厂的
校验链。任何越界写都会把整块 FNV 打乱，而 FNV 对不上在界面上表现为「持久化
损坏」，不是「写失败」——错误被推迟到下一次开机才显现，那时候已经没人在看
串口了。所以这里宁可拒绝一切白名单外的地址。

**记录写入**（16 字，docs/44 §5）::

    [0]=0x53394E57 [1]=stepID [2]=4 [4..10]=after pins
    [11]=写 API 返回码 [13]=0x53394E45，[12]/[14]/[15] 恒 0

返回码族：0x53394E50 成功；0x53394E51 失败。请求处理完会把返回码写进
见证区 +0x0C，宿主据此判定，不靠「串口没报错」这种弱证据。
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from ... import core

__all__ = ["NAME", "VERSION", "SOURCE", "build_source", "expected_words",
           "SECTORS", "WHITELIST", "STATUS_VERIFY_FAILED", "status_codes",
           "request_layout", "OP_BLOCK_READ", "BLOCKS", "BLOCK_BYTES",
           "SEGMENT_BYTES", "ST_BAD_BLOCK", "ST_BAD_SEG", "ST_BAD_DST",
           "ST_BLOCK_VERIFY", "block_request_layout"]

NAME = "S9PERS"
VERSION = "0220"

FLASH_WRITE = 0x11CB45060
FLASH_READ = 0x11CB45340
REQUEST = 0x11E5AAA00        # 请求块就放在 STATE 记录区
WITNESS = 0x11E5AA800
SECTOR_BYTES = 512
PAGE_BYTES = 256

#: 七个可写扇区（docs/44 §2 逐条取证）。顺序即 index 0..6。
SECTORS = (0x02CC0000, 0x0308DC00, 0x03ABB200, 0x03ABB400,
           0x03ABB600, 0x03ABB800, 0x03ABBA00)

#: 白名单在机器码里的存放地址（模块自带的只读常量区）
SECTOR_TABLE = 0x11E5AA980
VERIFY_BYTES = 0x200

OP_WRITE = 1
OP_READ = 2
OP_PROBE = 3
OP_BLOCK_READ = 4
"""新增：把某个持久化块的一段按 512 字节扇区读进调用方给的 RAM 目标。

为什么单开一个操作码而不是复用 OP_READ：OP_READ 的 +0x04 是**白名单扇区地址**
（七个可写扇区之一），而读整块要的是**块索引 0..2**，两者语义不同；而且读整块
必须绕开写白名单（只读不写，但索引 0/1/2 会被白名单判成非法扇区）。操作码 4
在既有三码之后，全仓 grep 无第二处使用。
"""

#: 三块持久化块的基址，顺序即块索引 0..2（唯一真源 core.PERSISTENT_BLOCKS）。
BLOCKS = tuple(int(base) for base in core.PERSISTENT_BLOCKS)

#: 每块容量（128 KiB）。
BLOCK_BYTES = int(core.PERSISTENT_BLOCK_SIZE)

#: 读块操作的段粒度：一次请求恰好一个 512 字节扇区。
SEGMENT_BYTES = int(core.FLASH_SECTOR_BYTES)

ST_OK = 0x53394E50
ST_FAIL = 0x53394E51
ST_BAD_OP = 0x53394E52
ST_BAD_SECTOR = 0x53394E53
ST_BAD_LEN = 0x53394E54
ST_VERIFY = 0x53394E55
ST_BAD_BLOCK = 0x53394E56
"""读块：块索引不在 0..2。"""
ST_BAD_SEG = 0x53394E58
"""读块：段内偏移不是 512 对齐、长度不是 512、或偏移+长度越出该块。"""
ST_BAD_DST = 0x53394E59
"""读块：目标地址不在 RAM 窗口内或不是 4 字节对齐。"""
ST_BLOCK_VERIFY = 0x53394E5A
"""读块：读完之后回读校验不符（整扇区逐 32 字节）。"""

SOURCE = """\
; ---- 入口 ------------------------------------------------------------------
        sub     sp, sp, #0xA0
        stp     x29, x30, [sp, #0x60]
        stp     x20, x19, [sp, #0x50]
        stp     x22, x21, [sp, #0x40]
        stp     x24, x23, [sp, #0x30]
        stp     x26, x25, [sp, #0x20]
        stp     x28, x27, [sp, #0x10]
        mov     x29, sp
        mov     x19, x1             ; ctx: 请求块就在 ctx 指向的位置

; ---- 阶段守卫：只接受 9..16 -------------------------------------------------
        sub     w8, w0, #9
        cmn     w8, #7
        b.hi    __bad_phase

; ---- 取请求 ----------------------------------------------------------------
        ldr     w21, [x19]          ; 操作
        cbz     w21, __no_request
        ldr     w22, [x19, #4]      ; 扇区号
        ldr     w23, [x19, #8]      ; 字节数
        ldr     x24, [x19, #0x10]   ; 数据指针

; ---- 长度必须 1..512 -------------------------------------------------------
        sub     w8, w23, #1
        cmp     w8, #0x1ff
        b.hi    __bad_len

; ---- 读整块（操作码 4）必须在扇区白名单之前分派 ---------------------------
; 白名单只认七个可写扇区地址，块索引 0..2 会被它误判成非法扇区；读块是纯读，
; 不碰写路径，所以在这里提前岔开。
        cmp     w21, #%(op_block)#x
        b.eq    __do_block

; ---- 扇区白名单：七条逐项比较，任一命中才继续 ------------------------------
; 七个地址直接拼进指令流。模块会被搬到任意 RAM 地址（真机跑过 0x11F502600），
; 早先「从 0x11E5AA980 读常量表」的写法在真机上是空的（实测整段 0xFF），
; 白名单永远不命中 —— 写路径因此从来没有真正可达过。
%(sector_guard)s
        mov     x0, #%(st_bad_sector)#x
        b       __report

__sector_ok:
        mov     w25, w22            ; 目标扇区地址

; ---- 分派 ------------------------------------------------------------------
        cmp     w21, #%(op_write)#x
        b.eq    __do_write
        cmp     w21, #%(op_read)#x
        b.eq    __do_read
        cmp     w21, #%(op_probe)#x
        b.eq    __do_probe
        mov     x0, #%(st_bad_op)#x
        b       __report

; ---- 写：一次调用写完整段 -------------------------------------------------
; 原厂 install blob 的唯一一次 flash 写（+0x80..+0xA4）逐指令是：
;     adr x0, <源镜像> / mov w1, <目标地址> / mov w2, #0x200 / blr 0x11CB45060
; 也就是 x0 = 源、w1 = 目标、w2 = 长度，长度恒 0x200（512），从不分片。
; 注意参数顺序与读 API 相反：读是 x0 = 源 / x1 = 目标，写是 x0 = 源 / w1 = 目标。
; 写之前把源缓冲逐缓存行刷出去：主机是经串口把数据写进 RAM 的，若写 API 内部走
; DMA 或读未缓存别名，脏行会让它看到旧内容。计数器用 x9，x26 留给校验循环。
__do_write:
        ; 护栏一：只写整页。原厂 install blob 的写长度恒 0x200，从不部分写；
        ; 半页写若遇 API 内部先擦后写，会把同页前半段抹掉。
        cmp     w23, #%(sector)#x
        b.ne    __bad_len
        ; 护栏二：源指针必须在 RAM 窗口内且 4 字节对齐。写路径没有别的护栏，
        ; 一个写错的指针会把任意地址的内容烧进 flash。
        tst     x24, #3
        b.ne    __bad_dst
        ldr     x11, #%(ram_lo)#x
        cmp     x24, x11
        b.lo    __bad_dst
        ldr     x11, #%(ram_hi)#x
        add     x12, x24, x23
        cmp     x12, x11
        b.hi    __bad_dst
        mov     x9, xzr
__write_flush:
        cmp     x9, x23
        b.ge    __write_go
        add     x8, x24, x9
        dc      cvac, x8
        add     x9, x9, #0x20
        b       __write_flush
__write_go:
        dsb     sy
        mov     x0, x24             ; 源缓冲
        mov     w1, w25             ; 目标扇区地址
        mov     w2, w23             ; 一次写完 1..512
        ldr     x9, #%(flash_write)#x
        blr     x9
        cbnz    w0, __api_fail

; ---- 写完回读比一遍：flash 说成功不等于内容落对 ---------------------------
; 只比刚写下去的那 w23 字节（与读块校验同口径）；长度须是 32 的倍数。
; 32 字节暂存放在 sp+0x80，避开 sp+0x10..0x6F 的被保存寄存器；
; 计数器用 x26（x0-x18 是调用者保存，跨 blr 可能被固件函数改掉）。
__write_verify:
        mov     x26, xzr            ; 已比字节
__verify_loop:
        cmp     x26, x23
        b.ge    __write_done
        add     x0, x25, x26
        mov     w2, #0x20
        add     x1, sp, #0x80
        ldr     x9, #%(flash_read)#x
        blr     x9
        cbnz    w0, __api_fail
        add     x8, x24, x26
        ldp     x11, x12, [x8]
        ldp     x13, x14, [sp, #0x80]
        cmp     x11, x13
        b.ne    __verify_fail
        cmp     x12, x14
        b.ne    __verify_fail
        ldp     x15, x16, [x8, #0x10]
        ldp     x17, x18, [sp, #0x90]
        cmp     x15, x17
        b.ne    __verify_fail
        cmp     x16, x18
        b.ne    __verify_fail
        add     x26, x26, #0x20
        b       __verify_loop
__write_done:
        mov     x0, #%(st_ok)#x
        b       __report

; ---- 读：同样按页推进 ------------------------------------------------------
__do_read:
        mov     w26, wzr
__read_loop:
        cmp     w26, w23
        b.ge    __read_done
        mov     w27, w23
        sub     w27, w27, w26
        cmp     w27, #%(page)#x
        b.le    __read_go
        mov     w27, #%(page)#x
__read_go:
        add     x0, x25, x26
        add     x1, x24, x26
        mov     w2, w27
        ldr     x9, #%(flash_read)#x
        blr     x9
        cbnz    w0, __api_fail
        add     w26, w26, w27
        b       __read_loop
__read_done:
        mov     x0, #%(st_ok)#x
        b       __report

; ---- 探测：只回白名单与状态，不碰 flash ------------------------------------
__do_probe:
        mov     x0, #%(st_ok)#x
        b       __report

; ---- 读整块：块索引 0..2，按 512 字节扇区段读进调用方给的 RAM 目标 --------
; 请求字段：+0x00 操作码 4 / +0x04 块索引 / +0x08 字节数（恒 512）/
;           +0x0C 段内偏移（512 对齐）/ +0x10 目标指针（RAM 窗口内、4 对齐）
__do_block:
        ldr     w20, [x19, #0xc]   ; 段内偏移
        cbnz    w22, __blk_1
        ldr     x25, #%(block_a)#x
        b       __blk_have
__blk_1:
        cmp     w22, #1
        b.ne    __blk_2
        ldr     x25, #%(block_b)#x
        b       __blk_have
__blk_2:
        cmp     w22, #2
        b.ne    __bad_block
        ldr     x25, #%(block_c)#x
__blk_have:
        cmp     w23, #%(sector)#x
        b.ne    __bad_seg
        tst     w20, #0x1ff
        b.ne    __bad_seg
        add     w11, w20, w23
        ldr     x12, #%(block_bytes)#x
        cmp     w11, w12
        b.hi    __bad_seg
        tst     x24, #3
        b.ne    __bad_dst
        ldr     x11, #%(ram_lo)#x
        cmp     x24, x11
        b.lo    __bad_dst
        ldr     x11, #%(ram_hi)#x
        add     x12, x24, x23
        cmp     x12, x11
        b.hi    __bad_dst
        add     x25, x25, x20     ; 源地址 = 块基址 + 段内偏移
        mov     w26, wzr
__blk_loop:
        cmp     w26, w23
        b.ge    __blk_verify
        mov     w27, w23
        sub     w27, w27, w26
        cmp     w27, #%(page)#x
        b.le    __blk_go
        mov     w27, #%(page)#x
__blk_go:
        add     x0, x25, x26
        add     x1, x24, x26
        mov     w2, w27
        ldr     x9, #%(flash_read)#x
        blr     x9
        cbnz    w0, __api_fail
        add     w26, w26, w27
        b       __blk_loop
; 读完回读校验：整扇区逐 32 字节比一遍（暂存在 sp+0x80，计数器 x26）
__blk_verify:
        mov     x26, xzr
__blk_vloop:
        cmp     x26, x23
        b.ge    __blk_vok
        add     x0, x25, x26
        mov     w2, #0x20
        add     x1, sp, #0x80
        ldr     x9, #%(flash_read)#x
        blr     x9
        cbnz    w0, __api_fail
        add     x8, x24, x26
        ldp     x11, x12, [x8]
        ldp     x13, x14, [sp, #0x80]
        cmp     x11, x13
        b.ne    __blk_vfail
        cmp     x12, x14
        b.ne    __blk_vfail
        ldp     x15, x16, [x8, #0x10]
        ldp     x17, x18, [sp, #0x90]
        cmp     x15, x17
        b.ne    __blk_vfail
        cmp     x16, x18
        b.ne    __blk_vfail
        add     x26, x26, #0x20
        b       __blk_vloop
__blk_vok:
        mov     x0, #%(st_ok)#x
        b       __report

__bad_block:
        mov     x0, #%(st_bad_block)#x
        b       __report
__bad_seg:
        mov     x0, #%(st_bad_seg)#x
        b       __report
__bad_dst:
        mov     x0, #%(st_bad_dst)#x
        b       __report
__blk_vfail:
        mov     x0, #%(st_block_verify)#x
        b       __report

__bad_phase:
        mov     x0, #%(st_fail)#x
        b       __bail
__no_request:
        mov     x0, #%(st_ok)#x
        b       __bail
__bad_len:
        mov     x0, #%(st_bad_len)#x
        b       __report
__verify_fail:
        mov     x0, #%(st_verify)#x
        b       __report
__api_fail:
        mov     x0, #%(st_fail)#x

; ---- 回执：见证区 +0x00 操作 / +0x04 返回码 / +0x08 字节数 / +0x0C 扇区 --
__report:
        ldr     x10, #%(witness)#x
        str     w21, [x10]
        str     w0, [x10, #4]
        str     w23, [x10, #8]
        str     w25, [x10, #0xc]
        dc      cvac, x10
        dsb     sy

__bail:
        ldp     x28, x27, [sp, #0x10]
        ldp     x26, x25, [sp, #0x20]
        ldp     x24, x23, [sp, #0x30]
        ldp     x22, x21, [sp, #0x40]
        ldp     x20, x19, [sp, #0x50]
        ldp     x29, x30, [sp, #0x60]
        add     sp, sp, #0xA0
        ret
"""


def build_source(extra: str = "") -> str:
    """生成汇编源。

    Args:
        extra: 追加语句，测试用。

    Returns:
        完整汇编源。
    """
    values = {
        "request": REQUEST,
        "witness": WITNESS,
        "flash_write": FLASH_WRITE,
        "flash_read": FLASH_READ,
        "sector_table": SECTOR_TABLE,
        "sector_guard": sector_guard_lines(),
        "verify_bytes": VERIFY_BYTES, 
        "st_verify": ST_VERIFY,
        "sector_count": len(SECTORS),
        "page": PAGE_BYTES,
        "op_write": OP_WRITE,
        "op_read": OP_READ,
        "op_probe": OP_PROBE,
        "st_ok": ST_OK,
        "st_fail": ST_FAIL,
        "st_bad_op": ST_BAD_OP,
        "st_bad_sector": ST_BAD_SECTOR,
        "st_bad_len": ST_BAD_LEN,
        "op_block": OP_BLOCK_READ,
        "block_a": BLOCKS[0],
        "block_b": BLOCKS[1],
        "block_c": BLOCKS[2],
        "block_bytes": BLOCK_BYTES,
        "sector": SEGMENT_BYTES,
        "ram_lo": core.RAM_WINDOW_LO,
        "ram_hi": core.RAM_WINDOW_HI,
        "st_bad_block": ST_BAD_BLOCK,
        "st_bad_seg": ST_BAD_SEG,
        "st_bad_dst": ST_BAD_DST,
        "st_block_verify": ST_BLOCK_VERIFY,
    }
    text = SOURCE % values
    if extra:
        text = text.rstrip("\n") + "\n" + extra.strip("\n") + "\n"
    return text


def sector_guard_lines() -> str:
    """生成七条白名单比较的汇编行。

    Returns:
        汇编文本：每条扇区一行 movz（必要时加 movk）、一行 cmp、一行 b.eq。
    """
    lines = []
    for sector in SECTORS:
        lines.append("        movz    w10, #0x%X" % (sector & 0xFFFF))
        high = (sector >> 16) & 0xFFFF
        if high:
            lines.append("        movk    w10, #0x%X, lsl #16" % high)
        lines.append("        cmp     w10, w22")
        lines.append("        b.eq    __sector_ok")
    return "\n".join(lines)


def expected_word_count() -> int:
    """源码编译后至少应有的指令条数（粗粒度防删守门）。

    Returns:
        指令条数下限。
    """
    return 40


def expected_words() -> List[int]:
    """正常路径下见证区应出现的四个字（写 512 字节到扇区 2）。

    Returns:
        [操作, 返回码, 字节数, 扇区地址]。
    """
    return [OP_WRITE, ST_OK, 512, SECTORS[2]]

#: 扇区白名单（测试与宿主共用同一个真源）
WHITELIST = SECTORS

#: 校验失败的状态字（请求处理完后写进见证区 +0x04）
STATUS_VERIFY_FAILED = ST_VERIFY
STATUS_VERIFY_FAILED_WORD = ST_FAIL


def status_codes() -> Dict[str, int]:
    """返回全部状态字，供测试与宿主对表。

    Returns:
        名称到值的字典。
    """
    return {
        "OK": ST_OK,
        "FAIL": ST_FAIL,
        "BAD_OP": ST_BAD_OP,
        "BAD_SECTOR": ST_BAD_SECTOR,
        "BAD_LEN": ST_BAD_LEN,
        "VERIFY": ST_VERIFY,
        "BAD_BLOCK": ST_BAD_BLOCK,
        "BAD_SEG": ST_BAD_SEG,
        "BAD_DST": ST_BAD_DST,
        "BLOCK_VERIFY": ST_BLOCK_VERIFY,
    }


def request_layout() -> List[Tuple[int, int, str]]:
    """请求块每个字段的偏移、宽度与名字。

    返回三元组而不是字典，是与宿主侧 inmcu.Request 的 <IIQ> 编码对齐：
    前 8 字节写 stepID 与扇区，第三段 8 字节写暂存地址（这里当「源指针」用）。

    Returns:
        [(偏移, 字节数, 名字)]。
    """
    return [
        (0x00, 4, "stepID"),
        (0x04, 4, "sector"),
        (0x08, 8, "source"),
    ]

def sector_table_word() -> List[int]:
    """白名单的字序列（机器码里按 w 逐项比较的那七个值）。

    模块把它们用 movz/movk 拼进指令流（每条两行），不依赖任何外部常量表：
    真机实测 0x11E5AA980 起整段是 0xFF，模块被搬到任意 RAM 地址时从那里读表
    只会拿到 0xFFFFFFFF，白名单永远不命中。

    Returns:
        七个扇区地址。
    """
    return [sector & 0xFFFFFFFF for sector in SECTORS]


def sector_table_bytes() -> bytes:
    """白名单常量表的字节形态（小端 7 × u32）。

    Returns:
        28 字节。
    """
    return b"".join(int(word).to_bytes(4, "little")
                    for word in sector_table_word())


def block_request_layout() -> List[Tuple[int, int, str]]:
    """读块请求块（操作码 OP_BLOCK_READ）的字段表。

    与既有请求块同源：+0x00 操作码 / +0x04 索引 / +0x08 字节数 / +0x10 目标
    指针；+0x0C 原本是「保留」，读块把它用作**段内偏移**——这样一次请求就能
    表达「哪一块的哪一段」，主机可以分 256 次把 128 KiB 读全，而不必每段重写
    整个请求块语义。整块 24 字节，小端。

    Returns:
        [(偏移, 字节数, 名字)]。
    """
    return [
        (0x00, 4, "op"),
        (0x04, 4, "block"),
        (0x08, 4, "length"),
        (0x0C, 4, "offset"),
        (0x10, 8, "dest"),
    ]
