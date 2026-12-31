/**
 * Settings schema — single source of truth for all user settings (Sangam-native).
 *
 * Each setting: { key, label, description, type, default, category, options? }
 * Types: 'boolean' | 'string' | 'number' | 'select' | 'multiselect'
 *
 * The Settings page renders from this schema: searchable, resettable,
 * persisted server-side via /user/settings (localStorage as cache).
 *
 * P43-PERF: first load imports the generated settings_core.js
 * (key/type/default/option values only); this full schema loads
 * lazily with the Settings page. After editing a setting here run
 * `node scripts/generate_settings_core.mjs` — tests pin the drift.
 */
import { OUTPUT_STYLE_OPTIONS } from './settings_core.js';

export { OUTPUT_STYLE_OPTIONS };
export const SETTING_CATEGORIES = [
  { id: 'general',     label: 'General',            icon: 'fa-gear' },
  { id: 'appearance',  label: 'Appearance',         icon: 'fa-palette' },
  { id: 'chat',        label: 'Chat & Composer',    icon: 'fa-comment' },
  // REF-5 (D-REF-5-A5): writing has its own home — the five output/writing
  // keys and the Writing cleanup preview live here, not in Voice & Output.
  { id: 'writing',     label: 'Writing',            icon: 'fa-pen' },
  // P51B85-C: self-organized order — everyday things first (you,
  // look, chat, writing, voice), then what Sangam knows/finds,
  // then developer depth (providers, agents, usage), then account
  // (privacy, devices). Before, Voice sat below Research and Usage
  // split Providers from Agents, so the list read in build order.
  { id: 'voice_output', label: 'Voice & Output',    icon: 'fa-microphone' },
  { id: 'knowledge',   label: 'Knowledge & Memory', icon: 'fa-brain' },
  { id: 'research',    label: 'Research & Web',     icon: 'fa-globe' },
  { id: 'models',      label: 'Models & providers',   icon: 'fa-server' },
  { id: 'agents',      label: 'Agents & Safety',    icon: 'fa-robot' },
  // REF-5 (D-REF-5-A3): Usage is its own entry, not a section of Agents & Safety.
  { id: 'usage',       label: 'Usage',              icon: 'fa-chart-line' },
  { id: 'privacy',     label: 'Privacy & Data',     icon: 'fa-shield-halved' },
  // Batch 6: LAN pairing + paired devices live here, not as a new tab.
  { id: 'devices',     label: 'Devices',            icon: 'fa-mobile-screen' },
  // Phase 8 C: 14 categories merged to 7. Removed: workspace, create, library,
  // shortcuts and doctor (-> models),
  // learn/insights are sub-pages not settings categories.
];

// OUTPUT_STYLE_OPTIONS lives in settings_core.js (the composer
// popover needs its labels on first load; P3-58: the wire value
// stays 'adhd' but the UI label is just "Concise replies").

