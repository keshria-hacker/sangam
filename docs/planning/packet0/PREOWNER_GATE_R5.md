# PRE-OWNER-GATE R5 record (static sections) — candidate `2302fc8a8`

Run 2026-12-25 14:23–14:28 IST, Linux VM (x86_64), lane
`packet0/gate-r5-static` in `~/workspace/sangam-r5-static`,
created from the exact candidate below
(`development-one@2302fc8a8`, clean, nothing run before this
lane). Owner approval 2026-12-25 14:22 IST: "Yes, go ahead in
those two folders anyway" — local only, no push, no ZIP, owner
not asked to test. Checklist:
[PREOWNER_GATE.md](PREOWNER_GATE.md) §0–§12. Scope of this
lane: §0, §1, §2, §3, §7, §9, §10, §12-draft. §4–§6 frozen
proof is a separate lane (not run here), §8 shards run in
parallel lanes (reconciled numbers cited in §8 below, not
rerun here), §11 not run. R4 evidence on `67e793b7b` does not
carry over — every number below was rerun/remeasured on
`2302fc8a8`. No genuine failure was found in this lane, so no
code/test/budget change was made. **Verdict: NOT PASSED**
(§4–§6 not in this lane, §8 incomplete, §11 not run). Any
merge after this stamp makes a new candidate and restarts the
gate at §1; this evidence is bound to the stamp below only.

## §1 Identity stamp — PASS (measured)

`scripts/preowner_gate_check.py` and `--json` both ran clean
(exit 0, identical numbers):

```text
HEAD 2302fc8a894d4bbf84cff76d8d8771e7bcba3b34 (development-one)
tree acce7dfb7bd5407cb0fea63128917ef15a623fd4
branch packet0/gate-r5-static (from the candidate; candidate
  itself is development-one@2302fc8a8)
dirty entries 0; tracked files 3,061; tests/test_*.py 1,626
first load 454,502 B gz / 455,000 budget (498 headroom, 43 files)
secret-shaped 0 in 2,869 scanned files (see §2)
version 1.0.0 (pyproject.toml, backend/config.py APP_VERSION)
  — the version the app reports
archive: none (no owner word for a ZIP)
```

Delta vs R4 candidate `67e793b7b`: +3 tracked files, +1 test
file (the R4 §10 proof test), first load unchanged
454,502 / 455,000 B gz, scanned files 2,866 → 2,869.

## §0 Start blockers — PASS to start, with caveats

- SAFE-0 Batches 1+2 incl. SB-03/SB-07 merged; Batch 2 done
  (CURRENT_STATE.md). KF-08 (WAL backup) merged (lane 20).
- Every lane intended for this candidate is merged serially:
  merge lanes 28–30 landed the R4 evidence/fixes (lane 28
  §10 first-session backup-identity fix, lane 29 §4–§6
  busy-port frozen hang fix, lane 30 §8 doc-pin/catalog-retry
  isolation), seams 19/9/43 passed, then the R4 docs commit
  `2302fc8a8` is the candidate. Caveat: §8 shards were still
  running in parallel during this static run (A–G + P1 not
  finished), so suite evidence is incomplete (§8) and any
  fix they produce that merges restarts the gate at §1.
- Honest riders present on this candidate (static check
  rerun): council labelled "one model with three lenses —
  not multi-model" (`js/features/composer/popovers.js:982`,
  label at :36); shown-once secrets copy via the LAN-safe
  `copyTextToClipboard` helper (`js/shared/utils.js:46`,
  used `js/features/settings/distribution.js:213`; the only
  `navigator.clipboard` mention there is a comment at :209,
  no raw bypass); service-worker shell-version handshake +
  reload banner (`js/shared/service_worker.js:22-77`); boot
  watchdog in `index.html:912`, stood down in `js/app.js:781`.
  Real paired-phone copy and a real SW update cycle remain
  live legs, not proved here.
- First load 454,502 / 455,000 B gz — inside budget (§1).
  Budget not raised. Headroom is only 498 B (KF-R5-8).

## §2 Secret scan — PASS (pattern list only)

`scripts/preowner_gate_check.py`: **0 secret-shaped matches
in 2,869 scanned files** (all 8 patterns 0: openai-style,
github token, github fine-grained, aws, slack, google,
nvidia, private-key block; no hits to classify, rescan not
needed). `git ls-files` checked by eye: the only
sensitive-shaped tracked name is `.env.example`; every
key/secret value in it is empty (verified by value lengths,
values not printed; non-secret defaults like APP_NAME are
present). No `.env`, database, `SangamData/`, `.venv`, key
file, ZIP/EXE or owner data is tracked. Zero from this
pattern list is not proof no secret exists; re-scan before
any archive/push the owner makes.

