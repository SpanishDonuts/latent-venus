# 102 · lumix-s9-end OSD 功能开发与模块验证 SOP

> 适用：在 `D:\DSH\work\lumix-s9-end` 上新增/修改一项 OSD 功能或模块，并完成验证与交付。配套 [`101_OSD固件开发者手册.md`](101_OSD固件开发者手册.md)（原理与代码地图）。本 SOP 只写「怎么做、怎么验、怎么停」。

---

## 0. 一句话流程

**定级 → 改 JSON 或汇编 → 秒级主机验证 → 编译 + 金标准核对 → 对应子套件回归 → 两条 `make` → 四道闸门 → 证据包 → 真机（人类确认）→ 现场回报分流。**

---

## 1. 前置环境

```powershell
Set-Location D:\DSH\work\lumix-s9-end
python --version                      # 实测 3.14
python -X utf8 s9.py make --check     # 必须 PASS
python -X utf8 s9.py osd-check --json # ok=true, errors=[], warnings=[]
python -X utf8 tools/doc_sync_check.py # 必须 PASS（修改后新哈希已同步）
```

- 离线即可完成 §2–§7；真机 §8 必须人类明确确认后才能执行。
- 默认所有命令是只读/离线；只有 `make`、`--update-golden`、`--apply`、串口脚本会写文件或设备。

**任务定级（先定级再动手）**

| 级别 | 改动范围 | 必跑 |
| --- | --- | --- |
| L0 文案/布局 | `data/osd_ui.json` 的 text/layout/theme/frames/profiles 文案 | `osd-check` → `osd-preview` → `osd-preview --check` → `test_osd_render.py` → 两条 `make` → `doc_sync_check` → `ready_check` |
| L1 新控件/动作 | 上述 + `system_items`/`ext_settings`/`tabs` 增删、新动作 | L0 + `test_osd_studio.py`、`test_osd_budget.py`、`test_m3_state.py`、`test_core.py` |
| L2 渲染/字库 | `osdrender.py`、`codex_osd.py`、`codex_core.py` 绘制与输入、`osd_cjk_font.json` | L1 + `rehearse_ours`/`test_bootrehearsal.py` + 金标准三层 |
| L3 补丁/Profile/Stage-1 | `pkg.py`、`patch_inventory.json`、`verified_profiles.json`、`codex_boot.py` | `test_pkg.py`、`test_core.py`、`test_m3_state.py`、`test_bootrehearsal.py`、`ready_check --json`、全量 `run_all.py`（26.7 min） |

---

## 2. 开发路径 A：声明式改动（L0/L1，90% 的情况）

**原则**：能改数据就不改代码；只改 `data/osd_ui.json`（+ 新汉字时改字库），渲染器与汇编自动跟随。

### 2.1 步骤

1. 读 §4.1 结构（开发者手册）确认要改的键；`tabs`/`system_items` 顺序与 `wake_key` 位域是固件契约，不许动。
2. 改 `text` / `layout` / `theme` / `frames` / `profiles[i].name|short|desc`。单串 OSD-ENC 上限 **95 B**，`osd-check` 直接报超限。
3. 新增汉字 → 放进 `data/osd_cjk_font.json`（或 `osd-font --update --prune` 从 TTF 烘焙；需要 Pillow，仅这一步）。
4. 改完立刻看：

```powershell
python -X utf8 s9.py osd-check --json
python -X utf8 tools/patch_audit.py --json      # 只读核对清单
```

5. 目视：`build/m3_osd_preview.png`（视频模式）、`m3_osd_image_preview.png`、`m3_osd_ext_preview.png`、`m3_osd_sys_preview.png`、`m3_osd_disclaimer_preview.png`（免责声明视图）。改一个预览函数会覆盖旧 PNG——重新导一次即恢复。
6. 金标准核对：`s9.py osd-preview --check --json`。只有**有意改视觉**才 `--update-golden`，并在报告里写明哪几张变了。
7. 回归：L0 跑 `tests/test_osd_render.py`；L1 再加 `test_osd_studio.py`、`test_osd_budget.py`、`test_m3_state.py`，以及 `test_core.py`（817 s）。
8. 进入 §7 收尾。

### 2.2 实时预览（改 JSON 即刷）

```powershell
python -X utf8 s9.py osd-preview --watch --tab all --out build
python -X utf8 s9.py osd-preview --watch --tab sys --out build   # 只盯系统管理页
```

