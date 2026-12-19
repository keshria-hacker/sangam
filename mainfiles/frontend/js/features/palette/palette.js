/**
 * Command palette (Ctrl/Cmd+P) — quick actions for everything in the app.
 *
 * open chat platform patterns-style quick launcher: fuzzy-filtered list of actions covering
 * chat, skills, teams, learn, analytics, settings, and export. Feature-gated
 * actions appear only when their backend flag is on.
 */

import { apiFetch } from '../../shared/http.js';
import { getFeatures } from '../../shared/features.js';
import { downloadConversationExport } from '../../shared/downloads.js';
import { getSetting, getSettingsAccount } from '../../shared/settings_store.js';
import { bindingMatchesEvent, getEffectiveShortcuts } from '../../shared/shortcuts.js';
import { listPaletteCommands } from './contributions.js';
import { FEATURES, GROUP_LABELS } from '../tabs/features.js';
import { FEATURE_DESCRIPTIONS } from '../tabs/features_catalogue.js';
import { escapeHtml } from '../../shared/utils.js';
import { getActiveChatId } from '../../core/state.js';
import { toggleTheme } from '../settings/appearance.js';
import {
  SEARCH_MIN_LENGTH, SEARCH_MIN_LENGTH_PROMPT, searchNoResults,
} from '../../shared/search.js';
import {
  dedupeContentSearchActions, rankContentSearchActions,
} from '../../shared/search_rank.js';

