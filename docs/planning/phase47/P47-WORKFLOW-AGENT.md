# P47-WORKFLOW-AGENT — workflow graph tools for the agent

**Date:** 2026-12-17 · **Branch:** `p47-workflow-agent` from `db5f70f8`
(Phase 46 complete, 1,770 commits, 729/4/0) · **Commit:** `7d965214`
**Requirement:** REQ-C (`docs/planning/requirements/REQ-C-AGENTS-AUDIT.md`)
§6 worst gap #1, §8 LLD, §10 P0 — "workflow create/edit/run tools".
**Gates honoured:** no push, no packaging, flagged items untouched,
language held, no API keys asked/recorded (webhook token/secret are
never returned to the model).

## What landed

Seven agent tools over the existing 46-step automation graph
(tool count 65 → 72), in `mainfiles/backend/tools/feature_tools.py`:

| Tool | Tier | Chat approval | Behaviour |
|---|---|---|---|
| `get_workflow` | allow | no | Read one workflow: steps, trigger, on/off, full definition. |
| `create_workflow` | ask | no (draft) | Definition **or** plain-words description (drafted via existing `ai_assist`). **Always saved off**, `enabled=true` ignored and said so. |
| `update_workflow` | ask | **yes** | Full new definition **or** description of the change (`ai_assist` edit). On/off state never flips. Previous version snapshotted; result carries diff + previous version. |
| `set_workflow_enabled` | ask | **yes** | The only activation path. Approval denial leaves it off (tested). |
| `delete_workflow` | ask | **yes** | Permanent, labelled cannot-undo. |
| `run_workflow` | ask | **yes** | Runs once (even while off; does not activate). Background execution, bounded wait so fast runs report their real outcome, slow runs honestly report "running". |
| `test_workflow_node` | ask | **yes** | One saved step (`workflow_id`+`node_id`) or a node object, sample input/outputs, saves nothing. Step runs for real, so it is gated like spend. |

Standing rules enforced in handlers, not prompt advice:

- **Draft-first, never auto-activate.** Create forces `enabled=false`;
  update never touches `enabled`; only the separately-approved
  `set_workflow_enabled` activates. This extends the existing
  AI-drafted-automation rule to the workflow graph.
- **Approval on activate/delete/spend** (plus edit/run/test, which can
  change a live flow or send): ask-tier in `permission_policy`
  (matrix + `DEFAULT_APPROVAL_TOOLS`) and chat-gated in
  `providers.CHAT_APPROVAL_TOOLS`. Ordinary draft creation and reads
  run live and visibly with undo, like `create_automation`.
- **Exactly-once + budget reserve where spend.** Description
  draft/edit and keyed create/update/test go through
  `single_call_once.run_single_call_once` (reserve worst case first —
  a refusal burns no intent — claim, replay stored result).
  `run_workflow` uses the workflow-run idempotency key (existing
  partial-unique index + daily-cap atomic claim) and reserves the
  worst case when the graph has spend steps
  (llm/agent/skill/image_generate/voice_speak/sub-workflow), settled
  at zero after start (usage is not reported back; the gate bounds
  the start — the P38 precedent). Local/free models are never
  cap-refused, so the no-money path stays open. Identical
  create/update/run calls inside one model batch are deduplicated by
  the executor.
- **Undo.** Create → Undo deletes the draft. Update → Undo is a real
  button now: the descriptor carries the version-restore route and
  the chat card POSTs it (previous definition restored, tested
  end-to-end). Set-enabled → plain "turn it back" note.
  Delete/run/test → honest cannot-undo reasons.
- **Visible activity + result card.** Plain-language activity lines
  and result cards in `message_view.js`, opening `work.workflows`;
  plain tool names in `utils.js` for approval prompts. The REQ-C
  §2.3 wrong-target defect is fixed for automations too: automation
  cards now open `work.automations`, not `work.agents`.
