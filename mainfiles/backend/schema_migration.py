"""Versioned migration utilities for Sangam import/export schemas (SG-0169).

Two schemas, two utilities, both pure (no DB, no I/O):

- Project snapshots: version 1 (project + conversations) and version 2
  (adds documents/notes/files/webpages/plan). ``migrate_project_snapshot``
  moves a v1 snapshot to v2; v2 passes through after a structural check.
  A missing version or an unknown version raises ``ValueError`` — never
  guess forward. Deep validation stays at the import boundary
  (``POST /projects/import`` via ``_IMPORT_SCHEMA``); migration is a
  shape upgrade, so a structurally sound but semantically bad snapshot
  still fails at import with 422.
- User settings: blobs written before this batch carry no version marker
  and are version 0; version 1 is the current schema
  (``mainfiles/frontend/js/shared/settings_schema.js``). ``migrate_settings``
  drops keys not in the current schema and resets values that fail schema
  validation to the schema default, then stamps ``settingsVersion: 1``.
  An unknown future version raises ``ValueError``.

The settings table below mirrors ``settings_schema.js`` (the frontend is
the source of truth for keys/defaults). A drift test
(``tests/test_export_import_cluster.py::test_settings_table_matches_schema_js``)
parses the JS file and asserts the table matches it key-for-key, so a
setting added in JS fails loudly until the table is updated instead of
silently diverging. The migration module does not parse JS at runtime —
the backend must not depend on frontend file layout at import time.
"""

from __future__ import annotations

import json
import re

# ---------------------------------------------------------------- settings

CURRENT_SETTINGS_VERSION = 1
SETTINGS_VERSION_KEY = "settingsVersion"

