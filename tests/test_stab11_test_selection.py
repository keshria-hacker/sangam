"""Stabilisation batch 11 (D-STAB11-2, R1b): tests for the change-aware
test selector ``scripts/select-affected-tests.py``.

Strategy: build a small fixture repo (a few Python files + a JS module
+ e2e files) and run the real ``build_graph`` + ``select`` over it —
the same code path as the real CLI, without the ~3-minute full-tree
graph build. The full-tree demonstration (batch-10 diff + synthetic
change set, byte-identical repeat runs, --graph cache reuse) is done
outside the suite and recorded in docs/planning/RESUME.md.

Non-vacuity: on the stashed batch-10 baseline the selector script does
not exist, so this file fails at import there.
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.code_graph import build_graph  # noqa: E402

_SPEC = importlib.util.spec_from_file_location(
    "select_affected_tests",
    _ROOT / "scripts" / "select-affected-tests.py")
assert _SPEC is not None and _SPEC.loader is not None
_SELECTOR = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_SELECTOR)


def _fixture_repo(tmp_path: Path) -> Path:
    (tmp_path / "mainfiles" / "backend").mkdir(parents=True)
    (tmp_path / "tests" / "e2e").mkdir(parents=True)
    (tmp_path / "mainfiles" / "frontend" / "js").mkdir(parents=True)
    (tmp_path / "mainfiles" / "backend" / "a.py").write_text(
        "def foo():\n    return 1\n\n\ndef bar():\n    return 2\n", encoding="utf-8")
    (tmp_path / "mainfiles" / "backend" / "b.py").write_text(
        "from backend.a import foo\n\n\ndef use_foo():\n    return foo()\n", encoding="utf-8")
    (tmp_path / "tests" / "test_a.py").write_text(
        "from backend.a import foo\n\n\ndef test_foo():\n    assert foo() == 1\n", encoding="utf-8")
    (tmp_path / "tests" / "test_b.py").write_text(
        "from backend.b import use_foo\n\n\ndef test_use_foo():\n    assert use_foo() == 1\n", encoding="utf-8")
    (tmp_path / "tests" / "test_unrelated.py").write_text(
        "def test_nothing():\n    assert True\n", encoding="utf-8")
    (tmp_path / "mainfiles" / "frontend" / "js" / "widget.js").write_text(
        "export function renderWidget() { return 1; }\n", encoding="utf-8")
    (tmp_path / "tests" / "e2e" / "verify_widget.py").write_text(
        "# exercises mainfiles/frontend/js/widget.js\n", encoding="utf-8")
    return tmp_path


def test_select_picks_callers_and_importers(tmp_path):
    root = _fixture_repo(tmp_path)
    graph = build_graph(root, max_files=5000)
    result = _SELECTOR.select(["mainfiles/backend/a.py"], graph, root)
    selected = result["selected"]
    assert "tests/test_a.py" in selected  # imports a + calls foo
    assert "tests/test_b.py" in selected  # calls foo transitively via b.use_foo
    assert "tests/test_unrelated.py" not in selected
    assert result["unmapped"] == {}


def test_select_changed_test_selects_itself(tmp_path):
    root = _fixture_repo(tmp_path)
    graph = build_graph(root, max_files=5000)
    result = _SELECTOR.select(["tests/test_unrelated.py"], graph, root)
    assert list(result["selected"]) == ["tests/test_unrelated.py"]


def test_select_js_maps_to_referencing_e2e(tmp_path):
    root = _fixture_repo(tmp_path)
    graph = build_graph(root, max_files=5000)
    result = _SELECTOR.select(["mainfiles/frontend/js/widget.js"], graph, root)
    assert "tests/e2e/verify_widget.py" in result["selected"]
    assert result["unmapped"] == {}


def test_select_unmapped_file_is_reported_not_guessed(tmp_path):
    root = _fixture_repo(tmp_path)
    graph = build_graph(root, max_files=5000)
    result = _SELECTOR.select(["mainfiles/backend/a.py",
                               "assets/logo.png"], graph, root)
    assert result["unmapped"] == {"assets/logo.png":
                                  "no mapping rule for this file type"}
    assert "tests/test_a.py" in result["selected"]


def test_select_is_deterministic(tmp_path):
    root = _fixture_repo(tmp_path)
    graph = build_graph(root, max_files=5000)
    changed = ["mainfiles/backend/a.py", "mainfiles/backend/b.py"]
    first = _SELECTOR.select(changed, graph, root)
    second = _SELECTOR.select(changed, graph, root)
    assert json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)


def test_select_stats_shape(tmp_path):
    root = _fixture_repo(tmp_path)
    graph = build_graph(root, max_files=5000)
    result = _SELECTOR.select(["mainfiles/backend/b.py"], graph, root)
    assert result["stats"]["changed"] == 1
    assert result["stats"]["selected"] == len(result["selected"])
    assert result["stats"]["graph_symbols"] > 0
