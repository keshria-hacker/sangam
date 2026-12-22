"""P51B101-D: installer/uninstaller shortcuts, Search,
Settings entry, data keep/reinstall, plain messages.

Measured defects (static probe before: 0 of 14 checks passed;
no PowerShell/cmd exists on this machine, so these pins plus
documented WScript.Shell/registry rules are the evidence and
the owner laptop remains the real proof):

- CreateShortcut loads an existing Sangam.lnk, and the
  installer never cleared Arguments/Hotkey/WindowStyle: an
  update kept stale arguments (Search/Desktop opened Sangam
  with an old or foreign command), a stale hotkey, or a
  minimized window style. Read-back checked none of them.
- Stale registry values under the uninstall key survived an
  install: SystemComponent=1 / ParentKeyName / ReleaseType
  hide Sangam from Settings -> Apps entirely. Read-back only
  checked presence, so an UninstallString pointing elsewhere
  or a Quiet string without -Quiet passed as success.
- A first install copying portable data in: if the copy died
  halfway (or arrived short), the partial copy stayed in the
  install folder and a re-run kept it as "your data" instead
  of copying the complete original again.
- The Done messages promised a Desktop shortcut even when
  none was made (unusable Desktop folder / folder at the
  shortcut path), and the uninstall .bat claimed a clean
  uninstall even for already-uninstalled / warning leftovers.
- A missing/relative TEMP failed the whole uninstall before
  anything was removed (the installer already fell back).
- -RemoveData deleted data mixed in with program files, so
  one locked program file could fail the uninstall after the
  data was already gone; and the failure message then said
  data was not deleted (stage text had moved to shortcuts).
- The parent Programs folder being a file/link failed late
  with a raw error and repair advice that could never work.
- Shortcut save / registry writes threw raw exceptions.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INSTALL = "desktop/install/install-sangam.ps1"
UNINSTALL = "desktop/install/uninstall-sangam.ps1"
INSTALL_BAT = "desktop/install/install-sangam.bat"
UNINSTALL_BAT = "desktop/install/uninstall-sangam.bat"


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def test_reused_shortcut_stale_fields_cleared_and_read_back():
    src = _read(INSTALL)
    for line in ('$Shortcut.Arguments = ""',
                 '$Shortcut.Hotkey = ""',
                 "$Shortcut.WindowStyle = 1"):
        assert line in src
        # Cleared before Save, inside the plain-failure wrap.
        assert src.index(line) < src.index("$Shortcut.Save()")
    assert "could not be saved" in src
    check = src.split("$Check = $Shell.CreateShortcut", 1)[1][:700]
    assert "$Check.Arguments" in check
    assert "$Check.WindowStyle -ne 1" in check
    assert "$Check.IconLocation.StartsWith($InstalledExe" in check


def test_registry_hiding_values_removed_and_read_back_exact():
    src = _read(INSTALL)
    for name in ("SystemComponent", "ParentKeyName",
                 "ReleaseType", "WindowsInstaller",
                 "ModifyPath", "RepairPath"):
        assert f'"{name}"' in src, name
    assert "Remove-ItemProperty -Path $UninstallKey" in src
    # Removal happens before the values are written/read back.
    assert src.index("Remove-ItemProperty") < src.index(
        "$Registered = Get-ItemProperty")
    # P51B113-D: window widened - Comments + stale-absence
    # checks joined the read-back condition.
    readback = src.split("$Registered = Get-ItemProperty", 1)[1][:1700]
    assert "$Registered.UninstallString -ne $Values.UninstallString" in readback
    assert ("$Registered.QuietUninstallString -ne "
            "$Values.QuietUninstallString") in readback
    assert "$Registered.NoModify -ne 1" in readback
    assert "$Registered.EstimatedSize -ne $SizeKb" in readback
    assert '"SystemComponent")' in readback
    assert "could not be registered in Windows Settings" in src


def test_partial_copied_data_removed_so_rerun_recopies():
    src = _read(INSTALL)
    # Recorded before Copy-Item, so a mid-copy death knows the
    # partial target in the install folder.
    record = src.index("$script:CopiedDataItems += $_.Name")
    copy = src.index("Copy-Item -LiteralPath $_.FullName", record)
    assert record < copy
    catch = src.split("} catch {\n        $CopyError", 1)[1][:1600]
    assert "foreach ($Item in @($script:CopiedDataItems))" in catch
    assert "Remove-TreeItem $Partial" in catch
    assert "incomplete copy will be kept as your data" in catch
    # Moved-aside (installed) data is restored, not removed:
    # the cleanup list is only this run's copied-in items.
    assert catch.index("Remove-TreeItem $Partial") < catch.index(
        "foreach ($Item in $MovedAside)")
    # Short-arrival (size proof) removes the incomplete copy
    # before failing, with the re-run advice.
    short = src.split("if ($FromBytes -ne $ToBytes)", 1)[1][:900]
    assert "Remove-TreeItem $ToPath" in short
    assert "incomplete copy was removed" in short
    assert "Run this installer again to copy it" in short


def test_done_messages_only_promise_what_was_made():
    src = _read(INSTALL)
    done = src.split("Done. Sangam is installed", 1)[1][:700]
    assert "if ($DesktopDir)" in done
    assert done.index("if ($DesktopDir)") < done.index(
        "Open it from the Desktop shortcut")
    assert "Open it from the Start menu, or press the Windows" in done
    bat = _read(INSTALL_BAT)
    assert "new Desktop / Start menu shortcut" not in bat
    assert "whether a Desktop shortcut was made" in bat
    ubat = _read(UNINSTALL_BAT)
    assert "echo Done. Sangam is uninstalled" not in ubat
    assert "exactly what was removed" in ubat


def test_uninstaller_temp_falls_back_instead_of_failing():
    src = _read(UNINSTALL)
    assert '@("LOCALAPPDATA", "APPDATA", "TEMP")' not in src
    assert "[System.IO.Path]::GetTempPath()" in src
    assert "Join-Path $env:TEMP" not in src
    assert '$TempBase = Join-Path $env:LOCALAPPDATA "Temp"' in src
    assert '$LogPath = Join-Path $TempBase "sangam-uninstall.log"' in src
    bat = _read(UNINSTALL_BAT)
    assert r'set "TEMP=%LOCALAPPDATA%\Temp"' in bat
    # Fallback is set before the self-copy decision.
    assert bat.index(r"%LOCALAPPDATA%\Temp") < bat.index(
        "TEMP_UNINSTALL=")


def test_remove_data_deletes_data_last_and_failure_is_honest():
    src = _read(UNINSTALL)
    program_pass = src.index(
        "if ($DataItems -contains $Child.Name) { continue }")
    leftover = src.index("some program files could not be removed")
    data_pass = src.index("foreach ($Item in $DataPresent)", leftover)
    assert program_pass < leftover < data_pass
    assert "so your data was not deleted" in src
    # DataDeleted is set before each removal (a locked file
    # halfway through the tree still means partial deletion),
    # for both the install folder and the set-aside copy.
    for removal in ("Remove-TreeItem (Join-Path $InstallDir $Item)",
                    "Remove-TreeItem (Join-Path $PreserveDir $Item)"):
        at = src.index(removal)
        assert "$script:DataDeleted = $true" in src[at - 400:at], removal
    catch = src.rsplit("UNINSTALL FAILED:", 1)[1]
    assert "if ($script:DataDeleted)" in catch
    assert 'Stage -like "*your data*"' not in src


def test_uninstall_done_admits_warning_leftovers():
    src = _read(UNINSTALL)
    assert src.count("$script:WarningsLeft += 1") >= 3
    done = src.split('Write-Log ""\n    if ($script:WarningsLeft', 1)
    assert len(done) == 2
    assert "something was left for you" in done[1][:400]


def test_programs_parent_shape_refused_before_copy():
    src = _read(INSTALL)
    assert '$ProgramsDir = Join-Path $env:LOCALAPPDATA "Programs"' in src
    assert "The Programs folder path $ProgramsDir is a file" in src
    assert "The Programs folder $ProgramsDir is a link or junction" in src
    # Preflight: before the copy stage begins.
    assert src.index("$ProgramsDir") < src.index(
        '$script:Stage = "while copying the program files"')


def test_install_log_temp_candidate_falls_back():
    src = _read(INSTALL)
    save_log = src.split("function Save-Log", 1)[1] \
        .split("function Fail", 1)[0]
    assert "[System.IO.Path]::GetTempPath()" in save_log
    assert "$Candidates += $env:TEMP" not in save_log
    assert 'Join-Path $env:LOCALAPPDATA "Temp"' in save_log


def test_scripts_stay_ascii_crlf_and_ps51_clean():
    for rel in (INSTALL, UNINSTALL, INSTALL_BAT, UNINSTALL_BAT):
        raw = (ROOT / rel).read_bytes()
        assert all(b < 128 for b in raw), rel
        assert b"\n" not in raw.replace(b"\r\n", b""), rel
    for rel in (INSTALL, UNINSTALL):
        src = _read(rel)
        for token in ("??", "?.", "&&", "||", "Tee-Object",
                      "-Parallel", "utf8NoBOM"):
            assert token not in src, (rel, token)
