"""Phase 23 P23-QA-WINDOWS: regression pins for the Windows laptop QA
defects (QA-01..QA-08, OBS-01). See docs/planning/phase23/P23-QA-WINDOWS.md.

The module-level ``backend.config`` import below is itself the QA-01
scenario: conftest must have forced an in-memory DATABASE_URL before this
line ran, or the settings snapshot binds the live database.
"""
from __future__ import annotations

import ast
import importlib.util
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.config import settings  # noqa: E402  (QA-01 scenario import)


def _norm(value) -> str:
    return str(value).replace("\\", "/").lower()


# ------------------------------------------------------------------ QA-01/06
def test_module_level_import_cannot_bind_live_db():
    url = _norm(settings.DATABASE_URL)
    assert "mainfiles/history" not in url, settings.DATABASE_URL
    assert not url.rstrip("/").endswith("history/sangam.db")


def test_feature_flag_overrides_redirected_out_of_mainfiles():
    import backend.feature_flags as ff

    resolved = Path(ff.OVERRIDES_PATH).resolve()
    mainfiles = (_ROOT / "mainfiles").resolve()
    assert mainfiles not in resolved.parents and resolved != mainfiles, (
        f"QA-06: overrides path {resolved} is inside mainfiles/; a live "
        "feature_flags.json would leak into tests"
    )


def _load_root_conftest():
    spec = importlib.util.spec_from_file_location(
        "qa_root_conftest", _ROOT / "conftest.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["qa_root_conftest"] = module
    spec.loader.exec_module(module)
    return module


def test_session_guard_fires_on_sentinel_live_paths(tmp_path):
    """Guard proof with sentinel paths only — no real DB is ever touched."""
    conftest = _load_root_conftest()
    mainfiles = _ROOT / "mainfiles"
    sentinel_db = tmp_path / "mainfiles" / "history" / "sangam.db"
    live_url = f"sqlite+aiosqlite:///{sentinel_db.as_posix()}"
    with pytest.raises(RuntimeError, match="QA-01 guard"):
        conftest._qa_assert_isolated(
            live_url, tmp_path / "feature_flags.json", None, mainfiles)
    # Windows backslash spelling of the same live path.
    with pytest.raises(RuntimeError, match="QA-01 guard"):
        conftest._qa_assert_isolated(
            live_url.replace("/", "\\"),
            tmp_path / "feature_flags.json", None, mainfiles)
    with pytest.raises(RuntimeError, match="QA-06 guard"):
        conftest._qa_assert_isolated(
            "sqlite+aiosqlite://", mainfiles / "feature_flags.json",
            None, mainfiles)
    with pytest.raises(RuntimeError, match="QA-06 guard"):
        conftest._qa_assert_isolated(
            "sqlite+aiosqlite://", tmp_path / "feature_flags.json",
            mainfiles / ".chromadb", mainfiles)
    # Isolated values pass.
    conftest._qa_assert_isolated(
        "sqlite+aiosqlite://", tmp_path / "feature_flags.json",
        tmp_path / "chromadb", mainfiles)
    assert not sentinel_db.exists()  # guard never connects/creates


def test_direct_pytest_run_is_isolated_end_to_end(tmp_path):
    """Simulate Abhishek's direct `pytest` on a real install: a live
    DATABASE_URL + provider key in the environment, a test module that
    imports backend.config at module level. The copied root conftest
    must neutralise both before that import binds."""
    (tmp_path / "conftest.py").write_text(
        (_ROOT / "conftest.py").read_text(encoding="utf-8"),
        encoding="utf-8")
    (tmp_path / "test_probe.py").write_text(
        "from backend.config import settings\n"
        "import backend.feature_flags as ff\n"
        "from pathlib import Path\n\n"
        "def test_isolated():\n"
        "    assert settings.DATABASE_URL == 'sqlite+aiosqlite://', "
        "settings.DATABASE_URL\n"
        "    assert not settings.OPENAI_API_KEY\n"
        "    assert 'mainfiles' not in Path(ff.OVERRIDES_PATH).parts\n",
        encoding="utf-8")
    sentinel = tmp_path / "mainfiles" / "history" / "sangam.db"
    env = dict(os.environ)
    env["DATABASE_URL"] = f"sqlite+aiosqlite:///{sentinel.as_posix()}"
    env["OPENAI_API_KEY"] = "sentinel-live-key"
    env.pop("SANGAM_FEATURE_FLAGS_PATH", None)
    env.pop("CHROMA_DB_PATH", None)
    env["PYTHONPATH"] = str(_ROOT / "mainfiles")
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
         "test_probe.py"],
        cwd=tmp_path, env=env, capture_output=True, text=True,
        encoding="utf-8", timeout=180, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
    assert not sentinel.exists()


