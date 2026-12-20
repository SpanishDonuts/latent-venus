# -*- coding: utf-8 -*-
"""sd_playback_fix 单文件 SD 自启包离线契约与 ARM64 全链彩排测试。"""
from __future__ import annotations

import hashlib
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

import s9auto_sd_playback_fix as s9auto  # noqa: E402
from kit.s9mod import bootrehearsal as br  # noqa: E402
from kit.s9mod import card as cardmod  # noqa: E402

FAILURES = []

ALLOC_BASE = 0x11F200000
MODULE_ENTRY = ALLOC_BASE + 0x10

# ---- 合成 Linux 4.19.124 3 级页表与 sdd.ko / dfs 内存布局 ------------------
# 全部落在 PA 0x400000000..0x40F800000 -> CPU0 VA 0x100000000..0x10F800000
SYN_SDD_VA = 0xFFFFFF80008C2000
SYN_MOD_VA = 0xFFFFFF8000A00000

PA_K_L2 = 0x405000000
PA_K_L3_MOD = 0x405001000
PA_K_L3_SDD = 0x405002000
PA_MOD_PAGE = 0x405010000
PA_SDD_TEXT_P1 = 0x405011000        # sdd + 0x1000..0x1FFF (0x1DDC / 0x1DE0)
PA_SDD_CH0_P0 = 0x405012000         # sdd + 0x32000..0x32FFF (ch0 @ +0x3C8..+0x558)

PA_DFS_TASK = 0x405020000
PA_DFS_MM = 0x405021000
PA_DFS_PGD = 0x405022000
PA_DFS_L2 = 0x405023000
PA_DFS_L3_TEXT = 0x405024000
PA_DFS_L3_DATA = 0x405025000
PA_DFS_EXIT_PAGE = 0x405026000      # dfs 0x412000..0x412FFF (0x412010)
PA_DFS_TIER_PAGE = 0x405027000      # dfs 0x483000..0x483FFF (0x4833F8)


def check(cond: bool, msg: str) -> None:
    if not cond:
        FAILURES.append(msg)
        print("FAIL " + msg)


def _pa2c0(pa: int) -> int:
    return s9auto.CPU0_DDR_BASE + (pa - s9auto.DDR_PA_BASE)


def _pa2lin(pa: int) -> int:
    return s9auto.LINUX_LINEAR_BASE + (pa - s9auto.DDR_PA_BASE)


def _put_u32(words: dict, c0_va: int, val: int) -> None:
    words[c0_va] = val & 0xFFFFFFFF


def _put_u64(words: dict, c0_va: int, val: int) -> None:
    words[c0_va] = val & 0xFFFFFFFF
    words[c0_va + 4] = (val >> 32) & 0xFFFFFFFF


def _map_page(words: dict, pgd_pa: int, l2_pa: int, l3_pa: int, va: int, page_pa: int) -> None:
    """在 39-bit 4KiB 三级页表中建立 va -> page_pa 映射。"""
    i1 = (va >> 30) & 0x1FF
    i2 = (va >> 21) & 0x1FF
    i3 = (va >> 12) & 0x1FF
    _put_u64(words, _pa2c0(pgd_pa + i1 * 8), l2_pa | 3)
    _put_u64(words, _pa2c0(l2_pa + i2 * 8), l3_pa | 3)
    _put_u64(words, _pa2c0(l3_pa + i3 * 8), page_pa | 3)


