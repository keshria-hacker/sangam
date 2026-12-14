# P19-DOCS — docs accuracy audit against the Phase 18 tree

Branch `phase19/docs`, base `cf2ca44a` (Phase 18 COMPLETE).
Docs-only batch: no feature code changed, no new routes/tables/
settings/tools. Counts unchanged 729/4/0; 4 Partials stay Partial
(SG-0095, SG-0184, SG-0189, SG-0676); i18n held; flagged untouched
(voice cloning, FaceSwap, own-app analytics, OS tweaking); no
push/packaging/white-box/black-box. Dated history sections were
not rewritten; only claims presented as current were corrected.
This does not repeat the Phase 18 docs fixes — those were correct
against the Phase 17 tree they measured; the staleness below is
what Phase 18's own merges (routes +6, test files +6, UI round 11
CSS, milestone fixes) left behind in current-state claims.

## 1. Measured shape at base (tree, not memory)

Measured 2026-12-14 with `scripts/count_docs_numbers.py
--check-arch`, grep/count over the tree, the subset manifest, the
skill/icon/reference checkers, and the first-load gzip walk
replicated from `tests/test_p14_perf.py` (import graph from
`js/app.js` + the 8 shell files, gzip-9). The walk was validated
against the Phase 17 tree (`git archive a9fcd035`): it reproduces
452,367 B exactly there, so the Phase 18 figure below is the
same measurement, not a new method.

| Claim | Measured | Where pinned |
|---|---|---|
| `/api` routes | 1,323 | `tests/test_docs_routes_drift.py` pin + ARCH §13.2 rows |
| Route modules | 111 (4 helpers: chat_audio, chat_media, common, memory_access) | count script; §3.4 covers all |
| Tables | 182 | `__tablename__` grep (count script); §13.3 inventory |
| Alembic | 64 revisions, single head `p17cap1a2b3c` | versions dir chain walk |
| Frontend JS | 155 (1 app + 3 core + 113 features + 31 shared + 7 vendor) | count script |
| Test files | 461 (459 collectable; fixture + manual excluded) | `tests/**/test_*.py` |
| Feature tabs | 29 | `features/tabs/features.js` ids |
| Settings | 12 categories × 33 custom sections, 135 schema settings | count script + `settings_schema.js` keys |
| Agent tools | 65 | tool-surface pins (e.g. `test_p10_agent_live.py`) |
| Automation steps | 46 step types / 47-entry catalogue, 16 templates | `tests/test_p11_palette.py`; `graph_canvas.TEMPLATES` |
| Artwork | 20 images / 68 variants | `artwork.js` manifest widths; `tests/test_p16_artwork.py` |
| First-load | 453,383 B gz (budget <455,000) | gzip walk above; budget pinned in `test_p14_perf` |
| Subset icons | 179 named icons | `subset-manifest.json` used_codepoints + subset CSS `:before` names |
| Indexed skills | 46 (47 `SKILL.md` files; template-skill is a scaffold) | `scripts/check_skill_index.py` + `check_skills.py` |
| Theme tokens | 41 | `tests/test_extensibility_settings.py` |
| Diagram catalogue | 25 types | `backend/diagrams.py` CATALOGUE |
| Languages | 22 scheduled (12 + English full core, 10 core packs) | settings schema; i18n held |
| Traceability | 729 Implemented / 4 Partially / 0 Not of 733 | `FEATURE_TRACEABILITY.json` count |
| Dependencies | 30 direct, 148 installed | `docs/planning/SBOM.json` vs `requirements.txt` |
| Adapted-code rows | A1–A129 (A128/A129 extended in Phase 18, no new row) | register + notices |
| Reference inventory | 95 entries | `scripts/check_reference_inventory.py` |

First-load note: Phase 18's own records quote 453,332 B (the
P18-UI11 measurement). The milestone fix `3bbeed9f` then added a
`style.css` line (gallery real button), so the tree at Phase 18
close measures 453,383 B. The dated P18-UI11/Phase-18-complete
sections keep their number as history; every current-state claim
now says 453,383 B, and this note is the correction record.

## 2. Stale current-state claims fixed

- **README.md**: endpoint count 1,317 → 1,323; version story now
  ends with Phase 18 complete (shape 1,323/111/182/64/155/461,
  65 tools, 46 step types, first-load 453,383 B, suite 6,794 of
  6,906). The Phase 16/17 shape sentences stay as dated history.
