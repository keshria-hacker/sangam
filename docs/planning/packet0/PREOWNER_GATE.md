# PRE-OWNER-GATE — checklist and harness

Status: **preparation only.** This document is the checklist to run
later on one exact candidate build. It is not a gate verdict, and
nothing in it says any current build has passed.

Definition: [STEP0_TK1_DEFINITIONS.md](../STEP0_TK1_DEFINITIONS.md)
§ PRE-OWNER-GATE. Current state: [CURRENT_STATE.md](../CURRENT_STATE.md).
First-open method: the first-run verification skill (launch it the
way the owner launches it; fresh data and old data; the exact
packaged artifact, not only the source tree; a frozen Linux proof
is bundle logic only, never Windows proof).

Programme order: GOV-FREEZE → SAFE-0 → **PRE-OWNER-GATE on the
exact candidate** → owner Windows proof → TRUST-KERNEL-1 →
beginner joins / Hindi floor → full backup → automation trust.

No push and no ZIP without a fresh explicit owner instruction.
The gate runs locally first; a ZIP exists only if the owner asks
for one after the gate record below is filled in.

---

## 0. What blocks the gate from even starting

Do not start the gate, and do not ask the owner to test, until
all of these are true. Record each with date and commit.

- [ ] SAFE-0 Batch 1 remainder merged, including the SB-03 lane
      (paired-device scope beyond credential mutations, settings
      stale-value CAS, dangerous-capability default audit).
      SB-03 needs the owner's yes before it is touched/merged.
- [ ] SB-07 lane merged. SB-07 also needs the owner's yes first.
- [ ] SAFE-0 Batch 2 done or explicitly re-scoped by the owner
      with the remaining items written in the known-failure
      ledger (§9), not silently dropped.
- [ ] Every lane intended for the candidate is merged serially
      into `development-one`, seam fixes done, and the merged
      tree re-verified (a surface green in a lane can break at
      the merge seam).
- [ ] Honest-label riders from the definition checked on the
      candidate: council labelled as one model with three lenses
      unless real multi-model runs prove otherwise; shown-once
      secrets actually copyable on a paired phone (no
      raw-clipboard bypass); no stale service-worker old/new
      frontend mix; frontend boot watchdog present so a hang is
      a visible plain error with a log path, not a white screen.
- [ ] First load within the 455,000 B gz budget, measured by the
      repo gzip-walk (§1). The budget is never raised to pass.

If any box is unchecked, the honest report is "gate not started,
blocked on X" — never a partial pass dressed as a pass.

## 1. Exact-candidate identity stamp

The gate is about **one** candidate. Any code, doc-pin, asset or
script change after stamping makes a new candidate and restarts
the gate from §1 (test evidence from the old stamp does not
carry over, except as history).

Run and paste the full output into the gate record (§11):

```bash
python scripts/preowner_gate_check.py
python scripts/preowner_gate_check.py --json
git rev-parse HEAD
git rev-parse 'HEAD^{tree}'
git status --porcelain        # must be empty
git ls-files | wc -l
git ls-files 'tests/test_*.py' | wc -l
```

Record, in the gate record:

- [ ] Date and time (IST), who ran it, machine/OS.
- [ ] Branch, full HEAD hash, full tree hash.
- [ ] Dirty entries = 0. A dirty tree is not a candidate.
- [ ] Tracked file count and `tests/test_*.py` count.
- [ ] First-load bytes gz, budget, headroom, file count
      (repo gzip-walk: eager import graph from `js/app.js` plus
      index/CSS/font/vendor/manifest, each file gzip-9, mtime 0 —
      same method as `_first_load()` in
      `tests/test_fix43_speed.py` and
      `scripts/preowner_gate_check.py`).
- [ ] Version string the app itself shows.
- [ ] If an archive is later made on the owner's word: archive
      file name, byte size, SHA-256, and the HEAD/tree it was
      packed from. The archive is stamped too, not just the tree.

