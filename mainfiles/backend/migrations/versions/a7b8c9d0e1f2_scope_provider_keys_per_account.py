"""scope provider_keys per account

Revision ID: a7b8c9d0e1f2
Revises: f6a7b8c9d0e1
Create Date: 2026-12-04

Provider keys scoping (SG-0094 / SG-0147): add a nullable ``user_id``
column (FK to ``users``) to ``provider_keys`` and change the primary
key from ``provider_id`` alone to ``(provider_id, user_id)``, so each
account holds at most one key per provider. Existing rows keep
``user_id = NULL`` — legacy/global, unattributed; provenance does not
exist for them and must not be guessed.

SQLite cannot ALTER a primary key in place (and its PK constraint
carries no name for Alembic's batch mode to drop), so the upgrade
rebuilds the table with plain DDL: new table, copy rows verbatim —
encrypted bytes are never decrypted — swap, drop. The downgrade
rebuilds it back to the old single-column key; rows with a non-NULL
``user_id`` are deleted by the downgrade first (they cannot exist
under the old schema), which is documented rather than silently
merging one account's key into a global row.
"""

from collections.abc import Sequence

from alembic import op

revision: str = 'a7b8c9d0e1f2'
down_revision: str | Sequence[str] | None = 'f6a7b8c9d0e1'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "CREATE TABLE provider_keys_new ("
        "provider_id VARCHAR(32) NOT NULL, "
        "user_id VARCHAR(12) REFERENCES users(id) ON DELETE CASCADE, "
        "api_key_encrypted BLOB NOT NULL, "
        "updated_at DATETIME, "
        "PRIMARY KEY (provider_id, user_id))"
    )
    op.execute(
        "INSERT INTO provider_keys_new "
        "(provider_id, user_id, api_key_encrypted, updated_at) "
        "SELECT provider_id, NULL, api_key_encrypted, updated_at "
        "FROM provider_keys"
    )
    op.execute("DROP TABLE provider_keys")
    op.execute("ALTER TABLE provider_keys_new RENAME TO provider_keys")


def downgrade() -> None:
    # Owned rows cannot survive the old single-column key: deleting
    # them (rather than merging them into one global row) is the only
    # honest downgrade — a merged row would silently hand one
    # account's key to every account.
    op.execute("DELETE FROM provider_keys WHERE user_id IS NOT NULL")
    op.execute(
        "CREATE TABLE provider_keys_old ("
        "provider_id VARCHAR(32) NOT NULL, "
        "api_key_encrypted BLOB NOT NULL, "
        "updated_at DATETIME, "
        "PRIMARY KEY (provider_id))"
    )
    op.execute(
        "INSERT INTO provider_keys_old "
        "(provider_id, api_key_encrypted, updated_at) "
        "SELECT provider_id, api_key_encrypted, updated_at "
        "FROM provider_keys"
    )
    op.execute("DROP TABLE provider_keys")
    op.execute("ALTER TABLE provider_keys_old RENAME TO provider_keys")
