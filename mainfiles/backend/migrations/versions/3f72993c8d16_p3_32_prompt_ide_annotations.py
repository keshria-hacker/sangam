"""Phase 3 batch P3-32 prompt IDE / annotation tables.

Revision ID: 3f72993c8d16
Revises: 23dbe707698b
Create Date: 2026-12-10

New tables (mirror ``Base.metadata.create_all`` exactly — see
``tests/test_alembic_chain.py``). Added by the Phase 3 coordinator:
the P3-32 worker created these tables via ``create_all`` only, which
is enough for the live startup path but leaves the Alembic mirror
behind, so ``test_upgrade_head_matches_create_all`` failed on the
merged tree. The models live in ``backend/models.py``
(``PromptVersion``, ``WorkbenchRun``, ``RunAnnotation``):

- ``prompt_versions`` — one immutable snapshot of a saved prompt
  (unique per (prompt, version); deleting the prompt cascades).
- ``workbench_runs`` — one saved prompt-workbench comparison run;
  ``results_json`` holds the per-model legs (token counts are
  estimates, never provider-reported).
- ``run_annotations`` — one per-account thumbs-up/down + note on a
  run output (unique per (user, target, model); re-rating upserts).
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '3f72993c8d16'
down_revision: str | Sequence[str] | None = '23dbe707698b'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'prompt_versions',
        sa.Column('id', sa.String(length=12), nullable=False),
        sa.Column('prompt_id', sa.String(length=12),
                  sa.ForeignKey('saved_prompts.id', ondelete='CASCADE'),
                  nullable=False),
        sa.Column('user_id', sa.String(length=12),
                  sa.ForeignKey('users.id', ondelete='CASCADE'),
                  nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('title', sa.String(length=200), nullable=False),
        sa.Column('body', sa.Text(), nullable=False),
        sa.Column('category', sa.String(length=64), nullable=False),
        sa.Column('tags', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        'ix_prompt_versions_prompt_id', 'prompt_versions', ['prompt_id'])
    op.create_index(
        'ix_prompt_versions_user_id', 'prompt_versions', ['user_id'])
    op.create_index(
        'ix_prompt_version_unique', 'prompt_versions',
        ['prompt_id', 'version'], unique=True)
    op.create_table(
        'workbench_runs',
        sa.Column('id', sa.String(length=12), nullable=False),
        sa.Column('user_id', sa.String(length=12),
                  sa.ForeignKey('users.id', ondelete='CASCADE'),
                  nullable=False),
        sa.Column('prompt_id', sa.String(length=12),
                  sa.ForeignKey('saved_prompts.id', ondelete='SET NULL'),
                  nullable=True),
        sa.Column('prompt_text', sa.Text(), nullable=False),
        sa.Column('models_json', sa.Text(), nullable=False),
        sa.Column('results_json', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        'ix_workbench_runs_user_id', 'workbench_runs', ['user_id'])
    op.create_index(
        'ix_workbench_runs_prompt_id', 'workbench_runs', ['prompt_id'])
    op.create_table(
        'run_annotations',
        sa.Column('id', sa.String(length=12), nullable=False),
        sa.Column('user_id', sa.String(length=12),
                  sa.ForeignKey('users.id', ondelete='CASCADE'),
                  nullable=False),
        sa.Column('target_type', sa.String(length=32), nullable=False),
        sa.Column('target_id', sa.String(length=64), nullable=False),
        sa.Column('model', sa.String(length=200), nullable=False),
        sa.Column('rating', sa.Integer(), nullable=False),
        sa.Column('note', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        'ix_run_annotations_user_id', 'run_annotations', ['user_id'])
    op.create_index(
        'ix_run_annotations_target_type', 'run_annotations',
        ['target_type'])
    op.create_index(
        'ix_run_annotations_target_id', 'run_annotations', ['target_id'])
    op.create_index(
        'ix_annotation_unique', 'run_annotations',
        ['user_id', 'target_type', 'target_id', 'model'], unique=True)


def downgrade() -> None:
    op.drop_index('ix_annotation_unique', table_name='run_annotations')
    op.drop_index(
        'ix_run_annotations_target_id', table_name='run_annotations')
    op.drop_index(
        'ix_run_annotations_target_type', table_name='run_annotations')
    op.drop_index(
        'ix_run_annotations_user_id', table_name='run_annotations')
    op.drop_table('run_annotations')
    op.drop_index(
        'ix_workbench_runs_prompt_id', table_name='workbench_runs')
    op.drop_index(
        'ix_workbench_runs_user_id', table_name='workbench_runs')
    op.drop_table('workbench_runs')
    op.drop_index(
        'ix_prompt_version_unique', table_name='prompt_versions')
    op.drop_index(
        'ix_prompt_versions_user_id', table_name='prompt_versions')
    op.drop_index(
        'ix_prompt_versions_prompt_id', table_name='prompt_versions')
    op.drop_table('prompt_versions')
