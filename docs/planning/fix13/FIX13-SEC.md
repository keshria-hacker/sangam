# FIX13 hunt — SECURITY + RELIABILITY (worker C)

Branch `fix13-sec`, base `d51b414f` (FIX12 final), worktree
`~/workspace/sangam-fix13-sec`. Phases stopped, no new
features/tools/settings/routes/tables, no push, `.venv-linux`
never staged, no frontend change. Flagged decisions (voice
cloning/FaceSwap/analytics/OS tweaking) untouched, language held.

## Defects fixed (8 groups)

1. **PAT authority through other doors** (`account_security.py`
   block patterns + route guards). Fix12 made MCP/skills/approvals
   session-only, but an admin-lite PAT could still: run code blocks
   (`/chat/code-run`, incl. the owner's Jupyter engine), write+run
   workspace files and git-commit (`/code-agent/*`), run/resume/
   replay workflows (email-send, skill, file-write and
   saved-integration-secret-as-Bearer steps), single-step nodes
   (playground/test-node), fire automations/triggers, queue night
   work, send an email draft by self-supplying `confirm=true`,
   mint share links (chat/agent/quick-note/devqa), signed artifact
   URLs and distribution pages/embeds, download HF models, run
   backups, repoint watched folders / calendar subscriptions,
   set devqa webhook/services, flip feature presets, import
   settings (`/user/data-import`), execute hunt plans, drive the
   security browser, and claim legacy files/designs. All
   session-only now; pause/cancel of a run, reads and ordinary
   admin-lite writes unchanged.
   Route-level, because a draft must not become a planted job:
   PAT workflow create/update/restore refuses dangerous steps
   (skill/agent/file-write/sub-workflow/email-send/external-notify/
   saved-secret HTTP, subgraph-flattened) and enabled non-manual
   triggers, and PAT-created workflows never receive the webhook
   token/secret (minted unshown, so the token cannot run its own
   draft through the public webhook). PAT automations/triggers
   stay disabled drafts (webhook triggers refused outright).
   LAN flags, custom CSS, voice/graph engine URLs and the account
   system prompt are session-only to *change* in settings /
   personalization; unchanged values still save.
2. **Workflow file steps read/wrote secrets** (`workflows.py`):
   the workspace root defaults to the install folder and
   `_workspace_path` had no secret-name refusal, so a file_read
   step could pull `.env` into the run record and file_write
   could plant `.git/hooks`. Secret-like basenames and `.git`
   parts now refused on the resolved target (symlink-safe);
   `.example`/`.sample`/`.template` stay readable.
3. **Custom-CSS sanitizer bypass** (`personalization.py`): the
   regex saw raw text, so `\75rl(https://…)`, `@\69mport`,
   `u/**/rl(…)`, `url\28…` and `image-set("https://…" 1x)` all
   passed (probe-verified). Checks now run on a normalized form
   (comments stripped, CSS escapes decoded) and cover
   `image-set(`/`cross-fade(`; the original chunk is kept only
   when its normalized form is clean.
4. **Secret scrub shapes** (`response_events.py` + `contracts.py`,
   mirrored): Discord bot token, AWS session token, Mapbox
   `sk.eyJ`, Mailchimp, Vault, Doppler, Atlassian, Airtable,
   HubSpot, WooCommerce, Matrix, PlanetScale, Grafana, New Relic,
   Contentful, Notion legacy, ClickUp, Cal, Trigger.dev,
   LangSmith, Pinecone, Tavily, Jina, Voyage, Firecrawl,
   Fireworks, ElevenLabs-style `sk_`, Replicate, Modal, Supabase
   `sb_secret_`, PubNub, Terraform, Pulumi, 1Password `ops_`,
   MessageBird, Telnyx, ImageKit, W&B, Salesforce, Ghost, Zhipu,
   Fly `FlyV1`, Inngest, Asana and peers rode through both lists
   bare. IBANs (ISO 13616 mod-97 validated, so lookalikes pass)
   added to PII redaction. Prose and commit hashes still pass.
5. **scrypt on the event loop** (`auth.py`): one hash measured
   ~400 ms on this VM; inline, every login attempt froze the
   whole app (chat streaming included), and an unauthenticated
   caller rotating usernames — unknown users burn the dummy hash
   too — could saturate the loop despite per-username lockout.
   Register/login/change/forgot/reset hashing now runs in worker
   threads.
6. **Auth write amplification** (`auth.py`): PAT/device
   `last_used_at` committed a write on *every* request before the
   handler ran (SQLite lock contention on the hot path) — now
   throttled to once a minute, best-effort. Expired-session
   cleanup (every login/register) is one bulk DELETE instead of
   load + delete per row.
7. **Zip declared-size lie** (new `zip_safety.py`; `document.py`,
   `spreadsheet.py`, `skills/docgen.py`, `skills/package.py`):
   every zip-bomb guard trusted the central directory's declared
   uncompressed size. Probe: a 195 KB archive declaring 10 bytes
   inflated 200 MB in memory (394 MB RSS) inside `ZipFile.read`
   before the CRC check refused it. Actual inflation is now
   stream-validated against the same budgets before any parser
   reads a member, member reads are bounded, and skill-package
   extraction streams with an actual-byte cap instead of
   `extractall`. Cost: office files inflate twice, bounded by
   the existing caps.
8. **Single-use claim races** (`account_security.py`, `auth.py`):
   recovery-code use, TOTP counter advance and password-reset
   token use were read-check-write, so two concurrent
   presentations both succeeded. Each is now a conditional
   UPDATE whose rowcount arbitrates; the loser is refused.

Checked and found OK (no change): SSRF pinning core, calendar
subscription fetch, voice/graph local-only URL checks, embed
chat caps/origin allowlist, public webhook token hashing, IDOR
candidates (all owner-checked), markdown DOMPurify + image
gating, image pixel caps, HF download checks, CSRF double-submit
+ canonical path, session cookie flags.

## Tests

`tests/test_fix13_sec.py` — 12 tests (PAT block/allow battery,
PAT workflow/automation/trigger/settings guards at API level,
workflow file-step secret refusal, CSS bypasses, scrub shapes
both lists + IBAN, off-loop hashing thread identity, touch
throttle, lying-zip refusal across document/docgen/xlsx/package,
concurrent recovery-code claim exactly-one-wins).
Related suites isolated, all green: fix13 + redaction +
personalization 35; fix12-sec + fix11-security 21; fix10 + fix9
security 19; auth + account-security + fix13 114 passed before
one mock-shape test was updated to the bulk-DELETE contract
(`tests/test_auth.py` CleanExpiredSessionsTests, re-run green);
workflows + automations + document 149; sheet + settings 130
passed with 2 pre-existing failures on base
(`test_extensibility_settings` theme-token count 50 vs pinned 49
in untouched `schema_migration.py` — seam/UI item, not this
branch). One combined run hit the 540 s isolated-runner cap
under parallel-worker load and was re-run in chunks above.

## Residuals / honest limits

- No zero-defect claim; owner laptop/phone retest is the real
  proof. Nothing here ran on his devices.
- Model-mediated agent/chat/crew runs remain PAT-reachable
  (approval-gated; chat scope already could). Spend-only runs
  (eval/media) and SSRF-guarded ingest stay allowed. A read-scope
  PAT still reads broad owner data by design; admin-lite still
  does ordinary writes. Only execution/send/publish/mint/persist
  surfaces became session-only or draft-only.
- `_xlsx_add_x14` copies members of Sangam-generated export bytes
  (internal data, not an attacker file) without a cap.
- No push. Parent integration (seam) still required.
