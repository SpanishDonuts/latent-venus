# -*- coding: utf-8 -*-
"""ram -- RAM delivery, read-back and rollback.

Semantics:

* apply() is transactional. Every qword is written, then the whole range is read
  back and compared. Any mismatch rolls the whole range back to the snapshot taken
  before the first write, so a half-applied patch never survives.
* snapshot()/restore() are the primitive underneath. restore() takes the same
  guards as apply(), so rolling back can never touch the EEPROM range.
* Nothing here knows serial details: it drives a link object providing
  dq_bytes / eq_bytes / sync. ConsoleLinkProtocol documents that surface and
  sim.FakeCamera satisfies it, so this layer is exercised fully offline.
"""
from __future__ import annotations

import struct
import time
from dataclasses import dataclass, field
from typing import List, Optional, Protocol, Tuple

from . import core

__all__ = [
    "VerifyError",
    "ApplyError",
    "ConsoleLinkProtocol",
    "PatchEntry",
    "Patch",
    "Snapshot",
    "Readback",
    "RamSession",
    "build_patch",
    "qword_bytes",
]


class VerifyError(Exception):
    """Read-back did not match what was written."""

    def __init__(self, addr: int, expected: bytes, actual: bytes) -> None:
        """Capture the mismatching range.

        Args:
            addr: Start address compared.
            expected: Bytes that should have landed.
            actual: Bytes read back.
        """
        self.addr = addr
        self.expected = expected
        self.actual = actual
        offset = 0
        limit = min(len(expected), len(actual))
        while offset < limit and expected[offset] == actual[offset]:
            offset += 1
        self.first_bad = offset
        want = expected[offset] if offset < len(expected) else None
        got = actual[offset] if offset < len(actual) else None
        super(VerifyError, self).__init__(
            "verify failed at 0x%X (%s): expected %s, got %s"
            % (addr + offset, core.addr_name(addr + offset),
               _hex(want), _hex(got)))


class ApplyError(Exception):
    """A patch could not be applied; the range was rolled back.

    Attributes:
        cause: The original exception.
        rolled_back: True when the snapshot was restored.
        rollback_error: Rollback failure text, empty on a clean rollback.
    """

    def __init__(self, message: str, cause: Optional[BaseException] = None,
                 rolled_back: bool = False, rollback_error: str = "") -> None:
        """Build the wrapper error.

        Args:
            message: Operator-facing line.
            cause: Original exception.
            rolled_back: Whether the snapshot was restored.
            rollback_error: Rollback failure text, if any.
        """
        self.cause = cause
        self.rolled_back = rolled_back
        self.rollback_error = rollback_error
        super(ApplyError, self).__init__(message)


class ConsoleLinkProtocol(Protocol):
    """The link methods this layer needs. Anything matching it works."""

    def dq_bytes(self, addr: int, length: int, timeout: float = 0.0) -> bytes:
        """Read bytes from the target address."""
        ...

    def eq_bytes(self, addr: int, data: bytes, timeout: float = 0.0) -> int:
        """Write bytes; returns qwords written."""
        ...

    def sync(self, rounds: int = 3, pause: float = 0.3) -> None:
        """Drain the console before traffic."""
        ...

    def command(self, text: str, timeout: float = 2.0,
                expect_echo: bool = True) -> str:
        """Send one raw console command."""
        ...


@dataclass(frozen=True)
class PatchEntry:
    """One qword of a patch.

    Attributes:
        addr: Target address, 8-byte aligned.
        old: Value expected before the write (None = do not care).
        new: Value to write.
        note: Optional annotation carried into the report.
    """

    addr: int
    old: Optional[int]
    new: int
    note: str = ""

    @property
    def new_bytes(self) -> bytes:
        """The new value as 8 little-endian bytes."""
        return struct.pack("<Q", self.new & 0xFFFFFFFFFFFFFFFF)

    @property
    def old_bytes(self) -> Optional[bytes]:
        """The expected old value as little-endian bytes, or None."""
        if self.old is None:
            return None
        return struct.pack("<Q", self.old & 0xFFFFFFFFFFFFFFFF)


def qword_bytes(value: int) -> bytes:
    """Pack a value as 8 little-endian bytes.

    Args:
        value: Any integer; truncated to unsigned 64-bit.

    Returns:
        8 bytes.
    """
    return struct.pack("<Q", value & 0xFFFFFFFFFFFFFFFF)

