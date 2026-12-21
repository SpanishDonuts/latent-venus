# Latent Venus — B_RC26 Universal Multi-Language OSD Release Notes (English)

> **Target body & firmware**: Panasonic LUMIX DC-S9 · Firmware `0210`  
> **Language Packs** (pick one archive; shared features & `S9MOD.PKG` / `S9AUTO.BIN` / `S9MOD.CFG`):
> - **English UI**: [`S9_0210_B_RC26_EN.zip`](S9_0210_B_RC26_EN.zip) (`37,689 B`) · SHA-256 `22291a801a8798b928a880d5c189a9d886430c34d9be552edfd8925176cd3895`
> - **Chinese UI**: [`S9_0210_B_RC26.zip`](S9_0210_B_RC26.zip) (`37,572 B`) · SHA-256 `738ed165d66a2a6bff5fc04a6129eec206ff92e051c2f0270baaeb80fa72fda5`  
> **Status**: **Offline verified (Unicorn A64 emulation + static checks); real-camera field test pending**  
> **Safety model**: 100% RAM-only at runtime — zero writes to Flash or EEPROM (`0x10F810000..0x10F9163FF` isolated). Remove the SD card files and cold-boot (battery out 30 s) to restore stock behavior.

![Latent Venus B_RC26 Banner](previews/promo_en_16x9.png)

## Highlights in `B_RC26`

### 1. Option B Footer Diagnostic Capsule (`W / P / S`)
- Replaced RC24's invisible `1×1` px markers at `y=631` (bottom border is now clean `#2C2C30`) with a high-contrast framed capsule in the footer (`x=578..814, y=591..622`):
  - **`W`** (amber `#FFAA00`, 3 blocks): wake-gate stage (`M3_WAKE_DIAG`, 0–3)
  - **`P`** (cyan `#00DDFF`, 7 blocks): last plane state (`M3_PLANE_LAST`, 0–7, lit only when `W==2`)
  - **`S`** (green `#44FF66`, 2 blocks): recovery action sent (`M3_PLANE_SENT`, 0–2, lit only when `W==2`)
- Inactive labels and slots dim cleanly to `#9C9CA8` / `#25252C`.
- Automatically hidden when the user switches the footer to hexadecimal mode (`x=718..934`) so nothing ever overlaps.

### 2. Compact Status Default & True Color Rendering
- Bottom-right status now defaults to **Compact Status** (`READY` white / `ERROR` **true red `#D81E28`** in the English UI; `状态正常` / `状态异常` in the Chinese UI), toggleable back to Hex (`ST 53396F19` / `状态 53396F19`) under `SETUP → STATUS BAR` (`扩展设置 → 状态显示`).
- Added `__md_cstr_color` / `__osd_text_color` bypass so colored diagnostic labels and red error status render in their true colors without altering existing `__osd_text` callers.
- Pending-confirm (`HALF:OK  OK:UNDO  BACK:EXIT` / `半按快门确认`) and running (`WORKING` / `执行中`) footers now retain both the diagnostic capsule and bottom-right status.

### 3. New `2xQ` Double-Tap Wake Mode
- Added a 4th wake-key option: `BACK+Q` / `Q` / `2xBACK` / **`2xQ`** (rendered as `2XQ` in the 5×7 bitmap font).
- **1st tap of `Q`**: passes straight through to stock firmware (all 5 slots intact) to open the **native QMenu**, and arms a 420 ms double-tap window (`M3_HW_DBL_TICKS`, shared `__kh_dbl_common` state machine with `2xBACK`).
- **Held 1st `Q`**: edge-guarded so holding never self-triggers the custom OSD menu.
- **2nd tap within 420 ms**: swallows `Q` across all 5 slots and triggers the custom **OSD** menu.
- Fixed `MENU_WAKE_COUNT` to read `osd_ui_rc9.json` (`4`) instead of shared `data/osd_ui.json` (`3`), and updated `__hw_prepare_state` clamp from `#2` to `#3` so persisted `2xQ` survives reboot.

