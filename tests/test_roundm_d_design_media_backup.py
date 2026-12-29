"""Round M lane D (design/media/calendar/life/email/backup journeys).

Defects reproduced in real Chromium (desktop + 390px) at base
6bec1659c, then fixed:

1. Backup: a short/relative destination ("relative/path") was
   accepted and resolved against the backend's working folder —
   the Sangam program folder in both launchers — so the copy
   landed where an update/reinstall could remove it. Now refused
   plainly before anything is written; blank (Sangam's own backup
   folder) and full paths still work.
2. Design: "New design" cleared the screen but not the saved
   project pointer, so a reload brought the old prototype back.
   A saved design system also lost its download row on reload
   (guide words returned, nothing said a saved copy existed),
   and an applied refinement's cleared words could resurrect.
3. Media: one placeholder for every job kind told the customer
   to describe a recording, but Transcribe needs the gallery
   code — words only earned a refusal after pressing Create.

Journeys verified working (no change): design generate with no
model (plain error, brief kept), guide check/save/CSS download;
media kinds' honest failures, storyboard film + gallery search;
calendar create/edit/all-day/search/.ics export; life
add/done/export, habits; goals add + reload; email compose/
draft/reload, send with no account refused plainly, edit-cancel
confirm; backup run + verify restore, export-my-data download;
390px no page overflow on all lane surfaces.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
from cryptography.fernet import Fernet  # noqa: E402

os.environ.setdefault("MASTER_KEY", Fernet.generate_key().decode())
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))

FE = ROOT / "mainfiles" / "frontend" / "js"


def _read(rel: str) -> str:
    return (FE / rel).read_text(encoding="utf-8")


def test_relative_backup_destinations_refused_plainly(tmp_path,
                                                       monkeypatch):
    from backend.backup_jobs import (
        default_destination,
        validate_backup_destination,
    )

    monkeypatch.setenv("CHROMA_DB_PATH", str(tmp_path / "chromadb"))
    for destination in ("backups", "./backups", "../backups",
                        "relative/path", "C:backups"):
        error = validate_backup_destination(destination)
        assert error is not None, destination
        assert "full folder path" in error, (destination, error)
        assert "program folder" in error, (destination, error)
        assert "nothing was backed up" in error.lower()
    # Blank = Sangam's own folder; full paths and ~ stay allowed,
    # and validation itself creates nothing.
    assert validate_backup_destination("") is None
    assert validate_backup_destination(None) is None
    assert validate_backup_destination(str(tmp_path / "new" / "bk")) is None
    assert validate_backup_destination("~/sangam-backups-rmd") is None
    assert not (tmp_path / "new").exists()
    # A relative SANGAM_BACKUP_DIR override resolves against the
    # data home, never the program folder.
    monkeypatch.setenv("SANGAM_BACKUP_DIR", "my-backups")
    from backend.config import DATA_HOME

    chosen = default_destination()
    assert chosen == DATA_HOME / "my-backups"


def test_design_new_and_saved_guide_survive_reload_truthfully():
    studio = _read("features/design/design-studio.js")
    # New design drops the saved-project pointer, so a reload
    # cannot resurrect the old prototype.
    assert "clearProjectId(cacheKey);" in studio
    assert "localStorage.removeItem(key)" in studio
    # The saved design-system id + exact saved words persist in
    # the account-scoped draft and restore the download row.
    assert "guideId: savedGuideId" in studio
    assert "savedDraft.guideId" in studio
    assert "guideExport.classList.remove('hidden')" in studio
    assert "Your saved design system is ready" in studio
    # Saving persists immediately; an applied refinement's
    # cleared words stay cleared after reload.
    assert studio.count("persistDraft()") >= 5
    assert "flushPersistOnHide = () => persistDraft()" in studio


def test_media_placeholder_names_what_each_kind_needs():
    media = _read("features/media/media.js")
    assert "KIND_PLACEHOLDERS" in media
    assert ("transcribe: 'Paste the code shown under the recording "
            "in the gallery") in media
    assert "kindInput.addEventListener('change', syncKindPlaceholder)" in media
