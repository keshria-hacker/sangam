# FIX9 hunt — SECURITY + SECRET-FIXTURE SCRUB

Branch `fix9-sec`, base `8f867a1d`, worktree
`~/workspace/sangam-fix9-sec`. Phases stopped, no new
features/tools/settings/routes/tables, counts unchanged 729/4/0,
no budget raised, no push, `.venv-linux` never staged. Synthetic
secrets only; no real secret was printed or handled. Owner
laptop/phone behaviour is not claimed — nothing here is on the
owner's machine until an instructed push and his retest.

## 1. Secret-fixture scrub (push blocker)

A fake Stripe-shaped key and a fake private-key fixture in
`tests/test_fix3_reliability.py` blocked a GitHub push
(push protection cannot tell a fixture from a real key).

- Commit `c8be9cf1`: every secret-shaped fixture in that file
  (Stripe, PEM private key, webhook-signing, SendGrid, Google
  OAuth, npm, PyPI, Docker PAT shapes) is now assembled at
  runtime from fragments via a `_fake(*parts)` helper. Values are
  byte-identical, so scrub coverage is unchanged; the literals
  no longer exist in source.
- The same commit scrubbed the two blocking classes
  (Stripe-live-shaped and PEM private-key-header literals)
  repo-wide in 8 older test files, using implicit string
  concatenation; runtime values unchanged:
  `test_batch9_memory_research.py`, `test_fix2_reliability.py`,
  `test_p13_capability.py`, `test_p13_stress.py`,
  `test_p3_7_security_scan.py`, `test_p8_mem1_depth.py`,
  `test_project_pack.py`, `test_security_redaction.py`.
- A grep scan for those two literal classes across `tests/` and
  `mainfiles/backend` returns no remaining matches; production
  code had none. Other pre-existing fake/example shapes in older
  tests (AWS example key, Google API-key-shaped fakes, Slack
  shape, short `sk-` fakes) were left untouched: they were not
  the blocker and prior pushes carried them.
- `tests/test_fix9_security.py` pins the two blocking classes
  out of `test_fix3_reliability.py` (patterns built from
  fragments so the pin itself contains no literal).

## 2. Defects fixed

### 2.1 Notify-email SMTP did not verify the server certificate

`backend/notify_channels.py` `_smtp_send_default` called
`smtp.starttls()` with no context. smtplib's default context has
`check_hostname=False` and `verify_mode=CERT_NONE` (verified
locally), so STARTTLS encrypted but did not authenticate: a
network attacker could present any certificate and capture the
SMTP password at `login`. `backend/email_inbox.py` already used
`ssl.create_default_context()`; the notify sender now does too.

Also: a channel config with `use_tls` off sent the password in
plaintext to any host. Now refused before connecting when a
secret is set and the host is not loopback, with a plain error.
Loopback relays and no-secret relays keep working.

### 2.2 Admin-lite PAT could harvest stored secrets via config

D-P72-1 already made provider keys, devices, TOTP, token
management and `/auth/*` session-only for PATs. The same hole
existed on every other surface that pairs a destination with a
stored secret preserved across a destination-only update:
repoint the destination at an attacker server, then test/sync
sends the owner's secret there.

New session-only mutation blocks in `pat_allows()`
(`backend/account_security.py`), `/api/v1` alias included:

- `POST /gateway/config`, `POST /gateway/sync` (config also
  sets the provider key outright — a provider-key write that
  was not blocked)
- `/email/accounts…` (create/update/delete/test/sync)
- `/notifications/channels…`, `/notifications/gotify…`
- `PUT /telemetry/config`, `POST /telemetry/export`
- `/automation-integrations…`
- `/caldav/accounts…`

Reads stay allowed for every scope; ordinary admin-lite writes
(chats, notify ingress, workflows) are unchanged and pinned.
Decision recorded: this is the narrow credential-bearing set
where stored-secret exfiltration was demonstrated by code
reading. Broader candidates (`PUT /user/settings` incl. the LAN
toggle, `/backups`, `/mcp-servers`, skills install) were left
allowed for admin-lite and are listed under Remaining — the
scope's purpose is broad automation, and over-blocking without
an owner decision would break intended use.

