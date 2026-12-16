# P35-DOCS — docs accuracy audit vs Phase 34-close tree

Branch `p35-docs`, base `9b7756df` (Phase 34 COMPLETE). Docs-only
batch plus one drift-pin extension in an existing test file: no
feature code changed, no new routes/tables/settings/tools/test
files. Counts unchanged 729/4/0; 4 Partials stay Partial (SG-0095
by re-decision, SG-0184 + SG-0189 live-provider runs, SG-0676 live
real-time voice engine); i18n held; flagged untouched (voice
cloning, FaceSwap, own-app analytics, OS tweaking); no
push/packaging. Dated history sections were not rewritten; only
claims presented as current were corrected (the Phase 34 COMPLETE
record's first-load figure is corrected in the RESUME head and
here, not silently edited in the dated section).

Phase 34's milestone consolidation updated README/ARCHITECTURE
shape + milestone and the coverage/evidence/runbook/UI heads to
Phase 34 close, but three of those heads mixed Phase 33 numbers
under a Phase 34 headline, first-load was carried forward
unmeasured, and the frozen-audit pointers, REPO_COVERAGE,
docs/DESIGN, notices, register and credits still sat at Phase 33.
That is this sweep. Standing rule applied as a credits audit only
(Phase 34 recorded as original work, A130 still the last row); no
new adaptation, no reference names invented.

## 1. Measured shape at base (tree, not memory)

Measured 2026-12-16 in this worktree. Commands:
`scripts/count_docs_numbers.py` (+ `--check-arch`, exit 0);
`find tests -name 'test_*.py'` by directory; Alembic head from the
versions dir (`p32auto1a2b3`); `settings_schema.js` `{ key:` count;
`FEATURE_TRACEABILITY.json` `observed_status` count;
subset-manifest `used_codepoints`; `scripts/check_skill_index.py`
/ `check_skills.py` / `check_reference_inventory.py` /
`audit_icons.py` / `design-slop-check.py` (all exit 0, venv
python; slop 0 FAIL / 1 deliberate WARN); `LAZY_ROUTE_MODULES`
AST count; welcome-assets file count; SBOM list lengths;
`git rev-list --count HEAD` = 1,527; first-load by the repo's
static-graph gzip-9 method (`tests/test_p26_perf_stress.py` graph
+ fixed asset set), run at base and at Phase 33 close `552c7cc7`
over the identical file set.

Shape change from Phase 33 close: test files 566 → 572 (560 → 566
top-level), lazy routes 94 modules / 1,169 routes (147 eager
shared) → 98 / 1,220 (97 eager shared), milestone 7,907 of 8,044
→ 7,975 of 8,112, **first-load 448,154 → 448,751 B gz (+597)**.
Routes/modules/tables/Alembic/JS/tabs/tools/steps/settings/
artwork/icons/skills/credits unchanged.

