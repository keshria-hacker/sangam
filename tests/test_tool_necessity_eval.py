"""Tool-necessity eval (SG-0264/SG-0265/SG-0278).

Scores the real capability pipeline against the labelled cases in
``backend.response_intelligence.tool_necessity_eval``. Thresholds are
recorded in RESUME.md (D-AB-1): need accuracy >= 90%, selection
accuracy >= 90%, 0 false positives on the no-tool slice. The baseline
before the heuristic fix was need 52/58, selection 39/53, 8 false
positives (test-results/dec05-agent-behaviour-eval-baseline.log); the
fix must clear all three thresholds, and these tests pin that.
"""
from __future__ import annotations

from backend.response_intelligence.tool_necessity_eval import (
    EVAL_CASES,
    evaluate_tool_necessity,
)


def test_eval_clears_all_thresholds():
    result = evaluate_tool_necessity()
    assert result["need_accuracy"] >= 0.90, (
        f"need accuracy {result['need_accuracy']:.3f} "
        f"({result['need_passed']}/{result['need_total']}) below 0.90; "
        f"failures: {[r['prompt'] for r in result['rows'] if not r['need_ok']]}"
    )
    assert result["selection_accuracy"] >= 0.90, (
        f"selection accuracy {result['selection_accuracy']:.3f} "
        f"({result['selection_passed']}/{result['selection_total']}) below 0.90; "
        f"failures: {[r['prompt'] for r in result['rows'] if r['selection_ok'] is False]}"
    )
    assert result["false_positives"] == 0, (
        "false positives on the no-tool slice: "
        f"{[r['prompt'] for r in result['rows'] if r['false_positive']]}"
    )
    assert result["ok"] is True


def test_eval_covers_the_whole_set():
    assert len(EVAL_CASES) == 105  # 58 + P9 x20 + P10 x16 + P47 workflow x6 + P48 delegate x5
    result = evaluate_tool_necessity()
    assert result["need_total"] == 105
    # 5 code/artifact cases measure need only (selection N/A by design).
    assert result["selection_total"] == 100  # 53 + 20 + 16 + P47 workflow x6 + P48 delegate x5
    assert len(result["rows"]) == 105


def test_no_tool_slice_offers_nothing():
    result = evaluate_tool_necessity()
    no_tool = [r for r in result["rows"] if r["need"] == "none"]
    assert len(no_tool) == 19
    assert all(r["offered"] == [] for r in no_tool)


def test_guidance_builders_agree():
    """The scorer's production builder (analyze_request) and the
    direct sync classifiers must decide every eval case identically —
    the profile step in analyze_request must not change any outcome
    for these single-turn prompts."""
    from backend.response_intelligence.tool_necessity_eval import (
        _direct_guidance,
        _production_guidance,
    )

    production = evaluate_tool_necessity(guidance_builder=_production_guidance)
    direct = evaluate_tool_necessity(guidance_builder=_direct_guidance)
    for p_row, d_row in zip(production["rows"], direct["rows"], strict=False):
        assert p_row["prompt"] == d_row["prompt"]
        assert p_row["decided_need"] == d_row["decided_need"], p_row["prompt"]
        assert p_row["offered"] == d_row["offered"], p_row["prompt"]


def test_non_builtin_tools_pass_through_no_tool_branches():
    """D-AB-1 second amendment: the no-tool branches offer [] for the
    builtin vocabulary but must not silently drop a tool outside it —
    the heuristic cannot judge a custom tool's necessity, and the
    provider loop drops model calls for unoffered tools (this is what
    broke tests/test_e2e.py, whose registry holds only a custom
    test_tool, on the signalless message "Test tool execution")."""
    from backend.capability_orchestration import capability_decide
    from backend.response_intelligence.tool_necessity_eval import (
        _direct_guidance,
    )
    from backend.tools.schemas import ToolDefinition

    custom = ToolDefinition(
        name="test_tool",
        description="A custom tool outside the builtin vocabulary.",
        parameters={"type": "object", "properties": {"query": {"type": "string"}}},
        handler=None,
    )
    guidance = _direct_guidance("Test tool execution")
    decision = capability_decide("Test tool execution", [custom], guidance)
    assert decision.tool_requirement == "none"
    assert [t.name for t in decision.filtered_tools] == ["test_tool"]


