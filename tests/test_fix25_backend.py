"""FIX25-BE hunt — backend/reliability/memory/performance.

6 defect groups fixed:

1. mDNS: a compression pointer to itself spun _decode_name forever
   at 100% CPU in the listener thread (one crafted LAN packet killed
   discovery); peer registry/IP lists/TXT were unbounded and expired
   peers were never deleted; A-record attach was quadratic; PTR
   targets decoded in rdata isolation mangled compressed suffixes.
2. Hook approval queue: decided/fallback history appended forever
   (unbounded store file, O(n) rewrite+scan per mutation); corrupt
   created_at crashed construction; nested payload containers
   bypassed every field cap; deeply-nested stdin JSON raised
   RecursionError past the never-block guard.
3. Embeddings: a batch with more distinct texts than the LRU cache
   (indexing a >1024-chunk document) evicted its own early texts
   then KeyError'd on return — whole document unindexed; empty
   batch crashed concatenate; full texts retained as cache keys
   made the cache unbounded; typo'd env knob crashed import;
   singleton construction raced.
4. TaskGraph/plan_tool_calls: recursive cycle/depth checks hit
   RecursionError on long chains; execution_order was quadratic;
   depends_on as a string iterated per character.
5. Night mining: marker_lines scanned/cleaned every line of every
   body to slice [:5]; _clean collapsed+redacted multi-MB text to
   truncate it to 200 chars.
6. Agent-runtime routes: sandbox/verify ran git/worktree and a
   300 s-timeout test subprocess inline on the event loop, freezing
   the whole app; detect_test_command crashed on a package.json
   that parses to a non-object and read workspace files unbounded.
"""
from __future__ import annotations

import json
import struct
import time

import pytest


# ---------------------------------------------------------------- 1 mDNS
def test_mdns_pointer_loop_packet_is_ignored_not_hung():
    from backend.mdns import build_sangam_local_response, parse_mdns_packet

    # Question name = compression pointer to itself (offset 12).
    pkt = struct.pack(">HHHHHH", 0, 0, 1, 0, 0, 0) + bytes([0xC0, 12, 0, 1, 0, 1])
    started = time.monotonic()
    assert parse_mdns_packet(pkt) == []
    assert build_sangam_local_response(pkt, ["192.168.1.2"]) is None
    assert time.monotonic() - started < 2
    # Pointer cycle 12 -> 14 -> 12, truncated pointer, reserved label.
    cyc = struct.pack(">HHHHHH", 0, 0, 1, 0, 0, 0) + bytes(
        [0xC0, 14, 0xC0, 12, 0, 1, 0, 1])
    assert parse_mdns_packet(cyc) == []
    trunc = struct.pack(">HHHHHH", 0, 0, 1, 0, 0, 0) + bytes([0xC0])
    assert parse_mdns_packet(trunc) == []
    reserved = struct.pack(">HHHHHH", 0, 0, 1, 0, 0, 0) + bytes([0x80, 65, 0, 1])
    assert parse_mdns_packet(reserved) == []


def test_mdns_roundtrip_and_compressed_ptr_target():
    from backend.mdns import build_announcement, parse_mdns_packet

    peers = parse_mdns_packet(
        build_announcement("Sangam-test", 8765, ["192.168.1.5"]))
    assert len(peers) == 1
    assert peers[0]["instance"] == "Sangam-test"
    assert peers[0]["port"] == 8765
    assert peers[0]["ips"] == ["192.168.1.5"]


def test_mdns_peers_pruned_and_capped():
    from backend.mdns import MdnsAdvertiser, _Peer

    adv = MdnsAdvertiser(8765, ips=["127.0.0.1"], hostname="host")
    now = time.time()
    for i in range(300):
        adv._peers[f"peer-{i}"] = _Peer(
            instance=f"peer-{i}", last_seen=now - 10_000)
    assert adv.visible_peers() == []
    assert adv._peers == {}  # expired deleted, not just filtered


