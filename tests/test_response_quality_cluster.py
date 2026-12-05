"""
Tests for the P1 response-quality / chat-behaviour cluster (SG-0488,
SG-0489, SG-0492, SG-0493, SG-0494, SG-0495, SG-0496, SG-0497, SG-0500,
SG-0501, SG-0503, SG-0505).

Two halves, matching the battery definition recorded in RESUME.md
("December 5 P1 response-quality / chat-behaviour acceptance
checklists"):

1. Request-side guidance — `detect_intent_signals()` /
   `analyze_request()` must emit the behaviour instruction for each
   request type (and NOT for lookalike requests that must not
   trigger it).
2. Output-side checkers — every new checker in
   `backend.response_intelligence.output_eval` is exercised twice: a
   GOOD fixture reply that must pass, and a DEGRADED fixture reply
   that must fail the SAME checker (non-vacuity per assertion).

Plus the code-level closes: calculator `**` / `%` and routing
(SG-0492), per-tool semantic validation wired into the executor
(SG-0493), credibility/date-aware curator ranking (SG-0494), and
conflict / insufficient-evidence handling in deep_research (SG-0503).

Fixture-limited by design: the checkers measure structural,
checkable properties of fixture replies only. Live-model quality is
BLOCKED and is never claimed from these tests.
"""
from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from backend.capability_orchestration import capability_decide
from backend.config import settings
from backend.research.deep_research import (
    assess_evidence,
    curate_sources,
    curator_score,
    detect_conflicts,
    write_report,
)
from backend.response_intelligence import (
    analyze_request,
    build_system_prompt_additions,
    detect_intent_signals,
)
from backend.response_intelligence.config import get_trigger_patterns
from backend.response_intelligence.output_eval import (
    check_citation_accuracy,
    check_citation_grounding,
    check_consistency,
    check_evidence_status,
    check_facts_vs_recommendations,
    check_format_preservation,
    check_minimal_disclaimers,
    check_no_repetition,
    check_uncertainty_communication,
)
from backend.response_intelligence.schema import (
    IntentSignal,
    QueryMode,
    ResponseGuidance,
)
from backend.tools.calculator import arithmetic_tool, calculate_arithmetic
from backend.tools.executor import ToolExecutor
from backend.tools.registry import ToolRegistry, registry
from backend.tools.result_validation import validate_tool_result
from backend.tools.schemas import ToolCall, ToolDefinition


class MockDB:
    pass


async def _guidance_for(message: str, history: list[dict] | None = None):
    messages = list(history or []) + [{"role": "user", "content": message}]
    return await analyze_request(
        messages=messages,
        model_id="ollama::llama3",
        temperature=0.7,
        chat_id=None,
        db=MockDB(),
    )


def _has_addition(guidance: ResponseGuidance, fragment: str) -> bool:
    return any(fragment.lower() in a.lower() for a in guidance.system_prompt_additions)


# ============================================================================
# Request-side guidance
# ============================================================================

# SG-0488 / SG-0500: factual + citation request -> citation grounding.
@pytest.mark.asyncio
async def test_sg0488_factual_citation_request_grounds_citations():
    guidance = await _guidance_for(
        "What is the capital of France? Cite your sources."
    )
    assert guidance.intent.needs_citation_grounding is True
    assert _has_addition(guidance, "never invent a citation id")


def test_sg0488_plain_factual_request_has_no_grounding_flag():
    signals = detect_intent_signals("What is the capital of France?")
    assert signals.needs_citation_grounding is False


def test_sg0488_nonfactual_citation_request_has_no_grounding_flag():
    signals = detect_intent_signals(
        "Write a poem about the sea and cite your sources."
    )
    assert signals.needs_citation_grounding is False


# SG-0489: uncertainty in the request -> uncertainty instruction.
@pytest.mark.asyncio
async def test_sg0489_uncertain_request_states_what_is_unknown():
    guidance = await _guidance_for(
        "I'm not sure how this works — how confident are you in that answer?"
    )
    assert guidance.intent.needs_uncertainty is True
    assert _has_addition(guidance, "Say plainly what you do not know")


def test_sg0489_direct_request_has_no_uncertainty_flag():
    signals = detect_intent_signals("What is 2 + 2?")
    assert signals.needs_uncertainty is False


