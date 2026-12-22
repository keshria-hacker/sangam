"""Legacy migration Phase 4: unknown rows quarantine, not deletion.

SG-0094 / SG-0147, ``docs/planning/LEGACY_OWNERSHIP_MIGRATION_PLAN.md``
Phase 4. Proves, against a seeded fixture database (plus fixture
uploads/designs directories), that the operator CLI in
``mainfiles/backend/legacy_quarantine.py``:

* reviews read-only (SHA-256 non-mutation proof for the database and
  the fixture directories, module and CLI) and lists exactly the
  inventory-unknown rows — known and inferable rows never appear,
  including a file linked to two owners' projects and a blob
  referenced by chats of different owners (inventory-inferable),
  and a claimed blob referenced only by an ownerless chat (it has a
  recorded owner, so it is not legacy-readable);
* lists each row with its correct category, label, retention clock
  (``created_at`` + the operator-set retention period) and
  eligibility, and never lists a row as removable that this action
  cannot remove (messages go with their chat, blobs are prune-only,
  orphan disk dirs can age out only once the operator sets a review
  date, rows with no timestamp can never age out);
* removal is a separate explicit per-row action (refused without
  ``--confirm``, without a matching review report, before the
  retention period has elapsed, for a non-removable row, and when
  the uploads directory does not match the review), deletes exactly
  that row (a chat takes only its own messages; blobs referenced
  only by it survive as rows; disk bytes are unlinked only inside
  the review's uploads directory), and is audited first
  (``security_audit``, action ``legacy.quarantine.remove``).
  Removing a file also deletes the ``NotebookSource`` rows backed by
  it (``kind="file"`` via ``ref``, ``kind="url"`` via ``file_id``)
  and removing a chat deletes its ``kind="chat"`` sources — all
  accounts, in the same transaction, reported as
  ``notebook_sources_removed``; sources on other rows, and the
  notebooks themselves, survive.

SAFETY: same pattern as test_legacy_phase3_adoption.py — per-test
tmp_path SQLite file and fixture directories, hard guard against the
production DB, TEST_MODE=1 before backend imports. Removal runs only
against the fixture DB; no production data exists in this clone.
"""
import asyncio
import hashlib
import json
import os
import shutil
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.legacy_quarantine import (  # noqa: E402
    QuarantineError,
    clear_review_date,
    compute_review,
    file_sha256,
    load_review_dates,
    main,
    remove_row,
    set_review_date,
)

