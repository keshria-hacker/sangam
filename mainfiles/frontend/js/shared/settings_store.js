/**
 * Settings store — typed settings with server persistence (Sangam-native).
 *
 * Source of truth: shared/settings_schema.js; eager defaults and
 * validation come from its generated slice, settings_core.js.
 * Persistence: PUT /api/user/settings (server), localStorage (cache).
 * Emits 'sangam:settings-changed' { key, value } on change.
 */
import { apiFetch, getApiBaseUrl } from './http.js';
import { showToast } from './toast.js';
import { getAllDefaults, getDefault, hasSetting, validateSettingValue } from './settings_core.js';


let cacheKey = null;
let accountController = null;
let settings = { ...getAllDefaults() };
let loaded = false;
let saveTimer = null;
let saveRetries = 0;
let revision = 0;
let savedRevision = 0;
let saving = false;
let saveState = 'idle';
let removeLegacyAfterSave = false;
let settingsEtag = null; // P40-PERF: conditional sync poll
let settingsRevision = null; // SB-03: CAS base for the next save
let lastSavedSettings = null; // snapshot at settingsRevision, for 409 merge
// FIX10-E2E: edits made before the first loadSettings() completes
// (login carries the welcome language via setSetting before
// startApplication loads). They must not make loadSettings skip the
// server, nor save the whole defaults object over the account's
// saved settings — that reset theme/etc. on every fresh login.
let preLoadEdits = new Map();
const MAX_SAVE_RETRIES = 3;

export function initSettingsAccount(username) {
  const next = username
    ? `sangam:settings-cache:${encodeURIComponent(getApiBaseUrl())}:${encodeURIComponent(username)}`
    : null;
  if (next === cacheKey) return;
  accountController?.abort();
  accountController = next ? new AbortController() : null;
  cacheKey = next;
  clearTimeout(saveTimer);
  saveTimer = null;
  saveRetries = 0;
  revision = 0;
  savedRevision = 0;
  saving = false;
  removeLegacyAfterSave = false;
  settingsEtag = null;
  settingsRevision = null;
  lastSavedSettings = null;
  preLoadEdits = new Map();
  loaded = false;
  settings = { ...getAllDefaults() };
  if (cacheKey) hydrateCache(cacheKey);
  setSaveState('idle');
}

function cacheSettings() {
  if (!cacheKey) return;
  try { localStorage.setItem(cacheKey, JSON.stringify(settings)); } catch {}
}

// P43-PERF: validation runs against the generated eager core
// (Map lookup); verdicts identical to the schema-driven version.
const validate = validateSettingValue;

// P51B19-C: hydrate the saved look from device cache now — defaults
// applied at boot clobbered the pre-paint (CLS 0.62, slow fetch).
function hydrateCache(key) {
  try {
    for (const [k, v] of Object.entries(
        JSON.parse(localStorage.getItem(key) || '{}'))) {
      if (validate(k, v)) settings[k] = v;
    }
  } catch {}
}
try {
  const first = Object.keys(localStorage)
    .find((k) => k.startsWith('sangam:settings-cache:'));
  if (first) hydrateCache(first);
} catch {}

export { validateSettingValue };

export function getSetting(key) {
  return settings[key];
}

// REF-4 (D-REF-12): the thinking-display pref is the same store as the
// showThinking setting. When the Tune popover writes the pref (via
// setThinkingDisplayPref in core/state.js), persist it as the setting;
// the equality guard stops the settings-changed echo (state.js listens
// for it and applies it back to the live pref) from looping.
document.addEventListener('sangam:thinking-display-changed', (e) => {
  const v = e.detail?.value;
  if (!v || settings.showThinking === v) return;
  settings.showThinking = v;
  if (!loaded) preLoadEdits.set('showThinking', v);
  cacheSettings();
  document.dispatchEvent(new CustomEvent('sangam:settings-changed', { detail: { key: 'showThinking', value: v } }));
  queueSettingsSave();
});

// REF-4: live thinking pref (Tune popover) wins over server
// showThinking and is persisted back; absent, server value is adopted.
function syncThinkingDisplayPref() {
  let localPref = null;
  try { localPref = localStorage.getItem('sangam:thinking-display'); } catch {}
  const valid = (v) => v === 'expand' || v === 'collapse' || v === 'hide';
  if (valid(localPref)) {
    if (settings.showThinking !== localPref) {
      settings.showThinking = localPref;
      cacheSettings();
      queueSettingsSave();
    }
    return;
  }
  if (valid(settings.showThinking)) emitSettingsChanged('showThinking');
}

