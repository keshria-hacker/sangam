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

// FIX6-CHAT: multi-browser-tab draft merge. The snapshot used to be
// replaced wholesale from one tab's in-memory list, so a tab opened
// earlier erased drafts another tab typed meanwhile (last-writer-
// wins). Each scope (main, or one workspace chat) now merges against
// what this tab last knew (its baseline): entries this tab never saw
// are kept, an unchanged stale copy never reverts a newer one, a
// same-chat conflict keeps both tabs' words, and deletions leave a
// tombstone so a stale tab cannot resurrect sent words. Versions and
// tombstones ride in the same version-1 snapshot as optional fields
// older code ignores.
const writerId = Math.random().toString(36).slice(2, 10);
let lastStamp = 0;
const baselines = new Map(); // scope -> Map(idKey -> {text, t})
let storageListenerInstalled = false;

function stamp() {
  lastStamp = Math.max(Date.now(), lastStamp + 1);
  return lastStamp;
}

const idKey = (id) => (id === null ? '' : id);
const workspaceScope = (tabId, chatId) => `ws:${tabId}:${chatId ?? ''}`;

function validMeta(entries) {
  if (!Array.isArray(entries)) return [];
  const valid = entries.filter((entry) => Array.isArray(entry) && entry.length === 4
    && typeof entry[0] === 'string' && entry[0].length <= 160
    && (entry[1] === null || (typeof entry[1] === 'string' && entry[1].length <= 128))
    && Number.isFinite(entry[2]) && entry[2] > 0
    && typeof entry[3] === 'string' && entry[3].length <= 64);
  return capMeta(valid);
}

// RAW-B read-back + RAY-B write paths: keep the 128 newest
// rows by time wherever they sit — slicing the last 128
// dropped a newest-at-front version/tombstone, so its draft
// counted as age 0 and evicted first, or sent words could
// be resurrected by a stale tab. RAZ-B: duplicate rows for
// one draft (two tabs wrote the same scope) collapse to
// their newest first — duplicates ate the cap and pushed a
// unique draft's only row out.
function capMeta(entries) {
  const newest = new Map();
  entries.forEach((entry, index) => {
    const key = entry[0] + '\0' + idKey(entry[1]);
    const kept = newest.get(key);
    if (!kept || entry[2] >= kept[0][2]) {
      newest.set(key, [entry, index]);
    }
  });
  const unique = [...newest.values()]
    .sort((a, b) => a[1] - b[1]);
  if (unique.length <= 128) {
    return unique.map(([entry]) => entry);
  }
  return unique
    .sort((a, b) => b[0][2] - a[0][2] || b[1] - a[1])
    .slice(0, 128).sort((a, b) => a[1] - b[1])
    .map(([entry]) => entry);
}

function metaFor(entries, scope) {
  const map = new Map();
  for (const [entryScope, id, t, writer] of entries || []) {
    // RAZ-B: the newest row wins wherever it sits — an
    // older duplicate listed last read the newest draft
    // as old (evicted first) and its tombstone as older
    // than the sent draft (resurrected by a stale tab).
    if (entryScope === scope
        && t >= (map.get(idKey(id))?.t || 0)) {
      map.set(idKey(id), { t, writer });
    }
  }
  return map;
}

function rememberBaseline(scope, drafts, versions) {
  const meta = metaFor(versions, scope);
  baselines.set(scope, new Map(drafts.map(([id, text]) => [
    idKey(id), { text, t: meta.get(idKey(id))?.t || 0 },
  ])));
}

