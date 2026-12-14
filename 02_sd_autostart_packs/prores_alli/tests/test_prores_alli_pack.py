# -*- coding: utf-8 -*-
"""prores_alli 双文件 SD 自启包离线契约与 ARM64 全链彩排测试。"""
from __future__ import annotations

import json
import os
import struct
import sys

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
PACK_ROOT = os.path.dirname(TESTS_DIR)
SRC_DIR = os.path.join(PACK_ROOT, "src")
SPEC_DIR = os.path.join(PACK_ROOT, "spec")
SD_ROOT = os.path.join(PACK_ROOT, "sd_root")
MANIFEST_PATH = os.path.join(PACK_ROOT, "build_manifest.json")
PROJECT_ROOT = os.path.dirname(os.path.dirname(PACK_ROOT))
BASE_DIR = os.path.join(PROJECT_ROOT, "01_state8_base")

if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

import format_spec as fs  # noqa: E402
import s9auto_prores_alli as s9auto  # noqa: E402
from kit.s9mod import bootrehearsal as br  # noqa: E402
from kit.s9mod import card as cardmod  # noqa: E402
from kit.s9mod import core as coremod  # noqa: E402

FAILURES = []

ALLOC_BASE = 0x11F200000
DATA_ALLOC_BASE = 0x11F210000
MODULE_ENTRY = ALLOC_BASE + 0x10


def check(cond: bool, msg: str) -> None:
    """记录断言状态。"""
    if not cond:
        FAILURES.append(msg)
        print("FAIL " + msg)


def stock_firmware_words(overrides=None):
    """把全部 17 条 qword (stock) 拆成 32 位词供 bootrehearsal.rehearse 预置。"""
    specs = fs.load_specs(SPEC_DIR)
    qmap = {item["va"]: item["stock"] for item in specs["gates"] + specs["ptrs"]}
    if overrides:
        qmap.update(overrides)
    words = {}
    for va, val in qmap.items():
        words[va] = val & 0xFFFFFFFF
        words[va + 4] = (val >> 32) & 0xFFFFFFFF
    return words


def patched_firmware_words(dat_buf_va: int):
    """构造已应用补丁后的 17 条 qword 期望值（测试幂等二次运行）。"""
    _raw, meta = fs.build_dat(SPEC_DIR, p09_optional=False)
    qmap = {g["va"]: g["patch"] for g in meta["gates"]}
    for p in meta["ptrs"]:
        qmap[p["va"]] = dat_buf_va + p["table_off"]
    words = {}
    for va, val in qmap.items():
        words[va] = val & 0xFFFFFFFF
        words[va + 4] = (val >> 32) & 0xFFFFFFFF
    return words


def decode_report(blob: bytes) -> dict:
    """按 s9auto_prores_alli.report_layout() 解析 96 B 报告区。"""
    assert len(blob) == fs.REPORT_BYTES
    fields = {}
    for off, size, name in s9auto.report_layout():
        fmt = "<Q" if size == 8 else "<I"
        fields[name] = struct.unpack_from(fmt, blob, off)[0]
    return fields


def read_module_report(result) -> dict:
    base = MODULE_ENTRY + s9auto.data_offset() + 16
    return decode_report(result.memory.read_bytes(base, fs.REPORT_BYTES))


def read_persist_report(result, buf_va: int = DATA_ALLOC_BASE) -> dict:
    return decode_report(
        result.memory.read_bytes(buf_va + fs.PERSIST_REPORT_OFF, fs.REPORT_BYTES))


