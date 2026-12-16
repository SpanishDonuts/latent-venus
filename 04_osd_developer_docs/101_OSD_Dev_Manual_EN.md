# 101 · lumix-s9-end OSD Firmware Developer Manual

> **Maintenance baseline: 2026-12-16.** This is the developer manual for `D:\DSH\work\lumix-s9-end` (a full-project retrospective). It gathers the experience scattered across docs 95/93/100/96/94 and `history/` into one readable, actionable engineering document. All numbers are as measured on 2026-12-16; the precedence of truth remains **current source & tests > current build artifacts > this manual and other docs**.
>
> **Bilingual note:** This is the English edition of [`101_OSD固件开发者手册.md`](101_OSD固件开发者手册.md). Both editions carry the same technical content.

---

## 0. One-Page Summary

| Item | Value |
| --- | --- |
| Target body | Panasonic DC-S9 (`MC8259`, FW `0210`, `firmwareInfo = 1002250814038c130000`) |
| Core artifacts | `S9AUTO.BIN` (Stage-1, 1148 B) + `S9CORE.BIN` (Stage-2 + embedded S9OSD, 43588 B) + `S9MOD.PKG` (50440 B, 17 Profiles / 2,960 ops) + `S9MOD.TXT` (606 B) |
| Two card configs | A `build/card/` (`--osd 0`, background patches only); B `build/card_osd/` (`--osd 1`, Chinese OSD enabled); 4 files each, 95,782 B |
| OSD data flow | `data/osd_ui.json` → `osd_config` validation → `osd_spec` compile tables → `osdrender.py` (host mirror) / `codex_core.py`+`codex_osd.py` (in-camera). No JSON is read at runtime |
| Current OSD size | 960×640 four-tab multi-level menu; 109 text strings / 204 required chars / 218 glyphs (26×26); `osd-check` 0 errors 0 warnings |
| Quality gates | `osd-check`, `osd-preview --check`, 66 `tests/test_*.py` suites, `ready_check`, `audit_matrix --check`, `doc_sync_check` |
| Runtime boundary | RAM-only runtime modulation; writing EEPROM `0x10F810000..0x10F9163FF` is forbidden; the Flash State 8 base is already deployed (factory backup in `build/install_backup_state0/`) |
| Single CLI | `python -X utf8 s9.py <subcommand>` (34 subcommands); full regression `run_all.py` (26.7 min) |

In one sentence: **this is a firmware UI factory — declarative configuration + compile-time binary tables + byte-exact equivalence between host and in-camera renderers + layered offline gates — and at runtime only pure-RAM modules run.**

---

## 1. Positioning and Hard Rules

### 1.1 Positioning

The project runs self-written modules on the DC-S9: a self-developed Stage-1/Stage-2 boot chain and patch engine, measured video modes and image-quality enhancement profiles, native ProRes/All-I menu unlock (`S0b_fw`), and a self-developed Chinese multi-level OSD. **No reference menu is reproduced, no third-party binary or card file is copied**; every feature must have data, implementation, tests and acceptance evidence in this repository.

### 1.2 Six Hard Rules

1. **RAM-only**: no runtime patch writes Flash / eMMC / EEPROM. `0x10F810000..0x10F9163FF` is the EEPROM forbidden zone (a write is irreversible); the RAM writable window is `0x10F926000..0x120000000`. Unplug / pull the battery = 100 % factory.
2. **Firmware must be 0210**: MD5 fingerprints live in `firmware_fingerprints` in `data/` (P05 `a0f7e22f…`, P06 `048533a3…`, P09 `2a328565…`); any mismatch means stop.
3. **Offline first**: every default command in the repository is offline and read-only; writing Flash, SD `--apply`, serial or live-device operations require explicit human confirmation.
4. **All off by default**: `BOOT_DEFAULT_PROFILES = ()` — nothing auto-applies and no menu pops up at boot; the OSD choice is written to `A:\S9MOD.CFG`, restored on reboot; three wake hotkeys (press Q / long-press Delete / long-press DISP, default Q).
5. **New ARM assembly may use only `a64sim.py` baseline instructions/addressings**; changing an entry point = replacing the 4-byte word at the hooked function's first instruction; if the predicate does not hold, `br` back to `hooked+4`. **Never edit the function body in place** (XPan's 14 hooks stay resident as evidence; in-place rewriting of 13 instructions / 22 qwords makes USB-CDC immediately report `WriteFile failed`).
6. **Docs follow facts**: documents carrying artifact sizes/hashes are checked by `tools/doc_sync_check.py`; canonical entries = `README.md`, `HANDOFF_AI.md`, `docs/95`.