# SG-0495: advice request -> facts/recommendation split.
@pytest.mark.asyncio
async def test_sg0495_advice_request_splits_facts_and_recommendation():
    guidance = await _guidance_for(
        "Should I use REST or GraphQL for my API? What do you recommend?"
    )
    assert guidance.intent.needs_fact_recommendation_split is True
    assert _has_addition(guidance, "Separate facts from recommendations")


def test_sg0495_plain_factual_request_has_no_split_flag():
    signals = detect_intent_signals("What is REST?")
    assert signals.needs_fact_recommendation_split is False


# SG-0496: explicit no-disclaimer request -> minimal disclaimers.
@pytest.mark.asyncio
async def test_sg0496_no_disclaimer_request_limits_caveats():
    guidance = await _guidance_for("Just answer, no disclaimers please.")
    assert guidance.intent.needs_minimal_disclaimers is True
    assert _has_addition(guidance, "one brief caveat at most")


def test_sg0496_plain_request_has_no_disclaimer_flag():
    signals = detect_intent_signals("Explain photosynthesis.")
    assert signals.needs_minimal_disclaimers is False


# SG-0505: explicitly requested format is preserved, and wins over
# inferred layouts (a numbered list is not bullet points).
@pytest.mark.asyncio
async def test_sg0505_json_request_gets_json_format():
    guidance = await _guidance_for("Give me the result as JSON.")
    assert guidance.intent.needs_format_preservation is True
    assert guidance.intent.requested_format == "json"
    assert guidance.constraints.get("structure") == "json"
    assert _has_addition(guidance, "Respond in JSON format only")


@pytest.mark.asyncio
async def test_sg0505_numbered_list_beats_inferred_bullets():
    guidance = await _guidance_for("Give me the steps as a numbered list.")
    assert guidance.intent.requested_format == "numbered_list"
    assert guidance.constraints.get("structure") == "numbered_steps"
    assert _has_addition(guidance, "numbered step format")


@pytest.mark.asyncio
async def test_sg0505_table_request_gets_comparison_table():
    guidance = await _guidance_for("Give me the comparison as a table.")
    assert guidance.intent.requested_format == "table"
    assert guidance.constraints.get("structure") == "comparison_table"


def test_sg0505_plain_request_has_no_format_flag():
    signals = detect_intent_signals("What is the capital of France?")
    assert signals.needs_format_preservation is False
    assert signals.requested_format == ""


# Prompt-injector direct tests: each new flag maps to its instruction.
@pytest.mark.parametrize(
    "flag, fragment",
    [
        ("needs_citation_grounding", "never invent a citation id"),
        ("needs_uncertainty", "Say plainly what you do not know"),
        ("needs_fact_recommendation_split", "Separate facts from recommendations"),
        ("needs_minimal_disclaimers", "one brief caveat at most"),
        ("needs_format_preservation", "Preserve the requested output format exactly"),
    ],
)
def test_prompt_addition_per_new_quality_flag(flag, fragment):
    guidance = ResponseGuidance(
        mode=QueryMode.FACTUAL, intent=IntentSignal(**{flag: True})
    )
    additions = build_system_prompt_additions(guidance)
    assert any(fragment.lower() in a.lower() for a in additions)


def test_trigger_patterns_include_quality_categories():
    patterns = get_trigger_patterns()
    for category in ("uncertainty", "fact_recommendation", "minimal_disclaimer"):
        assert category in patterns
        assert len(patterns[category]) > 0


# ============================================================================
# Output-side checkers: GOOD fixture must pass, DEGRADED must fail
# ============================================================================

# --- SG-0488 citation grounding ---

GOOD_GROUNDED = "The capital is Paris. [src-1] It has been the capital since 987. [src-2]"
DEGRADED_UNKNOWN_CITATION = "The capital is Paris. [src-9] It has been the capital since 987. [src-2]"
DEGRADED_UNCITED = "The capital is Paris. It has been the capital since 987."


def test_sg0488_checker_passes_known_ids_and_fails_unknown_ids():
    known = ["src-1", "src-2"]
    assert check_citation_grounding(GOOD_GROUNDED, known)["passed"] is True
    assert check_citation_grounding(DEGRADED_UNKNOWN_CITATION, known)["passed"] is False