- 监听 `data/osd_ui.json`、`data/osd_cjk_font.json`、`osd_config.py`、`osd_spec.py`、`osd_font.py`、`osdrender.py`、`osd_studio.py` 的 mtime+size 指纹；**只导出发生变化的场景 PNG**；JSON 语法错、缺字、文案超宽不崩，只在终端打一行错误并保留上一张图；Ctrl+C 退出。
- 实测：`--tab video` 导出 `frame 37536`；`--tab sys` 导出 `frame 34560`；每轮 1–2 s。
- 自动化迭代：`osd_preview --out <dir > --view <0..5> --file <stem> --json --no-print`。
- 预览索引：0 视频模式、1 图像质量、2 扩展设置、3 系统管理、4 免责声明、5 操作确认弹窗。

### 2.3 新增一个开关/菜单键（L1 清单）

1. `data/osd_ui.json`：`ext_settings` 加项，声明 `shift/mask/default/aug_aug`；**只会出现 3 种恒定色**，不新增动作、不新增按键、不新增状态字。
2. 若改系统栏动作 → 改 `system_items[i]` 并确认机内动作表已实现。
3. 断言：`tests/test_osd_render.py`（主机绘制）、`tests/test_osd_spec.py`、`authentic/test_...`（机内视图一致）、`tests/test_codegen.py`（`__md_pool_str` 常量池偏移覆盖新字面量，135 个，新增字符串 → 243 个）、`run_all.py --only`。
4. 验证：`s9.py osd-exp --json` 列出操作后 FullPass 仍包含全部原断言（信任边界清单）。
5. 进入 §7。

---

## 3. 开发路径 B：渲染 / 状态机 / 词法表改动（L2）

- 先看 `docs/91_OSD与按键接口契约.md`（M3 状态、动作、热键、刷新顺序）与 `tests/_bag_src.py` 的 OSD 族常量。
- 改绘制 `osdrender.py` 与 `codex_osd.py` 必须**同步同 Formula**；改完先 `osd-preview --check`，再用 `test_osd_render.py` 的逐字节等价断言。
- 改状态机 `codex_core.py`：状态字 `ST_M3_*` 是唯一判据；先 `tests/test_m3_state.py`（301.9 s），再 `tests/test_core.py`（817.6 s）。
- 改汇编只允许用 `a64sim.py` 基线指令/寻址（`_assert_baseline_instrs`，`only_allow_baseline=True`），且在 `docs/100` §5 登记语义核对对象。
- 改入口 = 换被钩函数**第一条指令**的 4 字节字（`br → br`）；不许就地改函数体（会让 USB-CDC `WriteFile failed`）。判断失败必须 `br` 回 `hooked+4`。
- 改完跑 `s9.py rehearse --ours --no-print --json`（22375 步、16 调用）与 `test_bootrehearsal.py`（最后跑，会重写 `m3_osd_preview.png` 为系统页演示截图），再进 §7。

---

## 4. 开发路径 C：新增/修改 Profile 或补丁站点（L3）

1. 站点必须来自 `data/patch_inventory.json` 实测基线；地址从 `codex_core.py` 常量取，**不手算**，不写 `hook-4`（`HOOK_ORIGINAL_BYTES = d3e9ff97b6320394` 是落点起 8 字节）。
2. 视频类 Profile `kind=2` 必须互斥（新档先逆向还原旧档站点）；独立增强 `kind=1` 不改 `active_mode_id`。
3. 每 op：预检原值/地址冲突/scratch → 写 → 回读 → 逆序还原。
4. `pkg-build` → `test_pkg.py` → `rehearse --ours` → `ready_check --list` / `--json` → 全量 `run_all.py`。
5. 同步三份规范入口的产物哈希；`doc_sync_check` 必须 PASS。
6. 断言矩阵与覆盖：`python -X utf8 tools/audit_matrix.py --check` 与 `docs/48`；覆盖到「Gate Coverage / Tier Nice / Statement Coverage」由 `tests/test_bootrehearsal.py` 产生。
7. 证据包：`tools/evidence_pack.py --out build/evidence_packs/issue_<编号>/ --json`（拒绝覆盖非空目录）。

---

## 5. 离线门禁清单（按改动级别跑，不等价于全量）

| 门 | 命令 | 覆盖 | 何时 |
| --- | --- | --- | --- |
| JSON 校验 | `s9.py osd-check --json` | 9 表、字库、对比度、预算、几何 | 每次 |
| 金标准三层 | `s9.py osd-preview --check --json` | fb sha / PNG 逐像素 / PNG 回读 | 每次视觉改动 |
| 双渲染器等价 | `tests/test_osd_render.py` | 370 断言 | L0+ |
| Studio/预算 | `tests/test_osd_studio.py`、`test_osd_budget.py` | 51 / 32 项 | L1+ |
| 状态机 | `tests/test_m3_state.py` | 状态字、按键事件 | L1+（301.9 s） |
| 构建链 | `tests/test_core.py` | Stage-2 装配与 unwind 仿真 | L1+（817.6 s） |
| 全链路 | `s9.py rehearse --ours` / `tests/test_bootrehearsal.py` | 22375 步、16 调用 | L2+（240.7 s） |
| 一键闸门 | `tools/ready_check.py --json` | 11 步：复刻 OSD/开机、基线、档位、重建、审计 | 交付前 |
| 文档同步 | `tools/doc_sync_check.py` | 三份入口哈希 + 相对链接 | 改产物后 |
| 覆盖矩阵 | `tools/audit_matrix.py --check` | 断言/测试追踪 | 改测试后 |
| 全量回归 | `run_all.py [--only X] [--report 路径]` | 66 套 | L3 与阶段收尾 |

