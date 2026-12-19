# FIX41-C — backend/security/speed (worker C)

Base `854d5ff4` (round 40), branch `fix41-c-backend`, worktree
`~/workspace/sangam-fix41-c`. Phases stopped, no new features,
no push/ZIP, not merged. Backend-only round: no frontend files
touched, first-load unchanged. 6 defect groups, regression
tests in `tests/test_fix41_backend.py` (4 tests). Bench:
`/dev/shm/s41c/bench.py`, same seeded shapes before/after,
calling the real list/feed functions.

## Groups

1. **PAT spend/fetch doors** (`account_security.py`): an
   admin-lite PAT could A/B-evaluate an eval proposal
   (`POST /eval-suites/{id}/proposals/{id}/evaluate` —
   baseline + candidate runs, cases x model, optional judge;
   running the suite was session-only, evaluating its
   proposal was not) and render a whole podcast episode
   (`POST /podcasts/{id}/render` — TTS per script line, no
   line cap; the media-graph engine-spend precedent). A
   read PAT could also trigger two fetching GETs:
   `GET /gateway/status` (probes the configured gateway
   with the stored gateway key — the models/refresh
   precedent) and `GET /workflows/external/status` (probes
   the owner's configured graph server, often LAN). Now
   session-only. Proposal/podcast reads, script generation
   (single call), gateway aliases read and ordinary
   admin-lite writes unchanged.
2. **Secret-scrub gaps** (`response_events.py`,
   `contracts.py` mirrored exactly,
   `agent_runtime/approval.py`, `workflows.py`; undo
   journal shares the tray key check): session/hash/
   fingerprint/device/vehicle labels rode through —
   `user_session=`/`auth_session=`/`login_session=`
   (bare `session=` was known), `api_hash=`/`session_hash=`/
   `face_hash=`/`voice_hash=` (`password_hash`/
   `fingerprint_hash` were known), `device_fingerprint=`/
   `browser_fingerprint=`/`canvas_fingerprint=`, bare
   `puk=`/`imei=`/`imsi=` (their `_number`/`_code`
   compounds were known), `mac_address=`/`device_serial=`,
   `vin_number=`/`chassis_number=`/`engine_number=`/
   `vehicle_number=`/`license_plate=`. Ordinary
   `order_id`/`customer_id`/`account_id`/`sort_key`/
   `cache_key`/`order_number`/`tracking_number` survive.
3. **Media export read-before-cap** (`media_routes.py`):
   export read the whole stored file into RAM and only
   then applied the 8 MiB JSON-bundle cap — a multi-GB
   video beside its stored copy. Refused by `stat` size
   first, same plain 422; post-read check kept for the
   stat/read race. Test: sparse 64 MiB file, peak < 2 MB.
4. **Prompt-ide dataset annotation haul**
   (`prompt_ide_routes.py`): the rated-trace dataset
   loaded EVERY workbench annotation the account ever
   made (note up to 2,000 chars) though only the 200
   listed runs can join. Annotations scoped to listed
   run ids, light columns for runs and annotations.
   Bench 20 runs + 20,000 stale annotations: peak
   **78,704,163 -> 38,700 B**, entries identical.
5. **Group-chat light list** (`polish_routes.py`): the
   picker reads id/title and loads the chosen group whole
   from detail, but every row hauled/parsed/shipped
   `participants_json` (6 personas x 2,000 chars).
   Participants omitted from the list; detail whole.
   Bench 50 groups: **623,547 -> 7,347 B**.
6. **Benchmark light list** (`fit_routes.py`): no screen
   reads the prompt from the list (model/timing only),
   but every row hauled/shipped it whole (8,000 chars).
   Omitted, not emptied. Bench 50 rows:
   **409,506 -> 8,806 B**.

## Tests

- `tests/test_fix41_backend.py`: **4 passed** isolated
  (`run_isolated_tests.py --cached-embeddings --scratch-dir
  /dev/shm/s41c`), exit 0.
- Adjacent isolated: fix40 speed+backend, security
  redaction, account security, permission matrix,
  prompt-ide annotations: **56 passed**, exit 0.
- Adjacent isolated: polish cluster, batch7 fit, polish
  round: **58 passed, 1 failed** —
  `test_p7_17_polish_cluster.py::test_pure_helpers` expects
  a notify-only PAT to GET /notify, but FIX25-SEC removed
  notify read access (read is a grant, not a default);
  stale expectation predating this round, not touched.

## Honest remaining

- Composer still two-row, cold local first reply unchanged;
  owner laptop/phone retest is the real proof, not claimed
  perfect. No zero-defect claim. Length-limit/transparency
  defects from his round-40 retest are other batches' scope,
  not touched here.
