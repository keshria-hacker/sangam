"""Round AC lane C: defensive self-test (#124), legitimate browser
mechanisms (#125, no anti-detect/stealth), security floors audit.

Reproduced before the fix:
- fix-verify counts alone claimed "verified-fixed" for unrelated
  clean code under a different filename;
- a crafted/restored dry-run plan (non-object entries) crashed
  execution with a 500 after the claim;
- batch page reads keyed the per-host gate + robots cache on the
  raw netloc, so EXAMPLE.example / example.example:443 /
  example.example. read the same site in parallel past its
  Crawl-delay and fetched robots.txt per spelling (and parallel
  same-host pages each fetched robots — no single-flight);
  junk url/max_parallel shapes crashed instead of refusing;
- an 8-page batch approval preview hid most destinations
  (500-char cap) and bounded approval args dropped lists whole,
  so Always/voice judges saw {} for the batch;
- a secret value in an ordinary config file rode diff context
  lines into approval cards / run logs verbatim;
- an admin-lite PAT could plant a security finding, validate it
  PASS itself, advance the phase and build the report.
"""
from __future__ import annotations

import asyncio
import importlib
import json
import os
import sqlite3
import sys
import time
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest
from fastapi.testclient import TestClient

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend import security_engagement as se  # noqa: E402
from backend.account_security import pat_allows  # noqa: E402
from backend.agent_runtime.approval import AsyncApprovalChannel  # noqa: E402
from backend.config import settings  # noqa: E402
from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.hunt_campaign import validate_plan_operations  # noqa: E402
from backend.main import create_app  # noqa: E402
from backend.tools.builtin import _unified_diff, file_change_preview  # noqa: E402
from backend.web_extract import ExtractError, extract_urls  # noqa: E402

PLAN = {
    "confirm_own_or_authorized": True,
    "confirm_no_third_party": True,
    "confirm_defensive_only": True,
    "checks": ["static-scan", "poc-validate"],
    "stop_conditions": "Stop at the first confirmed problem.",
}
BAD_CODE = (
    "def get_user(name):\n"
    "    q = f\"SELECT * FROM users WHERE name = '{name}'\"\n"
    "    return cursor.execute(q).fetchall()\n"
    "result = " + "ev" + "al(user_input)\n"
)
FIXED_CODE = (
    "def get_user(name):\n"
    "    return cursor.execute(\n"
    "        'SELECT * FROM users WHERE name = ?', (name,)).fetchall()\n"
    "result = int(user_input)\n"
)


# ---------------------------------------------------------- #124 pure

def test_fix_verify_different_file_cannot_claim_fixed():
    record = se.fix_verification_record(
        before_validated=2, after_validated=0, after_unvalidated=0,
        baseline_files=["app.py"], checked_file="tidy.py")
    assert record["verdict"] == "different-file"
    assert "app.py" in record["summary"]
    assert "tidy.py" in record["summary"]
    # Same file still verifies; no filename named (paste-in UI)
    # keeps the counts verdict.
    assert se.fix_verification_record(
        before_validated=2, after_validated=0, after_unvalidated=0,
        baseline_files=["app.py"],
        checked_file="app.py")["verdict"] == "verified-fixed"
    assert se.fix_verification_record(
        before_validated=2, after_validated=0,
        after_unvalidated=0)["verdict"] == "verified-fixed"


def test_stored_dry_run_operations_revalidate():
    for crafted in ([{"op": "delete_campaign"}, "junk"],
                    [{"op": "rm_everything"}],
                    {"op": "delete_campaign"},
                    [{"op": "clear_brain"}] * 11,
                    [123], [], None):
        with pytest.raises(ValueError):
            validate_plan_operations(crafted)
    assert validate_plan_operations(
        ["clear_brain"]) == [{"op": "clear_brain"}]


# ---------------------------------------------------------- #125 batch

