# OSD 快速迭代工作流（JSON 单一真源 + 质量守卫 + 金标准 + Watch）

## 1. 数据流

```text
data/osd_ui.json
   └─ kit/s9mod/osd_config.py（结构、位域、矩形、字符串长度校验）
        └─ kit/s9mod/osd_spec.py（强类型常量 + 编译期二进制表）
             ├─ host: kit/s9mod/osdrender.py（预览、交互实验）
             └─ target: arm/src/codex_core.py + arm/src/codex_osd.py
                  └─ S9CORE.BIN 内置表 + 点阵字库（机内零外部文件依赖）
data/osd_golden/*.png + manifest.json（四场景逐像素/逐字节回归基线）
```

运行期仍是静态编译表，不引入外置数据包；`data/osd_ui.json` 只在构建、预览、
质量检查和字体烘焙时读取。二进制接口保持原值：`S9MOD.PKG` 50440 B、
`S9AUTO.BIN` 1148 B；`S9CORE.BIN` 因加入 Q 专用热键路由、暖重启幂等续用与 Layer 0 持有期受控刷新为 43588 B，
仍显著低于 48 KB 软门禁。默认唤醒项为“按Q键”，由 P06 按键钩子专用吞 Q 并置请求；
长按/组合预设同样走 P06 挂钩，长按档由 worker 计拍判定。

## 2. 改一个界面，只要三步

```powershell
# 1) 改 data/osd_ui.json 的 theme / layout / text / tabs / ext_settings / profiles
python -X utf8 s9.py osd-check --json               # 静态质量门禁
python -X utf8 s9.py osd-preview --out build --json  # 约 6 秒导出四张 PNG

# 可选：连续改文案/颜色时，另开终端
python -X utf8 s9.py osd-preview --watch --tab all --out build
# 保存 data/osd_ui.json 或 data/osd_cjk_font.json 后自动重载、重审、重画；Ctrl+C 退出
```

新增汉字后，先补齐点阵字库，再跑 `osd-check`：

```powershell
python -X utf8 s9.py osd-font --update --prune --json
```

有意改变界面后更新金标准并复核：

```powershell
python -X utf8 s9.py osd-preview --update-golden --json
python -X utf8 s9.py osd-preview --check --json
python -X utf8 tests/test_osd_studio.py
python -X utf8 tests/test_osd_render.py
python -X utf8 s9.py make
```

## 3. `data/osd_ui.json` 能改什么

- `theme`：面板三态（深色半透/纯黑实底/通透悬浮）、页眉、侧栏、选中红、正文、
  弱化文字、描述栏与边框颜色。
- `layout`：面板位置/尺寸、页眉页脚高度、侧栏宽度、标签与列表几何、游标、徽章、
  滚动条、当前模式摘要区、底部说明栏。页眉标题/页码、标签图标/文字、右对齐值与
  页脚状态等装饰坐标由面板几何推导，无需改代码。
- `text`：标题、当前模式、原厂默认、热键前缀、页脚提示、开启/关闭/已启用、
  `---` 与状态正常/异常/前缀等 UI token。
- `tabs` / `ext_settings` / `system_items`：四栏标题与中文说明、扩展项的位域
  `shift`/`mask`、选项文字与描述、系统动作。当前 ARM ABI 约束：第三项必须为
  可调 `wake_key`（bits4..6），系统动作顺序固定为四个已实现动作。
- `profiles`：按 `profile_id` 覆盖机内中文名/短名/说明，未命中时回退包内 ASCII
  标签；不改 `S9MOD.PKG`。
- `frames` / `icons`：固定框架矩形与 16×16 侧栏图标字形。
- 屏幕 960×640、stride `0xF00`、pixel_fmt `0x15`、ASCII 5×7、中文 26×26（相对 16×16 放大 62.5%，步进 27 px）
  属于固件/显示接口契约，不允许通过 JSON 改动。

## 4. 质量守卫（`osd-check`）

- 字库覆盖：收集全部可显示文案的汉字并核对 193 个 26×26 字形，缺一字即失败。
- 宽度/溢出：逐条核对页眉、四栏标签/标题/说明、二十二项目录的档位名称/短名/说明、扩展项与
  选项、系统项、底栏文案；OSD-ENC 编码上限 95 B，并对光标/徽章/值区做静态布局
  检查。
- 对比度：实际成对的前景/背景按 WCAG 相对亮度计算，低于 3.0 为错误，低于 4.5
  为警告；当前 14 组最低为 5.05（弱化文字 vs 通透悬浮面板）。
- 当前基线：105 条文案、193 个汉字、0 错误、0 警告、9 张编译表。

## 5. 金标准与热重绘

- `data/osd_golden/manifest.json` 记录四个场景的 tab/cursor/行数、帧缓冲 sha256、
  PNG 字节数/sha256 与像素 sha256。`--check` 做三层比较：当前渲染帧缓冲哈希 →
  PNG 回读后与当前帧逐像素比较 → 重新编码的 PNG 字节比较。
- 覆盖场景：视频模式（video）、画质解锁（image）、扩展设置（extended，默认焦点
  在唤醒按键）、系统管理（system）。
- `--watch` 轮询 `data/osd_ui.json`、字库 JSON 和 OSD 相关源码的
  mtime/size 指纹；变更后热重载配置/字库/渲染器。`data/osd_ui.json` 先通过
  `osd_config` 校验；坏配置只打印错误并保留上一张 PNG，不退出、不中断监听。
