# -*- coding: utf-8 -*-
"""真机 flash 写探针：同内容回写 -> 落盘验证 -> 原样恢复。

背景：模块写路径已按原厂 install blob 的唯一一次 flash 写改好
（x0 = 源 / w1 = 目标 / w2 = 0x200，一次写完整页，另加两条护栏）。
这一步只回答三个问题，且净改动为零：
  1. 写 API 的调用约定对不对（返回 0，内容不变）；
  2. 写下去的数据是不是真的落到 flash（写特征图样再读回比对）；
  3. 能不能把原内容原样写回去（恢复后逐字节比对）。

目标扇区 0x03ABB200（白名单第 3 条，state0 下 7 条扇区里它与第 4..7 条
都是全 0xFF）。原始内容先存盘到 build/flashprobe_original.bin，任何一步
失败都能拿它重放恢复。全程不写别的扇区。
"""
import hashlib
import os
import struct
import sys
import time
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from kit.s9mod import moverflow, tramp  # noqa: E402
from kit.s9mod import session as session_mod  # noqa: E402

LOAD = 0x11F502240
TARGET = 0x11F502600          # 模块镜像 1096 B -> 0x11F502A48
BUF_A = 0x11F502A80           # 512 B -> 0x11F502C80
BUF_B = 0x11F502C80           # 512 B -> 0x11F502E80
HOLE_LO = 0x11F502240
HOLE_HI = 0x11F503000

TRAMP_WITNESS = 0x11E5AA840
MODULE_RECEIPT = 0x11E5AA800
MODULE_CTX = 0x11E5AAA00
MODULE_PHASE = 9
POINTER = 0x11F60B908

SECTOR = 0x03ABB200
BLOCK = 2
BLOCK_OFFSET = SECTOR - 0x03AA0000     # 0x1B200

MAGIC = 0x564F4D53
ST_OK = 0x53396D00
ST_MAGIC = 0x53396D03
ST_TAG = 0x53396D04
ST_LEN = 0x53396D05
ST_FNV = 0x53396D06

MODULE_MAGIC = 0x31433953
MODULE_TAG = 0x210
LEN_MAX_M1 = 0x7DE

OP_WRITE = 1
OP_BLOCK_READ = 4
MODULE_ST_OK = 0x53394E50
IMAGE = os.path.join(ROOT, "build", "card", "S9PERS.BIN")
BACKUP = os.path.join(ROOT, "build", "flashprobe_original.bin")


def qwords_of(raw):
    raw = raw + b"\x00" * ((8 - len(raw) % 8) % 8)
    return [int.from_bytes(raw[i:i + 8], "little") for i in range(0, len(raw), 8)]


def const_lines(reg, value):
    out = ["        movz    %s, #0x%X" % (reg, value & 0xFFFF)]
    for index in range(1, 4):
        chunk = (value >> (16 * index)) & 0xFFFF
        if chunk:
            out.append("        movk    %s, #0x%X, lsl #%d" % (reg, chunk, 16 * index))
    return out


def status(reg, value):
    return ["        movz    %s, #0x%X" % (reg, value & 0xFFFF),
            "        movk    %s, #0x%X, lsl #16" % (reg, (value >> 16) & 0xFFFF)]


