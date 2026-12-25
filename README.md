# latent-venus — DC-S9 FW 0210 · State 8 持久化底座 + SD 卡自启包 + 通用多语言 OSD 扩展菜单

> **Latent Venus** 是一个 LUMIX DC-S9（FW 0210）/ Venus Engine 固件研究项目。名字取自摄影中的「潜影」（latent image）——能力早已存在于机器之中，只是等待显影。

[中文](#中文) · [English](#english) · [Standalone English Edition (README_EN.md)](README_EN.md) · [B_RC31 发布说明 (CN/EN)](03_osd_firmware_pack/RELEASE_NOTES_B_RC31.md) · [B_RC27 EN Notes](03_osd_firmware_pack/RELEASE_NOTES_B_RC27_EN.md)

![Latent Venus B_RC31 Chinese Promo](03_osd_firmware_pack/previews/promo_rc31_zh_3x4.png)

## 中文

> **兄弟项目**：[lumix-s9-mod](https://github.com/wlxz-v/lumix-s9-mod) 专注 **100% RAM-only 运行期固件调制**（ProRes / All-Intra 解锁、真 0% 降噪与锐化、自定义传感器读出模式等）；本仓库 **latent-venus** 负责 **Flash State 8 持久化底座、SD 卡自启功能包、通用多语言 OSD 扩展菜单固件包（英文 / 中文语言包可选）**。两个仓库同属 LUMIX S9 / Venus Engine 固件研究体系，是分工互补的兄弟项目。

### 可移植性约定

仓库内**不含任何绝对路径**。所有文档链接、命令示例、构建入口均以**仓库根目录**为基准，clone 到任意位置（Windows / macOS / Linux，任意盘符与目录名）后按原样执行即可。若环境需要显式工作目录，先 `cd` 到仓库根，再运行下文命令。

本仓库把「Flash State 8 常态化引导底座」「SD 卡自启功能包（`prores_alli` 与 `sd_playback_fix`）」「通用多语言 OSD 扩展菜单固件包（`B_RC26` 英文版 / 中文版）」以及「OSD 开发者文档镜像」封装在同一目录树下，不依赖外部仓库运行时路径，并附带 Windows 一键入口 [S9_一键刷入工具.bat](S9_一键刷入工具.bat)（交互界面中英双语）。

### 目录结构

```text
latent-venus/                              [根目录：总项目]
├── README.md                              本总览（中英双语）
├── README_EN.md                           独立英文总览
├── S9_一键刷入工具.bat                     Windows 纯 ASCII 瘦启动器（自检 / 探测 / 刷入 / SD 部署 / 卸载）
├── 01_state8_base/                        [① State 8 Flash 持久化底座（全依赖独立备份）]
│   ├── README.md                          底座清单、离线验证与刷写/回滚命令
│   ├── archive/                           state8 270/270 离线自证归档 + loader/wrapper 权威字节
│   ├── build/                             _install.py / _fnv8.py / _flashprobe.py / S9PERS.BIN / 7 扇区 state0 备份
│   ├── data/                              flash_layout.json
│   ├── kit/                               完整 kit.s9mod 运行与仿真工具包
│   ├── res/                               16 份持久化步骤 blob + loader/wrapper
│   ├── tools/                             s9_tool.py（中英双语菜单主程序）/ selftest_base.py / exit_service.py
│   └── s9.py                              CLI 入口（hookcheck 等）
├── 02_sd_autostart_packs/                 [② SD 卡功能自启包总目录]
│   ├── README.md                          功能包索引与三级功能包开发规范
│   ├── gyro_ibis_logger/                  [陀螺仪 + IBIS 记录自启包，6K30 已上机]
│   │   ├── README.md                      使用说明、上机测试步骤、恢复方法
│   │   ├── build_manifest.json            构建清单、上游提交与 SHA-256
│   │   └── sd_root/                       S9AUTO.BIN (1,380 B) + S9GYRO.DAT (31,744 B) + S9GYRO.CFG
│   ├── prores_alli/                       [ProRes + All-Intra 双文件自启包]
│   │   ├── README.md                      使用说明、字节规格、离线彩排结果
│   │   ├── build_manifest.json            构建清单与全部 17 站点地址映射
│   │   └── sd_root/                       S9AUTO.BIN (1,520 B) + S9PRMR.DAT (2,928 B)
│   └── sd_playback_fix/                   [高速卡回放秒进 + V60 开机直进 UHS-II 单文件自启包]
│       ├── README.md                      根因分析、补丁机制、验证记录（2026-12-20 真机已验证）
│       ├── build_manifest.json            构建清单与 SHA-256
│       └── sd_root/                       S9AUTO.BIN (1,896 B)
├── 03_osd_firmware_pack/                  [③ 通用多语言 OSD 扩展菜单固件包（最新 B_RC31 / B_RC31_EN 双语，15 档）]
│   ├── README.md                          中英双语索引、语言包选择、SHA-256 记录与手动部署步骤
│   ├── RELEASE_NOTES_B_RC31.md            B_RC31 / B_RC31_EN 中英双语发布说明（含 RC27 → RC31 完整变更日志）
│   ├── S9_0210_B_RC31_EN.zip              B_RC31_EN 英文界面完整包 36,312 B（纯 ASCII，15 档，离线全通过）
│   ├── S9_0210_B_RC31_EN.json             B_RC31_EN 英文版 SHA-256 清单
│   ├── S9_0210_B_RC31.zip                 B_RC31 中文界面完整包 36,171 B（15 档，离线全通过）
│   ├── S9_0210_B_RC31.json                B_RC31 中文版 SHA-256 清单
│   ├── RELEASE_NOTES_B_RC27_EN.md         B_RC27 英文历史发布说明
│   ├── S9_0210_B_RC27_EN.zip              B_RC27_EN 英文旧版回退包 37,267 B（13 档）
│   ├── S9_0210_B_RC27_EN.json             B_RC27_EN 英文旧版 SHA-256 清单
│   ├── S9_0210_B_RC27.zip                 B_RC27 中文旧版回退包 37,145 B（13 档）
│   ├── S9_0210_B_RC27.json                B_RC27 中文旧版 SHA-256 清单
│   ├── previews/                          宣传海报与 Unicorn A64 实跑截图（中/英）
│   └── S9MOD_OSD_最新固件包.zip           历史原档 135,748 B（2026-12-16 中文版基线，保留未改动）
└── 04_osd_developer_docs/                 [④ OSD 开发者文档（2026-12-16 基线镜像：4 份双语核心 + 8 份关联手册）]
    ├── README.md                          文档索引、阅读顺序、上游基线口径与状态说明
    ├── 101_OSD固件开发者手册.md           中文开发者手册 / 101_OSD_Dev_Manual_EN.md
    ├── 102_OSD功能开发模块验证SOP.md      中文验证 SOP / 102_OSD_Dev_SOP_EN.md
    └── 91 / 93 / 94 / 95 / 96 / 98 / 99 / 100  上游关联手册（逐字节镜像）
```

### 分层设计

1. **Flash 持久层（[01_state8_base/README.md](01_state8_base/README.md)）**
   只做一次 8 步 Flash 写入（`install-1..7` + `update-1`，state 0 → state 8），在正常开机链挂接 `HOOK 0x11CA5E4C4` → `WRAPPER 0x11E5AA900` → `LOADER 0x11E5AA400`。写入前自动核验 `DC-S9 / FW 0210` 指纹并实时只读探测当前 Flash 状态（防重刷或中间态撕裂），并在 `finally` 中清零暂存 RAM 与释放串口。
2. **独立 SD 卡功能自启包（[02_sd_autostart_packs/README.md](02_sd_autostart_packs/README.md)）**
   功能补丁留在 SD 卡根目录，随插随用、随拔失效，无需反复擦写 Flash：
   - [prores_alli](02_sd_autostart_packs/prores_alli/README.md)：`S9AUTO.BIN`（1,520 B）+ `S9PRMR.DAT`（2,928 B）双文件包，解锁 ProRes 与 43 项 All-Intra 录像档位。
   - [sd_playback_fix](02_sd_autostart_packs/sd_playback_fix/README.md)：`S9AUTO.BIN`（1,896 B）单文件包，修复 V60 UHS-II / 闪迪 180M 等高速卡拍完回放黑屏卡顿 3~4 秒与冷启首次回放慢（**2026-12-20 DC-S9 2.1 真机已验证**）。
   - [gyro_ibis_logger](02_sd_autostart_packs/gyro_ibis_logger/README.md)：开机安装陀螺仪 + IBIS 记录器，每条视频旁生成 Gyroflow 文件；默认只做内存检查（**真机已验证：内存检查与 `6K30`（1.3 版）、`6KOG` 6K 全开门 29.97p / 23.98p（1.5 版）与 `6K65` 6K 全高 6:5 29.97p（当前 1.7 版，2026-12-23）；其他模式仅离线测试，包括 4K 全开门 59.94p `4KOG60`**）。不可与其他自启包或 OSD 同卡。
3. **通用多语言 OSD 扩展菜单固件包（[03_osd_firmware_pack/README.md](03_osd_firmware_pack/README.md)）**
   当前最新双语言完整包为 **`B_RC31` / `B_RC31_EN`**（均为 15 档，共享 `RC30-stock` `S9MOD.PKG`，完整包含 **`RC27 → RC31` 全部修复与 ARRI LogC3 原生菜单整合**）；旧版 `B_RC27` / `B_RC27_EN`（13 档）保留作回退——不写机身 Flash，不同版本与独立自启包切勿混用：
   - **英文最新包（`B_RC31_EN`，15 档）**：[S9_0210_B_RC31_EN.zip](03_osd_firmware_pack/S9_0210_B_RC31_EN.zip)（`36,312 B`，`S9CORE.BIN` `49,512 B`，纯 ASCII，软余量 `3,736 B` / 硬余量 `16,024 B`，SHA-256 `b3fd5524…d7bea298`）
   - **中文最新包（`B_RC31`，15 档）**：[S9_0210_B_RC31.zip](03_osd_firmware_pack/S9_0210_B_RC31.zip)（`36,171 B`，`S9CORE.BIN` `49,520 B`，软余量 `3,728 B` / 硬余量 `16,016 B`，SHA-256 `d8578111…bd38e10c`）
   - **旧版回退包（`B_RC27_EN` / `B_RC27`，13 档）**：[EN](03_osd_firmware_pack/S9_0210_B_RC27_EN.zip) / [CN](03_osd_firmware_pack/S9_0210_B_RC27.zip)（不含 RC28–RC31 改动）
   - **历史基线原档（2026-12-16 中文版）**：[S9MOD_OSD_最新固件包.zip](03_osd_firmware_pack/S9MOD_OSD_最新固件包.zip)（`135,748 B`，`S9MOD.TXT` 双配置 A/B，保留未改动；据 [102 SOP](04_osd_developer_docs/102_OSD功能开发模块验证SOP.md) 第 11 节，2026-12-16 已由机主确认完成真机验证，现场 JSON 证据待上游补录）。

### `B_RC27` → `B_RC31` 变更摘要

- **`B_RC27_FIX`**：修复冷启动无法开启/自动恢复 ProRes (`S0B FW`)（冷启动 `SCRATCH_MENU` 为 `0xFF`+位翻转，新增 `__indep_cold_menu_stock`；用户已真机确认）。
- **`B_RC28` / `B_RC28_FIX`**：新增 **ARRI LogC3 V3 71Q** 双曲线（`0x0113` K1 标准原厂 / `0x0114` SOFT 实测特化，互斥自动切换，`13 → 15` 档），`S9CORE.BIN` 软余量由 `100 B` 释放至 `3,728 B`，并合入冷启动 ProRes 修复。
- **`RC29`**：原生照片格调菜单整合（重排 `listA` / 动态 `listB` `0x11C902600` / 动态 `listC` `0x11C902800`），ARRI 紧跟 V-Log 之后且加入 MY1–MY10（真机已验证菜单、MY1 与实时 LUT 预览成片）。
- **`RC30`**：清除 P06 两处共享位掩码 bit 37（`0x11C8DC37C`、`0x11C8DC4B8`），修复 `LOGC3` 标记 LUT 跳回 V-Log。
- **`B_RC31`**：修复 ARRI LogC3 开启后无法在 OBS 菜单关闭（新增 `__ps_desc_match_at` 放行指定格调表 16 B 对齐描述符的运行时 `byte +2 ∈ {1,2,4}`），直接复用 `RC30-stock` `S9MOD.PKG`。详单见 [RELEASE_NOTES_B_RC31.md](03_osd_firmware_pack/RELEASE_NOTES_B_RC31.md)。

### 当前通用 OSD（`B_RC31` / `B_RC31_EN`）功能简介

- **RC27 变更**：因真机实测存在**偶发性录制卡死**，已从 `S9MOD.PKG`、`CARRIER_MAP` 与双语菜单中彻底移除 `3K 16:9 120p`（`S15` / `0x010F`），总档位 `14 → 13`（`S9MOD.PKG` `49,136 → 46,056 B`）。
- **四栏多语言多级菜单**：视频模式 / 画质解锁 / 扩展设置 / 系统管理（`VIDEO` / `QUALITY` / `SETUP` / `SYSTEM`），底部说明栏与状态栏随所选语言包完整本地化。
- **方案 B 底栏 `W/P/S` 彩色诊断胶囊**：替换 RC24 不可见的 `1×1` 像素点（`y=631` 净空），页脚 `x=578..814` 直观显示唤醒门 / 图层态 / 恢复动作；十六进制模式下自动隐藏防重叠。
- **默认精简状态 + 真红字告警**：中文版默认 `状态正常`（白）/ `状态异常`（真红 `#D81E28`）；英文版为 `READY`（白）/ `ERROR`（真红 `#D81E28`），「待确认」与「执行中」页脚均保留，支持设置页切回十六进制（前缀 `状态 ` / `ST `）。
- **4 档唤醒键（含 `2xQ` 双击 Q）**：`BACK+Q` / `Q` / `2xBACK` / `2xQ`；`2xQ` 首击 Q 直通原生 QMenu，420 ms 内次击吞键五槽进自建 OSD 扩展菜单。
- **13 档精选 Profile 目录**：10 档视频模式（自动匹配 PAL/NTSC/24Hz 载体，已修 S2 6K 3:2 载体）+ 3 档独立画质解锁（`S0B` ProRes/All-I 菜单、`S1` 视频真 0% 降噪、`S18` 真 14-bit RAW 照片）。
- **内置加固版冷启 SD 回放修复（`__sdfix_tick`）**：以非阻塞协作方式集成 CPU3 Linux 4.19.124 `sdd.ko+0x1DE4` + `dfs@0x412010` 双补丁、UHS-I 清 `bit14` 与 UHS-II 冷启 `IPC 0x50(1)+(0)` 预升档（含释放重试与独立失败状态码）；已移除 `POINTER=LOADER_SUB` 与 96 B 报告，严格隔离 EEPROM 禁区。
- **验证状态**：`B_RC27` 中/英文包均已通过全部离线 Unicorn A64 仿真与静态检查（含纯 ASCII 零汉字泄漏门禁与 `0x010F` 零残留校验），**`B_RC27` 整包待真机实测**（独立单文件 `sd_playback_fix` 已于 2026-12-20 真机验证）。详情与预览图见 [03_osd_firmware_pack/README.md](03_osd_firmware_pack/README.md) 及 [英文说明](03_osd_firmware_pack/RELEASE_NOTES_B_RC27_EN.md)。

### `B_RC27` OSD 使用说明（快速上手）

- **默认唤醒**：**同时按 `BACK + Q`**（电平锁存，单按 `BACK` 或 `Q` 零延迟直通原厂；开窗时按住 `BACK` 会防误关直至松手）。可在「扩展设置 → 唤醒按键」改为 `Q`、`2xBACK` 或 **`2xQ`**（420 ms 内双击 `Q`：首击进原生 QMenu，次击进自建 OSD）；设置跨重启保留。
- **默认入口**：唤醒后直接进入 `VIDEO` / `视频模式` 第 1 项（共 4 栏：视频模式 / 画质解锁 / 扩展设置 / 系统管理）。
- **核心操作**：
  - **上 / 下、前/后拨轮**：移动光标（Level 1）或切换栏目（Level 0），首尾回绕。
  - **左（`LEFT`）**：从列表退回左侧栏，或在侧栏切至上一栏。
  - **右（`RIGHT`）**：从侧栏进入列表；在 `VIDEO` 栏**翻页**（6 项/页）；在 `SETUP` 栏循环切换选项。
  - **`SET`（`OK`）**：视频档 / 画质开关**先暂存不写入**（显示 `PICK`/`已选`，页脚提示 `HALF:OK  OK:UNDO  BACK:EXIT` / `半按快门确认`）；再按同行撤销；在 `SETUP` 栏直接切换偏好。
  - **半按快门**：**确认并提交**暂存变更后关窗（无暂存则直接关窗）。
  - **`BACK` / 全按快门 / `REC`**：**取消暂存（零写入）并立即关窗**。同帧优先级：`全按快门/REC > BACK > 半按快门`。
- **扩展设置默认值**：背景 `DARK`（深色半透）、状态栏 `SHORT`（精简状态：`W/P/S` 胶囊 + `READY`/`ERROR` 或 `状态正常`/`状态异常`，切 `HEX` 可看 8 位码并自动隐藏胶囊）、唤醒 `BACK+Q`、开机自启 `AUTO`（自动加载）。
- **完整按键表、诊断胶囊 `W/P/S` 含义与状态码速查**：见 [03_osd_firmware_pack/README.md](03_osd_firmware_pack/README.md)。

### 开发者文档

[04_osd_developer_docs](04_osd_developer_docs/README.md) 收录 `lumix-s9-end` 工程 **2026-12-16** 维护基线的 4 份中英双语核心 OSD 开发者手册 / 验证 SOP 以及 8 份上游关联手册（共 12 份原档逐字节拷贝）：

- [101_OSD固件开发者手册.md](04_osd_developer_docs/101_OSD固件开发者手册.md) / [English](04_osd_developer_docs/101_OSD_Dev_Manual_EN.md)
- [102_OSD功能开发模块验证SOP.md](04_osd_developer_docs/102_OSD功能开发模块验证SOP.md) / [English](04_osd_developer_docs/102_OSD_Dev_SOP_EN.md)
- 关联手册：[91](04_osd_developer_docs/91_OSD与按键接口契约.md)、[93](04_osd_developer_docs/93_OSD快速迭代工作流.md)、[94](04_osd_developer_docs/94_真机实测交接提示词_DeepSeek.md)、[95](04_osd_developer_docs/95_项目开发总手册.md)、[96](04_osd_developer_docs/96_工程优化路线图.md)、[98](04_osd_developer_docs/98_真机问题采集模板.md)、[99](04_osd_developer_docs/99_功能模块热插拔.md)、[100](04_osd_developer_docs/100_项目结构与文档地图.md)

> 说明：该目录文档对应 2026-12-16 上游基线（彼时为中文 OSD、`S9MOD.TXT`）；最新 `B_RC27` 通用多语言包（EN/CN、`S9MOD.CFG`、13 档精选、4 档唤醒、内置 SD 回放修复）以 [03_osd_firmware_pack/README.md](03_osd_firmware_pack/README.md) 为准。

### 快速开始

#### 1. 一键批处理入口（推荐用于底座刷写与 `prores_alli` 部署）

双击运行，或在终端从仓库根目录执行：

```bat
"./S9_一键刷入工具.bat"
```

非交互命令行模式：

```bat
"./S9_一键刷入工具.bat" --selftest
"./S9_一键刷入工具.bat" --selftest --lang en
"./S9_一键刷入工具.bat" --deploy-sd E:\\
"./S9_一键刷入工具.bat" --lang zh
```

界面语言：默认 `--lang both` 中英双语并列；可切换 `--lang zh` 或 `--lang en`。菜单 `[4]` 目前仅部署 `prores_alli`；`sd_playback_fix` 与 `B_RC26` OSD 包请按下方手动方式复制。

#### 2. 手工离线自检（零串口接触）

```powershell
python -X utf8 "./01_state8_base/archive/state8/tools/verify_archive.py" --quiet
python -X utf8 "./01_state8_base/tools/selftest_base.py"
python -X utf8 "./02_sd_autostart_packs/prores_alli/src/build_pack.py"
python -X utf8 "./02_sd_autostart_packs/prores_alli/tests/test_prores_alli_pack.py"
python -X utf8 "./02_sd_autostart_packs/sd_playback_fix/tests/test_sd_playback_fix_pack.py"
python -X utf8 "./02_sd_autostart_packs/gyro_ibis_logger/tests/test_gyro_ibis_logger_pack.py"
```

#### 3. 部署通用多语言 OSD 固件包（`B_RC27`，手动）

1. 按所需界面语言**任选一个**压缩包解压：[S9_0210_B_RC27_EN.zip](03_osd_firmware_pack/S9_0210_B_RC27_EN.zip)（英文）或 [S9_0210_B_RC27.zip](03_osd_firmware_pack/S9_0210_B_RC27.zip)（中文）。
2. 将包内全部 4 个文件 `S9AUTO.BIN`、`S9CORE.BIN`、`S9MOD.PKG`、`S9MOD.CFG` 复制到 SD 卡根目录；上机前清空旧第三方文件，**勿与** `prores_alli`、独立 `sd_playback_fix/S9AUTO.BIN` 或历史 `S9MOD.TXT` 包混用。
3. 详细哈希、预览图及历史 2026-12-16 基线说明见 [03_osd_firmware_pack/README.md](03_osd_firmware_pack/README.md)。

#### 4. 让 State 8 / SD 补丁生效：拆卸电池 30 秒彻底断电后重启（必读）

Flash 刷到 State 8、并已用菜单 `[5]` 把选择子 `0x9340` 归零之后，**只拨电源开关关机不够**，必须走一次完整冷启动：

1. 拔掉 USB 线。
2. 关机后**拆下电池，静置 30 秒**（彻底断电）。
3. 装回电池，**正常开机**（不要按 Playback + AF-ON + 方向键下 的服务模式三键组合）。

只有经过这次完整冷启动，State 8 的开机链（`HOOK 0x11CA5E4C4` → `WRAPPER 0x11E5AA900` → `LOADER 0x11E5AA400`）才会挂上并加载 SD 卡根目录的 `S9AUTO.BIN` 及其伴随文件（如 `prores_alli` 的 `S9PRMR.DAT`，或 `B_RC26` OSD 包的 `S9CORE.BIN`/`S9MOD.PKG`/`S9MOD.CFG`）。

> 判据：服务模式下 `hookcheck` 显示 `patch-absent` 属正常（钩子只在正常开机时写进 RAM）；判断 Flash 是否到位用 `python -X utf8 build/_install.py --probe-state --port COM3`（三块整块 FNV = `96B33CE6 / 2ACB7521 / AC4B8B05`）。

### 回滚方案

- **瞬时停用功能（推荐第一步）**：关机 → 拔出 SD 卡（或删去卡根目录对应的自启包/OSD 文件）→ **拆下电池静置 30 秒彻底断电** → 装回电池正常开机。所有内存补丁自动消失，相机完全回到原厂行为。
- **彻底还原 Flash 到原厂 State 0**：使用 [S9_一键刷入工具.bat](S9_一键刷入工具.bat) 选 `[6]`（自动实测当前 State 并断点续传卸载），或在 `01_state8_base/` 下运行 `python -X utf8 build/_install.py --chain uninstall --resume --verify --port COM3`，随后执行 `tools/exit_service.py --port COM3`。卸载后会复读三块 FNV 核验 State 0。
- **安装断点续传**：菜单 `[3]` 会先只读实测当前 Flash State：State 0 全新刷入；State 1..7 自动续刷至 State 8；State 8 直接提示已完成。

### 安全红线

- 严禁写入 EEPROM 禁区 `0x10F810000..0x10F9163FF`（所有补丁站点已自动校验隔离）。
- 严禁覆写原厂 wrapper 控制块 `0x11E5AAA00` 及服务模式非零区 `0x11E5B4000..0x11E5B6000`。
- 写入前先校验 `DC-S9 / FW 0210` 与全站点预检；任何不符零字节写入并安全退出。

---

## English

**Latent Venus** is a LUMIX DC-S9 (FW 0210) / Venus Engine firmware research project. The name comes from the photographic **latent image** — capabilities that already exist inside the camera, waiting to be developed.

> **Sibling project**: [lumix-s9-mod](https://github.com/wlxz-v/lumix-s9-mod) focuses on **100% RAM-only runtime firmware modulation** (ProRes / All-Intra unlocks, true 0% noise reduction and sharpening, custom sensor readout modes, and more). This repository, **latent-venus**, covers the **persistent State 8 flash base, standalone SD-card autostart packs, and the universal multi-language OSD extended-menu firmware pack (English / Chinese language packs)**.

### Portability

This repository contains **no absolute paths**. Every document link, command and build entry is relative to the **repository root**; clone it to any drive or directory on Windows, macOS or Linux and run the commands unchanged. If your shell needs an explicit working directory, `cd` to the repository root first.

The repository bundles the **persistent State 8 flash base**, **SD-card autostart packs** (`prores_alli` and `sd_playback_fix`), the **universal multi-language OSD extended-menu firmware pack** (`B_RC26` English & Chinese editions), and mirrored **OSD developer docs**, together with the Windows launcher [S9_一键刷入工具.bat](S9_一键刷入工具.bat) (bilingual Chinese/English interactive UI).

### Layout

```text
latent-venus/                              [Repository root]
├── README.md                              This overview (Chinese + English)
├── README_EN.md                           Standalone English overview
├── S9_一键刷入工具.bat                     Thin pure-ASCII Windows launcher (self-test / probe / flash / SD deploy / uninstall)
├── 01_state8_base/                        [1. State 8 persistent flash base, with all dependencies]
│   ├── README.md                          Base inventory, offline verification, flash / rollback commands
│   ├── archive/                           state8 270/270 offline proof archive + authoritative loader/wrapper bytes
│   ├── build/                             _install.py / _fnv8.py / _flashprobe.py / S9PERS.BIN / 7-sector state0 backup
│   ├── data/                              flash_layout.json
│   ├── kit/                               Full kit.s9mod runtime and simulation toolkit
│   ├── res/                               16 persistent-step blobs + loader/wrapper
│   ├── tools/                             s9_tool.py (bilingual menu) / selftest_base.py / exit_service.py
│   └── s9.py                              CLI entry (hookcheck)
├── 02_sd_autostart_packs/                 [2. Standalone SD-card autostart packs]
│   ├── README.md                          Pack index and third-level pack specification
│   ├── gyro_ibis_logger/                  [Gyro + IBIS logger pack, 6K30 camera-tested]
│   │   ├── README.md                      Usage, camera test plan, recovery
│   │   ├── build_manifest.json            Build manifest, pinned upstream commit and SHA-256
│   │   └── sd_root/                       S9AUTO.BIN (1,380 B) + S9GYRO.DAT (31,744 B) + S9GYRO.CFG
│   ├── prores_alli/                       [ProRes + All-Intra two-file pack]
│   │   ├── README.md                      Usage, byte layout, offline rehearsal results
│   │   ├── build_manifest.json            Build manifest and all 17 patch-site addresses
│   │   └── sd_root/                       S9AUTO.BIN (1,520 B) + S9PRMR.DAT (2,928 B)
│   └── sd_playback_fix/                   [Fast-card instant playback + V60 cold-boot UHS-II pack]
│       ├── README.md                      Root cause, patch mechanism, real-device verified 2026-12-20
│       ├── build_manifest.json            Build manifest and SHA-256
│       └── sd_root/                       S9AUTO.BIN (1,896 B)
├── 03_osd_firmware_pack/                  [3. Universal multi-language OSD extended-menu firmware pack (EN / CN)]
│   ├── README.md                          Bilingual index, language-pack selector, SHA-256 & deployment steps
│   ├── RELEASE_NOTES_B_RC27_EN.md         Detailed English release notes for B_RC27
│   ├── S9_0210_B_RC27_EN.zip              B_RC27 English UI pack, 37,267 B (pure ASCII, offline verified)
│   ├── S9_0210_B_RC27_EN.json             SHA-256 manifest (EN)
│   ├── S9_0210_B_RC27.zip                 B_RC27 Chinese UI pack, 37,145 B (offline verified)
│   ├── S9_0210_B_RC27.json                SHA-256 manifest (CN)
│   ├── previews/                          Promo posters & real Unicorn A64 screenshots (EN / CN)
│   └── S9MOD_OSD_最新固件包.zip           Legacy 2026-12-16 Chinese baseline archive (135,748 B, unchanged)
└── 04_osd_developer_docs/                 [4. OSD developer docs (2026-12-16 baseline mirror: 4 bilingual core + 8 manuals)]
    ├── README.md                          Document index, reading order, upstream baselines and status notes
    ├── 101_OSD固件开发者手册.md / 101_OSD_Dev_Manual_EN.md
    ├── 102_OSD功能开发模块验证SOP.md / 102_OSD_Dev_SOP_EN.md
    └── 91 / 93 / 94 / 95 / 96 / 98 / 99 / 100  Referenced upstream manuals (byte-identical)
```

### Design overview

1. **Persistent flash layer ([01_state8_base/README.md](01_state8_base/README.md))** — a one-time 8-step flash write (`install-1..7` + `update-1`, state 0 → state 8) hooks the normal boot chain `HOOK 0x11CA5E4C4` → `WRAPPER 0x11E5AA900` → `LOADER 0x11E5AA400`. Before writing it verifies the `DC-S9 / FW 0210` fingerprint and probes the current flash state read-only; a `finally` block wipes scratch RAM and releases the serial port.
2. **Standalone SD-card autostart packs ([02_sd_autostart_packs/README.md](02_sd_autostart_packs/README.md))** — feature patches live in the SD card root: insert to enable, remove to disable, with no repeated flash writes:
   - [prores_alli](02_sd_autostart_packs/prores_alli/README.md): two-file pack (`S9AUTO.BIN` 1,520 B + `S9PRMR.DAT` 2,928 B) unlocking ProRes and 43 All-Intra video modes.
   - [sd_playback_fix](02_sd_autostart_packs/sd_playback_fix/README.md): single-file pack (`S9AUTO.BIN` 1,896 B) eliminating the 3–4 s black-screen playback stall on V60 UHS-II / SanDisk 180M UHS-I cards (**real-device verified on DC-S9 FW 2.1 on 2026-12-20**).
   - [gyro_ibis_logger](02_sd_autostart_packs/gyro_ibis_logger/README.md): installs the gyro + IBIS logger at power-on and writes Gyroflow files next to each clip; by default it only runs a memory check (**camera-tested: memory check and `6K30` with version 1.3, `6KOG`, 6K open gate 29.97p / 23.98p, with 1.5, and `6K65`, 6K full height 6:5 at 29.97p, with the current version 1.7 on 2026-12-23; other modes, including `4KOG60` for 4K open gate 59.94p, offline tests only**). Cannot share a card with the other packs or the OSD.
3. **Universal multi-language OSD extended-menu firmware pack ([03_osd_firmware_pack/README.md](03_osd_firmware_pack/README.md))** — **`B_RC27`** (**removed `3K 16:9 120p` / `0x010F` due to intermittent recording freeze**) ships the same extended OSD engine and `S9MOD.PKG` / `S9AUTO.BIN` / `S9MOD.CFG` payloads across languages; **pick your preferred language archive and copy its 4 files to the SD card root** (zero Flash writes; never mix language packs or standalone packs):
   - **English UI**: [S9_0210_B_RC27_EN.zip](03_osd_firmware_pack/S9_0210_B_RC27_EN.zip) (`37,267 B`, `S9CORE.BIN` `53,124 B`, `124 B` soft / `12,412 B` hard headroom, pure-ASCII string pool, SHA-256 `07084773…15d81c8`).
   - **Chinese UI**: [S9_0210_B_RC27.zip](03_osd_firmware_pack/S9_0210_B_RC27.zip) (`37,145 B`, `S9CORE.BIN` `53,148 B`, `100 B` soft / `12,388 B` hard headroom, SHA-256 `33fc08bb…d443794`).
   - **Legacy baseline (2026-12-16, Chinese-only)**: [S9MOD_OSD_最新固件包.zip](03_osd_firmware_pack/S9MOD_OSD_最新固件包.zip) (`135,748 B`, `S9MOD.TXT`, Config A/B, preserved unmodified; owner-confirmed on-camera 2026-12-16 per section 11 of [102 SOP](04_osd_developer_docs/102_OSD_Dev_SOP_EN.md), field JSON evidence pending upstream).

### Current Universal OSD (`B_RC27`) Highlights

- **RC27 fix**: removed `3K 16:9 120p` (`S15` / `0x010F`) due to an **intermittent recording freeze** on real camera — `S9MOD.PKG` repacked canonically (`49,136 → 46,056 B`, `14 → 13` profiles), `CARRIER_MAP` & UI catalogs updated.
- **Four-tab multi-language menu**: Video Mode / Quality Unlocks / Extended Setup / System & Reset (`VIDEO` / `QUALITY` / `SETUP` / `SYSTEM`), fully localized per selected language pack.
- **Option B footer `W/P/S` diagnostic capsule**: replaces RC24's invisible `1×1` dots at `y=631` with a color-coded capsule (`x=578..814, y=591..622`); auto-hidden in hex mode.
- **Compact status default & true red alert**: defaults to `READY` / `ERROR` (EN) or `状态正常` / `状态异常` (CN), true red `#D81E28` on error, retained on confirm/running footers; toggleable back to hex (`ST ` / `状态 `).
- **Four wake-key modes (incl. `2xQ`)**: `BACK+Q` / `Q` / `2xBACK` / `2xQ`; on `2xQ`, the 1st `Q` enters native QMenu and a 2nd `Q` within 420 ms swallows `Q` across all 5 slots to enter the custom OSD menu.
- **Curated 13-profile catalog**: 10 video modes (auto PAL/NTSC/24Hz carrier selection; S2 6K 3:2 carriers fixed) + 3 independent quality unlocks (`S0B` ProRes/All-I menu, `S1` video zero-NR, `S18` true 14-bit RAW photo).
- **Integrated hardened cold-boot SD playback fix (`__sdfix_tick`)**: non-blocking cooperative CPU3 Linux 4.19.124 `sdd.ko+0x1DE4` + `dfs@0x412010` patches, UHS-I stale `bit14` clear, and UHS-II cold-boot `IPC 0x50(1)+(0)` pre-upgrade with release retry; `POINTER=LOADER_SUB` & 96 B report removed; EEPROM isolated.
- **Verification status**: both `B_RC27_EN` and `B_RC27` pass all offline Unicorn A64 emulations and static checks (including the pure-ASCII zero-CJK guard on EN and zero residual `0x010F` checks); **on-camera verification of the integrated `B_RC27` packs is pending** (standalone `sd_playback_fix` was real-device verified 2026-12-20). See [03_osd_firmware_pack/README.md](03_osd_firmware_pack/README.md), [RELEASE_NOTES_B_RC27_EN.md](03_osd_firmware_pack/RELEASE_NOTES_B_RC27_EN.md), and [README_EN.md](README_EN.md).

### `B_RC27` OSD Quick Usage Guide

- **Default wake**: press **`BACK + Q` together** (level-latched; single `BACK` or `Q` passes straight through to stock firmware, and holding `BACK` across open won't trigger instant close). Switchable under `SETUP → WAKE KEY` to `Q`, `2xBACK`, or **`2xQ`** (double-tap `Q` within 420 ms: 1st tap opens native QMenu, 2nd tap opens the custom OSD); persisted across reboots.
- **Opens at**: `VIDEO` tab, row 0 (4 tabs total: `VIDEO` / `QUALITY` / `SETUP` / `SYSTEM`).
- **Controls**:
  - **UP / DOWN, Rear & Front Dials**: move cursor (Level 1) or switch tabs (Level 0), wrap-around.
  - **LEFT**: return to sidebar (Level 0) from list, or previous tab at Level 0.
  - **RIGHT**: enter list from sidebar; flip pages on `VIDEO` (6 rows/page); cycle option on `SETUP`.
  - **`SET` (`OK`)**: on `VIDEO`/`QUALITY`, **stages only** (zero RAM write, shows `PICK` badge + `HALF:OK  OK:UNDO  BACK:EXIT`); press again on same row to undo. On `SETUP`, cycles preference immediately.
  - **Half-press Shutter**: **confirms & commits** the staged change and closes (or just closes if nothing staged).
  - **`BACK` / Full Shutter / `REC`**: **cancels without writing** and closes immediately. Same-tick priority: **`FULL SHUTTER / REC` > `BACK` > `HALF SHUTTER`**.
- **Setup defaults**: `BG STYLE = DARK`, `STATUS BAR = SHORT` (`W/P/S` capsule + `READY`/`ERROR`; switch to `HEX` to hide capsule and show 8-digit code), `WAKE KEY = BACK+Q`, `AUTO LOAD = AUTO`.
- **Full button map, `W/P/S` capsule legend & status codes**: see [03_osd_firmware_pack/README.md](03_osd_firmware_pack/README.md) and [RELEASE_NOTES_B_RC27_EN.md](03_osd_firmware_pack/RELEASE_NOTES_B_RC27_EN.md).

### Developer documentation

[04_osd_developer_docs](04_osd_developer_docs/README.md) mirrors 12 upstream originals from the `lumix-s9-end` **2026-12-16** baseline (4 core bilingual docs + 8 referenced manuals). That baseline predates the multi-language `B_RC26` packs (`S9MOD.CFG`, 14 profiles, 4 wake keys, integrated SD playback fix); for the current packages, refer to [03_osd_firmware_pack/README.md](03_osd_firmware_pack/README.md).

### Quick start

#### 1. One-click launcher (State 8 base & `prores_alli` deployment)

```bat
"./S9_一键刷入工具.bat" --selftest --lang en
```

Menu `[4]` deploys only `prores_alli`; deploy `sd_playback_fix` and `B_RC26` / `B_RC26_EN` manually as below.

#### 2. Manual offline self-test (no serial traffic)

```powershell
python -X utf8 "./01_state8_base/archive/state8/tools/verify_archive.py" --quiet
python -X utf8 "./01_state8_base/tools/selftest_base.py"
python -X utf8 "./02_sd_autostart_packs/prores_alli/src/build_pack.py"
python -X utf8 "./02_sd_autostart_packs/prores_alli/tests/test_prores_alli_pack.py"
python -X utf8 "./02_sd_autostart_packs/sd_playback_fix/tests/test_sd_playback_fix_pack.py"
python -X utf8 "./02_sd_autostart_packs/gyro_ibis_logger/tests/test_gyro_ibis_logger_pack.py"
```

#### 3. Deploy the universal multi-language OSD pack (`B_RC27`, manual)

1. Extract **one** language archive: [S9_0210_B_RC27_EN.zip](03_osd_firmware_pack/S9_0210_B_RC27_EN.zip) (English UI) **or** [S9_0210_B_RC27.zip](03_osd_firmware_pack/S9_0210_B_RC27.zip) (Chinese UI).
2. Copy all four files (`S9AUTO.BIN`, `S9CORE.BIN`, `S9MOD.PKG`, `S9MOD.CFG`) to the SD card root. Clear old third-party files first; **do not** mix languages or combine with `prores_alli`, standalone `sd_playback_fix/S9AUTO.BIN`, or legacy `S9MOD.TXT` packs.
3. See [03_osd_firmware_pack/README.md](03_osd_firmware_pack/README.md) for checksums, previews and legacy 2026-12-16 baseline notes.

#### 4. Make State 8 / SD patches take effect: remove the battery for 30 seconds (required)

1. Unplug USB.
2. Power off, **remove the battery and wait 30 seconds** (full power loss).
3. Reinstall the battery and **boot normally** (do not press the Service Mode three-key combo Playback + AF-ON + Down).

Only after that full cold boot does the State 8 boot chain (`HOOK 0x11CA5E4C4` → `WRAPPER 0x11E5AA900` → `LOADER 0x11E5AA400`) attach and read `S9AUTO.BIN` and its companion files (such as `prores_alli`'s `S9PRMR.DAT` or `B_RC26`'s `S9CORE.BIN`/`S9MOD.PKG`/`S9MOD.CFG`) from the SD card root.

### Rollback

- **Temporarily disable features**: power off → remove the SD card (or delete the pack files from the card root) → **remove the battery and wait 30 seconds** → boot normally. All RAM patches disappear and the camera returns to stock behaviour.
- **Fully restore stock State 0**: run [S9_一键刷入工具.bat](S9_一键刷入工具.bat) menu `[6]` (or `python -X utf8 build/_install.py --chain uninstall --resume --verify --port COM3` under `01_state8_base/`, then `tools/exit_service.py --port COM3`).

### Hard safety boundaries

- Never write the EEPROM forbidden range `0x10F810000..0x10F9163FF` (all patch sites are automatically checked and isolated).
- Never overwrite the stock wrapper control block `0x11E5AAA00` or the Service Mode non-zero range `0x11E5B4000..0x11E5B6000`.
- Verify `DC-S9 / FW 0210` and all patch-site preflight checks before writing; on any mismatch, write zero bytes and exit safely.
