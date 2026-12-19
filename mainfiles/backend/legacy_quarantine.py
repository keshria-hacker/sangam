"""Unknown-row quarantine and retention review (Phase 4).

Legacy migration Phase 4 (SG-0094 / SG-0147;
``docs/planning/LEGACY_OWNERSHIP_MIGRATION_PLAN.md`` Phase 4).
Operator tool, not a server route: there is no admin role in Sangam,
and removal deletes rows other accounts can still read, so it must
never be an authenticated-user endpoint. The operator runs it against
a **copy** of the production database — never the live file — after a
backup, exactly as the plan SS4 requires. There is no production
database in this clone.

Audit-first definitions — what the retention review lists, and what
"quarantine" means here:

* **Unknown** is exactly the inventory's ``unknown`` class in
  ``legacy_inventory.py`` (``total - known - inferable``) per
  category: an ``uploaded_files`` row with ``owner_id`` NULL and no
  ``project_files`` link to a project with an owner (including
  ``stored_path=""`` placeholders and rows whose disk file is gone);
  a ``chats`` row with ``owner_id`` NULL and no project, or a project
  with no owner; a ``messages`` row in such a chat (messages inherit
  their chat's owner); a ``chat_generated_media`` blob that is
  unreferenced or referenced only by ownerless chats; an
  ``uploads/media/`` sidecar with no ``owner_id``, or media bytes
  with no sidecar; a top-level ``uploads/`` file with no
  ``uploaded_files`` row at all (``uploads_disk`` — the file's
  resolved path matches no row's ``stored_path``); a
  ``design_projects`` row with ``owner_id`` NULL,
  or an on-disk ``designs/`` directory with no row. Known and
  inferable rows never appear — a file linked to projects of two
  owners and a blob referenced by chats of different owners are
  inventory-*inferable*, so they are not listed even though Phase 3
  would not adopt them either.
* One deliberate deviation from the inventory counts, in the Phase 3
  spirit: a blob with a ``chat_generated_media_ownership`` row is
  never listed. The inventory classifies it by its referencing
  chats, but the ownership row means it is no longer legacy-readable
  — the serve gate restricts it to the recorded owner — so listing
  it as unknown (and removing it as legacy) would destroy owned
  content. That shape arises when a chat is un-adopted (rollback)
  after its blob was claimed.
* ``project_files`` / ``project_documents`` / ``project_saved_replies``
  link rows and ``provider_keys`` are counted in the summary only,
  never listed: link rows are not content (no timestamp, no
  independent removal — they go with their file, chat, or project),
  and provider keys are global keys, out of migration scope.
* **Quarantine** means *listed in a review report*: the report is
  the flag. Quarantined rows stay legacy-readable — no gate changes,
  nothing is hidden, nothing is deleted, no ownership is changed.
  There is no quarantine column and no schema change; the review
  opens the database read-only (``mode=ro``) and changes nothing,
  provable by SHA-256 as in the inventory and adoption batches.
* **Retention clock**: a row's ``created_at`` plus the
  operator-supplied retention period. ``review_at = created_at +
  retention_days``; a row is ``eligible`` only once ``review_at``
  has passed. The retention period is a policy decision (plan SS5),
  not an engineering default, so ``--retention-days`` is required
  and must be positive — there is no default. A row with no
  timestamp (``chat_generated_media`` has no timestamp column,
  a disk directory with no row has none) can never age out: it is
  listed as not eligible, with its reason, forever. That is the
  safe shape, not a bug. The one exception, decided 2026-12-04
  (SG-0094/SG-0147, operator-set review-date split): a listed
  ``media_disk`` item with no readable timestamp — bytes with no
  sidecar, a malformed sidecar, a sidecar with no ``created_at``
  field — can be given an effective ``created_at`` by the
  operator (``set-review-date`` subcommand, recorded in an
  operator-side JSON dates file passed as ``--review-dates``);
  the review then applies the normal retention clock to that
  date and marks the item ``created_at_source: "operator"``. The
  same exception covers a listed ``uploads_disk`` item — a
  top-level uploads file with no row, which has no timestamp by
  construction (extended 2026-12-04, SG-0094/SG-0147, plain
  uploads listing gap) — and a listed orphan ``design_projects``
  directory — a disk dir with no row, which has no timestamp by
  construction (extended 2026-12-04, SG-0094/SG-0147, orphan
  design dirs). No clock is ever invented from file
  mtime, and a record timestamp always wins over an operator date.
* The review is modelled on ``GET /privacy/archive-review``: one
  item per row with its id, label, creation time and review time,
  and only rows whose review date has arrived are ``eligible``.
  Differences, deliberate: the archive review is a per-user UI list
  (visible-chat scope, 50 items plus ``more``, ``no-store``); the
  operator review is a complete report over the whole database
  (legacy rows are installation-readable, so a per-user scope would
  hide rows the operator must see), with no cap — capping would
  make rows beyond the cap unremovable, since removal requires the
  row to be in the reviewed report.

Removal (``remove`` command) is a separate, explicit,
operator-invoked, per-row action — it never runs as part of a
review, and there is no auto-delete:

1. It requires ``--report`` (a review JSON file), ``--category``
   and ``--row-id`` identifying exactly one listed row,
   ``--retention-days`` equal to the report's, and ``--confirm``.
   It recomputes the review from the live database and refuses
   (changing nothing) unless that exact row is still listed and
   was eligible in the reviewed report *and* is still eligible
   now — so a stale, hand-edited, or time-drifted report cannot
   remove a row the operator never reviewed as due, and a row
   claimed or adopted since the review is refused.
2. Only five categories are removable by this action, each with
   its own rule:
   * ``uploaded_files`` — the row is deleted (its ``project_files``
     links cascade away, as the schema declares). Disk bytes are
     unlinked only when ``stored_path`` resolves inside the
     ``--uploads-dir`` the review was computed with; a row with
     bytes that cannot be resolved inside that directory is
     refused rather than left half-removed. A ``stored_path=""``
     placeholder needs no uploads directory. Its Chroma chunks are
     NOT deleted here — this tool is stdlib-only and cannot reach
     the vector store (see ``remove_row``); the removal result
     reports ``chunks_removed: False`` and names the sweep
     (``scripts/prune_orphan_chunks.py``) that deletes them.
   * ``uploads_disk`` — a top-level uploads file with no row: the
     disk file is unlinked only when it resolves inside the
     review's ``--uploads-dir`` (a symlink is unlinked itself,
     never its target). There is no DB row to delete — the audit
     row is the record, as for ``media_disk`` — and no
     ``NotebookSource`` / ``Message`` / ``CrawlPage`` cleanup
     applies: the file has no id, and ``file_ids`` / ``ref`` /
     ``file_id`` hold ids, not paths.
   * ``chats`` — the row is deleted. Its messages are part of the
     chat (``Message.chat_id`` is ``ON DELETE CASCADE``) and go
     with it; the result reports ``messages_removed``. Media
     references cascade away too, but the blobs themselves survive
     as rows (now unreferenced, still listed in the next review).
   * ``media_disk`` — an ownerless sidecar with a timestamp: the
     sidecar JSON and the byte files sharing its stem are deleted
     from ``--uploads-dir/media``. Bytes with no sidecar and
     malformed sidecars have no timestamp and are never removable
     — unless the operator set a review date for them (see the
     operator-set review dates section below), in which case the
     same branch deletes the byte file itself (for bytes with no
     sidecar) or the sidecar plus its same-stem bytes.
   * ``design_projects`` — an ownerless row with a ``created_at``
     clock: the row is deleted and the ``designs/<project_id>/``
     directory under the review's ``--designs-dir`` is removed
     with ``shutil.rmtree`` after the commit. The directory is
     removed only when it resolves inside that designs directory,
     is a real directory (never a symlink, a file, or the
     ``designs/`` root itself), and the id matches the design id
     pattern. A row whose directory is already missing still
     succeeds — ``disk_removed`` is True with the path reported,
     the missing-bytes precedent, not the placeholder one: the
     disk target was identified, there was simply nothing left to
     remove. A disk directory with no row is removed the same
     way once an operator-set review date makes it eligible
     (extended 2026-12-04, SG-0094/SG-0147, orphan design dirs):
     the whole dir tree goes with ``shutil.rmtree`` after the
     commit, with no DB delete — the audit row is the record, as
     for ``media_disk`` / ``uploads_disk``. No ``NotebookSource``
     / ``Message`` / ``ProjectFile``
     cleanup applies: no reference to a design project exists
     anywhere (no FK, no loose id column, no ``NotebookSource``
     kind, no RAG/Chroma/export pointer — verified by grep).
     Owned rows are never removable by this action.
3. Everything else is listed with ``removable: false`` and its
   reason: ``messages`` go with their parent chat; ``chat_generated_media``
   blobs are prunable only via the existing ``prune_generated_media``
   path (plan Phase 4) and have no timestamp anyway; disk
   directories with no ``design_projects`` row have no timestamp
   and no row to delete, so they are listed but never eligible
   and never removable unless the operator set a review date for
   them (see the operator-set review dates section below), in
   which case the directory is removed with ``shutil.rmtree``
   after the audit-first commit and no DB delete — no clock is
   invented for them (no mtime-as-``created_at``).

Operator-set review dates (``set-review-date`` /
``clear-review-date``, decided 2026-12-04, SG-0094/SG-0147):

* Scope is ``media_disk``, ``uploads_disk``, and orphan
  ``design_projects`` directories: bytes with no sidecar,
  malformed sidecars, and sidecars with no ``created_at``
  field — the ``media_disk`` disk files with no record — plus
  top-level uploads files with no row at all (extended
  2026-12-04, SG-0094/SG-0147, plain uploads listing gap: an
  ``uploads_disk`` file has no timestamp by construction, so the
  operator date is its only clock), plus disk directories with
  no ``design_projects`` row (extended 2026-12-04, SG-0094/SG-0147,
  orphan design dirs: the orphan leg has no timestamp by
  construction, so the operator date is its only clock; removal
  is the row-less ``rmtree`` branch in ``remove_row``). Blobs
  (DB rows, prune-only) are refused by the set command.
* The date is recorded in an operator-side JSON file
  (``{"version": 1, "dates": [{category, row_id,
  effective_created_at, set_at, note}]}``) passed explicitly as
  ``--review-dates`` to ``review``, ``remove``,
  ``set-review-date`` and ``clear-review-date``. It is NOT in
  the review report (hand-editable input — the fresh recompute
  in ``remove`` must not trust it), NOT in the database (the
  review opens it read-only; no schema change), NOT in the
  sidecar (mutates evidence; impossible for bytes with no
  sidecar and malformed sidecars), and NOT from file mtime.
* The date becomes the file's effective ``created_at`` for the
  normal retention clock. A record timestamp always wins over an
  operator date. The dates file stores ``created_at`` only, so
  it is retention-independent.
* Setting a date requires the row listed timestamp-less in a
  fresh review, refuses a row that already has a clock, a future
  or unparseable date, and any category outside the covered set, and
  needs no ``--confirm`` (non-destructive: it only makes a row
  eligible for a later ``--confirm``ed removal). Re-setting
  overwrites (each set writes a new audit row, so history is in
  the audit log). Clearing a row with no entry is refused.
* Audit-first, as for removal: setting writes one
  ``security_audit`` row (action
  ``legacy.quarantine.set_review_date``, ``run_id`` the row id,
  ``user_id`` ``operator``) before the dates file is written;
  clearing writes ``legacy.quarantine.clear_review_date``.
  Removal of an operator-dated row refuses when the report
  applied dates but ``remove`` was given no ``--review-dates``,
  and when the reviewed operator date differs from the fresh
  recompute's (dates file edited between review and remove). If
  the file disappears before removal, the fresh recompute no
  longer lists it and removal is refused with nothing written.
4. Removal is one transaction, audit-first: a ``security_audit``
   row (action ``legacy.quarantine.remove``, ``run_id`` carrying
   the row id, ``user_id`` ``operator`` — the CLI has no signed-in
   account) recording the pre-removal state (category, label,
   ``created_at``, retention days, ``review_at``) is written
   first, then the row delete, then one commit. Disk unlinking
   happens after the commit (the database is the record; a failed
   unlink is reported honestly as ``disk_removed: false`` with the
   error, never silently), except for the pre-transaction refusal
   above. Any failure before the commit rolls the whole
   transaction back, so no row is removed without its audit row.
   There is no rollback command: removal deletes the row, and
   recovery is the pre-run backup (plan SS4).

Safety: the tool refuses a database path that resolves to the
live ``history/sangam.db`` (run against a copy, per plan SS4).
No enforcement change, no guessed owners, no auto-delete. The
Phase 1 follow-up (owner delete leaving a dangling notebook
``NotebookSource``) is untouched.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

REMOVE_ACTION = "legacy.quarantine.remove"
SET_REVIEW_DATE_ACTION = "legacy.quarantine.set_review_date"
CLEAR_REVIEW_DATE_ACTION = "legacy.quarantine.clear_review_date"
OPERATOR_USER_ID = "operator"

# Version of the operator-side review-dates file (see
# ``load_review_dates``). A later batch extending the mechanism to
# another category bumps this only if the format changes — adding
# a category value (``uploads_disk``, 2026-12-04) is not a format
# change, so the version stays 1.
REVIEW_DATES_VERSION = 1
# Categories an operator-set review date may cover. Decided
# 2026-12-04 (SG-0094/SG-0147): ``media_disk`` only at first —
# the disk files with no record. Extended the same day
# (plain uploads listing gap) to ``uploads_disk``: a top-level
# uploads file with no row has no timestamp by construction, so
# the operator date is its only clock. Extended the same day
# again (orphan design dirs) to ``design_projects``: an orphan
# disk directory has no timestamp by construction, so the
# operator date is its only clock — the set command's
# listed-timestamp-less guard is what keeps this to the orphan
# leg (a row item already has a record clock and is refused).
# Blobs are DB rows with a prune path and are not covered here.
REVIEW_DATE_CATEGORIES = ("media_disk", "uploads_disk", "design_projects")

# Categories that appear as review items (content rows).
ITEM_CATEGORIES = (
    "uploaded_files",
    "uploads_disk",
    "chats",
    "messages",
    "chat_generated_media",
    "media_disk",
    "design_projects",
)

# Categories this action can remove, one row at a time.
REMOVABLE_CATEGORIES = ("uploaded_files", "uploads_disk", "chats", "media_disk",
                        "design_projects")

# Design project ids, mirroring ``design_ownership._PROJECT_ID_RE``
# (this module must stay stdlib-only, so the pattern is duplicated,
# not imported). A row id failing it is never passed to rmtree.
_DESIGN_PROJECT_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*\Z")


class QuarantineError(Exception):
    """Refusal to review/remove: nothing was written."""


def _now() -> datetime:
    return datetime.now(UTC)


def _now_sql() -> str:
    return _now().strftime("%Y-%m-%d %H:%M:%S.%f")


def _audit_id() -> str:
    return f"sa-{uuid.uuid4().hex[:12]}"


def file_sha256(path: str | Path) -> str:
    # FIX35-D: streamed — read_bytes() held the whole file (a
    # database copy) in memory to hash it. Digest identical.
    with Path(path).open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _refuse_live_db(db_path: Path) -> None:
    parts = db_path.resolve().parts
    if len(parts) >= 2 and parts[-2] == "history" and parts[-1] == "sangam.db":
        raise QuarantineError(
            "refusing to run against the live database history/sangam.db; "
            "run against a copy, per LEGACY_OWNERSHIP_MIGRATION_PLAN.md §4"
        )


def _require_retention_days(retention_days) -> int:
    if isinstance(retention_days, bool) or not isinstance(retention_days, int):
        raise QuarantineError("retention_days must be a positive integer (days)")
    if retention_days <= 0:
        raise QuarantineError(
            "retention_days must be positive; the retention period is an "
            "operator-set policy, not an engineering default"
        )
    return retention_days


def _has_table(conn: sqlite3.Connection, table: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).fetchone()
    return row is not None


def _connect_ro(db_path: Path) -> sqlite3.Connection:
    if not db_path.is_file():
        raise FileNotFoundError(f"database not found: {db_path}")
    return sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)


def _parse_ts(value) -> datetime | None:
    """Parse a stored timestamp (DB naive UTC, or sidecar ISO) to aware UTC."""
    if value is None:
        return None
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            return None
    else:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _item(category: str, row_id: str, label: str, detail: str,
          created_at: datetime | None, retention_days: int,
          removable: bool, reason: str | None,
          created_at_source: str = "record") -> dict:
    review_at = (
        created_at + timedelta(days=retention_days) if created_at is not None else None
    )
    eligible = review_at is not None and review_at <= _now()
    if not removable and reason is None:
        reason = "not removable by this action"
    if removable and not eligible:
        reason = "retention period has not elapsed"
    return {
        "category": category,
        "row_id": row_id,
        "label": label,
        "detail": detail,
        "created_at": created_at.isoformat() if created_at else None,
        # "record" when the timestamp came from the row/sidecar
        # itself, "operator" when it is an operator-set review
        # date (see ``set_review_date``) — the operator must be
        # able to tell the two apart in the report.
        "created_at_source": created_at_source,
        "review_at": review_at.isoformat() if review_at else None,
        "eligible": eligible,
        "removable": removable,
        "reason": reason if not (eligible and removable) else None,
    }


def _review_uploaded_files(conn: sqlite3.Connection, uploads_dir: Path | None,
                           retention_days: int) -> list[dict]:
    items: list[dict] = []
    if not _has_table(conn, "uploaded_files"):
        return items
    has_links = _has_table(conn, "project_files") and _has_table(conn, "projects")
    for row_id, filename, stored_path, created in conn.execute(
        "SELECT id, filename, stored_path, created_at FROM uploaded_files "
        "WHERE owner_id IS NULL ORDER BY id"
    ).fetchall():
        if has_links and conn.execute(
            """SELECT COUNT(*) FROM project_files pf
               JOIN projects p ON p.id = pf.project_id
               WHERE pf.file_id = ? AND p.user_id IS NOT NULL""",
            (row_id,),
        ).fetchone()[0]:
            continue  # inferable: linked to an owned project; not listed.
        created_at = _parse_ts(created)
        if not stored_path:
            detail = "placeholder (no stored bytes)"
        elif uploads_dir is not None and not Path(stored_path).is_absolute():
            detail = (
                "stored bytes missing from disk"
                if not (uploads_dir / stored_path).exists()
                else "stored bytes present on disk"
            )
        elif Path(stored_path).exists():
            detail = "stored bytes present on disk"
        else:
            detail = "stored bytes missing from disk"
        items.append(_item(
            "uploaded_files", row_id, filename or row_id, detail,
            created_at, retention_days, True, None,
        ))
    return items


def _stored_paths(conn: sqlite3.Connection,
                  uploads_dir: Path | None) -> set[Path]:
    """Resolved absolute paths of every ``uploaded_files`` row's bytes.

    ``stored_path`` is absolute for current uploads and may be
    relative for legacy rows; a relative path is resolved against
    ``uploads_dir``. ``""``/NULL placeholders have no path and are
    skipped. Both sides are resolved so ``..`` and symlinks
    normalise before comparison (mirrored in
    ``legacy_inventory._stored_paths`` — the two modules stay
    independent, so the helper is deliberately duplicated).
    """
    paths: set[Path] = set()
    if not _has_table(conn, "uploaded_files"):
        return paths
    for (stored_path,) in conn.execute(
        "SELECT stored_path FROM uploaded_files "
        "WHERE stored_path IS NOT NULL AND stored_path != ''"
    ).fetchall():
        candidate = Path(stored_path)
        if not candidate.is_absolute() and uploads_dir is not None:
            candidate = uploads_dir / candidate
        try:
            paths.add(candidate.resolve())
        except OSError:
            paths.add(candidate.absolute())
    return paths


def _review_uploads_disk(conn: sqlite3.Connection, uploads_dir: Path | None,
                         retention_days: int,
                         review_dates: dict | None = None) -> list[dict]:
    """Review top-level ``uploads/`` files with no ``uploaded_files`` row.

    New category, 2026-12-04 (SG-0094/SG-0147, plain uploads
    listing gap): the last unlisted legacy artefact class. A file
    is listed here exactly when its resolved path matches no
    row's ``stored_path`` — a file matching ANY row (owned,
    legacy, or inferable) is that row's bytes and is never
    listed. Only top-level regular files are enumerated:
    subdirectories (``media/``, owned by the ``media_disk`` leg;
    ``design-systems/``, design-system contracts under their own
    CRUD) are managed namespaces, not plain uploads. A symlink
    to a file is listed like ``media_disk`` lists one (``is_file``
    follows the link) and flagged in its detail; removal unlinks
    the link itself, never the target (see ``remove_row``).
    ``review_dates`` maps ``(category, row_id)`` to an operator-set
    effective ``created_at`` (see ``load_review_dates``). An
    operator date fills the MISSING clock: an ``uploads_disk``
    file has no timestamp by construction, so the date is its
    only clock; a listed file with one becomes eligible under
    the normal retention clock and removable by this action.
    """
    items: list[dict] = []
    if uploads_dir is None:
        return items
    if not uploads_dir.is_dir():
        return items
    stored = _stored_paths(conn, uploads_dir)

    def _operator_date(row_id: str) -> datetime | None:
        if not review_dates:
            return None
        return review_dates.get(("uploads_disk", row_id))

    for entry in sorted(uploads_dir.iterdir()):
        if not entry.is_file():
            continue
        try:
            resolved = entry.resolve()
        except OSError:
            continue
        if resolved in stored:
            continue
        row_id = entry.name
        operator_date = _operator_date(row_id)
        if entry.is_symlink():
            try:
                target = os.readlink(entry)
            except OSError:
                target = "?"
            detail = (
                f"symlink to {target}; upload bytes with no "
                "uploaded_files row (no owner record)"
            )
        else:
            detail = "upload bytes with no uploaded_files row (no owner record)"
        items.append(_item(
            "uploads_disk", row_id, entry.name,
            detail,
            operator_date, retention_days,
            operator_date is not None,
            None if operator_date is not None
            else "no creation timestamp; cannot age out",
            "operator" if operator_date is not None else "record",
        ))
    return items


def _review_chats(conn: sqlite3.Connection, retention_days: int) -> list[dict]:
    items: list[dict] = []
    if not _has_table(conn, "chats"):
        return items
    has_projects = _has_table(conn, "projects")
    for row_id, title, project_id, created in conn.execute(
        "SELECT id, title, project_id, created_at FROM chats "
        "WHERE owner_id IS NULL ORDER BY id"
    ).fetchall():
        if project_id is not None and has_projects:
            owner = conn.execute(
                "SELECT user_id FROM projects WHERE id = ?", (project_id,)
            ).fetchone()
            if owner and owner[0] is not None:
                continue  # inferable: project-owned chat; not listed.
        items.append(_item(
            "chats", row_id, title or row_id,
            f"project {project_id}" if project_id else "no project",
            _parse_ts(created), retention_days, True, None,
        ))
    return items


def _review_messages(conn: sqlite3.Connection, retention_days: int) -> list[dict]:
    items: list[dict] = []
    if not _has_table(conn, "messages") or not _has_table(conn, "chats"):
        return items
    has_projects = _has_table(conn, "projects")
    for row_id, chat_id, role, content, created in conn.execute(
        "SELECT m.id, m.chat_id, m.role, m.content, m.created_at "
        "FROM messages m JOIN chats c ON c.id = m.chat_id "
        "WHERE c.owner_id IS NULL ORDER BY m.id"
    ).fetchall():
        chat = conn.execute(
            "SELECT project_id FROM chats WHERE id = ?", (chat_id,)
        ).fetchone()
        project_id = chat[0] if chat else None
        if project_id is not None and has_projects:
            owner = conn.execute(
                "SELECT user_id FROM projects WHERE id = ?", (project_id,)
            ).fetchone()
            if owner and owner[0] is not None:
                continue  # inferable: message in a project-owned chat.
        text = (content or "").strip().replace("\n", " ")
        label = f"{role}: {text[:60]}" if text else f"{role} message"
        items.append(_item(
            "messages", row_id, label, f"chat {chat_id}",
            _parse_ts(created), retention_days, False,
            "removed with its parent chat; no independent retention action",
        ))
    return items


def _review_generated_media(conn: sqlite3.Connection, retention_days: int) -> list[dict]:
    items: list[dict] = []
    if not _has_table(conn, "chat_generated_media"):
        return items
    has_refs = (
        _has_table(conn, "chat_media_references")
        and _has_table(conn, "messages")
        and _has_table(conn, "chats")
    )
    has_ownership = _has_table(conn, "chat_generated_media_ownership")
    has_projects = _has_table(conn, "projects")
    for media_id, kind, filename, size in conn.execute(
        "SELECT id, kind, filename, length(content) FROM chat_generated_media ORDER BY id"
    ).fetchall():
        if has_ownership and conn.execute(
            "SELECT 1 FROM chat_generated_media_ownership WHERE media_id = ?",
            (media_id,),
        ).fetchone():
            # Recorded owner exists: no longer legacy-readable, never listed.
            continue
        if not has_refs:
            items.append(_item(
                "chat_generated_media", media_id, filename or media_id,
                f"{kind}, {size} bytes; no reference tables",
                None, retention_days, False,
                "no creation timestamp; prunable only via prune_generated_media",
            ))
            continue
        chat_rows = conn.execute(
            """SELECT DISTINCT c.id, c.owner_id, c.project_id
               FROM chat_media_references r
               JOIN messages m ON m.id = r.message_id
               JOIN chats c ON c.id = m.chat_id
               WHERE r.media_id = ? ORDER BY c.id""",
            (media_id,),
        ).fetchall()
        if not chat_rows:
            items.append(_item(
                "chat_generated_media", media_id, filename or media_id,
                f"{kind}, {size} bytes; unreferenced",
                None, retention_days, False,
                "no creation timestamp; prunable only via prune_generated_media",
            ))
            continue
        owners = {}
        for _, _, project_id in chat_rows:
            if project_id is not None and has_projects:
                row = conn.execute(
                    "SELECT user_id FROM projects WHERE id = ?", (project_id,)
                ).fetchone()
                owners[project_id] = row[0] if row else None
        effective = [
            direct if direct is not None
            else owners.get(project_id)
            for _, direct, project_id in chat_rows
        ]
        if any(owner is not None for owner in effective):
            # Known (a direct owner) or inferable (a project owner): not listed.
            continue
        items.append(_item(
            "chat_generated_media", media_id, filename or media_id,
            f"{kind}, {size} bytes; referenced only by ownerless chat(s): "
            + ", ".join(sorted({c for c, _, _ in chat_rows})),
            None, retention_days, False,
            "no creation timestamp; claim its referencing chat first (Phase 2); "
            "prunable only via prune_generated_media once unreferenced",
        ))
    return items


def _review_media_disk(uploads_dir: Path | None, retention_days: int,
                       review_dates: dict | None = None) -> list[dict]:
    """Review ``uploads/media/`` sidecars and orphan bytes.

    ``review_dates`` maps ``(category, row_id)`` to an operator-set
    effective ``created_at`` (see ``load_review_dates``). An
    operator date fills a MISSING clock only: a timestamp-less
    item with one becomes eligible under the normal retention
    clock and removable by this action; a record timestamp always
    wins over an operator date, and an entry for a row that is
    not listed here is ignored.
    """
    items: list[dict] = []
    if uploads_dir is None:
        return items
    media_dir = uploads_dir / "media"
    if not media_dir.is_dir():
        return items
    sidecars = sorted(media_dir.glob("*.json"))
    sidecar_ids = {p.stem for p in sidecars}

    def _operator_date(row_id: str) -> datetime | None:
        if not review_dates:
            return None
        return review_dates.get(("media_disk", row_id))

    for sidecar in sidecars:
        row_id = f"media/{sidecar.name}"
        operator_date = _operator_date(row_id)
        try:
            data = json.loads(sidecar.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            items.append(_item(
                "media_disk", row_id, sidecar.stem,
                "malformed sidecar JSON",
                operator_date, retention_days,
                operator_date is not None,
                None if operator_date is not None
                else "no readable creation timestamp; cannot age out",
                "operator" if operator_date is not None else "record",
            ))
            continue
        if not isinstance(data, dict):
            items.append(_item(
                "media_disk", row_id, sidecar.stem,
                "sidecar is not a JSON object",
                operator_date, retention_days,
                operator_date is not None,
                None if operator_date is not None
                else "no readable creation timestamp; cannot age out",
                "operator" if operator_date is not None else "record",
            ))
            continue
        if data.get("owner_id"):
            continue  # known: owned sidecar; not listed.
        created_at = _parse_ts(data.get("created_at"))
        source = "record"
        if created_at is None and operator_date is not None:
            created_at = operator_date
            source = "operator"
        has_bytes = any(
            p.stem == sidecar.stem and p.suffix != ".json"
            for p in media_dir.iterdir()
        )
        items.append(_item(
            "media_disk", row_id,
            data.get("filename") or sidecar.stem,
            "sidecar without bytes" if not has_bytes else "sidecar + bytes",
            created_at, retention_days, True,
            None if created_at is not None
            else "no creation timestamp in sidecar; cannot age out",
            source,
        ))
    for byte_file in sorted(media_dir.iterdir()):
        if not byte_file.is_file() or byte_file.suffix == ".json":
            continue
        if byte_file.stem in sidecar_ids:
            continue
        row_id = f"media/{byte_file.name}"
        operator_date = _operator_date(row_id)
        items.append(_item(
            "media_disk", row_id, byte_file.name,
            "media bytes with no sidecar (no owner record)",
            operator_date, retention_days,
            operator_date is not None,
            None if operator_date is not None
            else "no creation timestamp; cannot age out",
            "operator" if operator_date is not None else "record",
        ))
    return items


def _review_designs(conn: sqlite3.Connection, designs_dir: Path | None,
                    retention_days: int,
                    review_dates: dict | None = None) -> list[dict]:
    """Review ownerless ``design_projects`` rows and orphan disk dirs.

    ``review_dates`` maps ``(category, row_id)`` to an operator-set
    effective ``created_at`` (see ``load_review_dates``). An
    operator date fills a MISSING clock only: an orphan directory
    with one becomes eligible under the normal retention clock and
    removable by this action (extended 2026-12-04, SG-0094/SG-0147,
    orphan design dirs — the row-less ``rmtree`` branch in
    ``remove_row``); a record timestamp always wins over an
    operator date, and the row leg never consults one, so an entry
    for an id that later gains a row is ignored.
    """
    items: list[dict] = []
    if _has_table(conn, "design_projects"):
        for project_id, created in conn.execute(
            "SELECT project_id, created_at FROM design_projects "
            "WHERE owner_id IS NULL ORDER BY project_id"
        ).fetchall():
            # Removable: the row goes with its disk directory (see
            # remove_row's design_projects branch). ``_item`` still
            # forces "retention period has not elapsed" while the
            # row is not yet eligible.
            items.append(_item(
                "design_projects", project_id, project_id,
                "ownerless design row",
                _parse_ts(created), retention_days, True, None,
            ))
    if designs_dir is not None and designs_dir.is_dir():
        row_ids = set()
        if _has_table(conn, "design_projects"):
            row_ids = {
                row[0] for row in conn.execute(
                    "SELECT project_id FROM design_projects"
                ).fetchall()
            }

        def _operator_date(row_id: str) -> datetime | None:
            if not review_dates:
                return None
            return review_dates.get(("design_projects", row_id))

        for disk_dir in sorted(p for p in designs_dir.iterdir() if p.is_dir()):
            if disk_dir.name in row_ids:
                continue
            # Orphan disk dir: no DB row, so no record clock. An
            # operator-set review date fills the MISSING clock (see
            # the docstring); with one the dir becomes eligible
            # under the normal retention clock and removable by
            # this action. No clock is ever invented from mtime.
            operator_date = _operator_date(disk_dir.name)
            detail = "disk directory with no design_projects row"
            if disk_dir.is_symlink():
                try:
                    target = os.readlink(disk_dir)
                except OSError:
                    target = "?"
                detail += f" (symlink to {target}; remove by hand)"
            items.append(_item(
                "design_projects", disk_dir.name, disk_dir.name,
                detail,
                operator_date, retention_days,
                operator_date is not None,
                None if operator_date is not None
                else "no creation timestamp; no DB row",
                "operator" if operator_date is not None else "record",
            ))
    return items


def _count_project_links_unknown(conn: sqlite3.Connection) -> int:
    total = 0
    if not _has_table(conn, "projects"):
        return 0
    for table in ("project_files", "project_documents", "project_saved_replies"):
        if not _has_table(conn, table):
            continue
        total += conn.execute(
            f"""SELECT COUNT(*) FROM {table} t
                WHERE NOT EXISTS (
                    SELECT 1 FROM projects p
                    WHERE p.id = t.project_id AND p.user_id IS NOT NULL)"""
        ).fetchone()[0]
    return total


def _count_provider_keys(conn: sqlite3.Connection) -> int:
    if not _has_table(conn, "provider_keys"):
        return 0
    return conn.execute("SELECT COUNT(*) FROM provider_keys").fetchone()[0]


def compute_review(db_path: str | Path, *, retention_days: int,
                   uploads_dir: str | Path | None = None,
                   designs_dir: str | Path | None = None,
                   review_dates: dict | None = None) -> dict:
    """Compute the retention review. Read-only; changes nothing.

    ``review_dates`` maps ``(category, row_id)`` to an operator-set
    effective ``created_at`` (see ``load_review_dates``); it fills
    a missing clock on a listed ``media_disk`` or ``uploads_disk``
    item, or on a listed orphan ``design_projects`` directory, only. The
    report records how many operator dates were applied as
    ``review_dates_applied`` — 0 when no dates file was given.
    """
    retention_days = _require_retention_days(retention_days)
    db_path = Path(db_path)
    _refuse_live_db(db_path)
    uploads = Path(uploads_dir).resolve() if uploads_dir else None
    designs = Path(designs_dir).resolve() if designs_dir else None
    conn = _connect_ro(db_path)
    try:
        items: list[dict] = []
        items.extend(_review_uploaded_files(conn, uploads, retention_days))
        items.extend(_review_uploads_disk(conn, uploads, retention_days,
                                          review_dates))
        items.extend(_review_chats(conn, retention_days))
        items.extend(_review_messages(conn, retention_days))
        items.extend(_review_generated_media(conn, retention_days))
        items.extend(_review_media_disk(uploads, retention_days, review_dates))
        items.extend(_review_designs(conn, designs, retention_days, review_dates))
        items.sort(key=lambda r: (r["category"], r["row_id"]))
        summary = {
            category: {
                "listed": sum(1 for r in items if r["category"] == category),
                "eligible": sum(
                    1 for r in items if r["category"] == category and r["eligible"]
                ),
                "removable": sum(
                    1 for r in items
                    if r["category"] == category and r["eligible"] and r["removable"]
                ),
            }
            for category in ITEM_CATEGORIES
        }
        summary["total_listed"] = len(items)
        summary["total_eligible"] = sum(1 for r in items if r["eligible"])
        summary["total_removable"] = sum(
            1 for r in items if r["eligible"] and r["removable"]
        )
        summary["not_listed"] = {
            "project_links_unknown": _count_project_links_unknown(conn),
            "provider_keys_total": _count_provider_keys(conn),
        }
        return {
            "db_path": str(db_path),
            "review": True,
            "retention_days": retention_days,
            "generated_at": _now().isoformat(),
            "uploads_dir": str(uploads) if uploads else None,
            "designs_dir": str(designs) if designs else None,
            "review_dates_applied": sum(
                1 for r in items if r.get("created_at_source") == "operator"
            ),
            "items": items,
            "summary": summary,
            "notes": [
                "Quarantine means listed in this report: listed rows stay "
                "legacy-readable, are not hidden, not deleted, and keep "
                "their (absent) owner. The report is the flag; there is no "
                "quarantine column and no schema change.",
                "Removal is a separate, explicit, per-row operator action "
                "(remove command); there is no auto-delete.",
                "chat_generated_media blobs are never removed by this "
                "action: unreferenced blobs are pruned only via "
                "prune_generated_media, and blobs have no timestamp, so "
                "they can never age out here.",
                "Rows with no creation timestamp can never become "
                "eligible: media bytes with no sidecar, top-level "
                "uploads files with no row, disk directories "
                "with no row, and malformed sidecars — unless the "
                "operator set a review date for a listed media_disk, "
                "uploads_disk, or orphan design_projects item "
                "(set-review-date, --review-dates), "
                "in which case "
                "that date is the item's effective created_at "
                "(created_at_source \"operator\") for the normal "
                "retention clock. No clock is ever invented from file "
                "mtime.",
                "project_files / project_documents / project_saved_replies "
                "link rows are counted, not listed: they have no timestamp "
                "and no independent removal (they go with their file, "
                "chat, or project). provider_keys are per-account since "
                "the 2026-12-04 scoping batch (owned rows are known, "
                "legacy rows unknown) and are never listed for removal "
                "here.",
                "A blob with a chat_generated_media_ownership row is never "
                "listed: it has a recorded owner and is no longer "
                "legacy-readable, even if its referencing chats are "
                "ownerless (e.g. after an adoption rollback).",
            ],
        }
    finally:
        conn.close()


def _delete_notebook_sources_for_file(conn: sqlite3.Connection,
                                      file_id: str) -> int:
    """Delete the NotebookSource rows backed by a removed file.

    ``kind="file"`` sources reference the file via ``ref == file_id``
    and ``kind="url"`` sources via ``file_id == file_id`` (the
    URL-ingested document). Kind-scoping makes the shared 12-hex id
    space a non-issue; ``kind="chat"`` / ``kind="note"`` rows are never
    touched on this leg. Deleting, not clearing: the row's whole
    retrievable content was the removed file (the Phase 1 follow-up
    precedent), and clearing is not even expressible for
    ``kind="file"`` (``ref`` IS the identifier); deleting also removes
    the summary-mode stale-text leak (stored ``summary_text`` is
    served without checking the file still exists).

    Scoping is deliberately ALL accounts, NOT the deleter's own rows:
    the operator CLI has no signed-in user ("operator" matches no
    source row — copying the HTTP ``user_id`` predicate would
    silently match nothing), and the operator already deletes rows
    other accounts can read (the file itself, its ProjectFile links).
    This is asymmetric with ``delete_chat``, which deliberately keeps
    other accounts' ``kind="chat"`` sources — do not "fix" it back.
    ``ProjectWebpage`` links on a deleted source cascade away
    (``source_id`` FK ``ON DELETE CASCADE``) because this connection
    runs with ``foreign_keys=ON``.
    """
    if not _has_table(conn, "notebook_sources"):
        raise QuarantineError(
            "cannot remove: database has no notebook_sources table; "
            "run against a database with the current schema"
        )
    cur = conn.execute(
        "DELETE FROM notebook_sources "
        "WHERE (kind = 'file' AND ref = ?) OR (kind = 'url' AND file_id = ?)",
        (file_id, file_id),
    )
    return cur.rowcount


def _delete_notebook_sources_for_chat(conn: sqlite3.Connection,
                                      chat_id: str) -> int:
    """Delete the NotebookSource rows backed by a removed chat.

    Same defect class, same function, same pattern as the file leg:
    ``kind="chat"`` sources reference the chat via ``ref == chat_id``
    and their whole retrievable content was the chat's messages.
    All accounts, for the same operator-CLI reason as the file leg
    (asymmetric with ``delete_chat``, which keeps other accounts'
    ``kind="chat"`` sources by design — see the file leg's comment).
    """
    if not _has_table(conn, "notebook_sources"):
        raise QuarantineError(
            "cannot remove: database has no notebook_sources table; "
            "run against a database with the current schema"
        )
    cur = conn.execute(
        "DELETE FROM notebook_sources WHERE kind = 'chat' AND ref = ?",
        (chat_id,),
    )
    return cur.rowcount


def _strip_file_id_from_messages(conn: sqlite3.Connection,
                                file_id: str) -> int:
    """Strip a removed file's id from every message's ``file_ids``.

    ``Message.file_ids`` is a comma-separated string with no FK, so
    deleting a file leaves the id dangling in surviving messages.
    Strip it from EVERY message, all accounts, in the same
    transaction as the file delete (the HTTP ``delete_owned_upload``
    path does the same strip — see ``files_routes.py`` — and the two
    implementations are deliberately duplicated, not shared: this
    module must stay stdlib-only, so it cannot import the app's
    async SQLAlchemy stack). The id is a pointer to the removed
    file, not the other account's content — the message text is
    untouched, only a dead pointer is removed; leaving it gives the
    other account a broken attachment button that 404s. That is
    consistent with ``ProjectFile``, whose FK cascade already deletes
    other accounts' links on file delete. Format: split on ",",
    drop exact matches of the 12-hex id (and drop empty fragments so
    a legacy "" or "a,,b" cannot leave "" ids behind), write back
    ",".join(kept) or NULL — preserving the NULL-empty invariant.
    Rows are matched with the delimiter-based
    ``instr(',' || file_ids || ',', ',' || :fid || ',') > 0``
    predicate (the ``rag_visibility.py`` precedent), never bare
    LIKE. Returns the count of ``Message`` rows whose ``file_ids``
    changed. ``ProjectFile`` needs no explicit delete: its FKs are
    both ``ON DELETE CASCADE`` and this connection runs with
    ``foreign_keys=ON``.
    """
    rows = conn.execute(
        "SELECT id, file_ids FROM messages WHERE file_ids IS NOT NULL "
        "AND instr(',' || file_ids || ',', ',' || ? || ',') > 0",
        (file_id,),
    ).fetchall()
    for message_id, file_ids in rows:
        kept = [part for part in (file_ids or "").split(",")
                if part and part != file_id]
        conn.execute(
            "UPDATE messages SET file_ids = ? WHERE id = ?",
            (",".join(kept) or None, message_id),
        )
    return len(rows)


def _clear_file_id_from_crawl_pages(conn: sqlite3.Connection,
                                    file_id: str) -> int:
    """Clear a removed file's id from every crawl page's ``file_id``.

    ``CrawlPage.file_id`` is a plain string with no FK, so deleting
    a file leaves the id dangling on its crawl pages. Clear it to
    ``""`` — the table's existing sentinel for "no indexed document"
    (``run_crawl`` stores ``file_id or ""`` and the column defaults
    to ``""``) — on EVERY page, all accounts, in the same transaction
    as the file delete (the HTTP ``delete_owned_upload`` path does
    the same clear — see ``files_routes.py`` — and the two
    implementations are deliberately duplicated, not shared: this
    module must stay stdlib-only, so it cannot import the app's
    async SQLAlchemy stack). The page row itself is crawl history
    (url/title/depth/job) and is kept; only the dead pointer is
    cleared. Match on ``file_id`` only, no user predicate: a
    ``file_id`` is written only at crawl creation to a
    freshly-created file owned by the crawler, so rows matching this
    id can only belong to the creating job. Returns the count of
    ``CrawlPage`` rows cleared. A database without the table (built
    before the crawl tables were registered — see the top-level
    ``crawl_job`` import in ``knowledge_routes.py``) clears nothing
    and returns 0 instead of failing the removal, following the
    ``_delete_notebook_sources_for_file`` ``_has_table`` precedent.
    """
    if not _has_table(conn, "crawl_pages"):
        return 0
    cur = conn.execute(
        "UPDATE crawl_pages SET file_id = '' WHERE file_id = ?",
        (file_id,),
    )
    return cur.rowcount


def _find_item(report: dict, category: str, row_id: str) -> dict | None:
    for item in report.get("items", []):
        if item.get("category") == category and item.get("row_id") == row_id:
            return item
    return None


def _ensure_audit_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS security_audit (
            id VARCHAR(32) PRIMARY KEY,
            run_id VARCHAR(32),
            user_id VARCHAR(64),
            action VARCHAR(128),
            summary TEXT,
            poc_reference TEXT,
            created_at DATETIME)"""
    )


