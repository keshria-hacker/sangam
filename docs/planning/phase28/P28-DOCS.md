# P28-DOCS — docs accuracy audit vs Phase 27 tree

Branch `p28-docs`, base `0243ff00` (Phase 27 COMPLETE).
Docs-only batch: no feature code changed, no new routes/tables/
settings/tools. Counts unchanged 729/4/0; 4 Partials stay Partial
(SG-0095 by re-decision, SG-0184 + SG-0189 live-provider runs,
SG-0676 live real-time voice engine); i18n held; flagged untouched
(voice cloning, FaceSwap, own-app analytics, OS tweaking); no
push/packaging/white-box/black-box. Dated history sections were
not rewritten; only claims presented as current were corrected.
RESUME.md and CODEX_PROGRESS.md Phase 27 sections were not edited
(coordinator consolidates at merge); §4 records their check.

Phase 27's milestone consolidation touched README/ARCHITECTURE/
CHANGELOG/RESUME/CODEX, so the docs/* snapshot pointers were still
at Phase 26 close and the credits range still ran through Phase 26.
ARCHITECTURE also still said deferred route registration "remains
not done" after P27-PERF landed the lazy-route slice. That is the
bulk of this sweep.

Standing rule (Abhishek): all given projects/links are the
builder toolkit for building Sangam — verify, adapt, credit, no
branding inside. Applied here as a credits audit only; no new
adaptation in this batch.

## 1. Measured shape at base (tree, not memory)

Measured 2026-12-15 in this worktree. Commands:
`scripts/count_docs_numbers.py` (+ `--check-arch`, exit 0);
`find tests -name 'test_*.py'` by directory; Alembic head from
the `down_revision` graph over `migrations/versions/*.py`;
`settings_schema.js` `{ key:` count; `FEATURE_TRACEABILITY.json`
`observed_status` count; subset-manifest `used_codepoints`;
`scripts/check_skill_index.py` / `check_skills.py` /
`check_reference_inventory.py` / `audit_icons.py` (all exit 0,
venv python); first-load gzip walk replicated from
`tests/test_p26_perf_stress.py` (import graph from `js/app.js` +
the 8 shell files, gzip-9); `backend.graph_canvas.templates()`
length; welcome-assets base/variant count. Every number matches
the RESUME Phase 27 COMPLETE shape exactly; the shape change
from Phase 26 close is test files 513 → 519 (507 → 513
top-level). First-load is unchanged.

| Claim | Measured | Where pinned |
|---|---|---|
| `/api` routes | 1,327 | count script `endpoint_rows`; `test_docs_routes_drift.py` |
| Route modules | 111 (4 helpers: chat_audio, chat_media, common, memory_access) | count script; ARCH §3.4 `--check-arch` |
| Tables | 182 | count script (`__tablename__`); ARCH §13.3 (182 rows re-counted) |
| Alembic | 66 revisions, single head `p22auto1a2b3` | versions dir + down_revision graph |
| Frontend JS | 155 (1 app + 3 core + 113 features + 31 shared + 7 vendor; 37 feature areas) | count script |
| Test files | 519 `test_*.py` (513 top-level, 4 integration, 1 manual, 1 fixture) | find by directory |
| Feature tabs | 29 | count script |
| IA | 5 destinations, Work 11, Create 10, Knowledge 12, Library 5 | count script |
| Settings | 12 categories × 33 custom sections, 135 schema settings | count script + `{ key:` count |
| Agent tools | 65 | `test_p10_agent_live.py` pin (in evidence run) |
| Automation steps | 46 step types / 47-entry catalogue, 16 templates | `test_p11_palette.py`; `templates()` = 16 |
| Artwork | 20 images / 68 variants | welcome-assets count; `test_p16_artwork.py` |
| First-load | 444,695 B gz (budget <455,000; 10,305 B headroom), 54 files (46-module graph + 8 shell) | gzip walk above |
| Subset icons | 179 named icons | `subset-manifest.json` used_codepoints; `audit_icons.py` clean |
| Indexed skills | 46 (47 `SKILL.md` files; template-skill is a scaffold) | check_skill_index/check_skills OK (46) |
| Theme tokens | 41 | README/docs-DESIGN; `test_extensibility_settings.py` |
| Languages | 22 scheduled (12 + English full core, 10 core packs); held | README; settings schema |
| Traceability | 729 Implemented / 4 Partially / 0 Not of 733 | FEATURE_TRACEABILITY.json count |
| Dependencies | 30 direct, 148 installed | `docs/planning/SBOM.json` |
| Adapted-code rows | A1–A129 (no new row in Phase 27) | register + notices |
| Reference inventory | 95 entries (23 reviewed / 43 mentioned-only / 29 not-reviewed) | `check_reference_inventory.py` valid, exit 0 |
| Lazy routes | 30 modules / 271 routes deferred, 987 eager at import | `backend/lazy_routes.py` + `api.py` conditional imports; P27-PERF record |

Phase 27 milestone suite (from RESUME/ARCH, not re-run here):
7,409 passed-equivalent / 0 genuine / 112 skipped of 7,521;
smoke 155 PASS, tabs 406 PASS; no single green full run claimed.

## 2. Stale current-state claims fixed (16)

1. **ARCHITECTURE TOC §15 anchor** still pointed at
   `#15-recent-additions-phase-26-…` while the heading names
   Phase 27 first → anchor updated to `phase-27-phase-26-…`.
2. **ARCHITECTURE §2 tree diagram** "513 `test_*.py` files: 507
   top-level…" → 519 (513 top-level, 4 integration, 1 manual,
   1 fixture). (§12 already said 519.)
3. **ARCHITECTURE §3.2 startup** "Deferred route registration
   remains not done… (111 route modules and 182 tables at
   Phase 26 close)" → P27-PERF lazy-route slice landed (30
   modules / 271 routes on first request + background preload,
   987 eager, import CPU median 3.88→3.29 s, OpenAPI canonical
   byte-identical, `SANGAM_LAZY_ROUTES=0` eager kill switch;
   cold start still breadth-bound on the 987).
4. **ARCHITECTURE §3.2** "182-table metadata (measured
   2026-12-15 at Phase 26 close…)" → Phase 27 close.
5. **ARCHITECTURE §15 current shape** Phase 26 close / 7,326 /
   513 test files / first-load "at Phase 26 close" → Phase 27
   close / 7,409 of 7,521 / 519 (513 top-level) / Phase 27
   close, with Phase 26 (7,326 of 7,438) inserted as the prior
   record in the history chain.
6. **docs/ALL_IN_ONE_COVERAGE.md** snapshot Phase 26 close /
   Phases 3–26 / 513 test files (507 top-level) → Phase 27
   close / Phases 3–27 with Phase 27 capabilities named
   (formula/icon + checking authoring, indexed colours,
   mark-inserted search, daily cap everywhere, UI round 20,
   exact paise/fuel/electricity/marks/scan-look, lazy routes)
   / 519 (513 top-level).
7. **docs/TEST_EVIDENCE.md** latest milestone Phase 26 (7,326)
   → Phase 27 (7,409 of 7,521, reconciliation method stated),
   Phase 26 (7,326), Phase 25 and Phase 24 as prior records.
8. **docs/UI_SIMPLIFICATION.md** refresh line added (Phase 28
   P28-DOCS: 7,409, UI round 20 duplicate-submit/spend guards,
   honest latest-50, validation mark+focus).
9. **docs/REPO_COVERAGE.md** pointer Phase 3–26 / Phase 26
   close → Phase 3–27 / Phase 27 close.
10. **docs/AUDIT_2026-10-26.md / STUDIO_AUDIT.md** frozen-audit
    current-state pointers Phase 26 close → Phase 27 close
    (frozen bodies untouched; numbers unchanged).
11. **docs/OPERATOR_RUNBOOK.md** head counts Phase 26 close /
    513 test files → Phase 27 close / 519 (513 top-level).
    §9 Windows guidance re-read: plain steps, same-Wi-Fi /
    Private-network firewall / exact-address-under-QR /
    one-restart wording intact, pairing not claimed working.
12. **DESIGN.md** (root): Do-list records UI round 20 — a
    spending/changing submit fires once and always re-enables
    including email/calendar/routing/distribution double-send
    paths; validation marks+focuses (rounds 17–20); a capped
    list says how many it is showing (rounds 19–20).
13. **docs/DESIGN.md**: token line references re-read against
    the Phase 27 tree — `style.css:23-27/81-92/104/129/149/219/
    5206` all still exact (UI round 20 touched no token
    values); Phase 28 update line added.
14. **THIRD_PARTY_NOTICES.md**: adapted-ideas range A1–A129
    through Phase 26 → through Phase 27, new §5 row recording
    Phase 27 batches as Sangam-original with no new upstream
    source / no new row (P27-EXTRACT-RAG and
    P27-CREATIVE-EVERYDAY records state no external code
    adapted/copied; no A130 exists).
15. **docs/planning/ADAPTED_CODE_REGISTER.md**: rows A1–A129
    through Phase 26 → through Phase 27; remaining Phase 18–26
    batches → Phase 18–27.
16. **THIRD_PARTY_CREDITS.md** per-skill count re-verified
    2026-12-15 P28-DOCS (46 rows / 47 `SKILL.md`, 46 indexed);
    **CHANGELOG.md** P28-DOCS entry added under Unreleased
    stating the measured Phase 27 shape and honest leftovers;
    **this record** added.

Verified already-correct (no change): README version story ends
at Phase 27 complete with the measured shape (519 test files
(513 top-level), first-load 444,695 B, 7,409 of 7,521), 29 tabs,
65 tools, 47 palette steps, 41 tokens, version 1.0.0, artwork
20/68, settings 135, languages-held wording, 4 Partials named
honestly, Windows plain steps with real-phone-retest-pending
wording, gated white-box/black-box, no packaging, flagged not
built; ARCH §12 latest milestone, §13.2 endpoint rows (1,327,
drift test green) and §13.3 table inventory (182 rows), §15
heading; SBOM 30/148; reference inventory 95 clean. Remaining
"Phase 26 close" / "513 test files" mentions in README/ARCH/
TEST_EVIDENCE/UI_SIMPLIFICATION are dated Phase 26 history
clauses, kept as written.

## 3. Reference honesty — remaining post teams: still UNVERIFIED

Unchanged from the Phase 17–27 records: the Instagram post's
remaining teams have no accessible public transcription; no
names, stars or licences are recorded for them and no
credit-register entry is added. If Abhishek shares the post link
or screenshots of the remaining slides, extraction can be done
from that source in a later batch, each project verified live
and credited with licence before any adaptation. Reference /
credit inventory verified clean this batch: 95 entries
(23 reviewed / 43 mentioned-only / 29 not-reviewed),
`check_reference_inventory.py` exit 0; credits stay in
THIRD_PARTY_NOTICES.md / ADAPTED_CODE_REGISTER.md, no other
project's name or branding inside Sangam.

## 4. For the coordinator (RESUME/CODEX Phase 27 not edited)

RESUME head + Phase 27 COMPLETE section and CODEX head + Phase 27
COMPLETE section were checked against the measured tree and are
accurate (7,409 of 7,521; shape incl. 519 test files (513
top-level), first-load 444,695 B; leftovers/gates honest). The
CODEX head staleness flagged in P27-DOCS §4 is resolved (head
now Phase 27 COMPLETE). Carried from P25-DOCS §4, still open for
consolidation if the coordinator wants them: RESUME Phase 23
COMPLETE shape parenthetical "(488 test_*.py)" reads as if 488
were the total (suggested "494 test files (488 top-level)");
CODEX Phase 23 LINK-DEVICE "phone QR page opens" wording lacks
the real-phone-retest-pending qualifier. Neither was rewritten
here (dated sections; head consolidation is the coordinator's).

## 5. Honest leftovers (unchanged, stated plainly)

Windows QA fixes and link-device pairing still await Abhishek's
real laptop/phone retest — pairing not claimed working; his
laptop at Phase 23 + binaries. Live legs unexercised here (real
providers, mailbox, local engines, OAuth, video/music, physical
screen reader). Extraction has no JS rendering; ligature-only
and soft-hyphen-inserted forms not prefetched; cross-sheet
choice sources, expression bounds and newer icon sets not
authorable; daily-cap count+create not atomic; cold start still
breadth-bound on 987 eager routes. Instagram remaining teams
UNVERIFIED. 4 Partials stay Partial. Gates stand: no push, no
packaging, white-box/black-box not started, flagged untouched,
language held.

## 6. Evidence

Isolated runner (`--cached-embeddings --scratch-dir
/dev/shm/p28docs`): `test_docs_routes_drift.py`,
`test_p16_artwork.py`, `test_p11_palette.py`,
`test_skill_provenance.py`, `test_cluster_d_records.py`,
`test_p16_ref3_icons.py`, `test_extensibility_settings.py`,
`test_coverage_audit_batch6.py`, `test_stab10_design_slop.py`,
`test_p10_agent_live.py` — **176 passed, 1 skipped**
(`test-results/isolated-pytest-20261215-131125.log`); first-load
budget tests (`test_p26_perf_stress.py` + `test_p14_perf.py` +
`test_p12_perf.py`, `-k "first_load or budget"`) — **3 passed,
13 deselected** (`test-results/isolated-pytest-20261215-131318.log`).
Checkers in-worktree all exit 0: `count_docs_numbers.py
--check-arch` (ARCH §3.4 covers all 111 route modules),
`audit_icons.py` clean, `check_skill_index.py` /
`check_skills.py` OK (46), `check_reference_inventory.py` valid
(95 entries: reviewed=23, mentioned-only=43, not-reviewed=29),
`design-slop-check.py` 0 FAIL / 1 deliberate WARN. No code, CSS
or JS touched; first-load unchanged at 444,695 B gz
(re-measured, §1).
