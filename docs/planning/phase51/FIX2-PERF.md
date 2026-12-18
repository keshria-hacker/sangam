# FIX2-PERF — speed budgets measured, worst offenders fixed (fix-and-perfect round 2, batch C)

Branch `fix2-perf`, base `58997da3` (Phase 51 COMPLETE). Counts
unchanged 729/4/0. No route/tool/table/setting/Alembic change, no
new features, no budget raised, no behaviour change, no push.
Seeded probe: 301 chats / 7,000 messages / one 1,000-message chat,
isolated DB. The shared VM was heavily contended by parallel
batches (load 5–7 on 1.5 CPUs for much of the run), so byte/query
counts are exact and wall figures are labelled noisy with the
quietest observed values preferred. Owner-laptop numbers are not
claimed from these.

## Budget table (before → after)

| Measure | Before | After | Notes |
| --- | --- | --- | --- |
| Cold startup to `/health` 200 (pycache cleared, real uvicorn) | 14.8 s contended | unchanged code path | diffuse import, see below |
| Warm startup to ready | 6.1 s quietest / 13.6–18.5 s contended | same | import `backend.main` 4.5–5.2 s of it; lifespan inline 0.5–0.8 s (TEST_MODE) |
| RSS idle at ready | 129–152 MB (uvicorn) / 120 MB (TestClient) | same | 175–202 MB peak under seeded load probe |
| First load | 426,415 B gz / 52 files / 1,611,687 B raw | 426,667 B gz / 52 files (+252 B ETag logic) | budget 455,000 unchanged, 28,333 B headroom; tripwire ≤430,000 still passes |
| Render-blocking scripts | marked deferred, purify classic (22,216 B raw parse before first paint) | both deferred | DOMPurify only read by module code, which runs after deferred scripts (marked precedent) |
| Chat TTFT, mock, warm | first content 34–85 ms | same | first-ever turn in a fresh process 2.0–5.3 s (Chroma/tokenizer lazy import; TEST_MODE disables the warm thread) |
| First-chat warm thread delay | 5.0 s sleep before warming | **1.0 s** | fast sign-in + "hi" raced the old delay + multi-second Chroma open; CPU now spent during welcome/sign-in |
| Chat TTFT, qwen2.5:0.5b warm via Sangam | first content 0.50–2.30 s contended (raw Ollama warm 0.40 s quietest, 7.1 s contended) | same | shared Ollama instance was another batch's; cold TTFT not re-measured (would mean unloading their model) — P51 record: raw cold 4.68 s / warm 0.09 s |
| Search: palette chats `GET /chats?q=` | 33,801 B, 2 queries, conditional already | same | FTS trigram path (P13/P14) |
| Search: `GET /knowledge/search` | 1,701 B, 4 queries; chat lane loaded full Chat rows ×≤500 for id+title | **id+title only** (main + fuzzy pool) | P15 document-lane narrowing applied to chats; results byte-identical, test-pinned |
| Search: web `GET /search` | 502 offline after provider timeout (first calls 5.0–6.7 s) | unchanged | external provider; honest leftover below |
| Tab open (lazy JS, raw) | create 946 KB, settings 432 KB, knowledge 391 KB, runs 207 KB, work 129 KB, library 126 KB, calendar/workflows ~119 KB | same | first API hit also pays lazy-route import (notes first 0.80–1.00 s contended, then ~20–73 ms); background preload (P27) covers real runs, TEST_MODE skips it |
| Mobile polls | settings 30 s, telling 60 s, approvals 15/60 s, plan 60 s, background-turns 3 s, runs 5 s, ops 15 s — all conditional/hidden-aware/single-flight already | same + bell/catalogue below | no unconditional always-on poll found |
| `GET /notifications` (bell reopen) | full 50-row inbox every reopen, no ETag | **304/0 B unchanged**, full body same response on change | frontend keeps ETag, 304 keeps rendered list + status, error clears validator |
| `GET /models` (every boot/picker open) | 5,314 B (mock-only catalogue; 6,245 B with qwen) every time, no ETag | **304/0 B unchanged** | still probes providers live (freshness unchanged); incomplete-providers header rides 200 and 304; frontend snapshot makes 304 identical for picker/compare/IDE callers |
| Chat list / detail revalidate | 304/0 B but server serialises to hash (33,787 B list, 159,597 B big-chat page) | same | honest leftover below |
| Long lists | sidebar ≤100 chat rows DOM; message page latest 200, older on demand; chat list cap 100 | same | no unbounded render found |
| Endpoint query counts (deterministic) | tasks 3, runs 3, memory 2, knowledge-search 4, models 4, chats 2, notifications 2, health 1 | same counts | empty-list medians 7–76 ms under contention are TestClient/loguru/contention, not query shape |

