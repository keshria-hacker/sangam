# Legacy ownership / retention migration plan

Status: **plan + implemented Phases 1–5 (2026-12-03 – 2026-12-06)**. The Dec-3 version of this file was inventory + plan only; the Dec 3–6 batches implemented the plan (claim / auto-adoption / quarantine paths, operator review dates, the orphan-chunk sweep, the uploads-disk leg, the design-dir leg — see §§5+ and `docs/planning/RESUME.md`). SG-0094 is Implemented; SG-0095 stays Partially implemented by re-decision (legacy data + deployment-level isolation are deliberate non-goals). This file is now the plan + implementation record for the single-owner-legacy end state: every legacy row ends up owned by exactly one account via the existing claim paths, and the enumerated ownerless-forever exceptions are listed in §5.

## 1. What the inventory found

Tool: `mainfiles/backend/legacy_inventory.py` (read-only; opens the
SQLite file with a read-only URI, SELECTs only). Fixture proof:
`tests/test_legacy_ownership_inventory.py` — 4 passed, including exact
per-category counts on a seeded fixture DB and a SHA-256 proof that
running the inventory (module and CLI) does not mutate the database
file. Log: `test-results/isolated-pytest-legacy-inventory-focused.log`.

**Production data in this clone (as of 2026-12-03): none.** At the time this section was written there was no `sangam.db` (`mainfiles/history/` did not exist; `*.db` is gitignored), no `designs/` directory, and `mainfiles/uploads/` contained only `.gitkeep`. That premise is dated, not current: in this checkout `mainfiles/history/sangam.db` EXISTS (gitignored, created by running the app) and `mainfiles/uploads/` holds files, so the inventory counts below are fixture proofs of exact counting logic, not production numbers — run the inventory against a copy of a production database before any migration step.

Provenance classes: **known** = direct owner column non-NULL;
**inferable** = no direct owner, but a foreign-key chain reaches an
owned project or chat; **unknown** = no owner and no inferable link
(or unreferenced entirely).

| Category | Owner column | Timestamp | Provenance | Worst gap |
|---|---|---|---|---|
| `uploaded_files` (original files) | `owner_id` nullable (`models.py:280`) | `created_at` | Direct; or via `project_files` → project owner | Legacy rows are listable/previewable by everyone, downloadable/deletable by no one; no claim route |
| `uploaded_files` URL-ingested rows | `owner_id` never set (`knowledge_routes.py:320-330, 447-452`; `notebooks_routes.py:394-400`), `stored_path=""` | `created_at` | None — indistinguishable from pre-ownership legacy rows | New ownerless rows are still created today |
| `Message.file_ids` (chat doc attachments) | None (comma-separated string, `models.py:175`) | via `Message.created_at` | Via `UploadedFile` / chat scope | Three gates disagreed for legacy (preview yes / download no / RAG yes); the RAG leg is now closed (2026-12-04, owner-or-linked rule in `backend/rag_visibility.py`) — RAG returns chunks only to the owner or a linked account |
| `uploads/media/` sidecars | `owner_id` optional in sidecar JSON (`media_routes.py:86-89`) | `created_at` in sidecar | Sidecar, or `Message.media_json` → chat | No list/delete route; a lost sidecar makes bytes unservable |
| `chat_generated_media` | **None** | **None** | Only via `chat_media_references` → `Message` → `Chat` | Unattributable and undatable from the row alone; binary blob in SQLite; referenced by multiple chats after branching it is ambiguous |
| `media_jobs` | `user_id` non-nullable (`models.py:773`) | `created_at`/`updated_at` | Direct | No legacy rows possible by schema; no DELETE route |
| `design_projects` | `owner_id` nullable (`models.py:144`) | `created_at` | Direct; disk dirs with no row are ownerless with no record | Solved pattern — see §2 |
| `chats` / `messages` | `Chat.owner_id` nullable (`models.py:89`); `Message` has none | `created_at` | Chat owner, or project owner | Legacy chats are deletable only by their effective owner — `DELETE /api/chats/{id}` is gated on effective owner since the 2026-12-04 delete split (`chats_routes.py:1036-1093`; see Phase 5 follow-up below) |
| `project_files` / `project_documents` / `project_saved_replies` | None | None | Via `project_id` → `Project.user_id` | Link rows only; no timestamp for retention-by-age |
| `provider_keys` | `user_id` nullable, FK to `users.id` (`models.py`, composite PK `(provider_id, user_id)` since the 2026-12-04 scoping split) | `updated_at` only | Direct; `user_id IS NULL` rows are legacy (pre-scoping, unattributed) | Per-account since the scoping split: own key → env key → no key; legacy rows are never resolved, listed legacy-only, deletable by any account, re-entered as owned (no claim flow) |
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
4. Owned content is then strict: preview/download/assets return 404
   "Not found" for another account — indistinguishable from a missing
   project (stabilisation batch 7, D-STAB7-4).
5. A real claim is recorded twice, never silent: the row itself and
   a durable `security_audit` row (action `design.claim`,
   `run_id` carrying the project id) in the same commit — closed
   2026-12-04 by the design.claim audit-row split (SG-0094/SG-0147),
   following the file/chat claim precedent; a no-op re-claim by the
   current owner and a refused claim by another account write no
   audit row. The Code Agent write path claims through the same
   function, so an implicit claim is audited the same way.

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
- Phase 1 follow-up (delivered 2026-12-03, SG-0094/SG-0147):
  owner delete of a URL-ingested row also deletes the deleter's
  own `kind="url"` `NotebookSource` rows backed by that file
  (`NotebookSource.file_id == file_id`), in the same commit as
  the file delete and only after chunk/unlink cleanup succeeds;
  `ProjectWebpage` links on the deleted sources cascade away.
  Decision: delete the row, not clear `file_id` — the source's
  whole retrievable content was the ingested document, so a
  cleared row would linger as "ingested" with no text. Tests in
  `tests/test_legacy_phase1_followup_url_delete_detach.py` (5
  passed, 4 fail on unmodified code).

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
  bytes). Removing an `uploaded_files` row also deletes the
  `NotebookSource` rows backed by it (`kind="file"` via `ref`,
  `kind="url"` via `file_id`), and removing a `chats` row also
  deletes its `kind="chat"` sources (`ref == chat_id`) — all
  accounts, in the same transaction, reported as
  `notebook_sources_removed` (quarantine-`remove` ownerless-upload
  split, 2026-12-04, SG-0094/SG-0147; see the split note below).
  Removing an ownerless `design_projects` row with a `created_at`
  clock also deletes the row and, after the commit, removes its
  `designs/<project_id>/` directory with `shutil.rmtree` (quarantine
  designs-removal split, 2026-12-04, SG-0094/SG-0147; see the split
  note below): the directory must resolve inside the review's
  `--designs-dir`, be a real directory, and the id must match the
  design id pattern; a row whose directory is already missing still
  succeeds, with `disk_removed` True and the path reported (the
  missing-bytes precedent). No `NotebookSource` / `Message` /
  `ProjectFile` cleanup applies to designs — no reference to a
  design project exists anywhere. Owned design rows are never
  removable by this action, and disk directories with no row have
  no timestamp and no row to delete, so they stay listed but never
  eligible and never removable — no clock is invented for them.
  The all-accounts scoping is deliberate: the operator CLI has no
  signed-in user to scope to, and the operator already deletes rows
  other accounts can read — asymmetric with `DELETE /api/chats/{id}`,
  which keeps other accounts' `kind="chat"` sources. Never
  removable by this action: `messages` (with their parent chat),
  `chat_generated_media` blobs, disk directories with no
  `design_projects` row, and anything
  with no timestamp. No auto-delete; there is no rollback for
  removal (recovery is the pre-run backup, §4).