export const SETTINGS_SCHEMA = [
  // ---- General ----
  { key: 'language', label: 'Language', description: 'Interface language — all 22 scheduled languages of India. Twelve translate the full core interface; the rest translate greeting, welcome and navigation, with the remainder in English (the picker shows exact coverage). Urdu, Sindhi, Kashmiri and Arabic switch the layout right-to-left.', type: 'select',
    options: [{ v: 'en', l: 'English' }, { v: 'hi', l: 'हिन्दी · Hindi' }, { v: 'bn', l: 'বাংলা · Bengali' }, { v: 'ta', l: 'தமிழ் · Tamil' }, { v: 'te', l: 'తెలుగు · Telugu' }, { v: 'mr', l: 'मराठी · Marathi' }, { v: 'gu', l: 'ગુજરાતી · Gujarati' }, { v: 'kn', l: 'ಕನ್ನಡ · Kannada' }, { v: 'ml', l: 'മലയാളം · Malayalam' }, { v: 'pa', l: 'ਪੰਜਾਬੀ · Punjabi' }, { v: 'or', l: 'ଓଡ଼ିଆ · Odia' }, { v: 'as', l: 'অসমীয়া · Assamese' }, { v: 'ur', l: 'اردو · Urdu' }, { v: 'sa', l: 'संस्कृतम् · Sanskrit' }, { v: 'ne', l: 'नेपाली · Nepali' }, { v: 'sd', l: 'سنڌي · Sindhi' }, { v: 'kok', l: 'कोंकणी · Konkani' }, { v: 'mai', l: 'मैथिली · Maithili' }, { v: 'doi', l: 'डोगरी · Dogri' }, { v: 'sat', l: 'ᱥᱟᱱᱛᱟᱲᱤ · Santali' }, { v: 'ks', l: 'کٔشیر · Kashmiri' }, { v: 'mni', l: 'ꯃꯩꯇꯩꯂꯣꯟ · Manipuri' }, { v: 'brx', l: 'बड़ो · Bodo' }, { v: 'ar', l: 'العربية · Arabic' }, { v: 'es', l: 'Español · Spanish' }], default: 'en', category: 'general' },
  { key: 'replyLanguage', label: 'Reply language', description: 'Language Sangam replies in. Follow tracks your interface language; Automatic matches the language and script you write in.', type: 'select',
    options: [{ v: 'auto', l: 'Automatic (match me)' }, { v: 'follow', l: 'Follow my interface language' }, { v: 'en', l: 'English' }, { v: 'hi', l: 'हिन्दी · Hindi' }, { v: 'bn', l: 'বাংলা · Bengali' }, { v: 'ta', l: 'தமிழ் · Tamil' }, { v: 'te', l: 'తెలుగు · Telugu' }, { v: 'mr', l: 'मराठी · Marathi' }, { v: 'gu', l: 'ગુજરાતી · Gujarati' }, { v: 'kn', l: 'ಕನ್ನಡ · Kannada' }, { v: 'ml', l: 'മലയാളം · Malayalam' }, { v: 'pa', l: 'ਪੰਜਾਬੀ · Punjabi' }, { v: 'or', l: 'ଓଡ଼ିଆ · Odia' }, { v: 'as', l: 'অসমীয়া · Assamese' }, { v: 'ur', l: 'اردو · Urdu' }, { v: 'sa', l: 'संस्कृतम् · Sanskrit' }, { v: 'ne', l: 'नेपाली · Nepali' }, { v: 'sd', l: 'سنڌي · Sindhi' }, { v: 'kok', l: 'कोंकणी · Konkani' }, { v: 'mai', l: 'मैथिली · Maithili' }, { v: 'doi', l: 'डोगरी · Dogri' }, { v: 'sat', l: 'ᱥᱟᱱᱛᱟᱲᱤ · Santali' }, { v: 'ks', l: 'کٔشیر · Kashmiri' }, { v: 'mni', l: 'ꯃꯩꯇꯩꯂꯣꯟ · Manipuri' }, { v: 'brx', l: 'बड़ो · Bodo' }, { v: 'ar', l: 'العربية · Arabic' }, { v: 'es', l: 'Español · Spanish' }], default: 'auto', category: 'chat' },
  { key: 'customShortcuts', label: 'Custom shortcuts', description: 'Keyboard shortcut overrides as JSON (action id → binding, e.g. {"toggle-theme": "ctrl+shift+y"}). The Shortcuts section below is the easier way to edit these.', type: 'string',
    default: '{}', category: 'general' },

  // ---- Appearance ----
  { key: 'theme', label: 'Theme', description: 'Mono pairs warm white with charcoal. Choose System to follow your device.', type: 'select',
    options: [{ v: 'mono', l: 'Mono (default)' }, { v: 'light', l: 'Paper (light)' }, { v: 'dark', l: 'Ink (dark)' }, { v: 'system', l: 'System' },
              { v: 'contrast', l: 'High contrast' }, { v: 'oled', l: 'OLED black' }],
    default: 'mono', category: 'appearance' },
  { key: 'density', label: 'Density', description: 'How much space sits between things on screen.', type: 'select',
    options: [{ v: 'comfortable', l: 'Comfortable' }, { v: 'compact', l: 'Compact' }, { v: 'roomy', l: 'Roomy' }],
    default: 'comfortable', category: 'appearance' },
  // P38-TABBAR: the tab bar is see-through by default (it blends with
  // the page instead of sitting on it as a solid bar); Solid and Soft
  // tint are one tap away in Appearance / Theme Studio, with a
  // strength slider. Persisted per user like every setting here.
  { key: 'tabBarStyle', label: 'Tab bar look', description: 'How the tab bar at the top looks. See-through blends with the page (the default); Solid is a filled bar; Soft tint washes it with a little of your accent colour. Change it with pictures in Appearance below.', type: 'select',
    options: [{ v: 'transparent', l: 'See-through (blends with the page)' }, { v: 'solid', l: 'Solid bar' },
              { v: 'tint', l: 'Soft colour tint' }],
    default: 'transparent', category: 'appearance' },
  { key: 'tabBarOpacity', label: 'Tab bar strength', description: 'How strong the Solid bar or Soft tint is (0 = invisible, 1 = full). See-through ignores this — it is always fully clear.', type: 'number',
    default: 1, min: 0, max: 1, step: 0.05, category: 'appearance' },
  // P38-SIDEBAR-BORDER: strength of the line between sidebar and main
  // panel; applied as body[data-pref-sidebar-border] (appearance.js).
  { key: 'sidebarBorder', label: 'Sidebar edge line', description: 'The thin line between the sidebar and the main panel. Soft is a faint hairline, Hidden removes it, Clear makes it easier to see. Dragging the edge to resize the sidebar works either way.', type: 'select',
    options: [{ v: 'soft', l: 'Soft (faint)' }, { v: 'hidden', l: 'Hidden' }, { v: 'clear', l: 'Clear' }],
    default: 'soft', category: 'appearance' },
  { key: 'accentColor', label: 'Accent color', description: 'Choose the accent used for controls and links.', type: 'select',
    options: [{ v: 'auto', l: 'Theme default' }, { v: 'amber', l: 'Marigold' }, { v: 'blue', l: 'Blue' }, { v: 'teal', l: 'Teal' }, { v: 'leaf', l: 'Leaf' }, { v: 'plum', l: 'Plum' }, { v: 'clay', l: 'Clay' }],
    default: 'auto', category: 'appearance' },
  { key: 'fontFamily', label: 'Font family', description: 'Choose the interface font family.', type: 'select',
    options: [{ v: 'default', l: 'Sangam' }, { v: 'system', l: 'System' }, { v: 'serif', l: 'Serif' }],
    default: 'default', category: 'appearance' },
  { key: 'fontSize', label: 'Font size', description: 'Size of text across Sangam, in pixels. Bigger text, easier reading.', type: 'number',
    default: 14, min: 11, max: 20, category: 'appearance' },
  { key: 'codeTheme', label: 'Code theme', description: 'Color scheme for syntax highlighting.', type: 'select',
    options: [{ v: 'auto', l: 'Follow app theme' }, { v: 'github', l: 'GitHub light' }, { v: 'github-dark', l: 'GitHub dark' }],
    default: 'auto', category: 'appearance' },
  { key: 'customThemeTokens', label: 'Custom colours (advanced)', description: 'Colour values written by hand as JSON (theme tokens, e.g. {"--accent": "#2F6FB3"}). The Appearance section below is the easier way to change colours.', type: 'string',
    default: '{}', category: 'appearance' },
  { key: 'savedThemes', label: 'Saved themes', description: 'Named saved themes as JSON ({"version": 1, "themes": [...]}). The Appearance section below is the easier way to edit these.', type: 'string',
    default: '{"version":1,"themes":[]}', category: 'appearance' },
  // P3-46: saved per-surface tweak values as JSON
  // ({"diagram": {...}, "artifact": {...}}). The Tweaks panels are the
  // easier way to edit these; content-validated by
  // shared/tweaks.js (validateTweakManifest / normalizeTweakValues) and
  // by backend/schema_migration.py::validate_surface_tweaks.
  { key: 'surfaceTweaks', label: 'Surface tweaks', description: 'Saved Tweaks-panel values per surface as JSON ({"diagram": {...}, "artifact": {...}}). The Tweaks panels beside the diagram viewer and artifact preview are the easier way to edit these.', type: 'string',
    default: '{}', category: 'appearance' },
  { key: 'reduceMotion', label: 'Reduce motion', description: 'Calm the interface: fewer and gentler animations.', type: 'boolean',
    default: false, category: 'appearance' },
  { key: 'welcomeGreeting', label: 'Welcome greeting', description: 'Show the Namaste greeting, artwork and daily shloka on the welcome screen. Turn off for a plain sign-in.', type: 'boolean',
    default: true, category: 'appearance' },
  { key: 'welcomeArt', label: 'Welcome artwork', description: 'Artwork in the welcome frame: Sri Krishna teaching the Bhagavad Gita, hand-drawn in dry chalk or oil, or a simple diya motif.', type: 'select',
    options: [{ v: 'chalk', l: 'Krishna & the Gita — dry chalk' }, { v: 'oil', l: 'Krishna & the Gita — oil' }, { v: 'motif', l: 'Diya motif (simple)' }],
    default: 'motif', category: 'appearance' },
  // P38-CUSTOMIZE: plain-language controls for surfaces that were fixed
  // (line height was the recorded DESIGN.md known gap; sidebar layout was
  // device-only localStorage; message times/avatars always shown).
  { key: 'lineHeight', label: 'Line spacing', description: 'Space between lines of text. Roomier spacing is easier to read for many people.', type: 'select',
    options: [{ v: 'compact', l: 'Compact' }, { v: 'comfortable', l: 'Comfortable' }, { v: 'roomy', l: 'Roomy' }, { v: 'extra', l: 'Extra roomy' }],
    default: 'comfortable', category: 'appearance' },
  { key: 'cornerStyle', label: 'Corner style', description: 'How rounded buttons and cards look. A corner you set yourself in the Appearance section below still wins over this.', type: 'select',
    options: [{ v: 'sharp', l: 'Sharp' }, { v: 'soft', l: 'Soft (default)' }, { v: 'round', l: 'Round' }],
    default: 'soft', category: 'appearance' },
  { key: 'displayFontFamily', label: 'Heading font', description: 'Any installed font name for headings, e.g. Georgia. Empty uses the default.', type: 'string', default: '', category: 'appearance' },
  { key: 'sidebarWidth', label: 'Sidebar width', description: 'Width of the chat sidebar in pixels. You can also drag its edge; both stay in sync.', type: 'number',
    default: 280, min: 220, max: 420, step: 4, category: 'appearance' },
  { key: 'sidebarHover', label: 'Sidebar controls', description: 'Open either sidebar when the pointer pauses at the edge of the window. The buttons always work.', type: 'boolean',
    default: true, category: 'appearance' },
  { key: 'sidebarStartsOpen', label: 'Sidebar starts open', description: 'Open the sidebar when Sangam starts on a wide screen. Closing it remembers your choice here.', type: 'boolean',
    default: true, category: 'appearance' },
  { key: 'welcomeShloka', label: 'Daily shloka on welcome', description: 'Show the daily Bhagavad Gita shloka on the welcome screen. The Namaste greeting and artwork have their own switch above.', type: 'boolean',
    default: true, category: 'appearance' },
  { key: 'showMessageTimes', label: 'Show message times', description: 'Show the time beside each message in a chat.', type: 'boolean',
    default: false, category: 'chat' },
  { key: 'showMessageAvatars', label: 'Show message pictures', description: 'Show the small picture beside each message in a chat.', type: 'boolean',
    default: false, category: 'chat' },
  // P39-UI32-CUSTOM: the "+" menu is yours (deferred in P38-CUSTOMIZE),
  // plus letter spacing and exact chat width. The picker lists are
  // JSON-string settings edited in Personalization › Your + menu, never
  // as raw JSON (FRIENDLY_EDITOR_ONLY_KEYS below).
  { key: 'pickerStartHere', label: 'Start here in the + menu', description: 'The everyday jobs named first in the + menu, in your order. Change them in Personalization, under Your + menu.', type: 'string',
    default: '["create.documents","work.automations","work.email","work.calendar","create.image","knowledge.files"]', category: 'appearance' },
  { key: 'pickerHiddenFeatures', label: 'Hidden from the + menu', description: 'Features you hid from the + menu. They stay reachable from Pages and Ctrl+P. Change them in Personalization, under Your + menu.', type: 'string',
    default: '[]', category: 'appearance' },
  { key: 'letterSpacing', label: 'Letter spacing', description: 'Space between letters. Wider spacing is easier to read for many people.', type: 'select',
    options: [{ v: 'normal', l: 'Normal' }, { v: 'wide', l: 'Wide' }, { v: 'wider', l: 'Wider' }],
    default: 'normal', category: 'appearance' },
  { key: 'chatColumnWidth', label: 'Chat width (exact pixels)', description: 'Exact width of the conversation column. 0 uses Widescreen mode; 560 to 1600 sets exact pixels (values outside are held to that range).', type: 'number',
    default: 0, min: 0, max: 1600, step: 20, category: 'chat' },
  // P38-ARTIFACT-PANEL: the side panel beside chat.
  { key: 'artifactOpenMode', label: 'Open artifacts and files', description: 'Where a document, artifact or chat file opens when you open it from the conversation: in the side panel beside the chat (you keep chatting), or as a full tab that replaces the chat. On phones the side panel becomes a sheet over the chat.', type: 'select',
    options: [{ v: 'beside', l: 'Side panel beside the chat' }, { v: 'tab', l: 'Full tab' }],
    default: 'beside', category: 'appearance' },
  { key: 'panelSide', label: 'Side panel position', description: 'Which side of the chat the panel opens on.', type: 'select',
    options: [{ v: 'right', l: 'Right' }, { v: 'left', l: 'Left' }],
    default: 'right', category: 'appearance' },
  { key: 'panelWidth', label: 'Side panel width (%)', description: 'How much of the window the side panel takes on wide screens. Dragging the divider between chat and panel changes this too.', type: 'number',
    default: 50, min: 30, max: 70, category: 'appearance' },
  // P40-UI33: the inspector (details beside a tool) was the recorded
  // fixed-300px leftover; it is the user's width now.
  { key: 'inspectorWidth', label: 'Details panel width', description: 'Width in pixels of the details panel beside tools on wide screens. On phones it still stacks full-width.', type: 'number',
    default: 300, min: 240, max: 560, step: 10, category: 'appearance' },
  // P41-UI34: space between messages was fixed; it is the user's now.
  // Comfortable (default) writes no CSS rule, so reset is exact.
  { key: 'messageSpacing', label: 'Space between messages', description: 'How much room sits between messages in a chat.', type: 'select',
    options: [{ v: 'compact', l: 'Compact' }, { v: 'comfortable', l: 'Comfortable' }, { v: 'roomy', l: 'Roomy' }],
    default: 'comfortable', category: 'chat' },
  // P42-UI35: long code lines scrolled sideways (hard on phones);
  // wrapping is the user's choice. Off (default) writes no CSS rule.
  { key: 'codeLinesWrap', label: 'Wrap long code lines', description: 'Long lines in code blocks wrap to the next line instead of scrolling sideways. Helpful on phones.', type: 'boolean',
    default: false, category: 'chat' },
  // P43-UI36: usage screen opening range was fixed at 14 days.
  { key: 'analyticsDefaultRange', label: 'Usage screen opens on', description: 'Which period the Usage screen shows first. You can still change it there each time.', type: 'select',
    options: [{ v: '7', l: 'Last 7 days' }, { v: '14', l: 'Last 14 days' }, { v: '30', l: 'Last 30 days' }],
    default: '14', category: 'usage' },
  // P44-UI37: calendar opening view was fixed at Month.
  { key: 'calendarDefaultView', label: 'Calendar opens on', description: 'Which view the Calendar shows first. You can still change it there each time.', type: 'select',
    options: [{ v: 'month', l: 'Month' }, { v: 'week', l: 'Week' }, { v: 'agenda', l: 'Agenda (next 30 days)' }],
    default: 'month', category: 'general' },
  // P45-UI38: files opening sort was fixed at Newest first.
  { key: 'filesDefaultSort', label: 'Files open sorted by', description: 'How your uploaded files are ordered when Files opens. You can still change it there each time.', type: 'select',
    options: [{ v: 'newest', l: 'Newest first' }, { v: 'oldest', l: 'Oldest first' },
              { v: 'name', l: 'Name (A to Z)' }, { v: 'name_desc', l: 'Name (Z to A)' },
              { v: 'largest', l: 'Largest first' }, { v: 'smallest', l: 'Smallest first' }],
    default: 'newest', category: 'general' },
  // P46-UI39: design preview width was fixed at Fit workspace.
  { key: 'designPreviewWidth', label: 'Design preview opens at', description: 'How wide the Design preview is when it opens. You can still change it there each time.', type: 'select',
    options: [{ v: 'fit', l: 'Fit workspace' }, { v: '390', l: 'Phone (390 px)' },
              { v: '768', l: 'Tablet (768 px)' }, { v: '1280', l: 'Desktop (1280 px)' }],
    default: 'fit', category: 'general' },

  // ---- Chat & Composer ----
  // P47-UI40: every message used to show its action row always —
  // clutter down a long chat. Quiet by default: only the latest
  // message shows actions; earlier ones appear on hover/focus
  // (always on touch, where there is no hover).
  // P48-UI41: Home showed exactly 3 recent chats, fixed.
  { key: 'homeRecentChats', label: 'Recent chats on Home', type: 'select',
    description: 'How many recent chats Home lists under Pick up where you left off.',
    options: [{ v: '3', l: '3 chats' }, { v: '5', l: '5 chats' },
              { v: '8', l: '8 chats' }], default: '3', category: 'general' },
  { key: 'messageActionsVisibility', label: 'Message actions', type: 'select',
    description: 'Copy, Regenerate and friends under each message. Latest only keeps long chats calm; earlier messages show theirs when you point at or tab to them.',
    options: [{ v: 'latest', l: 'Latest message only' }, { v: 'always', l: 'Always show' },
              { v: 'hover', l: 'Only on hover or focus' }], default: 'latest', category: 'chat' },
  // P49-UI42: Copy on a message copied raw Markdown always —
  // pasting into email/notes carried ** and #. Plain text copies
  // what is on screen.
  { key: 'copyMessageFormat', label: 'Copy message as', type: 'select',
    description: 'What the Copy button on a message puts on the clipboard. Plain text is what you see on screen, without Markdown marks.',
    options: [{ v: 'markdown', l: 'Markdown (as written)' }, { v: 'plain', l: 'Plain text (as shown)' }],
    default: 'markdown', category: 'chat' },
  // FIX44-A: icons by default; words a choice.
  { key: 'messageActionLabels', label: 'Message action labels', type: 'select',
    description: 'Icon with a word under each message, or icon only for a tighter row. Screen-reader names stay either way.',
    options: [{ v: 'words', l: 'Icon and word' }, { v: 'icons', l: 'Icon only' }],
    default: 'icons', category: 'chat' },
  // P51-UI44: quote marks by default; plain for beginners.
  { key: 'quoteStyle', label: 'Quote in draft as', type: 'select',
    description: 'What Quote in draft puts in the message box: quote marks on each line, or the plain words.',
    options: [{ v: 'quote', l: 'Quote marks (> …)' }, { v: 'plain', l: 'Plain words' }],
    default: 'quote', category: 'chat' },
  { key: 'composerSendKey', label: 'Send message with', type: 'select',
    description: 'Automatic sends with Enter (the Return key) on wide screens; on narrow screens Enter makes a new line (a line break, or newline) and Shift+Enter sends. Ctrl+Enter or Command+Enter always sends.',
    options: [{ v: 'auto', l: 'Automatic' }, { v: 'enter', l: 'Enter' },
              { v: 'modifier', l: 'Ctrl+Enter or Command+Enter' }], default: 'auto', category: 'chat' },
  // P38-COMPOSER: the message box itself is customizable. Every key
  // is applied live by appearance.js as body[data-pref-composer-*]
  // (CSS in style.css P38 block) except the placeholder, which
  // chat.js syncComposerPrefs() applies. Defaults reproduce the
  // Phase 23 compact composer exactly (131px desktop).
  { key: 'composerSize', label: 'Message box size', type: 'select',
    description: 'How tall the message box starts and how far it grows as you type. Compact is the small default.',
    options: [{ v: 'compact', l: 'Compact' }, { v: 'comfortable', l: 'Comfortable' },
              { v: 'roomy', l: 'Roomy' }], default: 'compact', category: 'chat' },
  { key: 'composerPlaceholder', label: 'Message box words', type: 'string',
    description: 'Your own words inside the empty message box, for example "Ask me anything…". Empty uses the normal words. Up to 80 characters.',
    default: '', category: 'chat', placeholder: 'Message Sangam…' },
  { key: 'composerTransparency', label: 'Message box see-through', type: 'select',
    description: 'How much of the background shows through the message box, matching the tab bar. Text stays readable at every choice.',
    options: [{ v: 'solid', l: 'Solid' }, { v: 'soft', l: 'Soft (default)' },
              { v: 'clear', l: 'Clearer' }], default: 'soft', category: 'chat' },
  { key: 'composerTint', label: 'Message box tint', type: 'select',
    description: 'A gentle colour wash on the message box.',
    options: [{ v: 'none', l: 'None' }, { v: 'warm', l: 'Warm paper' },
              { v: 'accent', l: 'Accent colour' }], default: 'none', category: 'chat' },
  { key: 'composerDensity', label: 'Message box spacing', type: 'select',
    description: 'Spacing of the buttons under the message box. Touch targets stay large on phones at every choice.',
    options: [{ v: 'compact', l: 'Compact' }, { v: 'comfortable', l: 'Comfortable (default)' },
              { v: 'roomy', l: 'Roomy' }], default: 'comfortable', category: 'chat' },
  { key: 'composerRadius', label: 'Message box corners', type: 'select',
    description: 'How round the message box corners are.',
    options: [{ v: 'soft', l: 'Soft (default)' }, { v: 'round', l: 'Round' },
              { v: 'square', l: 'Squarer' }], default: 'soft', category: 'chat' },
  { key: 'composerShowAttach', label: 'Show Attach button', type: 'boolean',
    description: 'The file-attach button beside the message box. Hiding it never removes attached files; you can still paste or drop files.',
    default: true, category: 'chat' },
  { key: 'composerShowSources', label: 'Show Knowledge sources button', type: 'boolean',
    description: 'The book button beside the message box for choosing notebook and folder sources.',
    default: true, category: 'chat' },
  { key: 'composerShowMode', label: 'Show Mode button', type: 'boolean',
    description: 'The Mode button under the message box (Chat, Think, Research…).',
    default: true, category: 'chat' },
  { key: 'composerShowTools', label: 'Show Tools button', type: 'boolean',
    description: 'The Tools button under the message box.',
    default: true, category: 'chat' },
  { key: 'composerShowTune', label: 'Show Tune button', type: 'boolean',
    description: 'The Tune button under the message box (reply length and creativity).',
    default: true, category: 'chat' },
  { key: 'composerShowBackground', label: 'Show Background button', type: 'boolean',
    description: 'The Background button under the message box.',
    default: true, category: 'chat' },
  { key: 'composerShowTemporary', label: 'Show Temporary button', type: 'boolean',
    description: 'The Temporary (never saved) chat button under the message box.',
    default: true, category: 'chat' },
  { key: 'composerShowActivity', label: 'Show Activity button', type: 'boolean',
    description: 'The Activity button under the message box.',
    default: true, category: 'chat' },
  { key: 'composerShowTokenCounter', label: 'Show size counter', type: 'boolean',
    description: 'The token and context size counter under the message box.',
    default: true, category: 'chat' },
  { key: 'defaultMode', label: 'Default composer mode',
    description: 'Mode for new chats. Think needs a model with adjustable reasoning. Research needs web search enabled.',
    type: 'select',
    options: [{ v: 'chat', l: 'Chat' }, { v: 'think', l: 'Think' },
              { v: 'analyze', l: 'Analyze' }, { v: 'research', l: 'Research' }],
    default: 'chat', category: 'chat' },
  { key: 'defaultTemperature', label: 'Reply creativity (temperature)', type: 'number',
    default: 0.7, min: 0, max: 2, step: 0.1, category: 'chat',
    description: 'Higher is more varied and surprising; lower is steadier and more predictable.' },
  { key: 'defaultMaxTokens', label: 'Reply length limit', description: 'Longest a reply may be — the maximum tokens (max tokens) for one reply, in tokens (roughly three-quarters of a word each). Auto lets the provider decide.', type: 'select',
    options: [{ v: 'auto', l: 'Auto' }, { v: '512', l: '512' }, { v: '1024', l: '1,024' },
              { v: '2048', l: '2,048' }, { v: '4096', l: '4,096' }, { v: '8192', l: '8,192' }],
    default: 'auto', category: 'chat' },
  { key: 'routingRules', label: 'Which model answers what (advanced)', description: 'Rules that send messages with certain words to a chosen model (routing rules, written as JSON). The section below is the easier way to edit these.', type: 'string',
    default: '[]', category: 'models' },
  { key: 'modelCombos', label: 'Model combos', description: 'Named model chains (JSON array). The Combos section below is the easier way to edit these.', type: 'string',
    default: '[]', category: 'models' },
  { key: 'modelAliases', label: 'Model aliases', description: 'Short names for models (JSON object, alias → model/auto/combo). The Model aliases section in Routes is the easier way to edit these.', type: 'string',
    default: '{}', category: 'models' },
  { key: 'gatewayAliases', label: 'Gateway model aliases', description: 'Short names for models on your Sangam key (JSON object). The Your Sangam key section in Security is the easier way to edit these.', type: 'string',
    default: '{}', category: 'models' },
  { key: 'routingCostCapUsd', label: 'Per-run cost cap', description: 'Max estimated USD per run for routing selection. The cap excludes models whose estimated run cost exceeds it from preset selection; 0 = no limit.', type: 'number',
    default: 0, min: 0, max: 100, category: 'models' },
  { key: 'contextCompression', label: 'Shrink long tool output before sending', description: 'Makes very large tool results and repeated blocks smaller before they go to the model, without losing anything (lossless context compression). Off by default. Savings show in Routes.', type: 'boolean',
    default: false, category: 'models' },
  { key: 'responseCache', label: 'Reuse an identical reply', description: 'When you ask exactly the same thing in exactly the same way, Sangam can reuse the stored reply instead of asking the model again (response cache). Off by default.', type: 'boolean',
    default: false, category: 'models' },
  { key: 'responseCacheTtlMinutes', label: 'How long a reused reply stays fresh (minutes)', description: 'How long a stored identical reply can be reused.', type: 'number',
    default: 60, min: 1, max: 10080, category: 'models' },
  { key: 'promptCacheAffinity', label: 'Keep the same model for a conversation', description: 'Where the provider supports it, Sangam reuses the part of the conversation it already sent (prompt cache) and prefers the model that already knows this chat. This can make replies faster and cheaper.', type: 'boolean',
    default: true, category: 'models' },
  { key: 'contextRelay', label: 'Brief the new model when switching', description: 'When a reply switches model mid-conversation, Sangam hands the new model a short summary of the conversation so far (context relay), so it does not start cold.', type: 'boolean',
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
    default: ['write_file', 'run_bash', 'mcp_write'], category: 'agents' },
  // P3-68: typed decisions — how sure the agent must be before it acts
  // without asking. At or above the threshold it acts; below it, or when
  // the decision abstains, it routes to you with the probabilities shown.
  { key: 'decisionConfidenceThreshold', label: 'Decision confidence threshold', description: 'How sure a typed decision must be before the agent acts without asking (0.50–0.99). At or above the threshold it acts; below it, or when the decision abstains, it routes to you with the probabilities shown.', type: 'number',
    default: 0.9, min: 0.5, max: 0.99, step: 0.01, category: 'agents' },
  { key: 'notifyOnDone', label: 'Notify on completion', description: 'Browser notification when a run finishes.', type: 'boolean',
    default: true, category: 'general' },

  // ---- Knowledge & Memory ----
  { key: 'memoryAutoExtract', label: 'Remember from chats by itself', description: 'When on, Sangam saves important facts from your chats by itself. When off, it only remembers what you save yourself. Memories already saved stay until you forget them.', type: 'boolean',
    default: true, category: 'knowledge' },
  { key: 'memoryReviewBeforeUse', label: 'Review new memories before use', description: 'When on, memories Sangam saved by itself wait for your approval before it uses them. When off, they are used straight away. Memories you save yourself are always used right away.', type: 'boolean',
    default: true, category: 'knowledge' },
  { key: 'newChatUsesSavedMemory', label: 'Use saved memory in new chats',
    description: 'Set the starting preference for new Chat conversations, including in projects. Change an existing conversation in Chat instructions.',
    type: 'boolean', default: true, category: 'knowledge' },

  // ---- Research ----
  { key: 'webSearchEnabled', label: 'Web search', description: 'Allow current web results to be added to research and chat responses.', type: 'boolean',
    default: true, category: 'research' },
  { key: 'autoWebSearchEnabled', label: 'Automatic web search', description: 'When a message mentions today, latest or weather, Sangam may search the web on its own with a shortened query. Off by default: asking to search, or turning search on for a reply, always works when Web search is on.', type: 'boolean',
    default: false, category: 'research' },
  { key: 'webSearchProvider', label: "Web search provider", description: "Which service answers web searches. Automatic uses the configured provider, else DuckDuckGo (no key needed).", type: 'select', options: [{ v: 'auto', l: "Automatic" }, { v: 'duckduckgo', l: "DuckDuckGo (no key)" }, { v: 'tavily', l: "Tavily" }, { v: 'brave', l: "Brave" }, { v: 'searxng', l: "SearXNG (self-hosted)" }], default: 'auto', category: 'research' },
  { key: 'webSearchMaxResults', label: 'Results per search', description: 'Maximum number of sources to use for a web search.', type: 'number',
    default: 5, min: 1, max: 10, category: 'research' },
  // P3-27: pixel RAG — read thin pages as screenshot tiles (off by default).
  { key: 'pixelRagEnabled', label: 'Read thin pages as screenshots', description: 'When a research page gives Sangam very little text, it takes a screenshot and lets a vision model read the table or layout from the picture (Pixel RAG).', type: 'boolean',
    default: false, category: 'research' },

  // ---- Voice ----
  { key: 'voiceAutoSpeak', label: 'Speak replies aloud by default', type: 'boolean',
    default: false, category: 'voice_output', description: 'Read typed-chat replies aloud automatically. Voice conversation always speaks.' },
  { key: 'voiceId', label: 'Voice', description: 'The voice Sangam reads replies aloud in. Pick it in the Voice section below.', type: 'string',
    default: '', category: 'voice_output', placeholder: 'Pick a voice in the Voice section below' },
  { key: 'voiceSpeed', label: 'Speech speed', type: 'number',
    default: 1.0, min: 0.5, max: 2.0, step: 0.1, category: 'voice_output',
    description: 'Playback speed multiplier.' },
  // P3-9: base URL of a separately-run local speech engine (VoiceStudio
  // local-API shape). Empty = no local engine; TTS/STT then use the
  // installed engines or report honestly unavailable.
  { key: 'voiceEngineBaseUrl', label: 'Local speech engine URL', type: 'string',
    default: '', category: 'voice_output', placeholder: 'http://127.0.0.1:8000',
    description: 'Web address of a local speech service (reading aloud + listening) running on this machine or your private network. Only local addresses are used.' },
  // P7-15: base URL of a graph server the user runs themselves.
  // Empty = lane honestly unconfigured; Sangam bundles no engine.
  { key: 'graphServerBaseUrl', label: 'Your graph server URL', type: 'string',
    default: '', category: 'agents', placeholder: 'http://127.0.0.1:8188',
    description: 'Web address of a graph server you run yourself, for sending Workflows canvas jobs to it. Only local addresses are used.' },

  // ---- Writing (REF-5, D-REF-5-A5) ----
  { key: 'outputStyle', label: 'Output style', description: 'How replies are shaped by default — plain, detailed, step-by-step and more.', type: 'select',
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
  { key: 'analyticsOptIn', label: 'Usage analytics', description: 'Off by default. When on, Sangam stores anonymous performance measurements on this server only: provider, model, reply speed (latency), token counts and estimated cost, plus a limited set of Chat stream counts. Never stored: message or prompt text, your identity, file contents, or provider keys. This is the recording switch; showing the Usage screen is the separate Analytics feature in Agents & Safety.', type: 'boolean',
    default: false, category: 'privacy' },
  // P16-LEFTOVERS: files/email fast search was env-only (P15-PERF
  // measured always-on disk cost too high for a weak laptop). These
  // toggles build/drop the same derived index on save; results are
  // identical either way, only speed on a large library changes.
  { key: 'filesFastSearch', label: 'Faster file search', description: 'Builds a search index of your files’ names and text on this computer, so searching a large library is near-instant. It uses extra disk — measured about 16 MB for 500 files, roughly as much again as the text it indexes — so it is off by default. Turning it on indexes once (a few seconds on a large library); turning it off removes the index. Search results are the same either way. Advanced: the SANGAM_FILES_FTS environment setting does the same thing and wins when set.', type: 'boolean',
    default: false, category: 'privacy' },
  { key: 'emailFastSearch', label: 'Faster email search', description: 'Builds a search index of your email subjects, senders and message text on this computer, so searching a large mailbox is near-instant. It uses extra disk — measured about 36 MB for 5,000 emails, roughly as much again as the text it indexes — so it is off by default. Turning it on indexes once (a few seconds on a large mailbox); turning it off removes the index. Search results are the same either way. Advanced: the SANGAM_EMAIL_FTS environment setting does the same thing and wins when set.', type: 'boolean',
    default: false, category: 'privacy' },

  // ---- P7-11b preferences completeness (64 keys) ----
  { key: 'uiScale', label: "Interface size", description: "Make everything on screen bigger or smaller — text, spacing and icons together (0.9\u20131.5\u00d7).", type: 'number', default: 1, min: 0.9, max: 1.5, step: 0.05, category: 'appearance' },
  { key: 'customFontFamily', label: "Custom font family", description: "Any installed font name, e.g. Georgia or JetBrains Mono. Empty uses the font chosen in Design your Sangam.", type: 'string', default: '', category: 'appearance' },
  { key: 'monoFontFamily', label: "Code font family", description: "Any installed monospace font name for code. Empty uses the default.", type: 'string', default: '', category: 'appearance' },
  { key: 'chatBackground', label: "Background artwork", description: "Keep the background plain or choose artwork for chat or the whole app.", type: 'select', options: [{ v: 'none', l: "None" }, { v: 'scene-lotus-dawn', l: "Lotus at dawn — chalk" }, { v: 'scene-diya', l: "Diya — chalk" }, { v: 'scene-peacock-feather', l: "Peacock feather — chalk" }, { v: 'scene-temple-himalaya', l: "Temple & Himalaya — chalk" }, { v: 'scene-ganga-ghat', l: "Ganga ghat — chalk" }, { v: 'scene-banyan', l: "Banyan tree — chalk" }, { v: 'scene-marigold-bells', l: "Marigold & bells — chalk" }, { v: 'scene-yamuna-flute', l: "Yamuna & flute — chalk" }, { v: 'scene-tulsi-sandhya', l: "Tulsi at sandhya — chalk" }, { v: 'scene-monsoon-courtyard', l: "Monsoon courtyard — chalk" }, { v: 'scene-river-sunrise', l: "River at sunrise — chalk" }, { v: 'scene-moon-temple', l: "Moon over temple pond — chalk" }, { v: 'scene-rangoli-morning', l: "Rangoli morning — chalk" }, { v: 'god-hanuman', l: "Sri Hanuman — chalk" }, { v: 'god-kali', l: "Maa Kali — chalk" }, { v: 'god-saraswati', l: "Maa Saraswati — chalk" }, { v: 'god-shri-ram', l: "Sri Ram — chalk" }, { v: 'god-vishnu', l: "Vishnu Bhagawan — chalk" }, { v: 'god-shiv', l: "Shiv ji — chalk" }, { v: 'god-ganesh', l: "Ganesh ji — chalk" }, { v: 'god-durga', l: "Maa Durga — chalk" }, { v: 'god-lakshmi', l: "Maa Lakshmi — chalk" }, { v: 'gradient', l: "Gradient" }, { v: 'dots', l: "Dots" }, { v: 'grid', l: "Grid" }, { v: 'image', l: "Image" }], default: 'none', category: 'appearance' },
  { key: 'chatBackgroundImage', label: "Background image", description: "Web address of your own background image, used when Background artwork is Your own image. Edit it in Background artwork.", type: 'string', default: '', category: 'appearance' },
  { key: 'chatBackgroundOpacity', label: "Background strength", description: "How strongly the background artwork shows (0\u20131). Text stays readable at every choice.", type: 'number', default: 0.35, min: 0, max: 1, step: 0.05, category: 'appearance' },
  { key: 'chatBackgroundBlur', label: "Background blur", description: "Blur for the background artwork, in pixels.", type: 'number', default: 0, min: 0, max: 24, step: 1, category: 'appearance' },
  { key: 'backgroundScope', label: "Background shows", description: "Where the background artwork shows: everywhere in Sangam (every tab, panel and the sidebar), or only behind the conversation.", type: 'select', options: [{ v: 'everywhere', l: "Everywhere" }, { v: 'chat', l: "Only in chat" }], default: 'everywhere', category: 'appearance' },
  { key: 'announcementBanner', label: "Announcement banner", description: "Markdown-free plain-text banner shown at the top of Sangam. Empty hides it.", type: 'string', default: '', category: 'appearance' },
  { key: 'announcementBannerType', label: "Announcement banner style", description: "Colour of the announcement banner.", type: 'select', options: [{ v: 'info', l: "Info" }, { v: 'success', l: "Success" }, { v: 'warning', l: "Warning" }], default: 'info', category: 'appearance' },
  { key: 'accessibilityMode', label: "Accessibility mode", description: "Stronger switch/checkbox contrast and larger hit areas.", type: 'boolean', default: false, category: 'appearance' },
  // Defect 14: colour-vision friendly palettes. Edited in Design
  // your Sangam (Motion & comfort); not a saved-theme look key, so
  // presets/reset never switch it off.
  { key: 'colourVision', label: "Colour vision", description: "Colour-blind friendly colours: success, warning, danger and info stay tellable apart without relying on red versus green. Pick the kind that matches your eyes, or leave it off.", type: 'select', options: [{ v: 'off', l: "Off" }, { v: 'deuteranopia', l: "Red-green (deuteranopia)" }, { v: 'protanopia', l: "Red-green (protanopia)" }, { v: 'tritanopia', l: "Blue-yellow (tritanopia)" }], default: 'off', category: 'appearance' },
  { key: 'hapticFeedback', label: "Haptic feedback", description: "Vibrate on send/complete/error on devices that support it.", type: 'boolean', default: false, category: 'appearance' },
  { key: 'copyFormattedText', label: "Copy formatted text", description: "Copy replies as rich text plus plain text, so pasting keeps formatting.", type: 'boolean', default: false, category: 'chat' },
  { key: 'whatsNewOnLogin', label: "Show what's new", description: "Show the changelog once after Sangam updates.", type: 'boolean', default: true, category: 'general' },
  { key: 'updateToasts', label: "Update notifications", description: "Toast when a newer Sangam version is seen.", type: 'boolean', default: true, category: 'general' },
  { key: 'displayName', label: "Display name", description: "Shown instead of 'You' when Display username is on, and in your profile.", type: 'string', default: '', category: 'general' },
  { key: 'profileBio', label: "Profile bio", description: "A short line about you; feeds personalisation.", type: 'string', default: '', category: 'general' },
  { key: 'profileAvatar', label: "Profile avatar", description: "An emoji or initials shown as your avatar.", type: 'string', default: '', category: 'general' },
  { key: 'accountSystemPrompt', label: "Account system prompt", description: "Your custom instructions for every chat. Applies to every chat. Precedence: chat instructions override this; this overrides model defaults.", type: 'string', default: '', category: 'chat' },
  { key: 'defaultModel', label: "Default model", description: "Model selected for new chats. Empty uses the last used model.", type: 'string', default: '', category: 'models' },
  { key: 'pinnedModels', label: "Pinned models", description: "Pinned model ids as a JSON array; pinned models sort first in the picker.", type: 'string', default: '[]', category: 'models' },
  { key: 'landingMode', label: "Landing page mode", description: "What Sangam opens on: overview, a fresh chat, or search.", type: 'select', options: [{ v: 'overview', l: "Overview" }, { v: 'chat', l: "Chat" }, { v: 'search', l: "Search" }], default: 'overview', category: 'general' },
  { key: 'chatBubble', label: "Stronger bubble for your messages", description: "Your messages get a stronger tint. Assistant replies always stay transparent on the background, with no card box.", type: 'boolean', default: false, category: 'chat' },
  { key: 'assistantBubble', label: "Assistant replies transparent", description: "Assistant replies are always transparent on the background (no white or black card). This older setting no longer paints a bubble.", type: 'boolean', default: true, category: 'chat' },
  { key: 'widescreenMode', label: "Widescreen mode", description: "Conversation column width.", type: 'select', options: [{ v: 'narrow', l: "Narrow" }, { v: 'default', l: "Default" }, { v: 'wide', l: "Wide" }, { v: 'full', l: "Full width" }], default: 'default', category: 'chat' },
  { key: 'fadeStreamingText', label: "Fade streaming text", description: "Fade in streamed reply text as it arrives.", type: 'boolean', default: false, category: 'chat' },
  { key: 'chatHoverPreviews', label: "Chat hover previews", description: "Preview the last messages when hovering a chat in lists.", type: 'boolean', default: true, category: 'chat' },
  { key: 'collapseCodeBlocks', label: "Always collapse code blocks", description: "Long code blocks start collapsed; expand per block.", type: 'boolean', default: false, category: 'chat' },
  { key: 'autoCopyResponse', label: "Auto-copy response", description: "Copy each finished reply to the clipboard.", type: 'boolean', default: false, category: 'chat' },
  { key: 'displayChatTitleInTab', label: "Chat title in tab", description: "Show the current chat title in the browser tab.", type: 'boolean', default: true, category: 'chat' },
  { key: 'displayUsername', label: "Display username instead of You", description: "Use your display name on your messages.", type: 'boolean', default: false, category: 'chat' },
  { key: 'renderUserMarkdown', label: "Render markdown in your messages", description: "Format your own messages as markdown.", type: 'boolean', default: false, category: 'chat' },
  { key: 'renderAssistantMarkdown', label: "Render markdown in replies", description: "Turn off to see raw reply text (debugging).", type: 'boolean', default: true, category: 'chat' },
  { key: 'autoScrollResponses', label: "Auto-scroll responses", description: "Keep the view pinned to the newest reply text.", type: 'boolean', default: true, category: 'chat' },
  { key: 'keepFollowUpPrompts', label: "Keep follow-up prompts", description: "Keep follow-up chips under every reply, not just the last.", type: 'boolean', default: false, category: 'chat' },
  { key: 'insertFollowUpToInput', label: "Insert follow-up into input", description: "Clicking a follow-up chip inserts it for editing instead of sending.", type: 'boolean', default: false, category: 'chat' },
  { key: 'temporaryChatByDefault', label: "Temporary chat by default", description: "New chats start as temporary (no-save).", type: 'boolean', default: false, category: 'chat' },
  { key: 'chatDirection', label: "Chat direction", description: "Text direction for messages.", type: 'select', options: [{ v: 'auto', l: "Automatic" }, { v: 'ltr', l: "Left to right" }, { v: 'rtl', l: "Right to left" }], default: 'auto', category: 'chat' },
  { key: 'titleAutoGeneration', label: "Title auto-generation", description: "Name new chats with the system model.", type: 'boolean', default: true, category: 'chat' },
  { key: 'tagsAutoGeneration', label: "Tags auto-generation", description: "Tag new chats with the system model.", type: 'boolean', default: true, category: 'chat' },
  { key: 'followUpAutoGeneration', label: "Follow-up auto-generation", description: "Suggest follow-up chips after each reply.", type: 'boolean', default: true, category: 'chat' },
  { key: 'promptAutocomplete', label: "Prompt autocomplete (ghost text)", description: "Ghost-text completion while typing; Tab accepts. Uses the system model.", type: 'boolean', default: false, category: 'chat' },
  { key: 'systemModel', label: "System model", description: "Small/fast model for titles, tags, follow-ups and autocomplete. Empty uses the chat model.", type: 'string', default: '', category: 'models' },
  { key: 'titleTagsPrompt', label: "Title/tags prompt", description: "Custom instruction for title and tag generation. Empty uses the default.", type: 'string', default: '', category: 'models' },
  { key: 'pasteLargeTextAsFile', label: "Paste large text as file", description: "Pasting very large text attaches it as a file instead (Ctrl+Shift+V bypasses).", type: 'boolean', default: true, category: 'chat' },
  { key: 'pasteLargeTextThreshold', label: "Large-paste threshold (characters)", description: "Paste length that becomes a file attachment.", type: 'number', default: 8000, min: 1000, max: 100000, step: 500, category: 'chat' },
  { key: 'floatingQuickActions', label: "Floating quick actions", description: "Selection toolbar (Ask / Explain / custom) over reply text.", type: 'boolean', default: true, category: 'chat' },
  { key: 'customQuickActions', label: "Custom quick actions", description: "Advanced: your own selection-toolbar actions, written as a JSON list of {id, label, prompt}. {{CONTENT}} is replaced by the selected text. Leave as [] for none.", type: 'string', default: '[]', category: 'chat' },
  { key: 'defaultUploadMode', label: "Default upload mode", description: "Relevant passages (retrieval) or full text for attached documents.", type: 'select', options: [{ v: 'relevant', l: "Relevant passages" }, { v: 'full', l: "Full text" }], default: 'relevant', category: 'knowledge' },
  { key: 'imageCompression', label: "Compress images on attach", description: "Resize large images before upload.", type: 'boolean', default: false, category: 'chat' },
  { key: 'imageMaxWidth', label: "Image max width", description: "Largest image size (width cap) when compressing attached images.", type: 'number', default: 1600, min: 320, max: 4096, step: 80, category: 'chat' },
  { key: 'defaultTopP', label: "Reply variety (top-p)", description: "Advanced: how wide a pool of words replies may draw from. Lower is safer, higher is more varied. Most people never need this.", type: 'number', default: 1, min: 0, max: 1, step: 0.05, category: 'chat' },
  { key: 'defaultFrequencyPenalty', label: "Repeat penalty", description: "Advanced: how strongly replies avoid repeating themselves. 0 is normal.", type: 'number', default: 0, min: -2, max: 2, step: 0.1, category: 'chat' },
  { key: 'retrievalTopK', label: "Passages fetched", description: "How many passages from your files Sangam fetches for each question (TopK).", type: 'number', default: 5, min: 1, max: 50, step: 1, category: 'knowledge' },
  { key: 'retrievalRerankerTopK', label: "Passages kept after re-ranking", description: "How many fetched passages survive re-ranking and reach the model.", type: 'number', default: 3, min: 1, max: 50, step: 1, category: 'knowledge' },
  { key: 'retrievalRelevanceThreshold', label: "Passage relevance cut-off", description: "Drop passages scoring below this (0\u20131), so weak matches never reach the model.", type: 'number', default: 0, min: 0, max: 1, step: 0.05, category: 'knowledge' },
  { key: 'retrievalBm25Weight', label: "Keyword vs meaning balance", description: "Blend of exact-keyword (BM25) and meaning-based search (0\u20131).", type: 'number', default: 0.5, min: 0, max: 1, step: 0.05, category: 'knowledge' },
  { key: 'retrievalFullTextThreshold', label: "Send whole document up to (characters)", description: "Documents at or under this size are sent whole instead of split into passages.", type: 'number', default: 2000, min: 0, max: 100000, step: 500, category: 'knowledge' },
  { key: 'retrievalHybrid', label: "Keyword + meaning search", description: "Blend exact-keyword and meaning-based search when finding passages (hybrid retrieval).", type: 'boolean', default: true, category: 'knowledge' },
  { key: 'ragTemplate', label: "Passage prompt template", description: "Advanced: template wrapping retrieved passages; {{CONTEXT}} and {{QUERY}} are substituted.", type: 'string', default: '', category: 'knowledge' },
  { key: 'chunkSize', label: "Passage size (characters)", description: "How big each indexed passage is; applies to new indexing.", type: 'number', default: 1200, min: 200, max: 8000, step: 100, category: 'knowledge' },
  { key: 'chunkOverlap', label: "Passage overlap (characters)", description: "How much neighbouring passages overlap, so ideas crossing a boundary are not lost.", type: 'number', default: 200, min: 0, max: 2000, step: 50, category: 'knowledge' },
  { key: 'chunkMode', label: "How documents are split", description: "Paragraphs (default), sentences, headings as topics, or a separator pattern. Applies to new indexing and reindexing.", type: 'select', options: [{ v: 'paragraph', l: "Paragraphs" }, { v: 'sentence', l: "Sentences" }, { v: 'heading', l: "Headings / topics" }, { v: 'separator', l: "Separator pattern" }], default: 'paragraph', category: 'knowledge' },
  { key: 'chunkSeparator', label: "Separator pattern", description: "Pattern that starts a new chunk when splitting by separator (for example a line of dashes).", type: 'string', default: '', category: 'knowledge' },
  { key: 'showInputSelections', label: "Show input selections", description: "Show the selected-tools picker in the composer.", type: 'boolean', default: true, category: 'chat' },
  // RP-B: no code ever read this switch — dictated words always land
  // in the message box for checking first (owner rule), so a live
  // toggle promised auto-send Sangam never does. Honest disabled,
  // like the wake-word switch; the stored key stays harmless.
  { key: 'voiceAutoSend', label: "Auto-send after voice transcription (not available)", description: "Dictated words always land in the message box for you to check and edit first — Sangam never sends them by itself, so this switch cannot turn auto-send on.", type: 'boolean', default: false, category: 'voice_output', disabled: true },
  { key: 'notificationSound', label: "Notification sound", description: "Play a notification tone (an alert sound) when a reply finishes while you are away.", type: 'boolean', default: false, category: 'general' },

  // P8-PREF-1 personalization — edited on the Personalization page.
  { key: 'userVariables', label: "Your variables", description: "Reusable {{name}} values for your prompts, as JSON. Edit them on the Personalization page.", type: 'string', default: '{}', category: 'general' },
  { key: 'labelOverrides', label: "Your words for buttons", description: "Rename core buttons (New chat, Search…) as JSON. Edit them on the Personalization page.", type: 'string', default: '{}', category: 'general' },
  { key: 'folderDefaults', label: "Folder defaults", description: "Default model and instructions per chat folder, as JSON. Edit them on the Personalization page.", type: 'string', default: '{}', category: 'chat' },
  { key: 'customCss', label: "Your own styling (CSS)", description: "Optional styling for your screen only. Anything that loads or sends data is removed. Edit it on the Personalization page.", type: 'string', default: '', category: 'appearance' },
  { key: 'customCssEnabled', label: "Use my own styling", description: "Apply your CSS above. Off by default; turn off any time to return to normal.", type: 'boolean', default: false, category: 'appearance' },
  { key: 'followUpPrompt', label: "Follow-up suggestions wording", description: "Custom instruction for follow-up chips. Empty uses the default.", type: 'string', default: '', category: 'chat' },
  { key: 'autocompletePrompt', label: "Autocomplete wording", description: "Custom instruction for ghost-text completion; {{DRAFT}} is what you typed. Empty uses the default.", type: 'string', default: '', category: 'chat' },
  { key: 'browserVoiceInput', label: "Browser voice typing", description: "When no local speech engine is installed, let the browser turn speech into editable text where it supports it. The browser may process the audio with its maker. Off means the microphone will not use the browser lane. This is not live voice conversation.", type: 'boolean', default: true, category: 'voice_output' },
  { key: 'browserVoiceOutput', label: "Browser read-aloud", description: "When no local speech engine is installed, let the browser read replies aloud where it supports it. Off means replies are not read aloud by the browser.", type: 'boolean', default: true, category: 'voice_output' },
  { key: 'geolocationEnabled', label: "Use my location", description: "Only when you press the button on the Personalization page; stored coarse, feeds {{location}}.", type: 'boolean', default: false, category: 'privacy' },
  { key: 'homeLocation', label: "My location (text)", description: "Place text used for {{location}}, e.g. a city. You can type it instead of sharing device location.", type: 'string', default: '', category: 'privacy' },
  { key: 'defaultImageModel', label: "Default image model", description: "Preferred model for making images. Empty uses the image studio default.", type: 'string', default: '', category: 'models' },

  // ---- Devices & LAN (Batch 6) ----
  { key: 'LAN_ENABLED', label: 'Allow devices on my Wi-Fi (LAN mode)',
    description: 'Opt-in, off by default. Lets a phone on the same Wi-Fi pair with this laptop and use the same Sangam. Pairing still needs your approval on this laptop.',
    type: 'boolean', default: false, category: 'devices' },
  { key: 'LAN_ALLOW_HTTP', label: 'Allow plain HTTP on LAN',
    description: 'Allow paired phones to connect over plain, unencrypted HTTP on your Wi-Fi. Anyone on the same Wi-Fi could read that traffic — prefer encrypted (TLS) below.',
    type: 'boolean', default: false, category: 'devices' },
  { key: 'LAN_REQUIRE_TLS', label: 'Require encrypted LAN (TLS)',
    description: 'Off by default: phones pair over plain HTTP on your Wi-Fi (anyone on it can read traffic). Turn on to reject unencrypted LAN connections — generate a certificate in Devices below and restart Sangam first. The desktop app does not serve encrypted LAN, so leave this off there or phones cannot pair.',
    type: 'boolean', default: false, category: 'devices' },
];

/**
 * REF-4 (D-REF-15): schema keys whose only editor is a friendly custom
 * section — the Settings page never renders a schema row for them (the
 * key, its value and its server persistence are unchanged). Search
 * reaches each friendly section through its terms, so removing a
 * row never removes the way to find the setting.
 */
export const FRIENDLY_EDITOR_ONLY_KEYS = new Set([
  'customShortcuts', 'customThemeTokens', 'savedThemes', 'routingCostCapUsd',
  'surfaceTweaks', 'userVariables', 'labelOverrides', 'folderDefaults', 'customCss',
  'pickerStartHere', 'pickerHiddenFeatures',
  // FIX13-UISET: one control per setting, in its deliberate place.
  // These keys already have a friendlier editor (Language picker,
  // Profile & password, Search tuning) — rendering a second schema
  // row beside it was a duplicated control in a random place (the
  // reply-language row even disagreed with the Language section,
  // which only offered Automatic/Follow). Search reaches the
  // friendly section via its terms; values/persistence unchanged.
  'language', 'replyLanguage',
  'displayName', 'profileBio', 'profileAvatar', 'defaultModel', 'pinnedModels',
  'retrievalTopK', 'retrievalRerankerTopK', 'retrievalRelevanceThreshold',
  'retrievalBm25Weight', 'retrievalFullTextThreshold', 'retrievalHybrid',
  'ragTemplate', 'chunkSize', 'chunkOverlap', 'chunkMode', 'chunkSeparator',
  // P51B84-SETTINGS (owner 2026-12-21: "Settings has many duplicates,
  // user confused where to go"): Design your Sangam (Appearance) is
  // the one editor for how Sangam looks — every key its grouped
  // controls, sliders, accent/tab-bar blocks and the artwork picker
  // write. The schema rows that repeated them in Appearance, Chat
  // and General are gone; Chat keeps only how chat behaves.
  // assistantBubble is the recorded transparent-output note in
  // Design, not a control (replies are always on the background).
  'theme', 'accentColor', 'density', 'cornerStyle', 'fontFamily',
  'lineHeight', 'letterSpacing', 'codeTheme', 'fontSize', 'uiScale',
  'reduceMotion', 'accessibilityMode', 'colourVision', 'tabBarStyle', 'tabBarOpacity',
  'sidebarBorder', 'sidebarStartsOpen', 'sidebarHover', 'panelSide', 'artifactOpenMode',
  'backgroundScope', 'chatBackground', 'chatBackgroundOpacity',
  'welcomeArt', 'welcomeGreeting', 'welcomeShloka', 'homeRecentChats',
  'codeLinesWrap', 'collapseCodeBlocks', 'chatBubble', 'assistantBubble',
  'showMessageAvatars', 'showMessageTimes', 'chatHoverPreviews',
  'floatingQuickActions', 'displayUsername', 'quoteStyle', 'chatDirection',
  'messageSpacing', 'messageActionsVisibility', 'messageActionLabels',
  'composerSize', 'composerRadius', 'composerTransparency', 'composerTint',
  'composerDensity', 'composerShowAttach', 'composerShowSources',
  'composerShowMode', 'composerShowTools', 'composerShowTune',
  'composerShowBackground', 'composerShowTemporary', 'composerShowActivity',
  'composerShowTokenCounter', 'showInputSelections', 'widescreenMode',
  'fadeStreamingText', 'displayChatTitleInTab',
  // Voice section is the one editor for these (it was edited in up
  // to three places: schema row, Voice section, Personalization).
  'voiceAutoSpeak', 'voiceId', 'voiceEngineBaseUrl',
  // Make Sangam yours is the one editor for these.
  'followUpPrompt', 'autocompletePrompt', 'customCssEnabled',
  'homeLocation', 'geolocationEnabled',
  // Automatic model choice / Security are the one editors; the raw
  // JSON rows that repeated them are gone.
  'routingRules', 'modelCombos', 'modelAliases', 'gatewayAliases',
  // P51B85-C: the own-image address + blur sit inside Background
  // artwork, right under the "Your own image" choice they belong
  // to (the address row used to sit far below, past fonts/panels).
  'chatBackgroundImage', 'chatBackgroundBlur',
  // P51B85-C: Context efficiency (Automatic model choice) already
  // edits these four beside its stats and Clear-cache button; the
  // schema rows above it were a second editor for the same keys
  // on the same page, under slightly different words. The reused-
  // reply lifetime joins them there so nothing is orphaned.
  'contextCompression', 'responseCache', 'responseCacheTtlMinutes',
  'promptCacheAffinity', 'contextRelay',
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

// P51B94-C: people type plurals for singular settings ("sounds",
// "passwords", "folders", "haptics") — prefix matching alone made
// those dead ends. The singular stem is one more exact alternative;
// "glass"/"status"/"analysis" keep their ending (not plurals).
export function settingsWordStem(word) {
  if (word.length > 4 && word.endsWith('ies')) return `${word.slice(0, -3)}y`;
  if (/(?:s|x|z|ch|sh)es$/.test(word)) return word.slice(0, -2);
  if (word.length > 3 && word.endsWith('s') && !/(?:ss|us|is)$/.test(word)) {
    return word.slice(0, -1);
  }
  return word;
}

const SEARCH_FILLER = new Set(['about', 'the', 'a', 'an', 'to', 'of',
  'for', 'in', 'on', 'my', 'your', 'how', 'what', 'is', 'do', 'i',
  'make', 'turn', 'please', 'can', 'where', 'want', 'need', 'get', 'set',
  // RQ-E: natural phrases measured dead in Chromium — "change
  // colour/language", "make it dark", "sign me out", "text too
  // small", "import from …", "clear all data", "backup every day".
  // These words carry no place; the remaining word names it.
  'change', 'it', 'me', 'too', 'from', 'all', 'every',
  'with',  // RAM-F: "share with friend" dead-ended on "with".
  // RV-E: "on" was filler but "off" was not, so "sound off",
  // "notifications off", "enable dark mode", "disable
  // animations" and "stop notifications" all dead-ended while
  // their "turn on …" twins worked (measured in Chromium).
  // On/off words name a state, never a place.
  'off', 'enable', 'disable', 'enabled', 'disabled',
  'activate', 'deactivate', 'stop', 'allow', 'not',
  // RAJ-B: "mode" names a state, never a place — "private mode"
  // and "dark mode" dead-ended / misled on the second word.
  'mode',
  // RAM judge: "press enter" and "zoom out" dead-ended beside
  // Send message with / Font size ("zoom in" worked). Press
  // and out name an action/direction, never a place; sign-out
  // and log-out still land via sign/login in the profile terms.
  'press', 'out']);

/** The words in a search that name a place (filler dropped). */
export function settingsSearchWords(query) {
  return query.trim().toLowerCase().split(/[^a-z0-9]+/).filter(Boolean)
    .filter((w) => !SEARCH_FILLER.has(w));
}

export function matchesSettingsQuery(query, fields) {
  // P51B86-C: word-start match, not substring — "reset" matched
  // every "preset" (p-reset) and led search with six presets.
  // Prefix still works ("notif" finds notifications).
  const words = fields.join(' ').toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);
  const typed = query.trim().toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);
  const terms = typed.filter((w) => !SEARCH_FILLER.has(w));
  if (!terms.length) {
    // Exact label words only: "about" is a name, "the" must not flood.
    const label = (fields[0] || '').toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);
    return typed.length > 0 && typed.every((word) => label.includes(word));
  }
  return terms.every((word) => words.some((w) => w.startsWith(word)
      || w === settingsWordStem(word)));
}

