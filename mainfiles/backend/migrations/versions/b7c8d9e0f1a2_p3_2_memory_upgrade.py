"""Phase 3 batch P3-2 memory upgrade tables + graph provenance tag.

Revision ID: b7c8d9e0f1a2
Revises: 668a2ccbe121
Create Date: 2026-12-09

New tables (mirror ``Base.metadata.create_all`` exactly — see
``tests/test_alembic_chain.py``):

- ``memory_log`` — the ADD-only memory write log (mem0-style):
  one row per ADD / CORRECT / SUPERSEDE / RETRACT event.
- ``memory_entity_links`` — (memory_id, entity_id) links from
  deterministic entity extraction at append time.
- ``standing_answers`` — Hindsight-style standing answers
  (mental models): a fixed question with a maintained answer,
  readable as a plain DB read at boot.

New column on an existing table:

- ``memory_relations.provenance`` — Graphify-style edge tag,
  ``extracted`` (explicit in the source) vs ``inferred``
  (resolved/derived by Sangam). Existing rows predate the tag and
  were read from source text, so the backfill default is
  ``extracted`` (the same default ``database._add_missing_columns``
  applies to existing local databases).
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'b7c8d9e0f1a2'
down_revision: str | Sequence[str] | None = '668a2ccbe121'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'memory_log',
        sa.Column('id', sa.String(length=32), nullable=False),
        sa.Column('user_id', sa.String(length=64), nullable=False),
        sa.Column('memory_id', sa.String(length=32), nullable=False),
        sa.Column('event', sa.String(length=16), nullable=False),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('kind', sa.String(length=16), nullable=False),
        sa.Column('chat_id', sa.String(length=64), nullable=False),
        sa.Column('supersedes_id', sa.String(length=32), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_memory_log_user_id', 'memory_log', ['user_id'])
    op.create_index('ix_memory_log_memory_id', 'memory_log', ['memory_id'])
    op.create_table(
        'memory_entity_links',
        sa.Column('id', sa.String(length=32), nullable=False),
        sa.Column('user_id', sa.String(length=64), nullable=False),
        sa.Column('memory_id', sa.String(length=32), nullable=False),
        sa.Column('entity_id', sa.String(length=32), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_memory_entity_links_user_id', 'memory_entity_links', ['user_id'])
    op.create_index('ix_memory_entity_links_memory_id', 'memory_entity_links', ['memory_id'])
    op.create_index('ix_memory_entity_links_entity_id', 'memory_entity_links', ['entity_id'])
    op.create_table(
        'standing_answers',
        sa.Column('id', sa.String(length=32), nullable=False),
        sa.Column('user_id', sa.String(length=64), nullable=False),
        sa.Column('question', sa.Text(), nullable=False),
        sa.Column('question_norm', sa.Text(), nullable=False),
        sa.Column('answer', sa.Text(), nullable=False),
        sa.Column('source_ids_json', sa.Text(), nullable=False),
        sa.Column('revision', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_standing_answers_user_id', 'standing_answers', ['user_id'])
    op.create_index('ix_standing_answers_question_norm', 'standing_answers', ['question_norm'])
    op.add_column('memory_relations',
                  sa.Column('provenance', sa.String(length=16), nullable=False))


def downgrade() -> None:
    op.drop_column('memory_relations', 'provenance')
    op.drop_index('ix_standing_answers_question_norm', table_name='standing_answers')
    op.drop_index('ix_standing_answers_user_id', table_name='standing_answers')
    op.drop_table('standing_answers')
    op.drop_index('ix_memory_entity_links_entity_id', table_name='memory_entity_links')
    op.drop_index('ix_memory_entity_links_memory_id', table_name='memory_entity_links')
    op.drop_index('ix_memory_entity_links_user_id', table_name='memory_entity_links')
    op.drop_table('memory_entity_links')
    op.drop_index('ix_memory_log_memory_id', table_name='memory_log')
    op.drop_index('ix_memory_log_user_id', table_name='memory_log')
    op.drop_table('memory_log')
