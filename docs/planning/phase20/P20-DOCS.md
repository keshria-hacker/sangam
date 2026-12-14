# P20-DOCS — docs accuracy audit against the Phase 19 tree

Branch `phase20/docs`, base `2acee703` (Phase 19 COMPLETE).
Docs-only batch: no feature code changed, no new routes/tables/
settings/tools. Counts unchanged 729/4/0; 4 Partials stay Partial
(SG-0095, SG-0184, SG-0189, SG-0676); i18n held; flagged untouched
(voice cloning, FaceSwap, own-app analytics, OS tweaking); no
push/packaging/white-box/black-box. Dated history sections were
not rewritten; only claims presented as current were corrected.
The Phase 19 milestone already moved README, ARCH §12.1/§13.2,
ALL_IN_ONE shape, runbook head, STUDIO_AUDIT pointer,
TEST_EVIDENCE and RESUME to Phase 19 close; the staleness below
is what that milestone pass left behind.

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
8 shell files, gzip-9), which reproduces the milestone figure
453,988 B exactly.

| Claim | Measured | Where pinned |
|---|---|---|
| `/api` routes | 1,327 | `tests/test_docs_routes_drift.py` pin + ARCH §13.2 rows |
| Route modules | 111 (4 helpers: chat_audio, chat_media, common, memory_access) | count script; §3.4 covers all |
| Tables | 182 | `__tablename__` grep (count script); §13.3 inventory |
| Alembic | 65 revisions, single head `p19auto1a2b3` | versions dir; head `down_revision` = `p17cap1a2b3c` |
| Frontend JS | 155 (1 app + 3 core + 113 features + 31 shared + 7 vendor) | count script |
| Test files | 467 (465 collectable; fixture + manual excluded) | `tests/**/test_*.py` |
| Feature tabs | 29 | count script (`features/tabs/features.js` ids) |
| Settings | 12 categories × 33 custom sections, 135 schema settings | count script + `settings_schema.js` `{ key:` count |
| Agent tools | 65 | `tests/test_p10_agent_live.py` pin |
| Automation steps | 46 step types / 47-entry catalogue, 16 templates | `tests/test_p11_palette.py`; `graph_canvas.TEMPLATES` |
| Artwork | 20 images / 68 variants | `tests/test_p16_artwork.py` |
| First-load | 453,988 B gz (budget <455,000) | gzip walk above; budget pinned in `test_p14_perf` |
| Subset icons | 179 named icons | `subset-manifest.json` used_codepoints |
| Indexed skills | 46 (47 `SKILL.md` files; template-skill is a scaffold) | `scripts/check_skill_index.py` + `check_skills.py` |
| Theme tokens | 41 | `tests/test_extensibility_settings.py` |
| Diagram catalogue | 25 types | `backend/diagrams.py` CATALOGUE |
| Languages | 22 scheduled (12 + English full core, 10 core packs) | settings schema; i18n held |
| Traceability | 729 Implemented / 4 Partially / 0 Not of 733 | `FEATURE_TRACEABILITY.json` observed_status count |
| Dependencies | 30 direct, 148 installed | `docs/planning/SBOM.json` |
| Adapted-code rows | A1–A129 (A128 extended in Phase 19, no new row) | register + notices |
| Reference inventory | 95 entries, none present as a repo-root directory | `scripts/check_reference_inventory.py` + directory scan |

## 2. Stale current-state claims fixed

- **ARCHITECTURE.md**: §15 heading/TOC now span Phase 19…6;
  §15 current-shape intro Phase 18 close (suite 6,794 of 6,906)
  → Phase 19 close (6,852 of 6,964, reconciled in 24 sections +
  integration), Phase 18 kept as prior record. The route ladder
  and shape numbers already reached Phase 19 via the milestone.
- **docs/planning/CODEX_PROGRESS.md**: head pointer Phase 18
  complete shape → Phase 19 complete shape (1,327/111/182/65/
  155/467, 65 tools, 46/47 steps, 453,988 B, suite 6,852 of
  6,964); this batch's section appended.
- **docs/OPERATOR_RUNBOOK.md**: §6 Alembic chain 64 revisions /
  head `p17cap1a2b3c` → 65 / `p19auto1a2b3` (head counts were
  already Phase 19). **docs/UI_SIMPLIFICATION.md**: Phase 20
  refresh line added (29 tabs / Settings 12×33 / 135 settings /
  155 JS / 6,852); earlier refresh lines kept.
- **docs/ALL_IN_ONE_COVERAGE.md**: snapshot capabilities
  Phases 3–18 → 3–19, Phase 19 capabilities named (chat Agent
  Plan first, office import fidelity, everyday export/import,
  database-enforced automation idempotency); shape already
  correct. **docs/DESIGN.md**: OLED `--bg-base` line ref
  `style.css:5211` → `5213` after UI round 12 + milestone fix
  (values unchanged; other line refs 23–27/81–92/104/129/149/
  219 re-read and correct).
- **THIRD_PARTY_NOTICES.md**: adapted-ideas range A1–A129
  through Phase 18 → through Phase 19 (§1 + footer); new §5 row
  recording the Phase 19 batches as Sangam-original with no new
  upstream source, A128 extension (P19-PLAN) noted. Icon count
  179 and the dependency record verified already correct.
- **docs/planning/ADAPTED_CODE_REGISTER.md**: head now states
  rows A1–A129 through Phase 19 with the A128 extension and no
  new row for the remaining batches; reference-directory
  re-scan refreshed (95 names, none present).
  **THIRD_PARTY_CREDITS.md**: per-skill count re-verified
  (46 rows / 47 `SKILL.md` files, 46 indexed skills).
- **CHANGELOG.md**: this batch's entry added under Unreleased.

Verified already-correct (no change): README (1,327 routes,
Phase 19 version story/shape/suite, 29 tabs, 65 tools, 47
palette steps, 16 templates, 41 tokens, version 1.0.0, FastAPI
badge vs pin 0.141.1, artwork 20/68, settings 135, languages,
gates/leftovers wording), ARCH §12.1 (467 files, Phase 19
milestone), RESUME head + superseded pointer, TEST_EVIDENCE
latest milestone, STUDIO_AUDIT current pointer, runbook head
counts, root `DESIGN.md` (179 icons), duplication audit + SBOM
(cluster-D pins green), 4 Partials named, white-box gated, no
packaging, flagged not built, language held.

## 3. Reference honesty — remaining post teams: still UNVERIFIED

Unchanged from the Phase 17/18/19 records: the @leadgenman
post's remaining teams (UI/office/growth/safety) have no
accessible public transcription; other "30 Claude skills"
lists are not this post and were not imported. No names, stars
or licences are recorded for them and no credit-register entry
is added. If Abhishek shares the post link or screenshots of
the remaining slides, extraction can be done from that source
in a later batch, each project verified live and credited with
licence before any adaptation.

## 4. Evidence

Isolated runner (`--cached-embeddings --scratch-dir
/dev/shm/s20docs`): `test_docs_routes_drift.py`,
`test_p16_artwork.py`, `test_p11_palette.py`,
`test_skill_provenance.py`, `test_cluster_d_records.py`,
`test_p16_ref3_icons.py`, `test_extensibility_settings.py` —
**147 passed, 1 skipped**; first-load budget test
(`test_p14_perf.py::test_first_load_text_budget_holds_with_font_subsets`)
— **1 passed**. Checkers in-worktree all exit 0:
`count_docs_numbers.py --check-arch` (§3.4 covers all 111
modules), `audit_icons.py` clean, `check_skill_index.py` /
`check_skills.py` OK (46), `check_reference_inventory.py`
valid (95 entries).
