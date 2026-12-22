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
# P51B85-D: plain ASCII only (PowerShell 5.1 reads a BOM-less
# .ps1 as ANSI), Python found via the py launcher first (the
# bare 'python' can be the Microsoft Store stub, as start.bat
# already knew), a failed pip self-upgrade no longer kills an
# otherwise-working offline rebuild, and dist removal never
# follows a junction into its target.
# P51B98-D: one build at a time per Sangam folder (two builds
# raced over dist, the venv and this log), the log is never
# written through a link/folder, an unfinished dist that cannot
# be removed stops the build plainly instead of being silently
# packaged over, and the start-check files use the real temp
# folder even when %TEMP% is missing or relative.
# P51B86-D: a Sangam process whose path cannot be read (run as
# admin, or by another user) no longer silently disables the
# running-app check for every other process, a damaged
# venv-desktop says so plainly instead of naming an empty
# version, and a Python probe printing extra lines is parsed
# for its version line instead of being refused.
# P51B114-D: this build takes no options. A typo'd option or a
# stray word used to be silently ignored and the whole build
# ran anyway; it is now refused in plain words first, before
# the lock, the log or any change. A missing build file
# (incomplete copy) is named plainly instead of dying inside
# pip/PyInstaller, a log that stops being writable is admitted
# instead of "full log saved", and the restore warning reaches
# the log the owner is told to send.
# PositionalBinding off + a catch-all, same as the installer.
[CmdletBinding(PositionalBinding = $false)]
param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$UnexpectedArguments = @()
)
# CmdletBinding brings the common parameters too; a passed
# -ErrorAction must not change this script's Continue rule.
$ErrorActionPreference = "Continue"
$WarningPreference = "Continue"
$VerbosePreference = "SilentlyContinue"
$DebugPreference = "SilentlyContinue"

function Wait-BeforeClose {
    if ($env:SANGAM_BUILD_NO_PAUSE -eq "1") { return }
    try {
        if ([Console]::IsInputRedirected) { return }
    } catch { return }
    Write-Host ""
    [void](Read-Host "Press Enter to close this window")
}

if ($UnexpectedArguments -and $UnexpectedArguments.Count -gt 0) {
    $ShownArguments = @($UnexpectedArguments | Where-Object {
        $_ -match '^-{1,2}[A-Za-z][A-Za-z-]{0,30}$' })
    if ($ShownArguments.Count -eq $UnexpectedArguments.Count) {
        $WhatArguments = ": $($ShownArguments -join ' ')"
    } else {
        # P51B121-D: never echo a typed value back into the
        # window or log the owner is told to photograph/send.
        $WhatArguments = " (it is not repeated here, in case it contains something private)"
    }
    Write-Host "BUILD FAILED: the build does not understand$WhatArguments"
    Write-Host "Nothing was built or changed. This build takes no options - run the one line exactly: desktop\build-desktop.bat"
    Wait-BeforeClose
    exit 1
}

$Root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
Set-Location -LiteralPath $Root
$Log = Join-Path $Root "desktop-build.log"
$BuildStarted = Get-Date

