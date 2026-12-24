# Latent Venus — `B_RC31` / `B_RC31_EN` 发布说明（中英双语完整包） / Release Notes

> **适用机型与固件 / Target**: Panasonic LUMIX DC-S9 · Firmware `0210`  
> **最新双语言包 / Latest Dual-Language Packs**（共享 `S9MOD.PKG` / `S9AUTO.BIN` / `S9MOD.CFG`，按需任选其一）:
> - **中文界面 / Chinese UI**: [`S9_0210_B_RC31.zip`](S9_0210_B_RC31.zip) (`36,171 B`) · SHA-256 `d85781117f6902de6d31830cedb0a5b6f8c0689732ed225450d02714bd38e10c`
> - **English UI (pure ASCII)**: [`S9_0210_B_RC31_EN.zip`](S9_0210_B_RC31_EN.zip) (`36,312 B`) · SHA-256 `b3fd55240697a2b1906644382c8b4630be2d96d9c71f9213ac35fba6d7bea298`
>
> **验证状态 / Status**: **中/英文包离线 Unicorn A64 仿真与静态检查全部通过；`B_RC31` / `B_RC31_EN` 整包真机复验待执行**  
> **安全边界 / Safety**: 运行期 100% RAM-only，零写入 Flash / EEPROM（`0x10F810000..0x10F9163FF` 隔离）。移除 SD 卡 4 个文件并拆电池 30 秒冷启动即可完全恢复原厂行为。

---

## `B_RC27` → `B_RC31` 完整变更日志

| 版本 | 核心变更 | 验证状态 |
| --- | --- | --- |
| **`B_RC27`** *(上次 GitHub 发布)* | 13 档（10 视频 + 3 独立解锁：`S0B` ProRes / `S1` 0% 降噪 / `S18` 14-bit RAW）；移除偶发录制卡死的 `3K 16:9 120p` (`0x010F`) | 离线通过 |
| **`B_RC27_FIX`** | 修复**冷启动无法开启 / 自动恢复 ProRes (`S0B FW`)**：实机 COM3 快照确认冷启动 `SCRATCH_MENU` (`0x11E5B4000..0x11E5B6000`) 为未初始化 `0xFF` 加随机位翻转（非全零），旧版 `__vo_bulk` 要求全零导致误判 `ST_M3_PRECHECK`。新增 `__indep_cold_menu_stock`，仅在所有 `OP_PATCH_U32` 严格匹配原厂且全部 bulk 目标落在 `SCRATCH_MENU` 内时放行 | 离线通过；用户真机确认 ProRes 已修复 |
| **`B_RC28` / `B_RC28_FIX`** | 新增 **ARRI LogC3 V3 71Q** 双曲线档位（`0x0113` `ARRI LOGC3 K1` 标准原厂 / `0x0114` `ARRI LOGC3 SOFT` 实测特化，支持互斥自动切换与逐字节恢复），总档位 **`13 → 15`**；优化字库与核心体积（`S9CORE.BIN` 软余量由 `100 B` 释放至 `3,728 B`）；`B_RC28_FIX` 合入冷启动 ProRes 修复 | 离线通过；用户真机确认冷启动修复 |
| **`RC29`** | **原生照片格调菜单整合**：重排 `listA`、动态 `listB` (`0x11C902600`) 与动态 `listC` (`0x11C902800`)，使 **ARRI LogC3 紧跟 V-Log 之后**可直接拨轮选择，并加入 **MY1–MY10 基础照片格调列表** | 真机已验证原生菜单选择、MY1 基础格调、LCID/LCRB 实时 LUT 预览与成片 |
| **`RC30`** | **LUT 标记格调保持修复**：定位并清除 P06 两处共享位掩码的 **bit 37**（`0x11C8DC37C: F2C00402 → F2C00002`、`0x11C8DC4B8: F2C00403 → F2C00003`），修复套用 `#LUMIXPHOTOSTYLE LOGC3` 标记 LUT 时格调自动跳回 V-Log；明示 V-Log / 无标记仍按原策略保持 V-Log | 离线模拟通过（66 次读写验证） |
| **`B_RC31`** *(当前发布)* | **修复 ARRI LogC3 开启后无法在 OBS 菜单关闭**（半按快门确认后仍为开启）：定位 P06 运行时 `0x11c5d8510` 会动态改写 16 B 照片格调描述符 `byte +2`（可见性标志 ∈ `{0x01, 0x02, 0x04}`），影响 `listA` 与动态 `listB`/`listC`，导致旧版逐字节比对返回 `ST_M3_PRECHECK` (`0x53396F1D`)。新增叶子函数 `__ps_desc_match_at`，仅对静态 `listA/B/C` 与动态 `listB` (`0x11C902600..7F0`) / `listC` (`0x11C902800..940`) 中 **16 B 对齐、`byte +3 == 0x01`、ID `[0..1]` 相同** 的描述符允许 `byte +2 ∈ {1, 2, 4}`，接入 `__vo_patch` / `__indep_applied`（patch 与 bulk 循环）/ `__pre_patch`。直接复用 `RC30-stock` `S9MOD.PKG`，完整汇总 `RC27_FIX` + `RC28` + `RC29` + `RC30` + `RC31` 全部修复 | **离线全通过；待真机复验** |

