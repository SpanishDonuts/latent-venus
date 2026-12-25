# Latent Venus — LUMIX DC-S9 (FW 0210) · State 8 Base + SD Autostart Packs + Universal Multi-Language OSD Menu

[中文总览 (README.md)](README.md) · **English Edition** · [B_RC37 Release Notes (EN/CN)](03_osd_firmware_pack/RELEASE_NOTES_B_RC37.md)

![Latent Venus B_RC37 Promo Banner](03_osd_firmware_pack/previews/promo_rc37_en_16x9.png)

> **Latent Venus** is a LUMIX DC-S9 (FW 0210) / Venus Engine firmware research project. The name comes from the photographic **latent image** — capabilities already present inside the camera, waiting to be developed.

> **Sibling project**: [lumix-s9-mod](https://github.com/wlxz-v/lumix-s9-mod) focuses on **100% RAM-only runtime firmware modulation** (ProRes / All-Intra unlocks, true 0% noise reduction and sharpening, custom sensor readout modes). **latent-venus** provides the **persistent State 8 flash base**, **standalone SD-card autostart packs**, and the **universal 5-tab multi-language extended OSD firmware pack** (`B_RC37_EN` / `B_RC37`).

## Latest Release: `B_RC37_EN` (English UI) & `B_RC37` (Chinese UI) — 18 Profiles · 5 Tabs

| Edition | Archive | `S9CORE.BIN` | Zip SHA-256 |
| --- | --- | ---: | --- |
| **English UI · Latest (`B_RC37_EN`, 18 profiles)** | [`03_osd_firmware_pack/S9_0210_B_RC37_EN.zip`](03_osd_firmware_pack/S9_0210_B_RC37_EN.zip) | `53,204 B` (`44 B` soft / `12,332 B` hard free) | `0bd628f67b83f93e95da257a7451a352effe1155279ec5d49f80b110903e39e1` |
| **Chinese UI · Latest (`B_RC37`, 18 profiles)** | [`03_osd_firmware_pack/S9_0210_B_RC37.zip`](03_osd_firmware_pack/S9_0210_B_RC37.zip) | `53,156 B` (`92 B` soft / `12,380 B` hard free) | `a1ea2aca74a8feedafdc21d944ac9cbaa650b8264b51367a5361c0036eeee7d0` |
| **Previous Fallback (`B_RC31_EN` / `B_RC31`, 15 profiles)** | [`EN`](03_osd_firmware_pack/S9_0210_B_RC31_EN.zip) / [`CN`](03_osd_firmware_pack/S9_0210_B_RC31.zip) | `49.5 KB` | Excludes 6:5 modes, gyro tab & RC37 fixes |
| **Android Base Flasher App (`v2.2.0`, Bilingual CN/EN)** | [`05_android_base_flasher/LatentVenus-BaseFlasher-2.2.0.apk`](05_android_base_flasher/LatentVenus-BaseFlasher-2.2.0.apk) (`118,179 B`) | Embedded `lv-plan/1` + 17 sectors | `d048555b33d204dde5bdafe3e764e56204ace077af59cf793d18086f0601faa9` |

### New: Android Base Flasher App (`v2.2.0` · Bilingual CN/EN · Material Design 3)

- **Purpose**: Standalone Android USB OTG companion app for **LUMIX DC-S9 (FW 0210)** requiring no PC — supports **independent RAM `0x9340` serial switching** (Enable Serial `9340=1` / Disable Serial `9340=0` to restore normal USB) and **State 8 base flashing / State 0 stock restore / read-only probe & 7-sector backup** ([full guide & source](05_android_base_flasher/README.md)).
- **Design & Localization**: Built in standard **Google Material Design 3 (Material You)** with Light & Dark themes, automatic system-locale detection (English / Chinese) plus an instant **`中 / EN`** toggle in the top app bar. Features a 3-tab layout (Connect / Base / Logs), 3-node USB mode topology, 4-step keycap guide, 9-node `State 0 → 8` live progress track, and color-coded full-screen logs.
- **Safety & Status**: Strictly scoped to the 7 whitelisted sectors with pre-write backup, byte-for-byte read-back, and 3-block FNV verification (zero EEPROM writes). Offline APK build, signature, bilingual resources, and all 20 embedded payload SHA-256 checks pass; real-phone USB OTG compatibility testing is ongoing.

- **Full `RC31 → RC37` notes**: [`03_osd_firmware_pack/RELEASE_NOTES_B_RC37.md`](03_osd_firmware_pack/RELEASE_NOTES_B_RC37.md)
- **Verification status**: **`OFFLINE_UNIT_UNICORN: PASS`** (`test_rc33_65` 8/8, `test_rc35_gyro_ux` 4/4, `test_rc37_fixes` 4/4, `test_regsafe` 84/84, pure-ASCII EN pool guard PASS, 0 EEPROM writes) · **`HESPERUS_EMU_PASS`** (2 emulator-only snapshot shims; Tab 2 default-OFF, 5-tab English/Chinese OSD, `S21`/`S22`/`S23` & `Restore All` PASS) · **`PENDING_CAPTURE`** (real-camera verification pending; conclusions not yet independently reviewed).

### What Changed (`RC31 → RC37`)
- **`B_RC31` / `B_RC31_EN`**: fixed ARRI LogC3 turn-OFF in the OSD (`__ps_desc_match_at` allows runtime `byte +2 ∈ {1,2,4}` on 16B-aligned Photo Style descriptors).
- **`RC31r`**: **wake stability & hook self-heal** — warm-reset stale BL auto-rewrite (`hook_on=2` with direct key-packet fallback), stops swallowing `BACK`/`Q` while OSD is open (no double-tap false triggers), immediate `WAKE_ARMED=1` on empty drain, 2-tick display commit guard, `M3_PLANE_LAST` tracking, and 4-state dirty-profile restore/reapply recovery.
- **`B_RC33`**: added **3 experimental 6:5 full-height video modes** (`S21 4.6K 1x1 30p`, `S22 2.3K 2x2 100p PAL`, `S23 1.5K 3x3 120p`; `15 → 18` profiles) and **PR #5 `gyro_ibis_logger` v1.7 coexistence** (`SCRATCH_MODE` relocated to `0x11E5B3000..0x11E5B4000`, zero overlap with gyro `0x11E5B6000..0x11E676000`).
- **`B_RC34`**: added a **dedicated 5th `GYRO` tab** under `QUALITY` (`VIDEO / QUALITY / GYRO / SETUP / SYSTEM`) with read-back-verified writes to `A:\S9GYRO.CFG`.
- **`B_RC35`**: UX redesign with `MODE=OFF` early clean exit (0 hooks, 0 code loaded), `BOOT SWITCH` ON/OFF toggle preserving selected mode, live `CLIPS REC` / `LOGS WRITTEN` counters, and dead RC5 flash code removal.
- **`B_RC36`**: anti-mismatch compatibility labels (`VIDEO (GCSV/IBIS OFF)` & `[GCSV]` / `[GCSV ONLY]` vs `GYRO (JSONL / GCSV)` — **0/13 custom video modes support native `.JSONL`**; only stock `6K 3:2 29.97/23.98p` and `4K UHD 23.98p` do).
- **`B_RC37` / `B_RC37_EN`**:
  - **Native downward frame-rate fix**: `0x11C973550` hook tracks read-only `*(u16*)0x10F81FBAC` (`M3_CARRIER_EE_ORIG`), disarming and falling through to stock as soon as the native Panasonic menu changes frame rate (while keeping `S21` pinned across transient `C+0x5928` writes).
  - **Default-OFF gyro stability**: ships `S9GYRO.CFG = MODE=OFF\r\n`; single-pass CFG parser defaults missing/short/invalid/`OFF` configs to 0 `CARD_INIT`, 0 hooks, and 0 code loaded.
  - **Pure-ASCII `B_RC37_EN` English UI pack** (0 non-ASCII bytes).

![B_RC37_EN English UI Verification](03_osd_firmware_pack/previews/RC37_EN_verify.png)

## Quick Start (`B_RC37_EN` / `B_RC37`)

1. Ensure the camera runs **FW 0210** with the **State 8** base installed (`01_state8_base/` on PC, or [`05_android_base_flasher/`](05_android_base_flasher/README.md) on Android via USB OTG).
2. Extract **one** archive: `03_osd_firmware_pack/S9_0210_B_RC37_EN.zip` (English) **or** `03_osd_firmware_pack/S9_0210_B_RC37.zip` (Chinese).
3. Copy all **6 files** (`S9AUTO.BIN`, `S9CORE.BIN`, `S9MOD.PKG`, `S9MOD.CFG`, `S9GYRO.DAT`, `S9GYRO.CFG`) to the SD card root. Do **not** mix with standalone `prores_alli`, `sd_playback_fix/S9AUTO.BIN`, standalone `gyro_ibis_logger/S9AUTO.BIN`, or legacy `S9MOD.TXT` packs.
4. Power off, **remove the battery for 30 seconds**, reinstall, and boot normally.
5. **Default wake**: press **`BACK + Q`** together (also supports `Q`, `2xBACK`, `2xQ` under `SETUP → WAKE KEY`).
   - 5 tabs: `VIDEO` (13 modes + `RESTORE ALL STOCK`) · `QUALITY` (`S0B` ProRes/All-I, `S1` Zero-NR, `S18` 14-bit RAW, `ARRI LogC3 K1`, `ARRI LogC3 SOFT`) · `GYRO` (default `OFF`, switch ON + pick mode + reboot to enable) · `SETUP` · `SYSTEM`.
6. **Rollback**: delete the 6 SD-card files → remove the battery for 30 seconds → boot normally. To revert Flash to stock State 0, use menu `[6]` of `S9_一键刷入工具.bat`.

## Components Summary

| Directory | Purpose | Status |
| --- | --- | --- |
| `01_state8_base/` | Persistent State 8 flash base (one-time 8-step install, full rollback to State 0) | Offline 270/270 + 62/62; deployed on real body |
| `02_sd_autostart_packs/prores_alli/` | Two-file SD autostart pack (`S9AUTO.BIN` + `S9PRMR.DAT`) unlocking ProRes & 43 All-Intra modes | Offline 11/11 rehearsal |
| `02_sd_autostart_packs/sd_playback_fix/` | Single-file SD autostart pack (`S9AUTO.BIN`, `1,896 B`) fixing V60 / SanDisk 180M playback stalls (`@JimiZhou`, PR #2) | **Real-device verified 2026-12-20** |
| `02_sd_autostart_packs/gyro_ibis_logger/` | Standalone gyro + IBIS logger pack (`S9AUTO.BIN` `1,384 B` + `S9GYRO.DAT` `33,280 B` + `S9GYRO.CFG`; `@yshui1`, PR #5) | `6K30` (1.3), `6KOG` (1.5), `6K65` (1.7) **camera-tested**; also co-packaged with `B_RC37` (default `OFF`) |
| `03_osd_firmware_pack/` | Universal 5-tab multi-language OSD (`B_RC37_EN` / `B_RC37`, 18 profiles + gyro coexistence) + fallbacks | **Unicorn + Hesperus v0.8.1 PASS**; real-camera `PENDING_CAPTURE` |
| `04_osd_developer_docs/` | 12 mirrored upstream manuals (2026-12-16 baseline) | Reference mirror |
| `05_android_base_flasher/` | Standalone Android USB OTG base flasher & RAM `0x9340` serial switch (`v2.2.0`, Material Design 3, Bilingual CN/EN + source) | Offline build & payload SHA-256 verified; real-phone OTG ongoing |

## Hard Safety Boundaries
- Never write the EEPROM forbidden range `0x10F810000..0x10F9163FF`.
- Never overwrite the stock wrapper control block `0x11E5AAA00` or Service Mode non-zero range `0x11E5B4000..0x11E5B6000`.
- Verify `DC-S9 / FW 0210` and all preflight fingerprints before writing; abort with zero writes on mismatch.

## Contributors & Acknowledgements

| Contributor / Project | Merged Work & Reference | Notes |
| --- | --- | --- |
| **`@yshui1`** | [`PR #5`](https://github.com/wlxz-v/latent-venus/pull/5) (merged at `c4a8bfa`; upstream [`lumix-s9-mod`](https://github.com/wlxz-v/lumix-s9-mod) `feat/gyro-ibis-logger` @ `c0e9943`, MIT) | Authored `02_sd_autostart_packs/gyro_ibis_logger/` v1.7 (`CHECK`/`6K30` 1.3, `6KOG` 1.5, `6K65` 1.7 camera-tested). `B_RC33–B_RC37` / `B_RC37_EN` bundle `S9GYRO.DAT` byte-exact with isolated RAM and default `MODE=OFF` |
| **`@blink1xxxx1`** | [`lumix-s9-mod` PR #4](https://github.com/wlxz-v/lumix-s9-mod/pull/4) (head `eed6470`, split from `still_master_leica_v2_1.json`) | Authored **true 14-bit RAW photo readout** (`S14_raw14bit_photo`, 4 qwords, real-camera `PASS_SENSOR_PATH_14BIT` 2026-12-15); bundled in `S9MOD.PKG` as `S18` (`0x0112`, `QUALITY → RAW14bit`) |
| **`@JimiZhou`** | [`PR #2`](https://github.com/wlxz-v/latent-venus/pull/2) (`5745124`, merged by **`@scope-mobile`** at `4fd6f1d`) | Authored `02_sd_autostart_packs/sd_playback_fix/` (`S9AUTO.BIN`, `1,896 B`), eliminating V60 / SanDisk 180M playback stalls and enabling boot-time UHS-II for V60 |
| **`hesperus-emulator`** | [`hesperus-project/hesperus-emulator`](https://github.com/hesperus-project/hesperus-emulator) (`GPL-3.0-or-later`, used at `v0.8.1`) | Special thanks to `hesperus-project` for the open-source Rust LUMIX DC-S9 hardware-level emulator (3-core RTOS + 1-core Linux 4.19). Used for `sd_playback_fix` cold-boot testing and `B_RC33–B_RC37` / `B_RC37_EN` verification (including catching the `S21` transient `C+0x5928` false-disarm bug during `B_RC37` QA). This repository only cites/invokes it externally and ships none of its source or binaries |
| **`@wlxz-v`** | Project maintainer | State 8 persistent base, `prores_alli`, `B_RC26–B_RC37` / `B_RC37_EN` (6:5 full-height modes, dedicated `GYRO` tab, `RC31r` wake self-heal, `RC37` downward-fps fix & default-OFF guard), and Android Base Flasher `v2.2.0` |

## Portability
No absolute paths are used anywhere in this repository. All links and commands are relative to the repository root.
