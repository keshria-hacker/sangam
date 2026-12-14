# P18-DOCS — docs accuracy + reference honesty (Phase 18)

Branch `phase18/docs`, base `a9fcd035` (Phase 17 complete).
Docs-only batch: no feature code changed, no new routes/tables/
settings/tools. Counts unchanged 729/4/0; 4 Partials stay Partial
(SG-0095, SG-0184, SG-0189, SG-0676); i18n held; flagged untouched
(voice cloning, FaceSwap, own-app analytics, OS tweaking); no
push/packaging/white-box. History sections were not rewritten;
only claims presented as current were corrected.

## 1. Measured shape at base (tree, not memory)

Measured 2026-12-14 with `scripts/count_docs_numbers.py
--check-arch`, grep/count over the tree, the subset manifest, the
skill/icon checkers, and the first-load gzip walk replicated from
`tests/test_p14_perf.py` (import graph from `js/app.js` + the 8
shell files, gzip-9):

| Claim | Measured | Where pinned |
|---|---|---|
| `/api` routes | 1,317 | `tests/test_docs_routes_drift.py` pin + ARCH §13.2 rows |
| Route modules | 111 (4 helpers: chat_audio, chat_media, common, memory_access) | count script; §3.4 covers all |
| Tables | 182 | `__tablename__` grep (count script); §13.3 inventory |
| Alembic | 64 revisions, single head `p17cap1a2b3c` | versions dir |
| Frontend JS | 155 (1 app + 3 core + 113 features + 31 shared + 7 vendor) | count script |
| Test files | 455 (453 collectable; fixture + manual excluded) | `tests/**/test_*.py` |
| Feature tabs | 29 | `features/tabs/features.js` ids |
| Settings | 12 categories × 33 custom sections, 135 schema settings | count script + `settings_schema.js` keys |
| Agent tools | 65 | tool-surface pins (e.g. `test_p10_agent_live.py`) |
| Automation steps | 46 step types / 47-entry catalogue, 16 templates | `tests/test_p11_palette.py`; `graph_canvas.TEMPLATES` |
| Artwork | 20 images / 68 variants | `artwork.js` manifest widths; `tests/test_p16_artwork.py` |
| First-load | 452,367 B gz (budget <455,000) | gzip walk above; budget pinned in `test_p14_perf` |
| Subset icons | 179 named icons | `subset-manifest.json` used_codepoints + subset CSS `:before` names |
| Indexed skills | 46 (47 `SKILL.md` files; template-skill is a scaffold) | `scripts/check_skill_index.py` + `check_skills.py` |
| Theme tokens | 41 | `tests/test_extensibility_settings.py` |
| Diagram catalogue | 25 types | `backend/diagrams.py` CATALOGUE |
| Languages | 22 scheduled (12 + English full core, 10 core packs) | settings schema; i18n held |
| Traceability | 729 Implemented / 4 Partially / 0 Not of 733 | `FEATURE_TRACEABILITY.json` count |

## 2. Stale current-state claims fixed

- **README.md**: Agents highlight 63 → 65 tools; Workflows
  highlight 46 steps (45 engine + subgraph) → 47 steps
  (46 engine + subgraph). The Phase 16 shape sentence and the
  Phase 10 "62 agent tools" line are dated history and stay,
  followed by the Phase 17 shape.
- **ARCHITECTURE.md**: §15 heading/TOC now span Phase 17…6;
  §1 result-schema coverage all 12 → all 65 (semantic validators
  clarified as the original 12); §2/§3.4 route modules
  110 → 111 and helpers 3 → 4 (`common.py` named); import-breadth
  line 110 modules/590 models/180 tables → 111 modules/182
  tables at Phase 17 close; §12.1 stale "three reference batches
  merged after that milestone / no new total" sentence replaced
  (Phase 17 total supersedes Phase 16); §13.3 intro 180 → 182
  tables and a duplicated regenerate comment removed (the
  inventory itself already listed 182); §15 current-shape intro
  Phase 16 close / 6,642 → Phase 17 close / 6,728 of 6,840.
