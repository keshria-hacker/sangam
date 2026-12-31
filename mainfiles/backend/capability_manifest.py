"""One capability manifest (P47-SURFACE-SETTINGS, REQ-C §7/§8/§10 P0).

Every Sangam surface declares, in this one registry, the agent actions
that operate it. Chat, agent mode, code mode and voice read different
tool subsets today; REQ-C §2.2 calls the silent loss of a whole surface
between modes a defect. This manifest does not pretend the modes are
already equal — it makes the difference *visible and pinned*:

- ``SURFACES`` maps surface id -> title/destination/plain aliases and
  the tools that operate it (derived from ``TOOL_SURFACE``).
- ``TOOL_SURFACE`` maps every registered built-in tool to exactly one
  surface (or ``core`` for chat-wide helpers). A drift test
  (``tests/test_p47_surface_settings.py``) pins it to the live tool
  registry: a new tool without a manifest row fails, and a manifest
  row naming a dead tool fails.
- ``MODE_EXCLUSIONS`` records, per mode, the registered tools that
  mode does *not* offer, with the reason class. The drift test
  recomputes the real difference from ``CHAT_AGENT_TOOLS`` /
  ``CODE_AGENT_TOOLS`` / the voice allowlist and fails when reality
  and this record disagree — mode-dependent tool loss can no longer
  change silently.
- The settings allowlists live here too: which settings the assistant
  may read/change by prompt, which of those are sensitive (approval
  first), and the plain-language aliases people actually say. Secrets
  are never in the settings blob and never enter these lists; keys
  not listed are refused, not guessed.

The frontend mirror (``features/chat/surface_actions.js``) carries the
same surface ids/aliases for deterministic "open X" routing before any
model call; the drift test compares the two alias tables.
"""
from __future__ import annotations

import re
from typing import Any

# ---------------------------------------------------------------------------
# Surfaces. Ids are the frontend feature ids (features/tabs/features.js)
# plus the destination pages and Chat itself. ``dest`` is the tab the
# frontend opens; ``aliases`` are the plain words a person says.
# ---------------------------------------------------------------------------

