# -*- coding: utf-8 -*-
"""installflow —— 八步 install / 七步 uninstall 的主机侧编排。

本模块**只做主机侧编排**，不碰串口、不碰真机、不碰相机 flash、不碰 SD 卡：
它把「原厂每一步的镜像 → (扇区地址, 源缓冲, 长度) → OP_WRITE → 写后读回逐字节
比对 → 需要时用整块 FNV 复核 state 表」这条链路固化成可离线验证的计划，并提供
apply 模式在拿到 link 对象时按计划执行。

协议来源（全部是已钉死的事实，本模块不重新验证）：

* 写 API core.FLASH_WRITE_API：x0 = 源缓冲 / w1 = 目标地址 / w2 = 长度，
  长度恒为 0x200（一次整页，从不部分写），成功返回 0，内部自带擦除。
* 读 API core.FLASH_READ_API：x0 = 源 / x1 = 目标 / w2 = 长度，成功返回 0。
* 机内模块 kit/s9mod/arm/persist/codex_persist.py（S9PERS）支持
  OP_WRITE / OP_READ / OP_PROBE / OP_BLOCK_READ；七条扇区白名单用 movz/movk
  内联在模块里。请求块 24 字节小端放在 codex_persist.REQUEST：
  <IIIIQ> = op / 扇区地址 / 长度 / 段内偏移 / 64 位指针（写=源缓冲，
  读=目标缓冲）。回执 16 字节在 codex_persist.WITNESS：
  op / 返回码 / 字节数 / 扇区地址。

两种模式：

* plan：只计算与打印，**零副作用**——不建 link、不发请求、不写任何文件。
* apply：需要调用方传入一个带 dq_bytes / eq_bytes 的 link；每一步按
  「取镜像 → 算 (扇区地址, 源缓冲, 长度) → 发 OP_WRITE → 写后读回逐字节
  比对 → 需要时复核整块 FNV」执行，**任一步失败立刻停**，并给出「退到哪一步
  uninstall」的恢复路径。

退出码沿用 blockflow / blockfnv 的三态：执行且正确 0 / 执行了但不对 3 /
没执行 1。
"""

from __future__ import annotations

import hashlib
import json
import os
import struct
import sys
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from . import blockflow, core, flash, inmcu
from .arm.persist import codex_persist

__all__ = [
    "InstallFlowError",
    "WritePage",
    "StepEntry",
    "PageResult",
    "StepResult",
    "InstallFlow",
    "CHAIN_INSTALL",
    "CHAIN_UNINSTALL",
    "EXIT_OK",
    "EXIT_MISMATCH",
    "EXIT_INCOMPLETE",
    "install_plan",
    "uninstall_plan",
    "plan_report",
    "format_plan",
    "print_plan",
    "recovery_path",
    "recovery_plan",
    "assert_write_legal",
    "assert_request_length",
    "split_pages",
    "write_request_bytes",
    "read_request_bytes",
    "probe_request_bytes",
    "parse_request",
    "parse_receipt",
    "blockflow_verifier",
    "blockfnv_verifier",
    "apply_install",
    "apply_uninstall",
    "main",
]

# --------------------------------------------------------------------------
# 常量
# --------------------------------------------------------------------------

CHAIN_INSTALL = "install"
"""八步 install 链。"""

CHAIN_UNINSTALL = "uninstall"
"""七步 uninstall 链。"""

REQUEST_ADDR = codex_persist.REQUEST
"""请求块地址（24 字节）。"""

WITNESS_ADDR = codex_persist.WITNESS
"""回执地址（16 字节）。"""

REQUEST_BYTES = 24
"""请求块字节数（<IIIIQ）。"""

RECEIPT_BYTES = blockflow.RECEIPT_BYTES
"""回执字节数。"""

READ_CHUNK = blockflow.READ_CHUNK
"""主机侧读写 RAM 的分块字节数。"""

OP_WRITE = codex_persist.OP_WRITE
OP_READ = codex_persist.OP_READ
OP_PROBE = codex_persist.OP_PROBE
OP_BLOCK_READ = codex_persist.OP_BLOCK_READ

ST_OK = codex_persist.ST_OK
ST_FAIL = codex_persist.ST_FAIL

WRITE_PAGE = core.FLASH_SECTOR_BYTES
"""一次 OP_WRITE 的长度：恒 0x200（一个整扇区页）。"""

MAX_PAGES_PER_STEP = 8
"""单步最多连续多少页（每页一次 OP_WRITE）。"""

STAGE_SRC = 0x11F600000
"""主机侧把待写镜像摆进 RAM 的基址。

真机实测（2026-12-13，FW 0210）：0x11F600000..0x11F602000 是固件自己的数据，
0x11F600000..0x11F600200 密集非零，**不能**当暂存区用（`dest_hazard` 只按
4 KB 小窗口查禁区，拦不住它）。这个默认值只为兼容离线计划 / 测试而保留；
任何 apply 都必须显式传入实测全零的 stage_src / stage_back（见 KNOWN_BUSY_RANGES）。
"""

STAGE_BACK = STAGE_SRC + MAX_PAGES_PER_STEP * WRITE_PAGE
"""写后读回的暂存地址（与源窗口不重叠）。"""

KNOWN_BUSY_RANGES: Tuple[Tuple[int, int, str], ...] = (
    (0x11F600000, 0x11F602000,
     "固件数据区（真机实测 0x11F600000..0x11F600200 密集非零）"),
)
"""已知不可当暂存区的 RAM 区间，元素为 (lo, hi, 原因)，区间是 [lo, hi)。"""

EXIT_OK = 0
EXIT_MISMATCH = 3
EXIT_INCOMPLETE = 1

INSTALL_SEQUENCE: Tuple[Tuple[str, int], ...] = (
    ("install", 1), ("install", 2), ("install", 3), ("install", 4),
    ("install", 5), ("install", 6), ("install", 7), ("update", 1),
)
"""八步 install：install-1..7 + update-1，状态 0→1..7→8。"""

RESTORE_NUMBERS: Tuple[int, ...] = (1, 2, 3, 4, 5, 6, 7)
"""七步 uninstall：restore-1..7，状态 7→6..1→0。"""

MAX_STATE = 8
"""状态表上界（survey.state_table 共九行，0..8）。"""


class InstallFlowError(core.PatchError):
    """编排层错误（计划不合法、协议不合法、后端不支持）。"""


# --------------------------------------------------------------------------
# data/flash_layout.json 读取（只读）
# --------------------------------------------------------------------------

def repo_root() -> str:
    """仓库根目录。

    Returns:
        绝对路径。
    """
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@lru_cache(maxsize=1)
def layout_document() -> Dict[str, Any]:
    """读 data/flash_layout.json。

    Returns:
        解析后的字典。

    Raises:
        InstallFlowError: 文件缺失或不是 JSON 对象。
    """
    path = os.path.join(repo_root(), "data", "flash_layout.json")
    if not os.path.isfile(path):
        raise InstallFlowError("缺少 %s" % path)
    with open(path, "r", encoding="utf-8") as handle:
        document = json.load(handle)
    if not isinstance(document, dict):
        raise InstallFlowError("%s 顶层不是对象" % path)
    return document


@lru_cache(maxsize=1)
def layout_rows() -> Dict[str, Dict[str, Any]]:
    """blobs[] 按文件名建索引。

    Returns:
        文件名 -> 行。
    """
    rows: Dict[str, Dict[str, Any]] = {}
    for row in layout_document().get("blobs", []):
        name = row.get("file")
        if isinstance(name, str):
            rows[name] = row
    return rows


