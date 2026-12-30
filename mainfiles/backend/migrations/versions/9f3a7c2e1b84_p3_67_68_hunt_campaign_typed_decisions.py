"""p3-67/68: hunt campaign + typed decisions tables

Revision ID: 9f3a7c2e1b84
Revises: b7c2e4f9a1d3
Create Date: 2026-12-10

Phase 3 P3-67/68 merge (2026-12-10): creates the 8 tables the two
batches added to ``create_all`` — P3-67 hunt campaigns
(``hunt_campaigns``, ``hunt_campaign_stages``,
``hunt_brain_endpoints``, ``hunt_campaign_findings``, ``hunt_chains``,
``hunt_learn_records``, ``hunt_dry_run_plans``) and P3-68 typed
decisions (``decision_records``).

NULL flags match ``create_all`` exactly (P3-59/60/61/63 lesson):
SQLAlchemy 2.0 infers NOT NULL from a non-Optional ``Mapped[...]``
annotation, so every non-Optional column is ``nullable=False`` here
and only the explicitly Optional columns are nullable
(``hunt_campaign_findings.cvss_score``,
``hunt_chains.confidence``,
``hunt_dry_run_plans.executed_at``,
``decision_records.run_id`` / ``score_value`` /
``score_range_json`` / ``user_verdict`` / ``decided_at``).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '9f3a7c2e1b84'
down_revision: str | Sequence[str] | None = 'b7c2e4f9a1d3'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'hunt_campaigns',
        sa.Column('id', sa.String(32), primary_key=True),
        sa.Column('user_id', sa.String(64), index=True, nullable=False),
        sa.Column('name', sa.String(256), nullable=False),
        sa.Column('scope_json', sa.Text(), nullable=False),
        sa.Column('status', sa.String(32), nullable=False),
        sa.Column('current_stage', sa.String(32), nullable=False),
        sa.Column('run_id', sa.String(32), nullable=False),
        sa.Column('report_json', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
    )
    op.create_table(
        'hunt_campaign_stages',
        sa.Column('id', sa.String(32), primary_key=True),
        sa.Column('campaign_id', sa.String(32), sa.ForeignKey('hunt_campaigns.id'), index=True, nullable=False),
        sa.Column('user_id', sa.String(64), index=True, nullable=False),
        sa.Column('stage', sa.String(32), nullable=False),
        sa.Column('status', sa.String(32), nullable=False),
        sa.Column('detail', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_table(
        'hunt_brain_endpoints',
        sa.Column('id', sa.String(32), primary_key=True),
        sa.Column('campaign_id', sa.String(32), sa.ForeignKey('hunt_campaigns.id'), index=True, nullable=False),
        sa.Column('user_id', sa.String(64), index=True, nullable=False),
        sa.Column('kind', sa.String(32), nullable=False),
        sa.Column('identifier', sa.String(512), nullable=False),
        sa.Column('detail', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_table(
        'hunt_campaign_findings',
        sa.Column('id', sa.String(32), primary_key=True),
        sa.Column('campaign_id', sa.String(32), sa.ForeignKey('hunt_campaigns.id'), index=True, nullable=False),
        sa.Column('user_id', sa.String(64), index=True, nullable=False),
        sa.Column('title', sa.String(512), nullable=False),
        sa.Column('rule', sa.String(128), nullable=False),
        sa.Column('file', sa.String(512), nullable=False),
        sa.Column('line', sa.Integer(), nullable=False),
        sa.Column('severity', sa.String(32), nullable=False),
        sa.Column('evidence', sa.Text(), nullable=False),
        sa.Column('recommendation', sa.Text(), nullable=False),
        sa.Column('validation_status', sa.String(32), nullable=False),
        sa.Column('gate_status', sa.String(32), nullable=False),
        sa.Column('gate_failed_json', sa.Text(), nullable=False),
        sa.Column('gate_evidence_json', sa.Text(), nullable=False),
        sa.Column('duplicate_of', sa.String(64), nullable=False),
        sa.Column('status', sa.String(32), nullable=False),
        sa.Column('cvss_score', sa.Float(), nullable=True),
        sa.Column('owasp_category', sa.String(128), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_table(
        'hunt_chains',
        sa.Column('id', sa.String(32), primary_key=True),
        sa.Column('campaign_id', sa.String(32), sa.ForeignKey('hunt_campaigns.id'), index=True, nullable=False),
        sa.Column('user_id', sa.String(64), index=True, nullable=False),
        sa.Column('link_ids_json', sa.Text(), nullable=False),
        sa.Column('severity', sa.String(32), nullable=False),
        sa.Column('confidence', sa.Float(), nullable=True),
        sa.Column('analytic_only', sa.Boolean(), nullable=False),
        sa.Column('summary', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_table(
        'hunt_learn_records',
        sa.Column('id', sa.String(32), primary_key=True),
        sa.Column('campaign_id', sa.String(32), sa.ForeignKey('hunt_campaigns.id'), index=True, nullable=False),
        sa.Column('user_id', sa.String(64), index=True, nullable=False),
        sa.Column('approach', sa.Text(), nullable=False),
        sa.Column('outcome', sa.String(32), nullable=False),
        sa.Column('run_memory_recorded', sa.Boolean(), nullable=False),
        sa.Column('detail', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_table(
        'hunt_dry_run_plans',
        sa.Column('id', sa.String(32), primary_key=True),
        sa.Column('campaign_id', sa.String(32), sa.ForeignKey('hunt_campaigns.id'), index=True, nullable=False),
        sa.Column('user_id', sa.String(64), index=True, nullable=False),
        sa.Column('operations_json', sa.Text(), nullable=False),
        sa.Column('status', sa.String(32), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('executed_at', sa.DateTime(), nullable=True),
    )
    op.create_table(
        'decision_records',
        sa.Column('id', sa.Text(), primary_key=True),
        sa.Column('user_id', sa.Text(), index=True, nullable=False),
        sa.Column('run_id', sa.Text(), index=True, nullable=True),
        sa.Column('question', sa.Text(), nullable=False),
        sa.Column('question_type', sa.Text(), nullable=False),
        sa.Column('allowed_answers_json', sa.Text(), nullable=False),
        sa.Column('probabilities_json', sa.Text(), nullable=False),
        sa.Column('unknown_probability', sa.Float(), nullable=False),
        sa.Column('abstained', sa.Boolean(), nullable=False),
        sa.Column('confidence', sa.Float(), nullable=False),
        sa.Column('threshold_applied', sa.Float(), nullable=False),
        sa.Column('engine', sa.Text(), nullable=False),
        sa.Column('outcome', sa.Text(), nullable=False),
        sa.Column('score_value', sa.Float(), nullable=True),
        sa.Column('score_range_json', sa.Text(), nullable=True),
        sa.Column('evidence_json', sa.Text(), nullable=False),
        sa.Column('user_verdict', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('decided_at', sa.DateTime(), nullable=True),
    )


def downgrade() -> None:
    op.drop_table('decision_records')
    op.drop_table('hunt_dry_run_plans')
    op.drop_table('hunt_learn_records')
    op.drop_table('hunt_chains')
    op.drop_table('hunt_campaign_findings')
    op.drop_table('hunt_brain_endpoints')
    op.drop_table('hunt_campaign_stages')
    op.drop_table('hunt_campaigns')
