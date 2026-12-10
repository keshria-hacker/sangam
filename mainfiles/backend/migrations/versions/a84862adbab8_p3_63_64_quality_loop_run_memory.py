"""p3-63/64: quality loop + run-memory tables

Revision ID: a84862adbab8
Revises: 556d81008694
Create Date: 2026-12-10

Phase 3 P3-63/64 merge (2026-12-10): creates the 7 tables the two
batches added to ``create_all`` — P3-63 quality loop
(``quality_criteria``, ``quality_datasets``,
``quality_measurements``) and P3-64 run-memory (``run_approaches``,
``run_summaries``, ``approach_reuses``, ``embedding_consistency``).

NULL flags match ``create_all`` exactly (P3-59/60/61 lesson):
SQLAlchemy 2.0 infers NOT NULL from a non-Optional ``Mapped[...]``
annotation, so every non-Optional column is ``nullable=False`` here
and only the explicitly ``nullable=True`` columns
(``run_approaches.project_id`` / ``memory_id`` /
``reflector_note``, ``run_summaries.llm_summary`` /
``reflector_note``, ``approach_reuses.outcome``,
``embedding_consistency.last_reembed_at``) are nullable. A first
draft with the wrong flags fails the alembic-chain equivalence test.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'a84862adbab8'
down_revision: str | Sequence[str] | None = '556d81008694'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'quality_criteria',
        sa.Column('id', sa.String(12), primary_key=True),
        sa.Column('user_id', sa.String(), sa.ForeignKey('users.id', ondelete='CASCADE'), index=True, nullable=False),
        sa.Column('capability', sa.String(64), index=True, nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('criteria_json', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_table(
        'quality_datasets',
        sa.Column('id', sa.String(12), primary_key=True),
        sa.Column('user_id', sa.String(), sa.ForeignKey('users.id', ondelete='CASCADE'), index=True, nullable=False),
        sa.Column('name', sa.String(120), index=True, nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('entries_json', sa.Text(), nullable=False),
        sa.Column('created_from', sa.String(200), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_table(
        'quality_measurements',
        sa.Column('id', sa.String(12), primary_key=True),
        sa.Column('user_id', sa.String(), sa.ForeignKey('users.id', ondelete='CASCADE'), index=True, nullable=False),
        sa.Column('dataset_name', sa.String(120), index=True, nullable=False),
        sa.Column('dataset_version', sa.Integer(), nullable=False),
        sa.Column('label', sa.String(200), nullable=False),
        sa.Column('before_json', sa.Text(), nullable=False),
        sa.Column('after_json', sa.Text(), nullable=False),
        sa.Column('delta', sa.Float(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_table(
        'run_approaches',
        sa.Column('id', sa.Text(), primary_key=True),
        sa.Column('user_id', sa.Text(), index=True, nullable=False),
        sa.Column('project_id', sa.Text(), index=True, nullable=True),
        sa.Column('goal', sa.Text(), nullable=False),
        sa.Column('plan_summary', sa.Text(), nullable=False),
        sa.Column('what_worked', sa.Text(), nullable=False),
        sa.Column('source_run_id', sa.Text(), nullable=False),
        sa.Column('memory_id', sa.Text(), nullable=True),
        sa.Column('reflector_note', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
    )
    op.create_table(
        'run_summaries',
        sa.Column('run_id', sa.Text(), primary_key=True),
        sa.Column('user_id', sa.Text(), index=True, nullable=False),
        sa.Column('goal', sa.Text(), nullable=False),
        sa.Column('outcome', sa.Text(), nullable=False),
        sa.Column('summary_text', sa.Text(), nullable=False),
        sa.Column('turn_summaries_json', sa.Text(), nullable=False),
        sa.Column('llm_summary', sa.Text(), nullable=True),
        sa.Column('summary_source', sa.Text(), nullable=False),
        sa.Column('reflector_note', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_table(
        'approach_reuses',
        sa.Column('id', sa.Text(), primary_key=True),
        sa.Column('approach_id', sa.Text(), index=True, nullable=False),
        sa.Column('run_id', sa.Text(), index=True, nullable=False),
        sa.Column('outcome', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_table(
        'embedding_consistency',
        sa.Column('id', sa.Text(), primary_key=True),
        sa.Column('embedding_model', sa.Text(), nullable=False),
        sa.Column('embedding_version', sa.Text(), nullable=False),
        sa.Column('last_reembed_at', sa.DateTime(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table('embedding_consistency')
    op.drop_table('approach_reuses')
    op.drop_table('run_summaries')
    op.drop_table('run_approaches')
    op.drop_table('quality_measurements')
    op.drop_table('quality_datasets')
    op.drop_table('quality_criteria')
