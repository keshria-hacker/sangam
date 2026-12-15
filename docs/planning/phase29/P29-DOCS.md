# P29-DOCS — docs accuracy audit vs Phase 28 tree

Branch `p29-docs`, base `c4fb1830` (Phase 28 COMPLETE).
Docs-only batch: no feature code changed, no new routes/tables/
settings/tools. Counts unchanged 729/4/0; 4 Partials stay Partial
(SG-0095 by re-decision, SG-0184 + SG-0189 live-provider runs,
SG-0676 live real-time voice engine); i18n held; flagged untouched
(voice cloning, FaceSwap, own-app analytics, OS tweaking); no
push/packaging/white-box/black-box. Dated history sections were
not rewritten; only claims presented as current were corrected.
RESUME.md and CODEX_PROGRESS.md were not edited (coordinator
consolidates at phase close); §4 records their check.

Phase 28's milestone consolidation touched README/ARCHITECTURE
(§3.2 lazy-route extension, §15 heading/TOC)/CHANGELOG/RESUME, so
the docs/* snapshot pointers, ARCH §2/§12/§15 current shape and
the credits range were still at Phase 27 close. That is the bulk
of this sweep.

Standing rule (Abhishek): all given projects/links are the
builder toolkit for building Sangam — verify, adapt, credit, no
branding inside. Applied here as a credits audit only; no new
adaptation in this batch.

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
matches the RESUME Phase 28 COMPLETE shape exactly; the shape
change from Phase 27 close is test files 519 → 525 (513 → 519
top-level) and lazy routes 30 modules / 271 routes (987 eager)
→ 53 modules / 584 routes (674 eager). First-load is unchanged.

| Claim | Measured | Where pinned |
|---|---|---|
| `/api` routes | 1,327 | count script `endpoint_rows`; `test_docs_routes_drift.py` |
| Route modules | 111 (4 helpers: chat_audio, chat_media, common, memory_access) | count script; ARCH §3.4 `--check-arch` |
| Tables | 182 | count script (`__tablename__`); ARCH §13.3 |
| Alembic | 66 revisions, single head `p22auto1a2b3` | versions dir + down_revision graph |
| Frontend JS | 155 (1 app + 3 core + 113 features + 31 shared + 7 vendor; 37 feature areas) | count script |
| Test files | 525 `test_*.py` (519 top-level, 4 integration, 1 manual, 1 fixture) | find by directory |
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
| Adapted-code rows | A1–A129 (no new row in Phase 28) | register + notices |
| Reference inventory | 95 entries (23 reviewed / 43 mentioned-only / 29 not-reviewed) | `check_reference_inventory.py` valid, exit 0 |
| Lazy routes | 53 modules / 584 routes deferred, 674 eager at import | `backend/lazy_routes.py` AST count (53) + P28-PERF record |

Phase 28 milestone suite (from RESUME, not re-run here):
7,481 passed / 0 failed / 112 skipped of 7,593 collected
(reconciled in 24 sequential sections round-robin (519 top-level
files) + integration 42/42); smoke 155 PASS, tabs 406 PASS; no
single green full run claimed.

## 2. Stale current-state claims fixed (16)

1. **ARCHITECTURE §2 tree diagram** "519 `test_*.py` files: 513
   top-level…" → 525 (519 top-level, 4 integration, 1 manual,
   1 fixture).
2. **ARCHITECTURE §3.2** "182-table metadata (measured
   2026-12-15 at Phase 27 close…)" → Phase 28 close. (The
   Phase 27 lazy-slice sentence and the Phase 28 extension to
   53 modules / 584 routes / 674 eager were already correct.)
3. **ARCHITECTURE §12** test tree 519 (513 top-level) and
   latest milestone Phase 27 (7,409 of 7,521) → 525 (519
   top-level) and Phase 28 (7,481 passed / 0 failed / 112
   skipped of 7,593, reconciliation method stated), Phase 27
   as the prior record.
4. **ARCHITECTURE §15 current shape** Phase 27 close / 7,409 /
   519 test files / first-load "at Phase 27 close" → Phase 28
   close / 7,481 of 7,593 / 525 (519 top-level) / Phase 28
   close, with Phase 27 (7,409 of 7,521) inserted as the prior
   record in the history chain. (§15 heading and TOC anchor
   already named Phase 28 first.)
5. **docs/ALL_IN_ONE_COVERAGE.md** snapshot Phase 27 close /
   Phases 3–27 / 519 test files (513 top-level) → Phase 28
   close / Phases 3–28 with Phase 28 capabilities named
   (cross-sheet choices + expression bounds + newer icon sets,
   ligature/soft-hyphen search, atomic daily-cap claim, UI
   round 21, recipe/paint/travel/pay/tip/subtitle/passport,
   lazy routes 53/584) / 525 (519 top-level).
6. **docs/TEST_EVIDENCE.md** latest milestone Phase 27 (7,409)
   → Phase 28 (7,481 of 7,593, reconciliation method stated),
   Phase 27 (7,409), Phase 26, Phase 25 and Phase 24 as prior
   records.
7. **docs/UI_SIMPLIFICATION.md** refresh line added (Phase 29
   P29-DOCS: 7,481, UI round 21 unseen-state honesty across
   approvals/group/podcast/settings-security/life/devices/
   theme, duplicate spend/submit guarded).
8. **docs/REPO_COVERAGE.md** pointer Phase 3–27 / Phase 27
   close → Phase 3–28 / Phase 28 close.
9. **docs/AUDIT_2026-10-26.md / STUDIO_AUDIT.md** frozen-audit
   current-state pointers Phase 27 close → Phase 28 close
   (frozen bodies untouched; numbers unchanged).
10. **docs/OPERATOR_RUNBOOK.md** head counts Phase 27 close /
    519 test files → Phase 28 close / 525 (519 top-level).
    §9 Windows guidance re-read: plain steps, same-Wi-Fi /
    Private-network firewall / exact-address-under-QR /
    one-restart wording intact, pairing not claimed working.
11. **DESIGN.md** (root): Do-list records UI round 21 —
    validation mark+focus (rounds 17–21), submit-once
    (rounds 18–21), unseen-state truth incl. approvals/group/
    podcast/settings-security/life/devices/theme (rounds
    19–21).
12. **docs/DESIGN.md**: token line references re-read against
    the Phase 28 tree — `style.css:23-27/81-92/104/129/149/219/
    5206` all still exact (UI round 21 touched no token
    values); Phase 29 update line added.
13. **THIRD_PARTY_NOTICES.md**: adapted-ideas range A1–A129
    through Phase 27 → through Phase 28, new §5 row recording
    Phase 28 batches as Sangam-original with no new upstream
    source / no new row (P28-EXTRACT-RAG and
    P28-CREATIVE-EVERYDAY records state no external code
    adapted/copied; no A130 exists).
14. **docs/planning/ADAPTED_CODE_REGISTER.md**: rows A1–A129
    through Phase 27 → through Phase 28; remaining Phase 18–27
    batches → Phase 18–28.
15. **THIRD_PARTY_CREDITS.md** per-skill count re-verified
    2026-12-15 P29-DOCS (46 rows / 47 `SKILL.md`, 46 indexed).
16. **CHANGELOG.md** P29-DOCS entry added under Unreleased
    stating the measured Phase 28 shape and honest leftovers;
    **this record** added.

Verified already-correct (no change): README version story ends
at Phase 28 complete with the measured shape (525 test files
(519 top-level), lazy routes 53/584, first-load 444,695 B,
7,481 of 7,593), 29 tabs, 65 tools, 47 palette steps, 41
tokens, version 1.0.0, artwork 20/68, settings 135,
languages-held wording, 4 Partials named honestly, Windows
plain steps with real-phone-retest-pending wording, gated
white-box/black-box, no packaging, flagged not built; ARCH
§3.2 Phase 28 lazy extension, §13.2 endpoint rows (1,327,
drift test green) and §13.3 table inventory (182), §15
heading/TOC; SBOM 30/148; reference inventory 95 clean.
Remaining "Phase 27 close" / "519 test files" / "7,409"
mentions in README/ARCH/TEST_EVIDENCE/UI_SIMPLIFICATION are
dated Phase 27 history clauses, kept as written.

## 3. Reference honesty — remaining post teams: still UNVERIFIED

Unchanged from the Phase 17–28 records: the Instagram post's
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

## 4. For the coordinator (RESUME/CODEX not edited)

RESUME head + Phase 28 COMPLETE section were checked against
the measured tree and are accurate (7,481 of 7,593; shape incl.
525 test files (519 top-level), lazy routes 53/584, first-load
444,695 B; leftovers/gates honest). CODEX_PROGRESS.md has a
Phase 28 COMPLETE section at its end, but its head still says
Phase 27 COMPLETE (7,409 of 7,521; 519 test files (513
top-level)) — stale head for consolidation at phase close.
Carried from P25-DOCS §4, still open if the coordinator wants
them: RESUME Phase 23 COMPLETE shape parenthetical "(488
test_*.py)" reads as if 488 were the total (suggested "494
test files (488 top-level)"); CODEX Phase 23 LINK-DEVICE
"phone QR page opens" wording lacks the real-phone-retest-
pending qualifier. Neither was rewritten here (dated sections;
head consolidation is the coordinator's).

## 5. Honest leftovers (unchanged, stated plainly)

Windows QA fixes and link-device pairing still await Abhishek's
real laptop/phone retest — pairing not claimed working; his
laptop at Phase 23 + binaries. Live legs unexercised here (real
providers, mailbox, local engines, OAuth, video/music, physical
screen reader). Extraction has no JS rendering; automation
(non-workflow) model caps still count-then-increment;
colour-scale/data-bar custom bounds uneditable; cold start
still breadth-bound on 674 eager routes. Instagram remaining
teams UNVERIFIED. 4 Partials stay Partial. Gates stand: no
push, no packaging, white-box/black-box not started, flagged
untouched, language held.

## 6. Evidence

Isolated runner (`--cached-embeddings --scratch-dir
/dev/shm/s29docs`): `test_docs_routes_drift.py`,
`test_p16_artwork.py`, `test_p11_palette.py`,
`test_skill_provenance.py`, `test_cluster_d_records.py`,
`test_p16_ref3_icons.py`, `test_extensibility_settings.py`,
`test_coverage_audit_batch6.py`, `test_stab10_design_slop.py`,
`test_p10_agent_live.py` — **176 passed, 1 skipped**
(`test-results/isolated-pytest-20261215-145954.log`); first-load
budget tests (`test_p26_perf_stress.py` + `test_p14_perf.py` +
`test_p12_perf.py`, `-k "first_load or budget"`) — **3 passed,
13 deselected** (`test-results/isolated-pytest-20261215-150126.log`).
Checkers in-worktree all exit 0: `count_docs_numbers.py
--check-arch` (ARCH §3.4 covers all 111 route modules),
`audit_icons.py` clean, `check_skill_index.py` /
`check_skills.py` OK (46), `check_reference_inventory.py` valid
(95 entries: reviewed=23, mentioned-only=43, not-reviewed=29),
`design-slop-check.py` 0 FAIL / 1 deliberate WARN. No code, CSS
or JS touched; first-load unchanged at 444,695 B gz
(re-measured, §1).
