# -*- coding: utf-8 -*-
"""blockfnv -- 机内 flash 读 + FNV-1a 32 蹦床的主机侧流程。

机内模块 kit/s9mod/arm/src/codex_fread.py（S9FREAD）把「读一页 flash」和「算
FNV-1a 32」合成一次原生调用；本模块是它的主机侧：出计划、把参数块写进 STATE、
改分派指针槽、原生调用、读见证区、还原指针槽、三态判读。

**一次调用的形状**（与 tramp.run 同构，只是参数块与见证区布局不同）::

    参数块 STATE = 0x11E5AAA00（0x28 字节，<QQI4xQQ）
        +0x00 src     flash 源地址
        +0x08 length  字节数，必须是 PAGE = 0x100 的整数倍
        +0x10 fnv     FNV-1a 32 状态：进 = 初值 / 上一段终值，出 = 终值
        +0x18 dest    拷贝目的地；0 = 只算 FNV 不拷贝
        +0x20 done    出参：已处理字节数
    见证区 WITNESS = 0x11E5AA800（0x10 字节）
        +0x00 魔数 0x31445246   +0x04 阶段 1 进入 / 2 完成 / 0xFF 失败
        +0x08 lastret（失败时写 flash 读 API 的 w0）

**整块校验靠链式调用。** 一块 128 KiB 一次调用太长（实测按 0x4000 一段发），
本模块按 chunk 循环：上一段出参 fnv 作为下一段进参，段与段的边界不影响 FNV-1a
（它是纯顺序流），所以最后一段的终值就是整块校验值。

**三态退出码**（与 blockflow 一致）：executed-ok → 0，executed-but-wrong → 3，
not-executed → 1。

**指针槽必须还原。** 无论成功失败，finally 里都把 core.HOOK_CHAIN.pointer 写回
原厂值 0x11C758BE0 并回读校验；对不上就抛错——把相机留在「分派指针指向 RAM」
的状态比这次校验失败严重得多。

**参数块为什么不是 24 字节。** 任务书里写的是「走 inmcu 的 24 字节 <IIQ> 请求块」，
但 <IIQ> 只能带 (step_id, sector, stage) 三个字段，装不下 src / length / fnv /
dest / done 五个（0x28 字节）。因此本模块走 inmcu.InMcuRunner.publish_block()
——它接受任意 8 字节倍数的块并原样落地，不补零、不截断——把 0x28 字节整块写进
STATE。**这一处与任务书字面不一致，列入 UNCERTAIN。**

UNCERTAIN
---------
* 参数块长度 0x28 ≠ 任务书说的 24 字节（见上）。
* 真机上「主机侧读同一段 flash 算 FNV」这条对账通路没有在本次交付里验证：本模块
  只有在链路底下有 read_block（模拟器）时才自动算主机 FNV；串口链路下 expect_fnv
  由调用方给（s9.py 给的是 data/flash_layout.json 的官方 state0 三元组）。
* 失败路径上模块不写 fnv（+0x10 仍是进参初值），因此判读只看阶段与哨兵，不看 fnv。
"""

from __future__ import annotations

import hashlib
import struct
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from . import blockread, card, core, dispatch, inmcu, tramp

__all__ = [
    "BlockFnvError",
    "ChunkResult",
    "BlockResult",
    "VERDICT_NOT_EXECUTED",
    "VERDICT_WRONG",
    "VERDICT_OK",
    "EXIT_OK",
    "EXIT_MISMATCH",
    "EXIT_INCOMPLETE",
    "PARAM_BLOCK_BYTES",
    "WITNESS_BYTES",
    "CHUNK_BYTES",
    "BLOCKS",
    "fnv1a32",
    "load_module",
    "build_bytes",
    "plan",
    "param_block",
    "parse_param",
    "read_param",
    "read_witness",
    "witness_words",
    "judge",
    "exit_code",
    "aggregate",
    "flash_reader",
    "flash_read_hook",
    "register_flash_hook",
    "host_fnv",
    "official_fnv",
    "run_chunk",
    "run_block",
    "run_blocks",
]

VERDICT_NOT_EXECUTED = tramp.VERDICT_NOT_EXECUTED
"""见证区没有魔数：这段字节根本没被执行。"""

VERDICT_WRONG = tramp.VERDICT_WRONG
"""执行了，但阶段 / 哨兵 / 校验值对不上。"""

