"""agent_runtime/tool_audit.py — pi "four built-in tools only" design check (P3-59).

pi ships exactly four built-in tools (read / bash / edit / write) in
``pi-coding-agent``; everything else is an extension. Sangam ships 64
registered built-ins (13 at P3-59; P7-8/9/10 added calendar, email
and programmatic tools; P8-CODE-1 typed git tools and P8-AGENT-2
ask_user/wait_timer/diary_write; P9-AGENT-LIVE feature tools x20;
P10-AGENT feature tools x14; P16-LEFTOVERS edit_photo;
P17-EXTRACT extract_web_page) (P3-21 count pin). This module is the design
P17-CAPABILITY everyday_tool) (P3-21 count pin). This module is the design
check, not a deletion spree (D-P59-4): it enumerates the registered
tools, classifies each against pi's four, and returns a per-tool
verdict — ``keep`` with the reason, or ``flag`` as a candidate for
removal/merge with the reason. Nothing is deleted here; a flagged
tool keeps working until a later batch decides on the merits.

A tool the audit table does not know is ``unreviewed`` — the audit
never silently passes a tool nobody reviewed (a new built-in, or a
dynamically registered MCP/connector tool, shows up as unreviewed
until the table grows a verdict for it).
"""
from __future__ import annotations

from typing import Any

# pi's four built-in tools (earendil-works/pi, pi-coding-agent).
PI_FOUR = ("read", "bash", "edit", "write")