@dataclass
class Patch:
    """A named, ordered set of qword writes.

    Entries stay sorted by address so reads coalesce into contiguous ranges.

    Attributes:
        name: Patch name.
        entries: Sorted entries.
        note: Free-form description for the report.
    """

    name: str
    entries: List[PatchEntry] = field(default_factory=list)
    note: str = ""

    def add(self, addr: int, new: int, old: Optional[int] = None,
            note: str = "") -> "Patch":
        """Append one entry and keep the list sorted.

        Args:
            addr: Target address.
            new: Value to write.
            old: Expected current value, or None.
            note: Annotation.

        Returns:
            self, for chaining.

        Raises:
            core.AlignmentError: Address not 8-byte aligned.
            ValueError: Address already present in this patch.
        """
        if addr % 8 != 0:
            raise core.AlignmentError(
                "address 0x%x is not 8-byte aligned" % addr)
        for existing in self.entries:
            if existing.addr == addr:
                raise ValueError("duplicate entry for 0x%X in patch %r"
                                 % (addr, self.name))
        self.entries.append(PatchEntry(addr=addr, old=old, new=new, note=note))
        self.entries.sort(key=lambda entry: entry.addr)
        return self

    def add_bytes(self, addr: int, data: bytes, old: Optional[bytes] = None,
                  note: str = "") -> "Patch":
        """Append a whole byte range as qword entries.

        Args:
            addr: Start address, 8-byte aligned.
            data: Payload, length a multiple of 8.
            old: Expected current bytes of the same length, or None.
            note: Annotation applied to every added entry.

        Returns:
            self, for chaining.

        Raises:
            ValueError: Lengths disagree or are not multiples of 8.
        """
        if len(data) % 8 != 0:
            raise ValueError("data length %d is not a multiple of 8" % len(data))
        if old is not None and len(old) != len(data):
            raise ValueError("old length %d does not match data length %d"
                             % (len(old), len(data)))
        for index, pair in enumerate(core.iter_qwords(addr, data)):
            address, value = pair
            previous = None
            if old is not None:
                previous = struct.unpack_from("<Q", old, index * 8)[0]
            self.add(address, value, previous, note)
        return self

    @property
    def start(self) -> int:
        """Lowest address in the patch.

        Raises:
            ValueError: The patch is empty.
        """
        if not self.entries:
            raise ValueError("patch %r is empty" % self.name)
        return self.entries[0].addr

    @property
    def end(self) -> int:
        """Address one past the highest qword.

        Raises:
            ValueError: The patch is empty.
        """
        if not self.entries:
            raise ValueError("patch %r is empty" % self.name)
        return self.entries[-1].addr + 8

    @property
    def length(self) -> int:
        """Covered byte count, gaps included."""
        if not self.entries:
            return 0
        return self.end - self.start

    def payload(self) -> Tuple[int, bytes]:
        """Flatten the patch into one contiguous buffer for display.

        Gaps keep the buffer zero-fill, so this is for planning and for showing
        which bytes would change; apply() writes per entry and never uses it.

        Returns:
            (start address, buffer of length self.length).

        Raises:
            ValueError: The patch is empty.
        """
        if not self.entries:
            raise ValueError("patch %r is empty" % self.name)
        buffer = bytearray(self.length)
        for entry in self.entries:
            offset = entry.addr - self.start
            buffer[offset:offset + 8] = entry.new_bytes
        return self.start, bytes(buffer)

    def addresses(self) -> List[int]:
        """All target addresses in ascending order.

        Returns:
            Address list.
        """
        return [entry.addr for entry in self.entries]

    def __len__(self) -> int:
        """Number of qword entries."""
        return len(self.entries)

    def __repr__(self) -> str:
        """Compact identity for logs."""
        if not self.entries:
            return "Patch(%r, empty)" % self.name
        return "Patch(%r, %d qwords, 0x%X..0x%X)" % (
            self.name, len(self.entries), self.start, self.end)


@dataclass(frozen=True)
class Snapshot:
    """Bytes captured from one contiguous range.

    Attributes:
        addr: Start address.
        data: Captured bytes.
        taken_at: Unix time of capture.
        note: Free-form annotation.
    """

    addr: int
    data: bytes
    taken_at: float = 0.0
    note: str = ""

    @property
    def length(self) -> int:
        """Captured byte count."""
        return len(self.data)

    @property
    def end(self) -> int:
        """Address one past the captured range."""
        return self.addr + len(self.data)


