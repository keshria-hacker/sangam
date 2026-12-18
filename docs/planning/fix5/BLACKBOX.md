# FIX5 BLACKBOX (fix-and-perfect round 5, phases stopped, no new features)

Base `9dd53e38`, branch `fix5-bb`, worktree `~/workspace/sangam-fix5-bb`.
Counts 729/4/0 unchanged, no push, flagged items untouched.
White-box harness: isolated in-process app (scratch `/dev/shm/f5bb`,
Ollama stubbed off, mock provider). Black-box probe:
`tests/e2e/probe_fix5_blackbox.py` (real backend + Chromium, isolated
snapshot DB, mock provider, Ollama stubbed off).

## White box

- Unauthenticated sweep: all **2,716 API ops** (OpenAPI surface,
  `/api` + `/api/v1` aliases) — **0 5xx**, 0 sentinel leaks.
- Authenticated GET sweep: **1,016 ops** (streaming/SSE/WS and
  destructive GETs excluded) — only flagged response is the
  deliberate Ollama-unreachable **503** on
  `GET /api/v1/models/ollama/{model}/modelfile` with plain recovery
  wording. 89 GETs exceeded the harness's 15 s per-request cap under
  shared-VM load (clustered at sweep start: chats/code-graph/code-agent);
  none returned 5xx — recorded as load, not app defects, and not
  claimed as latency proof either way.
- Malformed fuzz: **5,742 requests over 1,566 mutating ops**
  (bad JSON, list body, wrong-typed fields, 400 KB strings, nulls) —
  **2 flagged, both the same defect** (BB5-1 below, `/api` + `/api/v1`
  alias). 38 requests exceeded the 15 s cap under load, no 5xx.
- Sentinel secrets: sentinel password (register, wrong-password and
  unknown-user logins, fuzz bodies) and sentinel provider key
  (fuzz bodies, stored via `PUT /api/settings/providers/openai/key`,
  read back via `GET /api/settings/providers`) — **absent from every
  response and from 111,259 captured log lines**. Stored key reads
  back masked only (`sk-SEN···cdef`).

## Black box

- Fresh DB: all 36 destinations (6 + 30 sections) at desktop 1280
  and mobile 360/390/430 (144 opens). Filled DB: seeded 25 long-title
  chats, 8 each notebooks/artifacts/automations/workflows/projects
  (all 201), then all 36 destinations at 360 and 1280 (72 opens).
  **216 opens total: 0 flagged** — no page errors, no horizontal
  overflow, no raw undefined/NaN/TypeError text, no thin/blank
  bodies, no 5xx. Requests per open: median 4, max 23. A few
  `ERR_ABORTED` on `/api/models`, `/api/approvals/strip` when
  navigating away mid-fetch — benign cancellation (same as round 4).
  Pre-login `GET /api/auth/me` 401 console noise on each fresh
  context — the expected session probe, no user-visible error.
- Journeys **9/9 PASS**: chat send with mock model on mobile 390
  (reply streamed, Copy/Regenerate present), Documents list,
  spreadsheet starter (Monthly budget), Automations list + New
  automation tap, Settings (mobile), artifacts panel beside chat on
  desktop (`openArtifactBesideChat` → beside=true, seeded artifact
  visible, overflow 0), Settings → Models desktop, artifacts list
  mobile.
- Pairing states on the backend origin (`/pair`): no secret shows
  the 6-digit code form; bad secret and bad code both show the plain
  error "That code is not valid or has expired. Check the laptop for
  a fresh code." Pairing start with LAN off: 403 plain message
  "LAN mode is off. Turn it on in Settings → Devices first."
  `/api/devices/lan` and `/api/devices` 200. Overflow 0 throughout.
- Probe snapshot note: the black-box snapshot was taken just before
  the BB5-1 backend-only fix landed in the worktree; no frontend
  files changed in this batch, and BB5-1 is regression-tested below.

## Defects

### BB5-1 (fixed): devqa free-form endpoints 500 on wrong-typed fields
Fuzz found `POST /api/devqa/spec/mvp-order` returning 500 when
`items` was a string: the free-form `AnyIn` payload reaches
`backend/qa/devqa.py` helpers unchecked, and wrong types raised
TypeError/AttributeError/KeyError past the routes. Unit-level junk
probe of the whole devqa family showed the same shape in
constitution check, crawl order/filter/chunk/link-graph, findings
dedup/CVSS guard, coverage, category reject, tool availability,
cassette-to-test, JS lint and suite report (e.g. `plan: 123`,
`findings: "nope"`, `discovered: "abc"`).
Fix: type guards in `devqa.py` raise `ValueError` with a plain
message ("items must be a list of objects", …); routes that did not
already map `ValueError` now return **422**. Valid payloads
unchanged (pinned). No new features/settings/tools; counts 729/4/0.
Files: `mainfiles/backend/qa/devqa.py`,
`mainfiles/backend/api_routes/devqa_routes.py`,
regression `tests/test_fix5_blackbox.py`.

## Tests

- `tests/test_fix5_blackbox.py`: **3 passed** (16 wrong-typed route
  payloads → 422, valid payloads unchanged, helper junk → ValueError),
  isolated, scratch `/dev/shm/f5bb`.
- Neighbours: `test_batch12_dev_qa_security.py` +
  `test_p3_30_record_replay_noise.py` + new file: **37 passed**.
- Ruff: no new findings in touched files (pre-existing findings in
  `devqa_routes.py` untouched; helper `ValueError` raises carry
  `noqa: TRY004` — ValueError is the 422 contract).
- New test file changes the test-file count by +1 (shape pins are
  the seam's to re-base, as in prior rounds).

## Remaining / not claimed

- Local-model (Ollama) chat not exercised — no local model in this
  environment; mock only. Owner laptop retest is the proof.
- QR pairing happy path (LAN on, approve on laptop, phone claims)
  not exercised — LAN-off and bad-code states verified; real-phone
  pairing already proven by the owner earlier.
- 89 auth GETs + 38 fuzz requests exceeded the 15 s harness cap
  under shared-VM load; no 5xx among completed requests, but those
  endpoints are not claimed fast from this run.
- Streaming/SSE/WebSocket GETs excluded from the auth sweep (they do
  not terminate); WS origin behaviour remains pinned by round-4 tests.
- No zero-defect claim; owner retest pending.
