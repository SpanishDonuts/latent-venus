# -*- coding: utf-8 -*-
"""core —— 单一常量源与全局不变量。

本模块是本项目所有地址、区间、指纹的**唯一**定义处。任何其它模块都不许自带
常量副本；需要新常量时先在这里加，再从别处引用。

三条不变量：

1. EEPROM 禁区 0x10F810000..0x10F9163FF 为闭区间，**任何**写入（含 1 字节）
   都被拒绝。禁区判定同时覆盖三种越界形态：起点在内、终点在内、区间跨越。
2. 所有 RAM 写入必须 8 字节对齐，且完整落在 RAM_WINDOW 内。
3. 固件指纹必须先校验再写入。指纹不符时 assert_firmware 抛错，调用方不得
   吞掉该异常。

字节序固定小端（ARM64）。控制台打印的 qword 按**数值**给出，读回时要按数值
重新打包成小端字节。
"""
from __future__ import annotations

import hashlib
import os
import struct
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

__all__ = [
    "MODEL",
    "FIRMWARE",
    "Partition",
    "PARTITIONS",
    "FIRMWARE_FINGERPRINTS",
    "EEPROM_FORBIDDEN_LO",
    "EEPROM_FORBIDDEN_HI",
    "EEPROM_FORBIDDEN_SIZE",
    "RAM_WINDOW_LO",
    "RAM_WINDOW_HI",
    "PERSISTENT_BLOCK_SIZE",
    "PERSIST_BLOCK_PROGRAM",
    "PERSIST_BLOCK_SECONDARY",
    "PERSIST_BLOCK_AUX",
    "PERSISTENT_BLOCKS",
    "HookChain",
    "HOOK_CHAIN",
    "BL_HOOK_TO_WRAPPER",
    "FlashSector",
    "FlashStep",
    "FLASH_SECTORS",
    "FLASH_STEPS",
    "LAYOUT_FAMILIES",
    "FLASH_SECTOR_BYTES",
    "FLASH_PAGE_BYTES",
    "FNV_OFFSET_BASIS",
    "FNV_PRIME",
    "FNV_EMPTY_SECTOR",
    "FNV_EMPTY_BLOCK",
    "RECORD_MAGIC_WRITE",
    "RECORD_MAGIC_END",
    "RECORD_MAGIC_OK",
    "RECORD_MAGIC_FAIL",
    "RECORD_WORDS",
    "RECORD_STATE_BASE",
    "BLOCK_RECORD_MAGIC",
    "BLOCK_RECORD_TAIL",
    "BLOCK_RECORD_OK",
    "BLOCK_RECORD_BUSY",
    "FLASH_WRITE_API",
    "FLASH_READ_API",
    "SECTOR_WHITELIST",
    "fnv1a32",
    "sector_of",
    "assert_sector_allowed",
    "FirmwareApi",
    "FIRMWARE_API",
    "CARD_INIT",
    "CARD_READ",
    "FLASH_WRITE",
    "FLASH_READ",
    "PatchError",
    "ForbiddenAddressError",
    "AlignmentError",
    "RangeError",
    "FirmwareMismatchError",
    "is_eeprom_forbidden",
    "overlaps_eeprom",
    "assert_writable",
    "assert_readable",
    "assert_aligned",
    "qwords",
    "iter_qwords",
    "md5_file",
    "fw_fingerprint",
    "fingerprint_partition",
    "assert_firmware",
    "classify_partition_path",
    "addr_name",
]

MODEL = "DC-S9"
"""目标机型。"""

FIRMWARE = "0210"
"""目标固件版本字符串；version 命令回显里必须同时出现 MODEL 与该串。"""


