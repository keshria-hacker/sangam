# FIX39-E — customer E2E journeys (worker E)

Phases stopped, no new features, no push/ZIP. Base `d07d94d6`.
Branch `fix39-e`, worktree `~/workspace/sangam-fix39-e`.
Owner tests in ~1hr: welcome → account → login → draft →
chat (real mini model) → documents/office → automation →
email → agent/undo → telling → settings → mobile →
restart/old data.

Probe: `tests/e2e/probe_fix39_e2e.py` — real backend +
Chromium, fresh no-model account, plus a REAL mini-model leg
(qwen2.5:0.5b via ollama on 127.0.0.1:11499, started from
`~/workspace/local-models/ollama`). Journeys J01–J15.
Pre-fix probe **12/15** — every failure was the spoken-floor
group below (J02 composer, J04 instant floor, J11 mobile).
Post-fix probe **15/15 PASS**, cold start 10.5s, real-model
leg 72s under parallel load (follow-up answer was the 0.5b
model's own wrong city "Delhi" — completion/history/Thinking
verified, answer quality not claimed).

## Defects fixed (1 group)

**Demo-day spoken asks fell through to the model.**
"percentage of marks 450 out of 500" / "450 out of 500 is
what percent" / "what percentage is 450 out of 500",
"date after 10 days" / "10 days from today" / "date 5 days
ago" / "2 weeks from today" (relative-date wording
generalised; tomorrow/yesterday unchanged), "ratio of 10
and 20" / "simplify ratio 10 to 20", "monthly salary from
annual 720000" / "annual salary from monthly 50000" /
"salary … per year monthly" / "… per month yearly",
"fuel/petrol/diesel cost (for) (distance) … km mileage …
price …" (litres + cost), "time difference between 10:00
and 12:30" (overnight wraps, labelled next day),
"1000 divided among 4", unit-less BMI "bmi weight 70
height 1.75" (metres; height >3 read as cm), "fibonacci 10
terms" were not instant commands, so a no-model demo user
got "Connect a model first" for plain deterministic tools.
Strict whole-message grammar; look-alikes ("marks in my
life essay please write", "ratio of love and life story
please", "salary of my dreams essay write", "fuel cost in
my story please write", "date after my exam plan please")
still fall through. Frontend candidate shapes in step.

Verified working, no fix needed: welcome → create account
in UI; typed draft survives reload; wrong-password login
plain 401, correct login works; document office exports
docx (PK, 36,630 B) / pdf (%PDF) / md real bytes, bogus
format plain 422; automation draft-first OFF — AI-assist
with no model honest 409 and saves nothing (workflow count
0→0, never auto-activates), explicit OFF stays OFF; email
draft saved as draft, send without confirmation plain 422
("Drafts are never auto-sent"); agent create → delete →
undo journal restores the agent; telling list/settings/
what-needs-me readable; settings theme persists, invalid
plain 422 and does not corrupt; mobile 390 marks% + ratio
answered, overflow 0, no errors; restart with old data —
login, document, theme and workflow OFF all survive; real
mini model noted/Thinking expands/follow-up completes/
history after reload; no Traceback either leg.

Regression pins `tests/test_fix39_e2e.py` (6). Isolated
scratch `/dev/shm/fix39e`: fix39 pins **6 passed**;
fix39+fix38+fix37 e2e pins **18 passed**.

Honest limits: instant-command answers are not persisted as
chat history (real-model chat history is); image/TTS/STT
engines, LAN-on QR pairing with a real phone and live
providers remain unexercised here; mini-model latency and
answer quality are the 0.5b model's under parallel load;
owner's laptop/phone retest is the real proof. No
zero-defect claim.
