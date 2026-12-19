# FIX36-E — customer E2E demo-path verify+fix (worker E)

Phases stopped, no new features, no push/ZIP. Base `40f2b9fd`.
Branch `fix36-e`, worktree `~/workspace/sangam-fix36-e`
(worktree created from base; it did not exist at start).
Owner tests ~17:00 IST — demo path first: welcome → login →
chat (real qwen2.5:0.5b) → documents/automation/media/
voice/telling/undo/settings/mobile, white-box sample.

Probe: `tests/e2e/probe_fix36_e2e.py` — real backend +
Chromium, fresh no-model account, plus a REAL mini-model leg
(qwen2.5:0.5b via ollama on 127.0.0.1:11499). Journeys
J01–J17, fresh angles vs FIX35: demo school asks,
wrong-password login, document duplicate, chat export,
workflow run history + invalid workflow, voice TTS honesty,
telling settings, undo task, settings language, data
export, white-box sample (30 GETs, different paths), mobile
demo asks. First run 14/17 (the defect below: J02/J04/J14).
Second run 16/17 — J02 first sends raced under parallel load
(cold start 36.5s; backend J04 and mobile J14 passed);
probe wait hardened (longer wait, transcript-persistent
answer check). Final run **17/17** (cold 6.2s, real-model
leg 65s under parallel load).

## Defects fixed (1 group)

**Demo-day school/shop asks fell through to the model.**
"factors of 12", volume of cube/sphere/cylinder/cuboid,
surface area of cube/sphere, "hypotenuse of triangle sides
3 and 4" / "pythagoras hypotenuse 3 4", speed/distance/time
("speed if distance 100 km time 2 hours" etc.), "sum of
first 10 natural numbers", bare "sum 1 to 100" (only "sum
of …" worked), largest/smallest of a list, "count vowels
in education", "how many letters in sangam", "marks 450
out of 500 percentage" / "450 out of 500 in percent",
"price after 20 percent discount on 500", "next prime
after 10", "reverse the word hello" and "capitalise hello
world" were not instant commands, so a no-model demo user
got "Connect a model first" for plain deterministic tools
(Epic 15). Also "how many months in 2 years" reached the
unit converter, which refused years outright; exact
calendar pairs (months↔years, days↔weeks) now answer
plainly. Strict whole-message grammar; look-alikes
("factors affecting climate change essay", "volume of my
voice is low in calls", "speed of light in vacuum
physics", "sum of my life story please write", "vowels in
english grammar history") still fall through. Frontend
candidate shapes in step.

Verified working, no fix needed: welcome → create account
in UI; wrong password plain 401, correct login still works;
document duplicate copies content, original intact; chat
export readable; workflow run 202, run history readable,
invalid workflow plain 422; voice TTS no-engine plain 503,
media/voice status 200, never fake audio; telling settings
save/read (Asia/Kolkata), invalid quiet time plain 422;
instant task in undo journal, undo removes it; settings
language saves/reads, invalid plain 422; user data export
readable, no password leak; white-box sample 30 GETs zero
500s (200/404); mobile 390 factors + volume answered,
overflow 0, no errors; real mini model noted/Thinking
expands/"Jaipur" follow-up/history after reload; no
Traceback either leg.

Regression pins `tests/test_fix36_e2e.py` (7). Isolated
scratch `/dev/shm/fix36e`: fix36+fix35+fix34 e2e pins
**22 passed**.

Honest limits: route sweep is a sample (30 GETs), not every
route; instant-command answers are not persisted as chat
history (real-model chat history is); image/TTS/STT
engines, LAN-on QR pairing with a real phone and live
providers remain unexercised here; mini-model latency is
the 0.5b model's under parallel load (65–204s legs this
round); owner's laptop/phone retest at ~17:00 IST is the
real proof. No zero-defect claim.