def run_pack_rehearsal(dat_bytes=None, auto_bytes=None, fw_words=None,
                       card_init: int = 1, fail_data_alloc: bool = False,
                       data_alloc_base: int = DATA_ALLOC_BASE):
    """跑一次 HOOK -> WRAPPER -> LOADER -> S9AUTO -> S9PRMR 完整 ARM64 彩排。"""
    cards = {"S9AUTO.BIN": auto_bytes if auto_bytes is not None else s9auto.card_bytes()}
    if dat_bytes is not None:
        cards["S9PRMR.DAT"] = dat_bytes

    allocs = []
    frees = []
    state = {"data_cursor": data_alloc_base}

    def _alloc(m):
        size = m.get(0) & 0xFFFFFFFF
        if size == 0x800:
            allocs.append((ALLOC_BASE, size))
            return ALLOC_BASE
        if fail_data_alloc:
            allocs.append((0, size))
            return 0
        ptr = state["data_cursor"]
        state["data_cursor"] += (max(size, 0x1000) + 0xFFF) & ~0xFFF
        m.mem.write_bytes(ptr, b"\x00" * size)
        allocs.append((ptr, size))
        return ptr

    def _free(m):
        ptr = m.get(0)
        frees.append(ptr)
        return 0

    result = br.rehearse(
        cards,
        card_init=card_init,
        firmware_words=fw_words if fw_words is not None else stock_firmware_words(),
        alloc_base=ALLOC_BASE,
        limit=500000,
        extra_hooks={
            s9auto.ALLOC: ("ALLOC", _alloc),
            s9auto.FREE: ("FREE", _free),
        },
    )
    return result, allocs, frees


def _corrupt(blob: bytes, offset: int, value: int, width: int = 4) -> bytes:
    out = bytearray(blob)
    fmt = "<Q" if width == 8 else "<I"
    out[offset:offset + width] = struct.pack(fmt, value)
    return bytes(out)


def test_imports_from_standalone_base():
    base_abs = os.path.abspath(BASE_DIR) + os.sep
    for mod in (br, cardmod, coremod):
        check(os.path.abspath(mod.__file__ or "").startswith(base_abs),
              "模块必须从 01_state8_base 导入: %s" % mod.__file__)


def test_specs_and_sd_root_determinism():
    specs = fs.load_specs(SPEC_DIR)
    check(len(specs["gates"]) == 5 and len(specs["ptrs"]) == 12,
          "规格站点条数必须是 5 门禁 + 12 指针")
    entries = set(os.listdir(SD_ROOT))
    check(entries == {"S9AUTO.BIN", "S9PRMR.DAT"},
          "sd_root 只能包含两个交付文件: %s" % sorted(entries))

    manifest = json.load(open(MANIFEST_PATH, "r", encoding="utf-8"))
    p09_optional = bool(manifest.get("p09_optional", False))

    auto_disk = open(os.path.join(SD_ROOT, "S9AUTO.BIN"), "rb").read()
    dat_disk = open(os.path.join(SD_ROOT, "S9PRMR.DAT"), "rb").read()
    check(auto_disk == s9auto.card_bytes(), "sd_root/S9AUTO.BIN 必须与源码构建逐字节一致")
    dat_fresh, _ = fs.build_dat(SPEC_DIR, p09_optional=p09_optional)
    check(dat_disk == dat_fresh, "sd_root/S9PRMR.DAT 必须与 build_manifest 对应规格构建逐字节一致")

    mod = cardmod.parse(auto_disk)
    check(len(mod.body) <= s9auto.MAX_S9C1_BODY,
          "S9AUTO body 超出 0x7E0 上限: %d" % len(mod.body))
    check(cardmod.verify(mod) == [], "S9AUTO S9C1 校验必须全过")
    check(fs.verify_dat(dat_disk, SPEC_DIR) == [], "S9PRMR.DAT 校验必须全过")


def test_static_arm64_and_no_legacy_addresses():
    body = s9auto.build_body()
    code = body[:s9auto.data_offset()]
    rows = cardmod.disassemble(code, base=MODULE_ENTRY)
    unsupported = br.scan_unsupported(rows)
    check(unsupported == [], "S9AUTO 存在彩排器不支持指令: %s" % unsupported)

    # 确认二进制中既没有 0x11E5AAA00 / 0x11E5B4000 / 0x11E5B5F00 的字面量，
    # 也没有 S9PRMR.DAT 引用上述已占用地址。
    dat_raw, _ = fs.build_dat(SPEC_DIR)
    for bad_va in fs.LEGACY_FORBIDDEN_VAS:
        le8 = struct.pack("<Q", bad_va)
        check(le8 not in dat_raw, "S9PRMR.DAT 不得含禁区/占用址 0x%X" % bad_va)
    src_text = s9auto.build_source()
    for bad_hex in ("11e5aaa00", "11e5b4000", "11e5b5f00"):
        check(bad_hex not in src_text.lower(),
              "S9AUTO 源码不得引用已占用地址 0x%s" % bad_hex)


