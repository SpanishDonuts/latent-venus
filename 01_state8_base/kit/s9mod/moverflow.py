# -*- coding: utf-8 -*-
"""moverflow -- 机内搬运链的主机侧：把「一个 512 字节段」从卡上搬进 RAM。

**这条链解决什么。** kit/s9mod/blockflow.py 已经能把 24 字节读块请求发布到
STATE 区头，但它触发机内模块靠的是后端提供的 execute_block_read() /
execute_request() 钩子。真机上没有那种钩子——机内那一头是「写一段 ARM64 进
RAM → 把分派指针槽指过去 → 发一次 avio_lut_read_test → 固件自己跳过去执行」。
本模块把那条通路接上，让真机也能一条命令跑完：

    1. 快照 STATE（0x11E5AAA00 起 64 字节）——请求块就写在这块内存里，
       跑完必须原样还回去；
    2. 清蹦床见证区（codex_mover.WITNESS 起 0x20 字节）与模块回执槽
       （0x11E5AA800 起 0x10 字节）——不清的话上一次的回执会让这一次的失败
       看起来像成功；
    3. 用 inmcu.publish_block 把 24 字节读块请求整块原样写进 0x11E5AAA00；
    4. 用 tramp 的机制把 S9MOVE 写进加载址（默认 codex_mover.MOVER_LOAD，
       按 8 字节补齐）→ 改分派指针 → 原生调用 → **finally 还原指针成
       core.POINTER_STOCK_WORD**；
    5. 读蹦床见证区（codex_mover.WITNESS 起 0x1C 字节）判读：
       * 阶段字 < 6  → 蹦床自己失败，报阶段 + 状态字，**不读 dest、不喂拼接器**；
       * 阶段字 == 6 → 模块已执行，继续读模块回执；
    6. 读模块回执（0x11E5AA800 的 +0x04/+0x08/+0x0C）：状态字不是
       codex_persist.ST_OK 就报回执状态字，**不读 dest**；
    7. 回执 OK 才 dq 读 dest 窗口那 512 字节，喂 blockread.BlockAssembler；
    8. 结束时把 STATE 快照写回去（无论成败）。

**不做静默兜底。** 任何一步失败都如实记成 problems 或抛 MoverFlowError：既不
补零，也不拿上一次的数据当这一次的结果。指针没还原、STATE 没还原，都直接抛。

**与 blockflow 的关系。** 本模块的 MoverReadFlow 继承 blockflow.BlockReadFlow，
只覆盖 capability()（要求原生分派通路）/ harvest()（回执状态字带名字）/
read_segment()（整条搬运链）。布局、计划、缺段、limit、断点续跑
（snapshot/save/load）、判定与退出码全部复用，不另抄一份。

**768 段太长**，所以 run(limit=...) 与 snapshot/save/load 的语义原样沿用：
pending() 每次按「还差什么」重算，中断后重跑只补缺段。
"""

from __future__ import annotations

import hashlib
import struct
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence

from . import blockflow, blockread, core, dispatch, inmcu, tramp
from .arm.persist import codex_persist

__all__ = [
    "MoverFlowError",
    "MoverWitness",
    "MoverSegmentResult",
    "MoverReadFlow",
    "load_mover_module",
    "mover_plan",
    "parse_mover_witness",
    "mover_stage_name",
    "mover_status_name",
    "persist_status_name",
    "STATE_SNAPSHOT_BYTES",
    "MOVER_WITNESS_BYTES",
    "MOVER_WITNESS_READ",
    "RECEIPT_BYTES",
    "CHAIN_STEPS",
]

STATE_SNAPSHOT_BYTES = 64
"""STATE 快照长度：0x11E5AAA00 起 64 字节，覆盖 24 字节请求块与紧随其后的记录。"""

MOVER_WITNESS_BYTES = 0x1C
"""蹦床见证区有效长度：7 个 32 位字（魔数 / 阶段 / 状态 / 最近返回值 / 读到的字节数 / 关闭返回值 / 模块体返回值）。"""

