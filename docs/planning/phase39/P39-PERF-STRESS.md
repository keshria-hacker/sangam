# P39-PERF-STRESS — table-split deferral, exactly-once races (Phase 39)

Branch `p39-perf`, base `19decf52` (Phase 38 COMPLETE). Counts
unchanged: 729 / 4 / 0. Language held, flagged decisions untouched,
no push/packaging/merge. No route/tool/table/Alembic change; one
lazy frontend file touched (email draft buttons hide while sending;
first-load untouched). Cold-open quality preserved — the launcher
still waits patiently and opens the browser itself, calm banner
unchanged, and startup-to-ready is what got lighter. Shared
throttled VM; CPU figures are interleaved A/B medians, byte and
count figures exact.

## 1. Cold start: the 37-eager floor stands; split the next tables

The eager route set is still at its first-paint floor (37 shared,
102 lazy modules / 1,281 routes unchanged), so this batch took the
P38-named smaller table splits plus their same-shape siblings.
Verified first which candidates are genuinely deferrable: modules
that load in the lifespan anyway (`crew`, `calendar_events`,
`kb_sync`, `durable_tasks`, `mcp_catalogue`, `workflows`) are
honestly not split — splitting them would only move the compile.
The deferrable set (lazy routes, call-time importers only):

- **model_fit (48 KB, 1 table) → `model_fit_models`**,
  **run_memory (36 KB, 3) → `run_memory_models`**,
  **budgets (34 KB, 2) → `budget_models`**,
  **team_mailbox (32 KB, 3) → `team_mailbox_models`**,
  **polish_cluster (28 KB, 3) → `polish_models`**,
  **eval_depth (28 KB, 1) → `eval_depth_models`**,
  **eval_suites (27 KB, 6) → `eval_suite_models`**,
  **quality_loop (26 KB, 3) → `quality_loop_models`**,
  **crawl_job (26 KB, 3) → `crawl_models`**,
  **spec_chain (24 KB, 4) → `spec_chain_models`**,
  **distribution (18 KB, 6) → `distribution_models`**,
  **life_data (9 KB, 1) → `life_models`** — 36 tables, definitions
  unchanged, heavy modules re-export the identical classes, both
  registration lists (`backend.api`, `database._register_models`)
  name the light modules. Crawl caps (`DEFAULT_MAX_DEPTH/PAGES`)
  now have one home in `crawl_models`, re-exported by `crawl_job`.
  The P28/P29 registration pins were rolled to the light names.
- **Deferred at import** (pinned in a fresh subprocess; core
  traffic — settings/notifications/features/chats/projects —
  loads none of them): all twelve heavy modules, 336,082 B of
  source; the light modules total 41,807 B. Eager shared/public
  routes unchanged at 37/0. Honest first-hit note: `/api/models`
  co-loads `fit_routes`, which imports `model_fit` — that compile
  moves to the models first hit / background lazy preload, as
  with every lazy module; `budgets` loads on first chat spend
  (llm call-time) and `run_memory` on first run finish, exactly
  as before, just no longer at startup.
- **Measured** (15 interleaved pairs, order alternated, import
  `backend.main` CPU; A = the twelve heavy modules pre-imported
  before `backend.main` — the base registration cost — B =
  deferred; same tree both ways): A median **1.969 s** vs B
  median **1.901 s (−0.069 s, −3.5%)**, B lower in 9 of 15
  pairs; **peak RSS median 106.5 → 105.8 MB (−0.7 MB)**, B lower
  in 15 of 15. (A first measurement run overlapped a test run
  and was discarded; the figures above are the clean rerun.)
  The saving is startup-to-ready; the deferred compile moves to
  first use / the background lazy-route preload and is not
  claimed saved.
- **Identity**: OpenAPI canonical (sorted-key, compact) JSON is
  **byte-identical to base** (2,334 paths, 2,319,255 bytes,
  sha256 `5c95dc19d49a215a44b54fccd746664347d89914d651712f9765da915fb3d631`
  both ways). Eager kill switch (`SANGAM_LAZY_ROUTES=0`) verified
  in a fresh subprocess (1,260 shared + 17 public, 184 tables).
  First-hit real requests reach each domain's handler (401).

## 2. Stress: exactly-once claims where check-then-write raced

- **Email send delivered twice.** `send_draft` checked
  `status != "sent"` then talked to SMTP, so two concurrent
  confirms (two tabs, a retried request) both delivered. The
  draft is now claimed with one conditional UPDATE
  (`draft`/`failed` at the exact `updated_at` read → `sending`)
  after every pre-effect validation, so a refusal burns nothing,
  an edit landing mid-send loses the claim instead of sending
  stale content, and only the claim winner talks to SMTP.
  Settle writes are conditional on `sending`. Edit/delete of a
  `sending` draft refuse plainly (stored draft must match the
  delivered mail), and the email UI hides Edit/Send/Delete while
  sending. A `sending` claim older than 300 s (SMTP timeout is
  30 s) is a crash leftover: it settles to `failed` with the
  outcome stated as unknown — check Sent before retrying — never
  silently re-sent. Email still never auto-sends; the confirm
  gate is unchanged.
