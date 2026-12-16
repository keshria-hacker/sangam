# P34-DOCS — docs accuracy audit vs Phase 33-close tree

Branch `p34-docs`, base `552c7cc7` (Phase 33 COMPLETE). Docs-only
batch plus one drift-pin extension in an existing test file: no
feature code changed, no new routes/tables/settings/tools/test
files. Counts unchanged 729/4/0; 4 Partials stay Partial (SG-0095
by re-decision, SG-0184 + SG-0189 live-provider runs, SG-0676 live
real-time voice engine); i18n held; flagged untouched (voice
cloning, FaceSwap, own-app analytics, OS tweaking); no
push/packaging. Dated history sections were not rewritten; only
claims presented as current were corrected. RESUME.md,
CODEX_PROGRESS.md and ARCHITECTURE.md were not edited
(coordinator consolidates; §4 records their check).

Phase 33's milestone consolidation updated README/ARCHITECTURE
shape + milestone, ALL_IN_ONE_COVERAGE, TEST_EVIDENCE,
UI_SIMPLIFICATION, root DESIGN round ranges and the runbook head
counts to Phase 33 close, but the frozen-audit pointers,
REPO_COVERAGE, docs/DESIGN, the notices intro/§5/footer, the
adapted-code register and the credits re-verification line still
sat at Phase 32. That lag, plus the missing owner-facing
explanation of snapshot pushes and Ask/Deny-only GitHub
permission, is this sweep. Standing rule applied as a credits
audit only (Phase 33 recorded as original work, A130 still the
last row); no new adaptation, no reference names invented.

## 1. Measured shape at base (tree, not memory)

Measured 2026-12-16 in this worktree. Commands:
`scripts/count_docs_numbers.py` (+ `--check-arch`, exit 0);
`find tests -name 'test_*.py'` by directory; Alembic head from
the `down_revision` graph over
`mainfiles/backend/migrations/versions/*.py`; `settings_schema.js`
`{ key:` count; `FEATURE_TRACEABILITY.json` `observed_status`
count; subset-manifest `used_codepoints`;
`scripts/check_skill_index.py` / `check_skills.py` /
`check_reference_inventory.py` / `audit_icons.py` /
`design-slop-check.py` (all exit 0, venv python);
`LAZY_ROUTE_MODULES` AST count; welcome-assets file/base count;
SBOM list lengths; `git rev-list --count HEAD` = 1,512.

Shape change from Phase 32 close (P33-DOCS base): test files
560 → 566 (554 → 560 top-level), lazy routes 90 modules / 1,132
routes (170 eager shared) → 94 / 1,169 (147 eager shared),
milestone 7,832 of 7,969 → 7,907 of 8,044. Routes/modules/
tables/Alembic/JS/tabs/tools/steps/settings/artwork/icons/
skills/credits/first-load unchanged.

| Claim | Measured | Where pinned |
|---|---|---|
| `/api` routes | 1,329 (method+path, §13.2 rows) | count script `endpoint_rows`; `test_docs_routes_drift.py` |
| Route modules | 111 (4 helpers: chat_audio, chat_media, common, memory_access) | count script; ARCH §3.4 `--check-arch` |
| Tables | 184 | count script (`__tablename__`); ARCH §13.3 |
| Alembic | 68 revisions, single head `p32auto1a2b3` | versions dir + down_revision graph |
| Frontend JS | 155 (1 app + 3 core + 113 features + 31 shared + 7 vendor) | count script |
| Test files | 566 `test_*.py` (560 top-level, 4 integration, 1 manual, 1 fixture) | find by directory |
| Feature tabs | 29 | count script |
| IA | 5 destinations, Work 11, Create 10, Knowledge 12, Library 5 | count script |
| Settings | 12 categories × 33 custom sections, 135 schema settings | count script + `{ key:` count |
| Agent tools | 65 | `test_p10_agent_live.py:142` pin |
| Automation steps | 46 step types / 47-entry catalogue, 16 templates | `test_p11_palette.py` |
| Artwork | 20 images / 68 variants | welcome-assets count (68 files, 20 bases); `test_p16_artwork.py` |
| First-load | 448,154 B gz (budget <455,000), Phase 33-close record; unchanged since Phase 32 | RESUME/README/ARCH pin; `test_p26_perf_stress.py` bound |
| Subset icons | 179 named icons | `subset-manifest.json` used_codepoints; `audit_icons.py` clean |
| Indexed skills | 46 (47 `SKILL.md` files; template-skill is a scaffold) | check_skill_index/check_skills OK (46) |
| Theme tokens | 41 | README/docs-DESIGN; `test_extensibility_settings.py` |
| Languages | 22 scheduled (12 + English full core, 10 core packs); held | README; `i18n.js` registry |
| Traceability | 729 Implemented / 4 Partially / 0 Not of 733 | FEATURE_TRACEABILITY.json count |
| Dependencies | 30 direct, 148 installed | `docs/planning/SBOM.json` list lengths |
| Adapted-code rows | A1–A130 (A130 = P29-REF design-guide; no new row since) | register + notices max-A scan |
| Reference inventory | 95 entries (23 reviewed / 43 mentioned-only / 29 not-reviewed) | `check_reference_inventory.py` valid, exit 0 |
| Lazy routes | 94 modules / 1,169 routes deferred, 147 eager shared | `backend/lazy_routes.py` AST count (94) + Phase 33 record |
| Coverage | 86.39% union (Q3-measured; not re-measured here), gate `fail_under=66` not raised | Q3 record; `pyproject.toml` |
| Version | 1.0.0 (`APP_VERSION`, pyproject) | `mainfiles/backend/config.py` |
| Local commits | 1,512 at base `552c7cc7` | `git rev-list --count HEAD` |

