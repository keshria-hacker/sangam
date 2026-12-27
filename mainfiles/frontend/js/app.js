/**
 * Sangam — all-in-one AI workspace
 * Main entry point - bootstraps all feature modules.
 */

import { initAppState, getModels, getChats, getActiveChatId, getAttachedFiles, getChatHistoryLoad, getMessages, getIsGenerating, getLastUserText } from './core/state.js';
import { initElements as initChatElements, initChatEvents, handleSend, regenerate, stopGeneration, autoResizeTextarea, scrollToBottom, focusMessage, openConversation as openDefaultChatConversation, startNewChat as chatStartNewChat } from './features/chat/chat.js';
import { initElements as initModelsElements, loadProvidersAndModels, renderModelList, renderProviderFilters, renderConnPulse, selectModel, openModelDropdown, closeModelDropdown, initModelSelector } from './features/models/models.js';
import { initElements as initAuthElements, initializeAuth, setStartApplicationCallback, initAuth } from './features/auth/auth.js';
import { initTabs, openToolTab, showTool, showToolSub, registerTabRenderer, takeRememberedChatId, getChatWorkspaceActions, getActiveTabId, openChatWorkspace } from './features/tabs/tabs.js';
import { popOverlayHistory, pushOverlayHistory, trapFocus } from './shared/focus_trap.js';
import { ensureLang, resolveInitialLang, setLang } from './shared/i18n.js';
import { getSetting } from './shared/settings_store.js';
// Shortcut matcher + offline banner load after boot, not in first
// paint (P51B6-E); Escape stays hard-coded below either way.
let shortcutsModule = null;
let shortcutsPromise = null;
function loadShortcuts() {
  if (!shortcutsPromise) {
    shortcutsPromise = import('./shared/shortcuts.js')
      .then((m) => { shortcutsModule = m; return m; })
      .catch(() => { shortcutsPromise = null; return null; });
  }
  return shortcutsPromise;
}
function matchShortcut(e) {
  return shortcutsModule
    ? shortcutsModule.matchShortcutEvent(e, getSetting('customShortcuts'))
    : null;
}
// RAD-F speed: appearance.js (6.4 KB gz) loads in parallel at
// boot, not in the eager graph: the index.html pre-paint script
// already paints the saved look (theme/accent/colour-vision/
// font/scale/artwork/banner/custom CSS) from cache, so first
// paint does not wait on this module. Single-flight; a failed
// load resets so the theme toggle / startApplication retries,
// and the pre-painted look stands meanwhile.
let appearancePromise = null;
let appearanceInited = false;
function loadAppearance() {
  if (!appearancePromise) {
    appearancePromise = import('./features/settings/appearance.js')
      .then((m) => {
        // RAD judge: init on the first SUCCESSFUL load, not
        // only the boot attempt — a failed boot load left the
        // theme button/settings sync dead even after a later
        // load succeeded (toast said Dark, screen stayed light).
        if (!appearanceInited) {
          appearanceInited = true;
          m.initAppearance();
        }
        return m;
      })
      .catch(() => { appearancePromise = null; return null; });
  }
  return appearancePromise;
}
// builtin_contributions.js is comment-only; not imported.
import { registerNavHandler } from './core/nav.js';
import { initPopovers } from './features/composer/popovers.js';
// Inspector and the LAN http banner are lazy-loaded on first use;
// the banner guard below is a superset of its own exact check.
// RAE-F speed: sidebar.js (~19.6 KB gz, plus shared/search.js
// which only it imports eagerly) loads in parallel at boot, not
// in the eager graph: the auth overlay covers the inert app
// shell until sign-in, so first paint (welcome/sign-in) cannot
// touch the chat history, search or drawer. Single-flight; init
// rides the first successful load (a failed boot load must not
// leave the controls dead — the RAD judge appearance lesson),
// a failed load resets so the next use retries, and
// startApplication still awaits the chat list below.
let sidebarPromise = null;
let sidebarInited = false;
function loadSidebar() {
  if (!sidebarPromise) {
    sidebarPromise = import('./features/sidebar/sidebar.js')
      .then((m) => {
        if (!sidebarInited) {
          sidebarInited = true;
          m.initSidebar();
        }
        return m;
      })
      .catch(() => { sidebarPromise = null; return null; });
  }
  return sidebarPromise;
}
// RAE judge: a failed sidebar load retries on next use, but a
// tap the person just made (drawer, open, delete) must not
// silently do nothing — say so, like the chat-list load does.
// Background resets/renders/closes stay quiet.
function sidebarUnavailable() {
  showToast({ type: 'warning', title: 'Chat list unavailable', message: 'Your chat list could not load. Reload Sangam; if it keeps happening, the app files may be out of date.' });
}
async function sidebarLoadChatList() {
  const m = await loadSidebar();
  if (!m) { sidebarUnavailable(); return; }
  return m.loadChatList();
}
function sidebarResetHistoryView() {
  loadSidebar().then((m) => m?.resetHistoryView());
}
function sidebarOpenChat(chatId, fromBack) {
  return loadSidebar().then((m) => {
    if (!m) { sidebarUnavailable(); return false; }
    return m.openChat(chatId, fromBack);
  });
}
function sidebarDeleteChat(chatId) {
  return loadSidebar().then((m) => {
    if (!m) { sidebarUnavailable(); return; }
    return m.deleteChat(chatId);
  });
}
function sidebarRenderChatHistory(filter) {
  loadSidebar().then((m) => m?.renderChatHistory(filter));
}
function openMobileSidebar() {
  loadSidebar().then((m) => {
    if (!m) { sidebarUnavailable(); return; }
    m.openMobileSidebar();
  });
}
function closeMobileSidebar() {
  loadSidebar().then((m) => m?.closeMobileSidebar());
}
import { showToast } from './shared/toast.js';
import { readNewestRecoverableDraft } from './features/chat/draft_recovery.js';
import { getApiBaseUrl } from './shared/http.js';
import { injectMarkdownCSP } from './shared/markdown.js';
import { $, copyTextToClipboard, prefersReducedMotion } from './shared/utils.js';

