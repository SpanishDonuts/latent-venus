# Latent Venus — LUMIX DC-S9 (FW 0210) · State 8 Base + SD Autostart Packs + Extended OSD Menu

[中文总览 (README.md)](README.md) · **English Edition** · [B_RC26 Release Notes](03_osd_firmware_pack/RELEASE_NOTES_B_RC26_EN.md)

![Latent Venus B_RC26 Hero Banner](03_osd_firmware_pack/previews/promo_en_16x9.png)

> **Latent Venus** is a LUMIX DC-S9 (FW 0210) / Venus Engine firmware research project. The name comes from the photographic **latent image** — capabilities already present inside the camera, waiting to be developed.

> **Sibling project**: [lumix-s9-mod](https://github.com/wlxz-v/lumix-s9-mod) focuses on **100% RAM-only runtime firmware modulation** (ProRes / All-Intra unlocks, true 0% noise reduction and sharpening, custom sensor readout modes). **latent-venus** provides the **persistent State 8 flash base**, **SD-card autostart packs**, and the **latest extended OSD firmware packages** (`B_RC26` and the 2026-12-16 baseline).

## Latest Release: `B_RC26` (`S9_0210_B_RC26.zip`)

- **Archive**: [`03_osd_firmware_pack/S9_0210_B_RC26.zip`](03_osd_firmware_pack/S9_0210_B_RC26.zip) (`SHA-256: 738ed165d66a2a6bff5fc04a6129eec206ff92e051c2f0270baaeb80fa72fda5`)
- **Full notes**: [`03_osd_firmware_pack/RELEASE_NOTES_B_RC26_EN.md`](03_osd_firmware_pack/RELEASE_NOTES_B_RC26_EN.md)
- **Status**: **Offline verified (16/16 SD-fix + 5/5 event regressions + `2xQ` + layout PASS); on-camera verification pending**

| What's New in `B_RC26` | Details |
| --- | --- |
| **Option B Footer `W/P/S` Capsule** | Color-coded wake/plane/recovery indicator (`x=578..814, y=591..622`) replacing RC24's invisible `1×1` dots; auto-hidden in hex mode |
| **Compact Status Default** | Defaults to `状态正常` (white) / `状态异常` (true red `#D81E28`), retained on confirm/running footers; toggleable to hex |
| **New `2xQ` Double-Tap Wake Mode** | 1st `Q` enters native QMenu; 2nd `Q` within 420 ms swallows `Q` across all 5 slots and enters custom OBS |
| **Hardened SD Playback Fix** | Non-blocking cold-boot CPU3 Linux `sdd.ko` + `dfs` patches + UHS-II `IPC 0x50(1)+(0)` pre-upgrade with release retry; no `POINTER=LOADER_SUB`, no 96 B report, EEPROM isolated |
| **Video & Quality Unlocks** | 11 video modes (auto PAL/NTSC/24Hz carrier selection; S2 6K 3:2 fixed) + `S0B` ProRes/All-I + `S1` zero-NR + `S18` 14-bit RAW |
| **Compact Core** | `S9CORE.BIN` = `53,232 B` (`16 B` soft headroom, `12,304 B` hard headroom); zero Flash / EEPROM writes |

> The previous 2026-12-16 real-device-verified release (`03_osd_firmware_pack/S9MOD_OSD_最新固件包.zip`) is preserved untouched alongside `B_RC26`.

## Repository Layout

```text
latent-venus/
├── README.md                              Main overview (Chinese + English)
├── README_EN.md                           Standalone English overview (this file)
├── S9_一键刷入工具.bat                     Pure-ASCII Windows launcher (bilingual UI)
├── 01_state8_base/                        Persistent State 8 flash base (all deps included)
├── 02_sd_autostart_packs/
│   ├── prores_alli/                       ProRes + All-Intra two-file autostart pack
│   └── sd_playback_fix/                   Standalone SD playback fix pack (single S9AUTO.BIN)
├── 03_osd_firmware_pack/
│   ├── README.md                          Bilingual index & checksums (B_RC26 + 2026-12-16)
│   ├── RELEASE_NOTES_B_RC26_EN.md         Detailed English release notes for B_RC26
│   ├── S9_0210_B_RC26.zip                 Latest B_RC26 firmware pack (offline verified)
│   ├── S9_0210_B_RC26.json                SHA-256 manifest for B_RC26
│   ├── previews/                          Promo posters & real Unicorn OSD screenshots
│   └── S9MOD_OSD_最新固件包.zip           Previous 2026-12-16 archive (bytes unchanged)
└── 04_osd_developer_docs/                 12 developer docs (4 bilingual core + 8 manuals)
```

## Quick Start

1. **One-click launcher (State 8 base & `prores_alli` deployment)**:
   ```bat
   "./S9_一键刷入工具.bat" --selftest --lang en
   ```
2. **Deploy `B_RC26` manually**:
   - Extract `03_osd_firmware_pack/S9_0210_B_RC26.zip`.
   - Copy all 4 files (`S9AUTO.BIN`, `S9CORE.BIN`, `S9MOD.PKG`, `S9MOD.CFG`) to the SD card root.
   - **Do not** mix with `prores_alli` or standalone `sd_playback_fix/S9AUTO.BIN`.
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
