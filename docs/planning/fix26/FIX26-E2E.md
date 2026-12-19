# FIX26-E2E — customer E2E round 26 (worker E)

Phases stopped, no new features, no push/ZIP. Base `de57532c`.
Branch `fix26-e`, worktree `~/workspace/sangam-fix26-e`.

Sources: `docs/planning/EPICS.md` (19 epics / 90 stories / 761
points) + requirements; 729 Implemented / 4 Partial / 0 Not
(SG-0095, SG-0184, SG-0189, SG-0676 stay Partial honestly).
Fresh angles vs rounds 23–25: tabs open/switch/reload-restore
(workspace memory on, chat pinned), change-password (wrong
current, old dies, new works) + forgot-password trust boundary
(token only for trusted loopback; LAN/rebinding Host refused,
bogus reset refused), spreadsheet/slides xlsx/pptx export bytes,
calendar create/list/delete+undo + instant-task complete/list,
email draft never auto-sends, unicode/Hindi/emoji + XSS-title
roundtrip inert in UI, black-box malformed/huge/empty/invalid-JSON
(no 500, no raw errors), white-box authenticated GET sweep
(598 no-param GETs, zero 500s), spoken consistency forms,
telling readable, mobile documents/settings/chat surfaces,
REAL mini model city recall + Thinking + reload.

Probe: `tests/e2e/probe_fix26_e2e.py` — real backend + Chromium,
fresh no-model account, plus a REAL mini-model leg (qwen2.5:0.5b
via ollama on 127.0.0.1:11499). Journeys J01–J16 (15 checks;
sweep runs after mobile so its rate-limit pressure cannot poison
later journeys). Runs: 10/15 → 13/15 → 14/15 → **15/15** (final run;
real leg 39s). Intermediate failures: J10 product defect (below);
probe-side shapes (forgot-password loopback token is by design
FIX5-SEC, task creation is instant/goal-scoped not POST /tasks,
completed-task list param is `open_only=false`, tab restore needs
the workspace-memory preference + settle time).

## Defects fixed (1 group, 8 spoken forms)

**Spoken consistency forms fell through to the model.** "add
note …" / "create note …" / "make note …" (no "a" — while "add
task"/"add goal" worked bare), "remind me on friday to …" and
trailing "… on friday at 5 pm" (only "next friday" worked;
on-<weekday> is the coming occurrence, today itself when the
stated time is still ahead, reply states the exact date), bare
"2 to the power of 10" / "two raised to three" (only the what-is
form worked), money sums "20% off 500" / "20 percent discount on
500" / "10 percent tip on 1000", "split 900 among 3 people" /
"900 split between 3", and "what day is it today/tomorrow" were
not instant commands — a no-model user got nothing. Strict
whole-message grammar; look-alikes ("add note", "split the bill
among friends", "20% off everything", "power of attorney",
"split 900 among 0 people") still fall through. Frontend
candidate shapes in step (`instant_commands.js`).

Verified working, no fix needed: welcome→create→composer, tabs
open/switch/reload-restore; change-password + forgot-password
trust boundary; xlsx/pptx real Office bytes; calendar
delete+undo, task complete; email draft stays draft; unicode
exact, XSS title inert; malformed black-box never 500; 598-GET
white-box sweep zero 500s; telling readable; mobile 390
documents/settings/chat no overflow/errors; real mini model
recalls "Pune" across turns, Thinking present/expands, history
survives reload; no Traceback in either leg log.

Regression pins `tests/test_fix26_e2e.py` (7). Direct pytest
(conftest-isolated): fix26+fix25+fix24+fix23 e2e pins 27 passed.
Isolated-runner attempt blocked by /dev/shm space under parallel
workers (embeddings archive copy ENOSPC), not by test failure.

Honest limits: telling had no due item to single-ack in this run
(readable+clean verified; ack-all idempotence was round 25);
image/TTS/QR legs covered in round 25, not repeated here;
mini-model latency is the 0.5b model's under parallel load
(129–149s legs), not claimed fast; owner's laptop/phone retest
is the real proof. No zero-defect claim.
