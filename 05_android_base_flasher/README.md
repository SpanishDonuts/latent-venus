# Android Base Flasher App — Latent Venus 底座 (v2.2.0)

[中文](#中文) · [English](#english)

---

## 中文

**Latent Venus 底座 Android App**（包名 `io.wlxz.lvflasher`，版本 `v2.2.0` / `versionCode 6`）是面向 **LUMIX DC-S9（FW 0210）** 的手机端 USB OTG 工具，专注两项核心能力：**独立串口开关（RAM `0x9340`）** 与 **State 8 持久化底座刷写/还原**，无需电脑与第三方驱动。

### 下载与校验

| 项目 | 值 |
| --- | --- |
| **安装包** | [LatentVenus-BaseFlasher-2.2.0.apk](LatentVenus-BaseFlasher-2.2.0.apk) (`118,179 B`) |
| **SHA-256** | `d048555b33d204dde5bdafe3e764e56204ace077af59cf793d18086f0601faa9` |
| **支持系统** | Android 7.0+ (`minSdk 24`, `targetSdk 34`, USB Host / OTG) |
| **界面语言** | 中英双语（自动跟随系统语言，顶栏支持一键 `中 / EN` 实时切换） |
| **设计规范** | 标准 Google Material Design 3（Material You），自动适配深浅色模式 |

### 核心特性

1. **标准 Google Material Design 3 界面**
   - 三页式 M3 底部导航栏：**连接（Connect）**、**底座（Base）**、**日志（Logs）**。
   - **三节点 USB 模式拓扑图**（`服务模式 04DA:2370 ⇄ CDC 串口 04DA:FFFE ⇄ 正常 USB`）与动态高亮的四步操作引导（含相机三键键帽提示）。
   - **九节点 State 0 → State 8 进度轨道**，刷写过程随日志实时更新。
   - 全屏语义着色运行日志（支持一键复制、清空、自动滚动开关及日志路径复制）。
2. **独立 RAM 串口开关（不依赖刷写计划）**
   - 在服务模式（`04DA:2370`）或串口模式（`04DA:FFFE`）下可独立执行 **打开串口（`9340=1`）** 与 **关闭串口（`9340=0`，拔插 USB 即恢复正常连接）**。
   - 仅修改易失性 RAM 选择子，严禁写入 EEPROM；支持全双工后台预读、多配置接口轮询与 DTR/RTS 脉冲恢复。
3. **底座刷写与安全闸门**
   - 载荷（`plan.json`、`S9PERS.BIN`、`handoff.bin`、`fnv.bin` 及 17 个扇区镜像）全内置于 APK，启动时逐一校验 SHA-256。
   - 仅操作七个白名单扇区（`0x02CC0000`、`0x0308DC00`、`0x03ABB200–0x03ABBA00`）；写前自动备份至应用私有目录，每步写后整页逐字节回读并复核三块持久区 FNV-1a 三元组，任何失配立即中止。

### 四步使用流程

1. **相机进入服务模式**：相机关机 → 同时按住 **回放 + AF-ON + ↓** 拨至开机 → 用支持数据传输的 USB 线（推荐 USB-A 转 C + OTG 转接头）连接手机，点「授予 USB 权限」。
2. **打开串口**：点「打开串口」（写入 `9340=1` 并回读确认）→ 保持相机开机，拔插一次 USB 线 → 相机重枚举为 `04DA:FFFE`。
3. **探测与刷入底座**：切至底部「底座」页 → 先点「探测状态」确认当前 State → 点「刷入底座 → State 8」（或点「还原原厂 → State 0」回滚）。
4. **恢复正常 USB**：切回「连接」页点「关闭串口」（写入 `9340=0`）→ 拔插 USB 线即恢复正常连接；**若刚刷入底座，请先拆电池静置 30 秒再正常开机生效**。

### 源码与构建

源码位于 [android_src/](android_src/)（纯 Android Framework Java 实现，零外部依赖，Gradle 8.9 / AGP 8.5.2 / JDK 17）。

```bash
cd 05_android_base_flasher/android_src
gradle assembleDebug
```

> **说明**：安装包使用标准调试证书签名，离线构建、签名校验、中英双语资源及全部 20 个内置载荷的 SHA-256 均已通过验证；部分手机的 USB OTG 线缆/PD 协商存在差异，建议优先使用 OTG 转接头配合数据线，并在「日志」页导出完整诊断日志以便排障。

---

## English

**Latent Venus Base Flasher for Android** (`io.wlxz.lvflasher`, `v2.2.0` / `versionCode 6`) is a standalone USB OTG companion app for **LUMIX DC-S9 (FW 0210)**. It provides two focused capabilities directly from an Android phone with no PC required: **volatile RAM serial switching (`0x9340`)** and **persistent State 8 base flashing / stock restore**.

### Download & Checksum

| Field | Value |
| --- | --- |
| **APK** | [LatentVenus-BaseFlasher-2.2.0.apk](LatentVenus-BaseFlasher-2.2.0.apk) (`118,179 B`) |
| **SHA-256** | `d048555b33d204dde5bdafe3e764e56204ace077af59cf793d18086f0601faa9` |
| **Requirements** | Android 7.0+ (`minSdk 24`, `targetSdk 34`, USB Host / OTG) |
| **Languages** | Bilingual English & Chinese (follows system locale + instant `中 / EN` top-bar toggle) |
| **Design** | Standard Google Material Design 3 (Material You), Light & Dark themes |

### Key Features

1. **Material Design 3 Interface**: 3-tab Navigation Bar (**Connect**, **Base**, **Logs**), live 3-node USB mode topology (`Service 04DA:2370 ⇄ CDC Serial 04DA:FFFE ⇄ Normal USB`), interactive 4-step checklist with camera keycaps, 9-node `State 0 → 8` flash progress track, and color-coded full-screen logs.
2. **Standalone RAM Serial Switch (`0x9340`)**: Enable (`9340=1`) or disable (`9340=0`, restoring normal USB on replug) from either Service Mode (`04DA:2370`) or CDC Serial (`04DA:FFFE`) without touching EEPROM. Full-duplex background CDC reader with multi-configuration probing and DTR/RTS pulse recovery.
3. **Strict Base Flashing Safety**: Embedded `lv-plan/1` payload verified by SHA-256 at startup; strictly limited to 7 whitelisted sectors (`0x02CC0000`, `0x0308DC00`, `0x03ABB200–0x03ABBA00`); automatic pre-write backup, full byte-for-byte read-back, and 3-block FNV-1a verification at every step.

### Quick Start

1. Power OFF camera → hold **Playback + AF-ON + Down** while switching ON → connect via USB OTG data cable and grant USB permission.
2. Tap **Enable Serial** (`9340=1`) → keep camera ON and replug USB to enumerate CDC serial (`04DA:FFFE`).
3. Switch to **Base** tab → tap **Probe State** → tap **Flash Base → State 8** (or **Restore Stock → State 0** to roll back).
4. Return to **Connect** tab → tap **Disable Serial** (`9340=0`) and replug USB. **After flashing State 8, remove the battery for 30 seconds before normal boot.**

### Source & Build

Zero-dependency pure Android Framework Java source is included in [android_src/](android_src/) (AGP 8.5.2 / JDK 17).
