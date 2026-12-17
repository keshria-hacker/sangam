# P48-DELEGATE — agents delegable from chat/voice

**Date:** 2026-12-17 · **Branch:** `p48-delegate` from `f2efba2e`
(Phase 47 complete, 729/4/0, 78 tools)
**Requirement:** requirements build order #2 still-open item —
"agents delegable from chat/voice as a first-class flow"
(`docs/planning/requirements/README.md`).
**Gates honoured:** no push, no packaging, flagged items untouched,
language held, no keys, email never auto-sends (no send path added),
AI automations never auto-activate (untouched), approval on
delete/publish/spend (delegation = spend, gated).

## What already existed (inspected first, not duplicated)

The HTTP delegate path (`POST /agents/{id}/delegate`, P8/P30/P32)
already had the hard parts: background run, durable `AgentRun`
record (kind `delegated`), exactly-once idempotency claim, budget
reserve in agent+global scopes, diary, notification. Crew
(`crew.py`, code worktrees) is a different flow and was left alone.
`list_agents_skills` listed agents+skills but nothing could hand a
task to an agent from chat/voice. Gaps closed, no second engine:

1. **No chat/voice tools** → four tools over the same path.
2. **Completion never told him** — the notification kind
   `delegated_run` was not in the telling map.
3. **Cancel only marked the row** — the background loop kept
   spending; `/runs/{id}/cancel` never touched the live task.
4. **Local/free models could be cap-refused** on this path (token
   axis reserve), against the P38/P42 no-money rule.
5. **Budget estimates were unknown for `provider::model` ids** —
   `worst_case_estimate` priced the full id, the table keys the
   part after `::`; per-run caps could never refuse early.
6. **No per-delegation budget cap**, no name resolution, no
   nesting guard, terse no-model refusal.

## What landed

Four tools (78 → **82**), in `tools/feature_tools.py`, one registry
for chat and voice (voice = full chat registry by construction):

| Tool | Tier | Chat gate | Behaviour |
|---|---|---|---|
| `list_agents` | allow | no | Saved specialists: name, purpose, model, tools, step/cost caps; optional query. Empty = plain "create one in Work > Agents". |
| `delegate_to_agent` | ask | **yes** (spend; voice tap-only) | Named specialist by id / exact name / unique partial name (ambiguous = question back, never a guess), task + optional goal/checklist/model override/`max_cost_usd`/`idempotency_key`/`wait_seconds` (default 20, max 120). Bounded wait returns the real result; slower = honest "running", telling on completion, `get_delegation` fetches it. |
| `get_delegation` | allow | no | One run's status + answer (secret-scrubbed) + step trail, optional bounded wait; no id = recent list. |
| `cancel_delegation` | ask | no (stopping never waits; spoken "stop it" works) | Cancels the live task for real; row-only close only after restart. Already-terminal = plain error. |

Standing rules enforced in code, not prompt advice:

- **Approval on spend.** Ask-tier (matrix + `DEFAULT_APPROVAL_TOOLS`),
  chat-gated, voice-sensitive (tap Allow). Denial starts nothing
  (tested through the real `_chat_approval` tray).
- **Exactly-once.** Idempotency key → existing durable claim;
  replay returns the original run `deduplicated: true`, spent once.
  Identical calls in one model batch deduplicated by the executor.
  Pre-effect refusals (budget/no-model) release the claim, so the
  same key retries for real.
- **Budgets.** Existing agent+global reserve before start, settled
  with actual usage. `max_cost_usd` only tightens the agent's own
  `cost_budget`; worst-case estimate over the effective cap refuses
  before anything starts with plain words. **Local/free models
  reserve nothing and are never cap-refused** (crossed global
  hard-stop tested). Unknown price stays unknown — the loop's
  `max_cost_usd` still bounds the run.
- **No fake success.** No model → plain refusal with the next step
  ("Connect a model or start a local one in Settings > Models"),
  no run row. Running delegations report `result: null`.
