"""P51B98-D: PS5.1/cmd audit of the desktop scripts.

Measured defects (static probe before: 9 of 11 checks failed;
no PowerShell/cmd exists on this machine, so these pins plus
the documented Windows PowerShell 5.1 / cmd.exe rules are the
evidence, and the owner laptop remains the real proof):

- Two builds of the same Sangam folder raced over dist, the
  venv, the set-aside data and the build log.
- desktop-build.log was written through a link/folder (a link
  to .env would be truncated, destroying the MASTER_KEY) and
  an unwritable log was silently ignored while the build
  claimed the log was saved.
- The build/installer start-check files used $env:TEMP, which
  the installer never validated: missing/relative TEMP failed
  a healthy build/install (installer: every retry the same).
- Removing an unfinished dist swallowed its error and
  packaged over the remains; zero-byte bundle pieces passed.
- start.bat's bare-python fallback invoked the Microsoft
  Store stub (opens the Store, exits 0, Sangam never starts)
  and its failure pause reset the exit code to success.
- scripts/quality.ps1 ran every step through the Store stub
  and reported all checks passed without running anything.
- The install/uninstall .bat pause check missed PowerShell's
  unambiguous -Quiet prefixes (-Q, -Qui, ...), so a quiet run
  still hung waiting for Enter.
- The uninstaller claimed quiet-kept data was in the install
  folder when only the set-aside copy existed.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PS1 = [
    "desktop/build-desktop.ps1",
    "desktop/install/install-sangam.ps1",
    "desktop/install/uninstall-sangam.ps1",
    "scripts/quality.ps1",
]
BAT = [
    "desktop/build-desktop.bat",
    "desktop/install/install-sangam.bat",
    "desktop/install/uninstall-sangam.bat",
    "start.bat",
]


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def test_no_ps7_only_or_ambiguous_parameter_forms():
    # Ambiguous-parameter lesson (owner build 2026-12-21):
    # Tee-Object has no -LiteralPath + -Append parameter set
    # in 5.1. The rest are PS6+/PS7-only syntax or parameters
    # that would not even parse/bind on Windows PowerShell 5.1.
    for rel in PS1:
        src = _read(rel)
        for token in ("??", "?.", "&&", "||", "-Parallel",
                      "Tee-Object", "Join-String", "Get-Error",
                      "-AsByteStream", "utf8NoBOM",
                      "-AdditionalChildPath", "-AsHashtable",
                      "$PSStyle", "-UseMinimalHeader"):
            assert token not in src, (rel, token)


def test_build_is_single_instance_per_folder_before_log():
    src = _read("desktop/build-desktop.ps1")
    assert "Local\\SangamDesktopBuild-$RootHash" in src
    assert "AbandonedMutexException" in src
    assert "already being built from this folder" in src
    # The lock is taken before the log is truncated, so a
    # refused second build never wipes the running build's log.
    assert src.index("SangamDesktopBuild") < src.index(
        "Set-Content -LiteralPath $Log")
    # ... and before any data is set aside or dist is touched.
    assert src.index("SangamDesktopBuild") < src.index(
        "Preserve-UserData\n")


def test_build_log_never_written_through_link_or_folder():
    src = _read("desktop/build-desktop.ps1")
    assert "desktop-build.log in $Root is a folder or a link" in src
    assert src.index("is a folder or a link") < src.index(
        "Set-Content -LiteralPath $Log")
    # An unwritable log stops plainly before anything changes
    # instead of building log-less and claiming it was saved.
    assert "-ErrorAction Stop -Value @(" in src
    assert "the build log $Log could not be written" in src
    assert "Nothing was built or changed" in src


def test_start_check_files_use_real_temp_folder():
    for rel in ("desktop/build-desktop.ps1",
                "desktop/install/install-sangam.ps1"):
        src = _read(rel)
        assert "[System.IO.Path]::GetTempPath()" in src, rel
        assert "Join-Path $env:TEMP" not in src, rel
        # A killed check process is waited for before its
        # redirect files are read/removed.
        assert "WaitForExit(5000)" in src, rel


def test_partial_dist_removal_and_empty_pieces_fail_plainly():
    src = _read("desktop/build-desktop.ps1")
    removal = src.split("Removing unfinished", 1)[1][:900]
    assert "catch { }" not in removal
    assert "could not be removed" in removal
    assert "Nothing new was built" in removal
    # Zero-byte bundle pieces are incomplete, installer parity.
    assert "$NeededItem.Length -eq 0" in src
    assert "($Needed is empty)" in src


def test_start_bat_refuses_store_stub_and_keeps_exit_code():
    src = _read("start.bat")
    assert r"%CANDIDATE:\WindowsApps\=%" in src
    assert 'call "%PYTHON_EXE%" start.py' in src
    # P51B121-D: wording now covers unsupported versions too.
    assert "no supported Python was found" in src
    assert "Microsoft Store" in src
    # The failure pause must not reset the exit code.
    assert 'set "RC=%ERRORLEVEL%"' in src
    assert src.index('set "RC=%ERRORLEVEL%"') < src.index("\n    pause\n", src.index("\n:started\n"))
    assert "endlocal & exit /b %RC%" in src
    # Space paths: quoted cd and quoted interpreter path.
    assert 'cd /d "%~dp0"' in src


def test_quality_ps1_refuses_store_stub_python():
    src = _read("scripts/quality.ps1")
    assert "WindowsApps" in src
    assert "only the Microsoft Store stub is present" in src
    assert src.index("WindowsApps") < src.index(
        'Invoke-Checked "Backend: Ruff lint"')


def test_bat_pause_check_covers_quiet_prefixes():
    for rel in ("desktop/install/install-sangam.bat",
                "desktop/install/uninstall-sangam.bat"):
        src = _read(rel)
        for token in ('"-Quiet"', '"-Q"', '"-Qu"', '"-Qui"',
                      '"-Quie"', '"-Q:$true"', '"-Quie:$true"'):
            assert token in src, (rel, token)
        # Quoted script path + forwarded args: space paths work.
        assert '-File "%~dp0' in src
        assert "%*" in src


def test_uninstall_quiet_only_preserve_is_honest():
    src = _read("desktop/install/uninstall-sangam.ps1")
    assert "keeping your set-aside data copy" in src
    # The install-folder claim is guarded on data actually
    # being there, inside the quiet branch.
    branch = src.split(
        "elseif ($HasData -and $Quiet -and -not $RemoveData)", 1)[1][:500]
    assert "if ($DataPresent.Count -gt 0)" in branch
    assert branch.index("if ($DataPresent.Count -gt 0)") < branch.index(
        "keeping your data in $InstallDir")
    prompt = src.split("is in:", 1)[1][:300]
    assert "if ($DataPresent.Count -gt 0)" in prompt


def test_space_and_bracket_paths_stay_quoted_or_literal():
    build_bat = _read("desktop/build-desktop.bat")
    assert '-File "%~dp0build-desktop.ps1"' in build_bat
    install = _read("desktop/install/install-sangam.ps1")
    # Registry uninstall strings quote both paths (spaces).
    assert 'UninstallString      = "`"$PowerShellExe`"' in install
    assert '-File `"$Uninstaller`""' in install
    for rel in PS1:
        src = _read(rel)
        # No wildcard -Path file operations on user paths: the
        # only -Path uses are the fixed HKCU uninstall key.
        for line in src.splitlines():
            if line.lstrip().startswith("#"):
                continue
            if " -Path " in line and "UninstallKey" not in line:
                raise AssertionError((rel, line))
