"""Phase 22 P22-PERF-STRESS: cold-start adapter sharing + stress/edge.

Profiled first (base 807fb3b5, shared machine, CPU time):
- ``import backend.main`` ~3.9 s CPU, breadth-bound. The adapter
  cache key included the field ``alias`` (848 adapters), but pydantic
  drops a standalone field's alias/validation_alias/
  serialization_alias when building the TypeAdapter (core-schema
  metadata is empty) — 199 of those adapters differ only by alias.
  ``get_path_param_names`` also re-ran its regex 3,883 times for
  1,176 distinct paths.
- Everyday extract: phone suffix-dedupe scanned every number seen so
  far and collection ran far past the 500 cap — 4,000 distinct
  numbers (72 KB, cap is 2M chars) cost 1.74 s CPU, quadratic.
- ``check_no_repetition`` counted repeats with ``list.count`` per
  distinct sentence/paragraph and normalised everything twice:
  8,000 distinct sentences (423 KB) cost ~1.0 s CPU, quadratic.
- Agent ``write_file``/``edit_file`` overwrote user files
  truncate-first (disk-full loses the only copy) and ``edit_file``
  let OSError escape instead of the plain ``{error}`` shape.
- Hive stores crashed on wrong-shape / non-UTF-8 / deeply-nested
  JSON instead of degrading, and re-creating an agent whose registry
  entry was lost truncated its existing memory/identity/cursor.
- ``LocalArtifactStore.save`` overwrote in place, truncate-first.
"""
import asyncio
import json
import os
import sys
import time
from pathlib import Path

import pytest

os.environ.setdefault("TEST_MODE", "1")

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


# ------------------------------------------------------- cold-start caches

def test_adapter_shared_across_alias_only_difference():
    import backend.api  # noqa: F401 — installs the caches
    from fastapi._compat.v2 import ModelField
    from pydantic.fields import FieldInfo

    def field(name, **kw):
        info = FieldInfo(annotation=int, default=5, **kw)
        return ModelField(field_info=info, name=name)

    a = field("p22_alpha", alias="p22_alpha")
    b = field("p22_beta", alias="p22_beta")
    # Same adapter (alias is dropped by pydantic for a standalone
    # field), but each field keeps its own alias/default/validation.
    assert a._type_adapter is b._type_adapter
    assert a.alias == "p22_alpha" and b.alias == "p22_beta"
    assert a.validate("7") == (7, []) and b.validate("8") == (8, [])
    assert a.get_default() == b.get_default() == 5
    # A description DOES reach the core schema, so it must not merge.
    c = field("p22_gamma", alias="p22_gamma", description="Gamma field")
    assert c._type_adapter is not a._type_adapter
    # A different default must not merge either.
    d = ModelField(
        field_info=FieldInfo(annotation=int, default=6, alias="p22_delta"),
        name="p22_delta")
    assert d._type_adapter is not a._type_adapter
    assert d.get_default() == 6


def test_path_param_names_cached_and_mutation_safe():
    import backend.api  # noqa: F401 — installs the caches
    import fastapi.dependencies.utils as dep_utils
    from backend.field_adapter_cache import cache_stats

    before = cache_stats().get("path_params", 0)
    first = dep_utils.get_path_param_names("/p22/{item_id}/sub/{sub_id}")
    assert first == {"item_id", "sub_id"}
    first.add("mutated")
    again = dep_utils.get_path_param_names("/p22/{item_id}/sub/{sub_id}")
    assert again == {"item_id", "sub_id"}  # caller mutation never leaks
    assert dep_utils.get_path_param_names("/p22/static") == set()
    assert cache_stats()["path_params"] >= before + 1


# ------------------------------------------------------------- extract

def test_extract_phones_not_quadratic_and_exact():
    from backend.everyday import text_tool

    text = "; ".join(f"call 98{i:08d}" for i in range(6000))
    start = time.process_time()
    result = text_tool("extract", text, "phones")
    elapsed = time.process_time() - start
    assert elapsed < 1.0, f"extract phones took {elapsed:.2f}s CPU"
    assert len(result["phones"]) == 500
    assert result["truncated"] is True
    assert result["phones"][0] == "9800000000"


def test_extract_suffix_dedupe_and_caps_exact():
    from backend.everyday import text_tool

    # +91 form and bare 10-digit form of the same number dedupe by
    # suffix, in either order; distinct numbers all survive.
    text = ("call +91 9812345678; or 9812345678; "
            "other +44 2079460958; uk 2079460958; plain 9000000001")
    result = text_tool("extract", text, "phones")
    assert result["phones"] == ["+919812345678", "+442079460958",
                                 "9000000001"]
    assert result["truncated"] is False
    emails = " ".join(f"user{i}@example.com" for i in range(600))
    result = text_tool("extract", emails, "emails")
    assert len(result["emails"]) == 500 and result["truncated"] is True
    assert result["emails"][0] == "user0@example.com"


# --------------------------------------------------------- repetition

