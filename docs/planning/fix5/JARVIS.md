# FIX5-JARVIS — fix-and-perfect round 5, Jarvis hunt (2026-12-18)

Phases stopped, no new features/tools/functions/settings (tools stay
94), counts 729/4/0, no push, flagged untouched, language held, no
API keys. Base `9dd53e38`, branch `fix5-jarvis`, not merged.
Hunt: agent tools correctness/undo/approval/exactly-once/budget,
open_surface, workflows-from-prompt, telling engine, night queue,
delegate, instant commands, settings operable safety, capability
manifest drift, voice=text tools parity.

## Numbered defects fixed

Approval / exactly-once / budget:

1. Sensitive `set_setting` slipped the chat Allow gate when a weak
   model spelled the argument `Key`/`key_` (executor repair ran
   after the gate). Gate now judges every repaired spelling.
2. Destructive-bash blacklist missed `rm -fr /`, `rm -r -f /`,
   `rm --recursive --force /`, `rm -rf /home/user`, `$HOME/*`, and
   `chmod -R 777 /` (`\b/\b` can never match); `> /dev/null` and
   `git push --force-with-lease` were false-positive denied;
   config denylist missed `src\.eslintrc.json` / `.ESLintrc.json`.
3. A tool absent from the permission matrix (dynamic
   MCP/connector/OpenAPI) was allowed as "read-only by default".
   Unknown tools now ask.
4. Identical spend/publish/queue/run calls in one model batch were
   not deduped: `generate_image`, `render_motion_scene`,
   `speak_text`, `edit_photo`, `publish_artifact`,
   `queue_for_night`, `run_automation_now`, `test_workflow_node`,
   and `undo_action` (second identical no-id undo undid the NEXT
   action).
5. Executor 30 s timeout killed tools whose declared bound is
   longer (delegate/get wait 120 s, `wait_timer` 300 s,
   `run_bash`/`execute_code` timeout) — a delegate retry could
   spend twice. Declared bound honoured, capped 330 s.
6. Stop/cancel left `run_bash`/`execute_code` child processes
   running; `run_bash` timeout kill never waited.
7. `publish_artifact` `expires_in_hours=0` meant never expires
   while the tool promises an expiring link. Refused; schema
   minimum 1.
8. `speak_text` silently cut text at 4,000 chars; speech stopped
   mid-sentence. Over-long text refused plainly.
9. Workflow `ai_assist` sent the raw definition (http
   Authorization / api keys in step config) to the model, while
   `get_workflow` redacts it. Prompt scrubbed; edit-from-
   description on a secret-holding workflow refuses plainly
   instead of leaking or overwriting with placeholders.
10. `test_workflow_node` said "nothing was saved" for write steps
    (note_create, file_write, email_draft, http_request…) that do
    save/send. Note now honest per step type.
11. Workflow idempotency scopes for update/edit/test did not
    include the workflow/node id — same key on a different
    workflow replayed the first result. Scopes now target-bound.
12. Batch `BaseException` results were appended as the result
    object, crashing the provider loop reading `.content`.

Tools correctness / undo:

13. `edit_file` empty `old_text` prepended `new_text` at file top
    (`"" in content`, `replace("", x, 1)`). Refused; same-text
    edit and same-content `write_file` are changed=False no-ops.
14. `read_file` read secret-shaped workspace files (`.env`, keys)
    whole and any file unbounded. Secret files refused (examples
    allowed), 200k cap with `truncated` flag.
15. `list_files` pattern `../*` escaped and crashed on
    `relative_to`; `**/*` enumerated unbounded. Contained, 500 cap.
16. `generate_image` sync engine call blocked the event loop for
    the whole generation. Now in a thread.
17. Schema validator: truthy `additionalProperties` schema never
    validated nested values (`{"budget": "false"}` passed); enum
    only enforced for strings; type lists unhandled.
18. Search `%`/`_` were LIKE wildcards in `search_chats`,
    `list_notes`, `email_list_messages` — searching "%" returned
    every row. Escaped literal search.
19. `list_agents` query filtered after LIMIT (matching older agent
    hidden, note falsely "no saved agents"); corrupt `tool_names`
    displayed as no tools; $0 cap displayed as unlimited.