MOVER_WITNESS_READ = 0x20
"""读见证区时实际读的字节数（8 的倍数，链路按 qword 读），取前 0x1C 字节解包。"""

RECEIPT_BYTES = blockflow.RECEIPT_BYTES
"""模块回执长度：+0x00 操作 / +0x04 状态字 / +0x08 长度 / +0x0C 源地址低 32。"""

CHAIN_STEPS = (
    "快照 STATE（0x11E5AAA00 起 64 字节）",
    "清蹦床见证区与模块回执槽",
    "publish_block 写 24 字节读块请求到 0x11E5AAA00",
    "写 S9MOVE 蹦床 → 改分派指针 → 原生调用 → finally 还原指针",
    "读蹦床见证区 0x1C 字节判阶段字",
    "阶段字 == 6 才读模块回执（+0x04 状态字 / +0x08 长度 / +0x0C 源地址）",
    "回执 OK 才 dq 读 dest 那 512 字节并喂 BlockAssembler",
    "finally 把 STATE 快照写回",
)
"""计划里打印用的链步骤（顺序即执行顺序）。"""


class MoverFlowError(core.PatchError):
    """搬运链失败。"""


# ---------------------------------------------------------------------------
# 模块与计划
# ---------------------------------------------------------------------------


def load_mover_module() -> Any:
    """取机内搬运蹦床模块（kit.s9mod.arm.src.codex_mover）。

    Returns:
        模块对象。

    Raises:
        MoverFlowError: 模块不存在。
    """
    try:
        from .arm.src import codex_mover  # type: ignore
        return codex_mover
    except Exception:  # noqa: BLE001 -- 相对导入失败时退回绝对包名
        pass
    try:
        from importlib import import_module
        return import_module("kit.s9mod.arm.src.codex_mover")
    except Exception as exc:  # noqa: BLE001
        raise MoverFlowError("取不到机内搬运蹦床模块 codex_mover：%s" % exc)


def _int_attr(module: Any, name: str, default: Optional[int] = None) -> int:
    """取模块上的整型常量。

    Args:
        module: 模块。
        name: 属性名。
        default: 缺属性时的取值；None 表示必须存在。

    Returns:
        整型值。

    Raises:
        MoverFlowError: 属性缺失且没有默认值。
    """
    value = getattr(module, name, None)
    if value is None:
        if default is None:
            raise MoverFlowError("搬运蹦床模块缺少常量 %s" % name)
        return int(default)
    return int(value)


def mover_plan(module: Any = None, load: Optional[int] = None,
               extra: str = "") -> tramp.TrampPlan:
    """生成 S9MOVE 的蹦床计划（不改任何内存）。

    与 tramp.plan() 的差别：tramp.plan() 会调 sentinel_of(module) 找哨兵常量，
    而 codex_mover 没有 SENTINEL / RETURN 之类属性（它 ctx 无关，返回值落在
    MODRET_OFFSET），所以这里自己构造 TrampPlan，sentinel 置 0 且**不使用**
    tramp 的三态判读——本模块按阶段字 + 模块回执自己判。

    **对原生调用入参不做任何假设。** 真机第一轮（docs/60）已钉死固件自己塞给
    蹦床入口的四个寄存器：x0=1、x1=0x16670950、x2=指针槽当前值、x3=0xF6C75740。
    本链既不传参也不核对这四个值（expect_args 恒为 None），也不拿
    avio_lut_read_test 的返回值当判据（plan.sentinel=0，native_value 只记录）。
    判据只有两条：蹦床见证区的阶段字，以及模块回执的状态字。

    Args:
        module: 机内模块；省略时自动取 codex_mover。
        load: 装载地址；省略时用模块的 MOVER_LOAD。
        extra: 追加到源码末尾的额外语句。

    Returns:
        TrampPlan。

    Raises:
        MoverFlowError: 汇编失败或地址非法。
    """
    module = module if module is not None else load_mover_module()
    try:
        body = tramp.build_bytes(module, extra)
    except tramp.TrampError as exc:
        raise MoverFlowError(str(exc))
    address = int(load) if load is not None else _int_attr(module, "MOVER_LOAD")
    witness = _int_attr(module, "WITNESS")
    padded = (len(body) + 7) // 8 * 8
    try:
        tramp.validate(address, padded)
    except tramp.TrampError as exc:
        raise MoverFlowError(str(exc))
    blob = body + b"\x00" * (padded - len(body))
    qwords = [(address + offset, blob[offset:offset + 8])
              for offset in range(0, padded, 8)]
    witness_addrs = [witness + 4 * index
                     for index in range(tramp.WITNESS_WORDS)]
    return tramp.TrampPlan(
        name=str(getattr(module, "NAME", "S9MOVE")),
        load=address,
        witness=witness,
        length=len(body),
        padded=padded,
        sha256=hashlib.sha256(body).hexdigest(),
        body=body,
        qwords=qwords,
        witness_addrs=witness_addrs,
        sentinel=0,
        magic=_int_attr(module, "MAGIC"),
        step_count=_int_attr(module, "STAGE_HANDOFF"),
        arg_offsets=tramp.ARG_OFFSETS,
        standin=False,
    )


