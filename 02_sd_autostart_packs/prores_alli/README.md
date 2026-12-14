# prores_alli · 全套双文件 SD 自启包（DC-S9 MC8259 FW 0210）

本功能包为 **ProRes（保留 MP4 Lite）+ All-Intra（43 档）** 的全套双文件 SD 卡自启实现，依托 [01_state8_base](file:///D:/DSH/work/lumix%20s9%20sd%20mod/01_state8_base/README.md) 的 State 8 持久化底座在每次正常开机时自动加载，**不改动 Flash 除 State 8 引导外任何字节**，也不写固定占用区 `0x11E5B4000..0x11E5B6000` 或 `0x11E5AAA00`。

## 1. 交付产物（`sd_root/`）

| 文件 | 大小 | 格式 / Magic | 校验值 (FNV-1a32) | SHA-256 |
| --- | --- | --- | --- | --- |
| [S9AUTO.BIN](file:///D:/DSH/work/lumix%20s9%20sd%20mod/02_sd_autostart_packs/prores_alli/sd_root/S9AUTO.BIN) | `1520 B`（body `1504 B` / 上限 `2016 B`） | `S9C1` (`0x31433953`), tag `0x210` | `0xAED769E9` | `6f7816d229c7c6306f1d87b52a9a748d891ac756c354c518e2d4e0715050ffeb` |
| [S9PRMR.DAT](file:///D:/DSH/work/lumix%20s9%20sd%20mod/02_sd_autostart_packs/prores_alli/sd_root/S9PRMR.DAT) | `2928 B`（payload `2912 B`） | `PMR1` (`0x31524D50`), tag `0x210` | `0xA8D7F35C` | `f9f68fd0a0d56f47072c899a4bee78e5c261b68ce9f6ac85226aeac7a0a7a5a9` |

更多站点地址、字段偏移见 [build_manifest.json](file:///D:/DSH/work/lumix%20s9%20sd%20mod/02_sd_autostart_packs/prores_alli/build_manifest.json)。

## 2. 双文件加载与零硬编码机制

```text
开机 HOOK 0x11CA5E4C4 -> WRAPPER 0x11E5AA900 -> LOADER 0x11E5AA400
  └─ LOADER_SUB(phase=2) 读 A:\S9AUTO.BIN 到 0x800 堆缓冲 -> 四校验通过 -> blr body+0x10
       ├─ 1. 检查 ctx != 0, CARD_INIT(0x11CB2ABE0) == 1, phase == 2
       ├─ 2. ALLOC(0x11CA5EEE0, size=0x1000) -> x23（动态堆基址，无需固定空地）
       ├─ 3. CARD_READ(0x11CB246A0, "A:\S9PRMR.DAT", x23, 0xF00) -> PMR1 四联校验
       ├─ 4. Pass 1 全只读预检 5 门禁 + 12 指针（任一非 stock 且非已生效则零写入并 FREE(x23)）
       ├─ 5. ① dc cvac 清理 x23 中的 80 B ProRes 表 (+0x260) 与 2240 B All-Intra 表 (+0x2B0)
       ├─ 6. ② 写入 5 个代码门禁 + 回读确认 + dc cvac / ic ivau / dsb sy / isb
       ├─ 7. ③ 写入 12 个数据指针（分别指向 x23+0x260 与 x23+0x2B0）+ 回读 + 刷缓存
       └─ 8. ④ POINTER 0x11F60B908 写 LOADER_SUB 0x11E5AA494；保留 x23 常驻并在 x23+0xF00 存 96 B 报告（含 +0x58 尾行清刷）
```

- **17 个补丁站点构成**（已校验全部 8 字节对齐、互不重复、完全避开 EEPROM 禁区 `0x10F810000..0x10F9163FF`）：
  - **ProRes 门禁（3 处）**：P06 `0x11C99E7D0`、`0x11C99E7F8`（`cmp w0,#4` → `#8`）；P09 `0x11F0ED7F8`（`csel` → `nop`）。
  - **All-Intra 门禁（2 处）**：P06 `0x11C99E810`、`0x11C9A06E0`（`cmp w0,#799` → `#4095`）。
  - **ProRes 数据指针（10 处，原 `0x10F9FEF20` → `x23 + 0x260`）**：P05 3 处 + P06 7 处。
  - **All-Intra 数据指针（2 处，原 `0x10FA00FB0` → `x23 + 0x2B0`）**：P06 `0x11C44BA70`、`0x11C93F298`。

## 3. SD 卡使用与回滚方法

### 上卡使用
1. 相机 Flash 需处于 **State 8** 且已正常退出服务模式（选择子 `0x9340` 已归零）。
2. 使用根目录 [S9_一键刷入工具.bat](file:///D:/DSH/work/lumix%20s9%20sd%20mod/S9_%E4%B8%80%E9%94%AE%E5%88%B7%E5%85%A5%E5%B7%A5%E5%85%B7.bat) 选 `[4]`，或手动将 [sd_root/](file:///D:/DSH/work/lumix%20s9%20sd%20mod/02_sd_autostart_packs/prores_alli/sd_root) 下的 `S9AUTO.BIN` 与 `S9PRMR.DAT` 复制到相机 SD 卡根目录：
   - `X:\S9AUTO.BIN`
   - `X:\S9PRMR.DAT`
3. 插卡后**拆下电池静置 30 秒彻底断电**，再装回电池**正常开机**（不要按服务模式三键组合）——只有这一次完整冷启动才会触发自启补丁；仅拨电源开关关机再开机不会生效。

### 回滚方法
- **临时停用 / 恢复原厂菜单**：关机拔出 SD 卡（或删除卡根目录中的 `S9AUTO.BIN` / `S9PRMR.DAT`）后重新开机。
- **彻底卸载持久化底座**：参见 [01_state8_base/README.md](file:///D:/DSH/work/lumix%20s9%20sd%20mod/01_state8_base/README.md) 或使用 [S9_一键刷入工具.bat](file:///D:/DSH/work/lumix%20s9%20sd%20mod/S9_%E4%B8%80%E9%94%AE%E5%88%B7%E5%85%A5%E5%B7%A5%E5%85%B7.bat) 选 `[6]` 跑完 8 步 uninstall。

## 4. 构建与离线全链彩排验证

```powershell
# 确定性重新构建（严格模式：17 个站点必须全部就绪，默认选项）
python -X utf8 "D:\DSH\work\lumix s9 sd mod\02_sd_autostart_packs\prores_alli\src\build_pack.py"

# 备用可选构建（仅当实机确认 phase==2 时 P09 尚未解压到位，才使用此回退）
python -X utf8 "D:\DSH\work\lumix s9 sd mod\02_sd_autostart_packs\prores_alli\src\build_pack.py" --p09-optional

# 运行 11 项全量离线校验 + ARM64 全链 bootrehearsal（HOOK -> WRAPPER -> LOADER -> S9AUTO -> S9PRMR）
python -X utf8 "D:\DSH\work\lumix s9 sd mod\02_sd_autostart_packs\prores_alli\tests\test_prores_alli_pack.py"
```

已通过 [test_prores_alli_pack.py](file:///D:/DSH/work/lumix%20s9%20sd%20mod/02_sd_autostart_packs/prores_alli/tests/test_prores_alli_pack.py) 的 **11/11** 个离线与 ARM64 仿真测试（`0 条失败断言`）：
- 全链路正例（含 4 KB 对齐分配与非 32 B 对齐的 16 B 对齐堆地址 `0x11F210010`）：`HOOK -> fw21-wrapper -> fw21-loader -> S9AUTO.BIN -> ALLOC(0x1000) -> CARD_READ("A:\S9PRMR.DAT") -> PMR1 校验 -> 5 门禁 + 12 指针落地 -> 经 wrapper 尾跳回 ORIGINAL_ENTRY`，`unknown=[]`、`lr_mismatches=[]`，RAM 动态表中 80 B ProRes 与 2240 B All-Intra 数据及 96 B 持久化报告逐字节一致，`0x11E5B4000` / `0x11E5B5F00` / `0x11E5AAA00` 均未被覆盖，loader 缓冲释放而 `ALLOC(0x1000)` 保留常驻。
- 负面与边界用例：缺 `S9PRMR.DAT`、坏 magic / bad fw_tag / bad payload_len / 坏 FNV、`ALLOC=0`、P09 门禁或数据指针遇到非 stock 值预检中止（零字节写入并正确 `FREE(x23)`）、`--p09-optional` 回退跳过 1 项且 P05/P06 16 项照常生效、已生效 RAM 幂等重跑（`already_cnt=17`）、`CARD_INIT=0` 无泄露退出。

## 5. 首次实机上卡 UNCERTAIN（真机待测项）

以下行为在 ARM64 离线仿真中基于固件 stub 验证通过，**必须在首次实机正常开机中确认**：

1. **P09 区加载时序（`UNCERTAIN`）**：`prores_bank7_4k` 门禁（`0x11F0ED7F8`，位于后启动解压分区 `P09` `0x11ECF6000..`）在 `fw21-loader` 调用 `phase == 2` 的时刻是否已完成解压挂载？
   - **当前严格默认包**：若此时 `P09` 尚未就绪（读到非 stock 值），预检会安全中止、释放 `x23` 且**零字节写入**，不影响正常开机（只是 ProRes/All-I 不开启）。
   - **回退策略**：若实机确认 `phase == 2` 时唯独 `P09` 未就绪，可在 [S9_一键刷入工具.bat](file:///D:/DSH/work/lumix%20s9%20sd%20mod/S9_%E4%B8%80%E9%94%AE%E5%88%B7%E5%85%A5%E5%B7%A5%E5%85%B7.bat) 选 `[8]` → `[2]`（即 `build_pack.py --p09-optional`）重新生成并部署到 SD 卡（将先打通 P05/P06 16 个站点，跳过未就绪的 P09 4K Bank7 开关），再根据后续观察补接。
2. **`ALLOC(0x1000)` 堆生命周期（`UNCERTAIN`）**：`0x11CA5EEE0` 在正常开机早期的堆池申请出的 `0x1000` 字节，开机全程进入录像界面并反复打开菜单后是否始终常驻、不被内核清理或覆盖。
3. **菜单触发时机 `needs_trigger`（`UNCERTAIN`）**：上游规格 `prores_add.json` 与 `alli_add.json` 均带有 `flags: ["needs_trigger"]`。正常开机极早期注入表指针后，进入拍照/录像 UI 时是否直接生成菜单项，还是需要切一次模式拨盘 / 进出菜单刷新列表。
4. **实际录像稳定性（`UNCERTAIN`）**：开机自启落地后，需实机测试切换 `MOV / MP4 Lite / ProRes / All-Intra` 菜单项与录制 10 秒可回放文件。
