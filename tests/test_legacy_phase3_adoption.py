"""Legacy migration Phase 3: inferable auto-adoption, dry-run first.

SG-0094 / SG-0147, ``docs/planning/LEGACY_OWNERSHIP_MIGRATION_PLAN.md``
Phase 3. Proves, against a seeded fixture database, that the
operator CLI in ``mainfiles/backend/legacy_adoption.py``:

* dry-runs read-only (SHA-256 non-mutation proof, module and CLI)
  and lists exactly the inferable rows with the correct inferred
  owner and inference chain — including the two places adoption is
  stricter than the inventory counts (a file linked to projects of
  two owners, and a blob whose referencing chats disagree or
  already have a direct owner, are excluded, never adopted);
* adoption is a separate explicit action (refused without
  ``--confirm`` and without a matching dry-run report), sets
  ``owner_id`` only for the listed rows in one transaction with
  the audit record written first (pre-adoption NULL owner +
  inference chain in ``security_audit``, action
  ``legacy.adoption``), and never touches unknown rows;
* rollback (``UPDATE ... SET owner_id = NULL`` for exactly the
  adopted rows, audit-first) restores the pre-adoption state,
  and leaves alone any row whose owner changed after adoption.

SAFETY: same pattern as test_legacy_ownership_inventory.py —
per-test tmp_path SQLite file, hard guard against the production
DB, TEST_MODE=1 before backend imports. Adoption runs only
against the fixture DB; no production data exists in this clone.
"""
import asyncio
import json
import os
import sqlite3
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.legacy_adoption import (  # noqa: E402
    AdoptionError,
    adopt_database,
    compute_dry_run,
    file_sha256,
    main,
    rollback_database,
)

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
    """Seed the deterministic fixture. Returns the db path."""
    import backend.security_guardrails  # noqa: F401 — registers security_audit table
    from backend.database import AsyncSessionLocal, Base, get_engine
    from backend.models import (
        Chat,
        ChatGeneratedMedia,
        ChatGeneratedMediaOwnership,
        ChatMediaReference,
        Message,
        Project,
        ProjectFile,
        UploadedFile,
        User,
    )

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
                Chat(id="chat00000001", owner_id=None, project_id="proj00000001",
                     title="Alice project chat"),
                Chat(id="chat00000002", owner_id=None, project_id="proj00000002",
                     title="Bob project chat"),
                Chat(id="chat00000003", owner_id=None, title="Ownerless chat"),
                Chat(id="chat00000004", owner_id=ALICE, title="Alice owned chat"),
            ])
            await s.commit()
            s.add_all([
                UploadedFile(id="ufprojAlice0", owner_id=None, filename="a.bin",
                             stored_path="a.bin", extension=".bin", size_bytes=1),
                UploadedFile(id="ufprojBob000", owner_id=None, filename="b.bin",
                             stored_path="b.bin", extension=".bin", size_bytes=1),
                UploadedFile(id="ufambiguous0", owner_id=None, filename="c.bin",
                             stored_path="c.bin", extension=".bin", size_bytes=1),
                UploadedFile(id="ufunknown000", owner_id=None, filename="d.bin",
                             stored_path="d.bin", extension=".bin", size_bytes=1),
                UploadedFile(id="ufownedAlice", owner_id=ALICE, filename="e.bin",
                             stored_path="e.bin", extension=".bin", size_bytes=1),
            ])
            await s.commit()
            s.add_all([
                ProjectFile(project_id="proj00000001", file_id="ufprojAlice0"),
                ProjectFile(project_id="proj00000002", file_id="ufprojBob000"),
                ProjectFile(project_id="proj00000001", file_id="ufambiguous0"),
                ProjectFile(project_id="proj00000002", file_id="ufambiguous0"),
            ])
            await s.commit()
            s.add_all([
                Message(id="msg000000001", chat_id="chat00000001", role="user",
                        content="hi", file_ids="ufprojAlice0"),
                Message(id="msg000000002", chat_id="chat00000002", role="user",
                        content="hi"),
                Message(id="msg000000003", chat_id="chat00000003", role="user",
                        content="hi"),
                Message(id="msg000000004", chat_id="chat00000004", role="user",
                        content="hi"),
            ])
            await s.commit()
            s.add_all([
                ChatGeneratedMedia(id="gmprojAlice01", kind="image", filename="a.png",
                                   mime_type="image/png", content=b"png-a"),
                ChatGeneratedMedia(id="gmambig00001", kind="image", filename="b.png",
                                   mime_type="image/png", content=b"png-b"),
                ChatGeneratedMedia(id="gmorphan0001", kind="image", filename="c.png",
                                   mime_type="image/png", content=b"png-c"),
                ChatGeneratedMedia(id="gmunref00001", kind="image", filename="d.png",
                                   mime_type="image/png", content=b"png-d"),
                ChatGeneratedMedia(id="gmknown00001", kind="image", filename="e.png",
                                   mime_type="image/png", content=b"png-e"),
                ChatGeneratedMedia(id="gmmixed00001", kind="image", filename="f.png",
                                   mime_type="image/png", content=b"png-f"),
                ChatGeneratedMedia(id="gmclaimed001", kind="image", filename="g.png",
                                   mime_type="image/png", content=b"png-g"),
            ])
            await s.commit()
            s.add_all([
                # Adoptable: referenced only by Alice's project chat.
                ChatMediaReference(message_id="msg000000001", media_id="gmprojAlice01"),
                # Ambiguous: referenced by Alice's and Bob's project chats.
                ChatMediaReference(message_id="msg000000001", media_id="gmambig00001"),
                ChatMediaReference(message_id="msg000000002", media_id="gmambig00001"),
                # Ownerless referencing chat only.
                ChatMediaReference(message_id="msg000000003", media_id="gmorphan0001"),
                # Already effectively owned: referenced only by Alice's owned chat.
                ChatMediaReference(message_id="msg000000004", media_id="gmknown00001"),
                # Mixed direct + project, both effectively Alice — still
                # inventory-known, not inferable: excluded, never adopted.
                ChatMediaReference(message_id="msg000000004", media_id="gmmixed00001"),
                ChatMediaReference(message_id="msg000000001", media_id="gmmixed00001"),
                # Already claimed (ownership row exists).
                ChatMediaReference(message_id="msg000000001", media_id="gmclaimed001"),
                ChatGeneratedMediaOwnership(media_id="gmclaimed001", owner_id=ALICE),
            ])
            await s.commit()
        await engine.dispose()

    asyncio.run(_run())
    return db


