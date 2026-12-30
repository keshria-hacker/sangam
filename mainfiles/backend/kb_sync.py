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
import re
import uuid
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import delete as _delete
from sqlalchemy import select as _select
from sqlalchemy.ext.asyncio import AsyncSession

from .document import PLAIN_TEXT_EXTENSIONS, extract_text
from .http_client import async_client  # P9-PERF: shared SSL context

# D-P338-5 — pathological-path guards.
MAX_FILES_PER_SYNC = 1000
MAX_FILE_BYTES = 25 * 1024 * 1024  # matches MAX_UPLOAD_SIZE_MB
MAX_TOTAL_BYTES = 200 * 1024 * 1024

#: Extensions a watched file may have. Plain-text set from
#: ``document.py`` plus the binary formats ``extract_text`` reads.
#: Images are deliberately excluded (OCR per sync is slow/noisy).
SYNCABLE_EXTENSIONS = frozenset(
    PLAIN_TEXT_EXTENSIONS | {"pdf", "docx", "csv", "xlsx", "pptx",
                            "odt", "ods", "odp"}
)

#: P3-76 (D-P3-76-1): watched-source kinds. ``git`` is a local repo
#: (``.git`` present; HEAD recorded, never fetched), ``wiki`` is a
#: folder of markdown/text pages. ``bucket`` is deliberately absent:
#: no live bucket source is configured, so it is refused, not faked.
SOURCE_KINDS = ("folder", "git", "wiki", "web", "github", "feed")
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
            "(use folder, git, wiki, web, github or feed)")
    if kind == "github":
        # P8-CONN-1: repo-scope sync. ``root`` carries owner/name (or a
        # github.com URL); the API host is fixed in code, never taken
        # from user input, so there is no SSRF surface here.
        parse_github_repo(str(root))
        return kind
    if kind in ("web", "feed"):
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

    def _capped(path: Path) -> str:
        # FIX36-D: pointer/HEAD/ref files are one short line; a
        # corrupt or hostile watched folder must not make Sangam
        # read an arbitrarily large file whole to learn it.
        with path.open(encoding="utf-8", errors="replace") as handle:
            return handle.read(4096).strip()

    try:
        if git.is_file():  # worktree/submodule gitdir pointer
            text = _capped(git)
            if text.startswith("gitdir:"):
                git = (Path(root) / text.split(":", 1)[1].strip()).resolve()
        head = _capped(git / "HEAD")
        if head.startswith("ref:"):
            ref = head.split(":", 1)[1].strip()
            branch = ref.rsplit("/", 1)[-1]
            sha = ""
            ref_file = git / ref
            if ref_file.is_file():
                sha = _capped(ref_file)
            if not sha:
                packed = git / "packed-refs"
                if packed.is_file():
                    # FIX36-D: stream line by line — packed-refs
                    # grows with every ref (12.7 MB / 200k refs in
                    # the bench: 35 MB peak read+splitlines whole).
                    with packed.open(
                            encoding="utf-8", errors="replace") as handle:
                        for raw_line in handle:
                            line = raw_line.rstrip("\r\n")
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


# P41-PERF: WatchedFolder, WatchedFile live in backend.kb_sync_models (light table
# module); re-exported here so importers are unchanged.
from .kb_sync_models import WatchedFolder, WatchedFile  # noqa: F401,E402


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
        "remote_branch": getattr(source, "remote_branch", "") or "",
        "remote_path": getattr(source, "remote_path", "") or "",
        # FIX49-D: light list rows carry has_token from SQL so the
        # token ciphertext never leaves SQLite; entities fall back.
        "has_token": bool(getattr(source, "has_token", None)
                          if getattr(source, "has_token", None) is not None
                          else getattr(source, "token_encrypted", b"")),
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


async def _uploaded_records(db: AsyncSession, file_ids) -> dict:
    """FIX11-PERF: preload UploadedFile rows for many watched files
    in chunked reads (was one db.get per changed/removed file, up
    to the 1,000-file sync cap)."""
    from .models import UploadedFile

    ids = [fid for fid in dict.fromkeys(file_ids) if fid]
    records: dict[str, object] = {}
    for start in range(0, len(ids), 500):
        for record in (await db.execute(
                _select(UploadedFile).where(
                    UploadedFile.id.in_(ids[start:start + 500]),
                ))).scalars().all():
            records[record.id] = record
    return records


