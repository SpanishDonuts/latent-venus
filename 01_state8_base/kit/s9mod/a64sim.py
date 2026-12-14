# -*- coding: utf-8 -*-
"""a64sim -- 一个只够跑本模块的 AArch64 子集解释器。

它的存在理由很窄：机内卡模块的正确性没法在真机上反复验证（每次都要上卡、
开机、看结果），而「编得过」不等于「语义对」。于是在宿主机上把卡模块编出
来的机器码真的执行一遍，拿 witness、STATE 与输出区去跟纯 Python 的参考实现
对比——两边从同一份数据出发，谁偏离谁就是错的。

支持范围（够本项目的机内卡模块用，多一条都不加）：

* 算术：movz / movk / mov / add / sub / mul / madd / neg
* 位操作：and / orr / eor / lsl / lsr / asr / ubfx / ands / tst
* 访存：ldr / ldrb / ldrh / str / strb / strh（含 ldrb 的 12 位无符号偏移）
* 分支：b / b.cond / cbz / cbnz / bl / blr / ret
* 杂项：cmp / dc cvac / dsb sy / nop / hint

刻意不支持：NEON、浮点、异常、页表、任何带符号扩展的复杂寻址。碰到不支持
的指令就抛 A64Error，而不是猜——猜出来的「通过」比失败更糟。
"""

from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

from . import card

__all__ = ["A64Error", "Memory", "Machine", "run_module", "HARNESS"]

CODE_BASE = 0x11E5A4000
"""模块装载基址：给反汇编算绝对地址用（不影响执行）。"""


class A64Error(Exception):
    """解释器撞到不支持的指令或非法访问。"""


class Memory(object):
    """稀疏的 8 字节分块内存。

    模块只碰几个固定地址（witness、STATE、ctx、数据段），用整块 4GB 数组既
    浪费又慢。按 8 字节键存整数，读写各自处理跨界与掩码。

    Attributes:
        blocks: {地址 >> 3: 64 位值}。
    """

    def __init__(self):
        """建空内存。"""
        self.blocks: Dict[int, int] = {}

    def read(self, address: int, size: int) -> int:
        """读任意宽度。

        Args:
            address: 地址。
            size: 1 / 2 / 4 / 8。

        Returns:
            小端整数值。
        """
        if address % 8 + size <= 8:
            word = self.blocks.get(address >> 3, 0)
            return (word >> ((address % 8) * 8)) & ((1 << (size * 8)) - 1)
        value = 0
        for index in range(size):
            value |= self.read8(address + index) << (index * 8)
        return value

    def read8(self, address: int) -> int:
        """读一个字节。

        Args:
            address: 地址。

        Returns:
            0..255。
        """
        return (self.blocks.get(address >> 3, 0) >> ((address % 8) * 8)) & 0xFF

    def write(self, address: int, size: int, value: int):
        """写任意宽度。

        Args:
            address: 地址。
            size: 1 / 2 / 4 / 8。
            value: 值（超宽部分截断）。
        """
        value &= (1 << (size * 8)) - 1
        if address % 8 + size <= 8:
            shift = (address % 8) * 8
            word = self.blocks.get(address >> 3, 0)
            word &= ~(((1 << (size * 8)) - 1) << shift)
            word |= value << shift
            self.blocks[address >> 3] = word
            return
        for index in range(size):
            self.write8(address + index, (value >> (index * 8)) & 0xFF)

    def write8(self, address: int, value: int):
        """写一个字节。

        Args:
            address: 地址。
            value: 值。
        """
        shift = (address % 8) * 8
        word = self.blocks.get(address >> 3, 0)
        word &= ~(0xFF << shift)
        word |= (value & 0xFF) << shift
        self.blocks[address >> 3] = word

    def write_bytes(self, address: int, blob: bytes):
        """整块写入。

        Args:
            address: 起始地址。
            blob: 字节串。
        """
        for index, byte in enumerate(blob):
            self.write8(address + index, byte)

    def read_bytes(self, address: int, size: int) -> bytes:
        """整块读出。

        Args:
            address: 起始地址。
            size: 长度。

        Returns:
            字节串。
        """
        return bytes(self.read8(address + index) for index in range(size))


