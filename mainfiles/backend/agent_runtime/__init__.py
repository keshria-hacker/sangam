"""agent_runtime — Batch 10: one Sangam-native agent runtime package.

Deep-read Wave 3 (agents-skills brief) found the loop fragmented across
``code_agent.py``, ``pipeline_agents.py``, ``workflows.py``, ``teams/``
and ``hive.py`` while ``backend/agent_runtime/`` held only ``__pycache__``.
This package is the missing glue — it does NOT replace ``run_agent``,
which stays the API-compatible loop. New code here is the portable
mechanism only, ported from source-level reading, never a second engine:

* ``loop`` — pi: steering queue + abort, parallel-vs-sequential tool
  planning, structured compaction with branch resume; the turn contract: a frozen
  per-turn contract (required <= offered <= executable, no substitution).
* ``approval`` — the async approvals / the approvals tray: async approval — a risky call waits
  in the tray while the run continues with independent work; decisions
  arrive from chat or a paired LAN device through the same tray. The
  existing per-run approval policy + audit log are untouched.
* ``sandbox`` — the worktree sandbox portable idea: a per-run sandbox/worktree as
  the DEFAULT code-agent context, plus a verify-style exit gate that
  runs the project's own test command. Docker isolation is NOT claimed
  as verified here: where Docker is absent the workspace fallback from
  ``security_guardrails`` runs and its warning is always recorded.
* ``orchestration`` — the task graph + mattpocock (subagent-per-task flow
  with blocking edges, fresh context per task, per-task + branch review),
  the teams design hive mode (inbox-drain, critical-only escalation,
  single-committer path), teams ask/gate nodes + worktree ownership
  handoff, the eval proposer "propose from evals" (propose, never silently apply).
* ``drivers`` — the runtime driver the runtime driver: a RuntimeDriver protocol for
  supervised external agents (detect / start / health / kill / log-tail).
  Spawning is a library capability, deliberately NOT exposed as an
  arbitrary-command API endpoint (that would be unrestricted execution).
* ``lifecycle`` — Phase 3 P3-4: the run lifecycle state machine
  (clarify → design → plan → build → test → review → finish, skippable
  per run), the reuse-first prompt, review/audit prompt builders, and
  the per-run cost/reuse band. Pure core, no model calls.
* ``provider`` — Phase 3 P3-21 (pi layer 1): the provider adapter
  seam — ``ProviderAdapter`` protocol + LiteLLM / mock adapters +
  ``resolve_adapter``. The loop never talks to a provider SDK.
* ``tool_registry`` — Phase 3 P3-21 (pi layer 3): the tool registry
  seam — ``AgentToolRegistry`` binds one ``ToolRegistry`` to one
  ``ToolExecutor``; the single place that answers what tools exist,
  what they look like to the model, and how one runs.
* ``loop_core`` — Phase 3 P3-21 (pi layer 2): ``LoopCore`` freezes
  one ``TurnContract`` per turn from the allowed list + registry and
  orders tool calls via ``plan_tool_calls``. It calls no provider
  and executes no tool — the contract is the core.
"""
from __future__ import annotations