// Global elements that cross module boundaries
let elements = {};

/**
 * Initialize all DOM element references across modules.
 */
function initDOM() {
  // FIX44-D: only the refs app.js itself reads — each module
  // inits its own; the old map duplicated ~60 lookups nobody read.
  elements = {
    modelSelector: $('#modelSelector'),
    welcomeScreen: $('#welcomeScreen'),
    errorState: $('#errorState'),
    errorDetailToggle: $('#errorDetailToggle'),
    backendDownState: $('#backendDownState'),
    messageInput: $('#messageInput'),
    shortcutsOverlay: $('#shortcutsOverlay'),
    closeShortcuts: $('#closeShortcuts'),
  };

  // Initialize modules with their element references
  initChatElements();
  initModelsElements();
  initAuthElements();
  // Sidebar inits its own elements when its module lands (RAE-F).
}

/**
 * Set up global event listeners that cross modules.
 */
/**
 * Register the nav handlers `navigate()` dispatches to (e.g.
 * `settings/open.js` calls `navigate('settings')`).
 * D-SB-12: the old initRail() also rendered the sidebar rail
 * (`renderRail` into `#railNav`) and wired the footer Settings button —
 * both are gone with the rail, so only the handler registrations remain.
 * A9: only registers handlers here.
 */
function initNavHandlers() {
  // Register nav handlers
  registerNavHandler('home', () => {
    openToolTab('home');
  });
  registerNavHandler('chat', () => {
    const { switchTab } = window.__sangamTabs || {};
    // Fallback: main tab is the chat
    document.getElementById('mainTab')?.click();
  });
  registerNavHandler('settings', () => {
    // P51B100-C: showTool, not openToolTab — Settings was the one
    // navigation that changed the main panel without moving focus
    // (profile -> Settings left focus on the profile row; Privacy
    // and Usage in the same menu land on the page title).
    showTool('settings');
  });
}

/**
 * Shortcuts modal with focus trap — module level, not nested in
 * initGlobalListeners (D-SB-19): the opener used to be assigned
 * there, but the namespace is built later in setupGlobalNamespace()
 * (fresh literal), so the guard always failed and openShortcuts was
 * never set — palette/profile rows were dead. Hoisted here so
 * setupGlobalNamespace names the opener in its literal.
 */
// Help modal shows effective bindings; rows without
// data-shortcut-action are not rebindable.
let releaseShortcutsTrap = null;
function refreshShortcutsModal() {
  const overlay = elements.shortcutsOverlay;
  if (!overlay) return;
  if (!shortcutsModule) { loadShortcuts().then((m) => { if (m && !overlay.classList.contains('hidden')) refreshShortcutsModal(); }); return; }
  const effective = shortcutsModule.getEffectiveShortcuts(getSetting('customShortcuts'));
  overlay.querySelectorAll('[data-shortcut-action]').forEach((row) => {
    const actionId = row.dataset.shortcutAction;
    const parts = shortcutsModule.bindingDisplayParts(effective[actionId]);
    if (!parts.length) return;
    row.querySelectorAll('kbd').forEach((kbd) => kbd.remove());
    const label = row.querySelector('span');
    for (const part of parts) {
      const kbd = document.createElement('kbd');
      kbd.textContent = part;
      row.insertBefore(kbd, label);
    }
  });
}
// P51B112-C: welcome hints name the effective binding.
function refreshShortcutHints() {
  if (!shortcutsModule) { loadShortcuts().then((m) => { if (m) refreshShortcutHints(); }); return; }
  const effective = shortcutsModule.getEffectiveShortcuts(getSetting('customShortcuts'));
  document.querySelectorAll('[data-shortcut-hint]').forEach((el) => {
    const parts = shortcutsModule.bindingDisplayParts(effective[el.dataset.shortcutHint]);
    const kbd = el.querySelector('kbd');
    if (parts.length && kbd) kbd.textContent = parts.join('+');
  });
}
function openShortcutsModal() {
  if (releaseShortcutsTrap) return;
  refreshShortcutsModal();
  elements.shortcutsOverlay?.classList.remove('hidden');
  releaseShortcutsTrap = trapFocus(elements.shortcutsOverlay);
  pushOverlayHistory(closeShortcutsModal);
}
function closeShortcutsModal() {
  popOverlayHistory(closeShortcutsModal);
  elements.shortcutsOverlay?.classList.add('hidden');
  releaseShortcutsTrap?.();
  releaseShortcutsTrap = null;
}

