# -*- coding: utf-8 -*-
"""PMR1 数据格式与规格校验（S9PRMR.DAT，用于 prores + alli 双文件 SD 自启包）。

`S9PRMR.DAT` 由 `A:\\S9AUTO.BIN` 在开机 phase==2 时调用固件 `ALLOC (0x11CA5EEE0)`
直接读入动态堆内存。表项与菜单/格式表紧密打包在同一连续块中，因此所有数据指针均可
直接写为 `alloc_buf + table_off`，无需再硬编码 `0x11E5B4000..0x11E5B6000`。
"""
from __future__ import annotations

import hashlib
import json
import os
import struct
from typing import Any, Dict, List, Optional, Tuple

PACK_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_SPEC_DIR = os.path.join(PACK_ROOT, "spec")

PMR1_MAGIC = 0x31524D50  # b"PMR1" little-endian
FW_TAG_0210 = 0x00000210
HEADER_SIZE = 0x40
HEADER_FORMAT = "<16I"
RECORD_SIZE = 0x20
RECORD_FORMAT = "<QQQQ"

ALLOC_SIZE = 0x1000
DAT_MAX_READ = 0x0F00
PERSIST_REPORT_OFF = 0x0F00
REPORT_BYTES = 0x60
REPORT_MAGIC = 0x524D5250  # b"PRMR" little-endian

FLAG_ICACHE = 1
FLAG_OPTIONAL = 2
DAT_FLAG_P09_OPTIONAL = 1

EEPROM_LO = 0x10F810000
EEPROM_HI = 0x10F9163FF
RAM_WINDOW_LO = 0x10F926000
RAM_WINDOW_HI = 0x120000000

FNV_OFFSET_BASIS = 0x811C9DC5
FNV_PRIME = 0x01000193

ST_OK = 0x53396D00
ST_CARD = 0x53396D01
ST_BAD_PHASE = 0x53396D02
ST_ALLOC_FAIL = 0x53396D03
ST_DAT_READ = 0x53396D04
ST_DAT_MAGIC = 0x53396D05
ST_DAT_TAG = 0x53396D06
ST_DAT_LEN = 0x53396D07
ST_DAT_FNV = 0x53396D08
ST_PRECHECK_GATE = 0x53396D09
ST_PRECHECK_PTR = 0x53396D0A
ST_VERIFY_FAIL = 0x53396D0B

STATUS_NAMES: Dict[int, str] = {
    ST_OK: "ST_OK",
    ST_CARD: "ST_CARD",
    ST_BAD_PHASE: "ST_BAD_PHASE",
    ST_ALLOC_FAIL: "ST_ALLOC_FAIL",
    ST_DAT_READ: "ST_DAT_READ",
    ST_DAT_MAGIC: "ST_DAT_MAGIC",
    ST_DAT_TAG: "ST_DAT_TAG",
    ST_DAT_LEN: "ST_DAT_LEN",
    ST_DAT_FNV: "ST_DAT_FNV",
    ST_PRECHECK_GATE: "ST_PRECHECK_GATE",
    ST_PRECHECK_PTR: "ST_PRECHECK_PTR",
    ST_VERIFY_FAIL: "ST_VERIFY_FAIL",
}

EXPECTED_SPEC_SHA256: Dict[str, str] = {
    "prores_add.json": "4e0392b25f2502bffca4fcf494a23ade6b6f6b57a0cf0f6ca4587fb711de858f",
    "prores_add_blob.bin": "60f46d019c5ab86580a152d9f0746ee15b074cadd3d7e468655d7f8759a3fa34",
    "alli_add.json": "c1e39276099712f58b102f7c2dc0ea40e0124609add2f53bae5a6c22faff10f4",
    "alli_menu_table.bin": "eb0502439b3b96712116731b8a52e376db80674a82779aa37b09e98e52639eb8",
}

LEGACY_FORBIDDEN_VAS = frozenset((0x11E5AAA00, 0x11E5B4000, 0x11E5B5F00))


def fnv1a32(data: bytes) -> int:
    """计算与固件 loader 一致的 FNV-1a32。"""
    value = FNV_OFFSET_BASIS
    for byte in data:
        value ^= byte
        value = (value * FNV_PRIME) & 0xFFFFFFFF
    return value


def align16(value: int) -> int:
    """向上对齐到 16 字节。"""
    return (value + 15) & ~15


def is_eeprom_forbidden(va: int) -> bool:
    """判断 8 字节写入 [va, va+8) 是否触及 EEPROM 禁区 0x10F810000..0x10F9163FF。"""
    return not (va + 8 <= EEPROM_LO or va > EEPROM_HI)


