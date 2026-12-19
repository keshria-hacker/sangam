# FIX20-SEC — fix-and-perfect round 20, security + content correctness

Base `1ef1161f` (729/4/0), branch `fix20-sec`, worktree
`~/workspace/sangam-fix20-sec`. Phases stopped, no new features, no
push/ZIP. Synthetic secrets only in probes/tests.

## Method

- White-box unauthenticated sweep: force-loaded all lazy routes,
  walked every included router with its prefix, sent an
  unauthenticated `{}` JSON request to **1,357 method+path
  combinations**. Result: **1,332 answered 401**; 7 answered 200
  (intended public surfaces: public page shell, embed script,
  OpenSearch description + suggestions, shared-chat shell, health,
  auth status); 11 answered 404 (capability surfaces with fake
  token values); 7 answered 422 (validation before handler on
  public endpoints). No unexpected unauthenticated success.
- Read-through: CSRF skip paths + Bearer/PAT precedence, session
  cookie flags, rate-limit tiers/canonicalisation, pairing attempt
  burn limit, SSRF fetch paths (ingest pinned, crawl pinned,
  GitHub fixed host no-redirect, Gotify/CalDAV/telemetry
  no-redirect), frontend `innerHTML`/`href` interpolations,
  both secret-scrub lists + PII list against synthetic samples,
  README/EPICS/ARCHITECTURE/runbook numbers against the measured
  tree (`scripts/count_docs_numbers.py`, Alembic chain walk,
  EPICS story/point sum).

## Defect groups fixed (5)

1. **Pair-page XSS.** The hand-typed device name was interpolated
   into `innerHTML` on the pre-auth `/pair` page; markup in the
   name would run in the page about to receive the device
   session. The name now lands via `textContent` into a placeholder
   span. (Self-typed input, so severity is bounded — but it is
   exactly the page where a session is minted, and the fix is
   free.)
2. **Secret-scrub prose forms.** "my password is X", "the api key
   is X", "your OTP is 123456" rode through both scrub lists —
   only colon/equals/space forms were known and the space form
   cannot cross the word "is". Prose forms added to both lists;
   the value must still look secret-shaped (contains a digit /
   numeric code), so "password is required" and "token is
   invalid" survive. Notion `ntn_` tokens are alphanumeric after
   the prefix; the pattern assumed digits-only and missed them.
3. **PII: PAN + UPI.** Indian PAN (`ABCDE1234F` shape) and UPI
   handles (`name@okhdfcbank` — no dotted TLD, so the e-mail
   pattern never matched) were not redacted by
   `redact_secrets_and_pii`. UPI suffixes are the known bank/app
   handles only, so `user@host` and code decorators survive.
4. **Docs drift vs measured tree.** ARCHITECTURE.md and
   OPERATOR_RUNBOOK.md said 75 Alembic revisions, single head
   `f7sec1a2b3c4`; measured chain is 77 revisions, single head
   `f17spd1a2b3c4` (fix16/fix17 speed indexes). EPICS E17-S4 said
   "13 full + 9 core packs"; `i18n.js` truth is 12 scheduled
   languages + English full catalogue, other 10 core packs.
   README "Latest milestone" still said round 8 at round 19 —
   updated to the round-19 seam record, round-8 kept as dated
   history. The docs-drift pin still asserted the CODEX head was
   round 18 / 34 groups after the round-19 seam moved it to
   round 19 / 30 groups (pre-existing failure at base, found by
   running the neighbour suite) — pin follows measured truth.
   EPICS totals verified: 90 stories, 761 points, per-epic sums
   match the table; endpoint rows 1,352 match README.
5. **Plain-language leftovers.** Knowledge copy still said
   "Page ingested", "ingest a page first", "re-ingested" to
   beginners — now "Web page saved", "save a web page first",
   "read again".

## Verified clean (no change)

- Unauth sweep above; CSRF: Bearer PAT wins over cookie in
  `get_current_user`, so the CSRF Bearer skip cannot be ridden
  by a cookie session; x-api-key skip requires no session cookie.
- Rate limits: strict tiers canonicalise `/api/v1` + dot-segment
  spellings; client IP from scope, `X-Forwarded-For` never read.
- SSRF: ingest/crawl resolve-once + pinned connect + no
  redirects; GitHub sync fixed host, no redirects, capped body;
  Gotify/CalDAV/telemetry do not follow redirects (httpx default
  / explicit False), so tokens cannot be chased to another host.
- Frontend href/src interpolations: citation/source links pass
  `webLink()` (http/https, no userinfo); feed entries scheme-
  checked; remaining unescaped interpolations are constant
  label tables.

## Honest remaining

- Login/register/forgot/reset/pairing remain CSRF-skip entry
  points by design (they grant access); SameSite=Strict session
  cookie bounds login-CSRF impact. Not changed.
- PAN pattern can redact a same-shaped reference code in PII
  mode; accepted, same trade as the card pattern.
- Owner laptop/phone retest pending a push he instructs;
  rounds 9+ local only. No zero-defect claim.