def test_builtin_only_registry_still_offers_nothing_for_signalless_prompt():
    """The pass-through above must not reopen the SG-0278 hole: over
    the real (builtin-only) registry a signalless prompt offers []."""
    from backend.capability_orchestration import capability_decide
    from backend.response_intelligence.tool_necessity_eval import (
        _direct_guidance,
    )
    from backend.tools import builtin  # noqa: F401  (registers builtin tools)
    from backend.tools.registry import registry

    guidance = _direct_guidance("Test tool execution")
    decision = capability_decide(
        "Test tool execution", registry.get_enabled(), guidance)
    assert decision.tool_requirement == "none"
    assert decision.filtered_tools == []


def test_builtin_tool_names_match_the_registered_builtins():
    """BUILTIN_TOOL_NAMES must stay in sync with the builtin tool
    definitions — a renamed tool (the chart tools are
    create_bar_chart/create_line_chart, not bar_chart/line_chart)
    would otherwise leak through the pass-through as 'unknown' and
    reopen the SG-0278 hole on every no-tool prompt. Compared against
    the tool objects themselves (not the live registry, which other
    tests may extend with custom tools)."""
    from backend.capability_orchestration import BUILTIN_TOOL_NAMES
    from backend.tools.builtin import (
        ask_user_tool,
        calendar_create_event_tool,
        calendar_delete_event_tool,
        calendar_list_events_tool,
        calendar_update_event_tool,
        code_map_tool,
        diary_write_tool,
        edit_file_tool,
        email_create_draft_tool,
        email_list_messages_tool,
        email_read_message_tool,
        execute_code_tool,
        generate_image_tool,
        git_commit_tool,
        git_diff_tool,
        git_log_tool,
        git_status_tool,
        list_files_tool,
        programmatic_tools_tool,
        read_file_tool,
        render_motion_scene_tool,
        run_bash_tool,
        wait_timer_tool,
        web_search_tool,
        write_file_tool,
    )
    from backend.tools.calculator import arithmetic_tool
    from backend.tools.charts import bar_chart_tool, line_chart_tool
    from backend.tools.computer_tools import COMPUTER_TOOLS
    from backend.tools.feature_tools import FEATURE_TOOLS
    from backend.tools.surface_tools import SURFACE_TOOLS
    from backend.tools.undo_tools import UNDO_TOOLS

    assert {t.name for t in (
        web_search_tool, arithmetic_tool, bar_chart_tool, line_chart_tool,
        read_file_tool, list_files_tool, execute_code_tool,
        generate_image_tool, render_motion_scene_tool, write_file_tool,
        edit_file_tool, run_bash_tool, code_map_tool,
        # P7-8 calendar, P7-9 email, P7-10 programmatic (21)
        calendar_list_events_tool, calendar_create_event_tool,
        calendar_update_event_tool, calendar_delete_event_tool,
        email_list_messages_tool, email_read_message_tool,
        email_create_draft_tool, programmatic_tools_tool,
        # P8-CODE-1 git x4 + P8-AGENT-2 x3 (28)
        git_status_tool, git_diff_tool, git_log_tool, git_commit_tool,
        ask_user_tool, wait_timer_tool, diary_write_tool,
        # P9-AGENT-LIVE feature tools x20 (48 total)
        *FEATURE_TOOLS,
        # P47-SURFACE-SETTINGS surface/settings/model tools x5
        *SURFACE_TOOLS,
        # P48-UNDO journal tools x2 (delegation x4 + night x2 ride
        # FEATURE_TOOLS above; 78 -> 86 total)
        *UNDO_TOOLS, *COMPUTER_TOOLS,
    )} == set(BUILTIN_TOOL_NAMES)
