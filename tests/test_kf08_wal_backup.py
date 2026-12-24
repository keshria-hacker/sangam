"""KF-08 — SQLite WAL data must not be lost or resurrected by backup.

The live database runs in WAL mode, so committed rows can exist only
in the ``-wal`` sidecar. A backup snapshot must be one self-contained
file (no sidecars to lose in transit, none left unmanifested), the
Chroma copy must snapshot its SQLite file the same way instead of
raw-copying main+``-wal``+``-shm``, and a restore must move the old
database's sidecars aside with it — otherwise the stale WAL is
replayed over the restored file and the old data silently returns.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import zipfile
from pathlib import Path

os.environ["TEST_MODE"] = "1"

from cryptography.fernet import Fernet

os.environ.setdefault("MASTER_KEY", Fernet.generate_key().decode())

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _wal_db(path: Path, setup: list[str], wal_only: list[str]):
    """WAL database whose last commits live only in the -wal file.

    The writer stays open (returned) so nothing checkpoints the WAL
    into the main file behind the test's back."""
    conn = sqlite3.connect(str(path))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA wal_autocheckpoint=0")
    for stmt in setup:
        conn.execute(stmt)
    conn.commit()
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    for stmt in wal_only:
        conn.execute(stmt)
    conn.commit()
    assert Path(str(path) + "-wal").stat().st_size > 0
    return conn


def _rows_main_file_only(path: Path, query: str):
    """Rows visible when ONLY the main file survives (sidecars lost)."""
    import tempfile
    solo = Path(tempfile.mkdtemp(prefix="kf08-solo-")) / path.name
    shutil.copy2(path, solo)
    conn = sqlite3.connect(f"{solo.resolve().as_uri()}?mode=ro", uri=True)
    try:
        return conn.execute(query).fetchall()
    finally:
        conn.close()


def test_create_backup_wal_rows_in_single_files_no_sidecars(tmp_path):
    from backend.backup_jobs import create_backup, verify_backup_folder

    db = tmp_path / "live.db"
    writer = _wal_db(
        db,
        ["CREATE TABLE users (id INTEGER)", "CREATE TABLE chats (id INTEGER)"],
        ["INSERT INTO users VALUES (1)", "INSERT INTO chats VALUES (2)"],
    )
    chroma = tmp_path / "chromadb"
    chroma.mkdir()
    chroma_writer = _wal_db(
        chroma / "chroma.sqlite3",
        ["CREATE TABLE segments (v TEXT)"],
        ["INSERT INTO segments VALUES ('wal-only-seg')"],
    )
    (chroma / "index.bin").write_bytes(b"vector-bytes")
    try:
        result = create_backup(destination=tmp_path / "dest", db_path=db,
                               chroma_dir=chroma)
    finally:
        writer.close()
        chroma_writer.close()
    assert result["ok"] is True and result["verified"] is True
    folder = Path(result["path"])
    # No WAL sidecars anywhere in the finished backup: every saved
    # database is a single self-contained file.
    sidecars = [p for p in folder.rglob("*")
                if p.name.endswith(("-wal", "-shm", "-journal"))]
    assert sidecars == []
    # WAL-only rows survive in the main files alone.
    assert _rows_main_file_only(folder / "sangam.db",
                                "SELECT id FROM users") == [(1,)]
    assert _rows_main_file_only(folder / "chromadb" / "chroma.sqlite3",
                                "SELECT v FROM segments") == [("wal-only-seg",)]
    assert (folder / "chromadb" / "index.bin").read_bytes() == b"vector-bytes"
    # The manifest names exactly the files present (besides itself).
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    actual = {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}
    assert {f["path"] for f in manifest["files"]} == actual - {"manifest.json"}
    assert manifest["database"]["table_counts"] == {"chats": 1, "users": 1}
    # Verifying again still passes (opening a snapshot must not
    # mutate hashed files via WAL checkpointing).
    ok, _detail = verify_backup_folder(folder)
    assert ok is True


def test_verify_old_backup_with_wal_sidecar_counts_wal_rows(tmp_path):
    """A backup folder made before KF-08 may carry sangam.db-wal;
    verification must read it, not report the WAL rows as lost."""
    from backend.backup_jobs import verify_backup_folder

    folder = tmp_path / "sangam-backup-old"
    folder.mkdir()
    writer = _wal_db(folder / "sangam.db",
                     ["CREATE TABLE chats (id INTEGER)"],
                     ["INSERT INTO chats VALUES (7)"])
    writer.close()
    # Re-create the sidecar state a crash-copy would leave: closing
    # checkpointed it, so rebuild with the writer held open instead.
    writer = _wal_db(folder / "sangam.db", [],
                     ["INSERT INTO chats VALUES (8)"])
    import hashlib
    files = []
    for name in ("sangam.db", "sangam.db-wal"):
        data = (folder / name).read_bytes()
        files.append({"path": name, "size": len(data),
                      "sha256": hashlib.sha256(data).hexdigest()})
    (folder / "manifest.json").write_text(json.dumps({
        "sangam_backup": 1,
        "database": {"path": "sangam.db", "table_counts": {"chats": 2}},
        "chromadb_present": False,
        "files": files,
    }), encoding="utf-8")
    try:
        ok, detail = verify_backup_folder(folder)
    finally:
        writer.close()
    assert ok is True, detail


