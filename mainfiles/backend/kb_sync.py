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

Phase F P3-76 (D-P3-76-1, second pass): background auto-polling
(per-source opt-in interval), git-repo and markdown-wiki source kinds
on the same incremental-diff mechanism, and stale-marking (hash check
without ingesting). Bucket sources are refused honestly — no live
bucket source is configured, so none is faked.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import uuid
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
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

#: P3-76 (D-P3-76-1): watched-source kinds. ``git`` is a local repo
#: (``.git`` present; HEAD recorded, never fetched), ``wiki`` is a
#: folder of markdown/text pages. ``bucket`` is deliberately absent:
#: no live bucket source is configured, so it is refused, not faked.
SOURCE_KINDS = ("folder", "git", "wiki", "web")
WIKI_EXTENSIONS = frozenset({"md", "markdown", "txt", "rst"})
MIN_POLL_MINUTES = 5
MAX_POLL_MINUTES = 1440


def validate_source_kind(kind: str, root: Path) -> str:
    """Validate a source kind against the resolved folder; returns the
    kind or raises WatchedFolderError with a safe message."""
    kind = (kind or "folder").strip().lower()
    if kind == "bucket":
        raise WatchedFolderError(
            "Bucket sources are not available: no live bucket source is "
            "configured in Sangam, so a bucket cannot be watched honestly. "
            "Mirror the bucket to a local folder and watch that instead.")
    if kind not in SOURCE_KINDS:
        raise WatchedFolderError(
            f"Unknown watched-source kind: {kind!r} "
            "(use folder, git, wiki or web)")
    if kind == "web":
        # P8-EXT-1 (Open WebUI row #67): a watched web page. ``root``
        # carries the URL here; the SSRF-guarded fetch in
        # ingest_url validates it again on every sync.
        from .ingest_url import IngestUrlError, validate_url

        try:
            validate_url(str(root))
        except IngestUrlError as exc:
            raise WatchedFolderError(str(exc)) from None
        return kind
    if kind == "git" and not (Path(root) / ".git").exists():
        raise WatchedFolderError(
            "A git watched source must be a local git repository "
            "(no .git entry found in that folder)")
    return kind


def validate_poll_interval(value) -> int:
    """0 = auto-poll off; otherwise 5..1440 minutes."""
    try:
        minutes = int(value or 0)
    except (TypeError, ValueError):
        raise WatchedFolderError("poll_interval_minutes must be a number") from None
    if minutes != 0 and not (MIN_POLL_MINUTES <= minutes <= MAX_POLL_MINUTES):
        raise WatchedFolderError(
            f"poll_interval_minutes must be 0 (off) or "
            f"{MIN_POLL_MINUTES}..{MAX_POLL_MINUTES}")
    return minutes


def git_head_ref(root: Path) -> str:
    """``branch@shortsha`` (or detached sha) read from .git files —
    no subprocess, no fetch. Empty string when unreadable."""
    git = Path(root) / ".git"
    try:
        if git.is_file():  # worktree/submodule gitdir pointer
            text = git.read_text(encoding="utf-8", errors="replace").strip()
            if text.startswith("gitdir:"):
                git = (Path(root) / text.split(":", 1)[1].strip()).resolve()
        head = (git / "HEAD").read_text(encoding="utf-8", errors="replace").strip()
        if head.startswith("ref:"):
            ref = head.split(":", 1)[1].strip()
            branch = ref.rsplit("/", 1)[-1]
            sha = ""
            ref_file = git / ref
            if ref_file.is_file():
                sha = ref_file.read_text(encoding="utf-8", errors="replace").strip()
            if not sha:
                packed = git / "packed-refs"
                if packed.is_file():
                    for line in packed.read_text(
                            encoding="utf-8", errors="replace").splitlines():
                        if line.endswith(" " + ref):
                            sha = line.split(" ", 1)[0].strip()
                            break
            return f"{branch}@{sha[:12]}" if sha else branch
        return head[:12]
    except OSError:
        return ""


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
    # P3-76 (D-P3-76-1): source kind + auto-poll + stale-marking.
    kind: Mapped[str] = mapped_column(String(16), default="folder")
    poll_interval_minutes: Mapped[int] = mapped_column(Integer, default=0)
    stale_count: Mapped[int] = mapped_column(Integer, default=0)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    source_ref: Mapped[str] = mapped_column(String(200), default="")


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
        "kind": getattr(source, "kind", None) or "folder",
        "poll_interval_minutes": getattr(source, "poll_interval_minutes", 0) or 0,
        "stale_count": getattr(source, "stale_count", 0) or 0,
        "stale": bool(getattr(source, "stale_count", 0)),
        "last_checked_at": (
            source.last_checked_at.isoformat()
            if getattr(source, "last_checked_at", None) else None),
        "source_ref": getattr(source, "source_ref", "") or "",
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


