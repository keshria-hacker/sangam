"""Windows PowerShell 5.1 compatibility pins for desktop scripts.

Owner build failed 2026-12-21: ``Tee-Object -LiteralPath $Log
-Append`` throws AmbiguousParameterSet on PowerShell 5.1 (the
-LiteralPath parameter set has no -Append). Step output must be
shown and appended with Add-Content -LiteralPath instead, which
also keeps [bracket] folder paths literal.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_no_tee_object_in_any_desktop_script():
    for ps1 in (ROOT / "desktop").rglob("*.ps1"):
        src = ps1.read_text(encoding="utf-8")
        assert "Tee-Object" not in src, ps1


def test_invoke_step_appends_literal_and_shows_output():
    src = (ROOT / "desktop/build-desktop.ps1").read_text(encoding="utf-8")
    step = src.split("function Invoke-Step", 1)[1].split("\n}", 1)[0]
    assert "Write-Host $Line" in step
    # P51B114-D: step lines go through Add-LogLine, which owns
    # the Add-Content -LiteralPath append (and admits it in
    # plain words if the log stops being writable).
    assert "Add-LogLine $Line" in step
    helper = src.split("function Add-LogLine", 1)[1].split("\n}", 1)[0]
    assert "Add-Content -LiteralPath $Log -Value $Line" in helper
    assert "$LASTEXITCODE" in step