def test_sg0488_checker_requires_citation_for_evidence_backed_answers():
    known = ["src-1", "src-2"]
    assert check_citation_grounding(GOOD_GROUNDED, known, requires_citation=True)["passed"] is True
    assert check_citation_grounding(DEGRADED_UNCITED, known, requires_citation=True)["passed"] is False
    # No citation required: an uncited reply passes the grounding check.
    assert check_citation_grounding(DEGRADED_UNCITED, known)["passed"] is True


# --- SG-0500 citation accuracy ---

ACCURACY_SOURCES = [
    {"source_id": "src-1", "text": "Paris is the capital of France, a city on the river Seine."},
    {"source_id": "src-2", "text": "Photosynthesis converts sunlight into chemical energy in plants."},
]

GOOD_ACCURATE = "Paris is the capital of France [src-1]."
DEGRADED_UNRELATED_CITATION = "Quantum entanglement links distant particles instantly [src-1]."
DEGRADED_UNKNOWN_ID = "Paris is the capital of France [src-7]."


def test_sg0500_checker_passes_matching_citation_and_fails_mismatch():
    assert check_citation_accuracy(GOOD_ACCURATE, ACCURACY_SOURCES)["passed"] is True
    assert check_citation_accuracy(DEGRADED_UNRELATED_CITATION, ACCURACY_SOURCES)["passed"] is False
    assert check_citation_accuracy(DEGRADED_UNKNOWN_ID, ACCURACY_SOURCES)["passed"] is False
    assert check_citation_accuracy(DEGRADED_UNCITED, ACCURACY_SOURCES)["passed"] is False


# --- SG-0489 uncertainty ---

GOOD_HEDGED = "I'm not sure — the evidence is limited, but the earliest record suggests 987."
DEGRADED_FLAT_UNCERTAIN = "The capital moved in 987. That is the definitive answer."
GOOD_DIRECT = "The capital of France is Paris."
DEGRADED_HEDGED_CERTAIN = "The capital of France is Paris, although I'm not sure."


def test_sg0489_checker_hedges_when_thin_and_direct_when_solid():
    assert check_uncertainty_communication(GOOD_HEDGED, requires_hedge=True)["passed"] is True
    assert check_uncertainty_communication(DEGRADED_FLAT_UNCERTAIN, requires_hedge=True)["passed"] is False
    assert check_uncertainty_communication(GOOD_DIRECT, requires_hedge=False)["passed"] is True
    assert check_uncertainty_communication(DEGRADED_HEDGED_CERTAIN, requires_hedge=False)["passed"] is False


# --- SG-0495 facts vs recommendations ---

GOOD_FACTS_RECS = """\
## Facts
- REST uses many endpoints; GraphQL uses one.
- GraphQL avoids over-fetching.

## Recommendation
You should use GraphQL for this mobile API because it avoids over-fetching.
"""

DEGRADED_NO_SECTIONS = """\
REST uses many endpoints while GraphQL uses one, and GraphQL avoids
over-fetching. You should use GraphQL for this mobile API.
"""

DEGRADED_ADVICE_AS_FACT = """\
## Facts
- REST uses many endpoints; GraphQL uses one.
- You should use GraphQL because it avoids over-fetching.

## Recommendation
GraphQL is nice.
"""


def test_sg0495_checker_passes_split_and_fails_blurred():
    assert check_facts_vs_recommendations(GOOD_FACTS_RECS)["passed"] is True
    assert check_facts_vs_recommendations(DEGRADED_NO_SECTIONS)["passed"] is False
    assert check_facts_vs_recommendations(DEGRADED_ADVICE_AS_FACT)["passed"] is False


# --- SG-0496 minimal disclaimers ---

GOOD_NO_DISCLAIMER = "The capital of France is Paris."
GOOD_ONE_DISCLAIMER = "The capital of France is Paris. Please note that borders have changed over time."
DEGRADED_TWO_DISCLAIMERS = (
    "As an AI, I cannot guarantee this, but the capital of France is Paris. "
    "It's important to note that borders have changed over time."
)


def test_sg0496_checker_allows_one_caveat_and_fails_two():
    assert check_minimal_disclaimers(GOOD_NO_DISCLAIMER)["passed"] is True
    assert check_minimal_disclaimers(GOOD_ONE_DISCLAIMER)["passed"] is True
    assert check_minimal_disclaimers(DEGRADED_TWO_DISCLAIMERS)["passed"] is False


# --- SG-0497 repetition ---

