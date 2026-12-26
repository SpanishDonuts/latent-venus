# latent-venus — DC-S9 FW 0210 · State 8 持久化底座 + SD 卡自启包 + 通用 5 栏多语言 OSD 扩展菜单

> **Latent Venus** 是一个 LUMIX DC-S9（FW 0210）/ Venus Engine 固件研究项目。名字取自摄影中的「潜影」（latent image）——能力早已存在于机器之中，只是等待显影。

[中文](#中文) · [English](#english) · [Standalone English Edition (README_EN.md)](README_EN.md) · [B_RC37 发布说明 (EN/CN)](03_osd_firmware_pack/RELEASE_NOTES_B_RC37.md)

![Latent Venus B_RC37 Hero Banner](03_osd_firmware_pack/previews/promo_rc37_en_16x9.png)

## 中文

> **兄弟项目**：[lumix-s9-mod](https://github.com/wlxz-v/lumix-s9-mod) 专注 **100% RAM-only 运行期固件调制**（ProRes / All-Intra 解锁、真 0% 降噪与锐化、自定义传感器读出模式等）；本仓库 **latent-venus** 负责 **Flash State 8 持久化底座、SD 卡自启功能包、以及通用 5 栏多语言 OSD 扩展菜单固件包（最新 `B_RC37_EN` / `B_RC37`，18 档，集成 PR #5 陀螺仪记录器共存且默认关闭）**。

### 可移植性约定

仓库内**不含任何绝对路径**。所有文档链接、命令示例、构建入口均以**仓库根目录**为基准，clone 到任意位置（Windows / macOS / Linux）后按原样执行即可。

### 目录结构

```text
latent-venus/                              [根目录：总项目]
├── README.md                              本总览（中英双语）
├── README_EN.md                           独立英文总览
├── S9_一键刷入工具.bat                     Windows 纯 ASCII 启动器（自检 / 探测 / 刷入 / SD 部署 / 卸载）
├── 01_state8_base/                        [① State 8 Flash 持久化底座（全依赖独立备份）]
│   ├── README.md                          底座清单、离线验证与刷写/回滚命令
│   ├── archive/                           state8 270/270 离线自证归档 + loader/wrapper 权威字节
│   ├── build/                             _install.py / _fnv8.py / _flashprobe.py / S9PERS.BIN / state0 备份
│   ├── data/                              flash_layout.json
│   ├── kit/                               完整 kit.s9mod 运行与仿真工具包
│   ├── res/                               16 份持久化步骤 blob + loader/wrapper
│   ├── tools/                             s9_tool.py / selftest_base.py / exit_service.py
│   └── s9.py                              CLI 入口（hookcheck 等）
├── 02_sd_autostart_packs/                 [② SD 卡独立自启功能包总目录]
│   ├── README.md                          功能包索引与开发规范
│   ├── gyro_ibis_logger/                  [陀螺仪 + IBIS 记录器 v1.7（6K30 / 6KOG / 6K65 已上机）]
│   │   ├── README.md                      使用说明、上机测试记录、恢复方法
│   │   ├── build_manifest.json            构建清单与 SHA-256
│   │   └── sd_root/                       S9AUTO.BIN (1,384 B) + S9GYRO.DAT (33,280 B) + S9GYRO.CFG
│   ├── prores_alli/                       [ProRes + All-Intra 双文件自启包]
│   │   └── sd_root/                       S9AUTO.BIN (1,520 B) + S9PRMR.DAT (2,928 B)
│   └── sd_playback_fix/                   [高速卡回放秒进 + V60 开机直进 UHS-II 单文件包，真机已验证]
│       └── sd_root/                       S9AUTO.BIN (1,896 B)
├── 03_osd_firmware_pack/                  [③ 通用 5 栏多语言 OSD 固件包（最新 B_RC37 / B_RC37_EN，18 档）]
│   ├── README.md                          中英双语索引、SHA-256 清单、按键表与部署步骤
│   ├── RELEASE_NOTES_B_RC37.md            B_RC37 / B_RC37_EN 双语发布说明（RC31 → RC37 完整更新）
│   ├── S9_0210_B_RC37_EN.zip              最新英文 UI 6 文件包 47,271 B（纯 ASCII，Unicorn + Hesperus PASS）
│   ├── S9_0210_B_RC37_EN.json             英文版 SHA-256 清单
│   ├── S9_0210_B_RC37.zip                 最新中文 UI 6 文件包 47,066 B（Unicorn + Hesperus PASS）
│   ├── S9_0210_B_RC37.json                中文版 SHA-256 清单
│   ├── S9_0210_B_RC31_EN.zip / .zip       上一版回退包（15 档，不含 6:5 与陀螺仪共存）
│   └── previews/                          宣传图与 Hesperus / Unicorn 实跑截图（EN / CN）
├── 04_osd_developer_docs/                 [④ OSD 开发者文档（2026-12-16 基线镜像：4 份双语核心 + 8 份关联手册）]
└── 05_android_base_flasher/               [⑤ Android 手机端底座刷写 App（v2.2.0 · 中英双语 · Material Design 3）]
    ├── README.md                          中英双语安装与四步使用指南
    ├── LatentVenus-BaseFlasher-2.2.0.apk  免电脑 USB OTG 底座刷写与串口开关 APK（118,179 B）
    └── android_src/                       零依赖纯 Java Android 工程源码（AGP 8.5.2 / minSdk 24）
```

### 最新版本：`B_RC37_EN`（英文）& `B_RC37`（中文）— 18 档 · 5 栏 · 6 文件

| 语言包 | 压缩包 | `S9CORE.BIN` | Zip SHA-256 |
| --- | --- | ---: | --- |
| **English UI · 最新（`B_RC37_EN`）** | [S9_0210_B_RC37_EN.zip](03_osd_firmware_pack/S9_0210_B_RC37_EN.zip) (`47,271 B`) | `53,204 B`（软余量 `44 B`） | `0bd628f67b83f93e95da257a7451a352effe1155279ec5d49f80b110903e39e1` |
| **中文界面 · 最新（`B_RC37`）** | [S9_0210_B_RC37.zip](03_osd_firmware_pack/S9_0210_B_RC37.zip) (`47,066 B`) | `53,156 B`（软余量 `92 B`） | `a1ea2aca74a8feedafdc21d944ac9cbaa650b8264b51367a5361c0036eeee7d0` |
| **回退版本（`B_RC31_EN` / `B_RC31`）** | [EN](03_osd_firmware_pack/S9_0210_B_RC31_EN.zip) / [CN](03_osd_firmware_pack/S9_0210_B_RC31.zip) | `49.5 KB` | 15 档（不含 6:5、陀螺仪 Tab 与 RC37 修复） |
| **Android 手机端底座刷写 App（`v2.2.0` · 中英双语）** | [LatentVenus-BaseFlasher-2.2.0.apk](05_android_base_flasher/LatentVenus-BaseFlasher-2.2.0.apk) (`118,179 B`) | 内置 `lv-plan/1` + 17 扇区 | `d048555b33d204dde5bdafe3e764e56204ace077af59cf793d18086f0601faa9` |

#### 新增：Android 手机端底座刷写 App（`v2.2.0` · 中英双语 · Material Design 3）

- **定位**：免电脑通过 Android USB OTG 直连 **LUMIX DC-S9（FW 0210）**，提供**独立 RAM 串口开关（`0x9340` 开/关，恢复正常 USB）**与 **State 8 持久化底座刷入 / State 0 原厂还原 / 只读探测与七扇区备份**，详见 [05_android_base_flasher/README.md](05_android_base_flasher/README.md)。
- **界面与双语**：采用标准 **Google Material Design 3（Material You）** 视觉语言（浅色/深色双主题），自动跟随系统语言并在顶栏提供一键 **`中 / EN`** 实时切换；三页导航（连接 / 底座 / 日志）集成三节点 USB 模式拓扑图、四步按键键帽引导、九节点 `State 0 → 8` 实时进度轨道与语义着色日志。
- **安全与校验**：完整内置 `lv-plan/1` 计划与 17 份扇区载荷并逐一校验 SHA-256；仅读写七个白名单扇区，写前自动备份、每步逐字节回读并复核三块 FNV 指纹，严禁触碰 EEPROM。已完成离线构建、签名与载荷校验；部分手机 OTG 线缆/串口兼容性持续适配中。

#### `RC31 → RC37` 变更摘要

- **`B_RC31` / `B_RC31_EN`**：修复 ARRI LogC3 开启后无法在 OSD 关闭（`__ps_desc_match_at` 放行运行时描述符 `byte +2 ∈ {1,2,4}`）。
- **`RC31r`**：**唤醒稳定性与钩子自愈修复**——暖复位旧池 BL 自动重装（`hook_on=2`，未确认有效前直接读原厂按键包）、开窗态隔离 `BACK`/`Q` 防双击误判、无键可等直接置 `WAKE_ARMED=1`、开窗提交留 2 tick 空窗并记录 `M3_PLANE_LAST`、以及四态脏态先还原/强制重放恢复。
- **`B_RC33`**：新增 **3 档实验性 6:5 满高视频模式**（`S21 4.6K 1x1 30p`、`S22 2.3K 2x2 100p PAL`、`S23 1.5K 3x3 120p`，总档位 `15 → 18`），并合入 **PR #5 `gyro_ibis_logger` v1.7** 共存（`SCRATCH_MODE` 迁至 `0x11E5B3000..0x11E5B4000`，陀螺仪独占 `0x11E5B6000..0x11E676000`，零重叠）。
- **`B_RC34`**：在「画质解锁」下方新增**独立第 5 栏「陀螺仪」**（`视频模式 / 画质解锁 / 陀螺仪 / 扩展设置 / 系统管理`），支持 SD 卡 `S9GYRO.CFG` 写入并回读校验。
- **`B_RC35`**：交互优化：新增 `MODE=OFF` 早期干净退出（0 钩子、0 内存加载）、`开机开关` 独立切换并保留所选模式、实时 `已录数 / 已写数` 计数，并清理废弃 RC5 闪光灯死代码。
- **`B_RC36`**：防错位兼容标注：核对 PR #5 源码确认 **13 档自定义视频模式均仅支持 `GCSV`（关 IBIS）**，仅原厂 `6K 3:2 29.97/23.98p` 与 `4K UHD 23.98p` 支持 `.JSONL`；双栏页眉与说明显式标注 `[GCSV]`/`[仅GCSV]` 与原厂 `JSONL`。
- **`B_RC37` / `B_RC37_EN`**：
  - **修复原厂菜单无法向下切换帧率**：`0x11C973550` 钩子改为比对只读 `*(u16*)0x10F81FBAC`（`M3_CARRIER_EE_ORIG`），原厂菜单换档即自动撤防并透传跟随新帧率，同时避免 `S21` / 回放退出时因 `C+0x5928` 瞬态写回而误撤防。
  - **陀螺仪默认关闭（`MODE=OFF`）**：单次读入解析 `S9GYRO.CFG`；`MODE=OFF`、缺失、过短、不可读或未知模式均跳过 `CARD_INIT`、`S9GYRO.DAT` 加载与 `scheduler` 钩子。
  - **发布纯英文包 `B_RC37_EN`**：全 UI 纯 ASCII（零汉字字节泄漏），Unicorn + Hesperus v0.8.1 双重验证通过。

![B_RC37_EN 英文界面 Hesperus 验证](03_osd_firmware_pack/previews/RC37_EN_verify.png)
![B_RC37 中文界面 Hesperus 验证](03_osd_firmware_pack/previews/RC37_verify.png)

### 快速开始

1. 确认相机为 **FW 0210** 且已刷入 **State 8** 底座（电脑端见 [01_state8_base/README.md](01_state8_base/README.md) 或 [S9_一键刷入工具.bat](S9_一键刷入工具.bat)；Android 手机端可使用 [05_android_base_flasher/](05_android_base_flasher/README.md)）。
2. 按需**任选一个**语言包解压：`S9_0210_B_RC37_EN.zip`（英文）或 `S9_0210_B_RC37.zip`（中文）。
3. 将包内全部 **6 个文件**（`S9AUTO.BIN`、`S9CORE.BIN`、`S9MOD.PKG`、`S9MOD.CFG`、`S9GYRO.DAT`、`S9GYRO.CFG`）复制到 **SD 卡根目录**；切勿与独立 `prores_alli`、`sd_playback_fix/S9AUTO.BIN`、独立 `gyro_ibis_logger/S9AUTO.BIN` 或旧版 `S9MOD.TXT` 包混拷。
4. 拔 USB → 关机 → **拆下电池静置 30 秒彻底断电** → 装回电池正常开机。
5. 默认同时按 **`BACK + Q`** 唤醒 5 栏菜单（可在「扩展设置」改为 `Q` / `2xBACK` / `2xQ`）。
6. **回滚**：删除 SD 卡根目录 6 个文件并拔电池 30 秒；彻底卸载 Flash State 8 请运行 `S9_一键刷入工具.bat` 菜单 `[6]`。

### 分层组件与状态

| 目录 | 作用 | 状态 |
| --- | --- | --- |
| `01_state8_base/` | State 8 Flash 持久化底座（8 步刷写、断点续传、完整卸载回 State 0） | 离线 270/270 + 62/62；已上机部署 |
| `02_sd_autostart_packs/prores_alli/` | 独立双文件自启包（ProRes + 43 项 All-Intra） | 离线 11/11 彩排通过 |
| `02_sd_autostart_packs/sd_playback_fix/` | 独立单文件自启包（`S9AUTO.BIN` `1,896 B`，修复高速卡回放黑屏卡顿；@JimiZhou · PR #2） | **2026-12-20 真机已验证** |
| `02_sd_autostart_packs/gyro_ibis_logger/` | 独立陀螺仪 + IBIS 记录包 v1.7（`1,384 B` + `33,280 B` + CFG；@yshui1 · PR #5） | `6K30` (1.3)、`6KOG` (1.5)、`6K65` (1.7) **已上机**；已并入 `B_RC37` 共存（默认 `OFF`） |
| `03_osd_firmware_pack/` | 通用 5 栏多语言 OSD（`B_RC37_EN` / `B_RC37`，18 档 + 陀螺仪共存） | **Unicorn + Hesperus v0.8.1 PASS**；真机 `PENDING_CAPTURE` |
| `04_osd_developer_docs/` | 12 份开发者手册（2026-12-16 基线镜像） | 参考镜像 |
| `05_android_base_flasher/` | Android 手机端底座刷写与串口开关 App（`v2.2.0`，Material Design 3，中英双语，含源码） | 离线构建与载荷 SHA-256 校验通过；真机 OTG 持续适配中 |

### 安全红线

- 严禁写入 EEPROM 禁区 `0x10F810000..0x10F9163FF`（所有补丁站点已自动校验隔离）。
- 严禁覆写原厂 wrapper 控制块 `0x11E5AAA00` 及服务模式非零区 `0x11E5B4000..0x11E5B6000`。
- 写入前校验 `DC-S9 / FW 0210` 指纹与全站点预检；任何不符零字节写入并安全退出。

### 贡献者与致谢

| 贡献者 / 项目 | 内容与引用 | 说明 |
| --- | --- | --- |
| **`@yshui1`** | [`PR #5`](https://github.com/wlxz-v/latent-venus/pull/5)（合入 `c4a8bfa`；上游 [`lumix-s9-mod`](https://github.com/wlxz-v/lumix-s9-mod) `feat/gyro-ibis-logger` @ `c0e9943`，MIT） | 贡献 `02_sd_autostart_packs/gyro_ibis_logger/` v1.7（`CHECK`/`6K30` 1.3、`6KOG` 1.5、`6K65` 1.7 已上机）；`B_RC33–B_RC37` / `B_RC37_EN` 已逐字节集成 `S9GYRO.DAT` 并提供内存隔离与默认 `MODE=OFF` |
| **`@blink1xxxx1`** | [`lumix-s9-mod` PR #4](https://github.com/wlxz-v/lumix-s9-mod/pull/4)（head `eed6470`，拆自 `still_master_leica_v2_1.json`） | 贡献**真 14-bit RAW 静态读出**（`S14_raw14bit_photo`，4 qwords，2026-12-15 真机 `PASS_SENSOR_PATH_14BIT`）；并入本仓 `S9MOD.PKG` 作为 `S18`（`0x0112`，`QUALITY → RAW14bit`） |
| **`@JimiZhou`** | [`PR #2`](https://github.com/wlxz-v/latent-venus/pull/2)（`5745124`，由 **`@scope-mobile`** 于 `4fd6f1d` 合并） | 贡献 `02_sd_autostart_packs/sd_playback_fix/`（`S9AUTO.BIN` `1,896 B`），修复 V60 / 闪迪 180M 等高速卡回放黑屏卡顿并实现 V60 开机直进 UHS-II |
| **`hesperus-emulator`** | [`hesperus-project/hesperus-emulator`](https://github.com/hesperus-project/hesperus-emulator)（`GPL-3.0-or-later`，验证版本 `v0.8.1`） | 特别感谢 `hesperus-project` 开源的 Rust 版 LUMIX DC-S9 硬件级仿真器（3 核 RTOS + 1 核 Linux 4.19）。用于 `sd_playback_fix` 冷启仿真与 `B_RC33–B_RC37` / `B_RC37_EN` 离线验证（并在 `B_RC37` 回归中捕获 `S21` 因 `C+0x5928` 瞬态写回触发的误撤防 Bug）。本仓库仅在验证流程中引用/调用，不包含其源码或二进制 |
| **`@wlxz-v`** | 项目维护者 | 负责 State 8 持久化底座、`prores_alli`、`B_RC26–B_RC37` / `B_RC37_EN`（6:5 满高模式、独立 `GYRO` 栏、`RC31r` 唤醒自愈、`RC37` 原厂降帧修复与默认关闭护栏）及 Android Base Flasher `v2.2.0` |

---

## English

See the standalone English overview in **[README_EN.md](README_EN.md)** and the full bilingual **`RC31 → RC37`** changelog & checksums in **[03_osd_firmware_pack/RELEASE_NOTES_B_RC37.md](03_osd_firmware_pack/RELEASE_NOTES_B_RC37.md)**.

> **New:** [05_hdr_toolkit/](05_hdr_toolkit/README.md) holds the computer-side HDR bracket merge (RW2 in, linear DNG out) and the V-Log stop false color LUT. It runs on a computer only and does not touch the camera.

- **Latest English UI (`B_RC37_EN`, pure ASCII, 18 profiles, 5 tabs)**: [`03_osd_firmware_pack/S9_0210_B_RC37_EN.zip`](03_osd_firmware_pack/S9_0210_B_RC37_EN.zip) (`47,271 B`, SHA-256 `0bd628f67b83f93e95da257a7451a352effe1155279ec5d49f80b110903e39e1`)
- **Latest Chinese UI (`B_RC37`, 18 profiles, 5 tabs)**: [`03_osd_firmware_pack/S9_0210_B_RC37.zip`](03_osd_firmware_pack/S9_0210_B_RC37.zip) (`47,066 B`, SHA-256 `a1ea2aca74a8feedafdc21d944ac9cbaa650b8264b51367a5361c0036eeee7d0`)
- **Android Base Flasher App (`v2.2.0`, Bilingual CN/EN, Material Design 3)**: [`05_android_base_flasher/LatentVenus-BaseFlasher-2.2.0.apk`](05_android_base_flasher/LatentVenus-BaseFlasher-2.2.0.apk) (`118,179 B`, SHA-256 `d048555b33d204dde5bdafe3e764e56204ace077af59cf793d18086f0601faa9`) — USB OTG serial switch (`0x9340` ON/OFF) & State 8 base flash/restore ([docs](05_android_base_flasher/README.md)).
- **Verification**: `OFFLINE_UNIT_UNICORN: PASS` · `HESPERUS_EMU_PASS` (2 emulator-only snapshot shims) · real-camera `PENDING_CAPTURE`.
- **Contributors & Acknowledgements**: `@yshui1` ([PR #5](https://github.com/wlxz-v/latent-venus/pull/5) `gyro_ibis_logger` v1.7, MIT), `@blink1xxxx1` ([`lumix-s9-mod` PR #4](https://github.com/wlxz-v/lumix-s9-mod/pull/4) true 14-bit RAW photo `S18`), `@JimiZhou` ([PR #2](https://github.com/wlxz-v/latent-venus/pull/2) `sd_playback_fix`, merged by `@scope-mobile`), and [`hesperus-emulator`](https://github.com/hesperus-project/hesperus-emulator) (`v0.8.1`, `GPL-3.0-or-later`) — see [README_EN.md#contributors--acknowledgements](README_EN.md#contributors--acknowledgements).
- **Portability**: zero absolute paths anywhere in this repository.
