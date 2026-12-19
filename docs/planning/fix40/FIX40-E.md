# FIX40-E — customer E2E journeys (worker E)

Phases stopped, no new features, no push/ZIP. Base `cae11b98`.
Branch `fix40-e`, worktree `~/workspace/sangam-fix40-e`.
Journeys: welcome → account → login → draft → chat (real
mini model) → documents/office → automation → email →
agent/undo → telling → settings → mobile → restart/old data
(Epics 1–4, 6–8, 12, 14–17, 19).

Probe: `tests/e2e/probe_fix40_e2e.py` — real backend +
Chromium, fresh no-model account, plus a REAL mini-model leg
(qwen2.5:0.5b via ollama on 127.0.0.1:11499). Journeys
J01–J15. Pre-fix probe **12/15** — every failure was the
spoken-floor group below (J02 composer, J04 instant floor,
J11 mobile). Post-fix probe **15/15 PASS**, cold start
16.8s under parallel load, real-model leg 74s (follow-up
answered "Pune" correctly this run; completion/history/
Thinking verified, answer quality of a 0.5b model not
claimed in general).

## Defects fixed (1 group)

**Demo-day inverse/labelled asks fell through to the model.**
"discount percent mrp 2000 price 1500" / "how much discount
mrp … selling price …" / "discount price 1000 mrp 1500",
short-label "profit percent cost 800 selling 1000" /
"loss percent cost 1000 selling 800" (only the long
"cost price … selling price …" worked), "selling price
cost 800 profit 25 percent" / "cost price selling 1000
profit 25 percent" / "cost price selling 800 loss 20
percent", "percentage increase/decrease from X to Y"
(only "percent change" worked), "250 increased/decreased
by 10 percent", "attendance 45 out of 50 percentage" /
"45 present out of 50 attendance percent", "next/last
monday date" / "date of next friday" (next/last strictly
after/before today), "today plus 15 days" / "add 15 days
to today" / "date 15 days later", "days left in this
year", "even/odd numbers up to 20" (only "between"
worked), bare "factorial 5", "split bill 1200 among 4",
"electricity bill units 200 rate 7" (answer states before
fixed charges/taxes), "2 hours 30 minutes in minutes/
hours", "1 lakh / 5 crore in numbers", "character count
hello", "cgpa to percentage 8.5" / "percentage to cgpa
85" (x9.5 conversion stated in the answer) were not
instant commands, so a no-model demo user got "Connect a
model first" for plain deterministic tools. Strict
whole-message grammar; look-alikes ("discount in my shop
story please write", "profit in my life story please",
"attendance in my class plan please", "cgpa in my college
essay please write", "next monday meeting plan please
write", "electricity bill in my story please write")
still fall through. Frontend candidate shapes in step
(instant_commands.js +403 B gz for that file — seam to
account against the 455,000 first-load budget).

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
plain 422 and does not corrupt; mobile 390 attendance% +
discount% answered, overflow 0, no errors; restart with
old data — login, document, theme and workflow OFF all
survive; real mini model noted/Thinking expands/follow-up
completes/history after reload; no Traceback either leg.

Regression pins `tests/test_fix40_e2e.py` (7). Isolated
scratch `/dev/shm/s40e`: fix40+fix39+fix38 e2e pins
**19 passed**; fix37+fix36 e2e pins **13 passed**.

Honest limits: instant-command answers are not persisted as
chat history (real-model chat history is); CGPA conversion
uses the common x9.5 convention, stated in the answer, not
every board's formula; electricity answer is units x rate
only; image/TTS/STT engines, LAN-on QR pairing with a real
phone and live providers remain unexercised here;
mini-model latency is the 0.5b model's under parallel
load; owner's laptop/phone retest is the real proof. No
zero-defect claim.
