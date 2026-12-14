"""Phase D P3-70 — archify mechanisms (#19, ADAPT).

Architecture diagnosis (dependency cycles, coupling, hotspots, layer
breaks linked to source) computed deterministically from a REAL graph
built from a REAL temp repo with a known cycle, a known hotspot and a
known layer break; diagram story walkthrough (dependency-first steps,
scene code passing the motion pipeline's own AST gate); PR walkthrough
marked on the diagram; one-page conclusion-first explainer with cited
claims; and the three routes.
"""

from __future__ import annotations

import asyncio
import importlib
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest
from fastapi.testclient import TestClient

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.api_routes import code_graph_routes  # noqa: E402
from backend.architecture_diagnosis import (  # noqa: E402
    diagnose_architecture,
    one_page_explainer,
)
from backend.code_graph import build_graph  # noqa: E402
from backend.config import settings  # noqa: E402
from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.diagram_ir import diagram_from_code_graph, validate_diagram  # noqa: E402
from backend.diagram_story import diagram_story, pr_walkthrough  # noqa: E402
from backend.main import create_app  # noqa: E402
from backend.motion_explainer import validate_scene_code, validate_steps  # noqa: E402

USER = "p370_user"
LAYERS = ["app", "domain", "infra"]


def _repo(tmp_path: Path) -> Path:
    """Known structure:
    - cycle: app/api -> domain/svc -> domain/helper -> domain/svc and
      infra/db -> app/api closes a 4-file SCC;
    - layer break: infra/db imports + calls upward into app/api;
    - hotspot: domain/svc.py#run (1 caller, 2 callees, degree 3)."""
    root = tmp_path / "repo"
    for name in ("app", "domain", "infra"):
        (root / name).mkdir(parents=True, exist_ok=True)
    (root / "app" / "api.py").write_text(
        "import domain.svc\n\n\ndef handle():\n    return domain.svc.run()\n", encoding="utf-8")
    (root / "domain" / "svc.py").write_text(
        "import infra.db\nimport domain.helper\n\n\ndef run():\n"
        "    return infra.db.query() + domain.helper.help_me()\n", encoding="utf-8")
    (root / "domain" / "helper.py").write_text(
        "import domain.svc\n\n\ndef help_me():\n    return 1\n", encoding="utf-8")
    (root / "infra" / "db.py").write_text(
        "import app.api\n\n\ndef query():\n    return app.api.handle()\n", encoding="utf-8")
    return root


@pytest.fixture
def graph(tmp_path):
    return build_graph(_repo(tmp_path))


# ------------------------------------------------------------- diagnosis
def test_diagnosis_finds_known_cycle_with_source_lines(graph):
    out = diagnose_architecture(graph, layers=LAYERS)
    assert out["summary"]["cycles"] == 1
    cycle = out["cycles"][0]
    assert cycle["files"] == ["app/api.py", "domain/helper.py",
                               "domain/svc.py", "infra/db.py"]
    edges = {(e["from_file"], e["to_file"]): e["line"] for e in cycle["edges"]}
    assert edges[("infra/db.py", "app/api.py")] == 1
    assert edges[("domain/svc.py", "domain/helper.py")] == 2
    assert all(e["file"] == e["from_file"] for e in cycle["edges"])


def test_diagnosis_finds_known_layer_break_with_source_line(graph):
    out = diagnose_architecture(graph, layers=LAYERS)
    breaks = out["layer_breaks"]["breaks"]
    assert [(b["kind"], b["file"], b["line"]) for b in breaks] == [
        ("import", "infra/db.py", 1), ("call", "infra/db.py", 5)]
    assert all(b["from_layer"] == "infra" and b["to_layer"] == "app"
               for b in breaks)
    assert out["layer_breaks"]["unlayered_files"] == []
    # Downward dependencies are not breaks.
    assert not any(b["from_file"] == "app/api.py" for b in breaks)