### 1.3 Precedence of Truth and Entries

1. Current source and tests (`s9.py`, `kit/`, `tests/`)
2. Current build artifacts (`build/card*`, `data/osd_golden/`, `build/test_report.json`)
3. `README.md` / `HANDOFF_AI.md` / `docs/95` / this manual
4. Historical process docs (`docs/history/43..89`) — for tracing only; old sizes/hashes/counts are not current state

---

## 2. Architecture Overview

```text
SD card root (4 own files)
  S9AUTO.BIN   Stage-1: guards / reuses a 320 KB persistent pool, reads S9CORE with a four-way check, flushes cache and hands off
       │  dc civac/dsb + full-length dc cvau/ic ivau
       ▼
  S9CORE.BIN   Stage-2: waits for the P09 anchor → creates/wakes the worker → reads S9MOD.PKG
       ├─ per Profile/Operation pre-check → write → read-back → restore (warm-reboot idempotent)
       ├─ OSD (--osd 1): Layer 0 hold + P06 key hook + Render/Input state machine
       └─ persist A:\S9MOD.CFG
  S9MOD.PKG    own Profile and patch/relocate operations (binary contract)
  S9MOD.TXT    human-readable card manifest + per-file sha256
```

- **Stage-1** (`kit/s9mod/arm/src/codex_boot.py`, 604 lines): pool boundary check, `get_mpl` request, 4 KB alignment, `STAGE2_READ_MAX = 0x10000`, `MAX_LENGTH = 0xFFC0`, cache maintenance around DMA. Only 1148 B; high risk to touch.
- **Stage-2** (`kit/s9mod/arm/src/codex_core.py`, ~5220 lines): waits for the P09 prologue anchor `0x11F0ED7D0/0x11F0ED7D4`; worker state machine; OSD is just a submodule — with `--osd 0` the same `S9CORE` never calls OSD.
- **S9MOD.PKG** (`kit/s9mod/pkg.py`, 862 lines): 17 Profiles = 14 mutually exclusive video modes (`kind=2`) + 3 independent image-quality profiles (`kind=1`: `S0b_fw`, `S1` video-only 0% NR, `S18_RAW14BIT_PHOTO`). `S0b_fw` has 36 ops: 2 `OP_BULK_COPY` (2,240 B All-I extended menu table → `0x11E5B4000`; 80 B append-style ProRes format table → `0x11E5B5F00`) + 34 `OP_PATCH_U32`.
- **Constraints**: contract changes between `S9AUTO` and `S9CORE` (`STAGE2_READ_MAX`, `CB_OFF=0x10000`, `PKG_OFF=0x20000`, `POOL_BYTES=0x50000`, …) must pass the full-chain tests and update the docs.

### 2.1 Card Layout and `S9CORE` Size Budget

| Offset | Content |
| --- | --- |
| `0x0` | 64 B `S9A2` header |
| `0x0..` | code body (40,840 B → total 40,904 B; now 43,588 B) |
| `0x4784` | embedded `S9OSD` body (offset varies by version; use `s9.py osd-check` / `make` output) |
| `0x10000` | control block `CB_OFF` (hard limit) |

Budget gates (`osd_budget.check_limits`): `STAGE2_SOFT_MAX = 49,152` (48 KB soft limit); `hard_limit = CB_OFF = 0x10000`; `hard_body_limit = 0x10000 - 0x40`; `S9OSD` body offset ≤ `0xFFFF` (single `mov` limit). Measured (`s9.py make --check`): `S9CORE.BIN 43588 / 49152 B`, `S9OSD 25196 B`, headroom **5,564 B**.

> Lesson: the soft limit is an early warning of how much can still be added, not a target. Always read the `osd-check` budget line before touching text; exceeding the soft limit fails outright — no debate.

---

## 3. Code Map

### 3.1 Top Level

| Path | Responsibility | Size |
| --- | --- | ---: |
| `s9.py` | Single CLI entry, 34 subcommands (make / osd-* / pkg-* / rehearse / prepare / cardlayout / patchrun …) | 3431 lines |
| `run_all.py` | Full regression: 66 suites as separate subprocesses, auto-adds `PYTHONPATH=<root>`; `--only/--skip-heavy/--list/--report` | 258 lines |
| `data/osd_ui.json` | OSD single source of truth (`osd-ui/1`): screen/font/layout/theme/text/tabs/wake_key_options/ext_settings/system_items/profiles/frames/icons | 210 strings |
| `data/osd_cjk_font.json` | 26×26 glyphs (218 chars) | — |
| `data/osd_golden/` | `manifest.json` + four scene PNGs (video/image/extended/system) | — |
| `data/osd_budget_baseline.json` | Size-budget baseline (`osd-budget-baseline/1`) | — |
| `data/patch_inventory.json` / `verified_profiles.json` / `tier_plan.json` | Patch sites, verified profiles, tier plan | — |
| `build/` | Generated artifacts (do not hand-edit): `card/`, `card_osd/`, `pkg/`, `install_backup_state0/`, `evidence_packs/` | — |
| `archive/dev_scratch/` | One-off drafts for reference only; not part of build or tests | — |

