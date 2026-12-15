# P24-AUTO-AGENT — automation + agent reliability hunt (Phase 24)

Branch `phase24/auto`, base `362c93cc`. Counts unchanged: 729 / 4 / 0.
Language held, flagged decisions untouched, no push/packaging.
No new routes/tools/tables/Alembic (head stays 66); no frontend
change, so the first-load budget is untouched. Email still has NO
agent send tool (pinned in the new suite); AI-drafted automations
still never auto-activate; delete / publish / spend still wait for
approval. P23/P22 records were read first; nothing below repeats
their fixes (approval/bundle/check-history scrubbing, lease,
approval race, plan-first, idempotency already done).

Failing-first: `tests/test_p24_auto_agent.py` (17 tests; 14 failed
pre-fix, spring-gap/missed-slots/email-guard passed).

## Findings fixed

- **DST fall-back returned a next_run in the past — duplicate
  burst.** With a timezone, the next wall-clock time was mapped
  with fold=0; during the repeated hour (e.g. 01:30 EST after
  01:30 EDT) that first occurrence is already past, so the
  scheduler fired, advanced to another past time, and would burst
  duplicate runs for up to an hour. Ambiguous wall times now fire
  once at their first occurrence: the wall clock advances past
  each already-passed first occurrence until the instant is
  genuinely future (fold is pinned explicitly — it leaked through
  `replace()`). Spring-gap behaviour is unchanged (fires that
  day), and missed-slot counting across the repeat counts only
  first-occurrence slots.
- **Bundle/history scrubbing missed numeric and key-material
  secrets.** `pin: 123456`, `otp: 987654`, `api_key: 12345678`
  were not strings, so they were never blanked; `ssh_key` /
  `pgp_key` / `gpg_key` were not secret names; a secret used as a
  dict key rode along verbatim (and into the scrubbed-path list);
  a secret in the workflow name rode into the bundle while its
  readme claimed none were included. All scrub now, named in
  `scrubbed`; counts/limits that merely mention tokens
  (`token_count`, `max_tokens`) and lookalikes (`monkey`,
  `pinned_output`) stay readable. History redaction also covers
  tuple/set/bytes shapes.
- **Run export carried raw secrets.** The export file — meant to
  be handed to someone else — included the raw definition, raw
  run input/output and raw event details, literal step
  credentials included, unlike the scrubbed bundle. It now passes
  `scrub_for_export` (the history redaction); the owner's own run
  view is unchanged, and ordinary evidence (names, URLs, outputs)
  survives.
- **Windows file-step traps.** A UTF-16LE file (Windows Notepad /
  PowerShell `Out-File` default) read back as NUL-riddled
  mojibake presented as success, in both `file_read` and the
  automation file check; BOM-marked UTF-32/16/8 now decode as
  marked. A backslash path meant a subfolder on Windows but a
  literal backslash-named file elsewhere; backslashes are folder
  separators on every OS. A write whose name Windows would mangle
  or refuse (reserved device names `con.txt`/`NUL`/`com1`,
  trailing dots/spaces it silently strips, `:` ADS syntax, other
  invalid filename characters) is refused plainly instead of
  succeeding on one OS and corrupting on another; reads stay
  permissive. `file_write`/`file_append` write bytes, not text —
  Windows text mode translates `\n` to `\r\n`, so disk bytes never
  matched the dedupe comparison, the reported byte count, or the
  byte-exact pending-append recovery.

## Evidence

- New file: 17 passed. Pre-fix: 14 failed / 3 passed.
- Isolated (`run_isolated_tests.py --scratch-dir /dev/shm/p24auto`):
  new + P17–P23 auto/agent **93 passed**; P10-auto + P11 + P13–P16
  auto/agent + OPT6 workflows + P8-chat2 timezone + security
  redaction **112 passed + 1 split-run artifact**
  (`test_automation_nonstring_model_recorded_not_poison` found a
  model left by an earlier file in the combined run; passes
  standalone, 1 passed — unrelated to this batch's surfaces).
- Ruff: new test file clean; touched backend files at the
  pre-existing backlog count (282 before and after).

## Honest leftovers

- Ambiguous wall times fire once (first occurrence), so a
  minutely cron has a one-hour gap at fall-back rather than
  running the repeated hour twice — chosen over duplicate daily
  runs; a frequent-cron-only second pass is a product choice if
  ever wanted.
- UTF-16 without a BOM still decodes as UTF-8 replacement text;
  only BOM-marked files (what Windows tools write) are detected.
- A pre-existing Linux file with a literal backslash in its name
  is no longer addressable by a file step (the backslash now
  means a folder, as on Windows).
- Live legs unexercised (no keys/devices): a real Windows laptop
  running these file steps, a paired device reading an export.
- Carried: mutation-lock table growth (P20); a timed-out sync
  handler's thread may still apply its effect (P22).
