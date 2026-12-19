# FIX32-B — backend reliability/security/Jarvis (worker B)

Base `5058bc63` (fix31 seam), branch `fix32-b`, worktree
`sangam-fix32-b`. Phases stopped, no new features, no push/ZIP.
6 defect groups fixed, regression tests in
`tests/test_fix32_backend.py` (9 tests, all passing).
FIX31-B work was read first and not repeated.

## Groups

1. **PAT session-only boundaries** (`account_security.py`,
   `security_routes.py`): provider auto-assign
   (`POST /settings/providers/{id}/auto-assign`) was admin-lite
   — it fetches with the stored provider key (the
   models/refresh GET is session-only for exactly that) and
   writes the default language model, so a leaked token could
   probe the key and repoint default spend. Session-only now;
   role-default reads unchanged. Separately, a PAT creating a
   security run could set `browser_automation_approved` /
   `browser_security_approved` itself, pre-opening the owner's
   human gate for later (session-only) browser execution;
   the create handler now 403s a PAT supplying either flag,
   while a pending run with no approvals stays ordinary.
2. **Secret scrub suffixed/underscore labels**
   (`response_events.py`, `contracts.py` mirrored,
   `agent_runtime/approval.py`, `run_history.py`,
   `undo_journal.py`): versioned/digit/hash-suffixed labels
   rode through both canonical lists — `api_token_v2=`,
   `token2=`, `authToken2=`, `refresh_token_v3=`,
   `password_hash=`, `secret_digest=` (the secret word had to
   end the label) — plus underscore `security_answer=` /
   `mother_maiden_name=` (only space forms known) and a bare
   `credentials:` value. The suffix must be digits/a version/
   a hash word, so `tokenCount=`, `token_count=`,
   `secretary=`, `passwordless=` survive. The dict-key
   scrubbers learned the answer/maiden keys.
3. **Destructive bash** (`permission_policy.py`,
   `run_guardrails.py`): `dd of=/etc/passwd`,
   `truncate -s 0 /etc/passwd` and `ln -sf /dev/null
   /etc/passwd` (system/credential write with no redirect)
   and `rm -rf /etc//` / `chmod -R 777 /etc//` (repeated
   trailing slash) were allow/ask instead of block;
   `base64 -d … | sh` and `curl … | python3`/`perl` pipes
   bypassed pipe-to-shell. Ask tier gained account/firewall/
   service/kernel admin verbs in command position
   (`useradd`/`usermod`/`passwd`/`chpasswd`/`visudo` — a
   uid-0 account or reset root password — `nft flush`,
   `firewall-cmd`, `systemctl stop`, `service … stop`,
   `modprobe`/`insmod`/`rmmod`, `swapoff`), privileged or
   host-root-mounted containers (`docker run --privileged`,
   `-v /:/host`), `git branch -D`, package publish
   (npm/yarn/pnpm/twine/cargo/gem) and package remove/purge
   (apt/dpkg/dnf/yum/pacman/snap/flatpak/brew). Scoped forms
   stay allowed (`dd of=./out.img`, `ln -sf ./build/app
   ./link`, `cat /etc/passwd`, `docker run alpine …`,
   `npm install`, `systemctl status`). The classifier stays
   syntactic; code execution itself remains approval-gated
   and voice tap-only.
4. **Voice tap-only external verbs** (`voice/session.py`):
   external/MCP `impersonate_*`, `escalate_*`, `elevate_*`,
   `exfiltrate_*`, `leak_*`, `disclose_*`, `dump_*`,
   `payout_*`, `cashout_*`, `deposit_*`, `lend_*`,
   `borrow_*`, `stake_*`, `bet_*`, `gamble_*`, `redeem_*`,
   `topup_*`, `refill_*`, `remit_*`, `liquidate_*`,
   `broadcast_*`, `announce_*`, `advertise_*`, `sms_*`,
   `rollback_*`, `revert_*`, `undo_*`, `delegate_*`,
   `swap_*`, `exchange_*`, `downgrade_*`, `ship_*`,
   `launch_*`, `authenticate_*`, `mount_*`, `partition_*`,
   `demolish_*`, `nuke_*`, `provision_*`, `onboard_*`,
   `offboard_*`, `expire_*`, `reissue_*`, `bypass_*`,
   `dispatch_*`, `deliver_*`, `seize_*`, `confiscate_*`,
   `blacklist_*` were voice-approvable. Tap-only now.
   Short/common verbs (`text`/`call`/`mail`/`claim`/
   `collect`/`release`/`schedule`/`login`) were deliberately
   NOT added — as stems they would tap-only `get_context`,
   `recall_memory`, `schedule_reminder` and friends;
   `membership`/`amount`/`mistake` likewise stay approvable
   (ship/mount/stake suffix exclusions). `create_note`/
   `write_file`/`pin_note`/start/stop stay voice-approvable
   per recorded design.
5. **Agent tool list fail-open** (`agents_routes.py`): a
   non-empty stored tool list naming only unknown tools
   (renamed/removed in an upgrade, a typo'd import) fell
   back to the FULL default chat tool set — the fail-open
   twin of the corrupt-list refusal. It now refuses plainly
   until fixed in agent settings. Empty/absent stays the
   documented default (creation semantics); a list with at
   least one known tool keeps exactly the known ones.
6. **Learn progress finite position** (`learn_routes.py`):
   `position` was `ge=0` with no finite bound — `1e999`
   (inf) passed, stored as REAL infinity and rode back out
   as invalid JSON. Bounded (`le=1e12`, `allow_inf_nan=
   False`); `score` got the finite guard too. Plain 422.

## Verification

- `tests/test_fix32_backend.py`: 9 passed.
- Related: fix32 + fix31 + fix30 backend, fix28/fix29
  security, p3-3 run guardrails, learn — 154 passed.
- Related: p7-2 account security, p47 voice, agents,
  batch10 agent/skills, p3-14 security-review PoC — 101
  passed, 1 failed: the TOTP replay test accepted a code at
  login (200 vs expected 401). That test is window-boundary
  sensitive (if the 30 s TOTP window rolls between enrol
  verify and login, the recomputed code is a fresh counter,
  not a replay); it passes alone on rerun (1 passed) and
  this branch touches no auth/TOTP code, so it is recorded
  as a flake, not a defect fixed or introduced here. Seam
  may want the test pinned to a fixed clock.
- Full suite / smoke are the seam's job, not run here.

## Honest remainders

- Voice short verbs (`text_someone`, `call_someone`,
  `claim_reward`, `collect_payment`, `schedule_payment`,
  `release_funds`, `login_as`) remain voice-approvable by
  the deliberate false-positive call in group 4; a
  compound-aware gate would be needed to catch them without
  tap-onlying ordinary reads.
- Council/debate/research/media/eval runs, knowledge
  ingest-url/extract and artifact import-external (public
  SSRF-guarded fetch, no `allow_local`) remain PAT-allowed:
  spend/public-fetch only, same distinction as prior rounds.
- Owner-scope/IDOR, approval exactly-once stores, telling
  and undo paths were swept again; no new defect claimed
  there beyond groups 1 and 5.
- Nothing here is claimed fixed for Abhishek or zero-defect;
  his laptop/phone retest is the real proof.