- Unreferenced `chat_generated_media` blobs may be pruned only via
  the existing `prune_generated_media` path, after the inventory
  confirms they are unreferenced.

### Phase 5 — Enforcement (last, after claim + adoption)

**Delivered 2026-12-03 (SG-0094/SG-0147): the split gates are
tightened, with the legacy-allowance preserved for any row never
claimed or adopted. Tests: `tests/test_legacy_phase5_enforcement.py`
(8 passed, two-account fixtures following the claim-endpoint
precedent); the full isolated suite is 2,007 passed / 104 skipped
/ 0 failed.**

Audit first — the exact gates, and what "tighten" means for each:

- **Legacy original download/delete: already strict, no code
  change.** `GET /files/{id}/download` and `DELETE /files/{id}`
  (`api_routes/files_routes.py`) both require `owner_id ==
  user.id`, so a legacy (ownerless) row returns 404 for every
  account, and no other route serves `UploadedFile` original
  bytes (the only other `FileResponse` sites are media, code-agent
  artifacts and security-run downloads). "Tighten" here means the
  legacy-allowance (list/preview via `UploadedFile.visible_to`)
  never extends to original bytes — locked in by two-account
  tests proving a legacy original is 404 to download and delete
  for both accounts (row survives) while staying listable and
  previewable by both.