function initGlobalListeners() {
  // SG-0150: shell-wide offline indicator (see shared/offline.js),
  // lazy-loaded with the shortcut matcher (P51B6-E, first-load budget).
  import('./shared/offline.js').then((m) => m.initOfflineBanner()).catch(() => {});
  loadShortcuts().then(() => refreshShortcutHints());
  document.addEventListener('sangam:settings-changed', (e) => {
    if (e.detail?.key === 'customShortcuts' || e.detail?.key === '*') refreshShortcutHints();
  });
  // Keyboard shortcuts (SG-0175, D-EXT-5): the bindings are rebindable
  // actions — `matchShortcutEvent` resolves the pressed keys against the
  // effective map (`customShortcuts` setting over the defaults in
  // shared/shortcuts.js). Escape stays hard-coded (modal-close convention)
  // and the palette openers live in features/palette/palette.js.
  document.addEventListener('keydown', (e) => {
    if (document.querySelector('dialog[open]')) return;
    // P51B25-J auth-first: app shortcuts stay inert behind login.
    if (e.key !== 'Escape' && !document.getElementById('authOverlay')?.classList.contains('hidden')) return;
    const workspace = getChatWorkspaceActions(e.target);
    const action = matchShortcut(e);
    // New chat (REF-10, D-REF-16-F / M-P23): Ctrl+K on an already-empty
    // chat says so instead of silently resetting (pinned Chat tab) or
    // opening another Chat tab (chat workspace). From a tool tab it still
    // starts a new chat, as before.
    if (action === 'new-chat') {
      e.preventDefault();
      if (workspace) {
        if (!workspace.getActiveChatId() && workspace.getMessages().length === 0) {
          showToast({ type: 'info', title: "You're already on a new chat." });
          // P51B112-C: already-new still resets the sidebar view.
          sidebarResetHistoryView();
          workspace.focusComposer();
        } else openChatWorkspace();
      } else if (getActiveTabId() === 'main' && !getActiveChatId() && getMessages().length === 0
          && !elements.messageInput?.value) {
        showToast({ type: 'info', title: "You're already on a new chat." });
        sidebarResetHistoryView();
        elements.messageInput?.focus();
      } else chatStartNewChat();
    }
    // Escape - Close modals, dropdowns
    if (e.key === 'Escape') {
      closeModelDropdown();
      elements.tempPopover?.classList.add('hidden');
    }
    // Copy last assistant message
    if (action === 'copy-last') {
      e.preventDefault();
      const lastMsg = (workspace ? workspace.getMessages() : getMessages()).findLast((m) => m.role === 'assistant');
      if (lastMsg && lastMsg.content) {
        copyTextToClipboard(lastMsg.content).then(() => {
          showToast({ type: 'success', message: 'Last response copied to clipboard.' });
        }).catch(() => showToast({ type: 'error', message: 'Last response could not be copied — select it and copy it manually.' }));
      } else {
        showToast({ type: 'info', message: 'No assistant message to copy.' });
      }
    }
    // Regenerate last response
    if (action === 'regenerate') {
      e.preventDefault();
      const generating = workspace ? workspace.getIsGenerating() : getIsGenerating();
      const lastPrompt = workspace ? workspace.getLastUserText() : getLastUserText();
      if (!generating && lastPrompt) {
        if (workspace) workspace.regenerate();
        else regenerate();
      } else if (generating) {
        showToast({ type: 'info', message: 'Generation already in progress.' });
      } else {
        showToast({ type: 'info', message: 'No previous response to regenerate.' });
      }
    }
    // Open settings
    if (action === 'open-settings') {
      e.preventDefault();
      // RL-E speed: settings/open.js lazy-loads on use, not first load.
      import('./features/settings/open.js').then((m) => m.openSettings());
    }
    // Open model selector
    if (action === 'switch-model') {
      e.preventDefault();
      if (workspace) workspace.focusModel();
      else elements.modelSelector.classList.contains('open') ? closeModelDropdown() : openModelDropdown();
    }
    // Focus composer (when not in input). Never steal focus from an open modal.
    if (action === 'focus-composer' && document.activeElement.tagName !== 'INPUT' && document.activeElement.tagName !== 'TEXTAREA' && !document.activeElement.isContentEditable
        && !document.querySelector('.modal-overlay:not(.hidden), .confirm-overlay:not(.hidden), .auth-overlay:not(.hidden)')) {
      e.preventDefault();
      if (workspace) workspace.focusComposer();
      else elements.messageInput?.focus();
    }
    // Toggle theme
    if (action === 'toggle-theme') {
      e.preventDefault();
      loadAppearance().then((m) => m?.toggleTheme());
    }
    // Toggle web search (Ctrl+Shift+W is reserved by browsers to close
    // the window and cannot be intercepted — the old binding was dangerous.)
    if (action === 'toggle-web-search') {
      e.preventDefault();
      if (workspace) {
        const enabled = workspace.toggleWebSearch();
        showToast({ type: 'info', title: enabled === null ? 'Web search unavailable'
          : enabled ? 'Web search on for the next reply' : 'Web search off' });
        return;
      }
      import('./features/composer/popovers.js').then(({ isToolEnabled, setToolEnabled }) => {
        const on = !isToolEnabled('web_search');
        const changed = setToolEnabled('web_search', on);
        showToast({ type: 'info', title: changed ? (on ? 'Web search on for the next reply' : 'Web search off') : 'Web search unavailable' });
      });
    }
    // P8-CHAT-1 shortcut expansion.
    if (action === 'toggle-format-bar') {
      e.preventDefault();
      const composer = (workspace ? document.querySelector('.tool-tab-body .composer') : null)
        || document.querySelector('#chatView .composer, .composer');
      composer?.dispatchEvent(new CustomEvent('sangam:toggle-format-bar'));
    }
    if (action === 'edit-last-prompt') {
      e.preventDefault();
      const buttons = document.querySelectorAll('.msg.user .msg-edit-btn');
      const last = buttons[buttons.length - 1];
      if (last) last.click();
      else showToast({ type: 'info', message: 'No prompt to edit yet.' });
    }
    if (action === 'export-chat') {
      e.preventDefault();
      const chatId = workspace ? workspace.getActiveChatId() : getActiveChatId();
      if (!chatId) showToast({ type: 'info', message: 'No saved chat to export.' });
      else import('./shared/downloads.js').then(({ downloadConversationExport }) =>
        downloadConversationExport(chatId, 'markdown')).then(() =>
        showToast({ type: 'success', title: 'Chat exported' })).catch((err) =>
        showToast({ type: 'error', title: 'Export failed', message: err.message }));
    }
    if (action === 'side-chat') {
      e.preventDefault();
      const buttons = document.querySelectorAll('.side-chat-btn');
      const last = buttons[buttons.length - 1];
      if (last) last.click();
      else showToast({ type: 'info', message: 'Open a saved chat with a reply first.' });
    }
    // P8-AGENT-2 shortcut breadth: tabs, destinations, composer.
    if (action && (action.startsWith('tab-') || action === 'next-tab'
        || action === 'prev-tab' || action === 'close-tab')) {
      e.preventDefault();
      import('./features/tabs/tabs.js').then((m) => {
        const tabs = m.getOpenWorkspaceTabs();
        const active = m.getActiveTabId();
        if (action.startsWith('tab-')) {
          const target = tabs[Number(action.slice(4)) - 1];
          if (target) m.switchTab(target.id);
          else showToast({ type: 'info', message: 'That tab is not open.' });
        } else if (action === 'close-tab') {
          if (active === 'main') {
            showToast({ type: 'info', message: 'Chat stays open.' });
          } else m.closeTab(active);
        } else {
          const idx = tabs.findIndex((t) => t.id === active);
          const step = action === 'next-tab' ? 1 : -1;
          const target = tabs[(idx + step + tabs.length) % tabs.length];
          if (target) m.switchTab(target.id);
        }
      }).catch(() => {});
    }
    const DESTINATIONS = {
      'open-agents': 'work.agents', 'open-skills': 'library.skills',
      'open-library': 'library', 'open-knowledge': 'knowledge',
      'open-code': 'work.code', 'open-home': 'home',
    };
    if (action && DESTINATIONS[action]) {
      e.preventDefault();
      openToolTab(DESTINATIONS[action]);
    }
    if (action === 'focus-search') {
      e.preventDefault();
      document.querySelector('#searchChats')?.focus();
    }
    if (action === 'stop-generation' || action === 'attach-file'
        || action === 'voice-input') {
      e.preventDefault();
      const selector = action === 'stop-generation'
        ? '#stopBtn:not(.hidden), [data-chat-field="stopBtn"]:not(.hidden)'
        : action === 'attach-file'
          ? '#attachBtn, [data-chat-field="attachBtn"]'
          : '#micBtn:not(.hidden), [data-chat-field="micBtn"]';
      // Refine A: the visible composer's mic, not always main.
      const btn = [...document.querySelectorAll(selector)]
        .find((el) => el.checkVisibility?.()) || null;
      if (btn) btn.click();
      else showToast({ type: 'info', message: action === 'stop-generation'
        ? 'Nothing is generating.' : 'That control is not available here.' });
    }
    if (action === 'scroll-top' || action === 'scroll-bottom') {
      e.preventDefault();
      const scroller = document.querySelector('#messages')
        || document.scrollingElement;
      if (scroller) {
        scroller.scrollTo({
          top: action === 'scroll-top' ? 0 : scroller.scrollHeight,
          behavior: prefersReducedMotion() ? 'auto' : 'smooth',
        });
      }
    }
    // Shortcuts help
    if (action === 'shortcuts-help') {
      e.preventDefault();
      openShortcutsModal();
    }
  });

  // Escape closes it (handled globally too, but be explicit)
  elements.shortcutsOverlay?.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') closeShortcutsModal();
  });
  elements.shortcutsOverlay?.addEventListener('click', (e) => {
    if (e.target === elements.shortcutsOverlay) closeShortcutsModal();
  });
  elements.closeShortcuts?.addEventListener('click', closeShortcutsModal);

  // UI-simplify Batch A: the old standalone Skills/Design/Code buttons do
  // not exist in index.html, so there is nothing to wire here. Those
  // destinations stay reachable via the palette and the workspace tabs.

  // New chat buttons, sidebar controls, and search are handled by initSidebar()

  // Error detail toggle
  elements.errorDetailToggle?.addEventListener('click', () => {
    const detail = elements.errorState.querySelector('.error-detail');
    const expanded = detail.classList.toggle('expanded');
    elements.errorDetailToggle.setAttribute('aria-expanded', String(expanded));
    elements.errorDetailToggle.innerHTML = expanded
      ? `<i class="fa-solid fa-chevron-up" aria-hidden="true"></i> Hide details`
      : `<i class="fa-solid fa-chevron-down" aria-hidden="true"></i> Show details`;
  });

  // (Footer Settings button removed in Phase 8 B1; the sidebar rail that
  // carried Settings is gone too — D-SB-12/13: Settings lives in the
  // palette (Ctrl+,) and the profile popup now.)

}

