"""P51B113-D: installer/uninstaller/second-launch plain states.

Probed before fixing (static probe 0/15, no PowerShell/cmd on
this machine; owner laptop is the Windows proof):

- A typo'd option (-Quite) or stray word died in PowerShell's
  raw parameter binder before any plain sentence; a stray
  positional word silently bound to -SourceDir (installer) or
  could bind to a switch (uninstaller). The .bat failure text
  then claimed the message above said exactly what happened
  to your data / the exact error was in the log - both false
  for a binder error (no log is even written; an old one sits
  there stale).
- A reused Sangam.lnk with Hidden/System attributes stayed
  invisible after Save: Done promised a Desktop/Start menu
  shortcut nobody could see. Hotkey/Description were cleared/
  set but never read back.
- Stale registry values beyond the B101 six (foreign
  HelpLink/URLInfoAbout, old Version/MajorVersion fields...)
  survived, and read-back proved absence of only two of the
  removed names; Comments was never read back.
- A Desktop shortcut that could not be saved/read back failed
  the WHOLE install before registration, although an unusable
  Desktop folder is only a warning (Desktop is optional).
- Uninstaller claimed "Removed the program and your data"
  when no data was there, and named the SangamData + .env
  pair when only one existed. Installer Done said data
  "lives in" SangamData on a fresh install where neither
  exists until first open.
- A second launch waiting on the first window said "Still
  starting... first start", and the startup log never said a
  second launch had attached instead of starting a backend.
"""
from pathlib import Path

from desktop import shell

ROOT = Path(__file__).resolve().parents[1]
INSTALL = "desktop/install/install-sangam.ps1"
UNINSTALL = "desktop/install/uninstall-sangam.ps1"
INSTALL_BAT = "desktop/install/install-sangam.bat"
UNINSTALL_BAT = "desktop/install/uninstall-sangam.bat"


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def test_unknown_option_refused_plainly_before_anything_changes():
    for rel, options in ((INSTALL, "-SourceDir"), (UNINSTALL, "-RemoveData")):
        src = _read(rel)
        assert "[CmdletBinding(PositionalBinding = $false)]" in src
        assert "ValueFromRemainingArguments = $true" in src
        assert "[string[]]$UnexpectedArguments" in src
        # P51B121-D: typed values are no longer echoed; the
        # options guidance follows the refusal either way.
        assert "does not understand$WhatArguments" in src
        assert options in src.split("does not understand$WhatArguments")[1][:300]
        # Common parameters must not weaken Stop-everywhere.
        assert '$ErrorActionPreference = "Stop"' in src
        assert '$DebugPreference = "SilentlyContinue"' in src
    ins, un = _read(INSTALL), _read(UNINSTALL)
    assert "Nothing was installed." in ins
    assert ins.index("UnexpectedArguments -and") < ins.index(
        "Enter-InstallerLock\n    Write-Log")
    assert "Nothing was removed." in un
    # Before the temp self-copy and before the lock/removal.
    assert un.index("UnexpectedArguments -and") < un.index(
        "Copy itself to %TEMP%")
    assert un.index("UnexpectedArguments -and") < un.index(
        "Enter-InstallerLock\n    Write-Log")


def test_bat_failure_text_makes_no_false_log_or_data_claim():
    ibat, ubat = _read(INSTALL_BAT), _read(UNINSTALL_BAT)
    assert "exactly what happened to your data" not in ibat
    assert "The exact error is in" not in ubat
    for bat in (ibat, ubat):
        assert "Read the message above first" in bat
        assert "check its spelling" in bat
    assert "If install.log was saved" in ibat
    assert "If sangam-uninstall.log was saved" in ubat