### 2.3 Backup folders were readable beyond the owner

`backend/backup_jobs.py` `create_backup` created the backup
folder (full SQLite snapshot: password hash, encrypted provider
keys, plus Chroma copy) with default umask permissions. The
`.partial` work folder is now `0o700` and the snapshot `0o600`
on POSIX before any data is written; the renamed final folder
inherits the mode. Best-effort (`suppress(OSError)`), Windows
ACLs left to the OS, a chmod failure never loses the backup.

### 2.4 Session token in JS-readable localStorage same-origin

Login/register stored `access_token` in `localStorage`
unconditionally, and `http.js`/`live_events.js` read it back —
even on same-origin installs where the backend already sets the
same token as an HttpOnly SameSite=Strict cookie and API calls
use `credentials: 'include'`. That negated HttpOnly against
any XSS. The bearer copy is genuinely needed only for the
split-origin dev layout (frontend on loopback `:5500`, API at
`127.0.0.1:8001`) or an explicit API-base override.

- `shared/http.js`: new `apiIsCrossOrigin()`; `getAuthToken()`
  returns null same-origin, so no stale token is ever sent.
- `features/auth/auth.js`: login/register stores the token only
  cross-origin (removes it otherwise); boot purges any token an
  older build stored same-origin before the status probe, so
  existing installs migrate on the cookie session. Accepted
  tradeoff: cookies cleared but token left behind now means
  signing in again.
- `shared/live_events.js`: token first-message only
  cross-origin; same-origin the cookie authenticates the socket
  (server path already existed).
- `features/settings/appearance.js`: version-check signed-in
  gate accepts the CSRF cookie, so cookie-only users still get
  version notices and the welcome screen still avoids a 401.

First-load impact kept inside the existing budgets (no budget
raised): 454,992 B gz source (budget 455,000) / 321,207 B gz
wire (bound 321,250), pinned by the FIX5 first-load test.
Headroom is single/double digits — the coordinator seam may
need its usual compaction if sibling hunts add first-load JS.

## 3. Verified clean / no change

Fresh-angle hunt over auth/session/CSRF/IDOR/XSS/SSRF/path
traversal/rate limits/token storage/LAN exposure; FIX4–FIX8
fixes were not redone. No new defect confirmed in:

- Constant-time comparisons: capability secrets use
  `hmac`/`secrets.compare_digest` throughout; the two
  non-constant comparisons found are non-capability integrity
  tokens the caller can legitimately obtain.
- WebSockets: single socket route, cookie auth has an Origin
  check (cross-origin closes 4403), token fallback exists.
- Deserialization/shell/TLS flags: no production
  pickle/yaml.load/marshal sink, no `shell=True` user path, no
  `verify=False`/`CERT_NONE` in backend Python (the SMTP
  default-context defect in 2.1 was the one TLS gap).
- Redirects: only Hugging Face inspect/download follows
  redirects (operator-configured base, size/hash/magic checks).
- Auth core: scrypt + dummy-salt timing burn, lockout, TOTP
  gate, hashed session tokens, HttpOnly SameSite=Strict cookie,
  fail-closed CSRF double-submit, PAT scope enforcement,
  device-token LAN-off enforcement, password change/reset
  revocation, forgot-password loopback-only token display.
- Rate limits: strict tiers incl. `/api/v1` alias
  canonicalisation, global ceiling, bucket-cap protection.
- Public capability surface (shared chat/note/agent, signed
  artifact, published page, embed, pairing, webhooks,
  OpenSearch, health): hashed capability tokens, uniform
  errors, rate limits, loopback-only detailed health/docs.
  Request logging records path only, never the query string,
  so webhook `?token=` does not reach logs.
- SSRF pinned fetch (`ingest_url.py`): public-address-only,
  IP-pinned connection with Host/SNI/cert verification, no
  redirects/proxies, caps. Owner-configured outbound targets
  (notify/gotify/ntfy/automation) reaching LAN addresses is by
  design; the PAT-configuration angle is fixed in 2.2.
