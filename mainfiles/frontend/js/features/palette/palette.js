/**
 * Command palette (Ctrl/Cmd+P) — quick actions for everything in the app.
 *
 * open chat platform patterns-style quick launcher: fuzzy-filtered list of actions covering
 * chat, skills, teams, learn, analytics, settings, and export. Feature-gated
 * actions appear only when their backend flag is on.
 */

import { t as tr } from '../../shared/i18n.js';
import { apiFetch } from '../../shared/http.js';
import { getFeatures } from '../../shared/features.js';
import { downloadConversationExport } from '../../shared/downloads.js';
import { getSetting, getSettingsAccount } from '../../shared/settings_store.js';
import { bindingDisplayParts, bindingMatchesEvent, getEffectiveShortcuts } from '../../shared/shortcuts.js';
import { listPaletteCommands } from './contributions.js';
import { FEATURES, GROUP_LABELS } from '../tabs/features.js';
import { FEATURE_DESCRIPTIONS } from '../tabs/features_catalogue.js';
import { copyTextToClipboard, escapeHtml } from '../../shared/utils.js';
import { getActiveChatId } from '../../core/state.js';
import { toggleTheme } from '../settings/appearance.js';
import {
  SEARCH_MIN_LENGTH, SEARCH_MIN_LENGTH_PROMPT, searchNoResults,
} from '../../shared/search.js';
import {
  dedupeContentSearchActions, rankContentSearchActions,
} from '../../shared/search_rank.js';
import {
  popOverlayHistory, pushOverlayHistory,
} from '../../shared/focus_trap.js';

let flags = {};
let paletteEl = null;
let selectedIndex = 0;
let visibleActions = [];
let contentSearch = false;
let contentRequest;
let contentDelay;
let contentActions = [];
let contentScope = 'all';
const scopes = { all: 'All', chat: 'Chats', file: 'Files', memory: 'Memories' };

function resultScope({ id }) {
  if (id.startsWith('chat:') || id.startsWith('knowledge:chat:')) return 'chat';
  return id.startsWith('knowledge:memory:') ? 'memory' : 'file';
}

const commandIcons = new Map([
  ['new-chat', 'plus'], ['search-content', 'magnifying-glass'], ['skills', 'book'],
  ['settings', 'gear'], ['models', 'cube'], ['export', 'arrow-down'],
  ['import-chat', 'folder-open'], ['theme', 'moon'], ['notifications', 'bell'],
  ['websearch', 'globe'], ['copy', 'copy'], ['regen', 'rotate-right'],
  ['home', 'house'], ['work', 'briefcase'], ['create', 'palette'], ['knowledge', 'book-open'],
  ['teams', 'users'], ['compare', 'scale-balanced'], ['runs', 'clock'],
  ['learn', 'graduation-cap'], ['usage', 'chart-line'],
  ['shortcuts', 'keyboard'], ['inspector', 'sliders'],
]);

function filteredContent() {
  return contentScope === 'all' ? contentActions
    : contentActions.filter((action) => resultScope(action) === contentScope);
}

function optionIcon(action) {
  if (contentSearch) return { chat: 'message', file: 'file-lines', memory: 'bookmark' }[resultScope(action)];
  if (action.id.startsWith('settings-')) return 'gear';
  if (action.id.startsWith('tab:')) return 'layer-group';
  return commandIcons.get(action.id) || 'bolt';
}
for (const feature of FEATURES) commandIcons.set('open-feature-' + feature.id, feature.icon.slice(3));

let contentStatus = '';
let contentSources = [];
const CONTENT_SEARCH_TIMEOUT_MS = 12_000;
let contentQuery = '';
let returnFocus;
let openRequest = 0;

function app() {
  return window.sangamApp || {};
}

async function loadFlags() {
  // OPT-8: shared getter — one /features request for the whole startup.
  flags = await getFeatures();
}

