# Release Notes — `B_RC37_EN` (English UI) & `B_RC37` (Chinese UI)

[English](#english) · [中文](#中文)

![Latent Venus B_RC37 Promo](previews/promo_rc37_en_16x9.png)

---

## English

**Target**: Panasonic LUMIX DC-S9 (FW 0210) with State 8 persistent base.  
**Nature**: 100% RAM-only SD-card package (**zero Flash / eMMC / EEPROM writes**; `0x10F810000..0x10F9163FF` untouched). Remove the SD files and pull the battery for 30 s to return completely to stock.

### What Changed (`RC31 → RC37`)

| Release | Summary |
| --- | --- |
| **`B_RC31` / `B_RC31_EN`** | Fixed ARRI LogC3 turn-OFF in the OSD (`__ps_desc_match_at` allows runtime `byte +2 ∈ {1,2,4}` on 16B-aligned Photo Style descriptors). |
| **`RC31r`** | **Wake stability & hook self-heal**: marks stale warm-reset BL hook (`hook_on=2`) for worker self-heal rewrite (falling back to direct key-packet read until confirmed valid), stops swallowing `BACK`/`Q` while the OSD is open (prevents double-tap false triggers), arms `WAKE_ARMED=1` immediately when no keys are pending drain, adds a 2-tick display commit guard, records `M3_PLANE_LAST` diagnostics, and handles 4-state dirty/half-applied profiles by restoring stock before replay (`__m3_resume_saved`) or prechecked forced reapply (`__m3_toggle_standalone`). |
| **`B_RC33`** | Added **3 experimental 6:5 full-height video modes** (`S21 4.6K 1x1 30p`, `S22 2.3K 2x2 100p PAL`, `S23 1.5K 3x3 120p`; `15 → 18` profiles) and integrated **PR #5 `gyro_ibis_logger` v1.7** coexistence (`SCRATCH_MODE` relocated `0x11E5B6000 → 0x11E5B3000`; gyro owns `0x11E5B6000..0x11E676000` untouched; `4KOG60`/`6K65` downgraded to `CHECK\|0x100`). |
| **`B_RC34`** | Added a **dedicated 5th `GYRO` tab** under `QUALITY` (`VIDEO / QUALITY / GYRO / SETUP / SYSTEM`) with read-back-verified writes to `A:\S9GYRO.CFG`. |
| **`B_RC35`** | UX redesign: added `MODE=OFF` early clean exit (0 hooks, 0 code loaded), `BOOT SWITCH` ON/OFF toggle preserving selected mode, live `CLIPS REC` / `LOGS WRITTEN` counters, and pruned dead RC5 flash rendering code. |
| **`B_RC36`** | Anti-mismatch compatibility labels: verified against PR #5 source that **0/13 custom video modes support native `.JSONL`** (only stock `6K 3:2 29.97/23.98p` and `4K UHD 23.98p` do). Header & row tags now explicitly mark `VIDEO (GCSV/IBIS OFF)` / `[GCSV]` / `[GCSV ONLY]` vs `GYRO (JSONL / GCSV)`. |
| **`B_RC37` / `B_RC37_EN`** | **Bug 1 fix**: smart `0x11C973550` hook snapshots read-only `*(u16*)0x10F81FBAC` (`M3_CARRIER_EE_ORIG`); when the native Panasonic Rec Quality menu changes frame rate, the hook disarms `M3_CARRIER_TARGET` and falls through to stock instead of snapping back, while remaining pinned across transient `C+0x5928` writes on `S21` / playback exit. **Bug 2 fix**: **gyro defaults to `MODE=OFF`** for stability (single-pass CFG parser; missing, short `< 9 B`, unreadable, unrecognized, or `MODE=OFF` skips `CARD_INIT`, logger load, and scheduler hook). **Pure-ASCII `B_RC37_EN` English UI pack** shipped with zero non-ASCII bytes. |

> Note: `B_RC32` was an internal repack matching `B_RC31` code/UI and is omitted as a functional change.

### Package Contents & SHA-256 (6 Files)

Extract **one** language archive and copy all **6 files** to the SD card root:

| File | Size | SHA-256 | Notes |
| --- | ---: | --- | --- |
| `S9_0210_B_RC37_EN.zip` | `47,271 B` | `0bd628f67b83f93e95da257a7451a352effe1155279ec5d49f80b110903e39e1` | English UI (pure ASCII, 6 files) |
| `S9CORE.BIN` (EN) | `53,204 B` | `8b954220b1c11c8210e2d4628e2cb7e278df3ecfe9c506a3d93997f70d5dc854` | `44 B` soft / `12,332 B` hard free |
| `S9_0210_B_RC37.zip` | `47,066 B` | `a1ea2aca74a8feedafdc21d944ac9cbaa650b8264b51367a5361c0036eeee7d0` | Chinese UI (6 files) |
| `S9CORE.BIN` (CN) | `53,156 B` | `2f179a560f3bbd64f8b4a9d113703e06b680f3fcded81672d132501825236fb5` | `92 B` soft / `12,380 B` hard free |
| `S9MOD.PKG` (shared) | `56,800 B` | `830fce0893ece47ca7fce20b7a3fba3d75d84e412578a11744cd1160b2e829c4` | 18 profiles (13 video + 5 unlock) |
| `S9AUTO.BIN` (shared) | `1,148 B` | `068fcbf9a0cb7a88432dd85a84e4b335dfb81cfaad7e17f681306fb9487c1536` | Stage-1 loader |
| `S9MOD.CFG` (shared) | `28 B` | `9324b33216dd675de81bf7fef6aa4f8363ae1bb068f60dcb8be8791aba75bce5` | Default OSD config |
| `S9GYRO.DAT` (shared) | `33,280 B` | `88c685ce8fb43d7a4313fbf2094ee15f6c5aa2b532b662599ddf9eb479e07028` | PR #5 v1.7 byte-exact |
| `S9GYRO.CFG` (shared) | `10 B` | `4ce3983593df2e66ab3fd282dfb4988415abe12969bf9ea46645c4a468b4753a` | Default `MODE=OFF\r\n` |

### Verification Status

| Tier | Status | Summary |
| --- | --- | --- |
| `OFFLINE_UNIT_UNICORN` | **PASS** (EN & CN) | `test_rc33_65.py` 8/8, `test_rc35_gyro_ux.py` 4/4, `test_rc37_fixes.py` 4/4, `test_regsafe.py` 84/84, `test_rc3_unit.py` PASS, pure-ASCII EN pool guard PASS, 0 EEPROM writes |
| `HESPERUS_EMU_PASS` | **PASS** (EN & CN, 2 emulator-only snapshot shims: `0x11E5AA45C`, `0x11CB2ABE0`) | Fresh boot confirms `scheduler@0x11CAABE30` stock `0xb0000014a9bb53f3`, `sup@0x11E5BF000` all zero, `GYRO` tab shows `DISABLED / OFF / -- / --`; `MOV` switches cleanly `S21=0x0138` / `S22=0x00FB` / `S23=0x0177`; `Restore All` returns `0x00B9` and stock `0x11C973550=0xa9bd53f3` with 0 net residual diffs |
| Independent review | **Pending** | Results have not yet been independently reproduced |
| `PENDING_CAPTURE` (real camera) | **Pending** | On-camera verification needed for 6:5 modes (`S21`–`S23`), native downward fps switch, and default-OFF gyro boot |

### Known Edge Case
- If you switch down in the native Panasonic menu to the **exact same quality ID** that `0x10F81FBAC` already held before entering the custom mode (e.g., stock `4K 29.97p` → `S6 59.94p` → native `4K 29.97p`), the read-only mirror value is unchanged so the hook stays armed; every other target fps disarms immediately.

### Contributors & Acknowledgements
- **`@yshui1`** — [`PR #5`](https://github.com/wlxz-v/latent-venus/pull/5) (merged at `c4a8bfa`; upstream [`lumix-s9-mod`](https://github.com/wlxz-v/lumix-s9-mod) `feat/gyro-ibis-logger` @ `c0e9943`, MIT): authored `gyro_ibis_logger` v1.7 (`S9GYRO.DAT` bundled byte-exact in `B_RC33–B_RC37` / `B_RC37_EN` with RAM isolation and default `MODE=OFF`).
- **`@blink1xxxx1`** — [`lumix-s9-mod` PR #4](https://github.com/wlxz-v/lumix-s9-mod/pull/4) (head `eed6470`, `still_master_leica_v2_1.json`): authored **true 14-bit RAW photo readout** (`S14_raw14bit_photo`, 4 qwords, camera-verified `PASS_SENSOR_PATH_14BIT`); bundled in `S9MOD.PKG` as `S18` (`0x0112`, `QUALITY → RAW14bit`).
- **`hesperus-emulator`** — [`hesperus-project/hesperus-emulator`](https://github.com/hesperus-project/hesperus-emulator) (`GPL-3.0-or-later`, version `v0.8.1`): Rust hardware-level 4-core LUMIX DC-S9 emulator used to verify `B_RC33–B_RC37` / `B_RC37_EN` cold-boot, 5-tab UI rendering, `S21`–`S23` & `Restore All`, and gyro default-OFF; caught the `S21` transient `C+0x5928` false-disarm bug during `B_RC37` QA. Referenced externally only (no source or binaries bundled).
- **`@wlxz-v`** — project maintainer: 6:5 modes (`S21`–`S23`), dedicated `GYRO` tab & UX redesign, `RC31r` wake self-heal, `RC37` downward-fps fix, default-OFF guard, and pure-ASCII `B_RC37_EN`.

![B_RC37_EN English UI Hesperus Verification](previews/RC37_EN_verify.png)
![B_RC37 Chinese UI Hesperus Verification](previews/RC37_verify.png)

---

## 中文

**适用机型**：Panasonic LUMIX DC-S9（FW 0210，已刷入 State 8 持久化底座）。  
**安全性质**：纯 RAM 运行期 SD 卡包（**零 Flash / eMMC / EEPROM 写入**，`0x10F810000..0x10F9163FF` 零触碰）；删除卡根 6 个文件并断电拔电池 30 秒即完全恢复原厂。

### `RC31 → RC37` 核心更新

- **`B_RC31` / `B_RC31_EN`**：修复 ARRI LogC3 开启后无法在 OSD 关闭（`__ps_desc_match_at` 放行运行时描述符 `byte +2 ∈ {1,2,4}`）。
- **`RC31r`**：**唤醒稳定性与钩子自愈修复**——暖复位旧池 BL 失效或站点被重写时标记 `hook_on=2` 由 worker 自动重装（未确认有效前改直接读原厂按键包防读陈旧锁存）；菜单打开态不再将 `BACK`/`Q` 当唤醒键消化（防双击误判）；无待排空按键时直接置 `WAKE_ARMED=1`、开窗提交后留 2 tick 空窗并记录 `M3_PLANE_LAST`；补齐四态脏态恢复（`__m3_resume_saved` 先还原回 stock 再重放，`__m3_toggle_standalone` 预检通过后强制整档重放）。
- **`B_RC33`**：新增 **3 档实验性 6:5 满高视频模式**（`S21 4.6K 1x1 30p`、`S22 2.3K 2x2 100p PAL`、`S23 1.5K 3x3 120p`，总档位 `15 → 18`），并集成 **PR #5 `gyro_ibis_logger` v1.7** 共存（`SCRATCH_MODE` 迁移至 `0x11E5B3000..0x11E5B4000`，与陀螺仪内存区零重叠，`4KOG60`/`6K65` 安全降级）。
- **`B_RC34`**：在「画质解锁」下方新增**独立第 5 栏「陀螺仪」**（`视频模式 / 画质解锁 / 陀螺仪 / 扩展设置 / 系统管理`），支持卡内 `S9GYRO.CFG` 写入与回读校验。
- **`B_RC35`**：交互优化：新增 `MODE=OFF` 早期干净退出（0 钩子、0 内存占用）、`开机开关` 独立切换并保留所选模式、实时 `已录数` / `已写数` 计数，并清理废弃 RC5 闪光灯死代码。
- **`B_RC36`**：防错位兼容标注：核对 PR #5 源码确认 **13 档自定义视频模式均不支持原生 `.JSONL`**（仅原厂 `6K 3:2 29.97/23.98p` 与 `4K UHD 23.98p` 支持）；双栏页眉与说明显式区分 `[GCSV]`/`[仅GCSV]` 与原厂 `JSONL`。
- **`B_RC37` / `B_RC37_EN`**：
  - **Bug 1 修复**：`0x11C973550` 钩子增加只读快照 `M3_CARRIER_EE_ORIG`（`0x10F81FBAC`），检测到原厂菜单切换帧率时自动撤防并透传原厂函数跟随新帧率；同时避免 `S21` / 回放退出时因 `C+0x5928` 瞬态写回而误撤防。
  - **Bug 2 修复**：为稳定性，陀螺仪**默认 `MODE=OFF` 关闭**（单次读入解析 `S9GYRO.CFG`；缺失、过短、不可读、未知或 `MODE=OFF` 均跳过 `CARD_INIT`、`S9GYRO.DAT` 加载与 `scheduler` 钩子）。
  - **发布纯英文包 `B_RC37_EN`**：全 UI 纯 ASCII（零汉字字节泄漏），通过全部 Unicorn 与 Hesperus v0.8.1 验证。

### 已知边界与待测项
- 若在原厂菜单降帧后的目标档位恰与**进入自定义模式前**的原厂 `0x10F81FBAC` 数值相同，本次单钩子方案不会触发撤防；其他任意不同档位均可立即降档。
- **`OFFLINE_UNIT_UNICORN` 与 `HESPERUS_EMU_PASS`（含 2 个模拟器专用快照 shim：`0x11E5AA45C`、`0x11CB2ABE0`）全部通过**；结论尚未经独立复核方亲自复现；**真机实拍（`S21`–`S23`、原厂向下切帧率、默认关闭开机）待验收（`PENDING_CAPTURE`）**。

### 贡献者与致谢
- **`@yshui1`** — [`PR #5`](https://github.com/wlxz-v/latent-venus/pull/5)（合入 `c4a8bfa`；上游 [`lumix-s9-mod`](https://github.com/wlxz-v/lumix-s9-mod) `feat/gyro-ibis-logger` @ `c0e9943`，MIT）：贡献 `gyro_ibis_logger` v1.7（`B_RC33–B_RC37` / `B_RC37_EN` 逐字节集成 `S9GYRO.DAT`，并做内存隔离与默认 `MODE=OFF`）。
- **`@blink1xxxx1`** — [`lumix-s9-mod` PR #4](https://github.com/wlxz-v/lumix-s9-mod/pull/4)（head `eed6470`，`still_master_leica_v2_1.json`）：贡献**真 14-bit RAW 静态读出**（`S14_raw14bit_photo`，4 qwords，真机 `PASS_SENSOR_PATH_14BIT`）；并入 `S9MOD.PKG` 作为 `S18`（`0x0112`，`画质解锁 → RAW14bit`）。
- **`hesperus-emulator`** — [`hesperus-project/hesperus-emulator`](https://github.com/hesperus-project/hesperus-emulator)（`GPL-3.0-or-later`，使用版本 `v0.8.1`）：Rust 编写的 4 核 LUMIX DC-S9 硬件级仿真器，用于 `B_RC33–B_RC37` / `B_RC37_EN` 冷启、5 栏 UI 渲染、`S21`–`S23` 与 `Restore All`、以及默认关陀螺仪验证；并在 `B_RC37` 回归中捕获 `S21` 因 `C+0x5928` 瞬态写回触发的误撤防 Bug。仅在验证流程中引用/调用，不包含其源码或二进制。
- **`@wlxz-v`** — 项目维护者：6:5 满高模式（`S21`–`S23`）、独立「陀螺仪」栏与交互优化、`RC31r` 唤醒自愈、`RC37` 原厂降帧修复、默认关闭护栏及纯英文 `B_RC37_EN`。
