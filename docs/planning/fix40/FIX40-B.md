# FIX40-B — backend/Jarvis/security (worker B)

Base `cae11b98`, branch `fix40-b`, worktree
`~/workspace/sangam-fix40-b`. Phases stopped, no new features,
no push/ZIP. Backend-only round: no frontend files touched
(the instant shapes fixed are already sent by the frontend
candidate check: `remind me …`), first-load unchanged.
6 defect groups, regression tests in
`tests/test_fix40_backend.py` (6 tests).

## Groups

1. **Secret-scrub parity** (`response_events.py`,
   `contracts.py` mirrored exactly, `agent_runtime/approval.py`,
   `workflows.py`, `undo_journal.py`): the `*_number` spelling
   of the FIX39 `*_no` identity/financial numbers
   (`ration_card_number`, `driving_licence_number`,
   `medical_record_number`, `insurance_number`,
   `policy_number`, `imei_number`, `sim_number`,
   `credit_card_number`, `debit_card_number`,
   `voter_number`/`voter_id_number`; `account_number`/
   `card_number` were known), `epf/uan/pf/esi/tan/cin/din/
   transit/aba/cheque/check/loan/mortgage/pension/atm/pin/
   otp/mpin/cvc/gstin/totp_number`,
   `beneficiary/sender/receiver_account`,
   `wallet/bitcoin/ethereum_address`,
   `gift/redeem/redemption_code`, `backup/challenge_answer`,
   biometric `fingerprint_hash`, `face/voice_embedding`,
   `iris/palm/gait/dna/genome_data`, `health/insurance_card`,
   `workspace/project/organization/team/user/customer/
   seller/buyer/admin/tenant_key`,
   `bitcoin/ethereum/solana_seed` and `psk_value` rode
   through one or more scrubbers. Ordinary bookkeeping
   (`order/invoice/ticket/room/page/version/model_number`,
   `sort_key`/`cache_key`/`status_code`/`account_id`/
   `policy_id`/`customer_id`/`public_key`/`promo_code`/
   `product_code`/`referral_code`/`insurance_type`/
   `passport_type`) survives; `after_fingerprint` stays
   readable for undo conflict checks.
2. **Voice tap-only + spoken decisions** (`voice/session.py`):
   `disburse_loan`, `credit_account`, `accept_contract`,
   `update_card`, `take_down`, `flag_content`,
   `allow_access`, `change_username`, `call/dial_emergency`,
   `hire_driver`, `increase/decrease_salary`,
   `file_tax_return`, `claim_insurance`, `settle_claim`,
   `admit/discharge_patient`, `vote_election`, `cast_vote`,
   `plead_guilty`, `consent/refuse_treatment`,
   `living_will`, `power_of_attorney`, `mortgage_property`,
   `foreclose_property`, `evict_tenant`, `recall_product`,
   `alter_table` were voice-approvable (pay/accept/report/
   grant/hire/file/medical/legal twins); schedule/rate stay
   voice-approvable. Clear spoken forms decided nothing:
   "yes do it please", "do it now please", "i confirm it",
   "confirm it please", "ok do it", "haan karo",
   "theek hai karo", "accha/achha karo", "please karo",
   "zaroor/pakka/sahi hai karo", "permission hai",
   "meri permission hai", "ijazat hai", "haan ijazat hai",
   "manzoori hai", "haan manzoor hai", "thik hai", "pakka"
   (approve) and "no reject", "dont do it", "no proceed",
   "roko", "nahi manzoori", "ijazat nahi",
   "permission nahi hai", "manzoor nahi hai",
   "cancel/reject kar do please" (deny). Hedged/deferral
   forms ("accha" alone, "not now", "wait please") still
   decide nothing.
