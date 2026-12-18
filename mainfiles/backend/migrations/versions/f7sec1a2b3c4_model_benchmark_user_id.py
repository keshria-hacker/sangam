"""FIX7-SEC: scope model benchmarks per account.

Revision ID: f7sec1a2b3c4
Revises: f6rel1a2b3c4
Create Date: 2026-12-18

``model_benchmarks`` had no owner column, so the benchmark list
returned every account's runs — including the stored prompt,
which is the user's own words. Add nullable ``user_id`` (mirror
``Base.metadata.create_all`` exactly — see
``tests/test_alembic_chain.py``); new runs are stamped with their
owner and reads are owner-scoped. Legacy rows keep NULL and stay
hidden (a benchmark is re-runnable; unlike the diagram-brand
precedent these rows carry prompt text, so legacy-readable would
keep the leak).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f7sec1a2b3c4"
down_revision: str | Sequence[str] | None = "f6rel1a2b3c4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "model_benchmarks",
        sa.Column("user_id", sa.String(64), nullable=True),
    )
    op.create_index(
        "ix_model_benchmarks_user_id", "model_benchmarks", ["user_id"])


def downgrade() -> None:
    op.drop_index(
        "ix_model_benchmarks_user_id", table_name="model_benchmarks")
    op.drop_column("model_benchmarks", "user_id")
