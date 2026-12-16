# 04 · OSD 开发者文档 / OSD Developer Documentation

本目录同步收录 `lumix-s9-end` 工程 **2026-12-16** 维护基线的四份 OSD 开发者文档（中英双语），供后续开发者查阅架构、修改功能、执行验证门禁与真机交接。四份文件均为上游原档逐字节拷贝。

## 文档索引

| 文档 | 内容 |
| --- | --- |
| [101_OSD固件开发者手册.md](101_OSD固件开发者手册.md) | 中文开发者手册：项目定位与六条铁律、架构总览、代码地图、声明式 `data/osd_ui.json`、双渲染器、状态机与持久化、Profile/补丁数据、构建产物、排障、经验教训、配置速查 |
| [101_OSD_Dev_Manual_EN.md](101_OSD_Dev_Manual_EN.md) | English developer manual, same technical content as the Chinese edition |
| [102_OSD功能开发模块验证SOP.md](102_OSD功能开发模块验证SOP.md) | 中文开发与模块验证 SOP：L0–L3 三条开发路径、分级离线门禁、金标准与哈希纪律、收尾交付、真机验证、失败分流 |
| [102_OSD_Dev_SOP_EN.md](102_OSD_Dev_SOP_EN.md) | English OSD feature development and module verification SOP |

## 阅读与使用说明

- 这四份文档针对的是 `lumix-s9-end` 完整源码树中的 `s9.py`、`kit/`、`data/osd_ui.json`、`tests/`、`build/` 等文件。本仓库 `latent-venus` 提供的是持久化底座、SD 卡自启包与已打包 OSD 成品；若要按手册修改源码并运行全套测试，需要取得对应版本的 `lumix-s9-end` 源码树。
- 手册中的 `D:\DSH\work\lumix-s9-end` 以及 `docs/95`、`docs/93`、`docs/100`、`kit/s9mod/` 等路径是上游工作目录中的示例或内部引用；在其他机器上复现时，请把命令中的路径替换为本地 `lumix-s9-end` 检出目录。手册内容与哈希以文中 **2026-12-16** 基线为准。
- 事实优先级：**当前源码与测试 > 当前构建产物 > 手册与其他文档**。涉及真机操作前，请以手册中的铁律与 SOP 的离线门禁为准。
- 验证状态：据 `102` SOP 第 11 节，离线门禁与彩排全部通过；**2026-12-16 真机验证已由机主确认完成**（`--osd 1` 实机验收与运行时热插拔回卡记为已验证），但上游仓库尚未落地该轮的现场报告 JSON / 证据 manifest。手册与 SOP 均注明这一证据缺口。

---

## English

This directory mirrors four bilingual OSD developer documents from the **lumix-s9-end** project at its **2026-12-16** maintenance baseline. They are byte-identical copies of the upstream originals and are intended as a reference for architecture, feature development, verification gates and on-device handoff.

### Document index

| Document | Purpose |
| --- | --- |
| [101_OSD固件开发者手册.md](101_OSD固件开发者手册.md) | Chinese developer manual: positioning and six hard rules, architecture, code map, declarative `data/osd_ui.json`, dual renderers, state machine and persistence, profiles/patch data, build artifacts, troubleshooting, lessons learned, configuration reference |
| [101_OSD_Dev_Manual_EN.md](101_OSD_Dev_Manual_EN.md) | English developer manual with the same technical content as the Chinese edition |
| [102_OSD功能开发模块验证SOP.md](102_OSD功能开发模块验证SOP.md) | Chinese development and module verification SOP: L0–L3 development paths, tiered offline gates, golden references and hash discipline, closeout and delivery, real-device verification, failure triage |
| [102_OSD_Dev_SOP_EN.md](102_OSD_Dev_SOP_EN.md) | English OSD feature development and module verification SOP |

### How to use these documents

- The manuals address the full `lumix-s9-end` source tree (`s9.py`, `kit/`, `data/osd_ui.json`, `tests/`, `build/`, and so on). This `latent-venus` repository ships the persistent base, SD-card autostart packs and the packaged OSD output; to modify source and run the full test suites as described, obtain the matching `lumix-s9-end` source tree.
- Paths such as `D:\DSH\work\lumix-s9-end` and internal references such as `docs/95`, `docs/93`, `docs/100` or `kit/s9mod/` belong to the upstream working tree. When reproducing the commands elsewhere, replace the checkout path with your local `lumix-s9-end` directory. Numbers and hashes follow the **2026-12-16** baseline recorded in the documents.
- Precedence of truth: **current source and tests > current build artifacts > manuals and other docs**. Before any real-device operation, follow the hard rules in the manual and the offline gates in the SOP.
- Verification status: per section 11 of the `102` SOP, offline gates and rehearsals pass; **real-device verification on 2026-12-16 has been confirmed by the owner** (`--osd 1` live acceptance and runtime hot-plug return-to-card are recorded as verified). The upstream repository has not yet landed a field report JSON / evidence manifest for that round; both the manual and SOP call out this evidence gap.