Latest full-suite milestone (from RESUME/commit `552c7cc7`, not
re-run here): Phase 33 close 7,907 passed-equivalent / 0 genuine /
112 skipped of 8,044 collected (raw 7,900 / 32 / 112: 7 genuine
seam failures fixed and delta-verified, 25 known virtual-adapter
LAN environment failures, pairing not claimed); tabs 406 PASS +
smoke 155 PASS; no single green full run claimed.

Startup/link-device instructions re-read against the tree
(`start.py` launcher wait/auto-open; `devices.js` link-card
states off / loopback_only / no_lan_address / virtual_only /
tls_required_not_serving / reachable / unknown) and found
already current (no change): README Windows steps and runbook
§9 both state the clean cold-open (browser opens by itself, up
to about a minute, `start.bat`/`python start.py`, keep window
open), pull + `Ctrl+Shift+R` once, Link-your-phone card in
every state (off → Turn on phone linking; one restart needed;
no Wi-Fi/virtual-only or TLS-required → no QR on purpose, Check
again; reachable → QR on card or Pair a new device, exact
address under QR, Private-network firewall allow, single-use
5-minute code, phone-page checklist), and pairing not claimed
working pending the real-phone retest. No stale contrary limit
found for Phase 33 features (named-ranges manager/name-fed
lists+charts/LAMBDA, streaming/team/crew-rerun idempotency) in
README/ARCHITECTURE/DESIGN/docs-DESIGN/notices/runbook.

In-app help/plain-language text: grepped non-vendor frontend JS
for stale numeric claims (1,327 / 7,832 / 7,907 / 560 test /
566 test / Phase 32 / Phase 33 / UI round 25/26) — no hits. No
in-app text needed fixing.

## 2. Stale current-state claims fixed (8 groups)

1. **docs/AUDIT_2026-10-26.md / STUDIO_AUDIT.md** frozen-audit
   current-state pointers Phase 32 close → Phase 33 close
   (frozen bodies untouched).
2. **docs/REPO_COVERAGE.md**: capability-map pointer "Phase
   3–32 + verification … snapshot note refreshed … Phase 32
   close" → Phase 3–33 / Phase 33 close (ALL_IN_ONE_COVERAGE
   itself was already refreshed at Phase 33 close).
3. **THIRD_PARTY_NOTICES.md** intro: adapted-idea rows "through
   Phase 32 (no new row since A130)" → through Phase 33.
4. **THIRD_PARTY_NOTICES.md** §5: new Phase 33 row recording the
   phase as Sangam-original (named-ranges manager/name-fed
   lists+charts/bounded LAMBDA, amount/time search +
   mislabelled-type/date-honest extraction, streaming/team/
   crew-rerun idempotency, UI round 26, everyday tools,
   lazy/perf, docs; no new row beyond A130); footer map line
   "Phase 30, verification, Phase 31 and Phase 32 added no new
   row" → "… Phase 32 and Phase 33 added no new row".
5. **docs/planning/ADAPTED_CODE_REGISTER.md**: remaining
   Phase 18–32 batches → Phase 18–33 + verification/Q1–Q3
   Sangam-original, no new row.
6. **docs/DESIGN.md**: Phase 34 P34-DOCS update line added —
   token line references re-read against the Phase 33-close
   tree: `style.css:23-27/81-92/104/129/149/219` still exact,
   OLED `--bg-base` still `style.css:5238`; token values
   unchanged; UI round 26 recorded in root `DESIGN.md`.
7. **GitHub snapshot-push + Ask/Deny explanation** (missing,
   owner-hit twice): new `docs/OPERATOR_RUNBOOK.md` §10 and a
   short README Windows bullet — pushes travel as snapshots,
   so GitHub shows far fewer commits than the build machine
   (dated example: 442 on GitHub vs 1,496 local after the
   Phase 32 push; 1,512 local at Phase 33 close) while the
   code is the same, verified file-by-file; updating is one
   `git pull` + start + `Ctrl+Shift+R` once. The Muse app
   GitHub permission offers only **Ask** and **Deny** — there
   is no Allow option, so docs must never advise setting
   Write → Allow; with Ask each chunk of the one push asks
   once (chunks kept as large as possible; all local commits
   done first), and no push happens without a fresh owner
   instruction.
