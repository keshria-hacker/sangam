"""Phase 3 P3-10 — diagram import + export (reference #36, diagram-design).

Covers: Mermaid flowchart + sequence import into ``diagram_ir``
(nodes/edges/labels), PlantUML class + sequence import, draw.io +
Excalidraw structural import, line-numbered errors that import
nothing, ``verify_layout`` running on imported diagrams (a bad import
fails verification instead of silently rendering), standalone SVG
export (no external references, tokens resolved), PNG export at
exactly 2x, and the type chooser listing only renderable types.

Non-vacuity: every import test asserts distinctive fixture content
(labels, edges, kinds) that a bypassed parser (empty/passthrough)
cannot produce — e.g. the flowchart test fails if the parser returns
no components, and the sequence test fails if message kinds are not
distinguished.
"""

from __future__ import annotations

import asyncio
import io
import json
import os
import re
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.diagram_import import (  # noqa: E402
    RENDERABLE_TYPES,
    export_standalone_svg,
    import_diagram_ir,
    render_png_2x,
)
from backend.diagram_ir import validate_diagram  # noqa: E402
from backend.main import create_app  # noqa: E402
from backend.ratelimit_redis import reset_rate_limit_store_for_testing  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

MERMAID_FLOWCHART = """flowchart TD
    A[Start] --> B{Decision?}
    B -- Yes --> C[Done]
    B -- No --> A"""

MERMAID_SEQUENCE = """sequenceDiagram
    actor User
    participant App
    User->>App: Request
    App-->>User: Response"""

PLANTUML_CLASS = """@startuml
class Order {
  +String id
  +total()
}
class Customer
Order --> Customer : places
@enduml"""

PLANTUML_SEQUENCE = """@startuml
participant Alice
participant Bob
Alice -> Bob : hello
Bob --> Alice : reply
@enduml"""

DRAWIO = """<mxfile><diagram><mxGraphModel><root>
<mxCell id="0"/><mxCell id="1" parent="0"/>
<mxCell id="2" value="Start" style="rounded=1" vertex="1" parent="1"><mxGeometry x="40" y="40" width="120" height="48" as="geometry"/></mxCell>
<mxCell id="3" value="End" style="ellipse" vertex="1" parent="1"><mxGeometry x="300" y="40" width="120" height="48" as="geometry"/></mxCell>
<mxCell id="4" value="go" edge="1" parent="1" source="2" target="3"><mxGeometry as="geometry"/></mxCell>
</root></mxGraphModel></diagram></mxfile>"""

EXCALIDRAW = json.dumps(
    {
        "type": "excalidraw",
        "elements": [
            {"id": "a", "type": "rectangle", "x": 40, "y": 40, "width": 120, "height": 48},
            {
                "id": "t1",
                "type": "text",
                "x": 50,
                "y": 50,
                "width": 20,
                "height": 20,
                "text": "Alpha",
                "containerId": "a",
            },
            {"id": "b", "type": "diamond", "x": 300, "y": 40, "width": 120, "height": 48},
            {
                "id": "t2",
                "type": "text",
                "x": 310,
                "y": 50,
                "width": 20,
                "height": 20,
                "text": "Beta",
                "containerId": "b",
            },
            {
                "id": "ar",
                "type": "arrow",
                "startBinding": {"elementId": "a"},
                "endBinding": {"elementId": "b"},
            },
        ],
    }
)


