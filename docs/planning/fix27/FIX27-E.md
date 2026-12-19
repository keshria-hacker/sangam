# FIX27-E — customer E2E round 27 (worker E)

Phases stopped, no new features, no push/ZIP. Base `e18e511b`.
Branch `fix27-e`, worktree `~/workspace/sangam-fix27-e`.

Sources: `docs/planning/EPICS.md` (19 epics / 90 stories / 761
points) + requirements; 729 Implemented / 4 Partial / 0 Not
(SG-0095, SG-0184, SG-0189, SG-0676 stay Partial honestly).
Fresh angles vs rounds 23–26: chat fork/branch + tree + own-chat
search, knowledge memory+file ingest/search + grounded abstention,
poster SVG/PNG + diagram SVG export bytes, code sandbox run +
`os` import refusal, automation created-disabled → enable/disable
→ delete+undo + spoken draft never auto-activates, media/voice
no-engine honesty, everyday no-AI GST/loan-EMI/dates/password/
habit, settings theme/language persist across relogin, spoken
consistency forms, telling readable, mobile 390 instant answer,
REAL mini model colour recall + Thinking + reload.

Probe: `tests/e2e/probe_fix27_e2e.py` — real backend + Chromium,
fresh no-model account, plus a REAL mini-model leg (qwen2.5:0.5b
via ollama on 127.0.0.1:11499). Journeys J01–J15. Runs: 5/15 →
**15/15** (final run; real leg 72s). First-run failures were
mostly probe-side route shapes (`/api/search` is web search, not
own-chat search; fork is `POST /chats/{id}/branches`; knowledge
ingest is memory+files; poster/diagram are export endpoints;
code run is `/api/chat/code-run`; automation trigger/action are
strings; money actions are `gst_add`/`loan`; a relogin rotates
the session so the old token then 401s — probe now re-logins).
One genuine product defect: J10 below. J15 real-leg log showed a
Traceback on the first run only; not reproduced on the final run
(log tail is now captured in the check detail if it recurs) —
recorded honestly, not claimed fixed.

## Defects fixed (1 group, 10 spoken forms)

**Everyday spoken sums fell through to the model.** "sqrt 81" /
"square root 144" (only "square root of …" worked), bare
"12 x 8" (only the what-is form worked), fraction sums
"1/2 + 1/3" (= 5/6 exact), "remainder of 17 divided by 5" /
"17 mod 5", GST "18% gst on 1000" / "gst on 1000 at 18 percent"
(the everyday money tool already does `gst_add`), simple and
compound interest "… on 10000 at 8 percent for 3 years" (money
tool already does interest), "how many minutes in 3 hours" (the
unit converter exists; only "3 hours in minutes" worked; known
units only on both sides), "days between 2026-01-01 and
2026-02-01" (dates tool already does this; invalid dates refused
plainly), and "flip a coin" / "roll a dice" (OS `secrets`
random, never stored) were not instant commands — a no-model
user got nothing. Strict whole-message grammar; look-alikes
("sqrt of the problem", "1/0 + 1/3", "remainder of the cake",
"gst on everything", "how many frogs in 3 ponds", "days between
friends", "flip a coin for the team") still fall through.
Frontend candidate shapes in step (`instant_commands.js`).

Verified working, no fix needed: welcome→create→composer; chat
branch 201 with parent/fork-point links, tree 200, own-chat
search finds marker; memory+file knowledge searchable, grounded
answer abstains honestly on weak passage; poster SVG (marker
text in bytes) + PNG magic, diagram mermaid import → SVG; code
sandbox prints marker, `import os` plain 422, no env leak;
automation created disabled, enable/disable PUT, delete+undo,
spoken "automate …" not handled (never auto-activates); image
generate honest 503 plain message, media/voice status 200, TTS
503 clean; everyday GST total 1180, loan EMI, dates 31 days,
password, habit; settings dark/hi persist across relogin;
telling 200; mobile 390 instant "6 * 7 = 42", no overflow/errors;
real mini model recalls "teal" across turns, Thinking
present/expands, history survives reload; no Traceback in either
leg log on the final run.

Regression pins `tests/test_fix27_e2e.py` (8). Isolated scratch
`/dev/shm/sangam-fix27e`: fix27+fix26+fix25 e2e pins 22 passed.

Honest limits: grounded-answer abstained rather than citing in
this run (weak passage grade — honest, not a fabrication);
image/TTS engines absent here so only no-engine honesty is
proved; mini-model latency is the 0.5b model's under parallel
load (72–152s legs), not claimed fast; first-run real-leg
Traceback not reproduced and not root-caused; owner's
laptop/phone retest is the real proof. No zero-defect claim.
