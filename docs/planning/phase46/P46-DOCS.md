# P46-DOCS — docs accuracy vs Phase 45-close tree

Branch `p46-docs`, base `4d7f0444` (Phase 45 COMPLETE merge,
1,742 commits). Docs + drift-pin roll; no product code
changes. Counts unchanged 729/4/0; 4 Partials stay Partial
(SG-0095, SG-0184, SG-0189, SG-0676); i18n held; flagged
untouched; no packaging; literal 100% customizable not
claimed; chat/mobile not claimed fixed/perfect for the
owner (retests pending); desktop app recorded end-stage
only. Dated per-phase clauses kept their own numbers; only
claims presented as current were corrected. The Phase 45
consolidation had already rolled README/ARCHITECTURE/
coverage/evidence/UI/runbook/audits/notices/credits/
register/DESIGN pointers to Phase 45 — verified current,
not redone.

## Measured shape at base (all re-measured here)

`count_docs_numbers.py --check-arch` exit 0: 1,329 endpoint
rows, 111 route modules, 184 tables, Alembic 68 revisions,
29 feature tabs, 648 test files (642 top-level, `find`),
157 frontend JS (app 1, core 3, features 113, shared 33,
vendor 7), settings 12 categories × 33 custom sections.
Direct counts: `settings_schema.js` `{ key:` = 175; Theme
Studio tokens 49 (`{ name: '--` in `shared/theme_tokens.js`);
artwork 68 `.webp` variants (`assets/welcome/`, 20 images
per RESUME); icons 179 used codepoints
(`subset-manifest.json`, `audit_icons.py` clean); skills 46
(`check_skills.py` OK, 47 `SKILL.md`); KNOWN_FUNCTIONS 454
(AST set count in `spreadsheet.py`); traceability JSON
`observed_status` 729 Implemented / 4 Partially implemented
/ 0 Not implemented of 733; reference inventory valid 95;
commits 1,742 at base; OLED `--bg-base` `style.css:5343`,
light/dark 150/220, `--surface-page` 130 — all re-measured
by grep. Agent tools 65 (AST `TOOL_RESULT_SCHEMAS` keys),
automation catalogue 47 entries incl. subgraph (46 engine
step types, `NODE_CATALOG`), lazy tuple 102 modules
(`LAZY_ROUTE_MODULES`; 1,281 routes per RESUME).
**First-load re-measured 441,473 B gz** by the repo's
static-graph gzip-9 method (44-module graph from
`js/app.js` + index/CSS/fonts/vendor/manifest, as in
`tests/test_p11_perf.py`): the same method reproduces
441,144 B exact at the Phase 44 base `3a724e71`, so the
441,347 B figure carried as current was stale — it
predated the Phase 45 seam CSS (`eaa56c58` style.css
+4 lines; measured 441,473 B at `eaa56c58`, `1735f1fc`
and base alike). Headroom 13,527 B under 455,000.
Given/RESUME: milestone 8,727 passed-equivalent / 0
genuine / 112 skipped of 8,864, tabs 406 + smoke 155, no
single green full run claimed. Push state: Phase 38
pushed 2026-12-16 remote `5152b7be` and pulled; Phase
39–45 local only in this tree; **push till Phase 44
instructed 2026-12-17 and running separately, its result
not claimed here**; no further push without a fresh
explicit instruction. QR pairing works on a real phone
(2026-12-16); laptop chat + mobile-quality/latency
retests pending, neither claimed fixed/perfect.

## Stale groups fixed (7)

1. First-load 441,347 → **441,473 B gz** (headroom
   13,653 → 13,527 B) in every current pointer: README
   Phase 45 clause, ARCHITECTURE §15 summary + tail,
   `docs/ALL_IN_ONE_COVERAGE.md` snapshot,
   `docs/OPERATOR_RUNBOOK.md` head,
   `docs/UI_SIMPLIFICATION.md` Phase 45 refresh,
   `docs/DESIGN.md` Phase 45 close line, RESUME head +
   Phase 45 COMPLETE section, CODEX head. Dated Phase
   44-and-earlier figures kept.