function validDrafts(drafts, meta = null, protect = null) {
  if (!Array.isArray(drafts)) return null;
  // RAN-B: over the cap used to read back as ZERO drafts (and
  // saving over the cap saved nothing) — every typed prompt
  // lost. Keep the newest, like pending submissions already do.
  const valid = drafts.filter((entry) => Array.isArray(entry) && (entry.length === 2 || entry.length === 3)
    && (entry[0] === null || (typeof entry[0] === 'string' && entry[0].length <= 128))
    && typeof entry[1] === 'string' && entry[1].length > 0);
  // RBA-B: duplicate rows for one draft (two tabs wrote
  // the same scope) ate the 32 cap and evicted a unique
  // draft — collapse to one row per draft, last text wins
  // (the merge below already reads duplicates that way).
  const unique = [...new Map(valid.map(
    (entry) => [idKey(entry[0]), entry])).values()];
  const mapped = unique.map(([id, text, policy]) => {
    const skipModelTools = policy?.skipModelTools === true;
    const toolNames = readModelToolSelection(policy?.toolNames);
    const webSearch = typeof policy?.webSearch === 'boolean' ? policy.webSearch : undefined;
    return skipModelTools || toolNames !== null || webSearch !== undefined
      ? [id, text, { skipModelTools, toolNames, ...(webSearch !== undefined ? { webSearch } : {}) }] : [id, text];
  });
  // RAV-B: the caps evicted from the FRONT of the list, but
  // the newest typed draft can sit at the front (it replaced
  // the oldest entry — the RAU-B save shape), so reading a
  // stored snapshot back after reload lost exactly the
  // newest words. Evict the OLDEST by version time instead
  // (unknown time counts oldest, front first among equals;
  // entries being saved now are protected outright).
  const ageOf = (entry) => (protect?.has(idKey(entry[0]))
    ? Infinity : meta?.get(idKey(entry[0]))?.t || 0);
  const evictOldest = () => {
    let oldest = -1;
    for (const [index, entry] of mapped.entries()) {
      if (ageOf(entry) === Infinity) continue;
      if (oldest < 0 || ageOf(entry) < ageOf(mapped[oldest])) {
        oldest = index;
      }
    }
    if (oldest < 0) return false;
    mapped.splice(oldest, 1);
    return true;
  };
  while (mapped.length > MAX_DRAFTS && evictOldest()) { /* cap */ }
  // RAO-B: a snapshot over the storage cap read back as zero
  // drafts. Keep the newest that fit, never none.
  while (mapped.length > 1
      && mapped.reduce((sum, [, text]) => sum + text.length, 0)
        > MAX_STORAGE_LENGTH - 100_000) {
    if (!evictOldest()) break;
  }
  return mapped;
}

function validPolicy(policy) {
  const skipModelTools = policy?.skipModelTools === true;
  const toolNames = readModelToolSelection(policy?.toolNames);
  const webSearch = typeof policy?.webSearch === 'boolean' ? policy.webSearch : undefined;
  return skipModelTools || toolNames !== null || webSearch !== undefined
    ? { skipModelTools, toolNames, ...(webSearch !== undefined ? { webSearch } : {}) } : undefined;
}

function validPending(entries) {
  // FIX6-CHAT: an over-long list kept nothing at all; keep the newest.
  if (!Array.isArray(entries)) return [];
  // RAO-B: filter first, then cap — slicing first let invalid
  // newest entries push a valid submitted prompt out.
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
  // RBA-B: duplicate rows for one submission ate the 64
  // cap and pushed a unique submitted prompt out.
  return [...new Map(valid.map(
    (entry) => [entry[1], entry])).values()].slice(-64);
}