# ---------------------------------------------------------------------------
# 见证区 / 状态字命名
# ---------------------------------------------------------------------------


def _name_map(module: Any, prefix: str) -> Dict[int, str]:
    """把模块上某前缀的整型常量翻成 {值: 名字}。

    Args:
        module: 模块。
        prefix: 属性名前缀。

    Returns:
        值到属性名的映射。
    """
    out: Dict[int, str] = {}
    for key in dir(module):
        if not key.startswith(prefix):
            continue
        # 见证区偏移常量（*_OFFSET）不是状态/阶段字，别让它们抢名字：
        # codex_mover.STAGE_OFFSET 恰好等于 4，会把 STAGE_READ_OK 顶掉。
        if key.endswith("_OFFSET"):
            continue
        value = getattr(module, key, None)
        if isinstance(value, int) and not isinstance(value, bool):
            out.setdefault(int(value), key)
    return out


def mover_stage_name(module: Any, stage: int) -> str:
    """阶段字的名字（未知就回 Unknown）。

    Args:
        module: 搬运蹦床模块。
        stage: 阶段字。

    Returns:
        形如 "STAGE_READ_OK" 或 "Unknown(9)"。
    """
    return _name_map(module, "STAGE_").get(int(stage), "Unknown(%d)" % int(stage))


def mover_status_name(module: Any, code: int) -> str:
    """蹦床状态字的名字。

    Args:
        module: 搬运蹦床模块。
        code: 状态字。

    Returns:
        形如 "ST_FNV" 或 "Unknown(0x........)"（字面值请看 codex_mover）。
    """
    return _name_map(module, "ST_").get(
        int(code), "Unknown(0x%08X)" % (int(code) & 0xFFFFFFFF))


def persist_status_name(code: int) -> str:
    """模块回执状态字的名字。

    Args:
        code: 状态字。

    Returns:
        形如 "ST_BAD_SEG" 或 "Unknown(0x53394E5B)"。
    """
    return _name_map(codex_persist, "ST_").get(
        int(code), "Unknown(0x%08X)" % (int(code) & 0xFFFFFFFF))


