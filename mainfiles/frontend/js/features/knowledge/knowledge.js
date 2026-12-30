/**
 * Knowledge view — unified knowledge graph, MCP tools, memory browser (Sangam-native, Phase 3).
 *
 * Sections:
 *   1. Header: search (debounced), stats chips, "Include code" toggle
 *   2. Graph: SVG with simple force simulation (no external libs)
 *   3. Detail panel: node metadata + related nodes
 *   4. MCP tools link (enable/disable lives in Library)
 *   5. Memory browser
 */
import { apiFetch, plainApiMessage } from '../../shared/http.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { finishJob, startJob } from '../../core/jobs.js';
import { setKnownWorkspaceFiles } from '../../shared/markdown.js';
import { downloadBlob, downloadText } from '../../shared/downloads.js';
import { getSettingsAccount } from '../../shared/settings_store.js';
import { previewKnowledgeResult } from './search_preview.js';
import { mountMemoryEditor } from './memory_editor.js';
import { SEARCH_MIN_LENGTH, SEARCH_MIN_LENGTH_PROMPT, searchNoResults } from '../../shared/search.js';
import { escapeHtml, setWorkspaceDraftStatus, plural, webLink } from '../../shared/utils.js';
import { showToast } from '../../shared/toast.js';
import { popOverlayHistory, pushOverlayHistory } from '../../shared/focus_trap.js';

// P38-AUTO-AGENT: one idempotency key per user intent, scoped to
// the exact form content, kept only while the outcome is unknown
// (network failure, 409 still running) and rotated after a
// definitive answer — a deliberate re-run still runs, a lost
// response retried by hand re-shows the original instead of
// spending again. Copied per lazy module (learn.js precedent).
// FIX9-SPEED: code-graph payloads (domains ~7 MB, diagnosis,
// review) answer conditional 304s, but this view never sent the
// ETag, so every open re-shipped the whole body (the FIX8
// recorded remainder). Cache etag + parsed data per path for
// this account; a 304 reuses the parsed copy, any change ships
// the full body in the same response.
const graphPayloadCache = new Map();
async function graphJson(path) {
  const account = getSettingsAccount();
  const cached = graphPayloadCache.get(path);
  const usable = cached && cached.account === account ? cached : null;
  const res = await apiFetch(path, {
    headers: usable ? { 'X-Sangam-If-None-Match': usable.etag } : {},
  });
  if (res.status === 304 && usable) return usable.data;
  const data = await res.json();
  const etag = res.headers.get('etag');
  if (etag) graphPayloadCache.set(path, { etag, data, account });
  else graphPayloadCache.delete(path);
  return data;
}
const intentKeys = new Map();
function intentKey(slot, scope) {
  const current = intentKeys.get(slot);
  if (!current || current.scope !== scope) {
    intentKeys.set(slot, { scope, key: globalThis.crypto?.randomUUID?.()
      || `k-${Date.now()}-${Math.random().toString(36).slice(2)}` });
  }
  return intentKeys.get(slot).key;
}
function intentSettled(slot, err) {
  if (!err || (err?.status && err.status !== 409)) intentKeys.delete(slot);
}
import { registerSectionActivator } from '../tabs/tabs.js';
import { wireSectionTabs, wireMoreGroup } from '../../shared/section_tabs.js';


const MEMORY_EXPORT_LIMIT = 200;
const TYPE_COLORS = {
  memory: '#a855f7',
  document: '#3b82f6',
  code: '#22c55e',
  chat: '#f59e0b',
  // P3-39: node types enrichment deltas can introduce (file/module
  // nodes from code enrichers, entity nodes, web source nodes).
  file: '#14b8a6',
  module: '#64748b',
  source: '#0ea5e9',
  entity: '#ec4899',
};

// RAP-F: type colours follow the colour-vision mode like the
// status colours do — code green vs chat amber vs file teal
// collapse under deuteranopia. Palettes reuse the mode's
// status/accent-guard colours (light/dark grounds); labels
// and legend words stay, colour is never the only cue.
const TYPE_COLOR_VISION = {
  deuteranopia: {
    light: { memory: '#7B2D8B', document: '#0B3D91', code: '#00695F',
      chat: '#5C6200', file: '#255C9E', module: '#5C5344',
      source: '#A43450', entity: '#8A4B12' },
    dark: { memory: '#C9A8E0', document: '#4DA3FF', code: '#5FD4C4',
      chat: '#FFD166', file: '#8EC0FF', module: '#B0A58F',
      source: '#FF8A5C', entity: '#F28A8A' },
  },
  protanopia: {
    light: { memory: '#6A3FA0', document: '#0B3D91', code: '#004D5E',
      chat: '#5C6200', file: '#255C9E', module: '#5C5344',
      source: '#A43450', entity: '#8A4B12' },
    dark: { memory: '#D0A2F7', document: '#4DA3FF', code: '#5FD4C4',
      chat: '#FFE066', file: '#8EC0FF', module: '#B0A58F',
      source: '#FF8A5C', entity: '#F28A8A' },
  },
  tritanopia: {
    light: { memory: '#5B3A8E', document: '#923A90', code: '#176324',
      chat: '#78563C', file: '#00695F', module: '#5C5344',
      source: '#A43450', entity: '#8A4B12' },
    dark: { memory: '#C9A8E0', document: '#E879C6', code: '#35BE5C',
      chat: '#FFB26B', file: '#5FD4C4', module: '#B0A58F',
      source: '#FF7D5A', entity: '#F28A8A' },
  },
};

function typeColor(type) {
  const root = document.documentElement;
  const palette = TYPE_COLOR_VISION[root.dataset.colourVision];
  if (!palette) return TYPE_COLORS[type] || '#888';
  const ground = ['dark', 'oled'].includes(root.dataset.theme)
    || root.hasAttribute('data-high-contrast') ? 'dark' : 'light';
  return palette[ground][type] || '#888';
}

// REF-6: Knowledge sub-tabs — the same sub-tab treatment Work/Create
// have. Every capability that was a section of one long scrolling page is
// a labelled tab; nothing is removed, only moved. Files/Research/Projects
// mount the same leaf renderers the knowledge.* feature tabs use, so
// there is exactly one implementation of each (the features.js pattern).
// D-TAB-2 (2026-12-09): content first, utilities last — Graph, Memories,
// Files, Research, Projects, Notebooks, Learn, then the tools/utilities
// (Memory tools, Workspace pack, Crawl). D-TAB-4: the Reference catalogue
// left Knowledge for Library (library.reference); D-TAB-3: 'Tools' is
// 'Memory tools', matching the panel heading it already had.
const SECTIONS = [
  { id: 'graph', group: 'primary', label: 'Graph', desc: 'A map of your memories, documents, code and chats. Select a node to see its details.' },
  { id: 'memories', group: 'primary', label: 'Memories', desc: 'Saved memories, observations and memory notes.' },
  { id: 'learnings', group: 'more', label: 'Learnings', desc: 'Recorded decisions from earlier sessions — the next run starts from these, and a change that contradicts one is held until an override is recorded.' },
  { id: 'files', group: 'primary', label: 'Files', desc: 'Search and inspect uploaded documents, retrieve answers from them, or add a page from the web.' },
  { id: 'research', group: 'more', label: 'Research', desc: 'Start a research report and browse research jobs, sources and cited notes.' },
  { id: 'projects', group: 'primary', label: 'Projects', desc: 'Organize project instructions, conversations and files.' },
  { id: 'notebooks', group: 'primary', label: 'Notebooks', desc: 'Sources, notes and transforms, grouped per project.' },
  { id: 'learn', group: 'primary', label: 'Learn', desc: 'Lessons and a Socratic tutor, built on what you know.' },
  { id: 'tools', group: 'more', label: 'Memory tools', desc: 'Extract facts, reflect on memories, trace timelines and transcripts, and update saved memories.' },
  { id: 'pack', group: 'more', label: 'Folder pack', desc: 'Turn a folder into one text file an AI can read.' },
  { id: 'crawl', group: 'more', label: 'Import a website', desc: 'Save a whole public site into Knowledge — only with your approval.' },
  // P3-38: watched folders — incremental KB sync (manual Sync now +
  // sync-on-create; no background watcher).
  { id: 'sync', group: 'more', label: 'Watched folders', desc: 'Mirror a folder into Knowledge — only added or changed files are read again.' },
];

// Each mounted Knowledge workspace owns its graph and outstanding reads.
const knowledgeStates = new WeakMap();
const memoryCleanup = Symbol();

