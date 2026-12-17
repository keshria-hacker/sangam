# P49-PERF-MOBILE — startup one-scan, conditional chat list, chat/artifact exactly-once (Phase 49)

Branch `p49-perf`, base `b56999b0` (Phase 48 COMPLETE). Counts
unchanged: 729 / 4 / 0. No route, tool, table, setting or Alembic
change. First-load **450,075 → 450,292 B gz / 52 files** (+217 B:
sidebar etag + chat intent key in the eager graph; budget 455,000
not raised, 4,708 B headroom). Language held, flagged decisions
untouched, no push/packaging/merge. Measured first on the shared
throttled VM: statement counts exact, wall figures interleaved A/B
as labelled. Prior poll work (P39–P48 conditional/single-flight/
hidden-aware) audited, not repeated — every always-on poll is
already conditional; the remaining unconditional reload was the
sidebar chat list.

## Profile (before)

- Cold import `import backend.main`: 5.58–6.04 s on this VM
  (P48 measured 2.9–3.1 s warm-cache; the VM is slower now).
  Still diffuse framework + model-module cost, no single
  deferral measured worthwhile.
- `init_db` on an existing database: **210 statements**
  (184 PRAGMA from `create_all` checkfirst, 8 CREATE IF NOT
  EXISTS, 8 DROP IF EXISTS, 4 SELECT, savepoints), interleaved
  medians ~115–195 ms. This was P48's named leftover #1
  (create_all checkfirst) plus the FTS opt-out DROP churn
  (leftover #2).
- Sidebar chat list: every open/rename/archive/delete reload
  shipped the whole 100-row body (summaries included; >40 KB
  with 150 seeded chats) even when nothing changed — on the
  phone that is the most-reloaded list in the app.
- Exactly-once audit: project create/import landed P46;
  **chat create and artifact create (diagram saves ride it)
  were the genuine remaining gaps** — a double-tap or lost
  response duplicated the row. Diagram has no separate create
  route; `type: "diagram"` artifacts are its save path.

## 1. Startup: one sqlite_master scan instead of 200 statements

- `_create_all_if_needed`: one scan of table+index names; when
  every metadata table and named index exists, `create_all`
  would create nothing and is skipped. Anything missing (fresh
  DB, upgrade gap) or a scan failure (mocked connection) runs
  the exact old `create_all`.
- `ensure_perf_indexes`: one scan decides the perf/email/
  workflow-unique CREATEs; an absent name still runs its exact
  old DDL including the savepoint guard for legacy duplicate
  workflow rows. The history-index shape PRAGMA stays.
- `_ensure_one_fts`: opted-out surfaces drop only what the scan
  shows exists (was 4 DROP IF EXISTS per surface per startup);
  enabled surfaces skip CREATE TRIGGER for existing triggers
  (rebuild rule unchanged).

Interleaved A/B, same existing-DB fixture, 3 rounds alternating
base tree / this tree: **210 → 11 statements** every run;
medians ~115–195 ms → ~15–60 ms (noisy VM; the statement count
is the exact claim). Fresh-DB `init_db` unchanged in behaviour
(creates everything; ~1.97 s measured before).

## 2. Mobile: chat-list reload revalidates by ETag

`GET /chats` answers through `conditional_json` (extended to
list payloads + extra headers so the pagination cursor rides
both the 200 and the 304). The sidebar sends
`X-Sangam-If-None-Match`, keeps its render on 304, and drops
the etag on account switch. Freshness unchanged: any change
answers in full in the same response. Measured with 150 seeded
chats: first body >40 KB / 100 rows + cursor; unchanged reload
**304 / 0 B** with the same cursor header.

## 3. Exactly-once: chat + artifact creates

Both ride the P40 `run_create_once` helper (scope
`chat-create` / `artifact-create`). Validation refusals are
pre-effect (chat: `PreEffectRefusal`; artifact: pure validators
run before the claim), so fixing the cause and retrying with
the same key runs for real. Unkeyed callers keep legacy
behaviour exactly. Frontend sends one intent key per chat
creation (send path) and a pending key per diagram save
(cleared on success), with the `globalThis.crypto?.randomUUID`
fallback — the LAN phone is not a secure context, where bare
`crypto.randomUUID()` would throw.

## 4. Stress / boundary

New `tests/test_p49_perf_mobile.py` (**8 passed**): existing-DB
`init_db` ≤15 statements and zero CREATE/DROP; missing table +
missing index recreated on the next `init_db` (fast path never
skips an upgrade gap); chat-list 304/change/cursor; 150-chat
large-data bound (100-row page, >40 KB body → 0 B reload);
chat and artifact replay + refusal-burns-no-intent + unkeyed
legacy; concurrency stress — 10 simultaneous same-key artifact
creates mint exactly one row, every answer naming that id or
an honest 409; frontend intent-key/etag pins.

Neighbours: P48 perf + P43 first-load + chat export **17 passed,
1 failed** — the failure is pre-existing at base
(`test_runbook_pointer_matches_phase47_shape`: Phase 48
consolidation rolled the runbook head to Phase 48, the pin
still expects Phase 47; coordinator seam item, not touched
here). Phase-1 artifacts + P38 artifact panel + opt8 frontend
perf **40 passed**. All via `run_isolated_tests.py
--cached-embeddings --scratch-dir /dev/shm/p49perf`. Ruff: new
test clean; touched backend files 166 findings at base → 165
(no new). No browser probe (subagent has no live browser):
sidebar etag behaviour is pinned statically + HTTP-level; real
phone retest is the milestone's and Abhishek's. Mobile latency
is not claimed perfect from these numbers.

## 5. For the coordinator (not edited here, per batch rule)

- This batch adds one top-level test file: measured shape moves
  **671 → 672 test files (665 → 666 top-level)** at Phase 49
  consolidation.
- First-load re-measured **450,292 B gz** wherever RESUME/
  CODEX/CHANGELOG/ARCHITECTURE/README/runbook cite 450,075;
  the P43 tripwire (450,600) still passes, budget unchanged.
- Pre-existing stale pin above (`test_p48_perf_stress_docs.py`
  runbook Phase 47 → 48) needs the seam re-base.

## 6. Honest leftovers

- Cold import (~5.6–6.0 s here) remains diffuse; no single
  lazy-import win measured. `_register_models` import cost is
  inside the first `init_db` call.
- i18n_catalogue.js (34,032 B gz) still ships all 25 packs
  eagerly; language work is held by the owner — recorded, not
  done (P48 leftover, unchanged).
- Other artifact create paths (duplicate, from-data,
  import-external, regenerate) and chat import/branch are not
  keyed; the named leftovers (chat/artifact/diagram create)
  are closed, these siblings were not in the named set.
- Chat-list server cost still serialises 100 rows to compute
  the ETag; only the wire body is saved on 304.
