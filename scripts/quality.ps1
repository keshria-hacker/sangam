<#
.SYNOPSIS
    Quality checks for Sangam - run before commit
.DESCRIPTION
    Runs Ruff, MyPy, Bandit, browser script syntax checks, and
    the test suite. Every step's exit code is checked: Windows
    PowerShell 5.1 does not stop on a native command's non-zero
    exit code (not even with $ErrorActionPreference = "Stop"),
    so the old version printed "All quality checks passed" even
    when Ruff, MyPy, Bandit, node or pytest had failed. This
    file is plain ASCII on purpose: PowerShell 5.1 reads a .ps1
    without a BOM as ANSI, so emoji/box characters turned into
    mojibake (and could break parsing on some code pages).
.EXAMPLE
    .\scripts\quality.ps1
#>

param()

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $ProjectRoot

$Backend = Join-Path $ProjectRoot "mainfiles\backend"
$FrontendJs = Join-Path $ProjectRoot "mainfiles\frontend\js"
$script:Failures = @()

function Invoke-Checked([string]$Name, [string]$File,
                        [string[]]$Arguments) {
    Write-Host ""
    Write-Host "== $Name ==" -ForegroundColor Yellow
    # Preset: if the command cannot even start, the exit code
    # left over from an earlier step must not pass this one.
    $global:LASTEXITCODE = 1
    try {
        & $File @Arguments
    } catch {
        Write-Host "FAILED: $Name could not start: $($_.Exception.Message)" -ForegroundColor Red
        $script:Failures += $Name
        return
    }
    if ($LASTEXITCODE -ne 0) {
        Write-Host "FAILED: $Name (exit code $LASTEXITCODE)" -ForegroundColor Red
        $script:Failures += $Name
    }
}

Write-Host "Running quality checks..." -ForegroundColor Cyan

$UseUv = (Get-Command uv -ErrorAction SilentlyContinue) -ne $null
if ($UseUv) {
    $RunnerFile = "uv"
    $RunnerPrefix = @("run")
} else {
    # python -m <tool>: works when the venv is not activated
    # and the tool scripts are not on PATH. But the bare
    # 'python' can be the Microsoft Store stub, which opens
    # the Store and exits 0 - every step then "passed" without
    # running anything. Refuse it plainly, like the build does.
    $PythonCommand = Get-Command python -ErrorAction SilentlyContinue
    if (-not $PythonCommand -or
        $PythonCommand.Source -like "*\WindowsApps\*") {
        Write-Host "FAILED: Python was not found (or only the Microsoft Store stub is present), so no quality checks were run. Install Python 3.12 from python.org, tick 'Add python.exe to PATH', then run this again." -ForegroundColor Red
        exit 1
    }
    $RunnerFile = "python"
    $RunnerPrefix = @("-m")
}

# --- Backend ---------------------------------------------------
Invoke-Checked "Backend: Ruff lint" $RunnerFile `
    ($RunnerPrefix + @("ruff", "check", $Backend, "--output-format=github"))
Invoke-Checked "Backend: Ruff format" $RunnerFile `
    ($RunnerPrefix + @("ruff", "format", "--check", $Backend,
                       "--output-format=github"))
Invoke-Checked "Backend: MyPy" $RunnerFile `
    ($RunnerPrefix + @("mypy", $Backend, "--show-error-codes"))
Invoke-Checked "Backend: Bandit" $RunnerFile `
    ($RunnerPrefix + @("bandit", "-r", $Backend, "-ll", "--exit-on-error"))

# --- Frontend --------------------------------------------------
# Walk the tree by hand, never following a link/junction:
# Get-ChildItem -Recurse follows junctions in PowerShell 5.1
# and can loop or check some other folder's scripts.
Write-Host ""
Write-Host "== Frontend: syntax checks ==" -ForegroundColor Yellow
if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
    Write-Host "FAILED: node was not found, so frontend scripts were not checked." -ForegroundColor Red
    $script:Failures += "Frontend: node missing"
} else {
    $JsFiles = New-Object System.Collections.Generic.List[string]
    $Stack = New-Object System.Collections.Generic.Stack[string]
    $Stack.Push($FrontendJs)
    while ($Stack.Count -gt 0) {
        $Dir = $Stack.Pop()
        foreach ($Child in (Get-ChildItem -LiteralPath $Dir -Force)) {
            if ($Child.Attributes -band
                    [System.IO.FileAttributes]::ReparsePoint) { continue }
            if ($Child.PSIsContainer) {
                $Stack.Push($Child.FullName)
            } elseif ($Child.Name -like "*.js") {
                $JsFiles.Add($Child.FullName)
            }
        }
    }
    $JsBad = 0
    foreach ($JsFile in $JsFiles) {
        $global:LASTEXITCODE = 1
        & node --check $JsFile
        if ($LASTEXITCODE -ne 0) {
            Write-Host "FAILED: node --check $JsFile" -ForegroundColor Red
            $JsBad += 1
        }
    }
    Write-Host "Checked $($JsFiles.Count) frontend scripts, $JsBad failed."
    if ($JsBad -gt 0) { $script:Failures += "Frontend: syntax checks" }
    if ($JsFiles.Count -eq 0) {
        Write-Host "FAILED: no frontend scripts found under $FrontendJs" -ForegroundColor Red
        $script:Failures += "Frontend: no scripts found"
    }
}

# --- Tests -----------------------------------------------------
Invoke-Checked "Backend tests" $RunnerFile `
    ($RunnerPrefix + @("pytest", (Join-Path $ProjectRoot "tests"), "-q"))

Write-Host ""
if ($script:Failures.Count -gt 0) {
    Write-Host "QUALITY CHECKS FAILED: $($script:Failures -join ', ')" -ForegroundColor Red
    exit 1
}
Write-Host "All quality checks passed!" -ForegroundColor Green
exit 0
