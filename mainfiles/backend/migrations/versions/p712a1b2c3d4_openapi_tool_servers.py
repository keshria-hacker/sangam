"""p7-12: OpenAPI tool servers table

Revision ID: p712a1b2c3d4
Revises: p711a1b2c3d4
Create Date: 2026-12-12

Phase 7 P7-12: ``openapi_tool_servers`` — owner-scoped imported
OpenAPI tool servers (parsed operations JSON, Fernet-encrypted auth
secret, explicit allow-private-host opt-in, enable/disable).
Mirrors ``Base.metadata.create_all`` for the model in models.py.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "p712a1b2c3d4"
down_revision: str | Sequence[str] | None = "p711a1b2c3d4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "openapi_tool_servers",
        sa.Column("id", sa.String(12), nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("spec_url", sa.Text(), nullable=False),
        sa.Column("base_url", sa.Text(), nullable=False),
        sa.Column("auth_type", sa.String(24), nullable=False),
        sa.Column("auth_name", sa.String(100), nullable=False),
        sa.Column("auth_encrypted", sa.LargeBinary(), nullable=True),
        sa.Column("allow_private_host", sa.Boolean(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("operations_json", sa.Text(), nullable=False),
        sa.Column("last_test_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_openapi_tool_servers_user_id", "openapi_tool_servers",
        ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_openapi_tool_servers_user_id",
                  table_name="openapi_tool_servers")
    op.drop_table("openapi_tool_servers")