def make_linux_world(*, ocr_byte0: int = 0xE0, card_flags: int = 0x00004000,
                     current_mode: int = 4, dfs_tier: int = 1,
                     sdd_spec4_q: int = s9auto.SDD_SPEC4_STOCK_Q,
                     dfs_exit_q: int = s9auto.DFS_EXIT_STOCK_Q,
                     linux_magic: int = s9auto.LINUX_MAGIC_U32,
                     dfs_exit_page_pa: int = PA_DFS_EXIT_PAGE) -> dict:
    """构造完整 CPU3 Linux 4.19.124 + sdd.ko + dfs + RTOS IPC 指纹内存镜像。"""
    w = {}
    # Linux magic & swapper/0
    _put_u32(w, s9auto.LINUX_MAGIC_C0, linux_magic)
    _put_u64(w, s9auto.INIT_COMM_C0, s9auto.SWAPPER_COMM_U64)

    # modules 链表 -> SYN_MOD_VA ("sdd\0", base = SYN_SDD_VA)
    _put_u64(w, s9auto.MODULES_HEAD_C0, SYN_MOD_VA)
    _map_page(w, s9auto.SWAPPER_PG_DIR_PA, PA_K_L2, PA_K_L3_MOD, SYN_MOD_VA, PA_MOD_PAGE)
    _put_u64(w, _pa2c0(PA_MOD_PAGE + 0x00), s9auto.MODULES_HEAD_VA)
    _put_u32(w, _pa2c0(PA_MOD_PAGE + 0x10), s9auto.SDD_COMM_U32)
    _put_u64(w, _pa2c0(PA_MOD_PAGE + 0x178), SYN_SDD_VA)

    # sdd.ko 代码页 (+0x1000) 与 ch0 数据页 (+0x32000)
    _map_page(w, s9auto.SWAPPER_PG_DIR_PA, PA_K_L2, PA_K_L3_SDD,
              SYN_SDD_VA + 0x1000, PA_SDD_TEXT_P1)
    _map_page(w, s9auto.SWAPPER_PG_DIR_PA, PA_K_L2, PA_K_L3_SDD,
              SYN_SDD_VA + 0x32000, PA_SDD_CH0_P0)
    _put_u32(w, _pa2c0(PA_SDD_TEXT_P1 + 0xDDC), s9auto.SDD_UHS2_CHECK_INSN)
    _put_u64(w, _pa2c0(PA_SDD_TEXT_P1 + 0xDE0), sdd_spec4_q)
    _put_u64(w, _pa2c0(PA_SDD_CH0_P0 + 0x3C8), s9auto.SDD_CH0_MAGIC)
    _put_u32(w, _pa2c0(PA_SDD_CH0_P0 + 0x3C8 + 0x188), ocr_byte0)
    _put_u32(w, _pa2c0(PA_SDD_CH0_P0 + 0x3C8 + 0x190), card_flags)
    _put_u32(w, _pa2c0(PA_SDD_CH0_P0 + 0x3C8 + 0xFC), current_mode)

    # init_task -> dfs task -> mm -> pgd -> 0x412010 & 0x4833F8
    _put_u64(w, s9auto.INIT_TASKS_C0, _pa2lin(PA_DFS_TASK))
    _put_u64(w, _pa2c0(PA_DFS_TASK + 0x00), _pa2lin(s9auto.INIT_TASKS_C0 - s9auto.CPU0_DDR_BASE + s9auto.DDR_PA_BASE))
    _put_u32(w, _pa2c0(PA_DFS_TASK + 0x2E0), s9auto.DFS_COMM_U32)
    _put_u64(w, _pa2c0(PA_DFS_TASK + 0x50), _pa2lin(PA_DFS_MM))
    _put_u64(w, _pa2c0(PA_DFS_MM + 0x40), _pa2lin(PA_DFS_PGD))

    _map_page(w, PA_DFS_PGD, PA_DFS_L2, PA_DFS_L3_TEXT, s9auto.DFS_EXIT_VA, dfs_exit_page_pa)
    _map_page(w, PA_DFS_PGD, PA_DFS_L2, PA_DFS_L3_TEXT, s9auto.DFS_TIER_REFCNT_VA, PA_DFS_TIER_PAGE)
    if dfs_exit_page_pa == PA_DFS_EXIT_PAGE:
        _put_u64(w, _pa2c0(PA_DFS_EXIT_PAGE + 0x10), dfs_exit_q)
    _put_u32(w, _pa2c0(PA_DFS_TIER_PAGE + 0x3F8), dfs_tier)

    # RTOS dfs IPC 0x50 函数头签名
    _put_u32(w, s9auto.DFS_UHS2_IPC, s9auto.DFS_UHS2_IPC_SIG0)
    _put_u32(w, s9auto.DFS_UHS2_IPC + 0x20, s9auto.DFS_UHS2_IPC_SIG20)
    return w


