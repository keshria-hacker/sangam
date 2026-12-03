# Legacy ownership / retention migration plan

Status: **inventory + plan only (2026-12-03)**. No migration code, no
schema change, no enforcement change was made in this batch. Nothing
here changes a historic record. This plan is the precondition for any
future migration that enforces ownership on legacy data
(RESUME.md priority 2; SG-0094 / SG-0147).

## 1. What the inventory found

Tool: `mainfiles/backend/legacy_inventory.py` (read-only; opens the
SQLite file with a read-only URI, SELECTs only). Fixture proof:
`tests/test_legacy_ownership_inventory.py` — 4 passed, including exact
per-category counts on a seeded fixture DB and a SHA-256 proof that
running the inventory (module and CLI) does not mutate the database
file. Log: `test-results/isolated-pytest-legacy-inventory-focused.log`.

**Production data in this clone: none.** There is no `sangam.db`
(`mainfiles/history/` does not exist; `*.db` is gitignored), no
`designs/` directory, and `mainfiles/uploads/` contains only
`.gitkeep`. Real legacy counts on a production installation are
therefore 0 here by construction; the inventory must be run against a
copy of the production database before any migration step. The fixture
counts below are the proof that the counting logic is exact, not
production numbers.

Provenance classes: **known** = direct owner column non-NULL;
**inferable** = no direct owner, but a foreign-key chain reaches an
owned project or chat; **unknown** = no owner and no inferable link
(or unreferenced entirely).

| Category | Owner column | Timestamp | Provenance | Worst gap |
|---|---|---|---|---|
| `uploaded_files` (original files) | `owner_id` nullable (`models.py:252`) | `created_at` | Direct; or via `project_files` → project owner | Legacy rows are listable/previewable by everyone, downloadable/deletable by no one; no claim route |
| `uploaded_files` URL-ingested rows | `owner_id` never set (`knowledge_routes.py:320-330, 447-452`; `notebooks_routes.py:394-400`), `stored_path=""` | `created_at` | None — indistinguishable from pre-ownership legacy rows | New ownerless rows are still created today |
| `Message.file_ids` (chat doc attachments) | None (comma-separated string, `models.py:177`) | via `Message.created_at` | Via `UploadedFile` / chat scope | Three gates disagree for legacy (preview yes / download no / RAG yes) |
| `uploads/media/` sidecars | `owner_id` optional in sidecar JSON (`media_routes.py:86-89`) | `created_at` in sidecar | Sidecar, or `Message.media_json` → chat | No list/delete route; a lost sidecar makes bytes unservable |
| `chat_generated_media` | **None** | **None** | Only via `chat_media_references` → `Message` → `Chat` | Unattributable and undatable from the row alone; binary blob in SQLite; referenced by multiple chats after branching it is ambiguous |
| `media_jobs` | `user_id` non-nullable (`models.py:555`) | `created_at`/`updated_at` | Direct | No legacy rows possible by schema; no DELETE route |
| `design_projects` | `owner_id` nullable (`models.py:144`) | `created_at` | Direct; disk dirs with no row are ownerless with no record | Solved pattern — see §2 |
| `chats` / `messages` | `Chat.owner_id` nullable (`models.py:89`); `Message` has none | `created_at` | Chat owner, or project owner | Legacy chats deletable by any authenticated account (`chats_routes.py:948-965`) |
| `project_files` / `project_documents` / `project_saved_replies` | None | None | Via `project_id` → `Project.user_id` | Link rows only; no timestamp for retention-by-age |
| `provider_keys` | **None at all** (`models.py:268`) | `updated_at` only | None — one global key per provider | Out of migration scope (not user content) |
| Saved memories | `user_id` in Chroma metadata (`memory/models.py:44-58`); SQL graph tables use plain `String(64)` with no FK | `created_at` / `first_seen` | Direct in metadata | Chroma store is a separate database, not inventoried here |

