"""json_store.py — locked, atomic read-modify-write for small JSON stores
(D-OPT9-3).

Three stores had the same lost-update race: the hook approval queue
(``hook_monitor.ApprovalQueue``), the phone-approval tokens
(``phone_approval.PhoneApprovalStore``), and the hive breaker state
(``api_routes.deep_routes._breaker_level``). Each loaded its file once,
mutated an in-memory copy, and persisted a whole-file tmp+replace — and
the HTTP routes build a FRESH store per request, so two concurrent
requests (or the hook-monitor CLI process vs the server) each loaded,
mutated their own copy, and persisted: last writer wins, the other's
approval / token / breaker beat is silently lost. The breaker writer
was worse still: plain ``read_text`` + plain ``write_text``, no
tmp+rename at all.

This module is the one fix for all three. ``atomic_update`` serialises
writers at two levels and makes the read-modify-write one indivisible
step:

- In-process: one ``threading.RLock`` per resolved path, so threads in
  this process (two concurrent HTTP requests) cannot interleave.
- Cross-process: an exclusive lock on a ``<path>.lock`` sidecar
  (``fcntl.flock`` on Unix, ``msvcrt.locking`` on Windows —
  FIX10-PERF: Windows has no ``fcntl``, so the cross-process half
  silently vanished on the owner's laptop and the CLI-vs-server
  lost-update race was back), so the hook-monitor CLI process and
  the server cannot interleave either. Where neither primitive
  exists the thread lock still applies and the cross-process half
  is skipped (documented, not silent).
- Inside both locks the file is re-read fresh, the caller's mutation
  runs against that fresh state, and the result is written to a
  unique tmp file in the same directory + ``fsync`` + ``os.replace``
  + directory ``fsync`` — so a reader (or a crash mid-write) sees
  the old complete file or the new complete file, never a torn one,
  and two writers can never share a tmp name.

Readers need no lock: ``os.replace`` is atomic, so a plain read sees
one complete generation or the other. A missing file yields the
caller's ``default``; a corrupt (unparseable / wrong-shape) file also
yields ``default`` — the stores' existing "corrupt store starts
empty" behaviour, preserved deliberately.

The lock file is created on demand next to the store and never
deleted (it is tiny and re-used by every later writer). Locks are
always released (``try/finally``); a failure to create the lock file
(e.g. a read-only directory) degrades to the thread lock alone rather
than failing the write.
"""

from __future__ import annotations

import json
import os
import threading
import uuid
import weakref
from collections import OrderedDict
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from typing import Any

try:
    import fcntl
except ImportError:  # pragma: no cover - non-Unix platforms
    fcntl = None  # type: ignore[assignment]

try:
    import msvcrt
except ImportError:  # pragma: no cover - non-Windows platforms
    msvcrt = None  # type: ignore[assignment]


def _file_lock(fd: int) -> None:
    """Take the exclusive cross-process lock on an open lock-file fd.

    ``msvcrt.locking`` locks a byte range from the current position
    and, in ``LK_LOCK`` mode, retries for ~10 s before raising —
    the stores' critical sections are milliseconds, so a timeout
    here means a wedged holder; the caller degrades to the thread
    lock rather than failing the write.
    """
    if fcntl is not None:
        fcntl.flock(fd, fcntl.LOCK_EX)
    elif msvcrt is not None:  # pragma: no cover - Windows only
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_LOCK, 1)


def _file_unlock(fd: int) -> None:
    if fcntl is not None:
        fcntl.flock(fd, fcntl.LOCK_UN)
    elif msvcrt is not None:  # pragma: no cover - Windows only
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)

# Per-path process-wide locks, keyed by resolved absolute path.
# FIX24-SPEED: weak values — the registry held one RLock (and its
# resolved-path string) for every distinct store path ever touched,
# for the process life (20,000 seeded paths retained 20,000 locks).
# Callers hold the returned lock for the whole critical section
# (``with _lock_for(p):`` / a local), so while any writer is inside
# or waiting on the lock object it stays alive and every concurrent
# caller for the same path gets that same object; once the last
# holder drops it, the entry evaporates and the next writer mints a
# fresh, uncontended lock — identical mutual exclusion, bounded
# memory. The registry lock still serialises get-or-create, so two
# racing first writers cannot mint two locks for one path.
_registry_lock = threading.Lock()
_path_locks: weakref.WeakValueDictionary[str, threading.RLock] = (
    weakref.WeakValueDictionary())


