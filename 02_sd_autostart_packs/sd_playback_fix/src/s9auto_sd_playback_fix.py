# -*- coding: utf-8 -*-
"""ARM64 S9AUTO 自启补丁源码（单文件 S9C1，DC-S9 FW 0210 高速卡秒回放 + V60 开机直进 UHS-II）。

特点：
1. 纯单文件 `S9AUTO.BIN`（无需附带 `.DAT`，不申请持久堆，不触碰 `0x11E5B4000..0x11E5B6000`
   及 `0x11E5AAA00`，不写 Flash/EEPROM）；
2. CPU0 RTOS 经共享 Inner-Shareable DDR 别名（`0x100000000..0x10F800000` ↔
   PA `0x400000000..0x40F800000`）动态遍历 Linux 4.19.124 三级页表，定位 `sdd.ko` 与
   `/usr/pvc/bin/dfs`，硬编码拦截一切落在 Linux DDR 之外（含 EEPROM `0x10F810000..0x10F9163FF`）
   的写入地址；
3. 两遍预检：全部目标 qword 必须等于原厂指令或已补丁指令，否则零写入安全退出；
4. 写入后回读校验，并执行跨核 `dc cvau + dsb ish + ic ialluis + dsb ish + isb`；
5. 按真卡 OCR[29] 分类收尾：
   - UHS-I 卡（`OCR[29]==0`，如闪迪 180M）：若 `ch0+0x190` 残留误置 `bit14`，立即清零；
   - 真 UHS-II 卡（`OCR[29]==1`，如 V60/V90）：若仍处 `tier=1 (SDR50)` 且固件 IPC 入口
     `0x11C873F00` 指纹吻合，调用 `0x11C873F00(1)` + `0x11C873F00(0)` 在开机阶段预升档至
     UHS-II（`tier=2`，引用计数保持 `0`），连冷启动后第 1 次按回放也直接秒进。
"""
from __future__ import annotations

import json
import os
import sys
from typing import Dict, List, Tuple

SRC_DIR = os.path.dirname(os.path.abspath(__file__))
PACK_ROOT = os.path.dirname(SRC_DIR)
SPEC_DIR = os.path.join(PACK_ROOT, "spec")
PROJECT_ROOT = os.path.dirname(os.path.dirname(PACK_ROOT))
BASE_DIR = os.path.join(PROJECT_ROOT, "01_state8_base")

if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from kit.s9mod import card  # noqa: E402

NAME = "S9AUTO"
VERSION = "0210"
MAX_S9C1_BODY = 0x7E0

# ---- RTOS 固件地址（DC-S9 FW 0210） ----------------------------------------
CARD_INIT = 0x11CB2ABE0
TASK_DELAY_MS = 0x11C337B9C
DFS_UHS2_IPC = 0x11C873F00
DFS_UHS2_IPC_SIG0 = 0xD10883FF      # sub sp, sp, #0x220 @ 0x11C873F00
DFS_UHS2_IPC_SIG20 = 0x52800A00     # mov w0, #0x50      @ 0x11C873F20
POINTER = 0x11F60B908
LOADER_SUB = 0x11E5AA494

# ---- CPU0 <-> CPU3 Linux DDR 共享别名与内核常量 ----------------------------
DDR_PA_BASE = 0x400000000
CPU0_DDR_BASE = 0x100000000
LINUX_DDR_SIZE = 0x0F800000         # 严禁 >= 0x10F800000（隔离 EEPROM 0x10F810000..）
LINUX_LINEAR_BASE = 0xFFFFFFC000000000

LINUX_MAGIC_C0 = 0x103880038        # PA 0x403880038 -> "ARMd" (0x644D5241)
LINUX_MAGIC_U32 = 0x644D5241
SWAPPER_PG_DIR_PA = 0x404653000
MODULES_HEAD_VA = 0xFFFFFF8008CF1E80
MODULES_HEAD_C0 = 0x1044F1E80       # PA 0x4044F1E80
INIT_TASKS_C0 = 0x1044DF060         # PA 0x4044DF060
INIT_COMM_C0 = 0x1044DF340          # PA 0x4044DF060 + 0x2E0 -> "swapper/"
SWAPPER_COMM_U64 = 0x2F72657070617773