def source():
    """直连交接蹦床：主机把模块镜像写进 RAM，这里只做四校验 + 刷缓存 + 交接。"""
    frame = 0xC0
    lines = [
        "        sub     sp, sp, #0x%X" % frame,
        "        str     x29, [sp, #0x00]",
        "        str     x30, [sp, #0x08]",
        "        str     x19, [sp, #0x10]",
        "        str     x20, [sp, #0x18]",
        "        str     x21, [sp, #0x20]",
        "        str     x22, [sp, #0x28]",
        "        str     x23, [sp, #0x30]",
        "        str     x24, [sp, #0x38]",
        "        str     x25, [sp, #0x40]",
        "        str     x26, [sp, #0x48]",
        "        str     x27, [sp, #0x50]",
        "        str     x28, [sp, #0x58]",
        "        mov     x29, sp",
        "        ldr     x19, #0x%X" % TRAMP_WITNESS,
    ]
    lines += status("w9", MAGIC)
    lines += [
        "        str     w9, [x19]",
        "        movz    w9, #1",
        "        str     w9, [x19, #0x04]",
        "        str     wzr, [x19, #0x08]",
        "        str     wzr, [x19, #0x0c]",
        "        str     wzr, [x19, #0x10]",
        "        str     wzr, [x19, #0x14]",
        "        str     wzr, [x19, #0x18]",
        "        ldr     x20, #0x%X" % TARGET,
        "        ldr     w23, [x20]",
    ]
    lines += status("w9", MODULE_MAGIC)
    lines += [
        "        cmp     w23, w9",
        "        b.ne    __magic_fail",
        "        ldr     w9, [x20, #0x0c]",
        "        movz    w10, #0x%X" % MODULE_TAG,
        "        cmp     w9, w10",
        "        b.ne    __tag_fail",
        "        ldr     w26, [x20, #0x04]",
        "        sub     w9, w26, #1",
        "        movz    w10, #0x%X" % LEN_MAX_M1,
        "        cmp     w9, w10",
        "        b.hi    __len_fail",
        "        and     w9, w26, #3",
        "        cbnz    w9, __len_fail",
        "        add     x23, x20, #0x10",
        "        mov     w24, w26",
        "        movz    x25, #0x9DC5",
        "        movk    x25, #0x811C, lsl #16",
        "        movz    x26, #0x0193",
        "        movk    x26, #0x0100, lsl #16",
        "        movz    x27, #0xFFFF",
        "        movk    x27, #0xFFFF, lsl #16",
        "__fnv_loop:",
        "        ldrb    w10, [x23], #1",
        "        eor     x25, x25, x10",
        "        mul     x25, x25, x26",
        "        and     x25, x25, x27",
        "        sub     w24, w24, #1",
        "        cbnz    w24, __fnv_loop",
        "        ldr     w9, [x20, #0x08]",
        "        cmp     w9, w25",
        "        b.ne    __fnv_fail",
        "        movz    w9, #2",
        "        str     w9, [x19, #0x04]",
        "        add     x9, x20, #0x10",
        "        ldr     w26, [x20, #0x04]",
        "        add     x10, x9, x26",
        "        and     x9, x9, #~0x1f",
        "__flush:",
        "        dc      cvac, x9",
        "        ic      ivau, x9",
        "        add     x9, x9, #0x20",
        "        cmp     x9, x10",
        "        b.lo    __flush",
        "        dsb     ish",
        "        isb",
        "        movz    w9, #3",
        "        str     w9, [x19, #0x04]",
    ]
    lines += status("w9", ST_OK)
    lines += [
        "        str     w9, [x19, #0x08]",
        "        ldr     x1, #0x%X" % MODULE_CTX,
        "        movz    w0, #%d" % MODULE_PHASE,
        "        add     x28, x20, #0x10",
        "        blr     x28",
        "        ldr     x19, #0x%X" % TRAMP_WITNESS,
        "        str     w0, [x19, #0x18]",
    ]
    lines += status("w0", ST_OK)
    lines += ["        b       __leave"]
    for label, value in (("__magic_fail", ST_MAGIC), ("__tag_fail", ST_TAG),
                         ("__len_fail", ST_LEN), ("__fnv_fail", ST_FNV)):
        lines.append("%s:" % label)
        lines += status("w0", value)
        lines.append("        b       __fail")
    lines += [
        "__fail:",
        "        str     w0, [x19, #0x08]",
        "__leave:",
        "        dc      cvac, x19",
        "        dsb     sy",
        "        ldr     x19, [sp, #0x10]",
        "        ldr     x20, [sp, #0x18]",
        "        ldr     x21, [sp, #0x20]",
        "        ldr     x22, [sp, #0x28]",
        "        ldr     x23, [sp, #0x30]",
        "        ldr     x24, [sp, #0x38]",
        "        ldr     x25, [sp, #0x40]",
        "        ldr     x26, [sp, #0x48]",
        "        ldr     x27, [sp, #0x50]",
        "        ldr     x28, [sp, #0x58]",
        "        ldr     x29, [sp, #0x00]",
        "        ldr     x30, [sp, #0x08]",
        "        add     sp, sp, #0x%X" % frame,
        "        ret",
    ]
    return "\n".join(lines) + "\n"