PROD_DB_MARKER = "history/sangam.db"
RETENTION_DAYS = 30
OLD = datetime(2026, 1, 1)  # created long ago: due under a 30-day retention.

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
    import backend.security_guardrails  # noqa: F401 — registers security_audit table
    from backend.database import AsyncSessionLocal, Base, get_engine
    from backend.models import (
        Chat,
        ChatGeneratedMedia,
        ChatGeneratedMediaOwnership,
        ChatMediaReference,
        DesignProject,
        Message,
        Notebook,
        NotebookSource,
        Project,
        ProjectFile,
        ProjectWebpage,
        UploadedFile,
        User,
    )

    uploads = tmp_path / "uploads"
    media_dir = uploads / "media"
    media_dir.mkdir(parents=True)
    designs = tmp_path / "designs"
    (designs / "design-old-unknown").mkdir(parents=True)
    (designs / "orphan-design-dir").mkdir(parents=True)
    now = datetime.now(UTC).replace(tzinfo=None)

    # Media sidecars on disk: one due with bytes, one not due, one owned,
    # one due without bytes, one malformed, plus orphan bytes with no sidecar.
    (media_dir / "ab12cd34ef56.json").write_text(json.dumps({
        "id": "ab12cd34ef56", "filename": "old-sidecar.png",
        "mime_type": "image/png", "size_bytes": 5,
        "created_at": "2026-01-01T00:00:00+00:00",
    }), encoding="utf-8")
    (media_dir / "ab12cd34ef56.png").write_bytes(b"png-a")
    (media_dir / "1234567890ab.json").write_text(json.dumps({
        "id": "1234567890ab", "filename": "new-sidecar.png",
        "mime_type": "image/png", "size_bytes": 5,
        "created_at": now.isoformat() + "+00:00",
    }), encoding="utf-8")
    (media_dir / "1234567890ab.png").write_bytes(b"png-b")
    (media_dir / "cd34ef56ab78.json").write_text(json.dumps({
        "id": "cd34ef56ab78", "filename": "owned-sidecar.png",
        "mime_type": "image/png", "size_bytes": 5,
        "owner_id": ALICE, "created_at": "2026-01-01T00:00:00+00:00",
    }), encoding="utf-8")
    (media_dir / "cd34ef56ab78.png").write_bytes(b"png-c")
    (media_dir / "ef56ab78cd90.json").write_text(json.dumps({
        "id": "ef56ab78cd90", "filename": "no-bytes.png",
        "mime_type": "image/png", "size_bytes": 0,
        "created_at": "2026-01-01T00:00:00+00:00",
    }), encoding="utf-8")
    (media_dir / "malformed.json").write_text("{not json", encoding="utf-8")
    (media_dir / "9876543210fe.png").write_bytes(b"png-orphan")
    # One uploaded file's stored bytes live under the uploads dir.
    (uploads / "old.bin").write_bytes(b"old-bytes")

    async def _run():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with AsyncSessionLocal() as s:
            s.add_all([
                User(id=ALICE, username="alice", password_salt="s", password_hash="h"),
                User(id=BOB, username="bob", password_salt="s", password_hash="h"),
            ])
            await s.commit()
            s.add_all([
                Project(id="proj00000001", user_id=ALICE, name="Alice project"),
                Project(id="proj00000002", user_id=BOB, name="Bob project"),
            ])
            await s.commit()
            s.add_all([
                Chat(id="chatoldunk01", owner_id=None, title="Old ownerless chat",
                     created_at=OLD),
                Chat(id="chatnewunk01", owner_id=None, title="New ownerless chat",
                     created_at=now),
                Chat(id="chatprojal01", owner_id=None, project_id="proj00000001",
                     title="Alice project chat", created_at=OLD),
                Chat(id="chatprojbob01", owner_id=None, project_id="proj00000002",
                     title="Bob project chat", created_at=OLD),
                Chat(id="chatowned001", owner_id=ALICE, title="Alice owned chat",
                     created_at=OLD),
            ])
            await s.commit()
            s.add_all([
                Message(id="msgoldunk001", chat_id="chatoldunk01", role="user",
                        content="old message one", created_at=OLD),
                Message(id="msgoldunk002", chat_id="chatoldunk01", role="assistant",
                        content="old message two", created_at=OLD),
                Message(id="msgnewunk001", chat_id="chatnewunk01", role="user",
                        content="new message", created_at=now),
                Message(id="msgprojal001", chat_id="chatprojal01", role="user",
                        content="project message", created_at=OLD),
                Message(id="msgprojbob001", chat_id="chatprojbob01", role="user",
                        content="bob project message", created_at=OLD),
                Message(id="msgowned0001", chat_id="chatowned001", role="user",
                        content="owned message", created_at=OLD),
            ])
            await s.commit()
            s.add_all([
                UploadedFile(id="ufoldplace01", owner_id=None,
                             filename="old-place.txt", stored_path="",
                             extension=".txt", size_bytes=0, created_at=OLD),
                UploadedFile(id="ufoldbytes01", owner_id=None, filename="old.bin",
                             stored_path=str(uploads / "old.bin"),
                             extension=".bin", size_bytes=9, created_at=OLD),
                UploadedFile(id="ufoldmiss001", owner_id=None, filename="gone.bin",
                             stored_path=str(uploads / "gone.bin"),
                             extension=".bin", size_bytes=0, created_at=OLD),
                UploadedFile(id="ufnewunk0001", owner_id=None, filename="new.txt",
                             stored_path="", extension=".txt", size_bytes=0,
                             created_at=now),
                UploadedFile(id="uflinked0001", owner_id=None, filename="linked.bin",
                             stored_path="linked.bin", extension=".bin",
                             size_bytes=1, created_at=OLD),
                UploadedFile(id="ufambig00001", owner_id=None, filename="ambig.bin",
                             stored_path="ambig.bin", extension=".bin",
                             size_bytes=1, created_at=OLD),
                UploadedFile(id="ufowned00001", owner_id=ALICE, filename="owned.bin",
                             stored_path="owned.bin", extension=".bin",
                             size_bytes=1, created_at=OLD),
            ])
            await s.commit()
            s.add_all([
                ProjectFile(project_id="proj00000001", file_id="uflinked0001"),
                ProjectFile(project_id="proj00000001", file_id="ufambig00001"),
                ProjectFile(project_id="proj00000002", file_id="ufambig00001"),
            ])
            await s.commit()
            s.add_all([
                ChatGeneratedMedia(id="gmoldunref01", kind="image",
                                   filename="unref.png", mime_type="image/png",
                                   content=b"png-unref"),
                ChatGeneratedMedia(id="gmoldowner01", kind="image",
                                   filename="ownerless.png", mime_type="image/png",
                                   content=b"png-ownerless"),
                ChatGeneratedMedia(id="gmclaimed001", kind="image",
                                   filename="claimed.png", mime_type="image/png",
                                   content=b"png-claimed"),
                ChatGeneratedMedia(id="gmalice00001", kind="image",
                                   filename="alice.png", mime_type="image/png",
                                   content=b"png-alice"),
                ChatGeneratedMedia(id="gmproj000001", kind="image",
                                   filename="proj.png", mime_type="image/png",
                                   content=b"png-proj"),
                ChatGeneratedMedia(id="gmambig00001", kind="image",
                                   filename="ambig.png", mime_type="image/png",
                                   content=b"png-ambig"),
                DesignProject(project_id="design-old-unknown", owner_id=None,
                              created_at=OLD),
                DesignProject(project_id="design-owned-alice", owner_id=ALICE,
                              created_at=OLD),
            ])
            await s.commit()
            s.add_all([
                # Referenced only by the ownerless chat.
                ChatMediaReference(message_id="msgoldunk001", media_id="gmoldowner01"),
                # Claimed blob, also referenced only by the ownerless chat:
                # it has a recorded owner, so it is not legacy-readable.
                ChatMediaReference(message_id="msgoldunk001", media_id="gmclaimed001"),
                ChatGeneratedMediaOwnership(media_id="gmclaimed001", owner_id=ALICE),
                # Known: referenced only by Alice's owned chat.
                ChatMediaReference(message_id="msgowned0001", media_id="gmalice00001"),
                # Inferable: referenced only by Alice's project chat.
                ChatMediaReference(message_id="msgprojal001", media_id="gmproj000001"),
                # Inferable: referenced by Alice's and Bob's project chats.
                ChatMediaReference(message_id="msgprojal001", media_id="gmambig00001"),
                ChatMediaReference(message_id="msgprojbob001", media_id="gmambig00001"),
            ])
            await s.commit()
            # Notebooks + NotebookSource rows, seeded against rows the
            # review already lists (so the exact-18 review counts are
            # unchanged — sources are not review items). The file/chat
            # sources pin the quarantine-remove cleanup: two accounts'
            # file sources on the same listed file (Bob's pins the
            # all-accounts scoping), a url source via file_id, a file
            # source on a DIFFERENT (linked, unlisted) file that must
            # survive, both accounts' chat sources on the listed chat,
            # and a note source that must survive a chat removal.
            # A ProjectWebpage link on Bob's file source proves the
            # ON DELETE CASCADE when that source goes.
            s.add_all([
                Notebook(id="nb0000000001", user_id=ALICE, name="Alice notebook"),
                Notebook(id="nb0000000002", user_id=BOB, name="Bob notebook"),
            ])
            await s.commit()
            s.add_all([
                NotebookSource(id="srcfilebob001", notebook_id="nb0000000002",
                               user_id=BOB, kind="file", ref="ufoldbytes01",
                               summary_text="stale summary of old.bin"),
                NotebookSource(id="srcfileal001", notebook_id="nb0000000001",
                               user_id=ALICE, kind="file", ref="ufoldbytes01"),
                NotebookSource(id="srcurlalice01", notebook_id="nb0000000001",
                               user_id=ALICE, kind="url",
                               ref="https://example.invalid/old-place",
                               file_id="ufoldplace01"),
                NotebookSource(id="srcfileoth001", notebook_id="nb0000000001",
                               user_id=ALICE, kind="file", ref="uflinked0001"),
                NotebookSource(id="srcchatal001", notebook_id="nb0000000001",
                               user_id=ALICE, kind="chat", ref="chatoldunk01",
                               summary_text="stale chat summary"),
                NotebookSource(id="srcchatbob001", notebook_id="nb0000000002",
                               user_id=BOB, kind="chat", ref="chatoldunk01"),
                NotebookSource(id="srcnoteal001", notebook_id="nb0000000001",
                               user_id=ALICE, kind="note", ref="note00000001"),
            ])
            await s.commit()
            s.add_all([
                ProjectWebpage(project_id="proj00000001",
                               source_id="srcfilebob001"),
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


def _review(seeded):
    db, uploads, designs = seeded
    return compute_review(db, retention_days=RETENTION_DAYS,
                          uploads_dir=uploads, designs_dir=designs)


def _items(report):
    return {(r["category"], r["row_id"]): r for r in report["items"]}


def _db_rows(db, sql, params=()):
    conn = sqlite3.connect(str(db))
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


def _source_ids(db):
    """Ids of all NotebookSource rows, for the remove-cleanup tests."""
    return {r[0] for r in _db_rows(
        db, "SELECT id FROM notebook_sources")}


ALL_SOURCE_IDS = {
    "srcfilebob001", "srcfileal001", "srcurlalice01", "srcfileoth001",
    "srcchatal001", "srcchatbob001", "srcnoteal001",
}


def _dir_snapshot(root: Path) -> dict:
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*")) if p.is_file()
    }


def test_review_lists_exactly_the_unknown_rows(seeded):
    report = _review(seeded)
    items = _items(report)
    assert set(items) == {
        ("uploaded_files", "ufoldplace01"),
        ("uploaded_files", "ufoldbytes01"),
        ("uploaded_files", "ufoldmiss001"),
        ("uploaded_files", "ufnewunk0001"),
        ("chats", "chatoldunk01"),
        ("chats", "chatnewunk01"),
        ("messages", "msgoldunk001"),
        ("messages", "msgoldunk002"),
        ("messages", "msgnewunk001"),
        ("chat_generated_media", "gmoldunref01"),
        ("chat_generated_media", "gmoldowner01"),
        ("media_disk", "media/ab12cd34ef56.json"),
        ("media_disk", "media/1234567890ab.json"),
        ("media_disk", "media/ef56ab78cd90.json"),
        ("media_disk", "media/malformed.json"),
        ("media_disk", "media/9876543210fe.png"),
        ("design_projects", "design-old-unknown"),
        ("design_projects", "orphan-design-dir"),
    }
    # Known and inferable rows never appear — including the shapes
    # Phase 3 would not adopt but the inventory still calls inferable.
    for absent in [
        ("uploaded_files", "uflinked0001"),
        ("uploaded_files", "ufambig00001"),
        ("uploaded_files", "ufowned00001"),
        ("chats", "chatprojal01"),
        ("chats", "chatprojbob01"),
        ("chats", "chatowned001"),
        ("messages", "msgprojal001"),
        ("messages", "msgprojbob001"),
        ("messages", "msgowned0001"),
        ("chat_generated_media", "gmclaimed001"),
        ("chat_generated_media", "gmalice00001"),
        ("chat_generated_media", "gmproj000001"),
        ("chat_generated_media", "gmambig00001"),
        ("media_disk", "media/cd34ef56ab78.json"),
        ("design_projects", "design-owned-alice"),
    ]:
        assert absent not in items
    # Retention clock: created_at + 30 days, eligibility, removability.
    place = items[("uploaded_files", "ufoldplace01")]
    assert place["created_at"] == "2026-01-01T00:00:00+00:00"
    assert place["review_at"] == "2026-01-31T00:00:00+00:00"
    assert place["eligible"] is True and place["removable"] is True
    assert place["reason"] is None
    assert place["label"] == "old-place.txt"
    assert "placeholder" in place["detail"]
    assert items[("uploaded_files", "ufoldbytes01")]["detail"] == \
        "stored bytes present on disk"
    assert items[("uploaded_files", "ufoldmiss001")]["detail"] == \
        "stored bytes missing from disk"
    new_file = items[("uploaded_files", "ufnewunk0001")]
    assert new_file["eligible"] is False
    assert new_file["reason"] == "retention period has not elapsed"
    assert items[("chats", "chatnewunk01")]["eligible"] is False
    # Messages are listed but go with their chat.
    msg = items[("messages", "msgoldunk001")]
    assert msg["eligible"] is True and msg["removable"] is False
    assert "parent chat" in msg["reason"]
    assert msg["label"].startswith("user: old message one")
    # Blobs have no timestamp and are prune-only / claim-the-chat-first.
    unref = items[("chat_generated_media", "gmoldunref01")]
    assert unref["created_at"] is None and unref["review_at"] is None
    assert unref["eligible"] is False and unref["removable"] is False
    assert "prune_generated_media" in unref["reason"]
    assert "unreferenced" in unref["detail"]
    ownerless = items[("chat_generated_media", "gmoldowner01")]
    assert "claim its referencing chat first" in ownerless["reason"]
    # Disk rows with no timestamp can never age out.
    orphan_bytes = items[("media_disk", "media/9876543210fe.png")]
    assert orphan_bytes["created_at"] is None and orphan_bytes["eligible"] is False
    assert "cannot age out" in orphan_bytes["reason"]
    assert "cannot age out" in items[("media_disk", "media/malformed.json")]["reason"]
    # Ownerless design rows are removable by this action: the row
    # goes with its disk directory (shutil.rmtree after the commit).
    design = items[("design_projects", "design-old-unknown")]
    assert design["eligible"] is True and design["removable"] is True
    assert design["reason"] is None
    # Orphan disk dirs have no timestamp and no row: listed forever,
    # never eligible, never removable without an operator-set review
    # date — no clock is invented for them.
    orphan_dir = items[("design_projects", "orphan-design-dir")]
    assert orphan_dir["eligible"] is False
    assert orphan_dir["removable"] is False
    assert "no creation timestamp" in orphan_dir["reason"]
    # Summary counts: listed / eligible / removable per category.
    summary = report["summary"]
    assert summary["uploaded_files"] == {"listed": 4, "eligible": 3, "removable": 3}
    assert summary["chats"] == {"listed": 2, "eligible": 1, "removable": 1}
    assert summary["messages"] == {"listed": 3, "eligible": 2, "removable": 0}
    assert summary["chat_generated_media"] == {"listed": 2, "eligible": 0, "removable": 0}
    assert summary["media_disk"] == {"listed": 5, "eligible": 2, "removable": 2}
    assert summary["design_projects"] == {"listed": 2, "eligible": 1, "removable": 1}
    assert summary["total_listed"] == 18
    assert summary["total_eligible"] == 9
    assert summary["total_removable"] == 7
    assert summary["not_listed"] == {
        "project_links_unknown": 0, "provider_keys_total": 0,
    }
    assert report["retention_days"] == RETENTION_DAYS


def test_review_changes_nothing(seeded, tmp_path, capsys):
    db, uploads, designs = seeded
    before_db = file_sha256(db)
    before_uploads = _dir_snapshot(uploads)
    before_designs = _dir_snapshot(designs)
    compute_review(db, retention_days=RETENTION_DAYS,
                   uploads_dir=uploads, designs_dir=designs)
    assert file_sha256(db) == before_db
    assert _dir_snapshot(uploads) == before_uploads
    assert _dir_snapshot(designs) == before_designs
    assert _db_rows(db, "SELECT COUNT(*) FROM security_audit") == [(0,)]
    # The CLI path too: it prints JSON and writes nothing.
    assert main(["review", str(db), "--retention-days", str(RETENTION_DAYS),
                 "--uploads-dir", str(uploads),
                 "--designs-dir", str(designs)]) == 0
    assert file_sha256(db) == before_db
    out = json.loads(capsys.readouterr().out)
    assert out["summary"]["total_listed"] == 18


def test_remove_placeholder_file_removes_only_that_row(seeded):
    db, uploads, designs = seeded
    report = _review(seeded)
    result = remove_row(db, report, category="uploaded_files",
                        row_id="ufoldplace01", retention_days=RETENTION_DAYS,
                        confirm=True)
    assert result["removed"]["row_id"] == "ufoldplace01"
    assert result["disk_removed"] == "none"
    assert result["audit_action"] == "legacy.quarantine.remove"
    assert _db_rows(db, "SELECT COUNT(*) FROM uploaded_files WHERE id='ufoldplace01'") == [(0,)]
    # Audit-first: one audit row recording the pre-removal state.
    audits = _db_rows(
        db, "SELECT run_id, user_id, action, summary FROM security_audit"
    )
    assert len(audits) == 1
    assert audits[0][0] == "ufoldplace01"
    assert audits[0][1] == "operator"
    assert audits[0][2] == "legacy.quarantine.remove"
    assert "2026-01-01" in audits[0][3] and "retention_days 30" in audits[0][3]
    # Nothing else touched: other files, chats, blobs, sidecars.
    assert _db_rows(db, "SELECT COUNT(*) FROM uploaded_files") == [(6,)]
    assert _db_rows(db, "SELECT COUNT(*) FROM chats") == [(5,)]
    assert _db_rows(db, "SELECT COUNT(*) FROM chat_generated_media") == [(6,)]
    assert (uploads / "old.bin").exists()
    assert (uploads / "media" / "ab12cd34ef56.json").exists()
    # The removed row no longer appears in a fresh review.
    assert ("uploaded_files", "ufoldplace01") not in _items(_review(seeded))


def test_remove_file_removes_referencing_notebook_sources_all_accounts(seeded):
    db, uploads, designs = seeded
    assert _source_ids(db) == ALL_SOURCE_IDS
    report = _review(seeded)
    result = remove_row(db, report, category="uploaded_files",
                        row_id="ufoldbytes01", retention_days=RETENTION_DAYS,
                        confirm=True, uploads_dir=uploads)
    assert result["notebook_sources_removed"] == 2
    assert result["disk_removed"] is True
    assert not (uploads / "old.bin").exists()
    assert _db_rows(db, "SELECT COUNT(*) FROM uploaded_files WHERE id='ufoldbytes01'") == [(0,)]
    # Both accounts' kind="file" sources on the removed file go —
    # Bob's pins the all-accounts scoping (the operator CLI has no
    # signed-in user to scope to). The stale summary_text goes with
    # the row, so summary mode can no longer serve it.
    assert _source_ids(db) == ALL_SOURCE_IDS - {"srcfilebob001", "srcfileal001"}
    # The ProjectWebpage link on Bob's deleted source cascades away.
    assert _db_rows(db, "SELECT COUNT(*) FROM project_webpages WHERE source_id='srcfilebob001'") == [(0,)]
    # Sources on other rows survive: the url source (different file),
    # the file source on a different file, both chat sources, the note.
    assert _db_rows(db, "SELECT COUNT(*) FROM notebook_sources WHERE id='srcurlalice01'") == [(1,)]
    assert _db_rows(db, "SELECT COUNT(*) FROM notebook_sources WHERE id='srcfileoth001'") == [(1,)]
    assert _db_rows(db, "SELECT COUNT(*) FROM notebook_sources WHERE kind='chat'") == [(2,)]
    assert _db_rows(db, "SELECT COUNT(*) FROM notebook_sources WHERE id='srcnoteal001'") == [(1,)]
    # Notebooks survive; exactly one audit row, as before.
    assert _db_rows(db, "SELECT COUNT(*) FROM notebooks") == [(2,)]
    assert _db_rows(db, "SELECT COUNT(*) FROM security_audit") == [(1,)]


def test_remove_file_removes_url_notebook_source(seeded):
    db, uploads, designs = seeded
    report = _review(seeded)
    result = remove_row(db, report, category="uploaded_files",
                        row_id="ufoldplace01", retention_days=RETENTION_DAYS,
                        confirm=True)
    assert result["notebook_sources_removed"] == 1
    assert result["disk_removed"] == "none"
    assert _db_rows(db, "SELECT COUNT(*) FROM uploaded_files WHERE id='ufoldplace01'") == [(0,)]
    # The kind="url" source backed by the file (file_id match) goes.
    assert _source_ids(db) == ALL_SOURCE_IDS - {"srcurlalice01"}
    # File and chat sources on other rows survive.
    assert _db_rows(db, "SELECT COUNT(*) FROM notebook_sources WHERE kind='file'") == [(3,)]
    assert _db_rows(db, "SELECT COUNT(*) FROM notebook_sources WHERE kind='chat'") == [(2,)]
    assert _db_rows(db, "SELECT COUNT(*) FROM security_audit") == [(1,)]


def test_remove_file_without_sources_reports_zero_sources(seeded):
    db, uploads, designs = seeded
    report = _review(seeded)
    result = remove_row(db, report, category="uploaded_files",
                        row_id="ufoldmiss001", retention_days=RETENTION_DAYS,
                        confirm=True, uploads_dir=uploads)
    assert result["notebook_sources_removed"] == 0
    assert result["disk_removed"] is True
    assert _db_rows(db, "SELECT COUNT(*) FROM uploaded_files WHERE id='ufoldmiss001'") == [(0,)]
    # Removal without sources behaves exactly as before.
    assert _source_ids(db) == ALL_SOURCE_IDS
    assert _db_rows(db, "SELECT COUNT(*) FROM security_audit") == [(1,)]


def test_remove_chat_removes_chat_notebook_sources_all_accounts(seeded):
    db, uploads, designs = seeded
    report = _review(seeded)
    result = remove_row(db, report, category="chats",
                        row_id="chatoldunk01", retention_days=RETENTION_DAYS,
                        confirm=True)
    assert result["messages_removed"] == 2
    assert result["notebook_sources_removed"] == 2
    assert _db_rows(db, "SELECT COUNT(*) FROM chats WHERE id='chatoldunk01'") == [(0,)]
    assert _db_rows(db, "SELECT COUNT(*) FROM messages WHERE chat_id='chatoldunk01'") == [(0,)]
    # Both accounts' kind="chat" sources on the removed chat go —
    # the same all-accounts operator scoping as the file leg, and
    # asymmetric with delete_chat, which keeps other accounts'
    # kind="chat" sources by design.
    assert _source_ids(db) == ALL_SOURCE_IDS - {"srcchatal001", "srcchatbob001"}
    # File, url and note sources in the same notebooks survive, and
    # the notebooks themselves survive.
    assert _db_rows(db, "SELECT COUNT(*) FROM notebook_sources WHERE kind='file'") == [(3,)]
    assert _db_rows(db, "SELECT COUNT(*) FROM notebook_sources WHERE kind='url'") == [(1,)]
    assert _db_rows(db, "SELECT COUNT(*) FROM notebook_sources WHERE kind='note'") == [(1,)]
    assert _db_rows(db, "SELECT COUNT(*) FROM notebooks") == [(2,)]
    # Blobs referenced only by the removed chat survive as rows.
    assert _db_rows(db, "SELECT COUNT(*) FROM chat_generated_media WHERE id='gmoldowner01'") == [(1,)]
    assert _db_rows(db, "SELECT COUNT(*) FROM security_audit") == [(1,)]


def test_remove_file_with_bytes_unlinks_inside_uploads_dir(seeded):
    db, uploads, designs = seeded
    report = _review(seeded)
    result = remove_row(db, report, category="uploaded_files",
                        row_id="ufoldbytes01", retention_days=RETENTION_DAYS,
                        confirm=True, uploads_dir=uploads)
    assert result["disk_removed"] is True
    assert result["disk_paths"] == [str(uploads / "old.bin")]
    assert _db_rows(db, "SELECT COUNT(*) FROM uploaded_files WHERE id='ufoldbytes01'") == [(0,)]
    assert not (uploads / "old.bin").exists()
    assert _db_rows(db, "SELECT COUNT(*) FROM security_audit") == [(1,)]


def test_remove_file_with_missing_bytes_succeeds(seeded):
    db, uploads, designs = seeded
    report = _review(seeded)
    result = remove_row(db, report, category="uploaded_files",
                        row_id="ufoldmiss001", retention_days=RETENTION_DAYS,
                        confirm=True, uploads_dir=uploads)
    assert result["disk_removed"] is True
    assert result["disk_error"] is None
    assert _db_rows(db, "SELECT COUNT(*) FROM uploaded_files WHERE id='ufoldmiss001'") == [(0,)]


def test_remove_chat_removes_only_its_own_messages(seeded):
    db, uploads, designs = seeded
    report = _review(seeded)
    result = remove_row(db, report, category="chats",
                        row_id="chatoldunk01", retention_days=RETENTION_DAYS,
                        confirm=True)
    assert result["messages_removed"] == 2
    assert _db_rows(db, "SELECT COUNT(*) FROM chats WHERE id='chatoldunk01'") == [(0,)]
    assert _db_rows(db, "SELECT COUNT(*) FROM messages WHERE chat_id='chatoldunk01'") == [(0,)]
    # Other chats and their messages survive.
    assert _db_rows(db, "SELECT COUNT(*) FROM chats") == [(4,)]
    assert _db_rows(db, "SELECT COUNT(*) FROM messages WHERE chat_id='chatnewunk01'") == [(1,)]
    assert _db_rows(db, "SELECT COUNT(*) FROM messages WHERE chat_id='chatprojal01'") == [(1,)]
    # Blobs referenced only by the removed chat survive as rows —
    # removal of one row never deletes another row's blob.
    assert _db_rows(db, "SELECT COUNT(*) FROM chat_generated_media WHERE id='gmoldowner01'") == [(1,)]
    assert _db_rows(db, "SELECT COUNT(*) FROM chat_generated_media WHERE id='gmclaimed001'") == [(1,)]
    assert _db_rows(db, "SELECT COUNT(*) FROM security_audit") == [(1,)]
    # In a fresh review the orphaned blob is now listed as unreferenced.
    fresh = _items(_review(seeded))
    assert ("chats", "chatoldunk01") not in fresh
    assert ("messages", "msgoldunk001") not in fresh
    assert "unreferenced" in fresh[("chat_generated_media", "gmoldowner01")]["detail"]


def test_remove_media_sidecar_removes_sidecar_and_bytes(seeded):
    db, uploads, designs = seeded
    report = _review(seeded)
    result = remove_row(db, report, category="media_disk",
                        row_id="media/ab12cd34ef56.json",
                        retention_days=RETENTION_DAYS,
                        confirm=True, uploads_dir=uploads)
    assert result["disk_removed"] is True
    assert sorted(result["disk_paths"]) == sorted([
        str(uploads / "media" / "ab12cd34ef56.json"),
        str(uploads / "media" / "ab12cd34ef56.png"),
    ])
    assert not (uploads / "media" / "ab12cd34ef56.json").exists()
    assert not (uploads / "media" / "ab12cd34ef56.png").exists()
    # Other sidecars and bytes survive.
    assert (uploads / "media" / "1234567890ab.json").exists()
    assert (uploads / "media" / "1234567890ab.png").exists()
    assert (uploads / "media" / "ef56ab78cd90.json").exists()
    assert (uploads / "media" / "9876543210fe.png").exists()
    assert _db_rows(db, "SELECT COUNT(*) FROM security_audit") == [(1,)]
    assert ("media_disk", "media/ab12cd34ef56.json") not in _items(_review(seeded))


def test_remove_design_row_with_dir_removes_row_and_dir_tree(seeded):
    db, uploads, designs = seeded
    report = _review(seeded)
    # A nested tree inside the design dir: removal is an rmtree.
    (designs / "design-old-unknown" / "index.html").write_text(
        "<h1>old</h1>", encoding="utf-8")
    (designs / "design-old-unknown" / "assets").mkdir()
    (designs / "design-old-unknown" / "assets" / "a.css").write_text(
        "x{}", encoding="utf-8")
    result = remove_row(db, report, category="design_projects",
                        row_id="design-old-unknown", retention_days=RETENTION_DAYS,
                        confirm=True, designs_dir=designs)
    assert result["disk_removed"] is True
    assert result["disk_paths"] == [str(designs / "design-old-unknown")]
    assert result["disk_error"] is None
    assert result["notebook_sources_removed"] == 0
    assert result["messages_removed"] == 0
    assert result["messages_updated"] == 0
    assert _db_rows(db, "SELECT COUNT(*) FROM design_projects WHERE project_id='design-old-unknown'") == [(0,)]
    assert not (designs / "design-old-unknown").exists()
    assert _db_rows(db, "SELECT COUNT(*) FROM security_audit") == [(1,)]
    # The owned design row and the orphan dir survive, as does
    # everything else: other files, chats, sources, disk bytes.
    assert _db_rows(db, "SELECT COUNT(*) FROM design_projects WHERE project_id='design-owned-alice'") == [(1,)]
    assert (designs / "orphan-design-dir").exists()
    assert _db_rows(db, "SELECT COUNT(*) FROM uploaded_files") == [(7,)]
    assert _db_rows(db, "SELECT COUNT(*) FROM chats") == [(5,)]
    assert _db_rows(db, "SELECT COUNT(*) FROM notebook_sources") == [(7,)]
    assert (uploads / "old.bin").exists()
    # The removed row no longer appears in a fresh review; the
    # orphan dir still does.
    fresh = _items(_review(seeded))
    assert ("design_projects", "design-old-unknown") not in fresh
    assert ("design_projects", "orphan-design-dir") in fresh


def test_remove_design_row_without_dir_succeeds(seeded):
    db, uploads, designs = seeded
    import shutil
    shutil.rmtree(designs / "design-old-unknown")
    report = _review(seeded)
    result = remove_row(db, report, category="design_projects",
                        row_id="design-old-unknown", retention_days=RETENTION_DAYS,
                        confirm=True, designs_dir=designs)
    # DECISION (pinned): the missing-bytes precedent, not the
    # placeholder one — the disk target was identified
    # (``designs/<project_id>/``), there was simply nothing left to
    # remove, so disk_removed is True with the path reported.
    assert result["disk_removed"] is True
    assert result["disk_paths"] == [str(designs / "design-old-unknown")]
    assert result["disk_error"] is None
    assert _db_rows(db, "SELECT COUNT(*) FROM design_projects WHERE project_id='design-old-unknown'") == [(0,)]
    assert _db_rows(db, "SELECT COUNT(*) FROM security_audit") == [(1,)]
    assert ("design_projects", "design-old-unknown") not in _items(_review(seeded))


def test_remove_design_reuses_review_designs_dir(seeded):
    db, uploads, designs = seeded
    report = _review(seeded)
    # Omitting --designs-dir when the reviewed report carries it
    # reuses the reviewed directory (it is part of the reviewed
    # document), so the removal succeeds — the uploads-dir
    # precedent.
    result = remove_row(db, report, category="design_projects",
                        row_id="design-old-unknown", retention_days=RETENTION_DAYS,
                        confirm=True)
    assert result["disk_removed"] is True
    assert not (designs / "design-old-unknown").exists()
    assert _db_rows(db, "SELECT COUNT(*) FROM design_projects WHERE project_id='design-old-unknown'") == [(0,)]


def test_remove_design_refuses_when_path_is_not_a_directory(seeded):
    db, uploads, designs = seeded
    import shutil
    shutil.rmtree(designs / "design-old-unknown")
    (designs / "design-old-unknown").write_text("not a dir", encoding="utf-8")
    report = _review(seeded)
    before = file_sha256(db)
    with pytest.raises(QuarantineError):
        remove_row(db, report, category="design_projects",
                   row_id="design-old-unknown", retention_days=RETENTION_DAYS,
                   confirm=True, designs_dir=designs)
    assert file_sha256(db) == before
    assert _db_rows(db, "SELECT COUNT(*) FROM security_audit") == [(0,)]
    assert (designs / "design-old-unknown").is_file()


def test_remove_design_refusals(seeded, tmp_path):
    db, uploads, designs = seeded
    report = _review(seeded)
    # A not-yet-due ownerless design row, added in this test only
    # (the exact-18 fixture is untouched — this row is added after
    # seeding, so the review counts in the other tests are unchanged).
    conn = sqlite3.connect(str(db))
    conn.execute(
        "INSERT INTO design_projects (project_id, owner_id, created_at) "
        "VALUES (?, NULL, ?)",
        ("design-new-unknown",
         datetime.now(UTC).replace(tzinfo=None).strftime("%Y-%m-%d %H:%M:%S.%f")),
    )
    conn.commit()
    conn.close()
    (designs / "design-new-unknown").mkdir()
    fresh_report = _review(seeded)
    new_item = _items(fresh_report)[("design_projects", "design-new-unknown")]
    assert new_item["eligible"] is False
    assert new_item["removable"] is True
    assert new_item["reason"] == "retention period has not elapsed"
    before = file_sha256(db)
    # Orphan disk dir: never eligible, never removable without an
    # operator-set review date (none is set here).
    with pytest.raises(QuarantineError):
        remove_row(db, report, category="design_projects",
                   row_id="orphan-design-dir", retention_days=RETENTION_DAYS,
                   confirm=True, designs_dir=designs)
    # Not-yet-due row.
    with pytest.raises(QuarantineError):
        remove_row(db, fresh_report, category="design_projects",
                   row_id="design-new-unknown", retention_days=RETENTION_DAYS,
                   confirm=True, designs_dir=designs)
    # Without --confirm.
    with pytest.raises(QuarantineError):
        remove_row(db, report, category="design_projects",
                   row_id="design-old-unknown", retention_days=RETENTION_DAYS,
                   confirm=False, designs_dir=designs)
    # Mismatched retention days.
    with pytest.raises(QuarantineError):
        remove_row(db, report, category="design_projects",
                   row_id="design-old-unknown", retention_days=31,
                   confirm=True, designs_dir=designs)
    # Mismatched --designs-dir.
    other_designs = tmp_path / "other-designs"
    other_designs.mkdir()
    with pytest.raises(QuarantineError):
        remove_row(db, report, category="design_projects",
                   row_id="design-old-unknown", retention_days=RETENTION_DAYS,
                   confirm=True, designs_dir=other_designs)
    # No --designs-dir anywhere: the review was computed without one
    # and none is given, so the operator cannot prove the row has no
    # disk directory (this fixture's dir does exist) — refused
    # rather than risk orphaning it; re-review with --designs-dir.
    no_dir_report = compute_review(db, retention_days=RETENTION_DAYS,
                                   uploads_dir=uploads)
    assert no_dir_report["designs_dir"] is None
    with pytest.raises(QuarantineError):
        remove_row(db, no_dir_report, category="design_projects",
                   row_id="design-old-unknown", retention_days=RETENTION_DAYS,
                   confirm=True)
    # A row never in the report (owned, so unlisted) cannot be removed.
    with pytest.raises(QuarantineError):
        remove_row(db, report, category="design_projects",
                   row_id="design-owned-alice", retention_days=RETENTION_DAYS,
                   confirm=True, designs_dir=designs)
    with pytest.raises(QuarantineError):
        remove_row(db, report, category="design_projects",
                   row_id="design-no-such-row", retention_days=RETENTION_DAYS,
                   confirm=True, designs_dir=designs)
    # Every refusal left the database, the audit log and the disk untouched.
    assert file_sha256(db) == before
    assert _db_rows(db, "SELECT COUNT(*) FROM security_audit") == [(0,)]
    assert (designs / "design-old-unknown").exists()
    assert (designs / "orphan-design-dir").exists()
    assert (designs / "design-new-unknown").exists()


def test_remove_design_refuses_out_of_band_claim(seeded):
    db, uploads, designs = seeded
    report = _review(seeded)
    # The row was claimed out-of-band after the review, so it is no
    # longer unknown.
    conn = sqlite3.connect(str(db))
    conn.execute("UPDATE design_projects SET owner_id=? WHERE project_id='design-old-unknown'", (ALICE,))
    conn.commit()
    conn.close()
    before = file_sha256(db)
    with pytest.raises(QuarantineError):
        remove_row(db, report, category="design_projects",
                   row_id="design-old-unknown", retention_days=RETENTION_DAYS,
                   confirm=True, designs_dir=designs)
    # The out-of-band change itself is the only change.
    assert file_sha256(db) == before
    assert _db_rows(db, "SELECT owner_id FROM design_projects WHERE project_id='design-old-unknown'") == [(ALICE,)]
    assert _db_rows(db, "SELECT COUNT(*) FROM security_audit") == [(0,)]
    assert (designs / "design-old-unknown").exists()


def test_cli_review_and_remove_design_roundtrip(seeded, tmp_path, capsys):
    db, uploads, designs = seeded
    review_path = tmp_path / "design-review.json"
    assert main(["review", str(db), "--retention-days", str(RETENTION_DAYS),
                 "--uploads-dir", str(uploads), "--designs-dir", str(designs),
                 "--output", str(review_path)]) == 0
    capsys.readouterr()
    # No --confirm: refused.
    assert main(["remove", str(db), "--report", str(review_path),
                 "--retention-days", str(RETENTION_DAYS),
                 "--category", "design_projects", "--row-id", "design-old-unknown",
                 "--designs-dir", str(designs)]) == 1
    assert _db_rows(db, "SELECT COUNT(*) FROM security_audit") == [(0,)]
    assert (designs / "design-old-unknown").exists()
    remove_path = tmp_path / "design-removed.json"
    assert main(["remove", str(db), "--report", str(review_path),
                 "--retention-days", str(RETENTION_DAYS),
                 "--category", "design_projects", "--row-id", "design-old-unknown",
                 "--confirm", "--designs-dir", str(designs),
                 "--note", "operator reviewed 2026-12-04",
                 "--output", str(remove_path)]) == 0
    capsys.readouterr()
    result = json.loads(remove_path.read_text(encoding="utf-8"))
    assert result["audit_action"] == "legacy.quarantine.remove"
    assert result["removed"]["row_id"] == "design-old-unknown"
    assert result["disk_removed"] is True
    assert _db_rows(db, "SELECT COUNT(*) FROM design_projects WHERE project_id='design-old-unknown'") == [(0,)]
    assert not (designs / "design-old-unknown").exists()
    audit = _db_rows(db, "SELECT summary FROM security_audit")
    assert len(audit) == 1
    assert "operator reviewed 2026-12-04" in audit[0][0]


def test_remove_refuses_before_retention_elapsed(seeded):
    db, uploads, designs = seeded
    report = _review(seeded)
    before = file_sha256(db)
    with pytest.raises(QuarantineError):
        remove_row(db, report, category="uploaded_files",
                   row_id="ufnewunk0001", retention_days=RETENTION_DAYS,
                   confirm=True)
    with pytest.raises(QuarantineError):
        remove_row(db, report, category="chats",
                   row_id="chatnewunk01", retention_days=RETENTION_DAYS,
                   confirm=True)
    with pytest.raises(QuarantineError):
        remove_row(db, report, category="media_disk",
                   row_id="media/1234567890ab.json",
                   retention_days=RETENTION_DAYS,
                   confirm=True, uploads_dir=uploads)
    assert file_sha256(db) == before
    assert _db_rows(db, "SELECT COUNT(*) FROM security_audit") == [(0,)]
    assert (uploads / "media" / "1234567890ab.png").exists()


def test_remove_refuses_non_removable_rows(seeded):
    db, uploads, designs = seeded
    report = _review(seeded)
    before = file_sha256(db)
    # Blobs: prunable only via prune_generated_media.
    with pytest.raises(QuarantineError):
        remove_row(db, report, category="chat_generated_media",
                   row_id="gmoldunref01", retention_days=RETENTION_DAYS,
                   confirm=True)
    # Messages: removed with their parent chat.
    with pytest.raises(QuarantineError):
        remove_row(db, report, category="messages",
                   row_id="msgoldunk001", retention_days=RETENTION_DAYS,
                   confirm=True)
    assert file_sha256(db) == before
    assert _db_rows(db, "SELECT COUNT(*) FROM security_audit") == [(0,)]


def test_remove_refuses_without_confirm_and_with_stale_report(seeded):
    db, uploads, designs = seeded
    report = _review(seeded)
    before = file_sha256(db)
    with pytest.raises(QuarantineError):
        remove_row(db, report, category="uploaded_files",
                   row_id="ufoldplace01", retention_days=RETENTION_DAYS,
                   confirm=False)
    assert file_sha256(db) == before
    # A report with a different retention period than the removal asks for.
    with pytest.raises(QuarantineError):
        remove_row(db, report, category="uploaded_files",
                   row_id="ufoldplace01", retention_days=31, confirm=True)
    assert file_sha256(db) == before
    # A report for a changed database: the row was claimed out-of-band
    # after the review, so it is no longer unknown.
    conn = sqlite3.connect(str(db))
    conn.execute("UPDATE uploaded_files SET owner_id=? WHERE id='ufoldplace01'", (ALICE,))
    conn.commit()
    conn.close()
    with pytest.raises(QuarantineError):
        remove_row(db, report, category="uploaded_files",
                   row_id="ufoldplace01", retention_days=RETENTION_DAYS,
                   confirm=True)
    # The out-of-band change itself is the only change.
    assert _db_rows(db, "SELECT owner_id FROM uploaded_files WHERE id='ufoldplace01'") == [(ALICE,)]
    assert _db_rows(db, "SELECT COUNT(*) FROM security_audit") == [(0,)]
    # A row that was never in the report cannot be removed from it.
    with pytest.raises(QuarantineError):
        remove_row(db, report, category="uploaded_files",
                   row_id="uflinked0001", retention_days=RETENTION_DAYS,
                   confirm=True)


def test_remove_requires_matching_uploads_dir(seeded, tmp_path):
    db, uploads, designs = seeded
    report = _review(seeded)
    before = file_sha256(db)
    other_dir = tmp_path / "other-uploads"
    other_dir.mkdir()
    # A different uploads dir than the review's.
    with pytest.raises(QuarantineError):
        remove_row(db, report, category="uploaded_files",
                   row_id="ufoldbytes01", retention_days=RETENTION_DAYS,
                   confirm=True, uploads_dir=other_dir)
    assert file_sha256(db) == before
    # No uploads dir anywhere: a review computed without one cannot
    # resolve the stored bytes, so removal is refused.
    no_dir_report = compute_review(db, retention_days=RETENTION_DAYS)
    assert no_dir_report["uploads_dir"] is None
    with pytest.raises(QuarantineError):
        remove_row(db, no_dir_report, category="uploaded_files",
                   row_id="ufoldbytes01", retention_days=RETENTION_DAYS,
                   confirm=True)
    assert file_sha256(db) == before
    assert _db_rows(db, "SELECT COUNT(*) FROM uploaded_files WHERE id='ufoldbytes01'") == [(1,)]
    assert (uploads / "old.bin").exists()
    assert _db_rows(db, "SELECT COUNT(*) FROM security_audit") == [(0,)]
    # But omitting --uploads-dir when the reviewed report carries it
    # reuses the reviewed directory (it is part of the reviewed
    # document), so the removal succeeds.
    result = remove_row(db, report, category="uploaded_files",
                        row_id="ufoldbytes01", retention_days=RETENTION_DAYS,
                        confirm=True)
    assert result["disk_removed"] is True
    assert not (uploads / "old.bin").exists()


def test_review_on_empty_database_and_guards(tmp_path):
    empty = tmp_path / "empty.db"
    sqlite3.connect(str(empty)).close()
    report = compute_review(empty, retention_days=RETENTION_DAYS)
    assert report["items"] == []
    assert report["summary"]["total_listed"] == 0
    result = None
    with pytest.raises(QuarantineError):
        remove_row(empty, report, category="uploaded_files", row_id="nope",
                   retention_days=RETENTION_DAYS, confirm=True)
    assert result is None

    with pytest.raises(FileNotFoundError):
        compute_review(tmp_path / "no-such.db", retention_days=RETENTION_DAYS)
    with pytest.raises(QuarantineError):
        compute_review(empty, retention_days=0)
    with pytest.raises(QuarantineError):
        compute_review(empty, retention_days=-5)

    live = tmp_path / "history" / "sangam.db"
    live.parent.mkdir()
    sqlite3.connect(str(live)).close()
    with pytest.raises(QuarantineError):
        compute_review(live, retention_days=RETENTION_DAYS)


def test_cli_review_and_remove_roundtrip(seeded, tmp_path, capsys):
    db, uploads, designs = seeded
    review_path = tmp_path / "review.json"
    assert main(["review", str(db), "--retention-days", str(RETENTION_DAYS),
                 "--uploads-dir", str(uploads), "--designs-dir", str(designs),
                 "--output", str(review_path)]) == 0
    capsys.readouterr()
    # No --confirm: refused.
    assert main(["remove", str(db), "--report", str(review_path),
                 "--retention-days", str(RETENTION_DAYS),
                 "--category", "uploaded_files", "--row-id", "ufoldplace01"]) == 1
    assert _db_rows(db, "SELECT COUNT(*) FROM security_audit") == [(0,)]
    remove_path = tmp_path / "removed.json"
    assert main(["remove", str(db), "--report", str(review_path),
                 "--retention-days", str(RETENTION_DAYS),
                 "--category", "uploaded_files", "--row-id", "ufoldplace01",
                 "--confirm", "--note", "operator reviewed 2026-12-04",
                 "--output", str(remove_path)]) == 0
    capsys.readouterr()
    result = json.loads(remove_path.read_text(encoding="utf-8"))
    assert result["audit_action"] == "legacy.quarantine.remove"
    assert result["removed"]["row_id"] == "ufoldplace01"
    assert _db_rows(db, "SELECT COUNT(*) FROM uploaded_files WHERE id='ufoldplace01'") == [(0,)]
    audit = _db_rows(db, "SELECT summary FROM security_audit")
    assert len(audit) == 1
    assert "operator reviewed 2026-12-04" in audit[0][0]


# --- Operator-set review dates (2026-12-04, SG-0094/SG-0147) -----------
# A listed timestamp-less media_disk item (bytes with no sidecar, a
# malformed sidecar, a sidecar with no created_at field) can be given
# an effective created_at by the operator. The date is recorded in an
# operator-side JSON dates file (--review-dates), never in the review
# report, the database, or the sidecar, and never from file mtime.
# The review then applies the normal retention clock to that date,
# and removal follows the existing remove discipline exactly.

OLD_DATE = "2026-01-01T00:00:00+00:00"


def _audit_actions(db):
    return _db_rows(db, "SELECT action FROM security_audit ORDER BY created_at, id")


def _dates_review(seeded, dates_path):
    db, uploads, designs = seeded
    return compute_review(
        db, retention_days=RETENTION_DAYS, uploads_dir=uploads,
        designs_dir=designs,
        review_dates=load_review_dates(dates_path),
    )


def test_review_without_dates_is_unchanged(seeded):
    # The exact-18 set is unchanged for rows without an operator-set
    # date: no date applied, every item's timestamp is from its record.
    report = _review(seeded)
    assert report["review_dates_applied"] == 0
    assert all(r["created_at_source"] == "record" for r in report["items"])
    assert report["summary"]["total_listed"] == 18


def test_set_review_date_for_orphan_bytes_then_remove(seeded, tmp_path):
    db, uploads, designs = seeded
    dates_path = tmp_path / "dates.json"
    result = set_review_date(
        db, dates_path, category="media_disk",
        row_id="media/9876543210fe.png",
        effective_created_at=OLD_DATE, retention_days=RETENTION_DAYS,
        uploads_dir=uploads, designs_dir=designs,
        note="operator reviewed 2026-12-04",
    )
    assert result["audit_action"] == "legacy.quarantine.set_review_date"
    assert result["set"]["effective_created_at"] == OLD_DATE
    assert result["set"]["review_at"] == "2026-01-31T00:00:00+00:00"
    assert result["set"]["created_at_source"] == "operator"
    # The dates file records the date; the set is audited first.
    assert load_review_dates(dates_path) == {
        ("media_disk", "media/9876543210fe.png"):
            datetime(2026, 1, 1, tzinfo=UTC),
    }
    audits = _db_rows(
        db, "SELECT run_id, user_id, action, summary FROM security_audit"
    )
    assert len(audits) == 1
    assert audits[0][0] == "media/9876543210fe.png"
    assert audits[0][1] == "operator"
    assert audits[0][2] == "legacy.quarantine.set_review_date"
    assert OLD_DATE[:10] in audits[0][3]
    assert "operator reviewed 2026-12-04" in audits[0][3]
    # The review now honours the date with the normal clock.
    report = _dates_review(seeded, dates_path)
    assert report["review_dates_applied"] == 1
    item = _items(report)[("media_disk", "media/9876543210fe.png")]
    assert item["created_at"] == OLD_DATE
    assert item["created_at_source"] == "operator"
    assert item["review_at"] == "2026-01-31T00:00:00+00:00"
    assert item["eligible"] is True and item["removable"] is True
    assert item["reason"] is None
    assert report["summary"]["media_disk"] == {
        "listed": 5, "eligible": 3, "removable": 3}
    assert report["summary"]["total_eligible"] == 10
    assert report["summary"]["total_removable"] == 8
    assert report["summary"]["total_listed"] == 18
    # Without the dates file the same row is still timestamp-less —
    # the date lives in the file, not in the database or the disk.
    plain = _items(_review(seeded))
    assert plain[("media_disk", "media/9876543210fe.png")]["created_at"] is None
    assert plain[("media_disk", "media/9876543210fe.png")]["eligible"] is False
    # Removal follows the normal path: exactly one audit row for
    # the removal, the bytes gone, the path reported once.
    result = remove_row(
        db, report, category="media_disk",
        row_id="media/9876543210fe.png", retention_days=RETENTION_DAYS,
        confirm=True, uploads_dir=uploads,
        review_dates=load_review_dates(dates_path),
    )
    assert result["disk_removed"] is True
    assert result["disk_paths"] == [str(uploads / "media" / "9876543210fe.png")]
    assert result["removed"]["created_at"] == OLD_DATE
    assert result["removed"]["created_at_source"] == "operator"
    assert not (uploads / "media" / "9876543210fe.png").exists()
    assert _audit_actions(db) == [
        ("legacy.quarantine.set_review_date",),
        ("legacy.quarantine.remove",),
    ]
    assert ("media_disk", "media/9876543210fe.png") not in _items(
        _dates_review(seeded, dates_path))


def test_set_review_date_for_malformed_sidecar_then_remove(seeded, tmp_path):
    db, uploads, designs = seeded
    dates_path = tmp_path / "dates.json"
    set_review_date(
        db, dates_path, category="media_disk",
        row_id="media/malformed.json",
        effective_created_at=OLD_DATE, retention_days=RETENTION_DAYS,
        uploads_dir=uploads, designs_dir=designs,
    )
    report = _dates_review(seeded, dates_path)
    item = _items(report)[("media_disk", "media/malformed.json")]
    assert item["created_at"] == OLD_DATE
    assert item["created_at_source"] == "operator"
    assert item["eligible"] is True and item["removable"] is True
    result = remove_row(
        db, report, category="media_disk", row_id="media/malformed.json",
        retention_days=RETENTION_DAYS, confirm=True, uploads_dir=uploads,
        review_dates=load_review_dates(dates_path),
    )
    assert result["disk_removed"] is True
    assert result["disk_paths"] == [str(uploads / "media" / "malformed.json")]
    assert not (uploads / "media" / "malformed.json").exists()
    # The orphan bytes and the other sidecars survive.
    assert (uploads / "media" / "9876543210fe.png").exists()
    assert (uploads / "media" / "ab12cd34ef56.json").exists()
    assert _audit_actions(db) == [
        ("legacy.quarantine.set_review_date",),
        ("legacy.quarantine.remove",),
    ]


def test_set_review_date_for_sidecar_without_created_at(seeded, tmp_path):
    db, uploads, designs = seeded
    # Seeded in this test only (the exact-18 fixture is untouched):
    # a sidecar with no created_at field, plus its bytes.
    (uploads / "media" / "aa11bb22cc33.json").write_text(json.dumps({
        "id": "aa11bb22cc33", "filename": "no-clock.png",
        "mime_type": "image/png", "size_bytes": 5,
    }), encoding="utf-8")
    (uploads / "media" / "aa11bb22cc33.png").write_bytes(b"png-noclock")
    plain = _items(_review(seeded))
    item = plain[("media_disk", "media/aa11bb22cc33.json")]
    assert item["created_at"] is None and item["eligible"] is False
    assert item["removable"] is True
    # _item forces "retention period has not elapsed" for any
    # removable-but-not-yet-eligible row, so the sidecar's more
    # specific "no creation timestamp in sidecar" reason passed by
    # _review_media_disk never surfaces (pre-existing behaviour,
    # unchanged by this batch).
    assert item["reason"] == "retention period has not elapsed"
    dates_path = tmp_path / "dates.json"
    set_review_date(
        db, dates_path, category="media_disk",
        row_id="media/aa11bb22cc33.json",
        effective_created_at=OLD_DATE, retention_days=RETENTION_DAYS,
        uploads_dir=uploads, designs_dir=designs,
    )
    report = _dates_review(seeded, dates_path)
    item = _items(report)[("media_disk", "media/aa11bb22cc33.json")]
    assert item["created_at"] == OLD_DATE
    assert item["eligible"] is True and item["removable"] is True
    result = remove_row(
        db, report, category="media_disk", row_id="media/aa11bb22cc33.json",
        retention_days=RETENTION_DAYS, confirm=True, uploads_dir=uploads,
        review_dates=load_review_dates(dates_path),
    )
    assert result["disk_removed"] is True
    assert sorted(result["disk_paths"]) == sorted([
        str(uploads / "media" / "aa11bb22cc33.json"),
        str(uploads / "media" / "aa11bb22cc33.png"),
    ])
    assert not (uploads / "media" / "aa11bb22cc33.json").exists()
    assert not (uploads / "media" / "aa11bb22cc33.png").exists()


def test_set_review_date_refusals(seeded, tmp_path):
    db, uploads, designs = seeded
    dates_path = tmp_path / "dates.json"
    before = file_sha256(db)

    def _refuse(**kwargs):
        with pytest.raises(QuarantineError):
            set_review_date(
                db, dates_path, retention_days=RETENTION_DAYS,
                uploads_dir=uploads, designs_dir=designs, **kwargs)

    # A row not in the report (never listed, or owned so unlisted).
    _refuse(category="media_disk", row_id="media/no-such.png",
            effective_created_at=OLD_DATE)
    _refuse(category="media_disk", row_id="media/cd34ef56ab78.json",
            effective_created_at=OLD_DATE)
    # A row that already has a clock.
    _refuse(category="media_disk", row_id="media/ab12cd34ef56.json",
            effective_created_at=OLD_DATE)
    # Non-media_disk categories are out of scope: a blob (DB row,
    # prune-only) and a file row (already has a clock anyway). An
    # orphan design dir IS in scope since the 2026-12-04 orphan-dir
    # batch (see the section at the end of this file); a design
    # row already has a clock and is refused on that ground.
    _refuse(category="chat_generated_media", row_id="gmoldunref01",
            effective_created_at=OLD_DATE)
    _refuse(category="design_projects", row_id="design-old-unknown",
            effective_created_at=OLD_DATE)
    _refuse(category="uploaded_files", row_id="ufoldplace01",
            effective_created_at=OLD_DATE)
    # A future date, and an unparseable one.
    _refuse(category="media_disk", row_id="media/9876543210fe.png",
            effective_created_at="2999-01-01T00:00:00+00:00")
    _refuse(category="media_disk", row_id="media/9876543210fe.png",
            effective_created_at="not-a-date")
    # Every refusal left the database, the audit log and the disk
    # untouched, and no dates file was created.
    assert file_sha256(db) == before
    assert _db_rows(db, "SELECT COUNT(*) FROM security_audit") == [(0,)]
    assert not dates_path.exists()
    assert (uploads / "media" / "9876543210fe.png").exists()


def test_set_review_date_change_and_clear(seeded, tmp_path):
    db, uploads, designs = seeded
    dates_path = tmp_path / "dates.json"
    set_review_date(
        db, dates_path, category="media_disk",
        row_id="media/9876543210fe.png",
        effective_created_at=OLD_DATE, retention_days=RETENTION_DAYS,
        uploads_dir=uploads, designs_dir=designs,
    )
    # Re-setting overwrites: the latest date wins, each set audited.
    set_review_date(
        db, dates_path, category="media_disk",
        row_id="media/9876543210fe.png",
        effective_created_at="2025-12-01T00:00:00+00:00",
        retention_days=RETENTION_DAYS,
        uploads_dir=uploads, designs_dir=designs,
    )
    assert load_review_dates(dates_path) == {
        ("media_disk", "media/9876543210fe.png"):
            datetime(2025, 12, 1, tzinfo=UTC),
    }
    item = _items(_dates_review(seeded, dates_path))[
        ("media_disk", "media/9876543210fe.png")]
    assert item["created_at"] == "2025-12-01T00:00:00+00:00"
    assert _audit_actions(db) == [
        ("legacy.quarantine.set_review_date",),
        ("legacy.quarantine.set_review_date",),
    ]
    # Clearing removes the entry and writes a clear audit row; the
    # row is timestamp-less again, listed but never eligible.
    result = clear_review_date(
        db, dates_path, category="media_disk",
        row_id="media/9876543210fe.png")
    assert result["audit_action"] == "legacy.quarantine.clear_review_date"
    assert load_review_dates(dates_path) == {}
    item = _items(_review(seeded))[("media_disk", "media/9876543210fe.png")]
    assert item["created_at"] is None and item["eligible"] is False
    assert item["removable"] is False
    assert _audit_actions(db) == [
        ("legacy.quarantine.set_review_date",),
        ("legacy.quarantine.set_review_date",),
        ("legacy.quarantine.clear_review_date",),
    ]
    # Clearing a row with no entry is refused, with nothing written.
    before = file_sha256(db)
    with pytest.raises(QuarantineError):
        clear_review_date(db, dates_path, category="media_disk",
                          row_id="media/9876543210fe.png")
    assert file_sha256(db) == before
    assert _db_rows(db, "SELECT COUNT(*) FROM security_audit") == [(3,)]


def test_remove_with_operator_date_refusals(seeded, tmp_path):
    db, uploads, designs = seeded
    dates_path = tmp_path / "dates.json"
    set_review_date(
        db, dates_path, category="media_disk",
        row_id="media/9876543210fe.png",
        effective_created_at=OLD_DATE, retention_days=RETENTION_DAYS,
        uploads_dir=uploads, designs_dir=designs,
    )
    report = _dates_review(seeded, dates_path)
    dates = load_review_dates(dates_path)
    before = file_sha256(db)

    def _refuse_remove(**kwargs):
        with pytest.raises(QuarantineError):
            remove_row(db, report, category="media_disk",
                       row_id="media/9876543210fe.png",
                       retention_days=RETENTION_DAYS, **kwargs)

    # Without --confirm.
    _refuse_remove(confirm=False, uploads_dir=uploads, review_dates=dates)
    # Mismatched retention days.
    with pytest.raises(QuarantineError):
        remove_row(db, report, category="media_disk",
                   row_id="media/9876543210fe.png", retention_days=31,
                   confirm=True, uploads_dir=uploads, review_dates=dates)
    # The report applied dates but no dates file was given.
    _refuse_remove(confirm=True, uploads_dir=uploads)
    # The dates file was edited between review and remove: the
    # reviewed operator date no longer matches the fresh one.
    edited = json.loads(dates_path.read_text(encoding="utf-8"))
    edited["dates"][0]["effective_created_at"] = "2026-01-02T00:00:00+00:00"
    dates_path.write_text(json.dumps(edited), encoding="utf-8")
    _refuse_remove(confirm=True, uploads_dir=uploads,
                   review_dates=load_review_dates(dates_path))
    # Restore the reviewed date, then delete the bytes before
    # removal: the fresh recompute no longer lists the row.
    edited["dates"][0]["effective_created_at"] = OLD_DATE
    dates_path.write_text(json.dumps(edited), encoding="utf-8")
    (uploads / "media" / "9876543210fe.png").unlink()
    _refuse_remove(confirm=True, uploads_dir=uploads,
                   review_dates=load_review_dates(dates_path))
    # Every refusal left the database and the audit log untouched:
    # only the set-review-date audit row exists.
    assert file_sha256(db) == before
    assert _audit_actions(db) == [("legacy.quarantine.set_review_date",)]


def test_cli_set_review_date_roundtrip(seeded, tmp_path, capsys):
    db, uploads, designs = seeded
    dates_path = tmp_path / "dates.json"
    review_path = tmp_path / "review.json"
    assert main(["review", str(db), "--retention-days", str(RETENTION_DAYS),
                 "--uploads-dir", str(uploads), "--designs-dir", str(designs),
                 "--output", str(review_path)]) == 0
    capsys.readouterr()
    # A future date is refused on the CLI too.
    assert main(["set-review-date", str(db), "--review-dates", str(dates_path),
                 "--category", "media_disk",
                 "--row-id", "media/9876543210fe.png",
                 "--effective-created-at", "2999-01-01T00:00:00+00:00",
                 "--retention-days", str(RETENTION_DAYS),
                 "--uploads-dir", str(uploads),
                 "--designs-dir", str(designs)]) == 1
    assert _db_rows(db, "SELECT COUNT(*) FROM security_audit") == [(0,)]
    assert not dates_path.exists()
    assert main(["set-review-date", str(db), "--review-dates", str(dates_path),
                 "--category", "media_disk",
                 "--row-id", "media/9876543210fe.png",
                 "--effective-created-at", OLD_DATE,
                 "--retention-days", str(RETENTION_DAYS),
                 "--uploads-dir", str(uploads),
                 "--designs-dir", str(designs),
                 "--note", "operator reviewed 2026-12-04"]) == 0
    capsys.readouterr()
    dated_path = tmp_path / "dated-review.json"
    assert main(["review", str(db), "--retention-days", str(RETENTION_DAYS),
                 "--uploads-dir", str(uploads), "--designs-dir", str(designs),
                 "--review-dates", str(dates_path),
                 "--output", str(dated_path)]) == 0
    capsys.readouterr()
    # No --confirm: refused.
    assert main(["remove", str(db), "--report", str(dated_path),
                 "--retention-days", str(RETENTION_DAYS),
                 "--category", "media_disk",
                 "--row-id", "media/9876543210fe.png",
                 "--uploads-dir", str(uploads),
                 "--review-dates", str(dates_path)]) == 1
    assert _db_rows(db, "SELECT COUNT(*) FROM security_audit") == [(1,)]
    assert (uploads / "media" / "9876543210fe.png").exists()
    remove_path = tmp_path / "removed.json"
    assert main(["remove", str(db), "--report", str(dated_path),
                 "--retention-days", str(RETENTION_DAYS),
                 "--category", "media_disk",
                 "--row-id", "media/9876543210fe.png",
                 "--confirm", "--uploads-dir", str(uploads),
                 "--review-dates", str(dates_path),
                 "--output", str(remove_path)]) == 0
    capsys.readouterr()
    result = json.loads(remove_path.read_text(encoding="utf-8"))
    assert result["audit_action"] == "legacy.quarantine.remove"
    assert result["removed"]["row_id"] == "media/9876543210fe.png"
    assert result["removed"]["created_at_source"] == "operator"
    assert result["disk_removed"] is True
    assert not (uploads / "media" / "9876543210fe.png").exists()
    assert _audit_actions(db) == [
        ("legacy.quarantine.set_review_date",),
        ("legacy.quarantine.remove",),
    ]
    # Clearing the (now pointless) entry still works on the CLI.
    assert main(["clear-review-date", str(db),
                 "--review-dates", str(dates_path),
                 "--category", "media_disk",
                 "--row-id", "media/9876543210fe.png"]) == 0
    assert load_review_dates(dates_path) == {}

# ---------------------------------------------------------------------------
# uploads_disk: top-level uploads files with no uploaded_files row
# (2026-12-04, SG-0094/SG-0147, plain uploads listing gap — the last
# unlisted legacy artefact class). Row-less files are seeded in-test
# only; the exact-18 fixture is untouched.
# ---------------------------------------------------------------------------


def _seed_rowless_files(seeded, tmp_path):
    """Add disk files to the seeded fixture; returns their paths."""
    db, uploads, designs = seeded
    orphan = uploads / "orphan123.bin"
    orphan.write_bytes(b"orphan-bytes")
    outside = tmp_path / "outside.bin"
    outside.write_bytes(b"outside-bytes")
    link_out = uploads / "link-to-outside.bin"
    link_out.symlink_to(outside)
    return orphan, outside, link_out


def test_review_fixture_without_rowless_files_lists_no_uploads_disk(seeded):
    # The exact-18 set is unchanged: the fixture's only top-level
    # uploads file (old.bin) is a live row's bytes, so no
    # uploads_disk item appears and the totals stay 18 / 9 / 7.
    report = _review(seeded)
    assert report["summary"]["uploads_disk"] == {
        "listed": 0, "eligible": 0, "removable": 0}
    assert report["summary"]["total_listed"] == 18
    assert report["summary"]["total_eligible"] == 9
    assert report["summary"]["total_removable"] == 7


def test_review_lists_uploads_disk_file_with_no_row(seeded, tmp_path):
    db, uploads, designs = seeded
    orphan, outside, link_out = _seed_rowless_files(seeded, tmp_path)
    # A file with a live row is NOT listed as disk-only: old.bin
    # is ufoldbytes01's bytes (absolute stored_path), and linked.bin
    # / owned.bin are rows' bytes via relative stored_path
    # (uflinked0001 inferable, ufowned00001 owned).
    (uploads / "linked.bin").write_bytes(b"linked-bytes")
    (uploads / "owned.bin").write_bytes(b"owned-bytes")
    # A media/ file belongs to media_disk, and a file inside a
    # subdirectory is never enumerated as a plain upload.
    (uploads / "media" / "extra.bin").write_bytes(b"extra-bytes")
    subdir = uploads / "subdir"
    subdir.mkdir()
    (subdir / "inner.bin").write_bytes(b"inner-bytes")
    # A symlink to a live row's bytes is that row's bytes, not a
    # row-less file; a dangling symlink is never listed.
    (uploads / "link-to-old.bin").symlink_to(uploads / "old.bin")
    (uploads / "dangling.bin").symlink_to(tmp_path / "no-such.bin")
    report = _review(seeded)
    items = _items(report)
    orphan_item = items[("uploads_disk", "orphan123.bin")]
    assert orphan_item["label"] == "orphan123.bin"
    assert "no uploaded_files row" in orphan_item["detail"]
    assert orphan_item["created_at"] is None
    assert orphan_item["review_at"] is None
    assert orphan_item["created_at_source"] == "record"
    assert orphan_item["eligible"] is False
    assert orphan_item["removable"] is False
    assert orphan_item["reason"] == "no creation timestamp; cannot age out"
    # A symlink to a file outside the uploads dir is listed (the
    # media_disk pattern: is_file() follows the link) and flagged.
    link_item = items[("uploads_disk", "link-to-outside.bin")]
    assert "symlink" in link_item["detail"]
    assert link_item["eligible"] is False
    assert link_item["removable"] is False
    for absent in [
        ("uploads_disk", "old.bin"),
        ("uploads_disk", "linked.bin"),
        ("uploads_disk", "owned.bin"),
        ("uploads_disk", "extra.bin"),
        ("uploads_disk", "inner.bin"),
        ("uploads_disk", "subdir"),
        ("uploads_disk", "link-to-old.bin"),
        ("uploads_disk", "dangling.bin"),
    ]:
        assert absent not in items
    # The media/ file is listed by its own leg, not this one.
    assert ("media_disk", "media/extra.bin") in items
    assert report["summary"]["uploads_disk"] == {
        "listed": 2, "eligible": 0, "removable": 0}
    assert report["summary"]["media_disk"] == {
        "listed": 6, "eligible": 2, "removable": 2}
    assert report["summary"]["total_listed"] == 21


def test_set_review_date_for_uploads_disk_then_remove(seeded, tmp_path):
    db, uploads, designs = seeded
    orphan, _, _ = _seed_rowless_files(seeded, tmp_path)
    dates_path = tmp_path / "dates.json"
    result = set_review_date(
        db, dates_path, category="uploads_disk",
        row_id="orphan123.bin",
        effective_created_at=OLD_DATE, retention_days=RETENTION_DAYS,
        uploads_dir=uploads, designs_dir=designs,
        note="operator reviewed 2026-12-04",
    )
    assert result["audit_action"] == "legacy.quarantine.set_review_date"
    assert result["set"]["effective_created_at"] == OLD_DATE
    assert result["set"]["review_at"] == "2026-01-31T00:00:00+00:00"
    assert result["set"]["created_at_source"] == "operator"
    assert load_review_dates(dates_path) == {
        ("uploads_disk", "orphan123.bin"):
            datetime(2026, 1, 1, tzinfo=UTC),
    }
    audits = _db_rows(
        db, "SELECT run_id, user_id, action, summary FROM security_audit"
    )
    assert len(audits) == 1
    assert audits[0][0] == "orphan123.bin"
    assert audits[0][1] == "operator"
    assert audits[0][2] == "legacy.quarantine.set_review_date"
    assert OLD_DATE[:10] in audits[0][3]
    # The review now honours the date with the normal clock.
    report = _dates_review(seeded, dates_path)
    assert report["review_dates_applied"] == 1
    item = _items(report)[("uploads_disk", "orphan123.bin")]
    assert item["created_at"] == OLD_DATE
    assert item["created_at_source"] == "operator"
    assert item["review_at"] == "2026-01-31T00:00:00+00:00"
    assert item["eligible"] is True and item["removable"] is True
    assert item["reason"] is None
    assert report["summary"]["uploads_disk"] == {
        "listed": 2, "eligible": 1, "removable": 1}
    assert report["summary"]["total_eligible"] == 10
    assert report["summary"]["total_removable"] == 8
    assert report["summary"]["total_listed"] == 20
    # Without the dates file the same file is still timestamp-less.
    plain = _items(_review(seeded))
    assert plain[("uploads_disk", "orphan123.bin")]["created_at"] is None
    assert plain[("uploads_disk", "orphan123.bin")]["eligible"] is False
    # Removal follows the normal path: exactly one audit row for
    # the removal, the bytes gone, no DB-row cleanup (a row-less
    # file has no id to strip from messages, sources or crawls).
    result = remove_row(
        db, report, category="uploads_disk",
        row_id="orphan123.bin", retention_days=RETENTION_DAYS,
        confirm=True, uploads_dir=uploads,
        review_dates=load_review_dates(dates_path),
    )
    assert result["disk_removed"] is True
    assert result["disk_paths"] == [str(uploads / "orphan123.bin")]
    assert result["removed"]["created_at"] == OLD_DATE
    assert result["removed"]["created_at_source"] == "operator"
    assert result["messages_updated"] == 0
    assert result["notebook_sources_removed"] == 0
    assert result["crawl_pages_cleared"] == 0
    assert not (uploads / "orphan123.bin").exists()
    # The other row-less file, the live row's bytes and the media
    # orphan bytes all survive.
    assert (uploads / "link-to-outside.bin").is_symlink()
    assert (uploads / "old.bin").exists()
    assert (uploads / "media" / "9876543210fe.png").exists()
    assert _audit_actions(db) == [
        ("legacy.quarantine.set_review_date",),
        ("legacy.quarantine.remove",),
    ]
    assert ("uploads_disk", "orphan123.bin") not in _items(
        _dates_review(seeded, dates_path))


def test_set_review_date_for_uploads_disk_refusals(seeded, tmp_path):
    db, uploads, designs = seeded
    _seed_rowless_files(seeded, tmp_path)
    dates_path = tmp_path / "dates.json"
    before = file_sha256(db)

    def _refuse(**kwargs):
        with pytest.raises(QuarantineError):
            set_review_date(
                db, dates_path, retention_days=RETENTION_DAYS,
                uploads_dir=uploads, designs_dir=designs, **kwargs)

    # A row-less file that does not exist, and a file on disk that
    # is a live row's bytes (old.bin) — neither is listed.
    _refuse(category="uploads_disk", row_id="no-such.bin",
            effective_created_at=OLD_DATE)
    _refuse(category="uploads_disk", row_id="old.bin",
            effective_created_at=OLD_DATE)
    # A future date, and an unparseable one.
    _refuse(category="uploads_disk", row_id="orphan123.bin",
            effective_created_at="2999-01-01T00:00:00+00:00")
    _refuse(category="uploads_disk", row_id="orphan123.bin",
            effective_created_at="not-a-date")
    # Every refusal left the database, the audit log and the disk
    # untouched, and no dates file was created.
    assert file_sha256(db) == before
    assert _db_rows(db, "SELECT COUNT(*) FROM security_audit") == [(0,)]
    assert not dates_path.exists()
    assert (uploads / "orphan123.bin").exists()


def test_remove_uploads_disk_refusals(seeded, tmp_path):
    db, uploads, designs = seeded
    orphan, _, _ = _seed_rowless_files(seeded, tmp_path)
    dates_path = tmp_path / "dates.json"
    set_review_date(
        db, dates_path, category="uploads_disk",
        row_id="orphan123.bin",
        effective_created_at=OLD_DATE, retention_days=RETENTION_DAYS,
        uploads_dir=uploads, designs_dir=designs,
    )
    report = _dates_review(seeded, dates_path)
    dates = load_review_dates(dates_path)
    before = file_sha256(db)

    def _refuse_remove(**kwargs):
        with pytest.raises(QuarantineError):
            remove_row(db, report, category="uploads_disk",
                       row_id="orphan123.bin",
                       retention_days=RETENTION_DAYS, **kwargs)

    # Without --confirm.
    _refuse_remove(confirm=False, uploads_dir=uploads, review_dates=dates)
    # Mismatched retention days.
    with pytest.raises(QuarantineError):
        remove_row(db, report, category="uploads_disk",
                   row_id="orphan123.bin", retention_days=31,
                   confirm=True, uploads_dir=uploads, review_dates=dates)
    # Mismatched uploads dir.
    _refuse_remove(confirm=True, uploads_dir=tmp_path,
                   review_dates=dates)
    # The report applied dates but no dates file was given.
    _refuse_remove(confirm=True, uploads_dir=uploads)
    # The dates file was edited between review and remove.
    edited = json.loads(dates_path.read_text(encoding="utf-8"))
    edited["dates"][0]["effective_created_at"] = "2026-01-02T00:00:00+00:00"
    dates_path.write_text(json.dumps(edited), encoding="utf-8")
    _refuse_remove(confirm=True, uploads_dir=uploads,
                   review_dates=load_review_dates(dates_path))
    # Restore the reviewed date, then delete the file before
    # removal: the fresh recompute no longer lists it.
    edited["dates"][0]["effective_created_at"] = OLD_DATE
    dates_path.write_text(json.dumps(edited), encoding="utf-8")
    orphan.unlink()
    _refuse_remove(confirm=True, uploads_dir=uploads,
                   review_dates=load_review_dates(dates_path))
    # Every refusal left the database and the audit log untouched:
    # only the set-review-date audit row exists.
    assert file_sha256(db) == before
    assert _audit_actions(db) == [("legacy.quarantine.set_review_date",)]


def test_remove_uploads_disk_pre_retention_refuses(seeded, tmp_path):
    db, uploads, designs = seeded
    orphan, _, _ = _seed_rowless_files(seeded, tmp_path)
    dates_path = tmp_path / "dates.json"
    # A recent operator date: the retention period has not elapsed.
    set_review_date(
        db, dates_path, category="uploads_disk",
        row_id="orphan123.bin",
        effective_created_at=datetime.now(UTC).isoformat(),
        retention_days=RETENTION_DAYS,
        uploads_dir=uploads, designs_dir=designs,
    )
    report = _dates_review(seeded, dates_path)
    item = _items(report)[("uploads_disk", "orphan123.bin")]
    assert item["eligible"] is False
    assert item["removable"] is True
    assert item["reason"] == "retention period has not elapsed"
    with pytest.raises(QuarantineError):
        remove_row(db, report, category="uploads_disk",
                   row_id="orphan123.bin", retention_days=RETENTION_DAYS,
                   confirm=True, uploads_dir=uploads,
                   review_dates=load_review_dates(dates_path))
    assert orphan.exists()
    assert _audit_actions(db) == [("legacy.quarantine.set_review_date",)]


def test_remove_uploads_disk_symlink_rules(seeded, tmp_path):
    db, uploads, designs = seeded
    orphan, outside, link_out = _seed_rowless_files(seeded, tmp_path)
    dates_path = tmp_path / "dates.json"
    # A symlink escaping the uploads dir is listed and can take an
    # operator date, but removal refuses it: the bytes live outside.
    set_review_date(
        db, dates_path, category="uploads_disk",
        row_id="link-to-outside.bin",
        effective_created_at=OLD_DATE, retention_days=RETENTION_DAYS,
        uploads_dir=uploads, designs_dir=designs,
    )
    report = _dates_review(seeded, dates_path)
    item = _items(report)[("uploads_disk", "link-to-outside.bin")]
    assert item["eligible"] is True and item["removable"] is True
    with pytest.raises(QuarantineError):
        remove_row(db, report, category="uploads_disk",
                   row_id="link-to-outside.bin",
                   retention_days=RETENTION_DAYS,
                   confirm=True, uploads_dir=uploads,
                   review_dates=load_review_dates(dates_path))
    assert link_out.is_symlink()
    assert outside.exists()
    assert outside.read_bytes() == b"outside-bytes"
    # A symlink to a row-less file inside the uploads dir removes
    # the link itself, never the target bytes.
    link_in = uploads / "link-to-orphan.bin"
    link_in.symlink_to(orphan)
    set_review_date(
        db, dates_path, category="uploads_disk",
        row_id="link-to-orphan.bin",
        effective_created_at=OLD_DATE, retention_days=RETENTION_DAYS,
        uploads_dir=uploads, designs_dir=designs,
    )
    report = _dates_review(seeded, dates_path)
    result = remove_row(
        db, report, category="uploads_disk",
        row_id="link-to-orphan.bin", retention_days=RETENTION_DAYS,
        confirm=True, uploads_dir=uploads,
        review_dates=load_review_dates(dates_path),
    )
    assert result["disk_removed"] is True
    assert result["disk_paths"] == [str(link_in)]
    assert not link_in.exists() and not link_in.is_symlink()
    assert orphan.exists()
    assert orphan.read_bytes() == b"orphan-bytes"


def test_cli_uploads_disk_roundtrip(seeded, tmp_path, capsys):
    db, uploads, designs = seeded
    orphan, _, _ = _seed_rowless_files(seeded, tmp_path)
    dates_path = tmp_path / "dates.json"
    review_path = tmp_path / "review.json"
    assert main(["review", str(db), "--retention-days", str(RETENTION_DAYS),
                 "--uploads-dir", str(uploads), "--designs-dir", str(designs),
                 "--output", str(review_path)]) == 0
    capsys.readouterr()
    # A future date is refused on the CLI too.
    assert main(["set-review-date", str(db), "--review-dates", str(dates_path),
                 "--category", "uploads_disk",
                 "--row-id", "orphan123.bin",
                 "--effective-created-at", "2999-01-01T00:00:00+00:00",
                 "--retention-days", str(RETENTION_DAYS),
                 "--uploads-dir", str(uploads),
                 "--designs-dir", str(designs)]) == 1
    assert _db_rows(db, "SELECT COUNT(*) FROM security_audit") == [(0,)]
    assert not dates_path.exists()
    assert main(["set-review-date", str(db), "--review-dates", str(dates_path),
                 "--category", "uploads_disk",
                 "--row-id", "orphan123.bin",
                 "--effective-created-at", OLD_DATE,
                 "--retention-days", str(RETENTION_DAYS),
                 "--uploads-dir", str(uploads),
                 "--designs-dir", str(designs),
                 "--note", "operator reviewed 2026-12-04"]) == 0
    capsys.readouterr()
    dated_path = tmp_path / "dated-review.json"
    assert main(["review", str(db), "--retention-days", str(RETENTION_DAYS),
                 "--uploads-dir", str(uploads), "--designs-dir", str(designs),
                 "--review-dates", str(dates_path),
                 "--output", str(dated_path)]) == 0
    capsys.readouterr()
    # No --confirm: refused.
    assert main(["remove", str(db), "--report", str(dated_path),
                 "--retention-days", str(RETENTION_DAYS),
                 "--category", "uploads_disk",
                 "--row-id", "orphan123.bin",
                 "--uploads-dir", str(uploads),
                 "--review-dates", str(dates_path)]) == 1
    assert _db_rows(db, "SELECT COUNT(*) FROM security_audit") == [(1,)]
    assert orphan.exists()
    remove_path = tmp_path / "removed.json"
    assert main(["remove", str(db), "--report", str(dated_path),
                 "--retention-days", str(RETENTION_DAYS),
                 "--category", "uploads_disk",
                 "--row-id", "orphan123.bin",
                 "--confirm", "--uploads-dir", str(uploads),
                 "--review-dates", str(dates_path),
                 "--output", str(remove_path)]) == 0
    capsys.readouterr()
    result = json.loads(remove_path.read_text(encoding="utf-8"))
    assert result["audit_action"] == "legacy.quarantine.remove"
    assert result["removed"]["row_id"] == "orphan123.bin"
    assert result["removed"]["created_at_source"] == "operator"
    assert result["disk_removed"] is True
    assert not orphan.exists()
    assert _audit_actions(db) == [
        ("legacy.quarantine.set_review_date",),
        ("legacy.quarantine.remove",),
    ]
    # Clearing the (now pointless) entry still works on the CLI.
    assert main(["clear-review-date", str(db),
                 "--review-dates", str(dates_path),
                 "--category", "uploads_disk",
                 "--row-id", "orphan123.bin"]) == 0
    assert load_review_dates(dates_path) == {}

# ---------------------------------------------------------------------------
# Orphan design dirs: operator-set review date + row-less removal
# (2026-12-04, SG-0094/SG-0147 — the explicit reviewed extension the
# review-date batch named). The seeded fixture's "orphan-design-dir"
# is the orphan leg; extra dirs are added in-test only, so the
# exact-18 fixture is untouched. The category stays
# "design_projects" (no new category, dates-file format version 1):
# the row and orphan legs are mutually exclusive per id, and the
# set command's listed-timestamp-less guard is what keeps a date to
# the orphan leg — a row item already has a record clock.
# ---------------------------------------------------------------------------

ORPHAN_DIR = "orphan-design-dir"


def _seed_orphan_tree(designs):
    """A nested tree inside the fixture's orphan design dir."""
    (designs / ORPHAN_DIR / "index.html").write_text(
        "<html>orphan</html>", encoding="utf-8")
    (designs / ORPHAN_DIR / "assets").mkdir()
    (designs / ORPHAN_DIR / "assets" / "a.css").write_text(
        "/* orphan */", encoding="utf-8")


def test_set_review_date_for_orphan_design_dir_then_remove(seeded, tmp_path):
    db, uploads, designs = seeded
    _seed_orphan_tree(designs)
    dates_path = tmp_path / "dates.json"
    result = set_review_date(
        db, dates_path, category="design_projects",
        row_id=ORPHAN_DIR,
        effective_created_at=OLD_DATE, retention_days=RETENTION_DAYS,
        uploads_dir=uploads, designs_dir=designs,
        note="operator reviewed 2026-12-04",
    )
    assert result["audit_action"] == "legacy.quarantine.set_review_date"
    assert result["set"]["effective_created_at"] == OLD_DATE
    assert result["set"]["review_at"] == "2026-01-31T00:00:00+00:00"
    assert result["set"]["created_at_source"] == "operator"
    assert load_review_dates(dates_path) == {
        ("design_projects", ORPHAN_DIR):
            datetime(2026, 1, 1, tzinfo=UTC),
    }
    audits = _db_rows(
        db, "SELECT run_id, user_id, action, summary FROM security_audit"
    )
    assert len(audits) == 1
    assert audits[0][0] == ORPHAN_DIR
    assert audits[0][1] == "operator"
    assert audits[0][2] == "legacy.quarantine.set_review_date"
    assert OLD_DATE[:10] in audits[0][3]
    # The review now honours the date with the normal clock.
    report = _dates_review(seeded, dates_path)
    assert report["review_dates_applied"] == 1
    item = _items(report)[("design_projects", ORPHAN_DIR)]
    assert item["created_at"] == OLD_DATE
    assert item["created_at_source"] == "operator"
    assert item["review_at"] == "2026-01-31T00:00:00+00:00"
    assert item["eligible"] is True and item["removable"] is True
    assert item["reason"] is None
    assert report["summary"]["design_projects"] == {
        "listed": 2, "eligible": 2, "removable": 2}
    assert report["summary"]["total_eligible"] == 10
    assert report["summary"]["total_removable"] == 8
    assert report["summary"]["total_listed"] == 18
    # Without the dates file the same dir is still timestamp-less.
    plain = _items(_review(seeded))
    assert plain[("design_projects", ORPHAN_DIR)]["created_at"] is None
    assert plain[("design_projects", ORPHAN_DIR)]["eligible"] is False
    assert plain[("design_projects", ORPHAN_DIR)]["removable"] is False
    # Removal follows the normal path: exactly one audit row for
    # the removal, the whole tree gone, no DB-row cleanup (an
    # orphan dir has no row to delete and no id to strip from
    # messages, sources or crawls).
    result = remove_row(
        db, report, category="design_projects",
        row_id=ORPHAN_DIR, retention_days=RETENTION_DAYS,
        confirm=True, designs_dir=designs,
        review_dates=load_review_dates(dates_path),
    )
    assert result["disk_removed"] is True
    assert result["disk_paths"] == [str(designs / ORPHAN_DIR)]
    assert result["removed"]["created_at"] == OLD_DATE
    assert result["removed"]["created_at_source"] == "operator"
    assert result["messages_updated"] == 0
    assert result["notebook_sources_removed"] == 0
    assert result["crawl_pages_cleared"] == 0
    assert not (designs / ORPHAN_DIR).exists()
    # The ownerless row and its dir, and the owned row, survive.
    assert _db_rows(db, "SELECT COUNT(*) FROM design_projects "
                     "WHERE project_id='design-old-unknown'") == [(1,)]
    assert (designs / "design-old-unknown").exists()
    assert _db_rows(db, "SELECT COUNT(*) FROM design_projects "
                     "WHERE project_id='design-owned-alice'") == [(1,)]
    assert _audit_actions(db) == [
        ("legacy.quarantine.set_review_date",),
        ("legacy.quarantine.remove",),
    ]
    assert ("design_projects", ORPHAN_DIR) not in _items(
        _dates_review(seeded, dates_path))


def test_set_review_date_for_orphan_design_dir_refusals(seeded, tmp_path):
    db, uploads, designs = seeded
    dates_path = tmp_path / "dates.json"
    before = file_sha256(db)

    def _refuse(**kwargs):
        with pytest.raises(QuarantineError):
            set_review_date(
                db, dates_path, retention_days=RETENTION_DAYS,
                uploads_dir=uploads, designs_dir=designs, **kwargs)

    # An orphan dir that does not exist, and a design row that
    # already has a clock (the row leg can never take a date).
    _refuse(category="design_projects", row_id="no-such-design-dir",
            effective_created_at=OLD_DATE)
    _refuse(category="design_projects", row_id="design-old-unknown",
            effective_created_at=OLD_DATE)
    # No --designs-dir anywhere: the review was computed without
    # one, so the orphan dir is not listed at all.
    with pytest.raises(QuarantineError):
        set_review_date(
            db, dates_path, category="design_projects", row_id=ORPHAN_DIR,
            effective_created_at=OLD_DATE, retention_days=RETENTION_DAYS,
            uploads_dir=uploads, designs_dir=None)
    # A future date, and an unparseable one.
    _refuse(category="design_projects", row_id=ORPHAN_DIR,
            effective_created_at="2999-01-01T00:00:00+00:00")
    _refuse(category="design_projects", row_id=ORPHAN_DIR,
            effective_created_at="not-a-date")
    # Every refusal left the database, the audit log and the disk
    # untouched, and no dates file was created.
    assert file_sha256(db) == before
    assert _db_rows(db, "SELECT COUNT(*) FROM security_audit") == [(0,)]
    assert not dates_path.exists()
    assert (designs / ORPHAN_DIR).exists()


def test_set_review_date_for_orphan_design_dir_change_and_clear(
        seeded, tmp_path):
    db, uploads, designs = seeded
    dates_path = tmp_path / "dates.json"
    set_review_date(
        db, dates_path, category="design_projects",
        row_id=ORPHAN_DIR,
        effective_created_at=OLD_DATE, retention_days=RETENTION_DAYS,
        uploads_dir=uploads, designs_dir=designs,
    )
    # Re-setting overwrites (each set writes a new audit row, so
    # history is in the audit log).
    set_review_date(
        db, dates_path, category="design_projects",
        row_id=ORPHAN_DIR,
        effective_created_at="2025-12-01T00:00:00+00:00",
        retention_days=RETENTION_DAYS,
        uploads_dir=uploads, designs_dir=designs,
    )
    assert load_review_dates(dates_path) == {
        ("design_projects", ORPHAN_DIR):
            datetime(2025, 12, 1, tzinfo=UTC),
    }
    item = _items(_dates_review(seeded, dates_path))[
        ("design_projects", ORPHAN_DIR)]
    assert item["created_at"] == "2025-12-01T00:00:00+00:00"
    assert item["created_at_source"] == "operator"
    result = clear_review_date(db, dates_path, category="design_projects",
                               row_id=ORPHAN_DIR)
    assert result["audit_action"] == "legacy.quarantine.clear_review_date"
    assert load_review_dates(dates_path) == {}
    item = _items(_dates_review(seeded, dates_path))[
        ("design_projects", ORPHAN_DIR)]
    assert item["created_at"] is None
    assert item["eligible"] is False and item["removable"] is False
    assert _audit_actions(db) == [
        ("legacy.quarantine.set_review_date",),
        ("legacy.quarantine.set_review_date",),
        ("legacy.quarantine.clear_review_date",),
    ]
    # Clearing a row with no entry is refused.
    with pytest.raises(QuarantineError):
        clear_review_date(db, dates_path, category="design_projects",
                          row_id=ORPHAN_DIR)


def test_remove_orphan_design_dir_refusals(seeded, tmp_path):
    db, uploads, designs = seeded
    dates_path = tmp_path / "dates.json"
    set_review_date(
        db, dates_path, category="design_projects",
        row_id=ORPHAN_DIR,
        effective_created_at=OLD_DATE, retention_days=RETENTION_DAYS,
        uploads_dir=uploads, designs_dir=designs,
    )
    report = _dates_review(seeded, dates_path)
    dates = load_review_dates(dates_path)
    before = file_sha256(db)

    def _refuse_remove(**kwargs):
        with pytest.raises(QuarantineError):
            remove_row(db, report, category="design_projects",
                       row_id=ORPHAN_DIR,
                       retention_days=RETENTION_DAYS, **kwargs)

    # Without --confirm.
    _refuse_remove(confirm=False, designs_dir=designs, review_dates=dates)
    # Mismatched retention days.
    with pytest.raises(QuarantineError):
        remove_row(db, report, category="design_projects",
                   row_id=ORPHAN_DIR, retention_days=31,
                   confirm=True, designs_dir=designs, review_dates=dates)
    # Mismatched --designs-dir.
    other_designs = tmp_path / "other-designs"
    other_designs.mkdir()
    _refuse_remove(confirm=True, designs_dir=other_designs,
                   review_dates=dates)
    # The report applied dates but no dates file was given.
    _refuse_remove(confirm=True, designs_dir=designs)
    # The dates file was edited between review and remove: the
    # reviewed operator date no longer matches the fresh one.
    edited = json.loads(dates_path.read_text(encoding="utf-8"))
    edited["dates"][0]["effective_created_at"] = "2026-01-02T00:00:00+00:00"
    dates_path.write_text(json.dumps(edited), encoding="utf-8")
    _refuse_remove(confirm=True, designs_dir=designs,
                   review_dates=load_review_dates(dates_path))
    # Restore the reviewed date, then delete the dir before
    # removal: the fresh recompute no longer lists it.
    edited["dates"][0]["effective_created_at"] = OLD_DATE
    dates_path.write_text(json.dumps(edited), encoding="utf-8")
    shutil.rmtree(designs / ORPHAN_DIR)
    _refuse_remove(confirm=True, designs_dir=designs,
                   review_dates=load_review_dates(dates_path))
    # Every refusal left the database and the audit log untouched:
    # only the set-review-date audit row exists.
    assert file_sha256(db) == before
    assert _audit_actions(db) == [("legacy.quarantine.set_review_date",)]


def test_remove_orphan_design_dir_pre_retention_refuses(seeded, tmp_path):
    db, uploads, designs = seeded
    dates_path = tmp_path / "dates.json"
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S+00:00")
    set_review_date(
        db, dates_path, category="design_projects",
        row_id=ORPHAN_DIR,
        effective_created_at=now, retention_days=RETENTION_DAYS,
        uploads_dir=uploads, designs_dir=designs,
    )
    report = _dates_review(seeded, dates_path)
    item = _items(report)[("design_projects", ORPHAN_DIR)]
    assert item["eligible"] is False and item["removable"] is True
    assert item["reason"] == "retention period has not elapsed"
    before = file_sha256(db)
    with pytest.raises(QuarantineError):
        remove_row(db, report, category="design_projects",
                   row_id=ORPHAN_DIR, retention_days=RETENTION_DAYS,
                   confirm=True, designs_dir=designs,
                   review_dates=load_review_dates(dates_path))
    assert file_sha256(db) == before
    assert _audit_actions(db) == [("legacy.quarantine.set_review_date",)]
    assert (designs / ORPHAN_DIR).exists()


def test_remove_orphan_design_dir_claim_race(seeded, tmp_path):
    db, uploads, designs = seeded
    dates_path = tmp_path / "dates.json"
    set_review_date(
        db, dates_path, category="design_projects",
        row_id=ORPHAN_DIR,
        effective_created_at=OLD_DATE, retention_days=RETENTION_DAYS,
        uploads_dir=uploads, designs_dir=designs,
    )
    report = _dates_review(seeded, dates_path)
    load_review_dates(dates_path)
    now = datetime.now(UTC).replace(tzinfo=None).strftime(
        "%Y-%m-%d %H:%M:%S.%f")

    def _refuse_remove():
        with pytest.raises(QuarantineError):
            remove_row(db, report, category="design_projects",
                       row_id=ORPHAN_DIR, retention_days=RETENTION_DAYS,
                       confirm=True, designs_dir=designs,
                       review_dates=load_review_dates(dates_path))

    # (a) A claim between set-date and removal: the claim creates an
    # owned row, so the fresh recompute no longer lists the id.
    conn = sqlite3.connect(str(db))
    conn.execute(
        "INSERT INTO design_projects (project_id, owner_id, created_at) "
        "VALUES (?, ?, ?)", (ORPHAN_DIR, ALICE, now))
    conn.commit()
    conn.close()
    _refuse_remove()
    assert (designs / ORPHAN_DIR).exists()
    assert _db_rows(db, "SELECT COUNT(*) FROM design_projects "
                     "WHERE project_id=? AND owner_id=?",
                    (ORPHAN_DIR, ALICE)) == [(1,)]
    # (b) An ownerless row appearing instead: the fresh recompute
    # re-lists the id as the row leg with its record clock, so the
    # operator-date-changed guard refuses within the stale report.
    conn = sqlite3.connect(str(db))
    conn.execute("DELETE FROM design_projects WHERE project_id=?",
                 (ORPHAN_DIR,))
    conn.execute(
        "INSERT INTO design_projects (project_id, owner_id, created_at) "
        "VALUES (?, NULL, ?)", (ORPHAN_DIR, "2025-12-01 00:00:00.000000"))
    conn.commit()
    conn.close()
    _refuse_remove()
    assert (designs / ORPHAN_DIR).exists()
    assert _db_rows(db, "SELECT COUNT(*) FROM design_projects "
                     "WHERE project_id=?", (ORPHAN_DIR,)) == [(1,)]
    # (c) On re-review the row leg governs (record clock, not the
    # operator date): the same removal now deletes the row and the
    # dir together.
    fresh = _dates_review(seeded, dates_path)
    item = _items(fresh)[("design_projects", ORPHAN_DIR)]
    assert item["created_at"] == "2025-12-01T00:00:00+00:00"
    assert item["created_at_source"] == "record"
    assert item["eligible"] is True and item["removable"] is True
    result = remove_row(
        db, fresh, category="design_projects",
        row_id=ORPHAN_DIR, retention_days=RETENTION_DAYS,
        confirm=True, designs_dir=designs,
        review_dates=load_review_dates(dates_path),
    )
    assert result["disk_removed"] is True
    assert result["disk_paths"] == [str(designs / ORPHAN_DIR)]
    assert result["removed"]["created_at_source"] == "record"
    assert not (designs / ORPHAN_DIR).exists()
    assert _db_rows(db, "SELECT COUNT(*) FROM design_projects "
                     "WHERE project_id=?", (ORPHAN_DIR,)) == [(0,)]
    # Only the set and the (eventual) remove audit rows exist: both
    # refused attempts wrote nothing.
    assert _audit_actions(db) == [
        ("legacy.quarantine.set_review_date",),
        ("legacy.quarantine.remove",),
    ]


def test_remove_orphan_design_dir_target_refusals(seeded, tmp_path):
    db, uploads, designs = seeded
    dates_path = tmp_path / "dates.json"

    # (a) A dir name failing the design id pattern: it is listed
    # and can take a date, but removal refuses it.
    bad = designs / "bad id!"
    bad.mkdir()
    (bad / "index.html").write_text("<html>bad</html>", encoding="utf-8")
    set_review_date(
        db, dates_path, category="design_projects",
        row_id="bad id!",
        effective_created_at=OLD_DATE, retention_days=RETENTION_DAYS,
        uploads_dir=uploads, designs_dir=designs,
    )
    report = _dates_review(seeded, dates_path)
    assert _items(report)[("design_projects", "bad id!")]["eligible"] is True
    with pytest.raises(QuarantineError):
        remove_row(db, report, category="design_projects",
                   row_id="bad id!", retention_days=RETENTION_DAYS,
                   confirm=True, designs_dir=designs,
                   review_dates=load_review_dates(dates_path))
    assert (bad / "index.html").exists()

    # (b) A symlink to a sibling dir: listed (is_dir follows the
    # link) and flagged in its detail, but removal refuses it —
    # the sibling's tree must never be deleted through the link.
    target = designs / "orphan-target"
    target.mkdir()
    (target / "keep.txt").write_text("keep", encoding="utf-8")
    (designs / "orphan-symlink").symlink_to(target, target_is_directory=True)
    plain = _items(_review(seeded))
    assert "symlink to" in plain[("design_projects", "orphan-symlink")]["detail"]
    assert plain[("design_projects", "orphan-symlink")]["removable"] is False
    set_review_date(
        db, dates_path, category="design_projects",
        row_id="orphan-symlink",
        effective_created_at=OLD_DATE, retention_days=RETENTION_DAYS,
        uploads_dir=uploads, designs_dir=designs,
    )
    report = _dates_review(seeded, dates_path)
    with pytest.raises(QuarantineError):
        remove_row(db, report, category="design_projects",
                   row_id="orphan-symlink", retention_days=RETENTION_DAYS,
                   confirm=True, designs_dir=designs,
                   review_dates=load_review_dates(dates_path))
    assert (target / "keep.txt").exists()
    assert (designs / "orphan-symlink").is_symlink()

    # (c) The shared target helper: a valid id resolves inside the
    # designs dir; a root id is refused by the pattern guard, which
    # precedes the designs-root check — the root check itself is
    # defense-in-depth, unreachable through remove_row, since any
    # id reaching it already resolved inside the designs dir.
    from backend.legacy_quarantine import _resolve_design_target
    assert _resolve_design_target(designs, ORPHAN_DIR) == designs / ORPHAN_DIR
    with pytest.raises(QuarantineError):
        _resolve_design_target(designs, ".")
    # Only the two set audit rows exist: every refusal wrote nothing.
    assert _audit_actions(db) == [
        ("legacy.quarantine.set_review_date",),
        ("legacy.quarantine.set_review_date",),
    ]


def test_remove_design_row_symlink_dir_refused(seeded, tmp_path):
    # Regression for the row-leg symlink hole found by probe
    # (/tmp/probe_design_symlink.py, 2026-12-04): the old check ran
    # on the resolved target, so a symlinked row dir deleted its
    # target's tree. The unresolved-path check refuses it now.
    db, uploads, designs = seeded
    victim = designs / "victim-dir"
    victim.mkdir()
    (victim / "keep.txt").write_text("keep", encoding="utf-8")
    shutil.rmtree(designs / "design-old-unknown")
    (designs / "design-old-unknown").symlink_to(victim,
                                                target_is_directory=True)
    report = _review(seeded)
    assert _items(report)[("design_projects", "design-old-unknown")][
        "eligible"] is True
    before = file_sha256(db)
    with pytest.raises(QuarantineError):
        remove_row(db, report, category="design_projects",
                   row_id="design-old-unknown", retention_days=RETENTION_DAYS,
                   confirm=True, designs_dir=designs)
    assert file_sha256(db) == before
    assert _db_rows(db, "SELECT COUNT(*) FROM security_audit") == [(0,)]
    assert (victim / "keep.txt").exists()
    assert (designs / "design-old-unknown").is_symlink()
    assert _db_rows(db, "SELECT COUNT(*) FROM design_projects "
                     "WHERE project_id='design-old-unknown'") == [(1,)]


def test_cli_orphan_design_dir_roundtrip(seeded, tmp_path, capsys):
    db, uploads, designs = seeded
    dates_path = tmp_path / "dates.json"
    review_path = tmp_path / "review.json"
    assert main(["review", str(db), "--retention-days", str(RETENTION_DAYS),
                 "--uploads-dir", str(uploads), "--designs-dir", str(designs),
                 "--output", str(review_path)]) == 0
    capsys.readouterr()
    # A future date is refused on the CLI too.
    assert main(["set-review-date", str(db), "--review-dates", str(dates_path),
                 "--category", "design_projects",
                 "--row-id", ORPHAN_DIR,
                 "--effective-created-at", "2999-01-01T00:00:00+00:00",
                 "--retention-days", str(RETENTION_DAYS),
                 "--uploads-dir", str(uploads),
                 "--designs-dir", str(designs)]) == 1
    assert _db_rows(db, "SELECT COUNT(*) FROM security_audit") == [(0,)]
    assert not dates_path.exists()
    assert main(["set-review-date", str(db), "--review-dates", str(dates_path),
                 "--category", "design_projects",
                 "--row-id", ORPHAN_DIR,
                 "--effective-created-at", OLD_DATE,
                 "--retention-days", str(RETENTION_DAYS),
                 "--uploads-dir", str(uploads),
                 "--designs-dir", str(designs),
                 "--note", "operator reviewed 2026-12-04"]) == 0
    capsys.readouterr()
    dated_path = tmp_path / "dated-review.json"
    assert main(["review", str(db), "--retention-days", str(RETENTION_DAYS),
                 "--uploads-dir", str(uploads), "--designs-dir", str(designs),
                 "--review-dates", str(dates_path),
                 "--output", str(dated_path)]) == 0
    capsys.readouterr()
    # No --confirm: refused.
    assert main(["remove", str(db), "--report", str(dated_path),
                 "--retention-days", str(RETENTION_DAYS),
                 "--category", "design_projects",
                 "--row-id", ORPHAN_DIR,
                 "--designs-dir", str(designs),
                 "--review-dates", str(dates_path)]) == 1
    assert _db_rows(db, "SELECT COUNT(*) FROM security_audit") == [(1,)]
    assert (designs / ORPHAN_DIR).exists()
    remove_path = tmp_path / "removed.json"
    assert main(["remove", str(db), "--report", str(dated_path),
                 "--retention-days", str(RETENTION_DAYS),
                 "--category", "design_projects",
                 "--row-id", ORPHAN_DIR,
                 "--confirm", "--designs-dir", str(designs),
                 "--review-dates", str(dates_path),
                 "--output", str(remove_path)]) == 0
    capsys.readouterr()
    result = json.loads(remove_path.read_text(encoding="utf-8"))
    assert result["audit_action"] == "legacy.quarantine.remove"
    assert result["removed"]["row_id"] == ORPHAN_DIR
    assert result["removed"]["created_at_source"] == "operator"
    assert result["disk_removed"] is True
    assert not (designs / ORPHAN_DIR).exists()
    assert _audit_actions(db) == [
        ("legacy.quarantine.set_review_date",),
        ("legacy.quarantine.remove",),
    ]
    # Clearing the (now pointless) entry still works on the CLI.
    assert main(["clear-review-date", str(db),
                 "--review-dates", str(dates_path),
                 "--category", "design_projects",
                 "--row-id", ORPHAN_DIR]) == 0
    assert load_review_dates(dates_path) == {}
