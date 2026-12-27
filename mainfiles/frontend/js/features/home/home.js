/**
 * Home view + Doctor (Sangam-native).
 *
 * Home: "continue where you left off" (recent chats + jobs), suggested
 * starts based on enabled features, and setup status (provider check).
 * Doctor: health checks with status pills, fix actions, and a
 * redacted diagnostics export.
 */
import { apiFetch } from '../../shared/http.js';
import { getFeatures } from '../../shared/features.js';
import { downloadText } from '../../shared/downloads.js';
import { showToast } from '../../shared/toast.js';
import { copyTextToClipboard, escapeHtml } from '../../shared/utils.js';
import { getJobs } from '../../core/jobs.js';
import { showTool, showToolSection, showToolSub } from '../tabs/tabs.js';
import { getSetting } from '../../shared/settings_store.js';
import { rememberedCount, rememberCount, skeletonCards, skeletonRows } from '../../shared/surface.js';


// ---------------------------------------------------------------------------
// Home
// ---------------------------------------------------------------------------

// P11-UI4: everyday starts first (plain language, works without AI
// where possible). The old list led with Code agent / Design
// prototypes / Agent teams and duplicated cards from "Everything in
// Sangam" below; developer starts live there, one scroll deeper.
const SUGGESTED_STARTS = [
  { id: 'new-chat', tool: null, icon: 'fa-message', title: 'New chat',
    desc: 'Ask anything — a fresh conversation.', feature: null },
  { id: 'document', tool: 'create.documents', icon: 'fa-file-lines', title: 'Write a document',
    desc: 'Letters, notes and pages; export PDF or Word. No AI needed.', feature: null },
  { id: 'spreadsheet', tool: 'create.documents', icon: 'fa-table-cells', title: 'Spreadsheet',
    desc: 'Rows and numbers, like a monthly budget. No AI needed.', feature: null },
  { id: 'poster', tool: 'create.poster', icon: 'fa-image', title: 'Make a poster',
    desc: 'Festival, birthday or sale poster by hand. No AI needed.', feature: null },
  { id: 'calendar', tool: 'work.calendar', icon: 'fa-calendar-days', title: 'Calendar',
    desc: 'Events and reminders in your own time zone.', feature: null },
  { id: 'email', tool: 'work.email', icon: 'fa-envelope', title: 'Email',
    desc: 'Inbox and drafts. Sending always asks first.', feature: null },
];

function timeAgo(ts) {
  if (!Number.isFinite(ts)) return '';
  const s = Math.max(0, Math.floor((Date.now() - ts) / 1000));
  if (s < 60) return 'just now';
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  return `${Math.floor(s / 86400)}d ago`;
}

function jobStatusIcon(status) {
  return { running: 'fa-circle-play', 'needs-you': 'fa-hand', done: 'fa-circle-check',
           failed: 'fa-circle-exclamation', paused: 'fa-circle-pause' }[status] || 'fa-circle';
}

