/**
 * Browser-like tabs (mount-once): pinned Chat, destination pages with
 * sub-tabs, feature tabs straight to one tool. Views mount once and
 * hide/show, so state survives switches; old ids resolve via
 * LEGACY_MAP; the "+" picker lists features by destination.
 */
import { getApiBaseUrl } from '../../shared/http.js';
import { showToast } from '../../shared/toast.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { getSetting, setSetting } from '../../shared/settings_store.js';
import { validArtifactId, validArtifactRevisionId } from '../../shared/artifact_ids.js';
import { getActiveJobs, stopJob } from '../../core/jobs.js';
import {
  getActiveChatId, getMaxTokens, getReasoningEffort, getSelectedModel, getTemperature, subscribeActiveChatId,
} from '../../core/state.js';
import { getMode, getPinnedSampling, isChatPreset, validatedTuneValues } from '../composer/popovers.js';
import {
  discardWorkspaceChatDrafts, readWorkspaceDrafts,
} from '../chat/draft_recovery.js';
// RK-E: document_drafts.js lazy-loads in closeTabs (only use here).
import { resolveFeature, getFeatureRenderer, featuresByGroup, GROUP_LABELS, prefetchFeature, loadFeatureDescriptions } from './features.js';
// FIX10-PERF: shared/surface.js dynamic-imports in mountTab (awaited
// before render, so its observer precedes first paint).
import { t as tr } from '../../shared/i18n.js';
import { escapeHtml } from '../../shared/utils.js';
import {
  overlayHistoryBack, popOverlayHistory, pushOverlayHistory,
} from '../../shared/focus_trap.js';

/**
 * Destination pages (rail navigation + whole-page tabs). Chat is the pinned
 * main tab and is NOT in this map. Feature tabs go finer: one per section.
 *
 * REF-10 (D-REF-16-A / OQ-1): Overview is a visible rail entry again —
 * it is the front door (recent chats/jobs, suggestions, setup banner) and
 * the wizard's "Look around first" landing target.
 */
const TOOL_DEFS = {
  home:      { title: 'Overview', i18nKey: 'overview',  icon: 'fa-house', desc: 'Continue where you left off, and see what is ready.' },
  work:      { title: 'Work', i18nKey: 'work',      icon: 'fa-briefcase',            desc: 'Agents, code, workflows, and everything they did.' },
  create:    { title: 'Create', i18nKey: 'create',    icon: 'fa-wand-magic-sparkles', desc: 'Make things: documents, images, audio and web pages.' },
  knowledge: { title: 'Knowledge', i18nKey: 'knowledge', icon: 'fa-brain',               desc: 'Your own material — memories, files, research, projects, notebooks.' },
  library:   { title: 'Library', i18nKey: 'library',   icon: 'fa-book',               desc: 'Reusable tools — skills, tool servers, extensions and prompts.' },
  settings:  { title: 'Settings', i18nKey: 'settings',  icon: 'fa-gear',               desc: 'How Sangam looks and works, your models and devices.' },
};

/** Old tab ids that are NOT feature ids: destination + section deep links. */
const ALIASES = {
  learn:     { dest: 'knowledge', section: 'study' },
  analytics: { dest: 'settings',  section: 'usage' },
};

/** Section activators registered by destination modules on render:
 *  dest -> fn(section) that switches/ scrolls to the section. */
const sectionActivators = new Map();
export function registerSectionActivator(dest, owner, fn) {
  if (owner.isConnected) sectionActivators.set(dest, { owner, fn });
}

function resolveTool(tool) {
  if (Object.hasOwn(TOOL_DEFS, tool)) return { dest: tool, section: null };
  if (Object.hasOwn(ALIASES, tool)) return { ...ALIASES[tool] };
  return null;
}

export function whenSectionReady(tabId, select) {
  const tab = openTabs.find((item) => item.id === tabId);
  if (!tab) return;
  clearTimeout(tab.sectionTimer);
  cancelAnimationFrame(tab.sectionTimer);
  let attempts = 0;
  const attempt = () => {
    const mount = document.getElementById(`tabbody-${tabId}`);
    if (!mount || activeTabId !== tabId || !openTabs.includes(tab)) return;
    if (select(mount)) return;
    // FIX3-SCREENS-SMOOTH: poll per frame first. The old 120ms
    // timer let the destination paint its default section (Graph)
    // for several frames before the requested section (Files)
    // activated — a visible wrong-screen flash and CLS 0.30 on
    // phones. Frame polling activates before the next paint in
    // the common case; the timer remains for slow async renders.
    if (++attempts <= 60) tab.sectionTimer = requestAnimationFrame(attempt);
    else if (attempts <= 85) tab.sectionTimer = setTimeout(attempt, 120);
  };
  attempt();
}

/** Activate a section inside an already-shown destination (polls briefly
 *  for async renders, then falls back to known section-button attributes). */
function activateSection(tabId, dest, section) {
  if (!section) return;
  whenSectionReady(tabId, (mount) => {
    const activator = sectionActivators.get(dest);
    if (activator && mount.contains(activator.owner)) {
      try { activator.fn(section); } catch {}
      return true;
    }
    for (const attr of ['data-libtab', 'data-knsection']) {
      const btn = mount.querySelector(`[${attr}="${CSS.escape(section)}"]`);
      if (btn) { btn.click(); return true; }
    }
    return false;
  });
}

/** Show a destination and, if given, its section. */
export function showToolSection(dest, section) {
  if (dest === 'work' || dest === 'create') {
    const track = dest === 'create' && section === 'media-track';
    const id = track ? 'media' : dest === 'create' && section === 'pipeline' ? 'studio' : section;
    const feature = resolveFeature(`${dest}.${id}`);
    const tabId = showTool(feature?.id || dest);
    if (track) whenSectionReady(tabId, (mount) => {
      const gallery = mount.querySelector('[data-mj-gallery]');
      gallery?.scrollIntoView({ block: 'start' });
      return Boolean(gallery);
    });
    return tabId;
  }
  const tabId = showTool(dest);
  activateSection(tabId, dest, section);
  return tabId;
}

const openTabs = []; // [{ id, tool, title, icon, mounted }]
let activeTabId = 'main';
let renderers = {};
let sessionKey = null;
let rememberWorkspaces = false;
let restoring = false;
let rememberedChatId = null;
const MAX_SAVED_TABS = 32;
const MAX_SAVED_WORKSPACE_LENGTH = 16_384;
const DOCUMENTS_FEATURE = 'create.documents';
const CHAT_WORKSPACE = 'chat-workspace';
const CHAT_ATTACHMENT_WORKSPACE = 'chat-attachment';
const DEFAULT_CHAT = { id: 'main', title: 'Chat', pinned: true };
const splitViews = new Set([
  DOCUMENTS_FEATURE, 'library.templates', 'library.skills', CHAT_WORKSPACE, CHAT_ATTACHMENT_WORKSPACE,
  'knowledge', 'work', 'knowledge.projects', 'knowledge.files', 'knowledge.research',
  'settings.models', 'work.artifacts',
  'library', 'create', 'settings',
]);
const wideWorkspace = matchMedia('(min-width: 1120px)');
let besideTabId = null;

// P38-ARTIFACT-PANEL: the beside pane is the side panel. Preferences
// are plain Appearance settings (persisted, resettable); dragging the
// divider writes panelWidth back through the same store.
const panelSide = () => (getSetting('panelSide') === 'left' ? 'left' : 'right');
// P51B11-C: the grid mirrors in RTL, so a "right" panel physically
// sits left (and vice versa). Divider drag/arrow maths must use the
// physical side or they run backwards in Urdu/Arabic (measured:
// mouse +80px moved the divider -80px, both panel sides).
const panelPhysicallyLeft = () => (panelSide() === 'left')
  !== (document.documentElement.dir === 'rtl');
const panelShare = () => {
  const value = Number(getSetting('panelWidth'));
  return Number.isFinite(value) ? Math.min(70, Math.max(30, Math.round(value))) : 50;
};
const panelByDefault = () => getSetting('artifactOpenMode') !== 'tab';

function supportsSplit(tab) {
  if (tab === DEFAULT_CHAT) return Boolean($('#workspaceViews'));
  return splitViews.has(tab?.featId || tab?.tool) || Boolean(tab?.featId && splitViews.has(resolveFeature(tab.featId)?.dest));
}

function splitTab(id) {
  return id === 'main' ? DEFAULT_CHAT : openTabs.find((tab) => tab.id === id);
}

function panelFor(id) {
  return id === 'main' ? $('#chatView') : document.getElementById(`tabbody-${id}`);
}

