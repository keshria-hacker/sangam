# Sangam — current state (single source of truth)

Updated 2026-12-24 for a model switch (owner order 00:35 IST:
maintain every document perfectly so another model can
understand and continue; no unnecessary things). If any other
document disagrees with this file, this file wins. Update it in
the same commit as any state change. History lives in
`CHANGELOG.md` and `HANDOVER.md` — do not copy it back here.

## Branches — the truth

- **`development-one` — the working branch.** All new work
  starts and lands here (via short-lived lane branches merged
  `--no-ff`). Merge lane 18 merged `packet0/suitefix-y1`
  `f3c125f9a` into `864948353`. Any merge changes the HEAD,
  so the gate restarts at §1 on the exact merged HEAD.
- **`development` — full history + clean code, local only.**
  Before merge lane 18 it was at `73009652f` (4,178 commits,
  tree `d2593e44f`, exactly the then `development-one` tree);
  merge lane 18 appends one commit whose tree is exactly the
  new `development-one` tree. It exists so no history is lost.
  **After every `development-one` merge, update it the same
  way:** create one new commit with
  `git commit-tree <new development-one tree> -p <previous development> -p <new development-one>`,
  verify the new tree equals the new `development-one` tree,
  then fast-forward the `development` ref to it. Never
  rewrite, delete, or push `development`.
- **`integration/full-program` (`a8b734eb6`) — history parent
  only.** Do not build on it or transplant its tree.
- **`main` and the archive branch — historical only.** Not
  bases for new work; do not re-add deleted docs/probes.

**No push and no ZIP** without a fresh explicit owner
instruction. All earlier push/delivery orders have expired.

- **Full-history ZIP (owner order 2026-12-24 00:38 IST):**
  after the work/gate — **not now** — the owner wants a ZIP
  of the `development` branch **including `.git`**, with all
  4,160+ commits, so he can push it himself. Do not make or
  send it until he says so; the no-push/no-ZIP gate above
  stands until then.

## Where the programme stands

Owner order 2026-12-23 14:46 IST: test the report, feasibility
study and requirement collection perfectly, test the
requirements, then do everything. Perfect is the target —
never claim perfect before full testing plus the owner's
Windows and phone retest. Order (definitions in
[STEP0_TK1_DEFINITIONS.md](STEP0_TK1_DEFINITIONS.md)):
GOV-FREEZE → SAFE-0 → PRE-OWNER-GATE on the exact candidate →
owner Windows proof → TRUST-KERNEL-1 → beginner joins / Hindi
floor → full backup → automation trust.

Done and merged into `development-one` — do not re-fix:

- **SAFE-0 Batches 1+2 complete** (SB-01…SB-09): effect-based
  safety — never-Always approval floor for
  delete/publish/spend/send, email/notify/http never auto-send
  on any path (incl. AI-planted, enable-arming,
  version-restore, undo/resume/replay), disabled means
  disabled (incl. public webhook), default-off + no
  PUT-reactivation, scheduler truth, data-home reconcile,
  restore quarantine, paired-device scope (no credential
  minting), markdown phishing/hidden-link surfaces, memory
  scope, egress/share, sandbox honesty, untrusted
  MCP/OpenAPI/skill definitions.
- **Honest riders** (`honest-riders` lane): council is one model,
  three lenses, labelled as such everywhere; clipboard
  copy via the LAN-safe helper incl. shown-once secrets;
  service-worker version handshake + reload banner; boot
  watchdog (plain error + Reload, never a white hang).
- **Secret scrub complete:** `scripts/preowner_gate_check.py`
  rescan = **0** secret-shaped matches (2,863 files scanned
  at merge lane 18; first-load 454,508 / 455,000 B gz).
  Scrub again before any ZIP the owner pushes.
- **Known failures fixed:** the 5 pre-existing failures
  (Lane Z) and the 2 `test_p51b114_f` failures (Lane Z2, from
  `085ad2cf5`) are fixed truthfully and re-verified. No
  production code was changed for either lane.
