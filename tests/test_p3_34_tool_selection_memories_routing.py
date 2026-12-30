"""Phase 3 P3-34 (per-turn tool selection + user-managed memories +
routing rules; #80 anything-llm, ADAPT P1).

Non-vacuity, per slice:

- Tool selection: a turn with 20 registered tools sends only the
  relevant subset (<= 5) to the model, proven with a REAL local
  ONNX MiniLM embedding match — ``web_search`` IS in the subset
  for a web-search prompt while ``play_music`` is NOT. A keyword
  stub would pass the same assertions, so the real-embedding test
  is the one that matters; the fake-embedding tests only pin the
  cap / determinism / fail-open edges.
- Pinned memories: a pinned fact added for one account is returned
  by the next retrieval for that account and NOT for a second
  account; the chat stream injects it as a pinned-facts system
  message (captured at the stub provider).
- Routing rules: "code -> model X" actually selects model X and
  the run carries the "why this model" note (message_start metadata
  + route-level ``routing_decision`` SSE event); a rule naming a
  cooled-down provider falls through to the requested model
  instead of failing.

No live providers, no network, no credentials.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend import llm  # noqa: E402
from backend.agent_runtime.loop_core import UNAVAILABLE_DETAIL, LoopCore  # noqa: E402
from backend.agent_runtime.tool_registry import AgentToolRegistry, default_registry  # noqa: E402
from backend.agent_runtime.tool_selection import (  # noqa: E402
    DEFAULT_MAX_TOOLS_PER_TURN,
    schema_token_estimate,
    select_tools,
)
from backend.api_routes import chat_stream_routes as csr  # noqa: E402
from backend.code_agent import CHAT_AGENT_TOOLS, CODE_AGENT_TOOLS  # noqa: E402
from backend.config import settings  # noqa: E402
from backend.database import (  # noqa: E402
    AsyncSessionLocal,
    Base,
    get_engine,
    reset_engine_for_testing,
)
from backend.main import create_app  # noqa: E402
from backend.memory import (  # noqa: E402
    matching_pinned_facts,
    pinned_context_block,
    pinned_facts_for_query,
)
from backend.memory.models import MemoryKind  # noqa: E402
from backend.memory.store import save_memory  # noqa: E402
from backend.models import UserPreference  # noqa: E402
from backend.providers import fallback_chain as fallback_chain_module  # noqa: E402
from backend.providers.base import ModelInfo  # noqa: E402
from backend.providers.fallback_chain import FallbackChain  # noqa: E402
from backend.quota_routing import (  # noqa: E402
    apply_routing_rules,
    load_user_routing_rules,
)
from backend.response_events import (  # noqa: E402
    ResponseEventBuilder,
    ResponseEventType,
    normalize_error,
)
from backend.tools.builtin import register_builtin_tools  # noqa: E402
from backend.tools.registry import ToolRegistry  # noqa: E402
from backend.tools.registry import registry as global_registry  # noqa: E402
from backend.tools.schemas import ToolDefinition  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

if "read_file" not in global_registry.list_all():
    register_builtin_tools()

MODEL_A = "openai::gpt-4o-mini"
MODEL_B = "groq::llama-3.3-70b-versatile"
MODEL_C = "anthropic::claude-sonnet-4-20250514"

# 36 tools for the non-vacuity selection test: the 28 real
# registered tools (P7-8/9/10 added calendar/email/programmatic) + 8 invented
# ones with clearly distinct descriptions. The query is a web-search
# prompt, so web_search must rank in and play_music (music, nothing
# to do with the web) must rank out — proven by the real embedding,
# not a keyword stub.
_EXTRA_TOOLS = [
    ("play_music", "Play a song from the music library on the speaker."),
    ("send_email", "Send an email message to a contact."),
    ("translate_text", "Translate a paragraph of text into another language."),
    ("set_reminder", "Set a reminder for a future time."),
    ("book_flight", "Book a flight ticket for a trip."),
    ("order_food", "Order a meal for delivery from a restaurant."),
    ("check_calendar", "Check the calendar for upcoming meetings."),
    ("summarise_document", "Summarise a long document into a short paragraph."),
]


def _all_candidates() -> list[dict[str, str]]:
    cands = [
        {"name": name,
         "description": default_registry.definition(name).description}
        for name in sorted(default_registry.names())
    ]
    cands += [{"name": name, "description": desc}
              for name, desc in _EXTRA_TOOLS]
    assert len(cands) == 113, f"expected 113 candidates, got {len(cands)}"  # P51: 94 builtin (90 + P51-JARVIS x4) + 8 extra
    return cands


def _candidate_schemas(cands: list[dict[str, str]]) -> list[dict]:
    out = []
    for cand in cands:
        entry = default_registry.schema(cand["name"])
        if entry is not None:
            out.append(entry)
        else:
            out.append({"type": "function", "function": {
                "name": cand["name"], "description": cand["description"],
                "parameters": {"type": "object", "properties": {}}}})
    return out


# ------------------------------------------------------- select_tools: edges

def test_select_tools_caps_at_n_and_is_deterministic():
    """Fake embeddings (orthogonal unit vectors): the query is close
    to tools 0-2 only, so the cap picks exactly those, in score
    order — and the same call twice gives the same subset."""
    def _fake_embed(texts):
        import math

        query = [1.0, 0.0, 0.0]
        vectors = [query]
        for i in range(len(texts) - 1):
            # tools 0..2 share the query direction, decaying
            vec = ([1.0 - 0.1 * i, 0.1 * i, 0.0] if i < 3
                   else [0.0, 1.0, 0.0])
            n = math.sqrt(sum(x * x for x in vec))
            vectors.append([x / n for x in vec])
        return vectors

    cands = [{"name": f"tool_{i:02d}", "description": f"tool number {i}"}
             for i in range(20)]
    first = select_tools("query", cands, max_tools=5, embed_fn=_fake_embed)
    second = select_tools("query", cands, max_tools=5, embed_fn=_fake_embed)
    assert first == second, "selection must be deterministic"
    assert first["selected"] == ["tool_00", "tool_01", "tool_02",
                                 "tool_03", "tool_04"]
    assert first["narrowed"] is True and first["fallback"] is False
    assert first["scores"]["tool_00"] > first["scores"]["tool_03"]
    assert len(first["selected"]) == 5


def test_select_tools_name_match_breaks_close_semantic_ranking():
    # Cosines of 0.60 and 0.71 model a near miss. A file reference should
    # resolve it, while a clear semantic match must still win.
    candidates = [{"name": "edit_file"}, {"name": "wait_timer"}]

    def pick(query, file_vector):
        result = select_tools(query, candidates, max_tools=1,
                              embed_fn=lambda _: [[1, 0], file_vector, [1, 1]])
        return result["selected"]

    assert pick("Update the CSV file", [3, 4]) == ["edit_file"]
    assert pick("Wait for the file to sync", [3, 4]) == ["wait_timer"]
    assert pick("Pause until the file arrives", [0, 1]) == ["wait_timer"]


def test_select_tools_skips_embedding_when_everything_fits():
    """All chat tools under a cap equal to their count: no embedding
    runs at all (an embed_fn that raises proves it) and all are
    selected. (The cap moves with the set — 13 since P7-8/9 added
    calendar/email chat tools — so the premise, "everything fits",
    still holds.)"""
    def _boom(_texts):
        raise AssertionError("embedding must not run when nothing narrows")

    cands = [{"name": name, "description": "d"} for name in CHAT_AGENT_TOOLS]
    result = select_tools("anything", cands, max_tools=len(cands), embed_fn=_boom)
    assert result["selected"] == list(CHAT_AGENT_TOOLS)
    assert result["narrowed"] is False and result["fallback"] is False
    assert result["scores"] == {}


def test_select_tools_fails_open_on_embedding_error():
    """A broken embedding model must never remove tools: the whole
    offered set comes back, flagged as a fallback."""
    def _boom(_texts):
        raise RuntimeError("model file missing")

    cands = _all_candidates()
    result = select_tools("query", cands, max_tools=5, embed_fn=_boom)
    assert result["selected"] == [c["name"] for c in cands]
    assert result["narrowed"] is False and result["fallback"] is True


def test_default_cap_is_five():
    assert DEFAULT_MAX_TOOLS_PER_TURN == 5


# ------------------------------------------- select_tools: real embedding

def test_select_tools_real_embedding_36_tools():
    """NON-VACUITY: a real local ONNX MiniLM match over 71 tools.
    ``web_search`` IS in the top-5 for a web-search prompt and the
    irrelevant ``play_music`` is NOT. A keyword stub could fake the
    ranking; this test only passes if the embedding ranks them."""
    cands = _all_candidates()
    result = select_tools(
        "search the web for the current weather in Berlin", cands,
        max_tools=DEFAULT_MAX_TOOLS_PER_TURN)
    assert result["narrowed"] is True and result["fallback"] is False
    assert len(result["selected"]) == 5
    assert "web_search" in result["selected"], result
    assert "play_music" not in result["selected"], result
    assert result["scores"]["web_search"] > result["scores"]["play_music"]
    # Measured token reduction on this 36-tool turn (chars/4 estimate
    # over the real schemas): full set vs selected subset.
    full_tokens = schema_token_estimate(_candidate_schemas(cands))
    selected_tokens = schema_token_estimate(
        default_registry.schemas(result["selected"]) + [
            {"type": "function", "function": {
                "name": name, "description": desc,
                "parameters": {"type": "object", "properties": {}}}}
            for name, desc in _EXTRA_TOOLS
            if name in result["selected"]])
    assert selected_tokens < full_tokens
    reduction = 100.0 * (1 - selected_tokens / full_tokens)
    print(f"\n[P3-34] 36-tool turn: schema tokens est. "
          f"{full_tokens} -> {selected_tokens} ({reduction:.1f}% reduction)")
    assert reduction > 50.0


def test_select_tools_real_embedding_code_agent_turn(record_property):
    """Measured reduction on a REAL code-agent turn (14 tools -> 5):
    the selected tools are the file/code ones, and the schema-token
    estimate drops. This is the number the batch file reports —
    measured locally, never the source's "up to 80%" claim.
    Exact name matches come first, then the highest hybrid scores.
    Description edits can change the relative scores within each group."""
    cands = [{"name": name,
              "description": default_registry.definition(name).description}
             for name in CODE_AGENT_TOOLS]
    result = select_tools(
        "Write a Python function that reads a CSV file and plots the "
        "data as a bar chart", cands, max_tools=5)
    selected = result["selected"]
    expected = {"read_file", "write_file", "list_files", "execute_code", "edit_file"}
    # Report only built-in identifiers from this fixed test fixture.
    record_property("code_tool_ranking", ", ".join(n for n in selected if n in CODE_AGENT_TOOLS))
    assert result["narrowed"] and not result["fallback"], result
    assert len(selected) == 5 and set(selected) == expected, result
    assert set(selected[:2]) == {"read_file", "write_file"}, result
    scores = result["scores"]
    assert set(scores) == set(CODE_AGENT_TOOLS)
    assert scores[selected[0]] >= scores[selected[1]]
    assert scores[selected[2]] >= scores[selected[3]] >= scores[selected[4]]
    assert scores[selected[4]] >= max(scores[name] for name in scores.keys() - expected)
    assert "web_search" not in result["selected"]
    full_tokens = schema_token_estimate(default_registry.schemas(CODE_AGENT_TOOLS))
    selected_tokens = schema_token_estimate(
        default_registry.schemas(result["selected"]))
    reduction = 100.0 * (1 - selected_tokens / full_tokens)
    print(f"\n[P3-34] code-agent turn: schema tokens est. "
          f"{full_tokens} -> {selected_tokens} ({reduction:.1f}% reduction)")
    assert reduction > 25.0


# ------------------------------------------------------- LoopCore + run_agent

def _registry_with_twenty() -> AgentToolRegistry:
    sub = ToolRegistry()
    for name in global_registry.list_all():
        sub.register(global_registry.get(name))
    for name, desc in _EXTRA_TOOLS:
        sub.register(ToolDefinition(
            name=name, description=desc,
            parameters={"type": "object", "properties": {}}))
    return AgentToolRegistry(sub)


def test_loop_core_selection_narrows_but_contract_keeps_ceiling():
    """Selection narrows offered; the contract still refuses a tool
    that is selected-but-unregistered and one that is allowed but
    not selected."""
    core = LoopCore(registry=_registry_with_twenty())
    selection = core.select_for_turn(
        "search the web for the current weather in Berlin",
        [c["name"] for c in _all_candidates()], max_tools=5)
    assert len(selection["selected"]) == 5
    assert "web_search" in selection["selected"]
    contract = core.begin_turn(
        [c["name"] for c in _all_candidates()],
        selected=selection["selected"])
    assert contract.offered == selection["selected"]
    # Allowed but not selected: refused by the contract.
    assert core.refusal_for("play_music") == {"error": UNAVAILABLE_DETAIL}
    # Selected: allowed.
    assert core.refusal_for("web_search") is None


def _llm_resp(text="", tool_calls=None, usage=None, finish=None):
    message = SimpleNamespace(
        content=text,
        tool_calls=[
            SimpleNamespace(
                id=call.get("id", f"call-{i + 1}"),
                type="function",
                function=SimpleNamespace(
                    name=call["name"],
                    arguments=json.dumps(call.get("arguments", {}))))
            for i, call in enumerate(tool_calls or [])])
    return SimpleNamespace(
        id="resp-1", model="mock::smoke-test",
        choices=[SimpleNamespace(
            message=message,
            finish_reason=finish or ("tool_calls" if tool_calls else "stop"),
            index=0)],
        usage=(SimpleNamespace(prompt_tokens=usage or 0,
                               completion_tokens=0,
                               total_tokens=usage or 0)
               if usage is not None else None))


class _ScriptedLLM:
    """One scripted reply per call; afterwards a final text answer.
    Records the tools each call was offered."""

    def __init__(self, script):
        self.script = list(script)
        self.calls = 0
        self.offered: list[list[str]] = []

    async def __call__(self, model_id, messages, tools, db, user_id=None):  # noqa: ARG002
        self.calls += 1
        self.offered.append(
            [t["function"]["name"] for t in tools])
        if self.script:
            return self.script.pop(0)
        return _llm_resp(text="Scripted final answer.")


async def _setup_db_async(tmp_path, monkeypatch):
    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path}/p334-test.db")
    reset_engine_for_testing()
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


def _new_session():
    return AsyncSessionLocal()


@pytest.mark.asyncio
async def test_run_agent_sends_only_selected_tools_and_refuses_unselected(
        tmp_path, monkeypatch):
    """NON-VACUITY: with an injected selector picking 2 of the chat
    tools, the model is sent exactly those 2 schemas, the selection
    is recorded on a run step, and a call to an unselected tool
    (``execute_code``) is refused with the legacy message and never
    executed — a bypass of the selection seam would send all of them and
    execute it."""
    await _setup_db_async(tmp_path, monkeypatch)
    from backend import code_agent

    executed = []

    async def _fake_execute(name, args):
        executed.append((name, args))
        return {"ok": True}

    def _selector(query, candidates, max_tools=5):  # noqa: ARG001
        return {"selected": ["read_file", "web_search"],
                "scores": {"read_file": 0.9, "web_search": 0.8,
                           "list_files": 0.1, "execute_code": 0.05,
                           "code_map": 0.02, "render_motion_scene": 0.01},
                "narrowed": True, "fallback": False,
                "offered": list(CHAT_AGENT_TOOLS)}

    scripted = _ScriptedLLM([_llm_resp(tool_calls=[
        {"id": "call-1", "name": "execute_code",
         "arguments": {"code": "print(1)"}}])])
    monkeypatch.setattr(code_agent, "_execute_tool", _fake_execute)
    monkeypatch.setattr(code_agent, "_llm_with_tools", scripted)
    steps = []
    async with _new_session() as db:
        async for step in code_agent.run_agent(
                "run some code", "mock::smoke-test", db,
                user_id="user-p334", tool_selector=_selector):
            steps.append(step)
    assert scripted.offered == [["read_file", "web_search"],
                                 ["read_file", "web_search"]], (
        f"model must be sent only the selected tools, got: {scripted.offered}")
    selection_steps = [
        s for s in steps if s.kind == "thought"
        and s.content.startswith("Tools selected for this turn")]
    assert selection_steps, (
        f"no selection record on any run step: {[(s.kind, s.content[:60]) for s in steps]}")
    assert "read_file" in selection_steps[0].content
    assert "web_search" in selection_steps[0].content
    eligible = [name for name in CHAT_AGENT_TOOLS if not name.startswith("computer_")]
    assert f"2 of {len(eligible)}" in selection_steps[0].content
    assert executed == [], "an unselected tool must never execute"
    refused = [s for s in steps if s.kind == "tool_result"
               and s.content == UNAVAILABLE_DETAIL]
    assert refused and refused[0].tool_name == "execute_code"
    assert any(s.kind == "answer" for s in steps)


@pytest.mark.asyncio
async def test_run_agent_no_selection_step_when_nothing_narrows(
        tmp_path, monkeypatch):
    """5 tools under the cap of 5: no embedding, no selection
    step, and the model is sent all 5 — the common case is
    byte-identical in behaviour to before P3-34. The 5 are the
    pre-P3-41 chat tools: P3-41 added render_motion_scene as a 6th
    chat tool, so the default chat set no longer fits the cap of 5
    and narrows on every turn — the no-narrowing path is exercised
    here with the 5-tool subset instead."""
    await _setup_db_async(tmp_path, monkeypatch)
    from backend import code_agent

    five_tools = ["web_search", "read_file", "list_files", "execute_code",
                  "code_map"]
    scripted = _ScriptedLLM([_llm_resp(text="done")])
    monkeypatch.setattr(code_agent, "_llm_with_tools", scripted)
    steps = []
    async with _new_session() as db:
        async for step in code_agent.run_agent(
                "hello", "mock::smoke-test", db, user_id="user-p334",
                tool_names=five_tools):
            steps.append(step)
    assert scripted.offered == [five_tools]
    assert not [s for s in steps if s.kind == "thought"
                and s.content.startswith("Tools selected for this turn")]
    assert any(s.kind == "answer" for s in steps)


# ------------------------------------------------------- pinned memories

@pytest.fixture
async def mem_db(tmp_path, monkeypatch):
    os.environ["CHROMA_DB_PATH"] = str(tmp_path / "chroma")
    from backend import memory as memory_mod

    memory_mod.reset_memory_for_testing()
    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path}/p334-mem.db")
    reset_engine_for_testing()
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session = AsyncSessionLocal()
    try:
        yield session
    finally:
        await session.close()


async def _pin(db, user_id, content):
    record = await save_memory(
        content, user_id=user_id, kind=MemoryKind.SEMANTIC,
        importance=1.0, room="default", drawer="pinned")
    assert record is not None, "pinned save failed"
    return record


@pytest.mark.asyncio
async def test_pinned_fact_returned_for_owner_not_for_other_account(mem_db):
    """NON-VACUITY: a pinned fact is returned by the next retrieval
    for the account that pinned it and NOT for a second account —
    and an unpinned memory on the same topic is not treated as a
    pinned fact."""
    db = mem_db
    await _pin(db, "alice", "My preferred programming language is Python.")
    await save_memory(
        "I once wrote a Python script.", user_id="alice",
        kind=MemoryKind.SEMANTIC, importance=0.9,
        room="default", drawer="general")
    await _pin(db, "bob", "My preferred programming language is Rust.")
    query = "What is my preferred programming language?"
    alice = await pinned_facts_for_query(db, "alice", query)
    assert [r.content for r in alice] == [
        "My preferred programming language is Python."], alice
    bob = await pinned_facts_for_query(db, "bob", query)
    assert [r.content for r in bob] == [
        "My preferred programming language is Rust."], bob
    assert not await pinned_facts_for_query(
        db, "alice", "What is the weather in Berlin?")


def test_matching_pinned_facts_is_word_overlap_not_keyword_stub():
    """Matching is deterministic content-word overlap: a shared
    topical word matches, a stopwords-only query matches nothing,
    and an empty query matches nothing (pins never dump into every
    turn)."""
    records = [SimpleNamespace(content="My preferred programming language is Python."),
               SimpleNamespace(content="I love hiking in the Alps.")]
    assert matching_pinned_facts(records, "preferred programming language") == [records[0]]
    assert matching_pinned_facts(records, "the and for") == []
    assert matching_pinned_facts(records, "") == []
    assert pinned_context_block([records[0]]).startswith(
        "[Pinned facts — owner-pinned reference data]\n- My preferred programming")


# ------------------------------------------------------- routing rules: pure

RULES = [
    {"keywords": "code, python", "model_id": MODEL_B, "enabled": True},
    {"keywords": "code", "model_id": MODEL_C, "enabled": True},
    {"keywords": "music", "model_id": MODEL_C, "enabled": False},
]


def test_apply_routing_rules_first_match_wins():
    decision = apply_routing_rules("please review this code", RULES)
    assert decision is not None
    assert decision["model_id"] == MODEL_B
    assert decision["rule_index"] == 0
    assert decision["matched_keyword"] == "code"
    assert "code" in decision["reason"] and MODEL_B.rsplit("::", maxsplit=1)[-1] in decision["reason"] and "::" not in decision["reason"]
    assert apply_routing_rules("play some music", RULES) is None
    assert apply_routing_rules("hello there", RULES) is None


def test_apply_routing_rules_falls_through_cooled_and_unavailable():
    """A rule naming a cooled-down provider falls through to the
    next matching rule (recorded, never a hard failure); a rule
    naming a model outside the catalog falls through the same way."""
    decision = apply_routing_rules(
        "review this code", RULES,
        available_model_ids={MODEL_B, MODEL_C},
        cooled_down_providers={"groq"})
    assert decision is not None
    assert decision["model_id"] == MODEL_C  # second rule, same keyword
    assert decision["rule_index"] == 1
    assert decision["fell_through"] == [{
        "model_id": MODEL_B,
        "reason": "its provider has used up its allowance for now"}]
    decision = apply_routing_rules(
        "review this code", RULES,
        available_model_ids={MODEL_C},
        cooled_down_providers=set())
    assert decision["model_id"] == MODEL_C
    assert decision["fell_through"][0]["model_id"] == MODEL_B


def test_apply_routing_rules_all_fell_through_reports_why():
    decision = apply_routing_rules(
        "review this code",
        [{"keywords": "code", "model_id": MODEL_B, "enabled": True}],
        available_model_ids={MODEL_A},
        cooled_down_providers=set())
    assert decision is not None
    assert decision["model_id"] is None
    assert decision["fell_through"][0]["model_id"] == MODEL_B


@pytest.mark.asyncio
async def test_load_user_routing_rules_validates_shape(mem_db):
    db = mem_db
    await _make_user(db, "u-rules")
    db.add(UserPreference(user_id="u-rules", settings_json=json.dumps({
        "routingRules": json.dumps([
            {"keywords": "code", "model_id": MODEL_B, "enabled": True},
            {"keywords": "", "model_id": MODEL_B},
            {"keywords": "x", "model_id": "   "},
            "not-a-rule",
            {"keywords": "docs", "model_id": MODEL_C},
        ])})))
    await db.commit()
    rules = await load_user_routing_rules(db, "u-rules")
    assert rules == [
        {"keywords": "code", "model_id": MODEL_B, "enabled": True},
        {"keywords": "docs", "model_id": MODEL_C, "enabled": True},
    ]
    assert await load_user_routing_rules(db, "nobody") == []
    assert await load_user_routing_rules(None, "u-rules") == []


# ------------------------------------------------------- routing rules: llm

class _StubProviders:
    """Scripted provider streams (P3-26 shape) that record calls."""

    def __init__(self, script):
        self.script = script
        self.calls: list[str] = []
        self.messages_seen: list[list[dict]] = []

    async def stream_response_events(
            self, model_id, messages, _db, _temperature=0.7,
            _max_tokens=None, _reasoning_effort=None,
            message_id=None, request_id=None, **_kwargs):
        self.calls.append(model_id)
        self.messages_seen.append(list(messages))
        provider = model_id.split("::", 1)[0]
        builder = ResponseEventBuilder(provider, model_id, message_id, request_id)
        for step in self.script.get(model_id, [("text", "stub reply")]):
            if step[0] == "text":
                yield builder.message_start()
                for event in builder.text_delta(step[1]):
                    yield event
                yield builder.text_end()
                yield builder.message_end()
                return
            if step[0] == "error":
                yield builder.message_start()
                yield builder.error(normalize_error(
                    step[1], provider=provider, model=model_id))
                return
        raise AssertionError(f"stub script for {model_id} ran out of steps")


def _model(model_id):
    return SimpleNamespace(
        id=model_id, litellm_id=model_id.split("::", 1)[1],
        provider_id=model_id.split("::", 1)[0],
        provider=model_id.split("::", 1)[0])


@pytest.fixture
def fresh_chain(monkeypatch):
    chain = FallbackChain()
    chain.configure(["openai", "groq", "anthropic"])
    monkeypatch.setattr(
        fallback_chain_module, "get_fallback_chain", lambda: chain)
    return chain


@pytest.fixture
def stub_providers(monkeypatch, fresh_chain):  # noqa: ARG001
    from backend import providers as providers_pkg

    stub = _StubProviders({})
    monkeypatch.setattr(
        providers_pkg, "stream_response_events", stub.stream_response_events)
    monkeypatch.setattr(
        llm, "list_models",
        AsyncMock(return_value=[_model(MODEL_A), _model(MODEL_B),
                                _model(MODEL_C)]))
    return stub


async def _make_user(db, user_id: str) -> str:
    """A User row (UserPreference.user_id is a FK to users.id)."""
    from backend.models import User

    user = User(id=user_id, username=f"user-{user_id}",
                password_salt="s", password_hash="h")
    db.add(user)
    await db.flush()
    return user.id


async def _save_rules(db, user_id, rules):
    await _make_user(db, user_id)
    db.add(UserPreference(user_id=user_id, settings_json=json.dumps({
        "routingRules": json.dumps(rules)})))
    await db.commit()


async def _collect(model_id, messages, db, user_id="u1"):
    return [event async for event in llm.stream_response_events(
        model_id, messages, db, user_id=user_id)]


def _routing_note(events):
    starts = [e for e in events
              if getattr(e, "type", None) == ResponseEventType.MESSAGE_START]
    assert starts, f"no message_start in {[str(getattr(e, 'type', None)) for e in events]}"
    return (starts[0].metadata or {}).get("routing")


@pytest.mark.asyncio
async def test_llm_routing_rule_selects_model_and_carries_why_note(
        tmp_path, monkeypatch, stub_providers):
    """NON-VACUITY: "code -> model B" actually selects model B for a
    code prompt, and the answering attempt's message_start carries
    the "why this model" note (rule + matched keyword + reason)."""
    await _setup_db_async(tmp_path, monkeypatch)
    async with _new_session() as db:
        await _save_rules(db, "u1", [
            {"keywords": "code", "model_id": MODEL_B, "enabled": True}])
        events = await _collect(
            MODEL_A, [{"role": "user", "content": "code review please"}],
            db, user_id="u1")
    assert stub_providers.calls == [MODEL_B], stub_providers.calls
    text = "".join(e.content or "" for e in events
                   if getattr(e, "type", None) == ResponseEventType.TEXT_DELTA)
    assert text == "stub reply"
    note = _routing_note(events)
    assert note is not None, "message_start must carry the routing note"
    assert note["model"] == MODEL_B
    assert note["requested_model"] == MODEL_A
    assert note["matched_keyword"] == "code"
    assert "code" in note["reason"] and MODEL_B.rsplit("::", maxsplit=1)[-1] in note["reason"] and "::" not in note["reason"]


@pytest.mark.asyncio
async def test_llm_routing_rule_cooled_provider_falls_through(
        tmp_path, monkeypatch, stub_providers, fresh_chain):
    """NON-VACUITY: a rule naming a cooled-down provider falls
    through to the requested model instead of failing — the run
    answers from model A, and the note records the fall-through."""
    fresh_chain.record_quota_exhausted("groq", retry_after_seconds=60)
    try:
        await _setup_db_async(tmp_path, monkeypatch)
        async with _new_session() as db:
            await _save_rules(db, "u1", [
                {"keywords": "code", "model_id": MODEL_B, "enabled": True}])
            events = await _collect(
                MODEL_A, [{"role": "user", "content": "code review please"}],
                db, user_id="u1")
    finally:
        fresh_chain._quota_exhaustions.pop("groq", None)
    assert stub_providers.calls == [MODEL_A], stub_providers.calls
    note = _routing_note(events)
    assert note is not None
    assert note["model"] == MODEL_A
    assert note["fell_through"] and \
        note["fell_through"][0]["model_id"] == MODEL_B


@pytest.mark.asyncio
async def test_llm_no_rule_leaves_model_unchanged(
        tmp_path, monkeypatch, stub_providers):
    await _setup_db_async(tmp_path, monkeypatch)
    async with _new_session() as db:
        events = await _collect(
            MODEL_A, [{"role": "user", "content": "hello"}],
            db, user_id="u1")
    assert stub_providers.calls == [MODEL_A]
    assert _routing_note(events) is None


# ------------------------------------------------------- chat stream: pinned + routing

def _api_client(tmp_path, monkeypatch):
    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path}/p334-chat.db")
    reset_engine_for_testing()
    from backend.ratelimit_redis import reset_rate_limit_store_for_testing

    reset_rate_limit_store_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


@pytest.fixture
def client(tmp_path, monkeypatch):
    return _api_client(tmp_path, monkeypatch)


def _auth_headers(a_client):
    creds = {"username": "p334_user", "password": "StrongPass123!"}
    r = a_client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else a_client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _sse_frames(text: str) -> list[tuple[str | None, str]]:
    frames = []
    for raw_block in text.split("\n\n"):
        block = raw_block.strip()
        if not block:
            continue
        ev = None
        data_lines = []
        for line in block.split("\n"):
            if line.startswith("event:"):
                ev = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                data_lines.append(line.split(":", 1)[1].lstrip())
        if ev or data_lines:
            frames.append((ev, "\n".join(data_lines)))
    return frames


def test_chat_stream_injects_pinned_fact_and_routing_note(
        client, monkeypatch, tmp_path):
    """End-to-end through the real chat route (stub providers): a
    pinned fact added via POST /memory is injected into the provider
    messages for the next retrieval, and a routing rule selects
    model B with a visible ``routing_decision`` SSE event."""
    from backend import providers as providers_pkg

    os.environ["CHROMA_DB_PATH"] = str(tmp_path / "chroma")
    from backend import memory as memory_mod

    memory_mod.reset_memory_for_testing()
    headers = _auth_headers(client)
    # Pin a fact via the existing memory API (drawer="pinned").
    r = client.post("/api/memory", headers=headers, json={
        "content": "My preferred programming language is Python.",
        "kind": "semantic", "importance": 1.0,
        "room": "default", "drawer": "pinned"})
    assert r.status_code == 201, r.text
    # Routing rule: code -> model B.
    assert client.put("/api/user/settings", headers=headers, json={
        "settings": {"routingRules": json.dumps([
            {"keywords": "code", "model_id": MODEL_B, "enabled": True}])},
    }).status_code == 200
    stub = _StubProviders({
        MODEL_A: [("text", "reply from A")],
        MODEL_B: [("text", "reply from B")]})
    monkeypatch.setattr(
        providers_pkg, "stream_response_events", stub.stream_response_events)
    monkeypatch.setattr(
        llm, "list_models",
        AsyncMock(return_value=[_model(MODEL_A), _model(MODEL_B)]))

    def _catalog_model(model_id):
        if model_id in (MODEL_A, MODEL_B):
            return ModelInfo(
                id=model_id, name=model_id, provider_id=model_id.split("::", 1)[0],
                provider_label=model_id.split("::", 1)[0],
                litellm_id=model_id.split("::", 1)[1],
                context_window=128000)
        return None

    monkeypatch.setattr(csr, "get_catalog_model", _catalog_model)
    resp = client.post("/api/chat/stream", headers=headers, json={
        "model": MODEL_A,
        "messages": [{"role": "user",
                      "content": "code: what is my preferred programming language?"}],
    })
    assert resp.status_code == 200, resp.text
    frames = _sse_frames(resp.text)
    # The rule selected model B, not the requested model A.
    assert stub.calls == [MODEL_B], stub.calls
    routing_frames = [json.loads(d) for ev, d in frames
                      if ev == "routing_decision"]
    assert len(routing_frames) == 1, frames
    assert routing_frames[0]["model"] == MODEL_B
    assert routing_frames[0]["requested_model"] == MODEL_A
    assert "code" in routing_frames[0]["reason"]
    # SAFE-0 Batch 2: the pinned fact reaches the provider as
    # user-role DATA, never elevated to system.
    assert stub.messages_seen, "provider saw no messages"
    provider_messages = stub.messages_seen[0]
    pinned = [m for m in provider_messages
              if m.get("role") == "user"
              and m.get("content", "").startswith("[Pinned facts")]
    assert pinned, provider_messages
    assert "My preferred programming language is Python." in pinned[0]["content"]
    # The reply text came from model B.
    response_events = [json.loads(d) for ev, d in frames if ev == "response_event"]
    assert any(e.get("type") == "text_delta"
               and "reply from B" in (e.get("content") or "")
               for e in response_events)
