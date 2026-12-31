/**
 * Sidebar module - Chat history, new chat, open/close, width resize.
 * Content law: only New chat, Search, profile inside. P23-UI-COMPACT
 * toggle: one setSidebarOpen — desktop persists, mobile drawer transient.
 */

import { initDesktopPanels } from './desktop_panels.js';
import { apiFetch } from '../../shared/http.js';
import { showToast } from '../../shared/toast.js';
import { escapeHtml, bucketFor } from '../../shared/utils.js';
import { CHAT_BUCKETS } from '../../shared/constants.js';
import { SEARCH_MIN_LENGTH, SEARCH_MIN_LENGTH_PROMPT, searchNoResults } from '../../shared/search.js';
import {
  getChats, setChats, getActiveChatId, beginChatHistoryLoad, getIsGenerating,
} from '../../core/state.js';
import { closeProfilePopup } from '../auth/auth.js';
import { focusChatWorkspace, getActiveTabId, openChatWorkspace, switchTab } from '../tabs/tabs.js';
import {
  popOverlayHistory, pushOverlayHistory, trapFocus,
} from '../../shared/focus_trap.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { getSetting, getSettingsAccount, setSetting } from '../../shared/settings_store.js';

// Dynamic imports to break circular dependency with chat.js
let _chatModule = null;
async function getChatModule() {
  if (!_chatModule) {
    _chatModule = await import('../chat/chat.js');
  }
  return _chatModule;
}

let elements = {};
let _contextMenuEl = null;
let contextMenuLifetime;
let releaseContextMenuTrap;
let historyListStatus = 'idle';
let historyListRequest;
let historyListOwner;
let historyListCursor;
let historyListEtag = null; // P49-PERF: unchanged reloads answer 304
let historySearch = { query: '', status: 'idle', chats: [] };
let historySearchRequest;
let historySearchTimer;
let archivedView = false;
let historyFilters = {};
let lastHistoryRender = null; // FIX47-D: identical-render skip
// Wide chat remembers the desktop preference. Tool tabs and laptops open on demand.
const compactLayout = window.matchMedia('(max-width: 1379px)');
const phoneLayout = window.matchMedia('(max-width: 900px)');
function visibleSidebarToggle() {
  return phoneLayout.matches ? elements.mobileSidebarToggle : elements.sidebarToggle;
}
const sidebarPreference = 'sangam-sidebar-layout';
const sidebarMin = 220;
const sidebarMax = 420;
let sidebarWidth = 280;
let sidebarOpen = true;
let overlayOpen = false;
let hoverOpen = null;
function transientSidebar() {
  return compactLayout.matches || getActiveTabId() !== 'main'
    || !!document.querySelector('#workspaceViews[data-main-split]');
}
let releaseDrawerFocus;

// P48-UI41: normalise malformed rows at every ingress so good
// chats always render (a bad row once blanked the sidebar).
function normalizeChatRows(rows) {
  if (!Array.isArray(rows)) return [];
  return rows.filter((chat) => chat && typeof chat === 'object'
    && typeof chat.id === 'string' && chat.id);
}

// Pinned chat IDs persisted in localStorage
function getPinnedIds() {
  try { return JSON.parse(localStorage.getItem('sangam-pinned-chats') || '[]'); } catch { return []; }
}
function setPinnedIds(ids) {
  localStorage.setItem('sangam-pinned-chats', JSON.stringify(ids));
}

export function initElements() {
  elements = {
    sidebar: $('#sidebar'),
    appShell: $('.app-shell'),
    sidebarToggle: $('#sidebarToggle'),
    sidebarResize: $('#sidebarResize'),
    sidebarScrim: $('#sidebarScrim'),
    mobileSidebarToggle: $('#mobileSidebarToggle'),
    // D-SB-21: mobile drawer-close button (hidden on desktop).
    drawerClose: $('#sidebarDrawerClose'),
    newChatBtn: $('#newChatBtn'),
    mobileNewChat: $('#mobileNewChat'),
    searchChats: $('#searchChats'),
    searchClear: $('#searchChatsClear'),
    historyStatus: $('#chatHistoryStatus'),
    chatHistory: $('#chatHistory'),
    // D-SB-4/5: Archived lives in Filters; Filters docks in search.
    filterButton: $('#chatHistoryFilters'),
  };
}

// Inert/expanded/label always agree with what is visible, both layouts.
function applySidebarState() {
  const mobile = phoneLayout.matches;
  const open = mobile
    ? Boolean(elements.sidebar?.classList.contains('mobile-open'))
    : hoverOpen ?? (transientSidebar() ? overlayOpen : sidebarOpen);
  elements.appShell?.classList.toggle('sidebar-closed', mobile || !open);
  elements.sidebar?.toggleAttribute('inert', !open);
  const label = open ? 'Close sidebar' : 'Open sidebar';
  elements.sidebarToggle?.setAttribute('aria-expanded', String(open));
  elements.sidebarToggle?.setAttribute('aria-label', label);
  elements.sidebarToggle?.setAttribute('title', label);
  elements.mobileSidebarToggle?.setAttribute('aria-expanded', String(mobile && open));
  // RJ-E: open drawer is modal for screen readers too (dialog +
  // inert page behind; auth overlay owns inert before sign-in).
  const drawerOpen = mobile && open;
  if (drawerOpen) {
    elements.sidebar?.setAttribute('role', 'dialog');
    elements.sidebar?.setAttribute('aria-modal', 'true');
  } else {
    elements.sidebar?.removeAttribute('role');
    elements.sidebar?.removeAttribute('aria-modal');
  }
  if (!elements.appShell?.hasAttribute('inert')) {
    for (const el of document.querySelectorAll('.main-panel, .mobile-topbar')) {
      el.toggleAttribute('inert', drawerOpen);
    }
    elements.sidebarToggle?.toggleAttribute('inert', drawerOpen);
  }
}

export function setSidebarOpen(open) {
  if (phoneLayout.matches) {
    if (open) openMobileSidebar(); else closeMobileSidebar();
    return;
  }
  hoverOpen = null;
  if (transientSidebar()) {
    overlayOpen = open;
  } else {
    sidebarOpen = open;
    saveSidebarLayout();
  }
  applySidebarState();
}

export function openMobileSidebar() {
  const sidebar = elements.sidebar;
  if (!sidebar || !phoneLayout.matches || sidebar.classList.contains('mobile-open')) return;
  sidebar.classList.add('mobile-open');
  pushOverlayHistory(closeMobileSidebar); // RL-E: Back closes it
  elements.sidebarScrim?.classList.add('show');
  applySidebarState();
  releaseDrawerFocus = trapFocus(sidebar, { focusOnOpen: false, restoreFocus: false });
  // D-SB-21: drawer-close is first focusable and takes focus on
  // open (mobile layout only, so no desktop branch).
  elements.drawerClose?.focus();
}

export function closeMobileSidebar() {
  overlayOpen = false;
  hoverOpen = null;
  popOverlayHistory(closeMobileSidebar);
  const mobile = phoneLayout.matches;
  const focusInside = mobile && elements.sidebar?.contains(document.activeElement);
  releaseDrawerFocus?.();
  releaseDrawerFocus = null;
  elements.sidebar?.classList.remove('mobile-open');
  elements.sidebarScrim?.classList.remove('show');
  // RJ-E: un-inert before focus restore (inert focus() is a no-op).
  applySidebarState();
  if (focusInside) visibleSidebarToggle()?.focus();
}

// P38-CUSTOMIZE: width/open are per-user server settings;
// change-guarded writes never loop the listener below.
function saveSidebarLayout() {
  if (getSetting('sidebarWidth') !== sidebarWidth) setSetting('sidebarWidth', sidebarWidth);
  if (getSetting('sidebarStartsOpen') !== sidebarOpen) setSetting('sidebarStartsOpen', sidebarOpen);
}

function updateSidebarWidth(width) {
  sidebarWidth = Math.min(sidebarMax, Math.max(sidebarMin, Math.round(width)));
  (elements.appShell || elements.sidebar)?.style.setProperty('--sidebar-w', `${sidebarWidth}px`);
  elements.sidebarResize?.setAttribute('aria-valuenow', String(sidebarWidth));
}