VERDICT_OK = tramp.VERDICT_OK
"""执行了，且见证区、哨兵、校验值全部对得上。"""

EXIT_OK = 0
EXIT_MISMATCH = 3
EXIT_INCOMPLETE = 1

PARAM_BLOCK_BYTES = 0x28
"""参数块长度：src(8) + length(8) + fnv(4) + pad(4) + dest(8) + done(8)。"""

WITNESS_BYTES = 0x10
"""见证区长度：魔数(4) + 阶段(4) + lastret(4) + 保留(4)。"""

CHUNK_BYTES = 0x4000
"""单次调用的长度上限（真机实测按 16 KiB 一段发整块校验）。"""

BLOCKS = (0, 1, 2)
"""三块持久化块的下标。"""


class BlockFnvError(core.PatchError):
    """机内读块校验流程的错误。"""


def fnv1a32(data: bytes, state: Optional[int] = None) -> int:
    """带进位的 FNV-1a 32。

    core.fnv1a32 / card.fnv1a32 都只从 basis 起算，不接受进位状态；链式调用
    （上一段终值喂给下一段）必须自己带状态，所以这里补一个同算法的实现。

    Args:
        data: 参与校验的字节。
        state: 起始状态；省略时用 core.FNV_OFFSET_BASIS。

    Returns:
        32 位无符号整数。
    """
    value = core.FNV_OFFSET_BASIS if state is None else (int(state) & 0xFFFFFFFF)
    for byte in data:
        value ^= byte
        value = (value * core.FNV_PRIME) & 0xFFFFFFFF
    return value


def load_module(required: bool = True) -> Any:
    """取机内读块模块。

    与 tramp.load_module 同构：先按 kit.s9mod.arm 的 MODULES 注册表找 S9FREAD，
    再退回按包名 import codex_fread。

    Args:
        required: True 时找不到真模块就抛错。

    Returns:
        模块对象。

    Raises:
        BlockFnvError: required=True 且模块不存在。
    """
    from importlib import import_module

    # 注册表只是加速手段：主控还没把 S9FREAD 写进 MODULES 时，直接按文件名 import
    # 也必须能用，否则子命令会在注册表落地前就不可用。
    packages = ["kit.s9mod.arm.src.codex_fread", "kit.s9mod.arm.src"]
    try:
        from . import arm as arm_pkg  # type: ignore
    except Exception:  # noqa: BLE001 -- 注册表只是加速手段
        arm_pkg = None
    if arm_pkg is not None:
        for name, _kind, source_module in getattr(arm_pkg, "MODULES", ()):
            if name == "S9FREAD":
                candidate = "kit.s9mod.arm.src.%s" % source_module
                if candidate not in packages:
                    packages.insert(0, candidate)
                break
    for full in packages:
        try:
            module = import_module(full)
        except ModuleNotFoundError as exc:
            if exc.name not in (full, full.rsplit(".", 1)[0]):
                raise
            continue
        if hasattr(module, "build_source"):
            return module
    if required:
        raise BlockFnvError("找不到 kit/s9mod/arm/src/codex_fread.py，"
                            "机内读块模块还没交付")
    raise BlockFnvError("机内读块模块不可用")


def build_bytes(module: Any = None, extra: str = "") -> bytes:
    """把模块源码编成机器码。

    Args:
        module: 机内模块；省略时自动取。
        extra: 追加到源码末尾的额外语句（测试用）。

    Returns:
        机器码字节。

    Raises:
        BlockFnvError: 汇编失败或编出来是空的。
    """
    module = module if module is not None else load_module()
    source = module.build_source(extra) if extra else module.build_source()
    try:
        body = card.assemble(source)
    except card.CardError as exc:
        raise BlockFnvError("机内读块模块汇编失败：%s" % exc)
    if not body:
        raise BlockFnvError("机内读块模块编出来是空的")
    return body


