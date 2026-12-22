"""p4-e1: run file snapshots table

Revision ID: c41e9f2a7b08
Revises: eb984e7e7884
Create Date: 2026-12-11

Phase 4 P4-E1 (G-04): creates ``run_file_snapshots`` — one row per
(run_id, path) holding a file's pre-run bytes + content hash, so a
code-agent run's edits can be rewound.

NULL flags match ``create_all`` exactly (P3-59/60/61/63 lesson):
SQLAlchemy 2.0 infers NOT NULL from a non-Optional ``Mapped[...]``
annotation, so every non-Optional column is ``nullable=False`` here
and only the explicitly ``nullable=True`` columns (``sha256`` — the
file did not exist before the run; ``content`` — absent / over cap;
``git_head`` — not a git workspace) are nullable.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c41e9f2a7b08"
down_revision: str | Sequence[str] | None = "eb984e7e7884"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "run_file_snapshots",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("run_id", sa.Text(), index=True, nullable=False),
        sa.Column("user_id", sa.Text(), index=True, nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=True),
        sa.Column("existed", sa.Boolean(), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=True),
        sa.Column("too_large", sa.Boolean(), nullable=False),
        sa.Column("git_head", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("run_id", "path", name="uq_run_file_snapshot"),
    )


def downgrade() -> None:
    op.drop_table("run_file_snapshots")