export async function renderKnowledgeTab(bodyEl) {
  const state = {
    graphData: { nodes: [], edges: [], stats: {} }, includeCode: false,
    selectedNode: null, zoom: 1, searchTimer: null, graphRequest: 0, searchRequest: 0,
    // P3-39: the enricher registry, fetched once for the node menu.
    enrichers: null, enrichersPromise: null,
    // P3-62: teach-first graph layer — detail level is user-controlled
    // (overview / standard / deep) and persisted per view, never
    // picked by role; teachView tracks which teaching panel is open.
    detailLevel: (() => {
      try {
        const saved = localStorage.getItem('knGraphDetailLevel');
        return ['overview', 'standard', 'deep'].includes(saved) ? saved : 'standard';
      } catch { return 'standard'; }
    })(),
    teachView: null,
    memoryActions: new Set(),
    // SG-0086/SG-0033 canvas keyboard navigation: roving-tabindex node id
    // (the single Tab stop in the graph), which node focus arrived from
    // (the anchor for next/previous-neighbour arrows), and whether the
    // open detail was selected from the canvas (focus returns to the
    // circle on Close) or elsewhere (focus returns to the text view).
    graphFocusNodeId: null, graphFromId: null, selectedVia: null,
  };
  knowledgeStates.set(bodyEl, state);
  bodyEl.innerHTML = `
    <div class="knowledge-view">
      <div class="kn-header">
        <div class="kn-search-wrap">
          <i class="fa-solid fa-magnifying-glass" aria-hidden="true"></i>
          <input type="search" id="knSearch" placeholder="Search knowledge…" maxlength="200" autocomplete="off" aria-label="Search knowledge (memories, documents, chats)" aria-controls="knSearchResults">
          <div class="kn-search-results hidden" id="knSearchResults" role="region" aria-label="Knowledge search results"></div>
        </div>
        <div class="kn-stats" id="knStats"></div>
        <button class="btn-secondary" id="knBundleExport" type="button">Export knowledge</button>
        <!-- D-TAB-5: staged here, then moved into the Graph tab panel by
             the panel assembly below (it only affects the graph). -->
        <label class="kn-toggle">
          <input type="checkbox" id="knIncludeCode"> Include code graph
        </label>
      </div>
      <p class="settings-hint kn-mcp-link" id="knMcp"></p>
      <div class="kn-tabs-reserve" aria-hidden="true"></div>
      <div class="kn-graph-row">
        <div class="kn-graph-wrap">
          <div class="kn-graph-controls">
            <button class="icon-btn" id="knZoomIn" title="Zoom in" aria-label="Zoom in"><i class="fa-solid fa-plus" aria-hidden="true"></i><span>Zoom in</span></button>
            <button class="icon-btn" id="knZoomOut" title="Zoom out" aria-label="Zoom out"><i class="fa-solid fa-minus" aria-hidden="true"></i><span>Zoom out</span></button>
            <button class="icon-btn" id="knZoomReset" title="Reset zoom" aria-label="Reset zoom"><i class="fa-solid fa-maximize" aria-hidden="true"></i><span>Reset zoom</span></button>
          </div>
          <div class="sg-skeleton" data-kn-skeleton role="status" aria-label="Loading graph">
            <div class="sg-skeleton-line"></div><div class="sg-skeleton-line"></div>
            <div class="sg-skeleton-line"></div><div class="sg-skeleton-line"></div>
          </div>
          <svg id="knGraph" class="kn-graph" role="group" aria-label="Knowledge graph. Tab to enter the graph. Left and Right arrows move between connected nodes, Up and Down arrows move through all nodes, Home and End jump to the first and last node, Enter selects a node."></svg>
          <div class="kn-tooltip hidden" id="knTooltip"></div>
        </div>
        <div class="kn-detail hidden" id="knDetail"></div>
      </div>
      <div id="knGraphText" class="kn-graph-text"></div>
      <div id="knGraphEmpty"></div>
      <!-- P3-62: teach-first graph layer — detail switch (user-controlled,
           persisted per view), domain view, mind map, guided tour, reviewer. -->
      <div class="kn-teach-bar">
        <label class="kn-toggle">Detail
          <select id="knDetailLevel" class="provider-key-input" aria-label="Graph detail level">
            <option value="overview">Overview</option>
            <option value="standard">Standard</option>
            <option value="deep">Deep</option>
          </select>
        </label>
        <button class="btn-secondary" id="knDomainView" type="button" aria-pressed="false">Domain view</button>
        <button class="btn-secondary" id="knMindMap" type="button" aria-pressed="false">Mind map</button>
        <button class="btn-secondary" id="knTourBtn" type="button">Guided tour</button>
        <button class="btn-secondary" id="knReviewBtn" type="button">Review graph</button>
        <button class="btn-secondary" id="knDiagnosisBtn" type="button">Architecture diagnosis</button>
        <button class="btn-secondary" id="knWalkthroughBtn" type="button">PR walkthrough</button>
      </div>
      <div id="knTeachPanel" class="kn-teach-panel hidden" role="region" aria-label="Graph teaching panel"></div>
      <section class="kn-section">
        <h3><i class="fa-solid fa-brain" aria-hidden="true"></i> Memories</h3>
        <div class="kn-mem-controls">
          <select id="knMemView" class="provider-key-input" aria-label="Memory view">
            <option value="list">List</option>
            <option value="rooms">Groups</option>
          </select>
          <select id="knMemKind" class="provider-key-input" aria-label="Memory kind">
            <option value="">All kinds</option>
            <option value="episodic">Events</option>
            <option value="semantic">Facts</option>
            <option value="procedural">How-tos</option>
          </select>
          <button class="btn-secondary" id="knTidy"><i class="fa-solid fa-broom" aria-hidden="true"></i> Clean up old memories</button>
          <button class="btn-secondary" id="knExport" type="button" title="Download all visible memories as JSON"><i class="fa-solid fa-download" aria-hidden="true"></i> Export JSON</button>
        </div>
        <div id="knMemories" class="kn-mem-list"></div>
        <h4 class="kn-mem-label">Pinned facts</h4>
        <p class="settings-hint">Facts Sangam always applies. Yours alone — no other account sees them.</p>
        <form class="kn-mem-controls" id="knPinForm">
          <input type="text" id="knPinText" class="provider-key-input flex-1" placeholder="A fact to pin, e.g. My preferred programming language is Python" aria-label="Fact to pin" required>
          <button type="submit" class="btn-secondary" id="knPinAddBtn">Pin fact</button>
        </form>
        <div id="knPinStatus" class="settings-hint" role="status"></div>
        <div id="knPinned" class="kn-mem-list"></div>
      </section>
      <section class="kn-section">
        <h3><i class="fa-solid fa-magnifying-glass" aria-hidden="true"></i> Ask your documents</h3>
        <p class="settings-hint">Searches your documents by meaning and by exact words, with citations.</p>
        <div class="kn-mem-controls">
          <input type="text" id="knRetrieveQ" class="provider-key-input flex-1" placeholder="Ask about your documents…" aria-label="Ask your documents">
          <button class="btn-secondary" id="knRetrieveBtn">Search documents</button>
        </div>
        <div id="knRetrieveResults" class="kn-mem-list"></div>
      </section>
      <section class="kn-section" data-study-section>
        <h3><i class="fa-solid fa-graduation-cap" aria-hidden="true"></i> Learn</h3>
        <div id="knStudyBody"><p class="settings-hint" role="status">Loading…</p></div>
      </section>
      <section class="kn-section">
        <h3><i class="fa-solid fa-globe" aria-hidden="true"></i> Add from URL</h3>
        <p class="settings-hint">Read a public web page as clean text first, then save it to your knowledge if it is useful. Private addresses are refused.</p>
        <form class="kn-mem-controls" id="knIngestForm">
          <input type="url" id="knIngestUrl" class="provider-key-input flex-1" placeholder="https://example.com/article" aria-label="Web page address to add" required>
          <button type="button" class="btn-secondary" id="knExtractBtn">Read page</button>
          <button type="submit" class="btn-secondary" id="knIngestBtn">Add page</button>
        </form>
        <div id="knIngestStatus" class="settings-hint" role="status"></div>
        <div id="knExtractPreview"></div>
      </section>
      <section class="kn-section">
        <h3><i class="fa-solid fa-globe" aria-hidden="true"></i> Crawl a site into Knowledge</h3>
        <p class="settings-hint">Crawling fetches third-party sites, so it needs your explicit approval below. Progress is also visible in Activity.</p>
        <form class="kn-mem-controls" id="knCrawlForm">
          <input type="url" id="knCrawlUrl" class="provider-key-input flex-1" placeholder="https://example.com/docs" aria-label="Seed URL to crawl" required>
          <label class="kn-toggle">Max pages <input type="number" id="knCrawlMax" class="provider-key-input kn-crawl-max" value="20" min="1" max="200" aria-label="Maximum pages to crawl"></label>
          <label class="kn-toggle"><input type="checkbox" id="knCrawlApproved"> I approve crawling this site</label>
          <button type="submit" class="btn-secondary" id="knCrawlBtn">Start crawl</button>
        </form>
        <div id="knCrawlStatus" class="settings-hint" role="status"></div>
      </section>
      <section class="kn-section">
        <h3><i class="fa-solid fa-book" aria-hidden="true"></i> Notebooks</h3>
        <p class="settings-hint">Notes and sources you add here can be used in chat answers, the way you set each source.</p>
        <div class="kn-mem-controls">
          <input type="text" id="nbName" class="provider-key-input" placeholder="Notebook name" aria-label="Notebook name" maxlength="200">
          <input type="text" id="nbDesc" class="provider-key-input flex-1" placeholder="Description (optional)" aria-label="Notebook description" maxlength="2000">
          <button class="btn-secondary" id="nbCreateBtn">Create notebook</button>
        </div>
        <div class="kn-mem-controls">
          <input type="search" id="nbSearch" class="provider-key-input flex-1" placeholder="Search notebooks…" aria-label="Search notebooks by name or description" maxlength="200">
        </div>
        <div id="nbList" class="kn-mem-list"></div>
        <div id="nbDetail"></div>
      </section>
      <section class="kn-section">
        <h3><i class="fa-solid fa-brain" aria-hidden="true"></i> Memory tools</h3>
        <p class="settings-hint">AI tools need a configured model.</p>
        <h4 class="kn-mem-label">Extract facts</h4>
        <form class="kn-mem-controls" id="memv2ExtractForm">
          <textarea id="memv2ExtractText" class="provider-key-input flex-1" placeholder="Paste text to extract durable facts from…" aria-label="Text to extract facts from" required></textarea>
          <button type="submit" class="btn-secondary" id="memv2ExtractBtn">Extract facts</button>
        </form>
        <div id="memv2ExtractResults" class="kn-mem-list" role="status"></div>
        <h4 class="kn-mem-label">Reflect</h4>
        <div class="kn-mem-controls">
          <input type="text" id="memv2ReflectQ" class="provider-key-input flex-1" placeholder="Reflect on… e.g. what do I prefer?" aria-label="Reflect query">
          <button class="btn-secondary" id="memv2ReflectBtn">Reflect</button>
        </div>
        <div id="memv2ReflectResults" class="kn-mem-list"></div>
        <h4 class="kn-mem-label">Entity timeline</h4>
        <div class="kn-mem-controls">
          <input type="text" id="memv2EntityName" class="provider-key-input" placeholder="Entity name" aria-label="Entity name">
          <button class="btn-secondary" id="memv2TimelineBtn">Show timeline</button>
        </div>
        <div id="memv2Timeline" class="kn-mem-list"></div>
        <h4 class="kn-mem-label">Transcripts</h4>
        <div class="kn-mem-controls">
          <input type="text" id="memv2TranscriptChat" class="provider-key-input flex-1" placeholder="Chat id (blank = all)" aria-label="Transcript chat id">
          <button class="btn-secondary" id="memv2TranscriptBtn">List transcripts</button>
        </div>
        <div id="memv2TranscriptList" class="kn-mem-list"></div>
        <h4 class="kn-mem-label">Update memory</h4>
        <form data-memory-editor aria-label="Update saved memory">
          <div class="kn-mem-controls">
            <input name="id" type="text" class="provider-key-input" placeholder="Memory ID" aria-label="Memory id to update" required>
            <input name="content" type="text" class="provider-key-input flex-1" placeholder="New content (blank = keep)" aria-label="New memory content">
            <input name="importance" type="number" min="0" max="1" step="any" class="provider-key-input" placeholder="Importance 0–1" aria-label="New importance">
            <input name="room" type="text" maxlength="64" class="provider-key-input" placeholder="Group" aria-label="New group">
            <input name="drawer" type="text" maxlength="64" class="provider-key-input" placeholder="Folder" aria-label="New folder">
            <button type="submit" class="btn-secondary">Update memory</button>
            <button type="button" class="btn-secondary" data-clear-memory-edit>Clear editor</button>
          </div>
          <div role="status" class="settings-hint"></div>
        </form>
      </section>
      <section class="kn-section">
        <h3><i class="fa-solid fa-flask" aria-hidden="true"></i> Memory &amp; Research</h3>
        <p class="settings-hint">Consolidated beliefs backed by evidence, research jobs with cited reports, workspace packs, and memory notes. Nothing here installs or runs remote code on its own.</p>
        <h4>Observations</h4>
        <p class="settings-hint">A belief with its evidence attached. Contradictions weaken it, never erase it.</p>
        <form class="kn-mem-controls" id="mrObsForm">
          <input type="text" id="mrObsClaim" class="provider-key-input flex-1" placeholder="A belief, e.g. I prefer concise answers" aria-label="Observation claim" required>
          <select id="mrObsKind" class="provider-key-input" aria-label="Observation kind">
            <option value="fact">Fact</option>
            <option value="decision">Decision</option>
            <option value="preference">Preference</option>
            <option value="correction">Correction</option>
          </select>
          <button type="submit" class="btn-secondary" id="mrObsAddBtn">Save observation</button>
        </form>
        <div id="mrObsStatus" class="settings-hint" role="status"></div>
        <div id="mrObsList" class="kn-mem-list"></div>
        <h4>Folder pack</h4>
        <p class="settings-hint">Files that look like credentials are left out and listed, never included.</p>
        <div class="kn-mem-controls">
          <input type="text" id="mrPackPath" class="provider-key-input flex-1" placeholder="Folder inside the workspace (blank = whole workspace)" aria-label="Pack path">
          <button class="btn-secondary" id="mrPackBtn">Build pack</button>
        </div>
        <div id="mrPackStatus" class="kn-mem-list"></div>
        <h4>Memory notes</h4>
        <p class="settings-hint">Dated Markdown notes you can read and correct by hand.</p>
        <div id="mrNotesList" class="kn-mem-list"></div>
      </section>
    </div>`;

  // REF-6: tablist + panels. The sections above are moved into the
  // wireSectionTabs panels (the shared helper Work/Create use); the
  // Memory & Research section is split across Memories / Research /
  // Workspace pack. (D-TAB-4: the Reference catalogue split out of this
  // section in the same move lives in Library now.) Nothing is removed.
  // P7-UI-2 de-nest: six primary sections on one row; the rest group
  // behind More (same buttons/ids — deep links and palette unchanged,
  // the strip never wraps). Order: primary, More, grouped.
  const ordered = [...SECTIONS.filter((s) => s.group === 'primary'),
    ...SECTIONS.filter((s) => s.group === 'more')];
  const tabBtn = (s) => `
          <button class="library-tab${s.id === 'graph' ? ' active' : ''}" role="tab"
            data-knsection="${s.id}" data-tab-group="${s.group}"
            aria-selected="${s.id === 'graph'}">
            ${escapeHtml(s.label)}
          </button>`;
  const tabListHTML = `<div class="library-tabs sg-tabs-grouped" role="tablist" aria-label="Knowledge sections">
        ${ordered.filter((s) => s.group === 'primary').map(tabBtn).join('')}
        <button class="library-tab sg-tab-more" type="button" data-kn-more
          aria-expanded="false" aria-label="More Knowledge sections">
          <span data-more-label>More</span> <i class="fa-solid fa-chevron-down" aria-hidden="true"></i>
        </button>
        ${ordered.filter((s) => s.group === 'more').map(tabBtn).join('')}
      </div>
      <div id="knSubBody"></div>`;
  bodyEl.querySelector('.kn-tabs-reserve')?.remove();
  bodyEl.querySelector('#knMcp').insertAdjacentHTML('afterend', tabListHTML);
  const subBody = bodyEl.querySelector('#knSubBody');
  const tabs = wireSectionTabs(bodyEl.querySelector('[role="tablist"]'), subBody, 'knsection', show);
  const moreGroup = wireMoreGroup(bodyEl.querySelector('[role="tablist"]'),
    bodyEl.querySelector('[data-kn-more]'), (tab) => tab.dataset.knsection);
  const mountedSections = new Set();

  const LOADERS = {
    files: async () => (await import('./files.js')).renderFilesWorkspace,
    research: async () => (await import('./research.js')).renderResearchWorkspace,
    projects: async () => (await import('./projects.js')).renderProjectsWorkspace,
    learnings: async () => (await import('./learnings.js')).renderLearningsWorkspace,
    sync: async () => (await import('./watched_folders.js')).renderWatchedFoldersWorkspace,
  };

  async function loadSection(container, section) {
    container.setAttribute('aria-busy', 'true');
    const loading = document.createElement('p');
    loading.className = 'settings-hint';
    loading.textContent = `Loading ${section.label}…`;
    container.replaceChildren(loading);
    try {
      const render = await LOADERS[section.id]();
      if (!container.isConnected) return;
      await render(container);
    } catch (err) {
      if (!container.isConnected) return;
      const error = document.createElement('p');
      error.className = 'team-error';
      error.setAttribute('role', 'alert');
      error.textContent = `Could not load ${section.label}: ${err?.message || String(err)}`;
      const retry = document.createElement('button');
      retry.type = 'button';
      retry.className = 'btn-secondary btn-sm';
      retry.textContent = `Retry ${section.label}`;
      retry.addEventListener('click', () => loadSection(container, section));
      container.replaceChildren(error, retry);
    } finally {
      container.setAttribute('aria-busy', 'false');
    }
  }

  async function show(id) {
    const section = SECTIONS.find((s) => s.id === id) || SECTIONS[0];
    tabs.select(section.id);
    moreGroup.sync(section.id);
    if (mountedSections.has(section.id)) {
      // Phase 3 P3-15: a lazily-loaded section refreshes on revisit so
      // a list changed elsewhere (e.g. an override recorded via the
      // API) is not shown stale. Renderers opt in by stashing a refresh
      // function on their mount element; a failed refresh keeps the
      // stale list rather than blanking the section.
      const mount = tabs.panel(section.id).querySelector('[data-kn-mount]');
      if (mount && typeof mount._refresh === 'function') {
        try { await mount._refresh(); } catch { /* keep the stale list */ }
      }
      return;
    }
    mountedSections.add(section.id);
    if (!LOADERS[section.id]) return;
    await loadSection(tabs.panel(section.id).querySelector('[data-kn-mount]'), section);
  }
  state.showSection = show;

  // Move the template's sections into their panels.
  const panel = (id) => tabs.panel(id);
  const graphPanel = panel('graph');
  // D-TAB-5: the "Include code graph" toggle mounts in the Graph tab,
  // not the page header — it only affects this graph. Same element,
  // same id, same change handler; it just lives here now.
  const codeToggle = bodyEl.querySelector('#knIncludeCode')?.closest('.kn-toggle');
  graphPanel.append(...(codeToggle ? [codeToggle] : []),
    bodyEl.querySelector('.kn-graph-row'),
    bodyEl.querySelector('#knGraphText'), bodyEl.querySelector('#knGraphEmpty'),
    bodyEl.querySelector('.kn-teach-bar'), bodyEl.querySelector('#knTeachPanel'));
  const templateSections = [...bodyEl.querySelectorAll('.knowledge-view > .kn-section')];
  const sectionBy = (test) => templateSections.find(test);
  const memoriesSection = sectionBy((s) => s.querySelector('#knMemories'));
  const retrieveSection = sectionBy((s) => s.querySelector('#knRetrieveQ'));
  const learnSection = sectionBy((s) => s.querySelector('#knStudyBody'));
  const ingestSection = sectionBy((s) => s.querySelector('#knIngestForm'));
  const crawlSection = sectionBy((s) => s.querySelector('#knCrawlForm'));
  const notebooksSection = sectionBy((s) => s.querySelector('#nbList'));
  const toolsSection = sectionBy((s) => s.querySelector('#memv2ExtractForm'));
  const mrSection = sectionBy((s) => s.querySelector('#mrObsForm'));
  // Split the old Memory & Research section across its new homes. The
  // section heading and intro hint are dissolved — each tab carries its
  // own one-line description instead.
  const buckets = { obs: [], pack: [], notes: [] };
  let currentBucket = null;
  for (const child of [...mrSection.children]) {
    if (child.tagName === 'H4') {
      const heading = child.textContent.trim();
      currentBucket = heading === 'Observations' ? 'obs'
        : heading === 'Folder pack' ? 'pack'
        : heading === 'Memory notes' ? 'notes' : null;
      if (currentBucket) buckets[currentBucket].push(child);
      continue;
    }
    if (child.tagName === 'H3') continue;
    if (currentBucket) buckets[currentBucket].push(child);
  }
  mrSection.remove();
  const wrapSection = (heading, nodes, { keepHeadings = false } = {}) => {
    const section = document.createElement('section');
    section.className = 'kn-section';
    if (heading) {
      const h3 = document.createElement('h3');
      h3.textContent = heading;
      section.append(h3);
    }
    for (const node of nodes) {
      if (!keepHeadings && node.tagName === 'H4') continue;
      section.append(node);
    }
    return section;
  };
  panel('memories').append(memoriesSection,
    wrapSection(null, buckets.obs, { keepHeadings: true }),
    wrapSection(null, buckets.notes, { keepHeadings: true }));
  panel('learn').append(learnSection);
  panel('notebooks').append(notebooksSection);
  panel('tools').append(toolsSection);
  // REF-15 (D-REF-2 amendment): one Research tab — the retired
  // "Deep research" tab merged into Research. D-POL-3 (R-04): the
  // research workspace (research.js) is the only form here now.
  panel('pack').append(wrapSection('Folder pack', buckets.pack));
  panel('crawl').append(crawlSection);
  const filesPanel = panel('files');
  const filesMount = document.createElement('div');
  filesMount.setAttribute('data-kn-mount', 'files');
  filesPanel.append(filesMount, retrieveSection, ingestSection);
  const researchMount = document.createElement('div');
  researchMount.setAttribute('data-kn-mount', 'research');
  // D-POL-3 (R-04): one research form — renderResearchWorkspace mounts
  // into researchMount below; the old inline "Start a research report"
  // form that used to sit above it is deleted.
  panel('research').append(researchMount);
  const projectsMount = document.createElement('div');
  projectsMount.setAttribute('data-kn-mount', 'projects');
  panel('projects').append(projectsMount);
  const learningsMount = document.createElement('div');
  learningsMount.setAttribute('data-kn-mount', 'learnings');
  panel('learnings').append(learningsMount);
  const syncMount = document.createElement('div');
  syncMount.setAttribute('data-kn-mount', 'sync');
  panel('sync').append(syncMount);

  // REF-6: section activator for palette/aliases/deep links. 'study' is
  // the legacy section id for Learn (ALIASES.learn, palette "Open Learn
  // mode"); every tab id resolves here too.
  // REF-15 (D-REF-2 amendment): 'deep-research' is the retired section
  // id for the merged Research tab — it resolves to 'research' so old
  // deep links keep working (never a visible label).
  registerSectionActivator('knowledge', bodyEl, (section) => show(
    section === 'study' ? 'learn' : section === 'deep-research' ? 'research' : section));
  // REF-6: select the default tab without awaiting — renderKnowledgeTab
  // must fire its graph/memory reads synchronously during this call (the
  // workspace-tabs fixtures resolve them immediately after calling it);
  // an await here would suspend the function before loadGraph runs.
  void show('graph');
  import('../learn/learn.js').then((m) => {
    const studyBody = bodyEl.querySelector('#knStudyBody');
    if (!studyBody) return;
    studyBody.innerHTML = '';
    if (m.renderLearnTab) m.renderLearnTab(studyBody);
    else studyBody.innerHTML = '<p class="settings-hint">Learn unavailable.</p>';
  }).catch(() => {
    const studyBody = bodyEl.querySelector('#knStudyBody');
    if (studyBody) studyBody.innerHTML = '<p class="settings-hint">Learn unavailable.</p>';
  });

  const rawEditMemory = mountMemoryEditor(bodyEl, () => {
    loadMemories(bodyEl);
    loadGraph(bodyEl);
  });
  // REF-6: the editor lives in the Tools tab; editing from Memories
  // switches there first so the focused field is visible.
  state.editMemory = (record, field) => {
    show('tools');
    rawEditMemory(record, field);
  };

  // Batch 4: Notebooks + Memory tools sections (same dynamic-import
  // pattern as the Learn section above).
  import('./notebooks.js').then((m) => {
    if (m.initNotebooks) m.initNotebooks(bodyEl);
    if (m.initMemoryTools) m.initMemoryTools(bodyEl, () => {
      loadMemories(bodyEl);
      loadGraph(bodyEl);
    });
  }).catch(() => {
    const nbList = bodyEl.querySelector('#nbList');
    if (nbList) nbList.innerHTML = '<p class="settings-hint">Notebooks unavailable.</p>';
  });

  // Wire search
  const searchInput = bodyEl.querySelector('#knSearch');
  const searchWrap = searchInput.closest('.kn-search-wrap');
  const searchResults = bodyEl.querySelector('#knSearchResults');
  const dismissResults = () => {
    clearTimeout(state.searchTimer);
    state.searchRequest++;
    searchResults.classList.add('hidden');
  };
  searchInput.addEventListener('input', () => {
    dismissResults();
    state.searchTimer = setTimeout(() => {
      if (bodyEl.isConnected && knowledgeStates.get(bodyEl) === state) doSearch(bodyEl);
    }, 300);
  });
  searchWrap.addEventListener('focusout', (event) => {
    if (!searchWrap.contains(event.relatedTarget)) dismissResults();
  });
  searchWrap.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && !event.isComposing
        && (searchInput.value || !searchResults.classList.contains('hidden'))) {
      // G2: Escape clears like the sidebar and Library searches —
      // it only hid the results, leaving the query stranded.
      event.preventDefault();
      searchInput.value = '';
      searchInput.focus();
      dismissResults();
    } else if ((event.key === 'ArrowDown' || event.key === 'ArrowUp')
        && !searchResults.classList.contains('hidden')) {
      // G2: arrows did nothing here; every other search steps into
      // its results. Cycle input → items → input.
      const items = [...searchResults.querySelectorAll('.kn-search-item')];
      if (!items.length) return;
      event.preventDefault();
      const at = items.indexOf(document.activeElement);
      const step = event.key === 'ArrowDown' ? 1 : -1;
      const next = at === -1 && step === -1 ? items.length - 1 : at + step;
      if (next < 0 || next >= items.length) searchInput.focus();
      else items[next].focus();
    } else if (event.key === 'Enter' && event.target === searchInput && !event.isComposing) {
      event.preventDefault();
      clearTimeout(state.searchTimer);
      doSearch(bodyEl);
    }
  });

  // G2: uploading/deleting in Files left the header counts stale
  // ("1 document" beside "Page 1 · 2 files") until a remount.
  window.addEventListener('sangam:files-changed', () => {
    if (bodyEl.isConnected && knowledgeStates.get(bodyEl) === state) {
      loadGraph(bodyEl);
    }
  });

  // Wire include-code toggle
  bodyEl.querySelector('#knIncludeCode').addEventListener('change', (e) => {
    state.includeCode = e.target.checked;
    loadGraph(bodyEl);
  });

  // Wire zoom
  bodyEl.querySelector('#knZoomIn').addEventListener('click', () => { state.zoom = Math.min(state.zoom * 1.2, 4); applyZoom(bodyEl); });
  bodyEl.querySelector('#knZoomOut').addEventListener('click', () => { state.zoom = Math.max(state.zoom / 1.2, 0.4); applyZoom(bodyEl); });
  bodyEl.querySelector('#knZoomReset').addEventListener('click', () => { state.zoom = 1; applyZoom(bodyEl); });

  // P3-62: teach-first graph layer — detail switch (persisted per view),
  // domain view, mind map, guided tour, graph reviewer.
  const detailSelect = bodyEl.querySelector('#knDetailLevel');
  if (detailSelect) {
    detailSelect.value = state.detailLevel;
    detailSelect.addEventListener('change', (e) => {
      state.detailLevel = e.target.value;
      try { localStorage.setItem('knGraphDetailLevel', state.detailLevel); } catch { /* private mode: keep in-memory */ }
      layoutAndRender(bodyEl);
      renderDetail(bodyEl);
    });
  }
  wireTeachBar(bodyEl);

  // SG-0086/SG-0033 canvas keyboard navigation: Escape inside the detail
  // panel closes it via the Close button, reusing its focus return
  // exactly (the panel element survives renderDetail's innerHTML swaps,
  // so this listener is attached once at mount).
  bodyEl.querySelector('#knDetail').addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      e.preventDefault();
      bodyEl.querySelector('#knDetailClose')?.click();
    }
  });

  // Batch 9: Memory & Research section.
  initMemoryResearch(bodyEl);

  // Wire memory browser
  bodyEl.querySelector('#knMemKind').addEventListener('change', () => loadMemories(bodyEl));
  bodyEl.querySelector('#knMemView').addEventListener('change', () => loadMemories(bodyEl));
  bodyEl.querySelector('#knTidy').addEventListener('click', () => tidyMemories(bodyEl));
  // P3-34: pinned facts — add / list / unpin / forget, all through
  // the existing memory endpoints (POST /memory with drawer
  // "pinned", PUT to move out, DELETE to forget).
  bodyEl.querySelector('#knPinForm').addEventListener('submit', async (event) => {
    event.preventDefault();
    const input = bodyEl.querySelector('#knPinText');
    const status = bodyEl.querySelector('#knPinStatus');
    const text = input.value.trim();
    if (!text) { status.textContent = 'Enter a fact to pin.'; input.focus(); return; }
    // FIX7-SCREENS: one pin in flight — a double Enter/tap created
    // the same pinned fact twice.
    const pinBtn = event.target.querySelector('[type="submit"]');
    if (pinBtn?.disabled) return;
    if (pinBtn) pinBtn.disabled = true;
    status.textContent = 'Pinning fact…';
    try {
      const res = await apiFetch('/memory', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ content: text, kind: 'semantic', importance: 1.0, room: 'default', drawer: 'pinned' }),
      });
      if (!res.ok) throw new Error(plainApiMessage(res.status));
      input.value = '';
      status.textContent = 'Fact pinned.';
      showToast({ type: 'success', title: 'Fact pinned' });
      loadPinnedFacts(bodyEl);
      loadMemories(bodyEl);
    } catch (err) {
      status.textContent = `Could not pin fact: ${err.message}`;
    } finally {
      if (pinBtn) pinBtn.disabled = false;
    }
  });
  // R-18: the export description lives on the Export button it describes.
  const knExport = bodyEl.querySelector('#knExport');
  knExport.title = 'Export knowledge downloads your memories, code graph, notebooks and documents as one file.';
  knExport.addEventListener('click', (event) => exportMemories(event.currentTarget));
  bodyEl.querySelector('#knBundleExport').addEventListener('click', (event) => exportKnowledge(event.currentTarget));
  bodyEl.querySelector('#knRetrieveBtn').addEventListener('click', () => retrieveDocuments(bodyEl));
  bodyEl.querySelector('#knRetrieveQ').addEventListener('keydown', (e) => {
    if (e.key === 'Enter') retrieveDocuments(bodyEl);
  });
  wirePageIngestion(bodyEl);
  wireCrawl(bodyEl);

  await Promise.all([loadGraph(bodyEl), loadMcp(bodyEl), loadMemories(bodyEl), loadPinnedFacts(bodyEl)]);
}

