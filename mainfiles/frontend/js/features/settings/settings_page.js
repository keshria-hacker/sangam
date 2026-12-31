/**
 * Settings page — full-page settings UI driven by the settings schema (Sangam-native).
 *
 * Left: searchable category list. Main: setting rows for the selected category
 * (or cross-category search results). Each row: label, description, control,
 * per-setting Reset, and a "Changed" dot when the value differs from default.
 *
 * Controls write through settings_store (setSetting); persistence is handled
 * server-side by the store.
 *
 * Phase 8 B2: categories can also render custom sections (provider keys,
 * Smart gateway, feature toggles, memory browser, voice settings) migrated from
 * the deleted legacy modal. See ./sections.js.
 */
import { SETTING_CATEGORIES, SETTINGS_SCHEMA, FRIENDLY_EDITOR_ONLY_KEYS, matchesSettingsQuery, searchSettings, settingsSearchSuggestion, settingsSearchWords } from '../../shared/settings_schema.js';
import {
  getSetting, setSetting, resetSetting, resetAllSettings,
  getSettingsSaveState, retrySettingsSave,
} from '../../shared/settings_store.js';
import { showToast } from '../../shared/toast.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { escapeHtml, setWorkspaceDraftStatus, syncRovingTabStops } from '../../shared/utils.js';
import {
  renderAboutSection, renderProviderKeysSection, renderConnectorsSection, renderGatewaySection, renderFeatureTogglesSection,
  renderMemorySection, renderVoiceSection, renderRoutesSection, renderDoctorSection, renderGotifySection,
  renderNotifyChannelsSection, renderBackupsSection, renderTellingSection,
  renderPresetsSection, renderSetupPresetsSection, renderWebSearchSection, renderInsightsSection, renderQualityPreview,
  FEATURE_TOGGLES, PROVIDER_KEY_LABELS, readConnectorStatuses,
} from './sections.js';
// REF-5 (D-REF-5-A4): eval tasks live in their own Settings section now;
// the Routes tab keeps a labelled link to it.
import { renderEvalTasksSection } from '../routing/routes.js';
// Batch 7: Model Fit section (Settings > Models & providers).
import { renderModelFitSection } from '../create/fit.js';
import { renderDevicesSection } from './devices.js';
import { renderSecuritySection } from './security.js';
import { renderDistributionSection } from './distribution.js';
import { renderActionsFiltersSection } from './actions_filters.js';
import { renderBudgetsSection } from './budgets.js';
import { renderPrivacySection } from './privacy.js';
import { renderProfileSection, renderDefaultModelsSection, renderRetrievalTuningSection } from './preferences_section.js';
import { renderPersonalizationSection } from './personalization_section.js';
import { renderLanguageSection } from './language_section.js';
import { t } from '../../shared/i18n.js';
import { renderShortcutsSection } from './shortcuts.js';
import { renderThemeTokensSection } from './theme_tokens.js';
import { renderArtworkSection } from './artwork_section.js';
import { wireSettingsPortability } from './settings_portability.js';
import { PRESETS } from '../presets/presets.js';
import { registerSectionActivator } from '../tabs/tabs.js';
import { pushOverlayHistory, popOverlayHistory } from '../../shared/focus_trap.js';
import { apiFetch } from '../../shared/http.js';
import { getFeatures } from '../../shared/features.js';
import { getModels } from '../../core/state.js';


// D-P4-A2-2: the Models feature's own renderer is the model catalog, not
// a Settings section — under the grouped tab model it needs a section
// home here, or the palette "Models" destination would land on provider
// keys and the catalog would have no home at all.
async function renderModelCatalogSection(host) {
  const { renderModelsWorkspace } = await import('../models/catalog.js');
  await renderModelsWorkspace(host);
}

const CUSTOM_SECTIONS = [
  { id: 'profile', category: 'general', label: 'Profile & password', render: renderProfileSection,
    description: 'Display name, avatar, bio, change password, sign out and delete account.',
    terms: 'profile display name avatar photo bio password change account delete account sign out login your name picture username' },
  { id: 'language', category: 'general', label: 'Language', render: renderLanguageSection,
    description: 'Choose your language — all 22 scheduled languages of India, with honest translation coverage.',
    terms: 'language reply language answer language english hindi bangla bengali tamil telugu marathi gujarati kannada malayalam punjabi odia assamese urdu sanskrit nepali sindhi konkani maithili dogri santali kashmiri manipuri bodo bhasha rtl direction translate translation app interface' },
  { id: 'personalization', category: 'general', label: 'Make Sangam yours', render: renderPersonalizationSection,
    description: 'Your variables, button words, + menu, folder defaults, task wording, location, your own styling and your data.',
    terms: 'personalization make yours variables labels rename buttons plus menu start here hide features picker folder defaults custom css styling location geolocation follow-up autocomplete wording my data' },
  { id: 'retrieval-tuning', category: 'knowledge', label: 'Search tuning', render: renderRetrievalTuningSection,
    description: 'How Sangam finds passages in your files, with a live preview.',
    terms: 'retrieval tuning passages fetched topk reranker bm25 keyword meaning threshold chunk overlap rag template preview search documents split' },
  { id: 'about', category: 'general', label: 'About Sangam', render: renderAboutSection,
    description: 'Version, changelog, documentation, credits and support links.',
    terms: 'about version changelog credits documentation support notices help feedback report bug contact updates update check update app application software terms privacy policy licence license open source legal' },
  { id: 'shortcuts', category: 'general', label: 'Shortcuts', render: renderShortcutsSection,
    description: 'Rebind the keyboard shortcuts.',
    terms: 'shortcuts keyboard keys rebind hotkeys only navigate navigation focus tab' },
  // P3-66: opt-in Gotify push channel — server + token + per-event toggles + delivery log.
  // P47-TELLING: quiet hours + per-source toggles for proactive telling.
  { id: 'telling', category: 'general', label: 'Telling you things', render: renderTellingSection,
    description: 'What Sangam proactively tells you, quiet hours, and spoken urgent things.',
    terms: 'telling proactive quiet hours timezone time zone reminders approvals budget urgent speak digest daily summary morning briefing needs you stop off disable silence notifications alerts disturb dnd mute' },
  { id: 'gotify', category: 'general', label: 'Push notifications', render: renderGotifySection,
    description: 'Send run alerts to your phone via your own Gotify server (opt-in).',
    terms: 'gotify push notifications phone alerts server token run finished failed stop off disable' },
  // P3-74 (#55): Telegram/Discord/Slack/email channels + scheduled backups.
  { id: 'notify-channels', category: 'general', label: 'Notification channels', render: renderNotifyChannelsSection,
    description: 'Send alerts to Telegram, Discord, Slack or email, each with its own events.',
    terms: 'telegram discord slack email ntfy topic push notifications channels alerts webhook bot smtp stop off disable silence' },
  { id: 'backups', category: 'general', label: 'Backups', render: renderBackupsSection,
    description: 'Save a copy of your data to a folder and check it can be restored.',
    terms: 'backup restore snapshot retention schedule scheduled automatic automatically auto daily day database chroma folder copy backup folder file location where saved' },
  { id: 'theme-tokens', category: 'appearance', label: 'Design your Sangam', render: renderThemeTokensSection,
    description: 'The one place for how Sangam looks: ready looks, saved themes, colours, text, spacing, message box, bars and panels.',
    terms: 'design appearance theme dark mode light paper ink colors colours accent font text size zoom density spacing corners radius buttons motion reduce accessibility colour blind color blind deuteranopia protanopia tritanopia contrast night mode screen reader big text larger text saved themes presets look preview reset customize customise personalize personalise grayscale monochrome color filter brightness' },
  { id: 'background-artwork', category: 'appearance', label: 'Background artwork', render: renderArtworkSection,
    description: 'Hand-drawn chalk scenes (the main theme) and devotional images for the chat background.',
    terms: 'background artwork chalk scene lotus diya temple tulsi sandhya devotional hanuman kali saraswati ram krishna vishnu shiv ganesh durga lakshmi wallpaper gradient dots grid image none' },
  { id: 'model-catalog', category: 'models', label: 'Model catalogue', render: renderModelCatalogSection,
    description: 'Browse connected providers and model capabilities.',
    terms: 'models catalog browse capabilities search available context length window tokens' },
  { id: 'default-models', category: 'models', label: 'Default & pinned models', render: renderDefaultModelsSection,
    description: 'The model new chats start with, and models pinned to the top of the picker.',
    terms: 'default model pinned models new chats picker favourite favorite favourites favorites bookmarks bookmark' },
  { id: 'provider-keys', category: 'models', label: 'Provider API keys', render: renderProviderKeysSection,
    description: 'Connect a model provider, test its key or remove it.',
    terms: 'Anthropic OpenAI Gemini NVIDIA Together Groq OpenRouter DeepSeek Mistral credentials api key apikey' },
  { id: 'connectors', category: 'models', label: 'Connected services', render: renderConnectorsSection,
    description: 'Connect or disconnect accounts that Sangam can use.', terms: 'connectors OAuth authorization gmail outlook whatsapp google microsoft connect account integrations plugins extensions addons third party drive email address contacts calendar sync email sync sync accounts' },
  { id: 'gateway', category: 'models', label: 'Model gateway (optional)', render: renderGatewaySection,
    description: 'One gateway account that reaches many providers’ models. Different from your Sangam key in Security, which other tools use to reach Sangam.', terms: 'smart gateway endpoint sync models one key' },
  { id: 'routes', category: 'models', label: 'Automatic model choice', render: renderRoutesSection,
    description: 'Choose models automatically based on the message.', terms: 'routing rules combos fallback aliases cost cap automatic choice which model answers' },
  // REF-5 (D-REF-5-A4): eval approvals used to live inside Routing rules;
  // they have their own home now (linked from the Home suggestion).
  { id: 'eval-tasks', category: 'models', label: 'Model score checks', render: renderEvalTasksSection,
    description: 'Approve checks that score models on the same prompt, and see the scores.',
    terms: 'eval evaluation approve approval score benchmark test models' },
  { id: 'doctor', category: 'models', label: 'Connection check', render: renderDoctorSection,
    description: 'Check which model providers can connect, with a fix for each failure.', terms: 'doctor diagnostics health troubleshoot connection check slow lag lagging timeout not responding broken fix problem working error failed crash' },
  { id: 'model-fit', category: 'models', label: 'Models for this computer', render: renderModelFitSection,
    description: 'Find local models that fit this computer and manage downloads.', terms: 'hardware GPU graphics card VRAM ram memory usage benchmark Ollama pull delete offline address server cpu processor' },
  { id: 'memory', category: 'knowledge', label: 'Memories', render: renderMemorySection,
    description: 'Browse memories or open their Knowledge workspace.', terms: 'memory browse delete room drawer' },
  { id: 'voice', category: 'voice_output', label: 'Voice', render: renderVoiceSection,
    description: 'Set how Sangam records your speech and reads replies aloud.', terms: 'voice settings hands free microphone mic dictation dictate audio talk listen recording transcribe speech playback speak aloud autospeak TTS STT engine address browser voice typing voice input read aloud wake word speaker speakers sound volume video call calling transcription captions subtitles assistant hindi languages' },
  { id: 'quality-preview', category: 'writing', label: 'Writing cleanup', render: renderQualityPreview,
    description: 'Check pasted text for repeated phrases and preview edits.', terms: 'AI clichés lint detect edit no-slop quality' },
  { id: 'actions-filters', category: 'agents', label: 'Your actions & filters', render: renderActionsFiltersSection,
    description: 'Your own reply buttons and privacy filters that hide text before it reaches a model.',
    terms: 'actions filters buttons redact privacy hide pattern regex prompt template valves custom safety spam phishing content filter' },
  // Round Z Lane B: chosen computer folders (lazy module; the
  // section itself never widens access from a paired phone).
  { id: 'folder-grants', category: 'agents', label: 'Folders on this computer',
    render: async (host) => {
      const { renderFolderGrantsSection } = await import('./folder_grants.js');
      await renderFolderGrantsSection(host);
    },
    description: 'Let Sangam read, or read and change with your approval, files in folders you choose on this computer.',
    terms: 'folder folders computer local files directory path grant grants permission permissions access read only read write project workspace agent code choose chosen add remove revoke share shared sharing' },
  // RAA-F: safe full computer controller (lazy module; born off,
  // owner session only, asks before clicking/typing).
  { id: 'computer-control', category: 'agents', label: 'Computer control',
    render: async (host) => {
      const { renderComputerControlSection } = await import('./computer_control.js');
      await renderComputerControlSection(host);
    },
    description: 'Let Sangam see this screen and use the mouse and keyboard with your approval, with an instant stop.',
    terms: 'computer control mouse keyboard screen screenshot click type pilot desktop windows apps stop approval session cursor terminal shell ssh remote control screen share share screen' },
  { id: 'features', category: 'agents', label: 'Features', render: renderFeatureTogglesSection,
    description: 'Enable or disable optional capabilities.', terms: 'feature flags toggles enable disable beta experimental optional capabilities cron automation automations' },
  // REF-5 (D-REF-5-A3): Usage is its own entry now, not a section of Agents & Safety.
  { id: 'usage', category: 'usage', label: 'Usage', render: renderInsightsSection,
    description: 'See completed Chat requests, tokens, reply time and estimated cost.', terms: 'analytics cost requests tokens spend provider latency data usage', flag: 'analytics' },
  // P7-3: budgets + all-modality ledger. No analytics flag — budgets
  // are enforcement and must work with telemetry off.
  { id: 'budgets', category: 'usage', label: 'Budgets', render: renderBudgetsSection,
    description: 'Set daily and monthly spending limits and see the full usage ledger.',
    terms: 'budget cap spend limit cost daily monthly hard soft ledger p95 cache csv quota billing wallet payment invoice subscription plan' },
  { id: 'web-test', category: 'research', label: 'Test web search', render: renderWebSearchSection,
    description: 'Check the live web search connection with a sample query.', terms: 'web research search provider connectivity internet online browsing browse' },
  { id: 'presets', category: 'general', label: 'Settings presets', render: renderPresetsSection,
    description: 'Apply a group of settings for a particular way of working.', terms: 'bundle defaults workspace configuration' },
  { id: 'setup-presets', category: 'general', label: 'Setup presets', render: renderSetupPresetsSection,
    description: 'Apply a whole working setup at once — tools, default prompt, agent defaults and settings — with preview and undo.',
    terms: 'setup preset researcher coder writer reversible undo apply' },
  { id: 'devices', category: 'devices', label: 'Devices & LAN access', render: renderDevicesSection,
    description: 'Connect devices on your network, manage access and view the certificate.', terms: 'LAN phone QR code camera scan TLS encrypted encryption secure certificate pairing revoke connect link pair offline install download app application pwa home screen shortcut icon wifi wi-fi proxy port bluetooth network router vpn remote access nearby sync devices trusted device mobile data airplane aeroplane' },
  { id: 'privacy-overview', category: 'privacy', label: 'Data overview', render: renderPrivacySection,
    description: 'Inspect memories, projects, connected services and draft retention.',
    terms: 'privacy data overview storage space disk cache browser draft recovery artifact retention delete remove erase account clear history archive chats conversations cookies tracking tracker telemetry trash recycle bin crash reports export data import data' },
  // P7-2: personal API tokens + TOTP two-factor authentication.
  { id: 'security', category: 'privacy', label: 'Security', render: renderSecuritySection,
    description: 'Create scoped API tokens for scripts and turn on two-factor authentication.',
    terms: 'security secure encryption your sangam key base url compatible api tokens personal access token pat totp otp one time code one time password two factor two step verification 2fa mfa authenticator app recovery codes fingerprint biometric face unlock screen lock pin code model aliases permissions permission access control passkey auto lock active sessions signed in devices login history firewall idle timeout session timeout auto logout stay signed in remember me' },
  // P7-14: personal distribution — publish/embed/packages/annotation evals.
  { id: 'distribution', category: 'privacy', label: 'Sharing & distribution', render: renderDistributionSection,
    description: 'Publish pages, embed chat on your site, share agent/prompt/notebook packages, run annotation evals.',
    terms: 'share chat share publish page public link embed widget website agent prompt package annotation eval dataset thumbs correction collaborate invite team friend friends' },
];

// P7-UI-2 settings decomposition: the two worst categories split into
// named sub-sections behind a sub-nav instead of one concatenated
// scroll (Models & providers was 125 buttons / 18 headings). Landing
// shows one group; deep links, quick links and search land on the
// group that owns their section (search still spans everything).
const CATEGORY_GROUPS = {
  // P51B84-SETTINGS: groups in the order a person looks for things,
  // every section with a browse home (Telling you things had none —
  // search-only), and notification switches gathered in one group
  // instead of four categories.
  models: [
    { id: 'keys', label: 'Keys', sections: ['provider-keys', 'connectors'] },
    { id: 'catalog', label: 'All models', sections: ['default-models', 'model-catalog'],
      schemaKeys: ['defaultImageModel', 'systemModel', 'titleTagsPrompt'] },
    { id: 'local', label: 'Local models', sections: ['model-fit'] },
    { id: 'routing', label: 'Automatic choice', sections: ['routes', 'eval-tasks'] },
    { id: 'gateway', label: 'Gateway', sections: ['gateway'] },
    { id: 'diagnostics', label: 'Connection check', sections: ['doctor'] },
  ],
  general: [
    { id: 'personalization', label: 'You', sections: ['profile', 'language', 'personalization'] },
    { id: 'notifications', label: 'Notifications', sections: ['telling', 'gotify', 'notify-channels'],
      schemaKeys: ['notifyOnDone', 'notificationSound', 'whatsNewOnLogin', 'updateToasts'] },
    { id: 'presets', label: 'Presets', sections: ['presets', 'setup-presets'] },
    { id: 'backups', label: 'Backups', sections: ['backups'] },
    { id: 'basics', label: 'Opening & about', sections: ['about', 'shortcuts'],
      schemaKeys: ['landingMode', 'calendarDefaultView', 'filesDefaultSort', 'designPreviewWidth'] },
  ],
  // Round S-D: Privacy & Data was one ungrouped scroll, so opening
  // Sharing also rendered and fetched Data overview and Security
  // (three lazily-loaded backends competing cold — Sharing took
  // ~5-8 s to become usable measured in Chromium). One group per
  // job, like Models/General; search still lands on the owning
  // group, and every schema row keeps a browse home below.
  privacy: [
    { id: 'data', label: 'Your data', sections: ['privacy-overview'],
      schemaKeys: ['analyticsOptIn', 'filesFastSearch', 'emailFastSearch',
        'geolocationEnabled', 'homeLocation'] },
    { id: 'security', label: 'Security', sections: ['security'] },
    { id: 'sharing', label: 'Sharing', sections: ['distribution'] },
  ],
};
// FIX13-UISET: the two long categories were one ungrouped scroll
// (Chat 63 rows, Appearance 36) — every control in a deliberate
// group under a plain heading, common things first, developer
// depth last. Keys only; no setting added, removed or re-valued.
const ROW_GROUPS = {
  // P51B84-SETTINGS: how chat looks lives in Design your Sangam;
  // Chat keeps how chat behaves. Appearance rows are only the
  // details Design does not cover (your own fonts, panel sizes,
  // your own background image, banner) — no key twice.
  chat: [
    ['New chats & replies', ['defaultMode', 'accountSystemPrompt', 'temporaryChatByDefault',
      'showThinking', 'defaultTemperature', 'defaultMaxTokens']],
    ['Message box', ['composerSendKey', 'composerPlaceholder']],
    ['Reading & copying', ['chatColumnWidth', 'renderAssistantMarkdown', 'renderUserMarkdown',
      'autoScrollResponses', 'copyMessageFormat', 'copyFormattedText', 'autoCopyResponse',
      'keepFollowUpPrompts', 'insertFollowUpToInput']],
    ['Automatic helpers', ['titleAutoGeneration', 'tagsAutoGeneration',
      'followUpAutoGeneration', 'promptAutocomplete', 'customQuickActions']],
    ['Pasting & attaching', ['pasteLargeTextAsFile', 'pasteLargeTextThreshold',
      'imageCompression', 'imageMaxWidth']],
    // P51B85-C: developer depth last — top-p/repeat penalty used to
    // sit in the first group, ahead of the message box itself.
    ['Advanced reply tuning', ['defaultTopP', 'defaultFrequencyPenalty']],
  ],
  appearance: [
    ['Your own fonts', ['customFontFamily', 'displayFontFamily', 'monoFontFamily']],
    ['Panel sizes', ['sidebarWidth', 'panelWidth', 'inspectorWidth']],
    ['Banner & feedback', ['announcementBanner', 'announcementBannerType', 'hapticFeedback']],
  ],
};
// P51B115-C: schema rows floated headingless above the named
// sections in nine categories/groups (measured both widths) —
// the owner complaint in miniature: controls with no named place.
// Every row block now sits under one plain heading, like Chat and
// Appearance already did. Keyed by category, or category/group.
const ROW_HEADINGS = {
  'general/notifications': 'Notification switches',
  'general/basics': 'Opening choices',
  'models/catalog': 'Other model choices',
  writing: 'How replies are written',
  voice_output: 'Speaking & listening',
  knowledge: 'Memory & uploads',
  research: 'Web search choices',
  agents: 'Agent limits & approvals',
  'privacy/data': 'Data choices',
  devices: 'LAN access switches',
};
// P51B84-SETTINGS: no "Most used" shortcut list — it repeated seven
// sections that already live in the categories below, so the nav read
// as duplicates (owner 2026-12-21). One list; search at the top and
// the palette/profile shortcuts outside Settings still jump straight
// to a section.

