# -*- coding: utf-8 -*-
"""bootrehearsal —— 「正常模式开机 → 钩子 → wrapper → loader → 读卡模块 → 执行」离线彩排。

为什么需要它：真机上这条链只跑一次，失败了只能靠见证字猜。这里把 wrapper /
loader 的**原厂字节**装进模拟内存的**真实地址**，从 HOOK 的补丁目标进入，逐步执行，
把每一条对外调用（地址 + x0..x3 + 返回值）记成轨迹，未注册的调用一律停机并记为
unknown —— 不伪造成功。

彩排覆盖三级：

    HOOK 0x11CA5E4C4 (bl → wrapper)
      → WRAPPER 0x11E5AA900 (136 B)
        → LOADER 0x11E5AA400 (944 B)  phase 3 校验 + phase 2 执行
          → 卡读 0x11CB246A0 拉 S9AUTO.BIN（唯一被 loader 硬编码的文件名）
            → 模块 body（buf+0x10）
              → 文件层 0x11F9597A0 / +0x4C0 / +0x140 与卡读 0x11CB246A0 拉 S9QL45.BIN
                → 第二级模块入口（B+0x40）

所有对外地址都来自 docs/43 与 res/card/S9AUTO.BIN 的逐指令反汇编。
"""
from __future__ import annotations

import os
import struct
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import a64sim, card, core

__all__ = [
    "Rehearsal", "rehearse", "default_card", "factory_record",
    "HOOK_SITE", "WRAPPER", "LOADER", "LOADER_SUB", "ORIGINAL_ENTRY",
    "CARD_INIT", "CARD_READ", "FILE_OPEN", "FILE_READ", "FILE_CLOSE",
    "FILE_FOURTH", "FILE_FIFTH", "ALLOC", "FREE", "PRINTF", "SLEEP",
    "LEGACY_FILE_BASE", "STACK_TOP",
    "STATE_BLOCK", "POINTER_SLOT", "WITNESS", "CTX_RECORD",
    "S9C1_MAGIC", "S9A2_MAGIC", "fnv1a32",
]

# ---------------------------------------------------------------- 地址表 ----

HOOK_SITE = core.HOOK_CHAIN.hook          # 0x11CA5E4C4，补丁落点
WRAPPER = core.HOOK_CHAIN.wrapper         # 0x11E5AA900，136 B
LOADER = core.HOOK_CHAIN.loader           # 0x11E5AA400，944 B
LOADER_SUB = LOADER + 0x94                # 0x11E5AA494，phase 分派 + 四校验
ORIGINAL_ENTRY = 0x11CA58C10              # wrapper 尾跳目标（不是挂点！）
CTX_RECORD = 0x11E5AA790                  # loader 内嵌的 0x28 记录

CARD_INIT = 0x11CB2ABE0                   # 卡初始化，必须返回 1
CARD_READ = 0x11CB246A0                   # x0=文件名 x1=目标 w2=最大字节

FILE_BASE = 0x10F9597A0                   # 文件层基址（原厂 S9AUTO 逐指令：movk #0x0f95）
FILE_OPEN = FILE_BASE                     # +0x000
FILE_READ = FILE_BASE + 0x4C0             # 0x10F959C60
FILE_CLOSE = FILE_BASE + 0x140            # 0x10F9598E0
FILE_FOURTH = FILE_BASE + 0x660           # 0x10F959E00
FILE_FIFTH = FILE_BASE + 0x5E0            # 0x10F959EC0

#: 我们自己的 codex_boot 用的文件层基址（movk #0x1f95，比原厂高 0x10000000）。
#: 两个都注册钩子，让轨迹自己说出「谁调了哪个」。
LEGACY_FILE_BASE = 0x11F9597A0
LEGACY_FILE_OPEN = LEGACY_FILE_BASE
LEGACY_FILE_READ = LEGACY_FILE_BASE + 0x4C0
LEGACY_FILE_CLOSE = LEGACY_FILE_BASE + 0x140

#: 宿主命令分发（任务书给的三个地址，与 FILE_BASE=0x10F9597A0 同族）。
HOST_DISPATCH_A = 0x10F959F40
HOST_DISPATCH_B = 0x10F959CA0
HOST_DISPATCH_C = 0x10F959E80

ALLOC = 0x11CA5EEE0                       # loader 申请 0x800 缓冲
FREE = ALLOC + 0x20                       # 0x11CA5EF00
PRINTF = 0x11CA59AB0                      # loader 的打印（x0=格式串 w1=参数）
SLEEP = 0x11C337B9C                       # w0 = 毫秒

STATE_BLOCK = 0x11E5AA840                 # 模块状态块
POINTER_SLOT = core.HOOK_CHAIN.pointer    # 0x11F60B908
WITNESS = core.HOOK_CHAIN.witness         # 0x11E5AA800

S9C1_MAGIC = 0x31433953                   # 'S9C1'，loader 唯一认的族
S9A2_MAGIC = 0x32413953                   # 'S9A2'，第二级模块
S9C1_HEADER = 0x10
S9A2_HEADER = 0x40

STACK_TOP = 0x11F100000

#: 固件代码区（探针用）。我们装进彩排的镜像全在 0x11E0000000 以上：
#: wrapper 0x11E5AA900 / loader 0x11E5AA400 / 状态块 0x11E5AA840 /
#: 指针槽 0x11F60B908 / 栈 0x11F100000 / 一级模块 0x11F200000 / 二级 0x11F300000。
FIRMWARE_LOW = 0x100000000
FIRMWARE_HIGH = 0x1300000000

# ---- 原厂 S9QL45 内部第二道指纹（彩排发现） ----
# 模块在通过入口的「固件指纹门」之后、做完交接记账之后，还要读一个固件字：
#   0x11F303084  mov x21, #0x11C9E6D90
#   0x11F303094  bl  0x11F3087E0   ->  ldr w8, [x21]
#   0x11F303098  cmp w8, #0x97FCC734 ; ccmp w8, #0x946F2A9C, #4, ne
#   0x11F3030A8  b.ne -> mov w23, #-0x713（整条链返回 -0x713）
# 也就是说真机上 [0x11C9E6D90] 必须本来就等于这两个值之一，否则模块必然返回 -0x713。
MODULE_FINGERPRINT_WORD = 0x11C9E6D90
MODULE_FINGERPRINT_VALUES = (0x97FCC734, 0x946F2A9C)
# 模块还读这两个字（都不为 0 时走另一条分支）：
#   0x10FA4E45C —— 未知用途的固件字，彩排里保持 0。
#   0x11644B88C —— 与 loader 开头那个全局标志字同一个地址；loader 自己要求它为 0。
MODULE_AUX_WORD = 0x10FA4E45C
MODULE_FLAG_WORD = 0x11644B88C


def module_branch_gate(blob: bytes) -> List[Dict[str, Any]]:
    """解析原厂 S9QL45 的「分支指纹门」——模块要求 5 个固件指令槽是跳往
    两个固定目标的 B/BL。

    模块在通过 [0x11C9E6D90] 指纹之后接着做这件事（VA 0x30AC 起）：

        w28 = 0x0E5B0400 ; w26 = 0x0C965280        两个允许的跳转目标
        x27 = 表地址（模块内，5 项，步长 8）
        for x9 in 0..0x20 step 8:
            x11 = [x27 + x9]                        表项 = 一个固件 RAM 地址
            w13 = (x9 == 0x10 or x9 == 0x20) ? 0x94000000(BL) : 0x14000000(B)
            期望 = (((w26 - x11) >> 2) & 0x3FFFFFF) | w13
            或   = (((w28 - x11) >> 2) & 0x3FFFFFF) | w13
            if [x11] 不等于这两个期望值中的任何一个 -> 返回 -0x714

    也就是说模块在改任何东西之前，先确认这 5 个固件位置**现在**确实是
    跳往 0x0C965280 或 0x0E5B0400 的 B/BL。真机上 `dq` 这 5 个地址各一个
    qword 就能判定模块能不能起。

    Args:
        blob: 完整卡文件字节（0x40 头 + 映像）。

    Returns:
        [{"address": 固件地址, "words": (可接受的指令字...)}]；
        模块没有这个门时返回空列表。
    """
    rows = card.disassemble(blob[S9A2_HEADER:], base=0x1000)
    table_link = None
    adrp_x27 = None
    target_a = None
    target_b = None
    for row in rows:
        name = row["mnemonic"].lower()
        parts = [item.strip() for item in row["op_str"].split(",")]
        if name == "adrp" and len(parts) == 2 and parts[0] == "x27":
            adrp_x27 = a64sim._num(parts[1])
        elif name == "add" and len(parts) == 3 and parts[0] == "x27" \
                and parts[1] == "x27" and adrp_x27 is not None:
            table_link = adrp_x27 + a64sim._num(parts[2])
        elif name in ("mov", "movz", "movk") and len(parts) >= 2 \
                and parts[0] in ("w26", "w28"):
            shift = 0
            if len(parts) >= 3 and "lsl" in parts[-1]:
                shift = a64sim._num(parts[-1])
            immediate = a64sim._num(parts[1]) & 0xFFFF
            if name == "movk":
                current = (target_a if parts[0] == "w26" else target_b) or 0
                value = (current & ~(0xFFFF << shift)) | (immediate << shift)
            else:
                value = immediate << shift
            if parts[0] == "w26":
                target_a = value & 0xFFFFFFFF
            else:
                target_b = value & 0xFFFFFFFF
        elif name == "cmp" and len(parts) == 2 and parts[0] == "x9" \
                and a64sim._num(parts[1]) == 0x28:
            if table_link is None or target_a is None or target_b is None:
                return []
            table_file = S9A2_HEADER + (table_link - 0x1000)
            entries: List[Dict[str, Any]] = []
            for index in range(5):
                address = struct.unpack_from(
                    "<Q", blob, table_file + index * 8)[0]
                if not 0x100000000 <= address <= 0x12FFFFFFFF:
                    return []
                opcode = 0x94000000 if index in (2, 4) else 0x14000000
                words = []
                for target in (target_a, target_b):
                    offset = ((target - (address & 0xFFFFFFFF)) & 0xFFFFFFFF)
                    words.append(opcode | ((offset >> 2) & 0x3FFFFFF))
                entries.append({"address": address,
                                "words": tuple(words),
                                "bl": index in (2, 4)})
            return entries
    return []