# key -> {"type", "default", "options" (select/multiselect), "min"/"max" (number)}
# Mirrors SETTINGS_SCHEMA in mainfiles/frontend/js/shared/settings_schema.js.
SETTINGS_TABLE: dict[str, dict] = {
    "language": {"type": "select", "default": "en", "options": ['en', 'hi', 'bn', 'ta', 'te', 'mr', 'gu', 'kn', 'ml', 'pa', 'or', 'as', 'ur', 'sa', 'ne', 'sd', 'kok', 'mai', 'doi', 'sat', 'ks', 'mni', 'brx', 'ar', 'es']},
    "replyLanguage": {"type": "select", "default": "auto", "options": ['auto', 'follow', 'en', 'hi', 'bn', 'ta', 'te', 'mr', 'gu', 'kn', 'ml', 'pa', 'or', 'as', 'ur', 'sa', 'ne', 'sd', 'kok', 'mai', 'doi', 'sat', 'ks', 'mni', 'brx', 'ar', 'es']},
    # SG-0175 (D-EXT-5/D-EXT-7): JSON-string settings whose *content* is
    # validated too (see validate_custom_shortcuts /
    # validate_custom_theme_tokens below, mirroring the frontend modules
    # shared/shortcuts.js and shared/theme_tokens.js). The drift test pins
    # only type/default here; the content rules live in the validators.
    "customShortcuts": {"type": "string", "default": "{}"},
    "customThemeTokens": {"type": "string", "default": "{}"},
    # FIN-2 (D-FIN-2-1): named saved themes, same JSON-string pattern —
    # content validated by validate_saved_themes below, mirroring
    # shared/saved_themes.js. The drift test pins the two sides.
    "savedThemes": {"type": "string", "default": '{"version":1,"themes":[]}'},
    # P3-46: saved per-surface tweak values, same JSON-string pattern —
    # content validated by validate_surface_tweaks below, mirroring
    # shared/tweaks.js. The drift test pins the two sides.
    "surfaceTweaks": {"type": "string", "default": "{}"},
    "theme": {"type": "select", "default": "mono",
              "options": ["mono", "light", "dark", "system", "contrast", "oled"]},
    "density": {"type": "select", "default": "comfortable",
                "options": ["comfortable", "compact", "roomy"]},
    # P38-TABBAR: see-through tab bar by default; solid/tint + strength
    # are the user's choice (mirrors settings_schema.js).
    "tabBarStyle": {"type": "select", "default": "transparent",
                    "options": ["transparent", "solid", "tint"]},
    "tabBarOpacity": {"type": "number", "default": 1, "min": 0, "max": 1},
    # P38-SIDEBAR-BORDER: sidebar/main-panel edge line strength.
    "sidebarBorder": {"type": "select", "default": "soft",
                      "options": ["soft", "hidden", "clear"]},
    "accentColor": {"type": "select", "default": "auto",
                    "options": ["auto", "amber", "blue", "teal", "leaf", "plum", "clay"]},
    "fontFamily": {"type": "select", "default": "default",
                   "options": ["default", "system", "serif"]},
    "fontSize": {"type": "number", "default": 14, "min": 11, "max": 20},
    "codeTheme": {"type": "select", "default": "auto",
                  "options": ["auto", "github", "github-dark"]},
    "reduceMotion": {"type": "boolean", "default": False},
    "composerSendKey": {"type": "select", "default": "auto",
                        "options": ["auto", "enter", "modifier"]},
    # P38-COMPOSER: message-box customization (mirrors settings_schema.js).
    "composerSize": {"type": "select", "default": "compact",
                     "options": ["compact", "comfortable", "roomy"]},
    "composerPlaceholder": {"type": "string", "default": ""},
    "composerTransparency": {"type": "select", "default": "soft",
                             "options": ["solid", "soft", "clear"]},
    "composerTint": {"type": "select", "default": "none",
                     "options": ["none", "warm", "accent"]},
    "composerDensity": {"type": "select", "default": "comfortable",
                        "options": ["compact", "comfortable", "roomy"]},
    "composerRadius": {"type": "select", "default": "soft",
                       "options": ["soft", "round", "square"]},
    "composerShowAttach": {"type": "boolean", "default": True},
    "composerShowSources": {"type": "boolean", "default": True},
    "composerShowMode": {"type": "boolean", "default": True},
    "composerShowTools": {"type": "boolean", "default": True},
    "composerShowTune": {"type": "boolean", "default": True},
    "composerShowBackground": {"type": "boolean", "default": True},
    "composerShowTemporary": {"type": "boolean", "default": True},
    "composerShowActivity": {"type": "boolean", "default": True},
    "composerShowTokenCounter": {"type": "boolean", "default": True},
    "defaultMode": {"type": "select", "default": "chat",
                    "options": ["chat", "think", "analyze", "research"]},
    "defaultTemperature": {"type": "number", "default": 0.7, "min": 0, "max": 2},
    "defaultMaxTokens": {"type": "select", "default": "auto",
                         "options": ["auto", "512", "1024", "2048", "4096", "8192"]},
    "routingRules": {"type": "string", "default": "[]"},
    "modelCombos": {"type": "string", "default": "[]"},
    "modelAliases": {"type": "string", "default": "{}"},
    # P7-4: gateway model aliases (JSON object string, edited in
    # Settings → Security → Your Sangam key, not as raw JSON).
    "gatewayAliases": {"type": "string", "default": "{}"},
    "routingCostCapUsd": {"type": "number", "default": 0, "min": 0, "max": 100},
    # P7-7 context efficiency: compression + exact response cache are
    # opt-in (off); prompt-cache affinity + context relay default on
    # (neither changes reply semantics).
    "contextCompression": {"type": "boolean", "default": False},
    "responseCache": {"type": "boolean", "default": False},
    "responseCacheTtlMinutes": {"type": "number", "default": 60, "min": 1, "max": 10080},
    "promptCacheAffinity": {"type": "boolean", "default": True},
    "contextRelay": {"type": "boolean", "default": True},
    "showThinking": {"type": "select", "default": "collapse",
                     "options": ["expand", "collapse", "hide"]},
    "agentMaxSteps": {"type": "number", "default": 8, "min": 1, "max": 15},
    "requireApproval": {"type": "multiselect", "default": ["write_file", "run_bash", "mcp_write"],
                        "options": ["write_file", "run_bash", "read_file", "mcp_write"]},
    # P3-68: typed-decision confidence threshold (default 0.90, 0.50–0.99).
    "decisionConfidenceThreshold": {"type": "number", "default": 0.9,
                                    "min": 0.5, "max": 0.99},
    "notifyOnDone": {"type": "boolean", "default": True},
    "memoryAutoExtract": {"type": "boolean", "default": True},
    "memoryReviewBeforeUse": {"type": "boolean", "default": True},
    "webSearchEnabled": {"type": "boolean", "default": True},
    "autoWebSearchEnabled": {"type": "boolean", "default": False},
    "webSearchMaxResults": {"type": "number", "default": 5, "min": 1, "max": 10},
    # P3-27: pixel RAG — read thin pages as screenshot tiles (off by default).
    "pixelRagEnabled": {"type": "boolean", "default": False},
    "voiceAutoSpeak": {"type": "boolean", "default": False},
    "voiceId": {"type": "string", "default": ""},
    "voiceSpeed": {"type": "number", "default": 1.0, "min": 0.5, "max": 2.0},
    # P3-9: local speech engine base URL (VoiceStudio local-API shape).
    "voiceEngineBaseUrl": {"type": "string", "default": ""},
    # P7-15: user-run graph server base URL (local hosts only).
    "graphServerBaseUrl": {"type": "string", "default": ""},
    "outputStyle": {"type": "select", "default": "normal",
                    "options": ["normal", "concise", "verbose", "formal",
                                "teacher", "adhd", "no-slop"]},
    "noSlop": {"type": "boolean", "default": False},
    "adhdFriendly": {"type": "boolean", "default": False},
    "formality": {"type": "select", "default": "neutral",
                  "options": ["casual", "neutral", "formal"]},
    "expertise": {"type": "select", "default": "general",
                  "options": ["beginner", "general", "expert"]},
    "newChatUsesSavedMemory": {"type": "boolean", "default": True},
    "analyticsOptIn": {"type": "boolean", "default": False},
    # P16-LEFTOVERS: files/email fast-search (FTS) Settings toggles;
    # env SANGAM_FILES_FTS / SANGAM_EMAIL_FTS wins when set.
    "filesFastSearch": {"type": "boolean", "default": False},
    "emailFastSearch": {"type": "boolean", "default": False},
    # P7-11b preferences completeness (64 keys, mirrors settings_schema.js).
    "uiScale": {"type": "number", "default": 1, "min": 0.9, "max": 1.5},
    "customFontFamily": {"type": "string", "default": ""},
    "monoFontFamily": {"type": "string", "default": ""},
    "chatBackground": {"type": "select", "default": "none", "options": ["none", "scene-lotus-dawn", "scene-diya", "scene-peacock-feather", "scene-temple-himalaya", "scene-ganga-ghat", "scene-banyan", "scene-marigold-bells", "scene-yamuna-flute", "scene-tulsi-sandhya", "scene-monsoon-courtyard", "scene-river-sunrise", "scene-moon-temple", "scene-rangoli-morning", "god-hanuman", "god-kali", "god-saraswati", "god-shri-ram", "god-vishnu", "god-shiv", "god-ganesh", "god-durga", "god-lakshmi", "gradient", "dots", "grid", "image"]},
    "chatBackgroundImage": {"type": "string", "default": ""},
    "chatBackgroundOpacity": {"type": "number", "default": 0.35, "min": 0, "max": 1},
    "chatBackgroundBlur": {"type": "number", "default": 0, "min": 0, "max": 24},
    "backgroundScope": {"type": "select", "default": "everywhere", "options": ["everywhere", "chat"]},
    "announcementBanner": {"type": "string", "default": ""},
    "announcementBannerType": {"type": "select", "default": "info", "options": ["info", "success", "warning"]},
    "accessibilityMode": {"type": "boolean", "default": False},
    # Defect 14: colour-vision palettes (mirrors settings_schema.js).
    "colourVision": {"type": "select", "default": "off",
                     "options": ["off", "deuteranopia", "protanopia",
                                 "tritanopia"]},
    "hapticFeedback": {"type": "boolean", "default": False},
    "copyFormattedText": {"type": "boolean", "default": False},
    "whatsNewOnLogin": {"type": "boolean", "default": True},
    "updateToasts": {"type": "boolean", "default": True},
    "displayName": {"type": "string", "default": ""},
    "profileBio": {"type": "string", "default": ""},
    "profileAvatar": {"type": "string", "default": ""},
    "accountSystemPrompt": {"type": "string", "default": ""},
    "defaultModel": {"type": "string", "default": ""},
    "pinnedModels": {"type": "string", "default": "[]"},
    "landingMode": {"type": "select", "default": "overview", "options": ["overview", "chat", "search"]},
    "chatBubble": {"type": "boolean", "default": False},
    "assistantBubble": {"type": "boolean", "default": True},
    "widescreenMode": {"type": "select", "default": "default", "options": ["narrow", "default", "wide", "full"]},
    "fadeStreamingText": {"type": "boolean", "default": False},
    "chatHoverPreviews": {"type": "boolean", "default": True},
    "collapseCodeBlocks": {"type": "boolean", "default": False},
    "autoCopyResponse": {"type": "boolean", "default": False},
    "displayChatTitleInTab": {"type": "boolean", "default": True},
    "displayUsername": {"type": "boolean", "default": False},
    "renderUserMarkdown": {"type": "boolean", "default": False},
    "renderAssistantMarkdown": {"type": "boolean", "default": True},
    "autoScrollResponses": {"type": "boolean", "default": True},
    "keepFollowUpPrompts": {"type": "boolean", "default": False},
    "insertFollowUpToInput": {"type": "boolean", "default": False},
    "temporaryChatByDefault": {"type": "boolean", "default": False},
    "chatDirection": {"type": "select", "default": "auto", "options": ["auto", "ltr", "rtl"]},
    "titleAutoGeneration": {"type": "boolean", "default": True},
    "tagsAutoGeneration": {"type": "boolean", "default": True},
    "followUpAutoGeneration": {"type": "boolean", "default": True},
    "promptAutocomplete": {"type": "boolean", "default": False},
    "systemModel": {"type": "string", "default": ""},
    "titleTagsPrompt": {"type": "string", "default": ""},
    "pasteLargeTextAsFile": {"type": "boolean", "default": True},
    "pasteLargeTextThreshold": {"type": "number", "default": 8000, "min": 1000, "max": 100000},
    "floatingQuickActions": {"type": "boolean", "default": True},
    "customQuickActions": {"type": "string", "default": "[]"},
    "defaultUploadMode": {"type": "select", "default": "relevant", "options": ["relevant", "full"]},
    "imageCompression": {"type": "boolean", "default": False},
    "imageMaxWidth": {"type": "number", "default": 1600, "min": 320, "max": 4096},
    "defaultTopP": {"type": "number", "default": 1, "min": 0, "max": 1},
    "defaultFrequencyPenalty": {"type": "number", "default": 0, "min": -2, "max": 2},
    "retrievalTopK": {"type": "number", "default": 5, "min": 1, "max": 50},
    "retrievalRerankerTopK": {"type": "number", "default": 3, "min": 1, "max": 50},
    "retrievalRelevanceThreshold": {"type": "number", "default": 0, "min": 0, "max": 1},
    "retrievalBm25Weight": {"type": "number", "default": 0.5, "min": 0, "max": 1},
    "retrievalFullTextThreshold": {"type": "number", "default": 2000, "min": 0, "max": 100000},
    "retrievalHybrid": {"type": "boolean", "default": True},
    "ragTemplate": {"type": "string", "default": ""},
    "chunkSize": {"type": "number", "default": 1200, "min": 200, "max": 8000},
    "chunkOverlap": {"type": "number", "default": 200, "min": 0, "max": 2000},
    "chunkMode": {"type": "select", "default": "paragraph", "options": ["paragraph", "sentence", "heading", "separator"]},
    "chunkSeparator": {"type": "string", "default": ""},
    "showInputSelections": {"type": "boolean", "default": True},
    "voiceAutoSend": {"type": "boolean", "default": False},
    "notificationSound": {"type": "boolean", "default": False},
    # P8-PREF-1 personalization (mirrors settings_schema.js).
    "userVariables": {"type": "string", "default": "{}"},
    "labelOverrides": {"type": "string", "default": "{}"},
    "folderDefaults": {"type": "string", "default": "{}"},
    "customCss": {"type": "string", "default": ""},
    "customCssEnabled": {"type": "boolean", "default": False},
    # P9-WELCOME: welcome greeting/artwork/shloka on/off (mirrors settings_schema.js).
    "welcomeGreeting": {"type": "boolean", "default": True},
    "welcomeArt": {"type": "select", "default": "motif", "options": ["chalk", "oil", "motif"]},
    # P38-ARTIFACT-PANEL: side panel beside chat (mirrors settings_schema.js).
    "artifactOpenMode": {"type": "select", "default": "beside", "options": ["beside", "tab"]},
    "panelSide": {"type": "select", "default": "right", "options": ["right", "left"]},
    "panelWidth": {"type": "number", "default": 50, "min": 30, "max": 70},
    "followUpPrompt": {"type": "string", "default": ""},
    "autocompletePrompt": {"type": "string", "default": ""},
    "webSearchProvider": {"type": "select", "default": "auto", "options": ["auto", "duckduckgo", "tavily", "brave", "searxng"]},
    "browserVoiceInput": {"type": "boolean", "default": True},
    "browserVoiceOutput": {"type": "boolean", "default": True},
    "geolocationEnabled": {"type": "boolean", "default": False},
    "homeLocation": {"type": "string", "default": ""},
    "defaultImageModel": {"type": "string", "default": ""},
    "LAN_ENABLED": {"type": "boolean", "default": False},
    "LAN_ALLOW_HTTP": {"type": "boolean", "default": False},
    # P7-2b: enforced by LanGateMiddleware (plain-HTTP LAN rejected).
    "LAN_REQUIRE_TLS": {"type": "boolean", "default": False},
    # P38-CUSTOMIZE: plain-language customization (mirrors settings_schema.js).
    "lineHeight": {"type": "select", "default": "comfortable",
                   "options": ["compact", "comfortable", "roomy", "extra"]},
    "cornerStyle": {"type": "select", "default": "soft",
                    "options": ["sharp", "soft", "round"]},
    "displayFontFamily": {"type": "string", "default": ""},
    "sidebarWidth": {"type": "number", "default": 280, "min": 220, "max": 420},
    "sidebarHover": {"type": "boolean", "default": True},
    "sidebarStartsOpen": {"type": "boolean", "default": True},
    "welcomeShloka": {"type": "boolean", "default": True},
    "showMessageTimes": {"type": "boolean", "default": False},
    "showMessageAvatars": {"type": "boolean", "default": False},
    # P39-UI32-CUSTOM: "+" menu choice/order + hidden features (JSON
    # lists of feature ids, content-validated below), letter spacing,
    # exact chat width (mirrors settings_schema.js).
    "pickerStartHere": {"type": "string", "default": '["create.documents","work.automations","work.email","work.calendar","create.image","knowledge.files"]'},
    "pickerHiddenFeatures": {"type": "string", "default": "[]"},
    "letterSpacing": {"type": "select", "default": "normal",
                      "options": ["normal", "wide", "wider"]},
    "chatColumnWidth": {"type": "number", "default": 0, "min": 0, "max": 1600},
    # P40-UI33: inspector/details panel width (mirrors settings_schema.js).
    "inspectorWidth": {"type": "number", "default": 300, "min": 240, "max": 560},
    # P41-UI34: space between messages (mirrors settings_schema.js).
    "messageSpacing": {"type": "select", "default": "comfortable",
                       "options": ["compact", "comfortable", "roomy"]},
    # P42-UI35: wrap long code lines (mirrors settings_schema.js).
    "codeLinesWrap": {"type": "boolean", "default": False},
    # P43-UI36: usage screen opening range (mirrors settings_schema.js).
    "analyticsDefaultRange": {"type": "select", "default": "14",
                              "options": ["7", "14", "30"]},
    # P44-UI37: calendar opening view (mirrors settings_schema.js).
    "calendarDefaultView": {"type": "select", "default": "month",
                            "options": ["month", "week", "agenda"]},
    # P45-UI38: files opening sort (mirrors settings_schema.js).
    "filesDefaultSort": {"type": "select", "default": "newest",
                         "options": ["newest", "oldest", "name", "name_desc",
                                     "largest", "smallest"]},
    # P46-UI39: design preview opening width (mirrors settings_schema.js).
    "designPreviewWidth": {"type": "select", "default": "fit",
                           "options": ["fit", "390", "768", "1280"]},
    # P48-UI41: Home recent-chat count (mirrors settings_schema.js).
    "homeRecentChats": {"type": "select", "default": "3",
                        "options": ["3", "5", "8"]},
    # P47-UI40: message action rows (mirrors settings_schema.js).
    "messageActionsVisibility": {"type": "select", "default": "latest",
                                 "options": ["latest", "always", "hover"]},
    # P49-UI42: copy message format (mirrors settings_schema.js).
    "copyMessageFormat": {"type": "select", "default": "markdown",
                          "options": ["markdown", "plain"]},
    # P50-UI43: message action labels (mirrors settings_schema.js).
    "messageActionLabels": {"type": "select", "default": "icons",
                            "options": ["words", "icons"]},
    # P51-UI44: quote style (mirrors settings_schema.js).
    "quoteStyle": {"type": "select", "default": "quote",
                   "options": ["quote", "plain"]},
}