- **`GET /system/backup`: removed.** It exported the whole DB +
  `uploads/` to any authenticated user, bypassing per-file checks.
  Decision, recorded explicitly: admin-only is unimplementable
  (no admin role exists in Sangam), and an owner-scoped export is
  not feasible in a narrow slice (a whole-DB zip with correct
  per-row filtering across every table plus uploads/media/blobs is
  a large, leak-prone change). Following the Phase 3/4 precedent
  (operations touching other accounts' data have no HTTP endpoint),
  the route is deleted (`api_routes/system_routes.py` removed,
  its `api.py` import removed, its `ARCHITECTURE.md` §13.2 row
  removed); backup stays available as the operator CLI
  (`python -m cli backup`, same zip format). Restore was already
  CLI-only. The endpoint now returns 404, authenticated or not —
  there is no route left to authenticate against.
- **Media serving: defaults flipped to owner-required.**
  `load_media_attachment` and `media_file_response`
  (`api_routes/media_routes.py`) defaulted to
  `require_owner=False`, so the unscoped `GET /media/{id}`
  served legacy sidecars to any authenticated account that knew
  a 12-hex id. Both now default to `require_owner=True`: an
  owned sidecar serves only to its owner, and an ownerless
  (legacy) sidecar serves to no one under the default. The
  legacy-allowance lives ONLY in explicit `require_owner=False`
  opt-ins at call sites that already prove a scope: the chat
  attachment route (`chats_routes.py`, caller must see the
  referencing message — this is the scoped path that replaces
  the bare URL for legacy rows), `resolve_media_json` /
  `media_content_parts` (media on a message in a chat the caller
  can read), and a media job's own audio transcription
  (`media_jobs_routes.py`, the job belongs to the caller).
  `generated_tool_image` already passed `require_owner=True`
  and is unchanged. The frontend renders message media through
  the chat attachment route (`message_view.js`: `mediaHtml` now
  takes the chat/message ids and serves stored media via the
  scoped path; `loadChatImage` takes an optional scoped path),
  so legacy images/audio in old messages keep rendering;
  composer-chip and studio images keep the bare URL, which
  still serves their (owned) bytes to the viewer.

What did not change: no row deleted, quarantined, or re-owned;
no guessed owners; claimed/adopted rows keep exactly their
Phase 2/3 access (owned and claimed media stay owner-only on
the bare URL); the Phase 4 quarantine review is untouched; the
Phase 1 follow-up (owner delete leaving a dangling notebook
`NotebookSource`) is untouched. Three pre-existing tests
asserted the old legacy-open behaviour and were updated to the
new contract as intended behaviour changes, not regressions:
the Phase 2 media-claim tests (legacy sidecar no longer servable
on the bare URL before its claim; the untouched-sidecar test now
proves the second sidecar stayed legacy by claiming it), the
media-jobs privacy test (an unrelated account now gets 404 on a
legacy audio URL — plus a new proof that the owner's own
transcribe job still uses that legacy audio), and the image-gen
pipeline test (every production `generate_images` caller passes
`owner_id`, so the test now generates owned and loads as the
owner). The first full isolated run caught the last of these
(`test_generate_images_saves_via_media_pipeline`); the re-run is
green.

Residual splits, deliberately out of this slice (the
requirements stay Partially implemented): chat/project/memory
exports still drop owner fields, so a re-imported legacy item
becomes owned by the importer; `provider_keys` are still global;
the single-owner-legacy decision (§5) — decided 2026-12-04 (see §5):
single-owner as the target direction, owner-or-linked RAG kept,
legacy Artifact/Notebook sources keep being dropped on import.
(Both the exports leg and the `provider_keys` leg are
now closed by the follow-up splits below.)

Exports-owner-fields split (2026-12-04, SG-0094/SG-0147) — the
exports leg above is now closed: chat and project exports carry
opaque ownership provenance (`backend/export_provenance.py` —
legacy flag + owner id only, never email/name; the id is
installation-local 12-hex, never cross-install identity), and
imports never silently re-own. A legacy-provenance chat imports
ownerless (claimable afterwards); an owned-provenance chat imports
importer-owned with a `chat.import` audit row; old exports without
provenance import importer-owned, as before (already-exported
files cannot be fixed retroactively). A non-owner chat export
writes a `chat.export` audit row. A project conversation whose
provenance owner differs from the project owner imports ownerless;
v2 sources carry legacy flags — a legacy `UploadedFile` excerpt
restores ownerless (nullable `owner_id`), while a legacy
Artifact / NotebookNote / NotebookSource is dropped with a warning
count and a `project.import` audit row (their `user_id` columns
are non-nullable, so ownerless restore would need a schema decision —
decided 2026-12-04 (see §5): keep dropping, no migration — the
exporter never produces a legacy document/note/webpage, and
notebooks/artifacts have no legacy-allowance, so an ownerless
restore would be an invisible orphan). Memory export no
longer includes legacy (`user_id=""`) rows for any account
(list/read paths untouched), carries the opaque `user_id` per
row, and gains an honest re-entry path: `POST /memory/import`
(legacy rows restore as legacy, another account's rows refused
422, importer's own rows restore as theirs, audited as
`memory.import`) and the missing claim endpoint
`POST /memory/{id}/claim` (file-claim precedent). No per-message
owner fields (`Message` inherits the chat by design) and no
re-linking of `file_ids`/media by id on chat import (severance
stays severed — re-linking would re-introduce the RAG leg just
closed). Remaining: the single-owner-legacy decision (§5) — decided
2026-12-04 (see §5): single-owner as the target direction,
owner-or-linked RAG kept, legacy Artifact/Notebook sources keep
being dropped on import;
`provider_keys` are now per-account (see the scoping split below).

Provider-keys scoping split (2026-12-04, SG-0094/SG-0147) — the
`provider_keys` leg above is now closed: `ProviderKey` gains a
nullable `user_id` FK to `users.id` with composite PK
`(provider_id, user_id)` (Alembic migration `a7b8c9d0e1f2`, plus a
startup rebuild in `database.py` for pre-migration tables);
resolution for a user is their own DB key → operator env key →
no key, and legacy (NULL-owner) rows are NEVER resolved. Legacy
rows are preserved, listed legacy-only with no masked fragment,
deletable by any account, and re-PUT creates an owned row beside
them (re-entry, not silent re-assignment); a claim flow for legacy
keys was considered and rejected — no project/chat/file linkage
exists to check a claim against, so any account could seize a key
it never owned. CRUD takes the authenticated user; the OAuth
callback stores the user id from the verified state token;
disconnect deletes only the caller's row; gateway status/config
resolve through the user-scoped resolver (fixing the direct-DB-read
divergence); key set/delete writes a `security_audit` row
(`provider_key.set` / `provider_key.delete`, no key material).
`user_id` is threaded through `resolve_api_key` / `get_db_keys` /
`list_linked_providers` at every call site that has one; call
sites with no user context (background automations/pipelines,
engineering pipeline, classroom, skills executor) resolve env-only
via the `tool_owner_id` context variable. The inventory counts
owned keys as known and legacy rows as unknown; legacy keys are
never listed for removal in quarantine. Tests:
`tests/test_provider_keys_scoping.py` (15 passed, 14 fail on the
unmodified baseline). Remaining: the single-owner-legacy decision
(§5) — decided 2026-12-04 (see §5): single-owner as the target
direction, owner-or-linked RAG kept, legacy Artifact/Notebook
sources keep being dropped on import. (The quarantine-`remove`
ownerless-upload case and the dangling `ProjectFile` /
`Message.file_ids` links are now closed by the 2026-12-04 splits
below.)
The `NotebookSource` `kind="chat"` leg is closed for the
deleter's own sources by the 2026-12-04 split below; other
accounts' `kind="chat"` sources pointing at a deleted chat stay in
place by design (deleting them would be cross-account deletion
without a gate) and degrade gracefully with the existing "Chat not
found" note.

RAG legacy-chunks split (2026-12-04, SG-0094/SG-0147) — the
"RAG yes" leg above is now closed: all four RAG call sites
(`GET /knowledge/retrieve`, chat streaming, notebook retrieve,
workflow retrieve node) select files through the shared RAG-only
rule in `backend/rag_visibility.py` (`rag_visible_to` /
`rag_visible_file_ids`): a file's chunks are retrievable by user
U iff `owner_id == U`, OR (`owner_id IS NULL` AND the file is
linked to U via one of their projects — `EXISTS project_files
JOIN projects ON p.user_id = U` — OR referenced in
`Message.file_ids` of a chat visible to U — `EXISTS messages
JOIN chats`, chat in `visible_chat_scope(U)`). A legacy file
with no link to U returns no chunks in RAG even though it stays
listable/previewable (the Phase 5 legacy-allowance); a legacy
file in U's own project or attached in a chat U can see returns
chunks; a file owned by another account returns nothing; a file
owned by U returns chunks, unchanged. `deletion_pending` rows
are excluded, same as `visible_to`. The filter runs BEFORE the
`limit(200)` at `/knowledge/retrieve` so legacy rows cannot
crowd owned ones out of the global sweep. The `Message.file_ids`
match is delimiter-based (`instr(',' || file_ids || ',',
',' || file_id || ',') > 0`), never a bare `LIKE '%id%'`.
Filtering the selection also closes the chat-stream and notebook
extracted-text fallbacks, which operate on the same
already-selected file objects. No owner metadata was added to
Chroma (re-indexing, dual-write on claim/adopt, and still unable
to express project/chat linkage); no index rebuild, no backfill,
no chunk/file deletion. The stricter owner-only variant (no
legacy file in RAG at all) was explicitly NOT adopted — it would
cut RAG for legacy files a user legitimately uses via their own
project or a chat they can see — and keeping owner-or-linked is
the decided final RAG rule (single-owner-legacy decision, §5,
decided 2026-12-04). Tests:
`tests/test_legacy_rag_retrieval.py` (10 passed, 9 of them fail
on the reverted implementation).

Legacy-chat delete split (2026-12-04, SG-0094/SG-0147) — the
first residual above is now closed: `DELETE /api/chats/{id}`
(`delete_chat`, `chats_routes.py:1036-1093`) no longer keys off
mere visibility (`visible_to`), under which any account that
could see a legacy chat could delete it. The gate is the chat's
effective owner (`backend/chat_ownership.py:
effective_chat_owner`, shared with the claim rule):
`Chat.owner_id` when set, else the owning user of its project
(`Project.user_id`), else None. Missing → 404; effectively
owned by the caller (directly, or via the caller's project with
`owner_id` NULL) → 204; effectively owned by another account —
including a chat directly owned by another account inside the
caller's own project, where the direct owner wins over the
project — → 404 "Chat not found", indistinguishable from a missing
chat (stabilisation batch 7, D-STAB7-4, superseding the 403 in the
original split: the old "404 buys no secrecy" argument collapsed
once the claim routes also 404); ownerless with no effective owner
(no project) → 403, the intended path being claim-then-delete,
which also leaves a durable audit trail. The 403 stays for the
ownerless refusal because no other owner exists to protect and the
caller can already read the legacy chat, so 404 would contradict
the list/read and hide the claim-then-delete path. A successful
delete writes a `security_audit` row
(action `chat.delete`, `run_id` carrying the chat id) in the
same transaction; refusals write nothing. The lock update scopes
by chat id only — the gate is the sole authorization check — so
the direct owner of a chat inside another account's project is
not wrongly 404'd by the old visibility-based lock. No other
chat route gate changes. The `NotebookSource` `kind="chat"` rows a
chat delete left behind are now detached for the deleter's own
sources by the 2026-12-04 split below (other accounts' sources
stay in place by design, degrading gracefully); the
quarantine-`remove` case for ownerless uploads is now closed by
the 2026-12-04 split below. Tests:
`tests/test_legacy_chat_delete_split.py` (9 passed, 7 of them
fail on the unmodified code).

NotebookSource `kind="chat"` dangling-rows split (2026-12-04,
SG-0094/SG-0147) — the `kind="chat"` leg above is now closed for
the deleter's own sources: `delete_chat` now also deletes the
deleter's own `kind="chat"` `NotebookSource` rows
(`user_id == current_user.id`, `kind == "chat"`,
`ref == chat_id`, every notebook of theirs) in the same commit as
the chat delete, after the effective-owner gate and the chat
delete + flush. Delete, not mark: the row's whole retrievable
content is the deleted chat's messages, symmetric with the
`kind="file"` / `kind="url"` detach in `delete_owned_upload`.
Scoping to the deleter's own sources is deliberate: another
account's source row is that account's notebook data, and
deleting it would be cross-account deletion without a gate, so
those rows stay dangling and degrade gracefully with the
existing "Chat not found" note; a refused delete (404 for another
account's chat, 403 for an ownerless chat — D-STAB7-4) leaves
every source in place. A dangling chat source with stored
`summary_text` still served stale summary text in summary mode —
deleting the row removes that stale text too, which is intended.
Deleting a source leaves stale `NotebookInsight.source_id` /
`NotebookTransform.source_ids` pointers (display-only, no crash)
— accepted residual, with no insight/transform deletion or
nulling. Tests: `tests/test_legacy_chat_delete_notebook_chat_sources.py`
(5 passed, 4 of them fail on the unmodified baseline).

Quarantine-`remove` ownerless-upload split (2026-12-04,
SG-0094/SG-0147) — the quarantine-`remove` ownerless-upload case
above is now closed: `remove_row()` in
`mainfiles/backend/legacy_quarantine.py` also deletes the
`NotebookSource` rows backed by the removed row, in the same
transaction, after the audit insert and the row-delete rowcount
guard. File leg: `kind="file"` sources (`ref == file_id`) and
`kind="url"` sources (`file_id == file_id`); chat leg:
`kind="chat"` sources (`ref == chat_id`). Delete, not
detach/clear: the row's whole retrievable content was the removed
file/chat (the Phase 1 follow-up precedent), and clearing is not
even expressible for `kind="file"` (`ref` IS the identifier);
deleting also removes the summary-mode stale-text leak. Scoping is
ALL accounts, unscoped by `user_id` — the operator CLI has no
signed-in user ("operator" matches no source row), and the
operator already deletes rows other accounts can read — asymmetric
with `delete_chat`, which deliberately keeps other accounts'
`kind="chat"` sources; recorded explicitly so a later reader does
not "fix" it back. `ProjectWebpage` links on a deleted source
cascade away (`foreign_keys=ON` in the removal transaction).
`_has_table(conn, "notebook_sources")` guards both DELETEs, so a
degenerate DB without the table fails cleanly with
`QuarantineError`. The count is reported as
`notebook_sources_removed` in the result dict, following the
`messages_removed` precedent. No HTTP endpoint, no retention-clock
or eligibility change, no rollback mechanism (recovery is the
pre-run backup). Residuals that stay open: the tool is
stdlib-SQLite-only against a DB copy (so it cannot delete Chroma
chunks itself — the 2026-12-04 Chroma-orphan-chunks split below
covers that with the `prune_orphan_chunks.py` sweep the removal
result names); `NotebookNote` `source_chat_id` /
`source_message_id` pointers dangle but the copied content
survives; `NotebookInsight` / `NotebookTransform` stale pointers
are the already-accepted residual. Tests:
`tests/test_legacy_phase4_quarantine.py` (17 passed, 4 new, all 4
fail on the unmodified baseline).

Dangling-links split (2026-12-04, SG-0094/SG-0147) — the
dangling `ProjectFile` / `Message.file_ids` residual above is now
closed: deleting a file strips its id from every message's
`file_ids` on both delete paths, and `ProjectFile` rows need no
code change. `ProjectFile` (`models.py:40-44`) has both FKs
`ON DELETE CASCADE` and no `user_id` column, so the file-row
delete already removes every account's link rows on both paths
(the app engine sets `PRAGMA foreign_keys=ON` per connection;
quarantine sets it explicitly) — locked in with tests and a
comment in `delete_owned_upload`, not an explicit delete. The
`file_ids` strip runs on BOTH paths, ALL accounts, in the same
transaction/commit as the file delete: `delete_owned_upload`
selects delimiter-matching messages (`instr(',' || file_ids ||
',', ',' || :fid || ',') > 0`, the `rag_visibility.py`
precedent, never bare LIKE) and rewrites each to the kept ids or
NULL (split on ",", drop exact matches and empty fragments,
preserving the NULL-empty invariant), after chunk/unlink cleanup
succeeds; `remove_row()` does the same strip in the same
transaction via the stdlib-only `_strip_file_id_from_messages`
(a deliberate duplicate — the module must stay stdlib-only — with
a comment cross-referencing the HTTP implementation) and reports
the count as `messages_updated`, following the `messages_removed`
/ `notebook_sources_removed` precedent. The all-accounts scoping
is deliberate: the id is a pointer to the deleter's file, not the
other account's content — the message text is untouched, only a
dead pointer is removed; leaving it gives the other account a
broken attachment button that 404s. The HTTP deleter-only
`NotebookSource` precedent does NOT apply here because that
precedent protects the other account's own content
(`summary_text`/`context_mode`), while a `file_ids` entry
contains no content of its own. Pre-existing dangling ids (files
deleted by earlier batches) are NOT cleaned by any migration in
this batch — reads still degrade gracefully (404 preview),
locked in by test. One fixture finding: a listed (unknown) file
cannot carry a `ProjectFile` link to a real owned project — that
link would make it inferable and unlistable, so `remove_row`
would refuse it — so the quarantine cascade is proved with a
dangling-`project_id` link row (the cascade keys off `file_id`),
while the realistic cascade is pinned by the HTTP test. The
`legacy_quarantine.py` docstring's "design delete path" citation
is corrected in passing (no design delete route exists in
production code — only claim and read routes); the review reason
string kept the old wording at the time because a pre-existing test
pinned it — the designs-removal split below fixes it as a reviewed
change, since the row is now removable by this action.
Tests: `tests/test_legacy_file_delete_link_cleanup.py` (5 passed,
3 fail on the unmodified baseline).

Stale file pointers split (2026-12-04, SG-0094/SG-0147) — the
remaining stale file pointers residual above is now decided per
pointer type: `CrawlPage.file_id` is cleared on both file-delete
paths, in the same transaction/commit as the file delete —
`delete_owned_upload` runs
`UPDATE crawl_pages SET file_id = '' WHERE file_id = ?` after
cleanup succeeds, and `remove_row()` does the same via the
stdlib-only `_clear_file_id_from_crawl_pages` (reported as
`crawl_pages_cleared`), both guarded by a table-existence check
(HTTP: a `sqlite_master` SELECT; quarantine: `_has_table`) so a
database without the table deletes files exactly as before. Clear,
not delete the page row: the row is crawl history and `""` is the
table's existing sentinel for "no indexed document". Match on
`file_id` only, no user predicate — a `file_id` is written only at
crawl creation to a freshly-created file owned by the crawler, so
rows matching a deleted file's id can only belong to the creating
job. The audit also found the crawl tables are never created on a
fresh database (`crawl_job` was imported only inside the two crawl
endpoint functions, so `init_db`'s `create_all` never saw the
models — verified by probe: `False` before, `True` after moving
the import to the top of `knowledge_routes.py`); that one-line
registration fix is part of this split. Workflow-JSON `file_ids`
is deliberately left: the retrieve node consumes it only through
`rag_visible_file_ids`, which filters unknown ids by SQL
existence, so a dangling id silently yields fewer/no chunks —
rewriting every workflow's `definition_json` on file delete would
mutate user-authored JSON for no user-visible gain. `NotebookNote`
`source_chat_id` / `source_message_id`, `NotebookInsight`
`source_id` and `NotebookTransform` `source_ids` are deliberately
left: provenance, never dereferenced, and the note/insight/
transform content is a copy that survives the referenced row (the
transform's stored list is never re-read for execution —
`_context_entries` uses the request's `source_ids`). The decisions
are recorded in code comments at the four sites. Pre-existing
dangling pointers are NOT migrated for any of these kinds. Tests:
`tests/test_legacy_stale_pointers.py` (7 passed — HTTP clear,
note provenance surviving chat delete, insight/transform
provenance surviving source delete, workflow run with a deleted
id, quarantine clear, quarantine zero-report, pre-existing
dangling crawl page degrading gracefully).

Quarantine designs-removal split (2026-12-04, SG-0094/SG-0147) —
the design rows/dirs residual above is now closed for ownerless
rows: an eligible ownerless `design_projects` row is removable by
the operator CLI (`remove_row()` gains a `design_projects` branch
and the remove CLI gains `--designs-dir`). `DesignProject`
(`models.py:124-152`) has only `project_id` (PK), nullable
`owner_id`, and `created_at` (Python-side default only); no
production code ever creates an ownerless row — the only
constructor is inside `claim_design_project`
(`design_ownership.py:116`), always with an owner set — so
ownerless rows in the wild are pre-ownership artefacts and the
live legacy population is rowless disk dirs. Disk layout is
`<WORKSPACE_ROOT>/designs/<project_id>/`, a verbatim 1:1 mapping;
no `NotebookSource` kind, FK, loose id column, RAG/Chroma, or
export pointer to a design project exists anywhere (verified by
grep), so no linked-row cleanup applies — post-delete breakage is
only graceful 404s (serve/preview/claim) and a stale frontend
localStorage id that self-heals via "New". Removal follows the
existing discipline exactly: `design_projects` joins
`REMOVABLE_CATEGORIES`; the review flips the DB-row leg to
`removable: True` (the `_item` retention guard still applies);
the stale "removed only via the design delete path" reason string
is fixed as an explicit, reviewed change (with the pinning test
assertions updated in the same batch, not silently); the remove
mirrors the `--uploads-dir` matching block for `--designs-dir`
(refuse on mismatch, fall back to the report's, refuse with no
designs dir anywhere — without one the operator cannot prove the
row has no disk directory); the fresh recompute passes the
RESOLVED designs dir and the row must still be listed
eligible+removable (refusing out-of-band claims/adoptions); the
row is re-read from the live DB pre-transaction; the directory is
scoped with `_resolve_inside(designs_dir, project_id)` and refused
pre-transaction if it escapes the root, is not a real directory,
or the id fails the design id pattern (the
`design_ownership._PROJECT_ID_RE` pattern, duplicated because the
module must stay stdlib-only) — never rmtree a symlink/file, never
the `designs/` root itself; audit row first with the same summary
format; `DELETE FROM design_projects WHERE project_id=? AND
owner_id IS NULL` with a rowcount==1 guard; disk removal
(`shutil.rmtree` on the resolved dir) ONLY after commit, reported
as `disk_removed` / `disk_paths` / `disk_error` in the same result
shape. Delete-scope decisions, pinned by test: row+dir deletes
exactly the row and the whole dir tree, exactly one audit row,
other design rows/dirs and all other categories untouched; row
with no dir on disk deletes the row alone and succeeds with
`disk_removed` True and the path reported — the missing-bytes
precedent, not the placeholder one (the disk target was
identified, there was simply nothing left to remove); orphan disk
dir (no row, no timestamp) stays listed but never eligible and
never removable — no clock is invented for it (no
mtime-as-`created_at`), recorded explicitly; owned rows/dirs are
never removable by this path (cross-account deletion with no
consent signal). No HTTP endpoint (operator CLI only, per Phase
4); no change to retention clocks, eligibility, or `--confirm`
for existing categories. (The design.claim audit row, flagged as a
follow-up here, is now closed by the 2026-12-04 design.claim
audit-row split: `claim_design_project` writes a `security_audit`
row, action `design.claim`, on a real transition in the same commit
— see §2.) The exact-18 review
set is unchanged; the summary assertions move intentionally
(`design_projects.removable` 0→1, `total_removable` 6→7). Tests:
`tests/test_legacy_phase4_quarantine.py` (24 passed, 7 new, 8
fail on the unmodified baseline — the 7 new plus the updated
exact-18 test).

Quarantine operator-set review-date split (2026-12-04,
SG-0094/SG-0147) — the "disk files with no record have no
retention clock" residual is now closed for `media_disk`:
an operator-set effective `created_at` for a listed
timestamp-less disk file, recorded in an operator-side JSON
dates file (`--review-dates`, `{"version": 1, "dates":
[{category, row_id, effective_created_at, set_at, note}]}`),
honoured by the review (`created_at` = the operator date,
`created_at_source: "operator"`, normal `review_at =
effective_created_at + retention_days` clock) and removable
through the normal remove path. Audit first: the timestamp-less
listed rows are exactly the three `media_disk` shapes — bytes
with no sidecar, malformed sidecars, sidecars with no
`created_at` field — plus, excluded from this batch,
`chat_generated_media` blobs (DB rows, prune-only, never
removable here by design — a date would make them eligible but
still unremovable), orphan design dirs (directories, not files
— removal would need a new row-less `rmtree` branch), and plain
`uploads/` files with no DB row (not listed anywhere — a
separate listing gap). New operator-CLI subcommands
`set-review-date` / `clear-review-date` (CLI only, no HTTP
endpoint): set requires the row listed timestamp-less in a fresh
review, refuses a row that already has a clock, a future or
unparseable date, and any non-`media_disk` category; no
`--confirm` (non-destructive — it only makes a row eligible for
a later `--confirm`ed removal); re-setting overwrites (each set
writes a new audit row, so history is in the audit log);
clearing a row with no entry is refused. Audit: set writes one
`security_audit` row, action `legacy.quarantine.set_review_date`,
`run_id` the row id, `user_id` `operator`, before the dates file
is written; clear writes `legacy.quarantine.clear_review_date`;
removal writes exactly one `legacy.quarantine.remove` row as
before. The date is NOT recorded in the review report (hand-
editable input — the fresh recompute must not trust it), NOT in
the DB (review opens it read-only; no schema change), NOT in the
sidecar (mutates evidence; impossible for bytes with no sidecar
and malformed sidecars), and NOT from file mtime (no clock
invented from mtime — the designs-removal decision). A record
timestamp always wins over an operator date if both exist.
Removal follows the existing discipline exactly, plus two
date-specific refusals: the report applied dates but `remove`
was given no `--review-dates`, and the reviewed operator date
differs from the fresh recompute's (dates file edited between
review and remove). If the file disappears before removal, the
fresh recompute no longer lists it and removal is refused with
nothing written. The `media_disk` remove branch needs no new
branch for bytes with no sidecar (it deletes the byte file
itself); its `disk_targets` are deduplicated so the path is
reported once. The dates-file format is category-keyed, so a
later batch can extend the same mechanism to orphan design dirs
as an explicit reviewed extension (done 2026-12-04, SG-0094/SG-0147
— orphan design dirs split; see CODEX_PROGRESS.md). The exact-18 review set is
unchanged for rows without an operator-set date. Tests:
`tests/test_legacy_phase4_quarantine.py` (now 32 passed, 8 new —
see the split note's test list in CODEX_PROGRESS.md).

Plain uploads listing gap (2026-12-04, SG-0094/SG-0147) — the
extension the split note above left open: top-level `uploads/`
files with no DB row are now listed as a new `uploads_disk`
category in both the inventory (unknown provenance,
known/inferable always 0, extra `files_without_row`) and the
retention review (row id the file's uploads-relative filename;
identity the `(category, row_id)` pair). A file is listed exactly
when its resolved path matches no `uploaded_files.stored_path`
(absolute as-is, relative resolved against the review's uploads
dir); a file matching any row — owned, legacy, or inferable — is
that row's bytes and is never listed. Only top-level regular
files are enumerated (subdirectories never are: `media/` belongs
to `media_disk`, `design-systems/` files are design-system
contracts under their own CRUD); symlinks follow the `media_disk`
pattern (listed, flagged in the detail; removal unlinks the link
itself, never the target, and refuses a link escaping the uploads
dir). The clock is the operator-set review date (`REVIEW_DATE_
CATEGORIES` gains `uploads_disk`; no dates-file format change, so
the version stays 1) — no clock is invented from mtime, and a
record timestamp always wins (vacuous here: no record exists).
Removal deletes the disk file only, through the existing remove
discipline (same refusal order, `--confirm`, uploads-dir matching,
operator-date refusals, audit-first one transaction, unlink after
commit); there is no DB row to delete and no `NotebookSource` /
`Message` / `CrawlPage` cleanup applies (the file has no id, and
those columns hold ids, not paths). No special-casing for
`devqa.db` (the QA database at the uploads root would be listed
if present — no exclusion list; the operator judges by filename).
The exact-18 review set is unchanged for fixtures without such
files. Tests: `tests/test_legacy_phase4_quarantine.py` (8 new, 40
passed total) and `tests/test_legacy_ownership_inventory.py`
(2 new, 6 passed total) — see CODEX_PROGRESS.md.

Chroma orphan chunks split (2026-12-04, SG-0094/SG-0147) — the
"orphan chunks after quarantine remove (inert)" residual above is
now closed, with evidence instead of the repeated assertion. Audit:
repo-wide grep for `document_chunks` finds only `rag.py`,
`files_routes.py`, and tests — no stats/counts/admin/debug
endpoint, no migration script touches the collection; the six touch
sites are `_get_collection`, `index_document` (delete-then-add per
`file_id`; writers: upload before the row commit, URL and crawl
ingest after it), `retrieve_relevant_chunks` (`query` with
`where={"file_id": {"$in": file_ids}}`; call sites: `GET
/knowledge/retrieve`, chat stream, notebook `_full_source_text`),
`retrieve_hybrid_chunks` (`query` plus the keyword-pool `get`;
call site: workflow retrieve node), `delete_document_chunks`
(callers: owner delete, upload-failure `finally`), and
`reset_vector_index` (test-only). Every retrieval call passes
`file_ids` selected by SQL first through `rag_visibility.py`,
which requires a live `uploaded_files` row and excludes
`deletion_pending` — so an orphan chunk's `file_id` can never enter
any `query`/`get`, verified for all four call sites plus the hybrid
keyword pool; the chat-stream and notebook `extracted_text`
fallbacks operate on the same already-selected SQL file objects.
Id reuse is impossible in practice: every `UploadedFile` id is
`uuid.uuid4().hex[:12]` (48 random bits, `models.new_id` default),
no code reuses one, the PK would reject a duplicate insert, and
`index_document` deletes-then-adds per `file_id` anyway. Only two
production paths delete an `UploadedFile` row (owner delete,
quarantine remove); chat delete and project delete delete no file
rows, so they create no orphans. Decision, option (A) split by
path: the HTTP owner delete already deletes chunks inline and its
fail-closed 503 (`file_cleanup_pending`, file stays
`deletion_pending`, retryable) is KEPT — best-effort was rejected
because it would silently create orphans on the path that today
creates none, while the 503 costs only a retry. The operator CLI
is stdlib-only (no app/`chromadb` import, DB copy, no
`CHROMA_DB_PATH`), so it cannot delete chunks itself, and shelling
out to the app venv would couple the operator tool to the
deployment layout and could fail a removal — so `remove_row` for
`uploaded_files` (and `uploads_disk`) reports `chunks_removed:
False` plus a `chunks_note` naming the sweep, and never blocks the
removal on Chroma. The sweep is the new app-side script
`scripts/prune_orphan_chunks.py`: it reads live `uploaded_files`
ids read-only, lists chunk `file_id`s (new `rag.
list_chunk_file_ids()`, paginated metadata-only `get`, `None` when
the store is unreachable), and deletes only chunks whose `file_id`
matches no row — re-checking each candidate against the DB
immediately before deleting it — requiring `--confirm` to delete
(dry run otherwise), and refusing a DB without the table. It also
handles pre-existing orphans (historic quarantine removals):
deleting them is safe because retrieval can never return a chunk
whose `file_id` has no row, and `deletion_pending` rows still exist
so their chunks are never swept. The one residual race is
documented, not hidden: upload indexes chunks before the row
commit, so a sweep running mid-upload could delete a just-indexed
file's chunks — the per-id re-check shrinks the window to
microseconds, the documented practice is to run the sweep when no
upload is in flight, and the consequence is bounded (the row keeps
its `extracted_text`; retrieval falls back to full-text stuffing).
No retrieval-visibility change, no embedding-model or index-format
change. Tests: `tests/test_legacy_chroma_orphan_chunks.py` (9 new)
— see CODEX_PROGRESS.md.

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

## 5. Decided (2026-12-04, by delegation — see the single-owner entry below)

The open decisions in this section are now decided. The section
heading keeps its original wording so older references still land
here; each entry is marked DECIDED with its reasoning.

- **Single-owner legacy? DECIDED 2026-12-04 (SG-0094/SG-0147, by
  delegation — Abhishek: "do it which is correct and good and best
  for sangam and the requirement, don't ask me next"). The end state
  is single-owner as the TARGET DIRECTION, not a deadline: every
  legacy row ends up owned by exactly one account via the existing
  claim (Phase 2) / auto-adoption (Phase 3) / quarantine-removal
  (Phase 4) paths, and every category now has a claim path (files,
  media sidecars, chat-generated media, chats, designs, memory) —
  except the enumerated permanent exceptions below, for which
  ownerless-forever is the accepted steady state, not a failure.
  Unclaimed-but-claimable rows stay legacy-readable under the
  legacy-allowance indefinitely: no forced deadline, no
  auto-adoption of unknown rows, no bulk backfill, no guessed
  owners, no admin role, no silent re-owning (reading a legacy row
  never claims it — pinned by
  `tests/test_legacy_single_owner_end_state.py`). Reasoning: the
  whole plan's direction is inventory → claim → adoption →
  quarantine → enforcement, and every category now has a claim
  path; leaving rows permanently ownerless by default would keep
  them readable via visibility but un-deletable by anyone and
  un-exportable cleanly, which is exactly the cost the plan was
  written to retire. The exceptions are where single ownership is
  impossible or meaningless, and forcing it there would take
  something from another account or invent data:
  (1) ambiguous multi-owner `chat_generated_media` blobs
  (referenced by chats of different owners) — owning it for one
  account takes it from the others; claim is refused and the blob
  stays legacy (Phase 2 test
  `test_multi_owner_blob_stays_legacy`);
  (2) legacy `provider_keys` rows — no project/chat/file linkage
  exists to check a claim against, so any account could seize a
  key it never owned; legacy rows are never resolved, are
  deletable by any account, and re-PUT creates an owned row
  (provider-keys scoping split, decided);
  (3) record-less disk artefacts (orphan design dirs, disk files
  with no DB row) — no row to own; orphan design dirs are listed,
  never eligible without an operator-set review date, and removable
  once dated (no clock invented — the operator-set review-date
  split, 2026-12-04, covers listed `media_disk` disk files with no
  record, giving them an effective `created_at` from an
  operator-side dates file; the plain-uploads listing gap split,
  2026-12-04, extends the same mechanism to top-level `uploads/`
  files with no row, listed as `uploads_disk` with the same clock;
  and the orphan design dirs split, 2026-12-04, extends it to
  orphan design dirs under category `design_projects`, with a
  row-less `rmtree` branch in `remove_row`);
  (4) Chroma orphan chunks after quarantine remove — closed
  2026-12-04 (HTTP delete removes chunks inline, fail-closed 503;
  operator path via the prune sweep; see the split below).
  Notebook/Artifact/NotebookSource/NotebookNote rows need no claim
  path: their `user_id` columns are non-nullable and always set to
  the creator at creation, so no legacy row of those kinds can
  exist via production code (see the Artifact/Notebook decision
  below). The remaining deliberate residuals are unchanged:
  other accounts' `kind="chat"` sources surviving an HTTP chat
  delete (their rows are owned by their adder — deleting them
  would be cross-account deletion without a gate), orphan design
  dirs (now clocked by the operator-set review date and removable
  through the row-less `rmtree` branch — see the orphan design
  dirs split below) and plain `uploads/` files with no
  DB row (now listed as `uploads_disk`, clocked by the operator-set
  review date, and removable through the normal remove path — see
  the plain-uploads listing gap split above). The other out-of-scope dangling references
  are now decided by the 2026-12-04 stale-pointers split below:
  `CrawlPage.file_id` is cleared on both file-delete paths;
  workflow-JSON `file_ids` and the `NotebookNote` / `Insight` /
  `Transform` stale pointers are deliberately left (display-only
  provenance, or already filtered by `rag_visible_file_ids`).
- **RAG variant: DECIDED 2026-12-04 — keep owner-or-linked, do NOT
  adopt owner-only.** The RAG leg keeps the rule in
  `backend/rag_visibility.py`: a file's chunks are retrievable by
  user U iff `owner_id == U`, or (`owner_id IS NULL` AND the file
  is linked to U via one of their projects or referenced in
  `Message.file_ids` of a chat visible to U). Reasoning: owner-only
  would cut RAG for legacy files a user legitimately uses via
  their own project or a chat they can see — the exact legitimate
  uses the migration preserves everywhere else (legacy-allowance
  for list/preview; project/chat linkage is the same inference
  chain adoption uses). The link is a positive, auditable
  relationship the user already has, not mere visibility; and
  under the single-owner decision above, unclaimed rows stay
  usable until claimed, so RAG must not require claiming first —
  a user who can see a legacy file in their own project and could
  claim it in one click getting zero RAG from it until they claim
  would be a pointless cliff. The rule stays strict where it
  matters: an unlinked legacy file returns no chunks, another
  account's file returns nothing, the global sweep filters before
  the limit. Pinned by `tests/test_legacy_rag_retrieval.py`
  (project-link and chat-link legs return chunks; unlinked returns
  nothing) and recorded as the final decision in the module
  docstring.
- **Artifact/Notebook non-nullable `user_id` schema: DECIDED
  2026-12-04 — keep dropping legacy Artifact / NotebookNote /
  NotebookSource rows on project import; NO migration, NO
  nullable `user_id`.** Reasoning, verified against the code
  before deciding: (1) Sangam's own exporter never produces a
  legacy document/note/webpage — the v2 export queries return
  only the exporter's own rows (`Artifact.user_id == exporter`,
  `NotebookNote.user_id == exporter AND Notebook.user_id ==
  exporter`, `NotebookSource.user_id == exporter`) and the export
  code sets `row["legacy"] = False` for those kinds with an
  explicit comment — so a `legacy: true` document/note/webpage in
  an import can only come from a hand-edited or foreign snapshot,
  and the drop branch is a defensive guard for untrusted input,
  not a live data-loss path; (2) restoring ownerless would create
  rows no account can ever reach — notebooks/artifacts have NO
  legacy-allowance anywhere, every gate is strict `user_id ==
  caller` (`_get_notebook` / `_get_source` / `_get_note` 404 on
  mismatch including NULL, list queries filter `user_id ==
  user.id`, project source queries filter the same) — ownerless
  rows would be invisible orphans, strictly worse than an honest,
  counted, audited drop; (3) making them restorable would need
  nullable `user_id` on six tables (Notebook, NotebookSource,
  NotebookNote, Artifact, plus Transform/SavedTransform/Insight
  for consistency), legacy-allowance gates across
  `notebooks_routes`, `artifacts_routes` and the project source
  queries, AND new claim endpoints for notebooks/artifacts (none
  exist) — a large new ownership surface for content whose text
  the importer already keeps (the export file itself, and the
  files leg restores legacy excerpts ownerless and claimable);
  (4) the alternative — restore importer-owned — would silently
  steal them, already rejected in the exports batch. The drop
  stays honest: counted per kind in `dropped_sources` in the
  import response and in the `project.import` audit row, and it
  leaves no empty container behind (a dropped note/webpage
  creates no Notebook row — pinned by
  `tests/test_legacy_single_owner_end_state.py`, which also pins
  the export-side proof that documents/notes/webpages are never
  legacy in an export this code produces). The
  `_restore_project_sources` docstring records this as the final
  decision. No Alembic migration is written for this batch; the
  pre-existing duplicate revision `d4e5f6a7b8c9` is untouched.
- **URL-ingested placeholders** (`stored_path=""`): DECIDED
  2026-12-04 as part of the single-owner decision — historic
  placeholders are first-class claimable files, not text-only
  index entries to leave ownerless. Phase 1 stops new ones; the
  Phase 2 file-claim tests already prove a placeholder row is
  claimed and deleted by its claimer. No code change.
- **`provider_keys`**: global keys with no owner — leave global, or
  scope per account? **Decided in the provider-keys scoping split
  (2026-12-04, SG-0094/SG-0147): scoped per account** — `user_id`
  (nullable, FK to users) + composite PK `(provider_id, user_id)`;
  resolution is own DB key → operator env key → no key; legacy
  (NULL-owner) rows are never resolved, listed legacy-only with no
  masked fragment, deletable by any account, and re-PUT creates an
  owned row (re-entry, not silent re-assignment); no claim flow for
  legacy keys (rejected: no project/chat/file linkage exists to check
  a claim against); OAuth callback stores the user from the verified
  state token; gateway resolves through the user-scoped resolver; key
  set/delete is audited (`provider_key.set` / `provider_key.delete`).
- **Retention periods**: no auto-delete exists for chats, media, or
  uploads today (only `POST /artifacts/retention/prune`, owner-
  scoped, explicit). Any retention period for unknown legacy rows
  is a policy decision, not an engineering default.
- **Exports**: chat/project/memory exports omit owner fields, so a
  re-imported legacy item becomes owned by the importer with its
  history erased. **Decided in the exports-owner-fields batch
  (2026-12-04, SG-0094/SG-0147): exports preserve provenance** —
  chat/project exports carry the legacy flag + opaque owner id,
  imports never silently re-own (legacy imports ownerless,
  foreign-owned project conversations import ownerless, legacy
  v2 UploadedFile excerpts restore ownerless, legacy
  Artifact/Notebook/NotebookSource rows are dropped with a
  warning count), memory export excludes legacy rows and gains
  `POST /memory/import` + `POST /memory/{id}/claim`. Old exports
  without provenance keep today's importer-owned behaviour.
- **System backup**: `GET /system/backup` bypassed per-file
  ownership. **Decided in Phase 5 (2026-12-03): the HTTP endpoint
  is removed** — admin-only is unimplementable (no admin role)
  and an owner-scoped export is not feasible in a narrow slice;
  backup is the operator CLI (`python -m cli backup`). A future
  owner-scoped export could reintroduce an HTTP backup, but it
  needs per-row filtering across every table, not a zip of the
  whole database.
- **Ownership-residual re-decision (2026-12-06, SG-0094/SG-0147,
  D-OWN2-1/D-OWN2-5 — by delegation).** The remaining residuals
  are re-audited and AFFIRMED deliberate, not closed by new code:
  (1) other accounts' `kind="chat"` sources surviving an HTTP
  chat delete — the deleter's authority covers their chat, not
  another account's notebook rows (`summary_text` /
  `context_mode` / organisation); the row stays dangling and
  degrades gracefully, and its owner deletes it; distinguished
  from `Message.file_ids` stripping (pointer removed from the
  other account's surviving row) and from the quarantine CLI
  (operator-reviewed, audited, explicit per-row action). Pinned
  by `tests/test_legacy_chat_delete_notebook_chat_sources.py`.
  (2) `chat_generated_media` blobs stay prune-only — no
  timestamp, so no retention clock and no quarantine removal;
  deletion is offered for every reachable blob via its
  referencing chat (`prune_generated_media`); unreferenced blobs
  are inert and unreachable, and no supported path creates them,
  so no sweep script is built. (3) Legacy-upload cleanup is
  closed: row-backed ownerless uploads, row-less `uploads_disk`
  files and orphan design dirs each have an inventory → review
  → remove path (operator-set review date where no clock
  exists). With these affirmed, SG-0094 and SG-0147 flip to
  Implemented (live hosted acceptance stays BLOCKED for
  SG-0094); SG-0095 stays Partially implemented (D-OWN2-4).