async def _ingest_scanned(
    db: AsyncSession, source: WatchedFolder, scanned: ScannedFile,
    row: WatchedFile | None, index_fn, record=None,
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
    if record is None and row is not None:
        record = await db.get(UploadedFile, row.file_id)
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
    record=None,
) -> str | None:
    """Delete one file that left the folder (chunks + row, D-P338-2).
    Returns an error string, or None."""
    from .models import UploadedFile  # noqa: PLC0415 — function-level (see _ingest_scanned)

    error = None
    try:
        await asyncio.to_thread(delete_fn, row.file_id)
    except Exception as exc:  # noqa: BLE001 — removal of one file must not fail the sync
        error = f"{rel}: could not remove chunks ({exc})"
    if record is None:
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
    transport=None,
    feed_fetch_fn=None,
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
    if (getattr(source, "kind", None) or "folder") in ("github", "feed"):
        return await _sync_remote_source(
            db, source, index_fn=index_fn, delete_fn=delete_fn,
            transport=transport, feed_fetch_fn=feed_fetch_fn)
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
    records = await _uploaded_records(
        db, [row.file_id for row in existing_rows])
    scanned_rels = {f.rel_path for f in scan.files}
    now = _now()
    for scanned in scan.files:
        row = by_rel.get(scanned.rel_path)
        if row is not None and row.sha256 == scanned.sha256:
            summary["unchanged"] += 1
            continue
        outcome, error = await _ingest_scanned(
            db, source, scanned, row, index_fn,
            record=records.get(row.file_id) if row is not None else None)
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
        error = await _remove_missing(
            db, rel, row, delete_fn, record=records.get(row.file_id))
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
    deletes the source row itself.

    FIX11-PERF: chunked bulk deletes + id-only reads (was a db.get
    loading each file's extracted_text plus two ORM deletes per
    file — ~90 SQL and every mirrored text for 30 files)."""
    from .models import UploadedFile  # noqa: PLC0415 — function-level (see sync_watched_folder)
    from .rag import delete_document_chunks  # noqa: PLC0415 — lazy (OPT-3)

    delete_fn = delete_fn or delete_document_chunks
    file_ids = list((await db.execute(
        _select(WatchedFile.file_id).where(
            WatchedFile.source_id == source.id)
    )).scalars().all())
    for file_id in file_ids:
        with suppress(Exception):  # noqa: BLE001 — best-effort chunk removal on source delete
            await asyncio.to_thread(delete_fn, file_id)
    for start in range(0, len(file_ids), 500):
        chunk = file_ids[start:start + 500]
        await db.execute(
            _delete(UploadedFile).where(UploadedFile.id.in_(chunk))
            .execution_options(synchronize_session=False))
    await db.execute(
        _delete(WatchedFile).where(WatchedFile.source_id == source.id)
        .execution_options(synchronize_session=False))
    await db.flush()
    return len(file_ids)


async def check_stale(db: AsyncSession, source: WatchedFolder, *,
                      transport=None, feed_fetch_fn=None) -> dict:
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
    if (getattr(source, "kind", None) or "folder") in ("github", "feed"):
        return await _check_remote_stale(
            db, source, result, transport=transport,
            feed_fetch_fn=feed_fetch_fn)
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



# ---------------------------------------------------------------------------
# P8-CONN-1: remote KB sources — GitHub repo-scope sync + RSS/Atom feed sync.
#
# Both ride the same hash-diff mirror as folder/web sync. The load-bearing
# rule: every remote fetch completes BEFORE any database mutation, so a
# network/API/parse failure keeps the old mirror exactly (never a partial
# delete). GitHub's API host is fixed in code (api.github.com); the user
# supplies only owner/name + branch + path prefix, so there is no SSRF
# surface. The optional PAT is Fernet-encrypted at rest, sent only as an
# Authorization header to that fixed host, and never returned or logged.
# Feed URLs go through the ingest_url SSRF guard on every sync.
# ---------------------------------------------------------------------------

_GITHUB_OWNER_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
_GITHUB_REPO_RE = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
#: Text formats fetched raw from GitHub (binary/office counted skipped).
GITHUB_SYNCABLE_EXTENSIONS = frozenset(PLAIN_TEXT_EXTENSIONS | {"csv", "tsv", "yaml", "yml", "toml", "ini", "cfg", "sh", "bat", "ps1", "ts", "tsx", "jsx", "css", "scss", "swift", "kt", "rb", "pl", "lua", "vue", "svelte"})
MAX_FEED_ENTRIES = 200
GITHUB_API_BASE = "https://api.github.com"


def parse_github_repo(raw: str) -> str:
    """Canonical ``owner/name`` from ``owner/name`` or a github.com URL.
    Any other host or shape is refused (fixed-host SSRF rule)."""
    text = (raw or "").strip()
    if text.startswith(("http://", "https://")):
        from urllib.parse import urlparse  # noqa: PLC0415 — lazy, remote-sync section

        parsed = urlparse(text)
        if parsed.hostname not in ("github.com", "www.github.com"):
            raise WatchedFolderError(
                "Only github.com repositories can be synced this way; "
                "use owner/name or a github.com URL")
        text = parsed.path.strip("/")
    text = text.removesuffix(".git").strip("/")
    parts = text.split("/")
    if len(parts) != 2:
        raise WatchedFolderError("GitHub repository must be owner/name")
    owner, repo = parts
    if not _GITHUB_OWNER_RE.match(owner) or not _GITHUB_REPO_RE.match(repo) \
            or repo in (".", ".."):
        raise WatchedFolderError("GitHub repository must be owner/name")
    return f"{owner}/{repo}"


def validate_remote_branch(raw) -> str:
    branch = str(raw or "").strip()
    if not branch:
        return ""
    if len(branch) > 200 or ".." in branch or branch.startswith(("/", "-")) \
            or any(ord(c) < 32 or c in " ~^:?*[\\" for c in branch):
        raise WatchedFolderError("Invalid branch name")
    return branch


def validate_remote_path(raw) -> str:
    path = str(raw or "").strip().strip("/")
    if not path:
        return ""
    if len(path) > 512 or any(part in ("", ".", "..") for part in path.split("/")) \
            or any(ord(c) < 32 for c in path):
        raise WatchedFolderError(
            "Folder in repo must be a plain relative path like docs/guide")
    return path


def set_source_token(source: WatchedFolder, token: str) -> None:
    """Store (or clear, with empty) the source PAT, encrypted."""
    from .security import encrypt_field  # noqa: PLC0415 — lazy (security imports settings)

    source.token_encrypted = encrypt_field(token.strip()) if token and token.strip() else b""


def _source_token(source: WatchedFolder) -> str:
    raw = getattr(source, "token_encrypted", b"") or b""
    if not raw:
        return ""
    from .security import decrypt_field  # noqa: PLC0415 — lazy (see set_source_token)

    return decrypt_field(raw)


@dataclass
class RemoteEntry:
    rel_path: str
    sha: str  # diff key: git blob sha (github) / content hash (feed)
    size_bytes: int
    text: str | None = None  # None = unchanged, not fetched


async def _github_get(path: str, token: str, *, accept: str):
    """One GET against the fixed GitHub API host. Returns (status, body).
    Redirects are not followed: a renamed repo must be updated by the
    user, not silently chased. The token is never logged."""

    from .config import http_fetch_timeout  # noqa: PLC0415 — lazy

    headers = {"Accept": accept, "User-Agent": "Sangam/1.0 (+local-first)",
               "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    from .ingest_url import BodyTooLarge, read_capped  # noqa: PLC0415

    try:
        async with async_client(timeout=http_fetch_timeout(),
                                     follow_redirects=False) as client, \
                client.stream("GET", f"{GITHUB_API_BASE}{path}",
                              headers=headers) as resp:
            if resp.status_code != 200:
                return resp.status_code, b""
            # P9-BACKEND: streaming cap at the per-file sync limit —
            # a tree/content reply larger than that can never mirror.
            return resp.status_code, await read_capped(resp, MAX_FILE_BYTES)
    except BodyTooLarge:
        raise WatchedFolderError(
            "GitHub reply exceeds the per-file sync cap; "
            "previous mirror kept") from None


def _github_error(status: int, what: str) -> WatchedFolderError:
    hints = {
        401: "GitHub rejected the token; check or replace it",
        403: "GitHub refused the request (rate limit or token scope); "
             "try later or add a token",
        404: "Repository, branch or folder not found on GitHub "
             "(a private repo needs a token with access to it)",
        301: "Repository moved on GitHub; update owner/name",
        422: "GitHub could not resolve that branch or path",
    }
    return WatchedFolderError(
        f"{what}: HTTP {status}. {hints.get(status, 'Sync kept the previous mirror.')}")


async def _fetch_github_entries(source: WatchedFolder, existing_shas: dict,  # noqa: PLR0912, PLR0915 — one linear fetch pipeline
                                transport=None, *, contents: bool = True) -> tuple[list[RemoteEntry], int, str]:
    """Fetch tree + changed file contents. Raises WatchedFolderError on
    ANY failure before returning, so the caller mutates nothing.
    ``transport(path, token, accept=...) -> (status, body)`` is the test seam.
    Returns (entries, skipped, source_ref)."""
    import json as _json  # noqa: PLC0415 — lazy, remote-sync section
    from urllib.parse import quote  # noqa: PLC0415 — lazy

    get = transport or _github_get

    def _github_json(body, what):
        # FIX8-REL: a broken/hostile reply (invalid JSON, or valid
        # JSON of the wrong shape) is a plain sync failure keeping
        # the previous mirror — never an AttributeError crash.
        try:
            parsed = _json.loads(body)
        except (ValueError, TypeError, RecursionError):
            raise WatchedFolderError(
                f"{what}: unreadable reply; previous mirror kept") from None
        if not isinstance(parsed, dict):
            raise WatchedFolderError(
                f"{what}: unexpected reply shape; previous mirror kept")
        return parsed

    repo = parse_github_repo(source.path)
    token = _source_token(source)
    branch = validate_remote_branch(getattr(source, "remote_branch", ""))
    scope = validate_remote_path(getattr(source, "remote_path", ""))
    if not branch:
        status, body = await get(f"/repos/{repo}", token,
                                 accept="application/vnd.github+json")
        if status != 200:
            raise _github_error(status, "Could not read repository")
        branch = str(_github_json(body, "Could not read repository")
                     .get("default_branch") or "")
        if not branch:
            raise WatchedFolderError("Repository has no default branch")
    status, body = await get(
        f"/repos/{repo}/git/trees/{quote(branch, safe='')}?recursive=1",
        token, accept="application/vnd.github+json")
    if status != 200:
        raise _github_error(status, "Could not list repository files")
    tree = _github_json(body, "Could not list repository files")
    if tree.get("truncated"):
        raise WatchedFolderError(
            "Repository tree is too large for one sync; narrow the "
            "folder-in-repo scope. Previous mirror kept.")
    prefix = f"{scope}/" if scope else ""
    entries: list[RemoteEntry] = []
    skipped = 0
    total = 0
    tree_items = tree.get("tree")
    for item in tree_items if isinstance(tree_items, list) else []:
        if not isinstance(item, dict) or item.get("type") != "blob":
            continue
        path = str(item.get("path") or "")
        if prefix and not path.startswith(prefix):
            continue
        rel = path[len(prefix):] if prefix else path
        if not rel or any(part.startswith(".") for part in rel.split("/")):
            skipped += 1
            continue
        ext = rel.rsplit(".", 1)[-1].lower() if "." in rel else ""
        try:
            size = int(item.get("size") or 0)
        except (TypeError, ValueError):
            skipped += 1
            continue
        if ext not in GITHUB_SYNCABLE_EXTENSIONS or size > MAX_FILE_BYTES \
                or total + size > MAX_TOTAL_BYTES \
                or len(entries) >= MAX_FILES_PER_SYNC:
            skipped += 1
            continue
        total += size
        entries.append(RemoteEntry(rel_path=rel, sha=str(item.get("sha") or ""),
                                   size_bytes=size))
    # Fetch contents for added/changed only; any failure aborts all.
    # Stale checks pass contents=False (tree compare only).
    for entry in entries if contents else []:
        if existing_shas.get(entry.rel_path) == entry.sha and entry.sha:
            continue
        full = f"{prefix}{entry.rel_path}"
        status, body = await get(
            f"/repos/{repo}/contents/{quote(full, safe='/')}"
            f"?ref={quote(branch, safe='')}",
            token, accept="application/vnd.github.raw+json")
        if status != 200:
            raise _github_error(status, f"Could not fetch {entry.rel_path}")
        if len(body) > MAX_FILE_BYTES:
            raise WatchedFolderError(
                f"{entry.rel_path} exceeds the per-file sync cap; "
                "previous mirror kept")
        from .ingest_url import decode_body  # noqa: PLC0415

        entry.text = decode_body(body)
        entry.size_bytes = len(body)
    tree_sha = str(tree.get("sha") or "")[:12]
    return entries, skipped, f"{branch}@{tree_sha}" if tree_sha else branch


def parse_feed_entries(body: bytes) -> list[RemoteEntry]:
    """RSS 2.0 / Atom entries -> mirrored text files. Stdlib XML only;
    ElementTree does not resolve external entities. Raises
    WatchedFolderError on unparseable input (caller keeps old mirror)."""
    import xml.etree.ElementTree as ET  # noqa: PLC0415 — lazy, feed sync only

    # FIX7-SEC: refuse ENTITY declarations like the web_extract
    # feed parser — a remote feed never needs entity expansion.
    from .xml_safety import has_entity_declaration  # noqa: PLC0415

    # FIX10-SEC: encoding-aware — a UTF-16 feed slipped the raw
    # byte check and still expanded in the parser.
    if has_entity_declaration(body):
        raise WatchedFolderError(
            "That feed declares XML entities, which Sangam will "
            "not expand; previous mirror kept")
    try:
        root = ET.fromstring(body)
    except ET.ParseError:
        raise WatchedFolderError(
            "That address did not return a readable RSS/Atom feed; "
            "previous mirror kept") from None

    def local(tag: str) -> str:
        return tag.rsplit("}", 1)[-1].lower()

    def child_text(el, names) -> str:
        for child in el:
            if local(child.tag) in names and (child.text or "").strip():
                return child.text.strip()
        return ""

    items = [el for el in root.iter() if local(el.tag) in ("item", "entry")]
    entries: list[RemoteEntry] = []
    seen: set[str] = set()
    for item in items[:MAX_FEED_ENTRIES]:
        title = child_text(item, ("title",)) or "Untitled"
        link = child_text(item, ("link",))
        if not link:  # Atom link href
            for child in item:
                if local(child.tag) == "link" and child.get("href"):
                    link = child.get("href", "")
                    break
        ident = child_text(item, ("guid", "id")) or link or title
        body_text = child_text(item, ("encoded", "content", "description", "summary"))
        from .ingest_url import html_to_text  # noqa: PLC0415 — lazy

        text = "\n\n".join(part for part in (
            title, link, html_to_text(body_text) if "<" in body_text else body_text)
            if part)
        slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60] or "entry"
        rel = f"{slug}-{hashlib.sha256(ident.encode()).hexdigest()[:8]}.txt"
        if rel in seen:
            continue
        seen.add(rel)
        entries.append(RemoteEntry(
            rel_path=rel, sha=hashlib.sha256(text.encode()).hexdigest(),
            size_bytes=len(text.encode()), text=text))
    if not entries:
        raise WatchedFolderError(
            "Feed contained no entries; previous mirror kept")
    return entries


async def _fetch_feed_entries(source: WatchedFolder, fetch_fn=None):
    if fetch_fn is not None:
        body = await fetch_fn(source)
    else:
        from .ingest_url import fetch_raw_bytes  # noqa: PLC0415 — lazy

        body = await fetch_raw_bytes(source.path)
    return parse_feed_entries(body), 0, source.path[:200]


async def _sync_remote_entries(db: AsyncSession, source: WatchedFolder,  # noqa: PLR0913, PLR0912, PLR0915 — hash-diff mirror
                               entries: list[RemoteEntry], skipped: int,
                               kind: str, *, index_fn, delete_fn) -> dict:
    """Hash-diff mirror for remote entries (github/feed). All fetching
    already happened; a per-file indexing failure keeps that file's old
    hash and old text, so the next sync retries it."""
    from .models import UploadedFile  # noqa: PLC0415 — function-level (models import cycle guard)

    summary: dict = {
        "source_id": source.id, "added": 0, "changed": 0, "removed": 0,
        "unchanged": 0, "skipped": skipped, "errors": [],
        "added_paths": [], "changed_paths": [], "removed_paths": [],
    }
    rows = (await db.execute(
        _select(WatchedFile).where(WatchedFile.source_id == source.id)
    )).scalars().all()
    by_rel = {row.rel_path: row for row in rows}
    records = await _uploaded_records(db, [row.file_id for row in rows])
    seen_rels = set()
    for entry in entries:
        seen_rels.add(entry.rel_path)
        row = by_rel.get(entry.rel_path)
        if row is not None and row.sha256 == entry.sha:
            summary["unchanged"] += 1
            continue
        if entry.text is None:  # unchanged upstream but no local row: retry next sync
            summary["errors"].append(
                f"{entry.rel_path}: content not fetched; will retry next sync")
            continue
        record = records.get(row.file_id) if row is not None else None
        created = record is None
        if created:
            record = UploadedFile(
                filename=entry.rel_path, owner_id=source.user_id,
                stored_path="", extension=entry.rel_path.rsplit(".", 1)[-1].lower()
                if "." in entry.rel_path else "txt",
                size_bytes=entry.size_bytes, extracted_text=entry.text)
            db.add(record)
            await db.flush()
        chunks = 0
        if entry.text.strip():
            chunks = await asyncio.to_thread(
                index_fn, record.id, entry.text, entry.rel_path)
        if chunks == -1:
            if created:
                await db.delete(record)
                await db.flush()
            summary["errors"].append(
                f"{entry.rel_path}: indexing failed; will retry next sync")
            continue
        if not created:
            record.extracted_text = entry.text
            record.size_bytes = entry.size_bytes
            record.filename = entry.rel_path
        if row is None:
            db.add(WatchedFile(
                source_id=source.id, rel_path=entry.rel_path,
                file_id=record.id, sha256=entry.sha,
                size_bytes=entry.size_bytes, last_synced_at=_now()))
            summary["added"] += 1
            bucket = summary["added_paths"]
        else:
            row.sha256 = entry.sha
            row.size_bytes = entry.size_bytes
            row.file_id = record.id
            row.last_synced_at = _now()
            summary["changed"] += 1
            bucket = summary["changed_paths"]
        if len(bucket) < 100:
            bucket.append(entry.rel_path)
    for rel, row in by_rel.items():
        if rel in seen_rels:
            continue
        error = await _remove_missing(
            db, rel, row, delete_fn, record=records.get(row.file_id))
        if error is not None:
            summary["errors"].append(error)
        summary["removed"] += 1
        if len(summary["removed_paths"]) < 100:
            summary["removed_paths"].append(rel)
    _finish_sync(source, summary, kind, len(entries), _now())
    await db.flush()
    return summary


async def _sync_remote_source(db: AsyncSession, source: WatchedFolder, *,  # noqa: PLR0913 — injectable seams
                              index_fn, delete_fn, transport=None,
                              feed_fetch_fn=None) -> dict:
    kind = source.kind
    rows = (await db.execute(
        _select(WatchedFile).where(WatchedFile.source_id == source.id)
    )).scalars().all()
    existing_shas = {row.rel_path: row.sha256 for row in rows}
    try:
        if kind == "github":
            entries, skipped, ref = await _fetch_github_entries(
                source, existing_shas, transport=transport)
        else:
            entries, skipped, ref = await _fetch_feed_entries(
                source, fetch_fn=feed_fetch_fn)
    except Exception as exc:  # noqa: BLE001 — failure keeps old mirror
        message = str(exc)[:500]
        source.last_error = message
        source.last_synced_at = _now()
        await db.flush()
        return {"source_id": source.id, "added": 0, "changed": 0,
                "removed": 0, "unchanged": len(rows), "skipped": 0,
                "errors": [message], "kind": kind,
                "source_ref": getattr(source, "source_ref", "") or ""}
    source.source_ref = ref
    return await _sync_remote_entries(
        db, source, entries, skipped, kind,
        index_fn=index_fn, delete_fn=delete_fn)


async def _check_remote_stale(db: AsyncSession, source: WatchedFolder,
                              result: dict, *, transport=None,
                              feed_fetch_fn=None) -> dict:
    rows = (await db.execute(
        _select(WatchedFile).where(WatchedFile.source_id == source.id)
    )).scalars().all()
    stored = {row.rel_path: row.sha256 for row in rows}
    try:
        if source.kind == "github":
            entries, _skipped, ref = await _fetch_github_entries(
                source, stored, transport=transport, contents=False)
        else:
            entries, _skipped, ref = await _fetch_feed_entries(
                source, fetch_fn=feed_fetch_fn)
    except Exception as exc:  # noqa: BLE001 — recorded honestly
        result["error"] = str(exc)[:500]
        source.last_error = result["error"]
        source.last_checked_at = _now()
        await db.flush()
        return result
    current = {e.rel_path: e.sha for e in entries}
    result["added"] = sum(1 for rel in current if rel not in stored)
    result["changed"] = sum(
        1 for rel in current if rel in stored and stored[rel] != current[rel])
    result["vanished"] = sum(1 for rel in stored if rel not in current)
    result["stale_count"] = result["added"] + result["changed"] + result["vanished"]
    result["stale"] = result["stale_count"] > 0
    result["source_ref"] = ref
    source.stale_count = result["stale_count"]
    source.last_checked_at = _now()
    await db.flush()
    return result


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
