# Latent Venus — `B_RC27` Universal Multi-Language OSD Release Notes (English)

> **Target body & firmware**: Panasonic LUMIX DC-S9 · Firmware `0210`  
> **Language Packs** (pick one archive; shared features & `S9MOD.PKG` / `S9AUTO.BIN` / `S9MOD.CFG`):
> - **English UI**: [`S9_0210_B_RC27_EN.zip`](S9_0210_B_RC27_EN.zip) (`37,267 B`) · SHA-256 `070847730c4be69f1c32bc93bee02a5b087c5298001af09a6c6ef7b4215d81c8`
> - **Chinese UI**: [`S9_0210_B_RC27.zip`](S9_0210_B_RC27.zip) (`37,145 B`) · SHA-256 `33fc08bbfc995a384db5db6607de75c630d839ff1c79be1244550aef6d443794`
>
> **Status**: **Offline verified (Unicorn A64 emulation + static checks PASS); real-camera field test pending**  
> **Safety model**: 100% RAM-only at runtime — zero writes to Flash or EEPROM (`0x10F810000..0x10F9163FF` isolated). Remove the SD card files and cold-boot (battery out 30 s) to restore stock behavior.

## What Changed in `B_RC27` (vs `B_RC26`)

- **Removed `3K 16:9 120p` (`S15 3K169 120P`, `0x010F`)** — caused an **intermittent recording freeze** on real camera:
  - Removed cleanly from `S9MOD.PKG` via canonical `kit.s9mod.pkg.without_profiles(["S15_3k169_120p"])` repack (`49,136 B` → **`46,056 B`**, `14` → **`13`** profiles, `op_off`/`data_off`/FNV-1a32 recomputed and verified).
  - Removed `0x010F` from `CARRIER_MAP` in `candidate_b.py` (CN & EN).
  - Removed `0x010F` from `osd_ui_rc9.json` and updated System `PROFILES` / `已加载配置数` display from `14` to **`13`**.
  - Verified zero residual `S15 3K169` / `3K 16:9 120p` bytes in both `S9MOD.PKG` and `S9CORE.BIN`.
- Superseded `B_RC26` archives are removed from the working tree (still preserved in Git history for traceability).

## Inherited Features from `B_RC26`

- **Option B Footer `W/P/S` Diagnostic Capsule** (`x=578..814, y=591..622`, auto-hidden in hex mode).
- **Compact Status Default & True Red Alert**: `READY` / `ERROR` (EN) or `状态正常` / `状态异常` (CN), true red `#D81E28` on error, retained on confirm/running footers; toggleable to hex (`ST ` / `状态 `).
- **4 Wake-Key Modes incl. `2xQ`**: `BACK+Q` (default) / `Q` / `2xBACK` / `2xQ` (1st `Q` opens native QMenu; 2nd `Q` within 420 ms opens the custom OSD menu).
- **Hardened Cold-Boot SD Playback Fix (`__sdfix_tick`)**: non-blocking cooperative CPU3 Linux 4.19.124 `sdd.ko+0x1DE4` + `dfs@0x412010` patches, UHS-I stale `bit14` clear, and UHS-II `IPC 0x50(1)+(0)` pre-upgrade with release retry; `POINTER=LOADER_SUB` & 96 B report removed; EEPROM isolated.
- **100% Pure-ASCII English UI (`B_RC27_EN`)**: compile-time zero-CJK string-pool guard.

## Included Profiles (`S9MOD.PKG`, 13 total — byte-identical across EN & CN)

- **10 video modes** (auto PAL / NTSC / 24Hz carrier selection; S2 6K 3:2 carriers fixed to `0x0138/0x0139/0x013A`):
  - 6K 2.37:1 25p (`0x0102`), 4K OG 4:2:2 50/60p (`0x010E`), 4K 2.4:1 24–60p (`0x0104`), 4K 8:3 60p (`0x0105`)
  - 3K OG 2976 60p (`0x0107`), 3K OG 2880 60p (`0x0106`), 3K OG 100p (`0x010C`), 3K 5:2 120p (`0x0109`), 3K 3:1 120p (`0x010A`), 2K OG 120p (`0x0108`)
- **3 standalone unlocks**:
  - `S0B` ProRes & All-I menu unlock (`0x000B`)
  - `S1` Full zero-NR, video only (`0x001A`)
  - `S18` True 14-bit RAW photo (`0x0112`)

## Package Checksums