@dataclass(frozen=True)
class Partition:
    """一个固件分区映像的描述。

    Attributes:
        key: 短名（p05 / p06 / p09）。
        filename: 解包后的映像文件名；指纹校验时按文件名匹配。
        base_va: 该映像在相机地址空间里的基址。
        size_bytes: 映像字节数。
        md5: 该映像「已知良好」版本的 MD5（小写十六进制）。
        role: 中性角色描述，仅用于报告。
    """

    key: str
    filename: str
    base_va: int
    size_bytes: int
    md5: str
    role: str

    @property
    def end_va(self) -> int:
        """最后一个有效字节之后的地址（半开区间右端）。"""
        return self.base_va + self.size_bytes

    def contains(self, address: int) -> bool:
        """地址是否落在这个映像的 VA 区间里（半开）。

        Args:
            address: 待判定地址。

        Returns:
            落在区间内返回 True。
        """
        return self.base_va <= address < self.end_va


PARTITIONS: Dict[str, Partition] = {
    "p05": Partition(
        key="p05",
        filename="分区05_主程序_program.bin",
        base_va=0x10F926000,
        size_bytes=46923776,
        md5="a0f7e22fea6e7ac7aa0fd3cc191fb712",
        role="main program image",
    ),
    "p06": Partition(
        key="p06",
        filename="分区06_压缩主程序LZ4解压_compress_pr_unpacked.bin",
        base_va=0x11C336000,
        size_bytes=36127440,
        md5="048533a331de577fac2bbc2210198a17",
        role="decompressed program image",
    ),
    "p09": Partition(
        key="p09",
        filename="分区09_启动后3副本_postboot3_r.bin",
        base_va=0x11ECF6000,
        size_bytes=8257536,
        md5="2a328565b8102ccfefa020e430c4c928",
        role="post-boot replica image",
    ),
}

FIRMWARE_FINGERPRINTS: Dict[str, str] = {k: v.md5 for k, v in PARTITIONS.items()}
"""分区短名到 md5 的映射，供指纹表与测试直接引用。"""

EEPROM_FORBIDDEN_LO = 0x10F810000
"""EEPROM 禁区下界（闭区间）。"""

EEPROM_FORBIDDEN_HI = 0x10F9163FF
"""EEPROM 禁区上界（闭区间）。"""

EEPROM_FORBIDDEN_SIZE = EEPROM_FORBIDDEN_HI - EEPROM_FORBIDDEN_LO + 1

RAM_WINDOW_LO = 0x10F926000
"""RAM 可写窗口下界，等于 p05 基址（含）。低于此地址的写一律拒绝。"""

RAM_WINDOW_HI = 0x120000000
"""RAM 可写窗口上界（不含）。"""

PERSISTENT_BLOCK_SIZE = 0x20000
"""每个持久化块的容量：128 KiB。"""

PERSIST_BLOCK_PROGRAM = 0x2CC0000
"""块 A：主程序容器头所在块。u32@0 = 输出长度，u32@4 = 声明长度。"""

PERSIST_BLOCK_SECONDARY = 0x3080000
"""块 B：二级容器与启动调用目标所在块。"""

PERSIST_BLOCK_AUX = 0x3AA0000
"""块 C：辅助槽位所在块。"""

PERSISTENT_BLOCKS: Tuple[int, ...] = (
    PERSIST_BLOCK_PROGRAM,
    PERSIST_BLOCK_SECONDARY,
    PERSIST_BLOCK_AUX,
)
"""三块基址，顺序即正向读写顺序；写盘回滚按逆序执行。"""


@dataclass(frozen=True)
class HookChain:
    """诊断分派钩链的固定落点。

    调用关系：HOOK 处的 4 字节分支序列跳到 WRAPPER；WRAPPER 初始化 STATE 记录后
    跳到 LOADER；LOADER 完成后取 POINTER 槽里的目标作为返回地址跳过去。ENTRY 是
    分派器默认目标，WITNESS 是执行见证。

    Attributes:
        hook: 启动钩子所在 qword 的地址（写入 4 字节分支 + 4 字节原始指令）。
        wrapper: 包装器入口。
        loader: 载入器入口。
        state: 64 字节执行记录。
        witness: 执行见证块。
        pointer: 分派指针槽（8 字节，指向当前分派目标）。
        entry: 分派器默认入口。
    """

    hook: int
    wrapper: int
    loader: int
    state: int
    witness: int
    pointer: int
    entry: int

    def as_dict(self) -> Dict[str, int]:
        """按字段名导出地址字典，供日志与报告使用。"""
        return {
            "hook": self.hook,
            "wrapper": self.wrapper,
            "loader": self.loader,
            "state": self.state,
            "witness": self.witness,
            "pointer": self.pointer,
            "entry": self.entry,
        }


