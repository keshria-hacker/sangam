# Operator runbook — running Sangam

**Written:** 2026-12-07 (stabilisation batch 13, D-STAB13-11). **Updated:** 2026-12-08 (Phase 2D batch FIN-9, final pass — §0 stable-version row, §8 theme troubleshooting); counts refreshed 2026-12-14 (Phase 18 P18-DOCS at Phase 17 close: 29 feature tabs, 1,317 `/api` routes, 111 route modules, 64 Alembic revisions, 182 tables). Every command below
was verified against the code this session (`--help` output, module docstrings,
and the route/handler code cited). This is the single "operating Sangam" doc:
backup/restore, quarantine, adoption, retention clocks, the orphan-chunk sweep,
and the provider-keys rollback rehearsal. The full design record is
`docs/planning/LEGACY_OWNERSHIP_MIGRATION_PLAN.md`; the architecture context is
`ARCHITECTURE.md` §6.6/§3.2. The user-facing map of the app — rail destinations,
the 29 feature tabs, destination sections, and Settings categories/sections —
is `ARCHITECTURE.md` §4.2 (Information-architecture map, Phase 2C REF-14).

Sangam is a single-user, self-hosted app (SQLite + ChromaDB, no admin role).
There is no admin UI for any of this: operator work happens on the host, against
a **copy** of the database where the tool says so, and with the app stopped where
a tool says so. Nothing here guesses an owner, silently re-owns a row, or deletes
without an explicit `--confirm`.

## 0. Where things live

| Thing | Path |
| --- | --- |
| Stable version | v1.0.0 — `APP_VERSION` in `mainfiles/backend/config.py` (currently `1.0.0`, the same value `GET /api/about` reports). A self-hosted deployment can set `DEPLOYMENT_UPDATE_VERSION=1.1.0` in its backend environment or `.env` to announce a newer approved release. See §8 for theme troubleshooting on the stable build. |
| Start the app | `python start.py` from the repo root — creates `.env`/venv, installs deps, launches the backend + the frontend (frontend via `scripts/serve_frontend.py`, gzip; see README.md) |
| SQLite database | `mainfiles/history/sangam.db` (gitignored) |
| Uploads | `mainfiles/uploads/` (plain uploads at the root; `media/` sidecars; `design-systems/` contracts) |
| Vector index | ChromaDB dir (`CHROMA_DB_PATH`, default under the data dir) |
| Logs | `mainfiles/logs/app.log` (loguru, rotating) |
| CLI | `mainfiles/cli.py` — run as `python -m cli …` from `mainfiles/` |
| Legacy tools | `mainfiles/backend/legacy_quarantine.py`, `mainfiles/backend/legacy_adoption.py` — run as `python mainfiles/backend/<tool>.py …` from the repo root |
| Sweep / rehearsal | `scripts/prune_orphan_chunks.py`, `scripts/rehearse_provider_keys_rollback.py` — run from the repo root |

## 1. Backup and restore

Backup is CLI-only: the whole-database export endpoint (`GET /system/backup`)
was removed in the Dec-4 Phase 5 batch because it exported the whole DB to any
authenticated user and no admin role exists to gate it.

```bash
cd mainfiles
python -m cli backup <output.zip>            # SQLite (consistent copy via sqlite3 backup API) + uploads tree
python -m cli restore <backup.zip> --data-dir <dir> [--confirm]
```

- Restore replaces the data directory's database + uploads **while the server is
  stopped**. It refuses to run against a live database directory without
  `--confirm`, and it never touches a running server's open handles itself.
- Before any significant change, copy the live SQLite file and record its SHA-256
  (the inventory/quarantine precedent: a read-only review proves nothing changed
  by hash). See `docs/planning/ROLLBACK_PLAN.md` for the full rollback procedure.
- Auth for the CLI's server commands: `SANGAM_TOKEN` env (Bearer);
  `SANGAM_URL` env (default `http://127.0.0.1:8001`).

## 2. Retention review (quarantine) — legacy rows

The quarantine tool reviews ownerless ("legacy") rows and disk artefacts and
removes them only when eligible. It runs against a database **copy**, never the
live file, and never learns `CHROMA_DB_PATH` — so it cannot delete vector chunks
itself (see §4).

```bash
python mainfiles/backend/legacy_quarantine.py review <copy.db> --retention-days <N> [--uploads-dir <dir>] [--designs-dir <dir>] [--review-dates <dates.json>] [--output report.json]
python mainfiles/backend/legacy_quarantine.py remove <copy.db> --report report.json --category <cat> --row-id <id> --retention-days <N> --confirm
python mainfiles/backend/legacy_quarantine.py set-review-date <copy.db> --review-dates <dates.json> --category <cat> --row-id <id> --effective-created-at <YYYY-MM-DD> --retention-days <N>
python mainfiles/backend/legacy_quarantine.py clear-review-date <copy.db> --review-dates <dates.json> --category <cat> --row-id <id>
```

Rules that matter:

- **Review is read-only.** It lists rows by category with a retention clock; it
  never deletes, never claims, never re-owns.
