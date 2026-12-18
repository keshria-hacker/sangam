# FIX6-BB (fix-and-perfect round 6, phases stopped, no new features)

Base `1b8391d9`, branch `fix6-bb`, worktree `~/workspace/sangam-fix6-bb`.
Counts 729/4/0 unchanged, no push, flagged items untouched.
White-box harness: isolated in-process app (scratch `/dev/shm/f6bb`,
Ollama stubbed off, mock provider, bounded concurrency 6–8 under
shared-VM load). Black-box probe: `tests/e2e/probe_fix6_blackbox.py`
(real backend + Chromium, isolated snapshot DB, mock provider).
Local-model leg: real Ollama + `qwen2.5:0.5b` from
`~/workspace/local-models`, real Sangam server, scratch DB.

## White box

- Unauthenticated sweep: all **2,716 API ops** (OpenAPI surface,
  `/api` + `/api/v1` aliases, fresh cookie-less client) — **0 5xx**,
  0 sentinel leaks (18 public 2xx, rest 4xx).
- Authenticated GET sweep: **982 ops** (streaming/SSE/WS/download
  excluded) — only 5xx is the deliberate Ollama-unreachable **503**
  on `GET /api[/v1]/models/ollama/{model}/modelfile` with plain
  recovery wording. 23 requests exceeded the 15 s harness cap under
  shared-VM load (code-graph/insights/design-systems/security-runs
  cluster); none returned 5xx — recorded as load, not app defects,
  and not claimed as latency proof either way.
- Query fuzz: **1,638 requests** (every GET query param ×
  `-1`/`abc`/`999999999999`) — 15 flagged: 9 deliberate web-search
  **502**s (`/search`, `/websearch`, `/v1` aliases; DuckDuckGo
  unreachable from this VM, plain wording, circuit-breaker message
  on repeats) and **BB6-1** (6 = 3 values × 2 aliases). 16 timeouts
  (code-graph/websearch under load).
- Path fuzz: **1,212 requests** (every GET path param ×
  traversal/`-1`/300-char) — 5 flagged: **BB6-2** (4) and **BB6-3**
  (1). No traversal leak (`root:` never served).
- Malformed fuzz: **13,422 requests over all mutating ops**
  (schema-aware: whole-body list/string/null, every top field
  replaced by nested list and by object, 400 KB string) — **0 5xx**,
  0 sentinel leaks.
- Sentinel secrets: sentinel password + sentinel provider key
  (stored via `PUT /api/settings/providers/openai/key`, read back
  masked only `sk-SEN···cdef`) — absent from every sweep response;
  cross-user read-back shows no key and no masked hint.
- Owner scoping (second user DB-seeded — registration is
  single-account by design, second register 403 plain): chats,
  notebooks, artifacts, automations, workflows, projects created by
  alice; bob GET/PATCH/DELETE all **404** (PUT 422 where the route
  shape differs), bob lists contain none of alice's rows, alice's
  rows intact and unmodified after bob's attempts. No leaks.

## Black box

- Fresh DB: all 36 destinations at desktop 1280 and mobile
  360/390/430 (144 opens). Filled DB: seeded 25 long-title chats,
  8 each notebooks/artifacts/automations/workflows/projects, then
  all 36 destinations at 360 and 1280 (72 opens). **216 opens:
  0 flagged** — no page errors, no horizontal overflow (max 0), no
  raw undefined/NaN/TypeError text, no thin/blank bodies, no 5xx.
  Requests per open: median 4, max 23. A few `ERR_ABORTED` on
  `/api/models` when navigating away mid-fetch — benign
  cancellation (same as rounds 4–5). Pre-login `GET /api/auth/me`
  401 console noise — expected session probe.
- Journeys **9/9 PASS**: chat send with mock model on mobile 390
  (reply streamed, Copy/Regenerate present), Documents list,
  spreadsheet starter, Automations list + New automation tap,
  Settings (mobile), artifacts panel beside chat on desktop,
  Settings → Models desktop, artifacts list mobile.
- Pairing page states (`/pair`, mobile 390): code form present
  (bad-code submit reaches the API and 404s generically), overflow
  0. Pairing start with LAN off: 403 plain "LAN mode is off. Turn
  it on in Settings → Devices first." `/api/devices/lan` and
  `/api/devices` 200.

## QR pairing happy path (API, LAN simulated)

