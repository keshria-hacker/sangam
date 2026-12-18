"""fix5-sec: widen secret-at-rest columns

Revision ID: f5sec1a2b3c4
Revises: f3undo1a2b3
Create Date: 2026-12-18

FIX5-SEC schema decision (docs/planning/fix5/SECURITY.md): keep
the existing column names, widen them, and prefix the stored
form. ``workflows.webhook_secret`` String(64) -> String(255)
holds ``enc:v1:<Fernet ciphertext>`` (an HMAC key must be
recoverable, so it is encrypted, never hashed);
``custom_agents.share_token`` String(48) -> String(80) holds
``sha256:<hex>`` (a bearer token only ever compared, shown once).

This revision only widens the declared types. The data upgrade
(encrypt/hash legacy plaintext rows, existing links and signed
webhooks keep working) runs in ``database._protect_legacy_secrets``
at startup, because Alembic has no MASTER_KEY and startup is the
live schema path; SQLite also does not enforce VARCHAR length, so
an existing database is safe before this revision runs.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f5sec1a2b3c4"
down_revision: str | Sequence[str] | None = "f3undo1a2b3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("workflows") as batch:
        batch.alter_column(
            "webhook_secret",
            existing_type=sa.String(length=64),
            type_=sa.String(length=255),
            existing_nullable=True,
        )
    with op.batch_alter_table("custom_agents") as batch:
        batch.alter_column(
            "share_token",
            existing_type=sa.String(length=48),
            type_=sa.String(length=80),
            existing_nullable=True,
        )


def downgrade() -> None:
    # Schema only: values already upgraded to enc:v1:/sha256: form
    # are longer than the old widths and would truncate on a strict
    # database. Downgrading past this revision therefore also
    # needs the pre-FIX5 code, which cannot read the new forms.
    with op.batch_alter_table("custom_agents") as batch:
        batch.alter_column(
            "share_token",
            existing_type=sa.String(length=80),
            type_=sa.String(length=48),
            existing_nullable=True,
        )
    with op.batch_alter_table("workflows") as batch:
        batch.alter_column(
            "webhook_secret",
            existing_type=sa.String(length=255),
            type_=sa.String(length=64),
            existing_nullable=True,
        )
