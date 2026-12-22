"""P51 batch 22 G: installer depth, second audit.

Batch 21 hardened the obvious edges. Batch 22 probed deeper
(19 properties, 0 present before fixing) and fixed:

- concurrency: two installers (or install + uninstall) racing
  over the same folders and the set-aside data;
- nested junctions: Remove-Item -Recurse and the byte counter
  could follow a junction nested inside a normal folder, and
  the source scan only checked the build's top level;
- shape confusion: SangamData as a file, .env as a folder, the
  install/set-aside folder or a data item as a link, a folder
  where a shortcut belongs, relative (unrooted) env folders;
- verification by presence only: truncated copies, stale
  shortcuts and half-written registration passed as success;
- disk accounting that charged for source data an update
  never copies, and silently undercounted unreadable files;
- fixed %TEMP% uninstall copies a second run could overwrite,
  PATH-resolved powershell.exe in the .bat files and the
  uninstall relaunch, a blanket "data was not deleted" in the
  install .bat, and an uninstall prompt with no window to
  answer in.

Like batches 20-21 these are Linux contract tests. They never
claim the scripts ran on Windows; that proof is the owner's
laptop run.
"""

from __future__ import annotations

import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_INSTALL = _ROOT / "desktop" / "install"


def _read(name: str) -> str:
    path = _INSTALL / name
    assert path.is_file(), f"missing desktop/install/{name}"
    return path.read_text(encoding="utf-8", errors="strict")


INSTALL_PS1 = _read("install-sangam.ps1")
UNINSTALL_PS1 = _read("uninstall-sangam.ps1")
INSTALL_BAT = _read("install-sangam.bat")
UNINSTALL_BAT = _read("uninstall-sangam.bat")
README = (_ROOT / "desktop" / "README.md").read_text(encoding="utf-8")


def _before(haystack: str, first: str, second: str) -> None:
    assert first in haystack, f"missing: {first}"
    assert second in haystack, f"missing: {second}"
    assert haystack.index(first) < haystack.index(second), (
        f"{first!r} must come before {second!r}")


# --- one install/uninstall at a time --------------------------------------

def test_single_instance_lock_shared_by_install_and_uninstall():
    for script in (INSTALL_PS1, UNINSTALL_PS1):
        assert "function Enter-InstallerLock" in script
        assert "function Exit-InstallerLock" in script
        assert r'"Local\SangamInstaller"' in script
        assert "WaitOne(0)" in script
        # A previous installer closed mid-run must not lock
        # Sangam out forever.
        assert "AbandonedMutexException" in script
        assert "already running" in script
    # Lock is taken before any work, released before the final
    # pause so reading the result does not block the next run.
    _before(INSTALL_PS1, "Enter-InstallerLock\n",
            "Installing Sangam for your Windows user")
    _before(UNINSTALL_PS1, "Enter-InstallerLock\n",
            "Uninstalling Sangam for your Windows user")
    # The uninstall lock is taken only after the copy-to-%TEMP%
    # relaunch, so the relaunched copy holds it, not the parent.
    _before(UNINSTALL_PS1, "exit $ChildExit", "Enter-InstallerLock\n")
    # A refused second installer must not write install.log into
    # the folder the running installer owns.
    assert "INSTALL STOPPED: another Sangam install" in INSTALL_PS1
    assert "$script:LockRefused = $true" in UNINSTALL_PS1


# --- nested junctions -------------------------------------------------------

def test_delete_is_bottom_up_and_link_only_at_any_depth():
    for script in (INSTALL_PS1, UNINSTALL_PS1):
        body = script.split("function Remove-TreeItem")[1]
        body = body.split("\n}\n")[0]
        # Recurses into normal folders one item at a time...
        assert "Remove-TreeItem $Child.FullName" in body
        # ...and never hands a whole tree to Remove-Item -Recurse,
        # which can follow a nested junction into its target.
        assert "Remove-Item -LiteralPath $Path -Recurse" not in body
        assert "[System.IO.Directory]::Delete($Path, $false)" in body


def test_byte_count_recurses_and_never_undercounts_silently():
    body = INSTALL_PS1.split("function Get-TreeBytes")[1]
    body = body.split("function Get-RunningSangamIn")[0]
    assert "$Total += Get-TreeBytes $Child.FullName" in body
    assert "SilentlyContinue" not in body
    assert "ReparsePoint" in body


