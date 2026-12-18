# FIX5-SEC — security hunt (round 5)

Phases stopped, no new features/tools/functions/settings, fix only.
Base `9dd53e38`, branch `fix5-sec`, worktree
`~/workspace/sangam-fix5-sec`. Counts unchanged 729/4/0. No push,
no packaging, flagged items untouched, language held. No real
credentials used; every secret in probes/tests is synthetic.
`.venv-linux` never staged.

## Decisions recorded

### Schema decision — webhook_secret / share_token at rest

Keep the existing column names, widen them, and prefix the stored
form (the FIX4 `webhook_token` precedent: same column, protected
at rest). A rename to `*_hash` / `*_encrypted` was rejected: it
would need a live-database rename path in startup (which only
adds missing columns today), break backup/restore of older
databases, and churn every reader for no security gain — the
prefix makes the stored form unambiguous in the data itself.

- `workflows.webhook_secret` `String(64)` → `String(255)`, stored
  as `enc:v1:<Fernet ciphertext>`. It is an HMAC key: the server
  must recover it to verify `X-Sangam-Signature`, so hashing is
  impossible without changing the signing protocol external
  callers already use. Encryption is the ProviderKey/TOTP
  pattern (`security.encrypt_field`, MASTER_KEY, which the
  launcher generates into `.env`).
- `custom_agents.share_token` `String(48)` → `String(80)`, stored
  as `sha256:<hex>`. It is a bearer credential the server only
  compares, so it is hashed and shown once, like PATs, pairing
  tokens, note/chat/page share tokens.
- Alembic revision `f5sec1a2b3c4` (73, head) widens the declared
  types only. The data upgrade runs at startup in
  `database._protect_legacy_secrets` (Alembic has no MASTER_KEY;
  startup is the live schema path; SQLite does not enforce
  VARCHAR length, so existing tables are safe before the
  revision runs). Legacy rows — including a restored old
  backup — are encrypted/hashed eagerly; existing signed
  webhooks and share links keep working because the raw values
  do not change. Both handlers also upgrade a legacy row on
  first successful use, in case a plaintext row appears after
  startup (e.g. a restore into a running install).
- No usable MASTER_KEY: workflow create (the path that shows the
  secret once) fails closed with the named 503 instead of
  storing plaintext. Mint paths that never show the secret
  (template instantiate, bundle import, tool draft) store none —
  no credential was handed out, so nothing usable is lost.
  Legacy webhook secrets stay plaintext (and keep verifying)
  until a MASTER_KEY exists; the startup sweep logs that plainly.
- Share link consequence, stated plainly: the link is shown once.
  Turning sharing on again without rotate returns
  `share_path: null`; the existing link still works, it just
  cannot be re-shown (off+on or rotate mints a fresh one). The
  Agents UI says so instead of claiming sharing turned off.

### Safe default — /docs, /openapi, /health on LAN

Loopback-only for the developer/detailed surfaces, plain
liveness for everyone else. Auth was rejected for docs: the
owner on the laptop is loopback, the phone UI and pairing never
use docs, and an authenticated-LAN docs surface would still hand
the full schema to any stolen session/device token.

- `/docs`, `/docs/oauth2-redirect`, `/redoc`, `/openapi.json`
  (and trailing-slash spellings): served only to a trusted
  loopback caller — loopback peer **and** loopback Host. Client
  IP alone is not enough: a DNS-rebinding site resolves to
  127.0.0.1, so its requests arrive from a loopback peer with an
  attacker Host. Everyone else gets a uniform 404, LAN on or off.
- `/health`: detailed readiness (version, flags, extensions,
  MCP inventory, circuit breakers, database/Ollama state) only
  for trusted loopback. Other callers get
  `{"status": "ok", "app": "Sangam"}` — the `/api/health` shape —
  with no dependency detail and no database probe to hammer
  (the path is rate-limit exempt). Pairing/health probes and the
  phone keep working; the launcher/laptop probe is loopback and
  keeps the full answer.
- `/` JSON no longer advertises `"docs": "/docs"` to
  non-loopback callers.

## Defects fixed

1. **Workflow `webhook_secret` plaintext at rest.** A database or
   backup leak handed out a live HMAC signing key for every
   workflow. Now `enc:v1:` Fernet (decision above); legacy rows
   upgrade at startup and on first successful signed call; a
   secret that cannot be decrypted (MASTER_KEY changed) is a
   uniform webhook 404, never a 500 confirming the workflow.
2. **Agent `share_token` plaintext at rest.** Same leak, live
   share link for every shared agent. Now `sha256:` hashed,
   shown once; legacy links keep working and upgrade.
