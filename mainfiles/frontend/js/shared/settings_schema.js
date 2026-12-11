/**
 * Settings schema — single source of truth for all user settings (Sangam-native).
 *
 * Each setting: { key, label, description, type, default, category, options? }
 * Types: 'boolean' | 'string' | 'number' | 'select' | 'multiselect'
 *
 * The Settings page renders from this schema: searchable, resettable,
 * persisted server-side via /user/settings (localStorage as cache).
 */
export const SETTING_CATEGORIES = [
  { id: 'general',     label: 'General',            icon: 'fa-gear' },
  { id: 'appearance',  label: 'Appearance',         icon: 'fa-palette' },
  { id: 'chat',        label: 'Chat & Composer',    icon: 'fa-comment' },
  // REF-5 (D-REF-5-A5): writing has its own home — the five output/writing
  // keys and the Writing cleanup preview live here, not in Voice & Output.
  { id: 'writing',     label: 'Writing',            icon: 'fa-pen' },
  { id: 'models',      label: 'Providers & routing',   icon: 'fa-server' },
  // REF-5 (D-REF-5-A3): Usage is its own entry, not a section of Agents & Safety.
  { id: 'usage',       label: 'Usage',              icon: 'fa-chart-line' },
  { id: 'agents',      label: 'Agents & Safety',    icon: 'fa-robot' },
  { id: 'knowledge',   label: 'Knowledge & Memory', icon: 'fa-brain' },
  { id: 'research',    label: 'Research & Web',     icon: 'fa-globe' },
  { id: 'voice_output', label: 'Voice & Output',    icon: 'fa-microphone' },
  { id: 'privacy',     label: 'Privacy & Data',     icon: 'fa-shield-halved' },
  // Batch 6: LAN pairing + paired devices live here, not as a new tab.
  { id: 'devices',     label: 'Devices',            icon: 'fa-mobile-screen' },
  // Phase 8 C: 14 categories merged to 7. Removed: workspace, create, library,
  // shortcuts and doctor (-> models),
  // learn/insights are sub-pages not settings categories.
];

export const OUTPUT_STYLE_OPTIONS = [
  { v: 'normal', l: 'Standard' },
  { v: 'concise', l: 'Concise' },
  { v: 'verbose', l: 'Detailed' },
  { v: 'formal', l: 'Formal' },
  { v: 'teacher', l: 'Educational' },
  // P3-58: the wire value stays 'adhd' (persisted user settings +
  // per-request payloads) but the UI never shows that framing —
  // the pack is just "Concise replies".
  { v: 'adhd', l: 'Concise replies' },
  { v: 'no-slop', l: 'No-slop' },
];

