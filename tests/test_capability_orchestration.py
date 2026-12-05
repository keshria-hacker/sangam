"""
Phase 7: Capability Orchestration Tests

Tests the intelligent tool/capability selection layer.
"""

from __future__ import annotations

import asyncio

import pytest

from backend.capability_orchestration import capability_decide, CapabilityDecision
from backend.response_intelligence import classify_query_mode, detect_intent_signals
from backend.response_intelligence.schema import IntentSignal, QueryMode, ResponseGuidance
from backend.tools.registry import registry
from backend.tools.schemas import ToolDefinition


def make_tool(name: str, category: str = "general") -> ToolDefinition:
    """Create a test tool definition."""
    return ToolDefinition(
        name=name,
        description=f"Test {name} tool",
        parameters={"type": "object", "properties": {}},
        handler=lambda: "test",
        capabilities=[category],
        category=category,
    )


def make_guidance(mode: QueryMode = QueryMode.CONVERSATIONAL, intent: IntentSignal | None = None) -> ResponseGuidance:
    """Create a test response guidance."""
    if intent is None:
        intent = IntentSignal()
    return ResponseGuidance(mode=mode, intent=intent)


def test_explicit_list_files():
    """Test: Explicit list files request -> filtered to list_files."""
    user_msg = "List the files in the project."
    tools = [make_tool("list_files", "file"), make_tool("read_file", "file"), make_tool("web_search", "web")]
    guidance = make_guidance(QueryMode.INSTRUCTIONAL)

    decision = capability_decide(user_msg, tools, guidance)

    assert decision.capability_required == "tool"
    assert decision.tool_requirement == "required"
    assert decision.action_mode == "execute"
    assert decision.confidence == "high"
    assert len(decision.filtered_tools) == 1
    assert decision.filtered_tools[0].name == "list_files"


def test_explicit_read_file():
    """Test: Explicit read file request -> filtered to read_file."""
    user_msg = "Read the file config.py"
    tools = [make_tool("list_files", "file"), make_tool("read_file", "file")]
    guidance = make_guidance(QueryMode.INSTRUCTIONAL)

    decision = capability_decide(user_msg, tools, guidance)

    assert decision.capability_required == "tool"
    assert decision.tool_requirement == "required"
    assert len(decision.filtered_tools) == 1
    assert decision.filtered_tools[0].name == "read_file"


def test_explicit_web_search():
    """Test: Explicit web search request -> filtered to web_search."""
    user_msg = "Search the web for Python news"
    tools = [make_tool("web_search", "web"), make_tool("list_files", "file")]
    guidance = make_guidance(QueryMode.FACTUAL)

    decision = capability_decide(user_msg, tools, guidance)

    assert decision.capability_required == "research"
    assert decision.tool_requirement == "required"
    assert len(decision.filtered_tools) == 1
    assert decision.filtered_tools[0].name == "web_search"


def test_explicit_execute_code():
    """Test: Explicit execute code request -> filtered to execute_code."""
    user_msg = "Execute this code: print('hello')"
    tools = [make_tool("execute_code", "code"), make_tool("list_files", "file")]
    guidance = make_guidance(QueryMode.CODING)

    decision = capability_decide(user_msg, tools, guidance)

    assert decision.capability_required == "tool"
    assert decision.tool_requirement == "required"
    assert len(decision.filtered_tools) == 1
    assert decision.filtered_tools[0].name == "execute_code"


def test_pure_explanation_no_tool():
    """Test: Pure explanation request -> no tools needed."""
    user_msg = "What is Python?"
    tools = [make_tool("list_files", "file"), make_tool("web_search", "web")]
    guidance = make_guidance(QueryMode.FACTUAL)

    decision = capability_decide(user_msg, tools, guidance)

    assert decision.capability_required == "none"
    assert decision.tool_requirement == "none"
    assert decision.action_mode == "answer"
    assert decision.confidence == "high"
    assert len(decision.filtered_tools) == 0


def test_explain_python_no_tool():
    """Test: Explain Python concept -> no tools."""
    user_msg = "Explain Python lists"
    tools = [make_tool("list_files", "file"), make_tool("execute_code", "code")]
    guidance = make_guidance(QueryMode.INSTRUCTIONAL)

    decision = capability_decide(user_msg, tools, guidance)

    # Explanation doesn't need tools even in instructional mode
    assert decision.capability_required == "none"
    assert len(decision.filtered_tools) == 0