def decode_report(blob: bytes) -> dict:
    assert len(blob) == s9auto.REPORT_BYTES
    fields = {}
    for off, size, name in s9auto.report_layout():
        fmt = "<Q" if size == 8 else "<I"
        fields[name] = struct.unpack_from(fmt, blob, off)[0]
    return fields


def read_report(result) -> dict:
    base = MODULE_ENTRY + s9auto.report_offset()
    return decode_report(result.memory.read_bytes(base, s9auto.REPORT_BYTES))


def run_rehearsal(fw_words: dict, *, card_init: int = 1, ipc_ret: int = 0):
    ipc_calls = []
    delay_calls = []

    def _ipc(m):
        ipc_calls.append(m.get(0) & 0xFFFFFFFF)
        return ipc_ret

    def _delay(m):
        delay_calls.append(m.get(0) & 0xFFFFFFFF)
        return 0

    result = br.rehearse(
        {"S9AUTO.BIN": s9auto.card_bytes()},
        card_init=card_init,
        firmware_words=fw_words,
        alloc_base=ALLOC_BASE,
        limit=500000,
        extra_hooks={
            s9auto.DFS_UHS2_IPC: ("DFS_UHS2_IPC", _ipc),
            s9auto.TASK_DELAY_MS: ("TASK_DELAY_MS", _delay),
        },
    )
    return result, ipc_calls, delay_calls


def test_sd_root_determinism_and_manifest():
    raw = s9auto.card_bytes()
    mod = cardmod.parse(raw)
    check(not cardmod.verify(mod), "S9AUTO.BIN S9C1 校验通过")
    check(len(mod.body) <= s9auto.MAX_S9C1_BODY,
          "body <= 2016 B (实际 %d B)" % len(mod.body))

    insns = cardmod.disassemble(mod.body[:s9auto.report_offset()])
    check(not any(r["mnemonic"] == "svc" for r in insns), "零 svc 指令")
    check(not any(r["mnemonic"] == "adrp" for r in insns), "零 adrp 指令 (4B PIC)")
    check(any(r["mnemonic"] == "ic" and "ialluis" in r["op_str"] for r in insns),
          "含跨核 ic ialluis 同步指令")

    sd_bin = os.path.join(SD_ROOT, "S9AUTO.BIN")
    check(os.path.isfile(sd_bin), "sd_root/S9AUTO.BIN 存在")
    if os.path.isfile(sd_bin):
        on_disk = open(sd_bin, "rb").read()
        check(on_disk == raw, "sd_root/S9AUTO.BIN 与构建器逐字节一致")
    if os.path.isfile(MANIFEST_PATH):
        mf = json.load(open(MANIFEST_PATH, "r", encoding="utf-8"))
        info = mf["sd_root_files"]["S9AUTO.BIN"]
        check(info["sha256"] == hashlib.sha256(raw).hexdigest(), "manifest sha256 一致")
        check(info["fnv1a32"] == "0x%08X" % mod.header.crc, "manifest FNV 一致")
    print("[PASS] test_sd_root_determinism_and_manifest")


