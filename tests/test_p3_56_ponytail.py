"""Phase 3 P3-56 tests: reuse ladder + review/audit/debt (#41 ponytail).

Covers the deterministic ladder (rung stops, non-negotiable guard,
modes), the rung-2 workspace pre-check, the ponytail finding shape
(what / what goes wrong / fix / if skipped) and its ranking, the
review-text parser, the debt harvest (incl. parity with the
minimalism shortcut scan on .py), the recorded `reuse_ladder` step
on code-agent runs, the ponytail review/audit wrappers, the debt
endpoint, and the registry skill.
"""

from __future__ import annotations

import os
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import sys

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


# --------------------------------------------------------------------------
# Modes
# --------------------------------------------------------------------------


def test_modes_validate_and_capabilities():
    from backend.agent_runtime.ponytail import (
        mode_capabilities,
        mode_prompt_note,
        validate_ponytail_mode,
    )

    assert validate_ponytail_mode("Lite") == "lite"
    assert validate_ponytail_mode(None) == "off"
    assert validate_ponytail_mode("") == "off"
    with pytest.raises(ValueError, match="Unknown ponytail mode"):
        validate_ponytail_mode("extreme")
    assert mode_capabilities("off") == {"ladder": False, "review": False, "audit_hooks": False}
    assert mode_capabilities("lite") == {"ladder": True, "review": False, "audit_hooks": False}
    assert mode_capabilities("full") == {"ladder": True, "review": True, "audit_hooks": False}
    assert mode_capabilities("ultra") == {"ladder": True, "review": True, "audit_hooks": True}
    # off = current behaviour: no extra prompt text at all.
    assert mode_prompt_note("off") == ""
    assert "reuse ladder" in mode_prompt_note("lite").lower()
    assert "review" in mode_prompt_note("full").lower()
    assert "audit hooks" in mode_prompt_note("ultra").lower()


# --------------------------------------------------------------------------
# Ladder decisions
# --------------------------------------------------------------------------


def test_ladder_stops_at_rung_2_when_code_already_exists():
    from backend.agent_runtime.ponytail import decide_rung

    decision = decide_rung(
        codebase_hits=[
            {
                "file": "helpers.py",
                "line": 12,
                "symbol": "format_review_finding",
                "text": "def format_review_finding(",
            }
        ]
    )
    assert decision["rung"] == 2
    assert decision["name"] == "codebase"
    assert decision["needs_test"] is False
    assert decision["rejected_rung"] is None
    assert "helpers.py:12" in decision["evidence"]


def test_ladder_stops_at_rung_3_for_stdlib_and_rung_1_when_unneeded():
    from backend.agent_runtime.ponytail import decide_rung

    stdlib = decide_rung(stdlib_candidate="pathlib.Path")
    assert stdlib["rung"] == 3
    assert stdlib["evidence"] == "pathlib.Path"
    assert stdlib["needs_test"] is False
    unneeded = decide_rung(needed=False)
    assert unneeded["rung"] == 1
    assert "Do not build" in unneeded["action"]


def test_ladder_rung_order_and_one_liner():
    from backend.agent_runtime.ponytail import decide_rung

    # stdlib beats platform beats dependency beats one-liner.
    assert (
        decide_rung(
            stdlib_candidate="json",
            platform_candidate="x",
            dependency_candidate="y",
            one_liner=True,
        )["rung"]
        == 3
    )
    assert (
        decide_rung(platform_candidate="os.open", dependency_candidate="y", one_liner=True)["rung"]
        == 4
    )
    assert decide_rung(dependency_candidate="requests", one_liner=True)["rung"] == 5
    assert decide_rung(one_liner=True)["rung"] == 6


def test_ladder_only_reaches_rung_7_for_genuinely_new_logic():
    from backend.agent_runtime.ponytail import decide_rung

    new_logic = decide_rung(has_logic=True)
    assert new_logic["rung"] == 7
    assert new_logic["needs_test"] is True
    no_logic = decide_rung(has_logic=False)
    assert no_logic["rung"] == 7
    assert no_logic["needs_test"] is False


