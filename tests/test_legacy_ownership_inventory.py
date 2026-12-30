"""Legacy ownership inventory (RESUME.md priority 2; SG-0094 / SG-0147).

Proves, against a seeded fixture database, that the read-only
inventory in ``mainfiles/backend/legacy_inventory.py`` counts legacy
records exactly per category and provenance class — and that running
it (module or CLI) never mutates the database file.

SAFETY: same pattern as test_design_ownership.py — per-test tmp_path
SQLite file, hard guard against the production DB, TEST_MODE=1 before
backend imports. The inventory itself opens the file read-only.
"""
import asyncio
import hashlib
import json
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.legacy_inventory import file_sha256, inventory_database, main  # noqa: E402

PROD_DB_MARKER = "history/sangam.db"

ALICE = "aliceuser01"
BOB = "bobuser0001"


def _bind_test_db(tmp_path):
    from backend.config import settings
    from backend.database import reset_engine_for_testing

    db = tmp_path / "legacy.db"
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{db}"
    reset_engine_for_testing()
    assert PROD_DB_MARKER not in str(settings.DATABASE_URL), "SAFETY ABORT"
    return db


def _seed(tmp_path, db):
    """Seed the deterministic fixture. Returns (uploads_dir, designs_dir)."""
    from backend.database import AsyncSessionLocal, Base, get_engine
    from backend.models import (
        Chat,
        ChatGeneratedMedia,
        ChatMediaReference,
        DesignProject,
        Message,
        Project,
        ProjectFile,
        ProviderKey,
        UploadedFile,
        User,
    )

    uploads = tmp_path / "uploads"
    (uploads / "media").mkdir(parents=True)
    designs = tmp_path / "designs"
    for name in ("design-owned", "design-legacy", "design-norow"):
        (designs / name).mkdir(parents=True)

    real_alice = uploads / "real-alice.bin"
    real_alice.write_bytes(b"alice original")
    real_legacy_project = uploads / "real-project.bin"
    real_legacy_project.write_bytes(b"project-linked original")
    real_bob = uploads / "real-bob.bin"
    real_bob.write_bytes(b"bob original")

    # uploads/media sidecars: one owned, one legacy, one owned with no bytes,
    # plus one orphan byte file with no sidecar.
    (uploads / "media" / "media0000001.json").write_text(
        json.dumps({"id": "media0000001", "owner_id": ALICE,
                    "created_at": "2026-01-02T00:00:00Z"}), encoding="utf-8")
    (uploads / "media" / "media0000001.wav").write_bytes(b"wav")
    (uploads / "media" / "media0000002.json").write_text(
        json.dumps({"id": "media0000002", "created_at": "2026-01-03T00:00:00Z"}),
        encoding="utf-8")
    (uploads / "media" / "media0000002.wav").write_bytes(b"wav")
    (uploads / "media" / "media0000003.json").write_text(
        json.dumps({"id": "media0000003", "owner_id": BOB,
                    "created_at": "2026-01-04T00:00:00Z"}), encoding="utf-8")
    (uploads / "media" / "orphan0000001.wav").write_bytes(b"wav")

    async def _run():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        # Commit in dependency stages: a single add_all/commit flushes
        # the chats batch before users/projects under the async engine
        # (FKs are ON) and fails with FOREIGN KEY constraint failed.
        async with AsyncSessionLocal() as s:
            s.add_all([
                User(id=ALICE, username="alice", password_salt="s", password_hash="h"),
                User(id=BOB, username="bob", password_salt="s", password_hash="h"),
            ])
            await s.commit()
            s.add(Project(id="proj00000001", user_id=ALICE, name="Alice project"))
            await s.commit()
            s.add_all([
                Chat(id="chat00000001", owner_id=ALICE, title="Alice chat"),
                Chat(id="chat00000002", owner_id=None, title="Legacy chat"),
                Chat(id="chat00000003", owner_id=None, project_id="proj00000001",
                     title="Project chat"),
            ])
            await s.commit()
            s.add_all([
                UploadedFile(id="ufownedalice", owner_id=ALICE, filename="a.bin",
                             stored_path=str(real_alice), extension=".bin", size_bytes=14),
                UploadedFile(id="uflegacyunkn", owner_id=None, filename="b.bin",
                             stored_path=str(uploads / "missing.bin"),
                             extension=".bin", size_bytes=0),
                UploadedFile(id="uflegacyproj", owner_id=None, filename="c.bin",
                             stored_path=str(real_legacy_project),
                             extension=".bin", size_bytes=22),
                UploadedFile(id="ufplaceholde", owner_id=None, filename="u.txt",
                             stored_path="", extension=".txt", size_bytes=0),
                UploadedFile(id="ufownedbob0", owner_id=BOB, filename="d.bin",
                             stored_path=str(real_bob), extension=".bin", size_bytes=12),
            ])
            await s.commit()
            s.add(ProjectFile(project_id="proj00000001", file_id="uflegacyproj"))
            await s.commit()
            s.add_all([
                Message(id="msg000000001", chat_id="chat00000001", role="user",
                        content="hi", file_ids="ufownedalice,uflegacyunkn"),
                Message(id="msg000000002", chat_id="chat00000002", role="user",
                        content="hi", file_ids="uflegacyproj"),
                Message(id="msg000000003", chat_id="chat00000003", role="user",
                        content="hi"),
                Message(id="msg000000004", chat_id="chat00000002", role="assistant",
                        content="hello"),
            ])
            await s.commit()
            s.add_all([
                ChatGeneratedMedia(id="gm0000000001", kind="image", filename="a.png",
                                   mime_type="image/png", content=b"png"),
                ChatGeneratedMedia(id="gm0000000002", kind="audio", filename="b.wav",
                                   mime_type="audio/wav", content=b"wav"),
                ChatGeneratedMedia(id="gm0000000003", kind="image", filename="c.png",
                                   mime_type="image/png", content=b"png"),
                ChatGeneratedMedia(id="gm0000000004", kind="image", filename="d.png",
                                   mime_type="image/png", content=b"png"),
            ])
            await s.commit()
            s.add_all([
                ChatMediaReference(message_id="msg000000001", media_id="gm0000000001"),
                ChatMediaReference(message_id="msg000000002", media_id="gm0000000002"),
                ChatMediaReference(message_id="msg000000003", media_id="gm0000000004"),
                DesignProject(project_id="design-owned", owner_id=ALICE),
                DesignProject(project_id="design-legacy", owner_id=None),
                ProviderKey(provider_id="openai", api_key_encrypted=b"x"),
            ])
            await s.commit()
        await engine.dispose()

    asyncio.run(_run())
    return uploads, designs