def test_filesystem_context_instructional():
    """Test: Filesystem context + instructional mode -> file tools available."""
    user_msg = "Show me the project structure"
    tools = [make_tool("list_files", "file"), make_tool("read_file", "file"), make_tool("web_search", "web")]
    guidance = make_guidance(QueryMode.INSTRUCTIONAL)

    decision = capability_decide(user_msg, tools, guidance)

    assert decision.capability_required == "file"
    assert decision.tool_requirement == "possible"
    assert decision.action_mode == "investigate"
    assert decision.confidence == "medium"
    # Should have list_files and read_file
    tool_names = {t.name for t in decision.filtered_tools}
    assert "list_files" in tool_names
    assert "read_file" in tool_names
    assert "web_search" not in tool_names


def test_web_search_context_factual():
    """Test: Web search context + factual mode -> web_search available."""
    user_msg = "What's the latest Python version today?"
    tools = [make_tool("web_search", "web"), make_tool("list_files", "file")]
    guidance = make_guidance(QueryMode.FACTUAL)

    decision = capability_decide(user_msg, tools, guidance)

    assert decision.capability_required == "research"
    assert decision.tool_requirement == "possible"
    assert len(decision.filtered_tools) == 1
    assert decision.filtered_tools[0].name == "web_search"


def test_code_execution_context():
    """Test: Code execution context + coding mode -> execute_code available."""
    user_msg = "Please try running the following Python function in the sandbox"
    tools = [make_tool("execute_code", "code"), make_tool("list_files", "file")]
    guidance = make_guidance(QueryMode.CODING)

    decision = capability_decide(user_msg, tools, guidance)

    assert decision.capability_required == "tool"
    assert decision.tool_requirement == "possible"
    assert decision.action_mode == "execute"
    assert decision.confidence == "medium"
    assert len(decision.filtered_tools) == 1
    assert decision.filtered_tools[0].name == "execute_code"


def test_ambiguous_request_preserves_tools():
    """Test: Ambiguous request -> all tools preserved (conservative)."""
    user_msg = "Investigate why my project is broken"
    tools = [make_tool("list_files", "file"), make_tool("read_file", "file"), make_tool("web_search", "web")]
    guidance = make_guidance(QueryMode.ANALYSIS)

    decision = capability_decide(user_msg, tools, guidance)

    # Conservative: all tools available when uncertain
    assert len(decision.filtered_tools) == 3
    assert decision.confidence in ("low", "medium")


def test_disabled_tool_not_in_filtered():
    """Test: Disabled tool is not included in filtered tools."""
    from backend.tools.registry import ToolRegistry

    # Use a clean registry
    test_registry = ToolRegistry()
    test_registry.register(make_tool("list_files", "file"))
    test_registry.register(make_tool("read_file", "file"))
    test_registry.disable("read_file")

    tools = test_registry.get_enabled()
    guidance = make_guidance(QueryMode.INSTRUCTIONAL)

    user_msg = "List files in project"
    decision = capability_decide(user_msg, tools, guidance)

    # Only enabled tools should be in filtered
    assert len(decision.filtered_tools) == 1
    assert decision.filtered_tools[0].name == "list_files"


def test_coding_mode_all_tools():
    """Test: Coding mode without explicit execution -> the Code path is
    selected (SG-0469), while all tools stay available for the in-chat
    reply (the decision is the escalation signal, not a tool filter)."""
    user_msg = "Write a Python function"
    tools = [make_tool("list_files", "file"), make_tool("execute_code", "code")]
    guidance = make_guidance(QueryMode.CODING)

    decision = capability_decide(user_msg, tools, guidance)

    # Code-generation request -> dedicated Code path (was: generic "tool").
    assert decision.capability_required == "code"
    assert decision.tool_requirement == "possible"
    assert decision.confidence == "high"
    assert len(decision.filtered_tools) == 2


def test_factual_question_no_tools():
    """Test: Simple factual question -> no tools."""
    user_msg = "Capital of France?"
    tools = [make_tool("web_search", "web"), make_tool("list_files", "file")]
    guidance = make_guidance(QueryMode.FACTUAL)

    decision = capability_decide(user_msg, tools, guidance)

    # Factual question with direct answer trigger doesn't need tools
    assert decision.capability_required == "none"
    assert len(decision.filtered_tools) == 0


def test_phase6_signals_preserved():
    """Test: Phase 6 response guidance remains functional."""
    user_msg = "What is Python?"

    signals = detect_intent_signals(user_msg)
    mode = classify_query_mode(user_msg)

    # Phase 6 signals should work
    assert signals.wants_direct_answer is True
    assert mode == QueryMode.FACTUAL
    assert signals.capability_hint == "none"
    assert signals.tool_need == "none"


