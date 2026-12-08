# Rollback plan for significant architecture changes (SG-0137)

Written 2026-12-05 (P0 cluster D). This is the single rollback procedure for
the repo; per-batch checkpoint entries in `docs/planning/CODEX_PROGRESS.md`
record behaviour and schema changes, and `CHANGELOG.md` is the release
changelog (dated 2026-12-05 programme entry covers clusters A–D).

Principles: work stays local until a fresh explicit push instruction exists
(no push in this programme or in any stabilisation batch). Push state
(2026-12-07, stabilisation batch 13 — canonical record, see RESUME.md):
the last push to the OLD branch `integration/full-program` is the successful
2026-12-03 snapshot (`4454d567`); the NEW branch
`integration/full-program-2026-12-05` holds two Dec-5 pushes (565/168/0, then
637/96/0, head `1871a756`) and the Dec-6 third push (729/4/0 + stabilisation
batch 1, head `45377c9f` — the current remote head of the new branch; 9 e2e
visual-baseline PNGs were excluded and stay local-only). **Update (2026-12-08,
Phase 2D FIN-9, Pass 1):** the Dec-7 fourth push to the same new branch
succeeded (Phase 2 COMPLETE, 729/4/0, head `83eef064` — the current remote
head; sync record `~/workspace/sangam.muse-github-snapshot-sync.json` now
31 entries). Phase 2B/2C/2D work since then is local-only, no push. Local and remote
histories have diverged on both branches — never pull/merge/rebase; a future
snapshot push uses the sync record as its base. The sync record
`~/workspace/sangam.muse-github-snapshot-sync.json` (31 entries) must never
be deleted or overwritten. Never use destructive resets, force pushes or rebases. Before any
significant change, copy the live SQLite file and record its SHA-256 (the
inventory/quarantine precedent: a read-only review proves nothing changed by
hash).

## 1. Schema migration rollback

Sangam's migrations run at startup in `mainfiles/backend/database.py`:
`init_db` → `create_all` → `_add_missing_columns` (ADD COLUMN only) →
`_rebuild_provider_keys_pk` (table rebuild for a PK change). An
Alembic version chain DOES exist in the repo (`mainfiles/backend/alembic.ini`
+ `mainfiles/backend/migrations/versions/`, 14 revisions, single head
`668a2ccbe121` — verified mirror of the startup schema since stabilisation
batch 1; the "no versions/ directory" claim was true only before batch 1).
The schema rollback below is still the reverse table-rebuild, not an
Alembic downgrade: the live path is startup `create_all` + ALTERs and the
Alembic chain is its verified mirror, so a rollback reverses the live-path
change directly (and the mirror revision is added or removed with it).

### 1.1 The provider_keys PK rebuild (rehearsed shape)

Forward (production code, `database.py::_rebuild_provider_keys_pk`): create
`provider_keys_new` with the composite `(provider_id, user_id)` PK, copy rows
verbatim (encrypted bytes are never decrypted), drop `provider_keys`, rename.
Idempotent: a table already on the composite PK, or a missing table, is left
alone.

Rollback (documented reverse rebuild — `scripts/rehearse_provider_keys_rollback.py`):

```sql
CREATE TABLE provider_keys_legacy (
  provider_id VARCHAR(32) NOT NULL,
  user_id VARCHAR(12) REFERENCES users(id) ON DELETE CASCADE,
  api_key_encrypted BLOB NOT NULL,
  updated_at DATETIME,
  PRIMARY KEY (provider_id));
INSERT INTO provider_keys_legacy
  (provider_id, user_id, api_key_encrypted, updated_at)
  SELECT provider_id, user_id, api_key_encrypted, updated_at FROM provider_keys;
DROP TABLE provider_keys;
ALTER TABLE provider_keys_legacy RENAME TO provider_keys;
```

**Precondition (proven by rehearsal, not assumed):** the rollback REFUSES when
any provider has keys for two accounts — the legacy single-column PK cannot
hold them (`UNIQUE constraint failed: provider_keys.provider_id`). Operator
action before retrying: remove the second account's key for that provider
(`DELETE FROM provider_keys WHERE provider_id = ? AND user_id = ?` — the key
itself is re-creatable by the account; the removal is recorded in the audit
log). A failed rollback attempt leaves a partial `provider_keys_legacy` table
behind; drop it (`DROP TABLE IF EXISTS provider_keys_legacy`) before retrying,
and verify the live table is untouched (row count unchanged).

### 1.2 Rehearsal result (2026-12-05)