function buildActions() {
  const a = app();
  // P51B112-C: hints name the effective binding — after a rebind
  // the hard-coded "Ctrl+K" etc. lied about what to press.
  const effective = getEffectiveShortcuts(getSetting('customShortcuts'));
  const hint = (id) => bindingDisplayParts(effective[id]).join('+');
  const actions = [
    { id: 'new-chat', label: 'New chat', hint: hint('new-chat'), run: () => a.startNewChat?.() },
    { id: 'search-content', label: 'Search everything', hint: hint('search-content'), run: () => openPalette({ searchContent: true, preserveQuery: false }) },
    { id: 'skills', label: 'Open Library', run: () => a.openSkillsTab?.() },
    { id: 'settings', label: 'Open Settings', hint: hint('open-settings'), run: () => a.openSettings?.() },
    {
      id: 'models', label: 'Switch model', hint: hint('switch-model'),
      run: (source) => {
        const chat = workspaceTabs?.getChatWorkspaceActions(source);
        if (chat) chat.openModelPicker();
        else a.openModelDropdown?.();
      },
    },
    {
      // FIN-5 (M-P41): one export entry with a format choice (below),
      // matching the share dialog which already offers both downloads.
      // The two entries ("Export current chat as Markdown" / "…as JSON")
      // are gone; the formats and the download path are unchanged.
      id: 'export', label: 'Export current chat', run: (source) => openExportFormatDialog(source),
    },
    {
      id: 'import-chat', label: 'Import conversations',
      run: (source) => import('../sidebar/chat_import.js').then(({ openChatImportDialog }) => openChatImportDialog(source)),
    },
    { id: 'theme', label: 'Toggle theme', hint: hint('toggle-theme'), run: () => toggleTheme() },
    { id: 'websearch', label: 'Toggle web search', hint: hint('toggle-web-search'), run: () => toggleWebSearch() },
    { id: 'copy', label: 'Copy last response', hint: hint('copy-last'), run: () => copyLast() },
    { id: 'regen', label: 'Regenerate last response', hint: hint('regenerate'), run: () => a.regenerate?.() },
  ];
  // UI-simplify: every destination is palette-reachable. Chat is already
  // covered by "New chat"; these land on the destination itself, not a
  // section inside it. No existing action is removed.
  actions.push(
    { id: 'home', label: 'Open Overview', run: () => import('../tabs/tabs.js').then((m) => m.showTool('home')) },
    { id: 'work', label: 'Open Work', run: () => import('../tabs/tabs.js').then((m) => m.showTool('work')) },
    { id: 'create', label: 'Open Create', run: () => import('../tabs/tabs.js').then((m) => m.showTool('create')) },
    { id: 'knowledge', label: 'Open Knowledge', run: () => import('../tabs/tabs.js').then((m) => m.showTool('knowledge')) },
  );
  actions.push({
    id: 'teams', label: 'Open Agent teams',
    run: () => import('../tabs/tabs.js').then((m) => m.showToolSub('agents', 'data-agentsub', 'teams')),
  });
  actions.push({
    id: 'compare', label: 'Compare models',
    run: () => import('../tabs/tabs.js').then((m) => m.showToolSub('agents', 'data-agentsub', 'compare')),
  });
  actions.push({
    id: 'runs', label: 'Open Activity', keywords: 'runs run history jobs',
    run: () => import('../tabs/tabs.js').then((m) => m.openToolTab('work.activity')),
  });
  if (flags.learning) {
    // Batch 1: this used to open the bare Settings landing page. Learn now
    // lives as the Learn section inside Knowledge — go there for real.
    actions.push({
      id: 'learn', label: 'Open Learn mode',
      run: () => import('../tabs/tabs.js').then((m) => { m.showToolSection('knowledge', 'study'); }),
    });
  }
  if (flags.analytics) {
    // REF-5 (D-REF-5-A3): Usage is its own Settings entry now
    // (Settings → Usage) instead of landing the user on the Settings
    // front page.
    actions.push({
      id: 'usage', label: 'Open Usage analytics',
      run: () => import('../tabs/tabs.js').then((m) => { m.showToolSection('settings', 'usage'); }),
    });
  }
  // REF-5 (D-REF-5-A1/A2): the most-used Settings sections, one keystroke
  // away. Usage needs no new entry — 'usage' above already covers it.
  actions.push(
    { id: 'settings-provider-keys', label: 'Open Provider API keys',
      run: () => import('../tabs/tabs.js').then((m) => { m.showToolSection('settings', 'provider-keys'); }) },
    { id: 'settings-doctor', label: 'Open Connection check', keywords: 'doctor diagnostics health',
      run: () => import('../tabs/tabs.js').then((m) => { m.showToolSection('settings', 'doctor'); }) },
    { id: 'settings-model-fit', label: 'Open Models for this computer', keywords: 'model fit local hardware vram',
      run: () => import('../tabs/tabs.js').then((m) => { m.showToolSection('settings', 'model-fit'); }) },
    { id: 'settings-shortcuts', label: 'Open Shortcuts',
      run: () => import('../tabs/tabs.js').then((m) => { m.showToolSection('settings', 'shortcuts'); }) },
    { id: 'settings-eval-tasks', label: 'Open Model score checks', keywords: 'eval evaluation benchmark score',
      run: () => import('../tabs/tabs.js').then((m) => { m.showToolSection('settings', 'eval-tasks'); }) },
    { id: 'settings-writing-cleanup', label: 'Open Writing cleanup',
      run: () => import('../tabs/tabs.js').then((m) => { m.showToolSection('settings', 'quality-preview'); }) },
  );
  // REF-10 (D-REF-16-H): every feature is palette-reachable. Generated
  // from the registry so a future feature cannot be palette-invisible.
  // 'work.activity' already has its dedicated "Open Runs" action above, so
  // it is skipped here rather than listed twice. Each action routes through
  // openToolTab, so it focuses the existing tab/section, never duplicates.
  for (const f of FEATURES) {
    if (f.id === 'work.activity') continue;
    actions.push({
      id: `open-feature-${f.id}`, label: `Open ${f.title}`,
      hint: GROUP_LABELS[f.dest] || f.dest,
      keywords: `${FEATURE_DESCRIPTIONS[f.id]?.[0] || ''} ${FEATURE_DESCRIPTIONS[f.id]?.[1] || ''}`,
      run: () => import('../tabs/tabs.js').then((m) => m.openToolTab(f.id)),
    });
  }
  // REF-10 (D-REF-16-E / M-P35): the Inspector and the shortcuts help were
  // keyboard-only; both are palette actions now.
  // D-SB-14: Notifications joins them — the sidebar bell is gone, so
  // this palette action is the desktop entry point to the inbox.
  actions.push(
    { id: 'inspector', label: 'Toggle Inspector', hint: 'Ctrl+Shift+I',
      run: () => import('../inspector/inspector.js').then((m) => m.toggleInspector()) },
    { id: 'notifications', label: 'Open notifications',
      run: () => import('../notifications/notifications.js').then((m) => m.openNotificationsPanel()) },
    { id: 'shortcuts', label: 'Keyboard shortcuts', hint: hint('shortcuts-help'),
      run: () => { app().openShortcuts?.(); } },
  );
  // SG-0175 (D-EXT-6): commands contributed through the palette extension
  // point (features/palette/contributions.js), not hard-coded here. A
  // contribution whose id collides with a built-in is skipped.
  const builtInIds = new Set(actions.map((a) => a.id));
  actions.push(...listPaletteCommands().filter((c) => !builtInIds.has(c.id)));
  if (workspaceTabs) {
    actions.push(...workspaceTabs.getOpenWorkspaceTabs().map(({ id, title }) => ({
      id: `tab:${id}`, label: `Switch to ${title}`, hint: 'Open tab',
      run: () => workspaceTabs.switchTab(id),
    })));
  }
  return actions;
}

