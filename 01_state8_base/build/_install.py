# -*- coding: utf-8 -*-
"""真机八步 install 驱动：残留审计 → 固件校验 → 装载自检 → 起始态护栏 → 备份 → 逐步写 → 整块 FNV 复核。

用法：
  python -X utf8 build/_install.py --plan --offline             # 纯离线校验计划与内存布局，零串口接触
  python -X utf8 build/_install.py --plan                       # 残留审计 + 只读预检 + 打印计划，零写入
  python -X utf8 build/_install.py --probe-state                # 只读探测当前 Flash 处于 State 0..8（仅用空地 RAM）
  python -X utf8 build/_install.py --backup                     # 装载模块（只写 RAM）+ 自检 + 备份七条扇区
  python -X utf8 build/_install.py --chain install --steps 8 --verify
  python -X utf8 build/_install.py --chain uninstall --from-state 8 --verify
  python -X utf8 build/_install.py --chain install --steps 8 --resume --verify    # 断点续传：自动按实测 State 续刷
  python -X utf8 build/_install.py --chain uninstall --resume --verify            # 断点续传：自动按实测 State 续卸

纪律：
  * 我们自己的暂存空地（0x11F502240..0x11F503000）与读块蹦床页（0x11F503000..0x11F503200）
    在首次使用前都实测全零，之后只有我们自己的运行往里写过；用之前先把残留打印出来、
    整段清零、再复验全零，并在退出 finally 中清理与关闭串口；
  * 0x11F600000 一带实测是**固件自己的数据**（installflow 的旧默认暂存址），绝不写；
  * 写 Flash 前默认强制核对机型固件指纹（DC-S9 / 0210）与当前 Flash 起始状态（防重刷或撕裂）；
  * 指针槽由 tramp.run 在 finally 里还原，脚本结束时再核对一次；
  * 写 flash 之前先把七条白名单扇区整页读出来落盘，任何一步失败都能按原字节重放。
"""
import argparse
import hashlib
import importlib.util
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from kit.s9mod import blockfnv, flash, inmcu, installflow, moverflow, tramp  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "_flashprobe", os.path.join(ROOT, "build", "_flashprobe.py"))
fp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fp)

LOAD = fp.LOAD
TARGET = fp.TARGET
HOLE_LO = fp.HOLE_LO
HOLE_HI = fp.HOLE_HI
TRAMP_WITNESS = fp.TRAMP_WITNESS
MODULE_RECEIPT = fp.MODULE_RECEIPT
MODULE_CTX = fp.MODULE_CTX
IMAGE = fp.IMAGE
POINTER = fp.POINTER
FNV_LO = 0x11F503000
FNV_HI = 0x11F503200
BACKUP_DIR = os.path.join(ROOT, "build", "install_backup")

# 暂存窗口只用我们自己实测过的空地；0x11F600000 是固件数据，禁止使用。
STAGE_SRC = 0x11F502A80
STAGE_BACK = 0x11F502C80
FORBIDDEN_STAGE = (0x11F600000, 0x11F602000)
PAGE = installflow.WRITE_PAGE


def log(text):
    print(text, flush=True)


def read_ram(link, base, length):
    out = bytearray()
    while len(out) < length:
        step = min(0x400, length - len(out))
        step -= step % 8
        if step <= 0:
            step = length - len(out)
        out += link.dq_bytes(base + len(out), step)
    return bytes(out[:length])


def write_ram(link, base, data):
    if base % 8 or len(data) % 8:
        raise RuntimeError("地址 0x%X 或长度 %d 不是 8 的倍数" % (base, len(data)))
    offset = 0
    while offset < len(data):
        step = min(0x400, len(data) - offset)
        link.eq_bytes(base + offset, data[offset:offset + step])
        offset += step


def words(blob):
    return " ".join("0x%08X" % int.from_bytes(blob[i:i + 4], "little")
                    for i in range(0, len(blob) - len(blob) % 4, 4))


def build_plan():
    return moverflow.mover_plan(fp.probe_module(), LOAD)


class TriggerLink(object):
    """给 InstallFlow 用的链路适配器：把「触发机内模块」翻译成一次蹦床原生调用。"""

    def __init__(self, link, plan):
        self.link = link
        self.plan = plan
        self.runs = []

    def dq_bytes(self, addr, length, timeout=2.0):
        return self.link.dq_bytes(addr, length)

    def eq_bytes(self, addr, data, timeout=2.0):
        return self.link.eq_bytes(addr, data)

    def execute_persist_request(self):
        self.link.eq_bytes(TRAMP_WITNESS, b"\x00" * 32)
        result = tramp.run(self.link, self.plan)
        self.runs.append(result)
        return result