def test_source_scan_covers_nested_links_and_long_paths():
    # Hand-walk (Get-TreeEntries) replaced -Recurse so nested
    # junctions are seen, not followed (P51B90-G re-anchor).
    assert "@(Get-TreeEntries $SourceDir)" in INSTALL_PS1
    assert "Get-ChildItem -LiteralPath $Current -Force" in INSTALL_PS1
    assert "contains a link or junction ($Relative)" in INSTALL_PS1
    assert "$LongestRelative" in INSTALL_PS1
    assert "too long for Windows" in INSTALL_PS1
    assert "-gt 259" in INSTALL_PS1
    # All of it before anything is replaced.
    destructive = "foreach ($Child in (Get-ChildItem -LiteralPath $InstallDir -Force))"
    _before(INSTALL_PS1, "too long for Windows", destructive)
    _before(INSTALL_PS1, "contains a link or junction ($Relative)",
            destructive)


# --- shape confusion ----------------------------------------------------------

def test_env_folders_must_be_rooted_paths():
    for script in (INSTALL_PS1, UNINSTALL_PS1):
        assert "[System.IO.Path]::IsPathRooted($EnvValue)" in script


def test_data_items_must_have_the_right_shape():
    assert "function Assert-DataShapes" in INSTALL_PS1
    assert "SangamData in $Where is a file, but it must be a folder" \
        in INSTALL_PS1
    assert ".env in $Where is a folder, but it must be a file" \
        in INSTALL_PS1
    assert 'Assert-DataShapes $SourceDir "the built app folder"' \
        in INSTALL_PS1
    assert 'Assert-DataShapes $InstallDir "the install folder"' \
        in INSTALL_PS1
    assert 'Assert-DataShapes $PreserveDir "the set-aside data folder"' \
        in INSTALL_PS1
    # A linked data item is refused, never moved/copied through.
    assert "will not move or copy it" in INSTALL_PS1


def test_install_and_preserve_folders_must_be_real_folders():
    assert "is a link or junction, so the installer will not clear" \
        in INSTALL_PS1
    assert "the install folder $InstallDir is a link or junction" \
        in UNINSTALL_PS1
    assert "will not delete through it" in UNINSTALL_PS1


def test_shortcut_paths_that_are_folders_are_handled():
    assert "The Start menu shortcut path $StartMenuShortcut is a folder" \
        in INSTALL_PS1
    assert "is a folder, so no Desktop shortcut will be made" \
        in INSTALL_PS1
    # The installer no longer creates a Desktop folder Windows
    # did not provide.
    assert "Ensure-Dir $DesktopDir" not in INSTALL_PS1
    # Uninstall removes a shortcut via the junction-safe path,
    # so a folder there cannot prompt during a quiet uninstall.
    assert "Remove-TreeItem $Shortcut" in UNINSTALL_PS1


def test_uninstall_never_reports_linked_data_as_deleted():
    assert "your data item $Item is a link or junction" in UNINSTALL_PS1
    assert "only remove the link and leave the real data behind" \
        in UNINSTALL_PS1
    # Refused before anything is removed.
    _before(UNINSTALL_PS1, "only remove the link",
            "while removing the program files")


# --- verification by reading back ---------------------------------------------

def test_copied_program_verified_by_total_size():
    assert "the copied program size ($InstalledProgramBytes bytes)" \
        in INSTALL_PS1
    assert "$InstalledProgramBytes -ne $SourceProgramBytes" in INSTALL_PS1
    # Copied portable data and restored data are proved too.
    assert "was incomplete ($ToBytes of $FromBytes bytes)" in INSTALL_PS1
    assert "could not be put back into $InstallDir" in INSTALL_PS1
    # Needed files must be real, non-empty files on both sides.
    assert "is empty, so the build did not finish" in INSTALL_PS1
    assert "arrived empty in $InstallDir" in INSTALL_PS1


def test_shortcut_and_registration_read_back():
    assert "$Check = $Shell.CreateShortcut($ShortcutPath)" in INSTALL_PS1
    assert "$Check.TargetPath -ne $InstalledExe" in INSTALL_PS1
    assert "$Check.WorkingDirectory -ne $InstallDir" in INSTALL_PS1
    assert r'$Check.IconLocation -notmatch "Sangam\.exe"' in INSTALL_PS1
    # A read-only old shortcut is made writable before Save.
    assert "FileAttributes]::ReadOnly" in INSTALL_PS1
    assert "$Registered.InstallLocation -ne $InstallDir" in INSTALL_PS1
    assert "$Registered.QuietUninstallString" in INSTALL_PS1
    assert "$Registered.EstimatedSize -le 0" in INSTALL_PS1


