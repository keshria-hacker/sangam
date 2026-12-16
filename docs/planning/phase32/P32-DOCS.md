# P32-DOCS — docs accuracy audit vs Phase 31-close tree

Branch `p32-docs`, base `d7a7f4d4` (Phase 31 COMPLETE). Docs-only
batch plus one drift-pin extension in an existing test file: no
feature code changed, no new routes/tables/settings/tools/test
files. Counts unchanged 729/4/0; 4 Partials stay Partial (SG-0095
by re-decision, SG-0184 + SG-0189 live-provider runs, SG-0676 live
real-time voice engine); i18n held; flagged untouched (voice
cloning, FaceSwap, own-app analytics, OS tweaking); no
push/packaging. Dated history sections were not rewritten; only
claims presented as current were corrected. RESUME.md,
CODEX_PROGRESS.md, ARCHITECTURE.md and CHANGELOG.md were not
edited (coordinator consolidates); §4 records their check.

Phase 31's milestone consolidation updated RESUME/ARCHITECTURE/
README/CHANGELOG to Phase 31 close, but the docs/* snapshot
pointers, DESIGN round ranges and the credits intro range were
still at verification close / Phase 30 close. That is the bulk of
this sweep. Standing rule applied as a credits audit only (A130
range extended through Phase 31 as original work); no new
adaptation, no reference names invented.

## 1. Measured shape at base (tree, not memory)

Measured 2026-12-16 in this worktree. Commands:
`scripts/count_docs_numbers.py` (+ `--check-arch`, exit 0);
`find tests -name 'test_*.py'` by directory; Alembic head from the
`down_revision` graph over `mainfiles/backend/migrations/versions/*.py`;
`settings_schema.js` `{ key:` count; `FEATURE_TRACEABILITY.json`
`observed_status` count; subset-manifest `used_codepoints`;
`scripts/check_skill_index.py` / `check_skills.py` /
`check_reference_inventory.py` / `audit_icons.py` /
`design-slop-check.py` (all exit 0, venv python); first-load gzip
walk replicated from `tests/test_p26_perf_stress.py` (import graph
from `js/app.js` + the 8 shell files, gzip-9);
`graph_canvas.TEMPLATES` AST count; welcome-assets file count;
`LAZY_ROUTE_MODULES` AST count; SBOM list lengths.

Shape change from verification close (P31-DOCS base): test files
548 → 554 (542 → 548 top-level; Phase 31 test files), lazy routes
79 modules / 916 routes (344 eager) → 84 / 1,037 (233 eager
shared), milestone 7,654 of 7,766 → 7,762 of 7,899. Routes/
tables/Alembic/JS/tabs/tools/steps/settings/artwork/icons/skills/
credits/first-load unchanged.

| Claim | Measured | Where pinned |
|---|---|---|
| `/api` routes | 1,329 (method+path, §13.2 rows) | count script `endpoint_rows`; `test_docs_routes_drift.py` |
| Route modules | 111 (4 helpers: chat_audio, chat_media, common, memory_access) | count script; ARCH §3.4 `--check-arch` |
| Tables | 183 | count script (`__tablename__`); ARCH §13.3 |
| Alembic | 67 revisions, single head `p30auto1a2b3` | versions dir + down_revision graph |
| Frontend JS | 155 (1 app + 3 core + 113 features + 31 shared + 7 vendor) | count script |
| Test files | 554 `test_*.py` (548 top-level, 4 integration, 1 manual, 1 fixture) | find by directory |
| Feature tabs | 29 | count script |
| IA | 5 destinations, Work 11, Create 10, Knowledge 12, Library 5 | count script |
| Settings | 12 categories × 33 custom sections, 135 schema settings | count script + `{ key:` count |
| Agent tools | 65 | `test_p10_agent_live.py:142` pin |
| Automation steps | 46 step types / 47-entry catalogue, 16 templates | `test_p11_palette.py`; `TEMPLATES` AST = 16 |
| Artwork | 20 images / 68 variants | welcome-assets count (68 files, 20 bases); `test_p16_artwork.py` |
| First-load | 448,144 B gz (budget <455,000; 6,856 B headroom), 54 files (46-module graph + 8 shell) | gzip walk above, exact |
| Subset icons | 179 named icons | `subset-manifest.json` used_codepoints; `audit_icons.py` clean |
| Indexed skills | 46 (47 `SKILL.md` files; template-skill is a scaffold) | check_skill_index/check_skills OK (46) |
| Theme tokens | 41 | README/docs-DESIGN; `test_extensibility_settings.py` |
| Languages | 22 scheduled (12 + English full core, 10 core packs); held | README; `i18n.js` registry (12 full scheduled + English, 10 core) |
| Traceability | 729 Implemented / 4 Partially / 0 Not of 733 | FEATURE_TRACEABILITY.json count |
| Dependencies | 30 direct, 148 installed | `docs/planning/SBOM.json` list lengths |
| Adapted-code rows | A1–A130 (A130 = P29-REF design-guide; no new row since) | register + notices max-A scan |
| Reference inventory | 95 entries (23 reviewed / 43 mentioned-only / 29 not-reviewed) | `check_reference_inventory.py` valid, exit 0 |
| Lazy routes | 84 modules / 1,037 routes deferred, 233 eager shared | `backend/lazy_routes.py` AST count (84) + Phase 31 record |
| Coverage | 86.39% union (Q3-measured; not re-measured here), gate `fail_under=66` not raised | Q3 record; `pyproject.toml` |
| Version | 1.0.0 (`APP_VERSION`, pyproject) | `mainfiles/backend/config.py:21` |

Latest full-suite milestone (from RESUME, not re-run here): Phase
31 close 7,762 passed-equivalent / 0 genuine / 112 skipped of
7,899 collected (raw 7,754 / 33 / 112: 8 genuine seam pins fixed
and delta-verified 115 passed, 25 known virtual-adapter LAN
environment failures, pairing not claimed); tabs 406 PASS +
smoke 155 PASS; no single green full run claimed.

In-app help/plain-language text: grepped non-vendor frontend JS
for stale numeric claims (1,327 / 7,654 / 7,762 / 548 test /
554 test / Phase 30 / Phase 31 / UI round 23/24) and for
65 tools / 47 steps / 135 settings / 29 tabs / 20 artwork /
179 icons / 46 skills / 41 tokens / 16 templates — the only hits
were the accurate 22-scheduled-languages lines (`welcome.js`,
`personalization_section.js`, `settings_page.js`, `i18n.js`,
`settings_schema.js` language description: twelve full core, rest
greeting/welcome/navigation, RTL Urdu/Sindhi/Kashmiri/Arabic —
all match the `i18n.js` registry). Phase 31 surfaces are named
in-app already (Concrete mix / Solar panel options in `life.js`,
Drawing grid in `image.js`, OFFSET/INDIRECT in
`spreadsheet_core.js`). No in-app text needed fixing.

## 2. Stale current-state claims fixed (12)

1. **README** verification clause: "current shape … 548 test
   files (542 top-level)" → "shape then …" (the Phase 31 clause
   after it carries the current 554/548 shape; dated clauses stay).
2. **docs/ALL_IN_ONE_COVERAGE.md** snapshot verification close /
   Phases 3–30 / 548 test files (542) → Phase 31 close /
   Phases 3–31 + verification with Phase 31 capabilities named
   (formula parity, search/extraction, idempotency, UI round 24,
   everyday tools + drawing grid, lazy 84/1,037 (233 eager
   shared)) / 554 (548), tools/steps added to the shape line.
3. **docs/TEST_EVIDENCE.md** latest milestone Phase 30 (7,654)
   → Phase 31 (7,762 of 7,899, raw + seam/LAN classification,
   pairing not claimed), verification/coverage stated as the
   prior no-new-milestone record, Phase 30/29/28/27/26/25/24
   as priors.
4. **docs/UI_SIMPLIFICATION.md** refresh line added — Phase 32
   P32-DOCS: 7,762 passed-equivalent, UI round 24 surfaces.
5. **docs/REPO_COVERAGE.md** pointer Phase 3–30 + verification /
   verification close → Phase 3–31 + verification / Phase 31 close.
6. **docs/AUDIT_2026-10-26.md / STUDIO_AUDIT.md** frozen-audit
   current-state pointers verification close → Phase 31 close
   (frozen bodies untouched).
7. **docs/OPERATOR_RUNBOOK.md** head counts verification close /
   548 test files (542 top-level) → Phase 31 close (P32-DOCS) /
   554 (548); §9 cold-open/QR wording already current, pairing
   not claimed.
8. **DESIGN.md** (root): Do-list round ranges extended to UI
   round 24 — validation mark+focus (17–24), submit-once
   (18–24), unseen-state truth incl. home/doctor/notifications/
   inspector/analytics/shortcuts/setup-presets (19–24).
9. **docs/DESIGN.md**: Phase 32 update line added — token line
   references re-read against the Phase 31-close tree:
   `style.css:23-27/81-92/104/129/149/219` still exact, OLED
   `--bg-base` still `style.css:5237`; token values unchanged.
10. **THIRD_PARTY_NOTICES.md** intro: adapted-ideas range
    A1–A130 through Phase 30 + verification → through Phase 31
    (no new row since A130); new §5 row recording Phase 31 as
    Sangam-original; footer map line extended likewise.
11. **docs/planning/ADAPTED_CODE_REGISTER.md**: remaining
    Phase 18–30 batches → Phase 18–31 + verification/Q1–Q3
    Sangam-original, no new row.
12. **Drift pin** `test_current_shape_pointers_match_measured_tree`
    extended in the existing `tests/test_docs_routes_drift.py`
    (no new test file, so the 554 count stands): docs/*
    pointers (ALL_IN_ONE 554/548 + 84/1,037 + Phase 31 close,
    TEST_EVIDENCE Phase 31 7,762, OPERATOR_RUNBOOK 554/548 and
    not 548/542, UI_SIMPLIFICATION 7,762 + UI round 24, root
    DESIGN 17–24, NOTICES through Phase 31) must not lag a
    phase behind README/ARCHITECTURE again.

Accompaniment (not a stale fix): **THIRD_PARTY_CREDITS.md**
per-skill count re-verified 2026-12-16 P32-DOCS (46 rows /
47 `SKILL.md`, 46 indexed). This record added.

Verified already-correct (no change): README 29 tabs, 65 tools,
47 palette steps / 16 templates, 41 tokens, version 1.0.0,
artwork 20/68, settings 135, languages-held wording, 4 Partials
named honestly, no packaging, flagged not built, Windows
cold-open/QR steps, Phase 31 version-story clause (554/548,
84/1,037, 7,762); SECURITY.md and the extensions/connectors
guides carry no stale numeric claims; SBOM 30/148; reference
inventory 95 clean. Remaining "verification close" / "7,654" /
"548 test files (542" mentions in the edited docs are dated
per-phase history clauses, kept as written.

## 3. Reference honesty — remaining post teams: still UNVERIFIED

Unchanged from the Phase 17–31 records: the Instagram post's
remaining teams have no accessible public transcription; no
names, stars or licences are recorded for them and no
credit-register entry is added. Reference / credit inventory
verified clean this batch: 95 entries (23 reviewed /
43 mentioned-only / 29 not-reviewed),
`check_reference_inventory.py` exit 0; credits stay in
THIRD_PARTY_NOTICES.md / ADAPTED_CODE_REGISTER.md, no other
project's name or branding inside Sangam.

## 4. For the coordinator (RESUME/CODEX/ARCH/CHANGELOG not edited)

All four already state Phase 31 close accurately (RESUME head +
Phase 31 COMPLETE section: 554 test files (548 top-level),
lazy 84/1,037 (233 eager shared), first-load 448,144 B gz,
7,762/7,899; ARCHITECTURE latest-milestone + shape pointers,
drift pin green; CHANGELOG Phase 31 COMPLETE head). Nothing
stale found in them this batch. Carried from P25-DOCS §4, still
open if the coordinator wants them: RESUME Phase 23 COMPLETE
shape parenthetical "(488 test_*.py)" reads as if 488 were the
total; CODEX Phase 23 LINK-DEVICE "phone QR page opens" wording
lacks the real-phone-retest-pending qualifier. Neither was
rewritten here (dated sections; head consolidation is the
coordinator's).

## 5. Evidence and honest leftovers

Evidence run (isolated, `--cached-embeddings
--scratch-dir /dev/shm/p32docs`): `test_docs_routes_drift.py`
(incl. the extended P32-DOCS pin), `test_p11_palette.py`,
`test_p16_artwork.py`, `test_extensibility_settings.py`,
`test_skill_provenance.py`, `test_coverage_audit_batch6.py` —
**140 passed**. Plus the check scripts in §1, all exit 0
(slop 0 FAIL / 1 deliberate WARN, icons clean, skills 46,
reference inventory 95 valid, `count_docs_numbers.py
--check-arch` exit 0).

Honest leftovers (unchanged, stated plainly): real Windows
laptop + real phone + firewall retest pending — pairing not
claimed working; owner path is pull, Ctrl+Shift+R once,
cold-open via `start.bat`, browser should open by itself
within about a minute. Live legs unexercised here (real
providers, mailbox, local engines, OAuth, video/music, yt-dlp
live, physical screen reader). Extraction has no JS rendering;
no visual formula spill; LET/LAMBDA/defined names unknown;
automation run-now/agent delegate/crew start still no client
idempotency key; cold start breadth-bound on 233 eager routes
(survivable + messaged); coverage gate `fail_under=66` not
raised; Instagram remaining teams UNVERIFIED (no names
invented); 4 Partials stay Partial (SG-0095, SG-0184, SG-0189,
SG-0676). Counts 729/4/0, local only.
