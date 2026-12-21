"""P51B85-D: PowerShell 5.1 compat audit of every script.

Windows PowerShell 5.1 facts these pins protect:
- A BOM-less .ps1 is decoded as ANSI, so non-ASCII bytes are
  mojibake at best. Every shipped .ps1/.bat is plain ASCII.
- A native command's non-zero exit does NOT stop the script
  (even with $ErrorActionPreference = "Stop"), so any script
  that does not check $LASTEXITCODE reports false success.
  scripts/quality.ps1 checked nothing and always printed
  "All quality checks passed".
- Get-ChildItem -Recurse and Remove-Item -Recurse follow
  junctions; the installer/build scans and removals walk by
  hand and never follow a reparse point.
- -Path reads [brackets] in a user folder as a wildcard;
  file operations use -LiteralPath.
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


def test_every_script_is_plain_ascii_and_crlf():
    for rel in PS1 + BAT:
        raw = (ROOT / rel).read_bytes()
        assert all(byte < 128 for byte in raw), rel
        assert b"\r\n" in raw, rel
        assert raw.count(b"\n") == raw.count(b"\r\n"), rel


def test_no_ps7_only_syntax_in_any_ps1():
    for rel in PS1:
        src = _read(rel)
        for token in ("??", "?.", "&&", "||", "-Parallel",
                      "Tee-Object", "Join-String", "Get-Error"):
            assert token not in src, (rel, token)


def test_quality_ps1_checks_every_native_exit_code():
    src = _read("scripts/quality.ps1")
    assert "$LASTEXITCODE -ne 0" in src
    assert "$global:LASTEXITCODE = 1" in src
    assert "QUALITY CHECKS FAILED" in src
    assert "exit 1" in src
    # The success line is reachable only with zero failures.
    assert src.index("$script:Failures.Count -gt 0") < src.index(
        'Write-Host "All quality checks passed!')
    assert "Set-Location -LiteralPath" in src
    assert "Get-ChildItem -LiteralPath" in src
    assert "-Recurse" not in src.replace(
        "# Get-ChildItem -Recurse follows junctions", "")
    # node missing is a failure, never a silent skip.
    assert "node was not found" in src


def test_build_finds_python_via_py_launcher_not_store_stub():
    src = _read("desktop/build-desktop.ps1")
    assert '@{ File = "py"; Prefix = @("-3.12") }' in src
    assert '@{ File = "py"; Prefix = @("-3.11") }' in src
    assert "WindowsApps" in src
    assert "Microsoft Store stub (ignored)" in src
    # The venv is created with the discovered interpreter.
    assert "$PythonFile ($PythonPrefix +" in src
    assert '"python" @("-m", "venv"' not in src


def test_build_pip_upgrade_is_optional_offline():
    src = _read("desktop/build-desktop.ps1")
    assert "-AllowFailure" in src
    pip_line = next(line for line in src.splitlines()
                    if '"--upgrade", "pip"' in line)
    assert "-AllowFailure" in pip_line
    sh = _read("desktop/build-desktop.sh")
    assert "pip install --upgrade pip ||" in sh


def test_build_never_deletes_through_a_junction():
    src = _read("desktop/build-desktop.ps1")
    assert "function Remove-TreeItem" in src
    assert "function Find-ReparsePoint" in src
    assert "Remove-TreeItem $DistDir" in src
    assert "Remove-Item -LiteralPath $DistDir -Recurse" not in src
    assert "contains a link or junction" in src


def test_build_smoke_check_caches_process_handle():
    src = _read("desktop/build-desktop.ps1")
    assert "$null = $Smoke.Handle" in src
    assert src.index("$null = $Smoke.Handle") < src.index(
        "$Smoke.WaitForExit")


def test_build_bat_uses_systemroot_powershell_like_installer():
    src = _read("desktop/build-desktop.bat")
    assert r"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" in src
    assert "where powershell" not in src
    for rel in ("desktop/install/install-sangam.bat",
                "desktop/install/uninstall-sangam.bat"):
        assert r"%SystemRoot%\System32\WindowsPowerShell" in _read(rel)


def test_installer_scan_and_webview2_probe_never_follow_or_glob():
    src = _read("desktop/install/install-sangam.ps1")
    assert "function Get-TreeEntries" in src
    assert "@(Get-TreeEntries $SourceDir)" in src
    assert "Get-ChildItem -LiteralPath $SourceDir -Recurse" not in src
    assert "Get-ChildItem -Path $Pattern" not in src
    assert "EdgeWebView\\Application" in src
    assert "Get-ChildItem -LiteralPath $AppDir" in src


def test_linux_build_smoke_checks_the_built_app():
    sh = _read("desktop/build-desktop.sh")
    assert "dist/Sangam/Sangam --check" in sh
    assert "command -v python3" in sh


def test_readme_says_py_launcher_first():
    readme = _read("desktop/README.md")
    assert "`py` launcher first" in readme
    assert "Microsoft Store" in readme
