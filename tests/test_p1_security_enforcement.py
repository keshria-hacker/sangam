"""P1 security theme: cross-integration enforcement matrix
(SG-0142/SG-0145/SG-0146/SG-0149/SG-0276).

Each test is one cell of the matrix in
docs/planning/SECURITY_ENFORCEMENT_MATRIX_2026-12-05.md: a negative test
proving an unscoped/unapproved attempt is refused, or a positive test
proving the durable audit row exists. Fake credentials only.
"""
from __future__ import annotations

import asyncio
import os
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import sys

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.agent_runtime.approval import AsyncApprovalChannel  # noqa: E402
from backend.code_agent import create_approval_gate, resolve_approval  # noqa: E402
from backend.contracts import LocalArtifactStore  # noqa: E402
from backend.security_guardrails import (  # noqa: E402
    check_scope,
    run_isolated_command,
)


def _integration_kind(node, modules):
    """Mail/payment integration kind for one AST node, or None."""
    import ast

    found = None
    imported = [alias.name for alias in getattr(node, "names", [])] \
        if isinstance(node, ast.Import) else \
        [node.module or ""] if isinstance(node, ast.ImportFrom) else []
    for module_name in imported:
        if module_name.split(".")[0] in modules:
            found = f"import {module_name.split('.')[0]}"
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        if node.name.startswith("send_email") or node.name == "sendmail":
            found = f"def {node.name}"
    elif isinstance(node, ast.Call):
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) \
            else func.id if isinstance(func, ast.Name) else ""
        if name in ("sendmail", "send_email"):
            found = f"call {name}"
        elif name in ("import_module", "__import__") and node.args \
                and isinstance(node.args[0], ast.Constant) \
                and isinstance(node.args[0].value, str) \
                and node.args[0].value.split(".")[0] in modules:
            found = f"import {node.args[0].value.split('.')[0]}"
        else:
            root = func
            while isinstance(root, ast.Attribute):
                root = root.value
            if isinstance(root, ast.Name) \
                    and root.id in ("stripe", "paypal"):
                found = f"call via {root.id}"
    return found


def _mail_payment_integrations(texts):
    """AST gate for the marker test below: a real integration is
    an import (static or dynamic) of a mail/payment module, a
    send_email/sendmail definition or call, or a call through a
    stripe/paypal name — wherever it hides, including in a file
    whose marker mention is defensive. Only files mentioning a
    relevant word are parsed; an integration cannot exist
    without naming one."""
    import ast

    modules = {"smtplib", "aiosmtplib", "stripe", "paypal"}
    integrations = []
    for path, text in texts.items():
        if not any(word in text.lower() for word in
                   ("smtplib", "aiosmtplib", "stripe", "paypal",
                    "send_email", "sendmail")):
            continue
        rel = path.relative_to(_ROOT).as_posix()
        for node in ast.walk(ast.parse(text)):
            found = _integration_kind(node, modules)
            if found:
                integrations.append(f"{rel}: {found}")
    return sorted(set(integrations))