async function exportChat(source, format) {
  const workspace = workspaceTabs?.getChatWorkspaceActions(source);
  const chatId = workspace ? workspace.getActiveChatId() : getActiveChatId();
  if (!chatId) {
    app().showToast?.({ type: 'info', title: 'No active chat to export' });
    return;
  }
  const signal = getSettingsAccount()?.signal;
  try {
    if (await downloadConversationExport(chatId, format, { signal })) {
      app().showToast?.({ type: 'success', title: 'Chat exported' });
    }
  } catch (err) {
    if (!signal?.aborted) {
      app().showToast?.({ type: 'error', title: 'Export failed', message: err?.message || String(err) });
    }
  }
}

// FIN-5 (M-P41): the format choice for the one "Export current chat"
// palette entry — same dialog pattern and download copy as the share
// dialog (`features/sidebar/chat_sharing.js`), same `exportChat` path.
function openExportFormatDialog(source) {
  // P51B112-C: with no active chat the format dialog was a dead
  // end — every format only toasted afterwards. Say so first.
  const workspace = workspaceTabs?.getChatWorkspaceActions(source);
  if (!(workspace ? workspace.getActiveChatId() : getActiveChatId())) {
    app().showToast?.({ type: 'info', title: 'No active chat to export' });
    return;
  }
  const dialog = document.createElement('dialog');
  dialog.className = 'file-preview-dialog chat-share-dialog';
  dialog.setAttribute('aria-labelledby', 'chatExportTitle');
  dialog.innerHTML = `
    <h2 id="chatExportTitle">Export current chat</h2>
    <p>Choose a format. All contain the conversation title and full message text. JSON also includes dates and attachment references; PDF is a plain readable transcript.</p>
    <div class="chat-share-actions">
      <button type="button" class="btn-secondary" data-format="markdown">Markdown</button>
      <button type="button" class="btn-secondary" data-format="txt">Plain text</button>
      <button type="button" class="btn-secondary" data-format="pdf">PDF</button>
      <button type="button" class="btn-secondary" data-format="json">JSON</button>
    </div>
    <form method="dialog"><button class="btn-secondary" data-close>Close</button></form>`;
  dialog.querySelectorAll('[data-format]').forEach((button) => {
    button.addEventListener('click', () => {
      dialog.close();
      void exportChat(source, button.dataset.format);
    });
  });
  dialog.addEventListener('close', () => {
    dialog.remove();
    // P51B124-H: closing (format picked or Escape) dropped focus
    // to <body>; land back in the message box, else the Chat tab.
    const input = document.getElementById('messageInput');
    (input?.checkVisibility() ? input
      : document.getElementById('mainTab'))?.focus();
  });
  document.body.appendChild(dialog);
  dialog.showModal();
  dialog.querySelector('[data-format="markdown"]').focus();
}

async function toggleWebSearch() {
  // UI-simplify fix: the old code clicked #webSearchToggle, which does
  // not exist, so the action silently did nothing. Use the same
  // setToolEnabled('web_search', …) path as the app.js Alt+W handler.
  const { isToolEnabled, setToolEnabled } = await import('../composer/popovers.js');
  const on = !isToolEnabled('web_search');
  const changed = setToolEnabled('web_search', on);
  app().showToast?.({ type: 'info', title: changed ? (on ? 'Web search on for the next reply' : 'Web search off') : 'Web search unavailable' });
}

