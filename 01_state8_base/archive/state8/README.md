# state 8 flash 持久化补丁 · 独立归档

本目录把「state 8 flash 持久化补丁」从项目主线里**单独切出来归档**：一份可脱离
主线代码独立读懂、独立复核、独立复现的封存件（仅包含纯离线工具，不依赖 `kit`）。

- 归档日期：2026-12-13
- 来源：从开发主线 `lumix-s9-end` 中切出，**不被主线导入**；本目录自身可独立运行
- 定位基准：下文所有命令都以**项目根目录**为当前工作目录（即 clone 下来的 `lumix-s9-sd-mod/`），与 clone 路径无关
- 机型 / 固件：Panasonic LUMIX DC-S9 / FW 0210
- 归档时的相机状态：**state 8**（三块整块 FNV = `96B33CE6 / 2ACB7521 / AC4B8B05`）
- 真机结论：八步 install（0→8）与**八步** uninstall（8→0，含前置 `revert-1`）
  双向通过，逐状态三块整块 FNV 与官方 `survey.state_table` 全等，完全可逆；正常模式开机实测开机链自行生效
- 归档体量：24 个文件，约 87 KiB（89.5 KB）；离线自证 270 条判据全绿（`docs/` 三篇摘录已移出至 `_removed_20261214/01_state8_base/archive/state8/docs/`）

## 1. 一句话定义

state 8 = **原厂 install-1..7 之后再叠一步 update-1**。八步写完，相机每次开机都从
补丁镜像启动：钩子 `0x11CA5E4C4` → wrapper `0x11E5AA900` → loader `0x11E5AA400` →
读卡模块（`A:\S9AUTO.BIN`）。全程**不需要 RAM 激活**。

## 2. 目录结构

```
archive/state8/
├── README.md                     本文（索引 + 结论 + 判据）
├── docs/                        （已移出：摘要 / 4404 / 4405 三篇，见 _removed_20261214/）
├── data/
│   ├── sectors.json               state 8 七个扇区镜像（hex + sha256 + FNV）+ 中间态说明 + 三块三元组
│   ├── state_table.json           九个状态 × 三块 FNV + 七个 pin（相机自报口径）
│   ├── backup_state0.json         state 0 原厂七扇区备份清单（512 B × 7，sha256）
│   └── run_2026-12-13.json        state 8 真机读块实测原始结果（24 段，精简版）
├── bin/
│   ├── state8_sectors/            七个扇区 512 B 二进制（可直接 dd 比对）
│   │   ├── sector_02CC0000.bin
│   │   ├── sector_0308DC00.bin
│   │   ├── sector_03ABB200.bin
│   │   ├── sector_03ABB400.bin
│   │   ├── sector_03ABB600.bin
│   │   ├── sector_03ABB800.bin
│   │   └── sector_03ABBA00.bin
│   ├── intermediate/              install-2 / revert-1 中间态 512 B 镜像（pin 0xE7277CFA）
│   │   └── sector_03ABB400.bin
│   └── state0_sectors/            state 0 原厂七扇区备份（回滚源，512 B × 7）
├── tools/                        纯离线工具（零 kit 依赖，不连串口，不写 flash）
│   ├── verify_archive.py         离线自证：镜像 ↔ 扇区 FNV ↔ pin ↔ 计划 ↔ 状态表全链闭合
│   └── plan.py                   打印八步装机 / 八步回滚的执行计划（零副作用，不连相机）
└── patch/
    ├── flash_steps.json          八步装机 + 八步回滚的完整目标参数（表驱动）
    └── restore_plan.json         八步完整回滚 + 五步「断开机链」最小方案
```

## 3. 三块 FNV 与七个 pin（权威口径）

| 块 | 基址 | 大小 | state 0 FNV | **state 8 FNV** |
|---|---|---|---|---|
| blk0 | `0x02CC0000` | `0x20000` | `23A386CD` | **`96B33CE6`** |
| blk1 | `0x03080000` | `0x20000` | `D2F86300` | **`2ACB7521`** |
| blk2 | `0x03AA0000` | `0x20000` | `81B272B0` | **`AC4B8B05`** |

七个扇区在 state 8 下的 pin（每 512 B 镜像的 FNV-1a32）：