export async function renderHome(bodyEl) {
  bodyEl.innerHTML = `
    <div class="home-view">
      <div class="home-hero">
        <p class="home-sub">Pick up where you left off, or start something new.</p>
      </div>
      <div id="homeSetup" class="home-setup"></div>
      <div id="homeEveryday" style="min-height:${(() => { try { const h = Number(localStorage.getItem(`sg-home-everyday-h-${window.innerWidth <= 760 ? 'm' : 'd'}`)); return h > 0 ? `${Math.min(h, 1600)}px` : ''; } catch { return ''; } })()}"></div>
      <section class="home-section">
        <h3><i class="fa-solid fa-clock-rotate-left" aria-hidden="true"></i> Continue where you left off</h3>
        <div id="homeRecent" class="home-recent">${skeletonRows(rememberedCount('home-recent', 3), 'sg-skel-row', 'Loading recent chats…')}</div>
      </section>
      <section class="home-section">
        <h3><i class="fa-solid fa-list-check" aria-hidden="true"></i> Needs attention</h3>
        <div id="homeSuggestions" class="home-recent">${skeletonRows(rememberedCount('home-needs', 1), 'sg-skel-row', 'Loading what needs attention…')}</div>
      </section>
      <section class="home-section">
        <h3><i class="fa-solid fa-wand-magic-sparkles" aria-hidden="true"></i> Suggested starts</h3>
        <div id="homeStarts" class="home-cards">${skeletonCards(6, 'Loading suggested starts…')}</div>
      </section>
      <section class="home-section">
        <h3><i class="fa-solid fa-table-cells-large" aria-hidden="true"></i> Everything in Sangam</h3>
        <p class="settings-hint">One place for writing, code, images, video, voice, design and documents. Cards marked “Works without AI” are fully useful with no key and no local model.</p>
        <div class="home-cards" id="homeCapabilities"></div>
      </section>
      <section class="home-section">
        <h3><i class="fa-solid fa-compass" aria-hidden="true"></i> Explore Sangam</h3>
        <div class="home-cards">
          <button type="button" class="home-card" data-explore="knowledge">
            <i class="fa-solid fa-book-open" aria-hidden="true"></i>
            <span class="home-card-title">Knowledge</span>
            <span class="home-card-desc">Files, memories, research and notes in one place.</span>
          </button>
          <button type="button" class="home-card" data-explore="library">
            <i class="fa-solid fa-layer-group" aria-hidden="true"></i>
            <span class="home-card-title">Library</span>
            <span class="home-card-desc">Skills, prompts, templates and automations.</span>
          </button>
          <button type="button" class="home-card" data-explore="settings">
            <i class="fa-solid fa-gear" aria-hidden="true"></i>
            <span class="home-card-title">Settings</span>
            <span class="home-card-desc">Providers, appearance, privacy and themes.</span>
          </button>
        </div>
      </section>
    </div>`;

  // P8-GAP-2: quick notes / activity / sync & export.
  import('./everyday.js').then((m) =>
    m.renderEverydaySection(bodyEl.querySelector('#homeEveryday')))
    .catch(() => {
      const host = bodyEl.querySelector('#homeEveryday');
      if (host?.isConnected) host.innerHTML = '<p class="settings-hint" role="alert">Notes and activity could not load. Reload Sangam to try again.</p>';
    });
  // --- Suggested starts (feature-gated) ---
  // OPT-8: shared getter — one /features request for the whole startup.
  // P31-UI24: each Home leg loads on its own (Promise.allSettled at
  // the end) so one slow or failed leg never blocks or blanks the
  // sections below it, and a failure never renders as "empty".
  const loadStarts = async () => {
    const features = await getFeatures();
    const startsEl = bodyEl.querySelector('#homeStarts');
    if (!startsEl?.isConnected) return;
    const visible = SUGGESTED_STARTS.filter((s) => !s.feature || features[s.feature]);
    startsEl.innerHTML = visible.map((s) => `
    <button type="button" class="home-card" data-start="${s.id}">
      <i class="fa-solid ${s.icon}" aria-hidden="true"></i>
      <span class="home-card-title">${escapeHtml(s.title)}</span>
      <span class="home-card-desc">${escapeHtml(s.desc)}</span>
    </button>`).join('');
    startsEl.querySelectorAll('.home-card').forEach((btn) => {
      btn.addEventListener('click', () => {
        const def = SUGGESTED_STARTS.find((s) => s.id === btn.dataset.start);
        if (!def) return;
        if (def.tool) {
          if (def.section) showToolSection(def.tool, def.section);
          else if (def.sub) showToolSub(def.tool, def.sub[0], def.sub[1]);
          else showTool(def.tool);
        }
        else import('../chat/chat.js').then((m) => m.startNewChat())
          .catch(() => showToast({ type: 'error', title: 'Could not start a new chat', message: 'Reload Sangam and try again.' }));
      });
    });
  };

  // P9-EXIST capability map: every area, plain name, <=1 click from
  // Overview, honest about whether a model is needed.
  const CAPABILITIES = [
    ['Write a document', 'Documents, notes and pages; export PDF or Word.', 'fa-file-lines', 'create.documents', true],
    ['Spreadsheet', 'Rows and numbers; export Excel or CSV.', 'fa-table-cells', 'create.documents', true],
    ['Slides', 'Make a talk; export PowerPoint or PDF.', 'fa-person-chalkboard', 'create.documents', true],
    ['Write code yourself', 'Edit, save and run your own files.', 'fa-code', 'work.code', true],
    ['Code agent', 'Describe a task; the agent edits and tests.', 'fa-robot', 'work.code', false],
    ['Image', 'Generate images, or edit a photo on this device.', 'fa-image', 'create.image', false],
    ['Video & audio', 'Make video, music, voice-overs and transcripts.', 'fa-photo-film', 'create.media', false],
    ['Voice', 'Read text aloud and turn speech into text.', 'fa-microphone', 'create.voice', true],
    ['Design a page', 'Describe a page and refine the live preview.', 'fa-palette', 'create.design', false],
    ['Diagrams', 'Flowcharts and system diagrams you draw.', 'fa-diagram-project', 'create.diagrams', true],
    ['Poster', 'Make a poster by hand and download a PNG.', 'fa-image', 'create.poster', true],
    ['Data', 'Explore a spreadsheet or CSV and chart it.', 'fa-chart-bar', 'create.data', true],
    ['Writing help', 'Clean text, citations and an offline check.', 'fa-pen', 'create', true],
    ['Calendar', 'Events, reminders and calendar feeds.', 'fa-calendar-days', 'work.calendar', true],
    ['Email', 'Inbox and drafts. Sending always asks first.', 'fa-envelope', 'work.email', true],
    ['Files & knowledge', 'Your files, notes, projects and research.', 'fa-folder-open', 'knowledge', true],
    ['Automations', 'Scheduled briefings, messages and backups.', 'fa-diagram-project', 'work.automations', true],
  ];
  const capEl = bodyEl.querySelector('#homeCapabilities');
  capEl.innerHTML = CAPABILITIES.map(([title, desc, icon, tool, noAi], i) => `
    <button type="button" class="home-card" data-capability="${i}">
      <i class="fa-solid ${icon}" aria-hidden="true"></i>
      <span class="home-card-title">${escapeHtml(title)}</span>
      <span class="home-card-desc">${escapeHtml(desc)}</span>
      <span class="settings-hint">${noAi ? 'Works without AI' : 'Needs a model or key'}</span>
    </button>`).join('');
  capEl.querySelectorAll('[data-capability]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const tool = CAPABILITIES[Number(btn.dataset.capability)][3];
      if (tool === 'create') showToolSub('create', 'data-createsub', 'writing');
      else showTool(tool);
    });
  });

  bodyEl.querySelectorAll('[data-explore]').forEach((btn) => {
    btn.addEventListener('click', () => showTool(btn.dataset.explore));
  });

  // --- Recent chats + jobs / Needs attention / Setup status ---
  // P31-UI24: three independent legs. A failed load says so with a
  // retry instead of rendering as empty (recent), hiding quietly
  // (suggestions), or implying a model is connected (setup).
  const recentEl = bodyEl.querySelector('#homeRecent');
  const suggestionsEl = bodyEl.querySelector('#homeSuggestions');
  const setupEl = bodyEl.querySelector('#homeSetup');
  let recentState = 'loading'; // loading | ready | failed
  let suggState = 'loading';

  // D-POL-14 / D-P4-A3: collapse stacked empty states — but only
  // once both legs have actually loaded empty, never on failure.
  function syncHomeEmpty() {
    if (recentState !== 'ready' || suggState !== 'ready') return;
    const recentEmpty = !recentEl.querySelector('[data-chat], [data-job]');
    const suggEmpty = !suggestionsEl.querySelector('[data-suggestion]');
    const suggSection = suggestionsEl.closest('.home-section');
    if (suggSection) suggSection.hidden = false;
    if (suggEmpty && !suggestionsEl.querySelector('.home-empty')) {
      suggestionsEl.innerHTML = '<p class="home-empty">Nothing needs your attention right now.</p>';
    }
    if (recentEmpty && suggEmpty) {
      recentEl.innerHTML = '<p class="home-empty">Nothing yet — your recent chats, runs and anything needing you will land here.</p>';
    } else if (recentEmpty) {
      recentEl.innerHTML = '<p class="home-empty">Nothing yet — start a chat or run an agent above.</p>';
    }
  }

  const loadRecent = async () => {
    recentState = 'loading';
    recentEl.innerHTML = skeletonRows(rememberedCount('home-recent', 3), 'sg-skel-row', 'Loading recent chats…');
    let chats = null;
    // P48-UI41: how many recent chats Home lists is the user's
    // setting (3/5/8); anything unexpected falls back to 3.
    const recentCount = [3, 5, 8].includes(Number(getSetting('homeRecentChats')))
      ? Number(getSetting('homeRecentChats')) : 3;
    try {
      const data = await (await apiFetch(`/chats?limit=${recentCount}`)).json();
      // P47-UI40: malformed rows used to throw here and stick Home
      // on "Loading…" forever.
      const rows = Array.isArray(data) ? data
        : (Array.isArray(data?.chats) ? data.chats
          : Array.isArray(data?.items) ? data.items : []);
      chats = rows.filter((c) => c && typeof c === 'object' && c.id != null);
    } catch { chats = null; }
    if (!recentEl.isConnected) return;
    const jobs = getJobs().slice(0, 3);
    const chatRows = (chats || []).slice(0, recentCount).map((c) => `
    <button type="button" class="home-row" data-chat="${escapeHtml(String(c.id))}">
      <i class="fa-regular fa-message" aria-hidden="true"></i>
      <span class="home-row-title">${escapeHtml(c.title || 'Untitled chat')}</span>
      <span class="home-row-meta">${c.updated_at ? timeAgo(new Date(c.updated_at).getTime()) : ''}</span>
    </button>`).join('');
    const jobRows = jobs.map((j) => `
    <button type="button" class="home-row" data-job="runs" aria-label="Open Activity">
      <i class="fa-solid ${jobStatusIcon(j.status)}" aria-hidden="true"></i>
      <span class="home-row-title">${escapeHtml(j.title || j.kind || 'Job')}</span>
      <span class="home-row-meta">${escapeHtml(j.status)} · ${timeAgo(j.startedAt)}</span>
    </button>`).join('');
    if (chats === null) {
      recentState = 'failed';
      recentEl.innerHTML = `${jobRows}<p class="home-empty" role="alert">Could not load your recent chats. `
        + '<button type="button" class="btn-secondary btn-sm" data-home-recent-retry>Try again</button></p>';
      recentEl.querySelector('[data-home-recent-retry]')
        ?.addEventListener('click', () => void loadRecent());
    } else {
      recentState = 'ready';
      rememberCount('home-recent', Math.min((chats || []).length + jobs.length, 6));
      recentEl.innerHTML = (chatRows || jobRows)
        ? `${chatRows}${jobRows}`
        : '<p class="home-empty">Nothing yet — start a chat or run an agent above.</p>';
    }
    recentEl.querySelectorAll('[data-chat]').forEach((btn) => {
      btn.addEventListener('click', () => {
        import('../sidebar/sidebar.js')
          .then((m) => m.openChat?.(btn.dataset.chat))
          .catch(() => showToast({ type: 'warning', message: 'Could not open chat.' }));
      });
    });
    recentEl.querySelectorAll('[data-job]').forEach((btn) => {
      btn.addEventListener('click', () => showTool('work.activity'));
    });
    syncHomeEmpty();
  };

  // Needs attention (SG-0733): unfinished work across workflows,
  // eval approvals, and tasks. Dismissal is client-side; a status
  // change re-surfaces the item because the id includes its status.
  const loadSuggestions = async () => {
    suggState = 'loading';
    suggestionsEl.closest('.home-section').hidden = false;
    suggestionsEl.innerHTML = skeletonRows(rememberedCount('home-needs', 1), 'sg-skel-row', 'Loading what needs attention…');
    const dismissedKey = 'sangam-dismissed-suggestions';
    let dismissed = new Set();
    try { dismissed = new Set(JSON.parse(localStorage.getItem(dismissedKey) || '[]')); } catch { /* corrupt value: show all */ }
    let visible = null;
    try {
      const { suggestions } = await (await apiFetch('/suggestions')).json();
      visible = (Array.isArray(suggestions) ? suggestions : [])
        .filter((x) => x && typeof x === 'object' && x.id != null && !dismissed.has(x.id));
    } catch { visible = null; }
    if (!suggestionsEl.isConnected) return;
    if (visible === null) {
      suggState = 'failed';
      suggestionsEl.innerHTML = '<p class="home-empty" role="alert">Could not check what needs your attention. '
        + '<button type="button" class="btn-secondary btn-sm" data-home-suggestions-retry>Try again</button></p>';
      suggestionsEl.querySelector('[data-home-suggestions-retry]')
        ?.addEventListener('click', () => void loadSuggestions());
      return;
    }
    suggState = 'ready';
    if (!visible.length) {
      rememberCount('home-needs', 0);
      suggestionsEl.innerHTML = '';
      syncHomeEmpty();
      return;
    }
    const shown = visible.slice(0, 5); // FIX6: first few on Home, rest counted below
    rememberCount('home-needs', shown.length);
    suggestionsEl.innerHTML = shown.map((s) => `
        <div class="home-row" data-suggestion="${escapeHtml(s.id)}">
          <i class="fa-solid ${s.kind === 'workflow_attention' ? 'fa-diagram-project' : s.kind === 'eval_awaiting_approval' ? 'fa-clipboard-check' : 'fa-list-check'}" aria-hidden="true"></i>
          <span class="home-row-title">${escapeHtml(s.title)}</span>
          <span class="home-row-meta">${escapeHtml(s.detail || '')}</span>
          <button type="button" class="btn-secondary btn-sm" data-suggestion-open aria-label="Open ${escapeHtml(s.title)}">Open</button>
          <button type="button" class="btn-secondary btn-sm" data-suggestion-dismiss aria-label="Dismiss suggestion ${escapeHtml(s.title)}">Dismiss</button>
        </div>`).join('')
      + (visible.length > shown.length
        ? `<p class="settings-hint">Showing the first ${shown.length} of ${visible.length} things needing attention.</p>` : '');
    suggestionsEl.querySelectorAll('[data-suggestion]').forEach((row) => {
      const suggestion = shown.find((x) => x.id === row.dataset.suggestion);
      row.querySelector('[data-suggestion-open]')?.addEventListener('click', async () => {
        try {
          if (suggestion?.action?.type === 'open_workflow_run') {
            showTool('work.workflows');
          } else if (suggestion?.action?.type === 'open_eval_task') {
            showToolSection('settings', 'eval-tasks');
          } else {
            const chat = await import('../chat/chat.js');
            await chat.startNewChatWithText(`Continue this task: ${suggestion?.title || ''}`);
          }
        } catch {
          showToast({ type: 'error', title: 'Could not open the suggestion' });
        }
      });
      row.querySelector('[data-suggestion-dismiss]')?.addEventListener('click', () => {
        dismissed.add(row.dataset.suggestion);
        try {
          localStorage.setItem(dismissedKey, JSON.stringify([...dismissed]));
        } catch { /* private mode — dismissal lasts for this view only */ }
        const rows = [...suggestionsEl.querySelectorAll('[data-suggestion]')];
        const nextRow = rows[rows.indexOf(row) + 1] || rows[rows.indexOf(row) - 1];
        const hadFocus = suggestionsEl.contains(document.activeElement);
        row.remove();
        if (!suggestionsEl.querySelector('[data-suggestion]')) syncHomeEmpty();
        else if (hadFocus && document.activeElement === document.body) {
          const nextDismiss = nextRow?.querySelector('[data-suggestion-dismiss]');
          nextDismiss?.focus();
        }
      });
    });
    syncHomeEmpty();
  };

  // FIX3-SCREENS-SMOOTH: the setup banner used to insert 133px
  // (desktop) / 303px (mobile) above settled content when the
  // providers check landed. Remember the last answer: a known
  // "no model" renders the banner immediately, a known "linked"
  // reserves nothing, and only a first-ever visit reserves space
  // (CSS) until the check settles.
  const SETUP_KNOWN_KEY = 'sangam-home-setup-known';
  let setupKnown = null;
  try { setupKnown = localStorage.getItem(SETUP_KNOWN_KEY); } catch { /* private mode */ }
  if (setupKnown) setupEl.dataset.setupKnown = setupKnown;
  const rememberSetup = (value) => {
    setupEl.dataset.setupKnown = value;
    setupEl.dataset.setupSettled = 'true';
    try { localStorage.setItem(SETUP_KNOWN_KEY, value); } catch { /* private mode */ }
  };
  const loadSetup = async () => {
    let linked = null;
    try {
      const providers = await (await apiFetch('/providers')).json();
      linked = Array.isArray(providers)
        ? providers.filter((x) => x.state === 'online' || x.state === 'local')
        : null;
    } catch { linked = null; }
    if (!setupEl.isConnected) return;
    rememberSetup(linked && linked.length ? 'linked' : 'none');
    if (linked === null) {
      setupEl.innerHTML = `
        <div class="home-setup-banner">
          <i class="fa-solid fa-plug-circle-exclamation" aria-hidden="true"></i>
          <div>
            <strong>Could not check whether a model is connected.</strong>
            <span>Sangam could not be reached just now. Documents, notes, calendar and automations still work without a model.</span>
          </div>
          <button type="button" class="btn-secondary btn-sm" data-home-setup-retry>Try again</button>
          <button type="button" class="btn-secondary btn-sm" id="homeWriteBtn">Start writing — no AI needed</button>
        </div>`;
      setupEl.querySelector('[data-home-setup-retry]')
        ?.addEventListener('click', () => void loadSetup());
      setupEl.querySelector('#homeWriteBtn')?.addEventListener('click', () => showTool('create.documents'));
      return;
    }
    if (!linked.length) {
      setupEl.innerHTML = `
        <div class="home-setup-banner">
          <i class="fa-solid fa-plug-circle-exclamation" aria-hidden="true"></i>
          <div>
            <strong>No AI model connected yet.</strong>
            <span>Chat and generation need a key or a local model — everything else in Sangam still works: write, code, design, documents, calendar, email drafts and your files. On a small laptop, pick a small local model or skip AI entirely.</span>
          </div>
          <button type="button" class="btn-primary btn-sm" id="homeConnectBtn">Add a key or local model</button>
          <button type="button" class="btn-secondary btn-sm" id="homeWriteBtn">Start writing — no AI needed</button>
        </div>`;
      setupEl.querySelector('#homeWriteBtn')?.addEventListener('click', () => showTool('create.documents'));
      setupEl.querySelector('#homeConnectBtn')?.addEventListener('click', () => {
        import('../tabs/tabs.js').then((m) => m.showToolSection('settings', 'provider-keys'))
          .catch(() => showToast({ type: 'error', title: 'Could not open model settings', message: 'Reload Sangam and try again.' }));
      });
    } else {
      setupEl.innerHTML = '';
    }
  };

  if (setupKnown === 'none') {
    // Paint the known banner now; loadSetup refreshes it in place.
    setupEl.innerHTML = `
        <div class="home-setup-banner">
          <i class="fa-solid fa-plug-circle-exclamation" aria-hidden="true"></i>
          <div>
            <strong>No AI model connected yet.</strong>
            <span>Chat and generation need a key or a local model — everything else in Sangam still works: write, code, design, documents, calendar, email drafts and your files. On a small laptop, pick a small local model or skip AI entirely.</span>
          </div>
          <button type="button" class="btn-primary btn-sm" id="homeConnectBtn">Add a key or local model</button>
          <button type="button" class="btn-secondary btn-sm" id="homeWriteBtn">Start writing — no AI needed</button>
        </div>`;
    setupEl.querySelector('#homeWriteBtn')?.addEventListener('click', () => showTool('create.documents'));
    setupEl.querySelector('#homeConnectBtn')?.addEventListener('click', () => {
      import('../tabs/tabs.js').then((m) => m.showToolSection('settings', 'provider-keys'))
        .catch(() => showToast({ type: 'error', title: 'Could not open model settings', message: 'Reload Sangam and try again.' }));
    });
  }
  await Promise.allSettled([loadStarts(), loadRecent(), loadSuggestions(), loadSetup()]);
}

