# P33-DOCS — docs accuracy audit vs Phase 32-close tree

Branch `p33-docs`, base `97e3c65b` (Phase 32 COMPLETE). Docs-only
batch plus one drift-pin extension in an existing test file: no
feature code changed, no new routes/tables/settings/tools/test
files. Counts unchanged 729/4/0; 4 Partials stay Partial (SG-0095
by re-decision, SG-0184 + SG-0189 live-provider runs, SG-0676 live
real-time voice engine); i18n held; flagged untouched (voice
cloning, FaceSwap, own-app analytics, OS tweaking); no
push/packaging. Dated history sections were not rewritten; only
claims presented as current were corrected. RESUME.md,
CODEX_PROGRESS.md and CHANGELOG.md were not edited (coordinator
consolidates; no user-facing behaviour changed, so no changelog
entry); §4 records their check. ARCHITECTURE.md was edited only
where its current-state schema section lagged (item 1–2 below).

Phase 32's milestone consolidation updated README/ARCHITECTURE
shape + milestone, ALL_IN_ONE_COVERAGE, TEST_EVIDENCE,
UI_SIMPLIFICATION, REPO_COVERAGE, root DESIGN round ranges and the
credits intro range to Phase 32 close, but the ARCHITECTURE schema
section and the operator runbook still carried Phase 30
Alembic/table numbers, and the frozen-audit pointers, docs/DESIGN,
the notices §5/footer and the adapted-code register still sat at
Phase 31. That is the bulk of this sweep. Standing rule applied as
a credits audit only (Phase 32 recorded as original work, A130
still the last row); no new adaptation, no reference names
invented.

## 1. Measured shape at base (tree, not memory)

Measured 2026-12-16 in this worktree. Commands:
`scripts/count_docs_numbers.py` (+ `--check-arch`, exit 0);
`find tests -name 'test_*.py'` by directory; Alembic head from the
`down_revision` graph over
`mainfiles/backend/migrations/versions/*.py`; `settings_schema.js`
`{ key:` count; `FEATURE_TRACEABILITY.json` `observed_status`
count; subset-manifest `used_codepoints`;
`scripts/check_skill_index.py` / `check_skills.py` /
`check_reference_inventory.py` / `audit_icons.py` /
`design-slop-check.py` (all exit 0, venv python); first-load gzip
walk replicated from `tests/test_p26_perf_stress.py` (import graph
from `js/app.js` + the 8 shell files, gzip-9);
`graph_canvas.TEMPLATES` and `LAZY_ROUTE_MODULES` AST counts;
welcome-assets file/base count; SBOM list lengths.

Shape change from Phase 31 close (P32-DOCS base): test files
554 → 560 (548 → 554 top-level), tables 183 → 184, Alembic
67 (`p30auto1a2b3`) → 68 (`p32auto1a2b3`), lazy routes
84 modules / 1,037 routes (233 eager shared) → 90 / 1,132
(170 eager shared), first-load 448,144 → 448,154 B gz, milestone
7,762 of 7,899 → 7,832 of 7,969. Routes/modules/JS/tabs/tools/
steps/settings/artwork/icons/skills/credits unchanged.

| Claim | Measured | Where pinned |
|---|---|---|
| `/api` routes | 1,329 (method+path, §13.2 rows) | count script `endpoint_rows`; `test_docs_routes_drift.py` |
| Route modules | 111 (4 helpers: chat_audio, chat_media, common, memory_access) | count script; ARCH §3.4 `--check-arch` |
| Tables | 184 | count script (`__tablename__`); ARCH §13.3 |
| Alembic | 68 revisions, single head `p32auto1a2b3` | versions dir + down_revision graph |
| Frontend JS | 155 (1 app + 3 core + 113 features + 31 shared + 7 vendor) | count script |
| Test files | 560 `test_*.py` (554 top-level, 4 integration, 1 manual, 1 fixture) | find by directory |
| Feature tabs | 29 | count script |
| IA | 5 destinations, Work 11, Create 10, Knowledge 12, Library 5 | count script |
| Settings | 12 categories × 33 custom sections, 135 schema settings | count script + `{ key:` count |
| Agent tools | 65 | `test_p10_agent_live.py:142` pin |
| Automation steps | 46 step types / 47-entry catalogue, 16 templates | `test_p11_palette.py`; `TEMPLATES` AST = 16 |
| Artwork | 20 images / 68 variants | welcome-assets count (68 files, 20 bases); `test_p16_artwork.py` |
| First-load | 448,154 B gz (budget <455,000; 6,846 B headroom), 54 files (46-module graph + 8 shell) | gzip walk above, exact |
| Subset icons | 179 named icons | `subset-manifest.json` used_codepoints; `audit_icons.py` clean |
| Indexed skills | 46 (47 `SKILL.md` files; template-skill is a scaffold) | check_skill_index/check_skills OK (46) |
| Theme tokens | 41 | README/docs-DESIGN; `test_extensibility_settings.py` |
| Languages | 22 scheduled (12 + English full core, 10 core packs); held | README; `i18n.js` registry |
| Traceability | 729 Implemented / 4 Partially / 0 Not of 733 | FEATURE_TRACEABILITY.json count |
| Dependencies | 30 direct, 148 installed | `docs/planning/SBOM.json` list lengths |
| Adapted-code rows | A1–A130 (A130 = P29-REF design-guide; no new row since) | register + notices max-A scan |
| Reference inventory | 95 entries (23 reviewed / 43 mentioned-only / 29 not-reviewed) | `check_reference_inventory.py` valid, exit 0 |
| Lazy routes | 90 modules / 1,132 routes deferred, 170 eager shared | `backend/lazy_routes.py` AST count (90) + Phase 32 record |
| Coverage | 86.39% union (Q3-measured; not re-measured here), gate `fail_under=66` not raised | Q3 record; `pyproject.toml` |
| Version | 1.0.0 (`APP_VERSION`, pyproject) | `mainfiles/backend/config.py` |