SURFACES: dict[str, dict[str, Any]] = {
    "chat": {"title": "Chat", "dest": "chat",
             "aliases": ["chat", "conversation"]},
    "home": {"title": "Overview", "dest": "home",
             "aliases": ["overview", "home", "start page"]},
    "work": {"title": "Work", "dest": "work", "aliases": ["work"]},
    "create": {"title": "Create", "dest": "create",
               "aliases": ["create"]},
    "knowledge": {"title": "Knowledge", "dest": "knowledge",
                  "aliases": ["knowledge"]},
    "library": {"title": "Library", "dest": "library",
                "aliases": ["library"]},
    "settings": {"title": "Settings", "dest": "settings",
                 "aliases": ["settings", "preferences", "options"]},
    # Work sections
    "work.agents": {"title": "Agents", "dest": "work",
                    "aliases": ["agents", "agent"]},
    "work.tasks": {"title": "Tasks", "dest": "work",
        "aliases": ["tasks", "task list"]},
    "work.teams": {"title": "Teams", "dest": "work",
        "aliases": ["teams", "agent teams"]},
    "work.compare": {"title": "Compare models", "dest": "work",
        "aliases": ["compare", "compare models"]},
    "work.prompts": {"title": "Prompt studio", "dest": "work",
        "aliases": ["prompt studio", "prompt ide"]},
    "work.history": {"title": "Agent runs", "dest": "work",
        "aliases": ["agent runs", "agent history"]},
    "work.approvals": {"title": "Approvals", "dest": "work",
        "aliases": ["approvals", "agent permissions"]},
    "work.spec": {"title": "Spec wizard", "dest": "work",
        "aliases": ["spec wizard", "specification", "spec"]},
    "work.code": {"title": "Code", "dest": "work",
                  "aliases": ["code", "coding", "code editor"]},
    "work.workflows": {"title": "Workflows", "dest": "work",
                       "aliases": ["workflows", "workflow",
                                   "workflow builder"]},
    "work.activity": {"title": "Activity", "dest": "work",
                      "aliases": ["activity", "runs", "run history",
                                  "jobs"]},
    "work.artifacts": {"title": "Saved outputs", "dest": "work",
                       "aliases": ["saved outputs", "artifacts",
                                   "saved work", "outputs"]},
    "work.security": {"title": "Security", "dest": "work",
                      "aliases": ["security", "security checks"]},
    "work.engineering": {"title": "Engineering", "dest": "work",
                         "aliases": ["engineering",
                                     "build process"]},
    "work.calendar": {"title": "Calendar", "dest": "work",
                      "aliases": ["calendar", "schedule"]},
    "work.email": {"title": "Email", "dest": "work",
                   "aliases": ["email", "mail", "inbox"]},
    "work.automations": {"title": "Automations", "dest": "work",
                         "aliases": ["automations", "automation",
                                     "scheduled tasks"]},
    "work.night": {"title": "Night work", "dest": "work",
                   "aliases": ["night work", "night", "overnight",
                               "morning report", "while i sleep"]},
    "work.devqa": {"title": "Quality & checks", "dest": "work",
                   "aliases": ["quality", "quality and checks",
                               "checks", "evals"]},
    # Create sections
    "create.documents": {"title": "Documents", "dest": "create",
                         "aliases": ["documents", "document", "docs",
                                     "notes"]},
    "create.writing": {"title": "Writing", "dest": "create",
        "aliases": ["writing", "writing studio"]},
    "create.motion": {"title": "Motion", "dest": "create",
        "aliases": ["motion", "motion explainers"]},
    "create.diagrams": {"title": "Diagrams", "dest": "create",
                        "aliases": ["diagrams", "diagram"]},
    "create.image": {"title": "Image", "dest": "create",
                     "aliases": ["image", "images", "photo", "photos",
                                 "picture", "pictures"]},
    "create.voice": {"title": "Voice", "dest": "create",
                     "aliases": ["voice", "audio", "speech",
                                 "text to speech"]},
    "create.design": {"title": "Design", "dest": "create",
                      "aliases": ["design", "design studio"]},
    "create.poster": {"title": "Poster", "dest": "create",
                      "aliases": ["poster", "posters", "flyer"]},
    "create.media": {"title": "Video & audio", "dest": "create",
                     "aliases": ["video", "videos", "media",
                                 "video and audio", "music"]},
    "create.studio": {"title": "Multi-step media", "dest": "create",
                      "aliases": ["multi-step media", "media studio",
                                  "studio"]},
    "create.data": {"title": "Data", "dest": "create",
                    "aliases": ["data", "spreadsheet data",
                                "data analysis"]},
    # Knowledge sections
    "knowledge.files": {"title": "Files", "dest": "knowledge",
                        "aliases": ["files", "my files",
                                    "uploaded files"]},
    "knowledge.research": {"title": "Research", "dest": "knowledge",
                           "aliases": ["research"]},
    "knowledge.projects": {"title": "Projects", "dest": "knowledge",
                           "aliases": ["projects", "project"]},
    # Settings sections
    "settings.models": {"title": "Models", "dest": "settings",
                        "aliases": ["models", "model", "providers"]},
    "settings.computer": {"title": "Computer control",
                          "dest": "settings",
                          "aliases": ["computer control",
                                      "mouse and keyboard"]},
    # Library sections
    "library.skills": {"title": "Skills", "dest": "library",
                       "aliases": ["skills", "skill"]},
    "library.mcp": {"title": "Tool servers", "dest": "library",
                    "aliases": ["tool servers", "mcp", "connectors"]},
    "library.extensions": {"title": "Extensions", "dest": "library",
                           "aliases": ["extensions", "extension"]},
    "library.templates": {"title": "Prompts", "dest": "library",
                          "aliases": ["prompts", "prompt templates",
                                      "templates"]},
    "library.reference": {"title": "Reference", "dest": "library",
                          "aliases": ["reference", "reference catalogue",
                                      "catalogue"]},
}

#: Surfaces the P47 batch proves end-to-end (open visibly + operate +
#: result card). The rest open visibly too; their operate tools are
#: whatever the manifest already lists, honestly.
P47_PROVEN_SURFACES = (
    "create.image", "create.voice", "create.design", "create.poster",
    "create.documents", "work.code", "work.automations",
    "work.workflows", "settings", "settings.models",
)

# ---------------------------------------------------------------------------
# Tool -> surface. Every registered built-in tool appears exactly once.
# "core" = chat-wide helpers that belong to no single surface.
# ---------------------------------------------------------------------------

