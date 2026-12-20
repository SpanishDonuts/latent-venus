# latent-venus — DC-S9 FW 0210 · State 8 持久化底座 + SD 卡自启包 + 中文 OSD 扩展菜单

> **Latent Venus** 是一个 LUMIX DC-S9（FW 0210）/ Venus Engine 固件研究项目。名字取自摄影中的「潜影」（latent image）——能力早已存在于机器之中，只是等待显影。

[中文](#中文) · [English](#english) · [Standalone English Edition (README_EN.md)](README_EN.md) · [B_RC26 Release Notes](03_osd_firmware_pack/RELEASE_NOTES_B_RC26_EN.md)

![Latent Venus B_RC26 Hero Banner](03_osd_firmware_pack/previews/promo_en_16x9.png)

## 中文

> **兄弟项目**：[lumix-s9-mod](https://github.com/wlxz-v/lumix-s9-mod) 专注 **100% RAM-only 运行期固件调制**（ProRes / All-Intra 解锁、真 0% 降噪与锐化、自定义传感器读出模式等）；本仓库 **latent-venus** 负责 **Flash State 8 持久化底座、SD 卡自启包、最新中文 OSD 扩展菜单固件包**。两个仓库同属 LUMIX S9 / Venus Engine 固件研究体系，是分工互补的兄弟项目。

### 可移植性约定

仓库内**不含任何绝对路径**。所有文档链接、命令示例、构建入口均以**仓库根目录**为基准，clone 到任意位置（Windows / macOS / Linux，任意盘符与目录名）后按原样执行即可。若环境需要显式工作目录，先 `cd` 到仓库根，再运行下文命令。

本仓库把「Flash State 8 常态化引导底座」「SD 卡双文件自启功能包」「最新中文 OSD 扩展菜单固件包」封装在同一目录树下，不依赖外部仓库运行时路径，并附带 Windows 一键入口 [S9_一键刷入工具.bat](S9_一键刷入工具.bat)（交互界面中英双语）。

### 目录结构

```text
latent-venus/                              [根目录：总项目]
├── README.md                              本总览（中英双语）
├── S9_一键刷入工具.bat                     Windows 纯 ASCII 瘦启动器（自检 / 探测 / 刷入 / SD 部署 / 卸载）
├── 01_state8_base/                        [① State 8 Flash 持久化底座（全依赖独立备份）]
│   ├── README.md                          底座清单、离线验证与刷写/回滚命令
│   ├── archive/                           state8 270/270 离线自证归档 + loader/wrapper 权威字节
│   ├── build/                             _install.py / _fnv8.py / _flashprobe.py / S9PERS.BIN / 7 扇区 state0 备份
│   ├── data/                              flash_layout.json / address_map.json
│   ├── kit/                               完整 kit.s9mod 运行与仿真工具包
│   ├── res/                               18 份持久化步骤 blob + loader/wrapper + 规格描述
│   ├── tools/                             s9_tool.py（中英双语菜单主程序）/ selftest_base.py / exit_service.py
│   └── s9.py                              CLI 入口（hookcheck 等）
├── 02_sd_autostart_packs/                 [② SD 卡功能自启包总目录]
│   ├── README.md                          功能包索引与三级功能包开发规范
│   └── prores_alli/                       [三级：ProRes + All-Intra 全套双文件自启包]
│       ├── README.md                      使用说明、字节规格、离线彩排结果与 UNCERTAIN 清单
│       ├── build_manifest.json            构建清单与全部 17 站点地址映射
│       ├── sd_root/                       复制到相机 SD 卡根目录的两个文件
│       │   ├── S9AUTO.BIN                 1520 B（S9C1 自启加载器 + 补丁引擎）
│       │   └── S9PRMR.DAT                 2928 B（PMR1 格式 5 门禁 + 12 指针 + 2 张表载荷）
│       ├── spec/                          pinned 上游规格与原始表二进制
│       ├── src/                           format_spec.py / s9auto_prores_alli.py / build_pack.py
│       └── tests/                         test_prores_alli_pack.py（11 组全链 ARM64 彩排验证）
├── 03_osd_firmware_pack/                  [③ 最新 S9 扩展菜单（中文 OSD）固件包]
│   ├── README.md                          中英双语索引、SHA-256 记录与手动部署步骤
│   └── S9MOD_OSD_最新固件包.zip           上游原档 135,748 B（2026-12-16 19:53，未改包内字节）
└── 04_osd_developer_docs/                 [④ OSD 开发者文档（4 份中英双语核心 + 8 份关联手册）]
    ├── README.md                          文档索引、阅读顺序、上游口径与状态说明
    ├── 101_OSD固件开发者手册.md           中文开发者手册：架构、代码地图、双渲染器、门禁与排障
    ├── 101_OSD_Dev_Manual_EN.md           English developer manual
    ├── 102_OSD功能开发模块验证SOP.md      中文功能开发与模块验证 SOP
    ├── 102_OSD_Dev_SOP_EN.md              English development and verification SOP
    ├── 91_OSD与按键接口契约.md            关联手册 · 图层/按键/M3 接口契约
    ├── 93_OSD快速迭代工作流.md            关联手册 · 声明式 UI、watch、金标准
    ├── 94_真机实测交接提示词_DeepSeek.md  关联手册 · 真机分阶段测试与交接
    ├── 95_项目开发总手册.md               关联手册 · 架构/流程/门禁主入口
    ├── 96_工程优化路线图.md               关联手册 · 耗时基线与 P0–P3
    ├── 98_真机问题采集模板.md             关联手册 · 一题一 JSON 证据采集
    ├── 99_功能模块热插拔.md               关联手册 · 离线 Profile 增删边界
    └── 100_项目结构与文档地图.md          关联手册 · 目录职责/kit 模块/阅读顺序
```

### 分层设计

1. **Flash 持久层（[01_state8_base/README.md](01_state8_base/README.md)）**
   只做一次 8 步 Flash 写入（`install-1..7` + `update-1`，state 0 → state 8），在正常开机链挂接 `HOOK 0x11CA5E4C4` → `WRAPPER 0x11E5AA900` → `LOADER 0x11E5AA400`。写入前自动核验 `DC-S9 / FW 0210` 指纹并实时只读探测当前 Flash 状态（防重刷或中间态撕裂），并在 `finally` 中清零暂存 RAM 与释放串口。
2. **SD 功能自启包（[02_sd_autostart_packs/README.md](02_sd_autostart_packs/README.md)）**
   功能补丁留在 SD 卡根目录，随插随用、随拔失效，无需反复擦写 Flash。以 [prores_alli](02_sd_autostart_packs/prores_alli/README.md) 为例，采用 `S9AUTO.BIN`（引导体，1520 B）+ `S9PRMR.DAT`（数据与站点载荷，2928 B）双文件架构，通过固件 `ALLOC(0x11CA5EEE0)` 动态申请 `0x1000` 字节堆内存，避开服务模式实测非空的 `0x11E5B4000..0x11E5B6000` 区间及原厂控制块 `0x11E5AAA00`。
3. **中文 OSD 扩展菜单固件包（[03_osd_firmware_pack/README.md](03_osd_firmware_pack/README.md)）**
   来自 `lumix-s9-end` 工程 2026-12-16 19:53 的最新原档。两套卡配置任选其一，把对应目录的 4 个文件（`S9AUTO.BIN` / `S9CORE.BIN` / `S9MOD.PKG` / `S9MOD.TXT`）复制到 SD 卡根目录：配置 A 默认热键 `Q` 唤醒，配置 B 菜单/覆盖层常驻。固件基线为 0210 的 Stage 1 镜像，**不写机身 Flash**。离线门禁与彩排全部通过；据 [102 SOP](04_osd_developer_docs/102_OSD功能开发模块验证SOP.md) 第 11 节，2026-12-16 真机验证已由机主确认完成（`--osd 1` 实机验收与运行时热插拔回卡记为已验证；现场报告 JSON / 证据 manifest 尚待上游补录）。包内 SHA-256、预览与注意项详见该目录双语 README。该包请手动部署；一键工具 `[4]` 目前只部署 `prores_alli`，二者不要混用文件。

### 最新更新：`B_RC26` 中英文双版（[中文版](03_osd_firmware_pack/S9_0210_B_RC26.zip) / [English UI](03_osd_firmware_pack/S9_0210_B_RC26_EN.zip)）

- **方案 B 底栏 `W/P/S` 彩色诊断胶囊**：替换 RC24 不可见的 `1×1` 像素点（`y=631` 净空），页脚 `x=578..814` 直观显示唤醒门 / 图层态 / 恢复动作；十六进制模式下自动隐藏防重叠。
- **默认精简状态 + 真红字告警**：中文版右下默认 `状态正常`（白）/ `状态异常`（真红 `#D81E28`）；英文版为 `READY`（白）/ `ERROR`（真红 `#D81E28`），「待确认」与「执行中」页脚均保留，支持设置页切回十六进制。
- **新增双击 Q 唤醒（`2xQ`）**：首击 Q 进入原生 QMenu，420 ms 内次击吞键五槽进自建 OBS（共 4 档：`BACK+Q` / `Q` / `2xBACK` / `2xQ`）。
- **加固冷启 SD 回放修复（`__sdfix_tick`）**：集成 CPU3 Linux `sdd.ko+0x1DE4` + `dfs@0x412010` 双补丁、UHS-I 清 `bit14` 与 UHS-II 冷启 `IPC 0x50(1)+(0)` 预升档（含释放重试与独立失败状态码）；已移除 `POINTER=LOADER_SUB` 与 96 B 报告，严格隔离 EEPROM 禁区。
- **全英文界面版（`S9_0210_B_RC26_EN.zip`）**：纯 ASCII 字符串池编译（零汉字字节泄漏），全部标签、页眉、侧栏、开关徽章、页脚提示、系统页与十六进制前缀（`ST `）均已英文化。
- **校验与状态**：
  - 中文版 `S9_0210_B_RC26.zip`：`S9CORE.BIN` `53,232 B`（软余量 `16 B` / 硬余量 `12,304 B`），zip SHA-256 `738ed165…fa72fda5`。
  - 英文版 `S9_0210_B_RC26_EN.zip`：`S9CORE.BIN` `53,204 B`（软余量 `44 B` / 硬余量 `12,332 B`），zip SHA-256 `22291a80…176cd3895`。
  - 全部离线 Unicorn 仿真与静态检查通过，**待真机实测**。详情与预览图见 [03_osd_firmware_pack/README.md](03_osd_firmware_pack/README.md) 及 [英文说明](03_osd_firmware_pack/RELEASE_NOTES_B_RC26_EN.md)。

### 最新 OSD 功能简介

[03_osd_firmware_pack](03_osd_firmware_pack/README.md) 收录的最新中文 OSD 固件包（2026-12-16 19:53）把扩展能力集中到一套相机内中文菜单界面：

- **四栏中文多级菜单**：视频模式 / 画质解锁 / 扩展设置 / 系统管理，带底部中文说明栏。
- **17 档 profile 目录**：14 个视频档 + 3 个增强档，全部通过离线 PLAN 检查。
- **6 档菜单唤醒键**：`DISP+Q` / 长按 `Q` / 长按 `LUT` / `AF-ON+Q` / 长按 `DISP` / 回放+`DISP`。
- **系统管理页**：一键还原原厂、关闭扩展菜单、目标固件版本 0210、已加载配置数、只读免责声明。
- **两套 SD 卡配置**：配置 A 默认热键 `Q` 唤醒；配置 B 菜单/覆盖层常驻。固件基线 0210，Stage 1 镜像，不写机身 Flash；离线门禁与彩排全部通过，2026-12-16 真机验证已由机主确认完成（`--osd 1` 实机验收与运行时热插拔回卡记为已验证；现场报告 JSON / 证据 manifest 尚待上游补录）。

### 开发者文档

[04_osd_developer_docs](04_osd_developer_docs/README.md) 同步收录 `lumix-s9-end` 工程 **2026-12-16** 维护基线的四份中英双语核心 OSD 开发者手册 / 验证 SOP，以及它们直接引用的八份上游关联手册（共 12 份原档），供后续开发者直接参考：

- [101_OSD固件开发者手册.md](04_osd_developer_docs/101_OSD固件开发者手册.md) / [English](04_osd_developer_docs/101_OSD_Dev_Manual_EN.md)：项目定位与六条铁律、架构总览、代码地图、声明式 `data/osd_ui.json`、主机/机内双渲染器、状态机与持久化、Profile 与补丁数据、质量门、构建产物、排障手册与经验教训。
- [102_OSD功能开发模块验证SOP.md](04_osd_developer_docs/102_OSD功能开发模块验证SOP.md) / [English](04_osd_developer_docs/102_OSD_Dev_SOP_EN.md)：L0–L3 三条开发路径、按改动级别执行的分级离线门禁、金标准与哈希纪律、收尾交付、真机验证流程、失败分流与当前验证边界。
- 关联手册：[91 OSD与按键接口契约](04_osd_developer_docs/91_OSD与按键接口契约.md)、[93 OSD快速迭代工作流](04_osd_developer_docs/93_OSD快速迭代工作流.md)、[94 真机实测交接提示词](04_osd_developer_docs/94_真机实测交接提示词_DeepSeek.md)、[95 项目开发总手册](04_osd_developer_docs/95_项目开发总手册.md)、[96 工程优化路线图](04_osd_developer_docs/96_工程优化路线图.md)、[98 真机问题采集模板](04_osd_developer_docs/98_真机问题采集模板.md)、[99 功能模块热插拔](04_osd_developer_docs/99_功能模块热插拔.md)、[100 项目结构与文档地图](04_osd_developer_docs/100_项目结构与文档地图.md)：覆盖 M3 接口契约、声明式 UI 迭代、真机分阶段验证、架构与流程、优化路线、问题采集、热插拔边界和目录地图。
- 上述 12 份均为上游原档逐字节拷贝，101/102 引用的 91/93/94/95/96/98/99/100 现在可在同目录直接打开。文档仍面向 `lumix-s9-end` 完整源码树；继续指向源码/数据或未收录历史/专项文档（如 `00`/`90`/`97`/`48`/`49`/`49a`/`history/`）的链接，以及各文档不同维护基线的口径差异，请按 [开发者文档索引](04_osd_developer_docs/README.md) 的说明对照本地检出目录使用。

### 快速开始

#### 1. 一键批处理入口（推荐）

双击运行，或在终端从仓库根目录执行：

```bat
"./S9_一键刷入工具.bat"
```

非交互命令行模式（可用于自动检验或脚本部署）：

```bat
"./S9_一键刷入工具.bat" --selftest
"./S9_一键刷入工具.bat" --selftest --lang en
"./S9_一键刷入工具.bat" --deploy-sd E:\\
"./S9_一键刷入工具.bat" --lang zh
```

界面语言：默认 `--lang both` 中英双语并列；`--lang zh` 仅中文；`--lang en` 仅英文。也可直接运行 `python -X utf8 01_state8_base/tools/s9_tool.py --lang en`。

菜单支持：`[1]` 离线全套自检（270 + 62 + 11）、`[2]` 串口只读状态探测（`hookcheck` + `--probe-state`）、`[3]` 刷入 State 8 底座（需输入 `YES` 确认，含起始态护栏与逐块 FNV 验证）、`[4]` `prores_alli` 双文件部署及 SHA-256 核验、`[5]` 清除 `0x9340` 退出服务模式、`[6]` 完整卸载回 State 0（需输入 `UNINSTALL`）、`[7]` 串口扫描切换、`[8]` 重建严格/可选 `prores_alli` 包。

> **实现说明**：`.bat` 只做纯 ASCII 薄启动（`chcp 65001` + 探测 Python + 转发 `%*`），避免 cmd.exe 解析 UTF-8 多字节行时错位切行；全部界面与交互在 [01_state8_base/tools/s9_tool.py](01_state8_base/tools/s9_tool.py)。菜单、说明、提示与确认提示均为中英双语，默认并列显示，可用 `--lang` 切换。底层 Python 引擎自身日志保持原有输出。

#### 2. 手工离线自检（零串口接触）

```powershell
python -X utf8 "./01_state8_base/archive/state8/tools/verify_archive.py" --quiet
python -X utf8 "./01_state8_base/tools/selftest_base.py"
python -X utf8 "./02_sd_autostart_packs/prores_alli/src/build_pack.py"
python -X utf8 "./02_sd_autostart_packs/prores_alli/tests/test_prores_alli_pack.py"
```

#### 3. 部署最新 OSD 固件包（手动）

1. 解压 [03_osd_firmware_pack/S9MOD_OSD_最新固件包.zip](03_osd_firmware_pack/S9MOD_OSD_最新固件包.zip)。
2. 在 `S9MOD_OSD/卡配置A_热键Q默认/` 与 `S9MOD_OSD/卡配置B_OSD开启/` 中任选一套。
3. 将所选目录内 4 个文件 `S9AUTO.BIN`、`S9CORE.BIN`、`S9MOD.PKG`、`S9MOD.TXT` 复制到 SD 卡根目录；上机前清空旧第三方文件，勿与 `prores_alli` 混用。
4. 详细双语说明、文件哈希、真机验证状态与注意事项见 [03_osd_firmware_pack/README.md](03_osd_firmware_pack/README.md)。

#### 4. 让 State 8 / SD 补丁生效：拆卸电池 30 秒彻底断电后重启（必读）

Flash 刷到 State 8、并已用菜单 `[5]` 把选择子 `0x9340` 归零之后，**只拨电源开关关机不够**，必须走一次完整冷启动：

1. 拔掉 USB 线。
2. 关机后**拆下电池，静置 30 秒**（彻底断电）。
3. 装回电池，**正常开机**（不要按 Playback + AF-ON + 方向键下 的服务模式三键组合）。

只有经过「拆卸电池 30 秒彻底断电」这一次完整冷启动，State 8 的开机链（`HOOK 0x11CA5E4C4` → `WRAPPER 0x11E5AA900` → `LOADER 0x11E5AA400`）才会真正挂上，SD 卡根目录的 `S9AUTO.BIN` / `S9PRMR.DAT` 才会被读取，补丁才生效。

> 判据：服务模式下 `hookcheck` 仍显示 `patch-absent` 属正常（钩子由 Flash 补丁在正常开机时才写进 RAM）；判断 Flash 是否到位用 `python -X utf8 build/_install.py --probe-state --port COM3`（三块整块 FNV = `96B33CE6 / 2ACB7521 / AC4B8B05`）。

### 回滚方案

- **瞬时停用功能（推荐第一步）**：关机 → 拔出 SD 卡（或删去卡根目录对应的自启包文件）→ **拆下电池静置 30 秒彻底断电** → 装回电池正常开机。所有内存补丁自动消失，相机完全回到原厂行为。
- **彻底还原 Flash 到原厂 State 0**：使用 [S9_一键刷入工具.bat](S9_一键刷入工具.bat) 选 `[6]`（自动实测当前 State 并断点续传卸载：State 8 走 revert-1 + restore-1..7，State 1..7 自动从当前态续卸），或在 `01_state8_base/` 下运行 `python -X utf8 build/_install.py --chain uninstall --resume --verify --port COM3`，随后执行 `tools/exit_service.py --port COM3`。卸载后会复读三块 FNV 核验 State 0。
- **安装断点续传**：菜单 `[3]` 会先只读实测当前 Flash State：State 0 全新刷入；若上次中途失败留下 State 1..7 残余，自动从实测 State 续刷剩余步骤到 State 8；State 8 直接提示已完成。也可用 `S9_一键刷入工具.bat --install` / `--uninstall` 直接进入对应流程。

### 安全红线

- 严禁写入 EEPROM 禁区 `0x10F810000..0x10F9163FF`（全部 17 个补丁站点已自动校验隔离）。
- 严禁覆写原厂 wrapper 控制块 `0x11E5AAA00` 及服务模式非零区 `0x11E5B4000..0x11E5B6000`。
- 写入前先校验 `DC-S9 / FW 0210` 与全站点预检；任何不符零字节写入并安全退出。

---

## English

**Latent Venus** is a LUMIX DC-S9 (FW 0210) / Venus Engine firmware research project. The name comes from the photographic **latent image** — capabilities that already exist inside the camera, waiting to be developed.

> **Sibling project**: [lumix-s9-mod](https://github.com/wlxz-v/lumix-s9-mod) focuses on **100% RAM-only runtime firmware modulation** (ProRes / All-Intra unlocks, true 0% noise reduction and sharpening, custom sensor readout modes, and more). This repository, **latent-venus**, covers the **persistent State 8 flash base, SD-card autostart packs, and the latest Chinese OSD extended-menu firmware pack**. Both repositories belong to the same LUMIX S9 / Venus Engine firmware research family and are complementary sibling projects.

### Portability

This repository contains **no absolute paths**. Every document link, command and build entry is relative to the **repository root**; clone it to any drive or directory on Windows, macOS or Linux and run the commands unchanged. If your shell needs an explicit working directory, `cd` to the repository root first.

The repository bundles three self-contained parts under one tree: the **persistent State 8 flash base**, the **two-file SD-card autostart feature pack**, and the **latest Chinese OSD extended-menu firmware pack**. It needs no external runtime repository and includes the Windows launcher [S9_一键刷入工具.bat](S9_一键刷入工具.bat) with a **bilingual Chinese/English interactive interface**.

### Layout

```text
latent-venus/                              [Repository root]
├── README.md                              This overview (Chinese + English)
├── S9_一键刷入工具.bat                     Thin pure-ASCII Windows launcher (self-test / probe / flash / SD deploy / uninstall)
├── 01_state8_base/                        [1. State 8 persistent flash base, with all dependencies]
│   ├── README.md                          Base inventory, offline verification, flash / rollback commands
│   ├── archive/                           state8 270/270 offline proof archive + authoritative loader/wrapper bytes
│   ├── build/                             _install.py / _fnv8.py / _flashprobe.py / S9PERS.BIN / 7-sector state0 backup
│   ├── data/                              flash_layout.json / address_map.json
│   ├── kit/                               Full kit.s9mod runtime and simulation toolkit
│   ├── res/                               18 persistent-step blobs + loader/wrapper + specifications
│   ├── tools/                             s9_tool.py (bilingual Chinese/English menu) / selftest_base.py / exit_service.py
│   └── s9.py                              CLI entry (hookcheck and related tools)
├── 02_sd_autostart_packs/                 [2. SD-card autostart packs]
│   ├── README.md                          Pack index and third-level pack specification
│   └── prores_alli/                       [Third level: ProRes + All-Intra two-file pack]
│       ├── README.md                      Usage, byte layout, offline rehearsal results, UNCERTAIN list
│       ├── build_manifest.json            Build manifest and all 17 patch-site addresses
│       ├── sd_root/                       The two files to copy to the camera SD card root
│       │   ├── S9AUTO.BIN                 1,520 B (S9C1 autostart loader + patch engine)
│       │   └── S9PRMR.DAT                 2,928 B (PMR1 format, 5 gates + 12 pointers + 2 payload tables)
│       ├── spec/                          Pinned upstream specifications and raw table binaries
│       ├── src/                           format_spec.py / s9auto_prores_alli.py / build_pack.py
│       └── tests/                         test_prores_alli_pack.py (11 full-chain ARM64 rehearsal tests)
├── 03_osd_firmware_pack/                  [3. Latest S9 extended-menu (Chinese OSD) firmware pack]
│   ├── README.md                          Bilingual index, SHA-256 records and manual deployment steps
│   └── S9MOD_OSD_最新固件包.zip           Original upstream archive, 135,748 B (2026-12-16 19:53, bytes unchanged)
└── 04_osd_developer_docs/                 [4. OSD developer documentation (4 core bilingual docs + 8 referenced manuals)]
    ├── README.md                          Document index, reading order, upstream baselines and status notes
    ├── 101_OSD固件开发者手册.md           Chinese developer manual: architecture, code map, renderers, gates, troubleshooting
    ├── 101_OSD_Dev_Manual_EN.md           English developer manual
    ├── 102_OSD功能开发模块验证SOP.md      Chinese development and module verification SOP
    ├── 102_OSD_Dev_SOP_EN.md              English development and verification SOP
    ├── 91_OSD与按键接口契约.md            Referenced manual: layer/key/M3 interface contract
    ├── 93_OSD快速迭代工作流.md            Referenced manual: declarative UI, watch, golden references
    ├── 94_真机实测交接提示词_DeepSeek.md  Referenced manual: staged on-device testing and handoff
    ├── 95_项目开发总手册.md               Referenced manual: master handbook (architecture/process/gates)
    ├── 96_工程优化路线图.md               Referenced manual: timing baselines and P0–P3 roadmap
    ├── 98_真机问题采集模板.md             Referenced manual: one-JSON-per-issue field evidence capture
    ├── 99_功能模块热插拔.md               Referenced manual: offline Profile add/remove boundaries
    └── 100_项目结构与文档地图.md          Referenced manual: directory map, kit modules, reading order
```

### Design overview

1. **Persistent flash layer ([01_state8_base/README.md](01_state8_base/README.md))** — a one-time 8-step flash write (`install-1..7` + `update-1`, state 0 → state 8) hooks the normal boot chain `HOOK 0x11CA5E4C4` → `WRAPPER 0x11E5AA900` → `LOADER 0x11E5AA400`. Before writing it verifies the `DC-S9 / FW 0210` fingerprint and probes the current flash state read-only (preventing duplicate writes or recovery from torn intermediate states); a `finally` block wipes scratch RAM and releases the serial port.
2. **SD-card autostart packs ([02_sd_autostart_packs/README.md](02_sd_autostart_packs/README.md))** — feature patches live in the SD card root: insert to enable, remove to disable, with no repeated flash writes. [prores_alli](02_sd_autostart_packs/prores_alli/README.md) uses two files, `S9AUTO.BIN` (loader, 1,520 B) + `S9PRMR.DAT` (data and site payloads, 2,928 B); it allocates `0x1000` bytes of heap through firmware `ALLOC(0x11CA5EEE0)`, avoiding the non-zero Service Mode range `0x11E5B4000..0x11E5B6000` and the stock control block `0x11E5AAA00`.
3. **Chinese OSD extended-menu firmware pack ([03_osd_firmware_pack/README.md](03_osd_firmware_pack/README.md))** — the unmodified archive from `lumix-s9-end`, generated 2026-12-16 19:53. Choose one of two card configurations and copy its four files (`S9AUTO.BIN` / `S9CORE.BIN` / `S9MOD.PKG` / `S9MOD.TXT`) to the SD card root: config A wakes the extended menu with hotkey `Q` by default; config B keeps the menu/overlay always on. It is a Stage 1 image for baseline 0210 that **writes no camera flash**. All offline gates and rehearsals pass; per section 11 of the [102 SOP](04_osd_developer_docs/102_OSD_Dev_SOP_EN.md), real-device verification on 2026-12-16 has been confirmed by the owner (`--osd 1` live acceptance and runtime hot-plug return-to-card are recorded as verified; a field report JSON / evidence manifest is still pending upstream). See that directory's bilingual README for checksums, previews and caveats. Deploy this pack manually; one-click menu `[4]` deploys only `prores_alli`, and the two packs' files must not be mixed.

### Latest Update: `B_RC26` Chinese & English Editions ([CN](03_osd_firmware_pack/S9_0210_B_RC26.zip) / [EN](03_osd_firmware_pack/S9_0210_B_RC26_EN.zip))

- **Option B Footer `W/P/S` Diagnostic Capsule**: replaces RC24's invisible `1×1` dots at `y=631` with a color-coded capsule (`x=578..814, y=591..622`); auto-hidden in hex mode.
- **Compact Status Default & True Red Alert**: defaults to `状态正常` / `状态异常` (CN) or `READY` / `ERROR` (EN, true red `#D81E28`), retained on confirm/running footers; toggleable back to hex.
- **New `2xQ` Double-Tap Wake Mode**: 1st `Q` enters native QMenu; 2nd `Q` within 420 ms swallows `Q` across all 5 slots and enters custom OBS (4 modes total).
- **Hardened Cold-Boot SD Playback Fix (`__sdfix_tick`)**: integrates CPU3 Linux `sdd.ko+0x1DE4` + `dfs@0x412010` patches, UHS-I stale `bit14` clear, and UHS-II cold-boot `IPC 0x50(1)+(0)` pre-upgrade with release retry; `POINTER=LOADER_SUB` & 96 B report removed; EEPROM isolated.
- **100% Pure-ASCII English UI (`S9_0210_B_RC26_EN.zip`)**: every menu chrome string, tab label/title, sidebar badge, footer hint, system row, and hex prefix (`ST `) is localized to English with a compile-time zero-CJK string-pool guard.
- **Checksums & Status**:
  - Chinese `S9_0210_B_RC26.zip`: `S9CORE.BIN` `53,232 B` (`16 B` soft / `12,304 B` hard headroom), zip SHA-256 `738ed165…fa72fda5`.
  - English `S9_0210_B_RC26_EN.zip`: `S9CORE.BIN` `53,204 B` (`44 B` soft / `12,332 B` hard headroom), zip SHA-256 `22291a80…176cd3895`.
  - Offline Unicorn & static checks pass, **on-camera verification pending**. See [03_osd_firmware_pack/README.md](03_osd_firmware_pack/README.md), [RELEASE_NOTES_B_RC26_EN.md](03_osd_firmware_pack/RELEASE_NOTES_B_RC26_EN.md), and [README_EN.md](README_EN.md).

### Latest OSD features

The latest Chinese OSD firmware pack in [03_osd_firmware_pack](03_osd_firmware_pack/README.md) (2026-12-16 19:53) brings the extended capabilities together in an on-camera Chinese menu interface:

- **Four-tab Chinese multi-level menu**: Video Mode / Quality Unlocks / Extended Settings / System Management, with a bottom Chinese help bar.
- **17-entry profile catalog**: 14 video profiles + 3 enhanced profiles, all passing the offline PLAN checks.
- **Six menu wake-key choices**: `DISP+Q` / hold `Q` / hold `LUT` / `AF-ON+Q` / hold `DISP` / Playback+`DISP`.
- **System Management page**: restore factory settings, disable the extended menu, target firmware version 0210, loaded profile count, and a read-only disclaimer.
- **Two SD-card configurations**: config A wakes on hotkey `Q` by default; config B keeps the menu/overlay always on. Baseline FW 0210, Stage 1 image that writes no camera flash; offline gates and rehearsals pass, and real-device verification on 2026-12-16 has been confirmed by the owner (`--osd 1` live acceptance and runtime hot-plug return-to-card recorded as verified; a field report JSON / evidence manifest is still pending upstream).

### Developer documentation

[04_osd_developer_docs](04_osd_developer_docs/README.md) mirrors four core bilingual OSD developer manuals / verification SOPs from the `lumix-s9-end` project at its **2026-12-16** maintenance baseline, plus the eight upstream reference manuals they cite directly (12 upstream originals in total):

- [101_OSD_Dev_Manual_EN.md](04_osd_developer_docs/101_OSD_Dev_Manual_EN.md) / [中文](04_osd_developer_docs/101_OSD固件开发者手册.md): positioning and six hard rules, architecture overview, code map, declarative `data/osd_ui.json`, host/in-camera dual renderers, state machine and persistence, profiles and patch data, quality gates, build artifacts, troubleshooting and lessons learned.
- [102_OSD_Dev_SOP_EN.md](04_osd_developer_docs/102_OSD_Dev_SOP_EN.md) / [中文](04_osd_developer_docs/102_OSD功能开发模块验证SOP.md): L0–L3 development paths, tiered offline gates by change level, golden references and hash discipline, closeout and delivery, real-device verification, failure triage and current verification boundaries.
- Referenced manuals: [91 OSD & key interface contract](04_osd_developer_docs/91_OSD与按键接口契约.md), [93 OSD rapid iteration workflow](04_osd_developer_docs/93_OSD快速迭代工作流.md), [94 on-device test handoff](04_osd_developer_docs/94_真机实测交接提示词_DeepSeek.md), [95 project development master handbook](04_osd_developer_docs/95_项目开发总手册.md), [96 engineering optimization roadmap](04_osd_developer_docs/96_工程优化路线图.md), [98 field-issue capture template](04_osd_developer_docs/98_真机问题采集模板.md), [99 functional-module hot-plug boundaries](04_osd_developer_docs/99_功能模块热插拔.md), and [100 project structure & documentation map](04_osd_developer_docs/100_项目结构与文档地图.md): covering the M3 interface contract, declarative UI iteration, staged on-device verification, architecture and process, optimization roadmap, issue capture, hot-plug boundaries and directory map.
- All 12 files are byte-identical upstream copies, so the 91/93/94/95/96/98/99/100 references in 101/102 now open directly in the same directory. The manuals still address the full `lumix-s9-end` source tree; links that continue into source/data or historical/specialist documents not mirrored here (`00`/`90`/`97`/`48`/`49`/`49a`/`history/`), as well as baseline differences between documents, are explained in the [developer documentation index](04_osd_developer_docs/README.md) for use with a local checkout.

### Quick start

#### 1. One-click launcher (recommended)

Double-click it, or run from the repository root:

```bat
"./S9_一键刷入工具.bat"
```

Non-interactive command-line modes (for automated checks or scripted deployment):

```bat
"./S9_一键刷入工具.bat" --selftest
"./S9_一键刷入工具.bat" --selftest --lang en
"./S9_一键刷入工具.bat" --deploy-sd E:\\
"./S9_一键刷入工具.bat" --lang zh
```

Language: `--lang both` (default) prints Chinese and English; `--lang zh` selects Chinese only; `--lang en` selects English only. You can also run `python -X utf8 01_state8_base/tools/s9_tool.py --lang en` directly.

Menu: `[1]` full offline self-test (270 + 62 + 11), `[2]` read-only serial state probe (`hookcheck` + `--probe-state`), `[3]` flash the State 8 base (type `YES` to confirm; start-state guard and per-block FNV verification), `[4]` deploy and SHA-256-verify the two `prores_alli` files, `[5]` clear `0x9340` to leave Service Mode, `[6]` fully uninstall back to State 0 (type `UNINSTALL`), `[7]` scan/change the serial port, `[8]` rebuild the strict/optional `prores_alli` pack.

> **Implementation note**: the `.bat` is a pure-ASCII thin launcher (`chcp 65001` + locate Python + forward `%*`), avoiding cmd.exe mis-parsing of UTF-8 multi-byte lines. All UI and interaction logic lives in [01_state8_base/tools/s9_tool.py](01_state8_base/tools/s9_tool.py). Menus, explanations, hints and confirmation prompts are bilingual Chinese/English, shown side by side by default and selectable with `--lang`. The low-level Python engines keep their original log output.

#### 2. Manual offline self-test (no serial traffic)

```powershell
python -X utf8 "./01_state8_base/archive/state8/tools/verify_archive.py" --quiet
python -X utf8 "./01_state8_base/tools/selftest_base.py"
python -X utf8 "./02_sd_autostart_packs/prores_alli/src/build_pack.py"
python -X utf8 "./02_sd_autostart_packs/prores_alli/tests/test_prores_alli_pack.py"
```

#### 3. Deploy the latest OSD firmware pack (manual)

1. Extract [03_osd_firmware_pack/S9MOD_OSD_最新固件包.zip](03_osd_firmware_pack/S9MOD_OSD_最新固件包.zip).
2. Choose either `S9MOD_OSD/卡配置A_热键Q默认/` (config A, hotkey-Q wake by default) or `S9MOD_OSD/卡配置B_OSD开启/` (config B, OSD always on).
3. Copy all four files from the chosen directory — `S9AUTO.BIN`, `S9CORE.BIN`, `S9MOD.PKG`, `S9MOD.TXT` — to the SD card root. Clear old third-party files before testing; do not mix with `prores_alli`.
4. See [03_osd_firmware_pack/README.md](03_osd_firmware_pack/README.md) for full bilingual details, checksums, real-device verification status and caveats.

#### 4. Make State 8 / SD patches take effect: remove the battery for 30 seconds (required)

After flashing State 8 and clearing selector `0x9340` with menu `[5]`, **a normal power switch-off is not enough**. A full cold boot is required:

1. Unplug USB.
2. Power off, **remove the battery and wait 30 seconds** (full power loss).
3. Reinstall the battery and **boot normally** (do not press the Service Mode three-key combo Playback + AF-ON + Down).

Only after that full cold boot does the State 8 boot chain (`HOOK 0x11CA5E4C4` → `WRAPPER 0x11E5AA900` → `LOADER 0x11E5AA400`) attach and the SD-card files `S9AUTO.BIN` / `S9PRMR.DAT` get read.

> Criterion: `patch-absent` from `hookcheck` in Service Mode is expected (the flash patch installs the hooks into RAM only during a normal boot). To verify flash, run `python -X utf8 build/_install.py --probe-state --port COM3` (three whole-block FNVs = `96B33CE6 / 2ACB7521 / AC4B8B05`).

### Rollback

- **Temporarily disable features (recommended first step)**: power off → remove the SD card (or delete the relevant autostart-pack files from the card root) → **remove the battery and wait 30 seconds** → reinstall the battery and boot normally. All RAM patches disappear and the camera returns to stock behaviour.
- **Fully restore stock State 0**: use [S9_一键刷入工具.bat](S9_一键刷入工具.bat) menu `[6]` (auto-measures the current State and resumes: State 8 runs revert-1 + restore-1..7; State 1..7 resumes the remaining restore steps), or from `01_state8_base/` run `python -X utf8 build/_install.py --chain uninstall --resume --verify --port COM3`, then `tools/exit_service.py --port COM3`. After uninstalling, the three block FNVs are re-read to confirm State 0.
- **Resumable install**: menu `[3]` first measures the current Flash State read-only: State 0 installs fresh; an interrupted State 1..7 resumes from the measured state to State 8; State 8 reports already installed and exits. You can also enter these flows directly with `S9_一键刷入工具.bat --install` / `--uninstall`.

### Hard safety boundaries

- Never write the EEPROM forbidden range `0x10F810000..0x10F9163FF` (all 17 patch sites are automatically checked and isolated).
- Never overwrite the stock wrapper control block `0x11E5AAA00` or the Service Mode non-zero range `0x11E5B4000..0x11E5B6000`.
- Verify `DC-S9 / FW 0210` and all patch-site preflight checks before writing; on any mismatch, write zero bytes and exit safely.
