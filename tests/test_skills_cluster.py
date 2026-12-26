"""P1 skills cluster (SG-0101, SG-0102, SG-0103, SG-0107, SG-0108, SG-0111).

Decisions D-SK-1–D-SK-10 in RESUME.md / CODEX_PROGRESS.md (defined by
delegation BEFORE implementing). API tests reuse the test_batch5_skills
TestClient + tmp-roots pattern; executor/workflow tests use a fake
registry + stubbed model call (the agent-behaviour pattern) — no live
model is ever invoked.
"""
from __future__ import annotations

import asyncio
import importlib
import os
import re
import sys
from pathlib import Path
from unittest.mock import patch

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import backend.api_routes.skills_v2_routes  # noqa: E402,F401 — registers routes
from backend.config import settings  # noqa: E402
from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.main import create_app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


def _ack(definition):
    """Owner ack bound to the definition's exact effects (lane C:
    a skill step is a spend/opaque effect, so running it without
    the ack is refused before any node runs)."""
    from backend.effect_kernel import workflow_effect_binding
    from backend.workflows import _expanded

    return workflow_effect_binding(_expanded(definition)).binding_hash


# ------------------------------------------------------------------ API harness
def _api_client(tmp_path, monkeypatch):
    os.environ["CHROMA_DB_PATH"] = str(tmp_path / "chroma")
    import backend.rag as rag_mod
    importlib.reload(rag_mod)
    rag_mod._client = None
    rag_mod._collection = None
    from backend import memory as memory_mod
    memory_mod.reset_memory_for_testing()

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/sk.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


@pytest.fixture
def client(tmp_path, monkeypatch):
    return _api_client(tmp_path, monkeypatch)


