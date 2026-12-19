# FIX33-D — speed/performance/memory/reliability/security (worker D)

Base `61975a91`, branch `fix33-d`, worktree `sangam-fix33-d`.
Phases stopped, no new features, no push/ZIP, not merged.
Backend-only round: no frontend files touched, first-load
unchanged at **443,882/455,000 B gz** (46 files, re-measured).
7 defect groups, regression tests in `tests/test_fix33_perf.py`
(57 tests). Bench: `/dev/shm/s33d/bench.py`, same shapes
before/after on the throttled VM under parallel round-33
workers (times contended; peaks/query counts exact).

## Groups

1. **DNS off the event loop** (`ingest_url.py` + 15 caller
   modules): `resolve_url()` blocks in `socket.getaddrinfo`
   with no timeout and was called synchronously from async
   paths (fetch, crawl, calendar sync, CalDAV, connectors,
   telemetry, pixel render, web extract, workflows, OpenAPI
   tools, save-time validators for tools/email/CalDAV/
   telemetry/watched folders/media fetch) — a slow/dead DNS
   server stalled every chat stream for the resolver timeout.
   Async twins (`resolve_url_async`, `validate_url_async`,
   `resolve_configured_url_async`) run the identical checked
   resolution in a thread; knowledge ingest-url and the
   workflow http_fetch node also dropped a redundant
   validate-then-fetch double resolution (same
   `IngestUrlError` mapping). LAN candidate enumeration
   (psutil + hostname resolution + UDP probe) is 5 s
   TTL-cached and the Devices discovery endpoint no longer
   enumerates twice per request.
   Bench (getaddrinfo sleeping 300 ms): heartbeat max lag
   **291 ms -> 19 ms**.
2. **code_workspace memory/syscalls** (`code_workspace.py`):
   `file_preview` read huge files whole then sliced to the
   60k-char preview (`read_bytes()[:cap]`); the stale-save
   hash in `write_workspace_file` also loaded the target
   whole. Capped preview read (hash only for files within
   the existing 2 MB cap, stat-then-grow race closed),
   streamed stale-save hash, identical output. Tree walk via
   `os.scandir` DirEntry (cached type/stat) with lexical
   relative paths instead of per-entry `is_dir/is_file/stat`
   + `rel_of` re-resolution; symlink rel semantics preserved.
   Bench 64 MB file preview: peak **67.2 MB -> 0.3 MB**,
   48 ms -> 1 ms, same 60,000 chars/truncated.
3. **Bounded trigger walk + streamed fingerprints**
   (`workflows.py`, `code_graph.py`): the file-trigger
   fingerprint materialised `sorted(path.rglob("*"))` for the
   whole watched tree before its 10,000-entry bound could
   run, on every 30 s poll tick. Streamed `os.walk` +
   `heapq.nsmallest(10_000)` (bounded heap; relative order
   equals full-path order under one root), symlinked dirs
   pruned, symlink/special files skipped exactly as before,
   only selected entries statted. Single-file and code-graph
   hashes streamed in 1 MB chunks; digests identical.
   Bench 30,000 files: peak **27.8 MB -> 2.6 MB**, same
   10,000 entries.
4. **PAT fetch/execution doors** (`account_security.py`,
   `notebooks_routes.py`, `media_jobs_routes.py`): an
   admin-lite PAT could still make Sangam fetch an arbitrary
   public URL into the knowledge store
   (`POST /knowledge/ingest-url`), download an arbitrary
   binary into uploads (`POST /artifacts/import-external`),
   render an arbitrary URL in the headless browser and spend
   a vision model on it (`POST /research/pixel-read`), and
   run the PoC subprocess sandbox
   (`POST /security-review/poc-run`) — now session-only,
   following the crawl/calendar-sync/watched-folder-sync/
   security-browser/sandbox-verify precedents. Shape guards:
   notebook URL source (fetch-on-add; excluded sources fetch
   nothing and stay allowed, as do file/chat/note kinds) and
   media `fetch_url` job (downloader subprocess; other media
   kinds unchanged). Spend-only runs, reads, cancels and
   ordinary admin-lite writes unchanged.