| Claim | Measured | Where pinned |
|---|---|---|
| `/api` routes | 1,329 (method+path, §13.2 rows) | count script `endpoint_rows`; `test_docs_routes_drift.py` |
| Route modules | 111 (4 helpers: chat_audio, chat_media, common, memory_access) | count script; ARCH §3.4 `--check-arch` |
| Tables | 184 | count script (`__tablename__`); ARCH §13.3 |
| Alembic | 68 revisions, single head `p32auto1a2b3` | versions dir |
| Frontend JS | 155 (1 app + 3 core + 113 features + 31 shared + 7 vendor) | count script |
| Test files | 572 `test_*.py` (566 top-level, 4 integration, 1 manual, 1 fixture) | find by directory |
| Feature tabs | 29 | count script |
| IA | 5 destinations, Work 11, Create 10, Knowledge 12, Library 5 | count script |
| Settings | 12 categories × 33 custom sections, 135 schema settings | count script + `{ key:` count |
| Agent tools | 65 | `test_p10_agent_live.py:142` pin |
| Automation steps | 46 step types / 47-entry catalogue | `test_p11_palette.py` |
| Artwork | 20 images / 68 variants | welcome-assets count (68 files); `test_p16_artwork.py` |
| First-load | **448,751 B gz** (budget <455,000, headroom 6,249), re-measured here; Phase 33 close 448,154 over the same file set | gzip walk; `test_p26_perf_stress.py` bound <449,000 |
| Subset icons | 179 named icons | `subset-manifest.json` used_codepoints; `audit_icons.py` clean |
| Indexed skills | 46 (47 `SKILL.md` files; template-skill is a scaffold) | check_skill_index/check_skills OK (46) |
| Languages | 22 scheduled; held | README; `i18n.js` registry |
| Traceability | 729 Implemented / 4 Partially / 0 Not of 733 | FEATURE_TRACEABILITY.json count |
| Dependencies | 30 direct, 148 installed | `docs/planning/SBOM.json` list lengths |
| Adapted-code rows | A1–A130 (A130 = P29-REF design-guide; no new row since) | register + notices max-A scan |
| Reference inventory | 95 entries (23 reviewed / 43 mentioned-only / 29 not-reviewed) | `check_reference_inventory.py` valid, exit 0 |
| Lazy routes | 98 modules (AST) / 1,220 routes deferred, 97 eager shared | `backend/lazy_routes.py` AST count (98) + Phase 34 record |
| Coverage | 86.39% union (Q3-measured; not re-measured here), gate `fail_under=66` not raised | Q3 record; `pyproject.toml` |
| Version | 1.0.0 (`APP_VERSION`, pyproject) | `mainfiles/backend/config.py` |
| Local commits | 1,527 at base `9b7756df` | `git rev-list --count HEAD` |

Latest full-suite milestone (from RESUME/commit `9b7756df`, not
re-run here): Phase 34 close 7,975 passed-equivalent / 0 genuine /
112 skipped of 8,112 collected (raw 7,970 / 30 / 112: 4 genuine
seam pins fixed + 1 split-run artifact delta-verified, 25 known
virtual-adapter LAN environment failures, pairing not claimed);
tabs 406 PASS + smoke 155 PASS; no single green full run claimed.

**First-load correction (measured, not guessed):** the Phase 34
record claimed 448,154 B gz "unchanged", but that was the Phase 33
value carried forward. Over the identical static-graph file set,
`552c7cc7` measures 448,154 B and base `9b7756df` measures
448,751 B; the only changed first-load files in Phase 34 are
`chat.js` (61,050 → 61,559 B gz, UI round 27 eager chat-panel
guards) and `style.css` (74,337 → 74,425 B gz, +4 lines). Still
inside the <455,000 budget (6,249 B headroom) and the
`test_p26_perf_stress.py` <449,000 bound (249 B to that bound —
the next eager growth will trip it first, by design).

Startup/link-device instructions re-read against the tree
(`start.py`: 180 s readiness wait, browser auto-open on ready,
foreign port holder reported never killed, ports 5500/8001;
`devices.js` + `devices_routes.py` link-card states off /
loopback_only / no_lan_address / virtual_only /
tls_required_not_serving / reachable / unknown, Turn on phone
linking, Check again, QR + exact address, single-use 5-minute
code) and found already current (no change): README Windows steps
and runbook §9 both state the clean cold-open (browser opens by
itself, up to about a minute, `start.bat`/`python start.py`, keep
window open), pull + `Ctrl+Shift+R` once, Link-your-phone card in
every state, Private-network firewall allow, phone-page
checklist, and pairing not claimed working pending the real-phone
retest.

In-app help/plain-language text: grepped non-vendor frontend JS
for stale numeric claims (448,154 / 7,907 / 7,975 / 566 test /
572 test / Phase 33 / Phase 34) — no hits (only UI round 27 code
comments). No in-app text needed fixing.

## 2. Stale current-state claims fixed (9 groups)

