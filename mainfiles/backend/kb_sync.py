"""
kb_sync.py — Phase 3 P3-38 (#13 open-webui/open-webui, ADAPT P1):
Knowledge Base incremental sync, watched folders.

Idea-level adaptation only (Open WebUI License — ideas only, no code,
no branding): mirror a local folder into Knowledge, re-ingesting only
what changed. The mechanism is a stored path + polling/hash scan; the
new work is the watcher + incremental diff + a sync-status row per
source. Ingestion itself is reused, not rebuilt: watched files become
ordinary ``UploadedFile`` rows indexed by ``rag.index_document`` and
removed by ``rag.delete_document_chunks``.

Decisions (recorded in ``batches/P3-38.md`` before implementing):
* D-P338-2 — a file deleted from the folder is DELETED (chunks +
  ``UploadedFile`` row), not stale-marked, so its content stops being
  retrievable; the sync-status row records the removal count.
* D-P338-3 — manual trigger + sync-on-create only; no background
  watcher thread, no auto-polling, no stored poll interval.
* D-P338-4 — local folders only, inside ``settings.WORKSPACE_ROOT``
  (resolved; symlinks escaping the root are refused).
* D-P338-5 — caps: 1000 files / 25 MB per file / 200 MB per sync;
  hidden files/dirs skipped; only extensions ``document.extract_text``
  can read are ingested (images are skipped — OCR on every sync
  would be slow and noisy — and counted as skipped).
* D-P338-6 — diff is SHA-256 vs the stored hash, not mtime.
* D-P338-7 — sync runs synchronously in the request (blocking work
  via ``asyncio.to_thread``); the POST returns the summary.
* D-P338-8 — deleting a source removes its mirrored files.
"""
from __future__ import annotations

import asyncio
import hashlib
import os
import uuid
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy import select as _select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .document import PLAIN_TEXT_EXTENSIONS, extract_text

# D-P338-5 — pathological-path guards.
MAX_FILES_PER_SYNC = 1000
MAX_FILE_BYTES = 25 * 1024 * 1024  # matches MAX_UPLOAD_SIZE_MB
MAX_TOTAL_BYTES = 200 * 1024 * 1024

#: Extensions a watched file may have. Plain-text set from
#: ``document.py`` plus the binary formats ``extract_text`` reads.
#: Images are deliberately excluded (OCR per sync is slow/noisy).
SYNCABLE_EXTENSIONS = frozenset(
    PLAIN_TEXT_EXTENSIONS | {"pdf", "docx", "csv", "xlsx", "pptx"}
)


class WatchedFolderError(ValueError):
    """A watched-folder path / scan failure; message is safe to return."""


def _now() -> datetime:
    return datetime.now(UTC)


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


