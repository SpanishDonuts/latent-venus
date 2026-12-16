# 94 · 实机测试交接提示词（DeepSeek 精简高效版）

> **核心策略**：各视频模式与基础补丁此前已单独验证过，本次上机**不再走串口逐档重复跑模式**，只聚焦验证 **自研机内模块整链（`S9AUTO.BIN` + `S9CORE.BIN` + `S9MOD.PKG` + `S9OSD`）能否在真机正常运行**。  
> **验片策略**：拍摄过程全部采取 **「相机现场拍完 → 用户机内肉眼回放确认」**，全部拍完后 **只拔一次卡回电脑统一批量验片**；若发现个别模式有小问题，先记录待后续微调，不阻断主链验收。

---

## 0 · 上机基线与六条安全红线

- **机身与前期阶段状态**：Flash = **State 8** 已完成部署且冷启动 `hookcheck` 复核通过（`build/install_backup_state0/` 保留 7 扇区纯原厂备份）；阶段 2（`--osd 0` 原生 ProRes/All-I 扩展菜单）已实机拍摄回放并通过空白卡恢复原厂验证。
- **当前自研四文件基线（总长 `93,098 B`，含 M3.4b 实机 OSD、按键适配与 F8 暖重启/持有期刷新热修）**：
  - 共同模块：
    - `S9AUTO.BIN` `1148 B` (`068fcbf9a0cb7a88432dd85a84e4b335dfb81cfaad7e17f681306fb9487c1536`)
    - `S9CORE.BIN` `43588 B` (`4defe98a9f59ab82cd54102062f863d9c07e5365f1a4288ac70efb28af534699`)
  - **`build/card/`（卡配置 A `--osd 0`，已过阶段 2）**：
    - `S9MOD.PKG` `50440 B` (`45fe1bf8fb978a4709e7c47a90433f64435e0bfcfd324be78c6038668ec077c0`)
    - `S9MOD.TXT` `606 B` (`b5384a25ae638d79fba939618d8ba28eefb82cfd9cc4842f456ac46bd0693372`)
  - **`build/card_osd/`（卡配置 B `--osd 1`，阶段 3 目标包）**：
    - `S9MOD.PKG` `50440 B` (`9e1a624368c8639b0773b4d4b5177e5c8b2cac3340c22c13b53e5a04babc8c49`)
    - `S9MOD.TXT` `606 B` (`a426be6a17528ecb6d7b9a4e3aea9c4dee486fe92bb0e7dc2ad1b0c35b6df8a6`)
- **六条绝对红线**：
  1. **EEPROM 禁区**：`0x10F810000..0x10F9163FF` 严禁任何读写探针。
  2. **保护区禁写**：正常模式绝不覆盖 `0x11E5AAA00`；M3 绝不写 `0x10FA4E460`/`0x11644BB54`、绝不调 `0x11C965280` 家族。
  3. **写前确认**：所有写 Flash（`install`/`uninstall --apply`）与写 SD 卡（`prepare --apply`）必须先跑无 `--apply` 计划并**等人类明确回复同意**再执行。
  4. **错 2 次即停**：同一真机操作失败超过 2 次立即中止，回滚/断电拔卡并汇报原始报错，严禁硬试或编造读数。
  5. **无品牌词 & 禁下架档**：严禁出现第三方品牌词、第三方 `.BIN`/`.PAK`；跳过已下架的 `S11_24k_og_100p`。
  6. **证据落盘**：串口取证、写卡回执与末尾电脑批量 `ffprobe` 结果统一存 `data/evidence/<YYYY-MM-DD>_field/`。

---

## 1 · 主交接启动提示词（直接整段复制发给 DeepSeek）

