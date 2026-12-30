"""Phase 3 batch P3-38 — Knowledge Base incremental sync, watched folders
(reference #13 open-webui/open-webui, ADAPT P1, ideas only).

Non-vacuity throughout (real Chroma, with a counting wrapper around
the real ``rag.index_document`` so the counts prove the mechanism and
``GET /knowledge/retrieve`` proves the content is really there):
* add a file -> sync ingests exactly it (index called once, for that file);
* modify one file -> only that file re-ingested, the other untouched;
* delete a file -> its content is no longer retrievable;
* unchanged tree -> sync is a no-op with zero re-ingests;
* a folder outside the allowed root is refused (422 at create);
* disabled source -> sync is 409; deleting a source removes its
  mirrored files; another account cannot see the source at all.
"""
from __future__ import annotations

import asyncio
import importlib
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest
from fastapi.testclient import TestClient

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend import kb_sync  # noqa: E402
from backend.api_routes import knowledge_routes  # noqa: E402,F401 — registers WatchedFolder/WatchedFile tables
from backend.config import settings  # noqa: E402
from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.main import create_app  # noqa: E402

USER = "p338_user"
OTHER_USER = "p338_other"


# ------------------------------------------------------------- pure: paths + scan

def test_resolve_allowed_path_accepts_inside_rejects_outside(tmp_path):
    root = tmp_path / "workspace"
    (root / "notes").mkdir(parents=True)
    assert kb_sync.resolve_allowed_path(str(root / "notes"), root) == (root / "notes").resolve()
    # A relative path is relative to the workspace root, not the CWD.
    assert kb_sync.resolve_allowed_path("notes", root) == (root / "notes").resolve()
    with pytest.raises(kb_sync.WatchedFolderError, match="inside the workspace"):
        kb_sync.resolve_allowed_path(str(tmp_path / "elsewhere"), root)
    with pytest.raises(kb_sync.WatchedFolderError, match="existing directory"):
        kb_sync.resolve_allowed_path(str(root / "missing"), root)
    with pytest.raises(kb_sync.WatchedFolderError, match="existing directory"):
        kb_sync.resolve_allowed_path(str(root / "notes" / "x.txt"), root)


def test_resolve_allowed_path_refuses_symlink_escaping_root(tmp_path):
    root = tmp_path / "workspace"
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("secret", encoding="utf-8")
    root.mkdir()
    (root / "escape").symlink_to(outside, target_is_directory=True)
    with pytest.raises(kb_sync.WatchedFolderError, match="inside the workspace"):
        kb_sync.resolve_allowed_path(str(root / "escape"), root)


def test_scan_folder_skips_hidden_and_unsyncable_and_hashes(tmp_path):
    root = tmp_path / "notes"
    root.mkdir()
    (root / "a.txt").write_text("alpha quokka", encoding="utf-8")
    (root / "b.md").write_text("# Beta\nbeta wombat", encoding="utf-8")
    (root / ".hidden.txt").write_text("must not sync", encoding="utf-8")
    (root / ".git").mkdir()
    (root / ".git" / "config").write_text("must not sync", encoding="utf-8")
    (root / "photo.png").write_bytes(b"\x89PNG not really")
    scan = kb_sync.scan_folder(root)
    assert sorted(f.rel_path for f in scan.files) == ["a.txt", "b.md"]
    # Hidden file + png are counted skipped; .git is pruned as a whole
    # directory, so its contents are never visited (and not counted).
    assert scan.skipped == 2
    assert not scan.truncated
    first = {f.rel_path: f.sha256 for f in scan.files}
    (root / "a.txt").write_text("alpha quokka edited", encoding="utf-8")
    second = kb_sync.scan_folder(root)
    by_rel = {f.rel_path: f.sha256 for f in second.files}
    assert by_rel["a.txt"] != first["a.txt"]
    assert by_rel["b.md"] == first["b.md"]