LOADER_FILENAME = "A:\\S9AUTO.BIN"
STAGE2_FILENAME = "A:\\S9QL45.BIN"

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ARCHIVE_CARD = os.path.join(ROOT, "archive", "legacy-reference", "card")
BUILD_CARD = os.path.join(ROOT, "build", "card")


def fnv1a32(blob: bytes) -> int:
    """整块 FNV-1a 32（loader 与 S9AUTO 都用这个）。

    Args:
        blob: 被覆盖的字节。

    Returns:
        32 位校验值。
    """
    value = 0x811C9DC5
    for byte in blob:
        value ^= byte
        value = (value * 0x01000193) & 0xFFFFFFFF
    return value


def factory_record() -> bytes:
    """原厂 S9AUTO 交给 FILE_OPEN 的 0x28 记录模板（body+0x7A0 逐字节）。

    Returns:
        40 字节模板。
    """
    # 逐字节取自 archive/legacy-reference/card/S9AUTO.BIN 的 body+0x7A0：
    #   +0x00 0x53394C45 'S9LE'   +0x04 0   +0x08 0x40   +0x0C 0x50000
    #   +0x10..+0x1B 全零        +0x1C 'S9CODE11'（跨 +0x1C..+0x23）  +0x24 0
    return bytes.fromhex(
        "454c3953000000004000000000000500"
        "000000000000000000000000"
        "5339434f4445313100000000")


# ------------------------------------------------------------ 轨迹与结果 ----

@dataclass
class Call(object):
    """一条对外调用。"""

    site: int
    target: int
    name: str
    kind: str
    args: Tuple[int, int, int, int]
    ret: Optional[int] = None
    assumed: bool = False
    note: str = ""

    def as_row(self) -> str:
        """渲染成 markdown 表格的一行。

        Returns:
            表格行。
        """
        args = " / ".join("0x%X" % value for value in self.args)
        ret = "-" if self.ret is None else "0x%X" % (self.ret & 0xFFFFFFFFFFFFFFFF)
        return "| 0x%X | %s | 0x%X | %s | %s | %s | %s |" % (
            self.site, self.kind, self.target, self.name or "**unknown**",
            args, ret, self.note)


@dataclass
class Rehearsal(object):
    """一次彩排的结果。"""

    status: str = ""
    halt: Dict[str, Any] = field(default_factory=dict)
    calls: List[Call] = field(default_factory=list)
    unknown: List[Call] = field(default_factory=list)
    prints: List[str] = field(default_factory=list)
    card_reads: List[Dict[str, Any]] = field(default_factory=list)
    memory: Any = None
    steps: int = 0
    notes: List[str] = field(default_factory=list)
    gate_words: List[Tuple[int, int]] = field(default_factory=list)
    lr_mismatches: List[Tuple[int, int, int]] = field(default_factory=list)

    def trace_table(self) -> str:
        """把调用轨迹渲染成 markdown 表。

        Returns:
            表格文本。
        """
        head = ("| 调用点 | 类型 | 目标 | 名称 | x0 / x1 / x2 / x3 | 返回 | 备注 |\n"
                "| --- | --- | --- | --- | --- | --- | --- |\n")
        return head + "\n".join(item.as_row() for item in self.calls)

    def unknown_table(self) -> str:
        """把未知调用点渲染成 markdown 表。

        Returns:
            表格文本；没有未知调用时返回一行说明。
        """
        if not self.unknown:
            return "（本次彩排没有未注册的调用点）"
        head = ("| 调用点 | 类型 | 目标 | x0 / x1 / x2 / x3 |\n"
                "| --- | --- | --- | --- |\n")
        rows = []
        for item in self.unknown:
            rows.append("| 0x%X | %s | 0x%X | %s |" % (
                item.site, item.kind, item.target,
                " / ".join("0x%X" % value for value in item.args)))
        return head + "\n".join(rows)