def _is_number(value) -> bool:
    # bool is an int subclass in Python; a boolean is never a valid number.
    return isinstance(value, (int, float)) and not isinstance(value, bool)


# ------------------------------------------------- SG-0175 content validators
# Mirrors shared/shortcuts.js (customShortcuts) and shared/theme_tokens.js
# (customThemeTokens). Both settings are stored as JSON strings; the plain
# "string" type check would accept any text, so these validators check the
# parsed content. Keep the rules in sync with the frontend modules.

_SHORTCUT_ACTION_IDS = frozenset({
    "new-chat", "open-palette", "search-content", "open-settings",
    "switch-model", "copy-last", "regenerate", "toggle-theme",
    "toggle-web-search", "shortcuts-help", "focus-composer",
    "toggle-format-bar", "edit-last-prompt", "export-chat", "side-chat",
    # P8-AGENT-2 breadth (35 actions; mirrors shared/shortcuts.js).
    "tab-1", "tab-2", "tab-3", "tab-4", "tab-5", "next-tab", "prev-tab",
    "close-tab", "open-agents", "open-skills", "open-library",
    "open-knowledge", "open-code", "open-home", "focus-search",
    "stop-generation", "attach-file", "voice-input", "scroll-top",
    "scroll-bottom",
})
_SHORTCUT_MODIFIERS = ("ctrl", "alt", "shift")  # canonical order; meta is an alias for ctrl
_RESERVED_BINDINGS = frozenset({
    "ctrl+w", "ctrl+t", "ctrl+n", "ctrl+q",
    "ctrl+shift+w", "ctrl+shift+n",
})
_FKEY_RE = re.compile(r"^f([1-9]|1[0-2])$")

