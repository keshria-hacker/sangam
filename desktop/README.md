# Sangam desktop app

Sangam in its own window — double-click the icon, Sangam opens.
**The browser does not open.** No terminal window, no address to type,
no Python setup for the person using it.

This is the end-stage shell from
`docs/planning/DESKTOP_APP_REQUIREMENT.md` (option C: PyInstaller +
pywebview). The existing Sangam backend and frontend run unchanged
inside it; web mode (`start.py` / `start.bat`) still works exactly as
before for development.

## Build Sangam.exe on Windows — one line

Open the Sangam folder, open a terminal there, and run this one line:

```
desktop\build-desktop.bat
```

That is all. The first build creates a build environment, installs
Sangam's packages plus the desktop packages, and builds the app. It
takes a while the first time (Sangam is a big program) and needs
internet for the package downloads. When it finishes you get:

```
dist\Sangam\Sangam.exe
```

The build's Done message names the next step too: run
`desktop\install\install-sangam.bat` to install it so Windows
Search finds Sangam (next section), or just double-click the
portable copy. Double-click `Sangam.exe` — Sangam opens in its own window with its
own minimal title bar (minimize / maximize / close, top right, like
VS Code). To give Sangam to someone, zip the **whole** `dist\Sangam`
folder; they unzip it anywhere and double-click `Sangam.exe`. Nothing
else to install. (The window uses Microsoft's WebView2 runtime:
Windows 11 includes it and Windows 10 usually has it via Edge, but
not always. The installer warns plainly if it is missing, and Sangam
itself says so at first open instead of hanging — Microsoft's free
"Microsoft Edge WebView2 Runtime" installer is the one extra step.)