@dataclass(frozen=True)
class MoverWitness:
    """S9MOVE 见证区（0x1C 字节）的解包结果。

    Attributes:
        magic: +0x00 魔数（应为 codex_mover.MAGIC）。
        stage: +0x04 阶段字 1..6；失败时停在出错那一步。
        code: +0x08 状态字（成功路径 ST_OK）。
        lastret: +0x0C 最近一次固件 API 的返回值。
        readbytes: +0x10 读块实际读到的字节数。
        closeret: +0x14 关闭调用的返回值。
        modret: +0x18 模块体返回值。
        handoff: 交接阶段字（模块的 STAGE_HANDOFF）。
    """

    magic: int
    stage: int
    code: int
    lastret: int
    readbytes: int
    closeret: int
    modret: int
    handoff: int = 6

    @property
    def executed(self) -> bool:
        """阶段字是否已到交接（模块体已执行）。"""
        return int(self.stage) >= int(self.handoff)

    def as_dict(self) -> Dict[str, Any]:
        """结构化表示。"""
        return {
            "magic": "0x%08X" % (self.magic & 0xFFFFFFFF),
            "stage": int(self.stage),
            "code": "0x%08X" % (self.code & 0xFFFFFFFF),
            "lastret": "0x%08X" % (self.lastret & 0xFFFFFFFF),
            "readbytes": int(self.readbytes),
            "closeret": "0x%08X" % (self.closeret & 0xFFFFFFFF),
            "modret": "0x%08X" % (self.modret & 0xFFFFFFFF),
            "executed": self.executed,
        }

    def line(self) -> str:
        """一行可打印摘要。"""
        return ("魔数 0x%08X 阶段 %d 状态 0x%08X 最近返回 0x%08X 读到 %d 字节 "
                "关闭返回 0x%08X 模块体返回 0x%08X"
                % (self.magic & 0xFFFFFFFF, self.stage, self.code & 0xFFFFFFFF,
                   self.lastret & 0xFFFFFFFF, self.readbytes,
                   self.closeret & 0xFFFFFFFF, self.modret & 0xFFFFFFFF))