Latest full-suite milestone (from RESUME/commit `97e3c65b`, not
re-run here): Phase 32 close 7,832 passed-equivalent / 0 genuine /
112 skipped of 7,969 collected (raw 7,826 / 31 / 112: 6 genuine
seam failures fixed and delta-verified 49 passed, 25 known
virtual-adapter LAN environment failures, pairing not claimed);
tabs 406 PASS + smoke 155 PASS; no single green full run claimed.

Startup/link-device instructions re-read against the tree and
found already current (no change): README Windows steps and
runbook §9 both state the clean cold-open (browser opens by
itself, up to about a minute, `start.bat`/`python start.py`, keep
window open), pull + `Ctrl+Shift+R` once, Link-your-phone card in
every state (off → Turn on phone linking; one restart needed;
no Wi-Fi/virtual-only or TLS-required → no QR on purpose, Check
again; reachable → QR on card or Pair a new device, exact address
under QR, Private-network firewall allow, single-use 5-minute
code, phone-page checklist), and pairing not claimed working
pending the real-phone retest. No stale contrary limit found for
Phase 32 features (defined names/LET/visual spill, run-now/
delegate/crew idempotency) in README/ARCHITECTURE/DESIGN/
docs-DESIGN/notices/runbook — the old LET/LAMBDA-unknown and
no-client-idempotency wordings are gone from current docs.

In-app help/plain-language text: grepped non-vendor frontend JS
for stale numeric claims (1,327 / 7,654 / 7,762 / 554 test /
560 test / Phase 31 / Phase 32 / UI round 24/25) and for
65 tools / 47 steps / 135 settings / 179 icons — no hits. No
in-app text needed fixing.

## 2. Stale current-state claims fixed (9)

1. **ARCHITECTURE.md** schema section: Alembic "67 revisions,
   single head `p30auto1a2b3` (Phase 30 …)" → "68 revisions,
   single head `p32auto1a2b3` (Phase 32 P32-AUTO-AGENT
   idempotency claims; Phase 30 …)".
2. **ARCHITECTURE.md** same section: "`target_metadata` is the
   full 183-table metadata (measured 2026-12-15 at Phase 30
   merge …)" → 184-table, measured 2026-12-16 at Phase 32 close.
   Also the milestone paragraph's verification "that followed"
   (read as after Phase 31) → "that followed Phase 30, before
   Phase 31".
3. **docs/OPERATOR_RUNBOOK.md** head counts: Phase 31 close /
   67 Alembic / 183 tables (560 test files already updated) →
   Phase 32 close, Phase 33 P33-DOCS / 68 / 184.
4. **docs/OPERATOR_RUNBOOK.md** §6: Alembic chain 67 revisions /
   `p30auto1a2b3` / 183 tables → 68 / `p32auto1a2b3` / 184.
5. **docs/AUDIT_2026-10-26.md / STUDIO_AUDIT.md** frozen-audit
   current-state pointers Phase 31 close → Phase 32 close
   (frozen bodies untouched).
6. **docs/DESIGN.md**: Phase 33 update line added — token line
   references re-read against the Phase 32-close tree:
   `style.css:23-27/81-92/104/129/149/219` still exact, OLED
   `--bg-base` moved `5237` → `5238`; token values unchanged;
   UI round 25 recorded in root `DESIGN.md`. The Colours line's
   OLED reference `style.css:5237` → `5238` likewise.
7. **THIRD_PARTY_NOTICES.md** §5: new Phase 32 row recording the
   phase as Sangam-original (defined names/LET/spill, search/
   extraction depth, run-now/delegate/crew idempotency, UI round
   25, everyday tools, lazy/perf, docs; no new row beyond A130);
   footer map line "Phase 30, verification and Phase 31 added no
   new row" → "… Phase 31 and Phase 32 added no new row" (intro
   already said through Phase 32).