1. **First-load 448,154 → 448,751 B gz** (headroom 6,846 →
   6,249): README Phase 34 clause, ARCHITECTURE shape paragraph,
   ALL_IN_ONE_COVERAGE current shape, RESUME head (with the
   correction noted). Phase 32/33 clauses keep 448,154 — that was
   true then.
2. **docs/TEST_EVIDENCE.md** head mixed Phase 33 numbers under a
   Phase 34 headline (8,044 collected, 560 top-level, raw
   7,900/32, 7 seam fixes, "see RESUME Phase 33") → Phase 34
   numbers (8,112, 566 top-level, raw 7,970/30, 4 seam pins + 1
   artifact, RESUME Phase 34); Phase 33 close added as the prior
   record.
3. **docs/UI_SIMPLIFICATION.md** Phase 34 refresh line said
   "(Phase 33 close; UI round 26 …)" under the 7,975 headline →
   Phase 34 close, UI round 27 chat panels + Quality & checks.
4. **docs/ALL_IN_ONE_COVERAGE.md** snapshot note: Phase 33 clause
   carried the Phase 34 lazy count ("lazy 98/1,220 (147 eager
   shared)") and no Phase 34 capability clause existed despite
   the Phase 34-close snapshot → Phase 33 lazy corrected to
   94/1,169, Phase 34 clause added (LAMBDA helpers, chart-name
   re-link, spoken-time/k-amount/phone/period/acronym search,
   debate/council idempotency + budget, UI27, gold/wage/printing/
   milk/sheet/yarn/pump/bus-pass, lazy 98/1,220 (97 eager)).
5. **docs/AUDIT_2026-10-26.md / STUDIO_AUDIT.md** frozen-audit
   current-state pointers Phase 33 close → Phase 34 close (frozen
   bodies untouched); **docs/REPO_COVERAGE.md** capability-map
   pointer Phase 3–33 / Phase 33 close → Phase 3–34 / Phase 34
   close.
6. **THIRD_PARTY_NOTICES.md** intro through Phase 33 → through
   Phase 34; new Phase 34 §5 row (Sangam-original: LAMBDA
   helpers/chart-name re-link, search/extraction depth,
   debate/council idempotency, UI27, everyday tools, lazy/perf,
   docs; no new row beyond A130); footer "Phase 32 and Phase 33
   added no new row" → "Phase 32, Phase 33 and Phase 34 added no
   new row". **ADAPTED_CODE_REGISTER.md** remaining Phase 18–33
   → Phase 18–34. **THIRD_PARTY_CREDITS.md** per-skill count
   re-verified P35-DOCS (46 rows / 47 `SKILL.md`, 46 indexed).
7. **DESIGN.md** round ranges 17–26 / 18–26 → 17–27 / 18–27
   (the unseen-states range already said 19–27 with UI27
   surfaces). **docs/DESIGN.md**: Phase 35 P35-DOCS update line —
   token refs `style.css:23-27/81-92/104/129/149/219` still
   exact, OLED `--bg-base` moved `5238` → `5242` (UI27 +4 CSS
   lines; body Colours line corrected too); token values
   unchanged.
8. **ARCHITECTURE.md capability text** lagged Phase 34: sheet
   paragraph now records P34-OFFICE LAMBDA helpers in both
   engines (LibreOffice cannot calculate them; ODS says so) +
   chart-name re-link on import; §13.2 council/debate route rows
   now record the optional client `idempotency_key` + budget
   gate (exactly-once; council still-running replay 409).
9. **Current-pointer miscellany**: runbook head counts refreshed
   Phase 33 close → Phase 34 close and §10 snapshot example
   1,512 at Phase 33 close → 1,527 at Phase 34 close; RESUME
   superseded-pointer paragraph Phase 33 shape → Phase 34 shape
   (572/566, lazy 98/1,220 (97 eager), first-load 448,751);
   AGENTS.md RESUME size "~6,500 lines" → "~9,100 lines"
   (measured 9,059).