/**
 * Provide a global function namespace for inline HTML handlers.
 * This is needed for backward compatibility with HTML event handlers.
 */
function setupGlobalNamespace() {
  window.sangamApp = {
    // Chat
    handleSend,
    regenerate,
    stopGeneration,
    autoResizeTextarea,
    scrollToBottom,
    startNewChat: chatStartNewChat,
    openChat: sidebarOpenChat,
    deleteChat: sidebarDeleteChat,
    renderChatHistory: sidebarRenderChatHistory,
    // Models
    loadProvidersAndModels,
    renderModelList,
    renderProviderFilters,
    renderConnPulse,
    selectModel,
    openModelDropdown,
    closeModelDropdown,
    // Settings (lazy: RL-E first-load reclaim)
    openSettings: () => import('./features/settings/open.js')
      .then((m) => m.openSettings()),
    applySettings: () => loadAppearance()
      .then((m) => m?.applyAppearance()),
    // Sidebar
    openMobileSidebar,
    closeMobileSidebar,
    // Skills
    openSkillsTab: () => showToolSub('library', 'data-libtab', 'skills'),
    // Auth
    initializeAuth,
    // Utils
    showToast,
    // Shortcuts help (hoisted above initGlobalListeners — see the note
    // there; the guarded assignment inside initGlobalListeners never
    // ran because the namespace is built after login).
    openShortcuts: openShortcutsModal,
  };
}

