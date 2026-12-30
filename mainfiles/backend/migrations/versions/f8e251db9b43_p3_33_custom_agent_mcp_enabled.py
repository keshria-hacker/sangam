"""Phase 3 batch P3-33 agent MCP toggle column.

Revision ID: f8e251db9b43
Revises: 3f72993c8d16
Create Date: 2026-12-10

Column add (mirror ``Base.metadata.create_all`` exactly — see
``tests/test_alembic_chain.py``). Added by the Phase 3 coordinator:
the P3-33 worker added ``CustomAgent.mcp_enabled`` to the model
only, which is enough for the live startup path (``create_all`` +
idempotent ALTERs) but leaves the Alembic mirror behind, so
``test_upgrade_head_matches_create_all`` failed on the merged tree
(``custom_agents``: only in create_all: ``mcp_enabled``). The model
lives in ``backend/models.py`` (``CustomAgent``):

- ``custom_agents.mcp_enabled`` — per-agent MCP-server toggle
  (default off); the ``POST /mcp/agents/{agent_id}`` endpoint
  refuses disabled agents. ``server_default`` '0' backfills
  existing rows (SQLite cannot add a NOT NULL column without one);
  it matches the model's Python-side ``default=False``.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'f8e251db9b43'
down_revision: str | Sequence[str] | None = '3f72993c8d16'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        'custom_agents',
        sa.Column('mcp_enabled', sa.Boolean(),
                  server_default=sa.text('0'), nullable=False),
    )


def downgrade() -> None:
    op.drop_column('custom_agents', 'mcp_enabled')