TOOL_SURFACE: dict[str, str] = {
    # P47-SURFACE-SETTINGS: the assistant opens/operates surfaces and
    # its own settings/model itself.
    "open_surface": "core",
    "list_surface_actions": "core",
    "get_setting": "settings",
    "set_setting": "settings",
    "switch_model": "settings.models",
    "what_needs_me": "core",  # P47-TELLING (merged)
    # P48-UNDO: the persistent undo journal, chat-wide.
    "list_undoable": "core",
    "undo_action": "core",
    "queue_for_night": "work.night",  # P49-NIGHT surface
    "night_report": "work.night",  # P49-NIGHT surface
    # P50-JARVIS: night queue management + telling preferences.
    "list_night_queue": "work.night",
    "cancel_night_item": "work.night",
    "get_telling_preferences": "core",
    "set_telling_preferences": "core",
    # Core chat helpers
    "web_search": "knowledge.research",
    "extract_web_page": "knowledge.files",
    "calculate_arithmetic": "core",
    "create_bar_chart": "create.data",
    "create_line_chart": "create.data",
    "ask_user": "core",
    "wait_timer": "core",
    "diary_write": "work.agents",
    "run_programmatic_tools": "core",
    "everyday_tool": "core",
    "search_chats": "chat",
    # Code / files
    "read_file": "work.code",
    "list_files": "work.code",
    "write_file": "work.code",
    "edit_file": "work.code",
    "run_bash": "work.code",
    "execute_code": "work.code",
    "code_map": "work.code",
    "git_status": "work.code",
    "git_diff": "work.code",
    "git_log": "work.code",
    "git_commit": "work.code",
    # Create
    "create_artifact": "create.documents",
    "get_artifact": "work.artifacts",
    "update_artifact": "create.documents",
    "delete_artifact": "work.artifacts",
    "list_artifacts": "work.artifacts",
    "publish_artifact": "work.artifacts",
    "create_note": "create.documents",
    "update_note": "create.documents",
    "delete_note": "create.documents",
    "list_notes": "create.documents",
    "generate_image": "create.image",
    "edit_photo": "create.image",
    "render_motion_scene": "create.media",
    "speak_text": "create.voice",
    # Life / work
    "calendar_list_events": "work.calendar",
    "calendar_create_event": "work.calendar",
    "calendar_update_event": "work.calendar",
    "calendar_delete_event": "work.calendar",
    "email_list_messages": "work.email",
    "email_read_message": "work.email",
    "email_create_draft": "work.email",
    "create_task": "home",
    "update_task_status": "home",
    "create_goal": "home",
    "list_goals_tasks": "home",
    "add_life_entry": "home",
    "list_life_entries": "home",
    "delete_life_entry": "home",
    "create_project": "knowledge.projects",
    "list_projects": "knowledge.projects",
    # Automation / memory / knowledge
    "create_automation": "work.automations",
    "list_automations": "work.automations",
    "set_automation_enabled": "work.automations",
    "delete_automation": "work.automations",
    # P51-JARVIS automation depth + extensions status.
    "update_automation": "work.automations",
    "run_automation_now": "work.automations",
    "list_automation_runs": "work.automations",
    "list_extensions": "library.extensions",
    # P47-WORKFLOW-AGENT (merged): workflow graph tools.
    "get_workflow": "work.workflows",
    "create_workflow": "work.workflows",
    "update_workflow": "work.workflows",
    "set_workflow_enabled": "work.workflows",
    "delete_workflow": "work.workflows",
    "run_workflow": "work.workflows",
    "test_workflow_node": "work.workflows",
    "memory_recall": "knowledge",
    "memory_save": "knowledge",
    "knowledge_search": "knowledge.files",
    # Status / eval
    "budget_status": "settings",
    "list_models_status": "settings.models",
    "list_connectors_status": "library.mcp",
    "list_agents_skills": "work.agents",
    # P48-DELEGATE: delegation operates Agents; its run record
    # lives in Activity.
    "list_agents": "work.agents",
    "delegate_to_agent": "work.agents",
    "get_delegation": "work.activity",
    "cancel_delegation": "work.activity",
    "list_eval_tasks": "work.devqa",
    "create_eval_task": "work.devqa",
    # RAA-F: safe full computer controller (born off, handler floors).
    "computer_screen": "settings.computer",
    "computer_screenshot": "settings.computer",
    "computer_move": "settings.computer",
    "computer_click": "settings.computer",
    "computer_scroll": "settings.computer",
    "computer_drag": "settings.computer",
    "computer_type": "settings.computer",
    "computer_keys": "settings.computer",
    "computer_open_app": "settings.computer",
    "computer_focus_window": "settings.computer",
    "computer_stop": "settings.computer",
}