# ---- sdd.ko / dfs 站点常量 -------------------------------------------------
SDD_COMM_U32 = 0x00646473           # "sdd\0"
DFS_COMM_U32 = 0x00736664           # "dfs\0"
SDD_UHS2_CHECK_OFF = 0x1DDC
SDD_UHS2_CHECK_INSN = 0x32120000    # orr w0, w0, #0x4000
SDD_SPEC4_QOFF = 0x1DE0
SDD_SPEC4_STOCK_Q = 0x3212000036100042
SDD_SPEC4_PATCH_Q = 0xD503201F36100042
SDD_CH0_OFF = 0x323C8
SDD_CH0_MAGIC = 0x198

DFS_EXIT_VA = 0x412010
DFS_EXIT_STOCK_Q = 0x5280002035FFFE40
DFS_EXIT_PATCH_Q = 0x5280002017FFFFF2
DFS_TIER_REFCNT_VA = 0x4833F8

# ---- 96 B 诊断报告布局与状态码 ---------------------------------------------
REPORT_BYTES = 96
REPORT_MAGIC = 0x53395346           # "FS9S"
MAX_LINUX_RETRIES = 60

ST_OK = 0x53395301
ST_CARD = 0x533953E0
ST_BAD_PHASE = 0x533953E1
ST_LINUX_NOT_READY = 0x533953E2
ST_SDD_NOT_FOUND = 0x533953E3
ST_SDD_SIG_FAIL = 0x533953E4
ST_CH0_FAIL = 0x533953E5
ST_DFS_NOT_FOUND = 0x533953E6
ST_DFS_MAP_FAIL = 0x533953E7
ST_PRECHECK_FAIL = 0x533953E8
ST_VERIFY_FAIL = 0x533953E9

FLAG_SDD_WRITTEN = 0x01
FLAG_DFS_WRITTEN = 0x02
FLAG_SDD_ALREADY = 0x04
FLAG_DFS_ALREADY = 0x08
FLAG_CLEARED_BIT14 = 0x10
FLAG_UHS2_PREUP = 0x20


def load_spec(spec_dir: str = SPEC_DIR) -> dict:
    """加载 spec/sd_playback_fix.json 规格文件。"""
    path = os.path.join(spec_dir, "sd_playback_fix.json")
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