def plan(module: Any = None, load: Optional[int] = None,
         extra: str = "") -> tramp.TrampPlan:
    """生成计划：字节、装载地址、待写 qword、待读见证字。

    装载址必须参数化：主控正在扫可执行空地，换址时只改这里的 load，模块字节
    一个字都不用动（模块里没有依赖自身位置的字节）。

    Args:
        module: 机内模块；省略时自动取。
        load: 装载地址；省略时用模块的 RAM_LOAD。
        extra: 追加到源码末尾的额外语句。

    Returns:
        tramp.TrampPlan（sentinel / magic / step_count 取自本模块的约定）。

    Raises:
        BlockFnvError: 地址非法或汇编失败。
    """
    module = module if module is not None else load_module()
    body = build_bytes(module, extra)
    address = int(load) if load is not None else int(getattr(module, "RAM_LOAD", 0))
    witness = int(getattr(module, "WITNESS", core.HOOK_CHAIN.witness))
    padded = (len(body) + 7) // 8 * 8
    try:
        tramp.validate(address, padded)
    except tramp.TrampError as exc:
        raise BlockFnvError(str(exc))
    blob = body + b"\x00" * (padded - len(body))
    qwords = [(address + offset, blob[offset:offset + 8])
              for offset in range(0, padded, 8)]
    witness_addrs = [witness + 4 * index
                     for index in range(WITNESS_BYTES // 4)]
    return tramp.TrampPlan(
        name=str(getattr(module, "NAME", "S9FREAD")),
        load=address,
        witness=witness,
        length=len(body),
        padded=padded,
        sha256=hashlib.sha256(body).hexdigest(),
        body=body,
        qwords=qwords,
        witness_addrs=witness_addrs,
        sentinel=int(getattr(module, "SENTINEL", 0)),
        magic=int(getattr(module, "MAGIC", 0)),
        step_count=int(getattr(module, "STAGE_DONE", 0)),
        arg_offsets=(),
        standin=False,
    )


def param_block(src: int, length: int, fnv: Optional[int] = None,
                dest: int = 0, done: int = 0) -> bytes:
    """按模块约定打一个 0x28 字节的参数块。

    Args:
        src: flash 源地址。
        length: 字节数。
        fnv: FNV-1a 32 进位状态；省略时用模块的 FNV_BASIS。
        dest: 拷贝目的地；0 = 只算 FNV。
        done: 出参初值（主机侧一律写 0）。

    Returns:
        0x28 字节。
    """
    module = load_module()
    state = int(getattr(module, "FNV_BASIS", core.FNV_OFFSET_BASIS)) \
        if fnv is None else (int(fnv) & 0xFFFFFFFF)
    return struct.pack("<QQI4xQQ", int(src) & 0xFFFFFFFFFFFFFFFF,
                       int(length) & 0xFFFFFFFFFFFFFFFF, state,
                       int(dest) & 0xFFFFFFFFFFFFFFFF,
                       int(done) & 0xFFFFFFFFFFFFFFFF)


def parse_param(blob: bytes) -> Dict[str, int]:
    """把 0x28 字节的参数块读回字段。

    Args:
        blob: 0x28 字节。

    Returns:
        {src, length, fnv, dest, done}。

    Raises:
        BlockFnvError: 长度不是 0x28。
    """
    if len(blob) != PARAM_BLOCK_BYTES:
        raise BlockFnvError("参数块应 %d 字节，实际 %d"
                            % (PARAM_BLOCK_BYTES, len(blob)))
    src, length, fnv, dest, done = struct.unpack("<QQI4xQQ", blob)
    return {"src": src, "length": length, "fnv": fnv, "dest": dest,
            "done": done}


def _read_bytes(link: Any, address: int, length: int) -> bytes:
    """按 8 字节一步把一段 RAM 读回来。

    不能一次 dq 40 字节：FlashProxy.dq_bytes 把单次读截到 16 字节（dq 的定长应答
    就是 16），一次要 40 只会拿到 16。所以统一按 8 字节循环——8 对模拟器（要求
    长度是 8 的倍数、地址 8 对齐）、对代理（16 上限）、对真机控制台（内部按 16
    补齐再裁剪）都成立。

    Args:
        link: 链路或模拟相机。
        address: 起始地址，必须 8 字节对齐。
        length: 需要的字节数，必须是 8 的倍数。

    Returns:
        恰好 length 字节。

    Raises:
        BlockFnvError: 参数不合法，或读回来的字节不够。
    """
    address = int(address)
    length = int(length)
    if length <= 0 or length % 8:
        raise BlockFnvError("读取长度 %d 必须是正的 8 字节倍数" % length)
    if address % 8:
        raise BlockFnvError("读取地址 0x%X 不是 8 字节对齐" % address)
    out = bytearray()
    while len(out) < length:
        chunk = link.dq_bytes(address + len(out), 8)
        if len(chunk) != 8:
            raise BlockFnvError("读 0x%X 只拿到 %d 字节，应为 8"
                               % (address + len(out), len(chunk)))
        out.extend(chunk)
    return bytes(out)


def read_param(link: Any, module: Any = None) -> Dict[str, int]:
    """从机内读回参数块。

    Args:
        link: 链路或模拟相机。
        module: 机内模块；省略时自动取。

    Returns:
        {src, length, fnv, dest, done}。
    """
    module = module if module is not None else load_module()
    address = int(getattr(module, "STATE", core.RECORD_STATE_BASE))
    return parse_param(_read_bytes(link, address, PARAM_BLOCK_BYTES))


def witness_words(link: Any, module: Any = None) -> List[int]:
    """读见证区四个字（魔数 / 阶段 / lastret / 保留）。

    Args:
        link: 链路或模拟相机。
        module: 机内模块；省略时自动取。

    Returns:
        四个 32 位字。
    """
    module = module if module is not None else load_module()
    address = int(getattr(module, "WITNESS", core.HOOK_CHAIN.witness))
    blob = _read_bytes(link, address, WITNESS_BYTES)
    return list(struct.unpack("<IIII", blob))


def read_witness(link: Any, module: Any = None) -> Dict[str, Any]:
    """读见证区并解成字段。

    Args:
        link: 链路或模拟相机。
        module: 机内模块；省略时自动取。

    Returns:
        {magic, stage, lastret, reserved, words}。
    """
    words = witness_words(link, module)
    return {"magic": words[0], "stage": words[1], "lastret": words[2],
            "reserved": words[3], "words": words}


def judge(witness: Any, native_value: Optional[int] = None,
          observed_fnv: Optional[int] = None,
          expect_fnv: Optional[int] = None,
          module: Any = None) -> str:
    """三态判读。

    判据顺序：没有魔数 → not-executed；阶段不是「完成」/ 哨兵不对 / 校验值不对
    → executed-but-wrong；全对 → executed-ok。

    Args:
        witness: read_witness() 的结果，或四个字。
        native_value: 原生调用返回的 w0；None 表示不判。
        observed_fnv: 机内算出来的 FNV 终值；None 表示不判。
        expect_fnv: 期望的 FNV；None 表示不判。
        module: 机内模块；省略时自动取。

    Returns:
        三个判读之一。
    """
    module = module if module is not None else load_module()
    if isinstance(witness, dict):
        words = list(witness.get("words") or [])
    else:
        words = list(witness)
    magic = words[0] if words else 0
    stage = words[1] if len(words) > 1 else 0
    if magic != int(getattr(module, "MAGIC", 0)):
        return VERDICT_NOT_EXECUTED
    if stage != int(getattr(module, "STAGE_DONE", 2)):
        return VERDICT_WRONG
    if native_value is not None and \
            int(native_value) != int(getattr(module, "SENTINEL", 0)):
        return VERDICT_WRONG
    if expect_fnv is not None and observed_fnv is not None and \
            (int(observed_fnv) & 0xFFFFFFFF) != (int(expect_fnv) & 0xFFFFFFFF):
        return VERDICT_WRONG
    return VERDICT_OK


def exit_code(verdict: str) -> int:
    """判读 → 退出码。

    Args:
        verdict: 三个判读之一。

    Returns:
        0 / 3 / 1。
    """
    if verdict == VERDICT_OK:
        return EXIT_OK
    if verdict == VERDICT_WRONG:
        return EXIT_MISMATCH
    return EXIT_INCOMPLETE


def aggregate(verdicts: Sequence[str]) -> str:
    """多段判读合成一个：没执行过优先，其次有错，全对才 ok。

    Args:
        verdicts: 各段判读。

    Returns:
        合成判读。
    """
    items = list(verdicts)
    if not items:
        return VERDICT_NOT_EXECUTED
    if any(item == VERDICT_NOT_EXECUTED for item in items):
        return VERDICT_NOT_EXECUTED
    if any(item == VERDICT_WRONG for item in items):
        return VERDICT_WRONG
    return VERDICT_OK


def flash_reader(link: Any, require_hook: bool = True
                ) -> Optional[Callable[[int, int], bytes]]:
    """在链路底下找一个能主机侧读 flash 的 read_block。

    默认只认「同时带 register_native_hook」的对象，也就是模拟器：只有它既能被
    主机直接读 flash，又能顶替固件的 flash 读 API，两边对账才成立。串口链路上
    的 FlashProxy 也有 read_block，但它走的是机内 S9PERS 通路——拿它当「主机侧
    期望值」是自证，不算对账，所以默认排除（require_hook=False 才放行）。

    Args:
        link: 链路或模拟相机。
        require_hook: 是否要求该对象同时能登记原生钩子。

    Returns:
        callable(address, length) -> bytes；找不到时 None。
    """
    for item in tramp._unwrap(link):
        reader = getattr(item, "read_block", None)
        if not callable(reader):
            continue
        if require_hook and not callable(getattr(item, "register_native_hook", None)):
            continue
        return reader
    return None


def flash_read_hook(reader: Callable[[int, int], bytes]) -> Callable[[Any], int]:
    """做一个顶替固件 flash 读 API 的钩子。

    调用约定（docs/61 实测）：x0=源地址、x1=缓冲、x2=长度、w0=0 成功。

    Args:
        reader: callable(address, length) -> bytes。

    Returns:
        callable(machine) -> w0。
    """

    def hook(machine: Any) -> int:
        source = machine.get(0) & 0xFFFFFFFFFFFFFFFF
        buffer = machine.get(1) & 0xFFFFFFFFFFFFFFFF
        length = machine.get(2) & 0xFFFFFFFF
        if length <= 0:
            return 0
        try:
            data = reader(source, length)
        except Exception:  # noqa: BLE001 -- 读失败一律按 API 非零返回处理
            return 1
        if data is None or len(data) != length:
            return 1
        machine.mem.write_bytes(buffer, bytes(data))
        return 0

    return hook


def register_flash_hook(link: Any, module: Any = None) -> bool:
    """链路底下是模拟器时，把 flash 读 API 的替身登记进去。

    Args:
        link: 链路或模拟相机。
        module: 机内模块；省略时自动取。

    Returns:
        True 表示登记成功（真机链路没有 register_native_hook，返回 False）。
    """
    module = module if module is not None else load_module()
    for item in tramp._unwrap(link):
        register = getattr(item, "register_native_hook", None)
        reader = getattr(item, "read_block", None)
        if callable(register) and callable(reader):
            register(int(getattr(module, "FLASH_READ", 0)),
                     flash_read_hook(reader))
            return True
    return False


def host_fnv(reader: Callable[[int, int], bytes], base: int, length: int,
             chunk: int = CHUNK_BYTES) -> int:
    """主机侧按同一分段读 flash 并链式算 FNV-1a 32。

    Args:
        reader: callable(address, length) -> bytes。
        base: 起始地址。
        length: 总字节数。
        chunk: 每段长度。

    Returns:
        32 位校验值。

    Raises:
        BlockFnvError: 读到手的字节数与要求不符。
    """
    if chunk <= 0:
        raise BlockFnvError("分段长度必须为正，得到 %d" % chunk)
    state = core.FNV_OFFSET_BASIS
    offset = 0
    while offset < length:
        size = min(chunk, length - offset)
        data = reader(base + offset, size)
        if data is None or len(data) != size:
            raise BlockFnvError("主机读 flash 0x%X+%d 拿到 %r 字节"
                                % (base + offset, size,
                                   None if data is None else len(data)))
        state = fnv1a32(data, state)
        offset += size
    return state


def official_fnv(block: int) -> int:
    """data/flash_layout.json 里官方 state0 的整块校验值。

    Args:
        block: 块下标 0..2。

    Returns:
        32 位校验值。

    Raises:
        BlockFnvError: 块下标越界或台账里没有这一项。
    """
    if block not in BLOCKS:
        raise BlockFnvError("块下标必须是 0..2，得到 %r" % (block,))
    try:
        return blockread.state_block_fnv(0, block)
    except Exception as exc:  # noqa: BLE001 -- 台账缺项按流程错误报
        raise BlockFnvError("取官方 state0 校验值失败：%s" % exc)


@dataclass
class ChunkResult:
    """一段（一次原生调用）的结果。"""

    src: int
    length: int
    dest: int
    fnv_in: int
    fnv: int
    done: int
    witness: Dict[str, Any] = field(default_factory=dict)
    native_value: Optional[int] = None
    verdict: str = VERDICT_NOT_EXECUTED
    pointer_before: int = -1
    pointer_after: int = -1
    restored: bool = False
    written_qwords: int = 0

    def ok(self) -> bool:
        """这一段是否 executed-ok。

        Returns:
            True 表示判读为 executed-ok。
        """
        return self.verdict == VERDICT_OK

    def as_dict(self) -> Dict[str, Any]:
        """结构化表示。

        Returns:
            可 JSON 序列化的字典。
        """
        return {
            "src": "0x%X" % self.src,
            "length": self.length,
            "dest": "0x%X" % self.dest,
            "fnv_in": "0x%08X" % (self.fnv_in & 0xFFFFFFFF),
            "fnv": "0x%08X" % (self.fnv & 0xFFFFFFFF),
            "done": self.done,
            "stage": self.witness.get("stage"),
            "lastret": self.witness.get("lastret"),
            "native_value": self.native_value,
            "verdict": self.verdict,
            "pointer_before": "0x%X" % self.pointer_before,
            "pointer_after": "0x%X" % self.pointer_after,
            "restored": self.restored,
            "written_qwords": self.written_qwords,
        }

    def line(self) -> str:
        """一行摘要。

        Returns:
            形如 "0x02CC0000+0x4000 fnv=0x… verdict"。
        """
        return ("0x%X+%d fnv=0x%08X %s"
                % (self.src, self.length, self.fnv & 0xFFFFFFFF, self.verdict))


@dataclass
class BlockResult:
    """一整块（多段链式调用）的结果。"""

    block: int
    base: int
    length: int
    chunk_bytes: int
    fnv: int = 0
    expect_fnv: Optional[int] = None
    expect_source: str = "none"
    verdict: str = VERDICT_NOT_EXECUTED
    chunks: List[ChunkResult] = field(default_factory=list)
    pointer_before: int = -1
    pointer_after: int = -1

    def ok(self) -> bool:
        """整块是否 executed-ok。

        Returns:
            True 表示判读为 executed-ok。
        """
        return self.verdict == VERDICT_OK

    def as_dict(self) -> Dict[str, Any]:
        """结构化表示。

        Returns:
            可 JSON 序列化的字典。
        """
        return {
            "block": self.block,
            "base": "0x%X" % self.base,
            "length": self.length,
            "chunk_bytes": self.chunk_bytes,
            "fnv": "0x%08X" % (self.fnv & 0xFFFFFFFF),
            "expect_fnv": None if self.expect_fnv is None
            else "0x%08X" % (self.expect_fnv & 0xFFFFFFFF),
            "expect_source": self.expect_source,
            "verdict": self.verdict,
            "chunks": [item.as_dict() for item in self.chunks],
            "pointer_before": "0x%X" % self.pointer_before,
            "pointer_after": "0x%X" % self.pointer_after,
        }

    def line(self) -> str:
        """一行摘要。

        Returns:
            形如 "块 0 @0x02CC0000 131072B fnv=0x… 期望 0x…(host) executed-ok"。
        """
        expect = "无期望值" if self.expect_fnv is None \
            else "期望 0x%08X(%s)" % (self.expect_fnv & 0xFFFFFFFF,
                                     self.expect_source)
        return ("块 %d @0x%X %dB fnv=0x%08X %s %s"
                % (self.block, self.base, self.length,
                   self.fnv & 0xFFFFFFFF, expect, self.verdict))


def _check_dest(dest: int, size: int, module: Any, plan_obj: tramp.TrampPlan) -> None:
    """拷贝目的地必须落在 RAM 窗口、8 字节对齐、且不压本流程自己的地盘。

    Args:
        dest: 目的地。
        size: 拷贝字节数。
        module: 机内模块。
        plan_obj: 蹦床计划。

    Raises:
        BlockFnvError: 目的地非法。
    """
    if dest % 8:
        raise BlockFnvError("拷贝目的地 0x%X 不是 8 字节对齐" % dest)
    if dest < core.RAM_WINDOW_LO or dest + size > core.RAM_WINDOW_HI:
        raise BlockFnvError("拷贝目的地 0x%X+%d 越出 RAM 窗口" % (dest, size))
    guarded = [
        (int(getattr(module, "STATE", core.RECORD_STATE_BASE)),
         PARAM_BLOCK_BYTES, "参数块"),
        (int(getattr(module, "WITNESS", core.HOOK_CHAIN.witness)),
         WITNESS_BYTES, "见证区"),
        (int(getattr(module, "PAGEBUF", 0)), int(getattr(module, "PAGE", 0x100)),
         "页缓冲"),
        (plan_obj.load, plan_obj.padded, "蹦床代码"),
        (core.HOOK_CHAIN.pointer, core.POINTER_SLOT_BYTES, "分派指针槽"),
    ]
    for start, span, why in guarded:
        if span <= 0:
            continue
        if dest < start + span and start < dest + size:
            raise BlockFnvError("拷贝目的地 0x%X+%d 压到%s（0x%X 起 %d 字节）"
                                % (dest, size, why, start, span))


def _read_pointer(runner: Any) -> int:
    """读分派指针槽；读不到时回 -1。

    Args:
        runner: dispatch.Dispatch。

    Returns:
        指针值或 -1。
    """
    try:
        return runner.read_pointer()
    except Exception:  # noqa: BLE001 -- 读不到就按未知处理
        return -1


def run_chunk(link: Any, plan_obj: tramp.TrampPlan, src: int, length: int,
              fnv: Optional[int] = None, dest: int = 0,
              expect_fnv: Optional[int] = None, module: Any = None,
              log: Optional[Callable[[str], None]] = None) -> ChunkResult:
    """跑一段：写参数块 → 改指针 → 原生调用 → 读见证区 → 还原指针 → 判读。

    Args:
        link: 链路或模拟相机。
        plan_obj: blockfnv.plan() 的结果。
        src: flash 源地址。
        length: 字节数，必须是 PAGE 的整数倍。
        fnv: FNV 进位状态；省略时用模块的 FNV_BASIS。
        dest: 拷贝目的地；0 = 只算 FNV。
        expect_fnv: 期望的 FNV 终值；None 表示不判。
        module: 机内模块；省略时自动取。
        log: 可选的日志回调。

    Returns:
        ChunkResult。

    Raises:
        BlockFnvError: 长度非法、指针没还原、或流程中途出错（出错时指针已还原）。
    """
    module = module if module is not None else load_module()
    page = int(getattr(module, "PAGE", 0x100))
    if length <= 0 or length % page:
        raise BlockFnvError("length 必须是 PAGE=0x%X 的正整数倍，得到 %d"
                            % (page, length))
    if dest:
        _check_dest(dest, length, module, plan_obj)
    state = int(getattr(module, "FNV_BASIS", core.FNV_OFFSET_BASIS)) \
        if fnv is None else (int(fnv) & 0xFFFFFFFF)

    def emit(line: str) -> None:
        if log is not None:
            log(line)

    runner = dispatch.Dispatch(link, log=emit)
    pointer_before = _read_pointer(runner)
    error: Optional[BaseException] = None
    witness: Dict[str, Any] = {}
    params: Dict[str, int] = {}
    native_value: Optional[int] = None
    written = 0
    restored = False
    try:
        tramp._register_trampoline(link, plan_obj.load, plan_obj.padded)
        register_flash_hook(link, module)
        written = tramp.write_tramp(link, plan_obj, log=emit)
        inmcu.InMcuRunner(link).publish_block(
            param_block(src, length, state, dest),
            address=int(getattr(module, "STATE", core.RECORD_STATE_BASE)),
            clear=True, witness_bytes=WITNESS_BYTES)
        runner.point(plan_obj.load)
        native_value = runner.native().value
        witness = read_witness(link, module)
        params = read_param(link, module)
    except BaseException as exc:  # noqa: BLE001 -- 先还原指针再往上抛
        error = exc
    finally:
        try:
            runner.restore()
            restored = True
        except Exception as exc:  # noqa: BLE001 -- 还原失败要报，但不吞掉原异常
            emit("指针还原失败：%s" % exc)
    pointer_after = _read_pointer(runner)
    if pointer_after != core.POINTER_STOCK_WORD:
        raise BlockFnvError("分派指针未还原：读到 0x%X，应为 0x%X"
                            % (pointer_after, core.POINTER_STOCK_WORD))
    if error is not None:
        raise error

    observed = int(params.get("fnv", state)) & 0xFFFFFFFF
    verdict = judge(witness, native_value=native_value,
                    observed_fnv=observed if expect_fnv is not None else None,
                    expect_fnv=expect_fnv, module=module)
    return ChunkResult(
        src=src, length=length, dest=dest, fnv_in=state, fnv=observed,
        done=int(params.get("done", 0)), witness=witness,
        native_value=native_value, verdict=verdict,
        pointer_before=pointer_before, pointer_after=pointer_after,
        restored=restored, written_qwords=written)


def run_block(link: Any, block: int, plan_obj: Optional[tramp.TrampPlan] = None,
              module: Any = None, load: Optional[int] = None,
              expect_fnv: Optional[int] = None,
              chunk: int = CHUNK_BYTES, dest: int = 0,
              log: Optional[Callable[[str], None]] = None,
              host: bool = True) -> BlockResult:
    """跑一整块：按 chunk 链式调用，最后一段的终值就是整块校验值。

    Args:
        link: 链路或模拟相机。
        block: 块下标 0..2。
        plan_obj: 蹦床计划；省略时现做一个。
        module: 机内模块；省略时自动取。
        load: 省略 plan_obj 时用的装载地址。
        expect_fnv: 期望的整块校验值；None 时若链路底下有 read_block 就用主机
            侧算出来的值（expect_source="host"），否则不判（"none"）。
        chunk: 每段长度，必须是 PAGE 的整数倍。
        dest: 拷贝目的地；0 = 只算 FNV（整块校验的常规用法）。
        log: 可选的日志回调。
        host: 是否允许用主机侧读 flash 来算期望值。

    Returns:
        BlockResult。

    Raises:
        BlockFnvError: 块下标 / 分段非法，或某一段流程出错。
    """
    module = module if module is not None else load_module()
    if block not in BLOCKS:
        raise BlockFnvError("块下标必须是 0..2，得到 %r" % (block,))
    page = int(getattr(module, "PAGE", 0x100))
    if chunk <= 0 or chunk % page:
        raise BlockFnvError("分段长度必须是 PAGE=0x%X 的正整数倍，得到 %d"
                            % (page, chunk))
    plan_obj = plan_obj if plan_obj is not None else plan(module, load=load)
    base = int(core.PERSISTENT_BLOCKS[block])
    size = int(core.PERSISTENT_BLOCK_SIZE)

    source = "none"
    if expect_fnv is not None:
        source = "caller"
    elif host:
        reader = flash_reader(link)
        if reader is not None:
            expect_fnv = host_fnv(reader, base, size, chunk)
            source = "host"

    runner = dispatch.Dispatch(link)
    pointer_before = _read_pointer(runner)
    chunks: List[ChunkResult] = []
    state = int(getattr(module, "FNV_BASIS", core.FNV_OFFSET_BASIS))
    offset = 0
    while offset < size:
        length = min(chunk, size - offset)
        result = run_chunk(link, plan_obj, base + offset, length, fnv=state,
                           dest=(dest + offset) if dest else 0,
                           module=module, log=log)
        chunks.append(result)
        state = result.fnv
        offset += length
    pointer_after = _read_pointer(runner)

    verdict = aggregate([item.verdict for item in chunks])
    if verdict == VERDICT_OK and expect_fnv is not None and \
            (state & 0xFFFFFFFF) != (int(expect_fnv) & 0xFFFFFFFF):
        verdict = VERDICT_WRONG
    return BlockResult(block=block, base=base, length=size, chunk_bytes=chunk,
                       fnv=state, expect_fnv=expect_fnv, expect_source=source,
                       verdict=verdict, chunks=chunks,
                       pointer_before=pointer_before,
                       pointer_after=pointer_after)


def run_blocks(link: Any, blocks: Sequence[int] = BLOCKS,
               plan_obj: Optional[tramp.TrampPlan] = None,
               module: Any = None, load: Optional[int] = None,
               expect: Optional[Dict[int, int]] = None,
               chunk: int = CHUNK_BYTES, dest: int = 0,
               log: Optional[Callable[[str], None]] = None,
               host: bool = True) -> List[BlockResult]:
    """依次跑多块。

    Args:
        link: 链路或模拟相机。
        blocks: 块下标序列。
        plan_obj: 蹦床计划；省略时现做一个。
        module: 机内模块；省略时自动取。
        load: 省略 plan_obj 时用的装载地址。
        expect: {块下标: 期望校验值}；缺项时按 run_block 的规则处理。
        chunk: 每段长度。
        dest: 拷贝目的地；0 = 只算 FNV。
        log: 可选的日志回调。
        host: 是否允许用主机侧读 flash 来算期望值。

    Returns:
        每块一个 BlockResult。
    """
    module = module if module is not None else load_module()
    plan_obj = plan_obj if plan_obj is not None else plan(module, load=load)
    wanted = dict(expect or {})
    out: List[BlockResult] = []
    for block in blocks:
        out.append(run_block(link, block, plan_obj=plan_obj, module=module,
                             expect_fnv=wanted.get(block), chunk=chunk,
                             dest=dest, log=log, host=host))
    return out
