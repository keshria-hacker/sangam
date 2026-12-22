"""P51B124-A — import/export/backup/restore plain, deeper.

Probed at base 55aff7c1b (TestClient, scratch /dev/shm/s124a),
deeper than P51B105-D/P51B120-D:
- A lone surrogate in an imported display name was "applied",
  then the next my-data export streamed an empty body. A
  broken IPv6 speech-engine address 500'd; a bad port and a
  query-token address applied. Blank/duplicate pinned models,
  empty/over-long folder defaults and case-duplicate
  variables applied and silently dropped/truncated on read.
  Dangerous custom CSS "applied" as an empty stylesheet.
  Unknown skipped setting names echoed back; a newer-version
  my-data file applied through the API.
- Empty / newer-version / all-unusable notes, life, memory
  and calendar imports returned success importing nothing;
  an empty eval import bumped the suite version; a bad eval
  line's raw parser text was the refusal.
- Backup verify echoed a poisoned manifest file name;
  backing up inside an existing backup nested inside it
  while its restore check still passed; a link inside the
  search index copied its outside target into the backup;
  retention 0 would prune every marked backup; a damaged
  scheduled config crashed/coerced; any ValueError text
  passed through as the plain backup error.
- Agent/team/package/diagram/eval/security/connector/
  artifact/goal import-export refusals were jargon
  fragments or echoed the typed value; package skipped
  reasons echoed unknown kinds; restore fragments.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import pytest  # noqa: E402
from backend.backup_jobs import (  # noqa: E402
    create_backup,
    plain_backup_error,
    validate_backup_destination,
    verify_backup_folder,
)
from backend.config import settings  # noqa: E402
from backend.contracts import http_error_body  # noqa: E402
from backend.database import (  # noqa: E402
    Base,
    get_engine,
    reset_engine_for_testing,
)
from backend.main import create_app  # noqa: E402
from backend.personalization import validate_imported_setting  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

MARKER = "SECRETXYZ124"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p51b124a.db")
    monkeypatch.setenv("CHROMA_DB_PATH", str(tmp_path / "chromadb"))
    (tmp_path / "chromadb").mkdir()
    (tmp_path / "chromadb" / "x.bin").write_bytes(b"hello")
    reset_engine_for_testing()

    async def _create_all():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app(), raise_server_exceptions=False)


def _headers(client, username="b124a"):
    r = client.post("/api/auth/register", json={
        "username": username, "password": "ProbePass123!"})
    assert r.status_code == 201, r.text
    body = r.json()
    return {"Authorization": f"Bearer {body['access_token']}",
            "X-CSRF-Token": body["csrf_token"]}


def _plain_refusal(resp, *words):
    assert resp.status_code == 422, resp.text
    detail = resp.json()["detail"]
    assert detail == resp.json()["error"]["message"]
    assert MARKER not in resp.text
    assert MARKER.lower() not in resp.text
    for word in words:
        assert word in detail, detail
    return detail


# --- my-data import: validate-first, no echo, data kept -----------

def test_imported_setting_deeper_validation():
    bad = [
        ("voiceEngineBaseUrl", "http://[::1"),
        ("voiceEngineBaseUrl", "http://host:99999"),
        ("voiceEngineBaseUrl", "http://host:abc"),
        ("voiceEngineBaseUrl", f"https://host/p?token={MARKER}"),
        ("voiceEngineBaseUrl", "https://host/p#frag"),
        ("displayName", "a\ud800b"),
        ("displayName", "a\nb"),
        ("accountSystemPrompt", "a\x00b"),
        ("pinnedModels", ["", "a"]),
        ("pinnedModels", ["a", "a"]),
        ("pinnedModels", ["x\ny"]),
        ("folderDefaults", {"": {"model": "m"}}),
        ("folderDefaults", {"F" * 200: {"model": "m"}}),
        ("folderDefaults", {"Work": {"model": "m" * 500}}),
        ("folderDefaults", {"Work": {}}),
        ("folderDefaults", {"Work": {"model": "m"},
                            " Work ": {"model": "n"}}),
        ("userVariables", {"Name": "a", "name": "b"}),
        ("userVariables", {"x": float("nan")}),
    ]
    for key, value in bad:
        assert validate_imported_setting(key, value)[0] is False, (
            key, value)
    ok, clean = validate_imported_setting(
        "folderDefaults", {" Work  Home ": {"model": "m"}})
    assert ok and json.loads(clean) == {"Work Home": {"model": "m"}}
    ok, clean = validate_imported_setting(
        "labelOverrides", {"send": "  Go   now "})
    assert ok and json.loads(clean) == {"send": "Go now"}
    assert validate_imported_setting(
        "voiceEngineBaseUrl", "http://127.0.0.1:11434/")[0] is True
    assert validate_imported_setting(
        "accountSystemPrompt", "line one\nline two")[0] is True


def test_data_import_refusals_keep_prior_settings(client):
    h = _headers(client)
    good = client.post("/api/user/data-import", headers=h, json={
        "settings": {"displayName": "Keep Me",
                     "customCss": ".keep { color: red; }"}})
    assert good.status_code == 200, good.text
    for payload in (
            {"settings": {"displayName": "Changed",
                          "voiceEngineBaseUrl": "http://[::1"}},
            {"format": MARKER, "version": 1,
             "settings": {"displayName": "Changed"}},
            {"format": "sangam-my-data", "version": 999,
             "settings": {"displayName": "Changed"}},
            {"settings": {"pinnedModels": ["", "a"]}}):
        _plain_refusal(
            client.post("/api/user/data-import", headers=h,
                        json=payload), "Nothing was changed")
    # Lone surrogate over the wire: refused, export still works.
    r = client.post(
        "/api/user/data-import",
        headers={**h, "Content-Type": "application/json"},
        content=b'{"settings":{"displayName":"a\\ud800b"}}')
    _plain_refusal(r, "display name", "Nothing was changed")
    exported = client.get("/api/user/data-export", headers=h)
    assert exported.status_code == 200 and exported.text
    assert exported.json()["settings"]["displayName"] == "Keep Me"
    # Dangerous CSS is skipped, never applied over the good one;
    # unknown skipped names never echo.
    r = client.post("/api/user/data-import", headers=h, json={
        "settings": {"homeLocation": "Goa", MARKER: "x",
                     "customCss": "@import url(https://evil.example);"}})
    assert r.status_code == 200, r.text
    assert MARKER not in r.text
    assert r.json()["skipped"] == ["unknown setting", "custom CSS"]
    assert r.json()["skipped_count"] == 2
    exported = client.get("/api/user/data-export", headers=h).json()
    assert exported["settings"]["customCss"] == ".keep { color: red; }"
    assert exported["settings"]["homeLocation"] == "Goa"


# --- empty / newer / all-unusable imports --------------------------

def test_empty_and_newer_imports_refuse_plain(client):
    h = _headers(client)
    cases = [
        ("/api/quick-notes/import",
         {"format": "sangam-quick-notes", "version": 1, "notes": []},
         "empty"),
        ("/api/quick-notes/import",
         {"format": "sangam-quick-notes", "version": 999,
          "notes": [{"title": "N", "body": "b"}]}, "different version"),
        ("/api/quick-notes/import",
         {"format": "sangam-quick-notes", "version": 1,
          "notes": [{"title": "", "body": ""}, 123]}, "nothing was imported"),
        ("/api/life/import",
         {"format": "sangam-life-data", "version": 1, "entries": []},
         "empty"),
        ("/api/life/import",
         {"format": "sangam-life-data", "version": 999,
          "entries": [{"kind": "expense", "title": "L",
                       "amount": 5}]}, "different version"),
        ("/api/life/import",
         {"format": "sangam-life-data", "version": 1,
          "entries": [{"kind": MARKER, "title": "x"}]},
         "nothing was imported"),
        ("/api/memory/import", [], "empty"),
        ("/api/calendar/import",
         {"ics_text": "BEGIN:VCALENDAR\r\nVERSION:2.0\r\n"
                      "END:VCALENDAR\r\n"}, "nothing was imported"),
        ("/api/calendar/import",
         {"ics_text": "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\n"
                      f"UID:{MARKER}\r\nDTSTART:garbage\r\n"
                      "END:VEVENT\r\nEND:VCALENDAR\r\n"},
         "nothing was imported"),
    ]
    for path, payload, words in cases:
        _plain_refusal(client.post(path, headers=h, json=payload), words)
    # Duplicates-only still succeeds honestly.
    payload = {"format": "sangam-quick-notes", "version": 1,
               "notes": [{"title": "Keep124", "body": "b"}]}
    assert client.post("/api/quick-notes/import", headers=h,
                       json=payload).json()["imported"] == 1
    again = client.post("/api/quick-notes/import", headers=h,
                        json=payload)
    assert again.status_code == 201
    assert again.json() == {"imported": 0, "skipped_duplicates": 1,
                            "skipped_invalid": 0}


def test_eval_import_validate_first_and_empty(client):
    h = _headers(client)
    suite = client.post("/api/eval-suites", headers=h,
                        json={"name": "S124"}).json()["suite"]
    sid = suite["id"]
    good = ('{"prompt": "Say hi", "scorers": '
            '[{"type": "contains", "value": "hi"}]}')
    _plain_refusal(client.post(
        f"/api/eval-suites/{sid}/import-jsonl", headers=h,
        json={"jsonl": good + "\n{bad " + MARKER + "}"}),
        "Line 2", "nothing was imported")
    _plain_refusal(client.post(
        f"/api/eval-suites/{sid}/import-jsonl", headers=h,
        json={"jsonl": "  \n"}), "empty")
    got = client.get(f"/api/eval-suites/{sid}", headers=h).json()
    assert got["suite"]["case_count"] == 0
    assert got["suite"]["version"] == suite["version"]
    ok = client.post(f"/api/eval-suites/{sid}/import-jsonl",
                     headers=h, json={"jsonl": good})
    assert ok.status_code == 201 and ok.json()["added"] == 1


# --- backup: verify / destination / config -------------------------

def test_backup_verify_no_echo_and_record_damage(client, tmp_path):
    h = _headers(client)
    r = client.post("/api/backups/run", headers=h, json={
        "destination": str(tmp_path / "bk"), "retention": 7,
        "verify": True})
    assert r.json()["ok"] is True, r.text
    folder = Path(r.json()["path"])
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    poisoned = dict(manifest)
    poisoned["files"] = manifest["files"] + [
        {"path": f"missing-{MARKER}.bin", "sha256": "0" * 64}]
    (folder / "manifest.json").write_text(json.dumps(poisoned), encoding="utf-8")
    ok, detail = verify_backup_folder(folder)
    assert ok is False and MARKER not in detail
    assert "a saved file is missing" in detail
    dup = dict(manifest)
    dup["files"] = manifest["files"] + manifest["files"][:1]
    (folder / "manifest.json").write_text(json.dumps(dup), encoding="utf-8")
    ok, detail = verify_backup_folder(folder)
    assert ok is False and "record is damaged" in detail
    (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    # Destination inside the existing backup is refused first.
    error = validate_backup_destination(str(folder / "inner"))
    assert error is not None and "inside an existing backup" in error
    r = client.post("/api/backups/run", headers=h, json={
        "destination": str(folder / "inner"), "retention": 7})
    _plain_refusal(r, "inside an existing backup")
    assert not (folder / "inner").exists()


def test_backup_create_validate_first(tmp_path):
    db = tmp_path / "p.db"
    db.write_bytes(b"not a database")
    chroma = tmp_path / "chromadb"
    chroma.mkdir()
    (chroma / "real.txt").write_text("r", encoding="utf-8")
    outside = tmp_path / "outside.txt"
    outside.write_text(MARKER, encoding="utf-8")
    (chroma / "link.txt").symlink_to(outside)
    dest = tmp_path / "bk"
    with pytest.raises(ValueError, match="link or special file"):
        create_backup(destination=dest, db_path=db, chroma_dir=chroma)
    assert not dest.exists()
    (chroma / "link.txt").unlink()
    for retention in (0, -1, 101, True, "7"):
        with pytest.raises(ValueError, match="Keep between"):
            create_backup(destination=dest, retention=retention,
                          db_path=db, chroma_dir=chroma)
    assert not dest.exists()
    # Raw ValueError text never passes as the plain error.
    plain = plain_backup_error(
        ValueError(f"raw {MARKER} /home/x [Errno 9]"))
    assert MARKER not in plain and "nothing was backed up" in plain
    authored = "Choose a folder for the backup — nothing was backed up."
    assert plain_backup_error(ValueError(authored)) == authored


def test_scheduled_backup_damaged_config_records_plain(client, tmp_path):
    h = _headers(client)
    # Route still refuses before any row (P51B120-D).
    r = client.post("/api/backups/run", headers=h, json={
        "destination": str(tmp_path / "bk"), "retention": MARKER})
    _plain_refusal(r, "Keep between")
    assert client.get("/api/backups", headers=h).json()["backups"] == []


# --- agent / team / package / diagram / format plain ---------------

def test_import_export_plain_no_echo(client):
    h = _headers(client)
    cases = [
        ("/api/agents/import",
         {"bundle": {"format": MARKER, "agent": {"name": "A"}}},
         "not a Sangam agent file"),
        ("/api/agents/import", {"bundle": {"agent": {"name": ""}}},
         "has no name"),
        ("/api/teams/import/dry-run",
         {"roster": {"format": MARKER, "version": 999,
                     "agents": [{"name": MARKER, "slug": MARKER}]}},
         "not a Sangam team file"),
        ("/api/distribution/packages/import",
         {"package": {"format": "sangam-package", "version": MARKER,
                      "items": [{"kind": "note", "title": "t",
                                 "content": "c"}]}},
         "different version"),
        ("/api/diagrams/import",
         {"format": MARKER, "content": "x"}, "Choose one of"),
        ("/api/diagrams/import-ir",
         {"format": MARKER, "content": "x"}, "Choose one of"),
        ("/api/eval-depth/corpus/import",
         {"format": MARKER, "content": "x"}, "Choose one of these"),
        ("/api/security-review/export", {"format": MARKER},
         "Choose one of these"),
        ("/api/artifacts/import-external", {"url": MARKER},
         "Nothing was imported"),
        (f"/api/connectors/{MARKER}/import", {"item_id": MARKER},
         "could not be found"),
        ("/api/teams/pipeline/goals/import",
         {"artifact": {"x": MARKER}}, "has no goal"),
    ]
    for path, payload, words in cases:
        resp = client.post(path, headers=h, json=payload)
        assert resp.status_code in (404, 422), (path, resp.text)
        assert MARKER not in resp.text, (path, resp.text)
        assert MARKER.lower() not in resp.text, (path, resp.text)
        assert words in resp.json()["detail"], (path, resp.text)
    # Dry-run report: unknown tool/skill/policy never echo.
    r = client.post("/api/agents/import/dry-run", headers=h, json={
        "bundle": {"agent": {"name": "A124", "tool_names": [MARKER],
                             "skill_names": [MARKER],
                             "approval_policy": MARKER}}})
    assert r.status_code == 200 and MARKER not in r.text
    assert MARKER.lower() not in r.text
    assert r.json()["dropped_tools"] == []
    # Package skipped reasons/kinds never echo; good item kept.
    r = client.post("/api/distribution/packages/import", headers=h,
                    json={"package": {
                        "format": "sangam-package", "version": 1,
                        "items": [
                            {"kind": "note", "title": "Pkg124",
                             "content": "c"},
                            {"kind": MARKER}, {"kind": "agent"}]}})
    assert r.status_code == 201, r.text
    assert MARKER not in r.text
    assert [s["kind"] for s in r.json()["skipped"]] == [
        "unknown", "agent"]
    assert len(r.json()["created"]) == 1


def test_central_import_shapes_plain():
    for raw in (
            f"Unsupported import format: {MARKER} (expected a, b)",
            "format must be one of ('a', 'b').",
            "format must be sarif, github or owasp",
            f"Connector {MARKER} not found",
            f"Item {MARKER} not found in {MARKER}",
            "Only http:// and https:// URLs can be ingested",
            "goal artifact needs a non-empty goal",
            "Version snapshot is unreadable"):
        body = http_error_body(422, raw)
        assert MARKER not in body["detail"], raw
        assert body["detail"] == body["error"]["message"]
        assert body["detail"].endswith(".")
    # Authored guidance still rides exactly.
    authored = "Choose a Sangam conversation JSON export."
    assert http_error_body(422, authored)["detail"] == authored


def test_duplicate_pinned_models_reject_entire_settings_import(client):
    headers = _headers(client)
    original = {"displayName": "Before", "pinnedModels": ["one", "two"]}
    saved = client.post("/api/user/data-import", headers=headers,
                        json={"settings": original})
    assert saved.status_code == 200, saved.text
    rejected = client.post("/api/user/data-import", headers=headers, json={
        "settings": {"displayName": "After", "pinnedModels": [MARKER, MARKER]}})
    _plain_refusal(rejected, "Nothing was changed")
    exported = client.get("/api/user/data-export", headers=headers)
    assert exported.status_code == 200
    settings = exported.json()["settings"]
    assert settings["displayName"] == original["displayName"]
    assert json.loads(settings["pinnedModels"]) == original["pinnedModels"]
