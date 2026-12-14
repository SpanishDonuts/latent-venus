# -*- coding: utf-8 -*-
"""tramp -- 主机侧蹦床：把机内模块的 ARM64 字节写进 RAM，改分派指针，原生调一次。

**这条通路为什么成立。** 真机实测（见 dispatch 模块 docstring）：把分派指针槽
0x11F60B908 指向 RAM 里的某个函数，再发一次 avio_lut_read_test，固件自己就会
跳过去执行，返回值落在 STAT 里。指针指向原厂落点时返回 -10，指向 0x10F97C420
时返回 CPU identity 1。所以「让自写 ARM64 代码被固件执行」不需要 wrapper/loader
三段链，只需要：写字节 → 改指针 → 原生调用 → 读见证区 → 把指针写回原厂值。

**本模块只做主机侧。** 蹦床的汇编源码由 kit/s9mod/arm/src/codex_tramp.py 提供
（NAME="S9TRMP"，给出 SOURCE / build_source() / expected_words() / RAM_LOAD /
WITNESS / MAGIC / STEP_COUNT / SENTINEL / ARG_OFFSETS）。那个文件由机内模块的
同事维护，本模块只读不写；它若不存在，就退回本模块自带的替身模块
（StandinTramp，布局与真模块一致），保证主机侧流程与测试仍可跑通。

**见证区布局**（基址 = core.HOOK_CHAIN.witness = 0x11E5AA800，8 个 32 位字）::

    +0x00  魔数      0x504D5254   'T','R','M','P' 小端
    +0x04  步骤计数  6            六条 str 全部落盘之后才写
    +0x08  保留      本模块不碰
    +0x0C  保留      本模块不碰
    +0x10  x0 低 32 位
    +0x14  x1 低 32 位
    +0x18  x2 低 32 位
    +0x1C  x3 低 32 位

返回值不在见证区里：它由 avio_lut_read_test 留在 STAT 中，主机侧从原生调用的
回执里读出来，与模块的哨兵值 SENTINEL 比对。

**三态判读**：

* not-executed       —— 见证区首字不是魔数：字节没被执行（或根本没跳过来）。
* executed-but-wrong —— 魔数出现了，但步骤计数、四字实参或返回值与期望不符。
* executed-ok        —— 魔数、步骤计数、四字实参、返回值全部符合。

**装载地址硬约束**（任何一条不满足都拒绝，一个字节都不写）：

* 整段落在 core.RAM_WINDOW 内；
* 4 字节对齐（链路按 8 字节 qword 写入，所以实际要求 8 字节对齐）；
* 不与 0x11E5AA400..0x11E5AB000（loader / hook chain）相交；
* 不与 EEPROM 禁区 0x10F810000..0x10F9163FF 相交；
* 不落在 0x11F60B908、0x11E5AAA00、0x11E5AA800、0x11F600000；
* 不与 0x11F959000..0x11F95A000 相交。
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from . import card, core, dispatch

__all__ = [
    "TrampError",
    "TrampPlan",
    "TrampResult",
    "StandinTramp",
    "MAGIC_WORD",
    "WITNESS_WORDS",
    "ARG_OFFSETS",
    "STEP_OFFSET",
    "MAGIC_OFFSET",
    "VERDICT_NOT_EXECUTED",
    "VERDICT_WRONG",
    "VERDICT_OK",
    "load_module",
    "build_bytes",
    "validate",
    "plan",
    "write_tramp",
    "read_witness",
    "judge",
    "run",
]

MAGIC_WORD = 0x504D5254
"""见证区首字的默认值：'T','R','M','P' 小端。真模块给出 MAGIC 时以它为准。"""

MAGIC_OFFSET = 0x00
STEP_OFFSET = 0x04
ARG_OFFSETS = (0x10, 0x14, 0x18, 0x1C)
"""x0..x3 低 32 位在见证区里的偏移，顺序即寄存器顺序。"""

WITNESS_WORDS = 8
"""见证区字数：0x00..0x1C 共 8 个 32 位字。"""

VERDICT_NOT_EXECUTED = "not-executed"
VERDICT_WRONG = "executed-but-wrong"
VERDICT_OK = "executed-ok"

#: 闭区间禁区：整段不得与之相交。
FORBIDDEN_RANGES: Tuple[Tuple[int, int], ...] = (
    (0x11E5AA400, 0x11E5AB000),      # loader / wrapper / state / witness
    (core.EEPROM_FORBIDDEN_LO, core.EEPROM_FORBIDDEN_HI),
    (0x11F959000, 0x11F95A000),      # 原点下载区
)

#: 单点禁区：整段不得包含这些地址。
FORBIDDEN_POINTS: Tuple[int, ...] = (
    0x11F60B908,     # 分派指针槽
    0x11E5AAA00,     # 状态区
    0x11E5AA800,     # 见证区
    0x11F600000,     # stage 基址
)

_SENTINEL_ATTRS = ("SENTINEL", "RETURN", "RETURN_VALUE", "SENTINEL_RETURN",
                   "TRAMP_RETURN")


class TrampError(core.PatchError):
    """蹦床流程失败：地址非法、写入/回读不符、或原生调用拿不到值。"""


# ---------------------------------------------------------------------------
# 机内模块的取得
# ---------------------------------------------------------------------------


class StandinTramp(object):
    """codex_tramp.py 不存在时使用的替身模块。

    见证区布局与真模块逐字节一致（魔数 / 步骤计数 / +0x10..+0x1C 四个入参），
    只用 a64sim 支持的指令（movz/movk/str/dc/dsb/ret）。真模块出现后本类不再
    被使用。
    """

    NAME = "S9TRMP"
    VERSION = "0001"
    RAM_LOAD = 0x11F503000
    WITNESS = 0x11E5AA800
    MAGIC = MAGIC_WORD
    STEP_COUNT = 6
    SENTINEL = 0x53395A00
    MAGIC_OFFSET = MAGIC_OFFSET
    STEP_OFFSET = STEP_OFFSET
    ARG_OFFSETS = ARG_OFFSETS

    SOURCE = """; ---- 替身蹦床：布局与 codex_tramp 一致 --------------------------------
        ldr     x10, #%(witness)#x
        movz    w11, #%(magic_lo)#x
        movk    w11, #%(magic_hi)#x, lsl #16
        str     w11, [x10]
        str     w0, [x10, #0x10]
        str     w1, [x10, #0x14]
        str     w2, [x10, #0x18]
        str     w3, [x10, #0x1c]
        movz    w11, #%(step_count)#x
        str     w11, [x10, #4]
        dc      cvac, x10
        dsb     sy
        movz    w0, #%(sentinel_lo)#x
        movk    w0, #%(sentinel_hi)#x, lsl #16
        ret
"""

    def build_source(self, extra: str = "") -> str:
        """生成汇编源（占位符换成真实地址与常量）。

        Args:
            extra: 追加在末尾的额外语句，测试用。

        Returns:
            完整汇编源。
        """
        values = {
            "witness": self.WITNESS,
            "magic_lo": self.MAGIC & 0xFFFF,
            "magic_hi": (self.MAGIC >> 16) & 0xFFFF,
            "step_count": self.STEP_COUNT,
            "sentinel_lo": self.SENTINEL & 0xFFFF,
            "sentinel_hi": (self.SENTINEL >> 16) & 0xFFFF,
        }
        text = self.SOURCE % values
        if extra:
            text = text.rstrip("\n") + "\n" + extra.strip("\n") + "\n"
        return text

    def expected_words(self) -> List[int]:
        """见证区里能确定下来的两个字。

        Returns:
            [魔数, 步骤计数]。
        """
        return [self.MAGIC, self.STEP_COUNT]


def load_module(required: bool = True) -> Any:
    """取机内蹦床模块。

    先按 kit.s9mod.arm 的 MODULES 注册表找 S9TRMP 这一项，再用它的源码模块名
    定位包路径直接 import；注册表里没有就退回按包名 import codex_tramp。主机侧
    一律读这个模块的属性（NAME / RAM_LOAD / WITNESS / MAGIC / STEP_COUNT /
    SENTINEL / ARG_OFFSETS），自己不另抄字面量。

    Args:
        required: True（默认）时找不到真模块就抛错；False 时退回本模块的
            替身 StandinTramp，仅供模块尚未交付时跑通流程。

    Returns:
        模块对象（真模块，或 required=False 时的 StandinTramp 实例）。

    Raises:
        TrampError: required=True 且 codex_tramp 不存在。
    """
    from importlib import import_module

    packages = ["kit.s9mod.arm.src"]
    try:
        from . import arm as arm_pkg  # type: ignore
    except Exception:  # noqa: BLE001 -- 注册表只是加速手段
        arm_pkg = None
    if arm_pkg is not None:
        for name, _kind, source_module in getattr(arm_pkg, "MODULES", ()):
            if name == "S9TRMP":
                packages.insert(0, "kit.s9mod.arm.src")
                packages = ["kit.s9mod.arm.src.%s" % source_module] + packages
                break
    for full in packages:
        try:
            return import_module(full)
        except ModuleNotFoundError as exc:
            if exc.name not in (full, full.rsplit(".", 1)[0]):
                raise
    if required:
        raise TrampError("找不到 kit/s9mod/arm/src/codex_tramp.py，"
                         "机内蹦床模块还没交付")
    return StandinTramp()


def sentinel_of(module: Any) -> int:
    """从模块里取哨兵返回值。

    Args:
        module: 机内模块。

    Returns:
        哨兵返回值。

    Raises:
        TrampError: 模块没有给出任何可识别的哨兵常量。
    """
    for name in _SENTINEL_ATTRS:
        value = getattr(module, name, None)
        if isinstance(value, int):
            return value & 0xFFFFFFFF
    raise TrampError("模块 %r 没有给出哨兵返回值常量"
                     % getattr(module, "NAME", "?"))


def magic_of(module: Any) -> int:
    """从模块里取见证区魔数；没给就用本模块的约定值。

    Args:
        module: 机内模块。

    Returns:
        魔数。
    """
    for name in ("MAGIC", "MAGIC_WORD", "WITNESS_MAGIC"):
        value = getattr(module, name, None)
        if isinstance(value, int):
            return value & 0xFFFFFFFF
    words = list(module.expected_words())
    if words:
        return words[0] & 0xFFFFFFFF
    return MAGIC_WORD


def step_count_of(module: Any) -> Optional[int]:
    """从模块里取步骤计数；没给就返回 None（不核对）。

    Args:
        module: 机内模块。

    Returns:
        步骤计数或 None。
    """
    value = getattr(module, "STEP_COUNT", None)
    if isinstance(value, int):
        return value & 0xFFFFFFFF
    words = list(module.expected_words())
    if len(words) >= 2:
        return words[1] & 0xFFFFFFFF
    return None


def arg_offsets_of(module: Any) -> Tuple[int, ...]:
    """从模块里取四个实参在见证区里的偏移。

    Args:
        module: 机内模块。

    Returns:
        四个字节偏移。
    """
    value = getattr(module, "ARG_OFFSETS", None)
    if value and len(tuple(value)) == 4:
        return tuple(int(item) for item in value)
    return ARG_OFFSETS


def build_bytes(module: Any = None, extra: str = "") -> bytes:
    """把模块的汇编源码编成蹦床字节。

    Args:
        module: 机内模块；省略时自动取。
        extra: 追加到源码末尾的额外语句。

    Returns:
        机器码字节串。

    Raises:
        TrampError: 汇编失败或编出来是空的。
    """
    module = module if module is not None else load_module()
    source = module.build_source(extra) if extra else module.build_source()
    try:
        body = card.assemble(source)
    except card.CardError as exc:
        raise TrampError("蹦床汇编失败：%s" % exc)
    if not body:
        raise TrampError("蹦床汇编结果是空的")
    return body


# ---------------------------------------------------------------------------
# 地址校验
# ---------------------------------------------------------------------------


def validate(load: int, length: int) -> None:
    """校验装载地址与长度是否可写。

    Args:
        load: 装载地址。
        length: 字节数（已补齐到 8 的倍数）。

    Raises:
        TrampError: 任何一条约束不满足。
    """
    if length <= 0:
        raise TrampError("蹦床长度必须为正，得到 %d" % length)
    if load % 4:
        raise TrampError("装载地址 0x%X 不是 4 字节对齐" % load)
    if load % 8:
        raise TrampError("装载地址 0x%X 不是 8 字节对齐：链路只按 qword 写入"
                         % load)
    last = load + length - 1
    if load < core.RAM_WINDOW_LO or last > core.RAM_WINDOW_HI:
        raise TrampError("蹦床 0x%X..0x%X 越出 RAM 窗口 0x%X..0x%X"
                         % (load, last, core.RAM_WINDOW_LO, core.RAM_WINDOW_HI))
    for low, high in FORBIDDEN_RANGES:
        if not (last < low or load > high):
            raise TrampError("蹦床 0x%X..0x%X 与禁区 0x%X..0x%X 相交"
                             % (load, last, low, high))
    for point in FORBIDDEN_POINTS:
        if load <= point <= last:
            raise TrampError("蹦床 0x%X..0x%X 覆盖了禁区地址 0x%X"
                             % (load, last, point))


# ---------------------------------------------------------------------------
# 计划
# ---------------------------------------------------------------------------


@dataclass
class TrampPlan:
    """一次蹦床执行的完整计划（不改任何内存）。"""

    name: str
    load: int
    witness: int
    length: int
    padded: int
    sha256: str
    body: bytes
    qwords: List[Tuple[int, bytes]] = field(default_factory=list)
    witness_addrs: List[int] = field(default_factory=list)
    sentinel: int = 0
    magic: int = MAGIC_WORD
    step_count: Optional[int] = None
    arg_offsets: Tuple[int, ...] = ARG_OFFSETS
    standin: bool = False

    def as_dict(self) -> Dict[str, Any]:
        """结构化表示。

        Returns:
            可 JSON 序列化的字典。
        """
        return {
            "name": self.name,
            "load": "0x%X" % self.load,
            "witness": "0x%X" % self.witness,
            "length": self.length,
            "padded": self.padded,
            "sha256": self.sha256,
            "qwords": [{"address": "0x%X" % addr, "bytes": blob.hex()}
                       for addr, blob in self.qwords],
            "witness_addrs": ["0x%X" % addr for addr in self.witness_addrs],
            "sentinel": "0x%08X" % self.sentinel,
            "magic": "0x%08X" % self.magic,
            "step_count": self.step_count,
            "arg_offsets": ["0x%X" % item for item in self.arg_offsets],
            "standin": self.standin,
        }

    def line(self) -> str:
        """一行可打印摘要。

        Returns:
            形如 "S9TRMP @0x11F503000 68B sha256=ab12… 写 9 个 qword"。
        """
        return ("%s%s @0x%X %dB sha256=%s 写 %d 个 qword，调用后读 %d 个见证字"
                % (self.name, "(替身)" if self.standin else "", self.load,
                   self.length, self.sha256[:16], len(self.qwords),
                   len(self.witness_addrs)))


def plan(module: Any = None, load: Optional[int] = None,
         extra: str = "") -> TrampPlan:
    """生成蹦床计划：字节、装载地址、待写 qword、待读见证字。

    Args:
        module: 机内模块；省略时自动取。
        load: 装载地址；省略时用模块的 RAM_LOAD。
        extra: 追加到源码末尾的额外语句。

    Returns:
        TrampPlan。

    Raises:
        TrampError: 地址非法或汇编失败。
    """
    module = module if module is not None else load_module()
    body = build_bytes(module, extra)
    address = load if load is not None else int(getattr(module, "RAM_LOAD", 0))
    witness = int(getattr(module, "WITNESS", core.HOOK_CHAIN.witness))
    padded = (len(body) + 7) // 8 * 8
    validate(address, padded)
    blob = body + b"\x00" * (padded - len(body))
    qwords = [(address + offset, blob[offset:offset + 8])
              for offset in range(0, padded, 8)]
    witness_addrs = [witness + 4 * index for index in range(WITNESS_WORDS)]
    return TrampPlan(
        name=str(getattr(module, "NAME", "S9TRMP")),
        load=address,
        witness=witness,
        length=len(body),
        padded=padded,
        sha256=hashlib.sha256(body).hexdigest(),
        body=body,
        qwords=qwords,
        witness_addrs=witness_addrs,
        sentinel=sentinel_of(module),
        magic=magic_of(module),
        step_count=step_count_of(module),
        arg_offsets=arg_offsets_of(module),
        standin=isinstance(module, StandinTramp),
    )


# ---------------------------------------------------------------------------
# 写入 / 回读
# ---------------------------------------------------------------------------


def write_tramp(link: Any, tramp_plan: TrampPlan,
                log: Optional[Callable[[str], None]] = None) -> int:
    """按 8 字节 qword 写入蹦床，然后整段回读逐字节比对。

    Args:
        link: 带 eq_bytes / dq_bytes 的链路。
        tramp_plan: 计划。
        log: 进度回调。

    Returns:
        写入的 qword 数。

    Raises:
        TrampError: 写入或回读不符（一个字节不符都算失败）。
    """
    emit = log or (lambda _text: None)
    for address, blob in tramp_plan.qwords:
        link.eq_bytes(address, blob)
    emit("已写 %d 个 qword @0x%X" % (len(tramp_plan.qwords), tramp_plan.load))
    readback = b""
    while len(readback) < tramp_plan.padded:
        readback += link.dq_bytes(tramp_plan.load + len(readback), 8)
    readback = readback[:tramp_plan.padded]
    expected = tramp_plan.body + b"\x00" * (tramp_plan.padded
                                              - tramp_plan.length)
    if readback != expected:
        first = next((index for index in range(tramp_plan.padded)
                      if readback[index] != expected[index]), 0)
        raise TrampError(
            "蹦床回读不符：0x%X+0x%X 读到 0x%02X，期望 0x%02X"
            % (tramp_plan.load, first, readback[first], expected[first]))
    emit("回读逐字节一致（%d 字节）" % tramp_plan.padded)
    return len(tramp_plan.qwords)


def read_witness(link: Any, tramp_plan: TrampPlan) -> List[int]:
    """读见证区的八个字。

    Args:
        link: 链路。
        tramp_plan: 计划。

    Returns:
        八个 32 位字（+0x00..+0x1C）。
    """
    raw = b""
    need = WITNESS_WORDS * 4
    while len(raw) < need:
        raw += link.dq_bytes(tramp_plan.witness + len(raw), 8)
    raw = raw[:need]
    return [int.from_bytes(raw[index * 4:index * 4 + 4], "little")
            for index in range(WITNESS_WORDS)]


# ---------------------------------------------------------------------------
# 判读
# ---------------------------------------------------------------------------


def witness_args(words: Sequence[int], tramp_plan: TrampPlan) -> List[int]:
    """按模块给的偏移从见证区里取出四个实参。

    Args:
        words: 见证区八个字。
        tramp_plan: 计划（提供偏移）。

    Returns:
        四个 32 位实参。
    """
    return [words[offset // 4] & 0xFFFFFFFF for offset in tramp_plan.arg_offsets]


def judge(words: Sequence[int], tramp_plan: TrampPlan,
          expect_args: Optional[Sequence[int]] = None,
          native_value: Optional[int] = None) -> str:
    """按见证区内容给出三态判读。

    Args:
        words: 见证区八个字。
        tramp_plan: 计划（提供魔数、步骤计数、偏移与哨兵）。
        expect_args: 期望的四个入口实参；None 表示不核对实参。
        native_value: avio_lut_read_test 拿到的返回值；None 表示不核对。

    Returns:
        not-executed / executed-but-wrong / executed-ok。
    """
    if not words or (words[0] & 0xFFFFFFFF) != tramp_plan.magic:
        return VERDICT_NOT_EXECUTED
    if tramp_plan.step_count is not None:
        if (words[1] & 0xFFFFFFFF) != tramp_plan.step_count:
            return VERDICT_WRONG
    if expect_args is not None:
        got = witness_args(words, tramp_plan)
        want = [value & 0xFFFFFFFF for value in expect_args]
        if got != want:
            return VERDICT_WRONG
    if native_value is not None and \
            (native_value & 0xFFFFFFFF) != tramp_plan.sentinel:
        return VERDICT_WRONG
    return VERDICT_OK


@dataclass
class TrampResult:
    """一次蹦床执行的结构化结果。"""

    verdict: str
    plan: TrampPlan
    witness: List[int] = field(default_factory=list)
    native_value: Optional[int] = None
    expect_args: Optional[List[int]] = None
    pointer_before: int = 0
    pointer_after: int = 0
    restored: bool = False
    written_qwords: int = 0

    @property
    def ok(self) -> bool:
        """判读是否为 executed-ok。"""
        return self.verdict == VERDICT_OK

    def as_dict(self) -> Dict[str, Any]:
        """结构化表示。

        Returns:
            可 JSON 序列化的字典。
        """
        return {
            "verdict": self.verdict,
            "witness": ["0x%08X" % value for value in self.witness],
            "args": ["0x%08X" % value
                     for value in witness_args(self.witness, self.plan)],
            "native_value": self.native_value,
            "expect_args": (None if self.expect_args is None
                            else ["0x%08X" % value for value in self.expect_args]),
            "pointer_before": "0x%X" % self.pointer_before,
            "pointer_after": "0x%X" % self.pointer_after,
            "restored": self.restored,
            "written_qwords": self.written_qwords,
            "plan": self.plan.as_dict(),
        }

    def line(self) -> str:
        """一行可打印摘要。

        Returns:
            形如 "executed-ok 见证 [...] 返回 0x53395A00 指针已还原"。
        """
        return ("%s 见证 [%s] 实参 [%s] 返回 %s 指针 %s"
                % (self.verdict,
                   ", ".join("0x%08X" % value for value in self.witness),
                   ", ".join("0x%08X" % value
                             for value in witness_args(self.witness, self.plan)),
                   "None" if self.native_value is None
                   else "0x%08X" % (self.native_value & 0xFFFFFFFF),
                   "已还原" if self.restored else "未还原"))


# ---------------------------------------------------------------------------
# 执行
# ---------------------------------------------------------------------------


def _unwrap(link: Any) -> List[Any]:
    """把链路上可能包着模拟器的对象都翻出来。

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
        seen.append(item)
        for name in ("flash", "transport", "inner", "camera", "_transport",
                     "link"):
            child = getattr(item, name, None)
            if child is not None and not isinstance(child, (int, str, bytes)):
                queue.append(child)
    return seen


def _register_trampoline(link: Any, entry: int, length: int) -> bool:
    """若链路底下是模拟器，就把蹦床区间登记进去。

    Args:
        link: 链路。
        entry: 入口地址。
        length: 字节数。

    Returns:
        True 表示登记成功。
    """
    for item in _unwrap(link):
        hook = getattr(item, "register_trampoline", None)
        if callable(hook):
            hook(entry, length)
            return True
    return False


def run(link: Any, tramp_plan: TrampPlan,
        expect_args: Optional[Sequence[int]] = None,
        log: Optional[Callable[[str], None]] = None) -> TrampResult:
    """写蹦床 → 改指针 → 原生调用 → 读见证区 → 还原指针。

    无论中途哪一步炸了，finally 都会把指针槽写回原厂值：指针槽是掉电不丢的，
    带着一个指向 RAM 的指针把相机留在那儿，比这次实验失败严重得多。

    Args:
        link: 带 dq_bytes / eq_bytes / command 的链路。
        tramp_plan: 计划。
        expect_args: 期望的四个入口实参；None 表示不核对。
        log: 进度回调。

    Returns:
        TrampResult。

    Raises:
        TrampError: 写入、回读、指针改写或原生调用失败（指针此时已还原）。
    """
    emit = log or (lambda _text: None)
    runner = dispatch.Dispatch(link, log=emit)
    pointer_before = runner.read_pointer()
    written = 0
    native_value: Optional[int] = None
    witness: List[int] = []
    restored = False
    try:
        if _register_trampoline(link, tramp_plan.load, tramp_plan.padded):
            emit("已在模拟器登记蹦床区间 0x%X+%d"
                 % (tramp_plan.load, tramp_plan.padded))
        written = write_tramp(link, tramp_plan, log=emit)
        runner.point(tramp_plan.load)
        native_value = runner.native().value
        witness = read_witness(link, tramp_plan)
    finally:
        try:
            runner.restore()
            restored = True
        except Exception as exc:  # noqa: BLE001 -- 还原失败必须喊出来
            emit("指针还原失败：%s" % exc)
    try:
        pointer_after = runner.read_pointer()
    except Exception:  # noqa: BLE001
        pointer_after = -1
    return TrampResult(
        verdict=judge(witness, tramp_plan, expect_args, native_value),
        plan=tramp_plan,
        witness=witness,
        native_value=native_value,
        expect_args=(None if expect_args is None
                     else [value & 0xFFFFFFFF for value in expect_args]),
        pointer_before=pointer_before,
        pointer_after=pointer_after,
        restored=restored,
        written_qwords=written,
    )
