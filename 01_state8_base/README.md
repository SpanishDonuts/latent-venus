# 01_state8_base（State 8 Flash 持久化底座 · 完整独立副本）

本目录完整复制备份了 DC-S9 FW 0210 **State 8 Flash 持久化底座** 所需的全部工作文件与实现路径，不依赖上游仓库，可直接单独用于离线校验、真机探针、State 8 安装与 State 0 完整回滚（也可通过项目根目录的 [S9_一键刷入工具.bat](file:///D:/DSH/work/lumix%20s9%20sd%20mod/S9_%E4%B8%80%E9%94%AE%E5%88%B7%E5%85%A5%E5%B7%A5%E5%85%B7.bat) 交互调用）。

## 目录结构

| 路径 | 职责与内容 |
| --- | --- |
| [archive/state8/](file:///D:/DSH/work/lumix%20s9%20sd%20mod/01_state8_base/archive/state8/README.md) | 纯离线 State 8 封存归档（24 个文件：扇区镜像、状态表、实测证据、`plan.py`、`verify_archive.py` 270 项自证；`docs/` 三篇摘录已移出） |
| [archive/legacy-reference/card/](file:///D:/DSH/work/lumix%20s9%20sd%20mod/01_state8_base/archive/legacy-reference/card/fw21-loader.bin) | 原厂/参考 `fw21-loader.bin` (944 B) 与 `fw21-wrapper.bin` (136 B)，供 `chain` / `hookcheck` / `bootrehearsal` 只读加载 |
| [res/card/](file:///D:/DSH/work/lumix%20s9%20sd%20mod/01_state8_base/res/card/fw21-loader.bin) | `fw21-loader.bin` (944 B) 与 `fw21-wrapper.bin` (136 B) |
| `res/blobs/` | 16 个 `fw21-persistent-*.bin`（`install-1..7`、`update-1`、`revert-1`、`restore-1..7`）；`block_verify` / `storage_probe` 两个 helper 镜像已移出 |
| [data/flash_layout.json](file:///D:/DSH/work/lumix%20s9%20sd%20mod/01_state8_base/data/flash_layout.json) | 扇区白名单、16 个步骤镜像参数与 `survey.state_table`；`helpers` 段仍留着两个已移出 helper 镜像的文件名，属历史元数据，无代码读取 |
| `build/card/S9PERS.BIN` | 机内持久化刷写卡模块（1112 B） |
| [build/install_backup/](file:///D:/DSH/work/lumix%20s9%20sd%20mod/01_state8_base/build/install_backup/manifest.json) | 真机首次抓回的 State 0 原厂七扇区 512 B 备份 + `manifest.json`（相对路径） |
| [build/_install.py](file:///D:/DSH/work/lumix%20s9%20sd%20mod/01_state8_base/build/_install.py) | 8 步 install / uninstall 驱动：含 `sess.assert_firmware()`、`--probe-state`、写前实时起始态护栏、`--offline`/`--port`/`--out` 及 `try/finally` 清理暂存 RAM 与释放串口 |
| [build/_flashprobe.py](file:///D:/DSH/work/lumix%20s9%20sd%20mod/01_state8_base/build/_flashprobe.py) | Flash 写探针与会话连接辅助（已改为相对 `ROOT` 与可配置 `port`） |
| [build/_fnv8.py](file:///D:/DSH/work/lumix%20s9%20sd%20mod/01_state8_base/build/_fnv8.py) | `S9FREAD` 三块 128 KiB 整块 FNV 只读复核（避开正常区控制块） |
| `kit/` | 核心 `kit.s9mod` 运行与 ARM64 仿真库（33 个模块，含 `arm` 注册表源码 `codex_boot` / `codex_persist` / `codex_tramp` / `codex_mover` / `codex_patch` 与 `codex_fread`） |
| [tools/s9_tool.py](file:///D:/DSH/work/lumix%20s9%20sd%20mod/01_state8_base/tools/s9_tool.py) | [S9_一键刷入工具.bat](file:///D:/DSH/work/lumix%20s9%20sd%20mod/S9_%E4%B8%80%E9%94%AE%E5%88%B7%E5%85%A5%E5%B7%A5%E5%85%B7.bat) 的中文菜单主程序（`--selftest` / `--deploy-sd PATH` / `--port COMx` / 交互菜单 `[0-8]`） |
| [tools/selftest_base.py](file:///D:/DSH/work/lumix%20s9%20sd%20mod/01_state8_base/tools/selftest_base.py) | 底座独立性离线自检脚本（62 项判据） |
| [tools/exit_service.py](file:///D:/DSH/work/lumix%20s9%20sd%20mod/01_state8_base/tools/exit_service.py) | 服务模式收尾工具（USB 选择子 `0x9340` 归零与回读） |
| [s9.py](file:///D:/DSH/work/lumix%20s9%20sd%20mod/01_state8_base/s9.py) | CLI 入口（精简版：只保留 `hookcheck` 只读存活校验；历史子命令原文见 `_removed_20261214/01_state8_base/s9.py`） |

> 注：本底座只保留 State 8 持久化与仿真真正依赖的文件。`data/` 只剩 `flash_layout.json`；`address_map.json`、`res/emb/*.json`、两个 helper 镜像、`archive/state8/docs/*.md` 与 19 个无调用方的历史模块（含 legacy 机内 GUI 菜单引擎）已移出到项目根目录的 `_removed_20261214/`，按原相对路径存放，可随时原样放回。

## 常用命令（均在 `01_state8_base/` 下执行）

### 离线检查与计划（零串口、零硬件接触）

```powershell
# 1. State 8 封存归档 270 项离线自证
python -X utf8 archive/state8/tools/verify_archive.py

# 2. 底座完整独立性自检（62 项：无旧路径残留 + 安全护栏 + State0 备份校验 + CLI 烟雾）
python -X utf8 tools/selftest_base.py

# 3. 查看 State 8 8 步安装 / 回滚计划
python -X utf8 archive/state8/tools/plan.py --chain install
python -X utf8 archive/state8/tools/plan.py --chain rollback

# 4. 离线核对 _install.py 的安装/卸载计划与内存窗不重叠布局
python -X utf8 build/_install.py --plan --offline
python -X utf8 build/_install.py --plan --offline --chain uninstall --from-state 8
```

### 真机服务模式操作（仅在接入 DC-S9 并进入服务模式时执行）

```powershell
# 只读判定当前 RAM 中 State 8 钩子/loader/wrapper 是否存活（不写 Flash/RAM）
python -X utf8 s9.py hookcheck --port COM3

# 只读探测当前 Flash 所处状态 State 0..8（仅借用空地 RAM 算整块 FNV，并在退出清理）
python -X utf8 build/_install.py --probe-state --port COM3

# 审计暂存区残留并打印计划（只读 COM3，不写 RAM/Flash）
python -X utf8 build/_install.py --plan --port COM3

# 执行 8 步安装到 State 8（含写前固件与起始态护栏、每步回读 + 整块 FNV 验证，结果存至 build/runs/）
python -X utf8 build/_install.py --chain install --steps 8 --verify --port COM3

# 从 State 8 完整卸载回到 State 0（含起始态护栏、revert-1 + restore-1..7 共 8 步 + FNV 复核）
python -X utf8 build/_install.py --chain uninstall --from-state 8 --verify --port COM3

# 单独复核 State 8 三块整块 FNV（只写 RAM 空地）
python -X utf8 build/_fnv8.py --port COM3 --blocks 0,1,2

# 退出服务模式前清除 USB 选择子 0x9340
python -X utf8 tools/exit_service.py --port COM3
```

## 让 State 8 开机链生效：拆卸电池 30 秒彻底断电后重启（必读）

刷完 State 8 并把选择子 `0x9340` 归零（`tools/exit_service.py`）之后，**只拨电源开关关机不够**，必须走一次完整冷启动：

1. 拔掉 USB 线。
2. 关机后**拆下电池，静置 30 秒**（彻底断电）。
3. 装回电池，**正常开机**（不要按 Playback + AF-ON + 方向键下 的服务模式三键组合）。

只有经过「拆卸电池 30 秒彻底断电」这一次完整冷启动，State 8 的开机链（`HOOK 0x11CA5E4C4` → `WRAPPER 0x11E5AA900` → `LOADER 0x11E5AA400`）才会真正挂上，SD 卡根目录的 `S9AUTO.BIN` / `S9PRMR.DAT` 才会被读取，补丁才生效。

> 判据：服务模式下 `s9.py hookcheck` 仍显示 `patch-absent` 属正常（钩子由 Flash 补丁在正常开机时才写进 RAM）；Flash 是否到位用 `python -X utf8 build/_install.py --probe-state --port COM3`（三块整块 FNV = `96B33CE6 / 2ACB7521 / AC4B8B05`）。