# ------------------------------------------------------- 2 hook queue
def test_hook_queue_history_bounded_pending_kept(tmp_path):
    from backend.hook_monitor import MAX_HISTORY, ApprovalQueue

    path = tmp_path / "q.json"
    path.write_text(json.dumps([
        {"id": f"hq-old-{i}", "status": "decided", "decision": "allow",
         "command_preview": f"cmd {i}", "created_at": 1700000000 + i}
        for i in range(MAX_HISTORY + 500)]), encoding="utf-8")
    queue = ApprovalQueue(path)
    queue.enqueue("s", "claude", "Bash", "fresh")
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert len(stored) <= MAX_HISTORY + 5
    assert stored[-1]["command_preview"] == "fresh"
    # Drain the seeded pending-free queue head for the FIFO check.
    head = queue.head()
    assert head is not None and queue.decide(head.id, "allow")["ok"]
    # Head/FIFO still works after pruning.
    first = queue.enqueue("s", "claude", "Bash", "one")
    second = queue.enqueue("s", "claude", "Bash", "two")
    assert queue.head().id == first.id
    assert queue.decide(first.id, "deny")["ok"]
    assert queue.get(first.id).decision == "deny"
    assert queue.head().id == second.id


def test_hook_queue_corrupt_store_starts_empty(tmp_path):
    from backend.hook_monitor import ApprovalQueue, relay_stdin_line

    path = tmp_path / "q.json"
    path.write_text(json.dumps(
        [{"id": "hq-1", "created_at": "soon", "status": "pending"}]), encoding="utf-8")
    assert ApprovalQueue(path).pending() == []
    path.write_text(json.dumps([{"id": "hq-1", "created_at": "1e999"}]), encoding="utf-8")
    assert ApprovalQueue(path).pending() == []
    path.write_text("[" * 50000 + "]" * 50000, encoding="utf-8")
    assert ApprovalQueue(path).pending() == []
    # Never-block relay: deeply nested line is no-opinion, not a crash.
    deep = "[" * 50000 + "]" * 50000
    assert relay_stdin_line(deep, ApprovalQueue())["decision"] == "no-opinion"


def test_hook_cap_fields_drops_nested_containers():
    from backend.hook_monitor import cap_fields

    capped = cap_fields({"tool": "Bash", "blob": ["x" * 100000],
                         "nested": {"a": "y" * 100000}, "n": 3})
    assert capped == {"tool": "Bash", "n": 3}
    assert cap_fields("not a dict") == {}


# ---------------------------------------------------------- 3 embeddings
def test_embedding_env_knob_tolerates_garbage(monkeypatch):
    import backend.embeddings as emb

    monkeypatch.setenv("SANGAM_EMBED_THREADS", "two")
    assert emb._env_int("SANGAM_EMBED_THREADS", 2, 1, 64) == 2
    monkeypatch.setenv("SANGAM_EMBED_CACHE_SIZE", "999999999")
    assert emb._env_int("SANGAM_EMBED_CACHE_SIZE", 1024, 0, 65536) == 65536


def test_embedding_batch_larger_than_cache_no_keyerror():
    pytest.importorskip("chromadb")
    pytest.importorskip("numpy")
    import numpy as np

    from backend.embeddings import _ef_class

    ef = object.__new__(_ef_class())
    # Minimal instance state __call__ touches.
    import threading
    from collections import OrderedDict

    ef._cache = OrderedDict()
    ef._cache_size = 8
    ef._lock = threading.Lock()
    ef.cache_hits = 0
    ef.cache_misses = 0
    ef._download_model_if_not_exists = lambda: None
    calls = []

    def fake_forward(texts, batch_size=32):
        calls.append(list(texts))
        return np.array([[float(len(t)), 1.0] for t in texts],
                        dtype=np.float32)

    real_forward = ef._forward
    ef._forward = fake_forward
    texts = [f"text-{i}" for i in range(50)] + ["text-0", "x" * 5000]
    out = ef(texts)
    assert len(out) == len(texts)
    assert out[0][0] == len("text-0")
    assert len(ef._cache) <= 8
    assert "x" * 5000 not in ef._cache  # over-long key not retained
    # Empty forward no longer crashes concatenate (embed_texts and
    # __call__ both guard empty input before this).
    assert real_forward([]).shape == (0, 384)
    # Duplicates embed once.
    calls.clear()
    ef(["dup", "dup", "dup"])
    assert calls == [["dup"]]