def test_diagnosis_hotspot_and_coupling_ranking(graph):
    out = diagnose_architecture(graph, layers=LAYERS)
    top = out["hotspots"]["symbols"][0]
    assert top["symbol"] == "domain/svc.py#run"
    assert (top["callers"], top["callees"], top["degree"]) == (1, 2, 3)
    assert (top["file"], top["line"]) == ("domain/svc.py", 5)
    pairs = {(p["from_file"], p["to_file"]): p for p in out["coupling"]["pairs"]}
    pair = pairs[("app/api.py", "domain/svc.py")]
    assert (pair["imports"], pair["calls"], pair["weight"]) == (1, 1, 2)
    assert {e["kind"] for e in pair["evidence"]} == {"import", "call"}
    coupling = {f["file"]: f for f in out["coupling"]["files"]}
    assert coupling["domain/svc.py"]["fan_out"] == 2
    assert coupling["domain/svc.py"]["fan_in"] == 2
    assert coupling["domain/svc.py"]["instability"] == 0.5


def test_diagnosis_is_deterministic_and_states_limitations(graph):
    first = diagnose_architecture(graph, layers=LAYERS)
    second = diagnose_architecture(graph, layers=LAYERS)
    assert first == second
    assert "not proof" in first["limitations"]["note"]
    assert first["limitations"]["external_imports_excluded"] == 0


def test_diagnosis_clean_graph_and_self_import(tmp_path):
    root = tmp_path / "clean"
    root.mkdir()
    (root / "a.py").write_text("import b\n\n\ndef fa():\n    return b.fb()\n", encoding="utf-8")
    (root / "b.py").write_text("def fb():\n    return 1\n", encoding="utf-8")
    out = diagnose_architecture(build_graph(root))
    assert out["summary"]["cycles"] == 0
    assert out["summary"]["layer_breaks"] == 0
    assert out["layer_breaks"]["unlayered_files"] == ["a.py", "b.py"]
    assert "No dependency cycles" in out["explainer"]["conclusion"]

    (root / "b.py").write_text("import b\n\n\ndef fb():\n    return 1\n", encoding="utf-8")
    out = diagnose_architecture(build_graph(root))
    assert out["summary"]["cycles"] == 1
    assert out["cycles"][0]["files"] == ["b.py"]


def test_diagnosis_default_layers_are_segment_matched(tmp_path):
    root = tmp_path / "sangamish"
    (root / "mainfiles" / "backend" / "api_routes").mkdir(parents=True)
    (root / "mainfiles" / "backend").mkdir(parents=True, exist_ok=True)
    (root / "mainfiles" / "backend" / "svc.py").write_text(
        "from mainfiles.backend.api_routes import routes\n\n\n"
        "def work():\n    return routes.handle()\n", encoding="utf-8")
    (root / "mainfiles" / "backend" / "api_routes" / "routes.py").write_text(
        "def handle():\n    return 1\n", encoding="utf-8")
    out = diagnose_architecture(build_graph(root))
    breaks = out["layer_breaks"]["breaks"]
    assert breaks, "backend importing api_routes upward must break"
    assert all(b["from_layer"] == "backend" and b["to_layer"] == "api_routes"
               for b in breaks)


# ------------------------------------------------------------- explainer
def test_one_page_explainer_conclusion_first_and_cited(graph):
    out = diagnose_architecture(graph, layers=LAYERS)
    explainer = out["explainer"]
    md = explainer["markdown"]
    assert md.index("**Conclusion:**") < md.index("- Cycle of")
    assert explainer["claims"]
    assert all(c["citations"] for c in explainer["claims"])
    assert "[infra/db.py:1]" in md
    assert explainer["word_count"] <= explainer["word_budget"]


def test_one_page_explainer_rejects_uncited_and_states_truncation():
    with pytest.raises(ValueError, match="uncited claim"):
        one_page_explainer("T", "Done.", [{"text": "No source.", "citations": []}])
    claims = [{"text": "word " * 40, "citations": ["a.py:1"]} for _ in range(5)]
    out = one_page_explainer("T", "Short conclusion.", claims, word_budget=100)
    assert out["claims_dropped_for_budget"] > 0
    assert "omitted to stay" in out["markdown"]


# ----------------------------------------------------------------- story
def _diagram() -> dict:
    return {
        "schema_version": 1, "diagram_type": "architecture",
        "meta": {"title": "Shop", "evidence": "illustrative"},
        "components": [
            {"id": "web", "type": "ui", "label": "Web"},
            {"id": "api", "type": "service", "label": "API"},
            {"id": "db", "type": "database", "label": "Database"},
        ],
        "connections": [
            {"id": "c1", "from": "web", "to": "api", "variant": "http"},
            {"id": "c2", "from": "api", "to": "db", "variant": "sync"},
        ],
    }