// ---------------------------------------------------------------------------
// Doctor
// ---------------------------------------------------------------------------

function pill(status) {
  // RR-A: optional extras (tool servers, extra voice engines) are
  // not warnings — a fresh setup showed nine warnings, most for
  // things the person never asked for.
  const cls = status === 'ok' ? 'doc-ok' : status === 'warn' ? 'doc-warn'
    : status === 'info' ? '' : 'doc-fail';
  const label = status === 'ok' ? 'OK' : status === 'info' ? 'Optional'
    : status === 'warn' ? 'Warning' : 'Failed';
  return `<span class="doc-pill ${cls}">${label}</span>`;
}

function copyText(text, label) {
  copyTextToClipboard(text)
    .then(() => showToast({ type: 'success', message: `${label} copied to clipboard.` }))
    .catch(() => showToast({ type: 'warning', message: 'Copy failed — select the text manually.' }));
}

export async function renderDoctor(bodyEl, { focusRecheck = false, embedded = false } = {}) {
  bodyEl.innerHTML = `
    <div class="doctor-view">
      <div class="doctor-head" style="flex-wrap:wrap">
        ${embedded ? '' : `<div>
          <h2>Doctor</h2>
          <p class="home-sub">Health checks for your Sangam setup. Each failure has a fix.</p>
        </div>`}
        <div style="display:flex;gap:var(--space-4);flex-wrap:wrap">
        <button type="button" class="btn-secondary" data-doctor-recheck>
          <i class="fa-solid fa-rotate-right" aria-hidden="true"></i> Check again
        </button>
        <button type="button" class="btn-secondary" id="docReviewDiag" aria-haspopup="dialog" aria-expanded="false" disabled title="Available once the checks finish">
          <i class="fa-solid fa-clipboard" aria-hidden="true"></i> Review diagnostics
        </button>
        </div>
      </div>
      <div id="docChecks" class="doc-checks" aria-busy="true"><div class="loading" role="status">Running checks…</div></div>
    </div>`;

  const checksEl = bodyEl.querySelector('#docChecks');
  const review = bodyEl.querySelector('#docReviewDiag');
  const recheck = bodyEl.querySelector('[data-doctor-recheck]');
  recheck.addEventListener('click', () => void renderDoctor(bodyEl, { focusRecheck: true, embedded }));
  if (focusRecheck) recheck.focus();
  const checks = [];
  let providerCounts = null;

  // 1. Sangam is running. RL-B: /api/health is liveness only
  // ({status, app}) — the version lives on /version. Reading
  // health.version printed "Sangam v?" and the database/Ollama
  // rows below it were never checked at all.
  let health = null;
  let versionInfo = null;
  try {
    [health, versionInfo] = await Promise.all([
      apiFetch('/health').then((r) => r.json()),
      apiFetch('/version').then((r) => r.json()).catch(() => null),
    ]);
    const version = typeof versionInfo?.version === 'string'
      && /^\d+(\.\d+)+$/.test(versionInfo.version)
      ? ` version ${versionInfo.version}` : '';
    checks.push({ name: 'Sangam is running', status: 'ok',
      detail: `${health.app || 'Sangam'}${version} is running on this computer.` });
  } catch {
    checks.push({ name: 'Sangam is running', status: 'fail',
      detail: 'Sangam itself could not be reached. Start Sangam the way you usually do, then check again.',
      fix: { label: 'Copy start command', cmd: './start.sh' } });
  }

  // 2. AI models + keys, and Ollama's real state from /providers.
  let ollamaState = null;
  let providersChecked = false;
  try {
    const providers = await (await apiFetch('/providers')).json();
    if (!Array.isArray(providers)) throw new Error('Invalid provider catalog');
    const online = providers.filter((p) => p?.state === 'online');
    const local = providers.filter((p) => p?.state === 'local');
    providersChecked = true;
    ollamaState = providers.find((p) => p?.id === 'ollama')?.state || null;
    providerCounts = { online: online.length, local: local.length };
    if (online.length || local.length) {
      checks.push({ name: 'AI models', status: 'ok',
        detail: `${online.length} online${local.length ? `, ${local.length} local` : ''}: ${[...online, ...local].slice(0, 8).map((p) => p.label || p.id).join(', ')}${online.length + local.length > 8 ? `, and ${online.length + local.length - 8} more` : ''}` });
    } else {
      checks.push({ name: 'AI models', status: 'warn',
        detail: 'No model connected yet. Quick commands work in chat. For AI replies, connect a provider or start a local model.',
        fix: { label: 'Add a key or local model', settings: 'provider-keys' } });
    }
  } catch {
    checks.push({ name: 'AI models', status: 'fail', detail: 'Could not check which models are connected. Check again in a moment.' });
  }

  // 3. Ollama (local models) — checked, not "not checked here".
  if (ollamaState === 'local' || ollamaState === 'online') {
    checks.push({ name: 'Ollama (local models)', status: 'ok',
      detail: 'Ollama is running, so free models on this computer can answer.' });
  } else if (providersChecked) {
    // /providers lists Ollama only while it answers, so a checked
    // list without it means local models cannot answer yet.
    checks.push({ name: 'Ollama (local models)', status: 'warn',
      detail: 'Ollama is not running, so local models cannot answer yet. If it is not installed, get it free from ollama.com/download and open it once; if it is installed, open the Ollama app, then check again.',
      fix: { label: 'Copy start command', cmd: 'ollama serve' } });
  }

  // 7. Server readiness (P3-73): providers, engines, tools with
  // exact remediation from GET /system/doctor.
  try {
    const doc = await (await apiFetch('/system/doctor')).json();
    const doctorChecks = doc.checks || [];
    for (const c of doctorChecks) {
      // RR-A: the providers row repeats the keys row (same fact,
      // same fix) — one row is enough. Stored names are internal
      // shorthand (keys, packs, voice:kokoro); title each check
      // in plain words, no "Sangam check:" prefix.
      if (c.name === 'providers'
          && doctorChecks.some((other) => other.name === 'keys')) continue;
      const plainName = {
        keys: 'Provider keys',
        providers: 'Model providers',
        automations: 'Automations',
        workspace: 'Your workspace folder',
        packs: 'Skills',
        mcp_servers: 'Tool servers (MCP)',
        tools: 'Tools',
        'voice:kokoro': 'Speaking voice (on this computer)',
        'voice:faster-whisper': 'Listening voice (on this computer)',
        'voice:openai': 'Online speech service',
        'voice:local-speech': 'Local speech engine',
        voice: 'Voice',
      }[String(c.name || '')]
        || String(c.name || '').replace(/^voice:/, 'Voice: ')
          .replace(/_/g, ' ');
      checks.push({ name: plainName,
        status: c.status === 'ok' ? 'ok' : c.status === 'error' ? 'fail'
          : c.status === 'info' ? 'info' : 'warn',
        // A leaked Python import error names faster_whisper; the
        // engine's plain name uses a hyphen.
        detail: ((c.detail || 'No detail reported.')
          + (c.fix_hint ? ` Fix: ${c.fix_hint}` : ''))
          .replace(/faster_whisper/g, 'faster-whisper') });
    }
  } catch {
    checks.push({ name: 'Extra Sangam checks', status: 'warn',
      detail: 'Could not load the extra checks. The checks above still stand; check again in a moment.' });
  }

  if (!review.isConnected) return;
  checksEl.removeAttribute('aria-busy');
  checksEl.innerHTML = checks.slice(0, 40).map((c) => `
    <div class="doc-check">
      <i class="fa-solid ${c.status === 'ok' ? 'fa-circle-check doc-ic-ok' : c.status === 'info' ? 'fa-circle-info' : c.status === 'warn' ? 'fa-triangle-exclamation doc-ic-warn' : 'fa-circle-xmark doc-ic-fail'}" aria-hidden="true"></i>
      <div class="doc-check-body">
        <div class="doc-check-head"><strong>${escapeHtml(c.name)}</strong>${pill(c.status)}</div>
        <p class="doc-check-detail">${escapeHtml(c.detail)}</p>
      </div>
      ${c.fix ? `<button type="button" class="btn-secondary btn-sm doc-fix"
          data-fix-cmd="${escapeHtml(c.fix.cmd || '')}"
          data-fix-settings="${escapeHtml(c.fix.settings || '')}">${escapeHtml(c.fix.label)}</button>` : ''}
    </div>`).join('') + (checks.length > 40 ? `<p class="settings-hint">Showing the first 40 of ${checks.length} checks.</p>` : '');

  checksEl.querySelectorAll('.doc-fix').forEach((btn) => {
    btn.addEventListener('click', () => {
      if (btn.dataset.fixSettings) {
        // Batch 1: #settingsBtn does not exist; open Settings directly.
        import('../tabs/tabs.js').then((m) => (btn.dataset.fixSettings !== '1'
          ? m.showToolSection('settings', btn.dataset.fixSettings)
          : m.showTool('settings')));
      } else if (btn.dataset.fixCmd) {
        copyText(btn.dataset.fixCmd, 'Command');
      }
    });
  });

  // Export only fixed fields. Diagnostic details may contain private paths or response text.
  const version = typeof versionInfo?.version === 'string' && /^\d{1,6}(\.\d{1,6}){1,3}$/.test(versionInfo.version)
    ? versionInfo.version : 'unknown';
  const apiVersion = 'v1';
  const report = {
    app: 'Sangam',
    version,
    api_version: apiVersion,
    checks: checks.map(({ name, status }) => ({ name, status })),
    providers: providerCounts,
  };
  review.disabled = false;
  review.addEventListener('click', () => showDiagnostics(review, report));
}