function initSidebarLayout() {
  // Adopt the old device value once (only at defaults), then drop it.
  const width = getSetting('sidebarWidth');
  const startsOpen = getSetting('sidebarStartsOpen');
  if (Number.isFinite(width)) updateSidebarWidth(width);
  if (typeof startsOpen === 'boolean') sidebarOpen = startsOpen;
  try {
    const preference = JSON.parse(localStorage.getItem(sidebarPreference));
    if (preference && width === 280 && startsOpen === true) {
      if (Number.isFinite(preference.width)) updateSidebarWidth(preference.width);
      if (typeof preference.open === 'boolean') sidebarOpen = preference.open;
      saveSidebarLayout();
    }
    if (preference) localStorage.removeItem(sidebarPreference);
  } catch { /* Use the settings/default layout when the old value cannot be read. */ }
  applySidebarState();
  // Settings-page edits apply live (drag/keyboard writes echo back with
  // the same value and no-op here).
  document.addEventListener('sangam:settings-changed', (e) => {
    const key = e.detail?.key;
    if (key === 'sidebarWidth' || key === '*') {
      const next = getSetting('sidebarWidth');
      if (Number.isFinite(next) && next !== sidebarWidth) updateSidebarWidth(next);
    }
    if (key === 'sidebarStartsOpen' || key === '*') {
      const next = getSetting('sidebarStartsOpen');
      if (typeof next === 'boolean' && next !== sidebarOpen) {
        hoverOpen = null;
        sidebarOpen = next;
        applySidebarState();
      }
    }
  });
  function onSidebarBreakpoint() {
    // P51B117-C: close the profile popup first (it floats outside
    // the sidebar across the breakpoint); focus lands truthfully.
    closeProfilePopup();
    const before = document.activeElement;
    const focusInside = elements.sidebar?.contains(before);
    closeMobileSidebar();
    // RJ-E/RV-E: land on the toggle this layout shows.
    const active = document.activeElement;
    const lost = !active || active === document.body
      || active.closest?.('[inert]')
      || (active.offsetParent === null
        && getComputedStyle(active).position !== 'fixed');
    if ((focusInside && elements.sidebar?.hasAttribute('inert'))
      || (before && before !== document.body && lost)) {
      visibleSidebarToggle()?.focus();
    }
  }
  compactLayout.addEventListener('change', onSidebarBreakpoint);
  phoneLayout.addEventListener('change', onSidebarBreakpoint);

  const handle = elements.sidebarResize;
  if (!handle || !elements.sidebar) return;
  let resize;
  // P38: capture can release instantly; move/up also listen on document.
  function onDragMove(event) {
    if (resize?.pointer === event.pointerId) {
      // P51B10-C: in RTL the sidebar sits on the right and its inner
      // edge moves left to widen, so the drag delta flips sign.
      const sign = document.documentElement.dir === 'rtl' ? -1 : 1;
      updateSidebarWidth(resize.width + sign * (event.clientX - resize.x));
    }
  }
  function finishResize(event) {
    if (resize?.pointer !== event.pointerId) return;
    resize = undefined;
    document.removeEventListener('pointermove', onDragMove);
    document.removeEventListener('pointerup', finishResize);
    document.removeEventListener('pointercancel', finishResize);
    elements.sidebar.classList.remove('is-resizing');
    saveSidebarLayout();
  }
  handle.addEventListener('pointerdown', (event) => {
    if (!event.isPrimary || event.button !== 0) return;
    event.preventDefault();
    handle.focus();
    resize = { pointer: event.pointerId, x: event.clientX, width: sidebarWidth };
    try { handle.setPointerCapture(event.pointerId); } catch { /* document listeners below carry the drag */ }
    document.addEventListener('pointermove', onDragMove);
    document.addEventListener('pointerup', finishResize);
    document.addEventListener('pointercancel', finishResize);
    elements.sidebar.classList.add('is-resizing');
  });
  // No lostpointercapture finish: document pointerup/cancel ends the
  // drag even when capture is dropped mid-drag.
  handle.addEventListener('keydown', (event) => {
    // FIX40-C: Enter resets to the default width (double-click twin below).
    const step = document.documentElement.dir === 'rtl' ? -12 : 12;
    const widths = { ArrowLeft: sidebarWidth - step, ArrowRight: sidebarWidth + step, Home: sidebarMin, End: sidebarMax, Enter: 280 };
    if (!Object.hasOwn(widths, event.key)) return;
    event.preventDefault();
    updateSidebarWidth(widths[event.key]);
    saveSidebarLayout();
  });
  handle.addEventListener('dblclick', () => {
    updateSidebarWidth(280);
    saveSidebarLayout();
  });
}

let historyRetried = false;
export async function loadChatList() {
  historyListRequest?.abort();
  const controller = new AbortController();
  historyListRequest = controller;
  const accountSignal = getSettingsAccount()?.signal;
  if (accountSignal !== historyListOwner) {
    historyListOwner = accountSignal;
    accountSignal?.addEventListener('abort', () => {
      clearTimeout(historySearchTimer);
      historyListStatus = 'idle';
      historyListCursor = null;
      historySearch = { query: '', status: 'idle', chats: [] };
      // P51B111-C: the old account's search words, filters and
      // archived view do not carry into the next account.
      archivedView = false;
      historyFilters = {};
      if (elements.searchChats) elements.searchChats.value = '';
      syncSearchClear();
      historyListEtag = null;
      setChats([]);
      elements.chatHistory?.replaceChildren();
    }, { once: true });
  }
  const signal = accountSignal ? AbortSignal.any([controller.signal, accountSignal]) : controller.signal;
  historyListStatus = 'loading';
  if (!getChats().length || elements.chatHistory?.querySelector('.history-read-status, .history-page-actions')) {
    renderChatHistory(elements.searchChats?.value || '');
  }
  try {
    const res = await apiFetch('/chats', {
      signal,
      headers: historyListEtag ? { 'X-Sangam-If-None-Match': historyListEtag } : {},
    });
    if (res.status === 304) {
      // P49-PERF: list unchanged — keep the render, refresh cursor.
      if (signal.aborted) return;
      historyListStatus = 'ready';
      historyRetried = false;
      historyListCursor = res.headers.get('X-Sangam-History-Cursor');
      renderChatHistory(elements.searchChats?.value || '');
      if (elements.searchChats?.value.trim() || archivedView || Object.keys(historyFilters).length) searchHistory();
      return;
    }
    historyListEtag = res.headers.get('ETag');
    const chats = await res.json();
    if (!Array.isArray(chats)) throw new Error('Invalid chat list response');
    if (signal.aborted) return;
    historyListStatus = 'ready';
    historyRetried = false;
    historyListCursor = res.headers.get('X-Sangam-History-Cursor');
    setChats(normalizeChatRows(chats));
    renderChatHistory(elements.searchChats?.value || '');
    if (elements.searchChats?.value.trim() || archivedView || Object.keys(historyFilters).length) searchHistory();
  } catch {
    if (signal.aborted) return;
    // P39-CHATFIX: one quiet retry (cold backend may refuse first).
    if (!historyRetried) {
      historyRetried = true;
      setTimeout(() => { if (!signal.aborted) void loadChatList(); }, 1500);
      return;
    }
    historyListStatus = 'error';
    renderChatHistory(elements.searchChats?.value || '');
  }
}

function togglePin(chatId) {
  const pinned = getPinnedIds();
  const idx = pinned.indexOf(chatId);
  if (idx > -1) pinned.splice(idx, 1);
  else pinned.push(chatId);
  setPinnedIds(pinned);
  renderChatHistory(elements.searchChats?.value || '');
}

async function renameChat(chatId, newTitle, previousTitle) {
  const t = newTitle.trim();
  if (!t || t.length > 200) return;
  try {
    const response = await apiFetch('/chats/' + chatId, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ title: t }),
    });
    const { title } = await response.json();
    const withTitle = (chat) => chat.id === chatId ? { ...chat, title } : chat;
    setChats(getChats().map(withTitle));
    historySearch.chats = historySearch.chats.map(withTitle);
    await loadChatList();
    showToast({ type: 'success', message: 'Chat renamed.' });
  } catch (err) {
    // RY-G: a failed save puts the old name back (only if the row
    // still shows this attempt's name; a newer rename wins).
    const span = elements.chatHistory?.querySelector(
      `[data-chat-id="${CSS.escape(chatId)}"] .chat-item-title`);
    if (span && span.textContent === t && previousTitle) {
      span.textContent = previousTitle;
    }
    showToast({ type: 'error', title: 'Rename failed', message: err.message });
  }
}

async function archiveChat(chatId, archived, keyboard = false) {
  // P51B81-A: archive mid-reply hid the chat being written to.
  if (archived && getIsGenerating() && chatId === getActiveChatId()) {
    showToast({ type: 'info', title: 'Wait for this reply to finish',
      message: 'Press Stop first, then archive this chat.' });
    return;
  }
  try {
    await apiFetch(`/chats/${encodeURIComponent(chatId)}/archive`, {
      method: 'PUT', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ archived }),
    });
    historySearchRequest?.abort();
    // P51B124-C: remember the row's place; Archive/Restore focus
    // must land beside it, not on <body>.
    const rowIndex = [...elements.chatHistory.querySelectorAll('.chat-item')]
      .findIndex((row) => row.dataset.chatId === chatId);
    if (archived) setChats(getChats().filter((chat) => chat.id !== chatId));
    historySearch.chats = historySearch.chats.filter((chat) => chat.id !== chatId);
    renderChatHistory(elements.searchChats?.value || '');
    showToast({ type: 'success', title: archived ? 'Conversation archived' : 'Conversation restored' });
    // P51B81-A: archived open chat stayed open but invisible.
    if (archived && getActiveChatId() === chatId) {
      await callChatModule('startNewChat', { resetSidebar: false });
    }
    await loadChatList();
    if (keyboard && document.activeElement === document.body) {
      const rows = [...elements.chatHistory.querySelectorAll('.chat-item')];
      const next = rows[Math.min(Math.max(rowIndex, 0), rows.length - 1)];
      (next?.querySelector('.chat-item-menu-btn') || elements.searchChats)
        ?.focus({ preventScroll: true });
    }
  } catch (error) {
    showToast({ type: 'error', title: 'Could not update the archive', message: error.message });
  }
}