function visibleToolTabId() {
  return activeTabId === 'main' ? besideTabId : activeTabId;
}
const CHAT_ID = /^[a-f0-9]{12}$/;
const MODEL_ID = /^[^"\\\x00-\x1f]{1,128}$/;

function validatedAttachment(value) {
  if (!value || typeof value !== 'object') return null;
  const { chatId, messageId, attachmentId, kind } = value;
  if (![chatId, messageId, attachmentId].every((id) => typeof id === 'string' && CHAT_ID.test(id))) return null;
  return { chatId, messageId, attachmentId, kind: kind === 'image' || kind === 'audio' ? kind : 'file' };
}

function saveWorkspaceSession() {
  if (!sessionKey || !rememberWorkspaces || restoring) return;
  try {
    const tabs = openTabs.slice(0, MAX_SAVED_TABS);
    const pinned = tabs.filter((tab) => tab.pinned).map((tab) => tab.id);
    const instances = tabs.map((tab) => tab.instance || 0);
    const artifacts = tabs.map((tab) => validArtifactId(tab.artifactId) ? tab.artifactId : null);
    const documentRevisions = tabs.map((tab) => tab.revisionId || null);
    const attachments = tabs.map((tab) => tab.attachment || null);
    const chats = tabs.map((tab) => tab.tool === CHAT_WORKSPACE && CHAT_ID.test(tab.chatId) ? tab.chatId : null);
    const models = tabs.map((tab) => typeof tab.modelId === 'string' && MODEL_ID.test(tab.modelId) ? tab.modelId : null);
    const tuning = tabs.map((tab) => validatedTuneValues(tab.tune));
    const modes = tabs.map((tab) => tab.tool === CHAT_WORKSPACE && isChatPreset(tab.taskMode) && tab.taskMode !== 'chat' ? tab.taskMode : null);
    const chatId = activeTabId === 'main' || besideTabId === 'main' ? getActiveChatId() || rememberedChatId : null;
    localStorage.setItem(sessionKey, JSON.stringify({
      version: 1,
      tabs: tabs.map((tab) => tab.featId || tab.tool),
      active: activeTabId,
      ...(pinned.length ? { pinned } : {}),
      ...(instances.some(Boolean) ? { instances } : {}),
      ...(artifacts.some(Boolean) ? { artifacts } : {}),
      ...(documentRevisions.some(Boolean) ? { documentRevisions } : {}),
      ...(attachments.some(Boolean) ? { attachments } : {}),
      ...(chats.some(Boolean) ? { chats } : {}),
      ...(models.some(Boolean) ? { models } : {}),
      ...(tuning.some(Boolean) ? { tuning } : {}),
      ...(modes.some(Boolean) ? { modes } : {}),
      ...(typeof chatId === 'string' && CHAT_ID.test(chatId) ? { chatId } : {}),
      ...(besideTabId === 'main' || tabs.some((tab) => tab.id === besideTabId) ? { beside: besideTabId } : {}),
    }));
  } catch {
    rememberWorkspaces = false;
    showToast({ type: 'error', title: 'Could not remember workspaces', message: 'Browser storage is unavailable. Your open workspaces are still available this session.' });
  }
}

/** Call only after authentication, before asynchronous application startup. */
export function restoreWorkspaceSession(username) {
  if (sessionKey || typeof username !== 'string' || !username) return;
  sessionKey = `sangam:workspaces:${encodeURIComponent(getApiBaseUrl())}:${encodeURIComponent(username)}`;
  let saved;
  try {
    const raw = localStorage.getItem(sessionKey);
    if (!raw || raw.length > MAX_SAVED_WORKSPACE_LENGTH) return;
    saved = JSON.parse(raw);
  } catch { return; }
  if (saved?.version !== 1 || !Array.isArray(saved.tabs) || saved.tabs.length > MAX_SAVED_TABS) return;
  rememberWorkspaces = true;
  if ((saved.active === 'main' || saved.beside === 'main') && typeof saved.chatId === 'string' && CHAT_ID.test(saved.chatId)) {
    rememberedChatId = saved.chatId;
  }
  restoring = true;
  try {
    const instances = Array.isArray(saved.instances) && saved.instances.length === saved.tabs.length
      ? saved.instances : [];
    const artifacts = Array.isArray(saved.artifacts) && saved.artifacts.length === saved.tabs.length
      ? saved.artifacts : [];
    const documentRevisions = Array.isArray(saved.documentRevisions) && saved.documentRevisions.length === saved.tabs.length
      ? saved.documentRevisions : [];
    const attachments = Array.isArray(saved.attachments) && saved.attachments.length === saved.tabs.length
      ? saved.attachments : [];
    const chats = Array.isArray(saved.chats) && saved.chats.length === saved.tabs.length
      ? saved.chats : [];
    const models = Array.isArray(saved.models) && saved.models.length === saved.tabs.length
      ? saved.models : [];
    const tuning = Array.isArray(saved.tuning) && saved.tuning.length === saved.tabs.length
      ? saved.tuning : [];
    const modes = Array.isArray(saved.modes) && saved.modes.length === saved.tabs.length ? saved.modes : [];
    for (const [index, id] of saved.tabs.entries()) {
      if (typeof id !== 'string') continue;
      // Accept only canonical registry entries, never aliases or object properties.
      const feature = resolveFeature(id);
      const instance = instances[index];
      if (id === CHAT_ATTACHMENT_WORKSPACE) {
        openChatAttachmentWorkspace(attachments[index]);
      } else if (id === CHAT_WORKSPACE && Number.isSafeInteger(instance) && instance > 0 && instance <= MAX_SAVED_TABS) {
        const chatId = typeof chats[index] === 'string' && CHAT_ID.test(chats[index]) ? chats[index] : null;
        const modelId = typeof models[index] === 'string' && MODEL_ID.test(models[index]) ? models[index] : '';
        openChatWorkspace(instance, chatId, modelId, validatedTuneValues(tuning[index]), modes[index]);
      } else if (feature?.id === DOCUMENTS_FEATURE && id === DOCUMENTS_FEATURE) {
        const copy = Number.isSafeInteger(instance) && instance > 0 ? instance : 0;
        const artifactId = validArtifactId(artifacts[index]) ? artifacts[index] : null;
        const revisionId = artifactId && validArtifactRevisionId(documentRevisions[index])
          ? documentRevisions[index] : null;
        if (revisionId && !copy) continue;
        openFeatureTab(feature, copy, artifactId, revisionId);
      } else if (feature?.id === id || Object.hasOwn(TOOL_DEFS, id)) {
        openToolTab(id);
      }
    }
    if (Array.isArray(saved.pinned) && saved.pinned.length <= MAX_SAVED_TABS) {
      for (const tab of openTabs) tab.pinned = saved.pinned.includes(tab.id);
    }
  } finally { restoring = false; }
  // Map older feature ids only when the tab is still a grouped destination.
  const savedTabId = (id) => {
    if (typeof id !== 'string') return id;
    if (id === 'main' || openTabs.some((tab) => tab.id === id)) return id;
    const match = /^feat-([a-z0-9.]+?)(?:--[0-9]+)?$/.exec(id);
    const feat = match ? resolveFeature(match[1]) : null;
    return feat ? `tool-${feat.dest}` : id;
  };
  const activeId = savedTabId(saved.active);
  switchTab(activeId === 'main' || openTabs.some((tab) => tab.id === activeId) ? activeId : 'main');
  const primary = splitTab(activeTabId);
  const beside = splitTab(savedTabId(saved.beside));
  if (supportsSplit(primary) && supportsSplit(beside)
      && primary !== beside) showTabBeside(beside, false);
}

export function takeRememberedChatId() {
  const chatId = activeTabId === 'main' || besideTabId === 'main' ? rememberedChatId : null;
  if (rememberedChatId) {
    rememberedChatId = null;
    saveWorkspaceSession();
  }
  return chatId;
}

function toggleWorkspaceMemory() {
  if (!sessionKey) return;
  if (rememberWorkspaces) {
    try { localStorage.removeItem(sessionKey); }
    catch {
      showToast({ type: 'error', title: 'Could not forget workspaces', message: 'Browser storage is unavailable. Try again when storage is available.' });
      return;
    }
    rememberWorkspaces = false;
    rememberedChatId = null;
  } else {
    rememberWorkspaces = true;
    saveWorkspaceSession();
  }
}

/**
 * REF-4 (M-P34): workspace memory as a Settings preference — the same
 * store the "+" picker used to toggle. The picker no longer offers it;
 * Settings › Privacy & Data › Data retention is its home, next to the
 * draft-recovery toggles that already lived there.
 */
export function getWorkspaceMemoryPreference() {
  return { available: Boolean(sessionKey), enabled: rememberWorkspaces };
}

export function setWorkspaceMemoryEnabled(next) {
  if (!sessionKey) return false;
  if (next === rememberWorkspaces) return true;
  toggleWorkspaceMemory();
  return rememberWorkspaces === next;
}

export function registerTabRenderer(tool, fn) {
  renderers[tool] = fn;
}

function $(sel) { return document.querySelector(sel); }

let pickerViewport;
const closePickerForBack = () => closeTabPicker(true);
function closeTabPicker(restoreFocus = false) {
  const picker = $('#tabPicker');
  const addButton = $('#tabAdd');
  if (!picker) return;
  pickerViewport?.abort();
  popOverlayHistory(closePickerForBack);
  picker.remove();
  addButton?.setAttribute('aria-expanded', 'false');
  addButton?.removeAttribute('aria-controls');
  if (restoreFocus) addButton?.focus({ preventScroll: true });
}

function moveMenuFocus(event, buttons, close) {
  if (event.key === 'Escape') {
    event.preventDefault();
    event.stopPropagation();
    close(true);
    return;
  }
  const current = Math.max(0, buttons.indexOf(document.activeElement));
  let next;
  if (event.key === 'ArrowDown') next = (current + 1) % buttons.length;
  else if (event.key === 'ArrowUp') next = (current - 1 + buttons.length) % buttons.length;
  else if (event.key === 'Home') next = 0;
  else if (event.key === 'End') next = buttons.length - 1;
  else return;
  event.preventDefault();
  buttons[next]?.focus();
}

let pickerOpening = false;

async function openTabPicker(fromEnd = false) {
  const addButton = $('#tabAdd');
  if (!addButton) return;
  if ($('#tabPicker')) {
    closeTabPicker(true);
    return;
  }
  // FIX43-D: picker descriptions are a lazy catalogue; warm it on
  // hover/focus (below) so this await is normally already done.
  // The guard keeps a double-click from opening two pickers.
  if (pickerOpening) return;
  pickerOpening = true;
  const opener = document.activeElement;
  try {
    await loadFeatureDescriptions();
  } finally {
    pickerOpening = false;
  }
  // FIX43 seam: if focus moved on while the catalogue loaded, the
  // user has left — opening now would steal focus from their tab.
  if ($('#tabPicker') || !addButton.isConnected
      || document.activeElement !== opener) return;

  const picker = document.createElement('div');
  picker.id = 'tabPicker';
  picker.className = 'tool-picker-menu tab-picker-menu';
  picker.setAttribute('role', 'dialog');
  picker.setAttribute('aria-label', 'Open a new tab');

  // P8-UI-1 grouped navigation: the current workspace's features first,
  // Pages as the coarse map, and every other workspace behind one quiet
  // "All features" expander. The search box filters ALL pages/features
  // (plain label, one-line desc and old-term keywords), and Ctrl+P stays
  // the all-features palette. No destination is removed.
  // Q2 beginner discovery: verification found Documents/Automations were
  // not visible names in this menu at all — a beginner had to guess that
  // Documents lives under "Create" or use search. A short "Start here"
  // group now names the everyday jobs in plain words at the top (two
  // clicks from "+": open, then the name), and each Pages row lists the
  // plain feature names inside it. Sidebar law and the grouped IA are
  // unchanged; "All features" still holds the full grouped map.
  // P39-UI32-CUSTOM: the "+" menu is the user's (the P38-CUSTOMIZE
  // deferral). Start here is their chosen list in their order;
  // hidden features leave this menu entirely — groups, Start here
  // and the Pages name hints — while staying reachable from Pages
  // and Ctrl+P, so hiding never removes a destination. A stored
  // list that cannot be read falls back to the shipped Start here;
  // an empty list is a choice and is respected.
  const pickerList = (key) => {
    try {
      const parsed = JSON.parse(getSetting(key) || '[]');
      return Array.isArray(parsed)
        ? [...new Set(parsed.filter((id) => typeof id === 'string'))]
        : null;
    } catch { return null; }
  };
  const hiddenIds = new Set(pickerList('pickerHiddenFeatures') || []);
  const groups = featuresByGroup()
    .map(({ dest, feats }) => ({
      dest, feats: feats.filter((f) => !hiddenIds.has(f.id)),
    }))
    .filter((g) => g.feats.length);
  const startIds = pickerList('pickerStartHere')
    || ['create.documents', 'work.automations', 'work.email',
      'work.calendar', 'create.image', 'knowledge.files'];
  const START_HERE = startIds.slice(0, 10)
    .map((id) => resolveFeature(id))
    .filter((f) => f && !hiddenIds.has(f.id));
  const active = openTabs.find((tab) => tab.id === activeTabId);
  const currentDest = active && Object.hasOwn(TOOL_DEFS, active.tool || '')
    ? active.tool
    : (active?.featId ? resolveFeature(active.featId)?.dest : null);
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const featureBtn = (f) => `
      <button type="button" data-tab-tool="${f.id}" title="${esc(f.desc || '')}"
        data-picker-search="${esc(`${f.title} ${f.desc || ''} ${f.keywords || ''} ${GROUP_LABELS[f.dest] || ''}`.toLowerCase())}">
        <i class="fa-solid ${f.icon}" aria-hidden="true"></i><span>${esc(f.title)}</span>
        <small class="picker-context" aria-hidden="true">${esc(GROUP_LABELS[f.dest] || f.dest)}</small>
      </button>`;
  const groupHtml = ({ dest, feats }, heading) => `
    <div class="tab-picker-group" role="presentation" data-picker-group="${dest}">${esc(heading)}</div>
    ${feats.map(featureBtn).join('')}`;
  // Start-here shortcuts reuse the feature rows but a distinct attribute,
  // so the grouped map keeps exactly one [data-tab-tool] per feature.
  const startBtn = (f) => `
      <button type="button" data-picker-start="${f.id}" title="${esc(f.desc || '')}">
        <i class="fa-solid ${f.icon}" aria-hidden="true"></i><span>${esc(f.title)}</span>
      </button>`;
  const pageNames = (tool) => {
    const feats = groups.find((g) => g.dest === tool)?.feats || [];
    if (!feats.length) return '';
    const names = feats.slice(0, 4).map((f) => f.title).join(' · ');
    return feats.length > 4 ? `${names} · …` : names;
  };
  const current = groups.find((g) => g.dest === currentDest);
  const others = groups.filter((g) => g.dest !== currentDest);
  picker.innerHTML = `
    <div class="tab-picker-search">
      <i class="fa-solid fa-magnifying-glass" aria-hidden="true"></i>
      <input type="search" data-picker-search-input enterkeyhint="search" autocapitalize="none" spellcheck="false" placeholder="Search all features…"
        aria-label="Search all features" autocomplete="off">
      <button type="button" data-picker-clear hidden>Clear</button>
      <button type="button" data-picker-close aria-label="Close tab picker"><i class="fa-solid fa-xmark" aria-hidden="true"></i></button>
    </div>
    <div class="tab-picker-list" data-picker-list>
      <div data-picker-browse>
        <button type="button" data-new-chat-workspace data-picker-search="new chat tab conversation">
          <i class="fa-solid fa-message" aria-hidden="true"></i><span>New Chat tab</span>
        </button>
        ${START_HERE.length ? `<div data-picker-start-group>
          <div class="tab-picker-group" role="presentation">Start here</div>
          ${START_HERE.map(startBtn).join('')}
        </div>` : ''}
        <div class="tab-picker-group" role="presentation">Pages</div>
        ${Object.entries(TOOL_DEFS).filter(([, def]) => !def.hidden).map(([tool, def]) => `
          <button type="button" data-tab-page="${tool}" title="${esc(def.desc)}"
            data-picker-search="${esc(`${def.title} ${def.desc} ${pageNames(tool)}`.toLowerCase())}">
            <i class="fa-solid ${def.icon}" aria-hidden="true"></i><span class="tab-picker-page-text"><span>${esc(def.i18nKey ? tr(def.i18nKey) : def.title)}</span>${pageNames(tool) ? `<small>${esc(pageNames(tool))}</small>` : ''}</span>
            <small class="picker-context" aria-hidden="true">Page</small>
          </button>`).join('')}
        ${current ? groupHtml(current, `In ${GROUP_LABELS[current.dest] || current.dest}`) : ''}
        <button type="button" class="tab-picker-all" data-picker-all aria-expanded="false" aria-controls="tabPickerOthers">
          <i class="fa-solid fa-chevron-down" aria-hidden="true"></i><span>All features</span>
        </button>
        <div data-picker-others id="tabPickerOthers" hidden>
          ${others.map((g) => groupHtml(g, GROUP_LABELS[g.dest] || g.dest)).join('')}
        </div>
        <button type="button" class="tab-picker-all" data-picker-customise
          title="Choose Start here and hide features you do not use">
          <i class="fa-solid fa-gear" aria-hidden="true"></i><span>Customise this menu</span>
        </button>
      </div>
      <div class="tab-picker-group" role="status" data-picker-status hidden></div>
      <div data-picker-results hidden></div>
      <p class="tab-picker-empty" data-picker-empty hidden>Try a shorter name or another keyword.</p>
    </div>`;

  document.body.appendChild(picker);
  pushOverlayHistory(closePickerForBack); // RL-E: Back closes it
  // The on-screen keyboard can resize or pan just the visual viewport.
  const position = () => {
    const buttonRect = addButton.getBoundingClientRect();
    const view = window.visualViewport;
    const height = view?.height ?? innerHeight;
    const top = Math.max((view?.offsetTop ?? 0) + 8, buttonRect.bottom + 6);
    const available = height + (view?.offsetTop ?? 0) - top - 8;
    picker.style.maxHeight = `${Math.max(0, Math.min(innerHeight * 0.75, available))}px`;
    picker.style.top = `${top}px`;
    picker.style.left = `${Math.max(8, Math.min(buttonRect.left, innerWidth - picker.offsetWidth - 8))}px`;
  };
  pickerViewport = new AbortController();
  const { signal } = pickerViewport;
  window.addEventListener('resize', position, { signal });
  window.visualViewport?.addEventListener('resize', position, { signal });
  window.visualViewport?.addEventListener('scroll', position, { signal });
  position();
  addButton.setAttribute('aria-expanded', 'true');
  addButton.setAttribute('aria-controls', picker.id);

  const searchInput = picker.querySelector('[data-picker-search-input]');
  const othersEl = picker.querySelector('[data-picker-others]');
  const allBtn = picker.querySelector('[data-picker-all]');
  const list = picker.querySelector('[data-picker-list]');
  const browse = picker.querySelector('[data-picker-browse]');
  const results = picker.querySelector('[data-picker-results]');
  const status = picker.querySelector('[data-picker-status]');
  const empty = picker.querySelector('[data-picker-empty]');
  const clear = picker.querySelector('[data-picker-clear]');
  const close = picker.querySelector('[data-picker-close]');
  const visibleButtons = () => [...list.querySelectorAll('button:not(:disabled)')]
    .filter((button) => !button.closest('[hidden]'));
  allBtn.addEventListener('click', () => {
    const open = othersEl.hidden;
    othersEl.hidden = !open;
    allBtn.setAttribute('aria-expanded', String(open));
    allBtn.querySelector('span').textContent = open ? 'Hide other features' : 'All features';
  });
  // Move the actual rows into ranked order, so keyboard, pointer and
  // assistive technology all see the same matches. Keep the user's
  // disclosure and scroll position when returning to browse.
  const layout = [browse, othersEl].map((parent) => [parent, [...parent.children]]);
  const entries = [...browse.querySelectorAll('[data-picker-search]')]
    .map((button) => ({
      button,
      title: button.querySelector('span').firstChild.textContent.trim().toLowerCase(),
      text: button.dataset.pickerSearch,
    }));
  let browseScroll = 0;
  const filter = () => {
    const q = searchInput.value.trim().toLowerCase().replace(/\s+/g, ' ');
    clear.hidden = !searchInput.value;
    if (!q) {
      if (!browse.hidden) return;
      results.hidden = status.hidden = empty.hidden = true;
      for (const [parent, rows] of layout) parent.replaceChildren(...rows);
      browse.hidden = false;
      list.scrollTop = browseScroll;
      return;
    }
    if (!browse.hidden) browseScroll = list.scrollTop;
    const words = q.split(' ');
    const rank = ({ title, text, button }) => {
      if (title === q) return 0;
      if (title.startsWith(q)) return 1;
      if (words.every((word) => title.includes(word))) return 2;
      if (!words.every((word) => text.includes(word))) return Infinity;
      if (button.hasAttribute('data-tab-page')) return 5;
      return text.includes(q) ? 3 : 4;
    };
    const matches = entries.map((entry) => ({ button: entry.button, score: rank(entry) }))
      .filter(({ score }) => Number.isFinite(score)).sort((a, b) => a.score - b.score);
    browse.hidden = true;
    results.replaceChildren(...matches.map(({ button }) => button));
    results.hidden = status.hidden = false;
    empty.hidden = matches.length > 0;
    status.textContent = matches.length
      ? `${matches.length} result${matches.length === 1 ? '' : 's'}` : 'No matches';
    list.scrollTop = 0;
  };
  searchInput.addEventListener('input', filter);
  clear.addEventListener('click', () => {
    searchInput.value = '';
    filter();
    searchInput.focus();
  });
  close.addEventListener('click', () => closeTabPicker(true));
  picker.addEventListener('keydown', (event) => {
    if (event.isComposing || event.keyCode === 229) return;
    if (event.key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      closeTabPicker(true);
    } else if (event.key === 'Tab') {
      const focusable = [searchInput, ...(clear.hidden ? [] : [clear]), close, ...visibleButtons()];
      const idx = focusable.indexOf(document.activeElement);
      event.preventDefault();
      focusable[(idx + (event.shiftKey ? -1 : 1) + focusable.length) % focusable.length].focus();
    } else if (event.target === searchInput) {
      if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
        event.preventDefault();
        visibleButtons().at(event.key === 'ArrowDown' ? 0 : -1)?.focus();
      } else if (event.key === 'Enter') {
        event.preventDefault();
        visibleButtons()[0]?.click();
      }
    } else if (event.key.length === 1 && event.key !== ' ' && !event.ctrlKey
        && !event.metaKey && !event.altKey) {
      event.preventDefault();
      searchInput.focus();
      searchInput.value += event.key;
      searchInput.dispatchEvent(new Event('input', { bubbles: true }));
    } else if (event.key === 'ArrowUp' && event.target === visibleButtons()[0]) {
      event.preventDefault();
      searchInput.focus();
    } else {
      moveMenuFocus(event, visibleButtons(), closeTabPicker);
    }
  });
  // FIX7-SPEED: hover/focus dwell warms the feature module so the
  // click does not pay fetch + parse (see prefetchFeature).
  const warmFromEvent = (event) => {
    const btn = event.target.closest?.('[data-tab-tool], [data-picker-start]');
    if (btn) prefetchFeature(btn.dataset.tabTool || btn.dataset.pickerStart);
  };
  picker.addEventListener('pointerover', warmFromEvent);
  picker.addEventListener('focusin', warmFromEvent);
  const choose = (event, open) => {
    closeTabPicker();
    const id = open();
    // FIX33-A: only keyboard picks (detail 0) landed focus; a mouse
    // pick removed the focused picker row and dropped focus to
    // <body>. Land on the new tab either way.
    if (id) document.getElementById(`tab-${id}`)?.focus({ preventScroll: true });
  };
  picker.querySelector('[data-new-chat-workspace]').addEventListener('click', (event) => {
    choose(event, () => openChatWorkspace());
  });
  picker.querySelectorAll('[data-tab-tool]').forEach((button) => {
    button.addEventListener('click', (event) => {
      choose(event, () => openToolTab(button.dataset.tabTool));
    });
  });
  picker.querySelectorAll('[data-picker-start]').forEach((button) => {
    button.addEventListener('click', (event) => {
      choose(event, () => openToolTab(button.dataset.pickerStart));
    });
  });
  picker.querySelectorAll('[data-tab-page]').forEach((button) => {
    button.addEventListener('click', () => {
      closeTabPicker();
      showTool(button.dataset.tabPage);
    });
  });
  picker.querySelector('[data-picker-customise]')
    ?.addEventListener('click', () => {
      closeTabPicker();
      showToolSection('settings', 'personalization');
    });
  if (fromEnd) visibleButtons().at(-1)?.focus();
  else searchInput.focus();
}

