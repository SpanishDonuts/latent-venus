# 03_osd_firmware_pack — S9 扩展菜单（中文 OSD）固件包 / S9 Extended Menu (Chinese OSD) Firmware Pack

[中文](#中文) · [English](#english)

## 中文

本目录收录 **lumix-s9-end** 工程的最新 OSD 固件包原档（生成时间 **2026-12-16 19:53**），未改动压缩包内任何字节。

- 原始压缩包：[S9MOD_OSD_最新固件包.zip](S9MOD_OSD_最新固件包.zip)
- 压缩包大小：`135,748` 字节
- 压缩包 SHA-256：`93202c28d34550c3494d88a8bef77855f3359c6ffcadc68de99a126c161c482a`
- 固件基线：S9 机身 **0210**，Stage 1 纯离线镜像（**不写机身 Flash**）
- 当前状态：**离线门禁与彩排全部通过；2026-12-16 真机验证已由机主确认完成**（`--osd 1` 实机验收与运行时热插拔回卡记为已验证；现场报告 JSON / 证据 manifest 尚待上游补录）

### 包内结构

```text
S9MOD_OSD/
├── 卡配置A_热键Q默认/     # osd 参数 0：扩展菜单默认由热键 Q 唤醒
│   ├── S9AUTO.BIN         # 1,148 B   自启引导
│   ├── S9CORE.BIN         # 43,588 B  扩展菜单核心
│   ├── S9MOD.PKG          # 50,440 B  站点/配置载荷（A 版）
│   └── S9MOD.TXT          # 606 B     配置（A 版）
├── 卡配置B_OSD开启/       # osd 参数 1：菜单/覆盖层常驻
│   ├── S9AUTO.BIN
│   ├── S9CORE.BIN
│   ├── S9MOD.PKG          # B 版
│   └── S9MOD.TXT          # B 版
├── 预览/                  # 5 张中文 OSD 界面预览 PNG
└── 说明.md                # 上游随包原始中文说明
```

两套配置共用同一份 `S9AUTO.BIN` 与 `S9CORE.BIN`，只有 `S9MOD.PKG` / `S9MOD.TXT` 的 `osd_enable` 位不同；**任选其一**，不要混拷两套文件。

### SHA-256 校验

| 文件 | 配置 | SHA-256 |
| --- | --- | --- |
| `S9AUTO.BIN` (1,148 B) | A、B 共用 | `068fcbf9a0cb7a88432dd85a84e4b335dfb81cfaad7e17f681306fb9487c1536` |
| `S9CORE.BIN` (43,588 B) | A、B 共用 | `4defe98a9f59ab82cd54102062f863d9c07e5365f1a4288ac70efb28af534699` |
| `S9MOD.PKG` (50,440 B) | A 热键 Q 默认 | `45fe1bf8fb978a4709e7c47a90433f64435e0bfcfd324be78c6038668ec077c0` |
| `S9MOD.PKG` (50,440 B) | B OSD 开启 | `9e1a624368c8639b0773b4d4b5177e5c8b2cac3340c22c13b53e5a04babc8c49` |
| `S9MOD.TXT` (606 B) | A 热键 Q 默认 | `8f6d7f8011f3373f78f6d94835ccff948f6e63ddf4df377389891c81506f905d` |
| `S9MOD.TXT` (606 B) | B OSD 开启 | `f16656a09cfd65277fd2f82f9d87b296a72a48d359eb3c111c07e64c4d791297` |

### 部署到 SD 卡（手动）

1. 解压 `S9MOD_OSD_最新固件包.zip`。
2. 在 `S9MOD_OSD/卡配置A_热键Q默认/`（默认热键 Q 唤醒）与 `S9MOD_OSD/卡配置B_OSD开启/`（菜单/覆盖层常驻）中 **任选一套**。
3. 进入所选目录，把其中的 **全部 4 个文件** `S9AUTO.BIN`、`S9CORE.BIN`、`S9MOD.PKG`、`S9MOD.TXT` 复制到 **SD 卡根目录**。
4. 上机前先清空 SD 卡上的旧第三方文件；不要把本包的 `S9AUTO.BIN` 与 `prores_alli` 的 `S9AUTO.BIN` / `S9PRMR.DAT` 混用。

> 注意：根目录的一键工具 `[4]` 目前只部署 `prores_alli`（`S9AUTO.BIN` + `S9PRMR.DAT`）；本 OSD 包请按上述步骤手动复制。

### 本版要点（据包内原始说明）

- 四栏中文多级菜单：视频模式 / 画质解锁 / 扩展设置 / 系统管理，带底部中文说明栏。
- 系统管理页 5 行：一键还原原厂、关闭扩展菜单、目标固件版本 0210、已加载配置数（17 = 14 视频档 + 3 增强档）、免责声明（只读）。
- 扩展设置新增“菜单唤醒键”，6 档可选：`DISP+Q` / 长按 `Q` / 长按 `LUT` / `AF-ON+Q` / 长按 `DISP` / 回放+`DISP`。
- 17 档 profile 目录（14 视频档 + 3 增强档），离线 PLAN 全部通过。
- 离线门禁：`test_osd_render` 370/0、`test_osd_studio` 51/0、`test_osd_budget` 32/0、`test_core` 25/25、`test_m3_state` 8/8、`test_bootrehearsal` 通过；`ready_check` 12 步 11 ok / 0 failed / 1 skipped（verdict `ready-for-camera`）。体积预算：`S9CORE` 43,588 / 49,152 B（软限），距 64 KB 硬限余 21,948 B。

### 验证状态与上机注意

- 离线门禁与彩排全部通过；据 [102 OSD 功能开发与模块验证 SOP](../04_osd_developer_docs/102_OSD功能开发模块验证SOP.md) 第 11 节，2026-12-16 真机验证已完成（`--osd 1` 实机验收与运行时热插拔回卡按机主确认记为已验证；上游仓库尚未落地该轮的现场报告 JSON / 证据 manifest）。
- 上机前请先清空 SD 卡上的旧第三方文件。键码表 `0x116525C74`、OSD 帧缓冲 `960x640 ARGB8888`、图层钩子入口与三道硬门禁等实现细节及排障方法见 [开发者文档索引](../04_osd_developer_docs/README.md)。

上游随包中文原说明见压缩包内 `S9MOD_OSD/说明.md`；本文件为其双语索引与校验记录。

---

## English

This directory carries the **unmodified** latest OSD firmware package from the **lumix-s9-end** project (generated **2026-12-16 19:53**).

- Archive: [S9MOD_OSD_最新固件包.zip](S9MOD_OSD_最新固件包.zip)
- Size: `135,748` bytes
- Archive SHA-256: `93202c28d34550c3494d88a8bef77855f3359c6ffcadc68de99a126c161c482a`
- Baseline: S9 body **0210**, Stage 1 pure offline image (**does not write camera flash**)
- Status: **all offline gates and rehearsals pass; real-device verification on 2026-12-16 has been confirmed by the owner** (`--osd 1` live acceptance and runtime hot-plug return-to-card recorded as verified; a field report JSON / evidence manifest is still pending upstream)

### Archive layout

```text
S9MOD_OSD/
├── 卡配置A_热键Q默认/     # Config A, osd = 0: hotkey-Q wake by default
│   ├── S9AUTO.BIN         # 1,148 B   autostart loader
│   ├── S9CORE.BIN         # 43,588 B  extended-menu core
│   ├── S9MOD.PKG          # 50,440 B  site/config payload (A)
│   └── S9MOD.TXT          # 606 B     config (A)
├── 卡配置B_OSD开启/       # Config B, osd = 1: persistent menu/overlay
│   ├── S9AUTO.BIN
│   ├── S9CORE.BIN
│   ├── S9MOD.PKG          # B variant
│   └── S9MOD.TXT          # B variant
├── 预览/                  # five PNG previews of the Chinese OSD
└── 说明.md                # original upstream Chinese notes
```

Both configurations share the same `S9AUTO.BIN` and `S9CORE.BIN`; only the `osd_enable` bit in `S9MOD.PKG` / `S9MOD.TXT` differs. **Pick exactly one configuration**; do not mix files from A and B.

### SHA-256 checksums

| File | Config | SHA-256 |
| --- | --- | --- |
| `S9AUTO.BIN` (1,148 B) | shared A/B | `068fcbf9a0cb7a88432dd85a84e4b335dfb81cfaad7e17f681306fb9487c1536` |
| `S9CORE.BIN` (43,588 B) | shared A/B | `4defe98a9f59ab82cd54102062f863d9c07e5365f1a4288ac70efb28af534699` |
| `S9MOD.PKG` (50,440 B) | A, hotkey-Q default | `45fe1bf8fb978a4709e7c47a90433f64435e0bfcfd324be78c6038668ec077c0` |
| `S9MOD.PKG` (50,440 B) | B, OSD always on | `9e1a624368c8639b0773b4d4b5177e5c8b2cac3340c22c13b53e5a04babc8c49` |
| `S9MOD.TXT` (606 B) | A, hotkey-Q default | `8f6d7f8011f3373f78f6d94835ccff948f6e63ddf4df377389891c81506f905d` |
| `S9MOD.TXT` (606 B) | B, OSD always on | `f16656a09cfd65277fd2f82f9d87b296a72a48d359eb3c111c07e64c4d791297` |

### Manual SD-card deployment

1. Extract `S9MOD_OSD_最新固件包.zip`.
2. Choose **one** directory: `S9MOD_OSD/卡配置A_热键Q默认/` (hotkey-Q wake by default) or `S9MOD_OSD/卡配置B_OSD开启/` (menu/overlay always on).
3. Copy **all four files** from that directory — `S9AUTO.BIN`, `S9CORE.BIN`, `S9MOD.PKG`, `S9MOD.TXT` — into the **SD card root**.
4. Clear old third-party files from the SD card before testing on a camera. Do not mix this package's `S9AUTO.BIN` with the `prores_alli` files (`S9AUTO.BIN` + `S9PRMR.DAT`).

> Note: menu `[4]` of the one-click tool currently deploys only `prores_alli`; copy this OSD pack manually as above.

### Highlights (from the original package notes)

- Four-tab Chinese multi-level menu: Video Mode / Quality Unlocks / Extended Settings / System Management, with a bottom help bar.
- System Management has five rows: restore factory settings, disable the extended menu, target firmware 0210, loaded profile count (17 = 14 video + 3 enhanced), read-only disclaimer.
- Extended Settings adds “menu wake key” with six choices: `DISP+Q` / hold `Q` / hold `LUT` / `AF-ON+Q` / hold `DISP` / Playback+`DISP`.
- 17-entry profile catalog (14 video + 3 enhanced), all offline PLAN checks pass.
- Offline gates: `test_osd_render` 370/0, `test_osd_studio` 51/0, `test_osd_budget` 32/0, `test_core` 25/25, `test_m3_state` 8/8, `test_bootrehearsal` pass; `ready_check` 12 steps: 11 ok / 0 failed / 1 skipped (`ready-for-camera`). Size budget: `S9CORE` 43,588 / 49,152 B (soft limit), 21,948 B below the 64 KB hard limit.

### Verification status and deployment notes

- All offline gates and rehearsals pass. Per section 11 of the [102 OSD Development and Module Verification SOP](../04_osd_developer_docs/102_OSD_Dev_SOP_EN.md), real-device verification on 2026-12-16 has been completed: `--osd 1` live acceptance and runtime hot-plug return-to-card are recorded as verified by the owner's confirmation. The upstream repository has not yet landed a field report JSON / evidence manifest for that round.
- Clear old third-party files from the SD card before testing. For implementation details and troubleshooting around the key-code table `0x116525C74`, the OSD framebuffer `960x640 ARGB8888`, the layer-hook entry and the three hard gates, see the [developer documentation index](../04_osd_developer_docs/README.md).

The original Chinese notes are inside the archive at `S9MOD_OSD/说明.md`; this file is the bilingual index and checksum record.