def _insert_audit(conn: sqlite3.Connection, *, run_id: str, summary: str,
                  action: str = REMOVE_ACTION) -> None:
    conn.execute(
        "INSERT INTO security_audit "
        "(id, run_id, user_id, action, summary, poc_reference, created_at) "
        "VALUES (?, ?, ?, ?, ?, '', ?)",
        (_audit_id(), run_id, OPERATOR_USER_ID, action,
         summary[:2000], _now_sql()),
    )


def _validate_review_date_entry(entry) -> tuple[str, str, datetime]:
    """Validate one dates-file entry; returns (category, row_id, date)."""
    if not isinstance(entry, dict):
        raise QuarantineError(
            "invalid review-dates entry: each entry must be a JSON object"
        )
    category = entry.get("category")
    row_id = entry.get("row_id")
    if category not in REVIEW_DATE_CATEGORIES:
        raise QuarantineError(
            "invalid review-dates entry: category must be one of "
            f"{list(REVIEW_DATE_CATEGORIES)} (got {category!r}); "
            "operator review dates cover media_disk and uploads_disk "
            "disk files and orphan design_projects directories only"
        )
    if not isinstance(row_id, str) or not row_id:
        raise QuarantineError(
            "invalid review-dates entry: row_id must be a non-empty string"
        )
    effective = _parse_ts(entry.get("effective_created_at"))
    if effective is None:
        raise QuarantineError(
            "invalid review-dates entry: effective_created_at must be an "
            f"ISO-8601 timestamp (got {entry.get('effective_created_at')!r})"
        )
    return category, row_id, effective


