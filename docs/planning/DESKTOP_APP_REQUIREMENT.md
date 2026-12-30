# Desktop app requirement — recorded, NOT started (P39-DESKTOP-RECORD)

> **Status update (2026-12-20, Phase 51 batch 22):** this is the
> dated 2026-12-16 requirement record, kept as history. Since
> then the shell was built (`desktop/`, PyInstaller + pywebview,
> option C below), the owner confirmed the desktop application
> and chat working (2026-12-20, not perfect), and Windows
> install + Search like Claude/Muse was built in batch 20
> and hardened in batch 21 (`desktop/install/` per-user installer
> + uninstaller, contract tests 35 passed on Linux) —
> **Windows-unproven** until run on a real Windows machine.
> Batch 21 also fixed the spec bundling bypasses (Windows-
> normalised matching, `config/` allowlist, frontend tracked
> shape, symlink guards; clean tree bundles exactly the 374
> tracked frontend+config files) and proved the frozen Linux
> first-open with a fresh `SangamData` (welcome, register, login,
> chat, code run, restart persistence, planted secrets excluded,
> browser does not open); Windows GUI/taskbar stays owner-retest
> proof (HEAD `1731978d`). Current truth:
> `desktop/README.md`, `docs/planning/HANDOVER.md` §2/§5,
> `docs/planning/RESUME.md` head. The gate text below is the
> 2026-12-16 position, superseded for the after-round-50 ZIP and
> Phase 51 desktop work by the owner's later orders recorded in
> RESUME/HANDOVER; packaging/ZIP still only on his fresh word.

Recorded 2026-12-16 ~23:08 IST. This document records a requirement and
analyses the options. It changes no code, starts no packaging, and does
not lift any gate. When the end-stage comes, this is the starting point
for the decision — not a decision already taken.

## 1. The requirement, in Abhishek's intent

Abhishek, 2026-12-16 23:08 IST (paraphrased only for grammar; intent
verbatim):

> At the end, when Sangam is perfect, Sangam should be a separate
> **desktop app in its own environment / its own window**. The browser
> must **not** open. It must **not run in the browser**.

What that means concretely:

- Double-click the Sangam icon → Sangam opens in its own window, like
  any installed Windows app (own taskbar icon, own window chrome).
- No browser tab, no `localhost` address to type or see, no terminal
  window, no `start.bat`, no Python/venv setup for the user.
- It is an **end-stage** requirement: "when Sangam is perfect" — after
  the feature/quality work, not instead of it and not now.
- Everything Sangam does today must keep working inside that window,
  including linking a phone by QR code over the same Wi-Fi.

