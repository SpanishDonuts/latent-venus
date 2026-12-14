# -*- coding: utf-8 -*-
"""report -- session log and step results.

The report layer is what a human reads after a session, and what a script greps
when something went wrong. Two rules shape it:

* Every step records its target addresses, the before/after bytes and the elapsed
  time, so a failure can be narrowed to a qword without replaying the session.
* Every failure carries a recovery hint. A log that says only "write failed" forces
  the operator to rediscover the protocol; a log that says "resync and re-read"
  does not.
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, Iterable, List, Optional

__all__ = [
    "OK",
    "FAILED",
    "SKIPPED",
    "RECOVERY_HINTS",
    "StepResult",
    "SessionLog",
]

OK = "ok"
"""Step finished as intended."""

FAILED = "failed"
"""Step aborted; see the error field."""

SKIPPED = "skipped"
"""Step was not attempted; see the note field."""

RECOVERY_HINTS: Dict[str, str] = {
    "echo_mismatch": (
        "Link desynced (usually a lost first byte). Call console.sync(), re-read "
        "the target range and confirm it is still untouched before retrying."),
    "timeout": (
        "No reply inside the budget. Check the cable and port first; the camera "
        "console also stalls while a card operation is running. Reconnect, sync, "
        "then re-read before retrying."),
    "forbidden_address": (
        "Target intersects the EEPROM range. Nothing was written. Re-derive the "
        "address from core.HOOK_CHAIN / core.PERSISTENT_BLOCKS instead of a literal."),
    "range": (
        "Target lies outside the writable RAM window. Nothing was written. Confirm "
        "the address belongs to the loaded image before retrying."),
    "alignment": (
        "Address or length is not 8-byte aligned. The console only writes whole "
        "qwords; pad the range and re-apply the original bytes around it."),
    "verify_failed": (
        "Read-back did not match what was written. Restore the snapshot for this "
        "range before anything else; a half-applied patch is worse than none."),
    "firmware_mismatch": (
        "Firmware fingerprint differs from the known-good set. Stop: every address "
        "constant in this project is valid only for the fingerprint in core."),
    "transport": (
        "Serial port failed to open or died mid-session. Re-plug, re-enumerate with "
        "console.list_ports(), reopen and resync."),
    "link": (
        "The current link cannot carry this command: the transport opened but the "
        "operation needs a capability it does not expose (sector-level IO, a flash "
        "backend or an in-camera dispatch hook). Use --source sim to exercise the "
        "path offline, or check the camera side before retrying."),
    "session": (
        "The session could not be established. Check --source and --port first: "
        "serial needs a real console port, sim needs nothing, offline forbids "
        "anything that touches hardware."),
    "step": (
        "A step aborted before it produced evidence. Read the step line above for "
        "the concrete cause; the target is left untouched unless a write is named."),
}
"""Error class -> operator-facing recovery advice."""


@dataclass
class StepResult:
    """One recorded action.

    Attributes:
        name: Step name, unique enough to grep.
        status: OK, FAILED or SKIPPED.
        detail: Short human line; safe to print.
        addr: Target address when the step touched memory.
        length: Byte count touched.
        before: Pre-write bytes as hex, when captured.
        after: Post-write bytes as hex, when captured.
        error: Error class name; empty on success.
        message: Raw error text; empty on success.
        recovery: Operator advice; empty on success.
        elapsed_s: Wall time in seconds.
        extra: Free-form payload for the JSON artifact.
    """

    name: str
    status: str = OK
    detail: str = ""
    addr: Optional[int] = None
    length: Optional[int] = None
    before: Optional[str] = None
    after: Optional[str] = None
    error: str = ""
    message: str = ""
    recovery: str = ""
    elapsed_s: float = 0.0
    extra: Dict[str, Any] = field(default_factory=dict)

    @property
    def succeeded(self) -> bool:
        """True only for status OK."""
        return self.status == OK

    def as_dict(self) -> Dict[str, Any]:
        """Plain dict for JSON encoding.

        Returns:
            Field values; addr is rendered as hex in extra so both numeric and
            readable forms survive.
        """
        data = asdict(self)
        if self.addr is not None:
            data["addr_hex"] = "0x%X" % self.addr
        return data

    def line(self) -> str:
        """One-line rendering for console output.

        Returns:
            A single line: status, name, address, detail.
        """
        parts: List[str] = ["[%s]" % self.status, self.name]
        if self.addr is not None:
            parts.append("@0x%X" % self.addr)
        if self.length:
            parts.append("(%d B)" % self.length)
        if self.detail:
            parts.append(self.detail)
        parts.append("%.1f ms" % (self.elapsed_s * 1000.0))
        return " ".join(parts)

    @classmethod
    def fail(cls, name: str, error: str, message: str,
             recovery: str = "", **kwargs: Any) -> "StepResult":
        """Build a failed step, filling recovery from the hint table.

        Args:
            name: Step name.
            error: Error class name.
            message: Raw error text.
            recovery: Explicit advice; defaults to the table entry.
            **kwargs: Extra StepResult fields.

        Returns:
            A StepResult with status FAILED.
        """
        return cls(name=name, status=FAILED, error=error, message=message,
                   recovery=recovery or RECOVERY_HINTS.get(error, ""), **kwargs)


class _NullGoal(object):
    """Timer placeholder used when a step is reported without a context manager.

    Attributes:
        elapsed: Seconds since construction.
    """

    def __init__(self) -> None:
        """Start the clock."""
        self.started = time.time()

    @property
    def elapsed(self) -> float:
        """Seconds since construction."""
        return time.time() - self.started


class SessionLog(object):
    """Ordered record of a session.

    Attributes:
        title: Session title, used in headers and filenames.
        steps: Recorded StepResults in order.
        started_at: Unix time of construction.
        meta: Session-level facts (port, model, firmware, fingerprint).
    """

    def __init__(self, title: str = "session",
                 meta: Optional[Dict[str, Any]] = None) -> None:
        """Start a session record.

        Args:
            title: Session title.
            meta: Initial session-level facts.
        """
        self.title = title
        self.steps: List[StepResult] = []
        self.started_at = time.time()
        self.meta: Dict[str, Any] = dict(meta or {})

    def add(self, step: StepResult) -> StepResult:
        """Append a step and return it.

        Args:
            step: Step to record.

        Returns:
            The same object, for chaining.
        """
        self.steps.append(step)
        return step

    def record(self, name: str, detail: str = "", status: str = OK,
               **kwargs: Any) -> StepResult:
        """Record a finished step in one call.

        Args:
            name: Step name.
            detail: Short human line.
            status: OK, FAILED or SKIPPED.
            **kwargs: Extra StepResult fields.

        Returns:
            The recorded StepResult.
        """
        return self.add(StepResult(name=name, detail=detail, status=status, **kwargs))

    def error(self, name: str, exc: BaseException,
              detail: str = "", **kwargs: Any) -> StepResult:
        """Record a failure straight from a caught exception.

        The recovery hint is looked up by a key derived from the exception class
        name, so a ForbiddenAddressError lands on the EEPROM advice without the
        caller spelling it out.

        Args:
            name: Step name.
            exc: The exception.
            detail: Short human line.
            **kwargs: Extra StepResult fields.

        Returns:
            The recorded StepResult.
        """
        key = _hint_key(type(exc).__name__)
        return self.add(StepResult(
            name=name, status=FAILED, detail=detail,
            error=type(exc).__name__, message=str(exc),
            recovery=RECOVERY_HINTS.get(key, ""), **kwargs))

    @property
    def failures(self) -> List[StepResult]:
        """Steps that failed, in order."""
        return [step for step in self.steps if step.status == FAILED]

    @property
    def ok(self) -> bool:
        """True when no step failed."""
        return not self.failures

    @property
    def elapsed(self) -> float:
        """Seconds since the session started."""
        return time.time() - self.started_at

    def summary(self) -> str:
        """Multi-line human summary.

        Returns:
            Header, one line per step, then a verdict with total time.
        """
        total = len(self.steps)
        bad = len(self.failures)
        lines: List[str] = []
        lines.append("== %s ==" % self.title)
        for key in sorted(self.meta):
            lines.append("  %-14s %s" % (key, self.meta[key]))
        lines.append("  %-14s %d steps, %d failed, %.2fs" % (
            "result", total, bad, self.elapsed))
        lines.append("")
        for step in self.steps:
            lines.append("  " + step.line())
            if step.status == FAILED:
                lines.append("      error: %s: %s" % (step.error, step.message))
                if step.recovery:
                    lines.append("      recovery: " + step.recovery)
        return "\n".join(lines)

    def recovery_notes(self) -> List[str]:
        """Distinct recovery hints for the steps that failed.

        Returns:
            Deduplicated hints in first-seen order.
        """
        seen: List[str] = []
        for step in self.failures:
            if step.recovery and step.recovery not in seen:
                seen.append(step.recovery)
        return seen

    def as_dict(self) -> Dict[str, Any]:
        """Full record as a JSON-ready dict.

        Returns:
            Title, meta, timing, verdict and every step.
        """
        return {
            "title": self.title,
            "started_at": self.started_at,
            "elapsed_s": round(self.elapsed, 3),
            "meta": self.meta,
            "ok": self.ok,
            "steps": [step.as_dict() for step in self.steps],
            "recovery": self.recovery_notes(),
        }

    def write_json(self, path: str) -> str:
        """Write the record as JSON.

        Args:
            path: Destination file; parent directories are created.

        Returns:
            The path actually written.

        Raises:
            OSError: The file could not be written.
        """
        parent = os.path.dirname(os.path.abspath(path))
        if parent and not os.path.isdir(parent):
            os.makedirs(parent, exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(self.as_dict(), handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        return path

    def write_text(self, path: str) -> str:
        """Write the human summary as UTF-8 text.

        Args:
            path: Destination file; parent directories are created.

        Returns:
            The path actually written.

        Raises:
            OSError: The file could not be written.
        """
        parent = os.path.dirname(os.path.abspath(path))
        if parent and not os.path.isdir(parent):
            os.makedirs(parent, exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(self.summary())
            handle.write("\n")
        return path

    def extend(self, steps: Iterable[StepResult]) -> None:
        """Append several steps at once.

        Args:
            steps: Steps to record in order.
        """
        for step in steps:
            self.add(step)

    def __len__(self) -> int:
        """Number of recorded steps."""
        return len(self.steps)

    def __repr__(self) -> str:
        """Compact identity for logs."""
        return "SessionLog(%r, steps=%d, ok=%s)" % (
            self.title, len(self.steps), self.ok)


def _hint_key(exception_name: str) -> str:
    """Map an exception class name onto a RECOVERY_HINTS key.

    Args:
        exception_name: type(exc).__name__.

    Returns:
        A hint key, or an empty string when nothing matches.
    """
    table = {
        "EchoMismatch": "echo_mismatch",
        "ConsoleTimeout": "timeout",
        "ForbiddenAddressError": "forbidden_address",
        "RangeError": "range",
        "AlignmentError": "alignment",
        "VerifyError": "verify_failed",
        "FirmwareMismatchError": "firmware_mismatch",
        "ConsoleError": "transport",
        "OSError": "transport",
        "PatchError": "step",
        "RAMError": "step",
        "SessionError": "session",
    }
    return table.get(exception_name, "")
