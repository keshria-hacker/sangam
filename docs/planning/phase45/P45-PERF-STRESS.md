# P45-PERF-STRESS — event-loop stalls removed, calendar SQL prefilter (Phase 45)

Branch `p45-perf`, base `3a724e71` (Phase 44 COMPLETE). Counts
unchanged: 729 / 4 / 0. No route, tool, table or Alembic change;
no frontend change, so first-load text is unchanged at
**441,144 B gz** (budget <455,000 not raised). Language held,
flagged decisions untouched, no push/packaging/merge. Measured
first, three proven items fixed; shared throttled VM, so wall
figures are medians/trials as labelled and row/tick counts exact.
P44 work (crew conditional poll, one-serialisation polls, static
gzip cache concurrency, ops single-flight) not repeated — the
remaining polls were audited and are already conditional and/or
single-flight (approvals, plan pill, settings, background turns,
runs, team monitor, data-analysis, motion/media jobs, ambient).

## 1. Ops strip: 100 ms event-loop sleep every 15 s poll

`host_resources()` measured CPU with
`psutil.cpu_percent(interval=0.1)` — a 100 ms sleep — and the
async `/ops/resources` route called it on the event loop, so
every 15 s poll stalled every other request (chat, phone polls)
behind it. Measured before: `cpu_percent(interval=0.1)` median
100.4 ms, `host_resources()` median 100.8 ms (7/5 trials).

- Only the first sample measures over an interval; later polls
  use psutil's non-blocking `interval=None` form (median
  0.225 ms), which averages since the previous call — exactly
  the 15 s poll cadence, and a better average than a 100 ms
  slice. No invented first value: the first answer is still a
  real measurement.
- The route now runs `host_resources` via `asyncio.to_thread`,
  so even that first 100 ms (and slow disk/memory stats on a
  busy Windows disk) never touches the event loop.
- Measured after: `host_resources()` median **0.1 ms** over
  5 calls (first call carries the one measured sample).

## 2. Skill script run: whole app froze for the script's runtime

`POST /skills/{name}/run` is an async route that ran the
approved script with `subprocess.run(..., timeout=60)` inline.
For the script's full runtime — up to 60 s — the event loop
could not answer anything: chat, phone pairing/polls, every
request waited. Measured with a 0.5 s script and a 10 ms
event-loop ticker, interleaved pairs: blocking form **0 ticks**
during the run, `asyncio.to_thread` form **49–52 ticks**, same
wall time (~0.53 s).

- The run now goes through `asyncio.to_thread(subprocess.run,
  ...)` with identical argv, temp cwd, captured output and
  60 s timeout; `TimeoutExpired` still becomes the same plain
  500, redaction/audit/approval flow untouched. Concurrent
  requests (and a second script) proceed while one runs.

## 3. Calendar: full-table load + expand on every list/reminder tick

`list_occurrences` loaded **every** event the owner ever made
(full rows including descriptions) and expanded each one;
`fire_due_reminders` (every minute, all accounts) did the same.
Measured fixture — 5,000 past one-offs with 500-char
descriptions + 20 in-window + 10 weekly recurring, 30-day
window: **5,030 rows loaded, 128–263 ms** for 60 occurrences.

- `list_occurrences` now SQL-prefilters to an exact superset of
  `expand_event`'s own test: a one-off can overlap only when
  `starts_at < window_end AND ends_at > window_start`; anything
  carrying a recurrence rule (even corrupt JSON, which
  `expand_event` degrades to a one-off and filters itself) is
  always loaded. Same occurrences out, byte-identical on the
  fixture: **30 rows loaded, 9–16 ms**.
- `fire_due_reminders` prefilters to rows that can still fire:
  non-empty reminder list, and either a recurrence rule or a
  one-off not yet ended. Corrupt JSON still loads and is
  filtered in Python as before, dedup/exactly-once unchanged.
  `checked_events` now counts candidate rows actually checked
  instead of the whole table (no frontend/test consumer pinned
  the old meaning).

## 4. Evidence

- New `tests/test_p45_perf_stress.py`: **4 passed** — CPU
  measured once then non-blocking (exact call sequence
  `[0.1, None, None]`), ops route + skill run off-loop wiring
  with the execution contract pinned, calendar prefilter
  boundaries (overlap-in, ends-at-start out, starts-at-end out,
  old recurring in, corrupt recurrence in/out, other owner out,
  predicate present in the emitted SQL), reminder prefilter
  (due fires once, re-tick no-op, past/reminder-less/other-owner
  rows never load, corrupt reminder JSON safe).
- Neighbours: P44 perf + calendar core + ops/channels/backups
  **30 passed** with the new file; skill system (batch 5,
  includes the approval-gated run) **20 passed**. All via
  `run_isolated_tests.py --cached-embeddings --scratch-dir
  /dev/shm/p45perf`.
- Ruff: new test, `ops_resources.py`, `ops_routes.py` clean;
  `calendar_events.py` 4 findings = base count;
  `skills_v2_routes.py` 62 → 61 (no new findings).
- No browser probe in this batch (subagent has no live
  browser): behaviour is pinned unit/DB-level; real
  desktop/phone retest is the milestone's and Abhishek's.
  Mobile latency is not claimed perfect from these numbers —
  what is proven is that two recurring stalls of the shared
  event loop (100 ms/15 s and up to 60 s per skill run) and
  one full-table calendar scan per list/minute-tick are gone.

## 5. Honest leftovers

- `fire_due_reminders` still does a dedup existence query per
  due occurrence plus `record_notification`'s own check (N+1),
  but only for occurrences actually due — normally a handful
  per tick. Batching it needs the fired-count semantics
  preserved across the savepoint race; left for a later slice.
- Recurring series that have ended (COUNT/UNTIL exhausted)
  still load on every calendar list/reminder tick — the rule
  lives in JSON, so excluding them in SQL is not portable.
  One-offs, the unbounded growth class, are fully prefiltered.
- CPU percent between polls now averages over the time since
  the previous ops call; if the Runs tab is reopened after a
  long gap, the first shown value averages that gap, then
  settles to the 15 s cadence. Honest, and labelled busy %.
- Other synchronous subprocess callers (git, ffmpeg, browser
  replay) were spot-checked: the route-facing ones already run
  in threadpools; no further event-loop stall was proven.
