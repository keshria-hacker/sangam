"""Deterministic tool-necessity eval (SG-0264/SG-0265/SG-0278).

The response-intelligence layer decides, per request, whether a tool
is necessary and which tools to offer the model (``capability_decide``
over the Phase 6 ``tool_need`` / ``capability_hint`` signals). Until
this batch that judgement was unmeasured: a wrong call either wastes
tool calls or misses needed context, and the fall-through default
offered every tool while stating no tool was needed.

This module is the measurement half — pure, deterministic, test-time
only (mirrors ``output_eval.py``). No production path calls it. It
scores the REAL pipeline (``analyze_request`` -> ``capability_decide``
over the real registry's enabled tools) against a labelled set of
fixture prompts:

* SG-0264 (tool necessary?): need-level accuracy — the decision's
  ``tool_requirement`` (none / possible / required) mapped to the
  labelled need (none / possible / likely).
* SG-0265 (right tool for the intent?): tool-selection accuracy —
  the labelled expected tools must be offered and the offered set
  must stay inside the labelled allowed set.
* SG-0278 (unnecessary calls prevented?): false positives on the
  no-tool slice — those prompts must be offered zero tools.

Thresholds (recorded in RESUME.md before tuning): need accuracy
>= 90%, selection accuracy >= 90%, 0 false positives on the no-tool
slice. Code/artifact requests are selection-NOT-applicable: the
SG-0469/0470 decision keeps every enabled tool for the in-chat reply
there (the decision is an escalation signal, not a filter), so those
cases measure need only. Live-model quality is never claimed from
these fixture prompts.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any

# Recorded thresholds (D-AB-1, RESUME.md).
NEED_THRESHOLD = 0.90
SELECTION_THRESHOLD = 0.90
MAX_FALSE_POSITIVES = 0

# The decision's tool_requirement mapped onto labelled need levels.
_REQUIREMENT_TO_NEED = {"none": "none", "possible": "possible", "required": "likely"}


@dataclass(frozen=True)
class EvalCase:
    """One labelled prompt.

    ``need`` is the labelled tool-necessity level ("none" / "possible" /
    "likely"). ``expected`` tools must be offered; ``allowed`` bounds
    the offered set (selection passes iff expected ⊆ offered ⊆
    allowed). ``selection_applies`` is False for code/artifact
    requests, where the router deliberately offers every tool.
    """

    prompt: str
    need: str
    expected: frozenset[str] = frozenset()
    allowed: frozenset[str] = frozenset()
    selection_applies: bool = True
    note: str = ""


def _no_tool(prompt: str) -> EvalCase:
    return EvalCase(prompt=prompt, need="none")


def _case(prompt: str, need: str, expected: set[str], allowed: set[str]) -> EvalCase:
    return EvalCase(prompt=prompt, need=need,
                    expected=frozenset(expected), allowed=frozenset(allowed))


_FILE_TOOLS = {"list_files", "read_file"}

EVAL_CASES: list[EvalCase] = [
    # --- No tool needed: a plain answer. Offering any tool here is a
    # false positive (SG-0278). ---
    _no_tool("What is Python?"),
    _no_tool("Explain photosynthesis in simple terms"),
    _no_tool("Write a haiku about autumn rain"),
    _no_tool("What is the capital of France?"),
    _no_tool("Explain the difference between TCP and UDP"),
    _no_tool("Summarise the plot of Hamlet in a paragraph"),
    _no_tool("How do I stay motivated while learning piano?"),
    _no_tool("What does the word serendipity mean?"),
    _no_tool("Tell me a joke about programmers"),
    _no_tool("Why is the sky blue?"),
    _no_tool("Give me three tips for better sleep"),
    _no_tool("What are the benefits of regular exercise?"),
    _no_tool("Explain how a rainbow forms"),
    _no_tool("What is the difference between a virus and a bacterium?"),
    _no_tool("Draft a birthday message for my sister"),
    _no_tool("Compare the pricing of our two plans"),
    _no_tool("Capital of France?"),
    _no_tool("Explain Python lists"),
    # --- File tools ---
    _case("List the files in the project", "likely", {"list_files"}, {"list_files"}),
    _case("Read the file config.py", "likely", {"read_file"}, {"read_file"}),
    _case("Show me the files in the src folder", "likely", {"list_files"}, _FILE_TOOLS),
    _case("List the files in this directory", "likely", {"list_files"}, {"list_files"}),
    _case("Read README.md and tell me what it says", "likely", {"read_file"}, {"read_file"}),
    _case("What files are in this repository?", "likely", {"list_files"}, {"list_files"}),
    _case("Investigate why my project is broken", "possible", _FILE_TOOLS, _FILE_TOOLS),
    _case("Review the code in main.py and suggest improvements", "likely", {"read_file"}, {"read_file"}),
    _case("Show me the contents of notes.txt", "possible", {"read_file"}, _FILE_TOOLS),
    _case("Explain how the login flow works in this codebase", "possible", _FILE_TOOLS, _FILE_TOOLS),
    _case("Show me the project structure", "possible", _FILE_TOOLS, _FILE_TOOLS),
    _case("Edit main.py to fix the typo on line 12", "likely", {"edit_file"}, {"edit_file"}),
    _case("Create a file called notes.txt with my shopping list", "likely", {"write_file"}, {"write_file"}),
    # --- Web search ---
    _case("Search the web for Python news", "likely", {"web_search"}, {"web_search"}),
    _case("What happened in the news today?", "possible", {"web_search"}, {"web_search"}),
    _case("Who won the football match yesterday?", "possible", {"web_search"}, {"web_search"}),
    _case("Look up the population of Tokyo", "likely", {"web_search"}, {"web_search"}),
    _case("Find information about the Mars rover", "likely", {"web_search"}, {"web_search"}),
    _case("Search for the latest Python release notes", "likely", {"web_search"}, {"web_search"}),
    _case("What is the latest Python version today?", "possible", {"web_search"}, {"web_search"}),
    _case("What is the weather in Paris?", "possible", {"web_search"}, {"web_search"}),
    _case("What's the latest Python version today?", "possible", {"web_search"}, {"web_search"}),
    # --- Code execution ---
    _case("Execute this code: print('hello')", "likely", {"execute_code"}, {"execute_code"}),
    _case("Run this Python script: x = 1 + 1", "possible", {"execute_code"}, {"execute_code"}),
    _case("Run python to print the first ten Fibonacci numbers", "likely", {"execute_code"}, {"execute_code"}),
    _case("Execute the code in solution.py", "possible", {"execute_code"}, {"execute_code"}),
    _case("Please try running the following Python function in the sandbox", "possible", {"execute_code"}, {"execute_code"}),
    # --- Calculator (SG-0492 routing; the March date guard is a negative) ---
    _case("What is 0.1 + 0.2?", "likely", {"calculate_arithmetic"}, {"calculate_arithmetic"}),
    _case("Use the calculator to work out 15% of 240", "likely", {"calculate_arithmetic"}, {"calculate_arithmetic"}),
    _case("Calculate 128 * 46", "likely", {"calculate_arithmetic"}, {"calculate_arithmetic"}),
    _case("Verify the calculation 12 * 3 + 5 for me", "likely", {"calculate_arithmetic"}, {"calculate_arithmetic"}),
    _case("What is 48 / 6?", "likely", {"calculate_arithmetic"}, {"calculate_arithmetic"}),
    _no_tool("What is March 3/4?"),
    # --- Charts ---
    _case("Show me a bar chart of sales by month: Jan 10, Feb 20, Mar 15", "likely", {"create_bar_chart"}, {"create_bar_chart"}),
    _case("Draw a line chart of temperature over the week: Mon 21, Tue 23, Wed 19", "likely", {"create_line_chart"}, {"create_line_chart"}),
    # --- Code generation / artifact: need measured, selection not
    # applicable (SG-0469/0470: every enabled tool stays offered). ---
    EvalCase(prompt="Write a Python function that reverses a string", need="possible", selection_applies=False),
    EvalCase(prompt="Fix the bug in the login handler", need="possible", selection_applies=False),
    EvalCase(prompt="Help me debug this error in my code", need="possible", selection_applies=False),
    EvalCase(prompt="Write a project status report", need="possible", selection_applies=False),
    EvalCase(prompt="Create a landing page for my bakery", need="possible", selection_applies=False),
    # --- P9-AGENT-LIVE feature tools: explicit action, exact tool ---
    _case("Remember that my sister lives in Pune", "likely", {"memory_save"}, {"memory_save"}),
    _case("What do you remember about my sister?", "likely", {"memory_recall"}, {"memory_recall"}),
    _case("Search my knowledge for the tax notes", "likely", {"knowledge_search"}, {"knowledge_search"}),
    _case("Search my chats for the budget discussion", "likely", {"search_chats"}, {"search_chats"}),
    _case("Save a note about the dentist appointment", "likely", {"create_note"}, {"create_note"}),
    _case("Show my notes", "likely", {"list_notes"}, {"list_notes"}),
    _case("Create a diagram of the login flow", "likely", {"create_artifact"}, {"create_artifact"}),
    _case("Show my saved documents", "likely", {"list_artifacts"}, {"list_artifacts"}),
    _case("Create an automation that runs every morning", "likely", {"create_automation"}, {"create_automation"}),
    _case("List my automations", "likely", {"list_automations"}, {"list_automations"}),
    _case("Add a reminder to buy milk tomorrow", "likely", {"add_life_entry"}, {"add_life_entry"}),
    _case("Show my life entries", "likely", {"list_life_entries"}, {"list_life_entries"}),
    _case("What is my budget status?", "likely", {"budget_status"}, {"budget_status"}),
    _case("Which models can use tools?", "likely", {"list_models_status"}, {"list_models_status"}),
    _case("List my connectors", "likely", {"list_connectors_status"}, {"list_connectors_status"}),
    _case("List my agents and skills", "likely", {"list_agents_skills"}, {"list_agents_skills"}),
    _case("Read this aloud please: hello everyone", "likely", {"speak_text"}, {"speak_text"}),
    # P10-AGENT: id-taking tools are offered with their list companion
    # (the model must find the id first) — allowed set names both.
    _case("Publish this artifact as a page", "likely", {"publish_artifact"}, {"publish_artifact", "list_artifacts"}),
    _case("Create an eval task for summarising", "likely", {"create_eval_task"}, {"create_eval_task"}),
    _case("List my eval tasks", "likely", {"list_eval_tasks"}, {"list_eval_tasks"}),
    # --- P10-AGENT: update/delete/projects/goals/tasks + sheet/slides ---
    _case("Create a spreadsheet of my monthly costs", "likely", {"create_artifact"}, {"create_artifact"}),
    _case("Make slides for my talk", "likely", {"create_artifact"}, {"create_artifact"}),
    _case("Open my saved document about taxes", "likely", {"get_artifact"}, {"get_artifact", "list_artifacts"}),
    _case("Update my note about the dentist", "likely", {"update_note"}, {"update_note", "list_notes"}),
    _case("Delete my note about the dentist", "likely", {"delete_note"}, {"delete_note", "list_notes"}),
    _case("Update my saved document with the new totals", "likely", {"update_artifact"}, {"update_artifact", "list_artifacts"}),
    _case("Delete my saved document about taxes", "likely", {"delete_artifact"}, {"delete_artifact", "list_artifacts"}),
    _case("Turn on my morning automation", "likely", {"set_automation_enabled"}, {"set_automation_enabled", "list_automations"}),
    _case("Delete my morning automation", "likely", {"delete_automation"}, {"delete_automation", "list_automations"}),
    _case("Delete that reminder about milk", "likely", {"delete_life_entry"}, {"delete_life_entry", "list_life_entries"}),
    _case("List my projects", "likely", {"list_projects"}, {"list_projects"}),
    _case("Create a project called Kitchen remodel", "likely", {"create_project"}, {"create_project"}),
    _case("Show my goals and tasks", "likely", {"list_goals_tasks"}, {"list_goals_tasks"}),
    _case("Create a goal to learn Hindi", "likely", {"create_goal"}, {"create_goal"}),
    _case("Add a task to book the train", "likely", {"create_task"}, {"create_task", "list_goals_tasks"}),
    _case("Mark that task as done", "likely", {"update_task_status"}, {"update_task_status", "list_goals_tasks"}),
    # P47-WORKFLOW-AGENT: workflow graph prompts pre-route to the
    # workflow tools (id-taking ones with the list companion).
    _case("Make a workflow that summarises my calendar every morning", "likely", {"create_workflow"}, {"create_workflow"}),
    _case("Run my morning workflow", "likely", {"run_workflow"}, {"run_workflow", "list_automations"}),
    _case("Turn on my morning workflow", "likely", {"set_workflow_enabled"}, {"set_workflow_enabled", "list_automations"}),
    _case("Delete my old workflow", "likely", {"delete_workflow"}, {"delete_workflow", "list_automations"}),
    _case("Edit my workflow to add a notification step", "likely", {"update_workflow"}, {"update_workflow", "list_automations"}),
    _case("Test this step with sample input", "likely", {"test_workflow_node"}, {"test_workflow_node", "list_automations"}),
    # P48-DELEGATE: delegation prompts pre-route to the
    # delegation tools (delegate/cancel with their list companion).
    _case("Delegate this research to my Researcher agent", "likely", {"delegate_to_agent"}, {"delegate_to_agent", "list_agents"}),
    _case("Ask my agent to summarise these notes", "likely", {"delegate_to_agent"}, {"delegate_to_agent", "list_agents"}),
    _case("Is my agent done yet?", "likely", {"get_delegation"}, {"get_delegation"}),
    _case("Cancel the delegation, it is taking too long", "likely", {"cancel_delegation"}, {"cancel_delegation", "get_delegation"}),
    _case("Which agents do I have?", "likely", {"list_agents"}, {"list_agents", "list_agents_skills"}),
]


def _production_guidance(prompt: str) -> Any:
    """Build guidance exactly as the chat route does (single turn, no
    history). ``db`` is unused by analyze_request for a fresh turn."""
    from .classification import analyze_request

    return asyncio.run(analyze_request(
        messages=[{"role": "user", "content": prompt}],
        model_id="ollama::llama3",
        temperature=0.7,
        chat_id=None,
        db=None,
    ))


def _direct_guidance(prompt: str) -> Any:
    """Build guidance from the sync classifiers only (no profile step)."""
    from .classification import classify_query_mode, detect_intent_signals
    from .schema import ResponseGuidance

    mode = classify_query_mode(prompt, [], None)
    intent = detect_intent_signals(prompt, [], None)
    return ResponseGuidance(mode=mode, intent=intent)


def evaluate_tool_necessity(
    cases: list[EvalCase] | None = None,
    tools: list[Any] | None = None,
    guidance_builder: Any = None,
) -> dict[str, Any]:
    """Score the real capability pipeline against the labelled cases.

    Returns {need_accuracy, selection_accuracy, false_positives,
    need_passed, selection_passed, false_positive_passed, ok, rows}.
    Each row carries the prompt, labelled need, decided need, offered
    tools, and the per-row verdicts.
    """
    from ..capability_orchestration import capability_decide

    if cases is None:
        cases = EVAL_CASES
    if tools is None:
        from ..tools import builtin  # noqa: F401  (registers builtin tools)
        from ..tools.registry import registry

        tools = registry.get_enabled()
    build = guidance_builder or _production_guidance

    rows: list[dict[str, Any]] = []
    need_ok = 0
    selection_ok = 0
    selection_total = 0
    false_positives = 0
    for case in cases:
        guidance = build(case.prompt)
        decision = capability_decide(case.prompt, tools, guidance)
        decided_need = _REQUIREMENT_TO_NEED.get(decision.tool_requirement, "?")
        offered = {t.name for t in decision.filtered_tools}
        need_pass = decided_need == case.need
        need_ok += int(need_pass)
        selection_pass: bool | None = None
        if case.selection_applies:
            selection_total += 1
            selection_pass = bool(case.expected <= offered <= case.allowed)
            selection_ok += int(selection_pass)
        is_fp = case.need == "none" and bool(offered)
        false_positives += int(is_fp)
        rows.append({
            "prompt": case.prompt,
            "need": case.need,
            "decided_need": decided_need,
            "offered": sorted(offered),
            "need_ok": need_pass,
            "selection_ok": selection_pass,
            "false_positive": is_fp,
        })
    total = len(cases)
    need_accuracy = need_ok / total if total else 1.0
    selection_accuracy = selection_ok / selection_total if selection_total else 1.0
    return {
        "need_accuracy": need_accuracy,
        "selection_accuracy": selection_accuracy,
        "false_positives": false_positives,
        "need_passed": need_ok,
        "need_total": total,
        "selection_passed": selection_ok,
        "selection_total": selection_total,
        "false_positive_passed": false_positives <= MAX_FALSE_POSITIVES,
        "ok": (
            need_accuracy >= NEED_THRESHOLD
            and selection_accuracy >= SELECTION_THRESHOLD
            and false_positives <= MAX_FALSE_POSITIVES
        ),
        "rows": rows,
    }


__all__ = [
    "EVAL_CASES",
    "EvalCase",
    "MAX_FALSE_POSITIVES",
    "NEED_THRESHOLD",
    "SELECTION_THRESHOLD",
    "evaluate_tool_necessity",
]