def _lock_for(path: Path) -> threading.RLock:
    """The process-wide lock for one store path (shared while held)."""
    # resolve() is non-strict: the same key before and after the file
    # is created, so two lock objects can never guard one store.
    key = str(Path(path).resolve())
    with _registry_lock:
        lock = _path_locks.get(key)
        if lock is None:
            lock = threading.RLock()
            _path_locks[key] = lock
        return lock


# FIX9-SPEED: stores are small (approval queue, phone tokens,
# breaker state, presets). A file grown past this is corrupt or
# planted; reading it whole on every access was an unbounded
# memory load. Oversize reads as corrupt (the documented
# "corrupt store starts empty" behaviour).
_MAX_STORE_BYTES = 32 * 1024 * 1024


def read_json(path: str | Path, default: Any) -> Any:
    """Read a JSON store file; missing or corrupt yields ``default``.

    Safe for concurrent readers: writers publish via atomic rename,
    so this sees one complete generation or the other, never a torn
    file. Returns ``default`` (not a copy) when the file is absent
    or unparseable — callers treat that as "empty store".
    """
    try:
        with Path(path).open("rb") as fh:
            raw = fh.read(_MAX_STORE_BYTES + 1)
        if len(raw) > _MAX_STORE_BYTES:
            return default
        return json.loads(raw.decode("utf-8"))
    except (json.JSONDecodeError, OSError, ValueError, RecursionError):
        return default


# FIX23-SPEED: parsed-store cache for read-mostly stores whose
# whole file is re-parsed to fetch one entry (artifact reproduce
# manifests / render checks: 2,000 entries measured ~9 MB and
# ~80-100 ms of parse per artifact open, on the event loop).
# Keyed by (resolved path, inode, mtime_ns, size): every
# atomic_update publishes via tmp+replace, so a write is a new
# inode and never serves the old generation. Bounded entries and
# accounted raw bytes; callers must treat the result as read-only
# (copy the entry they hand out).
_PARSED_CACHE_MAX_ENTRIES = 4
_PARSED_CACHE_MAX_BYTES = 64 * 1024 * 1024
_parsed_cache: OrderedDict[str, tuple[int, int, int, Any]] = OrderedDict()
_parsed_cache_bytes = 0
_parsed_cache_lock = threading.Lock()


def read_json_cached(path: str | Path, default: Any) -> Any:  # noqa: PLR0911 — guard clauses, one per corrupt/missing shape
    """``read_json`` with a stat-validated parsed cache.

    Missing/corrupt/oversize yields ``default`` exactly as
    ``read_json`` (and is not cached, so a repaired store is
    picked up on the next read). The returned object is shared —
    do not mutate it.
    """
    global _parsed_cache_bytes  # noqa: PLW0603 — bounded module cache
    store_path = Path(path)
    try:
        stat = store_path.stat()
    except OSError:
        return default
    if stat.st_size > _MAX_STORE_BYTES:
        return default
    key = str(store_path.resolve())
    stamp = (stat.st_ino, stat.st_mtime_ns, stat.st_size)
    with _parsed_cache_lock:
        hit = _parsed_cache.get(key)
        if hit is not None and hit[:3] == stamp:
            _parsed_cache.move_to_end(key)
            return hit[3]
    parsed = read_json(store_path, default)
    if parsed is default:
        return default
    # Re-stat after the read: only cache when the file we parsed
    # is still the generation the stamp describes.
    try:
        after = store_path.stat()
    except OSError:
        return parsed
    if (after.st_ino, after.st_mtime_ns, after.st_size) != stamp:
        return parsed
    with _parsed_cache_lock:
        old = _parsed_cache.pop(key, None)
        if old is not None:
            _parsed_cache_bytes -= old[2]
        _parsed_cache[key] = (*stamp, parsed)
        _parsed_cache_bytes += stamp[2]
        while (len(_parsed_cache) > _PARSED_CACHE_MAX_ENTRIES
               or _parsed_cache_bytes > _PARSED_CACHE_MAX_BYTES):
            _old_key, evicted = _parsed_cache.popitem(last=False)
            _parsed_cache_bytes -= evicted[2]
    return parsed