// FIX13-UISET: plain words people actually type, mapped to the words
// the schema uses — "dark mode" must find Theme, "wifi" the LAN rows.
const SEARCH_SYNONYMS = {
  __proto__: null, // Typed words like "constructor" are not inherited synonyms.
  dark: ['theme', 'ink'], light: ['theme', 'paper'], night: ['theme', 'ink'],
  bigger: ['font', 'size', 'scale'], smaller: ['font', 'size', 'scale'],
  wifi: ['lan', 'wi-fi'], phone: ['pairing', 'lan'],
  sound: ['notification'], speak: ['voice', 'speak'],
  colour: ['color', 'accent', 'theme'],
  // RAT-B: American "color blind" dead-ended (colour worked).
  color: ['colour', 'accent', 'theme'],
  picture: ['background', 'artwork', 'avatar'],
  photo: ['avatar', 'background'], name: ['display', 'profile'],
  speed: ['voice', 'latency'], cost: ['budget', 'usage'],
  money: ['budget', 'usage'], memory: ['memories', 'knowledge'],
  private: ['privacy', 'temporary'],
  // RAJ-B: "ringtone" dead-ended; the sound is Notification sound.
  ringtone: ['notification', 'sound'],
  password: ['profile'], avatar: ['profile'],
  wallpaper: ['background', 'artwork'],
  dictation: ['dictated', 'typing', 'speech'],
  dictate: ['dictated', 'typing', 'speech'],
  audio: ['sound'], internet: ['web'], online: ['web'],
  zoom: ['font', 'size', 'scale'], apikey: ['api'],
  // RAM-F: "enter key" dead-ended beside Send message with.
  key: ['enter', 'send'],
  mute: ['notification', 'sound'], volume: ['sound'],
  rate: ['speech', 'speed'],
  // P51B91-C: "vibration" never prefix-matches "Vibrate" in the
  // Haptic description; "incognito" is Temporary (no-save) chat.
  vibration: ['haptic', 'vibrate'], buzz: ['haptic', 'vibrate'],
  incognito: ['temporary'],
  // P51B94-C: plain words for existing controls (measured dead
  // ends in the settings probe) — larger/increase text is Font
  // size, longer/shorter replies the Reply length limit, tone is
  // Formality/Output style, a search engine is the Web search
  // provider, suggestions are follow-ups/autocomplete, animation
  // is Reduce motion, attachments are the attach controls.
  larger: ['font', 'size', 'scale'], increase: ['font', 'size', 'scale'],
  decrease: ['font', 'size', 'scale'],
  longer: ['length', 'limit'], shorter: ['length', 'limit'],
  // RAM judge: a notification/alert tone is the notification
  // sound, not only reply tone (formality/style).
  tone: ['formality', 'style', 'sound'],
  translate: ['language'], translation: ['language'],
  engine: ['provider'],
  suggestion: ['follow', 'autocomplete'],
  attachment: ['attach', 'attached', 'upload'],
  animation: ['motion', 'animations'],
  // P51B104-C: 'encryption'/'secure' were dead ends; the rows say
  // encrypted (TLS) and the section says Security.
  encryption: ['encrypted'], secure: ['encrypted', 'security'],
  // RQ-E: stopping a share is revoking its public link.
  unshare: ['share', 'revoke', 'public'],
  // RAJ-F: plain words measured dead beside existing rows —
  // a ringtone is the notification sound, randomness is reply
  // creativity, personality is formality/style, a secret chat
  // is Temporary, speaking speed is Speech speed, image
  // generation is the default image model, start/home page is
  // Landing page mode, typeface/magnify are font/text size.
  ringtone: ['notification', 'sound'], beep: ['notification', 'sound'],
  chime: ['notification', 'sound'], ping: ['notification', 'sound'],
  randomness: ['creativity', 'temperature'],
  personality: ['formality', 'style'],
  secret: ['temporary'], speaking: ['speech'],
  generation: ['image', 'model'],
  start: ['landing'], home: ['landing'],
  typeface: ['font'], magnify: ['font', 'size', 'scale'],
  // RAK-F: plain words measured dead beside existing rows —
  // clipboard is Copy formatted text, image quality/resolution
  // is image compression/max width, attachment size is the
  // image size cap, browsing is Web search, context window
  // is the context rows.
  clipboard: ['copy'],
  quality: ['compress', 'image'], resolution: ['image', 'width'],
  browsing: ['web'], window: ['context'],
  // RAL judge: flashing is Reduce motion, reasoning is
  // Show thinking — both dead-ended beside those rows.
  flashing: ['motion', 'animations'],
  flash: ['motion', 'animations'],
  reasoning: ['thinking'],
  // RAS-B: "chain of thought"/"thoughts" dead-ended beside
  // Show thinking (reasoning already landed there).
  thought: ['thinking'], chain: ['thinking'],
  // RAT-B: plain words measured dead beside existing rows —
  // eyesight is font size/accessibility, hinglish is the
  // language rows, male/female voice is the Voice picker,
  // listen/talk are the voice rows.
  eyesight: ['font', 'size', 'accessibility'],
  hinglish: ['language'],
  male: ['voice'], female: ['voice'],
  listen: ['voice', 'aloud'], talk: ['voice', 'dictated'],
  // RAU-B: glasses/spectacles are the font-size rows.
  glasses: ['font', 'size', 'accessibility'],
  spectacles: ['font', 'size', 'accessibility'],
};

