# Install Sangam for your Windows user - see desktop/README.md.
#
# What this does, in plain words:
#   1. Copies the built app (dist\Sangam\Sangam.exe and its files)
#      into %LOCALAPPDATA%\Programs\Sangam - your own user folder,
#      so NO admin rights are needed and nothing is installed for
#      other users of this computer.
#   2. Puts a "Sangam" shortcut on your Desktop and in the Start
#      menu. The Start menu shortcut is what makes Windows Search
#      find Sangam: press the Windows key, type Sangam, press Enter.
#   3. Registers Sangam under your user account (HKCU) so it shows
#      in Windows Settings -> Apps and can be uninstalled there.
#
# Updating: run this again with a newer build. Your data
# (SangamData and .env inside the install folder) is kept - the
# installer never overwrites or deletes those two. If you used the
# portable dist\Sangam folder before and have data there, the first
# install copies that data in so nothing is lost in the move.
#
# Edge cases handled before anything is changed (batch 21 audit):
# paths with spaces or [brackets] (every file operation uses
# -LiteralPath), an incomplete build folder, not enough free disk
# space, a missing uninstaller, a source folder that overlaps the
# install folder, an unreadable version, and Sangam still running.
# If a later step fails (shortcut or registration), the message
# says the install may be partly finished and running this
# installer again repairs/finishes it - it is safe to re-run.
# Batch 22 audit added: only one install/uninstall at a time
# (a second one is refused plainly instead of the two fighting
# over the same folders), links/junctions anywhere in the build
# or install folder are refused or removed link-only (never
# followed into their target), paths too long for Windows are
# refused before anything changes, the copied program is
# verified byte-for-byte in total size, and shortcuts and the
# Settings registration are read back and checked. Everything
# in the install folder except SangamData and .env is replaced
# on update - do not keep other files there.
# P51B85-D audit added: the build scan walks by hand and never
# follows a junction (Get-ChildItem -Recurse follows them in
# PowerShell 5.1 and can loop before the link check ever runs),
# and the WebView2 folder probe uses -LiteralPath so a user
# folder containing [brackets] is not read as a wildcard.
# P51B86-D audit added: a Sangam process whose path cannot be
# read (run as admin, or by another user) no longer kills the
# installer with a raw access-denied error before anything is
# changed, and a link sitting where a shortcut belongs is
# removed link-only instead of being written through.
# P51B101-D audit added: a reused shortcut's old Arguments/
# Hotkey/WindowStyle are cleared (Search must open plain
# Sangam, not a stale command), stale registry values that
# hide the Settings entry (SystemComponent and friends) are
# removed and the registration is read back exactly, an
# incomplete first copy of portable data is removed so a
# re-run copies it again instead of keeping the partial copy
# as "your data", and the Done message only promises a
# Desktop shortcut when one was really made.
# P51B113-D audit added: a typo'd option or stray word is
# refused in plain words before anything changes (it used to
# die in PowerShell's raw parameter binder, and a stray word
# silently bound to -SourceDir), a hidden/system shortcut file
# is made visible again and its Hotkey/Description are read
# back, stale Settings values (foreign HelpLink/URLInfoAbout,
# old Version fields and friends) are removed and proved gone,
# a Desktop shortcut that cannot be made is a warning like an
# unusable Desktop folder (it used to fail the whole install
# before registration), and the Done message only says data
# lives in the install folder when it really is there.
# P51B119-D audit added: other files a person left in the
# set-aside folder are no longer deleted by the installer
# (the uninstaller already kept and named them), a pinned
# taskbar shortcut that already points at the installed
# Sangam is repaired like the Start menu one (never created
# here - pinning is your choice, and a pin pointing at
# another copy is left alone), the shortcut read-back also
# proves the shortcut is not a system file, and a truncated
# file list says how many more files there are.
# P51B124-D audit added: set-aside data no longer silently
# deletes a same-named data item in the install folder (both
# copies existing is refused plainly before anything changes,
# like the build scripts already did), replacing a Start menu
# or Desktop shortcut that pointed at another copy is named,
# and the needed-files list covers the manifest icons, the
# default welcome artwork, the code/Devanagari fonts and the
# lazy code/diagram/math vendor files a first chat can load.
# Batch 23 audit added: the log never writes through a link or
# folder sitting at the log path, a folder/empty/link
# uninstaller beside this installer is refused before anything
# changes (not copied and registered as if it worked), and a
# built-app folder overlapping the set-aside data folder is
# refused like the install-folder overlap.
#
# The window stays open at the end (success or failure) so the
# result can be read, and every step is written to install.log in
# the install folder (or %TEMP% if that folder does not exist
# yet). Set SANGAM_INSTALL_NO_PAUSE=1 or pass -Quiet to skip the
# final pause (automation). Options:
#   -SourceDir <folder>  built app folder (default: ..\..\dist\Sangam
#                        next to this script's Sangam folder, or the
#                        folder this script sits in if Sangam.exe is
#                        beside it)
#   -Version <x.y.z>     version shown in Settings -> Apps
#                        (default: APP_VERSION from the source tree
#                        when present, else 1.0.0 with a warning)
#   -Quiet               no final pause; same install otherwise
# PositionalBinding off + a catch-all: a typo'd option
# (-Quite) or a stray word used to die in PowerShell's raw
# parameter binder before any plain sentence could run, and
# a stray positional word silently bound to $SourceDir.
# Anything unexpected is refused plainly below, first.
[CmdletBinding(PositionalBinding = $false)]
param(
    [string]$SourceDir = "",
    [string]$Version = "",
    [switch]$Quiet,
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$UnexpectedArguments = @()
)
# CmdletBinding brings the common parameters too; a passed
# -ErrorAction must not weaken the Stop-everywhere rule.
$ErrorActionPreference = "Stop"
$WarningPreference = "Continue"
$VerbosePreference = "SilentlyContinue"
$DebugPreference = "SilentlyContinue"
$script:Stage = "before anything was changed"

function Wait-BeforeClose {
    if ($Quiet) { return }
    if ($env:SANGAM_INSTALL_NO_PAUSE -eq "1") { return }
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
    Write-Host "INSTALL FAILED: the installer does not understand$WhatArguments"
    Write-Host "Nothing was installed. The options are -SourceDir <folder>, -Version <x.y.z> and -Quiet. Check the spelling, then run this installer again."
    Wait-BeforeClose
    exit 1
}

# Plain failure for a broken environment, before any path is built
# from a missing variable (which used to give a cryptic
# "cannot bind argument" error).
foreach ($EnvName in @("LOCALAPPDATA", "APPDATA")) {
    $EnvValue = [Environment]::GetEnvironmentVariable($EnvName)
    if ([string]::IsNullOrWhiteSpace($EnvValue) -or
        -not [System.IO.Path]::IsPathRooted($EnvValue)) {
        Write-Host "INSTALL FAILED: Windows did not provide the $EnvName folder for your user."
        Write-Host "Nothing was installed. Sign in as your normal Windows user and try again."
        Wait-BeforeClose
        exit 1
    }
}
if ([string]::IsNullOrWhiteSpace($PSScriptRoot)) {
    Write-Host "INSTALL FAILED: run desktop\install\install-sangam.bat by double-clicking it."
    Write-Host "Nothing was installed."
    Wait-BeforeClose
    exit 1
}

$InstallDir = Join-Path $env:LOCALAPPDATA "Programs\Sangam"
$PreserveDir = Join-Path $env:LOCALAPPDATA "Programs\.sangam-preserved"
$StartMenuDir = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"
$DesktopDir = [Environment]::GetFolderPath("Desktop")
$UninstallKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Sangam"
# The pair that must survive every update and uninstall-by-default:
# SangamData holds chats/uploads/models, .env holds the MASTER_KEY
# that decrypts stored provider keys. Never delete or overwrite.
$DataItems = @("SangamData", ".env")
# The pieces a complete build must contain (same list the build
# script checks). Installing a folder that has Sangam.exe but is
# missing these would install a broken app and call it success.
$NeededFiles = @("Sangam.exe",
    "_internal\frontend\index.html",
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
    "_internal\backend\response_quality\common_words.txt")