// Native close events run after focus is restored. Leave any newer menu alone.
function restoreDialogFocus(trigger) {
  if (document.activeElement === document.body && trigger?.isConnected) trigger.focus();
}

function openGroupDialog(chatId, trigger) {
  const chat = [...historySearch.chats, ...getChats()].find((entry) => entry.id === chatId);
  if (!chat) return;
  const dialog = document.createElement('dialog');
  dialog.className = 'file-preview-dialog';
  dialog.setAttribute('aria-labelledby', 'chatGroupTitle');
  dialog.innerHTML = `
    <h2 id="chatGroupTitle">Conversation group</h2>
    <form>
      <label>Group name <input class="provider-key-input" maxlength="80" autofocus></label>
      <p class="settings-hint">Leave blank to remove the conversation from its group.</p>
      <p role="status"></p>
      <button type="button" data-cancel class="btn-secondary">Cancel</button>
      <button type="submit" class="btn-primary">Save group</button>
    </form>`;
  const input = dialog.querySelector('input');
  const submit = dialog.querySelector('[type="submit"]');
  const cancel = dialog.querySelector('[data-cancel]');
  input.value = chat.group_name || '';
  cancel.addEventListener('click', () => dialog.close());
  dialog.addEventListener('cancel', (event) => { if (submit.disabled) event.preventDefault(); });
  dialog.addEventListener('close', () => { dialog.remove(); restoreDialogFocus(trigger); });
  dialog.querySelector('form').addEventListener('submit', async (event) => {
    event.preventDefault();
    if (submit.disabled) return;
    submit.disabled = cancel.disabled = input.disabled = true;
    try {
      const { group_name } = await (await apiFetch(`/chats/${encodeURIComponent(chatId)}`, {
        method: 'PATCH', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ group_name: input.value }),
      })).json();
      const withGroup = (entry) => entry.id === chatId ? { ...entry, group_name } : entry;
      setChats(getChats().map(withGroup));
      historySearch.chats = historySearch.chats.map(withGroup);
      renderChatHistory(elements.searchChats?.value || '');
      dialog.close();
      elements.chatHistory.querySelector(`[data-chat-id="${CSS.escape(chatId)}"] .chat-item-menu-btn`)?.focus();
      if (elements.searchChats?.value.trim() || archivedView || Object.keys(historyFilters).length) searchHistory();
    } catch (error) {
      dialog.querySelector('[role="status"]').textContent = error.message;
    } finally {
      submit.disabled = cancel.disabled = input.disabled = false;
    }
  });
  document.body.appendChild(dialog);
  dialog.showModal();
}

function showContextMenu(chatId, x, y, trigger) {
  closeContextMenu();
  if (!_contextMenuEl) {
    _contextMenuEl = document.createElement('div');
    _contextMenuEl.className = 'chat-context-menu';
    _contextMenuEl.setAttribute('role', 'group');
    _contextMenuEl.setAttribute('aria-label', 'Conversation actions');
    document.body.appendChild(_contextMenuEl);
  }
  const chatTitle = [...historySearch.chats, ...getChats()]
    .find((entry) => entry.id === chatId)?.title || 'this chat';
  _contextMenuEl.setAttribute('aria-label', `Actions for chat: ${chatTitle}`);
  const isPinned = getPinnedIds().includes(chatId);
  const archive = !archivedView;
  _contextMenuEl.innerHTML = [
    '<button data-action="open-tab"><i class="fa-solid fa-up-right-from-square" aria-hidden="true"></i> Open in new Chat tab</button>',
    `<button data-action="rename" aria-label="Rename chat: ${escapeHtml(chatTitle)}"><i class="fa-solid fa-pen" aria-hidden="true"></i> Rename</button>`,
    '<button data-action="group"><i class="fa-solid fa-folder" aria-hidden="true"></i> Move to group</button>',
    '<button data-action="share"><i class="fa-solid fa-share-from-square" aria-hidden="true"></i> Share or export</button>',
    `<button data-action="archive"><i class="fa-solid fa-box-archive" aria-hidden="true"></i> ${archive ? 'Archive' : 'Restore from archive'}</button>`,
    '<button data-action="pin"><i class="fa-solid fa-thumbtack" aria-hidden="true"></i> ' + (isPinned ? 'Unpin' : 'Pin') + '</button>',
    '<div class="ctx-menu-divider"></div>',
    `<button data-action="delete" class="ctx-menu-danger" aria-label="Delete chat: ${escapeHtml(chatTitle)}"><i class="fa-solid fa-trash" aria-hidden="true"></i> Delete</button>`
  ].join('');
  _contextMenuEl.classList.add('show');
  // FIX13-UITABS: align menu right edge to trigger's, real width.
  _contextMenuEl.style.left = Math.max(8, Math.min(x - _contextMenuEl.offsetWidth, window.innerWidth - _contextMenuEl.offsetWidth - 8)) + 'px';
  _contextMenuEl.style.top = Math.max(8, Math.min(y, window.innerHeight - _contextMenuEl.offsetHeight - 8)) + 'px';
  const buttons = [..._contextMenuEl.querySelectorAll('button')];
  // P51B100-C: trap stack keeps Tab cycling inside the menu.
  releaseContextMenuTrap = trapFocus(_contextMenuEl,
    { focusOnOpen: false, restoreFocus: false });
  pushOverlayHistory(closeContextMenu);
  buttons[0]?.focus({ preventScroll: true });
  _contextMenuEl.onkeydown = (event) => {
    if (event.key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      closeContextMenu();
      trigger?.focus({ preventScroll: true });
      return;
    }
    const index = buttons.indexOf(document.activeElement);
    if (index < 0) return;
    let next;
    if (event.key === 'ArrowDown') next = (index + 1) % buttons.length;
    else if (event.key === 'ArrowUp') next = (index - 1 + buttons.length) % buttons.length;
    else if (event.key === 'Home') next = 0;
    else if (event.key === 'End') next = buttons.length - 1;
    else return;
    event.preventDefault();
    buttons[next].focus();
  };

  _contextMenuEl.querySelectorAll('button').forEach(function(btn) {
    btn.addEventListener('click', function(e) {
      e.stopPropagation();
      var action = btn.dataset.action;
      closeContextMenu();
      if (action === 'open-tab') {
        // P51B82-A: a second tab on the streaming chat hid the
        // in-flight turn behind an idle duplicate composer.
        if (getIsGenerating() && chatId === getActiveChatId()) {
          showToast({ type: 'info', title: 'Wait for this reply to finish',
            message: 'Press Stop first, then open this chat in a new tab.' });
          trigger?.focus({ preventScroll: true });
          return;
        }
        const tabId = openChatWorkspace(undefined, chatId);
        if (tabId) document.getElementById(`tab-${tabId}`)?.focus();
      } else if (action === 'rename') startInlineRename(chatId);
      else if (action === 'group') openGroupDialog(chatId, trigger);
      else if (action === 'share') {
        // P26-PERF: share dialog module loads on first Share click.
        import('./chat_sharing.js')
          .then((m) => m.openShareDialog(chatId, trigger))
          .catch(() => showToast({ type: 'warning', title: 'Some parts of Sangam could not load', message: 'Reload Sangam; if it keeps happening, the app files may be out of date.' }));
      }
      else if (action === 'archive') {
        archiveChat(chatId, archive, btn.matches(':focus-visible'));
      }
      else if (action === 'pin') {
        togglePin(chatId);
        // P51B100-C: land focus back on the chat's menu button.
        elements.chatHistory.querySelector(
          `[data-chat-id="${CSS.escape(chatId)}"] .chat-item-menu-btn`)?.focus();
      }
      else if (action === 'delete') deleteChat(chatId);
    });
  });

  contextMenuLifetime = new AbortController();
  const { signal } = contextMenuLifetime;
  document.addEventListener('pointerdown', (event) => {
    if (!_contextMenuEl.contains(event.target) && !trigger?.contains(event.target)) closeContextMenu();
  }, { signal });
  _contextMenuEl.addEventListener('focusout', (event) => {
    if (event.relatedTarget && !_contextMenuEl.contains(event.relatedTarget)) closeContextMenu();
  }, { signal });
}

function closeContextMenu() {
  popOverlayHistory(closeContextMenu);
  releaseContextMenuTrap?.();
  releaseContextMenuTrap = undefined;
  contextMenuLifetime?.abort();
  contextMenuLifetime = undefined;
  if (_contextMenuEl) _contextMenuEl.classList.remove('show');
}

