import { getApiBaseUrl } from '../../shared/http.js';
import { readModelToolSelection } from '../composer/model_tool_selection.js';

const MAX_DRAFTS = 32;
const MAX_STORAGE_LENGTH = 200_000;
const WORKSPACE_ID = /^chat-workspace-(?:[1-9]|[12]\d|3[0-2])$/;
const CHAT_ID = /^[a-f0-9]{12}$/;
let storageKey = null;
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

function readSnapshot() {
  try {
    const raw = sessionStorage.getItem(storageKey);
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
    return { drafts, workspaces };
  } catch {
    return null;
  }
}

export function initDraftRecovery(username) {
  if (storageKey || typeof username !== 'string' || !username) return;
  storageKey = `sangam:chat-drafts:${encodeURIComponent(getApiBaseUrl())}:${encodeURIComponent(username)}`;
  const saved = readSnapshot();
  enabled = Boolean(saved);
  if (enabled) document.dispatchEvent(new CustomEvent('sangam:chat-drafts-restored', { detail: saved.drafts }));
}

export function getDraftRecoveryPreference() {
  return { available: Boolean(storageKey), enabled };
}

function writeSnapshot({ drafts, workspaces }) {
  const entries = [...workspaces].map(([tabId, saved]) => [tabId, saved.chatId, saved.drafts]);
  const snapshot = JSON.stringify({ version: 1, drafts, ...(entries.length ? { workspaces: entries } : {}) });
  if (snapshot.length > MAX_STORAGE_LENGTH) return false;
  try {
    sessionStorage.setItem(storageKey, snapshot);
    return true;
  } catch {
    return false;
  }
}

export function saveRecoverableDrafts(drafts, workspace = null) {
  if (!enabled) return false;
  const entries = validDrafts([...drafts].filter(([, text]) => text.length > 0));
  const saved = readSnapshot();
  if (!entries || !saved) return false;
  if (!workspace) saved.drafts = entries;
  else {
    const { tabId, chatId } = workspace;
    if (!WORKSPACE_ID.test(tabId) || (chatId !== null && !CHAT_ID.test(chatId))) return false;
    if (entries.length) saved.workspaces.set(tabId, { chatId, drafts: entries });
    else saved.workspaces.delete(tabId);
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
    if (next) sessionStorage.setItem(storageKey, JSON.stringify({ version: 1, drafts: [] }));
    else sessionStorage.removeItem(storageKey);
    enabled = next;
    return true;
  } catch {
    return false;
  }
}
