"""Read-only legacy ownership inventory for Sangam.

Provenance inventory for the ownership/retention migration plan
(RESUME.md priority 2; SG-0094 / SG-0147). This module **never writes**:
it opens the SQLite database with a read-only URI, runs SELECTs only,
and never creates, alters, or deletes a row, a file, or a table. It also
never touches the production database — callers pass an explicit path
(the fixture tests use a tmp_path SQLite file and prove the file hash
is unchanged by a run).

Provenance classes, per record:
- ``known`` — a direct owner column on the row is non-NULL.
- ``inferable`` — no direct owner, but a foreign-key chain reaches an
  owned project or chat (e.g. a legacy ``uploaded_files`` row linked to
  an owned project via ``project_files``, or a message in a chat whose
  owner or project owner is known).
- ``unknown`` — no direct owner and no inferable link, or the record is
  unreferenced entirely (e.g. an unreferenced ``chat_generated_media``
  blob, which also has no timestamp column, so it cannot even be dated).

Legacy rule (the pattern everywhere in the codebase): ``owner_id IS
NULL`` means legacy / installation scope, readable by any authenticated
account — see ``Chat.visible_to`` and ``UploadedFile.visible_to`` in
``models.py``, and ``DesignProject.visible_to``. New writes set an
owner; no historic row is rewritten by a read.

Categories inventoried (all from the Dec 3 audits):
- ``uploaded_files`` — legacy original files, including URL-ingested
  placeholders (``stored_path == ""``) and rows whose disk file is gone.
- ``chat_attachments`` — ``Message.file_ids`` references to uploads.
- ``chat_generated_media`` — DB blobs; worst gap, no owner, no
  timestamp, no chat column — only the ``chat_media_references`` link.
- ``media_disk`` — ``uploads/media/`` sidecar JSON files (owner optional)
  and media bytes with no sidecar / sidecars with no bytes.
- ``uploads_disk`` — top-level ``uploads/`` files with no
  ``uploaded_files`` row at all (2026-12-04, SG-0094/SG-0147,
  plain-uploads listing gap): orphaned upload bytes, files whose
  row was deleted out-of-band, hand-copied files. Every one is
  unknown provenance by construction — no row, no owner, no
  chain — so ``known`` and ``inferable`` are always 0. A file
  whose resolved path matches any row's ``stored_path``
  (absolute as-is, relative resolved against the uploads dir)
  is that row's bytes and is never counted here, whether the
  row is owned, legacy, or inferable. Subdirectories are never
  enumerated: ``media/`` belongs to ``media_disk`` and
  ``design-systems/`` files are design-system contracts under
  their own CRUD.
- ``design_projects`` — ownership rows plus on-disk ``designs/`` dirs
  with no row at all.
- ``chats`` / ``messages`` — ownerless chats and the messages in them.
- ``project_links`` — ``project_files`` / ``project_documents`` /
  ``project_saved_replies`` link rows.
- ``provider_keys`` — per-account since the 2026-12-04 scoping batch
  (``user_id`` nullable, PK ``(provider_id, user_id)``); owned rows
  are ``known``, ``user_id`` NULL rows are legacy ``unknown`` and are
  never resolved. Legacy keys are NOT listed for removal in
  quarantine (unchanged policy).

Saved memories live in ChromaDB (``conversation_memories`` collection),
not in this SQLite database, so they are out of scope here and are
called out in the migration plan instead.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from pathlib import Path

PROVENANCE_CLASSES = ("known", "inferable", "unknown")

# Tables the inventory reads. A missing table is not an error: the
# category is reported with total 0 and a note, so the inventory also
# works on older databases that predate a table.
TABLES = (
    "uploaded_files",
    "chats",
    "messages",
    "chat_generated_media",
    "chat_media_references",
    "design_projects",
    "projects",
    "project_files",
    "project_documents",
    "project_saved_replies",
    "provider_keys",
)


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    try:
        rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    except sqlite3.Error:
        return set()
    return {row[1] for row in rows}


def _has_table(conn: sqlite3.Connection, table: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).fetchone()
    return row is not None


def _count(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> int:
    row = conn.execute(sql, params).fetchone()
    return int(row[0]) if row and row[0] is not None else 0


def _category(total: int, known: int, inferable: int, unknown: int, **extra) -> dict:
    return {
        "total": total,
        "known": known,
        "inferable": inferable,
        "unknown": unknown,
        "legacy_total": inferable + unknown,
        **extra,
    }


def _inventory_uploaded_files(conn: sqlite3.Connection, uploads_dir: Path | None) -> dict:
    if not _has_table(conn, "uploaded_files"):
        return _category(0, 0, 0, 0, notes=["table uploaded_files absent"])
    total = _count(conn, "SELECT COUNT(*) FROM uploaded_files")
    known = _count(conn, "SELECT COUNT(*) FROM uploaded_files WHERE owner_id IS NOT NULL")
    inferable = 0
    if _has_table(conn, "project_files") and _has_table(conn, "projects"):
        inferable = _count(
            conn,
            """SELECT COUNT(*) FROM uploaded_files uf
               WHERE uf.owner_id IS NULL AND EXISTS (
                   SELECT 1 FROM project_files pf
                   JOIN projects p ON p.id = pf.project_id
                   WHERE pf.file_id = uf.id AND p.user_id IS NOT NULL)""",
        )
    unknown = total - known - inferable
    placeholders = _count(
        conn,
        "SELECT COUNT(*) FROM uploaded_files WHERE stored_path IS NULL OR stored_path = ''",
    )
    deletion_pending = 0
    if "deletion_pending" in _columns(conn, "uploaded_files"):
        deletion_pending = _count(
            conn, "SELECT COUNT(*) FROM uploaded_files WHERE deletion_pending"
        )
    missing_disk = None
    if uploads_dir is not None:
        missing_disk = 0
        for (stored_path,) in conn.execute(
            "SELECT stored_path FROM uploaded_files "
            "WHERE stored_path IS NOT NULL AND stored_path != ''"
        ).fetchall():
            if not Path(stored_path).exists():
                missing_disk += 1
    result = _category(
        total,
        known,
        inferable,
        unknown,
        placeholders_stored_path_empty=placeholders,
        deletion_pending=deletion_pending,
    )
    if missing_disk is not None:
        result["missing_disk_files"] = missing_disk
    return result


def _inventory_chats(conn: sqlite3.Connection) -> dict:
    if not _has_table(conn, "chats"):
        return _category(0, 0, 0, 0, notes=["table chats absent"])
    total = _count(conn, "SELECT COUNT(*) FROM chats")
    known = _count(conn, "SELECT COUNT(*) FROM chats WHERE owner_id IS NOT NULL")
    inferable = 0
    if _has_table(conn, "projects"):
        inferable = _count(
            conn,
            """SELECT COUNT(*) FROM chats c
               WHERE c.owner_id IS NULL AND c.project_id IS NOT NULL AND EXISTS (
                   SELECT 1 FROM projects p
                   WHERE p.id = c.project_id AND p.user_id IS NOT NULL)""",
        )
    return _category(total, known, inferable, total - known - inferable)


def _inventory_messages(conn: sqlite3.Connection) -> dict:
    if not _has_table(conn, "messages") or not _has_table(conn, "chats"):
        return _category(0, 0, 0, 0, notes=["table messages or chats absent"])
    total = _count(conn, "SELECT COUNT(*) FROM messages")
    known = _count(
        conn,
        """SELECT COUNT(*) FROM messages m
           JOIN chats c ON c.id = m.chat_id
           WHERE c.owner_id IS NOT NULL""",
    )
    inferable = 0
    if _has_table(conn, "projects"):
        inferable = _count(
            conn,
            """SELECT COUNT(*) FROM messages m
               JOIN chats c ON c.id = m.chat_id
               WHERE c.owner_id IS NULL AND c.project_id IS NOT NULL AND EXISTS (
                   SELECT 1 FROM projects p
                   WHERE p.id = c.project_id AND p.user_id IS NOT NULL)""",
        )
    return _category(total, known, inferable, total - known - inferable)


def _inventory_chat_attachments(conn: sqlite3.Connection) -> dict:
    """Distinct ``Message.file_ids`` references, classified by the file."""
    if not _has_table(conn, "messages"):
        return _category(0, 0, 0, 0, notes=["table messages absent"])
    referenced: set[str] = set()
    for (file_ids,) in conn.execute(
        "SELECT file_ids FROM messages WHERE file_ids IS NOT NULL AND file_ids != ''"
    ).fetchall():
        referenced.update(part.strip() for part in file_ids.split(",") if part.strip())
    if not referenced:
        return _category(0, 0, 0, 0)
    known = inferable = unknown = 0
    if not _has_table(conn, "uploaded_files"):
        return _category(len(referenced), 0, 0, len(referenced),
                         notes=["table uploaded_files absent; all references unresolvable"])
    placeholders = ",".join("?" * len(referenced))
    owners = {
        row[0]: row[1]
        for row in conn.execute(
            f"SELECT id, owner_id FROM uploaded_files WHERE id IN ({placeholders})",
            tuple(sorted(referenced)),
        ).fetchall()
    }
    for file_id in sorted(referenced):
        if file_id not in owners:
            unknown += 1
        elif owners[file_id] is not None:
            known += 1
        elif _has_table(conn, "project_files") and _has_table(conn, "projects") and _count(
            conn,
            """SELECT COUNT(*) FROM project_files pf
               JOIN projects p ON p.id = pf.project_id
               WHERE pf.file_id = ? AND p.user_id IS NOT NULL""",
            (file_id,),
        ):
            inferable += 1
        else:
            unknown += 1
    return _category(len(referenced), known, inferable, unknown)


def _inventory_generated_media(conn: sqlite3.Connection) -> dict:
    if not _has_table(conn, "chat_generated_media"):
        return _category(0, 0, 0, 0, notes=["table chat_generated_media absent"])
    total = _count(conn, "SELECT COUNT(*) FROM chat_generated_media")
    unreferenced = total
    ambiguous = 0
    known = inferable = unknown = 0
    if _has_table(conn, "chat_media_references") and _has_table(conn, "messages") \
            and _has_table(conn, "chats"):
        for (media_id,) in conn.execute("SELECT id FROM chat_generated_media").fetchall():
            owners = conn.execute(
                """SELECT DISTINCT c.owner_id, c.project_id
                   FROM chat_media_references r
                   JOIN messages m ON m.id = r.message_id
                   JOIN chats c ON c.id = m.chat_id
                   WHERE r.media_id = ?""",
                (media_id,),
            ).fetchall()
            if not owners:
                unknown += 1
                continue
            unreferenced -= 1
            direct = {o for o, _ in owners if o is not None}
            if len(direct) > 1:
                ambiguous += 1
                inferable += 1
                continue
            if direct:
                known += 1
                continue
            project_owners = set()
            if _has_table(conn, "projects"):
                for _, project_id in owners:
                    if project_id is None:
                        continue
                    row = conn.execute(
                        "SELECT user_id FROM projects WHERE id = ?", (project_id,)
                    ).fetchone()
                    if row and row[0] is not None:
                        project_owners.add(row[0])
            if project_owners:
                inferable += 1
            else:
                unknown += 1
    else:
        unknown = total
    return _category(
        total,
        known,
        inferable,
        unknown,
        unreferenced=unreferenced,
        ambiguous_multiple_owners=ambiguous,
        notes=["chat_generated_media has no owner column and no timestamp column"],
    )


def _stored_paths(conn: sqlite3.Connection,
                  uploads_dir: Path | None) -> set[Path]:
    """Resolved absolute paths of every ``uploaded_files`` row's bytes.

    ``stored_path`` is absolute for current uploads and may be
    relative for legacy rows; a relative path is resolved against
    ``uploads_dir``. ``""``/NULL placeholders have no path and
    are skipped. Both sides are resolved so ``..`` and symlinks
    normalise before comparison (mirrored in
    ``legacy_quarantine._stored_paths`` — the two modules stay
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


def _inventory_uploads_disk(conn: sqlite3.Connection,
                            uploads_dir: Path | None) -> dict:
    """Top-level ``uploads/`` files with no ``uploaded_files`` row.

    New category, 2026-12-04 (SG-0094/SG-0147, plain-uploads
    listing gap): the last unlisted legacy artefact class. Every
    file counted here is unknown provenance by construction — no
    row, no owner, no inferable chain — so ``known`` and
    ``inferable`` are always 0. Mirrors the ``media_disk`` /
    ``design_projects`` disk-only accounting: the inventory is
    the migration's source of truth, so a legacy artefact class
    that exists only on disk belongs in it. ``uploaded_files``
    stays DB-row-only (its ``missing_disk_files`` covers the
    converse direction: rows whose bytes are gone).
    """
    if uploads_dir is None:
        return _category(0, 0, 0, 0, files_without_row=0,
                         notes=["no uploads directory supplied"])
    if not uploads_dir.is_dir():
        return _category(0, 0, 0, 0, files_without_row=0,
                         notes=["uploads directory absent"])
    stored = _stored_paths(conn, uploads_dir)
    without_row = 0
    for entry in sorted(uploads_dir.iterdir()):
        if not entry.is_file():
            # Subdirectories (media/, design-systems/) are managed
            # namespaces, not plain uploads — never enumerated.
            continue
        try:
            resolved = entry.resolve()
        except OSError:
            # Unresolvable entry: counted nowhere, never acted on.
            continue
        if resolved in stored:
            # Some row's bytes (owned, legacy, or inferable).
            continue
        without_row += 1
    return _category(without_row, 0, 0, without_row,
                     files_without_row=without_row)


def _inventory_media_disk(uploads_dir: Path | None) -> dict:
    if uploads_dir is None:
        return _category(0, 0, 0, 0, notes=["no uploads directory supplied"])
    media_dir = uploads_dir / "media"
    if not media_dir.is_dir():
        return _category(0, 0, 0, 0, notes=["uploads/media directory absent"])
    sidecars = sorted(media_dir.glob("*.json"))
    known = inferable = unknown = 0
    sidecar_without_bytes = 0
    for sidecar in sidecars:
        try:
            data = json.loads(sidecar.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            unknown += 1
            continue
        owner = data.get("owner_id") if isinstance(data, dict) else None
        if owner:
            known += 1
        else:
            unknown += 1
        media_id = sidecar.stem
        if not any(p.stem == media_id and p.suffix != ".json" for p in media_dir.iterdir()):
            sidecar_without_bytes += 1
    byte_files = [
        p for p in media_dir.iterdir()
        if p.is_file() and p.suffix != ".json"
    ]
    sidecar_ids = {p.stem for p in sidecars}
    bytes_without_sidecar = sum(1 for p in byte_files if p.stem not in sidecar_ids)
    # Bytes with no sidecar have no owner record at all: unknown provenance.
    unknown += bytes_without_sidecar
    return _category(
        len(sidecars) + bytes_without_sidecar,
        known,
        inferable,
        unknown,
        sidecars=len(sidecars),
        bytes_without_sidecar=bytes_without_sidecar,
        sidecars_without_bytes=sidecar_without_bytes,
    )


def _inventory_designs(conn: sqlite3.Connection, designs_dir: Path | None) -> dict:
    if not _has_table(conn, "design_projects"):
        rows_total = rows_known = rows_unknown = 0
        notes = ["table design_projects absent"]
    else:
        rows_total = _count(conn, "SELECT COUNT(*) FROM design_projects")
        rows_known = _count(conn, "SELECT COUNT(*) FROM design_projects WHERE owner_id IS NOT NULL")
        rows_unknown = rows_total - rows_known
        notes = []
    if designs_dir is None or not designs_dir.is_dir():
        return _category(
            rows_total, rows_known, 0, rows_unknown,
            design_rows=rows_total, disk_dirs=0, disk_dirs_without_row=0,
            notes=notes + ["no designs directory supplied or absent"],
        )
    disk_dirs = sorted(p for p in designs_dir.iterdir() if p.is_dir())
    row_ids = set()
    if _has_table(conn, "design_projects"):
        row_ids = {
            row[0] for row in conn.execute("SELECT project_id FROM design_projects").fetchall()
        }
    without_row = sum(1 for d in disk_dirs if d.name not in row_ids)
    return _category(
        rows_total + without_row,
        rows_known,
        0,
        rows_unknown + without_row,
        design_rows=rows_total,
        disk_dirs=len(disk_dirs),
        disk_dirs_without_row=without_row,
    )


def _inventory_project_links(conn: sqlite3.Connection) -> dict:
    total = known = inferable = unknown = 0
    per_table: dict[str, int] = {}
    for table in ("project_files", "project_documents", "project_saved_replies"):
        if not _has_table(conn, table):
            per_table[table] = 0
            continue
        count = _count(conn, f"SELECT COUNT(*) FROM {table}")
        per_table[table] = count
        total += count
        if _has_table(conn, "projects"):
            inferable += _count(
                conn,
                f"""SELECT COUNT(*) FROM {table} t
                    JOIN projects p ON p.id = t.project_id
                    WHERE p.user_id IS NOT NULL""",
            )
    unknown = total - inferable
    return _category(total, known, inferable, unknown, per_table=per_table)


def _inventory_provider_keys(conn: sqlite3.Connection) -> dict:
    if not _has_table(conn, "provider_keys"):
        return _category(0, 0, 0, 0, notes=["table provider_keys absent"])
    total = _count(conn, "SELECT COUNT(*) FROM provider_keys")
    if "user_id" not in _columns(conn, "provider_keys"):
        # Pre-scoping database: every row is unattributed.
        return _category(
            total, 0, 0, total,
            notes=["provider_keys has no owner column; global keys, out of migration scope"],
        )
    known = _count(conn, "SELECT COUNT(*) FROM provider_keys WHERE user_id IS NOT NULL")
    return _category(
        total, known, 0, total - known,
        notes=["provider_keys are per-account since the 2026-12-04 scoping batch; "
               "user_id NULL rows are legacy (unattributed, never resolved)"],
    )


def inventory_database(
    db_path: str | Path,
    uploads_dir: str | Path | None = None,
    designs_dir: str | Path | None = None,
) -> dict:
    """Run the read-only legacy ownership inventory over ``db_path``.

    Opens the database read-only (``mode=ro``); the file is never
    written, and a missing table/column is reported, not an error.
    """
    db_path = Path(db_path)
    if not db_path.is_file():
        raise FileNotFoundError(f"database not found: {db_path}")
    uri = f"file:{db_path}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    try:
        categories = {
            "uploaded_files": _inventory_uploaded_files(
                conn, Path(uploads_dir) if uploads_dir else None
            ),
            "chat_attachments": _inventory_chat_attachments(conn),
            "chat_generated_media": _inventory_generated_media(conn),
            "media_disk": _inventory_media_disk(
                Path(uploads_dir) if uploads_dir else None
            ),
            "uploads_disk": _inventory_uploads_disk(
                conn, Path(uploads_dir) if uploads_dir else None
            ),
            "design_projects": _inventory_designs(
                conn, Path(designs_dir) if designs_dir else None
            ),
            "chats": _inventory_chats(conn),
            "messages": _inventory_messages(conn),
            "project_links": _inventory_project_links(conn),
            "provider_keys": _inventory_provider_keys(conn),
        }
    finally:
        conn.close()
    totals = {
        cls: sum(c[cls] for c in categories.values())
        for cls in ("total", "known", "inferable", "unknown")
    }
    return {
        "db_path": str(db_path),
        "categories": categories,
        "totals": totals,
        "warnings": [
            "Saved memories live in ChromaDB, not in this SQLite database; "
            "see LEGACY_OWNERSHIP_MIGRATION_PLAN.md.",
            "Inventory is read-only and non-mutating; it assigns no owner "
            "and deletes nothing.",
        ],
    }


def file_sha256(path: str | Path) -> str:
    # FIX35-D: streamed — read_bytes() held the whole file (a
    # database copy) in memory to hash it. Digest identical.
    with Path(path).open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only legacy ownership inventory for a Sangam SQLite database."
    )
    parser.add_argument("db", help="path to the SQLite database file (opened read-only)")
    parser.add_argument("--uploads-dir", default=None, help="uploads directory (for media_disk and uploads_disk)")
    parser.add_argument("--designs-dir", default=None, help="designs directory")
    parser.add_argument("--output", default=None, help="write JSON report to this file")
    args = parser.parse_args(argv)
    report = inventory_database(args.db, args.uploads_dir, args.designs_dir)
    text = json.dumps(report, indent=2, sort_keys=True)
    if args.output:
        Path(args.output).write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
