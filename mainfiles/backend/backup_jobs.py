"""backup_jobs.py — scheduled backup job type + restore verification
(Phase F P3-74, #55 K1+K2; D-P3-74-1).

Mechanism adapted from a self-hosted PaaS scheduled-backup model (cron
job type, retention count, off-machine copy, monitored recovery); no
upstream code copied, no names/branding. Credit: THIRD_PARTY_NOTICES.md
+ ADAPTED_CODE_REGISTER.md A106.

Local-first honest equivalent: SQLite online-backup snapshot + Chroma
directory copy into ``sangam-backup-<ts>-<id>/`` under a user-chosen
folder (no S3, no Docker, no database servers). Sources are only ever
copied, never moved or deleted. Retention prunes ONLY folders matching
the backup naming pattern AND carrying a manifest with the Sangam
marker. A backup only counts when a restore was proven: verification
copies the snapshot DB into a scratch dir, opens it, runs
``integrity_check`` and compares every table row count with the
manifest; Chroma files are hash-verified against the manifest.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import uuid
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from sqlalchemy import desc, func, select

from .config import BASE_DIR, DATA_HOME, settings

# P40-PERF: tables live in the light backup_models module (startup
# registration must not compile this module); re-exported
# identical so existing importers are unchanged.
from .backup_models import (  # noqa: F401,E402
    BackupRun,
)

MANIFEST_MARKER = "sangam_backup"
BACKUP_PREFIX = "sangam-backup-"
DEFAULT_RETENTION = 7
MAX_RETENTION = 100


def backup_out(row: BackupRun) -> dict:
    return {
        "id": row.id, "automation_id": row.automation_id, "status": row.status,
        "destination": row.destination, "path": row.path,
        "verified": bool(row.verified), "verify_detail": row.verify_detail,
        "size_bytes": row.size_bytes or 0, "pruned_count": row.pruned_count or 0,
        "error": row.error,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "finished_at": row.finished_at.isoformat() if row.finished_at else None,
    }


def default_destination() -> Path:
    # Frozen desktop points this at SangamData/history/backups:
    # BASE_DIR is the bundle _internal folder there, so the default
    # put backups inside the program folder (lost on update).
    # RI-D: otherwise follow the ONE data home — with a custom
    # SANGAM_DATA_HOME the default still pointed into the program
    # folder, away from the data it backs up. DATA_HOME equals
    # BASE_DIR in the default layout, so nothing moves there.
    override = os.environ.get("SANGAM_BACKUP_DIR", "").strip()
    if override:
        chosen = Path(override).expanduser()
        # RM-D: a relative override resolves against the data
        # home, never the program folder (see the destination
        # validation below).
        return chosen if chosen.is_absolute() else DATA_HOME / chosen
    return DATA_HOME / "history" / "backups"


def live_db_path() -> Path | None:
    """The live SQLite file from DATABASE_URL, or None (in-memory/other)."""
    url = str(settings.DATABASE_URL)
    if not url.startswith("sqlite"):
        return None
    parsed = urlparse(url)
    path = unquote(parsed.path or "")
    if not path or path == "/:memory:" or ":memory:" in url:
        return None
    # sqlite+aiosqlite:////abs/path -> path=/abs/path; relative forms keep
    # their leading slash stripped only when the URL was relative (///rel).
    if url.startswith(("sqlite:///", "sqlite+aiosqlite:///")) and not url.startswith(
            ("sqlite:////", "sqlite+aiosqlite:////")):
        path = path.lstrip("/")
    return Path(path)


def live_chroma_dir() -> Path:
    env = os.environ.get("CHROMA_DB_PATH")
    return Path(env) if env else BASE_DIR / ".chromadb"


def validate_backup_destination(destination: Any,
                                chroma_dir: Path | None = None) -> str | None:
    """P51B120-D: validate-first, plain, no side effects.

    A mistyped destination (a file, the drive root, inside
    Sangam's own search index, pasted control characters, an
    unknown ``~user``) used to start a backup anyway: a failed
    row in Recent backups and a "Backup failed" notification for
    what was only a typing mistake — and a NUL byte leaked the
    raw text "embedded null byte". Only provably-wrong
    destinations are refused here; a folder that does not exist
    yet (or a removable drive not plugged in while saving a
    scheduled backup) is fine — it is created/checked at run
    time, where a real failure is still recorded."""
    if destination is None:
        return None
    if not isinstance(destination, str):
        return ("Choose a folder for the backup — "
                "nothing was backed up.")
    text = destination.strip()
    if not text:
        return None  # blank means Sangam's default backup folder
    if len(text) > 1000 or any(ord(ch) < 32 or ord(ch) == 127
                               for ch in text):
        return ("That destination does not look like a folder path. "
                "Type or paste a plain folder path and try again — "
                "nothing was backed up.")
    try:
        expanded = Path(text).expanduser()
    except RuntimeError:
        expanded = Path(text)  # unknown ~user: refused below
    if str(expanded).startswith("~"):
        return ("Sangam could not find that home folder. Use the "
                "full folder path instead — nothing was backed up.")
    # RM-D: a short/relative name ("backups", "./backups") used to
    # resolve against the backend's working folder — the Sangam
    # program folder in both launchers — so the copy landed where
    # an update or reinstall could remove it, the exact hazard the
    # default destination was moved away from. Only a full path
    # (or blank for Sangam's own backup folder) is accepted.
    # Windows drive/UNC forms count as full paths even when this
    # check runs on another OS; a drive-relative "C:backups" does
    # not (it depends on that drive's current folder).
    windows_full = (
        len(text) >= 3 and text[1] == ":" and text[2] in "\\/"
        and text[0].isalpha()) or text.startswith("\\\\")
    if not expanded.is_absolute() and not windows_full:
        return ("Type the full folder path for the backup, or leave "
                "it blank for Sangam's own backup folder. A short "
                "name would put the backup inside Sangam's program "
                "folder, where an update could remove it — "
                "nothing was backed up.")
    try:
        resolved = expanded.resolve()
    except (OSError, RuntimeError, ValueError):
        return ("That destination does not look like a folder path. "
                "Type or paste a plain folder path and try again — "
                "nothing was backed up.")
    if resolved == Path(resolved.anchor):
        return ("Choose a folder for the backup, not the whole "
                "drive. Nothing was backed up.")
    chroma_resolved = (Path(chroma_dir) if chroma_dir
                       else live_chroma_dir()).expanduser().resolve()
    if resolved == chroma_resolved or chroma_resolved in resolved.parents:
        return ("That folder is inside Sangam's own search index, "
                "so the backup would copy itself. Choose a folder "
                "outside it — nothing was backed up.")
    # The destination itself, or the nearest part of it that
    # already exists, being a file means no folder can be made
    # there (a symlink to a file counts: resolve() followed it).
    probe = resolved
    while not probe.exists() and probe.parent != probe:
        probe = probe.parent
    if probe.exists() and not probe.is_dir():
        return ("That destination is a file, not a folder. Choose a "
                "folder for backups and try again — nothing was "
                "backed up.")
    # P51B124-A: backing up inside an existing backup folder
    # nested the new backup inside the old one, so the old
    # backup's folder changed while its restore check still
    # passed. Refuse before anything is written.
    for ancestor in (resolved, *resolved.parents):
        if not ancestor.name.startswith(BACKUP_PREFIX):
            continue
        manifest = ancestor / "manifest.json"
        try:
            if manifest.is_file() and \
                    manifest.stat().st_size <= 10_000_000:
                parsed = json.loads(
                    manifest.read_text(encoding="utf-8"))
                if isinstance(parsed, dict) and \
                        parsed.get(MANIFEST_MARKER) == 1:
                    return ("That folder is inside an existing "
                            "backup. Choose a folder outside "
                            "it — nothing was backed up.")
        except (ValueError, OSError, RecursionError):
            continue
    return None


def validate_backup_config(config: Any) -> str | None:
    if config is None:
        return None
    if not isinstance(config, dict):
        return ("These backup settings could not be read. "
                "Open the automation and save it again.")
    destination_error = validate_backup_destination(
        config.get("destination", ""))
    if destination_error is not None:
        return destination_error
    retention = config.get("retention", DEFAULT_RETENTION)
    if not isinstance(retention, int) or isinstance(retention, bool) \
            or not 1 <= retention <= MAX_RETENTION:
        return (f"Keep between 1 and {MAX_RETENTION} backups — "
                "enter a whole number in that range.")
    verify = config.get("verify", True)
    if not isinstance(verify, bool):
        return ("Choose yes or no for checking the backup "
                "after it is made.")
    return None


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _table_counts(db_file: Path) -> dict[str, int]:
    conn = sqlite3.connect(f"{db_file.resolve().as_uri()}?mode=ro", uri=True)
    try:
        tables = [r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        # P13-STRESS: quote-escape table names — a table named a"b
        # made verify report a false "could not be opened".
        return {t: conn.execute(
            'SELECT COUNT(*) FROM "' + t.replace('"', '""') + '"'
        ).fetchone()[0] for t in tables}
    finally:
        conn.close()


_SQLITE_SIDECAR_SUFFIXES = ("-wal", "-shm", "-journal")


def _is_sqlite_file(path: Path) -> bool:
    try:
        with path.open("rb") as fh:
            return fh.read(16) == b"SQLite format 3\x00"
    except OSError:
        return False


def _snapshot_db(source: Path, dest: Path) -> None:
    """Consistent online backup of a live SQLite DB (never moves source).

    KF-08: the backup API reads committed WAL frames, so WAL-only
    rows are included; the snapshot is then switched out of WAL
    mode so it is one self-contained file. A WAL-mode snapshot
    would grow ``-wal``/``-shm`` sidecars whenever it is opened
    (unmanifested, hash-breaking, and lost if only the main file
    is copied onward)."""
    src = sqlite3.connect(f"{source.resolve().as_uri()}?mode=ro",
                          uri=True, timeout=30)
    try:
        dst = sqlite3.connect(str(dest), timeout=30)
        try:
            src.backup(dst)
            dst.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            dst.execute("PRAGMA journal_mode=DELETE")
        finally:
            dst.close()
    finally:
        src.close()
    for suffix in _SQLITE_SIDECAR_SUFFIXES:
        Path(str(dest) + suffix).unlink(missing_ok=True)


def _copy_chroma_tree(source: Path, dest: Path) -> None:
    """Copy the search-index tree, snapshotting any SQLite file.

    KF-08: a raw copytree carried ``chroma.sqlite3`` plus its live
    ``-wal``/``-shm`` — the main file alone lost WAL-only rows, the
    ``-shm`` is volatile process state whose hash breaks on first
    open, and main/WAL copied at different instants can disagree.
    SQLite files go through the online-backup snapshot (single
    file, WAL rows included) and their sidecars are not copied;
    every other file is copied as-is."""
    dest.mkdir(parents=True)
    for path in sorted(source.rglob("*")):
        target = dest / path.relative_to(source)
        if path.is_dir():
            target.mkdir(parents=True, exist_ok=True)
            continue
        if path.name.endswith(_SQLITE_SIDECAR_SUFFIXES):
            suffix = next(s for s in _SQLITE_SIDECAR_SUFFIXES
                          if path.name.endswith(s))
            base = Path(str(path)[: -len(suffix)])
            if base.is_file() and _is_sqlite_file(base):
                continue  # snapshot of the base file carries its WAL
        if _is_sqlite_file(path):
            _snapshot_db(path, target)
        else:
            shutil.copy2(path, target)


def verify_backup_folder(folder: Path) -> tuple[bool, str]:  # noqa: PLR0912 — each integrity check is a branch
    """Restore-into-scratch verification of an existing backup folder.

    Copies the snapshot DB to a scratch dir, opens it, integrity-checks
    it and compares table row counts to the manifest; hash-verifies
    every manifest file. Returns (ok, human detail)."""
    folder = Path(folder)
    # P51B120-D: plain verify states. The detail is read by the
    # owner in Settings; it used to say "manifest.json has no
    # Sangam backup marker", "hash mismatch chromadb/x.bin" and
    # "row counts differ for: users" — and a deleted/moved folder
    # was reported as "not a Sangam backup folder".
    if not folder.is_dir():
        return False, ("That backup folder could not be found — it "
                       "may have been moved or deleted. Run a new "
                       "backup.")
    manifest_path = folder / "manifest.json"
    if not manifest_path.is_file():
        return False, ("That folder is not a complete Sangam backup "
                       "— its backup record is missing. Run a new "
                       "backup.")
    if manifest_path.stat().st_size > 10_000_000:
        return False, ("This backup's record is damaged or "
                       "incomplete. Run a new backup.")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (ValueError, OSError, RecursionError):
        # P51B105-D: plain state — the raw JSON/OS error text told
        # the owner nothing about what to do.
        return False, ("This backup folder is damaged or incomplete "
                       "— its backup record could not be read. Run "
                       "a new backup.")
    if not isinstance(manifest, dict) or manifest.get(MANIFEST_MARKER) != 1:
        return False, ("That folder is not a Sangam backup — its "
                       "backup record does not belong to Sangam. "
                       "Run a new backup.")
    problems: list[str] = []
    files = manifest.get("files", [])
    if not isinstance(files, list) or len(files) > 100_000:
        return False, ("This backup's record is damaged or "
                       "incomplete. Run a new backup.")
    folder_resolved = folder.resolve()
    seen_paths: set[str] = set()
    for entry in files:
        if not isinstance(entry, dict):
            problems.append("this backup's record is damaged")
            continue
        rel = entry.get("path", "")
        # P12-STRESS: a hand-edited manifest must not point verify at
        # files outside the backup folder (hash/copy of arbitrary paths).
        target = (folder / rel).resolve() if isinstance(rel, str) else folder
        # P51B124-A: the saved file's name never echoes — it
        # comes from the backup record, which a hand edit
        # could poison with anything. Duplicate entries and
        # size/checksum-shape damage are named plainly too.
        if not isinstance(rel, str) or not rel or rel in seen_paths:
            problems.append("this backup's record is damaged")
            continue
        seen_paths.add(rel)
        if folder_resolved not in target.parents:
            problems.append("the backup record points outside the "
                            "backup folder")
        elif rel.endswith("-shm"):
            # KF-08: a -shm is a volatile WAL index (older backups
            # raw-copied it); it holds no unique data and changes
            # on any open, so its hash can never prove anything.
            continue
        elif not target.is_file():
            problems.append("a saved file is missing")
        elif not isinstance(entry.get("sha256"), str) \
                or len(entry["sha256"]) != 64 \
                or _sha256(target) != entry.get("sha256") \
                or (isinstance(entry.get("size"), int)
                    and entry["size"] != target.stat().st_size):
            problems.append("a saved file has changed since the "
                            "backup")
    database = manifest.get("database")
    if not isinstance(database, dict):
        database = {}
    db_rel = database.get("path", "sangam.db")
    snapshot = (folder / db_rel).resolve() if isinstance(db_rel, str) else folder
    if folder_resolved not in snapshot.parents:
        problems.append("the backup record points outside the "
                        "backup folder")
        snapshot = folder / "__missing__"
    if snapshot.is_file():
        scratch = Path(tempfile.mkdtemp(prefix="sangam-backup-verify-"))
        try:
            restored = scratch / "restored.db"
            shutil.copy2(snapshot, restored)
            # KF-08: an older backup may carry sangam.db-wal with
            # committed rows the main file lacks; restore it too
            # (the -shm index is rebuilt by SQLite, never copied).
            wal_sidecar = Path(str(snapshot) + "-wal")
            if wal_sidecar.is_file():
                shutil.copy2(wal_sidecar, Path(str(restored) + "-wal"))
            conn = sqlite3.connect(f"{restored.resolve().as_uri()}?mode=ro", uri=True)
            try:
                integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
            finally:
                conn.close()
            if integrity != "ok":
                problems.append("the saved database is damaged")
            counts = _table_counts(restored)
            expected = database.get("table_counts", {})
            if not isinstance(expected, dict):
                problems.append("this backup's record is damaged")
                expected = {}
            if counts != expected:
                problems.append("the saved database does not match "
                                "its backup record")
        except OSError as exc:
            # P13-STRESS: disk-full copying the snapshot to scratch is
            # a verify failure to report, not an exception to raise.
            # P51B120-D: say plainly when it is the disk, not the
            # backup, so the owner frees space instead of
            # distrusting a good backup.
            if exc.errno == 28 or "no space" in str(exc).lower():
                problems.append("there is not enough free space to "
                                "check this backup — free some "
                                "space and check again")
            else:
                problems.append("the saved database could not be "
                                "checked — this backup may be damaged")
        except sqlite3.Error:
            problems.append("the saved database could not be "
                            "checked — this backup may be damaged")
        finally:
            shutil.rmtree(scratch, ignore_errors=True)
    else:
        problems.append("the saved database is missing")
    if problems:
        # De-duplicated, plain, and always ends with the next step.
        unique = list(dict.fromkeys(problems))
        return False, ("; ".join(unique[:5])[:900]
                       + ". Run a new backup.")
    table_counts = database.get("table_counts", {})
    tables = len(table_counts) if isinstance(table_counts, dict) else 0
    files = len(files)
    return True, (f"Restore verified: the saved database opens "
                  f"cleanly, its {tables} table"
                  f"{'' if tables == 1 else 's'} "
                  f"{'matches' if tables == 1 else 'match'} the backup "
                  f"record, and {files} saved file"
                  f"{'' if files == 1 else 's'} "
                  f"{'is' if files == 1 else 'are'} unchanged.")


# FIX6-REL: a backup is built in a ``.partial`` folder and renamed
# to its final name only once the manifest is complete, so a crash
# mid-backup never leaves a folder that looks finished. A partial
# older than this is a crash leftover (a live backup refreshes its
# folder mtime as files land); younger partials may belong to a
# backup running right now in another process and are left alone.
PARTIAL_SUFFIX = ".partial"
_STALE_PARTIAL_SECONDS = 24 * 3600


def _prune_retention(destination: Path, retention: int, keep: Path) -> int:
    """Delete oldest Sangam backup folders beyond retention. Only
    folders matching the naming pattern AND carrying a marked manifest
    are ever removed; anything else in the destination is untouched.
    Stale ``.partial`` crash leftovers (FIX6-REL) are removed too —
    before, a half-written folder had no manifest, so pruning
    ignored it forever and the disk grew. One un-deletable folder
    (locked file, vanished mid-scan) no longer sinks the prune or
    the successful backup that triggered it."""
    import time as _time

    candidates = []
    pruned = 0
    try:
        children = list(destination.iterdir())
    except OSError:
        return 0
    for child in children:
        try:
            if not child.is_dir() or not child.name.startswith(BACKUP_PREFIX):
                continue
        except OSError:
            continue
        if child.name.endswith(PARTIAL_SUFFIX):
            try:
                age = _time.time() - child.stat().st_mtime
            except OSError:
                continue
            if age > _STALE_PARTIAL_SECONDS:
                try:
                    shutil.rmtree(child)
                    pruned += 1
                except OSError:
                    pass  # next prune retries; never sink this backup
            continue
        manifest = child / "manifest.json"
        try:
            if manifest.stat().st_size > 10_000_000:
                continue
            parsed = json.loads(manifest.read_text(encoding="utf-8"))
            marked = isinstance(parsed, dict) and parsed.get(MANIFEST_MARKER) == 1
        except (ValueError, OSError, RecursionError):
            # P12-STRESS: a corrupt neighbour manifest must not sink
            # the backup that just succeeded (prune runs after verify).
            marked = False
        if marked:
            candidates.append(child)

    def _mtime(path: Path) -> tuple[int, str]:
        try:
            return path.stat().st_mtime_ns, path.name
        except OSError:
            return 0, path.name

    candidates.sort(key=_mtime, reverse=True)
    for stale in candidates[retention:]:
        try:
            if stale.resolve() == keep.resolve():
                continue
            shutil.rmtree(stale)
        except OSError:
            continue  # locked/vanished: next prune retries
        pruned += 1
    return pruned


def create_backup(*, destination: Path, retention: int = DEFAULT_RETENTION,
                  verify: bool = True, db_path: Path | None = None,
                  chroma_dir: Path | None = None) -> dict:
    """Create one backup folder. Synchronous (call via to_thread).
    Raises ValueError/OSError with an honest message on failure; a
    verification failure returns ok=False with the folder kept."""
    source_db = Path(db_path) if db_path else live_db_path()
    source_chroma = Path(chroma_dir) if chroma_dir else live_chroma_dir()
    # P51B120-D: the same validate-first plain refusals for direct
    # and scheduled callers (a scheduled destination that became
    # a file still records a failed run — with plain words, never
    # "embedded null byte"). Resolving also anchors a relative
    # destination: the result, list and notification now always
    # name the full folder, so the owner can actually find it
    # (a relative path was reported as-is, relative to wherever
    # the desktop app happened to start).
    if not str(destination).strip():
        raise ValueError("Choose a folder for the backup — "
                         "nothing was backed up.")
    destination_error = validate_backup_destination(
        str(destination), chroma_dir=source_chroma)
    if destination_error is not None:
        raise ValueError(destination_error)
    destination = Path(destination).expanduser().resolve()
    # P51B124-A: direct/scheduled callers bypass the route
    # check — a retention of 0/negative would prune every
    # marked backup except the new one. Validate first,
    # before any folder is made.
    if not isinstance(retention, int) \
            or isinstance(retention, bool) \
            or not 1 <= retention <= MAX_RETENTION:
        raise ValueError(
            f"Keep between 1 and {MAX_RETENTION} backups — "
            "enter a whole number in that range. Nothing was "
            "backed up.")
    if not isinstance(verify, bool):
        raise ValueError(
            "Choose yes or no for checking the backup after "
            "it is made. Nothing was backed up.")
    if source_chroma.is_dir():
        # A link inside the search index used to copy its
        # target — a file outside Sangam — into the backup.
        # Refuse before writing anything; the owner removes
        # the link or backs up without it.
        for path in source_chroma.rglob("*"):
            if path.is_symlink() or not (
                    path.is_file() or path.is_dir()):
                raise ValueError(
                    "Sangam's search index contains a link or "
                    "special file, so the backup was not "
                    "made. Nothing was backed up.")
    if source_db is None:
        # P51B15-B: plain state — this error reaches the
        # customer, and named a raw environment variable.
        raise ValueError("There is no database file to back up in "
                         "this setup — nothing was backed up.")
    if not source_db.is_file():
        raise ValueError("Sangam's database file could not be "
                         "found, so there is nothing to back up. "
                         "Nothing was backed up.")
    destination.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    folder = destination / f"{BACKUP_PREFIX}{stamp}-{uuid.uuid4().hex[:8]}"
    # FIX6-REL: build under a .partial name and rename to the final
    # name only when complete (manifest included). A crash anywhere
    # before the rename leaves an obviously-unfinished partial that
    # retention pruning reclaims once stale, never a folder that
    # looks like a backup but is not.
    work = folder.with_name(folder.name + PARTIAL_SUFFIX)
    work.mkdir(parents=True)
    # FIX9-SEC: a backup holds the full database (password hash,
    # encrypted provider keys). Keep the folder owner-only on POSIX
    # so other local accounts cannot read it; the renamed final
    # folder inherits the mode. Best-effort: Windows ACLs are left
    # to the OS and a chmod failure must not lose the backup.
    if os.name == "posix":
        with suppress(OSError):
            work.chmod(0o700)
    try:
        snapshot = work / "sangam.db"
        _snapshot_db(source_db, snapshot)
        if os.name == "posix":
            with suppress(OSError):
                snapshot.chmod(0o600)
        chroma_present = source_chroma.is_dir()
        if chroma_present:
            _copy_chroma_tree(source_chroma, work / "chromadb")
        # KF-08: count before hashing, so nothing that opens the
        # snapshot can change a file after its hash was taken.
        table_counts = _table_counts(snapshot)
        files = []
        size = 0
        for path in sorted(work.rglob("*")):
            if path.is_file():
                files.append({"path": str(path.relative_to(work)),
                              "sha256": _sha256(path), "size": path.stat().st_size})
                size += path.stat().st_size
        manifest = {
            MANIFEST_MARKER: 1,
            "created_at": datetime.now(UTC).isoformat(),
            "database": {"path": "sangam.db", "table_counts": table_counts},
            "chromadb_present": chroma_present,
            "files": files,
        }
        # Atomic manifest: write beside, then replace, so a crash
        # cannot leave a torn manifest in a finished-looking folder.
        manifest_tmp = work / "manifest.json.tmp"
        manifest_tmp.write_text(
            json.dumps(manifest, indent=2), encoding="utf-8")
        os.replace(manifest_tmp, work / "manifest.json")
        size += (work / "manifest.json").stat().st_size
        os.rename(work, folder)
    except Exception:
        # A half-written folder must not look like a backup: remove the
        # folder we just created (never any source data).
        shutil.rmtree(work, ignore_errors=True)
        raise
    verified, detail = (False, "Restore was not checked for this backup.")
    if verify:
        verified, detail = verify_backup_folder(folder)
    ok = verified or not verify
    pruned = _prune_retention(destination, retention, folder) if ok else 0
    return {"ok": ok, "path": str(folder), "destination": str(destination),
            "verified": verified, "verify_detail": detail,
            "size_bytes": size, "pruned_count": pruned,
            "chromadb_present": chroma_present,
            "error": None if ok else (
                "The backup was saved, but its restore check "
                f"failed: {detail}")}


def plain_backup_error(exc: Exception) -> str:
    """P51B105-D: the failure text the owner reads (status line,
    recent-backups list, notification) in plain words. It used to be
    ``f"{type(exc).__name__}: {exc}"`` — "FileExistsError: [Errno 17]
    File exists: ..." for the common mistake of picking a file as
    the destination folder."""
    if isinstance(exc, ValueError):
        # create_backup's own refusals are plain sentences and
        # pass through; any other ValueError (a codec error, a
        # raw library message with a path/echo) must not.
        text = " ".join(str(exc).split())
        lowered = text.lower()
        if (8 <= len(text) <= 400 and text[-1:] in ".!"
                and not any(word in lowered for word in (
                    "errno", "traceback", "codec", "surrogate",
                    "exception", "sqlite", "://", "/home/",
                    "/tmp/", "/var/", "[redacted]"))
                and "\\" not in text):
            return text
        return ("Sangam could not write the backup there. "
                "Check the folder exists, has free space, and "
                "can be written to, then try again — nothing "
                "was backed up.")
    if isinstance(exc, (FileExistsError, NotADirectoryError)):
        return ("That destination is a file, not a folder. Choose a "
                "folder for backups and try again — nothing was backed up.")
    if isinstance(exc, PermissionError):
        return ("Sangam cannot write to that folder (permission refused). "
                "Choose another folder, or allow writing there, and try "
                "again — nothing was backed up.")
    if isinstance(exc, FileNotFoundError):
        return ("That destination folder could not be found or created. "
                "Check the path and try again — nothing was backed up.")
    if isinstance(exc, OSError) and exc.errno == 28:  # ENOSPC
        return ("There is not enough free space for this backup. Free "
                "some space or choose another folder and try again — "
                "nothing was backed up.")
    return ("Sangam could not write the backup there. Check the folder "
            "exists, has free space, and can be written to, then try "
            "again — nothing was backed up.")


async def run_backup(db: Any, *, user_id: str, automation_id: str | None = None,
                     config: dict | None = None) -> dict:
    """Record + execute one backup. Caller records the notification
    (manual route: backup_completed/failed; automation: event override).
    Flushes/commits the BackupRun row itself so a failure is durable."""

    config = config if isinstance(config, dict) else {}
    raw_destination = config.get("destination")
    destination = (raw_destination.strip()
                   if isinstance(raw_destination, str)
                   and raw_destination.strip()
                   else str(default_destination()))
    # P51B124-A: a damaged scheduled config (retention as
    # text, verify as "false", destination as an object)
    # used to crash before any row existed or coerce into
    # the opposite choice. Record one plain failed run.
    config_error = validate_backup_config(config)
    retention = config.get("retention", DEFAULT_RETENTION)
    verify = config.get("verify", True)
    row = BackupRun(id=f"bkp-{uuid.uuid4().hex[:12]}", user_id=user_id,
                    automation_id=automation_id, status="running",
                    destination=destination)
    db.add(row)
    await db.commit()
    if config_error is not None:
        row.status = "failed"
        row.error = config_error
        row.finished_at = datetime.now(UTC)
        await db.commit()
        return {"ok": False, "path": None,
                "destination": destination, "verified": False,
                "verify_detail": None, "size_bytes": 0,
                "pruned_count": 0, "error": config_error,
                "id": row.id, "status": row.status}
    try:
        result = await asyncio.to_thread(
            create_backup, destination=Path(destination),
            retention=retention, verify=verify)
    except Exception as exc:  # noqa: BLE001 — recorded as a failed backup
        result = {"ok": False, "path": None, "destination": destination,
                  "verified": False, "verify_detail": None, "size_bytes": 0,
                  "pruned_count": 0, "error": plain_backup_error(exc)}
    row.status = "succeeded" if result["ok"] else "failed"
    row.path = result.get("path")
    row.verified = bool(result.get("verified"))
    row.verify_detail = result.get("verify_detail")
    row.size_bytes = int(result.get("size_bytes") or 0)
    row.pruned_count = int(result.get("pruned_count") or 0)
    row.error = result.get("error")
    row.finished_at = datetime.now(UTC)
    await db.commit()
    return {**result, "id": row.id, "status": row.status}


# FIX6-REL: a backup still ``running`` after this long belongs to a
# process that died (or a disk so slow the run is indistinguishable
# from dead); the row must stop lying. Generous on purpose — a
# large library on a weak disk legitimately takes a while, and a
# second Sangam process starting up must not falsely fail the
# first process's live backup.
_STALE_BACKUP_RUN_HOURS = 6


async def reconcile_stale_backup_runs(db: Any) -> int:
    """Mark crash-orphaned ``running`` backup rows failed (FIX6-REL).

    Workflow/agent/crew runs already reconcile on startup; backup
    runs did not, so a crash mid-backup left a ``running`` row
    forever. Only rows older than the stale window are touched,
    each by a conditional update (a run that finished meanwhile
    wins), with plain words. Commits; returns the count."""
    from sqlalchemy import update

    cutoff = datetime.now(UTC).replace(tzinfo=None) - timedelta(
        hours=_STALE_BACKUP_RUN_HOURS)
    # FIX20-SPEED: one conditional UPDATE — was a full-entity load
    # of every running row plus one UPDATE per stale row (200
    # stale = 201 queries, measured). created_at is stored naive
    # UTC, so the cutoff compares in SQL exactly as the old
    # per-row check did (NULL created_at never matches, as before).
    result = await db.execute(
        update(BackupRun)
        .where(BackupRun.status == "running",
               BackupRun.created_at.is_not(None),
               BackupRun.created_at <= cutoff)
        .values(
            status="failed",
            error=("Backup was interrupted (Sangam stopped while "
                   "it was running), so it did not finish. Run "
                   "the backup again."),
            finished_at=datetime.now(UTC))
        .execution_options(synchronize_session=False))
    reconciled = result.rowcount or 0
    if reconciled:
        await db.commit()
    return reconciled


async def list_backups(db: Any, user_id: str, limit: int = 50,
                       offset: int = 0) -> list[BackupRun]:
    return list((await db.execute(
        select(BackupRun).where(BackupRun.user_id == user_id)
        .order_by(desc(BackupRun.created_at), desc(BackupRun.id))
        .offset(max(0, offset))
        .limit(max(1, min(limit, 100))))).scalars().all())


async def count_backups(db: Any, user_id: str) -> int:
    """RU-D: exact owner total, so the Backups screen can say
    "Showing 10 of 13" instead of silently hiding older copies
    past its first page."""
    return int((await db.execute(
        select(func.count()).select_from(BackupRun)
        .where(BackupRun.user_id == user_id))).scalar_one())
