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
param(
    [switch]$RemoveData,
    [switch]$Quiet,
    [switch]$FromTemp
)
$ErrorActionPreference = "Stop"

$InstallDir = Join-Path $env:LOCALAPPDATA "Programs\Sangam"
$StartMenuShortcut = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Sangam.lnk"
$DesktopShortcut = Join-Path ([Environment]::GetFolderPath("Desktop")) "Sangam.lnk"
$UninstallKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Sangam"
$DataItems = @("SangamData", ".env")
$LogPath = Join-Path $env:TEMP "sangam-uninstall.log"

# This script normally runs from inside the folder it removes.
# Copy itself to %TEMP% and continue from there, so deleting the
# install folder cannot delete the running script halfway.
if (-not $FromTemp -and $PSScriptRoot -eq $InstallDir) {
    $TempCopy = Join-Path $env:TEMP "uninstall-sangam.ps1"
    Copy-Item $PSCommandPath $TempCopy -Force
    $Forward = @("-NoProfile", "-ExecutionPolicy", "Bypass",
        "-File", $TempCopy, "-FromTemp")
    if ($RemoveData) { $Forward += "-RemoveData" }
    if ($Quiet) { $Forward += "-Quiet" }
    & powershell.exe @Forward
    exit $LASTEXITCODE
}

function Wait-BeforeClose {
    if ($Quiet) { return }
    if ($env:SANGAM_INSTALL_NO_PAUSE -eq "1") { return }
    try {
        if ([Console]::IsInputRedirected) { return }
    } catch { return }
    Write-Host ""
    [void](Read-Host "Press Enter to close this window")
}

$LogLines = New-Object System.Collections.Generic.List[string]
function Write-Log([string]$Message) {
    Write-Host $Message
    $LogLines.Add($Message)
}
function Save-Log {
    try {
        Set-Content -Path $LogPath -Value $LogLines -Encoding UTF8
        Write-Host "Log saved: $LogPath"
    } catch {
        Write-Host "WARNING: could not save the uninstall log: $($_.Exception.Message)"
    }
}

try {
    Write-Log "Uninstalling Sangam for your Windows user..."

    $Running = Get-Process -Name "Sangam" -ErrorAction SilentlyContinue |
        Where-Object { $_.Path -and $_.Path.StartsWith($InstallDir, [StringComparison]::OrdinalIgnoreCase) }
    if ($Running) {
        Write-Log ""
        Write-Log "UNINSTALL STOPPED: Sangam is open right now."
        Write-Log "Close the Sangam window, then uninstall again."
        Write-Log "Nothing was removed."
        Save-Log
        Wait-BeforeClose
        exit 1
    }

    $HasData = $false
    foreach ($Item in $DataItems) {
        if (Test-Path (Join-Path $InstallDir $Item)) { $HasData = $true }
    }
    if ($HasData -and -not $RemoveData -and -not $Quiet) {
        Write-Host ""
        Write-Host "Your Sangam data (chats, uploads, models and keys) is in:"
        Write-Host "  $InstallDir"
        $Answer = Read-Host "Delete your data too? Type YES to delete it, or just press Enter to keep it"
        if ($Answer -eq "YES") {
            $RemoveData = $true
        } else {
            Write-Log "Keeping your data."
        }
    }

    foreach ($Shortcut in @($StartMenuShortcut, $DesktopShortcut)) {
        if (Test-Path $Shortcut) {
            Remove-Item $Shortcut -Force
            Write-Log "Removed shortcut: $Shortcut"
        }
    }

    if (Test-Path $UninstallKey) {
        Remove-Item $UninstallKey -Recurse -Force
        Write-Log "Removed the Settings -> Apps entry."
    }

    if (Test-Path $InstallDir) {
        if ($RemoveData) {
            Remove-Item $InstallDir -Recurse -Force
            Write-Log "Removed the program and your data: $InstallDir"
        } else {
            # Program files go; SangamData and .env stay exactly
            # where they are, so reinstalling later picks your
            # data up again.
            Get-ChildItem $InstallDir -Force |
                Where-Object { $DataItems -notcontains $_.Name } |
                Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
            if ($HasData) {
                Write-Log "Removed the program. Your data is kept in:"
                Write-Log "  $InstallDir"
                Write-Log "(SangamData and .env - reinstall Sangam and it"
                Write-Log "will use this data again, or delete the folder"
                Write-Log "yourself when you are sure.)"
            } else {
                Remove-Item $InstallDir -Recurse -Force -ErrorAction SilentlyContinue
                Write-Log "Removed the program: $InstallDir"
            }
        }
    } else {
        Write-Log "The program folder was already gone: $InstallDir"
    }

    Write-Log ""
    Write-Log "Done. Sangam is uninstalled for your user."
    Save-Log
    Wait-BeforeClose
    exit 0
} catch {
    Write-Log ""
    Write-Log "UNINSTALL FAILED: $($_.Exception.Message)"
    Write-Log "Your data (SangamData and .env) was not deleted."
    Write-Log "Send sangam-uninstall.log from your %TEMP% folder if"
    Write-Log "you need help."
    Save-Log
    Wait-BeforeClose
    exit 1
}
