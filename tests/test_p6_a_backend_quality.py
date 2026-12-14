"""P6-A: api.py facade re-export shadowing (F811) + dead httpx imports.

Three route modules each define ``get_run``/``list_runs`` (runs, security,
workflows) and two define ``create_run`` (security, data-analysis). The
facade imported all of them under the same names, so only the last import
survived as ``backend.api.<name>`` and the rest were silently shadowed.
No importer in the repo used ``backend.api.get_run``/``list_runs``/
``create_run`` (audited), but the shadowing made the facade lie about what
it re-exports. Fix: keep the historically surviving unqualified bindings
(workflows ``get_run``/``list_runs``, data-analysis ``create_run``) and
expose every shadowed handler under a qualified alias.

P5-B's shared ``http_client.async_client`` also left ``import httpx``
unused in gotify/notify_channels/typed_decisions and as a dead
availability probe in tools/builtin (httpx is already required at import
time via ``backend.http_client``).
"""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API_PY = ROOT / "mainfiles" / "backend" / "api.py"


def test_facade_unqualified_bindings_preserved():
    from backend import api
    from backend.api_routes import data_analysis_routes, workflows_routes

    # The bindings that survived shadowing before P6-A stay the same objects.
    assert api.get_run is workflows_routes.get_run
    assert api.list_runs is workflows_routes.list_runs
    assert api.create_run is data_analysis_routes.create_run


def test_facade_qualified_aliases_reach_shadowed_handlers():
    from backend import api
    from backend.api_routes import (
        data_analysis_routes,
        runs_routes,
        security_routes,
        workflows_routes,
    )

    assert api.runs_get_run is runs_routes.get_run
    assert api.runs_list_runs is runs_routes.list_runs
    assert api.security_get_run is security_routes.get_run
    assert api.security_list_runs is security_routes.list_runs
    assert api.security_create_run is security_routes.create_run
    assert api.workflows_get_run is workflows_routes.get_run
    assert api.workflows_list_runs is workflows_routes.list_runs
    assert api.data_analysis_create_run is data_analysis_routes.create_run
    # Distinct handlers, not one object aliased everywhere.
    assert len({id(api.runs_get_run), id(api.security_get_run),
                id(api.workflows_get_run)}) == 3


def test_facade_has_no_duplicate_imported_names():
    tree = ast.parse(API_PY.read_text(encoding="utf-8"))
    seen: dict[str, int] = {}
    duplicates = []
    for node in tree.body:
        if isinstance(node, ast.Import):
            names = [a.asname or a.name.split(".")[0] for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [a.asname or a.name for a in node.names]
        else:
            continue
        for name in names:
            if name in seen:
                duplicates.append(name)
            seen[name] = node.lineno
    assert duplicates == []


def test_shadowed_routes_still_registered():
    from backend import api

    paths = {getattr(route, "path", None) for route in api.router.routes}
    assert "/runs" in paths
    assert "/runs/{run_id}" in paths
    assert "/security/runs" in paths
    assert "/security/runs/{run_id}" in paths
    assert "/workflows/{workflow_id}/runs" in paths
    assert "/workflows/{workflow_id}/runs/{run_id}" in paths
    assert "/data-analysis/runs" in paths


def test_dead_httpx_imports_removed():
    from backend import gotify, notify_channels, typed_decisions
    from backend.tools import builtin

    for module in (gotify, notify_channels, typed_decisions, builtin):
        assert not hasattr(module, "httpx"), module.__name__


def test_app_name_default_is_sangam():
    from backend.config import Settings

    assert Settings.model_fields["APP_NAME"].default == "Sangam"
