/* Round X lane B: phone Back is an opened inline editor's
   Cancel/close — the agent/prompt/Work pattern (RW-E/RV-E),
   shared by the research/documents/design/media editors that
   were never Back-registered. Back used to switch tab
   underneath and leave the editor open unseen (measured in
   real Chromium, desktop 1280 + phone 390: document editor,
   research plan card, studio Diagram/Subtitles, design
   guide, poster groups).

   One closer per editor element, re-armed in place when the
   editor re-renders, so nested editors (menu/dialog/details/
   cell edit inside the document editor) close top-first via
   the overlay stack. An editor the person already navigated
   away from does not swallow Back: the press continues to
   the previous tab. A close that refuses (dirty words kept,
   a save/decision in flight) re-arms with the closer it is
   handed. Manual closes disarm, so no dead Back remains.
   This module is imported only by lazy feature modules, so
   it costs no first load. */
import { popOverlayHistory, pushOverlayHistory } from './focus_trap.js';
import { getApiBaseUrl } from './http.js';

const records = new WeakMap();

export function armInlineEditorBack(element, { visible, close }) {
  let rec = records.get(element);
  if (!rec) {
    rec = {};
    rec.closer = async () => {
      if (!rec.visible()) { history.back(); return; }
      await rec.close(rec.closer);
    };
    records.set(element, rec);
  }
  rec.visible = visible;
  rec.close = close;
  pushOverlayHistory(rec.closer);
  return () => popOverlayHistory(rec.closer);
}

export function disarmInlineEditorBack(element) {
  const rec = records.get(element);
  if (rec) popOverlayHistory(rec.closer);
}

export const editorVisible = (element) => Boolean(
  element?.isConnected && element.getClientRects().length);

/* A <details> editor (diagram check, subtitles, design
   guide, poster groups): Back closes only the opened
   section and returns focus to its summary; the typed words
   stay inside for reopening. Manual close disarms. */
export function wireDetailsBack(details) {
  if (!details || details.dataset.backWired) return;
  details.dataset.backWired = '1';
  const sync = () => {
    if (details.open) {
      armInlineEditorBack(details, {
        visible: () => editorVisible(details),
        close: () => {
          details.open = false;
          details.querySelector(':scope > summary')
            ?.focus({ preventScroll: true });
        },
      });
    } else {
      disarmInlineEditorBack(details);
    }
  };
  details.addEventListener('toggle', sync);
  sync();
}

export function wireAllDetailsBack(root) {
  root?.querySelectorAll('details').forEach(wireDetailsBack);
}

/* Round Y lane C: always-visible forms keep their words.
   Opened editors above ask on Back; a form that is simply
   always on the page (life add/search, calendar search and
   subscribe, email search) had no such guard: Back + return
   kept the words only because the tab DOM survives, but a
   phone refresh, leaving Sangam and coming back, or closing
   and reopening the tab re-rendered the form empty and the
   typed words were gone (measured in real Chromium, 390px:
   life title/note, calendar search, life search and the
   calculator all came back empty after reload).
   wireFormDraft keeps those words in this device's storage,
   scoped to the signed-in account exactly like chat drafts,
   and puts them back when the form next renders. It never
   stores a password or a file, never restores a switch that
   must be born off (callers mark such fields
   data-no-form-draft), and forgets the words when the form
   is reset after a successful submit or emptied by hand.
   Everyday-tools text is deliberately not wired: that page
   promises text is handled on the device and not stored. */
let formDraftScope = null;
const formDraftRoots = new Set();
const extraDraftRoots = new Map();
const FORM_DRAFT_MAX = 20000;

export function initFormDraftAccount(username) {
  formDraftScope = username
    ? `sangam:form-drafts:${encodeURIComponent(getApiBaseUrl())}`
      + `:${encodeURIComponent(username)}:`
    : null;
  if (formDraftScope) {
    for (const rec of [...formDraftRoots]) {
      if (rec.root.isConnected) restoreFormDraft(rec);
      else formDraftRoots.delete(rec);
    }
    for (const [root, keys] of [...extraDraftRoots]) {
      if (!root.isConnected) { extraDraftRoots.delete(root); continue; }
      for (const [key, onRestore] of keys) {
        onRestore?.(readExtraDraft(key));
      }
    }
  }
}

function formDraftFields(rec) {
  return [...rec.root.querySelectorAll('input, select, textarea')]
    .filter((el) => !['password', 'file', 'hidden'].includes(el.type)
      && !el.readOnly && !el.hasAttribute('data-no-form-draft')
      && (el.name || Object.keys(el.dataset).length)
      // RAAD: a prompt box often shares its panel with switches
      // that must be born at their default (code permission mode,
      // provider keys, approval gates). Callers name the exact
      // fields whose words may persist; everything else in the
      // panel is never read into storage.
      && (!rec.only || el.matches(rec.only)));
}
const formDraftId = (el) => el.name || Object.keys(el.dataset)[0];
// RAC-D: a <select> has no defaultValue, so every pick — even
// the untouched default — was stored as a draft forever. The
// default is the option marked selected, else the first one.
const formDraftDefault = (el) => (el.type === 'checkbox'
  ? el.defaultChecked
  : el.tagName === 'SELECT'
    ? (el.querySelector('option[selected]')?.value
      ?? el.options[0]?.value ?? '')
    : el.defaultValue);

function saveFormDraft(rec) {
  if (!formDraftScope) return;
  const words = {};
  for (const el of formDraftFields(rec)) {
    const value = el.type === 'checkbox' ? el.checked : el.value;
    if (value !== formDraftDefault(el) && value !== '') {
      words[formDraftId(el)] = value;
    }
  }
  try {
    const raw = JSON.stringify(words);
    if (!Object.keys(words).length || raw.length > (rec.max || FORM_DRAFT_MAX)) {
      localStorage.removeItem(formDraftScope + rec.key);
    } else {
      localStorage.setItem(formDraftScope + rec.key, raw);
    }
  } catch { /* storage full/blocked: words still live in the form */ }
}

