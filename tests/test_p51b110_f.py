"""P51B110-F features/automation plain states + docs.

Probed first at base 6193601a6: automation save errors echoed
the typed schedule/action/briefing section back, spoke field
names (expires_at, budget_usd_per_run, max_runs,
extract_regex, IANA), said bare "Automation not found" at 6
sites, and a failed run-now returned the raw exception —
probed live as a sqlite3 SQL dump with parameters. Docs
re-based to batches 1-109 / 6193601a6. Tabs/journeys live
results are in P51B110-F.md.
"""
import asyncio
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

_JARGON = ("expires_at", "budget_usd_per_run", "max_runs",
           "max_model_runs", "extract_regex", "IANA", "config",
           "integer", "threshold", "Invalid", "SECRETXYZ")


def _plain(message):
    assert message and message.endswith("."), message
    for word in _JARGON:
        assert word not in message, (word, message)
    return message


def test_automation_validators_plain_no_echo():
    from backend.automations import (
        validate_automation,
        validate_briefing_config,
        validate_check_config,
    )
    from backend.backup_jobs import validate_backup_config

    cases = [
        validate_automation("whenever SECRETXYZ", "chat"),
        validate_automation("0 9 31 2 *", "chat"),
        validate_automation("daily@09:00", "explodeSECRETXYZ"),
        validate_automation(["daily"], "chat"),
        validate_check_config({"timezone": "Mars/OlympusSECRET"}),
        validate_check_config({"budget_usd_per_run": -5}),
        validate_check_config({"max_runs": 0}),
        validate_check_config({"max_model_runs": "many"}),
        validate_check_config({"max_model_runs_per_day": 0}),
        validate_check_config({"check": {"kind": "telepathySECRET"}}),
        validate_check_config({"check": {"kind": "url",
                                         "url": "ftp://x"}}),
        validate_check_config({"check": {"kind": "file"}}),
        validate_check_config({"check": {"kind": "internal",
                                         "source": "dreamsSECRET"}}),
        validate_check_config({"check": {
            "kind": "url", "url": "https://example.com",
            "compare": "approxSECRET"}}),
        validate_check_config({"check": {
            "kind": "url", "url": "https://example.com",
            "compare": "gt", "threshold": "high"}}),
        validate_check_config({"check": {
            "kind": "url", "url": "https://example.com",
            "compare": "contains"}}),
        validate_check_config({"check": {
            "kind": "url", "url": "https://example.com",
            "extract_regex": "([SECRET"}}),
        validate_check_config({"check": {
            "kind": "url", "url": "https://example.com",
            "fire_on_first": "yes"}}),
        validate_briefing_config({"include": ["SECRETXYZ"]}),
        validate_briefing_config({"include": []}),
        validate_briefing_config({"include": ["tasks", "tasks"]}),
        validate_backup_config({"retention": 0}),
        validate_backup_config({"verify": "yes"}),
        validate_backup_config({"destination": 42}),
    ]
    for message in cases:
        _plain(message)
    # Valid shapes still pass.
    assert validate_automation("daily@09:00", "chat") is None
    assert validate_automation("every Monday at 9", "agent") is None
    assert validate_check_config({"check": {
        "kind": "url", "url": "https://example.com",
        "compare": "contains", "threshold": "price"}}) is None
    assert validate_briefing_config({"include": ["tasks"]}) is None
    assert validate_backup_config({"retention": 7}) is None


def test_plain_failure_detail_no_raw_leak():
    from backend.automations import plain_failure_detail

    raw = Exception(
        "(sqlite3.OperationalError) no such table: x\n"
        "[SQL: INSERT INTO x VALUES (?)]\n[parameters: ('s',)]")
    detail = plain_failure_detail(raw)
    _plain(detail)
    assert "SQL" not in detail and "sqlite" not in detail
    # Sangam's own plain messages pass through unchanged.
    plain = RuntimeError("No model available for automation "
                         "agent run.")
    assert plain_failure_detail(plain) == str(plain)
    # A multiline RuntimeError is not a plain message.
    assert "Traceback" not in plain_failure_detail(
        RuntimeError("boom\nTraceback (most recent call last)"))


def test_automation_api_plain_states(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p51b110f.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path / "up"))
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    reset_engine_for_testing()
    app = create_app()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    client = TestClient(app, raise_server_exceptions=False)
    creds = {"username": "p51b110f_user",
             "password": "StrongPass123!"}
    data = client.post("/api/auth/register", json=creds).json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}
    base = {"name": "Morning", "trigger": "daily@09:00",
            "action": "chat", "config": {"message": "hi"},
            "enabled": False}

    for payload in ({**base, "trigger": "whenever SECRETXYZ"},
                    {**base, "expires_at": "next Friday SECRET"},
                    {**base, "expires_at": "2020-01-01"},
                    {**base, "config": {"message": "hi",
                                        "max_runs": 0}},
                    {**base, "name": "x" * 201}):
        r = client.post("/api/automations", headers=headers,
                        json=payload)
        assert r.status_code == 422, r.text
        _plain(r.json()["detail"])

    for method, url in (("get", "/api/automations/auto-nope"),
                        ("delete", "/api/automations/auto-nope"),
                        ("get", "/api/automations/auto-nope/runs"),
                        ("get", "/api/automations/auto-nope/briefings")):
        r = getattr(client, method)(url, headers=headers)
        assert r.status_code == 404, r.text
        assert "could not be found" in r.json()["detail"]
        assert "reload" in r.json()["detail"]

    bad_tz = client.get("/api/briefing/today?timezone=Mars/Olympus",
                        headers=headers)
    assert bad_tz.status_code == 422
    _plain(bad_tz.json()["detail"])

    # A valid automation still saves and runs.
    made = client.post("/api/automations", headers=headers,
                       json=base)
    assert made.status_code == 201, made.text
    auto_id = made.json()["id"]
    ran = client.post(f"/api/automations/{auto_id}/run",
                      headers=headers, json={})
    assert ran.status_code == 200, ran.text
    assert "sqlite" not in ran.text and "[SQL:" not in ran.text


def test_docs_current_to_batch109():
    def read(rel):
        return (_ROOT / rel).read_text(encoding="utf-8")
    for rel in ("README.md", "docs/README.md",
                "docs/planning/HANDOVER.md", "ARCHITECTURE.md"):
        text = read(rel)
        assert "6193601a6" in text, rel
        assert "1a7f1dbab" in text, rel  # batch-108 seam, history
        assert "729" in text and "4 Partial" in text, rel
    assert "batches 1–109 merged" in read("README.md")
    assert "1,522" in read("README.md")
    assert "3,894 commits" in read("ARCHITECTURE.md")
    assert "450,245" in read("ARCHITECTURE.md")
    index = read("docs/README.md")
    assert "1,035 tracked" in index and "1,029 tracked" in index
    assert "| `docs/planning/` | 1,011 |" in index
    assert "918 → 924" in index
    assert "913 → 918" in index
    links = read("docs/planning/ALL_GIVEN_LINKS.md")
    nums = [int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|",
                                       links, re.M)]
    assert nums == list(range(1, 123))
    assert "count stays 122" in links
    assert "6193601a6" in links
    assert "batches 19–125" in links
    rows = json.loads(read(
        "docs/planning/FEATURE_TRACEABILITY.json"))
    assert Counter(r["observed_status"] for r in rows) == {
        "Implemented": 729, "Partially implemented": 4}