`scripts/preowner_gate_check.py` only reports numbers. It never
prints a secret value and never says "pass". A human fills in
the verdict in §11.

## 2. Secret scan

Before any archive or push the owner might make, scan the exact
candidate. Fake test fixtures have blocked a push before
(2026-12-22); scrubbing is part of the gate, not an afterthought.

- [ ] `python scripts/preowner_gate_check.py` secret-shaped
      count recorded (counts and file paths only).
- [ ] Every hit classified by a human, one line per file in the
      gate record: fake fixture / documentation example /
      real-looking. Never paste the matched value anywhere.
- [ ] Fake fixtures are built dynamically in code (joined at
      runtime) so no secret-shaped literal ships; re-scan after
      scrubbing and record the new count.
- [ ] Any real-looking hit: **stop.** Do not pack, do not push.
      Tell the owner plainly, rotate/revoke that credential
      first, then make a new candidate (§1 restart).
- [ ] Confirm no `.env`, database, `SangamData/`, key file or
      owner data is tracked (`git ls-files` checked by eye for
      those names) and none is inside any archive listing (§3).
- [ ] API keys are never in chat, docs, or the gate record. The
      owner pastes keys into Sangam Settings himself.

A non-zero count of classified fake fixtures is a finding to
scrub, not automatically a real leak — and a zero count from
this pattern list is not proof no secret exists. Say both
plainly in the record.

## 3. Fresh extraction of the exact artifact

Verify the artifact the owner receives, not only the source tree.

- [ ] Pack only on the owner's fresh word; until then rehearse
      with a local archive that is not sent.
- [ ] Extract into a brand-new empty folder, outside the repo,
      with a plain path (and once under a path with spaces).
- [ ] List the archive contents; check against what the app
      needs at runtime: backend package, frontend, desktop
      shell, icons, build/install scripts, README. No
      intermediate build folders that look runnable and fail,
      no `.venv`, no databases, no owner data, no secrets (§2).
- [ ] Prove modules/assets load from inside the extracted copy
      with the source tree off the path, so a missing piece
      cannot be masked by the developer copy.
- [ ] Read README and top-level guides top to bottom as a
      newcomer: short, spaced, scannable, detail behind links,
      every link resolves inside the archive, architecture/file
      structure matches the actual tree. Clutter and dead links
      are gate findings.
- [ ] Settings audit by underlying setting, not screen by
      screen: one editor in one obvious place per setting,
      search returns that one place for plain words a beginner
      would type. Duplicated editors are a defect.

## 4. Frozen first-open — fresh data and old data

Launch the built/frozen app the way the owner launches it.
Automated tests passing is not a substitute.

Fresh data:

- [ ] Clean data home; first open shows the welcome screen,
      one calm ready line in plain words, no warning flood, no
      repeated registration lines, no broken placeholders.
- [ ] Welcome → account → setup → first chat walked as a
      beginner. A screen that needs a prerequisite says so in
      plain words with one obvious next step.
- [ ] Cold first reply timed (straight after launch) and warm
      reply timed; both numbers recorded. Output paints
      incrementally; Thinking shows real steps only.
- [ ] Main journeys walked: chat, research, documents, code,
      image/audio entry points, automations list, Settings
      search, profile. Each dependency state the owner can be
      in: working provider, dead/unauthorised provider, no
      provider, local/offline model. Fallback works or says
      plainly why not; never claims connected then fails.
- [ ] Long-output journey: a complete long program/document on
      the weakest model; if a limit stops it, the app says so
      plainly and Continue finishes without repeating or
      corrupting what arrived.
- [ ] Touch the UI mid-task: expand/collapse Thinking, open
      menus, one loading indicator only, stale error notes gone
      on retry. Suggestion chips read in the user's voice and
      work when clicked.
- [ ] Phone width (390px) as its own journey: layout, tap
      targets, composer, first-load bytes, warm reload bytes.
      Pairing success with a crowded slow phone view is partial.