$LogLines = New-Object System.Collections.Generic.List[string]
function Write-Log([string]$Message) {
    Write-Host $Message
    $LogLines.Add($Message)
}
function Save-Log {
    # Best effort: the log must never turn a good install into a
    # failure. Install folder first, then %TEMP%, then beside
    # this script (which may be read-only).
    $Candidates = @()
    if (Test-Path -LiteralPath $InstallDir) { $Candidates += $InstallDir }
    # GetTempPath, not $env:TEMP: it falls back by itself when
    # TEMP is missing or relative (same lesson as the start
    # check below), so the log still lands somewhere findable.
    try {
        $TempCandidate = [System.IO.Path]::GetTempPath()
        if (-not [string]::IsNullOrWhiteSpace($TempCandidate) -and
            [System.IO.Path]::IsPathRooted($TempCandidate)) {
            $Candidates += $TempCandidate
        }
    } catch { }
    $Candidates += (Join-Path $env:LOCALAPPDATA "Temp")
    $Candidates += $PSScriptRoot
    foreach ($Target in $Candidates) {
        try {
            $LogPath = Join-Path $Target "install.log"
            if (Test-Path -LiteralPath $LogPath) {
                $LogItem = Get-Item -LiteralPath $LogPath -Force
                if ($LogItem.PSIsContainer -or
                    ($LogItem.Attributes -band [System.IO.FileAttributes]::ReparsePoint)) {
                    # Never write through a link or folder at
                    # the log path: that would overwrite
                    # whatever the link points at.
                    continue
                }
            }
            Set-Content -LiteralPath $LogPath -Value $LogLines -Encoding UTF8
            Write-Host "Log saved: $LogPath"
            return
        } catch { }
    }
    Write-Host "WARNING: could not save the install log anywhere."
}

function Fail([string]$Message) {
    Write-Log ""
    Write-Log "INSTALL FAILED: $Message"
    if ($script:Stage -eq "before anything was changed") {
        Write-Log "Your installed Sangam and your data (SangamData"
        Write-Log "and .env) were not changed."
    } else {
        Write-Log "This happened $script:Stage, so the install may be"
        Write-Log "partly finished. Your data (SangamData and .env) was"
        Write-Log "not deleted. Run this installer again - it repairs"
        Write-Log "and finishes a partly finished install."
    }
    Write-Log "Send install.log if you need help."
    Save-Log
    Exit-InstallerLock
    Wait-BeforeClose
    exit 1
}

# Only one Sangam install or uninstall at a time. Two installers
# (or an installer and an uninstaller) running together would
# clear and copy over each other and could lose the set-aside
# data, so the second one is refused plainly before it changes
# anything. The uninstaller uses the same lock name.
$script:InstallerMutex = $null
$script:InstallerLockHeld = $false
function Enter-InstallerLock {
    $script:InstallerMutex = New-Object System.Threading.Mutex(
        $false, "Local\SangamInstaller")
    $Got = $false
    try {
        $Got = $script:InstallerMutex.WaitOne(0)
    } catch [System.Threading.AbandonedMutexException] {
        # The previous installer was closed mid-run; the lock is
        # ours now, and the set-aside-data healing below copes.
        $Got = $true
    }
    if (-not $Got) {
        # No Fail()/log here: writing install.log into the
        # install folder would race the installer already
        # running there.
        Write-Host "INSTALL STOPPED: another Sangam install or uninstall is already running."
        Write-Host "Nothing was installed by this window. Wait for the other one to finish, then run this installer again."
        Wait-BeforeClose
        exit 1
    }
    $script:InstallerLockHeld = $true
}
function Exit-InstallerLock {
    if ($script:InstallerLockHeld) {
        try { $script:InstallerMutex.ReleaseMutex() } catch { }
        $script:InstallerLockHeld = $false
    }
}

# SangamData must be a real folder and .env a real file. A file
# named SangamData, a folder named .env, or either one as a link
# or junction would install "successfully" and then break the
# app (or, for a link, move/copy some other folder's contents).
function Assert-DataShapes([string]$Base, [string]$Where) {
    $DataDir = Join-Path $Base "SangamData"
    if (Test-Path -LiteralPath $DataDir) {
        $Item = Get-Item -LiteralPath $DataDir -Force
        if (-not $Item.PSIsContainer) {
            Fail "SangamData in $Where is a file, but it must be a folder. Move that file away yourself, then run this installer again."
        }
        if ($Item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) {
            Fail "SangamData in $Where is a link or junction, so the installer will not move or copy it. Replace it with the real folder yourself, then run this installer again."
        }
    }
    $EnvFile = Join-Path $Base ".env"
    if (Test-Path -LiteralPath $EnvFile) {
        $Item = Get-Item -LiteralPath $EnvFile -Force
        if ($Item.PSIsContainer) {
            Fail ".env in $Where is a folder, but it must be a file. Move that folder away yourself, then run this installer again."
        }
        if ($Item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) {
            Fail ".env in $Where is a link or junction, so the installer will not move or copy it. Replace it with the real file yourself, then run this installer again."
        }
    }
}