def test_no_repetition_not_quadratic_and_exact():
    from backend.response_intelligence.output_eval import check_no_repetition

    text = " ".join(
        f"This is sentence number {i} with enough words here."
        for i in range(8000))
    start = time.process_time()
    result = check_no_repetition(text)
    elapsed = time.process_time() - start
    assert elapsed < 0.4, f"check_no_repetition took {elapsed:.2f}s CPU"
    assert result["passed"] is True
    repeated = ("The quick brown fox jumps over the lazy dog today. "
                "Something else entirely is written in this sentence. "
                "The quick brown fox jumps over the lazy dog today.")
    result = check_no_repetition(repeated)
    assert result["passed"] is False
    assert "repeated sentence" in result["note"]


# ------------------------------------------------- atomic agent writes

def test_write_and_edit_file_atomic_and_honest(tmp_path, monkeypatch):
    from backend.tools import builtin

    monkeypatch.setattr(builtin, "_get_workspace_root", lambda: tmp_path)
    target = tmp_path / "code.py"
    target.write_text("original\n", encoding="utf-8")

    def boom(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr("backend.folder_grants.write_confined_bytes", boom)
    result = asyncio.run(builtin.write_file_handler("code.py", "new\n"))
    assert "error" in result
    assert target.read_text(encoding="utf-8") == "original\n"
    result = asyncio.run(
        builtin.edit_file_handler("code.py", "original", "changed"))
    assert "error" in result  # plain shape, no exception escapes
    assert target.read_text(encoding="utf-8") == "original\n"


def test_write_and_edit_file_still_work(tmp_path, monkeypatch):
    from backend.tools import builtin

    monkeypatch.setattr(builtin, "_get_workspace_root", lambda: tmp_path)
    result = asyncio.run(builtin.write_file_handler("a/b.py", "x = 1\n"))
    assert result["ok"] is True
    assert (tmp_path / "a" / "b.py").read_text(encoding="utf-8") == "x = 1\n"
    result = asyncio.run(builtin.edit_file_handler("a/b.py", "x = 1", "x = 2"))
    assert result["ok"] is True and result["replacements"] == 1
    assert (tmp_path / "a" / "b.py").read_text(encoding="utf-8") == "x = 2\n"
    assert not list(tmp_path.rglob("*.tmp"))


def test_artifact_store_save_atomic(tmp_path, monkeypatch):
    from backend import contracts

    store = contracts.LocalArtifactStore(tmp_path)
    store.save("art1", b"original", "text/plain", "owner")
    assert store.get("art1") == b"original"

    def boom(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(contracts, "atomic_write_bytes", boom,
                        raising=False)
    with pytest.raises(OSError):
        store.save("art1", b"replacement", "text/plain", "owner")
    assert store.get("art1") == b"original"


# ------------------------------------------------------------ hive

def test_hive_corrupt_stores_degrade(tmp_path):
    from backend.hive import Hive

    hive = Hive(tmp_path)
    (tmp_path / "registry.json").write_text('["not", "a", "dict"]', encoding="utf-8")
    assert hive.load_registry() == {}
    (tmp_path / "registry.json").write_bytes(b"\xff\xfe not utf-8")
    assert hive.load_registry() == {}
    (tmp_path / "registry.json").write_text("[" * 5000 + "]" * 5000, encoding="utf-8")
    assert hive.load_registry() == {}
    # Wrong-shape message files are skipped, good ones still read.
    hive.create_agent("agent1", "worker")
    inbox = tmp_path / "agents" / "agent1" / "inbox"
    (inbox / "bad1.json").write_text('["not", "a", "dict"]', encoding="utf-8")
    (inbox / "bad2.json").write_bytes(b"\xff\xfe")
    (inbox / "bad3.json").write_text("[" * 5000 + "]" * 5000, encoding="utf-8")
    (inbox / "good.json").write_text(json.dumps(
        {"id": "m1", "sender": "god", "recipient": "agent1",
         "subject": "hi", "body": "hello"}), encoding="utf-8")
    messages = hive.inbox_messages("agent1")
    assert [m.id for m in messages] == ["m1"]


def test_hive_recreate_agent_keeps_existing_files(tmp_path):
    from backend.hive import Hive

    hive = Hive(tmp_path)
    hive.create_agent("agent1", "worker", identity="# Agent One\n")
    adir = tmp_path / "agents" / "agent1"
    (adir / "memory.md").write_text("precious memory\n", encoding="utf-8")
    (adir / "cursor.json").write_text(json.dumps({"last_drained": "m9"}), encoding="utf-8")
    # Registry entry lost (corrupt store starts empty): re-creating
    # the agent must not truncate what is already on disk.
    (tmp_path / "registry.json").write_text("corrupt{", encoding="utf-8")
    hive.create_agent("agent1", "worker")
    assert (adir / "memory.md").read_text(encoding="utf-8") == "precious memory\n"
    assert (adir / "identity.md").read_text(encoding="utf-8") == "# Agent One\n"
    assert json.loads((adir / "cursor.json").read_text(encoding="utf-8")) == {
        "last_drained": "m9"}