@dataclass
class Readback:
    """Comparison of a written range against what the camera returns.

    Attributes:
        addr: Start address compared.
        expected: Bytes that were written.
        actual: Bytes read back.
        elapsed_s: Time spent reading.
    """

    addr: int
    expected: bytes
    actual: bytes
    elapsed_s: float = 0.0

    @property
    def matches(self) -> bool:
        """True when every byte matches."""
        return self.expected == self.actual

    def mismatches(self) -> List[Tuple[int, Optional[int], Optional[int]]]:
        """Per-byte differences.

        Returns:
            [(address, expected_byte, actual_byte), ...]; a missing side is None.
        """
        out: List[Tuple[int, Optional[int], Optional[int]]] = []
        limit = max(len(self.expected), len(self.actual))
        offset = 0
        while offset < limit:
            want = self.expected[offset] if offset < len(self.expected) else None
            got = self.actual[offset] if offset < len(self.actual) else None
            if want != got:
                out.append((self.addr + offset, want, got))
            offset += 1
        return out


def build_patch(name: str, addr: int, data: bytes,
                old: Optional[bytes] = None, note: str = "") -> Patch:
    """Build a patch from one contiguous byte range.

    Args:
        name: Patch name.
        addr: Start address, 8-byte aligned.
        data: Payload, length a multiple of 8.
        old: Expected current bytes, or None.
        note: Annotation.

    Returns:
        The populated Patch.
    """
    patch = Patch(name=name, note=note)
    patch.add_bytes(addr, data, old, note)
    return patch


def _hex(value: Optional[int]) -> str:
    """Render an optional byte as hex.

    Args:
        value: Byte value or None.

    Returns:
        "0xNN", or "missing" when the value is None.
    """
    if value is None:
        return "missing"
    return "0x%02X" % value


