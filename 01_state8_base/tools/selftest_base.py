# -*- coding: utf-8 -*-
"""01_state8_base 独立性自检：验证离线归档、相对路径与运行工具链可完全脱离源仓库独立工作。"""
from __future__ import annotations

import hashlib
import importlib
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


class Checker:
    """收集并汇总离线判据。"""

    def __init__(self) -> None:
        self.total = 0
        self.failed: list[str] = []

    def check(self, cond: bool, name: str, detail: str = "") -> None:
        self.total += 1
        mark = "ok  " if cond else "FAIL"
        suffix = ("  " + detail) if (not cond and detail) else ""
        print("[%s] %s%s" % (mark, name, suffix))
        if not cond:
            self.failed.append("%s%s" % (name, suffix))


def main() -> int:
    c = Checker()

    # 1. archive/state8/tools/verify_archive.py -> 270/270 exit 0
    verify_script = os.path.join(
        ROOT, "archive", "state8", "tools", "verify_archive.py")
    c.check(os.path.isfile(verify_script), "verify_archive.py 存在")
    proc = subprocess.run(
        [sys.executable, "-X", "utf8", verify_script, "--json"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    c.check(proc.returncode == 0, "verify_archive.py 返回码 == 0",
            "rc=%d stderr=%s" % (proc.returncode, proc.stderr.strip()))
    try:
        vdoc = json.loads(proc.stdout)
    except Exception as exc:  # noqa: BLE001
        vdoc = {}
        c.check(False, "verify_archive.py JSON 解析", str(exc))
    c.check(vdoc.get("passed") is True
            and vdoc.get("total") == 270
            and vdoc.get("failed") == 0,
            "verify_archive.py 270/270 全绿",
            "total=%s failed=%s" % (vdoc.get("total"), vdoc.get("failed")))

    # 2. 扫描所有可运行 .py 与运行时 JSON，禁止残留上游仓路径
    forbidden_repo = "lumix-s9" + "-end"
    forbidden_win1 = "D:" + "/DSH"
    forbidden_win2 = "D:" + "\\DSH"
    bad_hits: list[str] = []
    docs_prefix = os.path.abspath(
        os.path.join(ROOT, "archive", "state8", "docs")) + os.sep
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d != "__pycache__"]
        for fn in filenames:
            full = os.path.abspath(os.path.join(dirpath, fn))
            if full.startswith(docs_prefix):
                continue
            if fn.endswith(".py") or full.endswith(os.path.join("install_backup", "manifest.json")):
                with open(full, "r", encoding="utf-8", errors="ignore") as handle:
                    text = handle.read()
                if any(tok in text for tok in (forbidden_repo, forbidden_win1, forbidden_win2)):
                    bad_hits.append(os.path.relpath(full, ROOT))
    c.check(not bad_hits, "所有可运行脚本与 backup manifest 不含旧仓库/绝对盘符路径",
            "命中 %s" % bad_hits)

    # 3. 导入核心模块并验证 __file__ 全部落在 01_state8_base 内
    root_abs = os.path.abspath(ROOT) + os.sep
    modules = {}
    for name in ("core", "flash", "installflow", "hookcheck",
                 "blockfnv", "bootrehearsal", "card"):
        mod = importlib.import_module("kit.s9mod." + name)
        modules[name] = mod
        mod_file = os.path.abspath(mod.__file__ or "")
        c.check(mod_file.startswith(root_abs),
                "kit.s9mod.%s 来自本底座" % name, mod_file)

    core = modules["core"]
    flash = modules["flash"]
    installflow = modules["installflow"]
    hookcheck = modules["hookcheck"]
    card = modules["card"]

    # 4. 离线规划 / 镜像 / 备份自检
    inst = installflow.install_plan()
    uninst8 = installflow.uninstall_plan(8)
    uninst7 = installflow.uninstall_plan(7)
    c.check(len(inst) == 8 and inst[0].state_before == 0 and inst[-1].state_after == 8,
            "install_plan() 为 8 步 (0->8)", "len=%d" % len(inst))
    c.check(len(uninst8) == 8 and uninst8[0].state_before == 8 and uninst8[-1].state_after == 0,
            "uninstall_plan(8) 为 8 步 (8->0)", "len=%d" % len(uninst8))
    c.check(len(uninst7) == 7 and uninst7[0].state_before == 7 and uninst7[-1].state_after == 0,
            "uninstall_plan(7) 为 7 步 (7->0)", "len=%d" % len(uninst7))

    imgs = hookcheck.expected_images()
    for name, rel_card, expected_size in (
        ("loader", "fw21-loader.bin", 944),
        ("wrapper", "fw21-wrapper.bin", 136),
    ):
        addr, data = imgs[name]
        res_blob = open(os.path.join(ROOT, "res", "card", rel_card), "rb").read()
        arch_blob = open(os.path.join(
            ROOT, "archive", "legacy-reference", "card", rel_card), "rb").read()
        c.check(len(data) == expected_size and data == res_blob == arch_blob,
                "hookcheck %s 镜像两份副本逐字节一致 (%d B @ 0x%X)"
                % (name, expected_size, addr))

    pers_path = os.path.join(ROOT, "build", "card", "S9PERS.BIN")
    c.check(os.path.isfile(pers_path), "build/card/S9PERS.BIN 存在")
    with open(pers_path, "rb") as handle:
        pers_raw = handle.read()
    pers_mod = card.parse(pers_raw)
    pers_problems = card.verify(pers_mod)
    c.check(pers_mod.kind == "autorun" and not pers_problems,
            "S9PERS.BIN 解析与校验通过 (%d B)" % len(pers_raw),
            str(pers_problems))

    manifest_path = os.path.join(ROOT, "build", "install_backup", "manifest.json")
    manifest = json.load(open(manifest_path, "r", encoding="utf-8"))
    sectors = manifest.get("sectors", [])
    c.check(len(sectors) == 7, "install_backup/manifest.json 含 7 个扇区",
            "len=%d" % len(sectors))
    layout = json.load(open(os.path.join(ROOT, "data", "flash_layout.json"),
                            "r", encoding="utf-8"))
    survey_rows = layout.get("survey", {}).get("state_table", [])
    state0_row = [r for r in survey_rows if r.get("state") == 0][0]
    state0_pins = [int(p, 16) for p in state0_row["pins"]]
    c.check(len(state0_pins) == 7, "flash_layout.json state0 含 7 个 pin")
    addr_to_idx = {s.address: s.index for s in core.FLASH_SECTORS}
    for item in sectors:
        addr = int(item["address"], 16)
        idx = addr_to_idx[addr]
        rel_p = item["path"]
        full_p = os.path.join(ROOT, rel_p)
        c.check(not os.path.isabs(rel_p) and os.path.isfile(full_p),
                "备份 %s 使用有效相对路径" % item["address"], rel_p)
        raw = open(full_p, "rb").read()
        c.check(len(raw) == 512, "备份 %s 长度 == 512 B" % item["address"])
        c.check(hashlib.sha256(raw).hexdigest() == item["sha256"],
                "备份 %s sha256 与 manifest 一致" % item["address"])
        c.check(core.fnv1a32(raw) == state0_pins[idx],
                "备份 %s FNV 与 state0 pin[%d] 一致 (0x%08X)"
                % (item["address"], idx, state0_pins[idx]))

    c.check(len(flash.expected_triplet(0)) == 3 and len(flash.expected_triplet(8)) == 3,
            "flash.expected_triplet(0/8) 可用")

    # 5. _install.py 安全加固与 CLI 无串口烟雾检查
    install_src = open(os.path.join(ROOT, "build", "_install.py"),
                       "r", encoding="utf-8").read()
    c.check("assert_firmware" in install_src,
            "build/_install.py 含 sess.assert_firmware() 机型固件护栏")
    c.check("sess.close" in install_src,
            "build/_install.py 含 finally sess.close() 释放串口")

    help_res = subprocess.run(
        [sys.executable, "-X", "utf8", "build/_install.py", "--help"],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    c.check(help_res.returncode == 0, "CLI 烟雾 build/_install.py --help 退出 0")
    for flag in ("--probe-state", "--offline", "--port", "--out", "--skip-start-check"):
        c.check(flag in help_res.stdout,
                "build/_install.py --help 含 %s" % flag)

    smoke_cmds = (
        ("build/_install.py --plan --offline",
         [sys.executable, "-X", "utf8", "build/_install.py", "--plan", "--offline"]),
        ("build/_install.py --plan --offline uninstall",
         [sys.executable, "-X", "utf8", "build/_install.py", "--plan", "--offline",
          "--chain", "uninstall", "--from-state", "8"]),
        ("build/_fnv8.py --help",
         [sys.executable, "-X", "utf8", "build/_fnv8.py", "--help"]),
        ("s9.py hookcheck --help",
         [sys.executable, "-X", "utf8", "s9.py", "hookcheck", "--help"]),
        ("tools/exit_service.py --help",
         [sys.executable, "-X", "utf8", "tools/exit_service.py", "--help"]),
    )
    for label, cmd in smoke_cmds:
        res = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                             encoding="utf-8")
        c.check(res.returncode == 0, "CLI 烟雾 %s 退出 0" % label,
                "rc=%d err=%s" % (res.returncode, res.stderr.strip()[:200]))

    print("\n底座自检完成：%d 项，通过 %d，失败 %d" % (
        c.total, c.total - len(c.failed), len(c.failed)))
    return 0 if not c.failed else 3


if __name__ == "__main__":
    sys.exit(main())
