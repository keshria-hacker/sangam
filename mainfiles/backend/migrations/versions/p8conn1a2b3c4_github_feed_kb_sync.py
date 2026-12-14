"""P8-CONN-1: GitHub repo-scope + feed KB sync columns on watched_folders.
Revision ID: p8conn1a2b3c4
Revises: p8agent1a2b3
Mirrors the kb_sync WatchedFolder columns; token stored Fernet-encrypted.
"""
from collections.abc import Sequence
import sqlalchemy as sa
from alembic import op
revision: str = "p8conn1a2b3c4"
down_revision: str | Sequence[str] | None = "p8chat2a1b2c"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

def upgrade() -> None:
    op.add_column("watched_folders",
        sa.Column("remote_branch", sa.String(200), nullable=False, server_default=""))
    op.add_column("watched_folders",
        sa.Column("remote_path", sa.String(512), nullable=False, server_default=""))
    op.add_column("watched_folders",
        sa.Column("token_encrypted", sa.LargeBinary(), nullable=False, server_default=sa.text("x''")))

def downgrade() -> None:
    op.drop_column("watched_folders", "token_encrypted")
    op.drop_column("watched_folders", "remote_path")
    op.drop_column("watched_folders", "remote_branch")