- [ ] Draft never lost: type, fail a send, reload — draft
      preserved; cleared on success.

Old data (upgrade):

- [ ] Start from the previous release state: older database,
      older settings, stale cache, saved theme/appearance/model
      choices. Let the app upgrade them itself.
- [ ] Open history/list screens a returning user opens first;
      walk main screens under the saved preferences, not fresh
      defaults.
- [ ] Restored/swapped database is quarantined before serving:
      workflows/automations off, tokens revoked, approvals
      expired, plain notice shown (SAFE-0 restore quarantine).
- [ ] Both data homes populated: plain split-brain warning,
      nothing silently merged.
- [ ] Service worker: old frontend + new backend (and the
      reverse) cannot mix silently; boot watchdog shows a plain
      error with log path instead of a white screen.

Frozen proof on Linux is bundle logic only. The Windows GUI,
WebView2, installer, Search, taskbar icon and mic legs stay
**untested** until the owner's laptop proof (§10) — name them
untested in every report, never "ready" or "properly tested".

## 5. Second launch

- [ ] Close fully, launch again from the same entry point:
      opens normally, data intact, no "already running" trap,
      no second copy fighting over the data home.
- [ ] Launch while already running: one clear behaviour
      (focus existing window or plain message), no double
      backend, no double-spend path.
- [ ] Launch after a killed/crashed process: recovers or says
      plainly what happened, with a log path.
- [ ] Rebuild/update over the installed copy preserves owner
      data; uninstall preserves data or asks plainly first.

## 6. Browser must not open

Desktop Sangam opens in its own window. A browser opening is a
gate failure, not a cosmetic issue.

- [ ] Desktop launch (fresh, second launch, shortcut, Search):
      no browser window/tab opens at any point.
- [ ] Failure paths too: backend fails to start, port busy,
      WebView2 missing — plain error in the Sangam window/log,
      never a silent fall-back to opening Sangam in a browser.
- [ ] Links that leave Sangam open in the browser only when the
      owner clicks them, showing their real destination first.
- [ ] `start.bat` (source/browser mode) is a separate, clearly
      labelled path; it is never what the desktop shortcut runs.

## 7. PowerShell 5.1 audit (oldest supported shell)

Audit shipped build/install/launch scripts against Windows
PowerShell 5.1 — the shell the owner's Windows ships — not the
newer shell on a developer machine. A command can parse in a
current shell and be an invalid parameter combination in 5.1,
and then the build fails before it starts.

Scripts in scope (check the candidate tree, do not trust this
list): `desktop/build-desktop.ps1`, `desktop/build-desktop.bat`,
`desktop/install/install-sangam.ps1`,
`desktop/install/uninstall-sangam.ps1`, `start.bat`,
`scripts/quality.ps1`, and any new `.ps1`/`.bat` in the stamp.

- [ ] Every shipped script read line by line for 5.1-incompatible
      syntax and parameter sets (e.g. newer-only operators,
      encoding defaults, `&&`/`||` pipeline chaining, ternary
      and null-coalescing operators, parameters added after 5.1).
- [ ] Banned patterns pinned in a regression test so a later
      batch cannot reintroduce them; test name recorded.
- [ ] Build/install scripts fail loudly: window stays open on
      failure, full output in a log file the owner can send,
      final output checked to exist and be non-empty before
      "done" is printed. No empty folder under a success message.
- [ ] Icon derived from the current in-app logo (never the old
      three-node logo), valid `.ico` with every required size,
      checked rendered at taskbar/title-bar/shortcut sizes on
      light and dark backgrounds.
- [ ] Where 5.1 cannot run (Linux), this static audit is part
      of the untested leg — record it as such; the owner's
      Windows run (§10) is the proof.

## 8. Full testing and counting rules

Targeted probes prove the changed lines, not the product the
owner receives. Every archive, however small the fix, gets the
full gate on the exact tree being packed. If time or a blocker
prevents the full gate, the delivery message itself says so,
names the suites that did not run, and calls it an interim fix.