_PAGE = ("<html><head><title>t</title></head><body><article><p>"
         + "word " * 60 + "</p></article></body></html>").encode()


def test_batch_same_site_spellings_share_gate_and_robots(monkeypatch):
    import backend.web_extract as wx

    calls, starts = [], []

    async def fake(url, max_bytes):
        calls.append(url)
        starts.append((url, time.monotonic()))
        await asyncio.sleep(0.01)
        if url.endswith("/robots.txt"):
            return 200, {}, b"User-agent: *\nCrawl-delay: 0.25\n"
        return 200, {"content-type": "text/html"}, _PAGE

    monkeypatch.setattr(wx, "_fetch_once", fake)
    urls = ["https://EXAMPLE.example/a",
            "https://example.example:443/b",
            "https://example.example./c"]
    out = asyncio.run(extract_urls(urls))
    assert all(entry["ok"] for entry in out)
    # One robots read for the one site, however spelled.
    assert sum(c.endswith("/robots.txt") for c in calls) == 1
    # Crawl-delay honoured across spellings: page starts spaced.
    page_starts = sorted(t for u, t in starts
                         if not u.endswith("/robots.txt"))
    assert page_starts[1] - page_starts[0] >= 0.2
    assert page_starts[2] - page_starts[1] >= 0.2


def test_batch_parallel_same_host_reads_robots_once(monkeypatch):
    import backend.web_extract as wx

    calls = []

    async def fake(url, max_bytes):
        calls.append(url)
        await asyncio.sleep(0.02)
        if url.endswith("/robots.txt"):
            return 200, {}, b"User-agent: *\n"
        return 200, {"content-type": "text/html"}, _PAGE

    monkeypatch.setattr(wx, "_fetch_once", fake)
    urls = [f"https://one.example/{name}" for name in "abcd"]
    out = asyncio.run(extract_urls(urls))
    assert all(entry["ok"] for entry in out)
    assert sum(c.endswith("/robots.txt") for c in calls) == 1


def test_batch_junk_shapes_refuse_plainly():
    for urls, kwargs in (([123], {}), ("https://x.example", {}),
                         (["https://x.example/a"],
                          {"max_parallel": "many"})):
        with pytest.raises(ExtractError):
            asyncio.run(extract_urls(urls, **kwargs))


# ------------------------------------------------------- approval forms

def test_batch_approval_preview_names_every_destination():
    channel = AsyncApprovalChannel()
    urls = [f"https://host{i}.example/" + "p" * 180
            for i in range(8)]
    item = channel.defer("run-1", "extract_web_page",
                         args={"urls": urls}, owner_id="u1")
    for i in range(8):
        assert f"host{i}.example" in item.args_preview
    assert "8 page(s)" in item.args_preview
    # Bounded args keep the list for the Always/voice judges.
    assert item.args["urls"] == urls


def test_diff_scrubs_secret_values_in_ordinary_files(tmp_path,
                                                      monkeypatch):
    fake_key = "sk-" + "A1b2C3d4" * 6
    before = f"api_key = '{fake_key}'\nx = 1\n"
    after = f"api_key = '{fake_key}'\nx = 2\n"
    assert fake_key not in _unified_diff(before, after, "config.py")
    # Approval preview diff: same scrub (paired card included).
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    (tmp_path / "config.py").write_text(before, encoding="utf-8")
    change = asyncio.run(file_change_preview(
        "edit_file",
        {"path": "config.py", "old_text": "x = 1",
         "new_text": "x = 2"},
        owner_id="u1"))
    assert change is not None
    assert fake_key not in change["diff"]
    assert "x = 2" in change["diff"]  # change stays readable


