# FIX12 hunt — SPEED + RELIABILITY + SECURITY (worker C)

Branch `fix12-sec`, base `8efc36a0` (FIX11 final), worktree
`~/workspace/sangam-fix12-sec`. Phases stopped, no new
features/tools/settings/routes/tables, counts unchanged 729/4/0,
no budget raised, no push, `.venv-linux` never staged, no frontend
change (first-load pin re-asserted; fast answers + mobile
protected). SQL counts, thread identity and cache-hit counts are
the evidence; wall figures and owner laptop/phone numbers are not
claimed.

## Defects fixed (9 groups)

1. **PAT execution authority** (`account_security.py`): `/tools`
   was session-only, but an admin-lite PAT could register an MCP
   server with an arbitrary stdio command and self-approve the
   exact-command confirmation, install/update/remove/run/bootstrap
   skills, decide human approval gates (`approve`/`decide`/
   `always`/`answer`, voice approval), and rewrite tool
   permissions. All session-only now; reads and ordinary
   admin-lite/chat/notify writes unchanged.
2. **Secret scrub shapes** (`response_events.py` + `contracts.py`,
   mirrored): Supabase/Resend/Linear/Notion/Figma/Sentry/Fly/
   Render/Netlify/Cloudflare/Heroku/Discord-mfa/Twitch/Twilio/
   Mailgun prefixes, password hashes (bcrypt/argon2/crypt),
   PHPSESSID, npmrc `_authToken`, GCP `private_key_id` rode
   through both lists bare. Prose still passes.
3. **Motion on the loop** (`motion_explainer.py`,
   `motion_routes.py`): engine detection spawned up to three
   30 s interpreter probes per studio GET/render selection (now
   60 s cache keyed by interpreter, copy returned); ffprobe,
   per-step ffmpeg storyboard extraction (≤12 × 120 s), scene
   write and temp cleanup ran on the event loop — worker threads
   now, clamp/t=0-fallback semantics unchanged.
4. **Run-file snapshots** (`run_file_snapshots.py`): whole-file
   hash + `git rev-parse` + unbounded second `read_bytes()` on
   the loop, hash/content could disagree if the file grew;
   symlink targets skipped the run-total cap; `list_snapshots`
   loaded every content blob to list metadata; restore hashed/
   wrote on the loop. One streamed pass in a thread (hash all,
   retain ≤1 MiB), unified caps, light-column list.
5. **Bulk cascade deletes** (notebooks, eval suites, eval
   datasets): full child-row loads + ORM delete per row → one
   bulk DELETE per table, no child SELECT. Artifact retention
   prune: id-only select, chunked bulk version/KV/artifact
   deletes, and the reproduce-manifest/render-check entries it
   used to leave behind forever are dropped in one store rewrite
   each (`delete_manifests`/`delete_render_checks`), off-loop.
6. **Email sync** (`email_inbox.py`): parse on the loop, select +
   flush per message, attachment select/ORM-delete per update;
   reconcile loaded full bodies. One parse thread pass, chunked
   preload, bulk attachment delete, two flushes total;
   id/uid-only reconcile with bulk deletes. (Flush order matters:
   messages flush before replacements are added — no ORM
   relationship orders the inserts.)
7. **Job recovery** (`job_recovery.py`): full-row load of every
   pending/running row + UPDATE per row → id/stamp-only reads,
   chunked bulk conditional updates; fresh/awaiting rows and
   the finished-meanwhile-wins guard unchanged.
8. **Pack feed** (`pack_updates.py`): `file://` branch read
   unbounded (HTTP was capped), non-UTF-8 raised past the
   handler, deeply-nested JSON raised `RecursionError`. Same
   2 MiB cap and plain failures now.
9. **Heavy sync endpoints on the loop** (security-review
   scan/PoC/benchmark; skills install/update/remove/dry-run/
   verify/scan/checks/conformance/checklist/changelog/recommend/
   stack-suggest/stack-install/registry-audit/docgen/propose/
   trigger-eval; deep-routes skill creator + curated import
   network fetch): worker threads now. Pending-run invalidation
   stays on the loop (asyncio gates). Registry reload builds the
   new map beside the old and swaps once, so off-loop reload
   never shows concurrent readers an empty registry.

## Measurements

- Email upsert, 30 messages with attachments: ≤12 SQL statements
  (was ~2 per message + per-attachment deletes).
- Job recovery, 40 stale rows: ≤6 UPDATEs, no `input_json` in
  any SELECT (was 40 UPDATEs + full rows).
- Notebook delete (60 children) / eval-suite delete (60
  children): ≤8 DELETEs and zero child-table SELECTs.
- Motion detect: second call within 60 s spawns zero probes.
- First load: unchanged, ≤448,600 B gz pin re-asserted
  (budget 455,000; no frontend files touched).

## Tests

`tests/test_fix12_sec.py` — 11 tests, all pass isolated.
On base `8efc36a0` the same file: 9 failed, 2 passed (bulk-delete
behaviour + first-load pin, both since tightened/expected).
Related suites isolated: fix11/fix10/fix9 security + redaction +
account security 57 passed; fix11 perf + motion + file-restore +
email 53 passed/4 skipped; distribution + skill registry 23
passed (1 pre-existing failure in `test_fix10_perf` first-load
pin 447,500 vs measured 448,483 — stale pin superseded by the
FIX11 pin, no frontend change here; seam item); eval suites +
artifacts + artifact-KV 34 passed; batch5 skills + security-review
PoC + deep skills 59 passed.

## Residuals / honest limits

- No zero-defect claim; owner laptop/phone retest is the real
  proof. Nothing here ran on his devices.
- A read-scope PAT still reads broad owner data by design;
  admin-lite still does ordinary writes. Only execution
  authority / approval / credential surfaces are session-only.
- Motion detect cache can lag a manim install by ≤60 s.
- No push. Parent integration (seam) still required.