export function searchSettings(query) {
  // P51B88-C: filler words match descriptions, not settings —
  // "about" dragged in Faster file/email search ("measured about
  // 16 MB"). Drop them; a query of only filler has no schema hit
  // (the About section itself matches via its own terms).
  // P51B94-C: split on punctuation like matchesSettingsQuery, so
  // "font-size"/"dark-mode"/"api-key" are two words here too, and
  // a plural typed word also tries its singular stem and that
  // stem's synonyms ("sounds" -> sound -> notification).
  const q = query.trim().toLowerCase();
  const words = q.split(/[^a-z0-9]+/).filter(Boolean)
    .filter((w) => !SEARCH_FILLER.has(w));
  if (!words.length) return [];
  const expanded = words.map((w) => {
    const stem = settingsWordStem(w);
    return [w, ...(stem === w ? [] : [stem]),
      ...(SEARCH_SYNONYMS[w] || []), ...(SEARCH_SYNONYMS[stem] || [])];
  });
  // Compile once per query. Only the typed word can match a prefix.
  // Exact synonyms keep "wifi" → "lan" from matching "language".
  const patterns = expanded.map((alts) => [...new Set(alts)].map((a, i) =>
    new RegExp(`(^|[^a-z0-9])${a.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}${i ? '([^a-z0-9]|$)' : ''}`)));
  const hits = SETTINGS_SCHEMA.filter((s) => {
    // P51B104-C: the category label and the camelCase key are not
    // search words — every Chat row matched 'composer', every
    // Knowledge row 'memory', every Providers row 'provider', and
    // composerShow* keys flooded 'composer' (52/37/29/27 results).
    // Sections still match their category, so category words land
    // on the category's sections; an exact key name still finds
    // its row for developer depth.
    if (q === s.key.toLowerCase()) return true;
    const hay = [s.label, s.description,
      ...(s.options || []).map((option) => option.l)].join(' ').toLowerCase();
    return patterns.every((group) => group.some((pattern) => pattern.test(hay)));
  });
  // Ranked, not schema order: exact label, then label start, then
  // label contains, then everything else — the setting named what
  // you typed is first, never buried under description matches.
  const terms = expanded.flat();
  const score = (s) => {
    const label = s.label.toLowerCase();
    if (label === q) return 0;
    if (label.startsWith(q)) return 1;
    if (label.includes(q)) return 2;
    if (words.every((w) => label.includes(w))) return 3;
    if (terms.some((a) => label.includes(a))) return 4;
    return 5;
  };
  return hits.sort((a, b) => score(a) - score(b));
}