`scripts/rehearse_provider_keys_rollback.py` on a scratch DB (3 seeded rows,
legacy PK): forward migration → composite PK, 3 rows intact; second-account
insert for the same provider succeeds (4 rows — the point of the migration);
rollback refused as designed with `IntegrityError`; after the operator removed
the second account's key, rollback → legacy PK, 3 rows byte-identical;
re-apply → composite PK, 3 rows byte-identical. Verdict: PASS — "forward ->
second-account insert -> rollback refused (precondition) -> operator removal
-> rollback -> re-apply, all surviving rows byte-identical". Re-run with
`.venv-linux/bin/python scripts/rehearse_provider_keys_rollback.py`.

### 1.3 ADD COLUMN migrations

`_add_missing_columns` only adds columns; rolling one back is `ALTER TABLE …
DROP COLUMN` (SQLite ≥ 3.35) after verifying no code reads the column, or —
simpler and safer — leaving the unused column in place. Default: leave the
column; dropping is a separate, reviewed change, never part of a rollback.

## 2. Snapshot-push rollback

The GitHub connector snapshot push squashes local commits into one snapshot
commit on `integration/full-program` (local and remote histories diverged
after 2026-12-03; do NOT pull/merge/rebase against origin). To roll the
remote back to an earlier snapshot:

1. Note the current remote head (`list_commits`) and the target snapshot
   (the earlier remote head from the sync record, e.g. `4454d567`).
2. In a scratch worktree at the target local state, run the snapshot push
   with the sync record (`~/workspace/sangam.muse-github-snapshot-sync.json`)
   as its base, so the push replaces the remote head with the earlier tree.
3. Verify with `list_commits` that the remote head is the target snapshot,
   and update the sync record to the new base.
4. Local history is untouched by this (local commits are never rewritten).

This path has NOT been rehearsed live (a live rehearsal would move the real
remote head). It is a procedure, not a proven run — recorded honestly here;
rehearse it only against a scratch repository, never against
`keshria-hacker/sangam`.

## 3. Configuration rollback

Config changes (`.env`, `mainfiles/backend/config.py` defaults, compose
files, `supervisord.conf`) carry no migration: revert the file(s) to the
previous commit (`git show <commit>:<path>`) and restart the service. The
single-source-of-truth table in `docs/planning/DUPLICATION_AUDIT.md` §3 says
which file owns each config area. The one known duplicated config source —
the `redis` service in both compose files — is guarded by
`scripts/audit_duplication.py`: if the two stanzas ever differ, the audit
fails, so a config rollback must restore both files together.

## 4. Release / batch rollback

Each programme batch lands as two local commits (implementation, then docs).
To roll a batch back:

1. `git log --oneline -5` to identify the batch's two commits.
2. In a scratch worktree first: `git revert --no-commit <docs-commit> <impl-commit>`
   (docs first — the docs commit may touch files the impl commit created),
   then run the record checks (`scripts/check_reference_inventory.py`,
   `scripts/generate_sbom.py --help` / regeneration diff, the docs-drift test)
   to prove the reverted tree is coherent.
3. Only then revert in the real worktree with two `git revert` commits (never
   a reset), run the full isolated suite, and record the revert in RESUME.md
   + CODEX_PROGRESS.md + CHANGELOG.md.

### 4.1 Rehearsal result (P0 cluster D batch, 2026-12-05)

- Stage (a) — implementation commit `a046c8a` reverted in a scratch worktree
  (`git revert --no-commit a046c8a`): clean, no conflicts; `git diff a1f423b
  --stat` after the revert is EMPTY (the reverted tree is byte-identical to
  the pre-batch state); the pre-existing docs-drift test passes on the
  reverted tree (1 passed, log
  `test-results/dec05-p0d-release-rehearsal.log`, exit 0).
- Stage (b) — both batch commits (`4517479` + `a046c8a`) reverted in a scratch
  worktree (`git revert --no-commit 4517479 a046c8a`): clean, no conflicts;
  `git diff a1f423b --stat` after the revert is EMPTY (the whole batch is
  cleanly revertible to the pre-batch state); the pre-existing docs-drift
  test passes on the reverted tree (1 passed, log
  `test-results/dec05-p0d-release-rehearsal.log`, exit 0).

## 5. Data backup before a significant change

1. Stop the app (or take the copy with the app idle — SQLite WAL must be
   checkpointed; use the app's own backup/export path where one exists).
2. Copy the database file to `backups/<date>-<change>.db` and record
   `sha256sum` before and after the change.
3. Keep the copy until the change is verified (full isolated suite green);
   delete only by explicit decision, never as part of the change itself.