def _read_review_dates_doc(path: Path) -> dict:
    """Read (or initialise) the raw operator review-dates document."""
    if not path.exists():
        return {"version": REVIEW_DATES_VERSION, "dates": []}
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError) as exc:
        raise QuarantineError(
            f"cannot read review-dates file {path}: {exc}"
        ) from exc
    if not isinstance(doc, dict) or doc.get("version") != REVIEW_DATES_VERSION \
            or not isinstance(doc.get("dates"), list):
        raise QuarantineError(
            f"invalid review-dates file {path}: expected a JSON object "
            f"with version {REVIEW_DATES_VERSION} and a dates list"
        )
    for entry in doc["dates"]:
        _validate_review_date_entry(entry)
    return doc


def _write_review_dates_doc(path: Path, doc: dict) -> None:
    """Write the dates document atomically (temp file + rename)."""
    text = json.dumps(doc, indent=2, sort_keys=True) + "\n"
    tmp = path.parent / f".{path.name}.tmp-{os.getpid()}"
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    except OSError as exc:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise QuarantineError(
            f"cannot write review-dates file {path}: {exc}"
        ) from exc


def load_review_dates(path: str | Path | None) -> dict:
    """Load an operator review-dates file.

    Returns a mapping ``(category, row_id) -> effective created_at``
    (aware UTC). ``None`` loads nothing. A missing file, malformed
    JSON, a wrong version, or any invalid entry is refused — the
    operator must fix the file, never silently run with half a
    record. A later entry for the same row wins (the file is
    append-ordered; ``set_review_date`` keeps one entry per row).
    """
    if path is None:
        return {}
    doc = _read_review_dates_doc(Path(path))
    dates: dict[tuple[str, str], datetime] = {}
    for entry in doc["dates"]:
        category, row_id, effective = _validate_review_date_entry(entry)
        dates[(category, row_id)] = effective
    return dates


