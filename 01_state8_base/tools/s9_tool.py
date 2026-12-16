# -*- coding: utf-8 -*-
"""S9 一键工具主程序（中英双语界面 / S9 One-Click Tool, bilingual UI）。

批处理壳 `S9_一键刷入工具.bat` 只负责 `chcp 65001` + 探测 Python + 转发参数；
所有界面与交互逻辑都放在这里，避免 cmd.exe 解析 UTF-8 多字节行时错位。

The thin `.bat` launcher only sets UTF-8, locates Python and forwards arguments;
all menu and interaction logic lives here. Default is `--lang both` (Chinese +
English). `--lang zh` or `--lang en` selects one language.

命令行 / Command line:
    python -X utf8 tools/s9_tool.py [--lang both|zh|en]                 # 交互菜单 / menu
    python -X utf8 tools/s9_tool.py --selftest                          # 纯离线全套自检 / offline self-test
    python -X utf8 tools/s9_tool.py --deploy-sd PATH                    # 部署并校验双文件 / deploy & verify SD files
    python -X utf8 tools/s9_tool.py --port COM4 [--lang en]             # 指定串口进入菜单 / choose port and open menu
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
LANG = "both"  # both | zh | en

SEP = "=" * 72
DASH = "-" * 72


# ------------------------------------------------------------ bilingual UI ----

def say(zh: str, en: str) -> None:
    """按当前语言模式输出：中文行 + 英文行（默认双语并列）。"""
    if LANG in ("both", "zh"):
        print(zh, flush=True)
    if LANG in ("both", "en"):
        print(en, flush=True)


def hdr(title_zh: str, title_en: str) -> None:
    print(SEP)
    say("  " + title_zh, "  " + title_en)
    print(SEP)


def ask(prompt_zh: str, prompt_en: str) -> str:
    """双语提示并读取一行输入。"""
    if LANG == "zh":
        return input(prompt_zh + ": ")
    if LANG == "en":
        return input(prompt_en + ": ")
    return input(prompt_zh + "\n" + prompt_en + "\n> ")


# ---------------------------------------------------------------- 基础设施 ----

def clear() -> None:
    """清屏 / Clear screen."""
    os.system("cls" if os.name == "nt" else "clear")


def run(cmd, cwd=None) -> int:
    """跑一条子命令并回显命令行 / Run a child command and echo it."""
    print("$ " + " ".join(cmd), flush=True)
    try:
        return subprocess.run(cmd, cwd=cwd).returncode
    except Exception as exc:  # noqa: BLE001
        say("[错误] 命令执行失败: %s: %s" % (type(exc).__name__, exc),
            "[ERROR] Command failed: %s: %s" % (type(exc).__name__, exc))
        return 1


def pause() -> None:
    """等待回车 / Wait for Enter."""
    try:
        if LANG == "en":
            input("Press Enter to return to the menu...")
        elif LANG == "zh":
            input("按回车键返回菜单...")
        else:
            input("按回车键返回菜单... / Press Enter to return to the menu...")
    except (EOFError, KeyboardInterrupt):
        pass


def load_port() -> str:
    """读上次保存的串口号 / Load the last saved serial port."""
    try:
        with open(PORT_FILE, "r", encoding="utf-8") as handle:
            value = handle.read().strip()
        return value or DEFAULT_PORT
    except Exception:  # noqa: BLE001
        return DEFAULT_PORT


def save_port(port: str) -> None:
    """保存当前串口号 / Save the current serial port."""
    try:
        os.makedirs(os.path.dirname(PORT_FILE), exist_ok=True)
        with open(PORT_FILE, "w", encoding="utf-8") as handle:
            handle.write(port)
    except Exception as exc:  # noqa: BLE001
        say("[提示] 串口号保存失败: %s" % exc,
            "[INFO] Could not save the serial port: %s" % exc)


def base_py(*parts: str):
    """构造以 01_state8_base 为工作目录的 python 命令。"""
    return PY + list(parts)


# ------------------------------------------------------------------ 动作 ----

def run_selftest() -> int:
    """离线全套自检：State 8 归档 + 底座独立自检 + prores_alli 全链彩排。"""
    steps = (
        ("State 8 离线归档自证 / State 8 offline archive proof (verify_archive.py)", base_py(
            os.path.join(BASE_DIR, "archive", "state8", "tools", "verify_archive.py"),
            "--quiet")),
        ("底座独立自检 / Base self-test (selftest_base.py)", base_py(
            os.path.join(BASE_DIR, "tools", "selftest_base.py"))),
        ("prores_alli 全链 ARM64 彩排 / prores_alli full ARM64 rehearsal (test_prores_alli_pack.py)", base_py(
            os.path.join(PACK_DIR, "tests", "test_prores_alli_pack.py"))),
    )
    for title, cmd in steps:
        print("\n=== %s ===" % title, flush=True)
        code = run(cmd)
        if code != 0:
            say("[失败] %s 返回码 %d" % (title.split(" / ")[0], code),
                "[FAILED] %s exited with code %d" % (title.split(" / ")[-1], code))
            return 1
    say("\n[通过] 纯离线全套自检通过（未连接相机，未读写 Flash）。",
        "[PASS] Full offline self-test passed (no camera connected, no flash read or write).")
    return 0


def deploy_sd(target: str, interactive: bool) -> int:
    """把 sd_root/S9AUTO.BIN + S9PRMR.DAT 复制到目标并逐字节 SHA-256 回读核验。"""
    raw = (target or "").strip().strip('"')
    if not raw:
        say("[错误] 目标路径为空", "[ERROR] Target path is empty")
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
        say("[错误] 安全拒绝：不允许向系统盘或 C: 根目录写入: " + norm,
            "[ERROR] Refused for safety: writing to the system drive or C: root is not allowed: " + norm)
        return 2
    parent = os.path.dirname(norm.rstrip("\\/"))
    if (not interactive) and (not is_c_root) and os.path.isdir(parent):
        os.makedirs(norm, exist_ok=True)
    if not os.path.isdir(norm):
        say("[错误] 目标目录或盘符不存在: " + norm,
            "[ERROR] Target directory or drive does not exist: " + norm)
        return 1

    files = ("S9AUTO.BIN", "S9PRMR.DAT")
    for name in files:
        if not os.path.isfile(os.path.join(SD_SRC, name)):
            say("[错误] 缺少源文件: " + name, "[ERROR] Missing source file: " + name)
            return 1

    ok = True
    for name in files:
        src = os.path.join(SD_SRC, name)
        dst = os.path.join(norm, name)
        with open(src, "rb") as handle:
            want = hashlib.sha256(handle.read()).hexdigest()
        shutil.copy2(src, dst)
        with open(dst, "rb") as handle:
            got = hashlib.sha256(handle.read()).hexdigest()
        print("  [%s] %d B -> %s sha256=%s match=%s"
              % (name, os.path.getsize(dst), dst, got[:16], want == got))
        ok = ok and (want == got)
    say("[通过] SD 卡双文件复制并 SHA-256 回读核验一致！" if ok
        else "[失败] 复制后哈希不一致！",
        "[PASS] SD-card files copied and SHA-256 read-back matches." if ok
        else "[FAILED] Hash mismatch after copy.")
    return 0 if ok else 1


def probe(port: str) -> int:
    """串口只读探测：RAM 持久链存活 + Flash 当前 State。"""
    say("--- RAM 持久链存活检查 (s9.py hookcheck --source serial) ---",
        "--- RAM persistence chain check (s9.py hookcheck --source serial) ---")
    # 必须显式给 --source serial：默认 offline 只打印计划、根本不读相机，而且返回码是 0，
    # 会被误读成 patch-live。
    code = run(base_py("s9.py", "hookcheck", "--source", "serial", "--port", port),
               cwd=BASE_DIR)
    say("   (hookcheck 返回码 %d：0=patch-live（RAM 持久链在线）；3=patch-absent（RAM 钩子未在线）；其他=通信或工具错误)" % code,
        "   (hookcheck exit code %d: 0=patch-live (RAM chain loaded); 3=patch-absent (hooks not loaded); other=serial/tool error)" % code)
    say("   [说明] 服务模式下看到 patch-absent 属正常：RAM 里的钩子 / wrapper / loader 是",
        "   [NOTE] patch-absent is normal in Service Mode: the RAM hooks / wrapper / loader are")
    say("          Flash 中的 State 8 持久化补丁在【正常开机】时写入的；服务模式不走该路径。",
        "          installed by the State 8 flash patch only during a NORMAL boot; Service Mode skips that path.")
    say("          只有先正常开机、再进服务模式复查，才可能看到 patch-live。",
        "          patch-live can only appear after a normal boot followed by a Service Mode re-check.")
    say("\n--- Flash 三块 FNV 只读识别 (_install.py --probe-state) ---",
        "\n--- Read-only Flash identification by three block FNVs (_install.py --probe-state) ---")
    code2 = run(base_py("build/_install.py", "--probe-state", "--port", port),
                cwd=BASE_DIR)
    if code2 == 0:
        say("[完成] 串口状态探测完成。",
            "[DONE] Serial state probe completed.")
    else:
        say("[提示] Flash 状态探测返回码 %d（若未处于服务模式或串口被占用，请先核对端口）。"
            % code2,
            "[INFO] Flash probe exited with code %d (check that the camera is in Service Mode and the port is free)."
            % code2)
    return 0 if code2 == 0 else 3


def install_state8(port: str) -> int:
    """Flash State 0 -> State 8 八步安装。"""
    hdr("即将把 DC-S9 (FW 0210) Flash 刷入 State 8 持久化底座（支持断点续传）",
        "About to flash the State 8 persistent base into DC-S9 (FW 0210) flash (resumable)")
    say("  安全前置要求：",
        "  Safety prerequisites:")
    say("  1. 相机必须为 DC-S9 (MC8259 / 固件 0210)，且已通过 USB 进入服务模式 (%s)。" % port,
        "  1. Camera must be a DC-S9 (MC8259 / firmware 0210) in Service Mode over USB (%s)." % port)
    say("  2. 写入前自动只读实测当前 Flash State：State 0 全新刷入；State 1..7 为上次",
        "  2. Current Flash State is probed read-only before writing: State 0 starts fresh; State 1..7 is")
    say("     中断留下的中间态，将自动断点续传，从当前 State 继续剩余步骤；State 8 表示",
        "     an interrupted install and will resume from the measured state; State 8 means already")
    say("     已安装完成，会直接安全退出，不重复刷写。",
        "     installed and exits safely without rewriting.")
    say("     （如需彻底重刷，可先执行菜单 [6] 完整卸载回 State 0，再回来执行本项。）",
        "     (To reinstall from scratch, first use menu [6] to uninstall back to State 0.)")
    say("  3. 刷写期间（约 1~4 分钟）切勿拔掉 USB 线、关闭电源或移除电池。",
        "  3. During flashing (about 1-4 minutes) do NOT unplug USB, power off or remove the battery.")
    print(DASH)
    say("[前置检查] 先运行离线底座与归档校验...",
        "[PRECHECK] Running offline base and archive verification...")
    if run(base_py(os.path.join(BASE_DIR, "tools", "selftest_base.py"))) != 0:
        say("[中止] 离线自检未通过，禁止刷写 Flash！",
            "[ABORT] Offline self-test failed; flash writing is blocked.")
        return 3
    print()
    answer = ask("请输入大写 YES 确认开始刷写 State 8（输入其他任意内容取消）",
                 "Type YES in capitals to confirm writing State 8 (anything else cancels)")
    if answer.strip() != "YES":
        say("[取消] 未输入 YES，未执行任何写入。",
            "[CANCELLED] YES was not entered; nothing was written.")
        return 0
    code = run(base_py("build/_install.py", "--chain", "install", "--steps", "8",
                       "--resume", "--verify", "--port", port), cwd=BASE_DIR)
    if code != 0:
        say("[警告] 刷写过程未正常完成（退出码 %d）！" % code,
            "[WARNING] Flashing did not complete normally (exit code %d)." % code)
        say("       请勿盲目拔电重启！先查看上方日志中的当前状态与恢复提示。",
            "       Do not unplug or reboot blindly. Read the state and recovery advice in the log above.")
        return 1
    # 刷完立刻跑 hookcheck 没有意义：RAM 侧的钩子要等【正常开机】才由 Flash 补丁写入，
    # 服务模式下必然是 patch-absent。这里改为复读 Flash 三块 FNV 确认已到 State 8。
    say("\n[核验] 复读 Flash 三块 FNV，确认当前 Flash 为 State 8...",
        "\n[VERIFY] Re-reading the three Flash block FNVs to confirm State 8...")
    code2 = run(base_py("build/_install.py", "--verify-state", "8", "--port", port),
                cwd=BASE_DIR)
    if code2 != 0:
        say("[警告] State 8 复核未通过（退出码 %d）。请勿断电重启，先看上方日志。"
            % code2,
            "[WARNING] State 8 verification failed (exit code %d). Do not power off; read the log above."
            % code2)
        return 1
    say("[核验通过] 当前 Flash 实测为 State 8。",
        "[VERIFIED] The flash currently measures as State 8.")
    say("         （若上方日志显示「无需重复刷写」，说明本次未写入任何字节。）",
        "         (If the log says no rewrite was needed, no bytes were written in this run.)")
    say("[说明] 这是 Flash 里的持久化底座，本次服务模式会话中尚未生效；RAM 侧的",
        "[NOTE] This is the persistent base in flash; it is not active in this Service Mode session yet.")
    say("       钩子 / wrapper / loader 要等【正常开机】时才会由它写入，所以现在跑",
        "       Hooks / wrapper / loader are written by it only on a NORMAL boot, so hookcheck now")
    say("       hookcheck 仍会显示 patch-absent，属正常现象。",
        "       still reporting patch-absent is expected.")
    answer = ask("\n是否立即执行 exit_service 清除 0x9340，以便退出服务模式并断电重启? [Y/N]",
                 "\nRun exit_service now to clear 0x9340, leave Service Mode and allow a power-cycle? [Y/N]")
    if answer.strip().upper() == "Y":
        code3 = run(base_py("tools/exit_service.py", "--port", port), cwd=BASE_DIR)
        if code3 == 0:
            say("\n[提示] 请确认上方出现 RESULT OK。随后拔掉 USB 线，关机后拆下电池静置 30 秒彻底断电，",
                "\n[INFO] Confirm RESULT OK above. Then unplug USB, power off, remove the battery and wait 30 seconds,")
            say("       装回电池后正常开机（不要按服务模式三键组合）。正常开机后 State 8 持久化底座才会生效。",
                "       reinstall the battery and boot normally (not the Service Mode key combo). State 8 then becomes active.")
        else:
            say("\n[警告] exit_service 返回码 %d，0x9340 可能尚未清除。请查看上方日志，或改用菜单 [5]。" % code3,
                "\n[WARNING] exit_service exited with code %d; 0x9340 may still be set. Read the log above or use menu [5]." % code3)
    else:
        print("\n" + "!" * 72)
        say("  [注意] 尚未清除 0x9340：Flash 已写入 State 8，但相机仍停留在服务模式；",
            "  [ATTENTION] 0x9340 is still set: flash holds State 8 but the camera remains in Service Mode.")
        say("         此时断电重启不会执行正常开机流程，持久化补丁不会生效，表现为",
            "         A power-cycle now will not run the normal boot path, so the patch will not take effect.")
        say("         「已刷入未执行」。",
            "         This appears as flashed-but-not-executed.")
        say("             必须先执行菜单 [5] 清除 0x9340，再拆电池 30 秒彻底断电后重启。",
            "         First use menu [5] to clear 0x9340, then remove the battery for 30 seconds and boot normally.")
        print("!" * 72)
    return 0


def exit_service(port: str) -> int:
    """服务模式收尾：USB 选择子 0x9340 归零。"""
    code = run(base_py("tools/exit_service.py", "--port", port), cwd=BASE_DIR)
    say("\n[提示] 本操作只负责清除 0x9340 以退出服务模式，不会刷写或卸载 Flash。",
        "\n[INFO] This only clears 0x9340 to leave Service Mode; it does not flash or uninstall anything.")
    if code == 0:
        say("       若上方出现 RESULT OK：请拔掉 USB 线，关机后拆下电池静置 30 秒彻底断电，",
            "       If RESULT OK appears above: unplug USB, power off, remove the battery and wait 30 seconds,")
        say("       再装回电池正常开机（不要按服务模式三键组合）。",
            "       reinstall the battery and boot normally (not the Service Mode key combo).")
        say("       Flash 为 State 8 时正常开机后持久化底座生效；已卸载回 State 0 时按原厂状态启动。",
            "       With State 8 the base activates on normal boot; with State 0 the camera boots stock.")
    else:
        say("       [警告] exit_service 返回码 %d，请先查看上方日志，不要直接断电。" % code,
            "       [WARNING] exit_service exited with code %d; read the log above before powering off." % code)
    return code


def uninstall_state8(port: str) -> int:
    """Flash State 1..8 -> State 0 完整卸载（支持断点续传）。"""
    hdr("完整卸载持久化底座并还原回原厂 State 0（支持断点续传）",
        "Fully uninstall the persistent base and restore stock State 0 (resumable)")
    say("  操作内容：写入前自动只读实测当前 Flash State；",
        "  The current Flash State is measured read-only before writing:")
    say("            State 8        ：先 revert-1(8->7)，再 restore-1..7(7->0)；",
        "            State 8        : revert-1 (8->7), then restore-1..7 (7->0);")
    say("            State 1..7     ：从实测状态执行剩余 restore 步骤，逐步回到 State 0；",
        "            State 1..7     : run the remaining restore steps from the measured state back to State 0;")
    say("            State 0        ：已是原厂态，直接安全退出，不写 Flash。",
        "            State 0        : already stock; exit safely without writing Flash.")
    say("  每一步都会从原厂 State 0 备份逐步写回；无需手动指定 --from-state。",
        "  Each step writes back from the stock State 0 backup; no manual --from-state is needed.")
    print(DASH)
    answer = ask("请输入大写 UNINSTALL 确认卸载 Flash 底座（其他任意键取消）",
                 "Type UNINSTALL in capitals to confirm uninstalling the flash base (anything else cancels)")
    if answer.strip() != "UNINSTALL":
        say("[取消] 未输入 UNINSTALL，未执行任何操作。",
            "[CANCELLED] UNINSTALL was not entered; nothing was done.")
        return 0
    code = run(base_py("build/_install.py", "--chain", "uninstall",
                       "--resume", "--verify", "--port", port), cwd=BASE_DIR)
    if code != 0:
        say("[提示] 卸载命令返回码 %d，请查看上方输出确认状态。" % code,
            "[INFO] Uninstall exited with code %d; read the output above to confirm the state." % code)
        return code
    say("\n[核验] 复读 Flash 三块 FNV，确认已回到原厂 State 0...",
        "\n[VERIFY] Re-reading the three Flash block FNVs to confirm stock State 0...")
    code2 = run(base_py("build/_install.py", "--verify-state", "0", "--port", port),
                cwd=BASE_DIR)
    if code2 != 0:
        say("[警告] State 0 复核未通过（退出码 %d）。请勿断电重启，先看上方日志。" % code2,
            "[WARNING] State 0 verification failed (exit code %d). Do not power off; read the log above." % code2)
        return 1
    say("[核验通过] 当前 Flash 实测为原厂 State 0，持久化底座已卸载。",
        "[VERIFIED] Flash currently measures as stock State 0; the persistent base is uninstalled.")
    say("           （若上方日志显示「无需卸载」，说明本次未写入任何字节。）",
        "           (If the log says no uninstall was needed, no bytes were written in this run.)")
    answer = ask("\nFlash 已还原。是否立即运行 exit_service 清除 0x9340 以退出服务模式? [Y/N]",
                 "\nFlash is restored. Run exit_service now to clear 0x9340 and leave Service Mode? [Y/N]")
    if answer.strip().upper() == "Y":
        code3 = run(base_py("tools/exit_service.py", "--port", port), cwd=BASE_DIR)
        if code3 == 0:
            say("\n[提示] 请确认上方出现 RESULT OK。随后拔掉 USB 线，关机后拆下电池静置 30 秒彻底断电，",
                "\n[INFO] Confirm RESULT OK above. Then unplug USB, power off, remove the battery and wait 30 seconds,")
            say("       装回电池正常开机（不要按服务模式三键组合）。Flash 已是 State 0，将以原厂状态启动。",
                "       reinstall the battery and boot normally (not the Service Mode key combo). Flash is State 0 and boots stock.")
        else:
            say("\n[警告] exit_service 返回码 %d，0x9340 可能尚未清除。请查看上方日志，或改用菜单 [5]。" % code3,
                "\n[WARNING] exit_service exited with code %d; 0x9340 may still be set. Read the log above or use menu [5]." % code3)
    else:
        say("\n[提示] 未清除 0x9340，相机仍停留在服务模式；需要退出时请执行菜单 [5] 后再断电重启。",
            "\n[INFO] 0x9340 is still set and the camera remains in Service Mode; use menu [5] before power-cycling.")
    return 0


def set_port(port: str) -> str:
    """扫描本机串口并切换当前端口。"""
    say("--- 本机当前可用串口列表 ---", "--- Available serial ports on this computer ---")
    run(PY + ["-c",
              "import serial.tools.list_ports as lp; "
              "ports = list(lp.comports()); "
              "print('\\n'.join('  %s : %s' % (p.device, p.description) "
              "for p in ports) if ports else '  (no serial port detected)')"])
    print("-" * 28)
    answer = ask("请输入新的串口号（例如 COM3 / COM4，直接回车保持 %s）" % port,
                 "Enter the new serial port (e.g. COM3 / COM4; press Enter to keep %s)" % port).strip()
    if answer:
        port = answer.upper()
        save_port(port)
    if answer:
        say("[设置] 当前串口已设为: %s" % port,
            "[SET] Current serial port: %s" % port)
    else:
        say("[保持] 当前串口仍为: %s" % port,
            "[KEEP] Current serial port remains: %s" % port)
    return port


def rebuild_pack() -> int:
    """重新构建 prores_alli 自启包并跑全链彩排。"""
    say("请选择构建模式：", "Choose a build mode:")
    say("  [1] 默认严格模式（全 17 项预检一致才生效，推荐首选）",
        "  [1] Default strict mode (all 17 preflight checks must agree; recommended)")
    say("  [2] 备用可选模式（--p09-optional：若实机 phase=2 时 P09 未就绪，仅跳过 P09）",
        "  [2] Optional fallback mode (--p09-optional: skip only P09 if it is not ready when phase=2)")
    say("  [0] 返回主菜单", "  [0] Back to main menu")
    mode = ask("请选择 [0-2]", "Choose [0-2]").strip()
    if mode == "0":
        return 0
    cmd = base_py(os.path.join(PACK_DIR, "src", "build_pack.py"))
    if mode == "1":
        pass
    elif mode == "2":
        cmd.append("--p09-optional")
    else:
        say("[提示] 无效选择", "[INFO] Invalid choice")
        return 0
    if run(cmd) != 0:
        say("[失败] 构建失败！", "[FAILED] Build failed.")
        return 1
    say("\n[验证] 正在对重构建产物执行全链 ARM64 彩排测试...",
        "\n[VERIFY] Running the full ARM64 rehearsal test against the rebuilt artifacts...")
    return run(base_py(os.path.join(PACK_DIR, "tests", "test_prores_alli_pack.py")))


# ------------------------------------------------------------------ 菜单 ----

def menu(port: str) -> int:
    """交互主菜单 / Interactive main menu."""
    while True:
        clear()
        print(SEP)
        say("  DC-S9 (FW 0210) State 8 持久化底座 + prores_alli SD 自启 一键工具",
            "  DC-S9 (FW 0210) State 8 persistent base + prores_alli SD autostart | One-Click Tool")
        print(SEP)
        print("  项目目录 / Project : %s" % ROOT)
        print("  Python             : %s" % sys.executable)
        say("  当前串口 : %s" % port, "  Serial   : %s" % port)
        print(DASH)
        say("  [1] 离线全套自检（零串口：State 8 归档 + 底座 + 全链 ARM64 彩排）",
            "  [1] Full offline self-test (no serial: State 8 archive + base + ARM64 rehearsal)")
        say("  [2] 探测相机当前状态（只读串口：RAM 持久链是否在线 + Flash 当前 State 0..8）",
            "  [2] Probe camera state read-only (RAM persistence chain + current Flash State 0..8)")
        say("  [3] 刷入 State 8 持久化底座（自动探测状态：0 全新刷 / 1..7 断点续传 / 8 已装好，直接退出）",
            "  [3] Flash State 8 base (auto-detect: 0 fresh / 1..7 resume / 8 already installed, exit)")
        say("  [4] 部署 prores_alli 双文件自启包到 SD 卡根目录（自动 SHA-256 校验）",
            "  [4] Deploy prores_alli two-file pack to the SD card root (SHA-256 verified)")
        say("  [5] 退出服务模式并清除 USB 选择子 0x9340（完成后拔线、拆电池 30 秒断电，再正常开机）",
            "  [5] Leave Service Mode and clear USB selector 0x9340 (then unplug, remove battery 30s, boot normally)")
        say("  [6] 完整卸载并还原原厂 State 0（自动探测状态：1..8 断点续卸 / 0 已是原厂，直接退出）",
            "  [6] Fully uninstall back to stock State 0 (auto-detect: 1..8 resume / 0 already stock, exit)")
        say("  [7] 切换 / 扫描本机串口号（当前：%s）" % port,
            "  [7] Scan / change serial port (current: %s)" % port)
        say("  [8] 重新构建 prores_alli 自启包（支持严格模式 / P09 可选备用模式）",
            "  [8] Rebuild the prores_alli pack (strict mode / optional-P09 fallback)")
        say("  [0] 退出", "  [0] Exit")
        print(SEP)
        try:
            choice = ask("请选择操作编号 [0-8]", "Choose an option [0-8]").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0

        if choice == "0":
            say("再见。", "Goodbye.")
            return 0
        if choice == "1":
            run_selftest()
        elif choice == "2":
            probe(port)
        elif choice == "3":
            install_state8(port)
        elif choice == "4":
            hdr("部署 prores_alli 双文件自启包到相机 SD 卡根目录",
                "Deploy the prores_alli two-file pack to the camera SD card root")
            say("  源目录: %s" % SD_SRC, "  Source: %s" % SD_SRC)
            say("  文件  : S9AUTO.BIN + S9PRMR.DAT", "  Files : S9AUTO.BIN + S9PRMR.DAT")
            print(DASH)
            target = ask("请输入相机 SD 卡盘符（例如 E 或 H，禁止输入 C）",
                         "Enter the camera SD card drive letter (e.g. E or H; C is forbidden)")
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
            say("[提示] 无效选项: %r" % choice, "[INFO] Invalid option: %r" % choice)
        pause()


def main() -> int:
    """入口 / Entry point."""
    global LANG
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass

    parser = argparse.ArgumentParser(
        prog="s9_tool.py",
        description="S9 一键工具（中英双语）/ S9 One-Click Tool (bilingual Chinese/English)")
    parser.add_argument("--lang", choices=("both", "zh", "en"), default="both",
                        help="界面语言 / interface language: both (default), zh, en")
    parser.add_argument("--selftest", action="store_true",
                        help="纯离线全套自检，零串口 / full offline self-test (no serial)")
    parser.add_argument("--deploy-sd", dest="deploy_sd", default="",
                        help="部署并校验双文件到指定目录/盘符 / deploy and verify both files to PATH or drive")
    parser.add_argument("--port", default="",
                        help="串口号（默认读取上次保存值或 COM3）/ serial port (default: saved value or COM3)")
    parser.add_argument("--install", action="store_true",
                        help="直接进入 State 8 刷写流程（自动探测状态并断点续传）/ enter State 8 install flow (auto-detect and resume)")
    parser.add_argument("--uninstall", action="store_true",
                        help="直接进入卸载还原流程（自动探测状态并断点续传）/ enter uninstall flow (auto-detect and resume)")
    args = parser.parse_args()
    LANG = args.lang

    if args.selftest:
        return run_selftest()
    if args.deploy_sd:
        return deploy_sd(args.deploy_sd, interactive=False)
    port = args.port.strip().upper() or load_port()
    if args.install:
        return install_state8(port)
    if args.uninstall:
        return uninstall_state8(port)
    return menu(port)


if __name__ == "__main__":
    sys.exit(main())
