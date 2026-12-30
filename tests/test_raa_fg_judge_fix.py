"""Round AA F+G judge REJECT fix lane regression tests.

F1 automation/delegated/durable/night runs must not inherit the
owner-session tool context or computer_* tools. F2 floor label is
model-supplied: verify against the element at the coordinates, or
session-scope clicks ask every time; wider spelling variants.
F3 refusal gaps. F4 approval double-execute. F5 typed preview
retained. G6 security-review scan/poc-run owner-session gate.
Defers: restore quarantine of an approved engagement plan, reads
count toward the step cap, paired kill switch allowed.
"""
from __future__ import annotations

import asyncio
import importlib.util
import os
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import pytest  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "raa_f_harness", _ROOT / "tests" / "test_raa_f_computer_control.py")
_f = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_f)
FakeBackend = _f.FakeBackend
_api_client = _f._api_client
_auth = _f._auth
_enable = _f._enable


@pytest.fixture(autouse=True)
def _reset_tool_context():
    yield
    from backend.auth import tool_auth_kind, tool_owner_id

    tool_owner_id.set(None)
    tool_auth_kind.set(None)


def _owner_id():
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from sqlalchemy import select

    async def uid():
        async with AsyncSessionLocal() as db:
            return (await db.execute(select(User.id))).scalar_one()

    return asyncio.run(uid())


def _session_context(owner_id):
    from backend.auth import tool_auth_kind, tool_owner_id

    tool_owner_id.set(owner_id)
    tool_auth_kind.set("session")


# ------------------------------------------------------------------ F2/F3 pure

def test_floor_wider_variants():
    from backend.computer_control import detect_floor

    for label in (
            "Sending", "sending now", "sent items delete", "deletes",
            "deleted", "deleting", "de-lete", "de lete", "s-e-n-d",
            "ｓｅｎｄ", "sénd", "DÉLETE", "Order", "orders",
            "ordering", "confirm order", "Bin", "empty bin",
            "move to bin", "posts", "posting", "publishing",
            "buying", "payments", "paying", "sendmessage",
            "deletenow", "placeorder", "checkout now", "unsubscribe",
            "remove all", "erase everything"):
        assert detect_floor("click", {"target_label": label}), label
    for label in ("Save", "Open", "Search", "Next page", "Bold",
                  "Settings", "Profile"):
        assert detect_floor("click", {"target_label": label}) is None, label


def test_refusal_wider_gaps():
    from backend.computer_control import detect_refusal

    for app in ("command prompt", "Command Prompt", "python",
                "python3", "node", "nodejs", "bitwarden.exe",
                "Bitwarden", "paypal", "PayPal.exe", "netbanking",
                "google pay", "phonepe", "keepassxc", "deno",
                "windows powershell", "git bash"):
        assert detect_refusal("open_app", {"app": app}), app
    assert detect_refusal("open_app", {"app": "notepad"}) is None
    for title in ("Google Pay", "PhonePe - Pay", "Enter PIN",
                  "OTP verification", "HDFC Bank", "SBI netbanking",
                  "ICICI Bank login", "Chase Bank", "Paytm Wallet",
                  "UPI payment", "Enter CVV"):
        assert detect_refusal("type", {"text": "x"},
                              active_title=title), title
        assert detect_refusal("click", {"target_label": "OK"},
                              active_title=title), title
    assert detect_refusal("click", {"target_label": "Save"},
                          active_title="Notes") is None


# ------------------------------------------------------------------ F1

def test_run_now_context_cleared_and_restored(monkeypatch):
    """Run-now executes inline in the owner request; the automation
    body must see no owner-session kind, and the caller's context
    must be restored afterwards."""
    from backend import automations
    from backend.auth import tool_auth_kind

    seen = {}

    async def fake_once(auto, db, due_at=None, scheduled_now=None):
        seen["kind"] = tool_auth_kind.get()
        return {"ok": True}

    monkeypatch.setattr(automations, "_execute_automation_once",
                        fake_once)
    tool_auth_kind.set("session")
    auto = SimpleNamespace(id=None, name="run-now probe")
    result = asyncio.run(automations.execute_automation(auto, None))
    assert result == {"ok": True}
    assert seen["kind"] is None, seen
    assert tool_auth_kind.get() == "session"


