# P14-STRESS — global request-body cap + stress/edge hunt (Phase 14)

Branch `p14-stress`, base `0f97c889`. Counts unchanged: 729/4/0.
No push, language held, flagged decisions untouched.

## Method

Closed the recorded P12/P13 leftover (global request-body cap for
ordinary JSON routes) after inventorying every legitimate large
payload surface, then re-probed unseen edges around it: credential
scrubbing of URL-borne tokens, provider stream buffering, and
corrupt (deeply nested) JSON. Failing-first:
`tests/test_p14_stress.py` — all 12 unit tests failed pre-fix
(middleware absent, share token unredacted, uvicorn loggers
unfiltered, unbounded `aiter_lines`), 14 pass post-fix including
2 real-app wiring tests.

## Findings fixed

### P1 — unbounded buffering / credential leak

- **Global request-body cap** (`middleware/body_limit.py`, pure
  ASGI, innermost so logging/request-id/security headers wrap its
  413s). Three recorded tiers, none unlimited:
  - *Ordinary* 8 MiB — settings, notes, prompts, calendar import
    (own cap 6 MB raw) and every other route; largest ordinary
    fields are 2M-character texts.
  - *Large* 40 MiB floor — recorded exemptions whose legitimate
    payloads exceed ordinary: project/chat/package/bundle/memory/
    agent/team/eval-corpus imports (32 MiB snapshots), chat +
    compare (200×100k messages, inline parts), OpenAI/Anthropic/
    Gemini/Ollama gateway surfaces (base64 image parts), artifact
    + poster content (deck/sheet/inline-image JSON), media import
    + image editing (base64), connector/skill import. Grows with
    `MAX_UPLOAD_SIZE_MB` (inline base64 ≈ 4/3 of upload size).
  - *Multipart uploads* `MAX_UPLOAD_SIZE_MB` + 1 MiB overhead —
    matches the handlers' file cap, bounds Starlette's disk
    spooling which previously ran unbounded before any check.
  Declared `Content-Length` over tier → plain-language 413
  ("That request is too large (over N MiB)…", envelope code
  `payload_too_large`) before the handler runs; chunked bodies
  counted while streaming and refused at the tier; malformed or
  conflicting `Content-Length` → 400 fail-closed. The `/api/v1`
  alias mount gets the same tiers; `/api/chats/...` ordinary
  routes are not swallowed by the Ollama `/api/chat` exemption.
- **Share-link tokens leaked into request logs**: note/agent
  share tokens ride in the URL path (`/notes/shared/<token>`),
  and no redaction pattern matched a bare token there — the
  INFO request log carried a live credential. Both canonical
  pattern sets (`response_events`, `contracts`, parity-pinned)
  now redact `/shared/<16+ chars>` keeping the route; short ids
  survive.
- **Uvicorn access log bypassed redaction**: uvicorn's loggers
  don't propagate to root, so its access line (full request line,
  query included — webhook/download `?token=`) was never
  filtered. `install_redacting_filter` now attaches to
  `uvicorn`/`uvicorn.access`/`uvicorn.error` explicitly.

### P2 — provider failure modes / corrupt data

- **Provider stream lines buffered unbounded**: the P6-C SSE
  frame cap ran only after `aiter_lines()` had buffered a whole
  line; one endless line grew memory without bound. New
  `iter_bounded_lines` (bounded byte chunks, partial-line check)
  now backs `iter_json_sse` and the Ollama + NVIDIA NDJSON/SSE
  loops; over-cap raises the same honest RuntimeError. CRLF,
  split-across-chunks, final unterminated line, and `[DONE]`
  semantics preserved (tested).
- **Deeply nested JSON 500'd**: ~20k-deep nesting RecursionErrors
  inside Starlette/FastAPI body parsing (and the raw-body webhook
  / MCP routes) into the generic 500. The body-cap middleware
  converts a pre-response RecursionError into an honest 422
  ("nested too deeply"); a response already streaming is never
  reframed.

Verified already-good (spot checks, not changed): request logging
records path only (no query); `?token=` shapes already matched the
generic credential-assignment redaction once a filter reaches the
logger; chat-share tokens already travel in hash + POST body, not
the path; provider media replies already byte-capped.

## Decisions (delegated, recorded here + CODEX + CHANGELOG)

- Tier sizes: ordinary 8 MiB / large 40 MiB floor / multipart =
  upload cap + overhead. Legitimate-maximum payloads inventoried
  per surface (above) sit inside their tier; anything larger was
  already refused downstream or unbounded-by-oversight.
- Chunked refusal mid-stream: JSON handlers read the whole body
  before acting, so no partial side effects; a handler that had
  already started its response keeps it (cap re-raises).
- Pre-response RecursionError is treated as corrupt input (422),
  not a server fault.

## Evidence

- `tests/test_p14_stress.py`: **14 passed** (12 failing-first unit
  + 2 real-app: oversize ordinary route 413 with envelope,
  same-size large-tier import not 413, nested webhook JSON 422).
- Neighbours isolated, **110 passed**: p6c stress + security
  redaction + p13 stress 48; p12 stress + gateway (p7-4) 38;
  export/import cluster 24. (First combined run hit /dev/shm
  disk-full under parallel batches — 13 failures all
  `database or disk is full`, plus 4 genuine p6c failures from
  its fake response using the old unbounded `aiter_lines`
  interface, updated to bounded `aiter_bytes`; every file then
  re-run green in smaller groups.)
- Ruff clean on new files (`body_limit.py`, `test_p14_stress.py`);
  no new findings claimed for pre-existing backend files.
  Counts verified 729 Implemented / 4 Partially / 0 Not from
  FEATURE_TRACEABILITY.json (733 rows).

## Honest leftovers

- DNS-rebinding TOCTOU (carried from P13) still open.
- Abandoned-thread regex fallback (carried) unchanged.
- A provider streaming endless *small* frames is bounded by
  stream timeouts, not a total-bytes cap; reply accumulation
  upstream is unchanged.
- Artifact/note content fields remain individually unbounded
  inside their body tier (40/8 MiB) — bounded, not per-field.
- No browser probe (subagent has no live browser); milestone
  sweep should confirm a maximum-size upload and a project
  import still succeed end-to-end.