/** P7-2b: revoked/expired/LAN-off device token -> plain panel, once. */
function initDeviceAuthPanel() {
  window.addEventListener('sangam:device-auth', (event) => {
    if (document.getElementById('sangam-device-auth-panel')) return;
    const messages = {
      device_revoked: 'This device was revoked on the laptop.',
      device_expired: "This device's access expired (90 days).",
      lan_disabled: 'LAN access is off on your laptop — turn it on in Settings → Devices.',
    };
    const panel = document.createElement('div');
    panel.id = 'sangam-device-auth-panel';
    panel.className = 'auth-overlay';
    panel.innerHTML = `<div class="auth-card" role="alertdialog" aria-labelledby="deviceAuthTitle">
      <h1 id="deviceAuthTitle">Pair again</h1>
      <p>${messages[event.detail] || 'This device is no longer signed in.'}</p>
      <p class="auth-note">Start a new pairing in Settings → Devices on the laptop,
        then scan the fresh QR code with this phone.</p>
      <a class="auth-submit pair-again-link" href="/pair">Pair this device</a>
    </div>`;
    document.body.appendChild(panel);
  });
}

// SWARM-A: flip surfaces.css after sign-in at idle / first
// interaction, not pre-auth (style recalc in first paint).
let surfacesFlipped = false;
function flipSurfaceStyles() {
  if (surfacesFlipped) return;
  surfacesFlipped = true;
  for (const t of ['pointerdown', 'keydown'])
    document.removeEventListener(t, flipSurfaceStyles, true);
  const surfaceStyles = document.getElementById('surfaceStyles');
  if (surfaceStyles) surfaceStyles.media = 'all';
}
function scheduleSurfaceStyles() {
  if (surfacesFlipped) return;
  for (const t of ['pointerdown', 'keydown'])
    document.addEventListener(t, flipSurfaceStyles, true);
  if (window.requestIdleCallback)
    window.requestIdleCallback(flipSurfaceStyles, { timeout: 1200 });
  else setTimeout(flipSurfaceStyles, 800);
}

/**
 * Main bootstrap function - called after auth succeeds.
 */
