"""P8-LIFE-1: life_entries, workflow_versions, published_pages.description.
Revision ID: p8life1a2b3c
Revises: p8agent1a2b3
Mirrors Base.metadata.create_all for life_data.py/workflows.py/distribution.py.
"""
from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op
revision: str = "p8life1a2b3c"
down_revision: str | Sequence[str] | None = "p8agent1a2b3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

def upgrade() -> None:
    op.create_table("life_entries",
        sa.Column("id", sa.String(12), nullable=False),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("category", sa.String(60), nullable=False),
        sa.Column("amount", sa.Float(), nullable=True),
        sa.Column("currency", sa.String(8), nullable=False),
        sa.Column("due_at", sa.DateTime(), nullable=True),
        sa.Column("done", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"))
    op.create_index("ix_life_entries_user_id", "life_entries", ["user_id"])
    op.create_index("ix_life_entries_user_kind", "life_entries", ["user_id", "kind"])
    op.create_index("ix_life_entries_user_due", "life_entries", ["user_id", "due_at"])
    op.create_table("workflow_versions",
        sa.Column("id", sa.String(12), nullable=False),
        sa.Column("workflow_id", sa.String(32), nullable=False),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("definition_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"))
    op.create_index("ix_workflow_versions_workflow_id", "workflow_versions", ["workflow_id"])
    op.create_index("ix_workflow_versions_user_id", "workflow_versions", ["user_id"])
    op.add_column("published_pages",
        sa.Column("description", sa.String(300), nullable=False, server_default=""))

def downgrade() -> None:
    op.drop_column("published_pages", "description")
    op.drop_table("workflow_versions")
    op.drop_table("life_entries")
