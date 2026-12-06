"""Programme close-out structural acceptance tests (SG-0131/0133/0585/0596).

These four rows are structural properties of the codebase and its
architecture record, not runtime behaviour, so their acceptance test is a
record/structure check in the cluster-D style: it verifies the property
against the actual tree and documents, and fails when the property is
removed. Each test names the row it covers in its docstring.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
_BACKEND = _ROOT / "mainfiles" / "backend"
_FRONTEND_JS = _ROOT / "mainfiles" / "frontend" / "js"
_ARCHITECTURE = _ROOT / "ARCHITECTURE.md"

# SG-0131: the seven module areas the architecture separates features into.
MODULE_AREAS = {
    "UI": [_FRONTEND_JS / "core", _FRONTEND_JS / "features", _FRONTEND_JS / "shared"],
    "core": [_BACKEND / "api.py", _BACKEND / "config.py", _BACKEND / "database.py", _BACKEND / "domain.py"],
    "provider": [_BACKEND / "providers", _BACKEND / "llm.py"],
    "data": [_BACKEND / "database.py", _BACKEND / "models.py"],
    "agents": [_BACKEND / "agent_runtime", _BACKEND / "code_agent.py", _BACKEND / "teams"],
    "integrations": [_BACKEND / "connectors.py", _BACKEND / "connector_service.py",
                     _BACKEND / "mcp", _BACKEND / "extensions"],
    "test modules": [_ROOT / "tests"],
}

# Placeholder / cryptic stems that are never descriptive file names. The
# conventional shared names (ui, utils, common) are descriptive in context
# and are NOT in this set.
PLACEHOLDER_STEMS = {
    "tmp", "temp", "foo", "bar", "baz", "stuff", "misc", "untitled",
    "scratch", "new", "old", "asdf", "x", "y", "z",
}


def test_module_areas_are_separated():
    """SG-0131: features are separated into UI, core, provider, data, agents,
    integrations and test modules — each area exists at its documented path,
    and the provider layer does not depend on the HTTP layer."""
    for area, paths in MODULE_AREAS.items():
        for path in paths:
            assert path.exists(), f"module area {area!r} missing at {path}"
    test_files = [p for p in (_ROOT / "tests").glob("test_*.py")]
    assert len(test_files) >= 100, f"expected >=100 test modules, found {len(test_files)}"
    providers = _BACKEND / "providers"
    assert any(providers.glob("*.py")), "providers area has no provider modules"
    for module in providers.rglob("*.py"):
        assert "api_routes" not in module.read_text(encoding="utf-8"), (
            f"provider module {module.name} imports the HTTP layer")


def test_centralized_contracts_are_imported_by_routes():
    """SG-0133: centralized contracts and reusable components — the central
    contracts module exists, is imported by the route layer, and exposes the
    shared pagination/run-state/run-store names; the frontend has a shared
    components directory with reusable modules."""
    import sys
    sys.path.insert(0, str(_ROOT / "mainfiles"))
    from backend.contracts import PaginationParams, RunState, run_store  # noqa: E402

    assert PaginationParams is not None and RunState is not None
    assert run_store is not None
    contracts = _BACKEND / "contracts.py"
    assert contracts.exists() and contracts.stat().st_size > 0
    importers = [
        p for p in list((_BACKEND / "api_routes").glob("*.py")) + list(_BACKEND.glob("*.py"))
        if re.search(r"from \.\.?contracts import", p.read_text(encoding="utf-8"))
    ]
    assert len(importers) >= 5, (
        f"expected >=5 modules importing the centralized contracts, found {len(importers)}")
    shared = sorted(p.name for p in (_FRONTEND_JS / "shared").glob("*.js"))
    assert len(shared) >= 5, f"expected >=5 shared frontend modules, found {len(shared)}"
    assert "markdown.js" in shared and "http.js" in shared


def test_module_area_names_are_descriptive():
    """SG-0585: descriptive file and folder names — every module area carries
    its responsibility name, and no module anywhere in the tree uses a
    placeholder or single-character stem."""
    for area, paths in MODULE_AREAS.items():
        for path in paths:
            assert path.exists(), f"module area {area!r} missing at {path}"
            assert len(path.name) >= 3, f"module area {area!r} has a cryptic name: {path.name}"
    bad = []
    scanned = 0
    for base in (_BACKEND, _FRONTEND_JS, _ROOT / "scripts", _ROOT / "tests"):
        assert base.exists(), f"scan base missing: {base}"
        for path in base.rglob("*"):
            if path.is_dir() or "__pycache__" in path.parts:
                continue
            if path.suffix not in {".py", ".js", ".mjs"}:
                continue
            scanned += 1
            stem = path.stem
            if len(stem) < 2 or stem in PLACEHOLDER_STEMS:
                bad.append(str(path.relative_to(_ROOT)))
    assert scanned >= 100, f"expected to scan >=100 modules, scanned {scanned}"
    assert bad == [], f"placeholder/cryptic module names present: {bad}"


def test_architecture_diagram_present():
    """SG-0596: architecture diagrams where useful — ARCHITECTURE.md carries
    the data-flow diagram section with its box-drawing diagram, and the
    code-graph diagram endpoint that generates an architecture diagram IR
    from the code graph is registered in code."""
    text = _ARCHITECTURE.read_text(encoding="utf-8")
    assert "## Data Flow Diagram" in text
    diagram = text.split("## Data Flow Diagram", 1)[1].split("## ", 1)[0]
    assert "┌" in diagram and "│" in diagram and "└" in diagram
    assert "FRONTEND" in diagram and "BACKEND" in diagram
    routes = (_BACKEND / "api_routes" / "code_graph_routes.py").read_text(encoding="utf-8")
    assert '@router.get("/code-graph/diagram")' in routes
