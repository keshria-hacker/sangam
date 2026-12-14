"""Phase D P3-71 (#91 mechanisms): executable skill assertions checked
before a learned procedure runs, versioned skill saves with a
changelog instead of silent overwrite, and worst-case cost estimation
that refuses a run BEFORE the model call when spent + estimate would
cross a hard-stop budget cap.

Routing index / permission tiers / append-only memory gardener were
verified already-have (progressive_injection, permission_policy +
shell-guard tiers + typed decisions, memory/log.py) — see the batch
file decisions D-P3-71-1/5/6; nothing rebuilt for those.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path
from unittest.mock import patch

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


# ---------------------------------------------------------- assertions DSL
def test_assertion_dsl_forms():
    from backend.skills.assertions import check_assertions

    declared = [
        "param:topic non-empty",
        "param:depth >= 1",
        "param:format in [pdf, docx]",
        "param:mode == deep",
        "tool:web_search available",
    ]
    ok = check_assertions(
        declared, {"topic": "x", "depth": 2, "format": "pdf", "mode": "deep"},
        available_tools=["web_search"])
    assert ok["ok"] and ok["failed"] == []

    bad = check_assertions(
        declared, {"topic": "", "depth": 0, "format": "txt", "mode": "fast"},
        available_tools=[])
    assert not bad["ok"]
    assert len(bad["failed"]) == 5
    reasons = " ".join(r["reason"] for r in bad["results"])
    assert "empty" in reasons and "not available" in reasons


def test_assertion_invalid_syntax_fails_closed():
    from backend.skills.assertions import check_assertions, parse_assertion

    for raw in ["topic is set", "param:topic", "param:topic ~= 1",
                "param:topic in []", "eval(1)", ""]:
        with pytest.raises(ValueError):
            parse_assertion(raw)
    verdict = check_assertions(["nonsense"], {})
    assert verdict["ok"] is False  # unparseable guard = no run
    # Ordering against a non-number fails closed, never guesses.
    verdict = check_assertions(["param:x >= 1"], {"x": "abc"})
    assert verdict["ok"] is False


def test_executor_refuses_before_model_call_on_failed_assertion():
    from backend.skills.executor import SkillExecutor
    from backend.skills.registry import (
        InvocationType,
        SkillCategory,
        SkillDefinition,
        SkillParameter,
        get_registry,
    )

    registry = get_registry()
    saved = dict(registry.skills)
    registry.skills["p371_skill"] = SkillDefinition(
        id="p371_skill", name="P371", category=SkillCategory.MISC,
        invocation=InvocationType.BOTH, description="t",
        parameters=[SkillParameter(
            name="depth", type="integer", required=True,
            description="depth")],
        prompt_template="Do it",
        assertions=["param:depth >= 2"],
    )
    calls = []

    async def fake_retry(_self, prompt, skill):
        calls.append(skill.id)
        return "done", "model"

    try:
        executor = SkillExecutor()
        with patch.object(SkillExecutor, "_execute_with_retry", fake_retry):
            refused = asyncio.run(executor.execute("p371_skill", {"depth": 1}))
            allowed = asyncio.run(executor.execute("p371_skill", {"depth": 3}))
    finally:
        registry.skills = saved
    assert refused.error and "assertion failed" in refused.error
    assert "param:depth >= 2" in refused.error
    assert allowed.error is None and allowed.result == "done"
    assert calls == ["p371_skill"]  # model called only for the allowed run


def test_assertions_frontmatter_parsed_and_checked(tmp_path):
    from backend.skills.registry import SkillRegistry
    from backend.skills.verify import run_skill_checks

    skill_dir = tmp_path / "guarded"
    skill_dir.mkdir()
    (skill_dir / "SKILL.md").write_text(
        "---\nid: guarded\nname: Guarded\ndescription: d\n"
        "category: misc\ninvocation: both\n"
        "assertions:\n  - \"param:topic non-empty\"\n---\n\n# Body\n",
        encoding="utf-8")
    registry = SkillRegistry(skills_root=tmp_path)
    assert registry.get("guarded").assertions == ["param:topic non-empty"]
    checks = {c["check"]: c for c in run_skill_checks(skill_dir)["checks"]}
    assert checks["assertions"]["status"] == "passed"
    assert checks["frontmatter-keys"]["status"] == "passed"

    (skill_dir / "SKILL.md").write_text(
        "---\nid: guarded\nname: Guarded\ndescription: d\n"
        "category: misc\ninvocation: both\n"
        "assertions:\n  - \"whenever it feels right\"\n---\n\n# Body\n",
        encoding="utf-8")
    checks = {c["check"]: c for c in run_skill_checks(skill_dir)["checks"]}
    assert checks["assertions"]["status"] == "failed"


# ------------------------------------------------------- versioned saves
def test_draft_save_archives_prior_and_changelogs(tmp_path):
    from backend.skills.creator import draft_skill
    from backend.skills.versioning import read_changelog

    skill_dir = tmp_path / "my-skill"
    draft_skill(skill_dir, "My Skill", "first", "# V1 body")
    first_text = (skill_dir / "SKILL.md").read_text(encoding="utf-8")
    draft_skill(skill_dir, "My Skill", "second", "# V2 body\nmore",
                note="tighten steps")
    entries = read_changelog(skill_dir)
    assert [e["seq"] for e in entries] == [1, 2]
    assert entries[0]["prior_sha256"] is None
    assert entries[1]["note"] == "tighten steps"
    archive = skill_dir / ".skill-history" / entries[1]["archive"]
    assert archive.read_text(encoding="utf-8") == first_text
    # Identical re-save is not a new version.
    draft_skill(skill_dir, "My Skill", "second", "# V2 body\nmore")
    assert len(read_changelog(skill_dir)) == 2


def test_install_over_existing_records_changelog_and_hash_stable(
        tmp_path, monkeypatch):
    from backend.skills import verify
    from backend.skills.versioning import read_changelog

    monkeypatch.setattr(verify, "USER_SKILLS_ROOT", tmp_path / "installed")
    monkeypatch.setattr(verify, "LOCK_FILE", tmp_path / "skills-lock.json")
    source = tmp_path / "src" / "demo-skill"
    source.mkdir(parents=True)

    def write(body):
        (source / "SKILL.md").write_text(
            "---\nid: demo-skill\nname: Demo\ndescription: d\n"
            f"category: misc\ninvocation: both\n---\n\n{body}\n",
            encoding="utf-8")

    write("# V1")
    first = verify.install_skill(source, version="1.0.0")
    assert first["changelog_entry"] is None  # first install, no prior
    write("# V2 changed")
    second = verify.install_skill(source, version="1.0.1")
    assert second["changelog_entry"]["seq"] == 1
    dest = tmp_path / "installed" / "demo-skill"
    entries = read_changelog(dest)
    assert len(entries) == 1 and "1.0.1" in entries[0]["note"]
    archive = dest / ".skill-history" / entries[0]["archive"]
    assert "# V1" in archive.read_text(encoding="utf-8")
    # History is not bundle content: lock verification still passes,
    # and an identical reinstall records nothing new.
    assert verify.verify_lock()[0]["status"] == "ok"
    third = verify.install_skill(source, version="1.0.1")
    assert third["changelog_entry"] is None
    assert len(read_changelog(dest)) == 1
    assert verify.verify_lock()[0]["status"] == "ok"


# ------------------------------------------------- worst-case cost refusal
def test_worst_case_estimate_shape_and_unknown_price():
    from backend.run_guardrails import worst_case_estimate

    est = worst_case_estimate("x" * 400, steps=3, model_id="no-such-model-xyz")
    assert est["estimated_input_tokens"] == 300  # 100 prompt tokens x 3 steps
    assert est["estimated_output_tokens"] == 3 * 4096
    assert est["estimated_tokens"] == 300 + 3 * 4096
    assert est["estimated_cost_usd"] is None  # unknown price never invented


async def _setup_db_async(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path}/p371-test.db")
    reset_engine_for_testing()
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


@pytest.mark.asyncio
async def test_check_budget_refuses_on_worst_case_crossing(tmp_path, monkeypatch):
    await _setup_db_async(tmp_path, monkeypatch)
    from backend.database import AsyncSessionLocal
    from backend.run_guardrails import RunBudget, check_budget

    async with AsyncSessionLocal() as db:
        db.add(RunBudget(id="bud-p371", user_id="u1", scope="global",
                         scope_id="", token_cap=1000, cost_cap_usd=1.0,
                         spent_tokens=900, spent_cost_usd=0.95))
        await db.commit()
        # Ledger alone is under both caps: allowed (pre-P3-71 behaviour).
        assert (await check_budget(db, "u1", "global", None)).allowed
        # Worst case crosses the token cap: refused before the call.
        verdict = await check_budget(db, "u1", "global", None,
                                     estimated_tokens=200)
        assert not verdict.allowed
        assert "worst-case" in verdict.reason
        assert "Refused before the model call" in verdict.reason
        assert verdict.estimated_tokens == 200
        # Worst case crosses only the cost cap: also refused.
        verdict = await check_budget(db, "u1", "global", None,
                                     estimated_tokens=10,
                                     estimated_cost_usd=0.10)
        assert not verdict.allowed and "spend cap" in verdict.reason
        # Estimate that fits: allowed.
        verdict = await check_budget(db, "u1", "global", None,
                                     estimated_tokens=100,
                                     estimated_cost_usd=0.05)
        assert verdict.allowed
        # Warn-only budget: allowed with the estimate named.
        row = await db.get(RunBudget, "bud-p371")
        row.hard_stop = False
        await db.commit()
        verdict = await check_budget(db, "u1", "global", None,
                                     estimated_tokens=5000)
        assert verdict.allowed and "warn-only" in (verdict.warning or "")


def test_code_agent_run_refused_before_provider_on_worst_case(
        tmp_path, monkeypatch):
    """Deterministic route test: spent is ZERO (ledger under cap), but
    the worst-case estimate crosses the token cap, so the run is
    refused with 429 before any provider invocation."""
    monkeypatch.setenv("SANGAM_MOCK_PROVIDER", "1")
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path}/p371-route.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    client = TestClient(create_app())
    creds = {"username": "p371_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}
    # Cap far below one step's worst case (4096 output tokens), spent 0.
    r = client.post("/api/run-budgets",
                    json={"scope": "global", "token_cap": 100},
                    headers=headers)
    assert r.status_code == 201, r.text
    r = client.post("/api/code-agent/run",
                    json={"task": "do a thing", "model": "mock::smoke-test"},
                    headers=headers)
    assert r.status_code == 429, r.text
    assert "worst-case" in r.json()["detail"]
