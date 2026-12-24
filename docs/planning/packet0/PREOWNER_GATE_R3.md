# PRE-OWNER-GATE R3 record — candidate `db0cbb886`

Run 2026-12-24 ~11:38–11:45 IST, Linux VM (x86_64), lane
`packet0/gate-r3`. Checklist: [PREOWNER_GATE.md](PREOWNER_GATE.md).
**Verdict: NOT PASSED.** §8 full suite is owed to sibling lanes
(Suite A2 fix, Suite B n–z) and §11 owner Windows proof was not
run (owner not asked to test yet). Parallel fix lanes merging
after this stamp make a new candidate and restart the gate at
§1; this evidence is bound to the stamp below only. No push,
no ZIP, no merge.

## §1 Identity stamp — PASS (measured)

```text
HEAD db0cbb886fac654081c9402f860093f6b7488eb0 (development-one base)
tree 1b47bf9a156531fc58bd5d233ff49ff70a705478
dirty entries 0; tracked files 3,055; tests/test_*.py 1,624
first load 454,508 B gz / 455,000 budget (492 headroom, 43 files)
version 1.0.0 (pyproject.toml)
archive: none (no owner word for a ZIP)
```

## §0 Start blockers — mostly clear, one caveat

SAFE-0 Batches 1+2 incl. SB-03/SB-07 merged and honest riders
merged (CURRENT_STATE.md); first load inside budget (§1).
Caveat: sibling fix lanes were still running, so "every lane
intended for the candidate merged" is not finally true — any
later merge restarts the gate. KF-08 (WAL backup) still awaits
the owner's yes; it was not touched here.

## §2 Secret scan — PASS (pattern list only)

`scripts/preowner_gate_check.py`: **0 secret-shaped matches in
2,863 scanned files** (all 8 patterns 0). Tracked sensitive
names: only `.env.example` (empty/placeholder values); no
`.env`, database, `SangamData/`, key file or owner data
tracked. Zero from this pattern list is not proof no secret
exists; re-scan before any archive/push the owner makes.

## §3 Fresh extraction — PARTIAL (rehearsal, no delivery archive)

`git archive HEAD` extracted to a fresh folder under a path
with spaces: 3,055 files, 69 MB, no `.env`/`SangamData/`/
`.venv`/ZIP inside; backend imports from the extracted copy
with the source tree off the path (`backend.main` resolved
inside the extraction). README is 182 lines; local links all
resolve in README (19), ARCHITECTURE.md (4) and docs/README.md
(15). Not proved: the exact delivery-archive composition (a
git archive also carries tests/docs) and a full settings
duplicate-editor audit — targeted settings/usability tests in
§8 sample only. ARCHITECTURE.md is 4,370 lines (detail doc,
behind links; recorded, not changed).

## §4 Frozen first-open — PARTIAL (Linux bundle logic only)

Built from the extracted copy by the user route
`desktop/build-desktop.sh` (rc 0, incl. its `Sangam --check`
smoke; dist 366 MB), copied to a clean folder with spaces,
clean env, cwd `/`, browser traps armed (§6):

- `--check`: rc 0 in 0.62 s, created no data.
- GUI launch with no window backend: plain one-paragraph
  message (install GTK/WebKit or Qt; chats/settings unchanged;
  NOT opened in a browser), rc 1 in 0.54 s, data untouched.
- Fresh backend (`--sangam-backend`): `/api/auth/status` 200
  (`registration_open:true`) after **22.15 s** cold on this
  contended VM (sibling suites running — not a laptop number);
  DB created at `SangamData/history/sangam.db`, not in bundle.
- Old data (simulated only — no previous-release DB fixture):
  restart on existing data + stale marker, HTML root 200
  (63,953 B) in 3.08 s, marker preserved. Saved-theme/settings
  GUI walk, restore quarantine and split-brain legs were not
  re-walked on this candidate.
- Not run: welcome→account→chat GUI journey, cold/warm chat
  reply timing, long-output/Continue, mid-task UI, phone
  width, draft-loss, live/dead/no/local provider states.
  Windows GUI/WebView2/installer/Search/taskbar/mic: untested.

## §5 Second launch — PARTIAL

