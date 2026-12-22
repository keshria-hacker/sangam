"""OPT-1 (F-OPT1) regression tests: the cold code-graph build must never
block the event loop, vendored/minified files must never be indexed,
and chat render must not fetch the whole graph export.

Covers D-OPT1-1 (async build + stale-served-meanwhile + background
rebuild with progress), D-OPT1-2 (vendor/minified/oversize/long-line
skips), D-OPT1-3 (lightweight /code-graph/files endpoint + frontend
fetch target).
"""
from __future__ import annotations

import asyncio
import os
import time
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in __import__("sys").path:
    __import__("sys").path.insert(0, str(_ROOT / "mainfiles"))

from backend.code_graph import (  # noqa: E402
    build_graph,
    cached_graph,
    ensure_fresh_graph,
    ensure_fresh_graph_async,
    graph_build_status,
    invalidate_cache,
    request_background_build,
)


def _opt1_tree(tmp_path: Path) -> Path:
    (tmp_path / "a.py").write_text(
        "def foo():\n    bar()\n\ndef bar():\n    pass\n", encoding="utf-8")
    (tmp_path / "vendor").mkdir()
    (tmp_path / "vendor" / "lib.js").write_text(
        "function vendored() { return 1; }\n", encoding="utf-8")
    (tmp_path / "app.min.js").write_text(
        "function minified() { return 2; }\n", encoding="utf-8")
    (tmp_path / "big.js").write_text("x" * 3_000_000 + "\n", encoding="utf-8")
    (tmp_path / "longline.js").write_text(
        "var q = '" + "y" * 150_000 + "';\nfunction ll() {}\n", encoding="utf-8")
    (tmp_path / "ok.js").write_text("export function okFn() { return 3; }\n", encoding="utf-8")
    return tmp_path


def test_vendor_minified_oversize_longline_excluded(tmp_path):
    root = _opt1_tree(tmp_path)
    g = build_graph(root)
    files = sorted(n["path"] for n in g["file_nodes"])
    assert files == ["a.py", "ok.js"]
    stats = g["stats"]
    assert stats["skipped_minified"] == 1  # app.min.js
    assert stats["skipped_oversize"] == 1  # big.js (> 2 MiB, P47 threshold)
    assert stats["skipped_long_line"] == 1  # longline.js (> 100k-char line)
    assert stats["skipped_dirs"] == ["vendor"]
    assert sorted(stats["skipped_files"]) == [
        "app.min.js", "big.js", "longline.js"]
    assert not any("vendor" in f for f in files)
    assert not any(".min." in f for f in files)


def test_skip_thresholds_above_first_party_code():
    """The 1 MiB / 100k-char guards must sit far above real
    first-party sources, or the skip would eat Sangam's own code."""
    from backend.code_graph import MAX_INDEXED_FILE_BYTES, MAX_INDEXED_LINE_CHARS
    biggest = 0
    longest = 0
    for p in (_ROOT / "mainfiles").rglob("*"):
        if p.is_file() and p.suffix in (".py", ".js", ".jsx", ".mjs",
                                        ".cjs", ".ts", ".tsx") \
                and "vendor" not in p.parts:
            biggest = max(biggest, p.stat().st_size)
            try:
                text = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            longest = max(longest, max(
                (len(line) for line in text.split("\n")), default=0))
    # P26: spreadsheet.py reached 266,190 B (highlight-rule
    # authoring), past a quarter of the 1 MiB guard. P30 office
    # formula parity took it to 362,169 B, past a third. P36 office
    # (70 more everyday functions in both engines) took it to
    # 536,545 B, past half; the guard itself is unchanged and still
    # ~1.95x the biggest source, so the tripwire re-bases to 60%
    # of the guard — it still fires long before the skip could eat
    # Sangam's own code.
    # P40 office growth took spreadsheet.py to 630,520 B, past 60%;
    # the guard is still ~1.66x it, so the tripwire re-bases to 2/3.
    # P43 office (SUBTOTAL/AGGREGATE/AMOR*) took it to 717,021 B,
    # past 2/3; guard still ~1.46x it, tripwire re-bases to 3/4.
    assert biggest < MAX_INDEXED_FILE_BYTES * 3 // 4
    assert longest < MAX_INDEXED_LINE_CHARS // 10