def test_rehearsal_full_apply_success():
    dat_raw, meta = fs.build_dat(SPEC_DIR, p09_optional=False)
    result, _allocs, frees = run_pack_rehearsal(dat_bytes=dat_raw)
    check(result.unknown == [], "不应出现未知调用点: %s" % result.unknown)
    check(result.lr_mismatches == [], "不应出现 LR 失配: %s" % result.lr_mismatches)
    check(result.halt.get("status") == "tail_jump"
          and result.halt.get("target") == br.ORIGINAL_ENTRY,
          "链必须经 fw21-wrapper 尾跳回 ORIGINAL_ENTRY: %s" % result.halt)

    rep = read_module_report(result)
    prep = read_persist_report(result, DATA_ALLOC_BASE)
    check(rep == prep, "模块尾报告与持久化报告副本必须完全一致")
    check(rep["magic"] == fs.REPORT_MAGIC, "magic=0x%08X" % rep["magic"])
    check(rep["phase"] == 2, "phase=%d" % rep["phase"])
    check(rep["status"] == fs.ST_OK, "status=0x%08X" % rep["status"])
    check(rep["gate_written"] == 5, "gate_written=%d" % rep["gate_written"])
    check(rep["ptr_written"] == 12, "ptr_written=%d" % rep["ptr_written"])
    check(rep["already_cnt"] == 0, "already_cnt=%d" % rep["already_cnt"])
    check(rep["skip_cnt"] == 0, "skip_cnt=%d" % rep["skip_cnt"])
    check(rep["fail_idx"] == 0xFFFFFFFF, "fail_idx=0x%08X" % rep["fail_idx"])
    check(rep["alloc_freed"] == 0, "alloc_freed=%d" % rep["alloc_freed"])
    check(rep["alloc_buf"] == DATA_ALLOC_BASE, "alloc_buf=0x%X" % rep["alloc_buf"])
    check(rep["prores_va"] == DATA_ALLOC_BASE + meta["table0_off"],
          "prores_va=0x%X" % rep["prores_va"])
    check(rep["alli_va"] == DATA_ALLOC_BASE + meta["table1_off"],
          "alli_va=0x%X" % rep["alli_va"])
    check(rep["dat_read"] == len(dat_raw), "dat_read=%d" % rep["dat_read"])
    check(rep["payload_len"] == meta["payload_len"], "payload_len=%d" % rep["payload_len"])

    specs = fs.load_specs(SPEC_DIR)
    for g in specs["gates"]:
        got = result.memory.read(g["va"], 8)
        check(got == g["patch"], "门禁 0x%X 未生效: got 0x%016X" % (g["va"], got))
    for p in specs["ptrs"]:
        off = meta["table0_off"] if p["table_index"] == 0 else meta["table1_off"]
        want_ptr = DATA_ALLOC_BASE + off
        got = result.memory.read(p["va"], 8)
        check(got == want_ptr, "指针 0x%X 应指向 0x%X，实得 0x%X" % (p["va"], want_ptr, got))

    ram_t0 = result.memory.read_bytes(DATA_ALLOC_BASE + meta["table0_off"], 80)
    ram_t1 = result.memory.read_bytes(DATA_ALLOC_BASE + meta["table1_off"], 2240)
    check(ram_t0 == specs["prores_blob"], "动态 ProRes 表内容必须与 spec 逐字节一致")
    check(ram_t1 == specs["alli_blob"], "动态 All-Intra 表内容必须与 spec 逐字节一致")

    check(result.memory.read(br.POINTER_SLOT, 8) == br.LOADER_SUB,
          "成功路径指针槽必须更新为 LOADER_SUB")
    ctrl_words = list(struct.unpack("<8I", result.memory.read_bytes(0x11E5AAA00, 32)))
    check(ctrl_words == [0x53394250, fs.ST_OK, 0x53394251, 0x00000210, 0, 0, 0, 0],
          "wrapper 控制块 0x11E5AAA00 异常: %s" % [hex(w) for w in ctrl_words])
    check(result.memory.read_bytes(0x11E5B4000, 2240) == b"\x00" * 2240,
          "不得触碰 0x11E5B4000")
    check(result.memory.read_bytes(0x11E5B5F00, 80) == b"\x00" * 80,
          "不得触碰 0x11E5B5F00")
    check(ALLOC_BASE in frees, "loader 的 0x800 缓冲必须被释放")
    check(DATA_ALLOC_BASE not in frees, "成功的 ALLOC(0x1000) 堆区不得释放")


