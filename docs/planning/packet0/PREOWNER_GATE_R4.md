# PRE-OWNER-GATE R4 record (static sections) — candidate `67e793b7b`

Run 2026-12-24 22:55–22:57 IST, Linux VM (x86_64), lane
`packet0/gate-r4` created from the exact candidate below in
`~/workspace/sangam-gate3` (tree was clean on
`packet0/gate-r3` first; that R3 record is unchanged).
Checklist: [PREOWNER_GATE.md](PREOWNER_GATE.md) §0–§12.
Scope of this run: §0, §1, §2, §3, §7, plus §10 run
2026-12-25 ~00:01–00:16 IST in this same lane (below; it
found and fixed one genuine defect, so merging this lane
makes a new candidate and restarts the gate at §1).
**Verdict: NOT PASSED.** §4–§6 frozen proof, §8 full suite (Q–Z shards blocked)
(shards running in parallel) and §11 owner Windows proof
are owed; the owner was not asked to
test. No push, no ZIP, no merge. Any merge after this stamp
makes a new candidate and restarts the gate at §1; this
evidence is bound to the stamp below only.

## §1 Identity stamp — PASS (measured)

`scripts/preowner_gate_check.py` and `--json` both ran clean
(exit 0, identical numbers):

```text
HEAD 67e793b7bee28f369d557f4faa5c265dd365e52e (development-one)
tree 5b16d189f2b5b4df5d0782117d3545907fe3dfe3
branch packet0/gate-r4 (from the candidate; candidate itself
  is development-one@67e793b7b)
dirty entries 0; tracked files 3,058; tests/test_*.py 1,625
first load 454,502 B gz / 455,000 budget (498 headroom, 43 files)
secret-shaped 0 in 2,866 scanned files (see §2)
version 1.0.0 (pyproject.toml, backend/config.py APP_VERSION,
  README) — the version the app reports
archive: none (no owner word for a ZIP)
```

## §0 Start blockers — PASS to start, with one caveat

- SAFE-0 Batches 1+2 incl. SB-03/SB-07 merged; Batch 2 done
  (CURRENT_STATE.md). KF-08 (WAL backup), still awaiting the
  owner's yes at R3, is merged now (merge lane 20).
- Every lane intended for this candidate is merged serially:
  merge lanes 24–27 fixed all 17 reproduced Suite B failures
  (settings 3 + dates 7 + registry 4 + board 3); seam
  re-verified per merge commit. Caveat: §8 suite shards were
  still running in parallel during this static run, so suite
  evidence is owed (§8) and any fix they produce that merges
  restarts the gate at §1.
- Honest riders present on this candidate (static check):
  council labelled "one model with three lenses — not
  multi-model" (`js/features/composer/popovers.js:982`);
  shown-once secrets copy via the LAN-safe
  `copyTextToClipboard` helper with textarea fallback
  (`js/shared/utils.js:41-85`, used in
  `js/features/settings/distribution.js:209-214`), no raw
  `navigator.clipboard` bypass for shown-once text;
  service-worker shell-version handshake + reload banner
  (`js/shared/service_worker.js:22-26`); boot watchdog in
  `index.html:912`, stood down in `js/app.js:781`.
  Real paired-phone copy and a real SW update cycle remain
  live legs, not proved here.
- First load 454,502 / 455,000 B gz — inside budget (§1).
  Budget not raised.

## §2 Secret scan — PASS (pattern list only)

`scripts/preowner_gate_check.py`: **0 secret-shaped matches
in 2,866 scanned files** (all 8 patterns 0: openai-style,
github token, github fine-grained, aws, slack, google,
nvidia, private-key block; no hits to classify, rescan not
needed). `git ls-files` checked by eye: the only
sensitive-shaped tracked name is `.env.example`, and every
key value in it is empty (verified by value lengths, values
not printed). No `.env`, database, `SangamData/`, `.venv`,
key file, ZIP/EXE or owner data is tracked. Zero from this
pattern list is not proof no secret exists; re-scan before
any archive/push the owner makes.