SOURCE = """
; ---- 入口：单一栈帧，所有出口统一回 __leave ------------------------------
; 寄存器分配（callee-saved，全程保留）：
;   x19 = ctx                w20 = phase / 临时 retry 计数
;   w21 = status             x22 = sdd_va
;   x23 = sdd_spec4_c0       x24 = dfs_pgd_pa
;   x25 = dfs_exit_c0        x26 = __report (96 B)
;   x27 = ch0_flags_c0       w28 = flags_mask
        sub     sp, sp, #0xa0
        stp     x29, x30, [sp, #0x40]
        stp     x28, x27, [sp, #0x50]
        stp     x26, x25, [sp, #0x60]
        stp     x24, x23, [sp, #0x70]
        stp     x22, x21, [sp, #0x80]
        stp     x20, x19, [sp, #0x90]
        mov     x29, sp
        mov     x19, x1
        mov     w20, w0
        mov     w28, wzr
        mov     x22, xzr
        mov     x23, xzr
        mov     x24, xzr
        mov     x25, xzr
        mov     x27, xzr
        adr     x26, #%(report_disp)#x

; ---- 清零并初始化 96 B 报告区 --------------------------------------------
        stp     xzr, xzr, [x26, #0x00]
        stp     xzr, xzr, [x26, #0x10]
        stp     xzr, xzr, [x26, #0x20]
        stp     xzr, xzr, [x26, #0x30]
        stp     xzr, xzr, [x26, #0x40]
        stp     xzr, xzr, [x26, #0x50]
        ldr     x11, #%(rep_magic)#x
        str     w11, [x26, #0x00]
        str     w20, [x26, #0x04]
        cbz     x19, __bad_phase
        str     w19, [x26, #0x08]

; ---- phase 闸门：仅在 fw21-loader phase==2 时执行 -------------------------
        cmp     w20, #2
        b.ne    __bad_phase

; ---- 外层重试循环（冷启动等待 Linux + sdd.ko + dfs 就绪，最多 60 次 × 50ms）
        mov     w20, wzr
__retry_loop:
        str     w20, [x26, #0x14]

; ---- 1. 检查 CPU3 Linux 4.19.124 魔数 "ARMd" 与 swapper/0 -----------------
        ldr     x9, #%(linux_magic_c0)#x
        ldr     w10, [x9]
        ldr     x11, #%(linux_magic_u32)#x
        cmp     w10, w11
        b.ne    __retry_wait_linux
        ldr     x9, #%(init_comm_c0)#x
        ldr     x10, [x9]
        ldr     x11, #%(swapper_comm_u64)#x
        cmp     x10, x11
        b.ne    __retry_wait_linux

; ---- 2. 遍历 Linux modules 链表定位 sdd.ko --------------------------------
        ldr     x9, #%(modules_head_c0)#x
        ldr     x19, [x9]                   ; x19 = mod_ptr (ctx 已存入报告)
        ldr     x14, #%(modules_head_va)#x
        mov     w15, #32
        mov     x22, xzr
__mod_loop:
        cbz     x19, __mod_done
        cmp     x19, x14
        b.eq    __mod_done
        cbz     w15, __mod_done
        sub     w15, w15, #1

        add     x1, x19, #0x10              ; mod->name
        bl      __walk_k
        cbz     x0, __mod_done
        ldr     w10, [x0]
        ldr     x11, #%(sdd_comm_u32)#x
        cmp     w10, w11
        b.ne    __mod_next

        add     x1, x19, #0x178             ; mod->core_layout.base
        bl      __walk_k
        cbz     x0, __mod_done
        ldr     x22, [x0]
        b       __mod_done

__mod_next:
        mov     x1, x19
        bl      __walk_k
        cbz     x0, __mod_done
        ldr     x19, [x0]
        b       __mod_loop

__mod_done:
        cbz     x22, __retry_wait_sdd
        str     x22, [x26, #0x18]

; ---- 3. 验证 sdd.ko 指纹 + ch0 魔数 0x198 ---------------------------------
        ldr     x1, #%(sdd_uhs2_check_off)#x
        add     x1, x22, x1
        bl      __walk_k
        cbz     x0, __sdd_sig_fail
        ldr     w10, [x0]
        ldr     x11, #%(sdd_uhs2_check_insn)#x
        cmp     w10, w11
        b.ne    __sdd_sig_fail

        ldr     x1, #%(sdd_spec4_qoff)#x
        add     x1, x22, x1
        bl      __walk_k
        cbz     x0, __sdd_sig_fail
        mov     x23, x0                     ; x23 = sdd_spec4_c0
        str     x23, [x26, #0x20]

        ldr     x1, #%(sdd_ch0_off)#x
        add     x27, x22, x1                ; x27 = ch0_va (复用至步骤 8)
        mov     x1, x27
        bl      __walk_k
        cbz     x0, __ch0_fail
        ldr     x10, [x0]
        cmp     x10, #%(sdd_ch0_magic)#x
        b.ne    __ch0_fail

; ---- 4. 遍历 init_task 链表定位 /usr/pvc/bin/dfs 及其 mm->pgd -------------
        ldr     x9, #%(init_tasks_c0)#x
        ldr     x19, [x9]                   ; cur = init_task.tasks.next (linear KVA)
        mov     w15, #200
        mov     x24, xzr
__task_loop:
        cbz     w15, __task_done
        sub     w15, w15, #1
        mov     x0, x19
        bl      __lin_to_c0
        cbz     x0, __task_done
        mov     x13, x0                     ; x13 = cur_c0
        ldr     w10, [x13, #0x2e0]          ; task->comm
        ldr     x11, #%(dfs_comm_u32)#x
        cmp     w10, w11
        b.ne    __task_next

        ldr     x0, [x13, #0x50]            ; task->mm
        bl      __lin_to_c0
        cbz     x0, __task_done
        ldr     x9, [x0, #0x40]             ; mm->pgd (linear KVA)
        ldr     x10, #%(linux_linear_base)#x
        cmp     x9, x10
        b.lo    __task_done
        sub     x9, x9, x10
        ldr     x11, #%(linux_ddr_size)#x
        cmp     x9, x11
        b.hs    __task_done
        ldr     x10, #%(ddr_pa_base)#x
        add     x24, x10, x9                ; x24 = dfs_pgd_pa
        b       __task_done

__task_next:
        ldr     x19, [x13]                  ; cur = cur->tasks.next
        b       __task_loop

__task_done:
        cbz     x24, __retry_wait_dfs
        str     x24, [x26, #0x28]

; ---- 5. 通过 dfs 页表解析 dfs 0x412010 物理页 -----------------------------
        mov     x0, x24
        ldr     x1, #%(dfs_exit_va)#x
        bl      __walk_pt
        cbz     x0, __retry_wait_dfs_map
        mov     x25, x0                     ; x25 = dfs_exit_c0
        str     x25, [x26, #0x30]

; ---- 6. 两遍预检：地址边界 + 对齐 + 精确原厂/已补丁指令校验 ----------------
        mov     x0, x23
        bl      __check_linux_qword
        cbz     x0, __precheck_fail_sdd
        mov     x0, x25
        bl      __check_linux_qword
        cbz     x0, __precheck_fail_dfs

        ldr     x10, [x23]
        ldr     x11, #%(sdd_spec4_stock_q)#x
        cmp     x10, x11
        b.eq    __sdd_ok
        ldr     x12, #%(sdd_spec4_patch_q)#x
        cmp     x10, x12
        b.ne    __precheck_fail_sdd_val
        orr     w28, w28, #%(flag_sdd_already)#x
__sdd_ok:
        ldr     x10, [x25]
        ldr     x11, #%(dfs_exit_stock_q)#x
        cmp     x10, x11
        b.eq    __dfs_ok
        ldr     x12, #%(dfs_exit_patch_q)#x
        cmp     x10, x12
        b.ne    __precheck_fail_dfs_val
        orr     w28, w28, #%(flag_dfs_already)#x
__dfs_ok:

; ---- 7. 落笔写入 + 回读校验 + 跨核 Cache 同步 -----------------------------
        tst     w28, #%(flag_sdd_already)#x
        b.ne    __skip_write_sdd
        ldr     x12, #%(sdd_spec4_patch_q)#x
        str     x12, [x23]
        ldr     x13, [x23]
        cmp     x13, x12
        b.ne    __verify_fail
        orr     w28, w28, #%(flag_sdd_written)#x
__skip_write_sdd:
        tst     w28, #%(flag_dfs_already)#x
        b.ne    __skip_write_dfs
        ldr     x12, #%(dfs_exit_patch_q)#x
        str     x12, [x25]
        ldr     x13, [x25]
        cmp     x13, x12
        b.ne    __verify_fail
        orr     w28, w28, #%(flag_dfs_written)#x
__skip_write_dfs:
        dc      cvau, x23
        dc      cvau, x25
        dsb     ish
        ic      ialluis
        dsb     ish
        isb

; ---- 8. 按真卡 OCR[29] 分类收尾（UHS-I 清误置 bit14；UHS-II 开机预升档）---
        add     x1, x27, #0x188             ; ch0 + 0x188 (OCR[31:24])
        bl      __walk_k
        cbz     x0, __post_card_done
        ldr     w14, [x0]
        and     w14, w14, #0xff             ; w14 = ocr_byte0 (bit5 = OCR[29] UHS-II)

        add     x1, x27, #0xfc              ; ch0 + 0xFC (current_mode)
        bl      __walk_k
        cbz     x0, __post_card_done
        ldr     w12, [x0]
        and     w12, w12, #0xff             ; w12 = current_mode

        add     x1, x27, #0x190             ; ch0 + 0x190 (card_flags)
        bl      __walk_k
        cbz     x0, __post_card_done
        mov     x27, x0                     ; x27 = flags_c0
        ldr     w15, [x27]
        str     w15, [x26, #0x38]           ; report.card_flags_before

        mov     x0, x24
        ldr     x1, #%(dfs_tier_refcnt_va)#x
        bl      __walk_pt
        mov     w13, wzr
        cbz     x0, __pack_card_info
        ldr     w13, [x0]
        and     w13, w13, #0xff             ; w13 = dfs_tier (1=SDR50, 2=UHS-II)
__pack_card_info:
        lsl     w10, w12, #8
        orr     w10, w10, w14
        lsl     w11, w13, #16
        orr     w10, w10, w11
        str     w10, [x26, #0x3c]           ; report.card_ocr_mode = (tier<<16)|(mode<<8)|ocr0

        ; Case A: UHS-I 卡 (OCR[29]==0) -> 清除误置 bit14 (0x4000)
        tst     w14, #0x20
        b.ne    __check_uhs2_preup
        tst     w15, #0x4000
        b.eq    __post_card_done
        bic     w15, w15, #0x4000
        str     w15, [x27]
        dc      cvac, x27
        dsb     ish
        orr     w28, w28, #%(flag_cleared_bit14)#x
        b       __post_card_done

        ; Case B: 真 UHS-II 卡 (OCR[29]==1) 且仍处 tier==1 -> 预检 IPC 入口并调用 0x50(1)+(0)
__check_uhs2_preup:
        cmp     w13, #1
        b.ne    __post_card_done
        ldr     x19, #%(dfs_uhs2_ipc)#x
        ldr     w10, [x19]
        ldr     x11, #%(dfs_uhs2_ipc_sig0)#x
        cmp     w10, w11
        b.ne    __post_card_done
        ldr     w10, [x19, #0x20]
        ldr     x11, #%(dfs_uhs2_ipc_sig20)#x
        cmp     w10, w11
        b.ne    __post_card_done
        mov     w0, #1
        blr     x19
        cbnz    w0, __post_card_done
        mov     w0, wzr
        blr     x19
        cbnz    w0, __post_card_done
        orr     w28, w28, #%(flag_uhs2_preup)#x

__post_card_done:
; ---- 9. 指针槽落回 LOADER_SUB（与 prores_alli 一致） ---------------------
        ldr     x9, #%(pointer)#x
        ldr     x10, #%(loader_sub)#x
        str     x10, [x9]
        dc      cvac, x9
        dsb     sy
        ldr     x21, #%(st_ok)#x
        b       __leave

; ---- 重试分支（仅 Linux/sdd/dfs 未就绪时延时 50ms 重试） -------------------
__retry_wait_linux:
        ldr     x21, #%(st_linux_not_ready)#x
        b       __do_retry
__retry_wait_sdd:
        ldr     x21, #%(st_sdd_not_found)#x
        b       __do_retry
__retry_wait_dfs:
        ldr     x21, #%(st_dfs_not_found)#x
        b       __do_retry
__retry_wait_dfs_map:
        ldr     x21, #%(st_dfs_map_fail)#x
__do_retry:
        add     w20, w20, #1
        cmp     w20, #%(max_retries)#x
        b.hs    __leave
        mov     w0, #50
        ldr     x9, #%(task_delay_ms)#x
        blr     x9
        b       __retry_loop

; ---- 失败出口（零字节写入） ------------------------------------------------
__bad_phase:
        ldr     x21, #%(st_bad_phase)#x
        b       __leave
__sdd_sig_fail:
        ldr     x21, #%(st_sdd_sig_fail)#x
        b       __leave
__ch0_fail:
        ldr     x21, #%(st_ch0_fail)#x
        b       __leave
__precheck_fail_sdd:
        mov     x10, x23
        b       __precheck_store
__precheck_fail_dfs:
        mov     x10, x25
        b       __precheck_store
__precheck_fail_sdd_val:
        ldr     x10, [x23]
        b       __precheck_store
__precheck_fail_dfs_val:
        ldr     x10, [x25]
__precheck_store:
        str     x10, [x26, #0x48]
        ldr     x21, #%(st_precheck_fail)#x
        b       __leave
__verify_fail:
        str     x13, [x26, #0x48]
        ldr     x21, #%(st_verify_fail)#x

; ---- 统一出口：写状态字与标志位并刷出 96 B 报告区 --------------------------
__leave:
        str     w21, [x26, #0x0c]
        str     w28, [x26, #0x10]
        dc      cvac, x26
        add     x9, x26, #0x20
        dc      cvac, x9
        add     x9, x26, #0x40
        dc      cvac, x9
        add     x9, x26, #0x58
        dc      cvac, x9
        dsb     sy
        mov     w0, w21
        ldp     x20, x19, [sp, #0x90]
        ldp     x22, x21, [sp, #0x80]
        ldp     x24, x23, [sp, #0x70]
        ldp     x26, x25, [sp, #0x60]
        ldp     x28, x27, [sp, #0x50]
        ldp     x29, x30, [sp, #0x40]
        add     sp, sp, #0xa0
        ret

; ---- 辅助子函数：PA -> CPU0 VA（越出 Linux DDR 返回 0，严守 EEPROM 禁区）--
; 输入 x0 = pa；输出 x0 = cpu0_va 或 0；破坏 x9, x10
__pa_to_c0:
        ldr     x9, #%(ddr_pa_base)#x
        cmp     x0, x9
        b.lo    __pa_oob
        sub     x0, x0, x9
        ldr     x10, #%(linux_ddr_size)#x
        cmp     x0, x10
        b.hs    __pa_oob
        ldr     x9, #%(cpu0_ddr_base)#x
        add     x0, x0, x9
        ret
__pa_oob:
        mov     x0, xzr
        ret

; ---- 辅助子函数：Linux linear KVA -> CPU0 VA（越界返回 0）-----------------
__lin_to_c0:
        ldr     x9, #%(linux_linear_base)#x
        cmp     x0, x9
        b.lo    __lin_oob
        sub     x0, x0, x9
        ldr     x10, #%(linux_ddr_size)#x
        cmp     x0, x10
        b.hs    __lin_oob
        ldr     x9, #%(cpu0_ddr_base)#x
        add     x0, x0, x9
        ret
__lin_oob:
        mov     x0, xzr
        ret

; ---- 辅助子函数：8 字节写入地址边界守卫（只放行 Linux DDR 且 8B 对齐）-----
__check_linux_qword:
        tst     x0, #7
        b.ne    __chk_fail
        ldr     x9, #%(cpu0_ddr_base)#x
        cmp     x0, x9
        b.lo    __chk_fail
        sub     x0, x0, x9
        ldr     x10, #%(linux_ddr_qword_limit)#x
        cmp     x0, x10
        b.hi    __chk_fail
        mov     x0, #1
        ret
__chk_fail:
        mov     x0, xzr
        ret

; ---- 辅助子函数：使用 swapper_pg_dir 遍历内核页表 --------------------------
__walk_k:
        ldr     x0, #%(swapper_pg_dir_pa)#x
; ---- 辅助子函数：ARM64 39-bit 三级页表遍历（4 KiB granule）----------------
; 输入 x0 = pgd_pa, x1 = va；输出 x0 = cpu0_va 或 0
; 破坏 x2..x12，保存 x30 到栈
__walk_pt:
        sub     sp, sp, #0x20
        stp     x29, x30, [sp]
        mov     x2, x0                      ; x2 = table pa
        mov     x3, x1                      ; x3 = target va
        mov     x4, #30                     ; shift = 30, 21, 12
        ldr     x7, #0x0000fffffffff000     ; OA 48-bit page mask
__pt_loop:
        lsr     x5, x3, x4
        and     x5, x5, #0x1ff
        lsl     x5, x5, #3
        add     x0, x2, x5
        bl      __pa_to_c0
        cbz     x0, __pt_fail
        ldr     x6, [x0]                    ; descriptor
        and     x8, x6, #3
        cmp     x4, #12
        b.eq    __pt_l3
        cmp     x8, #1                      ; block descriptor (1G / 2M)
        b.eq    __pt_block
        cmp     x8, #3                      ; table descriptor
        b.ne    __pt_fail
        and     x2, x6, x7
        sub     x4, x4, #9
        b       __pt_loop

__pt_block:
        mov     x9, #1
        lsl     x9, x9, x4
        sub     x9, x9, #1                  ; mask = (1 << shift) - 1
        and     x6, x6, x7
        bic     x6, x6, x9
        and     x10, x3, x9
        orr     x0, x6, x10
        bl      __pa_to_c0
        b       __pt_ret

__pt_l3:
        cmp     x8, #3                      ; L3 page descriptor
        b.ne    __pt_fail
        and     x6, x6, x7
        and     x10, x3, #0xfff
        orr     x0, x6, x10
        bl      __pa_to_c0
        b       __pt_ret

__pt_fail:
        mov     x0, xzr
__pt_ret:
        ldp     x29, x30, [sp]
        add     sp, sp, #0x20
        ret

%(align_pad)s
; ---- 模块内数据：96 字节报告区（运行时写，卡上是全零）-------------------
__report:
%(report_words)s
"""