def test_rehearsal_unaligned_16b_alloc():
    unaligned_base = 0x11F210010
    dat_raw, meta = fs.build_dat(SPEC_DIR, p09_optional=False)
    result, _allocs, frees = run_pack_rehearsal(
        dat_bytes=dat_raw,
        data_alloc_base=unaligned_base,
    )
    check(result.unknown == [] and result.lr_mismatches == [],
          "16B 对齐分配彩排链路完整性")
    rep = read_module_report(result)
    prep = read_persist_report(result, unaligned_base)
    check(rep == prep, "16B 非 32B 对齐地址的持久化报告副本必须逐字节一致")
    check(rep["status"] == fs.ST_OK and rep["gate_written"] == 5 and rep["ptr_written"] == 12,
          "16B 对齐分配计数异常: %s" % rep)
    check(rep["prores_va"] == unaligned_base + meta["table0_off"] == 0x11F210270,
          "prores_va=0x%X" % rep["prores_va"])
    check(rep["alli_va"] == unaligned_base + meta["table1_off"] == 0x11F2102C0,
          "alli_va=0x%X" % rep["alli_va"])

    specs = fs.load_specs(SPEC_DIR)
    for g in specs["gates"]:
        check(result.memory.read(g["va"], 8) == g["patch"],
              "16B 对齐分配门禁 0x%X 未生效" % g["va"])
    for p in specs["ptrs"]:
        off = meta["table0_off"] if p["table_index"] == 0 else meta["table1_off"]
        want_ptr = unaligned_base + off
        check(result.memory.read(p["va"], 8) == want_ptr,
              "16B 对齐分配指针 0x%X 目标异常" % p["va"])
    check(result.memory.read_bytes(unaligned_base + meta["table0_off"], 80) == specs["prores_blob"],
          "16B 对齐分配 ProRes 表不一致")
    check(result.memory.read_bytes(unaligned_base + meta["table1_off"], 2240) == specs["alli_blob"],
          "16B 对齐分配 All-I 表不一致")
    check(unaligned_base not in frees, "16B 对齐分配堆块不得释放")


def test_rehearsal_missing_dat():
    result, _allocs, frees = run_pack_rehearsal(dat_bytes=None)
    check(result.unknown == [] and result.lr_mismatches == [], "缺文件分支链完整性")
    rep = read_module_report(result)
    check(rep["status"] == fs.ST_DAT_READ, "缺文件状态字: 0x%08X" % rep["status"])
    check(rep["alloc_freed"] == 1 and DATA_ALLOC_BASE in frees, "缺文件必须释放堆缓冲")
    check(result.memory.read(br.POINTER_SLOT, 8) == coremod.POINTER_STOCK_WORD,
          "失败路径不得改指针槽")
    specs = fs.load_specs(SPEC_DIR)
    for item in specs["gates"] + specs["ptrs"]:
        check(result.memory.read(item["va"], 8) == item["stock"], "缺文件必须零写入")


