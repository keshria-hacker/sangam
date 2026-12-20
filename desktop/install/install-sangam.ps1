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
param(
    [string]$SourceDir = "",
    [string]$Version = "",
    [switch]$Quiet
)
$ErrorActionPreference = "Stop"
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

# Plain failure for a broken environment, before any path is built
# from a missing variable (which used to give a cryptic
# "cannot bind argument" error).
foreach ($EnvName in @("LOCALAPPDATA", "APPDATA")) {
    if ([string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($EnvName))) {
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
    "_internal\frontend\assets\icon-512.png",
    "_internal\Sangam.ico")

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
    if (-not [string]::IsNullOrWhiteSpace($env:TEMP)) { $Candidates += $env:TEMP }
    $Candidates += $PSScriptRoot
    foreach ($Target in $Candidates) {
        try {
            $LogPath = Join-Path $Target "install.log"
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
        Write-Log "Nothing was changed, and your data (SangamData and"
        Write-Log ".env) was not touched."
    } else {
        Write-Log "This happened $script:Stage, so the install may be"
        Write-Log "partly finished. Your data (SangamData and .env) was"
        Write-Log "not deleted. Run this installer again - it repairs"
        Write-Log "and finishes a partly finished install."
    }
    Write-Log "Send install.log if you need help."
    Save-Log
    Wait-BeforeClose
    exit 1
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
    Remove-Item -LiteralPath $Path -Recurse -Force
}

# Total bytes under a folder, optionally skipping named
# top-level items (the data pair) and never following links.
function Get-TreeBytes([string]$Dir, [string[]]$ExcludeTop = @()) {
    $Total = 0L
    if (-not (Test-Path -LiteralPath $Dir)) { return $Total }
    foreach ($Child in (Get-ChildItem -LiteralPath $Dir -Force)) {
        if ($ExcludeTop -contains $Child.Name) { continue }
        if ($Child.Attributes -band [System.IO.FileAttributes]::ReparsePoint) { continue }
        if ($Child.PSIsContainer) {
            $Sum = (Get-ChildItem -LiteralPath $Child.FullName -Recurse -Force -File `
                -ErrorAction SilentlyContinue |
                Measure-Object -Property Length -Sum).Sum
            if ($Sum) { $Total += [long]$Sum }
        } else {
            $Total += [long]$Child.Length
        }
    }
    return $Total
}

function Get-RunningSangamIn([string]$Dir) {
    return (Get-Process -Name "Sangam" -ErrorAction SilentlyContinue |
        Where-Object { $_.Path -and (Test-WithinDir $_.Path $Dir) })
}

try {
    Write-Log "Installing Sangam for your Windows user (no admin needed)..."
    Write-Log ("Started: " + (Get-Date -Format "yyyy-MM-dd HH:mm:ss"))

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

    # --- The build must be complete, not just have an .exe ------------
    foreach ($Needed in $NeededFiles) {
        $NeededPath = Join-Path $SourceDir $Needed
        if (-not (Test-Path -LiteralPath $NeededPath)) {
            Fail "The built app in $SourceDir is incomplete (missing $Needed). Rebuild it with desktop\build-desktop.bat, then run this installer again."
        }
    }
    if ((Get-Item -LiteralPath $SourceExe).Length -eq 0) {
        Fail "Sangam.exe in $SourceDir is empty, so the build did not finish. Rebuild it with desktop\build-desktop.bat, then run this installer again."
    }
    foreach ($Child in (Get-ChildItem -LiteralPath $SourceDir -Force)) {
        if ($Child.Attributes -band [System.IO.FileAttributes]::ReparsePoint) {
            Fail "The built app folder contains a link or junction ($($Child.Name)), which a normal build never has. Unzip/build Sangam in a fresh folder, then run this installer again."
        }
    }

    # --- The uninstaller must travel with the install ------------------
    # Checked now, before anything is replaced - finding this out
    # after the copy left a program with no way to uninstall it.
    $UninstallerSource = Join-Path $PSScriptRoot "uninstall-sangam.ps1"
    if (-not (Test-Path -LiteralPath $UninstallerSource)) {
        Fail "uninstall-sangam.ps1 was not found next to this installer ($PSScriptRoot), so nothing was installed. Run the installer from the Sangam folder's desktop\install."
    }

    # --- Version for Settings -> Apps ---------------------------------
    if (-not $Version) {
        $Version = "1.0.0"
        $VersionRead = $false
        $ConfigPy = Join-Path $PSScriptRoot "..\..\mainfiles\backend\config.py"
        if (Test-Path -LiteralPath $ConfigPy) {
            $Pattern = 'APP_VERSION\s*=\s*["'']([^"'']+)["'']'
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
        Fail "The version '$Version' does not look like a version number (for example 1.0.0). Nothing was installed."
    }

    # --- Refuse to replace or copy from a running Sangam --------------
    if ((Get-RunningSangamIn $InstallDir) -or (Get-RunningSangamIn $SourceDir)) {
        Fail "Sangam is open right now. Close the Sangam window, then run this installer again. Your data is untouched."
    }

    # --- Shortcut folders must be usable before we copy ---------------
    try {
        Ensure-Dir $StartMenuDir
    } catch {
        Fail "The Start menu folder ($StartMenuDir) could not be used: $($_.Exception.Message) Nothing was installed."
    }
    if ([string]::IsNullOrWhiteSpace($DesktopDir)) {
        Write-Log "WARNING: Windows did not provide a Desktop folder, so no Desktop shortcut will be made. The Start menu shortcut and Windows Search will still work."
        $DesktopDir = ""
    } else {
        try { Ensure-Dir $DesktopDir } catch {
            Write-Log "WARNING: the Desktop folder ($DesktopDir) could not be used, so no Desktop shortcut will be made. The Start menu shortcut and Windows Search will still work."
            $DesktopDir = ""
        }
    }
    # Creating the shortcut object now proves it works before the
    # program files are replaced, not after.
    try {
        $Shell = New-Object -ComObject WScript.Shell
    } catch {
        Fail "Windows could not create shortcuts on this computer: $($_.Exception.Message) Nothing was installed."
    }

    $IsUpdate = Test-Path -LiteralPath (Join-Path $InstallDir "Sangam.exe")
    if ($IsUpdate) {
        Write-Log "Sangam is already installed - updating it. Your data is kept."
    }

    # --- Enough free disk space, checked before clearing anything -----
    # On update the old program files are cleared first, so their
    # size counts as space that will be freed; your data is only
    # moved aside on the same drive and needs no extra space.
    try {
        $SourceBytes = Get-TreeBytes $SourceDir
        $OldProgramBytes = Get-TreeBytes $InstallDir $DataItems
        $DriveRoot = [System.IO.Path]::GetPathRoot($InstallDir)
        $FreeBytes = (New-Object System.IO.DriveInfo($DriveRoot)).AvailableFreeSpace
        if (($FreeBytes + $OldProgramBytes) -lt $SourceBytes) {
            $NeedGb = "{0:N1}" -f ($SourceBytes / 1GB)
            $FreeGb = "{0:N1}" -f ($FreeBytes / 1GB)
            Fail "There is not enough free disk space to install Sangam (needs about $NeedGb GB, only $FreeGb GB free). Free some space, then run this installer again. Nothing was changed."
        }
    } catch {
        # Fail() exits; only a failed measurement lands here, and
        # a measurement problem must not block the install.
        if ($_.Exception.Message -like "*not enough free disk space*") { throw }
        Write-Log "Note: free disk space could not be checked; continuing."
    }

    # --- Copy program files, preserving data --------------------------
    # Move existing data aside first (same drive, instant), copy the
    # new program over, then move the data back. If anything fails
    # midway, the data is still whole in the preserve folder and the
    # message below says exactly where.
    $script:Stage = "while copying the program files"
    Ensure-Dir $InstallDir
    $PreserveDir = Join-Path $env:LOCALAPPDATA "Programs\.sangam-preserved"
    if (Test-Path -LiteralPath $PreserveDir) {
        # Left over from an interrupted earlier install: its data is
        # the newest copy, so it wins over anything in InstallDir.
        Write-Log "Found data set aside by an earlier interrupted install - restoring it first (it replaces any data in the install folder)."
        foreach ($Item in $DataItems) {
            $Saved = Join-Path $PreserveDir $Item
            $Target = Join-Path $InstallDir $Item
            if (Test-Path -LiteralPath $Saved) {
                if (Test-Path -LiteralPath $Target) { Remove-TreeItem $Target }
                Move-Item -LiteralPath $Saved -Destination $Target
            }
        }
        Remove-TreeItem $PreserveDir
    }

    $MovedAside = @()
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
            throw "old program files could not be removed ($Names). Close Sangam and any program using those files, wait a moment for antivirus, then run this installer again"
        }

        # Copy the new build in. Source data is copied only when
        # the install has none - that is the portable-to-installed
        # move; an update never overwrites installed data.
        Get-ChildItem -LiteralPath $SourceDir -Force | ForEach-Object {
            if ($DataItems -contains $_.Name) {
                if ($MovedAside -notcontains $_.Name) {
                    Copy-Item -LiteralPath $_.FullName `
                        -Destination (Join-Path $InstallDir $_.Name) -Recurse -Force
                    Write-Log "Copied your existing $($_.Name) from the built-app folder."
                }
            } else {
                Copy-Item -LiteralPath $_.FullName `
                    -Destination (Join-Path $InstallDir $_.Name) -Recurse -Force
            }
        }
    } catch {
        $CopyError = $_.Exception.Message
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
            if (@(Get-ChildItem -LiteralPath $PreserveDir -Force).Count -eq 0) {
                Remove-TreeItem $PreserveDir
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
        if (Test-Path -LiteralPath $Saved) {
            if (Test-Path -LiteralPath $Target) { Remove-TreeItem $Target }
            Move-Item -LiteralPath $Saved -Destination $Target
        }
    }
    if (Test-Path -LiteralPath $PreserveDir) { Remove-TreeItem $PreserveDir }
    if ($MovedAside.Count -gt 0) {
        Write-Log "Your data was kept: $($MovedAside -join ', ')."
    }

    # --- Verify what actually arrived, not just the .exe --------------
    $InstalledExe = Join-Path $InstallDir "Sangam.exe"
    foreach ($Needed in $NeededFiles) {
        if (-not (Test-Path -LiteralPath (Join-Path $InstallDir $Needed))) {
            Fail "$Needed did not arrive in $InstallDir, so the install is incomplete. Your data was kept."
        }
    }

    # --- Uninstaller travels with the install -------------------------
    $script:Stage = "while finishing the install (shortcuts and registration)"
    foreach ($Name in @("uninstall-sangam.ps1", "uninstall-sangam.bat")) {
        $From = Join-Path $PSScriptRoot $Name
        if (Test-Path -LiteralPath $From) {
            Copy-Item -LiteralPath $From -Destination (Join-Path $InstallDir $Name) -Force
        } else {
            Write-Log "WARNING: $Name was not found next to this installer, so it was not copied into the install folder."
        }
    }
    $Uninstaller = Join-Path $InstallDir "uninstall-sangam.ps1"
    if (-not (Test-Path -LiteralPath $Uninstaller)) {
        Fail "the uninstaller could not be copied into $InstallDir, so Sangam was not registered."
    }

    # --- Shortcuts: Desktop + Start menu (Search finds Sangam) --------
    # IconLocation points at the installed exe's own icon (the
    # current Sangam logo the build embeds), index 0.
    $ShortcutPaths = @((Join-Path $StartMenuDir "Sangam.lnk"))
    if ($DesktopDir) { $ShortcutPaths += (Join-Path $DesktopDir "Sangam.lnk") }
    foreach ($ShortcutPath in $ShortcutPaths) {
        $Shortcut = $Shell.CreateShortcut($ShortcutPath)
        $Shortcut.TargetPath = $InstalledExe
        $Shortcut.WorkingDirectory = $InstallDir
        $Shortcut.IconLocation = "$InstalledExe,0"
        $Shortcut.Description = "Sangam - your all-in-one AI workspace"
        $Shortcut.Save()
        if (-not (Test-Path -LiteralPath $ShortcutPath)) {
            Fail "the shortcut $ShortcutPath could not be created."
        }
        Write-Log "Shortcut: $ShortcutPath"
    }

    # --- Register in Settings -> Apps (this user only, HKCU) ----------
    New-Item -Path $UninstallKey -Force | Out-Null
    # Program size only: files (not folders, which have no
    # Length), and not your SangamData/.env.
    $ProgramBytes = Get-TreeBytes $InstallDir $DataItems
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

    # Read the registration back: success is what Windows will
    # actually show, not what we meant to write.
    $Registered = Get-ItemProperty -Path $UninstallKey
    if ($Registered.DisplayName -ne "Sangam" -or
        $Registered.DisplayVersion -ne $Version -or
        -not $Registered.UninstallString) {
        Fail "Sangam could not be registered in Windows Settings -> Apps correctly."
    }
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
