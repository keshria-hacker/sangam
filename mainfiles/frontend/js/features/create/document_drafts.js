import { getApiBaseUrl } from '../../shared/http.js';
import { debounce } from '../../shared/utils.js';
import { showToast } from '../../shared/toast.js';

const MAX_DRAFTS = 32;
const MAX_SNAPSHOT_LENGTH = 500_000;
const WORKSPACE_ID = /^tabbody-(?:tool-create|feat-create\.documents(?:--[1-9]\d*)?)$/;
const ARTIFACT_ID = /^art-[a-f0-9]{12}$/;
const drafts = new Map();
let storageKey = null;
let preferenceKey = null;
let draftUsername = null;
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

function readSnapshot() {
  // RAF-D: recovery used to be opt-in sessionStorage, so a
  // slides/document edit was lost on reload by default while
  // chat drafts (default-on localStorage) survived. Migrate an
  // existing opt-in snapshot instead of dropping it.
  for (const store of [localStorage, sessionStorage]) {
    try {
      const raw = store.getItem(storageKey);
      if (!raw || raw.length > MAX_SNAPSHOT_LENGTH) continue;
      const snapshot = JSON.parse(raw);
      if (snapshot?.version !== 1 || !Array.isArray(snapshot.drafts)
          || snapshot.drafts.length > MAX_DRAFTS) continue;
      if (store === sessionStorage) {
        try {
          localStorage.setItem(storageKey, raw);
          sessionStorage.removeItem(storageKey);
        } catch { /* keep reading the session copy */ }
      }
      return snapshot;
    } catch { /* try the next store */ }
  }
  return null;
}

export function initDocumentDraftRecovery(username) {
  if (typeof username !== 'string' || !username) return;
  if (storageKey && draftUsername === username) return;
  draftUsername = username;
  drafts.clear();
  storageKey = `sangam:document-drafts:${encodeURIComponent(getApiBaseUrl())}:${encodeURIComponent(username)}`;
  preferenceKey = `${storageKey}:preference`;
  try {
    // Default-on like chat drafts: only an explicit Privacy &
    // Data opt-out disables it; no snapshot is not an opt-out.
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
  const snapshot = readSnapshot();
  if (snapshot) {
    for (const draft of snapshot.drafts) {
      if (validDraft(draft)) drafts.set(draftKey(draft.workspace, draft.id), draft);
    }
  }
}

export function getDocumentDraftRecoveryPreference() {
  return { available: Boolean(storageKey), enabled };
}

export function setDocumentDraftRecoveryEnabled(next) {
  if (!storageKey) return false;
  try {
    if (next) {
      localStorage.setItem(preferenceKey, 'enabled');
      enabled = true;
    } else {
      localStorage.setItem(preferenceKey, 'disabled');
      localStorage.removeItem(storageKey);
      sessionStorage.removeItem(storageKey);
      enabled = false;
      drafts.clear();
    }
    if (next) {
      for (const editor of document.querySelectorAll('[data-document-dirty="true"]')) {
        editor.dispatchEvent(new Event('sangam:capture-document-draft'));
      }
    }
    return true;
  } catch {
    return false;
  }
}

// Sign-out / account deletion removes recoverable text from
// this browser without recording a Privacy opt-out, so the
// next sign-in still gets default-on recovery (chat parity).
export function clearDocumentDraftsForLogout() {
  if (!storageKey) return false;
  try {
    localStorage.removeItem(storageKey);
    sessionStorage.removeItem(storageKey);
    enabled = false;
    drafts.clear();
    storageKey = null;
    preferenceKey = null;
    draftUsername = null;
    return true;
  } catch {
    return false;
  }
}

let tooLargeWarned = false;
let keepFailedWarned = false;
function warnKeepFailed() {
  // RAN-D: storage refusing the snapshot (full/unavailable)
  // or too many drafts was a silent no-save — the edit then
  // vanished on reload with no word said.
  if (keepFailedWarned) return;
  keepFailedWarned = true;
  showToast({
    type: 'error',
    title: 'This draft could not be kept on this device',
    message: 'It will not survive a reload — save it before you leave.',
  });
}
export function saveDocumentDrafts() {
  if (!enabled) return false;
  if (drafts.size > MAX_DRAFTS) { warnKeepFailed(); return false; }
  const snapshot = JSON.stringify({ version: 1, drafts: [...drafts.values()] });
  if (snapshot.length > MAX_SNAPSHOT_LENGTH) {
    // RAF-D: a deck with pictures easily passes the keep
    // limit; the edit then vanished on reload with no word
    // (only the leave warning). Say it plainly, once.
    if (!tooLargeWarned) {
      tooLargeWarned = true;
      showToast({
        type: 'error',
        title: 'This draft is too large to keep on this device',
        message: 'It will not survive a reload — save it before you leave.',
      });
    }
    return false;
  }
  try {
    localStorage.setItem(storageKey, snapshot);
    tooLargeWarned = false;
    keepFailedWarned = false;
    return true;
  } catch {
    warnKeepFailed();
    return false;
  }
}

const scheduleSave = debounce(saveDocumentDrafts, 250);

export function getDocumentDraft(workspace, id) {
  if (!enabled) return undefined;
  // RAF-D: the same document reopened from Work > Saved
  // outputs lands in a different workspace tab than the one
  // the edit was typed in, and the kept draft was missed
  // (measured desktop + 390px: saved title came back, the
  // edited title stayed in storage). A draft belongs to the
  // document, not to the tab it was typed in.
  return drafts.get(draftKey(workspace, id))
    // ...unless that tab is still open (Duplicate Documents tab
    // is a clean copy of the saved document; the unsaved draft
    // stays in its own tab).
    || [...drafts.values()].find((draft) => draft.id === id
      && !document.getElementById(draft.workspace));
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
  for (const [key, other] of drafts) {
    if (other.id === id && key !== draftKey(workspace, id)) {
      drafts.delete(key);
    }
  }
  drafts.set(draftKey(workspace, id), draft);
  scheduleSave();
  return true;
}

export function discardDocumentDraft(workspace, id) {
  let removed = drafts.delete(draftKey(workspace, id));
  for (const [key, other] of drafts) {
    if (other.id === id) { drafts.delete(key); removed = true; }
  }
  if (removed) scheduleSave();
}

export function hasWorkspaceDocumentDrafts(workspace) {
  return [...drafts.values()].some((draft) => draft.workspace === workspace);
}

export function discardWorkspaceDocumentDrafts(workspace) {
  for (const draft of drafts.values()) {
    if (draft.workspace === workspace) discardDocumentDraft(workspace, draft.id);
  }
}
