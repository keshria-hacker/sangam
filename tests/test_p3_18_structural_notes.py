"""Phase 3 batch P3-18 — structural retrieval + link-preserving note ops
+ guarded writes (reference #33 iwe, ADAPT).

Non-vacuity throughout:
* structural retrieval: the structurally-added parent/backlink content
  is present AND labelled ``origin: "structural"`` when the flag is on,
  and absent when it is off (the same query returns only direct
  entries) — the neighbour text asserted is a unique marker string,
  so a vacuous pass is impossible;
* rename: every backlink is actually rewritten in stored content (the
  linking note is re-fetched and its text asserted), and a dangling
  case-variant reference is reported, not silently left;
* extract: the new note holds the section body and the source keeps a
  [[NewTitle]] link; preview writes nothing;
* guarded write: exceeding the touch budget aborts with 409 and the
  note is re-fetched to prove nothing was written; an exact declared
  set succeeds and the content lands.
"""
from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import backend.api_routes.notebooks_routes  # noqa: E402,F401 — registers tables
from backend.config import settings  # noqa: E402
from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.main import create_app  # noqa: E402
from backend.note_graph import (  # noqa: E402
    check_touch_budget,
    count_content_blocks,
    find_unrewritten_references,
    structural_expand_labelled,
)
from fastapi.testclient import TestClient  # noqa: E402


def _api_client(tmp_path, monkeypatch):
    os.environ["CHROMA_DB_PATH"] = str(tmp_path / "chroma")
    import backend.rag as rag_mod
    importlib.reload(rag_mod)
    rag_mod._client = None
    rag_mod._collection = None
    from backend import memory as memory_mod
    memory_mod.reset_memory_for_testing()
    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/test.db")
    reset_engine_for_testing()

    import asyncio

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


@pytest.fixture
def client(tmp_path, monkeypatch):
    return _api_client(tmp_path, monkeypatch)