Other ownerless tables found (no direct user content, recorded for
completeness): `diagram_brands`, `engineering_pipelines` /
`engineering_stages`, `spec_chain_*`, `hook_approvals`,
`agent_approvals`, `model_benchmarks`, `phone_approval_tokens` — none
has an owner column; migration should not invent one for them.

## 2. The solved pattern to copy: Designs

`DesignProject` (`models.py:124-141`) + `design_ownership.py` is the
only claim/migration path in the codebase, and the template for the
rest:

1. Nullable-owner row is the only ownership record; missing row or
   `owner_id NULL` = legacy, readable by any authenticated account
   (same compatibility rule as `Chat.visible_to` /
   `UploadedFile.visible_to`).
2. Explicit claim: `POST /designs/{project_id}/claim` — never
   overwrites an existing owner, never claims on read, no historic
   file rewritten.
3. First authenticated write to a legacy project claims it for the
   writer.
4. Owned content is then strict: preview/download/assets return 403
   for another account.

Every category below should follow this shape — a nullable owner
record, a legacy-allowance, an explicit claim, and strict enforcement
only after claiming — rather than a bulk backfill that guesses owners.

## 3. Reversible migration plan

### Phase 0 — Inventory (done, this batch)
- Run `legacy_inventory.py` against a **copy** of the production
  database (never the live file) with `--uploads-dir` and
  `--designs-dir`; archive the JSON report with the database backup.
- Record the per-category known / inferable / unknown counts in
  CODEX_PROGRESS.md before deciding any disposition.

### Phase 1 — Stop creating new ownerless rows (prerequisite, code)
- Set `owner_id=current_user.id` on the URL/crawl-ingested
  `UploadedFile` rows in `knowledge_routes.py` and
  `notebooks_routes.py` (today they are created with no owner and
  `stored_path=""`, so they are indistinguishable from legacy rows).
- No historic row is touched in this phase.

### Phase 2 — Claim endpoints, one category at a time (code + tests)
For each category, in this order (easiest provenance first):
1. **Uploaded files** — `POST /files/{id}/claim`, mirroring the
   Design claim: only the claiming account's own future access
   changes; a row already owned by someone else is refused; claiming
   is recorded (row + audit log), never silent.
2. **Media sidecars** — same claim, writing `owner_id` into the
   sidecar JSON; bytes are never moved or renamed.
3. **Chat-generated media** — claim via the referencing chat: the
   claimer must be the owner of (or a member of the project of) every
   referencing chat; a blob referenced by chats of different owners
   is **not** claimable (see §4, ambiguous case) and stays legacy.
4. **Chats** — claim an ownerless chat; messages and their
   attachments inherit the chat owner, as they already do for access.

Each endpoint gets two-account fixture tests (owner claims, other
account refused, re-claim refused, unclaimable ambiguous case
refused) before the next category starts.

### Phase 3 — Inferable auto-adoption (dry-run first, code)

**Delivered 2026-12-03 (SG-0094/SG-0147): operator CLI
`mainfiles/backend/legacy_adoption.py`, tests
`tests/test_legacy_phase3_adoption.py` (8 passed, incl. SHA-256
non-mutation proof for the dry-run).** There is deliberately no
HTTP endpoint: adoption writes ownership for *other* accounts
(the inferred owner), and there is no admin role in Sangam, so
adoption is an operator action run against a copy of the
production database, never the live file (the tool refuses a
path resolving to `history/sangam.db`).

- For rows the inventory classifies **inferable** (legacy upload
  linked to an owned project; message in a project-owned chat),
  `dry-run` prints a report listing exactly which rows would be
  adopted and by whom: one entry per row with `row_id`,
  `category`, `inferred_owner`, the structured FK
  `inference_chain`, and the same chain as a human-readable
  `inference` string; plus every legacy row considered and not
  adopted under `excluded` with a reason, and the inheritance
  counts (messages in adopted chats, attachments referencing
  adopted files). The dry-run opens the database read-only
  (`mode=ro`) and changes nothing. An operator reviews the
  report; adoption is a separate, explicit action — `adopt`
  requires `--report` (the dry-run JSON) **and** `--confirm`,
  recomputes the adoptable set, and refuses (changing nothing)
  unless it matches the report exactly, so a stale or
  hand-edited report cannot adopt unreviewed rows.