def test_run_agent_excludes_computer_tools_without_session(
        tmp_path, monkeypatch):
    from backend import code_agent
    from backend.auth import tool_auth_kind
    from backend.config import settings
    from backend.database import (
        Base,
        get_engine,
        reset_engine_for_testing,
    )

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/fg.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())

    offered = {}

    class Adapter:
        async def complete_with_tools(self, model_id, messages, tools):
            offered["names"] = [
                t.get("function", {}).get("name") for t in tools]
            return SimpleNamespace(
                text="done", tool_calls=[], usage=None)

    async def run(kind):
        tool_auth_kind.set(kind)
        from backend.database import AsyncSessionLocal

        async with AsyncSessionLocal() as db:
            return [step async for step in code_agent.run_agent(
                "hello", "mock::smoke-test", db, user_id="u1",
                tool_names=["computer_click", "computer_stop",
                            "list_notes"],
                provider_adapter=Adapter(),
                max_tools_per_turn=0)]

    asyncio.run(run(None))
    assert not any(str(n).startswith("computer_")
                   for n in offered["names"]), offered
    asyncio.run(run("paired_device"))
    assert not any(str(n).startswith("computer_")
                   for n in offered["names"]), offered
    asyncio.run(run("session"))
    assert "computer_click" in offered["names"], offered


# ------------------------------------------------------------------ F2 verify

class ElementBackend(FakeBackend):
    def __init__(self, element_label="Save"):
        super().__init__()
        self.element_label = element_label

    def element_at(self, x, y):
        if self.element_label is None:
            return None
        return {"label": self.element_label, "password": False}


def _session_client(tmp_path, monkeypatch, backend):
    client, fake = _api_client(tmp_path, monkeypatch, backend=backend)
    headers = _auth(client)
    _enable(client, headers, "per_session")
    client.post("/api/computer-control/session", headers=headers,
                json={"minutes": 15})
    _session_context(_owner_id())
    return client, fake, headers


def test_session_click_label_lie_asks(tmp_path, monkeypatch):
    """Model says 'Save', element at the point says 'Delete'."""
    from backend.tools.computer_tools import computer_click_tool

    _client, fake, _h = _session_client(
        tmp_path, monkeypatch, ElementBackend("Delete"))
    result = asyncio.run(computer_click_tool.handler(
        x=1, y=2, target_label="Save"))
    assert result.get("needs_approval") is True, result
    assert fake.calls == []


def test_session_click_unverifiable_asks(tmp_path, monkeypatch):
    """Platform cannot name the element: session scope is not
    enough for a click — ask every time."""
    from backend.tools.computer_tools import computer_click_tool

    _client, fake, _h = _session_client(
        tmp_path, monkeypatch, ElementBackend(None))
    result = asyncio.run(computer_click_tool.handler(
        x=1, y=2, target_label="Save"))
    assert result.get("needs_approval") is True, result
    assert fake.calls == []


def test_session_click_verified_runs(tmp_path, monkeypatch):
    from backend.tools.computer_tools import computer_click_tool

    _client, fake, _h = _session_client(
        tmp_path, monkeypatch, ElementBackend("Save document"))
    result = asyncio.run(computer_click_tool.handler(
        x=1, y=2, target_label="Save"))
    assert result["ok"] is True, result
    assert ("click", 1, 2, "left", 1) in fake.calls


# ------------------------------------------------------------------ F3 fail closed

def test_password_focus_error_fails_closed(tmp_path, monkeypatch):
    class BoomBackend(ElementBackend):
        def focus_is_password_box(self):
            raise RuntimeError("uia exploded")

    from backend.tools.computer_tools import computer_type_tool

    _client, fake, _h = _session_client(
        tmp_path, monkeypatch, BoomBackend())
    result = asyncio.run(computer_type_tool.handler(text="hello"))
    assert result.get("ok") is not True, result
    assert fake.calls == []