BL_HOOK_TO_WRAPPER = bytes.fromhex("0f316d94")
"""HOOK 处指向 WRAPPER 的 AArch64 bl 立即数字节（已静态验证）。"""

HOOK_ORIGINAL_BYTES = bytes.fromhex("d3e9ff97b6320394")
"""HOOK 处 8 字节的原厂内容（bl 之前那一半 + 原分派分支），还原时写回它。"""

HOOK_CHAIN = HookChain(
    hook=0x11CA5E4C4,
    wrapper=0x11E5AA900,
    loader=0x11E5AA400,
    state=0x11E5AAA00,
    witness=0x11E5AA800,
    pointer=0x11F60B908,
    entry=0x11C758BE0,
)
"""钩链唯一实例；需要地址时从这里取，不要另写字面量。"""

POINTER_STOCK_BYTES = bytes.fromhex("e08b751c01000000")
"""分派指针槽的原厂 8 字节：0x11C758BE0，即 ENTRY。

开关机一轮后实测仍是这个值（docs/54）。改它之前必须先把它记进回滚块，
因为它在重启后存活——改错了同样存活。
"""

POINTER_STOCK_WORD = 0x11C758BE0
"""分派指针槽原厂值的整字形态，供比较与断言使用。"""

POINTER_SLOT_BYTES = 8

ENTRY_STOCK_BYTES = bytes.fromhex("fe0f1ff800000090")
"""入口 0x11C758BE0 的前 8 字节（stp x29,x30 加 nop），真机开机后实测。"""

"""分派指针槽的宽度；写多写少都会把相邻数据弄坏。"""


@dataclass(frozen=True)
class FirmwareApi:
    """一条固件函数入口的描述。

    Attributes:
        name: 短名。
        address: 函数入口 VA。
        signature: 参数形状（中性描述，非 C 头文件）。
        note: 语义备注与调用约束。
    """

    name: str
    address: int
    signature: str
    note: str


CARD_INIT = 0x11CB2ABE0
CARD_READ = 0x11CB246A0
FLASH_WRITE = 0x11CB45060
FLASH_READ = 0x11CB45340

FIRMWARE_API: Dict[str, FirmwareApi] = {
    "card_init": FirmwareApi(
        name="card_init",
        address=CARD_INIT,
        signature="card_init()",
        note="卡与存储子系统初始化；载波程序运行前先调一次。",
    ),
    "card_read": FirmwareApi(
        name="card_read",
        address=CARD_READ,
        signature="card_read(path, buf, len)",
        note="按路径读卡上文件；启动脚本读取 S9AUTO.TXT 走这条。",
    ),
    "flash_write": FirmwareApi(
        name="flash_write",
        address=FLASH_WRITE,
        signature="flash_write(src, offset, len)",
        note="存储层按扇区写；offset 以字节计，len 必须是 0x200 的整数倍。",
    ),
    "flash_read": FirmwareApi(
        name="flash_read",
        address=FLASH_READ,
        signature="flash_read(offset, buf, len)",
        note="存储层按扇区读；调用方负责先保证目标缓冲区在 RAM 窗口内。",
    ),
}


class PatchError(Exception):
    """本模块所有错误的基类，便于调用方一次性捕获。"""


class ForbiddenAddressError(PatchError):
    """目标区间与 EEPROM 禁区相交。"""


class AlignmentError(PatchError):
    """地址或长度不满足 8 字节对齐。"""


class RangeError(PatchError):
    """目标区间越出 RAM 可写窗口。"""


class FirmwareMismatchError(PatchError):
    """固件指纹与已知良好版本不符。"""



# ---------------------------------------------------------------------------
# 机内 flash 布局（取自本机取证：tools/blob_audit.py 的逐指令审计结果）
# ---------------------------------------------------------------------------