// --- Graph ---------------------------------------------------------------

async function loadGraph(bodyEl) {
  const state = knowledgeStates.get(bodyEl);
  const request = ++state.graphRequest;
  const svg = bodyEl.querySelector('#knGraph');
  const isCurrent = () => svg.isConnected && knowledgeStates.get(bodyEl) === state
    && state.graphRequest === request;
  svg.setAttribute('aria-busy', 'true');
  // P7-UI-1: skeleton, not a blank panel with a loading caption.
  bodyEl.querySelector('.kn-graph-wrap')?.classList.add('is-loading');
  svg.innerHTML = '';
  try {
    const data = await (await apiFetch(`/knowledge/graph?include_code=${state.includeCode}&max_nodes=200`)).json();
    if (!isCurrent()) return;
    state.graphData = data;
    state.selectedNode = (data.nodes || []).find((node) => node.id === state.selectedNode?.id) || null;
    // SG-0249: a code-included graph load is the file list the
    // Markdown renderer links against — no extra fetch.
    if (state.includeCode) {
      const files = new Set();
      for (const node of data.nodes || []) {
        if (node.type === 'code' && typeof node.id === 'string'
          && node.id.startsWith('code:') && node.id.includes('#')) {
          files.add(node.id.slice(5).split('#')[0]);
        }
      }
      setKnownWorkspaceFiles(files);
    }
    renderStats(bodyEl);
    layoutAndRender(bodyEl);
    renderDetail(bodyEl);
  } catch (err) {
    if (!isCurrent()) return;
    svg.innerHTML = '<text x="50%" y="50%" text-anchor="middle" class="kn-loading">Could not load graph.</text>';
    // Do not leave a text view describing a graph that failed to load.
    bodyEl.querySelector('#knGraphText')?.replaceChildren();
  } finally {
    if (isCurrent()) {
      svg.setAttribute('aria-busy', 'false');
      bodyEl.querySelector('.kn-graph-wrap')?.classList.remove('is-loading');
      bodyEl.querySelector('[data-kn-skeleton]')?.remove();
    }
  }
}

// --- P3-62 teach-first graph layer ---------------------------------------
// Guided tours, domain view, mind map, graph reviewer. The deterministic
// structure comes from the backend; the UI only renders it and never
// invents notes, labels or relationships of its own.

const TEACH_HUB_COUNT = 8;

/** Deterministic per-node summary (mirrors backend derive_summary). */
function deriveNodeSummary(nd) {
  const meta = nd.metadata || {};
  const kind = meta.kind || nd.type || 'node';
  let loc = meta.file || '';
  if (meta.line) loc += `:${meta.line}`;
  const sig = meta.signature || '';
  return [kind, loc ? `in ${loc}` : '', sig ? `— ${sig}` : ''].filter(Boolean).join(' ');
}

/** The nodes/edges the canvas draws at the current detail level. */
function visibleGraphData(state) {
  const nodes = state.graphData.nodes || [];
  const edges = state.graphData.edges || [];
  if (state.detailLevel !== 'overview') return { nodes, edges };
  const degree = new Map();
  for (const e of edges) {
    degree.set(e.from, (degree.get(e.from) || 0) + 1);
    degree.set(e.to, (degree.get(e.to) || 0) + 1);
  }
  const ranked = [...nodes].sort((a, b) => (degree.get(b.id) || 0) - (degree.get(a.id) || 0)
    || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
  const keep = new Set(ranked.slice(0, TEACH_HUB_COUNT).map((n) => n.id));
  for (const n of nodes) if (n.type === 'wing') keep.add(n.id);
  return {
    nodes: nodes.filter((n) => keep.has(n.id)),
    edges: edges.filter((e) => keep.has(e.from) && keep.has(e.to)),
  };
}

function wireTeachBar(bodyEl) {
  bodyEl.querySelector('#knDomainView')?.addEventListener('click', () => showDomainView(bodyEl));
  bodyEl.querySelector('#knMindMap')?.addEventListener('click', () => showMindMap(bodyEl));
  bodyEl.querySelector('#knTourBtn')?.addEventListener('click', () => generateTour(bodyEl));
  bodyEl.querySelector('#knReviewBtn')?.addEventListener('click', () => runGraphReview(bodyEl));
  bodyEl.querySelector('#knDiagnosisBtn')?.addEventListener('click', () => runArchitectureDiagnosis(bodyEl));
  bodyEl.querySelector('#knWalkthroughBtn')?.addEventListener('click', () => showPrWalkthrough(bodyEl));
}

function setTeachPanel(bodyEl, view, html) {
  const state = knowledgeStates.get(bodyEl);
  const panel = bodyEl.querySelector('#knTeachPanel');
  const domainBtn = bodyEl.querySelector('#knDomainView');
  const mindBtn = bodyEl.querySelector('#knMindMap');
  if (state.teachView === view) {
    state.teachView = null;
    panel.classList.add('hidden');
    panel.innerHTML = '';
    domainBtn?.setAttribute('aria-pressed', 'false');
    mindBtn?.setAttribute('aria-pressed', 'false');
    return;
  }
  state.teachView = view;
  panel.classList.remove('hidden');
  panel.innerHTML = html;
  domainBtn?.setAttribute('aria-pressed', String(view === 'domain'));
  mindBtn?.setAttribute('aria-pressed', String(view === 'mindmap'));
}

const TEACH_NAMES = {
  domain: 'the domain view', mindmap: 'the mind map', tour: 'the guided tour',
  review: 'the graph review', diagnosis: 'the architecture diagnosis',
};

function teachError(bodyEl, view, message, retry) {
  const panel = bodyEl.querySelector('#knTeachPanel');
  panel.classList.remove('hidden');
  knowledgeStates.get(bodyEl).teachView = view;
  // P18-UI11: plain name, announced, and a way to try again — the
  // raw view key ("mindmap") with no retry was the whole error state.
  panel.innerHTML = `<h4>Could not load ${escapeHtml(TEACH_NAMES[view] || view)}</h4>`
    + `<p class="settings-hint" role="alert">${escapeHtml(message)}</p>`
    + (retry ? '<button type="button" class="btn-secondary btn-sm" data-kn-teach-retry>Try again</button>' : '');
  if (retry) {
    panel.querySelector('[data-kn-teach-retry]')?.addEventListener('click', () => {
      knowledgeStates.get(bodyEl).teachView = null;
      retry(bodyEl);
    });
  }
}

async function showDomainView(bodyEl) {
  const state = knowledgeStates.get(bodyEl);
  if (state.teachView === 'domain') { setTeachPanel(bodyEl, 'domain', ''); return; }
  const panel = bodyEl.querySelector('#knTeachPanel');
  panel.classList.remove('hidden');
  panel.innerHTML = '<p class="settings-hint" role="status">Loading domain view…</p>';
  try {
    const data = await graphJson('/code-graph/domains');
    const cols = (data.view?.columns || []).map((col) => {
      const d = col.domain || {};
      const allNodes = col.nodes || [];
      const nodes = allNodes.slice(0, 20);
      return `<div class="kn-domain-col">
        <h4>${escapeHtml(d.label || d.id || '')}${d.label_source ? ` <small class="settings-hint">(${escapeHtml(d.label_source)} label)</small>` : ''}</h4>
        <p class="settings-hint">${escapeHtml(String(d.node_count ?? nodes.length))} nodes · ${escapeHtml(String(d.edge_count ?? 0))} internal edges · snapshot ${escapeHtml(String(d.snapshot || ''))}</p>
        <details><summary>Supporting nodes (${escapeHtml(String(allNodes.length))})</summary>
          <ul>${nodes.map((n) => `<li><code>${escapeHtml(n)}</code></li>`).join('')}</ul>
          ${allNodes.length > nodes.length ? `<p class="settings-hint">Showing the first ${nodes.length} of ${allNodes.length}.</p>` : ''}
        </details>
      </div>`;
    }).join('');
    const cross = (data.view?.edges || []).map((e) => `<li><code>${escapeHtml(e.from_domain)}</code> → <code>${escapeHtml(e.to_domain)}</code> (${escapeHtml(String(e.count))} ${escapeHtml((e.types || []).join(', '))})</li>`).join('');
    setTeachPanel(bodyEl, 'domain', `<h4>Domain view — horizontal graph</h4>
      <p class="settings-hint">Domains are grouped from the graph's structure; every domain lists its supporting nodes. A domain with no supporting nodes is never shown.</p>
      <div class="kn-domain-row">${cols || '<p class="settings-hint">No domains yet — build the code graph first.</p>'}</div>
      ${cross ? `<h5>Across domains</h5><ul>${cross}</ul>` : ''}`);
  } catch (err) {
    teachError(bodyEl, 'domain', err.message, showDomainView);
  }
}

async function showMindMap(bodyEl) {
  const state = knowledgeStates.get(bodyEl);
  if (state.teachView === 'mindmap') { setTeachPanel(bodyEl, 'mindmap', ''); return; }
  const panel = bodyEl.querySelector('#knTeachPanel');
  panel.classList.remove('hidden');
  panel.innerHTML = '<p class="settings-hint" role="status">Loading mind map…</p>';
  try {
    const data = await (await apiFetch(`/knowledge/graph/mind-map?include_code=${state.includeCode}&max_nodes=200`)).json();
    const byId = new Map((data.nodes || []).map((n) => [n.id, n]));
    const links = new Map();
    for (const e of data.edges || []) {
      if (!links.has(e.from)) links.set(e.from, []);
      links.get(e.from).push(e);
    }
    const items = (data.nodes || []).slice(0, 60).map((n) => {
      const outs = (links.get(n.id) || []).map((e) => {
        const target = byId.get(e.to);
        return `<li>${escapeHtml(e.type || 'related')} → ${escapeHtml(target?.label || e.to)}</li>`;
      }).join('');
      return `<li><strong>${escapeHtml(n.label || n.id)}</strong> <small>${escapeHtml(n.kind || '')}</small>${outs ? `<ul>${outs}</ul>` : ''}</li>`;
    }).join('');
    setTeachPanel(bodyEl, 'mindmap', `<h4>Mind map — read-only concept graph</h4>
      <p class="settings-hint">${escapeHtml(String(data.stats?.concepts ?? 0))} concepts · ${escapeHtml(String(data.stats?.relationships ?? 0))} relationships. This view never edits the graph.</p>
      <ul class="kn-mindmap">${items || '<li>No concepts yet — save memories or upload documents.</li>'}</ul>
      ${(data.nodes || []).length > 60 ? `<p class="settings-hint">Showing the first 60 of ${(data.nodes || []).length} concepts.</p>` : ''}`);
  } catch (err) {
    teachError(bodyEl, 'mindmap', err.message, showMindMap);
  }
}

async function generateTour(bodyEl) {
  const panel = bodyEl.querySelector('#knTeachPanel');
  panel.classList.remove('hidden');
  knowledgeStates.get(bodyEl).teachView = 'tour';
  panel.innerHTML = '<p class="settings-hint" role="status">Generating guided tour…</p>';
  try {
    const tour = await (await apiFetch('/code-graph/tour', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ save: true,
        idempotency_key: intentKey('tour', 'save') }),
    })).json();
    intentSettled('tour');
    if (tour.deduplicated && tour.detail) {
      showToast({ type: 'info', title: tour.detail });
    }
    const stops = (tour.stops || []).map((s, i) => `<li>
        <strong>${i + 1}. <code>${escapeHtml(s.node)}</code></strong>
        ${s.note ? `<p>${escapeHtml(s.note)}</p>` : '<p class="settings-hint">Note unavailable (structure-only tour).</p>'}
        ${s.why_next ? `<p class="settings-hint">${escapeHtml(s.why_next)}</p>` : ''}
        ${(s.concepts || []).map((c) => `<p class="settings-hint" data-concept="${escapeHtml(c.concept)}"><strong>${escapeHtml(c.concept)}:</strong> ${escapeHtml(c.explanation)}</p>`).join('')}
      </li>`).join('');
    const notesState = tour.notes_available
      ? ''
      : `<p class="settings-hint">${escapeHtml(tour.notes_unavailable_reason || 'Notes unavailable — structure-only tour.')}</p>`;
    panel.innerHTML = `<h4>Guided tour — ${escapeHtml(tour.project || '')}</h4>
      <p class="settings-hint">Dependency-first order · graph snapshot ${escapeHtml(String(tour.basis?.graph_snapshot || ''))} · ${escapeHtml(String(tour.stops?.length ?? 0))} stops${tour.basis?.cycle_breaks?.length ? ` · cycles broken at ${escapeHtml(tour.basis.cycle_breaks.join(', '))}` : ''}</p>
      ${notesState}
      <ol class="kn-tour">${stops || '<li>No stops — the code graph is empty.</li>'}</ol>
      ${tour.document_id ? `<p><button class="btn-secondary" type="button" id="knTourOpenLib">Open tour in Library</button></p>` : ''}`;
    panel.querySelector('#knTourOpenLib')?.addEventListener('click', () => {
      import('../tabs/tabs.js').then(({ openToolTab }) => openToolTab('library')).catch(() => {});
    });
  } catch (err) {
    intentSettled('tour', err);
    teachError(bodyEl, 'tour', err.message, generateTour);
  }
}