def test_cli_restore_stale_wal_does_not_resurrect_old_db(tmp_path):
    from cli import backup_zip, restore_zip

    src = tmp_path / "live.db"
    writer = _wal_db(src, ["CREATE TABLE t (v TEXT)"],
                     ["INSERT INTO t VALUES ('restored-row')"])
    out = tmp_path / "backup.zip"
    try:
        backup_zip(src, tmp_path / "uploads", out)
    finally:
        writer.close()
    assert zipfile.ZipFile(out).namelist() == ["sangam.db"]
    # The zipped database alone carries the WAL-only row.
    unzipped = tmp_path / "unzipped.db"
    unzipped.write_bytes(zipfile.ZipFile(out).read("sangam.db"))
    assert _rows_main_file_only(unzipped, "SELECT v FROM t") == [("restored-row",)]

    # Data dir whose old DB crashed with a WAL still beside it.
    data = tmp_path / "data"
    data.mkdir()
    old = data / "sangam.db"
    old_writer = _wal_db(old, ["CREATE TABLE t (v TEXT)",
                               "INSERT INTO t VALUES ('OLD')"],
                         ["INSERT INTO t VALUES ('OLD-wal')"])
    wal_bytes = Path(str(old) + "-wal").read_bytes()
    shm_bytes = Path(str(old) + "-shm").read_bytes()
    old_writer.close()
    Path(str(old) + "-wal").write_bytes(wal_bytes)
    Path(str(old) + "-shm").write_bytes(shm_bytes)

    restore_zip(out, data)

    # No stale sidecars beside the restored file; they were moved
    # aside with the old database, still recoverable.
    assert not Path(str(old) + "-wal").exists()
    assert not Path(str(old) + "-shm").exists()
    assert Path(str(old) + "-wal.bak").is_file()
    conn = sqlite3.connect(str(old))
    try:
        assert conn.execute("SELECT v FROM t").fetchall() == [("restored-row",)]
    finally:
        conn.close()


def test_cli_backup_zip_ignores_stale_tmp_wal(tmp_path):
    from cli import backup_zip

    src = tmp_path / "live.db"
    writer = _wal_db(src, ["CREATE TABLE t (v TEXT)"],
                     ["INSERT INTO t VALUES ('new-row')"])
    out = tmp_path / "backup.zip"
    # A previous crashed backup left its temp DB + WAL at the same path.
    tmp_db = out.with_suffix(".tmp.db")
    stale = _wal_db(tmp_db, ["CREATE TABLE t (v TEXT)",
                             "INSERT INTO t VALUES ('STALE')"],
                    ["INSERT INTO t VALUES ('STALE-wal')"])
    stale_wal = Path(str(tmp_db) + "-wal").read_bytes()
    stale_shm = Path(str(tmp_db) + "-shm").read_bytes()
    stale.close()
    Path(str(tmp_db) + "-wal").write_bytes(stale_wal)
    Path(str(tmp_db) + "-shm").write_bytes(stale_shm)
    try:
        backup_zip(src, tmp_path / "uploads", out)
    finally:
        writer.close()
    unzipped = tmp_path / "unzipped.db"
    unzipped.write_bytes(zipfile.ZipFile(out).read("sangam.db"))
    assert _rows_main_file_only(unzipped, "SELECT v FROM t") == [("new-row",)]
    # No temp sidecars left behind either.
    assert not Path(str(tmp_db) + "-wal").exists()
    assert not Path(str(tmp_db) + "-shm").exists()


def test_data_home_adoption_stale_wal_not_replayed(tmp_path):
    from backend.data_home import reconcile_data_home

    root = tmp_path / "install"
    chosen = root / "mainfiles" / "history" / "sangam.db"
    sibling = root / "SangamData" / "history" / "sangam.db"
    chosen.parent.mkdir(parents=True)
    sibling.parent.mkdir(parents=True)
    # Sibling holds the real account.
    conn = sqlite3.connect(str(sibling))
    conn.execute("CREATE TABLE users (id INTEGER)")
    conn.execute("CREATE TABLE chats (id INTEGER)")
    conn.execute("INSERT INTO users VALUES (1)")
    conn.commit()
    conn.close()
    # Chosen home: an unpopulated DB that crashed with a WAL beside it.
    writer = _wal_db(chosen, ["CREATE TABLE marker (v TEXT)"],
                     ["INSERT INTO marker VALUES ('stale')"])
    wal_bytes = Path(str(chosen) + "-wal").read_bytes()
    shm_bytes = Path(str(chosen) + "-shm").read_bytes()
    writer.close()
    Path(str(chosen) + "-wal").write_bytes(wal_bytes)
    Path(str(chosen) + "-shm").write_bytes(shm_bytes)

    report = reconcile_data_home(chosen)
    assert report["status"] == "adopted"
    assert not Path(str(chosen) + "-wal").exists()
    assert not Path(str(chosen) + "-shm").exists()
    conn = sqlite3.connect(str(chosen))
    try:
        assert conn.execute("SELECT id FROM users").fetchall() == [(1,)]
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        assert "marker" not in tables
    finally:
        conn.close()