#: P51B104-A (REQ-C recheck): tools whose primary surface is
#: elsewhere but which also operate this surface's core object.
#: create_artifact/update_artifact are filed under Documents, yet
#: they create/update diagram, design, poster and spec artifacts —
#: without this row list_surface_actions("create.poster") said []
#: and a compound "open poster tab and create…" prompt was offered
#: open_surface with no create tool (the REQ-C §2.2 loss).
#: list_agents_skills likewise is the Skills surface's only tool.
#: Surfaces with genuinely no operate tool (create.studio,
#: work.security, library.templates, library.reference) stay []
#: honestly — no row is invented for them.
SECONDARY_SURFACE_ACTIONS: dict[str, tuple[str, ...]] = {
    "create.diagrams": ("create_artifact", "update_artifact"),
    "create.design": ("create_artifact", "update_artifact"),
    "create.poster": ("create_artifact", "update_artifact"),
    "work.engineering": ("create_artifact", "update_artifact"),
    "library.skills": ("list_agents_skills",),
}


def surface_actions(surface_id: str) -> list[str]:
    """Tool names that operate one surface, in manifest order."""
    primary = [name for name, sid in TOOL_SURFACE.items()
               if sid == surface_id]
    return primary + [name for name in
                      SECONDARY_SURFACE_ACTIONS.get(surface_id, ())
                      if name not in primary]


def manifest() -> dict[str, Any]:
    """The whole manifest as plain data (for list_surface_actions)."""
    return {
        "surfaces": [
            {"id": sid, "title": info["title"], "dest": info["dest"],
             "aliases": list(info["aliases"]),
             "actions": surface_actions(sid)}
            for sid, info in SURFACES.items()
        ],
        "core_actions": surface_actions("core"),
    }


# ---------------------------------------------------------------------------
# Mode exclusions — registered tools each mode does NOT offer, pinned
# by the drift test against the real lists. Reasons are classes, in
# plain words, so the loss is a decision on record, not an accident.
# ---------------------------------------------------------------------------

#: Normal chat offers every enabled registered tool (capability
#: filtering narrows per prompt; that is relevance, recorded in
#: capability_orchestration, not a mode loss).
MODE_EXCLUSIONS: dict[str, dict[str, str]] = {
    # Agent mode (CHAT_AGENT_TOOLS): no shell/git (code-only),
    # no image generation, no charts/calculator/programmatic runner.
    # RY-F: write_file/edit_file ARE offered (ask-tier + undo).
    # P47: open/settings/model tools ARE offered — the assistant can
    # open and operate surfaces in agent mode too.
    "agent": {
        "run_bash": "agent mode does not run shell commands",
        "git_status": "agent mode has no git tools",
        "git_diff": "agent mode has no git tools",
        "git_log": "agent mode has no git tools",
        "git_commit": "agent mode has no git tools",
        "generate_image": "image generation is chat-only today",
        "create_bar_chart": "charts are chat-only today",
        "create_line_chart": "charts are chat-only today",
        "calculate_arithmetic": "calculator is chat-only today (voice = chat)",
        "run_programmatic_tools": "programmatic runner is chat-only",
    },
    # Code mode (CODE_AGENT_TOOLS): a coding subset by design; every
    # other surface is absent. Recorded whole so the size of the
    # narrowing is visible, not discovered by a failed prompt.
    "code": {},  # filled below from TOOL_SURFACE minus the code set
    # Voice conversation (P47-VOICE merged): a spoken turn runs the
    # SAME chat pipeline — full chat registry, no voice-only loss.
    # The /voice/ask direct-tool path is a small read-only utility
    # (web search + calculator, no model), NOT the voice
    # conversation; it is labelled as such in voice/session.py.
    "voice": {},
}

#: /voice/ask utility pair — not a mode, never the conversation.
DIRECT_ASK_TOOLS = frozenset({"web_search", "calculate_arithmetic"})