def test_story_is_dependency_first_with_narration():
    story = diagram_story(_diagram())
    assert [s["component_id"] for s in story["steps"]] == ["db", "api", "web"]
    assert story["cycle_breaks"] == []
    api_step = story["steps"][1]
    assert api_step["highlight"] == "api"
    assert "Depends on Database" in api_step["narration"]
    assert "Used by Web" in api_step["narration"]
    assert story["video"]["resolution"] == "1920x1080"
    assert "engine" in story["video"]["engine_required"].lower()


def test_story_scene_code_passes_motion_gate():
    story = diagram_story(_diagram())
    assert validate_scene_code(story["scene_code"]) == "DiagramStory"
    steps = validate_steps(story["storyboard_steps"])
    assert [s["title"] for s in steps] == ["1. Database", "2. API", "3. Web"]


def test_story_cycle_break_recorded_and_invalid_diagram_rejected(graph):
    doc = diagram_from_code_graph(graph)
    story = diagram_story(doc)
    assert story["cycle_breaks"], "the fixture cycle must be recorded"
    assert story["step_count"] == story["components_total"]
    with pytest.raises(ValueError, match="validation"):
        diagram_story({"diagram_type": "architecture"})
    typed = _diagram()
    typed["diagram_type"] = "sequence"
    with pytest.raises(ValueError):
        diagram_story(typed)


# ------------------------------------------------------------ walkthrough
def test_pr_walkthrough_marks_diagram_and_orders_by_impact(graph):
    diff = (
        "--- a/domain/helper.py\n+++ b/domain/helper.py\n@@\n+    return help_me()\n"
        "--- a/domain/svc.py\n+++ b/domain/svc.py\n@@\n+    return run()\n"
        "--- a/newfile.py\n+++ b/newfile.py\n@@\n+def brand_new():\n+    return 0\n"
    )
    walk = pr_walkthrough(graph, diff)
    assert validate_diagram(walk["diagram"]) == []
    assert walk["diagram_validation"] == []
    # help_me() has 3 transitive callers (run, handle, query) and run()
    # has 2 (handle, query) — riskiest file first.
    assert walk["steps"][0]["file"] == "domain/helper.py"
    assert walk["steps"][0]["max_caller_count"] == 3
    assert walk["steps"][1]["file"] == "domain/svc.py"
    assert walk["steps"][1]["max_caller_count"] == 2
    assert walk["steps"][0]["component_label"] == "domain"
    # The new file is a step with an honest note, never dropped.
    new_step = next(s for s in walk["steps"] if s["file"] == "newfile.py")
    assert new_step["note"] and new_step["component_id"] is None
    marks = {m["label"]: m for m in walk["marks"]}
    assert set(marks["domain"]["files"]) == {"domain/helper.py", "domain/svc.py"}
    assert "domain/svc.py#run" in marks["domain"]["mentioned_symbols"]


# ------------------------------------------------------------------ API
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

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


@pytest.fixture
def env(tmp_path, monkeypatch):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", workspace)
    client = _api_client(tmp_path, monkeypatch)
    frozen = build_graph(_repo(tmp_path))

    def _frozen_graph(*_args, **_kwargs):
        return frozen, None

    monkeypatch.setattr(code_graph_routes, "ensure_fresh_graph", _frozen_graph)
    return {"client": client, "graph": frozen}


def _auth_headers(client, username=USER):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_api_diagnosis_walkthrough_and_story(env):
    h = _auth_headers(env["client"])
    client = env["client"]

    r = client.get("/api/code-graph/diagnosis?layers=app,domain,infra", headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["summary"]["cycles"] == 1
    assert body["summary"]["layer_breaks"] == 2
    assert body["explainer"]["conclusion"]

    r = client.post("/api/code-graph/walkthrough", headers=h, json={
        "diff": "--- a/domain/svc.py\n+++ b/domain/svc.py\n@@\n+    return run()\n"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["steps"][0]["component_label"] == "domain"
    assert body["marks"][0]["label"] == "domain"

    r = client.post("/api/diagrams/story", headers=h, json={"diagram": _diagram()})
    assert r.status_code == 200, r.text
    assert [s["component_id"] for s in r.json()["steps"]] == ["db", "api", "web"]

    r = client.post("/api/diagrams/story", headers=h,
                    json={"diagram": {"diagram_type": "architecture"}})
    assert r.status_code == 422, r.text