def test_ladder_never_cuts_non_negotiables():
    from backend.agent_runtime.ponytail import decide_rung

    # Planted case: reusing the existing helper would drop validation.
    decision = decide_rung(
        codebase_hits=[{"file": "old.py", "line": 3, "symbol": "save", "text": "def save("}],
        cuts_non_negotiable="validation",
    )
    assert decision["rejected_rung"] == 2
    assert decision["rung"] == 7
    assert "validation" in decision["rejection_reason"]
    assert "kept" in decision["action"]
    # Every non-negotiable area is guarded the same way.
    for area in ("error handling", "security", "accessibility"):
        guarded = decide_rung(stdlib_candidate="x", cuts_non_negotiable=area)
        assert guarded["rejected_rung"] == 3
        assert guarded["rung"] == 7
        assert area in guarded["rejection_reason"]
    with pytest.raises(ValueError, match="safeguard must be kept"):
        decide_rung(one_liner=True, cuts_non_negotiable="speed")


# --------------------------------------------------------------------------
# Deterministic pre-check (rung 2 by workspace grep)
# --------------------------------------------------------------------------


def test_precheck_finds_existing_code_and_records_rung_2(tmp_path):
    from backend.agent_runtime.ponytail import ladder_precheck

    (tmp_path / "helpers.py").write_text(
        "def format_review_finding(severity, check, what):\n    return {}\n"
    , encoding="utf-8")
    decision = ladder_precheck("Use format_review_finding for the new review output", tmp_path)
    assert decision["rung"] == 2
    assert "helpers.py" in decision["evidence"]


def test_precheck_undecided_when_nothing_found_and_honest(tmp_path):
    from backend.agent_runtime.ponytail import ladder_precheck, ladder_step_content

    (tmp_path / "unrelated.py").write_text("x = 1\n", encoding="utf-8")
    decision = ladder_precheck("Build a brand new frobnicate engine", tmp_path)
    assert decision["rung"] is None
    content = ladder_step_content("lite", decision)
    assert "found no existing code" in content
    assert "rungs 3-7" in content
    assert ladder_precheck("anything", None)["rung"] is None


def test_precheck_skips_virtualenvs(tmp_path):
    from backend.agent_runtime.ponytail import find_codebase_reuse

    venv = tmp_path / ".venv-linux" / "lib"
    venv.mkdir(parents=True)
    (venv / "hidden.py").write_text("def secret_helper():\n    pass\n", encoding="utf-8")
    assert find_codebase_reuse(tmp_path, ["secret_helper"]) == []
    (tmp_path / "visible.py").write_text("def secret_helper():\n    pass\n", encoding="utf-8")
    hits = find_codebase_reuse(tmp_path, ["secret_helper"])
    assert len(hits) == 1 and hits[0]["file"] == "visible.py"


# --------------------------------------------------------------------------
# Findings: shape + ranking + parsing
# --------------------------------------------------------------------------

REVIEW_TEXT = """Verdict: block
- [critical] save_user: What: save_user writes the record without validating the email.
Problem: an invalid email is stored and later mail fails silently.
Fix: validate the email before the write and reject with a clear error.
If skipped: bad data spreads to every downstream system.
- [minor] save_user: What: the log line is noisy.
Problem: it logs on every call.
Fix: log at debug level.
If skipped: noisy logs only.
"""


def test_finding_shape_requires_what_fix_and_consequence():
    from backend.agent_runtime.ponytail import ponytail_finding

    finding = ponytail_finding(
        what="save_user skips validation",
        problem="bad data is stored",
        fix="validate before the write",
        if_skipped="bad data spreads",
        severity="critical",
    )
    assert finding["severity"] == "critical"
    for missing in ("what", "problem", "fix", "if_skipped"):
        kwargs = {"what": "w", "problem": "p", "fix": "f", "if_skipped": "s", "severity": "major"}
        kwargs[missing] = "  "
        with pytest.raises(ValueError, match="every part of the review finding"):
            ponytail_finding(**kwargs)
    with pytest.raises(ValueError, match="how serious"):
        ponytail_finding(what="w", problem="p", fix="f", if_skipped="s", severity="cosmic")


