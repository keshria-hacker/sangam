# Build Sangam.exe (Windows desktop app) - see desktop/README.md.
# Run from the Sangam folder:  .\desktop\build-desktop.ps1
# Double-click friendly: the window stays open at the end (success or
# failure) so the result can be read, and every step is also written
# to desktop-build.log in the Sangam folder. Set
# SANGAM_BUILD_NO_PAUSE=1 to skip the final pause (automation).
# P51B76-D: every file operation uses -LiteralPath (the installer
# learned this in batch 21; the build script never did): a Sangam
# folder path containing [brackets] was read as a wildcard pattern,
# so Preserve/Restore could miss or mis-move SangamData/.env.
$ErrorActionPreference = "Continue"

$Root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $Root
$Log = Join-Path $Root "desktop-build.log"
$BuildStarted = Get-Date

function Write-Log([string]$Message) {
    Write-Host $Message
    Add-Content -LiteralPath $Log -Value $Message -Encoding UTF8
}

function Wait-BeforeClose {
    if ($env:SANGAM_BUILD_NO_PAUSE -eq "1") { return }
    try {
        if ([Console]::IsInputRedirected) { return }
    } catch { return }
    Write-Host ""
    [void](Read-Host "Press Enter to close this window")
}

# PyInstaller's COLLECT stage deletes dist\Sangam wholesale before
# copying the new build in. The documented way to run the app is
# from dist\Sangam, so SangamData (chats, uploads, models) and .env
# (the MASTER_KEY that decrypts stored provider keys) live INSIDE
# the folder a rebuild deletes - rebuilding used to wipe both.
# Move them aside first and put them back after, on failure too.
$PreserveDir = Join-Path $Root "dist\.sangam-preserved"
function Restore-UserData {
    # Returns $true only when nothing is left in the preserve folder.
    # The old version swallowed Move-Item errors and the build then
    # said Done while SangamData still sat hidden in
    # dist\.sangam-preserved and the app opened empty.
    $Ok = $true
    if (Test-Path -LiteralPath $PreserveDir) {
        $DistApp = Join-Path $Root "dist\Sangam"
        if (-not (Test-Path -LiteralPath $DistApp)) {
            [void][System.IO.Directory]::CreateDirectory($DistApp)
        }
        foreach ($Item in @("SangamData", ".env")) {
            $Saved = Join-Path $PreserveDir $Item
            $Target = Join-Path $DistApp $Item
            if ((Test-Path -LiteralPath $Saved) -and -not (Test-Path -LiteralPath $Target)) {
                try { Move-Item -LiteralPath $Saved -Destination $Target -ErrorAction Stop } catch { }
            }
            if (Test-Path -LiteralPath $Saved) {
                Write-Host "WARNING: $Item could not be put back into dist\Sangam. It is safe in $Saved - move it into dist\Sangam yourself, then open Sangam."
                $Ok = $false
            }
        }
        # Only when empty: Remove-Item on a non-empty folder
        # PROMPTS ("has children, continue?") even with
        # -ErrorAction SilentlyContinue — a failed restore hung
        # the build window waiting for an answer nobody expected.
        # Leftover data stays put; the warning above names it.
        if (@(Get-ChildItem -LiteralPath $PreserveDir -Force).Count -eq 0) {
            Remove-Item -LiteralPath $PreserveDir -Force -ErrorAction SilentlyContinue
        }
    }
    return $Ok
}
function Preserve-UserData {
    $DistApp = Join-Path $Root "dist\Sangam"
    $HasData = (Test-Path -LiteralPath (Join-Path $DistApp "SangamData")) -or
               (Test-Path -LiteralPath (Join-Path $DistApp ".env"))
    if (-not $HasData) { return }
    Write-Log "Keeping your SangamData and .env safe during the rebuild..."
    if (-not (Test-Path -LiteralPath $PreserveDir)) {
        [void][System.IO.Directory]::CreateDirectory($PreserveDir)
    }
    foreach ($Item in @("SangamData", ".env")) {
        $Source = Join-Path $DistApp $Item
        $Saved = Join-Path $PreserveDir $Item
        if (Test-Path -LiteralPath $Source) {
            if (Test-Path -LiteralPath $Saved) {
                Fail "$PreserveDir\$Item already exists from an interrupted build. Move it somewhere safe, then run this again."
            }
            try {
                Move-Item -LiteralPath $Source -Destination $Saved -ErrorAction Stop
            } catch {
                Fail "Could not move $Item out of dist\Sangam before rebuilding. Close Sangam, then run this again - nothing was deleted."
            }
        }
    }
}