Warm second backend launch on same data: ready in 3.77 s,
auth status intact. GUI launch while backend running: rc 1
(no-GUI preflight here; attach behaviour not proved on this
candidate). Killed-process recovery, rebuild/update and
uninstall data preservation: not run.

## §6 Browser must not open — PASS for legs run (Linux)

`BROWSER` and PATH shims (`xdg-open`, `sensible-browser`,
`x-www-browser`, `www-browser`) logged every invocation across
§4/§5/§10 runs: **never invoked**, including the no-GUI
failure path. Static: the only `webbrowser.open` in
`desktop/shell.py` is the external-link bridge (http/https
only, owner click). Windows shortcut/Search legs untested;
`start.bat` remains the separate labelled browser path.

## §7 PowerShell 5.1 audit — PASS static, 5.1 run owed

All 8 shipped scripts read/scanned (3,304 lines:
`desktop/build-desktop.ps1/.bat`, `desktop/install/*.ps1/.bat`,
`start.bat`, `scripts/quality.ps1`): ASCII + CRLF; no `??`,
`?.`, `&&`/`||` chaining, ternary, `utf8NoBOM`, `-Parallel` or
other post-5.1 patterns; every cmdlet used exists in 5.1.
Build script logs to `desktop-build.log`, pauses on failure,
checks the exe exists, is non-empty and fresh before "Done".
Banned-pattern regression test:
`tests/test_build_desktop_ps51_compat.py` (2 tests — Tee-Object
ban + Invoke-Step shape; narrower than this audit, recorded).
Icon: `desktop/Sangam.ico` valid, 836,749 B, 26 entries,
16–256 px. Actual PowerShell 5.1 execution is the owner's
Windows leg (§11), untested here.

## §8 Full suite — OWED (sibling lanes), sample only here

Not duplicated: Suite A2 fix and Suite B n–z lanes own §8 on
this candidate family; their collected/passed/failed/skipped/
errored numbers must land before any gate pass. Sample run
here (isolated runner, unique scratch): PS5.1 compat, honest
riders, packet0 first-open, latest usability + cosmetic,
first-load speed, README-human — **31 passed, 0 failed**
(10.53 s). That is a sample, not the full suite, and not a
green full-suite claim. Usability/cosmetic beyond those files
(beginner tasks, human premium look) remains owed with §8.

## §9 Known-failure ledger (standing, this candidate)

| ID | Item | Severity | Decision |
|---|---|---|---|
| KF-R3-1 | §8 full suite not yet reported by sibling lanes | blocks gate | owed |
| KF-R3-2 | §11 owner Windows proof not run | blocks owner proof | after gate |
| KF-R3-3 | Windows GUI/installer/Search/taskbar/mic untested | blocks owner proof | §11 |
| KF-R3-4 | KF-08 WAL backup awaits owner's yes | minor here | owner decision |
| KF-R3-5 | Cold fresh backend 22.15 s on contended VM; laptop cold start unmeasured | minor | re-measure quiet/§11 |
| KF-R3-6 | SG-0095 Partial (re-decision); SG-0184/SG-0189 live-provider, SG-0676 live voice owed; wake word not shipped | standing | honest Partial |
| KF-R3-7 | PS5.1 regression test narrower than §7 audit | minor | widen later |
| KF-R3-8 | ARCHITECTURE.md 4,370 lines | minor | recorded |

## §10 Rollback / backup-restore — PARTIAL rehearsal

Local rehearsal only: `SangamData` copied aside (2 files),
candidate restarted on mutated data, then data deleted and
backup restored — restart ready in 3.31 s, HTML root 200,
browser trap empty. Owner's real copy/data backup, rollback
steps for him, and restore-quarantine proof on this candidate:
not done (owner not asked to test yet).

## §11 Owner Windows proof — NOT RUN

Owner not asked to test yet, per instructions. No claim.

## Claim allowed

"Candidate `db0cbb886`, gate R3 run 2026-12-24: §1/§2/§6/§7
(static) pass, §3/§4/§5/§10 partial Linux rehearsals, §8 owed
to sibling lanes, §11 not run — gate not passed." Nothing
stronger. Any merge after this stamp restarts the gate at §1.