- **Frozen proof done (Linux):** exact candidate `d63fa024f`
  built via `desktop/build-desktop.sh`, extracted archive,
  clean env, source off path — backend cold/warm/old-data and
  second-launch attach proved, browser never invoked; plain
  no-GUI preflight and frozen backend keeping its DB in
  SangamData fixed and re-proved. Windows legs untested.

**PRE-OWNER-GATE R2 did not pass** (ran on `8315e7d83`,
record `51854b23f` on `packet0/preowner-gate2`): §8 full
suite sections X/Y owed, §4 frozen proof owed at that time
(now done on `d63fa024f`, but the candidate has since moved),
§11 owner Windows proof not run. No gate-pass claim exists.

**Suite Y lane Y1 merged** (merge lane 18,
`packet0/suitefix-y1` `f3c125f9a` from `858e66e79` into
`864948353`, no push, no ZIP): the 311 n–p ledger entries
(317 collected with the truncated p49 param expanded) rerun
isolated — final 316 passed / 1 failed, last pin fixed and
re-verified isolated, so all 317 pass across those runs
(not one green full suite). Genuine code fixes: instant
grammar, grouped-card redaction leak, JS surrogate emoji,
i18n exports, telling ETag, deterministic OpenAPI
operationId, scrub/redaction/entity perf fast paths.
First-load 454,508 / 455,000 B gz; `ruff check tests/`
clean. Merge seam isolated, short scratch: 87 passed
(sample across Y1 groups — `test_p51c_nonchat` both
journeys, doc pins b100/b104/b105, `test_p47_telling`,
sb03/sb07/sb09, `test_p9_auto_builder`, honest riders,
lint-zero, README/swarm doc pins, first-load); doc pins
re-run on the final CURRENT_STATE text (see merge
commit); secret rescan 0 in 2,863 files. Detail in `CHANGELOG.md` and
Honest residuals below. Merge restarts the gate on the
exact merged HEAD.

## Exact next step

1. Suite Y fix lane Y1 done and merged (merge lane 18,
   `packet0/suitefix-y1` `f3c125f9a` into `864948353`):
   the 311 `test_[n-p]*` Suite Y ledger entries (317
   collected) fixed truthfully, incl. genuine code fixes
   (instant grammar, card redaction leak, JS surrogate
   emoji, i18n exports, telling ETag, deterministic
   OpenAPI operationId, perf fast paths), no test
   weakened. It also fixes the sibling
   `test_p51c_nonchat` automation 409 residual recorded
   at merge lane 15 (automation created enabled
   explicitly; disabled-means-disabled law kept).
   Merge seam isolated, short scratch: 87 passed
   (sample across Y1 groups + doc pins + lint +
   first-load; see merge commit); doc pins re-run on
   the final CURRENT_STATE text;
   secret rescan 0 in 2,863 files; first-load
   454,508 / 455,000 B gz. Merge restarts the gate on
   the exact merged HEAD. Before it, Suite Y fix lane
   Y2 done and merged (merge lane 17,
   `packet0/suitefix-y2` `8f4e5bb27` into `bc849bfa5`):
   the 23 `test_[q-s]*` Suite Y ledger entries fixed
   truthfully, incl. 1 genuine bug in code (`GET /runs/live`
   cancel-flag snapshot race in `runs_routes.py`), no test
   weakened. Merge seam isolated, short scratch: the
   23 q–s nodeids + doc pins (`test_readme_human_2026_12_22`
   + `test_swarm_h_docs`) 32 passed; doc pins re-run on the
   final CURRENT_STATE text (see merge commit); secret
   rescan 0 in 2,863 files; first-load 454,969 / 455,000 B
   gz. The sibling `test_p51c_nonchat` automation 409
   residual below is still red — see Honest residuals.
   Merge restarts the gate on the exact merged HEAD.
   Before it, Suite Y fix lane Y3 done and merged
   (merge lane 16,
   `packet0/suitefix-y3` `23185b83d` into `f333840d3`):
   the 7 `test_[t-z]*` SUITE_LEDGER_B nodeids fixed
   truthfully (1 already passed, 6 fixed), no production
   code changed, no test weakened. Merge seam isolated:
   the 7 nodeids + doc pins (`test_readme_human_2026_12_22`
   + `test_swarm_h_docs`) 16 passed; secret rescan
   0 in 2,863 files; first-load 454,969 / 455,000 B gz.
   The sibling `test_p51c_nonchat` automation 409 residual
   below is still red — see Honest residuals. Merge
   restarts the gate on the exact merged HEAD. Before it,
   the Y-known lane (merge lane 15, `packet0/y-known`
   `26fd93354` into `858e66e79`): 3 verified reds fixed,
   seam 3 tests + doc pins 12 passed. Before that, the lint
   lane (merge lane 14, `packet0/lint-zero` `85a6f8793`
   into `36225a78b`): `ruff check tests/` 988 → 0 and
   `test_lint_tests_zero` passes, test not weakened;
   seam lint test + doc pins + first-load 18 passed.
   777 errors fixed in code (import order/multiple imports,
   unused imports, explicit `check=False`/`strict=False`,
   percent-format JS harnesses rewritten as concatenation,
   one-line statements split, pathlib, loop-variable
   shadowing, blind-exception and other small fixes; one
   targeted `noqa: PLW1641` for an intentionally garbage
   `__eq__` double). The remaining 211 are covered by three
   justified `tests/**` per-file-ignores in `pyproject.toml`:
   ARG002 (37) + ARG005 (169) — test doubles and
   monkeypatched lambdas must keep production parameter
   names for keyword calls, same rationale as the global
   ARG001 and providers ARG002 ignores; PLR0917 (5) — same
   test-helper rationale as the existing PLR0913 ignore.
   Spot sections passed isolated (lint gate, JS harness
   parity, desktop/chat/dictation doubles); the stale
   docs-pin and behaviour-drift failures in Honest
   residuals are pre-existing at `36225a78b`, not lint
   changes.