# FIN-1 (D-FIN-1-1) grouped set, 41 tokens; P38-CUSTOMIZE adds 8 visible
# surfaces (input/bubble/composer/glass/focus/scrollbar/danger pair) — 49;
# FIX11-UI adds --border-control (field boundary) — 50. Must match
# shared/theme_tokens.js THEME_TOKENS key-for-key (kind-for-kind); the
# drift test pins it. Syntax palette (--hljs-*) stays preset-linked
# (D-FIN-2); type/spacing/layout tokens stay internal (D-P0X-3).
_THEME_TOKENS = {
    # Accent
    "--accent": "color", "--accent-soft": "color", "--on-accent": "color",
    # Surfaces
    "--bg-base": "color", "--bg-surface": "color", "--bg-elevated": "color",
    "--bg-elevated-2": "color", "--bg-elevated-3": "color",
    "--bg-hover": "color", "--bg-active": "color",
    "--input-bg": "color", "--user-bubble": "color",
    "--composer-bg": "color", "--glass-bg": "color",
    # Text
    "--text-primary": "color", "--text-secondary": "color",
    "--text-tertiary": "color", "--text-disabled": "color",
    # Borders
    "--border": "color", "--border-strong": "color", "--border-soft": "color",
    "--border-control": "color",
    "--focus-ring": "color", "--scrollbar": "color",
    # Semantic
    "--success": "color", "--success-soft": "color",
    "--warning": "color", "--warning-soft": "color",
    "--danger": "color", "--danger-soft": "color",
    "--danger-strong": "color", "--on-danger": "color",
    "--info": "color", "--info-soft": "color",
    "--reasoning": "color", "--reasoning-soft": "color",
    # Code chrome
    "--code-block-bg": "color", "--code-block-border-hover": "color",
    "--code-block-header-bg": "color", "--code-block-header-border": "color",
    "--code-block-btn-hover-bg": "color",
    # Corner radius
    "--radius-xs": "length", "--radius-sm": "length", "--radius-md": "length",
    "--radius-lg": "length", "--radius-xl": "length",
    "--radius-4": "length", "--radius-10": "length", "--radius-12": "length",
    "--radius-pill": "length",
}
_HEX_COLOR_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
_RGB_COLOR_RE = re.compile(
    r"^rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*"
    r"(?:,\s*(0|1|0?\.\d+)\s*)?\)$")
