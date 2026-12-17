import { getApiBaseUrl } from '../../shared/http.js';
import { readModelToolSelection } from '../composer/model_tool_selection.js';

const MAX_DRAFTS = 32;
const MAX_STORAGE_LENGTH = 1_000_000;
const MAX_PENDING_LENGTH = 100_000;
const WORKSPACE_ID = /^chat-workspace-(?:[1-9]|[12]\d|3[0-2])$/;
const CHAT_ID = /^[a-f0-9]{12}$/;
let storageKey = null;
let preferenceKey = null;
let enabled = false;

function validDrafts(drafts) {
  if (!Array.isArray(drafts) || drafts.length > MAX_DRAFTS) return null;
  const valid = drafts.filter((entry) => Array.isArray(entry) && (entry.length === 2 || entry.length === 3)
    && (entry[0] === null || (typeof entry[0] === 'string' && entry[0].length <= 128))
    && typeof entry[1] === 'string' && entry[1].length > 0);
  return valid.map(([id, text, policy]) => {
    const skipModelTools = policy?.skipModelTools === true;
    const toolNames = readModelToolSelection(policy?.toolNames);
    const webSearch = typeof policy?.webSearch === 'boolean' ? policy.webSearch : undefined;
    return skipModelTools || toolNames !== null || webSearch !== undefined
      ? [id, text, { skipModelTools, toolNames, ...(webSearch !== undefined ? { webSearch } : {}) }] : [id, text];
  });
}

function validPolicy(policy) {
  const skipModelTools = policy?.skipModelTools === true;
  const toolNames = readModelToolSelection(policy?.toolNames);
  const webSearch = typeof policy?.webSearch === 'boolean' ? policy.webSearch : undefined;
  return skipModelTools || toolNames !== null || webSearch !== undefined
    ? { skipModelTools, toolNames, ...(webSearch !== undefined ? { webSearch } : {}) } : undefined;
}

function validPending(entries) {
  if (!Array.isArray(entries) || entries.length > MAX_DRAFTS) return [];
  const valid = [];
  for (const entry of entries) {
    if (!Array.isArray(entry) || entry.length !== 5) continue;
    const [chatId, id, text, policy, originTab] = entry;
    if (chatId !== null && !(typeof chatId === 'string' && CHAT_ID.test(chatId))) continue;
    if (typeof id !== 'string' || !/^[a-z0-9-]{8,64}$/i.test(id)) continue;
    if (typeof text !== 'string' || !text || text.length > MAX_PENDING_LENGTH) continue;
    if (originTab !== 'main' && !(typeof originTab === 'string' && WORKSPACE_ID.test(originTab))) continue;
    valid.push([chatId, id, text, validPolicy(policy) || {}, originTab]);
  }
  return valid;
}

function parseSnapshot(raw) {
  try {
    if (!raw || raw.length > MAX_STORAGE_LENGTH) return null;
    const saved = JSON.parse(raw);
    const drafts = saved?.version === 1 ? validDrafts(saved.drafts) : null;
    if (!drafts) return null;
    const workspaces = new Map();
    if (Array.isArray(saved.workspaces) && saved.workspaces.length <= MAX_DRAFTS) {
      for (const entry of saved.workspaces) {
        if (!Array.isArray(entry) || entry.length !== 3) continue;
        const [tabId, chatId, entries] = entry;
        const valid = validDrafts(entries);
        if (typeof tabId === 'string' && WORKSPACE_ID.test(tabId)
          && (chatId === null || (typeof chatId === 'string' && CHAT_ID.test(chatId))) && valid?.length) {
          workspaces.set(tabId, { chatId, drafts: valid });
        }
      }
    }
    return { drafts, workspaces, interrupted: validInterrupted(saved.interrupted), pending: validPending(saved.pending) };
  } catch {
    return null;
  }
}

function emptySnapshot() {
  return { drafts: [], workspaces: new Map(), interrupted: [], pending: [] };
}