// OPT-8: the feature-flag cache lives in shared/features.js.
// FIX9-SPEED: the re-export of getFeatures/invalidateFeatureCache
// from here had no importers and dragged shared/features.js into
// the first-load graph; feature modules import it directly.

let draggedTabId = null;
let closeTabActions = null;

function beginTabDrag(event, tabId) {
  if (!event.dataTransfer || event.target.closest('.tab-close')) {
    event.preventDefault();
    return;
  }
  draggedTabId = tabId;
  updateDocumentsDropZone();
  event.dataTransfer.effectAllowed = 'move';
  event.dataTransfer.setData('text/plain', tabId);
}

function endTabDrag() {
  draggedTabId = null;
  updateDocumentsDropZone();
  for (const marker of document.querySelectorAll('#toolTabList [data-tab-drop]')) delete marker.dataset.tabDrop;
}

function moveTab(tabId, targetId, after) {
  const from = openTabs.findIndex((tab) => tab.id === tabId);
  const target = openTabs.findIndex((tab) => tab.id === targetId);
  if (from < 0 || target < 0 || from === target) return;
  const position = target + Number(after) - Number(from < target);
  if (position === from) return;
  const [tab] = openTabs.splice(from, 1);
  openTabs.splice(position, 0, tab);
  renderTabStrip();
  saveWorkspaceSession();
  const status = $('#tabOrderStatus');
  if (status) status.textContent = `${tab.title} moved to position ${position + 2} of ${openTabs.length + 1}.`;
}

