"""P51 batch 23 G (FINAL): installer audit, third pass.

Batches 20-22 built and hardened the per-user Windows
installer. Batch 23 probed what was still unhandled and fixed
four small, safe gaps:

- the uninstaller did not know about the set-aside data copy
  (``.sangam-preserved``) an interrupted install can leave:
  "delete your data too" left that full copy - ``.env`` and
  its MASTER_KEY included - behind while reporting success,
  and keep-data never named it;
- the uninstaller tree-deleted a real folder sitting where a
  shortcut belongs, contents and all (the installer already
  refused/warned for the same shape);
- both logs wrote through a link or folder sitting at the
  log path, overwriting whatever the link pointed at, and
  the install log accepted an unrooted ``%TEMP%``;
- a folder/empty/link ``uninstall-sangam.ps1`` beside the
  installer passed preflight, was copied and registered as
  the uninstaller, and a built-app folder overlapping the
  set-aside folder was not refused.

Like batches 20-22 these are Linux contract tests. They never
claim the scripts ran on Windows; that proof is the owner's
laptop run. Windows-unproven.
"""

from __future__ import annotations

from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_INSTALL = _ROOT / "desktop" / "install"


def _read(name: str) -> str:
    path = _INSTALL / name
    assert path.is_file(), f"missing desktop/install/{name}"
    return path.read_text(encoding="utf-8", errors="strict")


INSTALL_PS1 = _read("install-sangam.ps1")
UNINSTALL_PS1 = _read("uninstall-sangam.ps1")
README = (_ROOT / "desktop" / "README.md").read_text(encoding="utf-8")


def _before(haystack: str, first: str, second: str) -> None:
    assert first in haystack, f"missing: {first}"
    assert second in haystack, f"missing: {second}"
    assert haystack.index(first) < haystack.index(second), (
        f"{first!r} must come before {second!r}")


# --- set-aside data is part of "your data" on uninstall -------------------

def test_uninstaller_knows_the_set_aside_folder():
    assert r'$PreserveDir = Join-Path $env:LOCALAPPDATA ' \
        r'"Programs\.sangam-preserved"' in UNINSTALL_PS1
    # Same folder the installer sets data aside in.
    assert r'"Programs\.sangam-preserved"' in INSTALL_PS1


def test_set_aside_shape_refused_before_anything_removed():
    # A file or link at the set-aside path: never delete
    # through it, and refuse before the data question/removal.
    assert "the set-aside data folder path $PreserveDir is a file" \
        in UNINSTALL_PS1
    assert "the set-aside data folder $PreserveDir is a link or junction" \
        in UNINSTALL_PS1
    _before(UNINSTALL_PS1, "the set-aside data folder $PreserveDir is a link",
            "$PreserveDataPresent = @()")
    _before(UNINSTALL_PS1, "the set-aside data folder $PreserveDir is a link",
            "$RemovedChildren += 1")


def test_data_question_covers_set_aside_copy():
    # HasData includes the set-aside copy, so the question is
    # asked (and quiet-keep logged) even if the install folder
    # itself has no data left.
    assert "$HasData = ($DataPresent.Count + " \
        "$PreserveDataPresent.Count) -gt 0" in UNINSTALL_PS1
    assert "A set-aside copy from an interrupted install is also in:" \
        in UNINSTALL_PS1
    _before(UNINSTALL_PS1,
            "A set-aside copy from an interrupted install is also in:",
            'Read-Host "Delete your data too?')


def test_keep_data_names_the_set_aside_copy():
    assert "Keeping the set-aside data copy too, in:" in UNINSTALL_PS1
    # Only on the keep path, never when deleting.
    assert "if (-not $RemoveData -and " \
        "$PreserveDataPresent.Count -gt 0)" in UNINSTALL_PS1


def test_remove_data_deletes_set_aside_copy_too():
    # The core fix: -RemoveData / YES must not leave a full
    # data copy (keys included) behind.
    assert "Removed the set-aside data copy: $PreserveDir" \
        in UNINSTALL_PS1
    assert "Remove-TreeItem (Join-Path $PreserveDir $Item)" \
        in UNINSTALL_PS1
    # Verified gone, not assumed.
    assert "the set-aside data item $Item could not be removed" \
        in UNINSTALL_PS1


def test_set_aside_deleted_only_after_install_folder_handled():
    # If removing the program fails, the set-aside copy is
    # still whole and the uninstall can be retried; shortcuts
    # and the Settings entry still go last.
    _before(UNINSTALL_PS1, "The program folder was already gone",
            "Removed the set-aside data copy")
    _before(UNINSTALL_PS1, "Removed the set-aside data copy",
            'while removing the shortcuts and Settings entry')