function copyLast() {
  const msgs = app().getMessages?.() || [];
  const last = msgs.slice().reverse().find((m) => m.role === 'assistant');
  if (!last?.content) {
    app().showToast?.({ type: 'info', message: 'No assistant message to copy.' });
    return;
  }
  copyTextToClipboard(last.content).then(() => {
    app().showToast?.({ type: 'success', message: 'Last response copied.' });
  }).catch(() => app().showToast?.({ type: 'error', message: 'Last response could not be copied — select it and copy it manually.' }));
}

function ensurePalette() {
  if (paletteEl) return paletteEl;
  paletteEl = document.createElement('div');
  paletteEl.id = 'paletteOverlay';
  paletteEl.className = 'modal-overlay hidden';
  paletteEl.innerHTML = `
    <div class="modal palette-modal" role="dialog" aria-modal="true" aria-label="Command palette">
      <div class="palette-header">
        <div class="palette-modes" role="group" aria-label="Search mode">
          <button type="button" class="btn-secondary btn-sm" data-palette-mode="content">Search everything</button>
          <button type="button" class="btn-secondary btn-sm" data-palette-mode="commands">All features</button>
        </div>
        <button class="icon-btn" id="paletteClose" type="button" aria-label="Close search"><i class="fa-solid fa-xmark" aria-hidden="true"></i></button>
      </div>
      <div class="palette-input-wrap">
        <i class="fa-solid fa-terminal" aria-hidden="true"></i>
        <input id="paletteInput" type="search" enterkeyhint="search" autocapitalize="none" spellcheck="false" placeholder="Search features and commands…" autocomplete="off" aria-label="Search features and commands"
          role="combobox" aria-autocomplete="list" aria-controls="paletteList" aria-expanded="false">
        <button type="button" id="paletteClear" class="btn-secondary btn-sm" hidden>Clear</button>
      </div>
      <div class="palette-scopes" role="group" aria-label="Filter results" hidden>
        ${Object.entries(scopes).map(([scope, name]) =>
          `<button type="button" data-scope="${scope}" aria-pressed="false">${name}</button>`).join('')}
      </div>
      <div class="palette-list" id="paletteList" role="listbox"></div>
      <p class="palette-empty" id="paletteStatus" role="status"></p>
      <button type="button" class="btn-secondary palette-retry" id="paletteRetry" hidden>Retry missing results</button>
      <div class="palette-hint"><kbd>↑↓</kbd> navigate · <kbd>↵</kbd> run · <kbd>esc</kbd> close</div>
    </div>`;
  document.body.appendChild(paletteEl);
  paletteEl.querySelectorAll('[data-palette-mode]').forEach((button) => {
    button.addEventListener('click', () => openPalette({ searchContent: button.dataset.paletteMode === 'content' }));
  });
  const input = paletteEl.querySelector('#paletteInput');
  paletteEl.querySelector('#paletteClose').addEventListener('click', () => closePalette());
  paletteEl.querySelector('.palette-scopes').addEventListener('click', (event) => {
    const button = event.target.closest('[data-scope]');
    if (!button) return;
    contentScope = button.dataset.scope;
    selectedIndex = 0;
    renderList();
    input.focus();
  });
  const list = paletteEl.querySelector('#paletteList');
  list.addEventListener('click', (event) => {
    const row = event.target.closest('.palette-item');
    if (!row) return;
    selectedIndex = Number(row.dataset.idx);
    runSelected();
  });
  list.addEventListener('mousemove', (event) => {
    const row = event.target.closest('.palette-item');
    if (row) moveSelectionTo(Number(row.dataset.idx), false);
  });
  window.matchMedia('(max-width: 640px)').addEventListener('change', () => {
    if (isPaletteOpen()) syncPaletteScrollCue();
  });
  paletteEl.querySelector('#paletteRetry').addEventListener('click', () => {
    input.focus();
    loadContentSources(contentSources.filter((source) => source.state === 'failed'));
  });
  const clear = paletteEl.querySelector('#paletteClear');
  clear.addEventListener('click', () => {
    input.value = '';
    input.dispatchEvent(new Event('input', { bubbles: true }));
    input.focus();
  });
  input.addEventListener('input', () => {
    clear.hidden = !input.value;
    selectedIndex = 0;
    if (contentSearch) queueContentSearch(input.value);
    else renderList(input.value);
  });
  input.addEventListener('keydown', (e) => {
    // P51B112-C: IME composition owns Enter/arrows (confirming a
    // candidate ran the selected command); a held Enter must not
    // run a command repeatedly.
    if (e.isComposing || e.keyCode === 229) return;
    if (e.key === 'ArrowDown') { e.preventDefault(); moveSelection(1); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); moveSelection(-1); }
    else if (e.key === 'Home') { e.preventDefault(); moveSelectionTo(0); }
    else if (e.key === 'End') { e.preventDefault(); moveSelectionTo(visibleActions.length - 1); }
    else if (e.key === 'PageDown') { e.preventDefault(); moveSelection(10, false); }
    else if (e.key === 'PageUp') { e.preventDefault(); moveSelection(-10, false); }
    else if (e.key === 'Enter' && !e.repeat) { e.preventDefault(); runSelected(); }
  });
  paletteEl.addEventListener('click', (e) => { if (e.target === paletteEl) closePalette(true); });
  // Focus trap: Tab/Shift+Tab cycle only within the palette while it is
  // open (input + currently rendered action buttons, queried live because
  // the list re-renders on filter). Without this, Tab walked
  // out into the page behind the modal.
  // On document, not paletteEl: clicking plain palette text drops
  // focus to <body>, and Tab must re-enter, not walk behind (UI16).
  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Tab' || paletteEl.classList.contains('hidden')) return;
    const focusable = Array.from(paletteEl.querySelectorAll(
      'input:not([disabled]), button:not([disabled]):not([tabindex="-1"])')).filter((el) => el.offsetParent !== null || el === document.activeElement);
    if (!focusable.length) return;
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    if (!paletteEl.contains(document.activeElement)) {
      e.preventDefault();
      (e.shiftKey ? last : first).focus();
    } else if (e.shiftKey && document.activeElement === first) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault();
      first.focus();
    }
  }, true);
  return paletteEl;
}

