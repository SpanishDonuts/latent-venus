# -*- coding: utf-8 -*-
"""s9 -- State 8 持久化底座的 CLI 入口（精简版）。

本文件只保留底座真正依赖的 `hookcheck` 子命令：只读判定持久化补丁是否活在
RAM 里（钩子 / loader / wrapper 三处比对），全程不写一个字节。其余历史子命令
（patch / menu / marker / scan / cardload / make 等）随 `kit/s9mod` 的对应模块
一起移出本项目，原文保存在 `_removed_20261214/01_state8_base/s9.py`。

约定（与全项目一致）：

- 结果走 stdout，进度与诊断走 stderr；管道里取 stdout 永远只拿到结构化内容。
- 退出码固定四种：0 成功、1 失败、2 用法错误、3 离线校验失败。
- 子命令接受 --record PATH，把整段会话录成可回放的 fixture。
"""
from __future__ import annotations

import argparse
import json
import sys
from typing import Any, Dict, Optional, Sequence

from kit.s9mod import hookcheck
from kit.s9mod import report, recorder
from kit.s9mod import session as session_mod

PROG = "s9"

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2
EXIT_VERIFY = 3

EXIT_TEXT: Dict[int, str] = {
    EXIT_OK: "成功",
    EXIT_FAILED: "失败",
    EXIT_USAGE: "用法错误",
    EXIT_VERIFY: "离线校验失败",
}
"""退出码到中文说明的映射，脚本与文档共用一份。"""

NL = chr(10)
"""换行符常量；写文件时被折成真实换行的地方统一走它。"""

class StepFailed(Exception):
    """子命令中途失败；带退出码，由 main 统一转成进程状态。"""

    def __init__(self, message: str, code: int = EXIT_FAILED) -> None:
        """记录失败信息。

        Args:
            message: 直接给操作者看的一句话。
            code: 建议退出码。
        """
        self.code = code
        Exception.__init__(self, message)


def out(text: str = "") -> None:
    """写一行结果到 stdout。"""
    sys.stdout.write(text + NL)


def err(text: str = "") -> None:
    """写一行进度或诊断到 stderr。"""
    sys.stderr.write(text + NL)


def emit_json(payload: Any) -> None:
    """把结构化结果写到 stdout。

    Args:
        payload: 可 JSON 序列化的对象。
    """
    json.dump(payload, sys.stdout, ensure_ascii=False, indent=1, sort_keys=False)
    sys.stdout.write(NL)


def fmt_addr(value: int) -> str:
    """地址的统一写法：0x 前缀、大写十六进制。

    Args:
        value: 地址。

    Returns:
        形如 0x11E5AA900 的字符串。
    """
    return "0x%X" % value


def add_common(parser: argparse.ArgumentParser) -> None:
    """给子命令挂上来源、端口与录制参数。

    Args:
        parser: 子命令解析器。
    """
    parser.add_argument("--source", default="offline",
                        choices=list(session_mod.SOURCES),
                        help="链路来源：offline（默认，纯离线）/ sim / serial")
    parser.add_argument("--port", default="auto",
                        help="串口名；serial 来源下 auto 只在恰好一个端口时生效")
    parser.add_argument("--record", default="",
                        help="把本次会话录成 fixture 的路径")
    parser.add_argument("--json", action="store_true",
                        help="以 JSON 输出结果，便于脚本消费")


def open_from_args(args: argparse.Namespace, title: str) -> session_mod.Session:
    """按命令行参数开一个会话并接好日志。

    Args:
        args: 解析后的参数。
        title: 日志标题。

    Returns:
        建好的 Session。

    Raises:
        StepFailed: 会话建立失败。
    """
    try:
        return session_mod.open_session(
            source=args.source, port=args.port,
            record=bool(args.record), log_title=title)
    except session_mod.SessionError as exc:
        raise StepFailed(str(exc))


def _hint_for(message: str) -> str:
    """按失败文本挑一条恢复建议。

    失败的来源往往是 kit 里抛出的领域异常（PatchError / SessionError 等），
    子命令把它们包成 StepFailed 再上抛，类型信息已经丢了。所以这里按关键字
    回查，宁可给一条泛用建议，也不让操作者面对一句光秃秃的报错。

    Args:
        message: 失败文本。

    Returns:
        建议文本；没有匹配时返回通用一条。
    """
    lowered = message.lower()
    if "扇区" in message or "sector" in lowered:
        return report.RECOVERY_HINTS["link"]
    if "串口" in message or "port" in lowered:
        return report.RECOVERY_HINTS["session"]
    if "固件" in message or "firmware" in lowered:
        return report.RECOVERY_HINTS["firmware_mismatch"]
    if "禁区" in message or "eeprom" in lowered:
        return report.RECOVERY_HINTS["forbidden_address"]
    if "回读" in message:
        return report.RECOVERY_HINTS["verify_failed"]
    return report.RECOVERY_HINTS["step"]


