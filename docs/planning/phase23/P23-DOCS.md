# P23-DOCS — docs accuracy audit against the Phase 22 tree

Branch `phase23/docs`, base `cfbe1150` (Phase 22 COMPLETE).
Docs-only batch: no feature code changed, no new routes/tables/
settings/tools. Counts unchanged 729/4/0; 4 Partials stay Partial
(SG-0095, SG-0184, SG-0189, SG-0676); i18n held; flagged untouched
(voice cloning, FaceSwap, own-app analytics, OS tweaking); no
push/packaging/white-box/black-box. Dated history sections were
not rewritten; only claims presented as current were corrected.
RESUME.md and CODEX_PROGRESS.md were not edited (coordinator
consolidates at the milestone).

Standing rule (Abhishek): all given projects/links are the
builder toolkit for building Sangam — verify, adapt, credit, no
branding inside. Applied here as a credits audit only; no new
adaptation in this batch.

## 1. Measured shape at base (tree, not memory)

Measured 2026-12-14 with `scripts/count_docs_numbers.py
--check-arch`, grep/count over the tree, the subset manifest,
the skill/icon/reference checkers, SBOM/traceability JSON, and
the first-load gzip walk replicated from
`tests/test_p14_perf.py` (import graph from `js/app.js` + the
8 shell files, gzip-9).

| Claim | Measured | Where pinned |
|---|---|---|
| `/api` routes | 1,327 | `tests/test_docs_routes_drift.py` pin + ARCH §13.2 rows |
| Route modules | 111 (4 helpers: chat_audio, chat_media, common, memory_access) | count script; §3.4 covers all |
| Tables | 182 | `__tablename__` grep (count script); §13.3 inventory |
| Alembic | 66 revisions, single head `p22auto1a2b3` | versions dir; head computed from `down_revision` graph |
| Frontend JS | 155 (1 app + 3 core + 113 features + 31 shared + 7 vendor) | count script |
| Test files | 485 (479 top-level, 4 integration, 1 manual + 1 fixture excluded) | `tests/**/test_*.py` |
| Feature tabs | 29 | count script (`features/tabs/features.js` ids) |
| Settings | 12 categories × 33 custom sections, 135 schema settings | count script + `settings_schema.js` `{ key:` count |
| Agent tools | 65 | `tests/test_p10_agent_live.py` pin |
| Automation steps | 46 step types / 47-entry catalogue, 16 templates | `tests/test_p11_palette.py` |
| Artwork | 20 images / 68 variants | `tests/test_p16_artwork.py` |
| First-load | 454,972 B gz (budget <455,000; 28 B headroom) | gzip walk above; budget pinned in `test_p12_perf`/`test_p14_perf` |
| Subset icons | 179 named icons | `subset-manifest.json` used_codepoints |
| Indexed skills | 46 (47 `SKILL.md` files; template-skill is a scaffold) | `scripts/check_skill_index.py` + `check_skills.py` |
| Theme tokens | 41 | `tests/test_extensibility_settings.py` |
| Languages | 22 scheduled (12 + English full core, 10 core packs) | settings schema; i18n held |
| Traceability | 729 Implemented / 4 Partially / 0 Not of 733 | `FEATURE_TRACEABILITY.json` observed_status count |
| Dependencies | 30 direct, 148 installed | `docs/planning/SBOM.json` |
| Adapted-code rows | A1–A129 (A129 extended in Phase 20/21, no new row) | register + notices |
| Reference inventory | 95 entries | `scripts/check_reference_inventory.py` |

## 2. Stale current-state claims fixed

- **README.md**: version story ended at Phase 21 — Phase 22
  clause added (ODS charts/filter/print + ODP crop, safe
  resumable search-index refresh, multi-process automation
  lease, UI round 15 keyboard journeys, colour-vision/
  subtitles/pattern/photo-details/watermark; shape 1,327/111/
  182/Alembic 66/155/485, first-load 454,972 B, suite 7,027 of
  7,139). Create row now names ODS charts/filter/print areas
  and ODP cropped pictures kept.