function parseSnapshot(raw) {
  try {
    if (!raw) return null; // RAO-B: over-cap salvages, not zero
    const saved = JSON.parse(raw);
    // RAV-B: version meta first, so the read-back caps know
    // which draft is newest wherever it sits in its list.
    const draftVersions = validMeta(saved?.draftVersions);
    const drafts = saved?.version === 1
      ? validDrafts(saved.drafts, metaFor(draftVersions, 'main'))
      : null;
    if (!drafts) return null;
    const workspaces = new Map();
    if (Array.isArray(saved.workspaces)) {
      for (const entry of saved.workspaces) {
        if (!Array.isArray(entry) || entry.length !== 3) continue;
        const [tabId, chatId, entries] = entry;
        const valid = validDrafts(entries, metaFor(
          draftVersions, workspaceScope(tabId, chatId)));
        if (typeof tabId === 'string' && WORKSPACE_ID.test(tabId)
          && (chatId === null || (typeof chatId === 'string' && CHAT_ID.test(chatId))) && valid?.length) {
          // FIX6-CHAT: keyed by workspace AND chat — two browser tabs
          // can hold the same workspace id on different chats, and
          // keying by workspace alone let one erase the other's.
          // RBA-B: a duplicate row for the same scope (two
          // tabs wrote it) overwrote the first row whole,
          // losing drafts only that row held — merge by
          // draft, last text wins, caps re-applied.
          const scope = workspaceScope(tabId, chatId);
          const prior = workspaces.get(scope);
          const drafts = prior
            ? validDrafts([...prior.drafts, ...valid],
              metaFor(draftVersions, scope)) : valid;
          if (drafts?.length) {
            workspaces.set(scope, { tabId, chatId, drafts });
          }
        }
      }
      // RAO-B: cap after filtering, keeping the newest scopes.
      // RAX-B: evict the scope whose newest draft is oldest
      // by version time — deleting the first scopes dropped
      // a newest-at-front workspace draft whole.
      while (workspaces.size > MAX_DRAFTS * 2) {
        let oldestScope = null;
        let oldestT = Infinity;
        for (const [scope, entry] of workspaces) {
          const meta = metaFor(draftVersions, scope);
          const t = Math.max(0, ...entry.drafts.map(
            ([id]) => meta.get(idKey(id))?.t || 0));
          if (t < oldestT) { oldestT = t; oldestScope = scope; }
        }
        if (!oldestScope) break;
        workspaces.delete(oldestScope);
      }
    }
    return { drafts, workspaces, interrupted: validInterrupted(saved.interrupted),
      pending: validPending(saved.pending),
      draftVersions,
      draftTombstones: validMeta(saved.draftTombstones) };
  } catch {
    return null;
  }
}

function emptySnapshot() {
  return { drafts: [], workspaces: new Map(), interrupted: [], pending: [],
    draftVersions: [], draftTombstones: [] };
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
    // FIX6-CHAT: no unconditional rewrite — it could clobber a draft
    // another browser tab saved between our read and write. A draft
    // typed in another tab also reaches this tab live (storage
    // event), instead of only after a reload.
    rememberBaseline('main', saved.drafts, saved.draftVersions);
    if (!storageListenerInstalled && typeof window !== 'undefined'
        && typeof window.addEventListener === 'function') {
      storageListenerInstalled = true;
      window.addEventListener('storage', (event) => {
        // FIX11-CHAT: opt-out / sign-out in another tab removes the
        // snapshot and flips the preference — this tab kept saving
        // and resurrected recoverable text after the opt-out.
        if (event.key === preferenceKey && event.newValue === 'disabled') {
          enabled = false; baselines.clear(); return;
        }
        if (!enabled) return;
        if (event.key === storageKey && !event.newValue) {
          enabled = false; baselines.clear(); return;
        }
        if (event.key !== storageKey || !event.newValue) return;
        const next = parseSnapshot(event.newValue);
        if (next) {
          document.dispatchEvent(new CustomEvent(
            'sangam:chat-drafts-restored', { detail: next.drafts }));
        }
      });
    }
    document.dispatchEvent(new CustomEvent('sangam:chat-drafts-restored', { detail: saved.drafts }));
  }
}

// FIX17-E2E: guard the restore ordering — if the chat listener
// is wired after initDraftRecovery dispatched (re-init paths),
// the event is missed; chat init also pulls the snapshot.
export function readRecoverableDrafts() {
  if (!enabled || !storageKey) return [];
  return readSnapshot()?.drafts || [];
}

