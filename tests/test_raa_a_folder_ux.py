"""RAA-A: chosen-folder flow, beginner-simple.

Invariants pinned here:
- The exact Windows "Copy as path" paste (quoted, maybe with a
  trailing slash) is accepted by the UI check and the server;
  cleaning never bypasses the grant refusals (root/home/system/
  data/install/workspace stay refused).
- Plain errors name the fix: missing backslash after the drive
  letter, short relative name, incomplete network path, Windows
  path on a non-Windows Sangam, file instead of folder (names
  the containing folder), missing folder (spelling/copy again).
- Common-folder suggestions are only folders that exist and
  pass validation, served owner-session only (paired/PAT floor
  unchanged); tapping one only fills the box.
- Removed folders stay visible as "Removed earlier" with an
  Add-again fill (read-only default, re-checked), mode can be
  changed in place, and re-adding an existing folder says
  "Already added — updated".
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))
GRANTS_JS = (_ROOT / "mainfiles/frontend/js/features/settings"
             / "folder_grants.js")


def _node():
    script = """
globalThis.document = { addEventListener() {}, cookie: '',
  activeElement: null, querySelector: () => null };
globalThis.window = globalThis;
globalThis.localStorage = { getItem: () => null, setItem() {} };
globalThis.location = { hostname: '127.0.0.1', port: '8001',
  href: 'http://127.0.0.1:8001/' };
const g = await import(process.argv[1]);
const inputs = [
  '"D:\\\\projects\\\\college app"',
  "'D:\\\\projects\\\\college app\\\\'",
  'D:/projects/college app/',
  'D:projects',
  'Documents\\\\college',
  '\\\\\\\\server',
  '%USERPROFILE%\\\\Documents\\\\college',
  '$HOME/college',
  'D:\\\\projects\\\\bad<name>',
  '"C:\\\\Users\\\\you\\\\Documents"',
];
console.log(JSON.stringify({
  paths: inputs.map((p) => g.validateFolderPathInput(p)),
  cleaned: g.cleanFolderPathInput('  "D:\\\\projects\\\\x\\\\"  '),
  suggestions: g.normalizeSuggestions({ suggestions: [
    { label: 'Documents', path: '/home/you/Documents' },
    { label: 'bad' }, null,
  ]}),
  grants: g.normalizeGrants({ grants: [
    { id: '1', path: '/a', permission: 'read', revoked: false },
    { id: '2', path: '/b', permission: 'write', revoked: true },
  ]}),
}));
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script,
         GRANTS_JS.as_uri()],
        capture_output=True, text=True, timeout=60, cwd=_ROOT)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def test_ui_accepts_copy_as_path_and_names_fixes():
    out = _node()
    paths = out["paths"]
    assert paths[0] == {"ok": True,
                        "path": "D:\\projects\\college app"}
    assert paths[1]["ok"] and paths[1]["path"].endswith("college app")
    assert paths[2] == {"ok": True,
                        "path": "D:/projects/college app"}
    assert not paths[3]["ok"]
    assert "missing a backslash after D:" in paths[3]["message"]
    assert "D:\\projects\\my-project" in paths[3]["message"]
    assert not paths[4]["ok"] and "Copy as path" in paths[4]["message"]
    assert not paths[5]["ok"] and "incomplete" in paths[5]["message"]
    assert paths[6]["ok"] and paths[7]["ok"]
    assert not paths[8]["ok"] and "cannot have" in paths[8]["message"]
    assert paths[9]["ok"]
    assert out["cleaned"] == "D:\\projects\\x"
    assert out["suggestions"] == [
        {"label": "Documents", "path": "/home/you/Documents"}]
    assert [g["revoked"] for g in out["grants"]] == [False, True]


def test_ui_guidance_and_removed_earlier_words():
    text = GRANTS_JS.read_text(encoding="utf-8")
    for needle in (
        "How to add a folder", "Copy as path",
        "D:\\\\projects\\\\college-app",
        "no\n          Browse button", "Common folders found",
        "nothing is shared yet", "Removed earlier", "Add again",
        "Allow writing", "Make read only",
        "Already added — updated", "Your files were not deleted",
        "include_revoked=true", "changeFolderGrantMode",
        "Add this folder with writing allowed?",
    ):
        assert needle in text, needle


