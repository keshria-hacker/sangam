# FIX30-E — customer E2E, Jarvis/agent/voice (worker E)

Phases stopped, no new features, no push/ZIP. Base `cdb3ad0f`.
Branch `fix30-e`, worktree `~/workspace/sangam-fix30-e`.

Sources: `docs/planning/EPICS.md` Epic 6 (Jarvis agent — tell
Sangam, it does it: plain-words asks visibly done, approval gate
on delete/publish/spend, undo journal, custom agents, any model)
+ Epic 7 (voice two-way, Sangam tells me: spoken replies,
briefing/what-needs-me, transcript summary; SG-0676 real-time
voice stays Partial, wake word not shipped/faked). 729/4/0.

Probe: `tests/e2e/probe_fix30_e2e.py` — real backend + Chromium,
fresh no-model account, plus a REAL mini-model leg (qwen2.5:0.5b
via ollama on 127.0.0.1:11499, started locally for this run).
Journeys J01–J17. Runs: 10/16 first (J03/J04/J14 product defect
below; J06/J07/J12 probe shape errors — single-owner registration
is closed after the first account, telling keys are
quiet_start/quiet_end, ai-assist takes mode+description; J16
ollama was down, started it) → **17/17 final**.

## Defect fixed (1 group)

**The shortest Jarvis spoken forms fell through to the model.**
"brief me", "brief me please", "today's briefing", "today
briefing", "daily briefing", "daily brief", "anything for me"
(the two-way telling floor), bare "my tasks" / "my reminders" /
"my notes" (only "show my tasks" worked), and the voice-replies
toggle in the words a customer uses — "turn on/off voice
replies", "voice replies on/off", "enable/disable voice
replies", "enable/disable spoken replies", "speak your replies"
(only "spoken replies" forms worked) — were not instant
commands, so a no-model user got nothing. Also "remind me in -5
minutes to call home" saved a due-less reminder titled "in -5
minutes to call home" instead of refusing whole like the zero
span. Strict whole-message grammar; look-alikes ("brief me on
the history of Rome", "my tasks are hard today", "voice replies
are nice") still fall through. Frontend candidate shapes in step
(`instant_commands.js`, lazy module — first-load pin unchanged
453,982 B gz, fix28 eager test green).

Verified working, no fix needed: welcome→create→composer;
open calendar + what-needs-me + task/note/reminder stored
instantly; undo journal lists an agent delete, undo-by-id
restores it, double-undo plain 409, unknown id plain 404;
second registration refused (single-owner), unauthenticated
undo/journal 401 no leak, owner undo works; telling settings
quiet-hours round-trip, junk time plain 422, collect/digest/
ack-all/spoken clean, ack unknown 404; voice status honest,
TTS no-engine plain 503 (no fake audio), transcript summary
carries the marker, empty transcript 422, voice approval on an
unknown approval decides nothing (404 plain); approvals
pending + tray readable, decide-unknown 404 (never
fake-approved); night briefing queued/listed/cancelled, morning
report readable; agent duplicate/export/versions work, run with
no model plain 400 "No model available" (never fake success);
workflow ai-assist draft with no model plain 409 guidance,
created disabled workflow stays disabled (never auto-activated);
tool catalog readable with no email-send tool; mobile 390
"brief me" answered in composer ("Nothing needs you right now.
All clear. — Instant command, no model used"), overflow 0, no
errors; real mini model recalls "Mango" across turns, Thinking
present/expands, history survives reload (122s leg under
parallel load — not claimed fast); no Traceback either leg.

Regression pins `tests/test_fix30_e2e.py` (6). Isolated scratch
`/dev/shm/s30e`: fix30+fix29+fix28 e2e pins + fix9 jarvis pass
together (33 passed).

Honest limits: agent run with a real model driving tools,
image/TTS/STT engines and live providers remain unexercised
here; mini-model latency is the 0.5b model's under parallel
load; owner's laptop/phone retest is the real proof. No
zero-defect claim.
