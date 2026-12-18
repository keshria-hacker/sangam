# FIX15-SPEED — speed / performance / memory (fix round 15)

Base `ae152e80` (729/4/0), branch `fix15-speed`, worktree
`~/workspace/sangam-fix15-speed`. No new features, no push/ZIP.
Owner speed is fast and mobile is okay — both protected: no
frontend change this round, first load unchanged at
**450,246 B gz** (budget 455,000; 47 files, pinned in tests).

Measurements are SQL-counter / timing probes on the throttled VM
(scratch `/dev/shm/s15d`), relative — not laptop claims. Cold
local-model first reply stays seconds-scale, honestly unchanged.

## Groups fixed (8 tests in `tests/test_fix15_speed.py`)

1. **Hunt-campaign N+1** (`hunt_campaign_routes.py`)
   - sync/brain-init, surface/hunt and validate stages upserted
     per row: one SELECT + one COMMIT (fsync) per endpoint/finding.
     100 brain endpoints: **200 SQL / ~217 ms → 2 SQL / ~13 ms**;
     100 findings: **200 SQL / ~356 ms → 2 SQL / ~17 ms** (one
     light-column preload + one insert batch + one commit).
   - Dedupe semantics preserved exactly: first detail wins,
     in-batch duplicates count as existing, empty-rule findings
     always create, validate re-banding updates in one commit,
     and a scope refusal still saves the endpoints validated
     before it (the old partial-save behaviour).
   - Brain count for the stage detail is a `COUNT(*)` scalar, not
     loading every brain row to `len()` it.
   - Scanner / PoC review (pure CPU at the 200k-char cap,
     ~306 / ~200 ms measured) run in a worker thread.
2. **Event-loop blocking CPU/IO**
   - Embedding/indexing (`index_document`: chunk + embed + vector
     store, seconds on a weak laptop) ran on the loop at five
     ingest sites — knowledge URL ingest, web extract save,
     crawl page persist, connector import, notebook URL source.
     All threadpooled (reindex already was). Crawl persist also
     flushed per page to mint ids; ids are pre-assigned (same
     12-hex shape) so all pages land in one flush.
   - Diagram PNG export (Pillow raster at 2x) → thread (poster
     export already did). Image grid PNG (decode + draw + encode
     up to 40 MP; 9 MP measured ~0.5–1.1 s) and grid read → thread.
   - LAN cert regenerate: RSA-2048 keygen (57–591 ms measured) +
     cert write → thread.
   - Calendar `.ics` import parse (5 MB / 2,000 events,
     ~107 ms) → thread. Chat PDF export layout (200 pairs,
     ~164 ms) → thread.
   - Media export base64-encode (8 MiB, ~21 ms) → threadpool;
     media import now refuses by encoded length **before**
     decoding (was: decode an unbounded string whole on the loop,
     then check the 8 MiB cap) and decodes in the threadpool.
3. **Payload / row weight (light columns)**
   - Agent stats: 500 full `AgentRun` rows → status/steps/tokens/
     cost/created only.
   - Eval results (task 200 + summary 500), dataset results
     (500), eval-suite run results (1,000): full reply text →
     `substr(reply,1,1000)` in SQL, the excerpt that is shown.
   - Eval calibration: label/passed/checks only. Media history:
     job + ownership light columns. Notebook URL dedupe:
     ref/file_id only, not every source row whole.
4. **Unbounded registries / memory**
   - Inaccessible-model set grew per distinct model id forever →
     bounded LRU cap 512 (set-shaped `add`/`discard` kept for
     `llm.inaccessible_models` compat; evicted ids re-probe).
   - Ollama `_ctx_tier_by_model` / `_preload_last` grew per
     distinct model name → bounded 256 oldest-first; finished
     preload tasks are dropped instead of kept per name.
5. **Login session cleanup** (`auth.py`)
   - `_create_session` loaded every old session row, deleted row
     by row, and paid two commit fsyncs → one bulk DELETE +
     insert in a single commit (50 old sessions: 3 SQL / ~18 ms
     → 2 SQL / ~4 ms here; the saved fsync is the laptop win).
   - Password change/reset session + paired-device revocation:
     bulk DELETE/UPDATE with rowcount (missing current token
     still revokes all — SQL `!= NULL` trap avoided).

## Verified, no change needed

- First load audited file-by-file (largest: style.css 93,268 gz,
  chat.js 76,396, message_view.js 34,111, markdown.js 32,618).
  Eager modules are all first-screen/chat-path; no safe lazy cut
  without touching UI behaviour owned by parallel UI work, so
  none forced — 450,246 B gz unchanged, pinned.
- Registries re-audited: polish `_RENDERING/_TURNING/_GENERATING`,
  hunt `_ADVANCING`, media/crawl/workflow cancel sets are
  discard-in-finally (bounded by concurrency); `_pending_touches`
  drains on flush; settings/json-store locks grow only with
  accounts/store paths (single-user shape); code-graph, gzip,
  catalog, affinity, lesson, debate/blind/grill, idempotency,
  steering, claim/payload locks already capped in FIX10–14.
- Polling/background loops unchanged from FIX14 audit (hidden-tab
  guards + ETag/304 already present).
- Chat import commit-per-conversation and artifact-KV batch are
  deliberate (lock release / atomicity), left as designed.

## Tests

- `tests/test_fix15_speed.py`: 8 passed (isolated runner,
  `--cached-embeddings --scratch-dir /dev/shm/s15d`).
- Neighbours (isolated, same scratch): auth + diagram import/
  export + image overlays + calendar + eval suites **148 passed**;
  fix15 + fix14 speed + conn2/media-history + artifact recipe/
  media export-import + URL-ingest ownership **43 passed**;
  hunt campaign 60 passed in the first chunk (auth hashing made
  that chunk exceed the foreground window; re-run clean above).

## Remaining / honest notes

- `_campaign_detail` still returns every stage/brain/finding/
  chain/learn row for a campaign (payload shape is the API);
  lightening it is a contract change, not a drive-by.
- Media history still filters kind/status/search in Python over
  the newest 500+500 (count semantics depend on it); pushing
  filters into SQL would change `count`, recorded not forced.
- Startup import breadth remains the known lever from FIX14
  (102/107 route modules already lazy); no safe slice this round.
