# -*- coding: utf-8 -*-
"""dispatch -- native dispatch: move the pointer slot, never touch the hook.

Why this layer exists: this kit spent a long time chasing "who bl's into
0x11CA5E4C0". Live testing killed that path -- in service mode nothing walks
that dispatch point, so the witness slot stays 0xFF no matter how many bytes
we write there.

The path that does work is different: point the dispatch pointer slot
0x11F60B908 at a function in RAM, then send the native console command
avio_lut_read_test. The firmware itself pushes control flow to whatever the
pointer names, the function branches back, and the return value is read out of
the STAT variable. That mechanism is alive on the real camera: a bare call
(pointer still stock) returns -10, pointing at 0x10F97C420 returns CPU
identity 1, and repeating it returns 1 again.

So activation no longer needs the wrapper/loader three-stage chain. It needs:
    1. point the slot at the helper
    2. issue avio_lut_read_test
    3. read the return value
    4. write the stock pointer back

Only step 4 must never be skipped: the slot survives power-off, so every error
path has to restore it.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Callable, List, Optional

from . import core

CORE_ADDRESS = 0x10F97C420
"""CPU identity reader. A bare call returns 1..4 and proves the path is live."""

DATA_SYNC_ADDRESS = 0x11CEF5AF0
"""Data cache sync. Expected return is 0."""

INSTR_SYNC_ADDRESS = 0x11CEF5C10
"""Instruction cache sync. Expected return is 0."""

RETURN64_ADDRESS = 0x10F9845F0
"""Stock landing point of the slot -- the do-nothing path. Bare call returns -10."""

SELECTOR_ADDRESS = 0x9340
"""USB selector halfword. 1 = console open, 0 = closed."""

SELECTOR_ON = 0x0001
SELECTOR_OFF = 0x0000

NATIVE_TIMEOUT = 60.0
"""Read budget for avio_lut_read_test; a flash helper runs for many seconds."""

SETTLE = 0.05
"""Pause between writing the slot and issuing the native call."""

NATIVE_RE = re.compile(r"S9_NATIVE_RESULT_(-?[0-9]+)")
INT_RE = re.compile(r"(-?[0-9]+)")


class DispatchError(core.PatchError):
    """Failure on the native dispatch path."""


@dataclass
class NativeResult:
    """Result of one native call."""

    value: Optional[int]
    text: str
    command: str

    @property
    def ok(self) -> bool:
        return self.value is not None

    def expect(self, wanted: int) -> "NativeResult":
        if self.value is None:
            raise DispatchError("native call returned no integer: %r" % self.text[:80])
        if self.value != wanted:
            raise DispatchError("native call returned %d, expected %d (%s)"
                                % (self.value, wanted, self.command))
        return self

    def as_dict(self) -> dict:
        return {"value": self.value, "command": self.command}


def parse_native(text: str) -> Optional[int]:
    """从 echo 应答里取出 STAT 值。

    应答形如 "echo ${_STAT}\r\n1\r\n\x1b[0m>"：第一行是回显、中间是值、末尾是
    提示符。不能整段扫数字——回显里的 0 会被先扫到，于是永远解析成 0。

    Args:
        text: 应答原文。

    Returns:
        整数，或 None。
    """
    hit = NATIVE_RE.search(text)
    if hit:
        return int(hit.group(1))
    for line in text.splitlines():
        if "_STAT" in line or "echo" in line:
            # 回显行必须整行丢掉：它带着命令原文，会污染后面的数字。
            continue
        token = line.replace("\x1b[0m", "").strip().lstrip(">").strip()
        if not token:
            continue
        if INT_RE.fullmatch(token):
            return int(token)
    return None
class Dispatch:
    """Pointer slot plus native calls. Every slot write goes through here."""

    def __init__(self, link, timeout: float = NATIVE_TIMEOUT,
                 log: Optional[Callable[[str], None]] = None) -> None:
        self.link = link
        self.timeout = timeout
        self.log = log or (lambda _text: None)
        self.history: List[int] = []
        self.original: Optional[int] = None

    def read_pointer(self) -> int:
        raw = self.link.dq_bytes(core.HOOK_CHAIN.pointer, core.POINTER_SLOT_BYTES)
        if len(raw) != core.POINTER_SLOT_BYTES:
            raise DispatchError("pointer slot returned %d bytes, need %d"
                                % (len(raw), core.POINTER_SLOT_BYTES))
        return int.from_bytes(raw, "little")

    def is_stock(self) -> bool:
        return self.read_pointer() == core.POINTER_STOCK_WORD

    def point(self, target: int, verify: bool = True) -> int:
        """Point the slot at target; return the previous value."""
        if not (core.RAM_WINDOW_LO <= target <= core.RAM_WINDOW_HI):
            raise DispatchError("target 0x%X outside RAM window 0x%X..0x%X"
                                % (target, core.RAM_WINDOW_LO, core.RAM_WINDOW_HI))
        if target % 4:
            raise DispatchError("target 0x%X is not 4-byte aligned" % target)
        before = self.read_pointer()
        if self.original is None:
            self.original = before
        self.history.append(before)
        self.link.eq_bytes(core.HOOK_CHAIN.pointer, target.to_bytes(8, "little"))
        if verify:
            for attempt in range(4):
                now = self.read_pointer()
                if now == target:
                    break
                if attempt == 3:
                    raise DispatchError("slot readback mismatch: wrote 0x%X read 0x%X"
                                        % (target, now))
                time.sleep(0.05)
        time.sleep(SETTLE)
        self.log("point 0x%X" % target)
        return before

    def restore(self) -> int:
        """Write the stock pointer back."""
        self.link.eq_bytes(core.HOOK_CHAIN.pointer, core.POINTER_STOCK_BYTES)
        for attempt in range(4):
            now = self.read_pointer()
            if now == core.POINTER_STOCK_WORD:
                return now
            if attempt == 3:
                raise DispatchError("slot restore failed: read 0x%X, stock is 0x%X"
                                    % (now, core.POINTER_STOCK_WORD))
            time.sleep(0.05)
        return self.read_pointer()

    def unwind(self) -> Optional[int]:
        """Put back the first value this instance saw written."""
        if not self.history:
            return None
        value = self.history[0]
        self.link.eq_bytes(core.HOOK_CHAIN.pointer, value.to_bytes(8, "little"))
        self.history = []
        return value

    def native(self, number: Optional[int] = None) -> NativeResult:
        """Issue one avio_lut_read_test and read the return value."""
        command = "avio_lut_read_test" if number is None else \
            "avio_lut_read_test %d" % number
        text = self.link.command(command, timeout=self.timeout)
        echo = self.link.command("echo $" + "{_STAT}", timeout=6.0)
        value = parse_native(echo)
        if value is None:
            value = parse_native(text)
        if value is not None and value >= 0x80000000:
            # STAT 是 32 位无符号打印的，-10 会回 4294967286。
            value -= 0x100000000
        self.log("native %s -> %s" % (command, value))
        return NativeResult(value, echo, command)

    def call(self, number: Optional[int] = None,
             expect: Optional[int] = None) -> NativeResult:
        result = self.native(number)
        if expect is not None:
            result.expect(expect)
        return result

    def sync(self) -> int:
        """Flip I/D cache; return the CPU identity."""
        self.point(CORE_ADDRESS)
        first = self.call().value
        if first is None or not (1 <= first <= 4):
            raise DispatchError("bad CPU identity: %r" % first)
        self.point(DATA_SYNC_ADDRESS)
        self.call(expect=0)
        self.point(INSTR_SYNC_ADDRESS)
        self.call(expect=0)
        self.point(CORE_ADDRESS)
        second = self.call().value
        if second != first:
            raise DispatchError("CPU identity moved during sync: %r -> %r"
                                % (first, second))
        # 真机上 sync 只是「探路 + 刷 cache」，结束时必须把指针还给原厂值，
        # 否则相机带着一个指向 CORE 的指针槽继续跑就是脏状态。
        self.restore()
        return first
    def read_words(self, address: int, count: int) -> List[int]:
        """读一段 RAM 当作 32 位字数组。

        链路上 dq 一次只回 16 字节，所以要按 16 字节拼。

        Args:
            address: 起始地址。
            count: 字数。

        Returns:
            字的列表。
        """
        raw = b""
        need = count * 4
        while len(raw) < need:
            raw += self.link.dq_bytes(address + len(raw), 16)
        return [int.from_bytes(raw[i * 4:i * 4 + 4], "little") for i in range(count)]

    def trace(self) -> dict:
        """读一次见证区与状态区，作为「谁被执行过」的证据。

        真机实测的判据：loader 被调用过，状态区首字就是 0x53394250（wrapper 写的
        标记）与 0x53395201（找不到卡上模块）；见证区全程 0xFF，因为那是持久化
        镜像用的槽，卡侧启动不会碰它。

        Returns:
            witness 4 字与 state 8 字的字典。
        """
        return {
            "witness": self.read_words(core.HOOK_CHAIN.witness, 4),
            "state": self.read_words(core.RECORD_STATE_BASE, 8),
        }
    def activate(self, helper: int = None, expect: int = None) -> dict:
        """激活：确认通路 → 指向 helper → 调一次 → 立刻回滚指针。

        真机已验证：指针指向 loader 再发原生调用，返回值就是 loader 的状态字
        （0x53395201），状态区首字变成 0x53394250（见 docs/56）。

        Args:
            helper: helper 入口；省略时只走 cache 同步那套（Core → DataSync
                → InstrSync），只证明通路是活的，不改任何持久状态。
            expect: 期望返回值，不给就不核对。

        Returns:
            identity / value / trace_before / trace_after / pointer 五项。

        Raises:
            DispatchError: 通路验证失败，或返回值不符。
        """
        before = self.trace()
        identity = self.sync()
        result = None
        try:
            if helper is not None:
                self.point(helper)
                result = self.call(expect=expect)
        finally:
            self.restore()
        after = self.trace()
        return {
            "identity": identity,
            "value": None if result is None else result.value,
            "trace_before": before,
            "trace_after": after,
            "pointer": self.read_pointer(),
        }
    def selector(self) -> int:
        """读选择子：0x0001 表示已经选通，0x0000 表示关闭。

        真机上这个寄存器就是 0x9340，read_ow 只能读 0x9xxx 段。
        """
        return self.link.read_ow(SELECTOR_ADDRESS)

    def selector_off(self) -> int:
        """Zero the selector and confirm it."""
        now = self.selector()
        if now not in (SELECTOR_OFF, SELECTOR_ON):
            raise DispatchError("selector in unexpected state 0x%04X" % now)
        if now == SELECTOR_ON:
            # 真机实现是 write_ow(value, address)：console.SerialLink 与
            # flashproxy 的链接都是值在前、地址在后。这里必须用关键字实参，
            # 否则会把地址当成值写出去（写 0x9340 到选择子 0，再回读 1 报错）。
            self.link.write_ow(value=SELECTOR_OFF, address=SELECTOR_ADDRESS)
        after = self.selector()
        if after != SELECTOR_OFF:
            raise DispatchError("selector did not clear: read 0x%04X" % after)
        return after
