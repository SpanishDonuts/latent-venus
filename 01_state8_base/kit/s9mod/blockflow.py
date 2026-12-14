# -*- coding: utf-8 -*-
"""blockflow -- 把「机内读整块」串成一条可重入的主机侧流程。

分工（与既有模块的关系）：

* `kit.s9mod.arm.persist.codex_persist` 是机内那一头：操作码 4（OP_BLOCK_READ）
  一次把**一个 512 字节扇区**从某块读进调用方给的 RAM 目标，回执写在见证区
  +0x00 操作 / +0x04 返回码 / +0x08 字节数 / +0x0C 源地址。
* `kit.s9mod.blockread` 是纯计算那一头：24 字节请求块的编解码、256 段计划、
  拼接、缺段清单、整块 FNV 与九行 state 表比对。本模块只调用，不改它。
* `kit.s9mod.inmcu` 是投递那一头：把请求块整块原样写进 STATE 区头并清见证槽。

本模块负责把三件事接起来，并保证中间态不被伪装成结论：

1. 规划：每块 256 段，dest 逐块排布，避开 STATE / 见证槽 / 分派指针槽 /
   原点下载区 / EEPROM 禁区；
2. 逐段：发布 24 字节请求块 → 触发机内模块 → 收割回执 → 从 dest 读回 512 字节
   → 喂 BlockAssembler；
3. 结论：只有请求的块都读全才给 state 结论；缺段如实列清单，**绝不补零**
   （补零会让 FNV 变成一个看似合法的值）。

可重入：流程对象持有 BlockAssembler，`pending()` 每次按「还差什么」重新算，
所以中断后重跑只会补缺段，不会重复读已覆盖的段；`snapshot()/restore()` 与
`save()/load()` 把已收到的片段落盘，跨进程续读。

**能力判据**：后端必须提供 `execute_block_read()`，或提供 `execute_request()`
且显式声明 `supports_block_read = True`。两者都没有时本模块**拒绝执行**并给出
原因——模拟器（sim.FakeCamera）只实现了写扇区语义的 execute_request，没有读块
操作码 4 的实现，让它跑只会得到一个假的「成功」。
"""

from __future__ import annotations

import json
import struct
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from . import blockread, core, inmcu
from .arm.persist import codex_persist

__all__ = [
    "BlockFlowError",
    "DEFAULT_DEST",
    "DEST_STEP",
    "HAZARD_RANGES",
    "HAZARD_POINTS",
    "EXIT_MATCH",
    "EXIT_MISMATCH",
    "EXIT_INCOMPLETE",
    "RECEIPT_BYTES",
    "READ_CHUNK",
    "DestSlot",
    "SegmentReceipt",
    "BlockReadFlow",
    "dest_hazard",
    "suggested_dest",
]

DEFAULT_DEST = 0x11F600000
"""dest 默认起点（与 inmcu.STAGE_BASE 同一段 RAM 可写窗口）。

注意：0x11F600000 起的第一块窗口会盖住分派指针槽 0x11F60B908，所以默认布局
会自动把冲突的窗口上移到第一个无冲突的 4 KiB 对齐地址，并把「被挪过、为什么挪」
写进 DestSlot.reason；显式传 dest 时不做自动挪动，冲突直接报错。
"""

DEST_STEP = 0x1000
"""自动避让时的步长（4 KiB）。"""

HAZARD_RANGES: Tuple[Tuple[int, int, str], ...] = (
    (0x11E5AA400, 0x11E5AB000, "loader / hook chain / STATE / 见证槽 / 扇区常量表"),
    (0x11F959000, 0x11F95A000, "原点下载区"),
    (core.EEPROM_FORBIDDEN_LO, core.EEPROM_FORBIDDEN_HI, "EEPROM 禁区"),
)
"""闭区间禁区：dest 窗口不得与之相交。"""

HAZARD_POINTS: Tuple[Tuple[int, str], ...] = (
    (0x11F60B908, "分派指针槽"),
    (0x11E5AAA00, "STATE 记录区"),
    (0x11E5AA800, "见证槽"),
)
"""单点禁区：dest 窗口不得包含这些地址。"""

