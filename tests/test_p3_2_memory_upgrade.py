"""
Phase 3 batch P3-2 — memory upgrade tests.

Covers: the ADD-only memory log (append / correct / supersede
pointer / history preserved / no update-delete surface), entity
linking at write time, standing answers (define / refresh /
plain-DB-read), background observation consolidation, Memory
Defense on retain, graph edge provenance tags + weakest-hop path
queries, and log-supersession demotion in retrieval scoring.

No model, no network: Chroma runs on a tmp path with the local
ONNX embedding (cached), SQLite on a tmp file. Follows the Batch 9
test setup (fresh SQLite DB per test, CHROMA_DB_PATH per test).
"""
from __future__ import annotations

import importlib
import os
import sys
from datetime import datetime
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest
import pytest_asyncio

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.config import settings  # noqa: E402
from backend.database import AsyncSessionLocal, Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.memory import log as memory_log  # noqa: E402
from backend.memory.consolidate_observations import consolidate_observations, group_memories  # noqa: E402
from backend.memory.entities import entities_for_memory, extract_entities, link_memory_entities  # noqa: E402
from backend.memory.graph import add_relation, find_path, relation_out, supersede  # noqa: E402
from backend.memory.models import MemoryKind, MemoryRecord  # noqa: E402
from backend.memory.observations import list_observations, mint_observation  # noqa: E402
from backend.memory.retrieval import score_memory_candidates, superseded_factors  # noqa: E402
from backend.memory.standing import (  # noqa: E402
    define_standing_question,
    get_standing_answer,
    refresh_standing_answer,
    standing_context_block,
)
from backend.memory.store import get_memory, save_memory  # noqa: E402

USER = "p32_user"


@pytest_asyncio.fixture
async def db(tmp_path, monkeypatch):
    os.environ["CHROMA_DB_PATH"] = str(tmp_path / "chroma")
    import backend.rag as rag_mod

    importlib.reload(rag_mod)
    rag_mod._client = None
    rag_mod._collection = None
    from backend import memory as memory_mod

    memory_mod.reset_memory_for_testing()
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/test.db")
    reset_engine_for_testing()
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session = AsyncSessionLocal()
    try:
        yield session
    finally:
        await session.close()


# ------------------------------------------------------------- ADD-only log

async def test_append_logs_add_event_and_stores_verbatim(db):
    record, scan = await memory_log.append_memory(
        db, "I live in Berlin.", user_id=USER, kind=MemoryKind.SEMANTIC)
    assert record is not None and scan["action"] == "allow"
    assert record.content == "I live in Berlin."
    entries = await memory_log.list_log(db, USER)
    assert len(entries) == 1
    assert entries[0].event == "ADD"
    assert entries[0].memory_id == record.id
    assert entries[0].content == "I live in Berlin."
    assert entries[0].supersedes_id is None


async def test_correct_appends_new_record_and_never_rewrites_old(db):
    old, _ = await memory_log.append_memory(
        db, "I live in Berlin.", user_id=USER, kind=MemoryKind.SEMANTIC)
    new, scan = await memory_log.correct_memory(
        db, USER, old.id, "I live in Paris now.")
    assert scan["action"] == "allow"
    assert new is not None and new.id != old.id
    assert new.content == "I live in Paris now."
    # The old Chroma row is untouched — the correction did not rewrite it.
    kept = await get_memory(old.id)
    assert kept is not None and kept.content == "I live in Berlin."
    entries = await memory_log.list_log(db, USER)
    assert [e.event for e in entries] == ["CORRECT", "ADD"]  # newest first
    correct = entries[0]
    assert correct.supersedes_id == old.id
    assert correct.memory_id == new.id
    assert await memory_log.superseded_memory_ids(db, USER) == {old.id}
    # The log filtered to one memory shows both sides of the correction.
    assert {e.event for e in await memory_log.list_log(db, USER, memory_id=old.id)} == {"ADD", "CORRECT"}


async def test_correct_missing_memory_raises(db):
    with pytest.raises(ValueError, match="not found"):
        await memory_log.correct_memory(db, USER, "no-such-id", "Something else.")


