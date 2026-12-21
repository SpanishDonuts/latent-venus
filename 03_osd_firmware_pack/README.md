# 03_osd_firmware_pack — S9 通用扩展菜单（多语言 OSD）固件包 / S9 Universal Extended Menu (Multi-Language OSD) Firmware Pack

[中文](#中文) · [English](#english)

## 中文

> 现已升级为 **通用多语言 OSD 扩展菜单**：同一套核心能力与 `S9MOD.PKG` / `S9AUTO.BIN` / `S9MOD.CFG` 载荷，**按需选择对应语言包解压到 SD 卡根目录即可**。不同语言包请勿混拷，也不要与独立 `prores_alli` / `sd_playback_fix/S9AUTO.BIN` 混用。

### 版本选择表

| 语言 / 版本 | 压缩包 | 大小 | `S9CORE.BIN` | 状态 |
| --- | --- | ---: | ---: | --- |
| **English UI（纯英文）** | [S9_0210_B_RC26_EN.zip](S9_0210_B_RC26_EN.zip) | `37,689 B` | `53,204 B`（软余量 `44 B`） | 离线已验证；待真机实测 |
| **中文界面（简体中文）** | [S9_0210_B_RC26.zip](S9_0210_B_RC26.zip) | `37,572 B` | `53,232 B`（软余量 `16 B`） | 离线已验证；待真机实测 |
| **历史基线（2026-12-16 中文版）** | [S9MOD_OSD_最新固件包.zip](S9MOD_OSD_最新固件包.zip) | `135,748 B` | `43,588 B` | 原档保留；2026-12-16 机主确认真机通过 |

### 最新版本：`B_RC26` 通用多语言扩展菜单（2026-12-21）

![Latent Venus B_RC26 宣传海报](previews/promo_zh_3x4.png)

- 校验清单：[S9_0210_B_RC26_EN.json](S9_0210_B_RC26_EN.json)（英文） · [S9_0210_B_RC26.json](S9_0210_B_RC26.json)（中文）
- 英文详细发布说明：[RELEASE_NOTES_B_RC26_EN.md](RELEASE_NOTES_B_RC26_EN.md)
- 当前状态：**离线 Unicorn A64 仿真与静态检查全部通过；待上机实测**（不写 Flash / EEPROM）

#### SHA-256 校验（`B_RC26` 双语言包）

| 文件 | 大小 | SHA-256 | 说明 |
| --- | ---: | --- | --- |
| `S9_0210_B_RC26_EN.zip` | `37,689 B` | `22291a801a8798b928a880d5c189a9d886430c34d9be552edfd8925176cd3895` | 英文 UI 完整包（4 文件） |
| `S9CORE.BIN`（EN） | `53,204 B` | `e674557b4df94757030423bb4b22f57c5ae145258c33e5e92d6438433a143485` | 纯 ASCII 字符串池（软余量 `44 B` / 硬余量 `12,332 B`） |
| `S9_0210_B_RC26.zip` | `37,572 B` | `738ed165d66a2a6bff5fc04a6129eec206ff92e051c2f0270baaeb80fa72fda5` | 中文 UI 完整包（4 文件） |
| `S9CORE.BIN`（CN） | `53,232 B` | `7b2c65552c498c6c94d28122508a82edd5cccbf0d72f45c85012d6c2448e45b0` | 中文界面核心（软余量 `16 B` / 硬余量 `12,304 B`） |
| `S9MOD.PKG`（共用） | `49,136 B` | `7646df99f5502685a66dd1129adf68504785454ab25e7966e3403d9c5d419916` | 11 档视频 + 3 档增强解锁（双语字节一致） |
| `S9AUTO.BIN`（共用） | `1,148 B` | `068fcbf9a0cb7a88432dd85a84e4b335dfb81cfaad7e17f681306fb9487c1536` | Stage-1 加载器（勿用独立 `sd_playback_fix/S9AUTO.BIN` 覆盖） |
| `S9MOD.CFG`（共用） | `28 B` | `9324b33216dd675de81bf7fef6aa4f8363ae1bb068f60dcb8be8791aba75bce5` | 默认配置（双语字节一致） |

#### 部署步骤（`B_RC26` / `B_RC26_EN`）

1. 确认相机为 **FW 0210** 且已刷入 **State 8** 底座（服务选择子 `0x9340 = 0`）。
2. 按所需语言**任选其一**解压：`S9_0210_B_RC26_EN.zip`（英文）或 `S9_0210_B_RC26.zip`（中文）。
3. 将所选包内的 **4 个文件**（`S9AUTO.BIN`、`S9CORE.BIN`、`S9MOD.PKG`、`S9MOD.CFG`）复制到 **SD 卡根目录**。上机前清空旧第三方文件，勿与 `prores_alli`、独立 `sd_playback_fix/S9AUTO.BIN` 或历史 `S9MOD.TXT` 包混用。
4. 关机后**拆下电池静置 30 秒**，装回电池**正常开机**即可生效。
5. **回滚**：删除 SD 卡根目录上述 4 个文件，拆下电池静置 30 秒再正常开机。

#### `B_RC26` 核心更新

1. **方案 B 底栏 `W/P/S` 诊断胶囊**：替换 RC24 底边不可见的 `1×1` 像素点（`y=631` 净空），页脚 `x=578..814, y=591..622` 显示琥珀 `W`（唤醒门）/ 青蓝 `P`（图层态）/ 绿 `S`（恢复动作）彩色标签与槽位；切回十六进制时自动隐藏防重叠。
2. **默认精简状态 + 真彩色着彩**：中文版右下默认 `状态正常`（白）/ `状态异常`（真红 `#D81E28`），英文版默认 `READY`（白）/ `ERROR`（真红 `#D81E28`）；「待确认」与「执行中」页脚均保留；可在设置页切回十六进制（前缀 `状态 ` / `ST `）。
3. **新增 `2xQ` 双击 Q 唤醒模式**：共 4 档（`BACK+Q` / `Q` / `2xBACK` / `2xQ`）；首击 Q 直通原生 QMenu，420 ms 内次击吞键五槽进自建 OSD 扩展菜单；修复 `MENU_WAKE_COUNT` 与启动钳位，持久化重启不重置。
4. **加固冷启 SD 回放修复（`__sdfix_tick`）**：以非阻塞协作方式集成 CPU3 Linux 4.19.124 `sdd.ko+0x1DE4`（`SD_SPEC4` 误判修复）+ `dfs@0x412010`（防退回放降回 SDR50）+ UHS-I 清 `bit14`（4B 对齐+回读校验）+ UHS-II `IPC 0x50(1)+(0)` 预升档（含释放重试与独立失败状态码）；已移除 `POINTER=LOADER_SUB` 与 96 B 报告区，增设 `init_task` 头哨兵与忙碌计数上限，严格隔离 EEPROM `0x10F810000..0x10F9163FF`。
5. **纯英文语言包（`S9_0210_B_RC26_EN.zip`）**：完整覆写 `UI_TOKENS` / `TAB_SPEC` / `EXT_SETTINGS` / `SYS_ITEMS_SPEC` / `PROFILE_CATALOG` 与 `flash_menu`，并加入编译期纯 ASCII 校验门禁（零汉字字节泄漏）。
6. **离线验证**：`test_rc26_sdfix.py` 16/16、`test_rc26_en_ui.py`、`test_rc25_wake_2xq.py`、`test_rc25_layout.py`、`test_flags.py`（72 ops）、`routes_b.py`、`test_rc7_latency.py` 5/5 全部通过；真机待测项：同步 IPC 实际耗时、释放失败引用计数、高速卡冷启首进回放、底栏 LCD 观感及 `2xQ` 手感。

![B_RC26_EN 英文界面实跑验证](previews/RC26_EN_verify.png)
![B_RC26_EN 系统页](previews/RC26_EN_system.png)
![B_RC26_EN 十六进制状态模式](previews/RC26_EN_hex.png)
![B_RC26 中文界面实跑状态图](previews/RC26_osd_states.png)
![B_RC26 2xQ 唤醒设置](previews/RC26_wake_2xq.png)

---

### 历史基线原档（2026-12-16 19:53，中文版，保留未改动）

本目录保留 **lumix-s9-end** 工程 **2026-12-16 19:53** 的历史基线原档，未改动压缩包内任何字节。

- 原始压缩包：[S9MOD_OSD_最新固件包.zip](S9MOD_OSD_最新固件包.zip)（`135,748 B`，SHA-256：`93202c28d34550c3494d88a8bef77855f3359c6ffcadc68de99a126c161c482a`）
- 固件基线：S9 机身 **0210**，Stage 1 纯离线镜像（不写 Flash）
- 验证状态：离线门禁与彩排全部通过；据 [102 SOP](../04_osd_developer_docs/102_OSD功能开发模块验证SOP.md) 第 11 节，2026-12-16 真机验证已由机主确认完成（`--osd 1` 实机验收与运行时热插拔回卡记为已验证；现场报告 JSON / 证据 manifest 待上游补录）。
- 包内为 `卡配置A_热键Q默认/` 与 `卡配置B_OSD开启/` 两套目录（`S9AUTO.BIN`、`S9CORE.BIN`、`S9MOD.PKG`、`S9MOD.TXT`，含 17 档 profile 目录与 6 档唤醒键）；使用方式见包内 `S9MOD_OSD/说明.md`。**不要与新版 `B_RC26`（使用 `S9MOD.CFG`）混用文件。**

| 历史文件 | 配置 | SHA-256 |
| --- | --- | --- |
| `S9AUTO.BIN` (1,148 B) | A、B 共用 | `068fcbf9a0cb7a88432dd85a84e4b335dfb81cfaad7e17f681306fb9487c1536` |
| `S9CORE.BIN` (43,588 B) | A、B 共用 | `4defe98a9f59ab82cd54102062f863d9c07e5365f1a4288ac70efb28af534699` |
| `S9MOD.PKG` (50,440 B) | A 热键 Q 默认 | `45fe1bf8fb978a4709e7c47a90433f64435e0bfcfd324be78c6038668ec077c0` |
| `S9MOD.PKG` (50,440 B) | B OSD 开启 | `9e1a624368c8639b0773b4d4b5177e5c8b2cac3340c22c13b53e5a04babc8c49` |
| `S9MOD.TXT` (606 B) | A 热键 Q 默认 | `8f6d7f8011f3373f78f6d94835ccff948f6e63ddf4df377389891c81506f905d` |
| `S9MOD.TXT` (606 B) | B OSD 开启 | `f16656a09cfd65277fd2f82f9d87b296a72a48d359eb3c111c07e64c4d791297` |

---

## English

> Now upgraded to a **Universal Multi-Language OSD Extended Menu**: both language archives share the exact same feature set and `S9MOD.PKG` / `S9AUTO.BIN` / `S9MOD.CFG` payloads — **simply pick the language pack you want and extract it to the SD card root**. Never mix language packs or combine with `prores_alli` / standalone `sd_playback_fix/S9AUTO.BIN`.

### Language Pack Selector

| Edition | Archive | Size | `S9CORE.BIN` | Status |
| --- | --- | ---: | ---: | --- |
| **English UI (pure ASCII)** | [S9_0210_B_RC26_EN.zip](S9_0210_B_RC26_EN.zip) | `37,689 B` | `53,204 B` (`44 B` soft free) | Offline verified; on-camera pending |
| **Chinese UI (Simplified)** | [S9_0210_B_RC26.zip](S9_0210_B_RC26.zip) | `37,572 B` | `53,232 B` (`16 B` soft free) | Offline verified; on-camera pending |
| **Legacy baseline (2026-12-16 CN)** | [S9MOD_OSD_最新固件包.zip](S9MOD_OSD_最新固件包.zip) | `135,748 B` | `43,588 B` | Preserved unmodified; owner-confirmed on-camera |

### Latest Release: `B_RC26` Universal Multi-Language Extended OSD (2026-12-21)

![Latent Venus B_RC26 English Banner](previews/promo_en_16x9.png)

- Checksums: [S9_0210_B_RC26_EN.json](S9_0210_B_RC26_EN.json) (EN) · [S9_0210_B_RC26.json](S9_0210_B_RC26.json) (CN)
- Full English notes: [RELEASE_NOTES_B_RC26_EN.md](RELEASE_NOTES_B_RC26_EN.md)
- Status: **All offline Unicorn A64 emulations and static checks PASS; on-camera verification pending** (zero Flash / EEPROM writes)

#### SHA-256 Checksums (`B_RC26` EN & CN)

| File | Size | SHA-256 | Notes |
| --- | ---: | --- | --- |
| `S9_0210_B_RC26_EN.zip` | `37,689 B` | `22291a801a8798b928a880d5c189a9d886430c34d9be552edfd8925176cd3895` | English UI pack (4 files) |
| `S9CORE.BIN` (EN) | `53,204 B` | `e674557b4df94757030423bb4b22f57c5ae145258c33e5e92d6438433a143485` | Pure-ASCII pool (`44 B` soft / `12,332 B` hard free) |
| `S9_0210_B_RC26.zip` | `37,572 B` | `738ed165d66a2a6bff5fc04a6129eec206ff92e051c2f0270baaeb80fa72fda5` | Chinese UI pack (4 files) |
| `S9CORE.BIN` (CN) | `53,232 B` | `7b2c65552c498c6c94d28122508a82edd5cccbf0d72f45c85012d6c2448e45b0` | Chinese UI core (`16 B` soft / `12,304 B` hard free) |
| `S9MOD.PKG` (shared) | `49,136 B` | `7646df99f5502685a66dd1129adf68504785454ab25e7966e3403d9c5d419916` | 11 video modes + 3 quality unlocks |
| `S9AUTO.BIN` (shared) | `1,148 B` | `068fcbf9a0cb7a88432dd85a84e4b335dfb81cfaad7e17f681306fb9487c1536` | Stage-1 loader (do not replace with standalone `sd_playback_fix/S9AUTO.BIN`) |
| `S9MOD.CFG` (shared) | `28 B` | `9324b33216dd675de81bf7fef6aa4f8363ae1bb068f60dcb8be8791aba75bce5` | Default config |

#### Manual Deployment (`B_RC26` / `B_RC26_EN`)

1. Ensure the camera is on **FW 0210** with **State 8** base installed (selector `0x9340 = 0`).
2. Extract **one** archive: `S9_0210_B_RC26_EN.zip` (English UI) **or** `S9_0210_B_RC26.zip` (Chinese UI).
3. Copy all **4 files** (`S9AUTO.BIN`, `S9CORE.BIN`, `S9MOD.PKG`, `S9MOD.CFG`) to the SD card root. Clear old third-party files first; never mix with `prores_alli`, standalone `sd_playback_fix/S9AUTO.BIN`, or legacy `S9MOD.TXT` packs.
4. Power off, **remove the battery for 30 seconds**, reinstall, and boot normally.
5. **Rollback**: remove the 4 files from the SD card root, remove the battery for 30 seconds, and boot normally.

**Highlights**: Option B footer `W/P/S` color-coded diagnostic capsule (auto-hidden in hex mode), compact status default (`READY` / true red `ERROR` in EN; `状态正常` / `状态异常` in CN, retained on confirm/running footers), new `2xQ` double-tap wake mode (1st `Q` enters native QMenu, 2nd `Q` within 420 ms enters the custom OSD menu), and hardened non-blocking cold-boot SD playback fix (`sdd.ko` + `dfs` + UHS-II `IPC 0x50(1)+(0)` pre-upgrade with release retry; `POINTER=LOADER_SUB` & 96 B report removed; EEPROM isolated).

![B_RC26_EN English UI Verification](previews/RC26_EN_verify.png)

---

### Legacy Baseline Archive (2026-12-16 19:53, Chinese-only, preserved unmodified)

This directory preserves the unmodified **lumix-s9-end** archive generated **2026-12-16 19:53** (`S9MOD_OSD_最新固件包.zip`, `135,748 B`, SHA-256 `93202c28d34550c3494d88a8bef77855f3359c6ffcadc68de99a126c161c482a`). It contains Config A (`osd = 0`) and Config B (`osd = 1`) using `S9MOD.TXT` (17-entry profile catalog, 6 wake keys). All offline gates pass; per section 11 of the [102 SOP](../04_osd_developer_docs/102_OSD_Dev_SOP_EN.md), real-device verification on 2026-12-16 was confirmed by the owner (field report JSON / evidence manifest still pending upstream). Do **not** mix its files with `B_RC26` (`S9MOD.CFG`).

| Legacy File | Config | SHA-256 |
| --- | --- | --- |
| `S9AUTO.BIN` (1,148 B) | shared A/B | `068fcbf9a0cb7a88432dd85a84e4b335dfb81cfaad7e17f681306fb9487c1536` |
| `S9CORE.BIN` (43,588 B) | shared A/B | `4defe98a9f59ab82cd54102062f863d9c07e5365f1a4288ac70efb28af534699` |
| `S9MOD.PKG` (50,440 B) | A, hotkey-Q default | `45fe1bf8fb978a4709e7c47a90433f64435e0bfcfd324be78c6038668ec077c0` |
| `S9MOD.PKG` (50,440 B) | B, OSD always on | `9e1a624368c8639b0773b4d4b5177e5c8b2cac3340c22c13b53e5a04babc8c49` |
| `S9MOD.TXT` (606 B) | A, hotkey-Q default | `8f6d7f8011f3373f78f6d94835ccff948f6e63ddf4df377389891c81506f905d` |
| `S9MOD.TXT` (606 B) | B, OSD always on | `f16656a09cfd65277fd2f82f9d87b296a72a48d359eb3c111c07e64c4d791297` |