2. On the exact current `development-one` HEAD, run the §8
   full suite (unit + white-box + black-box + usability +
   cosmetic + end-to-end; checklist
   [packet0/PREOWNER_GATE.md](packet0/PREOWNER_GATE.md)).
   Report collected/passed/failed/skipped/errored from the
   runner output only, keep the X/Y known-failure ledger with
   a delta against the R2 ledger, and label any stitched run
   "reconciled" — never as one green full run.
3. Re-gate from §1 on that exact HEAD (identity stamp first;
   evidence from an older HEAD does not carry over).
4. **KF-08 (WAL backup) is blocked awaiting the owner's yes**
   for the `sangam-kf08` worktree (`packet0/wal-backup`).
   Tell him plainly, once; keep unblocked work running.
5. Owner Windows proof (§11) only after the gate passes on
   the exact candidate — one simple line at a time.

Then, in order: TRUST-KERNEL-1, beginner joins / Hindi floor,
full backup, automation trust.

## Counts (quote with date/HEAD, never percent-complete)

- **729 Implemented / 4 Partially / 0 Not implemented of 733**
  (`FEATURE_TRACEABILITY.json`). Companion inventory
  726 / 4 / 3 Not Verified (SG-0120, SG-0121, SG-0138).
- **122 numbered given entries** in `ALL_GIVEN_LINKS.md`
  (116 URL rows, 115 unique URLs, 6 name-only; never "122
  unique projects"). Same-rubric recount 2026-12-23 at
  `84258f4a9`: have 15, partial 84, missing 5, flagged 7,
  not-required 5, unverified 6. Earlier 93/18 figures retired.
- Requirement registry `REQUIREMENT_REGISTRY.json` is
  generated by `scripts/build_requirement_registry.py` —
  regenerate, never hand-edit or hand-count.
- First-load pin 454,508 / 455,000 B gz — 454,508 B gz used,
  492 B headroom (
  measured 2026-12-23, repo gzip-walk). The budget is never
  raised to pass.
- 1,623 tracked test files at the merge-lane-6 measure;
  1,624 `tests/test_*.py` / 3,055 tracked files at merge
  lane 18. Version 1.0.0.

## Gates that stand until the owner overrides them

- No push, no ZIP without his fresh explicit word; ZIP only
  after full white-box/black-box end-to-end testing and
  frozen first-open proof. Never fake a ready Windows `.exe`.
- Email never auto-sends. AI-drafted automations never
  auto-activate. Delete/publish/spend/send always need
  approval (never-Always floor). Typed prompt never lost.
- Flagged decisions stay parked until he decides: voice
  cloning, FaceSwap, own-app analytics, OS tweaking. Live
  conference is future-only. All-Indian-languages expansion
  is held; the Hindi/Hinglish floor still gets built.
- Licences: adapt mechanisms/design, credit in
  `THIRD_PARTY_NOTICES.md`, keep other projects' names and
  branding out of Sangam; never copy code ignoring its
  licence, build harm tools, or strip model safety. Defensive
  security and red-teaming Sangam's own guardrails are in
  scope; a user-installed local model is supported.
- API keys never in chat or in files; the owner pastes them
  into Sangam Settings himself.

## Honest residuals — not done, not claimed

- 4 Partials stay Partial: SG-0095 (by re-decision),
  SG-0184 + SG-0189 (live-provider runs owed), SG-0676
  (live real-time voice engine owed). Wake word not shipped.
- Windows GUI/installer/Search/taskbar/mic proof is the
  owner's laptop only. Owner-confirmed so far: desktop app +
  chat working 2026-12-20; browser via `start.bat` runs
  perfectly 2026-12-21. Settings retest still owed.
- Live legs unexercised for lack of keys/devices: real
  mailbox, live providers, phone copy of shown-once secrets,
  real service-worker update cycle, mobile quality/latency.
- No single green full-suite run exists yet — that is the
  exact next step above. Never claim perfect/zero defects.
- **Suite A2 5 failures fixed** (`packet0/suitefix-a2` from
  `db0cbb886`, not yet merged; no push, no ZIP): rerun of
  the a–m sections isolated reproduced 4,357 passed /
  5 failed / 7 skipped of 4,369 (4,362 junit + 7 subtests).
  Two genuine redaction gaps in the Y1 scrub fast path
  (`2fa`/`pass phrase` labels, plus `pwd` and bare
  lowercase PAN in the same class) fixed in code; stale
  pins to current truth (settings GET `revision`, Alembic
  78 revisions/head `sb08share1a2` in docs, i18n
  `formatDate`/`effectiveReplyLanguage` live exports).
  Fixed + related files whole isolated: 69 + 20 passed.
  Suite B / full suite / gate still owed.
- Suite X ledger (89 failures at `bf49e04f2`): rerun on
  `c159b53b8` was 85 failed / 4 passed; suitefix-x
  (`eb8f4f8b9`, merged merge lane 13) fixed 84 (stale pins
  to current truth, safety floor/born-off/plain-message
  drift, 3 genuine bugs:
  summary truncation, resume-fit message, missing
  Alembic revision `sb08share1a2`). Sole remaining was
  `test_lint_tests_zero` (ruff 988 over tests/); the lint
  lane (`packet0/lint-zero` `85a6f8793`, merged merge
  lane 14) drives it to 0 — see Exact next step 1.
- **Suite Y fix lane Y1 merged** (`packet0/suitefix-y1`
  `f3c125f9a` from `858e66e79`, merged merge lane 18 into
  `864948353`; files `test_[n-p]*`, 184 files): 311 ledger
  entries, 317 collected, rerun isolated 37/277/3 →
  220/97/0 → 269/48/0 → 316/1/0 with the last pin fixed
  and re-verified isolated — all 317 pass across those
  runs, not one green full suite. Stale doc/perf/plain
  pins to current truth, born-off + effect-ack fixtures,
  safety law kept; genuine fixes listed above. Merge
  conflicts (6 files) resolved keeping the stronger
  merge-lane-15/16/17 pins where both sides fixed the
  same test (`test_p51b104_f`/`test_p51b105_f` doc pins
  re-based to first-load 454,508; `workspace_browser`
  headless-shell lookup kept; `test_p51c_nonchat`
  combines the 409 refusal assert with the effect-ack
  enable). First-load 454,508 / 455,000 B gz. Suite Y
  ledger / full suite still owed.
- **Suite Y fix lane Y2 merged** (`packet0/suitefix-y2`
  `8f4e5bb27` from `858e66e79`, merged merge lane 17 into
  `bc849bfa5`; files `test_[q-s]*` of the Suite Y ledger,
  23 entries = 16 failed + 7 errors at `bf49e04f2`):
  rerun isolated on current HEAD was 15 failed / 1 passed /
  7 errors (skills output-type already green; the 7 ref4
  Playwright errors were a too-long Chromium socket path
  from the scratch dir, not the app — short scratch fixes
  the launch). All 23 now pass: 7 plain-message pins to
  current plain sentences with raw internals asserted
  absent, 2 born-off fixtures enabling their own workflow
  explicitly, stale pins (routes 1284→1287, create-hub
  heading class, SBOM 30→31 pins = 29 exact + chromadb/
  tokenizers range, research query stem strips the
  trailing `?`), and 1 genuine bug fixed in code —
  `GET /runs/live` snapshotted `browser_running` before
  its awaited disk reads but read the cancel flag after,
  so a finishing driver reported running with
  `browser_cancel_requested=False` after an accepted
  cancel; both flags are now snapshotted together.
  Final isolated run: 25 passed (23 q–s + lint-zero +
  first-load 454,969/455,000 B gz, unchanged; no frontend
  change). Merge seam (lane 17): 23 q–s nodeids + doc pins
  32 passed isolated, short scratch; secret rescan 0 in
  2,863 files. Suite Y ledger still owed.
- **Suite Y fix lane Y3 merged** (`packet0/suitefix-y3`
  `23185b83d` from `858e66e79`, merged merge lane 16 into
  `f333840d3`): the 7 `test_[t-z]*` failures in
  SUITE_LEDGER_B (base `bf49e04f2`) reran isolated on
  `858e66e79` — 1 passed, 6 failed; all 6 fixed
  truthfully (plain-message pin, `--accent-text` contrast
  pin, briefing 201-char preview vs full chat digest,
  `workspace_browser` Chromium lookup incl. headless-shell
  to avoid the deep-scratch SingletonSocket abort). The 5
  touched files pass whole isolated: 56 passed. No
  production code changed; first-load unchanged
  454,969 / 455,000 B gz. Suite Y ledger still owed.
- **Y-known 3 failures fixed** (`packet0/y-known`
  `26fd93354` from `858e66e79`, merged merge lane 15;
  no production code changed, no test
  weakened): (1) 2 stale docs pins —
  `test_p51b104_f.py::test_docs_current_to_batch103`
  (`44af66385`) and
  `test_p51b105_f.py::test_docs_current_to_batch104`
  (`43819186e`) re-pinned to current truth: seam hashes
  with commit counts in HANDOVER/ALL_GIVEN_LINKS (dated
  history), exact 729/4/0 counts and CURRENT_STATE
  pointers in the short front-door docs. (2)
  `test_p51c_nonchat.py::test_workflow_template_run_and_ai_plain_state`
  now asserts the SAFE-0 truth: running a disabled
  workflow returns **409** plain ("switched off, so it
  did not run"), creates no run, and enable-then-run
  succeeds (202, succeeded). Isolated: the 3 tests
  passed; the 3 full files 19 passed / 1 failed — the
  failure is the sibling
  `test_automation_run_delete_undo_journey` (same
  disabled-means-disabled drift: expects 200 running a
  disabled automation, now 409), outside this lane's
  assigned 3. **Sibling residual recorded merge lane
  15 (same merge commit):** seam re-verified it still
  red isolated (1 failed, 409 vs expected 200); not
  fixed or weakened here, still red for the Suite Y
  ledger then; **fixed by Y1 (merge lane 18)** — the
  automation is created enabled explicitly and the seam
  re-verified it green. Suite Y ledger still owed.

## How to test

```bash
.venv-linux/bin/python scripts/run_isolated_tests.py \
  --cached-embeddings --scratch-dir <unique-workspace-scratch> \
  -- <pytest args>
```

The isolated runner copies tracked files only, so **stage new
files (`git add <path>`) before testing** or they will not be
in the snapshot. Always use a unique scratch directory inside
the workspace per run (parallel runs must not share one).
Test the built/frozen app first-open and main journeys before
any ZIP or ready claim.
