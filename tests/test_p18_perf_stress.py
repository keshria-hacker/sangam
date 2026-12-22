"""Phase 18 P18-PERF-STRESS: measured wins + stress/edge.

Profiled on base a9fcd035 (shared machine, CPU time quoted):
- compare_documents char-level SequenceMatcher: 20 KB docs 0.88 s CPU,
  100 KB docs >60 s (never finished) although the cap allows 2M chars.
- extract_entities e-mail regex quadratic (50k run 2.9 s; the P17
  redaction fix missed this third copy) and unique() O(n^2) list scan
  (10k unique e-mails 0.73 s).
- MCP stdio pump died on any corrupt/non-dict/deep message and on any
  tool result over asyncio's 64 KB line limit, failing every pending
  request as "connection closed".
- hunk-reject / snapshot-restore / memory-note merge overwrote the
  user's file in place: a disk-full mid-write truncated the only copy.
- code-graph cache grew one graph per root forever (RSS).
"""
from __future__ import annotations

import asyncio
import os
import random
import stat
import sys
import time
from difflib import SequenceMatcher
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("TEST_MODE", "1")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


def _doc(sentences: int, seed: int, edit_every: int = 0) -> str:
    rng = random.Random(seed)
    words = [f"word{i}" for i in range(2000)]
    out = []
    for i in range(sentences):
        sent = [rng.choice(words) for _ in range(12)]
        if edit_every and i % edit_every == 0:
            sent[0] = "changed"
        out.append(" ".join(sent).capitalize())
    return ". ".join(out) + "."


# --- document compare: no hang, honest similarity ---------------------------

def test_compare_large_documents_bounded_and_sensible():
    from backend.document_capability import compare_documents

    base = _doc(2000, seed=1)
    edited = _doc(2000, seed=1, edit_every=10)
    start = time.process_time()
    result = compare_documents(base, edited)
    elapsed = time.process_time() - start
    assert elapsed < 2.0, elapsed
    assert result["similarity"] > 0.85, result["similarity"]
    assert result["similarity_method"] == "word-shingles"
    identical = compare_documents(base, base)
    assert identical["similarity"] == 1.0
    disjoint = compare_documents(base, _doc(2000, seed=99))
    assert disjoint["similarity"] < 0.1, disjoint["similarity"]


def test_compare_small_documents_keep_exact_char_ratio(monkeypatch):
    from backend.document_capability import compare_documents

    a = "Alpha beta gamma. Delta epsilon zeta. Eta theta iota."
    b = "Alpha beta gamma. Delta epsilon omega. Eta theta iota."
    result = compare_documents(a, b)
    assert result["similarity_method"] == "exact"
    assert result["similarity"] == round(
        SequenceMatcher(None, a, b).ratio(), 3)
    # Kill switch forces the exact path even past the size threshold.
    monkeypatch.setenv("SANGAM_DOC_COMPARE_EXACT", "1")
    big_a, big_b = _doc(200, seed=2), _doc(200, seed=2, edit_every=5)
    forced = compare_documents(big_a, big_b)
    assert forced["similarity_method"] == "exact"
    assert forced["similarity"] == round(
        SequenceMatcher(None, big_a, big_b).ratio(), 3)


def test_compare_section_overlap_exact_fixture():
    from backend.document_capability import compare_documents

    a = "# Sales\napples oranges pears\n\n# Costs\nrent wages power\n"
    b = "# Sales\napples oranges grapes\n\n# Costs\nrent wages water\n"
    result = compare_documents(a, b)
    rows = {r["section"]: r for r in result["section_overlap"]}
    assert rows["Sales"]["best_match"] == "Sales"
    assert rows["Sales"]["overlap"] == round(2 / 4, 3)
    assert rows["Costs"]["best_match"] == "Costs"


def test_extract_entities_no_quadratic_blowup():
    from backend.document_capability import extract_entities

    start = time.process_time()
    assert extract_entities("a" * 50_000)["emails"] == []
    assert time.process_time() - start < 0.5
    text = " ".join(f"user{i}@example.com" for i in range(30_000))
    text += " user0@example.com user1@example.com"
    start = time.process_time()
    result = extract_entities(text)
    assert time.process_time() - start < 1.0
    assert len(result["emails"]) == 30_000
    assert result["emails"][:2] == ["user0@example.com", "user1@example.com"]


# --- MCP client: corrupt / huge server output -------------------------------