def test_v60_uhs2_cold_boot_full_chain():
    """真 UHS-II 卡（OCR[29]=1, tier=1）冷启：双补丁落地 + 自动调用 IPC 0x50(1) 与 0x50(0)。"""
    fw = make_linux_world(ocr_byte0=0xE0, card_flags=0x00004000, current_mode=4, dfs_tier=1)
    res, ipc_calls, delay_calls = run_rehearsal(fw)
    rep = read_report(res)

    check(res.unknown == [], "V60 未知目标为空: %r" % (res.unknown,))
    check(res.lr_mismatches == [], "V60 无 LR 错配")
    check(rep["magic"] == s9auto.REPORT_MAGIC, "V60 报告魔数正确")
    check(rep["status"] == s9auto.ST_OK, "V60 status == ST_OK (实际 0x%X)" % rep["status"])
    check(rep["retries"] == 0, "V60 零重试成功")
    check(rep["sdd_va"] == SYN_SDD_VA, "V60 sdd_va 解析正确")
    check(rep["dfs_pgd_pa"] == PA_DFS_PGD, "V60 dfs_pgd_pa 解析正确")
    expected_flags = (s9auto.FLAG_SDD_WRITTEN | s9auto.FLAG_DFS_WRITTEN
                      | s9auto.FLAG_UHS2_PREUP)
    check(rep["flags"] == expected_flags,
          "V60 flags == 0x%X (实际 0x%X)" % (expected_flags, rep["flags"]))
    check(ipc_calls == [1, 0], "V60 开机自动执行 IPC 0x50(1)+(0): %r" % (ipc_calls,))
    check(delay_calls == [], "V60 Linux 已就绪时无多余 sleep")

    # 校验实际写入的 CPU3 Linux 指令字
    got_sdd = res.memory.read(rep["sdd_spec4_c0"], 8)
    got_dfs = res.memory.read(rep["dfs_exit_c0"], 8)
    got_flags = res.memory.read(_pa2c0(PA_SDD_CH0_P0 + 0x3C8 + 0x190), 4)
    check(got_sdd == s9auto.SDD_SPEC4_PATCH_Q, "V60 sdd_spec4 已写补丁")
    check(got_dfs == s9auto.DFS_EXIT_PATCH_Q, "V60 dfs_exit 已写补丁")
    check(got_flags == 0x00004000, "V60 真 UHS-II 保留 bit14")
    check(res.memory.read(s9auto.POINTER, 8) == s9auto.LOADER_SUB, "POINTER 落回 LOADER_SUB")
    print("[PASS] test_v60_uhs2_cold_boot_full_chain")


def test_uhs1_180m_clears_stale_bit14_no_ipc():
    """SD 5.0/6.0+ UHS-I 卡（如闪迪 180M, OCR[29]=0）：双补丁落地 + 清 bit14 + 不调 UHS-II IPC。"""
    fw = make_linux_world(ocr_byte0=0xC0, card_flags=0x00004000, current_mode=4, dfs_tier=1)
    res, ipc_calls, _ = run_rehearsal(fw)
    rep = read_report(res)

    check(rep["status"] == s9auto.ST_OK, "180M status == ST_OK")
    expected_flags = (s9auto.FLAG_SDD_WRITTEN | s9auto.FLAG_DFS_WRITTEN
                      | s9auto.FLAG_CLEARED_BIT14)
    check(rep["flags"] == expected_flags,
          "180M flags == 0x%X (实际 0x%X)" % (expected_flags, rep["flags"]))
    check(ipc_calls == [], "180M UHS-I 卡不调用 UHS-II 预升档 IPC")
    got_flags = res.memory.read(_pa2c0(PA_SDD_CH0_P0 + 0x3C8 + 0x190), 4)
    check((got_flags & 0x4000) == 0, "180M 误置 bit14 已清零")
    print("[PASS] test_uhs1_180m_clears_stale_bit14_no_ipc")


def test_idempotent_already_patched():
    """已打补丁且已处 tier=2 时幂等重跑：零重写、不重复触发 IPC。"""
    fw = make_linux_world(
        ocr_byte0=0xE0, card_flags=0x00004000, current_mode=6, dfs_tier=2,
        sdd_spec4_q=s9auto.SDD_SPEC4_PATCH_Q,
        dfs_exit_q=s9auto.DFS_EXIT_PATCH_Q,
    )
    res, ipc_calls, _ = run_rehearsal(fw)
    rep = read_report(res)

    check(rep["status"] == s9auto.ST_OK, "幂等 status == ST_OK")
    expected_flags = s9auto.FLAG_SDD_ALREADY | s9auto.FLAG_DFS_ALREADY
    check(rep["flags"] == expected_flags,
          "幂等 flags == 0x%X (实际 0x%X)" % (expected_flags, rep["flags"]))
    check(ipc_calls == [], "已在 tier=2 时不重复触发 IPC")
    print("[PASS] test_idempotent_already_patched")