Accompaniment: **drift pin**
`test_current_shape_pointers_match_measured_tree` extended in the
existing `tests/test_docs_routes_drift.py` (no new test file, so
the 572 count stands): first-load needle 448,751, frozen audits +
REPO_COVERAGE Phase 34 close and not Phase 33 close, docs/DESIGN
P35-DOCS + OLED `style.css:5242`, notices through-Phase-34 intro
+ Phase 34 row + footer, register Phase 18–34, credits P35-DOCS,
DESIGN rounds 17–27, UI_SIMPLIFICATION Phase 34/UI27,
TEST_EVIDENCE 8,112/raw 7,970, ALL_IN_ONE corrected Phase 33 lazy
+ Phase 34 clause + 448,751, ARCH headroom/LAMBDA helpers,
runbook 1,527, RESUME pointer, AGENTS size — so the consolidation
mixups and the carried-forward first-load cannot return.

Verified already-correct (no change): README Windows/QR/snapshot
steps, 29 tabs, 65 tools, 46 steps / 47 catalogue, version 1.0.0,
artwork 20/68, settings 135, languages-held wording, 4 Partials
named honestly, no packaging, flagged not built; ARCHITECTURE
milestone/shape/lazy pointers and §13.2 route table (drift test);
runbook §9 cold-open/link steps and §10 Ask/Deny wording;
SECURITY.md and the extensions/connectors guides carry no stale
numeric claims; SBOM 30/148; reference inventory 95 clean.
Remaining "Phase 33 close" / "448,154" / "7,907" mentions in the
edited docs are dated per-phase history clauses, kept as written.

## 3. Reference honesty — remaining post teams: still UNVERIFIED

Unchanged from the Phase 17–34 records: the Instagram post's
remaining teams have no accessible public transcription; no
names, stars or licences are recorded for them and no
credit-register entry is added. Reference / credit inventory
verified clean this batch: 95 entries (23 reviewed /
43 mentioned-only / 29 not-reviewed),
`check_reference_inventory.py` exit 0; credits stay in
THIRD_PARTY_NOTICES.md / ADAPTED_CODE_REGISTER.md, no other
project's name or branding inside Sangam.

## 4. Evidence and honest leftovers

Evidence run (isolated, `--scratch-dir /dev/shm/p35docs`):
`test_docs_routes_drift.py` (incl. the extended P35-DOCS pin) —
**3 passed**; neighbours `test_p11_palette.py`,
`test_p16_artwork.py`, `test_extensibility_settings.py`,
`test_skill_provenance.py`, `test_coverage_audit_batch6.py`,
`test_p26_perf_stress.py` — **142 passed**. Plus the check
scripts in §1, all exit 0 (slop 0 FAIL / 1 deliberate WARN, icons
clean, skills 46, reference inventory 95 valid,
`count_docs_numbers.py --check-arch` exit 0), and the first-load
gzip walk at both revisions (§1).

Honest leftovers (unchanged, stated plainly): real Windows
laptop + real phone + firewall retest pending — pairing not
claimed working; owner path is pull, Ctrl+Shift+R once,
cold-open via `start.bat`, browser should open by itself within
about a minute. Live legs unexercised here (real providers,
mailbox, local engines, OAuth, video/music, yt-dlp live, physical
screen reader). Extraction has no JS rendering; LibreOffice
cannot calculate LAMBDA helpers and drops name-referencing series
in conversion (Sangam files unaffected); debate/council long
replays bounded by run-record caps; cold start breadth-bound on
97 eager routes (survivable + messaged); first-load bound
<449,000 has only 249 B left before it trips (budget <455,000
still holds); coverage gate `fail_under=66` not raised; Instagram
remaining teams UNVERIFIED (no names invented); 4 Partials stay
Partial (SG-0095, SG-0184, SG-0189, SG-0676). Counts 729/4/0,
local only.
