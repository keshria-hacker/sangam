# FIX7-BB (fix-and-perfect round 7, phases stopped, no new features)

Base `430d5649`, branch `fix7-bb`, worktree `~/workspace/sangam-fix7-bb`.
Counts 729/4/0 unchanged, no push, flagged items untouched.
Black-box probe: `tests/e2e/probe_fix7_blackbox.py` (real backend +
Chromium, isolated snapshot DB, mock provider, fresh + filled).
White-box: in-process app, scratch `/dev/shm/f7b`, Ollama stubbed off.
Local-model leg: real Ollama + `qwen2.5:0.5b` from
`~/workspace/local-models`, real Sangam server, scratch DB, no cloud
keys. Shared VM with parallel fix7 hunts — timings are contended,
not laptop latency, and no speed claim is made from them.

## White box

- Unauthenticated sweep: all **2,701 API ops** (OpenAPI surface,
  `/api` + `/api/v1` aliases, cookie-less) — **0 5xx**, 0 exceptions
  (14 public 2xx, 2,687 4xx).
- Authenticated GET sweep: **965 ops** (streaming/SSE/WS/download/
  export excluded) — only 5xx is the deliberate Ollama-unreachable
  **503** on `GET /api[/v1]/models/ollama/{model}/modelfile` with
  plain recovery wording (same as fix6). 575 2xx, 388 4xx.
- Slow under contention (recorded for the speed hunt, not fixed
  here): code-graph cluster 175–208 s per GET at concurrency 6
  (`/api/code-graph/review|diagram|orphans|domains|repo-map`,
  `/api/knowledge/graph/check`), then a cliff to ≤16 s for
  everything else. All returned 200; none is claimed fast.

## Black box

- Fresh DB: all 36 destinations at desktop 1280 and mobile
  360/390/430 (144 opens). Filled DB: seeded 25 long-title chats,
  8 each notebooks/artifacts/automations/workflows/projects, then
  all 36 destinations at 360 and 1280 (72 opens). **216 opens,
  1 flagged**: fresh-430 `settings` measured len=0 once (no page
  errors, no failed requests; settings at 360/390/1280 fresh and
  both filled widths measured len 2,644–2,982, and the mobile
  Settings journey passed at len=2,982 — a one-off transition race
  under load, recorded for the screens hunt, not reproduced).
  Otherwise: max horizontal overflow 0, 0 page-error rows, 0 raw
  undefined/NaN/TypeError rows, requests/open median 4 max 35,
  open time median 1,250 ms max 4,205 ms (contended). Benign
  `ERR_ABORTED` on `/api/models` + `/api/approvals/strip` when
  navigating away mid-fetch (same as rounds 4–6); pre-login
  `GET /api/auth/me` 401 console noise is the session probe.
- Small hit targets (recorded for screens): desktop `settings`
  shows 79 controls under 40 px tall (fresh + filled 1280),
  `settings.models` 9; mobile widths 0–1.
- Journeys **9/9 PASS**: chat send with mock model on mobile 390
  (streamed reply, Copy/Regenerate), Documents, spreadsheet
  starter, Automations list + New automation tap, Settings mobile,
  artifacts panel beside chat on desktop, Settings → Models
  desktop, artifacts list mobile.
- Pairing page states (`/pair`, mobile 390): overflow 0; bad
  secret/code reach the API and 404 generically. Pairing start with
  LAN off: 403 plain "LAN mode is off. Turn it on in Settings →
  Devices first." `/api/devices/lan` and `/api/devices` 200.

## Real mini local model (Ollama + qwen2.5:0.5b, live)

Three full runs of 23 legs; run 1 found BB7-1/BB7-2 (21/23), run 2
proved BB7-2 fixed and exposed BB7-3 + the unbounded-generation
run (21/23), run 3 after all fixes: **23/23 PASS**.

- Model cold (not resident in `/api/ps`), register 201,
  `/api/models` lists `ollama::ollama/qwen2.5:0.5b` first.
- Cold plain "hi" streamed: TTFT 10.0–13.4 s across runs (model
  load + contention). Warm reply TTFT 1.7–3.0 s, total 2.3–4.8 s, correct answer ("2+2 equals 4"). Streaming
  events in order (status/message_start/text_delta…/usage/
  message_end). Model resident afterwards (keep-alive, ~580–680 MB).
