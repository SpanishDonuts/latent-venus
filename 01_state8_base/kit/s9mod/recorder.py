# -*- coding: utf-8 -*-
"""recorder -- 串口往返录制与严格回放。

录制的目的只有一个：把真机上跑过一次的会话变成可反复重跑的离线证据。
RecordingTransport 包在真 transport 外面只做透传 + 记账；ReplayTransport
按录制顺序把应答喂回去，命令对不上立即抛 ReplayMismatch，让测试快速失败
而不是悄悄跑出一份看似成功的结果。

fixture 是 JSON，schema 固定为 {"schema": 1, "meta": {...}, "exchanges": [...]}。
exchanges 每行至少含 index / command / sent_hex / received_hex；
received_hex 允许为空（相机沉默本身就是证据）。
"""
from __future__ import annotations

import datetime
import hashlib
import json
import time
from typing import Any, Dict, Iterable, List, Optional, Sequence

__all__ = [
    "FIXTURE_SCHEMA",
    "CR",
    "TrailingSend",
    "ReplayMismatch",
    "RecordingTransport",
    "ReplayTransport",
    "LinkTransport",
    "build_fixture",
    "write_fixture",
    "load_fixture",
    "fixture_digest",
    "now_iso",
]

FIXTURE_SCHEMA = 1
"""Fixture 文件格式版本。读入时严格比对，不同版本直接拒绝。"""

CR = b"\r"
"""命令终止符。控制台只认裸回车，不认 CRLF。"""


def now_iso() -> str:
    """带时区的当前时间，精确到秒。

    Returns:
        形如 2026-12-12T15:56:00+08:00 的字符串。
    """
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


class TrailingSend(Exception):
    """录制结束时仍有未以回车终止的残留发送。"""


class ReplayMismatch(IOError):
    """回放时发送的命令与录制序列不一致。

    Attributes:
        index: 出现分歧的 exchange 序号。
        expected: 录制里该序号应有的命令。
        actual: 本次实际发出的命令。
    """

    def __init__(self, index: int, expected: str, actual: str) -> None:
        self.index = index
        self.expected = expected
        self.actual = actual
        IOError.__init__(
            self,
            "回放分歧 #%d：录制为 %r，实际发出 %r" % (index, expected, actual))


class RecordingTransport(object):
    """透明代理：把每次命令-应答往返记成一条 exchange。

    一次往返以「发送以回车结尾」为界。相机沉默（读到空）也记一条，因为沉默
    本身就是证据：它说明某条命令在该固件上不答。

    Attributes:
        inner: 被包裹的真实 transport。
        exchanges: 已完成的往返，按发生顺序。
        errors: 录制期异常。
    """

    def __init__(self, inner: Any, sink: Optional[List[Dict[str, Any]]] = None) -> None:
        """包住真实 transport。

        Args:
            inner: 具备 write/read/discard/close 的对象。
            sink: 复用已有的 exchanges 列表；省略则新建。
        """
        self.inner = inner
        self.exchanges: List[Dict[str, Any]] = [] if sink is None else sink
        self.errors: List[Dict[str, Any]] = []
        self.current: Optional[Dict[str, Any]] = None
        self._pending = bytearray()

    def _open(self, sent: bytes) -> None:
        """开一条新往返记录。"""
        self.current = {
            "index": len(self.exchanges),
            "command": sent.decode("latin-1").strip(),
            "t_start": now_iso(),
            "t0": time.time(),
            "sent_hex": sent.hex(),
            "received_hex": "",
        }

    def _close(self) -> None:
        """收一条往返：补上耗时与解码文本。"""
        row = self.current
        self.current = None
        if row is None:
            return
        row["t_end"] = now_iso()
        row["elapsed_s"] = round(time.time() - row.pop("t0", time.time()), 3)
        row["received_text"] = bytes.fromhex(row["received_hex"]).decode("latin-1")
        self.exchanges.append(row)

    def finish(self) -> List[Dict[str, Any]]:
        """收尾并返回全部往返。

        相机不回话的往返也在这里收口：沉默本身就是证据，不该留在 current 里丢掉。

        Returns:
            完整 exchanges 列表。

        Raises:
            TrailingSend: 存在未以回车终止的残留发送。
        """
        if self._pending:
            leftover = bytes(self._pending)
            self._pending = bytearray()
            self._close()
            raise TrailingSend(
                "录制结束前有 %d 字节未以回车终止：%s"
                % (len(leftover), leftover.hex()))
        self._close()
        return self.exchanges

    def write(self, data: Any) -> int:
        """透传写入，并在回车处切分往返。"""
        payload = bytes(data)
        if payload.endswith(CR):
            sent = bytes(self._pending + payload)
            self._pending = bytearray()
            self._close()
            self._open(sent)
            written = self.inner.write(data)
            return written
        self._pending += payload
        return self.inner.write(data)

    def read(self, timeout: float = 0.25) -> bytes:
        """透传读取，并把收到的字节累计进当前往返。"""
        chunk = self.inner.read(timeout)
        if chunk and self.current is not None:
            self.current["received_hex"] += bytes(chunk).hex()
        return chunk

    def open(self) -> None:
        """透传打开；重复打开必须无害。"""
        opener = getattr(self.inner, "open", None)
        if opener is not None:
            return opener()
        return None

    def discard(self) -> None:
        """清接收缓冲；后端只提供 reset_input_buffer 时退而用之。"""
        inner = self.inner
        if hasattr(inner, "discard"):
            return inner.discard()
        if hasattr(inner, "reset_input_buffer"):
            return inner.reset_input_buffer()
        return None

    def close(self) -> None:
        """透传关闭。"""
        return self.inner.close()

    def __repr__(self) -> str:
        return "<RecordingTransport %d 条往返>" % len(self.exchanges)