def test_capability_decision_structure():
    """Test: CapabilityDecision has all expected fields."""
    user_msg = "List files"
    tools = [make_tool("list_files", "file")]
    guidance = make_guidance(QueryMode.INSTRUCTIONAL)

    decision = capability_decide(user_msg, tools, guidance)

    # Verify all dataclass fields exist
    assert hasattr(decision, "capability_required")
    assert hasattr(decision, "tool_requirement")
    assert hasattr(decision, "action_mode")
    assert hasattr(decision, "confidence")
    assert hasattr(decision, "filtered_tools")
    assert hasattr(decision, "reasoning")
    assert hasattr(decision, "phase6_tool_signals")
    assert decision.reasoning != ""


def test_no_regressions_max_tool_rounds():
    """Test: MAX_TOOL_ROUNDS constant unchanged."""
    from backend.providers import MAX_TOOL_ROUNDS, DEFAULT_TOOL_TIMEOUT
    assert MAX_TOOL_ROUNDS == 10
    assert DEFAULT_TOOL_TIMEOUT == 30.0


# ============================================================================
# December 5 P1 batch (SG-0463/0466/0467/0469/0481/0470/0485): mode-by-mode
# selection matrix. Unlike the hand-crafted-guidance tests above, these
# drive the REAL pipeline — analyze_request() classifies the message, then
# capability_decide() selects — so a mode the classifier never produces
# cannot silently satisfy a cell. "ALL" means every enabled tool stays
# available for the in-chat reply (code/artifact decisions are escalation
# signals, not tool filters); "NONE" means an empty filtered list.
# ============================================================================

_MATRIX = [
    # (message, expected mode, capability, requirement, tools, action)
    ("List the files in the project.", "factual", "tool", "required", {"list_files"}, "execute"),
    ("Search the web for Python news", "conversational", "research", "required", {"web_search"}, "execute"),
    ("What is 6 * 7?", "factual", "tool", "required", {"calculate_arithmetic"}, "execute"),
    ("Create a bar chart of quarterly sales.", "conversational", "tool", "required", {"create_bar_chart"}, "execute"),
    ("What is Python?", "factual", "none", "none", set(), "answer"),
    ("Capital of France?", "factual", "none", "none", set(), "answer"),
    ("Explain Python lists", "conversational", "none", "none", set(), "answer"),
    ("Explain the project structure", "conversational", "file", "possible", {"list_files", "read_file"}, "investigate"),
    ("Write a Python function to sort a list", "coding", "code", "possible", "ALL", "execute"),
    ("Fix the bug in my login handler that crashes on empty passwords", "coding", "code", "possible", "ALL", "execute"),
    ("Debug this code: it throws KeyError on line 12", "coding", "code", "possible", "ALL", "execute"),
    ("Write a project status report", "conversational", "artifact", "possible", "ALL", "transform"),
    ("Create a landing page for my bakery", "conversational", "artifact", "possible", "ALL", "transform"),
    ("Draft a document summarizing the Q3 results", "conversational", "artifact", "possible", "ALL", "transform"),
    ("Write a poem about the sea", "creative", "none", "none", set(), "answer"),
    ("Write a poem about today's election news", "creative", "research", "possible", {"web_search"}, "investigate"),
    ("What's the latest Python version today?", "conversational", "research", "possible", {"web_search"}, "investigate"),
    ("Show me the project structure", "conversational", "file", "possible", {"list_files", "read_file"}, "investigate"),
    ("Please try running the following Python function in the sandbox", "conversational", "tool", "possible", {"execute_code"}, "execute"),
    ("Investigate why my project is broken", "conversational", "file", "possible", {"list_files", "read_file"}, "investigate"),
    ("Explain that", "conversational", "none", "none", set(), "clarify"),
    ("Create a presentation about our product", "conversational", "artifact", "possible", "ALL", "transform"),
    ("Build a small web app that tracks expenses", "conversational", "artifact", "possible", "ALL", "transform"),
    ("Summarize the latest project news", "conversational", "file", "possible", {"list_files", "read_file"}, "investigate"),
]


def _real_guidance(user_message: str):
    """Run the real Phase 6 classifier (no hand-crafted guidance)."""
    from backend.response_intelligence import analyze_request

    class MockDB:
        pass

    return asyncio.run(analyze_request(
        messages=[{"role": "user", "content": user_message}],
        model_id="ollama::llama3", temperature=0.7, chat_id=None, db=MockDB(),
    ))


