# -*- coding: utf-8 -*-
"""S9 一键工具主程序（Python 实现，中文菜单）。

批处理壳 `S9_一键刷入工具.bat` 只负责 `chcp 65001` + 探测 Python + 转发参数；
所有含中文的界面与交互逻辑都放在这里，避免 cmd.exe 解析 UTF-8 多字节行时错位。

命令行：
    python -X utf8 tools/s9_tool.py                      # 交互菜单
    python -X utf8 tools/s9_tool.py --selftest           # 纯离线全套自检（零串口）
    python -X utf8 tools/s9_tool.py --deploy-sd PATH     # 部署并校验双文件到指定目录/盘符
    python -X utf8 tools/s9_tool.py --port COM4          # 指定串口进入菜单
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.dirname(TOOLS_DIR)
ROOT = os.path.dirname(BASE_DIR)
PACK_DIR = os.path.join(ROOT, "02_sd_autostart_packs", "prores_alli")
SD_SRC = os.path.join(PACK_DIR, "sd_root")
PORT_FILE = os.path.join(BASE_DIR, "build", "s9_tool_port.txt")
DEFAULT_PORT = "COM3"

PY = [sys.executable, "-X", "utf8"]


# ---------------------------------------------------------------- 基础设施 ----

def clear() -> None:
    """清屏。"""
    os.system("cls" if os.name == "nt" else "clear")


def run(cmd, cwd=None) -> int:
    """跑一条子命令并回显命令行。"""
    print("$ " + " ".join(cmd), flush=True)
    try:
        return subprocess.run(cmd, cwd=cwd).returncode
    except Exception as exc:  # noqa: BLE001
        print("[错误] 命令执行失败: %s: %s" % (type(exc).__name__, exc))
        return 1


def pause() -> None:
    """等待回车。"""
    try:
        input("按回车键返回菜单...")
    except (EOFError, KeyboardInterrupt):
        pass


def load_port() -> str:
    """读上次保存的串口号。"""
    try:
        with open(PORT_FILE, "r", encoding="utf-8") as handle:
            value = handle.read().strip()
        return value or DEFAULT_PORT
    except Exception:  # noqa: BLE001
        return DEFAULT_PORT


def save_port(port: str) -> None:
    """保存当前串口号。"""
    try:
        os.makedirs(os.path.dirname(PORT_FILE), exist_ok=True)
        with open(PORT_FILE, "w", encoding="utf-8") as handle:
            handle.write(port)
    except Exception as exc:  # noqa: BLE001
        print("[提示] 串口号保存失败: %s" % exc)


def base_py(*parts: str):
    """构造以 01_state8_base 为工作目录的 python 命令。"""
    return PY + list(parts)


# ------------------------------------------------------------------ 动作 ----

def run_selftest() -> int:
    """离线全套自检：State 8 归档 + 底座独立自检 + prores_alli 全链彩排。"""
    steps = (
        ("State 8 离线归档自证 (verify_archive.py)", base_py(
            os.path.join(BASE_DIR, "archive", "state8", "tools", "verify_archive.py"),
            "--quiet")),
        ("底座独立自检 (selftest_base.py)", base_py(
            os.path.join(BASE_DIR, "tools", "selftest_base.py"))),
        ("prores_alli 全链 ARM64 彩排 (test_prores_alli_pack.py)", base_py(
            os.path.join(PACK_DIR, "tests", "test_prores_alli_pack.py"))),
    )
    for title, cmd in steps:
        print("\n=== %s ===" % title, flush=True)
        code = run(cmd)
        if code != 0:
            print("[失败] %s 返回码 %d" % (title, code))
            return 1
    print("\n[通过] 离线全套自检全部全绿！")
    return 0


def deploy_sd(target: str, interactive: bool) -> int:
    """把 sd_root/S9AUTO.BIN + S9PRMR.DAT 复制到目标并逐字节 SHA-256 回读核验。"""
    raw = (target or "").strip().strip('"')
    if not raw:
        print("[错误] 目标路径为空")
        return 2
    if len(raw) == 1 and raw.isalpha():
        drv = raw.upper() + ":\\"
    elif len(raw) == 2 and raw[1] == ":" and raw[0].isalpha():
        drv = raw.upper() + "\\"
    else:
        drv = raw
    norm = os.path.abspath(drv)
    sys_root = os.path.abspath(os.environ.get("SystemRoot", "C:\\Windows")).lower()
    is_c_root = len(norm) <= 3 and norm.lower().startswith("c:")
    if is_c_root or norm.lower().startswith(sys_root) or (
            interactive and norm.lower().startswith("c:\\")):
        print("[错误] 安全拒绝：不允许向系统盘或 C: 根目录写入:", norm)
        return 2
    parent = os.path.dirname(norm.rstrip("\\/"))
    if (not interactive) and (not is_c_root) and os.path.isdir(parent):
        os.makedirs(norm, exist_ok=True)
    if not os.path.isdir(norm):
        print("[错误] 目标目录或盘符不存在:", norm)
        return 1

    files = ("S9AUTO.BIN", "S9PRMR.DAT")
    for name in files:
        if not os.path.isfile(os.path.join(SD_SRC, name)):
            print("[错误] 缺少源文件:", name)
            return 1

    ok = True
    for name in files:
        src = os.path.join(SD_SRC, name)
        dst = os.path.join(norm, name)
        want = hashlib.sha256(open(src, "rb").read()).hexdigest()
        shutil.copy2(src, dst)
        got = hashlib.sha256(open(dst, "rb").read()).hexdigest()
        print("  [%s] %d B 写入 %s sha256=%s match=%s"
              % (name, os.path.getsize(dst), dst, got[:16], want == got))
        ok = ok and (want == got)
    print("[通过] SD 卡双文件复制并 SHA-256 回读核验一致！" if ok
          else "[失败] 复制后哈希不一致！")
    return 0 if ok else 1


def probe(port: str) -> int:
    """串口只读探测：RAM 持久链存活 + Flash 当前 State。"""
    print("--- RAM 持久链存活检查 (s9.py hookcheck --source serial) ---")
    # 必须显式给 --source serial：默认 offline 只打印计划、根本不读相机，而且返回码是 0，
    # 会被误读成 patch-live。
    code = run(base_py("s9.py", "hookcheck", "--source", "serial", "--port", port),
               cwd=BASE_DIR)
    print("   (hookcheck 返回码 %d：0=patch-live，3=未激活或非 State8 态，1=通信错误)"
          % code)
    print("   [说明] 服务模式下看到 patch-absent 属正常：钩子 / wrapper / loader 是由")
    print("          Flash 里的 State 8 补丁在【正常开机】时写进 RAM 的；只有正常开机之后")
    print("          （再进服务模式复查）才可能看到 patch-live。")
    print("\n--- Flash 三块 FNV 只读识别 (_install.py --probe-state) ---")
    code2 = run(base_py("build/_install.py", "--probe-state", "--port", port),
                cwd=BASE_DIR)
    if code2 == 0:
        print("[完成] 串口状态探测完成。")
    else:
        print("[提示] Flash 状态探测返回码 %d（若未处于服务模式或串口被占用，请先核对端口）。"
              % code2)
    return 0 if code2 == 0 else 3


def install_state8(port: str) -> int:
    """Flash State 0 -> State 8 八步安装。"""
    print("=" * 72)
    print("  即将把 DC-S9 (FW 0210) Flash 从 State 0 刷入 State 8 持久化底座")
    print("=" * 72)
    print("  安全前置要求：")
    print("  1. 相机必须为 DC-S9 (MC8259 / 固件 0210)，且已通过 USB 进入服务模式 (%s)。" % port)
    print("  2. 脚本会在写 Flash 前自动校对固件指纹与当前 State（非 State 0 将自动安全拒写）。")
    print("  3. 刷写期间（约 1~4 分钟）切勿拔掉 USB 线、关闭电源或移除电池。")
    print("-" * 72)
    print("[前置检查] 先运行离线底座与归档校验...")
    if run(base_py(os.path.join(BASE_DIR, "tools", "selftest_base.py"))) != 0:
        print("[中止] 离线自检未通过，禁止刷写 Flash！")
        return 3
    print()
    answer = input("请输入大写 YES 确认开始刷写 State 8（输入其他任意内容取消）: ")
    if answer.strip() != "YES":
        print("[取消] 未输入 YES，未执行任何写入。")
        return 0
    code = run(base_py("build/_install.py", "--chain", "install", "--steps", "8",
                       "--verify", "--port", port), cwd=BASE_DIR)
    if code != 0:
        print("[警告] 刷写过程未正常完成（退出码 %d）！" % code)
        print("       请勿盲目拔电重启！先查看上方日志中的当前状态与恢复提示。")
        return 1
    # 刷完立刻跑 hookcheck 没有意义：RAM 侧的钩子要等【正常开机】才由 Flash 补丁写入，
    # 服务模式下必然是 patch-absent。这里改为复读 Flash 三块 FNV 确认已到 State 8。
    print("\n[核验] 复读 Flash 三块 FNV，确认已到 State 8...")
    code2 = run(base_py("build/_install.py", "--probe-state", "--port", port),
                cwd=BASE_DIR)
    if code2 != 0:
        print("[警告] Flash 状态复核未通过（退出码 %d）。请勿断电重启，先看上方日志。"
              % code2)
        return 1
    print("[说明] Flash 已到 State 8。RAM 侧的钩子 / wrapper / loader 要等【正常开机】时")
    print("       由 Flash 补丁写入；服务模式下 hookcheck 一定显示 patch-absent，属正常。")
    if input("\n是否立即执行 exit_service 清除 0x9340 以便断电重启? [Y/N]: "
             ).strip().upper() == "Y":
        run(base_py("tools/exit_service.py", "--port", port), cwd=BASE_DIR)
        print("\n[提示] 请拔掉 USB 线，关机后拆下电池静置 30 秒彻底断电，")
        print("       再装回电池正常开机（不要按服务模式三键组合），开机链才会真正生效。")
    else:
        print("\n" + "!" * 72)
        print("  [严重警告] 未清除 0x9340：相机断电后仍会进入服务模式，正常开机流程不会执行，")
        print("             Flash 里的 State 8 开机链不会被应用，卡上的 S9AUTO.BIN 永远不会被")
        print("             读取——表现就是「已刷入未执行」。")
        print("             必须先执行菜单 [5] 清除 0x9340，再拆电池 30 秒彻底断电后重启。")
        print("!" * 72)
    return 0


def exit_service(port: str) -> int:
    """服务模式收尾：USB 选择子 0x9340 归零。"""
    code = run(base_py("tools/exit_service.py", "--port", port), cwd=BASE_DIR)
    print("\n[提示] 若 RESULT OK：请拔掉 USB 线，关机后拆下电池静置 30 秒彻底断电，")
    print("       再装回电池正常开机（不要按服务模式三键组合），补丁才生效。")
    return code


def uninstall_state8(port: str) -> int:
    """Flash State 8 -> State 0 完整卸载。"""
    print("=" * 72)
    print("  完整卸载 State 8 持久化底座并还原回原厂 State 0")
    print("=" * 72)
    print("  操作内容：revert-1 (8 -> 7) + restore-1..7 (7 -> 0)，写回原厂 State 0 备份。")
    print("  脚本会在写入前自动核对当前 Flash 起始状态。")
    print("-" * 72)
    answer = input("请输入大写 UNINSTALL 确认卸载 Flash 底座（其他任意键取消）: ")
    if answer.strip() != "UNINSTALL":
        print("[取消] 未输入 UNINSTALL，未执行任何操作。")
        return 0
    code = run(base_py("build/_install.py", "--chain", "uninstall", "--from-state", "8",
                       "--verify", "--port", port), cwd=BASE_DIR)
    if code != 0:
        print("[提示] 卸载命令返回码 %d，请查看上方输出确认状态。" % code)
        return code
    if input("\nFlash 已还原。是否立即运行 exit_service 清除 0x9340? [Y/N]: "
             ).strip().upper() == "Y":
        run(base_py("tools/exit_service.py", "--port", port), cwd=BASE_DIR)
    return 0


def set_port(port: str) -> str:
    """扫描本机串口并切换当前端口。"""
    print("--- 本机当前可用串口列表 ---")
    run(PY + ["-c",
              "import serial.tools.list_ports as lp; "
              "ports = list(lp.comports()); "
              "print('\\n'.join('  %s : %s' % (p.device, p.description) "
              "for p in ports) if ports else '  (未检测到串口设备)')"])
    print("-" * 28)
    answer = input("请输入新的串口号（例如 COM3 / COM4，直接回车保持 %s）: " % port).strip()
    if answer:
        port = answer.upper()
        save_port(port)
    print("[设置] 当前串口已设为: %s" % port)
    return port


def rebuild_pack() -> int:
    """重新构建 prores_alli 自启包并跑全链彩排。"""
    print("请选择构建模式：")
    print("  [1] 默认严格模式（全 17 项预检一致才生效，推荐首选）")
    print("  [2] 备用可选模式（--p09-optional：若实机 phase=2 时 P09 未就绪，仅跳过 P09）")
    print("  [0] 返回主菜单")
    mode = input("请选择 [0-2]: ").strip()
    if mode == "0":
        return 0
    cmd = base_py(os.path.join(PACK_DIR, "src", "build_pack.py"))
    if mode == "1":
        pass
    elif mode == "2":
        cmd.append("--p09-optional")
    else:
        print("[提示] 无效选择")
        return 0
    if run(cmd) != 0:
        print("[失败] 构建失败！")
        return 1
    print("\n[验证] 正在对重构建产物执行全链 ARM64 彩排测试...")
    return run(base_py(os.path.join(PACK_DIR, "tests", "test_prores_alli_pack.py")))


# ------------------------------------------------------------------ 菜单 ----

def menu(port: str) -> int:
    """交互主菜单。"""
    while True:
        clear()
        print("=" * 72)
        print("  DC-S9 (FW 0210) State 8 持久化底座 + prores_alli SD 自启 一键工具")
        print("=" * 72)
        print("  项目目录 : %s" % ROOT)
        print("  Python   : %s" % sys.executable)
        print("  当前串口 : %s" % port)
        print("-" * 72)
        print("  [1] 离线全套自检（零串口：State 8 归档 + 底座 + 全链 ARM64 彩排）")
        print("  [2] 探测相机当前状态（只读串口：RAM hookcheck + Flash 状态 0..8）")
        print("  [3] 刷入 State 8 持久化底座（Flash State 0 -> 8，含起始态护栏与 FNV 校验）")
        print("  [4] 部署 prores_alli 双文件自启包到 SD 卡根目录（自动 SHA-256 校验）")
        print("  [5] 退出服务模式（清除 USB 选择子 0x9340，准备拆电池 30 秒彻底断电后重启）")
        print("  [6] 完整卸载还原回原厂 State 0（Flash State 8 -> 0）")
        print("  [7] 切换 / 扫描本机串口号（当前：%s）" % port)
        print("  [8] 重新构建 prores_alli 自启包（支持严格模式 / P09 可选备用模式）")
        print("  [0] 退出")
        print("=" * 72)
        try:
            choice = input("请选择操作编号 [0-8]: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0

        if choice == "0":
            print("再见。")
            return 0
        if choice == "1":
            run_selftest()
        elif choice == "2":
            probe(port)
        elif choice == "3":
            install_state8(port)
        elif choice == "4":
            print("=" * 72)
            print("  部署 prores_alli 双文件自启包到相机 SD 卡根目录")
            print("=" * 72)
            print("  源目录: %s" % SD_SRC)
            print("  文件  : S9AUTO.BIN + S9PRMR.DAT")
            print("-" * 72)
            target = input("请输入相机 SD 卡盘符（例如 E 或 H，禁止输入 C）: ")
            deploy_sd(target, interactive=True)
        elif choice == "5":
            exit_service(port)
        elif choice == "6":
            uninstall_state8(port)
        elif choice == "7":
            port = set_port(port)
        elif choice == "8":
            rebuild_pack()
        else:
            print("[提示] 无效选项: %r" % choice)
        pause()


def main() -> int:
    """入口。"""
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass

    parser = argparse.ArgumentParser(prog="s9_tool.py", description="S9 一键工具")
    parser.add_argument("--selftest", action="store_true", help="纯离线全套自检（零串口）")
    parser.add_argument("--deploy-sd", dest="deploy_sd", default="",
                        help="部署并校验双文件到指定目录/盘符")
    parser.add_argument("--port", default="", help="串口号（默认读取上次保存值或 COM3）")
    args = parser.parse_args()

    if args.selftest:
        return run_selftest()
    if args.deploy_sd:
        return deploy_sd(args.deploy_sd, interactive=False)
    return menu(args.port.strip().upper() or load_port())


if __name__ == "__main__":
    sys.exit(main())