def test_shortcut_made_visible_and_fully_read_back():
    src = _read(INSTALL)
    loop = src[src.index("foreach ($ShortcutPath in $ShortcutPaths)"):]
    loop = loop[:loop.index("# --- Register in Settings")]
    for attr in ("ReadOnly", "Hidden", "System"):
        assert f"[System.IO.FileAttributes]::{attr}" in loop
    # Cleared before Save and re-cleared/proved after it.
    assert loop.index("Hidden") < loop.index("$Shortcut.Save()")
    check = loop[loop.index("$Check = $Shell.CreateShortcut"):]
    assert "$Check.Hotkey" in check
    assert "$Check.Description -ne" in check
    assert "[System.IO.FileAttributes]::Hidden" in check


def test_desktop_shortcut_failure_is_warning_not_failed_install():
    src = _read(INSTALL)
    loop = src[src.index("foreach ($ShortcutPath in $ShortcutPaths)"):]
    loop = loop[:loop.index("# --- Register in Settings")]
    assert "$IsDesktopShortcut" in loop
    assert "WARNING: the Desktop shortcut could not be made" in loop
    assert "WARNING: the Desktop shortcut does not point" in loop
    # Warning path clears the promise and continues to
    # registration; only the Start menu shortcut can Fail.
    assert loop.count('$DesktopDir = ""') >= 2
    assert "could not be saved" in loop  # Start menu still fails plainly
    done = src[src.index('Write-Log "Done. Sangam is installed'):]
    assert "if ($DesktopDir)" in done


def test_registry_stale_values_one_list_removed_and_proved_gone():
    src = _read(INSTALL)
    stale = src[src.index("$StaleNames = @("):]
    stale = stale[:stale.index("foreach ($StaleName in $StaleNames)")]
    for name in ("SystemComponent", "ParentKeyName", "ReleaseType",
                 "WindowsInstaller", "ModifyPath", "RepairPath",
                 "URLInfoAbout", "HelpLink", "Readme", "Contact",
                 "InstallSource", "Version", "MajorVersion",
                 "MinorVersion", "Language"):
        assert f'"{name}"' in stale, name
    readback = src[src.index("$Registered = Get-ItemProperty"):]
    assert "$Registered.Comments -ne $Values.Comments" in readback
    assert "$StaleNames | Where-Object" in readback
    assert "PSObject.Properties.Name -contains $_" in readback


def test_data_wording_names_only_what_was_really_there():
    un = _read(UNINSTALL)
    assert "no Sangam data was there to delete" in un
    assert "$RemovedChildren -gt 0 -and $DataPresent.Count -gt 0" in un
    assert un.count("$DataPresent -join ' and '") >= 2
    assert "(SangamData and .env - reinstall" not in un
    ins = _read(INSTALL)
    assert "Your data will live in" in ins
    assert "after you first open Sangam" in ins
    assert "$DataThere.Count -eq $DataItems.Count" in ins


def test_second_launch_wait_wording_and_log_are_truthful():
    class Proc:
        def poll(self):
            return None

    def run(attached):
        tick = [0.0]

        def clock():
            tick[0] += 30.0
            return tick[0]

        progress = []
        status = shell.wait_for_backend(
            8001, Proc(), timeout_s=100, ready_fn=lambda _p: False,
            sleep_fn=lambda _s: None, clock=clock,
            progress_fn=progress.append, attached=attached)
        assert status == "timeout"
        return progress

    attached = run(True)
    assert attached and all("other Sangam window" in p for p in attached)
    assert all("first start" not in p for p in attached)
    owner = run(False)
    assert owner and all("first start" in p for p in owner)
    src = (ROOT / "desktop/shell.py").read_text(encoding="utf-8")
    assert "second launch found already-running backend" in src
    assert "no second backend started" in src
    assert "attached=attached" in src
    # Second click focuses the existing window first; the attached
    # window is only the no-ack fallback.
    assert "request_focus(state_dir)" in src
    assert "second launch focused the existing window" in src


def test_install_scripts_ascii_crlf():
    for rel in (INSTALL, UNINSTALL, INSTALL_BAT, UNINSTALL_BAT):
        raw = (ROOT / rel).read_bytes()
        assert all(b < 128 for b in raw), rel
        assert raw.count(b"\n") == raw.count(b"\r\n"), rel
