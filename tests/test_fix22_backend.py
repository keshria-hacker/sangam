"""FIX22 hunt — backend reliability/content defects.

Probes: malformed-input fuzz across all 1,367 OpenAPI routes
(only hit: websearch 502 upstream timeout on a 5,000-char query),
everyday text-tool fuzz (206 actions x huge/zero/negative
templates), money/date/convert extremes, duplicates, FTS syntax,
budget/life raw Infinity/NaN (clean). 4 defect groups fixed:

1. Everyday huge-number 500s: interest at allowed extremes
   overflowed Decimal quantize; 5,000-digit numbers in
   number_words/percent/ratio/roman hit Python's int-conversion
   limit; numbers tool parsed Decimal("nan") then crashed on
   comparison; JSON format tool crashed on a 5,000-digit integer.
   All plain refusals now.
2. Unit convert 500'd on Infinity/NaN in and on an overflowing
   result (1e308 km -> mm), and converted -500 C to a negative
   Kelvin. Plain refusals; absolute zero itself still converts.
3. Loan EMI rounded half-up could round below the monthly
   interest (1e12 at 100% for 600 months), so the shown balance
   grew to 2.8e19 instead of reaching zero. EMI rounds up to
   the paisa; the normal 8884.88 EMI is unchanged.
4. Web search sent an unbounded query (5,000 chars measured)
   and unbounded max_results straight upstream. Plain 422s.

Synthetic data only; mock provider; no network.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
os.environ.setdefault(
    "MASTER_KEY",
    __import__("cryptography.fernet", fromlist=["Fernet"])
    .Fernet.generate_key().decode())

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    import backend.models  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    tmp = tmp_path_factory.mktemp("fix22")
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{tmp}/t.db"
    reset_engine_for_testing()

    async def _create_all():
        from backend.database import _register_models

        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    with TestClient(create_app(), raise_server_exceptions=False) as c:
        yield c


@pytest.fixture(scope="module")
def auth(client):
    creds = {"username": "fix22_user", "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code in (200, 201) else \
        client.post("/api/auth/login", json=creds).json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


BIG = "9" * 5000


# ------------------------------------------------- 1. huge numbers

def test_money_interest_extreme_plain_not_500(client, auth):
    resp = client.post("/api/everyday/money", headers=auth, json={
        "action": "interest", "amount": 1e12,
        "rate_percent": 100, "months": 1200})
    assert resp.status_code == 422
    assert "too large" in resp.json()["detail"]
    ok = client.post("/api/everyday/money", headers=auth, json={
        "action": "interest", "amount": 100000,
        "rate_percent": 10, "months": 12})
    assert ok.status_code == 200
    assert ok.json()["total"] == 110000.0


def test_text_tools_huge_digits_plain_not_500(client, auth):
    for action, text in [
            ("number_words", BIG),
            ("percent", f"{BIG}% of {BIG}"),
            ("ratio", f"{BIG}/{BIG}"),
            ("roman", BIG),
            ("numbers", "nan, 1"),
            ("numbers", "inf, 1")]:
        resp = client.post("/api/everyday/text", headers=auth,
                           json={"action": action, "text": text})
        assert resp.status_code == 422, (action, resp.text[:200])
    ok = client.post("/api/everyday/text", headers=auth,
                     json={"action": "numbers", "text": "4, 8, 15"})
    assert ok.status_code == 200


def test_format_json_huge_integer_plain(client, auth):
    resp = client.post("/api/everyday/format", headers=auth, json={
        "kind": "json", "action": "pretty", "text": BIG})
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is False
    assert "too many digits" in body["error"]


# ------------------------------------------------------ 2. convert

def test_convert_nonfinite_and_absolute_zero(client, auth):
    for payload in [
            {"value": 1e308, "from_unit": "km", "to_unit": "mm"},
            {"value": -500, "from_unit": "c", "to_unit": "k"},
            {"value": -1, "from_unit": "k", "to_unit": "c"}]:
        resp = client.post("/api/life/convert", headers=auth,
                           json=payload)
        assert resp.status_code == 422, resp.text[:200]
    for raw in ['{"value":Infinity,"from_unit":"km","to_unit":"m"}',
                '{"value":NaN,"from_unit":"c","to_unit":"f"}']:
        resp = client.post(
            "/api/life/convert", content=raw,
            headers={**auth, "Content-Type": "application/json"})
        assert resp.status_code == 422, resp.text[:200]
    ok = client.post("/api/life/convert", headers=auth, json={
        "value": -273.15, "from_unit": "c", "to_unit": "k"})
    assert ok.status_code == 200
    assert ok.json()["result"] == 0.0


# --------------------------------------------------------- 3. loan

def test_loan_emi_never_below_interest(client, auth):
    resp = client.post("/api/everyday/money", headers=auth, json={
        "action": "loan", "amount": 1e12,
        "rate_percent": 100, "months": 600})
    assert resp.status_code == 200
    body = resp.json()
    assert body["yearly"][-1]["still_owed"] == 0.0
    owed = [y["still_owed"] for y in body["yearly"]]
    assert owed == sorted(owed, reverse=True)
    normal = client.post("/api/everyday/money", headers=auth, json={
        "action": "loan", "amount": 100000,
        "rate_percent": 12, "months": 12})
    assert normal.json()["monthly_payment"] == 8884.88


# ---------------------------------------------------- 4. websearch

def test_websearch_bounds_plain_before_upstream(client, auth):
    resp = client.get("/api/websearch", headers=auth,
                      params={"q": "x" * 501})
    assert resp.status_code == 422
    assert "too long" in resp.json()["detail"]
    for bad in (0, -1, 21, 999999):
        resp = client.get("/api/websearch", headers=auth,
                          params={"q": "sangam", "max_results": bad})
        assert resp.status_code == 422, bad