def test_pat_cannot_self_attest_security_run():
    for path in ("/api/security/runs/r1/phase",
                 "/api/security/runs/r1/findings",
                 "/api/security/runs/r1/report",
                 "/api/security/findings/f1/validate"):
        assert not pat_allows(["admin-lite"], "POST", path), path
    # Creating a pending run for the owner to approve, stopping a
    # browser run, and reads stay ordinary.
    assert pat_allows(["admin-lite"], "POST", "/api/security/runs")
    assert pat_allows(
        ["admin-lite"], "POST", "/api/security/runs/r1/browser/cancel")
    assert pat_allows(["read"], "GET", "/api/security/runs/r1/findings")


# --------------------------------------------------------------- API

def _api_client(tmp_path, monkeypatch):
    os.environ["CHROMA_DB_PATH"] = str(tmp_path / "chroma")
    import backend.rag as rag_mod

    importlib.reload(rag_mod)
    rag_mod._client = None
    rag_mod._collection = None
    from backend import memory as memory_mod

    memory_mod.reset_memory_for_testing()
    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/test.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


@pytest.fixture
def env(tmp_path, monkeypatch):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", workspace)
    return {"client": _api_client(tmp_path, monkeypatch),
            "db": tmp_path / "test.db"}


def _headers(client, username="rac_c_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_fix_verify_and_crafted_dry_run_over_api(env):
    client, headers = env["client"], _headers(env["client"])
    r = client.post("/api/hunt-campaigns", json={
        "name": "own-code check",
        "scope": {"kind": "own-code", "target": "mainfiles/backend"}},
        headers=headers)
    assert r.status_code == 201, r.text
    cid = r.json()["id"]
    for stage in ("sync", "brain-init", "analyze"):
        r = client.post(f"/api/hunt-campaigns/{cid}/advance", json={
            "to_stage": stage, "payload": {"endpoints": []}},
            headers=headers)
        assert r.status_code == 200, r.text
    r = client.post(f"/api/hunt-campaigns/{cid}/engagement-plan",
                    json=PLAN, headers=headers)
    engagement = r.json()["engagement"]
    r = client.post(
        f"/api/hunt-campaigns/{cid}/engagement-plan/approve",
        json={"confirm": True, "plan_hash": engagement["plan_hash"]},
        headers=headers)
    assert r.status_code == 200, r.text
    for stage in ("surface", "hunt", "validate"):
        r = client.post(f"/api/hunt-campaigns/{cid}/advance", json={
            "to_stage": stage,
            "payload": {"code": BAD_CODE, "filename": "app.py"}},
            headers=headers)
        assert r.status_code == 200, r.text

    # Unrelated tidy code under another filename: no fix claim.
    r = client.post(f"/api/hunt-campaigns/{cid}/fix-verify", json={
        "code": FIXED_CODE, "filename": "tidy.py"}, headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["fix_verification"]["verdict"] == "different-file"
    # The same file, fixed: verified.
    r = client.post(f"/api/hunt-campaigns/{cid}/fix-verify", json={
        "code": FIXED_CODE, "filename": "app.py"}, headers=headers)
    assert r.json()["fix_verification"]["verdict"] == "verified-fixed"

    # Crafted stored dry-run plan: plain 422, campaign untouched.
    r = client.post(f"/api/hunt-campaigns/{cid}/dry-run-plans", json={
        "operations": [{"op": "clear_brain"}]}, headers=headers)
    assert r.status_code == 201, r.text
    plan_id = r.json()["plan_id"]
    conn = sqlite3.connect(str(env["db"]))
    conn.execute(
        "UPDATE hunt_dry_run_plans SET operations_json = ? WHERE id = ?",
        (json.dumps([{"op": "delete_campaign"}, "junk"]), plan_id))
    conn.commit()
    conn.close()
    r = client.post(
        f"/api/hunt-campaigns/{cid}/dry-run-plans/{plan_id}/execute",
        json={"execute": True}, headers=headers)
    assert r.status_code == 422, r.text
    detail = client.get(f"/api/hunt-campaigns/{cid}",
                        headers=headers)
    assert detail.status_code == 200  # campaign not deleted
    assert detail.json()["findings"]  # findings intact