def _write_audit_row(db_path: Path, *, run_id: str, action: str,
                     summary: str) -> None:
    """Write one operator audit row in its own transaction."""
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("BEGIN IMMEDIATE")
        try:
            _ensure_audit_table(conn)
            _insert_audit(conn, run_id=run_id, summary=summary, action=action)
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    finally:
        conn.close()


def set_review_date(db_path: str | Path, dates_path: str | Path, *,
                    category: str, row_id: str,
                    effective_created_at: str | datetime,
                    retention_days: int,
                    uploads_dir: str | Path | None = None,
                    designs_dir: str | Path | None = None,
                    note: str | None = None) -> dict:
    """Set an operator review date for a listed timestamp-less disk item.

    The date becomes the item's effective ``created_at`` for the
    normal retention clock. Audit-first: the ``security_audit``
    row (action ``legacy.quarantine.set_review_date``) is
    committed before the dates file is written, so a dates-file
    write failure is reported with the audit row present and no
    date takes effect. Re-setting overwrites the previous entry
    (each set writes a new audit row, so history is in the audit
    log). No ``--confirm``: setting a date is non-destructive —
    it only makes a row eligible for a later ``--confirm``ed
    removal. Refuses (changing nothing) for a category outside
    the covered set, a row not listed in a fresh review, a row
    that already has a creation timestamp, or a future/unparseable
    date. A ``design_projects`` row item already has a record
    clock and is refused; only the orphan-dir leg (no row, no
    clock) can take a date.
    """
    db_path = Path(db_path)
    dates_path = Path(dates_path)
    _refuse_live_db(db_path)
    if category not in REVIEW_DATE_CATEGORIES:
        raise QuarantineError(
            "operator review dates are supported only for "
            f"{list(REVIEW_DATE_CATEGORIES)} (got {category!r}); "
            "blobs have a prune path"
        )
    effective = _parse_ts(effective_created_at)
    if effective is None:
        raise QuarantineError(
            "effective_created_at must be an ISO-8601 timestamp "
            f"(got {effective_created_at!r})"
        )
    if effective > _now():
        raise QuarantineError(
            "effective_created_at must not be in the future; a future "
            "effective creation date can only be a typo and would only "
            "push the review date further out"
        )
    retention_days = _require_retention_days(retention_days)
    # Read the dates file first: a malformed file is refused before
    # any audit row is written.
    doc = _read_review_dates_doc(dates_path)
    # The row must be listed timestamp-less in a fresh review of
    # the live database (no operator dates applied — the record
    # state is what is checked).
    report = compute_review(
        db_path, retention_days=retention_days,
        uploads_dir=uploads_dir, designs_dir=designs_dir,
    )
    item = _find_item(report, category, row_id)
    if item is None:
        raise QuarantineError(
            f"row {category} {row_id} is not in the retention review; "
            "re-run the review and review the report before setting "
            "a review date"
        )
    if item.get("created_at") is not None:
        raise QuarantineError(
            f"row {category} {row_id} already has a creation timestamp "
            f"({item['created_at']}); operator review dates only fill "
            "a missing clock"
        )
    summary = (
        f"Legacy quarantine set review date: {category} {row_id} "
        f"({item['label']}); effective_created_at "
        f"{effective.isoformat()}, retention_days {retention_days}, "
        f"review_at "
        f"{(effective + timedelta(days=retention_days)).isoformat()}; "
        f"operator-set effective creation date for a disk file with "
        f"no record — the normal retention clock now applies."
    )
    if note:
        summary += f" Operator note: {note}"
    _write_audit_row(db_path, run_id=row_id,
                     action=SET_REVIEW_DATE_ACTION, summary=summary)
    doc["dates"] = [
        e for e in doc["dates"]
        if not (e.get("category") == category and e.get("row_id") == row_id)
    ]
    doc["dates"].append({
        "category": category,
        "row_id": row_id,
        "effective_created_at": effective.isoformat(),
        "set_at": _now().isoformat(),
        "note": note,
    })
    _write_review_dates_doc(dates_path, doc)
    return {
        "db_path": str(db_path),
        "review_dates_file": str(dates_path),
        "set": {
            "category": category,
            "row_id": row_id,
            "label": item["label"],
            "effective_created_at": effective.isoformat(),
            "created_at_source": "operator",
            "review_at": (
                effective + timedelta(days=retention_days)
            ).isoformat(),
            "retention_days": retention_days,
        },
        "set_at": _now().isoformat(),
        "audit_action": SET_REVIEW_DATE_ACTION,
        "note": note,
    }


