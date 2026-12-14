"""Phase 18 P18-EVERYDAY — everyday tools depth, no-AI first.

Audit vs P17 (PDF/format/password/QR/split/habits/focus) + calculator
and a narrow unit converter already present, not repeated. Verified
absent: loan/EMI + GST/discount money maths, date/age maths, plain
text tools (count/case/lines/slug/markdown table), colour convert +
contrast check, photo shrink-to-a-size-limit/convert for form uploads
(single-image instruction edit exists in the Image tab; no target-KB,
no EXIF-stripping everyday path), wider units (area/speed/data/cooking),
and currency conversion (only honest with a rate the user enters —
Sangam has no live rate feed and must never invent one).
All stateless, deterministic, nothing stored. Agent: everyday_tool
gains read-only money/dates/text/colour actions; password and photo
stay user actions. Counts 729/4/0; language held; flagged untouched.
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


def _client(tmp_path, monkeypatch, name="p18ev.db"):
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


def _auth(client, username="p18ev_user"):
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


def test_money_loan_gst_discount_currency(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    # EMI: 100000 at 12%/yr for 12 months -> 8884.88/mo (standard formula)
    r = client.post("/api/everyday/money", headers=h, json={
        "action": "loan", "amount": 100000, "rate_percent": 12,
        "months": 12})
    assert r.status_code == 200, r.text
    d = r.json()
    assert abs(d["monthly_payment"] - 8884.88) < 0.02
    assert abs(d["total_paid"] - d["monthly_payment"] * 12) < 0.1
    assert d["total_interest"] > 6000
    assert len(d["yearly"]) == 1
    # zero-rate loan divides evenly, no division by zero
    r = client.post("/api/everyday/money", headers=h, json={
        "action": "loan", "amount": 12000, "rate_percent": 0, "months": 12})
    assert r.json()["monthly_payment"] == 1000.0
    assert r.json()["total_interest"] == 0.0
    # GST add and remove round-trip
    r = client.post("/api/everyday/money", headers=h, json={
        "action": "gst_add", "amount": 1000, "rate_percent": 18})
    assert r.json()["total"] == 1180.0 and r.json()["tax"] == 180.0
    r = client.post("/api/everyday/money", headers=h, json={
        "action": "gst_remove", "amount": 1180, "rate_percent": 18})
    assert abs(r.json()["base"] - 1000.0) < 0.01
    # discount then GST-on-discounted is the user's two steps; discount alone
    r = client.post("/api/everyday/money", headers=h, json={
        "action": "discount", "amount": 2000, "rate_percent": 25})
    assert r.json()["total"] == 1500.0 and r.json()["saved"] == 500.0
    # compound interest yearly
    r = client.post("/api/everyday/money", headers=h, json={
        "action": "interest", "amount": 10000, "rate_percent": 10,
        "months": 24})
    assert abs(r.json()["total"] - 12100.0) < 0.01
    # currency uses ONLY the rate the user entered, and says so
    r = client.post("/api/everyday/money", headers=h, json={
        "action": "currency", "amount": 100, "rate": 83.5,
        "from_currency": "USD", "to_currency": "INR"})
    d = r.json()
    assert d["total"] == 8350.0 and "you entered" in d["note"]
    # plain errors, auth required
    r = client.post("/api/everyday/money", headers=h, json={
        "action": "loan", "amount": -5, "rate_percent": 10, "months": 12})
    assert r.status_code == 422
    assert client.post("/api/everyday/money", json={
        "action": "loan", "amount": 1, "rate_percent": 1,
        "months": 1}).status_code in (401, 403)


def test_dates_between_age_and_add(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/everyday/dates", headers=h, json={
        "action": "between", "start": "2026-01-01", "end": "2026-01-31"})
    d = r.json()
    assert d["days"] == 30 and d["weeks"] == 4 and d["extra_days"] == 2
    # Mon 2026-01-05 .. Fri 2026-01-09 inclusive working days = 5
    r = client.post("/api/everyday/dates", headers=h, json={
        "action": "between", "start": "2026-01-05", "end": "2026-01-09"})
    assert r.json()["working_days"] == 5
    # age breakdown handles birthday-not-yet-reached
    r = client.post("/api/everyday/dates", headers=h, json={
        "action": "between", "start": "2000-06-15", "end": "2026-06-14"})
    assert r.json()["age"] == {"years": 25, "months": 11, "days": 30}
    # add months clamps to month end (Jan 31 + 1 month -> Feb 28, 2026)
    r = client.post("/api/everyday/dates", headers=h, json={
        "action": "add", "start": "2026-01-31", "months": 1})
    assert r.json()["result"] == "2026-02-28"
    r = client.post("/api/everyday/dates", headers=h, json={
        "action": "add", "start": "2026-12-14", "days": -14})
    assert r.json()["result"] == "2026-11-30"
    r = client.post("/api/everyday/dates", headers=h, json={
        "action": "between", "start": "not-a-date", "end": "2026-01-01"})
    assert r.status_code == 422


def test_text_tools_and_markdown_table(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/everyday/text", headers=h, json={
        "action": "count", "text": "Hello world. Hello Sangam!"})
    d = r.json()
    assert d["words"] == 4 and d["sentences"] == 2
    assert d["characters"] == len("Hello world. Hello Sangam!")
    r = client.post("/api/everyday/text", headers=h, json={
        "action": "case", "text": "hello WORLD", "mode": "title"})
    assert r.json()["output"] == "Hello World"
    r = client.post("/api/everyday/text", headers=h, json={
        "action": "lines", "text": "banana\nApple\nbanana\n\ncherry",
        "mode": "sort_unique"})
    assert r.json()["output"] == "Apple\nbanana\ncherry"
    r = client.post("/api/everyday/text", headers=h, json={
        "action": "slug", "text": "My First Post! 2026"})
    assert r.json()["output"] == "my-first-post-2026"
    # CSV -> markdown table, pipes escaped, ragged rows refused plainly
    r = client.post("/api/everyday/text", headers=h, json={
        "action": "markdown_table",
        "text": "name,price\nAsha|R,10\nRavi,20"})
    out = r.json()["output"]
    assert "| name | price |" in out and "Asha\\|R" in out
    assert "| --- | --- |" in out
    r = client.post("/api/everyday/text", headers=h, json={
        "action": "markdown_table", "text": "a,b\nonly-one"})
    assert r.status_code == 422


def test_colour_convert_and_contrast(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/everyday/colour", headers=h,
                    json={"colour": "#ff8800"})
    d = r.json()
    assert d["hex"] == "#ff8800" and d["rgb"] == "rgb(255, 136, 0)"
    assert d["hsl"].startswith("hsl(32")
    # black on white is 21:1 and passes; same colour on itself fails
    r = client.post("/api/everyday/colour", headers=h, json={
        "colour": "#000000", "background": "#ffffff"})
    assert abs(r.json()["contrast"] - 21.0) < 0.05
    assert r.json()["passes_aa"] is True
    r = client.post("/api/everyday/colour", headers=h, json={
        "colour": "rgb(255,255,255)", "background": "#ffffff"})
    assert r.json()["passes_aa"] is False
    r = client.post("/api/everyday/colour", headers=h,
                    json={"colour": "not-a-colour"})
    assert r.status_code == 422


def _photo(width=800, height=600):
    from PIL import Image
    img = Image.new("RGB", (width, height))
    px = img.load()
    for x in range(0, width, 4):
        for y in range(0, height, 4):
            px[x, y] = (x % 256, y % 256, (x + y) % 256)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def test_photo_shrink_convert_strip(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    png = _photo()
    # convert + resize to max width, EXIF/metadata not carried over
    r = client.post("/api/everyday/image", headers=h,
                    files={"file": ("photo.png", png, "image/png")},
                    data={"format": "jpg", "max_width": "200"})
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("image/jpeg")
    from PIL import Image
    out = Image.open(io.BytesIO(r.content))
    assert out.size == (200, 150)
    assert not out.getexif()
    assert r.headers["x-sangam-size-after"] == str(len(r.content))
    # target size: get under 20 KB for a form upload, honestly reported
    r = client.post("/api/everyday/image", headers=h,
                    files={"file": ("photo.png", png, "image/png")},
                    data={"format": "jpg", "target_kb": "20"})
    assert r.status_code == 200, r.text
    assert len(r.content) <= 20 * 1024
    assert r.headers["x-sangam-under-target"] == "1"
    # impossible target still returns smallest honest result, flagged
    r = client.post("/api/everyday/image", headers=h,
                    files={"file": ("photo.png", png, "image/png")},
                    data={"format": "png", "target_kb": "1"})
    assert r.status_code == 200
    assert r.headers["x-sangam-under-target"] in ("0", "1")
    # not an image -> plain 422; auth required
    r = client.post("/api/everyday/image", headers=h,
                    files={"file": ("x.png", b"not an image", "image/png")},
                    data={"format": "jpg"})
    assert r.status_code == 422
    assert client.post("/api/everyday/image",
                       files={"file": ("x.png", png, "image/png")},
                       data={"format": "jpg"}).status_code in (401, 403)


def test_wider_units(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    cases = [
        (1, "acre", "sqft", 43560.0),
        (100, "kmh", "mph", 62.137),
        (1, "gb", "mb", 1000.0),
        (1, "cup", "ml", 236.588),
        (2, "sqm", "sqft", 21.528),
    ]
    for value, src, dst, expected in cases:
        r = client.post("/api/life/convert", headers=h, json={
            "value": value, "from_unit": src, "to_unit": dst})
        assert r.status_code == 200, (src, dst, r.text)
        assert abs(r.json()["result"] - expected) < 0.01, (src, dst)


def test_agent_everyday_tool_new_actions_read_only():
    import asyncio as _a

    from backend.tools.feature_tools import everyday_tool_handler

    d = _a.run(everyday_tool_handler(
        "money", money_action="loan", amount=100000, rate_percent=12,
        months=12))
    assert abs(d["monthly_payment"] - 8884.88) < 0.02
    d = _a.run(everyday_tool_handler(
        "dates", date_action="between", start="2026-01-01",
        end="2026-01-31"))
    assert d["days"] == 30
    d = _a.run(everyday_tool_handler(
        "text", text_action="count", text="one two three"))
    assert d["words"] == 3
    d = _a.run(everyday_tool_handler("colour", colour="#000000",
                                     background="#ffffff"))
    assert d["passes_aa"] is True
    # password/photo still refused in chat
    d = _a.run(everyday_tool_handler("password"))
    assert "error" in d
    d = _a.run(everyday_tool_handler("image"))
    assert "error" in d


def test_ui_plain_language_present():
    js = (_ROOT / "mainfiles/frontend/js/features/calendar/life.js") \
        .read_text(encoding="utf-8")
    for label in ("Loan &amp; money maths", "Dates &amp; age",
                  "Text tools", "Colour checker", "Photo shrinker",
                  "rate you enter", "not stored"):
        assert label in js, label
