# FIX7-SEC — security hunt (round 7)

Phases stopped, no new features/tools/functions/settings, fix only.
Base `430d5649`, branch `fix7-sec`, worktree
`~/workspace/sangam-fix7-sec`. Counts unchanged 729/4/0. No push,
no packaging, flagged items untouched, language held. No real
credentials used; every secret in probes/tests is synthetic.
`.venv-linux` never staged.

Hunt covered: auth/session, owner-scoping IDOR, CSRF, SSRF, path
traversal, XSS in rendering, secret leakage in logs/responses/
exports, rate limits, upload validation, SQL injection, unsafe
deserialization. FIX5/FIX6 fixes were not re-done; this round
went deeper into artifact-JSON rendering, remote-XML parsers,
owner scoping of stored prompts, and credential revocation.

## Decisions recorded

### Benchmark legacy rows stay hidden, not legacy-readable

`model_benchmarks` gains nullable `user_id` (Alembic
`f7sec1a2b3c4`, revising `f6rel1a2b3c4`; startup
`_add_missing_columns` covers existing databases). Unlike the
diagram-brand precedent, pre-fix rows (NULL owner) are **not**
legacy-readable: the row carries the user's prompt text, so
showing it to every account would keep the leak. A benchmark is
re-runnable; the owner re-runs it and the new row is stamped.
Seam note: if a parallel fix7 branch also adds a revision off
`f6rel1a2b3c4`, the coordinator must re-chain one of them —
`test_alembic_chain.py` enforces a single head.

### Password change revokes devices + API tokens

A password change is how an owner reacts to a possibly-known
password, so credentials minted under the old one no longer
survive it (the reset path already revoked them). Paired devices
and personal API tokens are revoked; the current session — and
the device making the request, if any — stays. TOTP stays: a
normal change is not account recovery and the authenticator is
still the owner's. The settings toast now says re-pair/re-create
is needed. Logout still does not unpair a device (unpairing is
its own Settings action); recorded under Remaining.

## Defects fixed

1. **Spreadsheet conditional-format colour XSS.**
   `conditionalStyles()` copied rule fill/font, colour-scale
   stops, data-bar/axis colours from workbook JSON verbatim into
   `style="..."` in grid and print rendering; a crafted colour
   could break out of the attribute. New `safeColour()` in
   `spreadsheet_core.js` accepts only hex, plain named, and
   numeric `rgb()/hsl()` colours; anything else is dropped
   (data-bar falls back to the default blue). Merge area in
   `data-merge` is now escaped; data-bar gradient alpha suffix
   only on 6-digit hex. Column widths were already
   numeric-clamped at normalize time.
2. **Poster layer style XSS.** `poster-canvas.js` interpolated
   layer geometry, colours, alignment, fit, font size and line
   height from poster artifact JSON into `innerHTML` styles.
   Render-side `safePosterColour` (hex only, matching the
   backend export validator) and `safePosterNumber`, plus
   align/fit allowlists, now gate every field; stage background
   too.
3. **Slide block style/attribute XSS.** `slide_editor.js`
   interpolated block id, geometry, alignment, size and crop
   from deck JSON. Ids are escaped, numbers coerced finite,
   alignment allowlisted.
4. **Tab title escaping (defense in depth).** Tab titles/icons
   can be restored from stored workspace state and were
   interpolated unescaped into the tab strip `innerHTML`; now
   escaped like every other label.
5. **Vision decompression bomb.** `analyze_image()` decoded
   with no declared-pixel cap (40 MiB body tier, tiny compressed
   PNG, enormous dimensions, RGB+L conversions). Now refuses
   over 40 MP before `load()`, matching everyday/poster/
   pixel-RAG. Pillow's own bomb limit is ~179 MP, well above
   Sangam's standard.
6. **XML ENTITY expansion in remote parsers.** ElementTree
   does not resolve external entities and this expat build has
   amplification limits, but internal entities still expand,
   and Sangam precedent is to refuse them. `kb_sync`
   (remote feed), `url_seeder` (remote sitemap) and
   `caldav_sync` (server REPORT reply) now refuse `<!ENTITY`
   like `web_extract`/`diagram_import`/`everyday` already did.
   Harmless DOCTYPE without entities still parses.
7. **Connector OAuth state predictable key.** State HMAC key
   material read `MASTER_KEY` from `os.environ` with a known
   constant fallback — and `.env` is read into settings, not
   exported to the environment, so the known fallback was the
   common path. Now reads `settings.MASTER_KEY`, else a
   per-process random key (nonces are in-memory, so restart
   already invalidated states; determinism bought nothing).
   Forging also needed a live server-issued nonce, so this was
   hardening, not a standalone bypass — still fixed.
8. **Benchmark prompt IDOR.** `GET /models/benchmarks` listed
   every account's runs including stored prompt text; the table
   had no owner column. Owner column + stamped creates +
   owner-scoped list and recommend aggregate (see Decisions).