---

## English Summary (`B_RC27` → `B_RC31`)

`B_RC31` (Chinese UI, 4-file complete pack) rolls up every fix since `B_RC27`:
1. **`B_RC27_FIX` / `B_RC28_FIX` — Cold-boot ProRes (`S0B FW`) fix**: live COM3 captures showed cold-boot DRAM in `SCRATCH_MENU` (`0x11E5B4000..0x11E5B6000`) is `0xFF` with random single-bit clears rather than zero-filled. Added `__indep_cold_menu_stock` (requires all `OP_PATCH_U32` sites to strictly match stock and all `OP_BULK_COPY` ops inside `SCRATCH_MENU`).
2. **`B_RC28` — ARRI LogC3 V3 71Q dual curves**: added `0x0113` (`ARRI LOGC3 K1`) and `0x0114` (`ARRI LOGC3 SOFT`) with mutual-exclusion auto-swap (`13 → 15` profiles) and expanded `S9CORE.BIN` soft headroom (`100 B → 3,728 B`).
3. **`RC29` — Native Photo Style menu integration**: reordered `listA` / dynamic `listB` (`0x11C902600`) / dynamic `listC` (`0x11C902800`) so `ARRI LogC3` sits right after `V-Log` and appears in `MY1–MY10` base Photo Style lists (confirmed on-camera with live LUT preview & recording).
4. **`RC30` — LUT tag persistence fix**: cleared bit 37 in two shared P06 bitmasks (`0x11C8DC37C`: `F2C00402 → F2C00002`, `0x11C8DC4B8`: `F2C00403 → F2C00003`) so `LOGC3`-tagged LUTs retain `ARRI LogC3` while explicit `V-Log` / untagged LUTs keep stock behavior.
5. **`B_RC31` — ARRI LogC3 turn-OFF fix**: runtime P06 helper `0x11c5d8510` mutates descriptor `byte +2` (visibility flag in `{0x01, 0x02, 0x04}`) inside `listA`, dynamic `listB`, and dynamic `listC`, causing strict byte-exact `__indep_applied` / `__pre_patch` checks to return `ST_M3_PRECHECK` (`0x53396F1D`) when disabling ARRI. Added leaf helper `__ps_desc_match_at` allowing only `byte +2 ∈ {1, 2, 4}` on 16B-aligned descriptors (`byte +3 == 0x01`, identical ID) inside those exact ranges.

> **English UI Pack**: [`S9_0210_B_RC31_EN.zip`](S9_0210_B_RC31_EN.zip) (`36,312 B`, pure-ASCII `STR_POOL_BYTES` compile-time guard, 15 profiles) includes **all** `RC27_FIX`–`RC31` fixes and shares the exact same `S9MOD.PKG` / `S9AUTO.BIN` / `S9MOD.CFG` as the Chinese edition.

---

## 文件校验 / Checksums (`B_RC31` & `B_RC31_EN`)