def test_backend_cleaning_and_plain_errors(tmp_path, monkeypatch):
    from backend import config
    from backend.folder_grants import (
        FolderGrantError, clean_folder_path_input,
        validate_grant_path)

    monkeypatch.setattr(config, "PROJECT_ROOT",
                        tmp_path / "SangamInstall")
    shared = tmp_path / "my project"
    shared.mkdir()
    (shared / "notes.txt").write_text("x", encoding="utf-8")
    assert clean_folder_path_input(f'  "{shared}/" ') == str(shared)
    assert validate_grant_path(f'"{shared}"') == shared.resolve()
    assert validate_grant_path(f"'{shared}/'") == shared.resolve()
    assert validate_grant_path(str(shared) + "/") == shared.resolve()

    cases = [
        ("D:projects", "missing a backslash"),
        ("Documents\\college", "Copy as path"),
        (str(tmp_path / "typo-folder"), "Check the spelling"),
        (str(shared / "notes.txt"), "Remove the file name"),
    ]
    if os.name != "nt":
        cases.append(("D:\\projects\\college", "drive letter"))
        cases.append(("\\\\server\\shared\\x", "drive letter"))
    for bad, words in cases:
        try:
            validate_grant_path(bad)
        except FolderGrantError as exc:
            assert words in str(exc), (bad, exc)
        else:
            raise AssertionError(f"accepted {bad!r}")

    # Cleaning never bypasses refusals: quoted root/home/system.
    for bad in ('"/"', f'"{Path.home()}"', '"/etc"'):
        try:
            validate_grant_path(bad)
        except FolderGrantError:
            pass
        else:
            raise AssertionError(f"accepted {bad!r}")


def test_suggestions_only_real_valid_folders(tmp_path, monkeypatch):
    from backend import config
    from backend.folder_grants import common_folder_suggestions

    monkeypatch.setattr(config, "PROJECT_ROOT",
                        tmp_path / "SangamInstall")
    home = tmp_path / "home"
    (home / "Documents").mkdir(parents=True)
    (home / "projects").mkdir()
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    suggestions = common_folder_suggestions()
    paths = [s["path"] for s in suggestions]
    assert str((home / "Documents").resolve()) in paths
    assert str((home / "projects").resolve()) in paths
    assert str(home.resolve()) not in paths
    assert all(Path(p).is_dir() for p in paths)


def test_api_quoted_add_suggestions_and_created(tmp_path, monkeypatch):
    sys.path.insert(0, str(_ROOT / "tests"))
    from test_rz_a_folder_grants import _api_client, _auth

    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "raa_owner")
    shared = tmp_path / "shared"
    shared.mkdir()

    resp = client.post("/api/folder-grants", headers=headers, json={
        "path": f'"{shared}/"', "permission": "read"})
    assert resp.status_code == 201, resp.text
    assert resp.json()["created"] is True
    assert resp.json()["grant"]["path"] == str(shared.resolve())

    again = client.post("/api/folder-grants", headers=headers, json={
        "path": str(shared), "permission": "write"})
    assert again.status_code == 200, again.text
    assert again.json()["created"] is False
    assert again.json()["grant"]["permission"] == "write"

    listing = client.get(
        "/api/folder-grants?include_revoked=true", headers=headers)
    assert listing.status_code == 200, listing.text
    assert "suggestions" in listing.json()
    assert all(Path(s["path"]).is_dir()
               for s in listing.json()["suggestions"])

    # Revoke, then the removed grant is listed as revoked (the
    # UI's "Removed earlier"), never as active access.
    grant_id = resp.json()["grant"]["id"]
    gone = client.delete(f"/api/folder-grants/{grant_id}",
                         headers=headers)
    assert gone.status_code == 200, gone.text
    active = client.get("/api/folder-grants", headers=headers).json()
    assert active["grants"] == []
    full = client.get(
        "/api/folder-grants?include_revoked=true",
        headers=headers).json()
    assert [g["revoked"] for g in full["grants"]] == [True]
