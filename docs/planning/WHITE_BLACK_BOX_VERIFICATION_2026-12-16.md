# White-box + black-box verification report — 2026-12-16

Owner order (2026-12-15 22:57 IST, refined 2026-12-16 00:32–00:33):
after Phase 30, white-box + black-box testing of everything
including design, manual + automation, non-stop; then re-test
against the software and the requirements; report actual results;
again test, plan and fix defects; refine quality, access and
usability before any next phase. Reason given: "the app is getting
broke … malfunctioning unable to open perfectly."

Base: Phase 30 complete `a0fbe66c` (7,654 passed-equivalent / 0
genuine / 112 skipped of 7,766; tabs 406, smoke 155; counts
729/4/0). Final HEAD after verification + refinement: see git log
(1,459 commits at report time). Local only, no push, no packaging,
flagged decisions untouched, language held.

## Headline root cause — "unable to open perfectly"

Reproduced: cold backend ready in 13–22 s (fresh DB 21.6/21.3 s),
but the launcher waited only ~8 s, printed "Backend failed to
start or crashed" and never opened the browser, although Sangam
came up seconds later. Compounding causes: stale cached JS after
git pull (heuristic caching pinned old modules for days), welcome
screen giving up after ~3 s, first chat importing all of LiteLLM
(11 s) plus Chroma/RAG warm (~8 s) before first token, launcher
killing any app on ports 8001/5500, fresh-install MASTER_KEY
generation crashing under system Python, `.env` BOM silently
dropping MASTER_KEY, expired LAN cert killing startup, log-sink
creation able to crash import. All fixed (WB-STARTUP
`d3d24601`, `5d3ffed9`, `82b62c46`, `4efa8cb1`, `e076af64`):
patient 180 s readiness wait with plain progress, browser opens
when ready, `no-cache` revalidation, bundled pricing table,
background first-chat warm (first chat 5–6 s → 0.6 s after warm),
only stale Sangam cleared from ports, stdlib key generation,
utf-8-sig `.env`, HTTP fallback with clear message, sink fallback.
Phase-23-era DB upgrade verified: user/chat/messages/provider key
intact, 0 missing tables/columns.

## White box (WB-CODE `13961f9b`, WB-STARTUP above)

- Unauthenticated sweep: 1,330 `/api` routes → 1,310×401, 7×200
  (public by design), 6×404, 7×422, 0 5xx. Public surface pinned.
- Malformed bodies: 766 write routes × 5 payloads = 3,830
  requests → 59 server-500s on 14 routes. Fixed (shared
  `json_body` → plain 422). Re-sweep 0 500s.
- Wrong-typed fields: 766 × 3 = 2,298 requests → 9 500s on 5
  routes. Fixed with type guards. Re-sweep 0 500s.
- HIGH: secret leakage in logs — loguru `diagnose=True` printed
  frame locals (password/api_key) to stdout and `logs/app.log`.
  Fixed `diagnose=False, backtrace=False`, AST-pinned.
- Model-registration drift: 12 tables registered only via import
  order; `init_db`-first entry points got "no such table" 500s.
  Fixed, all 183 tables register deterministically.
- SSRF/traversal/owner-scoping/backup/Alembic parity verified;
  pixel-rag + yt-dlp TOCTOU residual later pinned in Q3
  (`b6457b5e`: host-resolver pin + fetch-time guard; local pinned
  proxy; live yt-dlp leg unexercised, not installed here).
- 2026-12-09 chat-reply stub flag resolved: real path, no stubs,
  reply streams/persists.
- Coverage (Q3, full suite in 10 sections): **86.39%**
  (100,319/116,118 statements). Suite under coverage: 7,617
  passed / 39 failed / 7 errors / 112 skipped — failures
  environmental/pin-rot/LAN-adapter, none Q3-caused; final
  regression below re-proved the merged tree.

## Black box (BB-TABS, BB-FLOWS)

- 29 tabs + 12 Settings categories × 4 walks (fresh/filled DB ×
  desktop/mobile) = 164 opens: all render real content, 0 page
  errors, 0 horizontal overflow. Design measured: paper default,
  logo 36×36, composer 131 px desktop, tab strip 43 px (was
  46 px with a destination tab — fixed `624192ed`), no duplicate
  title bar, sidebar New chat + Search + profile only, chalk
  Krishna welcome, empty scenes default / Devotional secondary.
