# -*- coding: utf-8 -*-
"""state8 归档执行计划打印器。

把 archive/state8/patch/ 下的表驱动计划展开成人可读 / 机可读的执行计划。
**零副作用**：不导入项目 kit、不建串口、不发任何请求、不写任何文件。

两种链：

    --chain install    八步：install-1..7 + update-1，state 0 → 8
    --chain rollback   八步：revert-1 + restore-1..7，state 8 → 0（--minimal 为五步最短断链方案）

用法：
    python -X utf8 archive/state8/tools/plan.py --chain install
    python -X utf8 archive/state8/tools/plan.py --chain rollback
    python -X utf8 archive/state8/tools/plan.py --chain install --json
    python -X utf8 archive/state8/tools/plan.py --chain rollback --minimal

退出码：0 正常 / 2 用法错 / 1 自身异常。
"""

from __future__ import annotations

import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SECTOR_BYTES = 512


def load(path: str):
    """读 JSON。"""
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def hex_int(value) -> int:
    """统一成整数。"""
    if isinstance(value, str):
        return int(value, 16)
    return int(value)


def build_install_plan(steps_doc: dict, sectors_doc: dict,
                       table_doc: dict) -> dict:
    """展开八步安装计划。"""
    step_by_name = {step["name"]: step for step in steps_doc["steps"]}
    sectors = {int(item["index"]): item for item in sectors_doc["sectors"]}
    states = {int(row["state"]): row for row in table_doc["states"]}

    sequence = steps_doc["chain_install"]
    live_pins = ["0x" + pin for pin in states[0]["pins"]]
    expected_prev_state = 0

    rows = []
    for ordinal, name in enumerate(sequence, start=1):
        step = step_by_name[name]
        sector_index = int(step["sector_index"])
        sector = sectors[sector_index]
        state_before = int(step["state_before"])
        state_after = int(step["state_after"])
        if state_before != expected_prev_state:
            raise ValueError(
                "%s state_before=%d 与上一步终点 %d 不连续"
                % (name, state_before, expected_prev_state)
            )
        expected_prev_state = state_after

        pin_before = live_pins[sector_index]
        pin_after = step["mirror_pin"]
        live_pins[sector_index] = pin_after
        if [hex_int(p) for p in live_pins] != [
            hex_int(p) for p in states[state_after]["pins"]
        ]:
            raise ValueError(
                "%s 写后 7-pin 与 state_table[%d] 不一致" % (name, state_after)
            )

        mirror_bin = step["mirror_bin"]
        rows.append({
            "ordinal": ordinal,
            "name": name,
            "step_id": step["step_id"],
            "target": step["target"],
            "sector_index": sector_index,
            "length": step["length"],
            "layout": step["layout"],
            "mirror_pin": step["mirror_pin"],
            "mirror_sha256": step["mirror_sha256"],
            "mirror_bin": mirror_bin,
            "blob": step["blob"],
            "state_before": state_before,
            "state_after": state_after,
            "pin_before": pin_before,
            "pin_after": pin_after,
            "final_pin": sector["state8"]["pin"],
            "overwritten_later": hex_int(pin_after) != hex_int(sector["state8"]["pin"]),
            "write": {
                "x0": "源缓冲（512 B 归档镜像：%s）" % mirror_bin,
                "w1": step["target"],
                "w2": "0x200",
                "api": steps_doc["write_api"]["address"],
                "success": "0",
            },
            "after_write": [
                "读回同一扇区 512 B，逐字节与 %s（sha256=%s）比对"
                % (mirror_bin, step["mirror_sha256"]),
                "三块整块 FNV 复算，必须等于 state_table 的 state %d 行" % state_after,
            ],
        })

    return {
        "schema": "state8/plan/1",
        "chain": "install",
        "start_state": 0,
        "end_state": expected_prev_state,
        "start_blocks": states[0]["fnv"],
        "end_blocks": states[expected_prev_state]["fnv"],
        "steps": rows,
    }