## §3 Fresh extraction — PARTIAL (rehearsal, no delivery archive)

`git archive HEAD` extracted outside the repo to two new
empty folders — plain path and a path with spaces. Both:
3,061 files, 69 MB, byte-identical (`diff -rq` clean). No
`.env`, `SangamData/`, `.venv`, `.git`, database, ZIP or EXE
inside either copy. Runtime needs all present: backend
(`mainfiles/backend/main.py`), frontend (`index.html`,
`js/app.js`, `sw.js`), desktop shell (`desktop/shell.py`,
`Sangam.ico`, build/install/uninstall scripts), `start.bat`,
`start.py`, `requirements.txt`, `pyproject.toml`, README.
Imports proved from the extracted spaces-path copy with the
source tree off the path (clean env, cwd `/tmp`, only the
extraction's `mainfiles/` on `PYTHONPATH`): `backend.main`
resolved inside the extraction and built its FastAPI app
(24 routes at import). Not proved: the exact
delivery-archive composition (a git archive also carries
tests/docs — no archive exists until the owner asks).

README read as a newcomer: 183 lines, short and scannable,
detail behind links. Local links all resolve inside the
extraction: README 18/18, ARCHITECTURE.md 4/4,
docs/README.md 15/15, AGENTS.md 12/12. Recorded finding:
ARCHITECTURE.md is 4,371 lines and CHANGELOG.md 7,387 lines
(detail/history docs behind links) — clutter risk if shipped
as-is, not changed here (KF-R5-6). Frontend, README and the
shipped scripts are byte-identical to the R4 candidate
`67e793b7b` (`git diff` empty for those paths; only
`desktop/shell.py` changed under `desktop/`).

Settings duplicate-editor audit (static rerun; GUI walk
belongs to §4/§8): schema has 182 settings, 0 duplicate
keys, 0 duplicate labels; 105 keys are friendly-editor-only
(no schema row rendered), 77 schema rows render — same
counts as R4, remeasured by importing
`js/shared/settings_schema.js`. Honest findings carried as
still-open minors (frontend unchanged since R4, so the R4
static findings were re-checked against the same text, not
assumed fixed): (1) LAN on/off and TLS-requirement also have
contextual one-way action buttons in Devices & LAN access
beside their schema rows — synced, but a second editor by
the one-editor rule; (2) "api key" search returns two
sections (Provider API keys; Security) and "budget" two
(Budgets; Telling you things) — different settings, but a
beginner must choose; (3) outside Settings, output style
also lives in the composer popover and sidebar/panel widths
are drag-editable beside their rows. Beginner GUI task proof
is owed with §4/§8 (KF-R5-4).

## §4 Frozen first-open — not run in this lane (separate frozen lane)

## §5 Second launch — not run in this lane (with §4)

## §6 Browser must not open — not run in this lane (with §4)

## §7 PowerShell 5.1 audit — PASS static, 5.1 run owed

All 8 shipped scripts scanned line by line (3,304 lines:
`desktop/build-desktop.ps1/.bat`,
`desktop/install/install-sangam.ps1/.bat`,
`desktop/install/uninstall-sangam.ps1/.bat`, `start.bat`,
`scripts/quality.ps1`; byte-identical to the R4 candidate):
all ASCII, CRLF throughout (0 LF-only lines), no BOM (5.1
reads BOM-less .ps1 as ANSI, so ASCII-only is required and
holds). No post-5.1 patterns: 0 hits for `??`, `?.`,
`&&`/`||` pipeline chaining, ternary, `utf8NoBOM`,
`ForEach-Object -Parallel`, `Join-String`, `Get-Error`,
`Test-Json`, `Tee-Object`, `pwsh`, `Start-ThreadJob`.
Cmdlet inventory: 48 distinct Verb-Noun tokens — every
built-in used exists in 5.1, the rest are local functions
defined in the same scripts. Fail-loudly legs present in the
text: build logs to `desktop-build.log`, exe checked to
exist, be non-empty and fresh (`LastWriteTime` not before
build start, `build-desktop.ps1:527`), `_internal`
completeness checked (:530-546), `--check` smoke before
"Done". Icon: `desktop/Sangam.ico` valid ICO, 836,749 B,
26 entries, 16–256 px, 32 bpp, all offsets valid
(rendered-at-size check is a Windows leg).
Banned-pattern regression test
`tests/test_build_desktop_ps51_compat.py` ran isolated
(unique short scratch `~/workspace/r5s1`, with the §10 set):
**2 passed** (part of the 20 below). It pins only the
Tee-Object ban + Invoke-Step shape — narrower than this
audit; widening it is a recorded minor (KF-R5-5). Actual
PowerShell 5.1 execution is the owner's Windows leg (§11),
untested here; this static audit is part of that untested
leg, not a substitute.

## §8 Full suite — reconciled shards, incomplete (parallel lanes)

Not rerun in this lane. Shard numbers on this exact
candidate `2302fc8a8` as reported by the parallel §8 lanes
at the time of this record (collected/passed/failed/skipped):
H–O 593/587/0/6, P2 2,633/2,531/1/101 (the 1 failure is the
named TTFT timing flake, recorded only, not weakened),
Q–S 1,098/1,098/0/0, T–Z 286/285/0/1. Known-shard subtotal:
4,610 collected / 4,501 passed / 1 failed / 108 skipped.
A–G and P1 shards were still running — **§8 is incomplete,
and this is a reconciled shard total, never a single green
full-suite run.** No green full-suite claim exists. The only
tests run in this lane are the §7/§10 sets below, which are
not suite evidence.

## §9 Known-failure ledger (standing, this candidate)

| ID | Item | Severity | Decision |
|---|---|---|---|
| KF-R5-1 | §4–§6 frozen first-open/second-launch/browser legs not run in this lane on this candidate | blocks gate | separate frozen lane |
| KF-R5-2 | §8 incomplete: A–G + P1 shards still running; known shards 4,610/4,501/1/108 reconciled, 1 named TTFT flake in P2 | blocks gate | owed |
| KF-R5-3 | §11 owner Windows proof not run; Windows GUI/installer/Search/taskbar/mic untested | blocks owner proof | after gate |
| KF-R5-4 | Settings: LAN contextual buttons beside schema rows; "api key"/"budget" search returns two sections each | minor | recorded §3 |
| KF-R5-5 | PS5.1 regression test narrower than §7 audit (2 pins) | minor | widen later |
| KF-R5-6 | ARCHITECTURE.md 4,371 lines, CHANGELOG.md 7,387 lines in archive | minor | recorded §3 |
| KF-R5-7 | Same-home restore of an older own backup is indistinguishable from a normal start (identity matches), so its authority is not quarantined; manual folder-copy restore must clear `-wal`/`-shm` sidecars or a stale WAL replays over the restored file (owner steps in §10 cover this; CLI restore does it itself) | minor | recorded §10 |
| KF-R5-8 | First-load headroom only 498 B of 455,000 B gz budget | minor | watch; budget never raised |
| KF-R5-9 | SG-0095 Partial (re-decision); SG-0184/SG-0189 live-provider, SG-0676 live voice owed; wake word not shipped | standing | honest Partial |

Fixed + re-verified carried into this candidate (from R4,
re-proved in §10 below on `2302fc8a8`): first-session backup
identity (restore quarantine), busy-port frozen backend hang
(§4–§6 lane, not rerun here), §8 stale doc pin +
catalog-retry test isolation (§8 lanes).

## §10 Rollback / backup-restore — PASS on Linux (rerun 2026-12-25), Windows legs untested

Rerun in this lane on the exact candidate. Owner copy
untouched; all data homes were throwaway simulations.
Isolated runner, unique short scratch per run, tracked files
only (nothing new to stage): `test_gate_r4_s10_backup_restore.py`
(2) + `test_sb04_datahome_restore_chatclaim.py` +
`test_kf08_wal_backup.py` + `test_build_desktop_ps51_compat.py`
(2) = **20 passed** in 84.36 s (scratch `~/workspace/r5s1`);
backup API suite `test_p3_74_ops_channels_backups.py` =
**14 passed** in 156.97 s (scratch `~/workspace/r5s2`).
Secret scan on the candidate: **0 in 2,869 files** (§2);
first load unchanged 454,502 / 455,000 B gz. No defect was
found in this rerun, so nothing was fixed in-lane.

What the rerun proves on `2302fc8a8`:

1. **Backup from the candidate.** Real data home seeded only
   through Sangam's own API (account, chat, `theme: dark`,
   enabled automation, enabled workflow with webhook
   credential, personal API token, pending approval,
   `allow_always` permission), backed up via
   `POST /api/backups/run` (KF-08 WAL-safe): `ok` +
   `verified`, manifest present, 0 WAL sidecars in the
   backup folder.
