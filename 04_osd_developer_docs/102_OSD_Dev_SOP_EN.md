# 102 · lumix-s9-end OSD Feature Development & Module Verification SOP

> Applies to: adding or modifying one OSD feature or module in `D:\DSH\work\lumix-s9-end`, and carrying it through verification and delivery. Companion: [`101_OSD_Dev_Manual_EN.md`](101_OSD_Dev_Manual_EN.md) (principles and code map). This SOP covers only "how to do it, how to verify it, how to stop".
>
> **Bilingual note:** This is the English edition of [`102_OSD功能开发模块验证SOP.md`](102_OSD功能开发模块验证SOP.md); both carry the same procedure.
>
> **Status (2026-12-16):** the live DC-S9 verification of this round has been completed and reported by the owner. See §11 for what that changes.

---

## 0. One-Line Flow

**Classify → edit JSON or assembly → seconds-level host verification → compile + golden check → matching regression suites → both `make` → four gates → evidence pack → real device (human-confirmed) → field reports triaged.**

---

## 1. Preconditions

```powershell
Set-Location D:\DSH\work\lumix-s9-end
python --version                        # measured 3.14
python -X utf8 s9.py make --check       # must PASS
python -X utf8 s9.py osd-check --json   # ok=true, errors=[], warnings=[]
python -X utf8 tools/doc_sync_check.py  # must PASS (new hashes synced)
```

- Sections §2–§7 complete offline; real-device §8 requires explicit human confirmation.
- All default commands are read-only/offline; only `make`, `--update-golden`, `--apply`, and serial scripts write files or devices.

**Task classification (classify before acting)**

| Level | Change scope | Must run |
| --- | --- | --- |
| L0 text/layout | `text`/`layout`/`theme`/`frames`/`profiles` text in `data/osd_ui.json` | `osd-check` → `osd-preview` → `osd-preview --check` → `test_osd_render.py` → both `make` → `doc_sync_check` → `ready_check` |
| L1 new control/action | above + add/remove items in `system_items`/`ext_settings`/`tabs`, new actions | L0 + `test_osd_studio.py`, `test_osd_budget.py`, `test_m3_state.py`, `test_core.py` |
| L2 rendering/font | `osdrender.py`, `codex_osd.py`, `codex_core.py` draw/input, `osd_cjk_font.json` | L1 + `rehearse_ours` / `test_bootrehearsal.py` + three-layer golden |
| L3 patch/Profile/Stage-1 | `pkg.py`, `patch_inventory.json`, `verified_profiles.json`, `codex_boot.py` | `test_pkg.py`, `test_core.py`, `test_m3_state.py`, `test_bootrehearsal.py`, `ready_check --json`, full `run_all.py` (26.7 min) |

---

## 2. Development Path A: Declarative Change (L0/L1, ~90 % of cases)

**Principle**: change data whenever possible; `data/osd_ui.json` (+ the glyph file for new Chinese chars) is the only thing you edit — renderers and assembly follow automatically.

### 2.1 Steps

1. Read §4.1 of the developer manual for the keys; `tabs`/`system_items` order and the `wake_key` bitfield are firmware contracts — do not move them.
2. Edit `text` / `layout` / `theme` / `frames` / `profiles[i].name|short|desc`. Single string limit **95 B** OSD-ENC; `osd-check` reports the overflow directly.
3. New Chinese glyph → add to `data/osd_cjk_font.json` (or `osd-font --update --prune` bake from TTF; needs Pillow only for this step).
4. Immediately:

```powershell
python -X utf8 s9.py osd-check --json
python -X utf8 tools/patch_audit.py --json      # read-only checklist
```

5. Visual: `build/m3_osd_preview.png` (Video Modes), `m3_osd_image_preview.png`, `m3_osd_ext_preview.png`, `m3_osd_sys_preview.png`, `m3_osd_disclaimer_preview.png`. Each preview function overwrites its old PNG — rerun the export to restore.
6. Golden check: `s9.py osd-preview --check --json`. Only `--update-golden` on **intentional visual change**, and say in the report which images changed.
7. Regression: L0 runs `tests/test_osd_render.py`; L1 adds `test_osd_studio.py`, `test_osd_budget.py`, `test_m3_state.py`, and `test_core.py` (817 s).
8. Proceed to §7 closeout.

### 2.2 Live Preview (redraw on JSON save)

```powershell
python -X utf8 s9.py osd-preview --watch --tab all --out build
python -X utf8 s9.py osd-preview --watch --tab sys --out build   # only the System Management tab
```

