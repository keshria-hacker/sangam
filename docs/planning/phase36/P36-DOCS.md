# P36-DOCS — docs accuracy audit vs Phase 35-close tree

Branch `p36-docs`, base `684d0db5` (Phase 35 COMPLETE). Docs-only
batch plus one drift-pin extension in an existing test file: no
feature code changed, no new routes/tables/settings/tools/test
files. Counts unchanged 729/4/0; 4 Partials stay Partial (SG-0095
by re-decision, SG-0184 + SG-0189 live-provider runs, SG-0676 live
real-time voice engine); i18n held; flagged untouched (voice
cloning, FaceSwap, own-app analytics, OS tweaking); no
push/packaging. Dated history sections were not rewritten; only
claims presented as current were corrected. P35-DOCS fixes were
not redone — the Phase 35 milestone consolidation had already
moved README/ARCHITECTURE shape + milestone, coverage/evidence/
runbook/UI heads, frozen-audit pointers, REPO_COVERAGE, notices,
register and credits to Phase 35 close, and re-measurement here
confirms those numbers; this sweep fixes what that consolidation
and the Phase 35 batches themselves left lagging.

## 1. Measured shape at base (tree, not memory)

Measured 2026-12-16 in this worktree. Commands:
`scripts/count_docs_numbers.py` (+ `--check-arch`, exit 0);
`find tests -name 'test_*.py'` by directory; Alembic versions dir
(68 files, head `p32auto1a2b3`); `settings_schema.js` `{ key:`
count; `FEATURE_TRACEABILITY.json` `observed_status` count;
subset-manifest `used_codepoints`; `scripts/check_skill_index.py`
/ `check_skills.py` / `check_reference_inventory.py` /
`audit_icons.py` / `design-slop-check.py` (all exit 0, venv
python; slop 0 FAIL / 1 deliberate WARN); `LAZY_ROUTE_MODULES`
AST count; welcome-assets file count; SBOM list lengths;
`git rev-list --count HEAD` = 1,544; first-load by the repo's
static-graph gzip-9 method (`tests/test_p26_perf_stress.py` graph
+ fixed asset set: 46 graph modules + 8 fixed assets = 54 files).

Shape change from Phase 34 close (all already recorded by the
Phase 35 consolidation, confirmed here): test files 572 → 578
(566 → 572 top-level), lazy routes 98 modules / 1,220 routes
(97 eager shared, 1 eager public) → 100 / 1,267 (51 eager
shared, 0 eager public), milestone 7,975 of 8,112 → 8,041 of
8,178, **first-load 448,751 B gz unchanged** (UI round 28's
three canvas modules are lazy, outside the 46-module graph;
style.css/chat.js unchanged — the P35-DOCS correction stands,
no new correction needed). Routes/modules/tables/Alembic/JS/
tabs/tools/steps/settings/artwork/icons/skills/credits
unchanged.

| Claim | Measured | Where pinned |
|---|---|---|
| `/api` routes | 1,329 (method+path, §13.2 rows) | count script `endpoint_rows`; `test_docs_routes_drift.py` |
| Route modules | 111 (4 helpers: chat_audio, chat_media, common, memory_access) | count script; ARCH §3.4 `--check-arch` |
| Tables | 184 | count script (`__tablename__`); ARCH §13.3 |
| Alembic | 68 revisions, single head `p32auto1a2b3` | versions dir |
| Frontend JS | 155 (1 app + 3 core + 113 features + 31 shared + 7 vendor) | count script |
| Test files | 578 `test_*.py` (572 top-level, 4 integration, 1 manual, 1 fixture) | find by directory |
| Feature tabs | 29 | count script |
| IA | 5 destinations, Work 11, Create 10, Knowledge 12, Library 5 | count script |
| Settings | 12 categories × 33 custom sections, 135 schema settings | count script + `{ key:` count |
| Agent tools | 65 | `test_p10_agent_live.py:142` pin |
| Automation steps | 46 step types / 47-entry catalogue | `test_p11_palette.py` |
| Artwork | 20 images / 68 variants | welcome-assets count (68 files); `test_p16_artwork.py` |
| First-load | **448,751 B gz** (budget <455,000, headroom 6,249; 249 B to the <449,000 bound), re-measured here, unchanged from Phase 34 close | gzip walk; `test_p26_perf_stress.py` bound <449,000 |
| Subset icons | 179 named icons | `subset-manifest.json` used_codepoints; `audit_icons.py` clean |
| Indexed skills | 46 (47 `SKILL.md` files; template-skill is a scaffold) | check_skill_index/check_skills OK (46) |
| Languages | 22 scheduled (12 + English full core, 10 core packs); held | README; `i18n.js` registry |
| Traceability | 729 Implemented / 4 Partially / 0 Not of 733 | FEATURE_TRACEABILITY.json count |
| Dependencies | 30 direct, 148 installed | `docs/planning/SBOM.json` list lengths |
| Adapted-code rows | A1–A130 (A130 = P29-REF design-guide; no new row since) | register + notices max-A scan |
| Reference inventory | 95 entries (23 reviewed / 43 mentioned-only / 29 not-reviewed) | `check_reference_inventory.py` valid, exit 0 |
| Lazy routes | 100 modules (AST) / 1,267 routes deferred, 51 eager shared, 0 eager public | `backend/lazy_routes.py` AST count (100) + Phase 35 record |
| Coverage | 86.39% union (Q3-measured; not re-measured here), gate `fail_under=66` not raised | Q3 record; `pyproject.toml` |
| Version | 1.0.0 (`APP_VERSION`, pyproject) | `mainfiles/backend/config.py` |
| Local commits | 1,544 at base `684d0db5` | `git rev-list --count HEAD` |

