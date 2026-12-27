"""
Capability Orchestration — Phase 7

Determines which tools/capabilities should be offered to the model based on
the user's request and Phase 6 response intelligence guidance.

Pure local heuristics - NO second LLM call.
"""

from __future__ import annotations

import re

from dataclasses import dataclass, field
from typing import Any

from .tools.schemas import ToolDefinition


@dataclass
class CapabilityDecision:
    """Result of capability decision process."""

    # High-level capability classification
    capability_required: str = "none"  # "none", "tool", "research", "file", "artifact", "code"

    # Tool requirement level
    tool_requirement: str = "none"  # "none", "possible", "required"

    # Action mode for the model
    action_mode: str = "answer"  # "answer", "investigate", "execute", "transform", "clarify"

    # Confidence in this decision
    confidence: str = "low"  # "low", "medium", "high"

    # Filtered tool list to pass to provider (subset of available tools)
    filtered_tools: list[ToolDefinition] = field(default_factory=list)

    # Explanation for debugging/logging
    reasoning: str = ""

    # Whether Phase 6 signals strongly indicate tool use
    phase6_tool_signals: bool = False


# --- Intent signal keywords for capability detection ---

# Strong indicators that a specific tool is explicitly requested
EXPLICIT_TOOL_KEYWORDS = {
    "list_files": [
        "list files", "list the files", "show files", "show me files",
        "what files", "files in", "directory contents", "list directory",
    ],
    "read_file": [
        "read file", "read the file", "show file", "show me the file",
        "cat file", "view file", "open file",
        "read ", "view ", "open ", "cat ",  # Matches "Read backend/api.py", "View file.py", etc.
    ],
    "web_search": [
        "search web", "search the web", "web search", "google", "look up",
        "find information", "search for", "lookup",
    ],
    "execute_code": [
        "execute code", "run code", "run this code", "execute this code", "execute this",
        "run python", "execute python",
    ],
    # D-AB-1: explicit edit/write requests. No bare "edit " / "write "
    # keyword: "Edit my essay" is an artifact request and "Write a
    # Python function" is code generation — both must keep routing
    # where they are. "Edit main.py ..." (verb + filename) is caught
    # by is_explicit_edit_request in detect_capability_signals.
    "edit_file": [
        "edit file", "edit the file", "update file", "update the file",
        "modify file", "modify the file",
    ],
    "write_file": [
        "write file", "write a file", "create a file", "create file",
        "save to file", "save it to a file",
    ],
    # P7-8/P7-9: explicit calendar/email requests offer exactly the
    # matching tool instead of the whole registry.
    "calendar_list_events": [
        "my calendar", "calendar events", "what's on my calendar",
        "what is on my calendar", "upcoming events", "my schedule",
    ],
    "calendar_create_event": [
        "add to my calendar", "add an event", "create an event",
        "schedule a meeting", "schedule an event", "book a meeting",
    ],
    "email_list_messages": [
        "my inbox", "check my email", "check my mail", "unread email",
        "unread mail", "list emails", "list my emails",
    ],
    "email_create_draft": [
        "draft an email", "draft a reply", "write an email draft",
        "compose an email",
    ],
    # P8-CODE-1 typed git tools + P8-AGENT-2 agent-in-chat tools:
    # explicit phrases only, so signalless prompts offer none of them.
    "git_status": [
        "git status", "repo status", "repository status",
        "uncommitted changes",
    ],
    "git_diff": [
        "git diff", "show the diff", "show me the diff",
        "diff of my changes",
    ],
    "git_log": [
        "git log", "recent commits", "latest commits", "commit history",
    ],
    "git_commit": [
        "git commit", "commit these changes", "commit the changes",
        "commit my changes", "make a commit",
    ],
    "ask_user": [
        "ask me a question", "ask the user",
    ],
    "wait_timer": [
        "wait a few seconds", "pause for a few seconds",
        "wait for a few seconds",
    ],
    "diary_write": [
        "write in your diary", "note in your diary",
        "save to your diary", "diary entry",
    ],
    # P9-AGENT-LIVE feature tools: explicit phrases only, so signalless
    # prompts offer none of them (tool-necessity stays exact).
    "memory_save": [
        "remember that", "remember this", "save to memory",
        "save this to your memory",
    ],
    "memory_recall": [
        "what do you remember", "what do you know about me",
        "recall what", "from your memory",
    ],
    "knowledge_search": [
        "search my knowledge", "search my documents",
        "search my files for", "in my knowledge base",
    ],
    "search_chats": [
        "search my chats", "find in my chats", "past chats about",
        "search past chats",
    ],
    "create_note": [
        "save a note", "create a note", "make a note", "write a note",
        "note this down",
    ],
    "list_notes": [
        "show my notes", "list my notes", "my notes",
    ],
    "create_artifact": [
        "create a diagram", "make a diagram", "draw a diagram",
        "create a document", "save as a document", "create a design",
        "make a design", "create an artifact",
        # P10-AGENT: sheet/slides are create_artifact types now.
        "create a spreadsheet", "make a spreadsheet",
        "make slides", "create slides", "make a slide deck",
    ],
    # P10-AGENT: read/update/delete existing work + projects/goals/
    # tasks — explicit phrases only, same tool-necessity discipline.
    "get_artifact": [
        "open my saved document", "read my saved document",
        "show my spreadsheet", "open my spreadsheet",
        "read my document about",
    ],
    "update_note": [
        "update my note", "edit my note", "change my note",
    ],
    "delete_note": [
        "delete my note", "remove my note",
    ],
    "update_artifact": [
        "update my saved document", "edit my saved document",
        "update my spreadsheet", "edit my spreadsheet",
        "update my slides", "edit my slides",
    ],
    "delete_artifact": [
        "delete my saved document", "delete my spreadsheet",
        "delete my slides", "remove my saved document",
    ],
    "set_automation_enabled": [
        "turn on my", "turn off my", "enable my automation",
        "disable my automation", "switch on my automation",
        "switch off my automation",
    ],
    "delete_automation": [
        "delete my automation", "remove my automation",
    ],
    # P51-JARVIS automation depth + extensions status.
    "update_automation": [
        "edit my automation", "update my automation",
        "change my automation", "rename my automation",
        "reschedule my automation",
    ],
    "run_automation_now": [
        "run my automation", "run the automation",
        "run automation now", "start my automation now",
        "trigger my automation",
    ],
    "list_automation_runs": [
        "automation history", "automation runs",
        "when did my automation run", "did my automation run",
        "show automation history",
    ],
    "list_extensions": [
        "list extensions", "show extensions", "my extensions",
        "which extensions", "extension status",
    ],
    "delete_life_entry": [
        "delete that reminder", "delete my reminder",
        "remove that reminder", "delete that expense",
        "delete my life entry",
    ],
    "list_projects": [
        "list my projects", "show my projects", "my projects",
    ],
    "create_project": [
        "create a project", "make a project", "start a project",
        "new project called",
    ],
    "list_goals_tasks": [
        "show my goals", "list my goals", "my goals and tasks",
        "show my tasks", "list my tasks",
    ],
    "create_goal": [
        "create a goal", "set a goal", "add a goal",
    ],
    "create_task": [
        "add a task", "create a task", "new task to",
    ],
    "update_task_status": [
        "mark that task", "mark the task", "task as done",
        "move that task", "complete that task",
    ],
    "list_artifacts": [
        "show my saved documents", "my saved documents",
        "list my artifacts", "show my artifacts", "list my documents",
    ],
    "create_automation": [
        "create an automation", "set up an automation",
        "make an automation", "automate this",
    ],
    "list_automations": [
        "list my automations", "show my automations", "my automations",
        "list my workflows", "show my workflows",
    ],
    # P47-WORKFLOW-AGENT: deterministic pre-routing for obvious
    # workflow prompts, so a weak/local model is offered exactly
    # the workflow tools (plus the list companion for ids).
    "create_workflow": [
        "create a workflow", "make a workflow", "build a workflow",
        "set up a workflow", "new workflow", "create workflow",
        "make workflow", "workflow that", "automation workflow",
        "step-by-step automation", "multi-step automation",
    ],
    "get_workflow": [
        "show my workflow", "open my workflow", "read my workflow",
    ],
    "update_workflow": [
        "edit my workflow", "update my workflow", "change my workflow",
    ],
    "set_workflow_enabled": [
        "turn on my workflow", "turn off my workflow",
        "enable my workflow", "disable my workflow",
        "activate my workflow", "switch on my workflow",
        "switch off my workflow",
    ],
    "delete_workflow": [
        "delete my workflow", "remove my workflow",
    ],
    "run_workflow": [
        "run my workflow", "run the workflow", "run workflow",
        "execute my workflow", "start my workflow",
    ],
    "test_workflow_node": [
        "test this step", "test the step", "test this node",
        "test workflow step", "test one step",
    ],
    "add_life_entry": [
        "add a reminder", "remind me to", "add an expense",
        "log an expense", "add to my shopping list",
    ],
    "list_life_entries": [
        "show my life entries", "my life entries", "list my reminders",
        "show my reminders", "show my expenses",
    ],
    "budget_status": [
        "budget status", "how much have i spent", "my spending",
        "what is my budget", "show my budget",
    ],
    # P47-TELLING: deterministic routing for the two-way digest, so a
    # weak local model still lands on the right tool.
    "what_needs_me": [
        "what needs me", "what needs my attention", "anything need me",
        "what happened while i was away", "what did i miss",
        "what is waiting for me", "what's waiting for me",
        "daily digest",
    ],
    # P48-NIGHT: queue tonight / read the morning report, routed
    # deterministically so a weak local model lands on the tools.
    "queue_for_night": [
        "queue for tonight", "do it tonight", "do this tonight",
        "work on it tonight", "while i sleep", "overnight",
        "queue for the night", "tonight while",
    ],
    "night_report": [
        "morning report", "night report", "overnight report",
        "what did you do last night", "what happened last night",
        "while i slept", "last night's work",
    ],
    # P50-JARVIS: night queue management + telling preferences,
    # routed deterministically for weak/local models.
    "list_night_queue": [
        "what is queued tonight", "queued for tonight",
        "night queue", "tonight's queue", "what will you do tonight",
        "queued overnight", "show my night tasks",
    ],
    "cancel_night_item": [
        "cancel tonight", "cancel the night task",
        "cancel my night task", "cancel overnight",
        "don't do it tonight", "stop tonight's",
    ],
    "get_telling_preferences": [
        "telling preferences", "when will you tell me",
        "quiet hours", "how do you tell me",
    ],
    "set_telling_preferences": [
        "don't tell me after", "do not tell me after",
        "stop telling me", "tell me only", "change quiet hours",
        "set quiet hours", "turn off telling", "turn on telling",
        "don't wake me", "do not wake me",
    ],
    "list_models_status": [
        "which models can use tools", "which models can drive",
        "list my models", "which models do i have",
    ],
    "list_connectors_status": [
        "list my connectors", "show my connectors", "my connectors",
        "connected services",
    ],
    "list_agents_skills": [
        "list my agents", "show my agents", "list my skills",
        "my agents and skills",
    ],
    # P48-DELEGATE: delegation pre-routing for weak/local models.
    # "list/show my agents" stays with list_agents_skills above
    # (both may fire; the model picks) — these phrases are the
    # delegation-shaped ones.
    "list_agents": [
        "which agents do i have", "who can i delegate to",
        "my specialist agents",
    ],
    "delegate_to_agent": [
        "delegate", "hand this to my", "hand it to my",
        "ask my agent", "get my agent to", "have my agent",
        "give this task to", "assign this to my",
    ],
    "get_delegation": [
        "delegation status", "is my agent done",
        "did my agent finish", "agent result",
        "what did my agent say", "check the delegation",
        "my delegations",
    ],
    "cancel_delegation": [
        "cancel the delegation", "stop my agent",
        "cancel that delegated", "stop the delegated",
    ],
    "speak_text": [
        "read this aloud", "read it aloud", "speak this",
        "say this out loud", "text to speech",
    ],
    "edit_photo": [
        "edit this photo", "edit my photo", "make this photo brighter",
        "make my photo brighter", "crop this photo", "crop my photo",
        "rotate this photo", "flip this photo",
        "make this photo black and white", "sharpen this photo",
        "blur this photo", "pixel art from this photo",
    ],
    "extract_web_page": [
        "read this page", "read this link", "read this url",
        "read this article", "extract this page", "extract this link",
        "what does this page say", "what does this link say",
        "summarise this page", "summarize this page",
        "summarise this link", "summarize this link",
        "read this feed", "extract this feed", "read this pdf link",
    ],
    "everyday_tool": [
        "split this bill", "split the bill", "who owes whom",
        "settle up", "format this json", "tidy this json",
        "check this csv", "convert csv to json",
    ],
    "publish_artifact": [
        "publish this artifact", "publish as a page",
        "publish this document", "share this as a page",
    ],
    "create_eval_task": [
        "create an eval", "make an eval task",
    ],
    "list_eval_tasks": [
        "list my eval", "my eval tasks", "show my evals",
    ],
    # P47-SURFACE-SETTINGS: explicit surface/settings/model phrases.
    # Pure "open X" is pre-routed deterministically in the frontend;
    # these keywords cover compound asks ("open image and create...")
    # and settings/model asks so the tools are offered, not filtered.
    "open_surface": [
        "open the image", "open image", "open the poster",
        "open poster", "open the voice", "open voice",
        "open the design", "open design", "open documents",
        "open the documents", "open automations", "open workflows",
        "open settings", "open the code", "open code",
        "show me the image tab", "go to settings",
    ],
    "list_surface_actions": [
        "what can you open", "which surfaces", "list surfaces",
        "what surfaces",
    ],
    "get_setting": [
        "what is my theme", "what theme", "current setting",
        "what is the text size", "is lan on", "is phone pairing on",
    ],
    "set_setting": [
        "dark mode", "light mode", "make the text bigger",
        "make text bigger", "make the text smaller",
        "change the theme", "change theme", "turn on lan",
        "turn off lan", "enable phone pairing",
        "disable phone pairing", "reduce motion",
        "change the setting", "change setting",
    ],
    "switch_model": [
        "switch to the local model", "switch to local model",
        "use the local model", "switch model", "change model",
        "change the model", "switch to auto", "use auto model",
    ],
    # P48-UNDO: "undo that" must reach the journal even with a
    # weak local model.
    "undo_action": [
        "undo that", "undo it", "undo the last", "undo last",
        "take that back", "revert that", "undo",
    ],
    "list_undoable": [
        "what can i undo", "what can be undone", "list undo",
        "show undo history", "undo history",
    ],
}