- **Two-way telling.** Outcome kinds
  `delegated_run_completed/_cancelled/_failed` mapped in
  `telling.NOTIFICATION_TELLING`: done/cancelled = quiet info,
  failed = needs-you (quiet-hours/dedupe rules inherited).
- **Visible record + undo.** Durable run in Work > Activity;
  activity lines + result cards (Open → Agents/Activity); Undo on
  a delegation POSTs the real cancel route (single-id restore in
  `tools/undo.py`); cancel itself labelled cannot-undo.
- **Owner-scoped everywhere**; another account's agents/runs are
  invisible/not-found. No owner → honest refusal.
- **No delegation chains.** `auth.delegation_depth`: a delegated
  agent runs as the owner at depth 1 and `delegate_to_agent`
  refuses there plainly. (Also fixes owner context for tools a
  delegated agent calls when started outside a request.)
- **Weak/local-model friendly.** Small strict schemas, shape-slip
  repair (`agent: {name:…}`, checklist as one string), plain
  teachable errors, deterministic pre-routing keywords + list
  companions (`delegate→list_agents`, `cancel→get_delegation`),
  5 tool-necessity eval cases (100 → 105).
- **Wiring complete:** `CHAT_AGENT_TOOLS` (agent mode too),
  capability manifest (`work.agents`/`work.activity`, drift-pinned),
  result schemas, tool audit, plain tool names, frontend cards.
  Tool-count pins rolled 78 → 82 in the nine pinning suites.

## Honest status / leftovers

- Build-order #2's delegation item is **landed in code**; the
  undo-journal item in the same bullet is a different batch.
- **Not proven live**: no frontier model, no live mini local model
  (qwen2.5:0.5b-shaped calls simulated: weak shapes + executor),
  no real voice session, not on the owner's laptop/phone. Mock
  model only. Owner retest after a push he instructs is the proof.
- A delegated agent whose tools need approval waits in the tray
  while the chat turn's bounded wait expires — the delegation
  reports "running" and telling still fires; there is no
  in-chat "agent is waiting for your approval" line yet beyond
  the existing approval strip/telling.
- Exactly-once needs the model to pass/reuse a key (workflow-tool
  precedent); without one, batch dedupe + the approval gate are
  the guards. A derived key was rejected: it would block a legit
  repeat of the same task for the 7-day claim retention.
- Cancel after a server restart closes the row only (no live task
  exists to stop — the run died with the process; reconciliation
  owns the rest).
- Counts to roll at merge/docs consolidation: tools 78 → 82,
  necessity cases 100 → 105, test files +1. Central docs
  (RESUME/CODEX/CHANGELOG/ARCHITECTURE/README) deliberately
  untouched for parallel Phase 48 merges.

## Verification (isolated runner, `--scratch-dir /dev/shm/p48del`)

- `tests/test_p48_delegate.py` — **16 passed**: registration/
  tiers/gates/voice/manifest/undo, pre-routing, list + name
  resolution (ambiguous/unknown/none), result returned + run
  record + notification + telling, exactly-once, background →
  get/list, failure telling needs-you, cancel stops live work
  (tool and `/runs/{id}/cancel` route), no-model refusal,
  budget-cap refusal + claim release, local/free never refused
  under a crossed global cap, owner scoping, depth guard + weak
  shapes, approval denial prevents delegation, executor
  mini-model call with undo descriptor.
- Neighbours passed: p47 workflow/voice/telling/surface +
  permission matrix + result schemas + capability orchestration
  (129 + necessity after pin roll), necessity + p10/p16/p17 (39),
  p32 delegate/idempotency + agents + p9 (in the 55-passed run),
  p3_21 + p3_59 + p3_3 guardrails (168).
- Ruff: new test file clean; JS `node --check` clean. New backend
  regions carry only the house lazy-import categories siblings have.
- Note: `/dev/shm` was contended by parallel Phase 48 batches
  (two suite copies died with ENOSPC mid-copy); rerun clean.
