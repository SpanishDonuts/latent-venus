#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""服务模式收尾：把 USB 选择子 0x9340 归零。

真机实测过的动词形态（见 kit/s9mod/console.py）：

    read_ow  <address>          -> 独占一行的十六进制值
    write_ow <address> <value>  -> 新值立即生效，必须回读确认

console.SerialLink.write_ow 的参数顺序是 (value, address)，本脚本一律用关键字
实参，避免和「先地址后值」的直觉写法撞车。

用法：

    python -X utf8 tools/exit_service.py --port COM3 --dry   # 只读，不写
    python -X utf8 tools/exit_service.py --port COM3         # 归零并回读

退出码：0 = 选择子已是 0 / 已成功归零 / 只读模式；1 = 读数异常、归零失败或串口错误。
"""

from __future__ import annotations

import argparse
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from kit.s9mod import console  # noqa: E402

SELECTOR = 0x9340
SELECTOR_ON = 0x0001
SELECTOR_OFF = 0x0000


def main() -> int:
    parser = argparse.ArgumentParser(description="把 USB 选择子 0x9340 归零")
    parser.add_argument("--port", default="COM3")
    parser.add_argument("--dry", action="store_true", help="只读选择子，不写")
    parser.add_argument("--timeout", type=float, default=2.0)
    args = parser.parse_args()

    link = console.SerialLink(console.SerialConfig(port=args.port))
    try:
        link.open()
        try:
            link.sync()
        except console.ConsoleError:
            # 刚进服务模式时欢迎 banner 会晚到，sync 失败不致命，下面再发 version。
            pass
        # version 用来吃掉晚到的 banner，否则第一条 read_ow 会撞 EchoMismatch。
        link.command("version", timeout=args.timeout)
        before = link.read_ow(address=SELECTOR, timeout=args.timeout)
        print("SELECTOR before = 0x%04X" % before)
        if before not in (SELECTOR_OFF, SELECTOR_ON):
            print("RESULT FAILED unexpected selector value")
            return 1
        if args.dry:
            print("RESULT OK dry-run")
            return 0
        if before == SELECTOR_OFF:
            print("RESULT OK already-off")
            print("[提示] 拔掉 USB 线，关机后拆下电池静置 30 秒彻底断电，再装回电池正常开机，补丁才生效。")
            return 0
        link.write_ow(value=SELECTOR_OFF, address=SELECTOR, timeout=args.timeout)
        time.sleep(0.3)
        after = link.read_ow(address=SELECTOR, timeout=args.timeout)
        print("SELECTOR after = 0x%04X" % after)
        if after != SELECTOR_OFF:
            print("RESULT FAILED selector did not clear")
            return 1
        print("RESULT OK cleared")
        print("[提示] 拔掉 USB 线，关机后拆下电池静置 30 秒彻底断电，再装回电池正常开机，补丁才生效。")
        return 0
    except Exception as exc:  # 串口/控制台错误一律按失败处理
        print("RESULT FAILED %s: %s" % (type(exc).__name__, exc))
        return 1
    finally:
        try:
            link.close()
        except Exception:
            pass


if __name__ == "__main__":
    sys.exit(main())
