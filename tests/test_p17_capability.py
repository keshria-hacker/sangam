"""Phase 17 P17-CAPABILITY — daily-driver gaps, no-AI first.

Audit (verified in code, not assumed): PDF was extract-text only (no
merge/split/rotate/compress); no JSON/CSV/XML formatter-validator; QR
existed only for pairing/TOTP; no password generator; money entries
existed but no expense splitter/settle-up; no habit tracker or focus
timer (unit converter + calculator already existed in life_routes and
are NOT repeated). Landed, all local/deterministic, owner-scoped where
stateful, stateless (nothing stored) where not:

1. PDF toolbox (merge/split-by-pages/rotate/compress) via pypdf.
2. Data formatter/validator (JSON pretty/minify/validate, CSV<->JSON,
   XML pretty/validate with DOCTYPE/entities refused).
3. Password generator (secrets, entropy stated; never stored, and
   deliberately NOT an agent tool — a password must not land in chat)
   + QR for any text/link/Wi-Fi (existing vendor encoder, client-side).
4. Expense splitter with settle-up transfers (exact paise/cents math).
5. Habit tracker (owner-scoped, streaks) + focus timer (client-side).
Agent: one read-only ``everyday_tool`` (split + format only). Tools
63 -> 64. Counts stay 729/4/0; language held; flagged untouched.
"""
from __future__ import annotations

import asyncio
import io
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest


@pytest.fixture(autouse=True)
def _use_real_pil(real_pil):
    yield


_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _client(tmp_path, monkeypatch, name="p17cap.db"):
    import backend.calendar_events  # noqa: F401
    import backend.email_inbox  # noqa: F401
    import backend.models  # noqa: F401
    import backend.rag as rag_mod
    from backend import memory as memory_mod
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/{name}")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setenv("CHROMA_DB_PATH", str(tmp_path / "chroma"))
    rag_mod._client = None
    rag_mod._collection = None
    memory_mod.reset_memory_for_testing()
    reset_engine_for_testing()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    return TestClient(create_app())


def _auth(client, username="p17cap_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    if resp.status_code != 201:
        import secrets

        from backend.auth import _hash_password
        from backend.database import AsyncSessionLocal
        from backend.models import User

        async def _seed():
            salt = secrets.token_hex(16)
            async with AsyncSessionLocal() as db:
                db.add(User(username=username, password_salt=salt,
                            password_hash=_hash_password(
                                creds["password"], salt)))
                await db.commit()

        asyncio.run(_seed())
        resp = client.post("/api/auth/login", json=creds)
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _pdf(pages: int, width: int = 200) -> bytes:
    from pypdf import PdfWriter

    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=width, height=300)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _pages(data: bytes) -> int:
    from pypdf import PdfReader

    return len(PdfReader(io.BytesIO(data)).pages)


# ---------------------------------------------------------------- PDF
def test_pdf_merge_split_rotate_compress(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    a, b = _pdf(2), _pdf(3)
    r = client.post("/api/everyday/pdf", headers=h,
                    data={"operation": "merge"},
                    files=[("files", ("a.pdf", a, "application/pdf")),
                           ("files", ("b.pdf", b, "application/pdf"))])
    assert r.status_code == 200, r.text
    assert _pages(r.content) == 5
    assert r.headers["x-sangam-pages"] == "5"

    r = client.post("/api/everyday/pdf", headers=h,
                    data={"operation": "split", "pages": "2-3,5"},
                    files=[("files", ("a.pdf", _pdf(5), "application/pdf"))])
    assert r.status_code == 200 and _pages(r.content) == 3

    r = client.post("/api/everyday/pdf", headers=h,
                    data={"operation": "rotate", "angle": "90", "pages": "1"},
                    files=[("files", ("a.pdf", _pdf(2), "application/pdf"))])
    assert r.status_code == 200
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(r.content))
    assert reader.pages[0].rotation == 90
    assert reader.pages[1].rotation == 0

    r = client.post("/api/everyday/pdf", headers=h,
                    data={"operation": "compress"},
                    files=[("files", ("a.pdf", _pdf(2), "application/pdf"))])
    assert r.status_code == 200 and _pages(r.content) == 2
    assert int(r.headers["x-sangam-size-before"]) > 0
    assert int(r.headers["x-sangam-size-after"]) == len(r.content)


