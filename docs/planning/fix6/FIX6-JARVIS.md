# FIX6-JARVIS — fix-and-perfect round 6, Jarvis hunt (2026-12-18)

Phases stopped, no new features/tools/functions/settings (tools stay
94), counts 729/4/0, no push, flagged untouched, language held, no
API keys. Base `1b8391d9`, branch `fix6-jarvis`, not merged.
Hunt: agent harness/tools correctness, approvals, undo journal,
telling engine retention, delegation, night queue,
workflows-from-prompt, open_surface/settings operable, instant
commands, exactly-once/budget, secret scrub. Every defect below was
reproduced by a failing test in `tests/test_fix6_jarvis.py` first
(17 failed on base, then green; one descriptor test added after).

## Numbered defects fixed

Telling retention (the named remainder):

1. Pending needs-you/urgent tellings were never pruned — a year of
   ignored failures grew the queue and every digest read without
   bound. Retention is now bounded safely: prune only when create
   AND update stamps are both over 365 days old (a live source
   re-tells on every collect and refreshes the update stamp, so a
   live need is never pruned), plus a 5,000 pending-important hard
   cap per user, oldest needs-you first, urgent last (a pruned
   live-source telling is re-created by the next collect because
   its dedupe row is gone). Recent (120-day) urgent rows are kept,
   as the FIX5-REL test pins.
2. A telling whose notification inbox row was deleted/pruned stayed
   pending needs-you forever (only a read row resolved it). Source
   gone now resolves it — guarded to keys that really parse back
   (a hashed 200-char key never closes on a failed parse).

Night queue:

3. Re-queueing after a finished item with a full-length (200-char)
   dedupe key silently returned the finished item: the fresh-key
   suffix was sliced off by the 200-char cap, the insert collided,
   and nothing was queued. The suffix now fits inside the cap.
4. Overlong title (>200) / task (>8,000) / model (>200) were
   silently truncated at storage — an agent task cut
   mid-instruction ran anyway. Refused plainly instead.
5. Morning-report signature was counts-only: a night whose items
   changed but whose counts did not (one failure swapped for
   another) was never re-told. Signature now hashes item
   id+status (order-independent); stored reports carry it, so
   pre-fix reports re-tell once.
6. A corrupt negative stored item cap subtracted from tonight's
   committed total at run time, widening the per-night budget cap.
   Only positive finite caps count as committed (report precedent).
7. `list_items` / `run_due` / undo `list_entries` crashed on
   `limit=inf`/`nan`/junk (`int()` OverflowError/ValueError).

Secret scrub / undo journal:

8. `scrub_payload` key set disagreed with the approval preview:
   `cvv`, `jwt`, `salt`, bare `private`/`encryption`/`master`,
   `passphrase`, `pwd`, `pin`, `card_number`,
   `connection_string` and a short `auth` value rode through
   journaling and `get_workflow` verbatim. Key names now use the
   approval segment check plus the expanded pattern (segment
   matching keeps `pinned`/`shipping` intact; a bare `key` keeps
   only a known setting name, so setting-restore payloads survive).
9. JSON-quoted `"Authorization": "Token …"` in a workflow
   `definition_json` string was journaled verbatim (the canonical
   header pattern needs the bare colon form). Scrubbed.
10. Journal labels were stored unscrubbed and are list output
    (bell panel / tool): a title carrying `api_key=…` rode there.
    Labels are secret-scrubbed at journal time.
11. Undo descriptor: a deduped queue/delegate repeat (which
    created nothing) offered Undo = cancel/stop the original;
    `test_workflow_node`'s descriptor still claimed "nothing was
    saved" for write steps. Both honest now.

Approvals / exactly-once:

12. Destructive-bash blacklist missed `rm -rf /home`,
    `${HOME}`, `$HOME/.`, `.`/`..`/`*` (the cwd itself), `/opt`,
    `/lib`, `/srv` and other system roots; `git push -f … main`,
    `git push origin +main` and `HEAD:main` force spellings;
    recursive `chmod`/`chown` on system roots (`/etc`…); quoted
    `dd of="/dev/sda"`; and `tee /dev/sda`. Scoped paths
    (`./build`, `build/*`, `/tmp/x`, feature-branch force push)
    stay allowed.
13. Approval tray `pending()`/`tray()`/`get()` iterated the item
    dict without the lock `defer`/`decide` mutate under — a tray
    poll racing a defer eviction could crash on dict resize.
    Reads now hold the (re-entrant) lock.
14. Identical `diary_write` / `git_commit` calls in one model
    batch were not deduped (duplicate diary row; second commit of
    the same message). Added to the in-batch dedupe set.

Instant commands / workflows-from-prompt / delegation:

15. Instant reminder leading time phrases ("remind me in 2 hours
    to call", "remind me tomorrow to call") saved a no-time
    reminder titled with the whole phrase; a stated-but-invalid
    time ("in 0 minutes", "tomorrow at 25 pm") also saved a
    no-time reminder that would never announce. Leading grammar
    parses; invalid stated times fall through to the model.
16. "create a note about cats" saved a note whose text was
    "about cats". The filler is stripped (a colon keeps words
    verbatim: "note: about cats").
17. Workflow `ai_assist` edit mode truncated the definition at
    6,000 chars in the prompt, so the model drafted from a partial
    graph and saving silently dropped every step past the cut.
    Oversize edits refuse plainly; hand-editing stays available.
18. Delegation: `wait_seconds=NaN` silently became a 0s wait and
    `inf` a 120s one (refused now); exact agent id/name lookup
    searched only the newest 200 agents, so an older specialist
    was "not found" however exactly named. Exact lookup first,
    bounded list only for partial matching.

## Tests

- New `tests/test_fix6_jarvis.py`: 18 tests. On base, the first
  17 all failed (reproduction); after fixes, 17 passed, then the
  descriptor test was added with its fix.
- Neighbours (isolated runner, scratch `/dev/shm/f6jar`):
  test_fix4_jarvis + test_fix5_jarvis + test_fix5_reliability +
  test_p47_telling + test_p47_surface_settings + test_p48_night +
  test_p48_undo_journal + test_p49_night +
  test_p49_undo_coverage + test_p50_jarvis + test_p51_jarvis =
  101 passed / 1 failed — the failure was this round's own
  regression (`git push --force-with-lease` matched the new `-f`
  pattern), fixed and pinned in the new tests. Re-run of
  test_fix6_jarvis + test_fix5_jarvis + test_permission_matrix +
  test_p48_delegate + test_req_laws_agent_approval = 63 passed.
  No single green full run claimed.
- Tool count unchanged (94): no tool/function/setting added;
  `_report_signature`/`_bounded_limit` are private helpers.

## Honest remaining

- Round-5 remaining items still stand where not listed above
  (chat approval gate does not gate shell/code/file/git tools in
  typed chat — owner contract; `run_workflow` budget estimate
  counts spend step types, an agent/sub-workflow step can spend
  more inside its own caps; file-restore root trust/TOCTOU;
  interrupted file-restore conflict retry).
- Pending-important telling cap can, in a >5,000 flood, prune an
  unseen needs-you row whose source is gone; live sources
  re-create theirs on the next collect. That trade is stated, not
  hidden — unbounded growth was the alternative.
- `ai_assist` explain/debug still truncates a huge definition in
  the prompt (read-only; no steps can be lost by saving, because
  nothing is saved from those modes).
- Local green tests do not prove the owner's laptop/phone
  experience; retest after a push he instructs is the real proof.
  No zero-defect claim.
