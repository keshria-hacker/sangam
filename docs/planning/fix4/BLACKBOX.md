# FIX4 BLACKBOX-MOBILE (fix-and-perfect round 4, phases stopped, no new features)

Base `7ac47928`, branch `fix4-bb`, worktree `~/workspace/sangam-fix4-bb`.
Probe: `tests/e2e/probe_fix4_blackbox.py` (real backend + Chromium,
isolated snapshot DB, mock provider, Ollama stubbed off).

## Coverage

- Fresh DB: all 36 destinations (6 destinations + 30 sections) opened at
  desktop 1280 and mobile 360/390/430 (144 opens).
- Filled DB: seeded 25 long-title chats, 8 each notebooks / artifacts /
  automations / workflows / projects (all 201; chats 200), then all 36
  destinations at 360 and 1280 (72 opens).
- Journeys at 390 mobile: chat send with mock model (reply streamed,
  Copy/Regenerate present), Documents list, spreadsheet starter
  (Monthly budget), Automations list + New automation tap, Settings.
  Notes covered via seeded notebooks + Knowledge destinations.
- Pairing page states on the backend origin (`/pair`): no secret
  (6-digit code form), bad secret and bad code both show the plain
  error "That code is not valid or has expired. Check the laptop for a
  fresh code." Pairing start with LAN off: 403 plain message
  "LAN mode is off. Turn it on in Settings → Devices first."
  `/api/devices/lan` and `/api/devices` 200.
- Per-open request count + settle time recorded; page errors, console
  errors, failed/5xx requests, horizontal overflow, raw
  undefined/NaN/TypeError text, thin/blank bodies checked every open.

## Results

- Horizontal overflow: **0 at every width, fresh and filled**
  (off-canvas sidebar drawer excluded; it sits at left:-280 by design).
- Page errors after fix: **0** across the filled 72-open sweep and all
  journeys. No raw undefined/NaN/500 text anywhere.
- Requests per destination open: median 4; heaviest first opens
  Knowledge desktop 32, Settings 23 (all widths). Repeat section opens
  mostly 0–5 (cached mounts). A few `ERR_ABORTED` on
  `/api/models`, `/api/approvals/strip`, `/api/plan-usage` when
  navigating away mid-fetch — benign cancellation, no user-visible error.
- Latency: destination opens settled inside the probe's ~1.0–1.5 s
  window at all widths. Mock chat reply measured 5.4–6 s end-to-end
  on this shared VM while other agents were running (backend log shows
  unrelated GETs at 1–4.8 s in the same window; the mock provider has
  no artificial delay) — recorded as environment load, not claimed as
  app latency; owner laptop retest remains the proof.
- Library first open sometimes still shows "Loading…" at ~1.2 s
  (skills fetch), resolving by the section open; no blank dead end.
- Playwright mouse-click actionability timed out on `#autoNew`
  (visible, stable rect, single match) while a real touchscreen tap
  at its centre worked — recorded as a harness/hit-target anomaly,
  not reproduced as a user defect.

## Defects

### BB-1 (fixed): live-events WebSocket dead in split-origin dev layout
FIX3's Origin check on `/api/runs/events/ws` required the Origin host
to equal the API host. The supported split-origin layout (frontend
:5500, API :8001 — see frontend `http.js`) is cross-host by design, so
every handshake closed 4403 (browser console 403, reconnect loop,
live run/approval updates silently falling back to polling).
Fix: origins already allowlisted for CORS (`ALLOWED_ORIGINS` +
`SANGAM_EXTRA_ORIGINS`, wildcards dropped) are trusted for the socket;
any other cross-origin still closes 4403.
Files: `mainfiles/backend/api_routes/runs_routes.py`,
regression `tests/test_fix4_blackbox.py` (allowlisted accepted,
evil origin still refused; same-origin/evil pins already in
`tests/test_fix3_reliability.py`).
Verified live: WS 403 console errors present in run 1, absent in
runs 2–7 after the fix.

### Probe artifacts (not app defects)
- Sandboxed-iframe `localStorage` page error on Design: the probe's
  own init script ran inside the preview iframe; wrapped in try/catch.
- `/pair` 404 on the static frontend server: real deployment serves
  it from the backend; probe now uses the backend origin.
- Seed 401s: single-session auth — each browser login invalidates the
  API token; probe re-logs in before seeding.

## Tests

- `tests/test_fix4_blackbox.py`: 1 passed (isolated, scratch
  `/dev/shm/f4bb`).
- Probe runs: fresh 144 opens (run 1), filled 72 opens flagged 0
  (runs 2–3), journeys 6/6 pass (run 7, incl. chat mock, sheet
  starter, automation create tap).

## Remaining / not claimed

- Local-model (Ollama) chat not exercised here — no local model in
  this environment; mock only. Owner laptop retest is the proof.
- QR pairing happy path (LAN on, approve on laptop, phone claims)
  not exercised — LAN off state and bad-code states verified;
  real-phone pairing already proven by the owner earlier.
- Chat latency numbers above are load-inflated; no speed claim.
- Desktop small-target counts (Settings/Calendar/Poster dense
  controls at 1280) are desktop-density, mobile counts were 0–1;
  left to the screens batch, not changed here.
