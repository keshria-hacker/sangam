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
import { escapeHtml } from '../../shared/utils.js';
import { getJobs } from '../../core/jobs.js';
import { showTool, showToolSection, showToolSub } from '../tabs/tabs.js';

console.log('[Module] home.js loaded');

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
  const s = Math.floor((Date.now() - ts) / 1000);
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
      <div id="homeEveryday"></div>
      <section class="home-section">
        <h3><i class="fa-solid fa-clock-rotate-left" aria-hidden="true"></i> Continue where you left off</h3>
        <div id="homeRecent" class="home-recent"><div class="loading">Loading…</div></div>
      </section>
      <section class="home-section">
        <h3><i class="fa-solid fa-list-check" aria-hidden="true"></i> Needs attention</h3>
        <div id="homeSuggestions" class="home-recent"><div class="loading">Loading…</div></div>
      </section>
      <section class="home-section">
        <h3><i class="fa-solid fa-wand-magic-sparkles" aria-hidden="true"></i> Suggested starts</h3>
        <div id="homeStarts" class="home-cards"><div class="loading">Loading…</div></div>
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
  const features = await getFeatures();
  const startsEl = bodyEl.querySelector('#homeStarts');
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
      else import('../chat/chat.js').then((m) => m.startNewChat()).catch(() => {});
    });
  });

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

  // --- Recent chats + jobs ---
  const recentEl = bodyEl.querySelector('#homeRecent');
  let chats = [];
  try {
    const data = await (await apiFetch('/chats?limit=3')).json();
    chats = Array.isArray(data) ? data : (data.chats || data.items || []);
  } catch { /* offline */ }
  const jobs = getJobs().slice(0, 3);

  const chatRows = chats.slice(0, 3).map((c) => `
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

  recentEl.innerHTML = (chatRows || jobRows)
    ? `${chatRows}${jobRows}`
    : '<p class="home-empty">Nothing yet — start a chat or run an agent above.</p>';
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

  // --- Needs attention (SG-0733): proactive, non-intrusive —
  // unfinished work across workflows, eval approvals, and tasks.
  // Dismissal is client-side; a status change re-surfaces the item
  // because the suggestion id includes its status.
  const suggestionsEl = bodyEl.querySelector('#homeSuggestions');

  // D-POL-14 (R-27b, variant B): the two stacked one-line empty states
  // collapse to one. When recent work AND attention are both empty,
  // the Continue section carries the single combined line and the
  // Needs-attention section hides entirely.
  // D-P4-A3 (F-P2-08): the section also hides whenever attention is
  // empty on its own — the one-liner next to real content reads as
  // filler. It returns the moment a suggestion appears.
  function syncHomeEmpty() {
    const recentEmpty = !recentEl.querySelector('[data-chat], [data-job]');
    const suggEmpty = !suggestionsEl.querySelector('[data-suggestion]');
    const suggSection = suggestionsEl.closest('.home-section');
    if (suggSection) suggSection.hidden = suggEmpty;
    if (recentEmpty && suggEmpty) {
      recentEl.innerHTML = '<p class="home-empty">Nothing yet — your recent chats, runs and anything needing you will land here.</p>';
    } else if (recentEmpty) {
      recentEl.innerHTML = '<p class="home-empty">Nothing yet — start a chat or run an agent above.</p>';
    }
  }
  const dismissedKey = 'sangam-dismissed-suggestions';
  const dismissed = new Set(JSON.parse(localStorage.getItem(dismissedKey) || '[]'));
  try {
    const { suggestions } = await (await apiFetch('/suggestions')).json();
    const visible = (suggestions || []).filter((s) => !dismissed.has(s.id));
    if (!visible.length) {
      syncHomeEmpty();
    } else {
      suggestionsEl.innerHTML = visible.map((s) => `
        <div class="home-row" data-suggestion="${escapeHtml(s.id)}">
          <i class="fa-solid ${s.kind === 'workflow_attention' ? 'fa-diagram-project' : s.kind === 'eval_awaiting_approval' ? 'fa-clipboard-check' : 'fa-list-check'}" aria-hidden="true"></i>
          <span class="home-row-title">${escapeHtml(s.title)}</span>
          <span class="home-row-meta">${escapeHtml(s.detail || '')}</span>
          <button type="button" class="btn-secondary btn-sm" data-suggestion-open aria-label="Open ${escapeHtml(s.title)}">Open</button>
          <button type="button" class="btn-secondary btn-sm" data-suggestion-dismiss aria-label="Dismiss suggestion ${escapeHtml(s.title)}">Dismiss</button>
        </div>`).join('');
      suggestionsEl.querySelectorAll('[data-suggestion]').forEach((row) => {
        const suggestion = visible.find((s) => s.id === row.dataset.suggestion);
        row.querySelector('[data-suggestion-open]')?.addEventListener('click', async () => {
          try {
            if (suggestion?.action?.type === 'open_workflow_run') {
              showTool('work.workflows');
            } else if (suggestion?.action?.type === 'open_eval_task') {
              // REF-5 (D-REF-5-A4): eval approvals live in Settings →
              // Providers & routing → Evaluation tasks, not in Agents.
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
          row.remove();
          if (!suggestionsEl.querySelector('[data-suggestion]')) syncHomeEmpty();
        });
      });
    }
  } catch { /* offline — hide the section quietly */ suggestionsEl.innerHTML = ''; syncHomeEmpty(); }

  // --- Setup status: provider check ---
  const setupEl = bodyEl.querySelector('#homeSetup');
  try {
    const providers = await (await apiFetch('/providers')).json();
    const linked = Array.isArray(providers)
      ? providers.filter((p) => p.state === 'online' || p.state === 'local')
      : [];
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
        // Batch 1: #settingsBtn does not exist; open Settings directly.
        import('../tabs/tabs.js').then((m) => m.showToolSection('settings', 'models'));
      });
    }
  } catch { /* offline — skip setup banner */ }
}

// ---------------------------------------------------------------------------
// Doctor
// ---------------------------------------------------------------------------

function pill(status) {
  const cls = status === 'ok' ? 'ok' : status === 'warn' ? 'warn' : 'fail';
  const label = status === 'ok' ? 'OK' : status === 'warn' ? 'Warning' : 'Failed';
  return `<span class="doc-pill doc-${cls}">${label}</span>`;
}

function copyText(text, label) {
  if (!navigator.clipboard) {
    showToast({ type: 'warning', message: 'Copy failed — select the text manually.' });
    return;
  }
  navigator.clipboard.writeText(text)
    .then(() => showToast({ type: 'success', message: `${label} copied to clipboard.` }))
    .catch(() => showToast({ type: 'warning', message: 'Copy failed — select the text manually.' }));
}

export async function renderDoctor(bodyEl) {
  bodyEl.innerHTML = `
    <div class="doctor-view">
      <div class="doctor-head">
        <div>
          <h2>Doctor</h2>
          <p class="home-sub">Health checks for your Sangam setup. Each failure has a fix.</p>
        </div>
        <button type="button" class="btn-secondary" id="docReviewDiag" aria-haspopup="dialog" disabled>
          <i class="fa-solid fa-clipboard" aria-hidden="true"></i> Review diagnostics
        </button>
      </div>
      <div id="docChecks" class="doc-checks" aria-busy="true"><div class="loading" role="status">Running checks…</div></div>
    </div>`;

  const checksEl = bodyEl.querySelector('#docChecks');
  const review = bodyEl.querySelector('#docReviewDiag');
  const checks = [];
  let providerCounts = null;

  // 1. Backend reachable
  let health = null;
  try {
    health = await (await apiFetch('/health')).json();
    checks.push({ name: 'Backend reachable', status: 'ok',
      detail: `${health.app || 'Sangam'} v${health.version || '?'} · API ${health.api_version || 'v1'}` });
  } catch {
    checks.push({ name: 'Backend reachable', status: 'fail',
      detail: 'Could not reach the API. Is the backend running?',
      fix: { label: 'Copy start command', cmd: 'cd ~/workspace/projects/sangam && ./start.sh' } });
  }

  // 2. Database (from /health)
  if (health?.database) {
    const ok = health.database === 'connected';
    checks.push({ name: 'Database', status: ok ? 'ok' : 'fail',
      detail: String(health.database),
      fix: ok ? null : { label: 'Copy repair command', cmd: 'cd ~/workspace/projects/sangam && ls mainfiles/history/' } });
  }

  // 3. Providers + keys
  try {
    const providers = await (await apiFetch('/providers')).json();
    if (!Array.isArray(providers)) throw new Error('Invalid provider catalog');
    const online = providers.filter((p) => p?.state === 'online');
    const local = providers.filter((p) => p?.state === 'local');
    providerCounts = { online: online.length, local: local.length };
    if (online.length || local.length) {
      checks.push({ name: 'Providers', status: 'ok',
        detail: `${online.length} online${local.length ? `, ${local.length} local` : ''}: ${[...online, ...local].map((p) => p.label || p.id).join(', ')}` });
    } else {
      checks.push({ name: 'Providers', status: 'warn',
        detail: 'No providers linked. Chat will not work until you add one.',
        fix: { label: 'Open Settings', settings: true } });
    }
  } catch {
    checks.push({ name: 'Providers', status: 'fail', detail: 'Could not list providers.' });
  }

  // 4. Ollama (from /health)
  if (health?.ollama) {
    const v = String(health.ollama);
    checks.push({ name: 'Ollama (local models)', status: v === 'connected' ? 'ok' : 'warn',
      detail: v === 'connected' ? 'Connected' : v === 'unreachable' ? 'Not running — local models unavailable.' : v,
      fix: v === 'connected' ? null : { label: 'Copy start command', cmd: 'ollama serve' } });
  } else {
    checks.push({ name: 'Ollama (local models)', status: 'warn',
      detail: 'Not checked — /health did not report Ollama status.',
      fix: { label: 'Copy check command', cmd: 'curl -s http://localhost:11434/api/tags | head -c 200' } });
  }

  // 5. Disk space — cannot check from the browser
  checks.push({ name: 'Disk space', status: 'warn',
    detail: 'Cannot check from the browser. Run the command and confirm /tmp and the project dir have free space.',
    fix: { label: 'Copy check command', cmd: 'df -h /tmp ~/workspace | tail -3' } });

  // 6. Migrations — via /health database check + alembic stamp hint
  checks.push({ name: 'Migrations', status: health?.database === 'connected' ? 'ok' : 'fail',
    detail: health?.database === 'connected'
      ? 'Database connected — schema managed by Alembic.'
      : 'Database unreachable — migrations cannot be verified.',
    fix: health?.database === 'connected' ? null
      : { label: 'Copy check command', cmd: 'cd ~/workspace/projects/sangam/mainfiles && alembic current 2>&1 | tail -2' } });

  // 7. Server readiness (P3-73): providers, engines, tools with
  // exact remediation from GET /system/doctor.
  try {
    const doc = await (await apiFetch('/system/doctor')).json();
    for (const c of doc.checks || []) {
      checks.push({ name: `Server: ${c.name}`,
        status: c.status === 'ok' ? 'ok' : c.status === 'error' ? 'fail' : 'warn',
        detail: c.detail + (c.fix_hint ? ` Fix: ${c.fix_hint}` : '') });
    }
  } catch {
    checks.push({ name: 'Server readiness', status: 'warn',
      detail: 'Could not load server readiness checks.' });
  }

  if (!review.isConnected) return;
  checksEl.setAttribute('aria-busy', 'false');
  checksEl.innerHTML = checks.map((c) => `
    <div class="doc-check">
      <i class="fa-solid ${c.status === 'ok' ? 'fa-circle-check doc-ic-ok' : c.status === 'warn' ? 'fa-triangle-exclamation doc-ic-warn' : 'fa-circle-xmark doc-ic-fail'}" aria-hidden="true"></i>
      <div class="doc-check-body">
        <div class="doc-check-head"><strong>${escapeHtml(c.name)}</strong>${pill(c.status)}</div>
        <p class="doc-check-detail">${escapeHtml(c.detail)}</p>
      </div>
      ${c.fix ? `<button type="button" class="btn-secondary btn-sm doc-fix"
          data-fix-cmd="${escapeHtml(c.fix.cmd || '')}"
          data-fix-settings="${c.fix.settings ? '1' : ''}">${escapeHtml(c.fix.label)}</button>` : ''}
    </div>`).join('');

  checksEl.querySelectorAll('.doc-fix').forEach((btn) => {
    btn.addEventListener('click', () => {
      if (btn.dataset.fixSettings) {
        // Batch 1: #settingsBtn does not exist; open Settings directly.
        import('../tabs/tabs.js').then((m) => m.showTool('settings'));
      } else if (btn.dataset.fixCmd) {
        copyText(btn.dataset.fixCmd, 'Command');
      }
    });
  });

  // Export only fixed fields. Diagnostic details may contain private paths or response text.
  const version = typeof health?.version === 'string' && /^\d{1,6}(\.\d{1,6}){1,3}$/.test(health.version)
    ? health.version : 'unknown';
  const apiVersion = typeof health?.api_version === 'string' && /^v\d{1,6}$/.test(health.api_version)
    ? health.api_version : 'unknown';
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
  dialog.setAttribute('aria-label', 'Diagnostics preview');
  dialog.innerHTML = `
    <h2>Diagnostics preview</h2>
    <p class="settings-hint">This report contains version numbers, check results and provider counts.</p>
    <pre tabindex="0" aria-label="Diagnostics JSON"></pre>
    <p role="status" class="settings-hint"></p>
    <div class="confirm-actions">
      <button type="button" class="btn-secondary" data-close autofocus>Close</button>
      <button type="button" class="btn-secondary" data-copy>Copy diagnostics</button>
      <button type="button" class="btn-primary" data-download>Download JSON</button>
    </div>`;
  const text = JSON.stringify(report, null, 2);
  dialog.querySelector('pre').textContent = text;
  const status = dialog.querySelector('[role="status"]');
  dialog.querySelector('[data-close]').addEventListener('click', () => dialog.close());
  dialog.querySelector('[data-copy]').addEventListener('click', async () => {
    try {
      if (!navigator.clipboard) throw new Error('Clipboard unavailable');
      await navigator.clipboard.writeText(text);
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
    if (trigger.isConnected) trigger.focus();
  }, { once: true });
  trigger.closest('.doctor-view').append(dialog);
  dialog.showModal();
}