def test_conftest_early_env_precedes_backend_import():
    """Static pin: both conftests force DATABASE_URL (and redirect the
    flag overrides) before any backend import, so the class cannot
    regress by reordering."""
    for rel in ("conftest.py", "tests/conftest.py"):
        lines = (_ROOT / rel).read_text(encoding="utf-8").splitlines()
        db_line = next(i for i, line in enumerate(lines)
                       if 'os.environ["DATABASE_URL"] = "sqlite+aiosqlite://"'
                       in line)
        flags_line = next(i for i, line in enumerate(lines)
                          if "SANGAM_FEATURE_FLAGS_PATH" in line)
        tree = ast.parse("\n".join(lines))
        backend_imports = [
            node.lineno - 1 for node in ast.walk(tree)
            if (isinstance(node, ast.ImportFrom)
                and (node.module or "").split(".")[0] == "backend")
            or (isinstance(node, ast.Import)
                and any(a.name.split(".")[0] == "backend"
                        for a in node.names))]
        assert backend_imports, rel
        assert db_line < min(backend_imports), rel
        assert flags_line < min(backend_imports), rel
        text = "\n".join(lines)
        assert "pytest_sessionstart" in text, rel
        assert "_qa_assert_isolated" in text, rel


# --------------------------------------------------------------------- QA-03
def test_no_read_or_write_text_without_encoding():
    """cp1252 trap: on Windows the default encoding cannot decode the
    UTF-8 frontend/docs (index.html fails outright). AST sweep so string
    fixtures mentioning read_text() do not false-positive."""
    offenders = []
    for tree in ("tests", "scripts", "mainfiles/backend"):
        for path in sorted((_ROOT / tree).rglob("*.py")):
            data = path.read_bytes()
            if b"read_text" not in data and b"write_text" not in data:
                continue
            for node in ast.walk(ast.parse(data)):
                if (isinstance(node, ast.Call)
                        and isinstance(node.func, ast.Attribute)
                        and node.func.attr in ("read_text", "write_text")
                        and not any(kw.arg == "encoding"
                                    for kw in node.keywords)):
                    offenders.append(
                        f"{path.relative_to(_ROOT).as_posix()}:"
                        f"{node.lineno} {node.func.attr}")
    assert offenders == [], offenders[:20]


# ------------------------------------------------------------------ QA-02/04/05
def test_no_unix_only_test_imports_or_fork():
    offenders = []
    for path in sorted((_ROOT / "tests").rglob("*.py")):
        data = path.read_bytes()
        if b"resource" not in data and b"fork" not in data:
            continue
        for node in ast.walk(ast.parse(data)):
            # Only the guarded try/except resource import is allowed;
            # it lives in test_performance_cluster.py.
            if (isinstance(node, ast.Import)
                    and any(a.name == "resource" for a in node.names)
                    and path.name != "test_performance_cluster.py"):
                offenders.append(f"{path.name}:{node.lineno}")
            if (isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "get_context"
                    and node.args
                    and isinstance(node.args[0], ast.Constant)
                    and node.args[0].value == "fork"):
                offenders.append(f"{path.name}:{node.lineno} fork")
    assert offenders == [], offenders
    perf = (_ROOT / "tests" / "test_performance_cluster.py").read_text(
        encoding="utf-8")
    assert "except ImportError" in perf and "import resource" in perf


