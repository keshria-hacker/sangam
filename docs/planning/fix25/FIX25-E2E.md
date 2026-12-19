# FIX25-E2E — customer E2E round 25

Round 25 worker D CUSTOMER E2E. Phases stopped, no new features,
no push/ZIP. Base `4f8299dc`. Branch `fix25-e2e`, worktree
`~/workspace/sangam-fix25-e2e`.

Sources: `docs/planning/EPICS.md` (19 epics / 90 stories / 761
points) + requirements; 729 Implemented / 4 Partial / 0 Not
(SG-0095, SG-0184, SG-0189, SG-0676 stay Partial honestly).
Fresh angles vs round 24: account refusals (wrong password /
duplicate / weak / unknown user, registration closed after the
single owner account), unauthenticated + bogus-token isolation,
chat rename/archive/export/delete+undo, document duplicate/
version/md+pdf+docx export bytes, workflow manual run, image/TTS
no-engine honesty, mobile QR pairing states (LAN-off plain
refusal, wrong code generic), settings persist across
logout/login + logout kills the old token, telling ack-all
idempotent, spoken squared/cubed/divided-by/product/difference/
alarm/add-goal/show-my-work forms, mobile instant answer, REAL
mini model context recall across turns + Thinking + history
after reload.

Probe: `tests/e2e/probe_fix25_e2e.py` — real backend + Chromium,
fresh no-model account, plus a REAL mini-model leg (qwen2.5:0.5b
via ollama on 127.0.0.1:11499). Journeys J01–J17. First run:
J12 product defect (below) plus probe-side shapes (single-owner
registration is by design, so no second account exists to test
isolation with — isolation is unauthenticated/bogus-token;
settings theme values are light/dark and the frontend sends
schema keys only; weak-password registration is a 422 schema
refusal). One run lost the ollama process to a service restart
(J16 honestly failed that run, model restarted, rerun).

## Defects fixed (1 group, 11 spoken forms)

**Spoken instant forms fell through to the model.** Bare
"12 squared" / "3 cubed" / "cube of 3" (only "what is 12
squared" and "square of 12" worked), bare "100 divided by 4",
"product of 2 3 4", "difference between 20 and 5", "set alarm
for 7 am" / "wake me at 7" (an alarm is a reminder at a clock
time; bare hour means morning and the reply states the exact
due day/time), "add goal learn piano" (FIX24 added tasks, goals
were still missing; journaled `goal_delete` so say-undo removes
it), and "show my tasks" / "list my reminders" / goals / notes
(Sangam telling the customer their own work back, owner-scoped,
empty said plainly) were not instant commands — a no-model
user got nothing. Strict whole-message grammar; look-alikes
("explain squared", "team plus culture", "3 times a day",
"set alarm for 25 am", "show my homework") still fall through.
Frontend candidate shapes in step (`instant_commands.js`,
incl. `instant_goal` undo handle).

Verified working, no fix needed: welcome→create→composer;
account refusals plain with no oracle leak; unauth/bogus-token
isolation (401, no marker leak); chat rename/archive/export/
delete+undo with messages; document duplicate/version/export
bytes (md text, pdf `%PDF`, docx `PK`); workflow manual run
completes; image/TTS no-engine 503 plain; QR LAN-off 403 plain
+ wrong code generic 404; settings theme=dark persists across
logout/login, old token 401; telling ack-all idempotent;
mobile 390 login/composer/instant "12 squared = 144", no
overflow/errors; real mini model recalls "mango" across turns,
Thinking present/expands, history survives reload; no
Traceback in either leg log.

Regression pins `tests/test_fix25_e2e.py` (7). Isolated tests
via `scripts/run_isolated_tests.py --cached-embeddings
--scratch-dir /dev/shm/f25e2e`: fix25+fix24 pins exit 0;
fix20–fix25 e2e pins exit 0.

Honest limits: QR approve/claim lifecycle not exercised here
(LAN off in this VM; owner proved real-phone pairing earlier);
image/TTS generation needs a real engine (plain refusal
verified, generation not claimed); mini-model reply latency is
the 0.5b model's (tens of seconds under parallel load), not
claimed fast; owner's laptop/phone retest is the real proof.
No zero-defect claim.
