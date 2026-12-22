"""P51B86-D: desktop/build/installer/frozen first-open audit.

Defects pinned here (probed present before the fix):
- Reading .Path of a Sangam process run as admin / by another
  user throws. In install/uninstall (ErrorActionPreference
  Stop) that killed the script with a raw access-denied error
  even for an unrelated process; in the build, a blanket catch
  silently disabled the running-app check for every process.
- A link where a shortcut belongs was written through by
  WScript.Shell Save() instead of removed link-only.
- The uninstaller's %TEMP% self-copies (ps1 and bat) were
  never cleaned up, the ps1 parent exited with a possibly
  stale $LASTEXITCODE, and the bat parent re-read itself from
  disk after the call - from the install folder the uninstall
  had just deleted.
- With only the set-aside data copy present, the uninstaller
  claimed data was kept in the install folder and left the
  empty install folder behind.
- A damaged venv-desktop (python.exe present, does not run)
  was reported as "uses Python , which cannot build", and a
  Python probe printing extra stdout lines was refused
  instead of parsed for its version line. Captured native
  output is an array of lines, so it must be newline-joined
  before splitting (string interpolation space-joins it).
- start.bat: the py launcher can exist with no Python at all,
  or default to an unsupported newest while 3.12 is installed;
  it never probed or fell back.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def test_running_process_path_read_is_guarded_per_process():
    for rel in ("desktop/build-desktop.ps1",
                "desktop/install/install-sangam.ps1",
                "desktop/install/uninstall-sangam.ps1"):
        text = _read(rel)
        assert "try { $ProcPath = $Proc.Path } catch { }" in text, rel
        # The unguarded pipeline form must not come back.
        assert "Where-Object { $_.Path" not in text, rel


def test_installer_shortcut_link_removed_not_written_through():
    text = _read("desktop/install/install-sangam.ps1")
    loop = text.split("foreach ($ShortcutPath in $ShortcutPaths)")[1]
    assert "ReparsePoint" in loop
    assert "Remove-TreeItem $ShortcutPath" in loop
    # Link removal happens before the shortcut is created/saved.
    assert loop.index("Remove-TreeItem $ShortcutPath") < \
        loop.index("$Shell.CreateShortcut($ShortcutPath)")


def test_uninstaller_ps1_temp_copy_cleaned_and_exit_code_honest():
    text = _read("desktop/install/uninstall-sangam.ps1")
    assert "$global:LASTEXITCODE = 1" in text
    assert "if ($null -eq $ChildExit) { $ChildExit = 1 }" in text
    assert "exit $ChildExit" in text
    assert "exit $LASTEXITCODE" not in text
    # Parent cleans only the copy/folder this run created.
    assert "Remove-Item -LiteralPath $TempCopy" in text
    assert "[System.IO.Directory]::Delete($TempDir, $false)" in text


def test_uninstaller_bat_single_compound_line_and_temp_cleanup():
    text = _read("desktop/install/uninstall-sangam.bat")
    assert "EnableDelayedExpansion" in text
    # One parsed-whole line: call, capture code, clean temp, exit.
    # A separate exit line would be re-read from the install
    # folder the uninstall just deleted.
    assert ('call "%TEMP_UNINSTALL%\\uninstall-sangam.bat" %*'
            ' & set "RC=!ERRORLEVEL!"'
            ' & rmdir /s /q "%TEMP_UNINSTALL%" 2>nul'
            ' & exit /b !RC!') in text


def test_uninstaller_only_preserve_data_named_honestly():
    text = _read("desktop/install/uninstall-sangam.ps1")
    assert "elseif ($DataPresent.Count -gt 0)" in text
    assert "elseif ($HasData)" not in text
    # Empty install folder goes even when only set-aside data exists.
    assert "if ($RemoveData -or $DataPresent.Count -eq 0)" in text


def test_build_damaged_venv_says_so_plainly():
    text = _read("desktop/build-desktop.ps1")
    assert "venv-desktop folder is damaged" in text
    assert "if ($LASTEXITCODE -ne 0 -or -not $VenvVersion)" in text


def test_build_python_probe_parses_version_line():
    text = _read("desktop/build-desktop.ps1")
    # Array-of-lines output must be newline-joined, not
    # space-joined by string interpolation.
    assert '($Version -join "`n")' in text
    assert '($VenvVersionRaw -join "`n")' in text
    assert '"$Version" -split' not in text


def test_start_bat_probes_launcher_and_falls_back():
    text = _read("start.bat")
    assert 'py -3.12 -c "pass"' in text
    assert "py -3.12 start.py" in text
    # P51B121-D: launcher default probed for a supported
    # version, not merely existence.
    assert "py -3 -c \"import sys; raise SystemExit" in text
    assert "py -3 start.py" in text
    assert "goto :try_python" in text
    # Probe order: 3.12 first, then any launcher Python, then bare.
    assert text.index("py -3.12 start.py") < text.index("py -3 start.py")
    assert text.index("py -3 start.py") < text.index('call "%PYTHON_EXE%" start.py')
    # Failure still keeps the window open with plain words.
    assert "pause" in text