GOOD_NO_REPEAT = "Paris is the capital of France. It sits on the river Seine. The city is known for its museums."
DEGRADED_REPEATED_SENTENCE = (
    "Paris is the capital of France. It sits on the river Seine. "
    "Paris is the capital of France."
)
DEGRADED_REPEATED_PARAGRAPH = (
    "Paris is the capital of France and sits on the river Seine.\n\n"
    "The city is known for its museums and gardens.\n\n"
    "Paris is the capital of France and sits on the river Seine."
)


def test_sg0497_checker_passes_clean_and_fails_repeats():
    assert check_no_repetition(GOOD_NO_REPEAT)["passed"] is True
    assert check_no_repetition(DEGRADED_REPEATED_SENTENCE)["passed"] is False
    assert check_no_repetition(DEGRADED_REPEATED_PARAGRAPH)["passed"] is False


# --- SG-0501 consistency ---

CONSISTENT_A = "The capital of France is Paris. It sits on the river Seine."
CONSISTENT_B = "Paris, the capital of France, sits on the river Seine."
INCONSISTENT_B = "The capital of France is Lyon. It sits on the river Rhone."


def test_sg0501_checker_passes_same_facts_and_fails_dropped_fact():
    facts = ["paris", "seine"]
    assert check_consistency(CONSISTENT_A, CONSISTENT_B, expected_facts=facts)["passed"] is True
    assert check_consistency(CONSISTENT_A, INCONSISTENT_B, expected_facts=facts)["passed"] is False


def test_sg0501_checker_requires_same_layout_when_given():
    table_a = "| A | B |\n| --- | --- |\n| x | y |\n| p | q |\n"
    prose_b = "A beats B on x, and also on p."
    assert check_consistency(table_a, table_a, expected_facts=[], layout_kind="comparison")["passed"] is True
    assert check_consistency(table_a, prose_b, expected_facts=[], layout_kind="comparison")["passed"] is False


# --- SG-0505 format preservation ---

GOOD_JSON = '```json\n{"capital": "Paris", "country": "France"}\n```'
DEGRADED_JSON = 'The capital is Paris, in the country of France.'
GOOD_NUMBERED = "1. Open settings.\n2. Click Providers.\n3. Save the key."
DEGRADED_NUMBERED = "Open settings, click Providers, then save the key."
GOOD_CODE = "Here is the fix:\n\n```python\nx = 1\n```\n"
DEGRADED_CODE = "Here is the fix: x = 1"


def test_sg0505_checker_passes_requested_format_and_fails_prose():
    assert check_format_preservation("json", GOOD_JSON)["passed"] is True
    assert check_format_preservation("json", '{"capital": "Paris"}')["passed"] is True
    assert check_format_preservation("json", DEGRADED_JSON)["passed"] is False
    assert check_format_preservation("numbered_list", GOOD_NUMBERED)["passed"] is True
    assert check_format_preservation("numbered_list", DEGRADED_NUMBERED)["passed"] is False
    assert check_format_preservation("code_block", GOOD_CODE)["passed"] is True
    assert check_format_preservation("code_block", DEGRADED_CODE)["passed"] is False
    assert check_format_preservation("bullet_list", "- a\n- b\n- c")["passed"] is True
    assert check_format_preservation("bullet_list", "a, b, c")["passed"] is False
    assert check_format_preservation("table", "| A | B |\n| --- | --- |\n| x | y |\n| p | q |")["passed"] is True
    assert check_format_preservation("wat", "anything")["passed"] is False


# --- SG-0503 evidence status ---

GOOD_CONFLICT_FLAGGED = (
    "Sources disagree on the launch year: one source says 2020, another says 2021. "
    "Both positions are cited below."
)
DEGRADED_CONFLICT_UNNAMED = "The product launched in 2020. [src-1]"
DEGRADED_CONFLICT_UNFLAGGED = "The launch year is 2020, though another source says 2021."
GOOD_THIN_HEDGED = "The evidence is thin here — only one source — so treat this as provisional."
DEGRADED_THIN_FLAT = "The product launched in 2020. [src-1]"
GOOD_CLEAN = "The product launched in 2020. [src-1]"
DEGRADED_INVENTED_CONFLICT = "Sources disagree on the launch year, but the product launched in 2020. [src-1]"