export const SETTINGS_SCHEMA = [
  // ---- General ----
  { key: 'language', label: 'Language', description: 'Interface language.', type: 'select',
    options: [{ v: 'en', l: 'English' }, { v: 'hi', l: 'Hindi' }], default: 'en', category: 'general' },
  { key: 'customShortcuts', label: 'Custom shortcuts', description: 'Keyboard shortcut overrides as JSON (action id → binding, e.g. {"toggle-theme": "ctrl+shift+y"}). The Shortcuts section below is the easier way to edit these.', type: 'string',
    default: '{}', category: 'general' },

  // ---- Appearance ----
  { key: 'theme', label: 'Theme', description: 'Color theme.', type: 'select',
    options: [{ v: 'dark', l: 'Dark' }, { v: 'light', l: 'Light' }, { v: 'system', l: 'System' },
              { v: 'contrast', l: 'High contrast' }],
    default: 'dark', category: 'appearance' },
  { key: 'density', label: 'Density', description: 'UI spacing density.', type: 'select',
    options: [{ v: 'comfortable', l: 'Comfortable' }, { v: 'compact', l: 'Compact' }, { v: 'roomy', l: 'Roomy' }],
    default: 'comfortable', category: 'appearance' },
  { key: 'accentColor', label: 'Accent color', description: 'Choose the accent used for controls and links.', type: 'select',
    options: [{ v: 'amber', l: 'Amber' }, { v: 'blue', l: 'Blue' }, { v: 'teal', l: 'Teal' }],
    default: 'amber', category: 'appearance' },
  { key: 'fontFamily', label: 'Font family', description: 'Choose the interface font family.', type: 'select',
    options: [{ v: 'default', l: 'Sangam' }, { v: 'system', l: 'System' }, { v: 'serif', l: 'Serif' }],
    default: 'default', category: 'appearance' },
  { key: 'fontSize', label: 'Font size', description: 'Base font size in pixels.', type: 'number',
    default: 14, min: 11, max: 20, category: 'appearance' },
  { key: 'codeTheme', label: 'Code theme', description: 'Color scheme for syntax highlighting.', type: 'select',
    options: [{ v: 'auto', l: 'Follow app theme' }, { v: 'github', l: 'GitHub light' }, { v: 'github-dark', l: 'GitHub dark' }],
    default: 'auto', category: 'appearance' },
  { key: 'customThemeTokens', label: 'Custom theme tokens', description: 'Theme token overrides as JSON (token → value, e.g. {"--accent": "#2F6FB3"}). The Theme Studio below is the easier way to edit these.', type: 'string',
    default: '{}', category: 'appearance' },
  { key: 'savedThemes', label: 'Saved themes', description: 'Named saved themes as JSON ({"version": 1, "themes": [...]}). The Theme Studio below is the easier way to edit these.', type: 'string',
    default: '{"version":1,"themes":[]}', category: 'appearance' },
  // P3-46: saved per-surface tweak values as JSON
  // ({"diagram": {...}, "artifact": {...}}). The Tweaks panels are the
  // easier way to edit these; content-validated by
  // shared/tweaks.js (validateTweakManifest / normalizeTweakValues) and
  // by backend/schema_migration.py::validate_surface_tweaks.
  { key: 'surfaceTweaks', label: 'Surface tweaks', description: 'Saved Tweaks-panel values per surface as JSON ({"diagram": {...}, "artifact": {...}}). The Tweaks panels beside the diagram viewer and artifact preview are the easier way to edit these.', type: 'string',
    default: '{}', category: 'appearance' },
  { key: 'reduceMotion', label: 'Reduce motion', description: 'Minimize animations.', type: 'boolean',
    default: false, category: 'appearance' },

  // ---- Chat & Composer ----
  { key: 'composerSendKey', label: 'Send message with', type: 'select',
    description: 'Automatic uses Enter on wide screens and Shift+Enter on narrow screens. Ctrl+Enter or Command+Enter always sends.',
    options: [{ v: 'auto', l: 'Automatic' }, { v: 'enter', l: 'Enter' },
              { v: 'modifier', l: 'Ctrl+Enter or Command+Enter' }], default: 'auto', category: 'chat' },
  { key: 'defaultMode', label: 'Default composer mode',
    description: 'Mode for new chats. Think needs a model with adjustable reasoning. Research needs web search enabled.',
    type: 'select',
    options: [{ v: 'chat', l: 'Chat' }, { v: 'think', l: 'Think' },
              { v: 'analyze', l: 'Analyze' }, { v: 'research', l: 'Research' }],
    default: 'chat', category: 'chat' },
  { key: 'defaultTemperature', label: 'Default temperature', type: 'number',
    default: 0.7, min: 0, max: 2, step: 0.1, category: 'chat',
    description: 'Creativity of responses.' },
  { key: 'defaultMaxTokens', label: 'Default max tokens', description: 'Max output length; Auto = provider default.', type: 'select',
    options: [{ v: 'auto', l: 'Auto' }, { v: '512', l: '512' }, { v: '1024', l: '1,024' },
              { v: '2048', l: '2,048' }, { v: '4096', l: '4,096' }, { v: '8192', l: '8,192' }],
    default: 'auto', category: 'chat' },
  { key: 'routingRules', label: 'Routing rules', description: 'Keyword → model mappings (JSON array). The Routing rules section below is the easier way to edit these.', type: 'string',
    default: '[]', category: 'models' },
  { key: 'modelCombos', label: 'Model combos', description: 'Named model chains (JSON array). The Combos section below is the easier way to edit these.', type: 'string',
    default: '[]', category: 'models' },
  { key: 'modelAliases', label: 'Model aliases', description: 'Short names for models (JSON object, alias → model/auto/combo). The Model aliases section in Routes is the easier way to edit these.', type: 'string',
    default: '{}', category: 'models' },
  { key: 'gatewayAliases', label: 'Gateway model aliases', description: 'Short names for models on your Sangam key (JSON object). The Your Sangam key section in Security is the easier way to edit these.', type: 'string',
    default: '{}', category: 'models' },
  { key: 'routingCostCapUsd', label: 'Per-run cost cap', description: 'Max estimated USD per run for routing selection. The cap excludes models whose estimated run cost exceeds it from preset selection; 0 = no limit.', type: 'number',
    default: 0, min: 0, max: 100, category: 'models' },
  { key: 'contextCompression', label: 'Lossless context compression', description: 'Shrink large tool output and repeated blocks before sending (dedup, tabular JSON, command-aware truncation with a raw-retrieve marker). Exactly reversible; off by default. Savings show in Routes.', type: 'boolean',
    default: false, category: 'models' },
  { key: 'responseCache', label: 'Exact-match response cache', description: 'Reuse the stored reply for an identical deterministic request (temperature 0, no tools) instead of calling the provider again. Off by default.', type: 'boolean',
    default: false, category: 'models' },
  { key: 'responseCacheTtlMinutes', label: 'Response cache lifetime (minutes)', description: 'How long an exact-match cached reply stays usable.', type: 'number',
    default: 60, min: 1, max: 10080, category: 'models' },
  { key: 'promptCacheAffinity', label: 'Prompt-cache affinity', description: 'Send a stable prompt-cache key / cache breakpoint where the provider supports it, and prefer the model that already warmed this conversation prefix on fallback.', type: 'boolean',
    default: true, category: 'models' },
  { key: 'contextRelay', label: 'Context relay on fallback', description: 'When a reply switches model mid-conversation, hand the new model a compact summary of the conversation so far.', type: 'boolean',
    default: true, category: 'models' },
  // REF-4 (D-REF-12): the Thinking block control is a 3-way select that
  // shares the Tune popover's store (localStorage 'sangam:thinking-display'
  // via setThinkingDisplayPref in core/state.js) — the settings store
  // bridges the two (see settings_store.js). The old boolean form is gone:
  // a stored boolean fails select validation and migrates to the
  // 'collapse' default, which is also the behaviour the dead boolean
  // always produced (the live Tune default was 'collapse'), so no
  // existing user sees a behaviour change.
  { key: 'showThinking', label: 'Show thinking', description: 'How the Thinking block appears in replies. Same setting as the Tune popover’s Thinking block control.', type: 'select',
    options: [{ v: 'expand', l: 'Show' }, { v: 'collapse', l: 'Collapse' }, { v: 'hide', l: 'Hide' }],
    default: 'collapse', category: 'chat' },

  // ---- Agents & Safety ----
  { key: 'agentMaxSteps', label: 'Default max steps', description: 'Max tool steps per Chat Agent run (1–15). Saved custom agents can use up to 25 steps in the Agents Hub.', type: 'number',
    default: 8, min: 1, max: 15, category: 'agents' },
  { key: 'requireApproval', label: 'Require approval for', description: 'Code and Design always review file changes and command execution. Select additional actions to review.', type: 'multiselect',
    options: [{ v: 'write_file', l: 'Write files' }, { v: 'run_bash', l: 'Run commands' }, { v: 'read_file', l: 'Read local files' },
              { v: 'mcp_write', l: 'MCP write tools' }],
    default: ['write_file', 'run_bash'], category: 'agents' },
  // P3-68: typed decisions — how sure the agent must be before it acts
  // without asking. At or above the threshold it acts; below it, or when
  // the decision abstains, it routes to you with the probabilities shown.
  { key: 'decisionConfidenceThreshold', label: 'Decision confidence threshold', description: 'How sure a typed decision must be before the agent acts without asking (0.50–0.99). At or above the threshold it acts; below it, or when the decision abstains, it routes to you with the probabilities shown.', type: 'number',
    default: 0.9, min: 0.5, max: 0.99, step: 0.01, category: 'agents' },
  { key: 'notifyOnDone', label: 'Notify on completion', description: 'Browser notification when a run finishes.', type: 'boolean',
    default: true, category: 'agents' },

  // ---- Knowledge & Memory ----
  { key: 'memoryAutoExtract', label: 'Auto-extract memories', description: 'Save important facts from conversations.', type: 'boolean',
    default: true, category: 'knowledge' },
  { key: 'newChatUsesSavedMemory', label: 'Use saved memory in new chats',
    description: 'Set the starting preference for new Chat conversations, including in projects. Change an existing conversation in Chat instructions.',
    type: 'boolean', default: true, category: 'knowledge' },

  // ---- Research ----
  { key: 'webSearchEnabled', label: 'Web search', description: 'Allow current web results to be added to research and chat responses.', type: 'boolean',
    default: true, category: 'research' },
  { key: 'webSearchMaxResults', label: 'Results per search', description: 'Maximum number of sources to use for a web search.', type: 'number',
    default: 5, min: 1, max: 10, category: 'research' },
  // P3-27: pixel RAG — read thin pages as screenshot tiles (off by default).
  { key: 'pixelRagEnabled', label: 'Pixel RAG (screenshot reading)', description: 'When a research source\'s extracted text is thin, render the page in the headless browser and let the vision model read the table or layout from the screenshot.', type: 'boolean',
    default: false, category: 'research' },

  // ---- Voice ----
  { key: 'voiceAutoSpeak', label: 'Auto-speak responses', type: 'boolean',
    default: false, category: 'voice_output', description: 'Read responses aloud automatically.' },
  { key: 'voiceId', label: 'Voice', description: 'TTS voice.', type: 'string',
    default: '', category: 'voice_output', placeholder: 'Pick a voice in the Voice section below' },
  { key: 'voiceSpeed', label: 'Speech speed', type: 'number',
    default: 1.0, min: 0.5, max: 2.0, step: 0.1, category: 'voice_output',
    description: 'Playback speed multiplier.' },
  // P3-9: base URL of a separately-run local speech engine (VoiceStudio
  // local-API shape). Empty = no local engine; TTS/STT then use the
  // installed engines or report honestly unavailable.
  { key: 'voiceEngineBaseUrl', label: 'Local speech engine URL', type: 'string',
    default: '', category: 'voice_output', placeholder: 'http://127.0.0.1:8000',
    description: 'Base URL of a local speech engine (TTS + STT) running on this machine or your private network. Only local addresses are used.' },
  // P7-15: base URL of a graph server the user runs themselves.
  // Empty = lane honestly unconfigured; Sangam bundles no engine.
  { key: 'graphServerBaseUrl', label: 'Your graph server URL', type: 'string',
    default: '', category: 'agents', placeholder: 'http://127.0.0.1:8188',
    description: 'Base URL of a node-graph server you run yourself, for the Workflows canvas external lane. Only local addresses are used.' },

  // ---- Writing (REF-5, D-REF-5-A5) ----
  { key: 'outputStyle', label: 'Output style', description: 'Default response style.', type: 'select',
    options: OUTPUT_STYLE_OPTIONS,
    default: 'normal', category: 'writing' },
  { key: 'noSlop', label: 'No-slop cleanup', description: 'Removes named AI clichés (delve into, tapestry, crucial, furthermore…) from responses at save time; Detect mode in the preview audits without rewriting.', type: 'boolean',
    default: false, category: 'writing' },
  // P3-58 "Concise replies" style pack (10-rule action-first output
  // discipline): lead with the next action, numbered steps, one next
  // step, lists capped at 5, no preamble or closers, plus a one-line
  // state strip above each reply. The storage key stays
  // 'adhdFriendly' so existing saved settings keep working; the UI
  // never shows the skill's name or framing.
  { key: 'adhdFriendly', label: 'Concise replies', description: 'Action-first replies: lead with the next action, numbered steps, one concrete next step, lists capped at 5, no preamble or closers. Adds a one-line state strip (project, next task, last decision) above each reply.', type: 'boolean',
    default: false, category: 'writing' },
  { key: 'formality', label: 'Formality', description: 'How formal replies should read.', type: 'select',
    options: [{ v: 'casual', l: 'Casual' }, { v: 'neutral', l: 'Neutral' }, { v: 'formal', l: 'Formal' }],
    default: 'neutral', category: 'writing' },
  { key: 'expertise', label: 'Technical depth', description: 'Match answers to your expertise.', type: 'select',
    options: [{ v: 'beginner', l: 'Beginner' }, { v: 'general', l: 'General' }, { v: 'expert', l: 'Expert' }],
    default: 'general', category: 'writing' },

  // ---- Privacy ----
  // D-P4-A3-2 (F-P2-07): "Use saved memory in new chats" lives in
  // Knowledge & Memory now — it is a memory preference, not a privacy
  // control; the key and stored value are unchanged, only the grouping.
  { key: 'analyticsOptIn', label: 'Usage analytics', description: 'Off by default. When on, Sangam stores anonymous performance measurements on this server only: provider, model, reply latency, token counts and estimated cost, plus bounded Chat stream counts. Never stored: message or prompt text, your identity, file contents, or provider keys.', type: 'boolean',
    default: false, category: 'privacy' },

  // ---- Devices & LAN (Batch 6) ----
  { key: 'LAN_ENABLED', label: 'Allow devices on my Wi-Fi (LAN mode)',
    description: 'Opt-in, off by default. Lets a phone on the same Wi-Fi pair with this laptop and use the same Sangam. Pairing still needs your approval on this laptop.',
    type: 'boolean', default: false, category: 'devices' },
  { key: 'LAN_REQUIRE_TLS', label: 'Require encrypted LAN (TLS)',
    description: 'Off by default: phones pair over plain HTTP on your Wi-Fi (anyone on it can read traffic). Turn on to reject unencrypted LAN connections — generate a certificate in Devices below and restart with python start.py --lan first.',
    type: 'boolean', default: false, category: 'devices' },
];