@pytest.fixture
def seeded(tmp_path):
    db = _bind_test_db(tmp_path)
    uploads, designs = _seed(tmp_path, db)
    return db, uploads, designs


def test_inventory_exact_counts(seeded):
    db, uploads, designs = seeded
    report = inventory_database(db, uploads_dir=uploads, designs_dir=designs)
    cats = report["categories"]

    assert cats["uploaded_files"] == {
        "total": 5, "known": 2, "inferable": 1, "unknown": 2, "legacy_total": 3,
        "placeholders_stored_path_empty": 1, "deletion_pending": 0,
        "missing_disk_files": 1,
    }
    assert cats["chat_attachments"] == {
        "total": 3, "known": 1, "inferable": 1, "unknown": 1, "legacy_total": 2,
    }
    assert cats["chat_generated_media"] == {
        "total": 4, "known": 1, "inferable": 1, "unknown": 2, "legacy_total": 3,
        "unreferenced": 1, "ambiguous_multiple_owners": 0,
        "notes": ["chat_generated_media has no owner column and no timestamp column"],
    }
    assert cats["media_disk"] == {
        "total": 4, "known": 2, "inferable": 0, "unknown": 2, "legacy_total": 2,
        "sidecars": 3, "bytes_without_sidecar": 1, "sidecars_without_bytes": 1,
    }
    assert cats["design_projects"] == {
        "total": 3, "known": 1, "inferable": 0, "unknown": 2, "legacy_total": 2,
        "design_rows": 2, "disk_dirs": 3, "disk_dirs_without_row": 1,
    }
    assert cats["chats"] == {
        "total": 3, "known": 1, "inferable": 1, "unknown": 1, "legacy_total": 2,
    }
    assert cats["messages"] == {
        "total": 4, "known": 1, "inferable": 1, "unknown": 2, "legacy_total": 3,
    }
    assert cats["project_links"]["total"] == 1
    assert cats["project_links"]["inferable"] == 1
    assert cats["project_links"]["unknown"] == 0
    assert cats["project_links"]["per_table"]["project_files"] == 1
    assert cats["provider_keys"]["total"] == 1
    assert cats["provider_keys"]["unknown"] == 1
    # No row-less top-level uploads file exists in this fixture, so
    # the new uploads_disk category is empty (explicit pin: the
    # category exists and the fixture's uploads files are all some
    # row's bytes).
    assert cats["uploads_disk"] == {
        "total": 0, "known": 0, "inferable": 0, "unknown": 0,
        "legacy_total": 0, "files_without_row": 0,
    }