@pytest.fixture
def seeded(tmp_path):
    db = _bind_test_db(tmp_path)
    _seed(tmp_path, db)
    return db


def _adoptable(report):
    return {
        (r["category"], r["row_id"]): r for r in report["adoptable"]
    }


def _excluded(report):
    return {
        (r["category"], r["row_id"]): r for r in report["excluded"]
    }


def _db_rows(db, sql, params=()):
    conn = sqlite3.connect(str(db))
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


def test_dry_run_lists_exactly_the_inferable_rows(seeded):
    report = compute_dry_run(seeded)
    assert report["dry_run"] is True
    adoptable = _adoptable(report)
    assert set(adoptable) == {
        ("uploaded_files", "ufprojAlice0"),
        ("uploaded_files", "ufprojBob000"),
        ("chats", "chat00000001"),
        ("chats", "chat00000002"),
        ("chat_generated_media", "gmprojAlice01"),
    }
    assert adoptable[("uploaded_files", "ufprojAlice0")]["inferred_owner"] == ALICE
    assert adoptable[("uploaded_files", "ufprojBob000")]["inferred_owner"] == BOB
    assert adoptable[("chats", "chat00000001")]["inferred_owner"] == ALICE
    assert adoptable[("chats", "chat00000002")]["inferred_owner"] == BOB
    assert adoptable[("chat_generated_media", "gmprojAlice01")]["inferred_owner"] == ALICE
    # Inference chains name the exact FK chain for each row.
    file_chain = adoptable[("uploaded_files", "ufprojAlice0")]["inference_chain"]
    assert file_chain == [{"via": "project_files", "project_id": "proj00000001",
                           "project_owner": ALICE}]
    assert "proj00000001" in adoptable[("uploaded_files", "ufprojAlice0")]["inference"]
    chat_chain = adoptable[("chats", "chat00000001")]["inference_chain"]
    assert chat_chain == [{"via": "project", "project_id": "proj00000001",
                           "project_owner": ALICE}]
    media_chain = adoptable[("chat_generated_media", "gmprojAlice01")]["inference_chain"]
    assert media_chain == [{"via": "chat_media_references", "chat_id": "chat00000001",
                            "effective_owner": ALICE, "owner_source": "project.user_id",
                            "project_id": "proj00000001"}]
    # Excluded legacy rows carry a reason; owned rows are not listed at all.
    excluded = _excluded(report)
    assert excluded[("uploaded_files", "ufambiguous0")]["reason"] == \
        "ambiguous_multiple_project_owners"
    assert excluded[("uploaded_files", "ufunknown000")]["reason"] == \
        "unknown_no_project_link"
    assert excluded[("chats", "chat00000003")]["reason"] == "unknown_no_project"
    assert excluded[("chat_generated_media", "gmambig00001")]["reason"] == \
        "ambiguous_multiple_owners"
    assert excluded[("chat_generated_media", "gmorphan0001")]["reason"] == \
        "ownerless_referencing_chat"
    assert excluded[("chat_generated_media", "gmunref00001")]["reason"] == "unreferenced"
    assert excluded[("chat_generated_media", "gmknown00001")]["reason"] == \
        "already_effectively_owned"
    assert excluded[("chat_generated_media", "gmmixed00001")]["reason"] == \
        "already_effectively_owned"
    assert excluded[("chat_generated_media", "gmclaimed001")]["reason"] == \
        "already_claimed"
    assert ("uploaded_files", "ufownedAlice") not in adoptable
    assert ("uploaded_files", "ufownedAlice") not in excluded
    assert report["summary"]["total_adoptable"] == 5
    assert report["summary"]["total_excluded"] == 9
    # Inheritance: adopting the two project chats adopts their messages'
    # effective ownership; adopting ufprojAlice0 adopts its attachment.
    assert report["inherits"]["messages_in_adopted_chats"] == 2
    assert report["inherits"]["attachments_referencing_adopted_files"] == 1


