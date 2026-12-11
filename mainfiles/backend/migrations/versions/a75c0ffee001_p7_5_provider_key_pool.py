"""p7-5: multi-key pool per provider + per-model lockouts

Revision ID: a75c0ffee001
Revises: p71a1b2c3d4e
Create Date: 2026-12-12

Phase 7 P7-5 (OmniRoute ADAPT, MIT): ``provider_keys`` moves from
the composite ``(provider_id, user_id)`` primary key (exactly one
key per provider per account) to a surrogate ``id`` primary key so
an account can hold a pool of keys per provider, each with label /
priority / enabled + persisted per-connection health
(``terminal_reason``, ``cooldown_until``, failure streak). Existing
rows copy verbatim — encrypted bytes are never decrypted — and keep
serving as the pool primary. ``provider_model_lockouts`` is new:
one model locked on one connection.

Mirror of ``Base.metadata.create_all`` + the startup rebuild in
``database._rebuild_provider_keys_pk`` (see
``tests/test_alembic_chain.py``). Unlike the startup rebuild (which
tolerates NULL ``updated_at`` on arbitrary old databases), this
chain-built input has NOT NULL timestamps by construction, so
``created_at``/``updated_at`` declare NOT NULL here, matching the
model exactly.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "a75c0ffee001"
down_revision: str | Sequence[str] | None = "f5c0a1b2c3d4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "CREATE TABLE provider_keys_new ("
        "id VARCHAR(12) NOT NULL, "
        "provider_id VARCHAR(32) NOT NULL, "
        "user_id VARCHAR(12), "
        "api_key_encrypted BLOB NOT NULL, "
        "label VARCHAR(80) NOT NULL, "
        "priority INTEGER NOT NULL, "
        "enabled BOOLEAN NOT NULL, "
        "terminal_reason VARCHAR(40), "
        "cooldown_until DATETIME, "
        "consecutive_failures INTEGER NOT NULL, "
        "last_error_category VARCHAR(40), "
        "last_used_at DATETIME, "
        "created_at DATETIME NOT NULL, "
        "updated_at DATETIME NOT NULL, "
        "PRIMARY KEY (id), "
        "FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE)"
    )
    op.execute(
        "INSERT INTO provider_keys_new (id, provider_id, user_id, "
        "api_key_encrypted, label, priority, enabled, terminal_reason, "
        "cooldown_until, consecutive_failures, last_error_category, "
        "last_used_at, created_at, updated_at) "
        "SELECT lower(hex(randomblob(6))), provider_id, user_id, "
        "api_key_encrypted, '', 0, 1, NULL, NULL, 0, NULL, NULL, "
        "updated_at, updated_at FROM provider_keys"
    )
    op.execute("DROP TABLE provider_keys")
    op.execute("ALTER TABLE provider_keys_new RENAME TO provider_keys")
    op.execute(
        "CREATE INDEX ix_provider_keys_provider_id "
        "ON provider_keys (provider_id)")
    op.execute(
        "CREATE INDEX ix_provider_keys_user_id "
        "ON provider_keys (user_id)")
    op.execute(
        "CREATE TABLE provider_model_lockouts ("
        "id VARCHAR(12) NOT NULL, "
        "provider_key_id VARCHAR(12), "
        "provider_id VARCHAR(32) NOT NULL, "
        "user_id VARCHAR(12), "
        "model_id VARCHAR(200) NOT NULL, "
        "reason VARCHAR(40) NOT NULL, "
        "locked_until DATETIME, "
        "created_at DATETIME NOT NULL, "
        "updated_at DATETIME NOT NULL, "
        "PRIMARY KEY (id), "
        "FOREIGN KEY (provider_key_id) REFERENCES provider_keys (id) "
        "ON DELETE CASCADE, "
        "FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE)"
    )
    for column in ("provider_key_id", "provider_id", "user_id", "model_id"):
        op.execute(
            f"CREATE INDEX ix_provider_model_lockouts_{column} "
            f"ON provider_model_lockouts ({column})")


def downgrade() -> None:
    # Back to one key per (provider, account): the pool primary
    # (lowest priority, then oldest) survives; extra pool keys and
    # lockouts are dropped — downgrading loses them by design.
    op.execute("DROP TABLE provider_model_lockouts")
    op.execute(
        "CREATE TABLE provider_keys_old ("
        "provider_id VARCHAR(32) NOT NULL, "
        "user_id VARCHAR(12), "
        "api_key_encrypted BLOB NOT NULL, "
        "updated_at DATETIME NOT NULL, "
        "PRIMARY KEY (provider_id, user_id), "
        "FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE)"
    )
    op.execute(
        "INSERT INTO provider_keys_old (provider_id, user_id, "
        "api_key_encrypted, updated_at) "
        "SELECT provider_id, user_id, api_key_encrypted, updated_at "
        "FROM provider_keys WHERE id IN ("
        "SELECT id FROM provider_keys AS pk WHERE NOT EXISTS ("
        "SELECT 1 FROM provider_keys AS other "
        "WHERE other.provider_id = pk.provider_id "
        "AND other.user_id IS pk.user_id "
        "AND (other.priority < pk.priority "
        "OR (other.priority = pk.priority "
        "AND other.created_at < pk.created_at))))"
    )
    op.execute("DROP TABLE provider_keys")
    op.execute("ALTER TABLE provider_keys_old RENAME TO provider_keys")
