# -*- coding: utf-8 -*-
"""构建 prores + alli 双文件 SD 自启包（生成 sd_root/S9AUTO.BIN + S9PRMR.DAT 与 build_manifest.json）。"""
from __future__ import annotations

import argparse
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

import format_spec as fs  # noqa: E402
import s9auto_prores_alli as s9auto  # noqa: E402
from kit.s9mod import card  # noqa: E402


def build_all(pack_root: str = PACK_ROOT, p09_optional: bool = False) -> dict:
    """构建并落盘 sd_root/S9AUTO.BIN、sd_root/S9PRMR.DAT 与 build_manifest.json。"""
    spec_dir = os.path.join(pack_root, "spec")
    sd_root = os.path.join(pack_root, "sd_root")
    os.makedirs(sd_root, exist_ok=True)

    dat_bytes, dat_meta = fs.build_dat(spec_dir=spec_dir, p09_optional=p09_optional)
    dat_problems = fs.verify_dat(dat_bytes, spec_dir=spec_dir)
    if dat_problems:
        raise RuntimeError("S9PRMR.DAT 自检失败: %s" % dat_problems)

    auto_bytes = s9auto.card_bytes()
    auto_mod = card.parse(auto_bytes)
    auto_problems = card.verify(auto_mod)
    if auto_problems:
        raise RuntimeError("S9AUTO.BIN S9C1 校验失败: %s" % auto_problems)
    if len(auto_mod.body) > s9auto.MAX_S9C1_BODY:
        raise RuntimeError("S9AUTO.BIN body 超限: %d > %d"
                           % (len(auto_mod.body), s9auto.MAX_S9C1_BODY))

    auto_path = os.path.join(sd_root, "S9AUTO.BIN")
    dat_path = os.path.join(sd_root, "S9PRMR.DAT")
    with open(auto_path, "wb") as handle:
        handle.write(auto_bytes)
    with open(dat_path, "wb") as handle:
        handle.write(dat_bytes)

    manifest = {
        "pack": "prores_alli",
        "target_firmware": "DC-S9 MC8259 FW 0210",
        "p09_optional": bool(p09_optional),
        "sd_root_files": {
            "S9AUTO.BIN": {
                "size": len(auto_bytes),
                "body_size": len(auto_mod.body),
                "max_body_size": s9auto.MAX_S9C1_BODY,
                "sha256": hashlib.sha256(auto_bytes).hexdigest(),
                "magic": "0x%08X" % auto_mod.header.magic,
                "tag": "0x%08X" % auto_mod.header.reserved,
                "fnv1a32": "0x%08X" % auto_mod.header.crc,
                "data_offset": s9auto.data_offset(),
            },
            "S9PRMR.DAT": {
                "size": dat_meta["size"],
                "sha256": dat_meta["sha256"],
                "magic": dat_meta["magic"],
                "fw_tag": dat_meta["fw_tag"],
                "flags": dat_meta["flags"],
                "payload_len": dat_meta["payload_len"],
                "payload_fnv": dat_meta["payload_fnv"],
                "gate_count": dat_meta["gate_count"],
                "ptr_count": dat_meta["ptr_count"],
                "table0_off": dat_meta["table0_off"],
                "table0_len": dat_meta["table0_len"],
                "table1_off": dat_meta["table1_off"],
                "table1_len": dat_meta["table1_len"],
            },
        },
        "alloc": {
            "api": "0x%X" % s9auto.ALLOC,
            "free_api": "0x%X" % s9auto.FREE,
            "alloc_size": fs.ALLOC_SIZE,
            "dat_max_read": fs.DAT_MAX_READ,
            "persist_report_off": fs.PERSIST_REPORT_OFF,
        },
        "gates": [
            {
                "name": g["name"],
                "part": g["part"],
                "va": "0x%X" % g["va"],
                "stock": "0x%016X" % g["stock"],
                "patch": "0x%016X" % g["patch"],
                "flags": g["flags"],
            }
            for g in dat_meta["gates"]
        ],
        "pointers": [
            {
                "name": p["name"],
                "source": p["source"],
                "va": "0x%X" % p["va"],
                "stock": "0x%016X" % p["stock"],
                "table_off": "0x%X" % p["table_off"],
                "flags": p["flags"],
            }
            for p in dat_meta["ptrs"]
        ],
    }

    manifest_path = os.path.join(pack_root, "build_manifest.json")
    with open(manifest_path, "w", encoding="utf-8") as handle:
        json.dump(manifest, handle, ensure_ascii=False, indent=2)
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="构建 prores + alli 双文件 SD 自启包")
    parser.add_argument("--p09-optional", action="store_true",
                        help="将 P09 门禁 0x11F0ED7F8 标为可选（默认关闭：全 17 项严格原子）")
    args = parser.parse_args()

    manifest = build_all(p09_optional=args.p09_optional)
    a = manifest["sd_root_files"]["S9AUTO.BIN"]
    d = manifest["sd_root_files"]["S9PRMR.DAT"]
    print("Built prores_alli pack (p09_optional=%s):" % manifest["p09_optional"])
    print("  S9AUTO.BIN : %d B (body %d / %d B) fnv=%s sha256=%s"
          % (a["size"], a["body_size"], a["max_body_size"], a["fnv1a32"], a["sha256"][:16]))
    print("  S9PRMR.DAT : %d B (payload %d B) fnv=%s sha256=%s"
          % (d["size"], d["payload_len"], d["payload_fnv"], d["sha256"][:16]))
    print("  gates=%d ptrs=%d manifest=build_manifest.json"
          % (d["gate_count"], d["ptr_count"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
