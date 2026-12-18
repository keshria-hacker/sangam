# FIX13-E2E — customer E2E round 13 (worker E)

Round 13 worker E. Phases stopped, no new features, no push.
Base `d51b414f` (fix round 12 final). Branch `fix13-e2e`,
worktree `~/workspace/sangam-fix13-e2e`.

Sources: `docs/planning/EPICS.md` (19 epics, welcome → account →
login → chat → everything inside) + `docs/planning/requirements/
REQ-A…REQ-L`; 733 traceability rows (729 Implemented / 4 Partial /
0 Not — SG-0095, SG-0184, SG-0189, SG-0676 stay Partial honestly).
FIX7–12 journeys not repeated; this round: register validation,
forgot/reset honesty, saved-language vs welcome-language re-login,
chat archive/unarchive + message labels, artifact duplicate/
versions, sheet formula-error export, automation invalid trigger +
run history, everyday tools, task/goal/calendar lifecycle, memory/
note edit+delete, telling ack/double-ack, spoken word-number
sums, API token create/revoke, backup verify + corrupt import,
change-password, mobile welcome→login→composer, mock streaming/
Thinking, agent create + undo after backend restart, email draft
duplicate/delete, real mini model.

Probe: `tests/e2e/probe_fix13_e2e.py` — real backend + Chromium,
fresh no-model account, mock-provider Jarvis leg, real local mini
model `qwen2.5:0.5b` (Ollama port 11499). Final run **28/28
checks passed** (exit 0; first run 17/28 — failures analysed
below, one real defect). Regression pin `tests/test_fix13_e2e.py`
(1) + neighbours `test_fix12_e2e` (4 passed together isolated;
instant/spoken subset across fix11/12/13: 7 passed). Isolated
runner scratch was `~/workspace/.scratch-f13e` because
`/dev/shm` was full with other workers' suites (ENOSPC) — same
runner, same flags otherwise.

## Journey table

| Journey | Customer requirement | Result |
|---|---|---|
| H01 cold start | Healthy, no Traceback | PASS |
| H02 register validation | Weak password plain 422; second account plain 403 ("An account already exists"); spaced username rate-limited plain 429, never 500 | PASS |
| H03 forgot/reset | Loopback owner gets reset token inline (by design, FIX5-SEC); unknown user vague; bogus reset token plain 422 | PASS |
| H04 language survives re-login | Account language `hi` saved in settings is NOT overwritten by an English-welcome device login | PASS |
| H05 chat archive/labels | Archive hides from main list, shows in archived, unarchive restores; message pin/favourite/tags save | PASS |
| H06 doc duplicate/versions | Edit keeps ≥2 versions; duplicate is independent copy with content | PASS |
| H07 sheet formula error | `=1/0` sheet exports CSV+XLSX, marker inside, never 500 | PASS |
| H08 automation | Invalid cron plain 422; paused automation runs on demand, history kept, delete works | PASS |
| H09 everyday tools | Two generated passwords differ (16 chars); date add exact (2026-12-18 +10 = 2026-12-28 Monday); word count exact | PASS |
| H10 task/goal/calendar | Goal task complete+reopen; calendar event created then deleted, gone from list | PASS |
| H11 memory/note | Memory saved then deleted; quick-note edit persists | PASS |
| H12 telling ack | Collect lists due work; ack works, double-ack plain 200, never 500 | PASS |
| H13 spoken word-number sums | `five plus three`, `ten percent of five hundred`, `twenty times four`, `one hundred divided by four` answered instantly; non-number phrase falls through | PASS after fix |
| H14 API token | Created once, list never echoes secret, revoke 204 | PASS |
| H15/H16 backup/import | Backup runs + verifies; corrupt import plain 422, account still healthy | PASS |
| H17 change-password | Wrong current refused; new password works, old rejected | PASS |
| H18 mobile 390 | Welcome → login → composer visible, no overflow/page errors | PASS |
| H20 streaming/Thinking | Mock reply streams; Thinking expands with real steps | PASS |
| H21/H22 agent creates | Document artifact + automation draft from prompt; automation saved PAUSED | PASS |
| H23 email draft | Duplicate + delete; nothing sent | PASS |
| H24 undo after restart | Undo journal survives backend restart; undoing agent document after restart removes it | PASS |
| H26 mini model | Real `qwen2.5:0.5b` Hindi reply through Sangam stream (38.6 s here, VM contention — not a laptop number) | PASS |
| H19/H25/H27 logs | No Traceback in any leg | PASS |

## Defect found and FIXED

**Spoken word-number sums fell through to the model** (H13):
voice transcription spells numbers out, so `calculate five plus
three`, `what is ten percent of five hundred`, `calculate twenty
times four` and `what is one hundred divided by four` all
returned `handled: false` — a no-model/voice user got no answer
to plain sums (round 12 fixed digit forms; word forms remained).
Fix (`instant_commands.py`, new `_normalise_word_numbers` +
`_word_number`): English number phrases (ones/teens/tens,
hyphenated `twenty-one`, `one hundred and twenty-five`,
thousand/lakh/crore, `a hundred`) normalise to digits only
inside a calculate/what-is shape where every token is a number
word, operator word, percent or of — then the same exact
calculator answers. Malformed phrases (`five five`) and ordinary
chat (`five plus the budget`, `ten percent of the budget`) still
fall through. Pin: `test_spoken_word_number_arithmetic_instant`.

Probe-side corrections (not product defects): duplicate register
is a plain 403 by single-account design; spaced-username attempt
hit the plain 429 rate limit; tasks are created under a goal
(`POST /goals/{id}/tasks`, status `backlog`↔`done`); memory
`kind` is episodic/semantic/procedural; telling events live under
`info`/`needs_you`/`urgent`; API-token create needs `scopes`;
automation create returns only `{id}` (GET to verify paused);
agent tools are `create_artifact` and `create_automation` with
`task` (not `config`); everyday payloads use `action`/`start`;
artifact versions list is metadata (no content). First mini-model
run timed out at the probe's 300 s bound under heavy multi-worker
VM contention (load ~8); rerun answered in 38.6 s — contention,
not a product hang claim either way.

## Honest remaining

- The 4 Partials stay Partial (SG-0095, SG-0184, SG-0189,
  SG-0676). Wake word not shipped/faked. Hindi word-number sums
  (पाँच जमा तीन) are not parsed — English word numbers only;
  Hindi digit/percent forms from earlier rounds still work.
- Mini-model timing here is VM contention, not evidence about the
  owner's laptop; his retest after a push he instructs is the
  real proof. No push made, no merge.
- H18 mobile welcome text check is weak (returning-user shell
  contains the greeting); mobile layout/composer/overflow are the
  real assertions. Full QR pairing lifecycle still not
  exercisable in this VM (owner phone proof 2026-12-16 stands).
