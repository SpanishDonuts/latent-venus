# -*- coding: utf-8 -*-
"""flash.py —— 持久化布局、扇区解析与 16 字记录编解码（纯离线）。

这一层不做任何 I/O：把「哪一块、哪一个扇区、哪些字节、期望什么 FNV」全部
算清楚，交给 executor 去落地。离线可验是项目铁律，因此本模块的函数必须能在
没有相机的环境里跑出确定结果。

证据来源：docs/44_flash持久化ABI与扇区表.md 与 data/flash_layout.json。
"""
from __future__ import annotations

import os
import struct
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

from . import core

__all__ = [
    "SectorImage",
    "BlockPlan",
    "StepPlan",
    "LayoutError",
    "block_bytes",
    "read_blob",
    "blob_dir",
    "blob_path",
    "mirror_of",
    "blob_pins",
    "changed_pin",
    "layout_offset",
    "sector_image",
    "step_plan",
    "install_plan",
    "chain_plans",
    "verify_chain",
    "removal_plan",
    "fnv_of_sector",
    "fnv_triplet",
    "known_states",
    "state_meaning",
    "identify_state",
    "expected_triplet",
    "state_pins",
    "block_record_words",
    "encode_block_record",
    "decode_block_record",
    "record_words",
    "encode_record",
    "decode_record",
    "records_match",
]


class LayoutError(core.PatchError):
    """布局层错误：扇区、偏移或记录结构不成立。"""


@dataclass(frozen=True)
class SectorImage:
    """一个即将写入扇区的 512 字节镜像。

    Attributes:
        sector: 目标扇区。
        data: 恰好 512 字节的新内容。
        source: 来源描述（blob 名 + 偏移），用于报告。
    """

    sector: core.FlashSector
    data: bytes
    source: str

    @property
    def address(self) -> int:
        """目标绝对地址。"""
        return self.sector.address

    def fnv(self) -> int:
        """镜像的 FNV-1a32。"""
        return core.fnv1a32(self.data)

    def as_dict(self) -> Dict[str, object]:
        """转成可序列化字典。"""
        return {
            "sector": self.sector.as_dict(),
            "address": self.address,
            "fnv": self.fnv(),
            "source": self.source,
        }


@dataclass(frozen=True)
class StepPlan:
    """单个步骤的落地计划。

    Attributes:
        step: 步骤定义。
        image: 要写入的扇区镜像。
        record: 写侧记录的预期内容（16 字）。
    """

    step: core.FlashStep
    image: SectorImage
    record: Tuple[int, ...]

    def as_dict(self) -> Dict[str, object]:
        """转成可序列化字典。"""
        return {
            "step": self.step.as_dict(),
            "image": self.image.as_dict(),
            "record": list(self.record),
        }


@dataclass(frozen=True)
class BlockPlan:
    """单个块的验收计划。

    Attributes:
        index: 块号。
        base: 块基址。
        fnv: 该块在目标状态的期望 FNV。
        sectors: 这一块里会被改动的扇区号。
    """

    index: int
    base: int
    fnv: int
    sectors: Tuple[int, ...]

    def as_dict(self) -> Dict[str, object]:
        """转成可序列化字典。"""
        return {
            "index": self.index,
            "base": self.base,
            "fnv": self.fnv,
            "sectors": list(self.sectors),
        }


def blob_dir() -> str:
    """返回持久化 blob 目录。

    Returns:
        res/blobs 的绝对路径。
    """
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(root, "res", "blobs")


def blob_path(name: str) -> str:
    """拼出某个 blob 的绝对路径。

    Args:
        name: blob 文件名。

    Returns:
        绝对路径。
    """
    return os.path.join(blob_dir(), name)


def read_blob(name: str) -> bytes:
    """读取一个 blob。

    Args:
        name: blob 文件名。

    Returns:
        blob 的内容。

    Raises:
        LayoutError: 文件不存在。
    """
    path = blob_path(name)
    if not os.path.isfile(path):
        raise LayoutError("blob 不存在：%s" % path)
    with open(path, "rb") as handle:
        return handle.read()


def block_bytes(index: int) -> int:
    """返回块容量。

    Args:
        index: 块号（未使用，保留签名以便将来分块差异化）。

    Returns:
        块容量（字节）。
    """
    return core.PERSISTENT_BLOCK_SIZE


