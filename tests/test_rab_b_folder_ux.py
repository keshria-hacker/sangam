"""RAB-B: beginner folder UX, second judge pass.

Measured in real Chromium (desktop 1280 + phone 390) before
the fix: a typed folder path was lost on reload/return, focus
fell to the page body after Add and after Remove, a file:///
address and curly “smart” quotes were refused as a "short
name", Check never said "already added" and re-adding with
the default read-only silently downgraded read + write, and
read + write stayed selected for the next folder.

Invariants pinned here:
- Cleaning accepts smart quotes and file:/// addresses (UI and
  server) and never bypasses refusals (root/home/system).
- The typed path is kept per account on this device (path
  only; the mode is born read only), focus lands back in the
  box / on the row, busy buttons keep focus, an already-added
  folder is named by Check and narrowing asks first.
- Removed-earlier is most-recent first, duplicate suggestion
  labels name their path, and a missing grant's plain server
  sentence is shown instead of "not available in this copy".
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
  '\\u201cD:\\\\projects\\\\college app\\u201d',
  '\\u2018/home/you/college app\\u2019',
  'file:///D:/projects/college%20app',
  'file:///home/you/college%20app/',
  'file://server/shared/college',
  '%USERPROFILE%Documents\\\\college',
  '%OneDrive%\\\\Documents\\\\college',
  '%OneDrive%',
];
console.log(JSON.stringify({
  paths: inputs.map((p) => g.validateFolderPathInput(p)),
  same: [
    g.sameFolderPath('D:\\\\Projects\\\\App', 'd:/projects/app/'),
    g.sameFolderPath('/home/you/App', '/home/you/app'),
    g.sameFolderPath('/a', ''),
  ],
  suggestions: g.normalizeSuggestions({ suggestions: [
    { label: 'projects', path: '/home/you/projects' },
    { label: 'projects', path: 'D:\\\\projects' },
    { label: 'Documents', path: '/home/you/Documents' },
  ]}),
  grants: g.normalizeGrants({ grants: [
    { id: '1', path: '/a', permission: 'read',
      updated_at: '2026-12-27T10:00:00' },
  ]}),
  errors: [
    g.plainFolderError({ status: 404, message:
      'That shared folder could not be found. It may have been removed.' }),
    g.plainFolderError({ status: 404, message: '' }),
    g.plainFolderError({ status: 404, message: 'raw_code' }),
  ],
}));
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script,
         GRANTS_JS.as_uri()],
        capture_output=True, text=True, timeout=60, cwd=_ROOT)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def test_ui_cleans_smart_quotes_and_file_urls():
    out = _node()
    paths = out["paths"]
    assert paths[0] == {"ok": True,
                        "path": "D:\\projects\\college app"}
    assert paths[1] == {"ok": True, "path": "/home/you/college app"}
    assert paths[2] == {"ok": True,
                        "path": "D:/projects/college app"}
    assert paths[3] == {"ok": True, "path": "/home/you/college app"}
    assert paths[4] == {"ok": True,
                        "path": "\\\\server\\shared\\college"}
    assert not paths[5]["ok"]
    assert "missing a backslash" in paths[5]["message"]
    assert paths[6]["ok"]
    assert not paths[7]["ok"] and "whole" in paths[7]["message"]
    assert out["same"] == [True, False, False]
    labels = [s["label"] for s in out["suggestions"]]
    assert labels[0] == "projects — /home/you/projects"
    assert labels[1] == "projects — D:\\projects"
    assert labels[2] == "Documents"
    assert out["grants"][0]["updatedAt"] == "2026-12-27T10:00:00"
    assert "could not be found" in out["errors"][0]
    assert "not available in this copy" in out["errors"][1]
    assert "raw_code" not in out["errors"][2]


def test_ui_draft_focus_and_already_added_words():
    text = GRANTS_JS.read_text(encoding="utf-8")
    for needle in (
        # Path draft kept, mode never restored as write.
        "wireFormDraft(form, 'folder-grant'",
        "only: '[data-folder-path]'",
        "Your typed folder path was kept",
        # Busy keeps focus; success refocuses the box and the
        # next folder starts read only.
        "aria-disabled",
        "pathInput.focus({ preventScroll: true })",
        "The next folder starts safest",
        # Already-added is named; narrowing asks first; a
        # same-mode re-add changes nothing.
        "Already added:",
        "Make this folder read only?",
        "Not changed. The folder stays read + write.",
        "You removed this folder earlier",
        # Recent-first removed list + Code-page one-tap jump.
        "Most recently removed first",
        "Open folder settings",
        "showToolSection('settings', 'folder-grants')",
    ):
        assert needle in text, needle
    # The old focus-dropping disable must not return.
    assert "checkBtn.disabled" not in text
    assert "addBtn.disabled" not in text


def test_backend_cleaning_and_refusals_stand(tmp_path, monkeypatch):
    from backend import config
    from backend.folder_grants import (
        FolderGrantError, clean_folder_path_input,
        validate_grant_path)

    monkeypatch.setattr(config, "PROJECT_ROOT",
                        tmp_path / "SangamInstall")
    shared = tmp_path / "my project"
    shared.mkdir()
    assert clean_folder_path_input(
        f"“{shared}”") == str(shared)
    assert validate_grant_path(
        f"“{shared}”") == shared.resolve()
    file_url = "file://" + str(shared).replace(" ", "%20")
    assert validate_grant_path(file_url) == shared.resolve()
    assert clean_folder_path_input(
        "file:///D:/projects/my%20app") == "D:/projects/my app"
    assert clean_folder_path_input(
        "file://server/shared/app") == "\\\\server\\shared\\app"

    # Cleaning never bypasses refusals.
    for bad in ("“/”", f"file://{Path.home()}", "file:///etc"):
        try:
            validate_grant_path(bad)
        except FolderGrantError:
            pass
        else:
            raise AssertionError(f"accepted {bad!r}")

    try:
        validate_grant_path("%USERPROFILE%Documents\\college")
    except FolderGrantError as exc:
        assert "missing a backslash" in str(exc)
    else:
        raise AssertionError("accepted missing-backslash env path")

    # %OneDrive% expands only when this computer sets it.
    monkeypatch.setenv("OneDrive", str(tmp_path))
    assert validate_grant_path(
        "%OneDrive%\\my project") == shared.resolve()
