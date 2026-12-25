# 02_sd_autostart_packs（SD 卡功能自启包目录）

本目录存放配合 [01_state8_base](../01_state8_base/README.md) 使用的 **SD 卡功能自启包**。每个三级子目录对应一个独立功能包，把其中的 `sd_root/` 文件复制到相机 SD 卡根目录即可生效（或通过根目录的 [S9_一键刷入工具.bat](../S9_一键刷入工具.bat) 自动复制并核验 SHA-256）；移除或更换 SD 卡即恢复原厂状态。

## 已有功能包目录

| 包名 | 目标固件 | 卡上交付文件 | 核心能力与机制 | 文档入口 |
| --- | --- | --- | --- | --- |
| `prores_alli` | DC-S9 MC8259 FW 0210 | `S9AUTO.BIN` (1520 B) + `S9PRMR.DAT` (2928 B) | 解锁 ProRes（保留 MP4 Lite）+ 43 项 All-Intra 录像档位；通过固件 `ALLOC(0x11CA5EEE0)` 动态分配堆内存，两遍预检后按序注入 5 门禁 + 12 指针 | [prores_alli/README.md](prores_alli/README.md) |
| `sd_playback_fix` | DC-S9 MC8259 FW 0210 | `S9AUTO.BIN` (1896 B) | 修复 V60 / 闪迪 180M 等高速卡拍完按回放黑屏卡顿 3~4 秒，且真 UHS-II 卡开机直进 UHS-II（冷启首次回放秒进）；CPU0 经共享 DDR 别名遍历 CPU3 Linux 三级页表修补 `sdd.ko+0x1DE4` 与 `dfs 0x412010`，实机已验证（贡献：**`@JimiZhou`** · [PR #2](https://github.com/wlxz-v/latent-venus/pull/2)，由 **`@scope-mobile`** 合并） | [sd_playback_fix/README.md](sd_playback_fix/README.md) |
| `gyro_ibis_logger` | DC-S9 FW 0210 | `S9AUTO.BIN` (1384 B) + `S9GYRO.DAT` (33280 B) + `S9GYRO.CFG` | 开机从 SD 卡安装陀螺仪 + IBIS 记录器，每条视频旁生成一个 Gyroflow 用的 `.JSONL`（写不出时改为 `.GCSV` + `.IBS`）；默认 `MODE=CHECK` 只做内存检查。**已上机：内存检查与 `6K30`（1.3 版，2026-12-22）、`6KOG` 6K 全开门 29.97p / 23.98p（1.5 版）与 `6K65` 6K 全高 6:5 29.97p（当前 1.7 版，2026-12-23）；`4K24` / `GCSV` / `AUTO` / `4KOG60` 仅离线测试**。若需与扩展 OSD 共用，请直接使用 [`03_osd_firmware_pack`](../03_osd_firmware_pack/README.md) 中的 `B_RC37` / `B_RC37_EN`（已做内存隔离且默认 `MODE=OFF`）（贡献：**`@yshui1`** · [PR #5](https://github.com/wlxz-v/latent-venus/pull/5)，MIT） | [gyro_ibis_logger/README.md](gyro_ibis_logger/README.md) |

> **致谢**：`sd_playback_fix` 冷启全系统 4 核仿真验证引用开源模拟器 [`hesperus-emulator`](https://github.com/hesperus-project/hesperus-emulator)（`GPL-3.0-or-later`）。

## 新增三级功能包规范

每个三级包（`02_sd_autostart_packs/<pack_name>/`）统一遵循以下结构：

1. `sd_root/` — **唯一可直接拷入相机 SD 卡根目录的产物目录**（主引导名必须为 `S9AUTO.BIN`，S9C1 代码体 `<= 0x7E0` B = 2016 B，可通过 `fw21-loader` 四校验）。
2. `spec/` — 锁定哈希的上游 JSON 与二进制表规格，与任何外仓解耦。
3. `src/` — 包构建器与 ARM64 汇编生成源码（引用 `01_state8_base/kit/s9mod/`，动态相对路径）。
4. `tests/` — 离线校验与全链 ARM64 `bootrehearsal` 测试（覆盖正例、非 32 B 对齐分配、损坏载荷、预检中止、幂等、EEPROM 隔离等）。
5. `build_manifest.json` 与 `README.md` — 记录真实字节数、sha256、FNV-1a32、全部写入 VA 及待真机验证的 `UNCERTAIN` 清单。