def scan_folder(root: Path, extensions=None) -> ScanResult:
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
            if abs_path.suffix.lower().lstrip(".") not in (extensions or SYNCABLE_EXTENSIONS):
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


def _finish_sync(source, summary: dict, kind: str, files_seen: int, now) -> None:
    """Stamp the source row + summary after a completed sync (P3-76:
    a completed sync is by definition not stale)."""
    source.last_synced_at = now
    source.last_added = summary["added"]
    source.last_changed = summary["changed"]
    source.last_removed = summary["removed"]
    source.last_unchanged = summary["unchanged"]
    source.last_skipped = summary["skipped"]
    source.files_seen = files_seen
    source.last_error = "; ".join(summary["errors"])[:500]
    source.stale_count = 0
    source.last_checked_at = now
    summary["kind"] = kind
    summary["source_ref"] = getattr(source, "source_ref", "") or ""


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
    if (getattr(source, "kind", None) or "folder") == "web":
        return await _sync_web_source(
            db, source, index_fn=index_fn, delete_fn=delete_fn)
    summary: dict = {
        "source_id": source.id, "added": 0, "changed": 0, "removed": 0,
        "unchanged": 0, "skipped": 0, "errors": [],
        # P8-MEM-1 sync hook surface: which paths moved (capped), so
        # UI/hooks can react without re-scanning. Counts unchanged.
        "added_paths": [], "changed_paths": [], "removed_paths": [],
    }
    try:
        root = await asyncio.to_thread(resolve_allowed_path, source.path)
    except WatchedFolderError as exc:
        summary["errors"].append(str(exc))
        source.last_error = str(exc)[:500]
        source.last_synced_at = _now()
        await db.flush()
        return summary
    kind = getattr(source, "kind", None) or "folder"
    extensions = WIKI_EXTENSIONS if kind == "wiki" else None
    scan = await asyncio.to_thread(scan_folder, root, extensions)
    if kind == "git":
        source.source_ref = await asyncio.to_thread(git_head_ref, root)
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
        outcome, error = await _ingest_scanned(
            db, source, scanned, row, index_fn)
        if error is not None:
            summary["errors"].append(error)
        elif outcome is not None:
            summary[outcome] += 1
            paths = summary[f"{outcome}_paths"]
            if len(paths) < 100:
                paths.append(scanned.rel_path)
    for rel, row in by_rel.items():
        if rel in scanned_rels:
            continue
        error = await _remove_missing(db, rel, row, delete_fn)
        if error is not None:
            summary["errors"].append(error)
        summary["removed"] += 1
        if len(summary["removed_paths"]) < 100:
            summary["removed_paths"].append(rel)
    _finish_sync(source, summary, kind, len(scan.files), now)
    await db.flush()
    return summary


async def _fetch_web_text(source: WatchedFolder) -> str:
    from .ingest_url import fetch_page_text

    text, _content_type = await fetch_page_text(source.path)
    return text


