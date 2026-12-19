"""FIX10-E2E pins: submission-grade demo path (round 10).

Evidence: tests/e2e/probe_fix10_e2e.py (real server + Chromium +
real qwen2.5:0.5b, demo journeys D01-D31) and
docs/planning/fix10/FIX10-E2E.md.
"""

from __future__ import annotations

import asyncio
import collections
import io
import json
import os
import re
import sys
import zipfile
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


def _client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import (
        Base,
        _register_models,
        get_engine,
        reset_engine_for_testing,
    )
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/e2e10.db")
    reset_engine_for_testing()

    async def _create_all():
        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client):
    r = client.post("/api/auth/register",
                    json={"username": "demo10",
                          "password": "Demo-Password-123"})
    assert r.status_code in (200, 201), r.text
    body = r.json()
    return {"Authorization": f"Bearer {body['access_token']}",
            "X-CSRF-Token": body["csrf_token"]}


def test_docs_consistency_epics_req_traceability():
    """D01: the submission documents agree with each other —
    traceability 733 = 729 Implemented / 4 Partially (the named
    four), EPICS 19 epics / 90 stories / 761 points, REQ-A..L all
    present and substantive, start scripts + README exist."""
    rows = json.loads((ROOT / "docs/planning/FEATURE_TRACEABILITY.json")
                      .read_text(encoding="utf-8"))
    counts = collections.Counter(r["observed_status"] for r in rows)
    partial = sorted(r["feature_id"] for r in rows
                     if r["observed_status"] != "Implemented")
    assert len(rows) == 733
    assert counts == {"Implemented": 729, "Partially implemented": 4}
    assert partial == ["SG-0095", "SG-0184", "SG-0189", "SG-0676"]
    assert len({r["feature_id"] for r in rows}) == 733
    epics = (ROOT / "docs/planning/EPICS.md").read_text(encoding="utf-8")
    pts = [int(x) for x in re.findall(r"^### E\d+-S\d+ · (\d+) points",
                                      epics, re.M)]
    assert len(re.findall(r"^## Epic \d+ ", epics, re.M)) == 19
    assert len(pts) == 90 and sum(pts) == 761
    assert all(p in epics for p in partial)
    req = sorted((ROOT / "docs/planning/requirements").glob("REQ-*.md"))
    assert [p.name[4] for p in req] == list("ABCDEFGHIJKL")
    assert all(len(p.read_text(encoding="utf-8", errors="replace")) > 500
               for p in req)
    for name in ("start.bat", "start.sh", "start.py", "README.md"):
        assert (ROOT / name).is_file(), name


def test_office_exports_carry_content_inside_files(tmp_path, monkeypatch):
    """D07: demo exports are not just magic bytes — the marker text
    is inside the docx/xlsx/pptx packages a customer would open."""
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    mark = "SangamDemoMarker10"
    office = [
        ("doc", f"# Report\n{mark} budget", "docx"),
        ("sheet", f"Item,Cost\n{mark},500", "xlsx"),
        ("slides", f"# {mark} talk\n- point", "pptx"),
    ]
    for typ, content, fmt in office:
        r = client.post("/api/artifacts", headers=h,
                        json={"title": f"Demo {typ}", "type": typ,
                              "content": content})
        assert r.status_code == 201, r.text
        r = client.post(f"/api/artifacts/{r.json()['id']}/export",
                        headers=h, json={"format": fmt})
        assert r.status_code == 200, r.text
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            inside = b" ".join(z.read(n) for n in z.namelist()
                                if n.endswith(".xml"))
        assert mark.encode() in inside, (typ, fmt)


def test_chat_rename_export_delete_lifecycle(tmp_path, monkeypatch):
    """D17: a demo chat can be renamed, exported and deleted, and
    the deleted chat is gone from history."""
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/chats", headers=h,
                    json={"title": "Demo chat", "model": "ollama:test"})
    assert r.status_code in (200, 201), r.text
    cid = r.json()["id"]
    r = client.patch(f"/api/chats/{cid}", headers=h,
                     json={"title": "Renamed demo"})
    assert r.status_code == 200, r.text
    r = client.get(f"/api/chats/{cid}/export", headers=h)
    assert r.status_code == 200, r.text
    r = client.delete(f"/api/chats/{cid}", headers=h)
    assert r.status_code in (200, 204), r.text
    r = client.get("/api/chats", headers=h)
    assert "Renamed demo" not in r.text


def test_logout_revokes_and_wrong_password_plain(tmp_path, monkeypatch):
    """D06: logout ends the session (204, then 401), a wrong
    password is a plain 401, and the right password logs back in."""
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/auth/logout", headers=h, json={})
    assert r.status_code in (200, 204), r.text
    r = client.get("/api/artifacts", headers=h)
    assert r.status_code == 401, r.text
    r = client.post("/api/auth/login",
                    json={"username": "demo10",
                          "password": "Wrong-Password-999"})
    assert r.status_code == 401, r.text
    assert "Traceback" not in r.text
    r = client.post("/api/auth/login",
                    json={"username": "demo10",
                          "password": "Demo-Password-123"})
    assert r.status_code == 200 and r.json().get("access_token"), r.text


def test_login_language_edit_cannot_reset_saved_settings():
    """D20 defect: login carries the welcome language via
    setSetting() before loadSettings() runs. That queued a
    whole-object save of the defaults and made loadSettings skip
    the server (revision !== savedRevision), so every fresh login
    reset theme and every other saved setting to defaults.
    Pre-load edits are now remembered, the server load still runs
    and merges around them, and no save fires before the load."""
    src = (ROOT / "mainfiles/frontend/js/shared/settings_store.js") \
        .read_text(encoding="utf-8")
    assert "preLoadEdits" in src
    assert "if (!loaded) preLoadEdits.set(key, value)" in src
    # loadSettings must not skip the server because of a pre-load edit
    assert "if (!accountController || revision !== savedRevision) " \
        "return getAllSettings()" not in src
    assert "mergeServerSettings(serverSettings, preLoadEdits)" in src
    # and no PUT of the defaults object before the load merges
    assert "if (!loaded) { scheduleSave(800); return; }" in src