def test_unknown_window_fails_closed_all_actions(
        tmp_path, monkeypatch):
    class UnknownBackend(ElementBackend):
        def active_window(self):
            raise RuntimeError("no foreground")

    from backend.tools.computer_tools import (
        computer_click_tool,
        computer_move_tool,
        computer_open_app_tool,
        computer_screen_tool,
        computer_scroll_tool,
        computer_type_tool,
    )

    _client, fake, _h = _session_client(
        tmp_path, monkeypatch, UnknownBackend())
    for coro in (
            computer_move_tool.handler(x=1, y=2),
            computer_scroll_tool.handler(x=1, y=2, delta=120),
            computer_click_tool.handler(
                x=1, y=2, target_label="Save"),
            computer_type_tool.handler(text="hi"),
            computer_open_app_tool.handler(app="notepad"),
            computer_screen_tool.handler()):
        result = asyncio.run(coro)
        assert result.get("ok") is not True, result
    assert fake.calls == []


# ------------------------------------------------------------------ F4/F5

def test_approval_consumed_when_session_granted_after(
        tmp_path, monkeypatch):
    """Approve per-action, then grant a session, then retry with
    the approval_id: it must be consumed/cancelled, never usable
    for a second execution."""
    from backend.tools.computer_tools import computer_click_tool

    client, fake = _api_client(
        tmp_path, monkeypatch, backend=ElementBackend("Save"))
    headers = _auth(client)
    _enable(client, headers, "per_action")
    _session_context(_owner_id())
    first = asyncio.run(computer_click_tool.handler(
        x=1, y=2, target_label="Save"))
    approval_id = first["approval_id"]
    resp = client.post(
        f"/api/computer-control/pending/{approval_id}/approve",
        headers=headers)
    assert resp.status_code == 200, resp.text
    # Switch to per-session + grant: the approved approval dies.
    _enable(client, headers, "per_session")
    client.post("/api/computer-control/session", headers=headers,
                json={"minutes": 15})
    retry = asyncio.run(computer_click_tool.handler(
        x=1, y=2, target_label="Save", approval_id=approval_id))
    clicks = [c for c in fake.calls if c[0] == "click"]
    assert len(clicks) <= 1, (retry, fake.calls)
    # A second retry with the same approval must not run again
    # under the approval; if it runs at all it is session scope
    # without the approval — so presenting the dead approval
    # must refuse outright.
    again = asyncio.run(computer_click_tool.handler(
        x=1, y=2, target_label="Save", approval_id=approval_id))
    assert again.get("ok") is not True, again
    clicks = [c for c in fake.calls if c[0] == "click"]
    assert len(clicks) <= 1, fake.calls


def test_typed_preview_scrubbed_on_decide_and_stop(
        tmp_path, monkeypatch):
    from backend.tools.computer_tools import computer_type_tool

    client, fake = _api_client(
        tmp_path, monkeypatch, backend=ElementBackend())
    headers = _auth(client)
    _enable(client, headers, "per_action")
    _session_context(_owner_id())
    secret = "my private typed words"
    result = asyncio.run(computer_type_tool.handler(text=secret))
    approval_id = result["approval_id"]
    pending = client.get("/api/computer-control/pending",
                         headers=headers).json()["pending"]
    assert secret in pending[0]["summary"]  # owner sees preview

    def stored_summary():
        conn = sqlite3.connect(tmp_path / "raaf.db")
        row = conn.execute(
            "SELECT summary FROM computer_control_pending "
            "WHERE id=?", (approval_id,)).fetchone()
        conn.close()
        return row[0] if row else ""

    client.post(
        f"/api/computer-control/pending/{approval_id}/deny",
        headers=headers)
    assert secret not in stored_summary()

    # Stop also scrubs a fresh pending preview.
    result = asyncio.run(computer_type_tool.handler(text=secret))
    approval_id = result["approval_id"]
    client.post("/api/computer-control/stop", headers=headers)
    assert secret not in stored_summary()


def test_typed_preview_scrubbed_on_expire(tmp_path, monkeypatch):
    from backend.tools.computer_tools import computer_type_tool

    client, fake = _api_client(
        tmp_path, monkeypatch, backend=ElementBackend())
    headers = _auth(client)
    _enable(client, headers, "per_action")
    _session_context(_owner_id())
    secret = "expiring typed words"
    result = asyncio.run(computer_type_tool.handler(text=secret))
    conn = sqlite3.connect(tmp_path / "raaf.db")
    conn.execute(
        "UPDATE computer_control_pending SET "
        "expires_at='2000-01-01 00:00:00' WHERE id=?",
        (result["approval_id"],))
    conn.commit()
    conn.close()
    client.get("/api/computer-control/pending", headers=headers)
    conn = sqlite3.connect(tmp_path / "raaf.db")
    row = conn.execute(
        "SELECT summary FROM computer_control_pending WHERE id=?",
        (result["approval_id"],)).fetchone()
    conn.close()
    assert secret not in row[0]