def clear_review_date(db_path: str | Path, dates_path: str | Path, *,
                      category: str, row_id: str,
                      note: str | None = None) -> dict:
    """Clear an operator review date. Audit-first, as for setting.

    No review is computed: the file may already be gone, and
    clearing its date must still be possible. Refuses when no
    entry exists for the row. After clearing, the row is
    timestamp-less again (listed, never eligible).
    """
    db_path = Path(db_path)
    dates_path = Path(dates_path)
    _refuse_live_db(db_path)
    if category not in REVIEW_DATE_CATEGORIES:
        raise QuarantineError(
            "operator review dates are supported only for "
            f"{list(REVIEW_DATE_CATEGORIES)} (got {category!r})"
        )
    doc = _read_review_dates_doc(dates_path)
    kept = [
        e for e in doc["dates"]
        if not (e.get("category") == category and e.get("row_id") == row_id)
    ]
    if len(kept) == len(doc["dates"]):
        raise QuarantineError(
            f"no operator review date is set for {category} {row_id}; "
            "nothing to clear"
        )
    summary = (
        f"Legacy quarantine clear review date: {category} {row_id}; "
        f"the operator-set effective creation date was removed — "
        f"the row is timestamp-less again (listed, never eligible)."
    )
    if note:
        summary += f" Operator note: {note}"
    _write_audit_row(db_path, run_id=row_id,
                     action=CLEAR_REVIEW_DATE_ACTION, summary=summary)
    doc["dates"] = kept
    _write_review_dates_doc(dates_path, doc)
    return {
        "db_path": str(db_path),
        "review_dates_file": str(dates_path),
        "cleared": {"category": category, "row_id": row_id},
        "cleared_at": _now().isoformat(),
        "audit_action": CLEAR_REVIEW_DATE_ACTION,
        "note": note,
    }


