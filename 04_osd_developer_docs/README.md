# 04 · OSD 开发者文档 / OSD Developer Documentation

本目录同步收录 `lumix-s9-end` 工程 **2026-12-16** 维护基线的 **12 份文档**：4 份中英双语核心 OSD 开发者手册 / 验证 SOP，以及其中直接引用的 8 份上游关联手册。所有文件均为上游原档逐字节拷贝，未改动正文。

> **基线提示**：本目录文档反映的是 2026-12-16 的上游基线（当时为中文 OSD、`S9MOD.TXT`、17 档目录）。当前主推的 **通用多语言 `B_RC26` 扩展 OSD 固件包（英文 / 中文双包、`S9MOD.CFG`、14 档精选、4 档唤醒含 `2xQ`、内置加固版冷启 SD 回放修复）** 请参阅 [../03_osd_firmware_pack/README.md](../03_osd_firmware_pack/README.md)。

## 核心文档（中英双语）

| 文档 | 内容 |
| --- | --- |
| [101_OSD固件开发者手册.md](101_OSD固件开发者手册.md) | 中文开发者手册：项目定位与六条铁律、架构总览、代码地图、声明式 `data/osd_ui.json`、双渲染器、状态机与持久化、Profile/补丁数据、构建产物、排障、经验教训、配置速查 |
| [101_OSD_Dev_Manual_EN.md](101_OSD_Dev_Manual_EN.md) | English developer manual, same technical content as the Chinese edition |
| [102_OSD功能开发模块验证SOP.md](102_OSD功能开发模块验证SOP.md) | 中文开发与模块验证 SOP：L0–L3 三条开发路径、分级离线门禁、金标准与哈希纪律、收尾交付、真机验证、失败分流 |
| [102_OSD_Dev_SOP_EN.md](102_OSD_Dev_SOP_EN.md) | English OSD feature development and module verification SOP |

## 关联手册（101 / 102 直接引用）

以下 8 份为上游维护的原始中文文档，按原文同步，供阅读 101/102 时直接查阅：

| 文档 | 用途 |
| --- | --- |
| [91_OSD与按键接口契约.md](91_OSD与按键接口契约.md) | OSD 图层、按键、M3 状态机、动作与刷新顺序的接口契约和证据边界 |
| [93_OSD快速迭代工作流.md](93_OSD快速迭代工作流.md) | `osd_ui.json` 声明式改 UI、质量守卫、`--watch` 与金标准工作流 |
| [94_真机实测交接提示词_DeepSeek.md](94_真机实测交接提示词_DeepSeek.md) | 真机分阶段测试顺序、拍摄验片策略与交接提示词 |
| [95_项目开发总手册.md](95_项目开发总手册.md) | 架构、代码地图、边界、流程、质量门与排障主入口 |
| [96_工程优化路线图.md](96_工程优化路线图.md) | 性能与开发耗时基线、工程热点和 P0–P3 优化路线 |
| [98_真机问题采集模板.md](98_真机问题采集模板.md) | 真机问题「一轮一证据包、一题一 JSON」的采集格式与交接字段 |
| [99_功能模块热插拔.md](99_功能模块热插拔.md) | 离线 Profile 增删边界、打包命令与当前能力边界 |
| [100_项目结构与文档地图.md](100_项目结构与文档地图.md) | 顶层目录职责、`kit/s9mod` 模块地图、实测耗时、阅读顺序与归档去向 |

推荐阅读顺序：先读 `101` / `102` 建立全局认识，再按需查 `95`（总手册）、`93`（改 UI）、`91` / `94`（接口与真机）、`100`（目录地图）、`96`（效率）、`98` / `99`（问题采集与热插拔边界）。

## 阅读、口径与验证状态

- **源码范围**：这些文档针对 `lumix-s9-end` 完整源码树中的 `s9.py`、`kit/`、`data/osd_ui.json`、`tests/`、`build/` 等文件。本仓库 `latent-venus` 提供的是持久化底座、SD 卡自启包与已打包 OSD 成品；若要按手册修改源码并运行全套测试，需要取得对应版本的 `lumix-s9-end` 源码树。
- **路径约定**：文档里的 `D:\DSH\work\lumix-s9-end`、`docs/95`、`kit/s9mod/` 等属于上游工作目录。在其他机器上复现时，请替换为本地 `lumix-s9-end` 检出目录。关联手册之间以及它们与 101/102 之间的手册文件引用已可在本目录直接打开；继续指向源码 / 数据（如 `kit/`、`s9.py`、`data/`、`tests/`）或未收录的历史 / 专项文档（如 `00`、`90`、`97`、`48`、`49`、`49a`、`history/`）的链接，请回到完整上游检出目录查阅。
- **口径与优先级**：关联手册分别维护于 2026-12-14 至 2026-12-16 的不同基线，部分旧计数、旧哈希或早期待核状态可能滞后于 101/102。发生冲突时以较新的 101/102 与 **当前源码和测试 > 当前构建产物 > 手册与其他文档** 为准；例如 `99` 中运行时 / 真机回卡的早期 PENDING 表述已由 102 第 11 节的更新覆盖。
- **验证状态**：据 `102` SOP 第 11 节，离线门禁与彩排全部通过；**2026-12-16 真机验证已由机主确认完成**（`--osd 1` 实机验收与运行时热插拔回卡记为已验证），但上游仓库尚未落地该轮的现场报告 JSON / 证据 manifest。手册与 SOP 均注明这一证据缺口。

