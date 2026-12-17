# P46-PERF-STRESS — reminder re-tick N+1, trigger fingerprints off-loop (Phase 46)

Branch `p46-perf`, base `4d7f0444` (Phase 45 COMPLETE). Counts
unchanged: 729 / 4 / 0. No route, tool, table or Alembic change;
no frontend change, so first-load is unchanged at
**441,347 B gz** (budget 455,000 not raised; 13,653 B headroom).
Language held, flagged decisions untouched, no push/packaging/
merge. Measured first on a shared throttled VM: statement/tick
counts exact, wall figures are trial ranges as labelled. Prior
poll work (P39–P45: conditional/single-flight/hidden-aware polls,
ops + skill-run off-loop, calendar SQL prefilters) audited, not
repeated — remaining frontend polls are already conditional.

## 1. Calendar reminders: 2 SELECTs per due reminder, every minute

A due reminder stays due until its event ends, so a "1 day
before" reminder was re-checked every minute for 24 h: its own
existence SELECT plus `record_notification`'s, firing nothing
(the P45 leftover). Measured fixture — 200 events tomorrow with
a 1,440-minute reminder already due: re-tick **401 SELECTs,
312–358 ms**; first tick 1,201 statements.

- The tick now collects the due set first (duplicate offsets in
  one event's list collapse to one candidate), asks once which
  dedup keys already exist (chunked at 500 keys, under SQLite's
  variable limit), and records only genuinely new ones. A
  duplicate never re-delivered before either, so behaviour is
  identical.
- `record_notification_with_created` returns `(row, created)`;
  `record_notification` is a thin wrapper with the old contract.
  `fired` stays exact even if a concurrent tick wins the
  savepoint race.
- Measured after, same fixture: re-tick **2 SELECTs, ~15 ms**;
  first tick **1,002 statements**, fired 200, re-tick fired 0.

## 2. File event trigger: whole app froze 320–403 ms per tick

`event_trigger_fingerprint("file", …)` walked, statted and
hashed synchronously inside the async 30 s scheduler tick.
Measured with a 5,000-file tree and a 10 ms event-loop ticker:
**320–403 ms wall, 0 ticks** — chat and phone polls waited
behind every file-trigger check.

- The walk is extracted to `_file_trigger_fingerprint` and run
  via `asyncio.to_thread`; identical entries, digest, payload,
  10,000-file cap and missing-path fingerprint.
- Measured after: **40–47 ticks** during the walk (wall
  720–783 ms under parallel-worker contention — the win is the
  freed event loop, not a faster walk; not claimed otherwise).

## 3. Email/calendar fingerprints: fewer, narrower queries

- Email: four queries per 30 s tick per trigger, and the
  newest-row query loaded the full row (body included) for
  three fields. Now one aggregate (unread/total/newest stamp)
  plus a three-column newest row: **4 → 2 statements**,
  ~10.5 → ~6 ms median on a 5,000-message fixture, fingerprint
  and payload byte-identical (empty inbox included).
- Calendar: full rows with descriptions → only the five
  columns the fingerprint/payload read.

## 4. Evidence

- New `tests/test_p46_perf_stress.py`: **5 passed** — 601-event
  re-tick is exactly 3 SELECTs (candidates + 2 dedup chunks;
  duplicate offset fires once), created-flag exactness, email
  2 statements/no body column/empty-inbox, calendar no
  description column, file fingerprint off-loop wiring +
  identical result + missing path.
- With P45 perf: **9 passed**. Neighbours (calendar core,
  scheduled notifications, P11/P12/P16/P27 auto-agent incl.
  trigger polls): **65 passed**. All via
  `run_isolated_tests.py --cached-embeddings --scratch-dir
  /dev/shm/p46p`.
- Ruff: new test clean; the three touched backend files carry
  139 findings before and after (no new findings).
- No browser probe in this batch (subagent has no live
  browser): behaviour is pinned unit/DB-level; real
  desktop/phone retest is the milestone's and Abhishek's.
  Mobile latency is not claimed perfect from these numbers —
  what is proven is one every-minute N+1, one recurring
  event-loop freeze, and two over-wide fingerprint queries
  are gone.

## 5. Honest leftovers

- The file walk itself is still O(tree) every 30 s per trigger
  (sorted `rglob`, 10,000-file cap); it just no longer blocks
  the loop. Incremental mtime caching would change fingerprint
  semantics and needs its own design.
- First tick of many simultaneous reminders still records one
  by one (audit row + delivery hook per notification, by
  design); only the re-tick waste is removed.
- Recurring series that have ended still load on calendar
  ticks (P45 leftover, JSON rule not SQL-portable).
