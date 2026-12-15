# P24-DOCS — docs accuracy audit + Windows user guidance

Branch `phase24/docs`, base `362c93cc` (Phase 23 COMPLETE).
Docs-only batch: no feature code changed, no new routes/tables/
settings/tools. Counts unchanged 729/4/0; 4 Partials stay Partial
(SG-0095 by re-decision, SG-0184 + SG-0189 live-provider runs,
SG-0676 live real-time voice engine); i18n held; flagged untouched
(voice cloning, FaceSwap, own-app analytics, OS tweaking); no
push/packaging/white-box/black-box. Dated history sections were
not rewritten; only claims presented as current were corrected.
RESUME.md and CODEX_PROGRESS.md were not edited (coordinator owns
them this phase); one discrepancy for the coordinator is noted in
§5.

Standing rule (Abhishek): all given projects/links are the
builder toolkit for building Sangam — verify, adapt, credit, no
branding inside. Applied here as a credits audit only; no new
adaptation in this batch.

## 1. Measured shape at base (tree, not memory)

Measured 2026-12-15 in this worktree. Commands:
`scripts/count_docs_numbers.py` (+ `--check-arch`, exit 0);
`find tests -name 'test_*.py'` by directory; Alembic head from
the `down_revision` graph over `migrations/versions/*.py`;
`settings_schema.js` `{ key:` count; `FEATURE_TRACEABILITY.json`
`observed_status` count; subset-manifest `used_codepoints`;
`scripts/check_skill_index.py` / `check_skills.py` /
`check_reference_inventory.py` / `audit_icons.py` (all exit 0);
first-load gzip walk replicated from `tests/test_p14_perf.py`
(import graph from `js/app.js` + the 8 shell files, gzip-9);
`backend.graph_canvas.templates()` length. Every number matches
the RESUME Phase 23 COMPLETE shape.

| Claim | Measured | Where pinned |
|---|---|---|
| `/api` routes | 1,327 | count script `endpoint_rows`; `test_docs_routes_drift.py` |
| Route modules | 111 (4 helpers: chat_audio, chat_media, common, memory_access) | count script; ARCH §3.4 `--check-arch` |
| Tables | 182 | count script (`__tablename__`); ARCH §13.3 |
| Alembic | 66 revisions, single head `p22auto1a2b3` | versions dir + down_revision graph |
| Frontend JS | 155 (1 app + 3 core + 113 features + 31 shared + 7 vendor) | count script |
| Test files | 494 `test_*.py` (488 top-level, 4 integration, 1 manual, 1 fixture) | find by directory |
| Feature tabs | 29 | count script |
| Settings | 12 categories × 33 custom sections, 135 schema settings | count script + `{ key:` count |
| Agent tools | 65 | `test_p10_agent_live.py` pin (in evidence run) |
| Automation steps | 46 step types / 47-entry catalogue, 16 templates | `test_p11_palette.py`; `templates()` = 16 |
| Artwork | 20 images / 68 variants | `test_p16_artwork.py` |
| First-load | 454,951 B gz (budget <455,000; 49 B headroom), 56 files | gzip walk above |
| Subset icons | 179 named icons | `subset-manifest.json` used_codepoints |
| Indexed skills | 46 (47 `SKILL.md` files; template-skill is a scaffold) | check_skill_index/check_skills OK (46) |
| Theme tokens | 41 | `test_extensibility_settings.py` |
| Languages | 22 scheduled (12 + English full core, 10 core packs); held | settings schema description; picker |
| Traceability | 729 Implemented / 4 Partially / 0 Not of 733 | FEATURE_TRACEABILITY.json count |
| Dependencies | 30 direct, 148 installed | `docs/planning/SBOM.json` |
| Adapted-code rows | A1–A129 (no new row in Phase 23) | register + notices |
| Reference inventory | 95 entries (23 reviewed / 43 mentioned-only / 29 not-reviewed) | `check_reference_inventory.py` |

## 2. Stale current-state claims fixed (19)