def _resolve_inside(base: Path, stored_path: str) -> Path | None:
    """Resolve ``stored_path`` inside ``base``; None when it escapes."""
    candidate = Path(stored_path)
    if not candidate.is_absolute():
        candidate = base / candidate
    try:
        resolved = candidate.resolve()
        resolved.relative_to(base.resolve())
    except (ValueError, OSError):
        return None
    return resolved


def _resolve_design_target(designs: Path | None, row_id: str) -> Path:
    """Resolve and validate a design directory target, both legs.

    Shared by the row leg and the orphan-dir leg of ``remove_row``:
    the id must match the design id pattern, a designs directory is
    required, and the target must be a real directory — never a
    symlink, a file, or the designs root itself. The symlink/file
    checks run on the UNRESOLVED ``designs/row_id`` path: checking
    the resolved target instead can never see a symlink (resolution
    removes it), so a symlink to a sibling directory used to pass
    the check and delete the sibling's tree (probe
    ``/tmp/probe_design_symlink.py``, 2026-12-04, SG-0094/SG-0147).
    A missing target is returned, not refused: a row whose directory
    is already missing still succeeds (the missing-bytes precedent)
    — the caller records the path and reports ``disk_removed`` True.
    The orphan leg refuses a missing target itself (there is no row
    delete to justify succeeding); see ``remove_row``.
    """
    if not _DESIGN_PROJECT_ID_RE.fullmatch(row_id):
        raise QuarantineError(
            f"refusing to remove: design project id {row_id!r} fails "
            "the design id pattern; remove it by hand instead"
        )
    if designs is None:
        # Without a designs directory the operator cannot prove
        # the row has no disk directory: a directory could exist
        # and be left orphaned by a row-only delete. Re-review
        # with --designs-dir so the disk state can be checked.
        raise QuarantineError(
            "refusing to remove a design directory without --designs-dir "
            "(must match the reviewed report)"
        )
    raw = designs / row_id
    if raw.is_symlink():
        raise QuarantineError(
            "refusing to remove: design path is a symlink; "
            "remove it by hand instead"
        )
    if raw.exists() and not raw.is_dir():
        raise QuarantineError(
            "refusing to remove: design path exists but is not a "
            "directory; remove it by hand instead"
        )
    target = _resolve_inside(designs, row_id)
    if target is None or target == designs.resolve():
        raise QuarantineError(
            "refusing to remove: design directory resolves outside "
            "--designs-dir; remove it by hand instead"
        )
    return target