_CODE_MODE_TOOLS = frozenset({
    "list_files", "read_file", "write_file", "edit_file", "run_bash",
    "execute_code", "web_search", "code_map", "git_status", "git_diff",
    "git_log", "git_commit", "ask_user", "wait_timer",
})

MODE_EXCLUSIONS["code"] = {
    name: "code mode offers the coding subset only"
    for name in TOOL_SURFACE if name not in _CODE_MODE_TOOLS
}

# ---------------------------------------------------------------------------
# Settings the assistant may operate (REQ-C §5/§8).
#
# SAFE: appearance/composer/chat behaviour — runs live, undo restores
# the previous value. SENSITIVE: network reach, privacy, spend or
# approval-weakening — the chat approval gate asks first. Everything
# else (prompts, custom CSS, routing rules, aliases, identity text,
# engine URLs, language — held by owner instruction) is refused with
# a plain reason. No key here can hold a secret; API keys are not
# settings and have no tool at all.
# ---------------------------------------------------------------------------

SAFE_SETTINGS = frozenset({
    # Appearance
    "theme", "density", "tabBarStyle", "tabBarOpacity",
    "sidebarBorder", "accentColor", "fontFamily", "fontSize",
    "codeTheme", "reduceMotion", "uiScale", "lineHeight",
    "cornerStyle", "letterSpacing", "messageSpacing",
    "chatBackground", "chatBackgroundOpacity", "chatBackgroundBlur",
    "backgroundScope", "welcomeArt", "welcomeGreeting",
    "welcomeShloka", "sidebarWidth", "sidebarStartsOpen", "sidebarHover",
    "accessibilityMode", "colourVision", "hapticFeedback",
    # Composer
    "composerSendKey", "composerSize", "composerTransparency",
    "composerTint", "composerDensity", "composerRadius",
    "composerShowAttach", "composerShowSources", "composerShowMode",
    "composerShowTools", "composerShowTune",
    "composerShowBackground", "composerShowTemporary",
    "composerShowActivity", "composerShowTokenCounter",
    # Chat behaviour / reading
    "defaultMode", "showThinking", "outputStyle", "noSlop",
    "adhdFriendly", "formality", "expertise", "landingMode",
    "chatBubble", "assistantBubble", "widescreenMode",
    "fadeStreamingText", "chatHoverPreviews", "collapseCodeBlocks",
    "autoCopyResponse", "displayChatTitleInTab", "displayUsername",
    "renderUserMarkdown", "renderAssistantMarkdown",
    "autoScrollResponses", "keepFollowUpPrompts",
    "insertFollowUpToInput", "temporaryChatByDefault",
    "chatDirection", "titleAutoGeneration", "tagsAutoGeneration",
    "followUpAutoGeneration", "promptAutocomplete",
    "pasteLargeTextAsFile", "floatingQuickActions",
    "showMessageTimes", "showMessageAvatars", "codeLinesWrap",
    "chatColumnWidth", "inspectorWidth", "copyFormattedText",
    # Panels / surfaces
    "artifactOpenMode", "panelSide", "panelWidth",
    "calendarDefaultView", "filesDefaultSort", "designPreviewWidth",
    "analyticsDefaultRange",
    # Voice playback / notices
    "voiceAutoSpeak", "voiceSpeed", "voiceAutoSend",
    "browserVoiceOutput", "notifyOnDone", "notificationSound",
    "whatsNewOnLogin", "updateToasts",
    # Image handling (local, no spend)
    "imageCompression", "imageMaxWidth",
})

SENSITIVE_SETTINGS = frozenset({
    # Network reach — turning these on exposes Sangam beyond this PC.
    "LAN_ENABLED", "LAN_ALLOW_HTTP", "LAN_REQUIRE_TLS",
    # Privacy / location / tracking
    "geolocationEnabled", "analyticsOptIn",
    "memoryAutoExtract", "memoryReviewBeforeUse",
    "newChatUsesSavedMemory", "webSearchEnabled",
    "browserVoiceInput",
    # Approval / agent power — never weakened silently.
    "requireApproval", "agentMaxSteps",
    # Spend-shaped defaults
    "routingCostCapUsd", "defaultMaxTokens",
    # Indexing the user's mail/files
    "filesFastSearch", "emailFastSearch",
})

