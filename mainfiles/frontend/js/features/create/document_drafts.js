import { getApiBaseUrl } from '../../shared/http.js';
import { debounce } from '../../shared/utils.js';

const MAX_DRAFTS = 32;
const MAX_SNAPSHOT_LENGTH = 500_000;
const WORKSPACE_ID = /^tabbody-(?:tool-create|feat-create\.documents(?:--[1-9]\d*)?)$/;
const ARTIFACT_ID = /^art-[a-f0-9]{12}$/;
const drafts = new Map();
let storageKey = null;
let enabled = false;

function draftKey(workspace, id) {
  return `${workspace}:${id}`;
}

function validDraft(draft) {
  return typeof draft?.workspace === 'string' && WORKSPACE_ID.test(draft.workspace)
    && typeof draft.id === 'string' && ARTIFACT_ID.test(draft.id)
    && typeof draft.title === 'string' && typeof draft.content === 'string'
    && typeof draft.language === 'string' && draft.language.length <= 32
    && Number.isSafeInteger(draft.version) && draft.version > 0
    && (draft.revisionId == null || (typeof draft.revisionId === 'string' && draft.revisionId.length <= 32));
}

export function initDocumentDraftRecovery(username) {
  if (storageKey || typeof username !== 'string' || !username) return;
  storageKey = `sangam:document-drafts:${encodeURIComponent(getApiBaseUrl())}:${encodeURIComponent(username)}`;
  try {
    const raw = sessionStorage.getItem(storageKey);
    if (!raw || raw.length > MAX_SNAPSHOT_LENGTH) return;
    const snapshot = JSON.parse(raw);
    if (snapshot?.version !== 1 || !Array.isArray(snapshot.drafts) || snapshot.drafts.length > MAX_DRAFTS) return;
    for (const draft of snapshot.drafts) {
      if (validDraft(draft)) drafts.set(draftKey(draft.workspace, draft.id), draft);
    }
    enabled = true;
  } catch { /* Invalid or unavailable storage leaves recovery off. */ }
}

export function getDocumentDraftRecoveryPreference() {
  return { available: Boolean(storageKey), enabled };
}

export function setDocumentDraftRecoveryEnabled(next) {
  if (!storageKey) return false;
  try {
    if (next) sessionStorage.setItem(storageKey, JSON.stringify({ version: 1, drafts: [] }));
    else sessionStorage.removeItem(storageKey);
    enabled = next;
    if (next) {
      for (const editor of document.querySelectorAll('[data-document-dirty="true"]')) {
        editor.dispatchEvent(new Event('sangam:capture-document-draft'));
      }
    } else drafts.clear();
    return true;
  } catch {
    return false;
  }
}

export function saveDocumentDrafts() {
  if (!enabled || drafts.size > MAX_DRAFTS) return false;
  const snapshot = JSON.stringify({ version: 1, drafts: [...drafts.values()] });
  if (snapshot.length > MAX_SNAPSHOT_LENGTH) return false;
  try {
    sessionStorage.setItem(storageKey, snapshot);
    return true;
  } catch {
    return false;
  }
}

const scheduleSave = debounce(saveDocumentDrafts, 250);

export function getDocumentDraft(workspace, id) {
  return enabled ? drafts.get(draftKey(workspace, id)) : undefined;
}

export function rememberDocumentDraft(workspace, editor) {
  if (!enabled || !editor) return false;
  if (!editor.dirty) {
    discardDocumentDraft(workspace, editor.id);
    return true;
  }
  const { id, title, content, language, version, revisionId } = editor;
  const draft = { workspace, id, title, content, language, version, revisionId };
  if (!validDraft(draft)) return false;
  drafts.set(draftKey(workspace, id), draft);
  scheduleSave();
  return true;
}

export function discardDocumentDraft(workspace, id) {
  if (drafts.delete(draftKey(workspace, id))) scheduleSave();
}

export function hasWorkspaceDocumentDrafts(workspace) {
  return [...drafts.values()].some((draft) => draft.workspace === workspace);
}

export function discardWorkspaceDocumentDrafts(workspace) {
  for (const draft of drafts.values()) {
    if (draft.workspace === workspace) discardDocumentDraft(workspace, draft.id);
  }
}