# Per-tool verdicts, recorded in D-P59-4 (batch file P3-59.md).
# (pi_class, verdict, reason)
_TOOL_VERDICTS: dict[str, tuple[str, str, str]] = {
    # pi's four, verbatim.
    "read_file": ("read", "keep",
                  "pi read — read a file in the workspace"),
    "list_files": ("read", "keep",
                   "pi read — directory listing, a read specialisation"),
    "write_file": ("write", "keep",
                   "pi write — create or overwrite a file"),
    "edit_file": ("edit", "keep",
                  "pi edit — surgical edit of a file"),
    "run_bash": ("bash", "keep",
                 "pi bash — run a shell command"),
    # Sangam tools outside pi's four, kept with a recorded reason.
    "code_map": ("read", "keep",
                 "read-only workspace index — a read specialisation"),
    "web_search": ("other", "keep",
                   "outside pi's four; core to Sangam's research loop"),
    "generate_image": ("other", "keep",
                       "media generation, outside pi's four"),
    "render_motion_scene": ("other", "keep",
                            "chat motion rendering (P3-41), outside "
                            "pi's four"),
    "create_bar_chart": ("other", "keep",
                         "deterministic chart rendering (read-only output)"),
    "calendar_list_events": ("other", "keep",
                             "P7-8 calendar read — personal-workspace data"),
    "calendar_create_event": ("other", "keep",
                              "P7-8 calendar write, ask-tier approval"),
    "calendar_update_event": ("other", "keep",
                              "P7-8 calendar write, ask-tier approval"),
    "calendar_delete_event": ("other", "keep",
                              "P7-8 calendar write, ask-tier approval"),
    "email_list_messages": ("other", "keep",
                            "P7-9 inbox list/search, ask-tier approval"),
    "email_read_message": ("other", "keep",
                           "P7-9 inbox read, ask-tier approval"),
    "email_create_draft": ("other", "keep",
                           "P7-9 draft-only (no send tool), ask-tier"),
    "run_programmatic_tools": ("other", "keep",
                               "P7-10 sandboxed multi-tool program, "
                               "safe tools only from a model call"),
    "git_status": ("read", "keep",
                   "P8-CODE-1 typed git read — safer than bash git"),
    "git_diff": ("read", "keep",
                 "P8-CODE-1 typed git read — safer than bash git"),
    "git_log": ("read", "keep",
                "P8-CODE-1 typed git read — safer than bash git"),
    "git_commit": ("write", "keep",
                   "P8-CODE-1 typed commit of listed paths only, "
                   "ask-tier — safer than bash git"),
    "ask_user": ("other", "keep",
                 "P8-AGENT-2 ask the user and wait — the user "
                 "answering is the gate"),
    "wait_timer": ("other", "keep",
                   "P8-AGENT-2 bounded pause, no side effects"),
    "diary_write": ("other", "keep",
                    "P8-AGENT-2 agent diary write, ask-tier"),

    # P9-AGENT-LIVE feature tools — every Sangam area live via tools;
    # reads owner-scoped allow-tier, writes ask-tier.
    "memory_recall": ("other", "keep",
                      "P9-AGENT-LIVE memory read, owner-scoped"),
    "memory_save": ("other", "keep",
                    "P9-AGENT-LIVE memory write, ask-tier, defense-scanned"),
    "knowledge_search": ("other", "keep",
                         "P9-AGENT-LIVE knowledge/RAG search, owner-scoped"),
    "search_chats": ("other", "keep",
                     "P9-AGENT-LIVE past-chat search, owner-scoped"),
    "list_notes": ("other", "keep",
                   "P9-AGENT-LIVE quick-notes read, owner-scoped"),
    "create_note": ("other", "keep",
                    "P9-AGENT-LIVE quick-note write, ask-tier"),
    "list_artifacts": ("other", "keep",
                       "P9-AGENT-LIVE documents/diagrams/design list"),
    "create_artifact": ("other", "keep",
                        "P9-AGENT-LIVE document/diagram/design create, ask-tier"),
    "list_automations": ("other", "keep",
                         "P9-AGENT-LIVE automations/workflows read"),
    "create_automation": ("other", "keep",
                          "P9-AGENT-LIVE automation draft (off by default), ask-tier"),
    "list_life_entries": ("other", "keep",
                          "P9-AGENT-LIVE life entries read, owner-scoped"),
    "add_life_entry": ("other", "keep",
                       "P9-AGENT-LIVE life entry write, ask-tier"),
    "budget_status": ("other", "keep",
                      "P9-AGENT-LIVE spend/budget read, no keys"),
    "what_needs_me": ("other", "keep",
                      "P47-TELLING approvals/failures/reminders/deadlines digest"),
    "queue_for_night": ("other", "keep",
                        "P48-NIGHT overnight queue write, ask-tier + chat gate, explicit cap"),
    "night_report": ("other", "keep",
                     "P48-NIGHT morning report read, owner-scoped"),
    "list_night_queue": ("other", "keep",
                         "P50-JARVIS night queue read, owner-scoped"),
    "cancel_night_item": ("other", "keep",
                          "P50-JARVIS cancel queued night work, "
                          "journaled re-queue undo"),
    "get_telling_preferences": ("other", "keep",
                                "P50-JARVIS telling rules read"),
    "set_telling_preferences": ("other", "keep",
                                "P50-JARVIS telling rules write, "
                                "ask-tier + chat gate, journaled"),
    "update_automation": ("other", "keep",
                          "P51-JARVIS automation edit, never flips "
                          "on/off, ask-tier + chat gate, journaled"),
    "run_automation_now": ("other", "keep",
                           "P51-JARVIS automation run-now, "
                           "exactly-once, ask-tier + chat gate"),
    "list_automation_runs": ("other", "keep",
                             "P51-JARVIS automation history read, "
                             "secret-scrubbed"),
    "list_extensions": ("other", "keep",
                        "P51-JARVIS extensions status read"),
    "list_models_status": ("other", "keep",
                           "P9-AGENT-LIVE models + can-drive-tools note, no keys"),
    "list_connectors_status": ("other", "keep",
                               "P9-AGENT-LIVE connector status read"),
    "list_agents_skills": ("other", "keep",
                           "P9-AGENT-LIVE agents/skills list"),
    "list_agents": ("other", "keep",
                    "P48-DELEGATE agents list for delegation"),
    "delegate_to_agent": ("other", "keep",
                          "P48-DELEGATE delegate to a named agent, "
                          "ask-tier + chat gate, idempotent, "
                          "budget-reserved, telling on completion"),
    "get_delegation": ("other", "keep",
                       "P48-DELEGATE delegation status/result read"),
    "cancel_delegation": ("other", "keep",
                          "P48-DELEGATE stop a delegated run for real"),
    # RAA-F computer controller x11: born off, owner-session
    # only, handler approval floors, never-Always floor, stop.
    "computer_screen": ("other", "keep",
                        "RAA-F screen text read, owner-session only"),
    "computer_screenshot": ("other", "keep",
                            "RAA-F screenshot, ask-tier + handler approval"),
    "computer_move": ("other", "keep",
                      "RAA-F mouse move, ask-tier + handler approval"),
    "computer_click": ("other", "keep",
                       "RAA-F mouse click, verified label, floor asks"),
    "computer_scroll": ("other", "keep",
                        "RAA-F mouse scroll, ask-tier + handler approval"),
    "computer_drag": ("other", "keep",
                      "RAA-F mouse drag, verified label, floor asks"),
    "computer_type": ("other", "keep",
                      "RAA-F keyboard type, password refusal, floor asks"),
    "computer_keys": ("other", "keep",
                      "RAA-F key press, Enter/Delete floor asks"),
    "computer_open_app": ("other", "keep",
                          "RAA-F open app, shell/banking refusal"),
    "computer_focus_window": ("other", "keep",
                              "RAA-F focus window, refusal contexts"),
    "computer_stop": ("other", "keep",
                      "RAA-F kill switch, only removes authority"),
    "speak_text": ("other", "keep",
                   "P9-AGENT-LIVE voice TTS to saved audio, ask-tier"),
    "publish_artifact": ("other", "keep",
                         "P9-AGENT-LIVE publish-as-page, ask-tier, expiring"),
    "list_eval_tasks": ("other", "keep",
                        "P9-AGENT-LIVE eval tasks read"),
    "create_eval_task": ("other", "keep",
                         "P9-AGENT-LIVE eval task create, unapproved, ask-tier"),
    # P10-AGENT: read/update/delete existing work + projects/goals/
    # tasks; deletes ask-tier + chat-approval-gated.
    "get_artifact": ("other", "keep",
                     "P10-AGENT artifact content read, owner-scoped"),
    "update_artifact": ("other", "keep",
                        "P10-AGENT artifact new-version write, ask-tier"),
    "delete_artifact": ("other", "keep",
                        "P10-AGENT artifact delete, ask-tier + chat gate"),
    "update_note": ("other", "keep",
                    "P10-AGENT quick-note update, ask-tier"),
    "delete_note": ("other", "keep",
                    "P10-AGENT quick-note delete, ask-tier + chat gate"),
    "set_automation_enabled": ("other", "keep",
                               "P10-AGENT automation on/off, ask-tier + chat gate"),
    "delete_automation": ("other", "keep",
                          "P10-AGENT automation delete, ask-tier + chat gate"),
    "delete_life_entry": ("other", "keep",
                          "P10-AGENT life entry delete, ask-tier + chat gate"),
    "list_projects": ("other", "keep",
                      "P10-AGENT projects read, owner-scoped"),
    "create_project": ("other", "keep",
                       "P10-AGENT project create, ask-tier"),
    "list_goals_tasks": ("other", "keep",
                         "P10-AGENT goals/tasks read, owner-scoped"),
    "create_goal": ("other", "keep",
                    "P10-AGENT goal create, ask-tier"),
    "create_task": ("other", "keep",
                    "P10-AGENT task create, ask-tier"),
    "update_task_status": ("other", "keep",
                           "P10-AGENT task status write, ask-tier"),
    "edit_photo": ("other", "keep",
                   "P16-LEFTOVERS local photo finishing, ask-tier, "
                   "original kept, undo deletes the copy"),
    "extract_web_page": ("other", "keep",
                         "P17-EXTRACT structured web page read, "
                         "read-only, SSRF-pinned + robots-respecting"),
    # P47-WORKFLOW-AGENT workflow graph tools.
    "get_workflow": ("other", "keep",
                     "P47 workflow read, owner-scoped"),
    "create_workflow": ("other", "keep",
                        "P47 workflow draft (off), ask-tier"),
    "update_workflow": ("other", "keep",
                        "P47 workflow edit, ask-tier + chat gate, "
                        "previous version restorable"),
    "set_workflow_enabled": ("other", "keep",
                             "P47 workflow activate/deactivate, "
                             "ask-tier + chat gate"),
    "delete_workflow": ("other", "keep",
                        "P47 workflow delete, ask-tier + chat gate"),
    "run_workflow": ("other", "keep",
                     "P47 workflow run, ask-tier + chat gate, "
                     "idempotent + budget-reserved"),
    "test_workflow_node": ("other", "keep",
                           "P47 workflow step test, ask-tier + "
                           "chat gate, saves nothing"),
    "everyday_tool": ("other", "keep",
                      "P17-CAPABILITY bill split + data format, "
                      "read-only pure compute; passwords refused"),
    "open_surface": ("other", "keep",
                     "P47 Jarvis core: assistant opens a surface "
                     "visibly; no server state change"),
    "list_surface_actions": ("other", "keep",
                             "P47 capability-manifest discovery "
                             "for weak models, read-only"),
    "get_setting": ("other", "keep",
                    "P47 allowlisted setting read, owner-scoped; "
                    "secrets/prompts excluded"),
    "set_setting": ("other", "keep",
                    "P47 allowlisted setting write, ask-tier, "
                    "sensitive keys gate in chat, undo = previous"),
    "switch_model": ("other", "keep",
                     "P47 plain-words model switch, ask-tier, "
                     "undo = previous default; no download/key"),
    "list_undoable": ("other", "keep",
                      "P48 undo-journal read, owner-scoped"),
    "undo_action": ("other", "keep",
                    "P48 exactly-once journal undo, ask-tier + "
                    "chat gate"),
    # Flagged: candidates for removal/merge, kept working for now.
    "execute_code": ("bash", "flag",
                     "overlaps run_bash — both execute arbitrary code; "
                     "kept because the sandboxed snippet runner differs "
                     "from shell — candidate for merge behind one "
                     "'execute' tool"),
    "calculate_arithmetic": ("other", "flag",
                             "deterministic arithmetic the model can do "
                             "inline — candidate for removal; kept because "
                             "deterministic results beat model arithmetic"),
    "create_line_chart": ("other", "flag",
                          "candidate for merge with create_bar_chart into "
                          "one chart tool with a kind parameter; kept — "
                          "both have distinct MIME contracts"),
}