async function runGraphReview(bodyEl) {
  const panel = bodyEl.querySelector('#knTeachPanel');
  panel.classList.remove('hidden');
  knowledgeStates.get(bodyEl).teachView = 'review';
  panel.innerHTML = '<p class="settings-hint" role="status">Reviewing graph…</p>';
  try {
    const report = await graphJson('/code-graph/review');
    const findings = (report.findings || []).map((f) => `<li>
        <strong>${escapeHtml(f.type)}</strong> <small>(${escapeHtml(f.severity || '')})</small>
        <p>${escapeHtml(f.detail || '')}</p>
        ${f.node ? `<p><code>${escapeHtml(f.node)}</code></p>` : ''}
      </li>`).join('');
    const gaps = (report.gaps || []).map((g) => `<li><strong>${escapeHtml(g.type)}</strong><p>${escapeHtml(g.detail || '')}</p></li>`).join('');
    panel.innerHTML = `<h4>Graph review — ${report.clean ? 'clean' : `${plural(report.counts?.findings ?? 0, 'finding')}`}</h4>
      <p class="settings-hint">${escapeHtml(report.absence_note || '')}</p>
      ${findings ? `<ul class="kn-review">${findings}</ul>` : '<p>No findings — the graph is internally consistent.</p>'}
      ${gaps ? `<h5>Gaps (checked, not proven)</h5><ul>${gaps}</ul>` : ''}`;
  } catch (err) {
    teachError(bodyEl, 'review', err.message, runGraphReview);
  }
}


// --- P3-70 architecture diagnosis + PR walkthrough -----------------------
// Deterministic structure from the backend code graph; the UI renders
// findings with their file:line evidence and invents nothing.

async function runArchitectureDiagnosis(bodyEl) {
  const panel = bodyEl.querySelector('#knTeachPanel');
  panel.classList.remove('hidden');
  knowledgeStates.get(bodyEl).teachView = 'diagnosis';
  panel.innerHTML = '<p class="settings-hint" role="status">Diagnosing architecture…</p>';
  try {
    const report = await graphJson('/code-graph/diagnosis');
    const sum = report.summary || {};
    const cycles = (report.cycles || []).map((c) => `<li>
        <strong>Dependency cycle</strong> <small>(${escapeHtml(String(c.size))} files)</small>
        <p>${(c.files || []).map((f) => `<code>${escapeHtml(f)}</code>`).join(' → ')}</p>
        ${(c.edges || []).slice(0, 6).map((e) => `<p class="settings-hint"><code>${escapeHtml(e.file)}:${escapeHtml(String(e.line ?? ''))}</code> imports <code>${escapeHtml(e.to_file)}</code></p>`).join('')}
        ${(c.edges || []).length > 6 ? `<p class="settings-hint">…and ${(c.edges || []).length - 6} more import edges in this cycle.</p>` : ''}
      </li>`).join('');
    const breaks = (report.layer_breaks?.breaks || []).slice(0, 10).map((b) => `<li>
        <strong>Layer break</strong> <small>(${escapeHtml(b.from_layer)} → ${escapeHtml(b.to_layer)})</small>
        <p><code>${escapeHtml(b.file)}:${escapeHtml(String(b.line ?? ''))}</code> ${escapeHtml(b.kind)}s upward into <code>${escapeHtml(b.to_file)}</code></p>
      </li>`).join('');
    const hotspots = (report.hotspots?.symbols || []).slice(0, 8).map((h) => `<li>
        <strong>Hotspot</strong> <code>${escapeHtml(h.symbol)}</code>
        <p class="settings-hint">${plural(h.callers, 'caller')} · ${plural(h.callees, 'callee')} · <code>${escapeHtml(h.file)}:${escapeHtml(String(h.line ?? ''))}</code></p>
      </li>`).join('');
    const pairs = (report.coupling?.pairs || []).slice(0, 8).map((pr) => `<li>
        <strong>Coupled pair</strong> <code>${escapeHtml(pr.from_file)}</code> → <code>${escapeHtml(pr.to_file)}</code>
        <p class="settings-hint">weight ${escapeHtml(String(pr.weight))} (${plural(pr.imports, 'import')}, ${plural(pr.calls, 'call')})</p>
      </li>`).join('');
    panel.innerHTML = `<h4>Architecture diagnosis — ${plural(sum.cycles ?? 0, 'cycle')}, ${plural(sum.layer_breaks ?? 0, 'layer break')}</h4>
      <p><strong>Conclusion:</strong> ${escapeHtml(report.explainer?.conclusion || '')}</p>
      <p class="settings-hint">${escapeHtml(String(sum.files ?? 0))} files · ${escapeHtml(String(sum.symbols ?? 0))} symbols · layers ${escapeHtml((report.layer_breaks?.layers || []).join(' > '))} · ${escapeHtml(report.limitations?.note || '')}</p>
      <ul class="kn-review">${cycles}${breaks}${hotspots}${pairs || '<li>No coupling found in the resolved graph.</li>'}</ul>
      ${(report.layer_breaks?.breaks || []).length > 10 ? `<p class="settings-hint">Showing the first 10 of ${(report.layer_breaks?.breaks || []).length} layer breaks.</p>` : ''}
      ${(report.hotspots?.symbols || []).length > 8 ? `<p class="settings-hint">Showing the first 8 of ${(report.hotspots?.symbols || []).length} hotspots.</p>` : ''}
      ${(report.coupling?.pairs || []).length > 8 ? `<p class="settings-hint">Showing the first 8 of ${(report.coupling?.pairs || []).length} coupled pairs.</p>` : ''}`;
  } catch (err) {
    teachError(bodyEl, 'diagnosis', err.message, runArchitectureDiagnosis);
  }
}

function showPrWalkthrough(bodyEl) {
  const panel = bodyEl.querySelector('#knTeachPanel');
  panel.classList.remove('hidden');
  knowledgeStates.get(bodyEl).teachView = 'walkthrough';
  panel.innerHTML = `<h4>PR walkthrough</h4>
    <p class="settings-hint">Paste a unified diff. Steps are ordered by impact and marked on the architecture diagram; the diff is never applied.</p>
    <textarea id="knWalkDiff" class="provider-key-input" rows="8" aria-label="Unified diff" placeholder="--- a/path/to/file.py&#10;+++ b/path/to/file.py"></textarea>
    <p><button class="btn-secondary" type="button" id="knWalkRun">Walk through change</button></p>
    <div id="knWalkResult"></div>`;
  panel.querySelector('#knWalkRun')?.addEventListener('click', async () => {
    const result = panel.querySelector('#knWalkResult');
    const diff = panel.querySelector('#knWalkDiff')?.value || '';
    if (!diff.trim()) {
      result.innerHTML = '<p class="settings-hint">Paste a unified diff first.</p>';
      return;
    }
    result.innerHTML = '<p class="settings-hint">Walking through change…</p>';
    try {
      const walk = await (await apiFetch('/code-graph/walkthrough', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ diff }),
      })).json();
      const marks = (walk.marks || []).map((m) => `<li><strong>Marked component</strong> <code>${escapeHtml(m.label || m.component_id)}</code> <small>${escapeHtml((m.files || []).join(', '))}</small></li>`).join('');
      const steps = (walk.steps || []).map((st) => `<li>
          <strong>${escapeHtml(String(st.step))}. <code>${escapeHtml(st.file)}</code></strong>
          <small>component ${escapeHtml(st.component_label || '—')} · up to ${plural(st.max_caller_count, 'transitive caller')}</small>
          ${(st.mentioned_symbols || []).map((sym) => `<p><code>${escapeHtml(sym)}</code></p>`).join('')}
          ${(st.risk_notes || []).map((n) => `<p class="settings-hint">${escapeHtml(n)}</p>`).join('')}
          ${st.note ? `<p class="settings-hint">${escapeHtml(st.note)}</p>` : ''}
        </li>`).join('');
      result.innerHTML = `<ul class="kn-review">${marks}${steps || '<li>No files found in that diff.</li>'}</ul>
        <p class="settings-hint">${escapeHtml(walk.limitations || '')}</p>`;
    } catch (err) {
      result.innerHTML = `<p class="settings-hint">Could not walk through change: ${escapeHtml(err.message)}</p>`;
    }
  });
}

// SG-0249: open a workspace file from a Markdown file link.
// Selects the file's first code-graph symbol (the file's code-graph
// presence) and shows its detail panel. The caller opens the
// Knowledge tab first (openToolTab('knowledge')); this function
// ensures code inclusion, loads the graph when it is still empty,
// and reports a file with no symbols instead of guessing.
export async function openCodeFile(path) {
  let bodyEl = null;
  for (let i = 0; i < 40 && !bodyEl; i++) {
    bodyEl = document.getElementById('tabbody-tool-knowledge');
    if (bodyEl && knowledgeStates.has(bodyEl)) break;
    bodyEl = null;
    await new Promise((resolve) => setTimeout(resolve, 50));
  }
  if (!bodyEl) return false;
  const state = knowledgeStates.get(bodyEl);
  // REF-6: the graph lives in the Graph tab now.
  state.showSection?.('graph');
  if (!state.includeCode) {
    state.includeCode = true;
    const checkbox = bodyEl.querySelector('#knIncludeCode');
    if (checkbox) checkbox.checked = true;
    await loadGraph(bodyEl);
  } else if (!(state.graphData.nodes || []).length) {
    await loadGraph(bodyEl);
  }
  const prefix = `code:${path}#`;
  const node = (state.graphData.nodes || []).find(
    (n) => typeof n.id === 'string' && n.id.startsWith(prefix));
  if (!node) {
    showToast({ type: 'info', title: `No code symbols found in ${path}.` });
    return false;
  }
  state.selectedNode = node;
  state.selectedVia = 'file-link';
  renderDetail(bodyEl);
  layoutAndRender(bodyEl);
  const heading = bodyEl.querySelector('#knDetail h4');
  if (heading) {
    heading.setAttribute('tabindex', '-1');
    heading.focus();
  }
  return true;
}

function renderStats(bodyEl) {
  const { graphData } = knowledgeStates.get(bodyEl);
  const s = graphData.stats || {};
  // R-17: singularise at count 1 ("1 chats" -> "1 chat").
  // P4-A4 (F-P2-23, D-P4-A4-2): the code chip is labelled as the current
  // view — "0 code" read as a global count even though the code graph was
  // simply off. Memories/documents/chats are always in the view, so only
  // the code chip (gated by the "Include code graph" toggle) needs it.
  const SINGULAR = { memories: 'memory', documents: 'document', code: 'code', chats: 'chat' };
  // P12-UI5: the graph loader caps each kind (memories/documents 100,
  // chats 50) — a chip at the cap is a view count, not a total, so it
  // reads "100+ documents in view" instead of claiming exactly 100.
  const GRAPH_CAPS = { memories: 100, documents: 100, chats: 50 };
  bodyEl.querySelector('#knStats').innerHTML = ['memories', 'documents', 'code', 'chats'].map((t) => {
    const count = s[t] || 0;
    const capped = GRAPH_CAPS[t] && count >= GRAPH_CAPS[t];
    const label = `${count}${capped ? '+' : ''} ${count === 1 ? SINGULAR[t] : t}`
      + (t === 'code' || capped ? ' in view' : '');
    const note = t === 'code'
      ? 'Code nodes in this view — turn on “Include code graph” to show them'
      : capped ? `Showing the first ${GRAPH_CAPS[t]} — you may have more` : '';
    const title = note ? ` title="${note}"` : '';
    // FIX37-C: the explanation was title-only (hover) — touch and
    // screen-reader users got "0 code in view" with no reason.
    const srNote = note ? `<span class="sr-only"> (${note})</span>` : '';
    return `
    <span class="kn-chip" style="--chip-color:${typeColor(t)}"${title}>
      <i class="fa-solid fa-circle" aria-hidden="true"></i> ${label}${srNote}
    </span>`;
  }).join('');
}

/** Simple force-directed layout: 30 iterations of repulsion + spring forces. */
function forceLayout(nodes, edges, width, height) {
  const pos = new Map();
  const n = nodes.length;
  // Initial: circle
  nodes.forEach((nd, i) => {
    const a = (i / Math.max(n, 1)) * Math.PI * 2;
    pos.set(nd.id, { x: width / 2 + Math.cos(a) * width * 0.35, y: height / 2 + Math.sin(a) * height * 0.35 });
  });
  const adj = new Map();
  for (const e of edges) {
    if (!adj.has(e.from)) adj.set(e.from, []);
    if (!adj.has(e.to)) adj.set(e.to, []);
    adj.get(e.from).push(e.to);
    adj.get(e.to).push(e.from);
  }
  for (let iter = 0; iter < 30; iter++) {
    const forces = new Map();
    for (const nd of nodes) forces.set(nd.id, { x: 0, y: 0 });
    // Repulsion
    for (let i = 0; i < nodes.length; i++) {
      for (let j = i + 1; j < nodes.length; j++) {
        const a = pos.get(nodes[i].id), b = pos.get(nodes[j].id);
        let dx = a.x - b.x, dy = a.y - b.y;
        let d2 = dx * dx + dy * dy;
        if (d2 < 1) { dx = Math.random() - 0.5; dy = Math.random() - 0.5; d2 = 1; }
        const f = 4000 / d2;
        const d = Math.sqrt(d2);
        const fx = (dx / d) * f, fy = (dy / d) * f;
        forces.get(nodes[i].id).x += fx; forces.get(nodes[i].id).y += fy;
        forces.get(nodes[j].id).x -= fx; forces.get(nodes[j].id).y -= fy;
      }
    }
    // Springs
    for (const e of edges) {
      const a = pos.get(e.from), b = pos.get(e.to);
      if (!a || !b) continue;
      const dx = b.x - a.x, dy = b.y - a.y;
      const d = Math.sqrt(dx * dx + dy * dy) || 1;
      const f = (d - 90) * 0.02;
      const fx = (dx / d) * f, fy = (dy / d) * f;
      forces.get(e.from).x += fx; forces.get(e.from).y += fy;
      forces.get(e.to).x -= fx; forces.get(e.to).y -= fy;
    }
    // Apply with damping + bounds
    for (const nd of nodes) {
      const p = pos.get(nd.id), f = forces.get(nd.id);
      p.x = Math.min(Math.max(p.x + f.x * 0.5, 30), width - 30);
      p.y = Math.min(Math.max(p.y + f.y * 0.5, 30), height - 30);
    }
  }
  // D-P4-A1-1: label-aware de-overlap. A label sits beside its node
  // (13px gap, up to 28 chars at ~6.5px/char, flipped left when the
  // right side would cross the canvas edge — the same rule the
  // renderer applies with measured widths). The force pass above only
  // separates node centres, so two labels on one row still collided.
  // Separate overlapping label boxes vertically, a few passes,
  // clamped to the canvas; labels keep their node association because
  // the node centre moves with its box.
  const labelWidth = (nd) => Math.min((nd.label || '').length, 28) * 6.5;
  const labelBox = (nd) => {
    const p = pos.get(nd.id);
    const w = labelWidth(nd);
    const flipped = p.x + 13 + w > width - 8 && p.x - 13 - w >= 8;
    return flipped
      ? { left: p.x - 13 - w, right: p.x - 13, top: p.y - 8, bottom: p.y + 8 }
      : { left: p.x + 13, right: p.x + 13 + w, top: p.y - 8, bottom: p.y + 8 };
  };
  for (let pass = 0; pass < 8; pass++) {
    let moved = false;
    for (let i = 0; i < nodes.length; i++) {
      for (let j = i + 1; j < nodes.length; j++) {
        const a = labelBox(nodes[i]), b = labelBox(nodes[j]);
        const overlapX = Math.min(a.right, b.right) - Math.max(a.left, b.left);
        const overlapY = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
        if (overlapX <= 0 || overlapY <= 0) continue;
        const pa = pos.get(nodes[i].id), pb = pos.get(nodes[j].id);
        const shift = overlapY / 2 + 2;
        if (pa.y <= pb.y) {
          pa.y = Math.max(30, pa.y - shift);
          pb.y = Math.min(height - 30, pb.y + shift);
        } else {
          pb.y = Math.max(30, pb.y - shift);
          pa.y = Math.min(height - 30, pa.y + shift);
        }
        moved = true;
      }
    }
    if (!moved) break;
  }
  return pos;
}

/**
 * SG-0086/SG-0033 canvas keyboard navigation helpers. The graph is
 * rebuilt from scratch on every selection (layoutAndRender clears the
 * SVG), and forceLayout recomputes positions from scratch each time, so
 * arrow movement is topology-based (edge adjacency), never spatial:
 * the node "above" is not stable across re-renders, but the neighbour
 * list is.
 */
// Neighbour ids of a node, in edge order, deduplicated, both directions.
function graphNeighbours(state, nodeId) {
  const seen = new Set();
  const out = [];
  for (const e of state.graphData.edges || []) {
    const other = e.from === nodeId ? e.to : e.to === nodeId ? e.from : null;
    if (other && other !== nodeId && !seen.has(other)) { seen.add(other); out.push(other); }
  }
  return out;
}