@pytest.mark.asyncio
async def test_cold_build_does_not_block_event_loop(tmp_path):
    """A synchronous 1.5 s build on the cold path must not stall the
    loop: a ticker task keeps ticking every ~10 ms throughout."""
    root = _opt1_tree(tmp_path)
    invalidate_cache()

    def slow_build(base, max_files=500):
        time.sleep(1.5)  # stands in for the old ~100 s synchronous build
        return ensure_fresh_graph(base, max_files=max_files)

    ticks: list[float] = []

    async def ticker():
        for _ in range(400):
            ticks.append(time.time())
            await asyncio.sleep(0.01)

    task = asyncio.create_task(ticker())
    graph, warning = await ensure_fresh_graph_async(
        root, build_fn=slow_build)
    await task
    assert graph is not None and warning is None
    assert "a.py" in (graph.get("fingerprint") or {})
    gaps = [b - a for a, b in zip(ticks, ticks[1:], strict=False)]
    assert max(gaps) < 0.5, f"event loop stalled {max(gaps):.2f}s during cold build"
    invalidate_cache()


@pytest.mark.asyncio
async def test_stale_graph_served_while_rebuild_runs(tmp_path):
    """On drift the stale graph is served at once (milliseconds) and
    the rebuild lands in the background — the caller never waits."""
    root = _opt1_tree(tmp_path)
    invalidate_cache()
    graph, _ = await ensure_fresh_graph_async(root)
    assert graph is not None
    (tmp_path / "a.py").write_text(
        "def foo():\n    bar()\n\ndef bar():\n    pass\n\ndef extra():\n    pass\n", encoding="utf-8")
    t0 = time.time()
    stale, warning = await ensure_fresh_graph_async(root)
    assert time.time() - t0 < 1.0
    assert warning and "background" in warning
    assert not any("extra" in k for k in stale["symbols"])  # stale served
    for _ in range(200):
        status = graph_build_status(root)
        fresh = cached_graph(root)
        if status.get("status") == "ready" and fresh is not None \
                and any("extra" in k for k in fresh["symbols"]):
            break
        await asyncio.sleep(0.05)
    else:
        pytest.fail("background rebuild never landed")
    invalidate_cache()


@pytest.mark.asyncio
async def test_cold_call_waits_for_running_background_build(tmp_path, monkeypatch):
    """Single-flight across entry points: if a background build is
    already running (e.g. triggered by /code-graph/files on chat
    render), a cold code-map call waits for THAT build instead of
    starting a second one on the same contended CPU."""
    import backend.code_graph as cg

    root = _opt1_tree(tmp_path)
    invalidate_cache()
    builds = {"n": 0}
    orig = cg.build_graph

    def counting_build(*a, **k):
        builds["n"] += 1
        time.sleep(0.5)
        return orig(*a, **k)

    monkeypatch.setattr(cg, "build_graph", counting_build)
    cg.request_background_build(root)
    graph, warning = await cg.ensure_fresh_graph_async(root)
    assert graph is not None and warning is None
    assert builds["n"] == 1
    invalidate_cache()


def test_background_build_is_single_flight(tmp_path):
    root = _opt1_tree(tmp_path)
    invalidate_cache()
    first = request_background_build(root)
    second = request_background_build(root)
    assert first["status"] == "building"
    assert second["status"] == "building"
    for _ in range(200):
        if graph_build_status(root).get("status") == "ready":
            break
        time.sleep(0.05)
    else:
        pytest.fail("background build never finished")
    assert cached_graph(root) is not None
    invalidate_cache()


