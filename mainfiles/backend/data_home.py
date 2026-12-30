"""data_home.py — SAFE-0 Batch 1: one data home, no split-brain.

Verified layouts in this tree (2026-12-23):

- source / LAN (``start.py``, ``start.bat --lan``): the database is
  ``<install>/mainfiles/history/sangam.db`` (``backend/config.py``
  default); LAN changes only the bind address, never the data home.
- frozen desktop (``desktop/shell.py`` ``backend_env``): the database
  is ``<install>/SangamData/history/sangam.db`` and every other user
  store is redirected into ``SangamData`` by environment.

So running the same install folder first one way, then the other,
used to open a silent empty Sangam — account and chats "gone",
while the real data sat in the sibling folder. This module is the
single resolver/reconciler both modes share (the backend is the
common process; launchers only name the home via
``SANGAM_DATA_HOME``):

1. Chosen home empty, sibling home populated → the sibling database
   is copied in (SQLite backup API, original left untouched),
   authority is quarantined (``restore_quarantine`` — a copied-in
   database must not revive armed workflows/tokens), and a plain
   notice is written next to the database and surfaced in
   ``/ops/resources``. No silent empty Sangam.
2. Both homes populated → split-brain. Nothing is merged or moved
   (merging two live histories is an owner decision); the chosen
   home opens, a plain warning naming both folders is recorded
   and surfaced, so the owner knows the other copy exists.
3. Database file swapped/restored under a known home (identity in
   the database no longer matches the marker beside it, or the
   marker exists but the database predates identity) → a
   pre-quarantine snapshot is taken, authority is quarantined,
   and a plain record is written. A first run / upgrade with no
   identity anywhere records identity without quarantining the
   owner's existing data.

Only the two known install layouts are reconciled. A custom
``DATABASE_URL`` elsewhere is the operator's explicit choice and
is left alone (status ``custom``). ``SANGAM_DATA_HOME_RECONCILE=0``
disables adoption/quarantine (status still reported).
"""
from __future__ import annotations

import json
import logging
import os
import sqlite3
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from .restore_quarantine import plain_quarantine_summary, quarantine_authority_db

logger = logging.getLogger(__name__)

MARKER_NAME = ".sangam-data-home.json"
NOTICE_NAME = "DATA_HOME_NOTICE.txt"
_STATE_TABLE = "sangam_data_home_state"

_last_report: dict[str, Any] = {"status": "unknown", "warning": None}


def sqlite_path_from_url(url: str) -> Path | None:
    """File path of a sqlite URL, or None (memory/other/invalid)."""
    if not isinstance(url, str) or not url.lower().startswith("sqlite"):
        return None
    parsed = urlparse(url)
    database = unquote(parsed.path or "")
    if not database or database == "/:memory:" or "mode=memory" in url:
        return None
    # sqlite:///abs/path -> /abs/path; sqlite:////abs -> /abs;
    # sqlite:///C:/path -> C:/path (Windows drive).
    while database.startswith("//"):
        database = database[1:]
    if len(database) >= 3 and database[0] == "/" and database[2] == ":":
        database = database[1:]
    return Path(database)


def install_root_for(db_path: Path) -> Path | None:
    """Install root when ``db_path`` is a known layout, else None.

    Known: ``<root>/mainfiles/history/sangam.db`` (source/LAN) and
    ``<root>/SangamData/history/sangam.db`` (frozen desktop).
    """
    try:
        path = Path(db_path)
        if path.name != "sangam.db" or path.parent.name != "history":
            return None
        home = path.parent.parent
        if home.name not in ("mainfiles", "SangamData"):
            return None
        return home.parent
    except Exception:  # noqa: BLE001 — garbage path is just custom
        return None


def sibling_db_path(db_path: Path) -> Path | None:
    root = install_root_for(db_path)
    if root is None:
        return None
    home = Path(db_path).parent.parent.name
    other = "SangamData" if home == "mainfiles" else "mainfiles"
    return root / other / "history" / "sangam.db"