async def test_supersede_event_records_replacement_without_rewrite(db):
    old, _ = await memory_log.append_memory(db, "I live in Berlin.", user_id=USER)
    new, _ = await memory_log.append_memory(db, "I live in Paris now.", user_id=USER)
    event = await memory_log.supersede_memory(db, USER, old.id, replacement_id=new.id)
    assert event.event == "SUPERSEDE" and event.supersedes_id == new.id
    assert await memory_log.superseded_memory_ids(db, USER) == {old.id}
    assert (await get_memory(old.id)).content == "I live in Berlin."


def test_log_has_no_update_or_delete_surface():
    """The ADD-only rule is structural: this module must not expose
    any function that mutates or removes a log row."""
    names = {name for name in dir(memory_log) if not name.startswith("_")}
    assert not ({"update_log", "delete_log", "update_entry", "delete_entry"} & names)
    assert "append_memory" in names and "correct_memory" in names


# ------------------------------------------------------------- entity linking

def test_extract_entities_capitalised_phrases_and_known_names():
    assert extract_entities("I live in Berlin.") == ["Berlin"]
    assert extract_entities("Ada Lovelace wrote the first algorithm.") == ["Ada Lovelace"]
    assert extract_entities("My dog is named Biscuit.") == ["Biscuit"]
    assert extract_entities("ok thanks, noted.") == []
    # A known graph name is found even in lowercase.
    assert extract_entities("i moved to berlin last year", ("Berlin",)) == ["Berlin"]
    # A single stopword never becomes an entity.
    assert extract_entities("The meeting went well.") == []


async def test_link_memory_entities_upserts_and_is_idempotent(db):
    record, _ = await memory_log.append_memory(
        db, "Ada Lovelace worked in London.", user_id=USER)
    linked = await entities_for_memory(db, record.id)
    names = sorted(e.name for e in linked)
    assert names == ["Ada Lovelace", "London"]
    # Re-linking the same memory adds no duplicate rows.
    await link_memory_entities(db, USER, record.id, "Ada Lovelace worked in London.")
    assert sorted(e.name for e in await entities_for_memory(db, record.id)) == names


# ------------------------------------------------------------- standing answers

async def test_standing_answer_define_refresh_read(db):
    row, created = await define_standing_question(
        db, USER, "What are this user's preferences?")
    assert created and row.revision == 0 and row.answer == ""
    # Defining the same question again is a no-op (same row).
    row2, created2 = await define_standing_question(
        db, USER, "What are this user's preferences?")
    assert not created2 and row2.id == row.id
    # Refresh with no evidence leaves the answer untouched.
    refreshed = await refresh_standing_answer(db, USER, "What are this user's preferences?")
    assert refreshed.revision == 0 and refreshed.answer == ""
    # Mint observations, then an extractive refresh composes the answer.
    obs, _ = await mint_observation(
        db, USER, "preference", "User prefers concise answers",
        [{"quote": "I prefer concise answers in chat.", "source_id": "m1"}])
    refreshed = await refresh_standing_answer(db, USER, "What are this user's preferences?")
    assert refreshed.revision == 1
    assert "User prefers concise answers" in refreshed.answer
    assert obs.id in refreshed.answer  # citation rides in the answer
    # The boot read is a plain DB read — same row, no retrieval call.
    again = await get_standing_answer(db, USER, "What are this user's preferences?")
    assert again is not None and again.answer == refreshed.answer
    assert await get_standing_answer(db, USER, "An undefined question?") is None
    # A no-op refresh (same answer, same sources) does not bump revision.
    same = await refresh_standing_answer(db, USER, "What are this user's preferences?")
    assert same.revision == 1
    # An explicit refresh stores the maintainer's answer verbatim.
    explicit = await refresh_standing_answer(
        db, USER, "What are this user's preferences?",
        answer="User prefers concise answers.", source_ids=[obs.id])
    assert explicit.revision == 2 and explicit.answer == "User prefers concise answers."
    block, ids = await standing_context_block(db, USER)
    assert "What are this user's preferences?" in block
    assert "User prefers concise answers." in block
    assert obs.id in ids


