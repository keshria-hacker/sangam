"""P8-GAP-2: quick notes, CalDAV sync, telemetry export tables.
Revision ID: p8gap2a1b2c3
Revises: p8big1a2b3c4
Mirrors Base.metadata.create_all for quick_notes.py/caldav_sync.py/telemetry_export.py.
"""
from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op
revision: str = "p8gap2a1b2c3"
down_revision: str | Sequence[str] | None = "p8big1a2b3c4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

def upgrade() -> None:
    op.create_table("quick_notes",
        sa.Column("id", sa.String(12), nullable=False),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("pinned", sa.Boolean(), nullable=False),
        sa.Column("share_token_hash", sa.String(64), nullable=True),
        sa.Column("share_expires_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"))
    op.create_index("ix_quick_notes_user_id", "quick_notes", ["user_id"])
    op.create_index("ix_quick_notes_share_token_hash", "quick_notes", ["share_token_hash"])
    op.create_index("ix_quick_notes_user_updated", "quick_notes", ["user_id", "updated_at"])
    op.create_table("caldav_accounts",
        sa.Column("id", sa.String(12), nullable=False),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("collection_url", sa.String(500), nullable=False),
        sa.Column("username", sa.String(200), nullable=False),
        sa.Column("password_encrypted", sa.LargeBinary(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("last_synced_at", sa.DateTime(), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"))
    op.create_index("ix_caldav_accounts_user_id", "caldav_accounts", ["user_id"])
    op.create_table("caldav_links",
        sa.Column("id", sa.String(12), nullable=False),
        sa.Column("account_id", sa.String(12), nullable=False),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("event_id", sa.String(12), nullable=True),
        sa.Column("href", sa.String(1000), nullable=False),
        sa.Column("etag", sa.String(300), nullable=False),
        sa.Column("local_hash", sa.String(64), nullable=False),
        sa.ForeignKeyConstraint(["account_id"], ["caldav_accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("account_id", "href", name="uq_caldav_links_account_href"))
    op.create_index("ix_caldav_links_account_id", "caldav_links", ["account_id"])
    op.create_index("ix_caldav_links_event_id", "caldav_links", ["event_id"])
    op.create_index("ix_caldav_links_user_id", "caldav_links", ["user_id"])
    op.create_table("telemetry_configs",
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("endpoint", sa.String(500), nullable=False),
        sa.Column("secret_encrypted", sa.LargeBinary(), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("last_exported_at", sa.DateTime(), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("user_id"))

def downgrade() -> None:
    op.drop_table("telemetry_configs")
    op.drop_table("caldav_links")
    op.drop_table("caldav_accounts")
    op.drop_table("quick_notes")
