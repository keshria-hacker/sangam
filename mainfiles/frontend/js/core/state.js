/**
 * Reactive state management using simple signals.
 * Lightweight alternative to frameworks - uses plain objects with
 * subscriber callbacks for reactivity.
 */

import { PROVIDER_COLORS } from '../shared/constants.js';
import { getAllSettings } from '../shared/settings_store.js';

/**
 * Create a reactive signal.
 * @param {any} initialValue - Initial value
 * @returns {[get: () => any, set: (value: any) => void, subscribe: (fn: (value) => void) => () => void]}
 */
export function createSignal(initialValue) {
  let value = initialValue;
  const subscribers = new Set();

  const get = () => value;

  const set = (newValue) => {
    const nextValue = typeof newValue === 'function' ? newValue(value) : newValue;
    if (Object.is(nextValue, value)) return;
    value = nextValue;
    subscribers.forEach((fn) => fn(value));
  };

  const subscribe = (fn) => {
    subscribers.add(fn);
    return () => subscribers.delete(fn);
  };

  return [get, set, subscribe];
}


// ============================================================================
// Application State
// ============================================================================

// Core state signals
export const [getProviders, setProviders, subscribeProviders] = createSignal([]);
export const [getModels, setModels, subscribeModels] = createSignal([]);
export const [getChats, setChats] = createSignal([]);

// Analytics registers its factory after startup. Read this live binding
// at send time, so even a reply completed in one frame can be measured.
export let startStreamMetrics;
export function registerStreamMetrics(start) { startStreamMetrics = start; }

export function createChatWorkspaceState() {
  const [getActiveChatId, setActiveChatId, subscribeActiveChatId] = createSignal(null);
  const [getChatHistoryLoad, setChatHistoryLoad] = createSignal({ status: 'ready' });
  const [getMessages, setMessages, subscribeMessages] = createSignal([]);
  const [getAttachedFiles, setAttachedFiles] = createSignal([]);
  const [getIsGenerating, setIsGenerating] = createSignal(false);
  const [getAbortController, setAbortController] = createSignal(null);
  const [getLastUserText, setLastUserText] = createSignal('');
  const [getWebSearchEnabled, setWebSearchEnabled, subscribeWebSearchEnabled] = createSignal(false);
  const [getAgentModeEnabled, setAgentModeEnabled] = createSignal(false);

  function abortGeneration() {
    getAbortController()?.abort();
    setAbortController(null);
    setIsGenerating(false);
  }

  function beginChatHistoryLoad() {
    getChatHistoryLoad().controller?.abort();
    const load = { status: 'loading', controller: new AbortController() };
    setChatHistoryLoad(load);
    abortGeneration();
    return load;
  }

  function resetChatState() {
    getChatHistoryLoad().controller?.abort();
    setChatHistoryLoad({ status: 'ready' });
    abortGeneration();
    setActiveChatId(null);
    setMessages([]);
    setAttachedFiles([]);
    setLastUserText('');
  }

  return {
    getActiveChatId, setActiveChatId, subscribeActiveChatId, getChatHistoryLoad, beginChatHistoryLoad,
    getMessages, setMessages, subscribeMessages, getAttachedFiles, setAttachedFiles, getIsGenerating, setIsGenerating,
    getAbortController, setAbortController, getLastUserText, setLastUserText,
    getWebSearchEnabled, setWebSearchEnabled, subscribeWebSearchEnabled,
    getAgentModeEnabled, setAgentModeEnabled, resetChatState,
  };
}

// The pinned Chat keeps the existing entry points for sidebar, startup and composer actions.
export const pinnedChatWorkspaceState = createChatWorkspaceState();
export const {
  getActiveChatId, setActiveChatId, subscribeActiveChatId, getChatHistoryLoad, beginChatHistoryLoad,
  getMessages, setMessages, getAttachedFiles, setAttachedFiles, getIsGenerating, setIsGenerating,
  getAbortController, setAbortController, getLastUserText, setLastUserText,
  getWebSearchEnabled, setWebSearchEnabled, subscribeWebSearchEnabled,
  getAgentModeEnabled, setAgentModeEnabled, resetChatState,
} = pinnedChatWorkspaceState;

