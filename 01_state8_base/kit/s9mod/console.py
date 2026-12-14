# -*- coding: utf-8 -*-
"""console -- unified transport layer.

Two backends, one semantic: pyserial when the host has it, otherwise a pure-ctypes
Win32 implementation. No third-party dependency is required either way.

Every command passes a whitelist. A real-hardware constraint drives the design:
the camera console takes exactly one command per line and silently drops
multi-line batches, and the first command after connect or idle loses its first
byte. So sync() burns bare CRs before traffic and every command is echo-checked.

dq replies print one line per 16 bytes: addr:qword0 qword1, both rendered as
hexadecimal NUMBERS, so read-back repacks them little-endian.
"""
from __future__ import annotations

import ctypes
import re
import sys
import threading
import time
from dataclasses import dataclass
from typing import Callable, List, Optional, Tuple

from . import core

__all__ = [
    "ALLOWED_COMMANDS",
    "CommandRejected",
    "ConsoleError",
    "ConsoleStats",
    "ConsoleTimeout",
    "EchoMismatch",
    "SerialConfig",
    "Transport",
    "Win32Transport",
    "PyserialTransport",
    "open_transport",
    "list_ports",
    "SerialLink",
    "DUMP_RE",
    "NATIVE_RESULT_RE",
    "VERSION_RE",
    "parse_dump",
    "parse_native_result",
    "parse_version",
]

DUMP_RE = re.compile(r"([0-9A-Fa-f]{16}):\s*([0-9A-Fa-f]{16})\s+([0-9A-Fa-f]{16})")
"""One dq reply line: address, qword0, qword1, all hexadecimal NUMBERS."""

NATIVE_RESULT_RE = re.compile(r"S9_NATIVE_RESULT_(-?[0-9]+)")
"""Native-call return code echoed by the console."""

VERSION_RE = re.compile(r"Modelname\s*:\s*(\S+).*?Version\s*:\s*(\S+)", re.S)
"""version reply: model name then firmware version, in that order."""

MODEL_RE = re.compile(r"Modelname\s*:\s*(\S+)")
"""Model line on its own. The real reply puts Version before Modelname, so the
two fields are matched independently rather than with one ordered regex."""

FIRMWARE_RE = re.compile(r"Version\s*:\s*(\d[0-9A-Za-z._-]*)")
"""Firmware version. Deliberately unanchored: on hardware the field sits on its
own line inside the carriage-return reply, while the simulator emits the same
fields space-separated, so an anchor would only work on one of them."""

ALLOWED_COMMANDS: Tuple[str, ...] = (
    "dq",
    "eq",
    "echo",
    "avio_lut_read_test",
    "sx",
    "rx",
    "version",
    "se",
    "read_ow",
    "write_ow",
)
"""Console command whitelist. First token is matched exactly."""


class ConsoleError(Exception):
    """Base class for transport failures."""


class ConsoleTimeout(ConsoleError):
    """No byte arrived inside the budget."""


class EchoMismatch(ConsoleError):
    """Reply prefix does not match the command just sent: the link is desynced."""


class CommandRejected(ConsoleError):
    """Command is not on the whitelist."""


def list_ports() -> List[Tuple[str, str]]:
    """Enumerate this host serial ports as (port, device description).

    Read-only registry lookup; it never opens a port, so a missing camera is not
    an error.

    Returns:
        [("COM3", "\\Device\\Serial0"), ...], or an empty list when enumeration
        is unavailable.
    """
    if not sys.platform.startswith("win"):
        return []
    try:
        import winreg  # type: ignore
    except ImportError:
        return []
    try:
        key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                             r"HARDWARE\DEVICEMAP\SERIALCOMM")
    except OSError:
        return []
    out: List[Tuple[str, str]] = []
    index = 0
    while True:
        try:
            name, value, _ = winreg.EnumValue(key, index)
        except OSError:
            break
        out.append((str(value), str(name)))
        index += 1
    return out


