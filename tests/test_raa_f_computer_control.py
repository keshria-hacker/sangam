"""RAA-F: safe full computer controller (owner decision 2026-12-27).

Invariants pinned here:
- Born OFF; only the signed-in owner session can enable, grant a
  session, approve, stop or act. Paired phone / PAT refused at the
  route, at the auth floors, and inside agent tools (a paired-phone
  chat must not drive the computer through the model).
- Clicking/typing asks: per-action approval bound to the exact
  action, or an expiring per-session scope the owner grants.
  Delete/send/post/publish/buy/pay ask every time (spelling
  variants included); unknown click targets ask every time.
- Instant stop cancels pending approvals and queued actions;
  Esc-twice / owner grabbing the mouse ends the session scope.
- At most 8 control steps, then Sangam asks to keep going.
- Password boxes and banking/payment contexts are refused plainly;
  terminal/shell windows/apps are refused (run_bash has its own gate).
- Restore quarantine switches it off and revokes the session;
  undo cannot revive it. Every action lands in the audit log,
  typed text itself never does.
- No backend on this computer = plain "not available" state,
  never a fake success. Windows layer is ctypes-only, unproven
  until the owner's laptop (labelled in UI/docs).
"""
from __future__ import annotations

import asyncio
import os
import sqlite3
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


import pytest


@pytest.fixture(autouse=True)
def _reset_tool_context():
    yield
    try:
        from backend.auth import tool_auth_kind, tool_owner_id

        tool_owner_id.set(None)
        tool_auth_kind.set(None)
    except Exception:
        pass


class FakeBackend:
    """Linux test double for the platform layer."""

    name = "fake"
    available = True
    unavailable_reason = ""

    def __init__(self):
        self.calls = []
        self.windows = [
            {"id": "1", "title": "Notes - Notepad", "app": "notepad"},
            {"id": "2", "title": "Inbox - Mail", "app": "mail"},
        ]
        self.active_title = "Notes - Notepad"
        self.elements = ["Save", "Send", "Delete", "Search box"]
        self.focus_is_password = False
        self.cursor = (100, 100)
        self.esc = False
        self.block_event = None

    def screen_size(self):
        return (1920, 1080)

    def screenshot(self):
        self.calls.append(("screenshot",))
        return b"\xff\xd8fakejpeg", "image/jpeg", 1920, 1080

    def list_windows(self):
        return list(self.windows)

    def active_window(self):
        return {"id": "1", "title": self.active_title, "app": "x"}

    def element_texts(self):
        return list(self.elements)

    def element_at(self, x, y):
        # F2 verification double: the element at the point is
        # the Save button unless a test overrides element_label.
        label = getattr(self, "element_label", "Save")
        if label is None:
            return None
        return {"label": label, "password": False}

    def focus_is_password_box(self):
        return self.focus_is_password

    def cursor_pos(self):
        return self.cursor

    def esc_pressed(self):
        return self.esc

    def _record(self, *call):
        self.calls.append(call)
        if self.block_event is not None:
            self.block_event.wait(5)

    def mouse_move(self, x, y):
        self.cursor = (x, y)
        self._record("move", x, y)

    def mouse_click(self, x, y, button="left", clicks=1):
        self.cursor = (x, y)
        self._record("click", x, y, button, clicks)

    def mouse_scroll(self, x, y, delta):
        self.cursor = (x, y)
        self._record("scroll", x, y, delta)

    def mouse_drag(self, x, y, to_x, to_y):
        self.cursor = (to_x, to_y)
        self._record("drag", x, y, to_x, to_y)

    def type_text(self, text):
        self._record("type", text)

    def press_keys(self, keys):
        self._record("keys", tuple(keys))

    def open_app(self, name):
        self._record("open_app", name)

    def focus_window(self, window_id):
        self._record("focus", window_id)


def _api_client(tmp_path, monkeypatch, backend=None):
    from backend import computer_control as cc
    from backend.config import settings
    from backend.database import (
        Base,
        _register_models,
        get_engine,
        reset_engine_for_testing,
    )
    from backend.main import create_app
    from fastapi.testclient import TestClient

    fake = backend if backend is not None else FakeBackend()
    monkeypatch.setattr(cc, "get_backend", lambda: fake)
    _register_models()
    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/raaf.db")
    monkeypatch.setattr(settings, "WORKSPACE_ROOT",
                        tmp_path / "workspace")
    (tmp_path / "workspace").mkdir(exist_ok=True)
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app()), fake


