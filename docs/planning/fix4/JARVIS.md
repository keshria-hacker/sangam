# FIX-AND-PERFECT round 4 — JARVIS-SYSTEMS batch

Branch `fix4-jarvis` from `7ac47928`. Phases stopped; fix only — no new
features, tools, functions or settings. Scope: telling engine, undo
journal, night queue/report, workflows from prompt, delegate agents,
`open_surface`, settings-by-agent safety.

## Defects fixed (grouped by commit)

### Telling (`2f477a65`)
1. Quiet hold used only the `deliver_after` stamped at creation: a
   telling created at 21:59 was shown all night; one held for a quiet
   window since shortened stayed hidden until the old end. The hold
   now follows the prefs in force now (urgent always shown).
2. An acknowledged telling that later became more important never
   re-told (acked soft budget warning hid the hard-cap urgent; acked
   reminder hid its day-overdue urgent). Importance upgrade reopens
   it as a fresh telling; same-importance repeats stay acked.
3. `acknowledge_all` acknowledged quiet-held tellings unseen.
4. Collect starvation: fixed first-N windows (100 notifications /
   50 reminders / 20 calendar) hid every source past N acknowledged
   rows forever. Collect now pages past acknowledged/suppressed rows
   (bounded 500-row scan).
5. Monthly budget warning deduped per day (re-told every morning
   after ack); now per month. Budget tellings from a finished period
   or a level that no longer applies resolve instead of nagging
   beside their successor.
6. Partial prefs save reset quiet hours/timezone/source toggles to
   defaults; it now merges onto current rules.
7. Long dedupe keys truncated at 200 chars collided; now hash-suffixed.
   Stale-resolution parsing guards against unparseable keys.
8. Equal quiet start/end was silently "no quiet hours" here but
   "quiet configured" in the night runner (default night tasks held
   forever); refused plainly, legacy equal treated as no quiet.

### Undo journal (`d4357b10`)
9. Edit-undo overwrote newer work: note/artifact/workflow/telling
   restores had no conflict guard (setting/automation/calendar had).
   Payloads now carry `after_fingerprint`/`after_enabled`/`after`
   and restores refuse plainly on a newer change.
10. Recreate-mode undo (deleted note/document/workflow) overwrote a
    row recreated under the same id; now refused like calendar/life.
11. Stuck `undoing` entries with NULL `updated_at` (legacy rows)
    never recovered.
12. Retention could prune the entry just added (same-timestamp ties
    order by random id), offering an Undo id that no longer exists.
13. Circular/deeply-nested payload raised out of `journal_add` and
    broke the same-transaction action; honestly not journaled.
14. File restore re-checks the secret-file exclusion, refuses
    symlinks and a filesystem-root "workspace" (corrupt/tampered
    journal row defence).
15. Automation restore stored the `[redacted — never journaled]`
    placeholder as a live webhook/credential value; redacted keys
    are now dropped (automation returns off for review).

### Night (`fa8a501e`)
16. Partial night-prefs save reset lowered budget caps to wider
    defaults; merges now. Corrupt stored caps fell back to defaults
    (widening + re-enabling); they now fail closed (off, caps 0).
17. Runtime cap recheck missed the per-item ceiling (cap lowered
    after queueing still spent at the old envelope) and corrupt
    stored item caps. Both park `needs_you`, model not called.
18. A failure outside `execute_automation`'s own handling left the
    item `running` for 2h blocking the morning report while run-due
    reported it failed; claimed execution now terminalizes.
19. Running rows with NULL `started_at` never recovered.
20. Dedupe key truncation collisions; same key with a different task
    silently returned the old item (now plain refusal); concurrent
    same-key queue 500'd (now returns the winner).
21. `list_night_queue` filtered status after LIMIT, hiding queued
    items behind history; filter is in the query now.
22. Garbage `night_date` created a stored report (and telling) for a
    night that never existed; validated (422 / plain tool error).
23. Cancel race: runner claiming between read and cancel still
    reported "cancelled" and journaled a re-queue undo; now honest.
24. Morning-report telling scanned every finished night in history
    every tick, and told a report for cancelled-only nights; bounded
    to 7 days, cancelled-only nights stay silent.