EXIT_MATCH = 0
"""读全且匹配某个官方 state。"""

EXIT_MISMATCH = 3
"""读全但 FNV 不匹配任何官方 state。"""

EXIT_INCOMPLETE = 1
"""缺段或读失败。"""

RECEIPT_BYTES = 16
"""读块回执长度：见证区 +0x00..+0x0C 四个字。"""

READ_CHUNK = 128
"""从 dest 读回时的单次读取粒度（串口链路的块大小）。"""


class BlockFlowError(core.PatchError):
    """读块流程失败：布局冲突、后端不支持、回执不合法。"""


def dest_hazard(base: int, length: int = blockread.BLOCK_BYTES) -> Optional[str]:
    """判断一个 dest 窗口是否撞上已知禁区。

    Args:
        base: 窗口起始地址。
        length: 窗口字节数。

    Returns:
        冲突原因；None 表示无冲突。
    """
    last = base + length - 1
    if base < core.RAM_WINDOW_LO or last > core.RAM_WINDOW_HI:
        return ("越出 RAM 窗口 0x%X..0x%X"
                % (core.RAM_WINDOW_LO, core.RAM_WINDOW_HI))
    for low, high, why in HAZARD_RANGES:
        if not (last < low or base > high):
            return "与%s 0x%X..0x%X 相交" % (why, low, high)
    for point, why in HAZARD_POINTS:
        if base <= point <= last:
            return "覆盖%s 0x%X" % (why, point)
    return None


def _allocate(start: int, count: int) -> List[Tuple[int, Optional[str]]]:
    """从 start 起顺序排 count 个整块窗口，遇冲突就上移 DEST_STEP。

    Args:
        start: 起始地址。
        count: 窗口个数。

    Returns:
        [(基址, 被挪动的原因或 None)]。

    Raises:
        BlockFlowError: 挪到 RAM 窗口上界也放不下。
    """
    slots: List[Tuple[int, Optional[str]]] = []
    cursor = start
    for _index in range(count):
        base = cursor
        reason: Optional[str] = None
        while True:
            hazard = dest_hazard(base)
            if hazard is None:
                break
            if reason is None:
                reason = hazard
            base += DEST_STEP
            if base + blockread.BLOCK_BYTES > core.RAM_WINDOW_HI:
                raise BlockFlowError(
                    "从 0x%X 起放不下 %d 个 %d 字节窗口：0x%X 处仍冲突（%s）"
                    % (start, count, blockread.BLOCK_BYTES, base, hazard))
        slots.append((base, reason))
        cursor = base + blockread.BLOCK_BYTES
    return slots


def suggested_dest(blocks: Sequence[int] = (0, 1, 2)) -> int:
    """给出一组块的推荐 dest 起点（第一个窗口无冲突的地址）。

    Args:
        blocks: 请求的块索引序列。

    Returns:
        推荐起点。
    """
    slots = _allocate(DEFAULT_DEST, max(1, len(tuple(blocks))))
    return slots[0][0]


@dataclass(frozen=True)
class DestSlot:
    """一块的 dest 窗口。

    Attributes:
        block: 块索引。
        base: 窗口起始地址。
        moved: 是否被自动挪动过。
        reason: 被挪动的原因（未挪动为 None）。
    """

    block: int
    base: int
    moved: bool = False
    reason: Optional[str] = None

    @property
    def end(self) -> int:
        """窗口末地址（不含）。"""
        return self.base + blockread.BLOCK_BYTES

    def as_dict(self) -> Dict[str, Any]:
        """结构化表示。"""
        return {
            "block": self.block,
            "base": "0x%X" % self.base,
            "end": "0x%X" % self.end,
            "bytes": blockread.BLOCK_BYTES,
            "moved": self.moved,
            "reason": self.reason,
        }

    def line(self) -> str:
        """一行可打印摘要。"""
        text = "块 %d dest 0x%X..0x%X（%d 字节）" % (
            self.block, self.base, self.end, blockread.BLOCK_BYTES)
        if self.moved:
            text += "  已从默认起点挪开：%s" % self.reason
        return text


