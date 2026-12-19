# FIX36-D — speed/performance/memory/security (worker D)

Base `40f2b9fd`, branch `fix36-d`, worktree `sangam-fix36-d`.
Phases stopped, no new features, no push/ZIP, not merged.
Backend-only round: no frontend files touched, first-load
unchanged at **447,883/455,000 B gz** (budget unchanged).
6 defect groups, regression tests in `tests/test_fix36_perf.py`
(33 tests). Bench: `/dev/shm/fix36d/bench.py`, same shapes
before/after on the throttled VM under parallel round-36
workers (payloads/peaks exact).

## Groups

1. **PAT fetch/heavy doors** (`account_security.py`,
   `models_routes.py`): an admin-lite PAT could fetch an
   arbitrary HF repo listing with the stored HF token
   (`POST /models/hf/inspect` — the ingest-url/models-refresh
   precedent; download was already session-only), copy and
   hash-verify a whole backup folder
   (`POST /backups/{id}/verify` — the backups/run twin),
   rescan/reload every skill definition from disk
   (`POST /agents/registry-freshness/refresh` — skill
   install/run/update are session-only), and walk/rebuild the
   workspace code graph (`POST /knowledge/code-map/refresh` —
   the reindex precedent). Now session-only. Shape-guarded: a
   read PAT could force the `/models` catalogue probe past its
   cache with `x-sangam-refresh: 1` and load a local model into
   memory with `?warm=` — both are ignored for a PAT, the list
   itself unchanged. Reads and ordinary admin-lite writes
   unchanged. (One stale FIX13 allowed-list assertion updated:
   sync/verify/inspect are session-only now.)
2. **Agent light list** (`agents_routes.py`): the hub cards and
   delegate picker read name/description/tools/skills/tags/
   prompts and load the chosen agent whole from detail to edit,
   but the list hauled and shipped every `system_prompt`.
   Omitted, not emptied; detail unchanged. Bench 100 agents:
   **1,048,780 -> 46,680 B**.
3. **Automation run-history caps** (`automations_routes.py`):
   the screen shows status/model/detail and `diff[:600]`, but
   every row hauled and parsed `state_before/after` whole plus
   full diff/detail. Light columns capped in SQL at the
   write-time bounds (excerpt 500, diff 2000, detail 1000;
   state keeps its known keys, corrupt/non-object degrades to
   `{}` as before), so ordinary rows are identical. Bench 50
   legacy rows: **1,260,050 -> 109,350 B**.
4. **Workflow run-history light list** (`workflows_routes.py`):
   the history renders steps/summary/blocked, but every listed
   run also shipped `input` + `output` + `node_results` — the
   same step data three times, and the query hauled input/
   output JSON from SQLite. Light rows omit the duplicates
   (light columns too); detail/run responses whole. Bench 100
   runs: **3,068,100 -> 1,055,000 B**.
5. **Packed-refs streaming** (`kb_sync.py`): `git_head_ref`
   read `packed-refs` whole and splitlines'd it, and read the
   gitdir pointer/HEAD/ref files uncapped. Streamed line by
   line, small files capped at 4 KB; same answer. Bench
   12.7 MB / 200k refs: peak **35.0 MB -> 23 KB**.
6. **Secret-scrub gaps** (`response_events.py`,
   `contracts.py`, mirrored exactly): AI-provider `*_key`
   prefixes the lists did not name (`gemini_key=`, `groq_key=`,
   `mistral_key=`, `cohere_key=`, `deepseek_key=`,
   `perplexity_key=`, `xai_key=`, `openrouter_key=`,
   `huggingface_key=`, `replicate_key=`, `elevenlabs_key=`),
   disk-encryption keys (`bitlocker_key=`, `filevault_key=`,
   `luks_key=`, `volume_key=`), `tacacs_key=`, `hotspot_key=`,
   and `puk_code=`/`wifi_code=`/`hotspot_code=`. Ordinary
   bookkeeping (`sort_key`/`cache_key`/`primary_key`/
   `public_key`/`status_code`/`token_count`/`promo_code`)
   survives.

## Tests

- `tests/test_fix36_perf.py`: **33 passed** isolated
  (`run_isolated_tests.py --cached-embeddings --scratch-dir
  /dev/shm/fix36d`).
- Adjacent: fix36 + fix35/fix34 perf, fix13 sec, account
  security, phase3 workflows, programmable automations,
  agents, models, kb_sync: **227 passed, 1 failed** isolated.
  The failure is pre-existing at base and untouched by this
  round: `test_models.py::test_models_prefers_live_fetch_over_
  currated_fallback` — its FakeResult lacks `.all()` for the
  FIX22-SPEED light-column query in `key_resolver.py`.