_HSL_COLOR_RE = re.compile(
    r"^hsla?\(\s*(\d{1,3})\s*,\s*(\d{1,3})%\s*,\s*(\d{1,3})%\s*"
    r"(?:,\s*(0|1|0?\.\d+)\s*)?\)$")
_LENGTH_RE = re.compile(r"^(\d+(?:\.\d+)?)(px|rem)$")


def _normalize_binding(value) -> str | None:
    """Canonical binding string, or None when invalid (see shortcuts.js)."""
    if not isinstance(value, str):
        return None
    parts = [p for p in value.strip().lower().split("+") if p != ""]
    if not parts:
        return None
    key = parts[-1]
    modifiers = ["ctrl" if m == "meta" else m for m in parts[:-1]]
    if len(set(modifiers)) != len(modifiers) or len(modifiers) > 3:
        return None
    if any(m not in _SHORTCUT_MODIFIERS for m in modifiers):
        return None
    is_single_char = len(key) == 1 and not key.isspace()
    is_fkey = _FKEY_RE.match(key) is not None
    if not is_single_char and not is_fkey:
        return None
    if not modifiers and key != "/" and not is_fkey:
        return None
    ordered = "+".join(sorted(modifiers, key=_SHORTCUT_MODIFIERS.index))
    return f"{ordered}+{key}" if ordered else key


def validate_custom_shortcuts(value) -> bool:
    """True when ``value`` is a valid customShortcuts JSON string."""
    if not isinstance(value, str):
        return False
    try:
        parsed = json.loads(value)
    except (ValueError, TypeError):
        return False
    if not isinstance(parsed, dict):
        return False
    seen: set[str] = set()
    for action_id, binding in parsed.items():
        if action_id not in _SHORTCUT_ACTION_IDS:
            return False
        normalized = _normalize_binding(binding)
        if normalized is None or normalized in _RESERVED_BINDINGS:
            return False
        if normalized in seen:
            return False
        seen.add(normalized)
    return True


def _is_valid_color(value) -> bool:
    if not isinstance(value, str):
        return False
    text = value.strip()
    if _HEX_COLOR_RE.match(text):
        return True
    match = _RGB_COLOR_RE.match(text)
    if match:
        is_rgba = text.lower().startswith("rgba")
        if not is_rgba and match.group(4) is not None:
            return False
        return all(int(match.group(i)) <= 255 for i in (1, 2, 3))
    match = _HSL_COLOR_RE.match(text)
    if match:
        is_hsla = text.lower().startswith("hsla")
        if not is_hsla and match.group(4) is not None:
            return False
        return (int(match.group(1)) <= 360 and int(match.group(2)) <= 100
                and int(match.group(3)) <= 100)
    return False


def _is_valid_length(value) -> bool:
    if not isinstance(value, str):
        return False
    match = _LENGTH_RE.match(value.strip())
    if not match:
        return False
    amount = float(match.group(1))
    px = amount * 16 if match.group(2) == "rem" else amount
    # D-FIN-1-6: 0-999 px (was 0-64) — --radius-pill's own value is 999px.
    return 0 <= px <= 999


def validate_custom_theme_tokens(value) -> bool:
    """True when ``value`` is a valid customThemeTokens JSON string."""
    if not isinstance(value, str):
        return False
    try:
        parsed = json.loads(value)
    except (ValueError, TypeError):
        return False
    if not isinstance(parsed, dict):
        return False
    for name, token_value in parsed.items():
        kind = _THEME_TOKENS.get(name)
        if kind is None:
            return False
        if kind == "color":
            if not _is_valid_color(token_value):
                return False
        elif not _is_valid_length(token_value):
            return False
    return True


_SAVED_THEME_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_SAVED_THEME_MODES = ("mono", "dark", "light", "system", "contrast", "oled")
# FIN-3 (D-FIN-3-4): the optional accent preset captured in a saved theme.
_SAVED_THEME_ACCENTS = ("auto", "amber", "blue", "teal", "leaf", "plum", "clay")
# P39-UI32-CUSTOM: the optional tab-bar look captured in a saved theme
# (P38-TABBAR leftover), mirroring shared/saved_themes.js.
_SAVED_THEME_TAB_BAR_STYLES = ("transparent", "solid", "tint")


def _is_valid_tab_bar(value) -> bool:
    """True when a saved theme's optional tabBar field is well-formed:
    exactly {style, opacity}, a known style, opacity a number 0-1."""
    return (
        isinstance(value, dict)
        and set(value) == {"style", "opacity"}
        and value["style"] in _SAVED_THEME_TAB_BAR_STYLES
        and _is_number(value["opacity"])
        and 0 <= value["opacity"] <= 1
    )


