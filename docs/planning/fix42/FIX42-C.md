# FIX42-C — backend/security/reliability (worker C)

Base `7df8c67c` (round 41), branch `fix42-c-backend`, worktree
`~/workspace/sangam-fix42-c`. Phases stopped, no new features,
no push/ZIP, not merged. Backend-only: no frontend files
touched, first-load unchanged. 6 defect groups, regression
tests in `tests/test_fix42_backend.py` (6 tests).

## Groups

1. **PAT spend/execution/credential doors**
   (`account_security.py`, `api_routes/media_jobs_routes.py`):
   chunked TTS (`POST /voice/tts/chunked` — 20,000 chars at a
   100-char floor is ~200 engine calls, the podcast-render
   twin) was admin-lite. The media-jobs shape guard knew only
   `fetch_url`, so an admin-lite PAT could also start a
   `motion` job (caller scene code in a subprocess), an
   `audiobook` job (200 chapters / 200k chars voiced span by
   span), a 50-stage engine `pipeline`, and `video`/`music`
   generation — which pairs a caller-chosen
   `provider_base_url` with the server env provider key when
   no per-job key is sent, so a leaked token could harvest
   that key at its own server. All session-only now, on
   create and on retry (stored kind/pipeline). Single-call
   kinds (tts/dub/transcribe/image/local_edit/storyboard)
   and single `/voice/tts` unchanged.
2. **Secret-scrub parity** (`response_events.py`,
   `contracts.py` mirrored exactly, `workflows.py`):
   `*_credentials` compounds (`database_credentials=`),
   credential `*_hash` (`otp_hash=`/`token_hash=`), `*_value`
   suffixes on known labels (`credentials_value=`,
   `csrf_value=`, `jwt_value=`, `session_cookie_value=`,
   `pin_code_value=`), identity compounds
   (`aadhaar_card_number=`, `pan_card_number=`,
   `voter_card_number=`, `green_card_number=`,
   `social_security_card=`, `national_insurance_number=`,
   `insurance_policy_number=`, `card_expiry_date=`,
   `bank_ifsc_code=`, `passport_expiry=` and `*_number_value`
   forms) and `cert_pem=`/`private_pem=` rode through both
   text lists while the dict scrubbers knew them;
   `cert_pem`/`private_pem` also rode through the workflows
   bundle key check. Ordinary `content_hash`/`file_hash`,
   `order_number`, `tracking_number`, `customer_id`,
   `employee_id`, `sort_key`/`cache_key` survive.
3. **Wrong-shape 500s** (`media_pipeline/audio.py`,
   `api_routes/media_pipeline_routes.py`): dub segments with
   bool/NaN/inf timings passed validation (bool rendered as
   1s; NaN/inf crashed the renderers), non-text
   `text`/`speaker` crashed `.strip()`, wrong-shape turns
   crashed `label_segments` comparing str with float, and
   audiobook chapters with non-text title/text crashed the
   plan route with a TypeError. All plain 422 diagnostics
   now, like the other bad timings; `label_segments` also
   skips wrong-shape turns defensively for pipeline callers.
4. **Voice tap-only + spoken decisions**
   (`voice/session.py`): `verify_kyc`, `clone_voice`/
   `train_voice`/`record_voice`, `generate_video`/
   `render_video` (engine spend), `update_package`,
   `fill_form`, `make_reservation`, `rent_house`,
   `notarize_document`, `file_patent`, `issue_invoice`,
   `request_money`, `set_budget`/`change_limit`/
   `raise_limit`, `update_phone`/`verify_phone`,
   `make_moderator`, `report_content`/`hide_content`,
   `sync_files`/`sync_calendar`/`import_calendar`
   tokenised to no sensitive token and were
   voice-approvable. Clear Hinglish decisions ("yes kar
   do", "haan theek hai", "allow karo", "cancel karo",
   "mat karo na", …) decided nothing. Join/leave meeting,
   read/write file, add-to-cart and mixed/hedged speech
   ("yes no", "yes wait", "haan nahi") unchanged.
5. **Telling** (`telling.py`): quiet-time "noon"/"12 noon"/
   "midnight"/"12 midnight", "10 o'clock"/"10 oclock pm",
   "22h30min", "22:00 hrs" and "7am." were refused by
   `validate_prefs` and read as corrupt (no quiet hours)
   while "12:00"/"10pm" worked; normalised now, "13
   o'clock" stays corrupt. `repeat_count` was a
   read-modify-write lost-update race between concurrent
   repeat scans; it increments atomically in SQL now (the
   escalate-claim precedent).
6. **Undo night requeue race** (`undo_journal.py`):
   cancelled→queued was read-check-write, so two concurrent
   requeues of the same item both passed, and two requeues
   of different items both passed a cap with one slot left.
   Now a conditional claim first, then the cap count; a cap
   refusal raises `UndoError` and the caller's rollback
   restores the cancelled state (pinned by test).

## Tests

- `tests/test_fix42_backend.py`: **6 passed** isolated
  (`run_isolated_tests.py --cached-embeddings --scratch-dir
  /dev/shm/s42c`), exit 0.
- Adjacent isolated: fix41+fix40 backend, security
  redaction, account security, permission matrix, batch11
  media/design, p47 voice, p47 telling, p48 undo journal:
  **109 passed, 1 failed** — p47 telling read the atomically
  incremented `repeat_count` and hit lazy IO; `tell()` now
  reloads it after flush. Rerun fix42 + p47 telling:
  **15 passed**, exit 0.

## Honest remaining

- Composer still two-row, cold local first reply unchanged;
  owner laptop/phone retest is the real proof, not claimed
  perfect. No zero-defect claim. Length-limit/transparency
  defects from his round-40/41 retests are other batches'
  scope, not touched here.
