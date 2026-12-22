"""Phase 19 P19-PLAN — chat Agent "Plan first" mode.

Phase 18 deferred this: chat Agent had no plan mode and its writes
already ask per-tool. Decision (docs/planning/phase19/P19-PLAN.md):
opt-in Plan first for chat Agent — the model proposes numbered steps
with NO tools offered, the user edits / notes / skips / rejects /
approves in chat, the approved direction is authoritative for the
execution loop, per-tool approval still applies exactly as before,
and a plan that cannot be parsed (or a model that tries to act
before approval) fails honestly with nothing executed.
Counts stay 729/4/0; language held; flagged untouched; local only.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

PLAN_TEXT = """Here is what I would do.

## Plan
1. Check the calendar for Friday
2. Create a note with the summary
3. Publish the summary for everyone
"""


def _resp(content, calls, finish=None):
    return SimpleNamespace(
        choices=[SimpleNamespace(
            message=SimpleNamespace(content=content, tool_calls=calls),
            finish_reason=finish or ("tool_calls" if calls else "stop"))],
        usage=None)


def _call(cid, name, arguments):
    return SimpleNamespace(
        id=cid, function=SimpleNamespace(name=name, arguments=arguments))


class _Sequence:
    """Adapter replaying scripted responses; records every call."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.seen = []  # (messages, tools) per call

    async def complete_with_tools(self, _model_id, messages, tools):
        self.seen.append(([dict(m) for m in messages], list(tools or [])))
        if len(self.responses) > 1:
            return self.responses.pop(0)
        return self.responses[0]


async def _drive(adapter, *, on_plan=None, on_approval=None, **kwargs):
    from backend.code_agent import run_agent

    kwargs.setdefault("max_tools_per_turn", 0)
    steps = []
    async for step in run_agent(
            "Sort out Friday", "mock::weak", None, user_id="user-p19",
            provider_adapter=adapter, plan_first=True, **kwargs):
        steps.append(step)
        if step.kind == "plan" and on_plan is not None:
            on_plan(step)
        if step.kind == "approval_needed" and on_approval is not None:
            on_approval(step)
    return steps


def test_plan_first_approve_with_changes_then_per_tool_approval():
    from backend.code_agent import resolve_approval, resolve_plan_decision

    adapter = _Sequence([
        _resp(PLAN_TEXT, []),
        _resp("", [_call("c1", "create_note",
                         '{"title": "Friday", "body": "summary"}')]),
        _resp("Done — note created after your approval.", []),
    ])
    decided = {}

    def on_plan(step):
        assert step.approval_id
        assert [s["text"] for s in step.tool_args["steps"]] == [
            "Check the calendar for Friday",
            "Create a note with the summary",
            "Publish the summary for everyone",
        ]
        decided.update(resolve_plan_decision(
            step.approval_id, "approve",
            [{"step_id": "step-2",
              "text": "Create a private note with the summary",
              "comment": "Keep it private"},
             {"step_id": "step-3", "skipped": True,
              "comment": "Do not publish"}],
            owner_id="user-p19"))

    def on_approval(step):
        # Per-tool approval still applies after plan approval.
        assert step.tool_name == "create_note"
        assert resolve_approval(step.approval_id, False,
                                owner_id="user-p19")

    steps = asyncio.run(_drive(
        adapter, on_plan=on_plan, on_approval=on_approval,
        tool_names=["calendar_list_events", "create_note"],
        approval_timeout=5))

    assert decided["status"] == "approved_with_changes"
    kinds = [s.kind for s in steps]
    # Plan is proposed and decided before any tool is even asked about.
    assert kinds.index("plan") < kinds.index("plan_decision")
    assert kinds.index("plan_decision") < kinds.index("approval_needed")
    # The planning call offered no tools at all — nothing could run.
    assert adapter.seen[0][1] == []
    # Execution received the approved direction, authoritatively.
    exec_messages = "\n".join(
        str(m.get("content") or "") for m in adapter.seen[1][0])
    assert "Create a private note with the summary" in exec_messages
    assert "Keep it private" in exec_messages
    assert "Do not do" in exec_messages
    assert "Publish the summary for everyone" in exec_messages
    assert "approval" in exec_messages.lower()
    decision_step = next(s for s in steps if s.kind == "plan_decision")
    assert decision_step.tool_args["status"] == "approved_with_changes"
    assert any(s.kind == "answer" for s in steps)