def probe_module():
    proxy = types.ModuleType("flashprobe")
    proxy.NAME = "S9FLPR"
    proxy.MOVER_LOAD = LOAD
    proxy.WITNESS = TRAMP_WITNESS
    proxy.MAGIC = MAGIC
    proxy.STAGE_HANDOFF = 3
    proxy.build_source = lambda extra="", **kwargs: source()
    return proxy


def words(blob):
    return " ".join("0x%08X" % int.from_bytes(blob[i:i + 4], "little")
                    for i in range(0, len(blob) - len(blob) % 4, 4))


def open_session(port="COM3"):
    for attempt in range(15):
        try:
            return session_mod.open_session(source="serial", port=port,
                                            record=False, log_title="flashprobe")
        except Exception as exc:
            print("   等待设备 (%d/15): %s" % (attempt + 1, exc))
            time.sleep(5)
    raise RuntimeError("设备没回来")


def identify(sess):
    for attempt in range(4):
        try:
            return sess.identify()
        except Exception as exc:
            print("   identify 重试:", exc)
            time.sleep(2)
    raise RuntimeError("identify 失败")


def nonzero_ranges(blob, base):
    out = []
    start = None
    for index, byte in enumerate(blob):
        if byte and start is None:
            start = index
        elif not byte and start is not None:
            out.append((base + start, base + index))
            start = None
    if start is not None:
        out.append((base + start, base + len(blob)))
    return out


def read_request(dest):
    return struct.pack("<IIIIQ", OP_BLOCK_READ, BLOCK, 0x200, BLOCK_OFFSET, dest)


def write_request(src):
    return struct.pack("<IIIIQ", OP_WRITE, SECTOR, 0x200, 0, src)


def run_step(link, plan, title, request):
    link.eq_bytes(TRAMP_WITNESS, b"\x00" * 32)
    link.eq_bytes(MODULE_RECEIPT, b"\x00" * 16)
    link.eq_bytes(MODULE_CTX, request)
    echo = link.dq_bytes(MODULE_CTX, 24)
    if echo[:len(request)] != request:
        raise RuntimeError("请求块回读不符: %s" % echo.hex(" "))
    result = tramp.run(link, plan)
    witness = link.dq_bytes(TRAMP_WITNESS, 32)
    receipt = link.dq_bytes(MODULE_RECEIPT, 16)
    print("   [%s] verdict=%s native=0x%X" % (title, result.verdict,
                                              result.native_value or 0))
    print("   [%s] 蹦床见证 %s" % (title, words(witness)))
    print("   [%s] 模块回执 %s" % (title, words(receipt)))
    return witness, receipt


def ok(receipt):
    return len(receipt) >= 8 and int.from_bytes(receipt[4:8], "little") == MODULE_ST_OK


