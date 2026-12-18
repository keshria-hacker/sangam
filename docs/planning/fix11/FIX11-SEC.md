# FIX11-SEC — fix-and-perfect round 11, batch D (security hunt)

Base: `a5f4c3d7` on branch `fix11-sec` (worktree
`~/workspace/sangam-fix11-sec`). Fix-only: no new features, no push,
no keys. Synthetic secrets only in probes/tests; no secret values
in this document.

## Method

- White-box unauthenticated sweep: force-loaded all lazy routes,
  walked every included router with its prefix, sent an
  unauthenticated `{}` JSON request to **1,371 method+path
  combinations**. Result: **1,343 answered 401**; 14 answered 200
  (intended public/liveness surfaces: `/`, health, auth status,
  OpenSearch, public embed script, shared/public shells, `/pair`;
  `/docs`, `/redoc`, `/openapi.json` only because the test peer and
  Host are trusted loopback); 7 answered 404 (capability surfaces
  with fake token values: shared agent/note/chat, pairing
  request/claim, run/workflow webhooks); 7 answered 422
  (validation before handler on public endpoints). No unexpected
  unauthenticated success.
- Read-through of auth/session/CSRF, Host/CSP/LAN gate, PAT scope
  enforcement, public capability routes, SSRF fetch paths, upload
  and archive handling, markdown/XSS surfaces, token-at-rest
  storage, rate-limit tiers, and both secret-scrub lists against
  synthetic samples.

## Defect groups fixed (7)

1. **PAT "safe method" escalation.** `pat_allows()` treated every
   GET as read for every scope. Several GETs disclose or mint
   credential material: `GET /api/devices/pairing` returns the live
   pairing code (present it, be approved as the phone, claim a
   full device token — scope escalation from any PAT),
   `GET /api/connectors/{name}/authorize` mints OAuth state,
   `GET /api/connectors/{name}/callback` stores the exchanged
   OAuth token, `GET /api/chats/{id}/share` returns the live
   share-link token, and the provider model-refresh GET fetches
   with the stored key. The whole `/devices` surface plus those
   three patterns are session-only now, every scope and method;
   ordinary reads still follow the existing scope design.
2. **Path-spelling canonicalisation.** CSRF exemptions, PAT
   patterns, rate-limit tiers/buckets, body-limit tiers and the
   loopback docs gate each compared the raw path, so a
   dot-segment or duplicate-slash spelling got the other
   spelling's decision (e.g. `/api/public/../devices/...` skipped
   CSRF as "public", `/api/auth/./forgot-password` missed the
   strict rate tier, `/api/artifacts/../settings` borrowed the
   large body tier). One shared canonicaliser
   (`backend/http_path.normalize_http_path`) now decides in all
   five guards. Percent-escapes are not decoded twice. This is
   defence-in-depth for router/proxy spelling differences; raw
   dot-segment routing through a real proxy was not separately
   proven.
3. **Pairing claim exactly-once.** Consumption held only for the
   shared in-memory pairing object; two concurrent claims
   hydrating separate objects from the DB row (e.g. after a
   restart) both read `approved` and both minted device tokens.
   Claim is now a conditional UPDATE `approved -> claimed` with
   the expiry check inside; only the winner (rowcount 1) mints,
   the loser gets the generic 404.
4. **Loopback trust failed open.** `is_loopback_host()` returned
   true for a missing peer and for any `127.`-prefixed name
   (`127.0.0.1.evil.example`). Now fail-closed and parse-based:
   only `localhost`, the test peer, or an IP whose `is_loopback`
   is true. A missing peer beside a localhost Host is no longer
   trusted, and the LAN gate no longer exempts a missing peer.
5. **Operator origins could inject CSP directives.**
   `SANGAM_EXTRA_ORIGINS` / `ALLOWED_ORIGINS` entries were
   interpolated into CSP `connect-src` and the CORS allowlist
   after only a wildcard filter. Entries must now be bare
   `http(s)://host[:port]` origins (`lan_pairing.valid_origin`);
   anything with spaces, semicolons, a path, userinfo or another
   scheme is dropped, never widened.
