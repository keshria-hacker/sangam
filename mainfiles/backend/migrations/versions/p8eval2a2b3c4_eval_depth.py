"""P8-EVAL-2: trained_models registry table.

Revision ID: p8eval2a2b3c4
Revises: p8conn1a2b3c4
Mirrors eval_depth.TrainedModel create_all.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "p8eval2a2b3c4"
down_revision: str | Sequence[str] | None = "p8conn1a2b3c4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "trained_models",
        sa.Column("id", sa.String(12), primary_key=True),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False, server_default="lora"),
        sa.Column("base_model", sa.String(200), nullable=False, server_default=""),
        sa.Column("artifact_ref", sa.String(500), nullable=False, server_default=""),
        sa.Column("version", sa.String(40), nullable=False, server_default="1"),
        sa.Column("status", sa.String(16), nullable=False,
                  server_default="registered"),
        sa.Column("serving_model_id", sa.String(200), nullable=False,
                  server_default=""),
        sa.Column("benchmark_suite_id", sa.String(12), nullable=False,
                  server_default=""),
        sa.Column("notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_trained_models_user_id", "trained_models", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_trained_models_user_id", table_name="trained_models")
    op.drop_table("trained_models")
