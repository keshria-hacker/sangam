"""p7-11: artifact KV storage table (merges the three P7 heads)

Revision ID: p711a1b2c3d4
Revises: b73c0ffee001, p71a1b2c3d4e, a7c2e5f19b04
Create Date: 2026-12-12

Phase 7 P7-11: ``artifact_kv_entries`` — owner-scoped key-value
state per artifact mini-app (validated JSON text + byte count,
unique per artifact+key, cascade with artifact and account).
Mirrors ``Base.metadata.create_all`` for the model in models.py.

The base carried three children of ``f5c0a1b2c3d4`` (P7-1, P7-2,
and the P7-5→P7-10→P7-8→P7-3 chain); this revision's tuple
``down_revision`` merges all three heads, restoring a single head.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "p711a1b2c3d4"
down_revision: str | Sequence[str] | None = 'p72b1a2c3d4e'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "artifact_kv_entries",
        sa.Column("id", sa.String(12), nullable=False),
        sa.Column("artifact_id", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("key", sa.String(128), nullable=False),
        sa.Column("value_json", sa.Text(), nullable=False),
        sa.Column("value_bytes", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["artifact_id"], ["artifacts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_artifact_kv_entries_artifact_id", "artifact_kv_entries",
        ["artifact_id"])
    op.create_index(
        "ix_artifact_kv_entries_user_id", "artifact_kv_entries",
        ["user_id"])
    op.create_index(
        "ix_artifact_kv_unique", "artifact_kv_entries",
        ["artifact_id", "key"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_artifact_kv_unique", table_name="artifact_kv_entries")
    op.drop_index(
        "ix_artifact_kv_entries_user_id", table_name="artifact_kv_entries")
    op.drop_index(
        "ix_artifact_kv_entries_artifact_id", table_name="artifact_kv_entries")
    op.drop_table("artifact_kv_entries")