function startInlineRename(chatId) {
  var item = elements.chatHistory.querySelector('[data-chat-id="' + chatId + '"]');
  if (!item) return;
  var span = item.querySelector('.chat-item-title');
  var currentTitle = span ? span.textContent : '';
  var input = document.createElement('input');
  input.type = 'text';
  input.className = 'chat-rename-input';
  // FIX33-A: the rename box had no accessible name.
  input.setAttribute('aria-label', 'Rename chat: ' + currentTitle.trim());
  input.value = currentTitle;
  input.maxLength = 200;
  if (span) span.replaceWith(input);
  input.focus();
  input.select();

  // P48-UI41: finishing is once-only (blur after Enter/Escape).
  let renameFinished = false;
  // RY-A: Back is the rename's Cancel, never the drawer's.
  let renameAsking = false;
  const renameBack = async () => {
    if (renameFinished) return;
    if (input.value.trim() === currentTitle.trim()) { finish(false); return; }
    renameAsking = true;
    const approved = await showConfirmDialog({
      title: 'Discard the new chat name?',
      message: 'The name you typed has not been saved.',
      confirmLabel: 'Discard my words',
    });
    renameAsking = false;
    if (renameFinished) return;
    if (approved) { finish(false); return; }
    pushOverlayHistory(renameBack);
    input.focus({ preventScroll: true });
    input.select();
  };
  pushOverlayHistory(renameBack);
  function finish(save) {
    if (renameFinished) return;
    renameFinished = true;
    popOverlayHistory(renameBack);
    var val = input.value.trim();
    // P51B111-C: clearing the name silently restored the old one.
    if (save && !val && currentTitle) {
      showToast({ type: 'info', title: 'Chat name cannot be empty',
        message: 'The old name is kept.' });
    }
    if (save && val && val !== currentTitle) {
      renameChat(chatId, val, currentTitle);
    }
    var restoredSpan = document.createElement('span');
    restoredSpan.className = 'chat-item-title';
    restoredSpan.textContent = save && val ? val : currentTitle;
    // FIX33-A: Enter/Escape returns focus to the chat row; a blur
    // finish keeps the focus the user just chose.
    var hadFocus = document.activeElement === input;
    input.replaceWith(restoredSpan);
    if (hadFocus) item.focus({ preventScroll: true });
  }

  input.addEventListener('keydown', function(e) {
    // P51B81-A: IME Enter/Escape must not finish the rename.
    if (e.isComposing || e.keyCode === 229) return;
    if (e.key === 'Enter') { e.preventDefault(); finish(true); }
    if (e.key === 'Escape') { e.preventDefault(); finish(false); }
  });
  input.addEventListener('blur', function() {
    if (!renameAsking) finish(true);
  });
}

function appendHistoryStatus(container, message, retry) {
  const region = document.createElement('div');
  region.className = 'no-results history-read-status';
  const status = document.createElement('p');
  status.setAttribute('role', 'status');
  status.textContent = message;
  region.append(status);
  if (retry) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'btn-secondary';
    button.textContent = 'Retry chat history';
    button.addEventListener('click', () => {
      elements.searchChats?.focus();
      retry();
    });
    region.append(button);
  }
  container.append(region);
}

function appendHistoryPageControl(container, filtered, cursor) {
  const controls = document.createElement('div');
  controls.className = 'history-page-actions';
  const status = document.createElement('p');
  status.setAttribute('role', 'status');
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'btn-secondary';
  button.textContent = 'Load older conversations';
  controls.append(status, button);
  container.append(controls);

  button.addEventListener('click', async () => {
    if (button.getAttribute('aria-disabled') === 'true') return;
    const request = filtered ? historySearchRequest : historyListRequest;
    const account = getSettingsAccount()?.signal;
    const signal = account ? AbortSignal.any([request.signal, account]) : request.signal;
    const params = new URLSearchParams(filtered ? historySearch.key : '');
    params.set('before', cursor);
    button.setAttribute('aria-disabled', 'true');
    status.textContent = 'Loading older conversations…';
    try {
      const response = await apiFetch(`/chats?${params}`, { signal });
      const older = await response.json();
      if (signal.aborted || !button.isConnected) return;
      const focused = document.activeElement === button;
      const current = filtered ? historySearch.chats : getChats();
      const ids = new Set(current.map((chat) => chat.id));
      const added = normalizeChatRows(older).filter((chat) => !ids.has(chat.id));
      const next = response.headers.get('X-Sangam-History-Cursor');
      if (filtered) {
        historySearch.chats = [...current, ...added];
        historySearch.cursor = next === cursor ? null : next;
      } else {
        historyListCursor = next === cursor ? null : next;
        setChats([...current, ...added]);
      }
      renderChatHistory(elements.searchChats?.value || '');
      if (focused) {
        const first = added[0] && container.querySelector(`[data-chat-id="${CSS.escape(added[0].id)}"]`);
        (first || container.querySelector('.history-page-actions button') || elements.searchChats)?.focus();
      }
    } catch {
      if (signal.aborted || !button.isConnected) return;
      status.textContent = 'Could not load older conversations.';
      button.textContent = 'Retry loading older conversations';
    } finally {
      button.removeAttribute('aria-disabled');
    }
  });
}

