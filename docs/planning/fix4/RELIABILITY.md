# FIX4-RELIABILITY — fix-and-perfect round 4, batch RELIABILITY

Branch `fix4-rel` from HEAD `7ac47928`. No new features, no push, no
API keys. Isolated probes only (tmp file DBs in `/dev/shm/f4rel`,
mock provider, TEST_MODE=1). Phases stopped.

## Sweep (what was actually run)

| Area | Probe | Result |
|---|---|---|
| Blob bytes in TEXT | Blob `X'FFFE410042'` in every text column of quick_notes/projects/goals/chats, then list/detail/export | **500 on every surface** (bytes into JSON; CAST decode error in chat detail). After fix: **200 everywhere**, damaged text shown with replacement chars |
| Budget cap corruption | Text/negative/Inf scalar hard caps, corrupt per-provider JSON, junk scoped cap, corrupt `unknown_price`, then preflight a paid model | **All `allowed:true`** — corrupt cap read as "no cap", `has_caps:false`. After fix: all refused `corrupt_cap`, local-free allowed, re-save heals |
| Disk-full | `PRAGMA max_page_count` cap, then save 200 KB notes | **Generic 500**, no hint saved/not. After fix: **507 plain** "disk is full… nothing was saved… typed text still in the box", reads still 200 |
| Read-only DB | Reopen DB `mode=ro`, login | **Generic 500**. After fix: **503 plain** read-only recovery. `init_db()` on ro DB: ok (no writes needed) |
| Locked DB | `BEGIN EXCLUSIVE` held, then write | 30.6 s hang (busy timeout) then **generic 500**; reads fine (WAL); after release writes recover. After fix: same wait, then **503 plain** busy/retry (timeout kept deliberately — see Remaining) |
| Concurrent writes | 20 concurrent note creates; 8 concurrent same-username registrations | Notes 20× 201. Register: 1× 201 + **7× 500** unique race. After fix: 201 + plain 409/403, no 5xx |
| Exactly-once replay | Agent run same idempotency key ×3 sequential + ×5 concurrent | Already correct: 1 run + deduplicated replays naming original run; 2 run rows total. No change |
| Old-DB upgrade | Dropped newer columns (`chats.summary`, `messages.feedback`, `users.created_at`), dropped `undo_journal`, pre-pool single-PK `provider_keys` with a key row → `init_db()` | Already correct: columns/tables recreated, data + encrypted key bytes intact, key enabled. No change |
| Corrupt settings types | Wrong-typed settings blob (theme=123, fontSize="huge", …) | Already correct: migration resets bad keys, drops unknown, surfaces 200. No change |
| No model / no network | `/api/models`, `/api/providers`, ingest of unresolvable host | Plain states (mock model listed in test mode; providers `[]`; ingest 422 plain). Provider error wording was the gap (below) |
| Provider death/401/timeout | `normalize_error` corpus: 401, 429+Retry-After, 404, 400, 500, ReadTimeout, ConnectError | 401/429/quota already plain. **Timeout/network/404/500/400 surfaced raw text** ("timed out", "Name or service not known"). After fix: plain recovery for every category, secret absent |

## Defects found and fixed

1. **Blob bytes in TEXT/VARCHAR 500'd whole surfaces** (FIX3's
   recorded leftover). `TolerantString`/`TolerantText` TypeDecorators
   over the plain impls (schema/bind byte-identical): bytes decode
   UTF-8 with replacement, stray numbers read as text. Wired via
   `Base.type_annotation_map` (`str`) + import swaps in 61 files;
   metadata census 769 String + 468 Text tolerant, **zero raw**
   pinned. `LargeBinary` untouched (bytes are the real data there).
   The CAST(... AS VARCHAR) path decodes inside sqlite3 before any
   type processor, so the connection also gets a tolerant
   `text_factory` (replacement decode; blob-typed values unaffected).