- **Clocks:** a row is eligible only when its clock (record `created_at`, or an
  operator-set review date for timestamp-less rows) is older than
  `--retention-days`. No clock is ever invented from file mtime.
- **Timestamp-less rows** (`media_disk`, `uploads_disk`, `design_projects` orphan
  dirs) have no clock until an operator sets one with `set-review-date`. The
  dates live in a JSON file (`{"version": 1, "dates": [...]}`) passed as
  `--review-dates`; setting a date is non-destructive (it only makes the row
  eligible for a later `--confirm`ed removal). A record timestamp always wins
  over an operator date.
- **Remove discipline:** exactly one reviewed, eligible row per call; audit-first
  (one transaction, audit row committed before the unlink); `--confirm` required;
  `--uploads-dir` / `--designs-dir` must match the review's; removal refuses when
  the report applied dates but no `--review-dates` was given, or when the reviewed
  operator date differs from a fresh recompute.
- **Categories:** `uploaded_files`, `uploads_disk`, `chats`, `messages`,
  `chat_generated_media`, `media_disk`, `design_projects`. Removable, one row at
  a time: `uploaded_files`, `uploads_disk`, `chats`, `media_disk`,
  `design_projects` (the rest are listed, not removable through this tool).
  Orphan design dirs are listed under `design_projects` and were historically
  never eligible/removable; the Dec-4 decision extends the operator-date
  mechanism to them (see the migration plan §5).
- **Asymmetry to know:** removing an `uploaded_files` / `uploads_disk` row reports
  `chunks_removed: False` plus a note naming the sweep (§4). The CLI cannot
  delete Chroma chunks; chunk removal is a separate, later operator step.

## 3. Adoption — giving inferable legacy rows an owner

Adoption is for rows whose owner is **inferable** (a foreign-key chain reaches an
owned project or chat). It never guesses: only rows in a reviewed dry-run report
are adopted, exactly as listed.

```bash
python mainfiles/backend/legacy_adoption.py dry-run <db> [--output report.json]
python mainfiles/backend/legacy_adoption.py adopt <db> --report report.json --confirm [--output result.json]
python mainfiles/backend/legacy_adoption.py rollback <db> --adoption result.json --confirm [--output rollback.json]
```

- `dry-run` opens the database read-only and reports inferable rows.
- `adopt` adopts exactly the rows in the report; `--confirm` required.
- `rollback` restores exactly the rows one adoption adopted.
- Unknown rows (no owner, no inferable link) are never adopted — they go through
  the quarantine review (§2) or stay legacy-readable indefinitely.

## 4. Orphan Chroma chunks — the sweep

Retrieval can never return a chunk whose `file_id` has no `uploaded_files` row
(every retrieval path selects file ids from SQL first), so orphan chunks are
inert garbage — but they are garbage worth removing.

```bash
python scripts/prune_orphan_chunks.py <db> [--chroma-dir <dir>] [--confirm]
```

- Without `--confirm` it is a dry run: it reports what it would delete and
  deletes nothing.
- It reads live `uploaded_files` ids read-only, lists chunk `file_id`s from the
  `document_chunks` collection, re-checks each candidate against the DB
  immediately before deleting it, and reports a JSON summary (live files, chunk
  file ids, orphans, deleted, skipped-live, failed).
- It refuses a missing DB file or a DB without the `uploaded_files` table
  (exit 2, never "no live files") and exits 1 when a chunk delete fails.
- Run it when no upload is in flight (ideally with the app stopped): upload
  indexes chunks *before* the row commit, so a sweep running mid-upload could
  delete a just-indexed file's chunks. The consequence is bounded (the row keeps
  its `extracted_text`; retrieval falls back to full-text stuffing), but the
  practice is to avoid the window entirely.
- The HTTP owner-delete path is the opposite of the operator path: it deletes
  chunks and fails closed with 503 `file_cleanup_pending` (file stays
  `deletion_pending`, delete is retryable) rather than orphaning chunks.

## 5. Provider-keys rollback rehearsal

The `provider_keys` table was rebuilt once (composite `(provider_id, user_id)`
PK); the reverse rebuild is rehearsed, not improvised:

```bash
python scripts/rehearse_provider_keys_rollback.py [--db /tmp/sangam-rollback-rehearsal.db] [--keep]
```

It builds a scratch database, runs the reverse rebuild, and verifies the result.
`--keep` keeps the scratch DB for inspection. The full procedure (forward shape,
reverse SQL, preconditions) is `docs/planning/ROLLBACK_PLAN.md` §1.1.

## 6. Schema: what the operator needs to know

- The live schema path is startup migration: `init_db` runs
  `Base.metadata.create_all`, then `_add_missing_columns` (ALTERs) and
  `_rebuild_provider_keys_pk`. Startup never runs Alembic.
- The Alembic chain (`mainfiles/backend/migrations/versions/`, 64 revisions,
  single head `p17cap1a2b3c`) is a verified mirror of the same schema (182 tables).
  `alembic upgrade head` on an empty database must produce exactly the
  `create_all` schema; `alembic stamp head` is the documented way to adopt
  Alembic tracking for a database built by `create_all`.
- Never hand-edit the live database. Copy it, run the tool against the copy, and
  verify by hash before and after.