export function renderChatHistory(filter) {
  if (filter === undefined) filter = '';
  const q = filter.trim();
  const useSearchResults = Boolean(q || archivedView || Object.keys(historyFilters).length);
  var container = elements.chatHistory;
  if (!container) return;

  const matchingSearch = historySearch.query === q && historySearch.archived === archivedView
    && !historySearch.accountSignal?.aborted;
  // P51B111-C: a 1-character query said "Searching…" until the
  // debounce settled it into the minimum-length prompt; and each
  // new query blanked the previous results while it loaded. The
  // prompt is immediate now, and previous results stay under the
  // Searching note until the new ones land.
  const shortQuery = Boolean(q && q.length < SEARCH_MIN_LENGTH);
  const status = shortQuery ? 'short'
    : useSearchResults ? (matchingSearch ? historySearch.status : 'loading') : historyListStatus;
  const allChats = shortQuery ? []
    : useSearchResults
      ? (historySearch.accountSignal?.aborted ? [] : historySearch.chats)
      : getChats();
  syncSearchClear();
  // P51B111-C: results, no-results and the archived view are
  // announced — the visual list alone told screen readers nothing.
  if (elements.historyStatus && status !== 'loading' && status !== 'error') {
    let announcement = '';
    if (status === 'short') announcement = SEARCH_MIN_LENGTH_PROMPT;
    else if (useSearchResults && status === 'ready') {
      announcement = allChats.length
        ? `${allChats.length} conversation${allChats.length === 1 ? '' : 's'} shown${archivedView ? ' in archived chats' : ''}.`
        : q ? searchNoResults(q)
        : Object.keys(historyFilters).length ? 'No conversations match the filters.'
        : 'No archived chats.';
    }
    if (elements.historyStatus.textContent !== announcement) {
      elements.historyStatus.textContent = announcement;
    }
  }
  // FIX47-D: callers re-render on every turn end / title update /
  // list reload; rebuilding hundreds of rows (and their listeners)
  // for an identical list churned DOM and focus. Fingerprint
  // every input the rows depend on — query, filters, status,
  // active chat, pins, cursor, day bucket, row fields — and skip
  // the rebuild when nothing shown would change. Focus and any
  // inline rename in progress survive untouched.
  const fingerprint = JSON.stringify([
    q, archivedView, historyFilters, status, historyListStatus,
    getActiveChatId(), getPinnedIds(),
    useSearchResults ? historySearch.cursor : historyListCursor,
    new Date().toDateString(),
    allChats.map((c) => [c.id, c.title, c.summary, c.match_snippet,
      c.group_name, c.updated_at]),
  ]);
  if (lastHistoryRender?.container === container
      && lastHistoryRender.fingerprint === fingerprint
      && container.childNodes.length) {
    syncFilterButton();
    return;
  }
  lastHistoryRender = { container, fingerprint };
  const focused = document.activeElement;
  const focusedChat = container.contains(focused) && focused.closest('[data-chat-id]');
  container.innerHTML = '';
  // P51B111-C: the archived view had no visible sign once the
  // Filters dialog closed — normal chats simply vanished.
  if (archivedView) {
    const archivedLabel = document.createElement('div');
    archivedLabel.className = 'chat-history-label';
    archivedLabel.textContent = 'Archived chats';
    container.appendChild(archivedLabel);
  }
  if (status === 'error') {
    appendHistoryStatus(container, 'Your chat history could not load. Your chats are safe on this computer.', useSearchResults ? searchHistory : loadChatList);
  } else if (status === 'loading') {
    appendHistoryStatus(container, useSearchResults ? 'Searching chat history…' : 'Loading chat history…');
  }
  if (!allChats.length && (status === 'error' || status === 'loading')) return;
  var pinnedIds = getPinnedIds();
  var pinnedChats = allChats.filter(function(c) { return pinnedIds.indexOf(c.id) > -1; });
  var unpinnedChats = allChats.filter(function(c) { return pinnedIds.indexOf(c.id) === -1; });
  const groups = new Map();
  for (const chat of unpinnedChats) {
    if (!chat.group_name) continue;
    if (!groups.has(chat.group_name)) groups.set(chat.group_name, []);
    groups.get(chat.group_name).push(chat);
  }

  if (pinnedChats.length) {
    var pinLabel = document.createElement('div');
    pinLabel.className = 'chat-history-label';
    pinLabel.innerHTML = '<i class="fa-solid fa-thumbtack" aria-hidden="true"></i> Pinned';
    container.appendChild(pinLabel);
    pinnedChats.forEach(function(chat) { container.appendChild(buildChatItem(chat, true)); });
  }

  for (const [group, chats] of [...groups].sort(([left], [right]) => left.localeCompare(right))) {
    const label = document.createElement('div');
    label.className = 'chat-history-label chat-group-label';
    const groupName = document.createElement('span');
    groupName.textContent = group;
    const exportBtn = document.createElement('button');
    exportBtn.type = 'button';
    exportBtn.className = 'chat-group-export-btn';
    exportBtn.dataset.testId = 'folder-export-btn';
    exportBtn.title = `Export every chat in “${group}” as a zip`;
    exportBtn.setAttribute('aria-label', `Export folder ${group}`);
    exportBtn.innerHTML = '<i class="fa-solid fa-download" aria-hidden="true"></i>';
    exportBtn.addEventListener('click', async () => {
      try {
        const { downloadFolderExport } = await import('../../shared/downloads.js');
        await downloadFolderExport(group, { signal: getSettingsAccount()?.signal });
        showToast({ type: 'success', title: 'Folder exported' });
      } catch (error) {
        showToast({ type: 'error', title: 'Export failed', message: error.message });
      }
    });
    label.append(groupName, exportBtn);
    container.appendChild(label);
    for (const chat of chats) container.appendChild(buildChatItem(chat, false));
  }
  var shownAny = groups.size > 0;
  var buckets = CHAT_BUCKETS;
  buckets.forEach(function(bucket) {
    var items = unpinnedChats.filter(function(c) {
      return !c.group_name && bucketFor(c.updated_at) === bucket;
    });
    if (!items.length) return;
    shownAny = true;
    var label = document.createElement('div');
    label.className = 'chat-history-label';
    label.textContent = bucket;
    container.appendChild(label);
    items.forEach(function(chat) { container.appendChild(buildChatItem(chat, false)); });
  });

  if (!shownAny && !pinnedChats.length) {
    var empty = document.createElement('div');
    empty.className = 'no-results';
    // REF-8: one minimum-length prompt and one empty-state wording across
    // the overlapping searches. (Sidebar box already says "Search chats…".)
    // D-SB-7: "Start one below" was factually wrong (New chat is above),
    // so the empty state was reworded. D-SB-16: the inline "Start a new
    // chat" button is gone too — it duplicates the New chat button one
    // screen above; the empty state is plain text now.
    let showStartsHint = false;
    if (status === 'short') {
      empty.textContent = SEARCH_MIN_LENGTH_PROMPT;
    } else if (q) {
      empty.textContent = searchNoResults(q);
    } else if (Object.keys(historyFilters).length) {
      empty.textContent = 'No conversations match the filters.';
    } else if (archivedView) {
      empty.textContent = 'No archived chats.';
    } else {
      empty.textContent = 'No conversations yet.';
      showStartsHint = true;
    }
    container.appendChild(empty);
    if (showStartsHint) {
      // D-POL-19 (R-57): a compact getting-started hint, fresh accounts
      // only — it renders in the empty branch, so it disappears the
      // moment the first chat exists. One line + one link, no new chrome.
      const hint = document.createElement('p');
      hint.className = 'sidebar-empty-hint';
      hint.textContent = 'New here? ';
      const link = document.createElement('button');
      link.type = 'button';
      link.className = 'sidebar-empty-hint-link';
      link.textContent = 'See suggested starts in Overview';
      link.addEventListener('click', () => {
        import('../tabs/tabs.js').then((m) => m.showTool('home')).catch(() => {});
      });
      hint.appendChild(link);
      hint.appendChild(document.createTextNode('.'));
      container.appendChild(hint);
    }
  }
  const cursor = useSearchResults ? historySearch.cursor : historyListCursor;
  if (status === 'ready' && cursor) appendHistoryPageControl(container, useSearchResults, cursor);
  syncHistoryTabStops(container, focusedChat ? focusedChat.dataset.chatId : undefined);
  if (focusedChat && (focused === focusedChat || focused.matches('.chat-item-menu-btn'))) {
    const replacement = container.querySelector(`[data-chat-id="${CSS.escape(focusedChat.dataset.chatId)}"]`);
    const button = focused === focusedChat ? replacement : replacement?.querySelector('.chat-item-menu-btn');
    button?.focus({ preventScroll: true });
  }
  syncFilterButton();
}

// FIN-5 (M-P43): the power-user filters mean nothing on a zero-chat
// account — gate the button while the unfiltered history is known-empty,
// and re-enable it the moment a chat appears. The button stays enabled
// while loading, on error, while searching, in the archived view, or while
// filters are applied (so they can always be cleared).
// D-SB-5: the button is now the funnel icon docked in the search field,
// so the (n) count rides in its badge + aria-label (accessible name
// "Filters" / "Filters (n)") instead of its text content.
function syncFilterButton() {
  const button = elements.filterButton;
  if (!button) return;
  // P51B111-C: archived is part of the count, and the button is
  // never disabled while archived/filters are on — with every chat
  // archived the normal list is empty, and disabling Filters there
  // trapped the user in the archived view with no way back.
  const knownEmpty = historyListStatus === 'ready' && !getChats().length
    && !Object.keys(historyFilters).length && !archivedView;
  button.disabled = knownEmpty;
  button.title = knownEmpty ? 'No conversations to filter yet'
    : archivedView ? 'Showing archived chats — filter chat history'
    : 'Filter chat history';
  const count = Object.keys(historyFilters).length + (archivedView ? 1 : 0);
  // FIX8-UIUX: disabled reason goes in the name (title unreachable).
  button.setAttribute('aria-label', knownEmpty
    ? 'Filters (no conversations to filter yet)'
    : count ? `Filters (${count})` : 'Filters');
  const badge = button.querySelector('.sidebar-search-filter-count');
  if (badge) {
    badge.hidden = !count;
    badge.textContent = String(count);
  }
  button.classList.toggle('has-filters', Boolean(count));
}

// P51B111-C: one clear path for Escape, the clear button and
// opening a chat from search. Clearing the words while filters or
// the archived view stay on must re-run the search — the old
// Escape path only re-rendered, stranding "Searching chat
// history…" forever with nothing scheduled to finish it.
function syncSearchClear() {
  elements.searchClear?.classList.toggle(
    'hidden', !elements.searchChats?.value);
}

function clearSearchQuery() {
  if (elements.searchChats) elements.searchChats.value = '';
  syncSearchClear();
  clearTimeout(historySearchTimer);
  historySearchRequest?.abort();
  historySearch = { query: '', status: 'idle', chats: [] };
  if (archivedView || Object.keys(historyFilters).length) searchHistory();
  else renderChatHistory('');
}

// P51B111-C: New chat starts fresh — the sidebar returns to the
// full list instead of staying on the old search/filter/archived
// view with the new chat nowhere in it. P51B112-C: exported for
// chat.js central reset (Ctrl+K/palette/Home, not only buttons).
export function resetHistoryView() {
  archivedView = false;
  historyFilters = {};
  clearSearchQuery();
}

async function searchHistory() {
  clearTimeout(historySearchTimer);
  historySearchRequest?.abort();
  const input = elements.searchChats;
  const query = input?.value.trim() || '';
  const archived = archivedView;
  if (!query && !archived && !Object.keys(historyFilters).length) {
    historySearch = { query: '', status: 'idle', chats: [] };
    renderChatHistory('');
    return;
  }
  const controller = new AbortController();
  historySearchRequest = controller;
  const accountSignal = getSettingsAccount()?.signal;
  const signal = accountSignal ? AbortSignal.any([controller.signal, accountSignal]) : controller.signal;
  // REF-8: one minimum-length rule across the overlapping searches — a
  // 1-character query shows the shared prompt instead of hitting /chats.
  // (An empty query with filters/archived set still searches, as before.)
  if (query && query.length < SEARCH_MIN_LENGTH) {
    historySearch = { query, archived, key: '', accountSignal, status: 'short', chats: [] };
    renderChatHistory(query);
    return;
  }
  const params = new URLSearchParams({ q: query, archived: String(archived), ...historyFilters });
  const key = params.toString();
  // P51B111-C: previous results stay visible while loading, but
  // never across the archived boundary or an account switch.
  const previous = historySearch.archived === archived
    && historySearch.accountSignal === accountSignal
    ? historySearch.chats : [];
  historySearch = { query, archived, key, accountSignal, status: 'loading', chats: previous };
  renderChatHistory(query);
  try {
    const response = await apiFetch(`/chats?${params}`, { signal });
    const chats = await response.json();
    if (signal.aborted || (input?.value.trim() || '') !== query || archived !== archivedView) return;
    const cursor = response.headers.get('X-Sangam-History-Cursor');
    historySearch = { query, archived, key, accountSignal, status: 'ready', chats: normalizeChatRows(chats), cursor };
  } catch {
    if (signal.aborted || (input?.value.trim() || '') !== query || archived !== archivedView) return;
    historySearch.status = 'error';
  }
  renderChatHistory(query);
}