def test_scan_folder_cap_is_enforced(monkeypatch, tmp_path):
    root = tmp_path / "notes"
    root.mkdir()
    for i in range(5):
        (root / f"f{i}.txt").write_text(f"file {i}", encoding="utf-8")
    monkeypatch.setattr(kb_sync, "MAX_FILES_PER_SYNC", 3)
    scan = kb_sync.scan_folder(root)
    assert len(scan.files) == 3
    assert scan.truncated is True
    assert scan.skipped == 2


# ------------------------------------------------------- API: client fixture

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
    client = _api_client(tmp_path, monkeypatch)
    import backend.rag as rag_mod

    calls: list = []
    deletions: list = []
    real_index = rag_mod.index_document
    real_delete = rag_mod.delete_document_chunks

    def counting_index(file_id, text, filename):
        calls.append((file_id, filename))
        return real_index(file_id, text, filename)

    def counting_delete(file_id):
        deletions.append(file_id)
        return real_delete(file_id)

    monkeypatch.setattr(rag_mod, "index_document", counting_index)
    monkeypatch.setattr(rag_mod, "delete_document_chunks", counting_delete)
    return {"client": client, "workspace": workspace,
            "calls": calls, "deletions": deletions}


def _auth_headers(client, username=USER):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _create_source(env, name="Notes", subdir="notes"):
    client = env["client"]
    folder = env["workspace"] / subdir
    folder.mkdir(exist_ok=True)
    h = _auth_headers(client)
    r = client.post("/api/knowledge/watched-folders",
                    json={"path": str(folder), "name": name}, headers=h)
    assert r.status_code == 200, r.text
    return h, folder, r.json()


