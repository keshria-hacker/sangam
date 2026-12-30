"""p8-eval-1: eval suite / run / gate / proposal tables

Revision ID: p8eval1a2b3c
Revises: p8big1a2b3c4
Create Date: 2026-12-12

Mirrors ``Base.metadata.create_all`` for ``eval_suites.py``.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "p8eval1a2b3c"
down_revision: str | Sequence[str] | None = "p8gap2a1b2c3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLES = {
    "eval_suites": [
        ("id", sa.String(12)), ("user_id", sa.String(64)),
        ("name", sa.String(120)), ("description", sa.Text()),
        ("persona", sa.String(80)), ("version", sa.Integer()),
        ("approved", sa.Boolean()), ("improvement_mode", sa.String(8)),
        ("baseline_run_id", sa.String(12)), ("created_at", sa.DateTime()),
        ("updated_at", sa.DateTime()),
    ],
    "eval_suite_cases": [
        ("id", sa.String(12)), ("suite_id", sa.String(12)),
        ("user_id", sa.String(64)), ("prompt", sa.Text()),
        ("system", sa.Text()), ("expected", sa.Text()),
        ("scorers_json", sa.Text()), ("tags_json", sa.Text()),
        ("source", sa.String(32)), ("pass_threshold", sa.Float()),
        ("created_at", sa.DateTime()),
    ],
    "eval_suite_runs": [
        ("id", sa.String(12)), ("suite_id", sa.String(12)),
        ("user_id", sa.String(64)), ("suite_version", sa.Integer()),
        ("cases_hash", sa.String(64)), ("variant_label", sa.String(80)),
        ("system_override", sa.Text()), ("models_json", sa.Text()),
        ("judge_model", sa.String(200)), ("kind", sa.String(16)),
        ("summary_json", sa.Text()), ("created_at", sa.DateTime()),
    ],
    "eval_suite_results": [
        ("id", sa.String(12)), ("run_id", sa.String(12)),
        ("suite_id", sa.String(12)), ("case_id", sa.String(12)),
        ("user_id", sa.String(64)), ("model", sa.String(200)),
        ("reply", sa.Text()), ("score", sa.Float()),
        ("passed", sa.Boolean()), ("checks_json", sa.Text()),
        ("tags_json", sa.Text()), ("latency_ms", sa.Integer()),
        ("error", sa.Text()), ("human_label", sa.String(8)),
        ("created_at", sa.DateTime()),
    ],
    "eval_suite_gates": [
        ("id", sa.String(12)), ("suite_id", sa.String(12)),
        ("user_id", sa.String(64)), ("baseline_run_id", sa.String(12)),
        ("candidate_run_id", sa.String(12)), ("verdict", sa.String(8)),
        ("detail_json", sa.Text()), ("created_at", sa.DateTime()),
    ],
    "eval_suite_proposals": [
        ("id", sa.String(12)), ("suite_id", sa.String(12)),
        ("user_id", sa.String(64)), ("prompt_id", sa.String(12)),
        ("title", sa.String(200)), ("rationale", sa.Text()),
        ("candidate_text", sa.Text()), ("prior_text", sa.Text()),
        ("source", sa.String(32)), ("status", sa.String(16)),
        ("baseline_run_id", sa.String(12)),
        ("candidate_run_id", sa.String(12)),
        ("gate_verdict", sa.String(8)), ("override_reason", sa.Text()),
        ("snapshot_version", sa.Integer()), ("created_at", sa.DateTime()),
        ("updated_at", sa.DateTime()),
    ],
}
_NULLABLE = {
    "eval_suites": {"baseline_run_id"},
    "eval_suite_results": {"human_label"},
    "eval_suite_proposals": {"baseline_run_id", "candidate_run_id"},
}
_INDEXES = {
    "eval_suites": ["user_id"],
    "eval_suite_cases": ["suite_id", "user_id"],
    "eval_suite_runs": ["suite_id", "user_id"],
    "eval_suite_results": ["run_id", "suite_id", "case_id", "user_id"],
    "eval_suite_gates": ["suite_id", "user_id"],
    "eval_suite_proposals": ["suite_id", "user_id", "prompt_id"],
}


def upgrade() -> None:
    for table, columns in _TABLES.items():
        op.create_table(
            table,
            *[sa.Column(name, type_, nullable=name in _NULLABLE.get(table, set()))
              for name, type_ in columns],
            sa.PrimaryKeyConstraint("id"),
        )
        for column in _INDEXES[table]:
            op.create_index(f"ix_{table}_{column}", table, [column])


def downgrade() -> None:
    for table in reversed(list(_TABLES)):
        for column in _INDEXES[table]:
            op.drop_index(f"ix_{table}_{column}", table_name=table)
        op.drop_table(table)
