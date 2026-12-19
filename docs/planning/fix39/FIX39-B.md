# FIX39-B — backend/Jarvis/security (worker B)

Base `d07d94d6`, branch `fix39-b`, worktree
`~/workspace/sangam-fix39-b`. Phases stopped, no new features,
no push/ZIP. Backend-only round: no frontend files touched
(the instant shapes fixed are already sent by the frontend
candidate check: `remind me …` and the word-number timer
forms), first-load unchanged. 6 defect groups, regression
tests in `tests/test_fix39_backend.py` (6 tests).

## Groups

1. **Secret-scrub parity** (`response_events.py`,
   `contracts.py` mirrored exactly, `agent_runtime/approval.py`,
   `workflows.py`, `undo_journal.py`): the `*_no` spelling of
   identity/financial numbers (`aadhaar_no`, `pan_no`, `ssn_no`,
   `social_security_no`, `bank_account_no`, `account_no`,
   `routing_no`, `iban_no`, `ration_card_no`,
   `driving_licence_no`; `passport_no`/`credit_card_no` were
   known), `cvv_code`/`cvc_code`, `secret_question_answer`,
   `session_id_value`/`cookie_id`, biometric identifiers
   (`fingerprint_id`, `face_id_data`, `iris_scan`, `palm_print`,
   `biometric_data`), `medical_record_no`, `insurance_no`,
   `policy_no`, `imei_no`, `sim_no`, `health_id`,
   `seed_phrase_value`, `license_key_code`, `subscription_key`,
   `password_hash_value`, a bare `passport` label and `psk`
   rode through one or more scrubbers. Ordinary bookkeeping
   (`sort_key`/`cache_key`/`status_code`/`account_id`/
   `public_key`/`token_count`/`promo_code`/`policy_id`/
   `insurance_type`/`passport_type`) survives;
   `after_fingerprint` stays readable for undo conflict checks.
2. **Voice tap-only + spoken decisions** (`voice/session.py`):
   `set_public`, `update_software`, `apply_loan`,
   `open_bank_account`, `handover_account`, `tip_driver`,
   `offer_job`, `accept_job`, `prescribe_medicine` were
   voice-approvable (make-public/install/pay/hire twins);
   schedule/rate stay voice-approvable. Clear spoken forms
   decided nothing: "do that please", "go for it please",
   "approved please", "i approve it", "yes confirm",
   "confirmed go ahead", "bilkul karo", "haan bilkul",
   "ji karo", "chalo karo", "manzoor hai" (approve) and
   "dont do that", "cancel/reject/deny please now", "i reject",
   "i deny", "not approved", "band karo abhi", "reject kar do",
   "nahi manzoor", "permission nahi", "no permission" (deny).
   Hedged forms still decide nothing.
3. **Instant no-model commands** (`instant_commands.py`):
   "remind me at five o'clock pm to call" (and the trailing /
   digit / tomorrow forms) saved due-less titled with the
   clock; "at five thirty in the evening" (word/digit,
   morning/afternoon/evening, tomorrow) refused whole;
   "in three quarters of an hour" / "in three quarter hour" /
   "in 3/4 hour" / "in 1/2 hour" saved due-less titled with
   the span; "timer for three quarters of an hour" and
   "timer for one and a half hours" fell through to the model.
   O'clock without am/pm stays ambiguous and refuses whole;
   plain titles ("call five thirty friends") stay titles.
4. **SSE framing** (`providers/base.py`): a terminal event
   with no data line (`event: done` then blank) did not end
   the stream and later frames entered the reply;
   `event: message_stop`/`stream_end`/`close` empty frames
   yielded `{}` and let later frames in; a
   `{"type": "ping", "ts": …}` / heartbeat-with-timestamp
   frame yielded as a reply frame; a keepalive `{ }` yielded
   `{}`; a terminal empty frame at EOF yielded `{}`; a bare
   `DONE.` / `[DONE].` terminator raised malformed-JSON and
   killed a good reply. A real payload on a terminal event
   still yields; a genuinely malformed frame still raises.
5. **Destructive-bash tiers** (`permission_policy.py`,
   `run_guardrails.py`): reading `~/.aws/credentials`,
   `~/.netrc`, `~/.kube/config`, `~/.docker/config.json`,
   `~/.config/gh/hosts.yml` or `/etc/gshadow` (the id_rsa
   twin), deleting the remote default branch
   (`git push origin --delete main` / `:main`),
   `kubectl delete all`/`pv`, `pulumi destroy` and
   `cryptsetup luksErase` were allow-tier — now block-tier.
   Whole-tree `git checkout -- .` / `git restore .`,
   `git stash clear`/`drop`, deleting a remote feature branch
   and `git push --mirror` were allow-tier — now ask-tier.
   Scoped checkout/restore, `cat ~/.ssh/id_rsa.pub` and a
   plain feature push stay allowed.
6. **Telling/night quiet-time spellings** (`telling.py`, one
   parser for validate/quiet-window/night): "10 p.m." /
   "7 a.m." (dotted meridiem), "22h30" / "22h" (h clock),
   "730am" / "0700am" / "1230pm" (compact meridiem) and
   "22 : 00" (spaced colon) were refused by validate_prefs
   and read as corrupt (no quiet hours, tellings at night)
   while "10pm"/"22:30"/"22:00" worked. Stored zero-padded
   `HH:MM` as before; "22:00:00"/"24:00"/"13pm"/"25h"/
   "22h60" stay corrupt.

## Tests

- `tests/test_fix39_backend.py`: **6 passed** isolated
  (`run_isolated_tests.py --cached-embeddings --scratch-dir
  /dev/shm/fix39b`), exit 0.
- Adjacent isolated: fix38+fix37 backend, security redaction,
  run guardrails, permission matrix: **131 passed, 1 failed**
  — `test_p3_3_run_guardrails.py::
  test_run_agent_blocks_destructive_under_automatic` expects
  the old "Blocked by shell guard" wording for `shutdown`,
  but the policy table has carried `destructive-bash/power-off`
  since before this round (present at base `d07d94d6`), so the
  step now reads "Denied by policy (destructive-bash/
  power-off)"; the command is still blocked and the executor
  never invoked. Pre-existing stale wording, not touched here.
- Adjacent isolated: p47 voice + p47 telling: **42 passed**,
  exit 0.

## Honest remaining

- Composer still two-row, cold local first reply unchanged;
  owner laptop/phone retest is the real proof, not claimed
  perfect. No zero-defect claim.