class LinkTransport(object):
    """把「命令级」链接伪装成「字节级」transport，供录制层包裹。

    FakeCamera 这种对象是按命令应答的，没有 write/read 的字节流语义。录制与回放
    需要一个字节级边界才能切分往返，因此这里做一次转接：write 把整条命令交给
    command()，read 把应答文本按 UTF-8 折成字节一次性吐出。

    Attributes:
        link: 具备 command(text) 的链接对象。
        encoding: 应答文本的编码，默认 UTF-8。
        _buffer: 待读出的字节。
    """

    def __init__(self, link, encoding="utf-8"):
        """包住按命令应答的链接。

        Args:
            link: FakeCamera 或任何提供 command(text) 的对象。
            encoding: 应答编码。
        """
        self.link = link
        self.encoding = encoding
        self._buffer = bytearray()
        self.sent = []

    def open(self):
        """透传打开。"""
        opener = getattr(self.link, "open", None)
        if opener is not None:
            return opener()
        return None

    def close(self):
        """透传关闭。"""
        return None

    def write(self, data):
        """把一条以回车结尾的命令交给底层链接。"""
        payload = bytes(data).decode("latin-1")
        if not payload.endswith("\r"):
            return len(data)
        self.sent.append(payload.strip())
        try:
            reply = self.link.command(payload.strip())
        except Exception as exc:  # 模拟器拒绝也照实记录
            reply = ""
            self.last_error = exc
        self._buffer = bytearray((reply or "").encode(self.encoding))
        return len(data)

    def read(self, timeout=0.25):
        """把整条应答一次性吐出。"""
        if not self._buffer:
            return b""
        chunk = bytes(self._buffer)
        self._buffer = bytearray()
        return chunk

    def discard(self):
        """丢弃未读应答。"""
        self._buffer = bytearray()

    def flush(self):
        """无操作。"""