- Journeys: chat stream/draft/temporary/search/import-export,
  agent live tools + approval + draft-only email, automation
  create/run/sub-workflow/failure honesty, office round-trips
  opened by real LibreOffice, diagram/poster/everyday/code,
  no-AI completeness 17/17, link-device states. Defects fixed:
  agent rejected mock model (`686dbafd`), dead QR for
  198.18.0.0/15 fake-IP (`d60765b4`), Code missing-file jargon,
  theme copy lying about default, automation trigger message
  (`4440da1d`).

## Re-test against requirements (REQ-733 `808e9c51`)

- Counts mechanical: 733 rows unique, 729 Implemented / 4 Partial
  / 0 Not — exact. Honest nuance: inventory is stricter
  (726/4/3 Not Verified process rules), so 729 is not 729
  runtime-proven.
- Stratified sample 179/733, 0 feature FAILs: 106 exercised
  (1,072 tests green), 44 e2e-script evidence (subset run PASS),
  29 process/code inspection. 3 rotted evidence pointers fixed +
  pin added. No downgrades needed.
- 4 Partials honestly Partial: SG-0095 (legacy decision),
  SG-0184/SG-0189 (live provider), SG-0676 (live voice engine).

## Re-test against owner's laws (REQ-LAWS `0ec5f03e`)

9 laws tested live: opens perfectly PASS (browser auto-opens,
19 log lines, 0 spam), design PASS, welcome PASS, no-AI PASS,
agent FAIL→FIXED→PASS (Approve button clipped unclickable,
hidden under sidebar toggle, raw tool names, no Undo — all
fixed, re-probed), QR states PASS (real phone not claimed),
single-person/data-home PASS, beginner PASS with notes,
accessibility PASS (keyboard, aria 0/18 unlabelled, contrast
13.81:1 / 6.48:1, 200% zoom, reduced motion).

## Defect-fix + quality/access/usability refinement (Q1/Q2/Q3)

- Q1-CALM `6c31c76d`: no-provider refusal repeated 6× and
  composer 167 px/disabled → one calm message, 131 px, typing +
  draft always work; agent transcript plain-first, developer
  detail one click deeper; strip-approve "network error"
  root-caused (rollback poisoned session) and fixed.
- Q2-ACCESS `084808fd`: 87 console.log lines removed (load log
  34 → 0, gate pinned); beginner discovery 3 clicks → 2
  ("Start here" group); mobile composer 292→244 px / 4→3 rows,
  model name readable; heading-order fixes; a11y sweep clean.
- Q3-QUALITY `b6457b5e`: tour/reindex slow paths bounded with
  plain 422 + budgets; SSRF TOCTOU pinned; lazy routes
  79 modules / 916 routes (eager 405 → 344, import CPU median
  2.50 → 2.41 s, OpenAPI byte-identical); coverage 86.39%.

## Final regression (merged tree)

Tabs **406 PASS**, smoke **155 PASS**, 0 SKIP (4 stale harness
pins re-based to intentional Q1/Q2 behaviour, `c1eb9f37`); delta
suite 58 passed + neighbours 23 passed; slop 0 FAIL/1 WARN;
arch exit 0; modules 155/155; ruff tests/ clean; first-load
448,144 B gz (<455,000; pin re-based <449,000 with measured
attribution, `ac59212f`); cold-open banner in ~6 s, 15 log
lines, 0 error/warning lines. Seam pins `3c77b668`.

## Remaining, honestly

- Real Windows laptop + real phone + firewall retest pending —
  pairing NOT claimed working. Owner: pull, hard-refresh once
  (Ctrl+Shift+R) to clear pre-fix cache, cold-open via
  `start.bat`; browser should open by itself within ~a minute.
- Live legs unexercised: real providers/keys, mailbox, image/
  voice engines, OAuth, yt-dlp live, physical screen reader.
- Cold start still import-bound (now survivable + messaged).
- Coverage gate `fail_under=66` not raised (deliberate follow-up);
  lowest large files devices_routes 47.2%, voice/engines 52.4%.
- 4 Partials stay Partial. Counts 729/4/0.

Sequence complete: white box → black box → requirements/laws
re-test → report → defect fixes → quality/access/usability
refinement. Next phases may now dispatch under non-stop mode;
gates stand (no push without fresh explicit instruction, no
packaging, flagged untouched, language held).
