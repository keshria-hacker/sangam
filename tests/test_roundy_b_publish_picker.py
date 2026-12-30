"""Round Y lane B: publish picker beyond first 100 + delete-Undo truth.

Defects at base bc7eba124:
1. Sharing publish picker loaded only first 100 artifacts/notes;
   item 101+ unreachable (honest hint, dead end).
2. Deleting a document/design artifact journaled versions but not
   its saved mini-app data (ArtifactKVEntry cascaded away), so Undo
   silently dropped that data.
3. Document/media delete promised Undo in confirm, then said
   nothing when no undo copy fit.
"""
from __future__ import annotations

import asyncio
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _client(tmp_path, monkeypatch):
    import backend.models  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient
    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/ryb.db")
    reset_engine_for_testing()

    async def create():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    asyncio.run(create())
    return TestClient(create_app())


def _auth(client, username):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _seed_many(username, other=False):
    import uuid

    from backend.database import AsyncSessionLocal
    from backend.models import (
        Artifact,
        ArtifactKVEntry,
        ArtifactVersion,
        Notebook,
        NotebookNote,
        User,
    )
    from sqlalchemy import select

    async def seed():
        async with AsyncSessionLocal() as db:
            user = await db.scalar(select(User).where(
                User.username == username))
            base = datetime(2026, 1, 1, tzinfo=UTC)
            oldest = None
            for i in range(105):
                aid = uuid.uuid4().hex
                title = f"Needle {i:03d}" if not other else "Needle secret"
                db.add(Artifact(id=aid, user_id=user.id, title=title,
                                type="doc",
                                created_at=base + timedelta(days=i),
                                updated_at=base + timedelta(days=i)))
                if i == 0:
                    oldest = aid
                    db.add(ArtifactVersion(
                        id=uuid.uuid4().hex, artifact_id=aid, version=1,
                        content="# Oldest needle body"))
                    db.add(ArtifactKVEntry(
                        id=uuid.uuid4().hex[:12], artifact_id=aid,
                        user_id=user.id, key="score",
                        value_json='{"points": 42}', value_bytes=14))
                if other:
                    break
            nb = Notebook(id=uuid.uuid4().hex, user_id=user.id, name="NB")
            db.add(nb)
            await db.flush()
            for i in range(105 if not other else 1):
                db.add(NotebookNote(
                    id=uuid.uuid4().hex, notebook_id=nb.id,
                    user_id=user.id, title=f"Note {i:03d}",
                    content="body",
                    created_at=base + timedelta(days=i)))
            await db.commit()
            return oldest
    return asyncio.run(seed())


def _seed_other(client, username):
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


def test_picker_reaches_beyond_100_owner_scoped(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client, "rybowner")
    oldest = _seed_many("rybowner")
    other = _seed_other(client, "rybother")
    _seed_many("rybother", other=True)

    overview = client.get("/api/distribution/overview",
                          headers=headers).json()
    assert len(overview["artifacts"]) == 100
    assert overview["publish_totals"] == {"artifacts": 105, "notes": 105}
    assert oldest not in [a["id"] for a in overview["artifacts"]]

    # Search reaches the oldest (beyond first 100), own rows only.
    found = client.get("/api/distribution/publish-sources",
                       params={"q": "Needle 000"}, headers=headers)
    assert found.status_code == 200, found.text
    data = found.json()
    assert [a["id"] for a in data["artifacts"]] == [oldest]
    assert data["totals"] == {"artifacts": 1, "notes": 0}
    secret = client.get("/api/distribution/publish-sources",
                        params={"q": "secret"}, headers=headers).json()
    assert secret["artifacts"] == [] and secret["totals"]["artifacts"] == 0
    # LIKE wildcards are literal, not a match-all.
    wild = client.get("/api/distribution/publish-sources",
                      params={"q": "%"}, headers=headers).json()
    assert wild["totals"] == {"artifacts": 0, "notes": 0}
    # Load more paging: second page carries the remaining 5 each.
    page2 = client.get("/api/distribution/publish-sources",
                       params={"offset": 100, "limit": 100},
                       headers=headers).json()
    assert len(page2["artifacts"]) == 5 and len(page2["notes"]) == 5
    assert page2["totals"] == {"artifacts": 105, "notes": 105}
    assert oldest in [a["id"] for a in page2["artifacts"]]
    # Bounds refused plainly by validation, login required.
    assert client.get("/api/distribution/publish-sources",
                      params={"limit": 0},
                      headers=headers).status_code == 422
    assert client.get(
        "/api/distribution/publish-sources").status_code in (401, 403)
    assert other  # other account exists; its rows never leaked above

    # The beyond-100 item actually publishes (owner click = approval).
    pub = client.post("/api/distribution/pages", headers=headers, json={
        "kind": "artifact", "source_id": oldest, "expires_in_hours": 168})
    assert pub.status_code == 201, pub.text


def test_delete_undo_restores_saved_app_data(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client, "rybkv")
    oldest = _seed_many("rybkv")
    deleted = client.delete(f"/api/artifacts/{oldest}", headers=headers)
    assert deleted.status_code == 200, deleted.text
    entry = deleted.json()["undo_journal_id"]
    undone = client.post(f"/api/undo/{entry}", headers=headers, json={})
    assert undone.status_code == 200, undone.text

    from backend.database import AsyncSessionLocal
    from backend.models import ArtifactKVEntry
    from sqlalchemy import select

    async def kv():
        async with AsyncSessionLocal() as db:
            rows = (await db.execute(select(ArtifactKVEntry).where(
                ArtifactKVEntry.artifact_id == oldest))).scalars().all()
            return [(r.key, r.value_json) for r in rows]
    assert asyncio.run(kv()) == [("score", '{"points": 42}')]


def test_picker_ui_search_load_more_and_confirm():
    src = (_ROOT / "mainfiles/frontend/js/features/settings"
           / "distribution.js").read_text(encoding="utf-8")
    assert "data-pub-search" in src
    assert "data-pub-more" in src
    assert "/distribution/publish-sources" in src
    assert "Showing the first 100" not in src
    assert "of ${" in src or "Showing" in src
    # Publish asks first (approval, never Always), naming the item.
    assert "Publish \"" in src or 'Publish “' in src or "Publish this page?" in src


def test_delete_no_undo_copy_is_said_plainly():
    hub = (_ROOT / "mainfiles/frontend/js/features/create"
           / "hub.js").read_text(encoding="utf-8")
    media = (_ROOT / "mainfiles/frontend/js/features/media"
             / "media.js").read_text(encoding="utf-8")
    studio = (_ROOT / "mainfiles/frontend/js/features/media"
              / "studio.js").read_text(encoding="utf-8")
    for src in (hub, media, studio):
        assert "too large to keep an undo copy" in src