_NUM = re.compile(r"-?(?:0x[0-9a-fA-F]+|\d+)")


def _num(text: str) -> int:
    """解析 capstone 文本里的立即数。

    Args:
        text: 形如 "0x210" / "#-4" / "12" 的片段。

    Returns:
        整数；没有数字时返回 0。
    """
    match = _NUM.search(text.replace("#", ""))
    return int(match.group(0), 0) if match else 0


def _reg(text: str) -> int:
    """解析寄存器名到编号。

    Args:
        text: "x19" / "w24" / "sp" / "wzr" / "xzr"。

    Returns:
        0..31。
    """
    low = text.strip().lower()
    if low in ("sp", "wsp"):
        return 31
    if low in ("wzr", "xzr"):
        return 32
    return int(low[1:])


_LOADS = ("ldr", "ldrb", "ldrh", "ldrsb", "ldrsh", "ldur", "ldurb", "ldurh")
_STORES = ("str", "strb", "strh", "stur", "sturb", "sturh")


def _is_reg(text: str) -> bool:
    """判断操作数是不是寄存器名。

    Args:
        text: 操作数文本。

    Returns:
        True 表示寄存器。
    """
    low = text.strip().lower()
    if low in ("sp", "wsp", "wzr", "xzr"):
        return True
    return len(low) > 1 and low[0] in "xw" and low[1:].isdigit()


