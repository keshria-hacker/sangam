# Uninstall Sangam (this Windows user only) - see desktop/README.md.
#
# Removes the program from %LOCALAPPDATA%\Programs\Sangam, the
# Desktop and Start menu shortcuts, and the Settings -> Apps entry.
# Your data (SangamData and .env in the install folder) is KEPT by
# default - uninstalling never silently deletes your chats, uploads,
# models or the MASTER_KEY that decrypts stored provider keys.
# Delete the data too only if you say so:
#   -RemoveData   also delete SangamData and .env (asks nothing)
#   -Quiet        no questions, no pause; keeps data unless
#                 -RemoveData is also given (Settings -> Apps uses
#                 the interactive form; -Quiet is for automation)
# Without switches, you are asked one plain question about the
# data, and the window stays open at the end so the result can be
# read. Every step is written to sangam-uninstall.log in your
# %TEMP% folder (the install folder itself may be removed).
# Set SANGAM_INSTALL_NO_PAUSE=1 to skip the final pause.
#
# Edge cases handled (batch 21 audit): paths with spaces or
# [brackets] (-LiteralPath everywhere), program files that cannot
# be removed (the uninstall then stops BEFORE removing the
# shortcuts and Settings entry, so it can be retried from
# Settings -> Apps, and says plainly what is left), junctions
# (the link goes, its target is never followed), and running
# this script from inside the folder it removes.
# Batch 22 audit added: only one install/uninstall at a time,
# nested junctions removed link-only at any depth, a data item
# that is a link is never reported as deleted, no question is
# asked when there is no window to answer in (data is kept),
# and the messages say honestly when the program was already
# gone. Everything in the install folder except SangamData
# and .env is removed - do not keep other files there.
# Batch 23 audit added: a set-aside data copy left by an
# interrupted install (.sangam-preserved beside the install
# folder) is part of "your data" - kept and named when data is
# kept, deleted too when you choose to delete your data (it
# was previously left behind either way, keys included); a
# folder sitting where a shortcut belongs is left alone
# instead of being deleted with everything in it; and the log
# never writes through a link or folder at the log path.
# P51B101-D audit added: a missing/relative TEMP no longer
# blocks uninstalling (the temp folder falls back by itself,
# like the installer), your data is deleted only after the
# program files are gone (a locked program file then leaves
# data whole for a retry), the failure message knows whether
# data was really deleted, and the Done message admits when
# a WARNING above left something for you to remove yourself.
# P51B113-D audit added: a typo'd option or stray word is
# refused in plain words before anything is removed (it used
# to die in PowerShell's raw parameter binder, and a stray
# positional word could bind to a switch), and the removed/
# kept messages name only the data that was really there
# instead of always claiming the SangamData + .env pair.
# P51B86-D audit added: the %TEMP% self-copy is cleaned up by
# the parent after the child finishes (and a missing child
# exit code is a failure, never a stale success), a Sangam
# process whose path cannot be read no longer kills the
# uninstaller with a raw access-denied error, and when only
# the set-aside copy exists the messages name that folder
# instead of claiming data is kept in the install folder.
# P51B119-D audit added: a pinned taskbar shortcut pointing
# at the installed Sangam is removed with the other
# shortcuts (it used to stay behind broken while Done said
# uninstalled; a pin pointing at another copy is kept and
# named), an unknown Desktop folder is a warning instead of
# a clean claim, the data question only says "also" when
# install-folder data really is there too, kept data with a
# wrong shape (a file named SangamData, a folder named .env)
# is not promised to work again on reinstall, and a
# truncated leftover list says how many there are in all.
# P51B124-D audit added: a Start menu or Desktop shortcut
# pointing at another copy of Sangam is kept and named (only
# the pinned shortcut had that guard; the other two were
# deleted whatever they opened), and other files left in the
# set-aside folder are named on a keep-data uninstall too,
# not only when data is deleted.
# PositionalBinding off + a catch-all: a typo'd option or a
# stray word used to die in PowerShell's raw parameter
# binder before any plain sentence could run, and a stray
# positional word could bind to a switch. Anything
# unexpected is refused plainly below, first.
[CmdletBinding(PositionalBinding = $false)]
param(
    [switch]$RemoveData,
    [switch]$Quiet,
    [switch]$FromTemp,
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$UnexpectedArguments = @()
)
# CmdletBinding brings the common parameters too; a passed
# -ErrorAction must not weaken the Stop-everywhere rule.
$ErrorActionPreference = "Stop"
$WarningPreference = "Continue"
$VerbosePreference = "SilentlyContinue"
$DebugPreference = "SilentlyContinue"
$script:Stage = "before anything was removed"
# Set only when a data item is really removed, so the failure
# message never claims data was kept after it was deleted
# (the stage text alone moves on to shortcuts afterwards).
$script:DataDeleted = $false
# WARNING lines that left something behind (a folder where a
# shortcut belongs, other files in the set-aside folder, an
# empty folder that would not go): the Done message admits
# them instead of claiming a clean uninstall.
$script:WarningsLeft = 0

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
    Write-Host "UNINSTALL FAILED: the uninstaller does not understand$WhatArguments"
    Write-Host "Nothing was removed. The options are -RemoveData and -Quiet. Check the spelling, then uninstall again."
    Wait-BeforeClose
    exit 1
}

