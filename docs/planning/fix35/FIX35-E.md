# FIX35-E — customer E2E demo-path verify+fix (worker E)

Phases stopped, no new features, no push/ZIP. Base `8c328da2`.
Branch `fix35-e`, worktree `~/workspace/sangam-fix35-e`.
Owner tests ~17:00 IST — demo path first: welcome → login →
chat (real qwen2.5:0.5b) → documents/automation/media/
voice/telling/undo/settings/mobile, white-box sample.

Probe: `tests/e2e/probe_fix35_e2e.py` — real backend +
Chromium, fresh no-model account, plus a REAL mini-model leg
(qwen2.5:0.5b via ollama on 127.0.0.1:11499). Journeys
J01–J17, fresh angles vs FIX34: demo school asks, reload
session, chat rename/search, document edit/versions,
workflow run+disable, media/voice status, telling, undo
note, settings, logout/login cycle, white-box sample (30
GETs, different paths), mobile demo asks. First run 11/17:
the defect below (J02/J04/J14, J03 knock-on) plus two
probe-shape expectations (workflow PUT needs the full
payload; settings PUT needs the `{"settings": …}` wrapper).
Second run 16/17 (J03 expectation corrected: instant answers
are not persisted chat history — reload keeps the session
and the composer answers again; real-model history after
reload is J16). Final run **17/17**.

## Defects fixed (1 group)

**Demo-day school/shop asks fell through to the model.**
"area of circle radius 7", rectangle/square/triangle area,
perimeter, circumference, "percentage 45 out of 50",
"is 17 even or odd" / "is 18 even", "is madam a
palindrome", "word count hello world …" prefix, BMI
height-first ("bmi height 170 cm weight 70 kg"),
"remainder when 17 divided by 5", "multiples of 3 up to
30", "first 10 fibonacci numbers", "3 dozen is how many",
profit/loss with cost/selling price, "interest 5 percent
of 1000", and "sin 30 degrees" were not instant commands,
so a no-model demo user got "Connect a model first" for
plain deterministic tools (Epic 15). Strict whole-message
grammar; look-alikes ("area of my life story please write
essay", "percentage of students in india news", "palindrome
words in english literature", "fibonacci in nature essay
please", "sin and cos in trigonometry history") still fall
through. Frontend candidate shapes in step.

Verified working, no fix needed: welcome → create account
in UI; reload keeps signed-in session, composer answers
again; chat rename + search; document edit saves, versions
list (v2/v1); workflow manual run 202 then disable via full
PUT (`enabled: false` readable); image/media/voice status
200, image generate no-engine plain 503, never fake media;
telling collect/list/what-needs-me; instant note in undo
journal, undo removes it; settings theme saves/reads,
invalid theme plain 422; logout 204 → profile 401 → login
again → profile 200; white-box sample 30 GETs zero 500s;
mobile 390 area + even-odd answered, overflow 0, no errors;
real mini model noted/Thinking expands/"Blue" follow-up/
history after reload; no Traceback either leg.

Regression pins `tests/test_fix35_e2e.py` (7). Isolated
scratch `/dev/shm/fix35e`: fix35+fix34+fix33 e2e pins
**23 passed**.

Honest limits: route sweep is a sample (30 GETs), not every
route; instant-command answers are not persisted as chat
history (session survives reload, real-model chat history
does); image/TTS/STT engines, LAN-on QR pairing with a real
phone and live providers remain unexercised here; mini-model
latency is the 0.5b model's under parallel load; owner's
laptop/phone retest at ~17:00 IST is the real proof. No
zero-defect claim.