# Direct answer triggers - questions that typically have direct answers
DIRECT_ANSWER_TRIGGERS = [
    "what is", "what are", "who is", "who was", "where is", "where was",
    "when is", "when was", "why is", "why are", "how is", "how are",
    "capital of", "population of", "definition of", "meaning of",
]

# Coding-related terms that DON'T necessarily need tools
CODING_NO_TOOL = [
    "explain", "what is", "how does", "why", "concept", "understand",
    "learn", "tutorial", "guide", "example", "definition", "meaning",
]

# Triggers that suggest file system access might be needed
FILESYSTEM_TRIGGERS = [
    "file", "files", "directory", "folder", "project", "codebase",
    "repository", "repo", "source", "path",
]

# Triggers that suggest web search might be needed
WEB_TRIGGERS = [
    "news", "latest", "current", "today", "recent", "up to date",
    "search", "find", "lookup", "who won", "what happened",
    # D-AB-1: weather is inherently current information.
    "weather",
]

# Code-generation / debugging requests (SG-0469/SG-0481): a generation or
# repair verb plus a code-context term, or a fenced code block. Pure
# explanation ("explain", "what is", ...) is excluded by the caller.
CODE_GENERATION_VERBS = [
    "write", "create", "build", "implement", "fix", "debug", "refactor",
    "add", "update", "change", "generate", "convert", "optimize",
]
CODE_CONTEXT_TERMS = [
    "code", "function", "class", "script", "python", "javascript",
    "typescript", "java", "bug", "error", "debug", "test", "tests",
    "api", "method", "endpoint", "login handler", "signup",
]

