"""RZ-A: owner-chosen computer folder grants (backend).

Invariants pinned here:
- A grant is owner-scoped, read or write, revocable; only the
  signed-in owner session can create/change/revoke/list grants
  (paired phone and PAT are refused at the auth floor).
- Grant paths must be absolute existing folders; the filesystem
  root, Sangam's data home (and anything containing it), the
  install folder, system folders and the home folder itself are
  refused in plain words.
- File tools (read/list/write/edit) work inside the Sangam
  workspace as before, and inside a granted folder by absolute
  path; everywhere else, traversal and symlink escapes are
  refused; a read grant never writes.
- Writing inside a granted folder always asks (never-Always
  floor); workspace writes keep their old policy.
- Restore quarantine revokes grants (and their undo entries).
- Grant changes and granted-folder writes land in the undo
  journal.
"""
from __future__ import annotations

import asyncio
import os
import sqlite3
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _api_client(tmp_path, monkeypatch):
    from backend import config
    from backend.config import settings

    # RZ-E: folders inside the install cannot be granted, and
    # the isolated runner's fixture temp lives inside its copy
    # of the tree — pin the install folder to a fixture path so
    # the shared folders below are outside it, as on a real PC.
    monkeypatch.setattr(config, "PROJECT_ROOT",
                        tmp_path / "SangamInstall")
    from backend.database import (
        Base,
        _register_models,
        get_engine,
        reset_engine_for_testing,
    )
    from backend.main import create_app
    from fastapi.testclient import TestClient

    _register_models()
    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/rza.db")
    monkeypatch.setattr(settings, "WORKSPACE_ROOT",
                        tmp_path / "workspace")
    (tmp_path / "workspace").mkdir(exist_ok=True)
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
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _seed_other(client, username):
    import secrets

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User

    async def seed():
        salt = secrets.token_hex(16)
        async with AsyncSessionLocal() as db:
            db.add(User(username=username, password_salt=salt,
                        password_hash=_hash_password(
                            "StrongPass123!", salt)))
            await db.commit()

    asyncio.run(seed())
    return _auth(client, username)


def _user_id(username):
    from sqlalchemy import select

    from backend.database import AsyncSessionLocal
    from backend.models import User

    async def fetch():
        async with AsyncSessionLocal() as db:
            return (await db.execute(select(User.id).where(
                User.username == username))).scalar_one()

    return asyncio.run(fetch())


# ------------------------------------------------------------------
# Path validation (pure)
# ------------------------------------------------------------------

def test_validate_grant_path_refusals(tmp_path, monkeypatch):
    from backend import config
    from backend.folder_grants import FolderGrantError, validate_grant_path

    monkeypatch.setattr(config, "PROJECT_ROOT",
                        tmp_path / "SangamInstall")
    shared = tmp_path / "shared"
    shared.mkdir()
    assert validate_grant_path(str(shared)) == shared.resolve()

    for bad, words in [
        ("relative/path", "full path"),
        (str(tmp_path / "missing"), "does not exist"),
        (str(shared / "file.txt"), "does not exist"),
        ("/", "whole computer"),
        ("", "Choose a folder"),
    ]:
        try:
            validate_grant_path(bad)
        except FolderGrantError as exc:
            assert words in str(exc), (bad, exc)
        else:
            raise AssertionError(f"accepted {bad!r}")

    (shared / "file.txt").write_text("x", encoding="utf-8")
    try:
        validate_grant_path(str(shared / "file.txt"))
    except FolderGrantError as exc:
        assert "not a folder" in str(exc)

    # Sangam data home, inside it, and anything containing it.
    data_home = tmp_path / "SangamData"
    (data_home / "history").mkdir(parents=True)
    monkeypatch.setattr(config, "DATA_HOME", data_home)
    for bad in (data_home, data_home / "history", tmp_path):
        try:
            validate_grant_path(str(bad))
        except FolderGrantError as exc:
            assert "Sangam" in str(exc), (bad, exc)
        else:
            raise AssertionError(f"accepted {bad}")

    # System folder and the home folder itself.
    monkeypatch.setattr(config, "DATA_HOME", tmp_path / "elsewhere")
    for bad in ("/etc", str(Path.home())):
        try:
            validate_grant_path(bad)
        except FolderGrantError:
            pass
        else:
            raise AssertionError(f"accepted {bad}")


