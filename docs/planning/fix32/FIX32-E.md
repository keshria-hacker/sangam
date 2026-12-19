# FIX32-E — customer E2E, spoken floor + account/office depth (worker E)

Phases stopped, no new features, no push/ZIP. Base `5058bc63`.
Branch `fix32-e`, worktree `~/workspace/sangam-fix32-e`.

Sources: `docs/planning/EPICS.md` + `docs/planning/fix31/
FIX31-E.md`, deliberately not repeated verbatim: word-number
spoken forms, greeting/theme/bare-sum floor, single-owner
isolation, change-password lifecycle, QR pairing LAN-off
states, no-AI office exports, chat branch, life-data exports,
telling with a due reminder, mobile greeting+theme.

Probe: `tests/e2e/probe_fix32_e2e.py` — real backend +
Chromium, fresh no-model account, plus a REAL mini-model leg
(qwen2.5:0.5b via ollama on 127.0.0.1:11499). Journeys
L01–L18. Runs: 13/18 first (L02 probe timing + bare-sum gap
below; L05/L06/L09/L13 probe payload/contract shapes —
single-owner registration closed by design, change-password
is `/api/auth/change-password`, owner manual Run of a disabled
workflow is explicit while webhook/schedule refuse disabled,
tasks carry no due date so telling was re-aimed at a due
reminder; L08 export size threshold) → 17/18 (L02 fixed-wait
timing under parallel load; answers were in the transcript)
→ **18/18 final** (L17 mini model answered "Mango" correctly,
Thinking expanded, history after reload).

## Defects fixed (2 groups)

**1. CRASH: every spoken word number raised TypeError since
FIX29.** The number-in-words tuples `_ONES`/`_TENS` shadowed
the word-number dicts of the same names, so "what is five
plus three", "set a timer for five minutes", "remind me in
five minutes / at five pm to call" all crashed the parser —
the instant endpoint 500'd and chat fell through to the
model (silence for a no-model user). Renamed the tuples
`_ONES_WORDS`/`_TENS_WORDS`; both tables live, number-in-
words ("1250 in words") still works. This is the class the
owner's voice use hits first: transcription spells numbers
out.

**2. Everyday spoken floor fell through to the model.**
"hi"/"hello"/"namaste"/"good morning", "who are you",
"how are you", "thank you"/"dhanyavaad", "bye", "dark mode"/
"light mode" (real theme setting change + undo), a bare sum
typed alone ("2+2", "17 * 6", "(2+3)*4"; ISO dates excluded),
"my schedule"/"events today"/"my events", "my documents"/
"my workflows"/"my chats", "pending tasks"/"overdue tasks"/
"today's tasks" (two-way telling), bare "reminder: call
home" / "reminder call home at 5 pm" / "reminder at 6 pm
feed cat", "could you show my tasks", "show me the time",
"tell me todays date", "how many weeks/months in a year"
(plain calendar answers, no fake precision), and "remember
my colour is blue" were not instant commands. Strict
whole-message grammar; look-alikes ("hello world program",
"dark mode is better for eyes", "reminder app is broken",
"my schedule is full", "2026-12-19") still fall through.
Frontend candidate shapes in step (eager module; undo label
now names the theme setting instead of always saying spoken
replies).

Verified working, no fix needed: welcome→create→composer
with hi/spoken-sum/bare-sum answered no-model; registration
closed after first account (single-owner, 403 plain), bogus
caller 401 on owner doc/chat/notes/search; change password
(wrong current 401, old dead, new signs in, restored); QR
pairing with LAN off plain 403 naming the setting, pairing
list + LAN state readable, bogus pairing 404, no secret
leak; no-AI office exports doc docx(PK)/pdf(%PDF)/md/html
and sheet xlsx/csv real files; workflow manual runs complete
honestly; image status + voice egress readable, no-engine
generate plain 503 (never fake media); chat branch from
edited prompt, original untouched; calendar .ics + quick-
notes + life exports carry own marker, no password leak;
pending ask reports a due reminder; mobile 390 hello + dark
mode answered, overflow 0, no errors; real mini model noted/
Thinking/follow-up "Mango"/history; no Traceback either leg.

Regression pins `tests/test_fix32_e2e.py` (8). Isolated
scratch `/dev/shm/sangam-fix32e`: fix32+fix31+fix30+fix29
pins **27 passed**.

Honest limits: agent run with a real model driving tools,
image/TTS/STT engines, LAN-on QR pairing with a real phone
and live providers remain unexercised here; manual Run of a
disabled workflow is owner-explicit by design (webhook/
schedule refuse disabled — read in code, not journey-proved);
mini-model latency is the 0.5b model's under parallel load;
owner's laptop/phone retest is the real proof. No
zero-defect claim.
