# 03_osd_firmware_pack — S9 通用 5 栏多语言 OSD 固件包 / Universal 5-Tab Multi-Language OSD Pack

[中文](#中文) · [English](#english) · [B_RC37 发布说明 (EN/CN)](RELEASE_NOTES_B_RC37.md)

![Latent Venus B_RC37 Promo Banner](previews/promo_rc37_en_16x9.png)

## 中文

> **最新双语言包：`B_RC37_EN`（纯英文 ASCII）/ `B_RC37`（中文）** — 同一套 18 档 `S9MOD.PKG`、5 栏菜单（含独立「陀螺仪」Tab）与 PR #5 `gyro_ibis_logger` v1.7（默认 `MODE=OFF` 关闭），解压**任一**语言包内全部 **6 个文件**到 SD 卡根目录即可。切勿混拷不同语言包或与独立 `prores_alli` / `sd_playback_fix` / `gyro_ibis_logger/S9AUTO.BIN` 混用。

### 版本选择表

| 语言 / 版本 | 压缩包 | 大小 | `S9CORE.BIN` | 状态 |
| --- | --- | ---: | ---: | --- |
| **English UI · 最新（`B_RC37_EN`，18 档 · 5 栏）** | [S9_0210_B_RC37_EN.zip](S9_0210_B_RC37_EN.zip) | `47,271 B` | `53,204 B`（软余量 `44 B`） | 纯 ASCII；Unicorn + Hesperus PASS；真机 `PENDING_CAPTURE` |
| **中文界面 · 最新（`B_RC37`，18 档 · 5 栏）** | [S9_0210_B_RC37.zip](S9_0210_B_RC37.zip) | `47,066 B` | `53,156 B`（软余量 `92 B`） | Unicorn + Hesperus PASS；真机 `PENDING_CAPTURE` |
| **上一版回退（`B_RC31_EN` / `B_RC31`，15 档）** | [EN](S9_0210_B_RC31_EN.zip) / [CN](S9_0210_B_RC31.zip) | `36 KB` | `49.5 KB` | 不含 6:5 满高模式、陀螺仪 Tab 与 RC37 修复 |
| **历史回退（`B_RC27_EN` / `B_RC27`，13 档）** | [EN](S9_0210_B_RC27_EN.zip) / [CN](S9_0210_B_RC27.zip) | `37 KB` | `53 KB` | 历史包（不含 RC28–RC37） |
| **历史基线（2026-12-16 中文版）** | [S9MOD_OSD_最新固件包.zip](S9MOD_OSD_最新固件包.zip) | `135,748 B` | `43,588 B` | 原档保留 |

### `B_RC37` / `B_RC37_EN` 部署步骤（6 文件）

1. 确认相机为 **FW 0210** 且已刷入 **State 8** 底座。
2. 解压 `S9_0210_B_RC37_EN.zip`（英文）或 `S9_0210_B_RC37.zip`（中文），将全部 **6 个文件**复制到 SD 卡根目录：
   - `S9AUTO.BIN`、`S9CORE.BIN`、`S9MOD.PKG`、`S9MOD.CFG`、`S9GYRO.DAT`、`S9GYRO.CFG`（默认 `MODE=OFF\r\n`）。
3. 关机后**拆电池静置 30 秒**，装回电池正常开机。
4. 默认同时按 **`BACK + Q`** 唤醒（`SETUP → WAKE KEY` 可选 `BACK+Q` / `Q` / `2xBACK` / `2xQ`）。
5. **5 栏结构**：`VIDEO`（13 档 + `RESTORE ALL STOCK`）· `QUALITY`（`S0B` / `S1` / `S18` / `ARRI LogC3 K1` / `ARRI LogC3 SOFT`）· `GYRO`（默认关闭，开启并选档后重启生效）· `SETUP` · `SYSTEM`。
6. **回滚**：删除 SD 卡根目录上述 6 个文件 → 拔电池 30 秒 → 正常开机。

### 完整更新日志与校验值

- **`RC31 → RC37` 完整发布说明**：[RELEASE_NOTES_B_RC37.md](RELEASE_NOTES_B_RC37.md)
- **SHA-256 清单**：[S9_0210_B_RC37_EN.json](S9_0210_B_RC37_EN.json)（EN） · [S9_0210_B_RC37.json](S9_0210_B_RC37.json)（CN）
- **贡献者与致谢**：陀螺仪记录器 `gyro_ibis_logger` v1.7 由 **`@yshui1`** 通过 [PR #5](https://github.com/wlxz-v/latent-venus/pull/5)（MIT，`c4a8bfa`）贡献；**真 14-bit RAW 静态读出（`S18` / `S14_raw14bit_photo`）**由 **`@blink1xxxx1`** 通过 [`lumix-s9-mod` PR #4](https://github.com/wlxz-v/lumix-s9-mod/pull/4)（`eed6470`）贡献；离线全系统仿真验证使用 [`hesperus-emulator`](https://github.com/hesperus-project/hesperus-emulator)（`v0.8.1`，`GPL-3.0-or-later`）。

![B_RC37_EN 英文界面 Hesperus 验证](previews/RC37_EN_verify.png)
![B_RC37 中文界面 Hesperus 验证](previews/RC37_verify.png)

---

## English

> **Latest Dual-Language Release: `B_RC37_EN` (pure-ASCII English) & `B_RC37` (Chinese)** — 18 curated profiles (13 video incl. 3 new 6:5 full-height modes + 5 unlocks incl. ARRI LogC3 K1/SOFT), **5 tabs** (dedicated `GYRO` tab with PR #5 `gyro_ibis_logger` v1.7 coexistence, **default `MODE=OFF`**), anti-mismatch `[GCSV]`/`[GCSV ONLY]` labels, and smart `0x11C973550` downward frame-rate fix.

- **Latest English UI (`B_RC37_EN`)**: [S9_0210_B_RC37_EN.zip](S9_0210_B_RC37_EN.zip) (`47,271 B`, SHA-256 `0bd628f67b83f93e95da257a7451a352effe1155279ec5d49f80b110903e39e1`)
- **Latest Chinese UI (`B_RC37`)**: [S9_0210_B_RC37.zip](S9_0210_B_RC37.zip) (`47,066 B`, SHA-256 `a1ea2aca74a8feedafdc21d944ac9cbaa650b8264b51367a5361c0036eeee7d0`)
- **Release notes (`RC31 → RC37`) & full SHA-256 table**: [RELEASE_NOTES_B_RC37.md](RELEASE_NOTES_B_RC37.md)
- **Previous fallbacks**: [B_RC31_EN](S9_0210_B_RC31_EN.zip) / [B_RC31](S9_0210_B_RC31.zip) (15 profiles) · [B_RC27_EN](S9_0210_B_RC27_EN.zip) / [B_RC27](S9_0210_B_RC27.zip) (13 profiles) · [Legacy 2026-12-16 CN](S9MOD_OSD_最新固件包.zip)

### Deployment (6 Files)
1. Ensure the camera runs **FW 0210** with the **State 8** base installed.
2. Extract **one** archive (`S9_0210_B_RC37_EN.zip` or `S9_0210_B_RC37.zip`) and copy all **6 files** (`S9AUTO.BIN`, `S9CORE.BIN`, `S9MOD.PKG`, `S9MOD.CFG`, `S9GYRO.DAT`, `S9GYRO.CFG`) to the SD card root.
3. Never mix language packs or combine with standalone `prores_alli`, `sd_playback_fix/S9AUTO.BIN`, standalone `gyro_ibis_logger/S9AUTO.BIN`, or legacy `S9MOD.TXT` packs.
4. Power off, **remove the battery for 30 seconds**, reinstall, and boot normally.
5. Default wake: **`BACK + Q`** (switchable to `Q`, `2xBACK`, or `2xQ` under `SETUP → WAKE KEY`).
   - Two-stage safety commit: `SET` stages (`PICK`), **Half-press Shutter** writes & closes, `BACK` / Full Shutter / `REC` cancels with zero writes.
   - `GYRO` tab defaults to **`DISABLED / OFF`** (`MODE=OFF\r\n`, 0 hooks, 0 code loaded).
6. **Rollback**: delete the 6 files from the SD card root, pull the battery for 30 seconds, and boot normally.

### Contributors & Acknowledgements
- **`@yshui1`** — [PR #5](https://github.com/wlxz-v/latent-venus/pull/5) (`c4a8bfa`, MIT): `gyro_ibis_logger` v1.7 (`S9GYRO.DAT` bundled byte-exact with RAM isolation & default `MODE=OFF`).
- **`@blink1xxxx1`** — [`lumix-s9-mod` PR #4](https://github.com/wlxz-v/lumix-s9-mod/pull/4) (`eed6470`): **true 14-bit RAW photo readout** (`S14_raw14bit_photo`, bundled in `S9MOD.PKG` as `S18` / `0x0112`).
- **`hesperus-emulator`** — [`hesperus-project/hesperus-emulator`](https://github.com/hesperus-project/hesperus-emulator) (`v0.8.1`, `GPL-3.0-or-later`): 4-core DC-S9 emulator used for offline boot, UI, `S21`–`S23`, `Restore All`, and `B_RC37` regression verification.
- **`@wlxz-v`** — maintainer: 6:5 modes, `GYRO` tab, `RC31r` wake self-heal, `RC37` downward-fps fix & `B_RC37_EN`.