# Plain failure for a broken environment, before any path is
# built from a missing variable.
foreach ($EnvName in @("LOCALAPPDATA", "APPDATA")) {
    $EnvValue = [Environment]::GetEnvironmentVariable($EnvName)
    if ([string]::IsNullOrWhiteSpace($EnvValue) -or
        -not [System.IO.Path]::IsPathRooted($EnvValue)) {
        Write-Host "UNINSTALL FAILED: Windows did not provide the $EnvName folder for your user."
        Write-Host "Nothing was removed. Sign in as your normal Windows user and try again."
        Wait-BeforeClose
        exit 1
    }
}
if ([string]::IsNullOrWhiteSpace($PSScriptRoot)) {
    Write-Host "UNINSTALL FAILED: run uninstall-sangam.bat by double-clicking it, or uninstall from Windows Settings -> Apps."
    Write-Host "Nothing was removed."
    Wait-BeforeClose
    exit 1
}

$InstallDir = Join-Path $env:LOCALAPPDATA "Programs\Sangam"
# Where the installer sets data aside during an update. An
# interrupted install can leave a full data copy here, so it
# counts as your data for keep/delete decisions below.
$PreserveDir = Join-Path $env:LOCALAPPDATA "Programs\.sangam-preserved"
$StartMenuShortcut = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Sangam.lnk"
$DesktopDir = [Environment]::GetFolderPath("Desktop")
$DesktopShortcut = ""
if (-not [string]::IsNullOrWhiteSpace($DesktopDir)) {
    $DesktopShortcut = Join-Path $DesktopDir "Sangam.lnk"
}
$UninstallKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Sangam"
$DataItems = @("SangamData", ".env")
# GetTempPath, not $env:TEMP: TEMP missing or relative used
# to fail the whole uninstall before anything was removed,
# even though Windows can always name a temp folder itself.
# The log and the self-copy below both live there.
$TempBase = ""
try { $TempBase = [System.IO.Path]::GetTempPath() } catch { }
if ([string]::IsNullOrWhiteSpace($TempBase) -or
    -not [System.IO.Path]::IsPathRooted($TempBase)) {
    # A relative TEMP can come back from GetTempPath as-is;
    # the standard per-user temp folder is the fallback.
    $TempBase = Join-Path $env:LOCALAPPDATA "Temp"
    try { [void][System.IO.Directory]::CreateDirectory($TempBase) } catch { }
}
$LogPath = Join-Path $TempBase "sangam-uninstall.log"

$LogLines = New-Object System.Collections.Generic.List[string]
function Write-Log([string]$Message) {
    Write-Host $Message
    $LogLines.Add($Message)
}
function Save-Log {
    try {
        if (Test-Path -LiteralPath $LogPath) {
            $LogItem = Get-Item -LiteralPath $LogPath -Force
            if ($LogItem.PSIsContainer -or
                ($LogItem.Attributes -band [System.IO.FileAttributes]::ReparsePoint)) {
                # Never write through a link or folder at the
                # log path: that would overwrite whatever the
                # link points at.
                Write-Host "WARNING: could not save the uninstall log: $LogPath is a folder or link."
                return
            }
        }
        Set-Content -LiteralPath $LogPath -Value $LogLines -Encoding UTF8
        Write-Host "Log saved: $LogPath"
    } catch {
        Write-Host "WARNING: could not save the uninstall log: $($_.Exception.Message)"
    }
}

