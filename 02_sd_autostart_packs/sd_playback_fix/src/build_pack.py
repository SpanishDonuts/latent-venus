# -*- coding: utf-8 -*-
"""构建 sd_playback_fix 单文件 SD 自启包（生成 sd_root/S9AUTO.BIN 与 build_manifest.json）。"""
from __future__ import annotations

import hashlib
import json
import os
import sys

SRC_DIR = os.path.dirname(os.path.abspath(__file__))
PACK_ROOT = os.path.dirname(SRC_DIR)
PROJECT_ROOT = os.path.dirname(os.path.dirname(PACK_ROOT))
BASE_DIR = os.path.join(PROJECT_ROOT, "01_state8_base")

if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import s9auto_sd_playback_fix as s9auto  # noqa: E402
from kit.s9mod import card  # noqa: E402


def build_all(pack_root: str = PACK_ROOT) -> dict:
    """构建并落盘 sd_root/S9AUTO.BIN 与 build_manifest.json。"""
    spec_dir = os.path.join(pack_root, "spec")
    sd_root = os.path.join(pack_root, "sd_root")
    os.makedirs(sd_root, exist_ok=True)

    spec = s9auto.load_spec(spec_dir)
    auto_bytes = s9auto.card_bytes()
    auto_mod = card.parse(auto_bytes)
    auto_problems = card.verify(auto_mod)
    if auto_problems:
        raise RuntimeError("S9AUTO.BIN S9C1 校验失败: %s" % auto_problems)
    if len(auto_mod.body) > s9auto.MAX_S9C1_BODY:
        raise RuntimeError("S9AUTO.BIN body 超限: %d > %d"
                           % (len(auto_mod.body), s9auto.MAX_S9C1_BODY))

    # 静态门禁：零 svc、零 adrp、包含 ic ialluis
    insns = card.disassemble(auto_mod.body[:s9auto.report_offset()])
    if any(r["mnemonic"] == "svc" for r in insns):
        raise RuntimeError("S9AUTO.BIN 含有禁止的 svc 指令")
    if any(r["mnemonic"] == "adrp" for r in insns):
        raise RuntimeError("S9AUTO.BIN 含有禁止的 adrp 指令（非 4B PIC）")
    if not any(r["mnemonic"] == "ic" and "ialluis" in r["op_str"] for r in insns):
        raise RuntimeError("S9AUTO.BIN 缺少跨核 ic ialluis 指令")

    auto_path = os.path.join(sd_root, "S9AUTO.BIN")
    with open(auto_path, "wb") as handle:
        handle.write(auto_bytes)

    manifest = {
        "pack": spec["pack"],
        "target_firmware": spec["target_firmware"],
        "linux_version": spec["linux_version"],
        "sd_root_files": {
            "S9AUTO.BIN": {
                "size": len(auto_bytes),
                "body_size": len(auto_mod.body),
                "max_body_size": s9auto.MAX_S9C1_BODY,
                "sha256": hashlib.sha256(auto_bytes).hexdigest(),
                "magic": "0x%08X" % auto_mod.header.magic,
                "tag": "0x%08X" % auto_mod.header.reserved,
                "fnv1a32": "0x%08X" % auto_mod.header.crc,
                "report_offset": s9auto.report_offset(),
            }
        },
        "ddr_alias": spec["ddr_alias"],
        "patches": spec["patches"],
        "rtos_apis": spec["rtos_apis"],
        "verification": spec["verification"],
    }

    manifest_path = os.path.join(pack_root, "build_manifest.json")
    with open(manifest_path, "w", encoding="utf-8") as handle:
        json.dump(manifest, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    return manifest


def main() -> int:
    manifest = build_all(PACK_ROOT)
    info = manifest["sd_root_files"]["S9AUTO.BIN"]
    print("sd_playback_fix 构建完成:")
    print("  S9AUTO.BIN: %d B (body %d/%d B) FNV=%s sha256=%s"
          % (info["size"], info["body_size"], info["max_body_size"],
             info["fnv1a32"], info["sha256"][:16]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
