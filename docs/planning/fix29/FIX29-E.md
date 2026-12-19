# FIX29-E — customer E2E (worker E)

Phases stopped, no new features, no push/ZIP. Base `9b8b5629`.
Branch `fix29-e`, worktree `~/workspace/sangam-fix29-e`.

Sources: `docs/planning/EPICS.md` (19 epics / 90 stories / 761
points) + requirements; 729 Implemented / 4 Partial / 0 Not
(SG-0095, SG-0184, SG-0189, SG-0676 stay Partial honestly).
Fresh angles vs rounds 23–28: composer draft survives reload,
wrong-password then right login, office document docx export +
sheet csv export, workflow manual run completes, agent
create+edit+delete+undo restores the agent, instant
reminder/note/task then list-mine/telling read back, settings
(theme) + chat + document survive a full backend restart and
relogin (old data), spoken weekday/EMI/number-words/
rupees-split/random/round/absolute/reciprocal/seconds-in-a-day
+ look-alikes fall through, mobile 390 spoken EMI, REAL mini
model fruit recall + Thinking + reload.

Probe: `tests/e2e/probe_fix29_e2e.py` — real backend +
Chromium, fresh no-model account, plus a REAL mini-model leg
(qwen2.5:0.5b via ollama on 127.0.0.1:11499). Journeys
J01–J14. Runs: 10/14 → 12/12 no-model then real leg crashed
starting (shared /dev/shm 92–96% full from parallel workers —
environment, not product; probe snapshot moved back to /tmp)
→ **14/14 final**. First-run failures: J09/J11 product defect
(below); J08 probe overreach (unknown settings keys are
dropped by design with `dropped_keys` — the check now pins the
real `theme: dark` setting surviving restart); J02 draft was
stored correctly in localStorage but restore took >3.5s under
parallel load — with polling it returns (not claimed fast).

## Defect fixed (1 group)

**Everyday spoken asks fell through to the model.**
"what day is 2026-12-25", "emi for 100000 at 10 percent for
5 years" (the everyday money tool does EMI, spoken did not),
"123456 in words" (cheque/form writing — answered in the
Indian system: one lakh twenty-three thousand…), "1000
rupees split among 4 people" (only split-first worked),
"random number between 1 and 10", "round 3.567 to 2 decimal
places", "absolute value of -7", "reciprocal of 4", and "how
many seconds in a day" (unit convert needed a leading
number) were not instant commands — a no-model user got
nothing. Strict whole-message grammar; look-alikes ("emi of
my life", "words in this song", "random thoughts about
work", "what day is the meeting", "round table discussion",
"reciprocal of 0") still fall through. Invalid dates answer
plainly ("That date does not exist…"). Frontend candidate
shapes in step (`instant_commands.js`); first-load pin still
passes (fix28 eager test green).

Verified working, no fix needed: welcome→create→composer,
draft stored + restored after reload; wrong password plain
401, right logs in; document docx export real PK bytes
(36,632 B), sheet csv export carries rows; workflow manual
run completes and is listed; agent created+edited, delete →
404, undo restores it; instant reminder/note/task handled,
list-mine reads the task back, telling collect/what-needs-me
200; theme setting + chat + document survive full backend
restart + relogin; mobile 390 EMI ₹2,124.70 instant, overflow
0, no errors; real mini model recalls "Mango" across turns,
Thinking present/expands, history survives reload (84s leg
under parallel load — not claimed fast).

Regression pins `tests/test_fix29_e2e.py` (6). Isolated
scratch `/dev/shm/s29e`: fix29+fix28+fix27 e2e pins pass
together (22 passed).

Honest limits: draft restore latency under load noted above;
mini-model latency is the 0.5b model's under parallel load,
not claimed fast; agent run with a real model, image/TTS
engines and live providers remain unexercised here; owner's
laptop/phone retest is the real proof. No zero-defect claim.