def _words(blob: bytes, per_line: int = 2) -> str:
    if len(blob) % 4 != 0:
        raise ValueError("数据段长度必须是 4 的倍数，实际 %d" % len(blob))
    values = [int.from_bytes(blob[i:i + 4], "little")
              for i in range(0, len(blob), 4)]
    lines = []
    for start in range(0, len(values), per_line):
        chunk = values[start:start + per_line]
        lines.append("        .word   " + ", ".join("0x%08x" % item for item in chunk))
    return "\n".join(lines)


def _render(report_disp: int, align_pad: str = "") -> str:
    values = {
        "card_init": CARD_INIT,
        "task_delay_ms": TASK_DELAY_MS,
        "dfs_uhs2_ipc": DFS_UHS2_IPC,
        "dfs_uhs2_ipc_sig0": DFS_UHS2_IPC_SIG0,
        "dfs_uhs2_ipc_sig20": DFS_UHS2_IPC_SIG20,
        "pointer": POINTER,
        "loader_sub": LOADER_SUB,
        "ddr_pa_base": DDR_PA_BASE,
        "cpu0_ddr_base": CPU0_DDR_BASE,
        "linux_ddr_size": LINUX_DDR_SIZE,
        "linux_ddr_qword_limit": LINUX_DDR_SIZE - 8,
        "linux_linear_base": LINUX_LINEAR_BASE,
        "linux_magic_c0": LINUX_MAGIC_C0,
        "linux_magic_u32": LINUX_MAGIC_U32,
        "swapper_pg_dir_pa": SWAPPER_PG_DIR_PA,
        "modules_head_va": MODULES_HEAD_VA,
        "modules_head_c0": MODULES_HEAD_C0,
        "init_tasks_c0": INIT_TASKS_C0,
        "init_comm_c0": INIT_COMM_C0,
        "swapper_comm_u64": SWAPPER_COMM_U64,
        "sdd_comm_u32": SDD_COMM_U32,
        "dfs_comm_u32": DFS_COMM_U32,
        "sdd_uhs2_check_off": SDD_UHS2_CHECK_OFF,
        "sdd_uhs2_check_insn": SDD_UHS2_CHECK_INSN,
        "sdd_spec4_qoff": SDD_SPEC4_QOFF,
        "sdd_spec4_stock_q": SDD_SPEC4_STOCK_Q,
        "sdd_spec4_patch_q": SDD_SPEC4_PATCH_Q,
        "sdd_ch0_off": SDD_CH0_OFF,
        "sdd_ch0_magic": SDD_CH0_MAGIC,
        "dfs_exit_va": DFS_EXIT_VA,
        "dfs_exit_stock_q": DFS_EXIT_STOCK_Q,
        "dfs_exit_patch_q": DFS_EXIT_PATCH_Q,
        "dfs_tier_refcnt_va": DFS_TIER_REFCNT_VA,
        "rep_magic": REPORT_MAGIC,
        "max_retries": MAX_LINUX_RETRIES,
        "st_ok": ST_OK,
        "st_card": ST_CARD,
        "st_bad_phase": ST_BAD_PHASE,
        "st_linux_not_ready": ST_LINUX_NOT_READY,
        "st_sdd_not_found": ST_SDD_NOT_FOUND,
        "st_sdd_sig_fail": ST_SDD_SIG_FAIL,
        "st_ch0_fail": ST_CH0_FAIL,
        "st_dfs_not_found": ST_DFS_NOT_FOUND,
        "st_dfs_map_fail": ST_DFS_MAP_FAIL,
        "st_precheck_fail": ST_PRECHECK_FAIL,
        "st_verify_fail": ST_VERIFY_FAIL,
        "flag_sdd_written": FLAG_SDD_WRITTEN,
        "flag_dfs_written": FLAG_DFS_WRITTEN,
        "flag_sdd_already": FLAG_SDD_ALREADY,
        "flag_dfs_already": FLAG_DFS_ALREADY,
        "flag_cleared_bit14": FLAG_CLEARED_BIT14,
        "flag_uhs2_preup": FLAG_UHS2_PREUP,
        "report_disp": report_disp,
        "align_pad": align_pad,
        "report_words": _words(b"\x00" * REPORT_BYTES),
    }
    return SOURCE % values