Suites that must run on the stamped candidate:

- [ ] Unit tests written alongside the program (the whole
      collected suite, isolated runner, unique scratch).
- [ ] White-box: internals the candidate touched, effect/
      approval kernel paths, restore/undo/resume/replay paths.
- [ ] Black-box: beginner journeys end to end (§4), no
      knowledge of internals, every visible mode/feature picked
      with a real request in each.
- [ ] Usability: beginner tasks (find the one Settings editor,
      pair a phone, recover a draft, understand an approval's
      real recipient/destination/amount before approving).
- [ ] Cosmetic: alignment grid, no duplicated titles/controls,
      contrast/overflow/tap-target/layout-shift probes, plus a
      human look at the screens the owner stares at most —
      probes passing does not prove it looks premium; record
      where it is still busier or plainer than the reference.
- [ ] End-to-end customer journeys on the extracted artifact
      (§3), desktop and phone widths, re-rendered after merge.

Counting rules (so numbers can be trusted and compared):

1. Report collected, passed, failed, skipped, errored — from
   the runner output, never from memory or an earlier run.
2. A reconciled run (several partial runs stitched together) is
   labelled reconciled, with each part's date/HEAD/scratch
   named. It is evidence, not a single green full run; never
   report it as one.
3. Overlapping subsets are named as overlapping; counts from
   overlapping runs are never added together.
4. A failure reproduced identically at the base commit is
   recorded as pre-existing with the base hash — and still
   listed in the ledger (§9). "Pre-existing" explains origin;
   it does not delete the defect.
5. Flakes: rerun in isolation on a quiet machine. A journey
   spoiled by shared-resource contention is rerun serially;
   until it passes quiet, it stays a named open defect blocking
   the claim it belongs to. Never claim a flake is fixed from
   one green rerun without naming it.
6. Skips are listed with reasons. A skipped live leg (provider,
   mailbox, mic, real phone) is untested, not passed.
7. First-load, cold/warm timings and test-file counts are
   measured on the stamp (§1), quoted with date and HEAD.
8. Registry counts are quoted only as status counts with
   date/HEAD (729/4/0 of 733 at the last recorded stamp);
   never a percent-complete, never the retired coverage
   figures.
9. Defect counts come from the ledger (§9), counted, not
   estimated. If not yet counted, say so and say when.

## 9. Known-failure ledger format

One ledger per candidate, kept with the gate record. Every
failure, skip-with-reason, untested leg and honest Partial goes
in — including pre-existing ones. Nothing is deleted from the
ledger; fixed items move to "fixed, re-verified" with evidence.