@dataclass(frozen=True)
class SerialConfig:
    """Serial parameters. 115200 8N1 with no flow control is this console.

    Attributes:
        port: Port name, for example COM3.
        baudrate: Line speed, 115200 by default.
        read_timeout: Per-read internal timeout in seconds.
        idle_gap: Silence that marks end-of-reply, in seconds.
    """

    port: str
    baudrate: int = 115200
    read_timeout: float = 2.0
    idle_gap: float = 0.25

    sync_rounds: int = 6
    sync_pause: float = 0.2


class Transport(object):
    """Backend abstraction. SerialLink depends on these five methods only.

    A backend read(timeout) means "collect what is available within timeout",
    not "block for timeout seconds".
    """

    port = ""

    def open(self) -> None:
        """Open the port. Calling it twice must be harmless."""
        raise NotImplementedError

    def close(self) -> None:
        """Close the port. Calling it twice must be safe."""
        raise NotImplementedError

    def write(self, data: object) -> int:
        """Write bytes; raise ConsoleError on failure instead of truncating."""
        raise NotImplementedError

    def read(self, timeout: float = 0.25) -> bytes:
        """Read available bytes, waiting at most timeout seconds."""
        raise NotImplementedError

    def discard(self) -> None:
        """Drop bytes still sitting in the receive buffer."""
        raise NotImplementedError


class _DCB(ctypes.Structure):
    """Win32 DCB body layout."""

    _fields_ = [
        ("DCBlength", ctypes.c_ulong),
        ("BaudRate", ctypes.c_ulong),
        ("fBinary", ctypes.c_ulong, 1),
        ("fParity", ctypes.c_ulong, 1),
        ("fOutxCtsFlow", ctypes.c_ulong, 1),
        ("fOutxDsrFlow", ctypes.c_ulong, 1),
        ("fDtrControl", ctypes.c_ulong, 2),
        ("fDsrSensitivity", ctypes.c_ulong, 1),
        ("fTXContinueOnXoff", ctypes.c_ulong, 1),
        ("fOutX", ctypes.c_ulong, 1),
        ("fInX", ctypes.c_ulong, 1),
        ("fErrorChar", ctypes.c_ulong, 1),
        ("fNull", ctypes.c_ulong, 1),
        ("fRtsControl", ctypes.c_ulong, 2),
        ("fAbortOnError", ctypes.c_ulong, 1),
        ("fDummy2", ctypes.c_ulong, 17),
        ("wReserved", ctypes.c_ushort),
        ("XonLim", ctypes.c_ushort),
        ("XoffLim", ctypes.c_ushort),
        ("ByteSize", ctypes.c_ubyte),
        ("Parity", ctypes.c_ubyte),
        ("StopBits", ctypes.c_ubyte),
        ("XonChar", ctypes.c_char),
        ("XoffChar", ctypes.c_char),
        ("ErrorChar", ctypes.c_char),
        ("EofChar", ctypes.c_char),
        ("EvtChar", ctypes.c_char),
        ("wReserved1", ctypes.c_ushort),
    ]


class _COMMTIMEOUTS(ctypes.Structure):
    """Win32 COMMTIMEOUTS; field order must match the system header."""

    _fields_ = [
        ("ReadIntervalTimeout", ctypes.c_ulong),
        ("ReadTotalTimeoutMultiplier", ctypes.c_ulong),
        ("ReadTotalTimeoutConstant", ctypes.c_ulong),
        ("WriteTotalTimeoutMultiplier", ctypes.c_ulong),
        ("WriteTotalTimeoutConstant", ctypes.c_ulong),
    ]