function Fail([string]$Message) {
    $null = Restore-UserData
    Write-Log ""
    Write-Log "BUILD FAILED: $Message"
    Write-Log "Full log saved here: $Log"
    Write-Log "Send that log file if you need help - it shows the exact error."
    Wait-BeforeClose
    exit 1
}

function Invoke-Step([string]$Name, [string]$File, [string[]]$Arguments) {
    Write-Log ""
    Write-Log "== $Name =="
    # Windows PowerShell 5.1: The tee cmdlet has no parameter set with
    # both -LiteralPath and -Append (owner build failed 2026-12-21
    # with AmbiguousParameterSet). Append line by line instead:
    # Add-Content -LiteralPath keeps [bracket] paths literal, and
    # Write-Host keeps every line visible in the build window.
    & $File @Arguments 2>&1 | ForEach-Object {
        $Line = "$_"
        Write-Host $Line
        Add-Content -LiteralPath $Log -Value $Line -Encoding UTF8
    }
    if ($LASTEXITCODE -ne 0) {
        Fail "$Name did not finish (exit code $LASTEXITCODE). The error is in the log above."
    }
}

# Fresh log for this run.
Set-Content -LiteralPath $Log -Encoding UTF8 -Value @(
    "Sangam desktop build log"
    "Started: $($BuildStarted.ToString('yyyy-MM-dd HH:mm:ss'))"
    "Folder:  $Root"
)
Write-Log "Building Sangam desktop app. First build takes a while -"
Write-Log "please keep this window open until it says Done or BUILD FAILED."

# --- Python present, and a version the pinned packages support ------
if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    Fail "Python was not found. Install Python 3.12 from python.org, tick 'Add python.exe to PATH', then run this again."
}
$PyVersion = (& python -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null)
Write-Log "Python found: $PyVersion"
if ($PyVersion -notin @("3.11", "3.12")) {
    Fail "Python $PyVersion cannot build Sangam (its pinned packages have no builds for it). Install Python 3.12 from python.org, tick 'Add python.exe to PATH', then run this again."
}

# --- Enough free disk for venv + build + dist (several GB) ----------
try {
    $Drive = Get-PSDrive -Name ([System.IO.Path]::GetPathRoot($Root).Substring(0, 1))
    $FreeGB = [math]::Round($Drive.Free / 1GB, 1)
    Write-Log "Free disk space: $FreeGB GB"
    if ($Drive.Free -lt 4GB) {
        Fail "Only $FreeGB GB free on this drive. The build needs about 4 GB. Free some space, then run this again."
    }
} catch {
    Write-Log "Could not check free disk space - continuing."
}

# --- A running Sangam.exe from dist would lock the files COLLECT ---
# --- needs to replace, which is how dist ends up empty. -------------
$DistExe = Join-Path $Root "dist\Sangam\Sangam.exe"
try {
    $Running = Get-Process -Name "Sangam" -ErrorAction SilentlyContinue |
        Where-Object { $_.Path -eq $DistExe }
    if ($Running) {
        Fail "Sangam is running from dist\Sangam. Close the Sangam window, then run this again."
    }
} catch { }

# A partial dist\Sangam (folder present, exe missing) is leftovers of
# an unfinished build - remove it so this run starts clean and the
# final check below can only pass on a real, finished app.
$DistDir = Join-Path $Root "dist\Sangam"
Preserve-UserData
if ((Test-Path -LiteralPath $DistDir) -and -not (Test-Path -LiteralPath $DistExe)) {
    Write-Log "Removing unfinished dist\Sangam from the last attempt..."
    Remove-Item -LiteralPath $DistDir -Recurse -Force -ErrorAction SilentlyContinue
}

# --- Build environment ----------------------------------------------
$VenvPython = Join-Path $Root "venv-desktop\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $VenvPython)) {
    Invoke-Step "Creating the build environment (first build only)" "python" @("-m", "venv", "venv-desktop")
}
if (-not (Test-Path -LiteralPath $VenvPython)) {
    Fail "The build environment was not created. The error is in the log above."
}

