# FIX8 hunt C — SPEED / RELIABILITY / SECURITY

Branch `fix8-perf`, base `2b3c8559`, worktree
`~/workspace/sangam-fix8-perf`. Phases stopped, no new
features/tools/settings/routes/tables, counts unchanged 729/4/0,
no budget raised, no push, `.venv-linux` never staged. Parallel
fix8 hunts contended the shared VM, so wall figures are noisy;
SQL counts, byte counts and loop-starvation ticks are the
evidence. Owner laptop/phone numbers are not claimed. No local
Ollama exists in this VM (no binary, nothing on :11434/:11439),
so no local-model TTFT is claimed here; mock TTFT stands in.

## Budget table (before → after)

| Measure | Before | After | Notes |
| --- | --- | --- | --- |
| Cold startup to `/api/health` (uvicorn subprocess, fresh DB) | 3.98 s / 4.20 s | 4.90 s / 3.04 s | noisy/shared VM; no startup change claimed. `import backend.main` 3.64 s → 2.14 s (same noise) |
| First load | 453,064 B gz source (budget 455,000; 1,936 headroom), 319,674 B gz wire | unchanged (backend-only fixes) | wire headroom is only 26 B vs the FIX5 bound — no first-load frontend touched |
| Chat TTFT, mock provider | first-ever in-process 2,965 ms (lazy imports), warm 51–81 ms | first 1,967 ms, warm 16–17 ms | noise; warm path unchanged in code |
| Chat TTFT, local mini model | not measurable here | not measurable here | no Ollama in VM; FIX7 quiet record stands, owner retest is proof |
| Telling stale-source resolution (phone poll) | **46 SQL** for 30 pending reminders (db.get per telling) | **≤5 SQL** (list + batched IN + flush) | semantics pinned: done half closes, fresh stays |
| `mark_spoken` (voice path, 20 ids) | 20 db.get | 1 IN query (≤4 SQL incl. flush) | duplicates count once, owner scope unchanged |
| Spec list, 15 pipelines | 15 version queries + 30 chain queries | **≤5 SQL total** | latest-version tie-breaks and convergence status identical |
| Code-graph CPU on event loop | diagnosis 328 ms warm, domains 7,099,915 B, export 6,427,903 B, orphans 384,748 B, review 383,440 B — all computed + serialised on the loop | compute + canonical serialisation in threadpool; ticker test ≥10 ticks during 350 ms CPU (was ~0) | routes: check/export/find/file-api/find-all/repo-map/trace/affected/impact/blast/orphans/explain/diagram/domains/review/diagnosis/walkthrough |
| Code-graph repeat wire | full body every time | **304 / 0 B** on `X-Sangam-If-None-Match` for domains/diagnosis/export/orphans/review (measured 7,105,343→0, 6,431,797→0, 386,360→0, 384,261→0, 79,517→0) | ETag saves wire, not CPU: 304 still computes (~200–380 ms here). Frontend does not send the header yet — see Remaining |
| Skills scans on event loop | `/skills/checks` 1,479–1,895 ms, 59,803 B on-loop | checks/lock/config-audit/registry-audit/discover/provenance + code-agent debt harvest in threadpool | ticker-pinned |
| Search (local knowledge) | 396 ms first | 161 ms warm | lazy-import noise, no code change claimed |
| Mobile/poll bytes | telling 403 B→304/0, notifications 20 B→304/0, models 5,314 B→304/0, chats 958 B→304/0, approvals strip 16 B→304/0 | unchanged | already conditional; audited, no duplicate found |
| Memory RSS / leak loop | peak 349 MB after graph work | 200× (telling+notifications+chats) polls: peak unchanged 349 MB | font/pane/machine registries bounded below |
| Automation throughput | not separately benchmarked | not claimed | neighbour suites green; no scheduler change made |

## Defects fixed

### Speed
1. **Telling N+1 on the phone poll path** (`telling.py`): the
   FIX7-recorded remainder. Keys parsed first, then one chunked
   IN lookup per source kind (reminder/calendar/notification).
   `mark_spoken` batched the same way.
2. **Spec list N+1** (`spec_workflow.py`): latest artifact
   version per artifact and chain state per pipeline were
   1 + 2 queries each; now two batched queries, narrow columns.
3. **Code-graph CPU on the event loop**
   (`api_routes/code_graph_routes.py`): every graph query route
   now computes in a threadpool (tour precedent); the five
   large payloads also serialise off-loop and answer
   conditional 304s. Chat and phone polls no longer stall
   behind a diagnosis/domains request.
4. **Skills/debt filesystem scans on the loop**
   (`skills/api_skills.py`, `code_agent_routes.py`): checks,
   lock, config-audit, registry-audit, discover, provenance
   and debt harvest run in a threadpool.

### Reliability
5. **Wrong-type JSON crashed stored-row readers**: valid JSON
   of the wrong shape (`[]`, `"x"`, `123`) in a legacy/corrupt
   row raised `AttributeError` → 500 in agent-version listing
   and question-answer, and would crash the night telling loop
   (`summary_json`), chart regenerate title read, GitHub sync
   (`_fetch_github_entries`: invalid JSON, list reply, non-dict
   tree items, non-int sizes) and HF repo inspect. All degrade
   plainly now (empty/default, or `WatchedFolderError` keeping
   the previous mirror).