def assert_va_safe(va: int, label: str = "") -> None:
    """校验单条写入站点：8 字节对齐、在 RAM 窗口内且绝不触碰 EEPROM 禁区。"""
    if va % 8 != 0:
        raise ValueError("%s 地址未 8 字节对齐: 0x%X" % (label, va))
    if is_eeprom_forbidden(va):
        raise ValueError("%s 地址落入 EEPROM 禁区: 0x%X" % (label, va))
    if not (RAM_WINDOW_LO <= va and va + 8 <= RAM_WINDOW_HI):
        raise ValueError("%s 地址越出 RAM 窗口: 0x%X" % (label, va))


def load_specs(spec_dir: str = DEFAULT_SPEC_DIR) -> Dict[str, Any]:
    """读取并校验 spec/ 下四份上游规格文件与表格二进制。"""
    for filename, exp_sha in EXPECTED_SPEC_SHA256.items():
        path = os.path.join(spec_dir, filename)
        if not os.path.isfile(path):
            raise FileNotFoundError("缺少规格文件: %s" % path)
        raw = open(path, "rb").read()
        actual = hashlib.sha256(raw).hexdigest()
        if actual != exp_sha:
            raise ValueError("%s sha256 不符: %s != %s" % (filename, actual, exp_sha))

    prores_json = json.load(open(os.path.join(spec_dir, "prores_add.json"), "r", encoding="utf-8"))
    alli_json = json.load(open(os.path.join(spec_dir, "alli_add.json"), "r", encoding="utf-8"))
    prores_blob = open(os.path.join(spec_dir, "prores_add_blob.bin"), "rb").read()
    alli_blob = open(os.path.join(spec_dir, "alli_menu_table.bin"), "rb").read()

    if len(prores_blob) != 80 or prores_blob != bytes.fromhex(prores_json["blobs"][0]["data_hex"]):
        raise ValueError("prores_add_blob.bin 与 prores_add.json data_hex 不一致")
    if len(alli_blob) != 2240 or alli_blob != bytes.fromhex(alli_json["blobs"][0]["data_hex"]):
        raise ValueError("alli_menu_table.bin 与 alli_add.json data_hex 不一致")

    prores_legacy_va = int(prores_json["blobs"][0]["va"], 16)
    alli_legacy_va = int(alli_json["blobs"][0]["va"], 16)

    gates: List[Dict[str, Any]] = []
    ptrs: List[Dict[str, Any]] = []

    for q in prores_json["qwords"]:
        va = int(q["va"], 16)
        stock = int(q["stock"], 16)
        patch = int(q["patch"], 16)
        flags_list = q.get("flags", [])
        if "code" in flags_list:
            gates.append({
                "source": "prores",
                "name": q.get("name", ""),
                "part": q.get("part", ""),
                "va": va,
                "stock": stock,
                "patch": patch,
                "flags": FLAG_ICACHE,
            })
        else:
            if patch != prores_legacy_va:
                raise ValueError("非预期 prores ptr 目标 0x%X (va=0x%X)" % (patch, va))
            ptrs.append({
                "source": "prores",
                "name": q.get("name", "ptr"),
                "part": q.get("part", ""),
                "va": va,
                "stock": stock,
                "table_index": 0,
                "flags": 0,
            })

    for q in alli_json["qwords"]:
        va = int(q["va"], 16)
        stock = int(q["stock"], 16)
        patch = int(q["patch"], 16)
        flags_list = q.get("flags", [])
        if patch == alli_legacy_va:
            ptrs.append({
                "source": "alli",
                "name": q.get("name", ""),
                "part": q.get("part", ""),
                "va": va,
                "stock": stock,
                "table_index": 1,
                "flags": FLAG_ICACHE if "code" in flags_list else 0,
            })
        else:
            gates.append({
                "source": "alli",
                "name": q.get("name", ""),
                "part": q.get("part", ""),
                "va": va,
                "stock": stock,
                "patch": patch,
                "flags": FLAG_ICACHE,
            })

    if len(gates) != 5 or len(ptrs) != 12:
        raise ValueError("门禁与指针条数异常: gates=%d ptrs=%d" % (len(gates), len(ptrs)))

    all_vas = [g["va"] for g in gates] + [p["va"] for p in ptrs]
    if len(all_vas) != len(set(all_vas)):
        raise ValueError("存在重复站点 VA")
    for item in gates + ptrs:
        assert_va_safe(item["va"], item["name"])

    return {
        "prores_json": prores_json,
        "alli_json": alli_json,
        "prores_blob": prores_blob,
        "alli_blob": alli_blob,
        "gates": gates,
        "ptrs": ptrs,
    }


