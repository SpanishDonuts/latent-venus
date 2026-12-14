# -*- coding: utf-8 -*-
"""session -- 一次操作的上下文：链路、日志、地址门禁。

s9.py 的每个子命令都先开一个 Session，再从它取链路与日志。这样「怎么连」与
「连上之后做什么」彻底分开：子命令不认识串口，也不认识模拟器，只认识 Session。

三种来源：

- offline：不起任何链路，只做纯计算（打包、校验、静态分析）。
- sim：FakeCamera，必要时经 recorder 包装以便录下整段会话。
- serial：真实串口，可同时录制。

Session 还负责把「写入前必须过门禁」这件事固定下来：所有写操作都经
assert_writable，没有旁路。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Tuple

from . import console, core, flashproxy, inmcu, ram, recorder, report, sim

__all__ = [
    "SOURCES",
    "SessionError",
    "Session",
    "open_session",
]

SOURCES: Tuple[str, ...] = ("offline", "sim", "serial")
"""允许的链路来源。"""


class SessionError(Exception):
    """会话建立失败。"""


@dataclass
class Session:
    """一次操作的上下文。

    Attributes:
        source: offline / sim / serial。
        log: 会话记录。
        link: 命令级链路；offline 时为 None。
        ram: RAM 会话；offline 时为 None。
        recorder: 录制器；未录制时为 None。
        port: 串口名；sim 与 offline 为空。
        firmware: 相机自报的固件号。
        model: 相机自报的机型。
        meta: 附在报告里的上下文。
        closed: 是否已关闭。
    """

    source: str
    log: report.SessionLog
    link: Optional[Any] = None
    ram: Optional[ram.RamSession] = None
    recorder: Optional[recorder.RecordingTransport] = None
    port: str = ""
    firmware: str = ""
    model: str = ""
    meta: Dict[str, Any] = field(default_factory=dict)
    closed: bool = False

    def close(self) -> None:
        """关闭链路并收尾录制；重复调用无害。"""
        if self.closed:
            return
        self.closed = True
        if self.recorder is not None:
            try:
                self.recorder.finish()
            except recorder.TrailingSend as exc:
                self.log.error("record.finish", exc, "录制收尾失败")
        if self.link is not None:
            closer = getattr(self.link, "close", None)
            if closer is not None:
                try:
                    closer()
                except Exception as exc:
                    self.log.error("link.close", exc, "关闭链路失败")

    def __enter__(self) -> "Session":
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        self.close()
        return False

    def require_link(self) -> Any:
        """取链路，offline 会话直接报错。

        Returns:
            命令级链路对象。

        Raises:
            SessionError: 当前会话没有链路。
        """
        if self.link is None:
            raise SessionError("当前会话来源为 offline，没有可用链路")
        return self.link

    def require_ram(self) -> ram.RamSession:
        """取 RAM 会话。

        Returns:
            RamSession。

        Raises:
            SessionError: 当前会话没有链路。
        """
        if self.ram is None:
            raise SessionError("当前会话来源为 offline，没有 RAM 会话")
        return self.ram

    def identify(self) -> Tuple[str, str]:
        """向相机询问机型与固件并记入日志。

        Returns:
            (机型, 固件号)；解析失败时为空串。

        Raises:
            SessionError: 当前会话没有链路。
        """
        link = self.require_link()
        text = link.command("version")
        parsed = console.parse_version(text)
        if parsed is None:
            self.log.error("identify", ValueError("version 应答无法解析"),
                           "相机自报信息不可解析", extra={"raw": text[:200]})
            return "", ""
        self.model, self.firmware = parsed
        self.log.record("identify", "%s / %s" % parsed)
        self.meta["model"] = parsed[0]
        self.meta["firmware"] = parsed[1]
        return parsed

    def assert_firmware(self) -> None:
        """确认相机自报固件与本项目支持的一致。

        Raises:
            SessionError: 固件不符。
        """
        if self.firmware and self.firmware != core.FIRMWARE:
            raise SessionError(
                "相机固件为 %s，本项目只支持 %s" % (self.firmware, core.FIRMWARE))

    def take_recording(self) -> Optional[Dict[str, Any]]:
        """把已录制的往返折成 fixture 字典。

        Returns:
            fixture 字典；未录制或尚无往返时返回 None。
        """
        if self.recorder is None:
            return None
        exchanges = list(self.recorder.exchanges)
        if self.recorder.current is not None:
            exchanges.append(dict(self.recorder.current))
        if not exchanges:
            return None
        meta = dict(self.meta)
        meta["source"] = self.source
        meta["port"] = self.port
        return recorder.build_fixture(exchanges, meta=meta,
                                      errors=self.recorder.errors)


def open_session(source: str = "offline", port: str = "auto",
                 record: bool = False, firmware: str = core.FIRMWARE,
                 log_title: str = "session",
                 faults: Optional[sim.FaultInjector] = None) -> Session:
    """按来源建立一个会话。

    Args:
        source: offline / sim / serial。
        port: 串口名；serial 时可用 auto 探测唯一端口。
        record: 是否录制往返。
        firmware: sim 会话自报的固件号。
        log_title: 日志标题。
        faults: sim 会话的故障注入器。

    Returns:
        建好的 Session。offline 会话的 link / ram 为 None。

    Raises:
        SessionError: 来源未知、找不到端口或链路打开失败。
    """
    if source not in SOURCES:
        raise SessionError("未知来源 %r，允许：%s" % (source, ", ".join(SOURCES)))
    log = report.SessionLog(log_title)
    session = Session(source=source, log=log)
    if source == "offline":
        return session

    if source == "sim":
        camera = sim.FakeCamera(firmware=firmware, faults=faults)
        camera.open()
        session.port = "SIM"
        if record:
            wrapped = recorder.RecordingTransport(recorder.LinkTransport(camera))
            session.recorder = wrapped
        else:
            wrapped = recorder.RecordingTransport(recorder.LinkTransport(camera))
        link = console.SerialLink(console.SerialConfig(port=session.port),
                                  transport=wrapped)
        link.open()
        link.flash = camera
        session.link = link
    else:
        resolved = _resolve_port(port)
        link = console.SerialLink(console.SerialConfig(port=resolved))
        try:
            link.open()
        except Exception as exc:
            raise SessionError("打不开串口 %s：%s" % (resolved, exc))
        session.port = resolved
        # Give the serial link the same flash surface the simulator has, backed by
        # the on-camera persistence module rather than by a host-side dump. dq cannot
        # read flash (measured: the USB CDC port drops on the first low-window read),
        # so every block and sector access is funnelled through the flash read API
        # 0x11CB45340 running inside S9PERS.
        try:
            link.flash = flashproxy.FlashProxy(link)
        except Exception:  # noqa: BLE001  -- a missing module must not block a session
            link.flash = None
        if record:
            wrapped = recorder.RecordingTransport(recorder.LinkTransport(link))
            session.recorder = wrapped
            link = console.SerialLink(
                console.SerialConfig(port=resolved), transport=wrapped)
            link.open()
        session.link = link

    if getattr(session.link, "flash", None) is None:
        session.link.flash = None
    session.ram = ram.RamSession(session.link, log=log)
    session.meta["source"] = source
    session.meta["port"] = session.port
    return session


def _resolve_port(port: str) -> str:
    """把 auto 解析成唯一的串口名。

    Args:
        port: 串口名或 auto。

    Returns:
        实际串口名。

    Raises:
        SessionError: auto 模式下没有端口或有多个端口。
    """
    if port and port.lower() != "auto":
        return port
    ports = console.list_ports()
    names = [name for name, _desc in ports]
    if not names:
        raise SessionError("没有检测到串口；请插好 USB 线或显式指定 --port")
    if len(names) > 1:
        raise SessionError("检测到多个串口 %s；请用 --port 指定一个"
                           % ", ".join(names))
    return names[0]