8. **docs/planning/ADAPTED_CODE_REGISTER.md**: remaining
   Phase 18–31 batches → Phase 18–32 + verification/Q1–Q3
   Sangam-original, no new row.
9. **Drift pin** `test_current_shape_pointers_match_measured_tree`
   extended in the existing `tests/test_docs_routes_drift.py`
   (no new test file, so the 560 count stands): ARCH schema
   68/`p32auto1a2b3`/184-table and not 67/`p30auto1a2b3`, runbook
   68/184/`p32auto1a2b3` and no `p30auto1a2b3`, both frozen
   audits Phase 32 close and not Phase 31 close, docs/DESIGN
   P33-DOCS + OLED `style.css:5238`, notices Phase 32 row +
   footer, register Phase 18–32 — so these pointers cannot lag
   a phase behind README/ARCHITECTURE shape again.

Accompaniment (not a stale fix): **THIRD_PARTY_CREDITS.md**
per-skill count re-verified 2026-12-16 P33-DOCS (46 rows /
47 `SKILL.md`, 46 indexed). This record added.

Verified already-correct (no change): README Phase 32 clause and
Windows/QR steps, 29 tabs, 65 tools, 47 palette steps /
16 templates, 41 tokens, version 1.0.0, artwork 20/68, settings
135, languages-held wording, 4 Partials named honestly, no
packaging, flagged not built; ARCHITECTURE shape/milestone/
lazy/first-load pointers; root DESIGN round ranges 17–25/18–25/
19–25 incl. UI25 surfaces; ALL_IN_ONE_COVERAGE, TEST_EVIDENCE,
UI_SIMPLIFICATION, REPO_COVERAGE Phase 32 pointers; SECURITY.md
and the extensions/connectors guides carry no stale numeric
claims; SBOM 30/148; reference inventory 95 clean. Remaining
"Phase 31 close" / "7,762" / "183 tables" / "448,144" mentions
in the edited docs are dated per-phase history clauses, kept as
written.

## 3. Reference honesty — remaining post teams: still UNVERIFIED

Unchanged from the Phase 17–32 records: the Instagram post's
remaining teams have no accessible public transcription; no
names, stars or licences are recorded for them and no
credit-register entry is added. Reference / credit inventory
verified clean this batch: 95 entries (23 reviewed /
43 mentioned-only / 29 not-reviewed),
`check_reference_inventory.py` exit 0; credits stay in
THIRD_PARTY_NOTICES.md / ADAPTED_CODE_REGISTER.md, no other
project's name or branding inside Sangam.

## 4. For the coordinator (RESUME/CODEX/CHANGELOG not edited)

RESUME head already states Phase 32 close accurately (560 test
files (554 top-level), 184 tables, Alembic 68 `p32auto1a2b3`,
lazy 90/1,132 (170 eager shared), first-load 448,154 B gz,
7,832/7,969). CHANGELOG not touched: this batch changes no
user-facing behaviour, only stale doc pointers. Carried from
P25-DOCS §4, still open if the coordinator wants them: RESUME
Phase 23 COMPLETE shape parenthetical "(488 test_*.py)" reads as
if 488 were the total; CODEX Phase 23 LINK-DEVICE "phone QR page
opens" wording lacks the real-phone-retest-pending qualifier.
Neither was rewritten here (dated sections; head consolidation
is the coordinator's).

## 5. Evidence and honest leftovers

Evidence run (isolated,
`--scratch-dir /dev/shm/p33doc`): `test_docs_routes_drift.py`
(incl. the extended P33-DOCS pin), `test_p11_palette.py`,
`test_p16_artwork.py`, `test_extensibility_settings.py`,
`test_skill_provenance.py`, `test_coverage_audit_batch6.py` —
**140 passed**. Plus the check scripts in §1, all exit 0
(slop 0 FAIL / 1 deliberate WARN, icons clean, skills 46,
reference inventory 95 valid, `count_docs_numbers.py
--check-arch` exit 0).

Honest leftovers (unchanged, stated plainly): real Windows
laptop + real phone + firewall retest pending — pairing not
claimed working; owner path is pull, Ctrl+Shift+R once,
cold-open via `start.bat`, browser should open by itself within
about a minute. Live legs unexercised here (real providers,
mailbox, local engines, OAuth, video/music, yt-dlp live,
physical screen reader). Extraction has no JS rendering;
LAMBDA still unknown (defined names/LET/visual spill landed in
Phase 32); cold start breadth-bound on 170 eager routes
(survivable + messaged); coverage gate `fail_under=66` not
raised; Instagram remaining teams UNVERIFIED (no names
invented); 4 Partials stay Partial (SG-0095, SG-0184, SG-0189,
SG-0676). Counts 729/4/0, local only.