| idx | 地址 | 所属块 | state 8 pin | 写入步骤 |
|---|---|---|---|---|
| 0 | `0x02CC0000` | blk0 | `40FA9C71` | install-6 |
| 1 | `0x0308DC00` | blk1 | `5E0BFC17` | install-7 |
| 2 | `0x03ABB200` | blk2 | `0D6627A3` | install-1 |
| 3 | `0x03ABB400` | blk2 | `DEDE19BA` | install-2（`E7277CFA`）→ **update-1** |
| 4 | `0x03ABB600` | blk2 | `98F9815A` | install-3 |
| 5 | `0x03ABB800` | blk2 | `20CC5494` | install-4 |
| 6 | `0x03ABBA00` | blk2 | `096C5A4A` | install-5 |

> 校验口径：整块 = 对 `[块基址, +0x20000)` 逐字节 FNV-1a32（offset basis
> `0x811C9DC5`、prime `0x01000193`、无末尾混合）；扇区 = 对 512 B 镜像同算法。
> 七条扇区是**唯一**允许写的地址，其余扇区一个字节都不碰。

## 4. 怎么用

```bash
# 以下命令均在项目根目录下执行（cd 到 clone 目录即可，无绝对路径依赖）

# ① 归档自证（不连相机、不碰 flash、零 kit 依赖，纯离线）
python -X utf8 01_state8_base/archive/state8/tools/verify_archive.py

# ② 打印八步装机计划 / 八步回滚计划（零副作用）
python -X utf8 01_state8_base/archive/state8/tools/plan.py --chain install
python -X utf8 01_state8_base/archive/state8/tools/plan.py --chain rollback
#    只想断开机链、不求回到原厂：加 --minimal（五步，落到 state 3）
python -X utf8 archive/state8/tools/plan.py --chain rollback --minimal
```

> 若需在真机服务模式（COM3）做只读复核，请回到主线仓库使用 `s9.py hookcheck` 与
> `data/evidence/2026-12-13_node5_blockfnv_state8/_fnv8_driver.py`（搬缓冲版 `S9FREAD`）；
> 本封存目录仅保留纯离线工具，不直接驱动串口。

## 5. 判据

- **离线自证**：`verify_archive.py` 必须全绿（270 条判据）——七个 state 8 镜像、一个中间态镜像与七个 state 0 镜像的 sha256/FNV 互相闭合，`state8_hex` 与二进制逐字节一致，16 步状态机模拟全等，`restore_plan.json` 与 `plan.py` 黑盒输出闭合，`run_2026-12-13.json` 命中 state 8。
- **真机（install 完成）**：主线 `data/evidence/2026-12-13_install/install_run.json` 里八步 `ok:true`，末步 `verify.state == 8` 且 `verify.fnv == [2528328934, 717976865, 2890631941]`（即 `96B33CE6 / 2ACB7521 / AC4B8B05`）。
- **真机（只读复核）**：归档 `data/run_2026-12-13.json`（取自晚间 `S9FREAD` 24 段实测）三块 `complete:true` 且 `match:true`，与主线 `s9.py hookcheck` 的 `patch-live` 结论互证。
- **可逆**：主线 `data/evidence/2026-12-13_install/install_run_uninstall.json` 与 `plan.py --chain rollback` **八步**走完（`revert-1` 8→7，再 `restore-1..7` 7→6→5→4→3→2→1→0），三块 FNV 回到 `23A386CD / D2F86300 / 81B272B0`，即 state 0。
- **为什么是八步不是七步**：`restore-1..7` 的起点是 **state 7**；在 state 8 上必须先走
  `revert-1` 把 `0x03ABB400` 从 `DEDE19BA` 退回 `E7277CFA`（= `install-2` 的中间态镜像，位于 `bin/intermediate/sector_03ABB400.bin`），
  否则链一开就对不上表。
- **最小断链**：`--chain rollback --minimal` 走 `revert-1` + `restore-1..4` 五步，落到
  **state 3**——已足够让下次开机不再走补丁镜像，但**不是原厂态**（`blk2` 的扇区 2/3/4 仍留着 `install-1/2/3` 内容），别拿它当"已还原"。

## 6. 风险与纪律

- 写 flash 只在 RAM 通路完全跑通后进行；每次写前先整页备份该扇区。
- 白名单外扇区不写；EEPROM 禁区 `0x10F810000..0x10F9163FF` 任何层不得写。
- 固件必须 0210，指纹不符即停。
- 每步写完立刻读回逐字节比对，再复核整块 FNV；任一步失败立刻停，按
  `restore_plan.json` 收尾，绝不带着中间态开机。
- 本目录为**封存快照**：主线代码演进不影响这里的字节。要改动请复制出去改，
  改完重新跑 `verify_archive.py` 才能回填。
