# -*- coding: utf-8 -*-
"""hookcheck -- 只读判定「持久化补丁是否活在 RAM 里」。

state 8 的第 7 步把 flash 0x308DC00+0x117 处的 d3e9ff97 改成 0f316d94，也就是
RAM 0x11CA5E4C4 的 bl 从原厂目标改成跳 WRAPPER 0x11E5AA900；第 1..5 步把 944 B
loader 与 136 B wrapper 塞进压缩固件末尾的空白区，第 6 步改解压大小，让它们每次
开机都被解压到 0x11E5AA400 / 0x11E5AA900。

所以「补丁是否生效」不必开机看界面：服务模式里只读三处、与原厂 blob 逐字节比对
就能判定，一个字节都不写。

    HOOK    0x11CA5E4C4    8 B   == BL_HOOK_TO_WRAPPER + 原厂后 4 B
            （落点不是 8 字节对齐，所以读 0x11CA5E4C0 起 16 B 取 [4:12]）
    LOADER  0x11E5AA400  944 B   == archive/legacy-reference/card/fw21-loader.bin
    WRAPPER 0x11E5AA900  136 B   == archive/legacy-reference/card/fw21-wrapper.bin

判读（verdict）：

    patch-live     三处全等：补丁活着，下次正常开机会走 钩子 → wrapper → loader
    patch-absent   钩子还是原厂 8 字节：补丁不在（或没写成功）
    patch-partial  钩子已改但 loader / wrapper 对不上：解压出来的不是我们的字节
    hook-unknown   钩子既不是原厂也不是补丁：被别的东西改过

这个模块只读。真正的写入通路在 chain.activate_chain()，两条路互不引用。
"""
from __future__ import annotations

import hashlib
from typing import Any, Dict, List, Tuple

from . import chain, core

__all__ = ["HOOK_BYTES", "HookCheckError", "VERDICT_LIVE",
           "VERDICT_ABSENT", "VERDICT_PARTIAL", "VERDICT_UNKNOWN",
           "VERDICT_TEXT", "hook_address", "read_window", "expected_hook",
           "expected_images", "plan", "check", "verdict_of",
           "EXIT_OK", "EXIT_VERIFY", "exit_code_for"]

HOOK_BYTES = 8
"""钩子处要看的字节数：4 B 改过的 bl + 4 B 原厂后缀。"""

VERDICT_LIVE = "patch-live"
VERDICT_ABSENT = "patch-absent"
VERDICT_PARTIAL = "patch-partial"
VERDICT_UNKNOWN = "hook-unknown"

VERDICT_TEXT = {
    VERDICT_LIVE: "钩子、loader、wrapper 三处与原厂 blob 逐字节一致：补丁活着",
    VERDICT_ABSENT: "钩子仍是原厂 8 字节，loader / wrapper 也不在：补丁没生效",
    VERDICT_PARTIAL: "钩子已改，但 loader 或 wrapper 与 blob 不符：解压出来的不是我们的字节",
    VERDICT_UNKNOWN: "钩子既不是原厂也不是补丁，且 loader / wrapper 也不符：被别的东西改过",
}


class HookCheckError(core.PatchError):
    """读不到期望的镜像或地址不可读。"""


def _sha(data: bytes) -> str:
    """内容指纹。

    Args:
        data: 字节串。

    Returns:
        sha256 十六进制串。
    """
    return hashlib.sha256(data).hexdigest()


HOOK_SITE = core.HOOK_CHAIN.hook
"""被改的那条 bl 的地址（补丁落点 0x11CA5E4C4）。"""

HOOK_READ_BASE = HOOK_SITE - (HOOK_SITE % 8)
"""读窗口基址：RamSession 读写都要求 8 字节对齐，而落点不是。"""

HOOK_READ_BYTES = 16
"""读窗口长度：从 HOOK_READ_BASE 起 16 字节，覆盖落点起的 8 字节。"""

HOOK_OFFSET = HOOK_SITE - HOOK_READ_BASE
"""判据窗口在读窗口里的偏移（4）。"""


def hook_address() -> int:
    """被改的那条 bl 的地址（补丁落点）。

    Returns:
        0x11CA5E4C4（= core.HOOK_CHAIN.hook）。
    """
    return HOOK_SITE


def read_window() -> Tuple[int, int, int]:
    """实际读的那一段，以及判据窗口在其中的位置。

    Returns:
        (基址, 长度, 判据窗口在读窗口里的偏移)。
    """
    return (HOOK_READ_BASE, HOOK_READ_BYTES, HOOK_OFFSET)