class WatchedFolder(Base):
    """One watched folder source, owned by one account.

    The sync-status row lives here: last sync time plus the counts of
    the most recent sync (added / changed / removed / unchanged /
    skipped) and the last error string, so the Knowledge tab can show
    per-source status without a second table.
    """

    __tablename__ = "watched_folders"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    path: Mapped[str] = mapped_column(String(1024))
    enabled: Mapped[bool] = mapped_column(default=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_added: Mapped[int] = mapped_column(Integer, default=0)
    last_changed: Mapped[int] = mapped_column(Integer, default=0)
    last_removed: Mapped[int] = mapped_column(Integer, default=0)
    last_unchanged: Mapped[int] = mapped_column(Integer, default=0)
    last_skipped: Mapped[int] = mapped_column(Integer, default=0)
    files_seen: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class WatchedFile(Base):
    """Per-file sync state for one watched folder: the hash the last
    successful sync ingested, and the ``UploadedFile`` it produced."""

    __tablename__ = "watched_files"

    source_id: Mapped[str] = mapped_column(
        ForeignKey("watched_folders.id", ondelete="CASCADE"), primary_key=True)
    rel_path: Mapped[str] = mapped_column(String(1024), primary_key=True)
    file_id: Mapped[str] = mapped_column(String(12))
    sha256: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    last_synced_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


def watched_folder_out(source: WatchedFolder, files_count: int | None = None) -> dict:
    """Serialise a watched folder + its sync-status row."""
    return {
        "id": source.id,
        "name": source.name,
        "path": source.path,
        "enabled": source.enabled,
        "files_count": files_count,
        "last_synced_at": (
            source.last_synced_at.isoformat() if source.last_synced_at else None),
        "last_added": source.last_added,
        "last_changed": source.last_changed,
        "last_removed": source.last_removed,
        "last_unchanged": source.last_unchanged,
        "last_skipped": source.last_skipped,
        "files_seen": source.files_seen,
        "last_error": source.last_error or "",
        "created_at": source.created_at.isoformat() if source.created_at else None,
    }


def resolve_allowed_path(raw: str, workspace_root: str | Path | None = None) -> Path:
    """Resolve *raw* and require it to be a directory inside the
    workspace root (D-P338-4). ``resolve()`` follows symlinks, so a
    symlink escaping the root is refused, not followed. Raises
    ``WatchedFolderError`` with a safe message otherwise."""
    from .config import settings  # noqa: PLC0415 — read at call time so tests can point WORKSPACE_ROOT at a scratch dir

    root = Path(workspace_root) if workspace_root is not None else Path(settings.WORKSPACE_ROOT)
    root = root.resolve()
    raw_path = Path(raw).expanduser() if raw else Path()
    # A relative path is relative to the workspace root (the process
    # CWD is the server install dir, not somewhere the user means).
    candidate = (raw_path if raw_path.is_absolute() else root / raw_path).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        raise WatchedFolderError(
            "Watched folder must be inside the workspace root") from None
    if not candidate.is_dir():
        raise WatchedFolderError("Watched folder must be an existing directory")
    return candidate


@dataclass
class ScannedFile:
    rel_path: str
    abs_path: Path
    sha256: str
    size_bytes: int


@dataclass
class ScanResult:
    files: list[ScannedFile] = field(default_factory=list)
    skipped: int = 0
    truncated: bool = False


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def scan_folder(root: Path) -> ScanResult:
    """Hash-walk *root* (already resolved + allowed). Deterministic
    order (sorted dirs/files). Skips hidden entries, symlinks that
    resolve outside *root*, un-syncable extensions, oversized files,
    and everything past the caps (D-P338-5). Never raises for a bad
    single file — that file is counted as skipped."""
    root = Path(root).resolve()
    result = ScanResult()
    total_bytes = 0
    for dirpath, dirnames, filenames in _sorted_walk(root):
        # Hidden dirs (incl. .git) are pruned in place.
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        for name in filenames:
            if result.truncated:
                result.skipped += 1
                continue
            if name.startswith("."):
                result.skipped += 1
                continue
            abs_path = Path(dirpath) / name
            try:
                rel = abs_path.resolve().relative_to(root)
            except ValueError:
                result.skipped += 1  # symlink escaping the root
                continue
            except OSError:
                result.skipped += 1
                continue
            if abs_path.suffix.lower().lstrip(".") not in SYNCABLE_EXTENSIONS:
                result.skipped += 1
                continue
            try:
                size = abs_path.stat().st_size
            except OSError:
                result.skipped += 1
                continue
            if size > MAX_FILE_BYTES:
                result.skipped += 1
                continue
            if total_bytes + size > MAX_TOTAL_BYTES:
                result.skipped += 1
                continue
            if len(result.files) >= MAX_FILES_PER_SYNC:
                result.truncated = True
                result.skipped += 1
                continue
            try:
                digest = _hash_file(abs_path)
            except OSError:
                result.skipped += 1
                continue
            total_bytes += size
            result.files.append(ScannedFile(
                rel_path=rel.as_posix(), abs_path=abs_path,
                sha256=digest, size_bytes=size))
    return result


def _sorted_walk(root: Path):
    """``os.walk`` with sorted output so scans are deterministic."""
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        filenames.sort()
        yield dirpath, dirnames, filenames


async def _ingest_scanned(
    db: AsyncSession, source: WatchedFolder, scanned: ScannedFile,
    row: WatchedFile | None, index_fn,
) -> tuple[str | None, str | None]:
    """Ingest one added/changed file. Returns ``(kind, error)`` where
    kind is ``"added"`` / ``"changed"`` on success and None on failure
    (the stored hash is left alone, so the next sync retries it)."""
    from .models import UploadedFile  # noqa: PLC0415 — function-level (models import cycle guard, crawl pattern)

    try:
        text = await asyncio.to_thread(
            extract_text, scanned.abs_path,
            scanned.abs_path.suffix.lower().lstrip("."))
    except Exception as exc:  # noqa: BLE001 — one bad file must not fail the sync
        return None, f"{scanned.rel_path}: could not read ({exc})"
    record = None if row is None else await db.get(UploadedFile, row.file_id)
    if record is None:
        # New file, or the UploadedFile row vanished out from under
        # the sync state (e.g. deleted elsewhere): (re-)create it.
        record = UploadedFile(
            filename=scanned.rel_path,
            owner_id=source.user_id,
            stored_path=str(scanned.abs_path),
            extension=scanned.abs_path.suffix.lower().lstrip("."),
            size_bytes=scanned.size_bytes,
            extracted_text=text,
        )
        db.add(record)
    else:
        record.extracted_text = text
        record.size_bytes = scanned.size_bytes
        record.stored_path = str(scanned.abs_path)
        record.filename = scanned.rel_path
    await db.flush()
    chunks = 0
    if text.strip():
        chunks = await asyncio.to_thread(
            index_fn, record.id, text, scanned.rel_path)
    if chunks == -1:
        return None, f"{scanned.rel_path}: indexing failed; will retry next sync"
    if row is None:
        db.add(WatchedFile(
            source_id=source.id, rel_path=scanned.rel_path,
            file_id=record.id, sha256=scanned.sha256,
            size_bytes=scanned.size_bytes, last_synced_at=_now()))
    else:
        row.sha256 = scanned.sha256
        row.size_bytes = scanned.size_bytes
        row.file_id = record.id
        row.last_synced_at = _now()
    return ("added" if row is None else "changed"), None


async def _remove_missing(
    db: AsyncSession, rel: str, row: WatchedFile, delete_fn,
) -> str | None:
    """Delete one file that left the folder (chunks + row, D-P338-2).
    Returns an error string, or None."""
    from .models import UploadedFile  # noqa: PLC0415 — function-level (see _ingest_scanned)

    error = None
    try:
        await asyncio.to_thread(delete_fn, row.file_id)
    except Exception as exc:  # noqa: BLE001 — removal of one file must not fail the sync
        error = f"{rel}: could not remove chunks ({exc})"
    record = await db.get(UploadedFile, row.file_id)
    if record is not None:
        await db.delete(record)
    await db.delete(row)
    return error


async def sync_watched_folder(
    db: AsyncSession,
    source: WatchedFolder,
    *,
    index_fn=None,
    delete_fn=None,
) -> dict:
    """Incrementally sync one watched folder (D-P338-6/7).

    Added files are ingested, changed files re-ingested (only those —
    ``index_document`` already drops the file's stale chunks first),
    removed files are deleted (chunks + ``UploadedFile`` row, D-P338-2),
    unchanged files are untouched. A file whose indexing fails keeps
    its old stored hash, so the next sync retries it instead of
    recording a success. The source's status row is updated and the
    summary returned; the caller commits (``flush`` happens here so
    the summary counts read back consistently).

    ``index_fn`` / ``delete_fn`` default to the real RAG seams and are
    injectable so tests can count exactly which files were (re-)ingested.
    """
    from .rag import delete_document_chunks, index_document  # noqa: PLC0415 — lazy (OPT-3: rag imports chromadb lazily)

    index_fn = index_fn or index_document
    delete_fn = delete_fn or delete_document_chunks
    summary: dict = {
        "source_id": source.id, "added": 0, "changed": 0, "removed": 0,
        "unchanged": 0, "skipped": 0, "errors": [],
    }
    try:
        root = await asyncio.to_thread(resolve_allowed_path, source.path)
    except WatchedFolderError as exc:
        summary["errors"].append(str(exc))
        source.last_error = str(exc)[:500]
        source.last_synced_at = _now()
        await db.flush()
        return summary
    scan = await asyncio.to_thread(scan_folder, root)
    summary["skipped"] = scan.skipped
    if scan.truncated:
        summary["errors"].append(
            f"Folder exceeds the {MAX_FILES_PER_SYNC}-file sync cap; "
            "extra files were skipped")
    existing_rows = (await db.execute(
        _select(WatchedFile).where(WatchedFile.source_id == source.id)
    )).scalars().all()
    by_rel = {row.rel_path: row for row in existing_rows}
    scanned_rels = {f.rel_path for f in scan.files}
    now = _now()
    for scanned in scan.files:
        row = by_rel.get(scanned.rel_path)
        if row is not None and row.sha256 == scanned.sha256:
            summary["unchanged"] += 1
            continue
        kind, error = await _ingest_scanned(
            db, source, scanned, row, index_fn)
        if error is not None:
            summary["errors"].append(error)
        elif kind is not None:
            summary[kind] += 1
    for rel, row in by_rel.items():
        if rel in scanned_rels:
            continue
        error = await _remove_missing(db, rel, row, delete_fn)
        if error is not None:
            summary["errors"].append(error)
        summary["removed"] += 1
    source.last_synced_at = now
    source.last_added = summary["added"]
    source.last_changed = summary["changed"]
    source.last_removed = summary["removed"]
    source.last_unchanged = summary["unchanged"]
    source.last_skipped = summary["skipped"]
    source.files_seen = len(scan.files)
    source.last_error = "; ".join(summary["errors"])[:500]
    await db.flush()
    return summary


async def delete_watched_folder_files(
    db: AsyncSession, source: WatchedFolder, *, delete_fn=None,
) -> int:
    """Remove every file mirrored by *source* (chunks + rows, D-P338-8).
    Returns the number of files removed. The caller commits and
    deletes the source row itself."""
    from .models import UploadedFile  # noqa: PLC0415 — function-level (see sync_watched_folder)
    from .rag import delete_document_chunks  # noqa: PLC0415 — lazy (OPT-3)

    delete_fn = delete_fn or delete_document_chunks
    rows = (await db.execute(
        _select(WatchedFile).where(WatchedFile.source_id == source.id)
    )).scalars().all()
    for row in rows:
        with suppress(Exception):  # noqa: BLE001 — best-effort chunk removal on source delete
            await asyncio.to_thread(delete_fn, row.file_id)
        record = await db.get(UploadedFile, row.file_id)
        if record is not None:
            await db.delete(record)
        await db.delete(row)
    await db.flush()
    return len(rows)