function openTabActions(tab, anchor, x, y) {
  closeTabActions?.();
  closeTabPicker();
  const menu = document.createElement('div');
  menu.className = 'tool-picker-menu tab-context-menu';
  menu.setAttribute('role', 'menu');
  menu.setAttribute('aria-label', `${tab.title} tab actions`);
  anchor.setAttribute('aria-haspopup', 'menu');
  anchor.setAttribute('aria-expanded', 'true');
  const lifetime = new AbortController();
  const close = (focus = false) => {
    popOverlayHistory(closeForBack); // RP-E: Back closes the menu
    lifetime.abort();
    menu.remove();
    closeTabActions = null;
    anchor.removeAttribute('aria-haspopup');
    anchor.removeAttribute('aria-expanded');
    if (focus) anchor.focus();
  };
  const closeForBack = () => close(true);
  closeTabActions = close;
  const addAction = (label, action) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.tabIndex = -1;
    button.setAttribute('role', 'menuitem');
    button.textContent = label;
    button.addEventListener('click', () => { close(true); action(); });
    menu.appendChild(button);
  };
  if (tab !== DEFAULT_CHAT) addAction(tab.pinned ? 'Unpin tab' : 'Pin tab', () => {
    tab.pinned = !tab.pinned;
    renderTabStrip();
    saveWorkspaceSession();
    const status = $('#tabOrderStatus');
    if (status) status.textContent = `${tab.title} ${tab.pinned ? 'pinned' : 'unpinned'}.`;
  });
  const index = openTabs.indexOf(tab);
  if (tab === DEFAULT_CHAT || tab.tool === CHAT_WORKSPACE) {
    addAction('Duplicate Chat tab', () => duplicateChatTab(tab));
  } else if (tab.featId === DOCUMENTS_FEATURE) {
    addAction('Duplicate Documents tab', () => {
      let instance = 1;
      while (openTabs.some((item) => item.featId === DOCUMENTS_FEATURE && item.instance === instance)) instance += 1;
      const copyId = openFeatureTab(resolveFeature(DOCUMENTS_FEATURE), instance, tab.artifactId, tab.revisionId);
      document.getElementById(`tab-${copyId}`)?.focus();
    });
  }
  if (supportsSplit(tab) && supportsSplit(splitTab(activeTabId))) {
    if (besideTabId && (tab.id === activeTabId || tab.id === besideTabId)) addAction('Swap panes', swapPanes);
    if (tab.id === activeTabId) {
      for (const candidate of [DEFAULT_CHAT, ...openTabs]) {
        if (supportsSplit(candidate) && candidate.id !== tab.id && candidate.id !== besideTabId) {
          addAction(`Show ${candidate.title} beside current tab`, () => showTabBeside(candidate));
        }
      }
    } else if (tab.id !== besideTabId) {
      addAction('Show beside current tab', () => showTabBeside(tab));
    }
  }
  if (index > 0) addAction('Move left', () => moveTab(tab.id, openTabs[index - 1].id, false));
  if (index >= 0 && index < openTabs.length - 1) addAction('Move right', () => moveTab(tab.id, openTabs[index + 1].id, true));
  if (!tab.pinned) addAction('Close tab', () => closeTab(tab.id));
  if (openTabs.some((other) => other.id !== tab.id && !other.pinned)) {
    addAction('Close other tabs', () => closeTabs(openTabs.filter((other) => other.id !== tab.id), tab.id));
  }
  if (!menu.childElementCount) {
    close(true);
    return;
  }
  document.body.appendChild(menu);
  pushOverlayHistory(closeForBack);
  const rect = anchor.getBoundingClientRect();
  // FIX13-UITABS: one 6px gap under the tab (keyboard-opened) and an
  // 8px viewport margin, like the tab picker — the menu used to sit
  // flush against the strip / screen edge.
  menu.style.left = `${Math.max(8, Math.min(x ?? rect.left, innerWidth - menu.offsetWidth - 8))}px`;
  menu.style.top = `${Math.max(8, Math.min(y ?? rect.bottom + 6, innerHeight - menu.offsetHeight - 8))}px`;
  const buttons = [...menu.querySelectorAll('button')];
  menu.addEventListener('keydown', (event) => moveMenuFocus(event, buttons, close));
  menu.addEventListener('focusout', (event) => {
    if (event.relatedTarget && !menu.contains(event.relatedTarget)) close();
  });
  document.addEventListener('pointerdown', (event) => {
    if (!menu.contains(event.target)) close();
  }, { signal: lifetime.signal });
  buttons[0].focus();
}

function hasDraft(mount, selector) {
  return Boolean(mount?.matches(selector) || mount?.querySelector(selector));
}

const hasUnsavedDocument = (mount) => hasDraft(mount, '[data-document-dirty="true"]');
const hasUnsavedNote = (mount) => hasDraft(mount, '[data-notebook-dirty="true"]');
const hasWorkspaceDraft = (mount) => hasDraft(mount, '[data-workspace-draft="true"]');
const hasRestorableChatDraft = (tab) => tab.restoreDrafts && !tab.chatWorkspace
  && readWorkspaceDrafts(tab.id, tab.chatId).length > 0;

function updateTabLabel(tab, element) {
  const mount = document.getElementById(`tabbody-${tab.id}`);
  const dirty = hasUnsavedDocument(mount);
  const note = hasUnsavedNote(mount);
  // FIX13-UITABS: Boolean() is load-bearing — hasRestorableChatDraft
  // returns undefined for ordinary tabs, and toggleAttribute(name,
  // undefined) TOGGLES the attribute on, so every tool tab wore a
  // false "unsaved" dot (measured on Overview/Settings/Library/…).
  const workspace = Boolean(hasWorkspaceDraft(mount) || hasRestorableChatDraft(tab));
  const beside = tab.id === besideTabId;
  element.toggleAttribute('data-unsaved-document', dirty);
  element.toggleAttribute('data-unsaved-note', note);
  element.toggleAttribute('data-unsaved-workspace', workspace);
  element.toggleAttribute('data-beside', beside);
  const title = [tab.title, tab.pinned && 'pinned', dirty && 'unsaved document changes',
    note && 'unsaved notebook draft', workspace && 'unsaved workspace draft', beside && 'shown beside current tab'];
  element.setAttribute('aria-label', title.filter(Boolean).join(', '));
}

function renderTabStrip() {
  closeTabActions?.();
  const strip = $('#tabStrip');
  const list = $('#toolTabList');
  if (!list) return;
  const focusedTabId = document.activeElement?.closest('[data-tab-id]')?.dataset.tabId;
  // Retain tab nodes and listeners on switches. Rebuild only when
  // pinning changes the controls or the visible title changes.
  for (const [index, t] of openTabs.entries()) {
    const old = t.stripElement;
    const reuse = old && t.stripPinned === t.pinned && t.stripTitle === t.title;
    const el = reuse ? old : document.createElement('div');
    if (!reuse) {
      old?.remove();
      t.stripElement = el;
      t.stripPinned = t.pinned;
      t.stripTitle = t.title;
    }
    if (list.children[index] !== el) list.insertBefore(el, list.children[index] || null);
    el.className = 'tab' + (t.id === activeTabId ? ' tab-active' : '');
    el.setAttribute('role', 'tab');
    el.setAttribute('aria-selected', t.id === activeTabId || t.id === besideTabId);
    el.setAttribute('tabindex', t.id === activeTabId ? '0' : '-1');
    if (reuse) {
      if (el.hasAttribute('data-beside') !== (t.id === besideTabId)) updateTabLabel(t, el);
      continue;
    }
    el.dataset.tabId = t.id;
    el.id = `tab-${t.id}`;
    el.setAttribute('aria-controls', `tabbody-${t.id}`);
    el.setAttribute('aria-keyshortcuts', `Shift+F10 Control+Shift+ArrowLeft Control+Shift+ArrowRight${t.pinned ? '' : ' Delete'}`);
    // REF-10 (D-REF-16-I): the tooltip advertises split view where the
    // tab supports it (wide screens only — the menu item is gated the
    // same way). (D-REF-16-D): the close button says what closing does.
    const splitHint = supportsSplit(t)
      ? ' Right-click or Shift+F10 for tab actions, including "Show beside current tab" to split the view.'
      : ' Right-click or Shift+F10 for tab actions.';
    el.title = `Drag to move or use Ctrl+Shift+Arrow.${splitHint}`;
    // FIX7-SCREENS: no aria-haspopup/aria-expanded on the tab itself —
    // aria-expanded is not a tab state, and with aria-controls naming
    // the visible panel a screen reader announced the selected tab as
    // "collapsed". openTabActions adds both only while its menu is open.
    updateTabLabel(t, el);
    el.draggable = true;
    // FIX7-SEC: titles/icons can be restored from stored workspace
    // state; escape before innerHTML like every other label.
    el.innerHTML = `<i class="fa-solid ${escapeHtml(t.icon)}" aria-hidden="true"></i><span>${escapeHtml(t.title)}</span>
      ${t.pinned ? '<i class="fa-solid fa-thumbtack" aria-hidden="true"></i>'
        : `<button type="button" class="tab-close" aria-label="Close ${escapeHtml(t.title)} tab" tabindex="-1" title="Close ${escapeHtml(t.title)} tab — closes this view; reopen it from the + menu or press Ctrl+P"><i class="fa-solid fa-xmark" aria-hidden="true"></i></button>`}`;
    el.addEventListener('contextmenu', (event) => {
      event.preventDefault();
      openTabActions(t, el, event.clientX, event.clientY);
    });
    el.addEventListener('click', (e) => {
      if (e.target.closest('.tab-close')) {
        closeTab(t.id);
      } else {
        switchTab(t.id);
      }
    });
    // Middle-click closes a tab, like every web browser.
    el.addEventListener('auxclick', (e) => {
      if (e.button === 1) {
        e.preventDefault();
        closeTab(t.id);
      }
    });
    const isAfter = (e) => e.clientX > el.getBoundingClientRect().left + el.offsetWidth / 2;
    el.addEventListener('dragstart', (e) => beginTabDrag(e, t.id));
    el.addEventListener('dragover', (e) => {
      if (!draggedTabId || draggedTabId === 'main' || draggedTabId === t.id) return;
      e.preventDefault();
      e.dataTransfer.dropEffect = 'move';
      el.dataset.tabDrop = isAfter(e) ? 'after' : 'before';
    });
    el.addEventListener('dragleave', () => { delete el.dataset.tabDrop; });
    el.addEventListener('dragend', endTabDrag);
    el.addEventListener('drop', (e) => {
      if (!draggedTabId || draggedTabId === 'main') return;
      e.preventDefault();
      const source = draggedTabId;
      draggedTabId = null;
      updateDocumentsDropZone();
      delete el.dataset.tabDrop;
      moveTab(source, t.id, isAfter(e));
    });
  }
  while (list.children.length > openTabs.length) list.lastElementChild.remove();
  const mainTab = $('#mainTab');
  if (mainTab) {
    mainTab.setAttribute('aria-controls', 'chatView');
    mainTab.classList.toggle('tab-active', activeTabId === 'main');
    mainTab.setAttribute('aria-selected', activeTabId === 'main' || besideTabId === 'main');
    mainTab.toggleAttribute('data-beside', besideTabId === 'main');
    mainTab.setAttribute('tabindex', activeTabId === 'main' ? '0' : '-1');
  }
  if (focusedTabId) {
    const focusTarget = [...$('#tabStrip').querySelectorAll('[role="tab"]')]
      .find((el) => el.dataset.tabId === focusedTabId)
      || [...$('#tabStrip').querySelectorAll('[role="tab"]')]
        .find((el) => el.dataset.tabId === activeTabId);
    focusTarget?.focus({ preventScroll: true });
  }
  // D-TAB-14: the strip scrolls horizontally with a hidden scrollbar, so
  // a palette/keyboard switch can leave the active tab out of view.
  // Keep it visible; nearest-edge so a click-switched tab never jumps.
  const activeTabEl = activeTabId === 'main'
    ? mainTab : document.getElementById(`tab-${activeTabId}`);
  activeTabEl?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  wireTabStripOverflow();
  syncTabStripOverflow();
}

