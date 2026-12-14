# -*- coding: utf-8 -*-
"""inmcu -- 机内持久化模块的执行器：从主机侧把卡模块唤起来做事。

与 persist.PersistExecutor 的关系是「同一件事的两种通路」：

* persist.PersistExecutor 直接调后端的 write_sector / read_sector，靠主机侧
  的串口把 512 字节送进相机再写 flash。这条路已经在用，缺点是每次传输都要
  经过串口的 128 字节块，速率上限约 3 KB/s。
* 本模块走机内：先把待写数据放到 RAM 可写窗口里，再把一个 24 字节请求块
  写进 STATE 区（0x11E5AAA00），然后让相机自己去执行 S9PERS 卡模块。模块
  自己调固件写 API、自己读回比对、自己填 16 字记录。主机只负责收结果。

请求块布局（与 kit/s9mod/arm/persist/codex_persist.py 的 REQUEST_WORDS 同源）::

    +0x00 u32 stepID
    +0x04 u32 扇区地址（七个白名单之一）
    +0x08 u64 源指针（RAM 窗口内的待写数据）

执行完之后主机读回 16 字记录与见证槽，判定四件事：模块是否跑过（见证槽）、
写 API 是否成功（STATE[11]）、记录是否闭合（STATE[0]/[13]）、失败码是什么
（STATE[3]）。四件事都过了才算这一步落地。
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence

from . import core, flash, ram
from .arm.persist import codex_persist

__all__ = [
    "InMcuError",
    "Request",
    "InMcuResult",
    "STAGE_BASE",
    "REQUEST_ADDR",
    "WITNESS_ADDR",
    "InMcuRunner",
    "request_bytes",
    "result_from_words",
]

STAGE_BASE = 0x11F600000
"""待写数据的暂存区基址。

