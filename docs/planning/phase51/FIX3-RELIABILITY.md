# FIX3-RELIABILITY — fix-and-perfect round 3, batch RELIABILITY

Branch `fix3-rel` from HEAD `6317492b`. No new features, no push, no
API keys. Isolated probes only (tmp file DBs in `/dev/shm/f3r`,
mock provider, TEST_MODE=1). Phases stopped.

## Sweep (what was actually run)

| Area | Probe | Result |
|---|---|---|
| Corrupt rows, layer 1 | One corrupt row in each of 158 owner-scoped tables (bad timestamps + corrupt JSON), then all 288 authenticated GET list endpoints vs baseline | Baseline 0× 5xx → **112× 500**, all `ValueError: Invalid isoformat string` from ORM DateTime loads. After fix: **0× 5xx** |
| Corrupt rows, layer 3 | Same DB, then wrong-shape JSON (`["x",42]`), text in numeric/bool columns, bogus enum values (382 cells) | **12× 500** → after fix **0× 5xx** |
| Secret scrub corpus | 36 shapes × both canonical sets | **~24 leaks** (below) |
| Hostile inputs | NaN/Inf/1e308/huge-int budget, deep-nest settings, lone surrogate, null byte, 200k title, dup keys, empty/array/string bodies, huge limit/offset/search/id, traversal, form/text bodies, 10k nesting, 9 MB body | Budget/settings/nesting/bounds plain 422/413/200 as designed; **lone surrogate 500**, **huge offset 500** |
| Provider death | Empty stream, dies immediately (secret in error), garbage events, recovery turn, 3 concurrent same-chat sends | Deaths plain failed-turn, no secret leak, recovery OK, exactly one turn persisted; **empty stream silently saved a blank reply** |
| Exactly-once | 5 concurrent undo of one entry; 10 concurrent note creates; 10 concurrent budget PUTs | Undo 1× 200 + 4× plain 409, note gone once; creates/PUTs all 200, final state coherent |
| Old/corrupt DB | Garbage file at DB path; dropped table then `init_db()`; corrupt TOTP row | Garbage: raw sqlite traceback at startup (fixed: plain named error, file untouched). Dropped table: 500 until restart, `init_db()` recreates, other data intact. Corrupt TOTP row: login fail-closed `totp_required` (kept) |
| Owner scoping | Bob vs Alice note/chat/export/artifact/project GET+DELETE, providers, undo | 404s, Alice intact; provider key masked, absent from providers/doctor exports |
| SSRF/CSRF | Code audit of fetch paths (ingest pinned/no-redirect, workflow http/crawl pinned) + WS origin | Fetch paths guarded; **run-events WebSocket had no Origin check** |
| Budget fail-closed | Corrupt caps audit | Account-budget corrupt-cap drop is a pinned recorded decision (P9, `test_p9_stress`); run/workflow caps already fail closed (P50). Not overridden |
| No model/no network | Inherited FIX2 evidence + mock-death probes above | Plain states; nothing new found |

## Defects found and fixed