let flags = {};
let paletteEl = null;
let selectedIndex = 0;
let visibleActions = [];
let contentSearch = false;
let contentRequest;
let contentDelay;
let contentActions = [];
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
  const actions = [
    { id: 'new-chat', label: 'New chat', hint: 'Ctrl+K', run: () => a.startNewChat?.() },
    { id: 'search-content', label: 'Search everything', hint: 'Ctrl+Shift+F', run: () => openPalette({ searchContent: true }) },
    { id: 'skills', label: 'Open Library', run: () => a.openSkillsTab?.() },
    { id: 'settings', label: 'Open Settings', hint: 'Ctrl+,', run: () => a.openSettings?.() },
    {
      id: 'models', label: 'Switch model', hint: 'Ctrl+M',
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
    { id: 'theme', label: 'Toggle theme', hint: 'Ctrl+Shift+T', run: () => toggleTheme() },
    { id: 'websearch', label: 'Toggle web search', hint: 'Alt+W', run: () => toggleWebSearch() },
    { id: 'copy', label: 'Copy last response', hint: 'Ctrl+Shift+C', run: () => copyLast() },
    { id: 'regen', label: 'Regenerate last response', hint: 'Ctrl+Shift+R', run: () => a.regenerate?.() },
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
    { id: 'shortcuts', label: 'Keyboard shortcuts', hint: 'Ctrl+/',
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
  dialog.addEventListener('close', () => dialog.remove());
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
  if (!navigator.clipboard) {
    app().showToast?.({ type: 'error', message: 'Last response could not be copied — select it and copy it manually.' });
    return;
  }
  navigator.clipboard.writeText(last.content).then(() => {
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
      <div class="palette-modes" role="group" aria-label="Search mode">
        <button type="button" class="btn-secondary btn-sm" data-palette-mode="content">Search everything</button>
        <button type="button" class="btn-secondary btn-sm" data-palette-mode="commands">All features</button>
      </div>
      <div class="palette-input-wrap">
        <i class="fa-solid fa-terminal" aria-hidden="true"></i>
        <input id="paletteInput" type="search" enterkeyhint="search" autocapitalize="none" spellcheck="false" placeholder="Search features and commands…" autocomplete="off" aria-label="Search features and commands"
          role="combobox" aria-autocomplete="list" aria-controls="paletteList" aria-expanded="false">
      </div>
      <div class="palette-list" id="paletteList" role="listbox"></div>
      <p class="palette-empty" id="paletteStatus" role="status" hidden></p>
      <button type="button" class="btn-secondary palette-retry" id="paletteRetry" hidden>Retry missing results</button>
      <div class="palette-hint"><kbd>↑↓</kbd> navigate · <kbd>↵</kbd> run · <kbd>esc</kbd> close</div>
    </div>`;
  document.body.appendChild(paletteEl);
  paletteEl.querySelectorAll('[data-palette-mode]').forEach((button) => {
    button.addEventListener('click', () => openPalette({ searchContent: button.dataset.paletteMode === 'content' }));
  });
  const input = paletteEl.querySelector('#paletteInput');
  paletteEl.querySelector('#paletteRetry').addEventListener('click', () => {
    input.focus();
    loadContentSources(contentSources.filter((source) => source.state === 'failed'));
  });
  input.addEventListener('input', () => {
    selectedIndex = 0;
    if (contentSearch) queueContentSearch(input.value);
    else renderList(input.value);
  });
  input.addEventListener('keydown', (e) => {
    if (e.key === 'ArrowDown') { e.preventDefault(); moveSelection(1); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); moveSelection(-1); }
    else if (e.key === 'Enter') { e.preventDefault(); runSelected(); }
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
  const q = query.toLowerCase();
  return action.label.toLowerCase().includes(q)
    || (action.keywords || '').toLowerCase().includes(q);
}

function renderList(query = '') {
  const list = paletteEl.querySelector('#paletteList');
  const input = paletteEl.querySelector('#paletteInput');
  const q = query.trim();
  visibleActions = contentSearch ? contentActions : buildActions().filter((a) => !q || matches(a, q));
  const status = paletteEl.querySelector('#paletteStatus');
  status.hidden = !contentSearch || !contentStatus;
  status.textContent = contentSearch ? contentStatus : '';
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
      <span>${escapeHtml(a.label)}</span>
      ${a.hint ? `<kbd>${escapeHtml(a.hint)}</kbd>` : ''}
    </button>`).join('');
  list.querySelectorAll('.palette-item').forEach((btn) => {
    btn.addEventListener('click', () => { selectedIndex = Number(btn.dataset.idx); runSelected(); });
    // Hover selection used to call renderList(), rebuilding the whole
    // list DOM on every item crossed: the hovered button was destroyed
    // mid-hover, causing flicker and wasted re-renders. Update only the
    // selected class / aria-selected in place instead; the list contents
    // themselves have not changed.
    btn.addEventListener('mousemove', () => {
      const idx = Number(btn.dataset.idx);
      if (selectedIndex !== idx) {
        selectedIndex = idx;
        list.querySelectorAll('.palette-item').forEach((b, i) => {
          b.classList.toggle('selected', i === idx);
          b.setAttribute('aria-selected', String(i === idx));
        });
        input.setAttribute('aria-activedescendant', btn.id);
      }
    });
  });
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
  const base = '<kbd>↑↓</kbd> navigate · <kbd>↵</kbd> run · <kbd>esc</kbd> close';
  const first = list.querySelector('.palette-item');
  if (!first) {
    hint.innerHTML = base;
    list.style.maxHeight = '';
    return;
  }
  const cs = getComputedStyle(list);
  // Anchor on the stylesheet max-height (stored on first run): reading
  // the computed value after this function set an inline max-height
  // would shrink the list again on every re-render.
  if (!list.dataset.p4a1BaseMaxH) list.dataset.p4a1BaseMaxH = cs.maxHeight;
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
  renderList();
  if (query.length < SEARCH_MIN_LENGTH) return;

  contentDelay = setTimeout(() => {
    const encoded = encodeURIComponent(query);
    contentSources = [
      {
        path: `/chats?q=${encoded}`,
        actions: (chats) => chats.slice(0, 8).map((chat) => ({
          id: `chat:${chat.id}`, label: chat.title, hint: 'Conversation',
          run: () => import('../sidebar/sidebar.js').then(({ openChat }) => openChat(chat.id)),
        })),
      },
      {
        path: `/artifacts?type=doc&limit=8&search_content=true&q=${encoded}`,
        actions: ({ artifacts }) => artifacts.map((document) => ({
          id: `document:${document.id}`, label: document.title, hint: 'Document',
          run: () => workspaceTabs.openArtifactWorkspace(document.id),
        })),
      },
      {
        path: `/knowledge/search?types=memory&types=document&limit=12&q=${encoded}`,
        actions: ({ results }) => results.map(({ type, id, label }) => ({
          id: `knowledge:${type}:${id}`, label, hint: type === 'memory' ? 'Saved memory' : 'Uploaded file',
          run: (source) => import('../knowledge/search_preview.js').then(({ previewKnowledgeResult }) =>
            previewKnowledgeResult(type, id, { label, returnFocus: source })),
        })),
      },
    ];
    loadContentSources(contentSources);
  }, 180);
}

function reportContentSearch() {
  const active = contentActions[selectedIndex]?.id;
  // REF-8 (M-P21): the same document/chat can arrive from two sources —
  // show it once, with one label and one click behaviour.
  // FIN-5 (M-P19): rank the merged, deduped list by the one ranking
  // (label match quality) instead of concatenating the three sources'
  // own orders — the scope hint on each row still names its source.
  contentActions = rankContentSearchActions(
    dedupeContentSearchActions(contentSources.flatMap((source) => source.results || [])), contentQuery);
  const restored = contentActions.findIndex((item) => item.id === active);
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

function moveSelection(delta) {
  if (!visibleActions.length) return;
  selectedIndex = (selectedIndex + delta + visibleActions.length) % visibleActions.length;
  renderList(paletteEl.querySelector('#paletteInput').value);
  paletteEl.querySelector('.palette-item.selected')?.scrollIntoView({ block: 'nearest' });
}

async function runSelected() {
  const action = visibleActions[selectedIndex];
  if (!action) return;
  const source = returnFocus;
  if (action.id !== 'search-content') closePalette(false);
  try {
    await action.run(source);
  } catch (err) {
    app().showToast?.({ type: 'error', title: 'Command failed', message: err?.message || String(err) });
  }
}

let workspaceTabs;

export async function openPalette({ searchContent = false, focusOnClose = document.activeElement } = {}) {
  ensurePalette();
  const request = ++openRequest;
  contentRequest?.abort();
  clearTimeout(contentDelay);
  const [, tabs] = await Promise.all([searchContent ? null : loadFlags(), import('../tabs/tabs.js')]);
  if (request !== openRequest) return;
  workspaceTabs = tabs;
  if (!isPaletteOpen()) returnFocus = focusOnClose;
  contentSearch = searchContent;
  paletteEl.querySelector('[data-palette-mode="content"]').setAttribute('aria-pressed', String(contentSearch));
  paletteEl.querySelector('[data-palette-mode="commands"]').setAttribute('aria-pressed', String(!contentSearch));
  paletteEl.classList.remove('hidden');
  selectedIndex = 0;
  const input = paletteEl.querySelector('#paletteInput');
  input.value = '';
  input.maxLength = contentSearch ? 150 : 200;
  input.placeholder = contentSearch ? 'Search everything…' : 'Search features and commands…';
  input.setAttribute('aria-label', contentSearch ? 'Search everything' : 'Search features and commands');
  if (contentSearch) queueContentSearch('');
  else renderList('');
  input.focus();
}

export function closePalette(restoreFocus = true) {
  openRequest++;
  contentRequest?.abort();
  clearTimeout(contentDelay);
  paletteEl?.classList.add('hidden');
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
    // SG-0175 (D-EXT-5): the palette openers are rebindable actions; the
    // effective binding comes from the `customShortcuts` setting.
    const effective = getEffectiveShortcuts(getSetting('customShortcuts'));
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
  // D-SB-1: the sidebar-footer "Search everything" button is gone — the
  // palette itself (Ctrl+P / Ctrl+Shift+F / the "Search everything"
  // command) is the canonical entry point, so there is no button to wire.
  await loadFlags();
  // Phase 8 B5: the topbar terminal button is removed (redundant with Ctrl+P).
  // The palette stays available via Ctrl+P / Cmd+P.
}
