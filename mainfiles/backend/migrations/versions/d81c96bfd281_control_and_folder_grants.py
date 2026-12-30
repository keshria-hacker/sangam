"""Mirror the local computer control and folder grant tables."""

import sqlalchemy as sa
from alembic import op

revision = "d81c96bfd281"
down_revision = "sb08share1a2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "computer_control_state",
        sa.Column("user_id", sa.String(length=12), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("approval_mode", sa.String(length=16), nullable=False),
        sa.Column("session_expires_at", sa.DateTime(), nullable=True),
        sa.Column("session_granted_at", sa.DateTime(), nullable=True),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("steps_since_approval", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id"),
    )
    op.create_table(
        "computer_control_pending",
        sa.Column("id", sa.String(length=16), nullable=False),
        sa.Column("user_id", sa.String(length=12), nullable=False),
        sa.Column("action", sa.String(length=32), nullable=False),
        sa.Column("action_hash", sa.String(length=64), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("floor_kind", sa.String(length=16), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("decided_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_cc_pending_user_status", "computer_control_pending", ["user_id", "status"], unique=False
    )
    op.create_index(
        op.f("ix_computer_control_pending_user_id"),
        "computer_control_pending",
        ["user_id"],
        unique=False,
    )
    op.create_table(
        "computer_control_audit",
        sa.Column("id", sa.String(length=16), nullable=False),
        sa.Column("user_id", sa.String(length=12), nullable=False),
        sa.Column("action", sa.String(length=32), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("decision", sa.String(length=32), nullable=False),
        sa.Column("outcome", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_cc_audit_user_created",
        "computer_control_audit",
        ["user_id", "created_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_computer_control_audit_user_id"),
        "computer_control_audit",
        ["user_id"],
        unique=False,
    )
    op.create_table(
        "folder_grants",
        sa.Column("id", sa.String(length=16), nullable=False),
        sa.Column("user_id", sa.String(length=12), nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("label", sa.String(length=120), nullable=False),
        sa.Column("permission", sa.String(length=8), nullable=False),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_folder_grants_user_id"), "folder_grants", ["user_id"], unique=False)
    op.create_index("ix_folder_grants_user_path", "folder_grants", ["user_id", "path"], unique=True)
    op.create_index(
        "ix_folder_grants_user_revoked", "folder_grants", ["user_id", "revoked_at"], unique=False
    )


def downgrade() -> None:
    op.drop_table("folder_grants")
    op.drop_table("computer_control_audit")
    op.drop_table("computer_control_pending")
    op.drop_table("computer_control_state")