1. **ARCHITECTURE §15 heading + TOC** still spanned "Phase 22…6"
   although the body already carried the Phase 23 shape → now
   "Phase 23, Phase 22, …" (anchor updated to match).
2. **ARCHITECTURE §2 tree diagram** "488 `test_*.py` files" →
   494 (488 top-level, 4 integration, 1 manual, 1 fixture).
3. **ARCHITECTURE §12.1** "488 files: 482 top-level, 4 integration,
   plus manual/fixture" (wrong arithmetic) → 494: 488 top-level,
   4 integration, 1 manual, 1 fixture.
4. **ARCHITECTURE §3.2** two "at Phase 22 close" current-shape
   pointers (route modules/tables; 182-table metadata measured
   2026-12-14) → Phase 23 close, 2026-12-15.
5. **ARCHITECTURE §4.2 sidebar** "the 60 px collapsed rail is gone
   with the collapse button" → Phase 23 one-toggle system
   (`#sidebarToggle`, remembered, drawer on phones, content law
   unchanged, old rail stays gone).
6. **ARCHITECTURE §15 suite ladder** skipped Phase 20 close →
   6,882 of 6,994 inserted in order.
7. **README version story** "link-device QR opens" overclaimed
   (real-phone retest pending) → "fixed (one restart after first
   enabling LAN mode; real-phone retest still pending)".
8. **README tabs tip** sidebar contents omitted chat history and
   the toggle → named both.
9. **README Testing** Windows command used forward slashes with
   no safety statement → `venv\Scripts\python.exe` + QA-01 guard
   note pointing at the new Windows section.
10. **docs/ALL_IN_ONE_COVERAGE.md** snapshot Phase 22 close /
    Phases 3–22 / 485 test files / 454,972 B → Phase 23 close /
    Phases 3–23 with Phase 23 capabilities named / 494 (488
    top-level) / 454,951 B.
11. **docs/TEST_EVIDENCE.md** latest milestone Phase 22 (7,027)
    → Phase 23 (7,101 of 7,213), Phase 22 as prior record; §3
    "plain pytest fails in this shell" scoped to the Linux build
    shell, Windows direct-pytest route + QA-01 guard stated.
12. **docs/UI_SIMPLIFICATION.md** refresh line added (Phase 24
    P24-DOCS: 7,101, UI round 16 + compact/toggle/no-title-bar).
13. **docs/REPO_COVERAGE.md** pointer Phase 3–22 / Phase 22 close
    → Phase 3–23 / Phase 23 close.
14. **docs/AUDIT_2026-10-26.md / STUDIO_AUDIT.md** frozen-audit
    current-state pointers Phase 22 close → Phase 23 close
    (frozen bodies untouched; numbers unchanged).
15. **docs/OPERATOR_RUNBOOK.md** head counts Phase 22 close →
    Phase 23 close (+494 test files); §8 "Density does nothing /
    Roomy is a later batch" (superseded Phase 8/9) → three wired
    steps, line-height still not implemented.
16. **DESIGN.md** (root): sidebar law gains the Phase 23 toggle;
    Do-list records UI round 16 dialog focus truth and the
    no-duplicate-title-bar rule.
17. **docs/DESIGN.md**: OLED `--bg-base` line reference
    `style.css:5213` → `5202` (UI-compact CSS; other references
    23-27/81-92/104/129/149/219 re-read exact); Phase 24 update
    line added.
18. **THIRD_PARTY_NOTICES.md / ADAPTED_CODE_REGISTER.md**:
    adapted-ideas range A1–A129 through Phase 22 → through
    Phase 23, new §5 row recording Phase 23 batches as
    Sangam-original with no new upstream source / no new row.
    **THIRD_PARTY_CREDITS.md**: per-skill count re-verified
    2026-12-15 (46 rows / 47 `SKILL.md`, 46 indexed).
19. **CHANGELOG.md**: Phase 23-complete summary "link-device QR
    page opens" → "fixed (real-phone retest pending)"; this
    batch's P24-DOCS entry added under Unreleased.

