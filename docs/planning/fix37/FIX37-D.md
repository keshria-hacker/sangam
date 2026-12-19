# FIX37-D — speed/performance/memory/security (worker D)

Base `5d25be32`, branch `fix37-d`, worktree `sangam-fix37-d`.
Phases stopped, no new features, no push/ZIP, not merged.
Backend-only round: no frontend files touched, first-load
unchanged at **448,821/455,000 B gz** (budget unchanged).
6 defect groups, regression tests in `tests/test_fix37_perf.py`
(22 tests). Bench: `/dev/shm/fix37d/bench.py`, same shapes
before/after (payloads exact).

## Groups

1. **PAT execution/attestation doors** (`account_security.py`):
   an admin-lite PAT could start a multi-persona debate
   (`POST /teams/debate/run` — personas x rounds + synthesis
   model spend with no approval gate, the `/teams/run` twin)
   and record a re-embed pass as completed
   (`POST /memory/embedding-reembed` — clears the embedding
   model-change block without re-embedding anything, an
   operator attestation). Now session-only. Debate
   estimate/stop, embedding-consistency reads and ordinary
   admin-lite writes unchanged.
2. **Prompt version light list** (`prompt_ide_routes.py`): no
   screen lists versions (the workbench only saves one), but
   every row hauled and shipped its whole body. Omitted, not
   emptied, with `size` from SQL `length()`; the single-version
   route still returns the body byte-identical. Bench 100
   versions x 100 KB: **10,015,725 -> 16,125 B**.
3. **Data-analysis run light list** (`data_analysis_routes.py`):
   no screen lists runs (the workspace polls detail), but every
   listed run hauled, parsed and shipped steps (each step's
   result) + method + full result — the same output three
   times. Steps keep only status; method/result omitted, not
   emptied; corrupt steps degrade to `{}` as before; detail
   whole. Bench 100 runs: **4,542,900 -> 27,700 B**.
4. **Security findings light list** (`security_routes.py`): the
   Security screen fetches findings for every listed run and
   shows title/severity/status/verdict, but every row shipped
   evidence + patch_diff + validation_notes whole.
   Omitted, not emptied; add/validate/report whole. Bench 100
   findings: **2,225,904 -> 20,104 B**.
5. **Notebook saved-transform light list + prompt cap**
   (`notebooks_routes.py`): the screen maps name -> id to offer
   Run and never reads the prompt from the list, but every row
   shipped it whole; the prompt was also unbounded on write
   (now capped 100,000, the saved-prompt body cap — an
   apply_default transform rides into a model call on every
   source add). Prompt omitted from the list; create returns
   it, run loads it server-side. Bench 100 transforms x 20 KB:
   **2,013,402 -> 12,002 B**.
6. **Secret-scrub gaps** (`response_events.py`, `contracts.py`,
   mirrored exactly): `service_role_key=` (incl.
   `supabase_service_role_key=`), multi-segment `*_pat`
   (`azure_devops_pat=`; one-segment `github_pat` was known),
   totp/otp/mfa/2fa/authenticator/wallet/metamask/recovery/
   master `*_seed`, `dsn`/`dsn_url`/`dsn_uri`, and
   `mac_key=`/`registration_key=`. Ordinary bookkeeping
   (`sort_key`/`cache_key`/`primary_key`/`public_key`/
   `status_code`/`token_count`/`promo_code`/`seed_count`/
   `mac_address`) survives.

## Tests

- `tests/test_fix37_perf.py`: **22 passed** isolated
  (`run_isolated_tests.py --cached-embeddings --scratch-dir
  /dev/shm/fix37d`).
- Adjacent isolated: fix37 + fix36/fix35 perf, data analysis,
  batch2 security **125 passed**; prompt-IDE, notebook
  transforms, account security, fix13 sec **52 passed**.