def test_dry_run_changes_nothing(seeded, capsys):
    db = seeded
    before = file_sha256(db)
    compute_dry_run(db)
    assert file_sha256(db) == before
    assert _db_rows(db, "SELECT COUNT(*) FROM security_audit") == [(0,)]
    # The CLI path too: it prints JSON and writes nothing to the database.
    assert main(["dry-run", str(db)]) == 0
    assert file_sha256(db) == before
    out = json.loads(capsys.readouterr().out)
    assert out["summary"]["total_adoptable"] == 5


def test_adopt_applies_only_listed_rows_with_audit_first(seeded):
    db = seeded
    report = compute_dry_run(db)
    result = adopt_database(db, report, confirm=True)
    assert [ (r["category"], r["row_id"]) for r in result["adopted"] ] == sorted(
        (r["category"], r["row_id"]) for r in report["adoptable"]
    )
    # Owners set only for the listed rows.
    assert _db_rows(db, "SELECT owner_id FROM uploaded_files WHERE id='ufprojAlice0'") == [(ALICE,)]
    assert _db_rows(db, "SELECT owner_id FROM uploaded_files WHERE id='ufprojBob000'") == [(BOB,)]
    assert _db_rows(db, "SELECT owner_id FROM chats WHERE id='chat00000001'") == [(ALICE,)]
    assert _db_rows(db, "SELECT owner_id FROM chats WHERE id='chat00000002'") == [(BOB,)]
    assert _db_rows(
        db, "SELECT owner_id FROM chat_generated_media_ownership WHERE media_id='gmprojAlice01'"
    ) == [(ALICE,)]
    # Unknown / ambiguous rows untouched.
    assert _db_rows(db, "SELECT owner_id FROM uploaded_files WHERE id='ufambiguous0'") == [(None,)]
    assert _db_rows(db, "SELECT owner_id FROM uploaded_files WHERE id='ufunknown000'") == [(None,)]
    assert _db_rows(db, "SELECT owner_id FROM chats WHERE id='chat00000003'") == [(None,)]
    assert _db_rows(
        db, "SELECT COUNT(*) FROM chat_generated_media_ownership WHERE media_id='gmambig00001'"
    ) == [(0,)]
    assert _db_rows(
        db, "SELECT COUNT(*) FROM chat_generated_media_ownership WHERE media_id='gmknown00001'"
    ) == [(0,)]
    # Blob bytes never altered.
    assert _db_rows(db, "SELECT content FROM chat_generated_media WHERE id='gmprojAlice01'") == [(b"png-a",)]
    # Audit-first: one audit row per adopted row, recording the
    # pre-adoption NULL owner and the inference chain.
    audits = _db_rows(
        db, "SELECT run_id, user_id, action, summary FROM security_audit ORDER BY run_id"
    )
    assert len(audits) == 5
    assert all(a[2] == "legacy.adoption" for a in audits)
    by_id = {a[0]: a for a in audits}
    assert by_id["ufprojAlice0"][1] == ALICE
    assert "NULL" in by_id["ufprojAlice0"][3]
    assert "proj00000001" in by_id["ufprojAlice0"][3]
    assert "chat_media_references" in by_id["gmprojAlice01"][3]
    # After adoption nothing is adoptable any more.
    assert compute_dry_run(db)["summary"]["total_adoptable"] == 0