// D-P4-A1-2: the overflow fade lives on #toolTabList (the element that
// scrolls), not #tabStrip (which never scrolls). Edge flags drive the
// CSS mask; refreshed on scroll, resize, and after every strip render.
function syncTabStripOverflow() {
  const list = $('#toolTabList');
  if (!list) return;
  const per = list.children.length ? list.clientWidth / list.children.length : 999;
  list.classList.toggle('td-tight', per < 92);
  list.classList.toggle('td-compact', per >= 92 && per < 124);
  const overflowing = list.scrollWidth > list.clientWidth + 1;
  list.dataset.overflowLeft = overflowing && list.scrollLeft > 1 ? '1' : '0';
  list.dataset.overflowRight = overflowing && list.scrollLeft + list.clientWidth < list.scrollWidth - 1 ? '1' : '0';
}

function wireTabStripOverflow() {
  const list = $('#toolTabList');
  if (!list || list.dataset.overflowWired) return;
  list.dataset.overflowWired = '1';
  list.addEventListener('scroll', syncTabStripOverflow, { passive: true });
  window.addEventListener('resize', syncTabStripOverflow);
}

/** Arrow-key navigation for the tab strip (WAI-ARIA tabs pattern). */
function initTabKeyboard() {
  const strip = $('#tabStrip');
  if (!strip || strip.dataset.kbWired) return;
  strip.dataset.kbWired = '1';
  strip.addEventListener('keydown', (e) => {
    const tabs = [...strip.querySelectorAll('[role="tab"]')];
    const cur = document.activeElement;
    const i = tabs.indexOf(cur);
    if (i === -1) return;
    if (e.key === 'ContextMenu' || (e.shiftKey && e.key === 'F10')) {
      const tab = splitTab(cur.dataset.tabId);
      if (tab) {
        e.preventDefault();
        openTabActions(tab, cur);
      }
      return;
    }
    if (e.ctrlKey && e.shiftKey && !e.altKey && !e.metaKey
        && (e.key === 'ArrowLeft' || e.key === 'ArrowRight')) {
      e.preventDefault();
      const after = e.key === 'ArrowRight';
      const target = tabs[i + (after ? 1 : -1)];
      if (target) moveTab(cur.dataset.tabId, target.dataset.tabId, after);
      return;
    }
    let next = -1;
    if (e.key === 'ArrowRight') next = (i + 1) % tabs.length;
    else if (e.key === 'ArrowLeft') next = (i - 1 + tabs.length) % tabs.length;
    else if (e.key === 'Home') next = 0;
    else if (e.key === 'End') next = tabs.length - 1;
    else if (e.key === 'Delete') {
      e.preventDefault();
      closeTab(cur.dataset.tabId);
      return;
    } else if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      cur.click();
      return;
    } else return;
    e.preventDefault();
    tabs[next].focus();
    // Activate on focus (automatic activation)
    tabs[next].click();
    // FIX11-UI: activating Chat restores the saved composer caret,
    // which threw an arrow-key journey out of the strip (Home landed
    // in the composer). Arrow/Home/End navigation keeps focus on the
    // tab (strip re-renders on switch, so re-query); a mouse click
    // or Enter still restores the caret place.
    strip.querySelectorAll('[role="tab"]')[next]?.focus();
  });
}

/** Open a feature tab or focus its existing instance. */
function openFeatureTab(feat, instance = 0, artifactId = null, revisionId = null) {
  const tabId = `feat-${feat.id}${instance ? `--${instance}` : ''}`;
  let tab = openTabs.find((t) => t.id === tabId);
  if (!tab) {
    const label = revisionId ? 'Document revision' : feat.title;
    const title = instance ? `${label} (${instance + 1})` : label;
    tab = { id: tabId, featId: feat.id, title, icon: feat.icon, mounted: false, isFeature: true, instance, artifactId, revisionId };
    openTabs.push(tab);
  }
  switchTab(tab.id);
  return tab.id;
}

export function openChatWorkspace(instance, chatId = null, modelId = '', tune = null, mode = null) {
  if (instance === undefined) {
    instance = 1;
    while (instance <= MAX_SAVED_TABS && openTabs.some((tab) => tab.id === `${CHAT_WORKSPACE}-${instance}`)) instance += 1;
    if (instance > MAX_SAVED_TABS) {
      showToast({ type: 'info', title: 'Close a Chat tab before opening another' });
      return;
    }
  }
  const id = `${CHAT_WORKSPACE}-${instance}`;
  if (!openTabs.some((tab) => tab.id === id)) {
    if (!restoring) discardWorkspaceChatDrafts(id);
    const preference = mode ?? (!restoring && !chatId ? getSetting('defaultMode') : 'chat');
    openTabs.push({ id, tool: CHAT_WORKSPACE, title: `Chat (${instance + 1})`, icon: 'fa-message',
      instance, chatId, modelId, tune, taskMode: isChatPreset(preference) ? preference : 'chat',
      mounted: false, restoreDrafts: restoring });
  }
  switchTab(id);
  return id;
}

function duplicateChatTab(tab) {
  const pinned = tab === DEFAULT_CHAT;
  const tune = pinned ? {
    tokens: String(getMaxTokens()),
    temperature: getTemperature(),
    effort: getReasoningEffort(),
    style: getSetting('outputStyle'),
    sampling: getPinnedSampling(),
  } : tab.tune;
  const id = openChatWorkspace(
    undefined,
    pinned ? getActiveChatId() : tab.chatId,
    pinned ? getSelectedModel()?.id : tab.modelId,
    validatedTuneValues(tune),
    pinned ? getMode() : tab.taskMode,
  );
  if (id) document.getElementById(`tab-${id}`)?.focus();
}

export function openArtifactWorkspace(artifactId, { revisionId = null } = {}) {
  if (!validArtifactId(artifactId) || (revisionId !== null && !validArtifactRevisionId(revisionId))) return null;
  const existing = openTabs.find((tab) => tab.featId === DOCUMENTS_FEATURE
    && tab.artifactId === artifactId && tab.revisionId === revisionId);
  if (existing) {
    switchTab(existing.id);
    return existing.id;
  }
  let instance = revisionId ? 1 : 0;
  while (instance < MAX_SAVED_TABS
      && openTabs.some((tab) => tab.featId === DOCUMENTS_FEATURE && tab.instance === instance)) instance += 1;
  if (instance === MAX_SAVED_TABS) {
    showToast({ type: 'info', title: 'Close a Documents tab before opening another' });
    return null;
  }
  return openFeatureTab(resolveFeature(DOCUMENTS_FEATURE), instance, artifactId, revisionId);
}

/** P8-BIG-1 canvas + P38-ARTIFACT-PANEL: open a document in the side
 *  panel beside the chat instead of replacing it — chat stays usable,
 *  the editable document (with version history) sits in the panel.
 *  On narrow screens the panel is a sheet over the still-mounted chat. */
export function openArtifactBesideChat(artifactId, { revisionId = null } = {}) {
  if (!validArtifactId(artifactId) || (revisionId !== null && !validArtifactRevisionId(revisionId))) return null;
  let tab = openTabs.find((t) => t.featId === DOCUMENTS_FEATURE
    && t.artifactId === artifactId && t.revisionId === revisionId);
  if (!tab) {
    let instance = revisionId ? 1 : 0;
    while (instance < MAX_SAVED_TABS
        && openTabs.some((t) => t.featId === DOCUMENTS_FEATURE && t.instance === instance)) instance += 1;
    if (instance === MAX_SAVED_TABS) {
      showToast({ type: 'info', title: 'Close a Documents tab before opening another' });
      return null;
    }
    const feat = resolveFeature(DOCUMENTS_FEATURE);
    const label = revisionId ? 'Document revision' : feat.title;
    tab = {
      id: `feat-${feat.id}${instance ? `--${instance}` : ''}`,
      featId: feat.id, title: instance ? `${label} (${instance + 1})` : label,
      icon: feat.icon, mounted: false, isFeature: true, instance, artifactId, revisionId,
    };
    openTabs.push(tab);
  }
  activeTabId = 'main';
  besideTabId = tab.id;
  mountTab(tab);
  renderToolPanes();
  renderTabStrip();
  saveWorkspaceSession();
  panelFor(tab.id)?.focus();
  return { tabId: tab.id, beside: true };
}

/** Open from the conversation honouring the artifactOpenMode setting:
 *  side panel by default, full tab when the user chose that. */
export function openArtifactPreferred(artifactId, { revisionId = null } = {}) {
  if (panelByDefault()) return openArtifactBesideChat(artifactId, { revisionId });
  const tabId = openArtifactWorkspace(artifactId, { revisionId });
  return tabId ? { tabId, beside: false } : null;
}

export function openChatAttachmentWorkspace(selection) {
  const attachment = validatedAttachment(selection);
  if (!attachment) return null;
  const { chatId, messageId, attachmentId, kind } = attachment;
  const id = `${CHAT_ATTACHMENT_WORKSPACE}-${chatId}-${messageId}-${attachmentId}`;
  if (!openTabs.some((tab) => tab.id === id)) {
    if (openTabs.filter((tab) => tab.tool === CHAT_ATTACHMENT_WORKSPACE).length >= MAX_SAVED_TABS) {
      showToast({ type: 'info', title: 'Close an attachment tab before opening another' });
      return null;
    }
    const title = kind === 'image' ? 'Image attachment' : kind === 'audio' ? 'Audio attachment' : 'File attachment';
    openTabs.push({ id, tool: CHAT_ATTACHMENT_WORKSPACE, attachment, title, icon: 'fa-file-arrow-up', mounted: false });
  }
  // P38: a file opened from the conversation goes to the side panel
  // (sheet on phones) unless the user chose full tabs. Restored tabs
  // keep the saved arrangement instead.
  if (!restoring && panelByDefault() && activeTabId === 'main') {
    besideTabId = id;
    mountTab(openTabs.find((tab) => tab.id === id));
    renderToolPanes();
    renderTabStrip();
    saveWorkspaceSession();
    panelFor(id)?.focus();
    return id;
  }
  switchTab(id);
  return id;
}

export function focusChatWorkspace(chatId) {
  const active = openTabs.find((item) => item.id === activeTabId);
  const tab = active?.tool === CHAT_WORKSPACE && active.chatId === chatId
    ? active : openTabs.find((item) => item.tool === CHAT_WORKSPACE && item.chatId === chatId);
  if (!tab) return false;
  switchTab(tab.id);
  return true;
}

export function getChatWorkspaceActions(target) {
  if (target?.closest?.('#chatView')) return null;
  const panel = target?.closest?.('.tool-tab-body');
  const id = panel ? panel.id.slice('tabbody-'.length) : activeTabId;
  return openTabs.find((tab) => tab.id === id)?.chatWorkspace || null;
}