def expected_hook() -> bytes:
    """补丁生效后钩子处应有的 8 字节。

    Returns:
        BL_HOOK_TO_WRAPPER + 原厂后 4 字节。
    """
    return core.BL_HOOK_TO_WRAPPER + core.HOOK_ORIGINAL_BYTES[4:]


def expected_images() -> Dict[str, Tuple[int, bytes]]:
    """loader 与 wrapper 的落点与原厂字节。

    Returns:
        {"loader": (addr, data), "wrapper": (addr, data)}。

    Raises:
        HookCheckError: blob 缺失或长度不符。
    """
    try:
        images = chain.chain_images()
    except chain.ChainError as exc:
        raise HookCheckError(str(exc))
    return {"loader": images["loader"], "wrapper": images["wrapper"]}


def plan() -> List[Dict[str, Any]]:
    """列出会读哪三处、期望什么（只报告，不读内存）。

    Returns:
        每项的名字、地址、字节数与期望指纹。
    """
    base, length, offset = read_window()
    rows: List[Dict[str, Any]] = [{
        "name": "hook",
        "address": "0x%08X" % hook_address(),
        "bytes": HOOK_BYTES,
        "expect": expected_hook().hex(),
        "sha256": _sha(expected_hook()),
        "read_base": "0x%08X" % base,
        "read_bytes": length,
        "offset": offset,
    }]
    for name in ("loader", "wrapper"):
        address, data = expected_images()[name]
        rows.append({
            "name": name,
            "address": "0x%08X" % address,
            "bytes": len(data),
            "sha256": _sha(data),
        })
    return rows


def verdict_of(rows: List[Dict[str, Any]]) -> str:
    """按三行比对结果给判读。

    Args:
        rows: check() 产出的行。

    Returns:
        四个 verdict 常量之一。
    """
    by = {row["name"]: row for row in rows}
    hook = by["hook"]
    images_ok = bool(by["loader"]["ok"] and by["wrapper"]["ok"])
    if hook["ok"] and images_ok:
        return VERDICT_LIVE
    if hook["ok"]:
        return VERDICT_PARTIAL
    if hook.get("stock") and not images_ok:
        return VERDICT_ABSENT
    return VERDICT_UNKNOWN


EXIT_OK = 0
"""patch-live 的退出码：补丁活着。"""

EXIT_VERIFY = 3
"""其余判读的退出码：校验未通过，不是程序失败。"""


def exit_code_for(verdict: str) -> int:
    """判读 → 进程退出码。

    patch-live 回 0；patch-absent / patch-partial / hook-unknown 一律回 3——
    相机没坏，是「三处比对没通过」，与离线校验失败的语义一致。

    Args:
        verdict: check() 给出的判读。

    Returns:
        0 或 3。
    """
    return EXIT_OK if verdict == VERDICT_LIVE else EXIT_VERIFY


def check(ram_session: Any) -> Dict[str, Any]:
    """只读比对钩子、loader、wrapper 三处。

    Args:
        ram_session: RamSession（只要有 read(addr, length) -> bytes）。

    Returns:
        {"rows": [...], "ok": bool, "verdict": str, "live": bool}。
    """
    rows: List[Dict[str, Any]] = []
    base, length, offset = read_window()
    address = hook_address()
    want = expected_hook()
    window = bytes(ram_session.read(base, length))
    got = window[offset:offset + HOOK_BYTES]
    rows.append({
        "name": "hook",
        "address": "0x%08X" % address,
        "bytes": HOOK_BYTES,
        "expect": want.hex(),
        "actual": got.hex(),
        "sha256": _sha(want),
        "actual_sha256": _sha(got),
        "ok": got == want,
        "stock": got == core.HOOK_ORIGINAL_BYTES,
        "read_base": "0x%08X" % base,
        "read_bytes": length,
        "offset": offset,
    })
    for name in ("loader", "wrapper"):
        address, data = expected_images()[name]
        actual = bytes(ram_session.read(address, len(data)))
        rows.append({
            "name": name,
            "address": "0x%08X" % address,
            "bytes": len(data),
            "expect": _sha(data),
            "actual": _sha(actual),
            "sha256": _sha(data),
            "actual_sha256": _sha(actual),
            "ok": actual == data,
            "stock": False,
        })
    verdict = verdict_of(rows)
    return {
        "rows": rows,
        "ok": all(row["ok"] for row in rows),
        "verdict": verdict,
        "live": verdict == VERDICT_LIVE,
    }