2. Push state presented as "local only until a fresh
   push instruction / no push without fresh explicit
   instruction" → Phase 38 pushed `5152b7be` and pulled,
   Phase 39–45 local only in this tree, push till
   Phase 44 instructed 2026-12-17 and running
   separately with its result not claimed here, no
   further push without a fresh instruction — in README
   (latest-push-state + version-story clauses),
   ARCHITECTURE §15 summary + tail, RESUME head +
   Phase 45 section, CODEX head, runbook head + §10
   (incl. the approval-cards closing line),
   ALL_IN_ONE snapshot, and the REPO_COVERAGE /
   AUDIT_2026-10-26 / STUDIO_AUDIT current-state
   banners. Snapshot-compression and Ask/Deny-only (no
   Allow setting) explanation unchanged.
3. RESUME superseded pointer still named the Phase 42
   COMPLETE section as current (156 JS, 630/624, 172
   settings, 452,886 B gz, Phase 39–42 local) → Phase 45
   COMPLETE section with the measured Phase 45 shape.
4. CODEX_PROGRESS tail ended at Phase 44 ("Phase 45
   next") while its head already said Phase 45 COMPLETE
   → Phase 45 COMPLETE section appended (milestone,
   shape, push state as above, "Phase 46 next,
   non-stop").
5. CHANGELOG Phase 45 section had no docs-accuracy
   bullet and no COMPLETE milestone bullet (Phase 44
   section has both) → P45-DOCS bullet + Phase 45
   COMPLETE bullet added (8,727 of 8,864, shape,
   441,473 B gz with the re-measurement note, push
   state as above, retest honesty).
6. Runbook §10 local commit count 1,740 at Phase 45
   close → 1,742 (measured `git rev-list --count` at
   base `4d7f0444`; 1,741 pre-merge).
7. `docs/DESIGN.md` body table still gave OLED
   `--bg-base` at `style.css:5339` (its own Phase 45
   close line already said 5343) → 5343, plus a Phase
   46 P46-DOCS re-read line against the Phase 45-close
   tree (OLED 5343, light/dark 150/220, `--surface-page`
   130, 49 tokens, 175 settings, UI38 rounds 17–38,
   first-load 441,473 B gz).

Drift pin rolled with the docs
(`tests/test_docs_routes_drift.py`): first-load needles
441,347 → 441,473, runbook commit needle 1,740 → 1,742,
plus P46 assertions pinning groups 1–7 (push-instructed
clause in README/ARCH/coverage/runbook/RESUME/CODEX,
441,347 absent from README/ARCH as current, RESUME
Phase 42 pointer gone, CODEX/CHANGELOG Phase 45
COMPLETE present, docs/DESIGN P46 re-read + OLED 5343
body line). Dated-history needles kept.

## Evidence / leftovers

Isolated (`--cached-embeddings --scratch-dir
/dev/shm/p46docs`): test_docs_routes_drift +
test_coverage_audit_batch6 + test_skill_provenance +
test_cluster_d_records 26 passed / 1 skipped, exit 0;
count_docs_numbers --check-arch exit 0; audit_icons
clean; check_skills OK (46); reference inventory valid
(95); first-load gzip walk 441,473 B (441,144 B exact
reproduced at Phase 44 base, proving the method).
Grep proof after fixes: remaining "441,347" hits are
the two explanatory re-measurement notes (CHANGELOG
Phase 45 COMPLETE bullet, docs/DESIGN P46 re-read) and
dated phase records; no current pointer claims the
push-till-44 result; no "chat fixed"/"mobile perfect"
claim; 100% customizable appears only as "not claimed".
Leftovers unchanged: his laptop chat retest and phone
mobile-quality/latency retest pending the next
push/pull (QR pairing itself works on the real phone;
chat not claimed fixed for him, mobile not claimed
perfect); Phase 45 local, push till Phase 44 running
separately and not claimed here, no further push
without a fresh explicit instruction; live legs
unexercised (online providers, real mailbox, engines,
OAuth, physical screen reader); coverage 86.39% last
measured (Q3, not re-measured); literal 100%
customizable not claimed; desktop-app requirement
recorded only, packaging gate stands.