function readSnapshot() {
  try {
    const local = parseSnapshot(localStorage.getItem(storageKey));
    if (local) return local;
    // P4-G6 migration: draft recovery used to be opt-in sessionStorage.
    // Preserve an existing snapshot when moving to default-on localStorage.
    const legacy = parseSnapshot(sessionStorage.getItem(storageKey));
    if (legacy) {
      if (writeSnapshot(legacy)) sessionStorage.removeItem(storageKey);
      return legacy;
    }
    return emptySnapshot();
  } catch {
    return null;
  }
}

let draftUsername = null;

export function initDraftRecovery(username) {
  if (typeof username !== 'string' || !username) return;
  if (storageKey && draftUsername === username) return;
  draftUsername = username;
  storageKey = `sangam:chat-drafts:${encodeURIComponent(getApiBaseUrl())}:${encodeURIComponent(username)}`;
  preferenceKey = `${storageKey}:preference`;
  try {
    // P4-G6 / D-G01-2: preservation is default-on. Only an explicit
    // Privacy & Data opt-out disables it; absence of a snapshot is not
    // treated as an opt-out.
    enabled = localStorage.getItem(preferenceKey) !== 'disabled';
  } catch {
    enabled = false;
  }
  if (!enabled) {
    try {
      localStorage.removeItem(storageKey);
      sessionStorage.removeItem(storageKey);
    } catch { /* storage unavailable */ }
    return;
  }
  const saved = readSnapshot();
  enabled = Boolean(saved);
  if (enabled) {
    writeSnapshot(saved);
    document.dispatchEvent(new CustomEvent('sangam:chat-drafts-restored', { detail: saved.drafts }));
  }
}

export function getDraftRecoveryPreference() {
  return { available: Boolean(storageKey), enabled };
}

function writeSnapshot({ drafts, workspaces, interrupted, pending }) {
  const entries = [...workspaces].map(([tabId, saved]) => [tabId, saved.chatId, saved.drafts]);
  const snapshot = JSON.stringify({ version: 1, drafts, ...(entries.length ? { workspaces: entries } : {}),
    ...(interrupted?.length ? { interrupted } : {}), ...(pending?.length ? { pending } : {}) });
  if (snapshot.length > MAX_STORAGE_LENGTH) return false;
  try {
    localStorage.setItem(storageKey, snapshot);
    return true;
  } catch {
    return false;
  }
}

// SG-0369 (D-CR-2/D-CR-3): an interrupted Chat reply that can continue
// after a reload. One entry per chat ([chatId|null, snapshot]), stored in
// the same version-1 snapshot, under the same preference, as the
// composer drafts — interrupted text is the same class of unfinished user
// content. `baseLength` is the number of messages in the transcript
// before the unsaved turn, so a restore can tell a later saved turn
// superseded the snapshot. The recovery is the serialisable subset of
// the runGeneration recovery options only — no File objects, no model
// object (the model is re-resolved by id on restore), never a
// regeneration (an interrupted regeneration is not restored: the original
// reply is still saved, so the user just regenerates again).
const INTERRUPTED_PARTIAL_MAX = 100_000;
const RECOVERY_STRING_ARRAY = ['fileIds', 'mediaIds'];

export function serialiseInterruptedRecovery(recovery) {
  if (!recovery || typeof recovery !== 'object' || Array.isArray(recovery)) return null;
  const clean = {};
  if (typeof recovery.content === 'string' && recovery.content.length > 0) clean.content = recovery.content;
  for (const key of RECOVERY_STRING_ARRAY) {
    if (Array.isArray(recovery[key]) && recovery[key].every((item) => typeof item === 'string')) clean[key] = [...recovery[key]];
  }
  if (recovery.toolNames === null || (Array.isArray(recovery.toolNames)
      && recovery.toolNames.every((item) => typeof item === 'string'))) clean.toolNames = recovery.toolNames;
  if (typeof recovery.webSearch === 'boolean') clean.webSearch = recovery.webSearch;
  if (typeof recovery.taskMode === 'string') clean.taskMode = recovery.taskMode;
  if (typeof recovery.allowTools === 'boolean') clean.allowTools = recovery.allowTools;
  if (typeof recovery.requireImageInput === 'boolean') clean.requireImageInput = recovery.requireImageInput;
  if (typeof recovery.retryAttemptId === 'string') clean.retryAttemptId = recovery.retryAttemptId;
  if (recovery.source && typeof recovery.source === 'object' && !Array.isArray(recovery.source)
      && typeof recovery.source.project_id === 'string' && typeof recovery.source.kind === 'string'
      && typeof recovery.source.id === 'string') {
    clean.source = { project_id: recovery.source.project_id, kind: recovery.source.kind, id: recovery.source.id };
  }
  return clean;
}