```text
你正在接手 D:\DSH\work\lumix-s9-end（Panasonic DC-S9 / MC8259 / FW 0210）的【实机验收】，目标是高效验证自研机内模块（S9AUTO.BIN + S9CORE.BIN + S9MOD.PKG + S9OSD）能否在真机正常跑通。

一、启动必读（只读这 3 个位置，快速掌握）：
1. D:\DSH\work\lumix-s9-end\HANDOFF_AI.md
2. D:\DSH\work\lumix-s9-end\docs\94_真机实测交接提示词_DeepSeek.md
3. 按需查阅 D:\DSH\work\lumix-s9-end\docs\91_OSD与按键接口契约.md（仅第 7 节键码与 V91-O1..O3）

二、总原则（砍掉冗余步骤，提升效率）：
1. 不走串口逐档重测 S0b/S1/S2..S14 模式：模式此前已验证过，本次只在意机内模块整链能否正常加载、生效、切换与还原；个别模式若有小问题先记入待修列表，不阻塞主链验证。
2. 拍摄验片采用【用户机内肉眼回放确认 + 全程结束回电脑一次性批量校验素材】，不要每拍一段就拔卡插电脑。
3. 所有涉及写 Flash（install/uninstall）或写 SD 卡（prepare）的 `--apply`，必须先出计划并等我回复确认；同一失败重试 ≤ 2 次；严格无品牌词、禁碰 EEPROM（0x10F810000..0x10F9163FF）、不覆盖 0x11E5AAA00、M3 禁写 0x10FA4E460/0x11644BB54 与禁调 0x11C965280 家族。

三、执行路线（3 阶段顺畅推进 + 末尾 1 次电脑验片）：
- 阶段 1（已过）：State 8 部署 + hookcheck 确认。
- 阶段 2（已过）：osd=0 脱机冷启动 + ProRes/All-I 实拍回放 + 空白卡回原厂确认。
- 阶段 3（当前聚焦 — 直接上正式 build\card_osd\，废弃此前 v2/v3/v4 诊断探针）：M3.4b 已在 codex_core.py 直接集成 P06 0x11C9E6D90 按键挂钩、Layer 0 非缓存别名（+0x3_0000_0000）、P07 0x11E7F341C 保活护栏与七条常态待机门；上卡 --osd 1 -> 默认热键单按 Q（钩子专用吞 Q）呼出中文 OSD -> 验证导航/切模式/改唤醒热键/快门自动收起/一键还原 -> 拍摄并用机内肉眼回放确认。
- 阶段 4（收尾统一验片）：全部拍完后一次性把卡插回电脑，批量 ffprobe 检查所有新拍素材、汇总问题清单并落盘 data\evidence\<YYYY-MM-DD>_field\。

四、开场第一动作（纯离线快速检查，先别碰相机/串口）：
运行以下 3 条，全部通过后报告就绪，并让我连接相机进入服务模式（COM3）开始阶段 1：
- python -X utf8 tests/test_arm_disasm.py
- python -X utf8 s9.py make --check
- python -X utf8 tools/ready_check.py --json

每次回复请简洁按 3 点输出：【本步结论 / 关键读数或异常 / 下一步需我配合的动作】。
```

---

## 2 · 分阶段快速推进指令（按需直接发给 DeepSeek）

### 阶段 1：一次服务模式 COM3 全搞定（只读基线 + State 8 底座）

```text
我已让相机进服务模式并连好 COM3，开始执行【阶段 1】（证据统一存 data\evidence\<YYYY-MM-DD>_field\）：

1. 纯只读快速取证（约 1 分钟，绝不写任何字节）：
   - python -X utf8 s9.py probe --source serial --port COM3 --json
   - python -X utf8 s9.py scan --lo 0x11E5B4000 --hi 0x11E5B7000 --double-read --source serial --port COM3 --out data\evidence\<YYYY-MM-DD>_field\gap_scan.json
   - 一次串口 dq 收齐以下读数存 dq_baseline.json：
     * P05 RTOS 桩前 8 B：0x10F9597A0 / C60 / 8E0 / CA0 / E80 / F40 / FE0 / AC0 / 0x10F9438F0
     * 锚点基线：0x10F926000 / 0x11C339188 / 0x11F0ED7D0 / 0x11F0ED7D4
     * 键码表与互斥门：0x116525C70 起 32 B、0x11644BB54、0x10FA4E460、0x116523000+0xEAC/+0x145F/+0x1460/+0x1706/+0x1223/+0x1269、0x10FA3C512
2. 确认 build\install_backup_state0\ 7 扇区备份齐全后，先出 install 计划（不带 --apply）：
   - python -X utf8 s9.py install --source serial --port COM3 --json
   把只读结果和 install 计划发我确认；我回复“同意写 Flash”后，你再运行 install --apply，并用 blockfnv --apply --block all 与 hookcheck 验证命中 State 8（96B33CE6 / 2ACB7521 / AC4B8B05）。
```

### 阶段 2：卡配置 A（`--osd 0`）验证自研开机主链（肉眼回放验片）

```text
底座已就绪，现在开始【阶段 2】：验证 S9AUTO -> S9CORE -> S9MOD.PKG 开机自启主链（osd=0）：

1. 我会把 SD 卡插到电脑 <CARD_ROOT> 并清掉卡上所有历史 .BIN / .PAK / .TXT（保留 DCIM/PRIVATE）。
2. 请先跑计划给我确认：
   - python -X utf8 s9.py make --osd 0 --json
   - python -X utf8 s9.py prepare --root <CARD_ROOT> --osd 0 --gate --json
   等我确认后，再 --apply 写入并用 s9.py cardlayout --root <CARD_ROOT> --osd 0 --json 确认四行 current。
3. 随后我拔线开机直接脱机实测，不需要拔卡回电脑：
   - 看开机是否无卡死/不重启、原生「录制质量」是否直接出现 ProRes 422/HQ + All-I；
   - 我现场拍 2~3 张高 ISO 照片 + 录 1 段 4K ProRes/All-I，直接在相机屏幕上肉眼回放确认无花屏、能正常播放；
   - 再换空白卡开机 1 次确认退回纯原厂。全部只记录我的反馈后进入阶段 3。
```

