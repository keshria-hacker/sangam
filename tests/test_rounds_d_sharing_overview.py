"""Round S-D: Sharing & distribution cold-load + publish list truth.

The section fired seven requests across five lazily-loaded route
modules and stayed on "Loading sharing settings…" until the slowest
first-hit import finished (~5.5 s cold measured in Chromium; the
artifacts/agents/notes dropdown data gated the whole section).
One /distribution/overview answer now carries the section. And
after Publish the list kept saying "Nothing published yet" until
re-entry — the list now refreshes in place, keeping the link that
is shown only once.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _api_client(tmp_path, monkeypatch):
    import backend.models  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/rsd.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _auth_other(client, username):
    # Second account seeded directly: open registration is
    # single-owner, so a second register is refused by design.
    import secrets

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User

    async def seed():
        salt = secrets.token_hex(16)
        async with AsyncSessionLocal() as db:
            db.add(User(username=username, password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()

    asyncio.run(seed())
    return _auth(client, username)


def _seed(username):
    """Artifact + note + agent + chat token (+ corrupt-scope token)."""
    import json
    import uuid

    from backend.account_security import PersonalApiToken
    from backend.database import AsyncSessionLocal
    from backend.models import (
        Artifact,
        ArtifactVersion,
        CustomAgent,
        Notebook,
        NotebookNote,
        User,
    )
    from sqlalchemy import select

    async def seed():
        async with AsyncSessionLocal() as db:
            user = await db.scalar(
                select(User).where(User.username == username))
            artifact = Artifact(id=uuid.uuid4().hex, user_id=user.id,
                                title="My Page", type="doc")
            db.add(artifact)
            await db.flush()
            db.add(ArtifactVersion(id=uuid.uuid4().hex,
                                   artifact_id=artifact.id, version=1,
                                   content="# Hello"))
            notebook = Notebook(id=uuid.uuid4().hex, user_id=user.id,
                                name="NB")
            db.add(notebook)
            await db.flush()
            db.add(NotebookNote(id=uuid.uuid4().hex,
                                notebook_id=notebook.id, user_id=user.id,
                                title="My Note", content="Note body"))
            db.add(CustomAgent(id=uuid.uuid4().hex[:12], user_id=user.id,
                               name="Helper"))
            db.add(PersonalApiToken(
                id=uuid.uuid4().hex, user_id=user.id, name="site chat",
                prefix="sgm_test", token_hash=(username + "x" * 64)[:64],
                scopes_json=json.dumps(["chat"])))
            db.add(PersonalApiToken(
                id=uuid.uuid4().hex, user_id=user.id, name="broken",
                prefix="sgm_bad", token_hash=(username + "y" * 64)[:64],
                scopes_json="{not json"))
            await db.commit()
            return artifact.id

    return asyncio.run(seed())


def test_overview_carries_whole_section_owner_scoped(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "rsdowner")
    artifact_id = _seed("rsdowner")
    other = _auth_other(client, "rsdother")
    _seed("rsdother")

    resp = client.get("/api/distribution/overview", headers=headers)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert set(data) == {"pages", "widgets", "datasets", "artifacts",
                         "notes", "publish_totals", "tokens", "agents"}
    assert data["publish_totals"] == {"artifacts": 1, "notes": 1}
    assert data["pages"] == [] and data["widgets"] == []
    assert data["datasets"] == []
    # Dropdown rows: id + title/name only, own rows only.
    assert data["artifacts"] == [{"id": artifact_id, "title": "My Page"}]
    assert [n["title"] for n in data["notes"]] == ["My Note"]
    assert set(data["notes"][0]) == {"id", "title"}
    assert [a["name"] for a in data["agents"]] == ["Helper"]
    assert set(data["agents"][0]) == {"id", "name"}
    # Tokens: prefix + scopes, never the token or its hash; a
    # corrupt scope blob degrades to none, never an invented scope.
    by_name = {t["name"]: t for t in data["tokens"]}
    assert by_name["site chat"]["scopes"] == ["chat"]
    assert by_name["site chat"]["prefix"] == "sgm_test"
    assert by_name["broken"]["scopes"] == []
    for token in data["tokens"]:
        assert set(token) == {"id", "name", "prefix", "scopes",
                              "revoked_at"}
    assert ("rsdowner" + "x" * 64)[:64] not in resp.text

    # Publish, then the overview (what the section re-reads) shows it.
    pub = client.post("/api/distribution/pages", headers=headers, json={
        "kind": "artifact", "source_id": artifact_id,
        "expires_in_hours": 168})
    assert pub.status_code == 201, pub.text
    again = client.get("/api/distribution/overview",
                       headers=headers).json()
    assert [p["title"] for p in again["pages"]] == ["My Page"]
    assert again["pages"][0]["revoked"] is False

    # The other account sees only its own rows.
    theirs = client.get("/api/distribution/overview",
                        headers=other).json()
    assert theirs["pages"] == []
    assert [a["title"] for a in theirs["artifacts"]] == ["My Page"]
    assert theirs["artifacts"][0]["id"] != artifact_id


def test_overview_needs_login(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    assert client.get("/api/distribution/overview").status_code in (401, 403)


def test_section_loads_once_and_refreshes_list_in_place():
    src = (_ROOT / "mainfiles/frontend/js/features/settings"
           / "distribution.js").read_text(encoding="utf-8")
    # One overview fetch; the seven-request gate is gone.
    assert "apiGet('/distribution/overview')" in src
    for gone in ("apiGet('/artifacts?limit=100')",
                 "apiGet('/notes?limit=100')",
                 "apiGet('/security/api-tokens')",
                 "apiGet('/agents')"):
        assert gone not in src
    # Publish / republish / widget-create refresh just the list so
    # the shown-once link or snippet is never wiped by a re-render.
    assert src.count("refreshPages();") >= 2
    assert src.count("refreshWidgets();") >= 1
    assert "showOnce('[data-pub-result]', 'Published link', data.url);" in src


def test_privacy_category_grouped_so_sharing_loads_alone():
    page = (_ROOT / "mainfiles/frontend/js/features/settings"
            / "settings_page.js").read_text(encoding="utf-8")
    # One group per job: opening Sharing must not also render and
    # fetch Data overview + Security cold.
    assert "{ id: 'sharing', label: 'Sharing', sections: ['distribution'] }" in page
    assert "{ id: 'security', label: 'Security', sections: ['security'] }" in page
    assert "sections: ['privacy-overview']" in page
    # Every privacy schema row keeps a browse home in Your data.
    schema = (_ROOT / "mainfiles/frontend/js/shared"
              / "settings_schema.js").read_text(encoding="utf-8")
    import re
    privacy_keys = re.findall(
        r"key: '(\w+)',[^}]*?category: 'privacy'", schema, re.S)
    assert privacy_keys, "no privacy schema keys found"
    for key in privacy_keys:
        group = page.split("privacy: [", 1)[1].split("sections: ['distribution']", 1)[0]
        assert f"'{key}'" in group, key
