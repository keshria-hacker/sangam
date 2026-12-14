# P11-AUTO-AGENT — automation + agent-live depth/reliability

Branch `p11/autoagent`, base `3dd8df8e` (incl. P11-ART/PALETTE/OFFICE/
DESIGN). Counts stay 729 / 4 / 0 — reliability/robustness batch, no
requirement rows change. Email still has NO send tool; AI-drafted
automations still never auto-activate; language held; flagged items
untouched; nothing pushed.

Failing-first: `tests/test_p11_auto_agent.py` (13 tests) was written
against the base and failed 12/13; the 13th (resume reuse) was then
strengthened with a sentinel attempts value that only checkpoint
reuse preserves. After the fixes: 13/13 passed.

## Automation reliability (workflows engine + automations)

- **Timeout honesty (headline bug)**: `str(asyncio.TimeoutError())`
  is `""`, so a timed-out step recorded `error: ""` and the run
  finalized **succeeded** with a failed step and skipped rest (the old
  timeout test only asserted `error is not None`, which `""` passes).
  `_error_text` now names step + limit ("Step 'w' timed out after
  1s."), names empty-message exception types, and scrubs
  secret-bearing error text before persistence. Applied in
  `execute_definition`, `test_single_node`, and the background
  executor crash path.
- **Partial-failure honesty**: a flow completing only via
  continue-on-error / error branches finalized plain `succeeded` and
  notified "completed successfully". It now finalizes
  `succeeded_with_errors` (error names the failed steps), notifies as
  attention ("finished with errors"), appears in briefing attention
  statuses, `RUN_STATUSES`, pause/cancel late-arrival guards, the
  frontend poll-terminal list, and shows as "finished, but some steps
  failed" in plain language.
- **Resume idempotency**: `failed_branched`/`failed_continued`
  checkpoints are terminal handled outcomes — resume now reuses them
  (outcome stays `error` so rescue gates still run) instead of
  re-executing and possibly re-applying partial side effects.
  Checkpoint persistence (`_persist`, `create_resumed_run_row`) keeps
  their outputs.
- **Credential scrubbing in history**: per-step input snapshots
  persisted run-input verbatim, including nested secret-named values.
  Snapshots now redact secret-named keys at any depth and scrub
  secret-bearing strings; execution/downstream outputs keep real
  values. (Run `input_json` itself stays verbatim — resume needs it;
  it is owner-scoped.)
- **Idempotency on re-run**: keys matched only finished runs, so a
  duplicate while running/paused/awaiting executed twice, and the
  daily cap 429'd an idempotent replay. Keys now match in-flight runs
  too (cancelled/interrupted excluded — a retry there is a genuine
  new attempt), the route checks idempotency before the daily cap,
  and the scheduler uses the due slot as its idempotency key so a
  crash/re-tick of one slot cannot execute twice.
- **Trigger edge cases**: event fingerprints included volatile
  counts/date — reading email, deleting a chat, and midnight with no
  events all fired flows. Email/chat now key on newest id only,
  calendar on today's event-id set (no date). One flow's run failure
  in `poll_event_triggers` no longer stops the others.
- **Model-run caps**: plain (no-check) agent automations ignored
  `max_model_runs`; a failed agent run did not count toward it
  (failures bypassed the cap forever), and failure history claimed
  `model_invoked` even with no model resolved. All three fixed.
- **Wait-until step depth** (merge/aggregate/file read-write already
  existed): the Wait step also takes `until` (ISO time, template
  allowed, same 60s cap; far-future refused honestly pointing at a
  schedule trigger; garbage refused at save time). Palette field
  added; catalogue stays 45 entries. Wait `seconds: true` no longer
  validates as 1.

## Agent-live / weaker-model robustness

- **Argument repair depth** (`tools/schemas.py`): argument name with
  wrong case (`Title`) is renamed instead of dropped (dropping a
  supplied required argument wasted the round); nested objects repair
  recursively; JSON-stringified arrays/objects parse; booleans accept
  0/1 and on/off; null optional arguments drop (null required and
  ambiguous values still reject honestly; `tags: null` no longer
  becomes `[None]`); enum matching ignores case and
  space/hyphen/underscore spelling ("In Progress" → `in_progress`);
  integer strings accept thousands separators. Every repair is still
  reported in the result/activity.
- **Unknown-tool recovery** (`tools/executor.py`): "create-note" /
  "Create_Note" / "creat_note" now get "Did you mean 'create_note'?
  Retry with that exact tool name." The call is **never** silently
  renamed and run — approval gates key on the exact name, so renaming
  in the executor could execute a gated delete/publish/spend the user
  never approved. Repair also now runs **before** before-hooks for
  known tools, so guards judge the arguments that will execute.
- **Approval audit**: every matrix-"ask" tool is now in
  `DEFAULT_APPROVAL_TOOLS`. `generate_image`, `render_motion_scene`
  (spend) and `diary_write` were missing, so the code-agent path
  (which narrows approval to that list) never asked for them. Undo
  coverage was already complete (P10 pin still green); no new tools,
  so the 62-tool surface, tiers, and undo specs are unchanged.

## Evidence

- New: `tests/test_p11_auto_agent.py` — **13 passed** (timeout named
  failure, partial status + notification kind, resume reuse sentinel,
  snapshot scrubbing, wait-until, idempotency-vs-cap API, fingerprint
  shape, plain-agent cap, repair ×3, unknown-tool suggestion incl.
  gated delete, approval-list completeness + no email-send tool).
- Targeted regressions, all via
  `scripts/run_isolated_tests.py --cached-embeddings
  --scratch-dir /dev/shm/p11-autoagent`:
  - `test_p9_auto_builder + test_p10_auto + test_phase3_workflows +
    test_workflow_task_controls + test_p11_palette` → **55 passed**
  - `test_p10_agent_live + test_p9_agent_live + test_permission_matrix
    + test_p7_10_programmable_automations` → **43 passed**
  - `test_agent_usage_sse + test_p3_21_pi_layering + test_p7_8_calendar
    + test_p7_9_email + test_p11_auto_agent` → **67 passed**
- `node --check` on `workflows.js` OK. Ruff: no new findings in
  touched files (schemas back below base count; test file clean).

## Honest leftovers

- Cancel/pause still take effect at the next node boundary (a 60s
  Wait or a long HTTP step is not interrupted mid-node) — recorded
  behaviour, unchanged; interrupting mid-node needs executor-level
  task cancellation with checkpoint care.
- Run `input_json` and node outputs persist verbatim (owner-scoped;
  resume/downstream need real values) — only history snapshots and
  error text are scrubbed.
- No live-provider/device legs exercised (mock/fixture evidence only,
  as before). Full suite not run — targeted only, per batch rules.