@dataclass
class SegmentReceipt:
    """一次读段的可核对结果。

    Attributes:
        segment: 原始请求段。
        op: 回执 +0x00（应为 OP_BLOCK_READ）。
        status: 回执 +0x04（应为 ST_OK）。
        length: 回执 +0x08（应为 512）。
        source: 回执 +0x0C（应为该段的 flash 源地址低 32 位）。
        problems: 不一致项；空表示回执合法。
        data: 从 dest 读回的字节；回执不合法时为空。
    """

    segment: blockread.Segment
    op: int = 0
    status: int = 0
    length: int = 0
    source: int = 0
    problems: List[str] = field(default_factory=list)
    data: bytes = b""

    @property
    def ok(self) -> bool:
        """回执是否合法。"""
        return not self.problems

    def as_dict(self, with_data: bool = False) -> Dict[str, Any]:
        """结构化表示。

        Args:
            with_data: 是否带上读回的字节（hex）。

        Returns:
            可 JSON 序列化的字典。
        """
        payload: Dict[str, Any] = {
            "segment": self.segment.as_dict(),
            "op": "0x%08X" % self.op,
            "status": "0x%08X" % self.status,
            "length": self.length,
            "source": "0x%08X" % self.source,
            "ok": self.ok,
            "problems": list(self.problems),
            "bytes": len(self.data),
        }
        if with_data:
            payload["data"] = self.data.hex()
        return payload

    def line(self) -> str:
        """一行可打印摘要。"""
        head = "块 %d 偏移 0x%05X → dest 0x%X" % (
            self.segment.block, self.segment.offset, self.segment.dest)
        if self.ok:
            return head + "  回执 0x%08X  读回 %d 字节" % (self.status,
                                                          len(self.data))
        return head + "  失败：%s" % "; ".join(self.problems)