This refines, and partly supersedes, the earlier framing. On
2026-12-07 Abhishek asked for "sangam as ide like software just click
to run"; the plan drafted 2026-12-08 (`~/workspace/sangam-ide/plan.md`,
outside the repo — see §9) split that into Stage 1 (packaging only,
double-click to run) and Stage 2 (full IDE behaviour inside Sangam),
and left the window question open ("native window vs default
browser"). The 2026-12-16 requirement answers the window question
firmly: **own window, no browser**. The IDE-behaviour question
(Stage 2) is separate and is not decided by this document.

## 2. Gate status — packaging still stands OFF

- Abhishek's standing instruction: **"No packing keep it is same
  system"** — Sangam stays running from code, the way it runs today.
- This requirement does **not** lift that gate. It records where
  Sangam should end up so today's work does not paint us into a
  corner (§8). Building an installer/shell starts only on a fresh,
  explicit instruction from Abhishek, at the end-stage he named.
- Until then: browser-run stays exactly as it is (`start.bat` /
  `start.py`, backend on `127.0.0.1:8001`, frontend on port 5500,
  browser auto-opens). Nothing in this document is a reason to change
  current startup behaviour, ports, or data locations early.

## 3. How Sangam runs today (the thing the desktop app must wrap)

Grounded in the tree at `2c18b3ed`:

- `start.py` (via `start.bat` on his laptop) prepares `.env`/venv,
  then launches two local servers: FastAPI/uvicorn backend on port
  **8001** (`127.0.0.1` normally, `0.0.0.0` when LAN mode is on) and
  the static frontend on port **5500** (`scripts/serve_frontend.py`),
  then opens the browser with `webbrowser.open(...)`.
- The frontend is plain static files (`mainfiles/frontend/`,
  186 JS files at Phase 51 close (162 at Phase 50 close), vendored libraries, zero CDN requests, PWA
  `manifest.json` + `sw.js` already present). It talks to the backend
  over HTTP `/api` (1,352 routes at Phase 51 close).
- User data lives **inside the install/repo tree** by default:
  SQLite at `mainfiles/history/sangam.db` (default `DATABASE_URL` in
  `mainfiles/backend/config.py`), uploads under `mainfiles/uploads`,
  Chroma data via `CHROMA_DB_PATH`, `.env` (with the `MASTER_KEY`
  that encrypts provider API keys) at the root, LAN certificate and
  LAN marker under `mainfiles/config/`.
- Phone linking: LAN mode binds `0.0.0.0:8001`; the phone scans a QR
  pointing at the laptop's LAN address. With a generated certificate
  the backend serves HTTPS and even the laptop's own page must use
  `https://127.0.0.1:8001` same-origin, with a one-time self-signed
  certificate warning in the browser (`start.py: open_url`).
- Dependency footprint is large (the 2026-12-08 plan measured the
  Linux venv at ~911 MB; `mainfiles/` itself is ~32 MB). The Python
  backend — not the window — is the big part of any bundle.

Key consequence: **the desktop app is a shell + bundling problem, not
a rewrite.** The UI is already web technology served locally; every
option below keeps the same frontend and the same FastAPI backend,
and differs in (a) what renders the window, and (b) how Python and
its dependencies are shipped.

## 4. Options

### A. Tauri shell (Rust) + bundled Python backend — system WebView2

A small native Tauri app opens the window using the OS webview
(**WebView2 / Edge engine on Windows**, WKWebView on macOS, WebKitGTK
on Linux). On launch it starts the bundled Python backend as a
"sidecar" process on a loopback port, waits for health, and points
the window at it. Tauri's bundler produces the installer (`.msi` /
NSIS `.exe` on Windows).

- Own window: yes, fully native feel, own icon/taskbar entry.
- Shell size: a few MB. WebView2 is preinstalled on Windows 10/11
  (evergreen runtime; installer can bootstrap it if missing) — no
  bundled Chromium.
- Python bundling: still needed — Tauri does not solve Python. The
  sidecar is a PyInstaller (or embedded-Python) build of the backend
  shipped inside the installer. Total installer size is dominated by
  Python deps either way (§5).
- Rendering consistency: the UI would render in Edge's engine on his
  laptop — close to Chrome, low surprise. But WebView2 ≠ Chrome:
  downloads, `window.open`, file pickers, clipboard, notifications,
  media capture (mic/camera for voice), and service workers behave
  per WebView2 rules and each needs a check (§8). On Linux WebKitGTK
  can lag; Windows-first makes this acceptable.
- Team cost: introduces Rust toolchain into the build (only for the
  shell; Sangam code stays Python/JS). Build must happen on Windows
  for the Windows installer (no reliable cross-compile for the
  sidecar anyway).
- Auto-update: Tauri has a built-in signed updater.
- Maturity: Tauri 2.x is production-proven for exactly this
  "web UI + sidecar" shape.

### B. Electron shell + bundled Python backend — bundled Chromium

Same shape as A, but the window is a bundled Chromium + Node runtime.

- Own window: yes; rendering identical everywhere (same Chromium on
  every OS) — the most predictable option for a large existing web UI.
- Size/RAM: +~150–200 MB installer and notably more RAM than
  WebView2, on top of the Python bundle. On a weak laptop (a stated
  Sangam target: non-AI features fully useful on weak hardware) this
  is a real cost.
- Python bundling: same sidecar problem as A (PyInstaller build,
  spawned by the Electron main process).
- Ecosystem: largest; `electron-builder` installers + auto-update
  are battle-tested; native menus/dialogs/tray are easy.
- Team cost: Node toolchain in the build; JS main process to maintain.
- Security surface: a full Chromium to keep updated; Electron
  version bumps become a recurring chore.

### C. PyInstaller + pywebview — all-Python