class PyserialTransport(Transport):
    """pyserial backend, chosen by open_transport only when import serial works."""

    def __init__(self, config: SerialConfig) -> None:
        """Create the backend without opening anything.

        Args:
            config: Serial parameters.
        """
        self.config = config
        self.port = config.port
        self._serial = None

    def open(self) -> None:
        """Open the port.

        Raises:
            ConsoleError: pyserial unavailable or the port did not open.
        """
        if self._serial is not None:
            return
        try:
            import serial  # type: ignore
        except ImportError as exc:
            raise ConsoleError("pyserial is not available") from exc
        try:
            self._serial = serial.Serial(
                self.port, self.config.baudrate,
                bytesize=8, parity="N", stopbits=1,
                timeout=self.config.read_timeout, write_timeout=2.0)
        except Exception as exc:
            raise ConsoleError("cannot open %s: %s" % (self.port, exc)) from exc

    def close(self) -> None:
        """Close the port. Repeat calls are safe."""
        if self._serial is None:
            return
        try:
            self._serial.close()
        except Exception:
            pass
        self._serial = None

    def write(self, data: object) -> int:
        """Write bytes.

        Args:
            data: str (encoded ASCII) or bytes.

        Returns:
            Number of bytes written.

        Raises:
            ConsoleError: Port closed or write failed.
        """
        if self._serial is None:
            raise ConsoleError("port %s is not open" % self.port)
        payload = data.encode("ascii", "replace") if isinstance(data, str) else bytes(data)  # type: ignore[arg-type]
        try:
            return int(self._serial.write(payload))
        except Exception as exc:
            raise ConsoleError("write failed: %s" % exc) from exc

    def read(self, timeout: float = 0.25) -> bytes:
        """Read available bytes within timeout seconds.

        Args:
            timeout: Budget in seconds.

        Returns:
            Bytes read.
        """
        if self._serial is None:
            raise ConsoleError("port %s is not open" % self.port)
        self._serial.timeout = max(0.01, timeout)
        try:
            waiting = int(getattr(self._serial, "in_waiting", 0) or 0)
        except Exception:
            waiting = 0
        try:
            return self._serial.read(waiting if waiting > 0 else 1)
        except Exception as exc:
            raise ConsoleError("read failed: %s" % exc) from exc

    def discard(self) -> None:
        """Reset the input buffer. A closed port makes this a no-op."""
        if self._serial is None:
            return
        try:
            self._serial.reset_input_buffer()
        except Exception:
            pass


def open_transport(config: SerialConfig) -> Transport:
    """Pick a backend: pyserial when installed, else Win32 ctypes.

    Args:
        config: Serial parameters.

    Returns:
        An unopened Transport.

    Raises:
        ConsoleError: Not Windows and pyserial is missing.

    Note:
        Failing loudly off-Windows is deliberate: better a clear error than a
        backend that pretends to work.
    """
    try:
        import serial  # noqa: F401  # type: ignore
    except ImportError:
        pass
    else:
        return PyserialTransport(config)
    if sys.platform.startswith("win"):
        return Win32Transport(config)
    raise ConsoleError(
        "no serial backend available on %s; install pyserial" % sys.platform)


def parse_dump(text: str, expected: int) -> bytes:
    """Turn a dq reply into little-endian bytes.

    Args:
        text: Console reply text.
        expected: Bytes wanted; must be a multiple of 16.

    Returns:
        Reconstructed bytes, exactly expected long.

    Raises:
        ConsoleError: Fewer 16-byte lines than needed.
    """
    out = bytearray()
    for match in DUMP_RE.finditer(text):
        out.extend(int(match.group(2), 16).to_bytes(8, "little"))
        out.extend(int(match.group(3), 16).to_bytes(8, "little"))
        if len(out) >= expected:
            break
    if len(out) < expected:
        raise ConsoleError("dq response too short: wanted %d bytes, parsed %d"
                           % (expected, len(out)))
    return bytes(out[:expected])


def parse_native_result(text: str) -> Optional[int]:
    """Extract the native-call return code from a reply.

    Args:
        text: Console reply text.

    Returns:
        The code, or None when it was not echoed.
    """
    match = NATIVE_RESULT_RE.search(text)
    return int(match.group(1)) if match else None


def parse_version(text: str) -> Optional[Tuple[str, str]]:
    """Extract (model, firmware) from a version reply.

    Args:
        text: Console reply text.

    Returns:
        (model, firmware), or None when unparsable.
    """
    model = MODEL_RE.search(text)
    firmware = FIRMWARE_RE.search(text)
    if model and firmware:
        return model.group(1), firmware.group(1)
    match = VERSION_RE.search(text)
    if not match:
        return None
    return match.group(1), match.group(2)