function matches(action, query) {
  // P8-UI-1: plain label first, old/jargon terms still findable.
  // P51B112-C: every word must match, in any order — "settings
  // open" and "chat new" found nothing against 58 commands.
  const haystack = `${action.label} ${action.keywords || ''} ${action.hint || ''}`.toLowerCase();
  return query.toLowerCase().split(/\s+/).filter(Boolean)
    .every((term) => haystack.includes(term));
}

// P51B121-H: typing a feature's exact name put a keyword match
// first ("Automations" -> Open Workflows, whose description mentions
// automations), so Enter opened the wrong feature. Exact/whole-label
// matches rank before description-only matches; order is otherwise
// the built-in order (stable).
function labelRank(action, query) {
  const label = action.label.toLowerCase();
  const q = query.toLowerCase();
  if (label === q || label === `open ${q}`) return 0;
  if (label.startsWith(q) || label.includes(` ${q}`)) return 1;
  if (label.includes(q)) return 2;
  return 3;
}

function optionHint(action) {
  if (!action.hint) return '';
  const hint = escapeHtml(action.hint);
  if (contentSearch) return `<small dir="auto">${hint}</small>`;
  if (action.id.startsWith('open-feature-') || action.id.startsWith('tab:')) {
    return `<small class="palette-destination">${hint}</small>`;
  }
  return `<kbd>${hint}</kbd>`;
}

function renderList(query = '') {
  const list = paletteEl.querySelector('#paletteList');
  const input = paletteEl.querySelector('#paletteInput');
  const q = query.trim();
  const filters = paletteEl.querySelector('.palette-scopes');
  filters.hidden = !contentSearch;
  if (contentSearch) {
    visibleActions = filteredContent();
    for (const button of filters.children) {
      button.setAttribute('aria-pressed', String(button.dataset.scope === contentScope));
    }
  } else {
    visibleActions = buildActions().filter((a) => !q || matches(a, q));
  }
  if (!contentSearch && q) {
    visibleActions = visibleActions
      .map((action, index) => ({ action, index, rank: labelRank(action, q) }))
      .sort((a, b) => a.rank - b.rank || a.index - b.index)
      .map(({ action }) => action);
  }
  const status = paletteEl.querySelector('#paletteStatus');
  // P51B112-C: result counts are announced in command mode too
  // (sr-only; the visible count already rides in the hint line).
  status.className = contentSearch ? 'palette-empty' : 'sr-only';
  const emptyScope = contentSearch && !visibleActions.length && contentActions.length > 0 && !contentStatus;
  const message = emptyScope ? `No matching ${scopes[contentScope].toLowerCase()}. Try All.` : contentStatus;
  if (contentSearch && !message) status.className = 'sr-only';
  status.textContent = contentSearch && message ? message
    : visibleActions.length
      ? `${visibleActions.length} result${visibleActions.length === 1 ? '' : 's'}`
      : 'No matching feature. Try another word.';
  paletteEl.querySelector('#paletteRetry').hidden = !contentSearch
    || contentSources.some((source) => source.state === 'pending')
    || !contentSources.some((source) => source.state === 'failed');
  selectedIndex = Math.min(selectedIndex, Math.max(0, visibleActions.length - 1));
  input.setAttribute('aria-expanded', String(Boolean(visibleActions.length)));
  if (!visibleActions.length) {
    input.removeAttribute('aria-activedescendant');
    list.innerHTML = contentSearch ? '' : '<div class="palette-empty">No matching feature. Try another word.</div>';
    syncPaletteScrollCue();
    return;
  }
  input.setAttribute('aria-activedescendant', `palette-option-${selectedIndex}`);
  // FIX11-UI: options are not Tab stops (61 measured) — the input
  // owns focus, arrows move aria-activedescendant, click still runs.
  list.innerHTML = visibleActions.map((a, i) => `
    <button class="palette-item${i === selectedIndex ? ' selected' : ''}" type="button" tabindex="-1"
            id="palette-option-${i}" data-idx="${i}" role="option" aria-selected="${i === selectedIndex}">
      <i class="fa-solid fa-${escapeHtml(optionIcon(a))}" aria-hidden="true"></i>
      <span dir="auto" title="${escapeHtml(a.label)}">${escapeHtml(a.label)}</span>
      ${optionHint(a)}
    </button>`).join('');
  if (!selectedIndex) list.scrollTop = 0;
  syncPaletteScrollCue();
}