def build_dat(spec_dir: str = DEFAULT_SPEC_DIR,
              p09_optional: bool = False) -> Tuple[bytes, Dict[str, Any]]:
    """构建 S9PRMR.DAT 载荷及元信息字典。"""
    specs = load_specs(spec_dir)
    gates = [dict(item) for item in specs["gates"]]
    ptrs = [dict(item) for item in specs["ptrs"]]
    table0 = specs["prores_blob"]
    table1 = specs["alli_blob"]

    if p09_optional:
        for gate in gates:
            if gate.get("part") == "P09":
                gate["flags"] |= FLAG_OPTIONAL

    gate_off = HEADER_SIZE
    ptr_off = gate_off + len(gates) * RECORD_SIZE
    table0_off = align16(ptr_off + len(ptrs) * RECORD_SIZE)
    table1_off = align16(table0_off + len(table0))
    total_size = table1_off + len(table1)
    if total_size > DAT_MAX_READ:
        raise ValueError("S9PRMR.DAT 超出读上限: %d > %d" % (total_size, DAT_MAX_READ))
    if (total_size - 0x10) % 4 != 0:
        raise ValueError("S9PRMR.DAT payload_len 非 4 字节对齐: %d" % (total_size - 0x10))

    buf = bytearray(total_size)
    for index, gate in enumerate(gates):
        struct.pack_into(
            RECORD_FORMAT,
            buf,
            gate_off + index * RECORD_SIZE,
            gate["va"],
            gate["stock"],
            gate["patch"],
            gate["flags"],
        )

    table_offsets = {0: table0_off, 1: table1_off}
    for index, ptr in enumerate(ptrs):
        t_off = table_offsets[ptr["table_index"]]
        ptr["table_off"] = t_off
        struct.pack_into(
            RECORD_FORMAT,
            buf,
            ptr_off + index * RECORD_SIZE,
            ptr["va"],
            ptr["stock"],
            t_off,
            ptr["flags"],
        )

    buf[table0_off:table0_off + len(table0)] = table0
    buf[table1_off:table1_off + len(table1)] = table1

    dat_flags = DAT_FLAG_P09_OPTIONAL if p09_optional else 0
    payload_len = total_size - 0x10
    struct.pack_into(
        HEADER_FORMAT,
        buf,
        0,
        PMR1_MAGIC,
        payload_len,
        0,  # placeholder for payload_fnv
        FW_TAG_0210,
        dat_flags,
        gate_off,
        len(gates),
        ptr_off,
        len(ptrs),
        table0_off,
        len(table0),
        table1_off,
        len(table1),
        0,
        0,
        0,
    )
    payload_fnv = fnv1a32(bytes(buf[0x10:]))
    struct.pack_into("<I", buf, 0x08, payload_fnv)

    raw = bytes(buf)
    meta = {
        "size": total_size,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "magic": "0x%08X" % PMR1_MAGIC,
        "fw_tag": "0x%08X" % FW_TAG_0210,
        "flags": dat_flags,
        "p09_optional": bool(p09_optional),
        "payload_len": payload_len,
        "payload_fnv": "0x%08X" % payload_fnv,
        "gate_off": gate_off,
        "gate_count": len(gates),
        "ptr_off": ptr_off,
        "ptr_count": len(ptrs),
        "table0_off": table0_off,
        "table0_len": len(table0),
        "table1_off": table1_off,
        "table1_len": len(table1),
        "gates": gates,
        "ptrs": ptrs,
    }
    return raw, meta