function validInterrupted(entries) {
  if (!Array.isArray(entries) || entries.length > MAX_DRAFTS) return [];
  const valid = [];
  for (const entry of entries) {
    if (!Array.isArray(entry) || entry.length !== 2) continue;
    const [chatId, snapshot] = entry;
    if (chatId !== null && !(typeof chatId === 'string' && CHAT_ID.test(chatId))) continue;
    if (!snapshot || typeof snapshot !== 'object' || Array.isArray(snapshot)) continue;
    if (typeof snapshot.prompt !== 'string' || !snapshot.prompt
        || typeof snapshot.partial !== 'string' || snapshot.partial.length > INTERRUPTED_PARTIAL_MAX
        || typeof snapshot.modelId !== 'string' || !snapshot.modelId
        || !Number.isSafeInteger(snapshot.baseLength) || snapshot.baseLength < 0) continue;
    // tabId scopes a no-chat (first-turn) snapshot to the view that was
    // interrupted ('main' for the pinned Chat tab, chat-workspace-N for a
    // Chat tab); a saved chat is identified by its chat id alone.
    const tabId = snapshot.tabId === undefined ? null : snapshot.tabId;
    if (tabId !== null && tabId !== 'main' && !(typeof tabId === 'string' && WORKSPACE_ID.test(tabId))) continue;
    const recovery = serialiseInterruptedRecovery(snapshot.recovery);
    if (!recovery || typeof recovery.content !== 'string') continue;
    valid.push([chatId, { prompt: snapshot.prompt, partial: snapshot.partial,
      modelId: snapshot.modelId, baseLength: snapshot.baseLength, recovery, tabId }]);
  }
  return valid;
}

// Entries are keyed by chat id; a no-chat entry is additionally keyed by
// the tab that was interrupted, so two Chat views can each hold an
// interrupted first turn.
function interruptedKeyMatches([id, snapshot], chatId, tabId) {
  return id === chatId && (chatId !== null || snapshot.tabId === tabId);
}

export function saveInterruptedReply(chatId, snapshot) {
  if (!enabled || storageKey === null) return false;
  if (chatId !== null && !(typeof chatId === 'string' && CHAT_ID.test(chatId))) return false;
  const saved = readSnapshot();
  if (!saved) return false;
  const [clean] = validInterrupted([[chatId, snapshot]]);
  if (!clean) return false;
  saved.interrupted = [...saved.interrupted.filter(
    (entry) => !interruptedKeyMatches(entry, chatId, clean[1].tabId)), clean];
  return writeSnapshot(saved);
}

export function readInterruptedReply(chatId, tabId = null) {
  if (!enabled) return null;
  const saved = readSnapshot();
  if (!saved) return null;
  // A saved chat is identified by its chat id alone; a no-chat snapshot
  // only restores into the view that was interrupted.
  return saved.interrupted.find((entry) => interruptedKeyMatches(entry, chatId, tabId))?.[1] || null;
}

export function clearInterruptedReply(chatId, tabId = null) {
  if (!enabled) return false;
  const saved = readSnapshot();
  if (!saved || !saved.interrupted.some((entry) => interruptedKeyMatches(entry, chatId, tabId))) return false;
  saved.interrupted = saved.interrupted.filter((entry) => !interruptedKeyMatches(entry, chatId, tabId));
  return writeSnapshot(saved);
}

// P4-G6 / D-G01-3: a submitted prompt is held as pending until its turn
// succeeds. It is separate from unsent drafts so clearing the composer at
// submit (and the debounced unsent-draft snapshot that follows) cannot
// erase the only copy before the outcome is known.
export function savePendingSubmittedDraft(chatId, id, text, policy, originTab) {
  if (!enabled || storageKey === null) return false;
  const [clean] = validPending([[chatId, id, text, policy, originTab]]);
  const saved = readSnapshot();
  if (!clean || !saved) return false;
  saved.pending = [...saved.pending.filter((entry) => entry[1] !== id
    && !(entry[0] === chatId && entry[4] === originTab)), clean];
  return writeSnapshot(saved);
}