#: Readable by the assistant: safe + sensitive (owner-scoped). Keys
#: outside both lists are not readable either — the assistant does
#: not browse prompts, identity text or engine URLs by prompt.
READABLE_SETTINGS = SAFE_SETTINGS | SENSITIVE_SETTINGS

#: Plain words -> setting key, for people (and weak models) who say
#: "make the text bigger" instead of naming fontSize.
SETTING_ALIASES: dict[str, str] = {
    "text size": "fontSize", "font size": "fontSize",
    "bigger text": "fontSize", "smaller text": "fontSize",
    "dark mode": "theme", "light mode": "theme",
    "appearance": "theme", "colour scheme": "theme",
    "color scheme": "theme",
    "accent": "accentColor", "accent colour": "accentColor",
    "accent color": "accentColor",
    "background": "chatBackground",
    "background opacity": "chatBackgroundOpacity",
    "reduce motion": "reduceMotion", "animations": "reduceMotion",
    "colour vision": "colourVision", "color vision": "colourVision",
    "colour blind": "colourVision", "color blind": "colourVision",
    "colourblind": "colourVision", "colorblind": "colourVision",
    "thinking display": "showThinking", "show thinking": "showThinking",
    "reply style": "outputStyle", "output style": "outputStyle",
    "lan": "LAN_ENABLED", "phone pairing": "LAN_ENABLED",
    "local network": "LAN_ENABLED",
    "voice speed": "voiceSpeed", "speaking speed": "voiceSpeed",
    "read replies aloud": "voiceAutoSpeak",
    "speak replies": "voiceAutoSpeak",
    "density": "density", "spacing": "messageSpacing",
    "tab bar": "tabBarStyle",
    "default mode": "defaultMode",
    "panel side": "panelSide", "artifact panel": "artifactOpenMode",
}


def resolve_setting_key(raw: str) -> str | None:
    """Canonical setting key for a key or plain alias, else None."""
    if not isinstance(raw, str):
        return None
    key = raw.strip()
    if key in READABLE_SETTINGS:
        return key
    lowered = key.lower().replace("_", " ").replace("-", " ")
    lowered = re.sub(r"\s+", " ", lowered).strip()
    if lowered in SETTING_ALIASES:
        return SETTING_ALIASES[lowered]
    # camelCase spoken as words: "font size" handled above; also
    # accept the key with different case ("FontSize", "fontsize").
    squashed = lowered.replace(" ", "")
    for known in READABLE_SETTINGS:
        # FIX5-JARVIS: "lan_enabled"/"LAN enabled" missed
        # LAN_ENABLED (underscores kept on the known side only).
        if known.lower().replace("_", "") == squashed:
            return known
    return None


def setting_is_sensitive(key: str) -> bool:
    return key in SENSITIVE_SETTINGS


# ---------------------------------------------------------------------------
# Deterministic "open X" routing (REQ-C §7: obvious intents must work
# even with a weak or no model). Pure-open intents are consumed by the
# frontend before any model call; compound intents ("open image tab
# and create a cat") open visibly first, then the model does the rest.
# The frontend mirror implements the same grammar; drift-tested.
# ---------------------------------------------------------------------------

_ALIAS_TO_SURFACE: dict[str, str] = {}
for _sid, _info in SURFACES.items():
    _ALIAS_TO_SURFACE[_sid] = _sid
    for _alias in _info["aliases"]:
        # First surface wins an alias; ids themselves always resolve.
        _ALIAS_TO_SURFACE.setdefault(_alias, _sid)

# FIX5-JARVIS: "show me the calendar" / "open up image" — the
# two most natural phrasings — fell through to the model.
_OPEN_VERBS = (r"(?:open(?:\s+up)?|show(?:\s+me)?|go to|"
               r"take me to|launch|bring up|switch to)")
_OPEN_RE = re.compile(
    r"^\s*(?:please\s+)?(?:sangam[,\s]+)?" + _OPEN_VERBS +
    r"\s+(?:the\s+|my\s+)?(?P<what>[a-z][a-z .&-]*?)"
    r"(?:\s+(?:tab|page|section|surface|screen))?\s*"
    r"(?P<rest>(?:and|then|,)\s+.+)?(?:\s+please)?[.!]?\s*$",
    re.IGNORECASE,
)