def test_preflight_mismatch_zero_writes():
    """预检任一站点指纹不匹配时，必须零字节写入并报错退出。"""
    bad_dfs = 0xDEADBEEF12345678
    fw = make_linux_world(dfs_exit_q=bad_dfs)
    res, ipc_calls, _ = run_rehearsal(fw)
    rep = read_report(res)

    check(rep["status"] == s9auto.ST_PRECHECK_FAIL,
          "指纹不匹配返回 ST_PRECHECK_FAIL (实际 0x%X)" % rep["status"])
    check(rep["fail_val"] == bad_dfs, "记录失败现场字")
    check(res.memory.read(rep["sdd_spec4_c0"], 8) == s9auto.SDD_SPEC4_STOCK_Q,
          "预检失败时 sdd_spec4 保持原厂零写入")
    check(res.memory.read(rep["dfs_exit_c0"], 8) == bad_dfs,
          "预检失败时 dfs_exit 保持原值零写入")
    check(ipc_calls == [], "预检失败时不调用 IPC")
    print("[PASS] test_preflight_mismatch_zero_writes")


def test_eeprom_oob_guard_blocks_write():
    """页表指向 EEPROM 禁区 PA 0x40F810000（CPU0 VA 0x10F810000）时必须被 __pa_to_c0 硬拦。"""
    eeprom_pa = 0x40F810000
    fw = make_linux_world(dfs_exit_page_pa=eeprom_pa)
    res, ipc_calls, delay_calls = run_rehearsal(fw)
    rep = read_report(res)

    check(rep["status"] == s9auto.ST_DFS_MAP_FAIL,
          "EEPROM 越界映射被拒 (实际 0x%X)" % rep["status"])
    check(len(delay_calls) == s9auto.MAX_LINUX_RETRIES - 1,
          "越界页触发完整重试后安全退出: %d" % len(delay_calls))
    check(res.memory.read(_pa2c0(PA_SDD_TEXT_P1 + 0xDE0), 8) == s9auto.SDD_SPEC4_STOCK_Q,
          "EEPROM 越界拒写时 sdd_spec4 零写入")
    check(ipc_calls == [], "EEPROM 越界时不调用 IPC")
    print("[PASS] test_eeprom_oob_guard_blocks_write")


def test_linux_not_ready_safe_timeout():
    """CPU3 Linux 魔数未就绪时在重试上限后零写入安全退出（ST_LINUX_NOT_READY）。"""
    fw = make_linux_world(linux_magic=0x00000000)
    res, ipc_calls, delay_calls = run_rehearsal(fw)
    rep = read_report(res)

    check(rep["status"] == s9auto.ST_LINUX_NOT_READY,
          "Linux 未就绪返回 ST_LINUX_NOT_READY (实际 0x%X)" % rep["status"])
    check(len(delay_calls) == s9auto.MAX_LINUX_RETRIES - 1,
          "完整执行 59 次 50ms 重试延时: %d" % len(delay_calls))
    check(ipc_calls == [], "Linux 未就绪不调用 IPC")
    check(res.memory.read(_pa2c0(PA_SDD_TEXT_P1 + 0xDE0), 8) == s9auto.SDD_SPEC4_STOCK_Q,
          "Linux 未就绪时零写入")
    print("[PASS] test_linux_not_ready_safe_timeout")


def main() -> int:
    tests = [
        test_sd_root_determinism_and_manifest,
        test_v60_uhs2_cold_boot_full_chain,
        test_uhs1_180m_clears_stale_bit14_no_ipc,
        test_idempotent_already_patched,
        test_preflight_mismatch_zero_writes,
        test_eeprom_oob_guard_blocks_write,
        test_linux_not_ready_safe_timeout,
    ]
    for fn in tests:
        fn()
    if FAILURES:
        print("\nFAILURES (%d):" % len(FAILURES))
        for item in FAILURES:
            print("  -", item)
        return 1
    print("\nALL %d sd_playback_fix TESTS PASSED" % len(tests))
    return 0


if __name__ == "__main__":
    sys.exit(main())