def _mcp_client():
    from backend.mcp.client import MCPClient

    return MCPClient(command=["unused"])


def test_mcp_pump_survives_corrupt_lines_and_still_dispatches():
    client = _mcp_client()
    deep = "[" * 5000 + "]" * 5000
    lines = [
        b"not json at all\n",
        b'["a", "list", "message"]\n',
        b'"just a string"\n',
        (deep + "\n").encode(),
        b'{"id": [1, 2], "result": {}}\n',          # unhashable id
        b'{"id": 99, "error": "plain string"}\n',   # non-dict error
        b'{"id": 1, "result": {"ok": true}}\n',
        b"",
    ]

    class FakeStdout:
        def __init__(self):
            self._lines = iter(lines)

        async def readline(self):
            return next(self._lines)

    async def run():
        future = asyncio.get_running_loop().create_future()
        client._pending[1] = future
        client._proc = SimpleNamespace(stdout=FakeStdout())
        await client._pump_stdio()
        return future

    future = asyncio.run(run())
    assert future.done() and not future.exception()
    assert future.result() == {"ok": True}


def test_mcp_garbage_result_shapes_are_honest_errors():
    from backend.mcp.client import MCPError

    client = _mcp_client()

    async def check(payload, method):
        async def fake_request(*_args, **_kwargs):
            return payload

        client._request = fake_request
        try:
            await getattr(client, method)("tool") \
                if method == "call_tool" else await client.list_tools()
        except MCPError:
            return
        raise AssertionError(f"{method} accepted garbage {payload!r}")

    async def run():
        await check(["not", "a", "dict"], "list_tools")
        await check({"tools": "nope"}, "list_tools")
        await check({"tools": ["nope"]}, "list_tools")
        await check(["not", "a", "dict"], "call_tool")
        await check({"content": "nope"}, "call_tool")
        # Well-formed shapes still work, missing pieces degrade empty.
        async def ok_request(method, _params=None):
            if method == "tools/list":
                return {"tools": [{"name": "t", "description": "d",
                                   "inputSchema": {"type": "object"}}]}
            return {"content": [{"type": "text", "text": "hi"}],
                    "isError": False}

        client._request = ok_request
        tools = await client.list_tools()
        assert [t.name for t in tools] == ["t"]
        assert (await client.call_tool("t")).text == "hi"

    asyncio.run(run())


def test_mcp_large_tool_result_over_64kb_line(tmp_path):
    from backend.mcp.client import MCPClient

    server = tmp_path / "server.py"
    server.write_text(
        "import json, sys\n"
        "for line in sys.stdin:\n"
        "    msg = json.loads(line)\n"
        "    if msg.get('method') == 'initialize':\n"
        "        print(json.dumps({'jsonrpc': '2.0', 'id': msg['id'],\n"
        "              'result': {'serverInfo': {'name': 'fake'}}}), flush=True)\n"
        "    elif msg.get('method') == 'tools/call':\n"
        "        print(json.dumps({'jsonrpc': '2.0', 'id': msg['id'],\n"
        "              'result': {'content': [{'type': 'text',\n"
        "              'text': 'x' * 300000}], 'isError': False}}), flush=True)\n",
        encoding="utf-8")

    async def run():
        client = MCPClient(command=[sys.executable, str(server)],
                           timeout=20)
        try:
            await client.connect()
            result = await client.call_tool("big")
            assert len(result.text) == 300_000
        finally:
            await client.close()

    asyncio.run(run())


# --- atomic overwrite: disk-full must not truncate the only copy ------------

def test_atomic_write_failure_keeps_original_and_no_tmp(tmp_path, monkeypatch):
    from backend import json_store

    target = tmp_path / "code.py"
    target.write_text("original\n", encoding="utf-8")
    target.chmod(0o751)

    def boom(*_args, **_kwargs):
        raise OSError("No space left on device")

    monkeypatch.setattr(json_store.os, "replace", boom)
    try:
        json_store.atomic_write_text(target, "new content\n")
        raise AssertionError("write should have failed")
    except OSError:
        pass
    assert target.read_text(encoding="utf-8") == "original\n"
    assert [p.name for p in tmp_path.iterdir()] == ["code.py"]

    monkeypatch.undo()
    json_store.atomic_write_text(target, "new content\n")
    assert target.read_text(encoding="utf-8") == "new content\n"
    assert stat.S_IMODE(target.stat().st_mode) == 0o751


