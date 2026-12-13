# P14-AUTO-AGENT — automation + agent-live reliability depth (Phase 14)

Branch `p14-auto-agent`, base `0f97c889` (Phase 13 complete).
Counts unchanged: 729/4/0. No push, no packaging, language held,
flagged decisions untouched, email still has NO send tool.
Shape unchanged: 45 automation step types / 46-entry catalogue,
62 agent tools (no catalogue/pin changes needed).

## Method

Read the P11/P12/P13 auto-agent records and tests first (timeout
honesty, partial-failure finalisation, checkpoint resume, pause/
cancel mid-step, trigger dedupe, missed-run honesty, sub-workflow
step, repair wrappers/null-strings/minItems, approval/undo pins) and
hunted only what those batches did not cover: resume semantics after
an edit, retry side-effect honesty, and remaining weaker-model
argument shapes. Failing-first tests in
`tests/test_p14_auto_agent.py` (9 tests): pre-fix 6 failed / 3 passed
(the 3 passes pin behaviour that must not change: legacy
fingerprint-less checkpoints still reuse, pure-step retries get no
duplicate alarm, no email send tool).

## Findings fixed

### Resume after edit silently reused stale results

`execute_definition` reused every checkpoint node recorded
`succeeded`/`failed_branched`/`failed_continued` without checking
the recorded fingerprint against the step as now written. Editing a
step after pausing/failing, then resuming, passed off the old output
as the edited step's result — and downstream steps that had consumed
the old output were reused too, so history showed results for steps
that, as written, never ran. `plan_partial_rerun` already compared
fingerprints; the resume path never did.

- New `_stale_checkpoint_nodes`: a checkpoint node whose fingerprint
  mismatches the current step is *changed*; it plus everything
  downstream (wires + `{{nodes.x}}` template refs) is *stale* and
  re-runs on resume, with a plain-language `checkpoint_note` in its
  history record ("This step changed since the checkpoint…" /
  "An earlier step changed since the checkpoint…"). Stale outputs
  are dropped up front, so a changed step that is skipped this time
  (run_if/branch) leaves downstream seeing "nothing", never the
  pre-edit value.
- Decision (recorded): a checkpoint entry with **no** fingerprint
  (pre-fingerprint runs, older branched failures) cannot prove a
  change, so it keeps the long-standing reuse behaviour — never a
  surprise re-run of a step that may have applied a side effect.
  Branched/continued/failed results now record their fingerprint,
  so "same step, handled failure" vs "step fixed since, re-run" is
  distinguishable from this batch on.
- `create_resumed_run_row`'s `run.resumed` event no longer claims
  reuse for changed checkpoint nodes; it counts only truly reused
  nodes and names how many changed nodes will run again.

### Retried side-effect steps hid possible duplicates

A step with `retries` whose type may already have applied its effect
before failing (note/calendar/task create, email, file append/write,
http, notify, llm/agent/skill, sub-workflow — the existing
`MAY_HAVE_APPLIED_NODE_TYPES` set) finished with a clean-looking
success/failure and no hint the effect might now exist twice. The
result now carries a plain note when attempts > 1 for those types.
Pure steps (text/code/…) get no alarm. Retries themselves are the
author's explicit choice and are unchanged.

### Weaker-model repair: three unambiguous shapes still dropped

- Wrapper holding a JSON **string**: `{"arguments": "{...}"}` now
  unwraps like the object form (only when it parses to an object;
  otherwise it drops and validation rejects honestly, as before).
- JSON-stringified lists/objects with **trailing commas**
  (`["a",]`, `{"count": 3,}`) or **single quotes / Python literals**
  (`['a']`, `{'count': '3'}`) now parse via `_parse_jsonish`
  (strict JSON first; trailing-comma retry; `ast.literal_eval`
  literals-only fallback, length-capped). Plain strings are still
  wrapped, never comma-split.
- **Namespaced tool names** (`functions.create_note`,
  `tools.delete_note`) now get the exact-name suggestion to retry
  with. Still never renamed-and-run: approval gates key on the exact
  name (the P11 law).

## Evidence

- Failing-first: `tests/test_p14_auto_agent.py` 6 failed / 3 passed
  pre-fix; 9/9 passed post-fix.
- Adjacent regression: P11+P12+P13 auto-agent, P9/P10 agent-live,
  phase3 workflows, workflow task controls, P7-10 programmable
  automations, P3-29 automation integrations — 103 passed, 0 failed
  (isolated runner, `--cached-embeddings`).
- Ruff: no new errors in the three touched backend files
  (now == base per file); new test file clean.
- No frontend touched; no new routes/tables/step types/tools, so
  ARCHITECTURE shape numbers are unchanged.

## Honest leftovers

- Fingerprint-less legacy checkpoints still reuse after an edit
  (deliberate, above); only checkpoints written from this batch on
  are fully edit-aware for branched/continued failures.
- Retry duplication is *labelled*, not prevented: exactly-once for
  arbitrary saving/sending steps would need per-step idempotency
  keys in every target surface — recorded, not claimed.
- Live legs still unexercised (real providers/phone/mailbox); the
  4 Partials stay Partial.
