# FIX34-E — customer E2E + white/black-box (worker E)

Phases stopped, no new features, no push/ZIP. Base `7519dd45`.
Branch `fix34-e`, worktree `~/workspace/sangam-fix34-e`.

Sources: `docs/planning/EPICS.md` (welcome → account → login →
chat → office/automation/media/agent/voice/undo/settings/
no-AI) + `docs/planning/fix33/FIX33-E.md`, deliberately not
repeated verbatim: auth edges, bogus-token isolation sweep,
document export formats, workflow RUN output, telling
ack/ack-again/garbage-ack, undo of an instant task + double
undo, settings persistence across fresh login + invalid
values, file upload/download/delete, email draft never
auto-sends, memory lifecycle, API-token revoke, chat archive
round-trip, parameterized white-box sweep, unicode/SQLi/XSS
storage, image/TTS/STT no-engine honesty, mobile spoken.

Probe: `tests/e2e/probe_fix34_e2e.py` — real backend +
Chromium, fresh no-model account, plus a REAL mini-model leg
(qwen2.5:0.5b via ollama on 127.0.0.1:11499, started from
`~/workspace/local-models`). Journeys N01–N22. Runs: first
run exposed the defect below plus probe-shape issues
(register/login rate buckets by design — 3/hour register,
5/min login — single-owner registration closed after the
first account so isolation is a bogus-token caller, file id
key, memory kind); second run 18/22 (remaining probe-shape
expectations); **22/22 final** (mini model answered "Mango"
correctly, Thinking expanded, history after reload).

## Defects fixed (1 group)

**Ordinary school/shop/date asks fell through to the model.**
"is 100 a leap year" (only 4-digit years matched), "sqrt of
144" (only "square root of" / bare "sqrt 144"), "sum of 1 to
100" / "sum of numbers from 1 to 10", "discount of 20
percent on 1000" / "20 percent discount on 1000" (only "20%
off 1000"), named dates in "days between 1 january 2026 and
31 january 2026" and "weekday of 25 december 2026" (only ISO
dates), "number in words 123" (only "123 in words"), "dark
mode on" / "light mode on" / "dark mode off", and "what is
pi" were not instant commands, so a no-model user got
silence for plain deterministic tools (Epic 15). Strict
whole-message grammar; look-alikes ("is a leap year lucky
for marriage", "sqrt of my problems in life essay", "sum of
my life story please write", "discount offers in india
today news", "what is pi day celebration history",
"discount of 150 percent on 1000") still fall through.
Frontend candidate shapes in step.

Verified working, no fix needed: duplicate/second-account
registration refused plainly 403 (single-owner by design),
wrong password 401, empty login 422, no token/password leak;
bogus-token caller cannot read/delete owner's
chat/note/doc/workflow/goal/event/file (401/404, no marker,
owner intact); document exports md/txt/html/docx/pdf with
marker in text formats; workflow manual run succeeds with
output + history; telling collect/list/what-needs-me, ack
then ack-again 200/200, garbage ack plain; instant task in
undo journal, undo removes it, double undo plain 409 "already
undone"; theme persists across fresh login, invalid theme
422 without corrupting settings; uploaded text file
download/preview/delete-then-404; email draft saved as
draft, send without confirmation plain 422 "Drafts are never
auto-sent"; memory add/list/delete, bogus caller sees
nothing; API token create/list (secret never repeated)/
revoke; chat archive hides/shows/restores; white-box sweep
sample of 40 parameterized GETs — no 500s; unicode/SQLi/XSS
titles stored as data, search safe, huge title plain;
image/TTS/STT no-engine plain 503 refusals, never fake
media; mobile 390 sum + leap answered, overflow 0, no
errors; real mini model noted/Thinking/"Mango"/history; no
Traceback either leg.

Regression pins `tests/test_fix34_e2e.py` (8). Isolated
scratch `/dev/shm/fix34e`: fix34+fix33…fix22 e2e pins
**91 passed**.

Honest limits: route sweep is a sample (40 parameterized
GETs of ~1,301 route definitions), not every route;
isolation leg is a bogus-token caller because registration
closes after the first account by design (no second account
exists to test against); agent run with a real model driving
tools, image/TTS/STT engines, LAN-on QR pairing with a real
phone and live providers remain unexercised here; mini-model
latency is the 0.5b model's under parallel load; owner's
laptop/phone retest is the real proof. No zero-defect claim.
