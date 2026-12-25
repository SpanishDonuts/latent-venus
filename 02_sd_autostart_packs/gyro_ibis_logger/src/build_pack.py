# -*- coding: utf-8 -*-
"""构建 gyro_ibis_logger SD 自启包 / Build sd_root/{S9AUTO.BIN,S9GYRO.DAT,S9GYRO.CFG} and build_manifest.json.

    python src/build_pack.py                         build
    python src/build_pack.py --check                 build in memory and compare with the committed files
    python src/build_pack.py --upstream ../lumix-s9-mod   also compare spec/upstream with that repository's git objects (read only)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import layout as L  # noqa: E402
import s9auto_gyro as loader  # noqa: E402
import extension  # noqa: E402
import supervisor  # noqa: E402
from kit.s9mod import card  # noqa: E402

SD_ROOT = os.path.join(L.PACK_ROOT, "sd_root")
MANIFEST = os.path.join(L.PACK_ROOT, "build_manifest.json")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def pin() -> dict:
    with open(os.path.join(L.SPEC_DIR, "upstream.json"), encoding="utf-8") as handle:
        return json.load(handle)


def build() -> tuple[dict, dict]:
    """-> ({file name: bytes}, manifest).  Raises if anything does not match its pin or its limits."""
    problems = L.upstream_problems()
    auto = loader.card_bytes()
    module = card.parse(auto)
    problems += card.verify(module)
    if len(module.body) > loader.MAX_BODY:
        problems.append("S9AUTO.BIN body too large: %d" % len(module.body))
    if problems:
        raise RuntimeError("; ".join(problems))
    sup, ext = supervisor.code(), extension.code()
    files = {"S9AUTO.BIN": auto, "S9GYRO.DAT": L.build_dat(sup, ext), "S9GYRO.CFG": L.default_config()}
    manifest = {
        "pack": "gyro_ibis_logger",
        "version": L.VERSION,
        "target_firmware": "DC-S9 FW 0210",
        "camera_tested": True,
        "camera_tested_modes": ["6K65"],
        "camera_tested_before": [{"version": "1.6", "modes": ["6K65"]}, {"version": "1.5", "modes": ["6KOG"]}, {"version": "1.3", "modes": ["CHECK", "6K30"]}],
        "upstream": pin(),
        "sd_root_files": {name: {"size": len(data), "sha256": sha(data)} for name, data in files.items()},
        "s9auto": {"body_size": len(module.body), "max_body_size": loader.MAX_BODY,
                   "fnv1a32": "0x%08X" % module.header.crc},
        "segments": [{"name": n, "address": "0x%X" % a, "size": len(d), "sha256": sha(d), "in_check_mode": not f & L.F_LOGGER}
                     for n, a, d, f in L.segments(sup, ext)],
        "logger_change": {"address": "0x%X" % L.W_GCSV, "original": "0x%08X" % L.W_GCSV_WORD,
                          "new": "0x%08X" % L.g.branch_word(L.W_GCSV, L.X_ONE_FILE),
                          "effect": "a clip that gets a JSONL gets no GCSV and IBS"},
        "hooks": [{"name": n, "address": "0x%X" % a, "original": "0x%016X" % o, "armed": "0x%016X" % w}
                  for n, a, o, w in L.SITES],
        "memory": {"region": ["0x%X" % L.REGION, "0x%X" % L.REGION_END], "state": "0x%X" % L.STATE,
                   "capacity_seconds": {"with_ibis": L.IBIS_SECONDS, "gcsv_only": L.GCSV_SECONDS}},
        "firmware_words": [{"address": "0x%X" % a, "value": "0x%08X" % v} for a, v in L.FW_ANCHORS],
        "video_4KOG60": {"camera_tested": False, "writes_jsonl": False, "sensor_timing_measured": False,
                         "firmware_words": [{"address": "0x%X" % a, "stock": "0x%016X" % s, "new": "0x%016X" % n}
                                            for a, s, n in L.video_words()]},
        "video_6K65": {"camera_tested": True, "camera_tested_rates_with_logger": ["29.97"], "writes_jsonl": True,
                       "tile_columns_address": "0x%X" % L.TILES_65,
                       "firmware_words": [{"address": "0x%X" % a, "stock": "0x%016X" % s, "new": "0x%016X" % n}
                                          for a, s, n in L.video_words(L.M_6K65)]},
        "modes": {n: v for n, v in L.MODES.items()},
    }
    return files, manifest


def manifest_bytes(manifest: dict) -> bytes:
    return (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def read(path: str) -> bytes:
    with open(path, "rb") as handle:
        return handle.read()


def differences() -> list[str]:
    files, manifest = build()
    out = [n for n, data in files.items() if read(os.path.join(SD_ROOT, n)) != data]
    if read(MANIFEST).replace(b"\r\n", b"\n") != manifest_bytes(manifest):
        out.append("build_manifest.json")
    return out


def compare_upstream(repo: str) -> list[str]:
    p, out = pin(), []
    for name in p["files"]:
        path = "LICENSE" if name == "LICENSE" else p["path"] + "/" + name
        data = subprocess.run(["git", "-C", repo, "show", "%s:%s" % (p["commit"], path)], check=True, capture_output=True).stdout
        if L.lf_sha256(data) != p["files"][name]:
            out.append(name)
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--upstream", metavar="REPO")
    args = parser.parse_args()
    if args.upstream:
        bad = compare_upstream(args.upstream)
        print("upstream: %s" % (", ".join(bad) + " differ" if bad else "identical to the pinned commit"))
        if bad:
            return 1
    if args.check:
        bad = differences()
        print("out of date: " + ", ".join(bad) if bad else "sd_root and build_manifest.json are up to date")
        return 1 if bad else 0
    files, manifest = build()
    os.makedirs(SD_ROOT, exist_ok=True)
    for name, data in files.items():
        with open(os.path.join(SD_ROOT, name), "wb") as handle:
            handle.write(data)
    with open(MANIFEST, "wb") as handle:
        handle.write(manifest_bytes(manifest))
    for name, info in manifest["sd_root_files"].items():
        print("%-11s %6d B  sha256 %s" % (name, info["size"], info["sha256"][:16]))
    print("S9AUTO body %d / %d B" % (manifest["s9auto"]["body_size"], loader.MAX_BODY))
    return 0


if __name__ == "__main__":
    sys.exit(main())
