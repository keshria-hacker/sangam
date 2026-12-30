#!/usr/bin/env python
"""Prune orphan chunks from the Chroma ``document_chunks`` collection.

Chroma orphan chunks (SG-0094 / SG-0147, decided 2026-12-04): when a file
is removed through the quarantine operator CLI
(``backend/legacy_quarantine.py`` ``remove_row``), its chunks stay in the
vector index — the CLI is stdlib-only (``sqlite3``), cannot import the
app or ``chromadb``, runs against a database copy, and never learns
``CHROMA_DB_PATH``, so it cannot delete chunks itself. The HTTP owner
delete (``DELETE /api/files/{id}``) already deletes chunks inline. This
script is the operator step the quarantine result's ``chunks_note``
points at: it deletes chunks whose ``file_id`` matches no
``uploaded_files`` row.

Why deleting them is safe (audit in ``docs/planning/RESUME.md``,
"December 4 Chroma orphan chunks decision"): every retrieval call
passes ``file_ids`` selected by SQL first through
``backend/rag_visibility.py``, which requires a live ``uploaded_files``
row and excludes ``deletion_pending`` — so a chunk whose ``file_id``
has no row can never reach a user through any query site. Rows in
``deletion_pending`` still exist, so their chunks are never swept
(the HTTP delete retry deletes those). Chunks of a live file are
untouched.

Usage (run from the repo root, with the app venv)::

    .venv-linux/bin/python scripts/prune_orphan_chunks.py <db> [--confirm]
    .venv-linux/bin/python scripts/prune_orphan_chunks.py <db> --chroma-dir /path/to/.chromadb --confirm

Without ``--confirm`` this is a dry run: it reports what it would
delete and deletes nothing (the quarantine ``--confirm`` discipline).
The database is opened read-only (``mode=ro``) and only ``SELECT``ed.

One residual race, documented not hidden: upload indexes chunks
*before* the row commit (``files_routes.py``), so a sweep running
mid-upload could delete a just-indexed file's chunks. Each orphan
candidate is therefore re-checked against the database immediately
before its chunks are deleted, shrinking the window to microseconds —
and the documented practice is to run the sweep when no upload is in
flight (ideally with the app stopped). The consequence is bounded:
the row keeps its ``extracted_text`` and retrieval falls back to
full-text stuffing (degraded, not leaked, not lost).

Exit codes: 0 on success (including a dry run and "nothing to prune"),
1 when a chunk delete failed (the failures are listed in the JSON
summary), 2 on a usage/store error (missing ``uploaded_files`` table,
unreachable Chroma store) — a missing table is refused loudly, never
read as "no live files".
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


class PruneError(Exception):
    """Usage or store error: refuse, never guess."""


def _live_file_ids(db_path: Path) -> set[str]:
    """Ids of every ``uploaded_files`` row, read-only.

    Raises ``PruneError`` when the table is missing: a database
    without the table is degenerate, and treating it as "no live
    files" would delete every chunk in the index.
    """
    if not db_path.is_file():
        raise PruneError(f"database file not found: {db_path}")
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    # Autocommit: every SELECT reads the latest committed state, so
    # the per-candidate re-check below is fresh, not a snapshot.
    conn.isolation_level = None
    try:
        try:
            rows = conn.execute("SELECT id FROM uploaded_files").fetchall()
        except sqlite3.Error as exc:
            raise PruneError(
                f"cannot read uploaded_files from {db_path}: {exc}"
            ) from exc
        return {row[0] for row in rows if row[0]}
    finally:
        conn.close()


def _row_exists(conn: sqlite3.Connection, file_id: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM uploaded_files WHERE id = ?", (file_id,)
    ).fetchone() is not None


def prune_orphan_chunks(
    db_path: str | Path,
    *,
    chroma_dir: str | Path | None = None,
    confirm: bool = False,
) -> dict:
    """Delete chunks whose ``file_id`` matches no ``uploaded_files`` row.

    Returns a JSON-serialisable summary. With ``confirm=False`` this
    is a dry run: nothing is deleted and ``deleted_chunks`` is 0.
    ``chroma_dir`` overrides the ``CHROMA_DB_PATH`` environment
    variable (``backend.rag`` reads it at import).
    """
    db_path = Path(db_path)
    if chroma_dir is not None:
        os.environ["CHROMA_DB_PATH"] = str(chroma_dir)
    # Imported here, after CHROMA_DB_PATH is set: rag reads the env
    # var at import time.
    from backend import rag

    live_ids = _live_file_ids(db_path)
    counts = rag.list_chunk_file_ids()
    if counts is None:
        raise PruneError("Chroma store is unreachable; refusing to report 0 orphans")
    chroma_dir_resolved = str(rag.CHROMA_DB_DIR)
    orphans = {fid: n for fid, n in counts.items() if fid not in live_ids}
    summary: dict = {
        "db_path": str(db_path),
        "chroma_dir": chroma_dir_resolved,
        "confirm": confirm,
        "live_files": len(live_ids),
        "chunk_file_ids": len(counts),
        "total_chunks": sum(counts.values()),
        "orphan_file_ids": sorted(orphans),
        "orphan_chunks": sum(orphans.values()),
        "deleted_chunks": 0,
        "deleted_file_ids": [],
        "skipped_live": [],
        "failed": [],
    }
    if not confirm or not orphans:
        return summary
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.isolation_level = None
    try:
        for file_id in sorted(orphans):
            # Re-check immediately before deleting: a row committed
            # after the first read (e.g. an upload that indexed its
            # chunks before its commit) must not lose its chunks.
            if _row_exists(conn, file_id):
                summary["skipped_live"].append(file_id)
                continue
            if rag.delete_document_chunks(file_id):
                summary["deleted_chunks"] += orphans[file_id]
                summary["deleted_file_ids"].append(file_id)
            else:
                summary["failed"].append(file_id)
    finally:
        conn.close()
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Prune Chroma document_chunks whose file_id matches "
        "no uploaded_files row (dry run without --confirm)."
    )
    parser.add_argument("db", help="path to the SQLite database file (read-only)")
    parser.add_argument("--chroma-dir", default=None,
                        help="Chroma directory (default: CHROMA_DB_PATH or the app default)")
    parser.add_argument("--confirm", action="store_true",
                        help="actually delete the orphan chunks; without it, report only")
    args = parser.parse_args(argv)
    try:
        summary = prune_orphan_chunks(args.db, chroma_dir=args.chroma_dir,
                                      confirm=args.confirm)
    except PruneError as exc:
        print(json.dumps({"error": str(exc)}, indent=2), file=sys.stderr)
        return 2
    print(json.dumps(summary, indent=2))
    return 1 if summary["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