PowerShell users can run `.\desktop\build-desktop.ps1` instead — same
build. The build takes no options: a misspelled option or a stray word
after the one line is refused in plain words before anything is built
or changed, so just run the line exactly as shown. Either way the
window **stays open** at the end (success or failure) so the result
can be read, and the full log is saved as `desktop-build.log` in the
Sangam folder — send that file if a build fails. (A build refused
before it started, like that misspelled option, writes no new log;
the message in the window is the whole story.) If this copy of Sangam
is incomplete — a file the build needs is missing — the build names
that file plainly and stops before changing anything; unzip a fresh
copy into a new folder and build there. The build needs Python 3.11 or 3.12 and about 4 GB free disk;
it says so plainly and stops if either is missing. It looks for
Python through the `py` launcher first, so the Microsoft Store
`python` stub (which only opens the Store) never blocks a build
when a real Python 3.11/3.12 is installed. Note the app only
exists when `dist\Sangam\Sangam.exe` exists — files under `build\`
are packaging leftovers, not the app, and must not be opened.

**Honest limit:** PyInstaller does not cross-compile. `Sangam.exe`
must be built on Windows; a Linux or Mac machine cannot produce it.
That is why the build is one line on your own laptop. The frozen
app was proved on Linux in Phase 51 batch 21 (fresh `SangamData`:
welcome, create account, login, chat, code run, restart keeps the
account, planted private files kept out of the bundle, and the
browser does not open) — the Windows window itself is proved by
your build above.

## Install on Windows, and find Sangam in Windows Search

So Sangam installs like other desktop apps instead of living in a
build folder, double-click this one file after building:

```
desktop\install\install-sangam.bat
```

1. Sangam installs for your Windows user only, into
   `%LOCALAPPDATA%\Programs\Sangam` — **no admin rights needed**,
   nothing installed for other users, current Sangam logo as icon.
   If you used the portable `dist\Sangam` folder before, your
   existing data there is copied in on the first install.
2. Shortcuts appear in the **Start menu** and, when Windows
   provides a usable Desktop folder, on the **Desktop** too —
   the installer's final message says whether a Desktop
   shortcut was really made; a Desktop shortcut that cannot
   be made is a warning, never a failed install. A taskbar
   shortcut you pinned yourself is never created for you, but
   if it already points at the installed Sangam the installer
   repairs it like the Start menu shortcut; a pin pointing at
   another copy is left alone.
3. Press the Windows key, type **Sangam**, and Sangam appears in
   Windows Search (the Start menu shortcut is what Search finds) —
   press Enter and it opens in its own window. The browser does
   not open.
4. Sangam also appears in **Windows Settings → Apps**, like any
   other app.
5. **Updating:** build the new version, run the installer again
   over the old one. Your data (`SangamData` and `.env`, see
   "Your data" below) is kept — the installer never overwrites or
   deletes those two. Close Sangam first; the installer says so
   plainly and changes nothing if it is still open.
6. **Uninstalling:** remove Sangam from Windows Settings → Apps,
   or double-click `uninstall-sangam.bat` in the install folder.
   Uninstall removes the program, the shortcuts (including a
   pinned taskbar shortcut that points at the installed
   Sangam; a pin pointing at another copy is kept and named)
   and the Apps entry but **keeps your data** in
   `%LOCALAPPDATA%\Programs\Sangam` unless you type `YES` when it
   asks (or pass `-RemoveData`). A set-aside data copy left by an
   interrupted install (`.sangam-preserved` beside the install
   folder) counts as your data too: it is kept and named when
   data is kept, and deleted too when you choose to delete your
   data. Other files you left in that set-aside folder are not
   Sangam data and are never deleted by installing or
   uninstalling, and are named either way. A Start menu or
   Desktop shortcut that opens another copy of Sangam (for
   example the portable folder) is kept and named on
   uninstall, like a pin pointing elsewhere; replacing one
   on install is named too. If both the install folder and
   the set-aside folder contain the same data item, the
   installer refuses plainly and deletes neither copy —
   move one copy somewhere safe, then install again.
   Otherwise reinstalling later picks the kept data up again.

Both windows stay open at the end so the result can be read.
Logs: `install.log` in the install folder (or your temp folder
if the install never started), `sangam-uninstall.log` in your
temp folder — send the log if anything fails. A missing or
broken `TEMP` setting does not block installing or
uninstalling; the standard per-user temp folder is used. PowerShell users can
run the `.ps1` files beside the `.bat` files instead — same
install/uninstall. For automation, `-Quiet` asks no questions
and does not pause; a quiet uninstall still keeps your data
unless `-RemoveData` is given too. A misspelled option or a
stray word is refused in plain words before anything is
installed or removed, naming the options that do exist.
Opening Sangam again while it is already open brings the
running window to the front (no second background service on
your data).

If an install stops halfway (for example a file is locked by
antivirus), it says so plainly — the install may be
partly finished, your data is not deleted, and running the installer
again repairs and finishes it. Before changing anything, the
installer checks the build is complete, there is enough free
disk space, Sangam is closed, and the shortcuts can be made;
paths with spaces (a Windows user name like "Abhi Keshri") are
handled throughout. Only one install or uninstall runs at a
time (a second one is refused plainly), links/junctions in the
build or install folder are never followed into their target,
paths too long for Windows are refused before anything
changes, the copied program, shortcuts and Settings
registration are verified by reading them back exactly
(including clearing stale shortcut arguments and registry
values that would hide Sangam from Settings → Apps), an
incomplete first copy of portable data is removed so
re-running the installer copies it again instead of keeping
the partial copy, uninstalling deletes your data only after
the program files are gone (and only when you chose that),
and the installed app's own start check runs before the
installer says Done (its output is in `install.log`). Everything in
the install folder except `SangamData` and `.env` is replaced
on update and removed on uninstall — do not keep other files
there.

**Honest status: Windows-unproven.** These scripts
(`desktop/install/`, Phase 51 batch 20, hardened in batches 21,
22 and 23) are covered by contract tests on Linux
(`tests/test_p51b20_g.py`, `tests/test_p51b21_g.py`,
`tests/test_p51b22_g.py` and `tests/test_p51b23_g.py`:
per-user paths only, no admin,
both shortcuts, Settings → Apps registration, data kept on
update and uninstall, paths with spaces/brackets, partial-
install preflight and repair, quiet uninstall keeping data,
one install/uninstall at a time, junction and long-path
refusals, copied-program and shortcut/registration read-back)
but have **not yet been run on a real Windows machine**. Until install → Search finds Sangam →
open → update keeps data → uninstall keeps data has been checked
there, treat this section as the expected flow, not a proved
one. The one-line build above is the proved path today; the
owner has confirmed the desktop application and chat working
from it (2026-12-20).

## What is in the ZIP, and what you do (plain steps)

The ZIP you receive is the Sangam source tree: the code, this
`desktop/` shell, its build scripts and the `desktop/install/`
installer scripts, the documents and the tests. It does **not**
contain a ready-made `Sangam.exe`
(that can only be built on Windows — see the honest limit above)
and it does not contain anyone's private data, settings or keys:
no environment folders (`venv`, `.venv-linux`), no database, no
`.env`, no private keys or credentials (full exclusion list:
ZIP manifest plan in `docs/planning/HANDOVER.md` §5).

1. Unzip the ZIP into a **fresh folder** (do not unzip over an
   old Sangam folder).
2. Open a terminal in that folder and run the one line
   `desktop\build-desktop.bat`. Wait for it to finish; the first
   build needs internet and takes a while.
3. Double-click `desktop\install\install-sangam.bat` to install
   Sangam for your user, then open it from the Desktop, the Start
   menu or Windows Search (type **Sangam**). Or simply open
   `dist\Sangam\Sangam.exe` portable, as before.
4. Welcome screen → **Begin** → create your local account (or
   sign in). No API key is needed to open Sangam or use the
   no-AI tools.
5. To chat with a model: run a local model with Ollama, or paste
   a provider key yourself in Settings → Provider API Keys.
   Never send a key in chat.
6. Keep `SangamData` and `.env` together and backed up — they
   are your data. When a new ZIP arrives, repeat from step 1 and
   keep those two from the old copy.

## Build on Linux

```
desktop/build-desktop.sh
```

Produces `dist/Sangam/Sangam`. Like the Windows build it takes no
options — a misspelled option is refused in plain words before
anything is built or changed — and a missing build file, missing
Python/venv support, a package download failure or a packaging
failure each stop with a plain `BUILD FAILED` sentence and the next
step, never a raw error and silence. Linux also needs a webview
backend for the window: GTK/WebKit (`python3-gi` +
`gir1.2-webkit2-4.1` on Debian/Ubuntu) or PyQt6 + PyQt6-WebEngine.
Windows needs none of this.

## Run from source (no packaging)

With Sangam's normal environment active:

```
python -m pip install -r desktop/requirements-desktop.txt
python -m desktop
```

Useful flags: `--lan` / `--no-lan` (phone linking, same decision as
`start.py`; if both are given the last one wins), `--port 8001`
(preferred backend port), `--check` (prints the launch plan, opens
nothing). An option Sangam does not understand is refused in plain
words and is not repeated back if it could contain something private.

## How it works

- The shell starts the **same backend** `start.py` starts
  (`backend.main:app`), which already serves the Sangam frontend
  itself — so there is one local server, on `127.0.0.1:8001` when
  free. If another app holds 8001, Sangam says so plainly and uses
  a free port instead of closing your other app; your chats and
  settings are safe, though you may need to sign in again that time.
- A small splash window shows first ("Starting Sangam…", current
  logo, honest status steps, a moving loading bar — never a fake
  percentage) while Sangam starts. The main window stays hidden
  and opens only when the background service answers, the page
  serves, and the page itself is really running. Never a dead
  white window, and the splash never blocks on the backend, so
  Windows has no frozen window to call "not responding". A slow
  start says so plainly (first start can take longer); a failure
  or a timeout shows plain words on the splash with **Try again**
  (Enter) and **Close Sangam** (Esc), names the log
  (`SangamData/logs/desktop-backend.log`), and shows its last
  lines. Closing or retrying never deletes your chats or files.
  If another application holds the usual port, the splash says so
  and Sangam opens on a different port instead.
- The window is frameless with Sangam's own slim title bar, merged
  Chrome-style with Sangam's tabs in one row and minimize / maximize /
  close at the right end: drag any empty part of the row to move,
  double-click it to maximize, drag any edge to resize. The bar
  paints from Sangam's own theme, so light/dark/custom designs
  recolour it too, and it quiets down when the window is inactive.
  Window size/position are remembered — and if you unplug a monitor,
  Sangam reopens on a screen you can actually see, never off-screen.
- **Right-click the title bar** for desktop settings: Always on top,
  Start maximized, Remember window size and place, Full screen.
- **Desktop keys:** `Ctrl+T` new tab, `Ctrl+W` close the current tab
  (never the whole app), `Ctrl+Tab` / `Ctrl+Shift+Tab` switch tabs,
  `Ctrl+1`–`Ctrl+9` go to a tab, `F11` full screen (`Esc` leaves it).
  These are desktop-only — in a browser those keys belong to the
  browser — and they are listed in Sangam's Keyboard shortcuts panel
  when you run the desktop app.
- The taskbar/Alt-Tab icon is the current Sangam mark on its chalk
  tile, loaded at the exact size for your display scaling (100–500%)
  so Windows never upscales a small copy into a blur. If a shortcut
  you pinned from an older build still shows the old icon, Windows
  is serving its icon cache: unpin it and pin the new `Sangam.exe`
  again.
- Login, theme and customization persist between launches (the
  webview storage lives with your Sangam data, not in a temp folder).
- Opening Sangam again while it is running brings the existing
  window to the front straight away, without a second splash —
  never a second copy fighting over your data. While it is still
  on the splash, the second click brings that splash to the
  front. Only if the existing window does not answer (or cannot
  come to the front) does a second window open on the **same**
  backend.
  If that second open asks for different phone-linking or port
  options, Sangam says plainly on the splash that they were not
  applied (close Sangam first to change them) instead of silently
  ignoring them.
  If you then close the first window (or it dies), the second window
  notices within seconds, takes over, and restarts the background
  service itself — keep using it; no need to close and reopen. The
  same happens if the first window dies and leaves its background
  service hung (alive but not answering): after about a minute of
  proven silence the second window stops that hung service — only
  when its command line proves it is Sangam's own, never a foreign
  app — and restarts it on the same port. Opening Sangam fresh
  against such a hung leftover does the same instead of starting a
  second copy against your data; if the leftover cannot be proven
  Sangam's, Sangam says so plainly and starts nothing.
- If the window itself freezes mid-session (page silent for 90
  seconds despite repeated checks — minimized windows and
  sleep/wake are never judged), Sangam reloads the page once; if
  it freezes again it reopens with a fresh window profile (you
  may need to log in again; chats and files are untouched)
  instead of sitting frozen forever. Set
  `SANGAM_SESSION_WATCHDOG_SECONDS` to change the deadline
  (45–900) or `0` to turn it off. If Sangam's background service
  dies mid-session — or hangs silent for 60 seconds despite
  repeated checks (sleep/wake is never judged; set
  `SANGAM_BACKEND_HANG_SECONDS`, 30–900, or `0` to turn the hang
  check off) — the window restarts it (up to 3 times) and
  says so plainly if it cannot. The build script also runs the
  built app's own start check before it says Done. Closing
  Sangam stops its background service, and anything that
  service itself started (a sandbox, a local engine) is
  stopped with it — even if the service had already died —
  so no leftover keeps holding your data or the port.
- Links that leave Sangam open in your browser **only when you click
  them**. Sangam itself never opens a browser, and if the desktop
  window package is missing the shell stops with a plain message
  instead of falling back to a browser.

## Your data

In the packaged app, everything that matters lives in a `SangamData`
folder **next to `Sangam.exe`**: database (`history/sangam.db`),
uploads, local models, knowledge-base store, workspace, and logs
(`SangamData/logs/desktop-backend.log` — the place to look if Sangam
ever fails to start). The `.env` file with your `MASTER_KEY` also
sits next to the exe. **Keep `SangamData` and `.env` together** — the
key decrypts your stored provider API keys.

If a piece of `SangamData` is damaged in shape — a file where a
folder belongs (`history`, `logs`, …), or a folder where a file
belongs (`.env`, the instance lock, a log) — Sangam moves that
piece aside preserved (a timestamped `.file-…` name next to it,
never deleted) and creates the real folder/file, so a damaged
shape can never stop Sangam opening on every launch.

Updating = replace the program files with the new build's, keep
`SangamData` and `.env`. Deleting the app folder deletes your data
with it, so back up `SangamData` like any important folder.
Rebuilding with `build-desktop.bat` / `build-desktop.sh` keeps them
for you: the scripts move `SangamData` and `.env` out of
`dist\Sangam` before packaging (the packager deletes that folder)
and put them back into the finished build.

Running from a source checkout moves nothing: data stays exactly
where `start.py` puts it today.

## Phone linking (QR) from the desktop app

Works the same way: turn on Settings → Devices → LAN mode, restart
Sangam, scan the QR (phone and laptop on the same Wi-Fi). Windows may
ask once to allow Sangam through the firewall — allow it on Private
networks only.

One honest difference from web mode: the desktop app always serves
plain HTTP, because a self-signed certificate cannot be shown inside
the app window without a certificate-error page. On this computer
that is fine (loopback is a trusted secure context). For the phone it
means LAN traffic is not encrypted, same as web mode without a
certificate. If encrypted LAN matters, use web mode with its
certificate for phone sessions.

## Known limits (v1, stated plainly)

- **Unsigned build:** Windows SmartScreen will warn ("Windows
  protected your PC") the first time, because the exe has no paid
  code-signing certificate. Choose "More info → Run anyway". Signing
  is a cost/identity decision, not a code problem.
- **Size:** the app folder is large (roughly 0.7–1.5 GB class)
  because Sangam's Python libraries are large. It will never be a
  small download.
- **No auto-update yet:** download/unzip the new build and keep your
  `SangamData` + `.env` (see above).
- User state lives in `SangamData`, including the LAN
  marker/certificate, gateway and extension state, setup presets,
  the app log and backups. Keep the app folder somewhere you can
  write to anyway (your own folders, not `Program Files`):
  `SangamData` and `.env` sit next to the exe.
- Skills you install yourself still live beside the shipped skills
  inside the program folder, so replacing that folder on update can
  lose them (their state/pins are in `SangamData`). A build never
  bundles the builder's own installed skills — only the shipped
  ones travel.
- Downloads, file pickers, mic/camera and notifications behave per
  WebView2 rules and deserve a real feature sweep on Windows; the
  shell enables downloads and keeps everything else in-window.