def test_adopt_refuses_without_confirm_and_without_matching_report(seeded):
    db = seeded
    report = compute_dry_run(db)
    before = file_sha256(db)
    with pytest.raises(AdoptionError):
        adopt_database(db, report, confirm=False)
    assert file_sha256(db) == before
    # A report for a different database state (owner edited in the
    # report) is stale: adoption is refused and nothing changes.
    tampered = json.loads(json.dumps(report))
    tampered["adoptable"][0]["inferred_owner"] = BOB
    with pytest.raises(AdoptionError):
        adopt_database(db, tampered, confirm=True)
    assert file_sha256(db) == before
    # A report for a changed database (a row adopted out-of-band
    # after the dry-run) is stale too.
    conn = sqlite3.connect(str(db))
    conn.execute("UPDATE chats SET owner_id=? WHERE id='chat00000001'", (ALICE,))
    conn.commit()
    conn.close()
    with pytest.raises(AdoptionError):
        adopt_database(db, report, confirm=True)
    # The out-of-band change itself is the only change.
    assert _db_rows(db, "SELECT owner_id FROM uploaded_files WHERE id='ufprojAlice0'") == [(None,)]
    assert _db_rows(db, "SELECT COUNT(*) FROM security_audit") == [(0,)]


def test_rollback_restores_pre_adoption_state(seeded):
    db = seeded
    report = compute_dry_run(db)
    result = adopt_database(db, report, confirm=True)
    rolled = rollback_database(db, result, confirm=True)
    assert sorted((r["category"], r["row_id"]) for r in rolled["rolled_back"]) == sorted(
        (r["category"], r["row_id"]) for r in report["adoptable"]
    )
    assert rolled["skipped"] == []
    assert _db_rows(db, "SELECT owner_id FROM uploaded_files WHERE id='ufprojAlice0'") == [(None,)]
    assert _db_rows(db, "SELECT owner_id FROM chats WHERE id='chat00000001'") == [(None,)]
    assert _db_rows(
        db, "SELECT COUNT(*) FROM chat_generated_media_ownership WHERE media_id='gmprojAlice01'"
    ) == [(0,)]
    # The pre-existing claim row survives the rollback untouched.
    assert _db_rows(
        db, "SELECT owner_id FROM chat_generated_media_ownership WHERE media_id='gmclaimed001'"
    ) == [(ALICE,)]
    # Rollback audit rows recorded, one per restored row.
    assert _db_rows(
        db, "SELECT COUNT(*) FROM security_audit WHERE action='legacy.adoption.rollback'"
    ) == [(5,)]
    # A second rollback is a no-op: everything is already NULL and
    # is reported skipped, never blindly NULLed.
    again = rollback_database(db, result, confirm=True)
    assert again["rolled_back"] == []
    assert len(again["skipped"]) == 5
    # And a row whose owner changed after adoption is skipped, not NULLed.
    result2 = adopt_database(db, compute_dry_run(db), confirm=True)
    conn = sqlite3.connect(str(db))
    conn.execute("UPDATE chats SET owner_id=? WHERE id='chat00000001'", (BOB,))
    conn.commit()
    conn.close()
    third = rollback_database(db, result2, confirm=True)
    assert ("chats", "chat00000001") in {
        (r["category"], r["row_id"]) for r in third["skipped"]
    }
    assert _db_rows(db, "SELECT owner_id FROM chats WHERE id='chat00000001'") == [(BOB,)]
    assert _db_rows(db, "SELECT owner_id FROM uploaded_files WHERE id='ufprojAlice0'") == [(None,)]