def _emit_failure(sess: session_mod.Session, args: argparse.Namespace,
                  exc: StepFailed) -> int:
    """败退时也要把骨架、步骤与建议按契约打到 stdout。

    Args:
        sess: 会话。
        args: 解析后的参数。
        exc: 捕获到的失败。

    Returns:
        退出码。
    """
    payload: Dict[str, Any] = {"title": _title_of(sess), "result": "失败",
                               "detail": str(exc)}
    err(str(exc))
    return finish(sess, args, payload, exc.code)


def _title_of(sess: session_mod.Session) -> str:
    """会话标题；取不到就退回程序名。

    Args:
        sess: 会话。

    Returns:
        标题字符串。
    """
    return getattr(sess.log, "title", None) or PROG


def _late_hint(message: str) -> None:
    """子命令在建好报告骨架之前就炸了：只能直接给一条建议。

    finish() 的正常路径会把建议写进报告（报告里有 recovery 段）。但解析参数、
    开会话这些步骤可能在骨架形成前就失败，那时 stdout 里还没有任何结构化结果，
    唯一能给操作者的就是这一行。

    Args:
        message: 失败文本。
    """
    err("建议: " + _hint_for(message))


def finish(
    sess: session_mod.Session,
    args: argparse.Namespace,
    payload: Dict[str, Any],
    code: int = EXIT_OK,
) -> int:
    """收尾：落报告、落录像、写 stdout。

    Args:
        sess: 会话。
        args: 解析后的参数。
        payload: 结构化结果。
        code: 退出码。

    Returns:
        退出码。
    """
    # 有些子命令（prepare / make 的计划路径）不碰相机，传进来的是 None；
    # 收尾阶段必须容忍这一点，否则一张只读的清单也会炸在最后一行。
    recording = sess.take_recording() if sess is not None else None
    if args.record and recording is not None:
        try:
            recorder.write_fixture(args.record, recording["exchanges"],
                                   meta=recording.get("meta"),
                                   errors=recording.get("errors"))
            err("已录制 %d 条往返 → %s"
                % (len(recording["exchanges"]), args.record))
            payload["recording"] = {
                "path": args.record,
                "exchanges": len(recording["exchanges"]),
                "digest": recorder.fixture_digest(recording),
            }
        except OSError as exc:
            err("录制写入失败：%s" % exc)
    if sess is not None:
        sess.close()
    payload["ok"] = code == EXIT_OK
    payload["exit"] = code
    payload["steps"] = [step.as_dict() for step in sess.log.steps]
    if args.json:
        emit_json(payload)
    else:
        print_summary(sess.log, payload)
    return code


_SUMMARY_KEYS = ("model", "firmware", "ram_window", "eeprom_forbidden",
                 "persistent_blocks", "sources", "fixture", "digest",
                 "exchanges", "camera", "firmware_supported")


def _fmt_value(value: Any) -> str:
    """把常量表渲染成一行可读文本。

    Args:
        value: 任意结构化值。

    Returns:
        字符串、数值，或 JSON 片段。
    """
    if isinstance(value, (str, int, float, bool)):
        return str(value)
    return json.dumps(value, ensure_ascii=False, sort_keys=False)


def print_summary(log: report.SessionLog, payload: Dict[str, Any]) -> None:
    """人类可读的结果输出：先常量，再逐条步骤，最后恢复建议。

    Args:
        log: 会话日志。
        payload: 结构化结果。
    """
    for key in ("title", "result", "detail"):
        if payload.get(key):
            out("%s: %s" % (key, payload[key]))
    for key in _SUMMARY_KEYS:
        value = payload.get(key)
        if value in (None, "", [], {}):
            continue
        out("%s: %s" % (key, _fmt_value(value)))
    for step in log.steps:
        out("  " + step.line())
    for note in log.recovery_notes():
        out("建议: " + note)


def _offline(args: argparse.Namespace, title: str) -> session_mod.Session:
    """建立一个纯离线会话，供不碰硬件的子命令收尾使用。

    Args:
        args: 解析后的参数。
        title: 日志标题。

    Returns:
        只有日志的 Session。
    """
    sess = session_mod.Session(source="offline", log=report.SessionLog(title))
    sess.log.record(title, "离线完成")
    return sess


def _say(args: argparse.Namespace, text: str) -> None:
    """人类可读的一行：--json 下改走 stderr，保证 stdout 只有结构化内容。

    Args:
        args: 解析后的参数。
        text: 要打印的一行。
    """
    if getattr(args, "json", False):
        err(text)
    else:
        out(text)