# FIX46-L: optional whole-look capture in a saved theme — mirrors
# shared/saved_themes.js::checkLook (allowlisted design choices only).
_LOOK_OPTIONS = {
    "density": ("compact", "comfortable", "roomy"),
    "cornerStyle": ("sharp", "soft", "round"),
    "fontFamily": ("default", "system", "serif"),
    "lineHeight": ("compact", "comfortable", "roomy", "extra"),
    "letterSpacing": ("normal", "wide", "wider"),
    "composerSize": ("compact", "comfortable", "roomy"),
    "composerRadius": ("soft", "round", "square"),
    "composerTransparency": ("solid", "soft", "clear"),
    "composerDensity": ("compact", "comfortable", "roomy"),
    "sidebarBorder": ("soft", "hidden", "clear"),
    "panelSide": ("right", "left"),
    "artifactOpenMode": ("beside", "tab"),
    "messageSpacing": ("compact", "comfortable", "roomy"),
    "widescreenMode": ("narrow", "default", "wide", "full"),
    # P51-D mirror of saved_themes.js whole-look widening.
    "composerTint": ("none", "warm", "accent"),
    "backgroundScope": ("everywhere", "chat"),
    "codeTheme": ("auto", "github", "github-dark"),
    "messageActionsVisibility": ("latest", "always", "hover"),
    "messageActionLabels": ("words", "icons"),
    "chatBackground": ("none", "scene-lotus-dawn", "scene-diya",
        "scene-peacock-feather", "scene-temple-himalaya", "scene-ganga-ghat",
        "scene-banyan", "scene-marigold-bells", "scene-yamuna-flute",
        "scene-tulsi-sandhya", "scene-monsoon-courtyard", "scene-river-sunrise", "scene-moon-temple", "scene-rangoli-morning", "god-hanuman", "god-kali", "god-saraswati",
        "god-shri-ram", "god-vishnu", "god-shiv", "god-ganesh", "god-durga",
        "god-lakshmi", "gradient", "dots", "grid", "image"),
    # P51B2-D mirror: message/welcome look.
    "welcomeArt": ("chalk", "oil", "motif"),
    # P51B5-D mirror: Home layout count.
    "homeRecentChats": ("3", "5", "8"),
    # P51B6-C mirror: quote-in-draft style.
    "quoteStyle": ("quote", "plain"),
    # P51B11-C mirror: message text direction.
    "chatDirection": ("auto", "ltr", "rtl"),
    # P51B18-C mirror: banner colour is part of the look.
    "announcementBannerType": ("info", "success", "warning"),
}
_LOOK_NUMBER_RANGES = {
    "fontSize": (11, 20), "uiScale": (0.9, 1.5), "sidebarWidth": (220, 420),
    "panelWidth": (30, 70), "chatBackgroundOpacity": (0, 1),
    "inspectorWidth": (240, 560), "chatColumnWidth": (0, 1600),
    "chatBackgroundBlur": (0, 24),
}
_LOOK_BOOLEAN_KEYS = ("reduceMotion", "chatBubble",
                      "accessibilityMode", "codeLinesWrap",
                      # P51B2-D mirror of saved_themes.js widening.
                      "assistantBubble", "showMessageAvatars",
                      "showMessageTimes", "welcomeGreeting",
                      "welcomeShloka", "sidebarStartsOpen", "sidebarHover",
                      "composerShowAttach", "composerShowSources",
                      "composerShowMode", "composerShowTools",
                      "composerShowTune", "composerShowBackground",
                      "composerShowTemporary", "composerShowActivity",
                      "composerShowTokenCounter",
                      # P51B5-D mirror: interface-presence/motion.
                      "fadeStreamingText", "chatHoverPreviews",
                      "floatingQuickActions", "showInputSelections",
                      # P51B6-C mirror: pure display choices.
                      "collapseCodeBlocks", "displayUsername",
                      "displayChatTitleInTab")
# P51B4-D mirror: installed-font names ride in the look (plain names
# only, 80 chars — appearance.js safeFont applies the same rule).
_LOOK_STRING_KEYS = ("customFontFamily", "displayFontFamily",
                     "monoFontFamily")
_LOOK_FONT_RE = re.compile(r"^[a-zA-Z0-9 \-]{0,80}$")


def _is_valid_look(value) -> bool:
    if not isinstance(value, dict):
        return False
    for key, v in value.items():
        if key in _LOOK_OPTIONS:
            if v not in _LOOK_OPTIONS[key]:
                return False
        elif key in _LOOK_NUMBER_RANGES:
            lo, hi = _LOOK_NUMBER_RANGES[key]
            if not _is_number(v) or not lo <= v <= hi:
                return False
        elif key in _LOOK_BOOLEAN_KEYS:
            if not isinstance(v, bool):
                return False
        elif key in _LOOK_STRING_KEYS:
            if not isinstance(v, str) or not _LOOK_FONT_RE.match(v):
                return False
        else:
            return False
    return True


# P39-UI32-CUSTOM: "+" menu lists are JSON arrays of feature ids
# (``dest.name``). Unknown-but-well-formed ids stay valid here — the
# frontend registry filters them, so a feature removed in a later
# version never invalidates the whole stored choice.
_FEATURE_ID_RE = re.compile(r"^[a-z][a-z-]*\.[a-z][a-z-]*$")


def validate_picker_feature_list(value) -> bool:
    """True when ``value`` is a JSON list of at most 40 unique,
    well-formed feature ids (pickerStartHere / pickerHiddenFeatures)."""
    if not isinstance(value, str):
        return False
    try:
        parsed = json.loads(value)
    except (ValueError, TypeError):
        return False
    return (
        isinstance(parsed, list)
        and len(parsed) <= 40
        and all(isinstance(item, str) and _FEATURE_ID_RE.match(item)
                for item in parsed)
        and len(set(parsed)) == len(parsed)
    )


