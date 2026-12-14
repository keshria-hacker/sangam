# P19-PLAN — chat Agent "Plan first" (2026-12-14)

Branch `phase19/plan`, base `cf2ca44a` (Phase 18 COMPLETE).
Counts stay 729/4/0; i18n held; flagged untouched; local only, no push.

## Audit (what already existed)

- Code Agent plan mode (P8-CODE-1) explores read-only, ends with a
  written plan; P17-PLAN made it annotatable (edit/comment/skip,
  exactly-once decide from the recorded run, credit A128).
- Research plan review (P18-PLAN): reviewed searches are authoritative
  at run time; reject blocks the run.
- Lifecycle plan stage (P18-PLAN): steps decided at the build gate.
- Chat Agent (`POST /api/agent/run`, `run_agent` loop): no plan mode.
  Writes ask per-tool through the risk-tier policy — but a stored
  `allow_always` choice, or the sheer sequence of individually-fine
  calls, means the user never sees the whole shape of the work before
  it starts. Phase 18 deferred inventing one as a chat-flow change.

## Decision

Implement it, opt-in, as **Plan first** — the largest safe slice is
the full preferred outcome, because the loop already has every seam
needed (approval gates, plan parser/annotation, run recording):

- Mode popover checkbox "Plan first" (plain language: "In Agent mode,
  show the steps for your approval before changing anything").
  Session state like the mode itself; off by default; Agent mode only.
- `plan_first: true` on `POST /api/agent/run` → `run_agent(...,
  plan_first=True)`. The planning call is offered **no tools at all**
  (stronger than read-only exploration: nothing runs, reads or
  writes, before approval; email reads are ask-tier sensitive too).
  A standalone planning prompt (not the chat system prompt, which
  teaches the tool-fallback directive) asks for `## Plan` + numbered
  plain-language steps, naming the tools available after approval.
- The run yields a `plan` step and waits on an owner-scoped gate
  (default 600 s, clamped ≤1800 s — reviewing takes longer than a
  tool approval). Chat renders the review card (shared `ca-plan-*`
  styles): edit / note / skip per step, "Approve and start" /
  "Approve with changes and start" / "Reject plan", all-skipped and
  empty-step guards up front, live-region status.
- `POST /api/agent/plan/decide` validates annotations against the
  steps recorded on the gate (never client-supplied steps), exactly
  once; other account / unknown / already decided = uniform 404;
  invalid annotations = 422 with the plan left open to fix and retry.
  Decision audited (`code_agent.plan_decision`, status only).
- Approved annotations become authoritative direction in the loop
  (edited steps + guidance + skipped as do-not-do, via the existing
  `apply_annotations`), with an explicit note that plan approval
  pre-approves no tool call — **per-tool approval is unchanged**.
  The plain approve/deny path (approvals inbox) also resolves a plan
  gate: approve = as proposed, deny = rejected.
- Honest failure, nothing done, never silently unplanned:
  unparseable plan (weak model), model trying to call a tool during
  planning, cut-off/filtered plan reply, provider error, rejection,
  review timeout (card expires in the UI). Non-tool models are still
  refused up front by the existing capability gate when tools are
  requested.
- Visible activity: thought line, plan card, `plan_decision` step;
  both checkpointed into the durable run record. Plan-call usage is
  metered like any other call.

Trade-off recorded: the plan is made from the request alone, without
read-only exploration first (unlike Code Agent plan mode). That is
deliberate for chat: stronger no-touch guarantee, one bounded extra
model call, and a text-only-capable planning step; the user edits the
steps, and execution can still read before writing. If exploration
before planning is wanted later, it is an additive variant.

No new reference source taken: mechanism is Sangam's own P17/P18 plan
annotation (credit A128 already recorded); no branding.

## Shape

Routes 1,323 → 1,324 (+1 decide; §13.2 row + drift pin updated),
test files 461 → 462, tables/Alembic/tools/settings/JS modules
unchanged (155), first-load 453,332 → 453,733 B gz (plan card lives
in lazy `agent_mode.js`; budget <455,000 holds).

## Verification

Failing-first `tests/test_p19_plan.py` (8 tests): approve-with-changes
then per-tool approval still asked (plan before any tool, planning
call offered no tools, edited step + guidance + do-not-do in
execution direction), reject executes nothing (no second model
call), unparseable plan fails honestly, model acting first refused,
owner-scope + bad-annotations-leave-gate-open + exactly-once,
timeout does nothing and expires the card, route default off,
frontend surface labels. 8 passed.
Neighbours: P17+P18 plan + drift + permission matrix 31 passed /
1 drift-pin failure (fixed: pin 1324); re-run P19 + drift +
P18 auto-agent 24 passed. Frontend modules 155/155 parse+link;
`node --check` clean on touched JS; design-slop 0 FAIL / 1 WARN
(known deliberate); ruff touched files 199 = base (new test file
clean).

Honest leftovers: no live-model/browser probe (mock/fixture evidence
only); Plan first choice is session state, not a saved setting;
plan made without prior exploration (decision above); approvals
inbox can approve/reject a plan but not annotate it (chat card does).