def test_cli_adopt_and_rollback_roundtrip(seeded, tmp_path, capsys):
    db = seeded
    dry_path = tmp_path / "dry.json"
    assert main(["dry-run", str(db), "--output", str(dry_path)]) == 0
    capsys.readouterr()
    assert main(["adopt", str(db), "--report", str(dry_path)]) == 1  # no --confirm
    assert _db_rows(db, "SELECT COUNT(*) FROM security_audit") == [(0,)]
    adopt_path = tmp_path / "adopted.json"
    assert main(["adopt", str(db), "--report", str(dry_path),
                 "--confirm", "--output", str(adopt_path)]) == 0
    capsys.readouterr()
    assert json.loads(adopt_path.read_text(encoding="utf-8"))["audit_action"] == "legacy.adoption"
    assert _db_rows(db, "SELECT owner_id FROM chats WHERE id='chat00000001'") == [(ALICE,)]
    assert main(["rollback", str(db), "--adoption", str(adopt_path), "--confirm"]) == 0
    capsys.readouterr()
    assert _db_rows(db, "SELECT owner_id FROM chats WHERE id='chat00000001'") == [(None,)]


def test_dry_run_on_empty_database(tmp_path):
    empty = tmp_path / "empty.db"
    sqlite3.connect(str(empty)).close()
    report = compute_dry_run(empty)
    assert report["adoptable"] == []
    assert report["excluded"] == []
    assert report["summary"]["total_adoptable"] == 0
    result = adopt_database(empty, report, confirm=True)
    assert result["adopted"] == []
    assert _db_rows(empty, "SELECT COUNT(*) FROM security_audit") == [(0,)]

    with pytest.raises(FileNotFoundError):
        compute_dry_run(tmp_path / "no-such.db")


def test_live_db_path_is_refused(tmp_path):
    live = tmp_path / "history" / "sangam.db"
    live.parent.mkdir()
    sqlite3.connect(str(live)).close()
    with pytest.raises(AdoptionError):
        compute_dry_run(live)