def _auth_headers(client):
    creds = {"username": "p318_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _make_notebook(client, h, name="P3-18 notes"):
    r = client.post("/api/notebooks", json={"name": name}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _add_note(client, h, nb, title, content):
    r = client.post(f"/api/notebooks/{nb}/notes",
                    json={"title": title, "content": content}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def _get_note(client, h, nb, note_id):
    r = client.get(f"/api/notebooks/{nb}/notes/{note_id}", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


# ------------------------------------------------------- pure: structural
def test_structural_expand_labels_child_backlink_related_and_caps():
    notes = {
        "seed": {"id": "seed", "title": "Seed", "content": "seed body"},
        "kid": {"id": "kid", "title": "Kid", "content": "kid marker-KID"},
        "back": {"id": "back", "title": "Back", "content": "back marker-BACK"},
        "grand": {"id": "grand", "title": "Grand",
                  "content": "grand marker-GRAND"},
        "far": {"id": "far", "title": "Far", "content": "far marker-FAR"},
    }
    rows = [
        {"source_note_id": "seed", "target_note_id": "kid"},   # child
        {"source_note_id": "back", "target_note_id": "seed"},  # backlink
        {"source_note_id": "kid", "target_note_id": "grand"},  # depth 2
        {"source_note_id": "grand", "target_note_id": "far"},  # depth 3: out
    ]
    out = structural_expand_labelled(notes, rows, seeds=["seed"], depth=2)
    by_id = {d["note_id"]: d for d in out["documents"]}
    assert by_id["seed"]["relation"] == "seed"
    assert by_id["kid"]["relation"] == "child"
    assert by_id["kid"]["seed_note_id"] == "seed"
    assert by_id["back"]["relation"] == "backlink"
    assert by_id["grand"]["relation"] == "related"
    assert by_id["grand"]["depth"] == 2
    assert "far" not in by_id, "depth cap must exclude depth-3 notes"
    assert out["structural_count"] == 3


def test_structural_expand_both_ways_is_backlink_and_max_notes_caps():
    notes = {f"n{i}": {"id": f"n{i}", "title": f"N{i}", "content": f"body {i}"}
             for i in range(6)}
    notes["seed"] = {"id": "seed", "title": "Seed", "content": "seed"}
    rows = [{"source_note_id": "seed", "target_note_id": "n0"},
            {"source_note_id": "n0", "target_note_id": "seed"}]
    rows += [{"source_note_id": "seed", "target_note_id": f"n{i}"}
             for i in range(1, 6)]
    out = structural_expand_labelled(notes, rows, seeds=["seed"], max_notes=2)
    by_id = {d["note_id"]: d for d in out["documents"]}
    assert by_id["n0"]["relation"] == "backlink", \
        "first discovery (backlinks first) wins for a two-way link"
    assert out["structural_count"] == 2, "max_notes caps graph-added notes"


def test_structural_expand_token_budget_trims_periphery_not_seeds():
    big = "x" * 8000  # ~2000 tokens
    notes = {
        "seed": {"id": "seed", "title": "Seed", "content": "seed"},
        "big": {"id": "big", "title": "Big", "content": big},
        "small": {"id": "small", "title": "Small", "content": "small"},
    }
    rows = [{"source_note_id": "seed", "target_note_id": "big"},
            {"source_note_id": "seed", "target_note_id": "small"}]
    out = structural_expand_labelled(notes, rows, seeds=["seed"],
                                     max_tokens=100)
    by_id = {d["note_id"]: d for d in out["documents"]}
    assert "seed" in by_id, "seeds are never trimmed"
    assert out["trimmed"] is True
    assert out["total_tokens"] <= 100 or len(out["documents"]) == 1


# ------------------------------------------------------- pure: guarded writes
def test_check_touch_budget_exact_match_semantics():
    ok = check_touch_budget(["a", "b"], {"a", "b"}, 2, 1, 5)
    assert ok["ok"] is True
    assert check_touch_budget(["a"], {"a", "b"}, 5, 1, 5)["ok"] is False
    assert check_touch_budget(["a", "b"], {"a", "b"}, 5, 1, 5)["unexpected"] == []
    missing = check_touch_budget(["a", "b", "c"], {"a", "b"}, 5, 1, 5)
    assert missing["ok"] is False and missing["missing"] == ["c"]
    assert check_touch_budget(["a"], {"a"}, 1, 6, 5)["over_blocks"] is True
    assert check_touch_budget(["a", "b"], {"a", "b"}, 1, 1, 5)["over_documents"] is True


def test_count_content_blocks_counts_paragraphs():
    assert count_content_blocks(None) == 0
    assert count_content_blocks("") == 0
    assert count_content_blocks("one para") == 1
    assert count_content_blocks("first\n\nsecond\n\n\nthird") == 3
    assert count_content_blocks("first\nsecond") == 1, \
        "a single line break does not split a paragraph"


def test_find_unrewritten_references_reports_case_variants_only():
    notes = [
        {"id": "a", "title": "A", "content": "see [[Alpha]] and [[alpha]]"},
        {"id": "b", "title": "B", "content": "[link](ALPHA.md) and [x](Alpha)"},
    ]
    dangling = find_unrewritten_references(notes, "Alpha")
    raws = sorted(d["raw"] for d in dangling)
    assert raws == ["[[alpha]]", "[link](ALPHA.md)"], raws
    assert {d["note_id"] for d in dangling} == {"a", "b"}


# ------------------------------------------------------- API: structural retrieve
def test_retrieve_structural_off_has_no_structural_entries(client):
    with client:
        h = _auth_headers(client)
        nb = _make_notebook(client, h)
        _add_note(client, h, nb, "Alpha", "alpha zebrafish topic")
        _add_note(client, h, nb, "Beta", "beta marker-BETA links [[Alpha]]")
        _add_note(client, h, nb, "Gamma",
                  "gamma marker-GAMMA links [[Beta]]")
        r = client.get(f"/api/notebooks/{nb}/retrieve?q=zebrafish", headers=h)
        assert r.status_code == 200, r.text
        entries = r.json()["context"]
        assert entries, "direct entries must exist for the query notebook"
        assert not [e for e in entries if e.get("origin") == "structural"], \
            "structural entries must be absent when the flag is off"
        assert all(e.get("origin") == "direct" for e in entries)


def test_retrieve_structural_on_adds_labelled_parent_backlink(client):
    with client:
        h = _auth_headers(client)
        nb = _make_notebook(client, h)
        seed = _add_note(client, h, nb, "Alpha", "alpha zebrafish topic")
        beta = _add_note(client, h, nb, "Beta",
                         "beta marker-BETA links [[Alpha]]")
        gamma = _add_note(client, h, nb, "Gamma",
                          "gamma marker-GAMMA links [[Beta]]")
        r = client.get(
            f"/api/notebooks/{nb}/retrieve?q=zebrafish&structural=true",
            headers=h)
        assert r.status_code == 200, r.text
        body = r.json()
        entries = body["context"]
        structural = [e for e in entries if e.get("origin") == "structural"]
        assert structural, "structural flag must add graph neighbours"
        by_id = {e["note_id"]: e for e in structural}
        # Beta links TO Alpha: backlink of the seed. Gamma links to Beta:
        # depth-2 related. Both must carry their unique marker text.
        assert by_id[beta["id"]]["relation"] == "backlink"
        assert "marker-BETA" in by_id[beta["id"]].get("text", "")
        assert by_id[gamma["id"]]["relation"] == "related"
        assert "marker-GAMMA" in by_id[gamma["id"]].get("text", "")
        assert by_id[beta["id"]]["seed_note_id"] == seed["id"]
        summary = body["structural"]
        assert summary["enabled"] is True
        assert summary["seeds"] == ["Alpha"]
        assert summary["added"] == len(structural)
        # Direct entries are still there, labelled direct.
        assert any(e.get("origin") == "direct" for e in entries)


def test_retrieve_structural_no_seed_match_adds_nothing(client):
    with client:
        h = _auth_headers(client)
        nb = _make_notebook(client, h)
        _add_note(client, h, nb, "Alpha", "alpha zebrafish topic")
        r = client.get(
            f"/api/notebooks/{nb}/retrieve?q=quasars&structural=true",
            headers=h)
        assert r.status_code == 200, r.text
        assert r.json()["structural"]["added"] == 0
        assert not [e for e in r.json()["context"]
                    if e.get("origin") == "structural"]


# ------------------------------------------------------- API: rename preview
def test_rename_preview_counts_and_writes_nothing(client):
    with client:
        h = _auth_headers(client)
        nb = _make_notebook(client, h)
        alpha = _add_note(client, h, nb, "Alpha", "alpha body")
        beta = _add_note(client, h, nb, "Beta",
                         "see [[Alpha]] twice [[Alpha]] here")
        gamma = _add_note(client, h, nb, "Gamma",
                          "case variant [[alpha]] stays dangling")
        r = client.put(
            f"/api/notebooks/{nb}/notes/{alpha['id']}?preview=true",
            json={"title": "Alpha Renamed"}, headers=h)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["preview"] is True
        assert body["renamed"]["old_title"] == "Alpha"
        assert body["renamed"]["new_title"] == "Alpha Renamed"
        assert body["updates_count"] == 1
        assert body["updates"][0]["note_id"] == beta["id"]
        assert body["updates"][0]["occurrences"] == 2
        assert len(body["dangling"]) == 1
        assert body["dangling"][0]["note_id"] == gamma["id"]
        assert body["dangling"][0]["raw"] == "[[alpha]]"
        # Nothing written: both notes unchanged.
        assert _get_note(client, h, nb, alpha["id"])["title"] == "Alpha"
        assert "[[Alpha]]" in _get_note(client, h, nb, beta["id"])["content"]


def test_rename_updates_every_backlink_and_reports_dangling(client):
    with client:
        h = _auth_headers(client)
        nb = _make_notebook(client, h)
        alpha = _add_note(client, h, nb, "Alpha", "alpha body")
        beta = _add_note(client, h, nb, "Beta", "see [[Alpha]] here")
        gamma = _add_note(client, h, nb, "Gamma",
                          "piped [[Alpha|the alpha]] and [[alpha]] variant")
        r = client.put(f"/api/notebooks/{nb}/notes/{alpha['id']}",
                       json={"title": "Alpha Renamed"}, headers=h)
        assert r.status_code == 200, r.text
        assert r.json()["links_rewritten_in"] == 2
        beta_now = _get_note(client, h, nb, beta["id"])
        assert beta_now["content"] == "see [[Alpha Renamed]] here"
        gamma_now = _get_note(client, h, nb, gamma["id"])
        assert "[[Alpha Renamed|the alpha]]" in gamma_now["content"], \
            "piped display text must survive the rename"
        assert "[[alpha]]" in gamma_now["content"], \
            "the case variant is not rewritten (exact match only)"
        dangling = r.json()["dangling_after_rename"]
        assert len(dangling) == 1
        assert dangling[0]["raw"] == "[[alpha]]"
        assert dangling[0]["note_id"] == gamma["id"]
        # Backlinks still resolve to the renamed note.
        r = client.get(
            f"/api/notebooks/{nb}/notes/{alpha['id']}/backlinks", headers=h)
        assert r.status_code == 200, r.text
        assert {b["id"] for b in r.json()["backlinks"]} == {
            beta["id"], gamma["id"]}


# ------------------------------------------------------- API: extract
def test_extract_moves_section_and_source_keeps_link(client):
    with client:
        h = _auth_headers(client)
        nb = _make_notebook(client, h)
        src = _add_note(client, h, nb, "Source",
                        "# Intro\n\nintro body\n\n## Details\n\ndetail marker-DETAIL\n\n## Later\n\nlater body")
        r = client.post(
            f"/api/notebooks/{nb}/notes/{src['id']}/extract-section",
            json={"header_title": "Details", "new_title": "Details Note"},
            headers=h)
        assert r.status_code == 201, r.text
        body = r.json()
        assert "marker-DETAIL" in body["note"]["content"]
        assert "[[Details Note]]" in body["source"]["content"]
        assert "marker-DETAIL" not in body["source"]["content"]
        assert body["note"]["title"] == "Details Note"


def test_extract_preview_writes_nothing(client):
    with client:
        h = _auth_headers(client)
        nb = _make_notebook(client, h)
        src = _add_note(client, h, nb, "Source",
                        "# Intro\n\nintro\n\n## Details\n\ndetail marker-DETAIL")
        r = client.post(
            f"/api/notebooks/{nb}/notes/{src['id']}/extract-section",
            json={"header_title": "Details", "new_title": "Details Note",
                  "preview": True}, headers=h)
        assert r.status_code == 200, r.text
        assert r.json()["preview"] is True
        assert "marker-DETAIL" in r.json()["new_note_content"]
        assert r.json()["blocks_moved"] >= 1
        notes = client.get(f"/api/notebooks/{nb}/notes", headers=h).json()["notes"]
        assert [n["title"] for n in notes] == ["Source"], \
            "preview must not create the new note"
        assert "marker-DETAIL" in _get_note(client, h, nb, src["id"])["content"]


# ------------------------------------------------------- API: guarded writes
def test_guarded_write_exact_set_succeeds_and_lands(client):
    with client:
        h = _auth_headers(client)
        nb = _make_notebook(client, h)
        alpha = _add_note(client, h, nb, "Alpha", "alpha body")
        beta = _add_note(client, h, nb, "Beta", "see [[Alpha]]")
        r = client.put(
            f"/api/notebooks/{nb}/notes/{alpha['id']}",
            json={"title": "Alpha Renamed",
                  "declared_touch_note_ids": [alpha["id"], beta["id"]],
                  "max_documents": 2, "max_blocks": 5}, headers=h)
        assert r.status_code == 200, r.text
        assert _get_note(client, h, nb, alpha["id"])["title"] == "Alpha Renamed"
        assert "[[Alpha Renamed]]" in _get_note(client, h, nb, beta["id"])["content"]


def test_guarded_write_undeclared_backlink_touch_aborts_with_nothing_written(client):
    with client:
        h = _auth_headers(client)
        nb = _make_notebook(client, h)
        alpha = _add_note(client, h, nb, "Alpha", "alpha body")
        beta = _add_note(client, h, nb, "Beta", "see [[Alpha]]")
        r = client.put(
            f"/api/notebooks/{nb}/notes/{alpha['id']}",
            json={"title": "Alpha Renamed",
                  "declared_touch_note_ids": [alpha["id"]],
                  "max_documents": 5, "max_blocks": 5}, headers=h)
        assert r.status_code == 409, r.text
        assert r.json()["detail"]["unexpected"] == [beta["id"]]
        # Nothing written: title and backlink both untouched.
        assert _get_note(client, h, nb, alpha["id"])["title"] == "Alpha"
        assert "[[Alpha]]" in _get_note(client, h, nb, beta["id"])["content"]


def test_guarded_write_over_block_budget_aborts_with_nothing_written(client):
    with client:
        h = _auth_headers(client)
        nb = _make_notebook(client, h)
        note = _add_note(client, h, nb, "Solo", "old")
        new_content = "para one\n\npara two\n\npara three"
        r = client.put(
            f"/api/notebooks/{nb}/notes/{note['id']}",
            json={"content": new_content,
                  "declared_touch_note_ids": [note["id"]],
                  "max_documents": 1, "max_blocks": 2}, headers=h)
        assert r.status_code == 409, r.text
        assert r.json()["detail"]["actual_blocks"] == 3
        assert _get_note(client, h, nb, note["id"])["content"] == "old"


def test_guarded_write_partial_budget_fields_rejected(client):
    with client:
        h = _auth_headers(client)
        nb = _make_notebook(client, h)
        note = _add_note(client, h, nb, "Solo", "old")
        r = client.put(
            f"/api/notebooks/{nb}/notes/{note['id']}",
            json={"content": "new",
                  "declared_touch_note_ids": [note["id"]],
                  "max_documents": 1}, headers=h)
        assert r.status_code == 422, r.text
        assert _get_note(client, h, nb, note["id"])["content"] == "old"
