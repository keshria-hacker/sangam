# P20-AUTO-AGENT — automation + agent reliability hunt (Phase 20)

Branch `phase20/auto`, base `2acee703`. Counts unchanged: 729 / 4 / 0
(verified from FEATURE_TRACEABILITY.json). Language held, flagged
decisions untouched, no push/packaging/white-box/black-box. No new
routes/tools/tables. Email still has NO agent send tool (pinned in
the new suite); AI-drafted automations still never auto-activate;
delete / publish / spend still wait for approval. P18/P19 records
were read first; nothing below repeats their fixes (idempotency
index, stored deny, duplicate call ids, ok=False, journal reuse,
huge/deep arguments, empty chat automation, notify-off).

Failing-first: `tests/test_p20_auto_agent.py` (13 tests; 11 failed
pre-fix, the email guard passed, and the create-automation shape
test initially passed for the wrong reason — no owner set — so it
was strengthened with an owner before the fix).

## Findings fixed

- **Cron star-step day fields fired on unnamed days.** `*/1`/`*/2`
  in day-of-month/day-of-week counted as restricted, so the
  dom/dow OR rule made `0 0 */1 * 1` fire every day instead of
  Mondays. Fields starting with `*` now carry the standard cron
  star flag (AND semantics); genuinely restricted fields keep OR.
- **Cron validation crashed on garbage.** A 5,000-digit field hit
  Python's int-conversion limit and non-ASCII digits (`²`) passed
  `isdigit()` then crashed `int()`; a list trigger/action crashed
  set membership. All refuse as plain invalid input now. Cron
  numeric tokens are short ASCII digits; surrounding whitespace on
  a trigger (`" hourly "`) schedules instead of failing.
- **Non-finite check thresholds/values compared silently.** A
  threshold of NaN/infinity validated and then never/always fired;
  an observed `nan`/`inf`/`1e999` value did the same. Thresholds
  must be finite at save time; a non-finite observed value or
  threshold is an honest recorded check failure. A `contains`
  threshold of `0` was refused as empty text — it now looks for
  "0". `_coerce_scalar` no longer invents non-finite numbers from
  `"nan"`/`"inf"`/`"1e999"`/huge-int text in workflow conditions.
- **`{"ok": true, "error": null}` counted as failure.** Only a
  truthy error value is a handler error now (matching the undo
  descriptor); a non-text error value is stringified (bounded)
  instead of crashing ToolResult construction into a misleading
  "execution failed".
- **Same-file mutation locks keyed by raw spelling.** `a.txt`,
  `./a.txt` and `sub/../a.txt` held different locks and wrote in
  parallel, despite the module docstring claiming resolved-path
  serialisation. Locks now key by the resolved file under the same
  root the handlers use (per-run tool root, else workspace root),
  so isolated runs writing the same relative path do not serialise
  against each other. One neighbour pin updated to the resolved key.
- **Planned-call weak shapes crashed.** `reads` as one string was
  read per character, arguments as a JSON string and bare-string
  entries crashed with AttributeError/TypeError. Reads-as-string
  and JSON-string arguments now run; unusable shapes refuse with
  the planner's plain ValueError. Same normalisation in
  `plan_tool_calls`; a malformed entry in `independent_calls` is
  treated as blocked, never proceeds and never crashes.
- **Workflow code expression semantics/bounds.** `and`/`or`
  evaluated eagerly (`False and missing` raised) and returned a
  bool instead of the operand value; now Python short-circuit.
  `"%10000000d" % 1` (and precision/star-width forms) allocated
  padding before any cap — format width/precision/result are
  bounded like concatenation/repetition. Division by zero, missing
  key, unhashable dict key and friends now raise WorkflowError per
  the documented contract instead of raw exceptions.
- **Deferred approval approved on `"false"`.** Any truthy value
  approved a risky call; a decision must now be a real boolean or
  it is refused and the call stays pending. The tray args preview
  redacts secret-looking values (password/token/api_key/…) while
  keeping the rest readable for judging the call.
- **Non-text chat automation delivered a Python repr.** A message
  stored as a dict was delivered as `"{'text': 'hello'}"` in a chat
  recorded "completed". The first text message/task value wins; a
  present-but-non-text value with no text fallback is a recorded
  failure. Briefing `include="tasks"` iterated per character and
  silently delivered default sections; one named section is now
  that section, unusable shapes keep the default. The
  `create_automation` handler refuses non-text name/trigger/task/
  action with a correctable error instead of crashing on `.strip()`,
  and stores the trigger stripped.

## Evidence

- New file: 13 passed (in the neighbour run below; the one initial
  failure was a wrong expected date in the test — Jan 4 is an even
  day, the next odd Monday is Jan 11 — corrected, code was right).
- Neighbours: P17+P18+P19 auto/agent + deep-agent-core +
  batch3 nodes + batch10 skills + P3-69 cron + P7-10 programmable
  automations + new file: **133 passed**.
- Agent behaviour cluster + P9/P10 agent-live + P4-B2 + new file:
  75 passed, 2 failed — both in `test_p4_b2_backend_p2.py` memory/
  recall tests (`test_live_recall_bench_contract` 0/12 with vector
  ranks unavailable, `test_apply_ops_delete_prunes_entity_links`),
  in code this batch does not touch; the file's code-node cap tests
  passed. Not claimed green; likely the isolated fixture's missing
  embeddings/external-connection block, left for the coordinator's
  reconciled run to confirm.
- Ruff: new test file clean; touched backend files carry the
  pre-existing backlog (new lines carry noqa where the refusal-type
  / lazy-import patterns are deliberate).

## Honest leftovers

- Mutation-lock table grows by one entry per distinct file ever
  written in a process (pre-existing); pruning safely needs waiter
  tracking, not attempted here.
- Live legs unexercised (no keys/devices): real provider tool-call
  shapes, real concurrent HTTP clients, paired-device approval.
- Sync tool handlers run in a thread pool: a timeout reports the
  call timed out while the thread may still apply its effect
  (carried from P19; read-only retries only).