### English UI (`S9_0210_B_RC27_EN.zip`, `37,267 B`)
| File | Size | SHA-256 |
| --- | ---: | --- |
| `S9CORE.BIN` | `53,124 B` | `1fbd50f10250950895c04a971bdc314b91e03540cb6740985ce6dd36d15d8deb` |
| `S9MOD.PKG` | `46,056 B` | `1158bb20d25874c1e057770ae15d3235a7a623aad6d3536c71dc019436ce2d49` |
| `S9AUTO.BIN` | `1,148 B` | `068fcbf9a0cb7a88432dd85a84e4b335dfb81cfaad7e17f681306fb9487c1536` |
| `S9MOD.CFG` | `28 B` | `9324b33216dd675de81bf7fef6aa4f8363ae1bb068f60dcb8be8791aba75bce5` |
| `S9_0210_B_RC27_EN.zip` | `37,267 B` | `070847730c4be69f1c32bc93bee02a5b087c5298001af09a6c6ef7b4215d81c8` |

> EN soft budget headroom: **`124 B`** (`53,124 / 53,248 B`); hard limit headroom: **`12,412 B`** (`53,124 / 65,536 B`).

### Chinese UI (`S9_0210_B_RC27.zip`, `37,145 B`)
| File | Size | SHA-256 |
| --- | ---: | --- |
| `S9CORE.BIN` | `53,148 B` | `5e90dadb32669bd5b431520a9d74fe19b7d87d454c2245dbfeb7e13407027635` |
| `S9MOD.PKG` | `46,056 B` | `1158bb20d25874c1e057770ae15d3235a7a623aad6d3536c71dc019436ce2d49` |
| `S9AUTO.BIN` | `1,148 B` | `068fcbf9a0cb7a88432dd85a84e4b335dfb81cfaad7e17f681306fb9487c1536` |
| `S9MOD.CFG` | `28 B` | `9324b33216dd675de81bf7fef6aa4f8363ae1bb068f60dcb8be8791aba75bce5` |
| `S9_0210_B_RC27.zip` | `37,145 B` | `33fc08bbfc995a384db5db6607de75c630d839ff1c79be1244550aef6d443794` |

> CN soft budget headroom: **`100 B`** (`53,148 / 53,248 B`); hard limit headroom: **`12,388 B`** (`53,148 / 65,536 B`).

## Verification Status

**Offline checks (all PASS on both `S9_0210_B_RC27_EN.zip` and `S9_0210_B_RC27.zip`):**
- `test_rc27_verify.py` (CN) & `test_rc27_en_verify.py` (EN): **PASS** (`13` profiles, `0x010F` absent, `y=631` clean, capsule/status/red error, hex hides capsule, `2xQ` full state machine, EN pure-ASCII guard)
- `test_rc26_sdfix.py`: **16/16 PASS** (EN & CN)
- `test_flags.py`: **PASS** (72 ops, indices `10..12`, `53,124 B` EN / `53,148 B` CN)
- `routes_b.py`: **PASS** (`bit3 256/256`, `SET`, `worker 1..4`)
- `test_rc7_latency.py`: **5/5 PASS** (`DRAW_SHA256 786f055e…` EN / `01b63d1a…` CN)

**Still requiring on-camera verification:**
- Real-camera cold-boot latency & blocking time of synchronous `IPC 0x50(1)+(0)`
- Reference-count behavior on transient release failure
- Real V60 UHS-II / SanDisk 180M UHS-I first-playback speed after cold boot (with integrated `__sdfix_tick`)
- LCD readability & contrast of the footer `W/P/S` capsule and red error status
- Feel of `2xQ` double-tap transition alongside native QMenu

## Real Binary Previews

![B_RC27_EN English UI Verification](previews/RC27_EN_verify.png)
![B_RC27 Chinese UI Verification](previews/RC27_verify.png)

## Usage & Controls (`B_RC27` / `B_RC27_EN`)

### Wake Modes (`SETUP → WAKE KEY`, persisted across reboots)
| Option | Action | Behavior |
| --- | --- | --- |
| **`BACK+Q` (default)** | Hold `BACK` + press `Q` | Level-latched combo; single `BACK` or `Q` passes straight through to stock with zero delay. Holding `BACK` across the open boundary is release-guarded so it will not close the menu prematurely. |
| `Q` | Single tap `Q` | Level-latched; swallows all 5 Bank 0 slots (incl. `+0x2C`) and opens the custom OSD menu. |
| `2xBACK` | Double-tap `BACK` (420 ms) | 1st tap passes through (held tap never triggers); 2nd tap swallows and opens OSD (release-guarded). |
| `2xQ` | Double-tap `Q` (420 ms) | **1st `Q` opens the native QMenu** (held tap never triggers); 2nd `Q` swallows all 5 slots and opens the custom OSD menu. |