def test_set_aside_other_files_are_not_deleted():
    # Only the data pair goes; anything else in that folder is
    # the person's and stays, with a plain warning.
    assert "other files were left in $PreserveDir" in UNINSTALL_PS1
    assert "they are not Sangam data, so they were not deleted" \
        in UNINSTALL_PS1


def test_remove_data_refuses_linked_set_aside_item_first():
    # A linked set-aside data item must refuse before anything
    # is removed, exactly like a linked install-folder item:
    # deleting it would only remove the link.
    assert "your set-aside data item $Item is a link or junction" \
        in UNINSTALL_PS1
    _before(UNINSTALL_PS1, "your set-aside data item $Item is a link",
            "$RemovedChildren += 1")
    _before(UNINSTALL_PS1, "your data item $Item is a link",
            "$RemovedChildren += 1")


# --- a folder at a shortcut path is left alone ----------------------------

def test_uninstall_leaves_shortcut_folder_alone():
    assert "$Shortcut is a folder, so it was left as it is" \
        in UNINSTALL_PS1
    # The guard runs before the removal, and only a real
    # folder is spared: a link is still removed link-only.
    guard = UNINSTALL_PS1.index("so it was left as it is")
    removal = UNINSTALL_PS1.index("Remove-TreeItem $Shortcut")
    assert guard < removal
    assert "-not ($ShortcutItem.Attributes -band " \
        "[System.IO.FileAttributes]::ReparsePoint)" in UNINSTALL_PS1


# --- logs never write through a link or folder ----------------------------

def test_install_log_refuses_link_or_folder_and_unrooted_temp():
    save_log = INSTALL_PS1.split("function Save-Log")[1] \
        .split("function Fail")[0]
    assert "ReparsePoint" in save_log
    assert "PSIsContainer" in save_log
    # The guard is before the write, and a bad candidate is
    # skipped for the next one, not written through.
    assert save_log.index("ReparsePoint") < \
        save_log.index("Set-Content -LiteralPath $LogPath")
    assert "continue" in save_log
    # P51B101-D: the candidate is GetTempPath(), still only
    # accepted when rooted, never raw $env:TEMP.
    assert "[System.IO.Path]::IsPathRooted($TempCandidate)" in INSTALL_PS1


def test_uninstall_log_refuses_link_or_folder():
    save_log = UNINSTALL_PS1.split("function Save-Log")[1] \
        .split("function Test-WithinDir")[0]
    assert "ReparsePoint" in save_log
    assert "PSIsContainer" in save_log
    assert save_log.index("ReparsePoint") < \
        save_log.index("Set-Content -LiteralPath $LogPath")
    assert "is a folder or link" in save_log


# --- uninstaller source shape and set-aside overlap -----------------------

def test_uninstaller_source_shape_checked_in_preflight():
    # Folder/empty/link beside the installer: refused before
    # anything changes, not copied and registered.
    assert "uninstall-sangam.ps1 next to this installer is a " \
        "folder, empty, or a link" in INSTALL_PS1
    _before(INSTALL_PS1,
            "uninstall-sangam.ps1 next to this installer is a folder",
            "while copying the program files")


def test_copied_uninstaller_verified_non_empty_file():
    assert "the uninstaller arrived empty in $InstallDir" \
        in INSTALL_PS1
    # A bad .bat beside the installer is warned about and
    # skipped, never copied as a folder/empty file.
    assert "next to this installer is a folder, empty, or a " \
        "link, so it was not copied" in INSTALL_PS1
    _before(INSTALL_PS1, "the uninstaller arrived empty",
            "Registered in Windows Settings")


def test_source_overlapping_set_aside_folder_refused():
    assert "Test-WithinDir $SourceDir $PreserveDir" in INSTALL_PS1
    assert "Test-WithinDir $PreserveDir $SourceDir" in INSTALL_PS1
    assert "set-aside data folder overlap" in INSTALL_PS1
    _before(INSTALL_PS1, "set-aside data folder overlap",
            "while copying the program files")


# --- docs and script hygiene ----------------------------------------------

def test_readme_states_set_aside_data_behaviour():
    assert ".sangam-preserved" in README
    assert "counts as your data too" in README
    assert "test_p51b23_g.py" in README
    assert "Windows-unproven" in README


def test_scripts_stay_ascii_crlf_and_balanced():
    for name in ("install-sangam.ps1", "uninstall-sangam.ps1",
                 "install-sangam.bat", "uninstall-sangam.bat"):
        raw = (_INSTALL / name).read_bytes()
        assert all(byte < 128 for byte in raw), name
        assert b"\r\n" in raw, name
        assert raw.replace(b"\r\n", b"").count(b"\n") == 0, name
    for script in (INSTALL_PS1, UNINSTALL_PS1):
        assert script.count("{") == script.count("}")
        assert script.count("(") == script.count(")")
