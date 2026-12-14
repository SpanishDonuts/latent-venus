# -*- coding: utf-8 -*-
"""blockread —— 主机侧把机内「读整块」的结果拼起来，并与官方九行 state 表比对。

机内那一头由 kit.s9mod.arm.persist.codex_persist 的 OP_BLOCK_READ 完成：一次
请求读**一个 512 字节扇区**到调用方给的 RAM 目标地址，模块自己按 256 字节页
调固件读 API，并在返回前对扇区首尾各 16 字节做一次回读校验。主机这一头只做三
件事：

1. **发请求**：把（块索引 / 段内偏移 / 长度 / 目标地址）编成 24 字节请求块；
2. **拼整块**：把多次读回的字节按段内偏移拼成 128 KiB，并能如实报告「还差
   哪些区间」（读不全的中间态不许被悄悄补零成结论）；
3. **对表**：算 core.fnv1a32，与 kit.s9mod.flash 的九行 state 表逐块比对，输出
   「整块 FNV 是否等于官方 state N」的结构化结论。

本模块**不做任何 I/O**：不连串口、不碰真机、不写 flash。请求块只是字节，交给
inmcu / ram 那一层去投递即可。
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from . import core, flash
from .arm.persist import codex_persist

__all__ = [
    "BlockReadError",
    "Segment",
    "OP_BLOCK_READ",
    "REQUEST_BYTES",
    "BLOCK_COUNT",
    "BLOCK_BYTES",
    "SEGMENT_BYTES",
    "validate_segment",
    "request_bytes",
    "parse_request",
    "plan_segments",
    "segments_per_block",
    "missing_ranges",
    "stitch",
    "BlockAssembler",
    "block_fnv",
    "state_block_fnv",
    "block_candidates",
    "equals_state",
    "verdict",
    "verdict_from_assembler",
]

OP_BLOCK_READ = codex_persist.OP_BLOCK_READ
"""读块操作码（机内模块与主机共用同一个常量）。"""

REQUEST_BYTES = 24
"""读块请求块长度：u32 操作码 + u32 块 + u32 长度 + u32 偏移 + u64 目标。"""

BLOCK_COUNT = len(codex_persist.BLOCKS)
"""持久化块数（三块）。"""

BLOCK_BYTES = codex_persist.BLOCK_BYTES
"""每块容量（128 KiB）。"""

SEGMENT_BYTES = codex_persist.SEGMENT_BYTES
"""单次请求的段粒度（512 字节 = 一个扇区）。"""


class BlockReadError(core.PatchError):
    """读块请求或拼接阶段的错误（越界、对齐、冲突、缺段）。"""


@dataclass(frozen=True)
class Segment:
    """一次机内读块请求。

    Attributes:
        block: 块索引 0..2。
        offset: 段内字节偏移，必须 512 对齐。
        length: 字节数，恒为 512。
        dest: 目标 RAM 地址，必须在 RAM 窗口内且 4 对齐。
    """

    block: int
    offset: int
    length: int = SEGMENT_BYTES
    dest: int = 0

    @property
    def source(self) -> int:
        """这一段在 flash 里的绝对地址。"""
        return int(codex_persist.BLOCKS[self.block]) + int(self.offset)

    def as_dict(self) -> Dict[str, object]:
        """转成可序列化字典。"""
        return {
            "block": self.block,
            "offset": "0x%X" % self.offset,
            "length": self.length,
            "dest": "0x%X" % self.dest,
            "source": "0x%X" % self.source,
        }


def validate_segment(block: int, offset: int, length: int, dest: int) -> None:
    """校验一次读块请求的四个字段。

    判据与机内模块逐条对应：块索引 0..2；长度恒 512；偏移 512 对齐且
    偏移+长度不越出该块；目标在 core.RAM_WINDOW 内、4 对齐、且整段不越出窗口
    上界。主机先拒一遍，是为了让「越界」在发请求之前就变成可读的错误，而不是
    一次跑完机内模块之后才知道失败。

    Args:
        block: 块索引。
        offset: 段内偏移。
        length: 字节数。
        dest: 目标 RAM 地址。

    Raises:
        BlockReadError: 任一字段非法。
    """
    if not isinstance(block, int) or not 0 <= block < BLOCK_COUNT:
        raise BlockReadError("块索引越界：%r" % (block,))
    if length != SEGMENT_BYTES:
        raise BlockReadError("段长度必须为 %d，实际 %r" % (SEGMENT_BYTES, length))
    if offset < 0 or offset % SEGMENT_BYTES:
        raise BlockReadError("段内偏移必须非负且 %d 对齐：%r"
                             % (SEGMENT_BYTES, offset))
    if offset + length > BLOCK_BYTES:
        raise BlockReadError("段越出块范围：%d + %d > %d"
                             % (offset, length, BLOCK_BYTES))
    if dest % 4:
        raise BlockReadError("目标地址必须 4 字节对齐：0x%X" % dest)
    if dest < core.RAM_WINDOW_LO:
        raise BlockReadError("目标地址低于 RAM 窗口下界：0x%X" % dest)
    if dest + length > core.RAM_WINDOW_HI:
        raise BlockReadError("目标段尾越出 RAM 窗口上界：0x%X + %d"
                             % (dest, length))
    if core.is_eeprom_forbidden(dest) or core.overlaps_eeprom(dest, length):
        raise BlockReadError("目标落在 EEPROM 禁区：0x%X" % dest)


def request_bytes(block: int, offset: int, length: int = SEGMENT_BYTES,
                  dest: int = 0) -> bytes:
    """把一次读块请求编成 24 字节小端请求块。

    布局（与机内模块读的偏移一一对应）::

        +0x00 u32 操作码（OP_BLOCK_READ）
        +0x04 u32 块索引 0..2
        +0x08 u32 字节数（512）
        +0x0C u32 段内偏移（512 对齐）
        +0x10 u64 目标 RAM 地址

    Args:
        block: 块索引。
        offset: 段内偏移。
        length: 字节数。
        dest: 目标 RAM 地址。

    Returns:
        24 字节。

    Raises:
        BlockReadError: 字段非法（先校验后编码）。
    """
    validate_segment(block, offset, length, dest)
    return struct.pack("<IIIIQ", OP_BLOCK_READ, block, length, offset, dest)


def parse_request(raw: bytes) -> Dict[str, int]:
    """把 24 字节请求块解回字段。

    Args:
        raw: 至少 24 字节。

    Returns:
        {"op", "block", "length", "offset", "dest"}。

    Raises:
        BlockReadError: 长度不足。
    """
    if len(raw) < REQUEST_BYTES:
        raise BlockReadError("请求块不足 %d 字节：%d" % (REQUEST_BYTES, len(raw)))
    op, block, length, offset, dest = struct.unpack("<IIIIQ", raw[:REQUEST_BYTES])
    return {"op": op, "block": block, "length": length,
            "offset": offset, "dest": dest}


def segments_per_block() -> int:
    """读全一块需要多少次请求。

    Returns:
        128 KiB / 512 = 256。
    """
    return BLOCK_BYTES // SEGMENT_BYTES


def plan_segments(block: int, dest_base: int,
                  segment_bytes: int = SEGMENT_BYTES,
                  limit: Optional[int] = None) -> List[Segment]:
    """给出一块的全量分段计划（可只取前 limit 段，用于「先读一段看看」）。

    每一段的 dest = dest_base + offset，因此整块读完之后目标区里就是连续的
    128 KiB；分段本身不越出该块范围（由 validate_segment 逐条把关）。

    Args:
        block: 块索引。
        dest_base: 目标区基址（RAM 窗口内、4 对齐）。
        segment_bytes: 段粒度，只能是 512。
        limit: 可选，只生成前 limit 段。

    Returns:
        Segment 列表，按偏移升序。

    Raises:
        BlockReadError: 段粒度非法或目标区放不下整块。
    """
    if segment_bytes != SEGMENT_BYTES:
        raise BlockReadError("段粒度只能是 %d，实际 %r" % (SEGMENT_BYTES, segment_bytes))
    if dest_base % 4:
        raise BlockReadError("目标区基址必须 4 对齐：0x%X" % dest_base)
    if dest_base < core.RAM_WINDOW_LO or dest_base + BLOCK_BYTES > core.RAM_WINDOW_HI:
        raise BlockReadError("目标区放不下整块：0x%X + %d"
                             % (dest_base, BLOCK_BYTES))
    count = segments_per_block() if limit is None else min(int(limit),
                                                           segments_per_block())
    plan = []
    for index in range(count):
        offset = index * SEGMENT_BYTES
        plan.append(Segment(block=block, offset=offset,
                            length=SEGMENT_BYTES, dest=dest_base + offset))
    for segment in plan:
        validate_segment(segment.block, segment.offset, segment.length, segment.dest)
    return plan


def missing_ranges(pieces: Iterable[Tuple[int, bytes]],
                   block_bytes: int = BLOCK_BYTES) -> List[Tuple[int, int]]:
    """算出一堆读回片段覆盖不到的那些区间。

    Args:
        pieces: (段内偏移, 字节) 序列，可乱序、可重叠、可缺段。
        block_bytes: 块容量。

    Returns:
        [(起, 止)] 半开区间，升序；空表示整块齐了。

    Raises:
        BlockReadError: 片段越出块范围。
    """
    covered = bytearray(block_bytes)
    for offset, data in pieces:
        start = int(offset)
        if start < 0 or start + len(data) > block_bytes:
            raise BlockReadError("片段越出块范围：%d + %d > %d"
                                 % (start, len(data), block_bytes))
        covered[start:start + len(data)] = b"\x01" * len(data)
    gaps: List[Tuple[int, int]] = []
    index = 0
    while index < block_bytes:
        if covered[index]:
            index += 1
            continue
        end = index
        while end < block_bytes and not covered[end]:
            end += 1
        gaps.append((index, end))
        index = end
    return gaps


def stitch(pieces: Iterable[Tuple[int, bytes]],
           block_bytes: int = BLOCK_BYTES) -> bytes:
    """把片段拼成整块；缺段就报错，不补零。

    重叠片段以最后一次出现的为准（与「后读覆盖先读」一致），但重叠本身会在
    missing_ranges 之外另行由调用方用 strict 检查。

    Args:
        pieces: (段内偏移, 字节) 序列。
        block_bytes: 块容量。

    Returns:
        恰好 block_bytes 字节。

    Raises:
        BlockReadError: 有缺口或片段越界。
    """
    gaps = missing_ranges(pieces, block_bytes)
    if gaps:
        raise BlockReadError("块没读全，缺 %d 段，首个缺口 0x%X..0x%X"
                             % (len(gaps), gaps[0][0], gaps[0][1]))
    payload = bytearray(block_bytes)
    for offset, data in pieces:
        start = int(offset)
        payload[start:start + len(data)] = data
    return bytes(payload)


class BlockAssembler:
    """三块的增量拼接器：喂一段、问一次「还差什么」。

    中间态是本模块的一等公民——真机上 128 KiB 读不全才是常态，所以这里从不
    在缺段时给出「看起来完整」的整块：payload() 缺段即抛错，partial_payload()
    明确标注缺口由零填充且不可用于对表。
    """

    def __init__(self, block_bytes: int = BLOCK_BYTES) -> None:
        """建一个空拼接器。

        Args:
            block_bytes: 每块容量。
        """
        self.block_bytes = int(block_bytes)
        self._pieces: Dict[int, List[Tuple[int, bytes]]] = {
            index: [] for index in range(BLOCK_COUNT)
        }

    def add(self, block: int, offset: int, data: bytes) -> None:
        """记一段读回的字节。

        Args:
            block: 块索引。
            offset: 段内偏移。
            data: 读回的字节。

        Raises:
            BlockReadError: 块索引或范围非法。
        """
        if not 0 <= block < BLOCK_COUNT:
            raise BlockReadError("块索引越界：%r" % (block,))
        if offset < 0 or offset + len(data) > self.block_bytes:
            raise BlockReadError("片段越出块范围：%d + %d > %d"
                                 % (offset, len(data), self.block_bytes))
        self._pieces[block].append((int(offset), bytes(data)))

    def pieces(self, block: int) -> List[Tuple[int, bytes]]:
        """取某块已收到的全部片段。

        Args:
            block: 块索引。

        Returns:
            (偏移, 字节) 列表。
        """
        return list(self._pieces[block])

    def missing(self, block: int) -> List[Tuple[int, int]]:
        """某块还缺的区间。

        Args:
            block: 块索引。

        Returns:
            [(起, 止)] 半开区间。
        """
        return missing_ranges(self._pieces[block], self.block_bytes)

    def covered(self, block: int) -> int:
        """某块已覆盖的字节数。

        Args:
            block: 块索引。

        Returns:
            已覆盖字节数。
        """
        return self.block_bytes - sum(end - start for start, end in self.missing(block))

    def complete(self, block: int) -> bool:
        """某块是否已读全。

        Args:
            block: 块索引。

        Returns:
            读全返回 True。
        """
        return not self.missing(block)

    def payload(self, block: int) -> bytes:
        """取某块整块字节；没读全就抛错。

        Args:
            block: 块索引。

        Returns:
            恰好 block_bytes 字节。

        Raises:
            BlockReadError: 该块还没读全。
        """
        return stitch(self._pieces[block], self.block_bytes)

    def partial_payload(self, block: int) -> Tuple[bytes, List[Tuple[int, int]]]:
        """取某块的「尽力而为」字节：缺口处补零，并同时给出缺口清单。

        这份字节**不可**用来对表（补零会让 FNV 变成一个看似合法的值），只用于
        调试与落盘。

        Args:
            block: 块索引。

        Returns:
            (补零后的整块, 缺口列表)。
        """
        gaps = self.missing(block)
        payload = bytearray(self.block_bytes)
        for offset, data in self._pieces[block]:
            payload[offset:offset + len(data)] = data
        return bytes(payload), gaps

    def complete_blocks(self) -> List[int]:
        """已读全的块索引。

        Returns:
            升序块索引列表。
        """
        return [index for index in range(BLOCK_COUNT) if self.complete(index)]


def block_fnv(payload: bytes) -> int:
    """整块 FNV-1a32。

    Args:
        payload: 整块字节。

    Returns:
        32 位 FNV。

    Raises:
        BlockReadError: 长度不是整块。
    """
    if len(payload) != BLOCK_BYTES:
        raise BlockReadError("整块必须是 %d 字节，实际 %d"
                             % (BLOCK_BYTES, len(payload)))
    return core.fnv1a32(payload)


def state_block_fnv(state: int, block: int) -> int:
    """官方 state 表里某状态某块的期望 FNV。

    Args:
        state: 状态号。
        block: 块索引。

    Returns:
        期望 FNV。

    Raises:
        BlockReadError: 块索引越界。
    """
    if not 0 <= block < BLOCK_COUNT:
        raise BlockReadError("块索引越界：%r" % (block,))
    return int(flash.expected_triplet(state)[block]) & 0xFFFFFFFF


def block_candidates(fnv: int, block: int) -> List[int]:
    """官方表里「这一块的 FNV 等于 fnv」的全部状态号。

    Args:
        fnv: 实测算出的整块 FNV。
        block: 块索引。

    Returns:
        升序状态号列表；空表示这一块不匹配任何已知状态。
    """
    table = flash._survey()
    target = int(fnv) & 0xFFFFFFFF
    return sorted(state for state, row in table.items()
                  if int(row["fnv"][block]) & 0xFFFFFFFF == target)


def equals_state(blocks: Mapping[int, bytes], state: int) -> bool:
    """三块整块 FNV 是否整体等于官方 state N。

    Args:
        blocks: 块索引 -> 整块字节。
        state: 状态号。

    Returns:
        三块都齐且三元组等于 expected_triplet(state) 时为 True。
    """
    expected = flash.expected_triplet(state)
    for index in range(BLOCK_COUNT):
        payload = blocks.get(index)
        if payload is None:
            return False
        if block_fnv(payload) != (int(expected[index]) & 0xFFFFFFFF):
            return False
    return True


def verdict(blocks: Mapping[int, bytes]) -> Dict[str, object]:
    """给出「整块 FNV 是否等于官方 state N」的结构化结论。

    读不全时不会给出 state 结论：三元组只在三块都完整时才计算，缺口如实写在
    每块的 missing 里。已读全的单块仍然会给出它的 fnv 与候选状态，方便主机在
    中间态就判断「这一块对不对」。

    Args:
        blocks: 块索引 -> 整块字节（缺块就不给该键）。

    Returns:
        {
          "status": "complete" | "incomplete" | "unknown-state",
          "complete": bool,
          "blocks": {i: {"covered","total","complete","missing","fnv","candidates"}},
          "triplet": (f0,f1,f2) 或 None,
          "state": 状态号（-1 = 未知 / 未读全）,
          "expected": 该状态的三元组或 None,
          "match": bool,
          "meaning": 状态说明,
          "state_candidates": 三块同时成立的状态号列表,
        }
    """
    detail: Dict[int, Dict[str, object]] = {}
    triplet: List[int] = []
    all_complete = True
    for index in range(BLOCK_COUNT):
        payload = blocks.get(index)
        if payload is None:
            all_complete = False
            detail[index] = {
                "covered": 0,
                "total": BLOCK_BYTES,
                "complete": False,
                "missing": [[0, BLOCK_BYTES]],
                "fnv": None,
                "candidates": [],
            }
            continue
        if len(payload) != BLOCK_BYTES:
            raise BlockReadError("块 %d 长度 %d 不是整块 %d"
                                 % (index, len(payload), BLOCK_BYTES))
        fnv = core.fnv1a32(payload)
        triplet.append(fnv)
        detail[index] = {
            "covered": BLOCK_BYTES,
            "total": BLOCK_BYTES,
            "complete": True,
            "missing": [],
            "fnv": fnv,
            "candidates": block_candidates(fnv, index),
        }

    if not all_complete:
        return {
            "status": "incomplete",
            "complete": False,
            "blocks": detail,
            "triplet": None,
            "state": -1,
            "expected": None,
            "match": False,
            "meaning": "三块未读全，不给出状态结论",
            "state_candidates": [],
        }

    triple = (triplet[0], triplet[1], triplet[2])
    state = flash.identify_state(triple)
    candidates = sorted(s for s in flash.known_states()
                        if tuple(int(v) & 0xFFFFFFFF for v in flash.expected_triplet(s))
                        == triple)
    if state < 0:
        return {
            "status": "unknown-state",
            "complete": True,
            "blocks": detail,
            "triplet": triple,
            "state": -1,
            "expected": None,
            "match": False,
            "meaning": "三块 FNV 不匹配任何已知状态",
            "state_candidates": [],
        }
    expected = tuple(int(v) & 0xFFFFFFFF for v in flash.expected_triplet(state))
    return {
        "status": "complete",
        "complete": True,
        "blocks": detail,
        "triplet": triple,
        "state": state,
        "expected": expected,
        "match": triple == expected,
        "meaning": flash.state_meaning(state),
        "state_candidates": candidates,
    }


def verdict_from_assembler(assembler: BlockAssembler) -> Dict[str, object]:
    """从拼接器直接出结论（读不全时走 incomplete 分支）。

    Args:
        assembler: 已喂过若干片段的拼接器。

    Returns:
        与 verdict() 同构的字典；未读全的块不会进 blocks 映射。
    """
    blocks: Dict[int, bytes] = {}
    for index in range(BLOCK_COUNT):
        if assembler.complete(index):
            blocks[index] = assembler.payload(index)
    result = verdict(blocks)
    if not result["complete"]:
        for index in range(BLOCK_COUNT):
            if index in blocks:
                continue
            gaps = assembler.missing(index)
            result["blocks"][index] = {
                "covered": assembler.covered(index),
                "total": assembler.block_bytes,
                "complete": False,
                "missing": [[start, end] for start, end in gaps],
                "fnv": None,
                "candidates": [],
            }
    return result