function openHistoryFilters(trigger) {
  trigger.setAttribute('aria-expanded', 'true');
  const dialog = document.createElement('dialog');
  dialog.className = 'file-preview-dialog chat-history-filter-dialog';
  dialog.setAttribute('aria-labelledby', 'chatHistoryFiltersTitle');
  // FIN-5 (M-P43): backstop for the button gate — a zero-chat account gets
  // an honest empty state instead of power-user filters for chats that do
  // not exist.
  if (historyListStatus === 'ready' && !getChats().length
      && !Object.keys(historyFilters).length && !archivedView) {
    dialog.innerHTML = `
    <h2 id="chatHistoryFiltersTitle">Chat history filters</h2>
    <p>No conversations yet. Filters apply to your chat history — start a chat first, then filter it.</p>
    <div>
      <button type="button" data-close class="btn-primary">Close</button>
    </div>`;
    dialog.querySelector('[data-close]').addEventListener('click', () => dialog.close());
    dialog.addEventListener('close', () => {
      trigger.setAttribute('aria-expanded', 'false');
      dialog.remove();
      restoreDialogFocus(trigger);
    });
    document.body.appendChild(dialog);
    dialog.showModal();
    return;
  }
  dialog.innerHTML = `
    <h2 id="chatHistoryFiltersTitle">Chat history filters</h2>
    <form>
      <!-- D-SB-4: the Archived pill is gone; its view lives here as a
           checkbox driving the existing archivedView state. It is a
           history-list mode, not a filter — so it is read separately on
           submit and never lands in historyFilters / the /chats query. -->
      <label class="chat-history-filter-archived"><input type="checkbox" data-archived-toggle autofocus> Show archived</label>
      <label>Model name or ID <input name="model" maxlength="200"></label>
      <label>Group name <input name="group_name" maxlength="80"></label>
      <label>Project <select name="project_id"><option value="">All projects</option></select></label>
      <p class="settings-hint" aria-live="polite" data-project-list-status></p>
      <button type="button" class="btn-secondary" data-project-list-retry hidden>Retry loading projects</button>
      <label>Message tag <input name="tag" maxlength="40"></label>
      <label>Source link or ID <input name="source" maxlength="500"></label>
      <label>Updated on or after (world time, UTC) <input name="updated_since" type="date"></label>
      <label>Updated on or before (world time, UTC) <input name="updated_through" type="date"></label>
      <p role="status"></p>
      <div>
        <button type="button" data-clear class="btn-secondary">Clear filters</button>
        <button type="button" data-cancel class="btn-secondary">Cancel</button>
        <button type="submit" class="btn-primary">Apply filters</button>
      </div>
    </form>`;
  const form = dialog.querySelector('form');
  const archivedToggle = dialog.querySelector('[data-archived-toggle]');
  if (archivedToggle) archivedToggle.checked = archivedView;
  const projectPicker = form.elements.namedItem('project_id');
  if (historyFilters.project_id) projectPicker.add(new Option('Selected project', historyFilters.project_id));
  for (const [key, value] of Object.entries(historyFilters)) form.elements.namedItem(key).value = value;
  const projectStatus = dialog.querySelector('[data-project-list-status]');
  const retryProjects = dialog.querySelector('[data-project-list-retry]');
  const lifetime = new AbortController();
  const projectLists = [
    { path: '/projects', projects: null, suffix: '' },
    { path: '/projects?archived=true', projects: null, suffix: ' (archived)' },
  ];
  let loadingProjects = false;

  function renderProjectOptions() {
    const current = projectPicker.value;
    const selectedLabel = projectPicker.selectedOptions[0]?.textContent || 'Selected project';
    const options = new Map();
    for (const { projects, suffix } of projectLists) {
      for (const project of projects || []) {
        if (!options.has(project.id)) options.set(project.id, new Option(project.name + suffix, project.id));
      }
    }
    if (current && !options.has(current)) options.set(current, new Option(selectedLabel, current));
    projectPicker.replaceChildren(new Option('All projects', ''), ...options.values());
    projectPicker.value = current;
  }

  async function loadProjects() {
    if (loadingProjects) return;
    loadingProjects = true;
    retryProjects.setAttribute('aria-disabled', 'true');
    projectStatus.textContent = 'Loading projects…';
    await Promise.allSettled(projectLists.filter((source) => source.projects === null).map(async (source) => {
      const { projects } = await (await apiFetch(source.path, { signal: lifetime.signal })).json();
      if (!Array.isArray(projects)) throw new Error('Invalid project list.');
      if (lifetime.signal.aborted) return;
      source.projects = projects;
      renderProjectOptions();
    }));
    if (lifetime.signal.aborted) return;
    loadingProjects = false;
    retryProjects.removeAttribute('aria-disabled');
    const missing = projectLists.filter((source) => source.projects === null).length;
    projectStatus.textContent = missing === projectLists.length ? 'Could not load projects.'
      : missing ? 'Some project choices could not be loaded.' : '';
    if (!missing && document.activeElement === retryProjects) projectPicker.focus();
    retryProjects.hidden = !missing;
  }
  retryProjects.addEventListener('click', loadProjects);
  const apply = (filters) => {
    historyFilters = filters;
    dialog.close();
    searchHistory();
  };
  // P51B111-C: "Clear filters" left the archived view on — the
  // list stayed archived-only with a zero count and no sign why.
  dialog.querySelector('[data-clear]').addEventListener('click', () => {
    archivedView = false;
    apply({});
  });
  dialog.querySelector('[data-cancel]').addEventListener('click', () => dialog.close());
  dialog.addEventListener('close', () => {
    trigger.setAttribute('aria-expanded', 'false');
    lifetime.abort();
    dialog.remove();
    restoreDialogFocus(trigger);
  });
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const filters = Object.fromEntries([...new FormData(form)]
      .map(([key, value]) => [key, value.trim()]).filter(([, value]) => value));
    if (filters.updated_since && filters.updated_through && filters.updated_since > filters.updated_through) {
      dialog.querySelector('[role="status"]').textContent = 'Choose a start date on or before the end date.';
      return;
    }
    // D-SB-4: the checkbox has no name, so it never lands in FormData /
    // historyFilters — it flips the archived view, then apply() re-runs
    // the search with archived=true/false.
    archivedView = Boolean(archivedToggle?.checked);
    apply(filters);
  });
  document.body.appendChild(dialog);
  dialog.showModal();
  loadProjects();
}

// P12-UI5: a long history is ONE Tab stop, not two per row (100 rows
// meant ~200 Tabs to cross the sidebar). Arrow keys move between rows,
// ArrowRight reaches the row's menu button, ArrowLeft comes back.
function syncHistoryTabStops(container, preferredChatId) {
  const items = [...container.querySelectorAll('.chat-item')];
  if (!items.length) return;
  let activeIndex = items.findIndex((item) => item.dataset.chatId === preferredChatId);
  if (activeIndex < 0) activeIndex = items.findIndex((item) => item.classList.contains('active'));
  if (activeIndex < 0) activeIndex = 0;
  items.forEach((item, index) => {
    item.tabIndex = index === activeIndex ? 0 : -1;
  });
}

function moveHistoryFocus(item, key) {
  const container = elements.chatHistory;
  const items = [...container.querySelectorAll('.chat-item')];
  const index = items.indexOf(item);
  if (index < 0) return;
  const target = key === 'ArrowDown' ? items[index + 1]
    : key === 'ArrowUp' ? items[index - 1]
    : key === 'Home' ? items[0]
    : key === 'End' ? items.at(-1)
    : null;
  // P51B111-C: ArrowUp on the first row steps back into the
  // search box, the way ArrowDown stepped out of it.
  if (!target && key === 'ArrowUp' && index === 0) {
    elements.searchChats?.focus();
    return;
  }
  if (!target) return;
  items.forEach((entry) => { entry.tabIndex = entry === target ? 0 : -1; });
  target.focus();
}