# ------------------------------------------------- 4 task graph/planner
def test_task_graph_long_chain_iterative_and_linear():
    from backend.agent_runtime.loop import plan_tool_calls
    from backend.agent_runtime.orchestration import TaskGraph

    n = 20000
    tasks = [{"id": f"t{i}", "title": "x",
              "depends_on": [f"t{i-1}"] if i else []} for i in range(n)]
    started = time.monotonic()
    graph = TaskGraph(tasks)
    assert graph.execution_order() == [f"t{i}" for i in range(n)]
    assert time.monotonic() - started < 5
    calls = [{"id": f"c{i}", "name": "x",
              "reads": [f"c{i-1}"] if i else []} for i in range(n)]
    groups = plan_tool_calls(calls)
    assert len(groups) == n and groups[-1][0].id == f"c{n-1}"


def test_task_graph_shapes_and_cycle_plain():
    from backend.agent_runtime.loop import plan_tool_calls
    from backend.agent_runtime.orchestration import TaskGraph

    graph = TaskGraph([{"id": "a", "title": "A"},
                       {"id": "b", "title": "B", "depends_on": "a"}])
    assert graph.execution_order() == ["a", "b"]
    with pytest.raises(ValueError, match="depends_on"):
        TaskGraph([{"id": "a", "depends_on": {"b": 1}}])
    with pytest.raises(ValueError, match="cycle"):
        TaskGraph([{"id": "a", "depends_on": ["b"]},
                   {"id": "b", "depends_on": ["a"]}])
    with pytest.raises(ValueError, match="cycle"):
        plan_tool_calls([{"id": "a", "reads": ["b"]},
                         {"id": "b", "reads": ["a"]}])
    # Level order preserved: sorted within level.
    graph = TaskGraph([{"id": "z"}, {"id": "a"},
                       {"id": "m", "depends_on": ["a", "z"]}])
    assert graph.execution_order() == ["a", "z", "m"]


# -------------------------------------------------------- 5 night mining
def test_marker_lines_early_stop_and_bounded():
    from backend.night_mining import marker_lines

    body = "\n".join(f"TODO: task number {i}" for i in range(100000))
    started = time.monotonic()
    assert marker_lines(body, limit=5) == [
        f"task number {i}" for i in range(5)]
    assert time.monotonic() - started < 2
    lines = marker_lines(
        "- [ ] open box\n- [x] closed box\nTODO: do it\n"
        "Idea: a thought\njust prose\nNext - later step")
    assert lines == ["open box", "do it", "a thought", "later step"]
    # One giant line does not blow up cleaning.
    assert marker_lines("TODO: " + "word " * 200000, limit=5)


# --------------------------------------------- 6 sandbox detect/off-loop
def test_detect_test_command_corrupt_package_json(tmp_path):
    from backend.agent_runtime.sandbox import detect_test_command

    (tmp_path / "package.json").write_text("[]", encoding="utf-8")
    assert detect_test_command(tmp_path)["command"] is None
    (tmp_path / "package.json").write_text('{"scripts": ["test"]}', encoding="utf-8")
    assert detect_test_command(tmp_path)["command"] is None
    (tmp_path / "package.json").write_text(
        '{"scripts": {"test": "vitest"}}', encoding="utf-8")
    assert detect_test_command(tmp_path)["command"] == ["npm", "test"]


def test_runtime_verify_runs_off_event_loop():
    """The route must hand the subprocess gate to the threadpool."""
    import inspect

    from backend.api_routes import agent_runtime_routes as routes

    source = inspect.getsource(routes.runtime_verify)
    assert "run_in_threadpool" in source
    source = inspect.getsource(routes.runtime_sandbox)
    assert "run_in_threadpool" in source