def _parse_json_object(value):
    """Parsed ``value`` as a JSON object, or None when it is not one."""
    if not isinstance(value, str):
        return None
    try:
        parsed = json.loads(value)
    except (ValueError, TypeError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _theme_tokens_map_valid(tokens: dict) -> bool:
    """True when a token map is valid by the customThemeTokens rules."""
    for token_name, token_value in tokens.items():
        kind = _THEME_TOKENS.get(token_name)
        if kind is None:
            return False
        if kind == "color":
            if not _is_valid_color(token_value):
                return False
        elif not _is_valid_length(token_value):
            return False
    return True


def _is_valid_saved_theme(theme, seen_names: set, seen_ids: set) -> bool:
    """True when one saved-theme object is valid (mirrors
    shared/saved_themes.js::validateSavedThemeObject). ``seen_names`` /
    ``seen_ids`` hold the lower-cased names / ids already accepted, so a
    duplicate name or id fails here."""
    if not isinstance(theme, dict):
        return False
    if set(theme) - {"id", "name", "theme", "tokens", "accent", "tabBar", "look"}:
        return False
    theme_id = theme.get("id")
    name = theme.get("name")
    tokens = theme.get("tokens")
    valid = (
        isinstance(theme_id, str)
        and bool(_SAVED_THEME_ID_RE.match(theme_id))
        and theme_id not in seen_ids
        and isinstance(name, str)
        and bool(name.strip())
        and len(name.strip()) <= 64
        and name.strip().lower() not in seen_names
        and theme.get("theme") in _SAVED_THEME_MODES
        # D-FIN-3-4: the accent preset is optional — every FIN-2 theme
        # lacks the key, and a missing key must stay valid. When the
        # key is present (even as null) it must be a known preset, so
        # the check is key presence, not a None default — the JS side
        # rejects an explicit null the same way.
        and ("accent" not in theme or theme["accent"] in _SAVED_THEME_ACCENTS)
        # P39-UI32-CUSTOM: same presence rule for the tab-bar look.
        and ("tabBar" not in theme or _is_valid_tab_bar(theme["tabBar"]))
        and ("look" not in theme or _is_valid_look(theme["look"]))
        and isinstance(tokens, dict)
        and _theme_tokens_map_valid(tokens)
    )
    if valid:
        seen_names.add(name.strip().lower())
        seen_ids.add(theme_id)
    return valid


def validate_saved_themes(value) -> bool:
    """True when ``value`` is a valid savedThemes JSON string.

    Envelope ``{"version": 1, "themes": [...]}``, at most 50 themes,
    each ``{id, name, theme, tokens}`` with a unique id, a unique
    (case-insensitive) 1-64 character name, a known mode, and a token
    map valid by the same rules as ``customThemeTokens`` — plus the
    optional ``accent`` preset name (``amber`` / ``blue`` / ``teal``,
    FIN-3 D-FIN-3-4; a missing field stays valid, a present one must be
    a known preset). Mirrors
    shared/saved_themes.js::validateSavedThemes (FIN-2, D-FIN-2-1/2).
    """
    parsed = _parse_json_object(value)
    if (parsed is None or set(parsed) - {"version", "themes"}
            or parsed.get("version") != 1):
        return False
    themes = parsed.get("themes")
    if not isinstance(themes, list) or len(themes) > 50:
        return False
    seen_names: set[str] = set()
    seen_ids: set[str] = set()
    return all(_is_valid_saved_theme(t, seen_names, seen_ids) for t in themes)


# P3-46: per-surface tweak bounds — mirrors the manifests in
# mainfiles/frontend/js/shared/tweaks.js (DIAGRAM_TWEAKS_MANIFEST /
# ARTIFACT_TWEAKS_MANIFEST). The drift test
# tests/test_p346_tweaks.py::test_surface_tweak_bounds_match_js_manifest
# pins the two sides key-for-key (ids, ranges, select options,
# defaults). Step grids are a frontend concern (the panel snaps on
# input; the renderer clamps on load) and are not pinned here.
SURFACE_TWEAK_BOUNDS: dict[str, dict[str, dict]] = {
    "diagram": {
        "nodeSpacing": {"type": "range", "min": 0.5, "max": 2, "default": 1},
        "edgeCurvature": {"type": "range", "min": 0, "max": 1, "default": 1},
        "labelSize": {"type": "range", "min": 0.8, "max": 1.5, "default": 1},
        "themeAccent": {"type": "select",
                        "options": ["default", "amber", "blue", "teal"],
                        "default": "default"},
    },
    "artifact": {
        "fontScale": {"type": "range", "min": 0.8, "max": 1.5, "default": 1},
        "lineWidth": {"type": "range", "min": 480, "max": 1200, "default": 1200},
        "contrast": {"type": "range", "min": 0.8, "max": 1.3, "default": 1},
    },
}


def _is_valid_surface_tweak_map(surface, tweaks) -> bool:
    """True when one surface's ``{tweakId: value}`` map is valid."""
    if not isinstance(tweaks, dict):
        return False
    bounds = SURFACE_TWEAK_BOUNDS[surface]
    if set(tweaks) - set(bounds):
        return False
    for tweak_id, tweak_value in tweaks.items():
        spec = bounds[tweak_id]
        if spec["type"] == "range":
            if (not _is_number(tweak_value)
                    or not spec["min"] <= tweak_value <= spec["max"]):
                return False
        elif spec["type"] == "select":
            if tweak_value not in spec["options"]:
                return False
        else:
            return False
    return True


def validate_surface_tweaks(value) -> bool:
    """True when ``value`` is a valid surfaceTweaks JSON string.

    Shape ``{"diagram": {tweakId: value, ...}, "artifact": {...}}`` —
    surfaces and tweak ids must be known, range values must be numbers
    inside their declared [min, max], select values must be known
    options. Mirrors shared/tweaks.js::normalizeTweakValues, except the
    server rejects out-of-range values with 422 instead of clamping:
    the panel and the renderers clamp on their side, so a stored value
    that still arrives out-of-range came from a direct API write and is
    refused rather than silently rewritten.
    """
    parsed = _parse_json_object(value)
    if parsed is None:
        return False
    if set(parsed) - set(SURFACE_TWEAK_BOUNDS):
        return False
    return all(_is_valid_surface_tweak_map(surface, tweaks) for surface, tweaks in parsed.items())


def validate_setting_value(key: str, value) -> bool:
    """True when ``value`` is valid for the schema entry ``key``.

    Mirrors the frontend ``validate`` in ``settings_store.js`` plus the
    schema's numeric range: a boolean must be a boolean, a number must be
    a number inside [min, max], a string must be a string, a select value
    must be one of the options, a multiselect must be a list of options.
    Unknown keys are never valid.
    """
    entry = SETTINGS_TABLE.get(key)
    if entry is None:
        return False
    # SG-0175 + FIN-2 + P3-46: the JSON-string settings validate their
    # parsed content, not just the string type — an invalid map is a 422,
    # never stored.
    json_validators = {
        "customShortcuts": validate_custom_shortcuts,
        "customThemeTokens": validate_custom_theme_tokens,
        "savedThemes": validate_saved_themes,
        "surfaceTweaks": validate_surface_tweaks,
        "pickerStartHere": validate_picker_feature_list,
        "pickerHiddenFeatures": validate_picker_feature_list,
    }
    if key in json_validators:
        return json_validators[key](value)
    kind = entry["type"]
    if kind == "boolean":
        return isinstance(value, bool)
    if kind == "number":
        return _is_number(value) and entry["min"] <= value <= entry["max"]
    if kind == "string":
        return isinstance(value, str)
    if kind == "select":
        return value in entry["options"]
    if kind == "multiselect":
        return (isinstance(value, list)
                and all(item in entry["options"] for item in value))
    return False


#: Keys owned by backend surfaces, stored in the same blob but not in
#: the frontend settings schema (P9-STRESS). Migration/PUT must carry
#: them through verbatim — dropping them silently wiped the user's
#: wordlist, message actions/filters and teaching profile on the
#: first settings load/save after they were stored.
INTERNAL_SETTINGS_KEYS = frozenset({
    "userWordlist",       # writing dictionary (conn2_routes)
    "messageActions",     # declarative extensions
    "inletFilters",       # declarative extensions
    "teaching_profile",   # learn/teaching_profile
    "telling",            # P47-TELLING proactive telling prefs (backend.telling)
    "night",              # P48-NIGHT night queue caps (backend.night)
    "scheduled_runs",     # Round L owner switch (backend.scheduled_runs)
})


def validate_settings(raw: dict) -> list[str]:
    """Names of known keys whose values fail schema validation.

    Unknown keys are not errors here — migration drops them (see
    ``migrate_settings``); a PUT reports them as ``dropped_keys`` instead
    of refusing the whole write, so old clients sending retired keys are
    not bricked by the upgrade.
    """
    if not isinstance(raw, dict):
        raise ValueError("settings must be an object")
    errors = []
    for key, value in raw.items():
        if key == SETTINGS_VERSION_KEY or key not in SETTINGS_TABLE:
            continue
        if not validate_setting_value(key, value):
            errors.append(key)
    return sorted(errors)


def migrate_settings(raw: dict) -> tuple[dict, dict]:
    """Migrate a stored settings blob to the current version.

    Returns ``(migrated, report)`` where ``report`` is
    ``{from_version, to_version, dropped_keys, reset_keys, changed}``.
    Unknown keys are dropped, invalid values reset to the schema default
    (a multiselect is filtered to its valid entries instead of reset, and
    counts as reset only when an entry was removed), and the result is
    stamped with the current version. A non-object blob, a non-integer
    version marker, or a version newer than current raises ``ValueError``.
    """
    if not isinstance(raw, dict):
        raise ValueError("settings must be an object")
    version = raw.get(SETTINGS_VERSION_KEY, 0)
    if isinstance(version, bool) or not isinstance(version, int):
        raise ValueError("settingsVersion must be an integer")
    if version > CURRENT_SETTINGS_VERSION:
        raise ValueError(f"unsupported settings version: {version}")
    migrated: dict = {}
    dropped: list[str] = []
    reset: list[str] = []
    for key, value in raw.items():
        if key == SETTINGS_VERSION_KEY:
            continue
        entry = SETTINGS_TABLE.get(key)
        if entry is None:
            if key in INTERNAL_SETTINGS_KEYS:
                migrated[key] = value  # backend-owned; carry verbatim
            else:
                dropped.append(key)
            continue
        if entry["type"] == "multiselect" and isinstance(value, list):
            kept = [item for item in value if item in entry["options"]]
            if len(kept) != len(value):
                reset.append(key)
            migrated[key] = kept
            continue
        if validate_setting_value(key, value):
            migrated[key] = value
        else:
            migrated[key] = entry["default"]
            reset.append(key)
    migrated[SETTINGS_VERSION_KEY] = CURRENT_SETTINGS_VERSION
    report = {
        "from_version": version,
        "to_version": CURRENT_SETTINGS_VERSION,
        "dropped_keys": sorted(dropped),
        "reset_keys": sorted(reset),
        "changed": version != CURRENT_SETTINGS_VERSION or bool(dropped) or bool(reset),
    }
    return migrated, report


# ------------------------------------------------------- project snapshots

CURRENT_SNAPSHOT_VERSION = 2
_SNAPSHOT_SECTIONS = ("documents", "notes", "files", "webpages", "plan")


def migrate_project_snapshot(data: dict) -> tuple[dict, dict]:
    """Migrate a project snapshot dict to the current (v2) shape.

    v1 → v2 carries ``project`` and ``conversations`` verbatim (a v1
    conversation may already carry ``summary``/``archived_at``/
    ``provenance``; the v1 exporter never writes them, and the import
    boundary defaults them) and defaults the five v2 sections to ``[]``.
    v2 passes through after a structural check, filling any missing
    optional section with ``[]``. Returns ``(migrated, report)`` with
    ``report = {from_version, to_version, dropped_keys, reset_keys,
    changed}`` (a snapshot migration never drops or resets keys).
    A missing version, a non-integer version, or an unknown version
    raises ``ValueError`` — never guess forward.
    """
    if not isinstance(data, dict):
        raise ValueError("project snapshot must be an object")
    version = data.get("version")
    if isinstance(version, bool) or not isinstance(version, int):
        raise ValueError("project snapshot version must be an integer")
    if version not in (1, CURRENT_SNAPSHOT_VERSION):
        raise ValueError(f"unsupported project snapshot version: {version}")
    if not isinstance(data.get("project"), dict):
        raise ValueError("project snapshot needs a project object")
    if not isinstance(data.get("conversations"), list):
        raise ValueError("project snapshot needs a conversations list")
    migrated = {"version": CURRENT_SNAPSHOT_VERSION,
                "project": data["project"],
                "conversations": data["conversations"]}
    for section in _SNAPSHOT_SECTIONS:
        value = data.get(section, [])
        if not isinstance(value, list):
            raise ValueError(f"project snapshot section {section!r} must be a list")
        migrated[section] = value
    report = {
        "from_version": version,
        "to_version": CURRENT_SNAPSHOT_VERSION,
        "dropped_keys": [],
        "reset_keys": [],
        "changed": version != CURRENT_SNAPSHOT_VERSION,
    }
    return migrated, report