- **Ledger proposal apply overwrote a racing reject.** Apply
  read `approved`, awaited the state row, then wrote the gate
  value and `applied` — a reject landing in between was lost and
  the value applied anyway. Approve/reject/apply/rollback are
  now one conditional UPDATE each (`_transition_proposal`,
  owner-scoped); apply's claim and its `LedgerState` write land
  or roll back in one transaction, and a failed pinned eval is
  recorded only if still approved (a racing reject answers 409,
  not 422). The loser refreshes async-safely — a bare attribute
  read after rollback raised `MissingGreenlet` under concurrency
  (caught by the new race test, fixed in the helper).
- **Hunt dry-run plan execute ran twice.** The destructive ops
  (clear brain, drop gated findings, delete campaign) were
  read-check-write. The plan is now claimed conditionally
  (`planned` → `executed`) in the same transaction as its
  operations: only the claim winner runs them, and a failure
  rolls the claim back with everything else.
- **Team skill-proposal approve** is a conditional claim
  (`proposed` → `approved` with the draft); a concurrent approve
  loses with 409 instead of both answering approved. Approving
  still writes no skill file.
- **Crawl resume ran twice.** Two concurrent resumes of one
  interrupted job both crawled and duplicated every
  page/file/index entry. Resume now claims in-process first
  (check-and-add with no await between, the media-cancel-flag
  scope; a DB-`running` job absent from the registry is a crash
  leftover and reclaimable) and conditionally in the DB from the
  exact status read; the claim release wraps execution **and**
  page persistence (extracted `_run_claimed_crawl`), and
  terminal writes are conditional on still-`running`. Bounded
  inputs on the raw-dict route: seed URL ≤2,000 chars, resume id
  ≤200, keywords a list of ≤20 × ≤100 chars (a string used to
  iterate into single-char keywords scored against every URL),
  extract schema ≤50 dict fields / ≤10,000 serialized chars,
  garbage caps answer plain 422 instead of 500.

## Evidence

- New `tests/test_p39_perf_stress.py` 9 tests: fresh-subprocess
  deferral + core-traffic exclusion + first-hit, split-table
  identity + registration-list pins, OpenAPI byte-identical hash
  + 184 tables, eager kill switch, email concurrent-send
  exactly-once + stale-claim settle, ledger apply/reject race
  invariant (6 rounds), hunt plan + team proposal exactly-once,
  crawl resume exactly-once + input bounds, conditional-wiring
  source pins.
- Neighbours isolated (`--scratch-dir /dev/shm/s39perf`): new +
  P30–P38 perf + Q3 **133 passed**; P27–P29 perf + spec-workflow
  **47 passed** (P28/P29 registration pins rolled to light
  names); domain neighbours (email, ledgers, hunt, team
  pipeline, deep knowledge, distribution, life, budgets, fit,
  polish, eval suites/depth, quality loop, run memory, opt8
  frontend perf) **234 passed**; docs drift **3 passed**. Arch
  gate `count_docs_numbers.py --check-arch` exit 0 (111 route
  modules, 184 tables, 1,329 endpoint rows, 603 test files).
- Ruff: new test file + 12 light model modules clean; every
  touched backend file at or below its base error count.

## Honest leftovers

- No browser probe (subagent has no live browser): first-hit is
  pinned by fresh-subprocess TestClient requests; the email
  sending-state buttons and domain first clicks are for the
  milestone tabs/smoke run. Windows cold-open path unchanged
  (launcher waits, browser auto-opens, plain progress).
- Deferred compile is moved to first use / background preload,
  not eliminated. Remaining registration-only modules are
  smaller or lifespan-loaded (diagrams 18 KB, automation
  integrations 19 KB, note_graph 23 KB, caldav_sync, backup_jobs,
  account_security, hook_monitor, gotify, mcp_catalogue,
  durable_tasks — the last two load in the lifespan); the next
  slice, if startup needs one, is the non-lifespan remainder.
  The 37-eager first-paint floor itself is unchanged.
- The crawl claim registry and email/ledger/hunt/team
  conditionals are single-process/SQLite scope as elsewhere. A
  crawl whose process dies mid-run stays `running` in the DB
  until a resume reclaims it (registry-absent); there is no
  updated-at heartbeat on `crawl_jobs` to distinguish a very
  long live crawl in another process.
- Crew `save_workers` progress writes remain last-writer-wins
  (P38 leftover, needs a merge-rule design call); gateway/
  chat-stream exactly-once siblings remain with the auto-agent
  family, not this batch.