def test_validate_grant_path_workspace_redundant(tmp_path, monkeypatch):
    from backend import config
    from backend.config import settings
    from backend.folder_grants import FolderGrantError, validate_grant_path

    monkeypatch.setattr(config, "PROJECT_ROOT",
                        tmp_path / "SangamInstall")
    workspace = tmp_path / "workspace"
    (workspace / "sub").mkdir(parents=True)
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", workspace)
    for bad in (workspace, workspace / "sub"):
        try:
            validate_grant_path(str(bad))
        except FolderGrantError as exc:
            assert "already" in str(exc)
        else:
            raise AssertionError(f"accepted {bad}")


# ------------------------------------------------------------------
# API CRUD + owner scope
# ------------------------------------------------------------------

def test_folder_grant_crud_and_owner_scope(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "rza_owner")
    shared = tmp_path / "shared"
    shared.mkdir()

    resp = client.post("/api/folder-grants", headers=headers, json={
        "path": str(shared), "permission": "read"})
    assert resp.status_code == 201, resp.text
    grant = resp.json()["grant"]
    assert grant["path"] == str(shared.resolve())
    assert grant["permission"] == "read"
    assert grant["exists"] is True
    assert grant["revoked"] is False
    assert grant["label"] == "shared"
    assert resp.json()["undo_journal_id"]

    listed = client.get("/api/folder-grants", headers=headers)
    assert listed.status_code == 200
    assert [g["id"] for g in listed.json()["grants"]] == [grant["id"]]
    assert listed.json()["workspace_root"]

    # Re-granting the same folder updates it, no duplicate row.
    again = client.post("/api/folder-grants", headers=headers, json={
        "path": str(shared), "permission": "write",
        "label": "My shared"})
    assert again.status_code == 200, again.text
    assert again.json()["grant"]["id"] == grant["id"]
    assert again.json()["grant"]["permission"] == "write"
    assert len(client.get("/api/folder-grants",
                          headers=headers).json()["grants"]) == 1

    patched = client.patch(f"/api/folder-grants/{grant['id']}",
                           headers=headers,
                           json={"permission": "read"})
    assert patched.status_code == 200, patched.text
    assert patched.json()["grant"]["permission"] == "read"
    assert patched.json()["grant"]["label"] == "My shared"

    # Another account sees nothing and cannot touch it.
    other = _seed_other(client, "rza_other")
    assert client.get("/api/folder-grants",
                      headers=other).json()["grants"] == []
    assert client.patch(f"/api/folder-grants/{grant['id']}",
                        headers=other,
                        json={"permission": "write"}).status_code == 404
    assert client.delete(f"/api/folder-grants/{grant['id']}",
                         headers=other).status_code == 404

    # The other account's login rotated the client cookies;
    # sign the owner back in so CSRF header and cookie agree.
    headers = _auth(client, "rza_owner")
    revoked = client.delete(f"/api/folder-grants/{grant['id']}",
                            headers=headers)
    assert revoked.status_code == 200, revoked.text
    assert revoked.json()["grant"]["revoked"] is True
    assert client.get("/api/folder-grants",
                      headers=headers).json()["grants"] == []
    with_revoked = client.get(
        "/api/folder-grants?include_revoked=true", headers=headers)
    assert len(with_revoked.json()["grants"]) == 1
    # Revoking again is a plain no-op, not an error.
    assert client.delete(f"/api/folder-grants/{grant['id']}",
                         headers=headers).status_code == 200

    # Bad paths / permissions are plain 422s.
    bad = client.post("/api/folder-grants", headers=headers,
                      json={"path": "relative", "permission": "read"})
    assert bad.status_code == 422
    assert "full path" in bad.json()["detail"]
    bad_perm = client.post("/api/folder-grants", headers=headers,
                           json={"path": str(shared),
                                 "permission": "admin"})
    assert bad_perm.status_code == 422