export const [getSelectedModel, setSelectedModel, subscribeSelectedModel] = createSignal(null);
export const [getActiveProviderFilter, setActiveProviderFilter] = createSignal('all');
// Think mode: how to display the Thinking block — 'expand' | 'collapse' | 'hide'
const _thinkPref = localStorage.getItem('sangam:thinking-display') || 'collapse';
export const [getThinkingDisplay, setThinkingDisplay] = createSignal(_thinkPref);
const THINKING_DISPLAY_VALUES = new Set(['expand', 'collapse', 'hide']);
export function setThinkingDisplayPref(v) {
  if (!THINKING_DISPLAY_VALUES.has(v) || getThinkingDisplay() === v) return;
  setThinkingDisplay(v);
  try { localStorage.setItem('sangam:thinking-display', v); } catch {}
  // REF-4 (D-REF-12): the Tune popover and the Settings "Show thinking"
  // row share this one store. The settings store listens for this event
  // and persists the value as the showThinking setting (server-side).
  document.dispatchEvent(new CustomEvent('sangam:thinking-display-changed', { detail: { value: v } }));
}
// REF-4 (D-REF-12): the other direction of the same bridge — the Settings
// row writes through the settings store, which emits
// 'sangam:settings-changed'; apply it to the live pref so a Settings
// change takes effect without a reload. The early return in
// setThinkingDisplayPref above keeps the two listeners from ping-ponging.
document.addEventListener('sangam:settings-changed', (e) => {
  const key = e.detail?.key;
  if (key === 'showThinking') setThinkingDisplayPref(e.detail?.value);
  else if (key === '*') {
    const all = getAllSettings();
    if (all && THINKING_DISPLAY_VALUES.has(all.showThinking)) setThinkingDisplayPref(all.showThinking);
  }
});
export const [getMaxTokens, setMaxTokens, subscribeMaxTokens] = createSignal('auto');
export const [getReasoningEffort, setReasoningEffort, subscribeReasoningEffort] = createSignal('none');
export const [getTemperature, setTemperature, subscribeTemperature] = createSignal(0.7);

// Phase 8 B3: the legacy settings blob (localStorage 'sangam-settings') is
// gone. All settings live in the typed store (shared/settings_store.js),
// persisted via /user/settings. One-time migration runs in
// settings_store.initSettingsStore().

/**
 * Get provider metadata (label, state, color) for a provider ID.
 *
 * OPT-7 (D-OPT7-4): same mock truth as features/models getProviderInfo —
 * the built-in test provider is a local model, not an offline one, and
 * its label is "Mock", not the bare id.
 */
export function getProviderInfo(providerId) {
  // FIX49-D: the provider-meta signal was never written (its
  // setter had no caller), so this always fell through to the
  // built-in label/state below; the dead signal is gone and
  // the answer is byte-identical.
  if (providerId === 'mock') {
    return { label: 'Mock', state: 'local', color: PROVIDER_COLORS[providerId] || '#9AA1AC' };
  }
  return {
    label: providerId,
    state: 'offline',
    color: PROVIDER_COLORS[providerId] || '#9AA1AC',
  };
}


/**
 * Select a model - update selectedModel signal.
 */
export function selectModel(model, { silent = false } = {}) {
  if (!model) return;
  setSelectedModel(model);
  setMaxTokens(model.max_tokens ? String(model.max_tokens) : 'auto');
}


/**
 * Initialize app state on boot.
 */
export function initAppState() {
  // Load persisted settings (Phase 8 B3: typed store, not the legacy blob).
  const settings = getAllSettings();
  const root = document.documentElement;
  const effectiveTheme = settings.theme === 'system'
    ? (window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light')
    : settings.theme;

  root.setAttribute('data-theme', effectiveTheme);
  document.body.setAttribute('data-font-size', settings.fontSize);
  document.body.setAttribute('data-chat-width', settings.chatWidth);
  // Phase 8 C: reduceMotion wired — disables animations.
  const reduceMotion = settings.reduceMotion || window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  document.body.setAttribute('data-animations', reduceMotion ? 'off' : 'on');
}
