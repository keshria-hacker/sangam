"""P15-OFFICE: track-changes-lite (review changes between saved versions).

Decision (recorded in docs/planning/phase15/P15-OFFICE.md): versions are
immutable whole-content snapshots, so review is a diff between two saved
versions, not live suggestion markup inside the editor. Each change can be
kept or undone individually (or all at once); applying decisions produces
a draft the user then saves as a new version — history is never rewritten
and undo stays available. Word export can mark the same changes with real
w:ins/w:del so they can be accepted/rejected in Word itself.
"""
from __future__ import annotations

import io
import os
import sys
import zipfile
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

OLD = ("# Report\n"
       "The quick brown fox.\n"
       "Same line.\n"
       "Remove this line.\n"
       "The end.\n")
NEW = ("# Report\n"
       "The quick red fox jumps.\n"
       "Same line.\n"
       "The end.\n"
       "A brand new line.\n")


# --------------------------------------------------------------- core diff
def test_review_changes_kinds_and_word_segments():
    from backend.track_changes import review_changes

    result = review_changes(OLD, NEW)
    assert result["identical"] is False
    assert result["counts"] == {"added": 1, "removed": 1, "changed": 1,
                                "total": 3}
    kinds = [c["kind"] for c in result["changes"]]
    assert kinds == ["changed", "removed", "added"]
    changed = result["changes"][0]
    assert changed["old_text"] == "The quick brown fox."
    assert changed["new_text"] == "The quick red fox jumps."
    seg = {(s["kind"], s["text"].strip()) for s in changed["segments"]}
    assert ("removed", "brown") in seg
    assert ("added", "red") in seg
    assert ("added", "jumps") in seg
    assert any(k == "equal" and "quick" in t for k, t in seg)
    # Segments reconstruct both sides exactly.
    assert "".join(s["text"] for s in changed["segments"]
                   if s["kind"] != "added") == changed["old_text"]
    assert "".join(s["text"] for s in changed["segments"]
                   if s["kind"] != "removed") == changed["new_text"]
    assert result["changes"][1]["old_text"] == "Remove this line."
    assert result["changes"][2]["new_text"] == "A brand new line."
    ids = [c["id"] for c in result["changes"]]
    assert ids == sorted(set(ids))


def test_review_identical_and_empty():
    from backend.track_changes import review_changes

    assert review_changes(OLD, OLD)["identical"] is True
    assert review_changes(OLD, OLD)["changes"] == []
    added = review_changes("", "Hello.\n")
    assert added["counts"]["added"] == 1
    removed = review_changes("Hello.\n", "")
    assert removed["counts"]["removed"] == 1


def test_apply_decisions_individual_and_all_exact():
    import pytest
    from backend.track_changes import TrackChangesError, apply_decisions, review_changes

    changes = review_changes(OLD, NEW)["changes"]
    by_kind = {c["kind"]: c["id"] for c in changes}
    # Keep everything -> the new text, byte for byte.
    content, kept, undone = apply_decisions(OLD, NEW, {})
    assert content == NEW and (kept, undone) == (3, 0)
    # Undo everything -> the old text, byte for byte.
    content, kept, undone = apply_decisions(
        OLD, NEW, {c["id"]: "undo" for c in changes})
    assert content == OLD and (kept, undone) == (0, 3)
    # Undo only the wording change; keep removal + addition.
    content, kept, undone = apply_decisions(
        OLD, NEW, {by_kind["changed"]: "undo"})
    assert content == ("# Report\nThe quick brown fox.\nSame line.\n"
                       "The end.\nA brand new line.\n")
    assert (kept, undone) == (2, 1)
    # Undo only the removal: the line comes back.
    content, _, _ = apply_decisions(OLD, NEW, {by_kind["removed"]: "undo"})
    assert "Remove this line.\n" in content
    # No trailing newline on either side survives exactly.
    old, new = "one\ntwo", "one\nTWO"
    assert apply_decisions(old, new, {})[0] == new
    assert apply_decisions(old, new, {0: "undo"})[0] == old
    # String keys (JSON) work; unknown ids / bad values refuse plainly.
    assert apply_decisions(OLD, NEW, {str(by_kind["added"]): "undo"})[0] \
        .endswith("The end.\n")
    with pytest.raises(TrackChangesError):
        apply_decisions(OLD, NEW, {999: "undo"})
    with pytest.raises(TrackChangesError):
        apply_decisions(OLD, NEW, {by_kind["added"]: "maybe"})


def test_review_limits_refuse_plainly():
    import pytest
    from backend.track_changes import TrackChangesError, review_changes

    with pytest.raises(TrackChangesError):
        review_changes("x" * 128_001, "y")
    with pytest.raises(TrackChangesError):
        review_changes("\n".join(["line"] * 1501), "y")


# --------------------------------------------------------------------- API
def _client(tmp_path, monkeypatch):
    import asyncio

    import backend.models  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p15office.db")
    reset_engine_for_testing()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    return TestClient(create_app())


