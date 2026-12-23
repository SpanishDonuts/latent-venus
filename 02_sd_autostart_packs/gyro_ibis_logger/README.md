# gyro_ibis_logger · 陀螺仪 + IBIS 记录 SD 自启包 / Gyro + IBIS logger autostart pack（DC-S9 FW 0210）

> **当前文件是 1.7 版，2026-12-23 已上机：`MODE=6K65`、29.97p、一条 17 秒片段，视频旁只有一个完整的 `JSONL`；其他模式只用此前版本上过机。**能写 `JSONL` 的片段现在只写这一个文件，不再写 `GCSV` 和 `IBS`；写不出 `JSONL` 的片段仍保留原始文件。记录器本体只改动一条指令，其余与 1.6 版相同。
>
> **1.6 版，2026-12-23 已上机：`MODE=6K65` 在 29.97p 录制一条 13.5 秒片段，视频与 `JSONL` 均完整；23.98p 未试。**它新增 `MODE=6K65`：6K 全高 6:5（4768×3968）视频模式加记录，见[说明](#6k65说明)。以下其他模式的结果来自 1.5 和 1.3 版。
>
> **1.5 版：`MODE=6KOG`（6K 全开门 29.97p 和 23.98p，按帧率自动选择）已于 2026-12-23 上机**：两种帧率各一条片段，都由相机写出完整的 `JSONL`，机主在 Gyroflow 中目测同步。`MODE=4KOG60`（4K 全开门 59.94p + 记录）尚未上机。记录器本体的字节和地址从 1.3 版到 1.6 版不变。
>
> **1.3 版已于 2026-12-22 在同一台 DC-S9（FW 0210）上从 SD 卡运行成功**：内存检查通过，`MODE=6K30` 录制的一条 31 秒 6K 全开门片段数据完整并同步。**本包尚未测试**：开启记录时 1 分钟以上的片段，以及 `4K24`、`GCSV`、`AUTO` 和 `4KOG60` 模式。见[真机记录](#真机记录)。
>
> **The files here are version 1.7, run on a camera on 2026-12-23 with `MODE=6K65` at 29.97p: one 17-second clip with a single, complete `JSONL` next to it. The other modes ran on a camera only with earlier versions.** A clip that gets a `JSONL` now gets only that file, no `GCSV` and `IBS`; a clip that cannot get one keeps its raw files. One instruction of the logger itself changed, the rest is as in 1.6.
>
> **Version 1.6: `MODE=6K65` ran on a camera on 2026-12-23**: one 13.5-second clip at 29.97p, with the video and `JSONL` complete. 23.98p has not been tried with it. It adds `MODE=6K65`: the 6K full-height 6:5 (4768×3968) video mode plus logging, see [its section](#6k65-6k-full-height-65). The results below for other modes are from versions 1.5 and 1.3.
>
> **Version 1.5: `MODE=6KOG` (6K open gate at 29.97p and 23.98p, chosen by frame rate) ran on a camera on 2026-12-23**: one clip at each rate, both with a complete `JSONL` written by the camera, and in sync by eye in Gyroflow. `MODE=4KOG60` (4K open gate 59.94p plus logging) has not run on a camera. The logger's own bytes and addresses did not change from version 1.3 to 1.6.
>
> **Version 1.3 ran successfully from the SD card on the same DC-S9 (FW 0210) on 2026-12-22**: the memory check passed, and a 31-second 6K open gate clip recorded with `MODE=6K30` has complete data and is in sync. **Not tested with this pack yet:** logging clips of a minute or more, and the `4K24`, `GCSV`, `AUTO` and `4KOG60` modes. See [Camera results](#camera-results).

[中文](#中文) · [English](#english)

## 中文

开机时从 SD 卡把陀螺仪 + IBIS 记录器装入内存，不再需要串口。已知视频模式下，每条视频旁边只生成一个 `JSONL`；`GCSV` / `IBS` / `TXT` 只在写不出 `JSONL` 时出现：

| 文件 | 内容 | 用途 |
| --- | --- | --- |
| `P103xxxx.JSONL` | 500 Hz 陀螺仪 + IBIS + 镜头，按已知视频模式计算 | 在 Gyroflow 中加载 |
| `P103xxxx.GCSV` | 500 Hz 陀螺仪，仅在没有 `JSONL` 时，或 `MODE=GCSV` | IBIS 关闭时使用 |
| `P103xxxx.IBS` | 250 Hz IBIS 原始数据，仅在没有 `JSONL` 时 | 离线处理 |
| `P103xxxx.TXT` | 只在没有写 `JSONL` 时出现的一句说明 | — |
| `S9GYRO.TXT`（根目录） | 状态：是否安装、写了几条、内存检查结果 | 出问题时先看它 |
| `S9GYRO.BIN`（根目录，786,432 B） | 仅 `MODE=CHECK`：记录器所用内存区的一次完整副本 | 判断该内存是否空闲 |

不写 Flash，不写 EEPROM；需要相机已安装 [State 8 底座](../../01_state8_base/README.md)。

### 卡上文件（`sd_root/`）

- `S9AUTO.BIN`：装载器（代码体上限 1409 B，其余空间用作读文件的缓冲）。
- `S9GYRO.DAT`：监督程序、记录器字节（只改动一条指令）、各模式数据页，带校验。
- `S9GYRO.CFG`：文本配置，第一行为 `MODE=`。

大小与 SHA-256 见 [build_manifest.json](build_manifest.json)。

| `MODE=` | 作用 |
| --- | --- |
| `CHECK`（默认） | 只检查内存，不记录。**第一次上机必须用它** |
| `GCSV` | 只记录陀螺仪，任何视频模式，拍摄时关闭 IBIS，最长约 240 秒 |
| `6KOG` | **已上机。** 6K 3:2 全开门（5952×3968），29.97p 和 23.98p 都写 `JSONL`，按实测帧率自动选择，换帧率不用改卡。**只能用于 6K 全开门：**同帧率的 4K 片段会得到错误的数据 |
| `6K30` | 6K 3:2 全开门 29.97p（5952×3968） |
| `4K24` | 4K UHD 23.98p（3840×2160） |
| `6K65` | **29.97p 已上机。**开机装入 6K 全高 6:5（4768×3968）视频模式并记录，29.97p 和 23.98p 都写 `JSONL`。见[说明](#6k65说明) |
| `4KOG60` | **未上机。** 加入 4K 全开门 59.94p 视频模式并记录。先读[下面一节](#4kog604k-全开门-5994p) |
| `AUTO` | 按实测帧率在 `6K30` 和 `4K24` 之间选择：23.98p 一律当作 4K UHD。帧率分不出画幅：只有在 29.97p 和 23.98p 下不用其他画幅时才可用 |

`6KOG` / `6K30` / `4K24` / `AUTO` 的内存共可存约 144 秒（所有还没写完的片段合计）。实测帧率与所选模式不符时只写 `GCSV` + `IBS`，不猜。

`6KOG` 在 23.98p 下使用 25 ms 读出时间，这是**从 29.97p 沿用的，没有在 23.98p 下测量**。用这些数值在电脑上为一条 10 秒片段（1.3 版记录，IBIS 开启）生成的 `JSONL`，以及 1.5 版由相机直接写出的一条 12.5 秒片段的 `JSONL`，机主在 Gyroflow 中目测都同步。24.00p、25p 和 30.00p 没有试过，不支持；它们和 23.98p / 29.97p 只差 0.1% 时（24.00p、30.00p），约 6 秒以内的片段分辨不出来，仍会写 `JSONL`。

### 上机步骤

**第一步：内存检查（唯一必须先做的检查）**

1. 若串口版记录器仍在运行，它会随拆电池消失；不要同时使用。
2. 清空卡根目录的旧 `S9AUTO.BIN` 等第三方文件和旧的 `S9GYRO.TXT`、`S9GYRO.BIN`，复制 `sd_root/` 的 3 个文件（升级时 3 个都要换）。
3. 关机，**拆电池 30 秒**，装回，正常开机。
4. 正常使用约 5 分钟：录几条（含一条 1 分钟以上）、回放、进菜单、拍几张照片。停止录像后等 20 秒再关机。
5. 读卡上的 `S9GYRO.TXT`。通过的标准：
   - `RESULT: PASS`（至少 20 次内存检查、没有变化、没有像数据的内容、视频模块就绪、至少录过一条）
   - `recordings seen` 等于录制条数
   - `S9GYRO.BIN parts written 32 of 32`
6. 把 `S9GYRO.TXT` 和 `S9GYRO.BIN` 都发回，进入第二步前用 `python src/analyze_dump.py <S9GYRO.BIN>` 核对。

`RESULT: STOP`：**不要进入第二步**，把两个文件发回。`RESULT: not finished`：使用时间不够、没有录像或视频模块未就绪，重做第一步。没有生成 `S9GYRO.TXT`：同样停下。

**第二步：记录**

1. 把第一行改为 `MODE=6KOG`、`MODE=6K30`、`MODE=4K24` 或 `MODE=AUTO`，删除旧 `S9GYRO.TXT`，再次拆电池 30 秒冷启。
2. 开机后等约 15 秒再录。先录一条 10 秒的。
3. **停止录像后等文件写完再关机**：短片约 10 秒，长片更久。没写完就关机，该片段的数据丢失（视频不受影响）。
4. 检查 `S9GYRO.TXT`：`state: logger ready`、`clips written 1`、`start measured 1`、`JSONL written 1`。
5. 在 Gyroflow 中加载视频和 `.JSONL`，确认同步。再试一条 60 秒的、连续两条短的，以及另一种模式。

<a id="6k65说明"></a>

### 6K65：6K 全高 6:5

菜单选原厂 **MOV · 6K（5952×3968）29.97p 或 23.98p · HEVC 4:2:0 10-bit**，文件为 4768×3968。画面高度不变，左右各少约 10%；实时取景仍为 3:2。该视频模式单独经串口装入时两种帧率都已正常录制；从卡上开机装入并与记录器同时运行，已在 29.97p 上机一次。

- 开机先核对 20 个固件字的原厂值，**有一个不符就一个都不写**，此时相机仍录原厂 6K，`JSONL` 也按原厂 6K 写。只写内存。
- 与 `6KOG` 用同样的传感器读出和全高，因此起始延迟和读出时间沿用其数值；只有画幅宽度和裁切不同。
- 装入后不要再录其他 4K 片段并使用其 `JSONL`：按帧率识别，画幅会错。
- 关闭电子防抖。换用其他 `MODE=` 前取出电池 30 秒。

步骤：第一行改为 `MODE=6K65`，删除旧的 `S9GYRO.TXT`，取出电池 30 秒，开机等 15 秒；把画质切到别的再切回；确认实时取景在动，录 10 秒；等约 10 秒再关机。`S9GYRO.TXT` 应显示 `applied, 20 of 20 firmware words in place now` 和 `JSONL written 1`。若死机：取出电池，换卡。

### 4KOG60：4K 全开门 59.94p

相机菜单里选原厂的 **MOV · 4K (3840×2160) 59.94p · H.264 4:2:2 10-bit · 200M**，得到的画面是 3:2 全幅压进 16:9。后期还原比例：`ffmpeg -i IN.MOV -c copy -aspect 3:2 OUT.mov`。视频模式来自 `lumix-s9-mod` 的 `X422_4K_5994p`（作者 @Roadless），在真机上用串口装入、录过一条 9 秒片段。**开机从 SD 卡装入、以及与记录器同时运行，都没有上机试过。**

- 开机时先核对 31 个固件字的原厂值，**只要有一个不同就一个也不写**，`S9GYRO.TXT` 会写明 `NOT applied` 以及第一个不同的地址和内容。只改内存。
- **只写 `GCSV` + `IBS`，不写 `JSONL`。** 这个模式的起始延迟和读出时间还没有测量。所以目前只有关闭 IBIS 的片段能用 `GCSV`，而且起点可能差几毫秒；开启 IBIS 的片段暂时不能在 Gyroflow 中正确使用。
- **这个模式下不要录其他 4K 档。** 改动的传感器表和裁切表由其他 4K 档共用：
  - 4K 48p / 50p 也会变成同样的全幅压缩画面；
  - 4K 24/25/30p 用同一裁切改动录制时，`lumix-s9-mod` 的一次真机实验中**相机直接重启**（docs/26 第 2 轮）；
  - 600M / 800M All-Intra 的 4K 48–60p 档会被改成 200M；
  - 6K 3:2 全开门不使用这些表项。
- 其他 `MODE=` 完全不写这些固件字。

步骤：

1. 先用 1.5 版的 `MODE=6KOG` 或 `MODE=6K30` 录一条 10 秒片段，确认记录仍正常（装载器和监督程序有改动）。不需要重做 5 分钟的 `CHECK`：记录器地址没变，新增代码所在的内存已在 1.3 的检查范围内。
2. **保持该模式，在相机菜单中选好上面那个 4K 59.94p 档**，关机。这样改动生效时相机不会停在 4K 24/25/30p 档。
3. 第一行改为 `MODE=4KOG60`，删除旧 `S9GYRO.TXT`，拆电池 30 秒，开机，等 15 秒。
4. 把画质切到 6K 再切回 4K 59.94p 一次，看取景正常后录 5 秒并停止。取景冻结或无法停止：拆电池，换卡，不要再试。
5. `S9GYRO.TXT` 应有 `applied, 31 of 31 firmware words in place now` 和 `frame rate x1000 59940`（±几）、`start measured 1`。
6. 用完后拆电池 30 秒，换卡或改回其他 `MODE=`。

**测量用的片段**（第 5 步通过后再录）。镜头固定在 18 mm，手动对焦，**IBIS 和电子防抖都关闭**，快门 1/250 或更快，光线充足，拍远处细节多、没有移动物体的场景。每条之间等文件写完：

| 片段 | 内容 |
| --- | --- |
| A | 30 秒，连续上下俯仰，幅度约 15–20°，约每秒一个来回 |
| B | 30 秒，连续左右摇摄，幅度和速度相同 |
| C | 重复 A 一次 |
| D | 20 秒，**打开 IBIS**，正常手持拍摄（以后核对 `JSONL` 用） |

每条要保留 `.MOV`、`.GCSV`、`.IBS`、`.TXT`，再加上 `S9GYRO.TXT`。在 `lumix-s9-mod` 中对 A、B、C 运行 `python experimental_gyro_untested/analysis/mode_timing.py P103xxxx 60000/1001`（`S9_CLIPS` 指向片段文件夹）。它给出起始偏移和读出时间。因为画面被纵向压缩，`y` 行的 `width seen` 要乘以 27/32。

### 日常使用

- 三个文件要一直留在卡上；格式化会删除它们，需重新复制。`sd_root/` 里的配置是 `MODE=CHECK`（不记录），复制后要改第一行。
- 换文件或改模式后，拆电池 30 秒再开机。
- 开机约 15 秒后再录；录完等文件写完再关机。

### 真机记录

2026-12-22 至 23 日，同一台 DC-S9（FW 0210）：

| 次 | 版本 | 结果 |
| --- | --- | --- |
| 1 | 1.0，`CHECK` | `ERROR 4`：申请的内存超过固件内存池，未安装 |
| 2 | 1.1，`CHECK` | `ERROR 5`：多读了一次文件末尾，未安装 |
| 3 | 1.2，`CHECK` | 装载并运行；“空白”标准过严，96 块全部被误判 |
| 4 | 1.3，`CHECK` | `RESULT: PASS`：约 300 秒，30 次检查，0 处变化，3 条录像全部识别；`S9GYRO.BIN` 中没有像数据的内容 |
| 5 | 1.3，`6K30` | 5952×3968、29.97p、31.03 秒：`GCSV`（`t0=FRAME0`）连续无缺口，`JSONL` 每帧都有陀螺仪和 IBIS，丢失 0；Gyroflow 中同步 |
| 7 | 1.3，`6K30` | 5952×3968、**23.98p**、10.01 秒，IBIS 开启：按设计只写 `GCSV` + `IBS`，丢失 0。在电脑上生成的 `JSONL` 在 Gyroflow 中同步（目测，一条片段） |
| 8 | 1.5，`6KOG` | 先后录制 5952×3968 **23.98p** 12.51 秒和 **29.97p** 13.51 秒，中途未重启、未改卡：两条的 `GCSV`（`t0=FRAME0`）都连续无缺口，`JSONL` 每帧都有陀螺仪和 IBIS，丢失 0；Gyroflow 中目测同步 |
| 9 | 1.6，`6K65` | 4768×3968，29.97p，13.51 秒，IBIS 开启：405 帧解码无误，拼接处正常；`GCSV`（`t0=FRAME0`）无缺口，`JSONL` 每帧都有陀螺仪和 IBIS，画幅与裁切正确。机主反馈可用；Gyroflow 同步未单独记录 |
| 10 | 1.7，`6K65` | 4768×3968，29.97p，17.02 秒，IBIS 开启：视频旁只有 `JSONL`，覆盖全部 510 个视频帧，陀螺仪无缺口，每帧 8 个 IBIS 值，丢失 0。机主反馈可用；Gyroflow 同步未单独记录 |

第 6 次单独测试 4K 59.94p 视频模式，录制正常，但没有使用本包。第 5 次的数据比视频多约 0.4 秒（11 帧），原因未查，同步不受影响。

### 待办：尚未映射的视频模式

完整的 `JSONL` 支持需要视频模式的启动延迟、读出时间和传感器裁切。目前只测量了 6K 全开门 29.97p 和 4K UHD 23.98p。**未打勾的为计划，尚未开始：**

- [x] 6K 全开门 23.98p：`6KOG`（1.5 版，已上机；读出时间沿用 29.97p，尚未测量）
- [ ] 6K 全开门 23.98p 的读出时间：目前沿用 29.97p 的 25 ms，需用 `MODE=GCSV`、关闭 IBIS、快门 1/250 或更快的俯仰和摇摄片段测量
- [ ] 6K 全开门 24p、25p
- [ ] 4K UHD 的其他帧率、C4K、3.3K 4:3、全高清
- [ ] 4K 全开门 59.94p：`4KOG60` 可以录制，但时序尚未测量
- [ ] 3K 全开门及其他自定义模式。本包不包含这些模式，而且它们的 HEVC 表与记录器的引导代码同在 `0x11E5B6000` 一页，须先移动其中之一

在此之前，原厂模式请使用 `MODE=GCSV` 并关闭 IBIS。完整列表和每个模式的步骤见记录器的 README：https://github.com/wlxz-v/lumix-s9-mod/pull/9

### 恢复

拆电池 30 秒，在电脑上删除卡里的 `S9AUTO.BIN`（或换一张卡），再开机。本包只存在于内存和 SD 卡中。相机无法启动时步骤相同。

`S9GYRO 1.5: NOT INSTALLED, ERROR n, DETAIL …, SECTOR …, CONFIG …`：2 固件字不符（其他固件，或 OSD 已生效）；3 钩子位置已被改动；5 / 6 / 7 `S9GYRO.DAT` 缺失或读取失败 / 格式错误（含 1.0 版旧文件）/ 校验失败；8 钩子回读失败。请把整行原样发回：`DETAIL` 是最后一次检查读到的值；`SECTOR` 首位是第几遍（1 检查，2 复制），第二位是调用（1 打开，2 读取），其余是块号；`CONFIG` 是读取 `S9GYRO.CFG` 的结果。除 8 以外，这些情况都没有改动任何固件内存。

### 不能与其他包同时使用

不能与 [prores_alli](../prores_alli/README.md)、[sd_playback_fix](../sd_playback_fix/README.md) 或 [OSD 固件包](../../03_osd_firmware_pack/README.md) 同卡使用：

- 四者都占用唯一的文件名 `S9AUTO.BIN`。
- OSD 把表写到 `0x11E5B6000` 和 `0x11E5B7000`，与记录器的代码和状态区重叠。

合并需要：一个共用的 `S9AUTO.BIN` 依次装载多个 `.DAT`。`prores_alli` 与 `sd_playback_fix` 使用的地址与本包没有发现冲突，主要是装载器的工作；与 OSD 合并还要把它的表或记录器移走，并重新上机验证。

## English

Installs the gyro + IBIS logger into RAM from the SD card at power-on, so no serial console is needed. In a known video mode it writes one file next to each clip, the `JSONL`; `GCSV`, `IBS` and `TXT` appear only when no `JSONL` can be made:

| File | Content | Use |
| --- | --- | --- |
| `P103xxxx.JSONL` | 500 Hz gyro + IBIS + lens, computed for a known video mode | Load in Gyroflow |
| `P103xxxx.GCSV` | 500 Hz gyro, only without a `JSONL` or with `MODE=GCSV` | Clips shot with IBIS off |
| `P103xxxx.IBS` | 250 Hz raw IBIS log, only without a `JSONL` | Offline processing |
| `P103xxxx.TXT` | A short note, only when no `JSONL` was written | — |
| `S9GYRO.TXT` (card root) | Status: installed or not, clips written, memory check | Read this first if something is wrong |
| `S9GYRO.BIN` (card root, 786,432 B) | `MODE=CHECK` only: one full copy of the memory the logger uses | Judging whether that memory is free |

It writes no flash and no EEPROM. The camera needs the [State 8 base](../../01_state8_base/README.md).

### Card files (`sd_root/`)

- `S9AUTO.BIN`: the loader (body limit 1409 B; the rest of its memory block is the file buffer).
- `S9GYRO.DAT`: supervisor, the logger bytes (one instruction changed) and the per-mode pages, with a checksum.
- `S9GYRO.CFG`: text configuration, first line `MODE=`.

Sizes and SHA-256 are in [build_manifest.json](build_manifest.json).

| `MODE=` | Effect |
| --- | --- |
| `CHECK` (default) | Memory check only, logs nothing. **Must be the first camera test** |
| `GCSV` | Gyro only, any video mode, shoot with IBIS off, up to about 240 s |
| `6KOG` | **Camera-tested.** 6K 3:2 open gate (5952×3968) at 29.97p and 23.98p: writes a `JSONL` for both, chosen by measured frame rate, so the card need not be edited to switch. **For 6K open gate only:** 4K clips at the same rates would get wrong values |
| `6K30` | 6K 3:2 open gate 29.97p (5952×3968) |
| `4K24` | 4K UHD 23.98p (3840×2160) |
| `6K65` | **Camera-tested at 29.97p.** Adds the 6K full-height 6:5 (4768×3968) video mode and logs it, with a `JSONL` at 29.97p and 23.98p. Read [its section](#6k65-6k-full-height-65) first |
| `4KOG60` | **Not camera-tested.** Adds the 4K open gate 59.94p video mode and logs it. Read [its section](#4kog60-4k-open-gate-5994p) first |
| `AUTO` | Picks `6K30` or `4K24` by measured frame rate: 23.98p always counts as 4K UHD. Frame rate does not reveal the frame size, so use it only if you shoot no other size at 29.97p and 23.98p |

With `6KOG`, `6K30`, `4K24` and `AUTO`, memory holds about 144 s in total for all clips not yet written. If the measured frame rate does not fit the mode, only `GCSV` + `IBS` are written; nothing is guessed.

At 23.98p, `6KOG` uses a readout time of 25 ms, which is **carried over from 29.97p, not measured at 23.98p**. A `JSONL` built with these values on a PC, for one 10-second clip logged by version 1.3 with IBIS on, looked in sync to the owner in Gyroflow, and so did the `JSONL` that version 1.5 wrote in the camera for a 12.5-second clip. 24.00p, 25p and 30.00p have not been tried and are not supported. 24.00p and 30.00p differ from 23.98p and 29.97p by only 0.1 %, so a clip shorter than about 6 seconds cannot be told apart and still gets a `JSONL`.

### Camera test

**Step 1: memory check (the one check that has to come first)**

1. If the serial version of the logger is still armed, removing the battery clears it. Do not use both.
2. Remove old third-party files such as `S9AUTO.BIN`, and any old `S9GYRO.TXT` and `S9GYRO.BIN`, from the card root. Copy the 3 files from `sd_root/` (when updating, replace all three).
3. Switch off, **take the battery out for 30 seconds**, put it back, start normally.
4. Use the camera for about 5 minutes: a few clips (one over a minute), playback, menus, a few photos. After the last recording wait 20 seconds, then switch off.
5. Read `S9GYRO.TXT`. It passes if it says:
   - `RESULT: PASS` (at least 20 memory checks, no change, nothing that looks like data, video module ready, at least one recording)
   - `recordings seen` equal to the number of recordings
   - `S9GYRO.BIN parts written 32 of 32`
6. Send back both `S9GYRO.TXT` and `S9GYRO.BIN`. Before step 2, check the copy with `python src/analyze_dump.py <S9GYRO.BIN>`.

`RESULT: STOP`: **do not go on to step 2**; send both files back. `RESULT: not finished`: too little use, no recording, or the video module was not ready; repeat step 1. Stop as well if no `S9GYRO.TXT` appears.

**Step 2: logging**

1. Change the first line to `MODE=6KOG`, `MODE=6K30`, `MODE=4K24` or `MODE=AUTO`, delete the old `S9GYRO.TXT`, and do another cold start (battery out for 30 seconds).
2. Wait about 15 seconds after power-on. Record 10 seconds first.
3. **After recording, wait for the files before switching off**: about 10 seconds for a short clip, longer for a long one. Data not yet written is lost; the video is not affected.
4. `S9GYRO.TXT` should say `state: logger ready`, `clips written 1`, `start measured 1`, `JSONL written 1`.
5. Load the video and its `.JSONL` in Gyroflow and check the sync. Then try a 60-second clip, two short clips in a row, and the other mode.

### 6K65: 6K full height 6:5

In the camera menu choose the stock **MOV · 6K (5952×3968) 29.97p or 23.98p · HEVC 4:2:0 10-bit**. The file is 4768×3968: full height, about 10 % less on each side. Live view stays 3:2. Loaded over serial without the logger, this video mode recorded cleanly at both rates. Installed from the card at power-on, together with the logger, it has recorded one clip at 29.97p.

- At power-on the stock value of all 20 firmware words is checked. **If a single one differs, none is written**; the camera then records stock 6K, and the `JSONL` describes stock 6K. RAM only.
- The sensor readout and height are those of `6KOG`, so its start delay and readout time are carried over. Only the frame width and crop differ.
- Do not use the `JSONL` of 4K clips recorded in this mode: the mode goes by frame rate, so their frame size would be wrong.
- Switch electronic stabilization off. Take the battery out for 30 seconds before using another `MODE=`.
- The HEVC tile table moved from `0x11E5B6000` (this pack's bootstrap) to `0x11E675FC0`, the end of the logger's own memory.

Steps:

1. Change the first line to `MODE=6K65`, delete the old `S9GYRO.TXT`, take the battery out for 30 seconds, start, and wait 15 seconds.
2. Switch to another quality and back once. If live view moves, record 10 seconds. If it freezes: battery out, other card.
3. Wait about 10 seconds after recording before switching off.
4. `S9GYRO.TXT` should say `applied, 20 of 20 firmware words in place now`, `start measured 1` and `JSONL written 1`.

### 4KOG60: 4K open gate 59.94p

In the camera menu choose the stock **MOV · 4K (3840×2160) 59.94p · H.264 4:2:2 10-bit · 200M**. The clip then holds the full 3:2 sensor squeezed into 16:9. To restore the proportions: `ffmpeg -i IN.MOV -c copy -aspect 3:2 OUT.mov`. The video mode is `X422_4K_5994p` from `lumix-s9-mod` (author @Roadless), which recorded one 9-second clip on a real camera after being loaded over serial. **Installing it at power-on from the card, and running it together with the logger, has not been tried on a camera.**

- At power-on the stock value of all 31 firmware words is checked first. **If a single one differs, none is written**, and `S9GYRO.TXT` says `NOT applied` with the first differing address and its contents. RAM only.
- **Only `GCSV` + `IBS` are written, no `JSONL`.** The start delay and readout time of this mode have not been measured. For now only clips shot with IBIS off are usable, through the `GCSV`, and its start may be some milliseconds off. Clips shot with IBIS on cannot be used properly in Gyroflow yet.
- **Do not record other 4K modes while this one is active.** They share the changed sensor and crop tables:
  - 4K 48p / 50p get the same squeezed full-sensor picture;
  - 4K 24/25/30p with the same crop change **made the camera restart on record** in one experiment in `lumix-s9-mod` (docs/26, round 2);
  - the 600M / 800M All-Intra 4K 48–60p entries are reduced to 200M;
  - 6K 3:2 open gate does not use these table entries.
- The other `MODE=` settings never write these firmware words.

Steps:

1. First record a 10-second clip with version 1.5 and `MODE=6KOG` or `MODE=6K30`, to confirm that logging still works (the loader and supervisor have changed). The 5-minute `CHECK` need not be repeated: the logger's addresses are the same, and the new code lies in memory that 1.3 already checked.
2. **Still in that mode, select the 4K 59.94p entry above in the camera menu**, then switch off. This way the camera does not start in a 4K 24/25/30p mode once the change is active.
3. Change the first line to `MODE=4KOG60`, delete the old `S9GYRO.TXT`, take the battery out for 30 seconds, start, and wait 15 seconds.
4. Switch the quality to 6K and back to 4K 59.94p once. If the live view looks normal, record 5 seconds and stop. If the live view freezes or the recording cannot be stopped: battery out, other card, and do not try again.
5. `S9GYRO.TXT` should say `applied, 31 of 31 firmware words in place now`, `frame rate x1000 59940` (give or take a few) and `start measured 1`.
6. When finished, take the battery out for 30 seconds and use another card or another `MODE=`.

**Clips for the measurement** (only after step 5 has passed). Lens fixed at 18 mm, manual focus, **IBIS and electronic stabilization both off**, shutter 1/250 or faster, good light, a distant scene with much detail and nothing moving. Let the files finish writing after each clip:

| Clip | Content |
| --- | --- |
| A | 30 s, continuous tilting up and down, about 15–20°, about one cycle per second |
| B | 30 s, continuous panning left and right, same size and speed |
| C | A once more |
| D | 20 s with **IBIS on**, normal handheld shooting (to check the `JSONL` later) |

Keep the `.MOV`, `.GCSV`, `.IBS` and `.TXT` of each, plus `S9GYRO.TXT`. In `lumix-s9-mod`, run `python experimental_gyro_untested/analysis/mode_timing.py P103xxxx 60000/1001` on A, B and C (`S9_CLIPS` points to the folder with the clips). It gives the start offset and the readout time. Because the picture is squeezed vertically, multiply `width seen` in the `y` line by 27/32.

### Everyday use

- Keep the three files on the card. Formatting removes them, so copy them again afterwards. The configuration in `sd_root/` is `MODE=CHECK` (no logging); change its first line after copying.
- After replacing files or changing the mode, take the battery out for 30 seconds before switching on.
- Wait about 15 seconds after power-on before recording, and let the files finish writing before switching off.

### Camera results

2026-12-22 and 23, all on the same DC-S9 (FW 0210):

| Run | Version | Result |
| --- | --- | --- |
| 1 | 1.0, `CHECK` | `ERROR 4`: asked for more memory than the firmware's pool holds; not installed |
| 2 | 1.1, `CHECK` | `ERROR 5`: one read past the end of the file; not installed |
| 3 | 1.2, `CHECK` | Loaded and ran; its test for blank memory was too strict and flagged all 96 blocks |
| 4 | 1.3, `CHECK` | `RESULT: PASS`: about 300 s, 30 checks, 0 changes, all 3 recordings seen; nothing that looks like data in `S9GYRO.BIN` |
| 5 | 1.3, `6K30` | 5952×3968, 29.97p, 31.03 s: `GCSV` (`t0=FRAME0`) without gaps, `JSONL` with gyro and IBIS for every frame, 0 lost; in sync in Gyroflow |
| 7 | 1.3, `6K30` | 5952×3968, **23.98p**, 10.01 s, IBIS on: only `GCSV` + `IBS`, as designed, 0 lost. A `JSONL` built on a PC is in sync in Gyroflow (by eye, one clip) |
| 8 | 1.5, `6KOG` | 5952×3968 at **23.98p**, 12.51 s, then **29.97p**, 13.51 s, without a restart or a card change: both have a `GCSV` (`t0=FRAME0`) without gaps and a `JSONL` with gyro and IBIS for every frame, 0 lost; in sync in Gyroflow by eye |
| 9 | 1.6, `6K65` | 4768×3968, 29.97p, 13.51 s, IBIS on: all 405 frames decode, tile boundary clean; `GCSV` (`t0=FRAME0`) without gaps, `JSONL` with gyro and IBIS for every frame and the right frame size and crop. The owner reports it working; sync in Gyroflow was not recorded separately |
| 10 | 1.7, `6K65` | 4768×3968, 29.97p, 17.02 s, IBIS on: only a `JSONL` next to the video, covering all 510 video frames, gyro without gaps, 8 IBIS values per frame, 0 lost. The owner reports it working; sync in Gyroflow was not recorded separately |

Run 6 tested the 4K 59.94p video mode alone; it recorded normally, but without this pack. In run 5 the data continues about 0.4 s (11 frames) past the end of the video. The reason was not investigated; sync is not affected.

### To do: video modes not mapped yet

Full `JSONL` support needs the start delay, readout time and sensor crop of a video mode. These are measured only for 6K open gate 29.97p and 4K UHD 23.98p. **Unticked items are planned, not started:**

- [x] 6K open gate 23.98p: `6KOG` (version 1.5, camera-tested; readout time carried over from 29.97p, not measured)
- [ ] Readout time of 6K open gate 23.98p: the 25 ms are carried over from 29.97p. Measuring it needs tilt and pan clips with `MODE=GCSV` and IBIS off at 1/250 or faster
- [ ] 6K open gate 24p, 25p
- [ ] 4K UHD at the other frame rates, C4K, 3.3K 4:3, Full HD
- [ ] 4K open gate 59.94p: `4KOG60` records it, but its timing is not measured
- [ ] 3K open gate and the other custom modes. This pack does not include them, and their HEVC tables share the page at `0x11E5B6000` with the logger's bootstrap, so one of the two has to move first

Until then, for a stock mode, use `MODE=GCSV` with IBIS off. The full list and the steps for each mode are in the logger's README: https://github.com/wlxz-v/lumix-s9-mod/pull/9

### Recovery

Take the battery out for 30 seconds, delete `S9AUTO.BIN` from the card on a computer (or use another card), and start again. The pack exists only in RAM and on the card. Do the same if the camera does not start.

`S9GYRO 1.5: NOT INSTALLED, ERROR n, DETAIL …, SECTOR …, CONFIG …`: 2 firmware words differ (other firmware, or the OSD is active); 3 a hook site was already changed; 5 / 6 / 7 `S9GYRO.DAT` missing or unreadable / malformed (also a 1.0 file) / checksum wrong; 8 hook readback failed. Send the whole line back unchanged. `DETAIL` is the last value a check looked at. In `SECTOR`, the first digit is the pass (1 check, 2 copy), the second the call (1 open, 2 read), the rest the block number. `CONFIG` is the result of reading `S9GYRO.CFG`. In every case except 8, no firmware memory was changed.

### Not combinable with the other packs

It cannot share a card with [prores_alli](../prores_alli/README.md), [sd_playback_fix](../sd_playback_fix/README.md) or the [OSD pack](../../03_osd_firmware_pack/README.md):

- All four use the only file name the loader reads, `S9AUTO.BIN`.
- The OSD writes tables to `0x11E5B6000` and `0x11E5B7000`, on top of the logger's code and state.

Combining needs one shared `S9AUTO.BIN` that loads several `.DAT` files in turn. No address conflict was found with `prores_alli` or `sd_playback_fix`, so that is mostly loader work. For the OSD, its tables or the logger must also move, followed by new camera tests.

## 技术说明 / Technical notes

```text
HOOK 0x11CA5E4C4 -> WRAPPER -> LOADER -> S9AUTO.BIN (phase 2)
  1. firmware words, hook sites (original, or this pack's own after a warm restart)
  2. S9GYRO.CFG, then S9GYRO.DAT pass 1: length, tag, FNV-1a32      any failure so far: nothing written, S9GYRO.TXT
  3. S9GYRO.DAT pass 2: copy -> dc civac / ic ivau, checksum again -> supervisor init -> scheduler hook
supervisor, about once a second, in front of the logger's scheduler
  4. P09 anchor + both other sites original for 5 passes, not recording -> frame hook, live hook
  5. measured frame rate -> JSONL page for the clip about to be written; S9GYRO.TXT when the logger is idle
```

**Why 1.0 failed.** The firmware's `ALLOC` (`0x11CA5EEE0`) serves a pool of only `0x4000` bytes, set up at `0x11CA5EEB0`. Version 1.0 asked for `0x5900`, which cannot fit even when the pool is empty; running the firmware's own allocator code offline gives the same 0. Since version 1.1 the loader reads the file 512 bytes at a time into the unused end of the `0x800` block State 8's loader has already allocated. It calls the open, read and close functions that `CARD_READ` (`0x11CB246A0`) is made of; the firmware's console prints files the same way.

**Why 1.1 failed.** In this firmware a read that starts exactly at the end of a file is an error: the FAT and exFAT readers return `0xA407`, which the read function (`0x11CB23BF0`) reports as `0x8000000B`. Version 1.1 read once more after the last block to find the end. Version 1.2 reads exactly the number of blocks the header announces. With this behaviour added, the offline camera model reproduces the 1.1 camera result word for word.

**Noise or data.** Unused RAM on this camera powers up as `0xFF` with single bits cleared: the worst 16 bytes read back in service mode had 6 of 128 cleared. So "is it `0xFF`" says nothing about use. Version 1.3 counts the cleared bits of every 64-bit word before it writes there. A word with 16 or more counts as data. If single bits are cleared independently, even 5 % of all bits gives about 0.01 such words in the whole area, while pointers, small numbers, text, zeros and samples exceed it in one word. One such word gives `STOP`. The rule can err towards `STOP`: noise above roughly 6 %, or RAM cells that power up as 0 in groups. It can miss data that is itself almost all `0xFF`. `S9GYRO.BIN` is there to settle such cases from the bytes. The pack's own state (`0x11E5B7600..0x11E5B8000`) and code (`0x11E5BF000..0x11E5C0000`) are in that range; both tests leave them out.

**The 4K 59.94p words.** The source list has 37 words, all stock values match the P06 image. Six are scratch words at `0x11E5B6000..0x11E5B60C8`, where this pack keeps its bootstrap. They are tile tables for HEVC, left over in the H.264 mode: the tool that made the list removes the HEVC tile records which would point to them, and none of the 31 firmware words and nothing in the P05, P06 and P09 images contains an address in that page. They are therefore not written, and nothing had to move. (`lumix-s9-mod` docs/26 describes them as a timing block; no reference supports that.) The other 31: six sensor table words (4K 48–60p from the APS-C readout `0x0E` to the full-width 2×2 binned readout `0x08`), eight crop table words (to 5952×3968), sixteen encoder bit-rate words (600M / 800M All-Intra entries only, the 200M entry is stock) and one instruction, the live view width in 4K (1920 to 1620). All are in P06, so it does not matter when P09 is ready. The address that must not be written with live view on (`0x11CC5FA70`) is not among them.

**59.94p and the logger.** Gyro (500 Hz) and IBIS (250 Hz) are independent of the frame rate, so memory still holds about 144 s, and the files of a full 144-second clip are about 1.7 MB (`GCSV`) and 0.3 MB (`IBS`). One frame is exactly 400,400 counter ticks. The offline model measures 59.940 and, with made-up timing values, the logger's own `JSONL` writer numbers the frames exactly as the reference does.

**1.7 against 1.6.** The writer made `GCSV`, `IBS` and `JSONL` in that order. The instruction at `0x11E5B6A54`, where it starts the `GCSV`, is now a branch to code behind the per-mode pages. If the measured frame rate has selected a `JSONL` page and the start of the clip is known, that code goes on at the `JSONL` step (`0x11E5B6C1C`); otherwise it goes back and the writer runs as before. The `JSONL` holds the gyro samples at the full logged resolution, up to the last complete video frame, and the IBIS position resampled to 8 values per frame.

**1.5 against 1.4.** The bootstrap, the logger, its control page and the per-mode pages of 1.4 are byte for byte the same. New: a page for 6K 23.98p, one more name in the loader's list, and the choice of that page. The code block behind the pages moved from `0x11E674000` to `0x11E674C00` to make room, still inside the memory that the 1.3 check covered.

| Address | Use |
| --- | --- |
| `0x11CAABE30`, `0x11C43D3F0`, `0x11EE2AEF0` | Hooks: scheduler, live, frame (P09) |
| `0x11E5B6000`, `0x11E5B6800` | Bootstrap and logger, bytes as in `c0e9943` except the branch at `0x11E5B6A54` |
| `0x11E5B7600..0x11E5B7F00` | State |
| `0x11E5B8000..0x11E5BF000` | Text buffer |
| `0x11E5BF000..0x11E5C0000` | Supervisor |
| `0x11E5C0000..0x11E671000` | Control pages and samples |
| `0x11E671000..0x11E674C00` | Per-mode pages |
| `0x11E674C00..0x11E675FC0` | Code only needed for logging, and the word lists of both video modes |
| `0x11E675FC0..0x11E676000` | `6K65` only: HEVC tile columns |

`0x11E5AAA00`, `0x11E5B4000..0x11E5B6000` and the EEPROM range `0x10F810000..0x10F9163FF` are never written by this pack.

### 构建与测试 / Build and test

```powershell
python -X utf8 "./src/build_pack.py"
python -X utf8 "./src/build_pack.py" --check
python -X utf8 "./tests/test_gyro_ibis_logger_pack.py"
```

Needs `keystone-engine`, `unicorn` and `capstone`. The tests run the real ARM64 bytes from the State 8 hook to the finished files and compare those with the logger's reference output. They cover a missing or damaged data file, changed hook sites, P09 late or never ready, the real size of the memory pool, read errors at any point, warm restart, bad configuration, card errors, wrong frame rates, and each of the 31 video words being different. [spec/upstream](spec/upstream) holds unchanged copies from `lumix-s9-mod` (MIT), pinned in [spec/upstream.json](spec/upstream.json); `--upstream <path>` compares them with that repository.

### UNCERTAIN（真机待测 / open until tested on a camera）

真机已证明（一台相机）：正常开机装载、三个钩子、分块读文件、写 `S9GYRO.BIN` 和状态文件，以及一条 6K 片段的完整记录。仍未确定：

1. **正常开机下的内存。** `0x11E5B8000..0x11E676000` 在约 300 秒的使用中没有变化，开机内容只有上电噪声。只读取该区域的代码，或只在未出现的情况下才写入的代码，仍无法排除。
2. **较长的片段、其他模式。** `4K24`、`GCSV`、`AUTO` 以及约 144 秒的容量上限只做过离线测试。`6KOG` 只有每种帧率一条短片段。
3. **`4KOG60` 完全没有上机。** 开机这一刻写入传感器表是否被接受、此时实时取景是否已启动、59.94p 下画面帧钩子是否每帧触发一次、第一帧信号与曝光的关系，都要靠上机确认。
4. **用电源开关热重启。** 测试中已处理；相机实际保留哪些内存未知，请冷启动。
5. **离线模型。** 固件调用是替身，Unicorn 不模拟缓存、其他 CPU 核和时序。

Shown on one camera: loading in a normal boot, all three hooks, reading the file in steps, writing `S9GYRO.BIN` and the status file, and a complete log of one 6K clip. Still open:

1. **Memory in a normal boot.** `0x11E5B8000..0x11E676000` did not change in about 300 s of use and held only power-on noise at the start. Code that only reads the region, or that writes there only in a situation that did not occur, is not ruled out.
2. **Longer clips, other modes.** `4K24`, `GCSV`, `AUTO` and the limit of about 144 s have been tested offline only. `6KOG` has one short clip at each rate.
3. **`4KOG60` has not run on a camera at all.** Only a camera run can show whether the sensor tables are accepted when written at this point of the start, whether live view is already running then, whether the frame hook fires once per frame at 59.94p, and how the first frame signal relates to the exposure.
4. **Warm restart by the power switch.** Handled in the tests; what the camera really keeps in RAM is unknown. Use a cold start.
5. **Offline model.** Firmware calls are stubs, and Unicorn does not model caches, other CPU cores or timing.