2. **Restore onto a clean install + quarantine.** Backup
   database copied into a clean install's data home, real
   startup (`init_db` reconcile): login works, history chat
   and settings present, automation and workflow listed but
   **disabled**; webhook token cleared, personal token
   revoked, pending approval expired, `allow_always` back
   to `ask`, restored sessions ended, plain
   `DATA_HOME_NOTICE.txt` recorded, status
   `restore_quarantined`, pre-restore snapshot kept. The
   first-session-backup case (the R4 defect: backup taken
   before any restart carried no data-home identity and
   revived an enabled automation) now quarantines the same
   way — re-verified green on this candidate.
3. **Rollback rehearsal (Linux, rerun).** Previous version =
   `67e793b7b` archive (the R4 candidate; the owner's exact
   current copy is his laptop leg). Candidate code seeded a
   real home (register 201, chat 200); previous-version code
   then opened the candidate-era data: login 200, chats 200
   with the candidate-era chat present, automations 200 —
   program-only rollback lost nothing in this rehearsal.
   **Plain loss statement (unchanged): restoring a
   pre-candidate backup loses everything created after that
   backup; program-only rollback to the previous version
   kept it.** Manual-copy hazard stands (KF-R5-7): copying
   `sangam.db` without clearing `-wal`/`-shm` beside it can
   replay newer data over the restored backup; owner steps
   below include clearing them, and the CLI restore
   (`restore_zip`) already moves sidecars aside itself.