def read_json_locked(path: str | Path, default: Any) -> Any:
    """Like :func:`read_json`, but under the path's process-wide lock.

    For long-lived store instances refreshing their in-memory state:
    the lock orders the read against a concurrent in-process
    ``atomic_update`` (whose tmp+replace is already atomic for
    readers, so this is ordering, not torn-read protection).
    """
    store_path = Path(path)
    with _lock_for(store_path):
        return read_json(store_path, default)


def _fsync_dir(directory: Path) -> None:
    """Best-effort directory fsync so the rename itself is durable."""
    try:
        fd = os.open(directory, os.O_RDONLY)
    except OSError:
        return
    try:
        with suppress(OSError):
            os.fsync(fd)
    finally:
        os.close(fd)


def atomic_write_bytes(path: str | Path, data: bytes) -> None:
    """Replace ``path`` with ``data`` atomically (P18-STRESS).

    Plain ``write_bytes``/``write_text`` truncates the existing file
    first, so a disk-full or crash mid-write destroys the only copy —
    exactly when the user can least afford it. Here the new bytes go
    to a unique tmp file in the same directory, are fsynced, then
    ``os.replace`` swaps them in: readers and crashes see the old
    complete file or the new one, never a torn one, and a failed
    write leaves the original untouched (tmp cleaned up).

    Semantics preserved from the plain writes this replaces: a
    symlink target is written through (the link itself stays), an
    existing file's permission bits carry over (an executable script
    stays executable), and missing parent directories are created.
    """
    target = Path(path)
    if target.is_symlink():
        target = target.resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        mode = target.stat().st_mode & 0o7777
    except OSError:
        mode = None
    tmp = target.with_name(
        f".{target.name}.{os.getpid()}."
        f"{threading.get_ident()}.{uuid.uuid4().hex[:8]}.tmp"
    )
    try:
        with tmp.open("wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        if mode is not None:
            with suppress(OSError):
                tmp.chmod(mode)
        tmp.replace(target)
    finally:
        with suppress(OSError):
            tmp.unlink(missing_ok=True)
    _fsync_dir(target.parent)


def atomic_write_text(
    path: str | Path, text: str, *, encoding: str = "utf-8"
) -> None:
    """Text twin of :func:`atomic_write_bytes`."""
    atomic_write_bytes(path, text.encode(encoding))


def atomic_update(
    path: str | Path, mutate: Callable[[Any], tuple[Any, Any]], default: Any = None
) -> tuple[Any, Any]:
    """Atomically read-modify-write a JSON store.

    ``mutate(current)`` receives the freshly-read store contents (or
    ``default`` when the file is missing/corrupt) and returns
    ``(new_data, result)``; ``new_data`` is persisted and ``result``
    is returned to the caller alongside it, so the mutation and its
    outcome are computed from the same fresh state, inside the lock.

    Returns ``(new_data, result)``. The store file's parent directory
    is created if needed. The tmp file carries pid + thread id + a
    random suffix, so two writers can never share one even if the
    file lock were somehow bypassed.
    """
    store_path = Path(path)
    lock = _lock_for(store_path)
    with lock:
        lock_path = store_path.with_name(store_path.name + ".lock")
        lock_fd = None
        if fcntl is not None or msvcrt is not None:
            try:
                store_path.parent.mkdir(parents=True, exist_ok=True)
                lock_fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o644)
                _file_lock(lock_fd)
            except OSError:
                # Read-only directory, deleted parent, etc.: degrade to
                # the thread lock alone rather than failing the write.
                if lock_fd is not None:
                    with suppress(OSError):
                        os.close(lock_fd)
                    lock_fd = None
        try:
            current = read_json(store_path, default)
            new_data, result = mutate(current)
            store_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = store_path.with_name(
                f".{store_path.name}.{os.getpid()}."
                f"{threading.get_ident()}.{uuid.uuid4().hex[:8]}.tmp"
            )
            try:
                with tmp.open("w", encoding="utf-8") as fh:
                    fh.write(json.dumps(new_data, indent=2))
                    fh.flush()
                    os.fsync(fh.fileno())
                tmp.replace(store_path)
            finally:
                with suppress(OSError):
                    tmp.unlink(missing_ok=True)
            _fsync_dir(store_path.parent)
            return new_data, result
        finally:
            if lock_fd is not None:
                try:
                    _file_unlock(lock_fd)
                except OSError:
                    pass
                finally:
                    os.close(lock_fd)
