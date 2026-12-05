# Hosted production deployment review — 2026-12-05 (SG-0152)

Record for SG-0152. This is a review of the deployment configuration as
shipped in this repository (local / LAN deployment model), not of a live
hosted instance — there is no hosted production instance in this
environment. Findings are fixed in code/tests or accepted explicitly below.

## 1. CORS origins

- `settings.ALLOWED_ORIGINS` (`mainfiles/backend/config.py`): exactly
  `http://localhost:5500`, `http://127.0.0.1:5500`, `http://localhost:3000`.
  No wildcard, no `*`, no `http://*` pattern. Pinned by drift test
  (`tests/test_security_deployment.py::test_no_wildcard_cors_origins`).
- `SANGAM_EXTRA_ORIGINS` (env, LAN deployments): operator-listed explicit
  origins only; `create_app()` deduplicates and drops any entry containing
  `*` (a wildcard in the env var is dropped, never merged — added
  2026-12-05 in the SG-0152 hardening, after the review was first written).
  Pinned by the drift test's `test_extra_origins_reject_wildcard`, which
  builds a real app with a hostile env var and inspects the CORS
  middleware's `allow_origins`.
- `allow_credentials=True` is set — safe only because origins are an
  explicit allowlist, never `*` (FastAPI/Starlette itself refuses
  credentials + `*`). Recorded as a deliberate pairing, not a gap.
- `allow_methods=["*"]` / `allow_headers=["*"]` apply only to the listed
  origins above. Accepted: narrowing methods/headers per route is future
  work, not a cross-origin exposure by itself while origins stay explicit.

## 2. Authentication on local APIs

- All `/api/*` routes except the public + auth routers require
  `get_current_user` (Bearer token). Verified by
  `tests/test_security_deployment.py::test_local_apis_require_auth`
  (unauthenticated calls to a sample of local APIs return 401).
- The owned-Design cross-origin check (SG-0152's prior evidence) stands:
  an owned Design is verified across a production-style frontend/API
  origin pair (different hosts and ports, bearer token, no session
  cookie) with a second account denied (isolated Chromium smoke check,
  2026-12-03).
- CSRF: `verify_csrf` middleware runs on state-changing requests.
  Pinned by `test_csrf_enforced_on_state_changing_routes`.

## 3. Cookies / sessions

- No session cookie is used for API auth (Bearer token only); the
  frontend stores no credential in a cookie. `allow_credentials=True`
  therefore grants no ambient authority to a cross-origin page.
- Provider keys are encrypted at rest and masked on read; key set/delete
  writes a `security_audit` row with no key material.

## 4. Security headers

Every response carries (verified by
`test_security_deployment.py::test_security_headers_present`):
`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`,
`X-XSS-Protection: 1; mode=block`,
`Referrer-Policy: strict-origin-when-cross-origin`,
`Strict-Transport-Security` (HTTPS responses), `X-Request-ID`,
`Content-Security-Policy` (incl. `connect-src 'self'` + LAN origins).

## 5. Exposed routes

- Public surface: the public router (health/setup/status) + auth router
  (register/login) only. Everything else is behind `get_current_user`.
- The browser driver is never exposed over HTTP; it is a local Node
  subprocess fed via stdin, and the browser agent's profile dir is
  server-side under the workspace, never the user's daily profile.
- No debug/admin endpoint is mounted in production configuration
  (dev QA routes are test-only fixtures).

## 6. Findings

| # | Finding | Disposition |
| --- | --- | --- |
| 1 | No wildcard CORS origin anywhere in the shipped config | Fixed/verified (drift test) |
| 2 | `allow_methods`/`allow_headers` are `*` within listed origins | Accepted (origins are explicit; per-route narrowing is future work) |
| 3 | No hosted production instance exists to review live | Accepted — this review covers the shipped configuration; a live hosted review must be repeated against the real deployment if one is ever stood up |
| 4 | LAN origins come from an env var the operator controls | Accepted — documented in `main.py`; a typo'd origin is operator error, and the wildcard drift test bounds the damage |

**SG-0152 verdict:** the shipped-configuration review is complete and its
findings are fixed or accepted above; the row flips to Implemented on the
drift tests + this record. A live hosted-instance review remains a future
action if a hosted deployment is ever created (recorded, not a blocker —
no such instance exists to review).