def trigger_once(link, plan, raw):
    """发布 24 字节请求 → 触发 → 收割蹦床见证与模块回执。"""
    link.eq_bytes(MODULE_RECEIPT, b"\x00" * 16)
    link.eq_bytes(MODULE_CTX, raw)
    echo = link.dq_bytes(MODULE_CTX, 24)
    if echo[:len(raw)] != raw:
        raise RuntimeError("请求块回读不符: %s" % echo.hex(" "))
    link.eq_bytes(TRAMP_WITNESS, b"\x00" * 32)
    result = tramp.run(link, plan)
    witness = link.dq_bytes(TRAMP_WITNESS, 32)
    receipt = link.dq_bytes(MODULE_RECEIPT, 16)
    return result, witness, receipt


def audit_scratch(link):
    """打印我们自己两块暂存区里的残留（只读）。"""
    report = []
    for name, base, length in (("空地", HOLE_LO, HOLE_HI - HOLE_LO),
                               ("读块蹦床页", FNV_LO, FNV_HI - FNV_LO)):
        blob = read_ram(link, base, length)
        dirty = fp.nonzero_ranges(blob, base)
        report.append((name, base, length, dirty))
        log("   %s 0x%08X..0x%08X 非零区间 %d 段"
            % (name, base, base + length, len(dirty)))
        for low, high in dirty[:12]:
            log("      0x%08X..0x%08X" % (low, high))
        if len(dirty) > 12:
            log("      …另有 %d 段" % (len(dirty) - 12))
    return report


def clear_scratch(link):
    """把两块暂存区整段清零并复验；复验不过就抛错（此时已写过零，但都在我们自己的区里）。"""
    for name, base, length in (("空地", HOLE_LO, HOLE_HI - HOLE_LO),
                               ("读块蹦床页", FNV_LO, FNV_HI - FNV_LO)):
        write_ram(link, base, b"\x00" * length)
        blob = read_ram(link, base, length)
        dirty = fp.nonzero_ranges(blob, base)
        if dirty:
            raise RuntimeError("%s 清零后仍有非零区间 %s"
                               % (name, ", ".join("0x%08X..0x%08X" % item
                                                  for item in dirty[:8])))
        log("   %s 已清零并复验全零" % name)


def probe_current_state(link):
    """只读探测三块整块 FNV 并识别当前 Flash 状态（0..8 或 -1）。"""
    results = blockfnv.run_blocks(link, expect=None, load=FNV_LO, host=False)
    values = [int(item.fnv) for item in results]
    ok = all(item.verdict == blockfnv.VERDICT_OK for item in results)
    for item in results:
        log("   块 %d 整块 FNV 0x%08X (%s)"
            % (item.block, int(item.fnv), item.verdict))
    state = flash.identify_state(values) if ok else -1
    if state >= 0:
        log("当前 Flash 状态：State %d" % state)
    else:
        log("当前 Flash 状态：未知 / 非标态 (%s)" % ", ".join("0x%08X" % v for v in values))
    return ok, state, values


