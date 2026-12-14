# -*- coding: utf-8 -*-
"""chain -- 把 wrapper 与 loader 装进 RAM，并接好 HOOK 的分派分支。

为什么要三步而不是一步：实测发现只写 HOOK 那 4 个字节（ram.Patch 干的事）没有
任何效果——分支跳过去，落地地址 0x11E5AA900 是一片 FF，等于跳进空白。真正的
分派链是三段：

    HOOK 0x11CA5E4C4   →  4 字节 bl    →  WRAPPER 0x11E5AA900（136 B）
    WRAPPER            →  blr 立即数    →  LOADER  0x11E5AA400（944 B）
    LOADER             →  读卡上模块     →  执行它的 body

所以「激活」= 装 wrapper + 装 loader + 写分支，三者缺一不可。

两个 blob 都是原厂字节，来自 archive/legacy-reference/card/，不进版本库产物，
只在这里被读进 RAM。loader 内部会自己去找卡上的 S9AUTO.BIN 并校验它的
magic / tag / len / FNV，所以卡必须先摆好，再激活。
"""
from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from . import core, ram

__all__ = ["BLOB_DIR", "WRAPPER_BLOB", "LOADER_BLOB", "ChainError",
           "load_blob", "blob_sha256", "chain_images", "plan_chain",
           "activate_chain", "restore_chain"]

BLOB_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(
        __file__)))),
    "archive", "legacy-reference", "card")
"""原厂 blob 所在目录（只读参考材料）。"""

WRAPPER_BLOB = "fw21-wrapper.bin"
LOADER_BLOB = "fw21-loader.bin"

WRAPPER_BYTES = 136
LOADER_BYTES = 944


class ChainError(core.PatchError):
    """装链失败。"""


def _path(name: str) -> str:
    """拼出 blob 的绝对路径。

    Args:
        name: 文件名。

    Returns:
        绝对路径。
    """
    return os.path.join(BLOB_DIR, name)


def load_blob(name: str, expected: Optional[int] = None) -> bytes:
    """读一个原厂 blob。

    Args:
        name: 文件名。
        expected: 期望字节数；给了就必须严格相等。

    Returns:
        blob 字节。

    Raises:
        ChainError: 文件不存在或长度不符。
    """
    path = _path(name)
    if not os.path.isfile(path):
        raise ChainError("缺少 blob：%s" % path)
    with open(path, "rb") as handle:
        data = handle.read()
    if expected is not None and len(data) != expected:
        raise ChainError("%s 字节数 %d，期望 %d" % (name, len(data), expected))
    return data


def blob_sha256(name: str) -> str:
    """blob 的内容指纹。

    Args:
        name: 文件名。

    Returns:
        sha256 十六进制串。
    """
    return hashlib.sha256(load_blob(name)).hexdigest()


def chain_images() -> Dict[str, Any]:
    """取两段要写进 RAM 的镜像。

    Returns:
        {"wrapper": (addr, data), "loader": (addr, data)}。

    Raises:
        ChainError: blob 缺失或长度不符。
    """
    return {
        "wrapper": (core.HOOK_CHAIN.wrapper,
                    load_blob(WRAPPER_BLOB, WRAPPER_BYTES)),
        "loader": (core.HOOK_CHAIN.loader,
                   load_blob(LOADER_BLOB, LOADER_BYTES)),
    }


def hook_write_base() -> int:
    """HOOK 的写窗口基址：被改的那条 bl 落在它的后半。

    RamSession 读写都要求地址 8 字节对齐，而 HOOK_CHAIN.hook（0x11CA5E4C4）不是，
    所以写窗口取它所在的那条 qword，只改后半那 4 字节。

    Returns:
        0x11CA5E4C0。
    """
    return core.HOOK_CHAIN.hook - (core.HOOK_CHAIN.hook % 8)


def plan_chain() -> List[Dict[str, Any]]:
    """列出会写哪些区段（只报告，不写）。

    Returns:
        每项的地址、字节数、指纹。
    """
    rows: List[Dict[str, Any]] = []
    for name in ("wrapper", "loader"):
        address, data = chain_images()[name]
        rows.append({
            "name": name,
            "address": "0x%08X" % address,
            "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
        })
    rows.append({
        "name": "hook",
        "address": "0x%08X" % hook_write_base(),
        "bytes": 8,
        "site": "0x%08X" % core.HOOK_CHAIN.hook,
        "sha256": core.BL_HOOK_TO_WRAPPER.hex(),
    })
    return rows