6. **Unbounded webhook response buffering**: notify, gotify and
   automation-integration senders did `response.text[:2000]` —
   the whole body buffered before the slice. New
   `http_client.capped_response_text` streams and stops at
   16 KB. DevQA health probe streamed without reading the body
   (status only). DDG search bodies capped at 2 MB streamed.
7. **Unbounded in-memory registries**: poster font cache
   (size × scale × weight × face, process-life) is now a
   128-entry LRU; stopped browser panes evict past 64 total
   (open panes never evicted), pane actions cap at 200;
   SSH machine registry dedupes re-registration and caps at
   256 with a plain error.

### Security
8. **Secret-scrub key-hint bypass** (`run_history.py`):
   `x-api-key` contains neither `api_key` nor `apikey`, and
   `auth`/`bearer`/`session_id`/`cookie`/`webhook_url` keys
   rode through replay scrubbing verbatim. Segment-based hints
   now catch them; `author_name`, `token_count`, `tokens`
   stay readable (pinned). `redact_secrets` now also redacts
   `webhook_url=`/`callback_url=` assignments in text.
9. **White-box unauth sweep**: 617 parameterless GET paths —
   601×401, 14×200 (public), 2×422, **0 5xx**. Auth sweep
   569×200, 0 5xx. Query fuzz (`limit=-1`, huge, `%_`, NUL):
   no 5xx except honest 502 from the external web-search
   provider. Bad Host → 400; CSRF-missing POST → 400; CSP /
   nosniff / frame-deny / referrer headers present. No change
   needed; recorded as verified.

## Verified already correct (no change)
- Provider stream timeouts (Ollama connect + stream caps),
  exactly-once/budget fail-closed paths, disk-full 507 +
  uncommitted-upload cleanup, owner-scoping `db.get` sweep
  (every route checks owner/visible or a prior owned row),
  SSRF pinned fetch, rate-limit tiers, token-at-rest.
- Poll endpoints already conditional-304 + hidden-gated.

## Tests
New `tests/test_fix8_perf_rel_sec.py` (**13 tests**, all
failing before, passing after): telling/mark-spoken/spec SQL
bounds + semantics; code-graph loop-starvation ticker +
conditional 304; wrong-type JSON rows/units/kb-sync;
webhook body cap (bytes pulled ≤256 KB of a 13 MB stream);
font-cache/pane/machine bounds; secret-scrub hints; skills
scan off-loop. Isolated runner, scratch `/dev/shm/f8perf`:
new file 13 passed. Neighbours (same runner,
`--cached-embeddings`): telling+spec+code-graph-off-loop+
redaction+kb-sync+gotify+automation-integrations 97 passed /
1 fake-client seam failure (fixed: gotify fake now implements
`stream`); poster+ambient+night+artifact-capability+
websearch+fix7-sec+fix7-speed 143 passed / 1 skipped /
2 DDG mock failures (fixed: mocks now use the stream seam);
websearch+gotify+skills+discovery+devqa 97 passed / 1
skipped; code-depth+local-engines+agents+fix5-speed+
fix4/fix5-sec 70 passed. Ruff clean on the new test file;
touched legacy files at pre-existing counts. Full suite not
run in this branch; the seam run owns that number. Two
existing test fakes updated to the new stream seam
(`test_p3_66_gotify.py`, `test_websearch.py`) — behaviour
assertions unchanged.

## For the coordinator (not edited here, per batch rule)
- Shape: **+1 test file**, +1 doc. No route/table/Alembic/
  tool/setting change (Request params added to five existing
  GET routes; OpenAPI gains no path). First-load unchanged
  453,064 B gz source / 319,674 B gz wire.
- `capped_response_text` in `http_client.py` is the shared
  truncate-stream helper if other hunts need it.

## Honest remaining
- **Frontend does not send `X-Sangam-If-None-Match`** for
  code-graph domains/diagnosis/export, so the 304 saving is
  API-client-only until knowledge.js caches ETags (left to
  the UI hunt to avoid a seam clash). The 304 still pays
  compute+serialise CPU (~200–380 ms here); a graph-version
  keyed cache would be the next step, not done.
- **Cold startup ~3–5 s** and first-chat lazy imports remain;
  diffuse eager remainder as recorded in FIX7. Cold
  local-model first reply is seconds-scale physics; no
  Ollama in this VM to measure, owner retest is the proof.
- **Unlabelled secrets** (`password is hunter2…`, a bare
  webhook URL with no label) still pass `redact_secrets` —
  pattern-matching those risks redacting ordinary prose;
  labelled/keyed forms are covered.
- Pending skill/bootstrap approval dicts and approval gates
  still rely on decision/expiry paths; abandoned approvals
  were not capped in this hunt.
- Nothing here is claimed fixed on Abhishek's laptop/phone
  until a push he instructs and his retest. No zero-defect
  claim.