export async function startApplication() {
  const initialHistory = getChatHistoryLoad();
  const canInitializeChat = () => getChatHistoryLoad() === initialHistory && getActiveChatId() === null
    && !getIsGenerating() && !getMessages().length && !getAttachedFiles().length;
  // Load settings from the server (source of truth); one-time legacy migration
  try {
    const { loadSettings, getSetting } = await import('./shared/settings_store.js');
    await loadSettings();
    // P51B112-C: initial merge emits no event; refresh hints now.
    refreshShortcutHints();
    // Phase 8 C: apply defaultTemperature/defaultMaxTokens to composer signals.
    const { setTemperature, setMaxTokens } = await import('./core/state.js');
    const defTemp = getSetting('defaultTemperature');
    if (typeof defTemp === 'number') setTemperature(defTemp);
    const defTokens = getSetting('defaultMaxTokens');
    if (defTokens) setMaxTokens(defTokens);
  } catch (e) { console.warn('[settings] startup load failed', e); }
  // Apply saved appearance settings (theme/font/density from
  // settings store). Awaited: the initial settings merge emits
  // no change event, so this is the one guaranteed re-apply
  // after server settings land (RAD-F lazy appearance).
  const appearance = await loadAppearance();
  appearance?.applyAppearance();
  // RJ
  try {
    if (!localStorage.getItem('sangam:setup-done')
        && !localStorage.getItem('sangam:setup-dismissed')) {
      import('./features/setup/setup.js')
        .then((m) => m.maybeShowFirstRunSetup()).catch(() => {});
    }
  } catch { /* setup is best-effort; the late call below retries */ }
  // P7-11b: landing page mode (overview default / chat / search).
  try {
    const { getSetting: _gs } = await import('./shared/settings_store.js');
    const landing = _gs('landingMode');
    if (landing === 'chat') {
      document.querySelector('[data-chat-field="messageInput"]')?.focus();
    } else if (landing === 'search') {
      document.dispatchEvent(new KeyboardEvent('keydown',
        { key: 'k', ctrlKey: true, bubbles: true }));
    }
  } catch { /* landing preference is best-effort */ }

  // i18n: apply the language setting. P51-PERF-MOBILE: non-English
  // packs load on demand; wait briefly for the chosen pack so labels
  // do not flash English, but never hang boot on a flaky link — a
  // late pack re-applies itself in setLang.
  try {
    const initialLang = resolveInitialLang(getSetting('language'), navigator.languages);
    await Promise.race([
      ensureLang(initialLang),
      new Promise((resolve) => setTimeout(resolve, 1500)),
    ]);
    setLang(initialLang);
  } catch {}

  // SW: lazy chunk, idle setup (web registers, desktop removes).
  import('./shared/service_worker.js')
    .then((m) => m.initServiceWorker()).catch(() => {});
  scheduleSurfaceStyles();
  initDeviceAuthPanel();

  if (!startApplication.popoversReady) { startApplication.popoversReady = true; initPopovers(); }

  // Set up global namespace for inline handlers
  setupGlobalNamespace();

  // Load providers and models from backend
  try {
    // FIX4-SPEED: models and the chat list are independent reads
    // (both swallow their own errors: handleLoadError / quiet
    // retry), so boot overlaps them instead of paying both
    // latencies in series before the first chat can open.
    await Promise.all([loadProvidersAndModels(), sidebarLoadChatList()]);
    elements.backendDownState?.classList.add('hidden');
    const rememberedChat = takeRememberedChatId();
    const messageLink = /^#chat=([a-f0-9]{12})(?:&message=([a-f0-9]{12}))?$/.exec(window.location.hash);
    if (messageLink && canInitializeChat()) {
      const [, chatId, messageId] = messageLink;
      const { switchTab } = await import('./features/tabs/tabs.js');
      if (canInitializeChat()) {
        switchTab('main');
        await openDefaultChatConversation(chatId);
        if (messageId && getActiveChatId() === chatId && !focusMessage(messageId)) {
          showToast({ type: 'info', title: 'This message is unavailable in the conversation' });
        }
      }
    }
    if (canInitializeChat()) {
      // FIX50-E/RW-B: the newest stored draft wins over the
      // remembered chat — a new-chat draft (or a saved-chat draft
      // newer than an older new-chat one) stayed hidden behind
      // wherever boot landed, recoverable only by hand. Deciding
      // from storage closes the restore-timing race. A draft chat
      // no longer in the list falls back to the new-chat draft.
      const newestDraft = readNewestRecoverableDraft();
      const draftChat = newestDraft?.chatId;
      const reopenChat = draftChat
        ? (getChats().some((c) => c.id === draftChat) ? draftChat : null)
        : (newestDraft ? null : rememberedChat);
      // P51B109-C: words typed while boot was still loading must
      // not vanish under a reopened chat; explicit #chat= links
      // above still open what they name.
      const wordsInBox = elements.messageInput?.value?.trim();
      if (reopenChat && !wordsInBox) {
        await openDefaultChatConversation(reopenChat);
      } else if (newestDraft && !wordsInBox) {
        // New-chat draft not yet restored into the box (or its
        // saved chat is gone): restore it visibly now.
        await chatStartNewChat();
      } else await chatStartNewChat({ preserveDraft: true });
    }
    // SB-08: ?prompt= only prefills; &send=1 never auto-sends.
    try {
      const params = new URLSearchParams(window.location.search);
      const urlChat = params.get('chat');
      const urlModel = params.get('model');
      const urlPrompt = params.get('prompt');
      if (urlChat || urlModel || urlPrompt) {
        const url = new URL(window.location.href);
        for (const key of ['chat', 'model', 'prompt', 'send']) url.searchParams.delete(key);
        window.history.replaceState(window.history.state, '', url);
        if (urlChat && /^[a-f0-9]{12}$/.test(urlChat)) {
          await openDefaultChatConversation(urlChat);
        }
        if (urlModel) {
          const model = getModels().find((item) => item.id === urlModel);
          if (model) selectModel(model);
          else showToast({ type: 'info', title: 'That model is not available', message: urlModel });
        }
        if (urlPrompt && elements.messageInput) {
          if (!elements.messageInput.value.trim()) {
            elements.messageInput.value = urlPrompt.slice(0, 32000);
            elements.messageInput.dispatchEvent(new Event('input', { bubbles: true }));
            autoResizeTextarea();
          }
          elements.messageInput.focus();
          showToast({ type: 'info', title: 'Link filled this in', message: 'Nothing was sent. Check it, then press Send yourself.' });
        }
      }
    } catch { /* URL params are best-effort */ }
    // Voice: show mic/speak UI only when the backend flag is on.
    import('./features/voice/voice.js').then((m) => m.initVoice()).catch(() => showToast({ type: 'warning', title: 'Some parts of Sangam could not load', message: 'Reload Sangam; if it keeps happening, the app files may be out of date.' }));
    // Image generation: show the composer button only when the flag is on.
    import('./features/image/image.js').then((m) => m.initImage()).catch(() => showToast({ type: 'warning', title: 'Some parts of Sangam could not load', message: 'Reload Sangam; if it keeps happening, the app files may be out of date.' }));
    // RAC-F: no teams/learn boot import — their inits only read a
    // flag nobody else reads, yet cost 92 KB decoded per login.
    // Both load on demand; Settings toggle still re-inits them.
    // Analytics: show the usage button only when the flag is on.
    import('./features/analytics/analytics.js').then((m) => m.initAnalytics()).catch(() => showToast({ type: 'warning', title: 'Some parts of Sangam could not load', message: 'Reload Sangam; if it keeps happening, the app files may be out of date.' }));
    // OPT-7 (D-OPT7-6): notifications bell (sidebar footer + mobile topbar).
    import('./features/notifications/notifications.js').then((m) => m.initNotifications()).catch(() => showToast({ type: 'warning', title: 'Some parts of Sangam could not load', message: 'Reload Sangam; if it keeps happening, the app files may be out of date.' }));
    // P7-17: /?q=… browser search-engine entry opens focused search.
    import('./features/polish/polish.js').then((m) => m.initSearchEntry()).catch(() => showToast({ type: 'warning', title: 'Some parts of Sangam could not load', message: 'Reload Sangam; if it keeps happening, the app files may be out of date.' }));
    // P3-72: approval strip under the tab strip (5s poll, live-runs interval).
    import('./features/approvals/strip.js').then((m) => m.initApprovalStrip()).catch(() => showToast({ type: 'warning', title: 'Some parts of Sangam could not load', message: 'Reload Sangam; if it keeps happening, the app files may be out of date.' }));
    // P47-TELLING: calm proactive telling strip + next-open digest.
    import('./features/telling/strip.js').then((m) => m.initTellingStrip()).catch(() => {});
    // Command palette (Ctrl+P). FIX20-E2E: the palette chunk is
    // lazy, and a Ctrl+P pressed before it arrived vanished — no
    // listener existed yet (measured: palette never opened from the
    // composer More button early after login, opened fine later).
    // A tiny stub catches the press, loads the chunk, and opens;
    // once initPalette has run its own listener owns the keys and
    // the stub stands down. No first-load bytes added.
    let paletteReady = false;
    document.addEventListener('keydown', (e) => {
      if (paletteReady) return;
      // P51B6-E: matcher may still be loading in the first moments;
      // the default palette/search bindings still work (a rebind
      // takes over as soon as the module lands, milliseconds later).
      const action = matchShortcut(e) || (!shortcutsModule && (e.ctrlKey || e.metaKey)
        ? (e.key?.toLowerCase() === 'p' && !e.shiftKey ? 'open-palette'
          : e.key?.toLowerCase() === 'f' && e.shiftKey ? 'search-content' : null)
        : null);
      if (action !== 'open-palette' && action !== 'search-content') return;
      // P51B112-C: never open under a modal dialog / login.
      if (document.querySelector('dialog[open]')
          || !document.getElementById('authOverlay')?.classList.contains('hidden')) return;
      e.preventDefault();
      import('./features/palette/palette.js').then((m) => {
        paletteReady = true;
        m.initPalette();
        m.openPalette({ searchContent: action === 'search-content' });
      }).catch(() => showToast({ type: 'warning', title: 'Some parts of Sangam could not load', message: 'Reload Sangam; if it keeps happening, the app files may be out of date.' }));
    });
    import('./features/palette/palette.js').then((m) => { paletteReady = true; m.initPalette(); }).catch(() => showToast({ type: 'warning', title: 'Some parts of Sangam could not load', message: 'Reload Sangam; if it keeps happening, the app files may be out of date.' }));
    // Batch 1: guided first-run setup in Chat when no provider is ready.
    import('./features/setup/setup.js').then((m) => m.maybeShowFirstRunSetup()).catch(() => showToast({ type: 'warning', title: 'Some parts of Sangam could not load', message: 'Reload Sangam; if it keeps happening, the app files may be out of date.' }));
    // Note: no "Connected" toast on every load — the topbar connection pulse
    // already shows backend status, and a toast here blocks mobile nav.
  } catch (err) {
    if (canInitializeChat()) {
      await chatStartNewChat({ preserveDraft: true });
      elements.welcomeScreen.classList.add('hidden');
    }
    elements.backendDownState.classList.remove('hidden');
    elements.backendDownState.innerHTML = `
      <div class="backend-down-header">
        <i class="fa-solid fa-plug-circle-xmark" aria-hidden="true"></i>
        <strong>Sangam is not responding</strong>
      </div>
      <p>This page loaded, but chat and models need Sangam itself running (expected at ${getApiBaseUrl()}). Start it with:</p>
      <pre>./start.sh          <span class="comment"># Mac/Linux, from the project root</span>
start.bat           <span class="comment"># Windows, from the project root</span></pre>
      <p>Then click Retry below. Using a different port or host? Open Settings → Connection to change the Sangam address.</p>
      <button class="btn-secondary" id="retryBackendBtn">Retry connection</button>
    `;
    document.getElementById('retryBackendBtn').addEventListener('click', () => startApplication());
    showToast({ type: 'error', title: 'Sangam is not responding', message: 'See the message in the chat window for the exact fix.', duration: 6000 });
  }
}