// The roving-tabindex node: the selected node if any, else the last
// arrow/click-focused node if it still exists, else the first node.
// Validated on every render so a graph reload never strands the tab stop.
function graphRovingId(state) {
  const nodes = state.graphData.nodes || [];
  if (!nodes.length) return null;
  const ids = new Set(nodes.map((n) => n.id));
  if (state.selectedNode && ids.has(state.selectedNode.id)) return state.selectedNode.id;
  if (state.graphFocusNodeId && ids.has(state.graphFocusNodeId)) return state.graphFocusNodeId;
  return nodes[0].id;
}

function focusGraphNode(bodyEl, nodeId) {
  bodyEl.querySelector(`.kn-node[data-node-id="${CSS.escape(nodeId)}"]`)?.focus();
}

// Show the node tooltip (same text as mouse hover) anchored at a rect.
function showNodeTooltip(bodyEl, nd, rect) {
  const tooltip = bodyEl.querySelector('#knTooltip');
  const wrap = bodyEl.querySelector('.kn-graph-wrap');
  if (!tooltip || !wrap || !rect) return;
  tooltip.textContent = nd.label || nd.id;
  tooltip.classList.remove('hidden');
  const r = wrap.getBoundingClientRect();
  tooltip.style.left = `${rect.right - r.left + 12}px`;
  tooltip.style.top = `${rect.top + rect.height / 2 - r.top - 8}px`;
}

function layoutAndRender(bodyEl) {
  const state = knowledgeStates.get(bodyEl);
  const { graphData, selectedNode } = state;
  const svg = bodyEl.querySelector('#knGraph');
  const wrap = bodyEl.querySelector('.kn-graph-wrap');
  const width = wrap.clientWidth || 800;
  const height = 480;
  svg.setAttribute('viewBox', `0 0 ${width} ${height}`);
  svg.innerHTML = '';

  // P3-62: the detail level filters what the canvas draws (overview:
  // hubs + groups only; deep: the full graph with edge labels). The
  // text view below stays the complete accessible alternative.
  const { nodes, edges } = visibleGraphData(state);

  const emptyBox = bodyEl.querySelector('#knGraphEmpty');
  // P7-UI-1: empty graph collapses; the landing is the filling
  // actions, and graph-only controls (zoom, teach bar) hide.
  wrap.classList.toggle('is-empty', !nodes.length);
  bodyEl.querySelector('.kn-teach-bar')?.classList.toggle('hidden', !nodes.length);
  if (!nodes.length) {
    renderGraphText(bodyEl);
    svg.setAttribute('viewBox', `0 0 ${width} 96`);
    svg.innerHTML = '<text x="50%" y="50%" text-anchor="middle" class="kn-loading">'
      + '<tspan x="50%" dy="-0.4em">No knowledge yet</tspan>'
      + '<tspan x="50%" dy="1.4em">Chat, upload files, or save memories.</tspan></text>';
    if (emptyBox) {
      emptyBox.innerHTML = `<div class="sg-empty">
        <p>Your graph grows from chats, files and saved memories.</p>
        <div class="sg-empty-actions">
          <button type="button" class="btn-primary btn-sm" id="knEmptyAdd">Add your first document</button>
          <button type="button" class="btn-secondary btn-sm" id="knEmptyMemory">Save a memory</button>
        </div>
      </div>`;
      emptyBox.querySelector('#knEmptyAdd').addEventListener('click', () => {
        // REF-6: the ingest form lives in the Files tab now.
        knowledgeStates.get(bodyEl)?.showSection?.('files');
        bodyEl.querySelector('#knIngestUrl')?.focus();
      });
      emptyBox.querySelector('#knEmptyMemory').addEventListener('click', () => {
        knowledgeStates.get(bodyEl)?.showSection?.('memories');
        bodyEl.querySelector('#knPinText')?.focus();
      });
    }
    return;
  }
  if (emptyBox) emptyBox.innerHTML = '';

  const pos = forceLayout(nodes, edges, width, height);
  const g = document.createElementNS('http://www.w3.org/2000/svg', 'g');
  g.setAttribute('id', 'knGraphG');
  svg.appendChild(g);

  // Edges
  for (const e of edges) {
    const a = pos.get(e.from), b = pos.get(e.to);
    if (!a || !b) continue;
    const line = document.createElementNS('http://www.w3.org/2000/svg', 'line');
    line.setAttribute('x1', a.x); line.setAttribute('y1', a.y);
    line.setAttribute('x2', b.x); line.setAttribute('y2', b.y);
    // Phase 7: provenance styling — EXTRACTED solid, INFERRED dashed, AMBIGUOUS dotted
    const prov = (e.provenance || 'EXTRACTED').toUpperCase();
    let cls = 'kn-edge';
    if (prov === 'INFERRED') cls += ' kn-edge-inferred';
    else if (prov === 'AMBIGUOUS') cls += ' kn-edge-ambiguous';
    line.setAttribute('class', cls);
    const title = document.createElementNS('http://www.w3.org/2000/svg', 'title');
    title.textContent = `${prov}${e.source ? ` · ${e.source}` : ''}`;
    line.appendChild(title);
    // Click edge to see provenance in the detail panel
    line.style.cursor = 'pointer';
    line.addEventListener('click', (ev) => {
      ev.stopPropagation();
      showEdgeDetail(bodyEl, e);
    });
    g.appendChild(line);
    // P3-62 deep detail: label every edge with its type + provenance.
    if (state.detailLevel === 'deep') {
      const label = document.createElementNS('http://www.w3.org/2000/svg', 'text');
      label.setAttribute('x', (a.x + b.x) / 2);
      label.setAttribute('y', (a.y + b.y) / 2);
      label.setAttribute('class', 'kn-edge-label');
      label.textContent = `${e.type || ''}${e.provenance ? ` (${e.provenance})` : ''}`;
      g.appendChild(label);
    }
  }

  // Nodes — roving tabindex: exactly one circle is the Tab stop.
  const tooltip = bodyEl.querySelector('#knTooltip');
  // P3-62: the roving node must be one of the VISIBLE nodes (overview
  // hides the rest) or keyboard entry would land on no circle.
  const visibleIds = new Set(nodes.map((n) => n.id));
  const wantedRoving = graphRovingId(state);
  const rovingId = visibleIds.has(wantedRoving) ? wantedRoving : nodes[0]?.id;
  state.graphFocusNodeId = rovingId;
  // P6-B: invisible hit circles under the 18px visible nodes.
  // RT-E: 44px across (r=22), the phone touch minimum — at 26px a
  // thumb tap beside a node missed it. The drawn node and layout are
  // unchanged; keyboard behaviour is unchanged (the visible circle
  // stays the roving Tab stop).
  const hitLayer = document.createElementNS('http://www.w3.org/2000/svg', 'g');
  g.appendChild(hitLayer);
  for (const nd of nodes) {
    const p = pos.get(nd.id);
    const color = typeColor(nd.type);
    const circle = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
    circle.setAttribute('cx', p.x); circle.setAttribute('cy', p.y);
    circle.setAttribute('r', 9);
    circle.setAttribute('fill', color);
    circle.setAttribute('class', 'kn-node' + (selectedNode?.id === nd.id ? ' selected' : ''));
    circle.setAttribute('data-node-id', nd.id);
    // SG-0086/SG-0033: the canvas is keyboard-navigable. Each circle is
    // a named button in the roving tabindex; Left/Right move between
    // connected neighbours and Up/Down walk all nodes in data order
    // (topology, not screen position — positions are recomputed on
    // every render), Enter/Space selects exactly as clicking does, and
    // Escape closes an open detail. Focus shows the same tooltip as
    // mouse hover.
    circle.setAttribute('role', 'button');
    circle.setAttribute('aria-label', `${nd.label || nd.id}, ${nd.type || 'node'} node`);
    circle.setAttribute('tabindex', nd.id === rovingId ? '0' : '-1');
    if (selectedNode?.id === nd.id) circle.setAttribute('aria-current', 'true');
    circle.style.cursor = 'pointer';
    const selectNode = () => {
      state.selectedVia = 'canvas';
      state.graphFocusNodeId = nd.id;
      state.selectedNode = nd; renderDetail(bodyEl); layoutAndRender(bodyEl);
    };
    circle.addEventListener('click', selectNode);
    const hit = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
    hit.setAttribute('cx', p.x); hit.setAttribute('cy', p.y);
    // RAR-F: the 480-tall viewBox renders at min(480px,58vh),
    // so the meet scale shrinks a fixed r=22 disc below 44px
    // on short viewports; compensate so it stays 44 on screen.
    const scale = Math.min(1, (wrap.clientHeight || height) / height);
    hit.setAttribute('r', Math.min(34, 22 / scale));
    hit.setAttribute('class', 'kn-node-hit');
    hit.setAttribute('data-node-id', nd.id);
    hit.setAttribute('aria-hidden', 'true');
    hit.addEventListener('click', selectNode);
    hit.addEventListener('mouseenter', (ev) => {
      showNodeTooltip(bodyEl, nd, { right: ev.clientX, top: ev.clientY, height: 0 });
    });
    hit.addEventListener('mouseleave', () => tooltip.classList.add('hidden'));
    hitLayer.appendChild(hit);
    circle.addEventListener('focus', () => {
      state.graphFocusNodeId = nd.id;
      bodyEl.querySelectorAll('#knGraph .kn-node').forEach((c) => {
        c.setAttribute('tabindex', c.dataset.nodeId === nd.id ? '0' : '-1');
      });
      showNodeTooltip(bodyEl, nd, circle.getBoundingClientRect());
    });
    circle.addEventListener('blur', () => tooltip.classList.add('hidden'));
    circle.addEventListener('keydown', (e) => {
      const key = e.key;
      if (key === 'Enter' || key === ' ') {
        // Select exactly as clicking does, then explicitly focus the
        // rebuilt circle: layoutAndRender destroys the focused element.
        e.preventDefault();
        state.selectedVia = 'canvas';
        state.graphFocusNodeId = nd.id;
        state.graphFromId = null;
        state.selectedNode = nd; renderDetail(bodyEl); layoutAndRender(bodyEl);
        focusGraphNode(bodyEl, nd.id);
        return;
      }
      if (key === 'Escape') {
        // Close whatever detail is open via its Close button (reusing
        // its focus return); if none is open, do nothing.
        const close = bodyEl.querySelector('#knDetailClose');
        if (close) { e.preventDefault(); close.click(); }
        return;
      }
      if (key !== 'ArrowRight' && key !== 'ArrowDown' && key !== 'ArrowLeft'
        && key !== 'ArrowUp' && key !== 'Home' && key !== 'End') return;
      e.preventDefault();
      const neighbours = graphNeighbours(state, nd.id);
      const idx = nodes.findIndex((n) => n.id === nd.id);
      let targetId = null;
      if (key === 'Home') targetId = nodes[0]?.id;
      else if (key === 'End') targetId = nodes[nodes.length - 1]?.id;
      else if (key === 'ArrowDown' || key === 'ArrowUp') {
        // Up/Down walk every node in graph data order (wrapping), so an
        // isolated node is reachable by arrows from anywhere — Left/Right
        // alone could never discover one.
        const step = key === 'ArrowDown' ? 1 : -1;
        targetId = nodes[(idx + step + nodes.length) % nodes.length]?.id;
      } else if (neighbours.length) {
        // Left/Right move between connected neighbours. The neighbour
        // list is a ring with the cursor on the node focus arrived from:
        // ArrowRight steps to the next neighbour, ArrowLeft to the
        // previous one (wrapping). With no anchor (Tab entry, after a
        // selection) Right starts at the first neighbour and Left at
        // the last.
        const anchor = neighbours.indexOf(state.graphFromId);
        if (key === 'ArrowRight') {
          targetId = neighbours[(anchor + 1) % neighbours.length];
        } else {
          targetId = anchor < 0
            ? neighbours[neighbours.length - 1]
            : neighbours[(anchor - 1 + neighbours.length) % neighbours.length];
        }
      } else {
        // Isolated node: Left/Right move in graph data order (wrapping),
        // so traversal never dead-ends.
        const step = key === 'ArrowRight' ? 1 : -1;
        targetId = nodes[(idx + step + nodes.length) % nodes.length]?.id;
      }
      if (targetId && targetId !== nd.id) {
        state.graphFromId = nd.id;
        focusGraphNode(bodyEl, targetId);
      }
    });
    circle.addEventListener('mouseenter', (ev) => {
      showNodeTooltip(bodyEl, nd, { right: ev.clientX, top: ev.clientY, height: 0 });
    });
    circle.addEventListener('mouseleave', () => tooltip.classList.add('hidden'));
    g.appendChild(circle);

    const text = document.createElementNS('http://www.w3.org/2000/svg', 'text');
    text.setAttribute('x', p.x + 13); text.setAttribute('y', p.y + 4);
    text.setAttribute('class', 'kn-label');
    // D-P4-A1-1: truncate with an honest ellipsis (was a silent
    // mid-word cut) and keep the full label on a <title> so hovering
    // the label itself reads it in full.
    const fullLabel = nd.label || '';
    const shownLabel = fullLabel.length > 28 ? `${fullLabel.slice(0, 27)}…` : fullLabel;
    text.textContent = shownLabel;
    const labelTitle = document.createElementNS('http://www.w3.org/2000/svg', 'title');
    labelTitle.textContent = fullLabel;
    text.appendChild(labelTitle);
    g.appendChild(text);
    // SG-0086 200% zoom: a node near the right edge (forceLayout clamps
    // centres to width-30) had its label drawn past the viewBox, where the
    // wrap's overflow:hidden clipped it with no way to read it. Flip a
    // label to the left of its node when it would cross the right edge,
    // and shorten it when neither side fits (very narrow graph).
    const labelLength = text.getComputedTextLength();
    if (p.x + 13 + labelLength > width - 8) {
      if (p.x - 13 - labelLength >= 8) {
        text.setAttribute('x', p.x - 13);
        text.setAttribute('text-anchor', 'end');
      } else {
        const available = Math.max(0, width - 16 - 13);
        const approxChar = labelLength / Math.max(shownLabel.length, 1);
        const keep = Math.max(0, Math.floor(available / Math.max(approxChar, 1)));
        // Shorten the text node only — setting textContent would drop
        // the <title> child. Keep the ellipsis so the cut stays honest.
        text.firstChild.nodeValue = keep > 1 ? `${shownLabel.slice(0, keep - 1)}…` : '';
      }
    }
  }
  applyZoom(bodyEl);
  renderGraphText(bodyEl);
}

/**
 * SG-0086/SG-0033 Knowledge graph keyboard access: the "Read graph" text
 * view following the saved-flow / Mermaid "Read diagram" pattern — a
 * native disclosure listing every node and connection, with a button per
 * node (selects it, exactly like clicking its circle) and per connection
 * (opens the same edge-provenance detail as clicking its line). The SVG
 * canvas itself is also keyboard-navigable now (roving tabindex on the
 * circles, arrow-key neighbour traversal — see layoutAndRender); this
 * view stays the path for edge detail, which has no canvas target. The
 * view is rebuilt only when the node/edge set changes (signature-gated):
 * selection re-renders call layoutAndRender, and rebuilding here would
 * destroy the disclosure's open state and the focused button, so on
 * selection changes only aria-current / the selected class are synced.
 */
function renderGraphText(bodyEl) {
  const state = knowledgeStates.get(bodyEl);
  const box = bodyEl.querySelector('#knGraphText');
  if (!box) return;
  const nodes = state.graphData.nodes || [];
  const edges = state.graphData.edges || [];
  const signature = JSON.stringify([
    nodes.map((n) => [n.id, n.label, n.type]),
    edges.map((e) => [e.from, e.to, e.type, e.provenance, e.source]),
  ]);
  if (box.dataset.signature !== signature) {
    box.dataset.signature = signature;
    if (!nodes.length) { box.innerHTML = ''; return; }
    const byId = new Map(nodes.map((n) => [n.id, n]));
    const nodeName = (n) => escapeHtml(n.label || n.id);
    const endpoint = (id) => {
      const n = byId.get(id);
      return n ? nodeName(n) : escapeHtml(id);
    };
    box.innerHTML = `<details class="create-diagram-text"><summary>Read graph</summary>
      <p>Nodes</p><ul>${nodes.map((n) => `<li><button type="button" class="kn-related-btn kn-graph-node-btn" data-node-id="${escapeHtml(n.id)}">${nodeName(n)}<small>${escapeHtml(n.type || '')}</small></button></li>`).join('')}</ul>
      ${edges.length ? `<p>Connections</p><ul>${edges.map((e, i) => {
        const prov = (e.provenance || 'EXTRACTED').toUpperCase();
        return `<li><button type="button" class="kn-related-btn kn-graph-edge-btn" data-edge-index="${i}">From ${endpoint(e.from)} to ${endpoint(e.to)}${e.type ? `, ${escapeHtml(e.type)}` : ''}${prov !== 'EXTRACTED' ? ` (${escapeHtml(prov)})` : ''}</button></li>`;
      }).join('')}</ul>` : ''}</details>`;
    box.querySelectorAll('.kn-graph-node-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        const target = (state.graphData.nodes || []).find((n) => n.id === btn.dataset.nodeId);
        if (!target) return;
        state.selectedVia = 'text';
        state.selectedNode = target;
        renderDetail(bodyEl);
        layoutAndRender(bodyEl);
      });
    });
    box.querySelectorAll('.kn-graph-edge-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        const edge = (state.graphData.edges || [])[Number(btn.dataset.edgeIndex)];
        if (edge) showEdgeDetail(bodyEl, edge);
      });
    });
  }
  box.querySelectorAll('.kn-graph-node-btn').forEach((btn) => {
    const selected = state.selectedNode?.id === btn.dataset.nodeId;
    btn.classList.toggle('selected', selected);
    if (selected) btn.setAttribute('aria-current', 'true');
    else btn.removeAttribute('aria-current');
  });
}