Verified already-correct (no change): README 29 tabs, 65 tools,
47 palette steps / 16 templates, 41 tokens, version 1.0.0,
artwork 20/68, settings 135, languages held wording, 4 Partials
named honestly, gated white-box, no packaging, flagged not
built; ARCH §12.1 latest milestone, §13.2/§13.3 inventories
(drift pin green), §15 current shape; root DESIGN 179 icons;
SBOM 30/148.

## 3. Windows user guidance (task 2)

Where users actually read it, post-Phase-23 truth, plain words:

- **README "🪟 On a Windows laptop"** (new, right after Quick
  Start): run via `start.bat`/`python start.py`, keep window
  open, `127.0.0.1:5500`; link phone — same Wi-Fi (not guest /
  mobile data / VPN), Settings → Devices → LAN mode on, restart
  Sangam the usual way once (no special command), scan QR or type
  the exact address under the QR, allow Python through Windows
  Firewall on Private networks only, approve in Sangam, code
  single-use/5 minutes, "Phone page not opening?" checklist, and
  the honest line that the fix still awaits its real-phone
  retest; run tests — `venv\Scripts\python.exe -m pytest tests
  -v`, forced temporary in-memory data + refusal guard since
  QA-01, do not run tests on an older copy.
- **docs/OPERATOR_RUNBOOK.md §9** (new): the operator-depth twin
  — marker file `mainfiles/config/lan-enabled`, `--no-lan`,
  per-request LAN gate, pairing refusals instead of dead QRs,
  QA-01/QA-06/QA-08 mechanics, and the honest status (simulation/
  static-pin proof here; owner's laptop/phone retest is the real
  confirmation).
- **ARCHITECTURE §12.2 + docs/TEST_EVIDENCE §3**: Windows direct
  pytest documented as safe post-QA-01 with the guard named.
- In-app guidance (devices.js pair card + checklist) was read
  and already says all of this at the point of failure; no
  frontend change needed (first-load untouched).

## 4. Reference honesty — remaining post teams: still UNVERIFIED

Unchanged from the Phase 17–23 records: the @leadgenman post's
remaining teams (UI/office/growth/safety) have no accessible
public transcription; other "30 Claude skills" lists are not
this post and were not imported. No names, stars or licences
are recorded for them and no credit-register entry is added.
If Abhishek shares the post link or screenshots of the
remaining slides, extraction can be done from that source in a
later batch, each project verified live and credited with
licence before any adaptation.

## 5. Discrepancy for the coordinator (RESUME/CODEX not edited)

RESUME head + Phase 23 COMPLETE say "494 test files (488
test_*.py)". Measured: 494 is the total `test_*.py` count and
488 is the top-level subset (488 + 4 integration + 1 manual +
1 fixture = 494), so the parenthetical reads as if 488 were
the total. Suggested wording at consolidation: "494 test files
(488 top-level)". ARCH/README/docs now use that form.

## 6. Evidence

Isolated runner (`--cached-embeddings --scratch-dir
/dev/shm/p24docs`): `test_docs_routes_drift.py`,
`test_p16_artwork.py`, `test_p11_palette.py`,
`test_skill_provenance.py`, `test_cluster_d_records.py`,
`test_p16_ref3_icons.py`, `test_extensibility_settings.py`,
`test_coverage_audit_batch6.py`, `test_stab10_design_slop.py`,
`test_p10_agent_live.py`, `test_p23_link_device.py`,
`test_p23_qa_windows.py` — **201 passed, 1 skipped**
(`test-results/isolated-pytest-20261215-055254.log`); first-load
budget tests (`test_p14_perf.py` + `test_p12_perf.py`,
`-k "first_load or budget"`) — **2 passed**.
Checkers in-worktree all exit 0: `count_docs_numbers.py
--check-arch`, `audit_icons.py` clean, `check_skill_index.py` /
`check_skills.py` OK (46), `check_reference_inventory.py` valid
(95 entries). No code, CSS or JS touched; first-load unchanged
at 454,951 B gz.