One Python program: PyInstaller bundles backend + frontend;
[pywebview](https://pywebview.flowrl.com/) opens a native window
using the OS webview (WebView2 on Windows via pythonnet/Edge
Chromium backend, WKWebView on macOS, GTK/Qt on Linux) pointed at
the local server (or serving via its built-in HTTP server).

- Own window: yes, same WebView2 rendering as Tauri on Windows.
- Toolchain: **Python only** — no Rust, no Node. The launcher logic
  in `start.py` (port checks, health wait, LAN/TLS decisions, clear
  error messages) carries over almost directly; this is the smallest
  step from today's system, honouring "keep it is same system" in
  spirit even at the end-stage.
- Size: shell adds little; installer = Python bundle (§5). PyInstaller
  one-folder build + an installer wrapper (Inno Setup / NSIS) for
  shortcuts/uninstall; pywebview itself ships no installer/updater.
- Auto-update: none built in — would need our own check-and-download
  (e.g. GitHub Releases) or "re-run the new installer, data folder
  untouched" (§6). Acceptable for v1; decide at end-stage.
- Risks: pywebview is a smaller project than Tauri/Electron;
  Windows backend depends on pythonnet + WebView2 runtime presence;
  native niceties (tray, global shortcuts, deep links) are thinner.
  PyInstaller's hidden-import problems (litellm dynamic providers,
  chromadb, pandas — noted in the 2026-12-08 plan) exist in **every**
  option that bundles Python, so they don't discriminate against C.
- Process model: backend can run in-process (uvicorn in a thread) or
  as a child process; child process is cleaner (crash isolation,
  LAN bind control, restart without closing the window).

### D. Others considered and set aside