def _report_offset(align_pad: str = "") -> int:
    body = card.assemble(_render(0, align_pad=align_pad))
    return len(body) - REPORT_BYTES


def _layout(align_pad: str = "") -> int:
    body = card.assemble(_render(0, align_pad=align_pad))
    report_off = len(body) - REPORT_BYTES
    for row in card.disassemble(body):
        if row["mnemonic"] == "adr":
            addr = int(row["address"], 16)
            if addr < report_off and row["op_str"].split(",", 1)[0].strip().lower() == "x26":
                return report_off - addr
    raise card.CardError("未量到 adr x26")


def report_offset() -> int:
    """96 字节报告区在代码体中的字节偏移（8 字节对齐）。"""
    probe_off = _report_offset("")
    align_pad = "        nop" if (probe_off % 8) else ""
    return _report_offset(align_pad)


def build_source() -> str:
    """生成完成两遍 adr 位移与 8 字节数据对齐的最终汇编源码。"""
    probe_off = _report_offset("")
    align_pad = "        nop" if (probe_off % 8) else ""
    report_disp = _layout(align_pad=align_pad)
    text = _render(report_disp, align_pad=align_pad)
    body = card.assemble(text)
    probe = card.assemble(_render(0, align_pad=align_pad))
    if len(body) != len(probe):
        raise card.CardError("adr 两遍汇编长度不一致: %d vs %d" % (len(body), len(probe)))
    rep_off = len(body) - REPORT_BYTES
    if rep_off % 8 != 0:
        raise card.CardError("报告区未 8 字节对齐: 0x%X" % rep_off)
    if len(body) > MAX_S9C1_BODY:
        raise card.CardError("S9AUTO 代码体超出 loader 0x%X 上限: %d" % (MAX_S9C1_BODY, len(body)))
    if len(body) % 4 != 0:
        raise card.CardError("S9AUTO 代码体未 4 字节对齐: %d" % len(body))
    if body[-REPORT_BYTES:] != b"\x00" * REPORT_BYTES:
        raise card.CardError("报告区未落在预期尾部偏移")
    return text


def build_body() -> bytes:
    """编译出 S9AUTO 代码体（不含 16 B S9C1 头）。"""
    return card.assemble(build_source())


def card_bytes() -> bytes:
    """构建完整 S9AUTO.BIN（16 B S9C1 头 + 代码体）。"""
    module = card.build(build_body(), kind="autorun")
    return card.pack(module)


def report_layout() -> List[Tuple[int, int, str]]:
    """96 字节报告区字段表。"""
    return [
        (0x00, 4, "magic"),
        (0x04, 4, "phase"),
        (0x08, 4, "ctx_low32"),
        (0x0C, 4, "status"),
        (0x10, 4, "flags"),
        (0x14, 4, "retries"),
        (0x18, 8, "sdd_va"),
        (0x20, 8, "sdd_spec4_c0"),
        (0x28, 8, "dfs_pgd_pa"),
        (0x30, 8, "dfs_exit_c0"),
        (0x38, 4, "card_flags_before"),
        (0x3C, 4, "card_ocr_mode"),
        (0x40, 8, "reserved_40"),
        (0x48, 8, "fail_val"),
        (0x50, 8, "reserved_50"),
        (0x58, 8, "reserved_58"),
    ]