def parse_dat(raw: bytes) -> Dict[str, Any]:
    """解析 S9PRMR.DAT。"""
    if len(raw) < HEADER_SIZE:
        raise ValueError("S9PRMR.DAT 长度不足头长: %d" % len(raw))
    fields = struct.unpack_from(HEADER_FORMAT, raw, 0)
    (
        magic,
        payload_len,
        payload_fnv,
        fw_tag,
        flags,
        gate_off,
        gate_count,
        ptr_off,
        ptr_count,
        table0_off,
        table0_len,
        table1_off,
        table1_len,
        r0,
        r1,
        r2,
    ) = fields

    gates: List[Dict[str, int]] = []
    for i in range(gate_count):
        off = gate_off + i * RECORD_SIZE
        if off + RECORD_SIZE > len(raw):
            break
        va, stock, patch, rec_flags = struct.unpack_from(RECORD_FORMAT, raw, off)
        gates.append({"va": va, "stock": stock, "patch": patch, "flags": rec_flags})

    ptrs: List[Dict[str, int]] = []
    for i in range(ptr_count):
        off = ptr_off + i * RECORD_SIZE
        if off + RECORD_SIZE > len(raw):
            break
        va, stock, table_off, rec_flags = struct.unpack_from(RECORD_FORMAT, raw, off)
        ptrs.append({"va": va, "stock": stock, "table_off": table_off, "flags": rec_flags})

    return {
        "size": len(raw),
        "magic": magic,
        "payload_len": payload_len,
        "payload_fnv": payload_fnv,
        "computed_fnv": fnv1a32(raw[0x10:]) if len(raw) >= 0x10 else 0,
        "fw_tag": fw_tag,
        "flags": flags,
        "gate_off": gate_off,
        "gate_count": gate_count,
        "ptr_off": ptr_off,
        "ptr_count": ptr_count,
        "table0_off": table0_off,
        "table0_len": table0_len,
        "table1_off": table1_off,
        "table1_len": table1_len,
        "reserved": (r0, r1, r2),
        "gates": gates,
        "ptrs": ptrs,
        "table0": raw[table0_off:table0_off + table0_len],
        "table1": raw[table1_off:table1_off + table1_len],
    }


def verify_dat(raw: bytes, spec_dir: Optional[str] = None) -> List[str]:
    """全面校验 S9PRMR.DAT 字节合法性，返回问题列表（空列表表示通过）。"""
    problems: List[str] = []
    if len(raw) < HEADER_SIZE:
        return ["长度不足头长: %d" % len(raw)]
    doc = parse_dat(raw)
    if doc["magic"] != PMR1_MAGIC:
        problems.append("magic 错误: 0x%08X" % doc["magic"])
    if doc["fw_tag"] != FW_TAG_0210:
        problems.append("fw_tag 错误: 0x%08X" % doc["fw_tag"])
    if doc["payload_len"] % 4 != 0:
        problems.append("payload_len 非 4 对齐: %d" % doc["payload_len"])
    if not (0x30 <= doc["payload_len"] <= DAT_MAX_READ - 0x10):
        problems.append("payload_len 越界: %d" % doc["payload_len"])
    if len(raw) != doc["payload_len"] + 0x10:
        problems.append("总长与 payload_len+0x10 不一致: %d vs %d"
                        % (len(raw), doc["payload_len"] + 0x10))
    if doc["computed_fnv"] != doc["payload_fnv"]:
        problems.append("FNV-1a32 不匹配: 0x%08X vs 0x%08X"
                        % (doc["computed_fnv"], doc["payload_fnv"]))
    if len(doc["gates"]) != doc["gate_count"]:
        problems.append("gate 记录截断")
    if len(doc["ptrs"]) != doc["ptr_count"]:
        problems.append("ptr 记录截断")
    if doc["table0_off"] % 16 != 0 or doc["table1_off"] % 16 != 0:
        problems.append("表偏移未 16 字节对齐")
    if doc["table0_off"] + doc["table0_len"] > len(raw):
        problems.append("table0 越界")
    if doc["table1_off"] + doc["table1_len"] > len(raw):
        problems.append("table1 越界")
    if len(doc["table0"]) != 80 or len(doc["table1"]) != 2240:
        problems.append("表长度异常: %d, %d" % (len(doc["table0"]), len(doc["table1"])))

    valid_table_offs = {doc["table0_off"], doc["table1_off"]}
    seen_vas = set()
    for kind, rec in [("gate", g) for g in doc["gates"]] + [("ptr", p) for p in doc["ptrs"]]:
        va = rec["va"]
        if va in seen_vas:
            problems.append("重复 VA: 0x%X" % va)
        seen_vas.add(va)
        try:
            assert_va_safe(va, kind)
        except ValueError as exc:
            problems.append(str(exc))
        if kind == "ptr" and rec["table_off"] not in valid_table_offs:
            problems.append("ptr table_off 非法: 0x%X" % rec["table_off"])

    if spec_dir is not None:
        specs = load_specs(spec_dir)
        if doc["table0"] != specs["prores_blob"]:
            problems.append("table0 与 prores_add_blob.bin 不符")
        if doc["table1"] != specs["alli_blob"]:
            problems.append("table1 与 alli_menu_table.bin 不符")

    return problems
