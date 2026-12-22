"""Phase 3 batch P3-3 run-guardrail tables.

Revision ID: d62db729d582
Revises: b7c8d9e0f1a2
Create Date: 2026-12-09

New tables (mirror ``Base.metadata.create_all`` exactly — see
``tests/test_alembic_chain.py``). The models live in
``backend/run_guardrails.py`` (not ``models.py`` — the
``hooks.AgentApproval`` precedent for parallel-batch disjointness):

- ``run_budgets`` — per-agent / per-project / global token + spend
  caps with a spend ledger (accumulated at run close).
- ``run_triggers`` — scheduled routines: cron / webhook / API
  triggers with concurrency + catch-up policies. Created disabled;
  the scheduler is env-gated off by default.
- ``tool_call_journal`` — exactly-once tool-call journal: one row
  per (run, tool-call) idempotency key with started/completed/failed
  status and a result preview.
- ``run_resume_links`` — resume edges: a new run started as the
  resume of an interrupted run (the old run is never mutated back
  to live).
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'd62db729d582'
down_revision: str | Sequence[str] | None = 'b7c8d9e0f1a2'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'run_budgets',
        sa.Column('id', sa.Text(), nullable=False),
        sa.Column('user_id', sa.Text(), nullable=False),
        sa.Column('scope', sa.Text(), nullable=False),
        sa.Column('scope_id', sa.Text(), nullable=False),
        sa.Column('token_cap', sa.Integer(), nullable=False),
        sa.Column('cost_cap_usd', sa.Float(), nullable=False),
        sa.Column('warn_fraction', sa.Float(), nullable=False),
        sa.Column('hard_stop', sa.Boolean(), nullable=False),
        sa.Column('spent_tokens', sa.Integer(), nullable=False),
        sa.Column('spent_cost_usd', sa.Float(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_run_budgets_user_id', 'run_budgets', ['user_id'])
    op.create_table(
        'run_triggers',
        sa.Column('id', sa.Text(), nullable=False),
        sa.Column('user_id', sa.Text(), nullable=False),
        sa.Column('name', sa.Text(), nullable=False),
        sa.Column('kind', sa.Text(), nullable=False),
        sa.Column('target_kind', sa.Text(), nullable=False),
        sa.Column('target_id', sa.Text(), nullable=True),
        sa.Column('config_json', sa.Text(), nullable=False),
        sa.Column('cron_expr', sa.Text(), nullable=True),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('concurrency_policy', sa.Text(), nullable=False),
        sa.Column('catchup_policy', sa.Text(), nullable=False),
        sa.Column('webhook_token_hash', sa.Text(), nullable=True),
        sa.Column('last_fired_at', sa.DateTime(), nullable=True),
        sa.Column('next_fire_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_run_triggers_user_id', 'run_triggers', ['user_id'])
    op.create_table(
        'tool_call_journal',
        sa.Column('key', sa.Text(), nullable=False),
        sa.Column('run_id', sa.Text(), nullable=False),
        sa.Column('user_id', sa.Text(), nullable=False),
        sa.Column('tool', sa.Text(), nullable=False),
        sa.Column('args_hash', sa.Text(), nullable=False),
        sa.Column('status', sa.Text(), nullable=False),
        sa.Column('result_json', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('completed_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('key'),
    )
    op.create_index('ix_tool_call_journal_run_id', 'tool_call_journal', ['run_id'])
    op.create_index('ix_tool_call_journal_user_id', 'tool_call_journal', ['user_id'])
    op.create_table(
        'run_resume_links',
        sa.Column('new_run_id', sa.Text(), nullable=False),
        sa.Column('old_run_id', sa.Text(), nullable=False),
        sa.Column('user_id', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('new_run_id'),
    )
    op.create_index('ix_run_resume_links_old_run_id', 'run_resume_links', ['old_run_id'])
    op.create_index('ix_run_resume_links_user_id', 'run_resume_links', ['user_id'])


def downgrade() -> None:
    op.drop_index('ix_run_resume_links_user_id', table_name='run_resume_links')
    op.drop_index('ix_run_resume_links_old_run_id', table_name='run_resume_links')
    op.drop_table('run_resume_links')
    op.drop_index('ix_tool_call_journal_user_id', table_name='tool_call_journal')
    op.drop_index('ix_tool_call_journal_run_id', table_name='tool_call_journal')
    op.drop_table('tool_call_journal')
    op.drop_index('ix_run_triggers_user_id', table_name='run_triggers')
    op.drop_table('run_triggers')
    op.drop_index('ix_run_budgets_user_id', table_name='run_budgets')
    op.drop_table('run_budgets')