| 文件 | 大小 | SHA-256 | 说明 |
| --- | ---: | --- | --- |
| `S9_0210_B_RC31_EN.zip` | `36,312 B` | `b3fd55240697a2b1906644382c8b4630be2d96d9c71f9213ac35fba6d7bea298` | 英文 UI 完整 4 文件更新包（纯 ASCII） |
| `S9CORE.BIN`（EN） | `49,512 B` | `7ae5e5235be217b29d6f264079333ee115e9c011e98aa69dfd433029fad79b92` | 纯 ASCII 字符串池（软余量 `3,736 B` / 硬余量 `16,024 B`） |
| `S9_0210_B_RC31.zip` | `36,171 B` | `d85781117f6902de6d31830cedb0a5b6f8c0689732ed225450d02714bd38e10c` | 中文 UI 完整 4 文件更新包 |
| `S9CORE.BIN`（CN） | `49,520 B` | `8c6379fb154e4e42cb332d924ebe8d26ffab562ed7745508be73e6264da16f97` | 中文核心（软余量 `3,728 B` / 硬余量 `16,016 B`） |
| `S9MOD.PKG`（共用） | `48,616 B` | `34f37acf1e96389509b7efb62ad8eb893b26dd388babf6a8acd4cd31dbad7d10` | 复用 `RC30-stock`（15 档：10 视频 + 5 独立解锁） |
| `S9AUTO.BIN`（共用） | `1,148 B` | `068fcbf9a0cb7a88432dd85a84e4b335dfb81cfaad7e17f681306fb9487c1536` | 与 `B_rc10..RC27` 逐字节一致 |
| `S9MOD.CFG`（共用） | `28 B` | `9324b33216dd675de81bf7fef6aa4f8363ae1bb068f60dcb8be8791aba75bce5` | 与 `B_rc10..RC27` 逐字节一致 |

## 离线验证摘要（`B_RC31`）

- ZIP 完整性、`S9CORE.BIN` 确定性重建、`pkg.verify`、`__pkg_structure_guard`（15 档）通过。
- 基于 **两份实机冷启动快照**（`service-20261224-015805.json` 与 `rc27-com3-20261224-021946.json`）：
  - `S0B FW` ProRes 冷启动 `0xFF` → 开启 → 关闭 → 开启，以及 `__m3_resume_saved` 自动恢复与热重入幂等通过。
  - `ARRI K1` 从实机状态开启 → 模拟运行时 `listA` / `0x11C902600` / `0x11C902800` 的 `byte +2` 翻转 → `__indep_applied == 1`、`__m3_sync_indep_mask` 保持 `0x08` → 关闭后清零所有 cave 并恢复 `RC30` 掩码通过。
  - `K1 → SOFT` 互斥自动切换及 `SOFT` 关闭（带 `byte +2` 翻转）通过。
  - `__m3_resume_saved` `S0B+K1`（`0x09`）冷启动恢复与带 `byte +2` 翻转热重入通过。
- **12 项负向安全测试**（`byte +2` 改为 `0x00`/`0x03`/`0xFF`、ID/`byte +3`/终止符/伽马表/`+4` 未对齐字/代码补丁篡改、脏 `S0B` u32 位点、非 `SCRATCH_MENU` 脏 bulk 目标）全部 fail-closed 返回 `ST_M3_PRECHECK` 且零写入。
- 全档位共存（`S0B + S1 + S18 + K1 → SOFT` + `__m3_restore_all`）、RC30 LUT 标记模拟（tag `37 → 37`、`10/48 → 10`，66 次读写）、`2xQ` 唤醒回归、OSD 中文渲染检查全部通过。

> **重要说明**：上述为离线 Unicorn 仿真与静态检查结果；**`B_RC31` 整包尚未在真机上复现验证**。

## 部署与回退 / Deploy & Rollback

1. 确认机身处于 **FW 0210** 且已安装 **State 8** 底座（服务选择子 `0x9340 = 0`）。
2. 解压 `S9_0210_B_RC31.zip`，将全部 4 个文件（`S9AUTO.BIN`、`S9CORE.BIN`、`S9MOD.PKG`、`S9MOD.CFG`）复制到 SD 卡根目录（覆盖旧包前请先备份；**切勿**与 `prores_alli` 或独立 `sd_playback_fix/S9AUTO.BIN` 混用）。
3. 关机 → **拆电池静置 30 秒** → 装回电池正常开机。
4. **回退**：删除/替换 SD 卡根目录上述 4 个文件 → 拆电池 30 秒 → 正常开机。

### 真机验收建议顺序
1. 冷启动开机 → 确认 ProRes (`S0B FW`) 可正常开启/关闭。
2. 开启 `ARRI LogC3 K1` → 切换拍摄模式 / 进出菜单 / 加载 `R29LC` LUT（确认保持 `ARRI LogC3`，`R29VL` 仍选 V-Log）。
3. 打开 OBS 菜单将 `ARRI LogC3 K1` 选为**关闭并半按快门确认** → 确认状态变为关闭且重开仍为关闭。
4. 测试 `K1 → SOFT` 互斥切换与 `SOFT` 单独关闭。

## 宣传海报与实跑预览

![Latent Venus B_RC31 中文宣传海报](previews/promo_rc31_zh_3x4.png)
![B_RC31_EN 英文界面 Unicorn 验收](previews/RC31_EN_verify.png)
![B_RC31 中文界面 Unicorn 验收](previews/RC31_verify.png)