# Artifact-suitable requests (SG-0470/SG-0485): a creation verb plus a
# deliverable noun — the reply should become a persisted document, page
# or app instead of plain text. Checked before the code branch: "build a
# web app" is an artifact (the deliverable is the app), "write a Python
# function" is code (no deliverable noun).
ARTIFACT_VERBS = ["create", "write", "draft", "build", "make", "generate", "prepare"]
ARTIFACT_NOUNS = [
    "document", "report", "page", "web page", "webpage", "website", "web app",
    "app", "presentation", "slide deck", "slides", "plan", "proposal",
    "letter", "resume", "essay", "article", "blog post", "memo", "guide",
    "manual", "checklist", "spreadsheet", "dashboard",
]

# Modes the real Phase 6 classifier actually produces for ordinary
# requests. The medium-confidence context branches used to gate on
# instructional/coding/analysis (filesystem) and factual/instructional/
# analysis (web) only, but analyze_request classifies most requests as
# conversational or creative, so those branches almost never fired with
# real guidance (December 5 P1 probe: "Show me the project structure",
# "What's the latest Python version today?" and "Please try running the
# following Python function in the sandbox" all fell through to the
# conservative default). The signals themselves are specific enough to
# carry the decision; the mode stays a confidence signal, not a gate.
CONTEXT_MODES = ("instructional", "coding", "analysis", "factual", "conversational", "creative")

# The 70 tools registered by tools/builtin.py (P47: +5 surface/settings) — the whole vocabulary
# this module's heuristics know. D-AB-1 second amendment: the no-tool
# branches offer [] for these, but pass through any enabled NON-builtin
# tool (a custom/skill tool registered into the shared registry). The
# heuristic has no basis to exclude a tool it cannot judge, and the
# provider loop drops model calls for tools outside the offered set —
# offering [] for an unknown tool silently kills legitimate calls for
# it (proven by tests/test_e2e.py, whose registry holds only a custom
# test_tool). Keep in sync with builtin.py's registrations.
BUILTIN_TOOL_NAMES = frozenset({
    "web_search", "calculate_arithmetic", "create_bar_chart",
    "create_line_chart", "read_file", "list_files", "execute_code",
    "generate_image", "render_motion_scene", "write_file", "edit_file",
    "run_bash", "code_map",
    # P7-8/P7-9/P7-10: calendar, email and programmatic tools are
    # built-ins too — without these names the no-tool branches leaked
    # them into every signalless prompt as "unknown" passthrough tools
    # (P7-19 milestone suite).
    "calendar_list_events", "calendar_create_event",
    "calendar_update_event", "calendar_delete_event",
    "email_list_messages", "email_read_message", "email_create_draft",
    "run_programmatic_tools",
    # P8-CODE-1 typed git tools + P8-AGENT-2 agent-in-chat tools —
    # same leak as P7-19 if omitted: signalless prompts offered them
    # as "unknown" passthrough tools (Phase 8 milestone group 1).
    "git_status", "git_diff", "git_log", "git_commit",
    "ask_user", "wait_timer", "diary_write",
    # P9-AGENT-LIVE feature tools — same leak if omitted.
    "memory_recall", "memory_save", "knowledge_search", "search_chats",
    "list_notes", "create_note", "list_artifacts", "create_artifact",
    "list_automations", "create_automation", "list_life_entries",
    "add_life_entry", "budget_status", "list_models_status",
    "list_connectors_status", "list_agents_skills", "speak_text",
    "publish_artifact", "list_eval_tasks", "create_eval_task",
    # P10-AGENT feature tools — same leak if omitted.
    "get_artifact", "update_note", "delete_note", "update_artifact",
    "delete_artifact", "set_automation_enabled", "delete_automation",
    "delete_life_entry", "list_projects", "create_project",
    "list_goals_tasks", "create_goal", "create_task",
    "update_task_status",
    # P16-LEFTOVERS local photo edit — same leak if omitted.
    "edit_photo",
    # P17-EXTRACT structured page read — same leak if omitted.
    "extract_web_page", "everyday_tool",
    # P47-WORKFLOW-AGENT workflow graph tools.
    "get_workflow", "create_workflow", "update_workflow",
    "set_workflow_enabled", "delete_workflow", "run_workflow",
    "test_workflow_node",
    # P47-SURFACE-SETTINGS — same leak if omitted.
    "open_surface", "list_surface_actions", "get_setting",
    "set_setting", "switch_model",
    "what_needs_me",  # P47-TELLING
    "list_undoable", "undo_action",  # P48-UNDO
    # P48-DELEGATE delegation tools.
    "list_agents", "delegate_to_agent", "get_delegation",
    "cancel_delegation",
    "queue_for_night", "night_report",  # P48-NIGHT
    # P50-JARVIS night queue + telling preferences.
    "list_night_queue", "cancel_night_item",
    "get_telling_preferences", "set_telling_preferences",
    # P51-JARVIS automation depth + extensions status.
    "update_automation", "run_automation_now",
    "list_automation_runs", "list_extensions",
    # RAA-F computer controller — same leak if omitted (and a
    # signalless prompt must never be offered mouse/keyboard).
    "computer_screen", "computer_screenshot", "computer_move",
    "computer_click", "computer_scroll", "computer_drag",
    "computer_type", "computer_keys", "computer_open_app",
    "computer_focus_window", "computer_stop",
})