# --- disk accounting -------------------------------------------------------------

def test_disk_check_charges_only_what_will_be_copied():
    assert "$SourceProgramBytes = Get-TreeBytes $SourceDir $DataItems" \
        in INSTALL_PS1
    assert "$WillCopyData" in INSTALL_PS1
    assert "$SourceDataBytes" in INSTALL_PS1
    assert "$SourceBytes + 10MB" in INSTALL_PS1
    # An unreadable file fails the measurement plainly before
    # anything changes instead of undercounting.
    assert "could not read every file it needs to measure" in INSTALL_PS1
    # ...but a drive whose free space cannot be read (UNC) only
    # skips the check, it does not block the install.
    assert "free disk space could not be checked; continuing" \
        in INSTALL_PS1


# --- temp copies, powershell path, honest batch wording ---------------------------

def test_temp_uninstall_copies_are_unique_per_run():
    assert "[Guid]::NewGuid()" in UNINSTALL_PS1
    assert 'Join-Path $TempDir "uninstall-sangam.ps1"' in UNINSTALL_PS1
    assert r"%TEMP%\sangam-uninstall-%RANDOM%-%RANDOM%" in UNINSTALL_BAT
    assert r'set "TEMP_UNINSTALL=%TEMP%\sangam-uninstall"' \
        not in UNINSTALL_BAT


def test_powershell_resolved_by_full_path_everywhere():
    for bat in (INSTALL_BAT, UNINSTALL_BAT):
        assert r"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" \
            in bat
        assert "where powershell" not in bat
        assert '"%PS_EXE%" -NoProfile' in bat
        # -Quiet:$true also suppresses the batch pause.
        assert '"%%~A"=="-Quiet:$true"' in bat
    # The uninstall relaunch uses the full path too.
    assert "& $PowerShellExe @Forward" in UNINSTALL_PS1
    assert "& powershell.exe" not in UNINSTALL_PS1


def test_install_bat_makes_no_blanket_data_claim():
    assert "Your data was not deleted" not in INSTALL_BAT
    # P51B113-D: the old line claimed the message above always
    # said exactly what happened to your data - false for an
    # option-spelling refusal, which happens before any data
    # sentence. The honest text points at the message itself.
    assert "exactly what happened to your data" not in INSTALL_BAT
    assert "Read the message above first" in INSTALL_BAT


# --- uninstall prompt and honest messages -------------------------------------------

def test_uninstall_prompt_never_asks_without_a_window():
    assert "there is no window to ask in" in UNINSTALL_PS1
    _before(UNINSTALL_PS1, "there is no window to ask in",
            "Delete your data too?")
    # A typed answer with stray spaces still counts.
    assert '$Answer = "$Answer".Trim()' in UNINSTALL_PS1


def test_uninstall_messages_admit_when_program_already_gone():
    assert "$RemovedChildren" in UNINSTALL_PS1
    assert "The program files were already gone" in UNINSTALL_PS1
    assert "The program folder was already empty" in UNINSTALL_PS1
    assert "already uninstalled" in UNINSTALL_PS1


def test_everything_except_data_is_named_as_replaced_or_removed():
    assert "Everything in the install folder except SangamData" \
        in INSTALL_PS1
    assert "do not keep other files" in INSTALL_PS1
    assert "do not keep other files" in UNINSTALL_PS1
    assert "do not keep other files" in README


# --- version ---------------------------------------------------------------------------

def test_version_read_is_anchored_and_failure_hints_the_switch():
    assert r"'^\s*APP_VERSION\s*=" in INSTALL_PS1
    assert "Run the installer with -Version 1.0.0" in INSTALL_PS1


def test_scripts_stay_ascii_crlf():
    for name in ("install-sangam.ps1", "uninstall-sangam.ps1",
                 "install-sangam.bat", "uninstall-sangam.bat"):
        raw = (_INSTALL / name).read_bytes()
        raw.decode("ascii")
        assert b"\r\n" in raw
        assert raw.count(b"\n") == raw.count(b"\r\n"), name


def test_readme_documents_batch22_and_stays_honest():
    assert "Windows-unproven" in README
    assert "not yet been run on a" in README
    assert "test_p51b22_g.py" in README
    assert "Only one install or uninstall runs at a" in README
    assert "junction and long-path" in README