- **ARCHITECTURE.md**: §15 heading/TOC now span Phase 18…6;
  §12.1 test files 456 → 461 and latest milestone Phase 17
  (6,728 of 6,840) → Phase 18 (6,794 of 6,906), Phase 17 kept as
  prior record; §15 current-shape intro Phase 17 close → Phase
  18 close (suite + first-load 452,367 → 453,383 B; the route
  ladder already reached 1323 via the merge seam); import-breadth
  line "at Phase 17 close" → Phase 18 close (111/182 unchanged).
- **docs/ALL_IN_ONE_COVERAGE.md**: snapshot note refreshed to
  Phase 18 close (1,323/111/182/Alembic 64/155/461/459, 65
  tools, 46 steps, 179 icons, 46 skills, 453,383 B gz; Phase 18
  capabilities named); dated addenda left as history.
- **docs/OPERATOR_RUNBOOK.md**: head counts 1,317 → 1,323 at
  Phase 18 close (§6 schema line 64/`p17cap1a2b3c`/182 verified
  already correct). **docs/STUDIO_AUDIT.md**: frozen-audit
  current pointer 1,317 → 1,323. **docs/TEST_EVIDENCE.md**:
  latest milestone Phase 17 → Phase 18 close.
  **docs/UI_SIMPLIFICATION.md**: Phase 19 refresh line added
  (29 tabs / Settings 12×33 / 135 settings / 155 JS / 6,794);
  earlier refresh lines kept.
- **docs/DESIGN.md**: OLED `--bg-base` line ref `style.css:5197`
  → `5211` after UI round 11 (values unchanged; the other line
  refs 23–27/81–92/104/129/149/219 re-read and correct; root
  `DESIGN.md` verified already correct at 179 icons).
- **THIRD_PARTY_NOTICES.md**: adapted-ideas range A1–A129
  through Phase 17 → through Phase 18 (§1 + footer); new §5 row
  recording the remaining Phase 18 batches (EVERYDAY/AUTO-AGENT/
  UI11/PERF-STRESS/DOCS) as Sangam-original with no new upstream
  source, A128/A129 extensions noted. Icon count 179 and the
  dependency record verified already correct.
- **docs/planning/ADAPTED_CODE_REGISTER.md**: head now states
  rows A1–A129 through Phase 18 with the A128/A129 extensions
  and no new row for the remaining batches.
- **docs/planning/CODEX_PROGRESS.md**: head pointer Phase 17
  complete shape → Phase 18 complete shape (1,323/461/453,383 B,
  suite 6,794 of 6,906); this batch's section appended.
  **RESUME.md**: head + superseded-table pointer first-load
  453,332/452,367 → 453,383 B; this batch's section appended.
  **CHANGELOG.md**: missing Phase 18 complete entry added under
  Unreleased (above the Phase 18 batch entries, matching the
  Phase 17 layout) plus this batch's entry.

Verified already-correct (no change): README tab list (29),
65 tools / 47 palette steps / 16 templates highlights, version
1.0.0 / FastAPI badge vs pin 0.141.1, ports, artwork 20/68,
settings 135, languages, tokens 41, diagram types 25, credits
skill count 46/47, duplication audit + SBOM (cluster-D pins
green), UI usability refresh line (29 / 12×33 / 135 / 12),
gates/leftovers wording (white-box gated, no packaging, flagged
not built, language held, 4 Partials named).

## 3. Reference honesty — remaining post teams: still UNVERIFIED

Unchanged from the Phase 18 record: the @leadgenman post's
remaining teams (UI/office/growth/safety) have no accessible
public transcription; other "30 Claude skills" lists are not
this post and were not imported. No names, stars or licences are
recorded for them and no credit-register entry is added. If
Abhishek shares the post link or screenshots of the remaining
slides, extraction can be done from that source in a later
batch, each project verified live and credited with licence
before any adaptation.

## 4. Evidence

Isolated runner (`--cached-embeddings --scratch-dir
/dev/shm/p19docs`): `test_docs_routes_drift.py`,
`test_p16_artwork.py`, `test_p11_palette.py`,
`test_skill_provenance.py`, `test_cluster_d_records.py`,
`test_p16_ref3_icons.py` — **33 passed, 1 skipped**; first-load
budget test + `test_extensibility_settings.py` — 109 passed +
6 setup errors (`OSError: [Errno 28] No space left on device`
on `/dev/shm` semaphores, shared machine), the errored API class
re-run alone in a fresh scratch dir — **7 passed**, so the set
is effectively **115 passed**. Checkers in-worktree all exit 0:
`count_docs_numbers.py --check-arch` (§3.4 covers all 111
modules), `audit_icons.py` clean, `check_skill_index.py` /
`check_skills.py` OK (46), `check_reference_inventory.py` valid
(95 entries).
