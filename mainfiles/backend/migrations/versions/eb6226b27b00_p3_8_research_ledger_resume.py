"""Phase 3 batch P3-8 research-ledger + crawl-resume tables.

Revision ID: eb6226b27b00
Revises: d62db729d582
Create Date: 2026-12-10

New tables (mirror ``Base.metadata.create_all`` exactly — see
``tests/test_alembic_chain.py``). Added by the Phase 3 coordinator:
the P3-8 worker created these tables via ``create_all`` only, which
is enough for the live startup path but leaves the Alembic mirror
behind, so ``test_upgrade_head_matches_create_all`` failed on the
merged tree. The models live in ``backend/research/deep_research.py``
(``ResearchRunLedger``) and ``backend/crawl_job.py``
(``CrawlResumeState``):

- ``research_run_ledger`` — one row per research job holding the
  pipeline-upgrade metadata (planner, sub-questions, sections,
  cost, filter, claims, deep tree, resume state as JSON blobs).
- ``crawl_resume_states`` — persisted crawl frontier for one crawl
  job, so a cancelled or budget-exhausted crawl resumes from the
  saved frontier instead of restarting.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'eb6226b27b00'
down_revision: str | Sequence[str] | None = 'd62db729d582'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'research_run_ledger',
        sa.Column('job_id', sa.String(32), nullable=False),
        sa.Column('user_id', sa.String(64), nullable=False),
        sa.Column('mode', sa.String(16), nullable=False),
        sa.Column('planner', sa.String(16), nullable=False),
        sa.Column('sub_questions_json', sa.Text(), nullable=False),
        sa.Column('sections_json', sa.Text(), nullable=False),
        sa.Column('cost_json', sa.Text(), nullable=False),
        sa.Column('filter_json', sa.Text(), nullable=False),
        sa.Column('claims_json', sa.Text(), nullable=False),
        sa.Column('deep_tree_json', sa.Text(), nullable=False),
        sa.Column('resume_json', sa.Text(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('job_id'),
    )
    op.create_index('ix_research_run_ledger_user_id', 'research_run_ledger', ['user_id'])
    op.create_table(
        'crawl_resume_states',
        sa.Column('job_id', sa.String(32), nullable=False),
        sa.Column('user_id', sa.String(64), nullable=False),
        sa.Column('frontier_json', sa.Text(), nullable=False),
        sa.Column('visited_json', sa.Text(), nullable=False),
        sa.Column('pages_json', sa.Text(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('job_id'),
    )
    op.create_index('ix_crawl_resume_states_user_id', 'crawl_resume_states', ['user_id'])


def downgrade() -> None:
    op.drop_index('ix_crawl_resume_states_user_id', table_name='crawl_resume_states')
    op.drop_table('crawl_resume_states')
    op.drop_index('ix_research_run_ledger_user_id', table_name='research_run_ledger')
    op.drop_table('research_run_ledger')