---

## English

This directory mirrors **12 documents** from the **lumix-s9-end** project at its **2026-12-16** maintenance baseline: four core bilingual OSD developer manuals / verification SOPs, plus the eight upstream reference manuals they cite directly. Every file is a byte-identical copy of the upstream original; the document bodies are unmodified.

> **Baseline note**: these documents capture the 2026-12-16 upstream baseline (Chinese-only OSD, `S9MOD.TXT`, 17-entry catalog). For the current **universal multi-language `B_RC26` extended OSD packages (English / Chinese packs, `S9MOD.CFG`, curated 14 profiles, 4 wake keys incl. `2xQ`, integrated hardened cold-boot SD playback fix)**, see [../03_osd_firmware_pack/README.md](../03_osd_firmware_pack/README.md).

### Core documents (bilingual)

| Document | Purpose |
| --- | --- |
| [101_OSD固件开发者手册.md](101_OSD固件开发者手册.md) | Chinese developer manual: positioning and six hard rules, architecture, code map, declarative `data/osd_ui.json`, dual renderers, state machine and persistence, profiles/patch data, build artifacts, troubleshooting, lessons learned, configuration reference |
| [101_OSD_Dev_Manual_EN.md](101_OSD_Dev_Manual_EN.md) | English developer manual with the same technical content as the Chinese edition |
| [102_OSD功能开发模块验证SOP.md](102_OSD功能开发模块验证SOP.md) | Chinese development and module verification SOP: L0–L3 development paths, tiered offline gates, golden references and hash discipline, closeout and delivery, real-device verification, failure triage |
| [102_OSD_Dev_SOP_EN.md](102_OSD_Dev_SOP_EN.md) | English OSD feature development and module verification SOP |

### Referenced manuals (cited directly by 101 / 102)

These eight documents are the upstream Chinese originals, copied as-is so the references in 101/102 can be followed from this directory:

| Document | Purpose |
| --- | --- |
| [91_OSD与按键接口契约.md](91_OSD与按键接口契约.md) | OSD layer / key / M3 state-machine / action / refresh-order interface contract and evidence boundaries |
| [93_OSD快速迭代工作流.md](93_OSD快速迭代工作流.md) | Declarative `osd_ui.json` UI workflow, quality guards, `--watch` and golden references |
| [94_真机实测交接提示词_DeepSeek.md](94_真机实测交接提示词_DeepSeek.md) | Staged real-device test order, capture/review strategy and handoff prompt |
| [95_项目开发总手册.md](95_项目开发总手册.md) | Master handbook: architecture, code map, boundaries, process, quality gates and troubleshooting |
| [96_工程优化路线图.md](96_工程优化路线图.md) | Performance/development timing baselines, engineering hotspots and the P0–P3 roadmap |
| [98_真机问题采集模板.md](98_真机问题采集模板.md) | Field-issue capture format: one evidence pack and one JSON per issue |
| [99_功能模块热插拔.md](99_功能模块热插拔.md) | Offline Profile add/remove boundaries, packaging commands and capability boundaries |
| [100_项目结构与文档地图.md](100_项目结构与文档地图.md) | Top-level directory responsibilities, `kit/s9mod` module map, measured timings, reading order and archive destinations |

Suggested reading order: start with 101 / 102 for the full picture, then consult 95 (master handbook), 93 (UI changes), 91 / 94 (interface and real-device work), 100 (directory map), 96 (efficiency), and 98 / 99 (issue capture and hot-plug boundaries) as needed.

### Scope, precedence and verification status

- **Source scope**: these manuals address the full `lumix-s9-end` source tree (`s9.py`, `kit/`, `data/osd_ui.json`, `tests/`, `build/`, and so on). This `latent-venus` repository ships the persistent base, SD-card autostart packs and the packaged OSD output; to modify source and run the full test suites as described, obtain the matching `lumix-s9-end` source tree.
- **Path conventions**: paths such as `D:\DSH\work\lumix-s9-end`, `docs/95` and `kit/s9mod/` belong to the upstream working tree. When reproducing the commands elsewhere, replace the checkout path with your local `lumix-s9-end` directory. Cross-references to other manuals held in this directory (including 101/102) now resolve locally; references that continue into source/data (`kit/`, `s9.py`, `data/`, `tests/`) or historical/specialist documents not mirrored here (`00`, `90`, `97`, `48`, `49`, `49a`, `history/`) still require the full upstream checkout.
- **Baselines and precedence**: the referenced manuals were maintained on different dates between 2026-12-14 and 2026-12-16, so some older counts, hashes or pending-status wording can lag behind 101/102. Where they conflict, the newer 101/102 and **current source and tests > current build artifacts > manuals and other docs** take precedence; for example, the earlier runtime / real-device PENDING wording in 99 is superseded by section 11 of 102.
- **Verification status**: per section 11 of the `102` SOP, offline gates and rehearsals pass; **real-device verification on 2026-12-16 has been confirmed by the owner** (`--osd 1` live acceptance and runtime hot-plug return-to-card are recorded as verified). The upstream repository has not yet landed a field report JSON / evidence manifest for that round; both the manual and SOP call out this evidence gap.
