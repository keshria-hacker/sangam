# FIX6-SEC — security hunt (round 6)

Phases stopped, no new features/tools/functions/settings, fix only.
Base `1b8391d9`, branch `fix6-sec`, worktree
`~/workspace/sangam-fix6-sec`. Counts unchanged 729/4/0. No push,
no packaging, flagged items untouched, language held. No real
credentials used; every secret in probes/tests is synthetic.
`.venv-linux` never staged. This batch closes the three honest
remainders FIX5 recorded (Host validation, CSP, plain-http LAN
cookie) as far as they can be closed without breaking the real
app, plus deeper-hunt defects.

## Decisions recorded

### Host allowlist shape (no configuration for real use)

Shape-based, outermost middleware (`HostValidationMiddleware`,
added last so it runs before CSRF, the LAN gate, static serving
and routing; websocket handshakes close 4400, duplicate or
malformed Host refused, plain 400 JSON naming the fix).

Allowed with zero configuration — every way Sangam is really
reached: `localhost` / `*.localhost`; any IP literal (loopback,
LAN/private, link-local, Tailscale CGNAT 100.64/10 and IPv6 ULA,
or a public IP navigated to directly — rebinding needs a *name*,
an IP Host cannot be one); single-label hostnames (the laptop's
own name — no public DNS name is single-label); local suffixes
`.local` (mDNS), `.lan` / `.home` / `.home.arpa` / `.localdomain`
/ `.internal` (router naming), `.ts.net` (Tailscale MagicDNS),
`.test` (reserved, never public). QR pairing (LAN IP), Tailscale,
custom LAN hostnames all pass untouched.

A public hostname (custom domain, DDNS, reverse proxy) passes
only when the operator named it: `SANGAM_ALLOWED_HOSTS` (comma
list, `*.suffix` wildcards, pasted URLs accepted, bare `*`
dropped never widened — SG-0152 precedent), or a host already in
`SANGAM_EXTRA_ORIGINS` / `ALLOWED_ORIGINS`. The 400 body says
exactly that in plain words. `.example` / `.invalid` are
deliberately not allowed (documentation names, not addresses).
A missing Host is allowed: browsers always send one, so it is
not a rebinding vector, while HTTP/1.0 tools/probes may omit it;
the FIX5 loopback-only surfaces still require a loopback Host.

### CSP: what could go, what must stay (proven)

One shared builder (`lan_pairing.app_content_security_policy`)
for the static fast path and `SecurityHeadersMiddleware`, which
previously carried two drifted copies.

Removed, with proof: **cdnjs** (every library vendored since
stabilisation batch 8; index.html and markdown loaders reference
only `js/vendor/…`); **`unsafe-eval`** (no `eval(` /
`new Function` in app or vendored JS — grep audit pinned as a
regression test; the one `eval()` string is a warning label in
learn.js); **bare `ws:`** in connect-src (any-host websocket
allowance replaced by the two loopback ws origins for the
split-origin dev layout plus ws/wss twins of operator extra
origins; same-origin sockets ride `'self'`). Pinned explicitly:
`media-src`, `worker-src`, `manifest-src`, `frame-src` beside
the existing `object-src 'none'`, `frame-ancestors 'none'`,
`base-uri 'self'`, `form-action 'self'`.

`unsafe-inline` (script + style) **stays, proven load-bearing**:
sandboxed srcdoc previews (HTML/React/design artifacts, tool
embeds) inherit this policy and their inline scripts, styles
and handlers are the feature itself; index.html carries two
inline boot scripts; the UI emits inline `style=` attributes
throughout (138 in JS alone) and highlight/KaTeX output needs
inline styles. Hashes/nonces cannot cover arbitrary artifact
content. Removing it needs artifact previews served from a
dedicated endpoint with its own policy — a feature-shaped
change, recorded as the honest remainder, not faked. What could
be removed was: the app-generated inline `onerror` avatar
handler (now a delegated capture-phase error listener) and the
two print windows' inline scripts (opener arms `win.onload`).

### Plain-http LAN cookie: the honest boundary

`Secure`, the `__Host-` prefix and `Partitioned` all require
TLS; setting any of them on plain-http LAN would make the
browser drop/never return the cookie and the phone could never
stay signed in. So the clear-text LAN cookie cannot be fixed in
the cookie itself — LAN TLS (exists, documented) is the answer,
and the not-encrypted banner already warns globally, in
Settings → Devices, and on the pair screen. What was fixable:
SameSite Lax → Strict, logout deletion attributes, and the
banner's loopback shapes (below).

## Defects fixed

1. **Whole-app Host validation absent** (FIX5 remainder): a
   DNS-rebinding name could reach login, pairing-request and
   public-share surfaces from the owner's browser. Allowlist
   decision above; FIX5 tests updated (rebinding Host now 400,
   LAN-IP Host keeps proving loopback-only docs/health/forgot).
