# FIX34-D — speed/performance/memory/security (worker D)

Base `7519dd45`, branch `fix34-d`, worktree `sangam-fix34-d`.
Phases stopped, no new features, no push/ZIP, not merged.
Backend-only round: no frontend files touched, first-load
unchanged at **444,875/455,000 B gz** (budget unchanged).
6 defect groups, regression tests in `tests/test_fix34_perf.py`
(39 tests). Bench: `/dev/shm/fix34d/bench.py`, same shapes
before/after on the throttled VM under parallel round-34
workers (times contended; payloads/query counts exact).

## Groups

1. **PAT fetch/execution doors** (`account_security.py`): an
   admin-lite PAT could run a research job (web fetch into the
   owner's store — the knowledge-crawl/ingest-url precedent),
   execute an artifact's HTML/JS in headless Chromium
   (`POST /artifacts/{id}/render-check` — the pixel-read
   browser precedent), and re-execute a saved tool call with
   its stored arguments (chat tool-call retry — the agent
   tool-execution precedent). Now session-only. Reads, job
   creation/cancel and ordinary admin-lite writes unchanged.
   Pure model-spend starts (debate/eval/prompt-ide/media
   graph) deliberately left: chat/compare/gateway spend is
   already admin-lite, budget-capped.
2. **Connectors N+1** (`connectors_routes.py`,
   `connector_service.py`): list re-queried the primary oauth
   row per connected connector despite the rows already being
   loaded — **13 queries -> 1** at 12 connected (bench;
   primary-order semantics identical, pool-row test pinned).
   Multi-app search loaded a connection per registry
   definition, connected or not, search-capable or not; one
   light prefilter query now, only connected search-capable
   connectors load (token refresh/granted check unchanged):
   12 registered/7 connected **12 -> 8 queries**, and
   unconnected definitions pay nothing as the registry grows.
3. **Notebook light lists** (`notebooks_routes.py`): sources,
   notes, transforms and insights hauled every row whole for
   screens showing kind/ref, title + `content[:120]`, name +
   `output[:200]`, or nothing. Preview-capped in SQL, heavy
   fields omitted not emptied (`summary_text`, `prompt`,
   `source_ids`, list `outgoing_links` — detail/create
   responses unchanged), truncation labelled
   (`content_truncated`/`output_truncated`). Bench 200 rows
   x 5 KB each: sources **1,044,193 -> 40,193 B**, notes
   **1,040,591 -> 62,191 B**, transforms
   **1,428,796 -> 67,596 B**, insights
   **1,027,704 -> 133,104 B**. Note-list link regex-parsing
   over full content per row also gone.
4. **Arena leaderboard** (`compare_routes.py`): hydrated
   1,000 vote rows whole (prompt + models_compared) to count
   winner/loser. Two columns now, same board/total/order
   semantics; bench ~19/16 ms -> ~7/8 ms (contended).
5. **Secret-scrub gaps** (`response_events.py`,
   `contracts.py`, mirrored exactly): credential `*_key`
   prefixes the vendor list did not name (`session_key=`,
   `cookie_key=`, `jwt_key=`, `hmac_key=`, `aes_key=`,
   `vault_key=`, `kms_key=`, `backup_key=`, `device_key=`,
   `admin_key=`, `deployment_key=`, `unlock_key=`,
   `tenant_key=`, `database_key=`), text/data/string/
   material/content-suffixed secret labels (`password_text=`,
   `secret_data=`, `token_string=`, `secret_material=`,
   `key_material=`), pass phrase in is/colon form, and
   `conn_str=`/`connection_string=` values. Ordinary `*_key`
   bookkeeping (`sort_key`/`cache_key`/`primary_key`/
   `public_key`), `token_count=` and "pass phrase is
   required" survive.
6. **Cassette record cap** (`cassette.py`): `aread()` loaded
   the whole upstream body before the 1 MB budget check — a
   huge response was held whole to be refused. Capped
   mid-stream, aborting just past the budget (32 MB streamed
   body: peak **2.2 MB**); capture still aborts, never
   truncates, small bodies record unchanged.

## Tests

- `tests/test_fix34_perf.py`: **39 passed** isolated
  (`run_isolated_tests.py --cached-embeddings --scratch-dir
  /dev/shm/fix34d`).
- Adjacent: fix33 perf/backend, batch4 memory, compare
  arena, connector acceptance, deep knowledge, notebook
  picker transforms, blind compare, account security,
  security redaction: **162 passed** isolated, same scratch.

## Honest remaining

- Scrub still costs ~66 ms on 10 KB of prose (213 patterns,
  every log record); a trigger prefilter was judged
  parity-risky this round and not attempted.
- Pure model-spend run starts remain admin-lite by design
  (see group 1); cold local first reply unchanged.
- Owner's laptop/phone retest is the real proof; not claimed
  perfect, no zero-defect claim.
