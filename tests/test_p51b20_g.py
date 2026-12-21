"""P51 batch 20 G: Windows per-user install + Search contract tests.

The installer/uninstaller are PowerShell + batch and can only truly
run on Windows, which this Linux machine is not. These tests pin
the contract the scripts must keep, so a careless edit cannot
silently break the owner's requirements:

- per-user install into %LOCALAPPDATA%\\Programs\\Sangam, NO admin
  (no HKLM, no Program Files, no elevation anywhere);
- Desktop + Start menu shortcuts (the Start menu shortcut is what
  makes Windows Search find "Sangam"), icon from Sangam.exe;
- HKCU uninstall registration so Sangam shows in Settings -> Apps;
- data-preserving update AND uninstall: SangamData and .env are
  never overwritten/deleted unless the user explicitly opts in
  (-RemoveData / typing YES);
- plain double-click behaviour: window pauses, a log file is
  written, failures say so and exit non-zero;
- the desktop README stays honest that this is Windows-unproven.

These tests deliberately never claim the scripts were run on
Windows. That proof is the owner's laptop run.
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
ALL_SCRIPTS = INSTALL_PS1 + UNINSTALL_PS1 + INSTALL_BAT + UNINSTALL_BAT


# --- per-user, no admin -------------------------------------------------

def test_install_dir_is_per_user_localappdata_programs():
    assert r'Join-Path $env:LOCALAPPDATA "Programs\Sangam"' in INSTALL_PS1
    assert r'Join-Path $env:LOCALAPPDATA "Programs\Sangam"' in UNINSTALL_PS1


def test_no_admin_anywhere():
    # HKLM read-only EdgeUpdate probe (P51B78-D) is allowed;
    # writes/admin below stay forbidden.
    for forbidden in ("Program Files", "RunAs", "Verb runas",
                      "Start-Process -Verb", "net session", "whoami /groups"):
        assert forbidden not in ALL_SCRIPTS, f"admin-ism crept in: {forbidden}"


def test_registry_is_hkcu_uninstall_key_only():
    key = r"HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Sangam"
    assert key in INSTALL_PS1
    assert key in UNINSTALL_PS1
    # Only HKCU uninstall write + read-only EdgeUpdate probe.
    assert not re.search(r"HK(CR|U|CC):", ALL_SCRIPTS)
    assert ALL_SCRIPTS.count("HKLM:") == 1
    assert "Get-ItemProperty -LiteralPath \"$Hive\\$Prefix\\$Guid\"" in INSTALL_PS1
    assert not re.search(r"(Set|New|Remove)-ItemProperty[^\n]*HKLM", ALL_SCRIPTS)


# --- shortcuts / Windows Search ------------------------------------------

def test_start_menu_and_desktop_shortcuts_created():
    assert r"Microsoft\Windows\Start Menu\Programs" in INSTALL_PS1
    assert '"Sangam.lnk"' in INSTALL_PS1
    assert 'GetFolderPath("Desktop")' in INSTALL_PS1
    assert "CreateShortcut" in INSTALL_PS1
    # Target, working dir and icon all point at the installed exe,
    # so Search/Start/Desktop open the installed app with its logo.
    assert "$Shortcut.TargetPath = $InstalledExe" in INSTALL_PS1
    assert "$Shortcut.WorkingDirectory = $InstallDir" in INSTALL_PS1
    assert '$Shortcut.IconLocation = "$InstalledExe,0"' in INSTALL_PS1


def test_uninstall_removes_both_shortcuts():
    assert r"Start Menu\Programs\Sangam.lnk" in UNINSTALL_PS1
    assert "Desktop" in UNINSTALL_PS1 and "Sangam.lnk" in UNINSTALL_PS1


# --- Settings -> Apps registration ----------------------------------------

def test_uninstall_registration_values():
    for value in ("DisplayName", "DisplayVersion", "Publisher",
                  "InstallLocation", "DisplayIcon", "UninstallString",
                  "QuietUninstallString", "NoModify", "NoRepair",
                  "EstimatedSize"):
        assert value in INSTALL_PS1, f"missing registry value {value}"
    assert 'DisplayName          = "Sangam"' in INSTALL_PS1
    # UninstallString runs the uninstaller that travels with the
    # install, so Settings -> Apps works after the source is gone.
    assert "uninstall-sangam.ps1" in INSTALL_PS1
    # -LiteralPath since batch 21: paths with [brackets] are literal.
    assert 'Copy-Item -LiteralPath $From -Destination (Join-Path $InstallDir $Name)' in INSTALL_PS1


def test_version_comes_from_app_version_when_available():
    assert "APP_VERSION" in INSTALL_PS1
    assert "mainfiles\\backend\\config.py" in INSTALL_PS1


# --- data preservation ------------------------------------------------------

def test_data_pair_is_named_and_preserved_on_update():
    assert '$DataItems = @("SangamData", ".env")' in INSTALL_PS1
    assert '$DataItems = @("SangamData", ".env")' in UNINSTALL_PS1
    # Update moves data aside before clearing program files and
    # restores it after; an interrupted earlier install is healed.
    assert ".sangam-preserved" in INSTALL_PS1
    assert "Move-Item -LiteralPath $Existing" in INSTALL_PS1
    assert "interrupted" in INSTALL_PS1
    # Source (portable) data is copied in only when the install has
    # none - first install migrates, updates never overwrite.
    assert "$MovedAside -notcontains $_.Name" in INSTALL_PS1


def test_uninstall_keeps_data_by_default():
    # Default path filters data OUT of what gets removed.
    assert "$DataItems -notcontains $_.Name" in UNINSTALL_PS1
    # Deleting data needs an explicit opt-in: switch or typed YES.
    assert "[switch]$RemoveData" in UNINSTALL_PS1
    assert '$Answer -eq "YES"' in UNINSTALL_PS1
    assert "Keeping your data" in UNINSTALL_PS1
    # Quiet mode alone never deletes data.
    assert "keeps data unless" in UNINSTALL_PS1


def test_running_sangam_blocks_install_and_uninstall():
    for script in (INSTALL_PS1, UNINSTALL_PS1):
        assert 'Get-Process -Name "Sangam"' in script
        assert "Close the Sangam window" in script


def test_uninstaller_survives_deleting_its_own_folder():
    # Self-copy to %TEMP% before removing the install folder.
    # Batch 22: a fresh GUID temp folder per run, so a second
    # uninstall cannot overwrite the running copy.
    assert 'Join-Path $TempDir "uninstall-sangam.ps1"' in UNINSTALL_PS1
    assert "[Guid]::NewGuid()" in UNINSTALL_PS1
    assert "[switch]$FromTemp" in UNINSTALL_PS1


# --- plain double-click behaviour: log + pause + honest failure -----------

def test_installer_finds_built_app_or_fails_plainly():
    assert r"dist\Sangam" in INSTALL_PS1
    assert "build-desktop.bat" in INSTALL_PS1  # tells user the fix
    assert "INSTALL FAILED" in INSTALL_PS1
    assert "exit 1" in INSTALL_PS1
    assert "exit 0" in INSTALL_PS1


def test_logs_and_pause_in_both_scripts():
    assert "install.log" in INSTALL_PS1
    assert "sangam-uninstall.log" in UNINSTALL_PS1
    for script in (INSTALL_PS1, UNINSTALL_PS1):
        assert "Wait-BeforeClose" in script
        assert "SANGAM_INSTALL_NO_PAUSE" in script
        assert "Press Enter to close this window" in script


def test_bat_wrappers_pause_propagate_and_bypass_policy():
    for bat, ps1 in ((INSTALL_BAT, "install-sangam.ps1"),
                     (UNINSTALL_BAT, "uninstall-sangam.ps1")):
        assert f'-File "%~dp0{ps1}"' in bat
        assert "-ExecutionPolicy Bypass" in bat
        assert "pause" in bat
        assert "exit /b %RC%" in bat
        # Batch 22: full System32 powershell.exe path, not PATH.
        assert r"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" in bat


def test_scripts_are_ascii_and_crlf_pinned():
    # Windows PowerShell 5.1 misreads BOM-less UTF-8; keep scripts
    # pure ASCII (plain hyphens, no smart quotes/arrows).
    for name in ("install-sangam.ps1", "uninstall-sangam.ps1",
                 "install-sangam.bat", "uninstall-sangam.bat"):
        raw = (_INSTALL / name).read_bytes()
        raw.decode("ascii")  # raises on any non-ASCII byte
    attrs = (_ROOT / ".gitattributes").read_text(encoding="utf-8")
    assert "*.bat text eol=crlf" in attrs
    assert "*.ps1 text eol=crlf" in attrs


# --- README honesty ---------------------------------------------------------

def test_readme_documents_install_and_stays_honest():
    assert r"desktop\install\install-sangam.bat" in README
    assert r"%LOCALAPPDATA%\Programs\Sangam" in README
    assert "Windows Search" in README
    assert "Settings → Apps" in README
    assert "no admin" in README.lower()
    # Not proved on Windows yet - the README must keep saying so
    # until the owner's laptop run proves it.
    assert "Windows-unproven" in README
    assert "not yet been run on a" in README
    # The stale batch-19 "being built" wording is gone.
    assert "being built (Phase 51" not in README
