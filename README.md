# lumix s9 sd mod（DC-S9 FW 0210 · State 8 持久化底座 + SD 卡自启功能包）

本目录是一个**完全独立**的三级结构工程：把「Flash State 8 常态化引导底座」与「SD 卡双文件自启功能包」彻底封装在同一目录下，不依赖外部仓库运行时路径，并附带 Windows 批处理一键刷入与运维入口 [S9_一键刷入工具.bat](file:///D:/DSH/work/lumix%20s9%20sd%20mod/S9_%E4%B8%80%E9%94%AE%E5%88%B7%E5%85%A5%E5%B7%A5%E5%85%B7.bat)。

## 三级目录结构

```text
lumix s9 sd mod/                           [一级：总项目根目录]
├── README.md                              本总览与快速上手指南
├── S9_一键刷入工具.bat                     Windows 批处理一键工具（自检 / 探测 / 刷入 / SD部署 / 卸载）
├── 01_state8_base/                        [二级 ①：State 8 Flash 持久化底座（全依赖独立备份）]
│   ├── README.md                          底座清单、离线验证与刷写/回滚命令
│   ├── archive/                           state8 270/270 离线自证归档 + loader/wrapper 权威字节
│   ├── build/                             _install.py / _fnv8.py / _flashprobe.py / S9PERS.BIN / 7 扇区 state0 备份
│   ├── data/                              flash_layout.json / address_map.json
│   ├── kit/                               完整 kit.s9mod 运行与仿真工具包
│   ├── res/                               18 份持久化步骤 blob + loader/wrapper + 规格描述
│   ├── tools/                             s9_tool.py（中文菜单主程序）/ selftest_base.py / exit_service.py
│   └── s9.py                              CLI 入口（hookcheck / rehearse / card / simulate 等）
└── 02_sd_autostart_packs/                 [二级 ②：SD 卡功能自启包总目录]
    ├── README.md                          功能包索引与三级功能包开发规范
    └── prores_alli/                       [三级：ProRes + All-Intra 全套双文件自启包]
        ├── README.md                      使用说明、字节规格、离线彩排结果与 UNCERTAIN 清单
        ├── build_manifest.json            构建清单与全部 17 站点地址映射
        ├── sd_root/                       直接复制到相机 SD 卡根目录的文件（仅此两文件）
        │   ├── S9AUTO.BIN                 1520 B（S9C1 自启加载器 + 补丁引擎）
        │   └── S9PRMR.DAT                 2928 B（PMR1 格式 5 门禁 + 12 指针 + 2 张表载荷）
        ├── spec/                          pinned 上游规格与原始表二进制
        ├── src/                           format_spec.py / s9auto_prores_alli.py / build_pack.py
        └── tests/                         test_prores_alli_pack.py（11 组全链 ARM64 彩排验证）
```

## 分层设计

1. **Flash 持久层（[01_state8_base/README.md](file:///D:/DSH/work/lumix%20s9%20sd%20mod/01_state8_base/README.md)）**
   只做一次 8 步 Flash 写入（`install-1..7` + `update-1`，state 0 → state 8），在正常开机链挂接 `HOOK 0x11CA5E4C4` → `WRAPPER 0x11E5AA900` → `LOADER 0x11E5AA400`。写入前会自动核验 `DC-S9 / FW 0210` 指纹并实时探测当前 Flash 状态（防重刷或中间态撕裂），并在 `finally` 中清零暂存 RAM 与释放串口。
2. **SD 功能自启包（[02_sd_autostart_packs/README.md](file:///D:/DSH/work/lumix%20s9%20sd%20mod/02_sd_autostart_packs/README.md)）**
   功能补丁留在 SD 卡根目录，随插随用、随拔失效，无需反复擦写 Flash。以 [prores_alli](file:///D:/DSH/work/lumix%20s9%20sd%20mod/02_sd_autostart_packs/prores_alli/README.md) 为例，采用 `S9AUTO.BIN`（引导体，1520 B）+ `S9PRMR.DAT`（数据与站点载荷，2928 B）双文件架构，通过固件 `ALLOC(0x11CA5EEE0)` 动态申请 `0x1000` 字节堆内存，避开服务模式实测非空的 `0x11E5B4000..0x11E5B6000` 区间及原厂控制块 `0x11E5AAA00`。

## 快速开始

### 1. 一键批处理入口（推荐）

双击运行或终端执行：

```bat
"D:\DSH\work\lumix s9 sd mod\S9_一键刷入工具.bat"
```

非交互命令行模式（可用于自动检验或脚本部署）：

```bat
"D:\DSH\work\lumix s9 sd mod\S9_一键刷入工具.bat" --selftest
"D:\DSH\work\lumix s9 sd mod\S9_一键刷入工具.bat" --deploy-sd E:\
```

菜单支持：`[1]` 离线全套自检（270 + 62 + 11）、`[2]` 串口只读状态探测（`hookcheck` + `--probe-state`）、`[3]` 刷入 State 8 底座（需输入 `YES` 确认，含起始态护栏与逐块 FNV 验证）、`[4]` SD 卡双文件部署及 SHA-256 核验、`[5]` 清除 `0x9340` 退出服务模式、`[6]` 完整卸载回 State 0（需输入 `UNINSTALL`）、`[7]` 串口扫描切换、`[8]` 重建严格/可选 `prores_alli` 包。

> **实现说明**：`.bat` 只是**纯 ASCII 瘦启动器**（`chcp 65001` + 探测 Python + 转发 `%*`）；全部中文菜单与交互逻辑在 [01_state8_base/tools/s9_tool.py](file:///D:/DSH/work/lumix%20s9%20sd%20mod/01_state8_base/tools/s9_tool.py)。这是因为 cmd.exe 解析含 UTF-8 多字节中文行的批处理文件时会错位切行，导致菜单条目被静默吞掉（曾只显示 `1/2/6/0` 并报 `'[8]' is not recognized as an internal or external command`）。菜单渲染与全部动作已改为 Python 后 9 个选项完整显示、`stderr` 为空。

### 2. 手工离线自检（零串口接触）

```powershell
python -X utf8 "D:\DSH\work\lumix s9 sd mod\01_state8_base\archive\state8\tools\verify_archive.py" --quiet
python -X utf8 "D:\DSH\work\lumix s9 sd mod\01_state8_base\tools\selftest_base.py"
python -X utf8 "D:\DSH\work\lumix s9 sd mod\02_sd_autostart_packs\prores_alli\src\build_pack.py"
python -X utf8 "D:\DSH\work\lumix s9 sd mod\02_sd_autostart_packs\prores_alli\tests\test_prores_alli_pack.py"
```

### 3. 让补丁生效：拆卸电池 30 秒彻底断电后重启（必读）

Flash 刷到 State 8、并已用菜单 `[5]` 把选择子 `0x9340` 归零之后，**只拨电源开关关机不够**，必须走一次完整冷启动：

1. 拔掉 USB 线。
2. 关机后**拆下电池，静置 30 秒**（彻底断电）。
3. 装回电池，**正常开机**（不要按 Playback + AF-ON + 方向键下 的服务模式三键组合）。

只有经过「拆卸电池 30 秒彻底断电」这一次完整冷启动，State 8 的开机链（`HOOK 0x11CA5E4C4` → `WRAPPER 0x11E5AA900` → `LOADER 0x11E5AA400`）才会真正挂上，SD 卡根目录的 `S9AUTO.BIN` / `S9PRMR.DAT` 才会被读取，补丁才生效。

> 判据：服务模式下 `hookcheck` 仍显示 `patch-absent` 属正常（钩子由 Flash 补丁在正常开机时才写进 RAM）；判断 Flash 是否到位用 `python -X utf8 build/_install.py --probe-state --port COM3`（三块整块 FNV = `96B33CE6 / 2ACB7521 / AC4B8B05`）。

## 回滚方案

- **瞬时停用功能（推荐第一步）**：关机 → 拔出 SD 卡（或删去卡根目录 `S9AUTO.BIN` / `S9PRMR.DAT`）→ **拆下电池静置 30 秒彻底断电** → 装回电池正常开机。所有内存补丁自动消失，相机完全回到原厂行为。
- **彻底还原 Flash 到原厂 State 0**：使用 [S9_一键刷入工具.bat](file:///D:/DSH/work/lumix%20s9%20sd%20mod/S9_%E4%B8%80%E9%94%AE%E5%88%B7%E5%85%A5%E5%B7%A5%E5%85%B7.bat) 选 `[6]`，或在 `01_state8_base/` 下运行 `python -X utf8 build/_install.py --chain uninstall --from-state 8 --verify --port COM3`，随后执行 `tools/exit_service.py --port COM3`。

## 安全红线

- 严禁写入 EEPROM 禁区 `0x10F810000..0x10F9163FF`（全部 17 个补丁站点已自动校验隔离）。
- 严禁覆写原厂 wrapper 控制块 `0x11E5AAA00` 及服务模式非零区 `0x11E5B4000..0x11E5B6000`。
- 写入前先校验 `DC-S9 / FW 0210` 与全站点预检；任何不符零字节写入并安全退出。
