# 03_osd_firmware_pack — S9 通用扩展菜单（多语言 OSD）固件包 / S9 Universal Extended Menu (Multi-Language OSD) Firmware Pack

[中文](#中文) · [English](#english)

## 中文

> 现已升级为 **通用多语言 OSD 扩展菜单**：同一套核心能力与 `S9MOD.PKG` / `S9AUTO.BIN` / `S9MOD.CFG` 载荷，**按需选择对应语言包解压到 SD 卡根目录即可**。不同语言包请勿混拷，也不要与独立 `prores_alli` / `sd_playback_fix/S9AUTO.BIN` 混用。

### 版本选择表

| 语言 / 版本 | 压缩包 | 大小 | `S9CORE.BIN` | 状态 |
| --- | --- | ---: | ---: | --- |
| **English UI · 最新（`B_RC31_EN`，15 档）** | [S9_0210_B_RC31_EN.zip](S9_0210_B_RC31_EN.zip) | `36,312 B` | `49,512 B`（软余量 `3,736 B`） | 纯 ASCII，离线全通过；待真机复验 |
| **中文界面 · 最新（`B_RC31`，15 档）** | [S9_0210_B_RC31.zip](S9_0210_B_RC31.zip) | `36,171 B` | `49,520 B`（软余量 `3,728 B`） | 离线全通过；待真机复验 |
| **旧版回退（`B_RC27_EN` / `B_RC27`，13 档）** | [EN](S9_0210_B_RC27_EN.zip) / [CN](S9_0210_B_RC27.zip) | `37 KB` | `53 KB` | 上一版 GitHub 包（不含 RC28–RC31） |
| **历史基线（2026-12-16 中文版）** | [S9MOD_OSD_最新固件包.zip](S9MOD_OSD_最新固件包.zip) | `135,748 B` | `43,588 B` | 原档保留；2026-12-16 机主确认真机通过 |

### 最新版本：`B_RC31` / `B_RC31_EN` 通用双语言扩展菜单（2026-12-24，15 档）

> **`B_RC27 → B_RC31` 核心变更**：
> - **`B_RC27_FIX`**：修复**冷启动无法开启/自动恢复 ProRes (`S0B FW`)**（冷启动 `SCRATCH_MENU` `0x11E5B4000..0x11E5B6000` 为 `0xFF`+位翻转，新增 `__indep_cold_menu_stock`；用户已真机确认修复）。
> - **`B_RC28` / `B_RC28_FIX`**：新增 **ARRI LogC3 V3 71Q** 双曲线（`0x0113` K1 标准原厂 / `0x0114` SOFT 实测特化，互斥自动切换，`13 → 15` 档），并合入冷启动 ProRes 修复；`S9CORE.BIN` 软余量由 `100 B` 释放至 `3,728 B`。
> - **`RC29`**：**原生照片格调菜单整合**，重排 `listA` / 动态 `listB` (`0x11C902600`) / 动态 `listC` (`0x11C902800`)，ARRI 紧跟 V-Log 之后且加入 MY1–MY10 基础格调（真机已验证菜单、MY1 及实时 LUT 预览成片）。
> - **`RC30`**：清除 P06 两处共享位掩码的 **bit 37**（`0x11C8DC37C: F2C00402→F2C00002`、`0x11C8DC4B8: F2C00403→F2C00003`），修复 `LOGC3` 标记 LUT 跳回 V-Log。
> - **`B_RC31`（本版）**：修复 **ARRI LogC3 开启后无法在 OBS 菜单关闭**（P06 运行时 `0x11c5d8510` 会改写 16 B 照片格调描述符 `byte +2` 可见性标志 ∈ `{1,2,4}`，旧版严格比对返回 `ST_M3_PRECHECK`）；新增 `__ps_desc_match_at` 仅放行指定表内 16 B 对齐描述符的 `byte +2 ∈ {1,2,4}`，接入 `__vo_patch` / `__indep_applied` / `__pre_patch`。直接复用 `RC30-stock` `S9MOD.PKG`。

- 详细发布说明（含完整校验与验收清单）：[RELEASE_NOTES_B_RC31.md](RELEASE_NOTES_B_RC31.md) · 校验清单：[S9_0210_B_RC31_EN.json](S9_0210_B_RC31_EN.json)（EN） · [S9_0210_B_RC31.json](S9_0210_B_RC31.json)（CN）
- 当前状态：**中/英文包离线 Unicorn A64 仿真（两份实机冷启动快照 + 12 项负向拦截 + 66 次 LUT 标记读写 + 英文纯 ASCII 门禁）全部通过；整包真机复验待执行**

#### SHA-256 校验（`B_RC31_EN` / `B_RC31` 双语言完整包）

| 文件 | 大小 | SHA-256 | 说明 |
| --- | ---: | --- | --- |
| `S9_0210_B_RC31_EN.zip` | `36,312 B` | `b3fd55240697a2b1906644382c8b4630be2d96d9c71f9213ac35fba6d7bea298` | 英文 UI 完整 4 文件更新包（纯 ASCII） |
| `S9CORE.BIN`（EN） | `49,512 B` | `7ae5e5235be217b29d6f264079333ee115e9c011e98aa69dfd433029fad79b92` | 纯 ASCII 字符串池（软余量 `3,736 B` / 硬余量 `16,024 B`） |
| `S9_0210_B_RC31.zip` | `36,171 B` | `d85781117f6902de6d31830cedb0a5b6f8c0689732ed225450d02714bd38e10c` | 中文 UI 完整 4 文件更新包 |
| `S9CORE.BIN`（CN） | `49,520 B` | `8c6379fb154e4e42cb332d924ebe8d26ffab562ed7745508be73e6264da16f97` | 含冷启动 ProRes + ARRI 关闭修复（软余量 `3,728 B` / 硬余量 `16,016 B`） |
| `S9MOD.PKG`（共用） | `48,616 B` | `34f37acf1e96389509b7efb62ad8eb893b26dd388babf6a8acd4cd31dbad7d10` | 复用 `RC30-stock`（15 档：10 视频 + 5 独立解锁） |
| `S9AUTO.BIN`（共用） | `1,148 B` | `068fcbf9a0cb7a88432dd85a84e4b335dfb81cfaad7e17f681306fb9487c1536` | Stage-1 加载器（与 `B_rc10..RC27` 一致） |
| `S9MOD.CFG`（共用） | `28 B` | `9324b33216dd675de81bf7fef6aa4f8363ae1bb068f60dcb8be8791aba75bce5` | 默认配置（与 `B_rc10..RC27` 一致） |

![Latent Venus B_RC31 中文宣传海报](previews/promo_rc31_zh_3x4.png)
![B_RC31_EN 英文界面 Unicorn 验收](previews/RC31_EN_verify.png)
![B_RC31 中文界面 Unicorn 验收](previews/RC31_verify.png)

### 上一版：`B_RC27` 通用多语言扩展菜单（2026-12-21）

> **RC27 变更**：因真机实测存在**偶发性录制卡死**，彻底移除 **`3K 16:9 120p`（`S15 3K169 120P`，`0x010F`）**——经 `kit.s9mod.pkg.without_profiles(["S15_3k169_120p"])` 重打包 `S9MOD.PKG`（`49,136 → 46,056 B`，`14 → 13` 档），同步更新 `CARRIER_MAP` 与中英文 UI 配置（系统页显示 `13`）。旧 `RC26` 包已移出工作区（可从 Git 历史追溯）。

- 校验清单：[S9_0210_B_RC27_EN.json](S9_0210_B_RC27_EN.json)（英文） · [S9_0210_B_RC27.json](S9_0210_B_RC27.json)（中文）
- 英文详细发布说明：[RELEASE_NOTES_B_RC27_EN.md](RELEASE_NOTES_B_RC27_EN.md)
- 当前状态：**离线 Unicorn A64 仿真与静态检查全部通过；待上机实测**（不写 Flash / EEPROM）

#### SHA-256 校验（`B_RC27` 双语言包）

| 文件 | 大小 | SHA-256 | 说明 |
| --- | ---: | --- | --- |
| `S9_0210_B_RC27_EN.zip` | `37,267 B` | `070847730c4be69f1c32bc93bee02a5b087c5298001af09a6c6ef7b4215d81c8` | 英文 UI 完整包（4 文件） |
| `S9CORE.BIN`（EN） | `53,124 B` | `1fbd50f10250950895c04a971bdc314b91e03540cb6740985ce6dd36d15d8deb` | 纯 ASCII 字符串池（软余量 `124 B` / 硬余量 `12,412 B`） |
| `S9_0210_B_RC27.zip` | `37,145 B` | `33fc08bbfc995a384db5db6607de75c630d839ff1c79be1244550aef6d443794` | 中文 UI 完整包（4 文件） |
| `S9CORE.BIN`（CN） | `53,148 B` | `5e90dadb32669bd5b431520a9d74fe19b7d87d454c2245dbfeb7e13407027635` | 中文界面核心（软余量 `100 B` / 硬余量 `12,388 B`） |
| `S9MOD.PKG`（共用） | `46,056 B` | `1158bb20d25874c1e057770ae15d3235a7a623aad6d3536c71dc019436ce2d49` | 10 档视频 + 3 档增强解锁（已移除 `0x010F`） |
| `S9AUTO.BIN`（共用） | `1,148 B` | `068fcbf9a0cb7a88432dd85a84e4b335dfb81cfaad7e17f681306fb9487c1536` | Stage-1 加载器（勿用独立 `sd_playback_fix/S9AUTO.BIN` 覆盖） |
| `S9MOD.CFG`（共用） | `28 B` | `9324b33216dd675de81bf7fef6aa4f8363ae1bb068f60dcb8be8791aba75bce5` | 默认配置（双语字节一致） |

#### 部署步骤（`B_RC27` / `B_RC27_EN`）

1. 确认相机为 **FW 0210** 且已刷入 **State 8** 底座（服务选择子 `0x9340 = 0`）。
2. 按所需语言**任选其一**解压：`S9_0210_B_RC27_EN.zip`（英文）或 `S9_0210_B_RC27.zip`（中文）。
3. 将所选包内的 **4 个文件**（`S9AUTO.BIN`、`S9CORE.BIN`、`S9MOD.PKG`、`S9MOD.CFG`）复制到 **SD 卡根目录**。上机前清空旧第三方文件，勿与 `prores_alli`、独立 `sd_playback_fix/S9AUTO.BIN` 或历史 `S9MOD.TXT` 包混用。
4. 关机后**拆下电池静置 30 秒**，装回电池**正常开机**即可生效。
5. **回滚**：删除 SD 卡根目录上述 4 个文件，拆下电池静置 30 秒再正常开机。

#### `B_RC26` 使用说明（默认唤醒与完整操作逻辑）

> **界面默认语言**：英文包（`S9_0210_B_RC26_EN.zip`）与中文包（`S9_0210_B_RC26.zip`）操作逻辑完全一致，仅 UI 文案不同。

**1. 唤醒方式（共 4 档，默认 `BACK+Q`，设置持久化跨重启保留）**

| 档位 | 操作 | 触发与透传逻辑 |
| --- | --- | --- |
| **`BACK+Q`（默认）** | 同时按下 `BACK` + `Q` | 电平锁存（避免首帧边沿丢失）；**单按 `BACK` 或单按 `Q` 零延迟直通原厂**。开窗瞬间若仍按住 `BACK`，会自动屏蔽秒关直至物理松手 |
| `Q` / `单按Q` | 单击 `Q` | 电平锁存并吞掉 Bank 0 五个键位槽（含 `+0x2C`），直接打开自建 OSD |
| `2xBACK` | 420 ms 内双击 `BACK` | 首击透传原厂（长按不触发），420 ms 窗内次击吞键打开自建 OSD（开窗同样防误关） |
| `2xQ`（RC25/RC26 新增） | 420 ms 内双击 `Q` | **首击 `Q` 透传进入原生 QMenu**（长按不触发）；420 ms 窗内次击吞掉五槽并打开自建 OSD |

> 唤醒门若因显示管线忙/图层未归零而暂时拦住，后台最多轮询重试约 6 秒（`500 × 12 ms` 退避），并在页脚 `W/P/S` 胶囊记录最后一次阻塞阶段。菜单关闭后按物理松手沿排水，**不会**误吞紧随其后的新按键。

**2. 菜单层级与默认位置**
- 每次唤醒直接进入 **`VIDEO` / `视频模式`** 栏的 **第 1 项**（层级 Level 1）。
- 共 **4 栏**：`VIDEO`（视频模式，10 档 + 末尾「恢复完全原厂」）、`QUALITY`（画质解锁，3 项独立开关：`S0B` / `S1` / `S18`）、`SETUP`（扩展设置，6 项）、`SYSTEM`（系统管理，5 项）。

**3. 按键操作表**

| 按键 | Level 0（左侧栏） | Level 1（右侧列表） |
| --- | --- | --- |
| **上 / 下、后拨轮、前拨轮** | 上下循环切换栏目 | 上下循环移动光标（支持首尾回绕） |
| **左（`LEFT`）** | 切到上一栏（回绕） | 返回左侧栏（Level 0），焦点停在当前栏 |
| **右（`RIGHT`）** | 进入右侧列表（第 1 项） | `VIDEO` 栏：**翻页**（每页 6 项，1/2 ↔ 2/2）；`SETUP` 栏：**循环切换当前项**；其余栏无动作 |
| **`SET`（`OK`）** | 进入右侧列表（第 1 项） | `VIDEO`/`QUALITY`：**暂存选中**（再按同行取消）；`SETUP`：循环切换偏好；`SYSTEM`：执行系统项（还原原厂同样走半按确认） |
| **半按快门** | 若无暂存直接关窗 | **提交并写入**暂存项（`VIDEO`/`QUALITY`/还原），随后关闭菜单 |
| **`BACK`** | 取消暂存并关闭菜单 | **取消暂存**（不写内存）并立即关闭菜单 |
| **全按快门 / `REC`** | 紧急关闭菜单 | **立即取消暂存并关窗**（优先保障抓拍） |

> 同帧按键优先级：**`全按快门 / REC` > `BACK` > `半按快门`**。

**4. 两段式安全提交（防误触）**
- 在实机上按 `SET` 选中视频档或画质开关时，**不会立即改写固件内存**，只进入「待确认」态：该行右侧显示 **`PICK` / `已选`** 徽章，页脚切换为 **`HALF:OK  OK:UNDO  BACK:EXIT` / `半按快门确认  OK:还原选择  BACK:退出`**。
- 再按一次 `SET`（同行）：撤销选中；改选其他行：替换暂存目标；**半按快门**：正式写入并关窗；**`BACK` / 全按快门 / `REC`**：放弃写入直接退出。
- `VIDEO` 栏末项「恢复完全原厂」与 `SYSTEM` 栏「一键还原原厂」在实机上均走两段式半按确认；`SYSTEM → 关闭扩展菜单` 保留当前已激活档位直接退出 OSD；`目标固件版本` / `已加载配置数` / `免责声明` 为只读信息项。

**5. 扩展设置（`SETUP` / `扩展设置`，均持久化保存）**

| 项 | 选项（默认值加粗） | 作用 |
| --- | --- | --- |
| `BG STYLE` / 背景风格 | **`DARK`（深色半透）** / `BLACK`（纯黑实底） / `GLASS`（通透悬浮） | 切换 OSD 面板底色透明度 |
| `STATUS BAR` / 状态显示 | **`SHORT`（精简状态）** / `HEX`（十六进制） | 精简态显示 `W/P/S` 胶囊 + `READY`/`ERROR`；十六进制态隐藏胶囊并显示 8 位状态码 |
| `WAKE KEY` / 唤醒按键 | **`BACK+Q`** / `Q`（单按Q） / `2xBACK` / `2xQ` | 切换唤醒热键组合 |
| `AUTO LOAD` / 开机自启 | **`AUTO`（自动加载）** / `MANUAL`（手动触发） | 控制开机是否自动恢复上次已保存的档位 |
| `SAFE GUARD` / 安全护栏 | `STRICT`（严格拦截，只读） | 写前预检与内存边界护栏常开 |
| `FW ANCHOR` / 固件锚点 | `OK`（零冲突，只读） | 固件序言指纹校验通过 |

**6. 页脚诊断胶囊（`W / P / S`）与状态码速查**
- 精简状态模式下，页脚 `x=578..814` 显示三组色块（十六进制模式自动隐藏防重叠）；「待确认」与「执行中」页脚均会保留胶囊与右下状态：
  - **`W`（琥珀，3 格）**：上次关窗后唤醒门阻塞阶段（`0` 无 / `1` 显示硬件门 / `2` 图层门 / `3` 开窗直调失败）
  - **`P`（青蓝，7 格）**：仅 `W==2` 时点亮，表示 `M3_PLANE_LAST` 图层采样值（`0..7`）
  - **`S`（翠绿，2 格）**：仅 `W==2` 时点亮，表示恢复动作（`0` 无 / `1` 已发刷新 / `2` 已向四通道发收尾）
- 右下状态：精简态为 **`READY` / `状态正常`**（白）或 **`ERROR` / `状态异常`**（真红 `#D81E28`）；十六进制态前缀为 `ST ` / `状态 `：
  - 菜单常用码：`53396F19` 正常 · `53396F1D` 预检不符 · `53396F1E` 应用失败 · `53396F21` 忙碌 · `53396F1F` 行号无效
  - SD 修复码：`53395301` 成功 · `533953E2..E9` Linux/`sdd`/`dfs`/映射/预检/回读异常 · `533953EA` UHS-II 预升档失败 · `533953EB` 释放重试失败 · `533953EC` IPC 指纹不符 · `533953ED` 忙碌超时

#### `B_RC26` 核心更新

1. **方案 B 底栏 `W/P/S` 诊断胶囊**：替换 RC24 底边不可见的 `1×1` 像素点（`y=631` 净空），页脚 `x=578..814, y=591..622` 显示琥珀 `W`（唤醒门）/ 青蓝 `P`（图层态）/ 绿 `S`（恢复动作）彩色标签与槽位；切回十六进制时自动隐藏防重叠。
2. **默认精简状态 + 真彩色着彩**：中文版右下默认 `状态正常`（白）/ `状态异常`（真红 `#D81E28`），英文版默认 `READY`（白）/ `ERROR`（真红 `#D81E28`）；「待确认」与「执行中」页脚均保留；可在设置页切回十六进制（前缀 `状态 ` / `ST `）。
3. **新增 `2xQ` 双击 Q 唤醒模式**：共 4 档（`BACK+Q` / `Q` / `2xBACK` / `2xQ`）；首击 Q 直通原生 QMenu，420 ms 内次击吞键五槽进自建 OSD 扩展菜单；修复 `MENU_WAKE_COUNT` 与启动钳位，持久化重启不重置。
4. **加固冷启 SD 回放修复（`__sdfix_tick`）**：以非阻塞协作方式集成 CPU3 Linux 4.19.124 `sdd.ko+0x1DE4`（`SD_SPEC4` 误判修复）+ `dfs@0x412010`（防退回放降回 SDR50）+ UHS-I 清 `bit14`（4B 对齐+回读校验）+ UHS-II `IPC 0x50(1)+(0)` 预升档（含释放重试与独立失败状态码）；已移除 `POINTER=LOADER_SUB` 与 96 B 报告区，增设 `init_task` 头哨兵与忙碌计数上限，严格隔离 EEPROM `0x10F810000..0x10F9163FF`。
5. **纯英文语言包（`S9_0210_B_RC26_EN.zip`）**：完整覆写 `UI_TOKENS` / `TAB_SPEC` / `EXT_SETTINGS` / `SYS_ITEMS_SPEC` / `PROFILE_CATALOG` 与 `flash_menu`，并加入编译期纯 ASCII 校验门禁（零汉字字节泄漏）。
6. **离线验证**：`test_rc26_sdfix.py` 16/16、`test_rc26_en_ui.py`、`test_rc25_wake_2xq.py`、`test_rc25_layout.py`、`test_flags.py`（72 ops）、`routes_b.py`、`test_rc7_latency.py` 5/5 全部通过；真机待测项：同步 IPC 实际耗时、释放失败引用计数、高速卡冷启首进回放、底栏 LCD 观感及 `2xQ` 手感。

#### 离线验证（`B_RC27` / `B_RC27_EN`）
- `test_rc27_verify.py` / `test_rc27_en_verify.py`：**PASS**（13 档、`0x010F` 零残留、`y=631` 净空、胶囊/精简状态/红字告警、十六进制隐藏胶囊、`2xQ`、英文纯 ASCII 门禁）
- `test_rc26_sdfix.py`：**16/16 PASS** · `test_flags.py`：**PASS**（72 ops，`10..12`）· `routes_b.py`：**PASS** · `test_rc7_latency.py`：**5/5 PASS**（`DRAW_SHA256 786f055e…` EN / `01b63d1a…` CN）

![B_RC27_EN 英文界面实跑验收](previews/RC27_EN_verify.png)
![B_RC27 中文界面实跑验收](previews/RC27_verify.png)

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
| **English UI · Latest (`B_RC31_EN`, 15 profiles)** | [S9_0210_B_RC31_EN.zip](S9_0210_B_RC31_EN.zip) | `36,312 B` | `49,512 B` (`3,736 B` soft free) | Pure ASCII, offline PASS; on-camera pending |
| **Chinese UI · Latest (`B_RC31`, 15 profiles)** | [S9_0210_B_RC31.zip](S9_0210_B_RC31.zip) | `36,171 B` | `49,520 B` (`3,728 B` soft free) | Offline PASS; on-camera pending |
| **Fallback (`B_RC27_EN` / `B_RC27`, 13 profiles)** | [EN](S9_0210_B_RC27_EN.zip) / [CN](S9_0210_B_RC27.zip) | `37 KB` | `53 KB` | Previous release (excludes RC28–RC31) |
| **Legacy baseline (2026-12-16 CN)** | [S9MOD_OSD_最新固件包.zip](S9MOD_OSD_最新固件包.zip) | `135,748 B` | `43,588 B` | Preserved unmodified; owner-confirmed on-camera |

### Latest Release: `B_RC31` / `B_RC31_EN` Dual-Language Extended OSD (2026-12-24, 15 profiles)

> **What changed from `B_RC27` to `B_RC31`**:
> - **`B_RC27_FIX` / `B_RC28_FIX`**: fixed cold-boot ProRes (`S0B FW`) failing to turn on/auto-resume (`SCRATCH_MENU` DRAM is `0xFF`+bitflips on cold boot; added `__indep_cold_menu_stock`; owner-confirmed on-camera).
> - **`B_RC28`**: added **ARRI LogC3 V3 71Q** dual curves (`0x0113` K1 / `0x0114` SOFT, mutual-exclusion swap, `13 → 15` profiles) and raised `S9CORE.BIN` soft headroom (`100 B → 3,728 B`).
> - **`RC29`**: integrated **ARRI LogC3** into native Photo Style lists (`listA`, dynamic `listB` `0x11C902600`, dynamic `listC` `0x11C902800`), right after `V-Log` and in `MY1–MY10` (confirmed on-camera with live LUT preview/recording).
> - **`RC30`**: cleared bit 37 in two shared P06 bitmasks (`0x11C8DC37C`, `0x11C8DC4B8`) so `LOGC3`-tagged LUTs retain `ARRI LogC3` instead of falling back to `V-Log`.
> - **`B_RC31`**: fixed **ARRI LogC3 unable to turn OFF** from the OBS menu (runtime P06 `0x11c5d8510` mutates descriptor `byte +2 ∈ {1,2,4}`; added `__ps_desc_match_at` for 16B-aligned descriptors in `listA/B/C` & dynamic `listB`/`listC`). Uses `RC30-stock` `S9MOD.PKG` (`48,616 B`).

- Full bilingual notes: [RELEASE_NOTES_B_RC31.md](RELEASE_NOTES_B_RC31.md) · Checksums: [S9_0210_B_RC31_EN.json](S9_0210_B_RC31_EN.json) (EN) · [S9_0210_B_RC31.json](S9_0210_B_RC31.json) (CN)
- Status: **Offline Unicorn A64 suite (2 real cold-boot snapshots, 12 negative tests, 66 LUT-tag checks, EN pure-ASCII guard) PASS; on-camera verification of `B_RC31` / `B_RC31_EN` pending**

### Previous Release: `B_RC27` Universal Multi-Language Extended OSD (2026-12-21)

> **What changed in `B_RC27`**: Removed **`3K 16:9 120p` (`S15` / `0x010F`)** due to an **intermittent recording freeze** on real camera, via canonical `pkg.without_profiles(["S15_3k169_120p"])` repack (`49,136 → 46,056 B`, `14 → 13` profiles). Superseded `B_RC26` remains in Git history.

- Checksums: [S9_0210_B_RC27_EN.json](S9_0210_B_RC27_EN.json) (EN) · [S9_0210_B_RC27.json](S9_0210_B_RC27.json) (CN)
- Full English notes: [RELEASE_NOTES_B_RC27_EN.md](RELEASE_NOTES_B_RC27_EN.md)
- Status: **All offline Unicorn A64 emulations and static checks PASS; on-camera verification pending** (zero Flash / EEPROM writes)

#### SHA-256 Checksums (`B_RC27` EN & CN)

| File | Size | SHA-256 | Notes |
| --- | ---: | --- | --- |
| `S9_0210_B_RC27_EN.zip` | `37,267 B` | `070847730c4be69f1c32bc93bee02a5b087c5298001af09a6c6ef7b4215d81c8` | English UI pack (4 files) |
| `S9CORE.BIN` (EN) | `53,124 B` | `1fbd50f10250950895c04a971bdc314b91e03540cb6740985ce6dd36d15d8deb` | Pure-ASCII pool (`124 B` soft / `12,412 B` hard free) |
| `S9_0210_B_RC27.zip` | `37,145 B` | `33fc08bbfc995a384db5db6607de75c630d839ff1c79be1244550aef6d443794` | Chinese UI pack (4 files) |
| `S9CORE.BIN` (CN) | `53,148 B` | `5e90dadb32669bd5b431520a9d74fe19b7d87d454c2245dbfeb7e13407027635` | Chinese UI core (`100 B` soft / `12,388 B` hard free) |
| `S9MOD.PKG` (shared) | `46,056 B` | `1158bb20d25874c1e057770ae15d3235a7a623aad6d3536c71dc019436ce2d49` | 10 video modes + 3 quality unlocks (`0x010F` removed) |
| `S9AUTO.BIN` (shared) | `1,148 B` | `068fcbf9a0cb7a88432dd85a84e4b335dfb81cfaad7e17f681306fb9487c1536` | Stage-1 loader (do not replace with standalone `sd_playback_fix/S9AUTO.BIN`) |
| `S9MOD.CFG` (shared) | `28 B` | `9324b33216dd675de81bf7fef6aa4f8363ae1bb068f60dcb8be8791aba75bce5` | Default config |

#### Manual Deployment (`B_RC27` / `B_RC27_EN`)

1. Ensure the camera is on **FW 0210** with **State 8** base installed (selector `0x9340 = 0`).
2. Extract **one** archive: `S9_0210_B_RC27_EN.zip` (English UI) **or** `S9_0210_B_RC27.zip` (Chinese UI).
3. Copy all **4 files** (`S9AUTO.BIN`, `S9CORE.BIN`, `S9MOD.PKG`, `S9MOD.CFG`) to the SD card root. Clear old third-party files first; never mix with `prores_alli`, standalone `sd_playback_fix/S9AUTO.BIN`, or legacy `S9MOD.TXT` packs.
4. Power off, **remove the battery for 30 seconds**, reinstall, and boot normally.
5. **Rollback**: remove the 4 files from the SD card root, remove the battery for 30 seconds, and boot normally.

**Highlights**: Option B footer `W/P/S` color-coded diagnostic capsule (auto-hidden in hex mode), compact status default (`READY` / true red `ERROR` in EN; `状态正常` / `状态异常` in CN, retained on confirm/running footers), new `2xQ` double-tap wake mode (1st `Q` enters native QMenu, 2nd `Q` within 420 ms enters the custom OSD menu), and hardened non-blocking cold-boot SD playback fix (`sdd.ko` + `dfs` + UHS-II `IPC 0x50(1)+(0)` pre-upgrade with release retry; `POINTER=LOADER_SUB` & 96 B report removed; EEPROM isolated).

#### `B_RC26` Usage Guide (Wake Modes & Controls)

Both language archives share identical behavior (EN labels shown; CN labels match 1:1):

- **Wake modes (4 options, persisted across reboots; default `BACK+Q`)**:
  - **`BACK+Q` (default)**: level-latched combo; single `BACK` or single `Q` passes straight through to stock firmware with zero delay. Holding `BACK` across the open boundary is latched to prevent accidental immediate close until released.
  - **`Q`**: level-latched single `Q`; swallows all 5 Bank 0 slots (including `+0x2C`) and opens the custom OSD menu.
  - **`2xBACK`**: double-tap `BACK` within 420 ms; 1st tap passes through (held tap never triggers), 2nd tap swallows and opens OSD (also release-guarded).
  - **`2xQ` (new)**: double-tap `Q` within 420 ms; **1st `Q` opens the native QMenu** (held tap never triggers), 2nd `Q` within 420 ms swallows all 5 slots and opens the custom OSD menu.
  - If display/plane gates are busy, the wake request pins and retries up to ~6 s (`500 × 12 ms` backoff), recording the blocked stage in the footer `W/P/S` capsule. On close, key drain clears only keys held at close time until released.
- **Opens at**: `VIDEO` tab (`Level 1`, row 0). Four tabs total: `VIDEO` (10 modes + `RESTORE ALL STOCK`), `QUALITY` (`S0B` / `S1` / `S18`), `SETUP` (6 settings), `SYSTEM` (5 items).
- **Button controls**:
  - **UP / DOWN, Rear Dial, Front Dial**: cycle tabs at Level 0; move cursor (wrap-around) at Level 1.
  - **LEFT**: back to sidebar (Level 0) from Level 1; previous tab at Level 0.
  - **RIGHT**: enter list from Level 0; on `VIDEO` flip pages (6 rows/page, `1/2 ↔ 2/2`); on `SETUP` cycle highlighted setting; no-op elsewhere.
  - **`SET` (`OK`)**: enter list from Level 0; on `VIDEO`/`QUALITY` **stage row** (press again on same row to undo); on `SETUP` cycle setting; on `SYSTEM` run item (restore stages via half-press).
  - **Half-press Shutter**: **confirm & commit** staged change (`VIDEO`/`QUALITY`/restore) and close menu (or just close if nothing staged).
  - **`BACK`**: cancel staged selection (zero RAM write) and close menu immediately.
  - **Full-press Shutter / `REC`**: emergency cancel & close (same-tick priority: **`FULL SHUTTER / REC` > `BACK` > `HALF SHUTTER`**).
- **Two-stage safety commit**: on hardware, pressing `SET` on a video/quality row only stages it (`PICK` badge, footer `HALF:OK  OK:UNDO  BACK:EXIT`). Nothing touches firmware RAM until you **half-press the shutter**. `SYSTEM → CLOSE MENU` exits while keeping active mods.
- **Extended Setup (`SETUP`, persisted; defaults in bold)**:
  - `BG STYLE`: **`DARK`** / `BLACK` / `GLASS`
  - `STATUS BAR`: **`SHORT`** (shows `W/P/S` capsule + `READY`/`ERROR`) / `HEX` (hides capsule, shows `ST XXXXXXXX`)
  - `WAKE KEY`: **`BACK+Q`** / `Q` / `2xBACK` / `2xQ`
  - `AUTO LOAD`: **`AUTO`** / `MANUAL`
  - `SAFE GUARD` (RO): `STRICT` · `FW ANCHOR` (RO): `OK`
- **Footer `W/P/S` capsule & status codes**:
  - `W` (amber, 3 blocks): last blocked wake gate (`0` none / `1` hw display gate / `2` OSD plane gate / `3` direct open fail)
  - `P` (cyan, 7 blocks, lit when `W==2`): last plane state (`0..7`)
  - `S` (green, 2 blocks, lit when `W==2`): recovery sent (`0` none / `1` refresh / `2` 4-channel `P06_PLANE_END`)
  - Menu codes: `53396F19` OK · `53396F1D` precheck mismatch · `53396F1E` apply fail · `53396F21` busy · `53396F1F` bad row
  - SD-fix codes: `53395301` OK · `533953E2..E9` Linux/`sdd`/`dfs`/map/precheck/verify fail · `533953EA` UHS-II pre-upgrade fail · `533953EB` release retry fail · `533953EC` IPC mismatch · `533953ED` busy timeout

![B_RC27_EN English UI Verification](previews/RC27_EN_verify.png)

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