3. **Instant no-model commands** (`instant_commands.py`):
   "remind me at 5 o clock pm to call" / "at five oclock pm"
   (apostrophe-less spellings STT produces, both positions
   and tomorrow) saved due-less titled with the clock;
   "at 1730" / "at 0930" / "at 730" / "at 1230" (compact/
   military clock) and "at 17h30" / "at 5h30pm" (h clock)
   did the same. An o-clock with no am/pm stays ambiguous
   and now refuses whole like the apostrophe form; an
   invalid compact clock ("at 2460") refuses whole; a plain
   title ("call 1730 friends") stays a title.
4. **SSE framing** (`providers/base.py`): a terminal event
   carrying a real payload (`event: done` + usage) yielded
   it and then let later frames into the reply; a
   `{"type": "message_stop"/"done"}` frame and an error
   frame (event or type form) did the same; an
   `event: heartbeat`/`ping` frame carrying only a
   timestamp/sequence yielded `{"ts": …}` as a reply frame
   (the `{"type": "ping", "ts": …}` form was plumbing).
   The terminal/error payload still yields (usage and
   message_stop consumers need it) — the stream ends after
   it. Ordinary frames still flow; a genuinely malformed
   frame still raises.
5. **Destructive-bash tiers** (`permission_policy.py`,
   `run_guardrails.py`): reading Azure/gcloud/Terraform
   token files, `~/.vault-token`, GPG private keys, an SSH
   `.pem`, the NSS key DB, the macOS keychain or the
   password store (the id_rsa/.aws twins), fetching secrets
   through `gpg --export-secret-keys`, `pass show`,
   `op item get`, `vault kv get`, cloud secret managers,
   `kubectl get secret -o yaml`,
   `security find-generic-password`, `printenv` of a
   secret-named variable, or curl-uploading a credential
   file were allow-tier — now block-tier, as are
   `terraform apply -destroy`, `podman prune --volumes`
   and `kubectl delete secrets --all`. Scoped `podman
   prune`/`rm`, `setenforce 0`, `chmod 777 ~/.ssh/id_rsa`
   and a plain-http pip index were allow-tier — now
   ask-tier. Listing secret names (`kubectl get secrets`),
   `printenv PATH`, `gpg --list-keys`, `cat ~/.ssh/id_rsa.pub`,
   an https pip index and `chmod 600` on a key stay allowed.
6. **Telling/night quiet-time spellings** (`telling.py`, one
   parser for validate/quiet-window/night): "07:30am"
   (zero-padded meridiem hour), "730"/"700" (bare
   three-digit clock), "22h30m" / "10h30pm" / "10h pm"
   (h clock with minute unit/meridiem) and "22-00" /
   "10-30pm" (dash clock) were refused by validate_prefs
   and read as corrupt (no quiet hours, tellings at night)
   while "7:30am"/"0730"/"22h30"/"22:00" worked. Stored
   zero-padded `HH:MM` as before; "22:00:00"/"24:00"/
   "13pm"/"00:30am"/"25-00"/"10-60pm"/"22_00" stay corrupt.

## Tests

- `tests/test_fix40_backend.py`: **6 passed** isolated
  (`run_isolated_tests.py --cached-embeddings --scratch-dir
  /dev/shm/s40b`), exit 0.
- Adjacent isolated: fix39+fix38+fix37 backend, run
  guardrails, p47 voice + p47 telling: **161 passed,
  1 failed** — `test_p3_3_run_guardrails.py::
  test_run_agent_blocks_destructive_under_automatic`
  expects the old "Blocked by shell guard" wording for
  `shutdown`, but the policy table has carried
  `destructive-bash/power-off` since before FIX39 (present
  at base `d07d94d6`, recorded in FIX39-B), so the step
  reads "Denied by policy (destructive-bash/power-off)";
  the command is still blocked and the executor never
  invoked. Pre-existing stale wording, not touched here.
- Adjacent isolated: security redaction + permission
  matrix: **18 passed**, exit 0. Streaming: **1 passed**,
  exit 0.

## Honest remaining

- Composer still two-row, cold local first reply unchanged;
  owner laptop/phone retest is the real proof, not claimed
  perfect. No zero-defect claim.