def test_rehearsal_corrupted_dat_checks():
    dat_raw, _ = fs.build_dat(SPEC_DIR)
    cases = (
        ("bad_magic", _corrupt(dat_raw, 0x00, 0x11223344), fs.ST_DAT_MAGIC),
        ("bad_tag", _corrupt(dat_raw, 0x0C, 0x00000220), fs.ST_DAT_TAG),
        ("bad_len_mismatch", _corrupt(dat_raw, 0x04, len(dat_raw) - 0x14), fs.ST_DAT_LEN),
        ("bad_len_bounds", _corrupt(dat_raw, 0x04, 0x0FF0), fs.ST_DAT_LEN),
        ("bad_fnv", _corrupt(dat_raw, len(dat_raw) - 4, 0xDEADBEEF), fs.ST_DAT_FNV),
    )
    specs = fs.load_specs(SPEC_DIR)
    for label, blob, expect_status in cases:
        result, _allocs, frees = run_pack_rehearsal(dat_bytes=blob)
        check(result.unknown == [] and result.lr_mismatches == [], label + " 无未知调用")
        rep = read_module_report(result)
        check(rep["status"] == expect_status,
              "%s 状态字期望 0x%08X 实得 0x%08X" % (label, expect_status, rep["status"]))
        check(rep["alloc_freed"] == 1 and DATA_ALLOC_BASE in frees,
              label + " 失败必须释放 x23")
        for item in specs["gates"] + specs["ptrs"]:
            check(result.memory.read(item["va"], 8) == item["stock"],
                  label + " 失败必须零写入 0x%X" % item["va"])


def test_rehearsal_alloc_failure():
    dat_raw, _ = fs.build_dat(SPEC_DIR)
    result, _allocs, frees = run_pack_rehearsal(dat_bytes=dat_raw, fail_data_alloc=True)
    rep = read_module_report(result)
    check(rep["status"] == fs.ST_ALLOC_FAIL, "ALLOC=0 状态字: 0x%08X" % rep["status"])
    check(rep["alloc_freed"] == 0 and DATA_ALLOC_BASE not in frees,
          "ALLOC=0 不得调 FREE(0)")


def test_rehearsal_precheck_and_p09_optional():
    dat_strict, _ = fs.build_dat(SPEC_DIR, p09_optional=False)
    specs = fs.load_specs(SPEC_DIR)
    p09_gate_va = specs["gates"][2]["va"]
    ptr0_va = specs["ptrs"][0]["va"]

    foreign_p09 = 0x1122334455667788
    res1, _a, frees1 = run_pack_rehearsal(
        dat_bytes=dat_strict,
        fw_words=stock_firmware_words({p09_gate_va: foreign_p09}),
    )
    rep1 = read_module_report(res1)
    check(rep1["status"] == fs.ST_PRECHECK_GATE,
          "P09 异常严格模式状态字: 0x%08X" % rep1["status"])
    check(rep1["fail_idx"] == 2 and rep1["fail_val"] == foreign_p09,
          "P09 fail_idx/val 不符: idx=%s val=0x%X" % (rep1["fail_idx"], rep1["fail_val"]))
    check(rep1["alloc_freed"] == 1 and DATA_ALLOC_BASE in frees1, "预检失败释放 x23")
    for item in specs["gates"] + specs["ptrs"]:
        want = foreign_p09 if item["va"] == p09_gate_va else item["stock"]
        check(res1.memory.read(item["va"], 8) == want, "预检失败零写入")

    foreign_ptr = 0x00000001deadbeef
    res2, _a, frees2 = run_pack_rehearsal(
        dat_bytes=dat_strict,
        fw_words=stock_firmware_words({ptr0_va: foreign_ptr}),
    )
    rep2 = read_module_report(res2)
    check(rep2["status"] == fs.ST_PRECHECK_PTR,
          "ptr 异常状态字: 0x%08X" % rep2["status"])
    check(rep2["fail_idx"] == 0x100 and rep2["fail_val"] == foreign_ptr,
          "ptr fail_idx/val 不符: idx=0x%X val=0x%X" % (rep2["fail_idx"], rep2["fail_val"]))
    check(rep2["alloc_freed"] == 1 and DATA_ALLOC_BASE in frees2, "ptr 预检失败释放 x23")
    for item in specs["gates"] + specs["ptrs"]:
        want = foreign_ptr if item["va"] == ptr0_va else item["stock"]
        check(res2.memory.read(item["va"], 8) == want, "ptr 预检失败零写入")

    dat_opt, meta_opt = fs.build_dat(SPEC_DIR, p09_optional=True)
    res3, _a, frees3 = run_pack_rehearsal(
        dat_bytes=dat_opt,
        fw_words=stock_firmware_words({p09_gate_va: 0}),
    )
    rep3 = read_module_report(res3)
    check(rep3["status"] == fs.ST_OK, "可选 P09 模式状态字: 0x%08X" % rep3["status"])
    check(rep3["gate_written"] == 4 and rep3["skip_cnt"] == 1 and rep3["ptr_written"] == 12,
          "可选 P09 计数错误: %s" % rep3)
    check(res3.memory.read(p09_gate_va, 8) == 0, "P09 必须保持原状未被覆盖")
    check(DATA_ALLOC_BASE not in frees3, "可选模式成功路径不释放 x23")
    check(rep3["alli_va"] == DATA_ALLOC_BASE + meta_opt["table1_off"], "alli_va 一致")


