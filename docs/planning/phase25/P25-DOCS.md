# P25-DOCS — docs accuracy audit vs Phase 24 tree

Branch `phase25/docs`, base `728c9ff1` (Phase 24 COMPLETE).
Docs-only batch: no feature code changed, no new routes/tables/
settings/tools. Counts unchanged 729/4/0; 4 Partials stay Partial
(SG-0095 by re-decision, SG-0184 + SG-0189 live-provider runs,
SG-0676 live real-time voice engine); i18n held; flagged untouched
(voice cloning, FaceSwap, own-app analytics, OS tweaking); no
push/packaging/white-box/black-box. Dated history sections were
not rewritten; only claims presented as current were corrected.
RESUME.md and CODEX_PROGRESS.md were not edited (coordinator
consolidates at milestone); discrepancies for the coordinator are
listed in §4.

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
the RESUME Phase 24 COMPLETE shape; the only shape change from
Phase 23 close is test files 494 → 500 (494 top-level).

| Claim | Measured | Where pinned |
|---|---|---|
| `/api` routes | 1,327 | count script `endpoint_rows`; `test_docs_routes_drift.py` |
| Route modules | 111 (4 helpers: chat_audio, chat_media, common, memory_access) | count script; ARCH §3.4 `--check-arch` |
| Tables | 182 | count script (`__tablename__`); ARCH §13.3 |
| Alembic | 66 revisions, single head `p22auto1a2b3` | versions dir + down_revision graph |
| Frontend JS | 155 (1 app + 3 core + 113 features + 31 shared + 7 vendor) | count script |
| Test files | 500 `test_*.py` (494 top-level, 4 integration, 1 manual, 1 fixture) | find by directory |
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
| Adapted-code rows | A1–A129 (no new row in Phase 24) | register + notices |
| Reference inventory | 95 entries (23 reviewed / 43 mentioned-only / 29 not-reviewed) | `check_reference_inventory.py` |

Phase 24 milestone suite (from RESUME/ARCH, not re-run here):
7,182 passed-equivalent / 0 genuine / 112 skipped of 7,294;
smoke 155 PASS, tabs 406 PASS; no single green full run claimed.

## 2. Stale current-state claims fixed (17)

1. **README version story** ended at "Phase 23 is complete" →
   Phase 24 complete clause added (sheet layout/rules, extraction
   + CJK search, automation DST/secret/Windows-file, UI round 17,
   amount-in-words/percents/subtitle/sketch, runaway-pattern
   bounds; shape 500 test files (494 top-level), first-load
   454,951 B; verified 7,182 of 7,294; smoke/tabs). The Phase 23
   clause (494 test files, 7,101) stays as dated history.
2. **ARCHITECTURE §2 tree diagram** "494 `test_*.py` files: 488
   top-level…" → 500 (494 top-level, 4 integration, 1 manual,
   1 fixture). (§12.1 and §15 already said 500.)
3. **ARCHITECTURE §3.2** deferred-registration breadth pointer
   "(111 route modules and 182 tables at Phase 23 close)" →
   Phase 24 close.
4. **ARCHITECTURE §3.2** "182-table metadata (measured
   2026-12-15 at Phase 23 close…)" → Phase 24 close.
5. **docs/ALL_IN_ONE_COVERAGE.md** snapshot Phase 23 close /
   Phases 3–23 / 494 test files (488 top-level) → Phase 24 close /
   Phases 3–24 with Phase 24 capabilities named / 500 (494
   top-level).
6. **docs/TEST_EVIDENCE.md** latest milestone Phase 23 (7,101)
   → Phase 24 (7,182 of 7,294, reconciliation method stated),
   Phase 23 as prior record.
7. **docs/UI_SIMPLIFICATION.md** refresh line added (Phase 25
   P25-DOCS: 7,182, UI round 17 validation focus).
8. **docs/REPO_COVERAGE.md** pointer Phase 3–23 / Phase 23 close
   → Phase 3–24 / Phase 24 close.
9. **docs/AUDIT_2026-10-26.md / STUDIO_AUDIT.md** frozen-audit
   current-state pointers Phase 23 close → Phase 24 close
   (frozen bodies untouched; numbers unchanged).
10. **docs/OPERATOR_RUNBOOK.md** head counts Phase 23 close /
    494 test files → Phase 24 close / 500 (494 top-level).
11. **DESIGN.md** (root): Do-list records UI round 17 — mark and
    focus the exact field when a form needs something first.
12. **docs/DESIGN.md**: OLED `--bg-base` line reference
    `style.css:5202` → `5206` (UI round 17 CSS; other references
    23-27/81-92/104/129/149/219 re-read exact); Phase 25 update
    line added.