def remove_row(db_path: str | Path, report: dict, *, category: str, row_id: str,
               retention_days: int, confirm: bool = False,
               uploads_dir: str | Path | None = None,
               designs_dir: str | Path | None = None,
               note: str | None = None,
               review_dates: dict | None = None) -> dict:
    """Remove exactly one reviewed, eligible row.

    Refuses (changing nothing) without ``confirm``, without a review
    report, when ``--retention-days`` differs from the report's, when
    the row is not in the report or was not eligible there, when the
    recomputed review no longer lists it as eligible, or when the row
    is not removable by this action. Otherwise one transaction:
    audit row first, then the delete, then one commit; disk unlinking
    after the commit, reported in the result. Removing an
    ``uploaded_files`` row also deletes the ``NotebookSource`` rows
    backed by it (``kind="file"`` via ``ref``, ``kind="url"`` via
    ``file_id``), strips the file's id from every message's
    ``file_ids`` (all accounts, reported as ``messages_updated`` —
    see ``_strip_file_id_from_messages``) and clears the file's id
    from every crawl page's ``file_id`` (reported as
    ``crawl_pages_cleared`` — see ``_clear_file_id_from_crawl_pages``).
    It does NOT delete the file's Chroma chunks: this tool imports
    stdlib only and cannot reach the vector store (no app import, no
    ``chromadb``, no ``CHROMA_DB_PATH``), and shelling out to the app
    venv would couple the operator tool to the deployment layout and
    could fail a removal — so the asymmetry is recorded explicitly
    instead of hidden. The result reports ``chunks_removed: False``
    with a ``chunks_note`` naming the sweep
    (``scripts/prune_orphan_chunks.py --db <database> --confirm``),
    which deletes chunks whose ``file_id`` matches no
    ``uploaded_files`` row; the same note applies to an
    ``uploads_disk`` removal, whose row-less bytes may carry chunks
    indexed under a row deleted out-of-band. The HTTP owner delete
    is the asymmetric opposite: it deletes chunks inline and fails
    closed with 503 when the store is down (see ``files_routes``).
    Removing a ``chats`` row
    also deletes its ``kind="chat"`` sources — all accounts, in the
    same transaction (see ``_delete_notebook_sources_for_file``); the
    count is reported as ``notebook_sources_removed``. Removing a
    ``design_projects`` row deletes the ownerless row and, after the
    commit, removes its ``designs/<project_id>/`` directory with
    ``shutil.rmtree`` — only when the directory resolves inside the
    review's ``--designs-dir``, is a real directory, and the id
    matches the design id pattern; a row whose directory is already
    missing still succeeds, with ``disk_removed`` True and the path
    reported (the missing-bytes precedent). Removing an orphan
    ``design_projects`` directory (no row; eligible only through an
    operator-set review date) removes the whole dir tree the same
    way, with no DB delete — the audit row is the record, as for
    ``media_disk`` / ``uploads_disk`` — and refuses a target that
    vanished after the fresh recompute, since there is no row delete
    to justify succeeding. No ``NotebookSource`` /
    ``Message`` / ``ProjectFile`` cleanup applies to designs: no
    reference to a design project exists anywhere.
    ``review_dates`` (from ``--review-dates``) supplies operator-set
    effective ``created_at`` values to the fresh recompute; removal
    refuses when the reviewed report applied dates but none were
    given, and when the reviewed operator date differs from the
    fresh one.
    """
    db_path = Path(db_path)
    _refuse_live_db(db_path)
    if not confirm:
        raise QuarantineError(
            "refusing to remove without --confirm (explicit operator action)"
        )
    if not isinstance(report, dict) or not report.get("review"):
        raise QuarantineError("removal requires a retention review report (review: true)")
    retention_days = _require_retention_days(retention_days)
    if report.get("retention_days") != retention_days:
        raise QuarantineError(
            "retention_days does not match the reviewed report; "
            "re-run the review with the same retention period"
        )
    if category not in REMOVABLE_CATEGORIES:
        raise QuarantineError(
            f"category {category!r} is not removable by this action; "
            "see the review item's reason"
        )
    reviewed = _find_item(report, category, row_id)
    if reviewed is None:
        raise QuarantineError(
            f"row {category} {row_id} is not in the reviewed report; "
            "re-run the review and review the new report before removing"
        )
    if not reviewed.get("eligible") or not reviewed.get("removable"):
        raise QuarantineError(
            f"row {category} {row_id} was not eligible for removal in the "
            "reviewed report"
        )
    # A report computed with operator-set review dates can only be
    # removed with the same dates file: without it the fresh
    # recompute below would (correctly) find the row ineligible,
    # but the refusal should name the missing file, not just the
    # eligibility.
    if report.get("review_dates_applied") and not review_dates:
        raise QuarantineError(
            "the reviewed report applied operator-set review dates; "
            "re-run remove with the same --review-dates file"
        )
    # The report's disk state must match: a removal that touches disk
    # requires the same uploads directory the review was computed with.
    report_uploads = (
        Path(report["uploads_dir"]).resolve() if report.get("uploads_dir") else None
    )
    given_uploads = Path(uploads_dir).resolve() if uploads_dir else None
    if report_uploads is not None and given_uploads is not None \
            and report_uploads != given_uploads:
        raise QuarantineError(
            "uploads_dir does not match the reviewed report; "
            "re-run the review with the same uploads directory"
        )
    uploads = given_uploads if given_uploads is not None else report_uploads
    # The report's disk state must match for designs too: a removal
    # that touches a design directory requires the same designs
    # directory the review was computed with.
    report_designs = (
        Path(report["designs_dir"]).resolve() if report.get("designs_dir") else None
    )
    given_designs = Path(designs_dir).resolve() if designs_dir else None
    if report_designs is not None and given_designs is not None \
            and report_designs != given_designs:
        raise QuarantineError(
            "designs_dir does not match the reviewed report; "
            "re-run the review with the same designs directory"
        )
    designs = given_designs if given_designs is not None else report_designs
    fresh = compute_review(
        db_path, retention_days=retention_days,
        uploads_dir=uploads,
        designs_dir=designs,
        review_dates=review_dates,
    )
    current = _find_item(fresh, category, row_id)
    if current is None or not current.get("eligible") \
            or not current.get("removable"):
        raise QuarantineError(
            f"row {category} {row_id} is no longer listed as eligible; "
            "re-run the review and review the new report before removing"
        )
    # An operator-set date is mutable outside the database: if the
    # dates file was edited (or the date cleared) between the
    # review and this removal, the fresh clock differs from the
    # reviewed one, and the reviewed report no longer describes
    # what is being removed — refuse and re-review. (For record
    # timestamps the clock cannot change without the row changing,
    # which the recompute above already refuses.)
    if reviewed.get("created_at_source") == "operator" \
            and current.get("created_at") != reviewed.get("created_at"):
        raise QuarantineError(
            f"operator-set review date for {category} {row_id} changed "
            "since the review; re-run the review and review the new "
            "report before removing"
        )

    # Pre-transaction disk check: a row with stored bytes that cannot be
    # resolved inside the review's uploads directory is refused rather
    # than left half-removed.
    disk_targets: list[Path] = []
    disk_dir_targets: list[Path] = []
    # Set by the design_projects branch below: True when a row was
    # re-read for the id (row leg — DELETE it), False for an orphan
    # dir (no DB delete; the audit row is the record).
    design_has_row = False
    if category == "uploaded_files":
        # Re-read the stored path from the live database (the review's
        # detail is descriptive, not authoritative).
        conn = sqlite3.connect(str(db_path))
        try:
            row = conn.execute(
                "SELECT stored_path FROM uploaded_files WHERE id = ?", (row_id,)
            ).fetchone()
        finally:
            conn.close()
        stored_path = row[0] if row else None
        if stored_path:
            if uploads is None:
                raise QuarantineError(
                    "refusing to remove a file with stored bytes without "
                    "--uploads-dir (must match the reviewed report)"
                )
            target = _resolve_inside(uploads, stored_path)
            if target is None:
                raise QuarantineError(
                    "refusing to remove: stored bytes resolve outside "
                    "--uploads-dir; unlink them by hand instead"
                )
            disk_targets = [target]
    elif category == "uploads_disk":
        # A row-less file has no DB row: the audit row written
        # below is the record (the media_disk precedent). No
        # NotebookSource / Message / CrawlPage cleanup applies:
        # the file has no id, and file_ids / ref / file_id hold
        # ids, not paths. The row id is the file's uploads-relative
        # path (a bare filename for a top-level file); a "/" in it
        # can never come from enumeration, so refuse it rather
        # than resolve a hand-crafted path. The target is the
        # UNRESOLVED uploads/row_id path: for a symlink the
        # unlink below removes the link itself, never its target
        # (the _resolve_inside check refuses a link escaping the
        # uploads dir first).
        if uploads is None:
            raise QuarantineError(
                "refusing to remove an uploads_disk item without --uploads-dir "
                "(must match the reviewed report)"
            )
        if "/" in row_id or row_id in ("", ".", ".."):
            raise QuarantineError(
                f"refusing to remove: uploads row id {row_id!r} is not "
                "a top-level file name; remove it by hand instead"
            )
        target = uploads / row_id
        if _resolve_inside(uploads, row_id) is None or not target.is_file():
            raise QuarantineError(
                f"uploads item {row_id} no longer exists under --uploads-dir"
            )
        disk_targets = [target]
    elif category == "media_disk":
        if uploads is None:
            raise QuarantineError(
                "refusing to remove a media_disk item without --uploads-dir "
                "(must match the reviewed report)"
            )
        sidecar = uploads / row_id
        if _resolve_inside(uploads, row_id) is None or not sidecar.is_file():
            raise QuarantineError(
                f"media item {row_id} no longer exists under --uploads-dir"
            )
        disk_targets = [sidecar]
        disk_targets.extend(
            p for p in (uploads / "media").iterdir()
            if p.is_file() and p.stem == sidecar.stem and p.suffix != ".json"
        )
        # Deduplicate, preserving order: for bytes with no sidecar
        # the byte file itself is both the "sidecar" above and a
        # same-stem byte, so it would otherwise be reported (and
        # unlinked) twice. The unlink loop is guarded by exists()
        # either way; the report must list each path once.
        disk_targets = list(dict.fromkeys(disk_targets))
    elif category == "design_projects":
        # Re-read the row from the live database (the review's detail
        # is descriptive, not authoritative). A row present here means
        # the row leg governs: the fresh recompute above already
        # re-listed the id as the row leg (with its record clock) if a
        # row appeared since the review — an owned row unlists the id
        # entirely (a claim), and an ownerless row flips the item to
        # the row leg, whose operator-date guard above refused this
        # stale report, so reaching here with a row means the report
        # was computed against the row leg. A row absent here means
        # the orphan-dir leg: the directory itself is the content,
        # there is no DB delete, and the audit row below is the
        # record (the media_disk / uploads_disk precedent).
        conn = sqlite3.connect(str(db_path))
        try:
            row = conn.execute(
                "SELECT owner_id FROM design_projects WHERE project_id = ?",
                (row_id,),
            ).fetchone()
        finally:
            conn.close()
        if row is not None and row[0] is not None:
            raise QuarantineError(
                f"design row {row_id} was claimed since the review; "
                "re-run the review and review the new report before removing"
            )
        design_has_row = row is not None
        target = _resolve_design_target(designs, row_id)
        if not design_has_row:
            # Orphan dir: the directory is the whole content, so a
            # target that vanished after the fresh recompute is
            # refused here — unlike the row leg, there is no row
            # delete to justify succeeding (the missing-bytes
            # precedent does not apply with nothing to delete).
            if not target.exists():
                raise QuarantineError(
                    f"design directory {row_id} no longer exists under "
                    "--designs-dir; re-run the review and review the new "
                    "report before removing"
                )
        # The target is recorded even when it does not exist: a row
        # whose directory is already missing still succeeds, with
        # disk_removed True and the path reported (the missing-bytes
        # precedent — the disk target was identified, there was
        # simply nothing left to remove).
        disk_dir_targets = [target]

    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("BEGIN IMMEDIATE")
        try:
            _ensure_audit_table(conn)
            summary = (
                f"Legacy quarantine removal: {category} {row_id} "
                f"({current['label']}); created_at {current['created_at']}, "
                f"retention_days {retention_days}, "
                f"review_at {current['review_at']}; removed by explicit "
                f"per-row operator action after the retention period. "
                f"Recovery is the pre-run backup (no rollback for removal)."
            )
            if note:
                summary += f" Operator note: {note}"
            _insert_audit(conn, run_id=row_id, summary=summary)
            messages_removed = 0
            messages_updated = 0
            notebook_sources_removed = 0
            crawl_pages_cleared = 0
            if category == "uploaded_files":
                cur = conn.execute(
                    "DELETE FROM uploaded_files WHERE id = ? AND owner_id IS NULL",
                    (row_id,),
                )
                if cur.rowcount != 1:
                    raise QuarantineError(
                        f"row changed during removal: {category} {row_id}"
                    )
                notebook_sources_removed = _delete_notebook_sources_for_file(
                    conn, row_id
                )
                messages_updated = _strip_file_id_from_messages(conn, row_id)
                crawl_pages_cleared = _clear_file_id_from_crawl_pages(
                    conn, row_id)
            elif category == "chats":
                messages_removed = conn.execute(
                    "SELECT COUNT(*) FROM messages WHERE chat_id = ?", (row_id,)
                ).fetchone()[0]
                cur = conn.execute(
                    "DELETE FROM chats WHERE id = ? AND owner_id IS NULL",
                    (row_id,),
                )
                if cur.rowcount != 1:
                    raise QuarantineError(
                        f"row changed during removal: {category} {row_id}"
                    )
                notebook_sources_removed = _delete_notebook_sources_for_chat(
                    conn, row_id
                )
            elif category == "design_projects":
                if design_has_row:
                    cur = conn.execute(
                        "DELETE FROM design_projects WHERE project_id = ? "
                        "AND owner_id IS NULL",
                        (row_id,),
                    )
                    if cur.rowcount != 1:
                        raise QuarantineError(
                            f"row changed during removal: {category} {row_id}"
                        )
                # else: orphan dir — no DB row to delete; the audit
                # row is the record (the media_disk / uploads_disk
                # precedent). No NotebookSource / Message / ProjectFile
                # cleanup: no reference to a design project exists
                # anywhere (no FK, no loose id column, no
                # NotebookSource kind for designs, no RAG/Chroma/
                # export pointer).
            # media_disk, uploads_disk, and orphan design_projects
            # dirs have no DB row: the audit row is the record.
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    finally:
        conn.close()

    disk_removed: bool | str = "none"
    disk_error: str | None = None
    if disk_targets or disk_dir_targets:
        disk_removed = True
        for target in disk_targets:
            try:
                if target.exists():
                    target.unlink()
            except OSError as exc:
                disk_removed = False
                disk_error = str(exc)
        for target in disk_dir_targets:
            try:
                if target.exists():
                    # The pre-transaction check already refused a
                    # symlink, a file, and the designs/ root itself;
                    # rmtree raises on a symlink if one appears
                    # between the check and here, and that failure
                    # is reported honestly instead of silently.
                    shutil.rmtree(target)
            except OSError as exc:
                disk_removed = False
                disk_error = str(exc)
    # Chroma chunks (SG-0094/SG-0147, 2026-12-04): this tool cannot
    # reach the vector store (stdlib-only), so a file removal leaves
    # its chunks behind; the result says so and names the sweep
    # instead of pretending otherwise. Other categories have no
    # chunks, so both keys stay None there.
    chunks_removed: bool | None = None
    chunks_note: str | None = None
    if category in ("uploaded_files", "uploads_disk"):
        chunks_removed = False
        chunks_note = (
            "Chroma chunks for this file are NOT deleted by this tool "
            "(stdlib-only; it cannot reach the vector store) — run "
            "scripts/prune_orphan_chunks.py --db <database> --confirm "
            "to remove chunks whose file_id matches no uploaded_files row."
        )
    return {
        "db_path": str(db_path),
        "removed": {
            "category": category,
            "row_id": row_id,
            "label": current["label"],
            "created_at": current["created_at"],
            "created_at_source": current.get("created_at_source", "record"),
            "review_at": current["review_at"],
            "retention_days": retention_days,
        },
        "messages_removed": messages_removed,
        "messages_updated": messages_updated,
        "notebook_sources_removed": notebook_sources_removed,
        "crawl_pages_cleared": crawl_pages_cleared,
        "chunks_removed": chunks_removed,
        "chunks_note": chunks_note,
        "disk_removed": disk_removed,
        "disk_paths": [str(p) for p in disk_targets + disk_dir_targets],
        "disk_error": disk_error,
        "removed_at": _now().isoformat(),
        "audit_action": REMOVE_ACTION,
        "note": note,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Legacy ownership Phase 4: quarantine (retention review), not deletion."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    review = sub.add_parser("review", help="read-only retention review of unknown rows")
    review.add_argument("db", help="path to the SQLite database file (opened read-only)")
    review.add_argument("--retention-days", type=int, required=True,
                        help="operator-set retention period in days (required, no default)")
    review.add_argument("--uploads-dir", default=None,
                        help="uploads directory (for media_disk and disk state)")
    review.add_argument("--designs-dir", default=None,
                        help="designs directory (for disk dirs with no row)")
    review.add_argument("--review-dates", default=None,
                        help="operator review-dates JSON file (operator-set "
                             "effective created_at for timestamp-less media_disk, "
                             "uploads_disk, and orphan design_projects items)")
    review.add_argument("--output", default=None, help="write JSON report to this file")

    remove = sub.add_parser("remove", help="remove exactly one reviewed, eligible row")
    remove.add_argument("db", help="path to the SQLite database file")
    remove.add_argument("--report", required=True,
                        help="retention review JSON report to remove from")
    remove.add_argument("--retention-days", type=int, required=True,
                        help="must equal the reviewed report's retention_days")
    remove.add_argument("--category", required=True,
                        help="category of the row to remove")
    remove.add_argument("--row-id", required=True,
                        help="row id of the row to remove")
    remove.add_argument("--confirm", action="store_true",
                        help="explicit operator confirmation; without it removal is refused")
    remove.add_argument("--uploads-dir", default=None,
                        help="uploads directory (must match the reviewed report when disk is touched)")
    remove.add_argument("--designs-dir", default=None,
                        help="designs directory (must match the reviewed report when a design directory is touched)")
    remove.add_argument("--note", default=None,
                        help="operator note recorded in the audit row")
    remove.add_argument("--review-dates", default=None,
                        help="operator review-dates JSON file (must be the "
                             "same file the reviewed report was computed with)")
    remove.add_argument("--output", default=None, help="write removal result JSON to this file")

    set_date = sub.add_parser(
        "set-review-date",
        help="set an operator review date (effective created_at) for a listed "
             "timestamp-less media_disk, uploads_disk, or orphan "
             "design_projects item")
    set_date.add_argument("db", help="path to the SQLite database file")
    set_date.add_argument("--review-dates", required=True,
                          help="operator review-dates JSON file to record the date in")
    set_date.add_argument("--category", required=True,
                          help="category of the row (media_disk, uploads_disk, "
                               "or design_projects for an orphan dir)")
    set_date.add_argument("--row-id", required=True,
                          help="row id of the listed disk item")
    set_date.add_argument("--effective-created-at", required=True,
                          help="effective creation date, ISO-8601, not in the future")
    set_date.add_argument("--retention-days", type=int, required=True,
                          help="retention period in days, to compute the review "
                               "that proves the row is listed (required, no default)")
    set_date.add_argument("--uploads-dir", default=None,
                          help="uploads directory (must match the review)")
    set_date.add_argument("--designs-dir", default=None,
                          help="designs directory (must match the review)")
    set_date.add_argument("--note", default=None,
                          help="operator note recorded in the audit row and the dates file")
    set_date.add_argument("--output", default=None, help="write result JSON to this file")

    clear_date = sub.add_parser(
        "clear-review-date",
        help="clear an operator review date for a media_disk, uploads_disk, "
             "or orphan design_projects item")
    clear_date.add_argument("db", help="path to the SQLite database file")
    clear_date.add_argument("--review-dates", required=True,
                            help="operator review-dates JSON file to clear the date from")
    clear_date.add_argument("--category", required=True,
                            help="category of the row (media_disk, uploads_disk, "
                                 "or design_projects for an orphan dir)")
    clear_date.add_argument("--row-id", required=True,
                            help="row id of the disk item")
    clear_date.add_argument("--note", default=None,
                            help="operator note recorded in the audit row")
    clear_date.add_argument("--output", default=None, help="write result JSON to this file")

    args = parser.parse_args(argv)
    try:
        if args.command == "review":
            report = compute_review(
                args.db, retention_days=args.retention_days,
                uploads_dir=args.uploads_dir, designs_dir=args.designs_dir,
                review_dates=load_review_dates(args.review_dates),
            )
            text = json.dumps(report, indent=2, sort_keys=True)
            if args.output:
                Path(args.output).write_text(text + "\n", encoding="utf-8")
            print(text)
        elif args.command == "set-review-date":
            result = set_review_date(
                args.db, args.review_dates, category=args.category,
                row_id=args.row_id,
                effective_created_at=args.effective_created_at,
                retention_days=args.retention_days,
                uploads_dir=args.uploads_dir, designs_dir=args.designs_dir,
                note=args.note,
            )
            text = json.dumps(result, indent=2, sort_keys=True)
            if args.output:
                Path(args.output).write_text(text + "\n", encoding="utf-8")
            print(text)
        elif args.command == "clear-review-date":
            result = clear_review_date(
                args.db, args.review_dates, category=args.category,
                row_id=args.row_id, note=args.note,
            )
            text = json.dumps(result, indent=2, sort_keys=True)
            if args.output:
                Path(args.output).write_text(text + "\n", encoding="utf-8")
            print(text)
        else:
            report = json.loads(Path(args.report).read_text(encoding="utf-8"))
            result = remove_row(
                args.db, report, category=args.category, row_id=args.row_id,
                retention_days=args.retention_days, confirm=args.confirm,
                uploads_dir=args.uploads_dir, designs_dir=args.designs_dir,
                note=args.note,
                review_dates=load_review_dates(args.review_dates),
            )
            text = json.dumps(result, indent=2, sort_keys=True)
            if args.output:
                Path(args.output).write_text(text + "\n", encoding="utf-8")
            print(text)
    except (QuarantineError, FileNotFoundError, ValueError, OSError) as exc:
        print(f"legacy_quarantine: refused: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