def test_paired_and_pat_cannot_manage_grants():
    from backend.account_security import pat_allows
    from backend.effect_kernel import paired_device_refusal

    for method in ("GET", "POST", "PATCH", "DELETE"):
        assert paired_device_refusal(
            method, "/api/folder-grants") is not None
        assert paired_device_refusal(
            method, "/api/folder-grants/abc") is not None
        for scopes in (["read"], ["chat"], ["admin-lite"]):
            assert not pat_allows(scopes, method, "/api/folder-grants")
            assert not pat_allows(
                scopes, method, "/api/folder-grants/abc")


# ------------------------------------------------------------------
# File tools inside / outside grants
# ------------------------------------------------------------------

def _grant(client, headers, path, permission):
    resp = client.post("/api/folder-grants", headers=headers,
                       json={"path": str(path),
                             "permission": permission})
    assert resp.status_code in (200, 201), resp.text
    return resp.json()["grant"]


def test_file_tools_respect_grants(tmp_path, monkeypatch):
    from backend.auth import tool_owner_id
    from backend.tools import builtin

    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "rza_tools")
    owner = _user_id("rza_tools")
    shared = tmp_path / "shared"
    (shared / "sub").mkdir(parents=True)
    (shared / "note.txt").write_text("shared hello", encoding="utf-8")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("not shared", encoding="utf-8")

    token = tool_owner_id.set(owner)
    try:
        # No grant yet: absolute path outside workspace is refused.
        out = asyncio.run(builtin.read_file_handler(
            str(shared / "note.txt")))
        assert "error" in out and "shared" in out["error"]

        _grant(client, headers, shared, "read")
        out = asyncio.run(builtin.read_file_handler(
            str(shared / "note.txt")))
        assert out["content"] == "shared hello"
        out = asyncio.run(builtin.list_files_handler(str(shared)))
        assert {f["name"] for f in out["files"]} >= {"note.txt"}
        # Read grant never writes or edits.
        out = asyncio.run(builtin.write_file_handler(
            str(shared / "new.txt"), "nope"))
        assert "error" in out and "read" in out["error"]
        assert not (shared / "new.txt").exists()
        out = asyncio.run(builtin.edit_file_handler(
            str(shared / "note.txt"), "hello", "bye"))
        assert "error" in out
        # Traversal and symlink escape out of the grant are refused.
        out = asyncio.run(builtin.read_file_handler(
            str(shared / ".." / "outside" / "secret.txt")))
        assert "error" in out
        (shared / "link").symlink_to(outside, target_is_directory=True)
        out = asyncio.run(builtin.read_file_handler(
            str(shared / "link" / "secret.txt")))
        assert "error" in out
        out = asyncio.run(builtin.read_file_handler(
            str(outside / "secret.txt")))
        assert "error" in out

        # Write grant: write + edit work and journal an undo.
        _grant(client, headers, shared, "write")
        out = asyncio.run(builtin.write_file_handler(
            str(shared / "made.txt"), "made by sangam"))
        assert out["ok"] and out["undo_journal_id"]
        assert (shared / "made.txt").read_text(encoding="utf-8") == "made by sangam"
        out = asyncio.run(builtin.edit_file_handler(
            str(shared / "note.txt"), "hello", "bye"))
        assert out["ok"] and out["undo_journal_id"]
        assert (shared / "note.txt").read_text(encoding="utf-8") == "shared bye"
        # Secret-shaped files stay unread even inside a grant.
        (shared / ".env").write_text("KEY=1", encoding="utf-8")
        out = asyncio.run(builtin.read_file_handler(
            str(shared / ".env")))
        assert "error" in out and "secret" in out["error"]

        # Workspace relative paths keep working as before.
        out = asyncio.run(builtin.write_file_handler(
            "ws.txt", "workspace"))
        assert out["ok"]
        out = asyncio.run(builtin.read_file_handler("ws.txt"))
        assert out["content"] == "workspace"
        # Relative traversal out of the workspace stays refused.
        out = asyncio.run(builtin.read_file_handler(
            "../shared/note.txt"))
        assert "error" in out

        # Revoke: access ends at once.
        grant_id = client.get("/api/folder-grants",
                              headers=headers).json()["grants"][0]["id"]
        client.delete(f"/api/folder-grants/{grant_id}", headers=headers)
        out = asyncio.run(builtin.read_file_handler(
            str(shared / "note.txt")))
        assert "error" in out
    finally:
        tool_owner_id.reset(token)