@lru_cache(maxsize=1)
def sector_list() -> Tuple[int, ...]:
    """七条扇区地址（survey.sector_list）。

    Returns:
        七个地址，升序。
    """
    return tuple(int(value) for value in layout_document().get("sector_list", []))


@lru_cache(maxsize=None)
def _step_index() -> Dict[Tuple[str, int], core.FlashStep]:
    """(kind, number) -> FlashStep。"""
    return {(step.kind, step.number): step for step in core.FLASH_STEPS}


@lru_cache(maxsize=None)
def reverse_numbers() -> Dict[int, int]:
    """扇区序号 -> 负责把它写回原厂镜像的 restore 步号。

    Returns:
        {sector_index: restore number}，一一对应。

    Raises:
        InstallFlowError: 两个 restore 步抢同一个扇区。
    """
    mapping: Dict[int, int] = {}
    for step in core.FLASH_STEPS:
        if step.kind == "restore":
            if step.sector_index in mapping:
                raise InstallFlowError(
                    "扇区序号 %d 被两个 restore 步覆盖" % step.sector_index)
            mapping[step.sector_index] = step.number
    return mapping


def _find_step(kind: str, number: int) -> core.FlashStep:
    """取一个步骤定义。

    Args:
        kind: install / update / revert / restore。
        number: 同类序号。

    Returns:
        FlashStep。

    Raises:
        InstallFlowError: 没有这一步。
    """
    try:
        return _step_index()[(kind, int(number))]
    except KeyError:
        raise InstallFlowError("没有步骤 %s-%d" % (kind, number)) from None


# --------------------------------------------------------------------------
# 写入合法性
# --------------------------------------------------------------------------