**通过判据**：`osd-check.ok == true`；`ready_check` 退出码 0 且 `verdict == ready-for-camera`；`doc_sync_check` 0 FAIL；`audit_matrix --check` 一致；`run_all` 0 FAIL；证据包 manifest 文件齐全且 sha256 与 `build/card*` 匹配。

**测试输出判据**：每个套件以 `CHECK <总数> FAIL <失败数>` 收尾，必须 FAIL 0；`run_all.py --report` 写 JSON（每项含名字、退出码、耗时、输出尾部）。不要只看退出码不看 `FAIL`。

**耗时实测（2026-12-16）**：osd-check 1.81 s；osd-preview 4.26 s；make --osd 1 2.04 s；make --check 2.28 s；doc_sync_check <1 s；test_osd_render 约 10 s 级；test_core 817.6 s；test_m3_state 301.9 s；test_bootrehearsal 240.7 s；run_all 26.7 min（3 套占 85%）。

---

## 6. 金标准与哈希纪律

- `data/osd_golden/manifest.json` 记录四场景 `png_sha256` / `fb_sha256` / 尺寸 960×640；`osd-preview --update-golden` 只在有意改视觉时用。
- 产物哈希只放在三份规范入口（`README.md`、`HANDOFF_AI.md`、`docs/95`）；`doc_sync_check.py` 校验全部 8 个文件（S9AUTO/S9CORE/S9PKG A 与 B/S9MOD.TXT A 与 B + 版本常量）与 `worker_build_fingerprint`。
- 经验：**静态文案会过期**。`data/osd_ui.json` 的 `system_items`「已加载配置数」写 `18`，但 `osdrender.py:796` 用 `len(mode_labels)+len(indep_labels)` 实时算，`codex_core.py` `__md_sys_cnt` 用 `M3_MODE_COUNT+M3_INDEP_COUNT`；加 Profile 时两处都要对。`osd_spec.SYS_DESC_ITEM` 与 `SYS_DESC_INDEX` 会按 `text`/`desc` 重排描述，文档计数以其为准。

---

## 7. 收尾与交付（每次都做）

```powershell
python -X utf8 s9.py make --osd 0
python -X utf8 s9.py make --osd 1 --output build/card_osd
python -X utf8 s9.py make --check
python -X utf8 s9.py cardlayout --json        # 确认 S9CORE / S9MOD.PKG / S9AUTO 识别
python -X utf8 tools/doc_sync_check.py         # 0 FAIL
python -X utf8 tools/audit_matrix.py --check   # 一致
python -X utf8 tools/ready_check.py --json     # verdict ready-for-camera
# 如需冻结证据
python -X utf8 tools/evidence_pack.py --out build/evidence_packs/issue_<编号>/ --json
```

- 改 `data/osd_ui.json` 后 `make --check` **不会自动重编** `S9CORE`——必须显式跑两条 `make`。
- 证据包内容：`manifest.json`（card A、card B、osd_ui、四张预览、test_report、ready_check 等 sha256）+ 实际文件。真机回报先 `prepare_preview_packet --out <目录>`，再按 `docs/98` 的一题一 JSON 填。
- 设备级操作（刷码、串口、供电、回原厂）由人类执行；把结果填回 `docs/99`/`docs/98` 的字段，不要只发「不行」。

---

## 8. 真机验证（人类执行，AI 只做离线准备）

**安全红线（不可绕过）**：仅 RAM 写；EEPROM 禁区 `0x10F810000..0x10F9163FF` 一字节不碰；固件必须 0210；卡上只放自有 4 文件；断电拔电池 = 100% 原厂。

1. 人类确认当前固件指纹为 0210 与 MD5 匹配。
2. 卡目录 `build/card/`（A，`--osd 0`）与 `build/card_osd/`（B，`--osd 1`），各有 `S9AUTO.BIN / S9CORE.BIN / S9MOD.PKG / S9MOD.TXT`。
3. 按 `docs/94` 的阶段顺序执行：阶段 1（SSL23 State 8 底座）→ 阶段 2（`osd=0`）→ 阶段 3 冷启动 `Q` 键/长按 → 阶段 4 `--osd 1` 实机验收。
4. 每项真机结论必须写出：验证命令、观察窗口、原始输出字段、结论范围；没有实际跑过的功能不许写「通过」。
5. 验后：退出服务模式，`0x9340` 收尾，拔插 USB 重新枚举，**拆电池 30 秒**再重启以确认补丁清除；回读关键站点对比基线字节。