def scan_unsupported(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """把一段反汇编逐条喂给彩排机，找出它执行不了的指令。

    彩排器不允许因为「没实现的指令」崩掉，但也不能假装跑通了：这里把
    静态镜像里所有彩排机不认的指令先列出来，真机前就知道还差多少。

    Args:
        rows: card.disassemble() 的结果。

    Returns:
        [{address, text, error}]，按地址升序；空列表表示整段都能执行。
    """
    machine = RehearsalMachine(rows)
    report: List[Dict[str, Any]] = []
    for index, row in enumerate(rows):
        if row.get("data") or row["mnemonic"].startswith("."):
            continue
        machine.pc = index
        machine.halt = None
        try:
            machine.step(row["mnemonic"], row["op_str"],
                         int(row["address"], 16))
        except Exception as error:  # noqa: BLE001
            report.append({"address": row["address"],
                           "text": "%s %s" % (row["mnemonic"], row["op_str"]),
                           "error": "%s: %s" % (type(error).__name__, error)})
            continue
        halt = machine.halt or {}
        if halt.get("status") == "unsupported":
            report.append({"address": row["address"],
                           "text": "%s %s" % (row["mnemonic"], row["op_str"]),
                           "error": halt.get("error", "")})
    report.sort(key=lambda item: int(item["address"], 16))
    return report


# ------------------------------------------------------------ 模拟器子类 ----

class _ProbeMemory(a64sim.Memory):
    """记录固件区读操作的内存（module_work_gate 的动态探针用）。

    彩排里我们装进去的东西（wrapper / loader / 两级模块 / 栈 / 申请缓冲）都在
    0x11E0000000 以上，**固件代码区**在 0x100000000..0x11E0000000。凡是落在这个
    区间的读都记进 machine.last_fw_read，供 _cmp 配对出「期望字」。
    """

    machine = None
    skip = ()

    def read(self, address, size):
        """读任意宽度，顺手记下固件区读。

        Args:
            address: 地址。
            size: 1 / 2 / 4 / 8。

        Returns:
            小端整数值。
        """
        value = super(_ProbeMemory, self).read(address, size)
        machine = self.machine
        if machine is not None and machine.gate_probe is not None \
                and FIRMWARE_LOW <= address < FIRMWARE_HIGH:
            for low, high in self.skip:
                if low <= address < high:
                    return value
            machine.last_fw_read = (address, value, getattr(machine, "ops", 0))
        return value


class RehearsalMachine(a64sim.Machine):
    """带调用栈、钩子表与轨迹的 a64sim 机器。

    a64sim 的 Machine 遇到 ret 就整体停机、blr 只能跳回序列内部、cmp 一律 32 位、
    不认 ldp/stp/cmn/ccmp/cset/csel/umaddl/mrs/tbnz/adrp —— 这条链上全都要用，
    所以这里补齐，并把「跳到序列之外」统一路由到钩子表。
    """

    def __init__(self, rows, mem=None):
        """建机器。

        Args:
            rows: card.disassemble() 的结果。
            mem: 预置内存。
        """
        super(RehearsalMachine, self).__init__(rows, mem)
        self.hooks: Dict[int, Tuple[str, Callable, bool]] = {}
        self.calls: List[Call] = []
        self.unknown: List[Call] = []
        self.prints: List[str] = []
        self.card_reads: List[Dict[str, Any]] = []
        self.halt: Optional[Dict[str, Any]] = None
        # 入口探针：{镜像内地址: 名字}。bl/blr/br/b 落到这些地址时照样执行，
        # 只是顺手把「入口收到的 x0..x3」记进轨迹——loader 与一级模块怎么
        # 调二级模块，是这条链上最关键的一格，不能只看到「跳过去了」。
        self.probes: Dict[int, str] = {}
        self._probe_returns: Dict[int, Call] = {}
        self.explore_unknown = False
        self.gate_probe: Optional[List[Tuple[int, int]]] = None
        self.last_fw_read: Optional[Tuple[int, int]] = None
        self.gate_window: Optional[Tuple[int, int]] = None
        self._stack: List[int] = []
        #: ret 时 x30 与影子栈返回地址不一致的现场：(调用点, 影子返回地址, 实际 x30)。
        #: 真机上 ret 用的是 x30，所以这里记下来的每一条都是「真机会跳错地方」。
        self.lr_mismatches: List[Tuple[int, int, int]] = []
        self._last = 0
        self._borrow = 0

    # ---- 钩子 ----

    def add_hook(self, address: int, name: str, fn: Callable, assumed: bool = False):
        """注册一个外部地址。

        Args:
            address: 目标地址。
            name: 名称（写进轨迹）。
            fn: 回调，签名 fn(machine) -> 返回值（写进 w0）。
            assumed: True 表示这个返回语义是**假设**，不是逐指令证据。
        """
        self.hooks[address] = (name, fn, assumed)

    # ---- 条件码 ----

    def _set_flags(self, value: int, borrow: int, signed: int = 0):
        """写标志。

        Args:
            value: 减法结果（低 32 位用于判零）。
            borrow: 1 表示被减数 < 减数。
            signed: 带符号差值，供 ge/gt/le/lt 用。
        """
        self._last = value
        self._borrow = borrow
        self._signed = signed

    @staticmethod
    def _sx(value: int, bits: int) -> int:
        """把 value 按 bits 位做符号扩展。

        条件码 ge/gt/le/lt/mi/pl 全部只看带符号差值，而 w 形式的比较必须先
        截到 32 位再扩展——否则 `cmp w0, #0x10` 遇到 w0=0xFFFFFFFF（卡读
        失败）会被当成正数，`b.ge` 误判成立，loader 的 31+120 次重试环整个
        消失。

        Args:
            value: 原始差值/和。
            bits: 寄存器宽度（32 或 64）。

        Returns:
            符号扩展后的整数。
        """
        value &= (1 << bits) - 1
        return value - (1 << bits) if value & (1 << (bits - 1)) else value

    def _cond(self, condition: str) -> bool:
        """判条件码（补齐 ge/gt/le/lt/mi/pl/hs/lo/hi/ls/cs/cc）。

        Args:
            condition: 条件码。

        Returns:
            True 表示成立。
        """
        if condition == "al":
            return True
        if condition == "nv":
            return False
        if condition in ("cs",):
            condition = "hs"
        if condition in ("cc",):
            condition = "lo"
        last = self._last
        borrow = self._borrow
        if condition == "eq":
            return last == 0
        if condition == "ne":
            return last != 0
        if condition == "hs":
            return borrow == 0
        if condition == "lo":
            return borrow == 1
        if condition == "hi":
            return borrow == 0 and last != 0
        if condition == "ls":
            return borrow == 1 or last == 0
        signed = getattr(self, "_signed", 0)
        if condition == "mi":
            return signed < 0
        if condition == "pl":
            return signed >= 0
        if condition == "ge":
            return signed >= 0
        if condition == "gt":
            return signed > 0
        if condition == "le":
            return signed <= 0
        if condition == "lt":
            return signed < 0
        raise a64sim.A64Error("不支持的条件码 %r" % condition)

    # ---- 寻址 ----

    def _pair_address(self, ops):
        """解析 `stp x29, x30, [sp, #-0x30]!` / `ldp x29, x30, [sp], #0x30`。

        Args:
            ops: 去掉两个寄存器后的操作数尾部。

        Returns:
            (基址寄存器名, 偏移, 是否前索引, 后索引增量)。
        """
        text = " ".join(part.strip() for part in ops).replace(",", " ")
        start = text.index("[")
        end = text.rindex("]")
        inner = text[start + 1:end]
        tail = text[end + 1:].strip()
        parts = [item for item in inner.split() if item]
        base = parts[0]
        offset = a64sim._num(parts[1]) if len(parts) > 1 else 0
        pre = tail.endswith("!")
        post = 0
        if tail and not pre:
            post = a64sim._num(tail)
        return base, offset, pre, post

    def _address(self, ops):
        """解析基址 + 偏移，**补上寄存器变址**。

        a64sim 的 `_address` 对第二个分量一律走 `_num()`，而 `_num("x8")` 会
        正则匹配出数字 8——于是 `ldrb w9, [x1, x8]` 被当成「x1 + 8」，变址
        寄存器永远不前进。原厂 S9AUTO 的本地 memcpy（body+0x62C：
        `ldrb w9,[x1,x8]` / `strb w9,[x0,x8]` / `add x8,x8,#1`）就是这么被
        跑坏的：0x28 次循环全都读模板 +8、写记录 +8，记录里只有 +0x08 那
        一个字被填上 0x40，其余全零，FILE_OPEN 于是拿不到句柄。

        这里按 `#` 前缀区分立即数与变址寄存器，并支持
        `[xN, xM]` / `[xN, xM, lsl #n]` / `[xN, wM, sxtw #n]` / `[xN, wM, uxtw #n]`。

        Args:
            ops: 去掉目标寄存器后的操作数尾部。

        Returns:
            (基址寄存器名, 已解析的偏移)。
        """
        text = " ".join(part.strip() for part in ops).replace(",", " ")
        if "[" not in text:
            return super(RehearsalMachine, self)._address(ops)
        inner = text[text.index("[") + 1:text.rindex("]")]
        parts = [item for item in inner.split() if item]
        base = parts[0]
        if len(parts) == 1:
            return base, 0
        index_text = parts[1]
        if index_text.startswith("#"):
            return base, a64sim._num(index_text)
        # 变址寄存器：把它的**当前值**算成偏移。
        number = a64sim._reg(index_text)
        value = 0 if number == 32 else self.get(number)
        extend = parts[2].lower() if len(parts) > 2 else ""
        shift = a64sim._num(parts[-1]) if len(parts) > 2 else 0
        if index_text.lower().startswith("w"):
            value &= 0xFFFFFFFF
            if extend.startswith("sxtw") and value & 0x80000000:
                value -= 0x100000000
        return base, (value << shift) & 0xFFFFFFFFFFFFFFFF

    def _mov_wide(self, name, ops):
        """mov / movz / movn 带立即数：按**全宽**装载。

        a64sim 的 `_mov` 把立即数 `& 0xFFFF`（只认 movz 的 16 位立即数），而
        capstone 会把带移位的 movz 折叠成一个全宽立即数（`movz w2, #4, lsl #18`
        → `mov w2, #0x40000`）、把 movn 折叠成负数（`mov x0, #-1`）。于是
        原厂 S9AUTO 里 `mov w1, #0x50000`（FILE_READ 长度）和
        `mov w2, #0x40000`（卡读 S9QL45 的长度）都被装成 0——这条链就断在
        「卡读返回 0 字节」。这里按全宽装，w 目标再截到 32 位。

        Args:
            name: mov / movz / movn。
            ops: 操作数列表。

        Returns:
            False。
        """
        target = a64sim._reg(ops[0])
        value = a64sim._num(ops[1])
        shift = 0
        for extra in ops[2:]:
            if "lsl" in extra:
                shift = a64sim._num(extra)
        if name == "movn":
            result = ~((value & 0xFFFF) << shift) & 0xFFFFFFFFFFFFFFFF
        else:
            result = (value << shift) & 0xFFFFFFFFFFFFFFFF
        if ops[0].strip().lower().startswith("w"):
            result &= 0xFFFFFFFF
        self.put(target, result)
        self.pc += 1
        return False

    # ---- 指令分派 ----

    def step(self, mnemonic, operands, address):
        """执行一条指令（覆盖父类）。

        彩排器不允许因为「没实现的指令」崩掉：这里把任何 A64Error 都转成
        「unsupported 停机」，把现场记下来，绝不伪造成功。

        Args:
            mnemonic: 助记符。
            operands: 操作数。
            address: 本条地址。

        Returns:
            False（停机由 self.halt 表达）。
        """
        try:
            return self._step_inner(mnemonic, operands, address)
        except a64sim.A64Error as error:
            self._halt_unsupported(address, mnemonic, operands, error)
            return False

    def _halt_unsupported(self, address, mnemonic, operands, error):
        """把「执行不了的指令」记成停机现场。

        Args:
            address: 指令地址。
            mnemonic: 助记符。
            operands: 操作数文本。
            error: 原始异常。
        """
        self.halt = {"status": "unsupported", "site": address,
                     "text": "%s %s" % (mnemonic, operands),
                     "error": str(error),
                     "regs": {name_text: "0x%X" % self.regs[index]
                              for name_text, index in
                              (("x0", 0), ("x1", 1), ("x2", 2), ("x3", 3),
                               ("x8", 8), ("x9", 9), ("x19", 19), ("x20", 20),
                               ("x21", 21), ("x22", 22), ("x23", 23),
                               ("x24", 24), ("x25", 25), ("x26", 26),
                               ("x29", 29), ("x30", 30))}}

    def _step_inner(self, mnemonic, operands, address):
        """执行一条指令（覆盖父类）。

        Args:
            mnemonic: 助记符。
            operands: 操作数。
            address: 本条地址。

        Returns:
            False（停机由 self.halt 表达）。
        """
        ops = [item.strip() for item in operands.split(",")] if operands else []
        name = mnemonic.lower()

        if name.startswith(".byte") or name in (".word", ".quad", ".ascii"):
            self.halt = {"status": "data_executed", "site": address,
                        "text": "%s %s" % (mnemonic, operands)}
            return False
        if name in ("udf", "nop", "hint", "isb", "dsb", "dmb", "dc", "ic",
                    "bti", "paciasp", "autiasp"):
            self.pc += 1
            return False
        if name in ("ldp", "stp"):
            return self._pair(name, ops)
        if name in ("stlr", "stlrw", "ldar", "ldarw"):
            return self._exclusive(name, ops)
        if name == "cmn":
            return self._cmn(ops)
        if name == "ccmp":
            return self._ccmp(ops)
        if name == "cset":
            self.put(a64sim._reg(ops[0]), 1 if self._cond(ops[1]) else 0)
            self.pc += 1
            return False
        if name == "csel":
            pick = ops[1] if self._cond(ops[3]) else ops[2]
            self.put(a64sim._reg(ops[0]), self.get(a64sim._reg(pick)))
            self.pc += 1
            return False
        if name == "umaddl":
            left = self.get(a64sim._reg(ops[1])) & 0xFFFFFFFF
            right = self.get(a64sim._reg(ops[2])) & 0xFFFFFFFF
            self.put(a64sim._reg(ops[0]),
                     (left * right + self.get(a64sim._reg(ops[3])))
                     & 0xFFFFFFFFFFFFFFFF)
            self.pc += 1
            return False
        if name == "mrs":
            # CTR_EL0：IminLine=DminLine=4 → 64 字节 cache line。
            self.put(a64sim._reg(ops[0]), 0x00040004)
            self.pc += 1
            return False
        if name in ("bfi", "bfxil", "bfm", "ubfx", "sbfx", "ubfiz", "sbfiz"):
            return self._bitfield(name, ops)
        if name == "extr":
            return self._extr(ops)
        if name in ("clz", "cls", "rbit", "rev", "rev16", "rev32"):
            return self._bitops(name, ops)
        if name in ("and", "ands", "orr", "orrs", "eor", "eors", "bic",
                    "bics", "orn", "orns", "eon", "eons", "tst"):
            return self._logical(name, ops)
        if name in ("udiv", "sdiv"):
            return self._divide(name, ops)
        if name in ("msub", "madd"):
            return self._mul_add(name, ops)
        if name in ("umull", "smull", "umulh", "smulh"):
            return self._wide_mul(name, ops)
        if name == "csetm":
            return self._csetm(ops)
        if name == "ccmn":
            return self._ccmn(ops)
        if name in ("msr", "at", "clrex", "tlbi", "yield", "wfe", "wfi",
                    "sev", "sevl", "esb", "sb"):
            # 系统寄存器 / 地址翻译 / 独占监视器清除：单线程彩排里是空操作，
            # 真机上由固件自己的中断与 MMU 状态决定，彩排不猜。
            self.pc += 1
            return False
        if name in ("ldxr", "ldaxr"):
            return self._exclusive_load(name, ops)
        if name in ("stxr", "stlxr", "stxrb", "stlxrb", "stxrh", "stlxrh"):
            return self._exclusive_store(name, ops)
        if name in ("ldxp", "ldaxp"):
            return self._pair("ldp", ops)
        if name in ("stnp", "ldnp"):
            return self._pair("stp" if name == "stnp" else "ldp", ops)
        if name in ("ldaddb", "ldaddh", "ldaddw", "ldaddx",
                    "ldclrb", "ldclrh", "ldclrw", "ldclrx",
                    "ldeorb", "ldeorh", "ldeorw", "ldeorx",
                    "ldsetb", "ldseth", "ldsetw", "ldsetx"):
            return self._atomic_rmw(name, ops)
        if name in ("ldurh", "ldapurh", "ldursh", "ldursb", "ldapur",
                    "ldapurb"):
            return self._load_half(name, ops)
        if name in ("ldr", "ldrsw") and len(ops) == 2 \
                and not ops[1].strip().startswith("["):
            return self._literal_load(name, ops)
        if name.startswith("bc."):
            return self._control(name, ops, address)
        if name == "mvn":
            target = ops[0].strip().lower()
            value = (self.get(a64sim._reg(ops[1]))
                     if a64sim._is_reg(ops[1]) else a64sim._num(ops[1]))
            self.put(a64sim._reg(ops[0]), self._mask_for(target, ~value))
            self.pc += 1
            return False
        if name in ("sxtb", "sxth", "sxtw", "uxtb", "uxth", "uxtw"):
            return self._extend(name, ops)
        if name in ("cinc", "cdec", "cneg", "cinv",
                    "csinc", "csinv", "csneg"):
            return self._cond_op(name, ops)
        if name in ("lslv", "lsrv", "asrv", "rorv"):
            return self._shiftv(name, ops)
        if name in ("lsl", "lsr", "asr", "ror") and len(ops) >= 3 \
                and a64sim._is_reg(ops[2]):
            # capstone 把 lslv/lsrv/asrv/rorv 渲染成「lsl w14, w10, w9」这种
            # 寄存器位数形态，而 a64sim 的 _shift 用 _num(ops[-1]) 取位数：
            # "w9" 会被解析成数字 9，于是 `lsl w14, w10, w9` 恒等于 1<<9。
            # 原厂 S9QL45 的工作门 1 正是 `lsl w14, w10, w9`（1<<下标），
            # 走错分支会把 12 个门的失败位压成同一个 0x200，所以这里按
            # 寄存器位数改走 _shiftv。
            return self._shiftv(name + "v", ops)
        if name == "ldrsw":
            base_text, offset = self._address(ops[1:])
            address = (self.get(a64sim._reg(base_text)) + offset)
            value = self.mem.read(address & 0xFFFFFFFFFFFFFFFF, 4)
            if value & 0x80000000:
                value -= 0x100000000
            self.put(a64sim._reg(ops[0]), value & 0xFFFFFFFFFFFFFFFF)
            self.pc += 1
            return False
        if name in ("adc", "adcs", "sbc", "sbcs"):
            return self._addc(name, ops)
        if name in ("adr", "adrp"):
            self.put(a64sim._reg(ops[0]), a64sim._num(ops[1]))
            self.pc += 1
            return False
        if name in ("mov", "movz", "movn") and len(ops) > 1 \
                and not a64sim._is_reg(ops[1]):
            return self._mov_wide(name, ops)
        if name == "cmp":
            return self._cmp(ops)
        if name in ("subs", "adds"):
            return self._addsub_flags(name, ops)
        if name in ("ret", "bl", "blr", "br", "b", "cbz", "cbnz",
                    "tbnz", "tbz") or name.startswith("b."):
            return self._control(name, ops, address)
        try:
            result = super(RehearsalMachine, self).step(
                mnemonic, operands, address)
        except a64sim.A64Error as error:
            # 彩排器不允许因为「没实现的指令」崩掉：停机并把现场记下来。
            self.halt = {"status": "unsupported", "site": address,
                         "text": "%s %s" % (mnemonic, operands),
                         "error": str(error),
                         "regs": {name_text: "0x%X" % self.regs[index]
                                  for name_text, index in
                                  (("x0", 0), ("x1", 1), ("x2", 2),
                                   ("x3", 3), ("x8", 8), ("x9", 9),
                                   ("x19", 19), ("x20", 20), ("x21", 21),
                                   ("x22", 22), ("x23", 23), ("x24", 24),
                                   ("x25", 25), ("x26", 26), ("x29", 29),
                                   ("x30", 30))}}
            return False
        # a64sim 写 w 寄存器不截断到 32 位，真机会；这里补上，否则轨迹里的
        # 返回码会带着高 32 位，看起来像 0x5339552E1 这种 36 位值。
        if ops and ops[0].strip().lower().startswith("w") and name not in (
                "str", "strb", "strh", "stur", "sturb", "sturh", "cmp", "tst",
                "cbz", "cbnz", "tbnz", "tbz") and not name.startswith("b."):
            number = a64sim._reg(ops[0])
            if number != 32:
                self.regs[number] &= 0xFFFFFFFF
        return result

    @staticmethod
    def _mask_for(target: str, value: int) -> int:
        """按目标寄存器宽度截断一个值。

        Args:
            target: 目标寄存器文本（w0 / x0）。
            value: 原始值。

        Returns:
            截断后的值。
        """
        return value & (0xFFFFFFFF if target.strip().lower().startswith("w")
                        else 0xFFFFFFFFFFFFFFFF)

    def _logical(self, name, ops):
        """逻辑运算全家（含 a64sim 没实现的 bic/bics/orrs/eors/orn/eon）。

        a64sim 的 _logic 只认 and/orr/eor/ands/tst，而且 ands 的标志是按
        低 32 位算的（x 宽度会判错零）。模块里 `bics wzr, w22, w8` 这种
        「只设标志不写寄存器」的形态也在这一族里，所以整族在这里重做：
        按目标寄存器宽度截断、按 N/Z/C/V 写标志、目标为 wzr/xzr 时不写回。

        Args:
            name: 助记符。
            ops: 操作数文本（capstone 的 op_str 切分结果）。

        Returns:
            False。
        """
        tst = name == "tst"
        # 只认通用寄存器与立即数：SVE / NEON 形态（z0.s、v31.8b…）在这里
        # 不能「照着算」，必须原样报不支持，否则会把数据当成指令执行。
        for text in ops[:3]:
            low = text.strip().lower()
            if low.startswith("#") or a64sim._is_reg(low):
                continue
            try:
                int(low, 0)
                continue
            except ValueError:
                raise a64sim.A64Error("不支持的指令 %r %r"
                                      % (name, ", ".join(ops)))
        if ops[3:] and not any(kind in ",".join(ops[3:]).lower()
                               for kind in ("lsl", "lsr", "asr", "ror")):
            raise a64sim.A64Error("不支持的指令 %r %r"
                                  % (name, ", ".join(ops)))
        target_text = ops[0].strip().lower()
        bits = 32 if target_text.startswith("w") else 64
        mask = (1 << bits) - 1
        if tst:
            left = self.get(a64sim._reg(ops[0])) & mask
            right_text = ops[1]
            rest = ops[2:]
        else:
            left = self.get(a64sim._reg(ops[1])) & mask
            right_text = ops[2]
            rest = ops[3:]
        if a64sim._is_reg(right_text):
            right = self.get(a64sim._reg(right_text)) & mask
        else:
            right = a64sim._num(right_text) & mask
        carry = None
        if rest:
            shift_text = ",".join(rest).lower()
            amount = a64sim._num(shift_text)
            if "lsl" in shift_text:
                if amount:
                    carry = (right >> (bits - amount)) & 1
                right = (right << amount) & mask
            elif "lsr" in shift_text:
                if amount:
                    carry = (right >> (amount - 1)) & 1
                right = (right >> amount) & mask
            elif "asr" in shift_text:
                if amount:
                    carry = (right >> (amount - 1)) & 1
                signed = right - (1 << bits) if right & (1 << (bits - 1)) else right
                right = (signed >> amount) & mask
            elif "ror" in shift_text:
                if amount:
                    carry = (right >> (amount - 1)) & 1
                    right = ((right >> amount) | (right << (bits - amount))) & mask
        if name in ("and", "ands", "tst"):
            value = left & right
        elif name in ("orr", "orrs"):
            value = left | right
        elif name in ("eor", "eors"):
            value = left ^ right
        elif name in ("bic", "bics"):
            value = left & (~right & mask)
        elif name in ("orn", "orns"):
            value = left | (~right & mask)
        else:  # eon / eons
            value = left ^ (~right & mask)
        value &= mask
        if not tst:
            self.put(a64sim._reg(ops[0]), value)
        if name.endswith("s") or tst:
            signed = value - (1 << bits) if value & (1 << (bits - 1)) else value
            if carry is None:
                carry_flag = 0 if self._borrow else 1  # 没有移位：进位保持不变
            else:
                carry_flag = carry
            self._set_flags(value, 0 if carry_flag else 1, signed)
        self.pc += 1
        return False

    def _divide(self, name, ops):
        """udiv / sdiv（除数为 0 时 ARM 规定结果是 0，不产生异常）。"""
        target = ops[0].strip().lower()
        bits = 32 if target.startswith("w") else 64
        mask = (1 << bits) - 1
        left = self.get(a64sim._reg(ops[1])) & mask
        right = self.get(a64sim._reg(ops[2])) & mask
        if right == 0:
            value = 0
        elif name == "udiv":
            value = left // right
        else:
            left_s = left - (1 << bits) if left & (1 << (bits - 1)) else left
            right_s = right - (1 << bits) if right & (1 << (bits - 1)) else right
            quotient = abs(left_s) // abs(right_s)
            value = -quotient if (left_s < 0) != (right_s < 0) else quotient
        self.put(a64sim._reg(ops[0]), value & mask)
        self.pc += 1
        return False

    def _mul_add(self, name, ops):
        """madd / msub：a ± (n * m)。"""
        target = ops[0].strip().lower()
        bits = 32 if target.startswith("w") else 64
        mask = (1 << bits) - 1
        left = self.get(a64sim._reg(ops[1])) & mask
        right = self.get(a64sim._reg(ops[2])) & mask
        addend = self.get(a64sim._reg(ops[3])) & mask
        product = (left * right) & mask
        value = (addend + product) & mask if name == "madd" \
            else (addend - product) & mask
        self.put(a64sim._reg(ops[0]), value)
        self.pc += 1
        return False

    def _wide_mul(self, name, ops):
        """umull / smull / umulh / smulh。"""
        if name in ("umull", "smull"):
            left = self.get(a64sim._reg(ops[1])) & 0xFFFFFFFF
            right = self.get(a64sim._reg(ops[2])) & 0xFFFFFFFF
            if name == "smull":
                left = left - (1 << 32) if left & 0x80000000 else left
                right = right - (1 << 32) if right & 0x80000000 else right
            value = left * right
        else:
            left = self.get(a64sim._reg(ops[1])) & 0xFFFFFFFFFFFFFFFF
            right = self.get(a64sim._reg(ops[2])) & 0xFFFFFFFFFFFFFFFF
            if name == "smulh":
                left = left - (1 << 64) if left & (1 << 63) else left
                right = right - (1 << 64) if right & (1 << 63) else right
            value = (left * right) >> 64
        self.put(a64sim._reg(ops[0]), value & 0xFFFFFFFFFFFFFFFF)
        self.pc += 1
        return False

    def _csetm(self, ops):
        """csetm：条件成立写全 1，否则写 0。"""
        target = ops[0].strip().lower()
        bits = 32 if target.startswith("w") else 64
        mask = (1 << bits) - 1
        self.put(a64sim._reg(ops[0]),
                 mask if self._cond(ops[1].strip().lower()) else 0)
        self.pc += 1
        return False

    def _ccmn(self, ops):
        """ccmn：条件成立做加法比较，否则把标志设成 nzcv 立即数。"""
        if self._cond(ops[3].strip().lower()):
            return self._cmn(ops[:2])
        nzcv = a64sim._num(ops[2])
        self._last = 0 if nzcv & 0x4 else 1
        self._borrow = 0 if nzcv & 0x2 else 1
        self._signed = -1 if nzcv & 0x8 else 0
        self.pc += 1
        return False

    def _exclusive_load(self, name, ops):
        """ldxr / ldaxr：独占读，彩排里当普通读。"""
        base_text, offset = self._address(ops[1:])
        address = (self.get(a64sim._reg(base_text)) + offset) & 0xFFFFFFFFFFFFFFFF
        width = 4 if ops[0].strip().lower().startswith("w") else 8
        self.put(a64sim._reg(ops[0]), self.mem.read(address, width))
        self.pc += 1
        return False

    def _exclusive_store(self, name, ops):
        """stxr / stlxr / stxrb / stxrh：独占写，彩排里永远成功（状态写 0）。"""
        width = 1 if name.endswith("b") else (2 if name.endswith("h") else
                                             (4 if ops[1].strip().lower()
                                              .startswith("w") else 8))
        base_text, offset = self._address(ops[2:])
        address = (self.get(a64sim._reg(base_text)) + offset) & 0xFFFFFFFFFFFFFFFF
        self.mem.write(address, width, self.get(a64sim._reg(ops[1])))
        self.put(a64sim._reg(ops[0]), 0)
        self.pc += 1
        return False

    def _atomic_rmw(self, name, ops):
        """LSE 原子读改写：ldadd / ldclr / ldeor / ldset。

        操作数顺序是「要写的值、收旧值的目的寄存器、地址」。
        """
        width = {"b": 1, "h": 2, "w": 4, "x": 8}[name[-1]]
        mask = (1 << (width * 8)) - 1
        base_text, offset = self._address(ops[2:])
        address = (self.get(a64sim._reg(base_text)) + offset) & 0xFFFFFFFFFFFFFFFF
        old = self.mem.read(address, width)
        operand = self.get(a64sim._reg(ops[0])) & mask
        if name.startswith("ldadd"):
            new = (old + operand) & mask
        elif name.startswith("ldclr"):
            new = old & (~operand & mask)
        elif name.startswith("ldeor"):
            new = old ^ operand
        else:  # ldset
            new = old | operand
        self.mem.write(address, width, new)
        self.put(a64sim._reg(ops[1]), old)
        self.pc += 1
        return False

    def _literal_load(self, name, ops):
        """ldr xN, #imm：PC 相对字面量，capstone 直接给绝对地址。

        只认通用寄存器；s/d/q/v 形态是浮点字面量，彩排机没有浮点寄存器，
        原样报不支持。
        """
        target = ops[0].strip().lower()
        if not target.startswith(("x", "w")):
            raise a64sim.A64Error("不支持的指令 %r %r"
                                  % (name, ", ".join(ops)))
        width = 4 if target.startswith("w") else 8
        value = self.mem.read(a64sim._num(ops[1]), width)
        if name == "ldrsw" and value & 0x80000000:
            value -= 0x100000000
        self.put(a64sim._reg(ops[0]), value & 0xFFFFFFFFFFFFFFFF)
        self.pc += 1
        return False

    def _load_half(self, name, ops):
        """ldurh / ldapurh / ldursh / ldursb / ldapur / ldapurb。"""
        base_text, offset = self._address(ops[1:])
        address = (self.get(a64sim._reg(base_text)) + offset) & 0xFFFFFFFFFFFFFFFF
        width = 1 if name.endswith("b") else (2 if name.endswith("h") else
                                             (4 if ops[0].strip().lower()
                                              .startswith("w") else 8))
        value = self.mem.read(address, width)
        if "ldurs" in name:
            bits = width * 8
            if value & (1 << (bits - 1)):
                value -= (1 << bits)
        self.put(a64sim._reg(ops[0]), value & 0xFFFFFFFFFFFFFFFF)
        self.pc += 1
        return False

    def _bitfield(self, name, ops):
        """bfi / bfxil / bfm / ubfx / sbfx / ubfiz / sbfiz。"""
        target = ops[0].strip().lower()
        bits = 32 if target.startswith("w") else 64
        mask = (1 << bits) - 1
        source = self.get(a64sim._reg(ops[1])) & mask
        lsb = a64sim._num(ops[2])
        width = a64sim._num(ops[3])
        field = (1 << width) - 1
        if name in ("ubfx", "sbfx"):
            value = (source >> lsb) & field
            if name == "sbfx" and value & (1 << (width - 1)):
                value -= (1 << width)
        elif name in ("ubfiz", "sbfiz"):
            value = source & field
            if name == "sbfiz" and value & (1 << (width - 1)):
                value -= (1 << width)
            value = (value << lsb) & mask
        else:
            dest = self.get(a64sim._reg(ops[0])) & mask
            if name == "bfi" or (name == "bfm" and lsb + width > bits):
                value = (dest & ~(field << lsb)) | ((source & field) << lsb)
            else:
                value = (dest & ~field) | ((source >> lsb) & field)
        self.put(a64sim._reg(ops[0]), self._mask_for(target, value))
        self.pc += 1
        return False

    def _extr(self, ops):
        """extr Xd, Xn, Xm, #lsb —— 从 (Xn:Xm) 右移 lsb 取低位。"""
        target = ops[0].strip().lower()
        bits = 32 if target.startswith("w") else 64
        high = self.get(a64sim._reg(ops[1])) & ((1 << bits) - 1)
        low = self.get(a64sim._reg(ops[2])) & ((1 << bits) - 1)
        lsb = a64sim._num(ops[3])
        value = low if lsb == 0 else ((high << bits) | low) >> lsb
        self.put(a64sim._reg(ops[0]), self._mask_for(target, value))
        self.pc += 1
        return False

    def _bitops(self, name, ops):
        """clz / cls / rbit / rev / rev16 / rev32。"""
        target = ops[0].strip().lower()
        source_text = ops[1].strip().lower()
        bits = 32 if source_text.startswith("w") else 64
        value = self.get(a64sim._reg(ops[1])) & ((1 << bits) - 1)
        if name == "clz":
            result = bits - value.bit_length()
        elif name == "cls":
            result = bits - 1 - (value ^ (value >> (bits - 1))).bit_length()
        elif name == "rbit":
            result = int(format(value, "0%db" % bits)[::-1], 2)
        elif name == "rev":
            result = int.from_bytes(value.to_bytes(bits // 8, "little"),
                                    "big")
        elif name == "rev32":
            half = value.to_bytes(bits // 8, "little")
            result = 0
            for index in range(0, len(half), 4):
                result |= int.from_bytes(half[index:index + 4][::-1],
                                         "little") << (index * 8)
        else:  # rev16
            raw = value.to_bytes(bits // 8, "little")
            result = 0
            for index in range(0, len(raw), 2):
                result |= int.from_bytes(raw[index:index + 2][::-1],
                                         "little") << (index * 8)
        self.put(a64sim._reg(ops[0]), self._mask_for(target, result))
        self.pc += 1
        return False

    def _extend(self, name, ops):
        """sxtb / sxth / sxtw / uxtb / uxth / uxtw。"""
        value = self.get(a64sim._reg(ops[1]))
        width = {"sxtb": 8, "uxtb": 8, "sxth": 16, "uxth": 16,
                 "sxtw": 32, "uxtw": 32}[name]
        result = value & ((1 << width) - 1)
        if name.startswith("s") and result & (1 << (width - 1)):
            result -= (1 << width)
        self.put(a64sim._reg(ops[0]),
                 self._mask_for(ops[0].strip().lower(), result))
        self.pc += 1
        return False

    def _cond_op(self, name, ops):
        """cinc / cdec / cneg / cinv / csinc / csinv / csneg。"""
        base = self.get(a64sim._reg(ops[1]))
        if name.startswith("cs"):
            alternate = self.get(a64sim._reg(ops[2]))
            taken = self._cond(ops[3])
        else:
            alternate = 0
            taken = self._cond(ops[2])
        if name in ("cinc", "cdec", "cneg", "cinv"):
            if name == "cinc":
                result = base + 1 if taken else base
            elif name == "cdec":
                result = base - 1 if taken else base
            elif name == "cneg":
                result = -base if taken else base
            else:
                result = ~base if taken else base
        else:
            if name == "csinc":
                result = base if taken else alternate + 1
            elif name == "csinv":
                result = base if taken else ~alternate
            else:
                result = base if taken else -alternate
        self.put(a64sim._reg(ops[0]),
                 self._mask_for(ops[0].strip().lower(), result))
        self.pc += 1
        return False

    def _shiftv(self, name, ops):
        """lslv / lsrv / asrv / rorv。"""
        target = ops[0].strip().lower()
        bits = 32 if target.startswith("w") else 64
        mask = (1 << bits) - 1
        value = self.get(a64sim._reg(ops[1])) & mask
        amount = self.get(a64sim._reg(ops[2])) & (bits - 1)
        if name == "lslv":
            result = value << amount
        elif name == "lsrv":
            result = value >> amount
        elif name == "asrv":
            signed = value - (1 << bits) if value & (1 << (bits - 1)) else value
            result = signed >> amount
        else:
            result = ((value >> amount) | (value << (bits - amount))) \
                if amount else value
        self.put(a64sim._reg(ops[0]), self._mask_for(target, result))
        self.pc += 1
        return False

    def _addc(self, name, ops):
        """adc / adcs / sbc / sbcs（带进位/借位）。"""
        target = ops[0].strip().lower()
        bits = 32 if target.startswith("w") else 64
        mask = (1 << bits) - 1
        left = self.get(a64sim._reg(ops[1])) & mask
        right = (self.get(a64sim._reg(ops[2])) if a64sim._is_reg(ops[2])
                 else a64sim._num(ops[2])) & mask
        carry = 0 if self._borrow else 1
        if name.startswith("adc"):
            total = left + right + carry
        else:
            total = left - right - (1 - carry)
        self.put(a64sim._reg(ops[0]), self._mask_for(target, total))
        if name.endswith("s"):
            if name.startswith("adc"):
                self._set_flags(total & mask, 0 if (total >> bits) else 1,
                                self._sx(total, bits))
            else:
                self._set_flags(total & mask, 1 if left < right else 0,
                                self._sx(left - right, bits))
        self.pc += 1
        return False

    def _pair(self, name, ops):
        """ldp / stp（含 w 对、前索引、后索引写回）。"""
        first = a64sim._reg(ops[0])
        second = a64sim._reg(ops[1])
        width = 4 if ops[0].strip().lower().startswith("w") else 8
        base_text, offset, pre, post = self._pair_address(ops[2:])
        base = self.get(a64sim._reg(base_text))
        address = (base + offset) & 0xFFFFFFFFFFFFFFFF
        if name == "stp":
            self.mem.write(address, width, self.get(first))
            self.mem.write(address + width, width, self.get(second))
        else:
            self.put(first, self.mem.read(address, width))
            self.put(second, self.mem.read(address + width, width))
        if pre:
            self.put(a64sim._reg(base_text), address)
        elif post:
            self.put(a64sim._reg(base_text),
                     (base + post) & 0xFFFFFFFFFFFFFFFF)
        self.pc += 1
        return False

    def _exclusive(self, name, ops):
        """stlr / ldar（当成普通 8/4 字节访存）。"""
        base_text, offset = self._address(ops[1:])
        address = (self.get(a64sim._reg(base_text)) + offset) & 0xFFFFFFFFFFFFFFFF
        width = 4 if name.endswith("w") or ops[0].strip().lower().startswith("w") else 8
        if name.startswith("stl"):
            self.mem.write(address, width, self.get(a64sim._reg(ops[0])))
        else:
            self.put(a64sim._reg(ops[0]), self.mem.read(address, width))
        self.pc += 1
        return False

    def _cmp(self, ops):
        """cmp：x 寄存器按 64 位比，w 寄存器按 32 位比。"""
        wide = ops[0].strip().lower().startswith("x")
        mask = 0xFFFFFFFFFFFFFFFF if wide else 0xFFFFFFFF
        left = self.get(a64sim._reg(ops[0])) & mask
        if a64sim._is_reg(ops[1]):
            right = self.get(a64sim._reg(ops[1])) & mask
        else:
            right = a64sim._num(ops[1]) & mask
        if self.gate_probe is not None and self.last_fw_read is not None:
            address, value, stamp = self.last_fw_read
            self.last_fw_read = None
            window = self.gate_window
            inside = window is None or (
                window[0] <= self.rows[self.pc][0] < window[1])
            if inside and getattr(self, "ops", 0) - stamp <= 8:
                if left == value and right != value:
                    self.gate_probe.append((address, right & 0xFFFFFFFF))
                elif right == value and left != value:
                    self.gate_probe.append((address, left & 0xFFFFFFFF))
        self._set_flags((left - right) & mask, 1 if left < right else 0,
                        self._sx(left - right, 64 if wide else 32))
        self.pc += 1
        return False

    def _cmn(self, ops):
        """cmn：加法设进位（C=1 表示无借位）。"""
        left = self.get(a64sim._reg(ops[0])) & 0xFFFFFFFF
        if a64sim._is_reg(ops[1]):
            right = self.get(a64sim._reg(ops[1])) & 0xFFFFFFFF
        else:
            right = a64sim._num(ops[1]) & 0xFFFFFFFF
        total = left + right
        carry = total >> 32
        self._set_flags(total & 0xFFFFFFFF, 0 if carry else 1,
                        self._sx(total, 32))
        self.pc += 1
        return False

    def _addsub_flags(self, name, ops):
        """subs / adds：算结果并写标志。"""
        wide = ops[0].strip().lower().startswith("x")
        bits = 64 if wide else 32
        mask = (1 << bits) - 1
        left = self.get(a64sim._reg(ops[1])) & mask
        if a64sim._is_reg(ops[2]):
            right = self.get(a64sim._reg(ops[2])) & mask
        else:
            right = a64sim._num(ops[2]) & mask
        if name == "subs":
            value = (left - right) & mask
            self._set_flags(value, 1 if left < right else 0,
                            self._sx(left - right, bits))
        else:
            total = left + right
            value = total & mask
            self._set_flags(value, 0 if total >> bits else 1,
                            self._sx(total, bits))
        self.put(a64sim._reg(ops[0]), value)
        self.pc += 1
        return False

    def _ccmp(self, ops):
        """ccmp：条件成立就真比较，否则把标志设成 nzcv 立即数。"""
        if self._cond(ops[3]):
            return self._cmp(ops[:2])
        nzcv = a64sim._num(ops[2])
        self._last = 0 if nzcv & 0x4 else 1
        self._borrow = 0 if nzcv & 0x2 else 1
        self._signed = -1 if nzcv & 0x8 else 0
        self.pc += 1
        return False

    def _control(self, name, ops, address):
        """控制流：带影子调用栈，序列外目标路由到钩子表。"""
        if name == "ret":
            if self._stack:
                target = self._stack.pop()
                link = self.get(30)
                if link != target:
                    self.lr_mismatches.append((address, target, link))
                pending = self._probe_returns.pop(target, None)
                if pending is not None:
                    pending.ret = self.get(0)
                    pending.note += "；入口返回 w0=0x%X" % (
                        self.get(0) & 0xFFFFFFFF)
                if target in self.by_pc:
                    self.pc = self.by_pc[target]
                    return False
                self._external(target, address, "ret")
                return False
            self.halt = {"status": "returned", "site": address,
                        "w0": self.get(0) & 0xFFFFFFFF}
            return False
        if name in ("bl", "blr"):
            target = (self.get(a64sim._reg(ops[0])) if name == "blr"
                      else a64sim._num(ops[0]))
            self.regs[30] = address + 4
            self._probe(target, address, name)
            if target in self.by_pc:
                self._stack.append(address + 4)
                self.pc = self.by_pc[target]
                return False
            self._external(target, address, name)
            return False
        if name in ("br", "b"):
            target = (self.get(a64sim._reg(ops[0])) if name == "br"
                      else a64sim._num(ops[0]))
            self._probe(target, address, name)
            if target in self.by_pc:
                self.pc = self.by_pc[target]
                return False
            self._external(target, address, name)
            return False
        if name in ("cbz", "cbnz"):
            value = self.get(a64sim._reg(ops[0]))
            wide = ops[0].strip().lower().startswith("x")
            mask = 0xFFFFFFFFFFFFFFFF if wide else 0xFFFFFFFF
            zero = (value & mask) == 0
            if (name == "cbz" and zero) or (name == "cbnz" and not zero):
                return self._goto(address, ops[1])
            self.pc += 1
            return False
        if name in ("tbnz", "tbz"):
            value = self.get(a64sim._reg(ops[0]))
            bit = a64sim._num(ops[1])
            set_bit = (value >> bit) & 1
            if (name == "tbnz" and set_bit) or (name == "tbz" and not set_bit):
                return self._goto(address, ops[2])
            self.pc += 1
            return False
        if self._cond(name.split(".", 1)[1]):
            return self._goto(address, ops[0])
        self.pc += 1
        return False

    def _goto(self, address, target_text):
        """跳到 capstone 给出的绝对目标。"""
        value = a64sim._num(target_text)
        if value in self.by_pc:
            self.pc = self.by_pc[value]
            return False
        self._external(value, address, "b")
        return False

    def _probe(self, target, address, kind):
        """入口探针：目标在 probes 里就记一条调用，行为不变。

        Args:
            target: 跳转目标地址。
            address: 当前指令地址。
            kind: bl / blr / br / b。
        """
        name = self.probes.get(target)
        if not name:
            return
        args = tuple(self.get(index) for index in range(4))
        self.calls.append(Call(site=address, target=target, name=name,
                               kind=kind, args=args,
                               note="入口探针：%s 收到 x0=0x%X x1=0x%X"
                               % (name, args[0], args[1])))
        if kind in ("bl", "blr"):
            self._probe_returns[address + 4] = self.calls[-1]

    def _external(self, target, address, kind):
        """序列外的目标：查钩子表，未注册就停机。"""
        args = tuple(self.get(index) for index in range(4))
        entry = self.hooks.get(target)
        if entry is None:
            call = Call(site=address, target=target, name="", kind=kind, args=args,
                        note="未注册")
            self.calls.append(call)
            self.unknown.append(call)
            if not self.explore_unknown:
                self.halt = {"status": "unknown_call", "site": address,
                             "target": target, "args": args}
                return
            # explore 模式：桩返回 0 继续跑，只为把未知调用点一次性列全。
            # 这不是成功判定 —— note 里写明是桩，真机上这些调用的语义未知。
            call.note = "未注册（explore 桩：w0=0，真机行为未知）"
            call.assumed = True
            name, fn, assumed = "", (lambda machine: 0), True
        else:
            name, fn, assumed = entry
            call = Call(site=address, target=target, name=name, kind=kind,
                        args=args, assumed=assumed)
            self.calls.append(call)
        try:
            ret = fn(self)
            call.ret = ret
        except Exception as exc:                      # 钩子自己炸了也要留痕
            call.note = "hook 异常 %r" % (exc,)
            self.halt = {"status": "hook_error", "site": address,
                        "target": target, "error": repr(exc)}
            return
        if kind in ("bl", "blr"):
            self.put(0, ret & 0xFFFFFFFFFFFFFFFF)
            self.pc += 1
            return
        if kind == "ret":
            self.halt = {"status": "returned_external", "site": address,
                        "target": target}
            return
        # br / b 到一个已注册的钩子 = **尾调用**（模块里的 PLT 桩就是这种形态：
        # `bl stub` 压好返回地址，stub 里 `movk x8,#1,lsl #32; br x8` 跳进目标）。
        # 钩子返回后要回到调用者，而不是停机；只有当影子栈里已经没有镜像内
        # 的返回地址时，才说明整条链跳出了彩排范围（wrapper 末尾的 br x0）。
        if self._stack:
            back = self._stack.pop()
            if back in self.by_pc:
                self.put(0, ret & 0xFFFFFFFFFFFFFFFF)
                self.pc = self.by_pc[back]
                call.note = (call.note + " " if call.note else "") + \
                    "尾调用，返回到 0x%X" % back
                return
            self._stack.append(back)
        self.halt = {"status": "tail_jump", "site": address, "target": target,
                    "name": name, "w0": self.get(0) & 0xFFFFFFFF}

    # ---- 驱动 ----

    def run_from(self, start: int, limit: int = 200000) -> str:
        """从 start 跑到停机。

        Args:
            start: 入口地址。
            limit: 指令上限。

        Returns:
            停机状态字符串。
        """
        self.pc = self.by_pc[start]
        self._stack = []
        self.ops = 0
        while self.halt is None:
            if self.ops >= limit:
                self.halt = {"status": "limit", "ops": self.ops}
                break
            self.ops += 1
            address, mnemonic, operands, _raw = self.rows[self.pc]
            self.step(mnemonic, operands, address)
        return self.halt["status"]


# ---------------------------------------------------------------- 彩排 ----

def _cstr(mem, address: int, limit: int = 64) -> str:
    """从内存读 C 字符串。

    Args:
        mem: 内存。
        address: 起始地址。
        limit: 最长字节数。

    Returns:
        字符串。
    """
    out = bytearray()
    for index in range(limit):
        byte = mem.read8(address + index)
        if byte == 0:
            break
        out.append(byte)
    return out.decode("latin-1")


def _basename(name: str) -> str:
    """把 'A:\\S9AUTO.BIN' 归一成 'S9AUTO.BIN'。

    Args:
        name: 卡上路径。

    Returns:
        大写文件名。
    """
    text = name.replace("\\", "/")
    if ":" in text:
        text = text.split(":", 1)[1]
    return text.rsplit("/", 1)[-1].upper()


def rehearse(card_files: Dict[str, bytes],
             module: str = "S9AUTO.BIN",
             card_init: int = 1,
             file_open_mode: str = "factory",
             file_read_pointer: str = "zero",
             follow_module: bool = False,
             seed_version_gate: bool = True,
             firmware_words: Optional[Dict[int, int]] = None,
             explore_unknown: bool = False,
             collect_gate: bool = False,
             seed_branch_gate: bool = False,
             pointer_stock: bool = True,
             alloc_base: int = 0x11F200000,
             stage2_base: int = 0x11F300000,
             limit: int = 200000,
             patch_file: Optional[str] = None,
             patch_base: int = 0x11F502600,
             extra_hooks: Optional[Dict[int, Tuple[str, Callable[[Any], int]]]] = None
             ) -> Rehearsal:
    # extra_hooks 由调用方追加，签名见下方 docstring。
    """跑一次完整彩排。

    Args:
        card_files: 虚拟卡，{文件名: 字节}。
        module: loader 唯一会读的文件名（只能是 S9AUTO.BIN）。
        card_init: 卡初始化返回值（真机必须 1）。
        file_open_mode: 'factory' 按原厂 0x28 记录模板校验，否则返回 0；
            'lenient' 一律给句柄。
        file_read_pointer: FILE_READ 写进 8 字节结构的数据指针：
            'zero' 写 0（原厂唯一自洽的取值），'module' 指向第二级模块字节。
        follow_module: 第二级模块入口是否真的执行。
        seed_version_gate: 是否按模块自带的期望值预置「固件指纹门」的四组字节。
            置 True 才能跑过原厂 S9QL45 的入口门；真机上这四组必须本来就对。
        firmware_words: 额外预置的固件字 {地址: 值}。原厂 S9QL45 在入口门之后
            还要求 [0x11C9E6D90] ∈ {0x97FCC734, 0x946F2A9C}，否则返回 -0x713；
            要彩排「模块顺利往下走」的分支就必须把它预置成其中一个值。
        seed_branch_gate: 是否按模块算出的期望指令字预置 5 个固件分支槽
            （见 module_branch_gate）。置 True 等于假设真机上这 5 处确实还是
            跳往 0x0C965280 / 0x0E5B0400 的 B/BL —— 必须用 dq 核对。
        pointer_stock: 指针槽是否预置原厂值 0x11C758BE0（真机开机后就是这样）。
        alloc_base: loader 申请到的缓冲地址。
        stage2_base: 'module' 模式下第二级模块字节的存放地址。
        limit: 指令上限。
        patch_file: 补丁模块在虚拟卡上的文件名（如 'S9PTCH.BIN'）。给了就把它的
            代码体按 patch_base + 0x10 反汇编进 rows 并挂入口探针——我们的
            S9AUTO 补丁变体自己用 CARD_READ 把它拉进 patch_base，然后 blr 进去。
        patch_base: 补丁模块镜像的落地地址（入口在 +0x10）。
        extra_hooks: 追加的钩子 {地址: (名字, 函数)}，函数签名 fn(machine) -> 返回值
            （写入 w0）。全部按 assumed=True 记账——彩排里它们是**假设**，
            用来把「未知调用点」往后推进一格，不代表真机就是这样。

    Returns:
        Rehearsal。
    """
    result = Rehearsal()
    mem = _ProbeMemory() if collect_gate else a64sim.Memory()

    wrapper_blob = open(os.path.join(ARCHIVE_CARD, "fw21-wrapper.bin"), "rb").read()
    loader_blob = open(os.path.join(ARCHIVE_CARD, "fw21-loader.bin"), "rb").read()
    mem.write_bytes(WRAPPER, wrapper_blob)
    mem.write_bytes(LOADER, loader_blob)
    mem.write_bytes(alloc_base, b"\x00" * 0x800)

    rows: List[Dict[str, Any]] = []
    # 钩子落点：补丁后的那条 bl（BL_HOOK_TO_WRAPPER = 0f316d94 → bl #0x11E5AA900）
    rows.append({"address": HOOK_SITE, "mnemonic": "bl",
                 "op_str": "#0x%X" % WRAPPER})
    rows.extend(card.disassemble(wrapper_blob, base=WRAPPER))
    rows.extend(card.disassemble(loader_blob, base=LOADER))

    blob = card_files.get(module.upper())
    module_entry = None
    if blob is not None:
        body = blob[S9C1_HEADER:]
        module_entry = alloc_base + S9C1_HEADER
        rows.extend(card.disassemble(body, base=module_entry))
        mem.write_bytes(module_entry, body)

    stage2 = card_files.get("S9QL45.BIN")
    if follow_module and stage2 is not None:
        # 第二级模块的落点由**第一级**决定：S9AUTO 从 FILE_READ 返回的数据指针
        # 推出 x26=(ptr+0x113F)&~0xFFF、B=x26-0x40、入口=B+0x40。这里用同一个
        # 公式先算出来，才能把反汇编基址对齐——adrp/b/bl 都是 PC 相对的，
        # 基址对了整个映像（含 0xA000 数据段与自重定位表）就自动对上。
        stage2_entry = ((stage2_base + 0x113F) & 0xFFFFFFFFFFFFF000)
        rows.extend(card.disassemble(stage2[S9A2_HEADER:], base=stage2_entry))
        mem.write_bytes(stage2_entry - S9A2_HEADER, stage2)
        if seed_version_gate:
            for address, expected in version_gate_groups(stage2):
                mem.write_bytes(address, expected)
                result.notes.append(
                    "已按模块自带期望值预置固件指纹 0x%X（32 字节）——"
                    "真机必须用 dq 核对这四组是否本来就长这样" % address)

    patch_blob = card_files.get(patch_file.upper()) if patch_file else None
    patch_entry = None
    if patch_blob is not None:
        # 补丁模块由**我们自己的 S9AUTO** 用 CARD_READ 拉进 patch_base，不是 loader
        # 拉的：loader 只认 S9AUTO.BIN。这里把它的代码体接进 rows，blr 才能真的执行。
        patch_entry = patch_base + S9C1_HEADER
        rows.extend(card.disassemble(patch_blob[S9C1_HEADER:], base=patch_entry))
        result.notes.append(
            "补丁模块 %s 按 patch_base=0x%X（入口 0x%X）接入彩排；"
            "真机上这一段是否空属于 needs_measurement" % (patch_file, patch_base,
                                                       patch_entry))

    machine = RehearsalMachine(rows, mem)
    result.memory = mem
    machine.explore_unknown = explore_unknown
    if module_entry is not None:
        machine.probes[module_entry] = "S9AUTO_ENTRY"
    if follow_module and stage2 is not None:
        machine.probes[stage2_entry] = "S9QL45_ENTRY"
    if patch_entry is not None:
        machine.probes[patch_entry] = "S9PTCH_ENTRY"
    if collect_gate:
        mem.machine = machine
        machine.gate_probe = []
        skip = [(0x11E5AA000, 0x11E5AC000),
                (POINTER_SLOT - 0x1000, POINTER_SLOT + 0x1000),
                (STACK_TOP - 0x200000, STACK_TOP + 0x10000),
                (alloc_base, alloc_base + 0x4000)]
        if follow_module and stage2 is not None:
            machine.gate_window = (stage2_entry - S9A2_HEADER,
                                   stage2_entry - S9A2_HEADER + len(stage2))
            skip.append((stage2_entry - S9A2_HEADER,
                         stage2_entry - S9A2_HEADER + len(stage2)))
        mem.skip = tuple(skip)
    if seed_branch_gate and stage2 is not None:
        for entry in module_branch_gate(stage2):
            mem.write(entry["address"], 4, entry["words"][0])
            result.notes.append(
                "已预置分支指纹 [0x%X] = 0x%08X（%s 到 0x%X）"
                % (entry["address"], entry["words"][0],
                   "BL" if entry["bl"] else "B",
                   entry["address"] + ((entry["words"][0] & 0x3FFFFFF) << 2)))
    for address, value in (firmware_words or {}).items():
        mem.write(address, 4, value & 0xFFFFFFFF)
        result.notes.append(
            "已预置固件字 [0x%X] = 0x%08X（彩排假设，真机必须用 dq 核对）"
            % (address, value & 0xFFFFFFFF))
    # 真机开机后的初始现场：栈在 RAM 高处、指针槽是原厂值。
    machine.regs[31] = STACK_TOP
    machine.regs[29] = STACK_TOP
    if pointer_stock:
        mem.write(POINTER_SLOT, 8, core.POINTER_STOCK_WORD)

    handles: Dict[int, str] = {}
    counter = {"handle": 0}
    template = factory_record()

    def _card_init(m):
        return card_init

    def _card_read(m):
        name = _cstr(m.mem, m.get(0))
        key = _basename(name)
        data = card_files.get(key)
        want = m.get(2) & 0xFFFFFFFF
        record = {"name": name, "key": key, "dst": m.get(1), "want": want,
                  "found": data is not None}
        if data is None:
            record["ret"] = -1
            m.card_reads.append(record)
            return 0xFFFFFFFFFFFFFFFF
        chunk = data[:want]
        m.mem.write_bytes(m.get(1), chunk)
        record["ret"] = len(chunk)
        record["bytes"] = len(chunk)
        m.card_reads.append(record)
        return len(chunk)

    def _printf(m):
        text = _cstr(m.mem, m.get(0), 96)
        m.prints.append(text)
        return 0

    def _sleep(m):
        return 0

    def _alloc(m):
        return alloc_base

    def _free(m):
        return 0

    def _file_open(m):
        record = m.mem.read_bytes(m.get(0), 0x28)
        template_arg = m.get(1)
        note = "记录 %s" % record.hex()
        if file_open_mode == "factory":
            if record != template:
                diff = [index for index in range(0x28)
                        if record[index] != template[index]]
                note = "记录与原厂模板不符，差异偏移 %s" % (
                    ",".join("0x%X" % index for index in diff[:8]))
                m.calls[-1].note = note
                return 0
        counter["handle"] += 1
        handle = counter["handle"]
        handles[handle] = "open"
        m.calls[-1].note = note + "；模板参数 x1=0x%X w2=0x%X" % (
            template_arg, m.get(2) & 0xFFFFFFFF)
        return handle

    def _file_read(m):
        handle = m.get(0) & 0xFFFFFFFF
        if handle not in handles:
            m.calls[-1].note = "句柄 %d 未打开" % handle
            return 0xFFFFFFFFFFFFFFFF
        pointer = 0 if file_read_pointer == "zero" else stage2_base
        m.mem.write(m.get(2), 8, pointer)
        m.calls[-1].note = "w1=0x%X，8 字节结构首 qword=0x%X" % (
            m.get(1) & 0xFFFFFFFF, pointer)
        return 0

    def _file_close(m):
        handles.pop(m.get(0) & 0xFFFFFFFF, None)
        return 0

    machine.add_hook(CARD_INIT, "CARD_INIT", _card_init)
    machine.add_hook(CARD_READ, "CARD_READ", _card_read)
    machine.add_hook(PRINTF, "PRINTF", _printf)
    machine.add_hook(SLEEP, "SLEEP_MS", _sleep, assumed=True)
    machine.add_hook(ALLOC, "ALLOC", _alloc)
    machine.add_hook(FREE, "FREE", _free, assumed=True)
    machine.add_hook(FILE_OPEN, "FILE_OPEN", _file_open)
    machine.add_hook(FILE_READ, "FILE_READ", _file_read)
    machine.add_hook(FILE_CLOSE, "FILE_CLOSE", _file_close)
    machine.add_hook(LEGACY_FILE_OPEN, "FILE_OPEN@0x11F9597A0", _file_open)
    machine.add_hook(LEGACY_FILE_READ, "FILE_READ@0x11F959C60", _file_read)
    machine.add_hook(LEGACY_FILE_CLOSE, "FILE_CLOSE@0x11F9598E0", _file_close)
    machine.add_hook(FILE_FOURTH, "FILE_LAYER+0x660", lambda m: 0, assumed=True)
    machine.add_hook(FILE_FIFTH, "FILE_LAYER+0x5E0", lambda m: 0, assumed=True)
    machine.add_hook(ORIGINAL_ENTRY, "ORIGINAL_ENTRY", lambda m: 0)
    # 宿主命令分发三个入口：任务书要求按 stub 返回 0。
    machine.add_hook(HOST_DISPATCH_A, "HOST_DISPATCH+0x0F40", lambda m: 0,
                      assumed=True)
    machine.add_hook(HOST_DISPATCH_B, "HOST_DISPATCH+0x0CA0", lambda m: 0,
                      assumed=True)
    machine.add_hook(HOST_DISPATCH_C, "HOST_DISPATCH+0x0E80", lambda m: 0,
                      assumed=True)
    for address, (name, fn) in (extra_hooks or {}).items():
        machine.add_hook(address, name, fn, assumed=True)

    status = machine.run_from(HOOK_SITE, limit=limit)
    result.status = status
    result.halt = dict(machine.halt or {})
    result.calls = machine.calls
    result.unknown = machine.unknown
    result.prints = machine.prints
    result.card_reads = machine.card_reads
    result.lr_mismatches = list(machine.lr_mismatches)
    result.steps = machine.ops
    if machine.gate_probe is not None:
        result.gate_words = sorted(set(machine.gate_probe))
    return result


def default_card() -> Dict[str, bytes]:
    """原厂卡：archive/legacy-reference/card 的 S9AUTO + S9QL45。

    Returns:
        虚拟卡。
    """
    out: Dict[str, bytes] = {}
    for name in ("S9AUTO.BIN", "S9QL45.BIN"):
        path = os.path.join(ARCHIVE_CARD, name)
        if os.path.exists(path):
            out[name] = open(path, "rb").read()
    return out


def version_gate_groups(blob: bytes) -> List[Tuple[int, bytes]]:
    """从 S9A2 模块映像里读出「固件指纹门」的四组 (RAM 地址, 期望 32 字节)。

    原厂 S9QL45 的入口第一件事就是这个门（VA 0x1000 起）：

        adrp x9, #data_page ; add x9, x9, #0xE0   ; 期望块
        adrp x11, #data_page ; add x11, x11, #0xD8 ; 指针表
        for i in 0..3:
            ptr = [x11 + i*0x28]
            for off in 0..0x1C step 4:
                if [ptr+off] != [x9 + i*0x28 + off] -> 返回 -0x3DF

    也就是说：**模块在跑之前先按字节核对四处固件代码**（0x11CB2ABE0 卡初始化、
    0x11CB23F70、0x11C759CE0、0x11CBFB1A0），任何一处对不上就整条链停机。
    这四组地址与期望字节全部在模块映像里，读得出来。

    Args:
        blob: 完整卡文件字节（0x40 头 + 映像）。

    Returns:
        [(地址, 期望 32 字节)]；模块没有这个门时返回空列表。
    """
    rows = card.disassemble(blob[S9A2_HEADER:], base=0x1000)
    data_page = None
    expect_off = None
    pointer_off = None
    for row in rows[:24]:
        name = row["mnemonic"].lower()
        parts = [item.strip() for item in row["op_str"].split(",")]
        if name == "adrp" and data_page is None and len(parts) == 2:
            data_page = a64sim._num(parts[1])
        elif name == "add" and len(parts) == 3 and parts[0] == parts[1]:
            if parts[0] == "x9":
                expect_off = a64sim._num(parts[2])
            elif parts[0] == "x11":
                pointer_off = a64sim._num(parts[2])
        if expect_off is not None and pointer_off is not None:
            break
    if data_page is None or expect_off is None or pointer_off is None:
        return []
    base = S9A2_HEADER + (data_page - 0x1000)
    expect_file = base + expect_off
    pointer_file = base + pointer_off
    groups: List[Tuple[int, bytes]] = []
    for index in range(4):
        pointer = struct.unpack_from("<Q", blob, pointer_file + index * 0x28)[0]
        if not 0x100000000 <= pointer <= 0x12FFFFFFFF:
            return []
        groups.append((pointer,
                       blob[expect_file + index * 0x28:
                            expect_file + index * 0x28 + 0x20]))
    return groups


_GATE_CACHE: Dict[bytes, List[Dict[str, Any]]] = {}
_LAST_GATE_RESULT: Optional[Rehearsal] = None


def _gate_round(blob: bytes, known: Dict[int, int]) -> Dict[int, int]:
    """跑一遍带探针的彩排，收出这一轮新发现的 (固件地址, 期望字)。

    Args:
        blob: S9QL45 卡文件字节（0x40 头 + 映像）。
        known: 已经知道的 {地址: 期望字}，本轮会被预置进内存。

    Returns:
        本轮新发现的 {地址: 期望字}。
    """
    card_files = default_card()
    card_files["S9QL45.BIN"] = blob
    result = rehearse(card_files,
                      follow_module=True,
                      file_read_pointer="module",
                      seed_version_gate=True,
                      firmware_words=dict(known),
                      collect_gate=True,
                      limit=400000)
    global _LAST_GATE_RESULT
    _LAST_GATE_RESULT = result
    return {address: value for address, value in result.gate_words
            if address not in known}


def module_work_gate(blob: bytes, rounds: int = 8) -> List[Dict[str, Any]]:
    """动态抽出一个 S9A2 模块要求固件满足的 (地址, 期望指令字) 清单。

    做法不是静态猜表，而是**让模块自己说**：每轮彩排都挂上 _ProbeMemory，
    凡是「读了固件地址、并在 8 条指令内拿它跟一个不相等的常量比」都记成
    一对 (地址, 期望字)；下一轮把已知的预置进内存，模块就能越过上一道门，
    于是条件门（比中才继续的那种）也能一层层走完。

    探针只认**第二级模块映像里**发起的比较（machine.gate_window），一级模块
    S9AUTO 自己的固件读取不混进来。

    Args:
        blob: S9QL45 卡文件字节（0x40 头 + 映像）。
        rounds: 最多迭代几轮（原厂模块 4 轮收敛）。

    Returns:
        [{"address": 固件地址, "expected": 期望字}]，按地址升序。
    """
    key = bytes(blob)
    if key in _GATE_CACHE:
        return _GATE_CACHE[key]
    known: Dict[int, int] = {}
    for _ in range(rounds):
        fresh = _gate_round(blob, known)
        if not fresh:
            break
        known.update(fresh)
    out = [{"address": address, "expected": value}
           for address, value in sorted(known.items())]
    _GATE_CACHE[key] = out
    return out


def work_gate_words(blob: bytes) -> Dict[int, int]:
    """module_work_gate() 的 {地址: 期望字} 形态，可直接喂给 rehearse()。

    Args:
        blob: S9QL45 卡文件字节。

    Returns:
        {固件地址: 期望字}。
    """
    return {item["address"]: item["expected"] for item in module_work_gate(blob)}