- Watches mtime+size fingerprints of `data/osd_ui.json`, `data/osd_cjk_font.json`, `osd_config.py`, `osd_spec.py`, `osd_font.py`, `osdrender.py`, `osd_studio.py`; **exports only the scenes whose content changed**; a JSON syntax error, missing glyph or over-wide string does not crash — it prints one error line and keeps the previous image; Ctrl+C exits.
- Measured: `--tab video` exports `frame 37536`; `--tab sys` exports `frame 34560`; 1–2 s per round.
- Scripted iteration: `osd-preview --out <dir> --view <0..5> --file <stem> --json --no-print`.
- Preview indexes: 0 Video Modes, 1 Image Quality, 2 Extended Settings, 3 System Management, 4 Disclaimer, 5 confirm dialog.

### 2.3 Adding a Switch/Menu Item (L1 checklist)

1. `data/osd_ui.json`: add an `ext_settings` entry declaring `shift/mask/default`; it only ever renders one of 3 constant colors, no new action, no new key, no new status word.
2. Changing a system-tab action → edit `system_items[i]` and confirm the in-camera action table already implements it.
3. Assertions: `tests/test_osd_render.py` (host draw), `tests/test_osd_spec.py`, `tests/authentic/test_...` (in-camera view match), `tests/test_codegen.py` (`__md_pool_str` constant-pool offsets cover the new literals; 135 entries, 243 after adding strings).
4. Verification: `s9.py osd-exp --json` lists ops and FullPass still contains all original assertions (trust-boundary list).
5. Proceed to §7.

---

## 3. Development Path B: Renderer / State Machine / Lexicon Table (L2)

- Read `docs/91_OSD与按键接口契约.md` (M3 state, actions, hotkeys, refresh order) and the OSD-family constants in `tests/_bag_src.py`.
- When changing drawing code, `osdrender.py` and `codex_osd.py` must be changed **with the same formula**; run `osd-preview --check`, then the byte-exact equivalence assertion in `test_osd_render.py`.
- When changing the state machine `codex_core.py`: the status words `ST_M3_*` are the only judge; run `tests/test_m3_state.py` (301.9 s) then `tests/test_core.py` (817.6 s).
- Assembly changes may use only `a64sim.py` baseline instructions/addressings (`_assert_baseline_instrs`, `only_allow_baseline=True`), and must be registered in `docs/100` §5 semantic checks.
- Changing an entry = replacing the 4-byte word of the hooked function's **first instruction** (`br → br`); do not edit the function body in place (makes USB-CDC `WriteFile failed`). If the predicate fails, `br` back to `hooked+4`.
- After changes run `s9.py rehearse --ours --no-print --json` (22,375 steps, 16 calls) and `test_bootrehearsal.py` (run last; rewrites `m3_osd_preview.png` with the System-tab demo), then §7.

---

## 4. Development Path C: New/Modified Profile or Patch Site (L3)