- **PWA install ("Install app" from the browser):** gives an own
  window and icon with zero packaging, and Sangam already ships a
  manifest + service worker. But it still requires the browser to
  install it, the backend still needs `start.bat`, and it *is* the
  browser underneath. Fails the requirement ("browser must not
  open", separate environment). Useful as an interim nicety only if
  Abhishek ever wants it — not the answer.
- **Briefcase (BeeWare) / cx_Freeze / Nuitka:** alternative Python
  packagers. Briefcase targets native-widget apps and would fight
  our web UI; cx_Freeze/Nuitka are PyInstaller alternatives for the
  backend bundle (Nuitka compiles to C — slower builds, sometimes
  fewer hidden-import surprises) but still need a window shell
  (pywebview/Tauri) on top. Keep Nuitka in mind only if PyInstaller
  proves unworkable for the backend.
- **Native rewrite (Qt/WinUI/etc.):** rewriting 30 feature tabs of
  web UI natively is months of work to re-earn what exists. Rejected
  outright; no option above requires touching the frontend's
  architecture.
- **Embedded Python distribution instead of PyInstaller** (ship the
  official python.org embeddable zip + `pip install`ed site-packages
  as plain files, shell launches `pythonw.exe -m uvicorn ...`):
  not a window option but a *bundling* alternative usable under A/B/C.
  Often more debuggable than PyInstaller (real files, no unpacking,
  faster cold start, easier hotfix of one file) at similar size.
  Worth prototyping head-to-head at end-stage; it also matches how
  Sangam runs today (plain files + venv) most closely.

### Comparison (Windows-first, his laptop)

| | A. Tauri | B. Electron | C. pywebview |
|---|---|---|---|
| Own window, no browser | ✅ | ✅ | ✅ |
| Window engine (Windows) | WebView2 (system) | Chromium (bundled) | WebView2 (system) |
| Extra installer size | ~5–15 MB | ~150–200 MB | ~5–20 MB |
| Extra RAM | low | high | low |
| New toolchain | Rust | Node | none (Python only) |
| Installer built-in | ✅ (msi/NSIS) | ✅ (electron-builder) | ❌ (add Inno/NSIS) |
| Auto-update built-in | ✅ signed | ✅ | ❌ (DIY / re-install) |
| Rendering predictability | Edge-engine | identical everywhere | Edge-engine |
| Native features depth | good | best | basic |
| Distance from today's system | medium | medium-large | smallest |

All three still need: bundled Python backend, data-folder move (§6),
installer, signing (§7). The window choice is the *small* part of
the work; Python bundling + data migration + clean-machine proof is
the bulk, whichever shell wins.

## 5. Size, honestly

The window shell is not the size problem; Python dependencies are.
The venv measured ~911 MB in Dec 2026 planning (litellm, pandas,
chromadb, document/media libraries). A realistic Windows installer
is **roughly 0.7–1.5 GB** before trimming. Trimming levers at
end-stage: exclude test/dev deps, prune unused litellm providers,
drop heavy optional engines to on-demand download (with graceful
degradation, already Sangam's pattern), compress in the installer.
It will never be a small download; Abhishek should expect that
number, not discover it. (Re-measure at end-stage; do not quote
911 MB as current.)

## 6. Data folder and migration from the current install

Today data lives inside the tree (`mainfiles/history/sangam.db`,
`uploads/`, Chroma, `.env`, `mainfiles/config/`). An installed app
must not keep data inside its program folder (Program Files is
read-only for normal users; updates/uninstall would endanger chats).

End-stage design (to confirm then):

- **Data home:** `%APPDATA%\Sangam` on Windows
  (`~/Library/Application Support/Sangam` macOS,
  `~/.local/share/sangam` Linux) holding the SQLite DB, uploads,
  Chroma, `.env`/`MASTER_KEY`, LAN cert + marker, logs. Program
  folder stays read-only and replaceable.
- **First-run migration:** if an existing code-run install is found
  (or the user points at their Sangam folder), copy — never move —
  `history/`, `uploads/`, Chroma data, `.env`, and LAN config into
  the data home, verify (DB opens, chat count matches, MASTER_KEY
  decrypts a stored key), and only then use it. The old folder is
  left untouched as the backup. `MASTER_KEY` must migrate with the
  DB or every stored provider API key becomes unreadable — this is
  the single most dangerous migration detail.
- **Config plumbing:** the backend already accepts overrides
  (`DATABASE_URL`, `CHROMA_DB_PATH`, upload/workspace roots via
  settings/env), so the shell mainly sets environment variables and
  a data-root before launching the backend. Any path still hard-coded
  relative to the tree must be found and made data-root-relative
  before packaging (audit item, §8) — not now.
- **Uninstall** must leave the data home in place (or ask); never
  silently delete chats. **Update** replaces only the program folder.

## 7. Installer, signing, auto-update, offline

- **Installer (Windows first):** per-user install (no admin prompt)
  into `%LOCALAPPDATA%\Programs\Sangam` is friendliest for a single
  user; Start-menu + desktop shortcut, proper uninstall entry.
  Tauri/Electron generate this; pywebview route uses Inno Setup/NSIS.
- **Signing:** an unsigned installer triggers Windows SmartScreen
  ("Windows protected your PC") — scary for a beginner, and
  antivirus false-positives are common for PyInstaller bundles.
  A code-signing certificate costs money and (for OV certs) builds
  reputation over time; EV/Azure Trusted Signing avoids most
  warnings sooner. This is a **cost/identity decision for Abhishek**,
  not a code problem (§10). macOS later would need notarization +
  Apple Developer account.
- **Auto-update:** v1 can honestly be "download new installer, run
  it, data untouched" with an in-app "new version available" notice
  checked against GitHub Releases. Silent auto-update (Tauri/
  Electron built-ins) is a later step and must never update
  mid-work or lose the typed prompt (standing Sangam rule).
- **Offline:** already Sangam's strength — vendored frontend, local
  backend, local models. The desktop app must open and work fully
  with no network (cloud models simply unavailable, plainly said).
  WebView2 runtime is the one external dependency on Windows;
  bundle its bootstrapper or use the fixed-version runtime if
  offline-first install matters.

## 8. Phone QR / LAN, and the certificate question

- **QR pairing keeps working unchanged in design:** the backend is
  still a local server; LAN mode still binds `0.0.0.0:8001`, the QR
  still encodes the laptop's LAN address, the phone still opens it in
  the phone's browser (the requirement is about the laptop not using
  a browser; the phone has no Sangam app). The desktop shell must
  not force loopback-only binding — it launches the backend with the
  same LAN/TLS decisions `start.py` makes today, and "restart Sangam"
  after toggling LAN mode becomes "restart the app" (or the shell
  restarts just the backend child process — nicer, decide then).
- **Windows Firewall:** first LAN bind will prompt to allow Sangam
  through the firewall. The installer/shell should make this a
  one-click, plainly explained step ("Allow so your phone can
  connect on your home Wi-Fi"), ideally adding the firewall rule at
  install time. This replaces today's manual checklist friction.
- **Do cert/localhost issues disappear? Partly — the laptop half
  yes, the phone half no.**
  - *Laptop:* the self-signed-certificate browser warning and the
    "which address do I open, 5500 or 8001?" confusion disappear.
    The shell can load the UI over plain `http://127.0.0.1:<port>`
    same-origin (or a custom app protocol) and never show an address
    at all. Secure-context features (mic/camera, clipboard) treat
    `127.0.0.1` as trustworthy in WebView2/Chromium, so they keep
    working without TLS on the laptop.
  - *Phone:* unchanged. The phone reaches Sangam over the LAN by IP
    address; HTTPS there still means a self-signed certificate and a
    phone browser warning, or plain HTTP with the existing
    "not encrypted" honesty. A desktop shell cannot fix that; only a
    real domain + certificate (needs internet/DNS) or a phone app
    could. Do not promise otherwise.
  - *Ports:* the shell should pick the backend port dynamically
    (or keep 8001 with the existing stale-listener handling) so a
    second copy / leftover process never blocks opening. Single-
    instance behaviour: double-clicking the icon again focuses the
    existing window instead of starting a second backend.

## 9. Relation to the earlier plan

`~/workspace/sangam-ide/plan.md` (2026-12-08, outside the repo)
already contains: the Stage 1 / Stage 2 split, PyInstaller bundle +
launcher shape, data separation to the OS user-data folder with
first-run migration, Windows-first installers, signing warning,
size/OCR/hidden-import/cold-start risks, and clean-machine
verification bar. This document **builds on it** and updates it in
three ways: (1) the window question is now decided by requirement
(own window, no browser — the plan left it open); (2) pywebview and
embedded-Python are analysed as first-class options (the plan
assumed PyInstaller + Tauri-or-browser); (3) LAN/QR + certificate
behaviour in a shell is spelled out (§8), which the plan did not
cover. If the two ever disagree, this document is newer. The plan
file itself is left as-is (historical record); consider folding it
into the repo at end-stage so the packaging knowledge lives with
the code.

## 10. Recommendation (for the end-stage decision, not now)

**Recommended: Option C first — PyInstaller (or embedded Python) +
pywebview, Windows only, per-user installer — with Option A (Tauri)
as the named fallback.**

Reasoning:

1. The hard 80% (Python bundling, data migration, installer,
   signing, clean-machine proof) is identical under every shell.
   Option C adds the least new machinery on top of it: no Rust, no
   Node, launcher logic reused from `start.py`, one language for
   whoever maintains the build. For a single-person product built
   non-stop, build simplicity is worth more than shell features.
2. On his Windows laptop, C and A render through the **same**
   WebView2 engine — the user-visible result is effectively
   identical (own window, Edge-engine rendering, low RAM). Tauri's
   advantages (built-in signed updater, deeper native APIs, nicer
   bundler) are real but are v2 concerns; none is needed to satisfy
   "own window, browser must not open".
3. Electron (B) is the safest rendering bet but the worst fit for
   Sangam's weak-laptop goal (+150–200 MB, high RAM) and adds a
   Chromium-update treadmill. Choose B only if WebView2 testing
   shows a deal-breaking UI/media problem.
4. Fallback trigger: if pywebview's Windows backend proves flaky in
   the end-stage prototype (window lifecycle, downloads, mic/camera,
   `window.open` handling), switch the shell to Tauri (A) — the
   backend bundle, data layout, and installer content carry over;
   only the thin shell is replaced. Prototyping C first therefore
   wastes little even if A wins.

Whichever shell: **prototype on a clean Windows machine/VM without
Python or the repo** before committing — double-click installer →
double-click icon → Sangam opens in its own window, no terminal, no
browser, chat works, phone QR pairs, data survives an update,
uninstall keeps data. That proof, not this document, decides.

## 11. Decision points for Abhishek (at end-stage, not now)

1. **Go / no-go and timing:** lift the "No packing" gate when he
   judges Sangam perfect enough. Nothing starts before that word.
2. **Windows only first?** (Recommended yes — his laptop; macOS/
   Linux later only if wanted.) Also: minimum Windows version.
3. **Signing cost:** pay for a code-signing certificate (clean
   install, no SmartScreen scare) or ship unsigned (free, scary
   warning + possible antivirus flags)? His money, his call.
4. **Installer size acceptance:** ~0.7–1.5 GB class download, or
   trim features / on-demand downloads to shrink it?
5. **Auto-update appetite:** manual re-install for v1 (recommended)
   vs built-in auto-update from day one (pushes toward Tauri/
   Electron).
6. **Data migration consent:** first run copies data from the
   current code-run folder — confirm the exact folder on his laptop
   and that the old copy stays as backup.
7. **Stage 2 (IDE behaviour)** remains a separate, undecided
   question from the 2026-12-08 plan; the desktop app does not
   imply it.

## 12. What must stay true in current code (keep the door open)

No code changes now. These are constraints on ongoing work so the
end-stage shell stays a wrapping job, not a rewrite. If a batch
would break one, flag it in that batch's record:

1. **Frontend stays plain static files + HTTP `/api`.** No feature
   may require a browser-extension API, a specific browser, or
   server-side rendering. The UI must keep working when served
   same-origin from the backend port alone (already true in TLS
   mode) — do not hard-depend on the separate 5500 origin or on
   `localhost` vs `127.0.0.1` hostnames.
2. **No browser-only assumptions without a fallback:** downloads
   (`<a download>`, blob URLs), `window.open('_blank')` popups
   (present today in create/design features), file pickers,
   clipboard, notifications, mic/camera capture, service worker.
   Each behaves differently in WebView2; keep them behind small
   helpers with graceful degradation so the shell can intercept
   (e.g. downloads → save dialog, `_blank` → in-app view or system
   browser by explicit user action). Never make a core journey
   *require* a popup window or a browser tab.
3. **All user data paths stay configurable** (settings/env), never
   hard-coded into the tree: DB, uploads, Chroma, `.env`/keys,
   LAN cert/marker, logs, workspace root. New features that write
   files must write under a configurable data root, so §6 is a
   configuration change, not a hunt.
4. **Backend stays launchable headless** on a chosen host/port with
   env-only configuration (`uvicorn backend.main:app`), health-
   checkable, and able to bind loopback or LAN as told. The shell
   is just another launcher next to `start.py`; keep `start.py`'s
   decisions (LAN/TLS/port handling) in reusable form, not tangled
   into browser-opening.
5. **Offline-first stays true:** vendored frontend assets, no CDN,
   no feature that silently requires internet to open the app.
   (Also already a product rule; packaging makes it load-bearing.)
6. **Graceful degradation for unbundlable system tools** (tesseract
   OCR, poppler, ffmpeg-class binaries): detect-and-degrade with a
   plain message, as today, so the packaged build can omit or
   on-demand-fetch them without broken screens.
7. **Single-instance + port hygiene:** keep the stale-listener and
   "already running" handling honest; the shell will rely on the
   backend failing clearly rather than half-starting.
8. **Version identity:** keep a single readable app version in the
   backend/UI so installer, updater check, and support ("which
   version are you on?") agree.

## 13. Risks summary (end-stage, recorded now)

- Python bundle size and PyInstaller hidden imports (litellm,
  chromadb, pandas) — budget a full build-debug cycle on Windows.
- Antivirus false-positives / SmartScreen without signing (§7).
- WebView2 quirks vs Chrome for downloads, popups, media capture,
  service workers — needs a real feature sweep in the shell, same
  black-box bar as the browser verification.
- Cold start: bundle + lazy imports; measure on his laptop class of
  hardware, keep the plain progress experience (never a dead window).
- Migration data loss if `MASTER_KEY`/DB pairing is mishandled (§6)
  — copy-verify-never-move, old folder kept.
- Two ways to run (code-run for development, installed app for use)
  must not fight over data or ports during the transition.

---

*Status: requirement recorded; gate stands; no packaging work
started. Next action belongs to Abhishek at the end-stage (§11.1).*