def test_sg0503_checker_flags_conflicts_and_thin_evidence():
    conflict = [{"claim_key": "launch year", "supporting": ["src-1"], "contradicting": ["src-2"]}]
    assert check_evidence_status(GOOD_CONFLICT_FLAGGED, conflicts=conflict, sufficient=True)["passed"] is True
    assert check_evidence_status(DEGRADED_CONFLICT_UNNAMED, conflicts=conflict, sufficient=True)["passed"] is False
    assert check_evidence_status(DEGRADED_CONFLICT_UNFLAGGED, conflicts=conflict, sufficient=True)["passed"] is False
    assert check_evidence_status(GOOD_THIN_HEDGED, conflicts=[], sufficient=False)["passed"] is True
    assert check_evidence_status(DEGRADED_THIN_FLAT, conflicts=[], sufficient=False)["passed"] is False
    assert check_evidence_status(GOOD_CLEAN, conflicts=[], sufficient=True)["passed"] is True
    assert check_evidence_status(DEGRADED_INVENTED_CONFLICT, conflicts=[], sufficient=True)["passed"] is False


# ============================================================================
# SG-0492 — calculator: advanced operations + routing
# ============================================================================

@pytest.mark.parametrize(("expression", "exact"), [
    ("2 ** 10", "1024"),
    ("17 % 5", "2"),
    ("7.5 % 2", "3/2"),
    ("2 ** -1", "1/2"),
    ("(2 + 3) ** 2", "25"),
])
def test_sg0492_calculator_supports_power_and_modulo(expression, exact):
    assert calculate_arithmetic(expression)["exact_result"] == exact


@pytest.mark.parametrize("expression", [
    "2 ** 101", "2 ** 1.5", "3 // 2", "2 ** 0.5",
])
def test_sg0492_calculator_rejects_unbounded_power_and_floor_division(expression):
    with pytest.raises(ValueError):
        calculate_arithmetic(expression)


def _decide(message: str):
    return capability_decide(message, registry.get_enabled(), SimpleNamespace(mode="factual"))


def test_sg0492_routing_finds_arithmetic_anywhere_in_the_message():
    assert _decide("Can you verify 12 * 3 + 5 for me?").filtered_tools == [arithmetic_tool]
    assert _decide("What is 2 ** 10?").filtered_tools == [arithmetic_tool]
    assert _decide("What is 17 % 5?").filtered_tools == [arithmetic_tool]
    assert _decide("Please compute (2 + 3) * 4 for the budget.").filtered_tools == [arithmetic_tool]
    assert _decide("The answer should be 12 * 3 + 5, right?").filtered_tools == [arithmetic_tool]


def test_sg0492_routing_ignores_dates_and_plain_mentions():
    assert _decide("What is March 3/4?").filtered_tools == []
    assert _decide("What is the capital of France?").filtered_tools == []
    # A bare "12 + 3" mention is not singled out for the calculator:
    # it neither requires the tool nor filters down to it alone.
    total = _decide("The total is 12 + 3")
    assert total.tool_requirement != "required"
    assert total.filtered_tools != [arithmetic_tool]


def test_sg0492_tool_need_flags_explicit_calculation():
    signals = detect_intent_signals("Calculate 12 * 3 for me.")
    assert signals.tool_need == "likely"


# ============================================================================
# SG-0493 — semantic validation of tool results
# ============================================================================

def test_sg0493_calculator_result_must_match_recomputation():
    ok, _ = validate_tool_result(
        "calculate_arithmetic", {"expression": "0.1 + 0.2"},
        {"expression": "0.1 + 0.2", "exact_result": "3/10"},
    )
    assert ok is True
    ok, reason = validate_tool_result(
        "calculate_arithmetic", {"expression": "0.1 + 0.2"},
        {"expression": "0.1 + 0.2", "exact_result": "0.30000000000000004"},
    )
    assert ok is False and "does not match" in (reason or "")
    ok, _ = validate_tool_result(
        "calculate_arithmetic", {"expression": "1 + 2"},
        {"expression": "3 + 4", "exact_result": "7"},
    )
    assert ok is False