1. **Corrupt/legacy stored timestamps 500'd whole surfaces**
   (FIX2's recorded leftover). New `backend/tolerant_types.py`:
   `TolerantDateTime`/`TolerantDate` TypeDecorators over the plain
   impls (schema/bind format byte-identical, Alembic compare_type
   unaffected). Read side parses recoverable legacy shapes (epoch
   s/ms, date-only, `Z`, offsets, slash dates), else reads the
   epoch sentinel — never raises, never `None` into the 156 direct
   `.isoformat()` call sites, and a corrupt `expires_at` reads
   long-expired (fail closed). Wired via `Base.type_annotation_map`
   (annotation-inferred columns + future models) and import swaps
   in 36 model files; a metadata test pins zero raw
   DateTime/Date columns (291 tolerant).
2. **Text in numeric/boolean columns 500'd surfaces** (layer 3).
   `TolerantInteger`/`TolerantFloat`/`TolerantBoolean`, same
   wiring (211 columns, zero raw pinned). Numeric text parses,
   junk reads 0/0.0, stored Inf/NaN reads 0.0 (no invalid-JSON
   `Infinity` poisoning sums/bodies), boolean legacy spellings
   parse (`"false"` no longer truthy) and unrecognised junk keeps
   today's truthy reading so `totp.enabled`/`deletion_pending`/
   `used` flags fail closed, never silently downgrade.
3. **Wrong-shape stored JSON** at three sites the shape-checked
   `loads_or` precedent had missed: teaching profile (list blob),
   prompt-IDE dataset (non-dict legs), OpenAPI tool servers
   (non-dict operations in sync + catalogue serialiser). Guarded;
   only well-formed entries list.
4. **Secret-scrub gaps** (both canonical sets, parity kept):
   quoted-JSON assignments (`{"password": "…"}` — provider error
   bodies are JSON and rode through whole), short labelled values
   (`password=hunter2`, `otp=`, `pin=`), master/encryption/signing
   keys, Stripe `sk_live_`/`whsec_`, SendGrid, Google `ya29.`/
   `GOCSPX-`, npm/PyPI/Docker/Shopify/AWS-ASIA/telegram/slack- and
   discord-webhook shapes (memory-defense already knew several;
   canonical lagged), generic `Cookie:` header,
   `Authorization: Token`, signed-URL `sig`/`signature`/`auth`
   params, Azure `AccountKey`/`SharedAccessSignature`, DSN
   userinfo, truncated PEM body, seed phrases; short Bearer leaked
   via `response_events` only (parity break). Patterns are
   lookbehind-anchored and prefix-bounded after a measured
   backtracking blow-up on 100k-char text (0.59 s → 0.10 s per
   scrub; ordinary text/hashes/model ids unchanged, pinned).
   Gateway/Anthropic/Gemini error bodies now redact at `body()`
   (defence in depth), undo journal knows the new key names and
   scrubs embedded labelled credentials in strings, and the
   approval-tray scrubber no longer re-redacts the canonical
   marker into a different spelling.
5. **Lone-surrogate JSON string 500** (`"\ud800"` parses, then
   cannot encode for SQLite) and **huge numeric input 500**
   (`offset=10**23` overflowed SQLite INTEGER): body-limit
   middleware maps `UnicodeEncodeError`/`OverflowError` to plain
   422 (RecursionError precedent), `PaginationParams` clamps
   offset above as well as below and survives float inf/NaN.
   Recovery without restart verified (next write succeeds).
6. **Empty/incomplete provider stream saved a blank reply.** A
   stream ending with no message-end event, no error, and nothing
   visible is now a plain failed turn ("connection ended before
   any reply arrived; your message is kept"); partial text is kept
   and marked truncated in the saved text + `stream_truncated`
   flag instead of posing as a finished reply.
7. **Run-events WebSocket Origin check.** Cookie-authenticated
   socket accepted any origin (same-site CSWSH read of run
   events); browser handshakes must now name this host, token
   clients without Origin unchanged.
8. **Garbage DB file startup** now fails with a plain named error
   (file, "nothing was changed", restore/move-aside recovery)
   instead of a raw sqlite traceback; credentials stripped from
   the label. The file is never auto-moved/overwritten.

## Tests

- New `tests/test_fix3_reliability.py`: 41 tests (parse recovery,
  metadata zero-raw pins ×2, corrupt-row lists, corrupt expiry
  fail-closed, 26 secret shapes × both sets, ordinary-text
  preservation, gateway bodies, undo scrub, WS origin, numeric/
  bool parsing, wrong-shape JSON, surrogate/huge-offset 422 +
  recovery, pagination clamp, empty-stream failed turn, garbage
  DB message). All pass.
- Affected existing subsets: fix2 reliability, security redaction,
  phase0 contracts, alembic chain, refusal classification, undo
  journal, budgets, gateway, openapi tools, prompt-IDE — 145
  passed + 1 failure in redaction parity caused by defect 4's
  label-keeping (fixed in approval scrubber, re-run green);
  stab6 + learn + chat behaviour 53 passed + 1 failure
  (`test_other_accounts_memories_never_reach_the_provider`,
  embedding download blocked in isolated fixture) verified
  failing identically on pristine HEAD `6317492b` — pre-existing
  environment failure, not this batch.
- Probes re-run after fixes: corrupt sweep 112→0 and 12→0 5xx,
  empty stream now failed-turn with no blank message.

## Remaining / honest limits

- Blob bytes stored in TEXT columns, and corrupt rows in
  detail-only (non-list) endpoints beyond the swept list surface,
  were not exhaustively probed.
- Corrupt TOTP credentials lock the owner out fail-closed by
  design; recovery is the recovery-code path or DB repair.
- Readonly-DB behaviour could not be probed (root ignores chmod).
- Account-budget corrupt caps keep the pinned P9 sanitize
  semantics; changing that is a product decision, not a fix.
- Full suite not run; affected subsets + probes only.
  Counts unchanged 729/4/0, no new routes/tools/settings.
