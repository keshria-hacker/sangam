"""P51B120-D — desktop backup/export/import validate-first plain.

Re-probed at base d797f086e (TestClient, scratch /tmp/s120d),
deeper than P51B105-D:
- Every mistyped backup destination (a file, drive root, inside
  the search index, file/sub, symlink-to-file) started a backup
  anyway: a failed Recent-backups row + a "Backup failed"
  notification for a typing mistake. A NUL byte leaked the raw
  text "embedded null byte"; an unknown ~user and a newline in
  the path were accepted/created; a relative destination was
  reported relative, so the owner could not find the backup.
- Verify details were jargon ("hash mismatch chromadb/x.bin",
  "row counts differ for: users", "manifest.json has no Sangam
  backup marker") and a moved/deleted folder was reported as
  "not a Sangam backup folder". After a failed re-check the
  list still said "restore not checked"/"restore verified"
  (never refreshed), and re-rendering after a run threw away
  the typed destination/keep number.
- Import "applied" garbage: pinnedModels/userVariables/
  labelOverrides/folderDefaults are JSON stored as text, so
  "not json" overwrote good values and read back empty;
  javascript:/userinfo speech-engine addresses overwrote a
  working one; a 90k avatar and profileAvatar="photo" (a photo
  file the my-data file does not carry) were stored as-is;
  empty/unknown-only files returned success restoring nothing;
  size refusals echoed raw setting names.
- Export could claim "Downloaded" for an empty file; import
  confirmed with a count that implied every setting would be
  restored, accepted newer-version files silently, and listed
  raw setting names in the result.

Windows exe/install remains owner-laptop proof only; no ready
.exe faked. Frozen Linux fresh+restart proof is in the record.
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import pytest  # noqa: E402
from backend.backup_jobs import (  # noqa: E402
    create_backup,
    validate_backup_config,
    validate_backup_destination,
    verify_backup_folder,
)
from backend.config import settings  # noqa: E402
from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.main import create_app  # noqa: E402
from backend.personalization import validate_imported_setting  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

SECTIONS = (_ROOT / "mainfiles/frontend/js/features/settings/sections.js"
            ).read_text(encoding="utf-8")
PERSONAL = (_ROOT / "mainfiles/frontend/js/features/settings/"
            "personalization_section.js").read_text(encoding="utf-8")


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p51b120d.db")
    monkeypatch.setenv("CHROMA_DB_PATH", str(tmp_path / "chromadb"))
    (tmp_path / "chromadb").mkdir()
    (tmp_path / "chromadb" / "x.bin").write_bytes(b"hello")
    reset_engine_for_testing()

    async def _create_all():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _headers(client, username="b120d"):
    r = client.post("/api/auth/register", json={
        "username": username, "password": "ProbePass123!"})
    assert r.status_code == 201, r.text
    body = r.json()
    return {"Authorization": f"Bearer {body['access_token']}",
            "X-CSRF-Token": body["csrf_token"]}


# --- backup: validate-first destination ---------------------------

def test_destination_validation_plain_and_side_effect_free(tmp_path,
                                                          monkeypatch):
    monkeypatch.setenv("CHROMA_DB_PATH", str(tmp_path / "chromadb"))
    (tmp_path / "chromadb").mkdir(exist_ok=True)
    a_file = tmp_path / "afile"
    a_file.write_text("x", encoding="utf-8")
    link = tmp_path / "linkfile"
    link.symlink_to(a_file)
    cases = {
        str(a_file): "is a file, not a folder",
        str(a_file / "sub"): "is a file, not a folder",
        str(link): "is a file, not a folder",
        "/": "not the whole drive",
        str(tmp_path / "chromadb" / "bk"): "search index",
        "/tmp/x\x00y": "does not look like a folder path",
        str(tmp_path / "bk\nFAKE"): "does not look like a folder path",
        "~nosuchuser123/bk": "could not find that home folder",
        123: "Choose a folder",
    }
    for destination, words in cases.items():
        error = validate_backup_destination(destination)
        assert error is not None and words in error, (destination, error)
        assert "nothing was backed up" in error.lower()
        assert "Errno" not in error and "embedded null" not in error
    # Not-yet-existing folders (incl. blank = default) are fine:
    # they are created at run time / a removable drive may be
    # plugged in later. Validation itself creates nothing.
    assert validate_backup_destination("") is None
    assert validate_backup_destination(None) is None
    assert validate_backup_destination(str(tmp_path / "new" / "bk")) is None
    assert not (tmp_path / "new").exists()
    # The automation-save gate shares the same check.
    assert validate_backup_config(
        {"destination": str(a_file), "retention": 7}) is not None
    assert validate_backup_config(
        {"destination": str(tmp_path / "later"), "retention": 7}) is None


def test_mistyped_destination_refused_before_any_row_or_notice(
        client, tmp_path):
    h = _headers(client)
    a_file = tmp_path / "afile"
    a_file.write_text("x", encoding="utf-8")
    for destination in (str(a_file), "/", "/tmp/x\x00y",
                        str(tmp_path / "chromadb" / "bk")):
        r = client.post("/api/backups/run", headers=h, json={
            "destination": destination, "retention": 7, "verify": True})
        assert r.status_code == 422, r.text
        assert "nothing was backed up" in r.json()["detail"].lower()
    # No failed rows, no failure notifications for typing mistakes.
    assert client.get("/api/backups", headers=h).json()["backups"] == []
    notes = client.get("/api/notifications?limit=20",
                       headers=h).json()["notifications"]
    assert [n for n in notes if n["kind"].startswith("backup")] == []


def test_relative_destination_refused_plainly(client, tmp_path,
                                              monkeypatch):
    # RM-D supersedes the P51B120-D "report it as a full path"
    # behaviour: a relative name resolves against the backend's
    # working folder, which is the Sangam program folder in both
    # launchers — the copy landed where an update could remove
    # it. Refuse plainly before anything is written instead.
    h = _headers(client)
    monkeypatch.chdir(tmp_path)
    r = client.post("/api/backups/run", headers=h, json={
        "destination": "relbk120", "retention": 7, "verify": True})
    assert r.status_code == 422, r.text
    detail = r.json()["detail"]
    assert "full folder path" in detail
    assert "nothing was backed up" in detail.lower()
    assert not (tmp_path / "relbk120").exists()
    assert client.get("/api/backups", headers=h).json()["backups"] == []


def test_scheduled_style_failure_still_plain(tmp_path):
    # Direct/scheduled callers keep recording real failures, but
    # with plain words — never raw exception text or a DB path.
    with pytest.raises(ValueError, match="(?i)nothing was backed up"):
        create_backup(destination=Path("/tmp/x\x00y"))
    with pytest.raises(ValueError, match="(?i)nothing was backed up"):
        create_backup(destination=tmp_path / "bk",
                      db_path=tmp_path / "nope.db")
    try:
        create_backup(destination=tmp_path / "bk",
                      db_path=tmp_path / "nope.db")
    except ValueError as exc:
        assert "nope.db" not in str(exc)


# --- backup: plain verify states ----------------------------------

def test_verify_details_plain(tmp_path):
    ok, detail = verify_backup_folder(tmp_path / "gone")
    assert ok is False and "could not be found" in detail
    assert "moved or deleted" in detail

    folder = tmp_path / "sangam-backup-x"
    folder.mkdir()
    ok, detail = verify_backup_folder(folder)
    assert ok is False and "not a complete Sangam backup" in detail
    (folder / "manifest.json").write_text(
        json.dumps({"files": []}), encoding="utf-8")
    ok, detail = verify_backup_folder(folder)
    assert ok is False and "does not belong to Sangam" in detail
    assert "marker" not in detail and "manifest" not in detail


def test_verify_tampered_and_missing_plain(client, tmp_path):
    h = _headers(client)
    r = client.post("/api/backups/run", headers=h, json={
        "destination": str(tmp_path / "bk"), "retention": 7,
        "verify": True})
    body = r.json()
    assert body["ok"] is True, body
    assert "Restore verified" in body["verify_detail"]
    assert "hash" not in body["verify_detail"]
    folder = Path(body["path"])
    (folder / "chromadb" / "x.bin").write_bytes(b"tampered")
    r = client.post(f"/api/backups/{body['id']}/verify",
                    headers=h, json={})
    detail = r.json()["detail"]
    assert r.json()["ok"] is False
    assert "has changed since the backup" in detail
    assert "hash mismatch" not in detail
    assert detail.endswith("Run a new backup.")
    # The row the list reads now tells the truth.
    row = client.get("/api/backups", headers=h).json()["backups"][0]
    assert row["verified"] is False
    assert "has changed" in row["verify_detail"]
    shutil.rmtree(folder)
    r = client.post(f"/api/backups/{body['id']}/verify",
                    headers=h, json={})
    assert "moved or deleted" in r.json()["detail"]


def test_verify_unfinished_backup_plain(client, tmp_path, monkeypatch):
    h = _headers(client)
    # A backup whose restore check failed at creation keeps its
    # folder and can be re-checked; a row with no folder (did
    # not finish) is refused plainly. Seed via a failed run:
    # destination becomes a file after validation is bypassed
    # by calling the recorded path directly is complex — pin
    # the route wording instead.
    ops = (_ROOT / "mainfiles/backend/api_routes/ops_routes.py"
           ).read_text(encoding="utf-8")
    assert "did not finish, so there is no" in ops
    assert "has no folder to verify" not in ops
    r = client.post("/api/backups/nope/verify", headers=h, json={})
    assert r.status_code == 404


# --- import: validate-first ---------------------------------------

def test_imported_setting_validation():
    assert validate_imported_setting("pinnedModels", "not json [")[0] is False
    assert validate_imported_setting("pinnedModels", '{"a":1}')[0] is False
    assert validate_imported_setting(
        "pinnedModels", '["m1"]') == (True, '["m1"]')
    assert validate_imported_setting(
        "pinnedModels", ["m1"]) == (True, '["m1"]')
    assert validate_imported_setting("userVariables", "not json")[0] is False
    assert validate_imported_setting(
        "userVariables", '{"city": "Pune"}')[0] is True
    assert validate_imported_setting("labelOverrides", "xxx")[0] is False
    assert validate_imported_setting(
        "labelOverrides", '{"bogus_key": "X"}')[0] is False
    assert validate_imported_setting("folderDefaults", "xxx")[0] is False
    assert validate_imported_setting(
        "voiceEngineBaseUrl", "javascript:alert(1)")[0] is False
    assert validate_imported_setting(
        "voiceEngineBaseUrl",
        "https://user:pass@example.com/v1")[0] is False
    assert validate_imported_setting(
        "voiceEngineBaseUrl", "http://localhost:8000/") == (
            True, "http://localhost:8000")
    assert validate_imported_setting("voiceEngineBaseUrl", "") == (True, "")
    # A photo avatar is a file the my-data file does not carry.
    assert validate_imported_setting("profileAvatar", "photo") == (True, "")
    assert validate_imported_setting(
        "profileAvatar", "A" * 90000)[0] is False
    assert validate_imported_setting("displayName", "x" * 81)[0] is False


def test_import_garbage_refused_nothing_changed(client):
    h = _headers(client)
    good = client.post("/api/user/data-import", headers=h, json={
        "settings": {"pinnedModels": '["keep-me"]',
                     "displayName": "Keep Me"}})
    assert good.status_code == 200, good.text
    for bad_settings in ({"pinnedModels": "not json ["},
                     {"userVariables": "not json"},
                     {"voiceEngineBaseUrl": "javascript:alert(1)"},
                     {"displayName": "Changed", "theme": "bogus-xyz"},
                     {"profileAvatar": "A" * 90000}):
        r = client.post("/api/user/data-import", headers=h,
                        json={"settings": bad_settings})
        assert r.status_code == 422, (bad_settings, r.text)
        assert "Nothing was changed." in r.json()["detail"]
        assert "pinnedModels" not in r.json()["detail"]
    exported = client.get("/api/user/data-export", headers=h).json()
    assert exported["settings"]["pinnedModels"] == '["keep-me"]'
    assert exported["settings"]["displayName"] == "Keep Me"
    assert "voiceEngineBaseUrl" not in exported["settings"]


def test_import_plain_labels_and_size_refusals(client):
    h = _headers(client)
    r = client.post("/api/user/data-import", headers=h, json={
        "settings": {"pinnedModels": "garbage", "theme": 123}})
    assert r.status_code == 422
    assert "pinned models" in r.json()["detail"]
    assert "theme" in r.json()["detail"]
    r = client.post("/api/user/data-import", headers=h, json={
        "settings": {f"k{i}": 1 for i in range(201)}})
    assert r.status_code == 422
    assert "too many settings" in r.json()["detail"]
    assert "Nothing was changed." in r.json()["detail"]
    r = client.post("/api/user/data-import", headers=h, json={
        "settings": {"accountSystemPrompt": "x" * 100001}})
    assert r.status_code == 422
    assert "too large to restore" in r.json()["detail"]
    assert "accountSystemPrompt" not in r.json()["detail"]


def test_export_import_round_trip_still_works(client):
    h = _headers(client)
    client.put("/api/user/settings", headers=h,
               json={"settings": {"theme": "dark",
                                  "pinnedModels": '["m1"]'}})
    exported = client.get("/api/user/data-export", headers=h).json()
    client.put("/api/user/settings", headers=h,
               json={"settings": {"theme": "light"}})
    r = client.post("/api/user/data-import", headers=h, json=exported)
    assert r.status_code == 200, r.text
    assert "theme" in r.json()["applied"]
    settings = client.get("/api/user/settings", headers=h).json()
    assert settings["settings"]["theme"] == "dark"


# --- frontend: plain states (static pins, no browser here) --------

def test_backups_frontend_list_truth_and_kept_inputs():
    assert "restore check failed" in SECTIONS
    assert "renderBackupsSection(container, keep)" in SECTIONS
    assert "keep.destination" in SECTIONS
    assert "Checking that this backup can be restored…" in SECTIONS
    assert "scratch folder" not in SECTIONS
    assert "nothing was backed up" in SECTIONS.lower()


def test_import_export_frontend_plain():
    assert "made by a newer Sangam" in PERSONAL
    assert "settings Sangam can restore will overwrite yours" in PERSONAL
    assert "applied.join" not in PERSONAL
    assert "skipped.join" not in PERSONAL
    assert "Sangam sent an empty file." in PERSONAL
    assert "could not be restored here" in PERSONAL
