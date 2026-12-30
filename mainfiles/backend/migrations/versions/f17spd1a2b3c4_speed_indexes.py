"""FIX17-SPEED: composite indexes for scan/sort-bound list+poll queries.

Revision ID: f17spd1a2b3c4
Revises: f16spd1a2b3c4
Create Date: 2026-12-19

Mirror ``Base.metadata.create_all`` exactly (see
``tests/test_alembic_chain.py``). Seeded 20,000-row probes
(throttled VM, median of 30): project chat list ~90 -> ~0.19 ms,
chat owner count ~17 -> ~0.43 ms, notifications inbox
~8.3 -> ~0.09 ms, media-jobs list ~85 -> ~0.12 ms, project
members by user ~1.2 -> ~0.17 ms, engineering stages by
pipeline ~18 -> ~0.08 ms. The background-turn poll (3 s),
durable-task claim, agent/automation/workflow run lists and the
spec-chain pipeline reads had the same single-column-index +
temp-B-tree shape over text-carrying rows.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f17spd1a2b3c4"
down_revision: str | Sequence[str] | None = "f16spd1a2b3c4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_INDEXES = (
    ("ix_chats_project_updated", "chats",
     ["project_id", sa.text("updated_at DESC"), "id"]),
    ("ix_chats_owner_created", "chats",
     ["owner_id", "created_at", "id"]),
    ("ix_notifications_user_created", "notifications",
     ["user_id", sa.text("created_at DESC"), "id"]),
    ("ix_notifications_user_read_created", "notifications",
     ["user_id", "read", sa.text("created_at DESC"), "id"]),
    ("ix_background_turns_chat_user_created", "background_turns",
     ["chat_id", "user_id", sa.text("created_at DESC"),
      sa.text("id DESC")]),
    ("ix_background_turns_user_status", "background_turns",
     ["user_id", "status"]),
    ("ix_project_members_user_project", "project_members",
     ["user_id", "project_id"]),
    ("ix_media_jobs_user_created", "media_jobs",
     ["user_id", sa.text("created_at DESC"), "id"]),
    ("ix_agent_runs_user_created", "agent_runs",
     ["user_id", sa.text("created_at DESC"), "id"]),
    ("ix_automation_runs_automation_created", "automation_runs",
     ["automation_id", sa.text("created_at DESC"), "id"]),
    ("ix_workflow_runs_workflow_started", "workflow_runs",
     ["workflow_id", sa.text("started_at DESC"), "id"]),
    ("ix_workflow_runs_user_started", "workflow_runs",
     ["user_id", sa.text("started_at DESC"), sa.text("id DESC")]),
    ("ix_engineering_stages_pipeline_position", "engineering_stages",
     ["pipeline_id", "position"]),
    ("ix_spec_chain_artifacts_pipeline_stage_position",
     "spec_chain_artifacts", ["pipeline_id", "stage", "position"]),
    ("ix_pipeline_task_runs_pipeline_created", "pipeline_task_runs",
     ["pipeline_id", "created_at", "id"]),
    ("ix_pipeline_review_packages_pipeline_created",
     "pipeline_review_packages", ["pipeline_id", "created_at", "id"]),
    ("ix_pipeline_chain_reviews_pipeline_created",
     "pipeline_chain_reviews", ["pipeline_id", "created_at", "id"]),
    ("ix_durable_tasks_user_status_created", "durable_tasks",
     ["user_id", "status", "created_at", "id"]),
    ("ix_durable_tasks_user_created", "durable_tasks",
     ["user_id", "created_at", "id"]),
)


def upgrade() -> None:
    for name, table, columns in _INDEXES:
        op.create_index(name, table, columns)


def downgrade() -> None:
    for name, table, _columns in reversed(_INDEXES):
        op.drop_index(name, table_name=table)