Latest full-suite milestone (from RESUME/commit `684d0db5`, not
re-run here): Phase 35 close 8,041 passed-equivalent / 0 genuine /
112 skipped of 8,178 collected (raw 8,037 / 29 / 112: 4 genuine
seam pins fixed + delta-verified, 25 known virtual-adapter LAN
environment failures, pairing not claimed); tabs 406 PASS +
smoke 155 PASS; no single green full run claimed.

Startup/link-device instructions re-read against the tree
(`start.py`: 180 s readiness wait `READY_TIMEOUT_SECONDS`,
browser auto-open on ready, foreign port holder reported never
killed, ports 5500/8001; `devices.js` + `devices_routes.py`
link-card states off / loopback_only / no_lan_address /
virtual_only / tls_required_not_serving / reachable / unknown,
Turn on phone linking, Check again, QR + exact address,
single-use 5-minute code, "Phone page not opening?" checklist)
and found already current (no change): README Windows steps and
runbook §9 both state the clean cold-open (browser opens by
itself, up to about a minute, `start.bat`/`python start.py`,
keep window open), pull + `Ctrl+Shift+R` once, Link-your-phone
card in every state, Private-network firewall allow, phone-page
checklist, and pairing not claimed working pending the
real-phone retest; the owner's Phase 32 pull stays unconfirmed
(Phase 33+ local, no push without a fresh instruction).

In-app help/plain-language text: grepped non-vendor frontend JS
for stale numeric claims (448,751 / 448,154 / 7,975 / 8,041 /
572 test / 578 test / Phase 34 / Phase 35) — no hits. No in-app
text needed fixing.

## 2. Stale current-state claims fixed (6 groups)

1. **DESIGN.md round ranges lagged UI round 28**: double-submit
   range 18–27 → 18–28 (UI28: lint/load-more fire once,
   double-clicks no longer add twice, siblings disabled during
   save) and unseen-states range 19–27 → 19–28, with a canvas
   clause added (edits during a save stay unsaved, downloading
   is not saving, stale preview never exported as current). The
   17–28 field-focus range was already right.
2. **ARCHITECTURE §15 heading + TOC** still stopped at
   "Verification + Q1–Q3 refinement, Phase 30, Phase 29, …"
   although the section's chronicle now runs through Phase 35,
   and the TOC anchor (`#15-recent-additions-phase-28-…`) matched
   neither. Heading and TOC now read "Recent Additions (Phase 35
   to Phase 6 onwards — Dec 2026 programme and stabilisation)"
   with the matching anchor; no other file links to the old
   anchor (checked), dated body untouched.
3. **ARCHITECTURE §12.1 prior records**: "The Phase 29 milestone
   … and Phase 28 milestone … are the prior records; the Phase 30
   total above supersedes them" sat under the Phase 35 headline
   → Phase 34 (7,975 of 8,112), Phase 33 (7,907 of 8,044) and
   Phase 32 (7,832 of 7,969) are the prior records; the Phase 35
   total supersedes them.
4. **ARCHITECTURE tail P35-UI28 paragraph** still called the
   448,154 B first-load figure a "seam for the coordinator"
   after P35-DOCS resolved it → now states the seam was resolved
   by P35-DOCS and 448,751 B is the Phase 34/35-close value
   (re-measured unchanged here).
5. **THIRD_PARTY_NOTICES.md §5 row order**: the Phase 33 row sat
   before the Phase 32 row → swapped into phase order (32, 33,
   34, 35); row text unchanged, still no new row beyond A130.
6. **Re-verification pointers**: docs/DESIGN.md P36-DOCS update
   line — token refs `style.css:23-27/81-92/104/129/149/219`
   still exact, OLED `--bg-base` still `style.css:5242` (UI28
   touched no CSS; first-load unchanged), token values
   unchanged; THIRD_PARTY_CREDITS.md per-skill count re-verified
   P36-DOCS (46 rows / 47 `SKILL.md`, 46 indexed).

