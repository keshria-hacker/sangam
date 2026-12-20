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
# The window stays open at the end (success or failure) so the
# result can be read, and every step is written to install.log in
# the install folder. Set SANGAM_INSTALL_NO_PAUSE=1 to skip the
# final pause (automation). Options:
#   -SourceDir <folder>  built app folder (default: ..\..\dist\Sangam
#                        next to this script's Sangam folder, or the
#                        folder this script sits in if Sangam.exe is
#                        beside it)
#   -Version <x.y.z>     version shown in Settings -> Apps
#                        (default: APP_VERSION from the source tree
#                        when present, else 1.0.0)
param(
    [string]$SourceDir = "",
    [string]$Version = ""
)
$ErrorActionPreference = "Stop"

$InstallDir = Join-Path $env:LOCALAPPDATA "Programs\Sangam"
$StartMenuDir = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"
$DesktopDir = [Environment]::GetFolderPath("Desktop")
$UninstallKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Sangam"
# The pair that must survive every update and uninstall-by-default:
# SangamData holds chats/uploads/models, .env holds the MASTER_KEY
# that decrypts stored provider keys. Never delete or overwrite.
$DataItems = @("SangamData", ".env")

function Wait-BeforeClose {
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
    # Best effort: the log must never turn a good install into a
    # failure, and on failure before the install folder exists it
    # lands next to this script instead.
    try {
        $Target = $InstallDir
        if (-not (Test-Path $Target)) { $Target = $PSScriptRoot }
        $LogPath = Join-Path $Target "install.log"
        Set-Content -Path $LogPath -Value $LogLines -Encoding UTF8
        Write-Host "Log saved: $LogPath"
    } catch {
        Write-Host "WARNING: could not save the install log: $($_.Exception.Message)"
    }
}

function Fail([string]$Message) {
    Write-Log ""
    Write-Log "INSTALL FAILED: $Message"
    Write-Log "Nothing was changed that cannot be undone: your data"
    Write-Log "(SangamData and .env) was not deleted. Send install.log"
    Write-Log "if you need help."
    Save-Log
    Wait-BeforeClose
    exit 1
}