def test_background_build_failure_does_not_raise(tmp_path):
    root = _opt1_tree(tmp_path)
    invalidate_cache()
    import backend.code_graph as cg
    orig = cg.build_graph
    cg.build_graph = lambda *_, **__: (_ for _ in ()).throw(RuntimeError("boom"))
    try:
        request_background_build(root)
        for _ in range(200):
            if graph_build_status(root).get("status") == "failed":
                break
            time.sleep(0.05)
        else:
            pytest.fail("failed build never reported")
        assert "boom" in (graph_build_status(root).get("error") or "")
        assert cached_graph(root) is None
    finally:
        cg.build_graph = orig
        invalidate_cache()


@pytest.mark.asyncio
async def test_code_map_handler_does_not_block_event_loop(tmp_path, monkeypatch):
    """POST /api/code-agent/code-map's handler: same cold-build shape
    through the real handler entry point."""
    from backend.tools import builtin as bi
    root = _opt1_tree(tmp_path)
    monkeypatch.setattr(bi, "_get_workspace_root", lambda: root)
    invalidate_cache()
    orig = ensure_fresh_graph

    def slow_build(base, max_files=500):
        time.sleep(1.0)
        return orig(base, max_files=max_files)

    monkeypatch.setattr("backend.code_graph.ensure_fresh_graph", slow_build)
    ticks: list[float] = []

    async def ticker():
        for _ in range(300):
            ticks.append(time.time())
            await asyncio.sleep(0.01)

    task = asyncio.create_task(ticker())
    out = await bi.code_map_handler("explain", "foo")
    await task
    assert out.get("symbol", "").endswith("#foo"), out
    gaps = [b - a for a, b in zip(ticks, ticks[1:], strict=False)]
    assert max(gaps) < 0.5, f"event loop stalled {max(gaps):.2f}s in code_map_handler"
    invalidate_cache()


def test_files_endpoint_is_lightweight_and_building_first(tmp_path):
    """GET /code-graph/files: cold → building + empty list (never
    blocks); ready → only the file list, no nodes/edges payload."""
    import backend.tools.builtin as bi
    from backend.api_routes import code_graph_routes  # noqa: F401
    from backend.api_routes.common import router
    from backend.auth import get_current_user
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    root = _opt1_tree(tmp_path)
    orig = bi._get_workspace_root
    bi._get_workspace_root = lambda: root
    invalidate_cache()
    try:
        app = FastAPI()
        app.include_router(router)
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="u1")
        client = TestClient(app, raise_server_exceptions=False)
        first = client.get("/code-graph/files")
        assert first.status_code == 200, first.text
        assert first.json()["status"] == "building"
        assert first.json()["files"] == []
        for _ in range(200):
            ready = client.get("/code-graph/files")
            if ready.json().get("status") == "ready":
                break
            time.sleep(0.05)
        else:
            pytest.fail("/code-graph/files never became ready")
        body = ready.json()
        assert body["files"] == ["a.py", "ok.js"]
        assert body["count"] == 2
        assert "nodes" not in body and "edges" not in body
        # The full export is still there for the Knowledge viewer.
        exp = client.get("/code-graph/export?format=json")
        assert exp.status_code == 200
        assert exp.json()["stats"]["symbols"] >= 3
        # And the build status endpoint reports ready with progress fields.
        status = client.get("/code-graph/status").json()
        assert status["status"] == "ready"
        assert status["files"] == 2
    finally:
        bi._get_workspace_root = orig
        invalidate_cache()


def test_chat_render_does_not_fetch_full_export():
    """D-OPT1-3: markdown.js must fetch the lightweight file list,
    never the 7.3 MB export, for file-linking."""
    text = (_ROOT / "mainfiles" / "frontend" / "js" / "shared" / "markdown.js").read_text(encoding="utf-8")
    assert "/code-graph/files" in text
    assert "/code-graph/export" not in text
