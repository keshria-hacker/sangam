/**
 * Reactive state management using simple signals.
 * Lightweight alternative to frameworks - uses plain objects with
 * subscriber callbacks for reactivity.
 */

import { CHAT_BUCKETS, PROVIDER_COLORS } from '../shared/constants.js';
import { bucketFor } from '../shared/utils.js';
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

/**
 * Create a computed signal derived from other signals.
 * @param {Function} compute - Computation function
 * @returns {[get: () => any, subscribe: (fn) => () => void]}
 */
export function createComputed(compute) {
  let value = compute();
  const subscribers = new Set();

  const get = () => value;

  const recompute = () => {
    const nextValue = compute();
    if (!Object.is(nextValue, value)) {
      value = nextValue;
      subscribers.forEach((fn) => fn(value));
    }
  };

  // Note: In a real implementation, we'd track dependencies automatically.
  // For simplicity, consumers must call recompute() when dependencies change.

  const subscribe = (fn) => {
    subscribers.add(fn);
    return () => subscribers.delete(fn);
  };

  return [get, recompute, subscribe];
}

/**
 * Create a synchronized signal that mirrors a source signal.
 * @param {Function} sourceGet - Source signal getter
 * @returns {[get: () => any, set: (value) => void, subscribe: (fn) => () => void]}
 */
export function createSyncedSignal(sourceGet) {
  let value = sourceGet();
  const subscribers = new Set();

  const sync = () => {
    const nextValue = sourceGet();
    if (!Object.is(nextValue, value)) {
      value = nextValue;
      subscribers.forEach((fn) => fn(value));
    }
  };

  return [
    () => {
      sync();
      return value;
    },
    (newValue) => {
      // For synced signals, set is a no-op (read-only from source)
      // But we allow it for local mutations that will be synced back
      value = typeof newValue === 'function' ? newValue(value) : newValue;
      subscribers.forEach((fn) => fn(value));
    },
    (fn) => {
      subscribers.add(fn);
      return () => subscribers.delete(fn);
    },
  ];
}

// ============================================================================
// Application State
// ============================================================================

// Core state signals
export const [getProviders, setProviders, subscribeProviders] = createSignal([]);
export const [getModels, setModels, subscribeModels] = createSignal([]);
export const [getChats, setChats] = createSignal([]);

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
export const [getSidebarCollapsed, setSidebarCollapsed] = createSignal(false);
export const [getBackendReachable, setBackendReachable] = createSignal(null);
export const [getMaxTokens, setMaxTokens, subscribeMaxTokens] = createSignal('auto');
export const [getReasoningEffort, setReasoningEffort, subscribeReasoningEffort] = createSignal('none');
export const [getTemperature, setTemperature, subscribeTemperature] = createSignal(0.7);

// Phase 8 B3: the legacy settings blob (localStorage 'sangam-settings') is
// gone. All settings live in the typed store (shared/settings_store.js),
// persisted via /user/settings. One-time migration runs in
// settings_store.initSettingsStore().

// Provider metadata cache
export const [getProviderMeta, setProviderMeta] = createSignal({});

/**
 * Get provider metadata (label, state, color) for a provider ID.
 *
 * OPT-7 (D-OPT7-4): same mock truth as features/models getProviderInfo —
 * the built-in test provider is a local model, not an offline one, and
 * its label is "Mock", not the bare id.
 */
export function getProviderInfo(providerId) {
  const meta = getProviderMeta()[providerId];
  if (meta) return meta;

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
 * Update provider info cache from /api/providers response.
 */
export function updateProviderInfo(providers) {
  const meta = {};
  providers.forEach((p) => {
    meta[p.id] = {
      label: p.label || p.id,
      state: p.state || 'offline',
      color: PROVIDER_COLORS[p.id] || '#9AA1AC',
    };
  });
  setProviderMeta(meta);
}

/**
 * Chat history bucketing helpers.
 */
export function getChatBuckets(chats = getChats()) {
  const buckets = {};
  CHAT_BUCKETS.forEach((bucket) => (buckets[bucket] = []));

  chats.forEach((chat) => {
    const bucket = bucketFor(chat.updated_at);
    if (buckets[bucket]) buckets[bucket].push(chat);
  });

  return buckets;
}

/**
 * Filter chats by search query and return bucketed.
 */
export function filterChats(query, chats = getChats()) {
  const q = query.trim().toLowerCase();
  const buckets = getChatBuckets(chats);

  if (!q) return buckets;

  const filtered = {};
  Object.entries(buckets).forEach(([bucket, items]) => {
    filtered[bucket] = items.filter((c) => c.title.toLowerCase().includes(q));
  });

  return filtered;
}

/**
 * Get models filtered by provider and search query.
 */
export function filterModels(searchQuery = '', providerFilter = getActiveProviderFilter()) {
  const q = searchQuery.trim().toLowerCase();
  const models = getModels();

  return models.filter((m) => {
    const info = getProviderInfo(m.provider);
    const matchesProvider = providerFilter === 'all' || m.provider === providerFilter;
    const matchesQuery =
      m.name.toLowerCase().includes(q) || info.label.toLowerCase().includes(q);
    return matchesProvider && matchesQuery;
  });
}

/**
 * Group models by provider.
 */
export function groupModelsByProvider(models) {
  const grouped = {};
  models.forEach((m) => {
    const info = getProviderInfo(m.provider);
    const key = m.provider;
    if (!grouped[key]) grouped[key] = { info, models: [] };
    grouped[key].models.push(m);
  });
  return grouped;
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
 * Reset all app state (for logout).
 */
export function resetAllState() {
  setProviders([]);
  setModels([]);
  setChats([]);
  resetChatState();
  setSelectedModel(null);
  setActiveProviderFilter('all');
  setSidebarCollapsed(false);
  setBackendReachable(null);
  setWebSearchEnabled(false);
  setTemperature(0.7);
  setMaxTokens('auto');
  setReasoningEffort('none');
  // Don't reset settings - those are user preferences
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