---

## 9. 失败分流（先读证据再下结论）

| 现象 | 先读 | 处置 |
| --- | --- | --- |
| `osd-check` 报错 | `missing_glyphs` / `errors` | 补字、缩文案、修位域或几何；不放宽门禁 |
| `--check` 金标准不一致 | `compare_frames()`：差异像素、首个 `(x,y)`、九类区域 | 有意→`--update-golden`；否则修渲染公式 |
| `make --check` FAIL | 是否忘了显式 `make` | 两条 `make` 再查 |
| `doc_sync_check` FAIL | 哪份入口少了哪一行哈希/哪个相对链接 404 | 同步哈希表、修链接 |
| `audit_matrix --check` FAIL | 断言/测试变化 | `tools/audit_matrix.py` 重新生成后复查 |
| `ready_check` 退出码 3 | `steps[]` 中不相符的 verdict 与证据 | 依证据修复，不跳过步骤 |
| `ModuleNotFoundError: kit` | 直接跑了 `tests/*.py` | 用 `run_all.py`（自动加 `PYTHONPATH=<根>`） |
| `MenuError: 找不到 4:2:2 兄弟表` | `tools/_422_tables.py` 是否被移走 | 它必须在 `tools/` |
| 真机无投影/不弹菜单 | `ST_M3_NO_OSD / NO_EVQ / FB_*` 状态字 | 查 P07 保活、P06 钩子、Layer 0 属性 |
| 串口卡死 / `WriteFile failed` | 是否就地改了函数体 | 停止；只用入口 4 字节钩子；断电回原厂 |

**报告格式（真机问题一题一 JSON）**：`title / kind(bug|improvement) / environment(fw/model/card) / preconditions / steps / timing(held_ms) / expected / actual / reproducibility / attachments / artifacts(manifest) / hypothesis / triage`。分类建议：`boot`、`patch`、`osd_render`、`osd_input`、`persist`、`card`。**不要只说「不行」**——附上字段、截图与时间窗。

---

## 10. 环境与效率

- **唯一入口**：`python -X utf8 s9.py <子命令>`；`run_all.py` 自动补 `PYTHONPATH`（Windows 未经过商店别名路由）。
- **分层跑**：改表现层只跑 OSD 两套（秒级）；改汇编才跑慢套件；全量 `run_all.py` 26.7 min 只在阶段收尾。
- **并行/缓存暂缓**：`run_all --jobs` 与中间草稿缩放会破坏 `build/m3_osd*.png` 与逐字节回归，尚不能开。
- **不要手改 `build/` 下产物，不要删归档**（`archive/dev_scratch/` 只读，不参与构建/测试）；新草稿放项目外或归档区。
- **草稿/临时文件**：历史 132 个 `build/_` 文件已移入 `archive/dev_scratch/build_tmp_20261216/`；`build/_doc_*.py` 是本轮生成的只读核查脚本，可删。

---

## 11. 验证结论与未验证边界

**已验证（离线，2026-12-16）**：`osd-check`（109 文案 / 204 必用字 / 218 字形 / 0 错 0 警）、`osd-preview --check` 三层金标准、`test_osd_render.py`（370 断言）、`test_osd_studio.py`（51）、`test_osd_budget.py`（32）、`test_osd_spec.py`、`test_osd_config.py`、`test_m3_state.py`、`test_core.py`、`test_bootrehearsal.py`（最后跑，会重写预览 PNG）、`run_all.py` 66 套、`ready_check`（11 步）、`doc_sync_check`、`audit_matrix --check`。

**真机（2026-12-16，主人确认）**：本轮真机验证已完成（`--osd 1` 实机验收与运行时热插拔回卡按主人确认记为已验证；`docs/94` 阶段 3/4 的「待跑」状态自此更新）。仓库尚未落地该轮的现场报告 JSON / 证据 manifest，补录后写入 `build/evidence_packs/` 并在本段引用其 manifest sha256。

**待办（不影响本 SOP 执行）**：`data/osd_ui.json` 的「已加载配置数」静态值 17→18 已改（实时数为 18）；两条 `make` 尚未重新执行（下次 `make` 即带上）；P2 声明式动作表与构建缓存未开工。

> 英文版：[`102_OSD_Dev_SOP_EN.md`](102_OSD_Dev_SOP_EN.md)（开发者手册英文版：[`101_OSD_Dev_Manual_EN.md`](101_OSD_Dev_Manual_EN.md)）。双语内容一致，修改时两边同步。