def test_pdf_honest_errors_and_auth(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    # Not a PDF at all.
    r = client.post("/api/everyday/pdf", headers=h,
                    data={"operation": "merge"},
                    files=[("files", ("x.pdf", b"not a pdf", "application/pdf"))])
    assert r.status_code == 422 and "PDF" in r.json()["detail"]
    # Page range beyond the document.
    r = client.post("/api/everyday/pdf", headers=h,
                    data={"operation": "split", "pages": "9"},
                    files=[("files", ("a.pdf", _pdf(2), "application/pdf"))])
    assert r.status_code == 422
    # Merge needs at least two files.
    r = client.post("/api/everyday/pdf", headers=h,
                    data={"operation": "merge"},
                    files=[("files", ("a.pdf", _pdf(1), "application/pdf"))])
    assert r.status_code == 422
    # Unauthenticated is refused.
    r = client.post("/api/everyday/pdf", data={"operation": "merge"},
                    files=[("files", ("a.pdf", _pdf(1), "application/pdf"))])
    assert r.status_code in (401, 403)


# ------------------------------------------------------------- format
def test_format_json_csv_xml(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)

    def fmt(**kw):
        return client.post("/api/everyday/format", headers=h, json=kw)

    r = fmt(kind="json", action="pretty", text='{"b":1,"a":[2,3]}')
    assert r.status_code == 200 and r.json()["ok"] is True
    assert '"a": [\n    2' in r.json()["output"]
    r = fmt(kind="json", action="minify", text='{ "a" : 1 }')
    assert r.json()["output"] == '{"a":1}'
    r = fmt(kind="json", action="validate", text='{"a": }')
    assert r.status_code == 200 and r.json()["ok"] is False
    assert "line 1" in r.json()["error"]

    r = fmt(kind="csv", action="to_json", text="name,age\nAsha,30\nRavi,25\n")
    assert r.json()["ok"] is True
    import json as _json
    assert _json.loads(r.json()["output"]) == [
        {"name": "Asha", "age": "30"}, {"name": "Ravi", "age": "25"}]
    r = fmt(kind="csv", action="validate", text="a,b\n1\n")
    assert r.json()["ok"] is False and "row 2" in r.json()["error"]
    r = fmt(kind="json", action="to_csv", text='[{"a":1,"b":2},{"a":3}]')
    assert r.json()["ok"] is True
    assert r.json()["output"].splitlines()[0] == "a,b"

    r = fmt(kind="xml", action="pretty", text="<root><a>1</a></root>")
    assert r.json()["ok"] is True and "\n" in r.json()["output"]
    r = fmt(kind="xml", action="validate", text="<root><a></root>")
    assert r.json()["ok"] is False
    # XXE / entity expansion is refused, never expanded.
    r = fmt(kind="xml", action="pretty",
            text='<!DOCTYPE x [<!ENTITY e "boom">]><x>&e;</x>')
    assert r.json()["ok"] is False and "DOCTYPE" in r.json()["error"]


# --------------------------------------------------- password + split
def test_password_generator(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/everyday/password", headers=h, json={
        "length": 20, "lower": True, "upper": True, "digits": True,
        "symbols": False})
    assert r.status_code == 200, r.text
    data = r.json()
    assert len(data["password"]) == 20
    assert data["password"].isalnum()
    assert data["entropy_bits"] > 100
    r2 = client.post("/api/everyday/password", headers=h, json={
        "length": 20, "lower": True, "upper": True, "digits": True,
        "symbols": False})
    assert r2.json()["password"] != data["password"]
    # No character class chosen is an honest error, not a weak password.
    r = client.post("/api/everyday/password", headers=h, json={
        "length": 16, "lower": False, "upper": False, "digits": False,
        "symbols": False})
    assert r.status_code == 422