## Fixes (5, all behaviour-preserving)

1. `GET /notifications` conditional (`conditional_json`, already
   imported but unused there) + bell client ETag/304/error-clear.
2. `GET /models` conditional + client snapshot; wire shape pinned
   field-for-field against `ModelInfo` (response_model bypass is
   exact), bogus validator answers full body.
3. Knowledge-search chat lane selects `Chat.id, Chat.title` only.
4. `purify.min.js` deferred like `marked.min.js`.
5. First-chat warm delay 5 s → 1 s.

## Tests

New `tests/test_fix2_perf.py` (**5 passed**): notifications
304/0 B + change-answers-full + new ETag; models 304/0 B + exact
`ModelInfo` shape + bogus-validator full body; knowledge chat lane
exact results + fuzzy pool + no-full-row pin; purify defer + frontend
ETag pins; warm delay = 1.0 s + zero-delay warm never raises.
Neighbours (p51/p50 perf, scheduled notifications, models, FIN-5
search ranking, wb-startup, opt8): **112 passed, 1 failed** —
`test_opt8_frontend_perf` style.css pin (<82,500 B gz; actual
82,875 B) fails identically at base `58997da3` (style.css untouched
by this batch; seam's to re-base, pin not raised here). Re-run after
the models refactor: fix2 + models **51 passed**. Ruff on touched
backend: same finding count as base (222→221 after absolute-import
fix; new test clean). `node --check` clean on both touched JS files.
All via `run_isolated_tests.py`.

## For the coordinator (not edited here, per batch rule)

- Shape: **+1 test file** (693 → 694). First-load re-measured
  **426,667 B gz** wherever 426,415 is cited; budget 455,000
  unchanged. No JS file count change.

## Honest remaining slow spots

- **Startup import is diffuse** (~4.5–5.2 s quiet, 1,018 modules):
  `backend.models` 395 ms self, FastAPI openapi models 201 ms,
  dozens of `*_models` modules 40–85 ms each (188 tables of
  declarative class creation), `backend.api` 3.98 s cumulative.
  No single safe cut found; deferring extension registration
  (voice/image/teams/learn/analytics imports inline in lifespan)
  would change `/health` registered counts and first-request tool
  availability timing — recorded, not done.
- **Chat list/detail ETags still serialise server-side to hash**
  (P49/P50 limit): a cheap version stamp risks missing edits that
  do not bump `updated_at`; not guessed here.
- **`/models` still probes every provider live** on each call
  (Ollama HTTP + cloud lists); only the body is saved on 304.
  A TTL would change the "live list" contract (REF-11).
- **Web search offline** waits out the provider timeout before the
  honest 502 (5–7 s first calls here); shortening it trades against
  slow-but-working providers.
- **First-ever chat** still pays Chroma/tokenizer import if it
  beats the 1 s-delayed warm thread; **cold local-model TTFT**
  remains the model's load time (select-warm + keep-alive, P51).
- style.css is 82,875 B gz — the single biggest first-load file and
  over its opt8 pin at base; splitting it is a design-system change,
  not a perf-batch edit.