13. **THIRD_PARTY_NOTICES.md**: adapted-ideas range A1–A129
    through Phase 23 → through Phase 24, new §5 row recording
    Phase 24 batches as Sangam-original with no new upstream
    source / no new row (P24-EXTRACT-RAG and
    P24-CREATIVE-EVERYDAY records state no external code adapted;
    no A130 exists).
14. **docs/planning/ADAPTED_CODE_REGISTER.md**: rows A1–A129
    through Phase 23 → through Phase 24; remaining Phase 18–23
    batches → Phase 18–24.
15. **THIRD_PARTY_CREDITS.md**: per-skill count re-verified
    2026-12-15 P25-DOCS (46 rows / 47 `SKILL.md`, 46 indexed).
16. **CHANGELOG.md**: this batch's P25-DOCS entry added under
    Unreleased, stating the measured Phase 24 shape and the
    honest leftovers (Windows/link-device retest pending, live
    legs unexercised, 4 Partials).
17. **docs/planning/phase25/P25-DOCS.md** (this record): measured
    shape, fixes, coordinator list, evidence.

Verified already-correct (no change): README 29 tabs, 65 tools,
47 palette steps / 16 templates, 41 tokens, version 1.0.0,
artwork 20/68, settings 135, languages held wording, 4 Partials
named honestly, Windows section + real-phone-retest-pending
wording, gated white-box, no packaging, flagged not built;
ARCH §12.1 latest milestone, §13.2/§13.3 inventories (drift pin
green), §15 heading/TOC/current shape (Phase 24, 7,182, 500
test files, 454,951 B); root DESIGN 179 icons/sidebar law;
SBOM 30/148; DUPLICATION_AUDIT current (cluster-D pin in
evidence run).

## 3. Reference honesty — remaining post teams: still UNVERIFIED

Unchanged from the Phase 17–24 records: the @leadgenman post's
remaining teams (UI/office/growth/safety) have no accessible
public transcription; other "30 Claude skills" lists are not
this post and were not imported. No names, stars or licences
are recorded for them and no credit-register entry is added.
If Abhishek shares the post link or screenshots of the
remaining slides, extraction can be done from that source in a
later batch, each project verified live and credited with
licence before any adaptation.

## 4. For the coordinator (RESUME/CODEX not edited)

Heads and Phase 24 COMPLETE sections of both files were checked
against the measured tree and are accurate (7,182 of 7,294;
shape incl. 500 test files (494 top-level), first-load
454,951 B; leftovers/gates honest). Two dated-section items
remain stale/ambiguous for consolidation:

- RESUME Phase 23 COMPLETE shape still says "494 test files
  (488 test_*.py)" — 494 was the total and 488 the top-level
  subset, so the parenthetical reads as if 488 were the total
  (first noted in P24-DOCS §5, still uncorrected). Suggested:
  "494 test files (488 top-level)".
- CODEX Phase 23 entries say LINK-DEVICE "phone QR page opens"
  (batch heading summary and Phase 23 COMPLETE batch list)
  without the real-phone-retest-pending qualifier that RESUME,
  README and CHANGELOG carry. Dated history, but worth an
  annotation at consolidation so it is not quoted as proven.

## 5. Honest leftovers (unchanged, stated plainly)

Windows QA fixes and link-device pairing still await Abhishek's
real laptop/phone retest — not claimed working. Live legs
unexercised here (real providers, mailbox, local engines, OAuth,
video/music, physical screen reader). Extraction has no JS
rendering; Thai/Lao spaceless search still long-run tokens;
cold start breadth-bound ~3.9 s CPU; colour scales/data bars/
icon sets/top-10 conditional rules not carried on sheet import;
inlet-filter timeout still sends unredacted (fail-closed is a
product decision). Instagram remaining teams UNVERIFIED.
4 Partials stay Partial. Gates stand: no push, no packaging,
white-box/black-box not started, flagged untouched, language
held.

## 6. Evidence

Isolated runner (`--cached-embeddings --scratch-dir
/dev/shm/p25-docs`): `test_docs_routes_drift.py`,
`test_p16_artwork.py`, `test_p11_palette.py`,
`test_skill_provenance.py`, `test_cluster_d_records.py`,
`test_p16_ref3_icons.py`, `test_extensibility_settings.py`,
`test_coverage_audit_batch6.py`, `test_stab10_design_slop.py`,
`test_p10_agent_live.py` — **176 passed, 1 skipped**
(`test-results/isolated-pytest-20261215-072154.log`); first-load
budget tests (`test_p14_perf.py` + `test_p12_perf.py`,
`-k "first_load or budget"`) — **2 passed**
(`test-results/isolated-pytest-20261215-072256.log`).
Checkers in-worktree all exit 0: `count_docs_numbers.py
--check-arch`, `audit_icons.py` clean, `check_skill_index.py` /
`check_skills.py` OK (46), `check_reference_inventory.py` valid
(95 entries). No code, CSS or JS touched; first-load unchanged
at 454,951 B gz.
