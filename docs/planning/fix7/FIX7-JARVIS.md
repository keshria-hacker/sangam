# FIX7-JARVIS — fix-and-perfect round 7, Jarvis hunt (2026-12-18)

Phases stopped, no new features/tools/functions/settings (tools stay
94), counts 729/4/0, no push. Base `430d5649`, branch
`fix7-jarvis`, worktree `../sangam-fix7-jarvis`, not merged.
Hunt: tool errors plain, approval exactly-once, undo restore
conflicts, telling dedupe/quiet hours, delegation cancel/caps,
workflow draft/activate safety, manifest drift, budget
local-free, secret scrub. Every defect below was reproduced by a
failing test in `tests/test_fix7_jarvis.py` first (16 failed on
base; the timeout test was then sharpened to the declared bound).

## Numbered defects fixed

Open surface / instant commands:

1. Aliases containing "and" ("video and audio", "quality and
   checks") were split by the lazy open regex into a surface plus
   a model "rest", so a pure open spent a model call on the word
   "audio". Longest known alias/title/id now wins, in the backend
   manifest and the frontend mirror; compound opens still work
   after the full alias, and "and then …" drops both joiners.
2. The "start page" alias never resolved: the tab/page suffix
   strip ran before the alias lookup and left "start". Exact
   alias wins first (backend + frontend mirror).
3. Instant reminders with a stated time the grammar cannot
   honour ("on Friday", "tonight", "in 2 weeks", "in an hour",
   "at 17:00", "tomorrow morning") saved a no-time reminder that
   would never announce, while the reply claimed no time was
   given. They fall through to the model (the FIX6 rule).
   "…in 30 minutes please" now parses instead of losing the
   time, and "remind me to" no longer saves a reminder titled
   "to".

Approvals / destructive bash:

4. Destructive-bash blacklist bypasses: `rm -rf ./`, `../`,
   `./*`, `../*`, `~/*`, `${HOME}/.`, `~/.`, `/etc/.`, `/etc/*`,
   `/home/<user>/*`, `/home/<user>/.`, `.*`, and target-before-
   flag (`rm / -rf`, GNU option permutation); recursive
   chmod/chown on `./`, `~`, or a home directory itself;
   `git -C repo push -f … main`, force after the branch
   (`push origin main --force`), `+HEAD:refs/heads/main`;
   `cp`/`mv`/`install` onto a device and `shred`/`wipefs`/
   `blkdiscard` of one; named fork bombs. Scoped paths stay
   allowed (`./build`, `../build`, `/home/user/project`,
   `/tmp/x`, feature-branch force push, `--force-with-lease`,
   reading a device with `cp /dev/sda backup.img`, and a branch
   merely containing "main" such as `main-feature`).
5. Approval-tray decision reasons were stored unscrubbed and are
   tray output; a labelled secret in a reason rode there. Reasons
   are secret-scrubbed like previews.

Executor exactly-once / plain errors:

6. Identical idempotent mutations in one model batch were not
   deduped (set_setting, switch_model, set_*_enabled, cancels,
   deletes, updates, calendar delete/update, telling prefs): a
   second delete errored confusingly, a second set_setting
   journaled a duplicate undo. Added to the in-batch dedupe set;
   a failed first attempt still retries for real.
7. A deduplicated repeat's copied result carried the original's
   Undo (journal id included), so Undo on the duplicate acted on
   the original. Duplicates now carry an honest "changed
   nothing" undo, and the descriptor refuses deduplicated
   results before the journal-id path.
8. Handler error dicts reached the model as a Python dict repr
   (`{'ok': False, 'error': …}`), not plain words. Content is now
   `Error: <plain reason>`.
9. Tool timeout messages named the executor default even when a
   declared wait had extended the bound. The effective bound is
   carried on the timeout and named in the message.

Secret scrub:

10. Recovery/backup/verification/one-time/security/oauth codes,
    signed/presigned/share URLs, magic/reset links,
    mongodb/connection URIs, service-account keys, access-key
    ids and financial identifiers (IBAN/SSN/account/routing
    numbers) rode through both the approval preview and the
    undo journal. Both scrubbers now cover them; identifiers
    that are not secrets (`client_id`, `public_key`, `key_id`,
    `pinned`) stay readable. Signed-URL query secrets (`?key=`)
    are scrubbed in the journal (preview already did), and
    JSON-quoted `"Authorization": "Token …"` in the preview
    (journal already did). Journal labels use the preview
    scrubber for parity.

Undo restore conflicts:

11. Undoing a workflow edit/delete whose definition held a
    secret restored the journal-scrubbed definition verbatim —
    destroying the secret (and sometimes the JSON). Update-undo
    now refills scrubbed secret leaves from the current
    definition by step id and refuses plainly when a placeholder
    cannot be refilled; recreate-undo (workflow gone, nothing to
    merge from) refuses plainly instead of writing a placeholder
    as the live secret.
12. Undoing an automation edit dropped redacted secret config
    keys while the automation stayed on, breaking its next run
    (or leaving a webhook unauthenticated). Secret leaves are
    refilled from the current config first.
13. `create/update_workflow` accepted definitions containing
    `[redacted]` / `***REDACTED***` placeholders (only the
    journal marker was refused), overwriting real secrets when
    copied from a redacted read. All markers refuse.

Workflow exactly-once / delegation caps:

14. Workflow idempotency scopes did not bind the payload: a key
    reused for a different definition/description replayed the
    first result, and the direct-node test scope was literally
    empty ids, so any keyed direct-node test replayed the first.
    Scopes now hash name/definition/description/trigger (create,
    update) and node/input/node-outputs (test). Same key + same
    payload still replays exactly once.
15. Delegation and workflow-run waits counted sleeps and ignored
    poll time, so on a slow laptop the wait overran its bound
    and the executor timeout could kill the handler while the
    work kept spending. Both waits use a monotonic deadline.

Telling / night:

16. One corrupt telling-preference field discarded every valid
    field except the off switches — a corrupt `quiet_start`
    lost a valid timezone/quiet pair, so tellings held/released
    at the wrong local time. Salvage is now per-field (quiet
    pair only when both halves validate). Unknown-key errors
    also stay plain with non-text keys instead of crashing.
17. Morning-report signature was id+status only: a changed
    failure reason with the same status was never re-told.
    Title/detail are part of the signature. A report whose
    telling was already acknowledged was counted as "told" and
    refreshed `told_at` on every read; only a pending telling
    counts as told.

Budget local-free:

18. `prices_for_model("Ollama::…")` was priced unknown
    (case-sensitive provider), and a catalog price could make a
    local model billable — a crossed cap could refuse the free
    local fallback. Locality now wins over catalog prices and
    provider spelling is case/space-insensitive, matching
    `single_call_once`; preflight's local checks likewise.
19. A negative `max_tokens` produced a negative worst-case
    estimate that subtracted from projected spend and slipped
    under a hard cap; junk `prompt_chars` crashed the estimate.
    Estimates clamp to non-negative and unknown on non-finite.

## Tests

- New `tests/test_fix7_jarvis.py`: 16 tests after one candidate
  was withdrawn (below). On base the first 16 all failed
  (reproduction); after fixes they pass.
- Neighbours (isolated runner, scratch `/dev/shm/f7j`):
  test_fix4_jarvis + test_fix5_jarvis + test_fix6_jarvis +
  test_permission_matrix + test_req_laws_agent_approval = 66
  passed; test_p47_telling + test_p47_surface_settings +
  test_p48_delegate + test_p48_night + test_p48_undo_journal =
  45 passed / 1 failed (the withdrawn night-title candidate,
  reverted and then green standalone); test_p49_night +
  test_p49_undo_coverage + test_p50_jarvis + test_p51_jarvis +
  test_p7_3_budgets_usage + test_executor_coverage +
  test_shared_executor_guards = 62 passed. Final re-run of
  test_fix7_jarvis + the p48 night dedupe test = 17 passed.
  No single green full run claimed.
- Tool count unchanged (94): no tool/function/setting added;
  `_wf_scope`/`_merge_redacted`/`_EffectiveTimeout` are private
  helpers.

## Honest remaining

- Withdrawn candidate: a night dedupe-key title difference is
  pinned cosmetic by `test_p48_night` (same task/cap/model/start
  is the identity); the title check was reverted, not forced.
- Workflow undo for a definition whose scrubbed JSON no longer
  parses (e.g. a Bearer header the canonical redactor mangles)
  refuses plainly rather than restoring; the secret is never
  destroyed, but that undo is unavailable until the step is
  edited by hand. Journaling the definition structured would
  close this and is a later, wider change.
- Round-6 remaining items still stand where not listed above
  (chat approval gate does not gate shell/code/file/git tools in
  typed chat — owner contract; `run_workflow` budget estimate
  counts spend step types, an agent/sub-workflow/loop step can
  spend more inside its own caps; file-restore root
  trust/TOCTOU; interrupted file-restore conflict retry;
  workflow run output/error text is not secret-scrubbed in
  `_wf_run_out`; `ai_assist` explain/debug truncates a huge
  definition in the prompt, read-only).
- Local green tests do not prove the owner's laptop/phone
  experience; retest after a push he instructs is the real
  proof. No zero-defect claim.