- **ARCHITECTURE.md**: §15 heading/TOC now span Phase 22…6;
  test-tree count 479 → 485 (tree diagram + §12.1, 479
  top-level); §12.1 latest milestone Phase 21 (6,944 of 7,056)
  → Phase 22 (7,027 of 7,139), Phase 21 kept as prior record;
  §15 current-shape intro moved to Phase 22 close (Alembic 66 /
  `p22auto1a2b3`, 485 test files, first-load 454,972 B), Phase
  21 kept in the prior-close ladder. **Merge duplication
  removed:** the startup-imports paragraph and the Alembic-chain
  paragraph each existed twice (one current copy, one stale
  Phase 20/21 copy, from parallel Phase 22 batches editing the
  same paragraphs); the stale copies are deleted and the kept
  copies' close pointers read Phase 22.
- **CHANGELOG.md**: the missing "Phase 22 complete" entry added
  (milestone shape/suite), plus this batch's P23-DOCS entry;
  existing entries untouched.
- **docs/ALL_IN_ONE_COVERAGE.md**: snapshot Phases 3–21 → 3–22,
  Phase 22 capabilities named, shape Alembic 65→66 / 479→485
  test files (479 top-level) / first-load 454,891→454,972 B.
  **docs/OPERATOR_RUNBOOK.md**: head counts and §6 Alembic
  65/`p19auto1a2b3` → 66/`p22auto1a2b3` (Phase 22 close).
  **docs/TEST_EVIDENCE.md**: latest milestone Phase 21 → Phase
  22 (7,027 of 7,139), Phase 21 as prior record.
  **docs/UI_SIMPLIFICATION.md**: Phase 23 refresh line added
  (7,027, UI round 15); earlier refresh lines kept.
  **docs/AUDIT_2026-10-26.md / STUDIO_AUDIT.md /
  REPO_COVERAGE.md**: current-state pointers Phase 21 close →
  Phase 22 close (frozen bodies untouched).
- **DESIGN.md** (root): UI round 15 keyboard journeys recorded
  in Do-and-do-not (canvas blocks/menus Tab/arrows/Enter/Escape,
  focus restored). **docs/DESIGN.md**: token line references
  re-read against the Phase 22 tree (`style.css:23-27/81-92/
  104/129/149/219/5213` all still exact; values unchanged).
- **THIRD_PARTY_NOTICES.md**: adapted-ideas range A1–A129
  through Phase 19 → through Phase 22 (§1 + footer); new §5 row
  recording the Phase 20–22 batches as Sangam-original with no
  new upstream source, A129 extension (P20/P21-EXTRACT) noted.
  **docs/planning/ADAPTED_CODE_REGISTER.md**: head now states
  rows A1–A129 through Phase 22 with the A129 extension and no
  new row. **THIRD_PARTY_CREDITS.md**: per-skill count
  re-verified (46 rows / 47 `SKILL.md` files, 46 indexed).

Verified already-correct (no change): README 29 tabs, 65 tools,
47 palette steps / 16 templates, 41 tokens, version 1.0.0,
FastAPI badge vs pin 0.141.1, artwork 20/68, settings 135,
languages, gates/leftovers wording, 4 Partials named; ARCH
§13.2/§13.3 inventories (drift pin green), root DESIGN.md 179
icons; SBOM 30/148; white-box gated, no packaging, flagged not
built, language held.

## 3. Reference honesty — remaining post teams: still UNVERIFIED

Unchanged from the Phase 17–22 records: the @leadgenman post's
remaining teams (UI/office/growth/safety) have no accessible
public transcription; other "30 Claude skills" lists are not
this post and were not imported. No names, stars or licences
are recorded for them and no credit-register entry is added.
If Abhishek shares the post link or screenshots of the
remaining slides, extraction can be done from that source in a
later batch, each project verified live and credited with
licence before any adaptation.

## 4. Evidence

Isolated runner (`--cached-embeddings --scratch-dir
/dev/shm/s23docs`): `test_docs_routes_drift.py`,
`test_p16_artwork.py`, `test_p11_palette.py`,
`test_skill_provenance.py`, `test_cluster_d_records.py`,
`test_p16_ref3_icons.py`, `test_extensibility_settings.py`,
`test_coverage_audit_batch6.py`, `test_stab10_design_slop.py`
— **163 passed, 1 skipped**; first-load budget tests
(`test_p14_perf.py` + `test_p12_perf.py`) — **2 passed**.
Checkers in-worktree all exit 0: `count_docs_numbers.py
--check-arch` (§3.4 covers all 111 modules), `audit_icons.py`
clean, `check_skill_index.py` / `check_skills.py` OK (46),
`check_reference_inventory.py` valid (95 entries),
`design-slop-check.py` 0 FAIL / 1 deliberate WARN.