def db_population(db_path: Path) -> dict[str, Any]:
    """{exists, readable, users, chats, populated} — read-only."""
    path = Path(db_path)
    info: dict[str, Any] = {"exists": path.is_file(), "readable": False,
                            "users": 0, "chats": 0, "populated": False}
    if not info["exists"] or path.stat().st_size == 0:
        return info
    try:
        conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro",
                               uri=True)
        try:
            tables = {row[0] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            for table in ("users", "chats"):
                if table in tables:
                    info[table] = conn.execute(
                        f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            info["readable"] = True
        finally:
            conn.close()
    except sqlite3.Error:
        return info
    info["populated"] = bool(info["users"] or info["chats"])
    return info


def _copy_db(source: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    # KF-08: the online-backup API includes committed WAL rows;
    # the copy is switched out of WAL mode so it is one
    # self-contained file and no stale sidecar beside the
    # destination can be replayed over it.
    for suffix in ("-wal", "-shm", "-journal"):
        Path(str(dest) + suffix).unlink(missing_ok=True)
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
    for suffix in ("-wal", "-shm", "-journal"):
        Path(str(dest) + suffix).unlink(missing_ok=True)


def _read_marker(db_path: Path) -> dict[str, Any] | None:
    marker = db_path.parent / MARKER_NAME
    try:
        data = json.loads(marker.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _write_marker(db_path: Path, install_id: str) -> None:
    marker = db_path.parent / MARKER_NAME
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(json.dumps(
        {"install_id": install_id,
         "recorded_at": datetime.now(UTC).isoformat()}, indent=2),
        encoding="utf-8")


def _db_install_id(db_path: Path) -> str | None:
    if not db_path.is_file() or db_path.stat().st_size == 0:
        return None
    try:
        conn = sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro",
                               uri=True)
        try:
            row = conn.execute(
                f"SELECT install_id FROM {_STATE_TABLE} WHERE id=1"
            ).fetchone()
            return str(row[0]) if row and row[0] else None
        finally:
            conn.close()
    except sqlite3.Error:
        return None


def _set_db_install_id(db_path: Path, install_id: str) -> None:
    conn = sqlite3.connect(str(db_path))
    try:
        with conn:
            conn.execute(
                f"CREATE TABLE IF NOT EXISTS {_STATE_TABLE} "
                "(id INTEGER PRIMARY KEY, install_id TEXT NOT NULL)")
            conn.execute(
                f"INSERT INTO {_STATE_TABLE} (id, install_id) VALUES (1, ?) "
                "ON CONFLICT(id) DO UPDATE SET install_id=excluded.install_id",
                (install_id,))
    finally:
        conn.close()


def _write_notice(db_path: Path, warning: str, report: dict) -> None:
    try:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        (db_path.parent / NOTICE_NAME).write_text(
            warning + "\n\nRecord: "
            + json.dumps(report, indent=2, default=str) + "\n",
            encoding="utf-8")
    except OSError:
        logger.warning("Could not write data-home notice", exc_info=True)


def _snapshot(db_path: Path, label: str) -> str | None:
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    dest = db_path.parent / f"pre-restore-snapshot-{label}-{stamp}.db"
    try:
        _copy_db(db_path, dest)
        return str(dest)
    except (OSError, sqlite3.Error):
        logger.warning("Pre-restore snapshot failed", exc_info=True)
        return None


def reconcile_data_home(  # noqa: PLR0915 — one reconcile decision tree
        db_path: str | Path, *,
        enabled: bool | None = None) -> dict[str, Any]:
    """Reconcile the chosen database home before the backend opens it.

    Returns (and records for ``data_home_status``) a report dict:
    status one of fresh/ok/adopted/split_brain/restore_quarantined/
    custom/disabled, plus a plain ``warning`` when the owner must
    know something. Never merges two populated homes and never
    deletes data; an empty chosen file is preserved aside on adopt.
    """
    global _last_report  # noqa: PLW0603 — process status for /ops
    if enabled is None:
        enabled = os.environ.get(
            "SANGAM_DATA_HOME_RECONCILE", "1").strip() != "0"
    chosen = Path(db_path)
    report: dict[str, Any] = {"status": "custom", "warning": None,
                              "chosen_db": str(chosen)}
    root = install_root_for(chosen)
    if root is None:
        _last_report = report
        return report
    sibling = sibling_db_path(chosen)
    chosen_pop = db_population(chosen)
    sibling_pop = db_population(sibling) if sibling else {"populated": False}
    report["sibling_db"] = str(sibling) if sibling else None
    if not enabled:
        report["status"] = "disabled"
        if sibling_pop["populated"] and not chosen_pop["populated"]:
            report["warning"] = (
                "Your Sangam data is in the other folder "
                f"({sibling.parent.parent.name}), but automatic "
                "reconciliation is switched off, so this copy would "
                "open empty. Nothing was changed.")
        _last_report = report
        return report

    # 1. Mode switch into an empty home: adopt the sibling copy.
    if not chosen_pop["populated"] and sibling_pop["populated"]:
        preserved = None
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        if chosen.is_file() and chosen.stat().st_size > 0:
            aside = chosen.with_name(f"sangam.db.empty-{stamp}")
            chosen.rename(aside)
            preserved = str(aside)
        # KF-08: the empty home's WAL sidecars are preserved
        # aside too — left beside the adopted copy, a stale
        # -wal would be replayed over the adopted data.
        for suffix in ("-wal", "-shm", "-journal"):
            sidecar = Path(str(chosen) + suffix)
            if sidecar.is_file():
                sidecar.rename(chosen.with_name(
                    f"sangam.db.empty-{stamp}{suffix}"))
        _copy_db(sibling, chosen)
        counts = quarantine_authority_db(chosen)
        install_id = uuid.uuid4().hex
        _set_db_install_id(chosen, install_id)
        _write_marker(chosen, install_id)
        warning = (
            "Sangam found your existing data in the other folder "
            f"({sibling.parent.parent.name}) and copied it here so "
            "this copy does not open empty. The original folder was "
            "left untouched. " + plain_quarantine_summary(counts))
        report.update(status="adopted", warning=warning,
                      quarantine=counts, preserved_empty=preserved)
        _write_notice(chosen, warning, report)
        logger.warning("Data-home adoption: %s", warning)
        _last_report = report
        return report

    if not chosen_pop["populated"]:
        report["status"] = "fresh"
        _last_report = report
        return report

    # 2. Both populated: split-brain — warn plainly, merge nothing.
    # A swapped database is quarantined first (step 3 logic): the
    # split-brain warning must never mask a restore.
    _marker = _read_marker(chosen)
    _marker_id = str(_marker.get("install_id")) if _marker else None
    _db_id = _db_install_id(chosen)
    _swapped = not (_marker_id is None and _db_id is None) \
        and _marker_id != _db_id
    if sibling_pop["populated"] and not _swapped:
        warning = (
            "Sangam data exists in BOTH folders "
            f"({chosen.parent.parent.name} and "
            f"{sibling.parent.parent.name}). This copy opened the "
            f"{chosen.parent.parent.name} data. The other folder "
            "was not changed or merged — chats saved there will "
            "not appear here. Keep using one way of opening "
            "Sangam, or ask for help merging the two.")
        report.update(status="split_brain", warning=warning)
        _write_notice(chosen, warning, report)
        logger.warning("Data-home split-brain: %s", warning)
        # Identity still recorded below; split-brain is the headline.
        _record_identity(chosen, report)
        _last_report = report
        return report

    # 3. Swapped/restored database under a known home.
    marker = _read_marker(chosen)
    marker_id = str(marker.get("install_id")) if marker else None
    db_id = _db_install_id(chosen)
    if marker_id is None and db_id is None:
        # First run / upgrade: record identity, quarantine nothing.
        _record_identity(chosen, report)
        report["status"] = "ok"
    elif marker_id is not None and marker_id == db_id:
        report["status"] = "ok"
    else:
        snapshot = _snapshot(chosen, "restore")
        counts = quarantine_authority_db(chosen)
        install_id = db_id or marker_id or uuid.uuid4().hex
        _set_db_install_id(chosen, install_id)
        _write_marker(chosen, install_id)
        warning = (
            "The Sangam database file here was replaced or restored "
            "since Sangam last ran, so restored permissions were "
            "not allowed back live. "
            + plain_quarantine_summary(counts)
            + (f" A snapshot from before this check was kept at "
               f"{snapshot}." if snapshot else "")
            + (" Sangam data also exists in the other folder "
               f"({sibling.parent.parent.name}); it was not merged."
               if sibling_pop["populated"] else ""))
        report.update(status="restore_quarantined", warning=warning,
                      quarantine=counts, snapshot=snapshot)
        _write_notice(chosen, warning, report)
        logger.warning("Restore quarantine: %s", warning)
    _last_report = report
    return report


def _record_identity(chosen: Path, report: dict) -> None:
    marker = _read_marker(chosen)
    db_id = _db_install_id(chosen)
    install_id = db_id or (str(marker.get("install_id")) if marker
                           else uuid.uuid4().hex)
    try:
        _set_db_install_id(chosen, install_id)
        _write_marker(chosen, install_id)
    except (OSError, sqlite3.Error):
        logger.warning("Could not record data-home identity",
                       exc_info=True)


def ensure_identity_recorded(db_path: str | Path) -> None:
    """Record this home's identity once the database exists.

    ``reconcile_data_home`` runs before the engine creates a fresh
    database, so a first session used to carry no identity: a backup
    taken before the first restart, restored onto a clean install,
    matched "no identity anywhere" and revived armed authority
    unquarantined (gate R4 §10). Recording identity right after
    schema creation closes that: every backup carries its home's
    identity, so a clean-install restore is always recognised as
    swapped and quarantined. Known layouts only; a custom
    ``DATABASE_URL`` stays the operator's explicit choice, and
    ``SANGAM_DATA_HOME_RECONCILE=0`` still disables the machinery.
    """
    chosen = Path(db_path)
    if install_root_for(chosen) is None:
        return
    if os.environ.get("SANGAM_DATA_HOME_RECONCILE", "1").strip() == "0":
        return
    if not chosen.is_file():
        return
    _record_identity(chosen, {})


def data_home_status() -> dict[str, Any]:
    """Last reconciliation report, for /ops/resources (owner-local)."""
    return dict(_last_report)