9. **Attachment downloads cacheable.** Calendar `.ics`,
   diagram SVG/PNG, podcast audio, workflow-run JSON and the
   whole own-data export lacked `Cache-Control: private,
   no-store` (data export also gains explicit nosniff).
   Narrow fix only — FIX6's decision against blanket no-store
   stands.
10. **Hugging Face body/disk caps.** Repo inspect buffered the
    whole JSON reply (`resp.json()`); now streamed with a
    10 MB cap. GGUF download verified size only after the
    stream ended; now aborts and discards the partial as soon
    as received bytes pass the published size.
11. **OpenSearch hardening.** Suggestions used unescaped LIKE
    (`%`/`_` in the query acted as wildcards over the owner's
    own titles) and had no private cache headers; now literal
    `icontains(autoescape=True)` plus `private, no-store` /
    `no-referrer` on every response. Description XML now
    quote-escapes the Host-derived origin inside attributes.
12. **Password-change credential revocation** (see Decisions).

## Verified clean (no change)

- Unsafe deserialization: no `pickle`/`yaml.load`/`marshal`/
  `shelve` sink in backend production code; `eval`/`exec` hits
  are the security scanner's own payload strings and sandboxed
  programmatic tools. No `shell=True`/`os.system` user path.
- SQL injection: f-string SQL is internal DDL/PRAGMA/savepoint
  names; FTS clauses bind parameters.
- Archive/path traversal: skill-package and Office-zip guards,
  design-file serving, security-run downloads all already
  resolve-and-contain with owner checks.
- Public routes re-read: signed artifact download, chat share,
  published page, embed widget, workflow webhook, shared
  note/agent — capability tokens hashed/encrypted at rest,
  uniform errors, private headers, rate limits intact.
- CSRF: double-submit with SameSite=Strict; PAT/`x-api-key`
  exemptions cannot ride a cookie session (FIX4).
- SSRF: `ingest_url` pins validated IPs, refuses private
  targets and redirects; no `verify=False` anywhere. HF
  redirects are expected (CDN) on an operator-configured base.
- Upload validation, avatar magic bytes, body/rate-limit
  tiers, log redaction of token-bearing paths: intact.
- Markdown/mermaid/tool-embed rendering: DOMPurify chain,
  strict mermaid, sandboxed iframes intact.
- Data/workflow exports already scrub secret-like settings.

## Remaining (honest)

- **Vendored DOMPurify 3.2.4** is in ranges with published
  `SAFE_FOR_XML`/`SAFE_FOR_TEMPLATES` bypasses. Sangam enables
  neither option and never puts sanitized output in a rawtext
  context, so no exploitable condition was confirmed — but it
  should still be upgraded to a current fixed release in a
  dedicated dependency batch with integrity checks and
  markdown/mermaid regression runs. Python pins (cryptography,
  Pillow, httpx, litellm, …) likewise not bumped blind here.
- **CSP `unsafe-inline`** remains (FIX6 remainder): removing
  it needs a dedicated preview endpoint for sandboxed
  `srcdoc` artifact/design/React previews.
- **Plain-http LAN cookie** still cannot carry `Secure`/
  `__Host-` without TLS (FIX6 remainder); LAN TLS + banner
  remain the answer.
- **Workflow webhook HMAC** has no timestamp/replay window;
  idempotency key is optional. Changing the signing protocol
  would break existing callers, so it needs a versioned
  protocol decision, not a silent fix.
- **HF download with unpublished size** is still bounded only
  by the route's free-disk check and server behaviour; the
  known-size stream cap is the fix that cannot break
  legitimate large models.
- **Logout does not unpair** a paired device; unpairing stays
  a separate Settings action.
- Scrypt parameters unchanged (heavier parameters would hurt
  weak-laptop login and widen login-DoS; hashes carry no
  parameter version yet).
- Nothing here is claimed fixed on Abhishek's laptop until a
  push he instructs and his retest.

## Tests

New `tests/test_fix7_security.py` (12 tests): spreadsheet
colour sanitisation via Node, poster/slide/tab source pins,
vision pixel cap + small-image read, ENTITY refusal ×3 +
normal sitemap, OAuth state forgery with the old fallback,
benchmark owner scoping (own/other/legacy), export no-store
headers, HF oversize abort, OpenSearch literal/private,
password-change device+PAT revocation with session survival.

Affected subsets run isolated (scratch `/dev/shm/f7x`), all
passing: new fix7 security 12; fix6+fix5 security +
p7_11b preferences 32; alembic chain 3 (after re-chaining the
new revision onto the real head `f6rel1a2b3c4` — first attempt
revised the wrong parent and the chain test caught it);
connector acceptance + p7_16 local engines + vision + p3_38
kb_sync 61; p7_17 polish + p7_8 calendar + batch7 fit +
p25/p29 office 52; poster p10/p12 + slides p10 + tabs
verification 37. JS syntax checked with `node --check` on every
edited frontend file. Full suite not run in this branch; the
seam run owns that number.