| Field | Meaning |
|---|---|
| ID | Stable, e.g. `KF-01`; never reused |
| Found | Date, candidate HEAD (short), who/how found |
| Area | Journey/screen/suite; file or test name |
| What happens | Plain words: what the owner would see |
| Expected | What should happen instead |
| Severity | Blocks gate / blocks owner proof / minor |
| Origin | New in candidate / pre-existing at `<base>` / unknown |
| Evidence | Runner output, log path, screenshot kept internal |
| Decision | Fix now / owner decision owed / accepted for this candidate (owner's word, dated) |
| Re-verify | Same first-open path that exposed it, result, date |

Gate rule: any "blocks gate" item open = gate not passed.
"Accepted for this candidate" needs the owner's explicit word
recorded with date; silence is not acceptance.

Standing honest items that always appear until closed with
live proof: SG-0095 (Partial by re-decision), SG-0184 and
SG-0189 (live-provider runs owed), SG-0676 (live real-time
voice engine owed), wake word not shipped, Windows
GUI/installer/Search/taskbar/mic untested until §10.

## 10. Rollback and backup/restore proof

- [ ] Before the owner touches the candidate: his current
      working copy and data home are backed up, and the backup
      location is written in the gate record.
- [ ] Rollback rehearsed locally: candidate removed, previous
      version restored, owner data intact, app opens. Steps
      written in plain words the owner could follow, one step
      at a time.
- [ ] Backup/restore proof: back up from the candidate, restore
      onto a clean install, open history/settings/automations;
      restored authority is quarantined (workflows off, tokens
      revoked, approvals expired) until re-approved. A backup
      that has never been restored is not done.
- [ ] Update/rebuild/uninstall each preserve owner data (§5).
- [ ] If rollback would lose anything created in the candidate,
      that is said plainly before the owner starts, not after.

## 11. Owner Windows proof — one step at a time (~10 minutes)

Only after §§1–10 are recorded. Send the owner **one simple
step at a time** in plain English, wait for his photo/result,
then send the next. Say what the step does and what cannot
break. Never a multi-step list. If he says skip or cannot send
more output, stop asking and reproduce here.

Each step below is one message. Total owner time ≈ 10 minutes.

1. "I am sending one file. Save it. Nothing on your laptop
   changes yet. Tell me when it is saved."
2. "Double-click the file to open it. Tell me what you see."
   (Extract/install step, exact clicks for the candidate.)
3. "Now press the Windows key, type **Sangam**, and press
   Enter. Sangam should open in its own window. No browser
   should open. Tell me what opened."
4. "Look at the taskbar icon. It should be the Sangam logo,
   clear, not blurry. Tell me yes or no."
5. "Close Sangam. Open it again from Search. It should open
   the same way, with your things still there."
6. "Click New chat. Type: `hello`. Press Send. Tell me how
   many seconds before words start appearing."
7. "Type a long request (for example: write a full small
   program). Tell me if the answer finished fully or stopped
   in the middle."
8. "Click Settings. Search for `dark mode`. There should be
   one clear place. Tell me if you see duplicates."
9. "Click the mic button beside Send and speak one line in
   English. Tell me if your words became text."
10. "On your phone, open Sangam the way you paired it before.
    Send one message. Tell me if it worked and if anything
    looked crowded or cut off."
11. "That is all. Tell me in your words: good, or what felt
    wrong. Your old copy and data are backed up; nothing is
    lost either way."

Record his exact verdict, date, and the candidate stamp (§1)
together. His retest is the proof; local green runs are not.

**Claim rule.** A pass earns only a dated, build-specific claim,
for example: "Candidate `<HEAD short>`, tested `<date>`: gate
record complete, owner Windows proof done on `<date>`, ledger
items KF-… still open." Never "perfect", never "bug-free",
never "all entries inside", never a percent-complete. If the
owner finds a defect, it goes in the ledger, the fix makes a
new candidate, and the gate restarts at §1 for the parts the
fix touched — retest by the same path that exposed it.

## 12. Gate record template

Copy this block per candidate; fill every line or write
"not run — reason". An empty line is a failed record.

```text
PRE-OWNER-GATE record
Date/time (IST):            Run by:              Machine/OS:
Branch:                     HEAD (full):         Tree (full):
Dirty entries:              Tracked files:       Test files:
First load B gz / budget / headroom / files:
Version shown by app:
Archive (if owner asked):   name / bytes / SHA-256 / packed from HEAD:
Secret scan: count, per-file classification, rescan count:
Fresh extraction:           path, contents checked, links checked:
Frozen first-open fresh:    cold s / warm s / journeys walked:
Frozen first-open old data: upgrade from / quarantine checked:
Second launch:              Browser-not-open:
PowerShell 5.1 audit:       scripts read / banned-pattern test:
Suites: collected / passed / failed / skipped / errored
  unit:        white-box:        black-box:
  usability:   cosmetic:         end-to-end:
  reconciled? parts + dates/HEADs:
Known-failure ledger:       open blocking / open minor / fixed+reverified:
Rollback rehearsed:         Backup location:
Backup/restore proof:       quarantine on restore checked:
Untested legs (named):
Owner Windows proof:        date / his exact words:
Verdict (human, dated):     gate passed for this candidate / not passed — why:
Claim allowed (dated, build-specific only):
```