def activate_chain(session: Any, tag: str = "chain") -> Dict[str, Any]:
    """把 wrapper、loader 与 HOOK 分支一并装上。

    写入顺序是 \u201c先挂分支，再补代码\u201d，这一点是踩过坑才定下来的：

    相机在我们改完 RAM 后会把 HOOK 那一处用 flash 里的原厂镜像覆盖回来
    （实测：写完好使，只要走一次正常开机 + 按方向键，HOOK 又变回
    c4010094d3e9ff97）。反过来，代码段（0x11E5AA900 / 0x11E5AA400）
    不会被覆盖。所以顺序必须是：

        1. 先写 HOOK 的 bl 分支
        2. 紧接着写 wrapper
        3. 再写 loader

    这样即便第 1 步之后被覆盖，第 2、3 步一做，分支已经把我们领到
    已经就位的代码上；而先写代码再挂分支，则会得到一个「代码在、
    分支没了」的空窗，必须再补一次分支才算完。

    Args:
        session: 已打开的会话。
        tag: 日志标签。

    Returns:
        {"hook": ..., "hook_before": ..., "wrapper": ..., "loader": ...}。

    Raises:
        ChainError: 会话没有 RAM 通道或写入失败。
    """
    ram_session = session.require_ram()
    images = chain_images()
    results: Dict[str, Any] = {}

    hook_base = hook_write_base()
    offset = core.HOOK_CHAIN.hook - hook_base
    patch = ram.Patch(name="%s-hook" % tag)
    original = ram_session.read(hook_base, 8)
    patched = (original[:offset] + core.BL_HOOK_TO_WRAPPER
               + original[offset + 4:])
    patch.add_bytes(hook_base, patched, old=original)
    applied = ram_session.apply(patch)
    if not getattr(applied, "matches", True):
        raise ChainError("HOOK 回读不一致：0x%08X" % hook_base)
    results["hook"] = applied
    results["hook_before"] = original

    for name in ("wrapper", "loader"):
        address, data = images[name]
        padded = data + bytes((8 - len(data) % 8) % 8)
        readback = ram_session.write(address, padded, verify=True)
        if not getattr(readback, "matches", True):
            raise ChainError("%s 回读不一致：0x%08X" % (name, address))
        results[name] = readback
    return results


def restore_chain(session: Any, original_hook: bytes) -> Dict[str, Any]:
    """把 HOOK 处的 8 字节还原成调用方给的原值。

    Args:
        session: 已打开的会话。
        original_hook: 8 字节原值（activate_chain 返回的 hook_before）。

    Returns:
        {"hook": 回读结果}。

    Raises:
        ChainError: 长度不对或写入失败。
    """
    if len(original_hook) != 8:
        raise ChainError("原值必须是 8 字节，实际 %d" % len(original_hook))
    ram_session = session.require_ram()
    hook_base = hook_write_base()
    readback = ram_session.write(hook_base, original_hook, verify=True)
    if not getattr(readback, "matches", True):
        raise ChainError("HOOK 还原回读不一致")
    return {"hook": readback}

def pointer_snapshot(session: Any) -> bytes:
    """读分派指针槽的 8 字节。

    这是整条「改指针」路线唯一需要动的地方：原厂 S9AUTO 也是改这里
    （body 0x058c），而不是去 hook 某个函数。

    Args:
        session: 已打开的会话。

    Returns:
        8 字节原值。
    """
    slot = core.HOOK_CHAIN.pointer
    data = session.link.dq_bytes(slot, core.POINTER_SLOT_BYTES)
    if len(data) != core.POINTER_SLOT_BYTES:
        raise ChainError("指针槽只读到 %d 字节，要 %d"
                         % (len(data), core.POINTER_SLOT_BYTES))
    return data


def pointer_is_stock(session: Any) -> bool:
    """指针槽是否还是原厂值。

    Args:
        session: 已打开的会话。

    Returns:
        与原厂值一致时 True。
    """
    return pointer_snapshot(session) == core.POINTER_STOCK_BYTES


def set_pointer(session: Any, target: int, verify: bool = True) -> Dict[str, Any]:
    """把分派指针改成 target，可选回读校验。

    Args:
        session: 已打开的会话。
        target: 新的 64 位目标地址。
        verify: 写完是否回读。

    Returns:
        {"before": 原 8 字节, "after": 新 8 字节, "target": 目标}。

    Raises:
        ChainError: 目标不在可执行 RAM 窗口内，或回读不符。
    """
    if not core.RAM_WINDOW_LO <= target <= core.RAM_WINDOW_HI:
        raise ChainError("指针目标 0x%X 越出 RAM 窗口" % target)
    if target % 4:
        raise ChainError("指针目标 0x%X 不是 4 字节对齐" % target)
    slot = core.HOOK_CHAIN.pointer
    before = pointer_snapshot(session)
    payload = int(target).to_bytes(8, "little")
    session.link.eq_bytes(slot, payload)
    if verify:
        after = pointer_snapshot(session)
        if after != payload:
            raise ChainError("指针回读不符：写入 %s 读到 %s"
                             % (payload.hex(), after.hex()))
    else:
        after = payload
    return {"before": before, "after": after, "target": target}


def restore_pointer(session: Any) -> Dict[str, Any]:
    """把分派指针写回原厂值。

    Args:
        session: 已打开的会话。

    Returns:
        同 set_pointer。
    """
    return set_pointer(session, core.POINTER_STOCK_WORD)