4. **Update/rebuild/uninstall preserve data (Linux
   simulation of the installer contract, rerun).** Program
   files replaced (update) then removed (keep-data uninstall
   default): `SangamData` database SHA-256 unchanged
   (`2bed7c80c3eeb5c1…` before and after), `.env` kept,
   candidate code reopened the kept data (login/chats/
   automations 200). Installer/uninstaller scripts state
   the same contract (`SangamData` + `.env` kept unless
   `-RemoveData`, `uninstall-sangam.ps1:5-11,84`).
   **Windows legs untested:** real installer/uninstaller/
   Search/taskbar execution is the owner's §11 leg; no
   Windows claim is made here.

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

## §12 Gate record (template lines, draft)

```text
PRE-OWNER-GATE record
Date/time (IST): 2026-12-25 14:23-14:28  Run by: gate-r5-static lane  Machine/OS: Linux VM x86_64
Branch: packet0/gate-r5-static from development-one
HEAD (full): 2302fc8a894d4bbf84cff76d8d8771e7bcba3b34
Tree (full): acce7dfb7bd5407cb0fea63128917ef15a623fd4
Dirty entries: 0  Tracked files: 3,061  Test files: 1,626
First load B gz / budget / headroom / files: 454,502 / 455,000 / 498 / 43
Version shown by app: 1.0.0
Archive (if owner asked): none - not asked, no ZIP made
Secret scan: 0 matches in 2,869 files, 8 patterns, no hits to classify; only .env.example tracked, key values empty
Fresh extraction: plain + spaces paths outside repo, 3,061 files/69 MB each, identical, contents vs runtime needs checked, imports from extracted copy proved, README/top-guide local links 0 broken, settings audit static (see S3 findings)
Frozen first-open fresh: not run in this lane - separate frozen lane
Frozen first-open old data: not run in this lane - with S4
Second launch: not run in this lane - with S4
Browser-not-open: not run in this lane - with S4
PowerShell 5.1 audit: 8 scripts / 3,304 lines scanned, ASCII/CRLF/no BOM, 0 post-5.1 patterns, 48 Verb-Noun tokens; banned-pattern test test_build_desktop_ps51_compat.py 2 passed isolated; 5.1 execution owed (Windows leg)
Suites: reconciled shards on this candidate, incomplete - known H-O 593/587/0/6, P2 2633/2531/1 named TTFT flake/101, Q-S 1098/1098/0/0, T-Z 286/285/0/1; subtotal 4610/4501/1/108; A-G + P1 still running; never a single green run
  unit: shards above  white-box: shards above  black-box: not run in this lane
  usability: not run (static settings audit only)  cosmetic: not run  end-to-end: not run in this lane
  reconciled? yes - parallel shard lanes on 2302fc8a8, A-G + P1 owed
Known-failure ledger: open blocking KF-R5-1..3 / open minor KF-R5-4..8 / standing KF-R5-9
Rollback rehearsed: yes, Linux rerun 2026-12-25 - previous version 67e793b7b opened candidate data (login/chats/automations 200, nothing lost); restoring a pre-candidate backup loses post-backup data, stated plainly  Backup location: throwaway simulation only - owner copy untouched, his backup step is owner-step 2 in S10
Backup/restore proof: PASS Linux rerun - s10+sb04+kf08+ps51 20 passed isolated, backup API p3_74 14 passed isolated; clean-install restore opened history/settings/automations  quarantine on restore checked: yes - workflows/automations off, webhook cleared, token revoked, approval expired, allow_always->ask, sessions ended, plain notice; first-session-backup case green
Untested legs (named): frozen first-open fresh+old, second launch, browser-not-open (separate lane), full suite A-G + P1, Windows rollback/installer/uninstaller execution, Windows GUI/WebView2/Search/taskbar/mic, PowerShell 5.1 execution, live providers/mailbox/phone copy/SW update cycle
Owner Windows proof: not run - owner not asked
Verdict (human, dated 2026-12-25): not passed - S4-S6 not in this lane, S8 incomplete (A-G + P1 running, 1 TTFT flake), S11 not run; S0/S1/S2 pass, S3 partial, S7 pass static, S10 pass on Linux
Claim allowed (dated, build-specific only): see below
```