# ------------------------------------------------------------------ defers

def test_reads_count_toward_cap(tmp_path, monkeypatch):
    from backend.tools.computer_tools import (
        computer_click_tool,
        computer_screen_tool,
    )

    _client, fake, _h = _session_client(
        tmp_path, monkeypatch, ElementBackend("Save"))
    for _ in range(8):
        result = asyncio.run(computer_screen_tool.handler())
        assert result["ok"] is True, result
    ninth = asyncio.run(computer_click_tool.handler(
        x=1, y=2, target_label="Save"))
    assert ninth.get("needs_approval") is True, ninth
    assert "keep going" in ninth["message"].lower()


def test_paired_kill_switch_allowed(tmp_path, monkeypatch):
    from backend.effect_kernel import paired_device_refusal
    from backend.tools.computer_tools import computer_stop_tool

    assert paired_device_refusal(
        "POST", "/api/computer-control/stop") is None
    assert paired_device_refusal(
        "POST", "/api/computer-control/session")
    client, fake = _api_client(
        tmp_path, monkeypatch, backend=ElementBackend())
    headers = _auth(client)
    _enable(client, headers, "per_session")
    from backend.auth import tool_auth_kind, tool_owner_id

    tool_owner_id.set(_owner_id())
    tool_auth_kind.set("paired_device")
    result = asyncio.run(computer_stop_tool.handler())
    assert result["ok"] is True, result
    status = client.get("/api/computer-control/status",
                        headers=headers).json()
    assert status["enabled"] is False


def test_restore_quarantine_drops_approved_engagement(tmp_path):
    import json

    from backend.restore_quarantine import quarantine_authority_db

    db_path = tmp_path / "restore.db"
    conn = sqlite3.connect(db_path)
    conn.execute(
        "CREATE TABLE hunt_campaigns (id TEXT, scope_json TEXT)")
    scope = {"kind": "own-code", "target": "x",
             "engagement": {"status": "approved",
                            "plan_hash": "abc"}}
    conn.execute("INSERT INTO hunt_campaigns VALUES ('c1', ?)",
                 (json.dumps(scope),))
    conn.commit()
    conn.close()
    counts = quarantine_authority_db(db_path)
    conn = sqlite3.connect(db_path)
    raw = conn.execute(
        "SELECT scope_json FROM hunt_campaigns WHERE id='c1'"
    ).fetchone()[0]
    conn.close()
    assert json.loads(raw)["engagement"]["status"] != "approved"
    assert counts.get("engagement_approvals_dropped", 0) >= 1


# ------------------------------------------------------------------ G6

def test_security_review_scan_poc_owner_session_only():
    from backend.account_security import pat_allows
    from backend.api_routes import security_review_routes as srr
    from backend.effect_kernel import paired_device_refusal
    from fastapi import HTTPException

    for path in ("/security-review/scan",
                 "/security-review/poc-run"):
        assert paired_device_refusal("POST", path), path
        for scopes in (["read"], ["chat"], ["admin-lite"], []):
            assert not pat_allows(scopes, "POST", path), (scopes, path)
    # Handler-level gate: paired/PAT/unknown refused, session ok.
    payload = srr.ScanIn(code="x = 1\n")
    for kind in ("paired_device", "pat", None):
        request = SimpleNamespace(
            state=SimpleNamespace(auth_kind=kind))
        with pytest.raises(HTTPException) as exc:
            asyncio.run(srr.scan_code_review(
                payload, request=request, user=SimpleNamespace(id="u")))
        assert exc.value.status_code == 403
        with pytest.raises(HTTPException) as exc:
            asyncio.run(srr.run_poc_validated_review(
                payload, request=request, user=SimpleNamespace(id="u")))
        assert exc.value.status_code == 403
    request = SimpleNamespace(state=SimpleNamespace(auth_kind="session"))
    result = asyncio.run(srr.scan_code_review(
        payload, request=request, user=SimpleNamespace(id="u")))
    assert isinstance(result, dict)
