# FIX24-SEC — fix-and-perfect round 24, security/reliability

Base `68d456d0` (729/4/0), branch `fix24-sec`, worktree
`~/workspace/sangam-fix24-sec`. Phases stopped, no new features, no
push/ZIP, flagged decisions untouched. Synthetic secrets only.

## Method

- Unauthenticated sweep: eager registration
  (`SANGAM_LAZY_ROUTES=0`), every included router walked with its
  prefix, unauthenticated `{}` JSON to **2,724 method+path
  combinations**. Result: **2,670 answered 401**; 22 answered 200
  (intended public surfaces: root, health, auth status, shared-chat
  shell, OpenSearch, embed script, public-page shell, pair page,
  docs/openapi, SPA fallback); 18 answered 404 (capability surfaces
  with fake token values); 14 answered 422 (validation before
  handler on public endpoints). **0 5xx**, no unexpected
  unauthenticated success.
- PAT door audit: enumerated all 628 admin-lite-allowed mutations
  (excluding the `/api/v1` alias) from the live route table and
  traced the execution/send/publish/credential/confirm shapes.
- Read-through: `db.get` IDOR scan across `api_routes`
  (parent/owner checks traced), frontend
  `insertAdjacentHTML`/`document.write`/href/src interpolations,
  SSRF fetch paths (artifact external import, sitemap seeder —
  both pinned/no-redirect), zip/YAML/pickle/SQL-f-string greps,
  single-use token claims (reset, recovery, pairing), both
  secret-scrub lists against ~70 synthetic shapes.

## Defect groups fixed (6)

1. **PAT per-agent MCP execution + agent-config authority.** The
   per-agent MCP endpoint lives outside `/api`, so no PAT pattern
   ever saw it: an admin-lite PAT could `tools/call` any
   MCP-enabled agent with arbitrary arguments — and could create
   or rewrite an agent with `mcp_enabled` + `automatic` approval
   to grant itself that execution. `/mcp/agents/*` is now
   session-only for every scope; agent create/update/import/
   duplicate/restore refuse PAT-set MCP exposure or automatic
   approval (ordinary draft agents unchanged). The read-only
   analytics MCP server now honours its documented read scope
   (its POST shape previously fell through to admin-lite-only);
   a notify-only token still cannot read it.
2. **PAT settings side doors.** The settings blob could repoint
   `gatewayAliases` (session-only on `/gateway/aliases`),
   `modelAliases`/`modelCombos`, `routingRules` +
   `routingCostCapUsd` (spend routing the budgets routes refuse),
   plant prompt-shaped settings (`ragTemplate`, `followUpPrompt`,
   `autocompletePrompt`, `titleTagsPrompt` — persistent
   instruction injection like `accountSystemPrompt`), and flip
   privacy/approval/spend/indexing keys (geolocation, analytics
   opt-in, memory extraction/review, web search, mail/file
   indexing, `agentMaxSteps`, `defaultMaxTokens`). All are
   session-only changes now (unchanged full-blob saves still
   pass). The personalization route was the twin for prompts,
   location and search/voice settings — same guard.
3. **PAT self-supplied confirmations.** Bulk memory forget/ops
   rode `confirm=true`; eval judge/draft egress rode
   `confirm_*_egress=true` (every prompt, reply and rubric to a
   PAT-chosen judge model); a failed regression gate could be
   overridden with the PAT's own reason. All three decisions are
   the owner's, in a session. Ordinary approved-suite runs,
   single-memory writes and gate-passing applies unchanged.
4. **Secret-scrub shapes.** Tailscale `tskey-…`, Airtable
   `pat….`, BIP32 extended private keys (`xprv…`), Nostr
   `nsec1…`, Bitcoin WIF private keys, and labelled home codes
   (alarm/door/garage/safe/locker, is/colon/combination forms)
   rode through both scrub lists. Home-code values must be
   numeric/combination-shaped, so "alarm code is required" and
   "safe combination is tricky" survive.
5. **Runs search LIKE wildcards.** `q=%`/`q=_` matched every run
   instead of the literal text; wildcards are escaped now.
6. **Docs-drift pin.** The fix20 README pin still asserted the
   round-20 milestone after the round-23 seam (pre-existing
   failure at base, found by running the neighbour suite) — pin
   follows measured truth.

## Verified clean (no change)

- Unauth sweep above; IDOR scan: every `db.get` in `api_routes`
  is owner-checked or parent-scoped (chat/message, media job,
  dataset/run, embed widget gate, workflow webhook token).
- SSRF: artifact external import and sitemap seeder resolve
  once, pin the connection, refuse redirects, cap bodies;
  sitemap children pass the same guard before fetching.
- XSS: print windows escape titles (size/margin are select
  values), row builders escape fields, gallery `src` is
  attribute-escaped; no new unescaped interpolation found.
- Races: password-reset, TOTP recovery and pairing claims are
  conditional updates (single winner); approval decisions are
  conditional transitions.
- Injection: no `extractall`/unsafe YAML/pickle in product
  paths; SQL f-strings are internal identifiers only.

## Tests

- New `tests/test_fix24_security.py`: 6 tests.
- Isolated (scratch `/dev/shm/s24sec`): new suite 6 passed;
  fix20–23 security suites 30 passed + 1 pre-existing stale-pin
  failure at base (fixed in group 6, re-run green);
  agent-MCP + eval-suites + settings + personalization + agents
  neighbours 39 passed.
- `py_compile` on all touched Python. No frontend change, so
  first-load is unchanged.

## Honest remaining

- A PAT with chat/admin-lite scope can still use tools inside a
  foreground chat turn (approval-gated for sensitive tools, as
  before) and run ordinary model-spend surfaces (chat, debate,
  research, media jobs) within budget caps — that is the scope's
  documented shape, not changed here.
- Verify/reset links with a bare token path segment are not
  scrubbed (too generic to pattern-match without eating ordinary
  URLs); query-form tokens already are.
- Owner laptop/phone retest pending a push he instructs;
  rounds 9+ local only. No zero-defect claim.