为什么挑这里：0x11F6xxxxx 落在 RAM 可写窗口 0x10F926000..0x120000000 之内，
又不与分派槽（0x11F60B908）、STATE（0x11E5AAA00）、见证槽（0x11E5AA800）
以及原点下载区（0x11F959xxx）重叠。每个请求独占一个 512 字节的页。
"""

REQUEST_ADDR = core.RECORD_STATE_BASE
"""请求块借用 STATE 区头 24 字节；模块执行完会把这 24 字节覆盖成记录。"""

WITNESS_ADDR = core.HOOK_CHAIN.witness
"""见证槽地址。"""


class InMcuError(core.PatchError):
    """机内执行失败。"""


@dataclass(frozen=True)
class Request:
    """一次机内写入请求。

    Attributes:
        step: 对应的持久化步骤（决定 stepID 与目标扇区）。
        stage: 待写数据在暂存区里的地址。
        sector: 目标扇区地址。
        length: 字节数，恒为 512。
    """

    step: core.FlashStep
    stage: int
    sector: int
    length: int = core.FLASH_SECTOR_BYTES
    action: str = "write"
    """"write" 走记录链，"read" 只回数据不碰记录。"""

    def as_dict(self) -> Dict[str, object]:
        """转成可序列化字典。

        Returns:
            含 step / stage / sector / length 的字典。
        """
        return {
            "step": self.step.as_dict(),
            "stage": "0x%08X" % self.stage,
            "sector": "0x%08X" % self.sector,
            "length": self.length,
            "action": self.action,
        }


@dataclass
class InMcuResult:
    """一次机内执行的可核对结果。

    Attributes:
        request: 原始请求。
        witness: 见证槽读回值。
        words: 16 字记录（模块写完之后的样子）。
        problems: 不一致项；空列表表示全部核对通过。
    """

    request: Request
    witness: int
    words: Sequence[int]
    problems: List[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        """是否全部核对通过。

        Returns:
            没有 problems 即为真。
        """
        return not self.problems

    @property
    def status(self) -> int:
        """模块回报的失败码（STATE[3]）。

        Returns:
            有符号 32 位整数；成功为 0。
        """
        if len(self.words) < 4:
            return -1
        value = int(self.words[3]) & 0xFFFFFFFF
        return value - 0x100000000 if value & 0x80000000 else value

    def as_dict(self) -> Dict[str, object]:
        """转成可序列化字典。

        Returns:
            含请求、见证、记录与问题的字典。
        """
        return {
            "request": self.request.as_dict(),
            "witness": self.witness,
            "words": [int(word) & 0xFFFFFFFF for word in self.words],
            "status": self.status,
            "problems": list(self.problems),
            "ok": self.ok,
        }

    def line(self) -> str:
        """一行摘要，供 s9 命令直接打印。

        Returns:
            单行文本。
        """
        head = "inmcu %-10s 0x%08X" % (
            "%s-%d" % (self.request.step.kind, self.request.step.number),
            self.request.sector)
        if self.ok:
            return head + "  见证 0x%08X  记录已闭合" % self.witness
        return head + "  失败：%s" % ("; ".join(self.problems))


def request_bytes(request: Request) -> bytes:
    """把请求编码成 24 字节。

    Args:
        request: 请求。

    Returns:
        24 字节小端。

    Raises:
        InMcuError: 扇区地址不在白名单。
    """
    core.assert_sector_allowed(request.sector)
    return struct.pack("<IIQ", request.step.step_id & 0xFFFFFFFF,
                       request.sector & 0xFFFFFFFF, request.stage)


def result_from_words(request: Request, witness: int,
                      words: Sequence[int]) -> InMcuResult:
    """按四重证据判定一次执行。

    Args:
        request: 原始请求。
        witness: 见证槽读回值。
        words: 16 字记录。

    Returns:
        InMcuResult。
    """
    problems: List[str] = []
    if witness != 1:
        problems.append("见证槽为 0x%08X，模块没有走到成功路径" % witness)
    if len(words) != core.RECORD_WORDS:
        problems.append("记录长度应为 %d，实际 %d"
                        % (core.RECORD_WORDS, len(words)))
        return InMcuResult(request, witness, words, problems)
    head = int(words[0]) & 0xFFFFFFFF
    tail = int(words[13]) & 0xFFFFFFFF
    status = int(words[3]) & 0xFFFFFFFF
    api = int(words[11]) & 0xFFFFFFFF
    if head != core.RECORD_MAGIC_WRITE:
        problems.append("记录首字 0x%08X 不是 S9NW" % head)
    if tail != core.RECORD_MAGIC_END:
        problems.append("记录尾针 0x%08X 不是 S9NE" % tail)
    if int(words[1]) & 0xFFFFFFFF != request.step.step_id & 0xFFFFFFFF:
        problems.append("记录 stepID 0x%08X 与请求 0x%08X 不符"
                        % (int(words[1]) & 0xFFFFFFFF,
                           request.step.step_id & 0xFFFFFFFF))
    if status != 0:
        problems.append("模块回报失败码 %d" % (status - 0x100000000
                                          if status & 0x80000000 else status))
    if api != 0:
        problems.append("固件写 API 返回 0x%08X" % api)
    return InMcuResult(request, witness, words, problems)


class InMcuRunner:
    """把持久化步骤交给机内模块执行。

    执行器只认两件事：往 RAM 写、从 RAM 读。flash 的写入是相机自己在做，主机
    不碰 flash，所以这个类在一次请求里对 flash 的读写次数恒为 0。

    Attributes:
        link: 具备 dq_bytes / eq_bytes 的链路（模拟相机或串口链路）。
        base: 暂存区基址，默认 STAGE_BASE。
    """

    def __init__(self, link: Any, base: int = STAGE_BASE) -> None:
        """构造执行器。

        Args:
            link: 链路对象。
            base: 暂存区基址。
        """
        self.link = link
        self.base = base

    # ---- 基础读写

    def _read(self, addr: int, length: int) -> bytes:
        """从 RAM 读一段。

        Args:
            addr: 起始地址。
            length: 字节数。

        Returns:
            读到的字节。
        """
        return self.link.dq_bytes(addr, length)

    def _write(self, addr: int, data: bytes) -> None:
        """往 RAM 写一段。

        Args:
            addr: 起始地址。
            data: 字节。
        """
        self.link.eq_bytes(addr, data)

    # ---- 暂存与请求

    def stage(self, request: Request, image: bytes) -> None:
        """把待写扇区镜像放进暂存区。

        Args:
            request: 请求。
            image: 512 字节镜像。

        Raises:
            InMcuError: 长度不对，或暂存区越出 RAM 窗口。
        """
        if len(image) != request.length:
            raise InMcuError("镜像应为 %d 字节，实际 %d"
                             % (request.length, len(image)))
        if request.stage < core.RAM_WINDOW_LO or request.stage + request.length > core.RAM_WINDOW_HI:
            raise InMcuError("暂存区 0x%08X 越出 RAM 窗口" % request.stage)
        self._write(request.stage, image)

    def stage_for(self, index: int) -> int:
        """第 index 个请求的暂存地址。

        Args:
            index: 请求序号（0 起）。

        Returns:
            512 对齐的暂存地址。
        """
        return self.base + index * core.FLASH_SECTOR_BYTES

    def trigger(self, request: Request) -> None:
        """请机内模块执行一次已发布的请求。

        真机上这一步由固件分派钩子完成（每帧调一次卡模块入口）。模拟环境里
        后端自己实现了同一套语义（sim.FakeCamera.execute_request），主机只需
        点名说「该跑了」。后端两个都没有就说明这条通路不可用——不做静默兜底，
        否则模拟环境会假装成功。

        Args:
            request: 已发布的请求。

        Raises:
            InMcuError: 后端不支持机内通路。
        """
        hook = getattr(self.link, "execute_request", None)
        if hook is None:
            # 会话开在 SerialLink 上时，真正的后端挂在 link.flash 上。
            inner = getattr(self.link, "flash", None)
            hook = getattr(inner, "execute_request", None) if inner else None
        if hook is None:
            raise InMcuError(
                "后端不支持机内通路：需要 execute_request()（模拟器）"
                "或真机上的分派钩子")
        hook()

    def clear_witness(self, length: int = 8) -> None:
        """把见证槽开头 length 字节清零。

        清见证槽这一步是必需的：模块成功时才写回执，如果不清，上一次的回执会让
        这一次的失败看起来像成功。

        Args:
            length: 清零字节数，必须是正的 8 字节倍数。

        Raises:
            InMcuError: 长度不是正的 8 字节倍数。
        """
        if length <= 0 or length % 8:
            raise InMcuError("见证槽清理长度必须是正的 8 字节倍数：%r"
                             % (length,))
        if length == 8:
            self._write(WITNESS_ADDR, ram.qword_bytes(0))
            return
        self._write(WITNESS_ADDR, b"\x00" * length)

    def publish_block(self, block: bytes, address: int = REQUEST_ADDR,
                      clear: bool = True, witness_bytes: int = 8) -> int:
        """把一个已经编好的请求块**整块原样**写进内存。

        与 publish() 的分工：publish() 服务既有的 16 字节写扇区请求（<IIQ>，
        历史行为是再补 8 个零字节凑成 24），本方法服务任意 8 字节倍数的请求块
        ——24 字节的读块请求（blockread.request_bytes）必须一个字节不差地落地，
        既不能被截成 16，也不能被补零改写。

        Args:
            block: 请求块字节；长度必须是 8 的倍数。
            address: 写入地址，默认 STATE 区头（REQUEST_ADDR）。
            clear: 写之前是否清见证槽。
            witness_bytes: 清见证槽的字节数（读块回执占 +0x00..+0x0C，需 16）。

        Returns:
            写入的字节数。

        Raises:
            InMcuError: 请求块为空或长度不是 8 的倍数。
        """
        payload = bytes(block)
        if not payload:
            raise InMcuError("请求块不能为空")
        if len(payload) % 8:
            raise InMcuError("请求块长度必须是 8 字节倍数，实际 %d"
                             % len(payload))
        if clear:
            self.clear_witness(witness_bytes)
        self._write(address, payload)
        return len(payload)

    def publish(self, request: Request) -> None:
        """把请求块写进 STATE 区头 24 字节，并清见证槽。

        清见证槽这一步是必需的：模块成功时才写 1，如果不清，上一次的 1 会让
        这一次的失败看起来像成功。

        既有行为保持不变：16 字节的 <IIQ> 请求块后面补 8 个零字节，凑满 24
        字节再写。读块请求请走 publish_block()，那里不做任何补零。

        Args:
            request: 请求。
        """
        self.clear_witness()
        block = request_bytes(request)
        self._write(REQUEST_ADDR, block + b"\x00" * max(0, 8 - len(block) % 8))

    def harvest(self, request: Request) -> InMcuResult:
        """读回见证槽与 16 字记录并判定。

        Args:
            request: 原始请求。

        Returns:
            InMcuResult。
        """
        witness = struct.unpack("<Q", self._read(WITNESS_ADDR, 8))[0] & 0xFFFFFFFF
        raw = self._read(REQUEST_ADDR, core.RECORD_WORDS * 4)
        words = list(struct.unpack("<%dI" % core.RECORD_WORDS, raw))
        return result_from_words(request, witness, words)

    # ---- 面向计划

    def run_plan(self, plan: flash.StepPlan,
                 index: int = 0) -> InMcuResult:
        """执行一个步骤计划。

        Args:
            plan: 步骤计划（带镜像与记录）。
            index: 暂存槽号。

        Returns:
            InMcuResult。
        """
        request = Request(step=plan.step, stage=self.stage_for(index),
                          sector=plan.step.sector.address)
        self.stage(request, plan.image.data)
        self.publish(request)
        self.trigger(request)
        return self.harvest(request)

    def run(self, plans: Sequence[flash.StepPlan]) -> List[InMcuResult]:
        """按顺序执行一串计划，遇到失败就停。

        Args:
            plans: 计划序列。

        Returns:
            已执行的结果列表（可能短于输入）。
        """
        results: List[InMcuResult] = []
        for index, plan in enumerate(plans):
            result = self.run_plan(plan, index % 8)
            results.append(result)
            if not result.ok:
                break
        return results