// FIX50-E/RW-B: a stored draft was never shown after reload when
// boot landed elsewhere (new chat, or the remembered chat) — the
// words only returned on manual reopen, breaking the "Recover
// Chat drafts on reload" promise. Boot reopens wherever the
// newest draft lives, new chat (chatId null) included; deciding
// from storage, not composer timing, closes the restore race.
function newestDraft(savedOnly) {
  if (!enabled || !storageKey) return null;
  const saved = readSnapshot();
  if (!saved) return null;
  const versions = metaFor(saved.draftVersions, 'main');
  let best = null;
  let bestT = -1;
  for (const [id] of saved.drafts) {
    if (id !== null && !CHAT_ID.test(id)) continue;
    if (savedOnly && id === null) continue;
    const t = versions.get(idKey(id))?.t || 0;
    if (t >= bestT) { best = { chatId: id }; bestT = t; }
  }
  // RY-H marker wins unless a saved draft is newer.
  const markerT = versions.get('')?.t || 0;
  if (!savedOnly && best?.chatId !== null && markerT > 0 && markerT > bestT) {
    return { chatId: null };
  }
  return best;
}

// RY-H: explicit New Chat is the newest draft home.
export function markExplicitNewChat() {
  if (!enabled || !storageKey) return;
  const saved = readSnapshot();
  if (!saved) return;
  const versions = metaFor(saved.draftVersions, 'main');
  const newest = Math.max(0, ...[...versions.values()].map((v) => v.t));
  const t = Math.max(stamp(), newest + 1);
  lastStamp = Math.max(lastStamp, t);
  saved.draftVersions = capMeta([
    ...(saved.draftVersions || []).filter(
      ([scope, id]) => !(scope === 'main' && id === null)),
    ['main', null, t, writerId],
  ]);
  writeSnapshot(saved);
}

// Opening a saved chat clears the marker (RY-H).
export function clearExplicitNewChatMarker() {
  if (!enabled || !storageKey) return;
  const saved = readSnapshot();
  if (!saved || saved.drafts.some(([id]) => id === null)) return;
  const before = saved.draftVersions || [];
  saved.draftVersions = before.filter(
    ([scope, id]) => !(scope === 'main' && id === null));
  if (saved.draftVersions.length === before.length) return;
  writeSnapshot(saved);
}

export function readNewestRecoverableDraft() {
  return newestDraft(false);
}

export function readRecoverableDraftChatId() {
  return newestDraft(true)?.chatId ?? null;
}

export function getDraftRecoveryPreference() {
  return { available: Boolean(storageKey), enabled };
}

