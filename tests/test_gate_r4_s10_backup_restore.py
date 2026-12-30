"""PRE-OWNER-GATE R4 §10 — backup/restore proof on the candidate.

End to end through Sangam's own doors, no hand-made database:
a real account, chat, settings change, enabled automation, enabled
workflow (with webhook credential) and a personal API token are
created via the API in a real data home
(``<install>/SangamData/history/sangam.db``), backed up via
``POST /api/backups/run`` (KF-08 WAL-safe snapshot), and the backup
database is restored onto a clean install's data home. The restored
copy must open with history/settings/automations present, while
restored authority is quarantined: workflows/automations off,
webhook credential cleared, API token revoked, sessions gone, and a
plain notice recorded. A backup taken in the very first session
(before any restart) must quarantine the same way.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import sqlite3
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

from cryptography.fernet import Fernet

os.environ.setdefault("MASTER_KEY", Fernet.generate_key().decode())

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

CREDS = {"username": "gate_r4_owner", "password": "StrongPass123!"}


def _open_home(db_path: Path, monkeypatch):
    """Point the backend at one data home and run real startup
    (``init_db`` — the reconcile/quarantine path), then a client."""
    from backend.config import settings
    from backend.database import init_db, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    db_path.parent.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{db_path}")
    monkeypatch.setenv("CHROMA_DB_PATH",
                       str(db_path.parent.parent / "chromadb"))
    reset_engine_for_testing()
    asyncio.run(init_db())
    return TestClient(create_app(), raise_server_exceptions=False)


def _login(client):
    r = client.post("/api/auth/login", json=CREDS)
    assert r.status_code == 200, r.text
    data = r.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _seed(client, db_path: Path):
    r = client.post("/api/auth/register", json=CREDS)
    assert r.status_code in (200, 201), r.text
    data = r.json()
    h = {"Authorization": f"Bearer {data['access_token']}",
         "X-CSRF-Token": data["csrf_token"]}
    chat = client.post("/api/chats",
                       json={"title": "Gate R4 history chat",
                             "model": "ollama:test-model"}, headers=h)
    assert chat.status_code in (200, 201), chat.text
    r = client.put("/api/user/settings",
                   json={"settings": {"theme": "dark"}}, headers=h)
    assert r.status_code == 200, r.text
    auto = client.post("/api/automations", headers=h, json={
        "name": "gate-r4-auto", "trigger": "daily@09:00",
        "action": "agent", "config": {"task": "hi"}, "enabled": True})
    assert auto.status_code == 201, auto.text
    wf = client.post("/api/workflows", headers=h, json={
        "name": "gate-r4-flow", "trigger": "daily@09:00",
        "enabled": True,
        "definition": {"nodes": [{"id": "t", "type": "text",
                                  "config": {"text": "hello"}}],
                       "edges": []}})
    assert wf.status_code == 201, wf.text
    token = client.post("/api/security/api-tokens", headers=h,
                        json={"name": "gate-r4", "scopes": ["chat"]})
    assert token.status_code == 201, token.text
    # Live authority with no simple API door in a test: one pending
    # agent approval and one stored allow-always permission.
    conn = sqlite3.connect(str(db_path))
    try:
        with conn:
            conn.execute(
                "INSERT INTO agent_approvals (id, tool, args_json, "
                "status, created_at) VALUES ('gate-r4-approval', "
                "'send_email', '{}', 'pending', "
                "'2026-12-25 00:00:00')")
            cols = {r[1] for r in conn.execute(
                "PRAGMA table_info(tool_permissions)")}
            user_id = conn.execute(
                "SELECT id FROM users WHERE username=?",
                (CREDS["username"],)).fetchone()[0]
            values = {"id": "gate-r4-perm", "user_id": user_id,
                      "tool": "send_email", "choice": "allow_always",
                      "created_at": "2026-12-25 00:00:00",
                      "updated_at": "2026-12-25 00:00:00"}
            use = [c for c in values if c in cols]
            conn.execute(
                f"INSERT INTO tool_permissions ({', '.join(use)}) "
                f"VALUES ({', '.join('?' * len(use))})",
                [values[c] for c in use])
    finally:
        conn.close()
    return h, {"chat_id": chat.json()["id"],
               "automation_id": auto.json()["id"],
               "workflow_id": wf.json()["id"],
               "pat": token.json()["token"]}


def _scalar(db_path: Path, sql: str):
    conn = sqlite3.connect(str(db_path))
    try:
        return conn.execute(sql).fetchone()[0]
    finally:
        conn.close()


def _backup(client, h, dest: Path) -> Path:
    r = client.post("/api/backups/run", headers=h, json={
        "destination": str(dest), "retention": 5, "verify": True})
    assert r.status_code == 200, r.text
    result = r.json()
    assert result["ok"] is True and result["verified"] is True, result
    folder = Path(result["path"])
    assert (folder / "sangam.db").is_file()
    assert (folder / "manifest.json").is_file()
    sidecars = [p for p in folder.rglob("*")
                if p.name.endswith(("-wal", "-shm", "-journal"))]
    assert sidecars == []
    return folder


def _restore_onto_clean(backup_folder: Path, clean_db: Path,
                        monkeypatch):
    """Copy the backup database into a clean install's data home
    (the documented restore) and start Sangam on it."""
    clean_db.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(backup_folder / "sangam.db", clean_db)
    return _open_home(clean_db, monkeypatch)


def _assert_restored_quarantined(client, clean_db: Path, seeded):
    # Restored sign-in sessions were ended (before we log in again).
    assert _scalar(clean_db, "SELECT COUNT(*) FROM auth_sessions") == 0
    # History/settings/automations open on the restored copy.
    h = _login(client)
    chats = client.get("/api/chats", headers=h)
    assert chats.status_code == 200, chats.text
    assert seeded["chat_id"] in {c["id"] for c in chats.json()}
    settings = client.get("/api/user/settings", headers=h).json()
    assert settings["settings"].get("theme") == "dark", settings
    autos = client.get("/api/automations", headers=h).json()
    auto_rows = autos["automations"] if isinstance(autos, dict) else autos
    mine = [a for a in auto_rows if a["id"] == seeded["automation_id"]]
    assert mine and mine[0]["enabled"] is False, mine
    flows = client.get("/api/workflows", headers=h).json()
    flow_rows = flows["workflows"] if isinstance(flows, dict) else flows
    mine_wf = [w for w in flow_rows if w["id"] == seeded["workflow_id"]]
    assert mine_wf and mine_wf[0]["enabled"] is False, mine_wf
    # Authority did not come back live.
    assert _scalar(clean_db,
                   "SELECT COUNT(*) FROM workflows WHERE enabled=1") == 0
    assert _scalar(clean_db,
                   "SELECT COUNT(*) FROM automations WHERE enabled=1") == 0
    assert _scalar(clean_db, "SELECT webhook_token FROM workflows "
                             f"WHERE id='{seeded['workflow_id']}'") is None
    assert _scalar(clean_db, "SELECT COUNT(*) FROM personal_api_tokens "
                             "WHERE revoked_at IS NULL") == 0
    assert _scalar(clean_db, "SELECT status FROM agent_approvals "
                             "WHERE id='gate-r4-approval'") != "pending"
    assert _scalar(clean_db, "SELECT choice FROM tool_permissions "
                             "WHERE id='gate-r4-perm'") == "ask"
    # The pre-restore personal token no longer authenticates.
    r = client.get("/api/chats",
                   headers={"Authorization": f"Bearer {seeded['pat']}"})
    assert r.status_code in (401, 403), r.status_code
    # Plain notice recorded next to the database.
    notice = clean_db.parent / "DATA_HOME_NOTICE.txt"
    assert notice.is_file()
    text = notice.read_text(encoding="utf-8")
    assert "not allowed back live" in text or \
        "did not come back live" in text, text[:400]
    from backend.data_home import data_home_status
    assert data_home_status()["status"] == "restore_quarantined"


def test_backup_restore_onto_clean_install_quarantines(tmp_path,
                                                         monkeypatch):
    source_db = tmp_path / "install-a" / "SangamData" / "history" / "sangam.db"
    client = _open_home(source_db, monkeypatch)
    h, seeded = _seed(client, source_db)
    # Realistic owner copy: Sangam has been restarted at least once.
    client = _open_home(source_db, monkeypatch)
    h = _login(client)
    assert _scalar(source_db, "SELECT COUNT(*) FROM workflows "
                              "WHERE enabled=1") == 1
    folder = _backup(client, h, tmp_path / "my-backups")

    clean_db = tmp_path / "install-b" / "SangamData" / "history" / "sangam.db"
    restored = _restore_onto_clean(folder, clean_db, monkeypatch)
    _assert_restored_quarantined(restored, clean_db, seeded)
    # Source home untouched by the restore.
    assert _scalar(source_db, "SELECT COUNT(*) FROM workflows "
                              "WHERE enabled=1") == 1


def test_first_session_backup_restore_quarantines(tmp_path, monkeypatch):
    """Backup taken before any restart (identity not yet recorded by
    a second start) must still quarantine on a clean install."""
    source_db = tmp_path / "install-a" / "SangamData" / "history" / "sangam.db"
    client = _open_home(source_db, monkeypatch)
    h, seeded = _seed(client, source_db)
    folder = _backup(client, h, tmp_path / "my-backups")

    clean_db = tmp_path / "install-b" / "SangamData" / "history" / "sangam.db"
    restored = _restore_onto_clean(folder, clean_db, monkeypatch)
    _assert_restored_quarantined(restored, clean_db, seeded)
