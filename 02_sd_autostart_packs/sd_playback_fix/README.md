# sd_playback_fix · 高速卡回放秒进 + V60 开机直进 UHS-II（DC-S9 MC8259 FW 0210）

本功能包为 **单文件 SD 卡自启包**，依托 [01_state8_base](../../01_state8_base/README.md) 的 State 8 持久化底座在每次正常冷启动时自动修补 CPU3 Linux 4.19.124 内存中的两处原厂 SD 卡逻辑缺陷，彻底解决 **V60 UHS-II 卡 / 闪迪黑色至尊 180M（SD 5.0/6.0+ UHS-I）拍完按回放黑屏卡顿 3~4 秒** 的问题；同时对真 UHS-II 卡在开机阶段直接预升档，**连拆电池冷启动后的第 1 次按回放也秒进**。

全程 100% 纯内存生效、**不写 Flash / EEPROM**、不依赖伴随 `.DAT` 文件，也不触碰 `0x11E5B4000..0x11E5B6000` 或 `0x11E5AAA00`；移除 SD 卡根目录的 `S9AUTO.BIN` 关机重启即 100% 恢复原厂。

## 1. 交付产物（`sd_root/`）

具体精确字节数、FNV-1a32 与 SHA-256 见构建生成的 [build_manifest.json](build_manifest.json)。

- `sd_root/S9AUTO.BIN`：单文件 `S9C1` 自启载荷（`<= 2016 B`，零 `svc`、零 `adrp`、纯 `kit.s9mod.card` Python ARM64 汇编生成）。

## 2. 根因分析与补丁机制

DC-S9（FW 0210）CPU0–2 运行 T-Kernel/μITRON RTOS，CPU3 运行 Linux 4.19.124（包含 SD 驱动 `sdd.ko` 与文件系统服务 `/usr/pvc/bin/dfs`）。实机抓态与全系统仿真定位出两处独立缺陷：

1. **`sdd.ko + 0x1DE4`（`SD_SPEC4` 误判 Bug）**
   - `sdd.ko` 解析 SD 卡 `SCR` 寄存器后，先按 `OCR[29]` 正确设置 UHS-II 标志位（`bit14 = 0x4000`），但紧接其后在 `0x1DE4` 只要检测到 `SD_SPEC4 == 1`（几乎所有现代 SD 5.0/6.0+ UHS-I 高速卡，如闪迪黑卡 180M），就无视 `OCR[29]==0` 强行执行 `orr w0, w0, #0x4000`。
   - 后果：每次进回放时 RTOS 发 `dfs IPC 0x50(1)` 尝试切 UHS-II，触发 `SDD_Close` 断电 + `500 ms` 休眠 + 连续 2 次失败的 `0x41` UHS-II 探测再跌回 UHS-I，累计阻塞 2~4 秒。
   - 修补：将 `sdd.ko + 0x1DE4` 的 `orr w0, w0, #0x4000`（`0x32120000`）改为 `nop`（`0xD503201F`），完整保留前一条 `OCR[29]` 真 UHS-II 检测；并对已挂载 UHS-I 卡清除 `ch0 + 0x190` 残留的误置 `bit14`。
2. **`/usr/pvc/bin/dfs @ 0x412010`（退出回放强制降回 SDR50）**
   - 开机时 `dfs` 将真 UHS-II 卡（如 V60）压在 `tier=1 (SDR50 / 50 MB/s)`；进入回放才升到 `tier=2 (UHS-II)`，但每次退出回放（`dfs IPC 0x50(0)`）都会把卡掉电降回 `tier=1`，导致下一次进回放又被迫断电重挂。
   - 修补：将 `0x412010` 的条件分支 `cbnz w0, 0x411FD8`（`0x35FFFE40`）改为无条件跳转 `b 0x411FD8`（`0x17FFFFF2`），阻止退出回放降级；并在开机阶段检测到真 UHS-II 卡（`OCR[29]==1`）且仍处 `tier=1` 时，校验固件入口 `0x11C873F00` 指纹后顺序调用 `0x11C873F00(1)` 与 `0x11C873F00(0)`，开机直接锁定 `tier=2 / mode=6 (UHS-II)`（同时保持 `refcnt == 0`），连冷启首次回放也零等待。