### 3.2 `kit/s9mod/` by Responsibility

**Declarative OSD layer (low risk, seconds-level feedback)**

| Module | Lines | Responsibility |
| --- | ---: | --- |
| `osd_config.py` | 465 | Validate `data/osd_ui.json` (schema, bitfields, rects, string lengths, action whitelist) |
| `osd_spec.py` | 552 | Compile-time constants + `compile_binary_tables()` (9 tables) + typed exports |
| `osd_font.py` | 177 | Glyph coverage check, TTF baking (Pillow needed only for `--update`) |
| `osdrender.py` | 1120 | Host pixel-exact render mirror (`render_multilevel_menu`), four tabs, scrollbar, description bar |
| `osd_audit.py` | 248 | Static quality gate (missing glyphs/width/contrast/encoding budget/geometry) |
| `osd_studio.py` | 325 | Four-scene preview, golden, `--watch` fingerprint, `compare_frames()` diff localization |
| `osd_budget.py` | 176 | Size budget, `check_limits` / `assert_limits` |

**In-camera ARM layer (high risk)**

| Module | Lines | Responsibility |
| --- | ---: | --- |
| `arm/src/codex_core.py` | 5218 | Stage-2, patch worker, OSD state machine/draw/input, persistence |
| `arm/src/codex_osd.py` | 1068 | In-camera primitives `fill_rect` / `draw_text` + font table; `FONT_BYTES`, `CJK_COUNT`, … |
| `arm/src/codex_boot.py` | 604 | Stage-1 bootstrap |

**Card image / simulation / verification layer**

| Module | Lines | Responsibility |
| --- | ---: | --- |
| `pkg.py` | 862 | `S9MOD.PKG` format, Profile/op build & parse, label mapping |
| `card.py` | 1012 | Card module assembly/disassembly, label resolution, verification |
| `a64sim.py` | 898 | ARM64 register machine (baseline instruction set) |
| `bootrehearsal.py` | 2993 | Full-chain boot rehearsal (`s9.py rehearse --boot`) |
| `patchflow.py` / `patchrun.py` / `persist.py` / `flash.py` / `flashproxy.py` / `xfer.py` / `inmcu.py` | — | Patch plan/execution/persistence/transfer boundary |

**Tools (`tools/`)**

| Tool | Responsibility |
| --- | --- |
| `ready_check.py` | One-command pre-device offline gate (11 steps; tests skipped by default); `--list/--only/--with-tests/--json` |
| `audit_matrix.py` | Assertion/test coverage tracking matrix, generates `docs/48` and `data/audit_matrix.json` |
| `doc_sync_check.py` | Verifies the three canonical entries contain all artifact sha256s + relative links (`HASH_DOCS = README.md, HANDOFF_AI.md, docs/95`) |
| `patch_audit.py` | Generates `docs/49`, `docs/49a` and the read-only checklist |
| `evidence_pack.py` | Freezes an evidence pack in one shot (two card images + `osd_ui.json` + four previews + test report + manifest sha256) |
| `hotplug_demo.py` | Offline Profile add/remove demo (`--without`) |
| `_422_tables.py` | Default data source for `menu.load_tables()`, **must stay in `tools/`** (archiving it once broke `test_menu.py` with `MenuError: 找不到 4:2:2 兄弟表`) |

---

## 4. Declarative OSD: `data/osd_ui.json` as the Center

### 4.1 Structure (measured)