- **docs/ALL_IN_ONE_COVERAGE.md**: snapshot note refreshed to
  Phase 17 close (1,317/111/182/Alembic 64/455/453, 65 tools,
  46 steps, 179 icons, 46 skills, 452,367 B gz); dated addenda
  below the table marked as dated records, left as history.
- **docs/OPERATOR_RUNBOOK.md**: head counts and §6 schema line
  1,302/62/`p13perf1a2b3`/180 → 1,317/111/64/`p17cap1a2b3c`/182.
- **docs/STUDIO_AUDIT.md**: frozen-audit current pointer
  1,300 → 1,317 routes. **docs/TEST_EVIDENCE.md**: latest
  milestone note Phase 9/10 → Phase 17 close.
  **docs/UI_SIMPLIFICATION.md** + **UI_USABILITY_AUDIT**: refresh
  lines brought to 29 tabs / Settings 12×33 / 135 settings /
  155 JS / 6,728.
- **docs/DESIGN.md**: OLED `--bg-base` line ref
  `style.css:5180` → `5197` (values unchanged; root `DESIGN.md`
  verified already correct at 179 icons).
- **THIRD_PARTY_NOTICES.md**: Font Awesome subset 182 → 179
  used icons; §1 adapted-ideas range A1–A5 → A1–A129 through
  Phase 17; new §5 row recording the Phase 17 remaining batches
  as Sangam-original with no new upstream source (everyday tools
  on already-credited pypdf + SangamQR/Nayuki tables).
- **THIRD_PARTY_CREDITS.md**: per-skill provenance basis
  43 skills / 44 files → 46 / 47 (the 46 rows were already
  complete; template-skill remains the scaffold with no row).
- **docs/planning/ADAPTED_CODE_REGISTER.md**: head now states
  rows A1–A129 through Phase 17 and that the cluster-D test
  guards reference directories only, not the row count;
  inventoried names 94 → 95 (re-scanned 2026-12-14: none of the
  95 names is a directory in the repo, no `cooking/`).
- **docs/planning/CODEX_PROGRESS.md**: head pointer Phase 13
  shape → Phase 17 complete shape. **RESUME.md**: superseded
  pointer added above the dated Phase 6 "Current repository
  state" table (table kept as history). **CHANGELOG.md**:
  Phase 17 complete entry gains the measured shape line;
  this batch's entry added under Unreleased.

Verified already-correct (no change): README tab list (29),
version 1.0.0 / FastAPI badge vs pin 0.141.1, ports, artwork
20/68, settings 135, languages, tokens 41, templates 16,
diagram types 25, dependency table vs `requirements.txt`/SBOM
(30 direct, 148 installed), duplication audit (64 revisions),
A128/A129 credit rows in register + notices.

## 3. Reference honesty — remaining post teams: still UNVERIFIED

Builder-toolkit rule stands: verify, adapt, credit, no branding
inside Sangam. The @leadgenman post's remaining teams
(UI/office/growth/safety) were re-checked 2026-12-14 with web
search for the handle + distinctive combinations of the 9 named
projects. No transcription of this post was found; results were
other, different "30 Claude skills" lists and generic plugin
indexes that do not establish this post's contents. Their
contents are **not** imported as the missing teams — attributing
them would be invention. No names, stars or licences are
recorded for the remaining teams, and no new credit-register
entry is added (nothing taken; A126–A129 stand). If Abhishek
shares the post link or screenshots of the remaining slides,
extraction can be done from that source in a later batch, with
each project verified live from its GitHub README and credited
with licence before any adaptation.

## 4. Evidence

Isolated runner (`--cached-embeddings --scratch-dir
/dev/shm/p18docs`): `test_docs_routes_drift.py`,
`test_p16_artwork.py`, `test_p11_palette.py`,
`test_skill_provenance.py`, `test_cluster_d_records.py`,
`test_p16_ref3_icons.py` — **33 passed, 1 skipped**; first-load
budget test + `test_extensibility_settings.py` — **115 passed**.
Checkers in-worktree all exit 0: `count_docs_numbers.py
--check-arch` (§3.4 covers all 111 modules), `audit_icons.py`
clean, `check_skill_index.py` / `check_skills.py` OK (46),
`check_reference_inventory.py` valid (95 entries).