// Search routes target the existing controls. Results never open a connection or submit a form.
const CUSTOM_CONTROLS = {
  about: [
    ['About Sangam', 'Version, credits and support links.', '[data-about-version]', 'version credits support help notices', true],
    ['Changelog', 'Recent changes to Sangam.', '[data-about-changelog]', 'changes release notes'],
    ['Documentation', 'Open the in-app documentation.', '[data-about-docs]', 'docs manual'],
    // RV-E: "feedback" led with Haptic feedback (vibrate); a
    // person reporting a problem needs About's support links.
    ['Send feedback', 'Report a problem or suggest an improvement — support links are in About Sangam.', '[data-about-version]', 'feedback report bug contact support problem suggestion'],
    // RAM-F: "getting started"/"tutorial"/"setup again" dead-ended;
    // setup runs once on first open — the honest path after that is
    // Documentation here plus connecting a model in Models.
    ['Getting started & setup again', 'The first-run setup runs once when Sangam first opens. After that, Documentation here explains Sangam, and connecting a free local model or a key is in Models & providers.', '[data-about-docs]', 'getting started tutorial setup again first time how to use guide learn beginner new user onboarding walkthrough tour'], 
  ],
  // P51B104-C: the gateway key's one search home is the Gateway
  // section below — listing it here too gave two results for one
  // key. The description also named provider/models/Chat, so every
  // key matched those three broad searches (and 'token').
  'provider-keys': [
    ['Ollama — no key needed', 'Free models on this computer. Choose or download one in Local models.',
      '[data-provider="ollama"]', 'ollama local free no key on this computer'],
    ...Object.entries(PROVIDER_KEY_LABELS)
      .filter(([id]) => id !== 'gateway').map(([id, label]) => [
      `${label} API key`, `API key for ${label} — needed to use ${label}.`,
      `input[data-provider="${id}"]`, 'credential',
    ]),
  ],
  connectors: [
    // RAH-B: "email password" / "app password" dead-ended; the
    // mailbox lives in the Email tool, not in Settings.
    ['Email account & app password', 'Connect a mailbox with its app password in the Email tool (Connect an email account) — there is no email password box in Settings. Gmail and Drive connections are in Connected services.',
      '[data-email-account-guide]', 'email app password mailbox imap smtp gmail connect account'],
  ],
  gateway: [
    ['Smart gateway server address', 'Set the server address Sangam uses to reach the gateway.', '[data-or-endpoint]', 'base URL server address endpoint'],
    ['Gateway access key', 'Set the key Sangam sends to the configured gateway.', '[data-or-key]', 'smart gateway API key credential'],
    ['Sync gateway models', 'Refresh the models listed by the gateway.', '[data-or-sync]'],
  ],
  routes: [
    ['Add routing rule', 'Choose a model for messages containing specific words.', '#routeAdd', 'match keyword'],
    ['Add model combo', 'Save an ordered list of models; a failed first model falls back to the next in the combo.', '#comboAdd', 'combination sequence'],
    ['Per-run cost cap', 'The cap excludes models whose estimated run cost exceeds it from preset selection. 0 = no limit.', '#routeCostCap', 'cost cap usd preset selection'],
    ['Context efficiency', 'Shrink long tool output, reuse an identical reply, keep the same model, brief a new model — with saved-token stats.', '#efficiencyToggles', 'cache compression shrink reuse identical reply context relay prompt cache'],
  ],
  doctor: [
    ['Review diagnostics', 'Review connection check results before copying or downloading.', '#docReviewDiag', 'copy download'],
  ],
  'model-fit': [
    ['Ollama and local models', 'Free models on this computer — download one, or check a local server is running.', '[data-fit-engines]', 'ollama local free download on this computer no money without internet offline data saver save data less internet low data'],
    ['Local model use case', 'Choose the kind of work a local model should handle.', '[data-fit-usecase]', 'task category'],
    ['Local model context limit', 'Filter recommendations by how much text the model can take in.', '[data-fit-context]', 'maximum context window'],
    ['Benchmark model', 'Measure the selected model’s response time on this Sangam instance.', '[data-fit-bench-model]', 'speed latency'],
    ['Allow remote benchmark', 'Allow the benchmark to use a cloud model, which may incur provider charges.', '[data-fit-allow-remote]'],
    ['Manage an Ollama model', 'Enter a model name to download or remove it.', '[data-fit-ollama-model]', 'install pull delete'],
  ],
  memory: [
    ['Open Memories in Knowledge', 'Review and manage what Sangam has saved about your conversations.', '[data-mem-open]', 'memory memories saved conversations', true],
  ],
  voice: [
    ['Voice for reading replies', 'Choose the voice Sangam uses to read messages aloud.', '[data-voice-select]', 'TTS speech playback text to speech read aloud reading aloud'],
    ['Automatically read replies aloud', 'Play each reply after it finishes.', '[data-voice-autospeak]', 'auto speak speech'],
    ['Local speech engine URL', 'Web address of a local speech engine on this machine or your private network.', '[data-voice-engine-url]', 'engine url address local speech voiceenginebaseurl'],
    ['Wake word', 'Not available yet — Sangam is not always listening.', '[data-voice-wakeword]', 'wake word hey sangam listening always'],
    ['Captions', 'There is no captions switch — dictated words land as text and replies stay as text, in Voice.', '[data-captions-guide]', 'captions caption subtitles subtitle captions size subtitle size hearing deaf hard of hearing'],
  ],
  'quality-preview': [
    // RV-E: "spellcheck"/"autocorrect" dead-ended; there is no
    // Sangam switch (the device keyboard/browser does it in the
    // message box), so say that plainly like Captions does.
    ['Spellcheck & autocorrect', 'There is no spellcheck switch in Sangam — your device keyboard or browser checks spelling in the message box. Writing cleanup checks a pasted draft here.', '[data-qp-input]', 'spellcheck spell check autocorrect autocapitalize grammar spelling'],
    ['Text for writing cleanup', 'Enter a draft to check for repeated phrases or preview edits.', '[data-qp-input]', 'paste sample lint'],
    ['Writing cleanup preview mode', 'Choose how much editing the preview suggests.', '[data-qp-mode]'],
  ],
  features: FEATURE_TOGGLES.map(([id, label, description]) => [
    `${label} feature`, description, `[data-feature="${id}"]`, 'enable disable toggle',
  ]),
  usage: [
    ['Usage date range', 'Choose how many days of requests, tokens and cost to show.', '#analyticsDays', 'period history'],
  ],
  budgets: [
    ['Daily budget limit', 'Daily stopping limit: refuse or ask before a call that would cross this daily USD limit.', '#budgetDailyHard', 'budget cap spend spending cost limit hard stopping daily currency rupees rupee inr dollar dollars money'],
    ['Monthly budget limit', 'Monthly stopping limit: refuse or ask before a call that would cross this monthly USD limit.', '#budgetMonthlyHard', 'budget cap spend spending cost limit hard stopping monthly currency rupees rupee inr dollar dollars money'],
    ['Save budgets', 'Save the budget limits and policies.', '#budgetSave', 'budget save'],
    // RAM-F: "premium"/"free plan"/"pricing" dead-ended (pricing
    // suggested "writing"); there is no Sangam subscription.
    ['Sangam price & free plan', 'Sangam itself has no premium plan or subscription — it is free on this computer, and a local model is free too. Only an online provider may charge for its models; the spending limits here cap that.', '#budgetDailyHard', 'premium free plan pricing price subscription paid upgrade pro upi payment method coupon referral'], 
  ],
  // P51B85-C: a preset is a bundle, not the setting itself — its
  // description mentioning voice/usage/theme made it a search hit
  // for those words, ahead of the one real place. Label-only match
  // (5th element); the description still shows in the result.
  presets: Object.entries(PRESETS).map(([id, { label, desc }]) => [
    `${label} preset`, desc, `[data-preset="${id}"]`, 'workspace defaults configuration', true,
  ]),
  'web-test': [
    ['Web search test query', 'Enter a sample query to test the configured search provider.', '[data-search-query]', 'sample test connection'],
  ],
  'theme-tokens': [
    ['Theme (Paper or Ink)', 'Light Paper, dark Ink, System, High contrast or OLED — in Design your Sangam.', '[data-design-key="theme"]', 'dark mode light mode light paper ink appearance look night night mode follow system system theme amoled white sepia dark mode schedule automatic dark sunset sunrise schedule'],
    // RAJ-F: "eye strain"/"blue light" dead-ended; honest
    // guide, no fake filter switch.
    ['Eye strain & blue light', 'There is no blue-light filter switch in Sangam — dark Ink, High contrast, larger text and Reduce motion here are the comfort controls, in Design your Sangam.', '[data-design-key="theme"]', 'eye strain blue light night light comfort eyes tired'],
    ['Accent colour', 'The accent used for controls and links — in Design your Sangam.', '[data-accent-picker]', 'color colour accent color accent colour swatch swatches'],
    ['Saved themes & ready looks', 'Save your whole look, or apply a ready one — in Design your Sangam.', '[data-saved-name]', 'saved themes presets look design'],
    // P51B94-C: friendly-editor keys (fontSize/reduceMotion/
    // codeTheme/codeLinesWrap) have no schema row, so search must
    // reach their Design controls directly — "code theme",
    // "syntax highlighting", "animation", "larger text" and
    // "word wrap" were measured dead ends.
    ['Text size', 'How large text is across Sangam — in Design your Sangam.', '[data-design-font-size]', 'font size text size larger increase decrease bigger smaller zoom zoom level magnifier magnification fontsize small large print tiny easy read reading low vision'],
    ['Reduce motion', 'Calm the interface: fewer and gentler animations — in Design your Sangam.', '[data-design-key="reduceMotion"]', 'animation animations motion reduce less flashing seizure epilepsy calm accessibility off stop disable'],
    ['Screen reader & accessibility', 'Sangam works with your device\u2019s screen reader — there is no switch to turn on. The honest guidance and the comfort controls are in Design your Sangam.', '[data-screen-reader-guide]', 'screen reader screenreader nvda jaws voiceover talkback blind hearing motor vision accessibility'],
    ['Larger touch areas', 'Bigger hit areas and stronger switch contrast — in Design your Sangam.', '[data-design-key="accessibilityMode"]', 'larger touch areas accessibility mode hit areas tap target targets big buttons'],
    ['Colour vision (colour-blind friendly)', 'Red-green or blue-yellow friendly status colours — in Design your Sangam.', '[data-design-key="colourVision"]', 'colour vision color vision colour blind color blind colourblind colorblind colorblind mode deuteranopia protanopia tritanopia red green accessibility easy read reading'],
    ['Code colours', 'Colour scheme for code and syntax highlighting — in Design your Sangam.', '[data-design-key="codeTheme"]', 'code theme syntax highlighting color colour colors colours'],
    ['Wrap long code lines', 'Wrap long code lines instead of scrolling sideways — in Design your Sangam.', '[data-design-key="codeLinesWrap"]', 'word wrap line wrap code lines long lines'],
    ['Reset design to Sangam default', 'Undo your design choices and return to the Sangam look — in Design your Sangam.', '[data-appearance-reset-all]', 'reset default look design undo'],
    // P51B104-C: friendly Design controls search must reach
    // directly — 'show attach', 'message actions', 'sidebar starts
    // open', 'recent chats' and 'home' were measured dead ends, and
    // background/sidebar/panel/tab bar/message box only found the
    // generic Design section beside the one specific place.
    ['Interface size', 'Make everything on screen bigger or smaller — in Design your Sangam.', '[data-design-ui-scale]', 'interface size zoom magnifier bigger smaller scale uiscale buttons button touch target'],
    // RAM-F: "bold text" dead-ended; no bold switch — honest guide.
    ['Bold text', 'There is no bold-text switch in Sangam — larger text and Interface size here make words easier to read, in Design your Sangam.', '[data-design-font-size]', 'bold text thicker font weight heavy letters'],
    ['Font family', 'Interface font: Sangam, System or Serif, with letter and line spacing beside it — in Design your Sangam.', '[data-design-key="fontFamily"]', 'font family serif system fontfamily dyslexia dyslexic'],
    ['Line spacing', 'Space between lines of text — in Design your Sangam.', '[data-design-key="lineHeight"]', 'line spacing height lineheight'],
    ['Letter spacing', 'Space between letters — in Design your Sangam.', '[data-design-key="letterSpacing"]', 'letter spacing letterspacing'],
    ['Spacing (density)', 'How much space sits between things — in Design your Sangam.', '[data-design-key="density"]', 'spacing density compact roomy'],
    ['Corner style', 'How rounded buttons and cards look — in Design your Sangam.', '[data-design-key="cornerStyle"]', 'corner style corners rounded sharp cornerstyle'],
    ['Message actions', 'Copy, Regenerate and friends under each message — in Design your Sangam.', '[data-design-key="messageActionsVisibility"]', 'message actions copy regenerate visibility messageactionsvisibility'],
    ['Attach button', 'Show or hide the attach button beside the message box — in Design your Sangam.', '[data-design-key="composerShowAttach"]', 'show attach button hide attachment file composershowattach'],
    ['Message box', 'Message box size, corners, see-through, tint and buttons — in Design your Sangam.', '[data-design-key="composerSize"]', 'message box composer size buttons translucent glass composersize'],
    ['Sidebar controls', 'Open chats and artifacts from the window edges or just the buttons.', '[data-design-key="sidebarHover"]', 'automatic sidebar hover manual edge artifacts preview sidebarhover'],
    ['Sidebar starts open', 'Open the sidebar when Sangam starts on a wide screen — in Design your Sangam.', '[data-design-key="sidebarStartsOpen"]', 'sidebar starts open closed hide collapse sidebarstartsopen'],
    ['Tab bar look', 'See-through, Solid bar or Soft colour tint at the top — in Design your Sangam.', '[data-tabbar-style]', 'tab bar look style see-through translucent glass solid tint tabbarstyle'],
    ['Side panel position', 'Which side of the chat the panel opens on — in Design your Sangam.', '[data-design-key="panelSide"]', 'side panel position left right panelside left handed one hand one handed reach thumb'],
    ['Background strength', 'How strongly the background artwork shows — in Design your Sangam.', '[data-design-bg-strength]', 'background strength opacity chatbackgroundopacity'],
    ['Background shows', 'Background artwork everywhere, or only in chat — in Design your Sangam.', '[data-design-key="backgroundScope"]', 'background shows everywhere only chat scope backgroundscope'],
    ['Welcome greeting & artwork', 'Namaste greeting, artwork and daily shloka on the welcome screen — in Design your Sangam.', '[data-design-key="welcomeGreeting"]', 'welcome greeting namaste shloka artwork welcomegreeting'],
    ['Recent chats on Home', 'How many recent chats Home lists — in Design your Sangam.', '[data-design-key="homeRecentChats"]', 'home recent chats homerecentchats'],
    ['Export theme', 'Download your current look as a theme — in Design your Sangam.', '[data-export-current-download]', 'export theme download look'],
    ['Import theme', 'Bring back a theme you saved — in Design your Sangam.', '[data-import-file-btn]', 'import theme look'],
  ],
  // P51B104-C: Make Sangam yours controls by name — export/import
  // there read as a second generic result beside Export settings,
  // and location/css/variables only found the whole section.
  personalization: [
    ['Export your data', 'Download my data: your settings and your chats in one file. Importing restores settings and personalization only.', '[data-p-export]', 'export your data download my data export chats export conversations export history download chats backup chats', true],
    ['Import your data', 'Import a my-data file to restore settings and personalization.', '[data-p-import]', 'import your data restore my data import chats import conversations restore chats bring back chats chatgpt claude gemini migrate transfer another app', true],
    ['Your variables', 'Reusable values for your prompts, like city and role.', '[data-p-vars]', 'variables reusable prompts uservariables'],
    ['Your words for buttons', 'Rename core buttons.', '[data-p-label]', 'words buttons rename labels labeloverrides'],
    ['Folder defaults', 'Default model and wording per chat folder.', '[data-p-folders]', 'folder defaults folders folderdefaults'],
    ['Your + menu', 'Start here list and hidden features in the + menu.', '[data-p-picker-add]', 'plus menu start here hide features picker'],
    ['Your own styling (CSS)', 'Optional styling for your screen only.', '[data-p-css]', 'css styling custom style customcss'],
    ['My location', 'Place text used for your location in prompts.', '[data-p-location]', 'location place city geolocation homelocation'],
    // RAI-F: "location permission" dead-ended beside the real
    // location control.
    ['Location permission', 'Sangam only uses your location when you press the button here, and stores it coarse — or type your place instead. The permission itself is your browser or device setting.',
      '[data-p-location]', 'location permission gps allow location'],
    ['Follow-up suggestions wording', 'Wording for follow-up chips.', '[data-p-followup]', 'follow-up suggestions wording followupprompt'],
    ['Autocomplete wording', 'Wording for ghost-text completion.', '[data-p-autocomplete]', 'autocomplete wording ghost autocompleteprompt'],
  ],
  distribution: [
    ['Unpublish a page or widget', 'Revoke published page links and embedded widgets, in Sharing & distribution.', '[data-revoke-all]', 'unpublish private revoke published page widget embed stop sharing'],
    ['Export package', 'Export a shared package.', '[data-pkg-export]', 'export package'],
    ['Import package', 'Import a shared package.', '[data-pkg-import]', 'import package'],
  ],
  'privacy-overview': [
    // RAH-B: "camera" dead-ended; there is no camera switch —
    // the honest guide (captions/spellcheck pattern).
    ['Camera', 'There is no camera switch in Sangam — attach a photo with the attach button beside the message box (on a phone it can open your camera), and camera permission itself is your browser or device setting, in Data overview.',
      '[data-camera-guide]', 'camera photo picture permission webcam qr scanner take photo selfie'],
    // RAI-F: "microphone permission" / "notification
    // permission" dead-ended; honest guides like camera.
    ['Microphone permission', 'There is no microphone permission switch in Sangam — your browser or device asks when you first dictate, and you can change it in its site settings. Dictation itself is in Voice; the guidance is in Data overview.',
      '[data-camera-guide]', 'microphone permission mic permission allow microphone'],
    ['Notification permission', 'There is no notification permission switch in Sangam — your browser or device controls whether Sangam may notify you, in its site settings. What Sangam tells you is in Telling you things; the guidance is in Data overview.',
      '[data-camera-guide]', 'notification permission notifications permission allow notifications'],
    // RAH judge: bluetooth / video call dead-ended; honest
    // guides like camera (no such switch in Sangam).
    ['Bluetooth', 'There is no Bluetooth switch in Sangam — pairing a phone uses your Wi-Fi network (Devices & LAN access), and Bluetooth itself is your device setting, in Data overview.',
      '[data-camera-guide]', 'bluetooth pair wireless headset earbuds headphones earphone earphones noise cancellation background noise'],
    ['Video call', 'Sangam has no video-call switch — voice recording and playback are in Voice, and camera permission is your browser or device setting, in Data overview.',
      '[data-camera-guide]', 'video call calling camera meeting zoom'],
    // RAI-B: "microphone/location/notification permission"
    // dead-ended; device permissions are not Sangam switches.
    ['Device permissions', 'Microphone, camera, location, notification, storage and file permission are your browser or device settings — there is no permission switch in Sangam. Voice recording is in Voice, folders you choose to share are in Agents & safety, and the honest guide is in Data overview.',
      // RAN judge: "storage permission" / "file permission"
      // dead-ended beside the other device permissions.
      '[data-device-permission-guide]', 'device permission permissions microphone mic camera location notification notifications allow access browser storage permission file permission'],
    // RAI judge: printer/autofill/password manager dead-ended;
    // honest guides like camera (device/browser settings).
    ['Printer', 'There is no printer switch in Sangam — printing uses your browser or device print dialog, and your printer itself is a device setting, in Data overview.',
      '[data-camera-guide]', 'printer print printing'],
    ['Autofill & password manager', 'There is no autofill or password manager switch in Sangam — your browser or device fills saved passwords, and your Sangam password itself is in Profile & password.',
      '[data-camera-guide]', 'autofill auto fill password manager saved passwords'],
    // RAJ-B: "auto save" led to the autofill guide ("saved"
    // prefix-matched "save"); drafts/chats save by themselves.
    ['Auto-save', 'There is no auto-save switch in Sangam — chats and your typed draft save by themselves on this device, and draft recovery is in Data overview.',
      '[data-camera-guide]', 'auto save autosave automatic saving draft recovery'],
    // RAJ-B: "private mode" dead-ended, then led to public-link
    // review; the private mode a beginner means is temporary chat.
    ['Private mode (temporary chat)', 'Private mode in Sangam is a temporary (no-save) chat — start one from the Temporary button in chat, or make new chats temporary by default in Chat settings. This guide is in Data overview.',
      '[data-camera-guide]', 'private mode temporary incognito no save guest'],
    // RAK-B: "battery" dead-ended; honest guide, no fake switch.
    ['Battery', 'There is no battery switch in Sangam — a local model uses this computer like any app, and your device battery settings own power saving. What Sangam tells you is in Telling you things; this guide is in Data overview.',
      // RAN judge: "power saver" / "battery saver" dead-ended.
      '[data-camera-guide]', 'battery power saving saver drain charge data saver power saver battery saver'],
    // RAN-B: "guest" dead-ended; there is no guest mode.
    ['Guest mode', 'There is no guest mode in Sangam — a chat that saves nothing is a temporary chat (the Temporary button in chat), and letting someone else use this computer safely means signing out in Profile & password. This guide is in Data overview.',
      '[data-camera-guide]', 'guest visitor anonymous without account someone else'],
    // RAL-F: "gesture"/"swipe"/"mouse speed" dead-ended; honest
    // guide, no fake switch (device owns pointer settings).
    ['Mouse, touchpad & gestures', 'There is no mouse, touchpad or gesture switch in Sangam — pointer speed, scrolling and swipe gestures are your device settings. Sangam using your mouse and keyboard with your approval is Computer control, in Agents & safety; this guide is in Data overview.',
      '[data-camera-guide]', 'gesture swipe mouse speed scroll speed touchpad trackpad double click right click pointer'],
    // RAM-F: beginner words that dead-ended or misled (delete
    // chats led to public links, full screen to panel width).
    ['Delete, clear or archive chats', 'There is no delete-all switch in Settings — delete or archive one chat from its menu in the chat list (long-press or right-click it), and archived chats live under Filters in the chat search. This guide is in Data overview.',
      '[data-camera-guide]', 'delete chats clear chats archive chats remove conversation history erase chats'],
    ['Storage full & free space', 'How much room Sangam data takes, and what you can clear, is in Data overview — backups and exports you made yourself are separate files you can move or delete.',
      '[data-camera-guide]', 'storage full free space disk full space full free up space disk usage trash can recycle bin storage usage cleanup clean up'],
    ['Print or export a chat as PDF', 'There is no print switch in Settings — open the chat, then Export current chat (in the command palette) saves it as PDF, Markdown, text or JSON, and your browser print dialog prints the page. This guide is in Data overview.',
      '[data-camera-guide]', 'print chat export pdf save chat pdf download chat'],
    ['Kids, parental control & safe search', 'There is no parental-control or safe-search switch in Sangam — content filters you set yourself are in Agents & safety (Your actions & filters), and a child\u2019s device controls stay with the device. This guide is in Data overview.',
      '[data-camera-guide]', 'kids parental control safe search children child safety family'],
    ['Full screen, landscape & keep screen on', 'There is no full-screen, landscape or keep-screen-on switch in Sangam — rotation, screen timeout and full screen are your browser or device settings; installing Sangam as an app is in Devices & LAN access. This guide is in Data overview.',
      '[data-camera-guide]', 'fullscreen full screen landscape rotate screen orientation keep screen on screen timeout wake lock stay awake split screen picture floating window always display auto rotate refresh rate'],
    // RAN-F: beginner words that dead-ended (device/display/
    // profile/browser-owned, or no such Sangam switch).
    ['Cast, hotspot, AirDrop, NFC & roaming', 'There is no cast, hotspot, AirDrop, NFC or roaming switch in Sangam — those are your device settings. Pairing a phone with Sangam over your Wi-Fi is in Devices & LAN access; this guide is in Data overview.',
      '[data-camera-guide]', 'cast tv hotspot airdrop nfc roaming nearby share'],
    ['Gallery, photos & flashlight', 'There is no gallery or flashlight switch in Sangam — attach a photo with the attach button beside the message box, and gallery permission and the flashlight are your device settings. This guide is in Data overview.',
      '[data-camera-guide]', 'gallery photos permission flashlight torch photo access'],
    ['Read receipts, typing & last seen', 'Sangam is for one person, so there are no read receipts, typing indicator, last-seen or online-status switches — nobody else sees your chats unless you share a link, and public links are reviewed here in Data overview.',
      '[data-camera-guide]', 'read receipts typing indicator last seen online status seen'],
    ['Download folder & default browser', 'There is no download-folder or default-browser switch in Sangam — downloads go where your browser saves them, and which browser opens links is your device setting. This guide is in Data overview.',
      '[data-camera-guide]', 'download folder where downloads go default browser open links'],
    ['Stickers & GIFs', 'There is no sticker or GIF switch in Sangam — you can attach a picture or GIF file with the attach button beside the message box. This guide is in Data overview.',
      '[data-camera-guide]', 'stickers gif sticker'],
    // RAN judge: focus/reading/eye/cursor/transparency/
    // ringtone/blocklist/dictionary words dead-ended; honest
    // guides naming the device/browser owner or the real
    // Sangam place, no fake switch.
    ['Focus mode & reading mode', 'There is no focus mode or reading mode switch in Sangam — focus mode is your device setting, reading mode is your browser or device, and quiet hours in Telling you things hold non-urgent tellings. This guide is in Data overview.',
      '[data-camera-guide]', 'focus mode reading mode concentration reader'],
    ['Eye comfort & blue light', 'There is no eye comfort or blue light switch in Sangam — those are your device display settings. Sangam\u2019s own theme and colours are in Appearance; this guide is in Data overview.',
      '[data-camera-guide]', 'eye comfort blue light night light eye strain'],
    ['Cursor size & pointer size', 'There is no cursor size or pointer size switch in Sangam — pointer size and speed are your device accessibility settings. This guide is in Data overview.',
      '[data-camera-guide]', 'cursor size pointer size mouse pointer bigger cursor large cursor'],
    ['Transparency & blur', 'There is no transparency or blur switch in Sangam — background artwork choices are in Appearance, and window transparency is your device setting. This guide is in Data overview.',
      '[data-camera-guide]', 'transparency transparent blur glass frosted'],
    ['Ringtone & notification sound', 'There is no ringtone or notification sound switch in Sangam — sounds are your browser or device settings, and what Sangam tells you is in Telling you things. This guide is in Data overview.',
      '[data-camera-guide]', 'ringtone notification sound alert sound message tone'],
    ['Blocklist, allowlist & blocked sites', 'There is no blocklist, allowlist or blocked-sites switch for browsing in Sangam — blocked sites are your browser or device controls, and filters you set yourself are in Agents & safety. This guide is in Data overview.',
      '[data-camera-guide]', 'blocklist allowlist blocked sites block site whitelist blacklist'],
    ['Dictionary & spell check', 'There is no dictionary or spell check switch in Sangam — spell check and your personal dictionary are your browser or device keyboard settings. This guide is in Data overview.',
      '[data-camera-guide]', 'dictionary spell check spelling autocorrect keyboard'],
    // RAO-F: beginner words that dead-ended (device/display/
    // accessibility/browser-owned, or no such Sangam switch).
    ['Screen recording & record screen', 'There is no screen-recording switch in Sangam — recording your screen is your device or browser tool. Sangam using your screen with your approval is Computer control, in Agents & safety; this guide is in Data overview.',
      '[data-camera-guide]', 'screen recording record screen capture screen'],
    ['Invert colours & colour filters', 'There is no invert-colours switch in Sangam — invert and colour filters are your device accessibility settings. Sangam\u2019s own colour-vision friendly colours are in Design your Sangam; this guide is in Data overview.',
      '[data-camera-guide]', 'invert colours invert colors colour filter color filter grayscale greyscale'],
    ['Flash alerts, mono audio & hearing aids', 'There is no flash-alerts, mono-audio or hearing-aid switch in Sangam — those are your device accessibility settings. Captions guidance and voice choices are in Voice; this guide is in Data overview.',
      '[data-camera-guide]', 'flash alerts mono audio hearing aid hearing aids live listen sound recognition'],
    ['Voice control, switch control & eye tracking', 'There is no voice-control, switch-control or eye-tracking switch in Sangam — those are your device accessibility settings, and Sangam works with them. Dictation itself is in Voice; this guide is in Data overview.',
      '[data-camera-guide]', 'voice control switch control eye tracking head pointer dwell assistive touch'],
    ['Sticky keys, slow keys & caps lock', 'There is no sticky-keys, slow-keys or caps-lock switch in Sangam — keyboard accessibility is your device setting. Sangam\u2019s own keyboard shortcuts are listed in Documentation; this guide is in Data overview.',
      '[data-camera-guide]', 'sticky keys slow keys caps lock bounce keys mouse keys full keyboard access'],
    ['Scrolling, pinch zoom & tap to click', 'There is no natural-scrolling, pinch-zoom, tap-to-click or scroll-direction switch in Sangam — pointer and touchpad behaviour is your device setting. This guide is in Data overview.',
      '[data-camera-guide]', 'natural scrolling pinch zoom tap click scroll direction three finger drag lock'],
    ['Airplane mode, SIM & mobile data', 'There is no airplane-mode, SIM or mobile-data switch in Sangam — those are your phone settings. Pairing a phone over your Wi-Fi is in Devices & LAN access; this guide is in Data overview.',
      '[data-camera-guide]', 'airplane mode aeroplane mode sim card mobile data cellular'],
    ['Software update, restart & shutdown', 'There is no software-update, restart or shutdown switch in Sangam — updating and restarting are your device settings. Sangam\u2019s version and recent changes are in About Sangam; this guide is in Data overview.',
      '[data-camera-guide]', 'software update system update restart shutdown reboot power off'],
    ['Passcode & profile picture', 'There is no passcode switch in Sangam — your device lock owns its passcode, and your Sangam password and profile picture (avatar photo) are in Profile & password. This guide is in Data overview.',
      '[data-camera-guide]', 'passcode profile picture avatar photo pin code'],
    // RAQ judge: more beginner words that dead-ended; honest
    // guides naming the device/browser owner or real place.
    ['Wi-Fi, Bluetooth pairing & hotspot password', 'There is no Wi-Fi, Bluetooth-pairing or hotspot switch in Sangam — those passwords and pairings are your device settings. Pairing a phone with Sangam over Wi-Fi is in Devices & LAN access; this guide is in Data overview.',
      '[data-camera-guide]', 'wifi password hotspot password bluetooth pairing pair device'],
    ['Private browsing & downloads folder', 'Private browsing is your browser\u2019s incognito mode; a Sangam chat that saves nothing is a temporary chat. Downloads go to your browser\u2019s downloads folder — there is no download-location switch in Sangam. This guide is in Data overview.',
      '[data-camera-guide]', 'private browsing incognito mode downloads folder download location'],
    ['Auto update, sync & cleanup', 'There is no auto-update, cloud-sync or disk-cleanup switch in Sangam — updates, sync settings and storage cleanup are your device or browser settings. Sangam backups are in Backups; this guide is in Data overview.',
      '[data-camera-guide]', 'auto update automatic updates cloud sync sync settings disk cleanup storage cleanup'],
    ['Privacy: microphone, camera, location & ads', 'Microphone, camera and location permission are your browser or device privacy settings, and ad tracking is your browser or device choice — there is no such switch in Sangam. This guide is in Data overview.',
      '[data-camera-guide]', 'microphone privacy camera privacy location privacy location permission ad tracking personalized ads'],
    ['VPN, proxy, DNS & roaming', 'There is no VPN, proxy, DNS or data-roaming switch in Sangam — those are your device or router settings. Pairing a phone over Wi-Fi is in Devices & LAN access; this guide is in Data overview.',
      '[data-camera-guide]', 'vpn settings proxy settings dns settings data roaming roaming'],
    ['Calls, blocked numbers & emergency', 'Call forwarding, voicemail, blocked numbers, spam calls, emergency SOS and medical ID are your phone settings — Sangam has no phone-call switch. This guide is in Data overview.',
      '[data-camera-guide]', 'call forwarding voicemail blocked numbers spam calls emergency sos medical id'],
    ['Narrator, display scaling & casting', 'Narrator and other screen readers, display scaling, multiple displays, casting and screen mirroring are your device settings — Sangam works with your screen reader, and its own text size is in Appearance. This guide is in Data overview.',
      '[data-camera-guide]', 'narrator screen reader display scaling multiple displays cast screen screen mirroring'],
    ['Vibration, silent mode & other apps', 'Vibration and silent mode are your device settings. Sangam has no document-scanner, video-editor, ebook-reader, PDF-reader, file-manager, remote-desktop, screen-recorder or voice-recorder switch — files and documents you attach open in chat, and dictation is in Voice. This guide is in Data overview.',
      '[data-camera-guide]', 'vibration silent mode document scanner video editor ebook reader pdf reader file manager remote desktop screen recorder voice recorder'],
    ['Location history & search history', 'There is no location-history or search-history switch in Sangam — Sangam stores location only coarse when you press the button, and your chats are in the chat list. What Sangam keeps is in Data overview.',
      '[data-camera-guide]', 'location history search history activity history watch history'],
    ['Recently deleted & cloud backup', 'There is no recently-deleted bin or cloud-backup switch in Sangam — deleted chats are gone unless you have a backup, and backups you make yourself are in Backups. This guide is in Data overview.',
      '[data-camera-guide]', 'recently deleted cloud backup trash recycle bin auto backup'],
    ['Notification history, snooze & badge count', 'There is no notification-history, snooze or badge-count switch in Sangam — those are your browser or device settings, and what Sangam tells you (with quiet hours) is in Telling you things. This guide is in Data overview.',
      '[data-camera-guide]', 'notification history snooze badge count app badge scheduled summary'],
    ['Brightness, display size & underline links', 'There is no adaptive-brightness, display-size or underline-links switch in Sangam — brightness and display size are your device settings. Sangam\u2019s own text size and theme are in Appearance; this guide is in Data overview.',
      '[data-camera-guide]', 'adaptive brightness auto brightness display size underline links brightness'],
    ['Equalizer, spatial audio & Dolby', 'There is no equalizer, spatial-audio or Dolby switch in Sangam — sound shaping is your device or headphone setting. Voice playback choices are in Voice; this guide is in Data overview.',
      '[data-camera-guide]', 'equalizer spatial audio dolby bass treble audio balance'],
    ['Barcode, compass, developer options & DNS', 'There is no barcode, compass, developer-options or DNS switch in Sangam — those are your device settings, and scanning the pairing QR code uses your phone camera. Pairing is in Devices & LAN access; this guide is in Data overview.',
      '[data-camera-guide]', 'barcode compass developer options usb debugging dns private relay'],
    // RAO judge: beginner words that dead-ended (device/
    // browser-owned, or no such Sangam switch).
    ['Pin lock, sleep timer & always-on display', 'There is no pin-lock, sleep-timer or always-on-display switch in Sangam — your device lock and display settings own those. Your Sangam password is in Profile & password; this guide is in Data overview.',
      '[data-camera-guide]', 'pin lock sleep timer always on display lock screen timeout'],
    ['Predictive text, swipe typing & clipboard', 'There is no predictive-text, swipe-typing or clipboard switch in Sangam — your device keyboard owns typing suggestions and the clipboard. This guide is in Data overview.',
      '[data-camera-guide]', 'predictive text swipe typing clipboard keyboard suggestions glide typing'],
    ['Screen mirror, AirPlay & Chromecast', 'There is no screen-mirror, AirPlay, Chromecast or Miracast switch in Sangam — casting is your device or browser tool. Pairing a phone over Wi-Fi is in Devices & LAN access; this guide is in Data overview.',
      '[data-camera-guide]', 'screen mirror airplay chromecast miracast cast mirror display'],
    ['Clear cache, uninstall & app update', 'There is no clear-cache, uninstall, install-app or app-update switch in Sangam — those are your device or browser settings. Sangam version and changes are in About Sangam; this guide is in Data overview.',
      '[data-camera-guide]', 'clear cache uninstall install app app update developer mode clear data'],
    ['Battery health & charging', 'There is no battery-health or charging switch in Sangam — battery health, fast charging and wireless charging are your device settings. This guide is in Data overview.',
      '[data-camera-guide]', 'battery health charging fast charging wireless charging charge limit'],
    ['Find my device, lost mode & secure folder', 'There is no find-my-device, lost-mode, remote-wipe or secure-folder switch in Sangam — those are your device account settings. Paired phones are managed in Devices & LAN access; this guide is in Data overview.',
      '[data-camera-guide]', 'find my device lost mode remote wipe secure folder find phone'],
    ['Private DNS, IPv6 & network addresses', 'There is no private-DNS, IPv6, MAC-address, IP-address or hostname switch in Sangam — network settings are your device or router settings. This guide is in Data overview.',
      '[data-camera-guide]', 'private dns ipv6 mac address ip address hostname network settings'],
    ['Sync, backup & transfer data', 'There is no contacts-sync, photo-backup, chat-backup, transfer-data or download-data switch in Sangam — Sangam backups are in Backups, and exporting your data is in Make Sangam yours. This guide is in Data overview.',
      '[data-camera-guide]', 'contacts sync photo backup drive backup whatsapp backup chat backup transfer data move data download data delete data erase data'],
    ['Recovery phone, security question & connected apps', 'Sangam has no recovery-phone or security-question fields, and no connected-apps list — your password and two-factor code are in Profile & password and Security. This guide is in Data overview.',
      '[data-camera-guide]', 'recovery phone security question connected apps third party access app permissions site permissions'],
    ['Cookies, history, search engine & reader mode', 'There is no clear-cookies, browsing-history, download-history, search-engine, homepage, new-tab, reading-list, reader-mode or lite-mode switch in Sangam — those are your browser settings. Your chats are in the chat list; this guide is in Data overview.',
      '[data-camera-guide]', 'clear cookies browsing history download history search engine homepage new tab reading list offline pages lite mode reader mode'],
    ['Speech to text & audio description', 'Dictation (speech to text) is in Voice; there is no audio-description switch in Sangam — that is your device accessibility setting. This guide is in Data overview.',
      '[data-camera-guide]', 'speech to text audio description hearing loop tty rtt dictate dictation'],
    ['Picture in picture, split screen & rotation', 'There is no picture-in-picture, split-screen, multi-window, desktop-mode, tablet-mode or rotation-lock switch in Sangam — window and rotation behaviour is your device or browser setting. This guide is in Data overview.',
      '[data-camera-guide]', 'picture in picture split screen multi window desktop mode tablet mode rotation lock zoom gesture reachability'],
    ['Resolution, HDR & Dolby Atmos', 'There is no resolution, HDR, Dolby Vision, Dolby Atmos, spatial-sound or adaptive-sync switch in Sangam — display and sound quality are your device settings. This guide is in Data overview.',
      '[data-camera-guide]', 'resolution hdr dolby vision dolby atmos spatial sound stereo adaptive sync refresh rate'],
    ['App drawer, launcher & quick settings', 'There is no app-drawer, launcher, gesture-navigation, taskbar, status-bar, quick-settings or control-centre switch in Sangam — those are your device home-screen settings. This guide is in Data overview.',
      '[data-camera-guide]', 'app drawer icon pack launcher gesture navigation button navigation taskbar dock menu bar status bar navigation bar notification shade quick settings control centre control center'],
    // RAP-F: beginner words that dead-ended (device/display/
    // browser-owned, or no such Sangam switch).
    ['Screensaver & screen sleep', 'There is no screensaver switch in Sangam — screensaver, screen sleep and lock-screen timing are your device display settings. Sangam\u2019s own background artwork is in Appearance; this guide is in Data overview.',
      '[data-camera-guide]', 'screensaver screen saver lock screen display sleep screen off'],
    ['Gaming mode & frame rate', 'There is no gaming-mode or frame-rate switch in Sangam — game mode, frame rate and performance mode are your device settings. This guide is in Data overview.',
      '[data-camera-guide]', 'gaming mode game mode frame rate fps performance mode'],
    ['Second screen & external monitor', 'There is no second-screen switch in Sangam — extended display and dual monitors are your device display settings. This guide is in Data overview.',
      '[data-camera-guide]', 'second screen extended display dual monitor external monitor multiple display monitors'],
    ['Calculator & unit converter', 'There is no calculator switch in Settings — ask Sangam in chat to calculate or convert units, and it does the maths there. This guide is in Data overview.',
      '[data-camera-guide]', 'calculator calculate unit converter convert units currency converter maths math'],
    ['Default app & open with', 'There is no default-app or open-with switch in Sangam — which app opens a file is your device setting. This guide is in Data overview.',
      '[data-camera-guide]', 'default app open with file association default apps always open'],
    ['Startup, background apps & task manager', 'There is no startup-apps, background-apps or task-manager switch in Sangam — those are your device settings. This guide is in Data overview.',
      '[data-camera-guide]', 'startup apps background apps task manager start up system monitor running apps'],
    ['Drivers, firmware & BIOS', 'There is no drivers, firmware or BIOS switch in Sangam — driver updates and firmware are your device settings. This guide is in Data overview.',
      '[data-camera-guide]', 'drivers driver update firmware bios uefi graphics driver sound driver'],
    ['Microphone, camera & speaker test', 'There is no microphone, camera or speaker test switch in Sangam — dictation itself is in Voice, and device tests are your browser or device settings. This guide is in Data overview.',
      '[data-camera-guide]', 'microphone test camera test speaker test mic test webcam test sound test'],
    ['Stylus, pen & drawing tablet', 'There is no stylus or drawing-tablet switch in Sangam — pen settings are your device settings, and Sangam works with your pen like a mouse. This guide is in Data overview.',
      '[data-camera-guide]', 'stylus pen drawing tablet graphics tablet handwriting pen'],
    ['Smartwatch & wearables', 'There is no smartwatch switch in Sangam — pairing a watch or fitness tracker is your phone setting. Pairing a phone with Sangam is in Devices & LAN access; this guide is in Data overview.',
      '[data-camera-guide]', 'smartwatch smart watch wearables fitness tracker watch pairing'],
    ['Health, steps & sleep tracking', 'There is no health, step-counter or sleep-tracking switch in Sangam — health data stays with your device or watch app. This guide is in Data overview.',
      '[data-camera-guide]', 'health data step counter heart rate sleep tracking steps fitness'],
    ['Screen time, app timer & child lock', 'There is no screen-time, app-timer or child-lock switch in Sangam — those are your device controls, and filters you set yourself are in Agents & safety. This guide is in Data overview.',
      '[data-camera-guide]', 'screen time app timer child lock kids mode usage limits parental controls'],
    ['Offline & flight mode', 'There is no offline-mode or flight-mode switch in Sangam — those are your device settings. A local model keeps working with no internet; this guide is in Data overview.',
      '[data-camera-guide]', 'offline mode flight mode aeroplane mode airplane mode no internet'],
    ['Private folder, vault & folder lock', 'There is no private-folder, vault or folder-lock switch in Sangam — locked folders are your device setting. Folders you choose to share with Sangam are in Agents & safety; this guide is in Data overview.',
      '[data-camera-guide]', 'private folder hidden folder folder lock vault safe folder locked folder'],
    ['Speed test & network speed', 'There is no speed-test switch in Sangam — internet speed and ping are your network or browser tools. This guide is in Data overview.',
      '[data-camera-guide]', 'speed test network speed internet speed ping latency connection test'],
    ['Proxy, port forwarding & static IP', 'There is no proxy, port-forwarding or static-IP switch in Sangam — those are your device or router settings. This guide is in Data overview.',
      '[data-camera-guide]', 'proxy server port forwarding static ip dns server vpn server'],
    ['Work, study & exam mode', 'There is no work-mode, study-mode or exam-mode switch in Sangam — those are your device focus settings, and quiet hours in Telling you things hold non-urgent tellings. This guide is in Data overview.',
      '[data-camera-guide]', 'work mode study mode exam mode school mode'],
    // RAP judge: beginner device words that dead-ended
    // (device-owned, or no such Sangam switch).
    ['Location services & GPS', 'There is no location-services or GPS switch in Sangam — those are your device settings, and your browser asks before any site uses your location. This guide is in Data overview.',
      '[data-camera-guide]', 'location services gps location permission precise location'],
    ['About phone & device info', 'There is no about-phone page in Sangam — model, build and Android version are your device settings. This guide is in Data overview.',
      '[data-camera-guide]', 'about phone device info about device'],
    ['Erase all & factory reset', 'There is no erase-all or factory-reset switch in Sangam — that is your device setting and it wipes the device. Deleting your Sangam account is in Profile & password; this guide is in Data overview.',
      '[data-camera-guide]', 'erase all factory reset wipe device reset phone'],
    ['Pattern lock & screen lock', 'There is no pattern-lock or screen-lock switch in Sangam — those are your device settings. Your Sangam password is in Profile & password; this guide is in Data overview.',
      '[data-camera-guide]', 'pattern lock screen lock pin lock face unlock fingerprint lock'],
    ['Double tap & raise to wake', 'There is no double-tap or raise-to-wake switch in Sangam — wake gestures are your device settings. This guide is in Data overview.',
      '[data-camera-guide]', 'double tap raise to wake tap to wake wake screen gestures'],
    ['One hand mode', 'There is no one-hand-mode switch in Sangam — one-handed use is your device setting. This guide is in Data overview.',
      '[data-camera-guide]', 'one hand mode one-handed one handed reachability'],
    ['Dual apps & clone app', 'There is no dual-apps or clone-app switch in Sangam — cloned apps are your device setting. This guide is in Data overview.',
      '[data-camera-guide]', 'dual apps clone app parallel apps second account apps'],
    ['Digital wellbeing & app limits', 'There is no digital-wellbeing or app-limits switch in Sangam — those are your device controls, and quiet hours in Telling you things hold non-urgent tellings. This guide is in Data overview.',
      '[data-camera-guide]', 'digital wellbeing app limits usage access screen usage wellbeing'],
    ['Install unknown apps', 'There is no install-unknown-apps switch in Sangam — allowing installs from outside your app store is your device setting. This guide is in Data overview.',
      '[data-camera-guide]', 'install unknown apps unknown sources sideload apk install'],
    ['Bootloader & root access', 'There is no bootloader or root-access switch in Sangam — those are device-level changes outside Sangam. This guide is in Data overview.',
      '[data-camera-guide]', 'bootloader root access unlock bootloader magisk custom rom'],
    ['Safe mode, diagnostics & hardware test', 'There is no safe-mode, diagnostics or hardware-test switch in Sangam — those are your device settings. This guide is in Data overview.',
      '[data-camera-guide]', 'safe mode diagnostics hardware test sensor test device test'],
    ['Battery percentage & adaptive battery', 'There is no battery-percentage or adaptive-battery switch in Sangam — battery display and saving are your device settings. This guide is in Data overview.',
      '[data-camera-guide]', 'battery percentage adaptive battery battery saver battery health charging'],
    ['Data limit & data warning', 'There is no data-limit or data-warning switch in Sangam — mobile data limits are your device settings. This guide is in Data overview.',
      '[data-camera-guide]', 'data limit data warning data usage mobile data limit'],
    ['VoLTE & Wi-Fi calling', 'There is no VoLTE or Wi-Fi-calling switch in Sangam — those are your phone and carrier settings. This guide is in Data overview.',
      '[data-camera-guide]', 'volte wifi calling vowifi hd voice calling'],
    ['5G, network mode & APN', 'There is no 5G, network-mode or APN switch in Sangam — those are your phone and carrier settings. This guide is in Data overview.',
      '[data-camera-guide]', '5g network mode apn preferred network mobile network 4g'],
    ['IMEI, serial & model number', 'There is no IMEI, serial-number or model-number page in Sangam — those are printed in your device settings. This guide is in Data overview.',
      '[data-camera-guide]', 'imei serial number model number device serial'],
    ['Build number, Android version & security patch', 'There is no build-number, Android-version or security-patch page in Sangam — those are your device settings. This guide is in Data overview.',
      '[data-camera-guide]', 'build number android version security patch software version kernel version'],
    // RAQ-F: beginner words that dead-ended (device/browser-
    // owned, or a real Sangam tool rather than a switch).
    ['Music, podcast & video player', 'There is no music-player, podcast or video-player switch in Sangam — making music, voice-overs and video is the Video & audio tool, and playing your files is your device or browser player. This guide is in Data overview.',
      '[data-camera-guide]', 'music podcast video player music player songs audio player movies'],
    ['To-do, habit & expense tracking', 'There is no to-do, habit or expense tracker switch in Sangam — ask Sangam in chat to keep a list, and reminders are set by asking too. Model spending limits are in Budgets; this guide is in Data overview.',
      '[data-camera-guide]', 'todo to do habit habits expense expenses spending tracker checklist task list'],
    ['Resume, essay & signature', 'There is no resume-builder, essay or signature switch in Sangam — ask in chat or use Create to write and edit the document, and signing is your document app or device. This guide is in Data overview.',
      '[data-camera-guide]', 'resume cv essay signature cover letter sign document'],
    ['Maps, navigation & traffic', 'There is no maps or navigation switch in Sangam — ask in chat for directions or traffic, and turn-by-turn navigation is your device maps app. This guide is in Data overview.',
      '[data-camera-guide]', 'maps navigation directions traffic route planner'],
    ['Photo editor & document scan', 'There is no photo-editor or document-scanner switch in Sangam — generating and repainting images is the Image tool, and a document photo can be attached with the attach button beside the message box. Scanning is your device camera app; this guide is in Data overview.',
      '[data-camera-guide]', 'photo editor edit photo document scan scanner scan document'],
    ['Spam, junk & unsubscribe', 'There is no spam-filter or unsubscribe switch in Sangam — spam filtering and unsubscribe links belong to your mailbox provider, and the Email tool sorts suspected spam for you. This guide is in Data overview.',
      '[data-camera-guide]', 'spam filter junk mail unsubscribe block sender'],
    ['eSIM, SD card & USB storage', 'There is no eSIM, SD-card or USB-storage switch in Sangam — those are your phone and computer settings. Folders you choose to share with Sangam are in Agents & safety; this guide is in Data overview.',
      '[data-camera-guide]', 'esim sd card usb storage memory card pendrive otg'],
    ['Keyboard layout & thesaurus', 'There is no keyboard-layout or thesaurus switch in Sangam — keyboard layouts are your device keyboard settings, and synonyms or antonyms are one chat message away. Reply language is in Language; this guide is in Data overview.',
      '[data-camera-guide]', 'keyboard layout thesaurus synonyms antonyms typing language'],
    ['Password generator', 'There is no password-generator switch in Sangam — a password manager on your device generates and saves strong passwords, and your Sangam password itself is in Profile & password. This guide is in Data overview.',
      '[data-camera-guide]', 'password generator generate password strong password random password'],
    // RAR-F: everyday words that dead-ended; honest guides
    // naming the real tool/chat/device home, no fake switch
    // and no promise of live data.
    ['YouTube, Spotify, shopping & hotel', 'There is no YouTube, Spotify, shopping or hotel switch in Sangam — ask in chat to compare, plan or draft, and the booking or playing itself stays in your browser or that app. This guide is in Data overview.',
      '[data-camera-guide]', 'youtube spotify shopping hotel recipe workout meditation call recording'],
    ['Cricket, stocks, crypto & prices', 'There is no live score or price ticker switch in Sangam — ask in chat and Sangam will search the web when a search provider is connected; without one it will say so plainly. This guide is in Data overview.',
      '[data-camera-guide]', 'cricket stock market bitcoin crypto gold price petrol'],
    ['Homework, timetable & attendance', 'There is no homework, timetable or attendance switch in Sangam — ask in chat for help with homework or to build a timetable, and keep lists by asking Sangam to remember them. This guide is in Data overview.',
      '[data-camera-guide]', 'homework timetable attendance'],
    ['Poem & joke', 'There is no poem or joke switch in Sangam — just ask in chat and Sangam will write one. This guide is in Data overview.',
      '[data-camera-guide]', 'poem joke'],
    // RAU-B: everyday trouble/file words that dead-ended;
    // honest guides naming the real place, no fake switch.
    ['Blank screen, white screen or stuck', 'There is no repair switch in Settings — reload the page first, and make sure Sangam is still running on this computer. The connection check in Doctor & diagnostics says what is reachable and how to fix it. This guide is in Data overview.',
      '[data-camera-guide]', 'blank screen white screen black screen stuck frozen hanging not opening loading forever screen blank'],
    ['Send a photo or file', 'There is no send switch in Settings — use the attach button beside the message box in chat to send a photo or file, then ask your question. This guide is in Data overview.',
      '[data-camera-guide]', 'send photo send file send picture upload photo share photo attach photo'],
    ['Excel, spreadsheet & Word document', 'There is no Excel or Word switch in Sangam — attach the spreadsheet or document with the attach button beside the message box and ask about it, or ask in chat or Create to make a table or document. This guide is in Data overview.',
      '[data-camera-guide]', 'excel spreadsheet word document docx xlsx sheet table document'],
    ['Diary & journal', 'There is no diary switch in Sangam — ask Sangam in chat to keep a diary note for today, or write it as a document in Create. This guide is in Data overview.',
      '[data-camera-guide]', 'diary journal daily diary personal diary'],
    ['GST, tax & government documents', 'There is no GST, income-tax, PAN, Aadhaar or passport switch in Sangam — ask in chat for explanations or draft letters, and the filing or applying itself stays on the government website. Never paste document numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'gst income tax pan card aadhaar passport'],
    // RAR judge: everyday words that dead-ended; honest
    // guides naming the real tool/chat/device home, no fake
    // switch and no promise of live data or booking.
    ['Train, flight & movie tickets', 'There is no ticket-booking switch in Sangam — ask in chat to compare or plan, and the booking itself stays in your browser or that app. This guide is in Data overview.',
      '[data-camera-guide]', 'train ticket flight ticket movie ticket'],
    ['Food delivery, grocery & cab', 'There is no food-delivery, grocery or cab switch in Sangam — ask in chat for a list or plan, and ordering or booking stays in your browser or that app. This guide is in Data overview.',
      '[data-camera-guide]', 'food delivery grocery cab taxi'],
    ['Horoscope & lottery', 'There is no horoscope or lottery switch in Sangam — just ask in chat, and treat any answer as entertainment, not a prediction. This guide is in Data overview.',
      '[data-camera-guide]', 'horoscope astrology lottery'],
    ['Loan, insurance & banking', 'There is no loan, insurance, mutual-fund, bank or credit-card switch in Sangam — ask in chat for explanations or calculations, and the applying or paying itself stays with your bank or provider. Never paste account numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'loan insurance mutual fund bank credit card'],
    ['Study help: plagiarism, citation & quiz', 'There is no plagiarism, citation, paraphrase, summarize, flashcard, quiz, syllabus, lecture or course switch in Sangam — ask in chat or use Create to write, check and study. This guide is in Data overview.',
      '[data-camera-guide]', 'plagiarism citation paraphrase summarize flashcard quiz syllabus lecture course'],
    ['Jobs, salary & investment', 'There is no internship, interview, salary or investment switch in Sangam — ask in chat to draft, practise or calculate, and applying or investing stays with the employer or provider. This guide is in Data overview.',
      '[data-camera-guide]', 'internship interview salary investment'],
    ['Recharge, broadband & electricity bill', 'There is no recharge, broadband, DTH or electricity-bill switch in Sangam — ask in chat for reminders or explanations, and paying stays in your provider app or website. This guide is in Data overview.',
      '[data-camera-guide]', 'recharge electricity bill broadband dth jio airtel'],
    // RAS-F: everyday words that dead-ended; honest guides
    // naming the real tool/chat/device home, no fake switch
    // and no promise of posting or live data.
    ['Instagram, Facebook & social media', 'There is no Instagram or Facebook switch in Sangam — ask in chat to draft a caption or post, and posting itself stays in that app. This guide is in Data overview.',
      '[data-camera-guide]', 'instagram facebook social media'],
    ['Presentation & slides', 'Presentations live in Create — open Slides there to build, present, or export as PowerPoint or PDF, or ask in chat to draft the outline first. This guide is in Data overview.',
      '[data-camera-guide]', 'presentation powerpoint slides'],
    ['Chess, puzzle, story & game', 'There is no chess, puzzle, story or game switch in Sangam — just ask in chat and Sangam will play, set a puzzle, or write a story with you. This guide is in Data overview.',
      '[data-camera-guide]', 'chess puzzle story game'],
    ['Biodata, marksheet & college documents', 'There is no biodata, marksheet, college or admit-card switch in Sangam — ask in chat to draft a biodata or explain a document you attach, and the official document itself stays with your college or board. Never paste document numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'biodata marksheet college admit card'],
    // RAS judge: everyday words that dead-ended; honest
    // guides naming the real chat/app/device home, no fake
    // switch and no promise of posting, booking or paying.
    ['WhatsApp, Telegram & messaging apps', 'There is no WhatsApp or Telegram switch in Sangam — ask in chat to draft a message, and sending itself stays in that app. This guide is in Data overview.',
      '[data-camera-guide]', 'whatsapp telegram'],
    ['Netflix, Amazon & Flipkart', 'There is no Netflix, Amazon or Flipkart switch in Sangam — ask in chat to compare or plan, and watching or buying itself stays in that app or your browser. This guide is in Data overview.',
      '[data-camera-guide]', 'netflix amazon flipkart'],
    ['Swiggy, Zomato, Ola, Uber & IRCTC', 'There is no Swiggy, Zomato, Ola, Uber or IRCTC switch in Sangam — ask in chat for a list or plan, and ordering or booking itself stays in that app. This guide is in Data overview.',
      '[data-camera-guide]', 'swiggy zomato ola uber irctc'],
    ['Voter ID, ration card & UPI apps', 'There is no voter, ration, UPI, Paytm, PhonePe or GPay switch in Sangam — ask in chat for explanations or draft letters, and applying or paying itself stays on the official service or app. Never paste document or account numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'voter ration upi paytm phonepe gpay'],
    ['School, wedding, birthday & festival', 'There is no school, wedding, birthday or festival switch in Sangam — ask in chat to plan, draft invitations, or keep lists by asking Sangam to remember them. This guide is in Data overview.',
      '[data-camera-guide]', 'school wedding birthday festival'],
    ['Prayer, yoga, medicine & doctor', 'There is no prayer, yoga, medicine or doctor switch in Sangam — ask in chat for a prayer, routine or explanation, and treatment itself stays with your doctor. This guide is in Data overview.',
      '[data-camera-guide]', 'prayer yoga medicine doctor'],
    ['Emergency, police & ambulance', 'In an emergency use your device phone to call local emergency services, police or an ambulance straight away — Sangam cannot call them for you. This guide is in Data overview.',
      '[data-camera-guide]', 'emergency police ambulance'],
    ['Camera, printer, TV & fridge', 'There is no camera, printer, TV or fridge switch in Sangam — those are your device settings, and ask in chat for help fixing or choosing one. This guide is in Data overview.',
      '[data-camera-guide]', 'camera printer tv fridge'],
    // RAT-F: everyday words that dead-ended; honest guides
    // naming the real chat/app/device home, no fake switch
    // and no promise of prediction, filing or downloading.
    ['Kundli, panchang, mantra & puja', 'There is no kundli, panchang, mantra or puja switch in Sangam — ask in chat for a mantra, prayer or explanation, and treat any kundli or panchang answer as entertainment, not a prediction. The welcome shloka and devotional artwork are in Appearance; this guide is in Data overview.',
      '[data-camera-guide]', 'kundli panchang mantra puja horoscope aarti bhajan'],
    ['Watermark & remove background', 'There is no watermark or remove-background switch in Sangam — ask in chat to draft or describe the edit, and making or removing a watermark itself stays in your image app. This guide is in Data overview.',
      '[data-camera-guide]', 'watermark remove background'],
    ['Zip, unzip, archive & torrent', 'There is no zip, unzip, archive or torrent switch in Sangam — opening or making archives and any downloading itself stay in your device file app or browser, and folders you choose to share with Sangam are in Agents & safety. This guide is in Data overview.',
      '[data-camera-guide]', 'zip unzip archive torrent rar 7z'],
    ['Driving licence & leave application', 'There is no driving-licence or leave-application switch in Sangam — ask in chat to draft a leave application or explain a licence step, and applying itself stays on the official service. Never paste document numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'driving licence leave application resign transfer application'],
    // RAU-F: everyday words that dead-ended; honest guides
    // naming the real chat/Create/device home, no fake switch
    // and no promise of editing, filing or live news.
    ['Video editing, reels, thumbnail & logo', 'There is no video-editing, reels, thumbnail or logo switch in Sangam — ask in chat for a script, caption or logo idea, make pictures in the Image tool, and the editing itself stays in your video app. This guide is in Data overview.',
      '[data-camera-guide]', 'video editing reels thumbnail logo maker'],
    ['PDF merge, split, compress & passport photo', 'There is no pdf-merge, pdf-split, compress or passport-photo switch in Sangam — ask in chat to explain a document you attach, and merging, splitting, compressing or resizing itself stays in your device file or photo app. This guide is in Data overview.',
      '[data-camera-guide]', 'pdf merge split compress passport photo resize image'],
    ['Shayari, suvichar, meme & stylish name', 'There is no shayari, suvichar, meme or stylish-name switch in Sangam — just ask in chat and Sangam will write one with you. This guide is in Data overview.',
      '[data-camera-guide]', 'shayari suvichar meme stylish name font style'],
    ['Debate, current affairs & GK', 'There is no debate, current-affairs or GK switch in Sangam — ask in chat to practise a debate or explain a topic, and Sangam will search the web when a search provider is connected; without one it will say so plainly. This guide is in Data overview.',
      '[data-camera-guide]', 'debate current affairs gk general knowledge'],
    // RAU judge: more everyday dead ends; honest guides.
    ['Voice note, shopping list & lyrics', 'There is no voice-note, shopping-list or lyrics switch in Sangam — dictate with the microphone in chat, keep a shopping list in Life, and ask in chat to write or explain song words with you. This guide is in Data overview.',
      '[data-camera-guide]', 'voice note shopping list lyrics song words'],
    ['QR code generator, coin toss & dice', 'There is no qr-code-generator, coin-toss or dice switch in Sangam — ask in chat for a random pick or a coin toss, and pairing your phone by QR code is in Devices & LAN access. This guide is in Data overview.',
      '[data-camera-guide]', 'qr code generator coin toss dice random pick'],
    // RAV-B: everyday document/errand words that dead-ended;
    // honest guides naming the real chat/official home, no
    // fake switch and no promise of filing or paying.
    ['Certificates: caste, income, birth & character', 'There is no caste-certificate, income-certificate, birth-certificate or character-certificate switch in Sangam — ask in chat for the steps or a draft application, and applying itself stays on the government website or office. Never paste document numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'caste certificate income certificate birth certificate character certificate domicile certificate'],
    ['Admission, scholarship & online forms', 'There is no admission, scholarship or online-form switch in Sangam — ask in chat for help understanding or drafting, and filling or submitting the form itself stays on the official website. Never paste document numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'admission scholarship online form exam form form filling college admission'],
    ['Rent agreement & affidavit', 'There is no rent-agreement or affidavit switch in Sangam — ask in chat or use Create to draft the words, and stamping, notarising or registering itself stays with your local office or notary. This guide is in Data overview.',
      '[data-camera-guide]', 'rent agreement affidavit notary stamp paper agreement deed'],
    ['Bank statement, passbook & cheque', 'There is no bank-statement, passbook or cheque switch in Sangam — ask in chat for explanations, and statements or cheque books themselves stay with your bank. Never paste account numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'bank statement passbook cheque demand draft money order'],
    ['Courier & post office', 'There is no courier or post-office switch in Sangam — ask in chat to draft an address label or letter, and sending or tracking itself stays with the courier or post office. This guide is in Data overview.',
      '[data-camera-guide]', 'courier post office speed post parcel tracking registered post'],
    ['Birthday wishes & wedding invitation', 'There is no birthday-wishes or wedding-invitation switch in Sangam — just ask in chat and Sangam will write the wishes or invitation words with you. This guide is in Data overview.',
      '[data-camera-guide]', 'birthday wishes wedding invitation invitation card good morning message anniversary wishes'],
    // RAV-F rows restored by RAV judge: the B+F seam merge
    // dropped them while test_rav_f still pinned them.
    ['Calculators — age, BMI, SIP, EMI & CGPA', 'There is no calculator switch in Sangam — just ask in chat with your numbers and Sangam will work it out with you, showing the steps. This guide is in Data overview.',
      '[data-camera-guide]', 'age bmi sip emi cgpa calculator loan gst percentage salary attendance gpa fd'],
    ['Birth, marriage certificate & rent agreement', 'There is no birth-certificate, marriage-certificate or rent-agreement switch in Sangam — ask in chat to draft or explain one, and the official certificate or registration itself stays with the official service. Never paste document numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'birth certificate marriage certificate rent agreement'],
    ['Jobs, scholarship, admission & exam practice', 'There is no job-search, scholarship, admission, mock-test, typing-test or spoken-english switch in Sangam — ask in chat to practise, prepare a resume, or explain a topic, and applying itself stays on the official service. This guide is in Data overview.',
      '[data-camera-guide]', 'job search scholarship admission mock test typing spoken english previous year notes download essay letter application anchoring'],
    ['Wishes, photo editing, PPT & poster maker', 'There is no birthday-wishes, good-morning, photo-editing, ppt, poster or invitation switch in Sangam — ask in chat for the words, make pictures in the Image tool and slides or documents in Create, and the editing itself stays in your photo app. This guide is in Data overview.',
      '[data-camera-guide]', 'birthday wishes good morning photo editing ppt poster invitation card anniversary status video background remover image compressor pdf word presentation visiting certificate maker'],
    // RAV judge: everyday errand/document words that
    // dead-ended; honest guides, no filing/paying/live data.
    ['Bus ticket, mobile recharge & bills', 'There is no bus-ticket, mobile-recharge, electricity-bill, water-bill, gas-booking, property-tax or school-fees switch in Sangam — ask in chat for help understanding a bill or drafting a complaint, and booking, recharging or paying itself stays with the service. Never paste account numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'bus ticket mobile recharge electricity bill water bill gas booking property tax school fees'],
    ['Exam result, hall ticket & certificates', 'There is no exam-result, hall-ticket, admit-card, bonafide-certificate, transfer-certificate, migration-certificate or provisional-certificate switch in Sangam — ask in chat for study help or a draft application, and results or certificates themselves stay with your school, college or board. Never paste document numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'exam result hall ticket admit card bonafide certificate transfer certificate migration certificate provisional certificate'],
    ['Salary slip, payslip, ITR & share market', 'There is no salary-slip, payslip, itr or share-market switch in Sangam — ask in chat to explain a slip or a tax word, and filing, paying or investing itself stays with your employer, the tax website or your broker. This guide is in Data overview.',
      '[data-camera-guide]', 'salary slip payslip itr share market income tax return'],
    // RAW-B: everyday words that dead-ended; honest guides.
    ['Hotel booking, passport renewal & resume maker', 'There is no hotel-booking, passport-renewal or resume-maker switch in Sangam — ask in chat to draft a resume or explain a step, make documents in Create, and booking or applying itself stays with the service. Never paste document numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'hotel booking passport renewal resume maker cv maker'],
    ['Calorie, blood pressure & medicine reminder', 'There is no calorie, blood-pressure or medicine-reminder switch in Sangam — ask in chat to explain a reading or a meal, set a reminder by asking Sangam, and medical advice itself stays with your doctor. This guide is in Data overview.',
      '[data-camera-guide]', 'calorie blood pressure medicine reminder bp sugar level'],
    ['Weather forecast, cricket score & recharge plan', 'There is no weather-forecast, cricket-score or recharge-plan switch in Sangam — ask in chat and Sangam will search the web when a search provider is connected; without one it will say so plainly. Recharging itself stays with your provider. This guide is in Data overview.',
      '[data-camera-guide]', 'weather forecast cricket score recharge plan live score'],
    // RAW-F rows restored by RAW judge: the seam merge
    // dropped them while test_raw_f still pinned them.
    ['PNR, tatkal & train running status', 'There is no pnr-status, tatkal or seat-availability switch in Sangam — ask in chat to plan the journey or draft a message, and booking or live running status itself stays with the railway service. Never paste ticket or document numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'pnr status tatkal seat availability train running status'],
    ['Weather, rain & news headlines', 'There is no weather-forecast or news-headlines switch in Sangam — ask in chat and Sangam will search the web when a search provider is connected; without one it will say so plainly, never guessing live weather or news. This guide is in Data overview.',
      '[data-camera-guide]', 'weather forecast rain news headlines today'],
    ['IFSC, ATM, challan & land record', 'There is no ifsc, atm, challan, vehicle-rc or land-record switch in Sangam — ask in chat for explanations or a draft application, and banking, paying a challan or official records themselves stay with your bank or the official service. Never paste account or document numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'ifsc atm challan vehicle rc land record khatauni'],
    ['Sarkari naukri, pension & mandi prices', 'There is no sarkari-naukri, vacancy, pension, pm-kisan or mandi-price switch in Sangam — ask in chat to prepare, practise or draft, and applying, claiming or live prices themselves stay with the official service or market. Never paste document numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'sarkari naukri vacancy upsc ssc pension pm kisan mandi'],
    // RAW judge: everyday words that dead-ended; honest
    // guides, no filing/paying/live data.
    ['Metro card, FASTag, toll & parking', 'There is no metro-card, fastag, toll or parking switch in Sangam — ask in chat for help understanding a charge or drafting a complaint, and recharging or paying itself stays with the service. Never paste account numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'metro card fastag toll parking'],
    ['Ayushman card, e-Shram & crop insurance', 'There is no ayushman-card, e-shram or crop-insurance switch in Sangam — ask in chat for the steps or a draft application, and applying itself stays on the official service. Never paste document numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'ayushman card e-shram crop insurance'],
    ['Silver price, dollar rate & exchange rate', 'There is no live silver-price or dollar-rate switch in Sangam — ask in chat and Sangam will search the web when a search provider is connected; without one it will say so plainly. This guide is in Data overview.',
      '[data-camera-guide]', 'silver price dollar rate exchange rate'],
    ['Vastu, numerology, tarot & baby name', 'There is no vastu, numerology, tarot or baby-name switch in Sangam — just ask in chat, and treat any answer as entertainment, not a prediction. This guide is in Data overview.',
      '[data-camera-guide]', 'vastu numerology tarot baby name'],
    ['Pet care, gardening & plant care', 'There is no pet-care, gardening or plant-care switch in Sangam — ask in chat for a routine or explanation, and treatment itself stays with your vet. This guide is in Data overview.',
      '[data-camera-guide]', 'pet care gardening plant care'],
    ['Hostel, PG room & room rent', 'There is no hostel, pg-room or room-rent switch in Sangam — ask in chat to compare or draft questions, and booking or paying itself stays with the owner or service. This guide is in Data overview.',
      '[data-camera-guide]', 'hostel pg room room rent'],
    ['Plumber, electrician & bike/car service', 'There is no plumber, electrician or bike/car-service switch in Sangam — ask in chat to describe the problem or draft a message, and booking itself stays with the service. This guide is in Data overview.',
      '[data-camera-guide]', 'plumber electrician bike service car service'],
    // RAX-B: everyday words that dead-ended; honest guides.
    ['Driving licence, LPG gas & college fees', 'There is no driving-licence, lpg-gas or college-fees switch in Sangam — ask in chat to explain a step or draft a letter, and applying, booking or paying itself stays with the office, agency or college. Never paste document numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'driving licence driving license lpg gas college fees'],
    ['Loan EMI, credit card bill & petrol price', 'There is no loan-emi, credit-card-bill or petrol-price switch in Sangam — ask in chat to explain a charge or work out a sum, and paying itself stays with your bank or provider. Never paste account or card numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'loan emi credit card bill petrol price diesel price'],
    ['Interview preparation, typing test & diet plan', 'There is no interview-preparation, typing-test or diet-plan switch in Sangam — just ask in chat to practise questions, set a typing exercise, or explain a meal plan, and medical advice itself stays with your doctor. This guide is in Data overview.',
      '[data-camera-guide]', 'interview preparation typing test weight loss diet plan'],
    ['Temple timing, rashifal & muhurat', 'There is no temple-timing, rashifal or muhurat switch in Sangam — ask in chat and Sangam will search the web when a search provider is connected; without one it will say so plainly, and treat a horoscope as entertainment, not a prediction. This guide is in Data overview.',
      '[data-camera-guide]', 'temple timing rashifal muhurat'],
    ['EMI calculator, SIP calculator & QR code maker', 'There is no emi-calculator, sip-calculator or qr-code-maker switch in Sangam — ask in chat to work out the sum, and make a qr code or resize an image in Create. This guide is in Data overview.',
      '[data-camera-guide]', 'emi calculator sip calculator age calculator qr code maker image resize'],
    // RAX-F guides restored (seam merge dropped them) +
    // RAX judge: everyday words that dead-ended; honest
    // guides, no filing/paying/booking/live data.
    ['Visa, forex, airport & holiday package', 'There is no visa, forex, airport or holiday-package switch in Sangam — ask in chat to plan or draft, and applying, exchanging or booking itself stays with the official service or provider. Never paste document numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'visa forex airport holiday honeymoon tour package'],
    ['CIBIL, KYC, nominee & zero balance account', 'There is no cibil, kyc, nominee or zero-balance-account switch in Sangam — ask in chat for explanations, and updating or opening itself stays with your bank. Never paste account or document numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'cibil kyc nominee zero balance account credit card bill'],
    ['AC, geyser, purifier & washing machine repair', 'There is no ac-service, geyser, purifier or washing-machine-repair switch in Sangam — ask in chat to describe the problem or draft a message, and booking itself stays with the service. This guide is in Data overview.',
      '[data-camera-guide]', 'ac service geyser purifier washing machine repair'],
    ['Tailor, salon, gym, tuition & tally', 'There is no tailor, salon, gym, tuition, coaching, tally or dance-class switch in Sangam — ask in chat to plan, practise or draft, and joining or booking itself stays with the place. This guide is in Data overview.',
      '[data-camera-guide]', 'tailor salon haircut gym tuition coaching tally dance'],
    ['Aadhaar correction, bus pass & bank branch', 'There is no aadhaar-correction, bus-pass or bank-branch switch in Sangam — ask in chat for the steps or a draft, and correcting, booking or banking itself stays with the official service. Never paste document or account numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'aadhaar correction bus pass bank branch courier tracking'],
    ['Gold rate, gas cylinder & fuel price', 'There is no live gold-rate, gas-cylinder or fuel-price switch in Sangam — ask in chat and Sangam will search the web when a search provider is connected; without one it will say so plainly, and booking or paying itself stays with the provider. This guide is in Data overview.',
      '[data-camera-guide]', 'gold rate gas cylinder fuel price vegetable price onion price tomato price milk price'],
    ['Hospital, pharmacy, doctor & blood test', 'There is no hospital, pharmacy, doctor-appointment, blood-test, vaccination, dental or physiotherapy switch in Sangam — ask in chat for explanations or a draft, and booking and medical advice itself stay with the hospital, pharmacy or doctor. This guide is in Data overview.',
      '[data-camera-guide]', 'hospital near pharmacy near doctor appointment blood test vaccination dental physiotherapy'],
    ['Yoga, dance, music, drawing & coding class', 'There is no yoga-class, dance-class, music-class, drawing-class or coding-class switch in Sangam — just ask in chat to practise or plan, and joining itself stays with the class. This guide is in Data overview.',
      '[data-camera-guide]', 'yoga class dance class music class drawing class coding class'],
    ['School admission, government job & freelancing', 'There is no school-admission, government-job, bank-job, railway-job or freelancing switch in Sangam — ask in chat to explain a step, practise, or draft an application, and applying itself stays with the school, employer or platform. This guide is in Data overview.',
      '[data-camera-guide]', 'school admission government job bank job railway job freelancing'],
    ['Wedding card, visiting card & banner maker', 'There is no wedding-card, birthday-card, visiting-card, business-card, banner-maker or thumbnail-maker switch in Sangam — make the design in Create or ask in chat for the words. This guide is in Data overview.',
      '[data-camera-guide]', 'wedding card birthday card visiting card business card banner maker thumbnail maker'],
    ['PDF converter, barcode scanner & calculators', 'There is no pdf-converter, pdf-merger, barcode-scanner or bmi/tax/gst/percentage/scientific-calculator switch in Sangam — ask in chat to work out the sum or convert the file, and filing itself stays with the official service. This guide is in Data overview.',
      '[data-camera-guide]', 'pdf converter pdf merger barcode scanner bmi calculator tax calculator gst calculator percentage calculator scientific calculator'],
    ['Holiday list, house warming & Hanuman Chalisa', 'There is no holiday-list, festival-list, house-warming, hanuman-chalisa or gayatri-mantra switch in Sangam — just ask in chat, and treat any prediction as entertainment, not a promise. This guide is in Data overview.',
      '[data-camera-guide]', 'holiday list festival list house warming hanuman chalisa gayatri mantra'],
    ['Rain forecast, air quality & traffic update', 'There is no live rain-forecast, monsoon, heat-wave, air-quality or traffic-update switch in Sangam — ask in chat and Sangam will search the web when a search provider is connected; without one it will say so plainly. This guide is in Data overview.',
      '[data-camera-guide]', 'rain forecast monsoon heat wave air quality aqi traffic update'],
    ['Property price, flat rent & used car', 'There is no property-price, flat-rent, used-car or used-bike switch in Sangam — ask in chat to compare or draft questions, and buying, renting or paying itself stays with the owner or service. This guide is in Data overview.',
      '[data-camera-guide]', 'property price flat rent used car used bike'],
    ['Car loan, home loan & credit score', 'There is no car-loan, home-loan, personal-loan, education-loan, gold-loan or credit-score switch in Sangam — ask in chat to explain or work out a sum, and applying or paying itself stays with your bank. Never paste account numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'car loan home loan personal loan education loan gold loan credit score'],
    ['Stock price, Nifty, Sensex & crypto price', 'There is no live stock-price, nifty, sensex, bitcoin-price or crypto-price switch in Sangam — ask in chat and Sangam will search the web when a search provider is connected; without one it will say so plainly, and buying or selling itself stays with your broker. This guide is in Data overview.',
      '[data-camera-guide]', 'stock price nifty sensex bitcoin price crypto price'],
    // RAY-B: everyday words that dead-ended; honest guides,
    // no booking/paying/live data.
    ['Train, bus & metro timing', 'There is no train-timing, bus-timing or metro-timing switch in Sangam — ask in chat to plan the trip, and Sangam will search the web when a search provider is connected; without one it will say so plainly, and booking itself stays with the railway or transport service. This guide is in Data overview.',
      '[data-camera-guide]', 'train timing bus timing metro timing train time bus time'],
    ['Broadband & DTH recharge', 'There is no broadband-recharge or dth-recharge switch in Sangam — ask in chat to compare plans or draft a message, and recharging or paying itself stays with your provider. Never paste account numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'broadband recharge dth recharge wifi recharge dish recharge'],
    ['Carpenter & home repair', 'There is no carpenter or home-repair switch in Sangam — ask in chat to describe the work or draft a message, and booking itself stays with the person or service. This guide is in Data overview.',
      '[data-camera-guide]', 'carpenter home repair furniture repair'],
    ['IPL & cricket score', 'There is no live ipl-score switch in Sangam — ask in chat and Sangam will search the web when a search provider is connected; without one it will say so plainly. This guide is in Data overview.',
      '[data-camera-guide]', 'ipl score cricket score match score live score'],
    ['English speaking & essay writing', 'There is no english-speaking or essay-writing switch in Sangam — just ask in chat to practise speaking, correct a sentence, or plan and improve an essay. This guide is in Data overview.',
      '[data-camera-guide]', 'english speaking essay writing spoken english essay'],
    ['Weather & news today', 'There is no live weather-today or news-today switch in Sangam — ask in chat and Sangam will search the web when a search provider is connected; without one it will say so plainly. This guide is in Data overview.',
      '[data-camera-guide]', 'weather today news today todays weather todays news'],
    ['Shubh muhurat & panchang', 'There is no shubh-muhurat switch in Sangam — just ask in chat, and treat any prediction as entertainment, not a promise. This guide is in Data overview.',
      '[data-camera-guide]', 'shubh muhurat panchang shubh time'],
    ['Labour card & e-Shram', 'There is no labour-card or e-shram switch in Sangam — ask in chat for the steps or a draft, and applying itself stays with the official service. Never paste document numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'labour card e shram eshram shram card'],
    // RAY-F guides restored (seam merge dropped them) +
    // RAY judge: everyday words that dead-ended; honest
    // guides, no filing/paying/booking/live data.
    ['Assignment, viva & hall ticket', 'There is no assignment, viva, practical-exam or hall-ticket switch in Sangam — ask in chat to explain, practise questions or draft, and submitting or downloading itself stays with your school or college. This guide is in Data overview.',
      '[data-camera-guide]', 'assignment viva hall ticket practical exam'],
    ['Carpenter, painter, maid & house shifting', 'There is no carpenter, painter, maid, cook or house-shifting switch in Sangam — ask in chat to describe the work or draft a message, and booking or paying itself stays with the person or service. This guide is in Data overview.',
      '[data-camera-guide]', 'carpenter painter maid cook shifting packers movers'],
    ['Jewellery, gift, flowers & cake', 'There is no jewellery, gift, flowers, cake or birthday-party switch in Sangam — ask in chat for ideas or a draft message, and buying or booking itself stays with the shop or service. This guide is in Data overview.',
      '[data-camera-guide]', 'jewellery jewelry gift flowers cake birthday party'],
    ['Lawyer, legal notice & property registry', 'There is no lawyer, legal-notice, contract, agreement or property-registry switch in Sangam — ask in chat to explain words or draft, and legal advice, signing and registering itself stay with your lawyer or the official office. Never paste document numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'lawyer legal notice contract agreement property registry'],
    ['NEET, JEE & board result', 'There is no neet, jee, cbse-result or board-result switch in Sangam — ask in chat to practise or explain, and results or applying itself stays with the board or official service. Never paste document numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'neet jee cbse result board result'],
    ['Police & army bharti', 'There is no police-bharti or army-bharti switch in Sangam — ask in chat to prepare or draft, and applying itself stays with the official service. Never paste document numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'police bharti army bharti'],
    ['Anganwadi & ASHA worker', 'There is no anganwadi or asha-worker switch in Sangam — ask in chat for the steps or a draft, and applying itself stays with the official service. Never paste document numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'anganwadi asha worker'],
    ['Helpline & customer care number', 'There is no helpline-number or customer-care-number switch in Sangam — ask in chat and Sangam will search the web when a search provider is connected; without one it will say so plainly. In an emergency use your device phone to call local emergency services straight away. This guide is in Data overview.',
      '[data-camera-guide]', 'helpline number customer care number'],
    ['Eclipse date', 'There is no eclipse-date switch in Sangam — ask in chat and Sangam will search the web when a search provider is connected; without one it will say so plainly. This guide is in Data overview.',
      '[data-camera-guide]', 'eclipse date'],
    ['NEFT, IMPS & RTGS', 'There is no neft, imps or rtgs switch in Sangam — ask in chat for explanations, and transferring itself stays with your bank. Never paste account numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'neft imps rtgs'],
    ['PPF & NPS calculator', 'There is no ppf-calculator or nps-calculator switch in Sangam — just ask in chat with your numbers and Sangam will work it out with you, showing the steps. This guide is in Data overview.',
      '[data-camera-guide]', 'ppf calculator nps calculator'],
    ['Shorts & reel maker', 'There is no shorts-maker or reel-maker switch in Sangam — ask in chat for a script or caption, make pictures in the Image tool, and the editing itself stays in your video app. This guide is in Data overview.',
      '[data-camera-guide]', 'shorts maker reel maker'],
    // RAZ-B: everyday words that dead-ended; honest
    // guides, no booking/filing/paying/live data.
    ['Flight status & train ticket booking', 'There is no flight-status or train-ticket-booking switch in Sangam — ask in chat to plan the journey or draft a message, and booking or live status itself stays with the airline or railway service. Never paste ticket or document numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'flight status train ticket booking'],
    ['Certificates, police verification & grievance', 'There is no death-certificate, degree-certificate, police-verification, consumer-court or grievance switch in Sangam — ask in chat for the steps or a draft application, and issuing, verifying or filing itself stays with the official office or court. Never paste document numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'death certificate degree certificate police verification consumer court grievance'],
    ['Insurance claim & health/life/vehicle insurance', 'There is no insurance-claim, health-insurance, life-insurance or vehicle-insurance switch in Sangam — ask in chat to explain a word or draft a message, and buying, renewing or claiming itself stays with your insurer. Never paste policy or account numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'insurance claim health insurance life insurance vehicle insurance'],
    ['EPF, PF, UAN, ESIC, gratuity & FD/RD calculator', 'There is no epf-balance, pf-withdrawal, uan, esic, gratuity or fd/rd-calculator switch in Sangam — ask in chat to explain a word or work out a sum with your numbers, showing the steps, and claiming or withdrawing itself stays with your employer or the official service. Never paste account or document numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'epf balance pf withdrawal uan esic gratuity fd calculator rd calculator'],
    ['First aid, snake bite & dog bite', 'There is no first-aid switch in Sangam — for a snake bite, dog bite or any emergency, go to a hospital or call local emergency services straight away, do not wait for a chat reply. Afterwards, ask in chat to explain general first-aid steps. This guide is in Data overview.',
      '[data-camera-guide]', 'first aid snake bite dog bite'],
    ['Mobile, laptop, fridge & TV repair', 'There is no mobile-repair, laptop-repair, fridge-repair, tv-repair, ro-service, inverter or solar-panel switch in Sangam — ask in chat to describe the problem or draft a message, and booking or paying itself stays with the repair service. This guide is in Data overview.',
      '[data-camera-guide]', 'mobile repair laptop repair fridge repair tv repair ro service inverter solar panel'],
    ['Laundry, pest control & deep cleaning', 'There is no laundry, dry-cleaning, pest-control, deep-cleaning, cobbler or key-maker switch in Sangam — ask in chat to describe the work or draft a message, and booking or paying itself stays with the person or service. This guide is in Data overview.',
      '[data-camera-guide]', 'laundry dry cleaning pest control deep cleaning cobbler key maker'],
    // RAZ judge: lane F guides the B+F seam merge dropped,
    // restored whole, plus fresh everyday words; honest
    // guides, no filing/booking/paying/live data.
    ['Backlog, semester, counselling & merit list', 'There is no backlog, semester, sgpa, counselling, cutoff or merit-list switch in Sangam — ask in chat to explain, practise or draft, and results, allotment or applying itself stays with your college or the official service. Never paste document numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'backlog semester sgpa counselling cutoff merit list'],
    ['Bijli, pani, cyber crime & consumer forum', 'There is no bijli, pani, cyber-crime, consumer-forum or court-case switch in Sangam — ask in chat for the steps or a draft complaint, and reporting, filing or paying itself stays with the provider, police or court. Never paste account numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'bijli pani cyber crime consumer forum court case'],
    ['Mehndi, makeup artist, banquet & recipe', 'There is no mehndi, makeup-artist, banquet, caterer or recipe switch in Sangam — ask in chat for ideas, a plan or a recipe with steps, and booking or paying itself stays with the person or place. This guide is in Data overview.',
      '[data-camera-guide]', 'mehndi makeup artist banquet caterer recipe paneer biryani'],
    ['Widow pension, ladli behna, trademark & Udyam', 'There is no widow-pension, ladli-behna, yojana, trademark, udyam, msme or fssai switch in Sangam — ask in chat for the steps or a draft, and applying itself stays on the official service. Never paste document numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'widow pension ladli behna yojana trademark udyam msme fssai'],
    ['Cab booking, grocery & medicine delivery', 'There is no cab-booking, grocery-delivery or medicine-delivery switch in Sangam — ask in chat to plan or draft a message, and booking, ordering or paying itself stays with the service. Never paste account numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'cab booking grocery delivery medicine delivery'],
    ['X ray & job vacancy', 'There is no x-ray or job-vacancy switch in Sangam — ask in chat to explain a word or draft an application, and the test, report or applying itself stays with the hospital or employer. Never paste document numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'x ray job vacancy'],
    ['Bank account & debit card', 'There is no bank-account or debit-card switch in Sangam — ask in chat to explain a word or draft a message, and opening, blocking or paying itself stays with your bank. Never paste account or card numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'bank account debit card'],
    ['Photographer, photocopy, petrol pump, library & museum', 'There is no photographer, photocopy, petrol-pump, library or museum switch in Sangam — ask in chat to plan or draft a message, and booking, paying or visiting itself stays with the person or place. This guide is in Data overview.',
      '[data-camera-guide]', 'photographer photocopy petrol pump library museum'],
    // RBA-B: everyday words that dead-ended; honest
    // guides, no filing/booking/paying/live data.
    ['Voter list, Aadhaar download, PAN correction & passport appointment', 'There is no voter-list, aadhaar-download, pan-correction or passport-appointment switch in Sangam — ask in chat for the steps or a draft, and downloading, correcting or booking itself stays on the official service. Never paste document numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'voter list aadhaar download pan correction passport appointment'],
    ['Demat account, share trading, Kisan Credit Card & ABHA card', 'There is no demat-account, share-trading, kisan-credit-card, abha-card, jan-aushadhi, blood-donation or eye-test switch in Sangam — ask in chat for explanations or a draft, and opening, trading, claiming, donating or testing itself stays with your bank, broker, hospital or official service. Never paste account or document numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'demat account share trading kisan credit card abha card jan aushadhi blood donation eye test'],
    ['Tiffin service, driver, restaurant booking & wedding planner', 'There is no tiffin-service, driver-hire, restaurant-booking, table-booking, cake-order, wedding-planner, event-planner, tent-house, dj-booking, barber, beauty-parlour or home-nurse switch in Sangam — ask in chat to plan or draft a message, and booking or paying itself stays with the person or service. This guide is in Data overview.',
      '[data-camera-guide]', 'tiffin service driver hire restaurant booking table booking cake order wedding planner event planner tent house dj booking barber beauty parlour home nurse'],
    ['Work from home, part time job, bank exam & CTET', 'There is no work-from-home, part-time-job, data-entry-job, bank-exam, ctet, agniveer, ncert, maths-solution, physics-notes, english-grammar or computer-course switch in Sangam — ask in chat to practise, explain or draft, and applying or joining itself stays with the employer, board or class. This guide is in Data overview.',
      '[data-camera-guide]', 'work from home part time job data entry job bank exam ctet agniveer ncert maths solution physics notes english grammar computer course'],
    ['Homestay, dharamshala, Char Dham, Hajj & langar', 'There is no homestay, dharamshala, char-dham, kedarnath, vaishno-devi, hajj, umrah, gurudwara, langar, zakat, donation, charity, ngo or old-age-home switch in Sangam — ask in chat to plan or draft, and booking, travelling or giving itself stays with the place or organisation. This guide is in Data overview.',
      '[data-camera-guide]', 'homestay dharamshala char dham kedarnath vaishno devi hajj umrah gurudwara langar zakat donation charity ngo old age home'],
    ['Maiya Samman, Ladki Bahin, Subhadra & Kanyashree', 'There is no maiya-samman, ladki-bahin, subhadra-yojana, kanyashree, swasthya-sathi or lakshmir-bhandar switch in Sangam — ask in chat for the steps or a draft application, and applying or claiming itself stays on the official service. Never paste document or account numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'maiya samman ladki bahin subhadra yojana kanyashree swasthya sathi lakshmir bhandar'],
    // RBA judge: lane F guides the B+F seam merge dropped,
    // restored whole, plus fresh everyday words; honest
    // guides, no filing/booking/paying/live data.
    ['Placement, aptitude, hackathon & seminar', 'There is no placement, aptitude, hackathon, seminar, diploma, mentor, principal, teacher or university switch in Sangam — ask in chat to practise, explain or draft, and admission, allotment or applying itself stays with your school, college or the official service. Never paste document numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'placement aptitude hackathon seminar diploma mentor principal teacher university'],
    ['Vaccine, pregnancy, fever & diabetes', 'There is no vaccine, pregnancy, fever, diabetes, thyroid, anxiety or depression switch in Sangam — for anything urgent or worrying, see a doctor or call local emergency services straight away, do not wait for a chat reply. Afterwards, ask in chat to explain general words or draft questions for your doctor; diagnosis and treatment stay with your doctor. This guide is in Data overview.',
      '[data-camera-guide]', 'vaccine pregnancy fever diabetes thyroid anxiety depression'],
    ['Farmer, fertilizer, irrigation & mausam', 'There is no farmer, fertilizer, pesticide, irrigation, tractor, drought, soil, fasal, mausam or barish switch in Sangam — ask in chat to explain, plan or draft, and Sangam will search the web for live weather when a search provider is connected; without one it will say so plainly. Buying or applying itself stays with the shop or official service. This guide is in Data overview.',
      '[data-camera-guide]', 'farmer fertilizer pesticide irrigation tractor drought soil fasal mausam barish'],
    ['RTI, embassy, immigration & election', 'There is no rti, embassy, immigration, election or voting switch in Sangam — ask in chat for the steps or a draft application, and filing, voting or deciding itself stays with the official office. Never paste document numbers into chat. This guide is in Data overview.',
      '[data-camera-guide]', 'rti embassy immigration election voting'],
    ['Rickshaw, cycle & scooter', 'There is no rickshaw, cycle or scooter switch in Sangam — ask in chat to plan a route or draft a message, and booking, riding or paying itself stays with the driver or shop. This guide is in Data overview.',
      '[data-camera-guide]', 'rickshaw cycle scooter'],
    ['Mechanic, garage, tyre & puncture', 'There is no mechanic, garage, tyre or puncture switch in Sangam — ask in chat to explain a problem or draft a message, and repairing or paying itself stays with the garage. This guide is in Data overview.',
      '[data-camera-guide]', 'mechanic garage tyre puncture'],
    ['Mason, welder, locksmith, gardener & babysitter', 'There is no mason, welder, locksmith, gardener or babysitter switch in Sangam — ask in chat to plan or draft a message, and hiring or paying itself stays with the person or service. This guide is in Data overview.',
      '[data-camera-guide]', 'mason welder locksmith gardener babysitter'],
    ['Swimming, karate, singing, guitar & games', 'There is no swimming, karate, singing, guitar, piano, tabla, football, badminton, carrom or ludo switch in Sangam — ask in chat to practise, explain or plan, and joining or playing itself stays with the class, coach or players. This guide is in Data overview.',
      '[data-camera-guide]', 'swimming karate singing guitar piano tabla football badminton carrom ludo'],
    ['Review public conversation links', 'See public links you published and revoke them, in Data overview.',
      '[data-chat-shares] summary', 'share shared sharing public link links revoke conversation snapshot stop unshare remove delete who can see access anyone chat chats unpublish private hide'],
  ],
  'background-artwork': [
    ['Background artwork', 'Chalk scenes, devotional images, gradient, dots, grid, your own image, or none.', '[data-artwork]', 'wallpaper background picture chalk image address url blur custom own'],
  ],
  'default-models': [
    ['Default model', 'The model new chats start with.', '[data-default-model]', 'default model new chats defaultmodel'],
    ['Pinned models', 'Models pinned to the top of the picker.', '[data-pinned-models]', 'pinned favourite favorite favourites favorites bookmarks bookmark models picker'],
  ],
  // RAH-F: "timezone"/"time zone" dead-ended although the
  // Timezone field sits in Telling; land on the field itself.
  telling: [
    // RAI-F: "ist" / "india time" / "local time" dead-ended
    // beside the Timezone field; "date format" / "24 hour"
    // get the honest no-switch guide landing on the same field.
    ['Timezone', 'Quiet hours use this timezone — in Telling you things. IST, India and Asia/Kolkata are all read as India time.', '[data-telling-timezone]', 'timezone time zone quiet hours clock ist india time local time'],
    ['Date & time format', 'There is no date format or 24 hour switch in Sangam — dates and times follow your device, and quiet hours use the Timezone here, in Telling you things.', '[data-telling-timezone]', 'date format 24 hour 12 hour clock format am pm military'],
    // RAI judge: bedtime/alarm/timer/celsius dead-ended beside
    // quiet hours and reminders; honest guides, no fake switch.
    ['Bedtime, alarm & timer', 'There is no alarm, timer, stopwatch or world clock switch in Sangam — quiet hours hold tellings overnight here, and reminders are set by asking Sangam. Your device clock app owns alarms, timers, the stopwatch and world clock.', '[data-telling-quiet-start]', 'bedtime alarm timer wake up clock reminder reminders pomodoro focus timer study timer stopwatch world clock'],
    ['Temperature units (Celsius / Fahrenheit)', 'There is no temperature or distance unit switch in Sangam — weather and distance answers follow the words you ask with; ask for Celsius or Fahrenheit, kilometres or miles, in the message itself.', '[data-telling-timezone]', 'celsius fahrenheit temperature weather units degrees metric imperial kilometres kilometers miles distance'],
    ['Quiet hours', 'Hold non-urgent tellings between these times — in Telling you things.', '[data-telling-quiet-start]', 'quiet hours do not disturb dnd night silence bedtime sleep sleep mode bedtime mode silent mode distraction free focus'],
  ],
  profile: [
    ['Change password', 'Change your password in Profile & password.', '[data-pw-current]', 'password change forgot password reset password'],
    ['Display name & avatar', 'Your name and picture on your messages.', '[data-profile-name]', 'profile display name avatar photo bio username change name emoji'],
    ['Sign out', 'Sign out of Sangam on this device.', '[data-profile-signout]', 'sign out logout log out login'],
    // RAQ-B: "sign out everywhere" dead-ended; changing the
    // password is what signs out every other session.
    ['Sign out everywhere', 'Sign out here signs out this device only. To sign out everywhere else too, change your password here in Profile & password — that signs out every other session, unpairs phones and revokes API tokens.', '[data-pw-current]', 'sign out everywhere log out everywhere all devices other sessions'],
    // RAO-B: "change username" / "forgot username" dead-ended.
    ['Change or forgot username', 'Your username itself cannot be changed — it is shown at the top of Profile & password (Signed in as). The name on your messages is your display name, which you can change here.', '[data-profile-name]', 'change username forgot username rename username username change'],
    // RAN-B: "sign up" / "create account" dead-ended; a new
    // account is made on the sign-in screen, not in Settings.
    ['Sign up / create account', 'You are already signed in. A new account is created on the sign-in screen — sign out here first, then choose Create account there. This guide is in Profile & password.', '[data-profile-signout]', 'sign up signup create account register new account join'],
    // RAP-B: "change email" dead-ended; the account is a
    // username, there is no account email to change.
    ['Change email', 'Your Sangam account is your username — there is no account email address to change. The name on your messages is your display name, here in Profile & password. A mailbox you connected for the Email tool is changed in the Email tool, not here.', '[data-profile-name]', 'change email email address update email new email'],
    ['Delete account', 'Permanently delete your account and its data, in Profile & password.', '[data-delete-account-password]', 'delete account remove account erase account close account deactivate clear data wipe everything'],
    // RAN-F: "multiple/switch/add account" and personal-detail
    // words dead-ended; profile holds name, picture, password.
    ['Accounts & your details', 'Sangam is for one person on this computer — there is no add-account or switch-account switch, and no date-of-birth, gender, phone-number or recovery-email fields. Your name, picture and password are here in Profile & password; sign out to use another account.',
      '[data-profile-name]', 'multiple accounts switch account add account date birth gender phone number recovery email'],
  ],
  backups: [
    ['Restore a backup by hand', 'Restoring is not a button yet — the by-hand steps, and what comes back switched off, are in Backups.', '[data-backup-restore-guide] summary', 'restore backup recover bring back data undo manual hand'],
    ['Back up now', 'Save a copy of your data now, or check a copy can be restored.', '[data-backup-run]', 'backup now run snapshot automatic scheduled daily day save copy'],
    // RAQ-B: "new laptop" dead-ended; moving is backup +
    // restore-by-hand, or export/import your data.
    ['Move to a new laptop or computer', 'Back up here first, then restore that copy on the new computer — restoring is by hand for now, and the steps are in Backups. Export your data (Make Sangam yours) moves settings and chats in one file too.', '[data-backup-run]', 'new laptop new computer move transfer another computer change laptop'],
  ],
  // RAJ-F: "fingerprint"/"face unlock"/"screen lock"
  // dead-ended; honest guide, no fake biometric switch.
  security: [
    // RAM-F: "antivirus"/"malware"/"hacked" dead-ended.
    ['Antivirus, malware & hacked account', 'There is no antivirus switch in Sangam — your device antivirus owns that. If you think someone got into your Sangam account, change your password in Profile & password (it signs out other sessions and unpairs phones) and turn on two-factor authentication here, in Security.',
      '[data-totp-area]', 'antivirus malware hacked virus infected security check compromised'],
    ['Fingerprint, face unlock & screen lock', 'There is no fingerprint, face-unlock or screen-lock switch in Sangam — your device lock and your Sangam password protect it, and two-factor authentication here adds a code at sign-in, in Security.',
      '[data-totp-area]', 'fingerprint biometric face unlock screen lock app lock lock app pin code touch id face id'],
    // RAN-B: "scam" / "fraud" dead-ended beside antivirus.
    // RAP-B: "forgot pin" dead-ended; Sangam has no PIN.
    ['Forgot PIN', 'Sangam has no PIN to forget — you sign in with your username and password, plus a one-time code here in Security if two-factor authentication is on. Forgot the password itself? Use Forgot password on the sign-in screen. Lost the one-time code? A recovery code from Security works in its place.', '[data-totp-area]', 'forgot pin lost pin pin forgotten reset pin'],
    ['Backup codes, security key & trusted devices', 'Sangam has no security-key or trusted-devices switch — backup codes are the recovery codes shown once when you turn on two-factor authentication here, in Security, and signed-in devices are managed in Devices & LAN access.',
      '[data-totp-area]', 'backup codes security key trusted devices sign in history login history recovery codes'],
    // RAQ-B: "locked out" / "cant login" dead-ended.
    ['Locked out — cannot sign in', 'Forgot the password? Use Forgot password on the sign-in screen — it shows a reset code. One-time code lost? A recovery code from here in Security works in its place. Caps Lock on also makes a right password look wrong.', '[data-totp-area]', 'locked out cant login cannot login can not login locked account sign in problem'],
    ['Scam, fraud & phishing messages', 'There is no scam switch in Sangam — Sangam never asks for your password or API key by message. If a message claims to be Sangam and asks for either, do not reply; change your password in Profile & password and turn on two-factor authentication here, in Security.',
      '[data-totp-area]', 'scam fraud phishing fake message impersonation'],
  ],
  devices: [
    // RAJ-B: "qr code" led to the Camera guide; the QR a beginner
    // means is phone pairing, in Devices & LAN access.
    ['Link your phone (QR code)', 'Scan the QR code with your phone, or type the 6-digit code, in the Link your phone card in Devices & LAN access.', '[data-pair-name]', 'qr code scan pair pairing phone link connect new phone second phone another phone change phone'],
    // RAN-B: "hotspot" dead-ended; pairing needs one shared
    // network, and a phone hotspot can be that network.
    ['Phone hotspot for pairing', 'There is no hotspot switch in Sangam — your phone and this computer must be on the same network to pair. A phone hotspot works if this computer joins that hotspot; pairing itself is in the Link your phone card in Devices & LAN access.', '[data-pair-name]', 'hotspot tethering same network wifi wi-fi'],
    ['Device name for pairing', 'Name another device before starting pairing, in the Link your phone card.', '[data-pair-name]', 'phone laptop pair pairing connect link'],
    ['Refresh pending device pairings', 'Check for new requests waiting for your approval.', '[data-pairings-refresh]', 'reload requests'],
    ['Revoke all paired devices', 'End access for all devices paired to this Sangam server.', '[data-revoke-all]'],
    // RAQ-B: "lost phone" dead-ended; revoking is the fix.
    ['Lost or stolen phone', 'Remove the lost phone here in Devices & LAN access so it cannot reach Sangam any more — Revoke all paired devices ends every pairing at once, and you can pair your new phone after.', '[data-revoke-all]', 'lost phone stolen phone remove phone lost device stolen device'],
  ],
};

// P51B91-C: the header actions are real settings controls, but they
// sat above the search results unsearchable — "reset settings",
// "export settings" and "import settings" returned nothing. They
// are search results now; choosing one only focuses the header
// button, so Reset still asks first and Export/Import still start
// from the user's own press, never from a search click.
const HEADER_ACTIONS = [
  ['Export settings', 'Download a copy of your settings (JSON file).', '#spExport',
    'export settings download copy json save settings'],
  ['Import settings', 'Bring back settings from a copy you exported.', '#spImportBtn',
    'import settings restore copy json upload load settings'],
  ['Reset all settings', 'Reset all settings to their defaults. Asks first.', '#spResetAll',
    'reset settings reset all defaults default clear settings factory reset factory everything restore defaults restore default settings'],
];

function isChanged(def) {
  const v = getSetting(def.key);
  return JSON.stringify(v) !== JSON.stringify(def.default);
}

// P51B84-SETTINGS: one plain line per category saying what lives
// here (and where the neighbouring thing lives), so the list
// explains itself instead of making the user guess.
const CATEGORY_HINTS = {
  general: 'You, language, notifications, presets, backups, and opening & about.',
  appearance: 'Design your Sangam is the one place for how Sangam looks.',
  chat: 'How chat behaves. How it looks is in Appearance.',
  writing: 'How replies are written, and writing cleanup.',
  voice_output: 'Speaking to Sangam and Sangam speaking back. Writing style is in Writing.',
  models: 'Provider keys, your models, local models, and which model answers.',
  knowledge: 'What Sangam remembers and how it finds passages in your files.',
  research: 'Web search for research and chat.',
  agents: 'What agents may do, and optional features.',
  usage: 'Requests, tokens, cost and spending limits.',
  devices: 'Pair a phone on your Wi-Fi, and LAN access.',
  privacy: 'Your data, security and sharing.',
};

function catLabel(id) {
  const c = SETTING_CATEGORIES.find((x) => x.id === id);
  return c ? t(`cat_${c.id}`) === `cat_${c.id}` ? c.label : t(`cat_${c.id}`) : id;
}

// FIX13-UISET: a refused value used to revert silently — the row
// looked saved, nothing said why not. Refuse out loud, mark the
// field, and name the allowed range where there is one.
function rejectValue(def, el, message) {
  el.setAttribute?.('aria-invalid', 'true');
  el.addEventListener?.('input', () => el.removeAttribute('aria-invalid'), { once: true });
  showToast({ type: 'error', title: `"${def.label}" not saved`, message });
}

// P51B110-C: typed words in a custom section were silently lost on
// a category switch — measured at both widths for every explicit-
// Save form (profile, personalization, telling, Gotify, notification
// channels, budgets, search tuning; only the gateway and provider
// keys kept theirs, via their own draft markers). A section host is
// now retained while a field the person touched differs from the
// value it loaded with, and the host carries the workspace-draft
// marker (tab dot + leave warning) until a Save in that section
// succeeds. Checkbox/radio-only sections auto-save, so they count
// only where the section has its own Save button (telling toggles).
const hostDrafts = new WeakMap();
let pendingSave = null; // {host, values} captured at the Save press

function draftFields(host) {
  return [...host.querySelectorAll('input, select, textarea')]
    .filter((el) => !['file', 'hidden', 'button', 'submit'].includes(el.type));
}
function fieldValue(el) {
  return (el.type === 'checkbox' || el.type === 'radio')
    ? String(el.checked) : el.value;
}
function hostHasSaveButton(host) {
  return [...host.querySelectorAll('button')].some((b) =>
    /\bsave\b/i.test(`${b.textContent} ${b.getAttribute('aria-label') || ''}`));
}
function hostUnsaved(host) {
  const state = hostDrafts.get(host);
  if (!state) return false;
  // P51B111-F: only explicit-Save forms use this marker. A
  // section with its own action and draft marker (Devices
  // pairing) was marked unsaved forever after pairing
  // succeeded, because its name field never gets a Save.
  if (!hostHasSaveButton(host)) return false;
  for (const el of state.touched) {
    if (!el.isConnected) continue;
    const base = state.baseline.get(el);
    if (base === undefined
      ? fieldValue(el) !== '' && fieldValue(el) !== 'false'
      : fieldValue(el) !== base) return true;
  }
  return false;
}
function refreshHostDraft(host) {
  setWorkspaceDraftStatus(host, hostUnsaved(host));
}
function snapshotHost(host) {
  const state = hostDrafts.get(host);
  if (!state) return;
  for (const el of draftFields(host)) {
    if (!state.touched.has(el)) state.baseline.set(el, fieldValue(el));
  }
}
function wireHostDraft(host) {
  if (hostDrafts.has(host)) return;
  const state = { baseline: new Map(), touched: new Set() };
  hostDrafts.set(host, state);
  const touch = (event) => {
    const el = event.target;
    if (!draftFields(host).includes(el)) return;
    state.touched.add(el);
    refreshHostDraft(host);
  };
  host.addEventListener('input', touch);
  host.addEventListener('change', touch);
  host.addEventListener('click', (event) => {
    const btn = event.target.closest?.('button');
    if (btn && /\bsave\b/i.test(
      `${btn.textContent} ${btn.getAttribute('aria-label') || ''}`)) {
      // P51B125-C: remember exactly what this Save sends. Words
      // typed while it is in flight were marked saved by its
      // success toast and then lost on a category switch.
      pendingSave = { host, values: new Map(
        draftFields(host).map((el) => [el, fieldValue(el)])) };
    }
  });
  // Inner re-renders (provider rows, avatar) replace fields; prune
  // touched fields that left the page so the marker cannot stick.
  new MutationObserver(() => {
    let pruned = false;
    for (const el of [...state.touched]) {
      if (!el.isConnected) { state.touched.delete(el); pruned = true; }
    }
    if (pruned) refreshHostDraft(host);
  }).observe(host, { childList: true, subtree: true });
}
document.addEventListener('sangam:toast', (event) => {
  if (!pendingSave) return;
  const { host, values } = pendingSave;
  if (event.detail?.type === 'success') {
    pendingSave = null;
    const state = hostDrafts.get(host);
    if (state) {
      // Only what was sent is saved: a field edited during the
      // save stays touched against the sent value, so its draft
      // marker and retained host survive until its own Save.
      for (const [el, sent] of values) {
        state.baseline.set(el, sent);
        if (fieldValue(el) === sent) state.touched.delete(el);
        else state.touched.add(el);
      }
      snapshotHost(host);
    }
    refreshHostDraft(host);
  } else if (event.detail?.type === 'error') {
    pendingSave = null;
  }
});

/** Build the control element for one setting definition. */
function buildControl(def, onChange) {
  const val = getSetting(def.key);
  let el;

  if (def.type === 'boolean') {
    el = document.createElement('label');
    el.className = 'switch';
    const input = document.createElement('input');
    input.type = 'checkbox';
    input.checked = !!val;
    // RP-B: a schema-disabled switch (auto-send dictation) must not
    // toggle a value nothing reads — honest off, like wake word.
    input.disabled = !!def.disabled;
    input.setAttribute('aria-label', def.label);
    input.addEventListener('change', () => {
      if (!setSetting(def.key, input.checked)) { input.checked = !!getSetting(def.key); }
      else onChange();
    });
    el.appendChild(input);
    const track = document.createElement('span');
    track.className = 'switch-track';
    const thumb = document.createElement('span');
    thumb.className = 'switch-thumb';
    track.appendChild(thumb);
    el.appendChild(track);
    return el;
  }

  if (def.type === 'select') {
    el = document.createElement('select');
    el.className = 'provider-key-input';
    el.setAttribute('aria-label', def.label);
    for (const o of def.options || []) {
      const opt = document.createElement('option');
      opt.value = o.v;
      opt.textContent = o.l;
      if (o.v === val) opt.selected = true;
      el.appendChild(opt);
    }
    el.addEventListener('change', () => {
      if (!setSetting(def.key, el.value)) { el.value = getSetting(def.key); }
      else onChange();
    });
    return el;
  }

  if (def.type === 'number') {
    el = document.createElement('input');
    el.type = 'number';
    el.className = 'provider-key-input sp-number';
    el.value = val;
    if (def.min != null) el.min = def.min;
    if (def.max != null) el.max = def.max;
    if (def.step != null) el.step = def.step;
    el.setAttribute('aria-label', def.label);
    // P51B110-C: typed-but-uncommitted words warn before a reload
    // discards them; committing (or refusing) clears the marker.
    el.addEventListener('input', () =>
      setWorkspaceDraftStatus(el, el.value !== String(getSetting(def.key))));
    el.addEventListener('change', () => {
      setWorkspaceDraftStatus(el, false);
      const n = Number(el.value);
      // Empty used to become 0 and save; out-of-range used to save
      // too (validation never checked min/max). Both refuse now.
      if (el.value.trim() === '' || !Number.isFinite(n)
        || (def.min != null && n < def.min) || (def.max != null && n > def.max)) {
        rejectValue(def, el, def.min != null && def.max != null
          ? `Enter a number from ${def.min} to ${def.max}.`
          : 'Enter a number.');
        el.value = getSetting(def.key);
        return;
      }
      if (!setSetting(def.key, n)) { el.value = getSetting(def.key); }
      else onChange();
    });
    return el;
  }

  if (def.type === 'multiselect') {
    el = document.createElement('div');
    el.className = 'sp-multiselect';
    // P51B110-C: the options alone ("Delete", "Publish") lost the
    // question they answer; name the group like its row label.
    el.setAttribute('role', 'group');
    el.setAttribute('aria-label', def.label);
    const cur = Array.isArray(val) ? val : [];
    for (const o of def.options || []) {
      const lab = document.createElement('label');
      lab.className = 'sp-check';
      const cb = document.createElement('input');
      cb.type = 'checkbox';
      cb.checked = cur.includes(o.v);
      cb.addEventListener('change', () => {
        const next = [...el.querySelectorAll('input:checked')]
          .map((i) => i.value);
        if (!setSetting(def.key, next)) { cb.checked = !cb.checked; }
        else onChange();
      });
      cb.value = o.v;
      lab.appendChild(cb);
      lab.appendChild(document.createTextNode(o.l));
      el.appendChild(lab);
    }
    return el;
  }

  // string (default)
  el = document.createElement('input');
  // FIX43-C: a web-address setting gets the URL keyboard and no
  // spellcheck/autocapitalise mangling; a JSON-shaped setting is
  // code, not prose — no red squiggles or smart quotes.
  const isUrlSetting = /url$/i.test(def.key) || /\bURL\b/.test(def.label || '');
  const isJsonSetting = /^\s*[[{]/.test(String(def.default));
  el.type = isUrlSetting ? 'url' : 'text';
  if (isUrlSetting) { el.inputMode = 'url'; el.autocomplete = 'off'; }
  if (isUrlSetting || isJsonSetting) {
    el.spellcheck = false; el.autocapitalize = 'off';
  }
  el.className = 'provider-key-input';
  el.value = val ?? '';
  if (def.placeholder) el.placeholder = def.placeholder;
  const modelBox = ['systemModel', 'defaultImageModel'].includes(def.key);
  if (modelBox) {
    el.placeholder = def.key === 'systemModel'
      ? 'Leave empty to use the chat model — or pick one'
      : 'Leave empty for the image studio default — or pick one';
    el.setAttribute('list', `sp-models-${def.key}`);
  }
  el.setAttribute('aria-label', def.label);
  el.addEventListener('input', () =>
    setWorkspaceDraftStatus(el, el.value !== String(getSetting(def.key) ?? '')));
  el.addEventListener('change', () => {
    setWorkspaceDraftStatus(el, false);
    // JSON rows: broken JSON used to save and then be ignored by
    // every reader — refuse it here, where the person can fix it.
    if (/^\s*[[{]/.test(String(def.default)) && el.value.trim()) {
      try { JSON.parse(el.value); } catch {
        rejectValue(def, el, 'That is not valid JSON, so nothing was changed. Check brackets and quotes.');
        el.value = getSetting(def.key) ?? '';
        return;
      }
    }
    if (!setSetting(def.key, el.value)) { el.value = getSetting(def.key); }
    else onChange();
  });
  if (!modelBox) return el;
  const wrap = document.createElement('span');
  const list = document.createElement('datalist');
  list.id = `sp-models-${def.key}`;
  for (const m of getModels() || []) {
    const opt = document.createElement('option');
    opt.value = m.id;
    opt.label = `${m.name || m.id} (${m.provider === 'ollama' ? 'Ollama · on this computer' : m.provider})`;
    list.appendChild(opt);
  }
  wrap.append(el, list);
  return wrap;
}

/** Build one setting row. */
function settingRow(def, opts = {}) {
  const row = document.createElement('div');
  row.className = 'sp-setting-row';
  row.dataset.key = def.key;

  const info = document.createElement('div');
  info.className = 'sp-setting-info';
  // P51B110-C: the row name is a real <label> for its control —
  // clicking the words did nothing (measured both widths), while
  // every custom-section field label focuses/toggles its field.
  const label = document.createElement('label');
  label.className = 'sp-setting-label';
  label.textContent = def.label;
  if (def.type !== 'multiselect') label.htmlFor = `sp-field-${def.key}`;
  const dot = document.createElement('span');
  dot.className = 'sp-changed-dot' + (isChanged(def) ? '' : ' hidden');
  dot.title = 'Changed from default';
  dot.setAttribute('aria-hidden', 'true');
  label.appendChild(dot);
  // The dot was title-only: screen readers never heard "changed".
  const changedNote = document.createElement('span');
  changedNote.className = 'sr-only' + (isChanged(def) ? '' : ' hidden');
  changedNote.textContent = '(changed from default)';
  label.appendChild(changedNote);
  info.appendChild(label);
  if (def.description) {
    const desc = document.createElement('div');
    desc.className = 'sp-setting-desc';
    desc.id = `sp-desc-${def.key}`;
    desc.textContent = def.description;
    info.appendChild(desc);
  }
  if (opts.showCategory) {
    const badge = document.createElement('div');
    badge.className = 'sp-cat-badge';
    badge.textContent = catLabel(def.category);
    info.appendChild(badge);
  }
  row.appendChild(info);

  const right = document.createElement('div');
  right.className = 'sp-setting-right';
  const refreshDot = () => {
    dot.classList.toggle('hidden', !isChanged(def));
    changedNote.classList.toggle('hidden', !isChanged(def));
    // P51B115-C: an unchanged row's Reset was a Tab stop on every
    // row (Chat: 28 controls + 28 Resets) and claimed "restored"
    // for a value already at default. It is a Tab stop only when
    // there is something to reset; hover/click still reach it.
    const btn = row.querySelector('.sp-reset-btn');
    if (btn) btn.tabIndex = isChanged(def) ? 0 : -1;
  };
  right.appendChild(describedControl(def, refreshDot));
  const resetBtn = document.createElement('button');
  // D-P4-A3 (F-P2-14): the reset control carries a visible "Reset" label,
  // not just an icon + title tooltip — an icon alone does not say what it
  // does. The D-POL-2 show-when-meaningful rule (hover/focus/changed) is
  // unchanged, so the label only appears where a reset is meaningful.
  resetBtn.className = 'btn-secondary btn-sm sp-reset-btn';
  resetBtn.type = 'button';
  resetBtn.title = `Reset "${def.label}" to default`;
  resetBtn.setAttribute('aria-label', resetBtn.title);
  resetBtn.innerHTML = '<i class="fa-solid fa-rotate-left" aria-hidden="true"></i> Reset';
  resetBtn.tabIndex = isChanged(def) ? 0 : -1;
  resetBtn.addEventListener('click', () => {
    if (!isChanged(def)) {
      showToast({ type: 'info', title: 'Already at default',
        message: `"${def.label}" is already at its default.` });
      return;
    }
    resetSetting(def.key);
    refreshRowControl(row, def);
    refreshDot();
    showToast({ type: 'info', title: 'Reset', message: `"${def.label}" restored to default.` });
  });
  right.appendChild(resetBtn);
  row.appendChild(right);
  return row;
}

/** Rebuild the control of an existing row (after reset). */
function refreshRowControl(row, def) {
  const right = row.querySelector('.sp-setting-right');
  const resetBtn = right.querySelector('.sp-reset-btn');
  const oldControl = right.firstChild;
  const ctrl = describedControl(def, () => {
    row.querySelector('.sp-changed-dot')?.classList.toggle('hidden', !isChanged(def));
    row.querySelector('.sp-setting-label .sr-only')
      ?.classList.toggle('hidden', !isChanged(def));
    const btn = row.querySelector('.sp-reset-btn');
    if (btn) btn.tabIndex = isChanged(def) ? 0 : -1;
  });
  right.insertBefore(ctrl, resetBtn);
  oldControl?.remove();
}

function describedControl(def, onChange) {
  const control = buildControl(def, onChange);
  if (def.type !== 'multiselect') {
    const field = control.matches('input, select, textarea')
      ? control : control.querySelector('input, select, textarea');
    if (field) field.id = `sp-field-${def.key}`;
  }
  if (def.description) {
    const fields = control.matches('input, select, textarea') ? [control] : control.querySelectorAll('input, select, textarea');
    for (const field of fields) field.setAttribute('aria-describedby', `sp-desc-${def.key}`);
  }
  return control;
}

const SAVE_STATUS = {
  saving: 'Saving settings…',
  saved: 'Settings saved.',
  retrying: 'Connection interrupted. Retrying save…',
  failed: 'The server could not save your changes. They are still applied in this tab.',
};

function renderSaveStatus() {
  const status = document.getElementById('spSaveStatus');
  if (!status) return;
  const state = getSettingsSaveState();
  // P14-UI7: a save that finished before Settings opened (login sync)
  // is not news — "Settings saved." showed before any change. Only a
  // save the user watches happen earns the line; saving/failed on
  // open still show, they need attention.
  if (!status.dataset.spSaveArmed) {
    status.dataset.spSaveArmed = '1';
    if (state === 'saved') { status.textContent = ''; return; }
  }
  status.textContent = SAVE_STATUS[state] || '';
  document.getElementById('spRetrySave').hidden = state !== 'failed';
}

document.addEventListener('sangam:settings-save-state', renderSaveStatus);

// RO-D: one live settings-search Back registration (below). Leaving
// the Settings tab disarms it, so Back on another tab is never
// swallowed by a search nobody can see.
let disarmSettingsSearchBack = null;
document.addEventListener('sangam:tab-changed', (event) => {
  if (event.detail?.destination !== 'settings') disarmSettingsSearchBack?.();
});

/** Render the Settings page into bodyEl. */
export function renderSettingsPage(bodyEl) {
  let activeCategory = 'general';
  let activeSection = null;
  const activeGroup = {}; // category -> group id (P7-UI-2 sub-nav)
  let query = '';
  let backQuery = ''; // P51B115-C: search words a result landing came from
  let connectorSearch;
  const sectionReady = new WeakMap();
  let listRevision = 0;

  bodyEl.innerHTML = `
    <div class="sp-page">
      <aside class="sp-sidebar" aria-label="Settings list">
        <div class="sp-search">
          <i class="fa-solid fa-magnifying-glass" aria-hidden="true"></i>
          <input type="search" id="spSearchInput" name="settings-search" autocomplete="off" class="provider-key-input" placeholder="Search settings…" aria-label="Search settings" aria-controls="spList">
          <button type="button" id="spSearchClear" class="sp-search-clear" aria-label="Clear settings search" hidden><i class="fa-solid fa-xmark" aria-hidden="true"></i></button>
        </div>
        <nav class="sp-cats" id="spCats" aria-label="Settings categories"></nav>
      </aside>
      <section class="sp-main" aria-labelledby="spTitle">
        <div class="sp-header">
          <h2 id="spTitle">General</h2>
          <div class="sp-actions">
            <button class="btn-secondary btn-sm" id="spExport" type="button" title="Download a copy of your settings (JSON file)"><i class="fa-solid fa-download" aria-hidden="true"></i> Export settings</button>
            <button class="btn-secondary btn-sm" id="spImportBtn" type="button" title="Bring back settings from a copy you exported"><i class="fa-solid fa-upload" aria-hidden="true"></i> Import settings</button>
            <input type="file" id="spImportFile" accept="application/json" hidden>
            <button class="btn-secondary btn-sm sp-danger" id="spResetAll" type="button" title="Reset all settings to their defaults"><i class="fa-solid fa-rotate-left" aria-hidden="true"></i> Reset all settings</button>
          </div>
        </div>
        <p class="sp-cat-hint" id="spCatHint"></p>
        <div id="spBackRow" hidden></div>
        <div class="sp-save-row">
          <p id="spSaveStatus" role="status" tabindex="-1"></p>
          <button type="button" class="btn-secondary btn-sm" id="spRetrySave" hidden>Try saving again</button>
        </div>
        <p id="spSearchStatus" class="sr-only" role="status"></p>
        <div class="sp-list" id="spList"></div>
      </section>
    </div>`;

  const catsEl = bodyEl.querySelector('#spCats');
  const listEl = bodyEl.querySelector('#spList');
  const titleEl = bodyEl.querySelector('#spTitle');
  const searchInput = bodyEl.querySelector('#spSearchInput');
  bodyEl.querySelector('#spRetrySave').addEventListener('click', () => {
    bodyEl.querySelector('#spSaveStatus').focus();
    retrySettingsSave();
  });
  renderSaveStatus();
  const searchStatus = bodyEl.querySelector('#spSearchStatus');
  const searchClearBtn = bodyEl.querySelector('#spSearchClear');
  // RO-D: phone Back from settings search went straight to the Chat
  // tab (and the next Back left Sangam): searching and landing on a
  // result pushed no history, so Back ate the Settings tab entry.
  // Register the search with the overlay Back stack (focus_trap):
  // Back from a result landing returns to the results, Back from
  // the results clears the search, and only then does Back leave
  // Settings. Clearing by tap/Escape/category consumes the entry,
  // so no dead Back remains (measured desktop + 390px).
  disarmSettingsSearchBack?.();
  const restoreSearch = () => {
    query = backQuery; backQuery = '';
    searchInput.value = query;
    searchClearBtn.hidden = false;
    renderCats(); renderList();
  };
  const searchBack = () => {
    if (backQuery && !query) {
      restoreSearch();
      // Desktop keeps the keyboard flow; on a phone, focusing would
      // pop the keyboard up over the results Back just returned to.
      if (!matchMedia('(pointer:coarse)').matches) searchInput.focus();
      pushOverlayHistory(searchBack); // next Back clears the search
    } else if (query) {
      query = ''; searchInput.value = '';
      searchClearBtn.hidden = true;
      renderCats(); renderList();
    }
  };
  const syncSearchBack = () => {
    if (query || backQuery) pushOverlayHistory(searchBack);
    else popOverlayHistory(searchBack);
  };
  disarmSettingsSearchBack = () => popOverlayHistory(searchBack);
  const navEl = document.createElement('div');
  const rowsEl = document.createElement('div');
  const customEl = document.createElement('div');
  listEl.append(navEl, rowsEl, customEl);

  function countChanged(catId) {
    return SETTINGS_SCHEMA.filter((s) => s.category === catId && isChanged(s)).length;
  }

  // D-P4-A3 (F-P2-15): scroll-state fade for the category list, same
  // pattern as the tab strip (syncTabStripOverflow). The flags are
  // re-synced after every renderCats, which rebuilds the list.
  function syncCatsOverflow() {
    catsEl.dataset.overflowTop = catsEl.scrollTop > 0 ? '1' : '0';
    catsEl.dataset.overflowBottom =
      catsEl.scrollTop + catsEl.clientHeight < catsEl.scrollHeight - 1 ? '1' : '0';
  }
  catsEl.addEventListener('scroll', syncCatsOverflow, { passive: true });

  function renderCats() {
    const focused = catsEl.contains(document.activeElement) ? document.activeElement : null;
    const focusedCategory = focused?.dataset.cat;
    catsEl.innerHTML = '';
    for (const c of SETTING_CATEGORIES) {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'sp-cat' + (c.id === activeCategory && !query ? ' active' : '');
      b.dataset.cat = c.id;
      if (c.id === activeCategory && !query) b.setAttribute('aria-current', 'page');
      const n = countChanged(c.id);
      // D-P4-A3 (F-P2-05): the count is settings changed from their
      // defaults in this category (e.g. 1 after switching theme) — say
      // so in the tooltip and the button's accessible name, not just "1".
      b.innerHTML = `<i class="fa-solid ${escapeHtml(c.icon)}" aria-hidden="true"></i><span>${escapeHtml(catLabel(c.id))}</span>`
        + (n ? `<span class="sp-cat-count" title="${n} setting${n === 1 ? '' : 's'} changed from default">${n}</span>` : '');
      if (n) b.setAttribute('aria-label', `${c.label} — ${n} setting${n === 1 ? '' : 's'} changed from default`);
      b.addEventListener('click', () => { backQuery = ''; showCategory(c.id); });
      catsEl.appendChild(b);
      if (focusedCategory === c.id) b.focus({ preventScroll: true });
    }
    syncCatsOverflow();
    syncCatsTabStops();
    if (window.matchMedia('(max-width:760px)').matches) {
      catsEl.querySelector('.active')?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    }
  }

  // P13-UI6: the settings nav is ONE Tab stop, not 19 on every
  // Settings page. Arrow keys move through the category list,
  // Home/End jump; the active entry is where Tab lands.
  function syncCatsTabStops(preferred) {
    const items = [...catsEl.querySelectorAll('button.sp-cat')];
    if (!items.length) return;
    const active = preferred && items.includes(preferred) ? preferred
      : items.find((b) => b.classList.contains('active')) || items[0];
    items.forEach((b) => { b.tabIndex = b === active ? 0 : -1; });
  }

  catsEl.addEventListener('keydown', (e) => {
    const current = e.target.closest?.('button.sp-cat');
    if (!current) return;
    const items = [...catsEl.querySelectorAll('button.sp-cat')];
    const index = items.indexOf(current);
    const rtl = document.documentElement.dir === 'rtl';
    const target = e.key === 'ArrowDown' || e.key === (rtl ? 'ArrowLeft' : 'ArrowRight') ? items[index + 1]
      : e.key === 'ArrowUp' || e.key === (rtl ? 'ArrowRight' : 'ArrowLeft') ? items[index - 1]
      : e.key === 'Home' ? items[0]
      : e.key === 'End' ? items.at(-1)
      : null;
    if (!target) return;
    e.preventDefault();
    syncCatsTabStops(target);
    target.focus();
  });
  catsEl.addEventListener('focusin', (e) => {
    const current = e.target.closest?.('button.sp-cat');
    if (current) syncCatsTabStops(current);
  });

  // P51B2-D: a category/group switch replaces the whole list, so
  // keeping the old scroll position lands mid-page (the measured
  // ~0.42 jump on Appearance). Start at the top like Claude/ChatGPT
  // settings; section deep links keep their own scroll below.
  function resetSettingsScroll() {
    listEl.scrollTop = 0;
    for (let el = listEl.parentElement; el && el !== document.body;
         el = el.parentElement) {
      if (el.scrollTop > 0) el.scrollTop = 0;
    }
    // Narrow screens stack the category list above the content, so
    // "top" still leaves the chosen category ~1100px below the fold.
    // Bring its heading into view; desktop already shows it.
    if (getComputedStyle(listEl).overflowY === 'visible') {
      titleEl.scrollIntoView({ block: 'start' });
    }
  }

  function showCategory(category, sectionId, selector) {
    activeCategory = category;
    activeSection = sectionId || null;
    if (sectionId && CATEGORY_GROUPS[category]) {
      const owner = CATEGORY_GROUPS[category].find((g) => g.sections.includes(sectionId));
      if (owner) activeGroup[category] = owner.id;
    }
    query = '';
    searchInput.value = '';
    const clearBtn = bodyEl.querySelector('#spSearchClear');
    if (clearBtn) clearBtn.hidden = true;
    syncSearchBack(); // RO-D: landing stays armed; plain nav disarms
    renderCats();
    renderList(sectionId);
    if (!sectionId) { resetSettingsScroll(); return; }
    const target = listEl.querySelector(`[data-settings-section="${CSS.escape(sectionId)}"]`);
    target?.focus({ preventScroll: true });
    target?.scrollIntoView({ block: 'start' });
    // Sections above the target load asynchronously (provider keys,
    // routes, doctor…); their expansion pushes the target down after
    // this scroll, so a deep link would land on the wrong section.
    // Re-scroll once every section on the page has settled — but only
    // if the user hasn't moved on (focus still on the target).
    const revision = listRevision;
    const hosts = [...listEl.querySelectorAll('[data-settings-section]')];
    // RP-A: focus may already sit on the landed field (below), not
    // only on the section host — either means the user hasn't moved on.
    const stillLanding = () => revision === listRevision && target?.isConnected
      && !target.hidden
      && (document.activeElement === target || target.contains(document.activeElement));
    Promise.all(hosts.map((host) => sectionReady.get(host) || Promise.resolve())).then(() => {
      if (!stillLanding() || document.activeElement !== target) return;
      target.scrollIntoView({ block: 'start' });
    });
    if (!selector || !target) return;
    const focusField = () => {
      if (!stillLanding()) return false;
      const field = target.querySelector(selector);
      if (!field?.getClientRects().length || field.matches(':disabled, [aria-disabled="true"]')) return false;
      const details = field.closest('details');
      if (details && field.tagName === 'SUMMARY') details.open = true;
      field.focus({ preventScroll: true });
      // Centre the field: 'nearest' parked it at the list edge, so
      // Delete account landed on blank boxes with its heading and
      // labels scrolled away, and Colour vision at the bottom edge
      // with its options below the fold (measured desktop + 390px).
      field.scrollIntoView({ block: 'center' });
      return true;
    };
    // RP-A: a field already on the page (the public-links summary is
    // rendered at once, while its section keeps loading ledgers and
    // counts for seconds) opens and takes focus now, not only after
    // the whole section settles — measured 3.8s desktop, 1.7s phone.
    // A field that only appears after loading still waits for ready,
    // and a landed field is re-centred once settling pushes it, as
    // long as focus stayed on it.
    if (focusField()) {
      Promise.resolve(sectionReady.get(target)).then(() => {
        if (stillLanding() && document.activeElement !== target) {
          document.activeElement.scrollIntoView({ block: 'center' });
        }
      });
    } else {
      Promise.resolve(sectionReady.get(target)).then(focusField);
    }
  }

  function sectionResult(section, control) {
    const row = document.createElement('div');
    row.className = 'sp-setting-row';
    const info = document.createElement('div');
    info.className = 'sp-setting-info';
    const title = document.createElement('button');
    title.type = 'button';
    title.className = 'btn-secondary btn-sm';
    title.textContent = control?.[0] || section.label;
    title.addEventListener('click', () => { backQuery = query; showCategory(section.category, section.id, control?.[2]); });
    const description = document.createElement('p');
    description.className = 'sp-setting-desc';
    description.textContent = control?.[1] || section.description;
    const badge = document.createElement('span');
    badge.className = 'sp-cat-badge';
    badge.textContent = control ? section.label : catLabel(section.category);
    info.append(title, description, badge);
    row.append(info);
    return row;
  }

  function headerResult([label, description, selector]) {
    const row = document.createElement('div');
    row.className = 'sp-setting-row';
    const info = document.createElement('div');
    info.className = 'sp-setting-info';
    const title = document.createElement('button');
    title.type = 'button';
    title.className = 'btn-secondary btn-sm';
    title.textContent = label;
    title.addEventListener('click', () => {
      const target = bodyEl.querySelector(selector);
      target?.scrollIntoView({ block: 'center' });
      target?.focus({ preventScroll: true });
    });
    const desc = document.createElement('p');
    desc.className = 'sp-setting-desc';
    desc.textContent = description;
    const badge = document.createElement('span');
    badge.className = 'sp-cat-badge';
    badge.textContent = 'Settings';
    info.append(title, desc, badge);
    row.append(info);
    return row;
  }

  function renderList(targetSectionId) {
    listRevision++;
    navEl.replaceChildren();
    // P51B115-C: landing on a search result wiped the search
    // words — a wrong result meant retyping to get back. The way
    // back stays named until the person navigates elsewhere.
    const backRow = bodyEl.querySelector('#spBackRow');
    if (backRow) {
      backRow.hidden = !backQuery || Boolean(query);
      backRow.replaceChildren();
      if (!backRow.hidden) {
        const back = document.createElement('button');
        back.type = 'button';
        back.className = 'btn-secondary btn-sm';
        back.textContent = `Back to search results for \u201c${backQuery}\u201d`;
        back.addEventListener('click', () => {
          restoreSearch();
          syncSearchBack(); // RO-D: Back now clears these results
          searchInput.focus();
        });
        backRow.append(back);
      }
    }
    listEl.dataset.category = query ? 'search' : activeCategory;
    rowsEl.replaceChildren();
    for (const host of [...customEl.children]) {
      if (host.matches('[data-workspace-draft="true"]') || hostUnsaved(host)
        || host.querySelector('[data-workspace-draft="true"], [data-workspace-pending-action], [data-settings-retain]')) {
        const grp = CATEGORY_GROUPS[activeCategory];
        const inGroup = !grp || grp.find((g) => g.id === activeGroup[activeCategory])
          ?.sections.includes(host.dataset.settingsSection);
        host.hidden = Boolean(query) || host.dataset.category !== activeCategory || !inGroup;
      } else host.remove();
    }
    searchStatus.textContent = '';
    let defs;
    if (query) {
      const qwords = query.toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);
      // P51B121-C: typing a category's own name finds that category.
      // Single words already landed there (115), but the full name
      // found almost nothing — 'chat & composer' gave 1 result,
      // 'voice & output' 1, 'agents & safety' led with a Privacy
      // result and 'models & providers' with Allow remote
      // benchmark — because rows do not match on their category
      // (104 flood guard) and the category bonus was single-word
      // only. When every typed word is part of one category name,
      // that category's own places are the results.
      // P51B125-C: a one-word category name typed in full is the
      // same intent ('appearance' found 2 of its places, 'writing'
      // only cleanup) — exact label only, so 'chat'/'voice' partial
      // words keep the flood guard.
      const namedCategory = SETTING_CATEGORIES.find((c) => {
        const words = catLabel(c.id).toLowerCase()
          .split(/[^a-z0-9]+/).filter(Boolean);
        return qwords.length >= 2
          ? qwords.every((w) => words.includes(w))
          : words.length === 1 && words[0] === qwords[0];
      }) || null;
      // REF-4 (D-REF-15): keys with a friendly editor never surface as
      // schema rows — in search results either, or the row would still be
      // editable through search. The friendly sections match the same
      // queries via CUSTOM_SECTIONS / CUSTOM_CONTROLS instead.
      defs = searchSettings(query).filter((def) => !FRIENDLY_EDITOR_ONLY_KEYS.has(def.key));
      if (namedCategory) {
        const seen = new Set(defs.map((def) => def.key));
        defs = [...defs, ...SETTINGS_SCHEMA.filter((def) =>
          def.category === namedCategory.id
          && !FRIENDLY_EDITOR_ONLY_KEYS.has(def.key)
          && !seen.has(def.key))];
      }
      const controls = CUSTOM_SECTIONS.flatMap((section) =>
        (CUSTOM_CONTROLS[section.id] || []).filter(([label, description, , terms, labelOnly]) =>
          matchesSettingsQuery(query, labelOnly ? [label, terms] : [label, description, terms]))
          .map((control) => ({ section, control })));
      // P51B84-SETTINGS: search finds the one place — a section whose
      // own control already matched does not also appear as a second
      // result for the same thing. P51B126-H: unless the typed words
      // name the section itself ("design" -> Design your Sangam):
      // suppressing it led with the obscure "Design preview opens
      // at" row and ArrowDown landed on its select.
      const controlSections = new Set(controls.map(({ section }) => section.id));
      const namedSection = (section) => {
        const words = section.label.toLowerCase().split(/[^a-z0-9]+/)
          .filter(Boolean).map((w) => w.replace(/s$/, ''));
        const q = qwords.map((w) => w.replace(/s$/, ''));
        if (q.length && words.some((_, i) => q.every((w, j) => words[i + j] === w))) {
          return true;
        }
        // RAJ judge: "LAN device QR" names the Devices section
        // in its own label+terms, but the new QR control inside
        // it also matched and suppressed the section result —
        // the section a query names stays beside its control.
        return matchesSettingsQuery(query, [section.label, section.terms])
          && q.some((w) => words.some((x) => x.startsWith(w)));
      };
      // G5: no duplicate for a control named as its section.
      const sections = CUSTOM_SECTIONS.filter((section) =>
        (!controlSections.has(section.id) || (namedSection(section)
          && !controls.some(({ section: s, control }) =>
            s.id === section.id && control[0] === section.label)))
        && (section.category === namedCategory?.id
          || matchesSettingsQuery(query, [
            section.label, section.description, section.terms, catLabel(section.category),
          ])));
      // Label/terms only: Import's description ("settings from a
      // copy you exported") made it a hit for "export settings".
      const headerActions = HEADER_ACTIONS.filter(([label, , , terms]) =>
        matchesSettingsQuery(query, [label, terms]));
      const search = query;
      titleEl.textContent = 'Search results';
      const hintEl = bodyEl.querySelector('#spCatHint');
      if (hintEl) hintEl.textContent = 'Each result goes to the one place that setting lives.';
      const connectedResults = document.createElement('div');
      const empty = document.createElement('p');
      empty.className = 'no-results';
      // RAC-F: a typo gets a one-tap correction, not a dead end.
      const suggestion = settingsSearchSuggestion(search, [
        ...CUSTOM_SECTIONS.flatMap((s) => [s.label, s.terms]),
        ...Object.values(CUSTOM_CONTROLS).flat()
          .flatMap(([label, , , terms]) => [label, terms]),
        ...HEADER_ACTIONS.flatMap(([label, , , terms]) => [label, terms]),
      ]);
      if (suggestion) {
        empty.textContent = `No settings match “${search}”. Did you mean `;
        const fix = document.createElement('button');
        fix.type = 'button';
        fix.className = 'btn-secondary btn-sm';
        fix.textContent = `“${suggestion}”`;
        fix.setAttribute('aria-label',
          `Search settings for ${suggestion}`);
        fix.addEventListener('click', () => {
          searchInput.value = suggestion;
          searchInput.dispatchEvent(
            new Event('input', { bubbles: true }));
          searchInput.focus();
        });
        empty.append(fix,
          document.createTextNode('? Or choose a category on the left.'));
      } else {
        empty.textContent = `No settings match “${search}”. Try fewer words — for example “backup”, “colour” or “password” — or choose a category on the left.`;
      }
      const announce = (count) => {
        searchStatus.textContent = `${count} ${count === 1 ? 'match' : 'matches'} for “${search}”.`;
        empty.hidden = count > 0;
      };
      // P51B85-C: the result named what you typed comes first —
      // "memory" used to lead with Search tuning (description
      // match) ahead of Memories; "model" buried Model catalogue
      // under provider keys. Label matches first, then the rest.
      // P51B89-B: rank by where the match lives across every kind
      // of result — label, then terms/options, then description.
      // "enter" led with a description match ("Enter a model
      // name") over Send message with (Enter is its option).
      const stem = (w) => w.replace(/ies$/, 'y').replace(/(s|x|z|ch|sh)es$/, '$1').replace(/([^s])s$/, '$1');
      // P51B104-C: an exact word outranks a prefix of a longer,
      // different word in the same tier — 'lan' led with Language
      // and Landing ahead of the LAN rows, 'research' with the
      // researcher preset, 'web' with webhook/website, 'import'
      // with important. Partial typing ('notif') still matches.
      // RQ-E: rank on the words that name a place, not filler —
      // "change colour" scored every result 0 (no label says
      // "change"), so Theme led Accent colour by list order.
      const scoreWords = settingsSearchWords(query);
      const hit = (text, exact) => { const ws = (text || '').toLowerCase()
          .split(/[^a-z0-9]+/).filter(Boolean);
        return scoreWords.length > 0 && scoreWords.every((w) => ws.some((x) => exact
          ? (x === w || x === stem(w) || stem(x) === w)
          : (x.startsWith(w) || x.startsWith(stem(w))))); };
      // P51B125-C: an exact word in the terms outranks a mere
      // prefix of a different label word ('mic' led with
      // Microsoft 365 ahead of Voice).
      const score = (label, terms, desc, category) =>
        (hit(label, true) ? 7 : hit(terms, true) ? 6
        : hit(label) ? 5 : hit(desc, true) ? 4
        : hit(terms) ? 3 : hit(desc) ? 1 : 0)
        // The result named with what you typed first: 'chat' led
        // with Recent chats ahead of Chat width.
        + ((label || '').toLowerCase().startsWith(scoreWords[0] || '')
          && (label || '').split(/[^a-z0-9]+/).filter(Boolean).length <= 3 ? 0.5 : 0)
        // P51B115-C: the exact name beats a longer name starting
        // with it ('Web search' led with 'Web search test query'),
        // and a category word lands on that category's own places
        // first ('general' led with Technical depth, 'privacy'
        // with Your actions & filters).
        + ((label || '').toLowerCase() === query.toLowerCase() ? 2 : 0)
        // P51B121-C: the category bonus covers the full category
        // name too, not only one word of it.
        + (category && qwords.every((w) =>
            catLabel(category).toLowerCase().split(/[^a-z0-9]+/)
              .includes(w)) ? 5 : 0);
      // P51B121-C: for a category-name search the map comes first —
      // the category's sections, then its named controls, then its
      // rows — so an obscure description match inside the category
      // (Allow remote benchmark) never leads its own category.
      const kind = (category, weight) =>
        namedCategory && category === namedCategory.id ? weight : 0;
      // H5: one typed word that exactly names a place must not
      // also list prefix lookalikes ('mic' -> Microsoft 365,
      // 'lan' -> Language, 'key' -> keyboard rows). A result
      // whose only match is a longer label word starting with the
      // typed word drops when an exact label/terms match exists;
      // partial typing with no exact match ('notif', 'art')
      // still finds its places.
      const exactHit = (label, terms) => hit(label, true) || hit(terms, true);
      const lookalike = (label, terms, desc) => qwords.length === 1
        && !exactHit(label, terms) && !hit(desc, true) && hit(label);
      let ranked = [
        ...headerActions.map((action) => ({
          el: headerResult(action), look: lookalike(action[0], action[3], action[1]),
          exact: exactHit(action[0], action[3]),
          s: score(action[0], action[3], action[1]) })),
        ...controls.map(({ section, control }) => ({
          el: sectionResult(section, control),
          look: lookalike(control[0], control[3], control[1]),
          exact: exactHit(control[0], control[3]),
          s: score(control[0], control[3], control[1], section.category)
            + kind(section.category, 0.3) })),
        ...sections.map((section) => ({ el: sectionResult(section),
          look: lookalike(section.label, section.terms, section.description),
          exact: exactHit(section.label, section.terms),
          s: score(section.label, section.terms, section.description,
            section.category) + kind(section.category, 0.6)
            + (namedSection(section) ? 1 : 0) })),
        ...defs.map((def) => ({
          el: settingRow(def, { showCategory: true }),
          look: lookalike(def.label,
            (def.options || []).map((o) => o.l).join(' '), def.description),
          exact: exactHit(def.label,
            (def.options || []).map((o) => o.l).join(' ')),
          s: score(def.label,
            (def.options || []).map((o) => o.l).join(' '),
            def.description, def.category) + kind(def.category, 0.15) })),
      ].sort((a, b) => b.s - a.s);
      const exactExists = ranked.some((r) => r.exact);
      if (exactExists) ranked = ranked.filter((r) => !r.look);
      for (const { el, s } of ranked) el.dataset.searchScore = s;
      rowsEl.append(...ranked.map(({ el }) => el), connectedResults, empty);
      announce(ranked.length);
      connectorSearch ??= readConnectorStatuses().catch(() => []);
      connectorSearch.then((items) => {
        if (!connectedResults.isConnected) return;
        const section = CUSTOM_SECTIONS.find(({ id }) => id === 'connectors');
        // Name only: generic connect terms made every connected
        // service a result for 'connect' (23 results).
        const matches = items.filter(({ name, label }) =>
          matchesSettingsQuery(search, [name, label])
          && !(exactExists && lookalike(label,
            'connect disconnect authorization service',
            'View the connection status or manage access to this service.')));
        // P51B104-C: connected services rank with everything else —
        // an exact 'Slack' result used to append below every other
        // match because it arrived asynchronously.
        for (const { name, label } of matches) {
          const el = sectionResult(section, [
            label, 'View the connection status or manage access to this service.',
            `[data-connector="${CSS.escape(name)}"]`,
          ]);
          const s = score(label, 'connect disconnect authorization service',
            'View the connection status or manage access to this service.',
            section.category);
          el.dataset.searchScore = s;
          const before = [...rowsEl.children].find((child) =>
            child !== connectedResults && child !== empty
            && Number(child.dataset.searchScore || 0) < s) || empty;
          rowsEl.insertBefore(el, before);
        }
        announce(ranked.length + matches.length);
      });
      return;
    } else {
      // REF-4 (D-REF-15): friendly-editor-only keys have no schema row.
      defs = SETTINGS_SCHEMA.filter((s) => s.category === activeCategory && !FRIENDLY_EDITOR_ONLY_KEYS.has(s.key));
      titleEl.textContent = catLabel(activeCategory);
      const hintEl = bodyEl.querySelector('#spCatHint');
      if (hintEl) hintEl.textContent = CATEGORY_HINTS[activeCategory] || '';
      const groups = CATEGORY_GROUPS[activeCategory];
      if (groups) {
        if (!groups.some((g) => g.id === activeGroup[activeCategory])) {
          activeGroup[activeCategory] = groups[0].id;
        }
        const group = groups.find((g) => g.id === activeGroup[activeCategory]);
        // P51B85-C: group order is the order on screen — filtering
        // kept schema order, so Notifications showed the sound
        // switch last and Opening buried the landing choice.
        const keyOrder = group.schemaKeys || [];
        defs = defs.filter((def) => keyOrder.includes(def.key))
          .sort((a, b) => keyOrder.indexOf(a.key) - keyOrder.indexOf(b.key));
        const nav = document.createElement('nav');
        nav.className = 'sp-subnav';
        nav.setAttribute('aria-label', `${catLabel(activeCategory)} sections`);
        for (const g of groups) {
          const chip = document.createElement('button');
          chip.type = 'button';
          chip.className = 'sp-subnav-chip' + (g.id === group.id ? ' active' : '');
          chip.dataset.settingsGroup = g.id;
          chip.textContent = g.label;
          // FIX33-C: on phones the General > Notifications chip shared
          // its exact name with the top-bar notifications bell — two
          // different destinations, one name. Name the category too;
          // the visible words stay inside the name.
          chip.setAttribute('aria-label', `${catLabel(activeCategory)}: ${g.label}`);
          if (g.id === group.id) chip.setAttribute('aria-current', 'page');
          chip.addEventListener('click', () => {
            backQuery = '';
            syncSearchBack(); // RO-D: leaving the landing disarms
            activeGroup[activeCategory] = g.id;
            activeSection = null;
            renderList();
            resetSettingsScroll();
            listEl.querySelector(`[data-settings-group="${g.id}"]`)?.focus({ preventScroll: true });
          });
          nav.append(chip);
        }
        navEl.append(nav);
        // P51B101-C: section chips are one Tab stop with arrows,
        // like the category nav beside them.
        syncRovingTabStops(nav, '.sp-subnav-chip',
          nav.querySelector('.sp-subnav-chip.active'));
      }
    }
    const rowGroups = !query && ROW_GROUPS[activeCategory];
    if (rowGroups) {
      const byKey = new Map(defs.map((d) => [d.key, d]));
      const placed = new Set();
      for (const [heading, keys] of rowGroups) {
        const rows = keys.filter((k) => byKey.has(k));
        if (!rows.length) continue;
        const h = document.createElement('h3');
        h.className = 'sp-row-group';
        h.textContent = heading;
        rowsEl.appendChild(h);
        for (const k of rows) { rowsEl.appendChild(settingRow(byKey.get(k))); placed.add(k); }
      }
      // A future key with no group still shows — never search-only.
      const rest = defs.filter((d) => !placed.has(d.key));
      if (rest.length) {
        const h = document.createElement('h3');
        h.className = 'sp-row-group';
        h.textContent = 'More';
        rowsEl.appendChild(h);
        for (const def of rest) rowsEl.appendChild(settingRow(def));
      }
    } else {
      const heading = !query && defs.length && (ROW_HEADINGS[
        `${activeCategory}/${activeGroup[activeCategory]}`]
        || ROW_HEADINGS[activeCategory]);
      if (heading) {
        const h = document.createElement('h3');
        h.className = 'sp-row-group';
        h.textContent = heading;
        rowsEl.appendChild(h);
      }
      for (const def of defs) {
        rowsEl.appendChild(settingRow(def));
      }
    }
    // Phase 8 B2: custom sections migrated from the legacy modal.
    const groups = CATEGORY_GROUPS[activeCategory];
    const allowed = groups
      ? new Set(groups.find((g) => g.id === activeGroup[activeCategory])?.sections || [])
      : null;
    // P51B84-SETTINGS: where a friendly section is the main editor
    // (Design, Voice) it comes first and the remaining rows follow;
    // grouped categories keep sub-nav first. P51B104-C: Knowledge
    // and Usage rows come first — the memory switches sat below
    // Search tuning (developer depth) and 'Usage screen opens on'
    // below the whole Budgets ledger.
    // P51B115-C: All models opened with Default image model /
    // System model above Default & pinned models — the model new
    // chats start with was not first in its own group.
    if (['appearance', 'voice_output'].includes(activeCategory)
      || (activeCategory === 'models'
        && activeGroup[activeCategory] === 'catalog')) {
      listEl.append(navEl, customEl, rowsEl);
    } else {
      listEl.append(navEl, rowsEl, customEl);
    }
    renderCustomSections(customEl, activeCategory, targetSectionId, allowed);
    // D-STAB14-13: no version line here — the About section
    // (renderAboutSection, SG-0173) is the single home for version
    // info. Rendering it here too duplicated the exact text whenever
    // an update was available (the full app-smoke failed on it).
  }

  /**
   * Custom (non-schema) sections per category, migrated from the old modal.
   * Rendered after the schema rows. Each render is guarded: a throwing
   * section shows an inline error instead of hanging on "Loading…".
   */
  function safeRender(fn, list, label) {
    const report = (error) => {
      if (!list.isConnected) return;
      console.warn(`[settings] section "${label}" failed`, error);
      const hint = document.createElement('p');
      hint.className = 'settings-hint settings-error-hint';
      hint.textContent = `Could not load ${label}. ${error?.message || error}`;
      list.append(hint);
    };
    try {
      return Promise.resolve(fn(list)).catch(report);
    } catch (error) {
      report(error);
    }
  }

  function renderCustomSections(list, category, targetSectionId, allowed = null) {
    // P51B85-C: the group's section list is the order on screen.
    // Rendering in CUSTOM_SECTIONS order put About before Shortcuts,
    // the model catalogue before Default & pinned models, and
    // Search tuning (developer depth) before Memories.
    const order = allowed ? [...allowed]
      : (category === 'knowledge' ? ['memory', 'retrieval-tuning'] : []);
    const entries = CUSTOM_SECTIONS.filter((section) => section.category === category
      && (!allowed || allowed.has(section.id)))
      .sort((a, b) => (order.indexOf(a.id) + 1 || 99) - (order.indexOf(b.id) + 1 || 99));
    for (const entry of entries) {
      const retained = list.querySelector(`[data-settings-section="${CSS.escape(entry.id)}"]`);
      if (retained) {
        retained.hidden = false;
        list.append(retained);
        continue;
      }
      const host = document.createElement('section');
      host.dataset.settingsSection = entry.id;
      host.dataset.category = category;
      host.setAttribute('aria-label', entry.label);
      host.tabIndex = -1;
      list.append(host);
      wireHostDraft(host);
      if (!entry.flag) {
        const ready = safeRender(entry.render, host, entry.label);
        sectionReady.set(host, ready);
        Promise.resolve(ready).then(() => snapshotHost(host));
        continue;
      }
      host.hidden = entry.id !== targetSectionId;
      const status = document.createElement('p');
      status.className = 'settings-hint';
      status.setAttribute('role', 'status');
      status.textContent = 'Checking Analytics availability…';
      host.append(status);
      // OPT-8: shared getter — one /features request for the whole startup.
      const ready = getFeatures().then((features) => {
        if (!host.isConnected) return;
        if (!features?.[entry.flag]) {
          // D-POL-9 (R-02): the host must NOT stay hidden here — the
          // status text lives inside it, so a hidden host rendered the
          // whole Usage page blank when Analytics was off.
          host.hidden = false;
          status.textContent = 'Usage analytics is off. Turn on Analytics in Features to see usage.';
          const enable = document.createElement('button');
          enable.type = 'button';
          enable.className = 'btn-secondary btn-sm';
          enable.textContent = 'Turn on Analytics';
          enable.addEventListener('click', async () => {
            enable.disabled = true;
            try {
              const { apiPost } = await import('../../shared/http.js');
              const { updateFeaturesCache } = await import('../../shared/features.js');
              const data = await (await apiPost('/features/analytics', { enabled: true })).json();
              updateFeaturesCache(data.features);
              document.dispatchEvent(new CustomEvent('sangam:features-changed',
                { detail: { features: data.features || {} } }));
              status.remove();
              enable.remove();
              await safeRender(entry.render, host, entry.label);
            } catch (err) {
              status.textContent = `Could not turn on Analytics: ${err?.message || String(err)}`;
              enable.disabled = false;
            }
          });
          host.append(enable);
          return;
        }
        host.hidden = false;
        status.remove();
        return safeRender(entry.render, host, entry.label);
      }).catch(() => {
        status.textContent = 'Could not check Analytics availability.';
      });
      sectionReady.set(host, ready);
      Promise.resolve(ready).then(() => snapshotHost(host));
    }
  }

  // Keep "changed" dots/badges fresh when settings change elsewhere
  // (guard: tabs re-rendering shouldn't stack listeners)
  if (!bodyEl.dataset.spWired) {
    bodyEl.dataset.spWired = '1';
    document.addEventListener('sangam:settings-changed', () => {
      if (bodyEl.isConnected) renderCats();
    });
    // P9-I18N: category names + page title follow the interface language.
    document.addEventListener('sangam:language-changed', () => {
      if (!bodyEl.isConnected) return;
      renderCats();
      if (!query) titleEl.textContent = catLabel(activeCategory);
    });
  }

  const searchClear = bodyEl.querySelector('#spSearchClear');
  searchClear.addEventListener('click', () => {
    showCategory(activeCategory);
    searchInput.focus();
  });
  searchInput.addEventListener('input', () => {
    backQuery = '';
    query = searchInput.value.trim();
    searchClear.hidden = !query;
    syncSearchBack(); // RO-D: first word arms Back; erasing disarms
    renderCats();
    renderList();
  });
  searchInput.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && query) {
      event.preventDefault();
      event.stopPropagation();
      showCategory(activeCategory);
      return;
    }
    // P51B101-C: ArrowDown/Enter go to the first result, like chat
    // search. They did nothing, so keyboard users Tabbed through
    // clear + categories + Export/Import/Reset to reach a result.
    // Enter only moves focus — a result row can be a live switch,
    // and Enter must never toggle it unseen.
    if (!query || event.isComposing
        || (event.key !== 'ArrowDown' && event.key !== 'Enter')) return;
    const first = [...rowsEl.querySelectorAll(
      'button, input, select, textarea, a[href]')]
      .find((el) => !el.disabled && el.getClientRects().length);
    if (!first) return;
    event.preventDefault();
    first.focus();
    first.scrollIntoView({ block: 'nearest' });
  });

  // P51B115-C: ArrowDown from search lands on the first result,
  // but ArrowUp there edited it instead of going back — measured
  // Chat width 0 -> 20, saved, from one ArrowUp. ArrowUp on the
  // first result returns to the search words; Escape anywhere in
  // the results clears the search and returns focus to it
  // (blurring first, so typed words commit or refuse out loud).
  listEl.addEventListener('keydown', (event) => {
    if (!query || event.isComposing) return;
    if (event.key === 'Escape') {
      event.preventDefault(); event.stopPropagation();
      document.activeElement?.blur?.();
      backQuery = '';
      showCategory(activeCategory);
      searchInput.focus();
      return;
    }
    if (event.key !== 'ArrowUp') return;
    const first = [...rowsEl.querySelectorAll(
      'button, input, select, textarea, a[href]')]
      .find((el) => !el.disabled && el.getClientRects().length);
    if (!first || document.activeElement !== first) return;
    event.preventDefault();
    searchInput.focus();
    searchInput.setSelectionRange?.(searchInput.value.length,
      searchInput.value.length);
  });

  // --- Reset all (with confirm) ---
  // REF-9 (D-REF-20): the one shared confirmation overlay
  // (shared/confirm.js) — the hand-rolled copy of the same markup is
  // gone, so this cannot drift from the chat-delete pattern.
  async function showResetAllConfirm() {
    const approved = await showConfirmDialog({
      title: 'Reset all settings?',
      message: 'All settings return to their defaults — including saved themes, your own styling and rebound shortcuts. This cannot be undone. Export settings first if you may want them back.',
      confirmLabel: 'Reset all settings',
    });
    if (!approved) return;
    resetAllSettings();
    renderCats();
    renderList();
    showToast({ type: 'info', title: 'Settings reset', message: 'All settings restored to defaults.' });
  }
  bodyEl.querySelector('#spResetAll').addEventListener('click', showResetAllConfirm);

  wireSettingsPortability(bodyEl, () => {
    renderCats();
    renderList();
  });

  // Batch 1: section activator for palette/alias deep-links. 'models' opens
  // the Model catalog — the feature's own renderer (features.js) — with
  // provider keys one section down in the same category. Every other
  // section resolves through CUSTOM_SECTIONS, so a moved section (REF-5:
  // Usage, Evaluation tasks, Writing cleanup) lands on its new home
  // without a special case here.
  registerSectionActivator('settings', bodyEl, (section) => {
    // FIX3-SCREENS-SMOOTH: re-opening the section already shown must
    // not re-render the whole list or wipe a typed settings search
    // (showCategory clears the query). Tab switches away and back
    // lost the person's words and paid a full re-render each time.
    if (section === 'models') {
      if (activeCategory !== 'models' || activeSection !== 'model-catalog') {
        showCategory('models', 'model-catalog');
      }
    } else {
      const target = CUSTOM_SECTIONS.find(({ id }) => id === section);
      if (target && (activeCategory !== target.category || activeSection !== target.id)) {
        showCategory(target.category, target.id);
      }
    }
  });

  renderCats();
  renderList();
}
