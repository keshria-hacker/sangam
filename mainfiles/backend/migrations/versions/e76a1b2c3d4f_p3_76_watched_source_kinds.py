"""Phase F P3-76 watched-source kinds, auto-poll, stale-marking.

Revision ID: e76a1b2c3d4f
Revises: d74a55c00174

Adds kind / poll_interval_minutes / stale_count / last_checked_at /
source_ref to watched_folders (mirror of create_all + the
_add_missing_columns rows in database.py).
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e76a1b2c3d4f"
down_revision: str | Sequence[str] | None = "d74a55c00174"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("watched_folders",
                  sa.Column("kind", sa.String(length=16), nullable=False,
                            server_default="folder"))
    op.add_column("watched_folders",
                  sa.Column("poll_interval_minutes", sa.Integer(),
                            nullable=False, server_default="0"))
    op.add_column("watched_folders",
                  sa.Column("stale_count", sa.Integer(), nullable=False,
                            server_default="0"))
    op.add_column("watched_folders",
                  sa.Column("last_checked_at", sa.DateTime(), nullable=True))
    op.add_column("watched_folders",
                  sa.Column("source_ref", sa.String(length=200),
                            nullable=False, server_default=""))


def downgrade() -> None:
    op.drop_column("watched_folders", "source_ref")
    op.drop_column("watched_folders", "last_checked_at")
    op.drop_column("watched_folders", "stale_count")
    op.drop_column("watched_folders", "poll_interval_minutes")
    op.drop_column("watched_folders", "kind")
