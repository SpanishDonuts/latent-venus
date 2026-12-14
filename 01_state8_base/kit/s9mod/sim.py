# -*- coding: utf-8 -*-
"""sim -- offline camera stand-in.

FakeCamera answers the console protocol without hardware: dq/eq/echo/version, a
sparse RAM map that reads as zero where nothing was written, the EEPROM guard, the
RAM window guard, and a firmware gate that refuses traffic when the announced
version is not the supported one.

It matches ConsoleLinkProtocol, so ram.RamSession drives it unchanged. Fault
injection is deliberate: the point of simulating here is to make failure paths
reachable offline, so readback corruption, dropped writes and timeouts are all
switchable.
"""
from __future__ import annotations

import struct
from typing import Dict, List, Optional, Tuple

from . import core

__all__ = [
    "SimError",
    "SimForbiddenError",
    "SimFirmwareError",
    "SimTimeoutError",
    "FaultInjector",
    "FakeCamera",
    "PROMPT",
]

PROMPT = "> "
"""Prompt printed before every reply, as the real console does."""


class SimError(Exception):
    """Base class for simulator-side failures."""


class SimForbiddenError(SimError):
    """The simulated camera refused an EEPROM or out-of-window access."""


class SimFirmwareError(SimError):
    """The simulated camera runs a firmware this project does not support."""


class SimTimeoutError(SimError):
    """The simulated camera did not answer."""


class FaultInjector(object):
    """Switches that make the simulator misbehave on purpose.

    Attributes:
        corrupt_reads: Addresses whose read-back keeps returning the stale value.
        drop_writes: Addresses whose write is accepted then discarded.
        timeout_commands: Command names that answer with a timeout.
        echo_mismatch: When true, replies omit the echoed command.
        firmware: Firmware string announced by version.
    """

    def __init__(self) -> None:
        """Start with every fault off."""
        self.corrupt_reads: List[int] = []
        self.drop_writes: List[int] = []
        self.timeout_commands: List[str] = []
        self.echo_mismatch: bool = False
        self.firmware: str = core.FIRMWARE

    def clear(self) -> None:
        """Turn every fault off again."""
        self.corrupt_reads = []
        self.drop_writes = []
        self.timeout_commands = []
        self.echo_mismatch = False
        self.firmware = core.FIRMWARE

    def corrupt(self, addr: int) -> "FaultInjector":
        """Make reads of addr return the stale value after a write.

        Args:
            addr: Address to corrupt.

        Returns:
            self, for chaining.
        """
        if addr not in self.corrupt_reads:
            self.corrupt_reads.append(addr)
        return self

    def drop(self, addr: int) -> "FaultInjector":
        """Silently discard writes to addr.

        Args:
            addr: Address to drop.

        Returns:
            self, for chaining.
        """
        if addr not in self.drop_writes:
            self.drop_writes.append(addr)
        return self

    def timeout(self, command: str) -> "FaultInjector":
        """Make one command name time out.

        Args:
            command: Command name, first token only.

        Returns:
            self, for chaining.
        """
        if command not in self.timeout_commands:
            self.timeout_commands.append(command)
        return self

    def __repr__(self) -> str:
        """Compact identity for logs."""
        return ("FaultInjector(corrupt=%d, drop=%d, timeout=%d, echo_mismatch=%s, "
                "firmware=%r)") % (len(self.corrupt_reads),
                                   len(self.drop_writes),
                                   len(self.timeout_commands),
                                   self.echo_mismatch, self.firmware)


SIM_HELPER_RETURN = 6

TRAMP_ARGS = (0x11223344, 0x55667788, 0x0000000A, 0x00000003)
"""模拟器调蹦床时塞进 w0..w3 的四个实参（测试里钉死的就是这组值）。

真机上 avio_lut_read_test 传给被调函数的实参由固件决定，这里没法知道；模拟器
只负责「把一组固定实参如实传进去，并让蹦床把它们写进见证区」，这样主机侧才能
用同一组值去核对见证区。
"""

TRAMP_STACK = 0x11F100000
"""蹦床执行时的 sp 初值（与 a64sim.run_module 的取值一致）。"""

TRAMP_LIMIT = 100000
"""单次蹦床执行的指令上限，防死循环。"""

_HOOK_MACHINE_CLASS = None
"""a64sim.Machine 的子类缓存（首次用到时才建，避免无谓的导入）。"""