function restoreFormDraft(rec) {
  if (!formDraftScope || rec.restoredFor === formDraftScope) return;
  rec.restoredFor = formDraftScope;
  let words = null;
  try {
    words = JSON.parse(
      localStorage.getItem(formDraftScope + rec.key) || 'null');
  } catch { words = null; }
  if (!words || typeof words !== 'object') return;
  let changed = false;
  for (const el of formDraftFields(rec)) {
    const value = words[formDraftId(el)];
    if (value === undefined) continue;
    if (el.type === 'checkbox') {
      if (typeof value === 'boolean' && el.checked !== value) {
        el.checked = value; changed = true;
      }
    } else if (typeof value === 'string' && el.value !== value
        && (el.tagName !== 'SELECT'
          || [...el.options].some((o) => o.value === value))) {
      el.value = value; changed = true;
    }
  }
  if (changed) rec.onRestore?.();
}

/* RAA seam: a workspace whose unsaved draft the person confirmed
   discarding on tab close must forget its kept words too.
   Otherwise reopening resurrects the discarded prompt, marks the
   fresh workspace dirty again, and every close asks forever
   (measured: image prompt discarded, Write mode reopened Create
   dirty, Delete raised the confirm instead of closing, and the
   main Chat composer stayed unreachable behind it). Only drafts
   flagged data-workspace-draft are forgotten — always-visible
   search/filter words (Round Y) still survive close/reopen. */
export function discardWorkspaceFormDrafts(mount) {
  if (!mount || !formDraftScope) return;
  for (const rec of [...formDraftRoots]) {
    if (!mount.contains(rec.root)) continue;
    const flagged = rec.root.closest('[data-workspace-draft="true"]')
      || rec.root.querySelector('[data-workspace-draft="true"]');
    if (!flagged) continue;
    try { localStorage.removeItem(formDraftScope + rec.key); } catch {}
    formDraftRoots.delete(rec);
  }
  // RAC-D: extra drafts (poster page, motion steps) follow the
  // same confirmed-discard rule, or they resurrect on reopen.
  for (const [root, keys] of [...extraDraftRoots]) {
    if (!mount.contains(root)) continue;
    const flagged = root.closest('[data-workspace-draft="true"]')
      || root.querySelector('[data-workspace-draft="true"]');
    if (!flagged) continue;
    for (const key of keys.keys()) {
      try { localStorage.removeItem(formDraftScope + key); } catch {}
    }
    extraDraftRoots.delete(root);
  }
}

/* RAB-D: some surfaces replace their words without typing —
   a diagram template/open/import, a motion template, a save.
   The kept draft must follow what is on screen, or reload
   resurrects the replaced words the person already confirmed
   discarding. Callers sync after such a programmatic change;
   an emptied/default form forgets its draft (saveFormDraft). */
export function syncFormDraft(root) {
  for (const rec of formDraftRoots) {
    if (rec.root === root) saveFormDraft(rec);
  }
}

/* RAB-D: words that just became a saved record (a diagram
   saved/opened from Sangam) are no longer a draft — keeping
   them would resurrect them as unsaved work after reload. */
export function forgetFormDraft(root) {
  if (!formDraftScope) return;
  for (const rec of formDraftRoots) {
    if (rec.root !== root) continue;
    try { localStorage.removeItem(formDraftScope + rec.key); } catch {}
  }
}

export function wireFormDraft(root, key, { onRestore, only, max } = {}) {
  if (!root || root.dataset.formDraftWired) return;
  root.dataset.formDraftWired = key;
  const rec = { root, key, onRestore, only, max, restoredFor: null };
  formDraftRoots.add(rec);
  root.addEventListener('input', () => saveFormDraft(rec));
  root.addEventListener('change', () => saveFormDraft(rec));
  // A successful submit resets the form; the kept words have
  // become a record, so forget them instead of resurrecting
  // them on the next visit.
  root.addEventListener('reset', () => {
    if (!formDraftScope) return;
    try { localStorage.removeItem(formDraftScope + key); } catch {}
  });
  restoreFormDraft(rec);
}

/* RAC-D: some kept work is not form fields — a poster page
   (design JSON + name) and motion storyboard steps (dynamic
   rows) vanished on reload while the words beside them were
   kept. Extra drafts share the account scope, the confirmed-
   discard forget above, and restore-on-account-init; callers
   validate the shape and only restore over a pristine page.
   saveExtraDraft returns false when nothing was kept (no
   account yet, too large, storage full) so the caller can
   keep warning on unload instead of promising a restore. */
export function readExtraDraft(key) {
  if (!formDraftScope) return null;
  try {
    return JSON.parse(localStorage.getItem(formDraftScope + key) || 'null');
  } catch { return null; }
}

export function saveExtraDraft(key, value, max = 2000000) {
  if (!formDraftScope) return false;
  try {
    if (value == null) {
      localStorage.removeItem(formDraftScope + key);
      return true;
    }
    const raw = JSON.stringify(value);
    if (raw.length > max) {
      localStorage.removeItem(formDraftScope + key);
      return false;
    }
    localStorage.setItem(formDraftScope + key, raw);
    return true;
  } catch { return false; }
}

export function wireExtraDraft(root, key, onRestore) {
  if (!root) return;
  if (!extraDraftRoots.has(root)) extraDraftRoots.set(root, new Map());
  extraDraftRoots.get(root).set(key, onRestore);
  if (formDraftScope) onRestore?.(readExtraDraft(key));
}