def layout_offset(step: core.FlashStep, key: str) -> int:
    """取某步骤在布局族里的表偏移。

    Args:
        step: 步骤定义。
        key: before / mirror / after / sector 之一。

    Returns:
        源 blob 内的字节偏移。

    Raises:
        LayoutError: 族名或键名非法。
    """
    family = core.LAYOUT_FAMILIES.get(step.layout)
    if family is None:
        raise LayoutError("未知布局族：%s" % step.layout)
    if key not in family:
        raise LayoutError("未知布局键：%s" % key)
    return family[key]


def mirror_of(step: core.FlashStep, blob: Optional[bytes] = None) -> bytes:
    """从 blob 里取该步骤的 512 字节镜像。

    Args:
        step: 步骤定义。
        blob: 可选，已读入的 blob 内容。

    Returns:
        512 字节镜像。
    """
    data = read_blob(blob_name(step))
    if blob is not None:
        data = blob
    offset = layout_offset(step, "mirror")
    image = data[offset:offset + core.FLASH_SECTOR_BYTES]
    if len(image) != core.FLASH_SECTOR_BYTES:
        raise LayoutError(
            "blob %s 在 +%d 处不足 512 字节（实际 %d）"
            % (step_blob_name(step), offset, len(image))
        )
    return image


def _blob_meta() -> Dict[str, Dict[str, object]]:
    """读取取证得到的每个 blob 的 before/after pin 快照。

    Returns:
        blob 文件名 -> {"kind","number","before","after","target","stepID"}。

    Raises:
        LayoutError: 数据文件缺段。
    """
    import json

    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    path = os.path.join(root, "data", "flash_layout.json")
    with open(path, "r", encoding="utf-8") as handle:
        payload = json.load(handle)
    rows = payload.get("blobs") or []
    if not rows:
        raise LayoutError("flash_layout.json 缺少 blobs 段")
    table: Dict[str, Dict[str, object]] = {}
    for row in rows:
        table[row["file"]] = row
    return table


def blob_pins(step: core.FlashStep) -> Tuple[Tuple[int, ...], Tuple[int, ...]]:
    """取该步骤 blob 里写死的 before / after 两组 pin。

    这是第三重证据：before/after 来自 blob 自身的 adr 表，与 survey 的
    states[i].pins、profile 的 steps[i].before/after 三者互为校验。

    Args:
        step: 步骤定义。

    Returns:
        (before, after)，各七个 32 位字。

    Raises:
        LayoutError: blob 不在取证表里。
    """
    name = blob_name(step)
    row = _blob_meta().get(name)
    if row is None:
        raise LayoutError("取证表里没有 blob：%s" % name)
    before = tuple(int(x) & 0xFFFFFFFF for x in row["before"])
    after = tuple(int(x) & 0xFFFFFFFF for x in row["after"])
    if len(before) != 7 or len(after) != 7:
        raise LayoutError("%s 的 pin 长度不是 7" % name)
    return before, after


def changed_pin(step: core.FlashStep) -> int:
    """返回该步骤改变的 pin 下标（0..6）。

    Args:
        step: 步骤定义。

    Returns:
        变化的下标。

    Raises:
        LayoutError: before/after 差异不是恰好一处。
    """
    before, after = blob_pins(step)
    diff = [i for i in range(7) if before[i] != after[i]]
    if len(diff) != 1:
        raise LayoutError("%s 的 pin 差异不是恰好一处：%s" % (blob_name(step), diff))
    return diff[0]


def blob_name(step: core.FlashStep) -> str:
    """推导步骤对应的 blob 文件名。

    Args:
        step: 步骤定义。

    Returns:
        文件名，形如 fw21-persistent-install-1.bin。
    """
    prefix = {
        "install": "install",
        "update": "update",
        "revert": "revert",
        "restore": "restore",
    }.get(step.kind)
    if prefix is None:
        raise LayoutError("未知步骤种类：%s" % step.kind)
    return "fw21-persistent-%s-%d.bin" % (prefix, step.number)


# 一致性：blob_name 与 step_blob_name 必须同一个实现，避免两处漂移
step_blob_name = blob_name


def sector_image(step: core.FlashStep, blob: Optional[bytes] = None) -> SectorImage:
    """构造某步骤的扇区镜像。

    Args:
        step: 步骤定义。
        blob: 可选，已读入的 blob 内容。

    Returns:
        扇区镜像。
    """
    data = mirror_of(step, blob)
    source = "%s+%d" % (blob_name(step), layout_offset(step, "mirror"))
    return SectorImage(sector=step.sector, data=data, source=source)


