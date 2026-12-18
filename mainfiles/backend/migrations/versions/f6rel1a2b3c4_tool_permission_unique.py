"""fix6-rel: ToolPermission unique index, safest-first dedupe

Revision ID: f6rel1a2b3c4
Revises: f5sec1a2b3c4
Create Date: 2026-12-18

Mirrors ``models.ToolPermission.__table_args__`` (create_all
registers the index at startup; ``database._dedupe_tool_permissions``
+ ``ensure_perf_indexes`` upgrade existing databases on the live
startup path; this revision keeps an Alembic-built/upgraded
database equal). Duplicates from the pre-constraint
concurrent-upsert race are collapsed safest-first before the index
is built — deny > ask > allow > junk, then newest updated_at (a
NULL stamp loses), then largest id — so an upgrade can never keep
an allow over a deny, and never fails on history it must rewrite.
"""
from collections.abc import Sequence

from alembic import op

revision: str = "f6rel1a2b3c4"
down_revision: str | Sequence[str] | None = "f5sec1a2b3c4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "DELETE FROM tool_permissions WHERE id IN ("
        "SELECT id FROM ("
        "SELECT id, ROW_NUMBER() OVER ("
        "PARTITION BY user_id, tool ORDER BY "
        "CASE choice WHEN 'deny_always' THEN 3 WHEN 'ask' THEN 2 "
        "WHEN 'allow_always' THEN 1 ELSE 0 END DESC, "
        "COALESCE(updated_at, '') DESC, id DESC) AS rn "
        "FROM tool_permissions) WHERE rn > 1)")
    op.execute(
        "CREATE UNIQUE INDEX ix_tool_permissions_user_tool_unique "
        "ON tool_permissions (user_id, tool)")


def downgrade() -> None:
    # Duplicates deleted on upgrade are not restored: the safest
    # row per (user, tool) is the truth the app already enforced.
    op.execute("DROP INDEX ix_tool_permissions_user_tool_unique")
