# FIX19-SPEED — speed / performance / memory (worker)

Base `e8478332` (fix18 seam), branch `fix19-speed`, worktree
`sangam-fix19-speed`. Phases stopped, no new features, no push/ZIP.
Owner-confirmed speed + mobile protected: no composer/chat-path
change, no CSS change. First-load budget 455,000 B gz unchanged.

## Defect groups (6)

Seeded probes on the throttled VM, median of 15 unless noted;
payloads pinned identical by `tests/test_fix19_speed.py`.

1. **Quality-loop full entities + criteria N+1.**
   `GET /quality-loop/capabilities` and dataset collect loaded full
   `AgentRun` entities for up to 500 runs; the trace never reads
   `error` (Text), seeded at 50 KB/run: **~105 ms → ~7.6 ms**
   median with light trace columns. Collect also re-queried the
   latest criteria for every run (up to 500 queries; criteria are
   per-kind and kinds repeat) — now cached per kind for the
   request, ≤1 query per distinct kind (test: 40 runs / 2 kinds →
   ≤2 criteria queries, same 40 collected).
2. **Delegated-runs poll hauled steps_json.**
   `GET /delegated-runs` (5 s poll while a delegated run works)
   loaded full entities for 20 runs; `steps_json` is never
   returned. Light columns now (`error` kept — it is returned).
3. **Learn scopes hauled extracted_text.**
   `GET /learn/scopes` loaded 50 full `UploadedFile` entities to
   show filename/extension (seeded 50 KB text each):
   **~5.0 ms → ~1.1 ms** median. Watched folders light too.
4. **Email triage: per-message commits, unbounded sync load,
   whole-body summary.**
   Bulk triage committed once per message (up to 500 commits /
   fsyncs per request) — now one commit for the batch
   (`triage_message(commit=False)`; test counts 30 → 1).
   Sync triage loaded *every* untriaged row for the account
   (bodies + headers, unbounded) — now chunked by id, 200 per
   chunk, one commit per chunk, same final state and count.
   `_extractive_summary` whitespace-normalised the whole body to
   return the first sentence truncated to 240 chars: a 112 KB
   body cost ~16 ms of event-loop time per message (bulk of 500
   froze the loop for seconds). Now normalises lazily word by
   word and stops at 242 chars: **3,297 ms → 9.9 ms for 200**
   such bodies, output pinned identical to the whole-body
   version over fixed + 300 randomised cases.
5. **Gateway idempotency store not byte-bounded.**
   Count-bounded at 512 entries, but each entry holds a full
   response body — 512 large completions could pin hundreds of
   MB for the 10-minute window. Now also bounded to 16 MiB total
   stored bytes, oldest evicted first; a single response over
   the cap is not stored (its replay re-executes). Newest-entry
   replay pinned by test.
6. **First load: duplicated i18n key list.**
   `CATALOGUE_KEYS` was a literal list duplicating every EN key
   in the eager graph. Derived via `Object.keys(EN)` (generator
   `scripts/generate_i18n_meta.mjs` updated, catalogue
   regenerated, `--check` green): first load
   **446,367 → 445,872 B gz (−495)**, headroom 8,633 → 9,128 B
   under the unchanged 455,000 budget. Exact pins in
   `test_fix15/16/17/18_speed.py` re-based to 445,872;
   `test_p9_flow.py` catalogue-count expectation updated.
   Frontend 189 modules parse + link.

## Hunted, already sound (no change)

Polls (telling/settings/plan/background-turns/approvals/teams
monitor/media-job/data-analysis/motion) ETag/304 + hidden-tab
skip; registries/caches count- or byte-bounded (spot-checked
blind runs, debate jobs, lesson players, pulls/downloads,
steering, browser live/paused/secrets, code-graph cache +
payload cache 32 MiB, connector nonces, description vectors);
CAS retry loops (crew save, background-turn pump/reconcile) are
correctness, not N+1; habit check-ins, poster file layers,
agents knowledge context already batched; startup heavy libs
deferred (import profile: no new eager heavy module; warm
`import backend.main` ~5.6 s on this throttled VM, relative only).

Deliberately not done: popovers/composer split (owner hot spot,
fix18 reasoning stands); media-jobs list payload trim (studio/
media render result fields from the list; motion refresh could
use a summary shape but that is an API addition for a
non-polling refresh); brotli (needs a dependency decision);
workflow-runs list (history view renders input/output/steps —
payload is the feature).

## Tests

- `tests/test_fix19_speed.py` 6 passed — isolated
  `--cached-embeddings --scratch-dir /dev/shm/sangam-fix19-speed`.
- Neighbours isolated: quality-loop + email + i18n + flow +
  p12-perf + fix18-speed 51 passed; p51-perf-mobile 8 passed;
  gateway/learn filtered 2 passed. Ruff: no new errors in
  touched files (test file clean). Frontend modules 189
  parse + link (`node --experimental-vm-modules`).

## Honest remaining

- Owner laptop/phone retest pending after a push he instructs;
  rounds 9–19 local only. No zero-defect claim.
- Cold local-model first reply still seconds-scale; composer
  two-row breadth unchanged (UI workers).
- Quality collect still parses up to 500 runs' steps_json per
  call (the trace needs steps); delegated poll still returns
  full `error` text per run (payload contract).
- 4 Partials stay Partial; wake word not shipped.