def test_relative_to_always_as_posix_in_tests():
    offenders = []
    for path in sorted((_ROOT / "tests").rglob("*.py")):
        data = path.read_bytes()
        if b"relative_to" not in data:
            continue
        tree = ast.parse(data)
        parents = {child: node for node in ast.walk(tree)
                   for child in ast.iter_child_nodes(node)}
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "relative_to"):
                parent = parents.get(node)
                if not (isinstance(parent, ast.Attribute)
                        and parent.attr == "as_posix"):
                    offenders.append(
                        f"{path.relative_to(_ROOT).as_posix()}:"
                        f"{node.lineno}")
    assert offenders == [], offenders


# --------------------------------------------------------------------- QA-08
def _load_runner():
    spec = importlib.util.spec_from_file_location(
        "qa_runner", _ROOT / "scripts" / "run_isolated_tests.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["qa_runner"] = module
    spec.loader.exec_module(module)
    return module


def test_runner_filesystem_fallback_excludes_live_state(
        tmp_path, monkeypatch):
    runner = _load_runner()
    root = tmp_path / "downloaded-copy"  # no .git anywhere
    (root / "tests").mkdir(parents=True)
    (root / "tests" / "test_ok.py").write_text(
        "def test_ok():\n    assert True\n", encoding="utf-8")
    (root / "mainfiles" / "backend").mkdir(parents=True)
    (root / "mainfiles" / "backend" / "app.py").write_text(
        "x = 1\n", encoding="utf-8")
    # Live state + environments that must never enter the snapshot.
    (root / "mainfiles" / "history").mkdir(parents=True)
    (root / "mainfiles" / "history" / "sangam.db").write_bytes(b"live")
    (root / "mainfiles" / "feature_flags.json").write_text(
        '{"analytics": true}', encoding="utf-8")
    (root / ".env").write_text("OPENAI_API_KEY=live\n", encoding="utf-8")
    (root / ".venv" / "Lib").mkdir(parents=True)
    (root / ".venv" / "pyvenv.cfg").write_text("home=x\n", encoding="utf-8")
    (root / "myenv").mkdir()
    (root / "myenv" / "pyvenv.cfg").write_text("home=x\n", encoding="utf-8")
    (root / "myenv" / "big.py").write_text("x=1\n", encoding="utf-8")
    (root / "test-results").mkdir()
    (root / "test-results" / "log.txt").write_text("x\n", encoding="utf-8")
    (root / "tests" / "__pycache__").mkdir()
    (root / "tests" / "__pycache__" / "x.pyc").write_bytes(b"x")

    monkeypatch.setattr(runner, "ROOT", root)

    def _no_git(*args):
        raise subprocess.CalledProcessError(128, "git")

    monkeypatch.setattr(runner, "git_paths", _no_git)
    snapshot = tmp_path / "snapshot"
    snapshot.mkdir()
    runner.copy_sources(snapshot)
    copied = sorted(p.relative_to(snapshot).as_posix()
                    for p in snapshot.rglob("*") if p.is_file())
    assert copied == ["mainfiles/backend/app.py", "tests/test_ok.py"], copied


# --------------------------------------------------------------------- QA-07
def _load_slop():
    spec = importlib.util.spec_from_file_location(
        "qa_slop", _ROOT / "scripts" / "design-slop-check.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["qa_slop"] = module
    spec.loader.exec_module(module)
    return module


def test_slop_waiver_matches_windows_backslash_path():
    """QA-07 true cause: str(Path) is backslash-separated on Windows,
    waiver files are forward-slash, endswith never matched."""
    slop = _load_slop()
    finding = slop.Finding(
        "SLOP-01", "FAIL", r"mainfiles\frontend\css\style.css", 10,
        "hardcoded colour #fff (.qr-wrap)")
    waiver = slop.Waiver(
        "SLOP-01", "mainfiles/frontend/css/style.css", ".qr-wrap", "qr")
    kept, stale = slop.apply_waivers([finding], [waiver])
    assert kept == [] and stale == []


def test_slop_checker_crlf_tree_still_clean(tmp_path):
    """CRLF hypothesis: a CRLF-converted frontend must give the same
    verdict as LF (it did — CRLF was not the QA-07 cause)."""
    slop = _load_slop()
    css = tmp_path / "mainfiles" / "frontend" / "css"
    js = tmp_path / "mainfiles" / "frontend" / "js"
    css.mkdir(parents=True)
    js.mkdir(parents=True)
    (css / "style.css").write_bytes(
        b":root{--radius-10:10px;--radius-12:12px;}\r\n"
        b".card{border-radius:var(--radius-10);}\r\n")
    (css / "surfaces.css").write_bytes(b".sheet{display:flex;}\r\n")
    (js / "app.js").write_bytes(b"const x = 1;\r\n")
    (tmp_path / "mainfiles" / "frontend" / "index.html").write_bytes(
        b"<html>\r\n<body></body>\r\n</html>\r\n")
    fails, warns, stale, error = slop.run(tmp_path)
    assert error is None and fails == [] and stale == [], (fails, stale)


# -------------------------------------------------------------------- OBS-01
def test_review_graph_orphans_correct_and_not_quadratic():
    from backend.graph_teaching import review_graph

    symbols = {f"f.py#s{i}": {"file": "f.py"} for i in range(4000)}
    edges = [{"from": "file:f.py", "to": f"f.py#s{i}", "type": "contains"}
             for i in range(4000)]
    edges += [{"from": f"f.py#s{i}", "to": f"f.py#s{i + 1}",
               "type": "calls"} for i in range(0, 2000, 2)]
    graph = {"symbols": symbols, "edges": edges,
             "file_nodes": [{"id": "file:f.py", "path": "f.py"}],
             "fingerprint": {"f.py": [1, 1, "x"]}}
    started = time.perf_counter()
    out = review_graph(graph)
    elapsed = time.perf_counter() - started
    orphans = {f["node"] for f in out["findings"]
               if f["type"] == "orphan_node"}
    # s0..s1999 touched by calls (even sources, odd targets); rest orphan.
    assert orphans == {f"f.py#s{i}" for i in range(2000, 4000)}
    # Old quadratic shape: 4000 symbols x 5000 edges rescans; the real
    # graph (7.4k x 28k) took ~19 s. Single pass is milliseconds.
    assert elapsed < 2.0, elapsed


def test_parallel_runner_logs_do_not_collide(tmp_path, monkeypatch):
    runner = _load_runner()
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    monkeypatch.setattr(runner, "copy_sources", lambda snapshot: None)
    monkeypatch.setattr(runner, "test_environment", lambda *args: {})
    logs = []

    def record(snapshot, env, log, args, timeout):
        logs.append(log)
        log.write_text(str(len(logs)), encoding="utf-8")
        return 0

    monkeypatch.setattr(runner, "run_suite", record)
    instant = runner.datetime.now(runner.UTC)
    monkeypatch.setattr(runner, "datetime", type("Clock", (), {"now": lambda zone: instant}))
    monkeypatch.setattr(sys, "argv", ["run_isolated_tests.py"])
    assert runner.main() == runner.main() == 0
    assert [path.read_text(encoding="utf-8") for path in logs] == ["1", "2"]
    monkeypatch.setattr(sys, "argv", ["run_isolated_tests.py", "--tag", "desktop"])
    assert runner.main() == 0
    assert logs[-1].name == "isolated-pytest-desktop.log"