Accompaniment: **drift pin**
`test_current_shape_pointers_match_measured_tree` extended in the
existing `tests/test_docs_routes_drift.py` (no new test file, so
the 578 count stands; credits needle moved P35-DOCS → P36-DOCS):
DESIGN 18–28 / 19–28 / canvas-UI28 clause, ARCH §15 Phase 35
heading + anchor, §12.1 Phase 35 supersedes (and not Phase 30),
seam-resolved clause, notices §5 phase order, docs/DESIGN
P36-DOCS — so the UI-round, heading and prior-record lags cannot
return.

Verified already-correct (no change): README Windows/QR/
snapshot steps and Phase 35 clause, 29 tabs, 65 tools, 46 steps
/ 47 catalogue, version 1.0.0, FastAPI badge 0.141 vs
`fastapi==0.141.1`, artwork 20/68, settings 135, languages-held
wording (12 + English full / 10 core packs), 4 Partials named
honestly, no packaging, flagged not built; ARCHITECTURE
milestone/shape/lazy pointers, §13.2 route table (drift test)
and Phase 35 capability text (`_xlpm.`/ODS names, spoken-year/
landline/form-controls extraction, compare/approval
exactly-once rows); runbook head counts, §9 cold-open/link
steps, §10 snapshot/Ask-Deny wording and 1,544 commits;
ALL_IN_ONE_COVERAGE / TEST_EVIDENCE / UI_SIMPLIFICATION heads,
frozen audits, REPO_COVERAGE (all Phase 35 close); notices
through-Phase-35 intro + Phase 35 row + footer, register
Phase 18–35; SECURITY.md and the extensions/connectors guides
carry no stale numeric claims; SBOM 30/148; reference inventory
95 clean; AGENTS.md RESUME size "~9,300 lines" (measured
9,284). Remaining "Phase 34 close" / "448,154" / "7,975"
mentions in the edited docs are dated per-phase history
clauses, kept as written.

## 3. Reference honesty — remaining post teams: still UNVERIFIED

Unchanged from the Phase 17–35 records: the Instagram post's
remaining teams have no accessible public transcription; no
names, stars or licences are recorded for them and no
credit-register entry is added. Reference / credit inventory
verified clean this batch: 95 entries (23 reviewed /
43 mentioned-only / 29 not-reviewed),
`check_reference_inventory.py` exit 0; credits stay in
THIRD_PARTY_NOTICES.md / ADAPTED_CODE_REGISTER.md (A1–A130, no
new row), no other project's name or branding inside Sangam.
Phase 35 recorded as original work; no new adaptation.

## 4. Evidence and honest leftovers

Evidence run (isolated, `--scratch-dir /dev/shm/p36docs`):
`test_docs_routes_drift.py` (incl. the extended P36-DOCS pin) +
neighbours `test_p11_palette.py`, `test_p16_artwork.py`,
`test_extensibility_settings.py`, `test_skill_provenance.py`,
`test_coverage_audit_batch6.py`, `test_p26_perf_stress.py` —
**145 passed** (first run 1 failed / 144 passed: the new pin's
"UI rounds 18–28" needle is split by a line break in DESIGN.md;
needle corrected to "18–28", prose unchanged, clean re-run).
Plus the check scripts in §1, all exit 0 (slop 0 FAIL / 1
deliberate WARN, icons clean, skills 46, reference inventory 95
valid, `count_docs_numbers.py --check-arch` exit 0), and the
first-load gzip walk (§1).

Honest leftovers (unchanged, stated plainly): real Windows
laptop + real phone + firewall retest pending — pairing not
claimed working, owner's Phase 32 pull unconfirmed; owner path
is pull, Ctrl+Shift+R once, cold-open via `start.bat`, browser
should open by itself within about a minute. Live legs
unexercised here (real providers, mailbox, local engines,
OAuth, video/music, yt-dlp live, physical screen reader).
Extraction has no JS rendering; LibreOffice cannot calculate
LAMBDA helpers and drops name-referencing series in conversion
(Sangam files unaffected); `_xlpm.` not verified against real
Excel; compare/debate/council long replays bounded by
run-record caps; cold start breadth-bound on 51 eager routes
(survivable + messaged); first-load bound <449,000 has only
249 B left before it trips (budget <455,000 still holds);
coverage gate `fail_under=66` not raised; Instagram remaining
teams UNVERIFIED (no names invented); 4 Partials stay Partial
(SG-0095, SG-0184, SG-0189, SG-0676). Counts 729/4/0, local
only.