export function getAllSettings() {
  return { ...settings };
}

export function getSettingsAccount() {
  return accountController ? { cacheKey, signal: accountController.signal } : null;
}

export function getSettingsSaveState() { return saveState; }

function setSaveState(state) {
  if (saveState === state) return;
  saveState = state;
  document.dispatchEvent(new Event('sangam:settings-save-state'));
}

export function setSetting(key, value) {
  if (!validate(key, value)) {
    console.warn('[settings] invalid value for', key);
    return false;
  }
  settings[key] = value;
  if (!loaded) preLoadEdits.set(key, value);
  cacheSettings();
  document.dispatchEvent(new CustomEvent('sangam:settings-changed', { detail: { key, value } }));
  queueSettingsSave();
  return true;
}

export function resetSetting(key) {
  if (hasSetting(key)) setSetting(key, getDefault(key));
}

export function resetAllSettings() {
  settings = { ...getAllDefaults() };
  if (!loaded) preLoadEdits = new Map(Object.entries(settings));
  cacheSettings();
  document.dispatchEvent(new CustomEvent('sangam:settings-changed', { detail: { key: '*' } }));
  queueSettingsSave();
}

function queueSettingsSave() {
  if (!accountController) return;
  revision++;
  saveRetries = 0;
  setSaveState('saving');
  scheduleSave();
}

export function retrySettingsSave() {
  if (revision === savedRevision || saving) return;
  saveRetries = 0;
  setSaveState('saving');
  scheduleSave(0);
}

// A change inside the 800ms debounce was lost on close: server
// truth overwrote the device cache next load. Flush on hide.
function flushSettingsSave() {
  if (!accountController || saving || revision === savedRevision || !loaded) return;
  clearTimeout(saveTimer); saveTimer = null;
  void saveNow(true);
}
document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'hidden') flushSettingsSave();
});
window.addEventListener('pagehide', flushSettingsSave);
// G5: retries exhaust in seconds offline; reconnecting must retry
// by itself, not wait for a hunt for the retry button.
window.addEventListener('online', retrySettingsSave);

function scheduleSave(delay = 800) {
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => {
    saveTimer = null;
    saveNow();
  }, delay);
}

async function mergeAfterConflict(signal) {
  try {
    const res = await apiFetch('/user/settings', { signal });
    const data = await res.json();
    if (!data.revision) return false;
    const serverSettings = data.settings || {};
    const locallyChanged = new Set();
    for (const key of Object.keys(settings)) {
      if (JSON.stringify(settings[key])
          !== JSON.stringify(lastSavedSettings?.[key])) {
        locallyChanged.add(key);
      }
    }
    const changed = mergeServerSettings(serverSettings, locallyChanged);
    settingsRevision = data.revision;
    lastSavedSettings = { ...serverSettings };
    cacheSettings();
    for (const key of changed) emitSettingsChanged(key);
    return true;
  } catch {
    return false;
  }
}

