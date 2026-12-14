"""p22-auto-agent: automation durable run lease columns

Revision ID: p22auto1a2b3
Revises: p19auto1a2b3
Create Date: 2026-12-14

Mirrors ``models.Automation.running_token`` / ``running_since``
(create_all registers them at startup; ``database._add_missing_columns``
adds them to existing databases; this revision keeps an Alembic-built
database equal). The lease claim is one conditional UPDATE on these
columns, so two Sangam processes sharing one database cannot execute
the same automation at once; a heartbeat older than the TTL marks a
crashed holder whose lease may be taken over.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "p22auto1a2b3"
down_revision: str | Sequence[str] | None = "p19auto1a2b3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("automations",
                  sa.Column("running_token", sa.String(64), nullable=True))
    op.add_column("automations",
                  sa.Column("running_since", sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column("automations", "running_since")
    op.drop_column("automations", "running_token")
