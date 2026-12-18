# FIX3-WB — white-box + black-box sweep (fix-and-perfect round 3)

Base `6317492b`, branch `fix3-wb`. Phases stopped, no new features,
counts 729/4/0 unchanged. Isolated snapshot servers only
(`/dev/shm/f3w`), no live data, no push, no merge.

## White box (real uvicorn server, OpenAPI-enumerated)

- API surface: 2,374 paths / 2,701 ops (`/api` + `/api/v1` mirrors).
- Unauthenticated sweep, all 2,701 ops: 2,661×401, 14×200 (public by
  design: health, auth/status, chats/shared, opensearch, public
  embed/page), 14×422 (public validation: auth, embed/page,
  artifacts/download), 12×404 (shared-token/webhook/pairing),
  **0 5xx, 0 timeouts**.
- Authenticated GET sweep, 1,019 ops: 581×200, 354×404 (dummy ids),
  76×422 (dummy types), 2×403, 2×400, 2×409, 2×503 — the 503s are
  the deliberate plain "Ollama is not reachable…" answer for
  `/models/ollama/{model}/modelfile` (+v1 mirror), not a crash.
  0 other 5xx, 0 timeouts.
- Malformed fuzz: 260 write ops (every 6th; session-killer auth
  routes excluded and listed) × 5 payloads (bad JSON, list, string,
  null, wrong-typed fields incl. sentinel password/api_key) =
  1,300 requests: 1,030×422, 177×404, 90×200, 11×400, 1×201,
  **0 5xx, 0 401**; session still valid after (GET /chats 200).
  First fuzz attempt hit `POST /auth/logout` and revoked its own
  session (1,025×401) — sweep artifact, excluded on re-run.
- Sentinel secrets: fake provider key in env + saved via
  `PUT /settings/providers/openai/key` (200) and
  `POST …/keys` (201), sentinel account password, wrong-password
  login, fuzz payloads — sentinel absent from every response body
  checked, backend stdout log (10,100 lines) and `logs/app.log`.
  Provider/settings/model reads do not echo the saved key.
- Slow: none >2 s on the clean run. `/insights/memory-effectiveness`
  first-hit 2.82 s (cold lazy import), repeats 17–62 ms.

## Black box (real server, mock provider, Chromium)

- 4 walks: fresh/filled × desktop 1440×900 / mobile 390×844.
  Filled = 6 chats with messages + memory note seeded via API.
  Welcome first every walk (register mode fresh, sign-in after),
  login, all 30 registered features opened, back to Chat, draft
  typed and kept: **120 opens, 0 page errors, 0 horizontal
  overflow, 0 empty bodies, 0 HTTP 5xx, 0 external requests**.
- One console error per walk: the deliberate paired-phone
  `/auth/me` cookie probe answering 401 pre-login (browser-logged;
  removing it would break phone pairing — left, noted).
- Design laws measured: tab strip transparent
  (`rgba(0,0,0,0)`), 43px desktop / 51px mobile; paper ground
  `rgb(243,237,224)` with transparent app/tab bodies over it
  (background-everywhere layer is `body::before` when a background
  is chosen); composer — see defect below.

## Defect found and fixed (chat/ui area — noted for coordinator)

Composer controls wrapped to three rows: `.composer-meta` was
`flex-basis:100%` and the Format toggle (appended after it) wrapped
alone onto row 3 — composer **152px desktop** (over the P51
<150px compact pin), **222px mobile** with Send wrapped alone and
Format an empty 14px pill (Q2 hides pill icons on phones, a later
rule also hid its label). Fix (`a00ac30b`, CSS only): meta line
`flex:1 1 auto` shares its row with Format (`flex:none`); mobile
model selector shrinks so Send stays on row 1; Format keeps its
label on phones. Measured after: **88px desktop, 146px mobile**,
Format 55×44 with label, Send on the first row. Pins:
`tests/test_fix3_wb_composer.py` (3 tests).

## Tests

- Isolated: `test_fix3_wb_composer.py` + `test_p51_ui44_chat.py`
  **15 passed**.
- Tabs/smoke suites not re-run in this batch (coordinator seam);
  black-box walk above is this batch's browser evidence.

## Remaining, honestly

- Live legs unexercised: real providers/keys, mailbox, engines,
  real phone/laptop. Owner retest pending; nothing claimed fixed
  on his laptop.
- `/auth/me` pre-login 401 console noise: by design (pairing).
- First-hit lazy-import latency on cold endpoints (2.82 s worst
  seen) — perf batch territory, noted not fixed here.