def assert_write_legal(target: int, length: int) -> None:
    """判断一次「写」的 (目标, 长度) 是否合法。

    合法条件：目标 512 对齐、目标在七条扇区白名单内、长度为 0x200 的正整数倍、
    且拆成 0x200 页之后**每一页**的地址都仍在白名单内。

    Args:
        target: 目标地址。
        length: 写入字节数。

    Raises:
        InstallFlowError: 任一条不满足。
    """
    target = int(target)
    length = int(length)
    if length <= 0 or length % WRITE_PAGE:
        raise InstallFlowError(
            "写长度必须是 0x%X 的正整数倍，实得 %d" % (WRITE_PAGE, length))
    if target % WRITE_PAGE:
        raise InstallFlowError(
            "写目标 0x%X 未按 0x%X 对齐" % (target, WRITE_PAGE))
    if target not in core.SECTOR_WHITELIST:
        raise InstallFlowError(
            "写目标 0x%X 不在七条扇区白名单内" % target)
    for index in range(length // WRITE_PAGE):
        page = target + index * WRITE_PAGE
        if page not in core.SECTOR_WHITELIST:
            raise InstallFlowError(
                "第 %d 页地址 0x%X 不在七条扇区白名单内" % (index, page))


def assert_request_length(length: int) -> None:
    """判断单次 OP_WRITE 请求的长度是否合法。

    机内模块要求长度恰好等于 0x200（一次整页，从不部分写）；多页必须拆成多次
    请求，由 split_pages 负责。

    Args:
        length: 请求里的长度字段。

    Raises:
        InstallFlowError: 长度不是 0x200。
    """
    if int(length) != WRITE_PAGE:
        raise InstallFlowError(
            "单次 OP_WRITE 的长度必须恰为 0x%X，实得 %d" % (WRITE_PAGE, length))


@dataclass(frozen=True)
class WritePage:
    """一页写入（一次 OP_WRITE）。

    Attributes:
        index: 该步内的页序号。
        address: 目标扇区地址。
        length: 写入字节数（恒 0x200）。
        data: 待写镜像。
        source: 主机侧暂存地址（apply 时把 data 摆到这里）。
    """

    index: int
    address: int
    length: int
    data: bytes
    source: int

    def as_dict(self) -> Dict[str, Any]:
        """导出成字典（不含原始字节，带 sha256 / fnv）。"""
        return {
            "index": self.index,
            "address": "0x%X" % self.address,
            "length": self.length,
            "source": "0x%X" % self.source,
            "sha256": hashlib.sha256(self.data).hexdigest(),
            "fnv": "0x%08X" % core.fnv1a32(self.data),
        }


def split_pages(target: int, data: bytes,
                source_base: int = STAGE_SRC) -> Tuple[WritePage, ...]:
    """把一段镜像拆成若干 0x200 页。

    Args:
        target: 目标地址（第一页）。
        data: 镜像字节，长度必须是 0x200 的整数倍。
        source_base: 主机侧暂存基址。

    Returns:
        WritePage 元组，一页一次 OP_WRITE。

    Raises:
        InstallFlowError: 长度不合法或某页不在白名单内。
    """
    assert_write_legal(target, len(data))
    pages: List[WritePage] = []
    for index in range(len(data) // WRITE_PAGE):
        chunk = data[index * WRITE_PAGE:(index + 1) * WRITE_PAGE]
        pages.append(WritePage(index=index,
                               address=int(target) + index * WRITE_PAGE,
                               length=WRITE_PAGE,
                               data=chunk,
                               source=int(source_base) + index * WRITE_PAGE))
    return tuple(pages)


# --------------------------------------------------------------------------
# 请求 / 回执编解码
# --------------------------------------------------------------------------

def write_request_bytes(sector: int, length: int, source: int) -> bytes:
    """编码一次 OP_WRITE 请求。

    Args:
        sector: 目标扇区地址（必须是七条白名单之一）。
        length: 长度（必须恰为 0x200）。
        source: 源缓冲地址（RAM 窗口内、4 字节对齐）。

    Returns:
        24 字节小端请求块。

    Raises:
        InstallFlowError: 目标或长度不合法。
    """
    assert_write_legal(sector, length)
    assert_request_length(length)
    return struct.pack("<IIIIQ", OP_WRITE, int(sector) & 0xFFFFFFFF,
                       int(length), 0, int(source))


def read_request_bytes(sector: int, length: int, dest: int) -> bytes:
    """编码一次 OP_READ 请求（写后读回用）。

    Args:
        sector: 源扇区地址。
        length: 长度（0x200 的正整数倍，模块按 0x100 分片读）。
        dest: 目标缓冲地址。

    Returns:
        24 字节小端请求块。

    Raises:
        InstallFlowError: 地址或长度不合法。
    """
    assert_write_legal(sector, length)
    return struct.pack("<IIIIQ", OP_READ, int(sector) & 0xFFFFFFFF,
                       int(length), 0, int(dest))


def probe_request_bytes(sector: int = 0) -> bytes:
    """编码一次 OP_PROBE 请求（不碰 flash，只验通路）。

    Args:
        sector: 扇区地址，0 表示不指定。

    Returns:
        24 字节小端请求块。
    """
    return struct.pack("<IIIIQ", OP_PROBE, int(sector) & 0xFFFFFFFF,
                       WRITE_PAGE, 0, 0)


def parse_request(raw: bytes) -> Dict[str, int]:
    """解析 24 字节请求块。

    Args:
        raw: 请求块字节。

    Returns:
        {"op", "sector", "length", "offset", "pointer"}。

    Raises:
        InstallFlowError: 长度不对。
    """
    if len(raw) != REQUEST_BYTES:
        raise InstallFlowError("请求块必须 %d 字节，实得 %d"
                               % (REQUEST_BYTES, len(raw)))
    op, sector, length, offset, pointer = struct.unpack("<IIIIQ", raw)
    return {"op": op, "sector": sector, "length": length,
            "offset": offset, "pointer": pointer}


def parse_receipt(raw: bytes) -> Dict[str, int]:
    """解析 16 字节回执。

    Args:
        raw: 回执字节。

    Returns:
        {"op", "status", "length", "sector"}。

    Raises:
        InstallFlowError: 长度不对。
    """
    if len(raw) != RECEIPT_BYTES:
        raise InstallFlowError("回执必须 %d 字节，实得 %d"
                               % (RECEIPT_BYTES, len(raw)))
    op, status, length, sector = struct.unpack("<IIII", raw)
    return {"op": op, "status": status, "length": length, "sector": sector}


# --------------------------------------------------------------------------
# 步骤模型
# --------------------------------------------------------------------------

def state_pair(kind: str, number: int) -> Tuple[int, int]:
    """某一步的 (前状态, 后状态)。

    install-n: (n-1)→n；update-1: 7→8；revert-1: 8→7；restore-j: (8-j)→(7-j)。

    Args:
        kind: 步骤类别。
        number: 同类序号。

    Returns:
        (state_before, state_after)。

    Raises:
        InstallFlowError: 未知类别。
    """
    number = int(number)
    if kind == "install":
        return number - 1, number
    if kind == "update":
        return 7, 8
    if kind == "revert":
        return 8, 7
    if kind == "restore":
        return MAX_STATE - number, MAX_STATE - number - 1
    raise InstallFlowError("未知步骤类别 %r" % (kind,))


@dataclass(frozen=True)
class StepEntry:
    """编排里的一步。

    Attributes:
        chain: install 或 uninstall。
        ordinal: 链内序号（从 1 起）。
        kind: 步骤类别（install / update / revert / restore）。
        number: 同类序号。
        step_id: 记录里写的 stepID。
        sector_index: 目标扇区序号（0..6）。
        address: 目标扇区地址。
        length: 写入字节数。
        source_offset: 镜像在 blob 里的偏移。
        blob: blob 文件名。
        blob_sha256: blob 文件 sha256。
        mirror_sha256: 512 字节镜像 sha256。
        mirror_fnv: 512 字节镜像 FNV-1a 32。
        mirror: 512 字节镜像。
        before: 写前七个 pin。
        after: 写后七个 pin。
        state_before: 写前状态号。
        state_after: 写后状态号。
        layout: 布局族 A/B/C。
        pages: 拆好的页（每页一次 OP_WRITE）。
    """

    chain: str
    ordinal: int
    kind: str
    number: int
    step_id: int
    sector_index: int
    address: int
    length: int
    source_offset: int
    blob: str
    blob_sha256: str
    mirror_sha256: str
    mirror_fnv: int
    mirror: bytes
    before: Tuple[int, ...]
    after: Tuple[int, ...]
    state_before: int
    state_after: int
    layout: str
    pages: Tuple[WritePage, ...]

    @property
    def name(self) -> str:
        """步名，如 install-1 / restore-7。"""
        return "%s-%d" % (self.kind, self.number)

    @property
    def reverse(self) -> Optional[str]:
        """把本步扇区写回原厂镜像的 uninstall 步名（自身就是 restore 时为 None）。"""
        if self.kind == "restore":
            return None
        number = reverse_numbers().get(self.sector_index)
        return None if number is None else "restore-%d" % number

    @property
    def block(self) -> int:
        """目标扇区所在的整块序号。"""
        return core.FLASH_SECTORS[self.sector_index].block

    def as_dict(self) -> Dict[str, Any]:
        """导出成字典（不含原始镜像字节）。"""
        return {
            "chain": self.chain,
            "ordinal": self.ordinal,
            "name": self.name,
            "kind": self.kind,
            "number": self.number,
            "step_id": "0x%X" % self.step_id,
            "sector_index": self.sector_index,
            "address": "0x%X" % self.address,
            "block": self.block,
            "length": self.length,
            "source_offset": "0x%X" % self.source_offset,
            "blob": self.blob,
            "blob_sha256": self.blob_sha256,
            "mirror_sha256": self.mirror_sha256,
            "mirror_fnv": "0x%08X" % self.mirror_fnv,
            "layout": self.layout,
            "state_before": self.state_before,
            "state_after": self.state_after,
            "reverse": self.reverse,
            "pages": [page.as_dict() for page in self.pages],
            "before": ["0x%08X" % value for value in self.before],
            "after": ["0x%08X" % value for value in self.after],
        }

    def summary_line(self) -> str:
        """给人看的一行摘要。"""
        return ("#%d %-10s state %d->%d  扇区 #%d 0x%08X  len=0x%X  "
                "src_off=0x%X  layout=%s  mirror=0x%08X  sha256=%s…"
                % (self.ordinal, self.name, self.state_before, self.state_after,
                   self.sector_index, self.address, self.length,
                   self.source_offset, self.layout, self.mirror_fnv,
                   self.mirror_sha256[:16]))


def _cross_check(step: core.FlashStep, row: Dict[str, Any], blob: bytes,
                 mirror: bytes) -> None:
    """把「步骤定义 / blob / data 行」三方对齐，任何一处不符就报错。

    Args:
        step: 步骤定义。
        row: data/flash_layout.json 里该 blob 的行。
        blob: blob 文件内容。
        mirror: 取出的 512 字节镜像。

    Raises:
        InstallFlowError: 任何一处不一致。
    """
    name = row.get("file", "<未知>")
    if len(mirror) != WRITE_PAGE:
        raise InstallFlowError("%s 镜像长度 %d 不是 0x%X"
                               % (name, len(mirror), WRITE_PAGE))
    if len(blob) != int(row.get("bytes", -1)):
        raise InstallFlowError("%s 字节数 %d 与 data 行 %r 不符"
                               % (name, len(blob), row.get("bytes")))
    blob_sha = hashlib.sha256(blob).hexdigest()
    if blob_sha != row.get("sha256"):
        raise InstallFlowError("%s 文件 sha256 %s 与 data 行 %r 不符"
                               % (name, blob_sha, row.get("sha256")))
    mirror_row = row.get("mirror") or {}
    mirror_sha = hashlib.sha256(mirror).hexdigest()
    if mirror_sha != mirror_row.get("sha256"):
        raise InstallFlowError("%s 镜像 sha256 %s 与 data 行 %r 不符"
                               % (name, mirror_sha, mirror_row.get("sha256")))
    mirror_fnv = core.fnv1a32(mirror)
    if mirror_fnv != int(mirror_row.get("fnv", -1)):
        raise InstallFlowError("%s 镜像 FNV 0x%08X 与 data 行 %r 不符"
                               % (name, mirror_fnv, mirror_row.get("fnv")))
    if int(mirror_row.get("off", -1)) != step.src_offset:
        raise InstallFlowError("%s 镜像偏移 %r 与步骤 src_offset 0x%X 不符"
                               % (name, mirror_row.get("off"), step.src_offset))
    write = row.get("write") or {}
    if int(write.get("fn", -1)) != core.FLASH_WRITE_API:
        raise InstallFlowError("%s 写 API 0x%X 与 data 行 %r 不符"
                               % (name, core.FLASH_WRITE_API, write.get("fn")))
    if int(write.get("target", -1)) != step.address:
        raise InstallFlowError("%s 写目标 0x%X 与步骤地址 0x%X 不符"
                               % (name, int(write.get("target", -1)),
                                  step.address))
    if int(write.get("length", -1)) != WRITE_PAGE:
        raise InstallFlowError("%s 写长度 %r 不是 0x%X"
                               % (name, write.get("length"), WRITE_PAGE))
    if int(write.get("source_off", -1)) != step.src_offset:
        raise InstallFlowError("%s 源偏移 %r 与步骤 src_offset 0x%X 不符"
                               % (name, write.get("source_off"),
                                  step.src_offset))
    if int(row.get("target", -1)) != step.address:
        raise InstallFlowError("%s data 行 target %r 与步骤地址 0x%X 不符"
                               % (name, row.get("target"), step.address))
    if int(row.get("stepID", -1)) != step.step_id:
        raise InstallFlowError("%s data 行 stepID %r 与步骤 0x%X 不符"
                               % (name, row.get("stepID"), step.step_id))
    assert_write_legal(step.address, WRITE_PAGE)
    before, after = flash.blob_pins(step)
    if len(before) != len(sector_list()) or len(after) != len(sector_list()):
        raise InstallFlowError("%s pin 表长度不是七" % name)
    if after[step.sector_index] != mirror_fnv:
        raise InstallFlowError(
            "%s after[%d] = 0x%08X 与镜像 FNV 0x%08X 不符"
            % (name, step.sector_index, after[step.sector_index], mirror_fnv))
    changed = flash.changed_pin(step)
    if changed != step.sector_index:
        raise InstallFlowError("%s 变化的 pin 下标 %d 不是目标扇区序号 %d"
                               % (name, changed, step.sector_index))


def build_entry(chain: str, ordinal: int, kind: str, number: int,
                stage_src: int = STAGE_SRC) -> StepEntry:
    """构造一步（并做完三方交叉校验）。

    Args:
        chain: install 或 uninstall。
        ordinal: 链内序号。
        kind: 步骤类别。
        number: 同类序号。
        stage_src: 主机侧暂存基址（apply 时必须与 InstallFlow.stage_src 一致）。

    Returns:
        StepEntry。

    Raises:
        InstallFlowError: 步骤不存在或校验不过。
    """
    step = _find_step(kind, number)
    name = flash.blob_name(step)
    row = layout_rows().get(name)
    if row is None:
        raise InstallFlowError("data/flash_layout.json 里没有 %s 的行" % name)
    blob = flash.read_blob(name)
    mirror = flash.mirror_of(step, blob)
    _cross_check(step, row, blob, mirror)
    before, after = flash.blob_pins(step)
    state_before, state_after = state_pair(kind, number)
    pages = split_pages(step.address, mirror, source_base=int(stage_src))
    return StepEntry(
        chain=chain,
        ordinal=int(ordinal),
        kind=step.kind,
        number=step.number,
        step_id=step.step_id,
        sector_index=step.sector_index,
        address=step.address,
        length=WRITE_PAGE,
        source_offset=step.src_offset,
        blob=name,
        blob_sha256=hashlib.sha256(blob).hexdigest(),
        mirror_sha256=hashlib.sha256(mirror).hexdigest(),
        mirror_fnv=core.fnv1a32(mirror),
        mirror=mirror,
        before=tuple(int(value) for value in before),
        after=tuple(int(value) for value in after),
        state_before=state_before,
        state_after=state_after,
        layout=step.layout,
        pages=pages,
    )


def validate_chain(entries: Sequence[StepEntry],
                   start_state: Optional[int] = None) -> None:
    """校验一条链的状态连续性与写入合法性。

    Args:
        entries: 链上的步骤。
        start_state: 期望的起始状态；None 表示用第一步的 state_before。

    Raises:
        InstallFlowError: 链断裂或某步不合法。
    """
    if not entries:
        raise InstallFlowError("链为空")
    expected = entries[0].state_before if start_state is None else int(start_state)
    if entries[0].state_before != expected:
        raise InstallFlowError("链起点状态 %d 与期望 %d 不符"
                               % (entries[0].state_before, expected))
    for index, entry in enumerate(entries, start=1):
        if entry.ordinal != index:
            raise InstallFlowError("%s 序号 %d 与链内位置 %d 不符"
                                   % (entry.name, entry.ordinal, index))
        if entry.state_before != expected:
            raise InstallFlowError("%s 前状态 %d 与上一步后状态 %d 不连续"
                                   % (entry.name, entry.state_before, expected))
        assert_write_legal(entry.address, entry.length)
        if not entry.pages:
            raise InstallFlowError("%s 没有可写页" % entry.name)
        for page in entry.pages:
            if page.length != WRITE_PAGE:
                raise InstallFlowError("%s 第 %d 页长度 %d 不是 0x%X"
                                       % (entry.name, page.index, page.length,
                                          WRITE_PAGE))
            if page.address not in core.SECTOR_WHITELIST:
                raise InstallFlowError("%s 第 %d 页地址 0x%X 不在白名单"
                                       % (entry.name, page.index, page.address))
        expected = entry.state_after


def install_plan(stage_src: int = STAGE_SRC) -> List[StepEntry]:
    """八步 install 计划（状态 0→8）。

    Args:
        stage_src: 主机侧暂存基址；apply 时必须与 InstallFlow.stage_src 一致。

    Returns:
        八个 StepEntry。

    Raises:
        InstallFlowError: 任一步校验不过。
    """
    entries = [build_entry(CHAIN_INSTALL, ordinal, kind, number,
                           stage_src=stage_src)
               for ordinal, (kind, number) in enumerate(INSTALL_SEQUENCE,
                                                        start=1)]
    validate_chain(entries, start_state=0)
    return entries


def uninstall_plan(from_state: int = 7,
                   stage_src: int = STAGE_SRC) -> List[StepEntry]:
    """uninstall 计划：把状态 from_state 退回状态 0。

    规范形态是 from_state=7 的**七步** restore-1..7；从状态 8 起步时先补一步
    revert-1（8→7），一共八次写；从更早的状态起步时只跑 restore-(8-from_state)
    ..restore-7。

    Args:
        from_state: 当前状态号（0..8）。
        stage_src: 主机侧暂存基址；apply 时必须与 InstallFlow.stage_src 一致。

    Returns:
        StepEntry 列表（按执行顺序）。

    Raises:
        InstallFlowError: 状态越界或任一步校验不过。
    """
    from_state = int(from_state)
    if not 0 <= from_state <= MAX_STATE:
        raise InstallFlowError("from_state %d 越界（0..%d）" % (from_state, MAX_STATE))
    entries: List[StepEntry] = []
    ordinal = 1
    start = MAX_STATE - from_state
    if from_state == MAX_STATE:
        entries.append(build_entry(CHAIN_UNINSTALL, ordinal, "revert", 1,
                                   stage_src=stage_src))
        ordinal += 1
        start = 1
    for number in range(start, MAX_STATE):
        entries.append(build_entry(CHAIN_UNINSTALL, ordinal, "restore", number,
                                   stage_src=stage_src))
        ordinal += 1
    if entries:
        validate_chain(entries, start_state=from_state)
    return entries


# --------------------------------------------------------------------------
# plan 模式（零副作用）
# --------------------------------------------------------------------------

def plan_report(chain: str = CHAIN_INSTALL,
                from_state: Optional[int] = None) -> Dict[str, Any]:
    """给出计划的可序列化报告。

    Args:
        chain: install 或 uninstall。
        from_state: uninstall 的起始状态；None 表示 7（七步）。

    Returns:
        {"chain", "from_state", "to_state", "steps", "entries"}。

    Raises:
        InstallFlowError: 未知链或校验不过。
    """
    if chain == CHAIN_INSTALL:
        entries = install_plan()
    elif chain == CHAIN_UNINSTALL:
        entries = uninstall_plan(7 if from_state is None else from_state)
    else:
        raise InstallFlowError("未知链 %r（只认 install / uninstall）" % (chain,))
    return {
        "chain": chain,
        "from_state": entries[0].state_before if entries else (
            0 if chain == CHAIN_INSTALL else (7 if from_state is None
                                              else int(from_state))),
        "to_state": entries[-1].state_after if entries else 0,
        "steps": [entry.as_dict() for entry in entries],
        "entries": entries,
    }


def format_plan(entries: Sequence[StepEntry]) -> List[str]:
    """把计划渲染成文本行（不执行任何动作）。

    Args:
        entries: 链上的步骤。

    Returns:
        文本行列表。
    """
    lines: List[str] = []
    if not entries:
        lines.append("（空计划：当前已是状态 0，无需卸载）")
        return lines
    lines.append("链 %s：状态 %d → %d，共 %d 步，每步一次 0x%X 写入"
                 % (entries[0].chain, entries[0].state_before,
                    entries[-1].state_after, len(entries), WRITE_PAGE))
    for entry in entries:
        lines.append(entry.summary_line())
        for page in entry.pages:
            lines.append("      页 %d: 目标 0x%08X 长度 0x%X 暂存 0x%X  sha256=%s"
                         % (page.index, page.address, page.length, page.source,
                            hashlib.sha256(page.data).hexdigest()))
        if entry.reverse:
            lines.append("      反向：%s" % entry.reverse)
    return lines


def print_plan(chain: str = CHAIN_INSTALL, from_state: Optional[int] = None,
               stream: Any = None) -> Dict[str, Any]:
    """打印计划（零副作用）。

    Args:
        chain: install 或 uninstall。
        from_state: uninstall 起始状态。
        stream: 输出流；None 表示 stdout。

    Returns:
        plan_report() 的结果。
    """
    handle = sys.stdout if stream is None else stream
    report = plan_report(chain, from_state)
    for line in format_plan(report["entries"]):
        handle.write(line + "\n")
    return report


# --------------------------------------------------------------------------
# 恢复路径
# --------------------------------------------------------------------------

def recovery_path(plan: Sequence[StepEntry], failed: StepEntry,
                  confirmed_state: Optional[int] = None) -> Dict[str, Any]:
    """某一步失败后「退到哪一步 uninstall」。

    install 链失败：保守按**已确认状态**（默认取失败步的 state_before，即使该步
    的页可能已经落盘）回退；起点取 min(8-状态, 失败扇区对应的 restore 步号)，
    保证失败扇区也会被原厂镜像重写，然后一路 restore 到状态 0。restore 写的是
    确定性镜像，可重复执行。

    uninstall 链失败：重放失败的那一步（幂等），再继续后面的 uninstall 步；同时
    给出「往前走」的可选路径（install-(状态+1)..install-7 + update-1）。

    Args:
        plan: 当前链的完整计划。
        failed: 失败的那一步。
        confirmed_state: 已确认的状态号；None 取 failed.state_before。

    Returns:
        {"chain", "start", "steps", "from_state", "final_state", "forward",
         "note"}。

    Raises:
        InstallFlowError: 失败步不在这条计划里，或扇区没有对应 restore 步。
    """
    state = failed.state_before if confirmed_state is None else int(confirmed_state)
    forward: List[str] = []
    if failed.chain == CHAIN_INSTALL:
        reverse_number = reverse_numbers().get(failed.sector_index)
        if reverse_number is None:
            raise InstallFlowError("扇区序号 %d 没有对应的 restore 步"
                                   % failed.sector_index)
        start = min(MAX_STATE - state, reverse_number)
        start = max(1, start)
        steps = ["restore-%d" % number for number in range(start, MAX_STATE)]
        note = ("install 链在 %s 失败；已确认状态 %d。保守回退：从 %s 起一路 "
                "restore 到状态 0（失败扇区 0x%X 由 restore-%d 负责，必定被重写；"
                "restore 写确定性镜像，可重复执行）。"
                % (failed.name, state, steps[0] if steps else "（无需）",
                   failed.address, reverse_number))
    else:
        index = next((position for position, entry in enumerate(plan)
                      if entry is failed), None)
        if index is None:
            index = next((position for position, entry in enumerate(plan)
                          if entry == failed), None)
        if index is None:
            raise InstallFlowError("%s 不在这条计划里" % failed.name)
        steps = [entry.name for entry in plan[index:]]
        forward = ["install-%d" % number
                   for number in range(state + 1, MAX_STATE)]
        if state < MAX_STATE:
            forward.append("update-1")
        note = ("uninstall 链在 %s 失败；已确认状态 %d。重放 %s（幂等）后继续后"
                "面的 uninstall 步退到状态 0；若想往前走，可从 %s 起继续 install。"
                % (failed.name, state, failed.name,
                   "、".join(forward) if forward else "（已在状态 8）"))
    return {
        "chain": CHAIN_UNINSTALL,
        "start": steps[0] if steps else None,
        "steps": steps,
        "from_state": state,
        "final_state": 0,
        "forward": forward,
        "note": note,
    }


def recovery_plan(plan: Sequence[StepEntry], failed: StepEntry,
                  confirmed_state: Optional[int] = None,
                  stage_src: int = STAGE_SRC) -> List[StepEntry]:
    """把 recovery_path 的恢复步骤落成可执行的 StepEntry 序列。

    恢复链允许**比已确认状态更早起步**（保守回退：把失败扇区也用原厂镜像重写
    一遍），因此这里只校验链内部的连续性与「最终退到状态 0」，不要求第一步的
    state_before 等于已确认状态，只要求它不早于已确认状态的逆过程（即
    state_before >= 已确认状态）。

    Args:
        plan: 当前链的完整计划。
        failed: 失败的那一步。
        confirmed_state: 已确认的状态号；None 取 failed.state_before。
        stage_src: 主机侧暂存基址；执行时必须与 InstallFlow.stage_src 一致。

    Returns:
        StepEntry 列表（按执行顺序）；无需恢复时为空列表。

    Raises:
        InstallFlowError: 步骤不存在、链不连续或没有退到状态 0。
    """
    info = recovery_path(plan, failed, confirmed_state=confirmed_state)
    entries: List[StepEntry] = []
    for ordinal, name in enumerate(info["steps"], start=1):
        kind, _, number = name.partition("-")
        entries.append(build_entry(CHAIN_UNINSTALL, ordinal, kind, int(number),
                                   stage_src=stage_src))
    if not entries:
        return entries
    expected = entries[0].state_before
    if expected < int(info["from_state"]):
        raise InstallFlowError("恢复链起点状态 %d 早于已确认状态 %d"
                               % (expected, int(info["from_state"])))
    for index, entry in enumerate(entries, start=1):
        if entry.ordinal != index:
            raise InstallFlowError("%s 序号 %d 与链内位置 %d 不符"
                                   % (entry.name, entry.ordinal, index))
        if entry.state_before != expected:
            raise InstallFlowError("%s 前状态 %d 与上一步后状态 %d 不连续"
                                   % (entry.name, entry.state_before, expected))
        assert_write_legal(entry.address, entry.length)
        expected = entry.state_after
    if expected != 0:
        raise InstallFlowError("恢复链停在状态 %d，没有退到状态 0" % expected)
    return entries


# --------------------------------------------------------------------------
# 整块 FNV 复核器
# --------------------------------------------------------------------------

def blockflow_verifier(link: Any) -> Callable[[int], Dict[str, Any]]:
    """用机内读块（blockflow）复核「状态 == 期望状态」。

    Args:
        link: 带 dq_bytes / eq_bytes 的链路。

    Returns:
        verify(state) -> {"ok", "state", "expect", "got", "exit_code",
        "problems"}。
    """
    def verify(state: int) -> Dict[str, Any]:
        expect = flash.expected_triplet(int(state))
        flow = blockflow.BlockReadFlow(link)
        flow.run(stop_on_error=True)
        verdict = flow.evaluate()
        problems: List[str] = []
        if not verdict.get("complete"):
            problems.append("三块未读全或读段失败，无法复核状态 %d" % int(state))
        elif verdict.get("mode") != "triple":
            problems.append("读块模式 %r 不是三块齐全" % verdict.get("mode"))
        elif int(verdict.get("state", -1)) != int(state):
            problems.append("三块 FNV 落在状态 %s，不是期望的 %d"
                            % (verdict.get("state"), int(state)))
        return {
            "ok": not problems,
            "state": int(state),
            "expect": ["0x%08X" % value for value in expect],
            "got": verdict.get("verdict"),
            "exit_code": int(verdict.get("exit_code", EXIT_INCOMPLETE)),
            "problems": problems,
        }
    return verify


def blockfnv_verifier(link: Any, **kwargs: Any) -> Callable[[int], Dict[str, Any]]:
    """用机内整块 FNV 模块（blockfnv）复核状态。

    Args:
        link: 链路。
        **kwargs: 透传给 blockfnv.run_blocks（module / load / chunk / dest /
            log / host）。

    Returns:
        verify(state) -> 与 blockflow_verifier 同形状。
    """
    from . import blockfnv  # 延迟导入：默认不走这条路

    def verify(state: int) -> Dict[str, Any]:
        expect = dict(enumerate(flash.expected_triplet(int(state))))
        results = blockfnv.run_blocks(link, expect=expect, **kwargs)
        problems: List[str] = []
        got: List[str] = []
        for item in results:
            got.append("0x%08X" % int(item.fnv))
            if item.verdict != blockfnv.VERDICT_OK:
                problems.append("块 %d 整块 FNV 0x%08X 与状态 %d 期望不符"
                                % (item.block, int(item.fnv), int(state)))
        return {
            "ok": not problems,
            "state": int(state),
            "expect": ["0x%08X" % value for value in expect.values()],
            "got": got,
            "exit_code": EXIT_OK if not problems else EXIT_MISMATCH,
            "problems": problems,
        }
    return verify


# --------------------------------------------------------------------------
# apply 模式
# --------------------------------------------------------------------------

@dataclass
class PageResult:
    """一页写入的结果。

    Attributes:
        page: 页定义。
        write_receipt: 写回执。
        read_receipt: 读回回执（写失败时为 None）。
        readback: 读回的字节。
        problems: 问题列表（非空即失败）。
    """

    page: WritePage
    write_receipt: Dict[str, int]
    read_receipt: Optional[Dict[str, int]] = None
    readback: bytes = b""
    problems: List[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        """是否全部通过。"""
        return not self.problems

    def as_dict(self) -> Dict[str, Any]:
        """导出成字典。"""
        return {
            "page": self.page.as_dict(),
            "write_receipt": dict(self.write_receipt),
            "read_receipt": None if self.read_receipt is None
            else dict(self.read_receipt),
            "readback_sha256": hashlib.sha256(self.readback).hexdigest()
            if self.readback else None,
            "problems": list(self.problems),
            "ok": self.ok,
        }


@dataclass
class StepResult:
    """一步的结果。

    Attributes:
        entry: 步骤定义。
        pages: 各页结果。
        problems: 问题列表。
        block_check: 整块 FNV 复核结果（未要求复核时为 None）。
    """

    entry: StepEntry
    pages: List[PageResult] = field(default_factory=list)
    problems: List[str] = field(default_factory=list)
    block_check: Optional[Dict[str, Any]] = None

    @property
    def ok(self) -> bool:
        """是否全部通过。"""
        return not self.problems

    def as_dict(self) -> Dict[str, Any]:
        """导出成字典。"""
        return {
            "entry": self.entry.as_dict(),
            "pages": [item.as_dict() for item in self.pages],
            "problems": list(self.problems),
            "block_check": self.block_check,
            "ok": self.ok,
        }


class InstallFlow:
    """按计划执行 install / uninstall 的主机侧编排器。

    Args:
        link: 带 dq_bytes / eq_bytes 的链路（apply 模式必需）。
        runner: 请求投递器；省略时按 link 新建 inmcu.InMcuRunner。
        stage_src: 待写镜像暂存基址。
        stage_back: 写后读回暂存地址。
        request_addr: 请求块地址。
        witness_addr: 回执地址。
        read_chunk: 主机侧读写 RAM 的分块字节数。
        block_verifier: 整块 FNV 复核器工厂 link -> verify(state)；省略时用
            blockflow_verifier。
        log: 可选日志回调 log(text)。

    Raises:
        InstallFlowError: link 缺失或暂存窗口不合法。
    """

    def __init__(self, link: Any, runner: Any = None,
                 stage_src: int = STAGE_SRC, stage_back: int = STAGE_BACK,
                 request_addr: int = REQUEST_ADDR,
                 witness_addr: int = WITNESS_ADDR,
                 read_chunk: int = READ_CHUNK,
                 block_verifier: Optional[Callable[[Any], Callable[[int], Dict[str, Any]]]] = None,
                 log: Optional[Callable[[str], None]] = None,
                 max_pages: int = MAX_PAGES_PER_STEP) -> None:
        if link is None:
            raise InstallFlowError("apply 模式需要一个带 dq_bytes / eq_bytes 的 link")
        self.link = link
        self.runner = runner if runner is not None else inmcu.InMcuRunner(link)
        self.stage_src = int(stage_src)
        self.stage_back = int(stage_back)
        self.max_pages = int(max_pages)
        self.request_addr = int(request_addr)
        self.witness_addr = int(witness_addr)
        self.read_chunk = int(read_chunk)
        self.block_verifier = block_verifier
        self.log = log
        self._validate_windows()

    # ---- 暂存窗口

    def _validate_windows(self) -> None:
        """暂存窗口必须对齐、落在 RAM 窗口内、互不重叠、且不撞已知禁区。

        源窗口按 self.max_pages 页算（八步链每步只有 1 页，默认的 8 页假设会把
        相邻的两个 1 页窗口误判成重叠）。
        """
        if self.max_pages < 1:
            raise InstallFlowError("max_pages %d 必须 >= 1" % self.max_pages)
        src_len = self.max_pages * WRITE_PAGE
        for name, base, length in (
                ("源暂存", self.stage_src, src_len),
                ("读回暂存", self.stage_back, WRITE_PAGE)):
            if base % 4:
                raise InstallFlowError("%s地址 0x%X 未 4 字节对齐" % (name, base))
            hazard = blockflow.dest_hazard(base, length)
            if hazard is not None:
                raise InstallFlowError("%s窗口 0x%X..0x%X 不可用：%s"
                                       % (name, base, base + length - 1, hazard))
            for lo, hi, reason in KNOWN_BUSY_RANGES:
                if base < hi and lo < base + length:
                    raise InstallFlowError(
                        "%s窗口 0x%X..0x%X 撞已知忙区 0x%X..0x%X：%s；"
                        "apply 必须显式传入实测全零的 stage_src / stage_back"
                        % (name, base, base + length - 1, lo, hi - 1, reason))
        src_end = self.stage_src + src_len
        back_end = self.stage_back + WRITE_PAGE
        if not (back_end <= self.stage_src or src_end <= self.stage_back):
            raise InstallFlowError("源暂存与读回暂存窗口重叠")

    # ---- 内存读写

    def _read(self, address: int, length: int) -> bytes:
        """按 read_chunk 分块读 RAM。"""
        out = bytearray()
        while len(out) < length:
            step = min(self.read_chunk, length - len(out))
            out += self.link.dq_bytes(address + len(out), step)
        return bytes(out[:length])

    def _write(self, address: int, data: bytes) -> None:
        """按 read_chunk 分块写 RAM。"""
        offset = 0
        while offset < len(data):
            step = min(self.read_chunk, len(data) - offset)
            self.link.eq_bytes(address + offset, data[offset:offset + step])
            offset += step

    def _emit(self, text: str) -> None:
        """打一条日志（没给 log 就丢弃）。"""
        if self.log is not None:
            self.log(text)

    # ---- 后端能力

    @staticmethod
    def _unwrap(link: Any) -> List[Any]:
        """把链路上可能包着后端的对象都翻出来。"""
        seen: List[Any] = []
        queue = [link]
        while queue:
            item = queue.pop(0)
            if item is None or any(item is known for known in seen):
                continue
            if isinstance(item, (int, str, bytes, bytearray)):
                continue
            seen.append(item)
            for name in ("flash", "transport", "inner", "camera",
                         "_transport", "link"):
                child = getattr(item, name, None)
                if child is not None:
                    queue.append(child)
        return seen

    def capability(self) -> Dict[str, Any]:
        """判断后端能不能跑 S9PERS 的写/读请求。

        Returns:
            {"supported", "hook", "backend", "reason"}。
        """
        candidates = self._unwrap(self.link)
        for item in candidates:
            hook = getattr(item, "execute_persist_request", None)
            if callable(hook):
                return {"supported": True, "hook": "execute_persist_request",
                        "backend": type(item).__name__,
                        "reason": "后端提供 execute_persist_request()"}
        for item in candidates:
            hook = getattr(item, "execute_request", None)
            if callable(hook) and bool(
                    getattr(item, "supports_persist_ops", False)):
                return {"supported": True, "hook": "execute_request",
                        "backend": type(item).__name__,
                        "reason": "后端声明 supports_persist_ops 且提供 "
                                  "execute_request()"}
        return {
            "supported": False,
            "hook": None,
            "backend": None,
            "reason": "后端没有机内 S9PERS 通路钩子：需要 execute_persist_request()，"
                      "或声明 supports_persist_ops 的 execute_request()；"
                      "不做静默兜底",
        }

    def trigger(self) -> None:
        """让机内模块跑一次已发布的请求。

        Raises:
            InstallFlowError: 后端不支持。
        """
        info = self.capability()
        if not info["supported"]:
            raise InstallFlowError(info["reason"])
        for item in self._unwrap(self.link):
            hook = getattr(item, info["hook"], None)
            if callable(hook):
                hook()
                return
        raise InstallFlowError(info["reason"])

    # ---- 单次请求

    def _request(self, raw: bytes, expect_op: int, expect_sector: int,
                 expect_length: int,
                 label: str) -> Tuple[Dict[str, int], List[str]]:
        """发布 → 触发 → 收割回执，并逐字段核对。

        Args:
            raw: 24 字节请求块。
            expect_op: 期望回执里的操作码。
            expect_sector: 期望回执里的扇区地址。
            expect_length: 期望回执里的字节数。
            label: 报错前缀。

        Returns:
            (回执, 问题列表)。
        """
        self.runner.publish_block(raw, address=self.request_addr, clear=True,
                                  witness_bytes=RECEIPT_BYTES)
        self.trigger()
        raw_receipt = self._read(self.witness_addr, RECEIPT_BYTES)
        problems: List[str] = []
        if len(raw_receipt) != RECEIPT_BYTES:
            return ({"op": 0, "status": 0, "length": 0, "sector": 0},
                    ["%s回执只读回 %d 字节，应为 %d"
                     % (label, len(raw_receipt), RECEIPT_BYTES)])
        receipt = parse_receipt(raw_receipt)
        if receipt["op"] != expect_op:
            problems.append("%s回执操作码 0x%08X 不是期望的 %d（模块没按协议回执）"
                            % (label, receipt["op"], expect_op))
        if receipt["status"] != ST_OK:
            problems.append("%s机内返回码 0x%08X 不是成功码 0x%08X"
                            % (label, receipt["status"], ST_OK))
        if receipt["length"] != expect_length:
            problems.append("%s回执字节数 %d 与请求 %d 不符"
                            % (label, receipt["length"], expect_length))
        want = int(expect_sector) & 0xFFFFFFFF
        if receipt["sector"] != want:
            problems.append("%s回执扇区地址 0x%08X 与请求 0x%08X 不符"
                            % (label, receipt["sector"], want))
        return receipt, problems

    def stage_page(self, page: WritePage) -> None:
        """把一页镜像摆进源暂存区。

        页的 source 必须等于 flow 的 stage_src：否则模块会按 page.source 去读源，
        而那个地址可能是固件数据（默认 STAGE_SRC 就是），写进 flash 的就不是镜像。

        Args:
            page: 页定义。

        Raises:
            InstallFlowError: page.source 与 self.stage_src 不一致。
        """
        if int(page.source) != self.stage_src:
            raise InstallFlowError(
                "页 %d 的暂存地址 0x%X 与 flow 的 stage_src 0x%X 不一致：计划必须用 "
                "install_plan(stage_src=...) / uninstall_plan(..., stage_src=...) "
                "按同一个暂存基址构造"
                % (page.index, page.source, self.stage_src))
        self._write(page.source, page.data)

    def read_sector(self, address: int, length: int,
                    dest: int) -> Tuple[Dict[str, int], bytes, List[str]]:
        """发一次 OP_READ 把 flash 读进 dest。

        Args:
            address: 源扇区地址。
            length: 长度。
            dest: 目标缓冲地址。

        Returns:
            (回执, 读回的字节, 问题列表)。
        """
        raw = read_request_bytes(address, length, dest)
        receipt, problems = self._request(raw, OP_READ, address, length, "读回")
        if problems:
            return receipt, b"", problems
        data = self._read(dest, length)
        if len(data) != length:
            problems.append("读回 dest 只拿到 %d 字节，应为 %d" % (len(data), length))
        return receipt, data, problems

    def write_page(self, page: WritePage) -> PageResult:
        """写一页：暂存 → OP_WRITE → 读回 → 逐字节比对。

        回执不合法时**不读回**：宁可没有数据，也不把没被确认的字节当成结果。

        Args:
            page: 页定义。

        Returns:
            PageResult（problems 非空即失败）。
        """
        assert_write_legal(page.address, page.length)
        assert_request_length(page.length)
        self.stage_page(page)
        raw = write_request_bytes(page.address, page.length, page.source)
        receipt, problems = self._request(raw, OP_WRITE, page.address,
                                           page.length, "写")
        result = PageResult(page=page, write_receipt=receipt, problems=problems)
        if problems:
            return result
        read_receipt, data, read_problems = self.read_sector(
            page.address, page.length, self.stage_back)
        result.read_receipt = read_receipt
        result.readback = data
        result.problems.extend(read_problems)
        if read_problems:
            return result
        result.problems.extend(_compare(page.data, data))
        self._emit("页 %d 0x%08X 写入并读回一致（%d 字节）"
                   % (page.index, page.address, page.length))
        return result

    def verify_state(self, state: int) -> Dict[str, Any]:
        """复核整块 FNV 是否落在期望状态。

        Args:
            state: 期望状态号。

        Returns:
            复核结果字典。
        """
        factory = self.block_verifier if self.block_verifier is not None             else blockflow_verifier
        verify = factory(self.link)
        return verify(int(state))

    def run_step(self, entry: StepEntry,
                 verify_blocks: bool = False) -> StepResult:
        """执行一步（失败即停，不再写后续页）。

        Args:
            entry: 步骤定义。
            verify_blocks: 写完后是否复核整块 FNV。

        Returns:
            StepResult。
        """
        result = StepResult(entry=entry)
        for page in entry.pages:
            page_result = self.write_page(page)
            result.pages.append(page_result)
            if not page_result.ok:
                result.problems.extend(page_result.problems)
                return result
        if verify_blocks:
            check = self.verify_state(entry.state_after)
            result.block_check = check
            if not check.get("ok"):
                detail = ["%s 整块复核失败：%s" % (entry.name, text)
                          for text in check.get("problems", [])]
                result.problems.extend(detail or ["%s 整块复核失败" % entry.name])
        return result

    def run(self, entries: Sequence[StepEntry], verify_blocks: bool = False,
            progress: Optional[Callable[[StepResult], None]] = None) -> Dict[str, Any]:
        """按顺序执行整条链，任一步失败立刻停并给出恢复路径。

        Args:
            entries: 计划。
            verify_blocks: 每步写完后是否复核整块 FNV。
            progress: 每步结束后的回调。

        Returns:
            {"chain", "ok", "executed", "total", "failed_step",
             "confirmed_state", "recovery", "steps", "exit_code", "refused",
             "reason"}。
        """
        info = self.capability()
        if not info["supported"]:
            return {
                "chain": entries[0].chain if entries else None,
                "ok": False,
                "refused": True,
                "reason": info["reason"],
                "executed": 0,
                "total": len(entries),
                "failed_step": None,
                "confirmed_state": entries[0].state_before if entries else None,
                "recovery": None,
                "steps": [],
                "exit_code": EXIT_INCOMPLETE,
            }
        steps: List[StepResult] = []
        executed = 0
        failed: Optional[StepResult] = None
        for entry in entries:
            step_result = self.run_step(entry, verify_blocks=verify_blocks)
            steps.append(step_result)
            if progress is not None:
                progress(step_result)
            if not step_result.ok:
                failed = step_result
                break
            executed += 1
        if failed is not None:
            confirmed = failed.entry.state_before
            recovery = recovery_path(entries, failed.entry,
                                     confirmed_state=confirmed)
            return {
                "chain": entries[0].chain,
                "ok": False,
                "refused": False,
                "reason": "；".join(failed.problems),
                "executed": executed,
                "total": len(entries),
                "failed_step": failed.entry.name,
                "confirmed_state": confirmed,
                "recovery": recovery,
                "steps": [item.as_dict() for item in steps],
                "exit_code": EXIT_MISMATCH,
            }
        return {
            "chain": entries[0].chain if entries else None,
            "ok": True,
            "refused": False,
            "reason": "",
            "executed": executed,
            "total": len(entries),
            "failed_step": None,
            "confirmed_state": entries[-1].state_after if entries else None,
            "recovery": None,
            "steps": [item.as_dict() for item in steps],
            "exit_code": EXIT_OK,
        }


def _compare(image: bytes, readback: bytes) -> List[str]:
    """逐字节比对镜像与读回数据。

    Args:
        image: 期望字节。
        readback: 读回字节。

    Returns:
        问题列表（空表示完全一致）。
    """
    if len(readback) != len(image):
        return ["读回长度 %d 与镜像 %d 不符" % (len(readback), len(image))]
    for offset, (want, got) in enumerate(zip(image, readback)):
        if want != got:
            return ["第 %d 字节读回 0x%02X，镜像 0x%02X（写后读回不一致）"
                    % (offset, got, want)]
    return []


def apply_install(link: Any, verify_blocks: bool = False,
                  stage_src: int = STAGE_SRC, **kwargs: Any) -> Dict[str, Any]:
    """执行八步 install。

    Args:
        link: 链路。
        verify_blocks: 是否每步复核整块 FNV。
        stage_src: 主机侧暂存基址（同时用于计划与 flow，二者必须一致）。
        **kwargs: 透传给 InstallFlow。

    Returns:
        InstallFlow.run() 的结果。
    """
    kwargs.setdefault("stage_src", stage_src)
    flow = InstallFlow(link, **kwargs)
    return flow.run(install_plan(stage_src=stage_src),
                    verify_blocks=verify_blocks)


def apply_uninstall(link: Any, from_state: int = 7,
                    verify_blocks: bool = False,
                    stage_src: int = STAGE_SRC,
                    **kwargs: Any) -> Dict[str, Any]:
    """执行 uninstall（默认七步）。

    Args:
        link: 链路。
        from_state: 当前状态号。
        verify_blocks: 是否每步复核整块 FNV。
        stage_src: 主机侧暂存基址（同时用于计划与 flow，二者必须一致）。
        **kwargs: 透传给 InstallFlow。

    Returns:
        InstallFlow.run() 的结果。
    """
    kwargs.setdefault("stage_src", stage_src)
    flow = InstallFlow(link, **kwargs)
    return flow.run(uninstall_plan(from_state, stage_src=stage_src),
                    verify_blocks=verify_blocks)


# --------------------------------------------------------------------------
# CLI（只允许 plan；apply 需要 link 对象，CLI 拒绝以免碰串口）
# --------------------------------------------------------------------------

_USAGE = (
    "用法: python -X utf8 -m kit.s9mod.installflow plan install\n"
    "      python -X utf8 -m kit.s9mod.installflow plan uninstall "
    "[--from-state N]\n"
    "（apply 模式必须由调用方传入 link 对象，CLI 不提供，以免误触串口/真机）\n"
)


def main(argv: Optional[Sequence[str]] = None) -> int:
    """命令行入口（只支持 plan）。

    Args:
        argv: 参数列表；None 表示 sys.argv[1:]。

    Returns:
        退出码：0 成功，1 参数错误。
    """
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] != "plan":
        sys.stdout.write(_USAGE)
        return 1
    rest = args[1:]
    if not rest or rest[0] not in (CHAIN_INSTALL, CHAIN_UNINSTALL):
        sys.stdout.write(_USAGE)
        return 1
    chain = rest[0]
    from_state: Optional[int] = None
    if len(rest) >= 3 and rest[1] == "--from-state":
        try:
            from_state = int(rest[2], 0)
        except ValueError:
            sys.stdout.write(_USAGE)
            return 1
    elif len(rest) > 1:
        sys.stdout.write(_USAGE)
        return 1
    try:
        print_plan(chain, from_state)
    except InstallFlowError as error:
        sys.stdout.write("FAIL %s\n" % error)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