```text
screen  {width:960, height:640, stride:3840, pixel_fmt:21, scale:3, background:0xFF000000}
font    ascii {glyph_w:5, glyph_h:7, advance:6, first_code:32, last_code:127}
        cjk   {w:26, h:26, advance:27, bytes:104}
layout  panel{x:8,y:8,w:944,h:624} line_h:72 header_h:54 footer_h:48 sidebar_w:208
        tab{x:16,w:188,y0:76,h:58,step:70} page_size:6
        list{x:232,w:704,y0:80,text_x:252,first_row_y:80,row_text_dy:24,...}
        cursor{x:232,w:704,h:60,y_off:6} badge{x:808,w:108,h:34,y_off:19}
        scroll{x:936,y:80,w:4,h:432} desc{x:232,y:520,w:704,h:54,...}
theme   background/panel/panel_solid/panel_trans/header/sidebar/divider/row_line/tab_sub/
        text/cursor/active/status/title/muted/desc_bg/desc_text
text    title/active_tag/stock_tag/wake_tag/restore_label/footer_hint/muted_value/tag_on/
        tag_off/tag_enabled/status_ok/status_bad/status_prefix/video_restore_label/
        video_restore_desc/system_disclaimer
tabs    4 items: label/title/desc (Video Modes / Image Quality / Extended Settings / System Management)
wake_key_options  ["按Q键","长按删除","长按DISP"]
ext_settings 6 items: overlay(shift0 mask3)/status_mode(shift2 mask1)/wake_key(shift4 mask7)/
        boot_apply(shift3 mask1)/safe_guard(readonly)/fw_anchor(readonly)
system_items 5 items (table below)
profiles  17 items: id/pkg_label/name/short/desc (overrides in-camera Chinese name; does not change S9MOD.PKG)
frames    18 rects (x,y,w,h,color)    icons 16 rects (tab,dx,dy,w,h)
```

**System tab 5 items (fixed order)**: `一键还原原厂 >` (restore all), `关闭扩展菜单 >` (close the extended menu), `目标固件版本 0210`, `已加载配置数` (loaded profile count), `免责声明 >` (disclaimer, read-only; the description bar shows "开源项目 作者 WLXZ-V 严禁商用 使用风险自担").

> **Truth about "loaded profile count"**: the JSON `value: "18"` is only a static table entry; both renderers **ignore it and compute the live count** — `osdrender.py:796` uses `len(mode_labels)+len(indep_labels)`, and `codex_core.py` in `__md_sys_cnt` uses `M3_MODE_COUNT + M3_INDEP_COUNT`. So the JSON number must match the actual profile count of 17 — the 18 shown on the row is 17 profiles + 1 one-key restore row — otherwise the static table misleads reviewers.

### 4.2 Compilation and Dual-Renderer Equivalence

```text
data/osd_ui.json ──osd_config.load/validate──▶ UI_CFG
      └─osd_spec.compile_binary_tables()──▶ 9 binary tables (str_pool 1840, ui_offs 28,
            tab_meta 24, ext_meta 72, ext_val_offs 24, sys_meta 32, prof_meta 136,
            frame_rects 216, icon_rects 64; 2436 B total)
                ├─ host osdrender.py   ↔  in-camera codex_osd.py + codex_core.py
                └─ must be pixel-exact / byte-exact (main assertion of test_osd_render.py)
```

- In `codex_core.py` the tables are injected as `OSD_TABLES[...]` byte strings (`SYS_META_BYTES`, etc.); at runtime offsets are read from the pool with `ldrh` then `__md_pool_str`.
- New field/action/table → change `osd_config` (whitelist & validation), `osd_spec` (compile), `osdrender` (host), `codex_core`/`codex_osd` (in-camera) together, then run the three-layer golden check + `test_osd_render.py`.
- **Color conventions**: system rows 0/1/4 muted, row 2 status color (firmware version), row 3 status color (profile count); extended read-only items muted; the selected video row uses the red `cursor` color.

---

## 5. Host / In-Camera OSD Rendering (`osdrender.py` ↔ `codex_osd.py`)

- **Primitives**: `fill_rect(x,y,w,h,argb,clip)`, `draw_text(fb,x,y,text,argb,scale,clip)`, `draw_text_clip`; all text is right-aligned to `ROW_RIGHT_X` after `osd_spec.text_width(text, scale)`.
- **Encoding**: OSD-ENC two-byte index; ASCII 5×7 + Chinese 26×26 (advance 27); single string capped at 95 B.
- **Four tabs**: `page_size=6`, `tab.step=70`, `cursor.h=60 y_off=6`, `badge{x:808,w:108,h:34,y_off:19}`, scrollbar `x:936,y:80,w:4,h:432`.
- **In-camera primitive register discipline**: `fill_rect`/`draw_text` in `codex_osd.py` read/write multiple registers and save them on the stack (`FR_FRAME = FR_SAVE_OFF + 0x90 = 0xD0`, `DT_FRAME = DT_SAVE_OFF + 0x90 = 0x120`); callers must honour the stack-frame contract. After changing them run `test_core.py` unwind simulation first.
- **Colors**: `MUTED_ARGB`, `STATUS_ARGB`, `TEXT_ARGB`, `CURSOR_ARGB`, `ACTIVE_ARGB` are compile-time constants derived via `osd_spec` theme conversion; never hard-code literals inside render functions.
- **State block offsets** (`codex_core.py` M3 state): `M3_FB_SLOT=0x300`, `M3_ROWCOUNT=0x308`, `M3_CONFLICT=0x30C`, `M3_LEVEL=0x310`, `M3_TAB=0x314`, `M3_ITEM_CURSOR=0x318`, `M3_EXT_FLAGS=0x31C`, `M3_INDEP_MASK=0x320`, `M3_MODE_COUNT=0x324`, `M3_INDEP_COUNT=0x328`, `M3_WAKE_KEY=0x32C`; `M3_AREA_OFF=0x18000`.