export function readPendingSubmittedDraft(chatId, id = null) {
  if (!enabled) return null;
  const saved = readSnapshot();
  const entry = saved?.pending.find((item) => item[0] === chatId && (id === null || item[1] === id));
  return entry ? { chatId: entry[0], id: entry[1], text: entry[2], ...entry[3], originTab: entry[4] } : null;
}

export function clearPendingSubmittedDraft(id) {
  if (!enabled || typeof id !== 'string') return false;
  const saved = readSnapshot();
  if (!saved || !saved.pending.some((entry) => entry[1] === id)) return false;
  saved.pending = saved.pending.filter((entry) => entry[1] !== id);
  return writeSnapshot(saved);
}

export function clearPendingSubmittedDraftsForChat(chatId) {
  if (!enabled) return false;
  const saved = readSnapshot();
  if (!saved || !saved.pending.some((entry) => entry[0] === chatId)) return false;
  saved.pending = saved.pending.filter((entry) => entry[0] !== chatId);
  return writeSnapshot(saved);
}

export function saveRecoverableDrafts(drafts, workspace = null) {
  if (!enabled) return false;
  const entries = validDrafts([...drafts].filter(([, text]) => text.length > 0));
  const saved = readSnapshot();
  if (!entries || !saved) return false;
  if (workspace) {
    const { tabId, chatId } = workspace;
    if (!WORKSPACE_ID.test(tabId) || (chatId !== null && !CHAT_ID.test(chatId))) return false;
  }
  const apply = (list) => {
    if (!workspace) saved.drafts = list;
    else if (list.length) saved.workspaces.set(workspace.tabId, { chatId: workspace.chatId, drafts: list });
    else saved.workspaces.delete(workspace.tabId);
  };
  // FIX4-CHAT-VOICE: one huge draft used to push the snapshot over
  // the storage cap and silently disable recovery for EVERY draft.
  // Drop the longest older entries until it fits; the last entry
  // (the current composer) is never dropped for an older one.
  let list = entries;
  apply(list);
  while (!writeSnapshot(saved) && list.length > 1) {
    let longest = 0;
    for (let i = 1; i < list.length - 1; i += 1) {
      if (list[i][1].length > list[longest][1].length) longest = i;
    }
    list = list.filter((_, i) => i !== longest);
    apply(list);
  }
  return writeSnapshot(saved);
}

export function readWorkspaceDrafts(tabId, chatId) {
  const saved = enabled && readSnapshot()?.workspaces.get(tabId);
  return saved && saved.chatId === chatId ? saved.drafts : [];
}

export function discardWorkspaceChatDrafts(tabId) {
  const saved = enabled && readSnapshot();
  if (saved && saved.workspaces.delete(tabId)) writeSnapshot(saved);
}

export function setDraftRecoveryEnabled(next) {
  if (!storageKey) return false;
  try {
    if (next) {
      localStorage.setItem(preferenceKey, 'enabled');
      enabled = true;
      const saved = readSnapshot();
      if (!saved || !writeSnapshot(saved)) {
        enabled = false;
        return false;
      }
    } else {
      localStorage.setItem(preferenceKey, 'disabled');
      localStorage.removeItem(storageKey);
      sessionStorage.removeItem(storageKey);
      enabled = false;
    }
    return true;
  } catch {
    return false;
  }
}

// Sign-out removes recoverable text from this browser without changing the
// account's default-on/opt-out preference for the next sign-in.
export function clearDraftRecoveryForLogout() {
  if (!storageKey) return false;
  try {
    localStorage.removeItem(storageKey);
    sessionStorage.removeItem(storageKey);
    enabled = false;
    // FIX3-CHAT: forget the account key too — signing in as someone
    // else without a reload kept saving/restoring drafts under the
    // previous account's key.
    storageKey = null;
    preferenceKey = null;
    draftUsername = null;
    return true;
  } catch {
    return false;
  }
}