def _passthrough_unknown_tools(enabled_tools):
    """Enabled tools outside the builtin vocabulary.

    The no-tool branches offer these (and only these): the heuristic
    cannot judge their necessity, so the model decides.
    """
    return [t for t in enabled_tools if t.name not in BUILTIN_TOOL_NAMES]


def _has_word(msg_lower: str, phrase: str) -> bool:
    """Word-boundary match, so 'app' does not fire on 'happy' and 'api'
    does not fire on 'rapid'."""
    return re.search(rf"\b{re.escape(phrase)}\b", msg_lower) is not None


def _is_artifact_request(msg_lower: str) -> bool:
    """Explicit deliverable-creation language, e.g. 'write a report'."""
    return any(
        _has_word(msg_lower, verb) and _has_word(msg_lower, noun)
        for verb in ARTIFACT_VERBS for noun in ARTIFACT_NOUNS
    )


def _is_code_generation_request(msg_lower: str, mode_str: str) -> bool:
    """Code-generation / debugging request, not a pure explanation."""
    if "```" in msg_lower:
        return True
    if mode_str == "coding":
        # The classifier already decided this is code work; exclude pure
        # explanations ("explain", "what is", ...) which stay in Chat.
        return not any(term in msg_lower for term in CODING_NO_TOOL)
    return any(_has_word(msg_lower, verb) for verb in CODE_GENERATION_VERBS) and any(
        _has_word(msg_lower, term) for term in CODE_CONTEXT_TERMS
    )


def _mode_str(mode: Any) -> str:
    """Extract string value from QueryMode enum or return string as-is."""
    if mode is None:
        return ""
    # QueryMode is a StrEnum, so str(mode) gives the value like "coding"
    # But if passed as enum, we want the value
    if hasattr(mode, 'value'):
        return str(mode.value)
    s = str(mode)
    # If it's the enum representation like "QueryMode.CODING", extract the value
    if '.' in s:
        s = s.rsplit('.', maxsplit=1)[-1]
    return s.lower()


def detect_capability_signals(
    user_message: str,
    guidance_intent: Any,
    guidance_mode: Any,
) -> dict[str, bool]:
    """
    Detect which capability signals are present in the request.

    Returns a dict with signals for each capability type.
    """
    msg_lower = user_message.lower().strip()

    signals = {
        "explicit_list_files": False,
        "explicit_read_file": False,
        "explicit_web_search": False,
        "explicit_execute_code": False,
        "filesystem_context": False,
        "web_context": False,
        "code_execution_context": False,
        "pure_explanation": False,
        "direct_answer": False,
    }

    # Check explicit tool requests (high confidence)
    for tool, keywords in EXPLICIT_TOOL_KEYWORDS.items():
        for kw in keywords:
            if kw in msg_lower:
                signals[f"explicit_{tool}"] = True
                break

    # P10-AGENT: verb + optional adjective + noun ("delete my morning
    # automation", "turn off the weekly reminder automation") — fixed
    # phrases cannot cover the adjective slot.
    _verb_noun = (
        (r"\b(?:delete|remove)\b[^.]{0,40}\bautomation\b",
         "explicit_delete_automation"),
        (r"\b(?:delete|remove)\b[^.]{0,40}\bnote\b",
         "explicit_delete_note"),
        (r"\b(?:delete|remove)\b[^.]{0,40}"
         r"\b(?:document|spreadsheet|slides|artifact)\b",
         "explicit_delete_artifact"),
        (r"\b(?:delete|remove)\b[^.]{0,40}"
         r"\b(?:reminder|expense|life entry)\b",
         "explicit_delete_life_entry"),
        (r"\b(?:turn|switch)\s+(?:on|off)\b[^.]{0,40}\bautomation\b",
         "explicit_set_automation_enabled"),
        # P51-JARVIS verb + adjective + automation.
        (r"\b(?:update|edit|change|rename|reschedule)\b[^.]{0,40}\bautomation\b",
         "explicit_update_automation"),
        (r"\b(?:run|trigger|start)\b[^.]{0,40}\bautomation\b",
         "explicit_run_automation_now"),
        (r"\b(?:update|edit|change)\b[^.]{0,40}\bnote\b",
         "explicit_update_note"),
        (r"\b(?:update|edit|change)\b[^.]{0,40}"
         r"\b(?:document|spreadsheet|slides|artifact)\b",
         "explicit_update_artifact"),
        # P47-WORKFLOW-AGENT verb + adjective + workflow.
        (r"\b(?:create|make|build|set up)\b[^.]{0,40}\bworkflow\b",
         "explicit_create_workflow"),
        (r"\b(?:delete|remove)\b[^.]{0,40}\bworkflow\b",
         "explicit_delete_workflow"),
        (r"\b(?:turn|switch)\s+(?:on|off)\b[^.]{0,40}\bworkflow\b",
         "explicit_set_workflow_enabled"),
        (r"\b(?:update|edit|change)\b[^.]{0,40}\bworkflow\b",
         "explicit_update_workflow"),
        (r"\b(?:run|execute|start)\b[^.]{0,40}\bworkflow\b",
         "explicit_run_workflow"),
    )
    for _pattern, _signal in _verb_noun:
        if re.search(_pattern, msg_lower):
            signals[_signal] = True

    # D-AB-1: "Edit main.py ..." / "Update config.py ..." — an edit
    # verb directly before a filename (see classification helpers).
    # And a named file ("Show me the contents of notes.txt") is
    # filesystem context even with no file word present.
    from .response_intelligence.classification import (
        has_filename_token,
        is_explicit_edit_request,
    )

    if is_explicit_edit_request(msg_lower):
        signals["explicit_edit_file"] = True
    if has_filename_token(msg_lower):
        signals["filesystem_context"] = True

    # Check filesystem context
    if any(t in msg_lower for t in FILESYSTEM_TRIGGERS):
        signals["filesystem_context"] = True

    # Check web context
    if any(t in msg_lower for t in WEB_TRIGGERS):
        signals["web_context"] = True

    # Check code execution context
    if "execute" in msg_lower or "run" in msg_lower:
        # But only if it's about running code, not just "run through this"
        if any(t in msg_lower for t in ["code", "script", "python", "function"]):
            signals["code_execution_context"] = True

    # Check for pure explanation/training (no tool needed)
    mode_str = _mode_str(guidance_mode)
    if mode_str in ("instructional", "factual", "conversational"):
        if any(t in msg_lower for t in CODING_NO_TOOL):
            signals["pure_explanation"] = True

    # Check for direct answer questions (factual questions with known answers)
    if mode_str in ("factual", "conversational"):
        if any(t in msg_lower for t in DIRECT_ANSWER_TRIGGERS):
            signals["direct_answer"] = True

    return signals