### 跨核内存与安全护栏

```text
CPU0 RTOS (VA 0x100000000..0x10F800000) <==共享 Inner-Shareable DDR==> CPU3 Linux (PA 0x400000000..0x40F800000)
  ├─ 校验 Linux "ARMd" + "swapper/0"（未就绪时 50ms × 最多 60 次重试）
  ├─ 遍历 swapper_pg_dir(PA 0x404653000) 与 modules 链表 -> sdd.ko (校验 +0x1DDC / ch0 0x198)
  ├─ 遍历 init_task 链表 -> dfs -> mm->pgd -> 解析 0x412010 与 0x4833F8
  ├─ 两遍预检：8B 对齐 + 严格限制 < 0x10F800000（彻底隔离 EEPROM 0x10F810000..0x10F9163FF）+ 原厂/已补丁指令校验
  ├─ 写入 + 回读确认 + dc cvau + dsb ish + ic ialluis + dsb ish + isb 跨核刷缓存
  └─ 按 OCR[29] 分类收尾（UHS-I 清 bit14 / UHS-II 开机预升档）+ 96 B 诊断报告落尾
```

## 3. SD 卡使用与回滚方法

1. 确认相机 Flash 已处于 **State 8** 且已清除服务模式选择子（`0x9340 = 0`）。
2. 将 [sd_root/S9AUTO.BIN](sd_root/S9AUTO.BIN) 复制到 SD 卡根目录（`X:\S9AUTO.BIN`）。
3. 插卡后**拆下电池静置 30 秒**，装回电池**正常开机**即自动生效。
4. **回滚**：删除 SD 卡根目录的 `S9AUTO.BIN` 后关机重启即可 100% 恢复原厂行为。

## 4. 构建与验证

```powershell
# 确定性构建 sd_root/S9AUTO.BIN 与 build_manifest.json
python -X utf8 "./02_sd_autostart_packs/sd_playback_fix/src/build_pack.py"

# 运行 7 项离线契约 + ARM64 全链 bootrehearsal 测试
python -X utf8 "./02_sd_autostart_packs/sd_playback_fix/tests/test_sd_playback_fix_pack.py"
```

### 验证记录

- **离线 ARM64 全链彩排（`bootrehearsal` 7/7 通过）**：覆盖 V60 UHS-II 冷启预升档、闪迪 180M UHS-I 清 `bit14` 不调 IPC、已补丁幂等重跑、指纹不匹配零写入、页表指向 EEPROM 禁区 `0x40F810000` 硬拦截、`CARD_INIT=0` 安全退出。
- **全系统 RTOS+Linux 仿真冷启验证**：在 [`hesperus-emulator`](https://github.com/hesperus-project/hesperus-emulator)（`GPL-3.0-or-later`）DC-S9 完整 4 核仿真下，经 `HOOK -> fw21-wrapper -> fw21-loader -> A:\S9AUTO.BIN` 冷启自检，CPU3 Linux 真实 `sdd.ko` 与 `dfs` 双站点成功补丁且 V60 开机直进 `tier=2 (refcnt=0)`。
- **DC-S9 2.1 真机实测（2026-12-20）**：
  - **V60 UHS-II 卡**：拆电池冷启后，**第 1 次按回放即直接秒进**，后续连拍/拍完立即回放零卡顿，且在实时取景/回放切换全程维持 `tier=2 / mode=6 (UHS-II)` 满速。
  - **闪迪黑色至尊 180M（SD 5.0/6.0+ UHS-I）**：拍完按回放秒进，彻底消除 3~4 秒黑屏重挂。