If display/plane gates are busy, the wake request retries up to ~6 s (`500 × 12 ms` backoff) and records the last blocked stage in the footer `W/P/S` capsule. On close, key drain masks only keys held at close time until physically released.

### Button Map & Two-Stage Safety Commit
Opens directly inside **`VIDEO`** (`Level 1`, row 0). Four tabs: `VIDEO` (10 modes + `RESTORE ALL STOCK`), `QUALITY` (`S0B`, `S1`, `S18`), `SETUP` (6 items), `SYSTEM` (5 items).

| Button | Level 0 (Sidebar) | Level 1 (Item List) |
| --- | --- | --- |
| **UP / DOWN, Rear Dial, Front Dial** | Cycle tabs (wraps) | Move cursor (wraps) |
| **LEFT** | Previous tab (wraps) | Return to sidebar (`Level 0`) |
| **RIGHT** | Enter list (row 0) | `VIDEO`: flip pages (6/page, `1/2 ↔ 2/2`); `SETUP`: cycle option; others: no-op |
| **`SET` (`OK`)** | Enter list (row 0) | `VIDEO`/`QUALITY`: **stage row** (no RAM write; press same row again to undo); `SETUP`: cycle option; `SYSTEM`: execute action (restore stages via half-press) |
| **Half-press Shutter** | Close menu | **Confirm & commit** staged change (`VIDEO`/`QUALITY`/restore) and close menu (or just close if nothing staged) |
| **`BACK`** | Cancel & close | **Cancel staged change** (zero RAM write) and close immediately |
| **Full-press Shutter / `REC`** | Emergency close | **Cancel & close immediately** (same-tick priority: **`FULL SHUTTER / REC` > `BACK` > `HALF SHUTTER`**) |

### Extended Setup Defaults (`SETUP`, persisted)
- `BG STYLE`: **`DARK`** / `BLACK` / `GLASS`
- `STATUS BAR`: **`SHORT`** (capsule + `READY`/`ERROR`) / `HEX` (hides capsule, shows `ST XXXXXXXX`)
- `WAKE KEY`: **`BACK+Q`** / `Q` / `2xBACK` / `2xQ`
- `AUTO LOAD`: **`AUTO`** / `MANUAL`
- `SAFE GUARD` (RO): `STRICT` · `FW ANCHOR` (RO): `OK`

### Diagnostic Capsule (`W / P / S`) & Status Codes
- **`W`** (amber, 3 blocks): last blocked wake gate (`0` none / `1` hw display gate / `2` OSD plane gate / `3` direct open fail)
- **`P`** (cyan, 7 blocks, lit when `W==2`): last sampled plane state (`0..7`)
- **`S`** (green, 2 blocks, lit when `W==2`): recovery action sent (`0` none / `1` `OSD_REFRESH_VA` / `2` 4-channel `P06_PLANE_END`)
- **Common menu codes**: `53396F19` OK · `53396F1D` precheck mismatch · `53396F1E` apply fail · `53396F21` busy · `53396F1F` invalid row
- **SD-fix codes**: `53395301` OK · `533953E2` Linux wait · `533953E3` `sdd.ko` wait · `533953E4` `sdd` sig fail · `533953E5` `ch0` fail · `533953E6` `dfs` wait · `533953E7` `dfs` map wait · `533953E8` precheck fail · `533953E9` verify fail · `533953EA` UHS-II pre-upgrade fail · `533953EB` release retry fail · `533953EC` IPC mismatch · `533953ED` busy timeout

## Deployment (Manual)
1. Ensure the camera body is on **FW 0210** with **State 8** base installed (service selector `0x9340 = 0`).
2. Extract **one** archive — `S9_0210_B_RC27_EN.zip` (English UI) or `S9_0210_B_RC27.zip` (Chinese UI) — and copy **all 4 files** (`S9AUTO.BIN`, `S9CORE.BIN`, `S9MOD.PKG`, `S9MOD.CFG`) to the SD card root. Clear old third-party files first; **do not** mix with `prores_alli` or standalone `sd_playback_fix/S9AUTO.BIN`.
3. Power off, **remove the battery for 30 seconds**, reinstall the battery, and **boot normally**.
4. **Rollback**: remove the 4 files from the SD card root, remove the battery for 30 seconds, and boot normally.
