# Latent Venus — LUMIX DC-S9 (FW 0210) · State 8 Base + SD Autostart Packs + Universal Multi-Language OSD Menu

[中文总览 (README.md)](README.md) · **English Edition** · [B_RC31 Release Notes (CN/EN)](03_osd_firmware_pack/RELEASE_NOTES_B_RC31.md) · [B_RC27 EN Notes](03_osd_firmware_pack/RELEASE_NOTES_B_RC27_EN.md)

![Latent Venus B_RC26 Hero Banner](03_osd_firmware_pack/previews/promo_en_16x9.png)

> **Latent Venus** is a LUMIX DC-S9 (FW 0210) / Venus Engine firmware research project. The name comes from the photographic **latent image** — capabilities already present inside the camera, waiting to be developed.

> **Sibling project**: [lumix-s9-mod](https://github.com/wlxz-v/lumix-s9-mod) focuses on **100% RAM-only runtime firmware modulation** (ProRes / All-Intra unlocks, true 0% noise reduction and sharpening, custom sensor readout modes). **latent-venus** provides the **persistent State 8 flash base**, **standalone SD-card autostart packs** (`prores_alli` and `sd_playback_fix`), and the **universal multi-language extended OSD firmware pack** (`B_RC26`, pick English or Chinese language pack).

## Latest Release: `B_RC31_EN` (English UI) & `B_RC31` (Chinese UI) — 15 Profiles

> **What changed from `B_RC27` to `B_RC31`**:
> - **`B_RC27_FIX` / `B_RC28_FIX`**: fixed cold-boot ProRes (`S0B FW`) failing to turn on/auto-resume (`SCRATCH_MENU` DRAM is `0xFF`+bitflips; added `__indep_cold_menu_stock`).
> - **`B_RC28`**: added **ARRI LogC3 V3 71Q** dual curves (`0x0113` K1 / `0x0114` SOFT, mutual-exclusion swap, `13 → 15` profiles) and raised `S9CORE.BIN` soft headroom (`100 B → 3,728 B`).
> - **`RC29`**: integrated **ARRI LogC3** into native Photo Style lists (`listA`, dynamic `listB`/`listC`), right after `V-Log` and in `MY1–MY10`.
> - **`RC30`**: cleared bit 37 in two shared P06 bitmasks (`0x11C8DC37C`, `0x11C8DC4B8`) so `LOGC3`-tagged LUTs retain `ARRI LogC3`.
> - **`B_RC31`**: fixed **ARRI LogC3 unable to turn OFF** from the OBS menu (`__ps_desc_match_at` allows runtime `byte +2 ∈ {1,2,4}` on 16B-aligned descriptors in `listA/B/C` & dynamic `listB`/`listC`). Reuses `RC30-stock` `S9MOD.PKG`.

| Language Pack | Archive | `S9CORE.BIN` | Zip SHA-256 |
| --- | --- | ---: | --- |
| **English UI · Latest (`B_RC31_EN`, 15 profiles)** | [`03_osd_firmware_pack/S9_0210_B_RC31_EN.zip`](03_osd_firmware_pack/S9_0210_B_RC31_EN.zip) (`36,312 B`) | `49,512 B` (`3,736 B` soft / `16,024 B` hard free) | `b3fd55240697a2b1906644382c8b4630be2d96d9c71f9213ac35fba6d7bea298` |
| **Chinese UI · Latest (`B_RC31`, 15 profiles)** | [`03_osd_firmware_pack/S9_0210_B_RC31.zip`](03_osd_firmware_pack/S9_0210_B_RC31.zip) (`36,171 B`) | `49,520 B` (`3,728 B` soft / `16,016 B` hard free) | `d85781117f6902de6d31830cedb0a5b6f8c0689732ed225450d02714bd38e10c` |
| **Fallback (`B_RC27_EN` / `B_RC27`, 13 profiles)** | [`EN`](03_osd_firmware_pack/S9_0210_B_RC27_EN.zip) / [`CN`](03_osd_firmware_pack/S9_0210_B_RC27.zip) | `53 KB` | Previous release (excludes RC28–RC31) |

- **Full `RC27 → RC31` notes**: [`03_osd_firmware_pack/RELEASE_NOTES_B_RC31.md`](03_osd_firmware_pack/RELEASE_NOTES_B_RC31.md) · **EN `B_RC27` notes**: [`03_osd_firmware_pack/RELEASE_NOTES_B_RC27_EN.md`](03_osd_firmware_pack/RELEASE_NOTES_B_RC27_EN.md)
- **Status**: **`B_RC31_EN` & `B_RC31` offline verified (Unicorn A64 suite + EN pure-ASCII guard PASS); on-camera verification pending**

![B_RC31_EN English UI Verification](03_osd_firmware_pack/previews/RC31_EN_verify.png)
![B_RC31 Chinese UI Verification](03_osd_firmware_pack/previews/RC31_verify.png)

## Previous Release Notes: `B_RC27` — Universal Multi-Language OSD Menu

> **What changed in `B_RC27`**: Removed `3K 16:9 120p` (`S15` / `0x010F`) due to an **intermittent recording freeze** on real camera (`S9MOD.PKG` canonically repacked `49,136 → 46,056 B`, **`14 → 13`** profiles). Superseded `B_RC26` remains in Git history.

Pick **one** language archive and copy its 4 files (`S9AUTO.BIN`, `S9CORE.BIN`, `S9MOD.PKG`, `S9MOD.CFG`) to the SD card root:

| Language Pack | Archive | `S9CORE.BIN` | Zip SHA-256 |
| --- | --- | ---: | --- |
| **English UI** | [`03_osd_firmware_pack/S9_0210_B_RC27_EN.zip`](03_osd_firmware_pack/S9_0210_B_RC27_EN.zip) (`37,267 B`) | `53,124 B` (`124 B` soft / `12,412 B` hard free) | `070847730c4be69f1c32bc93bee02a5b087c5298001af09a6c6ef7b4215d81c8` |
| **Chinese UI** | [`03_osd_firmware_pack/S9_0210_B_RC27.zip`](03_osd_firmware_pack/S9_0210_B_RC27.zip) (`37,145 B`) | `53,148 B` (`100 B` soft / `12,388 B` hard free) | `33fc08bbfc995a384db5db6607de75c630d839ff1c79be1244550aef6d443794` |

- **Full notes**: [`03_osd_firmware_pack/RELEASE_NOTES_B_RC27_EN.md`](03_osd_firmware_pack/RELEASE_NOTES_B_RC27_EN.md)
- **Status**: **Offline verified (Unicorn A64 emulation + static checks PASS); on-camera verification pending**

![B_RC27 English UI Verification](03_osd_firmware_pack/previews/RC27_EN_verify.png)

| What's in `B_RC27` | Details |
| --- | --- |
| **Removed Unstable Mode** | Dropped `3K 16:9 120p` (`S15` / `0x010F`, intermittent recording freeze); `S9MOD.PKG` = `46,056 B` (`13` profiles) |
| **Option B Footer `W/P/S` Capsule** | Color-coded wake/plane/recovery indicator (`x=578..814, y=591..622`); auto-hidden in hex mode |
| **Compact Status Default** | `READY` / `ERROR` (EN) or `状态正常` / `状态异常` (CN), true red `#D81E28` on error; toggleable to hex |
| **4 Wake Modes (incl. `2xQ`)** | `BACK+Q` (default) / `Q` / `2xBACK` / `2xQ` (1st `Q` opens native QMenu; 2nd `Q` within 420 ms opens custom OSD) |
| **Hardened SD Playback Fix** | Non-blocking cold-boot CPU3 Linux `sdd.ko` + `dfs` patches + UHS-II `IPC 0x50(1)+(0)` pre-upgrade with release retry |
| **Curated 13-Profile Catalog** | 10 video modes + `S0B` ProRes/All-I + `S1` zero-NR + `S18` 14-bit RAW |
| **Compact Core** | `S9CORE.BIN` = `53,124 B` (EN) / `53,148 B` (CN); zero Flash / EEPROM writes |

> The previous 2026-12-16 Chinese-only baseline (`03_osd_firmware_pack/S9MOD_OSD_最新固件包.zip`, `S9MOD.TXT`, Config A/B, owner-confirmed on-camera 2026-12-16) is preserved untouched alongside `B_RC27`.

## `B_RC27` OSD Usage & Controls

- **Default wake**: press **`BACK + Q` together** (level-latched; single `BACK` or `Q` passes straight through to stock firmware, and holding `BACK` across open will not accidentally close the menu).
- **Wake options (`SETUP → WAKE KEY`, persisted across reboots)**:
  - **`BACK+Q` (default)** · **`Q`** (single tap, swallows all 5 Bank 0 slots) · **`2xBACK`** (double-tap within 420 ms) · **`2xQ`** (new: 1st `Q` enters native QMenu, 2nd `Q` within 420 ms enters custom OSD; held taps never trigger).
  - If display/plane gates are busy, the wake request retries up to ~6 s (`500 × 12 ms` backoff) and reports the last blocked stage in the footer `W/P/S` capsule.
- **Navigation (opens at `VIDEO` tab, row 0)**:
  - **UP / DOWN, Rear Dial, Front Dial**: move cursor with wrap-around (Level 1) or cycle tabs (Level 0).
  - **LEFT**: back to sidebar (Level 0) from list, or previous tab at Level 0.
  - **RIGHT**: enter list from sidebar; flip pages on `VIDEO` (6 rows/page, `1/2 ↔ 2/2`); cycle option on `SETUP`.
  - **`SET` (`OK`)**: on `VIDEO`/`QUALITY`, **stages only** (`PICK` badge, zero RAM write; press again on same row to undo). On `SETUP`, cycles setting immediately. On `SYSTEM`, runs action (restore stages via half-press; `CLOSE MENU` keeps active mods).
  - **Half-press Shutter**: **confirms & commits** staged change and closes menu (or simply closes if nothing staged).
  - **`BACK` / Full Shutter / `REC`**: **cancels without writing** and closes immediately. Same-tick priority: **`FULL SHUTTER / REC` > `BACK` > `HALF SHUTTER`**.
- **Setup defaults**: `BG STYLE = DARK` (`DARK`/`BLACK`/`GLASS`), `STATUS BAR = SHORT` (`SHORT`/`HEX`), `WAKE KEY = BACK+Q`, `AUTO LOAD = AUTO` (`AUTO`/`MANUAL`); read-only `SAFE GUARD = STRICT` and `FW ANCHOR = OK`.
- **Status codes & `W/P/S` capsule legend**: `W` (0–3 wake gate), `P` (0–7 plane state when `W==2`), `S` (0–2 recovery sent when `W==2`); full code table in [`03_osd_firmware_pack/README.md`](03_osd_firmware_pack/README.md) and [`RELEASE_NOTES_B_RC27_EN.md`](03_osd_firmware_pack/RELEASE_NOTES_B_RC27_EN.md).

## Components Summary

| Directory | Purpose | Status |
| --- | --- | --- |
| `01_state8_base/` | Persistent State 8 flash base (one-time 8-step install, full rollback to State 0) | Offline 270/270 + 62/62; deployed on real body |
| `02_sd_autostart_packs/prores_alli/` | Two-file SD autostart pack (`S9AUTO.BIN` + `S9PRMR.DAT`) unlocking ProRes & 43 All-Intra modes | Offline 11/11 rehearsal |
| `02_sd_autostart_packs/sd_playback_fix/` | Single-file SD autostart pack (`S9AUTO.BIN`, `1,896 B`) fixing V60 / SanDisk 180M playback stalls | **Real-device verified 2026-12-20** |
| `02_sd_autostart_packs/gyro_ibis_logger/` | SD autostart pack (`S9AUTO.BIN` + `S9GYRO.DAT` + `S9GYRO.CFG`) installing the gyro + IBIS logger for Gyroflow; not combinable with the other packs or the OSD | Memory check and `6K30` **camera-tested 2026-12-22** with 1.3, `6KOG` (6K open gate 29.97p / 23.98p) **camera-tested 2026-12-23** with 1.5, `6K65` (6K full height 6:5, 29.97p) **camera-tested 2026-12-23** with the current 1.7; other modes, including `4KOG60` (4K open gate 59.94p), offline tests only |
| `03_osd_firmware_pack/` | Universal multi-language extended OSD (`B_RC26_EN` / `B_RC26`) + legacy 2026-12-16 archive | `B_RC26` offline verified (on-camera pending) |
| `04_osd_developer_docs/` | 12 mirrored upstream manuals (2026-12-16 baseline; 4 bilingual core + 8 manuals) | Reference mirror (byte-identical) |

## Repository Layout

```text
latent-venus/
├── README.md                              Main overview (Chinese + English)
├── README_EN.md                           Standalone English overview (this file)
├── S9_一键刷入工具.bat                     Pure-ASCII Windows launcher (bilingual UI)
├── 01_state8_base/                        Persistent State 8 flash base (all deps included)
├── 02_sd_autostart_packs/
│   ├── gyro_ibis_logger/                  Gyro + IBIS logger pack (6K30 camera-tested)
│   ├── prores_alli/                       ProRes + All-Intra two-file autostart pack
│   └── sd_playback_fix/                   Standalone SD playback fix pack (single S9AUTO.BIN, 1,896 B)
├── 03_osd_firmware_pack/
│   ├── README.md                          Bilingual index, language selector & checksums
│   ├── RELEASE_NOTES_B_RC27_EN.md         Detailed English release notes for B_RC27
│   ├── S9_0210_B_RC27_EN.zip              Latest B_RC27 English UI pack (pure-ASCII, offline verified)
│   ├── S9_0210_B_RC27_EN.json             SHA-256 manifest for B_RC27_EN (EN)
│   ├── S9_0210_B_RC27.zip                 Latest B_RC27 Chinese UI pack (offline verified)
│   ├── S9_0210_B_RC27.json                SHA-256 manifest for B_RC27 (CN)
│   ├── previews/                          Promo posters & real Unicorn OSD screenshots (EN / CN)
│   └── S9MOD_OSD_最新固件包.zip           Legacy 2026-12-16 Chinese baseline (bytes unchanged)
└── 04_osd_developer_docs/                 12 developer docs (2026-12-16 baseline mirror)
```

## Quick Start

1. **One-click launcher (State 8 base & `prores_alli` deployment)**:
   ```bat
   "./S9_一键刷入工具.bat" --selftest --lang en
   ```
2. **Deploy `B_RC27` manually** (pick **one** language archive):
   - Extract `03_osd_firmware_pack/S9_0210_B_RC27_EN.zip` (English UI) **or** `03_osd_firmware_pack/S9_0210_B_RC27.zip` (Chinese UI).
   - Copy all 4 files (`S9AUTO.BIN`, `S9CORE.BIN`, `S9MOD.PKG`, `S9MOD.CFG`) to the SD card root.
   - **Do not** mix language packs or combine with `prores_alli`, standalone `sd_playback_fix/S9AUTO.BIN`, or legacy `S9MOD.TXT` packs.
3. **Full cold boot (required)**:
   - Unplug USB → power off → **remove the battery for 30 seconds** → reinstall battery → boot normally.
4. **Rollback**:
   - Delete the SD-card files → remove the battery for 30 seconds → boot normally.
   - To revert Flash back to stock State 0, use menu `[6]` of `S9_一键刷入工具.bat`.

## Hard Safety Boundaries
- Never write the EEPROM forbidden range `0x10F810000..0x10F9163FF`.
- Never overwrite the stock wrapper control block `0x11E5AAA00` or Service Mode non-zero range `0x11E5B4000..0x11E5B6000`.
- Verify `DC-S9 / FW 0210` and all preflight fingerprints before writing; abort with zero writes on mismatch.

## Portability
No absolute paths are used anywhere in this repository. All links and commands are relative to the repository root.