def test_plan_first_reject_executes_nothing():
    from backend.code_agent import resolve_plan_decision

    adapter = _Sequence([_resp(PLAN_TEXT, []),
                         _resp("should never be asked", [])])
    steps = asyncio.run(_drive(
        adapter,
        on_plan=lambda step: resolve_plan_decision(
            step.approval_id, "reject", [], owner_id="user-p19"),
        tool_names=["create_note"], approval_timeout=5))
    assert len(adapter.seen) == 1  # execution model call never happens
    assert not any(s.kind in ("tool_call", "approval_needed")
                   for s in steps)
    answer = next(s for s in steps if s.kind == "answer")
    assert "nothing was done" in answer.content.lower()


def test_plan_first_unparseable_plan_fails_honestly():
    adapter = _Sequence([_resp("I will just handle it, trust me.", []),
                         _resp("should never be asked", [])])
    steps = asyncio.run(_drive(adapter, tool_names=["create_note"],
                               approval_timeout=5))
    assert len(adapter.seen) == 1
    assert not any(s.kind in ("plan", "tool_call", "approval_needed")
                   for s in steps)
    error = next(s for s in steps if s.kind == "error")
    assert "plan" in error.content.lower()
    assert "nothing" in error.content.lower()


def test_plan_first_model_trying_to_act_first_is_refused():
    adapter = _Sequence([
        _resp("", [_call("c1", "create_note", '{"title": "x"}')]),
        _resp("should never be asked", []),
    ])
    steps = asyncio.run(_drive(adapter, tool_names=["create_note"],
                               approval_timeout=5))
    assert len(adapter.seen) == 1
    assert not any(s.kind in ("tool_call", "approval_needed")
                   for s in steps)
    error = next(s for s in steps if s.kind == "error")
    assert "nothing" in error.content.lower()


def test_plan_decision_owner_scope_and_exactly_once():
    from backend.code_agent import resolve_plan_decision

    adapter = _Sequence([_resp(PLAN_TEXT, []), _resp("Done.", [])])
    outcomes = {}

    def on_plan(step):
        # Another account cannot decide this plan (uniform not-found).
        outcomes["other"] = resolve_plan_decision(
            step.approval_id, "approve", [], owner_id="someone-else")
        # Bad annotations are an honest error and do NOT consume the gate.
        try:
            resolve_plan_decision(
                step.approval_id, "approve",
                [{"step_id": "step-99"}], owner_id="user-p19")
            outcomes["bad"] = None
        except ValueError as exc:
            outcomes["bad"] = str(exc)
        outcomes["ok"] = resolve_plan_decision(
            step.approval_id, "approve", [], owner_id="user-p19")
        # Exactly once: the second decision finds no gate.
        outcomes["again"] = resolve_plan_decision(
            step.approval_id, "approve", [], owner_id="user-p19")

    steps = asyncio.run(_drive(adapter, on_plan=on_plan,
                               tool_names=["create_note"],
                               approval_timeout=5))
    assert outcomes["other"] is None
    assert "unknown step" in outcomes["bad"]
    assert outcomes["ok"]["status"] == "approved"
    assert outcomes["again"] is None
    assert any(s.kind == "answer" for s in steps)


def test_plan_first_timeout_does_nothing():
    adapter = _Sequence([_resp(PLAN_TEXT, []),
                         _resp("should never be asked", [])])
    steps = asyncio.run(_drive(adapter, tool_names=["create_note"],
                               plan_approval_timeout=0.2))
    assert len(adapter.seen) == 1
    assert not any(s.kind in ("tool_call", "approval_needed")
                   for s in steps)
    error = next(s for s in steps if s.kind == "error")
    assert "nothing was done" in error.content.lower()
    assert error.approval_id  # so the card can expire in the UI


def test_plan_first_off_by_default_and_route_shape():
    from backend.api_routes.code_agent_routes import ChatAgentIn

    assert ChatAgentIn(message="hi").plan_first is False
    assert ChatAgentIn(message="hi", plan_first=True).plan_first is True


def test_frontend_plan_first_surface():
    popovers = (_ROOT / "mainfiles/frontend/js/features/composer"
                / "popovers.js").read_text(encoding="utf-8")
    agent_mode = (_ROOT / "mainfiles/frontend/js/features/chat"
                  / "agent_mode.js").read_text(encoding="utf-8")
    runlog = (_ROOT / "mainfiles/frontend/js/shared"
              / "runlog.js").read_text(encoding="utf-8")
    assert "Plan first" in popovers
    assert "getAgentPlanFirst" in popovers
    assert "plan_first" in agent_mode
    assert "/agent/plan/decide" in agent_mode
    assert "Approve and start" in agent_mode
    assert "Reject plan" in agent_mode
    assert "plan_decision" in runlog