- 当前 watch 实测：单栏进程启动、初始绘制、2.6 s 监听窗口内 touch
  `data/osd_ui.json` 触发 1 次重载并完成重绘，整进程耗时 3.86 s。

## 6. 当前产物基线

| 文件 | 大小 | sha256 |
|---|---:|---|
| `S9AUTO.BIN` | 1148 B | `068fcbf9a0cb7a88432dd85a84e4b335dfb81cfaad7e17f681306fb9487c1536` |
| `S9CORE.BIN` | 43588 B | `4defe98a9f59ab82cd54102062f863d9c07e5365f1a4288ac70efb28af534699` |
| `S9MOD.PKG` | 50440 B | `45fe1bf8fb978a4709e7c47a90433f64435e0bfcfd324be78c6038668ec077c0` |
| `S9MOD.TXT`（卡配置 A） | 606 B | `b5384a25ae638d79fba939618d8ba28eefb82cfd9cc4842f456ac46bd0693372` |

卡配置 A 合计 93,098 B；卡配置 B 的 `S9MOD.PKG` / `S9MOD.TXT` 分别是 `9e1a624368c8639b0773b4d4b5177e5c8b2cac3340c22c13b53e5a04babc8c49` / `a426be6a17528ecb6d7b9a4e3aea9c4dee486fe92bb0e7dc2ad1b0c35b6df8a6`，总长同为 93,098 B。任何配置修改在 `s9.py make` 前都不会改变卡镜像；若修改了编译期
界面数据，`S9CORE.BIN` 的哈希会随 `S9MOD.TXT` 一起更新，而 `S9MOD.PKG` 与
`S9AUTO.BIN` 应保持不变。

## 7 · 不一致时先看差异摘要（P1）

`s9.py osd-preview --check --json` 不再只报“不一致”：当 PNG 像素与金标准不同，会给出差异像素总数、首个差异的 `(x, y)` 与像素偏移、期望/实际 ARGB，并按九类区域统计：

- `header`、`sidebar`、`list`、`description`、`scrollbar`、`footer`、`panel_rest`、`outside_panel`、`other`。
- 若帧缓冲哈希变了但解码后像素一致，摘要会明确标注是容器/编码字节差异，提示先检查 PNG 写出而不是渲染。
- 分类逻辑在 `kit/s9mod/osd_studio.py` 的 `compare_frames()`；`tests/test_osd_studio.py` 用颜色改动、局部文本改动与篡改 PNG 覆盖了这条路径。全分辨率 `--check` 仍是合并门禁；`--draft-scale` 草稿缩放暂缓，不写金标准。

## 8 · 冻结一轮真机镜像（P1）

```powershell
Set-Location D:\DSH\work\lumix-s9-end
python -X utf8 tools/evidence_pack.py --json
python -X utf8 tools/evidence_pack.py --out build/evidence_packs/field-2026-12-15 --json
```

- 默认目录 `build/evidence_packs/<UTC时间>/`；拒绝写入已有非空目录，避免两轮镜像混包。
- 包内 `manifest.json` 记录逐文件 sha256 与字节数：`cards/card/`、`cards/card_osd/` 八件、`osd_ui.json`、四张预览、可选最近 `tests/test_report.json`；缺预览/测试报告只记 `warnings`，不修改任何产物。
- 工具完全离线只读 `build/` 和 `data/osd_ui.json`，不接触相机、串口或 SD 卡。真机反馈按 [`docs/98_真机问题采集模板.md`](98_真机问题采集模板.md) 填写一题一 JSON，并与本包一起交接。

## 9 · 改字形前先看体积预算（P2.3）

`python -X utf8 -m kit.s9mod.osd_budget` 输出当前 `S9CORE.BIN` 的完整预算：文件/体字节数、S9OSD 体长与偏移、ASCII/CJK 字体、九张编译期数据表，以及距 48 KB 软限/64 KB 硬限的余量；带 `delta` 与已上卡基线 `data/osd_budget_baseline.json` 相比。第一次建立基线用 `--write-baseline`（属于有意确认的发布动作，不是常规命令）。`s9.py osd-check --json`、`s9.py make --json` 的 payload 都带 `budget`，超软/硬限在构建期失败并说明哪一项越界。

当前基线（43588 B / 软限 49152 B）：字体占 23152 B（480 ASCII + 22672 CJK，218 字），九张数据表合计 2436 B，OSD 非字体绘制代码 2044 B；因此新增 10 条文案前先看 `str_pool`/`tab_meta` 等表的 delta，新增汉字按 104 B/字（26 行 × 4 字节/行）估算。

## 10 · 改补丁前先看可解释审计（P2.4）

`python -X utf8 tools/patch_audit.py` 从 `patchflow.tier_table()/entries/capability_gate/conflict_gate` 生成 [`docs/49_补丁可解释审计.md`](49_补丁可解释审计.md)、[`docs/49a_补丁地址对照表.md`](49a_补丁地址对照表.md) 与 `data/patch_audit.json`；只读一个档位用 `--tier <tier>`（例如 `--tier S2_cs6k_25p` 查该档每个站点的 `apply->` / `restore->` / 只读期望 / scratch 跳过项），核对产物是否与代码同步用 `--check`。当前基线：23 个可用 Profile、3322 个站点、114 个分块、0 个静态问题；跨档共用地址 565 个，其中 295 个补丁目标不同，切换档位前必须先逆序回滚旧档。