def verify_state(link, state):
    expect = dict(enumerate(flash.expected_triplet(int(state))))
    results = blockfnv.run_blocks(link, expect=expect, load=FNV_LO, host=False)
    ok = all(item.verdict == blockfnv.VERDICT_OK for item in results)
    for item in results:
        log("   块 %d 整块 FNV 0x%08X 期望 0x%08X %s"
            % (item.block, int(item.fnv), int(expect[item.block]),
               "OK" if item.verdict == blockfnv.VERDICT_OK else item.verdict))
    return ok, [int(item.fnv) for item in results]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", action="store_true", help="残留审计 + 只读预检 + 打印计划")
    parser.add_argument("--offline", action="store_true", help="纯离线校验计划与内存布局（不连串口）")
    parser.add_argument("--probe-state", action="store_true", help="只读探测当前 Flash 所处 State 0..8")
    parser.add_argument("--backup", action="store_true", help="装载 + 自检 + 备份七条扇区")
    parser.add_argument("--steps", type=int, default=0, help="跑前 N 步 install")
    parser.add_argument("--verify", action="store_true", help="跑完后复核整块 FNV")
    parser.add_argument("--verify-state", type=int, default=-1, help="只复核某状态")
    parser.add_argument("--from-state", type=int, default=0, help="从哪个状态起步")
    parser.add_argument("--chain", choices=("install", "uninstall"),
                        default="install", help="跑哪条链")
    parser.add_argument("--skip-start-check", action="store_true",
                        help="跳过写入前的实时起始状态护栏（仅限断点人工恢复时使用）")
    parser.add_argument("--resume", action="store_true",
                        help="断点续传：写入前实测当前 Flash State，install 接受 0..7 自动续刷，uninstall 接受 1..8 自动续卸")
    parser.add_argument("--port", default="COM3", help="串口号（默认 COM3）")
    parser.add_argument("--out", default="", help="运行结果 JSON 输出路径（默认 build/runs/<chain>_<ts>/install_run.json）")
    args = parser.parse_args()

    if args.chain == "install":
        entries = installflow.install_plan(stage_src=STAGE_SRC)
        log("install 链：%d 步" % len(entries))
    else:
        if args.resume and args.from_state == 0:
            # 断点续传：实际起始状态要连上相机实测后再生成，这里先留空计划。
            entries = []
            log("uninstall 链（断点续传）：起始状态待实测，自动从实测 State 卸载回 State 0")
        else:
            entries = installflow.uninstall_plan(args.from_state,
                                                 stage_src=STAGE_SRC)
            log("uninstall 链（从状态 %d）：%d 步" % (args.from_state, len(entries)))
    for entry in entries:
        log("   %s state %d->%d 目标 0x%08X len=0x%X"
            % (entry.name, entry.state_before, entry.state_after,
               entry.address, entry.length))

    image = open(IMAGE, "rb").read()
    log("模块镜像 %d 字节 sha256 %s" % (len(image), hashlib.sha256(image).hexdigest()[:16]))
    if len(image) % 8:
        raise RuntimeError("模块镜像长度不是 8 的倍数")

    plan = build_plan()
    fnv_plan = blockfnv.plan(load=FNV_LO)
    log("交接蹦床 %d 字节 sha256 %s @0x%08X" % (plan.length, plan.sha256[:16], LOAD))
    log("读块蹦床 %d 字节 sha256 %s @0x%08X" % (fnv_plan.length, fnv_plan.sha256[:16], FNV_LO))

    # ---- 布局自检：五个写区互不重叠，且都在我们自己的空地里
    areas = [("交接蹦床", LOAD, LOAD + plan.padded),
             ("模块镜像", TARGET, TARGET + len(image)),
             ("源暂存", STAGE_SRC, STAGE_SRC + PAGE),
             ("读回暂存", STAGE_BACK, STAGE_BACK + PAGE),
             ("读块蹦床", FNV_LO, FNV_LO + fnv_plan.padded)]
    for index, (name_a, low_a, high_a) in enumerate(areas):
        if not (HOLE_LO <= low_a and high_a <= FNV_HI):
            raise RuntimeError("%s 0x%08X..0x%08X 不在我们自己的暂存区内"
                               % (name_a, low_a, high_a))
        for name_b, low_b, high_b in areas[index + 1:]:
            if not (high_a <= low_b or high_b <= low_a):
                raise RuntimeError("%s 与 %s 重叠" % (name_a, name_b))
    if not (FORBIDDEN_STAGE[1] <= STAGE_SRC or STAGE_SRC + PAGE <= FORBIDDEN_STAGE[0]):
        raise RuntimeError("暂存窗口撞上固件数据区")
    log("布局自检通过：%s" % ", ".join("%s 0x%08X..0x%08X" % item for item in areas))

    if args.offline:
        log("--offline 模式：仅离线校验计划与内存布局，未连串口")
        return 0

    sess = fp.open_session(port=args.port)
    link = sess.link
    scratch_touched = False
    try:
        log("identify: %s" % (fp.identify(sess),))
        sess.assert_firmware()

        pointer_before = link.dq_bytes(POINTER, 16)
        log("指针槽原值 %s" % pointer_before.hex(" "))

        log("残留审计（只读）：")
        audit_scratch(link)

        if args.plan and not args.probe_state:
            log("--plan 模式：不写任何内存")
            return 0

        scratch_touched = True
        log("清零我们自己的暂存区：")
        clear_scratch(link)

        if args.probe_state:
            ok_probe, state_probe, _vals = probe_current_state(link)
            return 0 if (ok_probe and state_probe >= 0) else 3

        # ---- 装载模块镜像（只写 RAM）
        write_ram(link, TARGET, image)
        echo = read_ram(link, TARGET, len(image))
        if echo != image:
            raise RuntimeError("模块镜像回读不符")
        log("模块镜像已装载并回读一致")

        # ---- 自检：OP_PROBE（不碰 flash）
        # 模块的扇区白名单护栏在操作码分派之前执行，OP_PROBE 也必须带一个
        # 白名单内的扇区号；resume 待办清单为空时不能传 0（会被判非法扇区）。
        probe_sector = entries[0].address if entries else installflow.sector_list()[0]
        probe_raw = installflow.probe_request_bytes(probe_sector)
        result, witness, receipt = trigger_once(link, plan, probe_raw)
        log("自检 probe: verdict=%s native=0x%X" % (result.verdict, result.native_value or 0))
        log("   蹦床见证 %s" % words(witness))
        log("   模块回执 %s" % words(receipt))
        if len(receipt) < 8 or int.from_bytes(receipt[4:8], "little") != installflow.ST_OK:
            log("自检不过：模块没有正常回执，零 flash 写入退出")
            return 3

        if args.verify_state >= 0:
            ok, _values = verify_state(link, args.verify_state)
            log("状态 %d 整块复核 %s" % (args.verify_state, "通过" if ok else "失败"))
            return 0 if ok else 1

        # ---- 备份七条白名单扇区（只读 flash）
        os.makedirs(BACKUP_DIR, exist_ok=True)
        manifest_path = os.path.join(BACKUP_DIR, "manifest.json")
        manifest = {"sectors": []}
        if os.path.exists(manifest_path):
            with open(manifest_path, "r", encoding="utf-8") as handle:
                manifest = json.load(handle)
        known = {item["address"] for item in manifest.get("sectors", [])}
        for address in installflow.sector_list():
            path = os.path.join(BACKUP_DIR, "sector_%08X.bin" % address)
            if os.path.exists(path) and ("0x%08X" % address) in known:
                # 首次落盘的是原厂字节；install 写完之后再备份只会把改过的内容盖上去，
                # 回滚就无据可依了。
                log("备份 0x%08X 已存在，跳过（保留首次落盘的原厂字节）" % address)
                continue
            raw = installflow.read_request_bytes(address, PAGE, STAGE_BACK)
            _result, _witness, receipt = trigger_once(link, plan, raw)
            status = int.from_bytes(receipt[4:8], "little") if len(receipt) >= 8 else 0
            data = read_ram(link, STAGE_BACK, PAGE)
            with open(path, "wb") as handle:
                handle.write(data)
            manifest["sectors"].append({
                "address": "0x%08X" % address,
                "status": "0x%08X" % status,
                "sha256": hashlib.sha256(data).hexdigest(),
                "path": os.path.relpath(path, ROOT).replace("\\", "/"),
            })
            log("备份 0x%08X status=0x%08X sha256 %s"
                % (address, status, hashlib.sha256(data).hexdigest()[:16]))
        with open(manifest_path, "w", encoding="utf-8") as handle:
            json.dump(manifest, handle, ensure_ascii=False, indent=2)
        log("备份完成：%s" % BACKUP_DIR)

        if args.backup:
            return 0

        if args.chain == "install" and args.steps <= 0 and not args.resume:
            log("没有 --steps，不写 flash")
            return 0

        # ---- 写前起始状态护栏
        if not args.skip_start_check:
            ok_cur, cur_state, _cur_vals = probe_current_state(link)
            if not ok_cur:
                log("起始状态探测失败，零 Flash 写入退出")
                return 3
            if args.resume:
                # ---- 断点续传：按实测状态自动裁剪剩余步骤，无需人工改 --from-state
                if args.chain == "install":
                    if cur_state == installflow.MAX_STATE:
                        log("当前相机 Flash 已处于 State 8，无需重复刷写（零 Flash 写入安全退出）")
                        return 0
                    if not (0 <= cur_state < installflow.MAX_STATE):
                        log("当前 Flash 状态无法识别（%d），零 Flash 写入退出" % cur_state)
                        return 3
                    if cur_state != args.from_state:
                        log("断点续传：实测 State %d，自动从 State %d 继续，剩余 %d 步到 State 8"
                            % (cur_state, cur_state, installflow.MAX_STATE - cur_state))
                    args.from_state = cur_state
                    if args.steps <= 0:
                        args.steps = installflow.MAX_STATE
                else:
                    if cur_state == 0:
                        log("当前相机 Flash 已处于原厂 State 0，无需卸载（零 Flash 写入安全退出）")
                        return 0
                    if not (1 <= cur_state <= installflow.MAX_STATE):
                        log("当前 Flash 状态无法识别（%d），零 Flash 写入退出" % cur_state)
                        return 3
                    if cur_state != args.from_state:
                        log("断点续传：实测 State %d，自动从 State %d 继续，剩余 %d 步回到 State 0"
                            % (cur_state, cur_state, cur_state))
                    args.from_state = cur_state
                    entries = installflow.uninstall_plan(cur_state, stage_src=STAGE_SRC)
            elif args.chain == "install":
                if cur_state == installflow.MAX_STATE:
                    log("当前相机 Flash 已处于 State 8，无需重复刷写（零 Flash 写入安全退出）")
                    return 0
                if cur_state != args.from_state:
                    log("起始状态不符：当前实测为 State %d，但本次 install 从 State %d 起步（零 Flash 写入安全退出）"
                        % (cur_state, args.from_state))
                    return 3
            else:
                if cur_state == 0:
                    log("当前相机 Flash 已处于原厂 State 0，无需卸载（零 Flash 写入安全退出）")
                    return 0
                if cur_state != args.from_state:
                    hint = ("；可改传 --from-state %d" % cur_state) if 1 <= cur_state <= installflow.MAX_STATE else ""
                    log("起始状态不符：当前实测为 State %d，但本次 uninstall 参数为 --from-state %d%s（零 Flash 写入安全退出）"
                        % (cur_state, args.from_state, hint))
                    return 3

        # ---- 逐步写
        adapter = TriggerLink(link, plan)
        flow = installflow.InstallFlow(adapter, runner=inmcu.InMcuRunner(link),
                                       stage_src=STAGE_SRC, stage_back=STAGE_BACK,
                                       max_pages=1, log=log)
        if args.chain == "install":
            todo = [entry for entry in entries if entry.state_before >= args.from_state]
            todo = todo[:args.steps]
        else:
            todo = entries[:args.steps] if args.steps > 0 else entries
        if not todo:
            log("没有待执行步骤，安全退出")
            return 0
        summary = {"steps": []}
        failed = None
        for entry in todo:
            started = time.time()
            result = flow.run_step(entry, verify_blocks=False)
            ok = bool(getattr(result, "ok", not result.problems))
            log("%s %s（%.1fs）" % (entry.name, "成功" if ok else "失败",
                                    time.time() - started))
            for page in result.pages:
                log("   页 %d 0x%08X 写回执 %s 读回 %d 字节"
                    % (page.page.index, page.page.address,
                       {key: "0x%08X" % value for key, value in page.write_receipt.items()},
                       len(page.readback or b"")))
            for text in result.problems:
                log("   问题：" + text)
            summary["steps"].append({
                "name": entry.name,
                "ok": ok,
                "problems": list(result.problems),
            })
            if not ok:
                failed = entry
                break
            if args.verify:
                ok_state, values = verify_state(link, entry.state_after)
                log("   状态 %d 整块复核 %s"
                    % (entry.state_after, "通过" if ok_state else "失败"))
                summary["steps"][-1]["verify"] = {
                    "state": entry.state_after, "ok": ok_state, "fnv": values}
                if not ok_state:
                    failed = entry
                    break

        if failed is not None:
            info = installflow.recovery_path(entries, failed)
            log("失败于 %s；恢复路径：%s" % (failed.name, info))
            summary["recovery"] = info
        else:
            last = todo[-1]
            log("已写完 %d 步，状态应为 %d" % (len(todo), last.state_after))
            if args.verify:
                summary["verify"] = summary["steps"][-1].get("verify")

        pointer_after = link.dq_bytes(POINTER, 16)
        log("指针槽 %s（%s）" % (pointer_after.hex(" "),
                                "已还原" if pointer_after == pointer_before else "未还原！"))
        summary["pointer_restored"] = pointer_after == pointer_before
        out_path = args.out or os.path.join(
            ROOT, "build", "runs",
            "%s_%s" % (args.chain, time.strftime("%Y-%m-%d_%H%M%S")),
            "install_run.json",
        )
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as handle:
            json.dump(summary, handle, ensure_ascii=False, indent=2)
        log("运行日志已写入 %s" % out_path)
        return 0 if failed is None else 1
    finally:
        if scratch_touched:
            try:
                log("收尾清理暂存区：")
                clear_scratch(link)
            except Exception as exc:  # noqa: BLE001
                log("收尾清理暂存区失败: %s: %s" % (type(exc).__name__, exc))
        try:
            sess.close()
        except Exception:
            pass


if __name__ == "__main__":
    sys.exit(main())
