# FIX4-SEC — security white-box sweep (round 4)

Phases stopped, no new features, fix only. Base `7ac47928`,
branch `fix4-sec`, worktree `~/workspace/sangam-fix4-sec`.
Counts unchanged 729/4/0. No push. No real credentials used;
every secret in probes/tests is synthetic.

## Method

- Route inventory from the OpenAPI document (2,374 paths) +
  public-router enumeration: the only unauthenticated surfaces are
  auth entry points, pairing request/claim, shared chat/note
  snapshots, published page/embed, workflow + run-trigger
  webhooks, artifact signed download, OpenSearch, health, docs.
  Each public handler's own credential check was read.
- Live isolated probe (scratch `/dev/shm/f4sec`, own DB): register,
  CSRF variants (session-only cookie, fake PAT header, public-prefix
  and encoded-dotdot tricks, double slash, trailing slash, v1
  alias), unauthenticated path variants, malformed JSON (NaN,
  Infinity, duplicate keys, 500-deep nesting, 5,000-digit int,
  NUL byte, invalid UTF-8), login timing.
- Static sweeps: `db.get(...)` owner-check heuristic over
  `api_routes` (220 sites, 15 flagged, each read), subprocess/eval/
  pickle/yaml, zip extraction, XML parsers, CSV writers, outbound
  fetchers (SSRF), secret-scrub pattern sets against synthetic
  shapes, rate-limit keying/store bounds.

## Defects fixed

1. **CSRF skipped when the CSRF cookie was absent.** `verify_csrf`
   keyed on the CSRF cookie, not the ambient session cookie: a
   session cookie whose CSRF cookie was cleared/expired/tossed
   away authenticated state-changing requests with no double-submit
   check (verified live: 201). Now fails closed 403.
2. **CSRF skipped by a fake PAT header next to a session cookie.**
   `x-api-key: sg_pat_...` exempted the request, but ordinary
   `/api` routes ignore `x-api-key` and authenticate by the session
   cookie — any value with the prefix bypassed CSRF (verified
   live: 201). The exemption now applies only with no session
   cookie. (Bearer PAT was already safe: auth switches to the PAT
   and scope/validity are enforced.)
3. **Login username-enumeration timing oracle.** Unknown user
   returned in ~85 ms, wrong password ~883 ms (scrypt), behind the
   vague message. Unknown-user path now burns the same scrypt.
4. **Rate-limit tiers bypassed via the `/api/v1` alias.**
   `ENDPOINT_LIMITS` keyed on the literal path, so login
   (5/min), forgot-password (3/hour), reset, register, chat-stream,
   files and skills-execute tiers fell back to 60/min under
   `/api/v1/...`. Paths are canonicalised before lookup and
   bucket-keying, so both spellings share one tier and one bucket.
5. **No global rate brake; unbounded limiter memory.** Per-path
   buckets meant varying the path minted a fresh 60/min bucket
   (unbounded hammering), and `MemoryStore` buckets were only
   pruned when their own key returned (5,000 distinct paths =
   5,000 buckets, verified). Added a generous global per-IP API
   ceiling (600/min, API paths only) and a bounded store sweep
   (expired first, then oldest non-security; login/pairing failure
   counters are never evicted early, so flooding cannot reset a
   lockout).
6. **Redis limiter lockout never expired under hammering.**
   `check_limit` added every attempt before counting, so refused
   hits refreshed the sliding window (MemoryStore never appended
   refused hits — the stores disagreed); same-instant hits also
   collided on the `str(now)` member and undercounted. Refused
   hits are removed again; members are unique.
7. **Secret scrub missed Sangam's own tokens and several shapes**
   (both canonical sets, parity kept): bare `sg_pat_` / `sg_page_`
   / `sg_embed_` values, `AWS_SECRET_ACCESS_KEY=` /
   `aws_secret_access_key`, Azure `SharedAccessKey=`, `Pwd=`,
   empty-user DSN passwords (`redis://:pass@host`), PGP
   `PRIVATE KEY BLOCK`, and `r8_` / `xai-` / `pplx-` vendor
   prefixes. A PAT in a log line, error body or export stayed live.
8. **Workflow webhook token stored in plaintext.** The run-trigger
   sibling already stored only a hash; a DB/backup leak handed out
   a live trigger for every workflow. New tokens store SHA-256
   (64-char hex fits the existing `String(64)` column, no schema
   change); the raw token is shown once at create. Legacy
   plaintext rows still verify and are upgraded to the hash on
   first successful use.