### 4. Hardened Cold-Boot SD Playback Fix (`__sdfix_tick`)
Integrated directly into `S9CORE.BIN` as a non-blocking cooperative cold-boot helper (no conflict with `RC26`'s `S9AUTO.BIN` loader, no `画质解锁` hot-toggle risk):
- Patches **CPU3 Linux 4.19.124** `sdd.ko + 0x1DE4` (`orr w0, w0, #0x4000` → `nop`) to fix the `SD_SPEC4` misdetection that forced slow power-cycles on SD 5.0/6.0+ UHS-I cards (e.g., SanDisk Extreme 180M).
- Patches `/usr/pvc/bin/dfs @ 0x412010` (`cbnz w0, 0x411FD8` → `b 0x411FD8`) to prevent demoting true UHS-II cards back to SDR50 on playback exit.
- **UHS-I (`OCR[29]==0`)**: clears stale `ch0+0x190 bit14` with 4B alignment check and read-back verification (no IPC called).
- **True UHS-II (`OCR[29]==1`, `tier==1`)**: performs cold-boot `IPC 0x50(1)+(0)` pre-upgrade (verified signature at `0x11C873F00`, guarded against recording/menu activity, retries `0x50(0)` once on release failure, and reports distinct failure status codes `0x533953EA` / `0x533953EB` / `0x533953EC`).
- **Hardening over standalone `sd_playback_fix`**:
  - Completely removed `POINTER = LOADER_SUB` (`0x11F60B908 = 0x11E5AA494`) side-effect.
  - Replaced the 96 B `__report` block with 5 compact `u32` slots in `M3_AREA` (`0x4C0..0x4D0`).
  - Added `init_task` head sentinel (`0xFFFFFFC0044DF060`) to stop after one full traversal.
  - Two-pass atomic 32-bit instruction preflight + write + read-back + `dc cvau / dsb ish / ic ialluis / dsb ish / isb`.
  - Busy/recording ticks count toward the 60-retry cap so deferred pre-upgrade cannot unexpectedly fire minutes later after a long shoot.
  - Zero `svc`, zero `adrp`; EEPROM range `0x10F810000..0x10F9163FF` strictly isolated.

### 5. Included Profiles (`S9MOD.PKG`, byte-identical to RC24/RC25)
- **11 video modes** (auto PAL / NTSC / 24Hz carrier selection; S2 6K 3:2 carriers fixed to `0x0138/0x0139/0x013A`):
  - 6K 2.37:1 25p, 4K OG 4:2:2 50/60p, 4K 2.4:1 24–60p, 4K 8:3 60p
  - 3K OG 2976 60p, 3K OG 2880 60p, 3K OG 100p, 3K 16:9 120p, 3K 5:2 120p, 3K 3:1 120p, 2K OG 120p
- **3 standalone unlocks**:
  - `S0B` ProRes & All-I menu unlock
  - `S1` Full zero-NR (video only)
  - `S18` True 14-bit RAW photo

## Package Checksums

### English UI (`S9_0210_B_RC26_EN.zip`, `37,689 B`)
| File | Size | SHA-256 |
| --- | ---: | --- |
| `S9CORE.BIN` | `53,204 B` | `e674557b4df94757030423bb4b22f57c5ae145258c33e5e92d6438433a143485` |
| `S9MOD.PKG` | `49,136 B` | `7646df99f5502685a66dd1129adf68504785454ab25e7966e3403d9c5d419916` |
| `S9AUTO.BIN` | `1,148 B` | `068fcbf9a0cb7a88432dd85a84e4b335dfb81cfaad7e17f681306fb9487c1536` |
| `S9MOD.CFG` | `28 B` | `9324b33216dd675de81bf7fef6aa4f8363ae1bb068f60dcb8be8791aba75bce5` |
| `S9_0210_B_RC26_EN.zip` | `37,689 B` | `22291a801a8798b928a880d5c189a9d886430c34d9be552edfd8925176cd3895` |

> English UI soft budget headroom: `44 B` (`53,204 / 53,248 B`); hard limit headroom: `12,332 B` (`53,204 / 65,536 B`). Compiled with a pure-ASCII string-pool guard (zero CJK bytes).

### Chinese UI (`S9_0210_B_RC26.zip`, `37,572 B`)
| File | Size | SHA-256 |
| --- | ---: | --- |
| `S9CORE.BIN` | `53,232 B` | `7b2c65552c498c6c94d28122508a82edd5cccbf0d72f45c85012d6c2448e45b0` |
| `S9MOD.PKG` | `49,136 B` | `7646df99f5502685a66dd1129adf68504785454ab25e7966e3403d9c5d419916` |
| `S9AUTO.BIN` | `1,148 B` | `068fcbf9a0cb7a88432dd85a84e4b335dfb81cfaad7e17f681306fb9487c1536` |
| `S9MOD.CFG` | `28 B` | `9324b33216dd675de81bf7fef6aa4f8363ae1bb068f60dcb8be8791aba75bce5` |
| `S9_0210_B_RC26.zip` | `37,572 B` | `738ed165d66a2a6bff5fc04a6129eec206ff92e051c2f0270baaeb80fa72fda5` |

> Chinese UI soft budget headroom: `16 B` (`53,232 / 53,248 B`); hard limit headroom: `12,304 B` (`53,232 / 65,536 B`).

## Verification Status

**Offline checks (all PASS on both `S9_0210_B_RC26_EN.zip` and `S9_0210_B_RC26.zip`):**
- `test_rc26_en_ui.py` (EN): **PASS** (`53,204 B`, pure-ASCII string-pool guard verified zero CJK bytes)
- `test_rc26_sdfix.py`: **16/16 PASS** (EN & CN)
- `test_rc25_wake_2xq.py` / EN `2xQ` state machine: **PASS**
- `test_rc25_layout.py` (CN): **PASS**
- `test_flags.py`: **PASS** (72 ops, `53,204 B` EN / `53,232 B` CN)
- `routes_b.py`: **PASS** (`bit3 256/256`, `SET`, `worker 1..4`)
- `test_rc7_latency.py`: **5/5 PASS** (`DRAW_SHA256 fc134d7f…` EN / `3d200e87…` CN)

**Still requiring on-camera verification:**
- Real-camera cold-boot latency & blocking time of synchronous `IPC 0x50(1)+(0)`
- Reference-count behavior on transient release failure
- Real V60 UHS-II / SanDisk 180M UHS-I first-playback speed after cold boot
- LCD readability & contrast of the footer `W/P/S` capsule and red error status
- Feel of `2xQ` double-tap transition alongside native QMenu

## Real Binary Previews

### English UI (`S9_0210_B_RC26_EN.zip`)
![B_RC26_EN OSD States](previews/RC26_EN_verify.png)
![B_RC26_EN System Page](previews/RC26_EN_system.png)
![B_RC26_EN Hex Mode](previews/RC26_EN_hex.png)

### Chinese UI (`S9_0210_B_RC26.zip`)
![B_RC26 OSD States](previews/RC26_osd_states.png)
![B_RC26 2xQ Wake Setting](previews/RC26_wake_2xq.png)

## Usage & Controls (`B_RC26` / `B_RC26_EN`)

### Wake Modes (`SETUP → WAKE KEY`, persisted across reboots)
| Option | Action | Behavior |
| --- | --- | --- |
| **`BACK+Q` (default)** | Hold `BACK` + press `Q` | Level-latched combo; single `BACK` or `Q` passes straight through to stock with zero delay. Holding `BACK` across the open boundary is release-guarded so it will not close the menu prematurely. |
| `Q` | Single tap `Q` | Level-latched; swallows all 5 Bank 0 slots (incl. `+0x2C`) and opens the custom OSD menu. |
| `2xBACK` | Double-tap `BACK` (420 ms) | 1st tap passes through (held tap never triggers); 2nd tap swallows and opens OSD (release-guarded). |
| `2xQ` (new) | Double-tap `Q` (420 ms) | **1st `Q` opens the native QMenu** (held tap never triggers); 2nd `Q` swallows all 5 slots and opens the custom OSD menu. |

If the display or OSD plane gate is busy, the request retries for up to ~6 s (`500 × 12 ms` backoff) and records the last blocked stage in the footer `W/P/S` capsule. On close, key drain masks only keys held at close time until physically released.

### Button Map & Two-Stage Safety Commit
The menu opens directly inside the **`VIDEO`** tab (`Level 1`, row 0). Four tabs: `VIDEO` (11 modes + `RESTORE ALL STOCK`), `QUALITY` (`S0B`, `S1`, `S18`), `SETUP` (6 items), `SYSTEM` (5 items).

| Button | Level 0 (Sidebar) | Level 1 (Item List) |
| --- | --- | --- |
| **UP / DOWN, Rear Dial, Front Dial** | Cycle tabs (wraps) | Move cursor (wraps) |
| **LEFT** | Previous tab (wraps) | Return to sidebar (`Level 0`) |
| **RIGHT** | Enter list (row 0) | `VIDEO`: flip pages (6/page, `1/2 ↔ 2/2`); `SETUP`: cycle option; others: no-op |
| **`SET` (`OK`)** | Enter list (row 0) | `VIDEO`/`QUALITY`: **stage row** (no RAM write; press same row again to undo); `SETUP`: cycle option; `SYSTEM`: execute action (restore stages via half-press) |
| **Half-press Shutter** | Close menu | **Confirm & commit** staged change (`VIDEO`/`QUALITY`/restore) and close menu (or just close if nothing staged) |
| **`BACK`** | Cancel & close | **Cancel staged change** (zero RAM write) and close immediately |
| **Full-press Shutter / `REC`** | Emergency close | **Cancel & close immediately** (same-tick priority: **`FULL SHUTTER / REC` > `BACK` > `HALF SHUTTER`**) |

> While staged, the row shows `PICK` (`已选`) and the footer changes to `HALF:OK  OK:UNDO  BACK:EXIT` (`半按快门确认  OK:还原选择  BACK:退出`). `SYSTEM → CLOSE MENU` exits while keeping active mods.

### Extended Setup Defaults (`SETUP`, persisted)
- `BG STYLE`: **`DARK`** / `BLACK` / `GLASS`
- `STATUS BAR`: **`SHORT`** (capsule + `READY`/`ERROR`) / `HEX` (hides capsule, shows `ST XXXXXXXX`)
- `WAKE KEY`: **`BACK+Q`** / `Q` / `2xBACK` / `2xQ`
- `AUTO LOAD`: **`AUTO`** / `MANUAL`
- `SAFE GUARD` (read-only): `STRICT` · `FW ANCHOR` (read-only): `OK`

### Diagnostic Capsule (`W / P / S`) & Status Codes
- **`W`** (amber, 3 blocks): last blocked wake gate (`0` none / `1` hw display gate / `2` OSD plane gate / `3` direct open fail)
- **`P`** (cyan, 7 blocks, lit only when `W==2`): last sampled plane state (`0..7`)
- **`S`** (green, 2 blocks, lit only when `W==2`): recovery action sent (`0` none / `1` `OSD_REFRESH_VA` / `2` 4-channel `P06_PLANE_END`)
- **Common menu codes**: `53396F19` OK · `53396F1D` precheck mismatch · `53396F1E` apply failure · `53396F21` busy · `53396F1F` invalid row
- **SD-fix codes**: `53395301` OK · `533953E2` Linux wait · `533953E3` `sdd.ko` wait · `533953E4` `sdd` sig fail · `533953E5` `ch0` fail · `533953E6` `dfs` wait · `533953E7` `dfs` map wait · `533953E8` precheck fail · `533953E9` verify fail · `533953EA` UHS-II pre-upgrade fail · `533953EB` release retry fail · `533953EC` IPC fingerprint mismatch · `533953ED` busy timeout

## Deployment (Manual)
1. Ensure the camera body is on **FW 0210** with **State 8** base installed (service selector `0x9340 = 0`).
2. Extract **one** archive — `S9_0210_B_RC26_EN.zip` (English UI) or `S9_0210_B_RC26.zip` (Chinese UI) — and copy **all 4 files** (`S9AUTO.BIN`, `S9CORE.BIN`, `S9MOD.PKG`, `S9MOD.CFG`) to the SD card root. Clear old third-party files first; **do not** mix with `prores_alli` or standalone `sd_playback_fix/S9AUTO.BIN`.
3. Power off, **remove the battery for 30 seconds**, reinstall the battery, and **boot normally**.
4. **Rollback**: remove the 4 files from the SD card root, remove the battery for 30 seconds, and boot normally.