def _auth(client, username="owner1"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _enable(client, headers, mode="per_action"):
    resp = client.put("/api/computer-control/settings", headers=headers,
                      json={"enabled": True, "approval_mode": mode})
    assert resp.status_code == 200, resp.text
    return resp.json()


# ------------------------------------------------------------------
# Pure classification: floor spellings + refusals
# ------------------------------------------------------------------

def test_floor_detection_spelling_variants():
    from backend.computer_control import detect_floor

    for label in ("Send", "send now", "SEND-NOW", "sendNow",
                  "s e n d", "Post", "publish", "Delete", "delete_item",
                  "Remove", "Buy now", "Pay", "checkout", "Place order",
                  "Transfer money", "Share", "Submit"):
        assert detect_floor("click", {"target_label": label}), label
    for label in ("Save", "Open", "Search", "Next page", "Bold"):
        assert detect_floor("click", {"target_label": label}) is None, label
    # Unknown click target asks every time.
    assert detect_floor("click", {}) == "unknown"
    assert detect_floor("click", {"target_label": "  "}) == "unknown"
    # Keys: Enter can send/submit; Delete/Backspace delete.
    assert detect_floor("keys", {"keys": ["enter"]}) == "send"
    assert detect_floor("keys", {"keys": ["ctrl", "enter"]}) == "send"
    assert detect_floor("keys", {"keys": ["delete"]}) == "delete"
    assert detect_floor("keys", {"keys": ["backspace"]}) == "delete"
    assert detect_floor("keys", {"keys": ["ctrl", "s"]}) is None
    # Typing a newline can send/submit.
    assert detect_floor("type", {"text": "hi\n"}) == "send"
    assert detect_floor("type", {"text": "hi"}) is None
    # Ordinary movement is not on the floor.
    assert detect_floor("move", {"x": 1, "y": 2}) is None
    assert detect_floor("scroll", {"x": 1, "y": 2, "delta": 3}) is None


def test_refusal_detection_password_banking_terminal():
    from backend.computer_control import detect_refusal

    assert detect_refusal("type", {"text": "x"},
                          active_title="Sign in - password")
    assert detect_refusal("click", {"target_label": "Password field"},
                          active_title="Login")
    assert detect_refusal("click", {"target_label": "OK"},
                          active_title="My Bank - Accounts")
    assert detect_refusal("screenshot", {},
                          active_title="Checkout - Payment")
    assert detect_refusal("type", {"text": "x"},
                          active_title="Windows PowerShell")
    assert detect_refusal("open_app", {"app": "powershell"})
    assert detect_refusal("open_app", {"app": "cmd"})
    assert detect_refusal("open_app", {"app": "1Password"})
    assert detect_refusal("click", {"target_label": "Save"},
                          active_title="Notes") is None
    assert detect_refusal("open_app", {"app": "notepad"}) is None


def test_auth_floors_refuse_paired_and_pat():
    from backend.account_security import pat_allows
    from backend.effect_kernel import paired_device_refusal

    for method in ("GET", "POST", "PUT", "DELETE"):
        assert paired_device_refusal(method, "/api/computer-control")
    # Kill-switch exception: paired may stop (only removes
    # authority); every other computer-control route refuses.
    assert paired_device_refusal(
        "POST", "/api/v1/computer-control/stop") is None
    assert paired_device_refusal(
        "POST", "/api/v1/computer-control/session")
    for method in ("GET", "POST", "PUT", "DELETE"):
        for scopes in (["read"], ["chat"], ["admin-lite"], []):
            assert not pat_allows(
                scopes, method, "/api/computer-control/settings")


# ------------------------------------------------------------------
# API: born off, owner-only, approval scopes, stop, audit
# ------------------------------------------------------------------

def test_born_off_and_owner_enable_flow(tmp_path, monkeypatch):
    client, fake = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    status = client.get("/api/computer-control/status",
                        headers=headers).json()
    assert status["enabled"] is False
    assert status["approval_mode"] == "per_action"
    assert status["session_active"] is False
    assert "screenshot" in status["privacy_warning"].lower()

    # Acting while off: plain refusal, backend untouched.
    resp = client.post("/api/computer-control/action", headers=headers,
                       json={"action": "click", "x": 5, "y": 5,
                             "target_label": "Save"})
    assert resp.status_code == 403
    assert "off" in resp.json()["detail"].lower()
    assert fake.calls == []

    _enable(client, headers)
    status = client.get("/api/computer-control/status",
                        headers=headers).json()
    assert status["enabled"] is True

    # Owner's own manual action from Settings runs (they clicked it).
    resp = client.post("/api/computer-control/action", headers=headers,
                       json={"action": "windows"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["windows"][0]["title"] == "Notes - Notepad"

    # Stop is the kill switch: off, session revoked.
    resp = client.post("/api/computer-control/stop", headers=headers)
    assert resp.status_code == 200
    status = client.get("/api/computer-control/status",
                        headers=headers).json()
    assert status["enabled"] is False
    assert status["session_active"] is False


def test_per_action_approval_bound_exact_and_single_use(
        tmp_path, monkeypatch):
    client, fake = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    _enable(client, headers, "per_action")

    from backend.auth import tool_auth_kind, tool_owner_id
    from backend.tools.computer_tools import computer_click_tool

    async def call(**kw):
        return await computer_click_tool.handler(**kw)

    # Find owner id via status-independent path: register second call
    # returns same user through login; read id from DB helper.
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from sqlalchemy import select

    async def uid():
        async with AsyncSessionLocal() as db:
            return (await db.execute(select(User.id))).scalar_one()

    owner_id = asyncio.run(uid())
    tool_owner_id.set(owner_id)
    tool_auth_kind.set("session")
    result = asyncio.run(call(x=10, y=20, target_label="Save"))
    assert result["needs_approval"] is True
    assert fake.calls == []
    approval_id = result["approval_id"]

    pending = client.get("/api/computer-control/pending",
                         headers=headers).json()["pending"]
    assert len(pending) == 1
    assert "Save" in pending[0]["summary"]

    # Approving a different action than approved must not run.
    resp = client.post(
        f"/api/computer-control/pending/{approval_id}/approve",
        headers=headers)
    assert resp.status_code == 200
    wrong = asyncio.run(call(x=99, y=99, target_label="Save",
                             approval_id=approval_id))
    assert wrong.get("ok") is not True
    assert fake.calls == []

    # Exact retry runs once; replay does not.
    ok = asyncio.run(call(x=10, y=20, target_label="Save",
                          approval_id=approval_id))
    assert ok["ok"] is True, ok
    assert ("click", 10, 20, "left", 1) in fake.calls
    replay = asyncio.run(call(x=10, y=20, target_label="Save",
                              approval_id=approval_id))
    assert replay.get("ok") is not True
    assert fake.calls.count(("click", 10, 20, "left", 1)) == 1

    # Audit log has the action, no typed secrets concept here.
    activity = client.get("/api/computer-control/activity",
                          headers=headers).json()["activity"]
    assert any(a["action"] == "click" and a["outcome"] == "done"
               for a in activity)


def test_session_scope_expires_and_floor_still_asks(
        tmp_path, monkeypatch):
    client, fake = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    _enable(client, headers, "per_session")

    from backend.auth import tool_auth_kind, tool_owner_id
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from backend.tools.computer_tools import (
        computer_click_tool,
        computer_type_tool,
    )
    from sqlalchemy import select

    async def uid():
        async with AsyncSessionLocal() as db:
            return (await db.execute(select(User.id))).scalar_one()

    tool_owner_id.set(asyncio.run(uid()))
    tool_auth_kind.set("session")

    # No session granted yet: asks.
    result = asyncio.run(computer_click_tool.handler(
        x=1, y=2, target_label="Save"))
    assert result["needs_approval"] is True

    resp = client.post("/api/computer-control/session",
                       headers=headers, json={"minutes": 15})
    assert resp.status_code == 200, resp.text
    assert resp.json()["session_active"] is True

    # Ordinary action runs under the session scope.
    ok = asyncio.run(computer_click_tool.handler(
        x=1, y=2, target_label="Save"))
    assert ok["ok"] is True, ok

    # Floor action asks every time even inside the session.
    floor = asyncio.run(computer_click_tool.handler(
        x=1, y=2, target_label="Send"))
    assert floor["needs_approval"] is True
    assert "send" in floor["message"].lower()

    # Typed text never lands in the audit log.
    ok = asyncio.run(computer_type_tool.handler(text="hello secret"))
    assert ok["ok"] is True
    activity = client.get("/api/computer-control/activity",
                          headers=headers).json()["activity"]
    assert "hello secret" not in str(activity)

    # Revoking the session scope makes ordinary actions ask again.
    resp = client.delete("/api/computer-control/session",
                         headers=headers)
    assert resp.status_code == 200
    result = asyncio.run(computer_click_tool.handler(
        x=1, y=2, target_label="Save"))
    assert result["needs_approval"] is True


def test_step_cap_asks_to_keep_going(tmp_path, monkeypatch):
    client, fake = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    _enable(client, headers, "per_session")
    client.post("/api/computer-control/session", headers=headers,
                json={"minutes": 15})

    from backend.auth import tool_auth_kind, tool_owner_id
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from backend.tools.computer_tools import computer_click_tool
    from sqlalchemy import select

    async def uid():
        async with AsyncSessionLocal() as db:
            return (await db.execute(select(User.id))).scalar_one()

    tool_owner_id.set(asyncio.run(uid()))
    tool_auth_kind.set("session")
    for i in range(8):
        ok = asyncio.run(computer_click_tool.handler(
            x=i, y=i, target_label="Save"))
        assert ok["ok"] is True, (i, ok)
    ninth = asyncio.run(computer_click_tool.handler(
        x=9, y=9, target_label="Save"))
    assert ninth["needs_approval"] is True
    assert "keep going" in ninth["message"].lower()


def test_paired_and_pat_tool_context_refused(tmp_path, monkeypatch):
    client, fake = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    _enable(client, headers, "per_session")
    client.post("/api/computer-control/session", headers=headers,
                json={"minutes": 15})

    from backend.auth import tool_auth_kind, tool_owner_id
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from backend.tools.computer_tools import computer_click_tool
    from sqlalchemy import select

    async def uid():
        async with AsyncSessionLocal() as db:
            return (await db.execute(select(User.id))).scalar_one()

    tool_owner_id.set(asyncio.run(uid()))
    for kind in ("paired_device", "pat", None):
        tool_auth_kind.set(kind)
        result = asyncio.run(computer_click_tool.handler(
            x=1, y=2, target_label="Save"))
        assert result.get("ok") is not True, kind
        assert "signed-in" in result["error"] or \
            "computer" in result["error"]
    assert fake.calls == []


def test_stop_cancels_pending_and_queued(tmp_path, monkeypatch):
    import threading

    client, fake = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    _enable(client, headers, "per_session")
    client.post("/api/computer-control/session", headers=headers,
                json={"minutes": 15})

    from backend import computer_control as cc
    from backend.auth import tool_auth_kind, tool_owner_id
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from backend.tools.computer_tools import computer_click_tool
    from sqlalchemy import select

    async def uid():
        async with AsyncSessionLocal() as db:
            return (await db.execute(select(User.id))).scalar_one()

    owner_id = asyncio.run(uid())
    tool_owner_id.set(owner_id)
    tool_auth_kind.set("session")

    # Pending approval exists, then stop cancels it.
    floor = asyncio.run(computer_click_tool.handler(
        x=1, y=2, target_label="Delete"))
    assert floor["needs_approval"] is True

    # Queue race: first action blocks in the backend, second queues,
    # stop lands, first finishes, second must never run.
    fake.block_event = threading.Event()
    results = {}

    async def scenario():
        async def run(name, x):
            results[name] = await computer_click_tool.handler(
                x=x, y=x, target_label="Save")
        first = asyncio.create_task(run("first", 1))
        await asyncio.sleep(0.3)
        second = asyncio.create_task(run("second", 2))
        await asyncio.sleep(0.3)
        await cc.stop_control(owner_id, reason="test stop")
        fake.block_event.set()
        await asyncio.gather(first, second)

    asyncio.run(scenario())
    clicks = [c for c in fake.calls if c[0] == "click"]
    assert clicks == [("click", 1, 1, "left", 1)], clicks
    assert results["second"].get("ok") is not True

    pending = client.get("/api/computer-control/pending",
                         headers=headers).json()["pending"]
    assert pending == []
    status = client.get("/api/computer-control/status",
                        headers=headers).json()
    assert status["enabled"] is False


def test_esc_twice_and_mouse_grab_end_session(tmp_path, monkeypatch):
    client, fake = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    _enable(client, headers, "per_session")
    client.post("/api/computer-control/session", headers=headers,
                json={"minutes": 15})

    from backend import computer_control as cc
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from sqlalchemy import select

    async def uid():
        async with AsyncSessionLocal() as db:
            return (await db.execute(select(User.id))).scalar_one()

    owner_id = asyncio.run(uid())
    # Esc pressed twice (press, release, press) ends the session.
    fake.esc = True
    assert asyncio.run(cc.check_stop_signals(owner_id)) is None
    fake.esc = False
    assert asyncio.run(cc.check_stop_signals(owner_id)) is None
    fake.esc = True
    reason = asyncio.run(cc.check_stop_signals(owner_id))
    assert reason and "esc" in reason.lower()
    status = client.get("/api/computer-control/status",
                        headers=headers).json()
    assert status["session_active"] is False
    assert status["enabled"] is True  # feature stays, scope ended

    # Mouse grab: owner moves the mouse far from where Sangam left it.
    client.post("/api/computer-control/session", headers=headers,
                json={"minutes": 15})
    fake.esc = False
    asyncio.run(cc.check_stop_signals(owner_id))  # settle esc state
    cc._expected_cursor[owner_id] = (100, 100)
    fake.cursor = (900, 700)
    reason = asyncio.run(cc.check_stop_signals(owner_id))
    assert reason and "mouse" in reason.lower()
    status = client.get("/api/computer-control/status",
                        headers=headers).json()
    assert status["session_active"] is False


def test_unavailable_backend_plain_state(tmp_path, monkeypatch):
    class NoBackend(FakeBackend):
        available = False
        unavailable_reason = (
            "Computer control is not available on this computer yet.")

    client, fake = _api_client(tmp_path, monkeypatch,
                               backend=NoBackend())
    headers = _auth(client)
    status = client.get("/api/computer-control/status",
                        headers=headers).json()
    assert status["available"] is False
    assert "not available on this computer yet" in \
        status["unavailable_reason"]
    _enable(client, headers)
    resp = client.post("/api/computer-control/action", headers=headers,
                       json={"action": "screenshot"})
    assert resp.status_code == 503
    assert "not available" in resp.json()["detail"]


def test_restore_quarantine_switches_off(tmp_path, monkeypatch):
    client, fake = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    _enable(client, headers, "per_session")
    client.post("/api/computer-control/session", headers=headers,
                json={"minutes": 15})

    from backend.restore_quarantine import quarantine_authority_db

    db_path = tmp_path / "raaf.db"
    counts = quarantine_authority_db(db_path)
    assert counts.get("computer_control_off", 0) >= 1
    conn = sqlite3.connect(db_path)
    row = conn.execute(
        "SELECT enabled, session_expires_at FROM computer_control_state"
    ).fetchone()
    conn.close()
    assert row[0] in (0, False)
    assert row[1] is None


def test_screen_text_first_and_screenshot_privacy(
        tmp_path, monkeypatch):
    client, fake = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    _enable(client, headers, "per_session")
    client.post("/api/computer-control/session", headers=headers,
                json={"minutes": 15})

    from backend.auth import tool_auth_kind, tool_owner_id
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from backend.tools.computer_tools import (
        computer_screen_tool,
        computer_screenshot_tool,
    )
    from sqlalchemy import select

    async def uid():
        async with AsyncSessionLocal() as db:
            return (await db.execute(select(User.id))).scalar_one()

    tool_owner_id.set(asyncio.run(uid()))
    tool_auth_kind.set("session")
    screen = asyncio.run(computer_screen_tool.handler())
    assert screen["ok"] is True
    assert "Save" in screen["elements"]
    assert screen["windows"]
    # Text first: no screenshot was taken for the text view.
    assert ("screenshot",) not in fake.calls

    shot = asyncio.run(computer_screenshot_tool.handler())
    assert shot["ok"] is True
    assert shot["image_base64"]
    assert "private" in shot["privacy_warning"].lower() or \
        "password" in shot["privacy_warning"].lower()


def test_tools_registered_and_ask_tier():
    from backend.permission_policy import PERMISSION_MATRIX
    from backend.tools.registry import registry
    from backend.voice.session import is_sensitive_tool

    names = registry.list_all()
    for name in ("computer_screen", "computer_screenshot",
                 "computer_move", "computer_click", "computer_scroll",
                 "computer_drag", "computer_type", "computer_keys",
                 "computer_open_app", "computer_focus_window",
                 "computer_stop"):
        assert name in names, name
        if name != "computer_stop":
            assert PERMISSION_MATRIX.get(name) == "ask", name
            assert is_sensitive_tool(name), name


def test_settings_ui_lazy_and_plain_words():
    page = (_ROOT / "mainfiles/frontend/js/features/settings"
            / "settings_page.js").read_text(encoding="utf-8")
    assert "computer-control" in page
    assert "import('./computer_control.js')" in page
    ui = (_ROOT / "mainfiles/frontend/js/features/settings"
          / "computer_control.js").read_text(encoding="utf-8")
    for words in ("Stop now", "off by default", "paired phone",
                  "password", "banking", "not available on this computer",
                  "Esc", "8 steps", "asks you first"):
        assert words.lower() in ui.lower(), words


def test_judge_session_expiry_and_spelling_and_isolation(
        tmp_path, monkeypatch):
    from backend.computer_control import detect_floor

    # Leet / homoglyph / spaced spellings still hit the floor.
    for label in ("S3nd", "de1ete", "ѕend", "p0st", "buy-now",
                  "Send 📩"):
        assert detect_floor("click", {"target_label": label}), label

    client, fake = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    _enable(client, headers, "per_session")
    client.post("/api/computer-control/session", headers=headers,
                json={"minutes": 15})

    # Expire the session in the DB: ordinary actions ask again,
    # the scope does not revive itself.
    conn = sqlite3.connect(tmp_path / "raaf.db")
    conn.execute(
        "UPDATE computer_control_state SET "
        "session_expires_at='2000-01-01 00:00:00'")
    conn.commit()
    conn.close()
    status = client.get("/api/computer-control/status",
                        headers=headers).json()
    assert status["session_active"] is False

    # A second account cannot see or approve the first's pending.
    _enable(client, headers, "per_action")
    from backend.auth import tool_auth_kind, tool_owner_id
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from backend.tools.computer_tools import computer_click_tool
    from sqlalchemy import select

    async def uid(username):
        async with AsyncSessionLocal() as db:
            return (await db.execute(select(User.id).where(
                User.username == username))).scalar_one()

    tool_owner_id.set(asyncio.run(uid("owner1")))
    tool_auth_kind.set("session")
    result = asyncio.run(computer_click_tool.handler(
        x=1, y=2, target_label="Save"))
    assert result["needs_approval"] is True
    import secrets as _secrets

    from backend.auth import _hash_password
    from backend.models import User as _User

    async def _seed():
        salt = _secrets.token_hex(16)
        async with AsyncSessionLocal() as db:
            db.add(_User(username="owner2", password_salt=salt,
                         password_hash=_hash_password(
                             "StrongPass123!", salt)))
            await db.commit()

    asyncio.run(_seed())
    other = _auth(client, "owner2")
    assert client.get("/api/computer-control/pending",
                      headers=other).json()["pending"] == []
    resp = client.post(
        f"/api/computer-control/pending/{result['approval_id']}"
        "/approve", headers=other)
    assert resp.status_code == 404
    assert fake.calls == []

    # The settings blob cannot enable computer control: state is
    # its own table, and stop leaves it off whatever settings say.
    client.post("/api/computer-control/stop", headers=headers)
    status = client.get("/api/computer-control/status",
                        headers=headers).json()
    assert status["enabled"] is False
