"""Phase 3 batch P3-61 PBL-sessions table.

Revision ID: 556d81008694
Revises: def0ef6cba38
Create Date: 2026-12-10

New table (mirror ``Base.metadata.create_all`` exactly — see
``tests/test_alembic_chain.py``). Added by the Phase 3 coordinator:
the P3-61 worker created this table via ``create_all`` only, which
is enough for the live startup path but leaves the Alembic mirror
behind, so ``test_upgrade_head_matches_create_all`` failed on the
merged tree. The model lives in ``backend/learn/pbl.py``
(``PBLSession``):

- ``pbl_sessions`` — one project-based learning session per row
  (topic, goal, deliverables + milestones as JSON), owner-scoped.
  No foreign key to users (the durable_tasks precedent).
  Nullability mirrors the model: every column is NOT NULL —
  SQLAlchemy 2.0 infers NOT NULL from the non-Optional ``Mapped``
  annotations (the P3-59 lesson: a first draft with nullable=True
  fails ``test_upgrade_head_matches_create_all``). The model sets
  Python-side ``default=`` values, not server defaults.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '556d81008694'
down_revision: str | Sequence[str] | None = 'def0ef6cba38'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'pbl_sessions',
        sa.Column('id', sa.Text(), nullable=False),
        sa.Column('user_id', sa.Text(), nullable=False),
        sa.Column('topic', sa.Text(), nullable=False),
        sa.Column('goal', sa.Text(), nullable=False),
        sa.Column('deliverables_json', sa.Text(), nullable=False),
        sa.Column('milestones_json', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        'ix_pbl_sessions_user_id', 'pbl_sessions',
        ['user_id'])


def downgrade() -> None:
    op.drop_index(
        'ix_pbl_sessions_user_id',
        table_name='pbl_sessions')
    op.drop_table('pbl_sessions')