// F-P1-04: the list used to show a 9th item sliced in half
// at its bottom edge with no cue that more existed. Two corrections:
// (1) the list's max-height is aligned to a whole number of items, so
// no item is ever half-visible; (2) the hint names the result count
// and says "scroll for more" while the list is scrollable. Measured
// live (first item height + list padding), not hard-coded, so it holds
// across themes and font sizes.
function syncPaletteScrollCue() {
  const list = paletteEl.querySelector('#paletteList');
  const hint = paletteEl.querySelector('.palette-hint');
  if (!list || !hint) return;
  const touch = window.matchMedia('(pointer: coarse)').matches;
  const base = touch
    ? 'Tap a result to open it' : '<kbd>↑↓</kbd> navigate · <kbd>↵</kbd> run · <kbd>esc</kbd> close';
  const first = list.querySelector('.palette-item');
  if (!first) {
    hint.innerHTML = touch ? '' : base;
    list.style.maxHeight = '';
    return;
  }
  const cs = getComputedStyle(list);
  // Anchor on the stylesheet max-height (stored on first run): reading
  // the computed value after this function set an inline max-height
  // would shrink the list again on every re-render.
  // A resize across the phone breakpoint invalidates the anchor.
  if (window.matchMedia('(max-width: 640px)').matches) list.dataset.p4a1BaseMaxH = 'none';
  else if (list.dataset.p4a1BaseMaxH === 'none') delete list.dataset.p4a1BaseMaxH;
  if (!list.dataset.p4a1BaseMaxH) {
    list.style.maxHeight = '';
    list.dataset.p4a1BaseMaxH = getComputedStyle(list).maxHeight;
  }
  // P51B112-C: on phones the list flex-fills the sheet
  // (max-height:none) — never re-cap it with an inline height.
  if (list.dataset.p4a1BaseMaxH === 'none') {
    list.style.maxHeight = '';
    const count = visibleActions.length;
    hint.innerHTML = `${base} · ${count} result${count === 1 ? '' : 's'}${list.scrollHeight > list.clientHeight + 1 ? ' — scroll for more' : ''}`;
    return;
  }
  const maxH = parseFloat(list.dataset.p4a1BaseMaxH) || list.clientHeight;
  const padTop = parseFloat(cs.paddingTop);
  const padBottom = parseFloat(cs.paddingBottom);
  const itemH = first.offsetHeight;
  if (itemH > 0 && maxH > padTop + padBottom + itemH) {
    // Whole items only: the height stops at the last full item's bottom
    // edge — counting the bottom padding too would let the next item
    // peek 6px into view at the fold.
    const n = Math.max(1, Math.floor((maxH - padTop - padBottom) / itemH));
    list.style.maxHeight = `${padTop + n * itemH}px`;
  }
  const scrollable = list.scrollHeight > list.clientHeight + 1;
  const count = visibleActions.length;
  hint.innerHTML = `${base} · ${count} result${count === 1 ? '' : 's'}${scrollable ? ' — scroll for more' : ''}`;
}

function queueContentSearch(value) {
  contentRequest?.abort();
  clearTimeout(contentDelay);
  contentActions = [];
  contentSources = [];
  const query = value.trim();
  contentQuery = query;
  // REF-8: one minimum-length rule across the overlapping searches.
  contentStatus = query.length < SEARCH_MIN_LENGTH
    ? (query ? SEARCH_MIN_LENGTH_PROMPT : '')
    : 'Searching everything…';
  if (!query) contentStatus = 'Search your chats, documents, uploads and saved memories.';
  renderList();
  if (query.length < SEARCH_MIN_LENGTH) return;

  contentDelay = setTimeout(() => {
    const encoded = encodeURIComponent(query);
    contentSources = [
      {
        path: `/chats?q=${encoded}`,
        actions: (chats) => (Array.isArray(chats) ? chats : [])
          .filter((chat) => chat && chat.id).slice(0, 8).map((chat) => ({
          id: `chat:${chat.id}`, label: chat.title || 'Untitled chat',
          hint: chat.match_snippet || 'Conversation',
          run: () => import('../sidebar/sidebar.js').then(({ openChat }) => openChat(chat.id)),
        })),
      },
      {
        path: `/artifacts?type=doc&limit=8&search_content=true&q=${encoded}`,
        actions: ({ artifacts } = {}) => (Array.isArray(artifacts) ? artifacts : [])
          .filter((document) => document && document.id).map((document) => ({
          id: `document:${document.id}`, label: document.title || 'Untitled document', hint: 'Document',
          run: () => workspaceTabs.openArtifactWorkspace(document.id),
        })),
      },
      {
        path: `/knowledge/search?types=memory&types=document&limit=12&q=${encoded}`,
        actions: ({ results } = {}) => (Array.isArray(results) ? results : [])
          .filter((row) => row && row.id && row.type).map(({ type, id, label, snippet }) => ({
          id: `knowledge:${type}:${id}`, label: label || 'Untitled',
          hint: snippet || (type === 'memory' ? 'Saved memory' : 'Uploaded file'),
          run: (source) => import('../knowledge/search_preview.js').then(({ previewKnowledgeResult }) =>
            previewKnowledgeResult(type, id, { label, returnFocus: source })),
        })),
      },
    ];
    loadContentSources(contentSources);
  }, 180);
}