20. No-op mutations journaled (retention prunes real undo entries
    sooner) and reset schedules: `update_note`, `update_artifact`
    (duplicate version), `update_task_status`,
    `calendar_update_event`, `set_automation_enabled` /
    `set_workflow_enabled` same-state (next_run recompute could
    skip an imminent run), `update_automation` name/task-only and
    `update_workflow` name/definition-only next_run resets,
    disabled automation stale next_run, no-op workflow edit.
21. Delete notes promised "Undo can bring it back" even when no
    journal copy was kept (`delete_automation`,
    `delete_life_entry`, `calendar_delete_event`).
22. `queue_for_night` reported a deduped existing item as freshly
    queued whatever its status; `list_night_queue` garbage date
    read as an empty queue. Both honest now.
23. `_cap`/email limit `int(inf)` OverflowError uncaught.
24. Undo descriptor ids with surrounding spaces built broken
    routes. Stripped.
25. Delegate cancel only closed running/interrupted rows; other
    open states reported stopped but stayed open.

Surface / instant / settings / voice / manifest:

26. `resolve_surface("create_image tab")` / `"create image tab"`
    failed; frontend mirror lacked the dotted-underscore spelling
    entirely (drift). Both fixed.
27. `resolve_setting_key("lan_enabled")` / `"LAN enabled"` missed
    `LAN_ENABLED`.
28. "show me the calendar" / "open up image" fell through to the
    model. Open grammar (backend + frontend mirror) accepts them.
29. Instant reminder "today at 9 am" said at noon created a
    past-due reminder. Rolls to tomorrow like `next_at`.
Telling / night:

30. Telling collect used base `starts_at` only — a recurring
    series never told for today's occurrence; its telling also
    resolved itself stale (occurrence ≠ series start). Occurrences
    expanded; stale check occurrence-aware.
31. Reminder dedupe key was date-only: acked reminder rescheduled
    later the same day never re-told. Exact due instant keyed
    (old date keys still parse for stale-close).
32. One corrupt telling-prefs field re-enabled telling and every
    source even when switched off. Explicit off switches salvaged.
33. Night explicit `run_after` in the past ran at the next tick
    (daytime, inside a night approval); far-future parked work
    under a distant night. Past refused, 7-day bound.
34. Night dedupe silently returned the existing item when model
    or start differed (different spend/time). Refused like
    task/cap mismatch.
35. Morning report crashed on a junk/None stored cap.
36. Workflow snapshot retention kept 49 not 50 and same-instant
    ordering could delete the snapshot just taken.

## Tests

- New `tests/test_fix5_jarvis.py`: 20 tests (approval patterns,
  unknown-tool ask, repaired-arg gate, voice sensitive, dedupe
  set, declared-wait timeout, schema validator, file tools,
  publish/speak refusals, surface/setting spellings, frontend
  mirror, instant reminder, undo descriptor, no-op note journal,
  literal search, list-agents, night bounds/dedupe, telling
  prefs/recurring/reminder, ai_assist secret scrub).
- Baseline `tests/test_fix4_jarvis.py` 19 passed before changes.
- Neighbours: test_fix4_jarvis + test_p47_voice +
  test_p47_surface_settings 57 passed / 4 failed first run — the
  4 pinned deliberate contracts (voice ordinary file-write
  approval, switch-auto no-models refusal) or an equal-to-now
  night start; those two changes were reverted / bounded and the
  4 plus all 20 new tests then passed (24 passed).

## Honest remaining

- Round-4 remaining items still stand where not listed above
  (night cap race across sessions, acked telling retention,
  morning-report signature counts-only, file-restore root trust,
  chat `allow_always` per tool name, `_CAP_LOCKS` growth,
  interrupted file-restore conflict retry).
- Chat approval gate still does not gate shell/code/file/git
  tools in typed chat, and voice spoken-yes may approve ordinary
  file writes (deliberate ordinary-write contract pinned by
  existing tests). Changing that contract is an owner decision,
  not a defect fix. `switch_model("auto")` with no model
  connected likewise keeps its pinned refusal.
- `run_workflow` budget estimate counts spend step types; an
  agent/sub-workflow step can still spend more than one call's
  estimate inside its own caps.
- Local green tests do not prove the owner's laptop/phone
  experience; retest after a push he instructs is the real proof.
  No zero-defect claim.