6. **Secret scrub drift and missing shapes.** The contracts list
   had drifted from response_events (webhook/callback URL labels,
   quoted code labels). Both lists now also cover `totp_code=` /
   `otp_code=` style labels, a plain `session=` value, `api key:` /
   `access token` space labels, unquoted HTTP Digest `response=`,
   `passwd`/`passphrase` space forms, SSH2 PEM headers, Slack
   trigger webhook URLs, DigitalOcean `doo_`/`dor_` variants,
   GitLab deploy/runner/agent token prefixes, Square and Shopify
   app/shared-secret prefixes, the wider AWS access-key prefix
   set, Google OAuth refresh tokens, and PayPal access tokens.
   Ordinary prose ("api key rotation is scheduled") still passes.
7. **Settings-export scrub was top-level only.** My-data export
   filtered secret-looking keys only at the top level, so a secret
   nested under an innocent key (user variables, folder defaults)
   or quoted inside a string value rode along whole. The scrub is
   recursive now (bounded depth/list size), the hint set covers
   webhook/callback/dsn/cookie/session/private/cert/bearer/
   passwd/passphrase, and string values pass through the canonical
   secret scrub.

## Checked, no change made

- Auth/session: session/PAT/device tokens hashed at rest,
  SameSite=Strict HttpOnly session cookie, CSRF double-submit,
  login lockout with timing burn, PAT wins over cookie and scope
  is enforced, fake PAT plus cookie does not bypass CSRF.
- Public capability routes (shared agent/note/chat, published
  page, embed, webhooks, pairing): token-gated, uniform errors,
  private/no-store/no-referrer where appropriate; embed has an
  origin allowlist, hashed key, daily caps and a rate limiter.
- SSRF: URL ingest resolves, validates every address, pins the
  connection, checks Host/SNI, refuses redirects and caps bodies;
  connector token exchange is pinned/capped (FIX10); skills
  importer uses fixed hosts and validated refs.
- Upload/decompression: body tiers, multipart cap, extension and
  magic validation, UUID-prefixed stored names, owner/symlink/root
  checks on original paths, document ZIP member/total caps, XML
  entity guard, bounded PNG decompression, package archive
  zip-slip guards. No inbound gzip request decompression exists.
- XSS: markdown goes through DOMPurify with image gating and link
  retargeting; shared shells use nonce CSP and `textContent`;
  published HTML runs in an empty-sandbox iframe; shared notes
  escape title/body.
- Path traversal: frontend static resolves inside the frontend
  tree; upload original-path checks exact stored name and root.
- Token at rest: pairing/share/page/embed/quick-note/
  phone-approval tokens hashed; TOTP/email/CalDAV/notify/
  telemetry/automation secrets encrypted; workflow webhook token
  hashed, secret encrypted, legacy upgrade paths intact.
- IDOR/owner scope: unauth sweep clean; spot checks showed owner
  checks on artifacts, backups, devices, connectors, chat share,
  files and distribution. Legacy ownerless rows remain handled as
  designed.

## Verification

Isolated runner, exactly as assigned:

```
~/workspace/sangam/.venv-linux/bin/python scripts/run_isolated_tests.py \
  --cached-embeddings --scratch-dir /dev/shm/sangam-fix11sec -- <tests>
```

- `tests/test_fix11_security.py` (new, 10 tests): **10 passed**.
- `test_fix10_security.py`, `test_fix9_security.py`,
  `test_security_redaction.py`, `test_ratelimit_redis.py`,
  `test_p8_pref1_personalization.py` with the new file:
  **62 passed** in that run (the 10 account-security failures in
  the same run were `database or disk is full` — other batches
  filled `/dev/shm`; not code failures).
- `tests/test_p7_2_account_security.py` alone: **15 passed**.
- `tests/test_batch6_lan.py` and `tests/test_p7_2b_mobile_qr.py`:
  pairing-start tests fail in this sandbox with "only virtual
  network adapters were found" (409) — environmental, pre-existing
  here, unrelated to these changes; the new pairing test pins a
  synthetic LAN address and passes. These suites still need a
  machine with a real LAN adapter (or the owner's laptop) for a
  full green.

## Residuals / honest limits

- No claim of zero defects or "perfect". The owner's laptop/phone
  retest is the real proof; nothing here has run on his devices.
- A read-scope PAT still reads broad owner data/exports by design;
  only credential-minting/disclosing surfaces were closed.
- A paired device token remains session-equivalent by design.
- Webhook HMAC has no timestamp/replay window (idempotency is
  optional); not changed in this batch.
- Live provider, real LAN and real phone behaviour were not
  retested here.
- No push. Parent integration still required.