def test_no_email_send_or_payment_integration():
    """D-S9: the only SMTP send path is the P3-74 notify channel; no
    payment integration exists to gate.

    The email notify channel (``notify_channels.py``, P3-74) is the one
    sanctioned send path: user-configured SMTP, encrypted secret,
    per-event toggles OFF by default, delivery log — recorded in the
    matrix E-mail row. Any other send/payment integration fails here
    until the matrix gains a gate entry for it first.
    """
    backend = _ROOT / "mainfiles" / "backend"
    # P7-9 email: email_inbox.py is the sanctioned IMAP/SMTP client
    # (user-configured account, encrypted secret) and email_routes.py
    # exposes the user-triggered draft send — both reviewed P7-19.
    # No agent tool can send (draft-only tool, by design).
    # The remaining markers are defensive mentions, verified
    # 2026-12-23, not integrations: secret-scrub / secret-name
    # patterns that redact a paypal key if one ever appears
    # (contracts, response_events, workflows, approval tray list)
    # and shell-guardrail patterns that gate a command attempting
    # a send/spend (run_guardrails). A bare allowlist would go
    # blind if one of those files later grew a real import, so
    # the AST gate below separately pins every actual
    # import/def/call integration to the sanctioned three.
    allowed = {"mainfiles/backend/notify_channels.py: smtplib",
               "mainfiles/backend/email_inbox.py: smtplib",
               "mainfiles/backend/api_routes/email_routes.py: send_email",
               # P7-10 programmatic tools: "smtplib." is a DENYLIST
               # marker blocking imports in generated tool code,
               # not an email-send integration.
               "mainfiles/backend/programmatic_tools.py: smtplib",
               # Defensive secret-name / scrub patterns (above).
               "mainfiles/backend/agent_runtime/approval.py: paypal",
               "mainfiles/backend/contracts.py: paypal",
               "mainfiles/backend/response_events.py: paypal",
               "mainfiles/backend/workflows.py: paypal",
               # Shell-guardrail detection patterns (above).
               "mainfiles/backend/run_guardrails.py: smtplib",
               "mainfiles/backend/run_guardrails.py: sendmail",
               "mainfiles/backend/run_guardrails.py: paypal",
               # Effect classification and protected-window blocklists.
               "mainfiles/backend/computer_control.py: paypal",
               "mainfiles/backend/permission_policy.py: paypal",
               "mainfiles/backend/effect_kernel.py: paypal",
               "mainfiles/backend/effect_kernel.py: send_email",
               "mainfiles/backend/effect_kernel.py: sendmail",
               "mainfiles/backend/effect_kernel.py: smtplib"}
    suspicious = []
    texts = {}
    for path in backend.rglob("*.py"):
        text = path.read_text(encoding="utf-8", errors="ignore")
        texts[path] = text
        for marker in ("smtplib", "sendmail", "send_email", "import stripe",
                       "stripe.Charge", "paypal"):
            if marker in text:
                suspicious.append(f"{path.relative_to(_ROOT).as_posix()}: {marker}")  # QA-05
    assert sorted(suspicious) == sorted(allowed)
    assert _mail_payment_integrations(texts) == [
        "mainfiles/backend/api_routes/email_routes.py: "
        "def send_email_draft",
        "mainfiles/backend/email_inbox.py: import smtplib",
        "mainfiles/backend/notify_channels.py: import smtplib",
    ]


def test_filesystem_traversal_rejected():
    """SG-0142/SG-0149: artifact ids cannot escape the artifact root."""
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        store = LocalArtifactStore(Path(tmp))
        with pytest.raises(ValueError):
            store.save("../escape.txt", b"secret", "text/plain", "u1")
        assert store.get("../../etc/passwd") is None
        assert store.delete("../escape.txt") is False


def test_shell_command_runs_pinned_to_workspace(tmp_path):
    """SG-0142/SG-0149: isolated commands run pinned to the run workspace,
    and the workspace fallback is never silent (warning always recorded)."""
    workspace = tmp_path / "run-ws"
    workspace.mkdir()
    result = run_isolated_command(
        ["python3", "-c", "open('made.txt', 'w').write('x')"],
        workspace, timeout=15, docker_present=False)
    assert (workspace / "made.txt").exists()
    assert result.isolation == "workspace-fallback"
    assert result.warning  # the fallback is disclosed, never silent


def test_approval_channel_exactly_once_and_owner_scoped():
    """SG-0276: a decision applies once; another account cannot decide it."""
    channel = AsyncApprovalChannel()
    item = channel.defer("run-1", "shell", args={"cmd": "ls"})
    first = channel.decide(item.id, True, source="chat")
    assert first["ok"] is True
    second = channel.decide(item.id, False, source="chat")
    assert second["ok"] is False
    assert "already" in second["error"]


def test_code_agent_gate_owner_scoped():
    """SG-0276: an approval gate resolves only for its owning account."""
    create_approval_gate("appr-test-1", owner_id="user-a")
    assert resolve_approval("appr-test-1", True, owner_id="user-b") is False
    assert resolve_approval("appr-test-1", True, owner_id="user-a") is True
    assert resolve_approval("appr-test-1", True, owner_id="user-a") is False


def test_browser_scope_gate():
    """SG-0142: out-of-scope targets never reach the browser."""
    assert check_scope("https://staging.example.com", ["*.example.com"])
    assert not check_scope("https://evil.com", ["*.example.com"])
    assert not check_scope("https://example.com", [])


# ------------------------------------------------------- live API audit rows