try {
    Write-Log "Installing Sangam for your Windows user (no admin needed)..."

    # --- Find the built app -------------------------------------------
    if (-not $SourceDir) {
        if (Test-Path (Join-Path $PSScriptRoot "Sangam.exe")) {
            $SourceDir = $PSScriptRoot
        } else {
            # desktop\install -> Sangam folder -> dist\Sangam
            $Root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
            $SourceDir = Join-Path $Root "dist\Sangam"
        }
    }
    $SourceExe = Join-Path $SourceDir "Sangam.exe"
    if (-not (Test-Path $SourceExe)) {
        Fail "Sangam.exe was not found in $SourceDir. Build it first with desktop\build-desktop.bat, then run this installer again."
    }
    $SourceDir = (Resolve-Path $SourceDir).Path
    Write-Log "Built app:  $SourceDir"
    Write-Log "Install to: $InstallDir"

    if ($SourceDir -eq $InstallDir) {
        Fail "The built app is already in the install folder. Nothing to do."
    }

    # --- Version for Settings -> Apps ---------------------------------
    if (-not $Version) {
        $Version = "1.0.0"
        $ConfigPy = Join-Path $PSScriptRoot "..\..\mainfiles\backend\config.py"
        if (Test-Path $ConfigPy) {
            $Match = Select-String -Path $ConfigPy -Pattern 'APP_VERSION\s*=\s*"([^"]+)"' |
                Select-Object -First 1
            if ($Match) { $Version = $Match.Matches[0].Groups[1].Value }
        }
    }

    # --- Refuse to replace a running Sangam ---------------------------
    $Running = Get-Process -Name "Sangam" -ErrorAction SilentlyContinue |
        Where-Object { $_.Path -and $_.Path.StartsWith($InstallDir, [StringComparison]::OrdinalIgnoreCase) }
    if ($Running) {
        Fail "Sangam is open right now. Close the Sangam window, then run this installer again. Your data is untouched."
    }

    $IsUpdate = Test-Path (Join-Path $InstallDir "Sangam.exe")
    if ($IsUpdate) {
        Write-Log "Sangam is already installed - updating it. Your data is kept."
    }

    # --- Copy program files, preserving data --------------------------
    # Move existing data aside first (same drive, instant), copy the
    # new program over, then move the data back. If anything fails
    # midway, the data is still whole in the preserve folder and the
    # message below says exactly where.
    New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null
    $PreserveDir = Join-Path $env:LOCALAPPDATA "Programs\.sangam-preserved"
    if (Test-Path $PreserveDir) {
        # Left over from an interrupted earlier install: its data is
        # the newest copy, so it wins over anything in InstallDir.
        Write-Log "Found data set aside by an earlier interrupted install - restoring it first."
        foreach ($Item in $DataItems) {
            $Saved = Join-Path $PreserveDir $Item
            $Target = Join-Path $InstallDir $Item
            if (Test-Path $Saved) {
                if (Test-Path $Target) { Remove-Item $Target -Recurse -Force }
                Move-Item $Saved $Target
            }
        }
        Remove-Item $PreserveDir -Recurse -Force -ErrorAction SilentlyContinue
    }

    $MovedAside = @()
    try {
        New-Item -ItemType Directory -Path $PreserveDir -Force | Out-Null
        foreach ($Item in $DataItems) {
            $Existing = Join-Path $InstallDir $Item
            if (Test-Path $Existing) {
                Move-Item $Existing (Join-Path $PreserveDir $Item)
                $MovedAside += $Item
            }
        }

        # Clear old program files (data is safely aside now), then
        # copy the new build in. Source data is copied only when the
        # install has none - that is the portable-to-installed move.
        Get-ChildItem $InstallDir -Force |
            Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
        Get-ChildItem $SourceDir -Force | ForEach-Object {
            if ($DataItems -contains $_.Name) {
                if ($MovedAside -notcontains $_.Name) {
                    Copy-Item $_.FullName (Join-Path $InstallDir $_.Name) -Recurse -Force
                    Write-Log "Copied your existing $($_.Name) from the built-app folder."
                }
            } else {
                Copy-Item $_.FullName (Join-Path $InstallDir $_.Name) -Recurse -Force
            }
        }
    } catch {
        $CopyError = $_.Exception.Message
        # Put the data back before reporting failure.
        foreach ($Item in $MovedAside) {
            $Saved = Join-Path $PreserveDir $Item
            $Target = Join-Path $InstallDir $Item
            if ((Test-Path $Saved) -and -not (Test-Path $Target)) {
                try { Move-Item $Saved $Target -ErrorAction Stop } catch { }
            }
        }
        if (Test-Path $PreserveDir) {
            if ((Get-ChildItem $PreserveDir -Force | Measure-Object).Count -eq 0) {
                Remove-Item $PreserveDir -Force -ErrorAction SilentlyContinue
            } else {
                Write-Log "WARNING: your data could not be put back automatically."
                Write-Log "It is safe in $PreserveDir - move SangamData and .env"
                Write-Log "from there into $InstallDir yourself."
            }
        }
        Fail "copying the program files failed: $CopyError"
    }

    # Data back in place.
    foreach ($Item in $MovedAside) {
        $Saved = Join-Path $PreserveDir $Item
        $Target = Join-Path $InstallDir $Item
        if (Test-Path $Saved) {
            if (Test-Path $Target) { Remove-Item $Target -Recurse -Force }
            Move-Item $Saved $Target
        }
    }
    Remove-Item $PreserveDir -Recurse -Force -ErrorAction SilentlyContinue
    if ($MovedAside.Count -gt 0) {
        Write-Log "Your data was kept: $($MovedAside -join ', ')."
    }

    $InstalledExe = Join-Path $InstallDir "Sangam.exe"
    if (-not (Test-Path $InstalledExe)) {
        Fail "Sangam.exe did not arrive in $InstallDir. Your data was kept; send install.log if you need help."
    }

    # --- Uninstaller travels with the install -------------------------
    foreach ($Name in @("uninstall-sangam.ps1", "uninstall-sangam.bat")) {
        $From = Join-Path $PSScriptRoot $Name
        if (Test-Path $From) {
            Copy-Item $From (Join-Path $InstallDir $Name) -Force
        }
    }
    $Uninstaller = Join-Path $InstallDir "uninstall-sangam.ps1"
    if (-not (Test-Path $Uninstaller)) {
        Fail "uninstall-sangam.ps1 was not found next to this installer, so Sangam was not registered. Re-run from the Sangam folder's desktop\install."
    }

    # --- Shortcuts: Desktop + Start menu (Search finds Sangam) --------
    $Shell = New-Object -ComObject WScript.Shell
    foreach ($ShortcutPath in @(
            (Join-Path $StartMenuDir "Sangam.lnk"),
            (Join-Path $DesktopDir "Sangam.lnk"))) {
        $Shortcut = $Shell.CreateShortcut($ShortcutPath)
        $Shortcut.TargetPath = $InstalledExe
        $Shortcut.WorkingDirectory = $InstallDir
        $Shortcut.IconLocation = "$InstalledExe,0"
        $Shortcut.Description = "Sangam - your all-in-one AI workspace"
        $Shortcut.Save()
        Write-Log "Shortcut: $ShortcutPath"
    }

    # --- Register in Settings -> Apps (this user only, HKCU) ----------
    New-Item -Path $UninstallKey -Force | Out-Null
    $SizeKb = [int]((Get-ChildItem $InstallDir -Recurse -Force -ErrorAction SilentlyContinue |
        Measure-Object -Property Length -Sum).Sum / 1KB)
    $Values = @{
        DisplayName          = "Sangam"
        DisplayVersion       = $Version
        Publisher            = "Sangam"
        InstallLocation      = $InstallDir
        DisplayIcon          = "$InstalledExe,0"
        UninstallString      = "powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$Uninstaller`""
        QuietUninstallString = "powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$Uninstaller`" -Quiet"
        Comments             = "Sangam - your all-in-one AI workspace. Your data (SangamData and .env) is kept when you uninstall, unless you choose to delete it."
    }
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
    Write-Log "Registered in Windows Settings -> Apps as Sangam $Version."

    Write-Log ""
    Write-Log "Done. Sangam is installed for your user:"
    Write-Log "  $InstalledExe"
    Write-Log "Open it from the Desktop shortcut, the Start menu, or"
    Write-Log "press the Windows key and type: Sangam"
    Write-Log "Your data lives in $InstallDir\SangamData (with .env beside it)."
    Save-Log
    Wait-BeforeClose
    exit 0
} catch {
    Fail $_.Exception.Message
}