def _api_client(tmp_path, monkeypatch):
    from backend.config import settings

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/p310.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    reset_engine_for_testing()
    reset_rate_limit_store_for_testing()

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
    creds = {"username": "p310_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


# ------------------------------------------------------- Mermaid import


def test_mermaid_flowchart_import_nodes_edges_labels():
    result = import_diagram_ir("mermaid", MERMAID_FLOWCHART)
    assert result["errors"] == []
    doc = result["diagram"]
    assert doc is not None
    assert doc["diagram_type"] == "architecture"
    assert validate_diagram(doc) == []
    # Non-vacuity: distinctive fixture labels must be present — a
    # bypassed parser (empty doc / passthrough text) fails here.
    labels = {c["label"] for c in doc["components"]}
    assert labels == {"Start", "Decision?", "Done"}
    edges = {(c["from"], c["to"], c.get("label")) for c in doc["connections"]}
    assert ("A", "B", None) in edges
    assert ("B", "C", "Yes") in edges
    assert ("B", "A", "No") in edges
    assert len(doc["connections"]) == 3  # no duplicated bare edges
    # Layout nodes exist, on the 4px grid, with the diamond kept.
    nodes = {n["id"]: n for n in result["nodes"]}
    assert set(nodes) == {"A", "B", "C"}
    assert nodes["B"]["shape"] == "diamond"
    for n in result["nodes"]:
        for coord in ("x", "y", "w", "h"):
            assert n[coord] % 4 == 0
    # Mermaid round-trip for the editor carries the same labels.
    assert "Start" in result["mermaid"] and "Decision?" in result["mermaid"]
    assert result["verification"]["valid"] is True


def test_mermaid_sequence_import_participants_and_kinds():
    result = import_diagram_ir("mermaid", MERMAID_SEQUENCE)
    assert result["errors"] == []
    doc = result["diagram"]
    assert doc["diagram_type"] == "sequence"
    assert validate_diagram(doc) == []
    assert [p["label"] for p in doc["participants"]] == ["User", "App"]
    msgs = doc["messages"]
    assert len(msgs) == 2
    # Non-vacuity: kinds must be distinguished — sync vs return.
    assert (msgs[0]["from"], msgs[0]["to"], msgs[0]["label"], msgs[0]["kind"]) == (
        "User",
        "App",
        "Request",
        "sync",
    )
    assert (msgs[1]["from"], msgs[1]["to"], msgs[1]["label"], msgs[1]["kind"]) == (
        "App",
        "User",
        "Response",
        "return",
    )
    assert result["verification"]["valid"] is True


def test_mermaid_import_via_route(client):
    headers = _auth_headers(client)
    r = client.post(
        "/api/diagrams/import-ir",
        json={"format": "mermaid", "content": MERMAID_FLOWCHART},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["diagram"]["diagram_type"] == "architecture"
    assert {c["label"] for c in body["diagram"]["components"]} == {"Start", "Decision?", "Done"}
    assert body["verification"]["valid"] is True


def test_import_ir_unknown_format_is_422(client):
    headers = _auth_headers(client)
    r = client.post(
        "/api/diagrams/import-ir",
        json={"format": "graphviz", "content": "digraph {}"},
        headers=headers,
    )
    assert r.status_code == 422


# ------------------------------------------------------ PlantUML import


def test_plantuml_class_import():
    result = import_diagram_ir("plantuml", PLANTUML_CLASS)
    assert result["errors"] == [], result["errors"]
    doc = result["diagram"]
    assert doc["diagram_type"] == "architecture"
    assert validate_diagram(doc) == []
    comps = {c["id"]: c for c in doc["components"]}
    # Non-vacuity: both classes, and the members folded into a sublabel
    # (not silently dropped).
    assert set(comps) == {"Order", "Customer"}
    assert comps["Order"]["sublabel"] == "2 members"
    assert doc["connections"] == [
        {"id": "c1", "from": "Order", "to": "Customer", "label": "places"}
    ]
    assert result["verification"]["valid"] is True


def test_plantuml_sequence_import():
    result = import_diagram_ir("plantuml", PLANTUML_SEQUENCE)
    assert result["errors"] == [], result["errors"]
    doc = result["diagram"]
    assert doc["diagram_type"] == "sequence"
    assert [p["label"] for p in doc["participants"]] == ["Alice", "Bob"]
    assert [(m["from"], m["to"], m["label"], m["kind"]) for m in doc["messages"]] == [
        ("Alice", "Bob", "hello", "sync"),
        ("Bob", "Alice", "reply", "return"),
    ]
    assert result["verification"]["valid"] is True


# ------------------------------------------- draw.io / Excalidraw import


def test_drawio_structural_import_shapes_and_connector():
    result = import_diagram_ir("drawio", DRAWIO)
    assert result["errors"] == [], result["errors"]
    doc = result["diagram"]
    assert [c["label"] for c in doc["components"]] == ["Start", "End"]
    assert [(c["from"], c["to"], c.get("label")) for c in doc["connections"]] == [
        ("N1", "N2", "go")
    ]
    # Real geometry from mxGeometry, snapped to the 4px grid.
    nodes = {n["id"]: n for n in result["nodes"]}
    assert (nodes["N1"]["x"], nodes["N1"]["y"]) == (40, 40)
    assert (nodes["N2"]["x"], nodes["N2"]["y"]) == (300, 40)
    assert nodes["N2"]["shape"] == "round"  # ellipse
    assert result["verification"]["valid"] is True


def test_excalidraw_structural_import_shapes_and_arrow():
    result = import_diagram_ir("excalidraw", EXCALIDRAW)
    assert result["errors"] == [], result["errors"]
    doc = result["diagram"]
    # Bound text becomes the shape label — a parser that ignored text
    # bindings would report the element ids instead.
    assert [c["label"] for c in doc["components"]] == ["Alpha", "Beta"]
    assert [(c["from"], c["to"]) for c in doc["connections"]] == [("N1", "N2")]
    nodes = {n["id"]: n for n in result["nodes"]}
    assert nodes["N2"]["shape"] == "diamond"
    assert (nodes["N1"]["x"], nodes["N1"]["y"]) == (40, 40)
    assert result["verification"]["valid"] is True


# ------------------------------------------- errors: line numbers, nothing


def test_unparseable_mermaid_reports_line_and_imports_nothing():
    bad = (
        "flowchart TD\n    A[Start] --> B{Decision?}\n    nonsense line here !!!\n    B --> C[Done]"
    )
    result = import_diagram_ir("mermaid", bad)
    assert result["diagram"] is None
    assert result["mermaid"] is None
    assert result["nodes"] == []
    assert len(result["errors"]) == 1
    assert result["errors"][0]["line"] == 3
    assert "nonsense" in result["errors"][0]["message"]


def test_unsupported_mermaid_kind_reports_line():
    result = import_diagram_ir("mermaid", "gantt\n    title Plan\n    Design : 2026-01-05, 5d")
    assert result["diagram"] is None
    assert result["errors"][0]["line"] == 1
    assert "gantt" in result["errors"][0]["message"]


def test_unsupported_plantuml_kind_reports_line():
    result = import_diagram_ir("plantuml", "@startuml\nusecase Login\n@enduml")
    assert result["diagram"] is None
    assert result["errors"][0]["line"] == 1
    assert "usecase" in result["errors"][0]["message"]


def test_malformed_drawio_xml_reports_line():
    result = import_diagram_ir("drawio", "<mxfile><diagram><unclosed>")
    assert result["diagram"] is None
    assert result["errors"][0]["line"] == 1
    assert "XML" in result["errors"][0]["message"]


def test_malformed_excalidraw_json_reports_line():
    result = import_diagram_ir("excalidraw", '{"elements": [}')
    assert result["diagram"] is None
    assert result["errors"][0]["line"] == 1
    assert "JSON" in result["errors"][0]["message"]


def test_empty_input_imports_nothing():
    for fmt in ("mermaid", "plantuml", "drawio", "excalidraw"):
        result = import_diagram_ir(fmt, "   \n")
        assert result["diagram"] is None
        assert result["errors"], fmt


# --------------------------------------- verification runs on the import


def test_bad_import_fails_verification_not_silent_render():
    long_label = "flowchart TD\n    A[" + "x" * 61 + "] --> B[Done]"
    result = import_diagram_ir("mermaid", long_label)
    assert result["diagram"] is not None  # it parsed…
    assert result["verification"]["valid"] is False  # …but must not render
    codes = {f["code"] for f in result["verification"]["findings"]}
    assert "label-budget" in codes


def test_overlapping_drawio_import_fails_verification():
    overlapping = DRAWIO.replace('x="300"', 'x="80"')
    result = import_diagram_ir("drawio", overlapping)
    assert result["diagram"] is not None
    assert result["verification"]["valid"] is False
    codes = {f["code"] for f in result["verification"]["findings"]}
    assert "overlap" in codes


# ---------------------------------------------------------------- export


def _imported_flowchart():
    result = import_diagram_ir("mermaid", MERMAID_FLOWCHART)
    assert result["diagram"] is not None
    return result["diagram"], result["nodes"]


def test_svg_export_is_standalone():
    diagram, nodes = _imported_flowchart()
    svg = export_standalone_svg(diagram, nodes)
    assert svg.startswith('<?xml version="1.0" encoding="UTF-8"?>')
    assert '<svg xmlns="http://www.w3.org/2000/svg"' in svg
    # No external references: the only http(s) string allowed is the
    # SVG namespace declaration itself.
    assert "<image" not in svg
    assert "href=" not in svg
    assert "url(" not in svg
    assert "@import" not in svg
    http_uses = list(re.finditer(r"https?://", svg))
    assert len(http_uses) == 1, svg[:500]
    assert "www.w3.org/2000/svg" in svg
    # Tokens resolved to concrete values (no CSS vars).
    assert "var(" not in svg
    assert "#3A7BD5" in svg  # the accent
    assert "#FFFFFF" in svg  # background
    assert "#111827" in svg  # ink
    for label in ("Start", "Decision?", "Done", "Yes", "No"):
        assert label in svg


def test_svg_export_sequence_renders_messages():
    result = import_diagram_ir("mermaid", MERMAID_SEQUENCE)
    svg = export_standalone_svg(result["diagram"], result["nodes"])
    assert "User" in svg and "App" in svg
    assert "Request" in svg and "Response" in svg
    assert "stroke-dasharray" in svg  # lifelines


def test_png_export_is_valid_png_at_2x(real_pil):
    # real_pil: tests/conftest.py replaces PIL with an empty mock, so
    # the real Pillow must be restored for this test (batch 7 precedent).
    diagram, nodes = _imported_flowchart()
    svg = export_standalone_svg(diagram, nodes)
    svg_w = int(re.search(r'width="(\d+)"', svg).group(1))
    svg_h = int(re.search(r'height="(\d+)"', svg).group(1))
    png = render_png_2x(diagram, nodes)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    img = real_pil.open(io.BytesIO(png))
    assert img.format == "PNG"
    assert img.size == (svg_w * 2, svg_h * 2)
    assert img.size == (1600, 1200)


def test_export_routes_svg_and_png(client, real_pil):
    headers = _auth_headers(client)
    diagram, nodes = _imported_flowchart()
    r = client.post(
        "/api/diagrams/export-svg", json={"diagram": diagram, "nodes": nodes}, headers=headers
    )
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("image/svg+xml")
    assert b"Start" in r.content
    assert b"url(" not in r.content
    r = client.post(
        "/api/diagrams/export-png", json={"diagram": diagram, "nodes": nodes}, headers=headers
    )
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("image/png")
    img = real_pil.open(io.BytesIO(r.content))
    assert img.format == "PNG"
    assert img.size == (1600, 1200)


def test_export_routes_reject_invalid_diagram(client):
    headers = _auth_headers(client)
    bad = {
        "schema_version": 99,
        "diagram_type": "architecture",
        "meta": {"title": "t", "evidence": "illustrative"},
        "components": [],
        "connections": [],
    }
    for path in ("/api/diagrams/export-svg", "/api/diagrams/export-png"):
        r = client.post(path, json={"diagram": bad}, headers=headers)
        assert r.status_code == 422, (path, r.text)


# ------------------------------------------------------------ type chooser


def test_type_chooser_lists_only_renderable_types(client):
    headers = _auth_headers(client)
    r = client.get("/api/diagrams/types", headers=headers)
    assert r.status_code == 200
    types = r.json()["types"]
    ids = [t["id"] for t in types]
    # Exactly the types validate_diagram accepts — nothing else.
    assert ids == ["architecture", "sequence", "erd", "workflow", "timeline"]
    assert "gantt" not in ids and "pie" not in ids and "mindmap" not in ids
    for t in types:
        assert t["name"] and t["use"] and t["template_id"]
        # Each listed type validates as an IR doc type.
        assert t["id"] in {"architecture", "erd", "sequence", "workflow", "timeline"}
    assert [t["id"] for t in RENDERABLE_TYPES] == ids


def test_chooser_types_validate():
    # Every chooser id must be accepted by validate_diagram's type gate
    # (a type the validator rejects must never appear in the chooser).
    for t in RENDERABLE_TYPES:
        if t["id"] == "architecture":
            doc = {
                "schema_version": 1,
                "diagram_type": "architecture",
                "meta": {"title": "t", "evidence": "illustrative"},
                "components": [{"id": "a", "type": "service", "label": "A"}],
                "connections": [],
            }
        elif t["id"] == "sequence":
            doc = {
                "schema_version": 1,
                "diagram_type": "sequence",
                "meta": {"title": "t", "evidence": "illustrative"},
                "participants": [{"id": "A", "label": "a"}],
                "messages": [{"id": "m1", "from": "A", "to": "A", "kind": "sync"}],
            }
        elif t["id"] == "erd":
            doc = {
                "schema_version": 1,
                "diagram_type": "erd",
                "meta": {"title": "t", "evidence": "illustrative"},
                "tables": [
                    {"name": "t", "columns": [{"name": "id", "type": "integer", "keys": ["pk"]}]}
                ],
            }
        elif t["id"] == "workflow":
            doc = {
                "schema_version": 1,
                "diagram_type": "workflow",
                "meta": {"title": "t", "evidence": "illustrative"},
                "steps": [{"id": "s1", "label": "one"}],
                "transitions": [],
            }
        else:
            doc = {
                "schema_version": 1,
                "diagram_type": "timeline",
                "meta": {"title": "t", "evidence": "illustrative"},
                "events": [{"id": "e1", "label": "one", "at": "2026"}],
            }
        assert validate_diagram(doc) == [], t["id"]
