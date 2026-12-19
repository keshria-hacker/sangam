# FIX31-B — backend reliability/security/Jarvis (worker B)

Base `0ed47c45` (fix30 seam), branch `fix31-b`, worktree
`sangam-fix31-b`. Phases stopped, no new features, no push/ZIP.
7 defect groups fixed, regression tests in
`tests/test_fix31_backend.py` (13 tests, all passing).
FIX30-B work was read first and not repeated.

## Groups

1. **Approval exactly-once / eviction fairness**
   (`skills_v2_routes.py`, `agent_runtime/approval.py`): two
   concurrent skill-run resumes on one approval both passed the
   pending check, both awaited the script-hash re-check, and
   both ran the script on one approval. The pending entry is
   now claimed synchronously (pop-by-identity) before any
   further await; the loser reads as unknown (404). Bootstrap
   claim made identity-explicit the same way. Separately, one
   account flooding the pending skill/bootstrap stores (256) or
   the deferred-approval tray (512) evicted another account's
   oldest pending approval, denying it unseen; the flooding
   owner's own oldest pending now evicts first (decided tray
   items still evict before any pending one).
2. **PAT session-only boundaries** (`account_security.py`): an
   admin-lite PAT could run the staged team pipeline
   (`POST /teams/pipeline` — plan/spec/execute/verify/fix, with
   `lookout_confirmed` self-supplied past the block gate) and
   start a knowledge crawl (`POST /knowledge/crawl`) by
   self-supplying `approved=true`, including `allow_local=true`,
   which bypasses the public-address SSRF check and fetches
   localhost/LAN pages into the owner's knowledge store. Both
   are session-only now; reads, crawl cancel, pipeline goals
   and ordinary admin-lite writes are unchanged.
3. **Secret scrub camelCase/PKCE labels** (`response_events.py`,
   `contracts.py` mirrored, `agent_runtime/approval.py`,
   `run_history.py`, `undo_journal.py`): camelCase compound
   labels rode through both canonical scrub lists —
   `refreshToken=`, `dbPassword=`, `apiSecret=`, `otpSecret=`,
   `awsSessionToken=` (the generic label wants a separator
   before the secret word) — plus PKCE/OAuth/device-code
   credential names with no recognised secret word:
   `code_verifier=`, `client_assertion=`, `deviceCode=`,
   `userCode=`, `activationCode=`, `privateKeyHex=`,
   `walletSeed=`. The secret suffix must end the label, so
   `tokenCount=`, `secretary=`, `passwordless=` survive. The
   dict-key scrubbers (approval preview, replay, undo journal)
   learned the PKCE/OAuth names too.
4. **Destructive bash** (`permission_policy.py`,
   `run_guardrails.py`): dot-segment rm spellings resolving
   onto protected roots were only ask-tier (`rm -rf /tmp/../etc`,
   `/./etc`, `/etc/./`, `/home/<a>/../<b>`); `rsync --delete`
   onto a protected root and `mv` of a protected root were
   allow-tier (rm -rf spelled as mirror/move); persistence
   writes were allow-tier (autostart entries, user systemd
   units, cron spool, `/proc/sys` kernel writes); shredding a
   credential file was allow-tier; `init 0`/`telinit 6` bypassed
   the shutdown block. All block now. Ask tier gained
   cloud/IaC destroy verbs (kubectl delete, terraform destroy,
   recursive bucket deletes, az/gcloud delete, helm uninstall),
   storage destroy (lvremove/vgremove/pvremove, zpool destroy,
   btrfs subvolume delete, snapper delete, shred), persistence/
   admin changes (crontab install/remove, systemctl
   enable/disable/mask, userdel/groupdel, iptables -F, ufw
   disable, mount/umount with arguments) and
   `docker compose down -v`. Scoped forms stay allowed
   (`rsync --delete /etc/ ./backup/`, `mv ./build /tmp/build`,
   `crontab -l`, bare `mount`, `terraform plan`); scoped
   recursive delete stays ask as before. The classifier stays
   syntactic: arbitrary code (`python3 -c shutil.rmtree("/")`)
   is not classified — code execution itself remains
   approval-gated and voice tap-only.
5. **Voice tap-only external verbs** (`voice/session.py`):
   external/MCP `void_*`, `wire_*`, `donate_*`, `recharge_*`
   (money), `shred_*`, `empty_*`, `expunge_*`, `deprovision_*`
   (destroy/access removal) were voice-approvable. Tap-only
   now. `write_file`/`create_note`/`pin_note` stay
   voice-approvable per recorded design.
6. **Agent-runtime validation / huge inputs**
   (`agent_runtime_routes.py`, `agent_runtime/loop.py`,
   `agent_runtime/orchestration.py`): plan (500), contract
   (500 each), compact/resume messages (2000) and file lists
   (1000), flow tasks (2000) and hive inbox (1000) were
   unbounded body-cap-sized lists on the event loop; bounded
   at the route schemas (422, not 500). `compact()` stringified
   every message whole and retained all of them to use only
   the first user / last assistant text; it is one pass now,
   truncating before retention, naming non-text content instead
   of repr-ing it whole, and a junk `max_chars` degrades to the
   default. The eval proposer 500'd on a string `cases` count
   and produced a nan delta (invalid JSON) on inf/nan scores;
   junk reads as no score, numeric strings still work.
7. **Night detail scrub parity** (`night.py`): the stored
   night detail was scrubbed, but the run-due response returned
   the automation's raw detail/error verbatim (provider errors
   can embed keys), and the execution-failure return did the
   same. Detail is scrubbed once, before both the stored write
   and the returned result.

## Verification

- `tests/test_fix31_backend.py`: 13 passed.
- Related: fix30 backend, security redaction, account security,
  run guardrails, p47 voice, batch10 agent/skills, fix28/fix29
  security — 212 passed with 1 failure that was scratch
  disk-full on shared `/dev/shm` (`database or disk is full`
  creating an index), not code; that file
  (`test_p3_3_run_guardrails.py`) rerun alone: 102 passed.
- Night p48/p49 + voice + fix9 speed: 31 passed, 1 failed —
  `test_first_load_excludes_analytics_metrics` measures
  454,804 > 453,500 cap. That is the base seam's own recorded
  first-load number (base commit message: "first-load 454,804
  merged"); this branch touches no frontend files, so the
  failure is pre-existing at base, not introduced here. Seam
  should re-base the cap or trim first-load.
- Full suite / smoke are the seam's job, not run here.

## Honest remainders

- Owner-scope/IDOR, telling, undo and night claim paths were
  swept again (conditional updates, owner filters, exactly-once
  claims all present from prior rounds); no new defect claimed
  there beyond groups 1 and 7.
- Council/debate/research/media/eval runs remain PAT-allowed:
  spend-only with no tool authority found, same distinction as
  prior rounds. Proposal apply of an owner-approved proposal
  remains PAT-allowed by design.
- Nothing here is claimed fixed for Abhishek or zero-defect;
  his laptop/phone retest is the real proof.