# True when $Path is $Dir itself or inside it (separator
# boundary, so Programs\SangamBackup never matches).
function Test-WithinDir([string]$Path, [string]$Dir) {
    $P = $Path.TrimEnd("\")
    $D = $Dir.TrimEnd("\")
    return ($P -eq $D) -or
        $P.StartsWith($D + "\", [StringComparison]::OrdinalIgnoreCase)
}

# Remove a file/folder tree, but never follow a junction or
# symlink into whatever it points at.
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
        # Bottom-up, one item at a time, so a junction nested
        # inside a normal folder is removed link-only above
        # instead of Remove-Item -Recurse following it into
        # its target (a Windows PowerShell 5.1 hazard).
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

# Only one Sangam install or uninstall at a time (same lock
# name as the installer): two of them clearing the same folder
# together could each report success over the other's work.
# Acquired only after the copy-to-%TEMP% relaunch below, so
# the relaunched copy is the one that holds it.
$script:InstallerMutex = $null
$script:InstallerLockHeld = $false
function Enter-InstallerLock {
    $script:InstallerMutex = New-Object System.Threading.Mutex(
        $false, "Local\SangamInstaller")
    $Got = $false
    try {
        $Got = $script:InstallerMutex.WaitOne(0)
    } catch [System.Threading.AbandonedMutexException] {
        $Got = $true
    }
    if (-not $Got) {
        $script:LockRefused = $true
        throw "another Sangam install or uninstall is already running. Wait for it to finish, then uninstall again"
    }
    $script:InstallerLockHeld = $true
}
function Exit-InstallerLock {
    if ($script:InstallerLockHeld) {
        try { $script:InstallerMutex.ReleaseMutex() } catch { }
        $script:InstallerLockHeld = $false
    }
}

# This script normally runs from inside the folder it removes.
# Copy itself to %TEMP% and continue from there, so deleting the
# install folder cannot delete the running script halfway.
if (-not $FromTemp -and (Test-WithinDir $PSScriptRoot $InstallDir)) {
    try {
        # A fresh folder every run: a fixed %TEMP% name could be
        # overwritten by a second uninstall while this one is
        # still running from it.
        $TempDir = Join-Path $TempBase ("sangam-uninstall-" +
            [Guid]::NewGuid().ToString("N"))
        [void][System.IO.Directory]::CreateDirectory($TempDir)
        $TempCopy = Join-Path $TempDir "uninstall-sangam.ps1"
        Copy-Item -LiteralPath $PSCommandPath -Destination $TempCopy -Force
        if (-not (Test-Path -LiteralPath $TempCopy)) {
            throw "the copy in $TempBase did not arrive"
        }
    } catch {
        Write-Host "UNINSTALL FAILED: the uninstaller could not copy itself to your temp folder $TempBase ($($_.Exception.Message))."
        Write-Host "Nothing was removed. Free some space in $TempBase, or run uninstall-sangam.bat from the Sangam folder's desktop\install instead."
        Wait-BeforeClose
        exit 1
    }
    $Forward = @("-NoProfile", "-ExecutionPolicy", "Bypass",
        "-File", $TempCopy, "-FromTemp")
    if ($RemoveData) { $Forward += "-RemoveData" }
    if ($Quiet) { $Forward += "-Quiet" }
    $PowerShellExe = "powershell.exe"
    if (-not [string]::IsNullOrWhiteSpace($env:SystemRoot)) {
        $Candidate = Join-Path $env:SystemRoot `
            "System32\WindowsPowerShell\v1.0\powershell.exe"
        if (Test-Path -LiteralPath $Candidate) { $PowerShellExe = $Candidate }
    }
    $global:LASTEXITCODE = 1
    try {
        & $PowerShellExe @Forward
    } catch {
        Write-Host "UNINSTALL FAILED: PowerShell could not be started ($($_.Exception.Message))."
        Write-Host "Nothing was removed."
        Wait-BeforeClose
        exit 1
    }
    $ChildExit = $LASTEXITCODE
    if ($null -eq $ChildExit) { $ChildExit = 1 }
    # The child has finished, so its %TEMP% copy can go: every
    # uninstall used to leave a sangam-uninstall-<guid> folder
    # behind forever. Only the folder this run created, and
    # only its known contents, link-only.
    try {
        if (Test-Path -LiteralPath $TempCopy) {
            Remove-Item -LiteralPath $TempCopy -Force -ErrorAction Stop
        }
        if (Test-Path -LiteralPath $TempDir) {
            [System.IO.Directory]::Delete($TempDir, $false)
        }
    } catch { }
    exit $ChildExit
}

try {
    Enter-InstallerLock
    Write-Log "Uninstalling Sangam for your Windows user..."
    Write-Log ("Started: " + (Get-Date -Format "yyyy-MM-dd HH:mm:ss"))

    # Per-process guard: reading .Path of a Sangam run as admin
    # or by another user throws, and with ErrorActionPreference
    # Stop that killed the uninstaller with a raw access-denied
    # error even when that process was unrelated. An unreadable
    # path is skipped; locked files still stop removal plainly
    # with the Settings entry left for a retry.
    $Running = @()
    foreach ($Proc in @(Get-Process -Name "Sangam" -ErrorAction SilentlyContinue)) {
        $ProcPath = $null
        try { $ProcPath = $Proc.Path } catch { }
        if ($ProcPath -and (Test-WithinDir $ProcPath $InstallDir)) {
            $Running += $Proc
        }
    }
    if ($Running) {
        Write-Log ""
        Write-Log "UNINSTALL STOPPED: Sangam is open right now."
        Write-Log "Close the Sangam window, then uninstall again."
        Write-Log "Nothing was removed."
        Save-Log
        Exit-InstallerLock
        Wait-BeforeClose
        exit 1
    }
    if (Test-Path -LiteralPath $InstallDir) {
        $InstallItem = Get-Item -LiteralPath $InstallDir -Force
        if (-not $InstallItem.PSIsContainer) {
            throw "the install folder path $InstallDir is a file, not a folder, so nothing was removed. Move that file away yourself, then uninstall again"
        }
        if ($InstallItem.Attributes -band [System.IO.FileAttributes]::ReparsePoint) {
            throw "the install folder $InstallDir is a link or junction, so the uninstaller will not delete through it. Nothing was removed. Remove the link and its target yourself, then uninstall again to clear the shortcuts and Settings entry"
        }
    }
    if (Test-Path -LiteralPath $PreserveDir) {
        $PreserveItem = Get-Item -LiteralPath $PreserveDir -Force
        if (-not $PreserveItem.PSIsContainer) {
            throw "the set-aside data folder path $PreserveDir is a file, not a folder, so nothing was removed. Move that file away yourself, then uninstall again"
        }
        if ($PreserveItem.Attributes -band [System.IO.FileAttributes]::ReparsePoint) {
            throw "the set-aside data folder $PreserveDir is a link or junction, so the uninstaller will not delete through it. Nothing was removed. Remove the link and its target yourself, then uninstall again"
        }
    }

    $DataPresent = @()
    foreach ($Item in $DataItems) {
        if (Test-Path -LiteralPath (Join-Path $InstallDir $Item)) {
            $DataPresent += $Item
        }
    }
    $PreserveDataPresent = @()
    foreach ($Item in $DataItems) {
        if (Test-Path -LiteralPath (Join-Path $PreserveDir $Item)) {
            $PreserveDataPresent += $Item
        }
    }
    $HasData = ($DataPresent.Count + $PreserveDataPresent.Count) -gt 0
    # Kept data only works again on reinstall when SangamData
    # is a real folder and .env a real file - the installer
    # refuses other shapes plainly - so the kept messages
    # below must not promise a working restore for one.
    $DataShapesOk = $true
    foreach ($Base in @($InstallDir, $PreserveDir)) {
        foreach ($Item in $DataItems) {
            $ShapePath = Join-Path $Base $Item
            if (-not (Test-Path -LiteralPath $ShapePath)) { continue }
            $ShapeItem = Get-Item -LiteralPath $ShapePath -Force
            if ($ShapeItem.Attributes -band
                    [System.IO.FileAttributes]::ReparsePoint) {
                $DataShapesOk = $false
            }
            if ($Item -eq "SangamData" -and -not $ShapeItem.PSIsContainer) {
                $DataShapesOk = $false
            }
            if ($Item -eq ".env" -and $ShapeItem.PSIsContainer) {
                $DataShapesOk = $false
            }
        }
    }
    if ($HasData -and -not $RemoveData -and -not $Quiet) {
        $Redirected = $false
        try { $Redirected = [Console]::IsInputRedirected } catch { }
        if ($Redirected) {
            # No window to answer in: never hang or fail on a
            # question nobody can see - keep the data.
            Write-Log "Keeping your data (there is no window to ask in)."
        } else {
            Write-Host ""
            Write-Host "Your Sangam data (chats, uploads, models and keys) is in:"
            if ($DataPresent.Count -gt 0) {
                Write-Host "  $InstallDir"
            }
            if ($PreserveDataPresent.Count -gt 0) {
                if ($DataPresent.Count -gt 0) {
                    Write-Host "A set-aside copy from an interrupted install is also in:"
                } else {
                    Write-Host "A set-aside copy from an interrupted install is in:"
                }
                Write-Host "  $PreserveDir"
            }
            $Answer = Read-Host "Delete your data too? Type YES to delete it, or just press Enter to keep it"
            $Answer = "$Answer".Trim()
            if ($Answer -eq "YES") {
                $RemoveData = $true
            } else {
                Write-Log "Keeping your data."
            }
        }
    } elseif ($HasData -and $Quiet -and -not $RemoveData) {
        # Only the set-aside copy existing is not data kept in
        # the install folder (that folder is named just below).
        if ($DataPresent.Count -gt 0) {
            Write-Log "Quiet mode: keeping your data in $InstallDir ($($DataPresent -join ' and '))."
        } else {
            Write-Log "Quiet mode: keeping your set-aside data copy (named below)."
        }
    }

    if (-not $RemoveData -and $PreserveDataPresent.Count -gt 0) {
        Write-Log "Keeping the set-aside data copy too, in:"
        Write-Log "  $PreserveDir"
        if ($DataShapesOk) {
            Write-Log "(Reinstalling Sangam restores it; delete that folder"
            Write-Log "yourself when you are sure you do not need it.)"
        } else {
            Write-Log "WARNING: some kept data has the wrong shape (SangamData"
            Write-Log "must be a folder and .env a file, neither a link), so"
            Write-Log "reinstalling will refuse it until you fix that yourself."
        }
    }
    if (-not $RemoveData -and (Test-Path -LiteralPath $PreserveDir)) {
        # Other files in the set-aside folder are not Sangam
        # data and stay either way - name them on a keep-data
        # uninstall too, or Done claims a clean uninstall over
        # a folder the user was never told about. An empty
        # set-aside folder is Sangam's own and simply goes.
        $PreserveOthers = @(Get-ChildItem -LiteralPath $PreserveDir -Force |
            Where-Object { $DataItems -notcontains $_.Name })
        if ($PreserveOthers.Count -gt 0) {
            $script:WarningsLeft += 1
            Write-Log "WARNING: other files were left in $PreserveDir - they are not Sangam data, so they were not deleted."
        } elseif ($PreserveDataPresent.Count -eq 0) {
            try { Remove-TreeItem $PreserveDir } catch { }
        }
    }
    if ($RemoveData) {
        foreach ($Item in $DataPresent) {
            $DataItem = Get-Item -LiteralPath (Join-Path $InstallDir $Item) -Force
            if ($DataItem.Attributes -band [System.IO.FileAttributes]::ReparsePoint) {
                throw "your data item $Item is a link or junction, so deleting it here would only remove the link and leave the real data behind. Nothing was removed. Delete the link's target yourself, then uninstall again keeping data"
            }
        }
        foreach ($Item in $PreserveDataPresent) {
            $DataItem = Get-Item -LiteralPath (Join-Path $PreserveDir $Item) -Force
            if ($DataItem.Attributes -band [System.IO.FileAttributes]::ReparsePoint) {
                throw "your set-aside data item $Item is a link or junction, so deleting it here would only remove the link and leave the real data behind. Nothing was removed. Delete the link's target yourself, then uninstall again keeping data"
            }
        }
    }

    $DidSomething = $false
    $RemovedChildren = 0

    # Program files first, shortcuts and the Settings entry
    # last: if a program file cannot be removed (locked by
    # antivirus or another program), the uninstall stops with
    # the Settings entry still present, so it can simply be
    # retried from Settings -> Apps. The old order removed the
    # entry first and then silently left files behind while
    # claiming success.
    if (Test-Path -LiteralPath $InstallDir) {
        $script:Stage = "while removing the program files"
        if ($RemoveData) {
            $script:Stage = "while removing the program and your data"
        }
        # Two passes, program first and your data last (second
        # pass below): deleting data mixed in with the program
        # meant one locked program file could fail the
        # uninstall after your data was already gone. Now a
        # locked program file stops the uninstall with your
        # data still whole and the Settings entry still there
        # for a retry.
        foreach ($Child in (Get-ChildItem -LiteralPath $InstallDir -Force)) {
            if ($DataItems -contains $Child.Name) { continue }
            Remove-TreeItem $Child.FullName
            $DidSomething = $true
            $RemovedChildren += 1
        }
        $Leftovers = @(Get-ChildItem -LiteralPath $InstallDir -Force |
            Where-Object { $DataItems -notcontains $_.Name })
        if ($Leftovers.Count -gt 0) {
            $Names = ($Leftovers | Select-Object -First 5 |
                ForEach-Object { $_.Name }) -join ", "
            throw "some program files could not be removed ($Names; $($Leftovers.Count) in all), so your data was not deleted. Close Sangam and any program using those files, wait a moment for antivirus, then uninstall again from Windows Settings -> Apps"
        }
        if ($RemoveData) {
            foreach ($Item in $DataPresent) {
                # Before, not after: a locked file halfway
                # through the tree means some data is already
                # deleted, and the failure message must say so.
                $script:DataDeleted = $true
                Remove-TreeItem (Join-Path $InstallDir $Item)
                if (Test-Path -LiteralPath (Join-Path $InstallDir $Item)) {
                    throw "your data item $Item could not be removed from $InstallDir. Close any program using those files, then uninstall again from Windows Settings -> Apps"
                }
                $DidSomething = $true
                $RemovedChildren += 1
            }
        }
        if ($RemoveData) {
            if ($RemovedChildren -gt 0 -and $DataPresent.Count -gt 0) {
                Write-Log "Removed the program and your data: $InstallDir"
            } elseif ($RemovedChildren -gt 0) {
                # No data was there: do not claim it was deleted.
                Write-Log "Removed the program: $InstallDir (no Sangam data was there to delete.)"
            } else {
                Write-Log "The program and data were already gone: $InstallDir"
            }
        } elseif ($DataPresent.Count -gt 0) {
            # Prove the data really survived, do not just say so.
            # (Only the set-aside copy existing is NOT data kept
            # in this folder - that case falls through below and
            # the set-aside folder was already named above.)
            foreach ($Item in $DataPresent) {
                if (-not (Test-Path -LiteralPath (Join-Path $InstallDir $Item))) {
                    throw "your data item $Item is missing after removing the program - check $InstallDir and your backups"
                }
            }
            if ($RemovedChildren -gt 0) {
                Write-Log "Removed the program. Your data is kept in:"
            } else {
                Write-Log "The program files were already gone. Your data is kept in:"
            }
            Write-Log "  $InstallDir"
            if ($DataShapesOk) {
                Write-Log "($($DataPresent -join ' and ') - reinstall Sangam and it"
                Write-Log "will use this data again, or delete the folder"
                Write-Log "yourself when you are sure.)"
            } else {
                Write-Log "WARNING: some kept data has the wrong shape (SangamData"
                Write-Log "must be a folder and .env a file, neither a link), so"
                Write-Log "reinstalling will refuse it until you fix that yourself."
            }
        } elseif ($RemovedChildren -gt 0) {
            Write-Log "Removed the program: $InstallDir"
        } else {
            Write-Log "The program folder was already empty: $InstallDir"
        }
        # Remove the now-empty folder itself when no data is
        # kept in it; a leftover empty folder is a warning,
        # not a failed uninstall.
        if ($RemoveData -or $DataPresent.Count -eq 0) {
            try { Remove-TreeItem $InstallDir } catch { }
            if (-not (Test-Path -LiteralPath $InstallDir)) {
                $DidSomething = $true
            } else {
                $script:WarningsLeft += 1
                Write-Log "WARNING: the empty folder $InstallDir could not be removed. You can delete it yourself."
            }
        }
    } else {
        Write-Log "The program folder was already gone: $InstallDir"
    }

    # The set-aside copy goes only after the install folder
    # was handled: if removing the program failed above, this
    # copy is still whole and the uninstall can be retried.
    # Only the data pair is removed from it - anything else a
    # person left in that folder is theirs and stays.
    if ($RemoveData -and (Test-Path -LiteralPath $PreserveDir)) {
        $script:Stage = "while removing the program and your data"
        foreach ($Item in $PreserveDataPresent) {
            $script:DataDeleted = $true
            Remove-TreeItem (Join-Path $PreserveDir $Item)
            if (Test-Path -LiteralPath (Join-Path $PreserveDir $Item)) {
                throw "the set-aside data item $Item could not be removed from $PreserveDir. Close any program using those files, then uninstall again from Windows Settings -> Apps"
            }
            $DidSomething = $true
        }
        if ($PreserveDataPresent.Count -gt 0) {
            Write-Log "Removed the set-aside data copy: $PreserveDir"
        }
        if (@(Get-ChildItem -LiteralPath $PreserveDir -Force).Count -eq 0) {
            try { Remove-TreeItem $PreserveDir } catch { }
        } else {
            $script:WarningsLeft += 1
            Write-Log "WARNING: other files were left in $PreserveDir - they are not Sangam data, so they were not deleted."
        }
    }

    $script:Stage = "while removing the shortcuts and Settings entry"
    foreach ($Shortcut in @($StartMenuShortcut, $DesktopShortcut)) {
        if ($Shortcut -and (Test-Path -LiteralPath $Shortcut)) {
            $ShortcutItem = Get-Item -LiteralPath $Shortcut -Force
            if ($ShortcutItem.PSIsContainer -and
                -not ($ShortcutItem.Attributes -band [System.IO.FileAttributes]::ReparsePoint)) {
                # A real folder where the shortcut belongs is
                # not Sangam's to delete with everything in it
                # (the installer likewise refuses/warns). A
                # link is removed link-only below.
                $script:WarningsLeft += 1
                Write-Log "WARNING: $Shortcut is a folder, so it was left as it is. Delete that folder yourself if you do not need it."
                continue
            }
            # A shortcut opening another copy (for example
            # portable Sangam) is yours, like a pin pointing
            # elsewhere: keep and name it instead of deleting
            # it while Done says uninstalled. One that cannot
            # be read is kept with a warning for the same
            # reason - it cannot be proved to be this install's.
            if (-not ($ShortcutItem.Attributes -band
                    [System.IO.FileAttributes]::ReparsePoint)) {
                $ShortcutTarget = $null
                $TargetUnreadable = $false
                try {
                    $ShortcutShell = New-Object -ComObject WScript.Shell
                    $ShortcutTarget = $ShortcutShell.CreateShortcut(
                        $Shortcut).TargetPath
                } catch { $TargetUnreadable = $true }
                if ($TargetUnreadable) {
                    $script:WarningsLeft += 1
                    Write-Log "WARNING: the shortcut $Shortcut could not be read, so it was left as it is. Delete it yourself if it no longer opens Sangam."
                    continue
                }
                if ($ShortcutTarget -and
                        -not (Test-WithinDir $ShortcutTarget $InstallDir)) {
                    Write-Log "Kept the shortcut $Shortcut - it points at another copy of Sangam ($ShortcutTarget), not the installed one."
                    continue
                }
            }
            # Remove-TreeItem, not Remove-Item: a link sitting
            # where the shortcut should be must not prompt (a
            # quiet uninstall must never ask) or be followed.
            Remove-TreeItem $Shortcut
            if (Test-Path -LiteralPath $Shortcut) {
                throw "the shortcut $Shortcut could not be removed"
            }
            Write-Log "Removed shortcut: $Shortcut"
            $DidSomething = $true
        }
    }

    if (-not $DesktopShortcut) {
        # Windows gave no Desktop folder, so a Desktop
        # shortcut could not even be looked for: Done must
        # not claim a clean uninstall over a possible
        # leftover shortcut.
        $script:WarningsLeft += 1
        Write-Log "WARNING: Windows did not provide a Desktop folder, so a Desktop shortcut could not be checked or removed. If a Sangam shortcut is on your Desktop, delete it yourself."
    }

    # A pinned taskbar shortcut pointing at the installed
    # Sangam would stay behind broken (clicking it says the
    # program is missing) while Done said uninstalled, so it
    # goes with the other shortcuts. A pin pointing at
    # another copy is yours and stays, named plainly.
    $PinnedShortcut = Join-Path $env:APPDATA "Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar\Sangam.lnk"
    if (Test-Path -LiteralPath $PinnedShortcut) {
        try {
            $PinnedItem = Get-Item -LiteralPath $PinnedShortcut -Force
            if ($PinnedItem.PSIsContainer -or
                ($PinnedItem.Attributes -band
                 [System.IO.FileAttributes]::ReparsePoint)) {
                $script:WarningsLeft += 1
                Write-Log "WARNING: $PinnedShortcut is a folder or link, so it was left as it is. Delete it yourself if you do not need it."
            } else {
                $PinnedShell = New-Object -ComObject WScript.Shell
                $PinnedTarget = $PinnedShell.CreateShortcut($PinnedShortcut).TargetPath
                if ($PinnedTarget -and
                        (Test-WithinDir $PinnedTarget $InstallDir)) {
                    Remove-TreeItem $PinnedShortcut
                    if (Test-Path -LiteralPath $PinnedShortcut) {
                        throw "the pinned taskbar shortcut could not be removed"
                    }
                    Write-Log "Removed the pinned taskbar shortcut: $PinnedShortcut"
                    $DidSomething = $true
                } elseif ($PinnedTarget) {
                    Write-Log "Kept the pinned taskbar shortcut: it points at another copy of Sangam ($PinnedTarget), not the installed one."
                } else {
                    $script:WarningsLeft += 1
                    Write-Log "WARNING: the pinned taskbar shortcut $PinnedShortcut does not say where it points, so it was left as it is. Delete it yourself if it no longer opens Sangam."
                }
            }
        } catch {
            $script:WarningsLeft += 1
            Write-Log "WARNING: the pinned taskbar shortcut $PinnedShortcut could not be checked or removed ($($_.Exception.Message)). Delete it yourself if it no longer opens Sangam."
        }
    }

    if (Test-Path $UninstallKey) {
        Remove-Item $UninstallKey -Recurse -Force
        if (Test-Path $UninstallKey) {
            throw "the Settings -> Apps entry could not be removed"
        }
        Write-Log "Removed the Settings -> Apps entry."
        $DidSomething = $true
    }

    Write-Log ""
    if ($script:WarningsLeft -gt 0) {
        Write-Log "Done. Sangam is uninstalled for your user, but read"
        Write-Log "the WARNING lines above: something was left for you"
        Write-Log "to remove yourself."
    } elseif ($DidSomething) {
        Write-Log "Done. Sangam is uninstalled for your user."
    } else {
        Write-Log "Done. Sangam was already uninstalled for your user; nothing needed removing."
    }
    Save-Log
    Exit-InstallerLock
    Wait-BeforeClose
    exit 0
} catch {
    Write-Log ""
    Write-Log "UNINSTALL FAILED: $($_.Exception.Message)"
    if ($script:DataDeleted) {
        Write-Log "This happened $script:Stage, so some of your data"
        Write-Log "may already be deleted. Check $InstallDir and"
        Write-Log "your backups."
    } elseif ($script:Stage -eq "before anything was removed") {
        Write-Log "Nothing was removed, and your data (SangamData and"
        Write-Log ".env) was not deleted."
    } else {
        Write-Log "This happened $script:Stage, so the uninstall may"
        Write-Log "be partly finished, but your data (SangamData and"
        Write-Log ".env) was not deleted. Uninstall again from"
        Write-Log "Windows Settings -> Apps to finish."
    }
    if (-not $script:LockRefused) {
        # On a lock refusal the other uninstaller owns the log
        # file; do not overwrite it from this window.
        Write-Log "Send sangam-uninstall.log from your temp folder $TempBase if"
        Write-Log "you need help."
        Save-Log
    }
    Exit-InstallerLock
    Wait-BeforeClose
    exit 1
}