function showDiagnostics(trigger, report) {
  const dialog = document.createElement('dialog');
  dialog.className = 'file-preview-dialog diagnostics-dialog';
  dialog.id = 'docDiagDialog';
  dialog.setAttribute('aria-label', 'Diagnostics preview');
  dialog.innerHTML = `
    <h2>Diagnostics preview</h2>
    <p class="settings-hint">This report contains version numbers, check results and provider counts.</p>
    <pre role="region" tabindex="0" aria-label="Diagnostics report text"></pre>
    <p role="status" class="settings-hint"></p>
    <div class="confirm-actions">
      <button type="button" class="btn-secondary" data-close autofocus>Close</button>
      <button type="button" class="btn-secondary" data-copy>Copy diagnostics</button>
      <button type="button" class="btn-primary" data-download>Download report</button>
    </div>`;
  const text = JSON.stringify(report, null, 2);
  dialog.querySelector('pre').textContent = text;
  const status = dialog.querySelector('[role="status"]');
  dialog.querySelector('[data-close]').addEventListener('click', () => dialog.close());
  dialog.querySelector('[data-copy]').addEventListener('click', async () => {
    try {
      await copyTextToClipboard(text);
      if (dialog.open) status.textContent = 'Diagnostics copied.';
    } catch {
      if (dialog.open) status.textContent = 'Could not copy. Select the report text or download the JSON.';
    }
  });
  dialog.querySelector('[data-download]').addEventListener('click', () => {
    downloadText(text, 'sangam-diagnostics.json', 'application/json');
    status.textContent = 'Download started.';
  });
  dialog.addEventListener('close', () => {
    dialog.remove();
    trigger.removeAttribute('aria-controls');
    trigger.setAttribute('aria-expanded', 'false');
    if (trigger.isConnected) trigger.focus();
  }, { once: true });
  trigger.closest('.doctor-view').append(dialog);
  // FIX34-C: aria-controls only while the dialog exists (it pointed
  // at a not-yet-created id before the first click).
  trigger.setAttribute('aria-controls', 'docDiagDialog');
  trigger.setAttribute('aria-expanded', 'true');
  dialog.showModal();
}