1. Sites must come from the measured baseline in `data/patch_inventory.json`; take addresses from `codex_core.py` constants — **never compute by hand**, never write `hook-4` (`HOOK_ORIGINAL_BYTES = d3e9ff97b6320394` are the 8 bytes from the landing point).
2. Video Profiles (`kind=2`) must be mutually exclusive (reverse-restore the old profile's sites first); independent enhancement (`kind=1`) never changes `active_mode_id`.
3. Every op: pre-check original value / address conflict / scratch → write → read back → restore in reverse order.
4. `pkg-build` → `test_pkg.py` → `rehearse --ours` → `ready_check --list` / `--json` → full `run_all.py`.
5. Sync the three canonical entries' artifact hashes; `doc_sync_check` must PASS.
6. Assertion matrix and coverage: `python -X utf8 tools/audit_matrix.py --check` and `docs/48`; coverage to "Gate Coverage / Tier Nice / Statement Coverage" comes from `tests/test_bootrehearsal.py`.
7. Evidence pack: `tools/evidence_pack.py --out build/evidence_packs/issue_<id>/ --json` (refuses to overwrite non-empty dirs).

---

## 5. Offline Gate Checklist (by level; not a substitute for full regression)

| Gate | Command | Covers | When |
| --- | --- | --- | --- |
| JSON validation | `s9.py osd-check --json` | 9 tables, glyph coverage, contrast, budget, geometry | every time |
| Golden three layers | `s9.py osd-preview --check --json` | fb sha / PNG pixel-exact / PNG read-back | every visual change |
| Dual-renderer equivalence | `tests/test_osd_render.py` | 370 assertions | L0+ |
| Studio / budget | `tests/test_osd_studio.py`, `test_osd_budget.py` | 51 / 32 items | L1+ |
| State machine | `tests/test_m3_state.py` | status words, key events | L1+ (301.9 s) |
| Build chain | `tests/test_core.py` | Stage-2 assembly & unwind simulation | L1+ (817.6 s) |
| Full chain | `s9.py rehearse --ours` / `tests/test_bootrehearsal.py` | 22,375 steps, 16 calls | L2+ (240.7 s) |
| One-shot gate | `tools/ready_check.py --json` | 11 steps: OSD/boot rehearsal, baseline, tiers, rebuild, audit | before delivery |
| Doc sync | `tools/doc_sync_check.py` | canonical entry hashes + relative links | after artifact rebuild |
| Coverage matrix | `tools/audit_matrix.py --check` | assertion/test tracking | after test changes |
| Full regression | `run_all.py [--only X] [--report path]` | 66 suites | L3 and stage close |

**Pass criteria**: `osd-check.ok == true`; `ready_check` exit code 0 with `verdict == ready-for-camera`; `doc_sync_check` 0 FAIL; `audit_matrix --check` consistent; `run_all` 0 FAIL; evidence-pack manifest complete and sha256 matching `build/card*`.

**Test-output criteria**: every suite ends with `CHECK <total> FAIL <failed>` and must show FAIL 0; `run_all.py --report` writes JSON (name, exit code, duration, output tail). Do not judge by exit code alone without reading `FAIL`.

**Measured timings (2026-12-16)**: osd-check 1.81 s; osd-preview 4.26 s; make --osd 1 2.04 s; make --check 2.28 s; doc_sync_check <1 s; test_osd_render ~10 s; test_core 817.6 s; test_m3_state 301.9 s; test_bootrehearsal 240.7 s; run_all 26.7 min (3 suites = 85 %).

---

## 6. Golden Reference and Hash Discipline

- `data/osd_golden/manifest.json` records per-scene `png_sha256` / `fb_sha256` / size 960×640; `osd-preview --update-golden` only on intentional visual change.
- Artifact hashes live only in the three canonical entries (`README.md`, `HANDOFF_AI.md`, `docs/95`); `doc_sync_check.py` checks all 8 files (S9AUTO/S9CORE/S9PKG A & B / S9MOD.TXT A & B + version constants) and `worker_build_fingerprint`.
- Lesson: **static text goes stale**. `system_items` in `data/osd_ui.json` says the loaded-profile count is `18`, but `osdrender.py:796` computes `len(mode_labels)+len(indep_labels)` live and `codex_core.py` `__md_sys_cnt` uses `M3_MODE_COUNT+M3_INDEP_COUNT`; every Profile addition must keep all of them consistent. `osd_spec.SYS_DESC_ITEM` and `SYS_DESC_INDEX` reorder descriptions by `text`/`desc`; counts follow them.

---

## 7. Closeout and Delivery (every time)

```powershell
python -X utf8 s9.py make --osd 0
python -X utf8 s9.py make --osd 1 --output build/card_osd
python -X utf8 s9.py make --check
python -X utf8 s9.py cardlayout --json        # confirm S9CORE / S9MOD.PKG / S9AUTO recognition
python -X utf8 tools/doc_sync_check.py         # 0 FAIL
python -X utf8 tools/audit_matrix.py --check   # consistent
python -X utf8 tools/ready_check.py --json     # verdict ready-for-camera
# freeze evidence if needed
python -X utf8 tools/evidence_pack.py --out build/evidence_packs/issue_<id>/ --json
```

- Editing `data/osd_ui.json` never makes `make --check` recompile `S9CORE` — you must run both `make` commands explicitly.
- Evidence pack: `manifest.json` (card A, card B, osd_ui, four previews, test_report, ready_check, etc. sha256) + actual files. For field reports run `prepare_preview_packet --out <dir>` first, then fill one JSON per issue per `docs/98`.
- Device-level operations (flashing, serial, power, factory restore) are performed by a human; fill the results back into the fields in `docs/99`/`docs/98` — do not just say "it doesn't work".

---

## 8. Real-Device Verification (human-executed; AI prepares offline)

**Hard safety lines (never bypass)**: RAM writes only; EEPROM forbidden zone `0x10F810000..0x10F9163FF` untouched byte-for-byte; firmware must be 0210; only the 4 own files on the card; pulling the battery = 100 % factory.

1. Human confirms firmware fingerprint 0210 and MD5 match.
2. Card directories `build/card/` (A, `--osd 0`) and `build/card_osd/` (B, `--osd 1`), each with `S9AUTO.BIN / S9CORE.BIN / S9MOD.PKG / S9MOD.TXT`.
3. Follow the stage order in `docs/94`: stage 1 (SSL23 State 8 base) → stage 2 (`osd=0`) → stage 3 cold boot `Q` key / long-press → stage 4 `--osd 1` live acceptance.
4. Every live conclusion must state: verification command, observation window, raw output fields, scope of the conclusion. Features not actually exercised must not be written as "passed".
5. After verification: exit service mode, finalize with `0x9340`, replug USB to re-enumerate, **remove the battery for 30 s** and reboot to confirm patches are gone; read back key sites against baseline bytes.

---

## 9. Failure Triage (read evidence before concluding)

| Symptom | Read first | Action |
| --- | --- | --- |
| `osd-check` errors | `missing_glyphs` / `errors` | add glyphs, shorten strings, fix bitfields/geometry; never relax gates |
| Golden check mismatch | `compare_frames()`: pixels, first `(x,y)`, nine region classes | intentional → `--update-golden`; otherwise fix render formulas |
| `make --check` FAIL | did you forget explicit `make`? | run both `make`, recheck |
| `doc_sync_check` FAIL | which entry lacks which hash/link | sync hash tables, fix 404 relative links |
| `audit_matrix --check` FAIL | assertion/test changes | `tools/audit_matrix.py` regenerate, recheck |
| `ready_check` exit 3 | the failing `steps[]` verdict and evidence | fix per evidence; do not skip steps |
| `ModuleNotFoundError: kit` | ran `tests/*.py` directly | use `run_all.py` (adds `PYTHONPATH=<root>`) |
| `MenuError: 找不到 4:2:2 兄弟表` | was `tools/_422_tables.py` moved? | it must stay in `tools/` |
| No overlay / menu on device | `ST_M3_NO_OSD / NO_EVQ / FB_*` | check P07 keep-alive, P06 hook, Layer 0 attributes |
| Serial hangs / `WriteFile failed` | was the function body edited in place? | stop; entry 4-byte hooks only; power-cycle to factory |

**Report format (one JSON per issue)**: `title / kind(bug|improvement) / environment(fw/model/card) / preconditions / steps / timing(held_ms) / expected / actual / reproducibility / attachments / artifacts(manifest) / hypothesis / triage`. Suggested categories: `boot`, `patch`, `osd_render`, `osd_input`, `persist`, `card`. **Never just say "it doesn't work"** — attach fields, screenshots and time windows.

---

## 10. Environment and Efficiency

- **Single entry**: `python -X utf8 s9.py <subcommand>`; `run_all.py` adds `PYTHONPATH` automatically.
- **Stratified runs**: presentation-only changes run only the two OSD suites (seconds); assembly changes run the slow suites; full `run_all.py` 26.7 min only at stage close.
- **Parallelism/caching deferred**: `run_all --jobs` and intermediate draft scaling would corrupt `build/m3_osd*.png` and byte-exact regression; not enabled yet.
- Never hand-edit `build/` artifacts or delete archives (`archive/dev_scratch/` is read-only, excluded from build/tests); new drafts go outside the project or into the archive area.
- **Drafts/temp files**: the 132 historical `build/_` files were moved to `archive/dev_scratch/build_tmp_20261216/`; `build/_doc_*.py` are read-only audit scripts generated this round and may be deleted.

---

## 11. Verification Status and Unverified Boundaries

**Verified (offline, 2026-12-16)**: `osd-check` (109 strings / 204 required chars / 218 glyphs / 0 errors 0 warnings), `osd-preview --check` three-layer golden, `test_osd_render.py` (370), `test_osd_studio.py` (51), `test_osd_budget.py` (32), `test_osd_spec.py`, `test_osd_config.py`, `test_m3_state.py`, `test_core.py`, `test_bootrehearsal.py`, `run_all.py` 66 suites, `ready_check` (12 steps, 11 ok / 1 skipped tests-default, verdict `ready-for-camera`), `doc_sync_check`, `audit_matrix --check`.

**Real device (owner-confirmed, 2026-12-16)**: the live verification of this round has been completed on the DC-S9 — the previously listed "unverified / to-human" items (stage 3/4 `--osd 1` live acceptance; runtime hot-plug return-to-card) are now owned as verified by the owner's statement. The repository has not yet received a field report JSON / evidence manifest for this round's run; when it lands, record it under `build/evidence_packs/` and reference its manifest sha256 here.

**Pending (does not block this SOP)**: `data/osd_ui.json` "loaded profile count" static value 17→18 is applied (live count 18); the two `make` commands have not been re-run yet (next `make` picks it up); P2 declarative action table and build cache not started.