FLASH_SECTOR_BYTES = 512
"""机内持久区扇区大小。写 API 的传输长度恒为 0x200。"""

FLASH_PAGE_BYTES = 256
"""flash 页大小。注意与扇区区分：页 256 B，扇区 512 B，一个扇区跨两页。"""

PERSIST_BLOCK_BYTES = PERSISTENT_BLOCK_SIZE

FLASH_READ_CHUNK = 16
"""串口一次 dq 能取回的字节数（定长 16 字节应答）。

整块 128 KiB 必须按这个粒度拼；512 的扇区长度只有机内通路（模块自己在板上
循环）能兑现，主机侧发 dq 求 512 字节会被判 invalidate。
"""
"""块总字节数别名，读代码时更直白。"""

FLASH_SECTORS: Tuple["FlashSector", ...]
"""7 个被改写的扇区，按写入顺序排列。"""

# 扇区地址表：块基址 + 块内偏移，二者都取自取证结果。
# blk1 的扇区在 0x308DC00 而不是块基址 0x3080000，差 0xDC00（55 页）；
# 混用会让 pin 比对整体错位，是最容易造成假失败的一处。
_FLASH_SECTOR_ROWS = (
    (0, 0x02CC0000, 0),   # blk0 块首
    (1, 0x0308DC00, 1),   # blk1 +0xDC00
    (2, 0x03ABB200, 2),   # blk2 +0x1B200
    (3, 0x03ABB400, 2),
    (4, 0x03ABB600, 2),
    (5, 0x03ABB800, 2),
    (6, 0x03ABBA00, 2),
)

# 每步的参数：stepID、目标扇区、源 blob 内偏移、写入长度、布局族。
# 布局族的差别只在 adr 立即数上（before/mirror/after/sector 四个表基址），
# 因此族名同时决定「从哪读 before、从哪读 after」。
_STEP_ROWS = (
    # kind, number, stepID, sector_index, src_offset, bytes, layout
    ("install", 1, 0x100, 2, 0x280, 1152, "A"),
    ("install", 2, 0x101, 3, 0x248, 1152, "B"),
    ("install", 3, 0x102, 4, 0x248, 1152, "B"),
    ("install", 4, 0x103, 5, 0x248, 1152, "B"),
    ("install", 5, 0x104, 6, 0x248, 1152, "B"),
    ("install", 6, 0x105, 0, 0x278, 1144, "C"),
    ("install", 7, 0x106, 1, 0x248, 1152, "B"),
    ("update", 1, 0x300, 3, 0x248, 1152, "B"),
    ("revert", 1, 0x400, 3, 0x248, 1152, "B"),
    ("restore", 1, 0x200, 1, 0x248, 1152, "B"),
    ("restore", 2, 0x201, 0, 0x278, 1144, "C"),
    ("restore", 3, 0x202, 6, 0x248, 1152, "B"),
    ("restore", 4, 0x203, 5, 0x248, 1152, "B"),
    ("restore", 5, 0x204, 4, 0x248, 1152, "B"),
    ("restore", 6, 0x205, 3, 0x248, 1152, "B"),
    ("restore", 7, 0x206, 2, 0x248, 1152, "B"),
)

# 布局族名 -> 源 blob 内的四个表偏移（before / mirror / after / sector）。
LAYOUT_FAMILIES: Dict[str, Dict[str, int]] = {
    "A": {"before": 0x228, "mirror": 0x280, "after": 0x260, "sector": 0x244},
    "B": {"before": 0x228, "mirror": 0x248, "after": 0x464, "sector": 0x448},
    "C": {"before": 0x220, "mirror": 0x278, "after": 0x258, "sector": 0x23C},
}
"""三种布局族的表偏移（源 blob 内字节位置）。

族名差异完全由 aarch64 的 adr 立即数决定，与写入目标无关；同一族里的所有
步骤用同一组偏移去取 before / mirror / after / sector 四张表。
目录里的取证值即上表的十进制形式：A 552/640/608/580、B 552/584/1124/1096、
C 544/632/600/572。
"""