def test_findings_ranked_most_important_first_and_stable():
    from backend.agent_runtime.ponytail import (
        normalize_severity,
        ponytail_finding,
        rank_findings,
    )

    assert normalize_severity("Must") == "critical"
    assert normalize_severity("Should") == "major"
    assert normalize_severity("Nice") == "minor"
    findings = [
        ponytail_finding(what="minor one", problem="p", fix="f", if_skipped="s", severity="minor"),
        ponytail_finding(
            what="critical one", problem="p", fix="f", if_skipped="s", severity="critical"
        ),
        ponytail_finding(what="major one", problem="p", fix="f", if_skipped="s", severity="major"),
        ponytail_finding(
            what="critical two", problem="p", fix="f", if_skipped="s", severity="critical"
        ),
    ]
    ranked = rank_findings(findings)
    assert [f["what"] for f in ranked] == ["critical one", "critical two", "major one", "minor one"]


def test_review_text_parses_into_shaped_findings():
    from backend.agent_runtime.ponytail import (
        audit_top_actions,
        format_ponytail_review,
        parse_review_findings,
    )

    findings = parse_review_findings(REVIEW_TEXT)
    assert len(findings) == 2
    assert findings[0]["severity"] == "critical"
    assert findings[0]["what"].startswith("save_user writes")
    assert "validate the email" in findings[0]["fix"]
    assert "bad data spreads" in findings[0]["if_skipped"]
    assert findings[1]["severity"] == "minor"
    rendered = format_ponytail_review(findings, "block")
    assert "verdict: block" in rendered
    assert "Fix:" in rendered and "If skipped:" in rendered
    assert audit_top_actions(findings) == [
        "validate the email before the write and reject with a clear error.",
        "log at debug level.",
    ]
    # Unlabelled prose parses to nothing — never invented findings.
    assert parse_review_findings("Looks fine to me, ship it.") == []
    assert parse_review_findings("") == []


# --------------------------------------------------------------------------
# Debt harvest
# --------------------------------------------------------------------------


def test_debt_harvest_finds_shortcut_comments_and_ranks_rot_first(tmp_path):
    from backend.agent_runtime.ponytail import harvest_debt

    (tmp_path / "a.py").write_text("# shortcut: 100 lines, upgrade when the helper grows\nx = 1\n", encoding="utf-8")
    (tmp_path / "b.js").write_text("// shortcut: 50 lines, no-trigger\nconst y = 2;\n", encoding="utf-8")
    (tmp_path / "c.py").write_text("# shortcut: 10 lines, upgrade when v2 lands\n", encoding="utf-8")
    report = harvest_debt(tmp_path)
    assert report["count"] == 3
    assert report["rot_count"] == 1
    items = report["items"]
    # Rot first, then file order.
    assert items[0]["file"] == "b.js" and items[0]["rot"] is True
    assert items[1]["file"] == "a.py"
    assert items[2]["file"] == "c.py"
    assert items[1]["ceiling"] == "100 lines"
    assert items[1]["trigger"] == "upgrade when the helper grows"
    # Every item carries a resolve action linking to the fix.
    assert "a.py:1" in items[1]["resolve_task"]
    assert "100 lines" in items[1]["resolve_task"]