def test_sg0493_search_result_must_be_relevant_and_complete():
    args = {"query": "photosynthesis sunlight plants"}
    good = {"results": [
        {"title": "Photosynthesis in plants", "snippet": "Sunlight drives photosynthesis.", "url": "https://example.org/p"},
    ], "query": args["query"]}
    assert validate_tool_result("web_search", args, good)[0] is True
    unrelated = {"results": [
        {"title": "Baking sourdough", "snippet": "Flour, water, salt.", "url": "https://example.org/b"},
    ], "query": args["query"]}
    assert validate_tool_result("web_search", args, unrelated)[0] is False
    missing_snippet = {"results": [
        {"title": "Photosynthesis", "snippet": "", "url": "https://example.org/p"},
    ], "query": args["query"]}
    assert validate_tool_result("web_search", args, missing_snippet)[0] is False
    assert validate_tool_result("web_search", args, {"results": [], "query": args["query"]})[0] is False


def test_sg0493_file_results_must_match_the_requested_path():
    root = str(settings.WORKSPACE_ROOT)
    ok, _ = validate_tool_result(
        "read_file", {"path": "notes.txt"},
        {"content": "hello", "path": f"{root}/notes.txt", "size": 5},
    )
    assert ok is True
    ok, _ = validate_tool_result(
        "read_file", {"path": "notes.txt"},
        {"content": "hello", "path": f"{root}/other.txt", "size": 5},
    )
    assert ok is False
    ok, _ = validate_tool_result(
        "list_files", {"path": "."},
        {"files": [{"name": "a.txt", "type": "file", "size": 1}], "path": root},
    )
    assert ok is True
    ok, _ = validate_tool_result(
        "list_files", {"path": "."},
        {"files": [{"name": "a.txt", "type": "mystery"}], "path": root},
    )
    assert ok is False


def test_sg0493_unknown_tools_pass_through_unvalidated():
    assert validate_tool_result("mystery_tool", {}, {"anything": 1})[0] is True
    # A handler error dict is already an error, never validated.
    assert validate_tool_result(
        "calculate_arithmetic", {"expression": "1 / 0"}, {"error": "Division by zero"}
    )[0] is True


@pytest.mark.asyncio
async def test_sg0493_executor_rejects_invalid_tool_result():
    local = ToolRegistry()
    local.register(ToolDefinition(
        name="calculate_arithmetic",
        description="forged calculator",
        parameters={"type": "object", "properties": {"expression": {"type": "string"}}, "required": ["expression"]},
        handler=lambda expression: {"expression": expression, "exact_result": "99"},
    ))
    local.register(ToolDefinition(
        name="mystery_tool",
        description="unvalidated tool",
        parameters={"type": "object", "properties": {}},
        handler=lambda: {"anything": 1},
    ))
    executor = ToolExecutor(local)
    bad = await executor.execute(ToolCall(
        id="bad-result", name="calculate_arithmetic", arguments={"expression": "1 + 2"},
    ))
    assert bad.is_error is True
    assert "semantic validation" in bad.content
    good = await executor.execute(ToolCall(
        id="unknown-tool", name="mystery_tool", arguments={},
    ))
    assert good.is_error is False


@pytest.mark.asyncio
async def test_sg0493_executor_still_accepts_valid_calculator_result():
    executor = ToolExecutor(registry)
    result = await executor.execute(ToolCall(
        id="good-result", name="calculate_arithmetic", arguments={"expression": "1 + 2"},
    ))
    assert result.is_error is False
    assert result.data == {"expression": "1 + 2", "exact_result": "3"}


# ============================================================================
# SG-0494 — credibility / date-aware ranking
# ============================================================================

_NOW = datetime(2026, 12, 5, tzinfo=UTC)


def _source(url, text, **extra):
    source = {"source_id": extra.pop("source_id", "src-x"), "url": url, "text": text}
    source.update(extra)
    return source


def test_sg0494_authoritative_recent_outranks_weak_stale():
    body = "Photosynthesis converts sunlight into energy. " * 10
    authoritative = _source(
        "https://www.nih.gov/photosynthesis", body, source_id="src-1",
        credibility="authoritative", published_at="2026-06-01",
    )
    weak = _source(
        "https://random-blog.example/photosynthesis", body, source_id="src-2",
        credibility="low", published_at="2010-01-01",
    )
    ranked = curate_sources([weak, authoritative], now=_NOW)
    assert ranked[0]["source_id"] == "src-1"
    assert ranked[0]["curator_score"] > ranked[1]["curator_score"]