### 阶段 3 & 阶段 4：正式 `--osd 1`（`build/card_osd/`）实机验收 + 结束统一电脑验片

```text
Flash State 8 与阶段 2（osd=0）均已实机通过，现在直接进入【阶段 3 + 阶段 4】：

【重要变更】此前的 field_keyprobe_v2 / v3 / v4 临时诊断探针已全部退役，禁止再部署或修改诊断探针。M3.4b 实机按键 Hook（P06 0x11C9E6D90）与 Layer 0 驱动（FB+0x3_0000_0000 非缓存别名、P07 0x11E7F341C 保活护栏、7 条常态取景待机门、3 档唤醒热键：按Q键 / 长按删除 / 长按DISP）已正式集成到 codex_core.py；F8 热修放行暖重启已应用补丁、dry-run 复用原有 P06 钩子与 P07=KEEP，并在 FORCE=1 持有 Layer0 时跳过会被我方自身破坏的显示门、每拍重提缓冲与刷新。已通过离线门禁（S9CORE.BIN = 43588 B，sha256 = 4defe98a9f59ab82cd54102062f863d9c07e5365f1a4288ac70efb28af534699）。

1. 离线快速复核（只读，绝不重编或改写生产源码）：
   - python -X utf8 tests\test_arm_disasm.py
   - python -X utf8 tools\ready_check.py --json
2. 写卡计划（先不带 --apply，把回执发我确认；同时清空卡上此前遗留的任何临时探针文件）：
   - python -X utf8 s9.py cardlayout --root <CARD_ROOT> --osd 1 --json
   - python -X utf8 s9.py prepare --root <CARD_ROOT> --osd 1 --gate --json
    等我回复确认后，执行 --apply 部署 build\card_osd\（总长 93,098 B）到 <CARD_ROOT> 并核对 4 行 current。
3. 脱机拔线实机测试清单（逐项拍照/录屏或报现象，先不动串口）：
   - [开机与热键] 冷启动进普通拍照/摄像取景界面：无重启/无卡死；默认档单按 Q 应只弹出本模块中文 OSD（不再进入原厂快捷键自定义），DISP/DOWN/方向键/MENU 等其余原厂按键响应正常。
   - [呼出中文 OSD] 冷启动后与暖关机后各验证一次：实时取景待机下**单按 Q** 弹出黑底白字红框中文四栏菜单并能持续停留、可导航；切到长按档后仅长按专属键约 500 ms 才呼出。
   - [导航与改热键] 方向键/前后拨盘上下左右切换四栏与选项；进「扩展设置 → 唤醒按键」在「按Q键 / 长按删除 / 长按DISP」三档间切换，按 BACK 退回取景界面后再按新热键二次呼出，并断电重启验证设置持久化。
   - [安全收起] 菜单打开状态下轻点半按快门：OSD 立即自动收起，拍照/对焦透传正常。
   - [切模式实拍 + 还原] 再次呼出 OSD 菜单，在「视频模式」任选 2 个模式各录 1 段短片并在机内肉眼回放确认正常；之后进「系统管理 → 一键还原原厂」+ 关闭菜单，拔线关机换空白卡确认能退回纯原厂。
4. 【阶段 4 统一验片与问题采集】：全部拍完后一次性把 SD 卡插回电脑，跑 ffprobe 批量扫描新拍照片与 .MOV（分辨率/帧率/编码/pix_fmt），汇总报告存 data\evidence\<YYYY-MM-DD>_field\；同时运行 `python -X utf8 tools/evidence_pack.py --json` 冻结本轮镜像，并按 `docs/98_真机问题采集模板.md` 为每个问题复制 `data/field_issue_template.json` 填一份独立 JSON（含镜像哈希、前置状态、按键时序、复现率与视频证据路径）。
```

---

## 3 · 仅在主链异常时启用的最小排障退路

* **开机无效果 / ProRes 未出现 / 拍照异常**：
  1. 先保留现场卡文件，断电换空白卡确认相机可随时恢复纯原厂；
  2. 仅针对具体异常单独用 `s9.py patchrun --tier <S1_photo_safe|S0b_fw|具体模式> --no-card --action verify/apply/restore --apply --source serial --port COM3` 定位是卡加载链问题还是单个站点问题；
  3. 从服务模式退回拍摄若需清 USB 选择子，先跑 `python -X utf8 tools/exit_service.py --port COM3 --dry` 再跑不带 `--dry`。
* **需要撤销 State 8 Flash 底座**：
  先跑 `python -X utf8 s9.py uninstall --source serial --port COM3 --json` 出计划并经人类确认后再 `--apply`，然后跑 `s9.py blockfnv --apply --block all --source serial --port COM3 --json` 核验三块 FNV 严格回到 State 0（`23A386CD / D2F86300 / 81B272B0`）。
