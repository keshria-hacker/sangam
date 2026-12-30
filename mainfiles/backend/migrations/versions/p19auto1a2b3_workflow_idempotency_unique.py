"""p19-auto-agent: workflow idempotency partial unique indexes

Revision ID: p19auto1a2b3
Revises: p17cap1a2b3c
Create Date: 2026-12-14

Mirrors ``models.WorkflowRun.__table_args__`` (create_all registers
them at startup; ``database.ensure_perf_indexes`` adds them to
existing databases; this revision keeps an Alembic-built database
equal). The idempotency index covers exactly the dedupe-eligible
rows — resume-scope keys are deliberately reused by every resume of
one logical run, and cancelled/interrupted rows free their key for a
genuine retry — and the live-resume index allows one live resume per
parent run.
"""
from collections.abc import Sequence

from alembic import op

revision: str = "p19auto1a2b3"
down_revision: str | Sequence[str] | None = "p17cap1a2b3c"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "CREATE UNIQUE INDEX ix_workflow_runs_idempotency_unique "
        "ON workflow_runs (workflow_id, idempotency_key) "
        "WHERE idempotency_key IS NOT NULL "
        "AND idempotency_key <> '' "
        "AND idempotency_key NOT LIKE 'sangam-resume-scope:%' "
        "AND status IN ('pending', 'running', 'paused', "
        "'awaiting_input', 'succeeded', 'succeeded_with_errors', "
        "'failed')")
    op.execute(
        "CREATE UNIQUE INDEX ix_workflow_runs_live_resume_unique "
        "ON workflow_runs (replay_of) "
        "WHERE replay_of IS NOT NULL "
        "AND idempotency_key LIKE 'sangam-resume-scope:%' "
        "AND status IN ('pending', 'running', 'paused', "
        "'awaiting_input')")


def downgrade() -> None:
    op.execute("DROP INDEX ix_workflow_runs_live_resume_unique")
    op.execute("DROP INDEX ix_workflow_runs_idempotency_unique")
