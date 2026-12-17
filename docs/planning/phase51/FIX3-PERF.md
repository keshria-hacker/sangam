# FIX3-PERF — speed measured, worst offenders fixed (fix-and-perfect round 3, batch SPEED)

Branch `fix3-perf`, base `6317492b` (FIX2 seam). Counts unchanged
729/4/0. No route/tool/table/setting/Alembic change, no new
features, no budget raised, no push. Seeded probe: 300 chats /
7,000 messages / one 1,000-message chat / 500-char summaries /
50 notifications, isolated DB in /dev/shm. The shared VM was
contended by parallel batches (load ~0.7–1.8 on 1.5 CPUs), so
byte/query/CPU counts are exact and wall figures are labelled
noisy. Owner-laptop numbers are not claimed from these. No Ollama
server was running here, so local-model TTFT was not re-measured
(P51 record stands: qwen2.5:0.5b raw cold 4.68 s / warm 0.09 s;
Sangam warm "hi" 0.11–0.48 s).

## Budget table (before → after)

| Measure | Before | After | Notes |
| --- | --- | --- | --- |
| Import `backend.main` | CPU 1.83–2.06 s, wall 1.93 s quiet / 4.1–5.3 s contended, RSS 103 MB, 1,018 modules | unchanged code path | diffuse: SQLAlchemy declarative (188 tables) + pydantic + FastAPI; top self backend.models 212 ms, fastapi.openapi.models 126 ms; extension registrations only ~33 ms CPU total — no single safe cut |
| Cold start to `/health` 200 (real uvicorn) | 10.5–12.6 s contended (import-dominated; lifespan inline ~0.5 s, init_db first call 346 ms CPU then ~15 ms) | same | RSS idle at ready 128–139 MB |
| First load (source-graph method) | 428,758 B gz / 52 files / 1,618,550 B raw | 428,755 B gz (stray-quote byte) | budget 455,000 unchanged, 26,245 B headroom; **tripwire ≤430,000 has only 1,245 B headroom** — coordinator warning |
| First load wire (actual served gz) | ~428,758 B (CSS comments shipped) | **403,807 B gz** | served CSS comment-stripped, see below |
| style.css wire | 83,786 B gz / 415,898 B raw (443 rationale comments = 51 KB raw) | **59,552 B gz / 365,114 B served** (-29%) | source comments untouched; string-aware scanner, /*! kept, comment→one space; both static paths (backend + serve_frontend); fonts.css 947→418 B gz too; opt8 <82,500 pin passes again (was failing at base) |
| Chat TTFT, mock, warm | first byte 19–34 ms, first content 29–94 ms | same (21–51 / 31–60 ms) | first-ever turn in fresh process 624–802 ms first byte (lazy imports; warm thread covers real runs, TEST_MODE skips it) |
| Chat TTFT, local mini model | not measured (no Ollama here) | — | P51 numbers above; select-warm + keep-alive already landed |
| `GET /api/chats` (100 rows, seeded) | 83,928 B, p50 12.5 ms, 2 queries | **42,023 B** | list summary capped 81 chars in SQL (sidebar shows 80 + ellipsis iff >80: identical render; full summary stays on `/chats/{id}/summary`) |
| Home recent chats `GET /api/chats?limit=3` | limit silently ignored: 83,928 B / 100 rows for 3 titles | **958 B / 3 rows** | limit honoured 1–100, default 100, cursor contract unchanged, out-of-range = honest 422 |
| `GET /api/chats/{big}` (1,000 msgs, page 200) | 107,015 B, p50 35.8 ms, 5 queries; 304 still serialises to hash | same | honest leftover |
| Search: palette `GET /chats?q=` | 84,451 B p50 11.8 ms | 42,551 B (summary cap) | FTS trigram when lifespan ran |
| Search: `GET /knowledge/search` | warm 14–20 ms match, 85–110 ms no-match in probe (no lifespan → LIKE scan; real app verifies FTS at startup), 4 queries, 1,871 B | same code | first-ever call 2.3–3.1 s = lazy route import; background preload covers real runs |
| Search: web `GET /search` offline | 502, p50 1.40 s / p95 5.07 s | unchanged | provider timeout budget already capped (DDG lite 6 s / html 10 s, hard wait_for); negative cache would mask recovery — not done |
| `GET /models` | 5,314 B mock, p50 43.9 ms, 4 queries, 304/0 B unchanged; **+1 Ollama `/api/show` POST per installed model on every call** (chat reasoning path: per message) | `/api/show` cached 120 s per (base, model): 5 reads = 1 POST measured | failures/empty never cached; bounded 64; live provider list probing unchanged (REF-11) |
| `GET /notifications` | 19,859 B / 50 rows, p50 17.3 ms, 304 unchanged | same | body displayed in full in bell — not truncated |
| Other endpoints p50 (seeded) | health 5.6 ms, tasks 10.7, notes 15.7, automations 10.2, workflows 7.7, calendar 9.4, runs 16.0, memory 11.9, projects 10.0 — all ≤5 queries | same | no N+1 found |
| Tab open (lazy JS gz) | runs 37,045, knowledge 33,374, agents 30,050, workflows 28,349, library 28,157, create 25,092, settings 19,710, automations 18,515 | same | first API hit also pays lazy-route import (~0.2–0.45 s CPU); background preload (P27) covers real runs |
| Mobile load | 52 first-load files, wire ~428,758 B gz + boot APIs (auth/settings/models/chats conditional) | wire **403,807 B gz**; Home chats 83,928→958 B | request count unchanged |
| Mobile idle polling (visible) | settings 30 s, approvals 45 s empty/15 s pending, plan 60 s, telling 60 s — all conditional 304, hidden-aware, single-flight; background-turns 3 s only while a turn is active | same | ~4.6 req/min idle, mostly 304/0 B; no unconditional poll found |
| Memory RSS | idle 128–139 MB (uvicorn), 137 MB seeded TestClient, 213–219 MB after seeded load probe | same | gzip cache bounded 16 MB, memory pool cache bounded 8,192; no unbounded cache found |

## Fixes (4)

1. `GET /chats` honours `limit` (Home already sent it) and caps
   the list summary at 81 chars in SQL.
2. Served CSS is comment-stripped in both static paths
   (`frontend_static.strip_css_comments` +
   `serve_frontend._strip_css_comments` twin, byte-identical,
   test-pinned). Identity (no-gzip) responses still serve the
   source file as-is. Also removed one stray `"` in style.css
   that invalidated the (unused) `.dict-cancel` rule.
3. Ollama `/api/show` model details cached 120 s (success only).
4. Roundtrip pins in opt8/p9/p11 updated to stripped-CSS equality
   (the served bytes intentionally changed; rules identical).

## Tests

New `tests/test_fix3_perf.py` (**3 passed**): limit honoured +
summary cap + summary endpoint full + 422s; CSS strip scanner
(string/licence/token-separation/non-UTF-8) + served wire <65 KB
and >20 KB under source gz + twin identical; Ollama details
cache (5 reads = 1 POST, per-model entries, failures/empty never
cached). Neighbours via `run_isolated_tests.py` (scratch
/dev/shm/f3p): fix3 + fix2 + opt8 + p9 + p11 + p44 + models
**92 passed, 1 failed** — p11 roundtrip pin, fixed as above and
re-run green with memory summary tests (11 passed; one
test_memory failure without `--cached-embeddings` was the missing
Chroma archive in scratch, green with it). Ruff: new test clean;
touched backend files carry pre-existing findings only.

## For the coordinator (not edited here, per batch rule)

- Shape: **+1 test file**. First-load source-graph re-measured
  **428,755 B gz** wherever 426,415 is cited; budget 455,000
  unchanged, tripwire headroom only 1,245 B. Served wire is now
  403,807 B gz — if the budget metric should track wire instead
  of source, that is a coordinator decision, not made here.
- List-summary cap is a payload behaviour change: API consumers
  of `GET /chats` now see at most 81 summary chars (full text on
  `/chats/{id}/summary`). Sidebar rendering is identical.

## Honest remaining slow spots

- **Startup import is diffuse** (~1.9 s CPU, 1,018 modules):
  declarative table creation + pydantic + FastAPI. No single
  safe cut; deferring model registration would break
  create_all/health counts.
- **First-load tripwire** (430,000) has 1,245 B headroom on the
  source-graph metric; the next eager JS/CSS addition trips it
  even though served wire dropped 25 KB.
- **Chat detail/list 304s still serialise server-side to hash**
  (107 KB big-chat page); a cheap version stamp risks missing
  edits that do not bump `updated_at`.
- **`/models` still probes every provider live** per call
  (parallel; REF-11 live contract). Only `/api/show` is cached.
- **Web search offline** waits out the provider budget before
  the honest 502 (p95 ~5 s here).
- **First-ever chat / first lazy tab** still pay lazy imports if
  they beat the background warm/preload threads.
- JS comments (~557 KB across all modules) still ship; stripping
  them safely needs a real tokenizer (regex/template literals) —
  not guessed here. index.html comments cost ~2.9 KB gz; inline
  scripts make stripping risky — skipped.
