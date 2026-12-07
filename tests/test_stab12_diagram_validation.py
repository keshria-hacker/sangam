"""Stabilisation batch 12 (D-STAB12-5, R5): diagram IR validation —
the gaps diagram-design's verify_geometry.py pattern exposes that
Sangam's ``diagram_ir.py`` did not check: measured-without-revision
for architecture diagrams, self-loops, duplicate typed ids,
evidence-ref shape, clipping, contrast, and measured overlap with
a suggested move.

Non-vacuity: on the stashed batch-11 baseline every test below
except ``test_empty_components_still_valid`` fails (the codes do
not exist, ``verify_layout`` crashes on a non-numeric coordinate,
and the overlap message carries no px measurement).
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.diagram_ir import validate_diagram, verify_layout  # noqa: E402


def _arch(**overrides):
    doc = {"schema_version": 1, "diagram_type": "architecture",
           "meta": {"title": "t", "evidence": "illustrative"},
           "components": [{"id": "a", "type": "service", "label": "A"},
                          {"id": "b", "type": "service", "label": "B"}],
           "connections": [{"id": "c1", "from": "a", "to": "b"}]}
    doc.update(overrides)
    return doc


def _codes(doc):
    return {e["code"] for e in validate_diagram(doc)}


def test_architecture_measured_without_revision_flagged():
    doc = _arch()
    doc["meta"] = {"title": "t", "evidence": "measured"}
    assert "unpinned-measured" in _codes(doc)
    doc["meta"] = {"title": "t", "evidence": "measured",
                   "repository": {"revision": "a" * 40}}
    assert validate_diagram(doc) == []
    # Illustrative without a revision stays valid.
    assert validate_diagram(_arch()) == []


def test_self_loop_flagged():
    doc = _arch(connections=[{"id": "c1", "from": "a", "to": "a"}])
    assert "self-loop" in _codes(doc)
    assert validate_diagram(_arch()) == []


def test_duplicate_message_and_transition_ids_flagged():
    seq = {"schema_version": 1, "diagram_type": "sequence",
           "meta": {"title": "s", "evidence": "illustrative"},
           "participants": [{"id": "A", "label": "a"}, {"id": "B", "label": "b"}],
           "messages": [{"id": "m1", "from": "A", "to": "B"},
                        {"id": "m1", "from": "B", "to": "A"}]}
    assert "duplicate-id" in _codes(seq)
    wf = {"schema_version": 1, "diagram_type": "workflow",
          "meta": {"title": "w", "evidence": "illustrative"},
          "steps": [{"id": "s1", "label": "one"}, {"id": "s2", "label": "two"}],
          "transitions": [{"id": "t1", "from": "s1", "to": "s2"},
                          {"id": "t1", "from": "s2", "to": "s1"}]}
    assert "duplicate-id" in _codes(wf)


def test_typed_bad_id_format_flagged():
    seq = {"schema_version": 1, "diagram_type": "sequence",
           "meta": {"title": "s", "evidence": "illustrative"},
           "participants": [{"id": "bad id!", "label": "a"}],
           "messages": [{"id": "m1", "from": "bad id!", "to": "bad id!"}]}
    assert "bad-id" in _codes(seq)


def test_bad_evidence_ref_flagged():
    doc = _arch()
    doc["meta"] = {"title": "t", "evidence": "illustrative",
                   "evidence_refs": [{"line": 3}]}
    assert "bad-evidence-ref" in _codes(doc)
    doc["meta"] = {"title": "t", "evidence": "illustrative",
                   "evidence_refs": [{"path": "a.py", "line": 0}]}
    assert "bad-evidence-ref" in _codes(doc)
    doc["meta"] = {"title": "t", "evidence": "illustrative",
                   "evidence_refs": [{"path": "a.py", "line": 1}]}
    assert validate_diagram(doc) == []
    doc["meta"] = {"title": "t", "evidence": "illustrative",
                   "evidence_refs": "a.py"}
    assert "bad-evidence-ref" in _codes(doc)


def test_empty_components_still_valid():
    # Deliberately left (D-STAB12-5): the image-analyze contract
    # (test_vision) asserts an empty-components architecture diagram
    # validates with zero diagnostics; flagging it would break a
    # live contract.
    doc = _arch(components=[], connections=[])
    assert validate_diagram(doc) == []


def test_verify_layout_clipped():
    nodes = [{"id": "a", "x": 760, "y": 0, "w": 120, "h": 48, "label": "A"},
             {"id": "b", "x": 0, "y": 580, "w": 120, "h": 48, "label": "B"},
             {"id": "c", "x": -4, "y": 0, "w": 120, "h": 48, "label": "C"}]
    found = verify_layout(nodes)
    clipped = [f for f in found if f["code"] == "clipped"]
    assert {f["message"] for f in clipped} == {
        "node 'a' extends past the canvas right (x+w=880 > 800)",
        "node 'b' extends past the canvas bottom (y+h=628 > 600)",
        "node 'c' extends past the canvas left (x=-4)",
    }
    # Inside the canvas: no clipping; an explicit large canvas
    # clears it too, and canvas=None skips the check.
    ok = [{"id": "a", "x": 0, "y": 0, "w": 120, "h": 48, "label": "A"}]
    assert verify_layout(ok) == []
    assert all(f["code"] != "clipped" for f in verify_layout(nodes, canvas=None))
    # A large canvas clears the right/bottom clipping (the negative-x
    # node stays clipped on any canvas — the left edge is at 0).
    assert all(f["code"] != "clipped"
               for f in verify_layout(nodes[:2], canvas=(2000, 2000)))


def test_verify_layout_low_contrast():
    nodes = [{"id": "a", "x": 0, "y": 0, "w": 120, "h": 48, "label": "A"}]
    found = verify_layout(nodes, accent="#EEEEEE")
    assert any(f["code"] == "low-contrast" and "1.16:1" in f["message"] for f in found)
    # Sangam's default accent (4.22:1) and near-black pass the 3.0 bar.
    assert verify_layout(nodes, accent="#3A7BD5") == []
    assert verify_layout(nodes, accent="#111111") == []
    # A non-hex accent is skipped, not crashed on.
    assert verify_layout(nodes, accent="red") == []


def test_verify_layout_overlap_reports_measurement_and_move():
    nodes = [{"id": "a", "x": 0, "y": 0, "w": 120, "h": 48, "label": "A"},
             {"id": "b", "x": 8, "y": 0, "w": 120, "h": 48, "label": "B"}]
    found = verify_layout(nodes)
    overlap = [f for f in found if f["code"] == "overlap"]
    assert len(overlap) == 1
    assert "112x48px" in overlap[0]["message"]
    assert overlap[0]["supportedFixes"] == "Move 'b' right 124px (to x=132)."


def test_verify_layout_malformed_input_does_not_crash():
    nodes = [{"id": "a", "x": "far", "y": 0, "w": 120, "h": 48, "label": "A"},
             {"id": "b", "x": 0, "y": 0, "w": 0, "h": 48, "label": "B"}]
    found = verify_layout(nodes)  # used to raise TypeError (str % int)
    codes = {f["code"] for f in found}
    assert "off-grid" in codes  # non-numeric coordinate reported, not raised
    assert "bad-size" in codes  # zero width reported


# ------------------------------------------------------------ API route

from backend.config import settings  # noqa: E402
from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.main import create_app  # noqa: E402
from backend.ratelimit_redis import reset_rate_limit_store_for_testing  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


def _api_client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/stab12.db")
    reset_engine_for_testing()
    reset_rate_limit_store_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client):
    creds = {"username": "stab12_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_diagrams_verify_route_clipping_and_contrast(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/diagrams/verify", json={
        "nodes": [{"id": "a", "x": 760, "y": 0, "w": 120, "h": 48, "label": "A"}],
        "accent": "#EEEEEE"}, headers=h)
    assert r.status_code == 200, r.text
    codes = {f["code"] for f in r.json()["findings"]}
    assert {"clipped", "low-contrast"} <= codes
    # An explicit large canvas clears the clipping finding.
    r = client.post("/api/diagrams/verify", json={
        "nodes": [{"id": "a", "x": 760, "y": 0, "w": 120, "h": 48, "label": "A"}],
        "canvas": [2000, 2000]}, headers=h)
    assert r.status_code == 200
    assert "clipped" not in {f["code"] for f in r.json()["findings"]}
    r = client.post("/api/diagrams/validate", json={"diagram": _arch(
        meta={"title": "t", "evidence": "measured"})}, headers=h)
    assert r.status_code == 200
    assert r.json()["valid"] is False
    assert any(d["code"] == "unpinned-measured" for d in r.json()["diagnostics"])