def test_atomic_write_follows_symlink(tmp_path):
    from backend.json_store import atomic_write_bytes

    real = tmp_path / "real.txt"
    real.write_bytes(b"old")
    link = tmp_path / "link.txt"
    link.symlink_to(real)
    atomic_write_bytes(link, b"new")
    assert link.is_symlink()
    assert real.read_bytes() == b"new"


def test_snapshot_restore_disk_full_keeps_current_file(tmp_path, monkeypatch):
    from backend import run_file_snapshots as snapshots

    workspace = tmp_path / "ws"
    workspace.mkdir()
    target = workspace / "app.py"
    target.write_text("current work\n", encoding="utf-8")
    row = SimpleNamespace(
        path="app.py", existed=True, content=b"pre-run\n",
        too_large=False, size_bytes=8, sha256=None)
    fake_db = SimpleNamespace(execute=None)

    async def execute(_stmt):
        return SimpleNamespace(
            scalars=lambda: SimpleNamespace(all=lambda: [row]))

    fake_db.execute = execute

    def boom(*_args, **_kwargs):
        raise OSError("No space left on device")

    monkeypatch.setattr(snapshots, "atomic_write_bytes", boom)
    result = asyncio.run(snapshots.restore_run_files(
        fake_db, run_id="r1", user_id="u1", workspace_root=workspace))
    assert result["skipped"] and result["skipped"][0]["action"] == "error"
    assert target.read_text(encoding="utf-8") == "current work\n"


def test_notes_merge_disk_full_keeps_keeper_and_duplicates(
        tmp_path, monkeypatch):
    from backend.memory import markdown_notes

    monkeypatch.setenv("SANGAM_MEMORY_NOTES_DIR", str(tmp_path))
    keeper = tmp_path / "2026-01-01-idea.md"
    dupe = tmp_path / "2026-01-02-idea.md"
    keeper.write_text(
        "---\ntype: note\ntitle: Idea\ncreated: 2026-01-01\n---\n\nfirst\n",
        encoding="utf-8")
    dupe.write_text(
        "---\ntype: note\ntitle: Idea\ncreated: 2026-01-02\n---\n\nsecond\n",
        encoding="utf-8")
    original = keeper.read_text(encoding="utf-8")

    def boom(*_args, **_kwargs):
        raise OSError("No space left on device")

    monkeypatch.setattr(markdown_notes, "atomic_write_text", boom)
    try:
        markdown_notes.normalize_memory_notes()
        raise AssertionError("merge should have failed")
    except OSError:
        pass
    assert keeper.read_text(encoding="utf-8") == original
    assert dupe.exists()


def test_notes_list_bounded_read_of_huge_note(tmp_path, monkeypatch):
    from backend.memory import markdown_notes

    monkeypatch.setenv("SANGAM_MEMORY_NOTES_DIR", str(tmp_path))
    (tmp_path / "2026-01-01-big.md").write_text(
        "---\ntype: fact\ntitle: Big\ncreated: 2026-01-01\nsource: x\n"
        "---\n\npreview start " + "y" * 5_000_000, encoding="utf-8")
    notes = markdown_notes.list_memory_notes()
    assert len(notes) == 1
    assert notes[0]["title"] == "Big"
    assert notes[0]["preview"].startswith("preview start")
    assert len(notes[0]["preview"]) <= 300


# --- code-graph cache bound (RSS) --------------------------------------------

def test_code_graph_cache_bounded_lru(tmp_path, monkeypatch):
    from backend import code_graph

    monkeypatch.setenv("SANGAM_CODE_GRAPH_CACHE_MAX", "3")
    code_graph.invalidate_cache()
    def fake_build(_root, max_files=500, progress=None):  # noqa: ARG001
        return {"stats": {"max_files": max_files}, "fingerprint": {},
                "files": 0, "symbols": {}}

    monkeypatch.setattr(code_graph, "build_graph", fake_build)
    roots = []
    for i in range(6):
        root = tmp_path / f"r{i}"
        root.mkdir()
        roots.append(root)
        graph, warning = code_graph.ensure_fresh_graph(root)
        assert graph is not None and warning is None
    assert len(code_graph._CACHE) <= 3
    assert code_graph.cached_graph(roots[-1]) is not None
    assert code_graph.cached_graph(roots[0]) is None
    code_graph.invalidate_cache()