# ------------------------------------------------------------- consolidation job

def test_group_memories_same_fact_restatements():
    now = datetime.fromisoformat("2026-12-01T10:00:00+00:00")
    a = MemoryRecord(id="a", content="I live in Berlin.", created_at=now)
    b = MemoryRecord(id="b", content="I live in Berlin now.", created_at=now)
    c = MemoryRecord(id="c", content="I go to the gym on Tuesdays.", created_at=now)
    groups = group_memories([a, b, c])
    assert sorted(len(g) for g in groups) == [1, 2]


async def test_consolidate_mints_then_strengthens_not_duplicates(db):
    memories = [
        MemoryRecord(id="m1", content="I live in Paris now.",
                     created_at=datetime.fromisoformat("2026-12-01T10:00:00+00:00")),
        MemoryRecord(id="m2", content="I live in Paris.",
                     created_at=datetime.fromisoformat("2026-11-01T10:00:00+00:00")),
        MemoryRecord(id="m3", content="I go to the gym on Tuesdays.",
                     created_at=datetime.fromisoformat("2026-07-01T10:00:00+00:00")),
    ]
    first = await consolidate_observations(db, USER, memories)
    assert first["groups"] == 1 and first["minted"] == 1
    assert first["strengthened"] == 0 and first["unchanged"] == 0
    assert first["blocked"] == 0
    assert len(first["observations"]) == 1
    rows = await list_observations(db, USER)
    assert len(rows) == 1
    assert rows[0].proof_count == 2  # both restatements are evidence
    assert rows[0].claim == "I live in Paris now."  # newest member, verbatim
    # A second pass over the same memories strengthens nothing and
    # mints nothing — consolidation is idempotent over a stable store.
    second = await consolidate_observations(db, USER, memories)
    assert second["minted"] == 0 and second["strengthened"] == 0
    assert second["unchanged"] == 1
    assert len(await list_observations(db, USER)) == 1
    # New evidence for the same fact strengthens the same observation.
    third = await consolidate_observations(db, USER, memories + [
        MemoryRecord(id="m4", content="I live in Paris these days.",
                     created_at=datetime.fromisoformat("2026-12-05T10:00:00+00:00")),
    ])
    assert third["strengthened"] == 1
    assert (await list_observations(db, USER))[0].proof_count == 3


async def test_consolidate_blocks_secret_bearing_claim(db):
    memories = [
        MemoryRecord(id="s1", content=('My api key is ' + 'sk-' + 'a' * 20 + '.'),
                     created_at=datetime.fromisoformat("2026-12-01T10:00:00+00:00")),
        MemoryRecord(id="s2", content=('My api key is ' + 'sk-' + 'a' * 20 + '.'),
                     created_at=datetime.fromisoformat("2026-12-02T10:00:00+00:00")),
    ]
    result = await consolidate_observations(db, USER, memories)
    assert result["blocked"] == 1 and result["minted"] == 0
    assert await list_observations(db, USER) == []


# ------------------------------------------------------------- defense on retain

async def test_append_memory_defense_blocks_and_redacts(db):
    blocked, scan = await memory_log.append_memory(
        db, ('My token is ' + 'ghp_' + 'b' * 20 + '.'), user_id=USER)
    assert blocked is None and scan["action"] == "block"
    assert await memory_log.list_log(db, USER) == []  # nothing stored
    record, scan = await memory_log.append_memory(
        db, "Reach me at ada@example.com please.", user_id=USER)
    assert scan["action"] == "redact"
    assert record is not None
    assert "ada@example.com" not in record.content
    assert "[REDACTED]" in record.content


async def test_save_memory_opt_in_defense_scan(db):
    assert await save_memory(('sk-' + 'a' * 20), user_id=USER,
                             defense_scan=True) is None
    record = await save_memory("Reach me at ada@example.com.", user_id=USER,
                               defense_scan=True)
    assert record is not None and "ada@example.com" not in record.content
    # Default (no flag) preserves the old behaviour for existing callers.
    plain = await save_memory("Reach me at ada@example.com.", user_id=USER)
    assert plain is not None and "ada@example.com" in plain.content