function buildChatItem(chat, isPinned) {
  var item = document.createElement('div');
  item.className = 'chat-item' + (chat.id === getActiveChatId() ? ' active' : '') + (isPinned ? ' pinned' : '');
  item.dataset.chatId = chat.id;
  // P3-47 (D-P47-3): stable test hook for the sidebar history list.
  item.dataset.testId = 'chat-item';
  item.setAttribute('role', 'button');
  item.setAttribute('tabindex', '0');
  item.setAttribute('title', chat.title);
  // FIX41-D: rename was double-click or menu only; F2 is the
  // keyboard twin (same as spreadsheet sheets), named in the label.
  // P51B111-C: active/pinned/archived were visual-only.
  if (chat.id === getActiveChatId()) item.setAttribute('aria-current', 'true');
  const rowState = [isPinned ? 'Pinned.' : '',
    archivedView ? 'Archived chat.' : ''].filter(Boolean).join(' ');
  item.setAttribute('aria-label',
    (rowState ? rowState + ' ' : '') + 'Open chat: ' + chat.title + '. Press F2 to rename.');

  var iconClass = isPinned ? 'fa-solid fa-thumbtack' : 'fa-regular fa-message';
  // Phase 5: show the rolling summary as a subtitle when available.
  // G2: show why a body-text match is listed.
  var sub = chat.match_snippet || chat.summary;
  var summaryHtml = sub
    ? '<span class="chat-item-summary">' + escapeHtml(sub.slice(0, 80)) + (sub.length > 80 ? '…' : '') + '</span>'
    : '';
  // FIX13-UITABS: title + summary stack in one text column (the
  // summary used to sit BESIDE the title in the flex row, truncating
  // both to fragments), and the duplicate thumbtack is gone — a
  // pinned row's icon already is the thumbtack, and the hover pin on
  // unpinned rows promised an action that does not exist there.
  item.innerHTML = [
    '<i class="' + iconClass + ' chat-icon" aria-hidden="true"></i>',
    '<span class="chat-item-text"><span class="chat-item-title">' + escapeHtml(chat.title) + '</span>' + summaryHtml + '</span>',
    // FIX8-UIUX: name the chat in the row action.
    '<button type="button" class="chat-item-menu-btn" tabindex="-1" title="More actions" aria-label="More actions for ' + escapeHtml(chat.title) + '"><i class="fa-solid fa-ellipsis" aria-hidden="true"></i></button>'
  ].join('');

  var openHandler = function(e) {
    // FIX33-A: keys typed in the inline rename box bubbled to the
    // row — Space/Enter "opened" the chat (and Space never landed
    // in the title). The rename input owns its keys.
    if (e.target.closest?.('.chat-rename-input')) return;
    // P51B111-C: arrows from the row's menu button move between
    // rows too — they used to do nothing there.
    if (e.type === 'keydown' && ['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(e.key)) {
      e.preventDefault();
      moveHistoryFocus(item, e.key);
      return;
    }
    if (e.type === 'keydown' && e.key === 'ArrowRight'
        && !e.target.closest('.chat-item-menu-btn')) {
      e.preventDefault();
      item.querySelector('.chat-item-menu-btn')?.focus();
      return;
    }
    if (e.type === 'keydown' && e.key === 'ArrowLeft'
        && e.target.closest('.chat-item-menu-btn')) {
      e.preventDefault();
      item.focus();
      return;
    }
    if (e.type === 'keydown' && e.key === 'F2'
        && !e.target.closest('.chat-item-menu-btn')) {
      e.preventDefault();
      startInlineRename(chat.id);
      return;
    }
    if (e.type === 'keydown' && e.key !== 'Enter' && e.key !== ' ') return;
    if (e.target.closest('.chat-item-menu-btn')) {
      e.stopPropagation();
      e.preventDefault();
      const trigger = e.target.closest('.chat-item-menu-btn');
      const rect = trigger.getBoundingClientRect();
      showContextMenu(chat.id, rect.right, rect.bottom + 6, trigger);
      return;
    }
    e.preventDefault();
    // FIX33-A: opening a chat left focus on the sidebar row (typing
    // went nowhere) and left an active search filter hiding every
    // other chat. Once loaded, clear that filter and land in the
    // composer — desktop only, so phones get no keyboard summon,
    // and only if focus has not moved on during the load.
    var wasSearching = Boolean(elements.searchChats?.value.trim());
    void Promise.resolve(openChat(chat.id)).then((opened) => {
      // FIX34-A: refused while a reply streams — keep the search
      // filter and focus exactly where they were.
      if (opened === false) return;
      if (wasSearching && elements.searchChats?.value.trim()) {
        clearSearchQuery();
      }
      var active = document.activeElement;
      if (window.innerWidth > 900
          && (active === item || active === elements.searchChats
            || active === document.body
            // The history re-render restores focus to the row's
            // replacement node; that is still the row just opened.
            || active?.dataset?.chatId === chat.id)) {
        document.getElementById('messageInput')
          ?.focus({ preventScroll: true });
      }
    }).catch(() => {});
    if (window.innerWidth <= 900) closeMobileSidebar();
  };
  item.addEventListener('click', openHandler);
  item.addEventListener('keydown', openHandler);

  item.addEventListener('dblclick', function(e) {
    if (e.target.closest('.chat-item-menu-btn')) return;
    startInlineRename(chat.id);
  });

  return item;
}

// RAD-B: chat moves pushed no history, so Back left Sangam.
// RAD judge: a chat move is a PLACE in history (its own entry
// naming the chat), not an overlay closer — as an overlay, a
// tab switch replaced its entry while the closer stayed armed,
// so Back from Settings skipped the current chat entirely.
// Choosing a chat from an overlay (drawer/palette) replaces
// that overlay's entry, like choosing a tab does; arriving
// from another tab replaces the plain entry switchTab pushed.
function pushChatPlace(chatId, replace = false, prevId = undefined) {
  // RAE-B: the entry being left may never have named the chat
  // it shows (created by the first send, boot/direct open), so
  // Back landed on a place equal to the current one and did
  // nothing. Name it before pushing the new place.
  if (!replace && prevId !== undefined
      && history.state?.sangamTab === 'main'
      && !history.state?.sangamOverlay) {
    history.replaceState(
      { sangamTab: 'main', sangamChat: prevId }, '');
  }
  const state = { sangamTab: 'main', sangamChat: chatId };
  if (replace || history.state?.sangamOverlay) {
    history.replaceState(state, '');
  } else {
    history.pushState(state, '');
  }
}

// Back landed on a chat place (tabs.js popstate): reopen it.
// A refused move (reply streaming) re-pushes the current place
// so the next Back retries; signed-out Back never reopens.
export async function handleChatBack(chatId) {
  if (!getSettingsAccount()) return;
  const ok = chatId ? await openChat(chatId, true)
    : await callChatModule('startNewChat');
  if (ok === false) {
    history.pushState(
      { sangamTab: 'main', sangamChat: getActiveChatId() }, '');
  } else if (!chatId) resetHistoryView();
}

export async function openChat(chatId, fromBack = false) {
  closeProfilePopup();
  if ((getActiveTabId() !== 'main' || getActiveChatId() !== chatId) && focusChatWorkspace(chatId)) return;
  const prevId = getActiveChatId();
  const wasMain = getActiveTabId() === 'main';
  const chatModule = await getChatModule();
  // FIX34 seam: mode-aware guard before anything aborts/switches.
  // P51B80-A: clicking the ACTIVE chat mid-reply fell through
  // (same id) and beginChatHistoryLoad aborted the generation,
  // losing the unsaved turn — guard every open, not just others.
  if (chatModule.plainReplyInFlight()) {
    showToast({ type: 'info', title: 'Wait for this reply to finish',
      message: chatId === getActiveChatId()
        ? 'This reply is still coming in. Press Stop first if you want to reload this chat.'
        : 'Opening another chat now would lose this reply. Press Stop first if you want to leave.' });
    return false;
  }
  const load = beginChatHistoryLoad();
  switchTab('main');
  document.dispatchEvent(new CustomEvent('sangam:chat-switched'));
  const opened = await chatModule.openConversation(chatId, load);
  if (!fromBack && opened !== false && prevId !== chatId
      && getActiveChatId() === chatId) pushChatPlace(chatId, !wasMain, prevId);
  return opened;
}

// Helper functions to access chat module exports
async function callChatModule(fnName, ...args) {
  const mod = await getChatModule();
  return mod[fnName](...args);
}

// REF-9 (D-REF-20): chat delete confirms through the one shared
// confirmation overlay (shared/confirm.js) — the old #confirmOverlay
// singleton is gone, so there is no second implementation to drift.
export async function deleteChat(chatId) {
  // FIX34-A: deleting the chat whose reply is streaming aborted
  // it into a deleted row; refuse until it finishes or is stopped.
  if (getIsGenerating() && chatId === getActiveChatId()) {
    showToast({ type: 'info', title: 'Wait for this reply to finish',
      message: 'Press Stop first, then delete this chat.' });
    return;
  }
  const chatTitle = [...historySearch.chats, ...getChats()]
    .find((entry) => entry.id === chatId)?.title || '';
  const approved = await showConfirmDialog({
    title: 'Delete chat?',
    // FIX23-E2E: delete is journaled now — say so plainly.
    // P51B121-H: name where undo is. The undo list hides under
    // Notifications (no bell on desktop), so the toast right after
    // deleting carries the Undo button itself.
    message: 'You can undo this from the undo list in Notifications, '
      + 'or with Undo straight after deleting, unless the chat is '
      + 'very large.',
    confirmLabel: 'Delete',
  });
  if (!approved) return;
  try {
    await apiFetch('/chats/' + chatId, { method: 'DELETE' });
    var pinned = getPinnedIds().filter(function(id) { return id !== chatId; });
    setPinnedIds(pinned);
    setChats(getChats().filter(function(c) { return c.id !== chatId; }));
    historySearch.chats = historySearch.chats.filter((chat) => chat.id !== chatId);
    historySearchRequest?.abort();
    historyListRequest?.abort();
    if (getActiveChatId() === chatId) await callChatModule('startNewChat', { resetSidebar: false });
    await callChatModule('discardComposerDraft', chatId);
    renderChatHistory(elements.searchChats ? elements.searchChats.value : '');
    void loadChatList();
    // P51B121-H: offer Undo where the user already is. The newest
    // undo entry naming this chat is this delete; a very large chat
    // has no entry, and then the toast honestly offers nothing.
    let undoEntry = null;
    try {
      const data = await (await apiFetch('/undo?limit=5')).json();
      undoEntry = (Array.isArray(data?.entries) ? data.entries : [])
        .find((entry) => entry?.id
          && entry.label === `Deleted chat '${chatTitle}'`) || null;
    } catch { undoEntry = null; }
    showToast({ type: 'success', message: 'Chat deleted.',
      ...(undoEntry ? { action: { label: 'Undo', run: async () => {
        try {
          await apiFetch(`/undo/${encodeURIComponent(undoEntry.id)}`,
            { method: 'POST', headers: { 'Content-Type': 'application/json' },
              body: '{}' });
          showToast({ type: 'success', message: 'Chat is back.' });
          if (elements.searchChats?.value.trim()) searchHistory();
          else { renderChatHistory(''); void loadChatList(); }
        } catch (err) {
          showToast({ type: 'error', title: 'Could not undo',
            message: err.message });
        }
      } } } : {}) });
  } catch (err) {
    showToast({ type: 'error', title: 'Could not delete chat', message: err.message });
  }
}

export function initSidebar() {
  initElements();

  // FIX34-A: New chat mid-reply would lose the unsaved turn
  // (startNewChat refuses too, as the backstop for shortcuts);
  // saying so here keeps the phone drawer open on the reply.
  var newChatGuarded = async function() {
    closeProfilePopup();
    const prevId = getActiveChatId();
    const wasMain = getActiveTabId() === 'main';
    const started = await callChatModule('startNewChat');
    if (started !== false) {
      resetHistoryView();
      // RAD-B/judge: the new-chat home is a place; Back lands
      // on the previous chat's place and reopens it.
      if (prevId) pushChatPlace(null, !wasMain, prevId);
    }
    return started !== false;
  };
  // P51B126-H: New chat inside the phone drawer left the drawer and
  // its scrim covering the composer (Send untappable), unlike the
  // top-bar mobile New chat. Close after a started chat; focus is
  // already in the message box, so closeMobileSidebar keeps it there.
  elements.newChatBtn?.addEventListener('click', async function() {
    if (await newChatGuarded()) closeMobileSidebar();
  });
  elements.mobileNewChat?.addEventListener('click', async function() { if (await newChatGuarded()) closeMobileSidebar(); });
  initSidebarLayout();
  elements.sidebarToggle?.addEventListener('click', () => {
    setSidebarOpen(elements.sidebarToggle.getAttribute('aria-expanded') !== 'true');
  });
  if (elements.appShell && elements.sidebar && elements.sidebarToggle) {
    initDesktopPanels(elements, open => {
      hoverOpen = open;
      if (!open) overlayOpen = false;
      applySidebarState();
    }, transientSidebar);
  }
  elements.mobileSidebarToggle?.addEventListener('click', () => {
    setSidebarOpen(!elements.sidebar?.classList.contains('mobile-open'));
  });
  // D-SB-21: drawer-close closes the drawer; topbar toggle toggles it.
  elements.drawerClose?.addEventListener('click', closeMobileSidebar);
  document.addEventListener('sangam:tab-changed', closeMobileSidebar);
  elements.sidebarScrim?.addEventListener('click', () => {
    closeMobileSidebar();
    // P51B100-C: the scrim tap itself moved focus to <body> before
    // this ran, so closeMobileSidebar saw no focus inside the drawer
    // to restore; land on the menu button like every other close.
    visibleSidebarToggle()?.focus();
  });
  // RJ-E: swipe drawer/scrim toward its edge to close (RTL flips);
  // vertical scroll and taps untouched.
  let drawerSwipe = null;
  const onDrawerTouchStart = (event) => {
    const touch = event.changedTouches?.[0];
    drawerSwipe = touch && elements.sidebar?.classList.contains('mobile-open')
      ? { x: touch.clientX, y: touch.clientY } : null;
  };
  const onDrawerTouchEnd = (event) => {
    const touch = event.changedTouches?.[0];
    if (!drawerSwipe || !touch) return;
    const dx = touch.clientX - drawerSwipe.x;
    const dy = touch.clientY - drawerSwipe.y;
    drawerSwipe = null;
    const closing = document.documentElement.dir === 'rtl' ? dx : -dx;
    if (closing > 56 && closing > Math.abs(dy) * 1.5) {
      closeMobileSidebar();
      visibleSidebarToggle()?.focus();
    }
  };
  for (const el of [elements.sidebar, elements.sidebarScrim]) {
    el?.addEventListener('touchstart', onDrawerTouchStart, { passive: true });
    el?.addEventListener('touchend', onDrawerTouchEnd, { passive: true });
    el?.addEventListener('touchcancel', () => { drawerSwipe = null; },
      { passive: true });
  }
  // P51B111-C: composing (IME) words are not a search yet —
  // searching mid-composition churned the list under the IME, and
  // Escape-to-cancel-composition cleared the whole search.
  const scheduleSearch = (event) => {
    syncSearchClear();
    if (event?.isComposing) return;
    clearTimeout(historySearchTimer);
    historySearchRequest?.abort();
    historySearch = { ...historySearch, query: '', status: 'idle' };
    renderChatHistory(elements.searchChats.value);
    historySearchTimer = setTimeout(searchHistory, 180);
  };
  elements.searchChats?.addEventListener('input', scheduleSearch);
  elements.searchChats?.addEventListener('compositionend', scheduleSearch);
  elements.searchClear?.addEventListener('click', () => {
    clearSearchQuery();
    elements.searchChats?.focus();
  });
  syncSearchClear();
  elements.searchChats?.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' && !event.isComposing && !event.repeat) searchHistory();
    // FIX30-D: ArrowDown steps from the search box into the first
    // result row (the roving history list takes over from there);
    // Escape clears the search and restores the full list in place.
    if (event.key === 'ArrowDown' && !event.isComposing) {
      const first = elements.chatHistory?.querySelector('.chat-item');
      if (first) {
        event.preventDefault();
        syncHistoryTabStops(elements.chatHistory, first.dataset.chatId);
        first.focus();
      }
    }
    if (event.key === 'Escape' && !event.isComposing && event.keyCode !== 229
        && elements.searchChats.value) {
      event.preventDefault();
      clearSearchQuery();
    }
  });
  elements.filterButton?.addEventListener('click', (event) => openHistoryFilters(event.currentTarget));

  // REF-9 (D-REF-20): the chat-delete overlay is gone — deleteChat
  // confirms through the shared overlay now, which handles its own
  // Escape / backdrop / focus behaviour.
  document.addEventListener('keydown', function(e) {
    // P51B111-C: IME Escape cancels composition, not the drawer —
    // it bubbled here and closed the phone drawer mid-search.
    if (e.isComposing || e.keyCode === 229) return;
    // P51B100-C: judge by the event target, not activeElement — an
    // overlay's Escape handler (profile popup, shortcuts help) runs
    // first and restores focus into the sidebar, and re-reading focus
    // here then closed the drawer on the same Escape.
    if (e.key === 'Escape' && !e.defaultPrevented && !phoneLayout.matches
        && elements.sidebarToggle?.getAttribute('aria-expanded') === 'true'
        && (elements.sidebar?.contains(e.target) || e.target === elements.sidebarToggle)) {
      e.preventDefault();
      setSidebarOpen(false);
      elements.sidebarToggle.focus();
    }
    if (e.key === 'Escape' && !e.defaultPrevented && elements.sidebar?.classList.contains('mobile-open')
        && elements.sidebar.contains(e.target)) {
      // RAE browserfix: one Escape, one layer. Consume it (like
      // the picker/menu handlers) — closing the drawer removes
      // its role="dialog", so a later split-Escape handler no
      // longer saw the dialog exclusion and closed the split on
      // the same keypress when this handler registered first.
      e.preventDefault();
      closeMobileSidebar();
      visibleSidebarToggle()?.focus();
    }
    if (e.key === 'Escape') closeContextMenu();
  });
}