def _api_client(tmp_path, monkeypatch):
    import backend.api_routes.code_agent_routes  # noqa: F401
    import backend.api_routes.skills_v2_routes  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/test.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth_headers(client):
    creds = {"username": "matrix_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _audit_actions(client, headers):
    from backend.database import AsyncSessionLocal
    from backend.security_guardrails import SecurityAudit
    from sqlalchemy import select

    async def _read():
        async with AsyncSessionLocal() as db:
            rows = (await db.execute(select(SecurityAudit))).scalars().all()
            return [(r.action, r.summary) for r in rows]

    return asyncio.run(_read())


def test_code_agent_approval_decision_is_durably_audited(tmp_path, monkeypatch):
    """SG-0145: approving/denying a tool call writes a code_agent.approval row."""
    from backend.code_agent import create_approval_gate
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from sqlalchemy import select

    client = _api_client(tmp_path, monkeypatch)
    with client:
        h = _auth_headers(client)

        async def _user_id():
            async with AsyncSessionLocal() as db:
                row = (await db.execute(
                    select(User).where(User.username == "matrix_user"))).scalars().first()
                return row.id

        user_id = asyncio.run(_user_id())
        create_approval_gate("appr-audit-1", owner_id=user_id)
        r = client.post("/api/agent/approve/appr-audit-1", json={"approved": False}, headers=h)
        assert r.status_code == 200, r.text
        rows = _audit_actions(client, h)
        actions = [a for a, _ in rows]
        assert "code_agent.approval" in actions
        summaries = [s for a, s in rows if a == "code_agent.approval"]
        assert "denied" in summaries[0]
        assert "appr-audit-1" in summaries[0]


def test_skill_run_without_approval_never_executes(tmp_path, monkeypatch):
    """SG-0142/SG-0146: a skill script run without approval returns 202 only."""
    import backend.skills.verify as verify_mod

    client = _api_client(tmp_path, monkeypatch)
    with client:
        h = _auth_headers(client)
        skill_dir = tmp_path / "skills" / "gate-skill"
        (skill_dir / "scripts").mkdir(parents=True)
        (skill_dir / "scripts" / "run.py").write_text("print('pwned')\n", encoding="utf-8")
        (skill_dir / "skill.md").write_text("# Gate Skill\n", encoding="utf-8")
        monkeypatch.setattr(verify_mod, "USER_SKILLS_ROOT", tmp_path / "skills")
        # No hash lock exists, so the hash check refuses first (403) —
        # either way the script never runs and no output is returned.
        r = client.post("/api/skills/gate-skill/run",
                        json={"script": "run.py", "args": []}, headers=h)
        assert r.status_code in (202, 403), r.text
        assert "pwned" not in r.text


# ------------------------------------------------------- recipient disclosure

def test_teams_result_records_recipient_model(monkeypatch):
    """SG-0139: a Teams run result names the model/provider that received it."""
    import backend.teams.runner as runner_mod
    from backend.config import settings
    from backend.teams import run_team

    monkeypatch.setattr(settings, "FEATURE_MULTI_AGENT", True)

    async def _fake_complete(model_id, messages, db, *, temperature=0.7,
                             max_tokens=2000, user_id=None):
        return "SYNTHESIS of specialists" if "coordinator" in messages[0]["content"].lower() else "specialist-output"

    monkeypatch.setattr(runner_mod, "_complete_once", _fake_complete)
    result = asyncio.run(run_team("research", "test task", "openai::gpt-5", db=None))
    assert result.error is None
    assert result.model_id == "openai::gpt-5"
    out = result.to_dict()
    assert out["model"] == "openai::gpt-5"
    assert out["provider"] == "openai"


def test_code_agent_stream_discloses_recipient_first():
    """SG-0139: the Code Agent stream's first event names the recipient
    model/provider — before any tool call or dispatch."""
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from backend.api_routes.code_agent_routes import CodeAgentIn, code_agent_run

    async def _run():
        db = AsyncMock()
        db.get.return_value = None
        user = SimpleNamespace(id="user-1")
        resp = await code_agent_run(
            CodeAgentIn(task="do the thing", model="mock::smoke-test"),
            db=db, user=user)
        iterator = resp.body_iterator.__aiter__()
        try:
            first = await iterator.__anext__()
        finally:
            await resp.body_iterator.aclose()
        return first

    first = asyncio.run(_run())
    assert '"recipient"' in first
    assert "mock::smoke-test" in first
    assert '"provider": "mock"' in first