async def _sync_web_source(db: AsyncSession, source: WatchedFolder, *,
                           index_fn, delete_fn, fetch_fn=None) -> dict:
    """P8-EXT-1: sync one watched web page on the same incremental
    mechanism — hash the fetched text, re-ingest only on change.
    A fetch failure keeps the old content and records the error;
    it never deletes what was mirrored before."""
    from .ingest_url import slug_from_url
    from .models import UploadedFile

    summary: dict = {
        "source_id": source.id, "added": 0, "changed": 0, "removed": 0,
        "unchanged": 0, "skipped": 0, "errors": [],
    }
    now = _now()
    try:
        text = await (fetch_fn(source) if fetch_fn else _fetch_web_text(source))
    except Exception as exc:  # noqa: BLE001 — recorded, old content kept
        summary["errors"].append(f"Could not fetch page: {exc}")
        source.last_error = summary["errors"][0][:500]
        source.last_synced_at = now
        await db.flush()
        return summary
    digest = hashlib.sha256(text.encode()).hexdigest()
    rel_path = f"{slug_from_url(source.path)}.txt"
    row = (await db.execute(
        _select(WatchedFile).where(WatchedFile.source_id == source.id)
    )).scalars().first()
    if row is not None and row.sha256 == digest:
        summary["unchanged"] = 1
        _finish_sync(source, summary, "web", 1, now)
        await db.flush()
        return summary
    record = None if row is None else await db.get(UploadedFile, row.file_id)
    if record is None:
        record = UploadedFile(
            filename=rel_path, owner_id=source.user_id,
            stored_path="", extension="txt",
            size_bytes=len(text.encode()), extracted_text=text)
        db.add(record)
    else:
        record.extracted_text = text
        record.size_bytes = len(text.encode())
        record.filename = rel_path
    await db.flush()
    chunks = 0
    if text.strip():
        chunks = await asyncio.to_thread(index_fn, record.id, text, rel_path)
    if chunks == -1:
        summary["errors"].append("Indexing failed; will retry next sync")
        source.last_error = summary["errors"][0][:500]
        source.last_synced_at = now
        await db.flush()
        return summary
    if row is None:
        db.add(WatchedFile(
            source_id=source.id, rel_path=rel_path, file_id=record.id,
            sha256=digest, size_bytes=len(text.encode()),
            last_synced_at=now))
        summary["added"] = 1
    else:
        row.rel_path = rel_path
        row.sha256 = digest
        row.size_bytes = len(text.encode())
        row.file_id = record.id
        row.last_synced_at = now
        summary["changed"] = 1
    source.source_ref = source.path[:200]
    _finish_sync(source, summary, "web", 1, now)
    await db.flush()
    return summary


async def _check_web_stale(db: AsyncSession, source: WatchedFolder,
                           result: dict, *, fetch_fn=None) -> dict:
    """Stale check for a watched page: fetch + hash, no ingest."""
    try:
        text = await (fetch_fn(source) if fetch_fn else _fetch_web_text(source))
    except Exception as exc:  # noqa: BLE001 — recorded honestly
        result["error"] = f"Could not fetch page: {exc}"
        source.last_error = result["error"][:500]
        source.last_checked_at = _now()
        await db.flush()
        return result
    digest = hashlib.sha256(text.encode()).hexdigest()
    row = (await db.execute(
        _select(WatchedFile).where(WatchedFile.source_id == source.id)
    )).scalars().first()
    if row is None:
        result["added"] = 1
    elif row.sha256 != digest:
        result["changed"] = 1
    result["stale_count"] = result["added"] + result["changed"]
    result["stale"] = result["stale_count"] > 0
    source.stale_count = result["stale_count"]
    source.last_checked_at = _now()
    await db.flush()
    return result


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


async def check_stale(db: AsyncSession, source: WatchedFolder) -> dict:
    """Stale-marking (P3-76, D-P3-76-1): hash-scan without ingesting.

    Compares the folder's current hashes with the stored sync state
    and marks the source stale when files were added, changed or
    vanished since the last sync — instead of silently serving old
    chunks as if current. The re-sync action is the existing sync
    endpoint. Returns the stale breakdown; caller commits.
    """
    result = {"source_id": source.id, "stale": False, "stale_count": 0,
              "added": 0, "changed": 0, "vanished": 0, "error": ""}
    if (getattr(source, "kind", None) or "folder") == "web":
        return await _check_web_stale(db, source, result)
    try:
        root = await asyncio.to_thread(resolve_allowed_path, source.path)
    except WatchedFolderError as exc:
        result["error"] = str(exc)
        source.last_error = str(exc)[:500]
        source.last_checked_at = _now()
        await db.flush()
        return result
    kind = getattr(source, "kind", None) or "folder"
    extensions = WIKI_EXTENSIONS if kind == "wiki" else None
    scan = await asyncio.to_thread(scan_folder, root, extensions)
    rows = (await db.execute(
        _select(WatchedFile).where(WatchedFile.source_id == source.id)
    )).scalars().all()
    stored = {row.rel_path: row.sha256 for row in rows}
    scanned = {f.rel_path: f.sha256 for f in scan.files}
    result["added"] = sum(1 for rel in scanned if rel not in stored)
    result["changed"] = sum(
        1 for rel in scanned if rel in stored and stored[rel] != scanned[rel])
    result["vanished"] = sum(1 for rel in stored if rel not in scanned)
    result["stale_count"] = result["added"] + result["changed"] + result["vanished"]
    result["stale"] = result["stale_count"] > 0
    source.stale_count = result["stale_count"]
    source.last_checked_at = _now()
    if kind == "git":
        source.source_ref = await asyncio.to_thread(git_head_ref, root)
        result["source_ref"] = source.source_ref
    await db.flush()
    return result