# True when $Path is $Dir itself or inside it. The separator
# boundary matters: a plain StartsWith would also match a
# sibling like Programs\SangamBackup.
function Test-WithinDir([string]$Path, [string]$Dir) {
    $P = $Path.TrimEnd("\")
    $D = $Dir.TrimEnd("\")
    return ($P -eq $D) -or
        $P.StartsWith($D + "\", [StringComparison]::OrdinalIgnoreCase)
}

function Ensure-Dir([string]$Path) {
    # CreateDirectory takes the path literally (no wildcard
    # surprises from [brackets] in a user name) and is happy
    # when the folder already exists.
    [void][System.IO.Directory]::CreateDirectory($Path)
}

# Remove a file/folder tree, but never follow a junction or
# symlink into whatever it points at: the link itself goes,
# its target is untouched. (Remove-Item -Recurse on a junction
# in Windows PowerShell 5.1 can delete the target's contents.)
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
        # Bottom-up, one item at a time: a junction nested inside
        # a normal folder is met on its own and removed link-only
        # above. Remove-Item -Recurse on the whole tree can
        # follow such a nested junction in Windows PowerShell
        # 5.1 and delete the target's contents instead.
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

# Total bytes under a folder, optionally skipping named
# top-level items (the data pair) and never following links.
function Get-TreeBytes([string]$Dir, [string[]]$ExcludeTop = @()) {
    $Total = 0L
    if (-not (Test-Path -LiteralPath $Dir)) { return $Total }
    foreach ($Child in (Get-ChildItem -LiteralPath $Dir -Force)) {
        if ($ExcludeTop -contains $Child.Name) { continue }
        # Never follow a link at any depth: counting through a
        # junction would measure some other folder entirely.
        if ($Child.Attributes -band [System.IO.FileAttributes]::ReparsePoint) { continue }
        if ($Child.PSIsContainer) {
            $Total += Get-TreeBytes $Child.FullName
        } else {
            $Total += [long]$Child.Length
        }
    }
    return $Total
}

# Remove the set-aside folder only when it is empty. Other
# files a person left there are not Sangam data (the
# uninstaller says so and keeps them), so restoring or
# moving back the data pair must not delete them. Callers
# move the data pair out first; a data item still inside is
# reported by the copy-failure path, not here.
function Clear-PreserveDir {
    if (-not (Test-Path -LiteralPath $PreserveDir)) { return }
    if (@(Get-ChildItem -LiteralPath $PreserveDir -Force).Count -eq 0) {
        Remove-TreeItem $PreserveDir
    } else {
        Write-Log "WARNING: other files were left in $PreserveDir - they are not Sangam data, so they were not deleted."
    }
}

function Get-RunningSangamIn([string]$Dir) {
    # Per-process guard: reading .Path of a Sangam run as admin
    # or by another user throws, and with ErrorActionPreference
    # Stop that killed the installer with a raw access-denied
    # error even when that process was nothing to do with this
    # install. An unreadable path is skipped; if this user's
    # installed Sangam really is running elevated, its locked
    # files still stop the copy plainly with data preserved.
    $Found = @()
    foreach ($Proc in @(Get-Process -Name "Sangam" -ErrorAction SilentlyContinue)) {
        $ProcPath = $null
        try { $ProcPath = $Proc.Path } catch { }
        if ($ProcPath -and (Test-WithinDir $ProcPath $Dir)) {
            $Found += $Proc
        }
    }
    return $Found
}

# Every entry under $Dir, walked by hand and never following a
# link/junction: Get-ChildItem -Recurse follows junctions in
# Windows PowerShell 5.1, so a junction to a parent folder made
# the build scan loop (or die on path length) before the link
# check below ever saw the junction entry itself.
function Get-TreeEntries([string]$Dir) {
    $Entries = New-Object System.Collections.Generic.List[object]
    $Stack = New-Object System.Collections.Generic.Stack[string]
    $Stack.Push($Dir)
    while ($Stack.Count -gt 0) {
        $Current = $Stack.Pop()
        foreach ($Child in (Get-ChildItem -LiteralPath $Current -Force)) {
            $Entries.Add($Child)
            if ($Child.PSIsContainer -and
                -not ($Child.Attributes -band
                      [System.IO.FileAttributes]::ReparsePoint)) {
                $Stack.Push($Child.FullName)
            }
        }
    }
    return $Entries
}

function Test-WebView2Runtime {
    # P51B78-D: Sangam's window needs the Microsoft Edge WebView2
    # Runtime. Windows 11 includes it; Windows 10 often has it via
    # Edge but not always, and nothing checked - first open then
    # failed/hung with no plain words. Same probes as the shell
    # (desktop/shell.py _webview2_runtime_present): EdgeUpdate
    # registry client, then the EdgeWebView application folders.
    # P51B121-D: honour a fixed-version runtime folder exactly
    # like the shell does - the loader uses only that folder, so
    # a system runtime beside a broken fixed folder still means
    # Sangam cannot open, and a good fixed folder is not missing.
    $FixedRuntime = [Environment]::GetEnvironmentVariable(
        "WEBVIEW2_BROWSER_EXECUTABLE_FOLDER")
    if (-not [string]::IsNullOrWhiteSpace($FixedRuntime)) {
        return (Test-Path -LiteralPath (
            Join-Path $FixedRuntime "msedgewebview2.exe"))
    }
    $Guid = "{F3017226-FE2C-4295-8BDF-00C3A9A7E4C5}"
    foreach ($Hive in @("HKLM:", "HKCU:")) {
        foreach ($Prefix in @("SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients",
                              "SOFTWARE\Microsoft\EdgeUpdate\Clients")) {
            try {
                $Pv = (Get-ItemProperty -LiteralPath "$Hive\$Prefix\$Guid" -ErrorAction Stop).pv
                if ($Pv -and $Pv -ne "0.0.0.0") { return $true }
            } catch { }
        }
    }
    foreach ($Root in @(${env:ProgramFiles(x86)}, $env:ProgramFiles, $env:LOCALAPPDATA)) {
        if (-not $Root) { continue }
        # -LiteralPath enumeration, not a -Path wildcard pattern:
        # a user folder containing [brackets] was read as a
        # wildcard and the runtime was reported missing.
        $AppDir = Join-Path $Root "Microsoft\EdgeWebView\Application"
        if (-not (Test-Path -LiteralPath $AppDir)) { continue }
        foreach ($VersionDir in (Get-ChildItem -LiteralPath $AppDir -Force -ErrorAction SilentlyContinue)) {
            if (-not $VersionDir.PSIsContainer) { continue }
            if (Test-Path -LiteralPath (Join-Path $VersionDir.FullName "msedgewebview2.exe")) {
                return $true
            }
        }
    }
    return $false
}

try {
    Enter-InstallerLock
    Write-Log "Installing Sangam for your Windows user (no admin needed)..."
    Write-Log ("Started: " + (Get-Date -Format "yyyy-MM-dd HH:mm:ss"))
    if (-not (Test-WebView2Runtime)) {
        # Warn, do not fail: the owner may install the runtime
        # next, and Sangam itself now says this plainly at first
        # open instead of hanging. Nothing here downloads it.
        Write-Log "WARNING: Microsoft Edge WebView2 Runtime was not found on this computer. Sangam installs normally, but its window needs that free Microsoft runtime to open. Install 'Microsoft Edge WebView2 Runtime' from Microsoft (developer.microsoft.com/en-us/microsoft-edge/webview2), then open Sangam."
    }

    # --- Find the built app -------------------------------------------
    if (-not $SourceDir) {
        if (Test-Path -LiteralPath (Join-Path $PSScriptRoot "Sangam.exe")) {
            $SourceDir = $PSScriptRoot
        } else {
            # desktop\install -> Sangam folder -> dist\Sangam
            $Root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..\..")).Path
            $SourceDir = Join-Path $Root "dist\Sangam"
        }
    }
    if ((Test-Path -LiteralPath $SourceDir) -and
        -not (Get-Item -LiteralPath $SourceDir -Force).PSIsContainer) {
        Fail "The built app path $SourceDir is a file, not a folder. Build Sangam with desktop\build-desktop.bat, then run this installer again."
    }
    $SourceExe = Join-Path $SourceDir "Sangam.exe"
    if (-not (Test-Path -LiteralPath $SourceExe)) {
        Fail "Sangam.exe was not found in $SourceDir. Build it first with desktop\build-desktop.bat, then run this installer again."
    }
    $SourceDir = (Resolve-Path -LiteralPath $SourceDir).Path
    Write-Log "Built app:  $SourceDir"
    Write-Log "Install to: $InstallDir"

    # Overlap in either direction is destructive: clearing the
    # install folder would delete the source (or the source copy
    # would swallow the install). Refuse plainly, change nothing.
    if ((Test-WithinDir $SourceDir $InstallDir) -or
        (Test-WithinDir $InstallDir $SourceDir)) {
        Fail "The built app folder and the install folder overlap ($SourceDir / $InstallDir). Build Sangam in its own folder with desktop\build-desktop.bat, then run this installer again."
    }
    # Same for the set-aside folder: healing/restoring it would
    # delete a built app that lived inside it (or swallow the
    # set-aside data into the copy).
    if ((Test-WithinDir $SourceDir $PreserveDir) -or
        (Test-WithinDir $PreserveDir $SourceDir)) {
        Fail "The built app folder and the set-aside data folder overlap ($SourceDir / $PreserveDir). Build Sangam in its own folder with desktop\build-desktop.bat, then run this installer again."
    }

    # The install folder and the set-aside folder must be real
    # folders. If either is a file or a link/junction, clearing
    # or restoring through it would touch whatever it points at.
    # The parent Programs folder itself must be a real folder:
    # a file there made the copy stage fail with a raw error
    # and "run again to repair" advice that could never work,
    # and a link there would install into whatever it points
    # at while every message named the Programs path.
    $ProgramsDir = Join-Path $env:LOCALAPPDATA "Programs"
    if (Test-Path -LiteralPath $ProgramsDir) {
        $ProgramsItem = Get-Item -LiteralPath $ProgramsDir -Force
        if (-not $ProgramsItem.PSIsContainer) {
            Fail "The Programs folder path $ProgramsDir is a file, not a folder. Move that file away yourself, then run this installer again."
        }
        if ($ProgramsItem.Attributes -band [System.IO.FileAttributes]::ReparsePoint) {
            Fail "The Programs folder $ProgramsDir is a link or junction, so the installer will not install through it. Replace it with a real folder yourself, then run this installer again."
        }
    }
    foreach ($Pair in @(@($InstallDir, "install"),
                        @($PreserveDir, "set-aside data"))) {
        if (Test-Path -LiteralPath $Pair[0]) {
            $Item = Get-Item -LiteralPath $Pair[0] -Force
            if (-not $Item.PSIsContainer) {
                Fail "The $($Pair[1]) folder path $($Pair[0]) is a file, not a folder. Move that file away yourself, then run this installer again."
            }
            if ($Item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) {
                Fail "The $($Pair[1]) folder $($Pair[0]) is a link or junction, so the installer will not clear or restore through it. Replace it with a real folder yourself, then run this installer again."
            }
        }
    }
    Assert-DataShapes $SourceDir "the built app folder"
    Assert-DataShapes $InstallDir "the install folder"
    Assert-DataShapes $PreserveDir "the set-aside data folder"
    # Both copies of the same data item (one in the install
    # folder, one set aside) cannot be merged by guessing:
    # restoring the set-aside copy used to delete the install
    # folder copy silently, and either could be the newer one
    # (an uninstall that kept data names both folders). The
    # build scripts already refuse this shape plainly; do the
    # same here, before anything is changed.
    foreach ($Item in $DataItems) {
        if ((Test-Path -LiteralPath (Join-Path $InstallDir $Item)) -and
            (Test-Path -LiteralPath (Join-Path $PreserveDir $Item))) {
            Fail "both the install folder and the set-aside folder contain $Item ($InstallDir and $PreserveDir), so the installer will not guess which copy is yours and delete the other. Move one copy somewhere safe yourself, then run this installer again."
        }
    }

    # --- The build must be complete, not just have an .exe ------------
    foreach ($Needed in $NeededFiles) {
        $NeededPath = Join-Path $SourceDir $Needed
        if (-not (Test-Path -LiteralPath $NeededPath)) {
            Fail "The built app in $SourceDir is incomplete (missing $Needed). Rebuild it with desktop\build-desktop.bat, then run this installer again."
        }
        if ((Get-Item -LiteralPath $NeededPath -Force).PSIsContainer -or
            (Get-Item -LiteralPath $NeededPath -Force).Length -eq 0) {
            Fail "$Needed in $SourceDir is empty, so the build did not finish. Rebuild it with desktop\build-desktop.bat, then run this installer again."
        }
    }
    # Which source data would actually be copied in (only when
    # neither the install nor the set-aside folder has it)?
    $WillCopyData = @()
    foreach ($Item in $DataItems) {
        if ((Test-Path -LiteralPath (Join-Path $SourceDir $Item)) -and
            -not (Test-Path -LiteralPath (Join-Path $InstallDir $Item)) -and
            -not (Test-Path -LiteralPath (Join-Path $PreserveDir $Item))) {
            $WillCopyData += $Item
        }
    }
    # Scan the whole build, not just its top level: a junction
    # nested in _internal would make the copy pull in (or loop
    # through) some other folder, and a file whose installed
    # path passes the Windows 259-character limit would fail
    # halfway through the copy. Refuse both before changing
    # anything. Data that will not be copied is not scanned.
    $LongestRelative = 0
    try {
        $SourceEntries = @(Get-TreeEntries $SourceDir)
    } catch {
        Fail "The installer could not read every file in the built app folder $SourceDir ($($_.Exception.Message)). Rebuild it with desktop\build-desktop.bat, then run this installer again."
    }
    foreach ($Entry in $SourceEntries) {
        $Relative = $Entry.FullName.Substring($SourceDir.Length).TrimStart("\")
        $TopName = ($Relative -split "\\")[0]
        if (($DataItems -contains $TopName) -and
            ($WillCopyData -notcontains $TopName)) { continue }
        if ($Entry.Attributes -band [System.IO.FileAttributes]::ReparsePoint) {
            Fail "The built app folder contains a link or junction ($Relative), which a normal build never has. Unzip/build Sangam in a fresh folder, then run this installer again."
        }
        if (($Relative.Length + 1) -gt $LongestRelative) {
            $LongestRelative = $Relative.Length + 1
        }
    }
    if (($InstallDir.Length + $LongestRelative) -gt 259) {
        Fail "The install path would be too long for Windows: $InstallDir plus the longest built-app file name is $($InstallDir.Length + $LongestRelative) characters (limit 259). Nothing was installed. You can still open the portable copy by double-clicking Sangam.exe in the dist\Sangam folder; send install.log if you need help installing."
    }

    # --- The uninstaller must travel with the install ------------------
    # Checked now, before anything is replaced - finding this out
    # after the copy left a program with no way to uninstall it.
    $UninstallerSource = Join-Path $PSScriptRoot "uninstall-sangam.ps1"
    if (-not (Test-Path -LiteralPath $UninstallerSource)) {
        Fail "uninstall-sangam.ps1 was not found next to this installer ($PSScriptRoot), so nothing was installed. Run the installer from the Sangam folder's desktop\install."
    }
    # Present is not enough: a folder, empty file or link here
    # would be copied and registered as the uninstaller, and
    # Settings -> Apps would then point at something that
    # cannot uninstall anything.
    $UninstallerItem = Get-Item -LiteralPath $UninstallerSource -Force
    if ($UninstallerItem.PSIsContainer -or
        ($UninstallerItem.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -or
        $UninstallerItem.Length -eq 0) {
        Fail "uninstall-sangam.ps1 next to this installer is a folder, empty, or a link, so nothing was installed. Run the installer from the Sangam folder's desktop\install."
    }

    # --- Version for Settings -> Apps ---------------------------------
    if (-not $Version) {
        $Version = "1.0.0"
        $VersionRead = $false
        $ConfigPy = Join-Path $PSScriptRoot "..\..\mainfiles\backend\config.py"
        if (Test-Path -LiteralPath $ConfigPy) {
            $Pattern = '^\s*APP_VERSION\s*=\s*["'']([^"'']+)["'']'
            $Match = Select-String -LiteralPath $ConfigPy -Pattern $Pattern |
                Select-Object -First 1
            if ($Match) {
                $Version = $Match.Matches[0].Groups[1].Value
                $VersionRead = $true
            }
        }
        if (-not $VersionRead) {
            Write-Log "WARNING: could not read the Sangam version, so Settings -> Apps will show $Version."
        }
    }
    if ($Version -notmatch '^\d+(\.\d+){1,3}$') {
        # P51B121-D: do not echo the typed version back (it is
        # refused precisely because it is not version-shaped).
        Fail "The version given does not look like a version number (for example 1.0.0), so it is not repeated here. Nothing was installed. Run the installer with -Version 1.0.0 to choose the version shown in Settings -> Apps."
    }

    # --- Refuse to replace or copy from a running Sangam --------------
    if ((Get-RunningSangamIn $InstallDir) -or (Get-RunningSangamIn $SourceDir)) {
        Fail "Sangam is open right now. Close the Sangam window, then run this installer again. Your data is untouched."
    }

    # --- Shortcut folders must be usable before we copy ---------------
    try {
        Ensure-Dir $StartMenuDir
    } catch {
        Fail "The Start menu folder ($StartMenuDir) could not be used: $($_.Exception.Message) Nothing was installed. Restart Windows, then run this installer again; if it keeps happening, send install.log for help."
    }
    if ([string]::IsNullOrWhiteSpace($DesktopDir) -or
        -not (Test-Path -LiteralPath $DesktopDir) -or
        -not (Get-Item -LiteralPath $DesktopDir -Force).PSIsContainer) {
        # Do not create a Desktop folder that Windows did not
        # provide; the Start menu shortcut is the required one.
        Write-Log "WARNING: Windows did not provide a usable Desktop folder, so no Desktop shortcut will be made. The Start menu shortcut and Windows Search will still work."
        $DesktopDir = ""
    } else {
        $DesktopShortcut = Join-Path $DesktopDir "Sangam.lnk"
        if ((Test-Path -LiteralPath $DesktopShortcut) -and
            (Get-Item -LiteralPath $DesktopShortcut -Force).PSIsContainer) {
            Write-Log "WARNING: $DesktopShortcut is a folder, so no Desktop shortcut will be made. The Start menu shortcut and Windows Search will still work."
            $DesktopDir = ""
        }
    }
    $StartMenuShortcut = Join-Path $StartMenuDir "Sangam.lnk"
    if ((Test-Path -LiteralPath $StartMenuShortcut) -and
        (Get-Item -LiteralPath $StartMenuShortcut -Force).PSIsContainer) {
        Fail "The Start menu shortcut path $StartMenuShortcut is a folder, so the shortcut cannot be made. Move that folder away yourself, then run this installer again."
    }
    # Creating the shortcut object now proves it works before the
    # program files are replaced, not after.
    try {
        $Shell = New-Object -ComObject WScript.Shell
    } catch {
        Fail "Windows could not create shortcuts on this computer: $($_.Exception.Message) Nothing was installed. Restart Windows, then run this installer again; if it keeps happening, send install.log for help."
    }

    $IsUpdate = Test-Path -LiteralPath (Join-Path $InstallDir "Sangam.exe")
    if ($IsUpdate) {
        Write-Log "Sangam is already installed - updating it. Your data is kept."
    }
    if (Test-Path -LiteralPath $InstallDir) {
        $ReplacedAll = @(Get-ChildItem -LiteralPath $InstallDir -Force |
            Where-Object { $DataItems -notcontains $_.Name })
        $Replaced = @($ReplacedAll | Select-Object -First 20 |
            ForEach-Object { $_.Name })
        if ($Replaced.Count -gt 0) {
            $ReplacedMore = ""
            if ($ReplacedAll.Count -gt $Replaced.Count) {
                $ReplacedMore = ", and $($ReplacedAll.Count - $Replaced.Count) more"
            }
            Write-Log "Everything in the install folder except SangamData and .env will be replaced: $($Replaced -join ', ')$ReplacedMore"
        }
    }

    # --- Enough free disk space, checked before clearing anything -----
    # On update the old program files are cleared first, so their
    # size counts as space that will be freed; your data is only
    # moved aside on the same drive and needs no extra space.
    try {
        $SourceProgramBytes = Get-TreeBytes $SourceDir $DataItems
        $SourceDataBytes = 0L
        foreach ($Item in $WillCopyData) {
            $DataPath = Join-Path $SourceDir $Item
            if ((Get-Item -LiteralPath $DataPath -Force).PSIsContainer) {
                $SourceDataBytes += Get-TreeBytes $DataPath
            } else {
                $SourceDataBytes += [long](Get-Item -LiteralPath $DataPath -Force).Length
            }
        }
        $OldProgramBytes = Get-TreeBytes $InstallDir $DataItems
    } catch {
        Fail "The installer could not read every file it needs to measure ($($_.Exception.Message)). Nothing was installed. Close programs using those files, then run this installer again."
    }
    $SourceBytes = $SourceProgramBytes + $SourceDataBytes
    try {
        $DriveRoot = [System.IO.Path]::GetPathRoot($InstallDir)
        $FreeBytes = (New-Object System.IO.DriveInfo($DriveRoot)).AvailableFreeSpace
    } catch {
        $FreeBytes = $null
        Write-Log "Note: free disk space could not be checked; continuing."
    }
    if ($null -ne $FreeBytes -and
        ($FreeBytes + $OldProgramBytes) -lt ($SourceBytes + 10MB)) {
        $NeedGb = "{0:N1}" -f ($SourceBytes / 1GB)
        $FreeGb = "{0:N1}" -f ($FreeBytes / 1GB)
        Fail "There is not enough free disk space to install Sangam (needs about $NeedGb GB, only $FreeGb GB free). Free some space, then run this installer again. Nothing was installed."
    }

    # --- Copy program files, preserving data --------------------------
    # Move existing data aside first (same drive, instant), copy the
    # new program over, then move the data back. If anything fails
    # midway, the data is still whole in the preserve folder and the
    # message below says exactly where.
    $script:Stage = "while copying the program files"
    Ensure-Dir $InstallDir
    if (Test-Path -LiteralPath $PreserveDir) {
        # Left over from an interrupted earlier install. It is
        # restored only where the install folder has no copy of
        # that item: both copies present was refused plainly in
        # preflight (P51B124-D), so nothing is replaced here.
        Write-Log "Found data set aside by an earlier interrupted install - putting it back first. Nothing already in the install folder is replaced."
        foreach ($Item in $DataItems) {
            $Saved = Join-Path $PreserveDir $Item
            $Target = Join-Path $InstallDir $Item
            # No same-named install-folder copy can exist here:
            # that shape was refused plainly above, so restoring
            # never deletes data to make room.
            if ((Test-Path -LiteralPath $Saved) -and
                -not (Test-Path -LiteralPath $Target)) {
                Move-Item -LiteralPath $Saved -Destination $Target
            }
        }
        Clear-PreserveDir
    }

    $MovedAside = @()
    $script:CopiedDataItems = @()
    try {
        Ensure-Dir $PreserveDir
        foreach ($Item in $DataItems) {
            $Existing = Join-Path $InstallDir $Item
            if (Test-Path -LiteralPath $Existing) {
                Move-Item -LiteralPath $Existing -Destination (Join-Path $PreserveDir $Item)
                $MovedAside += $Item
            }
        }

        # Clear old program files (data is safely aside now). A
        # file that cannot be removed (locked by antivirus or a
        # program still holding it) must stop the install here -
        # silently leaving it would mix old and new program
        # files and still claim success.
        foreach ($Child in (Get-ChildItem -LiteralPath $InstallDir -Force)) {
            Remove-TreeItem $Child.FullName
        }
        $Leftovers = @(Get-ChildItem -LiteralPath $InstallDir -Force)
        if ($Leftovers.Count -gt 0) {
            $Names = ($Leftovers | Select-Object -First 5 |
                ForEach-Object { $_.Name }) -join ", "
            throw "old program files could not be removed ($Names; $($Leftovers.Count) in all). Close Sangam and any program using those files, wait a moment for antivirus, then run this installer again"
        }

        # Copy the new build in. Source data is copied only when
        # the install has none - that is the portable-to-installed
        # move; an update never overwrites installed data.
        $script:CopiedDataItems = @()
        Get-ChildItem -LiteralPath $SourceDir -Force | ForEach-Object {
            if ($DataItems -contains $_.Name) {
                if ($MovedAside -notcontains $_.Name) {
                    # Recorded BEFORE the copy: if Copy-Item
                    # dies halfway, the partial copy in the
                    # install folder must be removed (see the
                    # catch below), or a re-run would keep that
                    # partial copy as "your data" and never copy
                    # the complete original from here again.
                    $script:CopiedDataItems += $_.Name
                    Copy-Item -LiteralPath $_.FullName `
                        -Destination (Join-Path $InstallDir $_.Name) -Recurse -Force
                    Write-Log "Copied your existing $($_.Name) from the built-app folder."
                } else {
                    # P51B95-D: both places had data and the
                    # installed copy won - say so plainly, or the
                    # user believes the portable data moved in.
                    Write-Log "Kept the $($_.Name) already in the install folder; the one in the built-app folder was NOT copied over it."
                }
            } else {
                Copy-Item -LiteralPath $_.FullName `
                    -Destination (Join-Path $InstallDir $_.Name) -Recurse -Force
            }
        }
    } catch {
        $CopyError = $_.Exception.Message
        # Remove any data copied in from the built-app folder
        # during THIS run: it may be a partial copy, the
        # complete original is still in the built-app folder,
        # and leaving the partial copy would make a re-run
        # keep it as your data instead of copying again.
        # Data moved aside from the install folder is not in
        # this list and is restored just below, untouched.
        foreach ($Item in @($script:CopiedDataItems)) {
            $Partial = Join-Path $InstallDir $Item
            if (Test-Path -LiteralPath $Partial) {
                try {
                    Remove-TreeItem $Partial
                } catch {
                    Write-Log "WARNING: the incomplete copy of $Item in $InstallDir could not be removed. Delete that $Item yourself before running this installer again, or the incomplete copy will be kept as your data. Your complete original is still in $SourceDir."
                }
            }
        }
        # Put the data back before reporting failure.
        foreach ($Item in $MovedAside) {
            $Saved = Join-Path $PreserveDir $Item
            $Target = Join-Path $InstallDir $Item
            if ((Test-Path -LiteralPath $Saved) -and
                -not (Test-Path -LiteralPath $Target)) {
                try {
                    Move-Item -LiteralPath $Saved -Destination $Target -ErrorAction Stop
                } catch { }
            }
        }
        if (Test-Path -LiteralPath $PreserveDir) {
            $StillAside = @($DataItems | Where-Object {
                Test-Path -LiteralPath (Join-Path $PreserveDir $_) })
            if ($StillAside.Count -gt 0) {
                Write-Log "WARNING: your data could not be put back automatically."
                Write-Log "It is safe in $PreserveDir - move $($StillAside -join ' and ')"
                Write-Log "from there into $InstallDir yourself."
            } else {
                # Only other files remain: they are not Sangam
                # data and are kept, not deleted (and the
                # warning above would have been false).
                Clear-PreserveDir
            }
        }
        Fail "copying the program files failed: $CopyError"
    }

    # Data back in place.
    foreach ($Item in $MovedAside) {
        $Saved = Join-Path $PreserveDir $Item
        $Target = Join-Path $InstallDir $Item
        if (Test-Path -LiteralPath $Saved) {
            if (Test-Path -LiteralPath $Target) { Remove-TreeItem $Target }
            Move-Item -LiteralPath $Saved -Destination $Target
        }
    }
    Clear-PreserveDir
    foreach ($Item in $MovedAside) {
        if (-not (Test-Path -LiteralPath (Join-Path $InstallDir $Item))) {
            Fail "your data item $Item could not be put back into $InstallDir. Check $PreserveDir and your backups before opening Sangam."
        }
    }
    if ($MovedAside.Count -gt 0) {
        Write-Log "Your data was kept: $($MovedAside -join ', ')."
    }
    foreach ($Item in @($script:CopiedDataItems)) {
        $FromPath = Join-Path $SourceDir $Item
        $ToPath = Join-Path $InstallDir $Item
        if ((Get-Item -LiteralPath $FromPath -Force).PSIsContainer) {
            $FromBytes = Get-TreeBytes $FromPath
            $ToBytes = Get-TreeBytes $ToPath
        } else {
            $FromBytes = [long](Get-Item -LiteralPath $FromPath -Force).Length
            $ToBytes = [long](Get-Item -LiteralPath $ToPath -Force).Length
        }
        if ($FromBytes -ne $ToBytes) {
            # Same partial-copy trap as the copy catch: remove
            # the incomplete copy so a re-run copies the
            # complete original again instead of keeping this.
            $IncompleteRemoved = $true
            try {
                Remove-TreeItem $ToPath
            } catch {
                $IncompleteRemoved = $false
            }
            if ($IncompleteRemoved) {
                Fail "copying your $Item from the built-app folder was incomplete ($ToBytes of $FromBytes bytes), so the incomplete copy was removed. Your complete original is still in $SourceDir. Run this installer again to copy it."
            } else {
                Fail "copying your $Item from the built-app folder was incomplete ($ToBytes of $FromBytes bytes) and the incomplete copy in $InstallDir could not be removed. Delete that $Item yourself, then run this installer again. Your complete original is still in $SourceDir."
            }
        }
    }

    # --- Verify what actually arrived, not just the .exe --------------
    $InstalledExe = Join-Path $InstallDir "Sangam.exe"
    foreach ($Needed in $NeededFiles) {
        $InstalledNeeded = Join-Path $InstallDir $Needed
        if (-not (Test-Path -LiteralPath $InstalledNeeded)) {
            Fail "$Needed did not arrive in $InstallDir, so the install is incomplete. Your data was kept."
        }
        if ((Get-Item -LiteralPath $InstalledNeeded -Force).PSIsContainer -or
            (Get-Item -LiteralPath $InstalledNeeded -Force).Length -eq 0) {
            Fail "$Needed arrived empty in $InstallDir, so the install is incomplete. Your data was kept."
        }
    }
    # Total-size proof, not just presence: a truncated copy of a
    # large library file exists but breaks the app.
    $InstalledProgramBytes = Get-TreeBytes $InstallDir $DataItems
    if ($InstalledProgramBytes -ne $SourceProgramBytes) {
        Fail "the copied program size ($InstalledProgramBytes bytes) does not match the built app ($SourceProgramBytes bytes), so the install is incomplete. Your data was kept."
    }

    # --- Uninstaller travels with the install -------------------------
    $script:Stage = "while finishing the install (shortcuts and registration)"
    foreach ($Name in @("uninstall-sangam.ps1", "uninstall-sangam.bat")) {
        $From = Join-Path $PSScriptRoot $Name
        if (Test-Path -LiteralPath $From) {
            $FromItem = Get-Item -LiteralPath $From -Force
            if ($FromItem.PSIsContainer -or
                ($FromItem.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -or
                $FromItem.Length -eq 0) {
                Write-Log "WARNING: $Name next to this installer is a folder, empty, or a link, so it was not copied into the install folder."
            } else {
                Copy-Item -LiteralPath $From -Destination (Join-Path $InstallDir $Name) -Force
            }
        } else {
            Write-Log "WARNING: $Name was not found next to this installer, so it was not copied into the install folder."
        }
    }
    $Uninstaller = Join-Path $InstallDir "uninstall-sangam.ps1"
    if (-not (Test-Path -LiteralPath $Uninstaller)) {
        Fail "the uninstaller could not be copied into $InstallDir, so Sangam was not registered."
    }
    if ((Get-Item -LiteralPath $Uninstaller -Force).PSIsContainer -or
        (Get-Item -LiteralPath $Uninstaller -Force).Length -eq 0) {
        Fail "the uninstaller arrived empty in $InstallDir, so Sangam was not registered."
    }

    # --- The installed app must really start -------------------------
    # P51B91-D: the build runs Sangam.exe --check, but the copy
    # was only proved by total size. Run the INSTALLED exe's own
    # start check (no window) before shortcuts/registration call
    # this Done; its output goes in install.log either way, so a
    # WebView2-absent line is never lost. Data is already back
    # in place and is not touched by the check beyond the
    # startup-log line a first open would write anyway.
    Write-Log "Checking the installed app really starts (Sangam.exe --check)..."
    # GetTempPath, not $env:TEMP (never validated here): a
    # missing or relative TEMP made Join-Path throw under
    # ErrorActionPreference Stop and a healthy install was
    # reported failed after the copy, every retry the same.
    $CheckDir = [System.IO.Path]::GetTempPath()
    $CheckOut = Join-Path $CheckDir ("sangam-check-" + [Guid]::NewGuid().ToString("N") + ".out")
    $CheckErr = Join-Path $CheckDir ("sangam-check-" + [Guid]::NewGuid().ToString("N") + ".err")
    $CheckFailure = $null
    try {
        $Check = Start-Process -FilePath $InstalledExe -ArgumentList "--check" `
            -WorkingDirectory $InstallDir -PassThru -WindowStyle Hidden `
            -RedirectStandardOutput $CheckOut -RedirectStandardError $CheckErr
        # Cache the handle: ExitCode can read empty after
        # WaitForExit in Windows PowerShell 5.1 (build lesson).
        $null = $Check.Handle
        if (-not $Check.WaitForExit(60000)) {
            try { $Check.Kill(); [void]$Check.WaitForExit(5000) } catch { }
            $CheckFailure = "the installed Sangam.exe did not finish its start check within 60 seconds, so the install is not finished. Your data was kept. Run this installer again; if it keeps happening, send install.log for help"
        } elseif ($Check.ExitCode -ne 0) {
            $CheckFailure = "the installed Sangam.exe failed its start check (exit code $($Check.ExitCode)), so the install is not finished. Your data was kept. Run this installer again; if it keeps happening, send install.log for help"
        }
    } catch {
        $CheckFailure = "the installed Sangam.exe could not be run for its start check ($($_.Exception.Message)), so the install is not finished. Your data was kept. Run this installer again; if it keeps happening, send install.log for help"
    }
    foreach ($CheckFile in @($CheckOut, $CheckErr)) {
        if (Test-Path -LiteralPath $CheckFile) {
            foreach ($CheckLine in @(Get-Content -LiteralPath $CheckFile -ErrorAction SilentlyContinue)) {
                Write-Log "  check: $CheckLine"
            }
            Remove-Item -LiteralPath $CheckFile -Force -ErrorAction SilentlyContinue
        }
    }
    if ($CheckFailure) { Fail $CheckFailure }
    Write-Log "Start check passed."

    # --- Shortcuts: Desktop + Start menu (Search finds Sangam) --------
    # IconLocation points at the installed exe's own icon (the
    # current Sangam logo the build embeds), index 0.
    $ShortcutPaths = @((Join-Path $StartMenuDir "Sangam.lnk"))
    if ($DesktopDir) { $ShortcutPaths += (Join-Path $DesktopDir "Sangam.lnk") }
    foreach ($ShortcutPath in $ShortcutPaths) {
        $IsDesktopShortcut = $DesktopDir -and
            ($ShortcutPath -eq (Join-Path $DesktopDir "Sangam.lnk"))
        $ShortcutFailed = $false
        try {
            if (Test-Path -LiteralPath $ShortcutPath) {
                $Existing = Get-Item -LiteralPath $ShortcutPath -Force
                if ($Existing.Attributes -band
                        [System.IO.FileAttributes]::ReparsePoint) {
                    # A link where the shortcut belongs: saving
                    # would write through it into its target.
                    # Remove the link only, then create a real
                    # shortcut file.
                    Remove-TreeItem $ShortcutPath
                } else {
                    # Replacing a shortcut that opened another
                    # copy (for example portable Sangam) is the
                    # install taking the Sangam name for Search,
                    # but it must not happen silently.
                    try {
                        $OldTarget = $Shell.CreateShortcut(
                            $ShortcutPath).TargetPath
                        if ($OldTarget -and
                            -not (Test-WithinDir $OldTarget $InstallDir)) {
                            Write-Log "WARNING: the shortcut $ShortcutPath pointed at another copy of Sangam; it was replaced so it now opens the installed Sangam."
                        }
                    } catch { }
                    if ($Existing.Attributes -band
                        ([System.IO.FileAttributes]::ReadOnly -bor
                         [System.IO.FileAttributes]::Hidden -bor
                         [System.IO.FileAttributes]::System)) {
                    # A hidden/system shortcut file stays
                    # invisible on the Desktop and in the Start
                    # menu after Save, so Done would promise a
                    # shortcut nobody can see. Clear all three.
                    $Existing.Attributes = $Existing.Attributes -band
                        (-bnot ([System.IO.FileAttributes]::ReadOnly -bor
                                [System.IO.FileAttributes]::Hidden -bor
                                [System.IO.FileAttributes]::System))
                    }
                }
            }
            $Shortcut = $Shell.CreateShortcut($ShortcutPath)
            $Shortcut.TargetPath = $InstalledExe
            # CreateShortcut loads an existing shortcut, so
            # fields not set here survive an update: stale
            # Arguments would make Search/Desktop open Sangam
            # with an old command (or a foreign one), a stale
            # Hotkey would keep grabbing that key combination,
            # and a minimized WindowStyle would open Sangam
            # hidden in the taskbar.
            $Shortcut.Arguments = ""
            $Shortcut.Hotkey = ""
            $Shortcut.WindowStyle = 1
            $Shortcut.WorkingDirectory = $InstallDir
            $Shortcut.IconLocation = "$InstalledExe,0"
            $Shortcut.Description = "Sangam - your all-in-one AI workspace"
            $Shortcut.Save()
            $SavedItem = Get-Item -LiteralPath $ShortcutPath -Force
            if ($SavedItem.Attributes -band
                    ([System.IO.FileAttributes]::Hidden -bor
                     [System.IO.FileAttributes]::System)) {
                $SavedItem.Attributes = $SavedItem.Attributes -band
                    (-bnot ([System.IO.FileAttributes]::Hidden -bor
                            [System.IO.FileAttributes]::System))
            }
        } catch {
            if ($IsDesktopShortcut) {
                # The Desktop shortcut is optional (an unusable
                # Desktop folder is only a warning above): its
                # failure must not fail the whole install before
                # the Start menu shortcut and registration.
                Write-Log "WARNING: the Desktop shortcut could not be made ($($_.Exception.Message)). The Start menu shortcut and Windows Search will still work."
                $DesktopDir = ""
                $ShortcutFailed = $true
            } else {
                Fail "the shortcut $ShortcutPath could not be saved: $($_.Exception.Message) Your data was kept. Close any program using that shortcut, then run this installer again - it repairs a partly finished install."
            }
        }
        if ($ShortcutFailed) { continue }
        # Read it back: an old shortcut left pointing somewhere
        # else must not pass as a successful install.
        $ShortcutOk = Test-Path -LiteralPath $ShortcutPath
        if ($ShortcutOk) {
            $Check = $Shell.CreateShortcut($ShortcutPath)
            $CheckItem = Get-Item -LiteralPath $ShortcutPath -Force
            # IconLocation StartsWith, not exact: a comma in
            # the user path makes the ",0" suffix ambiguous.
            $ShortcutOk = -not (
                $Check.TargetPath -ne $InstalledExe -or
                $Check.Arguments -or
                $Check.WindowStyle -ne 1 -or
                $Check.WorkingDirectory -ne $InstallDir -or
                -not $Check.IconLocation.StartsWith($InstalledExe,
                    [StringComparison]::OrdinalIgnoreCase) -or
                $Check.IconLocation -notmatch "Sangam\.exe" -or
                $Check.Hotkey -or
                $Check.Description -ne
                    "Sangam - your all-in-one AI workspace" -or
                ($CheckItem.Attributes -band
                    ([System.IO.FileAttributes]::Hidden -bor
                     [System.IO.FileAttributes]::System)))
        }
        if (-not $ShortcutOk) {
            if ($IsDesktopShortcut) {
                Write-Log "WARNING: the Desktop shortcut does not point at the installed Sangam, so it was not promised. The Start menu shortcut and Windows Search will still work."
                $DesktopDir = ""
                continue
            }
            Fail "the shortcut $ShortcutPath does not point at the installed Sangam ($InstalledExe)."
        }
        Write-Log "Shortcut: $ShortcutPath"
    }

    # A pinned taskbar shortcut is your choice, so it is never
    # created here - but if one already points at the installed
    # Sangam, repair it like the Start menu shortcut, or the
    # taskbar would keep opening Sangam with stale arguments, a
    # stale hotkey, a minimized window or a hidden file. A pin
    # pointing at another copy (for example portable) is left
    # exactly as it is, and a pin that cannot be repaired is a
    # warning: the Start menu/Search shortcut already works.
    $PinnedShortcut = Join-Path $env:APPDATA "Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar\Sangam.lnk"
    if (Test-Path -LiteralPath $PinnedShortcut) {
        try {
            $PinnedItem = Get-Item -LiteralPath $PinnedShortcut -Force
            if ($PinnedItem.PSIsContainer -or
                ($PinnedItem.Attributes -band
                 [System.IO.FileAttributes]::ReparsePoint)) {
                Write-Log "WARNING: the pinned taskbar shortcut $PinnedShortcut is a folder or link, so it was left as it is."
            } else {
                $Pinned = $Shell.CreateShortcut($PinnedShortcut)
                if ($Pinned.TargetPath -eq $InstalledExe) {
                    if ($PinnedItem.Attributes -band
                            ([System.IO.FileAttributes]::ReadOnly -bor
                             [System.IO.FileAttributes]::Hidden -bor
                             [System.IO.FileAttributes]::System)) {
                        $PinnedItem.Attributes = $PinnedItem.Attributes -band
                            (-bnot ([System.IO.FileAttributes]::ReadOnly -bor
                                    [System.IO.FileAttributes]::Hidden -bor
                                    [System.IO.FileAttributes]::System))
                    }
                    $Pinned.Arguments = ""
                    $Pinned.Hotkey = ""
                    $Pinned.WindowStyle = 1
                    $Pinned.WorkingDirectory = $InstallDir
                    $Pinned.IconLocation = "$InstalledExe,0"
                    $Pinned.Description = "Sangam - your all-in-one AI workspace"
                    $Pinned.Save()
                    $PinnedSaved = Get-Item -LiteralPath $PinnedShortcut -Force
                    if ($PinnedSaved.Attributes -band
                            ([System.IO.FileAttributes]::Hidden -bor
                             [System.IO.FileAttributes]::System)) {
                        $PinnedSaved.Attributes = $PinnedSaved.Attributes -band
                            (-bnot ([System.IO.FileAttributes]::Hidden -bor
                                    [System.IO.FileAttributes]::System))
                    }
                    Write-Log "Pinned taskbar shortcut repaired: $PinnedShortcut"
                }
            }
        } catch {
            Write-Log "WARNING: the pinned taskbar shortcut could not be repaired ($($_.Exception.Message)). Sangam still opens from the Start menu and Windows Search; unpin and pin Sangam again if the taskbar icon does not open it."
        }
    }

    # --- Register in Settings -> Apps (this user only, HKCU) ----------
    try {
        New-Item -Path $UninstallKey -Force | Out-Null
        # Stale values from an older or foreign registration
        # under this key survive the writes below unless they
        # are removed: SystemComponent=1 (or ParentKeyName /
        # ReleaseType) hides Sangam from Settings -> Apps
        # entirely, so the entry the Done message promises
        # would never be seen and could not be uninstalled
        # from there. Modify/Repair paths are stale too
        # (NoModify/NoRepair are set below).
        # Foreign/old optional values go too: a stale HelpLink
        # or URLInfoAbout points Settings at someone else's
        # page, and stale Version/MajorVersion fields disagree
        # with the DisplayVersion written below.
        $StaleNames = @("SystemComponent", "ParentKeyName",
            "ReleaseType", "WindowsInstaller", "ModifyPath",
            "RepairPath", "URLInfoAbout", "HelpLink", "Readme",
            "Contact", "InstallSource", "Version", "MajorVersion",
            "MinorVersion", "Language")
        foreach ($StaleName in $StaleNames) {
            Remove-ItemProperty -Path $UninstallKey -Name $StaleName `
                -ErrorAction SilentlyContinue
        }
    } catch {
        Fail "Sangam could not be registered in Windows Settings -> Apps: $($_.Exception.Message) Your data was kept. Run this installer again - it repairs a partly finished install."
    }
    # Program size only: files (not folders, which have no
    # Length), and not your SangamData/.env.
    try {
        $ProgramBytes = Get-TreeBytes $InstallDir $DataItems
    } catch {
        $ProgramBytes = $SourceProgramBytes
    }
    $SizeKb = [int][Math]::Min([int]::MaxValue,
        [Math]::Max(1, [Math]::Ceiling($ProgramBytes / 1KB)))
    $PowerShellExe = "powershell.exe"
    if (-not [string]::IsNullOrWhiteSpace($env:SystemRoot)) {
        $Candidate = Join-Path $env:SystemRoot `
            "System32\WindowsPowerShell\v1.0\powershell.exe"
        if (Test-Path -LiteralPath $Candidate) { $PowerShellExe = $Candidate }
    }
    $Values = @{
        DisplayName          = "Sangam"
        DisplayVersion       = $Version
        Publisher            = "Sangam"
        InstallLocation      = $InstallDir
        InstallDate          = (Get-Date -Format "yyyyMMdd")
        DisplayIcon          = "`"$InstalledExe`",0"
        UninstallString      = "`"$PowerShellExe`" -NoProfile -ExecutionPolicy Bypass -File `"$Uninstaller`""
        QuietUninstallString = "`"$PowerShellExe`" -NoProfile -ExecutionPolicy Bypass -File `"$Uninstaller`" -Quiet"
        Comments             = "Sangam - your all-in-one AI workspace. Your data (SangamData and .env) is kept when you uninstall, unless you choose to delete it."
    }
    try {
        foreach ($Name in $Values.Keys) {
            New-ItemProperty -Path $UninstallKey -Name $Name -Value $Values[$Name] `
                -PropertyType String -Force | Out-Null
        }
        foreach ($Name in @("NoModify", "NoRepair")) {
            New-ItemProperty -Path $UninstallKey -Name $Name -Value 1 `
                -PropertyType DWord -Force | Out-Null
        }
        New-ItemProperty -Path $UninstallKey -Name "EstimatedSize" -Value $SizeKb `
            -PropertyType DWord -Force | Out-Null
    } catch {
        Fail "Sangam could not be registered in Windows Settings -> Apps: $($_.Exception.Message) Your data was kept. Run this installer again - it repairs a partly finished install."
    }

    # Read the registration back: success is what Windows will
    # actually show, not what we meant to write.
    $Registered = Get-ItemProperty -Path $UninstallKey
    # Exact, not just present: an UninstallString pointing at
    # some other script, a Quiet string without -Quiet, or a
    # leftover SystemComponent hiding the entry must not pass
    # as a successful registration.
    if ($Registered.DisplayName -ne "Sangam" -or
        $Registered.DisplayVersion -ne $Version -or
        $Registered.Publisher -ne "Sangam" -or
        $Registered.InstallLocation -ne $InstallDir -or
        $Registered.InstallDate -ne $Values.InstallDate -or
        $Registered.DisplayIcon -ne $Values.DisplayIcon -or
        $Registered.DisplayIcon -notmatch "Sangam\.exe" -or
        $Registered.Comments -ne $Values.Comments -or
        (@($StaleNames | Where-Object {
            $Registered.PSObject.Properties.Name -contains $_
        }).Count -gt 0) -or
        $Registered.UninstallString -ne $Values.UninstallString -or
        $Registered.QuietUninstallString -ne $Values.QuietUninstallString -or
        $Registered.NoModify -ne 1 -or
        $Registered.NoRepair -ne 1 -or
        $Registered.EstimatedSize -ne $SizeKb -or
        $Registered.EstimatedSize -le 0 -or
        ($Registered.PSObject.Properties.Name -contains "SystemComponent") -or
        ($Registered.PSObject.Properties.Name -contains "ParentKeyName")) {
        Fail "Sangam could not be registered in Windows Settings -> Apps correctly."
    }
    Write-Log "Registered in Windows Settings -> Apps as Sangam $Version."

    Write-Log ""
    Write-Log "Done. Sangam is installed for your user:"
    Write-Log "  $InstalledExe"
    if ($DesktopDir) {
        Write-Log "Open it from the Desktop shortcut, the Start menu, or"
        Write-Log "press the Windows key and type: Sangam"
    } else {
        # No Desktop shortcut was made (warned above): do not
        # promise one in the Done message.
        Write-Log "Open it from the Start menu, or press the Windows"
        Write-Log "key and type: Sangam"
    }
    $DataThere = @($DataItems | Where-Object {
        Test-Path -LiteralPath (Join-Path $InstallDir $_) })
    if ($DataThere.Count -eq $DataItems.Count) {
        Write-Log "Your data lives in $InstallDir\SangamData (with .env beside it)."
    } elseif ($DataThere.Count -gt 0) {
        Write-Log "Your data ($($DataThere -join ' and ')) is in $InstallDir."
    } else {
        # Fresh install: neither exists until first open, so
        # do not claim data already lives there.
        Write-Log "Your data will live in $InstallDir\SangamData (with .env beside it) after you first open Sangam."
    }
    Save-Log
    Exit-InstallerLock
    Wait-BeforeClose
    exit 0
} catch {
    Fail $_.Exception.Message
}
