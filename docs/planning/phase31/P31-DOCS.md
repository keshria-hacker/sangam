# P31-DOCS — docs accuracy audit vs verification-close tree

Branch `p31-docs`, base `eff22c31` (white-box/black-box verification
report + refinement record). Docs-only batch plus one drift pin in an
existing test file: no feature code changed, no new routes/tables/
settings/tools/test files. Counts unchanged 729/4/0; 4 Partials stay
Partial (SG-0095 by re-decision, SG-0184 + SG-0189 live-provider runs,
SG-0676 live real-time voice engine); i18n held; flagged untouched
(voice cloning, FaceSwap, own-app analytics, OS tweaking); no
push/packaging. Dated history sections were not rewritten; only claims
presented as current were corrected. RESUME.md and CODEX_PROGRESS.md
were not edited (coordinator consolidates at phase close); §4 records
their check.

Phase 30's milestone consolidation and the verification record updated
RESUME/CODEX heads and tails and the CHANGELOG head, but README's
version-story tail, ARCHITECTURE §2/§3.2/§12/§13.4/§15 current
pointers, the docs/* snapshot pointers, DESIGN round ranges and the
credits intro range were still at Phase 29 close (or, for startup, at
the pre-WB-STARTUP behaviour). That is the bulk of this sweep.

Standing rule (Abhishek): all given projects/links are the builder
toolkit for building Sangam — verify, adapt, credit, no branding
inside. Applied here as a credits audit only (A130 range extended
through Phase 30 + verification as original work); no new adaptation.

## 1. Measured shape at base (tree, not memory)

Measured 2026-12-16 in this worktree. Commands:
`scripts/count_docs_numbers.py` (+ `--check-arch`, exit 0);
`find tests -name 'test_*.py'` by directory; Alembic head from the
`down_revision` graph over `mainfiles/backend/migrations/versions/*.py`;
`settings_schema.js` `{ key:` count; `FEATURE_TRACEABILITY.json`
`observed_status` count; subset-manifest `used_codepoints`;
`scripts/check_skill_index.py` / `check_skills.py` /
`check_reference_inventory.py` / `audit_icons.py` /
`design-slop-check.py` (all exit 0, venv python); first-load gzip walk
replicated from `tests/test_p26_perf_stress.py` (import graph from
`js/app.js` + the 8 shell files, gzip-9); `graph_canvas.TEMPLATES`
AST count; welcome-assets file count; `LAZY_ROUTE_MODULES` AST count.

Shape change from Phase 30 close (`a0fbe66c`): test files 540 → 548
(534 → 542 top-level; verification/Q1–Q3 test files), lazy routes
77 modules / 855 routes (405 eager) → 79 / 916 (344 eager, Q3),
first-load 444,790 → 448,144 B gz (Q1 +1,266 B, Q2 +849 B, WB fixes
the rest; bound re-based <449,000 in `ac59212f`), coverage measured
86.39% union (gate `fail_under=66` deliberately not raised).
Routes/tables/Alembic/JS/tabs/tools/steps/settings/artwork/icons/
skills/credits unchanged.

| Claim | Measured | Where pinned |
|---|---|---|
| `/api` routes | 1,329 (method+path, §13.2 rows; the WB unauthenticated sweep enumerated 1,330 including the `/api` 404 guard the drift pin excludes) | count script `endpoint_rows`; `test_docs_routes_drift.py` |
| Route modules | 111 (4 helpers: chat_audio, chat_media, common, memory_access) | count script; ARCH §3.4 `--check-arch` |
| Tables | 183 | count script (`__tablename__`); ARCH §13.3 |
| Alembic | 67 revisions, single head `p30auto1a2b3` | versions dir + down_revision graph |
| Frontend JS | 155 (1 app + 3 core + 113 features + 31 shared + 7 vendor) | count script |
| Test files | 548 `test_*.py` (542 top-level, 4 integration, 1 manual, 1 fixture) | find by directory |
| Feature tabs | 29 | count script |
| IA | 5 destinations, Work 11, Create 10, Knowledge 12, Library 5 | count script |
| Settings | 12 categories × 33 custom sections, 135 schema settings | count script + `{ key:` count |
| Agent tools | 65 | `test_p10_agent_live.py:142` pin |
| Automation steps | 46 step types / 47-entry catalogue, 16 templates | `test_p11_palette.py`; `TEMPLATES` AST = 16 |
| Artwork | 20 images / 68 variants | welcome-assets count (68 files); `test_p16_artwork.py` |
| First-load | 448,144 B gz (budget <455,000; 6,856 B headroom), 54 files (46-module graph + 8 shell) | gzip walk above, exact |
| Subset icons | 179 named icons | `subset-manifest.json` used_codepoints; `audit_icons.py` clean |
| Indexed skills | 46 (47 `SKILL.md` files; template-skill is a scaffold) | check_skill_index/check_skills OK (46) |
| Theme tokens | 41 | README/docs-DESIGN; `test_extensibility_settings.py` |
| Languages | 22 scheduled (12 + English full core, 10 core packs); held | README; ARCH i18n row |
| Traceability | 729 Implemented / 4 Partially / 0 Not of 733 | FEATURE_TRACEABILITY.json count |
| Dependencies | 30 direct, 148 installed | `docs/planning/SBOM.json` |
| Adapted-code rows | A1–A130 (A130 = P29-REF design-guide; no new row since) | register + notices max-A scan |
| Reference inventory | 95 entries (23 reviewed / 43 mentioned-only / 29 not-reviewed) | `check_reference_inventory.py` valid, exit 0 |
| Lazy routes | 79 modules / 916 routes deferred, 344 eager at import | `backend/lazy_routes.py` AST count (79) + Q3 record |
| Coverage | 86.39% union (100,319/116,118), gate `fail_under=66` not raised | Q3 record; `pyproject.toml` |
| Startup | launcher waits 180 s, browser auto-opens, foreign port holder never killed, `no-cache` revalidation | `start.py` (`READY_TIMEOUT_SECONDS`, `webbrowser.open`, `free_port`) |
| Link-device | "Link your phone" card in every state (off / one-restart / no-Wi-Fi-or-virtual-only / TLS-required / reachable QR) | `devices.js` state branches |

Latest full-suite milestone (from RESUME, not re-run here): Phase 30
close 7,654 passed-equivalent / 0 genuine / 112 skipped of 7,766
collected; verification final regression tabs 406 PASS + smoke 155
PASS, delta 58 + neighbours 23 passed; no single green full run
claimed, and the verification is not presented as a new milestone.

In-app help/plain-language text: grepped non-vendor frontend JS for
stale numeric claims (1,327 / 7,582 / 7,481 / 444,790 / 534 test /
540 test / Phase 29 / Phase 30) — no hits; no in-app text needed
fixing.

## 2. Stale current-state claims fixed (20)

1. **README** "+" picker: now names the Q2 plain-words "Start here"
   group before the destination groups.
2. **README Windows run steps**: was "open `http://127.0.0.1:5500`
   yourself" — now cold-open truth: wait up to about a minute, browser
   opens by itself, address only as fallback, and **Ctrl+Shift+R once
   after pulling/updating** to drop the pre-fix cached page.
3. **README Windows link-phone steps**: was "turn on LAN mode, restart,
   Pair a new device" as the only path — now the always-present
   "Link your phone" card states in plain words (off → Turn on phone
   linking; one restart needed; no Wi-Fi/virtual-only; TLS required
   but not serving — no QR shown on purpose, do the named step, Check
   again; reachable → QR on the card / Pair a new device). Real-phone
   retest-pending wording kept; pairing not claimed working.
4. **README version-story tail**: "owner approved … sequenced
   immediately after Phase 30" → verification + Q1–Q3 refinement
   complete (2026-12-16) with current shape (548 test files (542
   top-level), lazy 79/916 (344 eager), first-load 448,144 B gz,
   coverage 86.39%, tabs 406 + smoke 155, report pointer, Windows/
   phone retest pending). Dated per-phase clauses stay as written.
5. **ARCHITECTURE §15 heading + TOC**: Phase 28-first → Verification +
   Q1–Q3 refinement, Phase 30, Phase 29, Phase 28, …
6. **ARCHITECTURE §2 tree**: tests 534 (528 top-level) → 548 (542).
7. **ARCHITECTURE §3.2 lazy routes**: ended at Phase 30 (77/855,
   "breadth-bound on the 405 eager") → Q3 extension added (79/916,
   notebooks + agents, 344 eager, import CPU median 2.50 → 2.41 s,
   OpenAPI byte-identical); cold start breadth-bound on 344 but
   survivable/messaged via the patient launcher.
8. **ARCHITECTURE §3.2 first chat**: "first turn slower (2.5–4.2 s)"
   → WB-STARTUP bundled pricing + background warm (5–6 s → 0.6 s
   after warm), dated trade kept as history.
9. **ARCHITECTURE §12.1**: test tree 534 (528) → 548 (542); latest
   milestone Phase 29 (7,582) → Phase 30 (7,654 of 7,766) with
   Phase 29/28 as priors, plus the verification final regression and
   Q3 coverage run stated without claiming a new milestone.
10. **ARCHITECTURE §12.3 coverage note**: gate origin (66.27% dated
    baseline) distinguished from current measured 86.39% union;
    `fail_under=66` deliberately not raised.
11. **ARCHITECTURE §13.4 startup sequence**: "kills any process
    holding port 8001 or 5500" → clears only stale Sangam, foreign
    app never killed/reported plainly; added wait-and-auto-open step
    (180 s, calm banner, `no-cache`, Ctrl+Shift+R once after update).
12. **ARCHITECTURE §15 current shape**: Phase 29 close / 540 test
    files / first-load 444,790 at Phase 29 close → verification close
    (`eff22c31`) / 548 (542) / lazy 79/916 (344 eager) / first-load
    448,144 B gz (6,856 B headroom); Phase 30/29 suite totals added
    to the dated list, older totals kept.
13. **docs/ALL_IN_ONE_COVERAGE.md** snapshot Phase 29 close /
    Phases 3–29 / 182 tables / Alembic 66 / 534 test files /
    444,790 → verification close / Phases 3–30 + verification with
    Phase 30 + Q1–Q3 capabilities named / 183 / 67 / 548 (542) /
    448,144. (The Phase 10/11 addendum's "white-box/black-box gated"
    line is inside that dated addendum and stays; the snapshot note
    supersedes it.)
14. **docs/TEST_EVIDENCE.md** latest milestone Phase 29 (7,582) →
    Phase 30 (7,654 of 7,766) + verification/coverage evidence stated
    honestly, Phase 29/28/27/26/25/24 as priors.
15. **docs/UI_SIMPLIFICATION.md** refresh line added — Phase 31
    P31-DOCS: 7,654 passed-equivalent, UI round 23 + Q1/Q2 honesty.
16. **docs/REPO_COVERAGE.md** pointer Phase 3–29 / Phase 29 close →
    Phase 3–30 + verification / verification close.
17. **docs/AUDIT_2026-10-26.md / STUDIO_AUDIT.md** frozen-audit
    current-state pointers Phase 29 close → verification close
    (frozen bodies untouched).
18. **docs/OPERATOR_RUNBOOK.md** head counts + §6 schema (66
    revisions / `p22auto1a2b3` / 182 tables → 67 / `p30auto1a2b3` /
    183) + §9 Windows guidance refreshed to the same cold-open
    (browser auto-open, Ctrl+Shift+R once, foreign port holder never
    killed) and QR-state wording as README; pairing not claimed.
19. **DESIGN.md** (root): Do-list round ranges extended to UI
    round 23 — validation mark+focus (17–23), submit-once (18–23),
    unseen-state truth incl. watched folders/everyday/library/
    actions-filters (19–23) — plus Q1/Q2 calm-message/plain-first/
    "Start here" discovery.
20. **docs/DESIGN.md**: Phase 31 update line added — token line
    references re-read against the verification-close tree:
    `style.css:23-27/81-92/104/129/149/219` still exact, OLED
    `--bg-base` now `style.css:5237`; the Colours line still said
    `5206` (stale since the P30-DOCS note recorded `5213`) → `5237`;
    token values unchanged.
21. **THIRD_PARTY_NOTICES.md** intro: adapted-ideas range A1–A130
    through Phase 29 → through Phase 30 + verification (no new row
    since A130); new §5 row recording Phase 30 + verification/Q1–Q3
    as Sangam-original (P30-EXTRACT-RAG and P30-CREATIVE-EVERYDAY
    records state no external code adapted/copied).
22. **docs/planning/ADAPTED_CODE_REGISTER.md**: remaining
    Phase 18–29 batches → Phase 18–30 + verification/Q1–Q3
    Sangam-original, no new row.
23. **THIRD_PARTY_CREDITS.md** per-skill count re-verified
    2026-12-16 P31-DOCS (46 rows / 47 `SKILL.md`, 46 indexed).
24. **Drift pin** `test_current_shape_pointers_match_measured_tree`
    added to the existing `tests/test_docs_routes_drift.py` (no new
    test file, so the 548 count stands): README + ARCHITECTURE must
    carry 548 test files (542 top-level) / 448,144 B / 79 modules / 916 routes / 86.39%,
    ARCH §12.1 must name the Phase 30 milestone, README Windows steps
    must keep auto-open / Ctrl+Shift+R / Link-your-phone / one-restart
    / real-phone-retest wording, and the three stale pointers must not
    return. Coordinator re-bases it with the docs when the shape moves.
25. **CHANGELOG.md** P31-DOCS entry added under Unreleased stating
    the measured verification-close shape and honest leftovers.
26. **This record** added.

(20 numbered groups above counting 1–20 as the stale-claim fixes;
21–26 are the credits/pin/changelog/record accompaniments, listed so
nothing is hidden.)

Verified already-correct (no change): README 29 tabs, 65 tools, 47
palette steps / 16 templates, 41 tokens, version 1.0.0, artwork 20/68,
settings 135, languages-held wording, 4 Partials named honestly, no
packaging, flagged not built; ARCH §13.2 endpoint rows (1,329, drift
test), §13.3 table inventory (183), §3.2 Alembic 67/`p30auto1a2b3`;
CHANGELOG head (Q1/Q2/Q3/WB entries); SBOM 30/148; reference
inventory 95 clean; planning pointers that are dated/frozen with
superseded notes (FINAL_IMPLEMENTATION_REPORT, IMPLEMENTATION_ROADMAP,
LIVE_PROVIDER_ACCEPTANCE) left as dated records. Remaining
"Phase 29 close" / "7,582" / "444,790" mentions in README/ARCH/
CHANGELOG are dated per-phase history clauses, kept as written.

Evidence run: see §5 below.

## 3. Reference honesty — remaining post teams: still UNVERIFIED

Unchanged from the Phase 17–30 records: the Instagram post's
remaining teams have no accessible public transcription; no names,
stars or licences are recorded for them and no credit-register entry
is added. Reference / credit inventory verified clean this batch:
95 entries (23 reviewed / 43 mentioned-only / 29 not-reviewed),
`check_reference_inventory.py` exit 0; credits stay in
THIRD_PARTY_NOTICES.md / ADAPTED_CODE_REGISTER.md, no other project's
name or branding inside Sangam.

## 4. For the coordinator (RESUME/CODEX not edited)

RESUME head is still the Phase 30 COMPLETE head (shape 540 test files,
first-load 444,790) with the verification tail sections appended
(BB-TABS, Q1, Q2, Q3, verification COMPLETE with tabs 406/smoke 155,
coverage 86.39%, first-load 448,144) — accurate as a dated head plus
tail, but the head paragraph itself no longer states the current
shape; coordinator may refresh it at Phase 31 close to 548 test files
(542 top-level), lazy 79/916 (344 eager), first-load 448,144 B gz.
CODEX_PROGRESS tail (Q3 + verification sections) is accurate.
Carried from P25-DOCS §4, still open if the coordinator wants them:
RESUME Phase 23 COMPLETE shape parenthetical "(488 test_*.py)" reads
as if 488 were the total; CODEX Phase 23 LINK-DEVICE "phone QR page
opens" wording lacks the real-phone-retest-pending qualifier. Neither
was rewritten here (dated sections; head consolidation is the
coordinator's).

## 5. Evidence and honest leftovers

Evidence run (isolated, `--cached-embeddings
--scratch-dir /dev/shm/p31docs`): `test_docs_routes_drift.py`
(incl. the new P31-DOCS pin), `test_p11_palette.py`,
`test_p16_artwork.py`, `test_extensibility_settings.py`,
`test_skill_provenance.py`, `test_coverage_audit_batch6.py` —
**140 passed** (first run 139 passed + 1 pin-phrasing failure in the
new pin itself, fixed and re-run green; no doc claim was wrong).
Plus the check scripts in §1, all exit 0 (slop 0 FAIL / 1 deliberate
WARN, icons clean, skills 46, reference inventory 95 valid,
`count_docs_numbers.py --check-arch` exit 0).

Honest leftovers (unchanged, stated plainly): real Windows laptop +
real phone + firewall retest pending — pairing not claimed working;
owner path is pull, Ctrl+Shift+R once, cold-open via `start.bat`,
browser should open by itself within about a minute. Live legs
unexercised here (real providers, mailbox, local engines, OAuth,
video/music, yt-dlp live, physical screen reader). Extraction has no
JS rendering; cold start still import/breadth-bound on 344 eager
routes (survivable + messaged); coverage gate `fail_under=66` not
raised; Instagram remaining teams UNVERIFIED (no names invented);
4 Partials stay Partial (SG-0095, SG-0184, SG-0189, SG-0676).
Counts 729/4/0, local only.
