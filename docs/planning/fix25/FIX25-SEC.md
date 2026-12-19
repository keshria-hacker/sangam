# FIX25-SEC — fix-and-perfect round 25, security white-box

Base `4f8299dc` (729/4/0), branch `fix25-sec`, worktree
`~/workspace/sangam-fix25-sec`. Phases stopped, no new features, no
push/ZIP, flagged decisions untouched. Synthetic secrets only.

## Method

- PAT door audit: eager registration (`SANGAM_LAZY_ROUTES=0`),
  live route table walked (2,727 routes), every admin-lite-allowed
  mutation traced for execution/send/publish/credential/confirm
  shapes; scope semantics checked against the Settings labels.
- Read-through: LIKE/icontains scan across `api_routes`, both
  secret-scrub lists plus the PII list against ~90 synthetic
  shapes, public-router surfaces, SSRF fetch paths (pinned
  ingest guard, HF download), markdown/DOMPurify chain,
  insertAdjacentHTML/href/src interpolations, CSV writers,
  zip/YAML/pickle/shell greps.

## Defect groups fixed (4)

1. **PAT scope fail-open (notify-only read everything).** The
   notify scope is documented and labelled in Settings as "post
   notifications into your Sangam inbox; nothing else", yet the
   safe-method fall-through in `pat_allows` handed a notify-only
   token read access to every GET in the API (chats, files,
   memory, settings), `/v1` model listing and `/auth/me`.
   Unknown and empty scope lists got the same. Read is now a
   grant borne only by read/chat/admin-lite (combinations keep
   their read); notify-only can still only `POST /api/notify`.
   A corrupt/unparseable `scopes_json` also degraded to
   `["read"]` in enforcement and in the token list — both now
   fail closed to no scopes.
2. **PAT owner-verdict doors.** `POST /decisions/{id}/confirm`
   and `POST /ledgers/abstention/{id}/verdict` record the
   user's own judgement — the ground truth calibration is
   measured against. An admin-lite PAT could confirm/correct
   decisions and record outcomes, falsifying that record (the
   approve/decide precedent). Both are session-only now;
   asking/reading decisions is unchanged.
3. **Saved-prompt search LIKE wildcards.** `q=%`/`q=_` matched
   every saved prompt instead of the literal text (the
   runs-search precedent, FIX24-SEC). Wildcards are escaped.
4. **Secret-scrub + labelled-PII shapes.** Wi-Fi/network/WPA/
   PSK keys (is/colon/space forms), bare OTP/2FA/authenticator/
   ATM-pin codes, `pwd`/`passcode` space form, secret/security
   answers, plural backup/recovery code lists (every code, not
   just the first), space-spelled key labels (`private key
   0x…`), and Bitbucket `ATCTT`, Meta `EAAG`, Kaggle `KGAT_`
   prefixes rode through both scrub lists. Labelled passport /
   driving-licence / voter / IFSC numbers kept their letter
   prefix in the PII list (the phone pattern ate the digits
   first); they now run before it and redact whole. Values must
   still look secret-shaped, so "network key is required",
   "otp is required", "private key file" and "passport is
   required" survive.

## Verified clean (no change)

- SSRF: pinned ingest guard resolves once, checks every
  address (CGNAT included), pins the connection, refuses
  redirects/credentials/control chars; HF inspect/download are
  operator-base, capped, size/SHA/magic-verified.
- XSS: markdown chain is marked → DOMPurify (class attr only)
  → image gating → external-link retargeting; mermaid
  `securityLevel: 'strict'`, KaTeX `trust: false`; sampled
  `insertAdjacentHTML`/href/src sites escape or use `webLink`
  (http/https, no userinfo).
- Injection: no `shell=True`/`extractall`/unsafe YAML/pickle in
  product paths (security_poc fixtures only); CSV writers all
  pass cells through `csv_safe_cell` or the budget `_csv_cell`.
- PAT execution doors from earlier rounds still hold (agent
  MCP, settings side doors, confirmations, triggers/workflows/
  automations route guards, proposal apply requires a
  session-approved proposal).

## Tests

- New `tests/test_fix25_security.py`: 6 tests.
- Isolated (scratch `/dev/shm/f25sec2`, restart-drain finish):
  new suite 6 passed; neighbours (fix24/fix23/fix22 security,
  p7_2 account security, security redaction, response events,
  p29 perf stress, p7_11 prompts) 83 passed, 0 failed.
- No frontend change, so first-load is unchanged.

## Honest remaining

- A PAT with chat/admin-lite scope can still use tools inside a
  foreground chat turn (approval-gated for sensitive tools) and
  run ordinary model-spend surfaces within budget caps — the
  scope's documented shape, unchanged.
- Bare vendor keys with no distinctive prefix (e.g. a raw
  40-char Cloudflare token with no label) are still not
  pattern-matched; labelled forms are.
- Owner laptop/phone retest pending a push he instructs;
  rounds 9+ local only. No zero-defect claim.