async function saveNow(keepalive = false) {
  if (!accountController || saving || savedRevision === revision) return;
  // FIX10-E2E: never PUT the pre-load defaults object over the
  // account's saved settings; loadSettings flushes once merged.
  if (!loaded) { scheduleSave(800); return; }
  const signal = accountController.signal;
  const submitted = revision;
  const submittedSettings = { ...settings };
  saving = true;
  let failure = null;
  try {
    const res = await apiFetch('/user/settings', {
      method: 'PUT', headers: { 'Content-Type': 'application/json' },
      // SB-03: name the revision this save is based on; a stale
      // window conflicts (409) instead of reverting newer settings.
      body: JSON.stringify({ settings, base_revision: settingsRevision }),
      // keepalive has a 64KB cap; a huge blob saves normally.
      keepalive: keepalive
        && JSON.stringify(settings).length < 60000,
      signal,
    });
    if (signal.aborted) return;
    savedRevision = submitted;
    settingsEtag = null;
    try { settingsRevision = (await res.json())?.revision ?? null; }
    catch { settingsRevision = null; }
    lastSavedSettings = submittedSettings;
    saveRetries = 0;
    if (removeLegacyAfterSave) {
      try { localStorage.removeItem('sangam-settings'); } catch {}
      removeLegacyAfterSave = false;
    }
  } catch (e) {
    if (signal.aborted) return;
    failure = e;
  } finally {
    if (!signal.aborted) saving = false;
  }
  if (submitted !== revision) {
    if (saveTimer === null) scheduleSave(0);
    return;
  }
  if (!failure) {
    setSaveState('saved');
    return;
  }
  const status = failure.status;
  if (status === 409) {
    // SB-03 stale-window conflict: nothing was overwritten. The
    // blob also changes server-side in this same window (provider
    // keys, presets, agent tools), so a bare failure here punished
    // ordinary use (PR #25 smoke: save a provider key, then a
    // routing rule -> 409). Merge instead: take the fresh server
    // blob, keep only the keys this window changed since the last
    // saved snapshot, and retry once on the fresh revision. Other
    // windows' changes to other keys survive; a key changed in
    // both places keeps this window's newest edit.
    if (await mergeAfterConflict(signal)) { scheduleSave(0); return; }
    settingsRevision = null;
    setSaveState('failed');
    showToast({ type: 'error', title: 'Settings changed elsewhere',
      message: 'Another window saved newer settings, so this save was not applied. Reload to see them, or retry to keep yours.' });
    return;
  }
  if ((!status || status >= 500 || status === 408 || status === 429) && saveRetries < MAX_SAVE_RETRIES) {
    saveRetries++;
    setSaveState('retrying');
    scheduleSave();
    return;
  }
  setSaveState('failed');
  showToast({ type: 'error', title: 'Settings not saved', message: 'Open Settings to retry the save.' });
}

/** Merge validated server settings into the store; returns changed keys. */
function mergeServerSettings(serverSettings, skipKeys = null) {
  const changed = [];
  for (const [k, v] of Object.entries(serverSettings)) {
    if (skipKeys?.has(k)) continue;
    if (validate(k, v) && settings[k] !== v) {
      settings[k] = v;
      changed.push(k);
    }
  }
  return changed;
}

function emitSettingsChanged(key) {
  document.dispatchEvent(new CustomEvent('sangam:settings-changed', { detail: { key, value: settings[key] } }));
}

/**
 * OPT-7 (D-OPT7-5): re-read settings from the server and apply any
 * change live. An out-of-band PUT (another tab, an API client) is
 * otherwise invisible to the running page: the store only learns of
 * changes made through setSetting() in this tab. Skipped while a save
 * is pending (revision !== savedRevision) so a refresh can never
 * clobber an unsaved local edit; returns true when a key changed.
 */
let refreshing = false;
export async function refreshSettingsFromServer() {
  if (!accountController || revision !== savedRevision || refreshing) return false;
  refreshing = true;
  try {
    const res = await apiFetch('/user/settings', {
      signal: accountController.signal,
      headers: settingsEtag ? { 'X-Sangam-If-None-Match': settingsEtag } : {},
    });
    if (res.status === 304) return false; // unchanged: no body shipped
    const data = await res.json();
    if (accountController.signal.aborted || revision !== savedRevision) return false;
    settingsEtag = res.headers.get('etag') || settingsEtag;
    if (data.revision) settingsRevision = data.revision;
    lastSavedSettings = { ...(data.settings || {}) };
    const changed = mergeServerSettings(data.settings || {});
    if (!changed.length) return false;
    cacheSettings();
    for (const key of changed) emitSettingsChanged(key);
    return true;
  } catch {
    return false;
  } finally {
    refreshing = false;
  }
}

let syncStarted = false;

/**
 * OPT-7 (D-OPT7-5): keep the running page in sync with server settings.
 * Refreshes on window focus, when the tab becomes visible, when another
 * tab writes the settings cache (storage event), and every 30 s while
 * the page is visible — the interval is what makes an out-of-band PUT
 * apply live in the same tab. One tiny GET per trigger; no polling
 * while hidden, and refreshSettingsFromServer() itself skips while a
 * save is pending.
 */
export function startSettingsSync() {
  if (syncStarted) return;
  syncStarted = true;
  const refresh = () => { void refreshSettingsFromServer(); };
  window.addEventListener('focus', refresh);
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') refresh();
  });
  window.addEventListener('storage', (event) => {
    if (event.key === cacheKey) refresh();
  });
  window.setInterval(() => {
    if (document.visibilityState === 'visible') refresh();
  }, 30_000);
}

