"""p7-14: personal distribution — published pages, embed widgets,
annotation eval datasets

Revision ID: p714a1b2c3d4
Revises: p713a1b2c3d4
Create Date: 2026-12-12

Phase 7 P7-14: ``published_pages`` (revocable public snapshots of
artifacts/notes, token hashed, optional expiry), ``embed_widgets`` +
``embed_usage`` (own-site chat widget bound to a scoped PAT, origin
allowlist, daily message/USD caps), and the annotation→eval loop
tables (``annotation_eval_datasets`` / ``_cases`` / ``_results``).
Mirrors ``Base.metadata.create_all`` for backend/distribution.py.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "p714a1b2c3d4"
down_revision: str | Sequence[str] | None = "p713a1b2c3d4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "published_pages",
        sa.Column("id", sa.String(12), nullable=False),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("source_id", sa.String(64), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("content_type", sa.String(32), nullable=False),
        sa.Column("language", sa.String(32), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
        sa.Column("view_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_published_pages_user_id", "published_pages", ["user_id"])
    op.create_index("ix_published_pages_token_hash", "published_pages",
                    ["token_hash"], unique=True)
    op.create_table(
        "embed_widgets",
        sa.Column("id", sa.String(12), nullable=False),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("agent_id", sa.String(12), nullable=True),
        sa.Column("model_id", sa.String(200), nullable=True),
        sa.Column("pat_id", sa.String(64), nullable=False),
        sa.Column("key_hash", sa.String(64), nullable=False),
        sa.Column("origins_json", sa.Text(), nullable=False),
        sa.Column("daily_message_limit", sa.Integer(), nullable=False),
        sa.Column("daily_usd_cap", sa.Float(), nullable=False),
        sa.Column("max_tokens", sa.Integer(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_embed_widgets_user_id", "embed_widgets", ["user_id"])
    op.create_index("ix_embed_widgets_key_hash", "embed_widgets",
                    ["key_hash"], unique=True)
    op.create_table(
        "embed_usage",
        sa.Column("id", sa.String(12), nullable=False),
        sa.Column("widget_id", sa.String(12), nullable=False),
        sa.Column("day", sa.String(10), nullable=False),
        sa.Column("messages", sa.Integer(), nullable=False),
        sa.Column("est_cost_usd", sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_embed_usage_widget_id", "embed_usage", ["widget_id"])
    op.create_index("ix_embed_usage_unique", "embed_usage",
                    ["widget_id", "day"], unique=True)
    op.create_table(
        "annotation_eval_datasets",
        sa.Column("id", sa.String(12), nullable=False),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("approved", sa.Boolean(), nullable=False),
        sa.Column("source_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_annotation_eval_datasets_user_id",
                    "annotation_eval_datasets", ["user_id"])
    op.create_table(
        "annotation_eval_cases",
        sa.Column("id", sa.String(12), nullable=False),
        sa.Column("dataset_id", sa.String(12), nullable=False),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("reference_reply", sa.Text(), nullable=False),
        sa.Column("correction", sa.Text(), nullable=False),
        sa.Column("expected_contains", sa.String(500), nullable=True),
        sa.Column("rating", sa.Integer(), nullable=False),
        sa.Column("source_kind", sa.String(32), nullable=False),
        sa.Column("source_id", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_annotation_eval_cases_dataset_id",
                    "annotation_eval_cases", ["dataset_id"])
    op.create_index("ix_annotation_eval_cases_user_id",
                    "annotation_eval_cases", ["user_id"])
    op.create_table(
        "annotation_eval_results",
        sa.Column("id", sa.String(12), nullable=False),
        sa.Column("case_id", sa.String(12), nullable=False),
        sa.Column("dataset_id", sa.String(12), nullable=False),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("model", sa.String(200), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("passed", sa.Boolean(), nullable=False),
        sa.Column("reply", sa.Text(), nullable=False),
        sa.Column("checks_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_annotation_eval_results_case_id",
                    "annotation_eval_results", ["case_id"])
    op.create_index("ix_annotation_eval_results_dataset_id",
                    "annotation_eval_results", ["dataset_id"])
    op.create_index("ix_annotation_eval_results_user_id",
                    "annotation_eval_results", ["user_id"])


def downgrade() -> None:
    for table, indexes in (
        ("annotation_eval_results", ("ix_annotation_eval_results_user_id",
                                     "ix_annotation_eval_results_dataset_id",
                                     "ix_annotation_eval_results_case_id")),
        ("annotation_eval_cases", ("ix_annotation_eval_cases_user_id",
                                   "ix_annotation_eval_cases_dataset_id")),
        ("annotation_eval_datasets", ("ix_annotation_eval_datasets_user_id",)),
        ("embed_usage", ("ix_embed_usage_unique", "ix_embed_usage_widget_id")),
        ("embed_widgets", ("ix_embed_widgets_key_hash", "ix_embed_widgets_user_id")),
        ("published_pages", ("ix_published_pages_token_hash",
                             "ix_published_pages_user_id")),
    ):
        for index in indexes:
            op.drop_index(index, table_name=table)
        op.drop_table(table)
