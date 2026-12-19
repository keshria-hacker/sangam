# FIX37-E — customer E2E demo-path verify+fix (worker E)

Phases stopped, no new features, no push/ZIP. Base `5d25be32`.
Branch `fix37-e`, worktree `~/workspace/sangam-fix37-e`
(worktree created from base; it did not exist at start).
Owner tests ~17:00 IST — demo path first: welcome → login →
chat (real qwen2.5:0.5b) → documents/automation/media/
telling/undo/settings/mobile, white-box sample.

Probe: `tests/e2e/probe_fix37_e2e.py` — real backend +
Chromium, fresh no-model account, plus a REAL mini-model leg
(qwen2.5:0.5b via ollama on 127.0.0.1:11499). Journeys
J01–J17, fresh angles vs FIX36: demo stats/money/text asks,
duplicate-account register, document edit + versions, chat
rename + archive/unarchive, workflow preview + disable,
media invalid-job honesty, telling list, undo note, settings
theme, backups list, white-box sample (30 GETs, different
paths), mobile demo asks. First run **14/17** (the defect
below: J02/J04/J14; real-model leg passed, 110s under
parallel load, follow-up answer was the 0.5b model's own
wrong city — completion/history/Thinking verified, answer
quality not claimed). Resume verification after worker
restart-drain (2026-12-19 ~15:41 IST): full probe re-run
**17/17 PASS**, cold start 9.3s, real-model leg 65s
(follow-up again the 0.5b model's own wrong city "Delhi";
noted/Thinking/history verified, quality not claimed).

## Defects fixed (1 group)

**Demo-day stats/money/text asks fell through to the model.**
"median/mode/range of …", "simple/compound interest
principal … rate … time …" (and "… on … at … percent for …
years"), "prime numbers between 1 and 20", "sort 5 2 9
ascending/descending", "simplify fraction 12/18" /
"simplify ratio 12:18", "count consonants in sangam",
"first/last letter of sangam", "remove spaces from hello
world", "one third / two thirds / three quarters of …",
"add/subtract N days to/from YYYY-MM-DD" (and "N days
after/before …"), and labelled "bmi weight 70 kg height
175 cm" were not instant commands, so a no-model demo user
got "Connect a model first" for plain deterministic tools
(Epic 15). Mode with no repeats answers plainly ("no
mode"); interest answers interest + total amount. Strict
whole-message grammar; look-alikes ("median income in
india essay", "mode of transport in india history",
"simple interest in my life story please write", "sort my
feelings about this essay", "simplify fraction of my day
please plan") still fall through. Frontend candidate
shapes in step.

Verified working, no fix needed: welcome → create account
in UI; duplicate register plain 403, correct login still
works; document edit persists (version 2), versions
readable; chat rename + archive/unarchive round-trip;
workflow preview 200, disable persists; media invalid job
plain 422, media/voice status 200, never fake media;
telling list + settings readable; instant note in undo
journal, undo removes it; settings theme saves/reads,
invalid plain 422; backups list readable, no password
leak; white-box sample 30 GETs zero 500s (all 200); mobile
390 median + simplify-fraction answered, overflow 0, no
errors; real mini model noted/Thinking expands/follow-up
completes/history after reload; no Traceback either leg.

Regression pins `tests/test_fix37_e2e.py` (6). Isolated
scratch `/dev/shm/fix37e`: fix37+fix36+fix35 e2e pins
**20 passed**.

Honest limits: route sweep is a sample (30 GETs), not every
route; instant-command answers are not persisted as chat
history (real-model chat history is); image/TTS/STT
engines, LAN-on QR pairing with a real phone and live
providers remain unexercised here; mini-model latency and
answer quality are the 0.5b model's under parallel load;
owner's laptop/phone retest at ~17:00 IST is the real
proof. No zero-defect claim.