# ------------------------------------------------------------- graph provenance + path

async def test_relation_provenance_default_extracted_and_inferred_stored(db):
    row = await add_relation(db, USER, "Ada", "lives_in", "Paris")
    assert relation_out(row)["provenance"] == "extracted"
    inferred = await add_relation(db, USER, "Ada", "works_on", "Sangam",
                                  provenance="inferred", confidence=0.7)
    assert relation_out(inferred)["provenance"] == "inferred"
    assert relation_out(inferred)["confidence"] == 0.7
    with pytest.raises(ValueError, match="provenance"):
        await add_relation(db, USER, "Ada", "knows", "Bob", provenance="guessed")


async def test_find_path_weakest_hop_confidence(db):
    await add_relation(db, USER, "Ada", "lives_in", "Paris",
                       confidence=0.9, provenance="extracted")
    await add_relation(db, USER, "Paris", "capital_of", "France",
                       confidence=0.6, provenance="inferred")
    await add_relation(db, USER, "France", "located_in", "Europe", confidence=0.8)
    path = await find_path(db, USER, "Ada", "Europe")
    assert path is not None
    assert path["length"] == 3
    assert path["confidence"] == 0.6  # weakest hop
    assert path["weakest_hop"] == 1
    assert path["weakest_provenance"] == "inferred"
    assert [h["predicate"] for h in path["hops"]] == [
        "lives_in", "capital_of", "located_in"]
    # The reverse direction works, with reverse hops recorded.
    back = await find_path(db, USER, "Europe", "Ada")
    assert back is not None and back["length"] == 3
    assert all(h["direction"] == "reverse" for h in back["hops"])
    assert back["confidence"] == 0.6
    assert await find_path(db, USER, "Ada", "Nowhere") is None
    assert await find_path(db, USER, "Ada", "Ada") is None


async def test_find_path_excludes_closed_relations(db):
    await add_relation(db, USER, "Ada", "lives_in", "Berlin", confidence=0.9)
    # Re-adding the same predicate with a new object closes Berlin.
    await supersede(db, USER, "Ada", "lives_in", "Paris", confidence=0.9)
    assert await find_path(db, USER, "Ada", "Berlin") is None
    assert await find_path(db, USER, "Ada", "Paris") is not None


# ------------------------------------------------------------- log supersession in scoring

def test_superseded_factors_pure():
    assert superseded_factors("Where do I live now?", {"old"}) == {"old": 0.5}
    # Past intent: the superseded instance IS the answer.
    assert superseded_factors("Where did I live before?", {"old"}) == {}
    assert superseded_factors("Where do I live now?", set()) == {}


def test_score_with_superseded_ids_demotes_old_instance():
    old = MemoryRecord(
        id="old", content="I live in Berlin.", importance=0.8,
        created_at=datetime.fromisoformat("2026-01-10T10:00:00+00:00"),
        last_accessed=datetime.fromisoformat("2026-12-06T09:00:00+00:00"),
        access_count=5)
    new = MemoryRecord(
        id="new", content="I live in Paris now.", importance=0.8,
        created_at=datetime.fromisoformat("2026-12-01T10:00:00+00:00"),
        last_accessed=datetime.fromisoformat("2026-12-01T10:00:00+00:00"),
        access_count=1)
    ranked = score_memory_candidates(
        "Where do I live now?", [old, new],
        vector_ranked_ids=["old", "new"],
        vector_distances={"old": 0.10, "new": 0.28},
        superseded_ids={"old"},
        now=datetime.fromisoformat("2026-12-07T12:00:00+00:00"))
    assert [r.id for r in ranked] == ["new", "old"]
    # Past intent keeps the old instance first.
    ranked_past = score_memory_candidates(
        "Where did I live before?", [old, new],
        vector_ranked_ids=["new", "old"],
        vector_distances={"new": 0.12, "old": 0.20},
        superseded_ids={"old"},
        now=datetime.fromisoformat("2026-12-07T12:00:00+00:00"))
    assert ranked_past[0].id == "old"