def cmd_hookcheck(args: argparse.Namespace) -> int:
    """只读判定持久化补丁是否活在 RAM 里（钩子 / loader / wrapper 三处比对）。

    state 8 的第 7 步把 HOOK 0x11CA5E4C4 的 bl 改成跳 WRAPPER 0x11E5AA900，
    第 1..5 步与第 6 步让 944 B loader 与 136 B wrapper 每次开机都被解压到
    0x11E5AA400 / 0x11E5AA900。所以补丁是否生效不必开机看界面：只读这三处、
    与原厂 blob 逐字节比对即可，全程不写一个字节。

    offline 来源只出计划（地址、字节数、期望指纹）。serial / sim 才真的读内存。

    退出码：patch-live → 0；其余判读 → 3（校验未通过，不是程序失败）。

    Args:
        args: 解析后的参数。

    Returns:
        退出码。
    """
    rows = hookcheck.plan()
    payload: Dict[str, Any] = {
        "title": "hookcheck",
        "hook": fmt_addr(hookcheck.hook_address()),
        "plan": rows,
    }
    if args.source == "offline":
        sess = _offline(args, "hookcheck")
        _say(args, "计划（只读，不写内存）：")
        for row in rows:
            _say(args, "  %-8s %s  %4d B  sha256 %s"
                 % (row["name"], row["address"], row["bytes"],
                    row["sha256"][:16]))
        payload["result"] = "计划（未读内存）"
        payload["detail"] = "；".join(
            "%s %s %d B" % (row["name"], row["address"], row["bytes"])
            for row in rows)
        sess.log.record("hookcheck-plan", payload["detail"], status=report.OK)
        return finish(sess, args, payload, EXIT_OK)
    sess = open_from_args(args, "hookcheck")
    try:
        model, firmware = sess.identify()
        payload["camera"] = {"model": model, "firmware": firmware}
        _say(args, "相机 %s / FW %s" % (model, firmware))
        sess.assert_firmware()
        result = hookcheck.check(sess.require_ram())
        payload.update(result)
        for row in result["rows"]:
            _say(args, "  %-8s %s  %4d B  %s"
                 % (row["name"], row["address"], row["bytes"],
                    "一致" if row["ok"] else "不一致"))
        _say(args, "判读 %s：%s"
             % (result["verdict"], hookcheck.VERDICT_TEXT[result["verdict"]]))
        payload["result"] = result["verdict"]
        payload["detail"] = hookcheck.VERDICT_TEXT[result["verdict"]]
        sess.log.record("hookcheck", result["verdict"],
                        status=(report.OK if result["ok"] else report.FAILED))
        return finish(sess, args, payload,
                      hookcheck.exit_code_for(result["verdict"]))
    except StepFailed as exc:
        sess.log.record("hookcheck", str(exc), status=report.FAILED)
        return _emit_failure(sess, args, exc)
    except Exception as exc:  # noqa: BLE001 -- 领域异常统一走败退契约
        sess.log.error("hookcheck", exc)
        return _emit_failure(sess, args, StepFailed(str(exc)))


def main(argv: Optional[Sequence[str]] = None) -> int:
    """命令行主入口。

    这里只做三件事：解析参数、分发、把异常翻成退出码。任何子命令里抛出的异常
    都不允许穿透到这里——穿透就意味着操作者拿到一个 Python traceback 和一个
    与约定不符的退出码。

    Args:
        argv: 参数列表；省略时取 sys.argv[1:]。

    Returns:
        进程退出码。
    """
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    if not getattr(args, "func", None):
        parser.print_help()
        return EXIT_USAGE
    handler = args.func
    try:
        return int(handler(args) or 0)
    except StepFailed as exc:
        err(str(exc))
        _late_hint(str(exc))
        return exc.code
    except KeyboardInterrupt:
        err("已中断")
        return EXIT_FAILED
    except Exception as exc:  # noqa: BLE001
        err("%s: %s" % (type(exc).__name__, exc))
        _late_hint(str(exc))
        return EXIT_FAILED


def build_parser() -> argparse.ArgumentParser:
    """组装全部子命令。

    Returns:
        顶层解析器。
    """
    parser = argparse.ArgumentParser(
        prog=PROG,
        description="LUMIX DC-S9 State 8 持久化底座：只读存活校验。",
        epilog="退出码：0 成功 / 1 失败 / 2 用法错误 / 3 离线校验失败")
    sub = parser.add_subparsers(dest="command", metavar="子命令")

    hookcheck_parser = sub.add_parser(
        "hookcheck",
        help="只读判定持久化补丁是否活在 RAM 里：比对 HOOK 8 字节、loader 944 "
             "字节、wrapper 136 字节，不写一个字节；offline 只出计划")
    add_common(hookcheck_parser)
    hookcheck_parser.set_defaults(func=cmd_hookcheck)
    return parser


if __name__ == "__main__":
    sys.exit(main())
