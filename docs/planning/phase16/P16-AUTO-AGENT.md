# P16-AUTO-AGENT — corrupt state, lost events, poison rows, weak models

Base `1f35f0e8`, branch `phase16/auto-agent`. Reliability hunt over
automation + agent-live, aimed at failure modes earlier phases could
not see. Four genuine findings, each pinned failing-first in
`tests/test_p16_auto_agent.py` (5 failed / 1 passed before, all green
after). Email still has NO send tool (pinned).

## Findings and fixes

1. **Background executor died silently on corrupt state**
   (`workflows.execute_workflow_run_background`). Stored definition /
   run input / checkpoint JSON was parsed with raw `json.loads`
   before the guarded section, and a deleted workflow returned
   early — either way the run stayed `running` forever until a
   restart reconciliation, with no failure recorded. Now corrupt
   definition/input/checkpoint (or a missing workflow) finalizes the
   run as `failed` with a plain corrupt-state error, its
   `run.failed` event, and the usual notification.
2. **Event-trigger poll: starvation + lost events**
   (`workflows.poll_event_triggers`). One flow with corrupt settings
   (not an object) crashed the whole poll, starving every later
   flow; the per-flow body is now guarded and corrupt settings/nodes/
   config degrade instead of crashing. Separately, the fingerprint
   was committed before firing, so a fire that raised before any run
   row existed consumed the event silently. Now, if no run row was
   created, the previous fingerprint is restored and the next poll
   retries (at-least-once, like the automation check state); if a
   run row was created, the event stays consumed and that record is
   the history — no duplicate fire.
3. **Automation poison row** (`automations.execute_automation`). A
   stored non-string `model` in config (weak AI draft / hand edit)
   crashed with `AttributeError` before any recording, leaving the
   automation due to re-crash every scheduler tick with no run
   history. It is now treated as "no model named", so the existing
   recorded-failure path runs: run row, notification, schedule
   advances.
4. **Weak-provider garbage crashed the agent loop**
   (`code_agent.run_agent`). A response with no choices raised
   `IndexError`; list-shaped (parts) content and non-list
   `tool_calls` were unhandled. Empty choices now yield an honest
   error step and stop; parts content is joined into readable text;
   a single tool call object is wrapped.

## Honest leftovers

- A permanently corrupt event-triggered definition will retry its
  fire each poll (cheap raise, no run row, no notification spam)
  until fixed — deliberate at-least-once, matching check-state
  semantics; it no longer blocks other flows.
- Concurrent duplicate scheduler ticks across processes still rely
  on the due-slot idempotency key (check-then-insert, no unique
  constraint); single-process deployment is the supported shape.
- Live provider / real mailbox legs remain unexercised (no keys).