function writeSnapshot(saved, protectScope = null,
  protectKeys = null) {
  const { drafts, workspaces, interrupted, pending,
    draftVersions, draftTombstones } = saved;
  const build = () => {
    const entries = [...workspaces.values()]
      .map((entry) => [entry.tabId, entry.chatId, entry.drafts]);
    return JSON.stringify({ version: 1, drafts,
      ...(entries.length ? { workspaces: entries } : {}),
      ...(interrupted?.length ? { interrupted } : {}),
      ...(pending?.length ? { pending } : {}),
      ...(draftVersions?.length ? { draftVersions } : {}),
      ...(draftTombstones?.length ? { draftTombstones } : {}) });
  };
  let snapshot = build();
  // RAS-B: the cap was per-kind — a snapshot full of large
  // pending prompts refused the newest typed draft (and the
  // mirror shapes), so the newest words were the ones lost.
  // Evict the largest oldest entry across every kind until it
  // fits; a kind's last (newest) entry is never evicted, so a
  // save that still cannot fit refuses honestly instead of
  // silently dropping the words it was asked to keep.
  while (snapshot.length > MAX_STORAGE_LENGTH) {
    // RAU-B: the newest typed draft can sit at the FRONT of
    // its list (it replaced the oldest entry), and the old
    // front-only eviction dropped exactly those words while
    // the save still said yes. Candidates are the oldest
    // UNPROTECTED entry of each kind/scope; the entry being
    // saved now is never a candidate, wherever it sits, and
    // a pending/interrupted newest is never evicted either.
    const candidates = [];
    // RAX-B: a submitted pending/interrupted prompt is its
    // only copy and carries no timestamp — age 0 evicted it
    // before much older timestamped drafts. It evicts only
    // after draft candidates (oldest first within its kind).
    if (pending?.length > 1) {
      candidates.push(['pending', 0, pending[0], Infinity]);
    }
    if (interrupted?.length > 1) {
      candidates.push(['interrupted', 0, interrupted[0], Infinity]);
    }
    const draftCandidate = (scope, list) => {
      // RAW-B: oldest unprotected is the candidate, not
      // the first (newest-at-front was evicted instead).
      const meta = metaFor(draftVersions, scope);
      let index = -1;
      let age = Infinity;
      list.forEach((entry, i) => {
        if (protectScope === scope
            && protectKeys?.has(idKey(entry[0]))) return;
        const t = meta.get(idKey(entry[0]))?.t || 0;
        if (t < age) { age = t; index = i; }
      });
      if (index >= 0) {
        candidates.push([scope, index, list[index], age]);
      }
    };
    draftCandidate('main', drafts);
    for (const [scope, entry] of workspaces) {
      draftCandidate(scope, entry.drafts);
    }
    if (!candidates.length) return false;
    // Oldest words go first (largest first among equals), so
    // a newer large draft is never traded for an older one.
    candidates.sort((a, b) => (a[3] || 0) - (b[3] || 0)
      || JSON.stringify(b[2]).length
        - JSON.stringify(a[2]).length);
    const [kind, index] = candidates[0];
    if (kind === 'pending') pending.splice(index, 1);
    else if (kind === 'interrupted') interrupted.splice(index, 1);
    else if (kind === 'main') drafts.splice(index, 1);
    else {
      const entry = workspaces.get(kind);
      entry.drafts.splice(index, 1);
      if (!entry.drafts.length) workspaces.delete(kind);
    }
    snapshot = build();
  }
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
  if (!Array.isArray(entries)) return [];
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
  // RBA-B: duplicate rows for one interrupted reply ate
  // the 32 cap and pushed a unique reply out. A saved chat
  // is keyed by chat id alone, a no-chat reply by its tab.
  return [...new Map(valid.map((entry) => [
    entry[0] ?? `tab:${entry[1].tabId}`, entry])).values()]
    .slice(-MAX_DRAFTS);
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
    (entry) => !interruptedKeyMatches(entry, chatId, clean[1].tabId)), clean]
    .slice(-MAX_DRAFTS);
  // RAP-B: a dozen large interrupted replies filled the
  // snapshot and the newest save silently refused, keeping
  // only the oldest. Drop the oldest until it fits, like
  // drafts — the newest is never the one lost.
  while (!writeSnapshot(saved) && saved.interrupted.length > 1) {
    saved.interrupted.shift();
  }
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
  // FIX6-CHAT: only the same submission replaces itself — another
  // browser tab's held prompt for the same chat is its only copy
  // until that turn succeeds, and deleting it here lost it.
  saved.pending = [...saved.pending.filter((entry) => entry[1] !== id), clean].slice(-64);
  // RAQ-B: a snapshot full of large pending prompts silently
  // refused the newest save, keeping only the oldest (the
  // interrupted-reply shape RAP-B fixed). Drop the oldest
  // pending entries until it fits — newest is never lost.
  while (!writeSnapshot(saved) && saved.pending.length > 1) {
    saved.pending.shift();
  }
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
  // RAV-B: entries being saved now are protected from the
  // caps wherever they sit; the merge/write caps below still
  // evict older stored words first.
  const incoming = [...drafts].filter(([, text]) => text.length > 0);
  const entries = validDrafts(incoming, null,
    new Set(incoming.map(([id]) => idKey(id))));
  const saved = readSnapshot();
  if (!entries || !saved) return false;
  if (workspace) {
    const { tabId, chatId } = workspace;
    if (!WORKSPACE_ID.test(tabId) || (chatId !== null && !CHAT_ID.test(chatId))) return false;
  }
  // FIX6-CHAT: merge with the stored list instead of replacing it
  // (see the baseline note at the top). Unknown entries belong to
  // another browser tab and are kept; only entries this tab knew
  // and no longer lists count as this tab's deletions.
  const scope = workspace ? workspaceScope(workspace.tabId, workspace.chatId) : 'main';
  const storedList = workspace
    ? saved.workspaces.get(scope)?.drafts || [] : saved.drafts;
  const baseline = baselines.get(scope) || new Map();
  const versions = metaFor(saved.draftVersions, scope);
  const tombstones = metaFor(saved.draftTombstones, scope);
  const merged = new Map(storedList.map((entry) => [idKey(entry[0]), entry]));
  const incomingKeys = new Set();
  const conflicts = new Map();
  for (let entry of entries) {
    const key = idKey(entry[0]);
    incomingKeys.add(key);
    const base = baseline.get(key);
    const stored = merged.get(key);
    const tomb = tombstones.get(key);
    if (tomb && base && entry[1] === base.text && base.t <= tomb.t) {
      merged.delete(key); // sent/cleared elsewhere; do not resurrect
      continue;
    }
    if (base?.otherText && entry[1] !== base.text
        && entry[1].startsWith(base.incomingText)
        && !entry[1].includes(base.otherText)) {
      // This tab kept typing its half of an earlier conflict; the
      // other tab's half stays appended instead of vanishing on the
      // next snapshot.
      conflicts.set(key, { incomingText: entry[1], otherText: base.otherText });
      entry = entry.length === 3
        ? [entry[0], `${entry[1]}\n\n${base.otherText}`, entry[2]]
        : [entry[0], `${entry[1]}\n\n${base.otherText}`];
      merged.set(key, entry);
      continue;
    }
    if (stored && base && entry[1] === base.text && stored[1] !== base.text) {
      continue; // unchanged stale copy; the newer stored words win
    }
    if (stored && base && entry[1] !== base.text && stored[1] !== base.text
        && stored[1] !== entry[1]) {
      // Both tabs edited the same draft: keep both sets of words
      // rather than silently losing one tab's typing.
      conflicts.set(key, { incomingText: entry[1], otherText: stored[1] });
      merged.set(key, entry.length === 3
        ? [entry[0], `${entry[1]}\n\n${stored[1]}`, entry[2]]
        : [entry[0], `${entry[1]}\n\n${stored[1]}`]);
      continue;
    }
    merged.set(key, entry);
  }
  for (const [key, base] of baseline) {
    if (incomingKeys.has(key)) continue;
    const stored = merged.get(key);
    if (stored && stored[1] !== base.text) continue; // edited elsewhere since
    merged.delete(key);
    tombstones.set(key, { t: stamp(), writer: writerId });
  }
  let list = [...merged.values()];
  // Count cap: drop the oldest entries this tab did not just write.
  while (list.length > MAX_DRAFTS) {
    let oldest = -1;
    for (const [index, entry] of list.entries()) {
      if (incomingKeys.has(idKey(entry[0]))) continue;
      if (oldest < 0 || (versions.get(idKey(entry[0]))?.t || 0)
          < (versions.get(idKey(list[oldest][0]))?.t || 0)) oldest = index;
    }
    if (oldest < 0) break;
    list = list.filter((_, index) => index !== oldest);
  }
  const apply = (next) => {
    if (!workspace) saved.drafts = next;
    else if (next.length) {
      saved.workspaces.set(scope, { tabId: workspace.tabId, chatId: workspace.chatId, drafts: next });
    } else saved.workspaces.delete(scope);
    const storedByKey = new Map(storedList.map((entry) => [idKey(entry[0]), entry]));
    saved.draftVersions = capMeta([
      ...(saved.draftVersions || []).filter(([entryScope]) => entryScope !== scope),
      ...next.map((entry) => {
        const key = idKey(entry[0]);
        const before = storedByKey.get(key);
        const known = versions.get(key);
        const t = before && before[1] === entry[1] && known ? known.t : stamp();
        return [scope, entry[0], t, writerId];
      }),
      ...(scope === 'main' && versions.has('')
        && !next.some((entry) => entry[0] === null)
        ? [['main', null, versions.get('').t, versions.get('').writer]]
        : []),
    ]);
    saved.draftTombstones = capMeta([
      ...(saved.draftTombstones || []).filter(([entryScope]) => entryScope !== scope),
      ...[...tombstones].map(([key, meta]) => [scope, key === '' ? null : key, meta.t, meta.writer]),
    ]);
  };
  // FIX4-CHAT-VOICE: one huge draft used to push the snapshot over
  // the storage cap and silently disable recovery for EVERY draft.
  // Drop the longest older entries until it fits; entries this tab
  // just wrote are dropped last.
  apply(list);
  while (!writeSnapshot(saved, scope, incomingKeys)
      && list.length > 1) {
    let longest = -1;
    for (const [index, entry] of list.entries()) {
      if (incomingKeys.has(idKey(entry[0]))) continue;
      if (longest < 0 || entry[1].length > list[longest][1].length) longest = index;
    }
    if (longest < 0) {
      longest = list.findIndex((entry) => entry !== entries.at(-1));
      if (longest < 0) break;
    }
    list = list.filter((_, index) => index !== longest);
    apply(list);
  }
  if (!writeSnapshot(saved, scope, incomingKeys)) return false;
  rememberBaseline(scope, list, saved.draftVersions);
  for (const [key, conflict] of conflicts) {
    const base = baselines.get(scope)?.get(key);
    if (base) Object.assign(base, conflict);
  }
  return true;
}