25. Legacy equal quiet times held default items forever in run-due.

### Workflow / delegate / settings / surface (`2c15ff8a`, plus follow-up)
26. `bool("false")` activated workflows/automations from a weak
    model's string; `enabled` must be a real boolean.
27. Stale `next_run` survived trigger change to manual/event
    (workflow update + undo restore) and automation turn-off.
28. `get_workflow` handed definition secrets (http Authorization
    headers, api keys) to the model; now redacted, and saving a
    redacted definition back is refused so the real secret survives.
29. `run_workflow` budget gate checked only the first spend step's
    model — a local first step hid a paid second step. Any paid
    spend step reserves. Background run task kept strongly referenced
    (unreferenced tasks can be GC'd mid-run).
30. Corrupt agent `tool_names` fell back to the full default tool
    set (restricted agent silently gained every tool); fails closed
    in delegate, foreground run and dry-run preview. Empty still
    means default (creation semantics).
31. Delegated run `finally` steps were chained: one failure skipped
    close/settle/claim/context-reset. Each step is isolated now.
32. Cancel-delegation closed the row "cancelled" while the run
    outlived the bounded wait and kept spending; reports honestly.
33. Delegate goal/checklist bounds validated in the handler (pydantic
    rejection crashed the tool); agent name None guards.
34. Setting coercion stored `True` as 1 and `"nan"`/Infinity as
    numbers; refused.
35. `switch_model("auto")` was promised but unhandled (name search
    error); auto now clears the default model.
36. `open_surface` accepts dotted-id underscore spellings
    (`create_image`, `work_night`) weak models produce.
37. Delegated-run notification/telling was recorded after
    `close_run`, so a waiter seeing the terminal status could cancel
    the background task before Sangam told him (measured failing at
    base `7ac47928` in this environment:
    `test_delegate_returns_result_and_tells`). Notification now
    lands before the run closes, like the egress record. An
    unexpected failure after the delegate idempotency claim also
    leaked the claim/reservations; it now releases both. Night
    cap-lock waiters reload prefs/item inside the lock.

## Tests

New `tests/test_fix4_jarvis.py` (19 tests) covering the above, run
isolated (scratch `/dev/shm/f4jarvis`, tmp DBs).

## Remaining / not fixed here

- Night queue cap race across sessions: count-check + insert with
  caller-owned commit cannot be fully serialized in-process; dedupe
  race is handled, cap race needs a DB-level claim or commit inside
  `queue_item` (contract change, coordinator decision).
- Telling acknowledged rows are retained forever (dedupe-forever by
  design); a retention prune must not resurrect backfill tellings.
- Morning-report re-tell signature is counts-only: a detail-only
  change after ack does not re-tell (pending tellings freshen).
- File-restore payload root is still journal-supplied (secret/
  symlink/root sanity checked; a tampered row pointing inside home
  is not distinguished from a worktree root).
- Chat approval `allow_always` is per tool name: allowing one
  sensitive `set_setting` allows later sensitive keys without asking
  (stored-choice semantics, owner decision).
- Workflow create/run idempotency key reused with a different
  definition/task replays the first result (key semantics).
- `_CAP_LOCKS` in night.py grows one entry per (user, night);
  pruning safely needs waiter-aware cleanup.
- Undo of a file restore interrupted after the write but before the
  journal commit retries into the conflict guard (plain refusal,
  entry stays pending) rather than recognizing its own restore.

## Verification

- `tests/test_fix4_jarvis.py` + `test_p49_night.py` +
  `test_p49_undo_coverage.py` + `test_p50_jarvis.py` +
  `test_p51_jarvis.py`: **37 passed**.
- `test_p47_telling.py` + `test_p47_surface_settings.py` +
  `test_p47_workflow_agent.py` + `test_p48_undo_journal.py` +
  `test_p48_delegate.py` + `test_p48_night.py`: 60 passed,
  2 failed on first run — night dedupe title-cosmetic semantics
  (fixed, defect 20 narrowed to kind/task/cap) and the delegate
  notification race (defect 37, also failing at base `7ac47928`
  in this environment). Both re-run green after fixes: **62/62**.
- No push. `.venv-linux` never staged.