---

## 6. State Machine, Input, Persistence

- **Events**: `EV_OPEN=1, EV_DOWN=2, EV_UP=3, EV_SET=4, EV_CLOSE=5, EV_LEFT=6, EV_RIGHT=7`; `EV_KIND_MASK=0xFF`, `EV_ROW_SHIFT=8`, `EV_ROW_CURSOR=0xFFFF`, `EV_NONE=0xFFFFFFFF`.
- **Wake**: P06 `0x11C9E6D90` key hook dedicated to swallowing Q / long-press detection; long-press timing is counted by the worker; `wake_key` lives in `ext_flags` bits 4..6 (the system-tab action order is fixed at 4 implemented actions, the 3rd being `wake_key`).
- **Layer 0**: 5 public entries `LAYER_ENABLE/CONFIG/SET_ATTR/SET_BUFFER/GET_ATTR` (`0x11C75B3C0 / 0x11C75AE40 / 0x11C7598C0 / 0x11C759CE0 / 0x11C75B0F0`), FB uncached alias `FB+0x3_0000_0000` (`OSD_DMA_ALIAS = 0x300000000`), `OSD_FB_WIDTH=960, HEIGHT=640, STRIDE=0xF00, FMT=0x15, BYTES=0x258000, ALLOC=0x25_9000`, `OSD_POOL_BYTES=0x2A0000`; keep-alive guard `0x11E7F341C` (P07=KEEP).
- **Persistence**: `A:\S9MOD.CFG`; when `persist` reads a corrupt/mismatched-version file it falls back to defaults-off and sets a status word. Persistence writes must never enter the EEPROM zone.
- **Status words**: `ST_OK=0x53396F00`, `ST_INIT=0x53396F01`, `ST_BAD_BASE=0x53396F02`, `ST_LAYOUT=0x53396F03`, `ST_SPAWN=0x53396F04`, `ST_STA=0x53396F05`, `ST_P09_TIMEOUT=0x53396F06`, `ST_PKG_CARD=0x53396F07`, `ST_PKG_HEADER=0x53396F08`, `ST_PKG_FNV=0x53396F09`, `ST_PKG_SHORT=0x53396F0A`, `ST_PRECHECK=0x53396F0B`, `ST_RANGE=0x53396F0C`, `ST_VERIFY=0x53396F0D`, `ST_BAD_OPCODE=0x53396F0E`, `ST_M3_STUB=0x53396F0F`, `ST_CB_LOST=0x53396F10`, `ST_M3_ROWS=0x53396F11`, `ST_M3_NO_OSD=0x53396F12`, `ST_M3_NO_EVQ=0x53396F13`, `ST_M3_FB_ALLOC=0x53396F14`, `ST_M3_FB_ALIGN=0x53396F15`, `ST_M3_FB_RANGE=0x53396F16`, `ST_M3_FB_POOL=0x53396F17`, `ST_M3_FB_SMALL=0x53396F18`, `ST_M3_OK=0x53396F19`, `ST_M3_RESTORE=0x53396F1A`, `ST_M3_SCRATCH=0x53396F1B`, `ST_M3_STOCK=0x53396F1C`, `ST_M3_PRECHECK=0x53396F1D`, `ST_M3_APPLY=0x53396F1E`, `ST_M3_ROW=0x53396F1F`, `ST_M3_CLOSED=0x53396F20`. **On failure read the status word first.**
- **OSD refresh**: `OSD_REFRESH_VA=0x11C968380`, callback `0x11C755F90`; warm-reboot idempotency: recognize our existing hook / already-applied sites / P07=KEEP.

---

## 7. Patch Data and Profiles

