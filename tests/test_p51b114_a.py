"""P51B114-A converter/calculator plain states, no echo.

Probed first at base 31bcd7742 (batch113-F remaining): the
life unit converter echoed the typed unit ("SECRETXYZ" is
not a unit Sangam knows...), as did the everyday converter
(Sangam does not know the unit "secretxyz" yet); empty units
echoed as ""; other refusals were lower-case fragments
("enter a number to convert", "temperature only converts
to temperature") or stored-kind jargon ("length and mass");
the API named fields ("From unit is too short", "Value is
required", "Expression must be text") and true converted
as 1; the calculator tool said "integer exponent",
"valid arithmetic expression", "Division by zero is
undefined" and blamed length for letters/empty input.
Valid conversions/calculations are unchanged.
"""
import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

_JARGON = ("SECRETXYZ", "secretxyz", "from_unit", "to_unit",
           "From unit", "To unit", "Value is", "Value must",
           "Expression", "expression", "mass", "integer",
           "exponent", "arithmetic", "undefined", "known:",
           "“”", "must be text", "too short")


def _plain(message):
    assert message and message[0].isupper(), message
    assert message.endswith("."), message
    for word in _JARGON:
        assert word not in message, (word, message)
    return message


def _refused(fn):
    try:
        fn()
    except ValueError as exc:
        return _plain(str(exc))
    raise AssertionError("bad shape was accepted")


def test_converters_plain_no_echo_valid_unchanged():
    from backend.everyday import text_tool
    from backend.life_data import convert_unit

    # Life converter: unknown/empty/mismatched/too-large.
    for args in ((1, "SECRETXYZ", "km"), (1, "km", "SECRETXYZ"),
                 (1, "", "km"), (1, "km", "  "), (1, "km", "kg"),
                 (1, "c", "kg"), (1, "kg", "f"), (-500, "c", "k"),
                 (float("nan"), "km", "m"), (True, "km", "m"),
                 ("5", "km", "m"), (1e308, "km", "mm")):
        _refused(lambda a=args: convert_unit(*a))
    # Choices are offered in words.
    assert "kilometres" in _refused(
        lambda: convert_unit(1, "SECRETXYZ", "km"))
    assert "weight" in _refused(lambda: convert_unit(1, "km", "kg"))
    assert "Celsius" in _refused(lambda: convert_unit(1, "c", "kg"))
    # Valid conversions unchanged, exact values.
    assert convert_unit(5, "km", "miles") == 5 / 1.609344
    assert convert_unit(100, "celsius", "fahrenheit") == 212
    assert convert_unit(1, "mile", "kilometre") == 1.609344
    assert convert_unit(-273.15, "c", "k") == 0.0

    # Everyday converter (chat/agent surface): same rules.
    for text in ("5 SECRETXYZ to miles", "5 km to SECRETXYZ",
                 "5 km to kg", "5 c to kg", "-500 c to k",
                 "5 ft 6 in to SECRETXYZ", "hello"):
        _refused(lambda t=text: text_tool("units", t))
    out = text_tool("units", "5 km to miles")
    assert out["value"] == 5 / 1.609344
    assert text_tool("units", "100 c to f")["value"] == 212


def test_calculator_tool_plain_valid_unchanged():
    from backend.tools.calculator import calculate_arithmetic

    for expr in ("SECRETXYZ", "2 + SECRET", "", "   ", "2+",
                 "1/0", "2**101", "2**0.5", "2//3", "sqrt(4)",
                 "1" * 161, None, 123):
        _refused(lambda e=expr: calculate_arithmetic(e))
    assert "too long" in _refused(
        lambda: calculate_arithmetic("1" * 161))
    assert calculate_arithmetic("0.1 + 0.2")["exact_result"] \
        == "3/10"
    assert calculate_arithmetic("2 ** 9")["exact_result"] == "512"


def test_convert_calculate_api_plain_states(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p51b114a.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path / "up"))
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    reset_engine_for_testing()
    app = create_app()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    client = TestClient(app, raise_server_exceptions=False)
    data = client.post("/api/auth/register", json={
        "username": "p51b114a_user",
        "password": "StrongPass123!"}).json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}

    def refused(url, body):
        resp = client.post(url, headers=headers, json=body)
        assert resp.status_code == 422, resp.text
        _plain(resp.json()["detail"])
        assert "SECRETXYZ" not in resp.text

    for body in ({"value": 1, "from_unit": "SECRETXYZ",
                  "to_unit": "km"},
                 {"value": 1, "from_unit": "km",
                  "to_unit": "SECRETXYZ"},
                 {"value": 1, "from_unit": "", "to_unit": "km"},
                 {"value": 1, "from_unit": "x" * 33,
                  "to_unit": "km"},
                 {"from_unit": "km", "to_unit": "m"},
                 {"value": "SECRETXYZ", "from_unit": "km",
                  "to_unit": "m"},
                 {"value": True, "from_unit": "km", "to_unit": "m"},
                 {"value": 1, "from_unit": 123, "to_unit": "m"},
                 {"value": 1, "from_unit": "km", "to_unit": "kg"},
                 {"value": -500, "from_unit": "c", "to_unit": "k"}):
        refused("/api/life/convert", body)
    ok = client.post("/api/life/convert", headers=headers, json={
        "value": 5, "from_unit": "km", "to_unit": "miles"})
    assert ok.status_code == 200, ok.text
    assert ok.json()["result"] == 5 / 1.609344

    for body in ({"expression": ""}, {"expression": "   "},
                 {"expression": "x" * 201}, {},
                 {"expression": 123},
                 {"expression": "SECRETXYZ"},
                 {"expression": "1/0"},
                 {"expression": "'SECRETXYZ'"}):
        refused("/api/life/calculate", body)
    ok = client.post("/api/life/calculate", headers=headers,
                     json={"expression": "2+3"})
    assert ok.status_code == 200 and ok.json()["result"] == 5