class Machine(object):
    """执行反汇编后的指令序列。

    Attributes:
        rows: [(地址, 助记符, 操作数, 原文)]。
        by_pc: 地址 -> 行号。
        regs: 31 个通用寄存器（sp 是 31）。
        mem: Memory。
        pc: 当前行号。
    """

    def __init__(self, rows, mem=None):
        """装一条指令序列。

        Args:
            rows: card.disassemble() 的结果（地址可以是字符串）。
            mem: 预置内存。
        """
        self.rows: List[Tuple[int, str, str, str]] = []
        for row in rows:
            address = row["address"]
            if isinstance(address, str):
                address = int(address, 16)
            self.rows.append((address, row["mnemonic"], row["op_str"],
                              "%s %s" % (row["mnemonic"], row["op_str"])))
        self.by_pc = dict((row[0], index) for index, row in enumerate(self.rows))
        self.regs = [0] * 32
        self.mem = mem or Memory()
        self.pc = 0
        self.ops = 0

    # ---- 寄存器 ----

    def get(self, number: int) -> int:
        """读寄存器。

        Args:
            number: 编号。

        Returns:
            值；零寄存器恒为 0。
        """
        return 0 if number == 32 else self.regs[number]

    def put(self, number: int, value: int):
        """写寄存器。

        Args:
            number: 编号。
            value: 值（按 64 位截断）。
        """
        if number == 32:
            return
        self.regs[number] = value & 0xFFFFFFFFFFFFFFFF

    # ---- 执行 ----

    def run(self, limit=100000):
        """跑到 ret 或超出上限。

        Args:
            limit: 指令上限（防死循环）。

        Returns:
            撞到 ret 时的返回地址（x0 的低 32 位）。
        """
        while 0 <= self.pc < len(self.rows):
            if self.ops >= limit:
                raise A64Error("执行 %d 条仍未返回，疑似死循环" % limit)
            self.ops += 1
            address, mnemonic, operands, _raw = self.rows[self.pc]
            if self.step(mnemonic, operands, address):
                return self.get(0) & 0xFFFFFFFF
        raise A64Error("走完指令序列仍未 ret")

    def step(self, mnemonic, operands, address):
        """执行一条指令。

        Args:
            mnemonic: 助记符。
            operands: 操作数字符串。
            address: 本条地址（算分支目标）。

        Returns:
            True 表示遇到 ret。
        """
        ops = [item.strip() for item in operands.split(",")] if operands else []
        name = mnemonic.lower()

        if name in ("ret",):
            return True
        if name == "nop" or name == "hint":
            self.pc += 1
            return False
        if name in ("dc", "dsb", "isb", "dmb"):
            self.pc += 1
            return False
        if name in ("movz", "mov", "movk"):
            return self._mov(name, ops)
        if name == "add":
            return self._add(ops)
        if name == "adr":
            self.put(_reg(ops[0]), address + _num(ops[1]))
            self.pc += 1
            return False
        if name == "sub":
            return self._sub(ops)
        if name == "neg":
            self.put(_reg(ops[0]), (-self.get(_reg(ops[1]))) & 0xFFFFFFFFFFFFFFFF)
            self.pc += 1
            return False
        if name == "mul":
            self.put(_reg(ops[0]), (self.get(_reg(ops[1])) * self.get(_reg(ops[2]))) & 0xFFFFFFFFFFFFFFFF)
            self.pc += 1
            return False
        if name == "madd":
            product = self.get(_reg(ops[1])) * self.get(_reg(ops[2]))
            self.put(_reg(ops[0]), (product + self.get(_reg(ops[3]))) & 0xFFFFFFFFFFFFFFFF)
            self.pc += 1
            return False
        if name in ("and", "orr", "eor", "ands", "tst"):
            return self._logic(name, ops)
        if name in ("lsl", "lsr", "asr", "ror"):
            return self._shift(name, ops)
        if name in ("ubfx", "sbfx", "ubfiz", "sbfiz"):
            return self._extract(name, ops)
        if name == "cmp":
            left = self.get(_reg(ops[0])) & 0xFFFFFFFF
            right = (_num(ops[1]) & 0xFFFFFFFF
                     if not ops[1].startswith(("x", "w"))
                     else self.get(_reg(ops[1])) & 0xFFFFFFFF)
            self._flags(left - right, 1 if left < right else 0)
            self.pc += 1
            return False
        if name in ("ldr", "ldrb", "ldrh", "ldrsb", "ldrsh", "ldur", "ldurb"):
            return self._load(name, ops)
        if name in ("str", "strb", "strh", "stur", "sturb"):
            return self._store(name, ops)
        if name in ("b", "bl", "cbz", "cbnz") or name.startswith("b."):
            return self._branch(name, ops, address)
        if name == "blr":
            self.regs[30] = address + 4
            target = self.get(_reg(ops[0]))
            self._jump_absolute(target)
            return False
        raise A64Error("不支持的指令 %r %r" % (mnemonic, operands))

    # ---- 子实现 ----

    def _mov(self, name, ops):
        """movz / mov / movk。"""
        if ops[1].startswith(("x", "w", "s", "d", "sp")):
            # 寄存器到寄存器（"mov w11, w13" / "mov x11, x9"）：汇编侧只在
            # 搬状态字时用到，是最常见的形态，别漏。
            self.put(_reg(ops[0]), self.get(_reg(ops[1])))
            self.pc += 1
            return False
        target = _reg(ops[0])
        value = _num(ops[1])
        shift = 0
        for extra in ops[2:]:
            if "lsl" in extra:
                shift = _num(extra)
        if name == "movk":
            current = self.get(target)
            current &= ~(0xFFFF << shift)
            current |= (value & 0xFFFF) << shift
            self.put(target, current)
        else:
            self.put(target, (value & 0xFFFF) << shift)
        self.pc += 1
        return False

    def _add(self, ops):
        """add（寄存器 / 立即数 / 带移位）。"""
        target = _reg(ops[0])
        base = self.get(_reg(ops[1]))
        rest = ops[2:]
        if rest and rest[0].startswith(("x", "w", "sp", "wzr")):
            addend = self.get(_reg(rest[0]))
            if "uxtw" in ",".join(rest):
                addend &= 0xFFFFFFFF
            for extra in rest[1:]:
                if "lsl" in extra:
                    addend <<= _num(extra)
                elif "lsr" in extra:
                    addend >>= _num(extra)
            self.put(target, base + addend)
        else:
            self.put(target, base + _num(rest[0]))
        self.pc += 1
        return False

    def _sub(self, ops):
        """sub。"""
        target = _reg(ops[0])
        base = self.get(_reg(ops[1]))
        rest = ops[2:]
        if rest and rest[0].startswith(("x", "w")):
            self.put(target, base - self.get(_reg(rest[0])))
        else:
            self.put(target, base - _num(rest[0]))
        self.pc += 1
        return False

    def _logic(self, name, ops):
        """and / orr / eor / ands / tst。

        两种形态都要认：
        - `and w13, w6, #0xFF`    → ops = [Rd, Rn, #imm]，left 取 Rn、right 取立即数
        - `orr w13, w13, w29`    → ops = [Rd, Rn, Rm]，left 取 Rn、right 取 Rm
        之前一律把 left 取成 Rd 自身，遇到 `orr w13, w13, #0xff` 这种
        Rd == Rn 的写法碰巧对，但 `and w12, w6, #0xFF` 会把 w12 的旧值当输入，
        于是选择计数被截断成旧值（实测 STATE[2] 永远是 0）。源操作数取 ops[1]。
        """
        target = _reg(ops[0])
        left = self.get(_reg(ops[1]))
        right_text = ops[2] if len(ops) > 2 else ops[1]
        if right_text.startswith(("x", "w")):
            right = self.get(_reg(right_text))
            if len(ops) > 2:
                shift_text = ",".join(ops[2:])
                if "lsl" in shift_text:
                    right <<= _num(shift_text)
                elif "lsr" in shift_text:
                    right >>= _num(shift_text)
        else:
            right = _num(right_text)
            if right < 0:
                right &= (1 << 32) - 1
        if name in ("and", "ands", "tst"):
            value = left & right
            if name == "tst":
                self._flags(value)
                self.pc += 1
                return False
        elif name == "orr":
            value = left | right
        else:
            value = left ^ right
        if name == "ands":
            self._flags(value & 0xFFFFFFFF)
        self.put(target, value)
        self.pc += 1
        return False

    def _shift(self, name, ops):
        """lsl / lsr / asr / ror。

        Args:
            name: 助记符。
            ops: 操作数；形如 ["w13", "w12", "#0x18"]（目标 / 源 / 位数）。

        注意源寄存器是 ops[1]：原来取的是目标寄存器自身的值，于是
        "lsl w13, w12, #24" 永远算出 0，见证字的高字节全部丢失（实测
        witness 恒为 0，选择计数移位不出来）。
        """
        target = _reg(ops[0])
        value = self.get(_reg(ops[1]))
        amount = _num(ops[-1])
        if name == "lsl":
            self.put(target, (value << amount) & 0xFFFFFFFFFFFFFFFF)
        elif name == "lsr":
            self.put(target, value >> amount)
        elif name == "asr":
            sign = value >> 63
            self.put(target, ((value >> amount) | ((1 << (64 - amount)) - 1) * sign) & 0xFFFFFFFFFFFFFFFF)
        else:
            bits = 64
            self.put(target, ((value >> amount) | (value << (bits - amount))) & 0xFFFFFFFFFFFFFFFF)
        self.pc += 1
        return False

    def _extract(self, name, ops):
        """ubfx / sbfx。"""
        target = _reg(ops[0])
        value = self.get(_reg(ops[1]))
        start = _num(ops[2])
        width = _num(ops[3])
        self.put(target, (value >> start) & ((1 << width) - 1))
        self.pc += 1
        return False

    def _flags(self, value, borrow=None):
        """记下最近一次比较/减法结果。

        Args:
            value: 结果；负值也保留符号，方便将来接有符号条件。
            borrow: 无符号比较的借位（1 = 被减数 < 减数）。cmp / sub 会传进来；
                tst / ands 只关心「结果是否为零」，传 None 表示按零判定。
        """
        self._last = value
        if borrow is None:
            self._borrow = 0 if value == 0 else 0
        else:
            self._borrow = 1 if borrow else 0

    def _load(self, name, ops):
        """ldr / ldrb / ldrh / ldur / ldurb。"""
        target = _reg(ops[0])
        base_text, offset = self._address(ops[1:])
        base = self.get(_reg(base_text))
        address = (base + offset) & 0xFFFFFFFFFFFFFFFF
        if name in ("ldrb", "ldurb"):
            self.put(target, self.mem.read(address, 1))
        elif name == "ldrh":
            self.put(target, self.mem.read(address, 2))
        elif name in ("ldrsb",):
            value = self.mem.read(address, 1)
            self.put(target, value - 256 if value & 0x80 else value)
        elif name in ("ldrsh",):
            value = self.mem.read(address, 2)
            self.put(target, value - 65536 if value & 0x8000 else value)
        elif ops[0].strip().lower().startswith("w"):
            # ldr wN 只能读 4 字节。宽窄混用会让 w 寄存器把相邻一个字也读进来
            # （数据段里紧挨着的下一个字段），页参数表的成员数会被上一个字段
            # 的高半字污染，q 就会列出 0 条。
            self.put(target, self.mem.read(address, 4))
        else:
            self.put(target, self.mem.read(address, 8))
        # 后索引写回：`ldrb w7, [x2], #1` 读完要把基址往前推一格。
        step = self._post_index(ops[1:])
        if step:
            self.put(_reg(base_text), (base + step) & 0xFFFFFFFFFFFFFFFF)
        self.pc += 1
        return False

    def _store(self, name, ops):
        """str / strb / strh / stur。

        w 目标写 4 字节、x 目标写 8 字节——这个区别在真机上是 32 位存储指令的
        语义，弄错会让相邻字被覆盖，实测过（str w 写 8 字节会把 witness 上面
        一个字一起清掉）。
        """
        source_text = ops[0]
        source = _reg(source_text)
        base_text, offset = self._address(ops[1:])
        base = self.get(_reg(base_text))
        address = (base + offset) & 0xFFFFFFFFFFFFFFFF
        value = self.get(source)
        if name in ("strb", "sturb"):
            self.mem.write(address, 1, value)
        elif name in ("strh", "sturh"):
            self.mem.write(address, 2, value)
        elif source_text.strip().lower().startswith("x") or source_text.strip().lower() in ("sp",):
            self.mem.write(address, 8, value)
        else:
            self.mem.write(address, 4, value)
        self.pc += 1
        return False

    def _address(self, ops):
        """从操作数尾部取出 "[x10, #8]" 的基址寄存器与偏移。

        这里必须重新用逗号切分操作数：capstone 把 "[x24, #4]" 整段塞进一个
        操作数里，先把 ops 用逗号 join 起来会把方括号前那个操作数末尾的逗号
        也带进来，于是 inner 变成 "x24"、偏移恒为 0——所有带偏移的加载都读到
        基址处的旧值。实测 q 路径的页参数表就是这样读错的。

        Args:
            ops: 操作数列表（去掉目标寄存器后的那一段）。

        Returns:
            (基址寄存器名, 偏移)。
        """
        text = " ".join(part.strip() for part in ops)
        # ops 是调用方按逗号切好的，"[x1, #0x10]" 天生会被切成 "[x1" 与
        # "#0x10]" 两段。所以先丢掉逗号（换空格），再取第一个 "[" 到最后一个
        # "]" 之间的内容——中途的逗号分隔符不影响解析，但绝不能把方括号切开。
        text = text.replace(",", " ")
        start = text.index("[")
        inner = text[start + 1:text.rindex("]")]
        # 逗号已在上一步换成空格，这里按空白再次切分（不要按逗号切，已经没有了）。
        parts = [item for item in inner.split() if item]
        offset = 0
        if len(parts) > 1:
            offset = _num(parts[1])
        return parts[0], offset

    def _post_index(self, ops):
        """取后索引写的增量（`ldrb w7, [x2], #1` 里的 #1）。

        capstone 把这种寻址写成三个操作数："w7, [x2], #1"。之前 _address 只
        看方括号里的内容，把末尾的 #1 当噪声丢掉，于是基址永远不前进——数字
        解析循环会反复读同一个字符，"`u1`" 被读成 0x111（实测）。

        Args:
            ops: 去掉目标寄存器后的操作数尾部。

        Returns:
            增量（字节数，可为负）；没有后索引时返回 0。
        """
        text = " ".join(part.strip() for part in ops).replace(",", " ")
        end = text.rfind("]")
        if end < 0:
            return 0
        tail = [item for item in text[end + 1:].split() if item]
        if not tail:
            return 0
        try:
            return _num(tail[0])
        except (ValueError, IndexError):
            return 0

    def _branch(self, name, ops, address):
        """b / b.cond / cbz / cbnz。"""
        if name in ("cbz", "cbnz"):
            value = self.get(_reg(ops[0]))
            zero = (value & 0xFFFFFFFF) == 0
            if (name == "cbz" and zero) or (name == "cbnz" and not zero):
                return self._jump(address, ops[1])
            self.pc += 1
            return False
        if name == "b":
            return self._jump(address, ops[0])
        if name == "bl":
            self.regs[30] = address + 4
            return self._jump(address, ops[0])
        condition = name.split(".", 1)[1]
        if self._cond(condition):
            return self._jump(address, ops[0])
        self.pc += 1
        return False

    def _cond(self, condition):
        """按条件码判真假。

        Args:
            condition: eq / ne / lo / hs / hi / ls / mi / pl / ge / lt。

        Returns:
            True 表示跳。
        """
        last = getattr(self, "_last", 0)
        if condition == "eq":
            return last == 0
        if condition == "ne":
            return last != 0
        # 无符号比较：lo / hs 必须用「借位」标志，而不是「结果非零」。
        # 只拿 last 与 0 比会把大小关系丢掉（实测 "b.hi" 在 1 > 9 为假时也跳，
        # 使数字解析循环第一次读字节就退出，u 命令永远拒绝）。
        # _borrow 由 cmp/cmn 写入：1 表示被减数 < 减数（即产生了借位）。
        borrow = getattr(self, "_borrow", 0)
        if condition == "lo":
            return borrow == 1
        if condition == "hs":
            return borrow == 0
        if condition == "hi":
            return borrow == 0 and last != 0
        if condition == "ls":
            return borrow == 1 or last == 0
        raise A64Error("不支持的跳转条件 %r" % condition)

    def _jump(self, address, target_text):
        """跳到目标。

        card.disassemble() 交给 capstone 的 base 是装载地址，所以分支操作数里
        的 "#0x..." 已经是**绝对目标地址**，不是相对位移——直接查表即可。若目标
        落在装载区间之外（例如将来改了 disassemble 的 base），退回按相对位移算。

        Args:
            address: 本条地址。
            target_text: "#0x11E5A4040" 之类。

        Returns:
            False（不是 ret）。
        """
        value = _num(target_text)
        if value in self.by_pc:
            self.pc = self.by_pc[value]
            return False
        target = (address + value) & 0xFFFFFFFFFFFFFFFF
        if target in self.by_pc:
            self.pc = self.by_pc[target]
            return False
        raise A64Error("跳转目标 0x%X 不在指令序列里" % value)

    def _jump_absolute(self, target):
        """跳到绝对地址（blr 用）。

        Args:
            target: 目标地址。
        """
        if target not in self.by_pc:
            raise A64Error("blr 目标 0x%X 不在指令序列里" % target)
        self.pc = self.by_pc[target]


HARNESS = 0x11F000000
"""测试用的 ctx 区地址（与固件地址空间不重叠）。"""


def run_module(body: bytes, ctx_addressed: int = HARNESS,
               base: int = CODE_BASE, limit: int = 100000):
    """给定模块 body，返回可反复调用的执行器工厂。

    Args:
        body: 模块 body 字节（代码 + 分页数据段）。
        ctx_addressed: ctx 区起始地址。
        base: 模块装载地址。
        limit: 单次执行的指令上限。

    Returns:
        (进入函数, 内存, 机器) —— 进入函数签名是 enter(phase, ctx_addr)。

    Raises:
        A64Error: 机器码里有不支持的指令。
    """
    mem = Memory()
    mem.write_bytes(base, body)
    rows = card.disassemble(body, base=base)
    machine = Machine(rows, mem)

    def enter(phase, ctx_addr):
        """调一次入口。

        Args:
            phase: w0。
            ctx_addr: x1。

        Returns:
            返回码。
        """
        machine.regs = [0] * 32
        machine.regs[0] = phase
        machine.regs[1] = ctx_addr
        machine.regs[31] = 0x11F100000
        machine.pc = machine.by_pc[base]
        machine.ops = 0
        return machine.run(limit)

    return enter, mem, machine