2. **CSP allowed cdnjs + `unsafe-eval` + any-host `ws:`**
   (FIX5 remainder), and the two CSP copies had drifted.
   Tightened per decision above.
3. **`/docs` + `/redoc` rendered blank**: FastAPI's Swagger/ReDoc
   UI loads from jsdelivr with an inline boot script, which the
   app CSP blocked. Those loopback-only paths (FIX5 gate) now
   get a docs-only CSP; the app policy never names the CDN.
4. **Permissions-Policy absent on the document, wrong on API**:
   the static fast path set no policy at all (so voice/camera
   were governed by nothing), while API responses carried
   `microphone=()` which would have blocked voice input had it
   governed the page. One shared policy, `microphone=(self)`,
   now on document and API alike.
5. **`X-XSS-Protection: 1; mode=block`** — legacy auditor gone
   from modern browsers and itself exploitable in old ones.
   Now `0`; CSP does the work.
6. **Wildcard `ALLOWED_ORIGINS` reflected with credentials**:
   `SANGAM_EXTRA_ORIGINS` dropped wildcards (SG-0152) but the
   config list did not; `ALLOWED_ORIGINS=["*"]` with
   `allow_credentials` would let any site call the API with the
   owner's cookies. Dropped the same way.
7. **Session cookie SameSite=Lax** (FIX5 remainder, fixable
   part): nothing needs the session on a cross-site top-level
   GET (shared links public, downloads signed, SPA API calls
   same-site, so following a link to Sangam still lands signed
   in). Lax → Strict at login and pairing claim.
8. **Logout could leave the cookie behind**: `delete_cookie`
   carried none of the set attributes; a plain-http response
   cannot delete a Secure cookie in modern browsers. Deletion
   now matches Secure/SameSite/HttpOnly.
9. **Not-encrypted banner cried wolf on loopback shapes**:
   `*.localhost` and 127/8 addresses showed the LAN warning.
   Loopback check completed to match the Host allowlist.
10. **First-account registration race**: check-then-insert let
    two concurrent first registers (different usernames) both
    create an account, breaking the single-user invariant.
    Process lock serialises check+create (one-process serving);
    concurrent test pins one 201 + one 403.

## Verified clean (no change)

- SSRF: remaining fetch sites are owner-configured Ollama base
  or fixed provider hosts; `ingest_url` resolve+pin unchanged
  (FIX5 record stands).
- Secrets in logs: grep over logger calls naming
  password/token/api_key finds only the deliberate reset-token
  operator line (FIX5) and redaction code.
- Forwarded headers: no `X-Forwarded-For` trust anywhere;
  client IP is the socket peer.
- Cache headers: 65 deliberate Cache-Control sites (ETag
  polling, media, shares); no blanket no-store added over them.
- Auth: login lockout + timing burn, register single-account
  gate, CSRF double-submit — FIX4/FIX5 records stand.

## Remaining (honest)

- `script-src`/`style-src` `'unsafe-inline'` stays until
  artifact/design/React srcdoc previews move to a dedicated
  preview endpoint with its own policy (decision above). An
  XSS in the main document would still execute inline; the
  sandbox on previews is unchanged.
- Plain-http LAN mode still sends the session cookie in clear
  on the Wi-Fi (decision above); LAN TLS + banner are the
  answer, forcing TLS would break the beginner phone flow.
- A custom public hostname now needs `SANGAM_ALLOWED_HOSTS`
  (or an extra origin) — deliberate; the 400 body explains it.
  Multi-worker deployments would still race first registration
  (Sangam serves one process; the lock covers that model).
- HSTS stays production-only: pinning https for a self-signed
  LAN host would lock the owner out if TLS is later turned off.
- COOP/CORP not added: cross-origin design preview
  (:5500 → :8001) and print-window opener access make the
  breakage risk real for modest gain beside frame-ancestors.
- Reset-token log line, webhook `?token=` shape, Redis limiter
  live test: FIX5 remainders unchanged.
- Full-suite run not claimed; affected subsets only (below).

## Tests

- New `tests/test_fix6_security.py`: 12 tests (allowed/rejected
  Host shapes, operator entries incl. dropped bare `*`,
  rebinding 400 on every surface class + owner shapes pass,
  websocket 4400 + duplicate Host, CSP tightening + connect-src
  twins, no-eval/new-Function audit, CSP/headers on document +
  API + docs, inline handler/print script removal, cookie
  Strict + logout deletion + Secure over https, concurrent
  first-register race).
- Affected subsets (isolated scratch `/dev/shm/f6sec`):
  fix6 + fix5 docs/forgot 7 passed; fix6 + p46 + stab8-vendor +
  test_main 56 passed; fix6 + test_auth 99 passed;
  fix4-sec + fix5-sec + security_redaction 48 passed;
  p29-link-device + phase1-runs 28 passed. LAN pairing
  virtual-adapter files not re-run (known VM check, FIX4
  record); pairing Host shapes are unit-pinned above.
