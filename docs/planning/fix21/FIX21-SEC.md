# FIX21-SEC — fix-and-perfect round 21, security + content plain-language

Base `5efb76b0` (729/4/0), branch `fix21-sec`, worktree
`~/workspace/sangam-fix21-sec`. Phases stopped, no new features, no
push/ZIP, flagged untouched, language held. Synthetic secrets only.

## Method

- Read-through: frontend `innerHTML`/href/src interpolations
  (risky-field heuristic + manual trace), fixed-host URL building
  in the backend (every `https://host/{...}` interpolation and
  `quote()` call), `db.get`/select-by-id IDOR scan across
  `api_routes` (parent/owner checks traced), both secret-scrub
  lists + PII list against synthetic shapes, auth login/register
  flow, beginner-facing jargon grep, README/docs numbers against
  `scripts/count_docs_numbers.py` (111 modules, 1,352 endpoint
  rows, 188 tables, Alembic 77 — all match).

## Defect groups fixed (6)

1. **Fixed-host SSRF path traversal.** GitHub owner/repo shapes
   accepted `..` segments in four places — automation-integration
   target (`../..` passed `[\w.-]+/[\w.-]+`, POSTing with the
   stored token outside `/repos/`), connector issue id
   (`../..#1`, PATCH likewise), skills importer owner/repo/skill,
   and the CI-status fetcher interpolated raw request-body
   repo/commit with the env token. All now validate (owner: no
   dots; repo: never `.`/`..`, `.github` still allowed; commit:
   plain ref/sha, refused before any request). Stored legacy
   integration rows are re-validated at send time. Connector item
   ids were quoted with `quote()`'s default `safe="/"`, reaching
   subpaths on fixed provider hosts — now `safe=""`.
2. **Secret-scrub + PII gaps.** Compound space labels
   ("session token X", "client secret X", "api-key X"),
   "secret/private key is X", "bearer: X", `PGPASSWORD=`/`pass=`,
   and cvv/2fa/auth/login codes rode through both scrub lists;
   values must still look secret-shaped, so "session token
   expired", "client secret is required", "pass=true" survive.
   IPv6 addresses were not PII-redacted (IPv4 was); the pattern
   requires the `::`/7-colon shape with a non-letter boundary,
   so times, MACs, `openai::gpt-5` and `std::vector` survive
   (both caught by neighbour tests/probes before commit).
3. **Feed-link userinfo + slide tracker fetch.** Knowledge feed
   entries used a scheme regex, so `https://trusted@evil` passed
   and the entry title hid the real host — now `webLink()` like
   every other outbound link. Slide pictures rendered any deck
   `src`; a model/imported deck with an https src fetched an
   external tracker on open despite the editor's "nothing is
   fetched" promise (its own inserts are `data:image/jpeg`).
   Only embedded raster pictures render now; anything else shows
   its alt words with a plain note, deck data untouched.
4. **Notebook backlinks IDOR defence.** Index rows were
   notebook-scoped but the note fetch was by id alone; it is now
   scoped to notebook + owner, so a stray index row can never
   surface another notebook's note.
5. **Plain language.** Watched-folders hint ("re-ingested",
   "auto-poll interval", "mark a source stale", "bucket
   sources"), fit ("Embeddings model — not runnable" → "Search-
   matching model (embeddings) — it cannot chat"), eval
   ("Import corpus" aria → "Import a memory test file"),
   settings toast ("embedding:" → "search matching:"), backend
   details ("2 MB ingestion limit", "Redirects are not followed
   for ingestion", "Give a chunk_index or element_id").
6. **Docs drift.** README "Latest milestone" still said round 19
   after the round-20 seam — now round 20 (28 groups, 10,285
   passed-equivalent, 448,434 B, journeys 41/41). The docs-drift
   pin still asserted the CODEX head was round 19/30 groups
   (pre-existing failure at base, found by running the neighbour
   suite) — pin follows measured truth; the fix20 README pin
   likewise.

## Verified clean (no change)

- IDOR scan: every other `db.get`/select-by-id in `api_routes`
  is owner-checked or parent-scoped (chat/message, group,
  workflow/run, notebook transform, trigger, share snapshot).
- Auth: login lockout + dummy-hash timing burn + TOTP gate,
  register first-account-only under lock, token lookups by hash.
- SSRF fetch paths from round 20 still hold (ingest/crawl
  pinned, GitHub kb_sync fixed host no-redirect, notify/
  automation posts do not follow redirects); pack feed is
  operator-env only, no route takes a feed URL.
- First load unchanged 448,434 B gz (all touched JS is lazy).

## Tests

- New `tests/test_fix21_security_content.py`: 12 tests.
- Isolated (scratch `/dev/shm/sangam-fix21-sec`): new + fix20-sec
  + security_redaction + p3_29 integrations + p3_43 run
  verification = 81 passed; p8_conn2 + p3_18 notes + p10 slides
  + docs_routes_drift = 35 passed after the stale-pin fix
  (1 pre-existing failure at base, fixed in group 6).
- `node --check` on all touched JS; py_compile on touched Python.

## Honest remaining

- Slide decks with external picture URLs now show alt text
  instead of the picture — deliberate (no fetch on open); the
  deck data and exports are unchanged.
- Owner laptop/phone retest pending a push he instructs;
  rounds 9+ local only. No zero-defect claim.