## Claim allowed

"Candidate `2302fc8a8`, gate R5 static lane run 2026-12-25:
§0/§1/§2 pass, §3 partial (extraction rehearsal + static
settings audit with recorded findings), §7 pass static with
5.1 execution owed, §10 pass on Linux (backup/restore/
quarantine + rollback rehearsal rerun, no new defect found),
§8 reconciled shards incomplete (known 4,610/4,501/1/108,
A–G + P1 still running — never a single green run),
§4–§6/§11 not run in this lane — gate not passed." Nothing
stronger. Any merge after this stamp restarts the gate at §1.

## Close-out (2026-12-25, supersedes the draft lines above)

This section supersedes the §8/§12-draft/Claim lines above
where they said A–G + P1 were still running and §4–§6 were
not run. Final R5 evidence on candidate `2302fc8a8`, all
records-only lanes merged serially `--no-ff` into
`development-one` as merge lanes 31–38 (static `0a2db7f9b`,
§8 A–G `9fbe0964f`, H–O `4f3e787fb`, P1 `d23475a2f`,
P2 `289f66815`, Q–S `51604d752`, T–Z `ea5ce4bbc`,
§4–§6 frozen `d53b5ecee`), `development` synced tree-equal
after every merge; no code fix in any lane, no push, no ZIP,
owner not asked to test.

- §0/§1/§2 PASS: secret-shaped 0 in 2,869 scanned files,
  first-load 454,502 / 455,000 B gz.
- §3 PARTIAL: extraction rehearsal only (no delivery
  archive exists); recorded minors stand (Settings
  second-editor/search findings, ARCHITECTURE/CHANGELOG
  size in an archive, beginner GUI task proof owed).
- §4–§6 PASS on Linux bundle logic
  (`PREOWNER_GATE_R5_S46.md`): fresh ready 20.61 s / 16.79 s
  (minor, slow), second launch 2.94–4.49 s, browser trap
  zero, old data preserved, phone-width 390 no overflow.
  Windows GUI/WebView2/installer/Search/taskbar/mic and
  real provider/model/phone remain untested.
- §7 PASS static only; PowerShell 5.1 execution owed
  (Windows leg), regression test narrower than the audit.
- §8 reconciled shard total (never a single green
  full-suite run): **14,383 collected / 14,269 passed /
  1 failed / 113 skipped** — A–G 3,919/3,918/0/1,
  H–O 593/587/0/6, P1 5,854/5,850/0/4,
  P2 2,633/2,531/1/101, Q–S 1,098/1,098/0/0,
  T–Z 286/285/0/1. The 1 failure is the named TTFT timing
  flake (`test_performance_cluster.py::`
  `test_ttft_and_stage_timings_on_real_stream_route`),
  which passes isolated; recorded only, not weakened.
- §10 PASS on Linux; Windows legs untested.
- Usability/cosmetic/customer end-to-end gaps ledgered in
  the static record (§3/§9) remain open; §11 owner Windows
  proof NOT RUN.

**Verdict: PRE-OWNER-GATE R5 NOT PASSED as a full gate**
(§3 partial, §7 execution owed, usability/cosmetic/e2e
gaps open, 1 named TTFT flake, §11 not run). Merging these
records changed the HEAD, so the gate restarts:
**PRE-OWNER-GATE R6 from §1 on the exact merged HEAD**,
reusing R5 only as history. §11 only after §1–§10 pass on
that exact candidate.