# An existing venv from an older attempt can carry a Python the
# pinned packages cannot build with — the system-python check above
# never sees it. Check the interpreter that will actually build.
$VenvVersion = (& $VenvPython -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null)
Write-Log "Build environment Python: $VenvVersion"
if ($VenvVersion -notin @("3.11", "3.12")) {
    Fail "The existing venv-desktop uses Python $VenvVersion, which cannot build Sangam. Delete the venv-desktop folder, then run this again."
}

Invoke-Step "Installing Sangam packages (first build takes a while)" $VenvPython @("-m", "pip", "install", "--upgrade", "pip")
Invoke-Step "Installing Sangam packages" $VenvPython @("-m", "pip", "install", "-r", "requirements.txt")
Invoke-Step "Installing desktop packages" $VenvPython @("-m", "pip", "install", "-r", "desktop\requirements-desktop.txt")
Invoke-Step "Checking the build tools" $VenvPython @("-c", "import PyInstaller, webview; print('PyInstaller', PyInstaller.__version__)")

# --- Package ----------------------------------------------------------
Invoke-Step "Building Sangam.exe (packaging - this is the slow part, keep the window open)" $VenvPython @(
    "-m", "PyInstaller", "--noconfirm", "--clean",
    "--distpath", "dist", "--workpath", "build",
    "desktop\Sangam.spec"
)

# PyInstaller saying "done" is not proof: the app must really be in
# dist, freshly built. (An unfinished COLLECT stage is exactly how
# dist was left empty while build\Sangam looked complete.)
if (-not (Test-Path -LiteralPath $DistExe)) {
    Fail "Packaging stopped before dist\Sangam\Sangam.exe was created. The log above shows where."
}
$Exe = Get-Item -LiteralPath $DistExe
if ($Exe.Length -eq 0 -or $Exe.LastWriteTime -lt $BuildStarted) {
    Fail "dist\Sangam\Sangam.exe is not from this build. The log above shows where packaging stopped."
}
if (-not (Test-Path -LiteralPath (Join-Path $DistDir "_internal"))) {
    Fail "dist\Sangam is incomplete (no _internal folder). The log above shows where packaging stopped."
}
# The pieces the first open needs: the UI, the current logo the
# title bar/splash show, and the window icon. A bundle missing one
# "built" fine and broke on first open.
foreach ($Needed in @("_internal\frontend\index.html",
                      "_internal\frontend\assets\logo.png",
                      "_internal\frontend\assets\icon-512.png",
                      "_internal\Sangam.ico")) {
    if (-not (Test-Path -LiteralPath (Join-Path $DistDir $Needed))) {
        Fail "dist\Sangam is incomplete (missing $Needed). The log above shows where packaging stopped."
    }
}

if (-not (Restore-UserData)) {
    Fail "The app built, but your SangamData/.env could not be put back (see the warning above). Nothing was deleted."
}

# P51B79-D: files present is not proof the built exe STARTS (the
# 2026-12-20 builds "finished" and then died/hung on first open).
# Run the built exe's own --check (launch plan, no window) with a
# hard timeout before saying Done. After Restore-UserData, so the
# startup-log line --check writes can never block the restore.
Write-Log "Checking the built app really starts (Sangam.exe --check)..."
try {
    $Smoke = Start-Process -FilePath $DistExe -ArgumentList "--check" `
        -WorkingDirectory $DistDir -PassThru -WindowStyle Hidden
    if (-not $Smoke.WaitForExit(60000)) {
        try { $Smoke.Kill() } catch { }
        Fail "The built Sangam.exe did not finish its start check within 60 seconds. Do not use this build - send desktop-build.log for help."
    }
    if ($Smoke.ExitCode -ne 0) {
        Fail "The built Sangam.exe failed its start check (exit code $($Smoke.ExitCode)). Do not use this build - send desktop-build.log for help."
    }
    Write-Log "Start check passed."
} catch {
    Fail "The built Sangam.exe could not be run for its start check: $($_.Exception.Message)"
}
Write-Log ""
Write-Log "Done. Your desktop app is here:"
Write-Log "  dist\Sangam\Sangam.exe"
Write-Log "Double-click it - Sangam opens in its own window, no browser."
Write-Log "To share it, zip the whole dist\Sangam folder."
Write-Log "Full log saved here: $Log"
Wait-BeforeClose
exit 0