/** Open the same workspace from the picker, shortcuts, chat or session restore. */
export function openToolTab(tool) {
  const feat = resolveFeature(tool);
  if (feat?.dest === 'work' || feat?.dest === 'create') return openFeatureTab(feat);
  if (feat) {
    // The section id is the part after the destination prefix, and it
    // (for example knowledge.files -> files).
    const section = feat.id.slice(feat.dest.length + 1);
    const destTab = openTabs.find((t) => t.tool === feat.dest);
    if (destTab) {
      // FIX5-SCREENS: per-section scroll is saved/restored by
      // wireSectionTabs select() (first visit top, return restores
      // your place). Resetting the scroller here first would make
      // select() save 0 as the outgoing section's place.
      destTab.section = section;
      destTab.sectionTitle = feat.title;
      switchTab(destTab.id);
      activateSection(destTab.id, feat.dest, section);
      return destTab.id;
    }
    const tabId = openToolTab(feat.dest);
    const created = openTabs.find((t) => t.id === tabId);
    if (created) {
      created.section = section;
      created.sectionTitle = feat.title;
      if (activeTabId === tabId) document.title = `${feat.title} — Sangam`;
    }
    if (tabId) activateSection(tabId, feat.dest, section);
    return tabId;
  }
  const resolved = resolveTool(tool);
  if (!resolved) return null;
  const { dest, section } = resolved;
  const def = TOOL_DEFS[dest];
  // Destination renderers own singleton state, just like feature renderers.
  let tab = openTabs.find((t) => t.tool === dest);
  if (!tab) {
    tab = { id: `tool-${dest}`, tool: dest, title: def.i18nKey ? tr(def.i18nKey) : def.title, icon: def.icon, mounted: false };
    openTabs.push(tab);
  }
  switchTab(tab.id);
  if (section) activateSection(tab.id, dest, section);
  return tab.id;
}

/** Sidebar, palette and legacy deep links share the same tab ownership. */
export function showTool(requested) {
  // FIX3-SCREENS-SMOOTH: never steal focus from words being typed.
  // The assistant opening a surface (or a background job finishing)
  // while the person is mid-sentence in the composer moved focus to
  // the tool title; the draft survived but their place did not.
  // Navigation the person chose still lands on the title: buttons,
  // links, the tab strip and the command palette are not editable
  // text fields outside a dialog.
  const active = document.activeElement;
  const typing = active && (active.isContentEditable
    || ['INPUT', 'TEXTAREA', 'SELECT'].includes(active.tagName))
    && !active.closest('[role="dialog"]');
  if (typing) {
    // The chat view hides, so focus cannot stay in the composer;
    // remember the exact caret and hand it back on return to Chat
    // (switchTab), instead of dropping focus to <body>.
    savedTypingFocus = {
      el: active,
      start: active.selectionStart ?? null,
      end: active.selectionEnd ?? null,
    };
  }
  const tabId = openToolTab(requested);
  if (!tabId) return;
  const titleEl = $('#toolViewTitle');
  if (titleEl) {
    if (!titleEl.hasAttribute('tabindex')) titleEl.setAttribute('tabindex', '-1');
    titleEl.focus({ preventScroll: true });
  }
  return tabId;
}

/** Destination represented by the active workspace; Chat has no tool. */
export function getActiveViewTool() {
  const tab = openTabs.find((t) => t.id === activeTabId);
  if (tab?.tool === CHAT_WORKSPACE) return 'chat';
  if (tab?.tool === CHAT_ATTACHMENT_WORKSPACE) return 'knowledge';
  return tab?.tool || (tab?.featId ? resolveFeature(tab.featId)?.dest : null);
}

/**
 * Phase 8 B7: deep-link into a merged page's sub-view.
 * Shows the tool, then clicks its sub-tab (polls briefly for async renders).
 */
export function showToolSub(tool, subAttr, subId) {
  if (subAttr === 'data-createsub' || subAttr === 'data-worksection') return showToolSection(tool, subId);
  if (subAttr === 'data-agentsub') {
    const name = subId === 'prompt-ide' ? 'prompts' : subId === 'runs' ? 'history' : subId;
    return showToolSection('work', name);
  }
  if (subAttr === 'data-codesub') return showToolSection('work', subId === 'spec' ? 'spec' : 'code');
  const tabId = showTool(tool);
  whenSectionReady(tabId, (mount) => {
    const btn = mount.querySelector(`[${CSS.escape(subAttr)}="${CSS.escape(subId)}"]`);
    if (btn) { btn.click(); return true; }
    return false;
  });
}

export async function closeTab(tabId) {
  await closeTabs(openTabs.filter((tab) => tab.id === tabId));
}

async function closeTabs(requested, keep = 'main') {
  const closing = requested.filter((tab) => !tab.pinned);
  if (!closing.length) return;
  const mountIds = new Set(closing.map((tab) => `tabbody-${tab.id}`));
  const mounts = [...mountIds].map((id) => document.getElementById(id));
  const documentDrafts = await import('../create/document_drafts.js')
    .catch(() => null);
  // RAA seam: confirmed-discard close also forgets kept prompt
  // words (see discardWorkspaceFormDrafts); lazy like the
  // document drafts so first load does not grow.
  const formDrafts = await import('../../shared/inline_editor_back.js')
    .catch(() => null);
  const documentsDirty = mounts.some(hasUnsavedDocument)
    || [...mountIds].some((id) => documentDrafts?.hasWorkspaceDocumentDrafts(id));
  const notesDirty = mounts.some(hasUnsavedNote);
  const workDirty = mounts.some(hasWorkspaceDraft) || closing.some(hasRestorableChatDraft);
  const dirty = documentsDirty || notesDirty || workDirty;
  const changes = notesDirty || workDirty ? 'unsaved workspace changes' : 'unsaved document changes';
  const jobs = getActiveJobs().filter((job) => mountIds.has(job.workspaceId));
  const pendingRequests = mounts.some((mount) => hasDraft(mount, '[data-workspace-pending-action]'));
  const target = closing.length === 1 ? 'this workspace' : 'these workspaces';
  const actions = [
    dirty && `discard ${changes}`,
    jobs.length && 'stop active work',
    pendingRequests && 'leave submitted server requests running',
  ].filter(Boolean);
  if (actions.length) {
    const description = actions.join(', ');
    const question = description[0].toUpperCase() + description.slice(1);
    // REF-9 (D-REF-20): closing workspaces confirms through the
    // shared overlay. closeTabs is async now; every caller is a
    // fire-and-forget event handler, so nothing awaits the answer.
    const approvedClose = await showConfirmDialog({
      title: closing.length === 1 ? 'Close this workspace?' : 'Close these workspaces?',
      message: `${question} and close ${target}?`,
      confirmLabel: 'Close',
    });
    if (!approvedClose) return;
  }
  const focused = document.activeElement;
  const restoreFocus = mounts.some((mount) => mount?.contains(focused));
  for (const job of jobs) stopJob(job.id);
  const closingPrimary = closing.some((tab) => tab.id === activeTabId);
  const remainingPane = besideTabId && !closing.some((tab) => tab.id === besideTabId) ? besideTabId : null;
  besideTabId = closingPrimary ? null : remainingPane;
  for (const tab of closing) {
    const index = openTabs.indexOf(tab);
    if (index < 0) continue;
    clearTimeout(tab.sectionTimer);
    cancelAnimationFrame(tab.sectionTimer);
    savedFocusByTab.delete(tab.id);
    tab.dispose?.();
    if (tab.tool === CHAT_WORKSPACE) discardWorkspaceChatDrafts(tab.id);
    if (tab.tool) sectionActivators.delete(tab.tool);
    const mountId = `tabbody-${tab.id}`;
    documentDrafts?.discardWorkspaceDocumentDrafts(mountId);
    formDrafts?.discardWorkspaceFormDrafts(
      document.getElementById(mountId));
    document.getElementById(mountId)?.remove();
    openTabs.splice(index, 1);
  }
  if (closingPrimary) switchTab(keep === 'main' && remainingPane ? remainingPane : keep);
  else {
    renderToolPanes();
    renderTabStrip();
  }
  if (restoreFocus) document.getElementById(activeTabId === 'main' ? 'mainTab' : `tab-${activeTabId}`)?.focus();
  // REF-10 (D-REF-16-D): closing a tab discards its in-tab view state, so
  // say what happened and where to reopen it. One toast per close action,
  // however many tabs it closed.
  const closedNames = closing.map((tab) => tab.title);
  showToast({
    type: 'info',
    title: closedNames.length === 1
      ? `Closed ${closedNames[0]}.`
      : `Closed ${closedNames.length} tabs.`,
    message: 'Reopen it from the + menu or press Ctrl+P.',
  });
  saveWorkspaceSession();
}

/** Mount the tool view once into its own persistent container. */
async function mountTab(tab) {
  if (tab.mounted) return;
  const body = $('#toolViewBody');
  // No shell to mount into (a minimal embed, or a test page that only
  // renders one view): bail like renderToolPanes/renderTabStrip do,
  // before marking mounted, so a later attempt can still succeed.
  // Without this, body.appendChild throws as an unhandled async
  // rejection (switchTab fires mountTab without awaiting it).
  if (!body) return;
  tab.mounted = true;
  const container = document.createElement('div');
  container.id = `tabbody-${tab.id}`;
  container.className = 'tool-tab-body';
  container.setAttribute('role', 'tabpanel');
  container.tabIndex = -1;
  container.setAttribute('aria-labelledby', `tab-${tab.id}`);
  container.dataset.tool = tab.isFeature ? tab.featId : tab.tool;
  if (tab.isFeature) container.dataset.workspace = resolveFeature(tab.featId).dest;
  const refreshLabel = () => {
    const element = document.getElementById(`tab-${tab.id}`);
    if (element) updateTabLabel(tab, element);
  };
  container.addEventListener('sangam:document-dirty-changed', refreshLabel);
  container.addEventListener('sangam:notebook-dirty-changed', refreshLabel);
  container.addEventListener('sangam:workspace-draft-changed', refreshLabel);
  const rememberSelectedArtifact = () => {
    if (tab.featId !== DOCUMENTS_FEATURE || tab.revisionId || !container.isConnected) return;
    const artifactId = container.dataset.editingArtifact || null;
    if (artifactId === tab.artifactId) return;
    tab.artifactId = artifactId;
    saveWorkspaceSession();
  };
  container.addEventListener('sangam:document-selection-changed', rememberSelectedArtifact);
  body.appendChild(container);
  // P8-UI-2: inside-tab surfaces (Work/Create/Knowledge/Library/
  // Settings and feature tabs) get the shared composition layer —
  // one-line explanations + Show details, one primary per panel,
  // designed empty/loading states. Chat and attachment views keep
  // their own internals untouched. FIX10-PERF: the layer loads
  // lazily (see the import note at the top); the promise starts now
  // so it fetches in parallel with the tab renderer, and renderTool
  // awaits it before rendering so composition still precedes paint.
  // A failed load degrades to the uncomposed surface, never a
  // tab that cannot open.
  const surfaceReady = (tab.tool !== CHAT_WORKSPACE && !tab.attachment)
    ? import('../../shared/surface.js')
      .then((m) => m.observeSurface(container))
      .catch(() => {})
    : null;
  if (tab.tool === CHAT_WORKSPACE) {
    try {
      const { mountChatWorkspace } = await import('../chat/chat.js');
      if (!container.isConnected) return;
      tab.chatWorkspace = mountChatWorkspace(container, {
        tabId: tab.id,
        chatId: tab.chatId,
        modelId: tab.modelId,
        tune: tab.tune,
        taskMode: tab.taskMode,
        restoreDrafts: tab.restoreDrafts,
        canRecover: () => container.isConnected && rememberWorkspaces && openTabs.indexOf(tab) < MAX_SAVED_TABS,
        onConversationChange(chatId) {
          tab.chatId = chatId;
          saveWorkspaceSession();
        },
        onModelChange(modelId) {
          tab.modelId = modelId;
          saveWorkspaceSession();
        },
        onTuneChange(tune) {
          tab.tune = tune;
          saveWorkspaceSession();
        },
        onTaskModeChange(mode) {
          tab.taskMode = mode;
          saveWorkspaceSession();
        },
      });
      refreshLabel();
      tab.dispose = tab.chatWorkspace.dispose;
    } catch (error) {
      const message = document.createElement('p');
      message.setAttribute('role', 'alert');
      message.textContent = `Could not open Chat. ${error.message}`;
      container.replaceChildren(message);
    }
    return;
  }
  async function renderTool() {
    if (!container.isConnected || container.getAttribute('aria-busy') === 'true') return;
    const loading = document.createElement('p');
    loading.className = 'settings-hint';
    loading.setAttribute('role', 'status');
    loading.textContent = `Loading ${tab.title}…`;
    container.setAttribute('aria-busy', 'true');
    container.replaceChildren(loading);
    try {
      const render = tab.attachment ? (await import('../chat/attachment_view.js')).renderChatAttachment
        : tab.isFeature ? await getFeatureRenderer(tab.featId) : renderers[tab.tool];
      // FIX10-PERF: observer installed before the render mutations.
      if (surfaceReady) await surfaceReady;
      if (!container.isConnected) return;
      if (typeof render !== 'function') throw new Error('This workspace is temporarily unavailable.');
      const options = tab.attachment
        || (tab.artifactId ? { artifactId: tab.artifactId, revisionId: tab.revisionId } : undefined);
      // Keep the label until render settles (lazy import = blank tab).
      const dispose = await render(container, options);
      loading.remove();
      if (typeof dispose === 'function') {
        if (container.isConnected) tab.dispose = dispose;
        else dispose();
      }
      rememberSelectedArtifact();
    } catch {
      if (!container.isConnected) return;
      const error = document.createElement('p');
      error.className = 'team-error';
      error.setAttribute('role', 'alert');
      error.textContent = `Could not load ${tab.title}. Check Sangam is still running, then try again.`;
      const retry = document.createElement('button');
      retry.type = 'button';
      retry.className = 'btn-secondary btn-sm';
      retry.textContent = `Retry ${tab.title}`;
      retry.addEventListener('click', () => {
        if (document.activeElement === retry) container.focus({ preventScroll: true });
        void renderTool();
      });
      container.replaceChildren(error, retry);
    } finally {
      container.removeAttribute('aria-busy');
    }
  }
  await renderTool();
}