LAYOUT_FAMILY_BY_KIND: Dict[str, str] = {
    "install-1": "A",
    "install-6": "C",
    "restore-2": "C",
}
"""例外表：不遵 B 族的三个步骤。其余 13 个步骤一律用 B 族。"""

FNV_OFFSET_BASIS = 0x811C9DC5
"""FNV-1a 32 位偏移基。"""

FNV_PRIME = 0x01000193
"""FNV-1a 32 位乘数。"""

FNV_EMPTY_SECTOR = 0x1DFDF7C5
"""整扇区全 0xFF 时的 FNV-1a 值。与「空块」不同，别看混。"""

FNV_EMPTY_BLOCK = 0xBA769DC5
"""整块全 0xFF（131072 字节）时的 FNV-1a 值。"""

RECORD_MAGIC_WRITE = 0x53394E57
"""步骤记录写侧首字（S9NW）。"""

RECORD_MAGIC_END = 0x53394E45
"""步骤记录尾针（S9NE）。写在 word 13，不是 word 11。"""

RECORD_MAGIC_OK = 0x53394E50
"""步骤记录的成功返回码。严格相等比对，不接受其它值。"""

RECORD_MAGIC_FAIL = 0x53394E51
"""步骤记录失败返回码（成功码 +1）。"""

RECORD_WORDS = 16
"""步骤记录的长度，单位 qword。主机在 ramChecks 之后用 dq 一次读回。"""

RECORD_STATE_BASE = 0x11E5AAA00
"""写入侧步骤记录所用的 STATE 区基址。"""

BLOCK_RECORD_MAGIC = 0x53394256
"""块记录首字。"""

BLOCK_RECORD_TAIL = 0x53394245
"""块记录尾针，位于 record[5]。"""

BLOCK_RECORD_OK = 0x53394210
"""块记录的通过返回码。"""

BLOCK_RECORD_BUSY = -93
"""块记录「正在使用」的返回码；survey 时与 BLOCK_RECORD_OK 同等接受。"""

FLASH_WRITE_API = 0x11CB45060
"""flash 写 API。所有步骤的 blr 目标恒为此地址，长度恒为 0x200。"""

FLASH_READ_API = 0x11CB45340
"""flash 读 API。"""

SECTOR_WHITELIST = frozenset(row[1] for row in _FLASH_SECTOR_ROWS)
"""允许被写入的扇区地址全集。七个之外一律拒绝。"""


@dataclass(frozen=True)
class FlashSector:
    """一个会被改写的 flash 扇区。

    Attributes:
        index: 扇区序号 0..6，写入顺序即此顺序。
        address: 绝对地址。
        block: 所属块序号 0..2。
        offset_in_block: 块内字节偏移。
    """

    index: int
    address: int
    block: int
    offset_in_block: int

    @property
    def page(self) -> int:
        """块内 256 字节页号；相机 flash 页为 256 B，扇区为 512 B。"""
        return self.offset_in_block // FLASH_PAGE_BYTES

    def as_dict(self) -> Dict[str, object]:
        """导出成字典。"""
        return {
            "index": self.index,
            "address": "0x%X" % self.address,
            "block": self.block,
            "offset_in_block": "0x%X" % self.offset_in_block,
            "page": self.page,
        }


@dataclass(frozen=True)
class FlashStep:
    """一次扇区写入的完整参数。

    Attributes:
        kind: install / update / revert / restore。
        number: 同类步骤里的序号。
        step_id: 记录里写的 stepID。
        sector_index: 目标扇区序号。
        src_offset: 帮助模块 blob 内该步骤数据的起始偏移。
        bytes: 该步骤携带的字节数。
        layout: 布局族名 A/B/C。
    """

    kind: str
    number: int
    step_id: int
    sector_index: int
    src_offset: int
    bytes: int
    layout: str

    @property
    def address(self) -> int:
        """目标扇区的绝对地址。"""
        return FLASH_SECTORS[self.sector_index].address

    @property
    def sector(self) -> FlashSector:
        """目标扇区对象。"""
        return FLASH_SECTORS[self.sector_index]

    def as_dict(self) -> Dict[str, object]:
        """导出成字典。"""
        return {
            "kind": self.kind,
            "number": self.number,
            "step_id": "0x%X" % self.step_id,
            "sector_index": self.sector_index,
            "address": "0x%X" % self.address,
            "src_offset": "0x%X" % self.src_offset,
            "bytes": self.bytes,
            "layout": self.layout,
        }


