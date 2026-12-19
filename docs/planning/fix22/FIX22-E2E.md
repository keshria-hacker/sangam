# FIX22-E2E — customer E2E round 22 (chat/voice/Jarvis)

Round 22 worker E. Phases stopped, no new features, no push/ZIP.
Base `90cf86ae`. Branch `fix22-e2e`, worktree
`~/workspace/sangam-fix22-e2e`.

Sources: `docs/planning/EPICS.md` (19 epics / 90 stories / 761
points) + `docs/planning/requirements/REQ-A..L`; 729 Implemented /
4 Partial / 0 Not (SG-0095, SG-0184, SG-0189, SG-0676 stay Partial
honestly). Core: tell Sangam anything, it does it visibly with
undo; two-way telling; email never auto-sends; automations never
auto-activate; draft never lost. Fresh angles vs round 21:
draft survival (reload + no-model send, desktop + mobile),
instant no-model floor in spoken forms, note-undo LIFO, telling
quiet-hours hold→release + ack lifecycle + settings refusal,
email/automation safety gates, voice honesty/VAD, chat record
integrity, real-model two turns.

Probe: `tests/e2e/probe_fix22_e2e.py` — real backend + Chromium,
fresh no-model account, plus a REAL mini-model leg (qwen2.5:0.5b
via ollama on 127.0.0.1:11499). Runs: 15/18 → 17/18 → **18/18**.
Intermediate failures: J05/J06 were product defects (below);
J17 was probe-side (reload lands on a fresh composer, history
reopens from the sidebar — probe now reopens like a customer);
J03 failed once under parallel load with a fixed 3.5s restore
wait (passed before/after; probe now polls up to 15s, which
distinguishes slow restore from a lost draft — draft was
restored). J04 note: with no model the composer says "No model
yet" and the prompt stays in the box — not lost, honestly not
sent.

## Defects fixed (2 groups)

1. **Spoken instant floor fell through to the model.**
   Voice transcription spells numbers out, so "set a timer for
   five minutes", "remind me in five minutes to…", "remind me
   at five pm…", "remind me tomorrow at five pm…" were not
   instant commands — a no-model user got nothing (the FIX13
   spoken-sums class, missed for timer/reminder). Seconds
   reminders ("in 30 seconds to check the oven") likewise, and
   "what day is day after tomorrow" / "give me briefing" /
   "aaj ka briefing". Fix in `backend/instant_commands.py`:
   strict `_word_number` timer amounts; reminder word numbers
   normalised to digits only before a time unit or am/pm
   (title words untouched: "call five friends" stays), before
   the recurring/unsupported guards so "every five minutes"
   and "in two weeks" still refuse whole; seconds due kind
   leading/trailing; compound second-time guard covers
   seconds; date offset 2 with plain label. The FIX11 pin that
   listed spelled-out times as refusals was updated — they are
   now honoured exactly, not mis-saved.
2. **Frontend candidate check lagged the backend.** Chat only
   sends candidate shapes to `/voice/instant-command`; the
   candidate regex never sent briefing forms, "what needs me
   today", tomorrow/day-after dates, Hindi time/date/briefing,
   convert, square-root/half-of, word-number timers or
   word-number sums — so in the real chat UI those fell to the
   model (or nothing offline) even where the backend handled
   them. `frontend/js/features/chat/instant_commands.js`
   candidate shapes brought in step (backend stays
   authoritative; declines fall through untouched; "explain
   gravity" / "what is gravity" still not candidates).

Also fixed 3 pre-existing test failures found by the wider run
(verified failing identically on base `90cf86ae`): two telling
tests used default quiet hours, so they failed every night
22:00–07:00 (held summary, ack-all 0) — quiet hours now pinned
off in the fakes; the FIX8 timer-label fake DB lacked
`execute` since instant creates journal (FIX19).

Regression pins `tests/test_fix22_e2e.py` (5). Isolated
(`run_isolated_tests.py --cached-embeddings --scratch-dir
/dev/shm/sangam-f22e2e`): fix22+fix21+fix11+p48-wake **60
passed**; wider fix8/10/13–20 e2e+chat set **130 passed**
(after the 3 test fixes above; before them 67 passed / 3
failed, same 3 on base).

## Journey table

| Journey | Customer requirement | Result |
|---|---|---|
| J01 cold start | Healthy, no Traceback | PASS (7.5–23.7s under parallel load) |
| J02 welcome→account | Namaste → create → composer | PASS |
| J03 draft reload | Typed draft restored in composer | PASS |
| J04 no-model send | "No model yet", prompt stays, not lost | PASS |
| J05 instant floor | Time/date/tomorrow/day-after/calc/percent/convert/open/briefing/help no-model; wake/listening/OS honest | PASS (was FAIL: day-after, give-me-briefing) |
| J06 spoken timer/reminder | Word numbers + seconds handled with due times, undoable | PASS (was FAIL: all 4 fell through) |
| J07 undo LIFO | Second note undone first, then first; journal lists | PASS |
| J08 telling quiet hours | Held + not spoken in quiet hours, released after, ack idempotent, unknown ack 404 | PASS |
| J09 telling settings | 7 invalid shapes plain 422; partial save preserves timezone/speak_urgent | PASS |
| J10 email safety | No-confirm 422, confirm-without-account 422, draft stays, instant send-email not a command | PASS |
| J11 automation safety | Saved OFF; delete journaled, undo restores | PASS |
| J12 voice | TTS no-engine plain 503, empty TTS 422, summarize-text local, manifest/egress, unknown approval 404, VAD silence≠tone | PASS |
| J13 chat integrity | Messages saved, bad role plain 422, empty rename refused, rename sticks | PASS |
| J14 doc/image/audio | Document saved; image generate no-engine plain; statuses honest | PASS |
| J15 mobile 390 | Composer, draft survives reload, no overflow/errors | PASS |
| J16/J18 logs | No Traceback either leg | PASS |
| J17 REAL mini model | qwen2.5:0.5b two turns stream, Thinking present/expands, history reopened after reload | PASS (47–151s under load; 0.5b reply quality is the model's) |

## Honest remaining

- The 4 Partials stay Partial (SG-0095, SG-0184, SG-0189,
  SG-0676). Wake word not shipped/faked; TTS/STT/image
  generation have no engine here (plain refusal verified, real
  engine output unexercised); live providers/mailbox likewise.
- Draft restore under heavy parallel load can take seconds
  (J03 one slow run); not observed lost. Cold start 23.7s in
  the loaded run vs 7.5s quiet — shared-VM numbers, not his
  laptop. Mini-model turns took 21–73s here.
- Composer remains two-row/busier than ChatGPT's single row
  (chat worker's area). No zero-defect claim; no push, no
  merge. His laptop/phone retest after a push he instructs is
  the real proof.