/**
 * Initialize the application.
 */
async function init() {
  // P7-2b: pre-auth phone pair page — no login gate, no app boot.
  if (window.location.pathname === '/pair' || window.location.pathname === '/pair/') {
    const { renderPairPage } = await import('./features/auth/pair.js');
    renderPairPage();
    window.__sangamBooted = 1;
    return;
  }

  // Initialize DOM references
  initDOM();

  // Inject CSP for markdown content security
  injectMarkdownCSP();

  // Initialize core state
  initAppState();

  // Initialize modules
  initAuth();
  loadAppearance(); // inits on first successful load (above)
  initModelSelector();
  initChatEvents();
  loadSidebar(); // parallel at boot; inits on first success (RAE-F)
  initGlobalListeners();
  initTabs();
  initNavHandlers();
  // P51B25-J: composer popovers init after login (startApplication).
  if (window.location.protocol === 'http:'
      && !/^(localhost|[^.]+\.localhost|127\.\d{1,3}\.\d{1,3}\.\d{1,3}|::1)$/.test(window.location.hostname)) {
    import('./features/settings/http-banner.js')
      .then((m) => m.showGlobalHttpBanner())
      .catch(() => { /* banner is advisory; shell works without it */ });
  }
  document.addEventListener('keydown', (e) => {
    if (e.ctrlKey && e.shiftKey && e.key.toLowerCase() === 'i') {
      e.preventDefault();
      import('./features/inspector/inspector.js')
        .then((m) => m.toggleInspector())
        .catch(() => showToast({ type: 'warning', title: 'Some parts of Sangam could not load', message: 'Reload Sangam; if it keeps happening, the app files may be out of date.' }));
    }
  });
  // Batch 1: only the 6 consolidated destinations have renderers.
  // Agents/Code/Workflows/Runs are Work sections; Media is a Create
  // section; Skills is a Library sub-view; Learn is a Knowledge section;
  // Usage is a Settings section.
  registerTabRenderer('home', async (bodyEl) => {
    const { renderHome } = await import('./features/home/home.js');
    renderHome(bodyEl);
  });
  registerTabRenderer('settings', async (bodyEl) => {
    const { renderSettingsPage } = await import('./features/settings/settings_page.js');
    renderSettingsPage(bodyEl);
  });
  registerTabRenderer('knowledge', async (bodyEl) => {
    const { renderKnowledgeTab } = await import('./features/knowledge/knowledge.js');
    renderKnowledgeTab(bodyEl);
  });
  registerTabRenderer('agents', async (bodyEl) => {
    const { renderAgentsPage } = await import('./features/agents/hub.js');
    renderAgentsPage(bodyEl);
  });
  registerTabRenderer('create', async (bodyEl) => {
    const { renderCreateHub } = await import('./features/create/hub.js');
    renderCreateHub(bodyEl);
  });
  registerTabRenderer('library', async (bodyEl) => {
    const { renderLibrary } = await import('./features/library/library.js');
    renderLibrary(bodyEl);
  });
  registerTabRenderer('work', async (bodyEl) => {
    const { renderWorkPage } = await import('./features/work/work.js');
    renderWorkPage(bodyEl);
  });


  // Shell is up: stand the boot watchdog down (index.html).
  window.__sangamBooted = 1;
  // Initialize auth flow (this will call startApplication on success)
  setStartApplicationCallback(startApplication);
  await initializeAuth();
}

// Start the app when DOM is ready
if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', () => {
    init();
  });
} else {
  init();
}

