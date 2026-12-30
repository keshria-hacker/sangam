"""P51B119-D: installer/Search/uninstall data-keep plain truth.

Re-probed before fixing (static probe 0/13, no PowerShell/cmd
on this machine; owner laptop is the Windows proof):

- Other files a person left in the set-aside folder
  (.sangam-preserved) were silently deleted by the installer
  on restore, on success and on copy failure, although the
  uninstaller explicitly keeps and names them as not Sangam
  data. The copy-failure message also claimed data could not
  be put back when only such other files remained.
- A pinned taskbar shortcut pointing at the installed Sangam
  survived uninstall broken while Done said uninstalled, and
  on update kept stale arguments/hotkey/minimized/hidden
  state the Start menu shortcut had repaired.
- With no Desktop folder from Windows, uninstall skipped the
  Desktop shortcut silently and still claimed a clean Done.
- The data question said a set-aside copy was "also" there
  even when it was the only data, and kept data with a wrong
  shape (file named SangamData, folder named .env, a link)
  was promised to work again on reinstall, which the
  installer refuses.
- Shortcut read-back proved not-Hidden but not not-System;
  truncated replaced/leftover lists hid how many more files
  there were; the .bat failure text gave no plain guidance
  for an option missing its value or given twice (raw
  binder errors the .ps1 cannot intercept).
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INSTALL = "desktop/install/install-sangam.ps1"
UNINSTALL = "desktop/install/uninstall-sangam.ps1"
INSTALL_BAT = "desktop/install/install-sangam.bat"
UNINSTALL_BAT = "desktop/install/uninstall-sangam.bat"
PINNED = ("Microsoft\\Internet Explorer\\Quick Launch\\"
          "User Pinned\\TaskBar\\Sangam.lnk")


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def test_installer_never_deletes_other_files_in_set_aside_folder():
    src = _read(INSTALL)
    helper = src[src.index("function Clear-PreserveDir"):]
    helper = helper[:helper.index("function Get-RunningSangamIn")]
    # Removed only when empty; otherwise kept and named.
    assert "Count -eq 0" in helper
    assert "Remove-TreeItem $PreserveDir" in helper
    assert "other files were left in $PreserveDir" in helper
    assert "they are not Sangam data, so they were not deleted" in helper
    # No unconditional removal of the set-aside folder remains
    # outside the helper.
    outside = src.replace(helper, "")
    assert "Remove-TreeItem $PreserveDir" not in outside
    # Restore, copy-failure and success paths all go through it.
    assert src.count("Clear-PreserveDir") >= 4  # def + 3 calls


def test_copy_failure_names_only_data_still_set_aside():
    src = _read(INSTALL)
    block = src[src.index("$StillAside = @($DataItems"):]
    block = block[:block.index('Fail "copying the program files failed')]
    assert "your data could not be put back" in block
    assert "$($StillAside -join ' and ')" in block
    assert "move SangamData and .env" not in block
    # Only other files left: kept with their own warning, not
    # the false data-not-put-back claim.
    assert "Clear-PreserveDir" in block


def test_pinned_taskbar_shortcut_repaired_only_if_installed():
    src = _read(INSTALL)
    block = src[src.index("$PinnedShortcut = Join-Path $env:APPDATA"):]
    block = block[:block.index("# --- Register in Settings")]
    assert PINNED in block
    # Never created here, and only repaired when it already
    # points at the installed exe (another copy is left alone).
    assert "Test-Path -LiteralPath $PinnedShortcut" in block
    assert "$Pinned.TargetPath -eq $InstalledExe" in block
    for field in ('$Pinned.Arguments = ""', '$Pinned.Hotkey = ""',
                  "$Pinned.WindowStyle = 1",
                  "$Pinned.WorkingDirectory = $InstallDir",
                  '$Pinned.IconLocation = "$InstalledExe,0"'):
        assert field in block, field
    assert "Pinned taskbar shortcut repaired" in block
    # Failure is a warning: Search/Start menu already work.
    assert "WARNING: the pinned taskbar shortcut could not be repaired" in block
    assert "Fail " not in block


def test_uninstall_removes_pinned_shortcut_of_installed_copy():
    src = _read(UNINSTALL)
    block = src[src.index("$PinnedShortcut = Join-Path $env:APPDATA"):]
    block = block[:block.index("if (Test-Path $UninstallKey)")]
    assert PINNED in block
    # Only a pin into the install folder goes; another copy's
    # pin is kept and named, an unreadable one is a warning
    # Done must admit.
    assert "Test-WithinDir $PinnedTarget $InstallDir" in block
    assert "Removed the pinned taskbar shortcut" in block
    assert "Kept the pinned taskbar shortcut" in block
    assert "another copy of Sangam" in block
    assert block.count("$script:WarningsLeft += 1") >= 3
    # Before the Settings entry goes, with the other shortcuts.
    assert src.index("$PinnedShortcut = Join-Path") < src.index(
        "Removed the Settings -> Apps entry")


def test_uninstall_unknown_desktop_folder_is_admitted():
    src = _read(UNINSTALL)
    block = src[src.index("if (-not $DesktopShortcut) {"):]
    block = block[:block.index("$PinnedShortcut = Join-Path")]
    assert "$script:WarningsLeft += 1" in block
    assert "Desktop shortcut could not be checked or removed" in block
    assert "delete it yourself" in block


def test_data_question_and_kept_shape_wording_are_truthful():
    src = _read(UNINSTALL)
    # "also" only when install-folder data is there too.
    assert "interrupted install is also in:" in src
    assert "interrupted install is in:" in src
    question = src[src.index("Your Sangam data (chats"):]
    question = question[:question.index("Delete your data too?")]
    assert question.index("if ($DataPresent.Count -gt 0)") < \
        question.index("is also in:")
    # Wrong-shape kept data is not promised a working restore.
    assert "$DataShapesOk = $true" in src
    assert 'if ($Item -eq "SangamData" -and -not $ShapeItem.PSIsContainer)' in src
    assert 'if ($Item -eq ".env" -and $ShapeItem.PSIsContainer)' in src
    assert src.count("if ($DataShapesOk) {") >= 2
    assert src.count("some kept data has the wrong shape") >= 2
    assert "reinstalling will refuse it" in src


def test_shortcut_readback_proves_not_system_either():
    src = _read(INSTALL)
    check = src[src.index("$Check = $Shell.CreateShortcut"):]
    check = check[:check.index("if (-not $ShortcutOk)")]
    assert "[System.IO.FileAttributes]::Hidden" in check
    assert "[System.IO.FileAttributes]::System" in check


def test_truncated_file_lists_say_how_many_more():
    ins, un = _read(INSTALL), _read(UNINSTALL)
    assert "$ReplacedAll" in ins
    assert "and $($ReplacedAll.Count - $Replaced.Count) more" in ins
    assert "($Names; $($Leftovers.Count) in all)" in ins
    assert "($Names; $($Leftovers.Count) in all)" in un


def test_bat_failure_text_covers_missing_value_and_duplicates():
    ibat, ubat = _read(INSTALL_BAT), _read(UNINSTALL_BAT)
    assert "need their value after them" in ibat
    assert "option can be given only once" in ibat
    assert "option can be given only once" in ubat
    for bat in (ibat, ubat):
        assert "Read the message above first" in bat
        assert "check its spelling" in bat


def test_readme_install_section_matches():
    readme = _read("desktop/README.md")
    assert "pinned taskbar shortcut" in readme
    assert "a pin pointing at" in readme
    assert "never deleted by installing or" in readme


def test_install_scripts_ascii_crlf():
    for rel in (INSTALL, UNINSTALL, INSTALL_BAT, UNINSTALL_BAT):
        raw = (ROOT / rel).read_bytes()
        assert all(b < 128 for b in raw), rel
        assert raw.count(b"\n") == raw.count(b"\r\n"), rel