def test_rehearsal_idempotent_second_run():
    dat_raw, _ = fs.build_dat(SPEC_DIR)
    res, _a, frees = run_pack_rehearsal(
        dat_bytes=dat_raw,
        fw_words=patched_firmware_words(DATA_ALLOC_BASE),
    )
    rep = read_module_report(result=res)
    check(rep["status"] == fs.ST_OK, "幂等重跑状态字: 0x%08X" % rep["status"])
    check(rep["gate_written"] == 0 and rep["ptr_written"] == 0 and rep["already_cnt"] == 17,
          "幂等计数错误: %s" % rep)
    check(DATA_ALLOC_BASE not in frees, "幂等成功路径不释放 x23")


def test_rehearsal_card_init_zero():
    dat_raw, _ = fs.build_dat(SPEC_DIR)
    res, allocs, frees = run_pack_rehearsal(dat_bytes=dat_raw, card_init=0)
    rep = read_module_report(res)
    check(rep["status"] == fs.ST_CARD, "card_init=0 状态字: 0x%08X" % rep["status"])
    check(rep["alloc_freed"] == 0, "card_init=0 alloc_freed 必须为 0")
    check(all(sz != fs.ALLOC_SIZE for _ptr, sz in allocs),
          "card_init=0 S9AUTO 不得调用 ALLOC(0x1000): %s" % allocs)
    check(DATA_ALLOC_BASE not in frees,
          "card_init=0 不得释放数据堆缓冲")


def main() -> int:
    tests = [
        test_imports_from_standalone_base,
        test_specs_and_sd_root_determinism,
        test_static_arm64_and_no_legacy_addresses,
        test_rehearsal_full_apply_success,
        test_rehearsal_unaligned_16b_alloc,
        test_rehearsal_missing_dat,
        test_rehearsal_corrupted_dat_checks,
        test_rehearsal_alloc_failure,
        test_rehearsal_precheck_and_p09_optional,
        test_rehearsal_idempotent_second_run,
        test_rehearsal_card_init_zero,
    ]
    for fn in tests:
        before = len(FAILURES)
        fn()
        state = "PASS" if len(FAILURES) == before else "FAIL"
        print("[%s] %s" % (state, fn.__name__))
    print("\nprores_alli 测试汇总：%d 个用例，失败断言 %d 条" % (len(tests), len(FAILURES)))
    return 0 if not FAILURES else 3


if __name__ == "__main__":
    sys.exit(main())
