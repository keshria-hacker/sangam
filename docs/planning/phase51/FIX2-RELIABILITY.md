# FIX2-RELIABILITY — fix-and-perfect round 2, batch D

Branch `fix2-rel` from HEAD `58997da3`. No new features, no push, no
API keys. Isolated probes only (in-memory / tmp file DBs, mock
provider where a model was needed, TEST_MODE=1).

## Sweep (what was actually run)

| Area | Probe | Result |
|---|---|---|
| Unauthenticated routes | All 2,716 OpenAPI ops (incl. `/api/v1` dup), junk path ids | 0× 5xx; 2,672× 401, rest 200/404/422 plain |
| Malformed inputs (auth) | 1,367 ops, wrong-typed body fields from OpenAPI schemas + junk query (`limit=-5&offset=-99&page=0`) | **2× 500** (defect 1); 2× 502 web-search + 2× 503 Ollama-absent, both plain upstream words |
| CSRF | Cookie session POST without header / wrong header / cross-origin | 403 plain, all three |
| Owner scoping | Seeded 2nd user vs Alice chat GET/DELETE/export/PATCH | 404 all; Alice intact |
| SSRF | `POST /api/knowledge/ingest-url` × 11 (loopback, ::1, 0.0.0.0, 169.254.169.254, decimal/hex IP, file://, localhost, v4-mapped v6, CGNAT, RFC1918) | 422 plain, all |
| Corrupt settings | `settings_json="{corrupt!!"` then all 517 GET ops; also list/deep-nest/wrong-type blobs | 0× 500 (only plain 503 Ollama); `GET /api/user/settings` → `settings:{}` |
| Corrupt DB rows | Chat/message with bad timestamps + corrupt JSON columns | **detail/export 500** (defect 3); list already OK (P39) |
| Upgraded old DB | Minimal old users/chats/messages schema + data → `init_db()` | Opens, data intact, 187 tables, `/api/auth/status` 200 |
| No model / no provider | Fresh install, no keys, no Ollama | `/api/models` `[]`; create chat → plain 400 "Model is required"; Ollama routes plain 503 |
| Provider death mid-stream | Mock provider yields partial text then raises (secret in error) | Partial shown live, plain scrubbed error event, `failed_turn` recorded, secret absent from body/logs, next turn recovers. User/partial not persisted (draft + failed-turn design) |
| Exactly-once duplicates | Same idempotency key sequential + 5 concurrent (file DB) | Sequential: same chat. Concurrent: 1 winner + 4 plain 409. (In-memory StaticPool probe showed duplicates — test-only pool, not the file-DB product path; recorded, not fixed) |
| Secret scrub | `redact_secrets` / `redact_error_message` shape corpus | **5 gaps** (defect 2) |
| Weak laptop | `limit=999999`, huge offset, body-limit middleware present | Limit clamps 200; no unbounded list found. Slow junk-input endpoints noted: `POST /api/review/commit-history` 17.4s, `GET /api/knowledge/graph/check` 22.8s (perf batch territory) |
| Draft/data never lost | Failed turn + duplicate + corrupt rows above | No silent loss found beyond the by-design failed-turn behaviour |

## Defects found and fixed

1. **Negative offset → 500.** `GET /api/artifacts?offset=-99`,
   `GET /api/runs?offset=-1`: routes construct `PaginationParams`
   in-handler; `limit` clamped but `offset` raised an uncaught
   pydantic `ValidationError`. Fix: offset clamps to ≥0 like limit
   (`contracts.PaginationParams`), plus a global pydantic
   `ValidationError` → plain 422 envelope handler in `main.py` so
   the whole class (any handler-built model from user input) can
   never 500 again. Pinned test updated
   (`test_pagination_rejects_negative_offset` →
   `test_pagination_clamps_negative_offset`, rationale in test).
2. **Secret-scrub gaps** (both canonical pattern sets, parity kept):
   `Authorization: Basic …`, `sangam_session=`/`sangam_csrf=`/
   `session_id=` cookies, URL userinfo password
   (`https://user:pass@host`), `secret_key=…`, and the PEM body
   (only the header line was redacted). Ordinary text unchanged.
3. **Corrupt/legacy chat timestamps → 500 on open/export.**
   `list_chats` was fixed in P39; `get_chat`/`export_chat` still
   loaded the ORM entity, so a chat that listed fine died on open.
   Fix: tolerant explicit-column load (`_load_chat_tolerant`,
   `_message_from_row`, timestamps cast to text + `_legacy_datetime`)
   for detail, markdown/txt/pdf export, and the JSON export stream;
   `transcript.serialise_transcript_message` parses text stamps,
   unparseable → null, never a mid-export crash.

## Tests

- New `tests/test_fix2_reliability.py`: 21 tests (pagination clamp,
  negative-offset lists, ValidationError handler, 6 secret shapes ×
  both modules, corrupt-timestamp chat open + 3 export formats,
  unauth 401, CSRF 403, SSRF ×6, owner 404 + exactly-once,
  corrupt settings). All pass.
- Affected existing: `test_security_redaction`, `test_chat_export`,
  `test_phase0_contracts`, `test_stab5_chat_pagination`,
  `test_legacy_exports_owner_fields` — pass (1 pinned test updated,
  see defect 1).
- Probes re-run after fix: corrupt-row probe all 200 (was 5× 500).

## Remaining / honest limits

- Other tables' corrupt timestamps can still 500 their ORM loads;
  only the chat heart path (detail/export/list) is tolerant now. A
  global tolerant DateTime type was judged too invasive for this
  batch (Alembic/shape risk across ~188 tables).
- In-memory-DB (StaticPool) concurrent idempotency duplicates:
  test-only configuration; file-DB product path is exactly-once.
- Slow junk-input endpoints above (17–23s) left to the perf batch.
- No-model chat creation stays a plain 400 by design; non-AI
  surfaces were not blocked in the sweep.
- Full suite not run in this batch; affected subsets + probes only.
  Counts unchanged 729/4/0, no new routes/tools/settings.
