# Latent Venus — LUMIX DC-S9 (FW 0210) · State 8 Base + SD Autostart Packs + Universal Multi-Language OSD Menu

[中文总览 (README.md)](README.md) · **English Edition** · [B_RC26 Release Notes](03_osd_firmware_pack/RELEASE_NOTES_B_RC26_EN.md)

![Latent Venus B_RC26 Hero Banner](03_osd_firmware_pack/previews/promo_en_16x9.png)

> **Latent Venus** is a LUMIX DC-S9 (FW 0210) / Venus Engine firmware research project. The name comes from the photographic **latent image** — capabilities already present inside the camera, waiting to be developed.

> **Sibling project**: [lumix-s9-mod](https://github.com/wlxz-v/lumix-s9-mod) focuses on **100% RAM-only runtime firmware modulation** (ProRes / All-Intra unlocks, true 0% noise reduction and sharpening, custom sensor readout modes). **latent-venus** provides the **persistent State 8 flash base**, **standalone SD-card autostart packs** (`prores_alli` and `sd_playback_fix`), and the **universal multi-language extended OSD firmware pack** (`B_RC26`, pick English or Chinese language pack).

## Latest Release: `B_RC26` — Universal Multi-Language OSD Menu

Pick **one** language archive and copy its 4 files (`S9AUTO.BIN`, `S9CORE.BIN`, `S9MOD.PKG`, `S9MOD.CFG`) to the SD card root:

| Language Pack | Archive | `S9CORE.BIN` | Zip SHA-256 |
| --- | --- | ---: | --- |
| **English UI** | [`03_osd_firmware_pack/S9_0210_B_RC26_EN.zip`](03_osd_firmware_pack/S9_0210_B_RC26_EN.zip) (`37,689 B`) | `53,204 B` (`44 B` soft / `12,332 B` hard free) | `22291a801a8798b928a880d5c189a9d886430c34d9be552edfd8925176cd3895` |
| **Chinese UI** | [`03_osd_firmware_pack/S9_0210_B_RC26.zip`](03_osd_firmware_pack/S9_0210_B_RC26.zip) (`37,572 B`) | `53,232 B` (`16 B` soft / `12,304 B` hard free) | `738ed165d66a2a6bff5fc04a6129eec206ff92e051c2f0270baaeb80fa72fda5` |

- **Full notes**: [`03_osd_firmware_pack/RELEASE_NOTES_B_RC26_EN.md`](03_osd_firmware_pack/RELEASE_NOTES_B_RC26_EN.md)
- **Status**: **Offline verified (Unicorn A64 emulation + static checks PASS); on-camera verification pending**
- **English UI edition** compiles a 100% pure-ASCII string pool (enforced by a build-time zero-CJK guard) — every tab, header, badge, footer hint, status label (`READY`/`ERROR`, `ST ` prefix), setup option, and system item is in English.

![B_RC26 English UI Verification](03_osd_firmware_pack/previews/RC26_EN_verify.png)

| What's New in `B_RC26` | Details |
| --- | --- |
| **Option B Footer `W/P/S` Capsule** | Color-coded wake/plane/recovery indicator (`x=578..814, y=591..622`) replacing RC24's invisible `1×1` dots; auto-hidden in hex mode |
| **Compact Status Default** | Defaults to `READY` / `ERROR` (EN) or `状态正常` / `状态异常` (CN), true red `#D81E28` on error, retained on confirm/running footers; toggleable to hex (`ST ` / `状态 `) |
| **New `2xQ` Double-Tap Wake Mode** | 1st `Q` enters native QMenu; 2nd `Q` within 420 ms swallows `Q` across all 5 slots and enters the custom OSD menu (4 modes total) |
| **Hardened SD Playback Fix** | Integrated non-blocking cold-boot CPU3 Linux `sdd.ko` + `dfs` patches + UHS-II `IPC 0x50(1)+(0)` pre-upgrade with release retry; no `POINTER=LOADER_SUB`, no 96 B report, EEPROM isolated |
| **Curated 14-Profile Catalog** | 11 video modes (auto PAL/NTSC/24Hz carrier selection; S2 6K 3:2 fixed) + `S0B` ProRes/All-I + `S1` zero-NR + `S18` 14-bit RAW |
| **Compact Core** | `S9CORE.BIN` = `53,204 B` (EN) / `53,232 B` (CN); zero Flash / EEPROM writes |

> The previous 2026-12-16 Chinese-only baseline (`03_osd_firmware_pack/S9MOD_OSD_最新固件包.zip`, `S9MOD.TXT`, Config A/B, owner-confirmed on-camera 2026-12-16) is preserved untouched alongside `B_RC26`.

## `B_RC26` OSD Usage & Controls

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
- **Status codes & `W/P/S` capsule legend**: `W` (0–3 wake gate), `P` (0–7 plane state when `W==2`), `S` (0–2 recovery sent when `W==2`); full code table in [`03_osd_firmware_pack/README.md`](03_osd_firmware_pack/README.md) and [`RELEASE_NOTES_B_RC26_EN.md`](03_osd_firmware_pack/RELEASE_NOTES_B_RC26_EN.md).

## Components Summary

| Directory | Purpose | Status |
| --- | --- | --- |
| `01_state8_base/` | Persistent State 8 flash base (one-time 8-step install, full rollback to State 0) | Offline 270/270 + 62/62; deployed on real body |
| `02_sd_autostart_packs/prores_alli/` | Two-file SD autostart pack (`S9AUTO.BIN` + `S9PRMR.DAT`) unlocking ProRes & 43 All-Intra modes | Offline 11/11 rehearsal |
| `02_sd_autostart_packs/sd_playback_fix/` | Single-file SD autostart pack (`S9AUTO.BIN`, `1,896 B`) fixing V60 / SanDisk 180M playback stalls | **Real-device verified 2026-12-20** |
| `02_sd_autostart_packs/gyro_ibis_logger/` | SD autostart pack (`S9AUTO.BIN` + `S9GYRO.DAT` + `S9GYRO.CFG`) installing the gyro + IBIS logger for Gyroflow; not combinable with the other packs or the OSD | Memory check and `6K30` **camera-tested 2026-12-22** with 1.3; other modes, and version 1.4 with `4KOG60` (4K open gate 59.94p), offline tests only |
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
│   ├── RELEASE_NOTES_B_RC26_EN.md         Detailed English release notes for B_RC26
│   ├── S9_0210_B_RC26_EN.zip              Latest B_RC26 English UI pack (pure-ASCII, offline verified)
│   ├── S9_0210_B_RC26_EN.json             SHA-256 manifest for B_RC26_EN (EN)
│   ├── S9_0210_B_RC26.zip                 Latest B_RC26 Chinese UI pack (offline verified)
│   ├── S9_0210_B_RC26.json                SHA-256 manifest for B_RC26 (CN)
│   ├── previews/                          Promo posters & real Unicorn OSD screenshots (EN / CN)
│   └── S9MOD_OSD_最新固件包.zip           Legacy 2026-12-16 Chinese baseline (bytes unchanged)
└── 04_osd_developer_docs/                 12 developer docs (2026-12-16 baseline mirror)
```

## Quick Start

1. **One-click launcher (State 8 base & `prores_alli` deployment)**:
   ```bat
   "./S9_一键刷入工具.bat" --selftest --lang en
   ```
2. **Deploy `B_RC26` manually** (pick **one** language archive):
   - Extract `03_osd_firmware_pack/S9_0210_B_RC26_EN.zip` (English UI) **or** `03_osd_firmware_pack/S9_0210_B_RC26.zip` (Chinese UI).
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