8. **Drift pin** `test_current_shape_pointers_match_measured_tree`
   extended in the existing `tests/test_docs_routes_drift.py`
   (no new test file, so the 566 count stands): frozen audits +
   REPO_COVERAGE Phase 33 close and not Phase 32 close,
   docs/DESIGN P34-DOCS + OLED `style.css:5238`, notices
   through-Phase-33 intro + Phase 33 row + footer, register
   Phase 18–33, credits P34-DOCS, README + runbook snapshot /
   Ask-and-Deny wording incl. "there is no Allow option" and
   "do not look for a Write → Allow setting" — so these
   pointers cannot lag a phase behind README/ARCHITECTURE
   shape again, and the Allow advice cannot come back.

Accompaniment (not a stale fix): **THIRD_PARTY_CREDITS.md**
per-skill count re-verified 2026-12-16 P34-DOCS (46 rows /
47 `SKILL.md`, 46 indexed). This record added; CHANGELOG entry
added per batch instruction.

Verified already-correct (no change): README Phase 33 clause
and Windows/QR steps, 29 tabs, 65 tools, 47 palette steps /
16 templates, 41 tokens, version 1.0.0, artwork 20/68,
settings 135, languages-held wording, 4 Partials named
honestly, no packaging, flagged not built; ARCHITECTURE
shape/milestone/lazy/first-load pointers; root DESIGN round
ranges 17–26/18–26/19–26 incl. UI26 surfaces;
ALL_IN_ONE_COVERAGE, TEST_EVIDENCE, UI_SIMPLIFICATION Phase 33
pointers; runbook head counts and §6 Alembic/tables;
SECURITY.md and the extensions/connectors guides carry no
stale numeric claims; SBOM 30/148; reference inventory 95
clean. Remaining "Phase 32 close" / "7,832" / "560 test files"
mentions in the edited docs are dated per-phase history
clauses, kept as written.

## 3. Reference honesty — remaining post teams: still UNVERIFIED

Unchanged from the Phase 17–33 records: the Instagram post's
remaining teams have no accessible public transcription; no
names, stars or licences are recorded for them and no
credit-register entry is added. Reference / credit inventory
verified clean this batch: 95 entries (23 reviewed /
43 mentioned-only / 29 not-reviewed),
`check_reference_inventory.py` exit 0; credits stay in
THIRD_PARTY_NOTICES.md / ADAPTED_CODE_REGISTER.md, no other
project's name or branding inside Sangam.

## 4. For the coordinator (RESUME/CODEX/ARCHITECTURE not edited)

RESUME head already states Phase 33 close accurately (566 test
files (560 top-level), 184 tables, Alembic 68 `p32auto1a2b3`,
lazy 94/1,169 (147 eager shared), first-load 448,154 B gz,
7,907/8,044, Phase 34 next). ARCHITECTURE current pointers
likewise Phase 33 close (milestone, shape, schema 68/
`p32auto1a2b3`/184-table) — no factually wrong pointer found,
so left untouched per instruction. Carried from P25-DOCS §4,
still open if the coordinator wants them: RESUME Phase 23
COMPLETE shape parenthetical "(488 test_*.py)" reads as if 488
were the total; CODEX Phase 23 LINK-DEVICE "phone QR page
opens" wording lacks the real-phone-retest-pending qualifier.
Neither was rewritten here (dated sections; head consolidation
is the coordinator's).

## 5. Evidence and honest leftovers

Evidence run (isolated, `--scratch-dir /dev/shm/p34docs`):
`test_docs_routes_drift.py` (incl. the extended P34-DOCS pin),
`test_p11_palette.py`, `test_p16_artwork.py`,
`test_extensibility_settings.py`, `test_skill_provenance.py`,
`test_coverage_audit_batch6.py` — **140 passed**. Plus the check scripts in §1, all exit 0 (slop 0 FAIL /
1 deliberate WARN, icons clean, skills 46, reference
inventory 95 valid, `count_docs_numbers.py --check-arch`
exit 0).

Honest leftovers (unchanged, stated plainly): real Windows
laptop + real phone + firewall retest pending — pairing not
claimed working; owner path is pull, Ctrl+Shift+R once,
cold-open via `start.bat`, browser should open by itself
within about a minute. Live legs unexercised here (real
providers, mailbox, local engines, OAuth, video/music, yt-dlp
live, physical screen reader). Extraction has no JS
rendering; LAMBDA MAP/REDUCE/BYROW still `#NAME?`, chart name
itself doesn't round-trip XLSX/ODS series; debate runs still
no idempotency/budget gate; cold start breadth-bound on 147
eager routes (survivable + messaged); coverage gate
`fail_under=66` not raised; Instagram remaining teams
UNVERIFIED (no names invented); 4 Partials stay Partial
(SG-0095, SG-0184, SG-0189, SG-0676). Counts 729/4/0, local
only.
