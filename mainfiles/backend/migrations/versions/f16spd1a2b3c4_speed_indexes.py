"""FIX16-SPEED: indexes for scan-bound hot lookups.

Revision ID: f16spd1a2b3c4
Revises: f7sec1a2b3c4
Create Date: 2026-12-19

Mirror ``Base.metadata.create_all`` exactly (see
``tests/test_alembic_chain.py``):

- ``agent_approvals (status, run_id)`` — the approvals strip / run
  board ask "pending approvals for these runs" on every poll; the
  table had no index and grows with every tool approval recorded.
- ``uploaded_files (owner_id, created_at, id)`` — the table had no
  index at all; every owner list/search scanned all rows including
  extracted_text pages.
- ``project_files (file_id)`` / ``project_documents (artifact_id)``
  — reverse link lookups; the composite PKs only serve
  project-first queries.

Seeded 20,000-row probes (throttled VM): approvals pending
SCAN ~1.18 ms/query -> SEARCH ~0.02; project_files by file
SCAN ~0.99 -> SEARCH ~0.01; uploaded_files owner list
SCAN ~64 -> multi-index ~24 (the sort_stamp expression still
needs its temp B-tree; recorded honestly).
"""

from collections.abc import Sequence

from alembic import op

revision: str = "f16spd1a2b3c4"
down_revision: str | Sequence[str] | None = "f7sec1a2b3c4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_INDEXES = (
    ("ix_agent_approvals_status_run", "agent_approvals",
     ["status", "run_id"]),
    ("ix_uploaded_files_owner_created", "uploaded_files",
     ["owner_id", "created_at", "id"]),
    ("ix_project_files_file_id", "project_files", ["file_id"]),
    ("ix_project_documents_artifact_id", "project_documents",
     ["artifact_id"]),
)


def upgrade() -> None:
    for name, table, columns in _INDEXES:
        op.create_index(name, table, columns)


def downgrade() -> None:
    for name, table, _columns in reversed(_INDEXES):
        op.drop_index(name, table_name=table)