def audit_tool_surface(registry: Any = None) -> dict:
    """Audit the code-agent tool surface against pi's four built-ins.

    ``registry`` is an ``AgentToolRegistry`` (default: the loop's
    default registry). Returns ``{"tools": [...], "counts": {...},
    "pi_four": [...]}``; each tool entry carries its name, enabled
    state, membership in the chat/code-agent offered sets, pi class,
    verdict (``keep`` / ``flag`` / ``unreviewed``) and reason.
    MCP/connector tools registered at runtime are not built-ins —
    they appear as ``unreviewed`` until the table grows a verdict.
    """
    if registry is None:
        from .tool_registry import default_registry  # noqa: PLC0415 — lazy: same reason as the other seams

        registry = default_registry
    # Lazy import: code_agent is heavy and imports the agent_runtime
    # package lazily itself; importing it at module level here would
    # risk a cycle.
    from backend.code_agent import CHAT_AGENT_TOOLS, CODE_AGENT_TOOLS  # noqa: PLC0415

    chat_tools = set(CHAT_AGENT_TOOLS)
    code_tools = set(CODE_AGENT_TOOLS)
    tools = []
    counts = {"registered": 0, "keep": 0, "flag": 0, "unreviewed": 0}
    for name in sorted(registry.names()):
        counts["registered"] += 1
        known = _TOOL_VERDICTS.get(name)
        if known is None:
            pi_class, verdict, reason = (
                "other", "unreviewed",
                "not in the P3-59 audit table (new built-in or "
                "dynamically registered tool) — needs a verdict")
        else:
            pi_class, verdict, reason = known
        counts[verdict] += 1
        tools.append({
            "name": name,
            "enabled": bool(registry.is_enabled(name)),
            "in_chat_tools": name in chat_tools,
            "in_code_tools": name in code_tools,
            "pi_class": pi_class,
            "verdict": verdict,
            "reason": reason,
        })
    return {"tools": tools, "counts": counts, "pi_four": list(PI_FOUR)}