def _auth_headers(client):
    creds = {"username": "sk_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _patch_skill_roots(monkeypatch, tmp_path):
    import backend.skills.packs as packs_mod
    import backend.skills.verify as verify_mod
    root = tmp_path / "skills-root"
    root.mkdir(exist_ok=True)
    monkeypatch.setattr(verify_mod, "USER_SKILLS_ROOT", root)
    monkeypatch.setattr(verify_mod, "LOCK_FILE", tmp_path / "skills-lock.json")
    monkeypatch.setattr(verify_mod, "PACKS_LOCK_FILE", tmp_path / "packs-lock.json")
    monkeypatch.setattr(packs_mod, "PACKS_LOCK_FILE", tmp_path / "packs-lock.json")
    return root



def _install_skill(client, headers, src):
    """SB-07 install flow: dry-run preview, then signed-token install."""
    preview = client.post("/api/skills/install/dry-run",
                          json={"source": str(src)}, headers=headers)
    assert preview.status_code == 200, preview.text
    return client.post("/api/skills/install", headers=headers, json={
        "source": str(src),
        "preview_token": preview.json()["preview_token"]})


def _skill_source(tmp_path, name="sk-skill", script_body="print('hello-skill')\n",
                  dependencies=None):
    src = tmp_path / f"src-{name}"
    (src / "scripts").mkdir(parents=True)
    deps = ""
    if dependencies:
        deps = "dependencies: [" + ", ".join(dependencies) + "]\n"
    (src / "SKILL.md").write_text(
        f"---\nid: {name}\nname: {name}\ncategory: engineering\ninvocation: both\n"
        f"description: A skills-cluster test skill.\n{deps}tags: [test]\n---\n\n# Test\n",
        encoding="utf-8")
    (src / "scripts" / "run.py").write_text(script_body, encoding="utf-8")
    return src


def _run_with_approval(client, h, name, script="run.py", args=None):
    """Full approval-gated run; returns the final run response."""
    body = {"script": script}
    if args is not None:
        body["args"] = args
    r = client.post(f"/api/skills/{name}/run", json=body, headers=h)
    assert r.status_code == 202, r.text
    approval_id = r.json()["approval_id"]
    r = client.post(f"/api/agent/approve/{approval_id}",
                    json={"approved": True}, headers=h)
    assert r.status_code == 200, r.text
    return client.post(f"/api/skills/{name}/run",
                       json={"approval_id": approval_id}, headers=h)


# ------------------------------------------------------------------ fake registry
def _fake_registry(skills):
    """A real SkillRegistry with injected SkillDefinitions (no disk load).

    Using the real class keeps get()/resolve()/build_prompt() honest —
    only the skill set is faked, never the behaviour under test.
    """
    from backend.skills.registry import SkillRegistry
    reg = SkillRegistry.__new__(SkillRegistry)
    reg.skills = {s.id: s for s in skills}
    reg.root = Path("/nonexistent")
    reg.extra_roots = []
    return reg


def _skill_def(skill_id, params=None, dependencies=None, allowed_tools=None,
               template="Do {{value}}"):
    from backend.skills.registry import (
        InvocationType,
        SkillCategory,
        SkillDefinition,
        SkillParameter,
    )
    return SkillDefinition(
        id=skill_id, name=skill_id, category=SkillCategory.MISC,
        invocation=InvocationType.BOTH, description="t",
        parameters=[SkillParameter(name=p["name"], type=p["type"],
                                   description=p.get("description", ""),
                                   required=p.get("required", True),
                                   default=p.get("default"))
                    for p in (params or [])],
        prompt_template=template, dependencies=list(dependencies or []),
        allowed_tools=list(allowed_tools or []),
    )


def _executor_with(monkeypatch, skills, **executor_kw):
    import backend.skills.executor as ex_mod
    from backend.skills.executor import SkillExecutor
    monkeypatch.setattr(ex_mod, "get_registry",
                        lambda: _fake_registry(skills))
    return SkillExecutor(**executor_kw)


# ================================================================== SG-0101
def test_update_remove_round_trip(client, tmp_path, monkeypatch):
    """Install -> update (changed, version bumped) -> remove (gone)."""
    from backend.skills.verify import verify_lock
    root = _patch_skill_roots(monkeypatch, tmp_path)
    h = _auth_headers(client)
    src = _skill_source(tmp_path, "sk-roundtrip")
    r = _install_skill(client, h, src)
    assert r.status_code == 200, r.text
    assert r.json()["version"] == "1.0.0"
    (src / "scripts" / "run.py").write_text("print('v2')\n", encoding="utf-8")
    r = client.post("/api/skills/sk-roundtrip/update",
                    json={"source": str(src), "version": "1.0.1"}, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["changed"] is True
    assert body["previous_version"] == "1.0.0"
    assert body["version"] == "1.0.1"
    assert any(row["name"] == "sk-roundtrip" and row["status"] == "ok"
               for row in verify_lock())
    # Unchanged update: same source again reports changed=False.
    r = client.post("/api/skills/sk-roundtrip/update",
                    json={"source": str(src), "version": "1.0.1"}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["changed"] is False
    # The updated skill still runs.
    r = _run_with_approval(client, h, "sk-roundtrip")
    assert r.status_code == 200, r.text
    assert r.json()["stdout"].strip() == "v2"
    # Remove: dir + lock entry gone, further runs 404.
    r = client.delete("/api/skills/sk-roundtrip", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["removed"] is True
    assert not (root / "sk-roundtrip").exists()
    assert not any(row["name"] == "sk-roundtrip" for row in verify_lock())
    assert client.post("/api/skills/sk-roundtrip/run", json={}, headers=h).status_code == 404
    assert client.delete("/api/skills/sk-roundtrip", headers=h).status_code == 404
    assert client.post("/api/skills/sk-roundtrip/update",
                       json={"source": str(src)}, headers=h).status_code == 404


def test_update_blocked_on_tampered_install(client, tmp_path, monkeypatch):
    """Update refuses (403) when the installed skill hash mismatches the lock."""
    root = _patch_skill_roots(monkeypatch, tmp_path)
    h = _auth_headers(client)
    src = _skill_source(tmp_path, "sk-tampered")
    assert _install_skill(client, h, src).status_code == 200
    (root / "sk-tampered" / "scripts" / "run.py").write_text(
        "print('tampered')\n", encoding="utf-8")
    r = client.post("/api/skills/sk-tampered/update",
                    json={"source": str(src), "version": "1.0.1"}, headers=h)
    assert r.status_code == 403, r.text
    assert "hash mismatch" in r.text


def test_update_name_mismatch_is_409(client, tmp_path, monkeypatch):
    """Update source naming a different skill is refused (409)."""
    _patch_skill_roots(monkeypatch, tmp_path)
    h = _auth_headers(client)
    src_a = _skill_source(tmp_path, "sk-a")
    src_b = _skill_source(tmp_path, "sk-b")
    assert _install_skill(client, h, src_a).status_code == 200
    r = client.post("/api/skills/sk-a/update",
                    json={"source": str(src_b), "version": "2.0.0"}, headers=h)
    assert r.status_code == 409, r.text
    assert "sk-b" in r.text


def test_remove_blocked_by_dependents_then_allowed(client, tmp_path, monkeypatch):
    """Remove refuses (409, naming dependents) while a dependent is installed."""
    _patch_skill_roots(monkeypatch, tmp_path)
    h = _auth_headers(client)
    src_base = _skill_source(tmp_path, "sk-base")
    src_dep = _skill_source(tmp_path, "sk-dep", dependencies=["sk-base"])
    assert _install_skill(client, h, src_base).status_code == 200
    assert _install_skill(client, h, src_dep).status_code == 200
    r = client.delete("/api/skills/sk-base", headers=h)
    assert r.status_code == 409, r.text
    assert "sk-dep" in r.text
    assert client.delete("/api/skills/sk-dep", headers=h).status_code == 200
    assert client.delete("/api/skills/sk-base", headers=h).status_code == 200


def test_remove_pack_skill_refused(client, tmp_path, monkeypatch):
    """A bundled pack skill is never deleted — disable its pack instead."""
    _patch_skill_roots(monkeypatch, tmp_path)
    h = _auth_headers(client)
    r = client.delete("/api/skills/code-review", headers=h)
    assert r.status_code == 409, r.text
    assert "pack" in r.text


def test_update_invalidates_pending_run(client, tmp_path, monkeypatch):
    """A run approved before an update cannot execute afterwards (404)."""
    _patch_skill_roots(monkeypatch, tmp_path)
    h = _auth_headers(client)
    src = _skill_source(tmp_path, "sk-pending")
    assert _install_skill(client, h, src).status_code == 200
    r = client.post("/api/skills/sk-pending/run", json={"script": "run.py"}, headers=h)
    assert r.status_code == 202, r.text
    approval_id = r.json()["approval_id"]
    (src / "scripts" / "run.py").write_text("print('v2')\n", encoding="utf-8")
    r = client.post("/api/skills/sk-pending/update",
                    json={"source": str(src), "version": "1.0.1"}, headers=h)
    assert r.status_code == 200, r.text
    assert approval_id in r.json()["invalidated_approvals"]
    r = client.post("/api/skills/sk-pending/run",
                    json={"approval_id": approval_id}, headers=h)
    assert r.status_code == 404, r.text


# ================================================================== SG-0102
def test_runtime_tools_matrix(monkeypatch):
    """Same skill across runtime fixtures: allow vs refusal per schema."""
    from backend.skills.executor import SkillExecutor
    from backend.skills.registry import check_runtime_tools

    gated = _skill_def("gated", allowed_tools=["web_search", "phantom_tool"],
                       template="Search please")
    plain = _skill_def("plain", allowed_tools=[], template="Plain task")
    executor = _executor_with(monkeypatch, [gated, plain])

    # Direct check: full universe lacks phantom_tool; naming it allows.
    ok, missing = check_runtime_tools(gated, available_tools=None)
    assert ok is False and missing == ["phantom_tool"]
    ok, missing = check_runtime_tools(gated, available_tools=["web_search", "phantom_tool"])
    assert ok is True and missing == []
    ok, missing = check_runtime_tools(plain, available_tools=[])
    assert ok is True and missing == []

    calls: list[str] = []

    async def fake_retry(_self, prompt, skill):
        calls.append(skill.id)
        return "done", "model"

    async def run():
        with patch.object(SkillExecutor, "_execute_with_retry", fake_retry):
            refused = await executor.execute("gated", {})
            assert refused.error is not None
            assert "phantom_tool" in refused.error
            assert calls == []  # the model was never called
            allowed = await executor.execute(
                "gated", {}, available_tools=["web_search", "phantom_tool"])
            assert allowed.error is None and allowed.result == "done"
            assert calls == ["gated"]
            # A skill declaring no tools is unconstrained, even with an
            # empty runtime tool set.
            unconstrained = await executor.execute("plain", {}, available_tools=[])
            assert unconstrained.error is None and unconstrained.result == "done"

    asyncio.run(run())


def test_runtime_tools_check_in_skill_checks(tmp_path):
    """run_skill_checks fails a skill declaring tools the runtime lacks."""
    from backend.skills.verify import run_skill_checks
    d = tmp_path / "phantom-skill"
    d.mkdir()
    (d / "SKILL.md").write_text(
        "---\nid: phantom-skill\nname: phantom\ncategory: misc\ninvocation: both\n"
        "description: declares a phantom tool\nallowed_tools: [phantom_tool]\n---\n\n# P\n",
        encoding="utf-8")
    out = run_skill_checks(d)
    by_check = {c["check"]: c for c in out["checks"]}
    assert by_check["runtime-tools"]["status"] == "failed"
    assert "phantom_tool" in by_check["runtime-tools"]["detail"]
    (d / "SKILL.md").write_text(
        "---\nid: phantom-skill\nname: phantom\ncategory: misc\ninvocation: both\n"
        "description: declares a real tool\nallowed_tools: [web_search]\n---\n\n# P\n",
        encoding="utf-8")
    out = run_skill_checks(d)
    by_check = {c["check"]: c for c in out["checks"]}
    assert by_check["runtime-tools"]["status"] == "passed"


# ================================================================== SG-0103
def _workflow_executor(monkeypatch, skills, stub):
    """Executor with a fake registry + stubbed model call, wired as the router."""
    from backend.skills.router import SkillRouter
    executor = _executor_with(monkeypatch, skills)
    router = SkillRouter.__new__(SkillRouter)
    router.executor = executor
    router.history = []
    monkeypatch.setattr("backend.skills.router.get_router", lambda: router)
    monkeypatch.setattr("backend.skills.executor.SkillExecutor._execute_with_retry",
                        stub)
    return executor


def test_workflow_skill_node_typed_flow(monkeypatch):
    """Typed value flows A -> B: int 42 out of A, int 42 into B, int 84 out."""
    from backend.skills.executor import SkillExecutor
    from backend.workflows import execute_definition

    int_param = [{"name": "value", "type": "integer", "required": True}]
    adder = _skill_def("adder", params=int_param, template="Value {{value}}")
    doubler = _skill_def("doubler", params=int_param, template="Double {{value}}")

    async def stub(_self, prompt, skill):
        if skill.id == "adder":
            return "42", "model"
        match = re.search(r"Double (\d+)", prompt)
        assert match is not None, prompt
        return str(int(match.group(1)) * 2), "model"

    _workflow_executor(monkeypatch, [adder, doubler], stub)
    definition = {
        "nodes": [
            {"id": "a", "type": "skill",
             "config": {"skill": "adder", "params": {"value": "{{input.start}}"},
                        "output_type": "integer"}},
            {"id": "b", "type": "skill",
             "config": {"skill": "doubler", "params": {"value": "{{nodes.a}}"},
                        "output_type": "integer"}},
        ],
        "edges": [{"from": "a", "to": "b"}],
    }
    outputs, results, error = asyncio.run(execute_definition(
        definition, {"start": "21"}, effect_ack_hash=_ack(definition)))
    assert error is None, results
    assert outputs == {"a": 42, "b": 84}
    assert isinstance(outputs["a"], int) and isinstance(outputs["b"], int)
    assert results["a"]["status"] == "succeeded"
    assert results["b"]["status"] == "succeeded"

    # The executor itself coerces the rendered string to a typed int
    # (this is what makes the flow typed, not just stringly-typed).
    executor = _executor_with(monkeypatch, [adder, doubler])

    async def check_types():
        with patch.object(SkillExecutor, "_execute_with_retry", stub):
            validated = executor._validate_params(adder, {"value": "42"})
            assert validated == {"value": 42}
            assert isinstance(validated["value"], int)

    asyncio.run(check_types())


def test_workflow_skill_node_output_type_mismatch_fails_node(monkeypatch):
    """A non-integer output with output_type integer fails the node; downstream skips."""
    from backend.workflows import execute_definition

    int_param = [{"name": "value", "type": "integer", "required": True}]
    adder = _skill_def("adder", params=int_param, template="Value {{value}}")
    doubler = _skill_def("doubler", params=int_param, template="Double {{value}}")

    async def stub(_self, prompt, skill):
        return "not-a-number", "model"

    _workflow_executor(monkeypatch, [adder, doubler], stub)
    definition = {
        "nodes": [
            {"id": "a", "type": "skill",
             "config": {"skill": "adder", "params": {"value": "7"},
                        "output_type": "integer"}},
            {"id": "b", "type": "skill",
             "config": {"skill": "doubler", "params": {"value": "{{nodes.a}}"},
                        "output_type": "integer"}},
        ],
        "edges": [{"from": "a", "to": "b"}],
    }
    outputs, results, error = asyncio.run(execute_definition(
        definition, {}, effect_ack_hash=_ack(definition)))
    # Plain words for the person, exact: "whole number", not the
    # internal "not an integer" jargon this test used to grep for.
    assert error == ("Step 'a' was meant to give a whole number, "
                     "but what it gave was not one.")
    assert results["a"]["status"] == "failed"
    assert results["b"]["status"] == "skipped"
    assert "a" not in outputs and "b" not in outputs


def test_workflow_skill_node_param_type_mismatch_fails_node(monkeypatch):
    """A param value that cannot coerce to the declared type fails the node."""
    from backend.workflows import execute_definition

    int_param = [{"name": "value", "type": "integer", "required": True}]
    adder = _skill_def("adder", params=int_param, template="Value {{value}}")

    async def stub(_self, prompt, skill):
        raise AssertionError("model must not be called for invalid params")

    _workflow_executor(monkeypatch, [adder], stub)
    definition = {
        "nodes": [
            {"id": "a", "type": "skill",
             "config": {"skill": "adder", "params": {"value": "{{input.start}}"}}},
        ],
        "edges": [],
    }
    outputs, results, error = asyncio.run(execute_definition(
        definition, {"start": "not-a-number"},
        effect_ack_hash=_ack(definition)))
    assert error is not None and "Parameter validation failed" in error
    assert results["a"]["status"] == "failed"


def test_workflow_skill_node_validation():
    """validate_definition rejects an unknown output_type and a missing skill id."""
    from backend.workflows import WorkflowError, validate_definition

    with pytest.raises(WorkflowError):
        validate_definition({"nodes": [
            {"id": "a", "type": "skill",
             "config": {"skill": "adder", "output_type": "date"}}]})
    with pytest.raises(WorkflowError):
        validate_definition({"nodes": [
            {"id": "a", "type": "skill", "config": {}}]})
    assert validate_definition({"nodes": [
        {"id": "a", "type": "skill",
         "config": {"skill": "adder", "output_type": "object"}}]}) == ["a"]


# ================================================================== SG-0107
def _real_template_registry():
    """SkillRegistry over the real bundled skill dirs (no global state)."""
    from backend.skills.registry import SkillRegistry
    packs = _ROOT / "mainfiles" / "backend" / "skills" / "packs"
    return SkillRegistry(
        skills_root=_ROOT / "mainfiles" / "config" / "skills",
        extra_roots=[packs / "engineering" / "skills",
                     packs / "science-essentials" / "skills",
                     packs / "spec-driven" / "skills",
                     packs / "document-creation" / "skills",
                     packs / "agent-loop" / "skills",
                     packs / "diagramming" / "skills",
                     packs / "taste-quality" / "skills"],
    )


def test_build_prompt_substitutes_double_brace_placeholders():
    """{{param}} placeholders reach the prompt (D-SK-5 regression)."""
    reg = _real_template_registry()
    rendered = reg.build_prompt("debugging", error_description="BOOM",
                                context="CTX")
    assert "BOOM" in rendered and "CTX" in rendered
    assert "{error_description}" not in rendered
    rendered = reg.build_prompt("literature-review", topic="mars rovers")
    assert "mars rovers" in rendered
    assert "{topic}" not in rendered
    rendered = reg.build_prompt("sdd-workflow", feature_idea="offline mode")
    assert "offline mode" in rendered
    # Unknown {{...}} placeholders are left untouched, never substituted.
    reg2 = _fake_registry([_skill_def(
        "weird", params=[{"name": "known", "type": "string", "required": True}],
        template="Known {{known}} and unknown {{mystery}}")])
    rendered = reg2.build_prompt("weird", known="YES")
    assert "YES" in rendered and "{{mystery}}" not in rendered
    assert "{mystery}" in rendered


@pytest.mark.parametrize("template,params,needles", [
    ("code-review", {"code": "def f(): pass", "focus": "security"},
     ["def f(): pass", "security"]),
    ("research", {"topic": "mars rovers", "depth": "deep"}, ["mars rovers", "deep"]),
    ("debugging", {"error_description": "BOOM", "context": "CTX"}, ["BOOM", "CTX"]),
    ("testing", {"feature": "login flow", "language": "python"},
     ["login flow", "python"]),
    ("docs", {"topic": "API guide", "audience": "developers"},
     ["API guide", "developers"]),
    ("project-planning", {"feature_idea": "offline mode", "phase": "plan"},
     ["offline mode", "plan"]),
])
def test_agent_task_templates_resolve_with_typed_inputs(template, params, needles):
    """All six templates resolve; typed values reach the prompt; budgets set."""
    from backend.skills.templates import AGENT_TASK_TEMPLATES, resolve_template
    reg = _real_template_registry()
    out = resolve_template(template, params, registry=reg)
    assert out["template"] == template
    assert out["skill_id"] == AGENT_TASK_TEMPLATES[template]["skill_id"]
    for needle in needles:
        assert needle in out["prompt"], out["prompt"]
    budgets = out["budgets"]
    assert budgets["max_iterations"] >= 1 and budgets["max_tools_per_run"] >= 1
    assert budgets["timeout_seconds"] == 60
    assert out["budgets"] == AGENT_TASK_TEMPLATES[template]["budgets"]


def test_agent_task_templates_reject_bad_inputs():
    """Unknown template, missing required param and wrong-typed param all fail."""
    from backend.skills.templates import resolve_template
    reg = _real_template_registry()
    with pytest.raises(ValueError, match="Unknown agent task template"):
        resolve_template("nope", {}, registry=reg)
    with pytest.raises(ValueError):
        resolve_template("code-review", {}, registry=reg)
    with pytest.raises(ValueError):
        resolve_template("research", {"topic": 123}, registry=reg)


def test_template_skills_pass_checks():
    """Every template skill passes run_skill_checks with 0 failures."""
    from backend.skills.templates import AGENT_TASK_TEMPLATES
    from backend.skills.verify import run_skill_checks
    reg = _real_template_registry()
    for entry in AGENT_TASK_TEMPLATES.values():
        skill = reg.get(entry["skill_id"])
        assert skill is not None, entry["skill_id"]
        assert skill.source_dir is not None
        out = run_skill_checks(skill.source_dir)
        assert out["failed"] == 0, (entry["skill_id"], out)


# ================================================================== SG-0108
def test_skill_depth_cap_and_cycle_terminate(monkeypatch):
    """A 7-deep chain and an A<->B cycle both end in a depth error, never a hang."""
    from backend.skills.executor import SkillExecutor

    def chain_skill(sid, dep):
        return _skill_def(sid, dependencies=[dep] if dep else [],
                          template=f"Task {sid}")

    deep = [chain_skill(f"d{i}", f"d{i + 1}" if i < 6 else None) for i in range(7)]
    executor = _executor_with(monkeypatch, deep)

    async def boom(_self, prompt, skill):
        raise AssertionError("model must not be called for the top skill")

    async def run_deep():
        with patch.object(SkillExecutor, "_execute_with_retry", boom):
            result = await asyncio.wait_for(executor.execute("d0", {}), timeout=10)
            assert result.error is not None
            assert "dependency depth exceeded" in result.error

    asyncio.run(run_deep())

    cyclic = [chain_skill("ca", "cb"), chain_skill("cb", "ca")]
    executor2 = _executor_with(monkeypatch, cyclic)
    calls: list[str] = []

    async def counting(_self, prompt, skill):
        calls.append(skill.id)
        return "x", "model"

    async def run_cycle():
        with patch.object(SkillExecutor, "_execute_with_retry", counting):
            result = await asyncio.wait_for(executor2.execute("ca", {}), timeout=10)
            assert result.error is not None
            assert "dependency depth exceeded" in result.error
            assert calls == []  # a cycle has no leaf, so no model call happens

    asyncio.run(run_cycle())

    # Within the cap, a short chain still executes.
    short = [chain_skill("s0", "s1"), chain_skill("s1", None)]
    executor3 = _executor_with(monkeypatch, short)

    async def ok(_self, prompt, skill):
        return f"result-{skill.id}", "model"

    async def run_short():
        with patch.object(SkillExecutor, "_execute_with_retry", ok):
            result = await executor3.execute("s0", {})
            assert result.error is None and result.result == "result-s0"

    asyncio.run(run_short())


def test_skill_concurrency_cap(monkeypatch):
    """8 parallel executions with a slow model call: max 4 in flight, all succeed."""
    from backend.skills.executor import SkillExecutor

    skill = _skill_def("slow", template="Slow task")
    executor = _executor_with(monkeypatch, [skill])
    state = {"current": 0, "max": 0}

    async def slow_retry(_self, prompt, skill_def):
        state["current"] += 1
        state["max"] = max(state["max"], state["current"])
        try:
            await asyncio.sleep(0.05)
            return "ok", "model"
        finally:
            state["current"] -= 1

    async def run():
        with patch.object(SkillExecutor, "_execute_with_retry", slow_retry):
            results = await asyncio.gather(
                *[executor.execute("slow", {}) for _ in range(8)])
        assert all(r.error is None and r.result == "ok" for r in results)
        assert state["max"] <= 4
        assert state["max"] >= 2  # the cap binds (not purely sequential)

    asyncio.run(run())


def test_skill_retry_cap_counts_attempts(monkeypatch):
    """A transient model failure is retried exactly RETRY_ATTEMPTS times, then errors."""
    import backend.llm as llm_mod
    import backend.skills.executor as ex_mod

    skill = _skill_def("flaky", template="Flaky task")
    executor = _executor_with(monkeypatch, [skill])
    monkeypatch.setattr(ex_mod, "RETRY_MIN_WAIT", 0.01)
    monkeypatch.setattr(ex_mod, "RETRY_MAX_WAIT", 0.01)
    attempts = {"n": 0}

    class _FakeSession:
        async def __aenter__(self):
            return object()

        async def __aexit__(self, *args):
            return False

    monkeypatch.setattr(ex_mod, "AsyncSessionLocal", _FakeSession)

    async def fake_model_id(db):
        return "model-x"

    async def failing_stream(*args, **kwargs):
        attempts["n"] += 1
        raise ConnectionError("boom")
        yield  # unreachable — makes this an async generator

    monkeypatch.setattr(llm_mod, "default_model_id", fake_model_id)
    monkeypatch.setattr(llm_mod, "stream_completion", failing_stream)

    async def run():
        result = await executor.execute("flaky", {})
        assert result.error is not None
        assert "Network error" in result.error

    asyncio.run(run())
    assert attempts["n"] == 3


def test_skill_chain_step_cap(monkeypatch):
    """A 21-step chain executes nothing; a 20-step chain runs."""
    from backend.skills.executor import SkillExecutor

    # Each step skill must declare the context keys it receives:
    # execute_chain forwards {skill}_result, and _validate_params
    # forbids undeclared parameters (the agent-behaviour chain test
    # proves the same rule for two steps).
    skills = []
    for i in range(21):
        params = [{"name": f"step{j}_result", "type": "string",
                   "required": False, "default": ""}
                  for j in range(i)]
        skills.append(_skill_def(f"step{i}", params=params,
                                 template=f"Step {i}"))
    executor = _executor_with(monkeypatch, skills)
    calls: list[str] = []

    async def fake_retry(_self, prompt, skill_def):
        calls.append(skill_def.id)
        return "ok", "model"

    async def run():
        with patch.object(SkillExecutor, "_execute_with_retry", fake_retry):
            over = await executor.execute_chain(
                [{"skill": f"step{i}", "params": {}} for i in range(21)])
            assert len(over) == 1
            assert over[0].error is not None
            assert "21 steps (max 20)" in over[0].error
            assert calls == []
            within = await executor.execute_chain(
                [{"skill": f"step{i}", "params": {}} for i in range(20)])
            assert len(within) == 20
            assert all(r.error is None for r in within), within
            assert len(calls) == 20

    asyncio.run(run())


# ================================================================== SG-0111
def test_failed_script_run_leaves_state_intact_and_retry_succeeds(
        client, tmp_path, monkeypatch):
    """Failing script -> state intact -> update to fixed source -> run succeeds."""
    from backend.skills.verify import compute_skill_hash, read_lock
    _patch_skill_roots(monkeypatch, tmp_path)
    h = _auth_headers(client)
    src = _skill_source(tmp_path, "sk-recover",
                        script_body="import sys\nprint('boom-fail', file=sys.stderr)\nsys.exit(1)\n")
    assert _install_skill(client, h, src).status_code == 200
    import backend.skills.verify as verify_mod
    installed = verify_mod.USER_SKILLS_ROOT / "sk-recover"
    hash_before = compute_skill_hash(installed)
    lock_before = read_lock().get("sk-recover", {}).get("hash")
    r = _run_with_approval(client, h, "sk-recover")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["returncode"] == 1
    assert "boom-fail" in body["stderr"]
    # No partial/corrupt state: dir + lock byte-identical after the failure.
    assert compute_skill_hash(installed) == hash_before
    assert read_lock().get("sk-recover", {}).get("hash") == lock_before
    # Recovery: update to the fixed source, re-request approval, re-run.
    (src / "scripts" / "run.py").write_text("print('fixed-ok')\n", encoding="utf-8")
    r = client.post("/api/skills/sk-recover/update",
                    json={"source": str(src), "version": "1.0.1"}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["changed"] is True
    r = _run_with_approval(client, h, "sk-recover")
    assert r.status_code == 200, r.text
    assert r.json()["returncode"] == 0
    assert r.json()["stdout"].strip() == "fixed-ok"


def test_failing_script_stderr_is_redacted(client, tmp_path, monkeypatch):
    """A secret printed to a failing script's stderr never reaches the caller."""
    _patch_skill_roots(monkeypatch, tmp_path)
    h = _auth_headers(client)
    src = _skill_source(tmp_path, "sk-redact",
                        script_body="import sys\nprint('api_key=supersecretvalue123', file=sys.stderr)\nsys.exit(1)\n")
    assert _install_skill(client, h, src).status_code == 200
    r = _run_with_approval(client, h, "sk-redact")
    assert r.status_code == 200, r.text
    assert "supersecretvalue123" not in r.json()["stderr"]
    assert "***REDACTED***" in r.json()["stderr"]


def test_chain_failure_is_visible_and_retry_succeeds(monkeypatch):
    """A failing chain step records an error (never a partial result);
    a downstream step can observe it, and a corrected re-run succeeds."""
    from backend.skills.executor import SkillExecutor
    from backend.skills.router import SkillRouter

    intstep = _skill_def(
        "intstep",
        params=[{"name": "count", "type": "integer", "required": True}],
        template="Count {{count}}")
    observe = _skill_def(
        "observe",
        params=[{"name": "intstep_error", "type": "string", "required": False,
                 "default": ""},
                # Declared so the successful retry's forwarded result is
                # accepted (unrelated context keys are rejected by
                # _validate_params — the chain rule, not a test artifact).
                {"name": "intstep_result", "type": "string", "required": False,
                 "default": ""}],
        template="Saw {{intstep_error}}")
    executor = _executor_with(monkeypatch, [intstep, observe])
    router = SkillRouter.__new__(SkillRouter)
    router.executor = executor
    router.history = []
    seen_prompts: dict[str, str] = {}

    async def fake_retry(_self, prompt, skill):
        seen_prompts[skill.id] = prompt
        return f"result-{skill.id}", "model"

    async def run():
        with patch.object(SkillExecutor, "_execute_with_retry", fake_retry):
            bad = await router.chain([
                {"skill": "intstep", "params": {"count": "not-an-int"}},
                {"skill": "observe", "params": {}},
            ])
            assert len(bad) == 2
            assert bad[0].error is not None
            assert "Parameter validation failed" in bad[0].error
            # The failure is visible downstream (error, not a result),
            # and the downstream step still runs on the error text.
            assert bad[1].error is None and bad[1].result == "result-observe"
            assert "Parameter validation failed" in seen_prompts["observe"]
            assert "intstep" not in seen_prompts.get("intstep", "")
            # Retry with corrected params: both steps succeed, and the
            # history holds the failed run and the successful retry.
            good = await router.chain([
                {"skill": "intstep", "params": {"count": "5"}},
                {"skill": "observe", "params": {}},
            ])
            assert all(r.error is None for r in good)
            assert good[0].result == "result-intstep"
        errors = [r for r in router.history if r.error]
        assert len(errors) == 1 and errors[0].skill_id == "intstep"
        assert len(router.history) == 4

    asyncio.run(run())


def test_executor_error_is_redacted(monkeypatch):
    """A secret inside a failing model-call error is redacted before return."""
    from backend.skills.executor import SkillExecutor

    skill = _skill_def("secretive", template="Secret task")
    executor = _executor_with(monkeypatch, [skill])

    async def raising(_self, prompt, skill_def):
        raise ValueError("boom api_key=supersecretvalue123")

    async def run():
        with patch.object(SkillExecutor, "_execute_with_retry", raising):
            result = await executor.execute("secretive", {})
            assert result.error is not None
            assert "supersecretvalue123" not in result.error
            assert "***REDACTED***" in result.error

    asyncio.run(run())
