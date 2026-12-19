# FIX27-D — fix-and-perfect round 27, worker D (security / Jarvis)

Base `e18e511b`, branch `fix27-d`, worktree
`~/workspace/sangam-fix27-d`. Phases stopped, no new features, no
push/ZIP, flagged decisions untouched, language held. Synthetic
secrets only.

## Method

- PAT door audit: eager registration, OpenAPI route table walked
  (606 admin-lite-allowed mutations after /api vs /api/v1 dedupe),
  allowed mutations traced for execution/send/publish/credential/
  confirm/undo/activate shapes, including indirect doors
  (instant commands, settings-blob internal keys).
- Read-through: code-agent approval gate vs chat tray (FIX26),
  destructive-bash blacklist spellings, both secret-scrub lists,
  approval-preview key list, voice-sensitive tool list.

## Defect groups fixed (7)

1. **PAT settings-blob internal keys.** `PUT /user/settings`
   carried the backend-owned `telling` / `night` /
   `inletFilters` / `messageActions` keys verbatim
   (`migrate_settings` internal-key carry), so an admin-lite PAT
   could silence Jarvis (FIX26 made the telling route
   session-only), raise its own night caps, and rewrite the
   declarative filters `/ext` is session-only for — plus
   `userWordlist` / `teaching_profile`. Model choice
   (`defaultModel` / `systemModel` / `defaultImageModel`, spend
   routing) and prompt-substituted `userVariables` /
   `folderDefaults` were the same side door. All are now
   PAT-sensitive settings (change refused, omission carries the
   stored value); the personalization route twin covers
   `variables` / `folder_defaults` / `default_image_model`.
2. **PAT doors.** Instant-command "undo" deleted/restored
   through the undo journal although `/undo` is session-only
   (guarded in the handler, where the command is known;
   ordinary instant creates/reads unchanged). A PAT could also
   park a fake approval question on the owner's run, fire due
   calendar reminders early (notification/push fan-out), and
   activate/roll back a trained model — the activate route is
   session-only now and the PATCH twin refuses
   `status="active"` / `serving_model_id` for a PAT.
3. **Code-agent approval cancel.** A cancelled run left the
   durable approval row pending in the inbox/strip/telling,
   decidable later for work nobody waited for (chat tray learned
   this in FIX26; the main tool gate and stage gate already
   closed their rows, `wait_timer` / `diary_write` / `ask_user`
   did not). `await_approval_gate` now closes the row as
   cancelled, shielded and bounded, before propagating; the
   exactly-once transition keeps a landed decision standing.
4. **Destructive-bash blacklist.** `rm -rf /..`, `rm -rf ///etc`,
   dotfile globs (`.[!.]*`, `.[^.]*`,
   `.??*`, `..?*`), `find . -delete` / `find .. -delete`, and
   `git push --force origin HEAD:refs/heads/main` were only
   ask-tier, so the automatic policy allowed them. Scoped work
   (`rm -rf ./build`, `find ./build -delete`, force-push to a
   feature branch incl. `refs/heads/main-feature`,
   `--force-with-lease`) stays allowed. The config-protection
   hook also missed case variants (`.ESLintrc`) its policy twin
   already knew — the chat executor path runs only the hook.
5. **Secret scrub.** Sign-in/signin/entry/ATM codes, UPI pin,
   `seed_words` / mnemonic-words phrases, invite/share link
   path tokens, and consumer/app/client/server/service/account
   key labels rode through both scrub lists. Numeric-code
   values only, so "sign-in code is required" survives.
6. **Approval-preview secret keys.** `passcode`, `mpin`,
   `login_code`, `confirmation_code`, `pairing_code`,
   `access_code`, `entry_code`, `invite_link`, `share_link`,
   `seed_words`, `recovery_words`, `wallet_seed`,
   `credit_card`, `debit_card`, `bank_account`,
   `passport_number`, `aadhaar_number`, `pan_number`, `gstin`,
   `social_security`, `security_answer` rode through the tray
   preview / hook redactor / undo journal scrubber (one shared
   list). Ordinary names (`author`, `monkey`, `client_id`)
   stay readable.
7. **Voice approval.** Credential/authority tools were
   voice-approvable: `create_api_key`, `generate_token`,
   `rotate_secret`, `change_password`, `set_permissions`,
   `assign_role`, `make_admin`, `register_webhook`,
   `link_bank_account`, `pair_device`, `reveal_password`, ….
   A misheard yes must not mint a credential or grant
   authority. Ordinary creates/reads and stop-work tools stay
   voice-approvable.

## Verified clean (no change)

- Run triggers: PAT draft guard (enabled/webhook refused,
  retargeting an enabled trigger disables it).
- Tool-call retry: read-only + enabled gate only.
- Proposal apply: approved-status + gate required; artifact
  changes/apply is draft-only, saves nothing.
- Voice ask: read-only allowlist; voice approval decision
  already PAT-blocked and owner-scoped.
- Telling collect/digest: collect queues tellings, digest
  shown-marking only; ack/spoken/settings already session-only.

## Tests

- New `tests/test_fix27_security.py`: 6 tests.
- Isolated (scratch `/dev/shm/sangam-fix27d`, main
  `.venv-linux`): new suite 6 passed; neighbours (fix26/25/24/
  23/22 security, p47 voice, security redaction) 78 passed;
  permission matrix + p47 telling + fix10/11/13 chat 47 passed,
  2 failed — both pre-existing at base `e18e511b` and verified
  failing on the clean main worktree, untouched by this round:
  `test_telling_ack_all_never_acks_unseen` (FIX26 ack-all
  importance guard vs the test's fake-db namespace) and
  `test_instant_reminder_stated_times_never_buried_or_dropped`
  (weekday reminder now honoured, test still expects refusal).
- No frontend change, so first-load is unchanged.

## Honest remaining

- A PAT with chat/admin-lite scope can still use tools inside a
  foreground chat turn (approval-gated for sensitive tools) and
  run ordinary model-spend surfaces within budget caps — the
  scope's documented shape, unchanged.
- Owner laptop/phone retest pending a push he instructs;
  rounds 9+ local only. No zero-defect claim.
