# FIX38-D — speed/performance/memory/security (worker D)

Base `5ea7ef65`, branch `fix38-d`, worktree `sangam-fix38-d`.
Phases stopped, no new features, no push/ZIP, not merged.
Backend-only round: no frontend files touched, first-load
unchanged at **449,751/455,000 B gz** (budget unchanged).
6 defect groups, regression tests in `tests/test_fix38_perf.py`
(40 tests). Bench: `/dev/shm/fix38d/bench.py`, same shapes
before/after (payloads exact).

## Groups

1. **PAT spend/compute doors** (`account_security.py`): an
   admin-lite PAT could run an approved eval suite / task /
   dataset (`POST /eval-suites/{id}/run`, `/evals/tasks/{id}/run`,
   `/distribution/eval-loop/datasets/{id}/run` — cases x models
   spend; approval itself is session-only, re-running the
   approved thing was not, the debate precedent), benchmark a
   model or batch-infer up to 50 prompts with `allow_remote=true`
   self-supplied past the local-only gate
   (`POST /models/benchmark`, `/models/batch-inference`), and
   start/rerun a data-analysis run with `confirmed=true`
   self-supplied past the large-dataset gate
   (`POST /data-analysis/runs`, `.../rerun`). Now session-only.
   Creating suites/tasks/datasets, reads and ordinary admin-lite
   writes unchanged.
2. **Engineering pipeline light list + write caps**
   (`engineering_routes.py`): the screen shows title/goal/stage
   and `artifact[:1000]` per stage, but the list shipped every
   goal plus every stage artifact whole with no row limit, and
   goal/artifact were unbounded on write. Goal substr-capped at
   the new 10,000 write cap, artifact substr 1001 in SQL,
   artifact capped 100,000 on write; detail whole. Bench 100
   pipelines x 8 stages x 20 KB: **16,129,800 -> 930,600 B**.
3. **Briefing deliveries light list** (`automations_routes.py`):
   the screen shows `content[:200]` and links the chat, but
   every row shipped the whole digest and the ownership check
   hauled the full automation entity. substr 201 in SQL (the
   ellipsis decision stays exact), light id check; the full
   briefing lives in its chat. Bench 50 x 20 KB:
   **1,006,505 -> 16,555 B**.
4. **Workflow file_write streamed dedupe** (`workflows.py`):
   the dedupe compare `read_bytes()` held a second whole copy
   of the existing file beside the new content. Streamed in
   64 KB chunks; same dedupe/rewrite answer (empty, same-size
   different-bytes covered). Bench 32 MB file: peak
   **32.0 MB -> 0.14 MB**.
5. **Improvement-proposal light list + write bounds**
   (`ledger_routes.py`): no screen lists proposals, but every
   row hauled, parsed and shipped `eval_cases` whole, and
   `eval_cases` was unbounded in count and size on write.
   Omitted, not emptied, with `eval_case_count` from SQL
   (corrupt/non-array degrades to 0 as before); change/
   eval_result stay, create/mine/approve/apply whole;
   eval_cases capped 200 entries / 100,000 chars. Bench 100
   proposals: **5,386,505 -> 27,305 B**.
6. **Secret-scrub gaps** (`response_events.py`, `contracts.py`,
   mirrored exactly): AI/media provider `*_key` prefixes the
   lists did not name (`nvidia_key=`, `bedrock_key=`,
   `vertex_key=`, `together_key=`, `fireworks_key=`,
   `cerebras_key=`, `fal_key=`, `runway_key=`,
   `assemblyai_key=`, `deepgram_key=` and kin), network-auth
   keys (`radius_key=`, `kerberos_key=`, `ldap_key=`,
   `oauth_key=`, `ipsec_key=`), `totp_uri=`/`otpauth_url=`
   (the URI carries the TOTP secret), multi-segment seed
   labels (`metamask_seed_phrase=`, `wallet_seed_phrase=`,
   `crypto_seed=`, `bip39_mnemonic=`, `seed_words=`),
   `rabbitmq_url=`/`connection_str=`, `card_cvc=`/
   `gift_card_pin=`, and text-suffixed `*_key` compounds
   (`license_key_text=`). Ordinary bookkeeping (`sort_key`/
   `cache_key`/`primary_key`/`public_key`/`status_code`/
   `token_count`/`promo_code`) survives.

## Tests

- `tests/test_fix38_perf.py`: **40 passed** isolated
  (`run_isolated_tests.py --cached-embeddings --scratch-dir
  /dev/shm/fix38d`).
- Adjacent isolated: fix38 + fix37/fix36/fix35 perf, security
  redaction, account security, ledgers, programmable
  automations, phase3 workflows, data analysis:
  **208 passed** total including the 40 above, isolated,
  exit 0.