function reportContentSearch() {
  const active = visibleActions[selectedIndex]?.id;
  // REF-8 (M-P21): the same document/chat can arrive from two sources —
  // show it once, with one label and one click behaviour.
  // FIN-5 (M-P19): rank the merged, deduped list by the one ranking
  // (label match quality) instead of concatenating the three sources'
  // own orders — the scope hint on each row still names its source.
  contentActions = rankContentSearchActions(
    dedupeContentSearchActions(contentSources.flatMap((source) => source.results || [])), contentQuery);
  const restored = filteredContent().findIndex((item) => item.id === active);
  if (restored >= 0) selectedIndex = restored;
  const failed = contentSources.filter((source) => source.state === 'failed').length;
  contentStatus = contentSources.some((source) => source.state === 'pending') ? 'Searching everything…'
    : failed === contentSources.length ? 'Could not search everything.'
      : failed ? 'Some results could not be loaded.'
        : contentActions.length ? '' : searchNoResults(contentQuery);
  renderList();
  paletteEl.querySelector('.palette-item.selected')?.scrollIntoView({ block: 'nearest' });
}

function loadContentSources(sources) {
  if (!sources.length) return;
  contentRequest?.abort();
  const controller = new AbortController();
  contentRequest = controller;
  for (const source of sources) source.state = 'pending';
  reportContentSearch();

  const timeout = setTimeout(() => {
    for (const source of sources) {
      if (source.state === 'pending') source.state = 'failed';
    }
    controller.abort();
    reportContentSearch();
  }, CONTENT_SEARCH_TIMEOUT_MS);
  controller.signal.addEventListener('abort', () => clearTimeout(timeout), { once: true });

  function settle(source, results) {
    if (controller.signal.aborted || contentRequest !== controller || !isPaletteOpen()) return;
    source.state = results ? 'ready' : 'failed';
    source.results = results || [];
    if (sources.every((item) => item.state !== 'pending')) clearTimeout(timeout);
    reportContentSearch();
  }
  for (const source of sources) {
    apiFetch(source.path, { signal: controller.signal }).then((response) => response.json()).then(source.actions)
      .then((results) => settle(source, results), () => settle(source, null));
  }
}

function moveSelection(delta, wrap = true) {
  if (!visibleActions.length) return;
  moveSelectionTo(wrap ? (selectedIndex + delta + visibleActions.length) % visibleActions.length
    : selectedIndex + delta);
}

// Selection changes never invalidate the command list or its ranking.
function moveSelectionTo(index, scroll = true) {
  if (!visibleActions.length) return;
  const next = Math.min(visibleActions.length - 1, Math.max(0, index));
  if (next === selectedIndex) return;
  const rows = paletteEl.querySelector('#paletteList').children;
  const previous = rows[selectedIndex];
  const current = rows[next];
  previous.classList.remove('selected');
  previous.setAttribute('aria-selected', 'false');
  selectedIndex = next;
  current.classList.add('selected');
  current.setAttribute('aria-selected', 'true');
  paletteEl.querySelector('#paletteInput').setAttribute('aria-activedescendant', current.id);
  if (scroll) current.scrollIntoView({ block: 'nearest' });
}

let runningAction = false;
async function runSelected() {
  // P51B112-C: Enter/click after close (held key, double click)
  // re-ran the command against the hidden list.
  if (!isPaletteOpen() || runningAction) return;
  const action = visibleActions[selectedIndex];
  if (!action) return;
  runningAction = true;
  const source = returnFocus;
  if (action.id !== 'search-content') closePalette(false);
  try {
    await action.run(source);
  } catch (err) {
    app().showToast?.({ type: 'error', title: 'Command failed', message: err?.message || String(err) });
  } finally {
    runningAction = false;
    // P51B121-H: opening a feature from the palette left keyboard
    // focus on <body> (the palette input was hidden under it), so
    // Tab restarted from the top of the page. If the command did
    // not place focus itself (a dialog, the message box), land on
    // the now-active tab.
    if (action.id !== 'search-content'
      && (document.activeElement === document.body
        || paletteEl?.contains(document.activeElement))) {
      (document.querySelector('#tabStrip .tab-active')
        || document.getElementById('messageInput'))?.focus({ preventScroll: true });
    }
  }
}

let workspaceTabs;