function applyZoom(bodyEl) {
  const { zoom } = knowledgeStates.get(bodyEl);
  const g = bodyEl.querySelector('#knGraphG');
  if (!g) return;
  const svg = bodyEl.querySelector('#knGraph');
  const vb = svg.viewBox.baseVal;
  const cx = vb.width / 2, cy = vb.height / 2;
  g.setAttribute('transform', `translate(${cx},${cy}) scale(${zoom}) translate(${-cx},${-cy})`);
}

// --- Graph enrichers (P3-39, #76 flowsint pattern) -------------------------
// The node menu lists the registry entries for the selected node's
// type; running one merges the returned delta into the graph the user
// already has — pure addition, never a rewrite (D-P339-5). A failed
// run leaves the graph untouched and reports in the panel (D-P339-6).

function enrichNodeKind(nodeId) {
  if (nodeId.startsWith('file:')) return 'file';
  if (nodeId.startsWith('code:')) return 'symbol';
  if (nodeId.startsWith('ent:')) return 'entity';
  return null;
}

function enrichersForNode(enrichers, nodeId) {
  const kind = enrichNodeKind(nodeId);
  if (!kind) return [];
  return (enrichers || []).filter((e) => (e.input_types || []).includes(kind)
    // D-P339-3: file enrichers also accept a symbol node — a symbol
    // belongs to exactly one file, so the resolution is unambiguous.
    || (kind === 'symbol' && (e.input_types || []).includes('file')));
}

async function ensureEnrichers(bodyEl) {
  const state = knowledgeStates.get(bodyEl);
  if (state.enrichers) return state.enrichers;
  if (!state.enrichersPromise) {
    state.enrichersPromise = (async () => {
      try {
        const data = await (await apiFetch('/knowledge/graph/enrichers')).json();
        state.enrichers = data.enrichers || [];
      } catch {
        state.enrichers = [];
      }
      return state.enrichers;
    })();
  }
  return state.enrichersPromise;
}

async function runEnricher(bodyEl, nodeId, enricherId, btn) {
  const state = knowledgeStates.get(bodyEl);
  const panel = bodyEl.querySelector('#knDetail');
  const status = panel?.querySelector('[data-kn-enrich-status]');
  btn.disabled = true;
  if (status) status.textContent = 'Running…';
  try {
    const data = await (await apiFetch('/knowledge/graph/enrich', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ node_id: nodeId, enricher: enricherId }),
    })).json();
    if (!panel.isConnected) return;
    if ((data.errors || []).length) {
      const msg = data.errors[0].error || 'Enricher failed.';
      if (status) status.textContent = msg;
      showToast({ type: 'error', title: msg });
      return;
    }
    // Merge the delta: only nodes/edges the graph does not already
    // have, by id / from+to+type. Nothing is removed or rewritten.
    const seenNodes = new Set((state.graphData.nodes || []).map((n) => n.id));
    let addedNodes = 0;
    for (const n of data.nodes || []) {
      if (!seenNodes.has(n.id)) { seenNodes.add(n.id); state.graphData.nodes.push(n); addedNodes += 1; }
    }
    const seenEdges = new Set((state.graphData.edges || [])
      .map((e) => `${e.from}|${e.to}|${e.type}`));
    let addedEdges = 0;
    for (const e of data.edges || []) {
      const key = `${e.from}|${e.to}|${e.type}`;
      if (!seenEdges.has(key)) { seenEdges.add(key); state.graphData.edges.push(e); addedEdges += 1; }
    }
    const msg = addedNodes || addedEdges
      ? `Added ${plural(addedNodes, 'node')}, ${plural(addedEdges, 'connection')}.`
      // The delta can name neighbours the graph already holds (the
      // base graph loads every symbol/relation it can fit): report
      // that honestly instead of the delta's counts.
      : `Already in the graph (${plural((data.nodes || []).length, 'neighbour')} found).`;
    showToast({ type: 'success', title: msg });
    // Keep the graph delta, but never replace a newer detail view.
    const stillViewing = btn.isConnected;
    if (stillViewing) renderDetail(bodyEl);
    layoutAndRender(bodyEl);
    if (!stillViewing) return;
    // renderDetail rebuilds the panel, so the status is written
    // after it — writing before would be wiped by the re-render.
    const freshStatus = bodyEl.querySelector('#knDetail [data-kn-enrich-status]');
    if (freshStatus) freshStatus.textContent = msg;
  } catch (err) {
    const msg = err?.message || String(err);
    if (panel.isConnected && status) status.textContent = msg;
    showToast({ type: 'error', title: msg });
  } finally {
    btn.disabled = false;
  }
}

// RT-E: the detail panel replaces the graph on a phone, so phone
// Back closes the panel only (through its Close button, keeping the
// focus return) instead of switching tab underneath it and leaving
// the panel open unseen. One stable closer per mounted view, so
// re-renders and related-node hops never stack Back entries.
function detailBackClose(bodyEl) {
  const state = knowledgeStates.get(bodyEl);
  state.detailBackClose ??= () => {
    const close = bodyEl.querySelector('#knDetailClose');
    if (close) close.click();
    else bodyEl.querySelector('#knDetail')?.classList.add('hidden');
  };
  return state.detailBackClose;
}

function renderDetail(bodyEl) {
  const state = knowledgeStates.get(bodyEl);
  const { graphData, selectedNode } = state;
  const panel = bodyEl.querySelector('#knDetail');
  if (!selectedNode) {
    panel.classList.add('hidden');
    popOverlayHistory(detailBackClose(bodyEl));
    return;
  }
  panel.classList.remove('hidden');
  pushOverlayHistory(detailBackClose(bodyEl));
  const nd = selectedNode;
  const meta = nd.metadata || {};
  const related = (graphData.edges || [])
    .filter((e) => e.from === nd.id || e.to === nd.id)
    .map((e) => {
      const otherId = e.from === nd.id ? e.to : e.from;
      return { ...(graphData.nodes || []).find((n) => n.id === otherId), edgeType: e.type };
    })
    .filter((r) => r.id);

  const metaRows = Object.entries(meta)
    .filter(([, v]) => v !== null && v !== undefined && v !== '')
    .map(([k, v]) => `<div class="insp-row"><span>${escapeHtml(k)}</span><strong>${escapeHtml(String(v).slice(0, 80))}</strong></div>`)
    .join('');

  // P3-39: enrichers for this node (registry fetched once, lazily —
  // the menu appears when it arrives; kinds with no enrichers get
  // no section rather than a dead menu).
  const enrichers = enrichersForNode(state.enrichers || [], nd.id);

  panel.innerHTML = `
    <div class="kn-detail-head">
      <span class="kn-chip" style="--chip-color:${typeColor(nd.type)}">
        <i class="fa-solid fa-circle" aria-hidden="true"></i> ${escapeHtml(nd.type || '')}
      </span>
      <button class="icon-btn" id="knDetailClose" aria-label="Close details"><i class="fa-solid fa-xmark" aria-hidden="true"></i></button>
    </div>
    <h4>${escapeHtml(nd.label || nd.id)}</h4>
    ${state.detailLevel === 'deep' ? `<p class="settings-hint">${escapeHtml(deriveNodeSummary(nd))}</p>` : ''}
    ${metaRows ? `<div class="kn-meta">${metaRows}</div>` : ''}
    ${related.length ? `<h5>Related (${related.length})</h5>
      <ul class="kn-related">${related.slice(0, 12).map((r) => `
        <li><button class="kn-related-btn" data-id="${escapeHtml(r.id)}">
          <i class="fa-solid fa-circle kn-type-dot" style="--chip-color:${typeColor(r.type)}" aria-hidden="true"></i>
          ${escapeHtml((r.label || r.id).slice(0, 40))}
          <small>${escapeHtml(r.edgeType || '')}</small>
        </button></li>`).join('')}</ul>
      ${related.length > 12 ? `<p class="settings-hint">Showing the first 12 of ${related.length} related.</p>` : ''}` : '<p class="settings-hint">No connections.</p>'}
    ${enrichers.length ? `<h5>Expand</h5>
      <div>${enrichers.map((e) => `
        <button class="btn-secondary" type="button" data-enricher="${escapeHtml(e.id)}" title="${escapeHtml(e.description || '')}">${escapeHtml(e.label)}</button>`).join('')}</div>
      <p class="settings-hint" data-kn-enrich-status role="status"></p>` : ''}`;

  const closeButton = panel.querySelector('#knDetailClose');
  closeButton.addEventListener('click', () => {
    const closedId = state.selectedNode?.id;
    const wasCanvas = state.selectedVia === 'canvas';
    state.selectedNode = null;
    state.selectedVia = null;
    panel.classList.add('hidden');
    popOverlayHistory(detailBackClose(bodyEl));
    layoutAndRender(bodyEl);
    // The close button is hidden with the panel, so return focus to
    // where the selection came from: the node circle for a canvas
    // selection (the re-render rebuilt it — focus the new element), the
    // text-view button otherwise, or the graph text view as fallback.
    const fallback = bodyEl.querySelector('#knGraphText summary')
      || bodyEl.querySelector('#knGraphText');
    const target = (wasCanvas && closedId
      && bodyEl.querySelector(`.kn-node[data-node-id="${CSS.escape(closedId)}"]`))
      || (closedId
      && bodyEl.querySelector(`.kn-graph-node-btn[data-node-id="${CSS.escape(closedId)}"]`))
      || fallback;
    target?.focus();
  });
  panel.querySelectorAll('[data-enricher]').forEach((btn) => {
    btn.addEventListener('click', () => {
      void runEnricher(bodyEl, nd.id, btn.dataset.enricher, btn);
    });
  });
  // P3-39: the registry arrives lazily; re-render the panel once it
  // lands so the Expand menu appears without another click.
  if (!state.enrichers) {
    void ensureEnrichers(bodyEl).then(() => {
      // Nodes and connections share the panel. Only the original view
      // still owns this button when the registry finishes loading.
      if (state.selectedNode?.id === nd.id && closeButton.isConnected) renderDetail(bodyEl);
    });
  }
  panel.querySelectorAll('.kn-related-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      const target = (graphData.nodes || []).find((n) => n.id === btn.dataset.id);
      if (target) { state.selectedVia = 'panel'; state.selectedNode = target; renderDetail(bodyEl); layoutAndRender(bodyEl); }
    });
  });
}

/** Phase 7: show edge provenance in the detail panel. */
function showEdgeDetail(bodyEl, edge) {
  const panel = bodyEl.querySelector('#knDetail');
  if (!panel) return;
  panel.classList.remove('hidden');
  pushOverlayHistory(detailBackClose(bodyEl));
  const prov = (edge.provenance || 'EXTRACTED').toUpperCase();
  const provClass = prov === 'INFERRED' ? 'kn-prov-inferred' : prov === 'AMBIGUOUS' ? 'kn-prov-ambiguous' : 'kn-prov-extracted';
  panel.innerHTML = `
    <div class="kn-detail-head">
      <span class="kn-chip ${provClass}">${escapeHtml(prov)}</span>
      <button class="icon-btn" id="knDetailClose" aria-label="Close details"><i class="fa-solid fa-xmark" aria-hidden="true"></i></button>
    </div>
    <h4>Connection</h4>
    <div class="kn-meta">
      <div class="insp-row"><span>From</span><strong>${escapeHtml(edge.from || '')}</strong></div>
      <div class="insp-row"><span>To</span><strong>${escapeHtml(edge.to || '')}</strong></div>
      <div class="insp-row"><span>Type</span><strong>${escapeHtml(edge.type || edge.label || '')}</strong></div>
      <div class="insp-row"><span>Provenance</span><strong>${escapeHtml(prov)}</strong></div>
      ${edge.source ? `<div class="insp-row"><span>Source</span><strong>${escapeHtml(edge.source)}</strong></div>` : ''}
    </div>
    <p class="settings-hint">${prov === 'EXTRACTED' ? 'Directly extracted from data.' : prov === 'INFERRED' ? 'Inferred by heuristic — may be wrong.' : 'Uncertain — verify before trusting.'}</p>`;
  panel.querySelector('#knDetailClose').addEventListener('click', () => {
    panel.classList.add('hidden');
    popOverlayHistory(detailBackClose(bodyEl));
    // Return focus to the text-view button for this connection, if the
    // graph text view is still showing it.
    const index = (knowledgeStates.get(bodyEl)?.graphData.edges || []).indexOf(edge);
    const target = (index >= 0
      && bodyEl.querySelector(`.kn-graph-edge-btn[data-edge-index="${index}"]`))
      || bodyEl.querySelector('#knGraphText summary');
    target?.focus();
  });
}

// --- Search -----------------------------------------------------------------

async function doSearch(bodyEl) {
  const state = knowledgeStates.get(bodyEl);
  const request = ++state.searchRequest;
  const q = bodyEl.querySelector('#knSearch').value.trim();
  const box = bodyEl.querySelector('#knSearchResults');
  const isCurrent = () => box.isConnected && knowledgeStates.get(bodyEl) === state
    && state.searchRequest === request;
  if (!q) { box.classList.add('hidden'); return; }
  // REF-8: one minimum-length rule across the overlapping searches — a
  // 1-character query shows the shared prompt instead of searching.
  if (q.length < SEARCH_MIN_LENGTH) {
    box.innerHTML = `<div class="kn-search-empty" role="status">${SEARCH_MIN_LENGTH_PROMPT}</div>`;
    box.classList.remove('hidden');
    return;
  }
  box.innerHTML = '<div class="kn-search-empty" role="status">Searching…</div>';
  box.classList.remove('hidden');
  try {
    const data = await (await apiFetch(`/knowledge/search?q=${encodeURIComponent(q)}`)).json();
    if (!isCurrent()) return;
    const results = data.results || [];
    if (!results.length) {
      // REF-8: one empty-state wording across the overlapping searches.
      // FIX23-SEC: the query is typed text landing in innerHTML —
      // escape it here (the other searches use textContent, so the
      // shared wording itself stays plain).
      box.innerHTML = `<div class="kn-search-empty" role="status">${escapeHtml(searchNoResults(q))}</div>`;
    } else {
      const byType = Object.create(null);
      for (const r of results) {
        (byType[r.type] = byType[r.type] || []).push(r);
      }
      // G2: "1 results" and "memorys" were shown verbatim; body-text
      // matches showed a bare filename/title with no matched window.
      const GROUP_LABELS = { memory: 'Memories', document: 'Documents', chat: 'Chats', note: 'Notes' };
      box.innerHTML = `<span class="sr-only" role="status">${results.length} result${results.length === 1 ? '' : 's'}</span>` + Object.entries(byType).map(([type, items]) => `
        <div class="kn-search-group">
          <div class="kn-search-type" style="--chip-color:${typeColor(type)}"><i class="fa-solid fa-circle" aria-hidden="true"></i>${escapeHtml(GROUP_LABELS[type] || `${type}s`)}</div>
          ${items.map((r) => `
            <button class="kn-search-item" data-type="${escapeHtml(r.type)}" data-id="${escapeHtml(r.id)}" data-label="${escapeHtml(r.label || r.id)}">
              ${escapeHtml(r.label || r.id)}${r.snippet ? `<span class="kn-search-snippet">${escapeHtml(r.snippet)}</span>` : ''}
            </button>`).join('')}
        </div>`).join('');
      box.querySelectorAll('.kn-search-item').forEach((btn) => {
        btn.addEventListener('click', () => {
          openSearchResult(btn.dataset.type, btn.dataset.id, btn.dataset.label, bodyEl);
          box.classList.add('hidden');
        });
      });
    }
  } catch {
    if (isCurrent()) {
      box.innerHTML = '<div class="kn-search-empty" role="status">Could not search Knowledge. Press Enter to retry.</div>';
    }
  }
}

async function openSearchResult(type, id, label, bodyEl) {
  const state = knowledgeStates.get(bodyEl);
  if (type === 'chat') {
    const { openChat } = await import('../sidebar/sidebar.js');
    openChat(id);
  } else if (type === 'memory') {
    const nd = (state.graphData.nodes || []).find((n) => n.id === `mem:${id}` || n.id === id);
    if (nd) { state.selectedNode = nd; renderDetail(bodyEl); layoutAndRender(bodyEl); }
  }
  if (type === 'memory' || type === 'document') {
    previewKnowledgeResult(type, id, { label, mount: bodyEl, returnFocus: bodyEl.querySelector('#knSearch') });
  }
}

// --- MCP tools ---------------------------------------------------------------
// Knowledge no longer duplicates Library's enable/disable list: Library →
// MCP Servers is the single home for that. This section is only a link there.

function loadMcp(bodyEl) {
  const box = bodyEl.querySelector('#knMcp');
  if (!box) return;
  // REF-6: MCP is a pointer, not a section — one line linking to the
  // canonical home in Library. The button keeps its id.
  box.innerHTML = `Tool servers are managed in Library.
    <button class="btn-secondary btn-sm" id="knMcpOpenLibrary" type="button">
    <i class="fa-solid fa-plug" aria-hidden="true"></i> Open Tool servers in Library
  </button>`;
  box.querySelector('#knMcpOpenLibrary').addEventListener('click', () => {
    import('../tabs/tabs.js').then((m) => m.showToolSection('library', 'mcp')).catch(() => {});
  });
}

// --- Memory browser ------------------------------------------------------------

/** Display labels for memory kinds (backend keys / option values unchanged). */
const KIND_LABELS = { episodic: 'Events', semantic: 'Facts', procedural: 'How-tos' };
function kindLabel(kind) { return KIND_LABELS[kind] || kind || ''; }

