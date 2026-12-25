# PRE-OWNER-GATE R6 record (static sections, in progress) — candidate `d25def2c1`

Started 2026-12-25 IST, Linux VM (x86_64), lane
`packet0/gate-r6-static` in `~/workspace/sangam-r6-static`,
created from the exact candidate below
(`development-one@d25def2c1`, clean). Local only, no push,
no ZIP, owner not asked to test. Checklist:
[PREOWNER_GATE.md](PREOWNER_GATE.md) §0–§12. R5 evidence on
`2302fc8a8` is history only and does not carry over — every
number below was rerun/remeasured on `d25def2c1`.
**Verdict: NOT PASSED / IN PROGRESS** (§4–§6 frozen lane
owed, §8 shards running in parallel lanes, §11 not run).
This record lane is **not merged** — merging restarts the
gate; the candidate stays frozen until R6 closes.

## §1 Identity stamp — PASS (measured)

`scripts/preowner_gate_check.py` and `--json` both ran clean
(exit 0, identical numbers):

```text
HEAD d25def2c18a65d5779d41a0328980efc90855b0d (development-one)
tree e218b807ee95dda0746f0e386c0076bfbc69628f
branch packet0/gate-r6-static (from the candidate)
dirty entries 0; tracked files 3,069; tests/test_*.py 1,626
first load 454,502 B gz / 455,000 budget (498 headroom, 43 files)
secret-shaped 0 in 2,877 scanned files (see §2)
version 1.0.0; archive: none (no owner word for a ZIP)
```

Delta vs R5 candidate `2302fc8a8`: +8 tracked files (the 8
R5 record files; docs-only merges 31–38 + close-out),
test files unchanged 1,626, first load unchanged
454,502 / 455,000 B gz, scanned files 2,869 → 2,877.
Frontend and `desktop/` are byte-identical to the R5
candidate (`git diff` empty for those paths).

## §0 Start blockers — PASS to start, with caveats

- SAFE-0 Batches 1+2, KF-08 and honest riders merged
  (CURRENT_STATE.md); council is one model, three lenses,
  labelled as such. No code changed since the R5 candidate
  (records + docs only), so no new start blocker was
  introduced; live legs (paired-phone copy, real
  service-worker update cycle) remain unproved.
- Caveat: §8 shards and the §4–§6 frozen rerun are still
  owed/running in parallel lanes, so suite/frozen evidence
  is incomplete. Any fix that merges restarts the gate.

## §2 Secret scan — PASS (pattern list only)

**0 secret-shaped matches in 2,877 scanned files** (all 8
patterns 0). Zero from this pattern list is not proof no
secret exists; re-scan before any archive/push the owner
makes. No `.env`, database, `SangamData/`, `.venv`, key
file, ZIP/EXE or owner data is tracked (extraction check
in §3 confirms the same for the archive contents).

## §3 Fresh extraction — PARTIAL (rehearsal, no delivery archive)

`git archive HEAD` extracted outside the repo to two new
empty folders — plain path and a path with spaces. Both:
3,069 files, 69 MB, byte-identical (`diff -rq` clean). No
`.env`, `SangamData/`, `.venv`, `.git`, database, ZIP or
EXE inside either copy. Runtime needs present (backend,
frontend, desktop shell, `start.bat`, `requirements.txt`).
Imports proved from the extracted spaces-path copy with
the source tree off the path (clean env, cwd `/tmp`, only
the extraction's `mainfiles/` on `PYTHONPATH`):
`backend.main` resolved inside the extraction and built
its FastAPI app (24 routes at import). Not proved: the
exact delivery-archive composition (no archive exists
until the owner asks). Recorded minors carried from R5
(frontend unchanged): Settings second-editor/search
findings, ARCHITECTURE.md 4,370 lines / CHANGELOG.md
7,417 lines in an archive, beginner GUI task proof owed
with §4/§8.

## §4–§6 Frozen first-open / second launch / browser trap — owed

Not run yet in R6 (separate frozen lane on this exact
candidate). R5 §4–§6 PASS on Linux bundle logic is history
only. Windows GUI/WebView2/installer/Search/taskbar/mic
and real provider/model/phone remain untested.

## §7 PowerShell 5.1 audit — PASS static, 5.1 run owed

All 8 shipped scripts rescanned (3,304 lines, byte-identical
to the R5 candidate): all ASCII, CRLF throughout (0 LF-only
lines), no BOM, 0 hits for post-5.1 patterns (`??`, `?.`,
`utf8NoBOM`, `ForEach-Object -Parallel`, `Join-String`,
`Get-Error`, `Test-Json`, `Tee-Object`, `pwsh`,
`Start-ThreadJob`). Icon `desktop/Sangam.ico` 836,749 B.
Banned-pattern regression test
`tests/test_build_desktop_ps51_compat.py` passed as part of
the §10 set below (20 passed). Actual PowerShell 5.1
execution is the owner's Windows leg (§11), untested here.

## §8 Full suite — shards running, incomplete

Record lanes on this exact candidate (not merged):
T–Z done (`packet0/gate-r6-s8tz`,
`PREOWNER_GATE_R6_S8_TZ.md`): 286 collected / 285 passed /
0 failed / 1 skipped, one invocation, delta zero vs R5.
H–O (`packet0/gate-r6-s8ho`) first parallel attempt was
terminated (SIGTERM) part-way with no failures shown —
not counted, rerun owed. A–G, P1, P2, Q–S owed. No §8
total exists yet for R6, and any total will be a
reconciled shard sum, never a single green full-suite
run. The only tests run in this lane are the §7/§10 sets
below.

## §9 Known-failure ledger (standing, this candidate)

Carried from R5, re-checked where this lane reran:
§3 partial + Settings/archive minors, §7 execution owed,
usability/cosmetic/customer end-to-end gaps open, first-load
headroom only 498 B, SG-0095 Partial (re-decision),
SG-0184/SG-0189 live-provider and SG-0676 live voice owed,
wake word not shipped, §11 not run. New in R6: §4–§6 and
§8 reruns owed/in progress on `d25def2c1`.

## §10 Rollback / backup-restore — test sets rerun, full proof owed

Isolated runner on the exact candidate:
`test_gate_r4_s10_backup_restore.py` +
`test_sb04_datahome_restore_chatclaim.py` +
`test_kf08_wal_backup.py` +
`test_build_desktop_ps51_compat.py` = **20 passed** in
89.52 s (scratch `~/workspace/r6s10`); backup API suite
`test_p3_74_ops_channels_backups.py` = **14 passed** in
176.38 s (scratch `~/workspace/r6s10b`). The full §10
rehearsal narrative (clean-install
restore quarantine, rollback, update/uninstall preserve
data) are owed for R6 close-out; R5 §10 PASS on Linux is
history only. Windows legs untested.

## §11 Owner Windows proof — NOT RUN

Owner not asked to test. Only after §1–§10 pass on this
exact candidate.

## Claim allowed

"Candidate `d25def2c1`, gate R6 static lane started
2026-12-25: §1 stamp and §2 secret scan pass (0 in 2,877
files, first-load 454,502/455,000 B gz), §3 partial
(extraction rehearsal), §7 pass static with 5.1 execution
owed, §10 test sets 20 + 14 passed with full proof owed,
§4–§6/§8 reruns owed or running, §11 not run — gate not
passed, in progress." Nothing stronger.