@dataclass
class ConsoleStats:
    """Session counters for the report layer.

    Attributes:
        commands: Commands sent.
        bytes_written: Bytes written.
        bytes_read: Bytes read back.
        errors: Failures observed.
    """

    commands: int = 0
    bytes_written: int = 0
    bytes_read: int = 0
    errors: int = 0

class SerialLink(object):
    """Serial console. Every RAM read and write goes through here.

    Not thread safe for concurrent callers; the internal lock only keeps a single
    command and its echo check from being interleaved.

    Attributes:
        config: Serial parameters.
        transport: Backend in use.
        trace: Optional spy callback receiving (direction, payload).
        stats: Session counters.
    """

    PROMPT = b">"

    def __init__(self, config: SerialConfig,
                 transport: Optional[Transport] = None,
                 trace: Optional[Callable[[str, str], None]] = None) -> None:
        """Create the link without opening the port.

        Args:
            config: Serial parameters.
            transport: Injectable backend; auto-selected when omitted.
            trace: Optional callback with signature trace(direction, payload).
        """
        self.config = config
        self.transport = transport if transport is not None else open_transport(config)
        self.trace = trace
        self.stats = ConsoleStats()
        self.flash: Optional[object] = None
        self._lock = threading.RLock()
        self._open = False

    def open(self) -> "SerialLink":
        """Open the port.

        Returns:
            self, for chaining.

        Raises:
            ConsoleError: The backend refused to open.
        """
        with self._lock:
            self.transport.open()
            self._open = True
        return self

    def close(self) -> None:
        """Close the port. Repeat calls are safe."""
        with self._lock:
            try:
                self.transport.close()
            finally:
                self._open = False

    def __enter__(self) -> "SerialLink":
        """Context entry, same as open()."""
        return self.open()

    def __exit__(self, exc_type, exc, tb) -> None:
        """Context exit, same as close()."""
        self.close()

    @property
    def is_open(self) -> bool:
        """Whether the port is open."""
        return self._open

    def send(self, text: str) -> int:
        """Send one command line plus carriage return.

        Args:
            text: Command text without the terminator.

        Returns:
            Bytes written.

        Raises:
            ConsoleError: Port closed or write failed.
        """
        if not self._open:
            raise ConsoleError("link is not open")
        payload = text.encode("ascii") + b"\r"
        with self._lock:
            try:
                written = self.transport.write(payload)
            except ConsoleError:
                self.stats.errors += 1
                raise
            self.stats.bytes_written += written
            self.stats.commands += 1
        self._emit("->", text)
        return written

    def read_until(self, needle: bytes = b">", timeout: float = 2.0,
                   idle_gap: Optional[float] = None,
                   limit: int = 1 << 18) -> bytes:
        """Read until the needle appears, the deadline passes, or the line goes quiet.

        Whichever comes first. The silence condition exists because the camera
        sometimes stops mid-prompt; waiting only for the needle would burn the whole
        timeout.

        Args:
            needle: Terminating byte sequence, prompt by default.
            timeout: Total budget in seconds.
            idle_gap: Silence that ends the read; config value when omitted.
            limit: Cap on bytes collected before raising.

        Returns:
            Raw bytes received.

        Raises:
            ConsoleTimeout: Budget expired with nothing read.
            ConsoleError: More than limit bytes arrived.
        """
        if not self._open:
            raise ConsoleError("link is not open")
        gap = self.config.idle_gap if idle_gap is None else idle_gap
        deadline = time.time() + max(0.0, timeout)
        last_rx = time.time()
        buffer = bytearray()
        while time.time() < deadline:
            chunk = self.transport.read(0.05)
            if chunk:
                buffer.extend(chunk)
                last_rx = time.time()
                if len(buffer) > limit:
                    raise ConsoleError("response exceeded %d bytes" % limit)
                if needle and needle in buffer:
                    break
            elif buffer and (time.time() - last_rx) >= gap:
                break
            else:
                time.sleep(0.005)
        self.stats.bytes_read += len(buffer)
        if not buffer:
            raise ConsoleTimeout("no response within %.2fs" % timeout)
        return bytes(buffer)

    @staticmethod
    def validate(command: str) -> str:
        """Check the whitelist and return the first token.

        Args:
            command: Full command text.

        Returns:
            The command name.

        Raises:
            CommandRejected: Empty command or not on the whitelist.
        """
        stripped = command.strip()
        head = stripped.split(" ")[0] if stripped else ""
        if not head:
            raise CommandRejected("empty command")
        if head not in ALLOWED_COMMANDS:
            raise CommandRejected(
                "command %r is not allowed (allowed: %s)"
                % (head, ", ".join(ALLOWED_COMMANDS)))
        return head

    def wait_echo(self, text: str, received: bytes) -> None:
        """Verify the reply starts with the command just sent.

        The camera echoes every command. A mismatch means the link is desynced,
        usually the lost-first-byte case right after connect; continuing would only
        widen the error, so raise and let the caller resync.

        Args:
            text: Command text just sent.
            received: Raw bytes received.

        Raises:
            EchoMismatch: The reply prefix does not carry the command.
        """
        text_head = received.decode("latin-1", "replace").lstrip("\r\n\x1b ").lstrip(">").lstrip("\r\n\x1b ")
        if text_head.startswith(text):
            return
        if text and text_head.startswith(text[1:]):
            # Lost-first-byte rescue: an echo that is a suffix of the command passes.
            return
        raise EchoMismatch("echo mismatch: sent %r, got %r"
                           % (text, text_head[:80].replace("\r", " ").replace("\n", " ")))

    def command(self, text: str, timeout: float = 2.0,
                expect_echo: bool = True) -> str:
        """Send one command and return its reply text.

        Args:
            text: Command text without the terminator; whitelisted first.
            timeout: Total read budget.
            expect_echo: Whether to verify the echo.

        Returns:
            Reply text decoded as latin-1.

        Raises:
            CommandRejected: Not on the whitelist.
            EchoMismatch: Echo did not match.
            ConsoleError: Read failed or timed out.
        """
        self.validate(text)
        self.send(text)
        data = self.read_until(timeout=timeout, idle_gap=self.config.idle_gap)
        if expect_echo:
            self.wait_echo(text, data)
        self._emit("<-", data.decode("latin-1", "replace"))
        return data.decode("latin-1", "replace")

    def drain(self, rounds: int = 6, pause: float = 0.2) -> bytes:
        """把串口上残留的字节吸干。

        真机和参照实现都撞过同一件事：上位机中途断线（或被 kill）之后，相机那一侧
        还卡在上一条命令的读循环里，此后它对新命令一律回 NAK 0x15，永远不会重新
        出现提示符。这是相机侧的状态，主机只能发射分隔符把它推出去——裸 CR 是一空
        行，相机会当成一条空命令收尾。

        所以每个命令入口都先吸一遍：收益是「不用拔插 USB 就能恢复」，代价是每条
        命令多几十毫秒。

        Args:
            rounds: 发几个裸 CR。
            pause: 每个 CR 之后等多久。

        Returns:
            吸到的原始字节（丢掉的残留，留着便于排查）。
        """
        seen = b""
        for _round in range(rounds):
            self.send("")
            try:
                seen += self.read_until(timeout=pause, idle_gap=pause / 2.0)
            except ConsoleError:
                pass
            time.sleep(pause)
        return seen

    def rescue(self, rounds: int = 8, pause: float = 0.35) -> bytes:
        """发一个换行把卡住的读循环推出去。

        为什么是换行不是回车：相机把裸 CR 当成「空命令行」，它自己不会走；
        真正起作用的是 LF——参照实现只发裸 CR 也能恢复，但这里实测八轮裸 CR
        之后相机仍在回 NAK，发一个 LF 才退出。这也解释了为什么回执是成串的
        0x15：每发一个字节相机就 NAK 一次，字节本身被吃掉了。

        Args:
            rounds: 最多发几轮。
            pause: 每轮之后的等待。

        Returns:
            吸到的残留字节。
        """
        seen = b""
        for _round in range(rounds):
            try:
                with self._lock:
                    self.transport.write(b"\n")
            except ConsoleError:
                break
            try:
                seen += self.read_until(timeout=pause, idle_gap=pause / 2.0)
            except ConsoleError:
                pass
            time.sleep(pause)
            if not seen.endswith(b"\x15"):
                break
        return seen

    def recover(self) -> bool:
        """把相机从「只回 NAK」的状态里捞出来，并验证提示符回来了。

        Returns:
            True 表示后续命令可以正常走。
        """
        self.drain(self.config.sync_rounds, self.config.sync_pause)
        self.rescue(self.config.sync_rounds, self.config.sync_pause)
        try:
            self.command("version", timeout=4.0)
            return True
        except ConsoleError:
            self.drain(self.config.sync_rounds, self.config.sync_pause)
            try:
                self.command("version", timeout=4.0)
                return True
            except ConsoleError:
                return False

    def sync(self, rounds: int = 3, pause: float = 0.3) -> None:
        """Absorb the banner and any stale prompt with bare carriage returns.

        Real-hardware behaviour: right after connect or after a long idle the first
        command loses its first byte. Sending blank lines consumes that state so the
        real command arrives whole.

        Args:
            rounds: Number of bare CRs.
            pause: Delay between them in seconds.
        """
        for _ in range(max(1, rounds)):
            try:
                self.transport.discard()
                self.transport.write(b"\r")
            except ConsoleError:
                pass
            time.sleep(max(0.0, pause))
        try:
            self.transport.discard()
        except ConsoleError:
            pass

    def identify(self, timeout: float = 2.0) -> Tuple[str, str]:
        """Read version and return (model, firmware).

        Args:
            timeout: Read budget.

        Returns:
            (model, firmware).

        Raises:
            ConsoleError: The reply carried no recognizable model/version pair.
        """
        text = self.command("version", timeout=timeout)
        parsed = parse_version(text)
        if parsed is None:
            raise ConsoleError("version response unparsable: %r" % text[:120])
        return parsed

    def dq_bytes(self, addr: int, length: int, timeout: float = 2.0) -> bytes:
        """Read bytes, rounding the transfer up to 16-byte steps.

        One dq covers two qwords, so the loop steps 16 bytes and the return value is
        trimmed to exactly length.

        Args:
            addr: Start address, 8-byte aligned.
            length: Bytes wanted, positive.
            timeout: Per-command budget.

        Returns:
            Exactly length bytes.

        Raises:
            ValueError: Bad arguments.
            ConsoleError: A reply did not parse into enough data.
        """
        if length <= 0:
            raise ValueError("length must be positive")
        if addr % 8 != 0:
            raise ValueError("address 0x%x is not 8-byte aligned" % addr)
        padded = (length + 15) // 16 * 16
        out = bytearray()
        offset = 0
        while offset < padded:
            span = min(16, padded - offset)
            start = addr + offset
            # Measured on hardware: dq takes ONE address and always returns the
            # 16 bytes at it. A second operand is rejected as "invalidate address
            # value.", so the span is decided by the caller, never by the command.
            text = self.command("dq %x" % start, timeout=timeout)
            out.extend(parse_dump(text, span))
            offset += span
        return bytes(out[:length])

    def dq_qwords(self, addr: int, count: int, timeout: float = 2.0) -> List[int]:
        """Read qwords as integers.

        Args:
            addr: Start address, 8-byte aligned.
            count: Number of qwords, positive.
            timeout: Per-command budget.

        Returns:
            Integer list of length count.

        Raises:
            ValueError: Bad arguments.
            ConsoleError: Reply did not parse.
        """
        if count <= 0:
            raise ValueError("count must be positive")
        raw = self.dq_bytes(addr, count * 8, timeout=timeout)
        return list(core.qwords(raw))

    def eq_qword(self, addr: int, value: int, timeout: float = 2.0) -> str:
        """Write one qword.

        Args:
            addr: Target address, 8-byte aligned.
            value: Qword value, truncated to unsigned 64-bit.
            timeout: Command budget.

        Returns:
            Reply text.

        Raises:
            ValueError: Address not aligned.
        """
        if addr % 8 != 0:
            raise ValueError("address 0x%x is not 8-byte aligned" % addr)
        return self.command("eq %x %016x" % (addr, value & 0xFFFFFFFFFFFFFFFF),
                            timeout=timeout)

    def eq_bytes(self, addr: int, data: bytes, timeout: float = 2.0) -> int:
        """Write bytes one qword per command.

        Measured on hardware: the console takes a single command per line and drops a
        multi-line batch whole, so this always sends them one at a time.

        Args:
            addr: Start address, 8-byte aligned.
            data: Payload, length a multiple of 8.
            timeout: Per-command budget.

        Returns:
            Number of qwords written.

        Raises:
            ValueError: Address unaligned or length not a multiple of 8.
        """
        if addr % 8 != 0:
            raise ValueError("address 0x%x is not 8-byte aligned" % addr)
        if len(data) % 8 != 0:
            raise ValueError("data length %d is not a multiple of 8" % len(data))
        count = 0
        for address, value in core.iter_qwords(addr, data):
            self.eq_qword(address, value, timeout=timeout)
            count += 1
        return count

    def read_ow(self, address: int = 0x9340, timeout: float = 2.0) -> int:
        """Read the 16-bit selection word at address.

        Measured on hardware: read_ow takes a mandatory address operand; sent
        without one the console answers "read_ow address" and reads nothing.

        Args:
            address: Selector word offset, 0x9340 by default.
            timeout: Command budget.

        Returns:
            The 16-bit value.

        Raises:
            ConsoleError: No hexadecimal number in the reply.
        """
        text = self.command("read_ow %x" % (address & 0xFFFF), timeout=timeout)
        # 应答里同时有回显的 address（"read_ow 9340"）和真正的值，行尾还挂着
        # ANSI 复位与下一个提示符，所以只认「独占一行的纯十六进制」。
        match = re.search(r"(?m)^\s*([0-9A-Fa-f]{1,4})\s*$", text)
        if not match:
            raise ConsoleError("read_ow response unparsable: %r" % text[:80])
        return int(match.group(1), 16)

    def write_ow(self, value: int, address: int = 0x9340,
                 timeout: float = 2.0) -> str:
        """Write the 16-bit selection word at address.

        Measured on hardware: two operands, "write_ow <address> <value>", and the
        new value is live immediately (verify by reading it back).

        Args:
            value: 16-bit value.
            address: Selector word offset, 0x9340 by default.
            timeout: Command budget.

        Returns:
            Reply text.
        """
        return self.command("write_ow %x %04x" % (address & 0xFFFF, value & 0xFFFF),
                            timeout=timeout)

    def native_call(self, selector: int = 0, timeout: float = 3.0) -> Optional[int]:
        """Harvest the in-place native call return code the shell printed.

        Measured on hardware: avio_lut_read_test is an LUT file tester taking
        filename/id/enable, NOT a trigger, and echo does not interpolate the
        shell variable form. The native call is entered by the on-card module
        (sx), so this method only reads back whatever return code the shell has
        since echoed: run the module first, then ask for the code here.

        Args:
            selector: Unused; kept so existing call sites stay valid.
            timeout: Command budget.

        Returns:
            The return code (may be negative), or None when it was not echoed.
        """
        del selector
        try:
            text = self.command("echo", timeout=timeout)
        except ConsoleError:
            return None
        return parse_native_result(text)

    def _emit(self, direction: str, payload: str) -> None:
        """Forward traffic to the trace callback.

        Args:
            direction: "->" sent, "<-" received.
            payload: Text payload.
        """
        if self.trace is None:
            return
        try:
            self.trace(direction, payload)
        except Exception:
            # Tracing is a side channel; its failure must not break transport.
            pass

    def __repr__(self) -> str:
        """Compact identity for logs."""
        return "SerialLink(port=%r, open=%s, cmds=%d)" % (
            self.config.port, self._open, self.stats.commands)