def poll_due(source: WatchedFolder, now: datetime | None = None) -> bool:
    """Is this source due for an auto-poll sync? Opt-in per source:
    interval 0 (the default) never polls; disabled never polls."""
    interval = getattr(source, "poll_interval_minutes", 0) or 0
    if not interval or not source.enabled:
        return False
    now = now or _now()
    last = source.last_checked_at or source.last_synced_at or source.created_at
    if last is None:
        return True
    if last.tzinfo is None:
        last = last.replace(tzinfo=UTC)
    return now >= last + timedelta(minutes=interval)


async def poll_due_sources(db: AsyncSession, now: datetime | None = None) -> list[dict]:
    """Sync every due watched source once (the poller's tick body).

    One source failing never stops the others; each summary is
    returned for the caller/log. Caller commits.
    """
    now = now or _now()
    sources = (await db.execute(
        _select(WatchedFolder).where(
            WatchedFolder.enabled.is_(True),
            WatchedFolder.poll_interval_minutes > 0)
    )).scalars().all()
    summaries = []
    for source in sources:
        if not poll_due(source, now):
            continue
        try:
            summaries.append(await sync_watched_folder(db, source))
        except Exception as exc:  # noqa: BLE001 — one source must not stop the poll
            summaries.append({"source_id": source.id, "errors": [str(exc)[:500]]})
    return summaries


async def start_watched_folder_poller(tick_seconds: float = 60.0) -> None:
    """Background auto-poll loop (P3-76): every tick, sync due sources.

    Started in lifespan; a stock install with no poll intervals set
    does one cheap query per minute and nothing else — polling is
    per-source opt-in, never silent scheduled work the user did not
    ask for. Never raises out of the loop.
    """
    logger = logging.getLogger(__name__)
    while True:
        await asyncio.sleep(tick_seconds)
        try:
            from .database import AsyncSessionLocal  # noqa: PLC0415 — lazy: database imports models kb_sync defines

            async with AsyncSessionLocal() as db:
                summaries = await poll_due_sources(db)
                if summaries:
                    await db.commit()
                    logger.info(
                        "Watched-folder poll synced %d source(s)", len(summaries))
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 — the loop never dies
            logger.debug("Watched-folder poll tick failed", exc_info=True)


#: P4-G1 (D-P4G1-3): cap on watched-folder files one chat question's
#: scope may add to the retrieval pool.
CHAT_SCOPE_MAX_FILES = 50


async def watched_scope_file_ids(
    db: AsyncSession, user_id: str, folder_ids: list[str],
) -> tuple[list[str], list[str]]:
    """P4-G1 (G-08, D-P4G1-1): per-question watched-folder scoping.

    Splits the caller's watched-folder mirrored files into
    ``(included_file_ids, excluded_file_ids)`` for one chat turn:
    files mirrored by a ticked folder are included (capped at
    ``CHAT_SCOPE_MAX_FILES``, rel_path order so the cap is
    deterministic); files mirrored by any of the caller's *unticked*
    folders are excluded, so the caller can drop them from the pool
    however they arrived (attachment, follow-up reuse, notebook fill).
    A file mirrored by both a ticked and an unticked folder is
    included — ticking one of its sources is an explicit allow.
    Owner-scoped throughout: unknown or other-owner folder ids
    contribute nothing and leak nothing. Disabled folders still count
    for exclusion (their files exist and are retrievable today), but a
    disabled folder ticked explicitly still includes its files — the
    tick is the user's per-question choice, `enabled` only gates
    syncing.
    """
    ticked = set(folder_ids or [])
    folders = (await db.execute(
        _select(WatchedFolder.id).where(WatchedFolder.user_id == user_id)
    )).scalars().all()
    if not folders:
        return [], []
    rows = (await db.execute(
        _select(WatchedFile.source_id, WatchedFile.file_id)
        .where(WatchedFile.source_id.in_(folders))
        .order_by(WatchedFile.rel_path, WatchedFile.file_id)
    )).all()
    included: list[str] = []
    excluded: list[str] = []
    for source_id, file_id in rows:
        if source_id in ticked:
            if file_id not in included:
                included.append(file_id)
        elif file_id not in excluded:
            excluded.append(file_id)
    included_set = set(included)
    excluded = [fid for fid in excluded if fid not in included_set]
    return included[:CHAT_SCOPE_MAX_FILES], excluded
