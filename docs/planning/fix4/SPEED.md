# FIX4 SPEED — measured, worst wire offenders fixed (fix-and-perfect round 4)

Branch `fix4-speed`, base `7ac47928` (FIX3 seam). Phases stopped,
no new features, counts unchanged 729/4/0, no route/tool/table/
setting/Alembic change, no budget raised, no push. Seeded probe:
300 chats / 6,980 messages / one 1,000-message chat / 500-char
summaries, isolated DB in /dev/shm/f4spd. Parallel fix4 batches
contended the shared VM heavily (load up to 8.9 on 1.5 CPUs), so
byte/query/CPU counts are exact and wall figures are labelled
noisy; owner-laptop numbers are not claimed from these.

## Budget table (before → after)

| Measure | Before | After | Notes |
| --- | --- | --- | --- |
| Cold startup import `backend.main` | CPU 2.29–2.89 s, wall 5.3–11.8 s contended, RSS 103–111 MB, 1,006 modules | unchanged code path (+`re` import) | diffuse: SQLAlchemy declarative (188 tables) + pydantic + FastAPI; top self backend.models, chats_routes, feature_tools, schemas — no single safe cut (FIX2/FIX3 conclusion stands) |
| Cold start to `/health` 200 (real uvicorn, fresh DB, mock) | 4.32 / 6.09 s | same path (14–22 s under load 4–9, not comparable) | import-dominated |
| First load source-graph | 432,762 B gz / 52 files / 1,629,986 B raw | 432,883 B gz (+121 B boot-overlap code) | budget 455,000 unchanged, 22,117 B headroom |
| **First load served wire** | **406,568 B gz** (after FIX3 CSS strip) | **324,215 B gz (-82,353, -20%)** | served JS+HTML comment-stripped, below; raw served 1,393,472 B vs 1,630,239 B source |
| Eager JS (44 modules) | 306,704 B gz / 1,058,585 B raw | **227,444 B gz / 884,786 B raw** | ~160 KB rationale comments; phone also parses 174 KB less per cold load |
| index.html (no-store, every reload) | 13,458 B gz / 56,395 B raw | **10,545 B gz / 49,501 B raw** | 62 comments |
| All frontend JS (187 files) | 2,406,567 B gz | 2,168,291 B gz (-238,276) | lazy tabs too: runs 37,045→28,535, knowledge 33,374→26,101, agents 30,050→26,207, spreadsheet_core 122,474→107,661 B gz |
| app.js served (real uvicorn) | 10,250 B gz | 7,103 B gz | |
| Chat TTFT, mock, warm | first byte 90–269 ms, first content 110–379 ms contended; first-ever turn 2.82 s (lazy imports, warm thread covers real runs) | unchanged code path | |
| Chat TTFT, qwen2.5:0.5b local (own Ollama :11435) | cold first byte 19.4 s, warm 2.5 / 3.5 s — **load 8.9, not comparable** | same model path | P51 quiet record stands: raw cold 4.68 s / warm 0.09 s, Sangam warm "hi" 0.11–0.48 s; select-warm + keep-alive already landed |
| Boot API sequence | settings → models → chat list → open chat, all serial | **models ∥ chat list** (Promise.all; both swallow own errors) | saves the shorter latency (~17–20 ms seeded here, more on phone LAN / Ollama probing) before first chat opens |
| Mobile load | 52 first-load files, 406,568 B gz wire + boot APIs | 52 files, **324,215 B gz**; boot overlap above | request count unchanged; import graph depth 2 (app→21→22), so waterfall is 3 rounds |
| Mobile idle polling (visible) | settings 30 s, approvals 45 s empty/15 s pending, plan 60 s, telling 60 s — all conditional 304, hidden-aware, single-flight | same | ~5.3 req/min idle, mostly 304/0 B; no unconditional poll found |
| `GET /api/chats` (100 rows seeded) | 41,901 B, 2 queries | same | summary cap + limit from FIX3 hold |
| `GET /api/chats?limit=3` | 1,258 B, 2 queries | same | |
| Palette search `GET /chats?q=` | 18,003 B, 2 queries | same | FTS trigram when lifespan ran |
| `GET /knowledge/search` | 1,742 B, 4 queries | same | |
| Big chat detail (1,000 msgs, page 200) | 85,711 B, 5 queries; 304 still builds body to hash | same | honest leftover (below) |
| `GET /models` | 5,314 B mock, 4 queries, 304/0 B | same | live provider probing unchanged (REF-11); /api/show cached FIX3 |
| Other endpoints (seeded) | settings 49 B/2q, notifications 20 B/2q, telling 402 B/3q, features 157 B/1q, tasks 62 B/3q, notes 39 B/3q, projects 15 B/2q, memory 2 B/2q, health 30 B/0q | same | no N+1 found; DB hot paths indexed (ix_messages_chat_history, ix_chats_updated_id, ensure_perf_indexes) |
| Tab open (lazy JS gz) | runs 37,045, knowledge 33,374, agents 30,050, workflows 28,351, library 28,157, settings sections 19,710 | runs 28,535, knowledge 26,101, agents 26,207 (others likewise -15–25%) | first API hit also pays lazy-route import; background preload covers real runs |