def record_words(step: core.FlashStep, pins: Optional[Sequence[int]] = None) -> Tuple[int, ...]:
    """构造写侧 16 字记录的期望内容。

    写侧约定（取证结论）：[0]=S9NW、[1]=stepID、[2]=2（写入中）、[4..10]=after[0..6]
    pins、[11]=写 API 返回码（离线阶段记 0）、[13]=S9NE，[12]/[14]/[15] 恒 0。

    Args:
        step: 步骤定义。
        pins: 可选，指定 after pin；省略时从 blob 的 adr 表取（唯一真源）。

    Returns:
        16 个 32 位字。

    Raises:
        LayoutError: pin 数量不对。
    """
    if pins is None:
        _, pins = blob_pins(step)
    if len(pins) != 7:
        raise LayoutError("pins 必须 7 个，实际 %d" % len(pins))
    words = [0] * core.RECORD_WORDS
    words[0] = core.RECORD_MAGIC_WRITE
    words[1] = step.step_id
    words[2] = 2
    for index, pin in enumerate(pins):
        words[4 + index] = int(pin) & 0xFFFFFFFF
    words[11] = 0
    words[13] = core.RECORD_MAGIC_END
    return tuple(words)


def encode_record(words: Sequence[int]) -> bytes:
    """把 16 字记录编码成 64 字节小端。

    Args:
        words: 16 个 32 位字。

    Returns:
        64 字节。

    Raises:
        LayoutError: 长度不对。
    """
    if len(words) != core.RECORD_WORDS:
        raise LayoutError("记录必须 16 字，实际 %d" % len(words))
    return struct.pack("<16I", *[int(w) & 0xFFFFFFFF for w in words])


def decode_record(data: bytes) -> Tuple[int, ...]:
    """把 64 字节解成 16 字。

    Args:
        data: 至少 64 字节。

    Returns:
        16 个 32 位字。

    Raises:
        LayoutError: 长度不足。
    """
    if len(data) < core.RECORD_WORDS * 4:
        raise LayoutError("记录长度不足：%d" % len(data))
    return struct.unpack("<16I", data[: core.RECORD_WORDS * 4])


def records_match(actual: Sequence[int], expected: Sequence[int], fields=None) -> List[str]:
    """比较两份记录，返回不一致的字段说明。

    Args:
        actual: 读回的记录。
        expected: 期望的记录。
        fields: 可选，只比较这些下标；默认比较全部。

    Returns:
        不一致项列表，空表示一致。
    """
    problems: List[str] = []
    indices = range(core.RECORD_WORDS) if fields is None else fields
    for index in indices:
        if index >= len(actual) or index >= len(expected):
            problems.append("下标 %d 超界" % index)
            continue
        if int(actual[index]) & 0xFFFFFFFF != int(expected[index]) & 0xFFFFFFFF:
            problems.append(
                "record[%d] 实际 0x%08X 期望 0x%08X"
                % (index, int(actual[index]) & 0xFFFFFFFF, int(expected[index]) & 0xFFFFFFFF)
            )
    return problems


def block_record_words(index: int, fnv: int) -> Tuple[int, ...]:
    """构造块记录的六个字。

    Args:
        index: 块号 0..2。
        fnv: 该块的 FNV。

    Returns:
        六个 32 位字。
    """
    if not 0 <= index < len(core.PERSISTENT_BLOCKS):
        raise LayoutError("块号越界：%d" % index)
    return (
        core.BLOCK_RECORD_MAGIC,
        index,
        core.PERSISTENT_BLOCK_SIZE,
        int(fnv) & 0xFFFFFFFF,
        0,
        core.BLOCK_RECORD_TAIL,
    )


def encode_block_record(index: int, fnv: int) -> bytes:
    """把块记录编码成 24 字节。

    Args:
        index: 块号。
        fnv: 该块 FNV。

    Returns:
        24 字节小端。
    """
    return struct.pack("<6I", *block_record_words(index, fnv))


def decode_block_record(data: bytes) -> Tuple[int, ...]:
    """解析块记录。

    Args:
        data: 至少 24 字节。

    Returns:
        六个 32 位字。

    Raises:
        LayoutError: 长度不足。
    """
    if len(data) < 24:
        raise LayoutError("块记录长度不足：%d" % len(data))
    return struct.unpack("<6I", data[:24])