This VM has only virtual adapters, so pairing start with LAN on
honestly returns **409** plain ("Only virtual network adapters were
found…"). With the LAN address simulated in-harness
(`192.168.1.50`), the full lifecycle passed: start 200 (code +
`pair_url` with fragment secret, never loopback) → phone request
200 `requested` → claim before approval **202 waiting** → bob
approve **404** → alice approve 200 → claim 200 exactly once
(device token as HttpOnly cookie, not in JSON) → device
`GET /api/auth/me` 200 → second claim **404** → devices list shows
the phone → bob revoke **404** → alice revoke 200 → device me
**401 `device_revoked`**.

## Real mini local model A-to-Z

Ollama (bundled binary, `qwen2.5:0.5b`, 491 MB) + real Sangam
server, scratch DB, no cloud keys. **All legs PASS**: tags lists
the model; register 201; `/api/models` lists the local model;
cold plain "hi" streamed 200 (TTFT 9.7 s, total 14.0 s — model
load + heavy shared-VM load from parallel fix6 hunts, not claimed
as laptop latency); warm reply TTFT 4.1 s; multi-turn with history
answered and persisted (chat listed, detail 200 with user +
assistant messages, model recorded); early stream close leaves
server healthy (`/api/health` 200); unknown model gives a plain
in-stream `failed_turn`/`error` event, no 500; model resident in
`/api/ps` afterwards (keep-alive). Answer quality is the 0.5B
model's (it ignored "reply with exactly…" and the name recall) —
not an app defect, recorded honestly.

## Defects (all fixed, `5204c869`)

### BB6-1: worktree list 500 on non-repo folder
`GET /api/teams/worktrees?repo=abc` (any non-repo) returned 500:
`worktree_list` lacked the `WorktreeError`→422 mapping its sibling
create/remove/run routes have. Fix: map to plain 422 "That folder
is not a git repository Sangam can list worktrees for."
File: `mainfiles/backend/api_routes/deep_routes.py`.

### BB6-2: hive mailbox 500 on over-long/traversal agent id
`GET /api/teams/hive/agents/{300-char}/inbox|outbox` returned 500
(ENAMETOOLONG): the unchecked id reached the filesystem whole, and
a slash/dotdot id could point the mailbox outside `agents_dir`.
Fix: `Hive._agent_dir` enforces the same plain-name rule as
`create_agent` (non-empty, ≤200 chars, no slash/backslash/dotdot/
NUL) raising `ValueError`; inbox/outbox map it to 404, send-message
to 422; `create_agent` gains the ≤200 cap. Plain unknown agent
still reads as an empty mailbox (200).
Files: `mainfiles/backend/hive.py`,
`mainfiles/backend/api_routes/deep_routes.py`.

### BB6-3: SPA fallback bare 500 on over-long path
`GET /{300-char}` returned plain-text 500: `Path.is_file()` raises
ENAMETOOLONG instead of answering False. Fix:
`frontend_static.static_file_response` treats an `OSError` probe as
"not a file" — extensionless over-long names get the SPA index,
over-long asset names an honest 404.
File: `mainfiles/backend/frontend_static.py`.

No new features/settings/tools; counts 729/4/0. New test file
changes the test-file count by +1 (shape pins are the seam's to
re-base, as in prior rounds).

## Tests

- `tests/test_fix6_blackbox.py`: **5 passed** (BB6-1 422 ×4 repos,
  BB6-2 404/422 + empty-mailbox pin, hive traversal/over-long
  unit pins, BB6-3 SPA + static pins), isolated, scratch
  `/dev/shm/f6bb`.
- Neighbours: `test_fix5_blackbox.py` + `test_deep_teams.py` + new
  file: **34 passed** total, isolated exit 0.
- Ruff: clean on new test/probe files; touched backend files carry
  only pre-existing findings.

## Remaining / not claimed

- 23 auth-GET + 16 query-fuzz requests exceeded the 15 s harness
  cap under shared-VM load; no 5xx among completed requests, but
  those endpoints are not claimed fast from this run.
- Local-model timings here are load-polluted (parallel hunts);
  cold first reply on the owner's laptop is the real proof. No
  speed claim from this run.
- QR happy path used a simulated LAN address (VM has virtual
  adapters only; the honest 409 was verified first). Real-phone
  pairing was already proven by the owner earlier.
- Web-search 502s are the deliberate provider-unreachable mapping;
  live search not exercised (no network/key here).
- Streaming/SSE/WebSocket GETs excluded from the auth sweep.
- No zero-defect claim; owner retest pending.