9. **Notebook note source dereferenced without owner check.** The
   file/chat branches check visibility; the note branch read any
   note id a source row pointed at. Owner check added on
   dereference and on source creation.
10. **Budget usage CSV formula injection.** Provider/model/error
    cells starting with `= + - @` (or tab/CR then one) would
    execute as spreadsheet formulas. Neutralised with the
    `document_export._num` precedent.
11. **draw.io import lacked the ENTITY refusal** its sibling
    `diagram_import` already had; added for parity instead of
    relying only on expat's amplification limit.
12. **Media-fetch pinning proxy died on out-of-range CONNECT
    ports** (`OverflowError` outside its except tuple, handler
    thread killed without a clean refusal) and accepted
    userinfo-shaped authorities. Both now get a clean 400.

## Verified clean (no change)

- Unauthenticated variants: `//api`, `/api//`, encoded letters,
  uppercase, trailing slash, `%2f..%2f`, public-prefix dotdot —
  401/404/SPA only, no auth bypass; GET logout does not exist.
- Malformed JSON: NaN/Infinity/deep-nesting/wrong-shape → plain
  422; huge int / invalid UTF-8 → 400; no 5xx in the probe set.
  (Duplicate keys last-wins and NUL bytes in text are accepted —
  standard JSON/SQLite behaviour, noted not changed.)
- SSRF: `ingest_url` resolve+pin (literal/resolved private,
  CGNAT, mapped/NAT64/6to4 forms rejected, redirects never
  followed, credentials/backslash/control chars refused);
  CalDAV href origin pinning + use-time revalidation; media-fetch
  proxy revalidates every CONNECT/redirect; owner-configured
  notify/gotify/webhook destinations are deliberate LAN features.
- Path traversal: frontend static (resolve + relative_to),
  upload originals, security downloads/screenshots, package zip
  (member count/size/slip guards), Office zip bombs (central-
  directory budget). Upload caps: body-limit tiers + per-handler
  `read(cap+1)`; image pixel caps present.
- Public surfaces: shared chat/note/page/embed (hashed or
  HMAC-bound tokens, uniform invalid answers, origin allowlist +
  caps on embed), pairing (failure-only limits, burn limit,
  approval binds to requester), run-trigger webhook (hashed
  token, 404-no-leak), PAT scopes (account-security/session-only
  mutations blocked, read scope cannot spend), TOTP replay
  counter + one-time recovery codes, WS Origin check.
- SQL: no string-built queries with user input found (PRAGMA/DDL
  identifiers are internal constants).

## Remaining (honest)

- Workflow `webhook_secret` (HMAC) and agent `share_token` are
  still plaintext at rest: encrypting/widening needs a schema
  change (`String(64)` / `VARCHAR(48)`) + migration + shape-pin
  updates — coordinator decision, not done here. The agent
  shared-card route also sits on the protected router, so its
  "public" docstring overstates reachability (auth required;
  availability inconsistency, not a leak).
- `/docs` + `/openapi.json` + `/health` are unauthenticated
  (LAN gate still darkens non-loopback unless LAN mode is on;
  with LAN on, any LAN device can read the API schema and health
  detail). Recorded behaviour; changing it is a product call.
- Bare Fernet keys, `?key=` query values, `sshpass -p` /
  `mysql -p` shapes are not scrubbed (generic-key redaction was
  deliberately narrowed in FIX3 so `key=theme` survives).
- Redis limiter path is unit-reasoned, not live-tested (no Redis
  in this environment); the in-memory fallback is tested.
- Full-suite run not claimed; affected subsets only (below).

## Tests

- New `tests/test_fix4_security.py`: 24 tests (CSRF ×4, rate
  canonical/alias-bucket/memory-bound, scrub shapes ×12 +
  ordinary-text keep, webhook token hash/legacy, notebook owner,
  CSV formula, drawio ENTITY, media proxy port/userinfo).
- Affected subsets (isolated scratch `/dev/shm/f4sec`):
  `test_fix4_security` + `test_security_redaction` +
  `test_ratelimit_redis` 42 passed; `test_auth` 88 passed;
  `test_phase3_workflows` + p31 webhook-redelivery 8 passed;
  `test_p7_3_budgets_usage` + `test_p3_10_diagram_import_export` +
  `test_fix4_security` 56 passed; `test_p16_ref2` (media) +
  notebook-source legacy 17 passed. LAN pairing files
  (`test_batch6_lan`, `test_p7_2b_mobile_qr`) fail in this VM on
  the known virtual-adapter environment check (409 "only virtual
  network adapters"), the same class recorded in the FIX3
  milestone — not caused by this batch. `.venv-linux` never
  staged.
