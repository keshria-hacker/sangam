"""P51 batch 21 G: installer depth contract tests.

Batch 20 built the per-user Windows installer; batch 21 audited
its edge cases and fixed what the probe found. These tests pin
the hardened contract so the fixes cannot silently regress:

- paths with spaces or [brackets]: every filesystem operation
  uses -LiteralPath, quoted batch paths, quoted registry strings;
- partial install: completeness/disk/uninstaller/shortcut
  preflight BEFORE anything is replaced, leftover-file checks
  instead of silent success, post-install verification, and a
  plain "partly finished, run again" message;
- shortcut icon from the installed exe, DisplayIcon quoted;
- version validated, read from APP_VERSION in either quote
  style, fallback warned about instead of silent;
- quiet uninstall never asks, never pauses (bat included), and
  keeps data unless -RemoveData is also given;
- plain, stage-honest errors (no blanket "nothing changed" /
  "data was not deleted" when that may be false).

Like batch 20, these are Linux contract tests. They never claim
the scripts ran on Windows; that proof is the owner's laptop.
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


# --- paths with spaces / brackets ---------------------------------------

def test_filesystem_operations_use_literalpath():
    # A user name or folder like "Sangam [new]" must be treated
    # literally, not as a wildcard pattern. The only bare -Path
    # uses left are the fixed HKCU registry key.
    for script in (INSTALL_PS1, UNINSTALL_PS1):
        assert "-LiteralPath" in script
        for cmdlet in ("Test-Path", "Copy-Item", "Move-Item",
                       "Remove-Item", "Get-ChildItem", "Get-Item",
                       "Set-Content", "Resolve-Path", "Select-String"):
            for match in re.finditer(rf"{cmdlet} (\$|\()", script):
                # The fixed HKCU registry key is the one allowed
                # bare use (no wildcards possible in it).
                if script[match.start():].startswith(
                        f"{cmdlet} $UninstallKey"):
                    continue
                raise AssertionError(
                    f"{cmdlet} without -LiteralPath: "
                    f"{script[match.start():match.start() + 60]!r}")
    # Registry writes keep -Path (fixed key, no wildcards).
    assert "New-ItemProperty -Path $UninstallKey" in INSTALL_PS1


def test_bat_paths_quoted_and_args_forwarded():
    for bat, ps1 in ((INSTALL_BAT, "install-sangam.ps1"),
                     (UNINSTALL_BAT, "uninstall-sangam.ps1")):
        assert f'-File "%~dp0{ps1}" %*' in bat
    assert '-SourceDir "C:\\My Builds\\Sangam"' in INSTALL_BAT


def test_registry_strings_quote_paths_with_spaces():
    # %LOCALAPPDATA% contains the user name, which may contain
    # spaces; every registry command/icon path is quoted.
    assert 'DisplayIcon          = "`"$InstalledExe`",0"' in INSTALL_PS1
    assert 'UninstallString      = "`"$PowerShellExe`"' in INSTALL_PS1
    assert 'QuietUninstallString = "`"$PowerShellExe`"' in INSTALL_PS1
    assert '-File `"$Uninstaller`""' in INSTALL_PS1
    assert '-File `"$Uninstaller`" -Quiet"' in INSTALL_PS1
    # Full powershell.exe path, not whatever PATH resolves to.
    assert r"System32\WindowsPowerShell\v1.0\powershell.exe" in INSTALL_PS1


def test_running_check_uses_directory_boundary():
    # StartsWith($InstallDir) alone would match the sibling
    # Programs\SangamBackup; the boundary helper must be used.
    for script in (INSTALL_PS1, UNINSTALL_PS1):
        assert "function Test-WithinDir" in script
        assert 'TrimEnd("\\")' in script
        assert "StartsWith($InstallDir" not in script
    # Installing over a running portable copy is refused too:
    # its data copy would be inconsistent.
    assert "Get-RunningSangamIn $SourceDir" in INSTALL_PS1
    assert "Get-RunningSangamIn $InstallDir" in INSTALL_PS1


def test_source_and_install_must_not_overlap():
    assert "Test-WithinDir $SourceDir $InstallDir" in INSTALL_PS1
    assert "Test-WithinDir $InstallDir $SourceDir" in INSTALL_PS1
    assert "overlap" in INSTALL_PS1


# --- partial install: preflight, leftovers, verification -----------------

def test_preflight_happens_before_anything_is_replaced():
    destructive = "foreach ($Child in (Get-ChildItem -LiteralPath $InstallDir -Force))"
    # Incomplete build, missing uninstaller, bad version, running
    # Sangam, unusable shortcut folders and disk space are all
    # checked before the old program files are cleared.
    _before(INSTALL_PS1, "is incomplete (missing $Needed)", destructive)
    _before(INSTALL_PS1, "uninstall-sangam.ps1 was not found", destructive)
    _before(INSTALL_PS1, "does not look like a version number", destructive)
    _before(INSTALL_PS1, "Sangam is open right now", destructive)
    _before(INSTALL_PS1, "New-Object -ComObject WScript.Shell", destructive)
    _before(INSTALL_PS1, "not enough free disk space", destructive)
    _before(INSTALL_PS1, "overlap", destructive)


def test_source_completeness_matches_build_script_list():
    for needed in ("Sangam.exe", r"_internal\frontend\index.html",
                   r"_internal\frontend\assets\logo.png",
                   r"_internal\frontend\assets\icon-512.png",
                   r"_internal\Sangam.ico"):
        assert needed in INSTALL_PS1, f"missing completeness check {needed}"
    assert "is empty, so the build did not finish" in INSTALL_PS1
    # A junction in the build folder is not a normal build.
    assert "link or junction" in INSTALL_PS1


def test_disk_space_checked_with_update_credit():
    assert "AvailableFreeSpace" in INSTALL_PS1
    assert "Get-TreeBytes $SourceDir" in INSTALL_PS1
    # Old program size counts as space the update will free;
    # data is excluded from that credit.
    assert "Get-TreeBytes $InstallDir $DataItems" in INSTALL_PS1
    # Batch 22 wording: a log/shortcut folder may be created, so
    # the honest claim is about Sangam and the data.
    assert "were not changed" in INSTALL_PS1


def test_clear_and_uninstall_never_silently_leave_files():
    # The batch-20 silent-continue clears could mix old/new
    # program files (install) or leave files behind while
    # claiming success (uninstall).
    assert "old program files could not be removed" in INSTALL_PS1
    assert "some program files could not be removed" in UNINSTALL_PS1
    for script in (INSTALL_PS1, UNINSTALL_PS1):
        assert "Remove-Item -Recurse -Force -ErrorAction SilentlyContinue" \
            not in script
        assert "function Remove-TreeItem" in script
        # Junctions: link removed, target never followed.
        assert "ReparsePoint" in script
        assert "[System.IO.Directory]::Delete($Path, $false)" in script


def test_uninstall_removes_program_before_registration():
    # If program files cannot be removed, the Settings entry
    # must still exist so the user can retry from Settings.
    _before(UNINSTALL_PS1, "some program files could not be removed",
            "Removed the Settings -> Apps entry")
    _before(UNINSTALL_PS1, "Removed the program",
            "Removed shortcut")
    # Kept data is proved present afterwards, not just claimed.
    assert "is missing after removing the program" in UNINSTALL_PS1
    # Idempotent: uninstalling twice is a plain success.
    assert "already uninstalled" in UNINSTALL_PS1


def test_post_install_verification_reads_back_reality():
    assert "did not arrive in $InstallDir" in INSTALL_PS1
    # P51B113-D: a missing shortcut now fails the same read-back
    # proof as a wrong one (Desktop: warning, Start menu: Fail).
    assert "$ShortcutOk = Test-Path -LiteralPath $ShortcutPath" in INSTALL_PS1
    assert "does not point at the installed Sangam" in INSTALL_PS1
    assert "Get-ItemProperty -Path $UninstallKey" in INSTALL_PS1
    assert "$Registered.DisplayVersion -ne $Version" in INSTALL_PS1
    assert "InstallDate" in INSTALL_PS1


def test_estimated_size_counts_program_files_only():
    # Folders have no Length (the old Measure could error after
    # shortcuts were made), and SangamData must not inflate the
    # size Windows shows.
    assert "-File" in INSTALL_PS1
    assert "$ProgramBytes = Get-TreeBytes $InstallDir $DataItems" in INSTALL_PS1
    # Batch 22: recursive byte count skipping links at any depth.
    assert "$Total += Get-TreeBytes $Child.FullName" in INSTALL_PS1


# --- shortcut icon --------------------------------------------------------

def test_shortcut_icon_is_installed_exe_icon():
    assert '$Shortcut.IconLocation = "$InstalledExe,0"' in INSTALL_PS1
    assert "$Shortcut.TargetPath = $InstalledExe" in INSTALL_PS1
    # Desktop folder missing is a warning, not a failed install;
    # Start menu (what Search finds) is required.
    assert "no Desktop shortcut will be made" in INSTALL_PS1
    assert "Ensure-Dir $StartMenuDir" in INSTALL_PS1


# --- version --------------------------------------------------------------

def test_version_validated_and_fallback_warned():
    assert r"$Version -notmatch '^\d+(\.\d+){1,3}$'" in INSTALL_PS1
    # APP_VERSION in either quote style.
    # Batch 22: anchored, so a comment cannot pose as the version.
    assert r"""'^\s*APP_VERSION\s*=\s*["'']([^"'']+)["'']'""" in INSTALL_PS1
    assert "could not read the Sangam version" in INSTALL_PS1
    assert "Settings -> Apps will show $Version" in INSTALL_PS1


# --- quiet uninstall / quiet install --------------------------------------

def test_quiet_never_asks_never_pauses_keeps_data():
    # ps1: prompt and pause both gated on -Quiet; data kept.
    assert "if ($HasData -and -not $RemoveData -and -not $Quiet)" \
        in UNINSTALL_PS1
    assert "Quiet mode: keeping your data" in UNINSTALL_PS1
    assert "[switch]$Quiet" in UNINSTALL_PS1
    assert "[switch]$Quiet" in INSTALL_PS1
    # bat: -Quiet also suppresses the batch pause (batch 20
    # paused even for a quiet uninstall run through the .bat).
    for bat in (INSTALL_BAT, UNINSTALL_BAT):
        assert 'if /I "%%~A"=="-Quiet" set "NO_PAUSE=1"' in bat
        assert 'if not "%NO_PAUSE%"=="1" pause' in bat
    # QuietUninstallString really is quiet and data-keeping.
    assert "-Quiet" in INSTALL_PS1
    assert "keeps data unless" in UNINSTALL_PS1


def test_uninstall_bat_relaunches_from_temp():
    # cmd.exe reads the .bat as it runs; deleting it mid-run
    # (it lives in the install folder) could kill the window.
    assert "SANGAM_UNINSTALL_FROM_TEMP" in UNINSTALL_BAT
    assert r'copy /Y "%~f0" "%TEMP_UNINSTALL%\uninstall-sangam.bat"' \
        in UNINSTALL_BAT
    assert r'call "%TEMP_UNINSTALL%\uninstall-sangam.bat" %*' in UNINSTALL_BAT
    assert 'set "RC=%ERRORLEVEL%"' in UNINSTALL_BAT
    assert "endlocal & exit /b %RC%" in UNINSTALL_BAT
    assert "nothing was removed" in UNINSTALL_BAT.lower()


# --- plain, stage-honest errors -------------------------------------------

def test_errors_are_plain_and_stage_honest():
    for script in (INSTALL_PS1, UNINSTALL_PS1):
        assert "$script:Stage" in script
        assert "partly finished" in script
        # Broken environment gets words, not a binding error.
        assert "did not provide the $EnvName folder" in script
        assert "Sign in as your normal Windows user" in script
    # Install failure says re-running repairs a partial install.
    assert "repairs" in INSTALL_PS1
    # Uninstall with -RemoveData admits partial data deletion
    # instead of the old blanket "was not deleted".
    assert "some of your data" in UNINSTALL_PS1
    assert "may already be deleted" in UNINSTALL_PS1
    # The uninstall .bat no longer blanket-claims data safety.
    assert "UNINSTALL FAILED. Your data was not deleted" not in UNINSTALL_BAT
    # Log has a timestamp and a temp fallback on install
    # (GetTempPath since P51B101-D: a missing/relative TEMP
    # falls back by itself instead of being skipped).
    assert "yyyy-MM-dd HH:mm:ss" in INSTALL_PS1
    assert "yyyy-MM-dd HH:mm:ss" in UNINSTALL_PS1
    assert "$Candidates += $TempCandidate" in INSTALL_PS1


def test_scripts_stay_ascii():
    for name in ("install-sangam.ps1", "uninstall-sangam.ps1",
                 "install-sangam.bat", "uninstall-sangam.bat"):
        (_INSTALL / name).read_bytes().decode("ascii")


# --- README honesty ---------------------------------------------------------

def test_readme_documents_batch21_and_stays_honest():
    assert "Windows-unproven" in README
    assert "not yet been run on a" in README
    assert "batches 21" in README  # batch 22 updated the wording
    assert "test_p51b21_g.py" in README
    assert "partly finished" in README
    assert "-Quiet" in README
