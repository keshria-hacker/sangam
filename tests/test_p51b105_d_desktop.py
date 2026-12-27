"""P51B105-D — backup / export / import plain states.

Probed at base 43819186e (TestClient, scratch DB):
- Backup to a destination that is a file returned
  "FileExistsError: [Errno 17] File exists: ..." and the root
  refusal was prefixed "ValueError: " — raw exception text in the
  status line, the recent-backups list and the notification.
- A failed "Back up now" request left the button disabled
  forever (no retry without leaving Settings); a failed list
  load was a dead end ("Could not load backups.", reason
  swallowed, no retry); verify could be double-clicked; the
  list showed raw "succeeded", an ISO timestamp, and
  "1 KB · not verified" for a failed backup that saved nothing;
  "Keep newest" errors used the word "retention".
- Export success said nothing and left any old error standing.
- Import asked "replace your settings?" before reading the
  file; a wrong file then failed with a raw JSON parser message
  or "succeeded" as "Restored: nothing" (empty/unknown-only
  settings return 200 applied=[]).

No desktop startup code is touched, so no frozen build is owed
for this lane; the Windows exe remains owner-laptop proof only.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import pytest  # noqa: E402
from backend.backup_jobs import plain_backup_error, verify_backup_folder  # noqa: E402
from backend.config import settings  # noqa: E402
from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.main import create_app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

SECTIONS = (_ROOT / "mainfiles/frontend/js/features/settings/sections.js"
            ).read_text(encoding="utf-8")
PERSONAL = (_ROOT / "mainfiles/frontend/js/features/settings/"
            "personalization_section.js").read_text(encoding="utf-8")


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p51b105d.db")
    reset_engine_for_testing()

    async def _create_all():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _headers(client):
    r = client.post("/api/auth/register", json={
        "username": "b105d", "password": "ProbePass123!"})
    assert r.status_code == 201, r.text
    body = r.json()
    return {"Authorization": f"Bearer {body['access_token']}",
            "X-CSRF-Token": body["csrf_token"]}


# --- backend: plain backup failure text ---------------------------

def test_plain_backup_error_mapping():
    assert "is a file, not a folder" in plain_backup_error(
        FileExistsError(17, "File exists", "/x"))
    assert "is a file, not a folder" in plain_backup_error(
        NotADirectoryError(20, "Not a directory", "/x/y"))
    assert "permission refused" in plain_backup_error(
        PermissionError(13, "Permission denied", "/x"))
    assert "not enough free space" in plain_backup_error(
        OSError(28, "No space left on device", "/x"))
    # create_backup's own plain refusals pass through unprefixed.
    # (Wording plain-ified further in P51B120-D.)
    assert plain_backup_error(ValueError(
        "Choose a folder for the backup, not the whole drive. "
        "Nothing was backed up.")
    ) == ("Choose a folder for the backup, not the whole drive. "
          "Nothing was backed up.")
    for exc in (FileExistsError(17, "File exists", "/x"),
                OSError(5, "Input/output error", "/x")):
        text = plain_backup_error(exc)
        assert "Errno" not in text and "Error:" not in text
        assert "nothing was backed up" in text


def test_backup_destination_file_and_root_plain_via_api(client, tmp_path):
    # P51B120-D: validate-first — a mistyped destination is now
    # refused plainly before any backup starts, so it creates
    # no failed row in Recent backups and no notification.
    h = _headers(client)
    a_file = tmp_path / "afile"
    a_file.write_text("x", encoding="utf-8")
    r = client.post("/api/backups/run", headers=h, json={
        "destination": str(a_file), "retention": 7, "verify": True})
    assert r.status_code == 422, r.text
    assert "is a file, not a folder" in r.json()["detail"]
    assert "Errno" not in r.json()["detail"]
    r = client.post("/api/backups/run", headers=h, json={
        "destination": "/", "retention": 7, "verify": True})
    assert r.status_code == 422, r.text
    assert r.json()["detail"] == (
        "Choose a folder for the backup, not the whole drive. "
        "Nothing was backed up.")
    rows = client.get("/api/backups", headers=h).json()["backups"]
    assert rows == []


def test_backup_ok_and_verify_plain(client, tmp_path):
    h = _headers(client)
    dest = tmp_path / "bk"
    r = client.post("/api/backups/run", headers=h, json={
        "destination": str(dest), "retention": 7, "verify": True})
    body = r.json()
    assert body["ok"] is True and body["verified"] is True, body
    r = client.post(f"/api/backups/{body['id']}/verify",
                    headers=h, json={})
    assert r.json()["ok"] is True
    r = client.post("/api/backups/nope/verify", headers=h, json={})
    assert r.status_code == 404


def test_verify_corrupt_manifest_plain(tmp_path):
    folder = tmp_path / "sangam-backup-x"
    folder.mkdir()
    (folder / "manifest.json").write_text("{not json", encoding="utf-8")
    ok, detail = verify_backup_folder(folder)
    assert ok is False
    assert "damaged or incomplete" in detail
    assert "Expecting" not in detail  # no raw JSON parser text


def test_import_empty_or_unknown_applies_nothing(client):
    """P51B120-D: validate-first — nothing restorable is a
    plain refusal, not a success that restored nothing."""
    h = _headers(client)
    for payload in ({"settings": {}}, {"settings": {"zzzUnknown": 1}}):
        r = client.post("/api/user/data-import", headers=h, json=payload)
        assert r.status_code == 422, r.text
        assert "no settings Sangam can restore" in r.json()["detail"]
        assert "Nothing was changed." in r.json()["detail"]


# --- frontend: plain states (static pins, no browser here) --------

def test_backups_load_failure_offers_retry_with_reason():
    assert "data-backups-retry" in SECTIONS
    assert "Your backups are not changed." in SECTIONS
    assert "loadError = error.message" in SECTIONS


def test_backup_run_failure_reenables_retry_and_plain_retention():
    assert "runButton.disabled = false" in SECTIONS
    assert "You can try again." in SECTIONS
    assert "“Keep newest” must be a whole number from 1 to 100" in SECTIONS


def test_backup_list_plain_labels():
    assert "'Backup complete'" in SECTIONS
    assert "'Backing up…'" in SECTIONS
    assert "restore not checked" in SECTIONS
    assert "toLocaleString()" in SECTIONS
    assert "escapeHtml(b.status)" not in SECTIONS
    assert "No backups yet. Use “Back up now”" in SECTIONS


def test_verify_button_guarded_while_verifying():
    assert "if (button.disabled) return;" in SECTIONS
    # P51B120-D: success re-renders the list (fresh button);
    # failure re-enables this one.
    assert "button.disabled = false;" in SECTIONS
    assert "Verification failed: ${d.detail}`" not in SECTIONS


def test_export_plain_success_and_failure():
    assert "Preparing your download…" in PERSONAL
    assert "Downloaded sangam-my-data.json" in PERSONAL
    assert "Nothing was downloaded." in PERSONAL


def test_import_validates_file_before_confirm():
    assert "That file is not a Sangam my-data file." in PERSONAL
    assert "That file has no settings to restore" in PERSONAL  # RY-D: names chats/importer too
    assert "Nothing was restored — none of the settings" in PERSONAL
    assert "Restored: ${body.applied" not in PERSONAL
    # The file is checked before the replace-confirmation dialog.
    assert PERSONAL.index("notMyData") < PERSONAL.index(
        "showConfirmDialog({\n      title: 'Import this file?'")
    assert "32 * 1024 * 1024" in PERSONAL