def fnv_of_sector(data: bytes) -> int:
    """计算扇区内容的 FNV-1a32。

    Args:
        data: 扇区内容。

    Returns:
        32 位 FNV。
    """
    return core.fnv1a32(data)


def fnv_triplet(payloads: Sequence[bytes]) -> Tuple[int, int, int]:
    """按块计算三块 FNV。

    Args:
        payloads: 三块各 128 KiB 的内容，顺序为块 0..2。

    Returns:
        三块 FNV 三元组。

    Raises:
        LayoutError: 块数或块大小不符。
    """
    if len(payloads) != len(core.PERSISTENT_BLOCKS):
        raise LayoutError("需要 %d 块，实际 %d" % (len(core.PERSISTENT_BLOCKS), len(payloads)))
    result = []
    for index, payload in enumerate(payloads):
        if len(payload) != core.PERSISTENT_BLOCK_SIZE:
            raise LayoutError("块 %d 大小 %d 不符" % (index, len(payload)))
        result.append(core.fnv1a32(payload))
    return (result[0], result[1], result[2])


def _survey() -> Dict[int, Dict[str, object]]:
    """读取取证得到的 survey 状态表。

    Returns:
        状态号 -> {"fnv": 三元组, "pins": 七元组, "meaning": 说明}。

    Raises:
        LayoutError: 数据文件缺段或为空。
    """
    import json

    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    path = os.path.join(root, "data", "flash_layout.json")
    with open(path, "r", encoding="utf-8") as handle:
        payload = json.load(handle)
    rows = (payload.get("survey") or {}).get("state_table") or []
    if not rows:
        raise LayoutError("flash_layout.json 缺少 survey.state_table")
    table: Dict[int, Dict[str, object]] = {}
    for row in rows:
        state = int(row["state"])
        fnv = tuple(int(text, 16) for text in row["fnv"])
        pins = tuple(int(text, 16) for text in row["pins"])
        if len(fnv) != 3 or len(pins) != 7:
            raise LayoutError("状态 %d 的三元组或 pins 长度不对" % state)
        table[state] = {"fnv": fnv, "pins": pins, "meaning": row.get("meaning", "")}
    return table


def known_states() -> Tuple[int, ...]:
    """返回 survey 覆盖的全部状态号。

    Returns:
        升序状态号元组。
    """
    return tuple(sorted(_survey()))


def state_meaning(state: int) -> str:
    """返回某状态的说明文字。

    Args:
        state: 状态号。

    Returns:
        说明；未知状态号返回空串。
    """
    row = _survey().get(int(state))
    return "" if row is None else str(row.get("meaning", ""))


def expected_triplet(state: int) -> Tuple[int, int, int]:
    """取某个状态的三块 FNV 期望值。

    Args:
        state: 状态号 0..8。

    Returns:
        三块 FNV 三元组。

    Raises:
        LayoutError: 状态号不在 survey 里。
    """
    row = _survey().get(int(state))
    if row is None:
        raise LayoutError("survey 里没有状态 %d" % state)
    return row["fnv"]


def state_pins(state: int) -> Tuple[int, ...]:
    """取某个状态的七个 pin。

    Args:
        state: 状态号 0..8。

    Returns:
        七个 pin。

    Raises:
        LayoutError: 状态号不在 survey 里。
    """
    row = _survey().get(int(state))
    if row is None:
        raise LayoutError("survey 里没有状态 %d 的 pins" % state)
    return row["pins"]


def identify_state(triplet: Sequence[int]) -> int:
    """由三块 FNV 反查状态号。

    Args:
        triplet: 三块 FNV。

    Returns:
        状态号；不匹配任何状态返回 -1。
    """
    target = tuple(int(x) & 0xFFFFFFFF for x in triplet)
    for state, row in sorted(_survey().items()):
        if row["fnv"] == target:
            return state
    return -1


def step_plan(step: core.FlashStep, pins: Sequence[int]) -> StepPlan:
    """把一个步骤变成可执行计划。

    Args:
        step: 步骤定义。
        pins: 该步骤完成后的 pin。

    Returns:
        步骤计划。
    """
    return StepPlan(step=step, image=sector_image(step), record=record_words(step, pins))


def install_plan() -> List[StepPlan]:
    """七步安装计划（install-1..7）。

    Returns:
        七个步骤计划，按执行顺序。
    """
    return _series("install")