def _hook_machine(rows, memory, hooks=None):
    """建一台能跑机内读块蹦床的 a64sim 机器。

    a64sim.Machine 本身不支持 ldp/stp、不支持寄存器偏移寻址，blr 也只允许跳回
    指令序列内部；机内读块蹦床三样都要用（拷贝用 ldp/stp，FNV 用 [x26, x10]，
    读 flash 用 blr x9 跳固件 API）。这里不改 a64sim，只派生一个子类补齐这三件事：

    - `_address`：偏移不是 `#imm` 时按寄存器当前值算；
    - `step`：补 ldp/stp（两条 8 字节读写）；
    - `_jump_absolute`：目标命中已登记的原生钩子时调用钩子，把返回值放进 x0，
      再按 x30 返回到指令序列里。

    Args:
        rows: card.disassemble() 的结果。
        memory: a64sim.Memory。
        hooks: {地址: callable(machine) -> w0}。

    Returns:
        HookMachine 实例。
    """
    global _HOOK_MACHINE_CLASS
    if _HOOK_MACHINE_CLASS is None:
        from . import a64sim

        class HookMachine(a64sim.Machine):
            """a64sim.Machine + ldp/stp + 寄存器偏移 + 原生钩子。"""

            def __init__(self, rows, mem=None, hooks=None):
                super().__init__(rows, mem)
                self.hooks = dict(hooks or {})

            def _address(self, ops):
                text = " ".join(part.strip() for part in ops).replace(",", " ")
                start = text.find("[")
                end = text.rfind("]")
                inner = text[start + 1:end] if start >= 0 and end > start else text
                parts = [item for item in inner.split() if item]
                base_text = parts[0]
                offset = 0
                if len(parts) > 1:
                    if parts[1].startswith("#"):
                        offset = a64sim._num(parts[1])
                    else:
                        offset = self.get(a64sim._reg(parts[1]))
                return base_text, offset

            def _jump_absolute(self, target):
                hook = self.hooks.get(int(target))
                if hook is None:
                    return super()._jump_absolute(target)
                self.put(0, int(hook(self)) & 0xFFFFFFFFFFFFFFFF)
                return_address = self.regs[30]
                if return_address not in self.by_pc:
                    raise a64sim.A64Error(
                        "blr 返回地址 0x%X 不在指令序列里" % return_address)
                self.pc = self.by_pc[return_address]

            def step(self, mnemonic, operands, address):
                name = (mnemonic or "").lower()
                if name in ("ldp", "stp"):
                    ops = [item.strip() for item in (operands or "").split(",")
                           if item.strip()]
                    if len(ops) < 3:
                        raise a64sim.A64Error(
                            "不支持的指令 %r %r" % (mnemonic, operands))
                    first = a64sim._reg(ops[0])
                    second = a64sim._reg(ops[1])
                    base_text, offset = self._address(ops[2:])
                    addr = (self.get(a64sim._reg(base_text)) + offset) & 0xFFFFFFFFFFFFFFFF
                    if name == "ldp":
                        self.put(first, self.mem.read(addr, 8))
                        self.put(second, self.mem.read(addr + 8, 8))
                    else:
                        self.mem.write(addr, 8, self.get(first))
                        self.mem.write(addr + 8, 8, self.get(second))
                    self.pc += 1
                    return False
                return super().step(mnemonic, operands, address)

        _HOOK_MACHINE_CLASS = HookMachine
    return _HOOK_MACHINE_CLASS(rows, memory, hooks)


