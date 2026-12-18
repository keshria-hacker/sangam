# FIX5-REL — fix-and-perfect round 5, reliability hunt (2026-12-18)

Phases STOPPED. No new features/tools/functions/settings, counts
729/4/0, no push, no packaging, flagged items untouched, language
expansion held, no API keys. Branch `fix5-rel` from `9dd53e38`,
worktree `~/workspace/sangam-fix5-rel`. Every defect reproduced
failing-first in `tests/test_fix5_reliability.py` (11 of 12 initial
tests failed before the fixes; the night queue race needed a
deterministic two-session interleave to reproduce).

## Defects fixed

1. **Provider hang had no route-level idle cap.** Heartbeat (15 s)
   and Stop existed, but a silently hung provider (dead socket,
   wedged local model, fallback chain that never answers) streamed
   heartbeats forever, holding the generation slot and the user's
   wait unbounded. `_with_idle_heartbeat` now takes an idle cap
   (`PROVIDER_IDLE_TIMEOUT_SECONDS = 300`, above provider per-read
   timeouts 60–120 s, the default 120 s approval wait, tool
   execution between events, and a cold local-model load; the clock
   resets on every real event, so slow-but-alive is never cut).
   Both streaming routes (main chat + temporary chat) carry it.
   On cap: the provider is closed, a plain status says the model
   stopped sending, partial text is kept through the existing
   truncated-reply persistence with plain wording in the saved
   text; nothing-at-all becomes a plain failed turn ("send it
   again, or pick another model"), draft/failed-turn design intact.
2. **Night cap race across sessions.** Queueing was count-then-insert
   with no lock; running relied on a per-process asyncio lock.
   Two sessions/processes sharing one database could both read
   "under cap" (uncommitted rows are invisible) and both
   queue/claim past the per-night item/budget caps. Both paths now
   take an atomic DB reserve (no-op UPDATE of the owner's row,
   the `record_turn_failure` precedent) before dedupe/count and
   before cap-check/claim, held until the caller's prompt commit /
   the claim commit. Caps are re-read past the session identity
   map after the wait, so a cap lowered meanwhile applies.
3. **Telling retention was unbounded.** Acknowledged rows were kept
   forever (dedupe-forever), so the table and every scan grew
   without bound. `prune_tellings` runs on every `collect_sources`
   (even when telling is switched off): acknowledged rows prune
   after 90 days (corrupt no-ack-stamp rows age by update/create
   stamp) and beyond 5,000 per user (oldest first); stale pending
   *info* prunes after 90 days. Pending needs-you/urgent are never
   pruned unseen. Honest boundary, stated in code: pruning ends
   dedupe-forever after 90 days — a still-live source (overdue
   reminder, crossed budget cap) may be told once more; the 7-day
   notification backfill cannot resurrect a 90-day-old telling.
   `collect_sources` counts now include `pruned`.
4. **Locked write hung 30 s before the plain 503.** The plain
   wording existed (FIX4-REL) but only after SQLite's 30 s busy
   timeout. Busy wait is now bounded at 8 s
   (`SQLITE_BUSY_TIMEOUT_SECONDS`, connect arg + `PRAGMA
   busy_timeout` on every pooled connection) — still rides out
   legitimate short write transactions (chat persistence, cap
   reserves), fails sooner/safer when another process truly holds
   the database, nothing half-saved (whole transaction rolls
   back). The locked/busy 503 now carries `Retry-After: 5`.
5. **allow_always per-tool semantics.** Three holes:
   (a) chat read the stored choice only for gated tools, so
   `deny_always`/`ask` on a non-gated tool was silently ignored in
   chat (the code-agent path honoured it) — "never" did not mean
   never. The choice is now read for every tool: deny always
   denies, explicit ask gates, allow skips.
   (b) `allow_always` on `set_setting` also covered sensitive keys
   (LAN reach, privacy, spend cap, approval rules) — that grant
   was for ordinary settings. Sensitive keys still ask every time.
   (c) duplicate `ToolPermission` rows (concurrent upserts, no
   unique constraint) resolved by whichever row came first, so a
   duplicate allow could shadow a deny. Resolution is now
   safest-first (deny > ask > allow, junk grants nothing) in both
   enforcement (`load_tool_choice`) and the permissions list;
   both writers (PUT choice, approve-always) take the atomic
   reserve and collapse duplicates, healing the
   one-row-per-(user, tool) contract on the next write.
6. **Unbounded lock dicts (deeper hunt).** Night cap locks grew one
   entry per (user, night) forever; same pattern in artifact KV
   (per artifact ever touched) and the tool executor (per file
   path ever mutated). Idle locks are now forgotten on release
   (waiter-checked; fetch+acquire has no await between, so no
   holder-to-be is orphaned).

## Verified already correct (deeper hunt, no change)

- Telling `tell()` dedupe race: IntegrityError → winner returned.
- Night dedupe-key race: same precedent (FIX4-JARVIS).
- Chat generation slot: released in the guarded generator's
  finally on error/disconnect/idle-cap break.
- Corrupt night prefs fail closed (FIX4-JARVIS); corrupt telling
  ack stamps now age out via retention instead of living forever.

## Tests

- `tests/test_fix5_reliability.py`: 14 tests (idle cap ends +
  closes provider, resets on events, both routes carry it +
  partial kept; night queue cap atomic across two sessions,
  run reserve + lock pruning pins; telling retention bounded/
  honest/owner-scoped/urgent-safe; busy timeout bounded + plain
  + Retry-After, locked write fails in ~8 s not 30 s; chat stored
  deny/ask honoured for non-gated tools, sensitive setting still
  asks under allow_always, duplicate rows deny-wins; artifact-KV
  and executor lock dicts drain to zero).
- Neighbours green: fix4 chat/voice + p47 telling + p48 night +
  permission matrix (62 passed with the new file; one timing-flaky
  idle-reset test widened after a loaded-VM failure — margins, not
  behaviour — then green), fix5 + fix4 reliability 31 passed,
  fix4 jarvis + shared executor guards + artifact KV 30 passed.
  Isolated runner, scratch `/dev/shm/f5rel`. One combined run hit
  the outer 500 s timeout under parallel-agent VM load at 55 dots
  with no failures; split re-runs above are the evidence.

## Honest remaining

- Idle cap is a fixed 300 s: a user who raised the chat approval
  timeout far above the 120 s default (env, up to 3600 s) and
  waits >5 min to approve will see the reply ended with the plain
  stopped-sending note instead of the approval completing. Partial
  text is kept; nothing executes unapproved.
- A fallback chain legitimately silent >300 s across attempts is
  ended the same way (plain words, partial kept, retry) rather
  than waited out.
- Night reserve serialises per user (not per night) for the short
  queue/claim transaction; a caller that delays its commit after
  `queue_item` would hold other writers for the busy window. Both
  real callers commit immediately.
- Telling digest still loads all pending rows; pending
  needs-you/urgent growth is bounded only by the user answering.
  Retention bounds acknowledged/info, by design never unseen
  needs-you/urgent.
- `ToolPermission` still has no DB unique constraint (no migration
  in a fix round); reserve + collapse + safest-first resolution
  make duplicates harmless and self-healing.
- Busy timeout 8 s: a legitimate write transaction holding the
  lock longer (very large import on a weak disk) can now 503
  plainly where 30 s would have ridden it out. Nothing is
  half-saved; retry is safe and worded.
- Owner laptop/phone retest pending; no zero-defect claim.