export async function openPalette({ searchContent = false, focusOnClose = document.activeElement, preserveQuery } = {}) {
  ensurePalette();
  const request = ++openRequest;
  contentRequest?.abort();
  clearTimeout(contentDelay);
  const [, tabs] = await Promise.all([searchContent ? null : loadFlags(), import('../tabs/tabs.js')]);
  if (request !== openRequest) return;
  workspaceTabs = tabs;
  const wasOpen = isPaletteOpen();
  if (!wasOpen) returnFocus = focusOnClose;
  if (!wasOpen || !searchContent) contentScope = 'all';
  contentSearch = searchContent;
  paletteEl.classList.toggle('searching-content', contentSearch);
  paletteEl.querySelector('.palette-input-wrap i').className = contentSearch
    ? 'fa-solid fa-magnifying-glass' : 'fa-solid fa-terminal';
  paletteEl.querySelector('[data-palette-mode="content"]').setAttribute('aria-pressed', String(contentSearch));
  paletteEl.querySelector('[data-palette-mode="commands"]').setAttribute('aria-pressed', String(!contentSearch));
  paletteEl.classList.remove('hidden');
  if (!wasOpen) pushOverlayHistory(closePalette); // RL-E: Back closes
  selectedIndex = 0;
  const input = paletteEl.querySelector('#paletteInput');
  // P51B112-C: switching mode (buttons / Ctrl+Shift+F while open)
  // keeps the typed words; a fresh open starts clean. The
  // "Search everything" command passes preserveQuery:false so
  // its own name is not searched.
  const keepQuery = preserveQuery ?? wasOpen;
  if (!keepQuery) input.value = '';
  paletteEl.querySelector('#paletteClear').hidden = !input.value;
  input.maxLength = contentSearch ? 150 : 200;
  input.placeholder = contentSearch ? 'Search everything…' : 'Search features and commands…';
  input.setAttribute('aria-label', contentSearch ? 'Search everything' : 'Search features and commands');
  if (contentSearch) queueContentSearch(input.value);
  else renderList(input.value);
  input.focus();
}

export function closePalette(restoreFocus = true) {
  popOverlayHistory(closePalette);
  openRequest++;
  contentRequest?.abort();
  clearTimeout(contentDelay);
  paletteEl?.classList.add('hidden');
  // Release private snippets and action closures when the dialog closes.
  contentActions = [];
  contentSources = [];
  visibleActions = [];
  contentQuery = contentStatus = '';
  if (paletteEl) {
    paletteEl.querySelector('#paletteInput').value = '';
    paletteEl.querySelector('#paletteList').replaceChildren();
    paletteEl.querySelector('#paletteStatus').textContent = '';
  }
  if (restoreFocus && returnFocus?.isConnected) returnFocus.focus();
  returnFocus = null;
}

export function isPaletteOpen() {
  return !!paletteEl && !paletteEl.classList.contains('hidden');
}

let paletteInitialized = false;

export async function initPalette() {
  // FIX20-E2E: the early Ctrl+P stub in app.js and the eager import
  // can both reach initPalette; a second listener would toggle the
  // palette open-then-closed on every press.
  if (paletteInitialized) return;
  paletteInitialized = true;
  // Register the shortcut FIRST, before awaiting loadFlags() below: a
  // Ctrl+P pressed while the flags fetch was still in flight used to
  // vanish silently — no listener existed yet, so the palette never
  // opened and the app-smoke lost the Library open twice (Dec 2026).
  // The handler only calls openPalette(), which awaits loadFlags()
  // itself before showing anything, so registering early changes
  // nothing except that the press is never dropped.
  document.addEventListener('keydown', (e) => {
    // P51B112-C: IME Escape cancels composition, not the palette.
    if (e.isComposing || e.keyCode === 229) return;
    // SG-0175 (D-EXT-5): the palette openers are rebindable actions; the
    // effective binding comes from the `customShortcuts` setting.
    const effective = getEffectiveShortcuts(getSetting('customShortcuts'));
    // P51B112-C: a modal dialog / the login screen owns the
    // keyboard; opening underneath it stranded focus.
    const blocked = !isPaletteOpen() && (document.querySelector('dialog[open]')
      || !document.getElementById('authOverlay')?.classList.contains('hidden'));
    if (blocked) return;
    if (bindingMatchesEvent(effective['open-palette'], e)) {
      e.preventDefault();
      isPaletteOpen() ? closePalette() : openPalette();
    } else if (bindingMatchesEvent(effective['search-content'], e)) {
      e.preventDefault();
      openPalette({ searchContent: true });
    } else if (e.key === 'Escape' && isPaletteOpen()) {
      closePalette(true);
    }
  });
  // Add the pointer entry point only when the controller can handle it.
  const addTab = document.getElementById('tabAdd');
  if (addTab) {
    const search = document.createElement('button');
    search.id = 'workspaceSearch';
    search.className = 'tab-add';
    search.type = 'button';
    search.title = 'Search everything';
    search.setAttribute('aria-label', search.title);
    search.setAttribute('aria-haspopup', 'dialog');
    search.style.marginInlineStart = 'auto';
    search.innerHTML = '<i class="fa-solid fa-magnifying-glass" aria-hidden="true"></i><span class="tab-action-label" data-i18n="search">Search</span>';
    search.querySelector('[data-i18n]').textContent = tr('search');
    search.addEventListener('click', () => openPalette({ searchContent: true, focusOnClose: search }));
    addTab.after(search);
  }
  await loadFlags();
}
