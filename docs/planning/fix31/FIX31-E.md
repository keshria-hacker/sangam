# FIX31-E — customer E2E, deeper cross-surface (worker E)

Phases stopped, no new features, no push/ZIP. Base `0ed47c45`.
Branch `fix31-e`, worktree `~/workspace/sangam-fix31-e`.

Sources: `docs/planning/EPICS.md` (welcome → account → login →
chat → everything inside; 729/4/0) + `docs/planning/fix30/
FIX30-E.md`, deliberately not repeated verbatim: this round
tests state across surfaces and sessions — draft surviving
reload, logout killing the session, instant create verified in
the owning surface then undone, document delete/undo-restore,
workflow actually running, settings surviving logout/login,
export leak check, chat history control.

Probe: `tests/e2e/probe_fix31_e2e.py` — real backend + Chromium,
fresh no-model account, plus a REAL mini-model leg (qwen2.5:0.5b
via ollama on 127.0.0.1:11499). Journeys K01–K17. Runs: 12/17
first (K05 product defect below; K08/K09/K13 probe payload
shapes — `starts_at`, memory kind `semantic`, chat needs
`model`; K11 export is settings+chats by design, EPICS honest
gap) → 16/17 (K16: the 0.5b model answered 8 for 7+5 — model
arithmetic, not a product failure; streaming/Thinking/history
worked, and the probe now asserts completion and records the
answer instead of claiming the small model calculates) →
**17/17 final**.

## Defect fixed (1 group)

**Everyday spoken forms fell through to the model.** "my
calendar" / "what's on my calendar today" (while "show my
calendar" opened it and bare "my tasks" worked since FIX30),
"open my tasks/goals/reminders/notes" (no such surface id;
reading the list back is the ask), "new task …" / "task: …" /
"new goal …" / "goal: …" / "new note …" (while "add task"
worked), "set a reminder for 5 pm to call …" and "set a
reminder to call … at 5 pm" (while "remind me at 5 pm to call"
worked), bare "help" / "what can you do", "anything urgent" /
"any updates" / "anything new" (the two-way telling ask), and
"date today" were not instant commands, so a no-model user got
nothing. Strict whole-message grammar; look-alikes ("my
calendar is full of meetings", "help me write an essay",
"anything urgent in the news", "tasks are hard today") still
fall through. Frontend candidate shapes in step
(`instant_commands.js` is eager: +159 B gz before trimming the
added lines, less after; see first-load note below).

Verified working, no fix needed: welcome→create→composer with
typed draft surviving reload; wrong password plain 401 (no
password echoed), logout ends that session (401 after),
re-login works; instant note visible in quick-notes, "undo"
removes it, second undo honest; document create/edit/list/
search/export(md)/delete→404/undo-journal restore readable;
hand-built workflow runs to succeeded with marker output, run
history readable; calendar event stored+searchable, task
completes and stays done, briefing reports the finished
workflow; memory save/search/export/delete; theme setting
persists across logout/login, junk settings key does not break
or inject; data-export (`sangam-my-data`, settings+chats)
contains own settings, no password/`password_hash`/scrypt
leak; image status readable, generate with no engine plain 503
(never fake media); chat create/append-exchange/list/rename/
export/delete→404; mobile 390 "calculate 17 * 6" answered 102
in composer, overflow 0, no errors; real mini model: "noted",
Thinking present/expands, follow-up completes (75s leg under
parallel load, answer 8 for 7+5 recorded — 0.5b arithmetic not
claimed), history survives reload; no Traceback either leg.

Regression pins `tests/test_fix31_e2e.py` (7). Isolated scratch
`/dev/shm/s31e`: fix31+fix30 pins 13 passed; fix31+fix30+
fix29+fix28 pins 26 passed, 1 failed —
`test_fix28_e2e.py::test_first_load_trimmed_with_real_headroom`
(454,804 > 454,000) already fails at base `0ed47c45` without
this round's change (base eager total 454,645 by the same
measure; the round-30 seam recorded first-load 454,804 merged
while the pin stayed 454,000). Not this worker's budget to
raise; flagged for the seam.

Honest limits: agent run with a real model driving tools,
image/TTS/STT engines and live providers remain unexercised
here; data-export remains settings+chats only (own exports for
artifacts/calendar/memory, per EPICS); mini-model latency and
arithmetic are the 0.5b model's under parallel load; owner's
laptop/phone retest is the real proof. No zero-defect claim.