class FakeCamera(object):
    """In-process imitation of the camera console.

    Attributes:
        memory: Sparse map of qwords, keyed by address.
        stale: Values frozen by the corrupt-read fault, keyed by address.
        faults: FaultInjector controlling deliberate failures.
        history: Every (command, reply) pair in order, for assertions.
        opened: True between open() and close().
        sync_count: How many times sync() ran.
        writes: Addresses written, in order.
        reads: Addresses read, in order.
    """

    def __init__(self, firmware: str = core.FIRMWARE,
                 faults: Optional[FaultInjector] = None,
                 base_image: Optional[bytes] = None,
                 base_addr: int = 0) -> None:
        """Build the simulated camera.

        Args:
            firmware: Firmware string to announce.
            faults: Injector to use; a fresh one when omitted.
            base_image: Optional bytes preloaded so reads return real content.
            base_addr: Address base_image starts at; defaults to the p05 base.
        """
        self.faults = faults if faults is not None else FaultInjector()
        self.faults.firmware = firmware
        self.memory: Dict[int, int] = {}
        self.stale: Dict[int, int] = {}
        self.selection_words: Dict[int, int] = {}
        self.history: List[Tuple[str, str]] = []
        self.opened = False
        self.sync_count = 0
        self.writes: List[int] = []
        self.reads: List[int] = []
        self.trampolines: Dict[int, int] = {}
        self.tramp_runs: List[Dict[str, object]] = []
        self.native_hooks: Dict[int, object] = {}
        # 原厂 RAM 快照：分派指针槽与入口的第一条指令。真机上这两处关机后仍在，
        # 模拟器不预置就会让「指针是原厂值」这类判定永远为假。
        chain = core.HOOK_CHAIN
        self.memory[chain.pointer] = core.POINTER_STOCK_WORD
        entry_word = int.from_bytes(core.ENTRY_STOCK_BYTES[:8], "little")
        self.memory[chain.entry] = entry_word
        if base_image:
            start = base_addr or core.PARTITIONS["p05"].base_va
            for addr, value in core.iter_qwords(start, base_image):
                self.memory[addr] = value

    # ---- flash 后端（持久化链在模拟环境里的落点）

    def _flash_blocks(self) -> List[bytearray]:
        """惰性初始化三块 128 KiB 内容。

        Returns:
            三块字节数组，初始全 0xFF（与擦除态一致）。
        """
        existing = getattr(self, "_flash", None)
        if existing is None:
            existing = [bytearray([0xFF]) * core.PERSISTENT_BLOCK_SIZE
                        for _ in core.PERSISTENT_BLOCKS]
            self._flash = existing
            self._flash_record = [0] * core.RECORD_WORDS
        return existing

    def _flash_locate(self, address: int) -> Tuple[int, int]:
        """地址 -> (块号, 块内偏移)。

        Args:
            address: 绝对地址。

        Returns:
            块号与块内偏移。

        Raises:
            RangeError: 地址不在任何持久化块内。
        """
        for index, base in enumerate(core.PERSISTENT_BLOCKS):
            if base <= address < base + core.PERSISTENT_BLOCK_SIZE:
                return index, address - base
        raise core.RangeError("地址 0x%08X 不在持久化块内" % address)

    def read_sector(self, address: int, length: int) -> bytes:
        """读一个扇区。

        Args:
            address: 扇区地址。
            length: 字节数。

        Returns:
            读到的内容。
        """
        index, offset = self._flash_locate(address)
        blocks = self._flash_blocks()
        return bytes(blocks[index][offset:offset + length])

    def write_sector(self, address: int, data: bytes) -> None:
        """写一个扇区。

        Args:
            address: 扇区地址。
            data: 内容。

        Raises:
            RangeError: 地址不在白名单里。
        """
        core.assert_sector_allowed(address)
        index, offset = self._flash_locate(address)
        blocks = self._flash_blocks()
        blocks[index][offset:offset + len(data)] = data

    def read_block(self, address: int, length: int) -> bytes:
        """按块读。

        Args:
            address: 块基址。
            length: 字节数。

        Returns:
            读到的内容。
        """
        index, offset = self._flash_locate(address)
        return bytes(self._flash_blocks()[index][offset:offset + length])

    def read_state(self) -> Tuple[int, ...]:
        """读 16 字 STATE 记录。

        Returns:
            16 个字。
        """
        self._flash_blocks()
        staged = self._flash_read_bytes(core.RECORD_STATE_BASE,
                                        core.RECORD_WORDS * 4)
        if any(byte for byte in staged):
            return tuple(struct.unpack("<%dI" % core.RECORD_WORDS, staged))
        return tuple(getattr(self, "_flash_record", [0] * core.RECORD_WORDS))

    def set_state(self, words: Sequence[int]) -> None:
        """写 16 字 STATE 记录（模拟固件写 API 的副作用）。

        Args:
            words: 16 个字。
        """
        self._flash_blocks()
        self._flash_record = [int(word) & 0xFFFFFFFF for word in words]
        # STATE 区在真机上就是线性内存：主机写记录、模块读记录走的是同一个
        # 地址空间。模拟器里也把这份字节同步进 memory，否则「写入的记录」与
        # 「读回看到的记录」会分裂成两份互不相干的数据。
        raw = struct.pack("<%dI" % core.RECORD_WORDS, *self._flash_record)
        # memory 是按 qword 索引的：字节要按所在 qword 的位移拼进去，不能
        # 一个字节一个 memory[k]（那样四个字节会挤在同一个 qword 的高低位上）。
        for offset, byte in enumerate(raw):
            address = core.RECORD_STATE_BASE + offset
            index = address - (address % 8)
            shift = 8 * (address % 8)
            word = self.memory.get(index, 0) & ~(0xFF << shift)
            self.memory[index] = word | ((byte & 0xFF) << shift)

    # ---- 机内通路：模拟 S9PERS 卡模块的执行语义

    def execute_request(self) -> None:
        """执行一次机内请求（模拟 S9PERS 模块跑了一遍）。

        模块在真机上的行为：读 STATE 头 16 字节当请求 → 校验扇区白名单与源指针
        → 调固件 flash 写 API 写 512 字节 → 读回逐字节比对 → 填 64 字节记录 →
        写见证槽。模拟器必须给出同样的可核对结果，否则 host 侧的判定逻辑在
        模拟环境里测不出真伪。

        请求块布局（与 inmcu.request_bytes 同源）：+0x00 u32 stepID、
        +0x04 u32 扇区地址、+0x08 u64 源指针。
        """
        from . import inmcu as _inmcu

        blocks = self._flash_blocks()
        # 请求由主机先写进 STATE 头：真机上那是线性内存，模拟器里落到
        # _flash_record（set_state）或 memory dict，两种都要能取到。
        staged = self._flash_read_bytes(core.RECORD_STATE_BASE,
                                        core.RECORD_WORDS * 4)
        if any(byte for byte in staged):
            words = list(struct.unpack("<%dI" % core.RECORD_WORDS, staged))
        else:
            words = [int(word) & 0xFFFFFFFF
                 for word in getattr(self, "_flash_record",
                                     [0] * core.RECORD_WORDS)]
        step_id, sector = words[0], words[1]
        source = (words[2] | (words[3] << 32)) & 0xFFFFFFFFFFFFFFFF
        record = [0] * core.RECORD_WORDS
        # S9NW / S9NE 这类魔数超过 32 位；struct 按 <I 打包会截断，必须整字保留。
        record[0] = core.RECORD_MAGIC_WRITE
        record[1] = step_id
        record[2] = 2
        status = 0
        if sector not in [item.address for item in core.FLASH_SECTORS]:
            status = (-0x65) & 0xFFFFFFFF
        elif not (core.RAM_WINDOW_LO <= source < core.RAM_WINDOW_HI):
            status = (-0x6F) & 0xFFFFFFFF
        else:
            index, offset = self._flash_locate(sector)
            payload = self._flash_source_bytes(source)
            blocks[index][offset:offset + core.FLASH_SECTOR_BYTES] = payload
            back = bytes(blocks[index][offset:offset + core.FLASH_SECTOR_BYTES])
            status = 0 if back == payload else (-0x72) & 0xFFFFFFFF
            record[2] = 4 if status == 0 else 2
        record[3] = status
        record[11] = status
        record[13] = core.RECORD_MAGIC_END
        record[5] = core.RECORD_MAGIC_END
        self.set_state(record)
        self.memory[_inmcu.WITNESS_ADDR & ~7] = 1 if status == 0 else 0

    def dq_bytes(self, address: int, length: int) -> bytes:
        """按字节读线性内存（机内通路的暂存区与请求块都走这里）。

        Args:
            address: 起始地址。
            length: 字节数。

        Returns:
            字节串。
        """
        return self._flash_read_bytes(address, length)

    def eq_bytes(self, address: int, data: bytes) -> None:
        """按字节写线性内存。

        Args:
            address: 起始地址。
            data: 字节串。
        """
        for offset, byte in enumerate(data):
            self.memory[address + offset] = byte & 0xFF

    def _flash_read_bytes(self, address: int, length: int) -> bytes:
        """从内存模型读一段字节（模拟器没有真正的线性内存）。

        Args:
            address: 起始地址。
            length: 字节数。

        Returns:
            字节串。
        """
        out = bytearray()
        for addr in range(address, address + length):
            word = self.memory.get(addr - (addr % 8), 0)
            out.append((word >> (8 * (addr % 8))) & 0xFF)
        return bytes(out)

    def _flash_source_bytes(self, source: int) -> bytes:
        """从暂存区取 512 字节待写镜像。

        Args:
            source: RAM 源指针。

        Returns:
            512 字节；不足处以 0 补齐。
        """
        out = bytearray(self._flash_read_bytes(source, core.FLASH_SECTOR_BYTES))
        if len(out) < core.FLASH_SECTOR_BYTES:
            out.extend(b"\x00" * (core.FLASH_SECTOR_BYTES - len(out)))
        return bytes(out[:core.FLASH_SECTOR_BYTES])

    def open(self) -> None:
        """Pretend to open the port."""
        self.opened = True

    def close(self) -> None:
        """Pretend to close the port."""
        self.opened = False

    def sync(self, rounds: int = 3, pause: float = 0.3) -> None:
        """Count a resync; there is no buffer to drain.

        Args:
            rounds: Accepted for signature compatibility.
            pause: Accepted for signature compatibility.
        """
        del rounds, pause
        self.sync_count += 1

    def _natives(self) -> None:
        """让模拟器真的走一遍分派：按指针槽跳到 helper，把返回值放进 STAT。

        真机上 avio_lut_read_test 会读指针槽、跳到目标、把模型接口返回的整数
        留在 STAT 里。这里照同一语义做，否则 activate 在模拟环境里验证不了
        任何东西（早先版本无脑回 0，CPU identity 永远是 0）。

        返回值表：入口原厂 → -10；CORE → 1；DATA_SYNC / INSTR_SYNC → 0；
        自己的 helper → SIM_HELPER_RETURN；其它地址 → -10。
        """
        from . import dispatch as _dispatch
        slot = core.HOOK_CHAIN.pointer
        raw = self.dq_bytes(slot, 8)
        target = int.from_bytes(raw, "little")
        helpers = (core.HOOK_CHAIN.loader, core.HOOK_CHAIN.wrapper)
        if target == core.POINTER_STOCK_WORD:
            self._stat = (-10) & 0xFFFFFFFF
        elif target == _dispatch.CORE_ADDRESS:
            self._stat = 1
        elif target in (_dispatch.DATA_SYNC_ADDRESS,
                        _dispatch.INSTR_SYNC_ADDRESS):
            self._stat = 0
        elif target in helpers:
            self._stat = SIM_HELPER_RETURN
        elif target in self.trampolines:
            self._stat = self._run_tramp(target,
                                         self.trampolines[target]) & 0xFFFFFFFF
        else:
            self._stat = (-10) & 0xFFFFFFFF

    def register_trampoline(self, entry: int, length: int) -> None:
        """登记一段「指针槽指过来就要真的执行」的 RAM 代码。

        只有登记过的入口才会被解释执行；其余未知地址照旧回 -10，这样既不会
        误伤既有的分派测试，也不会让一个从没写过的地址被当成代码乱跑。

        Args:
            entry: 入口地址（8 字节对齐）。
            length: 代码字节数。

        Raises:
            SimError: 地址未对齐或长度非正。
        """
        if entry % 8:
            raise SimError("蹦床入口 0x%X 不是 8 字节对齐" % entry)
        if length <= 0:
            raise SimError("蹦床长度必须为正，得到 %d" % length)
        self.trampolines[entry] = length

    def register_native_hook(self, address: int, hook) -> None:
        """登记一个固件 API 的替身，蹦床 blr 过去时由它应答。

        机内读块蹦床靠 blr 跳固件的 flash 读 API，模拟器里没有那段固件，就用
        钩子顶上：钩子拿到机器（可读 x0..x2、可写 self.mem），返回 w0。

        Args:
            address: 被替身的 API 地址。
            hook: callable(machine) -> int。

        Raises:
            SimError: 地址不是正整数，或钩子不可调用。
        """
        if not isinstance(address, int) or address <= 0:
            raise SimError("原生钩子地址必须为正整数，得到 %r" % (address,))
        if not callable(hook):
            raise SimError("原生钩子 0x%X 不可调用" % address)
        self.native_hooks[address] = hook

    def _tramp_bytes(self, entry: int, length: int) -> bytes:
        """从模拟 RAM 里取出蹦床字节。

        Args:
            entry: 入口地址。
            length: 字节数。

        Returns:
            机器码（不足的部分按 0 补齐到 8 的倍数）。
        """
        padded = (length + 7) // 8 * 8
        out = bytearray()
        for offset in range(0, padded, 8):
            out.extend(struct.pack("<Q", self._read_qword(entry + offset)))
        return bytes(out[:length])

    def _run_tramp(self, entry: int, length: int) -> int:
        """真的执行这段 ARM64 字节，返回 w0。

        整块模拟 RAM 先灌进 a64sim 的稀疏内存，跑完再把变了的 qword 写回，
        所以蹦床对见证区的写入是「可见」的——主机侧随后 dq 读到的就是真值。

        Args:
            entry: 入口地址。
            length: 代码字节数。

        Returns:
            被调函数 ret 时的 w0。

        Raises:
            SimError: 解释器不支持蹦床里的指令，或执行没跑完。
        """
        from . import a64sim, card

        body = self._tramp_bytes(entry, length)
        rows = card.disassemble(body, base=entry)
        memory = a64sim.Memory()
        for address, value in self.memory.items():
            memory.blocks[address >> 3] = value
        before = dict(memory.blocks)
        memory.write_bytes(entry, body)
        machine = _hook_machine(rows, memory, self.native_hooks)
        machine.regs = [0] * 32
        for index, value in enumerate(TRAMP_ARGS):
            machine.regs[index] = value & 0xFFFFFFFFFFFFFFFF
        machine.regs[31] = TRAMP_STACK
        machine.pc = machine.by_pc[entry]
        machine.ops = 0
        try:
            value = machine.run(TRAMP_LIMIT)
        except a64sim.A64Error as exc:
            raise SimError("蹦床 0x%X 执行失败：%s" % (entry, exc))
        for key, word in memory.blocks.items():
            if before.get(key) != word:
                self.memory[key << 3] = word
                self.writes.append(key << 3)
        self.tramp_runs.append({
            "entry": entry,
            "length": length,
            "args": list(TRAMP_ARGS),
            "return": value,
            "ops": machine.ops,
        })
        return value
    def command(self, text: str, timeout: float = 2.0,
                expect_echo: bool = True) -> str:
        """Dispatch one console command.

        Args:
            text: Command text without the terminator.
            timeout: Accepted for signature compatibility.
            expect_echo: Accepted for compatibility; the reply carries the echo
                unless the echo_mismatch fault is on.

        Returns:
            Reply text including the prompt and the echo.

        Raises:
            SimTimeoutError: The timeout fault covers this command.
            SimFirmwareError: The announced firmware is not supported.
            SimError: The command name is unknown.
        """
        del timeout, expect_echo
        stripped = text.strip()
        name = stripped.split(" ")[0] if stripped else ""
        for prefix in self.faults.timeout_commands:
            if name == prefix:
                self.history.append((text, "<timeout>"))
                raise SimTimeoutError("simulated timeout on %r" % name)
        if self.faults.firmware != core.FIRMWARE and name != "version":
            raise SimFirmwareError(
                "refusing %r: firmware %r is not %r"
                % (name, self.faults.firmware, core.FIRMWARE))
        echo = "" if self.faults.echo_mismatch else text
        if name == "dq":
            body = self._cmd_dq(stripped)
        elif name == "eq":
            body = self._cmd_eq(stripped)
        elif name == "echo":
            # 真机固件会把 ${_STAT} 展开成当前值；不展开的话上位机就永远
            # 看不到返回值。
            body = stripped[len("echo"):].strip().replace(
                chr(36) + "{_STAT}", str(getattr(self, "_stat", 0)))
        elif name == "version":
            # Real reply order: Version first, Modelname last, plus the fields in
            # between. Mirroring it keeps parse_version honest on both sides.
            body = ("Version: %s Date: 0825 Time: 0314 Name: 138c "
                    "Modelname: %s FirmModelname: S9___"
                    % (self.faults.firmware, core.MODEL))
        elif name == "read_ow":
            body = "%04x" % self._cmd_read_ow(stripped)
        elif name == "write_ow":
            body = self._cmd_write_ow(stripped)
        elif name == "echo":
            body = stripped[len("echo"):].strip()
        elif name == "avio_lut_read_test":
            self._natives()
            body = "S9_NATIVE_RESULT_%d" % getattr(self, "_stat", 0)
        elif name in ("sx", "rx", "se"):
            body = "S9_NATIVE_RESULT_0"
        else:
            raise SimError("unknown command %r" % name)
        reply = PROMPT + echo + " " + body + " " + PROMPT
        self.history.append((text, reply))
        return reply

    def dq_bytes(self, addr: int, length: int, timeout: float = 2.0) -> bytes:
        """Read a range through the qword path.

        Args:
            addr: Start address, 8-byte aligned.
            length: Byte count, a multiple of 8.
            timeout: Accepted for signature compatibility.

        Returns:
            The bytes, zero where nothing was written.

        Raises:
            SimForbiddenError: Range outside the RAM window.
            SimError: Unaligned request.
        """
        del timeout
        if addr % 8 != 0 or length % 8 != 0:
            raise SimError("unaligned read 0x%X+%d" % (addr, length))
        self._guard_window(addr, length)
        out = bytearray()
        offset = 0
        while offset < length:
            address = addr + offset
            out.extend(struct.pack("<Q", self._read_qword(address)))
            offset += 8
        return bytes(out)

    def eq_bytes(self, addr: int, data: bytes, timeout: float = 2.0) -> int:
        """Write a range through the qword path.

        Args:
            addr: Start address, 8-byte aligned.
            data: Payload, length a multiple of 8.
            timeout: Accepted for signature compatibility.

        Returns:
            Number of qwords written.

        Raises:
            SimForbiddenError: Range touches EEPROM or leaves the RAM window.
            SimError: Unaligned request.
        """
        del timeout
        if addr % 8 != 0 or len(data) % 8 != 0:
            raise SimError("unaligned write 0x%X+%d" % (addr, len(data)))
        self._guard_write(addr, len(data))
        count = 0
        for address, value in core.iter_qwords(addr, data):
            if address in self.faults.corrupt_reads:
                self.stale.setdefault(address, self.memory.get(address, 0))
            if address not in self.faults.drop_writes:
                self.memory[address] = value
            self.writes.append(address)
            count += 1
        return count

    def _read_qword(self, addr: int) -> int:
        """Read one qword, honouring the corrupt-read fault.

        Args:
            addr: Address to read.

        Returns:
            The stored value, or the frozen stale value when corrupted.
        """
        self.reads.append(addr)
        if addr in self.stale:
            return self.stale[addr]
        return self.memory.get(addr, 0)

    def _guard_window(self, addr: int, length: int) -> None:
        """Refuse reads outside the RAM window.

        Args:
            addr: Start address.
            length: Byte count.

        Raises:
            SimForbiddenError: Range leaves the RAM window.
        """
        if addr < core.RAM_WINDOW_LO or addr + length > core.RAM_WINDOW_HI:
            raise SimForbiddenError(
                "read 0x%X+0x%X is outside the RAM window" % (addr, length))

    def _guard_write(self, addr: int, length: int) -> None:
        """Refuse writes into EEPROM or outside the RAM window.

        The EEPROM check comes first so the error names the real hazard instead of
        reporting a generic out-of-window failure.

        Args:
            addr: Start address.
            length: Byte count.

        Raises:
            SimForbiddenError: Range touches EEPROM or leaves the RAM window.
        """
        if core.is_eeprom_forbidden(addr, length):
            raise SimForbiddenError(
                "write 0x%X+0x%X intersects EEPROM 0x%X..0x%X"
                % (addr, length, core.EEPROM_FORBIDDEN_LO,
                   core.EEPROM_FORBIDDEN_HI))
        if addr < core.RAM_WINDOW_LO or addr + length > core.RAM_WINDOW_HI:
            raise SimForbiddenError(
                "write 0x%X+0x%X is outside the RAM window" % (addr, length))

    def _cmd_dq(self, text: str) -> str:
        """Implement the dq command: one address, always 16 bytes.

        Measured on hardware: dq takes a single address and unconditionally
        returns the two qwords there; a second operand is rejected as
        "invalidate address value.". The old <addr> <end> form never existed on
        the camera, so the simulator no longer accepts it either.

        Args:
            text: Full command text.

        Returns:
            One line: address, qword0, qword1.

        Raises:
            SimError: Argument count is wrong.
        """
        parts = text.split()
        if len(parts) != 2:
            raise SimError("dq needs one <addr>: %r" % text)
        start = int(parts[1], 16)
        lines: List[str] = []
        addr = start
        for _ in range(1):
            first = self._read_qword(addr)
            second = self._read_qword(addr + 8)
            lines.append("%016X: %016X %016X" % (addr, first, second))
            addr += 16
        return " " + " ".join(lines) + " "

    def _cmd_read_ow(self, text: str) -> int:
        """Implement read_ow <address>: the 16-bit selection word.

        Measured on hardware: the address operand is mandatory.

        Args:
            text: Full command text.

        Returns:
            The stored 16-bit value, zero when never written.

        Raises:
            SimError: Argument count is wrong.
        """
        parts = text.split()
        if len(parts) != 2:
            raise SimError("read_ow needs <address>: %r" % text)
        return self.selection_words.get(int(parts[1], 16), 0) & 0xFFFF

    def _cmd_write_ow(self, text: str) -> str:
        """Implement write_ow <address> <value>.

        Args:
            text: Full command text.

        Returns:
            An acknowledgement, like the camera.

        Raises:
            SimError: Argument count is wrong.
        """
        parts = text.split()
        if len(parts) != 3:
            raise SimError("write_ow needs <address> <value>: %r" % text)
        self.selection_words[int(parts[1], 16)] = int(parts[2], 16) & 0xFFFF
        return "ok"

    def _cmd_eq(self, text: str) -> str:
        """Implement the eq command: address plus one qword.

        Args:
            text: Full command text.

        Returns:
            A short acknowledgement line.

        Raises:
            SimError: Argument count or shape is wrong.
            SimForbiddenError: The address is not writable.
        """
        parts = text.split()
        if len(parts) != 3:
            raise SimError("eq needs <addr> <value>: %r" % text)
        addr = int(parts[1], 16)
        value = int(parts[2], 16)
        if addr % 8 != 0:
            raise SimError("unaligned eq address 0x%X" % addr)
        self._guard_write(addr, 8)
        if addr in self.faults.corrupt_reads:
            self.stale.setdefault(addr, self.memory.get(addr, 0))
        if addr not in self.faults.drop_writes:
            self.memory[addr] = value & 0xFFFFFFFFFFFFFFFF
        self.writes.append(addr)
        return "ok"

    # -- assertions ------------------------------------------------------

    def value_at(self, addr: int) -> int:
        """Return the stored qword at addr, bypassing faults.

        Args:
            addr: Address to read.

        Returns:
            Stored value, zero when never written.
        """
        return self.memory.get(addr, 0)

    def bytes_at(self, addr: int, length: int) -> bytes:
        """Return stored bytes, bypassing faults and guards.

        Args:
            addr: Start address.
            length: Byte count, a multiple of 8.

        Returns:
            The bytes as stored.
        """
        out = bytearray()
        offset = 0
        while offset < length:
            out.extend(struct.pack("<Q", self.memory.get(addr + offset, 0)))
            offset += 8
        return bytes(out)

    def seed(self, addr: int, data: bytes) -> int:
        """Preload bytes without touching the fault or write bookkeeping.

        Args:
            addr: Start address, 8-byte aligned.
            data: Payload, length a multiple of 8.

        Returns:
            Number of qwords seeded.
        """
        count = 0
        for address, value in core.iter_qwords(addr, data):
            self.memory[address] = value
            count += 1
        return count

    def commands_seen(self) -> List[str]:
        """Distinct command names in first-seen order.

        Returns:
            Command names.
        """
        seen: List[str] = []
        for text, _ in self.history:
            stripped = text.strip()
            name = stripped.split(" ")[0] if stripped else ""
            if name and name not in seen:
                seen.append(name)
        return seen

    def reset(self) -> None:
        """Drop all state: memory, faults, history and counters."""
        self.memory.clear()
        self.stale.clear()
        self.selection_words.clear()
        self.faults.clear()
        self.history = []
        self.writes = []
        self.reads = []
        self.sync_count = 0

    def __repr__(self) -> str:
        """Compact identity for logs."""
        return "FakeCamera(fw=%r, qwords=%d, writes=%d, commands=%d)" % (
            self.faults.firmware, len(self.memory), len(self.writes),
            len(self.history))