- **Weak/local-model friendly.** Small strict schemas
  (`additionalProperties: false`), the canvas drafting shape-slip
  repair extracted to `workflows.normalize_draft_definition` and
  shared (steps/connections, id-keyed nodes, edge pairs incl.
  numeric endpoints, source/target, numeric ids, cased/hyphenated
  types, config-as-string, wrapped/string definitions), then
  `validate_definition` decides; errors teach the retry and save
  nothing. Deterministic pre-routing in `capability_orchestration`
  (keywords + verb/adjective/workflow patterns + list companion for
  ids) so "make a workflow…", "run my morning workflow", "turn on
  my workflow", "test this step" offer exactly the right tools;
  six tool-necessity eval cases added (94 → 100).
- **Owner-scoped everywhere**; another account's workflow is
  "not found". No owner → honest refusal. Concurrent edit loses
  with a plain retry message (conditional update, route precedent).

## Honest status vs REQ-C

- §4 row 3 (Work · Workflows) moves **Partial → Have** for the tool
  path: create/save/edit/run/test-node from a prompt, visibly, with
  approval and undo. §4 row 10 (Automations) improves (card target
  fixed) but edit/run-now/history for simple automations are still
  not tools — unchanged Partial.
- §9 acceptance example ("Make a workflow: every weekday 8am,
  summarise my calendar and email, draft — don't turn it on") is
  covered by tests at the handler/executor level with a mocked
  drafting model: draft graph saved, off, undo removes it. **Not**
  yet proven with a live frontier model, a live mini local model
  (qwen2.5:0.5b-shaped calls are simulated: weak shapes + executor
  repair), voice, or on the owner's laptop/phone. Those remain the
  real proof, per standing rules.
- Still open from REQ-C (not this batch): `open_surface`/operate-in-
  place (the card Open button is still user-clicked), voice tools =
  text tools, proactive telling, settings/model operable, agents
  delegation, undo journal for file writes, replay/partial-rerun
  tools, run-history/cancel tools (Activity), sub-workflow-as-tool.
- A run that outlives the bounded wait reports "running" in the
  card; completion telling is the proactive-engine batch, not this
  one. `test_workflow_node` is approval-gated even for pure steps
  because the chat gate cannot see the step type — safe, slightly
  heavy; revisit if the gate learns argument-aware rules.
- Counts to roll at merge/docs consolidation: tools 65 → 72
  (test pins already rolled in this branch), test files +1
  (`tests/test_p47_workflow_agent.py`, 16 tests). RESUME/CODEX/
  CHANGELOG/ARCHITECTURE heads deliberately untouched here so
  parallel Phase 47 batches merge cleanly; coordinator rolls them.

## Verification (isolated runner, `--scratch-dir /dev/shm/p47wf`)

- `tests/test_p47_workflow_agent.py` — **16 passed**: registration/
  tiers/gates/undo/audit, pre-routing signals, draft-off even with
  `enabled=true`, invalid definition saves nothing, weak-model
  shapes, description draft exactly-once (mocked `ai_assist`, local
  model id), no-model honesty, update snapshot + Undo restore via
  the real API, create-undo deletes draft, **approval denial
  prevents activation** (and approval activates), run outcome +
  exactly-once + run-while-off stays off, budget refusal runs
  nothing, test-node saved/object/invalid, spend-node test
  exactly-once, owner scoping, executor mini-model call with undo
  descriptor.
- Related suites passed: permission matrix + result schemas +
  necessity + capability (63), p9/p10/p17/p3_21 (in the 112-passed
  run), p3_34 + p3_59 with `--cached-embeddings` (47; without the
  flag the embedding tests fall back in this environment — env,
  not this change), phase3 workflows + p27/p31/p43 auto-agent
  ai_assist repair (50), p46 chat experience + p8 chat + fin5 (22).
- Known pre-existing failure, verified identical at base `db5f70f8`
  in a clean worktree: `test_p16_leftovers.py::
  test_memory_list_paging_with_exact_total` (memory total 0 vs 35
  in this environment). Not caused by this batch; left untouched.
- Ruff: new test file clean; new backend regions clean apart from
  the house relative-import/lazy-import categories every sibling
  handler carries.