def test_expense_splitter_settle_up(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/everyday/split", headers=h, json={
        "people": ["Asha", "Ravi", "Meera"], "currency": "INR",
        "expenses": [
            {"payer": "Asha", "amount": 900, "among": ["Asha", "Ravi", "Meera"]},
            {"payer": "Ravi", "amount": 300, "among": ["Ravi", "Meera"]},
        ]})
    assert r.status_code == 200, r.text
    data = r.json()
    balances = {b["person"]: b["balance"] for b in data["balances"]}
    # Asha paid 900, owes 300 -> +600. Ravi paid 300, owes 300+150 -> -150.
    # Meera owes 300+150 -> -450. Sum is exactly zero.
    assert balances == {"Asha": 600.0, "Ravi": -150.0, "Meera": -450.0}
    assert sum(balances.values()) == 0
    transfers = {(t["from"], t["to"]): t["amount"]
                 for t in data["transfers"]}
    assert transfers == {("Meera", "Asha"): 450.0, ("Ravi", "Asha"): 150.0}
    # Unknown person is an honest error.
    r = client.post("/api/everyday/split", headers=h, json={
        "people": ["Asha"], "expenses": [
            {"payer": "Ghost", "amount": 10, "among": ["Asha"]}]})
    assert r.status_code == 422


# ------------------------------------------------------------- habits
def test_habits_owner_scoped_with_streaks(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/everyday/habits", headers=h,
                    json={"title": "Morning walk"})
    assert r.status_code == 201, r.text
    habit = r.json()["habit"]
    assert habit["checked_today"] is False and habit["streak"] == 0

    r = client.post(f"/api/everyday/habits/{habit['id']}/check",
                    headers=h, json={})
    assert r.status_code == 200 and r.json()["habit"]["checked_today"] is True
    assert r.json()["habit"]["streak"] == 1
    # Toggling again un-checks (a tap by mistake is recoverable).
    r = client.post(f"/api/everyday/habits/{habit['id']}/check",
                    headers=h, json={})
    assert r.json()["habit"]["checked_today"] is False

    # Another account sees nothing and cannot touch it.
    h2 = _auth(client, "p17cap_other")
    r = client.get("/api/everyday/habits", headers=h2)
    assert r.json()["habits"] == []
    r = client.post(f"/api/everyday/habits/{habit['id']}/check",
                    headers=h2, json={})
    assert r.status_code == 404
    r = client.delete(f"/api/everyday/habits/{habit['id']}", headers=h2)
    assert r.status_code == 404


def test_habit_streak_counts_consecutive_days():
    from datetime import date, timedelta

    from backend.everyday import streak_for

    today = date(2026, 12, 14)
    days = {today, today - timedelta(days=1), today - timedelta(days=2),
            today - timedelta(days=4)}
    assert streak_for(days, today) == 3
    # Not yet checked today: streak from yesterday still counts.
    assert streak_for(days - {today}, today) == 2
    assert streak_for(set(), today) == 0


# -------------------------------------------------------- agent + UI
def test_everyday_agent_tool_read_only_no_password():
    import backend.tools.builtin  # noqa: F401 — registers all tools
    from backend.permission_policy import PERMISSION_MATRIX
    from backend.tools.feature_tools import everyday_tool_handler
    from backend.tools.registry import registry

    names = registry.list_all()
    assert "everyday_tool" in names
    assert len(names) == 105  # 63 + P17 extract_web_page + everyday_tool + P47 workflow x7 + surface/settings x5 + what_needs_me + P48 undo x2 + delegate x4 + night x2 (merged) + P50-JARVIS x4 + P51-JARVIS x4 + RAA-F computer x11
    tool = registry.get("everyday_tool")
    assert tool.read_only is True
    assert PERMISSION_MATRIX["everyday_tool"] == "allow"

    async def run():
        split = await everyday_tool_handler(
            action="split_expense", people=["A", "B"],
            expenses=[{"payer": "A", "amount": 100, "among": ["A", "B"]}])
        fmt = await everyday_tool_handler(
            action="format_data", kind="json", format_action="pretty",
            text='{"a":1}')
        pw = await everyday_tool_handler(action="password")
        return split, fmt, pw

    split, fmt, pw = asyncio.run(run())
    assert split["transfers"] == [
        {"from": "B", "to": "A", "amount": 50.0}]
    assert fmt["ok"] is True
    # Passwords never go through chat.
    assert "error" in pw


def test_everyday_ui_plain_language_and_qr():
    life = (_ROOT / "mainfiles/frontend/js/features/calendar/life.js"
            ).read_text(encoding="utf-8")
    for needle in ("Everyday tools", "PDF", "Merge", "Focus timer",
                   "Habits", "Split a bill", "Password", "QR code",
                   "qrcode.min.js", "/everyday/pdf", "/everyday/habits"):
        assert needle in life, needle
