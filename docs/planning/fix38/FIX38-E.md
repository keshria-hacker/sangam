# FIX38-E — customer E2E demo-path verify+fix (worker E)

Phases stopped, no new features, no push/ZIP. Base `5ea7ef65`.
Branch `fix38-e`, worktree `~/workspace/sangam-fix38-e`
(worktree created from base; it did not exist at start).
Demo path first: welcome → login → chat (real
qwen2.5:0.5b) → documents/automation/media/telling/undo/
settings/mobile, white-box sample.

Probe: `tests/e2e/probe_fix38_e2e.py` — real backend +
Chromium, fresh no-model account, plus a REAL mini-model leg
(qwen2.5:0.5b via ollama on 127.0.0.1:11499). Journeys
J01–J17, fresh angles vs FIX37: demo money/maths asks,
wrong-password login, document duplicate, chat export,
workflow run + runs, media invalid-job honesty, telling
list, undo task, settings theme, profile, white-box sample
(30 GETs, different paths), mobile demo asks. Full probe
**17/17 PASS**, cold start 13.2s, real-model leg 133s under
parallel load (follow-up answer was the 0.5b model's own
wrong city "Kolkata" — completion/history/Thinking
verified, answer quality not claimed). First probe run
stopped at J06 on a probe-side bug (chat export is raw
markdown, probe expected JSON); probe fixed, re-run 17/17.

## Defects fixed (3 groups)

**Demo-day money/maths asks fell through to the model.**
"gst 18 percent on 1000" / "add 18 percent gst to 1000" /
"gst on 1000 at 18 percent", "monthly emi for loan 100000
at 10 percent for 5 years" / "emi loan … rate … time …
years", "profit/loss cost price … selling price …" (both
orders; equal prices answer plainly no profit/no loss),
"percentage change from … to …", "what percent is … of …"
/ "… is what percent of …", "even/odd numbers between …
and …", labelled "speed distance … km time … hours" /
"distance speed … kmph time …" / "time distance … speed
…", "hypotenuse base … height …", "diagonal of rectangle
length … width …", "standard deviation/variance of …"
(population), "5 choose 2" / "permutations of 5 taken 2",
"age of person born on YYYY-MM-DD", "weekday of
YYYY-MM-DD", "tomorrow/yesterday date" were not instant
commands, so a no-model demo user got "Connect a model
first" for plain deterministic tools (Epic 15). GST/EMI/
profit answers carry the total/payable too. Strict
whole-message grammar; look-alikes ("gst in india essay
please write", "profit in my life story please write",
"even numbers in my class please plan", "emi of my dreams
essay", "speed distance in my story please") still fall
through. Frontend candidate shapes in step.

**"word count of hello world sangam" counted "of"** (said
4 words). The "of" is grammar now; the colon form stays
verbatim ("word count: of mice and men" = 4).

**Plain date command crashed** ("date today" →
UnboundLocalError): the FIX37 date-shift handler's local
`from datetime import timedelta` shadowed the module name
for the whole runner. Imports aliased; date/tomorrow/
date-shift/age all verified after (pins re-run; probe had
already passed 17/17 before this alias-only change).

Verified working, no fix needed: welcome → create account
in UI; wrong-password login plain 401, correct login still
works; document duplicate new id, content kept; chat
export readable markdown, no password leak; workflow run
202 → succeeded, runs readable; media invalid job plain
422, media/voice status 200, never fake media; telling
list + settings readable; instant task in undo journal,
undo removes it; settings theme saves/reads, invalid plain
422; profile readable, no password leak; white-box sample
30 GETs zero 500s (all 200); mobile 390 GST + profit
answered, overflow 0, no errors; real mini model
noted/Thinking expands/follow-up completes/history after
reload; no Traceback either leg.

Regression pins `tests/test_fix38_e2e.py` (6). Isolated
scratch `/dev/shm/fix38e`: fix38+fix37+fix36 e2e pins
**19 passed**.

Honest limits: route sweep is a sample (30 GETs), not every
route; instant-command answers are not persisted as chat
history (real-model chat history is); image/TTS/STT
engines, LAN-on QR pairing with a real phone and live
providers remain unexercised here; mini-model latency and
answer quality are the 0.5b model's under parallel load;
owner's laptop/phone retest is the real proof. No
zero-defect claim.
