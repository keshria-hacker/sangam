# P48-UNDO — persistent undo journal (REQ-C §7/§10)

Branch `p48-undo` from `f2efba2e`. Coordinator merges; not pushed.
Counts stay 729/4/0. No packaging, flagged items untouched,
language held, no API keys.

## What was built

Undo was per-tool before this batch: a delete descriptor for things
just created, a plain-language note for restores, and an honest
"can't undo" for every delete and file write. Now wired mutations
record their inverse in a persistent, owner-scoped journal and undo
puts the previous state back for real.

- **Journal** `undo_journal` (`backend/undo_journal_models.py`,
  Alembic `p48undo1a2b3` after `p47tell1a2b3`, 70 revisions /
  186 tables): action, surface, plain-words label, inverse kind +
  payload, status (`pending|undoing|undone`), actor, error,
  created/undone stamps. Retention: newest 500 entries per account;
  payload cap 2M JSON chars (over-cap actions are honestly not
  journaled and offer no Undo).
- **Engine** `backend/undo_journal.py`:
  - **Secret scrubbing before storage**: any payload key naming a
    secret/token/password/api-key/authorization/credential/webhook
    loses its value recursively (workflow definitions included);
    credential-shaped bare strings are redacted; snapshots exclude
    webhook/share secrets by construction; secret-shaped files
    (`.env`, `*.key`, `id_rsa`, …) are never snapshotted; only
    allowlisted settings (+ `defaultModel`) can be restored, so a
    journal row is never a back door into prompts/engine URLs/keys.
  - **Exactly once**: undo claims the entry with a conditional
    `pending -> undoing` update; double click / retry / second tab
    is refused in plain words. A restore that cannot run returns
    the entry to pending with the reason, retryable.
  - **Owner-scoped**: another account's entry is not found.
- **Wired action paths** (same transaction where the handler has
  one; result carries `undo_journal_id`, and the card descriptor
  now POSTs `/undo/{id}` — one real Undo button):
  - `set_setting` / `switch_model`: previous value restored, live
    side effects re-applied, frontend repaint directive returned.
  - Notes: create (undo removes), update (previous text back),
    delete (**soft-delete snapshot** — same id back, unshared).
    The user's own quick-note create/edit/delete routes journal
    too (`actor=user`).
  - Documents/artifacts: create, update (previous title+content
    restored as a new version — history never rewritten), delete
    (full snapshot with every version, same id back).
  - Workflows: create draft (undo removes it; **refused if since
    turned on**), update (previous name/definition/trigger back),
    on/off (previous state), delete (snapshot; recreated **off**,
    fresh webhook secrets on next save).
  - Automation on/off: previous state.
  - `write_file` / `edit_file`: pre-write text snapshot (1M char
    cap, text only), **conflict-guarded** — if the file changed
    again after the journaled write, undo refuses rather than
    overwriting newer work.
- **Agent tools** (capability manifest `core`, deterministic
  "undo that" / "what can i undo" routing for weak models):
  `list_undoable` (allow-tier read) and `undo_action(entry_id?)`
  (no id = most recent; **ask-tier + chat-approval-gated +
  agent-loop approval**, because undo deletes/restores saved work).
  Tools 78 → 80; permission matrix, result schemas, tool audit,
  mode lists and count pins re-based on this branch.
- **API** (+3 routes, eager router): `GET /undo`,
  `POST /undo/last`, `POST /undo/{id}` — owner-scoped, plain-words
  404/409 errors, no payloads in list output.

## Honest limits / leftovers

- **Not every surface journals yet.** Calendar, tasks/goals,
  projects, life entries, memory, automations create/delete,
  media generation, email drafts, publish, shell/code/git and
  run/test workflow keep their previous per-tool undo or honest
  "can't undo" labels. The journal kinds and descriptor path are
  ready for them; wiring is follow-up work, not claimed here.
- **User-click paths** journal only for quick notes so far;
  document/workflow/settings clicks in the UI do not journal yet
  (agent paths do). Settings PUT diffing is a follow-up.
- **Soft-delete is snapshot-based**, not a `deleted_at` column:
  the row is removed and the journal holds the way back until
  retention (500 entries) drops it. Workflow run history and note
  share links are not restored (share secret never journaled).
- **No redo**: an undo cannot itself be undone (labelled so).
- Oversize snapshots (>2M payload / >1M file text / binary /
  secret-shaped file) are not journaled; the result says so.
- Out-of-order undo of chained edits restores the snapshot taken
  at that action (files are conflict-guarded; DB objects are not).
- **Not live-proven on his laptop/phone.** Card rendering reuses
  the existing restore+POST descriptor path; no browser session
  was run. Coordinator consolidation: routes 1339 → 1342,
  tables 185 → 186, Alembic 69 → 70, tools 78 → 80 in
  ARCHITECTURE/README/RESUME/CODEX/CHANGELOG and the docs-drift
  pins (untouched here by design, so `test_docs_routes_drift`
  will fail on this branch until consolidated).
- Requirement status: REQ-C's undo-journal P0 (real restore +
  soft-delete + file snapshots beyond per-tool undo) is landed
  for the surfaces above; do not claim the whole-surface undo
  programme complete until the remaining surfaces journal and
  his retest passes. 729/4/0 unchanged.

## Tests

- `tests/test_p48_undo_journal.py` — 6 tests: registration +
  approval rules + descriptor shapes; secret scrub (nested keys,
  credential-shaped strings, user content kept, secret files and
  oversize refused); setting + note create/edit/delete undo,
  exactly-once, owner isolation (API + tool); document
  edit/delete restore with history, workflow edit/on-off/delete
  restore-off, live-workflow undo refusal + retry, webhook secret
  absent from every payload; file write/edit undo, conflict
  guard, `.env` never snapshotted; API list/undo-last/409 and
  user-actor journaling.
- Neighbours run via the isolated runner
  (`--cached-embeddings --scratch-dir /dev/shm/p48undo`, main-repo
  venv python, cwd = this worktree): P47 surface/workflow/telling,
  permission matrix, tool result schemas, Alembic chain,
  capability orchestration, P9/P10 agent-live, P16, P17, P18,
  P21, P3-21, P3-59. Numbers in the commit report; two P47/P10
  descriptor expectations and the tool/table/audit count pins
  were re-based to the journal behaviour on this branch.