# ---------------------------------------------------------------------------
# Clarification gate helpers (Phase 2)
# ---------------------------------------------------------------------------

def should_clarify(user_message: str, guidance: Any) -> bool:
    """Decide whether to intercept with a clarification request.

    Conservative trigger: the request must be BOTH flagged ambiguous by the
    Phase 6 analyzer AND short enough that it plausibly lacks context. Long,
    detailed messages are answered directly even when mildly ambiguous.
    """
    from .response_intelligence.config import config as ri_config
    if not ri_config.CLARIFICATION_ENABLED:
        return False
    intent = getattr(guidance, "intent", None)
    if intent is None or not getattr(intent, "is_ambiguous", False):
        return False
    return len(user_message.strip()) <= ri_config.CLARIFICATION_MAX_CHARS


def derive_interpretations(user_message: str, guidance: Any, history: list | None = None) -> list[str]:
    """Derive 2-3 candidate interpretations for an ambiguous request.

    Heuristic only (no second LLM call), consistent with the project's
    local-heuristics philosophy. Falls back to a generic open question
    when no specific interpretation patterns match.

    SG-0352 (D-CB-3): when the request is a pronoun-only follow-up
    and the history resolves an antecedent, the options name it
    ("Explain photosynthesis in more depth") instead of the bare
    pronoun ("Explain it in more depth") — the user picks what they
    meant instead of guessing which "it" the card means. ``history``
    is the prior transcript (message dicts or objects with
    ``role``/``content``); without it the generic options stand.
    """
    msg = user_message.strip()
    msg_lower = msg.lower()
    mode = _mode_str(getattr(guidance, "mode", None))

    # Pronoun-only follow-ups ("it?", "explain that", "why?") — reference
    # the previous topic when history exists.
    pronouns = {"it", "that", "this", "them", "those", "he", "she", "they"}
    words = set(msg_lower.split())
    if words & pronouns:
        antecedent = None
        if history:
            try:
                from .response_intelligence.reference_resolution import find_antecedent
                antecedent = find_antecedent(history)
            except Exception:  # noqa: BLE001 — a failed lookup keeps the generic options
                antecedent = None
        if antecedent:
            topic = antecedent if len(antecedent) <= 60 else antecedent[:57].rsplit(" ", 1)[0]
            return [
                f"Explain {topic} in more depth",
                f"Show a practical example of {topic}",
                f"Summarize the key points about {topic}",
            ]
        return [
            "Explain it in more depth",
            "Show a practical example",
            "Summarize the key points",
        ]

    # Mode-flavored defaults
    if mode == "coding":
        return [
            f"Debug or fix code related to: {msg}",
            f"Explain how {msg} works",
            f"Write new code for: {msg}",
        ]
    if mode == "factual":
        return [
            f"A quick factual answer about: {msg}",
            f"A detailed explanation of: {msg}",
            "Compare different perspectives on it",
        ]
    if mode == "creative":
        return [
            f"Write a story or poem about: {msg}",
            f"Brainstorm ideas around: {msg}",
        ]
    if mode == "instructional":
        return [
            f"Step-by-step tutorial for: {msg}",
            f"Quick start guide for: {msg}",
        ]

    # Generic fallback
    return [
        f"A concise answer about: {msg}",
        f"A detailed explanation of: {msg}",
        "Something else — I'll type it myself",
    ]


# --- Arithmetic detection (SG-0492) -------------------------------------------
# A calculation may appear anywhere in the message ("Can you verify
# 12 * 3 + 5 for me?"), not only at the start. Two gates keep it
# conservative: with an explicit calc verb any single arithmetic
# expression routes; without one, only a standalone multi-operator,
# parenthesised, power or modulo expression routes ("The total is
# 12 + 3" does not). A month name immediately before the expression
# ("What is March 3/4?") marks it a date, not arithmetic.

_CALC_VERB = re.compile(
    r"\b(?:what (?:is|are)|calculate|compute|evaluate|verify|work out|how much is)\b"
)
_NUMBER = r"\d+(?:\.\d+)?"
_ARITH_EXPR = re.compile(
    rf"\(?\s*-?{_NUMBER}\s*(?:(?:\*\*|[%+*/-])\s*\(?\s*-?{_NUMBER}\s*\)?\s*)+"
)
_MONTHS = (
    "january", "february", "march", "april", "may", "june", "july",
    "august", "september", "october", "november", "december",
    "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept",
    "oct", "nov", "dec",
)


def _contains_arithmetic(msg_lower: str) -> bool:
    """True when the message asks for a bounded arithmetic verification."""
    has_verb = bool(_CALC_VERB.search(msg_lower))
    for match in _ARITH_EXPR.finditer(msg_lower):
        # Date guard: "March 3/4" is a date, not a calculation.
        before = msg_lower[max(0, match.start() - 12):match.start()]
        if any(month in before for month in _MONTHS):
            continue
        text = match.group(0)
        operators = re.findall(r"\*\*|[%+*/-]", text)
        if has_verb:
            return True
        if len(operators) >= 2 or "(" in text or "**" in text or "%" in text:
            return True
    return False