def test_selection_matrix_covers_all_modes():
    """SG-0463: every QueryMode appears in the matrix (a mode the
    classifier never produces cannot silently satisfy a cell)."""
    modes = {row[1] for row in _MATRIX}
    assert modes == {"factual", "conversational", "coding", "creative"}
    # Instructional and analysis are covered by the hand-crafted tests
    # above (filesystem_context_instructional, ambiguous_request_preserves_tools).


@pytest.mark.parametrize(
    "user_message,mode,capability,requirement,tools,action", _MATRIX,
    ids=[f"case-{i}" for i in range(len(_MATRIX))],
)
def test_selection_matrix(user_message, mode, capability, requirement, tools, action):
    """SG-0463/0466/0467: the real pipeline auto-selects the right
    capability per mode and request type — tool-needing requests trigger
    the right tool, search-needing requests trigger search, and non-tool
    requests get no tools."""
    import pytest

    guidance = _real_guidance(user_message)
    assert guidance.mode.value == mode, f"mode for {user_message!r}"
    enabled = registry.get_enabled()
    decision = capability_decide(user_message, enabled, guidance)
    assert decision.capability_required == capability, f"capability for {user_message!r}"
    assert decision.tool_requirement == requirement, f"requirement for {user_message!r}"
    assert decision.action_mode == action, f"action for {user_message!r}"
    if tools == "ALL":
        assert {t.name for t in decision.filtered_tools} == {t.name for t in enabled}
    else:
        assert {t.name for t in decision.filtered_tools} == tools


def test_phase6_hint_is_consumed_when_local_signals_are_silent():
    """SG-0463/0466/0467: Phase 6 capability_hint/tool_need is the
    tiebreaker when local keyword branches are inconclusive. (Before
    this batch, detect_capability_signals ignored its guidance_intent
    argument, so these hints were computed and then dropped.)"""
    tools = [
        make_tool("list_files", "file"),
        make_tool("read_file", "file"),
        make_tool("web_search", "web"),
    ]
    file_guidance = make_guidance(
        QueryMode.CONVERSATIONAL,
        IntentSignal(capability_hint="file", tool_need="possible"),
    )
    decision = capability_decide("Tell me about the quarterly numbers", tools, file_guidance)
    assert decision.capability_required == "file"
    assert decision.tool_requirement == "possible"
    assert {t.name for t in decision.filtered_tools} == {"list_files", "read_file"}
    assert decision.phase6_tool_signals is True

    web_guidance = make_guidance(
        QueryMode.CONVERSATIONAL,
        IntentSignal(capability_hint="web", tool_need="likely"),
    )
    decision = capability_decide("Anything new with the launch?", tools, web_guidance)
    assert decision.capability_required == "research"
    assert decision.tool_requirement == "required"
    assert [t.name for t in decision.filtered_tools] == ["web_search"]
    assert decision.phase6_tool_signals is True

    none_guidance = make_guidance(QueryMode.CONVERSATIONAL, IntentSignal())
    decision = capability_decide("Tell me about the quarterly numbers", tools, none_guidance)
    assert decision.capability_required == "none"
    assert decision.phase6_tool_signals is False


def test_artifact_and_code_decisions_keep_reply_tools():
    """SG-0469/0470: code/artifact decisions are escalation signals, not
    tool filters — the in-chat reply keeps every enabled tool."""
    tools = [make_tool("list_files", "file"), make_tool("web_search", "web")]
    for message, capability in (
        ("Write a Python function to sort a list", "code"),
        ("Write a project status report", "artifact"),
    ):
        decision = capability_decide(message, tools, make_guidance(QueryMode.CONVERSATIONAL))
        assert decision.capability_required == capability
        assert {t.name for t in decision.filtered_tools} == {"list_files", "web_search"}


def test_code_request_with_execution_signal_prefers_the_tool():
    """SG-0466: 'run this function in the sandbox' asks for execution,
    not for the Code Agent — the execute_code tool wins over the code
    escalation branch."""
    tools = [make_tool("execute_code", "code"), make_tool("list_files", "file")]
    decision = capability_decide(
        "Please try running the following Python function in the sandbox",
        tools, make_guidance(QueryMode.CODING),
    )
    assert decision.capability_required == "tool"
    assert [t.name for t in decision.filtered_tools] == ["execute_code"]


if __name__ == "__main__":
    import pytest
    pytest.main([__file__, "-v"])