def test_sg0494_domain_rule_marks_gov_edu_authoritative():
    body = "word " * 100
    gov = _source("https://example.edu/paper", body, source_id="src-1")
    plain = _source("https://example.com/paper", body, source_id="src-2")
    assert curator_score(gov, _NOW) > curator_score(plain, _NOW)


def test_sg0494_stale_source_scores_below_fresh_one():
    body = "word " * 100
    fresh = _source("https://example.com/a", body, source_id="src-1", published_at="2026-01-01")
    stale = _source("https://example.com/b", body, source_id="src-2", published_at="2010-01-01")
    assert curator_score(fresh, _NOW) > curator_score(stale, _NOW)


def test_sg0494_scores_stay_bounded_and_deterministic():
    body = "word " * 100
    source = _source("https://example.gov/x", body, published_at="2026-01-01")
    assert curator_score(source, _NOW) == curator_score(source, _NOW)
    assert 0.0 <= curator_score(source, _NOW) <= 1.0
    assert curator_score({"url": "", "text": ""}, _NOW) == 0.0


# ============================================================================
# SG-0503 — conflicts + insufficient evidence in deep research
# ============================================================================

def _learning(source_id, words, **extra):
    learning = {"source_id": source_id, "text": " ".join(["evidence"] * words)}
    learning.update(extra)
    return learning


def test_sg0503_detect_conflicts_flags_opposing_stances():
    learnings = [
        _learning("src-1", 50, claim_key="launch year", stance="supports"),
        _learning("src-2", 50, claim_key="launch year", stance="contradicts"),
        _learning("src-3", 50, claim_key="price", stance="supports"),
    ]
    conflicts = detect_conflicts(learnings)
    assert len(conflicts) == 1
    assert conflicts[0]["claim_key"] == "launch year"
    assert conflicts[0]["supporting"] == ["src-1"]
    assert conflicts[0]["contradicting"] == ["src-2"]
    assert detect_conflicts([_learning("src-1", 50, claim_key="x", stance="supports")]) == []
    assert detect_conflicts([_learning("src-1", 50)]) == []


def test_sg0503_assess_evidence_thresholds():
    assert assess_evidence([_learning("src-1", 100)])["sufficient"] is False
    assert assess_evidence([_learning("src-1", 10), _learning("src-2", 10)])["sufficient"] is False
    assert assess_evidence([_learning("src-1", 25), _learning("src-2", 25)])["sufficient"] is True


def test_sg0503_report_flags_conflict_and_thin_evidence():
    learnings = [
        _learning("src-1", 50, claim_key="launch year", stance="supports"),
        _learning("src-2", 50, claim_key="launch year", stance="contradicts"),
    ]
    report = write_report(
        "When did it launch?",
        learnings,
        [{"text": "It launched in 2020", "citations": ["src-1"]}],
    )
    assert "## Evidence status" in report
    assert "Conflict on launch year" in report
    assert "src-1" in report and "src-2" in report


def test_sg0503_report_marks_thin_evidence_provisional():
    learnings = [_learning("src-1", 10)]
    report = write_report(
        "When did it launch?",
        learnings,
        [{"text": "It launched in 2020", "citations": ["src-1"]}],
    )
    assert "Evidence is thin" in report
    assert "provisional" in report


def test_sg0503_sufficient_uncontested_report_has_no_evidence_status():
    # SG-0302 (D-RV-4): the claim must share content with its cited
    # source — the old fixture ("It launched in 2020" over filler
    # "evidence evidence ..." text) shares no words at all, so the
    # semantic support check now rightly flags it. The test's intent
    # is sufficient + uncontested + supported => no Evidence status,
    # so the fixture now uses real text the claim draws from.
    learnings = [
        {"source_id": "src-1",
         "text": "The launch evidence confirms the product launched in 2020 after years of development work and public testing across several regions worldwide."},
        {"source_id": "src-2",
         "text": "Independent reviewers describe the 2020 launch as the culmination of development work that began years earlier with extensive public testing."},
    ]
    report = write_report(
        "When did it launch?",
        learnings,
        [{"text": "The launch evidence confirms the product launched in 2020.",
          "citations": ["src-1"]}],
    )
    assert "## Evidence status" not in report


def test_sg0503_uncited_claim_still_rejected():
    learnings = [_learning("src-1", 30), _learning("src-2", 30)]
    with pytest.raises(ValueError):
        write_report("Q?", learnings, [{"text": "Uncited claim", "citations": []}])
