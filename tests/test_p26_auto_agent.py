"""P26-AUTO-AGENT: automation/agent reliability hunt.

Failing-first findings pinned here:
- A pinned (mock) step ignored ``run_if`` and success/error branch
  gating: downstream steps consumed the pinned value even when the
  step was gated off — a mock presented as a real branch result.
- A node failure whose error text merely STARTED with ``paused:`` /
  ``awaiting_input:`` / ``cancelled:`` (e.g. a provider saying
  "paused: upstream maintenance") was finalised as a paused /
  awaiting run with the error erased, and the playground reported
  it done. Control sentinels must match the checkpoint evidence.
- Fake success: a failed Gotify push, an empty LLM reply, an empty
  team-agent output, no generated image / empty speech audio, and
  an automation agent run ending in an empty answer all recorded
  success. ``file_list`` also reported ``truncated: False`` when
  the limit cut the list.
- Secret scrubbing siblings: ``passphrase`` / ``pwd`` / ``totp`` /
  ``mnemonic`` / ``seed_phrase`` keys, and labelled text forms
  (``session=``, ``private_key=``, ``passphrase=``, ``pwd=``,
  ``otp=``, ``csrf=``, ``authorization=``, ``secret_access_key=``)
  rode into bundles, run history/exports and the approval tray;
  tuple/set/bytes values bypassed the bundle scrub; the opt-in
  tool-result redaction hook missed nested data, secret-named
  sibling keys and the error field.
- A stored automation check with an unknown kind/source silently
  watched a different thing (internal counts / workflow attention)
  instead of failing plainly; an unknown compare crashed with a
  bare KeyError; a backslash file-check path missed its file on
  non-Windows (the P24 file-step trap, sibling surface).
- A stored non-finite per-run budget (NaN/Infinity in the config
  JSON) bypassed the spend gate entirely — comparisons against
  NaN are false, so the model was called. Spend caps fail closed.
- A corrupt (non-text) event-trigger fingerprint crashed the poll
  check after the new fingerprint was already committed, silently
  consuming the event, or fired for a non-event.
Email still has NO send tool (pinned below).
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _run(coro):
    return asyncio.run(coro)


# ---------------------------------------------------------------------------
# Pinned steps obey the same gates as real steps
# ---------------------------------------------------------------------------

def test_pinned_step_respects_run_if_false():
    from backend.workflows import execute_definition

    definition = {"nodes": [
        {"id": "a", "type": "text", "config": {"template": "hi"}},
        {"id": "b", "type": "text", "config": {"template": "real"},
         "run_if": "false", "pinned_output": "PINNED"},
        {"id": "c", "type": "text",
         "config": {"template": "got {{nodes.b}}"}},
    ], "edges": [{"from": "a", "to": "b"}, {"from": "b", "to": "c"}]}
    outputs, results, error = _run(execute_definition(definition, {}))
    assert error is None
    assert results["b"]["status"] == "skipped"
    assert "b" not in outputs or outputs.get("b") is None
    assert "PINNED" not in outputs["c"]


def test_pinned_step_respects_branch_gating():
    from backend.workflows import execute_definition

    definition = {"nodes": [
        {"id": "a", "type": "text", "config": {"template": "hi"}},
        {"id": "b", "type": "text", "config": {"template": "real"},
         "pinned_output": "PINNED"},
    ], "edges": [{"from": "a", "to": "b", "on": "error"}]}
    outputs, results, error = _run(execute_definition(definition, {}))
    assert error is None
    assert results["b"]["status"] == "skipped"
    assert outputs.get("b") is None


def test_pinned_step_still_runs_when_gates_pass():
    from backend.workflows import execute_definition

    definition = {"nodes": [
        {"id": "b", "type": "text", "config": {"template": "real"},
         "run_if": "true", "pinned_output": "PINNED"},
    ], "edges": []}
    outputs, results, error = _run(execute_definition(definition, {}))
    assert error is None
    assert results["b"]["status"] == "succeeded"
    assert results["b"]["pinned"] is True
    assert outputs["b"] == "PINNED"


# ---------------------------------------------------------------------------
# Control sentinels must match checkpoint evidence, not error text
# ---------------------------------------------------------------------------

def _finalise(results, error):
    from backend.workflows import _finalize_run

    run = SimpleNamespace(output_json="", node_results_json="",
                          error=None, status="running", finished_at=None)
    _finalize_run(run, {}, results, error)
    return run


@pytest.mark.parametrize("error", [
    "paused: upstream maintenance",
    "awaiting_input: please retry later",
    "cancelled: by the provider",
])
def test_node_error_text_is_not_a_control_sentinel(error):
    run = _finalise({"a": {"status": "failed", "error": error}}, error)
    assert run.status == "failed"
    assert run.error == error
    assert run.finished_at is not None


def test_real_pause_and_awaiting_still_finalise_open():
    run = _finalise({"a": {"status": "pending"}}, "paused:a")
    assert run.status == "paused" and run.finished_at is None
    run = _finalise({"a": {"status": "awaiting_input"}},
                    "awaiting_input:a")
    assert run.status == "awaiting_input" and run.finished_at is None
    run = _finalise({"a": {"status": "pending"}}, "cancelled:a")
    assert run.status == "cancelled" and run.finished_at is not None


def test_playground_node_error_paused_text_is_not_done(monkeypatch):
    from backend import workflows

    async def boom(node, run_input, node_outputs, **kwargs):
        raise RuntimeError("paused: upstream maintenance")

    monkeypatch.setattr(workflows, "_run_node", boom)
    definition = {"nodes": [
        {"id": "a", "type": "text", "config": {"template": "hi"}},
    ], "edges": []}
    step = _run(workflows.playground_step(definition, {}, steps=5))
    assert step["error"] == "paused: upstream maintenance"
    assert step["done"] is False
    assert step["node_results"]["a"]["status"] == "failed"


# ---------------------------------------------------------------------------
# Fake success: empty / failed effects are failures
# ---------------------------------------------------------------------------

class _CommitDB:
    async def commit(self):
        pass


def test_gotify_failed_attempt_fails_the_step(monkeypatch):
    from backend import gotify, workflows

    async def fake_deliver(db, **kwargs):
        return {"status": "failed",
                "error_summary": "server unreachable",
                "http_status": None}

    monkeypatch.setattr(gotify, "deliver_event", fake_deliver)
    node = {"id": "n", "type": "notify",
            "config": {"channel": "gotify", "title": "t",
                       "message": "m"}}
    with pytest.raises(workflows.WorkflowError, match="push message could not be sent"):
        _run(workflows._run_node(node, {}, {}, db=_CommitDB(),
                                 user_id="u"))


def test_llm_empty_reply_fails_the_step(monkeypatch):
    from backend import llm, workflows

    async def fake_default(db, user_id=None):
        return "mock::m"

    async def fake_stream(model, messages, db, temperature=0.7,
                          user_id=None):
        yield ""
        yield "   "

    monkeypatch.setattr(llm, "default_model_id", fake_default)
    monkeypatch.setattr(llm, "stream_completion", fake_stream)
    node = {"id": "l", "type": "llm", "config": {"prompt": "hi"}}
    with pytest.raises(workflows.WorkflowError, match="empty"):
        _run(workflows._run_node(node, {}, {}, db=object(),
                                 user_id="u"))


def test_agent_team_empty_output_fails_the_step(monkeypatch):
    from backend import llm, workflows
    from backend.teams import runner as team_runner

    async def fake_default(db, user_id=None):
        return "mock::m"

    async def fake_team(team, task, model, db, user_id=None):
        return SimpleNamespace(output="  ")

    monkeypatch.setattr(llm, "default_model_id", fake_default)
    monkeypatch.setattr(team_runner, "run_team", fake_team)
    node = {"id": "a", "type": "agent",
            "config": {"team": "t1", "task": "do"}}
    with pytest.raises(workflows.WorkflowError, match="empty"):
        _run(workflows._run_node(node, {}, {}, db=object(),
                                 user_id="u"))


def test_file_list_truncated_flag_and_deterministic_limit(
        tmp_path, monkeypatch):
    from backend import workflows
    from backend.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    for i in range(5):
        (tmp_path / f"f{i}.txt").write_text("x", encoding="utf-8")
    node = {"id": "f", "type": "file_list",
            "config": {"path": ".", "limit": 2}}
    out = _run(workflows._run_node(node, {}, {}))
    assert out["files"] == ["f0.txt", "f1.txt"]
    assert out["count"] == 2
    assert out["truncated"] is True


# ---------------------------------------------------------------------------
# Secret scrubbing siblings
# ---------------------------------------------------------------------------

_SECRET_SAMPLES = {
    "passphrase": "correcthorsebatterystaple",
    "pwd": "hunter2pwdvalue",
    "totp": "123456totpvalue",
    "mnemonic": "legal winner thank year wave",
    "seed_phrase": "abandon ability able about above",
    "note": ("session=VALsession private_key=VALprivate "
             "passphrase=VALpass pwd=VALpwd otp=VALotp "
             "csrf=VALcsrf authorization=VALauth "
             "secret_access_key=VALaws access_key=VALaccess"),
}
_LEAKS = ["correcthorsebatterystaple", "hunter2pwdvalue",
          "123456totpvalue", "legal winner", "abandon ability",
          "VALsession", "VALprivate", "VALpass", "VALpwd", "VALotp",
          "VALcsrf", "VALauth", "VALaws", "VALaccess"]


def test_bundle_and_history_scrub_secret_siblings():
    from backend.workflows import scrub_for_export, workflow_bundle

    bundle = workflow_bundle("x", {"nodes": [
        {"id": "a", "type": "text", "config": dict(_SECRET_SAMPLES)}],
        "edges": []})
    bundle_text = json.dumps(bundle)
    history_text = json.dumps(scrub_for_export(dict(_SECRET_SAMPLES)))
    for leak in _LEAKS:
        assert leak not in bundle_text, f"{leak} in bundle"
        assert leak not in history_text, f"{leak} in history/export"


def test_approval_preview_scrubs_secret_siblings():
    from backend.agent_runtime.approval import AsyncApprovalChannel

    item = AsyncApprovalChannel().defer(
        "run-1", "some_tool", dict(_SECRET_SAMPLES))
    for leak in _LEAKS:
        assert leak not in item.args_preview, f"{leak} in tray preview"


def test_bundle_scrub_covers_tuple_set_bytes():
    from backend.workflows import _scrub_secrets

    out = _scrub_secrets(
        {"t": ("token=VALtuple",), "s": {"token=VALset"},
         "b": b"token=VALbytes"}, "x", [])
    text = str(out)
    for leak in ("VALtuple", "VALset", "VALbytes"):
        assert leak not in text
    json.dumps(out)  # bundle must stay serialisable


def test_redact_hook_covers_nested_data_and_error():
    from backend.hooks import HookedResult, redact_sensitive_hook

    out = redact_sensitive_hook("t", {}, HookedResult(
        content="ok",
        data={"authorization": "VALauthkey",
              "nested": {"api_key": "VALnested"},
              "items": [{"password": "VALlist"}],
              "passphrase": "VALphrase", "path": "a.txt"},
        is_error=True, error="failed token=VALerror"))
    text = json.dumps(out.data) + (out.error or "")
    for leak in ("VALauthkey", "VALnested", "VALlist", "VALphrase",
                 "VALerror"):
        assert leak not in text, f"{leak} leaked via hook"
    assert out.data["path"] == "a.txt"


# ---------------------------------------------------------------------------
# Stored check config: unknown shapes fail plainly, never watch another thing
# ---------------------------------------------------------------------------

def test_unknown_check_kind_source_compare_fail_plainly():
    from backend.automations import _check_value, _condition

    auto = SimpleNamespace(user_id="u", config_json="{}")
    with pytest.raises(RuntimeError, match="watches something Sangam does not"):
        _run(_check_value(auto, None, {"kind": "bogus",
                                       "source": "tasks"}))
    with pytest.raises(RuntimeError, match="inside Sangam"):
        _run(_check_value(auto, None, {"kind": "internal",
                                       "source": "bogus"}))
    with pytest.raises(RuntimeError, match="compares in a way Sangam does not"):
        _condition({"compare": "bogus", "threshold": 1}, "5")


def test_file_check_backslash_path(tmp_path, monkeypatch):
    from backend.automations import _check_value
    from backend.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "note.txt").write_text("hello check", encoding="utf-8")
    auto = SimpleNamespace(user_id="u", config_json="{}")
    value = _run(_check_value(
        auto, None, {"kind": "file", "path": "sub\\note.txt"}))
    assert value == "hello check"


# ---------------------------------------------------------------------------
# Corrupt trigger state re-baselines instead of crashing / firing
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("previous", [123, True, {"x": 1}, ["a"]])
def test_corrupt_trigger_state_does_not_fire_or_crash(previous):
    from backend.workflows import _trigger_should_fire

    assert _trigger_should_fire(
        "email", previous,
        "email:2026-01-01T00:00:00|1|abc") is False
    assert _trigger_should_fire("chat", previous, 456) is False


# ---------------------------------------------------------------------------
# Automation agent: empty answer + non-finite budget (DB harness)
# ---------------------------------------------------------------------------

def _db_client(tmp_path, monkeypatch, db_name):
    import backend.calendar_events  # noqa: F401
    import backend.email_inbox  # noqa: F401
    import backend.goal_models  # noqa: F401
    import backend.models  # noqa: F401
    import backend.quick_notes  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/{db_name}")
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path / "ws")
    (tmp_path / "ws").mkdir(exist_ok=True)
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


async def _seed_and_run(auto_id, config):
    from backend.automations import execute_automation
    from backend.database import AsyncSessionLocal
    from backend.models import Automation, AutomationRun, User
    from sqlalchemy import select

    async with AsyncSessionLocal() as db:
        db.add(User(id="user-p26", username="user_p26",
                    password_salt="00", password_hash="x"))
        await db.commit()
        auto = Automation(
            id=auto_id, user_id="user-p26", name="P26",
            trigger="daily", action="agent",
            config_json=json.dumps(config), enabled=True)
        db.add(auto)
        await db.commit()
        error = None
        result = None
        try:
            result = await execute_automation(auto, db)
        except Exception as exc:  # noqa: BLE001 — asserted below
            error = exc
        runs = (await db.execute(select(AutomationRun).where(
            AutomationRun.automation_id == auto_id))).scalars().all()
        return error, result, runs


def test_agent_automation_empty_answer_records_failed(
        tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p26empty.db")
    from backend import code_agent

    async def fake_run_agent(task, model_id, db, user_id=None,
                             max_iterations=5):
        yield SimpleNamespace(kind="thought", content="working")
        yield SimpleNamespace(kind="answer", content="   ")

    monkeypatch.setattr(code_agent, "run_agent", fake_run_agent)
    error, _result, runs = _run(_seed_and_run(
        "auto-empty", {"model": "mock::weak", "task": "summarise"}))
    assert isinstance(error, RuntimeError), repr(error)
    assert len(runs) == 1 and runs[0].status == "failed"


@pytest.mark.parametrize("budget", [float("nan"), float("inf")])
def test_agent_automation_nonfinite_budget_fails_closed(
        tmp_path, monkeypatch, budget):
    _db_client(tmp_path, monkeypatch,
               f"p26budget{int(budget != float('inf'))}.db")
    from backend import code_agent

    calls = []

    async def fake_run_agent(task, model_id, db, user_id=None,
                             max_iterations=5):
        calls.append(task)
        yield SimpleNamespace(kind="answer", content="All done.")

    monkeypatch.setattr(code_agent, "run_agent", fake_run_agent)
    error, result, runs = _run(_seed_and_run(
        "auto-budget",
        {"model": "mock::weak", "task": "summarise",
         "budget_usd_per_run": budget}))
    assert error is None, repr(error)
    assert calls == [], "model must not be called past a broken budget"
    assert result["status"] == "budget_blocked"
    assert len(runs) == 1 and runs[0].status == "budget_blocked"
    assert runs[0].model_invoked is False


# ---------------------------------------------------------------------------
# Standing rule: email never auto-sends
# ---------------------------------------------------------------------------

def test_agent_has_no_email_send_tool():
    from backend.agent_runtime.tool_audit import audit_tool_surface

    names = {row["name"] for row in audit_tool_surface()["tools"]}
    assert not any("send" in name and "mail" in name for name in names)
    assert "email_create_draft" in names