/** "Start a chat" button for the "No memories yet" empty states: back to Chat. */
function wireEmptyChatButton(box) {
  box.querySelector('.kn-empty-chat')?.addEventListener('click', () => {
    import('../tabs/tabs.js').then((m) => m.switchTab('main')).catch(() => {});
  });
}

async function loadMemories(bodyEl) {
  const box = bodyEl.querySelector('#knMemories');
  const state = knowledgeStates.get(bodyEl);
  const request = Symbol();
  state.memoryRequest = request;
  const isCurrent = () => box.isConnected && state.memoryRequest === request;
  const kind = bodyEl.querySelector('#knMemKind').value;
  const view = bodyEl.querySelector('#knMemView')?.value || 'list';
  box.innerHTML = '<p class="settings-hint" role="status">Loading memories…</p>';
  try {
    if (view === 'rooms') {
      await loadMemoryRooms(bodyEl, box, isCurrent);
      return;
    }
    const url = kind ? `/memory?kind=${kind}&limit=50` : '/memory?limit=50';
    const items = await (await apiFetch(url)).json();
    if (!isCurrent()) return;
    if (!items.length) {
      box.innerHTML = '<p class="settings-hint">No memories yet.</p><button type="button" class="btn-secondary btn-sm kn-empty-chat">Start a chat</button>';
      wireEmptyChatButton(box);
      return;
    }
    box.innerHTML = items.map((m) => `
      <div class="kn-mem" data-id="${escapeHtml(m.id)}">
        <span class="kn-chip" style="--chip-color:${typeColor('memory')}">${escapeHtml(kindLabel(m.kind))}</span>
        <span class="kn-mem-content">${escapeHtml((m.content || '').slice(0, 160))}</span>
        ${m.room && m.room !== 'default' ? `<span class="kn-mem-room" title="Group / folder">${escapeHtml(m.room)}/${escapeHtml(m.drawer || 'general')}</span>` : ''}
        ${m.importance != null ? `<span class="kn-mem-imp" title="How important Sangam rates this memory (0 to 1)">Importance ${Number(m.importance).toFixed(2)}</span>` : ''}
        <button class="icon-btn kn-mem-edit" title="Edit" aria-label="Edit memory: ${escapeHtml((m.content || '').slice(0, 60))}"><i class="fa-solid fa-pen" aria-hidden="true"></i></button>
        <button class="icon-btn kn-mem-move" title="Move to group/folder" aria-label="Move memory: ${escapeHtml((m.content || '').slice(0, 60))}"><i class="fa-solid fa-folder-open" aria-hidden="true"></i></button>
        <button class="icon-btn kn-mem-del" title="Forget" aria-label="Forget memory: ${escapeHtml((m.content || '').slice(0, 60))}"><i class="fa-solid fa-trash" aria-hidden="true"></i></button>
      </div>`).join('');
    box.querySelectorAll('.kn-mem-edit').forEach((btn, i) => {
      btn.addEventListener('click', () => knowledgeStates.get(bodyEl).editMemory(items[i]));
    });
    box.querySelectorAll('.kn-mem-move').forEach((btn, i) => {
      btn.addEventListener('click', () => knowledgeStates.get(bodyEl).editMemory(items[i], 'room'));
    });
    wireForgetButtons(bodyEl, box, () => loadMemories(bodyEl));
  } catch {
    if (isCurrent()) box.innerHTML = '<p class="settings-hint" role="alert">Memories could not be loaded just now. Your saved memories are safe — open this section again to retry.</p>';
  }
}

/** P3-34: pinned facts — the account's memories in the "pinned" drawer. */
async function loadPinnedFacts(bodyEl) {
  const box = bodyEl.querySelector('#knPinned');
  if (!box) return;
  box.innerHTML = '<p class="settings-hint" role="status">Loading…</p>';
  try {
    const items = await (await apiFetch('/memory/rooms/default/pinned?limit=50')).json();
    if (!box.isConnected) return;
    if (!items.length) {
      box.innerHTML = '<p class="settings-hint">No pinned facts yet. Pin a memory and it stays here, easy to find.</p>';
      return;
    }
    box.innerHTML = items.map((m) => `
      <div class="kn-mem" data-id="${escapeHtml(m.id)}">
        <span class="kn-chip" style="--chip-color:${typeColor('memory')}">pinned</span>
        <span class="kn-mem-content">${escapeHtml((m.content || '').slice(0, 160))}</span>
        <button class="icon-btn kn-pin-edit" title="Edit" aria-label="Edit pinned fact: ${escapeHtml((m.content || '').slice(0, 60))}"><i class="fa-solid fa-pen" aria-hidden="true"></i></button>
        <button class="icon-btn kn-pin-unpin" title="Unpin (keep as an ordinary memory)" aria-label="Unpin fact: ${escapeHtml((m.content || '').slice(0, 60))}"><i class="fa-solid fa-thumbtack" aria-hidden="true"></i></button>
        <button class="icon-btn kn-pin-del" title="Forget" aria-label="Forget pinned fact: ${escapeHtml((m.content || '').slice(0, 60))}"><i class="fa-solid fa-trash" aria-hidden="true"></i></button>
      </div>`).join('');
    box.querySelectorAll('.kn-pin-edit').forEach((btn, i) => {
      btn.addEventListener('click', () => knowledgeStates.get(bodyEl).editMemory(items[i]));
    });
    box.querySelectorAll('.kn-pin-unpin').forEach((btn, i) => {
      btn.addEventListener('click', async () => {
        try {
          await apiFetch(`/memory/${encodeURIComponent(items[i].id)}`, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ drawer: 'general' }),
          });
          showToast({ type: 'success', title: 'Fact unpinned' });
          loadPinnedFacts(bodyEl);
          loadMemories(bodyEl);
        } catch {
          showToast({ type: 'error', title: 'Could not unpin fact' });
        }
      });
    });
    box.querySelectorAll('.kn-pin-del').forEach((btn, i) => {
      btn.addEventListener('click', async () => {
        const approvedForget = await showConfirmDialog({
          title: 'Forget this pinned fact?',
          message: 'Sangam will forget it. You can undo straight after.',
          confirmLabel: 'Forget',
        });
        if (!approvedForget) return;
        try {
          const deleted = await (await apiFetch(
            `/memory/${encodeURIComponent(items[i].id)}`, { method: 'DELETE' }))
            .json().catch(() => ({}));
          const refresh = () => {
            loadPinnedFacts(bodyEl);
            loadMemories(bodyEl);
          };
          forgottenToast('Pinned fact forgotten', deleted, refresh);
          refresh();
        } catch {
          showToast({ type: 'error', title: 'Delete failed' });
        }
      });
    });
  } catch {
    if (box.isConnected) box.innerHTML = '<p class="settings-hint">Could not load pinned facts.</p>';
  }
}

async function runMemoryAction(bodyEl, key, button, run) {
  const actions = knowledgeStates.get(bodyEl).memoryActions;
  if (!button.isConnected || actions.has(key)) return;
  const box = bodyEl.querySelector('#knMemories');
  actions.add(key);
  button.disabled = true;
  box.setAttribute('data-workspace-pending-action', '');
  try {
    await run();
  } finally {
    actions.delete(key);
    box.toggleAttribute('data-workspace-pending-action', actions.size > 0);
    button.disabled = false;
    if (key !== memoryCleanup) {
      const current = box.querySelector(`.kn-mem[data-id="${CSS.escape(key)}"] .kn-mem-del`);
      if (current) current.disabled = false;
    }
  }
}

// RI-A: forgetting is journaled server-side — offer the Undo
// instead of calling it permanent and throwing the handle away.
function forgottenToast(title, deleted, reload) {
  showToast({ type: 'success', title,
    message: deleted?.undo_entry_id ? 'Undo brings it back.' : '',
    ...(deleted?.undo_entry_id ? { action: {
      label: 'Undo', run: async () => {
        await apiFetch(`/undo/${encodeURIComponent(deleted.undo_entry_id)}`,
          { method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: '{}' });
        showToast({ type: 'success', title: 'Memory restored' });
        reload();
      } } } : {}) });
}

function wireForgetButtons(bodyEl, box, reload) {
  const actions = knowledgeStates.get(bodyEl).memoryActions;
  box.querySelectorAll('.kn-mem-del').forEach((button) => {
    const id = button.closest('.kn-mem').dataset.id;
    button.disabled = actions.has(id);
    button.addEventListener('click', async () => {
      if (actions.has(id)) return;
      const approvedForget = await showConfirmDialog({
        title: 'Forget this memory?',
        message: 'Sangam will forget it. You can undo straight after.',
        confirmLabel: 'Forget',
      });
      if (!approvedForget) return;
      return runMemoryAction(bodyEl, id, button, async () => {
        try {
          const deleted = await (await apiFetch(
            `/memory/${encodeURIComponent(id)}`, { method: 'DELETE' }))
            .json().catch(() => ({}));
          const refresh = () => {
            if (!bodyEl.isConnected) return;
            if (box.isConnected) reload();
            else loadMemories(bodyEl);
            loadGraph(bodyEl);
          };
          forgottenToast('Memory forgotten', deleted, refresh);
          refresh();
        } catch {
          showToast({ type: 'error', title: 'Delete failed' });
        }
      });
    });
  });
}

/** Phase 7: browsable rooms/drawers hierarchy. */
async function loadMemoryRooms(bodyEl, box, isCurrent) {
  try {
    const data = await (await apiFetch('/memory/rooms')).json();
    if (!isCurrent()) return;
    const rooms = data.rooms || [];
    if (!rooms.length) {
      box.innerHTML = '<p class="settings-hint">No memories yet.</p><button type="button" class="btn-secondary btn-sm kn-empty-chat">Start a chat</button>';
      wireEmptyChatButton(box);
      return;
    }
    box.innerHTML = rooms.map((room) => `
      <details class="kn-room" ${room.name === 'default' ? 'open' : ''}>
        <summary>
          <i class="fa-solid fa-folder" aria-hidden="true"></i>
          <strong>${escapeHtml(room.name)}</strong>
          <span class="kn-room-count">${room.total} memories</span>
        </summary>
        <div class="kn-drawers">
          ${room.drawers.map((d) => `
            <details class="kn-drawer">
              <summary>
                <i class="fa-solid fa-folder-open" aria-hidden="true"></i>
                ${escapeHtml(d.name)}
                <span class="kn-room-count">${d.count}</span>
              </summary>
              <div class="kn-drawer-mems" data-room="${escapeHtml(room.name)}" data-drawer="${escapeHtml(d.name)}">
                <p class="settings-hint" role="status">Loading…</p>
              </div>
            </details>`).join('')}
        </div>
      </details>`).join('');

    // Lazy-load drawer contents on expand
    box.querySelectorAll('.kn-drawer').forEach((drawerEl) => {
      drawerEl.addEventListener('toggle', async () => {
        if (!drawerEl.open) return;
        const memsEl = drawerEl.querySelector('.kn-drawer-mems');
        if (memsEl.dataset.loaded) return;
        memsEl.dataset.loaded = '1';
        const room = memsEl.dataset.room;
        const drawer = memsEl.dataset.drawer;
        try {
          const items = await (await apiFetch(
            `/memory/rooms/${encodeURIComponent(room)}/${encodeURIComponent(drawer)}`
          )).json();
          if (!memsEl.isConnected) return;
          if (!items.length) {
            memsEl.innerHTML = '<p class="settings-hint">No memories in this folder yet.</p>';
            return;
          }
          memsEl.innerHTML = items.map((m) => `
            <div class="kn-mem" data-id="${escapeHtml(m.id)}">
              <span class="kn-chip" style="--chip-color:${typeColor('memory')}">${escapeHtml(kindLabel(m.kind))}</span>
              <span class="kn-mem-content">${escapeHtml((m.content || '').slice(0, 120))}</span>
              <button class="icon-btn kn-mem-edit" title="Edit" aria-label="Edit memory: ${escapeHtml((m.content || '').slice(0, 60))}"><i class="fa-solid fa-pen" aria-hidden="true"></i></button>
              <button class="icon-btn kn-mem-del" title="Forget" aria-label="Forget memory: ${escapeHtml((m.content || '').slice(0, 60))}"><i class="fa-solid fa-trash" aria-hidden="true"></i></button>
            </div>`).join('');
          memsEl.querySelectorAll('.kn-mem-edit').forEach((btn, i) => {
            btn.addEventListener('click', () => knowledgeStates.get(bodyEl).editMemory({
              ...items[i],
              room: items[i].room || room,
              drawer: items[i].drawer || drawer,
            }));
          });
          wireForgetButtons(bodyEl, memsEl, () => {
            delete memsEl.dataset.loaded;
            if (drawerEl.open) {
              drawerEl.open = false;
              drawerEl.open = true;
            }
          });
        } catch {
          if (memsEl.isConnected) {
            delete memsEl.dataset.loaded;
            memsEl.innerHTML = '<p class="settings-hint">Could not load. Reopen the folder to retry.</p>';
          }
        }
      });
    });
  } catch {
    if (isCurrent()) box.innerHTML = '<p class="settings-hint">Could not load rooms.</p>';
  }
}

async function tidyMemories(bodyEl) {
  const button = bodyEl.querySelector('#knTidy');
  if (button.disabled) return;
  const approvedCleanup = await showConfirmDialog({
    title: 'Clean up old memories?',
    message: 'Memories that are no longer used will be permanently removed.',
    confirmLabel: 'Clean up',
  });
  if (!approvedCleanup) return;
  return runMemoryAction(bodyEl, memoryCleanup, button, async () => {
    try {
      const data = await (await apiFetch('/memory/consolidate', { method: 'POST' })).json();
      // RI-A: consolidate returns pruned/decayed/kept — reading
      // the old key always fell back to a bare "Done."
      showToast({ type: 'success', title: 'Memories cleaned up',
        message: data.pruned != null
          ? `${data.pruned} old ${data.pruned === 1 ? 'memory' : 'memories'} removed.`
          : 'Done.' });
      if (bodyEl.isConnected) {
        loadMemories(bodyEl);
        loadGraph(bodyEl);
      }
    } catch {
      showToast({ type: 'error', title: 'Clean-up failed' });
    }
  });
}

function exportArray(records) {
  if (!Array.isArray(records)) throw new Error('Invalid export data');
  return records;
}

async function exportMemories(button) {
  if (button.hasAttribute('aria-disabled')) return;
  const signal = getSettingsAccount()?.signal;
  button.setAttribute('aria-disabled', 'true');
  try {
    const response = await apiFetch('/memory/export?all=true', { signal, cache: 'no-store', redirect: 'error' });
    // RAV judge: a JSON error body saved as the memories
    // file with a success toast; an error reply downloads
    // nothing.
    if (!response.ok) throw new Error('Memory export failed');
    const file = await response.blob();
    if (!file.type.startsWith('application/json')) throw new Error('Invalid memory export');
    if (!button.isConnected || signal?.aborted) return;
    downloadBlob(file, 'sangam-memories.json');
    showToast({ type: 'success', title: 'Memories exported' });
  } catch {
    if (button.isConnected && !signal?.aborted) showToast({ type: 'error', title: 'Memory export failed' });
  } finally {
    button.removeAttribute('aria-disabled');
  }
}

async function exportKnowledge(button) {
  if (button.hasAttribute('aria-disabled')) return;
  const signal = getSettingsAccount()?.signal;
  const fetchJson = async (path) => {
    const data = await (await apiFetch(path, { signal, cache: 'no-store' })).json();
    // RAY judge: a {detail} error reply was read as an
    // export section beside {error}.
    if (!data || typeof data.error === 'string'
      || typeof data.detail === 'string') throw new Error('Export section unavailable');
    return data;
  };
  const fetchDocuments = async (section) => {
    const documents = [];
    let path = '/files?offset=0';
    try {
      while (true) {
        const page = await fetchJson(path);
        const files = exportArray(page.files);
        if (typeof page.has_more !== 'boolean' || (page.has_more && !files.length)) {
          throw new Error('Invalid file export page');
        }
        documents.push(...files);
        if (!page.has_more) break;
        const last = files.at(-1);
        if (!last?.created_at || !last?.id) throw new Error('File export cursor missing');
        const next = '/files?' + new URLSearchParams({
          cursor_created_at: last.created_at, cursor_id: last.id,
        });
        if (path === next) throw new Error('File export cursor did not advance');
        path = next;
      }
    } catch (err) {
      if (!documents.length || signal?.aborted) throw err;
      section.status = 'partial';
    }
    return documents;
  };
  const exportedAt = new Date().toISOString();
  const sections = {
    memories: async () => exportArray(await fetchJson('/memory/export')),
    code_graph: async () => {
      const graph = await fetchJson('/code-graph/export?format=json');
      exportArray(graph.nodes);
      exportArray(graph.edges);
      return graph;
    },
    notebooks: async () => exportArray((await fetchJson('/notebooks')).notebooks),
    documents: fetchDocuments,
  };
  button.setAttribute('aria-disabled', 'true');
  try {
    const names = Object.keys(sections);
    const sectionStatus = Object.fromEntries(names.map((name) => [name, { status: 'included' }]));
    sectionStatus.memories.max_records = MEMORY_EXPORT_LIMIT;
    const results = await Promise.allSettled(names.map((name) => sections[name](sectionStatus[name])));
    if (!button.isConnected || signal?.aborted) return;
    const bundle = {
      exported_at: exportedAt,
      section_status: sectionStatus,
      memories: [], code_graph: null, notebooks: [], documents: [],
    };
    const unavailable = [];
    const incomplete = [];
    results.forEach((result, index) => {
      const name = names[index];
      const label = name.replace('_', ' ');
      if (result.status === 'fulfilled') {
        bundle[name] = result.value;
        if (sectionStatus[name].status === 'partial') incomplete.push(label);
      } else {
        sectionStatus[name].status = 'unavailable';
        unavailable.push(label);
      }
    });
    if (unavailable.length === names.length) {
      showToast({ type: 'error', title: 'Knowledge export failed' });
      return;
    }
    downloadText(JSON.stringify(bundle, null, 2), 'sangam-knowledge-export.json', 'application/json');
    const notices = [];
    if (unavailable.length) notices.push('Unavailable: ' + unavailable.join(', '));
    if (incomplete.length) notices.push('Incomplete: ' + incomplete.join(', '));
    showToast({
      type: notices.length ? 'info' : 'success',
      title: 'Knowledge exported',
      message: notices.join('. '),
    });
  } catch {
    if (button.isConnected && !signal?.aborted) showToast({ type: 'error', title: 'Knowledge export failed' });
  } finally {
    button.removeAttribute('aria-disabled');
  }
}