// RAC-F: a one-word typo was a dead end — "passwrod" matched
// nothing and the empty state only offered generic examples.
// Suggest the closest real settings word (edit distance 1, or 2
// for longer words; a swapped pair counts as one slip, the
// commonest typo) and let one tap search it. Dictionary is the
// words search itself knows: schema labels, section/control
// labels and their plain-word terms, header actions — passed in
// as extraTexts by the settings page, which owns those lists.
let settingsWordCache = null;
export function settingsSearchSuggestion(query, extraTexts = []) {
  const typed = query.trim().toLowerCase();
  if (!/^[a-z]{4,}$/.test(typed)) return null;
  if (!settingsWordCache) {
    const words = new Set();
    const add = (text) => {
      for (const w of String(text || '').toLowerCase()
        .split(/[^a-z]+/)) {
        if (w.length >= 4) words.add(w);
      }
    };
    for (const def of SETTINGS_SCHEMA) add(def.label);
    for (const text of extraTexts) add(text);
    settingsWordCache = [...words];
  }
  const limit = typed.length >= 7 ? 2 : 1;
  let best = null;
  let bestDistance = limit + 1;
  for (const word of settingsWordCache) {
    if (Math.abs(word.length - typed.length) > limit) continue;
    // Small Levenshtein with adjacent transposition = 1.
    const rows = [Array.from({ length: word.length + 1 },
      (_, i) => i)];
    for (let i = 1; i <= typed.length; i += 1) {
      const row = [i];
      for (let j = 1; j <= word.length; j += 1) {
        let cost = Math.min(
          rows[i - 1][j] + 1,
          row[j - 1] + 1,
          rows[i - 1][j - 1] + (typed[i - 1] === word[j - 1] ? 0 : 1));
        if (i > 1 && j > 1 && typed[i - 1] === word[j - 2]
            && typed[i - 2] === word[j - 1]) {
          cost = Math.min(cost, rows[i - 2][j - 2] + 1);
        }
        row.push(cost);
      }
      rows.push(row);
    }
    const distance = rows[typed.length][word.length];
    if (distance > 0 && distance < bestDistance) {
      best = word;
      bestDistance = distance;
      if (distance === 1 && word.length === typed.length) break;
    }
  }
  return best;
}

