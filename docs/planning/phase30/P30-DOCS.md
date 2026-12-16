# P30-DOCS — docs accuracy audit vs Phase 29 tree

Branch `p30-docs`, base `7ae922bd` (Phase 29 COMPLETE).
Docs-only batch: no feature code changed, no new routes/tables/
settings/tools. Counts unchanged 729/4/0; 4 Partials stay Partial
(SG-0095 by re-decision, SG-0184 + SG-0189 live-provider runs,
SG-0676 live real-time voice engine); i18n held; flagged untouched
(voice cloning, FaceSwap, own-app analytics, OS tweaking); no
push/packaging/white-box/black-box. Dated history sections were
not rewritten; only claims presented as current were corrected.
RESUME.md and CODEX_PROGRESS.md were not edited (coordinator
consolidates at phase close); §4 records their check.

Phase 29's milestone consolidation updated the README version
story, ARCHITECTURE §2/§12/§15, CHANGELOG head and RESUME/CODEX
heads, so the docs/* snapshot pointers, ARCH §3.2 lazy-route
current state, the README endpoint pointer, DESIGN round ranges
and the credits intro range were still at Phase 28 close. That
is the bulk of this sweep.

Standing rule (Abhishek): all given projects/links are the
builder toolkit for building Sangam — verify, adapt, credit, no
branding inside. Applied here as a credits audit only (A130
range + Phase 29 original-work row); no new adaptation.

## 1. Measured shape at base (tree, not memory)

Measured 2026-12-15 in this worktree. Commands:
`scripts/count_docs_numbers.py` (+ `--check-arch`, exit 0);
`find tests -name 'test_*.py'` by directory; Alembic head from
the `down_revision` graph over
`mainfiles/backend/migrations/versions/*.py`;
`settings_schema.js` `{ key:` count; `FEATURE_TRACEABILITY.json`
`observed_status` count; subset-manifest `used_codepoints`;
`scripts/check_skill_index.py` / `check_skills.py` /
`check_reference_inventory.py` / `audit_icons.py` /
`design-slop-check.py` (all exit 0, venv python); first-load
gzip walk replicated from `tests/test_p26_perf_stress.py`
(import graph from `js/app.js` + the 8 shell files, gzip-9);
`backend.graph_canvas.templates()` length; welcome-assets
base/variant count; `LAZY_ROUTE_MODULES` AST count. Every number
matches the RESUME Phase 29 COMPLETE shape exactly; the shape
change from Phase 28 close is routes 1,327 → 1,329 (P29-REF +2),
test files 525 → 534 (519 → 528 top-level), lazy routes
53 modules / 584 routes (674 eager) → 72 / 789 (469 eager),
first-load 444,695 → 444,790 B gz, credits A129 → A130.

| Claim | Measured | Where pinned |
|---|---|---|
| `/api` routes | 1,329 | count script `endpoint_rows`; `test_docs_routes_drift.py` |
| Route modules | 111 (4 helpers: chat_audio, chat_media, common, memory_access) | count script; ARCH §3.4 `--check-arch` |
| Tables | 182 | count script (`__tablename__`); ARCH §13.3 |
| Alembic | 66 revisions, single head `p22auto1a2b3` | versions dir + down_revision graph |
| Frontend JS | 155 (1 app + 3 core + 113 features + 31 shared + 7 vendor; 37 feature areas) | count script |
| Test files | 534 `test_*.py` (528 top-level, 4 integration, 1 manual, 1 fixture) | find by directory |
| Feature tabs | 29 | count script |
| IA | 5 destinations, Work 11, Create 10, Knowledge 12, Library 5 | count script |
| Settings | 12 categories × 33 custom sections, 135 schema settings | count script + `{ key:` count |
| Agent tools | 65 | `test_p10_agent_live.py:142` pin |
| Automation steps | 46 step types / 47-entry catalogue, 16 templates | `test_p11_palette.py`; `templates()` = 16 |
| Artwork | 20 images / 68 variants | welcome-assets count (68 files, 20 bases); `test_p16_artwork.py` |
| First-load | 444,790 B gz (budget <455,000; 10,210 B headroom), 54 files (46-module graph + 8 shell) | gzip walk above, exact |
| Subset icons | 179 named icons | `subset-manifest.json` used_codepoints; `audit_icons.py` clean |
| Indexed skills | 46 (47 `SKILL.md` files; template-skill is a scaffold) | check_skill_index/check_skills OK (46) |
| Theme tokens | 41 | README/docs-DESIGN; `test_extensibility_settings.py` |
| Languages | 22 scheduled (12 + English full core, 10 core packs); held | README; ARCH i18n row |
| Traceability | 729 Implemented / 4 Partially / 0 Not of 733 | FEATURE_TRACEABILITY.json count |
| Dependencies | 30 direct, 148 installed | `docs/planning/SBOM.json` |
| Adapted-code rows | A1–A130 (A130 = P29-REF design-guide) | register + notices max-A scan |
| Reference inventory | 95 entries (23 reviewed / 43 mentioned-only / 29 not-reviewed) | `check_reference_inventory.py` valid, exit 0 |
| Lazy routes | 72 modules / 789 routes deferred, 469 eager at import | `backend/lazy_routes.py` AST count (72) + P29-PERF record |

Phase 29 milestone suite (from RESUME, not re-run here):
7,582 passed-equivalent / 0 genuine / 112 skipped of 7,694
collected (reconciled in 24 sequential sections round-robin
(525 top-level files at merge head) + integration 42/42 +
late-batch delta); smoke 155 PASS, tabs 406 PASS; no single
green full run claimed.

In-app help/plain-language text: grepped non-vendor frontend JS
for stale numeric claims (1,327 / 7,481 / 525 test / 65 tools /
46 step / 47 steps) — no hits; no in-app text needed fixing.

## 2. Stale current-state claims fixed (16)

1. **README** endpoint pointer "§13.2 (1,327 `/api` routes)" →
   1,329 (P29-REF +2). The dated per-phase shape clauses in the
   version story stay as written.
2. **ARCHITECTURE §3.2** lazy-route current state ended at
   Phase 28 (53/584, "breadth-bound on the 674 eager") → Phase
   29 P29-PERF-STRESS extension added (72 modules / 789 routes,
   469 eager, import CPU median 4.301 → 3.640 s interleaved,
   OpenAPI canonical byte-identical, no shadowing both orders,
   PEP 562 re-exports); cold start now breadth-bound on 469.
3. **ARCHITECTURE §3.2** "182-table metadata (measured
   2026-12-15 at Phase 28 close…)" → Phase 29 close.
4. **docs/ALL_IN_ONE_COVERAGE.md** snapshot Phase 28 close /
   Phases 3–28 / 1,327 routes / 525 test files (519 top-level) /
   first-load 444,695 → Phase 29 close / Phases 3–29 with
   Phase 29 capabilities named (custom bounds, compound/kana +
   charsets + embedded state, atomic model caps, UI round 22,
   print/fabric/knitting/garden/tempo/tank/mirror, lazy 72/789,
   design-guide import/lint/export, calm banner, link-device
   QR card) / 1,329 / 534 (528 top-level) / 444,790.
5. **docs/TEST_EVIDENCE.md** latest milestone Phase 28 (7,481)
   → Phase 29 (7,582 passed-equivalent of 7,694, reconciliation
   method stated), Phase 28 (7,481), 27, 26, 25, 24 as priors.
6. **docs/UI_SIMPLIFICATION.md** refresh line → Phase 30
   P30-DOCS: 7,582 passed-equivalent, UI round 22 honesty across
   setup/profile/personalization/eval-suites/quality-loop.
7. **docs/REPO_COVERAGE.md** pointer Phase 3–28 / Phase 28
   close → Phase 3–29 / Phase 29 close.
8. **docs/AUDIT_2026-10-26.md / STUDIO_AUDIT.md** frozen-audit
   current-state pointers Phase 28 close → Phase 29 close
   (STUDIO routes 1,327 → 1,329; frozen bodies untouched).
9. **docs/OPERATOR_RUNBOOK.md** head counts Phase 28 close /
   1,327 routes / 525 test files → Phase 29 close / 1,329 /
   534 (528 top-level). §9 Windows guidance re-read: plain
   steps, same-Wi-Fi / Private-network firewall /
   exact-address-under-QR / one-restart wording intact, pairing
   not claimed working.
10. **DESIGN.md** (root): Do-list round ranges extended to UI
    round 22 — validation mark+focus (rounds 17–22), submit-once
    (rounds 18–22), unseen-state truth incl. setup/profile/
    personalization/eval-suites/quality-loop (rounds 19–22).
11. **docs/DESIGN.md**: Phase 30 update line added — token line
    references re-read against the Phase 29 tree:
    `style.css:23-27/81-92/104/129/149/219` still exact, OLED
    `--bg-base` moved `5206` → `5213` (appearance-gallery CSS;
    verified by reading those lines); token values unchanged.
12. **THIRD_PARTY_NOTICES.md** intro: adapted-ideas range
    A1–A129 through Phase 28 → A1–A130 through Phase 29; new §5
    row recording the other Phase 29 batches as Sangam-original
    with no new row beyond A130 (P29-EXTRACT-RAG and
    P29-CREATIVE-EVERYDAY records state no external code
    adapted/copied).
13. **docs/planning/ADAPTED_CODE_REGISTER.md**: remaining
    Phase 18–28 batches → Phase 18–29 batches (other than
    P29-REF) Sangam-original, no new row.
14. **THIRD_PARTY_CREDITS.md** per-skill count re-verified
    2026-12-15 P30-DOCS (46 rows / 47 `SKILL.md`, 46 indexed).
15. **CHANGELOG.md** P30-DOCS entry added under Unreleased
    stating the measured Phase 29 shape and honest leftovers.
16. **This record** added.

Verified already-correct (no change): README version story ends
at Phase 29 complete with the measured shape (1,329 routes, 534
test files (528 top-level), lazy 72/789, first-load 444,790 B,
7,582 of 7,694, credit A130), 29 tabs, 65 tools, 47 palette
steps / 16 templates, 41 tokens, version 1.0.0, artwork 20/68,
settings 135, languages-held wording, 4 Partials named honestly,
Windows plain steps with real-phone-retest-pending wording,
gated white-box/black-box, no packaging, flagged not built;
ARCH §2 tree, §12 test tree + latest milestone, §13.2 endpoint
rows (1,329, drift test green), §13.3 table inventory (182),
§15 current shape; CHANGELOG head (Phase 29 COMPLETE entry);
SBOM 30/148; reference inventory 95 clean. Remaining
"1,327" / "525 test files" / "7,481" / "444,695" mentions in
README/ARCH are dated per-phase history clauses, kept as
written.

Evidence run (isolated, `--cached-embeddings
--scratch-dir /dev/shm/p30docs`): `test_docs_routes_drift.py`,
`test_p11_palette.py`, `test_p16_artwork.py`,
`test_extensibility_settings.py`, `test_skill_provenance.py`,
`test_coverage_audit_batch6.py` — 139 passed. Plus the five
check scripts above, all exit 0 (slop 0 FAIL / 1 deliberate
WARN).

## 3. Reference honesty — remaining post teams: still UNVERIFIED

Unchanged from the Phase 17–29 records: the Instagram post's
remaining teams have no accessible public transcription; no
names, stars or licences are recorded for them and no
credit-register entry is added. If Abhishek shares the post link
or screenshots of the remaining slides, extraction can be done
from that source in a later batch, each project verified live
and credited with licence before any adaptation. The
@python4dev references are closed by P29-REF (A130; Orca
already A47, Strata/Magnitude toolkit record-only, OpenUI
deferred). Reference / credit inventory verified clean this
batch: 95 entries (23 reviewed / 43 mentioned-only / 29
not-reviewed), `check_reference_inventory.py` exit 0; credits
stay in THIRD_PARTY_NOTICES.md / ADAPTED_CODE_REGISTER.md, no
other project's name or branding inside Sangam.

## 4. For the coordinator (RESUME/CODEX not edited)

RESUME head + Phase 29 COMPLETE section and CODEX_PROGRESS head
+ Phase 29 COMPLETE section were checked against the measured
tree and are accurate (7,582 passed-equivalent of 7,694; shape
incl. 1,329 routes, 534 test files (528 top-level), lazy 72/789
(469 eager), first-load 444,790 B, credit A130; leftovers/gates
honest). No stale head this phase. Carried from P25-DOCS §4,
still open if the coordinator wants them: RESUME Phase 23
COMPLETE shape parenthetical "(488 test_*.py)" reads as if 488
were the total (suggested "494 test files (488 top-level)");
CODEX Phase 23 LINK-DEVICE "phone QR page opens" wording lacks
the real-phone-retest-pending qualifier. Neither was rewritten
here (dated sections; head consolidation is the coordinator's).

## 5. Honest leftovers (unchanged, stated plainly)

Windows startup/link-device fixes still await Abhishek's real
laptop/phone retest — pairing not claimed working; his laptop
at Phase 23 + binaries. Live legs unexercised here (real
providers, mailbox, local engines, OAuth, video/music, physical
screen reader). Extraction has no JS rendering; global budget
estimate-then-record across runs; cold start breadth-bound on
469 eager routes; Instagram remaining teams UNVERIFIED (no
names invented); 4 Partials stay Partial (SG-0095, SG-0184,
SG-0189, SG-0676). Counts 729/4/0, local only.