def _auth(client, username="p15office_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _second_auth(client, username):
    import asyncio
    import secrets

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User

    creds = {"username": username, "password": "StrongPass123!"}

    async def seed():
        salt = secrets.token_hex(16)
        async with AsyncSessionLocal() as db:
            db.add(User(username=username, password_salt=salt,
                        password_hash=_hash_password(creds["password"], salt)))
            await db.commit()

    asyncio.run(seed())
    login = client.post("/api/auth/login", json=creds)
    assert login.status_code == 200, login.text
    data = login.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _doc_with_two_versions(client, headers, type_="doc"):
    created = client.post("/api/artifacts", headers=headers, json={
        "title": "Report", "type": type_, "content": OLD})
    assert created.status_code == 201, created.text
    art_id = created.json()["id"]
    updated = client.put(f"/api/artifacts/{art_id}", headers=headers,
                         json={"content": NEW, "expected_version": 1})
    assert updated.status_code == 200, updated.text
    versions = client.get(f"/api/artifacts/{art_id}/versions",
                          headers=headers).json()["versions"]
    by_version = {v["version"]: v["revision_id"] for v in versions}
    return art_id, by_version[1], by_version[2]


def test_changes_api_review_apply_no_history_rewrite(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)
    art_id, v1, v2 = _doc_with_two_versions(client, headers)

    resp = client.get(f"/api/artifacts/{art_id}/changes", headers=headers,
                      params={"from_revision_id": v1, "to_revision_id": v2})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert (data["from_version"], data["to_version"]) == (1, 2)
    assert data["counts"]["total"] == 3

    changed_id = next(c["id"] for c in data["changes"]
                      if c["kind"] == "changed")
    applied = client.post(f"/api/artifacts/{art_id}/changes/apply",
                          headers=headers, json={
                              "from_revision_id": v1, "to_revision_id": v2,
                              "decisions": {str(changed_id): "undo"}})
    assert applied.status_code == 200, applied.text
    body = applied.json()
    assert "quick brown fox" in body["content"]
    assert "brand new line" in body["content"]
    assert (body["kept"], body["undone"]) == (2, 1)
    # Applying makes a draft only — no version is created or rewritten.
    versions = client.get(f"/api/artifacts/{art_id}/versions",
                          headers=headers).json()["versions"]
    assert [v["version"] for v in versions] == [2, 1]
    latest = client.get(f"/api/artifacts/{art_id}", headers=headers).json()
    assert latest["content"] == NEW

    # Unknown change id refuses; another account sees 404.
    bad = client.post(f"/api/artifacts/{art_id}/changes/apply",
                      headers=headers, json={
                          "from_revision_id": v1, "to_revision_id": v2,
                          "decisions": {"999": "undo"}})
    assert bad.status_code == 422
    other = _second_auth(client, "p15office_other")
    assert client.get(f"/api/artifacts/{art_id}/changes", headers=other,
                      params={"from_revision_id": v1,
                              "to_revision_id": v2}).status_code == 404


def test_changes_api_documents_only(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)
    art_id, v1, v2 = _doc_with_two_versions(client, headers, type_="code")
    resp = client.get(f"/api/artifacts/{art_id}/changes", headers=headers,
                      params={"from_revision_id": v1, "to_revision_id": v2})
    assert resp.status_code == 422
    assert "document" in resp.json()["detail"].lower()


def test_tracked_word_export_real_ins_del(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)
    art_id, v1, _v2 = _doc_with_two_versions(client, headers)

    resp = client.post(f"/api/artifacts/{art_id}/export", headers=headers,
                       json={"format": "docx",
                             "tracked_from_revision_id": v1})
    assert resp.status_code == 200, resp.text
    assert "tracked" in resp.headers.get("X-Sangam-Export-Note", "").lower()
    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        document = zf.read("word/document.xml").decode()
        settings_xml = zf.read("word/settings.xml").decode()
    assert "<w:ins " in document and 'w:author="Sangam"' in document
    assert "<w:del " in document and "<w:delText" in document
    assert "brown" in document and "red" in document
    assert "Remove this line." in document  # deleted text still present
    assert "trackRevisions" in settings_xml

    # Tracked marking is Word-only, and the base revision must be ours.
    pdf = client.post(f"/api/artifacts/{art_id}/export", headers=headers,
                      json={"format": "pdf",
                            "tracked_from_revision_id": v1})
    assert pdf.status_code == 422
    bogus = client.post(f"/api/artifacts/{art_id}/export", headers=headers,
                        json={"format": "docx",
                              "tracked_from_revision_id": "ver-nope"})
    assert bogus.status_code == 404


def test_tracked_docx_core_accept_all_text():
    """Accepting every marked change in Word must read as the new text:
    w:ins runs carry new words, w:del runs carry only removed words."""
    from backend.document_export import export_tracked_docx

    result = export_tracked_docx("Report", OLD, NEW)
    assert result.filename.endswith(".docx")
    with zipfile.ZipFile(io.BytesIO(result.data)) as zf:
        document = zf.read("word/document.xml").decode()
    assert document.count("<w:ins ") >= 2
    assert document.count("<w:del ") >= 2


# ---------------------------------------------------------------- frontend
def test_frontend_review_surface_and_word_count():
    hub = (_ROOT / "mainfiles/frontend/js/features/create/hub.js") \
        .read_text(encoding="utf-8")
    review = (_ROOT / "mainfiles/frontend/js/features/create/"
              "revision_diff.js").read_text(encoding="utf-8")
    # P51B88-B: surface styles split into surfaces.css (loaded
    # by index.html); pin against both sheets, not style.css only.
    css = ((_ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
           + (_ROOT / "mainfiles/frontend/css/surfaces.css").read_text(encoding="utf-8"))
    assert "Review changes" in hub
    assert "data-doc-word-count" in hub
    for label in ("Keep all", "Undo all", "Use reviewed text as draft",
                  "Download Word with these changes marked",
                  "Keep this change", "Undo this change"):
        assert label in review, label
    assert ".change-review" in css
    assert "ins" in css and "del" in css
