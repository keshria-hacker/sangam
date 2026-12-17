# P49-UNDO — undo coverage depth (REQ-C §7/§10)

Branch `p49-undo` from `b56999b0` (Phase 48 COMPLETE).
Coordinator merges; not pushed. Counts stay 729/4/0. No
packaging, flagged items untouched, language held, no API keys.

## Audit (every mutating agent tool, 44 total)

Phase 48 journaled settings/model, notes, documents, workflows,
automation on/off and file writes. The audit of the remaining
mutating tools (`tools/undo.py` UNDO_SPECS == registry mutating
set, pinned by test) found, before this batch:

- **Real delete-route undo, no journal** (create → undo deletes
  the thing, but no history entry, no conflict guard):
  calendar event, automation, life entry, project, goal, task
  creates; memory_save, publish_artifact, edit_photo.
- **Note-only "restore"** (previous state mentioned, no button):
  calendar_update_event, update_task_status.
- **Honest "can't undo" deletes** (data loss): 
  calendar_delete_event, delete_automation, delete_life_entry.
- **Honest "can't undo", correctly**: run_bash, execute_code,
  git_commit, run_workflow, test_workflow_node, undo_action,
  cancel_delegation (already happened / spent / final), and
  generate_image, render_motion_scene, speak_text,
  email_create_draft, create_eval_task, diary_write
  (created thing stays; delete-it-yourself note).

After this batch: 19 restore + 12 delete + 13 none. Every
restore is journal-backed except delegate/queue cancel routes;
every delete-kind create except memory_save / publish_artifact /
edit_photo is journal-backed (their delete-route undo is real
and stays as fallback). The 13 "none" are unchanged and honest.

Major API mutations audited: user-click deletes for calendar /
automation / life / goal / task did not journal (quick notes
did, P48). Now they do (`actor=user`). User-click creates/edits
outside quick notes still do not journal — deliberate (the undo
list would flood with the user's own deliberate work; agent
actions and accidental deletes are the recovery need), recorded
here, not claimed.

## What was built

- **Journal** (`backend/undo_journal.py`, no schema change):
  10 new inverse kinds — calendar_delete/restore,
  automation_delete (+ automation_restore mode=recreate),
  life_delete/restore, task_delete/restore, goal_delete/restore,
  project_delete. Snapshot builders in one place so tool and
  route wiring cannot drift; secrets/runtime state excluded by
  construction (automation config scrubbed as structured data,
  lease/check-state/run counters never kept, calendar
  subscription link + external id never kept — a synced event
  restores as your own manual copy and says so).
- **Conflict guards** (the file guard, for database rows):
  create/update inverses carry an after-state fingerprint;
  undo applies only to the state that action left. Changed
  since, already gone, recreated under the same id, automation
  turned on/has run, goal/project with tasks attached, task
  with subtasks, task moved again, automation flipped again —
  all refuse in plain words, entry returns to pending, nothing
  overwritten. Automation/workflow recreated **off**, always.
  Goal undo relinks exactly the tasks its delete unlinked (and
  only ones still unlinked); task undo drops dead goal/project/
  parent links and says so.
- **Wired agent tools** (same transaction, `undo_journal_id` in
  result, card Undo POSTs `/undo/{id}`):
  calendar_create/update/delete_event, create/delete_automation
  (+ after-state guard on set_automation_enabled),
  add/delete_life_entry, create_project, create_goal,
  create_task, update_task_status. Delete tool descriptions no
  longer claim "permanently / cannot be undone".
- **Wired user-click deletes** (`actor=user`, response carries
  `undo_journal_id`): DELETE calendar event, automation, life
  entry, goal, task.
- **Expiry/pruning honesty**: retention (newest 500 per account)
  is now stated in `GET /undo` (`retention`), in
  `list_undoable` output/message, and in the UI list. Pruning
  never drops an entry whose undo is in flight. A pruned entry
  undoes as plain not-found. No time-based expiry exists and
  none is claimed; a stuck `undoing` entry (crash mid-undo) has
  no age recovery — the table has no claim timestamp and this
  batch adds no migration; recorded as a leftover.
- **UI surfacing**: the notifications bell panel now carries a
  plain-words "Things you can undo" list (newest 10, retention
  stated, one Undo button each, conflict sentences shown as-is,
  success toast with the server's message). Reuses existing
  panel styles; no new tab/section. Card Undo buttons unchanged.

## Honest limits / leftovers

- memory_save, publish_artifact, edit_photo, email drafts,
  media generation, eval tasks, diary: still per-tool undo or
  honest none, not journaled.
- User-click creates/edits (except quick notes) and settings
  PUT diffing still do not journal.
- No redo. Out-of-order undo of P48 surfaces (note/document/
  workflow update) still restores that action's snapshot
  without a changed-since guard — the fingerprint guard covers
  the P49 surfaces; extending it to P48 kinds is follow-up.
- Stuck-`undoing` recovery needs a claim timestamp (migration).
- **Not live-proven on his laptop/phone.** No browser session
  was run; the bell-panel list is code + static pins only.
  Owner retest pending. 729/4/0 unchanged.

## Tests

- `tests/test_p49_undo_coverage.py` — 6 tests: calendar
  create/edit/delete undo + already-undone + changed-since +
  owner isolation + retention in API; automation live-guard,
  on/off stale guard, delete-restore-off, life add/delete/
  chained undo; task/goal/project attachment guards, status
  moved-again and changed-since refusals; user-click goal/task/
  calendar delete journaling with goal relink; retention
  pruning bounded (cap monkeypatched to 3) + pruned not-found +
  stated retention; descriptor honesty + UI pins + snapshot
  secret exclusion.
- Run via isolated runner (main-repo venv, cwd = worktree,
  `--cached-embeddings --scratch-dir /dev/shm/p49undo`):
  P49 + P48 undo 12 passed; neighbours P10 agent-live +
  P7-8 calendar + P8 life + deep-knowledge 39 passed.
  `node --check` on notifications.js OK. Ruff: no new
  E501/F401/F841 in changed files (pre-existing counts stand).