def parse_mover_witness(module: Any, raw: bytes) -> MoverWitness:
    """把见证区字节解成 MoverWitness。

    偏移一律读模块常量（codex_mover.MAGIC_OFFSET 等），主机侧不另抄字面量。

    Args:
        module: 搬运蹦床模块。
        raw: 至少 MOVER_WITNESS_BYTES 字节。

    Returns:
        MoverWitness。

    Raises:
        MoverFlowError: 字节不够或偏移越界。
    """
    payload = bytes(raw)[:MOVER_WITNESS_BYTES]
    if len(payload) < MOVER_WITNESS_BYTES:
        raise MoverFlowError("蹦床见证区只读到 %d 字节，应为 %d"
                             % (len(payload), MOVER_WITNESS_BYTES))
    words = list(struct.unpack("<%dI" % (MOVER_WITNESS_BYTES // 4), payload))

    def word(name: str) -> int:
        offset = _int_attr(module, name)
        index = offset // 4
        if index >= len(words):
            raise MoverFlowError("见证区偏移 %s=0x%X 超出 0x%X 字节"
                                 % (name, offset, MOVER_WITNESS_BYTES))
        return words[index] & 0xFFFFFFFF

    return MoverWitness(
        magic=word("MAGIC_OFFSET"),
        stage=word("STAGE_OFFSET"),
        code=word("CODE_OFFSET"),
        lastret=word("LASTRET_OFFSET"),
        readbytes=word("READBYTES_OFFSET"),
        closeret=word("CLOSERET_OFFSET"),
        modret=word("MODRET_OFFSET"),
        handoff=_int_attr(module, "STAGE_HANDOFF"),
    )


@dataclass
class MoverSegmentResult:
    """一段搬运链的可核对记录。

    Attributes:
        segment: 原始请求段。
        request: 写进 STATE 的 24 字节请求块。
        witness: 蹦床见证区；没读到时为 None。
        receipt: 模块回执；阶段字 < 6 时为 None。
        tramp_verdict: tramp 自己的三态判读（仅供参考，本模块不采用）。
        native_value: avio_lut_read_test 的返回值。
        pointer_after: 还原后读到的指针槽值。
        problems: 失败原因；空表示这一段走通了。
        state_restored: STATE 快照是否已写回并回读一致。
    """

    segment: blockread.Segment
    request: bytes = b""
    witness: Optional[MoverWitness] = None
    receipt: Optional[blockflow.SegmentReceipt] = None
    tramp_verdict: str = ""
    native_value: Optional[int] = None
    pointer_after: int = 0
    problems: List[str] = field(default_factory=list)
    state_restored: bool = False

    @property
    def ok(self) -> bool:
        """这一段是否走通。"""
        return not self.problems

    def as_dict(self, with_data: bool = False) -> Dict[str, Any]:
        """结构化表示。"""
        payload: Dict[str, Any] = {
            "segment": self.segment.as_dict(),
            "request": self.request.hex(),
            "witness": self.witness.as_dict() if self.witness else None,
            "receipt": (self.receipt.as_dict(with_data=with_data)
                        if self.receipt else None),
            "tramp_verdict": self.tramp_verdict,
            "native_value": self.native_value,
            "pointer_after": "0x%X" % self.pointer_after,
            "state_restored": self.state_restored,
            "ok": self.ok,
            "problems": list(self.problems),
        }
        return payload

    def line(self) -> str:
        """一行可打印摘要。"""
        head = "块 %d 偏移 0x%05X → dest 0x%X" % (
            self.segment.block, self.segment.offset, self.segment.dest)
        if self.ok:
            return head + "  搬运链 OK  读回 %d 字节" % (
                len(self.receipt.data) if self.receipt else 0)
        return head + "  失败：%s" % "; ".join(self.problems)


# ---------------------------------------------------------------------------
# 流程
# ---------------------------------------------------------------------------


class MoverReadFlow(blockflow.BlockReadFlow):
    """把 blockflow 的「发布 → 触发 → 收割 → 读 dest」换成真机搬运链。

    继承来的东西一个不改：layout() / plan() / pending() / missing() / run() /
    verdict() / evaluate() / exit_code() / snapshot() / restore() / save() /
    load()。覆盖的只有三处：capability()、harvest()、read_segment()。
    """

    def __init__(self, link: Any, blocks: Sequence[int] = (0, 1, 2),
                 dest: Optional[int] = None,
                 assembler: Optional[blockread.BlockAssembler] = None,
                 runner: Optional[inmcu.InMcuRunner] = None,
                 request_addr: int = inmcu.REQUEST_ADDR,
                 witness_addr: int = inmcu.WITNESS_ADDR,
                 module: Any = None, load: Optional[int] = None,
                 mover_witness: Optional[int] = None,
                 state_addr: Optional[int] = None,
                 extra: str = "") -> None:
        """构造流程。

        Args:
            link: 带 dq_bytes / eq_bytes / command 的链路；None 表示没有后端。
            blocks: 请求的块索引。
            dest: 显式 dest 起点；None 用默认起点并自动避让禁区。
            assembler: 已有拼接器（续读时传入）。
            runner: 已有投递器；省略时按 link 新建。
            request_addr: 请求块地址（默认 STATE 区头 0x11E5AAA00）。
            witness_addr: 模块回执地址（默认 0x11E5AA800）。
            module: 搬运蹦床模块；省略时取 codex_mover。
            load: 蹦床加载址；省略时用模块的 MOVER_LOAD。
            mover_witness: 蹦床见证区地址；省略时用模块的 WITNESS。
            state_addr: STATE 快照地址；省略时等于 request_addr。
            extra: 追加到蹦床源码末尾的额外语句。

        Raises:
            BlockFlowError: 块索引非法或 dest 非法。
        """
        super().__init__(link, blocks=blocks, dest=dest, assembler=assembler,
                         runner=runner, request_addr=request_addr,
                         witness_addr=witness_addr)
        self.module = module if module is not None else load_mover_module()
        # 注意：属性名不能叫 load —— blockflow.BlockReadFlow.load(path) 是
        # 「从快照文件恢复已读片段」的方法，同名会把它盖掉，续跑直接失效。
        self.load_addr = (int(load) if load is not None
                          else _int_attr(self.module, "MOVER_LOAD"))
        self.mover_witness = (int(mover_witness) if mover_witness is not None
                              else _int_attr(self.module, "WITNESS"))
        self.state_addr = (int(state_addr) if state_addr is not None
                           else int(self.request_addr))
        self.extra = extra
        self._tramp_plan: Optional[tramp.TrampPlan] = None
        self.mover_results: List[MoverSegmentResult] = []

    # ---- 后端能力

    def capability(self) -> Dict[str, Any]:
        """判断后端能不能跑机内搬运链。

        判据是「原生分派通路」：链路自己必须同时提供 dq_bytes / eq_bytes /
        command——写蹦床、改指针、发 avio_lut_read_test、读见证区全靠这三个
        动词。后端只有 execute_block_read() 是不够的（本模块不走那个钩子），
        没有链路（offline）直接拒绝。

        Returns:
            {"supported", "hook", "backend", "reason"}。
        """
        if self.link is None:
            return {
                "supported": False,
                "hook": None,
                "backend": None,
                "reason": "没有链路（offline）：机内搬运链需要 dq_bytes / "
                          "eq_bytes / command 三个原生动词，不做静默兜底",
            }
        missing = [name for name in ("dq_bytes", "eq_bytes", "command")
                   if not callable(getattr(self.link, name, None))]
        if missing:
            return {
                "supported": False,
                "hook": None,
                "backend": type(self.link).__name__,
                "reason": "链路缺少原生动词 %s：机内搬运链靠「写蹦床 → 改分派"
                          "指针 → 原生调用 → 还原指针」触发，没有替代路径"
                          % ", ".join(missing),
            }
        return {
            "supported": True,
            "hook": "native_dispatch",
            "backend": type(self.link).__name__,
            "reason": "链路提供 dq_bytes / eq_bytes / command，可走 写蹦床 → "
                      "改分派指针 → 原生调用 → 还原指针",
        }

    def trigger(self) -> None:
        """本模块不通过后端钩子触发；能力判据见 capability()。

        Raises:
            MoverFlowError: 后端不支持机内搬运链。
        """
        info = self.capability()
        if not info["supported"]:
            raise MoverFlowError(info["reason"])

    # ---- 蹦床计划

    @property
    def tramp_plan(self) -> tramp.TrampPlan:
        """S9MOVE 的蹦床计划（首次访问时汇编，之后缓存）。"""
        if self._tramp_plan is None:
            self._tramp_plan = mover_plan(self.module, self.load_addr,
                                          self.extra)
        return self._tramp_plan

    # ---- 基础读写

    def _write(self, address: int, data: bytes) -> None:
        """往 RAM 写一段。

        Args:
            address: 地址。
            data: 字节。
        """
        self.link.eq_bytes(int(address), bytes(data))

    def _read_words(self, address: int, count: int) -> List[int]:
        """从 RAM 读 count 个 32 位小端字。

        Args:
            address: 地址。
            count: 字数。

        Returns:
            字列表。

        Raises:
            MoverFlowError: 读回的字节数不对。
        """
        raw = self._read(int(address), int(count) * 4)
        if len(raw) != int(count) * 4:
            raise MoverFlowError("0x%X 只读回 %d 字节，应为 %d"
                                 % (int(address), len(raw), int(count) * 4))
        return list(struct.unpack("<%dI" % int(count), raw))

    # ---- 链上的每一步

    def clear_slots(self) -> None:
        """清蹦床见证区（0x20 字节）与模块回执槽（0x10 字节）。

        不清的话，上一次的回执会让这一次的失败看起来像成功。
        """
        self._write(self.mover_witness, b"\x00" * MOVER_WITNESS_READ)
        self._write(self.witness_addr, b"\x00" * RECEIPT_BYTES)

    def _assert_pointer_restored(self) -> int:
        """确认分派指针已还原成原厂值；没还原就再还原一次并复核。

        Returns:
            指针槽当前值。

        Raises:
            MoverFlowError: 指针没还原成 core.POINTER_STOCK_WORD。
        """
        runner = dispatch.Dispatch(self.link)
        now = runner.read_pointer()
        if now != core.POINTER_STOCK_WORD:
            runner.restore()
            now = runner.read_pointer()
            if now != core.POINTER_STOCK_WORD:
                raise MoverFlowError(
                    "分派指针未还原：读到 0x%X，应为 0x%X"
                    % (now, core.POINTER_STOCK_WORD))
        return now

    def read_mover_witness(self) -> MoverWitness:
        """读蹦床见证区并解包。

        Returns:
            MoverWitness。
        """
        raw = self._read(self.mover_witness, MOVER_WITNESS_READ)
        return parse_mover_witness(self.module, raw)

    def harvest(self, segment: blockread.Segment) -> blockflow.SegmentReceipt:
        """读模块回执（+0x04 状态字 / +0x08 长度 / +0x0C 源地址）并逐字段核对。

        与 blockflow.harvest() 的差别只在消息：状态字带上 codex_persist 的
        常量名，便于直接看出是 ST_BAD_SEG 还是 ST_BAD_DST。

        Args:
            segment: 刚发布并触发过的段。

        Returns:
            SegmentReceipt（problems 非空即失败）。
        """
        raw = self._read(self.witness_addr, RECEIPT_BYTES)
        if len(raw) != RECEIPT_BYTES:
            raise MoverFlowError("模块回执只读回 %d 字节，应为 %d"
                                 % (len(raw), RECEIPT_BYTES))
        op, status, length, source = struct.unpack("<IIII", raw)
        problems: List[str] = []
        if op != codex_persist.OP_BLOCK_READ:
            problems.append("回执操作码 0x%08X 不是读块操作码 %d"
                            % (op, codex_persist.OP_BLOCK_READ))
        if status != codex_persist.ST_OK:
            problems.append("模块回执状态字 0x%08X（%s）不是 ST_OK 0x%08X"
                            % (status, persist_status_name(status),
                               codex_persist.ST_OK))
        if length != segment.length:
            problems.append("回执字节数 %d 与请求 %d 不符"
                            % (length, segment.length))
        want_source = segment.source & 0xFFFFFFFF
        if source != want_source:
            problems.append("回执源地址 0x%08X 与请求 0x%08X 不符"
                            % (source, want_source))
        return blockflow.SegmentReceipt(segment=segment, op=op, status=status,
                                        length=length, source=source,
                                        problems=problems)

    def _restore_state(self, snapshot: bytes,
                       result: MoverSegmentResult) -> None:
        """把 STATE 快照写回并回读比对。

        Args:
            snapshot: 快照字节。
            result: 这一段的记录（成功后标记 state_restored）。

        Raises:
            MoverFlowError: 回读与快照不一致。
        """
        self._write(self.state_addr, snapshot)
        back = self._read(self.state_addr, STATE_SNAPSHOT_BYTES)
        if back != snapshot:
            raise MoverFlowError("STATE 还原回读不一致：0x%X 起 %d 字节"
                                 % (self.state_addr, STATE_SNAPSHOT_BYTES))
        result.state_restored = True

    # ---- 一段

    def read_segment(self, segment: blockread.Segment) -> blockflow.SegmentReceipt:
        """发布 → 写蹦床/改指针/原生调用/还原指针 → 收见证 → 读回执 → 读 dest。

        三分支判读（任何一步失败都**不读 dest、不喂拼接器**）：

        * 阶段字 < 6（或魔数不对）→ 蹦床自己失败，报阶段 + 状态字；
        * 阶段字 == 6 但模块回执状态字不是 ST_OK → 报回执状态字；
        * 阶段字 == 6 且回执 OK → dq 读 dest 512 字节喂 BlockAssembler。

        STATE 快照在 finally 里写回，无论成败。

        Args:
            segment: 请求段。

        Returns:
            SegmentReceipt（problems 非空即失败）。

        Raises:
            MoverFlowError: 后端不支持、蹦床执行炸了、指针没还原或 STATE 没还原。
        """
        info = self.capability()
        if not info["supported"]:
            raise MoverFlowError(info["reason"])

        snapshot = self._read(self.state_addr, STATE_SNAPSHOT_BYTES)
        if len(snapshot) != STATE_SNAPSHOT_BYTES:
            raise MoverFlowError("STATE 快照只读到 %d 字节，应为 %d"
                                 % (len(snapshot), STATE_SNAPSHOT_BYTES))

        result = MoverSegmentResult(segment=segment)
        self.mover_results.append(result)
        receipt = blockflow.SegmentReceipt(segment=segment)
        try:
            self.clear_slots()
            raw = self.request_block(segment)
            result.request = raw
            written = self.runner.publish_block(raw, address=self.request_addr,
                                                clear=False)
            if written != len(raw):
                raise MoverFlowError("请求块只写进 %d 字节，应为 %d"
                                     % (written, len(raw)))

            plan = self.tramp_plan
            try:
                tramp_result = tramp.run(self.link, plan)
            except Exception as exc:  # noqa: BLE001 -- 指针已由 finally 还原
                self._assert_pointer_restored()
                raise MoverFlowError("蹦床执行失败（指针已还原）：%s" % exc)
            result.tramp_verdict = tramp_result.verdict
            result.native_value = tramp_result.native_value
            result.pointer_after = self._assert_pointer_restored()

            witness = self.read_mover_witness()
            result.witness = witness
            magic = _int_attr(self.module, "MAGIC")
            if (witness.magic & 0xFFFFFFFF) != (magic & 0xFFFFFFFF):
                receipt.problems.append(
                    "蹦床见证区魔数 0x%08X 不是 0x%08X：S9MOVE 没有被执行"
                    % (witness.magic & 0xFFFFFFFF, magic & 0xFFFFFFFF))
                result.problems.extend(receipt.problems)
            elif not witness.executed:
                receipt.problems.append(
                    "蹦床自己失败：阶段字 %d（%s）状态字 0x%08X（%s）"
                    % (witness.stage, mover_stage_name(self.module, witness.stage),
                       witness.code & 0xFFFFFFFF,
                       mover_status_name(self.module, witness.code)))
                result.problems.extend(receipt.problems)
            else:
                receipt = self.harvest(segment)
                result.receipt = receipt
                result.problems.extend(receipt.problems)
                if receipt.ok:
                    data = self._read(segment.dest, segment.length)
                    if len(data) != segment.length:
                        receipt.problems.append(
                            "dest 只读回 %d 字节，应为 %d"
                            % (len(data), segment.length))
                        result.problems.extend(receipt.problems)
                    else:
                        receipt.data = data
                        self.assembler.add(segment.block, segment.offset, data)
        finally:
            self._restore_state(snapshot, result)

        self.receipts.append(receipt)
        return receipt

    # ---- 报告

    def plan_summary(self, limit: Optional[int] = None) -> Dict[str, Any]:
        """只读计划摘要（不碰链路、不写内存），外加搬运链这一段。"""
        summary = super().plan_summary(limit=limit)
        plan = self.tramp_plan
        summary["mover"] = {
            "module": str(getattr(self.module, "NAME", "S9MOVE")),
            "load": "0x%X" % plan.load,
            "witness": "0x%X" % plan.witness,
            "length": plan.length,
            "padded": plan.padded,
            "sha256": plan.sha256,
            "magic": "0x%08X" % (plan.magic & 0xFFFFFFFF),
            "handoff_stage": plan.step_count,
            "state_addr": "0x%X" % self.state_addr,
            "state_snapshot_bytes": STATE_SNAPSHOT_BYTES,
            "request_addr": "0x%X" % self.request_addr,
            "receipt_addr": "0x%X" % self.witness_addr,
            "pointer_slot": "0x%X" % core.HOOK_CHAIN.pointer,
            "pointer_stock": "0x%X" % core.POINTER_STOCK_WORD,
            "steps": list(CHAIN_STEPS),
        }
        return summary

    def as_dict(self, with_data: bool = False) -> Dict[str, Any]:
        """结构化全量结果，外加每段的搬运链记录。"""
        payload = super().as_dict(with_data=with_data)
        payload["mover"] = [item.as_dict(with_data=with_data)
                            for item in self.mover_results]
        return payload

    def line(self) -> str:
        """一行结论摘要；搬运链有失败时把首段原因带上。"""
        base = super().line()
        failed = [item for item in self.mover_results if not item.ok]
        if failed:
            return base + "；搬运链失败 %d 段（首段：%s）" % (
                len(failed), failed[0].line())
        return base