function draggedSplitTab() {
  if (!wideWorkspace.matches || (draggedTabId === activeTabId && !besideTabId)
      || !supportsSplit(splitTab(activeTabId))) return null;
  const tab = splitTab(draggedTabId);
  return supportsSplit(tab) ? tab : null;
}

function updateDocumentsDropZone() {
  const zone = $('#documentsSplitDrop');
  if (!zone) return;
  const tab = draggedSplitTab();
  zone.classList.toggle('hidden', !tab);
  zone.parentElement?.toggleAttribute('data-documents-drag', Boolean(tab));
  zone.removeAttribute('data-drop-ready');
  if (!tab) return;
  const intoPrimary = tab.id === besideTabId;
  zone.dataset.dropSide = intoPrimary ? 'primary' : 'secondary';
  zone.textContent = intoPrimary ? 'Drop to make primary' : tab.id === activeTabId ? 'Drop to swap panes' : 'Drop to open beside';
}

function showTabBeside(tab, focus = true) {
  besideTabId = tab.id;
  if (tab !== DEFAULT_CHAT) mountTab(tab);
  renderToolPanes();
  renderTabStrip();
  saveWorkspaceSession();
  if (focus) panelFor(tab.id)?.focus();
}

function swapPanes() {
  const newPrimary = besideTabId;
  if (!newPrimary) return;
  switchTab(newPrimary);
  panelFor(newPrimary)?.focus();
}

function renderToolPanes() {
  const body = $('#toolViewBody');
  if (!body) return;
  const chat = $('#chatView');
  const workspace = $('#workspaceViews');
  const mainPane = besideTabId && (activeTabId === 'main' ? 'primary' : besideTabId === 'main' ? 'secondary' : null);
  chat?.classList.toggle('hidden', activeTabId !== 'main' && besideTabId !== 'main');
  $('#toolView')?.classList.toggle('hidden', !visibleToolTabId());
  if (workspace && chat) {
    if (mainPane) {
      workspace.dataset.mainSplit = mainPane;
      chat.dataset.splitPane = mainPane;
    } else {
      delete workspace.dataset.mainSplit;
      delete chat.dataset.splitPane;
    }
    // P38: panel side/width/sheet state for CSS + the divider.
    const panelOpen = Boolean(besideTabId);
    workspace.toggleAttribute('data-panel-open', panelOpen);
    workspace.dataset.panelSide = panelSide();
    workspace.style.setProperty('--panel-share', `${panelShare()}%`);
    body.style.setProperty('--panel-share', `${panelShare()}%`);
    const divider = $('#panelDivider');
    if (divider) {
      divider.classList.toggle('hidden', !panelOpen || !wideWorkspace.matches);
      divider.setAttribute('aria-valuenow', String(panelShare()));
      divider.setAttribute('aria-valuetext', `${panelShare()}%`);
    }
    // Keep Close split inside the panel pane so it stays reachable
    // when the panel is a sheet over the other pane (phones).
    const closeButton = $('#toolViewSplitClose');
    if (closeButton && panelOpen) {
      const pane = besideTabId === 'main' ? chat : $('#toolView');
      if (pane && closeButton.parentElement !== pane) pane.append(closeButton);
    }
    // P51B114-C: on narrow screens the panel is a sheet over the
    // other pane — that pane must not keep keyboard focus under it.
    const sheet = panelOpen && !wideWorkspace.matches;
    const under = activeTabId === 'main' ? chat
      : besideTabId === 'main' ? $('#toolView') : panelFor(activeTabId);
    for (const el of [chat, $('#toolView'), ...body.querySelectorAll('.tool-tab-body')]) {
      if (el) el.inert = sheet && el === under;
    }
    // P51B126-C: sheet hides divider; its focus lands in panel.
    if (sheet && (under?.contains(document.activeElement)
        || document.activeElement === divider)) panelFor(besideTabId)?.focus();
  }
  // FIX8-UIUX: skip link targets whichever pane is showing.
  const skip = document.querySelector('.skip-link');
  if (skip) {
    const chatShowing = activeTabId === 'main' || besideTabId === 'main';
    skip.setAttribute('href', chatShowing ? '#messages' : '#toolViewTitle');
    skip.toggleAttribute('data-i18n', chatShowing);
    if (chatShowing) skip.setAttribute('data-i18n', 'skip_to_conversation');
    skip.textContent = chatShowing ? 'Skip to conversation' : 'Skip to main content';
  }
  const visibleTool = splitTab(visibleToolTabId());
  // P23-UI-COMPACT: sr-only heading (tab strip names the page).
  const title = $('#toolViewTitle');
  if (title && visibleTool) title.textContent = visibleTool.title;
  body.toggleAttribute('data-split-documents', Boolean(besideTabId) && !mainPane);
  $('#toolViewSplitClose')?.classList.toggle('hidden', !besideTabId);
  for (const panel of body.querySelectorAll('.tool-tab-body')) {
    const primary = panel.id === `tabbody-${activeTabId}`;
    const secondary = panel.id === `tabbody-${besideTabId}`;
    panel.classList.toggle('hidden', !primary && !secondary);
    if (besideTabId && (primary || secondary)) panel.dataset.splitPane = primary ? 'primary' : 'secondary';
    else delete panel.dataset.splitPane;
  }
  document.dispatchEvent(new Event('sangam:workspace-visibility-changed'));
}

function closeSplit() {
  if (!besideTabId) return;
  const secondary = panelFor(besideTabId);
  const restoreFocus = secondary?.contains(document.activeElement) || document.activeElement === $('#toolViewSplitClose')
    || document.activeElement === $('#panelDivider');
  besideTabId = null;
  renderToolPanes();
  renderTabStrip();
  saveWorkspaceSession();
  if (restoreFocus) document.getElementById(activeTabId === 'main' ? 'mainTab' : `tab-${activeTabId}`)?.focus();
}

let savedChatTitle = null;
// RP-A: chat titles land here — shown only while Chat is active,
// otherwise remembered, so a finishing reply cannot rename Settings.
export function setChatTitle(title) {
  if (!title) return;
  savedChatTitle = title;
  if (activeTabId === 'main') document.title = title;
}
let savedTypingFocus = null;
let historyNav = false; // G5: popstate-driven switch must not push
// FIX5-SCREENS: caret place per tab, not only the composer. Typing
// in a tool search field, switching tabs and returning dropped
// focus to <body> and lost the caret (the words survived).
const savedFocusByTab = new Map();
export function switchTab(tabId) {
  if (tabId !== 'main' && !openTabs.some((t) => t.id === tabId)) return;
  const changed = activeTabId !== tabId;
  if (changed) {
    const active = document.activeElement;
    const editable = active && (active.isContentEditable
      || ['INPUT', 'TEXTAREA', 'SELECT'].includes(active.tagName))
      && !active.closest('[role="dialog"]');
    const outgoingView = activeTabId === 'main'
      ? document.getElementById('chatView')
      : document.getElementById(`tabbody-${activeTabId}`);
    if (editable && outgoingView?.contains(active)) {
      savedFocusByTab.set(activeTabId, {
        el: active,
        start: active.selectionStart ?? null,
        end: active.selectionEnd ?? null,
      });
    } else {
      // Left from a button/title: no caret place to hand back.
      savedFocusByTab.delete(activeTabId);
    }
    clearTimeout(openTabs.find((tab) => tab.id === activeTabId)?.sectionTimer);
    cancelAnimationFrame(openTabs.find((tab) => tab.id === activeTabId)?.sectionTimer);
    besideTabId = tabId === besideTabId ? activeTabId : null;
    // FIX3-SCREENS-SMOOTH: every tool tab shares one scroller, so
    // scroll position leaked between tabs (deep in Extensions,
    // switch away and back, land wherever the shorter page clamped
    // it). Save the outgoing tab's place; restore the incoming one.
    const body = $('#toolViewBody');
    const outgoing = openTabs.find((tab) => tab.id === activeTabId);
    if (body && outgoing && !besideTabId) outgoing.scrollTop = body.scrollTop;
    if (activeTabId === 'main') savedChatTitle = document.title;
  }
  activeTabId = tabId;
  if (restoring) return;
  const isMain = tabId === 'main';
  if (isMain) {
    // Restore the pinned tab's chat label after a rail view renamed it.
    const mainTab = $('#mainTab');
    if (mainTab) mainTab.innerHTML = `<i class="fa-solid fa-message" aria-hidden="true"></i><span>Chat</span>`;
  }
  if (!isMain) {
    const tab = openTabs.find((t) => t.id === tabId);
    if (tab) {
      mountTab(tab); // mount once
    }
  }
  renderToolPanes();
  renderTabStrip();
  // FIX5-SCREENS: re-opening the active tab (section switch inside
  // it) must not reset the scroller to the tab's saved place before
  // wireSectionTabs saves the outgoing section's place.
  if (changed && !besideTabId) {
    const body = $('#toolViewBody');
    const incoming = openTabs.find((tab) => tab.id === tabId);
    if (body && incoming) body.scrollTop = incoming.scrollTop || 0;
  }
  // FIX3-SCREENS-SMOOTH: the browser tab title named the chat (or
  // nothing) while a tool tab was open — a stale label in the tab
  // strip, history and task switcher. Tool tabs name themselves;
  // returning to Chat restores the chat's own title.
  if (isMain && savedChatTitle) document.title = savedChatTitle;
  if (!isMain) {
    const tab = openTabs.find((t) => t.id === tabId);
    // FIX5-SCREENS: name the open section (Files), not only its
    // destination (Knowledge), in the browser tab / task switcher.
    if (tab) document.title = `${tab.sectionTitle || tab.title} — Sangam`;
  }
  const savedFocus = changed
    ? (savedFocusByTab.get(tabId) || (isMain ? savedTypingFocus : null))
    : null;
  if (savedFocus?.el?.isConnected) {
    savedFocusByTab.delete(tabId);
    if (isMain) savedTypingFocus = null;
    const { el, start, end } = savedFocus;
    el.focus({ preventScroll: true });
    if (start != null && el.setSelectionRange) {
      try { el.setSelectionRange(start, end); } catch { /* input type has no caret */ }
    }
  }
  document.dispatchEvent(new CustomEvent('sangam:tab-changed', {
    detail: { tabId, destination: getActiveViewTool() || 'chat' },
  }));
  saveWorkspaceSession();
  // G5: Back returns to the previous tab, not out of Sangam.
  // RL-E: choosing a destination from an overlay (picker/profile)
  // replaces that overlay's history entry instead of stacking a
  // tab entry on it, so Back from the new tab lands on the tab
  // before the overlay — not on a dead overlay entry.
  if (changed && !historyNav) {
    // RAD judge: a Chat entry names its chat place, so Back
    // landing on it can reopen that chat (sidebar handleChatBack).
    const state = tabId === 'main'
      ? { sangamTab: tabId, sangamChat: getActiveChatId() }
      : { sangamTab: tabId };
    if (history.state?.sangamOverlay) {
      history.replaceState(state, '');
    } else {
      history.pushState(state, '');
    }
  }
}