- Adoption runs as a single transaction that sets `owner_id`
  from the inferred chain, with the pre-adoption `owner_id`
  (NULL) and the inference chain written to the audit table
  (`security_audit`, action `legacy.adoption`, `run_id` carrying
  the row id) **first**, so rollback is `UPDATE … SET owner_id
  = NULL` for exactly those rows (`rollback` command, audit
  action `legacy.adoption.rollback`; a row whose owner changed
  after adoption is reported skipped and left alone, never
  blindly NULLed).
- Adoption is stricter than the inventory counts in two places,
  and the dry-run says so: an `uploaded_files` row linked to
  projects of two different owners is ambiguous and excluded
  (the inventory counts it as inferable once); a
  `chat_generated_media` blob is adoptable only when no
  referencing chat has a direct owner and every referencing
  chat's effective owner resolves to one user — multi-owner
  blobs (which the inventory counts as inferable), blobs
  already effectively owned (inventory *known*), blobs
  referenced only by an ownerless chat, and unreferenced blobs
  are all excluded, never adopted. Adoptable categories are
  `uploaded_files`, `chats`, and `chat_generated_media` (the
  blob's ownership row goes in `chat_generated_media_ownership`;
  its bytes are never altered). Messages, `Message.file_ids`
  attachments, project link rows, media sidecars, design
  projects and provider keys have no adoptable owner record:
  messages and attachments inherit the adopted chat/file owner,
  sidecars and designs keep only their Phase 2 claim path.
- No enforcement change, no quarantine, no deletion, no guessed
  owners. The Phase 1 follow-up (owner delete leaving a dangling
  notebook `NotebookSource`) is untouched.

### Phase 4 — Unknown rows: quarantine, not deletion (policy + code)

**Delivered 2026-12-03 (SG-0094/SG-0147): operator CLI
`mainfiles/backend/legacy_quarantine.py`, tests
`tests/test_legacy_phase4_quarantine.py` (13 passed, incl. SHA-256
non-mutation proof for the review).** There is deliberately no
HTTP endpoint: removal deletes rows other accounts can still read,
and there is no admin role in Sangam, so removal is an operator
action run against a copy of the production database, never the
live file (the tool refuses a path resolving to
`history/sangam.db`).

- Unknown rows (unreferenced generated-media blobs, ownerless
  uploads with no project link, disk files with no DB row) are
  **not** deleted and **not** assigned to a guessed owner.
  "Unknown" is exactly the inventory's `unknown` class
  (`total - known - inferable`) per category: files with no link
  to an owned project, chats with no project or an ownerless
  project, messages of unknown chats, blobs unreferenced or
  referenced only by ownerless chats, ownerless media sidecars
  and bytes with no sidecar, ownerless design rows and disk
  directories with no row. Known and inferable rows never appear
  in the review — including multi-owner files/blobs, which the
  inventory calls inferable. One deliberate deviation: a blob
  with a `chat_generated_media_ownership` row is never listed,
  since it has a recorded owner and is no longer legacy-readable
  (that shape arises when a chat is un-adopted after its blob was
  claimed). Link rows are counted, not listed; provider keys are
  out of scope.
- They stay legacy-readable, are listed in a retention review
  (modelled on `GET /privacy/archive-review`: one item per row
  with id, label, creation time and review time, only due rows
  eligible — but as a complete report over the whole database
  with no cap), and are only removed by an explicit, reviewed,
  per-row operator action after a retention period the operator
  sets. Quarantine means listed in the report: the report is the
  flag; there is no quarantine column, nothing is hidden, and no
  ownership is changed. The retention clock is `created_at` +
  the operator-set retention period (`--retention-days` is
  required, no default — retention is a policy decision, not an
  engineering default). A row with no timestamp (generated-media
  blobs, bytes with no sidecar, disk dirs with no row, malformed
  sidecars) can never age out and is listed as not eligible.