def resolve_surface(raw: str) -> str | None:
    """Surface id for an id or plain alias, else None."""
    if not isinstance(raw, str):
        return None
    key = re.sub(r"\s+", " ", raw.strip().lower().replace("_", " "))
    # FIX7-JARVIS: an exact alias wins before the suffix strip —
    # "start page" is home's alias, and stripping "page" first
    # left "start", which resolves nowhere.
    if key in _ALIAS_TO_SURFACE:
        return _ALIAS_TO_SURFACE[key]
    key = re.sub(r"\s+(tab|page|section|surface|screen)$", "", key)
    if raw.strip() in SURFACES:
        return raw.strip()
    # FIX4-JARVIS: weak models write create_image / work_night for
    # the dotted surface ids.
    dotted = re.sub(r"\s+(tab|page|section|surface|screen)$", "",
                    raw.strip().lower()).replace("_", ".")
    dotted = re.sub(r"\s+", ".", dotted)
    if dotted in SURFACES:
        return dotted
    return _ALIAS_TO_SURFACE.get(key)


# FIX8-CHAT: people say 'can you open…?', 'hey Sangam, open…',
# 'Sangam, please open…' — the deterministic floor must hear the
# natural spoken forms, not only the bare imperative.
_OPEN_PREFIX_RE = re.compile(
    r"^\s*(?:please\s+)?(?:hey\s+)?(?:sangam[,!\s]+)?(?:please\s+)?"
    r"(?:(?:can|could|will|would)\s+you\s+(?:please\s+)?)?"
    + _OPEN_VERBS +
    r"\s+(?:the\s+|my\s+)?(?P<rest>.+?)\s*$",
    re.IGNORECASE,
)


def _open_candidates() -> list[tuple[str, str]]:
    """(spoken form, surface id), longest first."""
    forms: dict[str, str] = {}
    for sid, info in SURFACES.items():
        for form in (sid, sid.replace(".", " "), sid.replace(".", "_"),
                     info["title"].lower(), *info["aliases"]):
            forms.setdefault(form.lower(), sid)
    return sorted(forms.items(), key=lambda item: -len(item[0]))


_OPEN_CANDIDATES = _open_candidates()


def parse_open_intent(text: str) -> dict[str, Any] | None:
    """Parse a deterministic open intent.

    Returns ``{"surface_id", "pure", "rest"}`` — ``pure`` when opening
    is the whole request (no model needed), otherwise ``rest`` is the
    remaining instruction for the model. None when the text is not an
    open intent for a known surface (never guess a destination).

    FIX7-JARVIS: the longest known alias wins. The old lazy regex
    split aliases that contain "and" ("video and audio",
    "quality and checks") into a surface plus a model "rest", so a
    pure open spent a model call on the word "audio".
    """
    if not isinstance(text, str) or len(text) > 500:
        return None
    match = _OPEN_PREFIX_RE.match(text.strip())
    if not match:
        return None
    remainder = match.group("rest").strip().rstrip(".!?").strip()
    lowered = remainder.lower()
    for form, surface_id in _OPEN_CANDIDATES:
        if not lowered.startswith(form):
            continue
        tail = remainder[len(form):]
        if tail and not tail[0].isspace() and tail[0] != ",":
            continue
        tail = tail.strip()
        # Optional "tab/page/…" suffix after the surface name.
        tail = re.sub(r"^(?:tab|page|section|surface|screen)\b\s*",
                      "", tail, flags=re.IGNORECASE).strip()
        if not tail or tail.lower() in (
                "please", "now", "please now", "now please"):
            return {"surface_id": surface_id, "pure": True, "rest": ""}
        rest_match = re.match(r"^(?:and|then|&|,)\s+(.+)$", tail,
                              flags=re.IGNORECASE | re.DOTALL)
        if not rest_match:
            continue
        rest = rest_match.group(1).strip()
        # "and then create…" — both joiners go, not just the first.
        rest = re.sub(r"^(?:and|then)\s+", "", rest,
                      flags=re.IGNORECASE).strip(" .!")
        if rest.lower().endswith(" please"):
            rest = rest[:-len(" please")].strip(" .!")
        if rest:
            return {"surface_id": surface_id, "pure": False,
                    "rest": rest}
        return {"surface_id": surface_id, "pure": True, "rest": ""}
    return None