export function getActiveTabId() {
  return activeTabId;
}

export function getOpenWorkspaceTabs() {
  return [{ id: 'main', title: 'Chat' }, ...openTabs.map(({ id, title }) => ({ id, title }))];
}

// P38: draggable/keyboard divider between chat and side panel.
function initPanelDivider() {
  const workspace = $('#workspaceViews');
  if (!workspace || $('#panelDivider')) return;
  const divider = document.createElement('div');
  divider.id = 'panelDivider';
  divider.className = 'panel-divider hidden';
  divider.tabIndex = 0;
  divider.setAttribute('role', 'separator');
  divider.setAttribute('aria-orientation', 'vertical');
  divider.setAttribute('aria-label', 'Resize side panel');
  divider.setAttribute('aria-valuemin', '30');
  divider.setAttribute('aria-valuemax', '70');
  divider.title = 'Drag to resize the side panel. Arrow keys work too; Enter or double-click resets.';
  workspace.append(divider);
  const apply = (share, persist) => {
    const clamped = Math.min(70, Math.max(30, Math.round(share)));
    workspace.style.setProperty('--panel-share', `${clamped}%`);
    $('#toolViewBody')?.style.setProperty('--panel-share', `${clamped}%`);
    divider.setAttribute('aria-valuenow', String(clamped));
    divider.setAttribute('aria-valuetext', `${clamped}%`);
    if (persist) setSetting('panelWidth', clamped);
    return clamped;
  };
  divider.addEventListener('pointerdown', (event) => {
    event.preventDefault();
    // Capture does not stick in every Chromium build (P38 milestone
    // harness proof); document listeners below carry the drag.
    try { divider.setPointerCapture(event.pointerId); } catch { /* document listeners carry it */ }
    const rect = workspace.getBoundingClientRect();
    const startShare = panelShare();
    const move = (e) => {
      const fromStart = ((e.clientX - rect.left) / rect.width) * 100;
      apply(panelPhysicallyLeft() ? fromStart : 100 - fromStart, false);
    };
    const end = () => {
      document.removeEventListener('pointermove', move);
      document.removeEventListener('pointerup', up);
      document.removeEventListener('pointercancel', cancel);
    };
    const up = (e) => {
      end();
      const fromStart = ((e.clientX - rect.left) / rect.width) * 100;
      apply(panelPhysicallyLeft() ? fromStart : 100 - fromStart, true);
    };
    // P51B126-C: cancel has no usable position; revert, never save.
    const cancel = () => { end(); apply(startShare, false); };
    document.addEventListener('pointermove', move);
    document.addEventListener('pointerup', up);
    document.addEventListener('pointercancel', cancel);
  });
  divider.addEventListener('keydown', (event) => {
    const step = event.shiftKey ? 10 : 2;
    const towardPanel = panelPhysicallyLeft() ? -1 : 1;
    if (event.key === 'ArrowLeft') apply(panelShare() + step * towardPanel, true);
    else if (event.key === 'ArrowRight') apply(panelShare() - step * towardPanel, true);
    else if (event.key === 'PageUp') apply(panelShare() + 10, true);
    else if (event.key === 'PageDown') apply(panelShare() - 10, true);
    else if (event.key === 'Home') apply(30, true);
    else if (event.key === 'End') apply(70, true);
    else if (event.key === 'Enter') apply(50, true); // FIX40-C: dblclick reset, keyboard twin
    else return;
    event.preventDefault();
  });
  divider.addEventListener('dblclick', () => apply(50, true));
}

export function initTabs() {
  // G5: seed root history entry (RAD judge: naming the chat
  // place it shows, usually the new-chat home).
  history.replaceState(
    { sangamTab: activeTabId, sangamChat: getActiveChatId() }, '');
  addEventListener('popstate', (event) => {
    // RL-E: Back closes the top registered overlay (drawer, picker,
    // model/More/profile/notifications/palette) or was our own
    // manual-close consumption — either way it is not a tab switch.
    if (overlayHistoryBack()) {
      // RAAD: async overlay destination raced the manual-close
      // back(); next Back left Sangam. Re-push the showing tab.
      const landed = history.state;
      if (landed?.sangamTab && !landed.sangamOverlay
          && landed.sangamTab !== activeTabId) {
        history.pushState({ sangamTab: activeTabId }, '');
      }
      return;
    }
    // RI-E fallback for an unregistered picker/drawer: Back closes
    // it first; it must not
    // switch the tab underneath (or leave Sangam) while they cover it.
    if ($('#tabPicker')
        || document.querySelector('.sidebar.mobile-open')) {
      if ($('#tabPicker')) closeTabPicker(true);
      document.querySelector(
        '.sidebar.mobile-open #sidebarDrawerClose')?.click();
      history.pushState({ sangamTab: activeTabId }, '');
      return;
    }
    const id = event.state?.sangamTab;
    if (!id) return;
    const open = id === 'main' || openTabs.some((t) => t.id === id);
    if (!open) {
      history.replaceState(
        { sangamTab: 'main', sangamChat: getActiveChatId() }, '');
    }
    historyNav = true;
    switchTab(open ? id : 'main');
    historyNav = false;
    // RAD judge: Back landed on a different chat place —
    // reopen that chat (or the new-chat home), not just the tab.
    if (id === 'main' && 'sangamChat' in (event.state || {})
        && event.state.sangamChat !== getActiveChatId()) {
      const chatId = event.state.sangamChat;
      import('../sidebar/sidebar.js')
        .then((m) => m.handleChatBack(chatId))
        .catch(() => {});
    }
  });
  subscribeActiveChatId(saveWorkspaceSession);
  wideWorkspace.addEventListener('change', () => {
    closeTabActions?.(true);
    // P38: crossing the breakpoint turns split into sheet (or back);
    // the panel and the chat both stay exactly as they were.
    renderToolPanes();
    updateDocumentsDropZone();
  });
  $('#toolViewSplitClose')?.addEventListener('click', closeSplit);
  initPanelDivider();
  document.addEventListener('sangam:settings-changed', (event) => {
    if (['panelSide', 'panelWidth', '*'].includes(event.detail?.key)) renderToolPanes();
  });
  // FIX5-SCREENS: an in-page section click names the screen too.
  // Only the active tab's own strip counts; a hidden tab rendering
  // its default section must not rename the visible screen.
  document.addEventListener('sangam:section-selected', (event) => {
    const panel = event.target.closest?.('.tool-tab-body');
    if (!panel || panel.id !== `tabbody-${activeTabId}`) return;
    const tab = openTabs.find((t) => t.id === activeTabId);
    if (!tab || !event.detail?.label) return;
    tab.section = event.detail.id;
    tab.sectionTitle = event.detail.label;
    document.title = `${tab.sectionTitle} — Sangam`;
  });
  document.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape' || event.defaultPrevented || !besideTabId || document.querySelector('dialog[open]')) return;
    if (event.isComposing || event.target.closest?.('[role="dialog"], [role="menu"], [role="listbox"], input, textarea, select, [contenteditable]')) return;
    closeSplit();
  });
  const dropZone = $('#documentsSplitDrop');
  dropZone?.addEventListener('dragover', (event) => {
    if (!draggedSplitTab()) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = 'move';
    dropZone.setAttribute('data-drop-ready', '');
  });
  dropZone?.addEventListener('dragleave', () => dropZone.removeAttribute('data-drop-ready'));
  dropZone?.addEventListener('drop', (event) => {
    const tab = draggedSplitTab();
    if (!tab) return;
    event.preventDefault();
    draggedTabId = null;
    updateDocumentsDropZone();
    if (tab.id === activeTabId || tab.id === besideTabId) swapPanes();
    else showTabBeside(tab);
  });
  const mainTab = $('#mainTab');
  const chatPanel = $('#chatView');
  chatPanel?.setAttribute('role', 'tabpanel');
  chatPanel?.setAttribute('aria-labelledby', 'mainTab');
  if (chatPanel) chatPanel.tabIndex = -1;
  mainTab?.addEventListener('contextmenu', (event) => {
    event.preventDefault();
    openTabActions(DEFAULT_CHAT, mainTab, event.clientX, event.clientY);
  });
  if (mainTab && supportsSplit(DEFAULT_CHAT)) {
    mainTab.draggable = true;
    mainTab.addEventListener('dragstart', (event) => beginTabDrag(event, 'main'));
    mainTab.addEventListener('dragend', endTabDrag);
  }
  mainTab?.addEventListener('click', () => switchTab('main'));
  if (mainTab && !mainTab.hasAttribute('tabindex')) mainTab.setAttribute('tabindex', '0');
  initTabKeyboard();
  const addButton = $('#tabAdd');
  addButton?.setAttribute('aria-haspopup', 'dialog');  // P8 picker is a dialog with search + buttons
  addButton?.addEventListener('click', () => {
    // No stopPropagation: other menus' outside-click close (profile)
    // must see this click, or two menus stay open at once. The
    // picker's own document handler already ignores #tabAdd.
    openTabPicker();
  });
  addButton?.addEventListener('pointerover', () => { void loadFeatureDescriptions(); });
  addButton?.addEventListener('focusin', () => { void loadFeatureDescriptions(); });
  addButton?.addEventListener('keydown', (event) => {
    if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return;
    event.preventDefault();
    event.stopPropagation();
    openTabPicker(event.key === 'ArrowUp');
  });
  document.addEventListener('click', (e) => {
    if (!e.target.closest('#tabAdd, #tabPicker')) closeTabPicker();
  });
  renderTabStrip();
}