def _other_account(env):
    # Sangam auth is single-user: /api/auth/register 403s once an
    # account exists, so the second account is seeded directly in the
    # test DB (same scrypt hash register uses) and then logs in
    # normally (P3-32 precedent). It gets its own TestClient: the
    # CSRF cookie is per-client.
    import secrets

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User

    async def _seed():
        async with AsyncSessionLocal() as db:
            salt = secrets.token_hex(16)
            db.add(User(username=OTHER_USER, password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()

    asyncio.run(_seed())
    other_client = TestClient(env["client"].app)
    data = other_client.post("/api/auth/login",
                             json={"username": OTHER_USER,
                                   "password": "StrongPass123!"}).json()
    return other_client, {"Authorization": f"Bearer {data['access_token']}",
                          "X-CSRF-Token": data["csrf_token"]}


def _retrieve(client, h, query):
    r = client.get("/api/knowledge/retrieve",
                   params={"q": query}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()["results"]


def _mentions(results, token):
    return [r for r in results
            if token in (r.get("text") or "")
            or token in ((r.get("citation") or {}).get("filename") or "")]


# ------------------------------------------------------- API: incremental sync

def test_create_syncs_initial_tree_and_retrieves(env):
    h, folder, body = _create_source(env)
    (folder / "a.txt").write_text("alpha quokka dances at dawn", encoding="utf-8")
    (folder / "b.md").write_text("# Beta\nbeta wombat naps at noon", encoding="utf-8")
    # The create ran on the empty folder; sync now ingests exactly the two new files.
    env["calls"].clear()
    r = env["client"].post(
        f"/api/knowledge/watched-folders/{body['source']['id']}/sync",
        json={}, headers=h)
    assert r.status_code == 200, r.text
    sync = r.json()["sync"]
    assert sync["added"] == 2 and sync["changed"] == 0
    assert sync["removed"] == 0 and sync["unchanged"] == 0
    assert len(env["calls"]) == 2
    assert {name for _, name in env["calls"]} == {"a.txt", "b.md"}
    assert body["source"]["files_count"] == 0  # create-time count was the empty tree
    assert r.json()["source"]["files_count"] == 2
    assert r.json()["source"]["last_added"] == 2
    # The content is really retrievable, not just counted.
    assert _mentions(_retrieve(env["client"], h, "quokka"), "quokka"), \
        "added file a.txt not retrievable after sync"
    assert _mentions(_retrieve(env["client"], h, "wombat"), "wombat"), \
        "added file b.md not retrievable after sync"


def test_modify_one_file_reingests_only_that_file(env):
    h, folder, body = _create_source(env)
    (folder / "a.txt").write_text("alpha quokka dances at dawn", encoding="utf-8")
    (folder / "b.md").write_text("# Beta\nbeta wombat naps at noon", encoding="utf-8")
    source_id = body["source"]["id"]
    client = env["client"]
    r = client.post(f"/api/knowledge/watched-folders/{source_id}/sync",
                    json={}, headers=h)
    assert r.json()["sync"]["added"] == 2
    file_ids = {name: fid for fid, name in env["calls"]}
    env["calls"].clear()
    (folder / "a.txt").write_text("alpha quokka dances at dusk now", encoding="utf-8")
    r = client.post(f"/api/knowledge/watched-folders/{source_id}/sync",
                    json={}, headers=h)
    assert r.status_code == 200, r.text
    sync = r.json()["sync"]
    assert sync == {**sync, "added": 0, "changed": 1, "removed": 0,
                    "unchanged": 1, "skipped": 0}, sync
    # Exactly one re-ingest, and it is the changed file — b.md untouched.
    assert len(env["calls"]) == 1, env["calls"]
    assert env["calls"][0] == (file_ids["a.txt"], "a.txt")
    # The new text is what retrieval returns; the old wording is gone.
    assert _mentions(_retrieve(client, h, "dusk"), "dusk")
    assert not _mentions(_retrieve(client, h, "dawn"), "dawn")


def test_unchanged_tree_is_a_noop(env):
    h, folder, body = _create_source(env)
    (folder / "a.txt").write_text("alpha quokka dances at dawn", encoding="utf-8")
    source_id = body["source"]["id"]
    client = env["client"]
    assert client.post(
        f"/api/knowledge/watched-folders/{source_id}/sync",
        json={}, headers=h).json()["sync"]["added"] == 1
    env["calls"].clear()
    r = client.post(f"/api/knowledge/watched-folders/{source_id}/sync",
                    json={}, headers=h)
    assert r.status_code == 200, r.text
    sync = r.json()["sync"]
    assert sync["added"] == 0 and sync["changed"] == 0
    assert sync["removed"] == 0 and sync["unchanged"] == 1
    assert env["calls"] == [], "unchanged tree must not re-ingest anything"


def test_delete_file_removes_it_from_retrieval(env):
    h, folder, body = _create_source(env)
    (folder / "a.txt").write_text("alpha quokka dances at dawn", encoding="utf-8")
    (folder / "b.md").write_text("# Beta\nbeta wombat naps at noon", encoding="utf-8")
    source_id = body["source"]["id"]
    client = env["client"]
    assert client.post(
        f"/api/knowledge/watched-folders/{source_id}/sync",
        json={}, headers=h).json()["sync"]["added"] == 2
    assert _mentions(_retrieve(client, h, "wombat"), "wombat")
    env["deletions"].clear()
    (folder / "b.md").unlink()
    r = client.post(f"/api/knowledge/watched-folders/{source_id}/sync",
                    json={}, headers=h)
    assert r.status_code == 200, r.text
    sync = r.json()["sync"]
    assert sync["removed"] == 1 and sync["unchanged"] == 1
    assert len(env["deletions"]) == 1, "removed file's chunks must be deleted"
    assert not _mentions(_retrieve(client, h, "wombat"), "wombat"), \
        "deleted file b.md is still retrievable after sync"
    assert _mentions(_retrieve(client, h, "quokka"), "quokka"), \
        "the surviving file must stay retrievable"
    detail = client.get(
        f"/api/knowledge/watched-folders/{source_id}", headers=h).json()
    assert [f["rel_path"] for f in detail["files"]] == ["a.txt"]


def test_hidden_and_unsyncable_files_are_skipped_not_ingested(env):
    h, folder, body = _create_source(env)
    (folder / "a.txt").write_text("alpha quokka dances at dawn", encoding="utf-8")
    (folder / ".secret.txt").write_text("hidden quokka", encoding="utf-8")
    (folder / "photo.png").write_bytes(b"\x89PNG not really")
    source_id = body["source"]["id"]
    r = env["client"].post(
        f"/api/knowledge/watched-folders/{source_id}/sync",
        json={}, headers=h)
    assert r.status_code == 200, r.text
    sync = r.json()["sync"]
    assert sync["added"] == 1 and sync["skipped"] == 2, sync
    assert not _mentions(_retrieve(env["client"], h, "hidden"), "hidden")


# ------------------------------------------------------- API: guards + lifecycle

def test_create_refuses_path_outside_workspace_root(env):
    h = _auth_headers(env["client"])
    outside = env["workspace"].parent / "outside"
    outside.mkdir(exist_ok=True)
    r = env["client"].post("/api/knowledge/watched-folders",
                           json={"path": str(outside), "name": "Escape"},
                           headers=h)
    assert r.status_code == 422, r.text
    assert "workspace root" in r.json()["detail"]
    r = env["client"].post("/api/knowledge/watched-folders",
                           json={"path": "/etc", "name": "System"},
                           headers=h)
    assert r.status_code == 422, r.text
    r = env["client"].get("/api/knowledge/watched-folders", headers=h)
    assert r.json()["sources"] == []


def test_create_refuses_duplicate_path(env):
    h, folder, body = _create_source(env)
    r = env["client"].post("/api/knowledge/watched-folders",
                           json={"path": str(folder), "name": "Again"},
                           headers=h)
    assert r.status_code == 409, r.text


def test_disabled_source_cannot_sync_until_re_enabled(env):
    h, folder, body = _create_source(env)
    source_id = body["source"]["id"]
    client = env["client"]
    (folder / "a.txt").write_text("alpha quokka dances at dawn", encoding="utf-8")
    r = client.patch(f"/api/knowledge/watched-folders/{source_id}",
                     json={"enabled": False}, headers=h)
    assert r.status_code == 200 and r.json()["source"]["enabled"] is False
    r = client.post(f"/api/knowledge/watched-folders/{source_id}/sync",
                    json={}, headers=h)
    assert r.status_code == 409, r.text
    r = client.patch(f"/api/knowledge/watched-folders/{source_id}",
                     json={"enabled": True}, headers=h)
    assert r.json()["source"]["enabled"] is True
    r = client.post(f"/api/knowledge/watched-folders/{source_id}/sync",
                    json={}, headers=h)
    assert r.status_code == 200 and r.json()["sync"]["added"] == 1


def test_delete_source_removes_mirrored_files(env):
    h, folder, body = _create_source(env)
    (folder / "a.txt").write_text("alpha quokka dances at dawn", encoding="utf-8")
    source_id = body["source"]["id"]
    client = env["client"]
    assert client.post(
        f"/api/knowledge/watched-folders/{source_id}/sync",
        json={}, headers=h).json()["sync"]["added"] == 1
    assert _mentions(_retrieve(client, h, "quokka"), "quokka")
    r = client.delete(f"/api/knowledge/watched-folders/{source_id}", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["files_removed"] == 1
    assert client.get(f"/api/knowledge/watched-folders/{source_id}",
                      headers=h).status_code == 404
    assert not _mentions(_retrieve(client, h, "quokka"), "quokka"), \
        "mirrored content must stop being retrievable after source delete"


def test_other_account_cannot_see_source(env):
    h, folder, body = _create_source(env)
    source_id = body["source"]["id"]
    other_client, other = _other_account(env)
    assert other_client.get("/api/knowledge/watched-folders",
                            headers=other).json()["sources"] == []
    assert other_client.get(
        f"/api/knowledge/watched-folders/{source_id}",
        headers=other).status_code == 404
    assert other_client.post(
        f"/api/knowledge/watched-folders/{source_id}/sync",
        json={}, headers=other).status_code == 404
    # The owner's source is untouched by the other account's probes.
    assert env["client"].get(
        f"/api/knowledge/watched-folders/{source_id}",
        headers=h).status_code == 200