def capability_decide(
    user_message: str,
    enabled_tools: list[ToolDefinition],
    guidance: Any,
) -> CapabilityDecision:
    """
    Main entry point: decide which capabilities/tools to offer the model.

    This is the ONLY function that should be called from providers/__init__.py
    or api.py for capability orchestration.

    Args:
        user_message: The latest user message content
        enabled_tools: All currently enabled ToolDefinition objects
        guidance: ResponseGuidance object from Phase 6 (contains mode, intent, profile)

    Returns:
        CapabilityDecision with filtered tool list and metadata
    """
    msg_lower = user_message.lower().strip()

    # Get mode and intent from guidance (with fallbacks)
    mode = getattr(guidance, "mode", None)
    intent = getattr(guidance, "intent", None)
    mode_str = _mode_str(mode)

    # CLARIFY GATE (Phase 2): ambiguous short requests -> ask before answering.
    # Runs before tool routing so we never execute tools on an unclear request.
    if should_clarify(user_message, guidance):
        return CapabilityDecision(
            capability_required="none",
            tool_requirement="none",
            action_mode="clarify",
            confidence="medium",
            filtered_tools=[],
            reasoning="Ambiguous short request - clarify before answering",
        )

    # Detect capability signals
    signals = detect_capability_signals(msg_lower, intent, mode)

    # Build tool lookup
    tools_by_name = {t.name: t for t in enabled_tools}
    from .tools.charts import requested_chart_tool
    if chart := tools_by_name.get(requested_chart_tool(user_message)):
        return CapabilityDecision(
            capability_required="tool",
            tool_requirement="required",
            action_mode="execute",
            confidence="high",
            filtered_tools=[chart],
            reasoning="A data chart was requested",
            phase6_tool_signals=True,
        )
    calculator = tools_by_name.get("calculate_arithmetic")
    explicit_calculation = re.search(
        r"\b(?:use (?:the )?calculator|verify (?:the |this )?calculation)\b", msg_lower
    )
    arithmetic_question = _contains_arithmetic(msg_lower)
    # P9-AGENT-LIVE: an explicit feature request ("add to my calendar
    # on 2026-12-20") must not be hijacked by the date's arithmetic
    # shape — the explicit tool branch below wins.
    explicit_feature = any(
        signals.get(f"explicit_{name}")
        for name in EXPLICIT_TOOL_KEYWORDS
        if name not in {"calculate_arithmetic", "create_bar_chart",
                        "create_line_chart"})
    if calculator and (explicit_calculation
                       or (arithmetic_question and not explicit_feature)):
        return CapabilityDecision(
            capability_required="tool",
            tool_requirement="required",
            action_mode="execute",
            confidence="high",
            filtered_tools=[calculator],
            reasoning="Arithmetic verification requested",
            phase6_tool_signals=True,
        )

    # Default decision: conservative - all enabled tools available
    decision = CapabilityDecision(
        capability_required="none",
        tool_requirement="none",
        action_mode="answer",
        confidence="low",
        filtered_tools=enabled_tools.copy(),  # Conservative: all tools available
        reasoning="Default: all enabled tools available",
    )

    # SPECIAL CASE: Analysis mode with filesystem context -> conservative (all tools)
    # This handles "Investigate why my project is broken" - ambiguous, investigative
    if mode_str == "analysis" and signals["filesystem_context"] and tools_by_name:
        decision.capability_required = "tool"
        decision.tool_requirement = "possible"
        decision.action_mode = "investigate"
        decision.confidence = "low"
        decision.filtered_tools = enabled_tools
        decision.reasoning = "Analysis mode + filesystem context - all tools available for model decision"
        decision.phase6_tool_signals = False
        return decision

    # HIGH CONFIDENCE: Explicit tool request -> filter to that tool
    explicit_tools = []
    explicit_tool_names = []
    if signals["explicit_list_files"] and "list_files" in tools_by_name:
        explicit_tools.append(tools_by_name["list_files"])
        explicit_tool_names.append("list_files")
    if signals["explicit_read_file"] and "read_file" in tools_by_name:
        explicit_tools.append(tools_by_name["read_file"])
        explicit_tool_names.append("read_file")
    if signals["explicit_web_search"] and "web_search" in tools_by_name:
        explicit_tools.append(tools_by_name["web_search"])
        explicit_tool_names.append("web_search")
    if signals["explicit_execute_code"] and "execute_code" in tools_by_name:
        explicit_tools.append(tools_by_name["execute_code"])
        explicit_tool_names.append("execute_code")
    if signals.get("explicit_edit_file") and "edit_file" in tools_by_name:
        explicit_tools.append(tools_by_name["edit_file"])
        explicit_tool_names.append("edit_file")
    if signals.get("explicit_write_file") and "write_file" in tools_by_name:
        explicit_tools.append(tools_by_name["write_file"])
        explicit_tool_names.append("write_file")
    for _name in ("calendar_list_events", "calendar_create_event",
                  "email_list_messages", "email_create_draft",
                  "git_status", "git_diff", "git_log", "git_commit",
                  "ask_user", "wait_timer", "diary_write",
                  # P9-AGENT-LIVE feature tools.
                  "memory_recall", "memory_save", "knowledge_search",
                  "search_chats", "list_notes", "create_note",
                  "list_artifacts", "create_artifact", "list_automations",
                  "create_automation", "list_life_entries",
                  "add_life_entry", "budget_status", "list_models_status",
                  "list_connectors_status", "list_agents_skills",
                  "speak_text", "publish_artifact", "list_eval_tasks",
                  "create_eval_task",
                  # P10-AGENT feature tools.
                  "get_artifact", "update_note", "delete_note",
                  "update_artifact", "delete_artifact",
                  "set_automation_enabled", "delete_automation",
                  "delete_life_entry", "list_projects",
                  "create_project", "list_goals_tasks", "create_goal",
                  "create_task", "update_task_status", "edit_photo",
                  "extract_web_page",
                  # P47-WORKFLOW-AGENT workflow graph tools.
                  "get_workflow", "create_workflow",
                  "update_workflow", "set_workflow_enabled",
                  "delete_workflow", "run_workflow",
                  "test_workflow_node",
                  # P47-SURFACE-SETTINGS explicit surface/settings/model.
                  "open_surface", "list_surface_actions", "get_setting",
                  "set_setting", "switch_model",
                  # P48-UNDO explicit undo.
                  "list_undoable", "undo_action",
                  # P48-DELEGATE delegation tools.
                  "list_agents", "delegate_to_agent",
                  "get_delegation", "cancel_delegation",
                  # P48-NIGHT explicit night queue/report.
                  "queue_for_night", "night_report",
                  # P50-JARVIS explicit night queue/telling prefs.
                  "list_night_queue", "cancel_night_item",
                  "get_telling_preferences",
                  "set_telling_preferences",
                  # P51-JARVIS explicit automation depth/extensions.
                  "update_automation", "run_automation_now",
                  "list_automation_runs", "list_extensions"):
        if signals.get(f"explicit_{_name}") and _name in tools_by_name:
            explicit_tools.append(tools_by_name[_name])
            explicit_tool_names.append(_name)

    # "Read this aloud" is speech, not a file read: the generic
    # read_file keyword ("read ") must not ride along.
    if "speak_text" in explicit_tool_names and "read_file" in explicit_tool_names:
        explicit_tools = [t for t in explicit_tools if t.name != "read_file"]
        explicit_tool_names.remove("read_file")
    # P10-AGENT: "open my saved document" is get_artifact, not a
    # workspace file read — the generic read_file keyword rides along.
    if "get_artifact" in explicit_tool_names and "read_file" in explicit_tool_names:
        explicit_tools = [t for t in explicit_tools if t.name != "read_file"]
        explicit_tool_names.remove("read_file")

    # P10-AGENT: an id-taking tool is useless alone — the model must
    # first list to find the id. Offer the read companion alongside
    # (still a tight, explicit set; signalless prompts offer neither).
    _ID_COMPANIONS = {
        "get_artifact": "list_artifacts",
        "update_artifact": "list_artifacts",
        "delete_artifact": "list_artifacts",
        "publish_artifact": "list_artifacts",
        "update_note": "list_notes",
        "delete_note": "list_notes",
        "set_automation_enabled": "list_automations",
        "delete_automation": "list_automations",
        # P47-WORKFLOW-AGENT: find the workflow id first.
        "get_workflow": "list_automations",
        "update_workflow": "list_automations",
        "set_workflow_enabled": "list_automations",
        "delete_workflow": "list_automations",
        "run_workflow": "list_automations",
        "test_workflow_node": "list_automations",
        "delete_life_entry": "list_life_entries",
        "update_task_status": "list_goals_tasks",
        "create_task": "list_goals_tasks",
        "calendar_update_event": "calendar_list_events",
        "calendar_delete_event": "calendar_list_events",
        # P16-LEFTOVERS: find the photo's file id first.
        "edit_photo": "knowledge_search",
        # P47: a setting change may need the current value; a model
        # switch may need the model list.
        "set_setting": "get_setting",
        "switch_model": "list_models_status",
        # P48-UNDO: undoing may need the list to pick an entry.
        "undo_action": "list_undoable",
        # P48-DELEGATE: delegate needs the agent list for names;
        # cancel needs the delegation list for run ids.
        "delegate_to_agent": "list_agents",
        "cancel_delegation": "get_delegation",
        # P50-JARVIS: cancel by title/id needs the queue list;
        # a telling change may need the current rules.
        "cancel_night_item": "list_night_queue",
        "set_telling_preferences": "get_telling_preferences",
        # P51-JARVIS: automation id comes from the list.
        "update_automation": "list_automations",
        "run_automation_now": "list_automations",
        "list_automation_runs": "list_automations",
    }
    for _name in list(explicit_tool_names):
        _companion = _ID_COMPANIONS.get(_name)
        if _companion and _companion in tools_by_name \
                and _companion not in explicit_tool_names:
            explicit_tools.append(tools_by_name[_companion])
            explicit_tool_names.append(_companion)

    # P47: "open image tab and create a cat" must offer BOTH the
    # open and that surface's operate tools (capability manifest) —
    # offering open_surface alone would make the create impossible,
    # the exact mode-dependent loss REQ-C §2.2 calls a defect.
    if "open_surface" in explicit_tool_names:
        try:
            from .capability_manifest import (
                parse_open_intent,
                surface_actions,
            )

            _intent = parse_open_intent(user_message)
            if _intent:
                for _name in surface_actions(_intent["surface_id"]):
                    if _name in tools_by_name \
                            and _name not in explicit_tool_names:
                        explicit_tools.append(tools_by_name[_name])
                        explicit_tool_names.append(_name)
        except Exception:  # noqa: BLE001 — open alone still offered
            pass

    if explicit_tools:
        # Determine capability type based on which tool was explicitly requested
        if "web_search" in explicit_tool_names:
            decision.capability_required = "research"
        else:
            # list_files, read_file, execute_code all use "tool"
            decision.capability_required = "tool"

        decision.tool_requirement = "required"
        decision.action_mode = "execute"
        decision.confidence = "high"
        decision.filtered_tools = explicit_tools
        decision.reasoning = f"Explicit tool request detected: {explicit_tool_names}"
        decision.phase6_tool_signals = True
        return decision

    # ARTIFACT SELECTION (SG-0470/SG-0485): explicit deliverable-creation
    # language selects the artifact workspace. The reply itself is
    # unaffected — filtered_tools stays enabled — the decision is the
    # escalation signal the Chat route surfaces as a one-tap chip.
    if _is_artifact_request(msg_lower):
        decision.capability_required = "artifact"
        decision.tool_requirement = "possible"
        decision.action_mode = "transform"
        decision.confidence = "high"
        decision.filtered_tools = enabled_tools.copy()
        decision.reasoning = "Artifact-suitable request detected"
        decision.phase6_tool_signals = False
        return decision

    # Code execution - contextual (not explicit). Checked before the code
    # branch: "run this function in the sandbox" asks for execution, not
    # for the Code Agent. The signal itself (run/execute + code/script/
    # python/function) is specific enough to carry the decision in any
    # mode — the real classifier rarely produces CODING for "run the
    # following function" requests, so a mode gate made this branch dead.
    if signals["code_execution_context"] and "execute_code" in tools_by_name:
        decision.capability_required = "tool"
        decision.tool_requirement = "possible"  # Contextual, not explicit
        decision.action_mode = "execute"
        decision.confidence = "medium"
        decision.filtered_tools = [tools_by_name["execute_code"]]
        decision.reasoning = "Code execution context + coding mode"
        decision.phase6_tool_signals = True
        return decision

    # CODE ESCALATION (SG-0469/SG-0481): a code-generation/debugging
    # request selects the dedicated Code path. Same contract as above:
    # the in-chat reply keeps all tools; the decision surfaces the chip.
    if _is_code_generation_request(msg_lower, mode_str):
        decision.capability_required = "code"
        decision.tool_requirement = "possible"
        decision.action_mode = "execute"
        decision.confidence = "high"
        decision.filtered_tools = enabled_tools.copy()
        decision.reasoning = "Code-generation request detected"
        decision.phase6_tool_signals = False
        return decision

    # MEDIUM CONFIDENCE: Strong context signals + Phase 6 intent
    # File system access
    if signals["filesystem_context"] and ("list_files" in tools_by_name or "read_file" in tools_by_name):
        # Only if Phase 6 suggests action/instructional mode
        if mode_str in CONTEXT_MODES:
            file_tools = []
            if "list_files" in tools_by_name:
                file_tools.append(tools_by_name["list_files"])
            if "read_file" in tools_by_name:
                file_tools.append(tools_by_name["read_file"])
            if file_tools:
                decision.capability_required = "file"
                decision.tool_requirement = "possible"
                decision.action_mode = "investigate"
                decision.confidence = "medium"
                decision.filtered_tools = file_tools
                decision.reasoning = "Filesystem context + instructional/coding/analysis mode"
                decision.phase6_tool_signals = True
                return decision

    # Web search
    if signals["web_context"] and "web_search" in tools_by_name:
        if mode_str in CONTEXT_MODES:
            decision.capability_required = "research"
            decision.tool_requirement = "possible"
            decision.action_mode = "investigate"
            decision.confidence = "medium"
            decision.filtered_tools = [tools_by_name["web_search"]]
            decision.reasoning = "Web search context + factual/instructional/analysis mode"
            decision.phase6_tool_signals = True
            return decision

    # D-AB-1: direct-answer questions need no tools — but only after
    # the explicit and context branches have had their say. The old
    # position (first) swallowed real tool requests: "Look up the
    # population of Tokyo" ("population of" is a direct-answer
    # trigger) and "What is the latest Python version today?"
    # ("what is" + recency context) both got zero tools. An explicit
    # request or a strong recency context is stronger evidence than a
    # question-word heuristic.
    if signals["direct_answer"]:
        decision.capability_required = "none"
        decision.tool_requirement = "none"
        decision.action_mode = "answer"
        decision.confidence = "high"
        # D-AB-1 second amendment: [] for builtins, but non-builtin
        # tools pass through (the heuristic cannot judge them).
        decision.filtered_tools = _passthrough_unknown_tools(enabled_tools)
        decision.reasoning = "Direct answer question detected - no tool needed"
        decision.phase6_tool_signals = False
        return decision

    # LOW CONFIDENCE / DEFAULT: No specific tool signals
    # For pure explanation/training, no tools needed — but only when the
    # request carries no filesystem/web/code context at all. The old
    # check fired on the bare substring "why" ("Investigate why my
    # project is broken" is conversational, so it reached this branch
    # and got ZERO tools with high confidence — the model could not even
    # list files to investigate).
    if signals["pure_explanation"] and not (
        signals["filesystem_context"] or signals["web_context"] or signals["code_execution_context"]
    ):
        decision.capability_required = "none"
        decision.tool_requirement = "none"
        decision.action_mode = "answer"
        decision.confidence = "high"
        # D-AB-1 second amendment: [] for builtins, but non-builtin
        # tools pass through (the heuristic cannot judge them).
        decision.filtered_tools = _passthrough_unknown_tools(enabled_tools)
        decision.reasoning = "Pure explanation detected - no tool needed"
        decision.phase6_tool_signals = False
        return decision

    # PHASE 6 TIEBREAKER (SG-0463/0466/0467): Phase 6 computes
    # capability_hint/tool_need for every request, but nothing consumed
    # them — detect_capability_signals ignored its guidance_intent
    # argument. When the local branches above are inconclusive, follow
    # Phase 6 instead of the conservative default.
    hint = getattr(intent, "capability_hint", None) or "none"
    need = getattr(intent, "tool_need", None) or "none"
    if hint == "file" and ("list_files" in tools_by_name or "read_file" in tools_by_name):
        file_tools = [tools_by_name[name] for name in ("list_files", "read_file") if name in tools_by_name]
        decision.capability_required = "file"
        decision.tool_requirement = "required" if need == "likely" else "possible"
        decision.action_mode = "investigate"
        decision.confidence = "medium"
        decision.filtered_tools = file_tools
        decision.reasoning = "Phase 6 capability hint: file"
        decision.phase6_tool_signals = True
        return decision
    if hint == "web" and "web_search" in tools_by_name:
        decision.capability_required = "research"
        decision.tool_requirement = "required" if need == "likely" else "possible"
        decision.action_mode = "investigate"
        decision.confidence = "medium"
        decision.filtered_tools = [tools_by_name["web_search"]]
        decision.reasoning = "Phase 6 capability hint: web"
        decision.phase6_tool_signals = True
        return decision
    if hint == "tool" and need == "likely" and tools_by_name:
        decision.capability_required = "tool"
        decision.tool_requirement = "possible"
        decision.action_mode = "execute"
        decision.confidence = "medium"
        decision.filtered_tools = enabled_tools.copy()
        decision.reasoning = "Phase 6 capability hint: tool"
        decision.phase6_tool_signals = True
        return decision

    # Creative writing with no tool signals needs no tools — offering the
    # file/web/code tools for a poem was noise the model could act on.
    if mode_str == "creative":
        decision.capability_required = "none"
        decision.tool_requirement = "none"
        decision.action_mode = "answer"
        decision.confidence = "high"
        # D-AB-1 second amendment: [] for builtins, but non-builtin
        # tools pass through (the heuristic cannot judge them).
        decision.filtered_tools = _passthrough_unknown_tools(enabled_tools)
        decision.reasoning = "Creative writing detected - no tool needed"
        decision.phase6_tool_signals = False
        return decision

    # D-AB-1 fall-through: no branch found any tool signal, so offer
    # nothing from the builtin vocabulary — but pass through any
    # enabled non-builtin tool (D-AB-1 second amendment: the heuristic
    # cannot judge tools outside its vocabulary, and the provider loop
    # drops model calls for unoffered tools). The old fall-through
    # offered every enabled tool while stating none was needed — the
    # unnecessary-call surface itself (SG-0278): the model could call
    # tools speculatively on a plain question ("Write a haiku",
    # "Explain TCP vs UDP"). Explicit requests still route above;
    # code/artifact escalations keep ALL by design (SG-0469/0470 —
    # escalation signals, not filters) and the analysis+filesystem
    # branch keeps ALL (pinned by
    # test_ambiguous_request_preserves_tools).
    decision.capability_required = "none"
    decision.tool_requirement = "none"
    decision.action_mode = "answer"
    decision.confidence = "low"
    decision.filtered_tools = _passthrough_unknown_tools(enabled_tools)
    decision.reasoning = "No tool signals - no tools offered"
    return decision