FLASH_SECTORS = tuple(
    FlashSector(index=index, address=address, block=block,
                offset_in_block=address - PERSISTENT_BLOCKS[block])
    for index, address, block in _FLASH_SECTOR_ROWS
)
FLASH_STEPS = tuple(
    FlashStep(kind=kind, number=number, step_id=step_id,
              sector_index=sector_index, src_offset=src_offset,
              bytes=count, layout=layout)
    for kind, number, step_id, sector_index, src_offset, count, layout
    in _STEP_ROWS
)



def fnv1a32(data: bytes) -> int:
    """计算 FNV-1a 32 位摘要。

    相机用的是最朴素的一版：逐字节先异或后相乘，无末尾混合。空扇区与空块的
    常量都能用这个实现复现出来，因此它是校验的唯一依据。

    Args:
        data: 待计算字节。

    Returns:
        32 位无符号整数。
    """
    value = FNV_OFFSET_BASIS
    for byte in data:
        value ^= byte
        value = (value * FNV_PRIME) & 0xFFFFFFFF
    return value


def sector_of(address: int) -> Optional[FlashSector]:
    """按地址查扇区。

    Args:
        address: 绝对地址。

    Returns:
        命中的扇区，或 None。
    """
    for sector in FLASH_SECTORS:
        if sector.address == address:
            return sector
    return None


def assert_sector_allowed(address: int) -> FlashSector:
    """写入前的白名单门禁：只许动七个扇区。

    越界写入会直接毁掉原厂数据，而七个之外从未在取证里被写过，没有证据支持。

    Args:
        address: 目标地址。

    Returns:
        命中的扇区。

    Raises:
        RangeError: 地址不在白名单内。
    """
    sector = sector_of(address)
    if sector is None:
        raise RangeError(
            "0x%X 不在可写扇区白名单内（允许：%s）"
            % (address, ", ".join("0x%X" % item.address for item in FLASH_SECTORS)))
    return sector

def is_eeprom_forbidden(addr: int, length: int = 1) -> bool:
    """判定 [addr, addr+length) 是否触碰 EEPROM 禁区。

    Args:
        addr: 起始地址（字节）。
        length: 长度（字节），必须为正；默认 1，即单字节判定。

    Returns:
        True 表示该区间与闭区间禁区 0x10F810000..0x10F9163FF 有交集。

    Raises:
        ValueError: length 非正，或 addr 为负。

    Note:
        终点用 addr + length - 1 计算（闭区间语义），所以恰好写到禁区最后一字节
        算命中，从 0x10F916400 开始写不算。
    """
    if addr < 0:
        raise ValueError("address must be non-negative, got %d" % addr)
    if length <= 0:
        raise ValueError("length must be positive, got %d" % length)
    last = addr + length - 1
    return not (last < EEPROM_FORBIDDEN_LO or addr > EEPROM_FORBIDDEN_HI)


def overlaps_eeprom(addr: int, length: int) -> bool:
    """is_eeprom_forbidden 的可读别名，语义完全一致。"""
    return is_eeprom_forbidden(addr, length)


def assert_aligned(addr: int, length: int = 8, alignment: int = 8) -> None:
    """校验地址与长度都按 alignment 对齐。

    Args:
        addr: 起始地址。
        length: 长度。
        alignment: 对齐粒度，默认 8。

    Raises:
        AlignmentError: 地址或长度不对齐。
    """
    if addr % alignment != 0:
        raise AlignmentError("address 0x%x is not %d-byte aligned" % (addr, alignment))
    if length % alignment != 0:
        raise AlignmentError("length 0x%x is not %d-byte aligned" % (length, alignment))


