"""p3-65/66: team pipeline + gotify tables

Revision ID: b7c2e4f9a1d3
Revises: a84862adbab8
Create Date: 2026-12-10

Phase 3 P3-65/66 merge (2026-12-10): creates the 7 tables the two
batches added to ``create_all`` — P3-65 team pipeline
(``team_verdicts``, ``team_goal_artifacts``, ``team_lookout_scans``,
``team_skill_proposals``, ``team_pipeline_runs``) and P3-66 gotify
(``gotify_channels``, ``gotify_delivery_attempts``).

NULL flags match ``create_all`` exactly (P3-59/60/61/63 lesson):
SQLAlchemy 2.0 infers NOT NULL from a non-Optional ``Mapped[...]``
annotation, so every non-Optional column is ``nullable=False`` here
and only the explicitly ``nullable=True`` columns
(``team_goal_artifacts.run_ref``, ``team_skill_proposals.skill_draft``,
``gotify_delivery_attempts.http_status`` /
``error_summary``) are nullable.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'b7c2e4f9a1d3'
down_revision: str | Sequence[str] | None = 'a84862adbab8'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'team_verdicts',
        sa.Column('id', sa.String(16), primary_key=True),
        sa.Column('user_id', sa.String(), sa.ForeignKey('users.id', ondelete='CASCADE'), index=True, nullable=False),
        sa.Column('run_ref', sa.String(32), index=True, nullable=False),
        sa.Column('stage', sa.String(32), nullable=False),
        sa.Column('reviewer_role', sa.String(64), nullable=False),
        sa.Column('verdict', sa.String(16), nullable=False),
        sa.Column('findings_json', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_table(
        'team_goal_artifacts',
        sa.Column('id', sa.String(16), primary_key=True),
        sa.Column('user_id', sa.String(), sa.ForeignKey('users.id', ondelete='CASCADE'), index=True, nullable=False),
        sa.Column('run_ref', sa.String(32), index=True, nullable=True),
        sa.Column('goal', sa.Text(), nullable=False),
        sa.Column('checkpoints_json', sa.Text(), nullable=False),
        sa.Column('evidence_json', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
    )
    op.create_table(
        'team_lookout_scans',
        sa.Column('id', sa.String(16), primary_key=True),
        sa.Column('user_id', sa.String(), sa.ForeignKey('users.id', ondelete='CASCADE'), index=True, nullable=False),
        sa.Column('briefing_ref', sa.String(64), nullable=False),
        sa.Column('outcome', sa.String(16), nullable=False),
        sa.Column('signals_json', sa.Text(), nullable=False),
        sa.Column('confirmed', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_table(
        'team_skill_proposals',
        sa.Column('id', sa.String(16), primary_key=True),
        sa.Column('user_id', sa.String(), sa.ForeignKey('users.id', ondelete='CASCADE'), index=True, nullable=False),
        sa.Column('run_ref', sa.String(32), index=True, nullable=False),
        sa.Column('name', sa.String(64), nullable=False),
        sa.Column('scope', sa.Text(), nullable=False),
        sa.Column('trigger', sa.Text(), nullable=False),
        sa.Column('pattern', sa.Text(), nullable=False),
        sa.Column('status', sa.String(16), nullable=False),
        sa.Column('skill_draft', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_table(
        'team_pipeline_runs',
        sa.Column('id', sa.String(32), primary_key=True),
        sa.Column('user_id', sa.String(), sa.ForeignKey('users.id', ondelete='CASCADE'), index=True, nullable=False),
        sa.Column('kind', sa.String(32), nullable=False),
        sa.Column('status', sa.String(16), nullable=False),
        sa.Column('fix_iterations', sa.Integer(), nullable=False),
        sa.Column('fix_bound', sa.Integer(), nullable=False),
        sa.Column('unmet_goals_json', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_table(
        'gotify_channels',
        sa.Column('user_id', sa.Text(), primary_key=True),
        sa.Column('server_url', sa.Text(), nullable=False),
        sa.Column('token_encrypted', sa.LargeBinary(), nullable=False),
        sa.Column('notify_run_finished', sa.Boolean(), nullable=False),
        sa.Column('notify_run_failed', sa.Boolean(), nullable=False),
        sa.Column('notify_agent_needs_input', sa.Boolean(), nullable=False),
        sa.Column('notify_scheduled_task_done', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
    )
    op.create_table(
        'gotify_delivery_attempts',
        sa.Column('id', sa.Text(), primary_key=True),
        sa.Column('user_id', sa.Text(), index=True, nullable=False),
        sa.Column('event_type', sa.Text(), nullable=False),
        sa.Column('title', sa.Text(), nullable=False),
        sa.Column('priority', sa.Integer(), nullable=False),
        sa.Column('status', sa.Text(), nullable=False),
        sa.Column('http_status', sa.Integer(), nullable=True),
        sa.Column('error_summary', sa.Text(), nullable=True),
        sa.Column('attempted_at', sa.DateTime(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table('gotify_delivery_attempts')
    op.drop_table('gotify_channels')
    op.drop_table('team_pipeline_runs')
    op.drop_table('team_skill_proposals')
    op.drop_table('team_lookout_scans')
    op.drop_table('team_goal_artifacts')
    op.drop_table('team_verdicts')
