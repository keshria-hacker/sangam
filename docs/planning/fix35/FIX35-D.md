# FIX35-D — speed/performance/memory/security (worker D)

Base `8c328da2`, branch `fix35-d`, worktree `sangam-fix35-d`.
Phases stopped, no new features, no push/ZIP, not merged.
Backend-only round: no frontend files touched, first-load
unchanged at **446,535/455,000 B gz** (budget unchanged).
6 defect groups, regression tests in `tests/test_fix35_perf.py`
(40 tests). Bench: `/dev/shm/fix35d/bench.py`, same shapes
before/after on the throttled VM under parallel round-35
workers (times contended; payloads/peaks exact).

## Groups

1. **PAT fetch/bulk doors** (`account_security.py`,
   `media_jobs_routes.py`): an admin-lite PAT could refresh
   provider quota with the stored provider key
   (`POST /routing/quota/refresh` — the models/refresh
   precedent), make Sangam fetch an arbitrary sitemap/
   Common-Crawl seed (`POST /knowledge/seed` — the ingest-url
   precedent), bulk-prune decayed memories with no confirm
   (`POST /memory/consolidate` — the memory forget/ops
   precedent), and bulk re-chunk/re-embed every owned file,
   clearing stale chunks (`POST /knowledge/reindex`). Now
   session-only. Shape-guarded: retrying a `fetch_url` media
   job re-ran the downloader subprocess with the stored URL —
   the FIX33-D create guard did not cover the retry twin;
   other media kinds and session retries unchanged. Reads and
   ordinary admin-lite writes unchanged.
2. **Workflow light list** (`workflows_routes.py`): the list
   shipped and parsed every workflow's full definition for a
   screen showing name/trigger (canvas loads the chosen
   workflow whole from detail). `definition` omitted, not
   emptied; detail unchanged. Bench 100 workflows:
   **1,100,295 -> 17,295 B**.
3. **Automation light list** (`automations_routes.py`): the
   list hauled, parsed and shipped full `config` +
   `check_state` (task text, check headers, history) for a
   check-kind badge and an 80-char excerpt; edit/toggle load
   detail. Only the shown slices ride the list, extracted in
   SQL, corrupt JSON degrading as before. Bench 100
   automations: **1,585,097 -> 34,397 B**.
4. **Workspace pack cap + off-loop** (`research/pack.py`,
   `memory_research_routes.py`): only 200k chars per file are
   ever included, but the whole file was read, decoded and
   defense-scanned first, synchronously on the event loop.
   Capped read (enough bytes for the included chars), scan of
   the included text plus a boundary lookahead so a secret
   straddling the cut still blocks the file, and the route
   runs the pack in a thread. Bench 32 MB file: peak
   **67.3 -> 2.0 MB**, ~15.1 s -> ~0.6 s (contended), same
   included content. A secret wholly past the truncation
   point no longer blocks the file (it was never included).
5. **Streamed file hashing** (`legacy_adoption.py`,
   `legacy_inventory.py`, `legacy_quarantine.py`,
   `skills/verify.py`): `read_bytes()` held whole files (a
   database copy, a bundled skill asset) in memory to hash
   them. Streamed in chunks; digests identical. Bench 32 MB:
   peak **33.6 -> 0.3 MB**.
6. **Secret-scrub gaps** (`response_events.py`,
   `contracts.py`, mirrored exactly): `2fa_code=`,
   `unlock_pattern=`, vendor/host `*_key` prefixes the lists
   did not name (`openai_key=`, `anthropic_key=`,
   `mailgun_key=`, `fcm_server_key=`, `apns_key=`,
   `vapid_key=`, `host_key=`, `node_key=`, `cluster_key=`,
   `instance_key=`, `machine_key=`), `github_pat=`,
   `snmp_community=`, `kerberos_keytab=`, a vendor-prefixed
   webhook URL (`discord_webhook=`), and value-bearing
   `*_code` labels (`license_code=`, `activation_code=`,
   `product_code=`, `serial_code=`, `gift_card_code=`,
   `voucher_code=`, `coupon_code=`). Ordinary bookkeeping
   (`sort_key`/`cache_key`/`primary_key`/`public_key`/
   `status_code`/`token_count`/`promo_code`) survives.

## Tests

- `tests/test_fix35_perf.py`: **40 passed** isolated
  (`run_isolated_tests.py --cached-embeddings --scratch-dir
  /dev/shm/fix35d`).
- Adjacent: fix34/fix33 perf, fix28 backend (one stale
  list-shape assertion updated to the light-list contract),
  account security, phase3 workflows, programmable
  automations, phase4 media jobs: **180 passed** total
  including the 40 above, isolated, exit 0.