- Agent tool (chat, `allow_tools`): before BB7-2 fix, 3/3 attempts
  produced **no tool event** (answer from memory). After fix:
  attempt 1 `tool_start → tool_result`, "The result of 17*24 is
  408", TTFT 17.6 s / total 20.3 s contended.
- Automation AI step (`action=agent`, local model): before BB7-1
  fix, run failed instantly — "request (2105 tokens) exceeds the
  available context size (2048 tokens)". After fixes: run
  **completed, 13 steps, model_invoked=true**, but run-now blocked
  **466 s** synchronously (13 model calls on a contended VM; see
  Remaining). Zero lease-heartbeat failures in run 3's server log
  (BB7-3 fix proven live).
- Telling: `POST /api/telling/collect`, `GET /telling/what-needs-me`
  and `GET /telling` all 200; after the failed automation run the
  digest correctly carried "Automation FIX7 local hello failed" as
  needs-you (run 1), and "Nothing needs you right now. All clear."
  when clean (run 2).
- Undo: delete automation returns `undo_journal_id`; `GET /api/undo`
  lists it pending; `POST /api/undo/{id}` restores it ("is back,
  turned off"); second apply is an honest 409 "already undone".
- Mobile browser (Chromium 390, real server + local model): login,
  composer send, streamed reply visible, overflow 0, 0 page errors.

## Defects (all fixed in this branch)

### BB7-1: agent/automation runs exceed tiny-model context
`LiteLLMAdapter.complete_with_tools` passed no `num_ctx`, so Ollama
used its 2048 default; the agent system prompt + tool schemas alone
are 2,105 tokens, so every automation/agent run on `qwen2.5:0.5b`
failed while chat (num_ctx floor 4096) worked. Fix: pass the same
stable `ollama_num_ctx` tier chat uses, sized for messages + tool
schemas; also cap tiny (≤2B) local models at `max_tokens=512` per
call — unbounded generation let the 0.5B model ramble ~10 min in
one run (run-now blocked 599 s in run 2).
File: `mainfiles/backend/agent_runtime/provider.py`.

### BB7-2: explicit calculator/tool asks lost their tools
`tiny_local_plain_chat` intent words had no calculate/calculator/
compute/tool, so "Use the calculator tool to compute 17*24" was
treated as plain chat and tools were stripped (3/3 live attempts,
no tool event). Fix: add calculation/tool/automation words to the
intent set; plain "hi" still skips the loop.
File: `mainfiles/backend/providers/ollama.py`.

### BB7-3: automation lease heartbeat always failed
`execute_automation` took `db.get_bind()` — the sync Engine on an
AsyncSession — and `AsyncSession(bind=sync)` raises "AsyncEngine
expected, got Engine", so every 45 s heartbeat failed and a long
run's lease was never renewed (seen live in server log). Fix: use
`db.bind` (the AsyncEngine), ignore non-async binds.
File: `mainfiles/backend/automations.py`.

No new features/settings/tools; counts 729/4/0. New test file
changes the test-file count by +1 (shape pins are the seam's to
re-base, as in prior rounds).

## Tests

- `tests/test_fix7_blackbox.py`: **3 passed** (adapter num_ctx ≥4096
  + max_tokens cap, tiny-plain-chat intent pins incl. plain-hi
  speed pin, lease heartbeat accepts async bind), isolated,
  scratch `/dev/shm/f7b`.
- Neighbours: `test_p40_local_model_live.py` + `test_fix6_blackbox.py`
  + new file: **12 passed** total, isolated exit 0.

## Remaining / not claimed

- Automation agent run on the 0.5B model completes but is slow:
  13 steps / 466 s under contention in run 3 (>10 min unbounded in
  run 2), and run-now is synchronous, so the HTTP request blocks
  for the whole run. Recorded for the jarvis/speed hunts: consider
  async run-now or a smaller agent prompt/tool set for tiny local
  models. Duration not claimed fixed.
- Settings fresh-430 thin measure (1/216) not reproduced; desktop
  settings small hit targets (79) recorded for screens.
- Code-graph GETs 175–208 s under contention recorded for speed.
- Local-model timings are load-polluted (parallel hunts); cold
  first reply on the owner's laptop is the real proof.
- Streaming/SSE/WebSocket GETs excluded from the auth sweep;
  query/path/malformed fuzz was covered in fix6 and not repeated.
- No zero-defect claim; owner retest pending.