def assert_writable(addr: int, length: int = 8) -> None:
    """写入前的总闸：对齐 -> 禁区 -> 窗口，任一失败即抛。

    顺序有讲究：先判对齐（最便宜），再判禁区（最致命），最后判窗口。之所以把
    禁区放在窗口之前，是因为两类错误都会拒绝写入，但禁区错误必须优先暴露，
    否则日志里只剩“越界”，看不出已经动到 EEPROM。

    Args:
        addr: 起始地址。
        length: 写入长度，默认 8。

    Raises:
        AlignmentError: 地址或长度未 8 字节对齐。
        ForbiddenAddressError: 与 EEPROM 禁区相交。
        RangeError: 越出 RAM_WINDOW。
    """
    assert_aligned(addr, length)
    if is_eeprom_forbidden(addr, length):
        raise ForbiddenAddressError(
            "write 0x%x+0x%x intersects the EEPROM forbidden range 0x%X..0x%X"
            % (addr, length, EEPROM_FORBIDDEN_LO, EEPROM_FORBIDDEN_HI))
    if addr < RAM_WINDOW_LO or addr + length > RAM_WINDOW_HI:
        raise RangeError(
            "write 0x%x+0x%x is outside the RAM window 0x%X..0x%X"
            % (addr, length, RAM_WINDOW_LO, RAM_WINDOW_HI))


def assert_readable(addr: int, length: int = 16) -> None:
    """读取前的总闸：对齐加窗口。读没有禁区概念，但仍不许读窗口外。

    Args:
        addr: 起始地址。
        length: 读取长度，默认 16。

    Raises:
        AlignmentError: 地址或长度未按 8 字节对齐。
        RangeError: 越出 RAM_WINDOW。
    """
    assert_aligned(addr, length, alignment=8)
    if addr < RAM_WINDOW_LO or addr + length > RAM_WINDOW_HI:
        raise RangeError(
            "read 0x%x+0x%x is outside the RAM window 0x%X..0x%X"
            % (addr, length, RAM_WINDOW_LO, RAM_WINDOW_HI))


def qwords(data: bytes) -> Tuple[int, ...]:
    """把字节串按小端切成 qword 元组。

    Args:
        data: 输入字节，长度必须是 8 的整数倍。

    Returns:
        qword 数值元组。

    Raises:
        AlignmentError: 长度不是 8 的整数倍。
    """
    if len(data) % 8 != 0:
        raise AlignmentError("data length %d is not a multiple of 8" % len(data))
    count = len(data) // 8
    return struct.unpack("<%dQ" % count, data) if count else ()


def iter_qwords(addr: int, data: bytes) -> Iterable[Tuple[int, int]]:
    """逐 qword 产出 (地址, 数值)，地址按 8 递增。

    Args:
        addr: 起始地址。
        data: 输入字节。

    Yields:
        (地址, qword 数值) 元组。

    Raises:
        AlignmentError: addr 未 8 字节对齐或长度不是 8 的倍数。
    """
    if addr % 8 != 0:
        raise AlignmentError("address 0x%x is not 8-byte aligned" % addr)
    if len(data) % 8 != 0:
        raise AlignmentError("data length %d is not a multiple of 8" % len(data))
    for offset in range(0, len(data), 8):
        yield addr + offset, struct.unpack_from("<Q", data, offset)[0]


def md5_file(path: str, chunk_size: int = 1 << 20) -> str:
    """流式计算文件 MD5，返回小写十六进制。

    Args:
        path: 文件路径。
        chunk_size: 每次读取字节数，默认 1 MiB。

    Returns:
        32 字符小写十六进制摘要。

    Raises:
        FileNotFoundError: 路径不存在或不是普通文件。
        ValueError: chunk_size 非正。
    """
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    if not os.path.isfile(path):
        raise FileNotFoundError("not a regular file: %s" % path)
    digest = hashlib.md5()
    with open(path, "rb") as handle:
        while True:
            block = handle.read(chunk_size)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def fw_fingerprint(path: str) -> str:
    """返回某一固件映像文件的 MD5 指纹。

    对外主入口；与 md5_file 的区别只是语义命名，便于上层按意图调用。

    Args:
        path: 分区映像文件路径。

    Returns:
        小写十六进制 MD5。
    """
    return md5_file(path)