## Fixes (3)

1. **Served JS comment strip** (`frontend_static.strip_js_comments`
   + `serve_frontend._strip_js_comments` twin, byte-identical,
   corpus-test-pinned). A real lexer, not a regex sweep: strings,
   template literals incl. `${}` interpolation, and regex literals
   are tokenised; regex-vs-division is decided from the previous
   token with paren/brace kind stacks (control parens and block
   braces allow a following regex). Licence (`/*!`, `//!`) and
   `//#` source directives and hashbangs survive; block comments
   become their own newlines (line numbers + ASI survive); line
   comments drop to their newline. Anything unlexable returns the
   input untouched (fail-closed). Minified bundles (average line
   >200 chars: mermaid/KaTeX/marked/purify) are skipped whole —
   lexing mermaid's 2.9 MB cost ~2 s CPU for zero bytes, and their
   licence banners are kept anyway; Sangam source averages
   ≤111 chars/line. Identity (no-gzip) responses still serve the
   source file as-is (FIX3 CSS precedent). Strip cost is once per
   file version, inside the existing bounded gzip cache
   (chat.js ~0.08 s CPU cold, cached after).
2. **Served HTML comment strip** (same twin pattern): tag-aware
   scanner; markers in attribute values, raw-text elements
   (script/style/textarea/title/…) and CDATA survive; conditional
   comments kept; unterminated markup fails closed; newlines
   preserved.
3. **Boot overlap**: `startApplication` loads models and the chat
   list concurrently (`Promise.all`); both loaders already swallow
   their own errors, so failure behaviour is unchanged.

Roundtrip pins updated to stripped equality (opt8 index, p44
served JS), the FIX3 CSS precedent.

## Tests

New `tests/test_fix4_speed.py` (**5 passed**): JS lexer cases
(strings/templates/regex/division/control-paren/block-brace/ASI/
licence/hashbang/minified-skip/fail-closed); whole-corpus twin
identity + line-count + idempotence + one node process parsing
every stripped file (187/187, module goal, sw.js classic); HTML
cases + twin; first-load source ≤455,000 and wire ≤330,000 with
served-form checks; boot-overlap pin. Neighbours via
`run_isolated_tests.py` (scratch /dev/shm/f4spd): fix4 + fix3 +
fix2 + p44 + opt8 + p9 + p11 **52 passed**; p26 + wb-startup +
p5-b + startup + p51-mobile + p12 + p14 **57 passed**. Ruff:
touched files carry only the 3 pre-existing findings.
`node --check` clean on app.js.

## For the coordinator (not edited here, per batch rule)

- Shape: **+1 test file** (702 → 703). First-load source-graph
  re-measured **432,883 B gz** wherever 432,762 is cited; budget
  455,000 unchanged. Served wire is now **324,215 B gz** — if the
  budget metric should track wire instead of source, that is a
  coordinator decision, not made here (FIX3 note stands, now with
  a 108 KB gap between the two metrics).
- Served JS/HTML bytes intentionally differ from source (comments
  only; line numbers preserved, so stack traces still map).
  Identity responses serve source, as with CSS.

## Honest remaining slow spots

- **Startup import is diffuse** (~2.3–2.9 s CPU, 1,006 modules):
  declarative tables + pydantic + FastAPI. No single safe cut;
  deferring registration would break create_all/health counts.
- **Cold local-model TTFT** remains model load time (select-warm +
  keep-alive landed P51); this run's numbers were contention-
  inflated and are not claimed against the owner laptop.
- **Chat detail/list 304s still serialise server-side to hash**
  (85,711 B big-chat page, 5 queries); a cheap version stamp
  risks missing edits that do not bump `updated_at`.
- **`/models` still probes every provider live** per call
  (parallel; REF-11 live contract).
- **Modulepreload not added**: 43 links would cost ~430 B gz in
  no-store index.html and a hand-synced list, to save ~2 import
  waterfall rounds (graph depth is only 2). Recorded option, not
  taken.
- **JS whitespace still ships** (only comments stripped);
  minification would break stack-trace readability for ~another
  10–15% wire — not guessed here.
- **Web search offline** waits out the provider timeout before
  the honest 502 (FIX3 record).
- **First-ever chat / first lazy tab** still pay lazy imports if
  they beat the background warm/preload threads.
