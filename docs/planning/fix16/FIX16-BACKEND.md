# FIX16 hunt — BACKEND / CONTENT / BUTTONS

Branch `fix16-backend`, base `3f3d8060` (FIX15 final), worktree
`~/workspace/sangam-fix16-backend`. Phases stopped, no new
features/tools/settings/routes/tables, no push/ZIP, `.venv-linux`
never staged, no frontend change. Flagged decisions untouched,
language held, 4 Partials honest. Email never auto-sends;
automations never auto-activate.

Method: FE→BE wiring scan (707 apiFetch/apiGet/apiPost/… calls vs
1,334 backend routes — no dead endpoint found; the few apparent
misses are prefix routers / template query strings), then live
white-box probing with two accounts (IDOR lists/reads clean) and
malformed-input batteries over goals/tasks/projects/notebooks/
agents/automations/calendar/memory/settings/files.

## Defects fixed (6 groups)

1. **Memory blank/window/import** (`memory_routes.py`):
   whitespace-only `POST /memory` reached `save_memory`, got
   `None` and answered 500 "Could not save memory" (the edit path
   already refused blank plainly); blank room/drawer saved as
   blank rooms; `/` in a room made it unaddressable via
   `/memory/rooms/{room}/{drawer}`; junk or reversed
   `valid_from`/`valid_until` saved and were silently ignored /
   hid the memory forever at recall. Import validated while
   saving, so a blank/secret/bad-window row mid-list 500'd after
   earlier rows were already imported (retry duplicated them).
   All refused/normalised plainly before any save; import
   pre-validates every row and imports nothing on refusal.
2. **Blank names/titles** (goals/tasks/notebooks/agents/
   automations routes): whitespace-only names saved as blank
   rows — an agent's name trimmed to `""`. Project/chat/quick-note/
   calendar titles already refused; these now match, and stored
   names are trimmed.
3. **Task priority unvalidated** (`goal_models.TASK_PRIORITIES`,
   goals/projects routes): `"bogus"` saved and shown on goal-task
   create, project-task create and task patch. One vocabulary
   (low/medium/high, as tools/workflows already used), trimmed/
   lower-cased, plain 422 otherwise.
4. **Automation with no text** (`automations_routes._validate`):
   chat/agent automations with empty/non-text message/task saved
   enabled and failed on schedule ("no message to deliver");
   briefing/backup/check configs were already refused at save.
   Chat+check with no message stays allowed (the diff is the
   delivery). The agent-tool creator already required name+task.
5. **Calendar recurrence** (`calendar_events.py`): interval 0
   silently coerced to 1 while -5 refused; bool/float/str
   interval/count/by_weekday truncated silently; `until` before
   the start saved a series that never repeats. Explicit rules
   are strict now (ICS parser already refused INTERVAL=0);
   editing an old ended series without resupplying the rule
   stays possible.
6. **Delete parent task / goal with subgoals**
   (`goals_routes.py`, `undo_journal.py`): children kept
   `parent_id` at the deleted row, the FK refused, and the user
   got a misleading generic 409 ("already exists… nothing new
   was saved") — a parent task/goal could never be removed.
   Children detach like goal tasks already did; undo relinks
   exactly the detached, still-unlinked children.

Checked and found OK (no change): FE→BE endpoint wiring; IDOR
reads/lists for goals/projects/notebooks/agents/memory/chats;
pagination clamps; calendar end/tz/reminder validation; settings
junk-key dropping + theme validation; gotify/telemetry/calendar-
subscription URL validation; feature-flag/permission unknowns;
agent max_steps/cost_budget bounds.

## Tests

`tests/test_fix16_backend.py` — 6 tests, all failed on base, all
pass after. Isolated runner
(`--cached-embeddings --scratch-dir /dev/shm/sangam-fix16-backend`):
fix16 + calendar + p13-stress + undo journal/coverage + deep
knowledge — 62 passed; memory + agents + fix15 + fix14 backend —
41 passed; programmable automations + p40/p50 auto-agent +
phase5 — 32 passed. Ruff clean on the new test file (backend
findings pre-existing).

## Residuals / honest limits

- No zero-defect claim; owner laptop/phone retest is the real
  proof. Nothing here ran on his devices.
- Composer `#imageBtn` in `index.html` is hidden and unwired in
  JS (dead button, invisible) — left for the chatbox/UI worker
  to avoid composer conflicts this round.
- Existing blank-named rows / bogus priorities / dead recurrence
  rules already saved are not migrated; they stay readable and
  become fixable by editing (refusals only gate new writes).
- No push. Parent integration (seam) still required.
