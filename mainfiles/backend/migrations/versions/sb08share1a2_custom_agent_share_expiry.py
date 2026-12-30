"""SAFE-0: share expiry/trust/snapshot + workflow effect-ack columns.

Revision ID: sb08share1a2
Revises: f17spd1a2b3c4
Create Date: 2026-12-24

The model columns and the startup ``_add_missing_columns``
ALTERs landed with SAFE-0 (SB-08 share expiry, SB-06
project-instruction trust), but no Alembic revision did, so
``alembic upgrade head`` no longer matched ``create_all``
(tests/test_alembic_chain.py). Mirror the model exactly:
nullable DATETIME, no index (the share token carries the
unique index; expiry is checked on the looked-up row).
NULL means a pre-SB-08 link, which is dead, not eternal.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "sb08share1a2"
down_revision: str | Sequence[str] | None = "f17spd1a2b3c4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "custom_agents",
        sa.Column("share_expires_at", sa.DateTime(), nullable=True),
    )
    op.add_column(
        "quick_notes",
        sa.Column("share_snapshot_title", sa.String(200),
                  nullable=True),
    )
    op.add_column(
        "quick_notes",
        sa.Column("share_snapshot_body", sa.Text(), nullable=True),
    )
    op.add_column(
        "workflows",
        sa.Column("effect_ack_hash", sa.String(64), nullable=True),
    )
    op.add_column(
        "projects",
        sa.Column("instructions_trusted", sa.Boolean(),
                  nullable=False, server_default="1"),
    )


def downgrade() -> None:
    op.drop_column("projects", "instructions_trusted")
    op.drop_column("workflows", "effect_ack_hash")
    op.drop_column("quick_notes", "share_snapshot_body")
    op.drop_column("quick_notes", "share_snapshot_title")
    op.drop_column("custom_agents", "share_expires_at")