/** Phase 2 remainder: hybrid retrieval with citations. */
async function retrieveDocuments(bodyEl) {
  const q = bodyEl.querySelector('#knRetrieveQ').value.trim();
  const box = bodyEl.querySelector('#knRetrieveResults');
  if (!q) { box.innerHTML = '<p class="settings-hint">Type a question first.</p>'; return; }
  box.innerHTML = '<p class="settings-hint">Retrieving…</p>';
  try {
    const data = await (await apiFetch(`/knowledge/retrieve?q=${encodeURIComponent(q)}`)).json();
    const results = data.results || [];
    if (!results.length) {
      box.innerHTML = '<p class="settings-hint">No matching documents. Upload a document or save a web page first.</p>';
      return;
    }
    box.innerHTML = results.map((r) => {
      const c = r.citation || {};
      // P3-25 (#88 RAG-Anything): modality chip (non-text only),
      // belongs_to section chain, and the structured interpretation
      // for table / equation elements — the element is shown with its
      // context, not as a lone flattened chunk.
      const modality = r.modality || 'text';
      const modalityChip = modality !== 'text'
        ? `<span class="kn-chip" style="--chip-color:${typeColor('document')}">${escapeHtml(modality)}</span>` : '';
      const chain = Array.isArray(r.context_chain) ? r.context_chain : [];
      const chainLine = chain.length > 1
        ? `<br><span class="settings-hint">${escapeHtml(chain.slice(1).map((n) => n.label).join(' › '))}</span>` : '';
      const interp = r.interpretation || null;
      let interpLine = '';
      if (interp && modality === 'table') {
        const trends = Array.isArray(interp.trends) && interp.trends.length
          ? ` — ${escapeHtml(interp.trends.join('; '))}` : '';
        interpLine = `<br><span class="settings-hint">Table: ${escapeHtml((interp.headers || []).join(', '))} · ${interp.row_count || 0} rows${trends}</span>`;
      } else if (interp && modality === 'equation') {
        interpLine = `<br><span class="settings-hint">Equation: ${escapeHtml(interp.latex || '')}</span>`;
      } else if (interp && modality === 'visual') {
        interpLine = `<br><span class="settings-hint">Image: ${escapeHtml(interp.alt || 'untitled')} · caption pending a vision model</span>`;
      }
      const incomplete = r.context_complete === false
        ? `<br><span class="settings-hint">Context incomplete — indexed before structural metadata was added.</span>` : '';
      return `<div class="kn-mem">
        <span class="kn-chip" style="--chip-color:${typeColor('document')}">${escapeHtml(c.source || 'vector')}</span>
        ${modalityChip}
        <span class="kn-mem-content"><strong>${escapeHtml(c.filename || r.filename || '')}</strong>${c.chunk_index != null ? ` · chunk ${c.chunk_index}` : ''}<br>${escapeHtml(c.excerpt || r.text || '')}${chainLine}${interpLine}${incomplete}</span>
      </div>`;
    }).join('');
  } catch {
    box.innerHTML = '<p class="settings-hint">Retrieval failed.</p>';
  }
}

/** Phase 2 remainder: ingest a public page as a document.
 * P17-EXTRACT: "Read page" previews the clean structured result
 * (title, outline, text, counts) before anything is saved; the
 * preview's Save button stores it in Knowledge. Errors are the
 * backend's plain-language reasons (paywall, JavaScript-only,
 * blocked) — never a fake preview. */
function wirePageIngestion(bodyEl) {
  const form = bodyEl.querySelector('#knIngestForm');
  const input = form.querySelector('#knIngestUrl');
  const button = form.querySelector('#knIngestBtn');
  const readButton = form.querySelector('#knExtractBtn');
  const status = bodyEl.querySelector('#knIngestStatus');
  const preview = bodyEl.querySelector('#knExtractPreview');
  const updateDraft = () => setWorkspaceDraftStatus(form, Boolean(input.value.trim()));
  input.addEventListener('input', updateDraft);
  readButton?.addEventListener('click', async () => {
    const url = input.value.trim();
    if (readButton.disabled || !url) {
      if (!url) status.textContent = 'Paste a web page address first.';
      return;
    }
    readButton.disabled = true;
    status.textContent = 'Reading…';
    try {
      const data = await (await apiFetch('/knowledge/extract', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url }),
      })).json();
      if (!form.isConnected) return;
      status.textContent = '';
      const meta = data.metadata || {};
      const kindLabel = { feed: 'Feed', pdf: 'PDF', csv: 'Spreadsheet data',
        json: 'Data file', text: 'Plain text' }[data.kind] || '';
      const metaBits = [kindLabel, meta.author,
        meta.published ? String(meta.published).slice(0, 10) : '',
        `${data.word_count} words`, `about ${data.reading_time_minutes} min to read`,
        `${(data.links || []).length} links`, `${(data.images || []).length} images`,
        `${(data.tables || []).length} tables`,
        (data.entries || []).length ? `${data.entries.length} entries` : '',
        (data.feeds || []).length ? `${data.feeds.length} feed${data.feeds.length === 1 ? '' : 's'} found` : '',
      ].filter(Boolean);
      const outline = (data.headings || []).slice(0, 30)
        .map((h) => `<li>${escapeHtml(h.text)}</li>`).join('');
      // P18-EXTRACT: feed entries and spreadsheet-ready tables.
      const entries = (data.entries || []).slice(0, 20).map((entry) => {
        // FIX21-SEC: a scheme regex let https://trusted@evil
        // through — the entry title hid the real host. webLink
        // rejects userinfo like every other outbound link.
        const safeUrl = webLink(entry.url);
        const title = safeUrl
          ? `<a href="${escapeHtml(safeUrl)}" target="_blank" rel="noopener noreferrer">${escapeHtml(entry.title || 'Untitled')}</a>`
          : escapeHtml(entry.title || 'Untitled');
        return `<li>${title}${entry.published ? ` <span class="settings-hint">${escapeHtml(String(entry.published).slice(0, 16))}</span>` : ''}</li>`;
      }).join('');
      const tableButtons = (data.tables || []).map((table, i) =>
        `<button type="button" class="btn-secondary kn-extract-csv" data-table="${i}">Download table ${i + 1} (.csv)</button>`).join('');
      const warnings = (data.warnings || [])
        .map((w) => `<p class="settings-hint">${escapeHtml(w)}</p>`).join('');
      preview.innerHTML = `<div class="kn-extract-preview">
          <h4>${escapeHtml(data.title || 'Untitled page')}</h4>
          <p class="settings-hint">${escapeHtml(metaBits.join(' · '))}</p>
          ${meta.description ? `<p class="settings-hint">${escapeHtml(meta.description)}</p>` : ''}
          ${warnings}
          ${entries ? `<ul class="kn-extract-outline">${entries}</ul>` : ''}
          ${outline ? `<ul class="kn-extract-outline">${outline}</ul>` : ''}
          ${(data.entries || []).length > 20 ? `<p class="settings-hint">Showing the first 20 of ${(data.entries || []).length} entries.</p>` : ''}
          ${(data.headings || []).length > 30 ? `<p class="settings-hint">Outline shows the first 30 of ${(data.headings || []).length} headings. The full text below has everything.</p>` : ''}
          <p class="kn-extract-text"></p>
          <div class="kn-extract-actions">
            <button type="button" class="btn-secondary" id="knExtractSaveBtn">Save to Knowledge</button>
            ${tableButtons}
          </div>
        </div>`;
      preview.querySelectorAll('.kn-extract-csv').forEach((btn) => {
        btn.addEventListener('click', () => {
          const table = (data.tables || [])[Number(btn.dataset.table)];
          if (!table?.csv) return;
          const blob = new Blob([table.csv], { type: 'text/csv' });
          const link = document.createElement('a');
          link.href = URL.createObjectURL(blob);
          link.download = `table-${Number(btn.dataset.table) + 1}.csv`;
          link.click();
          URL.revokeObjectURL(link.href);
        });
      });
      // Page text goes in as text, never markup.
      preview.querySelector('.kn-extract-text').textContent = data.markdown || '';
      const saveButton = preview.querySelector('#knExtractSaveBtn');
      saveButton.addEventListener('click', async () => {
        if (saveButton.disabled) return;
        saveButton.disabled = true;
        status.textContent = 'Saving page…';
        try {
          const saved = await (await apiFetch('/knowledge/extract', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ url, save: true,
              idempotency_key: intentKey('extract-save', url) }),
          })).json();
          intentSettled('extract-save');
          if (!form.isConnected) return;
          showToast({ type: 'success', title: 'Page saved' });
          status.textContent = saved.saved?.deduped
            ? 'This page is already in your knowledge.'
            : `Added ${saved.saved?.filename || 'the page'} to your knowledge.`;
          if (input.value.trim() === url) input.value = '';
          updateDraft();
          loadGraph(bodyEl);
        } catch (err) {
          intentSettled('extract-save', err);
          if (form.isConnected) status.textContent = `Could not save that page: ${err?.message || String(err)}`;
        } finally {
          saveButton.disabled = false;
        }
      });
    } catch (err) {
      if (form.isConnected) status.textContent = `Could not read that page: ${err?.message || String(err)}`;
    } finally {
      readButton.disabled = false;
    }
  });
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const url = input.value.trim();
    if (button.disabled || !url) return;
    button.disabled = true;
    form.setAttribute('data-workspace-pending-action', '');
    status.textContent = 'Fetching page…';
    try {
      const data = await (await apiFetch('/knowledge/ingest-url', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url }),
      })).json();
      showToast({ type: 'success', title: 'Web page saved' });
      if (!form.isConnected) return;
      if (input.value.trim() === url) input.value = '';
      updateDraft();
      status.textContent = `Added ${data.filename} to your knowledge.`;
      loadGraph(bodyEl);
    } catch (err) {
      if (form.isConnected) status.textContent = `Could not add that page: ${err?.message || String(err)}`;
    } finally {
      button.disabled = false;
      form.removeAttribute('data-workspace-pending-action');
    }
  });
}

/** SG-0010 (D-UIP2-1): frontend caller for Knowledge crawls. The
 * POST is synchronous server-side, so the tab keeps its pending
 * marker for the whole crawl and the close dialog warns; the job is
 * also mirrored onto Runs by the backend, so progress is
 * visible there too. Approval is explicit in the UI because the
 * backend 422s without approved: true. */
function wireCrawl(bodyEl) {
  const form = bodyEl.querySelector('#knCrawlForm');
  const urlInput = form.querySelector('#knCrawlUrl');
  const maxInput = form.querySelector('#knCrawlMax');
  const approvedInput = form.querySelector('#knCrawlApproved');
  const button = form.querySelector('#knCrawlBtn');
  const status = bodyEl.querySelector('#knCrawlStatus');
  const updateDraft = () => setWorkspaceDraftStatus(form, Boolean(urlInput.value.trim()));
  urlInput.addEventListener('input', updateDraft);
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const seedUrl = urlInput.value.trim();
    if (button.disabled || !seedUrl) return;
    if (!approvedInput.checked) {
      status.textContent = 'Crawling fetches third-party sites — tick the approval box to start.';
      return;
    }
    button.disabled = true;
    form.setAttribute('data-workspace-pending-action', '');
    status.textContent = `Crawling ${seedUrl}…`;
    const jobId = startJob({
      kind: 'crawl',
      title: `Crawl ${seedUrl.slice(0, 60)}`,
      workspaceId: bodyEl.closest('.tool-tab-body')?.id,
    });
    try {
      const data = await (await apiFetch('/knowledge/crawl', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ seed_url: seedUrl, max_pages: Number(maxInput.value) || 20, approved: true }),
      })).json();
      finishJob(jobId, data.cancelled ? 'stopped' : 'done');
      showToast({ type: 'success', title: 'Crawl finished' });
      if (!form.isConnected) return;
      if (urlInput.value.trim() === seedUrl) urlInput.value = '';
      approvedInput.checked = false;
      updateDraft();
      status.textContent = `Crawled ${plural(data.indexed, 'page')} into Knowledge`
        + (data.cancelled ? ' (cancelled — pages already fetched were kept).' : '.');
      loadGraph(bodyEl);
    } catch (err) {
      finishJob(jobId, 'failed', err?.message || String(err));
      if (form.isConnected) status.textContent = `Crawl failed: ${err?.message || String(err)}`;
    } finally {
      button.disabled = false;
      form.removeAttribute('data-workspace-pending-action');
    }
  });
}

// --- Batch 9: Memory & Research ------------------------------------------

function initMemoryResearch(bodyEl) {
  const obsForm = bodyEl.querySelector('#mrObsForm');
  const obsBtn = bodyEl.querySelector('#mrObsAddBtn');
  const obsClaim = bodyEl.querySelector('#mrObsClaim');
  const obsKind = bodyEl.querySelector('#mrObsKind');
  const obsStatus = bodyEl.querySelector('#mrObsStatus');
  const syncObservationDraft = () => setWorkspaceDraftStatus(obsForm, Boolean(obsClaim.value.trim()));
  obsClaim.addEventListener('input', syncObservationDraft);
  obsForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const claim = obsClaim.value.trim();
    const kind = obsKind.value;
    if (!claim || obsBtn.disabled) return;
    obsBtn.disabled = true;
    obsForm.setAttribute('data-workspace-pending-action', '');
    obsStatus.textContent = 'Saving observation…';
    try {
      const data = await (await apiFetch('/memory/observations', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ kind, claim, evidence: [] }),
      })).json();
      if (!obsForm.isConnected) return;
      if (obsClaim.value.trim() === claim && obsKind.value === kind) obsClaim.value = '';
      syncObservationDraft();
      obsStatus.textContent = data.created ? 'Observation saved.' : 'Observation strengthened.';
      loadObservations(bodyEl);
    } catch (err) {
      if (obsForm.isConnected) obsStatus.textContent = `Could not save observation: ${err?.message || String(err)}`;
    } finally {
      obsBtn.disabled = false;
      obsForm.removeAttribute('data-workspace-pending-action');
    }
  });
  bodyEl.querySelector('#mrPackBtn').addEventListener('click', async () => {
    const box = bodyEl.querySelector('#mrPackStatus');
    box.innerHTML = '<p class="settings-hint">Packing…</p>';
    try {
      const res = await apiFetch('/knowledge/packs', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ path: bodyEl.querySelector('#mrPackPath').value.trim() }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(plainApiMessage(res.status, data.detail));
      box.innerHTML = `<p class="settings-hint">Packed ${plural(data.files.length, 'file')}, about ${data.total_tokens_estimate} tokens (estimate) in ${plural(data.chunk_count, 'chunk')}. ${plural(data.filtered.length, 'file')} left out for safety.</p>`;
    } catch (err) {
      box.innerHTML = `<p class="settings-hint">Pack failed: ${escapeHtml(err?.message || String(err))}</p>`;
    }
  });
  loadObservations(bodyEl);
  loadMemoryNotes(bodyEl);
}


async function loadObservations(bodyEl) {
  const box = bodyEl.querySelector('#mrObsList');
  const state = knowledgeStates.get(bodyEl);
  const request = Symbol();
  state.observationRequest = request;
  const isCurrent = () => box.isConnected && state.observationRequest === request;
  box.innerHTML = '<p class="settings-hint" role="status">Loading…</p>';
  try {
    const data = await (await apiFetch('/memory/observations?limit=20')).json();
    if (!isCurrent()) return;
    const items = data.observations || [];
    if (!items.length) {
      box.innerHTML = '<p class="settings-hint">No observations yet. Save a belief above with its evidence, and it will appear here with a proof count.</p>';
      return;
    }
    box.innerHTML = items.map((o) => `<div class="kn-mem-row"><span class="kn-chip">${escapeHtml(o.kind)}</span><span class="kn-mem-content">${escapeHtml(o.claim)}<br>Proof: ${plural(o.proof_count, 'evidence item')} · strength ${o.strength}</span></div>`).join('');
  } catch {
    if (isCurrent()) box.innerHTML = '<p class="settings-hint">Could not load observations.</p>';
  }
}

async function loadMemoryNotes(bodyEl) {
  const box = bodyEl.querySelector('#mrNotesList');
  box.innerHTML = '<p class="settings-hint" role="status">Loading…</p>';
  try {
    const data = await (await apiFetch('/memory/notes')).json();
    const items = data.notes || [];
    if (!items.length) {
      box.innerHTML = `<p class="settings-hint">${escapeHtml(data.empty_state || 'No memory notes yet.')}</p>`;
      return;
    }
    box.innerHTML = items.map((n) => `<div class="kn-mem-row"><span class="kn-chip">${escapeHtml(n.type)}</span><span class="kn-mem-content"><strong>${escapeHtml(n.title)}</strong> (${escapeHtml(n.created || '')})<br>${escapeHtml(n.preview || '')}</span></div>`).join('');
  } catch {
    box.innerHTML = '<p class="settings-hint">Could not load memory notes.</p>';
  }
}