- Removal (`remove` command) requires `--report` (the reviewed
  review JSON), `--category`, `--row-id`, `--retention-days`
  equal to the report's, and `--confirm`; it recomputes the
  review and refuses unless the row was eligible in the reviewed
  report and is still listed and eligible now. It runs as one
  transaction with a `security_audit` row (action
  `legacy.quarantine.remove`, pre-removal state) written first.
  Removable: `uploaded_files` (row, plus disk bytes only inside
  the review's `--uploads-dir`), `chats` (row plus its own
  messages; referenced blobs survive as rows), and ownerless
  media sidecars with a timestamp (sidecar plus same-stem
  bytes). Never removable by this action: `messages` (with their
  parent chat), `chat_generated_media` blobs, `design_projects`
  rows and disk directories (design delete path), and anything
  with no timestamp. No auto-delete; there is no rollback for
  removal (recovery is the pre-run backup, §4).
- Unreferenced `chat_generated_media` blobs may be pruned only via
  the existing `prune_generated_media` path, after the inventory
  confirms they are unreferenced.

### Phase 5 — Enforcement (last, after claim + adoption)
- Only after Phases 2–4, tighten the split gates the audit found:
  legacy original download/delete (today 404 for everyone),
  `GET /system/backup` (today exports the whole DB + `uploads/`
  to any authenticated user, bypassing per-file checks), and media
  serving with `require_owner=False` by default.
- Enforcement changes ship with the same two-account tests as the
  claim endpoints, and with the legacy-allowance preserved for any
  row that was never claimed or adopted.

## 4. Safety checks and rollback

Before any Phase 2–5 run, on the production installation:
1. Full backup: SQLite file + `uploads/` + `designs/` + Chroma
   store, verified restorable (restore to a scratch copy and run
   the inventory against it; counts must match the pre-run report).
2. Record the database SHA-256 and the inventory JSON; the run
   must not start if they do not match the archived values.
3. Dry-run first for every adopting/tightening step; the dry-run
   output is the exact row/file list, reviewed before the real run.
4. Each adopting step runs in one transaction and writes an audit
   record (row id, old owner NULL, new owner, inference chain or
   claimer, timestamp) before committing.
5. Rollback: restore `owner_id` to NULL for exactly the rows in the
   audit record (or restore the backup). No step deletes bytes;
   deletion, if ever approved, is a separate reviewed action with
   its own backup.

## 5. Open decisions (need Abhishek, not code)

- **Single-owner legacy?** A legacy file used by several accounts
  (e.g. a legacy chat's generated media, a legacy upload used as
  RAG context by many chats) cannot be owned by one of them without
  taking it from the others. Default in this plan: it stays legacy
  until every referencing account agrees, or until a shared-
  ownership model is decided. Do not guess.
- **URL-ingested placeholders** (`stored_path=""`): are they
  first-class files to claim, or text-only index entries to leave
  ownerless? Phase 1 stops new ones; historic ones need a decision.
- **`provider_keys`**: global keys with no owner — leave global, or
  scope per account? Out of this migration's scope; decide
  separately.
- **Retention periods**: no auto-delete exists for chats, media, or
  uploads today (only `POST /artifacts/retention/prune`, owner-
  scoped, explicit). Any retention period for unknown legacy rows
  is a policy decision, not an engineering default.
- **Exports**: chat/project/memory exports omit owner fields, so a
  re-imported legacy item becomes owned by the importer with its
  history erased. Decide whether exports should preserve provenance
  before Phase 2 ships.
- **System backup**: `GET /system/backup` bypasses per-file
  ownership. Decide whether it stays an admin-only operation or
  gains per-file filtering before Phase 5.