def test_grant_undo_journal_round_trip(tmp_path, monkeypatch):
    from backend.database import AsyncSessionLocal
    from backend.undo_journal import undo_entry

    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "rza_undo")
    owner = _user_id("rza_undo")
    shared = tmp_path / "shared"
    shared.mkdir()
    created = client.post("/api/folder-grants", headers=headers,
                          json={"path": str(shared),
                                "permission": "write"})
    journal_id = created.json()["undo_journal_id"]

    async def undo():
        async with AsyncSessionLocal() as db:
            result = await undo_entry(db, owner, journal_id)
            await db.commit()
            return result

    asyncio.run(undo())
    assert client.get("/api/folder-grants",
                      headers=headers).json()["grants"] == []


def test_granted_write_never_always(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.effect_kernel import classify_tool_effect, is_never_always
    from backend.permission_policy import DEFAULT_POLICY as default_policy

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", workspace)
    granted = str(tmp_path / "shared" / "f.txt")

    assert classify_tool_effect(
        "write_file", {"path": granted},
        workspace_root=str(workspace)) == "write"
    assert is_never_always(
        "edit_file", {"path": granted}, workspace_root=str(workspace))
    # Workspace writes (relative or absolute) keep the old policy.
    assert classify_tool_effect(
        "write_file", {"path": "f.txt"},
        workspace_root=str(workspace)) is None
    assert classify_tool_effect(
        "write_file", {"path": str(workspace / "f.txt")},
        workspace_root=str(workspace)) is None
    # No-args classification (permissions screen) is unchanged.
    assert classify_tool_effect("write_file") is None

    decision = default_policy.evaluate(
        "write_file", {"path": granted}, stored_choice="allow_always")
    assert decision.decision == "ask"
    decision = default_policy.evaluate(
        "write_file", {"path": granted}, approval_policy="automatic")
    assert decision.decision == "ask"
    decision = default_policy.evaluate(
        "write_file", {"path": "f.txt"}, stored_choice="allow_always")
    assert decision.decision == "allow"


# ------------------------------------------------------------------
# Restore quarantine
# ------------------------------------------------------------------

def test_restore_quarantine_revokes_grants(tmp_path):
    from backend.restore_quarantine import (
        plain_quarantine_summary,
        quarantine_authority_db,
    )

    db = tmp_path / "restored.db"
    conn = sqlite3.connect(db)
    conn.executescript(
        """
        CREATE TABLE folder_grants (id TEXT PRIMARY KEY,
            user_id TEXT, path TEXT, label TEXT, permission TEXT,
            revoked_at TEXT, created_at TEXT, updated_at TEXT);
        INSERT INTO folder_grants VALUES
            ('g1','u1','/home/x/shared','shared','write',NULL,'','');
        INSERT INTO folder_grants VALUES
            ('g2','u1','/home/x/old','old','read','2026-01-01','','');
        CREATE TABLE undo_journal (id TEXT PRIMARY KEY,
            user_id TEXT, inverse_kind TEXT, status TEXT);
        INSERT INTO undo_journal VALUES
            ('j1','u1','folder_grant_restore','pending');
        INSERT INTO undo_journal VALUES
            ('j2','u1','file_restore','pending');
        """)
    conn.commit()
    conn.close()

    counts = quarantine_authority_db(db)
    assert counts["folder_grants_revoked"] == 1
    assert counts["folder_grant_undo_expired"] == 1
    assert "shared folder" in plain_quarantine_summary(counts)
    conn = sqlite3.connect(db)
    rows = dict(conn.execute(
        "SELECT id, revoked_at IS NOT NULL FROM folder_grants"))
    assert rows == {"g1": 1, "g2": 1}
    status = dict(conn.execute(
        "SELECT id, status FROM undo_journal"))
    assert status["j1"] != "pending"
    assert status["j2"] == "pending"
    conn.close()