2. **Account-budget corruption failed open.** Display sanitising
   (P9: valid caps kept) is unchanged, but corrupt hard/scoped caps
   and corrupt `unknown_price` are now named in `corrupt_caps` and
   preflight **refuses anything that could spend** with a plain
   message (re-save in Settings → Usage → Budgets heals; known-free
   local calls still work so the no-money fallback is never
   bricked). Corrupt soft cap only warns. Unreadable ledger spend
   (text/blob/negative `estimated_cost_usd`, which SQLite `SUM`
   undercounts) also fails closed when a hard cap exists. Legacy
   NULL `unknown_price` is never-set, not corruption. Read-failure
   fail-open (D-P73-7, broken ledger must not brick) is unchanged —
   corruption is a successfully read policy, a different class.
3. **Storage failures were generic 500s.** Global handlers:
   `OperationalError` → plain 507 disk-full / 503 read-only, locked,
   damaged, unable-to-open, missing-table/column (restart finishes
   upgrade), each saying whether it saved and what to do, no raw
   SQL/paths; `IntegrityError` → plain 409 (unique races);
   `OSError` ENOSPC/EDQUOT → 507, EROFS → 503, other OSErrors
   re-raise into the generic 500 path so real bugs stay loud.
   `init_db()` startup gets the same plain named recovery for the
   non-corruption storage classes (file never auto-moved).
   `/health` no longer echoes the raw DB exception (unauthenticated
   endpoint; path/URL leak) — plain `"error"`, detail in logs.
   507 added to the error-code map (`insufficient_storage`).
4. **Provider errors surfaced raw OS/provider text** for timeout,
   network, model-not-found, provider-unavailable, context-length,
   content-filter, stream and invalid-request categories. All now
   plain recovery wording ("could not reach the provider — check
   your internet connection, or use a local model. Your message is
   kept."). Network phrases narrowed so Sangam's own plain
   empty-stream wording and RemoteProtocolError retryability keep
   their exact behaviour (both pinned by existing tests).

## Tests

- New `tests/test_fix4_reliability.py`: 16 tests (stored-text parse,
  metadata zero-raw pin, blob list/detail/export 200, corrupt-cap
  naming + valid-cap keeping, 5 corruption shapes refusing paid +
  local allowed + re-save heals, soft-only warns, corrupt ledger
  spend refuses, plain-db-error classes, disk-full 507 + reads ok,
  concurrent register no-500, init_db disk-full plain error,
  provider plain messages + secret absent). All pass.
- Affected existing subsets: fix3+fix2 reliability, budgets
  (p7_3), phase0 contracts — 89 passed + 1 failure (empty-stream
  wording rewritten by the new network branch; fixed by narrowing,
  re-run green). p9 stress + empty-stream 28 passed. Providers +
  security redaction + chat export 92 passed + 1 subfailure
  (RemoteProtocolError retryability; fixed with disconnect
  phrases, re-run green). Alembic chain green.
- Probes re-run after fixes: blob 500→200 all surfaces, budget
  allowed→refused all shapes, disk-full 500→507 plain, read-only
  login 500→503 plain, register race 7×500→409/403 plain,
  provider timeout/network plain.
- One self-caught seam bug during the batch: the stored-text parser
  initially shadowed the datetime `_parse_text` (every surface
  500'd in probe re-run; renamed, probes green after).

## Remaining / honest limits

- Locked-write wait is still the 30 s SQLite busy timeout before
  the plain 503. Shortening it trades weak-laptop concurrent-write
  queueing for faster failure; left as a coordinator/owner call.
- `/health` still reports `"connected"` on a full/read-only disk
  (SELECT 1 succeeds); the save path now tells the truth plainly.
- Corrupt rows in detail-only endpoints beyond the probed surfaces,
  and raw `text()` queries selecting text columns without CAST
  (bytes could still reach a caller there), were not exhaustively
  swept; ORM + CAST paths are covered.
- Budget read-failure (DB error during preflight) still fails open
  per recorded D-P73-7; only corrupt-but-readable caps fail closed.
- Full suite not run; affected subsets + probes only.
  Counts unchanged 729/4/0, no new routes/tools/settings.