/** Load settings: server first, cache fallback. */
export async function loadSettings() {
  if (!accountController) return getAllSettings();
  if (loaded) return getAllSettings();
  const signal = accountController.signal;
  const loadRevision = revision;
  // Cache first for instant paint
  try {
    const cached = JSON.parse(localStorage.getItem(cacheKey) || '{}');
    for (const [k, v] of Object.entries(cached)) {
      if (!preLoadEdits.has(k) && validate(k, v)) settings[k] = v;
    }
  } catch {}
  // Then server (source of truth)
  let serverSettings = {};
  let serverRead = false;
  try {
    const res = await apiFetch('/user/settings', {
      signal,
      headers: settingsEtag ? { 'X-Sangam-If-None-Match': settingsEtag } : {},
    });
    if (res.status === 304) {
      loaded = true;
      preLoadEdits = new Map();
      if (revision !== savedRevision) scheduleSave(0);
      return getAllSettings();
    }
    settingsEtag = res.headers.get('etag') || settingsEtag;
    const data = await res.json();
    if (data.revision) settingsRevision = data.revision;
    if (signal.aborted) return getAllSettings();
    serverSettings = data.settings || {};
    lastSavedSettings = { ...serverSettings };
    serverRead = true;
    mergeServerSettings(serverSettings, preLoadEdits);
    syncThinkingDisplayPref();
    cacheSettings();
  } catch (e) {
    if (signal.aborted) return getAllSettings();
    console.warn('[settings] load failed, using cache', e);
  }
  // Phase 8 B3: one-time migration from the legacy localStorage blob.
  // If the server has no settings but the legacy key exists, push the mapped
  // values once, then delete the legacy key.
  if (serverRead && revision === loadRevision && Object.keys(serverSettings).length === 0) {
    await migrateLegacyBlob(signal, loadRevision);
  } else if (serverRead && Object.keys(serverSettings).length > 0) {
    // Packet0 first-open (FO-3): server settings are the truth, so a
    // leftover legacy blob must never be applied — but it also must
    // not sit in localStorage forever being re-read on every load.
    try { localStorage.removeItem('sangam-settings'); } catch {}
  }
  if (!signal.aborted) {
    loaded = true;
    preLoadEdits = new Map();
    // Flush any pre-load edit (e.g. welcome language) now that the
    // saved settings are merged underneath it.
    if (revision !== savedRevision) scheduleSave(0);
  }
  return { ...settings };
}

/**
 * One-time migration from legacy `localStorage 'sangam-settings'`.
 * Maps old keys onto the schema, pushes to the server, clears the old key.
 */
async function migrateLegacyBlob(signal, loadRevision) {
  let legacy = null;
  try {
    legacy = JSON.parse(localStorage.getItem('sangam-settings') || 'null');
  } catch { /* ignore */ }
  if (!legacy || typeof legacy !== 'object') return;

  const FONT_SIZE_MAP = { sm: 12, md: 14, lg: 16 };
  const mapped = {};
  if (legacy.theme && validate('theme', legacy.theme)) mapped.theme = legacy.theme;
  if (legacy.fontSize != null) {
    const n = typeof legacy.fontSize === 'number' ? legacy.fontSize
      : FONT_SIZE_MAP[legacy.fontSize];
    if (n && validate('fontSize', n)) mapped.fontSize = n;
  }
  if (typeof legacy.voiceAutoSpeak === 'boolean') mapped.voiceAutoSpeak = legacy.voiceAutoSpeak;
  if (typeof legacy.voiceId === 'string') mapped.voiceId = legacy.voiceId;

  // P9-FUNC: formality/expertise used to be pulled from the old
  // preferences endpoint here, but Phase 8 B3 removed that endpoint —
  // the call only ever 404'd (silently caught) and migrated nothing.
  // Those values now live in the typed settings schema itself, so a
  // legacy blob has nothing left to pull. Map them from the blob if a
  // very old one happens to carry them.
  if (validate('formality', legacy.formality)) mapped.formality = legacy.formality;
  if (validate('expertise', legacy.expertise)) mapped.expertise = legacy.expertise;
  else if (validate('expertise', legacy.expertise_level)) mapped.expertise = legacy.expertise_level;

  if (signal.aborted || revision !== loadRevision) return;
  for (const [k, v] of Object.entries(mapped)) settings[k] = v;
  if (Object.keys(mapped).length) {
    cacheSettings();
    removeLegacyAfterSave = true;
    queueSettingsSave();
  } else {
    try { localStorage.removeItem('sangam-settings'); } catch {}
  }
}