def main():
    image = open(IMAGE, "rb").read()
    print("   模块镜像 %d 字节 sha256 %s" % (len(image), hashlib.sha256(image).hexdigest()[:16]))
    print("   目标扇区 0x%08X（块 %d 偏移 0x%X）" % (SECTOR, BLOCK, BLOCK_OFFSET))

    sess = open_session()
    link = sess.link
    plan = moverflow.mover_plan(probe_module(), LOAD)
    print("   蹦床 %d 字节 sha256 %s" % (plan.length, plan.sha256[:16]))
    try:
        print("   identify:", identify(sess))
        hole = link.dq_bytes(HOLE_LO, HOLE_HI - HOLE_LO)
        dirty = nonzero_ranges(hole, HOLE_LO)
        print("   空地 %08X..%08X 非零区间数: %d" % (HOLE_LO, HOLE_HI, len(dirty)))
        if dirty:
            print("   先清零再复验")
            link.eq_bytes(HOLE_LO, b"\x00" * (HOLE_HI - HOLE_LO))
            hole = link.dq_bytes(HOLE_LO, HOLE_HI - HOLE_LO)
            if any(hole):
                print("   !! 清零后仍有非零字节，拒绝写入:", nonzero_ranges(hole, HOLE_LO)[:8])
                return 1
            print("   清零复验通过：空地全零")
        else:
            print("   空地全零")

        print("   写模块镜像到 0x%08X" % TARGET)
        link.eq_bytes(TARGET, image)
        back = link.dq_bytes(TARGET, len(image))
        if back != image:
            print("   !! 模块镜像回读不符，拒绝继续")
            return 1
        print("   模块镜像回读一致")

        # ---- 步骤 1：读原扇区，存盘 ----
        _, receipt = run_step(link, plan, "读原扇区", read_request(BUF_A))
        if not ok(receipt):
            print("   !! 读原扇区失败，停止")
            return 1
        original = link.dq_bytes(BUF_A, 512)
        open(BACKUP, "wb").write(original)
        print("   原扇区内容 %s" % original[:32].hex(" "))
        print("   原扇区非 0xFF 字节数 %d / 512，已存 %s"
              % (sum(1 for b in original if b != 0xFF), BACKUP))

        # ---- 步骤 2：同内容回写 ----
        _, receipt = run_step(link, plan, "同内容回写", write_request(BUF_A))
        if not ok(receipt):
            print("   !! 同内容回写失败，停止（flash 未按预期改动）")
            return 1
        _, receipt = run_step(link, plan, "回写后读回", read_request(BUF_B))
        after = link.dq_bytes(BUF_B, 512)
        print("   同内容回写后一致: %s" % (after == original))
        if after != original:
            print("   !! 回写后内容变了，停止。差异前 32B: %s" % after[:32].hex(" "))
            return 1

        # ---- 步骤 3：写特征图样，验证真的落盘 ----
        pattern = bytes((index * 7 + 3) & 0xFF for index in range(512))
        link.eq_bytes(BUF_A, pattern)
        _, receipt = run_step(link, plan, "写特征图样", write_request(BUF_A))
        if not ok(receipt):
            print("   !! 写特征图样失败，停止。原始内容在 %s" % BACKUP)
            return 1
        _, receipt = run_step(link, plan, "图样读回", read_request(BUF_B))
        landed = link.dq_bytes(BUF_B, 512)
        print("   特征图样落盘一致: %s" % (landed == pattern))
        if landed != pattern:
            print("   !! 图样没落对，停止。读回前 32B: %s" % landed[:32].hex(" "))
            return 1

        # ---- 步骤 4：原样恢复 ----
        link.eq_bytes(BUF_A, original)
        _, receipt = run_step(link, plan, "恢复原内容", write_request(BUF_A))
        if not ok(receipt):
            print("   !! 恢复失败！原始内容在 %s" % BACKUP)
            return 1
        _, receipt = run_step(link, plan, "恢复后读回", read_request(BUF_B))
        restored = link.dq_bytes(BUF_B, 512)
        print("   恢复一致: %s" % (restored == original))
        if restored != original:
            print("   !! 恢复后内容不符！原始内容在 %s" % BACKUP)
            return 1
        print("   指针槽: %s" % link.dq_bytes(POINTER, 16).hex(" "))
        print("   === 写 API 三问全部通过，净改动为零 ===")
        return 0
    except Exception as exc:
        print("   !! 异常:", type(exc).__name__, str(exc)[:300])
        print("   原始扇区内容备份: %s" % BACKUP)
        return 1
    finally:
        try:
            sess.close()
        except Exception:
            pass


if __name__ == "__main__":
    sys.exit(main())