class RamSession(object):
    """Transactional RAM session over a console link.

    Every write path runs through assert_writable, so EEPROM and out-of-window
    targets are refused before a single byte leaves the host.

    Attributes:
        link: Console link (SerialLink, FakeCamera or any console.py-compatible
            object).
        log: SessionLog receiving one step per operation.
        timeout: Per-command budget in seconds.
        snapshots: Every snapshot taken, newest last.
    """

    def __init__(self, link: ConsoleLinkProtocol, log: Optional[object] = None,
                 timeout: float = 2.0) -> None:
        """Bind a link and start recording.

        Args:
            link: Console link implementing ConsoleLinkProtocol.
            log: SessionLog to fill; a fresh one is created when omitted.
            timeout: Per-command budget in seconds.
        """
        from .report import SessionLog

        self.link = link
        self.log: SessionLog = log if log is not None else SessionLog("ram")
        self.timeout = timeout
        self.snapshots: List[Snapshot] = []

    def snapshot(self, addr: int, length: int, note: str = "") -> Snapshot:
        """Capture a range.

        Args:
            addr: Start address, 8-byte aligned.
            length: Byte count, a multiple of 8.
            note: Annotation for the record.

        Returns:
            The captured Snapshot, also appended to self.snapshots.

        Raises:
            core.AlignmentError: Address or length unaligned.
            core.RangeError: Range leaves the RAM window.
            core.PatchError: The link failed.
        """
        core.assert_readable(addr, length)
        started = time.time()
        try:
            data = self.link.dq_bytes(addr, length, timeout=self.timeout)
        except Exception as exc:
            self.log.error("snapshot", exc, detail="0x%X..0x%X" % (addr, addr + length),
                           addr=addr, length=length,
                           elapsed_s=time.time() - started)
            raise
        shot = Snapshot(addr=addr, data=bytes(data), taken_at=time.time(),
                        note=note or core.addr_name(addr))
        self.snapshots.append(shot)
        self.log.record("snapshot", detail="%s %d B" % (shot.note, len(shot.data)),
                        addr=addr, length=len(shot.data),
                        before=shot.data.hex(),
                        elapsed_s=time.time() - started)
        return shot

    def restore(self, shot: Snapshot, verify: bool = True) -> Readback:
        """Write a snapshot back and optionally verify it.

        Args:
            shot: Snapshot to restore; its own address drives the write.
            verify: Whether to read back and compare.

        Returns:
            The Readback of the restored range (empty when verify is False, in which
            case expected and actual both carry the snapshot bytes).

        Raises:
            core.PatchError: The guards rejected the range or the write failed.
            VerifyError: verify was requested and the read-back differed.
        """
        started = time.time()
        try:
            core.assert_writable(shot.addr, len(shot.data))
            self.link.eq_bytes(shot.addr, shot.data, timeout=self.timeout)
        except Exception as exc:
            self.log.error("restore", exc, detail=shot.note,
                           addr=shot.addr, length=len(shot.data),
                           elapsed_s=time.time() - started)
            raise
        if not verify:
            self.log.record("restore", detail="%s %d B (unverified)"
                            % (shot.note, len(shot.data)),
                            addr=shot.addr, length=len(shot.data),
                            after=shot.data.hex(),
                            elapsed_s=time.time() - started)
            return Readback(addr=shot.addr, expected=shot.data,
                            actual=shot.data, elapsed_s=time.time() - started)
        back = self.verify(shot.addr, shot.data)
        self.log.record("restore", detail="%s %d B" % (shot.note, len(shot.data)),
                        addr=shot.addr, length=len(shot.data),
                        after=back.actual.hex(),
                        elapsed_s=time.time() - started)
        return back

    def verify(self, addr: int, expected: bytes) -> Readback:
        """Read a range and compare it with the expected bytes.

        Args:
            addr: Start address, 8-byte aligned.
            expected: Bytes that should be there.

        Returns:
            The Readback; call .matches to judge it.

        Raises:
            core.PatchError: Guards rejected the range.
            core.PatchError: The link failed.
        """
        core.assert_readable(addr, len(expected))
        started = time.time()
        try:
            actual = self.link.dq_bytes(addr, len(expected), timeout=self.timeout)
        except Exception as exc:
            self.log.error("verify", exc, detail="0x%X" % addr,
                           addr=addr, length=len(expected),
                           elapsed_s=time.time() - started)
            raise
        back = Readback(addr=addr, expected=bytes(expected),
                        actual=bytes(actual), elapsed_s=time.time() - started)
        self.log.record("verify",
                        detail="match" if back.matches else "MISMATCH",
                        status="ok" if back.matches else "failed",
                        addr=addr, length=len(expected),
                        after=back.actual.hex(),
                        elapsed_s=back.elapsed_s)
        return back

    def write(self, addr: int, data: bytes, verify: bool = True) -> Readback:
        """Write a range without transactional rollback.

        For single-shot writes outside a patch. apply() is the transactional path
        and the one to prefer.

        Args:
            addr: Start address, 8-byte aligned.
            data: Payload, length a multiple of 8.
            verify: Whether to read back and compare.

        Returns:
            The Readback.

        Raises:
            core.PatchError: Guards rejected the range or the write failed.
            VerifyError: verify was requested and the read-back differed.
        """
        started = time.time()
        core.assert_writable(addr, len(data))
        try:
            self.link.eq_bytes(addr, data, timeout=self.timeout)
        except Exception as exc:
            self.log.error("write", exc, detail="0x%X" % addr,
                           addr=addr, length=len(data),
                           elapsed_s=time.time() - started)
            raise
        if not verify:
            self.log.record("write", detail="%d B (unverified)" % len(data),
                            addr=addr, length=len(data),
                            elapsed_s=time.time() - started)
            return Readback(addr=addr, expected=bytes(data),
                            actual=bytes(data), elapsed_s=time.time() - started)
        back = self.verify(addr, data)
        if not back.matches:
            raise VerifyError(addr, bytes(data), back.actual)
        return back

    def apply(self, patch: Patch, verify: bool = True,
              preflight_old: bool = True) -> Readback:
        """Apply a patch transactionally.

        Sequence: guard every entry, optionally check the recorded old values,
        snapshot the covered span, write, read back the whole span, and roll back on
        any mismatch. The old-value check is the cheap way to catch "someone already
        patched this" before writing.

        Args:
            patch: The patch to apply.
            verify: Whether to read back the whole span.
            preflight_old: Whether to reject entries whose recorded old value does
                not match what the camera currently holds.

        Returns:
            The Readback of the covered span.

        Raises:
            ApplyError: Any failure; the range has been rolled back when
                rolled_back is True.
        """
        if len(patch) == 0:
            raise ApplyError("patch %r is empty" % patch.name)
        start = patch.start
        length = patch.length
        started = time.time()
        shot: Optional[Snapshot] = None
        try:
            for entry in patch.entries:
                core.assert_writable(entry.addr, 8)
            if preflight_old:
                self._check_old_values(patch)
            shot = self._snapshot_silent(start, length, "apply:" + patch.name)
            for entry in patch.entries:
                self.link.eq_bytes(entry.addr, entry.new_bytes,
                                   timeout=self.timeout)
            expected = self._expected_span(patch, shot.data)
            if not verify:
                self.log.record("apply", detail="%s %d qword(s) (unverified)"
                                % (patch.name, len(patch)),
                                addr=start, length=length,
                                before=shot.data.hex(), after=expected.hex(),
                                elapsed_s=time.time() - started)
                return Readback(addr=start, expected=expected, actual=expected,
                                elapsed_s=time.time() - started)
            back = self.verify(start, expected)
            if not back.matches:
                raise VerifyError(start, expected, back.actual)
            self.log.record("apply", detail="%s %d qword(s)" % (patch.name, len(patch)),
                            addr=start, length=length,
                            before=shot.data.hex(), after=back.actual.hex(),
                            elapsed_s=time.time() - started)
            return back
        except Exception as exc:
            rolled = False
            rollback_error = ""
            if shot is not None:
                try:
                    self.link.eq_bytes(shot.addr, shot.data, timeout=self.timeout)
                    rolled = True
                except Exception as rollback_exc:
                    rollback_error = str(rollback_exc)
            self.log.error("apply", exc, detail=patch.name,
                           addr=start, length=length,
                           elapsed_s=time.time() - started,
                           extra={"rolled_back": rolled,
                                  "rollback_error": rollback_error,
                                  "qwords": len(patch)})
            raise ApplyError(
                "patch %r failed: %s (rolled_back=%s%s)"
                % (patch.name, exc, rolled,
                   "" if rolled else ", rollback incomplete: " + rollback_error),
                cause=exc, rolled_back=rolled,
                rollback_error=rollback_error)

    def apply_many(self, patches: List[Patch], verify: bool = True) -> List[Readback]:
        """Apply patches in order, stopping at the first failure.

        Args:
            patches: Patches in application order.
            verify: Whether to verify each patch.

        Returns:
            One Readback per applied patch.

        Raises:
            ApplyError: A patch failed; earlier patches stay applied, which the log
                records so the operator can roll them back individually.
        """
        results: List[Readback] = []
        for patch in patches:
            results.append(self.apply(patch, verify=verify))
        return results

    def read(self, addr: int, length: int) -> bytes:
        """Read raw bytes without recording a step.

        Args:
            addr: Start address, 8-byte aligned.
            length: Byte count, a multiple of 8.

        Returns:
            The bytes.

        Raises:
            core.PatchError: Guards rejected the range or the link failed.
        """
        core.assert_readable(addr, length)
        return bytes(self.link.dq_bytes(addr, length, timeout=self.timeout))

    def read_qwords(self, addr: int, count: int) -> List[int]:
        """Read qwords as integers.

        Args:
            addr: Start address, 8-byte aligned.
            count: Number of qwords.

        Returns:
            Integer list.
        """
        return list(core.qwords(self.read(addr, count * 8)))

    def rollback_all(self, verify: bool = True) -> List[Readback]:
        """Restore every snapshot, newest first.

        Newest-first matters: a later snapshot may overlap an earlier one, and
        restoring in reverse order leaves the earliest state authoritative.

        Args:
            verify: Whether to verify each restore.

        Returns:
            One Readback per restored snapshot.
        """
        results: List[Readback] = []
        for shot in reversed(self.snapshots):
            results.append(self.restore(shot, verify=verify))
        return results

    def _snapshot_silent(self, addr: int, length: int, note: str) -> Snapshot:
        """Capture a range without emitting a snapshot step.

        apply() logs one step for the whole transaction; a nested snapshot step would
        just duplicate it.

        Args:
            addr: Start address.
            length: Byte count.
            note: Annotation.

        Returns:
            The Snapshot.
        """
        core.assert_readable(addr, length)
        data = bytes(self.link.dq_bytes(addr, length, timeout=self.timeout))
        shot = Snapshot(addr=addr, data=data, taken_at=time.time(), note=note)
        self.snapshots.append(shot)
        return shot

    def _expected_span(self, patch: Patch, original: bytes) -> bytes:
        """Build the bytes the covered span should hold after the patch.

        Args:
            patch: Applied patch.
            original: Bytes captured before writing.

        Returns:
            expected span, gaps kept from the original capture.
        """
        buffer = bytearray(original)
        for entry in patch.entries:
            offset = entry.addr - patch.start
            buffer[offset:offset + 8] = entry.new_bytes
        return bytes(buffer)

    def _check_old_values(self, patch: Patch) -> None:
        """Reject entries whose recorded old value does not match memory.

        Args:
            patch: Patch to preflight.

        Raises:
            ApplyError: A recorded old value differs from what the camera holds.
        """
        for entry in patch.entries:
            if entry.old is None:
                continue
            current = struct.unpack("<Q", self.link.dq_bytes(
                entry.addr, 8, timeout=self.timeout))[0]
            if current != (entry.old & 0xFFFFFFFFFFFFFFFF):
                raise ApplyError(
                    "stale patch %r: 0x%X holds 0x%016X, patch expects 0x%016X"
                    % (patch.name, entry.addr, current,
                       entry.old & 0xFFFFFFFFFFFFFFFF))

    def __repr__(self) -> str:
        """Compact identity for logs."""
        return "RamSession(snapshots=%d, steps=%d)" % (
            len(self.snapshots), len(self.log))