## §3 Fresh extraction — PARTIAL (rehearsal, no delivery archive)

`git archive HEAD` extracted outside the repo to two new
empty folders — plain path and a path with spaces. Both:
3,058 files, 69 MB, byte-identical (`diff -rq` clean). No
`.env`, `SangamData/`, `.venv`, `.git`, database, ZIP or EXE
inside either copy. Runtime needs all present: backend
(`mainfiles/backend/main.py`), frontend (`index.html`,
`js/app.js`, `sw.js`), desktop shell (`desktop/shell.py`,
`Sangam.ico`, build/install/uninstall scripts), `start.bat`,
`start.py`, `requirements.txt`, `pyproject.toml`, README.
Imports proved from the extracted spaces-path copy with the
source tree off the path (clean env, cwd `/tmp`, only the
extraction's `mainfiles/` on `PYTHONPATH`): `backend.main`
resolved inside the extraction and built its FastAPI app.
Not proved: the exact delivery-archive composition (a git
archive also carries tests/docs — no archive exists until
the owner asks for one).

README read as a newcomer: 182 lines, short and scannable,
detail behind links. Local links all resolve inside the
extraction: README 18/18, ARCHITECTURE.md 4/4,
docs/README.md 15/15, AGENTS.md 12/12. Recorded finding:
ARCHITECTURE.md is 4,370 lines (detail doc behind links,
unchanged since R3) and CHANGELOG.md 7,362 lines — clutter
risk if shipped as-is, not changed here. README, settings
files, scripts and icon are byte-identical to the R3
candidate `db0cbb886` (diff empty).

Settings duplicate-editor audit (static, as full as feasible
without the GUI walk, which belongs to §4/§8): schema has
182 settings, 0 duplicate keys, 0 duplicate labels;
105 keys are friendly-editor-only (no schema row rendered),
77 schema rows render; 35 custom sections, 0 duplicate ids
or labels; **0 keys have both a rendered schema row and a
custom-section writer** (literal `setSetting` writers in all
settings modules cross-checked against the friendly-only
set; grouped Design controls and Search-tuning fields are
all friendly-only keys). Plain-word search reaches one
obvious place: "dark mode" and "font size" → Design your
Sangam only, "language" → Language only, "password" →
Profile & password only, "mic" → Voice only, "wifi" → the
3 LAN rows. Honest findings, recorded not fixed:
(1) LAN on/off and TLS-requirement also have contextual
one-way action buttons in Devices & LAN access
(`devices.js:396,448`) beside their schema rows — synced,
but a second editor by the one-editor rule;
(2) "api key" search returns two sections (Provider API
keys; Security) and "budget" two (Budgets; Telling you
things) — different settings, descriptions distinguish
them, but a beginner must choose;
(3) outside Settings, output style also lives in the
composer popover and sidebar/panel widths are drag-editable
beside their rows (described in the rows themselves).
Beginner GUI task proof is owed with §4/§8.

## §4 Frozen first-open — not run — serial frozen lane later

## §5 Second launch — not run — with §4

## §6 Browser must not open — not run — with §4

## §7 PowerShell 5.1 audit — PASS static, 5.1 run owed

All 8 shipped scripts read/scanned line by line (3,304
lines: `desktop/build-desktop.ps1/.bat`,
`desktop/install/install-sangam.ps1/.bat`,
`desktop/install/uninstall-sangam.ps1/.bat`, `start.bat`,
`scripts/quality.ps1`; byte-identical to the R3 candidate):
all ASCII, CRLF, no BOM (5.1 reads BOM-less .ps1 as ANSI, so
ASCII-only is required and holds). No post-5.1 patterns:
0 hits for `??`, `?.`, `&&`/`||` pipeline chaining, ternary,
`utf8NoBOM`, `ForEach-Object -Parallel`, `Join-String`,
`Get-Error`, `Test-Json`, `Tee-Object`, `pwsh`,
`Start-ThreadJob`. Cmdlet inventory: 48 distinct Verb-Noun
tokens — every built-in used exists in 5.1 (incl.
`-LiteralPath`, `-Encoding UTF8`, `Get-Content`,
`Start-Process` parameter sets used), the rest are local
functions defined in the same scripts; .NET calls are
Framework-era (`System.IO.*`, `SHA256::Create`, WScript.Shell
COM). Fail-loudly legs present in the text: build logs to
`desktop-build.log`, window pauses on failure, exe checked
to exist, be non-empty and fresh (`LastWriteTime` not before
build start), `_internal` completeness checked, `--check`
smoke run before "Done"; .bat wrappers refuse missing/empty
.ps1 and unknown options plainly and call the full-path
Windows PowerShell. Icon: `desktop/Sangam.ico` valid ICO,
836,749 B, 26 entries, 16–256 px, 32 bpp, offsets valid
(rendered-at-size check is a Windows leg).
Banned-pattern regression test
`tests/test_build_desktop_ps51_compat.py` ran isolated
(unique scratch `sangam-gate-r4-scratch1`): **2 passed** in
0.37 s. It pins only the Tee-Object ban + Invoke-Step shape
— narrower than this audit; widening it is a recorded minor.
Actual PowerShell 5.1 execution is the owner's Windows leg
(§11), untested here; this static audit is part of that
untested leg, not a substitute.

## §8 Full suite — not run — shards running in parallel

Collected/passed/failed/skipped/errored numbers must land
from the §8 lanes on this exact HEAD before any gate pass.
The only test run here is the §7 pin test (2 passed), which
is not suite evidence. No green full-suite claim exists.

## §9 Known-failure ledger (standing, this candidate)

| ID | Item | Severity | Decision |
|---|---|---|---|
| KF-R4-1 | §4–§6 frozen first-open/second-launch/browser legs not run on this candidate | blocks gate | serial lane next |
| KF-R4-2 | §8 full suite not yet reported (shards parallel) | blocks gate | owed |
| KF-R4-3 | §10 rollback/backup-restore proof | fixed, re-verified 2026-12-25 (§10 below); one genuine defect found+fixed in-lane (first-session backup revived authority on clean restore) | merge restarts gate |
| KF-R4-4 | §11 owner Windows proof not run; Windows GUI/installer/Search/taskbar/mic untested | blocks owner proof | after gate |
| KF-R4-5 | Settings: LAN contextual buttons beside schema rows; "api key"/"budget" search returns two sections each | minor | recorded §3 |
| KF-R4-6 | PS5.1 regression test narrower than §7 audit (2 pins) | minor | widen later |
| KF-R4-7 | ARCHITECTURE.md 4,370 lines, CHANGELOG.md 7,362 lines in archive | minor | recorded §3 |
| KF-R4-9 | Same-home restore of an older own backup is indistinguishable from a normal start (identity matches), so its authority is not quarantined; manual folder-copy restore must clear `-wal`/`-shm` sidecars or a stale WAL replays over the restored file (owner steps in §10 cover this; CLI restore does it itself) | minor | recorded §10 |
| KF-R4-8 | SG-0095 Partial (re-decision); SG-0184/SG-0189 live-provider, SG-0676 live voice owed; wake word not shipped | standing | honest Partial |

## §10 Rollback / backup-restore — PASS on Linux (2026-12-25), Windows legs untested

Run in this lane (`packet0/gate-r4`, candidate `67e793b7b`
plus the in-lane fix below). Owner copy untouched; all data
homes were throwaway simulations. New proof test
`tests/test_gate_r4_s10_backup_restore.py` (2 tests), isolated
runner, unique scratch per run: **2 passed**; with
`test_sb04_datahome_restore_chatclaim.py` +
`test_kf08_wal_backup.py`: **18 passed**; backup API suite
`test_p3_74_ops_channels_backups.py` in the same series:
30 passed alongside (only the then-new session assert
failed, test-order bug, fixed). Secret rescan after the
change: **0 in 2,868 files**; first load unchanged
454,502 / 455,000 B gz.

1. **Backup from the candidate.** Real data home
   (`SangamData/history/sangam.db`), seeded only through
   Sangam's own API: account registered, chat created,
   settings changed (`theme: dark`), automation created
   enabled, workflow created enabled with webhook
   credential, personal API token minted; plus one pending
   agent approval and one stored `allow_always` permission
   inserted directly (no simple API door). Backup via
   Sangam's own `POST /api/backups/run` (KF-08 WAL-safe):
   `ok` + `verified`, manifest present, **0 WAL sidecars**
   in the backup folder.
2. **Restore onto a clean install + quarantine.** Backup
   database copied into a clean install's data home, real
   startup (`init_db` reconcile): login works, history chat
   present, settings `theme: dark` present, automation and
   workflow listed but **disabled**; webhook token cleared,
   personal token revoked (old token now 401/403), pending
   approval expired, `allow_always` back to `ask`, restored
   sign-in sessions ended, plain `DATA_HOME_NOTICE.txt`
   recorded ("not allowed back live" + counts), status
   `restore_quarantined`, pre-restore snapshot kept. Source
   home untouched (workflow still enabled there).
   **Genuine defect found and fixed in this lane:** a backup
   taken in the very first session (before any restart)
   carried no data-home identity, so a clean-install restore
   matched "no identity anywhere" and the automation came
   back **enabled** (reproduced: 1 failed / 1 passed).
   Fix: identity is now recorded right after schema creation
   in the first session too (`data_home.ensure_identity_recorded`,
   called from `init_db`; known layouts only, reconcile-off
   switch still honoured). Re-verified: both restore tests
   pass. **Merging this fix makes a new candidate and
   restarts the gate at §1.**
3. **Rollback rehearsal (Linux).** Previous version =
   `db0cbb886` archive (R3-era candidate; the owner's exact
   current copy is his laptop leg). Pre-candidate backup
   taken and verified; candidate-era chat + enabled
   automation added. (a) Previous-version code opened the
   candidate-era data: login 200, both chats present,
   automations list 200 — program-only rollback lost
   nothing in this rehearsal. (b) Pre-candidate backup
   restored into the home, previous version opened it:
   login 200, only the before-candidate chat — **plain
   loss statement: restoring the pre-candidate backup loses
   everything created after that backup (here: the
   candidate-era chat and automation); program-only
   rollback to the previous version kept them.**
   Rehearsal also proved the manual-copy hazard: copying
   `sangam.db` without clearing `-wal`/`-shm` beside it
   replayed candidate-era data over the restored backup
   (KF-R4-9); owner steps below include clearing them, and
   the CLI restore (`restore_zip`) already moves sidecars
   aside itself.
4. **Update/rebuild/uninstall preserve data (Linux
   simulation of the installer contract).** Program file
   replaced (update) and removed (keep-data uninstall
   default): `SangamData` database hash unchanged, `.env`
   kept, reinstall opened the kept data (login/chats/
   automations 200). Installer/uninstaller scripts
   themselves state the same contract (`SangamData` + `.env`
   kept unless `-RemoveData`). **Windows legs untested:**
   real installer/uninstaller/Search/taskbar execution is
   the owner's §11 leg; no Windows claim is made here.

Plain owner steps, one at a time (send one, wait for his
reply, then the next — §11 style):

1. "Close Sangam fully. Tell me when it is closed."
2. "Open the Sangam folder. Copy the whole `SangamData`
   folder to a safe place, for example your Desktop, and
   name the copy with today's date. Tell me when the copy
   is done. Nothing is changed yet."
3. "Now install/open the new Sangam the way I send it.
   Your chats and settings should be there. Tell me what
   you see."
4. "If anything is wrong, close Sangam and tell me. Do not
   delete anything."
5. Rollback, only if needed: "Close Sangam. In the Sangam
   folder, rename `SangamData` to `SangamData-new`. Copy
   your dated backup folder back and rename it to
   `SangamData`. If you see files named `sangam.db-wal` or
   `sangam.db-shm` inside `SangamData\history`, delete
   those two files only. Then open Sangam the old way and
   tell me what you see. Anything you created after the
   backup date will not be in the restored copy — it is
   still safe inside `SangamData-new`."

## §11 Owner Windows proof — NOT RUN

Owner not asked to test yet, per instructions. No claim.

## §12 Gate record (template lines)

```text
PRE-OWNER-GATE record
Date/time (IST): 2026-12-24 22:55-22:57  Run by: gate-r4 lane  Machine/OS: Linux VM x86_64
Branch: packet0/gate-r4 from development-one
HEAD (full): 67e793b7bee28f369d557f4faa5c265dd365e52e
Tree (full): 5b16d189f2b5b4df5d0782117d3545907fe3dfe3
Dirty entries: 0  Tracked files: 3,058  Test files: 1,625
First load B gz / budget / headroom / files: 454,502 / 455,000 / 498 / 43
Version shown by app: 1.0.0
Archive (if owner asked): none - not asked, no ZIP made
Secret scan: 0 matches in 2,866 files, 8 patterns, no hits to classify; only .env.example tracked, key values empty
Fresh extraction: plain + spaces paths outside repo, 3,058 files/69 MB each, identical, contents vs runtime needs checked, imports from extracted copy proved, README/top-guide local links 0 broken, settings audit static (see S3 findings)
Frozen first-open fresh: not run - serial frozen lane later
Frozen first-open old data: not run - with S4
Second launch: not run - with S4
Browser-not-open: not run - with S4
PowerShell 5.1 audit: 8 scripts / 3,304 lines read, 0 post-5.1 patterns; banned-pattern test test_build_desktop_ps51_compat.py 2 passed isolated; 5.1 execution owed (Windows leg)
Suites: collected / passed / failed / skipped / errored - not run, shards parallel (pin test only: 2 passed)
  unit: not run  white-box: not run  black-box: not run
  usability: not run (static settings audit only)  cosmetic: not run  end-to-end: not run
  reconciled? no - no suite numbers yet on this HEAD
Known-failure ledger: open blocking KF-R4-1..4 / open minor KF-R4-5..7 / standing KF-R4-8
Rollback rehearsed: yes, Linux 2026-12-25 - previous version db0cbb886 opened candidate data (login/chats/automations 200, nothing lost) and restored pre-candidate backup (candidate-era chat/automation lost, stated plainly)  Backup location: throwaway simulation only - owner copy untouched, his backup step is owner-step 2 in S10
Backup/restore proof: PASS Linux - API-seeded home, POST /api/backups/run verified, 0 WAL sidecars, clean-install restore opened history/settings/automations  quarantine on restore checked: yes - workflows/automations off, webhook cleared, token revoked, approval expired, allow_always->ask, sessions ended, plain notice; first-session-backup defect found+fixed in-lane (merge restarts gate)
Untested legs (named): frozen first-open fresh+old, second launch, browser-not-open, full suite, Windows rollback/installer/uninstaller execution, Windows GUI/WebView2/Search/taskbar/mic, PowerShell 5.1 execution, live providers/mailbox/phone copy/SW update cycle
Owner Windows proof: not run - owner not asked
Verdict (human, dated 2026-12-25): not passed - S4-S6, S8 (Q-Z blocked), S11 owed; S10 pass on Linux with in-lane fix (merge restarts gate)
Claim allowed (dated, build-specific only): see below
```

## Claim allowed

"Candidate `67e793b7b`, gate R4 run 2026-12-24/25:
§0/§1/§2 pass, §3 partial (extraction rehearsal + static
settings audit with recorded findings), §7 pass static with
5.1 execution owed, §10 pass on Linux (backup/restore/
quarantine + rollback rehearsal; one first-session-backup
defect found and fixed in the gate lane — merging it makes
a new candidate), §4–§6/§8/§11 not run — gate not
passed." Nothing stronger. Any merge after this stamp
restarts the gate at §1.