def classify_partition_path(path: str) -> Optional[str]:
    """按文件名反查分区短名。

    先做完整文件名匹配，再用唯一标识片段兜底：compress_pr 判为 p06，
    postboot 判为 p09，program.bin 判为 p05。

    Args:
        path: 文件路径（只用到 basename）。

    Returns:
        分区短名，无法判定时返回 None。
    """
    base = os.path.basename(path)
    for key, part in PARTITIONS.items():
        if part.filename == base or part.filename in base:
            return key
    lowered = base.lower()
    if "compress_pr" in lowered:
        return "p06"
    if "postboot" in lowered:
        return "p09"
    if "program.bin" in lowered:
        return "p05"
    return None


def fingerprint_partition(path: str, key: Optional[str] = None) -> Tuple[str, bool]:
    """计算文件指纹并与已知良好值比对。

    Args:
        path: 映像文件路径。
        key: 分区短名；省略时用 classify_partition_path 自动判定。

    Returns:
        (md5, matches) 二元组。

    Raises:
        KeyError: 无法判定分区短名。
        FileNotFoundError: 文件不存在。
    """
    name = key or classify_partition_path(path)
    if name is None:
        raise KeyError("cannot classify partition from filename: %s"
                       % os.path.basename(path))
    expected = FIRMWARE_FINGERPRINTS[name]
    actual = md5_file(path)
    return actual, actual == expected


def assert_firmware(paths: Sequence[str]) -> Dict[str, str]:
    """批量校验固件指纹，任一不符即抛错。

    上层约定：三枚指纹全部通过才允许执行写入。少给一个分区不算通过。

    Args:
        paths: 至少覆盖 p05/p06/p09 的映像路径序列。

    Returns:
        分区短名到实际 md5 的字典，全部与已知良好值一致。

    Raises:
        FirmwareMismatchError: 任一文件不符，或缺失任一必需分区。
        KeyError: 文件名无法归类。
        FileNotFoundError: 路径不存在。
    """
    seen: Dict[str, str] = {}
    for path in paths:
        key = classify_partition_path(path)
        if key is None:
            raise KeyError("cannot classify partition from filename: %s"
                           % os.path.basename(path))
        actual = md5_file(path)
        expected = FIRMWARE_FINGERPRINTS[key]
        if actual != expected:
            raise FirmwareMismatchError(
                "fingerprint mismatch for %s: expected %s, got %s (%s)"
                % (key, expected, actual, os.path.basename(path)))
        seen[key] = actual
    missing: List[str] = sorted(set(FIRMWARE_FINGERPRINTS) - set(seen))
    if missing:
        raise FirmwareMismatchError(
            "fingerprint check incomplete, missing partitions: %s"
            % ", ".join(missing))
    return seen


def addr_name(addr: int) -> str:
    """把关键地址映射成符号名，未登记时返回十六进制。

    报告与日志里用名字代替裸数字，读起来能立刻看出踩到了哪个结构。

    Args:
        addr: 要命名的地址。

    Returns:
        符号名字符串，例如 HOOK_CHAIN.wrapper 或 PERSISTENT[0]+0x10。
    """
    for field_name, value in HOOK_CHAIN.as_dict().items():
        if value == addr:
            return "HOOK_CHAIN.%s" % field_name
    for api_name, api in FIRMWARE_API.items():
        if api.address == addr:
            return "FIRMWARE_API.%s" % api_name
    for index, base in enumerate(PERSISTENT_BLOCKS):
        if base <= addr < base + PERSISTENT_BLOCK_SIZE:
            return "PERSISTENT[%d]+0x%X" % (index, addr - base)
    for key, part in PARTITIONS.items():
        if part.contains(addr):
            return "%s+0x%X" % (key, addr - part.base_va)
    if is_eeprom_forbidden(addr):
        return "EEPROM_FORBIDDEN+0x%X" % (addr - EEPROM_FORBIDDEN_LO)
    return "0x%X" % addr
