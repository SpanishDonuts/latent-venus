# gyro_ibis_logger · 陀螺仪 + IBIS 记录 SD 自启包 / Gyro + IBIS logger autostart pack（DC-S9 FW 0210）

> **状态：1.2 版仅通过离线测试，尚未上机。** 1.0 和 1.1 版于 2026-12-22 上机：装载器正常运行，但分别停在 `ERROR 4`（申请内存失败）和 `ERROR 5`（多读了一次文件末尾），没有安装任何东西。两个原因都已修正。记录器本体（`lumix-s9-mod` 提交 `c0e9943`）已在真机上以串口方式验证。
>
> **Status: version 1.2 has passed offline tests only and has not run on a camera.** Versions 1.0 and 1.1 ran on a camera on 2026-12-22. The loader started, but stopped with `ERROR 4` (memory request failed) and `ERROR 5` (one read too many at the end of the file), so nothing was installed. Both causes are fixed. The logger itself (`lumix-s9-mod` commit `c0e9943`) is camera-proven when armed over serial.

[中文](#中文) · [English](#english)

## 中文

开机时从 SD 卡把陀螺仪 + IBIS 记录器装入内存，不再需要串口。每条视频旁边生成 Gyroflow 可用的文件：

| 文件 | 内容 | 用途 |
| --- | --- | --- |
| `P103xxxx.JSONL` | 陀螺仪 + IBIS + 镜头，按已知视频模式计算 | IBIS 开启时在 Gyroflow 中加载 |
| `P103xxxx.GCSV` | 500 Hz 陀螺仪 | IBIS 关闭时使用 |
| `P103xxxx.IBS` | 250 Hz IBIS 原始数据 | 离线处理 |
| `P103xxxx.TXT` | 只在没有写 `JSONL` 时出现的一句说明 | — |
| `S9GYRO.TXT`（根目录） | 状态：是否安装、写了几条、内存检查结果 | 出问题时先看它 |

不写 Flash，不写 EEPROM；需要相机已安装 [State 8 底座](../../01_state8_base/README.md)。

### 卡上文件（`sd_root/`）

- `S9AUTO.BIN`：装载器（代码体上限 1409 B，其余空间用作读文件的缓冲）。
- `S9GYRO.DAT`：监督程序、未改动的记录器字节、各模式数据页，带校验。
- `S9GYRO.CFG`：文本配置，第一行为 `MODE=`。

大小与 SHA-256 见 [build_manifest.json](build_manifest.json)。

| `MODE=` | 作用 |
| --- | --- |
| `CHECK`（默认） | 只检查内存，不记录。**第一次上机必须用它** |
| `GCSV` | 只记录陀螺仪，任何视频模式，拍摄时关闭 IBIS，最长约 240 秒 |
| `6K30` | 6K 3:2 全开门 29.97p（5952×3968） |
| `4K24` | 4K UHD 23.98p（3840×2160） |
| `AUTO` | 按实测帧率在上面两种之间选择。帧率分不出画幅：只有在 29.97p 和 23.98p 下不用其他画幅时才可用 |

`6K30` / `4K24` / `AUTO` 的内存共可存约 144 秒（所有还没写完的片段合计）。实测帧率与所选模式不符时只写 `GCSV` + `IBS`，不猜。

### 上机步骤

**第一步：内存检查（唯一必须先做的检查）**

1. 若串口版记录器仍在运行，它会随拆电池消失；不要同时使用。
2. 清空卡根目录的旧 `S9AUTO.BIN` 等第三方文件和旧的 `S9GYRO.TXT`，复制 `sd_root/` 的 3 个文件（升级时 3 个都要换）。
3. 关机，**拆电池 30 秒**，装回，正常开机。
4. 正常使用约 5 分钟：录几条（含一条 1 分钟以上）、回放、进菜单、拍几张照片。停止录像后等 20 秒再关机。
5. 读卡上的 `S9GYRO.TXT`。通过的标准：
   - `memory checks` 大于 20，`changed blocks 0`
   - `blocks not blank at start 2`
   - `video module ready after about N s`，N 不为 0
   - `recordings seen` 等于录制条数

`changed blocks` 不为 0，或 `not blank` 大于 2：**不要进入第二步**，把该文件发回。没有生成 `S9GYRO.TXT`：同样停下。

**第二步：记录**

1. 把第一行改为 `MODE=6K30`、`MODE=4K24` 或 `MODE=AUTO`，删除旧 `S9GYRO.TXT`，再次拆电池 30 秒冷启。
2. 开机后等约 15 秒再录。先录一条 10 秒的。
3. **停止录像后等文件写完再关机**：短片约 10 秒，长片更久。没写完就关机，该片段的数据丢失（视频不受影响）。
4. 检查 `S9GYRO.TXT`：`state: logger ready`、`clips written 1`、`start measured 1`、`JSONL written 1`。
5. 在 Gyroflow 中加载视频和 `.JSONL`，确认同步。再试一条 60 秒的、连续两条短的，以及另一种模式。

### 恢复

拆电池 30 秒，在电脑上删除卡里的 `S9AUTO.BIN`（或换一张卡），再开机。本包只存在于内存和 SD 卡中。相机无法启动时步骤相同。

`S9GYRO 1.2: NOT INSTALLED, ERROR n, DETAIL …, SECTOR …, CONFIG …`：2 固件字不符（其他固件，或 OSD 已生效）；3 钩子位置已被改动；5 / 6 / 7 `S9GYRO.DAT` 缺失或读取失败 / 格式错误（含 1.0 版旧文件）/ 校验失败；8 钩子回读失败。请把整行原样发回：`DETAIL` 是最后一次检查读到的值；`SECTOR` 首位是第几遍（1 检查，2 复制），第二位是调用（1 打开，2 读取），其余是块号；`CONFIG` 是读取 `S9GYRO.CFG` 的结果。除 8 以外，这些情况都没有改动任何固件内存。

### 不能与其他包同时使用

不能与 [prores_alli](../prores_alli/README.md)、[sd_playback_fix](../sd_playback_fix/README.md) 或 [OSD 固件包](../../03_osd_firmware_pack/README.md) 同卡使用：

- 四者都占用唯一的文件名 `S9AUTO.BIN`。
- OSD 把表写到 `0x11E5B6000` 和 `0x11E5B7000`，与记录器的代码和状态区重叠。

合并需要：一个共用的 `S9AUTO.BIN` 依次装载多个 `.DAT`。`prores_alli` 与 `sd_playback_fix` 使用的地址与本包没有发现冲突，主要是装载器的工作；与 OSD 合并还要把它的表或记录器移走，并重新上机验证。

## English

Installs the gyro + IBIS logger into RAM from the SD card at power-on, so no serial console is needed. It writes these next to each clip:

| File | Content | Use |
| --- | --- | --- |
| `P103xxxx.JSONL` | Gyro + IBIS + lens, computed for a known video mode | Load in Gyroflow for clips shot with IBIS on |
| `P103xxxx.GCSV` | 500 Hz gyro | Clips shot with IBIS off |
| `P103xxxx.IBS` | 250 Hz raw IBIS log | Offline processing |
| `P103xxxx.TXT` | A short note, only when no `JSONL` was written | — |
| `S9GYRO.TXT` (card root) | Status: installed or not, clips written, memory check | Read this first if something is wrong |

It writes no flash and no EEPROM. The camera needs the [State 8 base](../../01_state8_base/README.md).

### Card files (`sd_root/`)

- `S9AUTO.BIN`: the loader (body limit 1409 B; the rest of its memory block is the file buffer).
- `S9GYRO.DAT`: supervisor, the unchanged logger bytes and the per-mode pages, with a checksum.
- `S9GYRO.CFG`: text configuration, first line `MODE=`.

Sizes and SHA-256 are in [build_manifest.json](build_manifest.json).

| `MODE=` | Effect |
| --- | --- |
| `CHECK` (default) | Memory check only, logs nothing. **Must be the first camera test** |
| `GCSV` | Gyro only, any video mode, shoot with IBIS off, up to about 240 s |
| `6K30` | 6K 3:2 open gate 29.97p (5952×3968) |
| `4K24` | 4K UHD 23.98p (3840×2160) |
| `AUTO` | Picks one of those two by measured frame rate. Frame rate does not reveal the frame size, so use it only if you shoot no other size at 29.97p and 23.98p |

With `6K30`, `4K24` and `AUTO`, memory holds about 144 s in total for all clips not yet written. If the measured frame rate does not fit the mode, only `GCSV` + `IBS` are written; nothing is guessed.

### Camera test

**Step 1: memory check (the one check that has to come first)**

1. If the serial version of the logger is still armed, removing the battery clears it. Do not use both.
2. Remove old third-party files such as `S9AUTO.BIN`, and any old `S9GYRO.TXT`, from the card root. Copy the 3 files from `sd_root/` (when updating, replace all three).
3. Switch off, **take the battery out for 30 seconds**, put it back, start normally.
4. Use the camera for about 5 minutes: a few clips (one over a minute), playback, menus, a few photos. After the last recording wait 20 seconds, then switch off.
5. Read `S9GYRO.TXT`. It passes if it says:
   - `memory checks` above 20 and `changed blocks 0`
   - `blocks not blank at start 2`
   - `video module ... ready after about N s` with N not 0
   - `recordings seen` equal to the number of recordings

If `changed blocks` is not 0, or `not blank` is above 2, **do not go on to step 2**; send the file back. Stop as well if no `S9GYRO.TXT` appears.

**Step 2: logging**

1. Change the first line to `MODE=6K30`, `MODE=4K24` or `MODE=AUTO`, delete the old `S9GYRO.TXT`, and do another cold start (battery out for 30 seconds).
2. Wait about 15 seconds after power-on. Record 10 seconds first.
3. **After recording, wait for the files before switching off**: about 10 seconds for a short clip, longer for a long one. Data not yet written is lost; the video is not affected.
4. `S9GYRO.TXT` should say `state: logger ready`, `clips written 1`, `start measured 1`, `JSONL written 1`.
5. Load the video and its `.JSONL` in Gyroflow and check the sync. Then try a 60-second clip, two short clips in a row, and the other mode.

### Recovery

Take the battery out for 30 seconds, delete `S9AUTO.BIN` from the card on a computer (or use another card), and start again. The pack exists only in RAM and on the card. Do the same if the camera does not start.

`S9GYRO 1.2: NOT INSTALLED, ERROR n, DETAIL …, SECTOR …, CONFIG …`: 2 firmware words differ (other firmware, or the OSD is active); 3 a hook site was already changed; 5 / 6 / 7 `S9GYRO.DAT` missing or unreadable / malformed (also a 1.0 file) / checksum wrong; 8 hook readback failed. Send the whole line back unchanged. `DETAIL` is the last value a check looked at. In `SECTOR`, the first digit is the pass (1 check, 2 copy), the second the call (1 open, 2 read), the rest the block number. `CONFIG` is the result of reading `S9GYRO.CFG`. In every case except 8, no firmware memory was changed.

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

| Address | Use |
| --- | --- |
| `0x11CAABE30`, `0x11C43D3F0`, `0x11EE2AEF0` | Hooks: scheduler, live, frame (P09) |
| `0x11E5B6000`, `0x11E5B6800` | Bootstrap and logger, bytes as in `c0e9943` |
| `0x11E5B7600..0x11E5B7F00` | State |
| `0x11E5B8000..0x11E5BF000` | Text buffer |
| `0x11E5BF000..0x11E5C0000` | Supervisor |
| `0x11E5C0000..0x11E671000` | Control pages and samples |
| `0x11E671000..0x11E676000` | Per-mode pages |

`0x11E5AAA00`, `0x11E5B4000..0x11E5B6000` and the EEPROM range `0x10F810000..0x10F9163FF` are never written by this pack.

### 构建与测试 / Build and test

```powershell
python -X utf8 "./src/build_pack.py"
python -X utf8 "./src/build_pack.py" --check
python -X utf8 "./tests/test_gyro_ibis_logger_pack.py"
```

Needs `keystone-engine`, `unicorn` and `capstone`. The tests run the real ARM64 bytes from the State 8 hook to the finished files and compare those with the logger's reference output. They cover a missing or damaged data file, changed hook sites, P09 late or never ready, the real size of the memory pool, read errors at any point, warm restart, bad configuration, card errors and wrong frame rates. [spec/upstream](spec/upstream) holds unchanged copies from `lumix-s9-mod` (MIT), pinned in [spec/upstream.json](spec/upstream.json); `--upstream <path>` compares them with that repository.

### UNCERTAIN（真机待测 / open until tested on a camera）

The first two runs showed that State 8 starts `S9AUTO.BIN` in a normal boot, that the firmware words and hook sites are as expected, that `S9GYRO.DAT` can be opened there, and that a card-root file can be written. Still open:

1. **Memory in a normal boot.** `0x11E5B8000..0x11E676000` has no known reference in the firmware image and was unchanged in service mode. Normal boot is not proven. Step 1 settles this; it cannot see something that only reads the region.
2. **P09 timing.** When it is unpacked is unknown. The supervisor waits, and `S9GYRO.TXT` reports when it was ready.
3. **Scheduler hook in a normal boot.** Proven only when armed over serial. Step 1 tests it; the live and frame hooks are first tested in step 2.
4. **Reading in steps.** Opening the file worked on the camera. That all blocks arrive there intact is not shown yet: 1.1 did not report how far it got.
5. **New code and CPU caches.** An early serial probe reset the camera because caches were not flushed before its code ran (see `ON_CAMERA_TEST_LOG.md` in `lumix-s9-mod`). This pack cleans the data cache to memory and invalidates the instruction cache before it sets each hook. The offline tests only check the loader's instruction-cache step; whether it is enough on the camera is open.
6. **Status file timing.** Writing to the card root is proven at start-up, not later in a normal boot with the camera in use.
7. **Warm restart by the power switch.** Handled in the tests; what the camera really keeps in RAM is unknown. Use a cold start.
8. **Offline model.** Firmware calls are stubs, and Unicorn does not model caches, other CPU cores or timing.