class ReplayTransport(object):
    """按录制顺序回放应答。

    strict=True 时命令内容对不上立即抛 ReplayMismatch；strict=False 时记进
    mismatches 并返回空应答，用于调查性回放。

    Attributes:
        exchanges: 被回放的往返列表。
        strict: 是否严格匹配。
        cursor: 下一条待回放的序号。
        mismatches: 宽松模式下的分歧记录。
        unknown: 录制里没有的多余命令。
    """

    def __init__(self, exchanges: Sequence[Dict[str, Any]],
                 strict: bool = True) -> None:
        """准备回放。

        Args:
            exchanges: 已录制的往返。
            strict: 命令不符时是否抛错。
        """
        self.exchanges = list(exchanges)
        self.strict = strict
        self.cursor = 0
        self.mismatches: List[Dict[str, Any]] = []
        self.unknown: List[str] = []
        self._buffer = bytearray()

    def write(self, data: Any) -> int:
        """接收一条命令，并把对应应答装进读缓冲。"""
        payload = bytes(data)
        if not payload.endswith(CR):
            return len(payload)
        command = payload.decode("latin-1").strip()
        if self.cursor >= len(self.exchanges):
            self.unknown.append(command)
            if self.strict:
                raise ReplayMismatch(len(self.exchanges), "(录制已结束)", command)
            self._buffer.clear()
            return len(payload)
        row = self.exchanges[self.cursor]
        expected = row.get("command", "")
        if command != expected:
            self.mismatches.append(
                {"index": self.cursor, "expected": expected, "actual": command})
            if self.strict:
                raise ReplayMismatch(self.cursor, expected, command)
        self.cursor += 1
        self._buffer = bytearray(bytes.fromhex(row.get("received_hex", "")))
        return len(payload)

    def read(self, timeout: float = 0.25) -> bytes:
        """把预置应答一次性吐出，吐完返回空。"""
        if not self._buffer:
            return b""
        chunk = bytes(self._buffer)
        self._buffer = bytearray()
        return chunk

    def open(self) -> None:
        """无操作；回放不需要真端口。"""

    def discard(self) -> None:
        """丢弃尚未读走的应答字节。"""
        self._buffer = bytearray()

    def close(self) -> None:
        """无操作；保留协议形状。"""

    def __repr__(self) -> str:
        return "<ReplayTransport %d/%d>" % (self.cursor, len(self.exchanges))


def build_fixture(exchanges: Sequence[Dict[str, Any]],
                  meta: Optional[Dict[str, Any]] = None,
                  errors: Optional[Iterable[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """组装一份 fixture 字典。

    Args:
        exchanges: 往返列表。
        meta: 会话级事实（端口、机型、固件、指纹、命令名）。
        errors: 录制期异常。

    Returns:
        可直接 json.dump 的字典，schema 固定为 FIXTURE_SCHEMA。
    """
    rows: List[Dict[str, Any]] = []
    for index, row in enumerate(exchanges):
        item = dict(row)
        item["index"] = index
        rows.append(item)
    body: Dict[str, Any] = {
        "schema": FIXTURE_SCHEMA,
        "meta": dict(meta or {}),
        "exchanges": rows,
        "errors": list(errors or []),
    }
    body["meta"]["recorded_at"] = body["meta"].get("recorded_at") or now_iso()
    body["meta"]["exchange_count"] = len(rows)
    return body


def write_fixture(path: str, exchanges: Sequence[Dict[str, Any]],
                  meta: Optional[Dict[str, Any]] = None,
                  errors: Optional[Iterable[Dict[str, Any]]] = None) -> str:
    """把 fixture 写成 UTF-8 JSON 文件。

    Args:
        path: 目标路径。
        exchanges: 往返列表。
        meta: 会话级事实。
        errors: 录制期异常。

    Returns:
        写入的路径。
    """
    body = build_fixture(exchanges, meta=meta, errors=errors)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(body, handle, ensure_ascii=False, indent=1, sort_keys=False)
        handle.write("\n")
    return path


def load_fixture(path: str) -> Dict[str, Any]:
    """读取并校验 fixture。

    Args:
        path: fixture 路径。

    Returns:
        校验通过的字典。

    Raises:
        ValueError: schema 不符或缺少 exchanges。
    """
    with open(path, "r", encoding="utf-8") as handle:
        body = json.load(handle)
    schema = body.get("schema")
    if schema != FIXTURE_SCHEMA:
        raise ValueError(
            "fixture schema 为 %r，本工具只接受 %d" % (schema, FIXTURE_SCHEMA))
    if not isinstance(body.get("exchanges"), list):
        raise ValueError("fixture 缺少 exchanges 列表")
    return body


def fixture_digest(body: Dict[str, Any]) -> str:
    """对 fixture 的 exchanges 段取 sha256，作为可引用的稳定标识。

    Args:
        body: load_fixture 的返回值。

    Returns:
        小写十六进制 sha256。
    """
    payload = json.dumps(body.get("exchanges", []), ensure_ascii=False,
                         sort_keys=True).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()
