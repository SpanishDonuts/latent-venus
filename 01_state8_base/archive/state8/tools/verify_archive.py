# -*- coding: utf-8 -*-
"""state8 归档离线自证。

不导入项目 kit、不连相机、不碰 flash、不写任何文件（除 --report 指定的输出）。
把归档里的材料（扇区二进制、中间镜像、sectors.json、state_table.json、
backup_state0.json、run_2026-12-13.json、flash_steps.json、restore_plan.json
与 plan.py 输出）摆在一起，验证它们互相闭合。

用法：
    python -X utf8 archive/state8/tools/verify_archive.py
    python -X utf8 archive/state8/tools/verify_archive.py --json
    python -X utf8 archive/state8/tools/verify_archive.py --report out.json

退出码：0 全绿 / 3 有判据不过 / 2 用法错 / 1 自身异常。
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

FNV_OFFSET_BASIS = 0x811C9DC5
FNV_PRIME = 0x01000193

SECTOR_BYTES = 512

# install-1..7 + update-1 的执行顺序，以及每步打的扇区序号。
# 注意 install-2 与 update-1 都打扇区 3：最终态归后者。
INSTALL_SEQUENCE = (
    ("install-1", 2), ("install-2", 3), ("install-3", 4), ("install-4", 5),
    ("install-5", 6), ("install-6", 0), ("install-7", 1), ("update-1", 3),
)

# restore-1..7 的执行顺序：install-7..1 的逆序。
RESTORE_SEQUENCE = ("restore-1", "restore-2", "restore-3", "restore-4",
                    "restore-5", "restore-6", "restore-7")


def fnv1a32(data: bytes) -> int:
    """FNV-1a 32，相机用的最朴素一版：逐字节先异或后相乘，无末尾混合。"""
    value = FNV_OFFSET_BASIS
    for byte in data:
        value ^= byte
        value = (value * FNV_PRIME) & 0xFFFFFFFF
    return value


def load(path: str):
    """读 JSON。"""
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def read_bin(path: str) -> bytes:
    """读二进制。"""
    with open(path, "rb") as handle:
        return handle.read()


def as_int(value) -> int:
    """把 "0x1B640BA6" / 459541414 统一成整数。"""
    if isinstance(value, str):
        return int(value, 16)
    return int(value)


def as_hex(value) -> str:
    """统一成八位大写十六进制。"""
    return "%08X" % as_int(value)


def resolve_archive_path(rel_path: str):
    """把归档内相对路径解析成绝对路径，越界或指向 res/ 返回 None。"""
    if not rel_path or os.path.isabs(rel_path):
        return None
    norm = rel_path.replace("\\", "/")
    if norm.startswith("res/") or norm.startswith("../"):
        return None
    full = os.path.abspath(os.path.join(ROOT, norm.replace("/", os.sep)))
    root_prefix = os.path.abspath(ROOT) + os.sep
    if not full.startswith(root_prefix):
        return None
    return full


class Checker:
    """累积判据结果。"""

    def __init__(self) -> None:
        self.rows = []

    def check(self, name: str, ok: bool, detail: str = "") -> None:
        """记一条判据。"""
        self.rows.append({"check": name, "ok": bool(ok), "detail": detail})

    @property
    def failed(self):
        """失败的判据。"""
        return [row for row in self.rows if not row["ok"]]

    @property
    def passed(self) -> bool:
        """是否全绿。"""
        return not self.failed


def last_writer_map() -> dict:
    """扇区序号 → 最后一次写它的步骤名。"""
    result = {}
    for name, sector_index in INSTALL_SEQUENCE:
        result[sector_index] = name
    return result


def simulate_chain_pins(start_state: int, names, step_by_name: dict,
                        states: dict, checker: Checker, label: str):
    """沿步骤链逐一更新 7-pin 状态，校验每步后的 state_table 行一致。"""
    live = [as_int(v) for v in states[start_state]["pins"]]
    cur = start_state
    for name in names:
        step = step_by_name.get(name)
        if step is None:
            checker.check("%s 步骤 %s 存在" % (label, name), False)
            return live
        sb = step.get("state_before")
        sa = step.get("state_after")
        checker.check("%s %s 状态衔接 %d→%s" % (label, name, cur, sa),
                      sb == cur and isinstance(sa, int),
                      "实得 %s→%s" % (sb, sa))
        idx = int(step["sector_index"])
        live[idx] = as_int(step["mirror_pin"])
        if isinstance(sa, int) and sa in states:
            expected_pins = [as_int(v) for v in states[sa]["pins"]]
            checker.check(
                "%s %s 写后 7-pin 等于 state_table[%d]" % (label, name, sa),
                live == expected_pins,
                "%s vs %s" % ([as_hex(v) for v in live],
                              [as_hex(v) for v in expected_pins]),
            )
            cur = sa
    return live


def verify_plan_chain(plan: dict, expected_start_pins, expected_len: int,
                      expected_end_state: int, expected_end_fnv,
                      bin_key: str, checker: Checker, label: str) -> None:
    """校验 plan.py 黑盒输出的链连续性、pin_before 与镜像落盘。"""
    steps = plan.get("steps", [])
    checker.check("%s 共 %d 步" % (label, expected_len),
                  len(steps) == expected_len, "实得 %d" % len(steps))
    checker.check("%s 终点为 state %d" % (label, expected_end_state),
                  plan.get("end_state") == expected_end_state,
                  "实得 %s" % plan.get("end_state"))
    checker.check("%s 终点三块 FNV 等于 state %d 行" % (label, expected_end_state),
                  [as_int(v) for v in plan.get("end_blocks", [])] ==
                  list(expected_end_fnv),
                  "%s vs %s" % (plan.get("end_blocks"),
                                [as_hex(v) for v in expected_end_fnv]))

    live = list(expected_start_pins)
    pin_contiguous = True
    state_contiguous = True
    cur_state = plan.get("start_state")
    for row in steps:
        idx = int(row["sector_index"])
        if as_int(row["pin_before"]) != live[idx]:
            pin_contiguous = False
        live[idx] = as_int(row["pin_after"])
        if row["state_before"] != cur_state or (
            abs(row["state_after"] - row["state_before"]) != 1
        ):
            state_contiguous = False
        cur_state = row["state_after"]

        rel = row.get(bin_key, "")
        full = resolve_archive_path(rel)
        ok_bin = full is not None and os.path.isfile(full) and \
            len(read_bin(full)) == SECTOR_BYTES
        checker.check("%s %s 的 %s 在归档内且为 512 B" % (label, row["name"], bin_key),
                      ok_bin, rel)

    checker.check("%s 每步 pin_before 与前序写入状态连续" % label, pin_contiguous)
    checker.check("%s 每步 state_before/after 连续" % label, state_contiguous)


def run_plan(chain: str, minimal: bool = False) -> dict:
    """在子进程里跑 plan.py --json，返回它算出的计划。"""
    argv = [sys.executable, "-X", "utf8",
            os.path.join(ROOT, "tools", "plan.py"), "--chain", chain, "--json"]
    if minimal:
        argv.append("--minimal")
    completed = subprocess.run(argv, capture_output=True, text=True,
                               encoding="utf-8", timeout=120)
    if completed.returncode != 0:
        raise RuntimeError("plan.py %s 退出码 %d：%s" % (
            chain, completed.returncode, (completed.stderr or "").strip()))
    return json.loads(completed.stdout)


def verify() -> dict:
    """跑完全部判据，返回结果字典。"""
    checker = Checker()

    sectors_doc = load(os.path.join(ROOT, "data", "sectors.json"))
    table_doc = load(os.path.join(ROOT, "data", "state_table.json"))
    steps_doc = load(os.path.join(ROOT, "patch", "flash_steps.json"))
    backup_doc = load(os.path.join(ROOT, "data", "backup_state0.json"))
    restore_doc = load(os.path.join(ROOT, "patch", "restore_plan.json"))
    run_doc = load(os.path.join(ROOT, "data", "run_2026-12-13.json"))

    states = {int(row["state"]): row for row in table_doc["states"]}
    checker.check("state_table 含 state 0", 0 in states)
    checker.check("state_table 含 state 8", 8 in states)
    state0_pins = [as_int(v) for v in states[0]["pins"]] if 0 in states else []
    state3_pins = [as_int(v) for v in states[3]["pins"]] if 3 in states else []
    state8_pins = [as_int(v) for v in states[8]["pins"]] if 8 in states else []
    state0_fnv = [as_int(v) for v in states[0]["fnv"]] if 0 in states else []
    state3_fnv = [as_int(v) for v in states[3]["fnv"]] if 3 in states else []
    state8_fnv = [as_int(v) for v in states[8]["fnv"]] if 8 in states else []
    checker.check("state 8 行给出七个 pin", len(state8_pins) == 7,
                  "实得 %d" % len(state8_pins))
    checker.check("state 0 行给出七个 pin", len(state0_pins) == 7,
                  "实得 %d" % len(state0_pins))

    step_by_name = {step["name"]: step for step in steps_doc["steps"]}
    writers = last_writer_map()

    sectors = {int(item["index"]): item for item in sectors_doc["sectors"]}
    checker.check("sectors.json 有 7 条扇区", len(sectors) == 7,
                  "实得 %d" % len(sectors))

    # ---- 1 / 2：state 8 二进制、state8_hex 与 pin ----
    pin8, sha8, pin0 = {}, {}, {}
    for index in sorted(sectors):
        item = sectors[index]
        path = resolve_archive_path(item["state8"]["bin"])
        if path is None or not os.path.exists(path):
            checker.check("扇区 %d 的 state8 二进制存在" % index, False,
                          item["state8"]["bin"])
            continue
        raw = read_bin(path)
        checker.check("扇区 %d state8 长度 512 B" % index,
                      len(raw) == SECTOR_BYTES, "实得 %d" % len(raw))
        digest = hashlib.sha256(raw).hexdigest()
        checker.check("扇区 %d state8 sha256 一致" % index,
                      digest == item["state8"]["sha256"],
                      "%s vs %s" % (digest[:16], item["state8"]["sha256"][:16]))
        try:
            hex_raw = bytes.fromhex(item.get("state8_hex", ""))
            hex_ok = hex_raw == raw
        except ValueError:
            hex_ok = False
        checker.check("扇区 %d state8_hex 与 bin 逐字节一致" % index, hex_ok)

        pin = fnv1a32(raw)
        checker.check("扇区 %d state8 FNV 等于 sectors.json 的 pin" % index,
                      pin == as_int(item["state8"]["pin"]),
                      "0x%08X vs %s" % (pin, item["state8"]["pin"]))
        pin8[index] = pin
        sha8[index] = digest

        writer = writers.get(index)
        checker.check("扇区 %d 有最后写入步" % index, writer is not None, str(writer))
        if writer and writer in step_by_name:
            expected = as_int(step_by_name[writer]["mirror_pin"])
            checker.check("扇区 %d FNV 等于 %s 的 mirror_pin" % (index, writer),
                          pin == expected, "0x%08X vs 0x%08X" % (pin, expected))

    assembled = [pin8.get(index) for index in range(7)]
    checker.check("七个扇区 pin 按 idx 拼起来等于 state 8 行",
                  assembled == state8_pins,
                  "%s vs %s" % ([as_hex(v) if v is not None else None
                                 for v in assembled],
                                [as_hex(v) for v in state8_pins]))

    # update-1 必须真的覆盖过 install-2：两者镜像不同，但最终 pin 归 update-1
    if "install-2" in step_by_name and "update-1" in step_by_name:
        checker.check("install-2 与 update-1 的镜像不同（否则 update-1 无意义）",
                      step_by_name["install-2"]["mirror_sha256"] !=
                      step_by_name["update-1"]["mirror_sha256"])
        checker.check("扇区 3 的最终 pin 归 update-1 而不是 install-2",
                      pin8.get(3) == as_int(step_by_name["update-1"]["mirror_pin"]) and
                      pin8.get(3) != as_int(step_by_name["install-2"]["mirror_pin"]))

    # ---- 2b：install-2 / revert-1 中间态镜像 ----
    inter = sectors.get(3, {}).get("intermediate")
    checker.check("sectors[3] 含 intermediate 中间态描述", inter is not None)
    if inter is not None:
        inter_rel = inter.get("bin", "")
        inter_path = resolve_archive_path(inter_rel)
        checker.check("中间态镜像路径为 bin/intermediate/sector_03ABB400.bin",
                      inter_rel == "bin/intermediate/sector_03ABB400.bin" and
                      inter_path is not None and os.path.isfile(inter_path),
                      inter_rel)
        if inter_path is not None and os.path.isfile(inter_path):
            inter_raw = read_bin(inter_path)
            inter_sha = hashlib.sha256(inter_raw).hexdigest()
            inter_pin = fnv1a32(inter_raw)
            checker.check("中间态镜像长度 512 B", len(inter_raw) == SECTOR_BYTES)
            checker.check("中间态镜像 sha256 与 sectors[3].intermediate 一致",
                          inter_sha == inter.get("sha256"))
            checker.check("中间态镜像 FNV 与 sectors[3].intermediate 一致",
                          inter_pin == as_int(inter.get("pin", 0)),
                          "0x%08X vs %s" % (inter_pin, inter.get("pin")))
            for step_name in ("install-2", "revert-1"):
                st = step_by_name.get(step_name)
                if st is not None:
                    checker.check(
                        "中间态镜像与 %s mirror_sha256 / mirror_pin 一致" % step_name,
                        inter_sha == st["mirror_sha256"] and
                        inter_pin == as_int(st["mirror_pin"]),
                    )

    # ---- 3：state 0 侧 ----
    for index in sorted(sectors):
        item = sectors[index]
        path = resolve_archive_path(item["state0"]["bin"])
        if path is None or not os.path.exists(path):
            checker.check("扇区 %d 的 state0 二进制存在" % index, False,
                          item["state0"]["bin"])
            continue
        raw = read_bin(path)
        digest = hashlib.sha256(raw).hexdigest()
        checker.check("扇区 %d state0 sha256 一致" % index,
                      digest == item["state0"]["sha256"])
        pin = fnv1a32(raw)
        checker.check("扇区 %d state0 FNV 等于记录的 pin" % index,
                      pin == as_int(item["state0"]["pin"]),
                      "0x%08X vs %s" % (pin, item["state0"]["pin"]))
        pin0[index] = pin

    assembled0 = [pin0.get(index) for index in range(7)]
    checker.check("七个 state0 扇区 pin 按 idx 拼起来等于 state 0 行",
                  assembled0 == state0_pins,
                  "%s vs %s" % ([as_hex(v) if v is not None else None
                                 for v in assembled0],
                                [as_hex(v) for v in state0_pins]))

    # ---- 3b：state0 二进制与真机备份清单 ----
    backup = {item["address"]: item for item in backup_doc["sectors"]}
    for index in sorted(sectors):
        item = sectors[index]
        record = backup.get(item["address"])
        checker.check("扇区 %s 出现在真机备份清单" % item["address"],
                      record is not None)
        if record is None:
            continue
        path = resolve_archive_path(item["state0"]["bin"])
        if path is None or not os.path.exists(path):
            continue
        digest = hashlib.sha256(read_bin(path)).hexdigest()
        checker.check("扇区 %s state0 等于真机备份 sha256" % item["address"],
                      digest == record["sha256"],
                      "%s vs %s" % (digest[:16], record["sha256"][:16]))

    # ---- 4：三块三元组与 run_2026-12-13.json ----
    checker.check("state 0 三元组 = 23A386CD / D2F86300 / 81B272B0",
                  [as_hex(v) for v in state0_fnv] ==
                  ["23A386CD", "D2F86300", "81B272B0"],
                  str([as_hex(v) for v in state0_fnv]))
    checker.check("state 8 三元组 = 96B33CE6 / 2ACB7521 / AC4B8B05",
                  [as_hex(v) for v in state8_fnv] ==
                  ["96B33CE6", "2ACB7521", "AC4B8B05"],
                  str([as_hex(v) for v in state8_fnv]))
    checker.check("state 0 与 state 8 三元组互不相同", state0_fnv != state8_fnv)

    blocks = sectors_doc.get("blocks", [])
    checker.check("sectors.json 记了三块", len(blocks) == 3, "实得 %d" % len(blocks))
    block_by_idx = {}
    for block in blocks:
        index = int(block["index"])
        block_by_idx[index] = block
        if index >= len(state8_fnv):
            checker.check("blk%d 有 state 8 三元组" % index, False)
            continue
        checker.check("blk%d 的 state8 三元组与 state_table 一致" % index,
                      as_int(block["fnv_state8"]) == state8_fnv[index],
                      "%s vs %s" % (block["fnv_state8"], as_hex(state8_fnv[index])))
        checker.check("blk%d 的 state0 三元组与 state_table 一致" % index,
                      as_int(block["fnv_state0"]) == state0_fnv[index],
                      "%s vs %s" % (block["fnv_state0"], as_hex(state0_fnv[index])))

    run_blocks = run_doc.get("blocks", [])
    checker.check("run_2026-12-13.json 记了 3 块", len(run_blocks) == 3,
                  "实得 %d" % len(run_blocks))
    for rblk in run_blocks:
        idx = int(rblk["block"])
        sec_blk = block_by_idx.get(idx)
        base_ok = sec_blk is not None and as_int(rblk["base"]) == as_int(sec_blk["base"])
        checker.check("run_2026-12-13 blk%d 基址与 sectors.json 一致" % idx, base_ok)
        flags_ok = (
            rblk.get("complete") is True and
            rblk.get("match") is True and
            rblk.get("all_restored") is True
        )
        checker.check("run_2026-12-13 blk%d complete/match/all_restored 为 True" % idx,
                      flags_ok)
        fnv_ok = (
            idx < len(state8_fnv) and
            as_int(rblk["fnv"]) == as_int(rblk["expect"]) == state8_fnv[idx]
        )
        checker.check("run_2026-12-13 blk%d fnv == expect == state8" % idx, fnv_ok)

    # ---- 5：16 条步骤全量一致性 + 归档内 mirror_bin + 全链状态机模拟 ----
    needed = [name for name, _ in INSTALL_SEQUENCE] + list(RESTORE_SEQUENCE) + \
             ["revert-1"]
    missing = [name for name in needed if name not in step_by_name]
    checker.check("flash_steps.json 含 16 条步骤", not missing, "缺 %s" % missing)

    for name in needed:
        step = step_by_name.get(name)
        if step is None:
            continue
        idx = int(step["sector_index"])
        checker.check("%s 含 state_before/state_after" % name,
                      isinstance(step.get("state_before"), int) and
                      isinstance(step.get("state_after"), int))
        checker.check("%s 的目标地址等于 sectors.json 的 idx %d" % (name, idx),
                      idx in sectors and
                      as_int(step["target"]) == as_int(sectors[idx]["address"]),
                      "%s vs %s" % (step["target"],
                                    sectors.get(idx, {}).get("address")))
        checker.check("%s 写满一页 0x200" % name, as_int(step["length"]) == 0x200)

        mrel = step.get("mirror_bin", "")
        mpath = resolve_archive_path(mrel)
        m_ok = False
        if mpath is not None and os.path.isfile(mpath):
            mraw = read_bin(mpath)
            m_ok = (
                len(mraw) == SECTOR_BYTES and
                hashlib.sha256(mraw).hexdigest() == step["mirror_sha256"] and
                fnv1a32(mraw) == as_int(step["mirror_pin"])
            )
        checker.check("%s mirror_bin 在归档内且 sha256/FNV 匹配" % name, m_ok, mrel)

    simulate_chain_pins(0, steps_doc.get("chain_install", []),
                        step_by_name, states, checker, "install模拟")
    simulate_chain_pins(8, steps_doc.get("chain_rollback", []),
                        step_by_name, states, checker, "rollback模拟")

    # ---- 6：回滚链与 restore_plan.json 完整性 ----
    chain_rollback = steps_doc.get("chain_rollback") or []
    checker.check("chain_rollback 从 revert-1 起（state 8 先退回 7）",
                  chain_rollback[:1] == ["revert-1"],
                  "实得 %s" % (chain_rollback[:1],))
    checker.check("chain_rollback 共 8 步（1 次 revert + 7 次 restore）",
                  len(chain_rollback) == 8, "实得 %d" % len(chain_rollback))
    checker.check("chain_rollback 后七步按 restore-1..7 顺序",
                  chain_rollback[1:] == ["restore-%d" % n for n in range(1, 8)],
                  "实得 %s" % (chain_rollback[1:],))

    rp_steps = restore_doc.get("steps", [])
    checker.check("restore_plan.json steps 共 8 步且顺序等于 chain_rollback",
                  [s.get("name") for s in rp_steps] == chain_rollback,
                  str([s.get("name") for s in rp_steps]))
    for idx, rstep in enumerate(rp_steps, start=1):
        name = rstep.get("name", "")
        fstep = step_by_name.get(name)
        if fstep is None:
            checker.check("restore_plan %s 存在于 flash_steps" % name, False)
            continue
        rbin = rstep.get("restores_bin", "")
        rpath = resolve_archive_path(rbin)
        match_ok = (
            rstep.get("ordinal") == idx and
            as_int(rstep.get("target", 0)) == as_int(fstep["target"]) and
            rstep.get("sector_index") == fstep["sector_index"] and
            as_int(rstep.get("mirror_pin", 0)) == as_int(fstep["mirror_pin"]) and
            rstep.get("mirror_sha256") == fstep["mirror_sha256"] and
            as_int(rstep.get("restores_pin", 0)) == as_int(fstep["mirror_pin"]) and
            rbin == fstep.get("mirror_bin") and
            rstep.get("state_before") == fstep.get("state_before") and
            rstep.get("state_after") == fstep.get("state_after") and
            rpath is not None and os.path.isfile(rpath) and
            len(read_bin(rpath)) == SECTOR_BYTES
        )
        checker.check("restore_plan #%d %s 与 flash_steps 及归档镜像一致" % (idx, name),
                      match_ok)

    min_doc = restore_doc.get("minimal_chain", {})
    expected_min = ["revert-1", "restore-1", "restore-2", "restore-3", "restore-4"]
    checker.check("restore_plan.minimal_chain.steps 为 5 步且 resulting_state==3",
                  min_doc.get("steps") == expected_min and
                  min_doc.get("resulting_state") == 3)
    min_live = simulate_chain_pins(8, min_doc.get("steps", []),
                                   step_by_name, states, checker, "minimal模拟")
    checker.check("minimal_chain 结束后等于 state 3 且仅扇区 2/3/4 异于 state 0",
                  min_live == state3_pins and
                  all(min_live[i] != state0_pins[i] for i in (2, 3, 4)) and
                  all(min_live[i] == state0_pins[i] for i in (0, 1, 5, 6)))

    # ---- 7：三份计划真跑一遍（子进程，黑盒）——证的是操作者拿到的输出 ----
    plan_install = run_plan("install")
    verify_plan_chain(plan_install, state0_pins, 8, 8, state8_fnv,
                      "mirror_bin", checker, "plan.py --chain install")
    checker.check("plan.py install 第 2 步后扇区 3 为 0xE7277CFA（非终态 pin）",
                  (lambda s: len(s) >= 2 and
                   as_int(s[1]["pin_after"]) == 0xE7277CFA and
                   as_int(s[1]["final_pin"]) == 0xDEDE19BA and
                   s[1]["overwritten_later"] is True)(
                       plan_install.get("steps", [])))
    checker.check("plan.py install 第 8 步 update-1 pin_before 为 0xE7277CFA",
                  (lambda s: len(s) >= 8 and
                   s[7]["name"] == "update-1" and
                   as_int(s[7]["pin_before"]) == 0xE7277CFA and
                   as_int(s[7]["pin_after"]) == 0xDEDE19BA)(
                       plan_install.get("steps", [])))

    plan_rollback = run_plan("rollback")
    verify_plan_chain(plan_rollback, state8_pins, 8, 0, state0_fnv,
                      "restores_bin", checker, "plan.py --chain rollback")
    checker.check("plan.py rollback 首步 revert-1 指向中间态 bin 且状态 8→7",
                  (lambda s: bool(s) and s[0]["name"] == "revert-1" and
                   s[0]["restores_bin"] == "bin/intermediate/sector_03ABB400.bin" and
                   (s[0]["state_before"], s[0]["state_after"]) == (8, 7))(
                       plan_rollback.get("steps", [])))
    checker.check("plan.py rollback 第 7 步 restore-6 pin_before 为 0xE7277CFA",
                  (lambda s: len(s) >= 7 and
                   s[6]["name"] == "restore-6" and
                   as_int(s[6]["pin_before"]) == 0xE7277CFA and
                   as_int(s[6]["pin_after"]) == 0x1DFDF7C5)(
                       plan_rollback.get("steps", [])))

    plan_minimal = run_plan("rollback", minimal=True)
    verify_plan_chain(plan_minimal, state8_pins, 5, 3, state3_fnv,
                      "restores_bin", checker, "plan.py --chain rollback --minimal")

    # ---- 8：纯离线工具纪律自证 ----
    checker.check("tools/dump_state.py 已移除（仅保留纯离线工具）",
                  not os.path.exists(os.path.join(ROOT, "tools", "dump_state.py")))

    banned = ("write" + "_flash", "FLASH" + "_WRITE", "ser" + "ial.Serial",
              "im" + "port serial", "os.re" + "move",
              "write" + "_sector", "set" + "_state",
              "kit" + ".", "open" + "_session", "Flash" + "Proxy")
    tool_files = sorted(glob.glob(os.path.join(ROOT, "tools", "*.py")))
    for tool_path in tool_files:
        with open(tool_path, "r", encoding="utf-8") as handle:
            source = handle.read()
        hits = [token for token in banned if token in source]
        checker.check("%s 不含 kit 导入、写通路与串口依赖" %
                      os.path.basename(tool_path), not hits, "命中 %s" % hits)

    return {
        "schema": "state8/verify/1",
        "root": ROOT,
        "passed": checker.passed,
        "total": len(checker.rows),
        "failed": len(checker.failed),
        "failures": checker.failed,
        "rows": checker.rows,
    }


def main(argv=None) -> int:
    """入口。"""
    parser = argparse.ArgumentParser(
        description="state8 归档离线自证（零副作用，不连相机）")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument("--report", default=None, help="把结果写到此文件")
    parser.add_argument("--quiet", action="store_true", help="只打印结论")
    args = parser.parse_args(argv)

    try:
        result = verify()
    except Exception as error:  # noqa: BLE001
        print("自身异常：%s: %s" % (type(error).__name__, error), file=sys.stderr)
        return 1

    if args.report:
        with open(args.report, "w", encoding="utf-8") as handle:
            json.dump(result, handle, ensure_ascii=False, indent=1)

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=1))
    else:
        if not args.quiet:
            for row in result["rows"]:
                mark = "ok  " if row["ok"] else "FAIL"
                detail = ""
                if not row["ok"] and row["detail"]:
                    detail = "  " + row["detail"]
                print("[%s] %s%s" % (mark, row["check"], detail))
            print()
        print("%d 条判据，%d 通过，%d 失败 → %s" % (
            result["total"], result["total"] - result["failed"],
            result["failed"], "全绿" if result["passed"] else "有断裂"))

    return 0 if result["passed"] else 3


if __name__ == "__main__":
    sys.exit(main())