- **Profile kinds**: `kind=2` mutually exclusive video mode (switching to a new profile must first reverse-restore the old profile's sites; `active_mode_id` is unique); `kind=1` independent enhancement (`active_mode_id` unchanged).
- **Op execution**: each op pre-checks original value / address conflict / scratch → writes → reads back to confirm → restores in reverse order; executable-segment writes are followed by `ic_iallu`; the conflict gate and address gate live in `codex_core.py` / `patchrun.py` and are **not options the UI can bypass**.
- **Where to change a Profile**: `data/patch_inventory.json` (site & data baseline), `data/verified_profiles.json` / `patch_baseline.json`, `data/tier_plan.json`, `pkg.py` default build logic, `profiles` Chinese names in `data/osd_ui.json`. After a change rerun `test_pkg.py`, `test_core.py`, `test_m3_state.py`, `test_bootrehearsal.py`, `ready_check.py`.
- **Hot-plug**: `pkg-build --without ...` offline add/remove Profile works; runtime / real-device return-to-card is **unverified** (see `docs/99`).
- **Historical lesson**: in `88_上机第一轮实测` node 3 was misjudged — the patch landing point is `core.HOOK_CHAIN.hook = 0x11CA5E4C4`, not `hook - 4`; `HOOK_ORIGINAL_BYTES = d3e9ff97b6320394` are the 8 bytes starting at the landing point. **Always take addresses from `core.py` constants, never compute by hand.**

---

## 8. Quality Gates and Common Commands (full table in the SOP)

```powershell
Set-Location D:\DSH\work\lumix-s9-end

# Three commands to start the day
python -X utf8 s9.py make --check
python -X utf8 s9.py osd-check --json
python -X utf8 tools/doc_sync_check.py

# OSD changes
python -X utf8 s9.py osd-check --json
python -X utf8 s9.py osd-preview --out build --json          # four PNGs
python -X utf8 s9.py osd-preview --watch --tab all --out build
python -X utf8 s9.py osd-preview --check --json              # three-layer golden comparison
python -X utf8 s9.py osd-preview --update-golden --json      # only after intentional visual changes
python -X utf8 s9.py osd-font --update --prune --json        # new Chinese glyphs
python -X utf8 tests/test_osd_studio.py                      # 51 items
python -X utf8 tests/test_osd_render.py                      # 370 items

# Rendering / state machine / assembly changes
python -X utf8 tests/test_m3_state.py
python -X utf8 tests/test_core.py
python -X utf8 tests/test_bootrehearsal.py                   # run last (rewrites m3_osd_preview.png)

# Rebuild + doc sync + gates
python -X utf8 s9.py make --osd 0
python -X utf8 s9.py make --osd 1 --output build/card_osd
python -X utf8 tools/doc_sync_check.py
python -X utf8 tools/audit_matrix.py --check
python -X utf8 tools/ready_check.py --json
```

**Measured timings** (2026-12-16, Python 3.14): `osd-check` 1.81 s; `osd-preview` 4.26 s; `make --osd 1` 2.04 s; `make --check` 2.28 s; `doc_sync_check` <1 s; `run_all.py` 26.7 min (66 suites; 3 of them take 85 %: `test_core.py` 817.6 s, `test_m3_state.py` 301.9 s, `test_bootrehearsal.py` 240.7 s). Presentation-only changes need only the two OSD suites; assembly changes need the slow suites; full runs only at stage close.

**`osd-check` output fields**: `ok / exit / texts_checked / required_chars / glyph_count / missing_glyphs / contrast / margins / tables / budget / steps / errors / warnings`. Current: ok=true, 109 strings, 204 required chars, 218 glyphs, 0 errors 0 warnings.

---

## 9. Build and Artifacts

- `s9.py make --osd 0` → `build/card/`; `--osd 1 --output build/card_osd` → `build/card_osd/`. The two configs differ only in `S9MOD.PKG` header `flags bit0` (`osd_enable`) and the `S9MOD.TXT` manifest; `S9AUTO` and `S9CORE` are byte-identical.
- **After editing `data/osd_ui.json` or the font, `make` does not recompile `S9CORE` automatically** — you must run `make` explicitly; `make --check` will FAIL and tell you the card image is stale.
- Artifact hashes appear only in the three canonical entries; after a size change sync `README.md`, `HANDOFF_AI.md`, `docs/95`, then `doc_sync_check`.
- Evidence freeze: `python -X utf8 tools/evidence_pack.py --out build/evidence_packs/<round> --json` (refuses to overwrite a non-empty directory).

### 9.1 Current Measured Artifacts (2026-12-16)

| Config | File | Bytes | sha256 |
| --- | --- | ---: | --- |
| A `build/card/` | `S9AUTO.BIN` | 1,148 | `068fcbf9a0cb7a88432dd85a84e4b335dfb81cfaad7e17f681306fb9487c1536` |
| A | `S9CORE.BIN` | 43,588 | `4defe98a9f59ab82cd54102062f863d9c07e5365f1a4288ac70efb28af534699` |
| A | `S9MOD.PKG` | 50,440 | `45fe1bf8fb978a4709e7c47a90433f64435e0bfcfd324be78c6038668ec077c0` |
| A | `S9MOD.TXT` | 606 | `8f6d7f8011f3373f78f6d94835ccff948f6e63ddf4df377389891c81506f905d` |
| B `build/card_osd/` | `S9AUTO.BIN` | 1,148 | `068fcbf9a0cb7a88432dd85a84e4b335dfb81cfaad7e17f681306fb9487c1536` |
| B | `S9CORE.BIN` | 43,588 | `4defe98a9f59ab82cd54102062f863d9c07e5365f1a4288ac70efb28af534699` |
| B | `S9MOD.PKG` | 50,440 | `9e1a624368c8639b0773b4d4b5177e5c8b2cac3340c22c13b53e5a04babc8c49` |
| B | `S9MOD.TXT` | 606 | `f16656a09cfd65277fd2f82f9d87b296a72a48d359eb3c111c07e64c4d791297` |

### 9.2 Four-Scene Golden References (`data/osd_golden/manifest.json`)

| Scene | tab | cursor | PNG bytes | fb_sha256 prefix |
| --- | ---: | ---: | ---: | --- |
| video | 0 | 0 | 18,397 | `9b3526fea1784349…` |
| image | 1 | 0 | 17,171 | `db0d65a5ebefba35…` |
| extended | 2 | 2 | 17,386 | `87b557708222d8ec…` |
| system | 3 | 0 | 16,259 | `cfeb67f3d1b02168…` |

`--check` is three layers: framebuffer sha256 → PNG read-back pixel-by-pixel → re-encoded PNG bytes. `--update-golden` is only after an **intentional visual change**, and the commit note must say which images changed.

---

## 10. Troubleshooting Guide

| Symptom | First reading | Action |
| --- | --- | --- |
| `make --check` reports stale card image | `build/card*/` out of sync with source | rerun both `make` |
| `osd-check` reports missing glyph | `missing_glyphs` | `osd-font --update --prune`; check `osd_font` coverage first |
| `osd-check` too wide / over budget | `margins` / `budget` | shorten the string or split lines; never relax the gate |
| `osd-preview --check` mismatch | `compare_frames()` summary: differing pixels, first `(x,y)`, nine region classes | intentional → `--update-golden`; otherwise fix `osdrender`/`codex_osd` formulas |
| Host vs in-camera render mismatch | `test_osd_render.py` | byte diff; compare `osd_spec` constants first, then drawing primitives |
| No overlay / menu never appears | `M3_*` state block + status word | read `ST_M3_NO_OSD / NO_EVQ / FB_*`; verify P06 hook and Layer 0 keep-alive |
| `tsk` create fails | `ST_SPAWN / ST_STA` | check worker priority/attribute constants |
| Serial port hangs / `WriteFile failed` | was the function body edited in place? | **stop**; use only entry 4-byte hooks; power-cycle back to factory |
| `MenuError: 找不到 4:2:2 兄弟表` | `tools/_422_tables.py` moved | put the table back in `tools/` |
| `ModuleNotFoundError: No module named 'kit'` | ran `tests/test_live_regression.py` directly | use `run_all.py` (or `PYTHONPATH=<root>`) |
| `doc_sync_check` FAIL | canonical entries missing current sha256 | sync tables; fix relative links if 404 |
| `audit_matrix --check` FAIL | assertion/test changes not regenerated | `python -X utf8 tools/audit_matrix.py` then recheck |
| `osd-preview --watch` does not refresh | only 7 fixed file fingerprints are watched | confirm you edited `data/osd_ui.json`/font/render Python; saving JSON triggers redraw |

---

## 11. Lessons Learned (Retrospective)

1. **Failure records are maps, not verdicts.** "Open Gate 100/120p physically infeasible" was once recorded; later it turned out to be merely a missing slot 50 + timing expression, and S8–S12 (five profiles) all PASSed on appeal.
2. **Entry 4-byte hooks can stay resident**; the old "must cold-write" conclusion was overturned by XPan's 14 resident hooks. But in-place rewriting of a function body immediately re-enumerates USB-CDC and drops the link — that red line has never been overturned.
3. **Take addresses from `core.py` constants**; node 3's `hook-4` misjudgement wasted one real-device round.
4. **Static numbers go stale**: when "loaded profile count" moved from 17 to 18, the JSON static value and the live count are two paths; every Profile addition must check both the `profiles` count and the system-tab text.
5. **Artifact hashes separate from docs are debt**: all 12 `doc_sync_check` FAILs were the three entries missing the new `S9CORE` (43588 / `4defe98a…`) and new `TXT` (A `8f6d7f80…`, B `f16656a0…`). Fixed in this round (see §9.1).
6. **Stratify slow tests**: a 26.7 min full run cannot be the cost of every edit; `run_all.py --only/--skip-heavy/--list` is in place, while `--jobs` and draft scaling are deferred — concurrency would corrupt `build/m3_osd*.png` and byte-exact regression.
7. **Grep references before cleanup**: `tools/_422_tables.py` is referenced by `menu.load_tables()`'s default path; archiving it breaks `test_menu.py`.
8. **Files starting with `_` under `build/` are not artifacts**: 132 of them were archived to `archive/dev_scratch/build_tmp_20261216/`; put new drafts outside the project or in `archive/dev_scratch/`.
9. **P0/P1 landed**: doc-sync guard, diff localization, field-issue template, evidence pack, `run_all` stratification/report; P2 direction is a declarative action table and build cache (not started).

---

## 12. Configuration Reference

| Field | Meaning | Constraint |
| --- | --- | --- |
| `screen` | 960×640, stride 3840, pixel_fmt 21(0x15), scale 3 | firmware contract; JSON may not change it |
| `font.ascii` | 5×7, advance 6, 32..127 | fixed |
| `font.cjk` | 26×26, advance 27, 104 B/glyph | new chars go into `osd_cjk_font.json` first |
| `layout.page_size` | 6 rows/page | shared by four tabs |
| `tabs` | 4 fixed items (label/title/desc) | `wake_key`-related indexes must not move |
| `ext_settings` | 6 items; `shift/mask` bitfields | `safe_guard`/`fw_anchor` must stay `readonly` |
| `system_items` | 5 fixed-order items | action whitelist `restore_all, close_menu, show_fw, show_profile_count, show_disclaimer` |
| `profiles` | 17 items, `id` = `0x000B/0x001A/0x0102…` | does not change `S9MOD.PKG`; only Chinese display overrides |
| `frames` / `icons` | 18 / 16 items | coordinates inside `PANEL_CLIP` |
| text string | OSD-ENC limit 95 B | over limit → `osd-check` error |
| contrast | WCAG: <3.0 error, <4.5 warning | current minimum 5.05 |

---

## Appendix A · Related Documents

- [`95_项目开发总手册.md`](95_项目开发总手册.md) — architecture/process/gates master entry
- [`93_OSD快速迭代工作流.md`](93_OSD快速迭代工作流.md) — JSON three-step workflow, watch, golden refs
- [`100_项目结构与文档地图.md`](100_项目结构与文档地图.md) — directory responsibilities, timings, archive destinations
- [`96_工程优化路线图.md`](96_工程优化路线图.md) — timing baseline and P0–P3
- [`91_OSD与按键接口契约.md`](91_OSD与按键接口契约.md) / [`94_真机实测交接提示词_DeepSeek.md`](94_真机实测交接提示词_DeepSeek.md)
- [`102_OSD功能开发模块验证SOP.md`](102_OSD功能开发模块验证SOP.md) — companion SOP
- English companion: [`102_OSD_Dev_SOP_EN.md`](102_OSD_Dev_SOP_EN.md)

## Appendix B · Key Constants Quick Reference

| Constant | Value |
| --- | --- |
| `STAGE2_SOFT_MAX` | 49,152 |
| `CB_OFF` | 0x10000 |
| `PKG_OFF / PKG_MAX` | 0x20000 / 0x2E000 |
| `POOL_BYTES` | 0x50000 |
| `RAM_MIN / RAM_MAX` | 0x10F926000 / 0x120000000 |
| EEPROM forbidden zone | 0x10F810000..0x10F9163FF |
| P09 anchor | 0x11F0ED7D0 / 0x11F0ED7D4 |
| P06 key hook | 0x11C9E6D90 |
| P07 keep-alive guard | 0x11E7F341C |
| Hotkey hook chain | HOOK 0x11CA5E4C4 → B WRAPPER 0x11E5AA900 → blr LOADER 0x11E5AA400 → br x0 |
| Card init / read | 0x11CB2ABE0 / 0x11CB246A0 |
| flash write / read | 0x11CB45060 / 0x11CB45340 |
| OSD callback / refresh | 0x11C755F90 / 0x11C968380 |
| FB | 960×640, stride 0xF00, fmt 0x15, bytes 0x258000, DMA alias +0x3_0000_0000 |
| Persistence | `A:\S9MOD.CFG` |