- LAN pairing: 128-bit fragment secret, hashed at rest, host
  approval, failure-only rate limits, exactly-once claim
  (status check and claim in one synchronous segment).
- IDOR: AST scans for get-by-id / select-by-id without owner
  scoping found no unscoped handler.
- Path traversal/archives: skill zip install refuses
  absolute/`..`/backslash members with count/size caps;
  backup pruning only removes marked `sangam-backup-` folders.
- File serving: inline view is PDF/images only with owner
  checks, containment, symlink refusal, `private, no-store`,
  nosniff; HTML/TXT inline same-origin refused.
- Frontend XSS spot checks: citation links allow only
  http/https without credentials (`webLink()`), knowledge feed
  scheme-checked, custom CSS sanitised server+client. This was
  spot-checking (~1,079 `innerHTML` sites), not exhaustive
  proof.
- Mutating-GET scan: only benign bookkeeping and the OAuth
  callback; SameSite=Strict blocks cross-site cookie sending.

## 4. Tests

Isolated runner, scratch `/dev/shm/sangam-fix9sec`,
`--cached-embeddings`. Full suite not run in this branch; the
coordinator seam run owns that number.

- New `tests/test_fix9_security.py` (11 tests): written first,
  7 failed / 4 passed before the fixes; 11 passed after
  (with the FIX5 first-load pin: 12 passed).
- Scrub neighbours (fix3 + the 8 older scrubbed files):
  181 passed with 4 errors caused by `/dev/shm` filling during
  a parallel scratch copy (`database or disk is full`, all in
  `test_batch9_memory_research.py`); that file re-run alone:
  15 passed. Scrubbed fixtures therefore pass in place.
- Affected neighbours (`test_p7_2_account_security`,
  `test_p7_17_polish_cluster`, `test_p7_4_gateway`,
  `test_p3_74_ops_channels_backups`, `test_p3_66_gotify`,
  `test_auth`, plus fix9): 161 passed; the only failure was
  the FIX5 first-load pin at 455,031 B gz source, fixed by
  trimming the new JS (see 2.4) and re-verified green.
- `node --check` clean on all 4 edited JS files; ruff clean
  for new code in edited Python/test files (pre-existing
  findings in those files untouched).

## 5. Coordinator notes

- Shape: +1 test file (`tests/test_fix9_security.py`), +1 doc
  (this file). No route/table/Alembic/tool/setting change;
  counts stay 729/4/0.
- Commits: `c8be9cf1` (scrub) + the hunt-fix commit carrying
  this doc.
- Frontend first-load: 454,992 B gz source / 321,207 B gz
  wire; budgets unchanged, headroom nearly exhausted.

## 6. Honest remaining

- PAT creation has no password gate: a hijacked session or
  stolen paired-device token can mint a permanent admin-lite
  PAT (TOTP enrolment is password-gated for exactly this
  reason). Not fixed here: adding a required password field is
  a UI/contract change many existing tests and flows assume
  away; needs an owner/coordinator decision (password for all
  PAT creation vs admin-lite only).
- Admin-lite can still mutate `PUT /user/settings` (incl. LAN
  exposure toggles), run backups to a chosen destination,
  configure MCP servers, and install/run skills. Each is
  powerful; left allowed as intended admin-lite automation,
  recorded here rather than silently over-blocked.
- PAT `read` scope can GET bulk exports (data export, email
  messages, backup/device/channel listings). May be intended
  "read"; not decided as a defect.
- Login lockout is per-username regardless of IP, so a LAN
  attacker who knows the username can lock the owner out for
  the window — existing design tradeoff.
- Prior-round remainders stand: vendored DOMPurify upgrade,
  CSP `unsafe-inline`, plain-http LAN cookie, workflow webhook
  replay window, logout not unpairing.
- Nothing is claimed fixed on the owner's laptop/phone; that
  proof needs an instructed push and his retest. Zero defects
  is never claimed.