def removal_plan() -> List[StepPlan]:
    """七步回退计划（restore-1..7）。

    Returns:
        七个步骤计划，按执行顺序。
    """
    return _series("restore")


def _series(kind: str) -> List[StepPlan]:
    """取某类步骤并配好用 after pin 的记录。

    install-N 完成后状态为 N；restore-N 完成后状态为 8-N（回退是安装的逆序）。
    记录里的 pin 一律取 blob 自身 adr 表里的 after，而不是 survey 状态行——
    因为 survey 只保证状态号与三块 FNV 的对应，pin 的权威来源是 blob。

    Args:
        kind: install 或 restore。

    Returns:
        步骤计划列表。
    """
    plans: List[StepPlan] = []
    steps = [step for step in core.FLASH_STEPS if step.kind == kind]
    steps.sort(key=lambda step: step.number)
    for step in steps:
        _, after = blob_pins(step)
        plans.append(step_plan(step, after))
    return plans


def chain_plans() -> List[StepPlan]:
    """完整安装链：install-1..7 + update-1。

    Returns:
        八个步骤计划；update-1 的 after pin 与 install-2 的扇区相关，
    因此它只改扇区 3 的内容，不改 pin 表的其余位置。
    """
    plans = install_plan()
    update = [step for step in core.FLASH_STEPS if step.kind == "update"]
    update.sort(key=lambda step: step.number)
    for step in update:
        _, after = blob_pins(step)
        plans.append(step_plan(step, after))
    return plans


def sector_for_source(offset: int) -> Any:
    """按镜像内偏移找到它对应的扇区与步骤。

    install 链的九张镜像里，装好后整扇区的字节与镜像里那 128 字节一致，
    所以「从镜像里切出 128 字节推到卡上」这件事可以逐步骤反查。

    Args:
        offset: 镜像内偏移（0 起的整数）。

    Returns:
        (StepPlan, offset_in_sector)；找不到就 (None, None)。
    """
    for plan in chain_plans():
        if plan.step.src_offset <= offset < plan.step.src_offset + plan.step.bytes:
            return plan, offset - plan.step.src_offset
    return None, None


def sector_bytes(plan: Any) -> bytes:
    """取某个安装步骤对应的 512 字节扇区内容。

    镜像是「安装之后」的一页快照，长度正好 512，布局族的偏移是**页内**偏移：

    - after（A 608 / B 1124 / C 600）是页内 ofs+48 处的目标字节；
    - sector（A 580 / B 1096 / C 572）是页首那 128 字节的描述块；
    - mirror（A 640 / B 584 / C 632）是上面 128 字节的副本，用来交叉校验。

    所以「整页」＝镜像本身；镜像够不着的部分（B 族 sector 1096 > 512）只能靠
    sector 字段那 128 字节就地铺在第 0..127，其余位置保持空白。

    Args:
        plan: StepPlan。

    Returns:
        512 字节。
    """
    blob = plan.image.data
    out = bytearray(b"\xff" * core.FLASH_SECTOR_BYTES)
    out[:len(blob)] = blob[:core.FLASH_SECTOR_BYTES]
    return bytes(out)


def sector_head(plan: Any) -> bytes:
    """取该步骤目标扇区头那 128 字节（B 族只存在于 sector 字段里）。

    Args:
        plan: StepPlan。

    Returns:
        128 字节，或空字节（镜像里没有这一段）。
    """
    family = core.LAYOUT_FAMILIES[plan.step.layout]
    blob = plan.image.data
    sector_off = family["sector"]
    if sector_off + 128 <= len(blob):
        return blob[sector_off:sector_off + 128]
    return b""

def verify_chain(payloads: Sequence[bytes]) -> Dict[str, object]:
    """把三块内容与安装链终态比对。

    Args:
        payloads: 三块各 128 KiB 内容（顺序 0..2）。

    Returns:
        {"triplet": 实际 FNV, "state": 反查状态号, "expected": 该状态期望 FNV,
         "match": bool, "meaning": 状态说明}。
    """
    triplet = fnv_triplet(payloads)
    state = identify_state(triplet)
    if state < 0:
        return {
            "triplet": triplet,
            "state": -1,
            "expected": None,
            "match": False,
            "meaning": "三块 FNV 不匹配任何已知状态",
        }
    expected = expected_triplet(state)
    return {
        "triplet": triplet,
        "state": state,
        "expected": expected,
        "match": triplet == expected,
        "meaning": state_meaning(state),
    }