class BlockReadFlow:
    """机内读整块的可重入流程对象。

    Attributes:
        link: 带 dq_bytes / eq_bytes 的链路。
        blocks: 请求的块索引（升序、去重）。
        dest: 显式指定的 dest 起点；None 表示从 DEFAULT_DEST 起自动避让。
        assembler: 增量拼接器（跨 run() 保留，天然支持断点续读）。
        runner: inmcu.InMcuRunner，负责把请求块整块原样写进 STATE 区头。
        receipts: 已收割的回执（按执行顺序）。
    """

    def __init__(self, link: Any, blocks: Sequence[int] = (0, 1, 2),
                 dest: Optional[int] = None,
                 assembler: Optional[blockread.BlockAssembler] = None,
                 runner: Optional[inmcu.InMcuRunner] = None,
                 request_addr: int = inmcu.REQUEST_ADDR,
                 witness_addr: int = inmcu.WITNESS_ADDR) -> None:
        """构造流程。

        Args:
            link: 链路对象。
            blocks: 请求的块索引。
            dest: 显式 dest 起点；None 用默认起点并自动避让禁区。
            assembler: 已有拼接器（续读时传入）。
            runner: 已有投递器；省略时按 link 新建。
            request_addr: 请求块地址（默认 STATE 区头）。
            witness_addr: 见证区地址。

        Raises:
            BlockFlowError: 块索引非法或 dest 非法。
        """
        wanted = tuple(sorted({int(item) for item in blocks}))
        if not wanted:
            raise BlockFlowError("至少要请求一块")
        for index in wanted:
            if not 0 <= index < blockread.BLOCK_COUNT:
                raise BlockFlowError("块索引越界：%r" % (index,))
        if dest is not None:
            dest = int(dest)
            if dest % 4:
                raise BlockFlowError("dest 必须 4 字节对齐：0x%X" % dest)
        self.link = link
        self.blocks = wanted
        self.dest = dest
        self.assembler = (assembler if assembler is not None
                          else blockread.BlockAssembler())
        self.runner = runner if runner is not None else inmcu.InMcuRunner(link)
        self.request_addr = int(request_addr)
        self.witness_addr = int(witness_addr)
        self.receipts: List[SegmentReceipt] = []
        self._layout: Optional[Dict[int, DestSlot]] = None

    # ---- 后端能力

    @staticmethod
    def _unwrap(link: Any) -> List[Any]:
        """把链路上可能包着后端的对象都翻出来。

        Args:
            link: 链路或会话里的 link。

        Returns:
            候选对象列表（链路本身在内）。
        """
        seen: List[Any] = []
        queue = [link]
        while queue:
            item = queue.pop(0)
            if item is None or any(item is known for known in seen):
                continue
            if isinstance(item, (int, str, bytes, bytearray)):
                continue
            seen.append(item)
            for name in ("flash", "transport", "inner", "camera", "_transport",
                         "link"):
                child = getattr(item, name, None)
                if child is not None:
                    queue.append(child)
        return seen

    def capability(self) -> Dict[str, Any]:
        """判断后端能不能跑机内读块。

        Returns:
            {"supported": bool, "hook": 名称或 None, "reason": 说明}。
        """
        candidates = self._unwrap(self.link)
        for item in candidates:
            hook = getattr(item, "execute_block_read", None)
            if callable(hook):
                return {"supported": True, "hook": "execute_block_read",
                        "backend": type(item).__name__,
                        "reason": "后端提供 execute_block_read()"}
        for item in candidates:
            hook = getattr(item, "execute_request", None)
            if callable(hook) and bool(
                    getattr(item, "supports_block_read", False)):
                return {"supported": True, "hook": "execute_request",
                        "backend": type(item).__name__,
                        "reason": "后端声明 supports_block_read 且提供 "
                                  "execute_request()"}
        has_generic = any(callable(getattr(item, "execute_request", None))
                          for item in candidates)
        if has_generic:
            return {
                "supported": False,
                "hook": None,
                "backend": None,
                "reason": "后端只有 execute_request()（写/读扇区语义），没有实现"
                          "读块操作码 %d（OP_BLOCK_READ），也没有 execute_block_read()；"
                          "机内读块不可用，不做静默兜底"
                          % codex_persist.OP_BLOCK_READ,
            }
        return {
            "supported": False,
            "hook": None,
            "backend": None,
            "reason": "后端没有机内通路钩子：需要 execute_block_read()，"
                      "或声明 supports_block_read 的 execute_request()",
        }

    def trigger(self) -> None:
        """让机内模块跑一次已发布的请求。

        Raises:
            BlockFlowError: 后端不支持机内读块。
        """
        info = self.capability()
        if not info["supported"]:
            raise BlockFlowError(info["reason"])
        for item in self._unwrap(self.link):
            hook = getattr(item, info["hook"], None)
            if callable(hook):
                hook()
                return
        raise BlockFlowError(info["reason"])

    # ---- 布局与计划

    def layout(self) -> Dict[int, DestSlot]:
        """各块的 dest 窗口（首次调用后缓存）。

        显式给了 dest 时按 dest + 序号 * 整块排布并**严格校验**，撞禁区直接
        报错；没给 dest 时从 DEFAULT_DEST 起排布，撞禁区的窗口自动上移并记下
        原因。

        Returns:
            块索引 -> DestSlot。

        Raises:
            BlockFlowError: 显式 dest 撞禁区或放不下。
        """
        if self._layout is not None:
            return self._layout
        slots: Dict[int, DestSlot] = {}
        if self.dest is not None:
            cursor = self.dest
            for block in self.blocks:
                hazard = dest_hazard(cursor)
                if hazard is not None:
                    raise BlockFlowError(
                        "dest 0x%X 起放不下块 %d：%s；建议改用 0x%X"
                        % (cursor, block, hazard, suggested_dest(self.blocks)))
                slots[block] = DestSlot(block=block, base=cursor)
                cursor += blockread.BLOCK_BYTES
            self._layout = slots
            return slots
        allocated = _allocate(DEFAULT_DEST, len(self.blocks))
        for block, (base, reason) in zip(self.blocks, allocated):
            slots[block] = DestSlot(block=block, base=base,
                                    moved=reason is not None, reason=reason)
        self._layout = slots
        return slots

    def plan(self, limit: Optional[int] = None) -> List[blockread.Segment]:
        """全部请求段的计划（按块、按偏移升序）。

        Args:
            limit: 每块只取前 limit 段；None 取全量 256 段。

        Returns:
            Segment 列表。
        """
        slots = self.layout()
        plan: List[blockread.Segment] = []
        for block in self.blocks:
            plan.extend(blockread.plan_segments(block, slots[block].base,
                                                limit=limit))
        return plan

    def _covered_mask(self, block: int) -> bytearray:
        """某块已覆盖的字节掩码。"""
        mask = bytearray(blockread.BLOCK_BYTES)
        for offset, data in self.assembler.pieces(block):
            mask[offset:offset + len(data)] = bytes([1]) * len(data)
        return mask

    def pending(self) -> List[blockread.Segment]:
        """还没读全的段（断点续读的依据）。

        Returns:
            Segment 列表；已读全的块不会出现在里面。
        """
        todo: List[blockread.Segment] = []
        for block in self.blocks:
            if self.assembler.complete(block):
                continue
            mask = self._covered_mask(block)
            for segment in blockread.plan_segments(
                    block, self.layout()[block].base):
                window = mask[segment.offset:segment.offset + segment.length]
                if len(window) != segment.length or not all(window):
                    todo.append(segment)
        return todo

    def missing(self) -> Dict[int, List[Tuple[int, int]]]:
        """各请求块还缺的区间。

        Returns:
            块索引 -> [(起, 止)] 半开区间。
        """
        return {block: self.assembler.missing(block) for block in self.blocks}

    # ---- 单段执行

    def _read(self, address: int, length: int) -> bytes:
        """从 RAM 读一段（按 READ_CHUNK 分块）。"""
        out = bytearray()
        while len(out) < length:
            step = min(READ_CHUNK, length - len(out))
            out += self.link.dq_bytes(address + len(out), step)
        return bytes(out[:length])

    def request_block(self, segment: blockread.Segment) -> bytes:
        """把一段编成 24 字节请求块。

        Args:
            segment: 请求段。

        Returns:
            24 字节小端。
        """
        return blockread.request_bytes(segment.block, segment.offset,
                                       segment.length, segment.dest)

    def publish(self, segment: blockread.Segment) -> bytes:
        """把 24 字节请求块整块原样写进 STATE 区头，并清 16 字节见证回执。

        Args:
            segment: 请求段。

        Returns:
            写入的请求块。
        """
        raw = self.request_block(segment)
        self.runner.publish_block(raw, address=self.request_addr, clear=True,
                                  witness_bytes=RECEIPT_BYTES)
        return raw

    def harvest(self, segment: blockread.Segment) -> SegmentReceipt:
        """读回 16 字节见证回执并逐字段核对。

        Args:
            segment: 刚发布并触发过的段。

        Returns:
            SegmentReceipt（problems 非空即失败）。
        """
        raw = self._read(self.witness_addr, RECEIPT_BYTES)
        op, status, length, source = struct.unpack("<IIII", raw)
        problems: List[str] = []
        if op != codex_persist.OP_BLOCK_READ:
            problems.append("回执操作码 0x%08X 不是读块操作码 %d（模块没按读块协议回执）"
                            % (op, codex_persist.OP_BLOCK_READ))
        if status != codex_persist.ST_OK:
            problems.append("机内返回码 0x%08X 不是 ST_OK 0x%08X"
                            % (status, codex_persist.ST_OK))
        if length != segment.length:
            problems.append("回执字节数 %d 与请求 %d 不符"
                            % (length, segment.length))
        want_source = segment.source & 0xFFFFFFFF
        if source != want_source:
            problems.append("回执源地址 0x%08X 与请求 0x%08X 不符"
                            % (source, want_source))
        return SegmentReceipt(segment=segment, op=op, status=status,
                              length=length, source=source, problems=problems)

    def read_segment(self, segment: blockread.Segment) -> SegmentReceipt:
        """发布 → 触发 → 收割 → 读 dest → 喂拼接器。

        回执不合法时**不读 dest、不喂拼接器**：宁可缺段，也不把一堆没被确认的
        字节当成读回来的数据。

        Args:
            segment: 请求段。

        Returns:
            SegmentReceipt。
        """
        self.publish(segment)
        self.trigger()
        receipt = self.harvest(segment)
        if receipt.ok:
            data = self._read(segment.dest, segment.length)
            if len(data) != segment.length:
                receipt.problems.append("dest 只读回 %d 字节，应为 %d"
                                        % (len(data), segment.length))
            else:
                receipt.data = data
                self.assembler.add(segment.block, segment.offset, data)
        self.receipts.append(receipt)
        return receipt

    # ---- 批量执行

    def run(self, limit: Optional[int] = None,
            progress: Optional[Callable[[SegmentReceipt], None]] = None,
            stop_on_error: bool = True) -> Dict[str, Any]:
        """把当前所有缺段读回来。

        Args:
            limit: 最多读多少段（None = 全部缺段）。
            progress: 每段结束后的回调。
            stop_on_error: 遇到失败是否立刻停。

        Returns:
            {"read", "failed", "pending", "missing"}。
        """
        todo = self.pending()
        read = 0
        failed = 0
        for segment in todo:
            if limit is not None and read >= int(limit):
                break
            receipt = self.read_segment(segment)
            read += 1
            if progress is not None:
                progress(receipt)
            if not receipt.ok:
                failed += 1
                if stop_on_error:
                    break
        return {
            "read": read,
            "failed": failed,
            "pending": len(self.pending()),
            "missing": {block: [[start, end] for start, end in gaps]
                        for block, gaps in self.missing().items()},
        }

    # ---- 结论

    def verdict(self) -> Dict[str, Any]:
        """三块整块 FNV 与九行 state 表的结论（读不全时不给 state）。"""
        return blockread.verdict_from_assembler(self.assembler)

    def evaluate(self) -> Dict[str, Any]:
        """给出结论与退出码。

        规则：请求的块全部读全且无失败时才算「读全」；读全后三块齐全就按三元组
        比对 state，只请求了部分块时按「每块 FNV 是否命中某个 state 的该块期望值」
        判定。

        Returns:
            {"complete", "mode", "state", "match", "exit_code", "verdict",
             "missing", "failures", "blocks"}。
        """
        missing = self.missing()
        failures = [item for item in self.receipts if not item.ok]
        complete = all(not gaps for gaps in missing.values()) and not failures
        result = self.verdict()
        detail: Dict[int, Dict[str, Any]] = {}
        for block in self.blocks:
            entry: Dict[str, Any] = {
                "covered": self.assembler.covered(block),
                "total": blockread.BLOCK_BYTES,
                "complete": self.assembler.complete(block),
                "missing": [[start, end] for start, end in missing[block]],
                "fnv": None,
                "candidates": [],
            }
            if self.assembler.complete(block):
                fnv = blockread.block_fnv(self.assembler.payload(block))
                entry["fnv"] = "0x%08X" % fnv
                entry["candidates"] = blockread.block_candidates(fnv, block)
            detail[block] = entry

        if not complete:
            return {
                "complete": False,
                "mode": "incomplete",
                "state": -1,
                "match": False,
                "exit_code": EXIT_INCOMPLETE,
                "verdict": result,
                "missing": {block: [[start, end] for start, end in gaps]
                            for block, gaps in missing.items()},
                "failures": [item.as_dict() for item in failures],
                "blocks": detail,
            }

        if len(self.blocks) == blockread.BLOCK_COUNT:
            state = int(result.get("state", -1))
            match = bool(result.get("match"))
            return {
                "complete": True,
                "mode": "triple",
                "state": state,
                "match": match,
                "exit_code": EXIT_MATCH if match else EXIT_MISMATCH,
                "verdict": result,
                "missing": {},
                "failures": [],
                "blocks": detail,
            }

        hits = [set(detail[block]["candidates"]) for block in self.blocks]
        common = sorted(set.intersection(*hits)) if hits else []
        match = bool(common)
        return {
            "complete": True,
            "mode": "single",
            "state": common[0] if match else -1,
            "match": match,
            "exit_code": EXIT_MATCH if match else EXIT_MISMATCH,
            "verdict": result,
            "missing": {},
            "failures": [],
            "blocks": detail,
        }

    def exit_code(self) -> int:
        """按结论给退出码：0 匹配 / 3 不匹配 / 1 缺段或失败。"""
        return int(self.evaluate()["exit_code"])

    # ---- 断点

    def snapshot(self) -> Dict[str, Any]:
        """把已收到的片段折成可序列化的快照。

        Returns:
            可 JSON 序列化的字典。
        """
        return {
            "version": 1,
            "blocks": list(self.blocks),
            "dest": self.dest,
            "pieces": {
                str(block): [[offset, data.hex()]
                             for offset, data in self.assembler.pieces(block)]
                for block in range(blockread.BLOCK_COUNT)
            },
        }

    def restore(self, snapshot: Dict[str, Any]) -> int:
        """把快照里的片段喂回拼接器。

        Args:
            snapshot: snapshot() 的产物。

        Returns:
            恢复的片段数。

        Raises:
            BlockFlowError: 快照格式不对。
        """
        pieces = snapshot.get("pieces")
        if not isinstance(pieces, dict):
            raise BlockFlowError("快照缺少 pieces")
        count = 0
        for key, items in pieces.items():
            block = int(key)
            for offset, blob in items:
                self.assembler.add(block, int(offset), bytes.fromhex(blob))
                count += 1
        return count

    def save(self, path: str) -> str:
        """把快照写到文件。

        Args:
            path: 目标路径。

        Returns:
            写入的路径。
        """
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(self.snapshot(), handle, ensure_ascii=False)
        return path

    def load(self, path: str) -> int:
        """从文件恢复快照。

        Args:
            path: 快照路径。

        Returns:
            恢复的片段数。
        """
        with open(path, "r", encoding="utf-8") as handle:
            return self.restore(json.load(handle))

    # ---- 报告

    def plan_summary(self, limit: Optional[int] = None) -> Dict[str, Any]:
        """只读计划摘要（不碰链路、不写内存）。

        Args:
            limit: 每块只列前 limit 段。

        Returns:
            可 JSON 序列化的字典。
        """
        slots = self.layout()
        plan = self.plan(limit=limit)
        sample = plan[0] if plan else None
        sample_block = self.request_block(sample).hex() if sample else ""
        return {
            "blocks": list(self.blocks),
            "segments_per_block": blockread.segments_per_block(),
            "segment_bytes": blockread.SEGMENT_BYTES,
            "block_bytes": blockread.BLOCK_BYTES,
            "dest": [slot.as_dict() for slot in slots.values()],
            "segments": len(plan),
            "pending": len(self.pending()),
            "sample": {
                "segment": sample.as_dict() if sample else None,
                "request": sample_block,
                "fields": (blockread.parse_request(bytes.fromhex(sample_block))
                           if sample_block else None),
            },
            "capability": self.capability(),
        }

    def as_dict(self, with_data: bool = False) -> Dict[str, Any]:
        """结构化全量结果。"""
        return {
            "blocks": list(self.blocks),
            "dest": [slot.as_dict() for slot in self.layout().values()],
            "receipts": [item.as_dict(with_data=with_data)
                         for item in self.receipts],
            "evaluation": self.evaluate(),
        }

    def line(self) -> str:
        """一行结论摘要。"""
        result = self.evaluate()
        if not result["complete"]:
            gaps = sum(len(item) for item in result["missing"].values())
            return "未读全：还缺 %d 个区间，失败 %d 段" % (
                gaps, len(result["failures"]))
        if result["match"]:
            return "读全且匹配 state %d" % result["state"]
        return "读全但 FNV 不匹配任何已知 state"