$script:LogWriteFailed = $false
function Add-LogLine([string]$Line) {
    # A log that stops being writable mid-build (locked by an
    # editor/antivirus, disk full) used to spray raw errors and
    # the build still claimed "Full log saved here". Remember
    # the failure; Fail/Done then tell the truth about the log.
    if ($script:LogWriteFailed) { return }
    try {
        Add-Content -LiteralPath $Log -Value $Line -Encoding UTF8 -Force -ErrorAction Stop
    } catch {
        $script:LogWriteFailed = $true
        Write-Host "WARNING: the build log $Log could not be written any more, so it may be incomplete. Keep this window open - its messages are the full story."
    }
}
function Write-Log([string]$Message) {
    Write-Host $Message
    Add-LogLine $Message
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
            try {
                [void][System.IO.Directory]::CreateDirectory($DistApp)
            } catch {
                # Never throw out of a restore: Fail calls this
                # first, and a raw throw here hid the real
                # failure behind a folder-creation error.
                Write-Log "WARNING: dist\Sangam could not be created to put your data back. It is safe in $PreserveDir - move SangamData and .env into dist\Sangam yourself, then open Sangam."
                return $false
            }
        }
        foreach ($Item in @("SangamData", ".env")) {
            $Saved = Join-Path $PreserveDir $Item
            $Target = Join-Path $DistApp $Item
            if ((Test-Path -LiteralPath $Saved) -and -not (Test-Path -LiteralPath $Target)) {
                try { Move-Item -LiteralPath $Saved -Destination $Target -ErrorAction Stop } catch { }
            }
            if (Test-Path -LiteralPath $Saved) {
                # Write-Log, not Write-Host: the owner is told to
                # send the log, so the warning (and the exact
                # safe path) must be in it.
                Write-Log "WARNING: $Item could not be put back into dist\Sangam. It is safe in $Saved - move it into dist\Sangam yourself, then open Sangam."
                $Ok = $false
            }
        }
        # Only when empty: Remove-Item on a non-empty folder
        # PROMPTS ("has children, continue?") even with
        # -ErrorAction SilentlyContinue - a failed restore hung
        # the build window waiting for an answer nobody expected.
        # Leftover data stays put; the warning above names it.
        if (@(Get-ChildItem -LiteralPath $PreserveDir -Force -ErrorAction SilentlyContinue).Count -eq 0) {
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
        try {
            [void][System.IO.Directory]::CreateDirectory($PreserveDir)
        } catch {
            Fail "Your SangamData/.env could not be set aside safely ($($_.Exception.Message)), so the build stopped before anything was deleted. Close Sangam and any program using the dist folder, check the folder is not read-only, then run this again."
        }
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

# Remove a tree without ever following a junction/symlink into
# its target (Remove-Item -Recurse can delete the target's
# contents in Windows PowerShell 5.1 - the installer learned
# this in batch 21; the build script still used -Recurse on a
# partial dist\Sangam). Link itself goes, target untouched.
function Remove-TreeItem([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) { return }
    $Item = Get-Item -LiteralPath $Path -Force
    if ($Item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) {
        if ($Item.PSIsContainer) {
            [System.IO.Directory]::Delete($Path, $false)
        } else {
            Remove-Item -LiteralPath $Path -Force
        }
        return
    }
    if ($Item.PSIsContainer) {
        foreach ($Child in (Get-ChildItem -LiteralPath $Path -Force)) {
            Remove-TreeItem $Child.FullName
        }
        if ($Item.Attributes -band [System.IO.FileAttributes]::ReadOnly) {
            $Item.Attributes = $Item.Attributes -band
                (-bnot [System.IO.FileAttributes]::ReadOnly)
        }
        [System.IO.Directory]::Delete($Path, $false)
        return
    }
    Remove-Item -LiteralPath $Path -Force
}

# First link/junction anywhere under $Dir (relative path), or
# $null. Walked by hand: Get-ChildItem -Recurse follows
# junctions in PowerShell 5.1 and can loop forever. PyInstaller's
# COLLECT stage deletes dist\Sangam wholesale, so a junction
# planted/copied into a previous dist must stop the build
# plainly instead of being deleted through.
function Find-ReparsePoint([string]$Dir) {
    if (-not (Test-Path -LiteralPath $Dir)) { return $null }
    $RootItem = Get-Item -LiteralPath $Dir -Force
    if ($RootItem.Attributes -band
            [System.IO.FileAttributes]::ReparsePoint) {
        return "(dist\Sangam itself)"
    }
    $Stack = New-Object System.Collections.Generic.Stack[string]
    $Stack.Push($Dir)
    while ($Stack.Count -gt 0) {
        $Current = $Stack.Pop()
        foreach ($Child in (Get-ChildItem -LiteralPath $Current -Force -ErrorAction SilentlyContinue)) {
            if ($Child.Attributes -band
                    [System.IO.FileAttributes]::ReparsePoint) {
                return $Child.FullName.Substring($Dir.Length).TrimStart("\")
            }
            if ($Child.PSIsContainer) { $Stack.Push($Child.FullName) }
        }
    }
    return $null
}

function Fail([string]$Message) {
    $null = Restore-UserData
    Write-Log ""
    Write-Log "BUILD FAILED: $Message"
    if ($script:LogWriteFailed) {
        Write-Host "The build log could not be kept up to date, so it may not show this error. Send a photo of this window if you need help."
    } else {
        Write-Log "Full log saved here: $Log"
        Write-Log "Send that log file if you need help - it shows the exact error."
    }
    Wait-BeforeClose
    exit 1
}

function Invoke-Step([string]$Name, [string]$File, [string[]]$Arguments,
                     [switch]$AllowFailure, [string]$Hint = "") {
    Write-Log ""
    Write-Log "== $Name =="
    # Windows PowerShell 5.1: The tee cmdlet has no parameter set with
    # both -LiteralPath and -Append (owner build failed 2026-12-21
    # with AmbiguousParameterSet). Append line by line instead:
    # Add-Content -LiteralPath keeps [bracket] paths literal, and
    # Write-Host keeps every line visible in the build window.
    # Preset: a command that cannot even start must not pass
    # on the previous step's exit code.
    $global:LASTEXITCODE = 1
    & $File @Arguments 2>&1 | ForEach-Object {
        $Line = "$_"
        Write-Host $Line
        Add-LogLine $Line
    }
    if ($LASTEXITCODE -ne 0) {
        if ($AllowFailure) {
            Write-Log "WARNING: $Name did not finish (exit code $LASTEXITCODE) - continuing; the next steps will fail plainly if this really matters."
            return
        }
        if ($Hint) {
            Fail "$Name did not finish (exit code $LASTEXITCODE). $Hint The error is in the log above."
        }
        Fail "$Name did not finish (exit code $LASTEXITCODE). The error is in the log above."
    }
}

# Only one build of this Sangam folder at a time. A second
# double-click while the first build is still packaging used
# to race it over dist\Sangam, venv-desktop, the set-aside
# data and this log - either build could then fail midway or
# restore data over the other's work. The lock name carries a
# hash of this folder, so building a different copy of Sangam
# at the same time is still allowed. Acquired before the log
# is touched, so a refused second build never truncates the
# running build's log. Process exit releases the lock; the
# next build then sees it as abandoned and takes it.
$Sha = [System.Security.Cryptography.SHA256]::Create()
$RootHash = (($Sha.ComputeHash(
    [System.Text.Encoding]::UTF8.GetBytes(
        $Root.ToLowerInvariant())) |
    ForEach-Object { $_.ToString("x2") }) -join "").Substring(0, 16)
$Sha.Dispose()
$script:BuildMutex = $null
$GotBuildLock = $false
try {
    $script:BuildMutex = New-Object System.Threading.Mutex(
        $false, "Local\SangamDesktopBuild-$RootHash")
    $GotBuildLock = $script:BuildMutex.WaitOne(0)
} catch [System.Threading.AbandonedMutexException] {
    # The previous build window was closed mid-run; the lock
    # is ours now, and the set-aside-data healing below copes.
    $GotBuildLock = $true
} catch {
    Write-Host "BUILD FAILED: the build lock could not be taken ($($_.Exception.Message))."
    Write-Host "Nothing was built or changed. Run this again."
    Wait-BeforeClose
    exit 1
}
if (-not $GotBuildLock) {
    Write-Host "BUILD STOPPED: Sangam is already being built from this folder in another window."
    Write-Host "Nothing was built or changed by this window. Wait for the other build to say Done or BUILD FAILED, close it, then run this again if you still need to."
    Wait-BeforeClose
    exit 1
}

# Fresh log for this run. Never write through a link or folder
# sitting at the log path (the installer/uninstaller already
# refuse this): Set-Content through a symlink would truncate
# whatever it points at - a stray link to .env would destroy
# the MASTER_KEY before the build even started. A log that
# cannot be written at all (locked, read-only folder) also
# stops here plainly, before anything is changed, instead of
# building log-less while claiming the log was saved.
if (Test-Path -LiteralPath $Log) {
    $LogItem = Get-Item -LiteralPath $Log -Force
    if ($LogItem.PSIsContainer -or
        ($LogItem.Attributes -band
            [System.IO.FileAttributes]::ReparsePoint)) {
        Write-Host "BUILD FAILED: desktop-build.log in $Root is a folder or a link, so the build will not write through it."
        Write-Host "Nothing was built or changed. Move that folder or link away yourself, then run this again."
        Wait-BeforeClose
        exit 1
    }
}
try {
    Set-Content -LiteralPath $Log -Encoding UTF8 -Force -ErrorAction Stop -Value @(
        "Sangam desktop build log"
        "Started: $($BuildStarted.ToString('yyyy-MM-dd HH:mm:ss'))"
        "Folder:  $Root"
    )
} catch {
    Write-Host "BUILD FAILED: the build log $Log could not be written ($($_.Exception.Message))."
    Write-Host "Nothing was built or changed. Close any program using that file, then run this again."
    Wait-BeforeClose
    exit 1
}
Write-Log "Building Sangam desktop app. First build takes a while -"
Write-Log "please keep this window open until it says Done or BUILD FAILED."

# --- This copy of Sangam is complete enough to build ----------------
# A partial unzip/copy used to die deep inside pip or
# PyInstaller with a raw "No such file" the owner could not
# act on. Name the missing piece plainly, before anything is
# moved or installed.
foreach ($SourceFile in @("requirements.txt",
                          "desktop\requirements-desktop.txt",
                          "desktop\Sangam.spec")) {
    $SourcePath = Join-Path $Root $SourceFile
    $SourceItem = $null
    if (Test-Path -LiteralPath $SourcePath) {
        $SourceItem = Get-Item -LiteralPath $SourcePath -Force
    }
    if (-not $SourceItem -or $SourceItem.PSIsContainer -or
            $SourceItem.Length -eq 0) {
        Fail "$SourceFile is missing from this Sangam folder, so this copy is incomplete and cannot build. Unzip a fresh copy of Sangam into a new folder, then run desktop\build-desktop.bat there. Nothing was built or changed."
    }
}

# --- Python present, and a version the pinned packages support ------
# Prefer the py launcher (a real python.org install), exactly as
# start.bat does: the bare 'python' command can be the Microsoft
# Store stub, which only opens the Store - invoking it here used
# to report a cryptic empty version, and a machine with Python
# 3.12 installed via the launcher but a different 'python' first
# on PATH was refused outright. The Store stub is never invoked.
$PythonFile = $null
$PythonPrefix = @()
$PyVersion = $null
$PythonSeen = @()
$Candidates = @(
    @{ File = "py"; Prefix = @("-3.12") },
    @{ File = "py"; Prefix = @("-3.11") },
    @{ File = "python"; Prefix = @() }
)
foreach ($Candidate in $Candidates) {
    $Command = Get-Command $Candidate.File -ErrorAction SilentlyContinue
    if (-not $Command) { continue }
    if ($Command.Source -like "*\WindowsApps\*") {
        $PythonSeen += "Microsoft Store stub (ignored)"
        continue
    }
    $ProbeArgs = $Candidate.Prefix +
        @("-c", "import sys; print('%d.%d' % sys.version_info[:2])")
    $global:LASTEXITCODE = 1
    $Version = (& $Candidate.File @ProbeArgs 2>$null)
    if ($LASTEXITCODE -ne 0 -or -not $Version) { continue }
    # Extra stdout lines (a sitecustomize banner, a warning)
    # must not hide the version: take the version-shaped line.
    $Version = @(($Version -join "`n") -split "\r?\n" |
        Where-Object { $_.Trim() -match '^\d+\.\d+$' } |
        Select-Object -First 1)[0]
    if (-not $Version) { continue }
    $Version = "$Version".Trim()
    $PythonSeen += "$($Candidate.File) $($Candidate.Prefix -join ' ') = $Version"
    if ($Version -in @("3.11", "3.12")) {
        $PythonFile = $Candidate.File
        $PythonPrefix = $Candidate.Prefix
        $PyVersion = $Version
        break
    }
}
if (-not $PythonFile) {
    if ($PythonSeen.Count -gt 0) {
        Fail "No Python 3.11 or 3.12 was found (found: $($PythonSeen -join '; ')). Sangam's pinned packages have no builds for other versions. Install Python 3.12 from python.org, tick 'Add python.exe to PATH', then run this again."
    }
    Fail "Python was not found. Install Python 3.12 from python.org, tick 'Add python.exe to PATH', then run this again."
}
Write-Log "Python found: $PyVersion ($PythonFile $($PythonPrefix -join ' '))"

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
# Per-process guard: reading .Path of a Sangam run as admin or
# by another user throws, and the old blanket catch then
# skipped the check for EVERY process - including this user's
# own dist Sangam, whose locked files broke packaging midway.
# An unreadable path is skipped (packaging still fails plainly
# with data preserved if files really are locked).
foreach ($Proc in @(Get-Process -Name "Sangam" -ErrorAction SilentlyContinue)) {
    $ProcPath = $null
    try { $ProcPath = $Proc.Path } catch { }
    if ($ProcPath -eq $DistExe) {
        Fail "Sangam is running from dist\Sangam. Close the Sangam window, then run this again."
    }
}

# A partial dist\Sangam (folder present, exe missing) is leftovers of
# an unfinished build - remove it so this run starts clean and the
# final check below can only pass on a real, finished app.
$DistDir = Join-Path $Root "dist\Sangam"
Preserve-UserData
if ((Test-Path -LiteralPath $DistDir) -and -not (Test-Path -LiteralPath $DistExe)) {
    Write-Log "Removing unfinished dist\Sangam from the last attempt..."
    # Not swallowed: packaging over a half-removed dist can
    # mix old and new program files and still say Done.
    # Fail puts the set-aside data back first.
    try {
        Remove-TreeItem $DistDir
    } catch {
        Fail "The unfinished dist\Sangam from the last attempt could not be removed ($($_.Exception.Message)). Close Sangam and any program using those files, wait a moment for antivirus, then run this again. Nothing new was built."
    }
}
# A junction inside the previous dist must never be deleted
# through by packaging (see Find-ReparsePoint). Data is already
# preserved aside above, so Fail restores it before reporting.
$DistLink = Find-ReparsePoint $DistDir
if ($DistLink) {
    Fail "dist\Sangam contains a link or junction ($DistLink), which a normal build never has, so packaging was stopped before anything was deleted through it. Move that link away yourself, then run this again."
}

# --- Build environment ----------------------------------------------
$VenvPython = Join-Path $Root "venv-desktop\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $VenvPython)) {
    Invoke-Step "Creating the build environment (first build only)" $PythonFile ($PythonPrefix + @("-m", "venv", "venv-desktop")) -Hint "If a half-made venv-desktop folder was left behind, delete it, then run this again."
}
if (-not (Test-Path -LiteralPath $VenvPython)) {
    Fail "The build environment was not created. The error is in the log above. Delete any half-made venv-desktop folder, then run this again."
}

# An existing venv from an older attempt can carry a Python the
# pinned packages cannot build with - the system-python check above
# never sees it. Check the interpreter that will actually build.
$global:LASTEXITCODE = 1
$VenvVersionRaw = (& $VenvPython -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null)
$VenvVersion = @(($VenvVersionRaw -join "`n") -split "\r?\n" |
    Where-Object { $_.Trim() -match '^\d+\.\d+$' } |
    Select-Object -First 1)[0]
if ($LASTEXITCODE -ne 0 -or -not $VenvVersion) {
    # venv-desktop\Scripts\python.exe exists but does not run
    # (interrupted creation, moved folder, antivirus removal):
    # say that, not "uses Python , which cannot build".
    Fail "The existing venv-desktop folder is damaged - its Python does not run. Delete the venv-desktop folder, then run this again."
}
$VenvVersion = "$VenvVersion".Trim()
Write-Log "Build environment Python: $VenvVersion"
if ($VenvVersion -notin @("3.11", "3.12")) {
    Fail "The existing venv-desktop uses Python $VenvVersion, which cannot build Sangam. Delete the venv-desktop folder, then run this again."
}

# The pip self-upgrade is optional: the venv's bundled pip can
# install everything, and an offline rebuild (packages already
# present) must not die here before it even tries.
Invoke-Step "Updating the package installer (optional)" $VenvPython @("-m", "pip", "install", "--upgrade", "pip") -AllowFailure
Invoke-Step "Installing Sangam packages" $VenvPython @("-m", "pip", "install", "-r", "requirements.txt") -Hint "The first build needs internet to download packages - check your internet, then run this again; packages already downloaded are kept."
Invoke-Step "Installing desktop packages" $VenvPython @("-m", "pip", "install", "-r", "desktop\requirements-desktop.txt") -Hint "The first build needs internet to download packages - check your internet, then run this again; packages already downloaded are kept."
Invoke-Step "Checking the build tools" $VenvPython @("-c", "import PyInstaller, webview; print('PyInstaller', PyInstaller.__version__)") -Hint "The desktop packages are not complete - check your internet, then run this again."

# --- Package ----------------------------------------------------------
Invoke-Step "Building Sangam.exe (packaging - this is the slow part, keep the window open)" $VenvPython @(
    "-m", "PyInstaller", "--noconfirm", "--clean",
    "--distpath", "dist", "--workpath", "build",
    "desktop\Sangam.spec"
) -Hint "Packaging did not finish - close Sangam and any program using the dist folder, wait a moment for antivirus, then run this again. Your SangamData and .env were kept safe."

# PyInstaller saying "done" is not proof: the app must really be in
# dist, freshly built. (An unfinished COLLECT stage is exactly how
# dist was left empty while build\Sangam looked complete.)
if (-not (Test-Path -LiteralPath $DistExe)) {
    Fail "Packaging stopped before dist\Sangam\Sangam.exe was created. The log above shows where. Do not use this build. Close Sangam and any program using the dist folder, then run this again; if it keeps happening, unzip a fresh copy of Sangam into a new folder and build there."
}
$Exe = Get-Item -LiteralPath $DistExe
if ($Exe.Length -eq 0 -or $Exe.LastWriteTime -lt $BuildStarted) {
    Fail "dist\Sangam\Sangam.exe is not from this build. The log above shows where packaging stopped. Do not use this build. Close Sangam and any program using the dist folder, then run this again; if it keeps happening, unzip a fresh copy of Sangam into a new folder and build there."
}
if (-not (Test-Path -LiteralPath (Join-Path $DistDir "_internal"))) {
    Fail "dist\Sangam is incomplete (no _internal folder). The log above shows where packaging stopped. Do not use this build. Close Sangam and any program using the dist folder, then run this again; if it keeps happening, unzip a fresh copy of Sangam into a new folder and build there."
}
# The pieces the first open needs (P51B107-D): every local file
# index.html loads (app.js/css/vendor/fonts - missing one is a
# white or unstyled window the --check cannot see, it never
# loads the page), providers.yaml, the browser/render drivers,
# the logos and the window icon. P51B124-D: also the manifest
# icons, default welcome artwork, code/Devanagari fonts and
# lazy code/diagram/math vendor files. A bundle missing one "built"
# fine and broke on first open.
foreach ($Needed in @("_internal\frontend\index.html",
                      "_internal\frontend\assets\logo.png",
                      "_internal\frontend\assets\logo-dark.png",
                      "_internal\frontend\assets\icon-192.png",
                      "_internal\frontend\assets\icon-512.png",
                      "_internal\frontend\assets\icon-512-tile.png",
                      "_internal\frontend\assets\icon-maskable-512.png",
                      "_internal\frontend\assets\welcome\scene-lotus-dawn-768.webp",
                      "_internal\frontend\manifest.json",
                      "_internal\frontend\css\style.css",
                      "_internal\frontend\css\surfaces.css",
                      "_internal\frontend\assets\fonts\fonts.css",
                      "_internal\frontend\assets\fonts\Inter-400-latin.woff2",
                      "_internal\frontend\assets\fonts\Sora-400-latin.woff2",
                      "_internal\frontend\assets\fonts\JetBrainsMono-400-latin.woff2",
                      "_internal\frontend\assets\fonts\NotoSansDevanagari-Regular.woff2",
                      "_internal\frontend\assets\fonts\NotoSansDevanagari-Bold.woff2",
                      "_internal\frontend\assets\fontawesome\css-subset.min.css",
                      "_internal\frontend\assets\fontawesome\css-all.min.css",
                      "_internal\frontend\assets\fontawesome\webfonts\fa-solid-900-subset.woff2",
                      "_internal\frontend\js\app.js",
                      "_internal\frontend\js\vendor\marked.min.js",
                      "_internal\frontend\js\vendor\purify.min.js",
                      "_internal\frontend\js\vendor\highlight\github-dark.min.css",
                      "_internal\frontend\js\vendor\highlight.min.js",
                      "_internal\frontend\js\vendor\mermaid.min.js",
                      "_internal\frontend\js\vendor\katex\katex.min.js",
                      "_internal\frontend\js\vendor\katex\katex.min.css",
                      "_internal\config\providers.yaml",
                      "_internal\Sangam.ico",
                      "_internal\backend\browser_driver.mjs",
                      "_internal\backend\render_snapshot.js",
                      "_internal\backend\teams\personas\divisions.json",
                      "_internal\backend\setup_presets\coder.json",
                      "_internal\backend\skills\packs\engineering\pack.yaml",
                      "_internal\backend\skills\template-skill\SKILL.md",
                      "_internal\backend\response_quality\common_words.txt")) {
    $NeededPath = Join-Path $DistDir $Needed
    if (-not (Test-Path -LiteralPath $NeededPath)) {
        Fail "dist\Sangam is incomplete (missing $Needed). The log above shows where packaging stopped. Do not use this build. Close Sangam and any program using the dist folder, then run this again; if it keeps happening, unzip a fresh copy of Sangam into a new folder and build there."
    }
    # Present is not enough (the installer already checks
    # this): a zero-byte piece means packaging stopped while
    # writing it, and the start check can still pass.
    $NeededItem = Get-Item -LiteralPath $NeededPath -Force
    if ($NeededItem.PSIsContainer -or $NeededItem.Length -eq 0) {
        Fail "dist\Sangam is incomplete ($Needed is empty). The log above shows where packaging stopped. Do not use this build. Close Sangam and any program using the dist folder, then run this again; if it keeps happening, unzip a fresh copy of Sangam into a new folder and build there."
    }
}

if (-not (Restore-UserData)) {
    Fail "The app built, but your SangamData/.env could not be put back (see the warning above). Nothing was deleted."
}

# P51B79-D: files present is not proof the built exe STARTS (the
# 2026-12-20 builds "finished" and then died/hung on first open).
# Run the built exe's own --check (launch plan, no window) with a
# hard timeout before saying Done. After Restore-UserData;
# --check itself writes no startup log (P51B100-D).
Write-Log "Checking the built app really starts (Sangam.exe --check)..."
# P51B91-D: capture the check output into the log. It used to run
# hidden with no redirect, so a failed check told the owner to
# send desktop-build.log - which contained none of the reason
# (and a passing check's WebView2-absent line was lost too).
# GetTempPath, not $env:TEMP: a missing or relative TEMP made
# Join-Path throw (or put the files in the wrong folder) and
# a healthy build was reported as failing its start check.
# GetTempPath falls back to a real temp folder by itself.
$SmokeDir = [System.IO.Path]::GetTempPath()
$SmokeOut = Join-Path $SmokeDir ("sangam-check-" + [Guid]::NewGuid().ToString("N") + ".out")
$SmokeErr = Join-Path $SmokeDir ("sangam-check-" + [Guid]::NewGuid().ToString("N") + ".err")
$SmokeFailure = $null
try {
    $Smoke = Start-Process -FilePath $DistExe -ArgumentList "--check" `
        -WorkingDirectory $DistDir -PassThru -WindowStyle Hidden `
        -RedirectStandardOutput $SmokeOut -RedirectStandardError $SmokeErr
    # Cache the process handle now: without it, ExitCode can
    # come back empty after WaitForExit in Windows PowerShell
    # 5.1 and a healthy start check would be reported failed.
    $null = $Smoke.Handle
    if (-not $Smoke.WaitForExit(60000)) {
        try { $Smoke.Kill(); [void]$Smoke.WaitForExit(5000) } catch { }
        $SmokeFailure = "The built Sangam.exe did not finish its start check within 60 seconds. Do not use this build."
    } elseif ($Smoke.ExitCode -ne 0) {
        $SmokeFailure = "The built Sangam.exe failed its start check (exit code $($Smoke.ExitCode)). Do not use this build."
    }
} catch {
    $SmokeFailure = "The built Sangam.exe could not be run for its start check: $($_.Exception.Message) Do not use this build. Close Sangam and any program using the dist folder, then run this again."
}
foreach ($SmokeFile in @($SmokeOut, $SmokeErr)) {
    if (Test-Path -LiteralPath $SmokeFile) {
        foreach ($SmokeLine in @(Get-Content -LiteralPath $SmokeFile -ErrorAction SilentlyContinue)) {
            Write-Log "  check: $SmokeLine"
        }
        Remove-Item -LiteralPath $SmokeFile -Force -ErrorAction SilentlyContinue
    }
}
if ($SmokeFailure) { Fail $SmokeFailure }
Write-Log "Start check passed."
Write-Log ""
Write-Log "Done. Your desktop app is here:"
Write-Log "  dist\Sangam\Sangam.exe"
Write-Log "Double-click it - Sangam opens in its own window, no browser."
Write-Log "To install it so Windows Search finds Sangam, now run:"
Write-Log "  desktop\install\install-sangam.bat"
Write-Log "To share it, zip the whole dist\Sangam folder."
if ($script:LogWriteFailed) {
    Write-Host "Note: the build log could not be kept up to date, so desktop-build.log may be incomplete - the app above was still checked."
} else {
    Write-Log "Full log saved here: $Log"
}
Wait-BeforeClose
exit 0