def test_inventory_uploads_disk_counts(seeded, tmp_path):
    db, uploads, designs = seeded
    # A file with no row at all: counted as unknown provenance.
    (uploads / "orphan.bin").write_bytes(b"orphan")
    # Creating the bytes of a row whose disk file was missing makes
    # it a live row's bytes again — never counted here (and the
    # uploaded_files missing-disk count drops to 0).
    (uploads / "missing.bin").write_bytes(b"found")
    # A file inside a subdirectory is never enumerated, and a
    # media/ file belongs to media_disk, not uploads_disk.
    (uploads / "subdir").mkdir()
    (uploads / "subdir" / "inner.bin").write_bytes(b"inner")
    (uploads / "media" / "extra.wav").write_bytes(b"wav")
    # A symlink to a file outside the uploads dir is listed (the
    # review's is_file() pattern); a symlink to a live row's bytes
    # is that row's bytes and is never counted.
    outside = tmp_path / "outside.bin"
    outside.write_bytes(b"outside")
    (uploads / "link-outside.bin").symlink_to(outside)
    (uploads / "link-alice.bin").symlink_to(uploads / "real-alice.bin")
    before = file_sha256(db)
    report = inventory_database(db, uploads_dir=uploads, designs_dir=designs)
    cats = report["categories"]
    assert cats["uploads_disk"] == {
        "total": 2, "known": 0, "inferable": 0, "unknown": 2,
        "legacy_total": 2, "files_without_row": 2,
    }
    assert cats["media_disk"]["bytes_without_sidecar"] == 2
    assert cats["uploaded_files"]["missing_disk_files"] == 0
    assert file_sha256(db) == before


def test_inventory_uploads_disk_without_uploads_dir(seeded):
    db, uploads, designs = seeded
    report = inventory_database(db)
    assert report["categories"]["uploads_disk"] == {
        "total": 0, "known": 0, "inferable": 0, "unknown": 0,
        "legacy_total": 0, "files_without_row": 0,
        "notes": ["no uploads directory supplied"],
    }


def test_inventory_never_mutates_the_database(seeded, capsys):
    db, uploads, designs = seeded
    before = file_sha256(db)
    inventory_database(db, uploads_dir=uploads, designs_dir=designs)
    assert file_sha256(db) == before
    # The CLI path too: it prints JSON and writes nothing to the database.
    assert main([str(db), "--uploads-dir", str(uploads),
                 "--designs-dir", str(designs)]) == 0
    assert file_sha256(db) == before
    out = json.loads(capsys.readouterr().out)
    assert out["categories"]["uploaded_files"]["total"] == 5
    assert out["totals"]["unknown"] == sum(
        c["unknown"] for c in out["categories"].values()
    )


def test_inventory_empty_and_missing_tables(tmp_path):
    import sqlite3

    empty = tmp_path / "empty.db"
    sqlite3.connect(str(empty)).close()
    report = inventory_database(empty)
    assert all(c["total"] == 0 for c in report["categories"].values())
    assert report["totals"] == {"total": 0, "known": 0, "inferable": 0, "unknown": 0}

    with pytest.raises(FileNotFoundError):
        inventory_database(tmp_path / "no-such.db")


def test_inventory_hash_helper(tmp_path):
    f = tmp_path / "f.bin"
    f.write_bytes(b"abc")
    assert file_sha256(f) == hashlib.sha256(b"abc").hexdigest()