def test_debt_harvest_matches_minimalism_scan_on_python(tmp_path):
    from backend.agent_runtime.ponytail import harvest_debt
    from backend.skills.minimalism import scan_shortcuts

    (tmp_path / "a.py").write_text("# shortcut: 100 lines, upgrade when the helper grows\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("# shortcut: 5 lines, no-trigger\n", encoding="utf-8")
    mine = harvest_debt(tmp_path)
    theirs = scan_shortcuts(tmp_path)
    assert mine["count"] == theirs["count"] == 2
    assert mine["rot_count"] == theirs["rot_count"] == 1
    assert {(i["file"], i["line"]) for i in mine["items"]} == {
        (s["file"], s["line"]) for s in theirs["shortcuts"]
    }


# --------------------------------------------------------------------------
# Run integration (fake loop / fake reviewers)
# --------------------------------------------------------------------------


class _FakeLoop:
    def __init__(self, answers=None):
        self.calls: list[dict] = []
        self.answers = list(answers or [])

    async def __call__(self, task, model_id, db, **kwargs):  # noqa: ARG002
        self.calls.append({"task": task, "model_id": model_id, **kwargs})
        from backend.code_agent import AgentStep

        yield AgentStep(kind="thought", content="working")
        yield AgentStep(
            kind="answer",
            content=(self.answers.pop(0) if self.answers else "Stage output: fake work done"),
        )


@pytest.mark.asyncio
async def test_code_agent_records_rung_step_when_ladder_on(monkeypatch, tmp_path):
    import backend.code_agent as ca

    fake = _FakeLoop()
    monkeypatch.setattr(ca, "run_agent", fake)
    (tmp_path / "helpers.py").write_text(
        "def format_review_finding(severity, check, what):\n    return {}\n"
    , encoding="utf-8")
    steps = [
        s
        async for s in ca.run_code_agent(
            "Use format_review_finding for the new output",
            "mock::smoke-test",
            db=None,
            ponytail_mode="lite",
            workspace_root=tmp_path,
        )
    ]
    assert steps[0].kind == "reuse_ladder"
    assert steps[0].tool_args["rung"] == 2
    assert steps[0].tool_args["mode"] == "lite"
    assert "rung 2" in steps[0].content
    assert "format_review_finding" in steps[0].content
    # The mode note reaches the model turn.
    assert "Ponytail mode lite" in fake.calls[0]["extra_system"]
    assert steps[-1].kind == "done"


@pytest.mark.asyncio
async def test_code_agent_off_means_no_ladder_step(monkeypatch, tmp_path):
    import backend.code_agent as ca

    fake = _FakeLoop()
    monkeypatch.setattr(ca, "run_agent", fake)
    steps = [
        s
        async for s in ca.run_code_agent(
            "Use format_review_finding", "mock::smoke-test", db=None, workspace_root=tmp_path
        )
    ]
    assert not any(s.kind == "reuse_ladder" for s in steps)
    assert fake.calls[0]["extra_system"] == ""
    with pytest.raises(ValueError, match="Unknown ponytail mode"):
        [
            s
            async for s in ca.run_code_agent(
                "task", "mock::smoke-test", db=None, ponytail_mode="turbo"
            )
        ]


@pytest.mark.asyncio
async def test_ponytail_review_wraps_review_with_structured_step(monkeypatch):
    import backend.code_agent as ca
    from backend.code_agent import AgentStep

    async def fake_review(task, model_id, db, **kwargs):  # noqa: ARG002
        yield AgentStep(kind="done", content=REVIEW_TEXT)

    monkeypatch.setattr(ca, "run_review_agent", fake_review)
    steps = [
        s
        async for s in ca.run_ponytail_review_agent(
            "Review the change to save_user", "mock::smoke-test", db=None
        )
    ]
    assert steps[0].kind == "done"
    review = steps[-1]
    assert review.kind == "review"
    assert review.tool_args["reviewer"] == "ponytail"
    assert review.tool_args["verdict"] == "block"
    assert len(review.tool_args["findings"]) == 2
    assert review.tool_args["findings"][0]["severity"] == "critical"
    assert "Ponytail review" in review.content


@pytest.mark.asyncio
async def test_ponytail_audit_wraps_audit_with_top_actions(monkeypatch):
    import backend.code_agent as ca
    from backend.code_agent import AgentStep

    async def fake_audit(task, model_id, db, **kwargs):  # noqa: ARG002
        yield AgentStep(kind="done", content=REVIEW_TEXT)

    monkeypatch.setattr(ca, "run_audit_agent", fake_audit)
    steps = [
        s
        async for s in ca.run_ponytail_audit_agent(
            "Audit the whole workspace", "mock::smoke-test", db=None
        )
    ]
    review = steps[-1]
    assert review.kind == "review"
    assert review.tool_args["reviewer"] == "ponytail-audit"
    assert len(review.tool_args["top_actions"]) == 2
    assert "Top actions:" in review.content


def test_reuse_ladder_step_is_recorded_on_runs():
    from backend.run_history import _RECORDED_STEP_KINDS, append_step

    assert "reuse_ladder" in _RECORDED_STEP_KINDS
    steps: list[dict] = []
    append_step(
        steps,
        {
            "kind": "reuse_ladder",
            "content": "Reuse ladder (mode lite): stopped at rung 2",
            "tool_args": {"mode": "lite", "rung": 2},
        },
    )
    assert len(steps) == 1 and steps[0]["kind"] == "reuse_ladder"


# --------------------------------------------------------------------------
# Routes: debt endpoint + ponytail validation
# --------------------------------------------------------------------------


def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/p56.db")
    reset_engine_for_testing()

    import asyncio

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth_headers(client):
    creds = {"username": "p56_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


def test_debt_endpoint_lists_planted_shortcut(tmp_path, monkeypatch):
    from backend.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    (tmp_path / "debt.py").write_text("# shortcut: 100 lines, upgrade when the helper grows\n", encoding="utf-8")
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    r = client.get("/api/code-agent/debt", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["count"] == 1
    assert body["items"][0]["file"] == "debt.py"
    assert body["items"][0]["line"] == 1
    assert "debt.py:1" in body["items"][0]["resolve_task"]
    # Unauthenticated stays out (clear the session cookie the
    # register call above set on this client first).
    client.cookies.clear()
    assert client.get("/api/code-agent/debt").status_code in (401, 403)


def test_code_agent_run_rejects_bad_ponytail_mode(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    bad = client.post(
        "/api/code-agent/run",
        headers=headers,
        json={"task": "Do a thing", "model": "mock::smoke-test", "ponytail_mode": "turbo"},
    )
    assert bad.status_code == 422, bad.text
    lifecycle = client.post(
        "/api/code-agent/run",
        headers=headers,
        json={
            "task": "Do a thing",
            "model": "mock::smoke-test",
            "lifecycle": True,
            "ponytail_mode": "lite",
        },
    )
    assert lifecycle.status_code == 422, lifecycle.text


# --------------------------------------------------------------------------
# Registry skill
# --------------------------------------------------------------------------


def test_ponytail_skill_in_registry_and_index():
    import json

    from backend.skills.discovery import discover_skills

    report = discover_skills(_ROOT)
    found = [s for s in report["skills"] if s["id"] == "ponytail"]
    assert len(found) == 1
    assert found[0]["pack"] == "engineering"
    index = json.loads((_ROOT / "mainfiles" / "backend" / "skills" / "index.json").read_text(encoding="utf-8"))
    assert any(s["id"] == "ponytail" for s in index["skills"])
    # The skill fires on its slash commands (parsed file directly:
    # pack skills join the live registry only once the pack is
    # enabled, so discovery — not the live registry — is the source
    # of truth here).
    from backend.code_agent import match_skills
    from backend.skills.registry import _parse_skill_file

    skill = _parse_skill_file(
        _ROOT
        / "mainfiles"
        / "backend"
        / "skills"
        / "packs"
        / "engineering"
        / "skills"
        / "ponytail"
        / "SKILL.md"
    )
    assert skill is not None and skill.id == "ponytail"
    fired = match_skills("/ponytail-review the change to save_user", [skill])
    assert any(getattr(s, "id", "") == "ponytail" for s in fired)


def test_ponytail_skill_passes_skill_checks():
    from backend.skills.verify import run_skill_checks

    skill_dir = (
        _ROOT / "mainfiles" / "backend" / "skills" / "packs" / "engineering" / "skills" / "ponytail"
    )
    report = run_skill_checks(skill_dir)
    assert report["failed"] == 0, report["checks"]