3. **Shared-agent card unreachable for its recipient.** It sat on
   the protected router, whose `bind_tool_owner` dependency
   requires sign-in — "anyone with the link" got 401 (the old
   test passed only via the test client's cookie jar). Moved to
   `public_router` like the shared-note/chat siblings, with
   private/no-store/no-referrer/noindex headers and uniform 404.
4. **`/docs` + `/openapi.json` + detailed `/health`
   unauthenticated on LAN** (and readable by a DNS-rebinding
   site). Loopback-only decision above.
5. **Forgot-password returned a live reset token to any
   unauthenticated LAN/rebinding caller.** The token rode the
   response whenever `ENV != "production"`, and development is
   the default install — with LAN on, anyone on the Wi-Fi who
   knew/guessed the username could reset the password and take
   the account; the differing message also confirmed the
   username. Now the token is shown only to a trusted-loopback
   caller in development (owner recovering on the laptop, inline
   UI unchanged); everyone else gets one vague answer for real
   and imaginary usernames alike (with a timing burn), and the
   token is logged server-side only. A new token also
   invalidates every earlier unused one (they accumulated).
6. **Error-body `detail` leaked secrets the envelope scrubbed.**
   `http_error_body` redacted `error.message` but kept the legacy
   `detail` field — the one the frontend reads — verbatim, so a
   credential in any handler detail rode through whole. String
   and dict details (and explicit details) are now scrubbed with
   the same canonical set; `detail.code`/`unvalidated` shapes
   are preserved.
7. **Secret scrub missed CLI/query/key shapes** (FIX4 recorded
   remainder): `sshpass -p…`, `mysql -p<pass>` attached,
   `--password <value>` space form (and `--token`/`--api-key`/
   `--secret`), long `?key=` values (short `key=theme`
   survives), bare Fernet keys (43 urlsafe chars + `=`; git SHAs
   and content hashes have no `=` and survive), age secret keys.
   Both canonical sets, parity kept.
8. **Shared-note page lacked the private headers** its
   shared-chat/published-page siblings carry, though its URL
   carries a live bearer token: now `private, no-store`,
   `Referrer-Policy: no-referrer`, `X-Robots-Tag: noindex…`
   (404 page too).
9. **Session/CSRF cookies not `Secure` over LAN TLS.** Secure was
   keyed only on `ENV=production` (not the default install), so
   a phone logging in over LAN https got cookies the browser
   would also send over plain http to the same host. Now Secure
   whenever the login arrived over TLS / TLS is serving, like
   the pairing claim already did.
10. **CSRF entry-point list missed the `/api/v1` auth spellings**
    (pairing spellings were listed): a stale cookie blocked v1
    login/forgot while `/api` worked. Same handlers, same rule.

## Verified clean (no change)

- CSRF: session-cookie double-submit fails closed (FIX4), fake
  PAT header beside a session cookie does not skip, PAT header
  wins over cookie in `get_current_user` with scope enforced,
  public-distribution prefix is anchored to `/api/public/`.
- SSRF: `ingest_url` resolve+pin remains the gate for
  web_extract/crawl/url_seeder; GitHub skill importer is
  fixed-host with ref/path validation and materialize traversal
  check; pack-update feed is operator-env config only
  (`file://` deliberate); owner-configured engine/notify/
  webhook destinations are deliberate LAN features.
- Owner scoping: `db.get` heuristic over `api_routes` re-run;
  flagged sites are re-reads after owner-scoped conditional
  updates or count queries. Design-file serving resolves and
  parent-checks (symlink escape blocked), upload originals are
  owner-scoped with inline type allowlist.
- WS origin: Origin must name this host or a CORS-allowlisted
  origin; non-browser token auth unchanged. Rate limits: public
  share/webhook/pairing surfaces ride the per-path 60/min +
  global 600/min ceilings; login/forgot/reset strict tiers
  apply under both `/api` and `/api/v1` spellings (FIX4).
- Other credential columns: provider keys, TOTP, CalDAV, email,
  gotify/notify/automation/telemetry secrets are Fernet
  `*_encrypted`; sessions/PATs/devices/pairing/reset/page/embed
  tokens are hash-only. Internal CAS tokens (`running_token`,
  night `claim_token`) are not presented credentials.

## Remaining (honest)

- Whole-app Host validation is still absent: DNS rebinding can
  reach unauthenticated surfaces (login attempts, pairing
  request, public shares) from the owner's browser, though it
  cannot read docs/health detail, mint a reset token, or use
  the owner's cookies (host-bound). A Host allowlist must not
  break LAN IP / hostname / Tailscale access — coordinator
  decision, not done here.
- Session cookie is `Secure` only on TLS/production; plain-http
  LAN mode still sends it in clear on the Wi-Fi (LAN TLS exists
  and is the documented answer; forcing it would break the
  beginner phone flow).
- Reset tokens for non-loopback callers are logged server-side
  by design (no email system); anyone with log access can use
  one within 30 minutes. Log redaction deliberately does not
  eat that operator line.
- Webhook token in the query string (`?token=`) remains a
  supported auth shape (shown-once URL); the HMAC header is the
  log-safe alternative. Removing the query shape would break
  existing callers.
- CSP still allows `unsafe-inline`/`unsafe-eval` + cdnjs for the
  frontend; tightening is a frontend-wide change, not done here.
- Redis limiter path still unit-reasoned, not live-tested (no
  Redis here); in-memory fallback tested.
- Full-suite run not claimed; affected subsets only (below).
  Alembic head/count pins updated here (73 / `f5sec1a2b3c4`);
  other fix5 branches may move the head again at seam.

## Tests

- New `tests/test_fix5_security.py`: 11 tests (secret helpers +
  fail-closed, startup sweep, webhook/share at-rest + legacy
  upgrade + public card + revoke + note headers, trusted-
  loopback matrix, docs/health loopback-only, LAN-gate docs
  dark with LAN on, forgot-password loopback-only + token
  invalidation, Secure cookie on https, CSRF v1 entry points,
  scrub shapes + ordinary-text keep, error-detail redaction).
- Affected subsets (isolated scratch `/dev/shm/f5sec`):
  `test_fix5_security` + `test_fix4_security` +
  `test_security_redaction` + `test_stab7_error_shape` 75
  passed; `test_auth` + `test_p8_agent2_depth` + signed-webhook
  (`test_phase5_ecosystem`) + `test_main` 123 passed;
  `test_alembic_chain` + docs-shape pointer 4 passed (Alembic
  upgrade-head still equals create_all at 73 revisions);
  `test_phase3_workflows` + `test_p19_everyday` 13 passed.
  `test_p31_auto_agent` + `test_p7_2_account_security` +
  `test_api` 84 passed. LAN pairing files not re-run (known
  virtual-adapter VM check, FIX4 record); pairing paths are
  untouched except the docs gate, which is unit-tested with
  LAN on.