/**
 * REF-4 (D-REF-15): schema keys whose only editor is a friendly custom
 * section — the Settings page never renders a schema row for them (the
 * key, its value and its server persistence are unchanged). routingRules
 * and modelCombos are NOT in this list: their rows live in the collapsed
 * "Advanced: edit as JSON" block on the Models & Routing page, the single
 * JSON escape hatch.
 */
export const FRIENDLY_EDITOR_ONLY_KEYS = new Set([
  'customShortcuts', 'customThemeTokens', 'savedThemes', 'routingCostCapUsd',
  'surfaceTweaks',
]);

/** Get the default value for a key. */
export function getDefault(key) {
  const s = SETTINGS_SCHEMA.find((x) => x.key === key);
  return s ? s.default : undefined;
}

/** Get all defaults as an object. */
export function getAllDefaults() {
  const out = {};
  for (const s of SETTINGS_SCHEMA) out[s.key] = s.default;
  return out;
}

export function matchesSettingsQuery(query, fields) {
  const searchable = fields.join(' ').toLowerCase();
  return query.trim().toLowerCase().split(/\s+/).every((word) => searchable.includes(word));
}

export function searchSettings(query) {
  const labels = new Map(SETTING_CATEGORIES.map(({ id, label }) => [id, label]));
  return SETTINGS_SCHEMA.filter((s) =>
    matchesSettingsQuery(query, [s.label, s.description, s.key, labels.get(s.category), ...(s.options || []).map((option) => option.l)]));
}