def build_rollback_plan(steps_doc: dict, sectors_doc: dict,
                        table_doc: dict, minimal: bool = False) -> dict:
    """展开回滚计划。"""
    plan_doc = load(os.path.join(ROOT, "patch", "restore_plan.json"))
    step_by_name = {step["name"]: step for step in steps_doc["steps"]}
    states = {int(row["state"]): row for row in table_doc["states"]}

    names = plan_doc["minimal_chain"]["steps"] if minimal else \
        steps_doc["chain_rollback"]

    live_pins = ["0x" + pin for pin in states[8]["pins"]]
    expected_prev_state = 8

    rows = []
    for ordinal, name in enumerate(names, start=1):
        step = step_by_name[name]
        sector_index = int(step["sector_index"])
        state_before = int(step["state_before"])
        state_after = int(step["state_after"])
        if state_before != expected_prev_state:
            raise ValueError(
                "%s state_before=%d 与上一步终点 %d 不连续"
                % (name, state_before, expected_prev_state)
            )
        expected_prev_state = state_after

        pin_before = live_pins[sector_index]
        pin_after = step["mirror_pin"]
        live_pins[sector_index] = pin_after
        if [hex_int(p) for p in live_pins] != [
            hex_int(p) for p in states[state_after]["pins"]
        ]:
            raise ValueError(
                "%s 写后 7-pin 与 state_table[%d] 不一致" % (name, state_after)
            )

        mirror_bin = step["mirror_bin"]
        is_revert = name.startswith("revert")
        src_desc = (
            "源缓冲（install-2 / revert-1 中间态 512 B 镜像：%s）" % mirror_bin
            if is_revert
            else "源缓冲（state0 扇区 512 B 镜像：%s）" % mirror_bin
        )
        rows.append({
            "ordinal": ordinal,
            "name": name,
            "target": step["target"],
            "sector_index": sector_index,
            "length": step["length"],
            "layout": step["layout"],
            "mirror_pin": step["mirror_pin"],
            "mirror_sha256": step["mirror_sha256"],
            "mirror_bin": mirror_bin,
            "pin_before": pin_before,
            "pin_after": pin_after,
            "restores_pin": pin_after,
            "restores_bin": mirror_bin,
            "state_before": state_before,
            "state_after": state_after,
            "write": {
                "x0": src_desc,
                "w1": step["target"],
                "w2": "0x200",
                "api": steps_doc["write_api"]["address"],
                "success": "0",
            },
            "after_write": [
                "读回同一扇区 512 B，逐字节与 %s 比对" % mirror_bin,
                "三块整块 FNV 复算，必须等于 state_table 的 state %d 行" % state_after,
            ],
        })

    end_state = rows[-1]["state_after"] if rows else 8
    return {
        "schema": "state8/plan/1",
        "chain": "rollback-minimal" if minimal else "rollback",
        "start_state": 8,
        "end_state": end_state,
        "start_blocks": states[8]["fnv"],
        "end_blocks": states[end_state]["fnv"],
        "note": plan_doc["minimal_chain"]["caveat"] if minimal else
                plan_doc["ordering"],
        "steps": rows,
    }


def render(plan: dict) -> str:
    """人读渲染。"""
    lines = []
    lines.append("%s 链：state %d → %d" % (plan["chain"], plan["start_state"],
                                          plan["end_state"]))
    lines.append("  起点三块 FNV：%s" % " / ".join(plan["start_blocks"]))
    lines.append("  终点三块 FNV：%s" % " / ".join(plan["end_blocks"]))
    if plan.get("note"):
        lines.append("  说明：%s" % plan["note"])
    lines.append("")
    header = "%-3s %-10s %-11s %-4s %-6s %-11s %-11s %s" % (
        "#", "step", "target", "idx", "len", "pin_before", "pin_after",
        "状态")
    lines.append(header)
    lines.append("-" * len(header))
    for row in plan["steps"]:
        before = row.get("pin_before") or row.get("mirror_pin")
        after = row.get("pin_after") or row.get("restores_pin")
        lines.append("%-3d %-10s %-11s %-4d %-6s %-11s %-11s %d→%d" % (
            row["ordinal"], row["name"], row["target"].replace("0x0", "0x"),
            row["sector_index"], row["length"], before, after,
            row["state_before"], row["state_after"]))
    lines.append("")
    lines.append("每步写入后必须：① 读回 512 B 逐字节比对 ② 三块整块 FNV 复算命中")
    if plan["steps"]:
        lines.append(
            "写入 API：%s（x0=源 / w1=目标 / w2=0x200 / 成功返回 0 / 内部自带擦除）"
            % plan["steps"][0]["write"]["api"])
    return "\n".join(lines)


def main(argv=None) -> int:
    """入口。"""
    parser = argparse.ArgumentParser(
        description="state8 归档执行计划（零副作用，不连相机）")
    parser.add_argument("--chain", choices=("install", "rollback"),
                        default="install", help="要展开的链")
    parser.add_argument("--minimal", action="store_true",
                        help="rollback 链只出五步最短断链方案（落到 state 3）")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    args = parser.parse_args(argv)

    try:
        steps_doc = load(os.path.join(ROOT, "patch", "flash_steps.json"))
        sectors_doc = load(os.path.join(ROOT, "data", "sectors.json"))
        table_doc = load(os.path.join(ROOT, "data", "state_table.json"))
        if args.chain == "install":
            plan = build_install_plan(steps_doc, sectors_doc, table_doc)
        else:
            plan = build_rollback_plan(steps_doc, sectors_doc, table_doc,
                                       minimal=args.minimal)
    except Exception as error:  # noqa: BLE001
        print("自身异常：%s: %s" % (type(error).__name__, error), file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(plan, ensure_ascii=False, indent=1))
    else:
        print(render(plan))
    return 0


if __name__ == "__main__":
    sys.exit(main())