export function readWorkspaceDrafts(tabId, chatId) {
  const saved = enabled && readSnapshot();
  const scope = workspaceScope(tabId, chatId);
  const entry = saved?.workspaces.get(scope);
  if (!entry) return [];
  rememberBaseline(scope, entry.drafts, saved.draftVersions);
  return entry.drafts;
}

export function discardWorkspaceChatDrafts(tabId) {
  const saved = enabled && readSnapshot();
  if (!saved) return;
  let changed = false;
  for (const [scope, entry] of [...saved.workspaces]) {
    if (entry.tabId !== tabId) continue;
    // FIX6-CHAT: tombstone the discarded drafts so another browser
    // tab holding the same workspace cannot resurrect them.
    const tombstones = metaFor(saved.draftTombstones, scope);
    for (const [id] of entry.drafts) {
      tombstones.set(idKey(id), { t: stamp(), writer: writerId });
    }
    saved.draftTombstones = capMeta([
      ...(saved.draftTombstones || []).filter(([entryScope]) => entryScope !== scope),
      ...[...tombstones].map(([key, meta]) => [scope, key === '' ? null : key, meta.t, meta.writer]),
    ]);
    saved.workspaces.delete(scope);
    baselines.delete(scope);
    changed = true;
  }
  if (changed) writeSnapshot(saved);
}

export function setDraftRecoveryEnabled(next) {
  if (!storageKey) return false;
  try {
    if (next) {
      localStorage.setItem(preferenceKey, 'enabled');
      enabled = true;
      const saved = readSnapshot();
      if (!saved) {
        enabled = false;
        return false;
      }
      rememberBaseline('main', saved.drafts, saved.draftVersions);
    } else {
      localStorage.setItem(preferenceKey, 'disabled');
      localStorage.removeItem(storageKey);
      sessionStorage.removeItem(storageKey);
      enabled = false;
      baselines.clear();
    }
    return true;
  } catch {
    return false;
  }
}

// RAC judge: sign-out clears every saved draft, not only the
// visible composer — the warning must know about all of them.
export function hasSavedDraftsForLogout() {
  if (!storageKey) return false;
  const saved = readSnapshot();
  return Boolean(saved && (saved.drafts.length || saved.pending.length
    || saved.interrupted.length
    || [...saved.workspaces.values()].some((w) => w.drafts.length)));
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
    baselines.clear();
    return true;
  } catch {
    return false;
  }
}