5. **Auth query reduction** (`auth.py`): PAT auth paid
   session-miss + PAT + user = 3 queries per request; device
   auth paid session-miss + device + preference + user = 4.
   A PAT-shaped bearer can only authenticate via the PAT
   branch (a session token with that prefix was already
   refused there), so it skips the session join and joins
   PAT+owner in one outer join: **3 -> 1 queries**. Device
   auth joins device+owner+settings blob in one query after
   the session miss: **4 -> 2 queries**. Error details and
   order preserved (`token_revoked`, `token_expired`,
   `device_revoked`, `device_expired`, `lan_disabled`,
   generic 401); browser cookie/session path untouched.
6. **Secret-scrub gaps** (`response_events.py`,
   `contracts.py`, mirrored exactly): space/is-form key
   labels with no colon leaked (`license key V`,
   `my activation key is V`, product/serial/recovery/
   security/consumer/app/client/server/service/account key)
   and base/id/value/hex-suffixed labels leaked
   (`secret_key_base=`, `api_key_id=`, `aws_access_key_id=`,
   `token_value=`, `client_secret_value=`, …). Digit-bearing
   values only for the space form, so `license key is
   required` and `product key features` survive;
   `public_key=` is not a secret and stays; `token_count=`/
   `secretary=`/`passwordless` survive.
7. **Notebook link-index rebuild** (`notebooks_routes.py`,
   `note_graph.py`): every note write hauled every note whole
   (full entity), regex-parsed all content on the event
   loop, and rebuilt the case-insensitive title index per
   note (O(notes^2) lowercasing). Now light id/title for all
   notes, content only for notes containing a link shape
   (`[[` or `](`, the parser's two shapes), parse/resolve
   off-loop with the title index built once, chunked bulk
   insert. Same index rows.
   Bench 200 notes x 5 KB with links: **~103 ms -> ~25 ms**
   (4 queries vs 3 — the extra light title query buys the
   content filter; linkless notebooks haul no content at
   all).

## Hunted, not taken

- Global registries/caches (106 globals scanned): all capped
  or pruned; grill/diagnose sessions capped 512, ollama maps
  256. No unbounded registry found.
- N+1 scan (243 hits): chunked `in_(...500)`, retry loops or
  false positives; `poll_event_triggers` per-flow commit is
  intentional crash-safety. No clean N+1 taken.
- Heavy lists (prompts/agents/automations bodies) are read by
  the shipped UI for copy/edit; slimming needs JS detail
  fetches — left to the screens worker to avoid merge
  conflicts. First-load eager split likewise not taken.
- Spend-only PAT runs (eval/redteam/research/data-analysis/
  teams/media-graph) judged ordinary admin-lite, unchanged.

## Verification

- `tests/test_fix33_perf.py`: **57 passed**; ruff clean.
- Neighbours: auth + account-security + redaction + LAN +
  link-device **141 passed, 19 failed** — all 19 are LAN
  pairing tests failing with "Only virtual network adapters
  were found" on this VM (no real LAN adapter); the same
  tests fail identically on the untouched base tree
  (`61975a91`, verified in a scratch worktree), so they are
  pre-existing environment failures, not this round.
- Code-workspace + notebook-picker + media-jobs: **23
  passed**. Workflows + workflow-controls + OpenAPI tools +
  telemetry + legacy URL ingest: **48 passed**. Email +
  connector acceptance + fix32 speed/backend: **34 passed**.
  Fix29 security + security-review PoC + startup hot paths:
  **27 passed**.

## Honest remaining

- First load untouched (443,882/455,000 B gz); eager
  `chat.js`/`message_view.js`/`style.css` remain the big
  files and were not split this round.
- DNS still has no resolver timeout of its own — it now
  blocks a threadpool thread, not the loop; a dead DNS
  server can still delay the individual fetch.
- Notebook rebuild pays one extra light query; notebooks
  where every note links still haul all content (off-loop).
- Owner laptop/phone retest pending after a push he
  instructs; rounds 9–33 local only. Cold local first reply
  still seconds-scale. 4 Partials stay Partial; wake word
  not shipped. No zero-defect claim.
