# FIX40-D — speed/performance/memory/security (worker D)

Base `cae11b98`, branch `fix40-d`, worktree `sangam-fix40-d`.
Phases stopped, no new features, no push/ZIP, not merged.
Backend-only round: no frontend files touched, first-load
unchanged at **450,362/455,000 B gz** (budget unchanged).
6 defect groups, regression tests in `tests/test_fix40_speed.py`
(4 tests). Bench: `/dev/shm/s40d/bench.py`, same seeded shapes
before/after, calling the real list/feed functions.

## Groups

1. **PAT multi-model/engine spend doors**
   (`account_security.py`): an admin-lite PAT could ask 2–4
   models in parallel (`POST /chats/{id}/multi-ask` — the
   compare precedent under another name), run the prompt
   workbench through the same compare seam at up to 128k
   output tokens a leg (`POST /prompt-ide/runs`), run the
   two-axis code review (two parallel model passes,
   `POST /agents/code-review/two-axis`), and execute a media
   node graph with no node cap (`POST /media/graph/run` —
   every image_generate/tts node spends its engine). Now
   session-only. Side-ask (single), append-exchange,
   prompt-ide annotations/versions, graph validate, reads
   and ordinary admin-lite writes unchanged.
2. **Eval-task light list** (`eval_routes.py`): the screen
   shows name/approved/run count and never the prompt, but
   every row hauled and shipped prompt (8,000 chars) +
   expected text whole. Omitted, not emptied; create/approve
   responses whole. Bench 200 tasks:
   **1,730,391 -> 22,591 B**.
3. **Quality-measurement light list**
   (`quality_loop_routes.py`): the Quality panel reads
   label/dataset/before.mean_score/after.mean_score/delta,
   but every row hauled, parsed and shipped both score blobs
   whole including `per_entry`. Aggregates
   (scored/mean_score/passed/pass_rate) extracted in SQL
   (`json_valid` guards a corrupt blob to zeros, the old
   `loads_or {}` answer); `per_entry` omitted, not emptied;
   the record response returns both blobs whole. Bench
   50 measurements × 200 entries:
   **23,795,998 -> 14,498 B**.
4. **Secret-scrub gaps** (`response_events.py`,
   `contracts.py`, mirrored exactly): dev/platform `*_key`
   prefixes the lists did not name (`clerk_key=`,
   `discord_key=`, `telegram_key=`, `slack_key=`,
   `github_key=`, `gitlab_key=`, `docker_key=`, `npm_key=`,
   `pypi_key=`, `vercel_key=`, `netlify_key=`,
   `sentry_key=`, `datadog_key=`, `mongodb_key=`,
   `redis_key=`, `csrf_key=`, `otp_key=`, `totp_key=`,
   `wallet_key=`, `hf_key=`, `ollama_key=`,
   `lmstudio_key=`, `sagemaker_key=`, `ec2_key=`,
   `rds_key=`, `dynamo_key=`, `snowflake_key=`,
   `databricks_key=`, `kafka_key=`, `rabbitmq_key=`,
   `elastic_key=`, `solr_key=`, `algolia_key=`,
   `typesense_key=`, `meilisearch_key=`, `chroma_key=`,
   `faiss_key=`, `milvus_key=`, `lancedb_key=`,
   `turso_key=`, `planetscale_key=`, `neon_key=`,
   `railway_key=`, `fly_key=`, `deno_key=`, `bun_key=`).
   Ordinary bookkeeping (`sort_key`/`cache_key`/
   `primary_key`/`public_key`/`monkey`/`hockey`) survives.
5. **Media-job persist streamed copy**
   (`media_jobs_routes.py`, `media_routes.py` re-export):
   local-edit, fetch-url, storyboard and video-frame
   inventory runners each read
   the whole rendered/downloaded video into RAM beside the
   stored copy (the FIX39-D motion precedent). Now the
   streamed `save_media_file_from_path` 64 KB copy — same
   attachment/empty-refusal answers. Test: 8 MB storyboard
   persist peak < 2 MB traced, size/kind exact.
6. **Activity-feed light columns** (`quick_notes.py`): the
   feed shows title/time only, but note/chat/calendar/egress
   rows hauled whole bodies/descriptions/details. Light
   columns for all four sources. Bench 100 notes × 20 KB:
   peak **6,195,986 -> 467,136 B** traced.

## Tests

- `tests/test_fix40_speed.py`: **4 passed** isolated
  (`run_isolated_tests.py --cached-embeddings --scratch-dir
  /dev/shm/s40d`).
- Adjacent isolated: fix40 + fix39/fix38 perf + security
  redaction parity: **61 passed**.
- Adjacent isolated: quality loop, account security, media
  jobs, prompt-ide annotations, eval routing: **76 passed**.
- Final tree re-verified: fix40 **4 passed** isolated.