## 7. Hook queue + phone approval — the shared files

External-agent approvals flow through two processes that must share one file
each (stabilisation batch 14, D-STAB14-1/D-STAB14-9 — before that fix the HTTP
routes built a fresh in-memory store per call and a token issued by one call
was unknown to the next):

- **Hook queue:** the agent-side hook monitor (`python -m backend.hook_monitor`,
  reads stdin hook lines) enqueues into `mainfiles/history/hook_queue.json`
  by default; the HTTP routes (`GET /teams/hooks/queue`,
  `POST /teams/hooks/queue/decide`) read the same file. Override with
  `SANGAM_HOOK_QUEUE_PATH` (same value for both sides).
- **Phone tokens:** the HTTP routes (`POST /teams/hooks/phone/issue`,
  `POST /teams/hooks/phone/consume`) share
  `mainfiles/history/phone_approval_tokens.json` by default; override with
  `SANGAM_PHONE_APPROVAL_PATH`. The file holds token *hashes* only, never raw
  tokens. A token is single-use and bound to one approval + request
  fingerprint; a consume that passes the token check but fails the queue
  decide (empty queue, stale head) **releases the token — it is reusable for
  the next head, not burned** (Phase 2D FIN-8, D-FIN8-3: both failure shapes
  probed, second consume with the same token succeeds, single-use intact).
  The only unrecoverable window is a process crash between consume and
  decide (recorded in D-OPT5-3).
- Both files live in `mainfiles/history/` (gitignored, next to `sangam.db`).
  All three JSON stores (`hook_queue.json`, `phone_approval_tokens.json`,
  and `feature_flags.json`) go through `backend/json_store.py::atomic_update`
  (re-read fresh inside the lock, tmp+fsync+rename), so concurrent writers
  cannot lose each other's updates — the cross-process repro loses **0 of
  200** enqueues/toggles (Phase 2B OPT-9 for the queue/phone stores, Phase 2D
  FIN-8 D-FIN8-1/D-FIN8-2 for `feature_flags.json`, whose `_load` also
  re-reads when the file's stat changes, so a reader process sees another
  process's toggles). The file is never torn, and no approval/token is lost
  to interleaving.
- The `hook_approvals` / `phone_approval_tokens` DB tables exist as the
  durable-row fallback (batch 6); the live path is the shared files above.

## 8. Theme troubleshooting (Phase 2D Theme Studio — stable v1.0.0)

Appearance lives in Settings → Appearance → Theme Studio. Everything below
is per-account, stored in `user_preferences.settings_json`, and applied live
with no reload (`sangam:settings-changed`); there is no theme state on disk
to repair by hand.

- **A theme import is refused.** Import refuses the whole file with a named
  error, never silently drops a field: the envelope must be
  `{"kind":"sangam-theme","version":1,"name","theme","tokens"}` (plus the
  optional `accent` preset name) — a wrong `kind`/`version`, an unknown or
  extra field, an unknown token, or a value of the wrong kind is refused.
  Fix the named field in the JSON and import again; nothing is stored from
  a refused import. The same rules apply to a saved theme created in the
  Studio (`docs/extensions/CONTRACT.md`).
- **A saved theme applies with the wrong accent.** A saved theme carries the
  optional `accent` preset name active when it was saved; a theme without
  it (every FIN-2 theme) leaves the current preset untouched on apply —
  that is by design, not a failed apply. A custom accent travels inside
  `tokens['--accent']` and wins over the preset. To change the accent of
  an old theme, apply it, pick the accent, and save it again under a new
  name (names are unique case-insensitively).
- **The contrast guard "refuses" a colour.** It never rejects anything:
  derived `--accent-soft` / `--on-accent` pairs always clear WCAG AA
  (4.5:1) by construction, and an explicit low-contrast pair only shows a
  live warning in the Studio ("below the 4.5:1 WCAG AA minimum"). The
  finish gate's item 8 probes every saved theme the same way. If a user
  reports a warning they cannot clear, the value is theirs — point them
  at the per-token reset, not at the validator.
- **Reset path.** Per-token (the token's reset control), per-group ("Reset
  \<Group\> to preset"), whole theme to its preset (confirm dialog naming
  what it restores), everything to defaults (confirm dialog; resets the 8
  appearance settings including tokens). Saved themes are user data and
  are KEPT by "everything to defaults" — delete them one by one in the
  Studio if they must go.
- **A stored theme value is corrupt.** An invalid `savedThemes` store is
  reset to the empty envelope (`{"version":1,"themes":[]}`) on
  read-migration, and an invalid `customThemeTokens` map is refused with
  422 on `PUT /user/settings` — neither path guesses or silently repairs
  a value. If a user lost saved themes this way, they are gone; the
  export file (if they kept one) re-imports.
- **Density does nothing.** Known limitation, not a broken theme:
  comfortable/compact is stored and applied as `body[data-density]`, but
  no stylesheet rule reads the attribute yet, so neither step changes
  spacing (D-FIN9-F-2). Do not "fix" it by hand-editing `style.css` —
  the Roomy third step and any density rules are a later batch's work.
