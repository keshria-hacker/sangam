/**
 * Agent teams UI — pick a team, describe the task, watch specialists work live.
 *
 * The backend gates the team catalog and runs with the `multi_agent` feature.
 * Uses POST /teams/run/stream (SSE): one live card per specialist with
 * per-agent Stop and Retry, then the streamed synthesis.
 * Activity Tray stays in sync via jobs.js (abort + progress updates).
 */

import { apiFetch, apiPost, parseSSE, plainApiMessage } from '../../shared/http.js';
import { getFeatures } from '../../shared/features.js';
import * as jobsMod from '../../core/jobs.js';
import { showToast } from '../../shared/toast.js';
import { escapeHtml, setWorkspaceDraftStatus, plural } from '../../shared/utils.js';
import { renderRichMarkdown } from '../../shared/markdown.js';

// P25-UI18: validation marks and focuses the blamed field (the
// toast/status words stay); typing or picking clears it.
function markInvalid(field) {
  if (!field) return;
  field.setAttribute('aria-invalid', 'true');
  const clear = () => field.removeAttribute('aria-invalid');
  field.addEventListener('input', clear, { once: true });
  field.addEventListener('change', clear, { once: true });
  field.focus();
}

let teamsEnabled = false;


export async function initTeams() {
  // Navigation via studio rail (core/nav.js) — no per-button wiring needed.
  // OPT-8: shared getter — one /features request for the whole startup.
  teamsEnabled = !!(await getFeatures()).multi_agent;
  if (!teamsEnabled) return false;
  window.__sangamTeams = true;
  return true;
}

/**
 * Render the Agent teams UI into a tab body.
 */
export async function renderTeamsTab(bodyEl) {
  bodyEl.innerHTML = `
    <div class="teams-tab">
      <div class="teams-controls">
        <select id="teamsSelect" class="provider-key-input" aria-label="Team" disabled></select>
        <textarea id="teamsTask" rows="3" maxlength="8000" placeholder="Describe the task for the team…" aria-label="Team task"></textarea>
        <div class="teams-actions">
          <button class="btn-primary" id="teamsRun" type="button" disabled>Run team</button>
          <button class="btn-secondary hidden" id="teamsStopAll" type="button">Stop all</button>
        </div>
      </div>
      <p class="team-error" data-team-load-error role="alert" hidden></p>
      <button class="btn-secondary btn-sm" data-team-load-retry type="button" hidden>Retry loading teams</button>
      <div class="teams-results hidden" id="teamsResults"></div>
      <section class="teams-mailbox-board" aria-label="Team mailbox, board and monitor">
        <h3>Team mailbox, board &amp; monitor</h3>
        <p class="settings-hint">Messages, kanban cards and live agent rows for the team picked above. Cards are real tasks — moving one updates its state; monitor rows show live state, tokens and model per agent.</p>
        <div class="tm-agent-row">
          <label class="settings-hint">Agent
            <select id="tmAgent" class="provider-key-input" aria-label="Mailbox agent"></select>
          </label>
          <button class="btn-secondary btn-sm" id="tmRefresh" type="button" aria-label="Refresh teams">Refresh</button>
        </div>
        <div class="tm-mailbox">
          <h4>Mailbox</h4>
          <div class="tm-mailbox-tabs">
            <button class="btn-secondary btn-sm" data-tm-box="inbox" type="button">Inbox <span data-tm-unread></span></button>
            <button class="btn-secondary btn-sm" data-tm-box="outbox" type="button">Outbox</button>
          </div>
          <div data-tm-messages><p class="settings-hint">No messages yet.</p></div>
          <form id="tmSendForm" class="tm-send">
            <select id="tmTo" class="provider-key-input" aria-label="To agent"></select>
            <input id="tmSubject" class="provider-key-input" maxlength="200" placeholder="Subject" aria-label="Subject">
            <textarea id="tmBody" rows="2" maxlength="8000" placeholder="Message…" aria-label="Message body"></textarea>
            <button class="btn-primary btn-sm" type="submit">Send message</button>
          </form>
          <p class="settings-hint" data-tm-send-status role="status"></p>
        </div>
        <div class="tm-board">
          <h4>Board</h4>
          <div class="tm-board-cols" data-tm-board><p class="settings-hint">Loading board…</p></div>
          <form id="tmTaskForm" class="tm-send">
            <input id="tmTaskTitle" class="provider-key-input" maxlength="500" placeholder="New task title…" aria-label="New task title">
            <button class="btn-primary btn-sm" type="submit">Add task</button>
          </form>
          <p class="settings-hint" data-tm-board-status role="status"></p>
        </div>
        <div class="tm-monitor">
          <h4>Monitor</h4>
          <div data-tm-monitor><p class="settings-hint">Loading monitor…</p></div>
          <div class="tm-send">
            <input id="tmRestartTask" class="provider-key-input" placeholder="Restart task for the selected agent…" aria-label="Restart task">
            <button class="btn-secondary btn-sm" id="tmRestart" type="button">Restart agent</button>
          </div>
          <p class="settings-hint" data-tm-monitor-status role="status"></p>
        </div>
      </section>
      <section class="teams-rosters" aria-label="Team templates and rosters">
        <h3>Team templates &amp; rosters</h3>
        <p class="settings-hint">Start from a ready-made team, or move a roster of agents between accounts as JSON. Import always previews first: nothing is created until you confirm the preview.</p>
        <div class="hub-grid" id="teamTemplates"><p class="settings-hint">Loading team templates…</p></div>
        <div class="lib-prompt-controls">
          <button class="btn-secondary btn-sm" id="teamRosterExport" type="button">Export my agents as a roster</button>
        </div>
        <label class="settings-hint">Roster JSON
          <textarea id="teamRosterInput" class="provider-key-input" rows="4" placeholder='{"format": "sangam-team-roster", "version": 1, "name": "My team", "agents": [{"slug": "backend-engineer", "name": "Backend Engineer"}]}' aria-label="Roster JSON"></textarea>
        </label>
        <div class="lib-prompt-controls">
          <button class="btn-secondary btn-sm" id="teamRosterDryRun" type="button">Preview import</button>
          <button class="btn-primary btn-sm" id="teamRosterImport" type="button" disabled aria-describedby="teamRosterPreview">Import roster</button>
        </div>
        <div id="teamRosterPreview"><p class="settings-hint">No import previewed yet. Paste a roster above and preview it — Import turns on after that, once you can see what would be created, what already exists, and what is unknown.</p></div>
      </section>
      <section class="teams-debate" aria-label="Debate">
        <h3>Debate</h3>
        <p class="settings-hint">Stage a structured debate between personas on one topic, then read the synthesis. Debates run server-side and need a configured model.</p>
        <form id="teamsDebateForm" class="kn-mem-controls">
          <input type="text" id="teamsDebateTopic" class="provider-key-input flex-1" placeholder="Debate topic" aria-label="Debate topic" required>
          <select id="teamsDebatePersonas" class="provider-key-input" multiple size="4" aria-label="Debate personas"></select>
          <label class="kn-toggle">Rounds <input type="number" id="teamsDebateRounds" class="provider-key-input teams-debate-rounds" value="3" min="1" max="6" aria-label="Debate rounds"></label>
          <button type="submit" class="btn-secondary" id="teamsDebateRun">Start debate</button>
        </form>
        <p class="settings-hint" data-debate-status role="status"></p>
        <div class="teams-debate-result" data-debate-result></div>
      </section>
    </div>`;
  const runBtn = bodyEl.querySelector('#teamsRun');
  const stopAllBtn = bodyEl.querySelector('#teamsStopAll');
  const select = bodyEl.querySelector('#teamsSelect');
  const taskInput = bodyEl.querySelector('#teamsTask');
  const error = bodyEl.querySelector('[data-team-load-error]');
  const retry = bodyEl.querySelector('[data-team-load-retry]');
  const loadTeams = async () => {
    error.hidden = true;
    retry.hidden = true;
    select.setAttribute('aria-busy', 'true');
    select.innerHTML = '<option value="">Loading teams…</option>';
    try {
      const teams = await (await apiFetch('/teams')).json();
      if (!select.isConnected) return;
      if (!Array.isArray(teams)) throw new Error('Invalid team catalog');
      select.innerHTML = teams.length
        ? teams.map((t) => `<option value="${escapeHtml(t.id)}">${escapeHtml(t.name)} — ${escapeHtml((t.description || '').slice(0, 80))}</option>`).join('')
        : '<option value="">No teams available</option>';
      select.disabled = !teams.length;
      runBtn.disabled = !teams.length;
    } catch (err) {
      if (!select.isConnected) return;
      select.innerHTML = '<option value="">Teams unavailable</option>';
      error.textContent = `Could not load teams: ${err?.message || err}`;
      error.hidden = false;
      retry.hidden = false;
    } finally {
      select.setAttribute('aria-busy', 'false');
    }
  };

  let abort = null;
  let completedTask = '';
  let completedTeam = '';
  const syncDraft = () => {
    const task = taskInput.value.trim();
    setWorkspaceDraftStatus(bodyEl, Boolean(task) && (task !== completedTask || select.value !== completedTeam));
  };

  taskInput.addEventListener('input', syncDraft);
  select.addEventListener('change', syncDraft);
  runBtn.addEventListener('click', async () => {
    if (abort || runBtn.disabled) return;
    const teamId = select.value;
    const task = taskInput.value.trim();
    const completed = await runTeam(bodyEl, teamId, task, runBtn, stopAllBtn, (controller) => { abort = controller; });
    if (completed && bodyEl.isConnected) {
      completedTask = task;
      completedTeam = teamId;
      syncDraft();
    }
  });
  stopAllBtn.addEventListener('click', () => { abort?.abort(); });
  retry.addEventListener('click', loadTeams);
  await loadTeams();
  wireDebate(bodyEl);
  wireTeamRosters(bodyEl);
  wireTeamMailboxBoard(bodyEl);
}

/** P3-31: team mailbox + kanban board + live per-agent monitor.
 *  All three read the team picked in #teamsSelect. The monitor polls
 *  every 5 s while the tab is open (a plain refresh — no full page
 *  reload); the poll stops itself once the tab body disconnects. */
async function wireTeamMailboxBoard(bodyEl) {
  const section = bodyEl.querySelector('.teams-mailbox-board');
  if (!section) return;
  const select = bodyEl.querySelector('#teamsSelect');
  const agentSelect = section.querySelector('#tmAgent');
  const toSelect = section.querySelector('#tmTo');
  const messagesEl = section.querySelector('[data-tm-messages]');
  const unreadEl = section.querySelector('[data-tm-unread]');
  const boardEl = section.querySelector('[data-tm-board]');
  const boardStatus = section.querySelector('[data-tm-board-status]');
  const monitorEl = section.querySelector('[data-tm-monitor]');
  const monitorStatus = section.querySelector('[data-tm-monitor-status]');
  const sendStatus = section.querySelector('[data-tm-send-status]');
  const sendForm = section.querySelector('#tmSendForm');
  const taskForm = section.querySelector('#tmTaskForm');
  let box = 'inbox';
  let agents = [];
  let models = null;
  let pollTimer = null;

  const teamId = () => select.value;
  const agentId = () => agentSelect.value;

  const loadAgents = async () => {
    const id = teamId();
    if (!id) return;
    try {
      const teams = await (await apiFetch('/teams')).json();
      const team = (Array.isArray(teams) ? teams : []).find((t) => t.id === id);
      const specs = team?.specialists || [];
      agents = [...specs.map((s) => ({ id: s.id, role: s.role })), { id: 'coordinator', role: 'Coordinator' }];
      agentSelect.innerHTML = agents.map((a) => `<option value="${escapeHtml(a.id)}">${escapeHtml(a.role || a.id)}</option>`).join('');
      toSelect.innerHTML = agents.map((a) => `<option value="${escapeHtml(a.id)}">${escapeHtml(a.role || a.id)}</option>`).join('');
      if (toSelect.options.length > 1) toSelect.selectedIndex = 1;
    } catch (err) {
      messagesEl.innerHTML = `<p class="settings-hint">Could not load team agents: ${escapeHtml(err?.message || err)}</p>`;
    }
  };

  const loadMailbox = async () => {
    const id = teamId();
    const agent = agentId();
    if (!id || !agent) return;
    try {
      const data = await (await apiFetch(`/teams/${encodeURIComponent(id)}/mailbox/${box}?agent_id=${encodeURIComponent(agent)}`)).json();
      if (box === 'inbox') unreadEl.textContent = data.unread_count ? `(${data.unread_count})` : '';
      const rows = data.messages || [];
      messagesEl.innerHTML = rows.length ? rows.map((m) => `
        <div class="tm-message" data-tm-message-id="${escapeHtml(m.id)}">
          <strong>${escapeHtml(m.subject || '(no subject)')}</strong>
          <span class="settings-hint">${escapeHtml(m.sender_agent)} → ${escapeHtml(m.recipient_agent)} · ${escapeHtml(m.status)}</span>
          <p>${escapeHtml(m.body || '')}</p>
          ${box === 'inbox' && m.status === 'unread' ? '<button class="btn-secondary btn-sm" data-tm-read type="button">Mark read</button>' : ''}
        </div>`).join('') : '<p class="settings-hint">No messages yet.</p>';
      messagesEl.querySelectorAll('[data-tm-read]').forEach((btn) => {
        btn.addEventListener('click', async () => {
          const mid = btn.closest('[data-tm-message-id]')?.dataset.tmMessageId;
          if (!mid) return;
          btn.disabled = true;
          try {
            await apiFetch(`/teams/${encodeURIComponent(id)}/mailbox/messages/${encodeURIComponent(mid)}/read?agent_id=${encodeURIComponent(agent)}`, { method: 'POST' });
            await loadMailbox();
          } catch (err) {
            showToast({ type: 'error', title: 'Could not mark read', message: err?.message });
            btn.disabled = false;
          }
        });
      });
    } catch (err) {
      messagesEl.innerHTML = `<p class="settings-hint">Could not load mailbox: ${escapeHtml(err?.message || err)}</p>`;
    }
  };

  const loadBoard = async () => {
    const id = teamId();
    if (!id) return;
    try {
      const data = await (await apiFetch(`/teams/${encodeURIComponent(id)}/board`)).json();
      const cols = data.columns || [];
      boardEl.innerHTML = cols.map((col) => `
        <div class="tm-board-col" data-tm-col="${escapeHtml(col.id)}">
          <h5>${escapeHtml(col.title)}</h5>
          ${(col.cards || []).map((card) => `
            <div class="tm-card" data-tm-task-id="${escapeHtml(card.id)}">
              <strong>${escapeHtml(card.title)}</strong>
              <span class="settings-hint">${escapeHtml(card.owner_agent)}</span>
              <label class="settings-hint">Move to
                <select class="provider-key-input" data-tm-move aria-label="Move card">
                  ${cols.map((c) => `<option value="${escapeHtml(c.id)}" ${c.id === col.id ? 'selected' : ''}>${escapeHtml(c.title)}</option>`).join('')}
                </select>
              </label>
            </div>`).join('') || '<p class="settings-hint">Empty</p>'}
        </div>`).join('');
      boardEl.querySelectorAll('[data-tm-move]').forEach((sel) => {
        sel.addEventListener('change', async () => {
          const card = sel.closest('[data-tm-task-id]');
          const taskId = card?.dataset.tmTaskId;
          if (!taskId) return;
          sel.disabled = true;
          boardStatus.textContent = '';
          try {
            await (await apiFetch(`/teams/${encodeURIComponent(id)}/board/tasks/${encodeURIComponent(taskId)}/move`, {
              method: 'POST', headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ column: sel.value }),
            })).json();
            await loadBoard();
          } catch (err) {
            boardStatus.textContent = `Could not move card: ${err?.message || err}`;
            showToast({ type: 'error', title: 'Could not move card', message: err?.message });
            await loadBoard();
          }
        });
      });
    } catch (err) {
      boardEl.innerHTML = `<p class="settings-hint">Could not load board: ${escapeHtml(err?.message || err)}</p>`;
    }
  };

  const loadModels = async () => {
    if (models) return models;
    try {
      models = await (await apiFetch('/models')).json();
    } catch {
      models = [];
    }
    return models;
  };

  let monitorEtag = null; // P41-PERF: conditional 5 s monitor poll
  const loadMonitor = async () => {
    const id = teamId();
    if (!id) return;
    try {
      const res = await apiFetch(`/teams/${encodeURIComponent(id)}/monitor`, {
        headers: monitorEtag ? { 'X-Sangam-If-None-Match': monitorEtag } : {},
      });
      if (res.status === 304) return; // unchanged rows; keep the table
      monitorEtag = res.headers.get('etag') || monitorEtag;
      const data = await res.json();
      const rows = data.agents || [];
      const modelList = await loadModels();
      monitorEl.innerHTML = rows.length ? `<table class="tm-monitor-table">
        <thead><tr><th scope="col">Agent</th><th scope="col">State</th><th scope="col">Tokens</th><th scope="col">Context</th><th scope="col">Model</th><th scope="col"><span class="sr-only">Actions</span></th></tr></thead>
        <tbody>${rows.map((row) => `
          <tr data-tm-agent-row="${escapeHtml(row.agent_id)}">
            <td><strong>${escapeHtml(row.role || row.agent_id)}</strong></td>
            <td data-tm-state>${escapeHtml(row.state || 'idle')}</td>
            <td data-tm-tokens>${row.tokens === null || row.tokens === undefined ? '—' : escapeHtml(String(row.tokens))}</td>
            <td>${row.context_pct === null || row.context_pct === undefined ? '—' : `${escapeHtml(String(row.context_pct))}%`}</td>
            <td>
              <select class="provider-key-input" data-tm-model aria-label="Model for ${escapeHtml(row.agent_id)}">
                ${(modelList || []).map((m) => `<option value="${escapeHtml(m.id)}" ${m.id === row.model ? 'selected' : ''}>${escapeHtml(m.name || m.id)}</option>`).join('')}
                ${row.model && !(modelList || []).some((m) => m.id === row.model) ? `<option value="${escapeHtml(row.model)}" selected>${escapeHtml(row.model)}</option>` : ''}
              </select>
            </td>
            <td><button class="btn-secondary btn-sm" data-tm-switch type="button">Switch model</button></td>
          </tr>`).join('')}</tbody></table>` : '<p class="settings-hint">No agents in this team.</p>';
      monitorEl.querySelectorAll('[data-tm-switch]').forEach((btn) => {
        btn.addEventListener('click', async () => {
          const tr = btn.closest('[data-tm-agent-row]');
          const aid = tr?.dataset.tmAgentRow;
          const model = tr?.querySelector('[data-tm-model]')?.value;
          if (!aid || !model) return;
          btn.disabled = true;
          monitorStatus.textContent = '';
          try {
            await (await apiFetch(`/teams/${encodeURIComponent(id)}/monitor/${encodeURIComponent(aid)}/switch-model`, {
              method: 'POST', headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ model }),
            })).json();
            monitorStatus.textContent = `Model for ${aid} switched to ${model}.`;
            await loadMonitor();
          } catch (err) {
            monitorStatus.textContent = `Could not switch model: ${err?.message || err}`;
          } finally {
            btn.disabled = false;
          }
        });
      });
    } catch (err) {
      monitorEl.innerHTML = `<p class="settings-hint">Could not load monitor: ${escapeHtml(err?.message || err)}</p>`;
    }
  };

  const refreshAll = async () => {
    await loadAgents();
    await Promise.all([loadMailbox(), loadBoard(), loadMonitor()]);
  };

  section.querySelectorAll('[data-tm-box]').forEach((btn) => {
    btn.addEventListener('click', () => {
      box = btn.dataset.tmBox;
      loadMailbox();
    });
  });
  agentSelect.addEventListener('change', loadMailbox);
  section.querySelector('#tmRefresh')?.addEventListener('click', refreshAll);
  select.addEventListener('change', refreshAll);
  sendForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const id = teamId();
    const to = toSelect.value;
    const subject = section.querySelector('#tmSubject').value.trim();
    const body = section.querySelector('#tmBody').value.trim();
    if (!id || !to || !body) return;
    // FIX7-SCREENS: one send in flight — a double tap sent twice.
    const sendBtn = event.target.querySelector('[type="submit"]');
    if (sendBtn?.disabled) return;
    if (sendBtn) sendBtn.disabled = true;
    sendStatus.textContent = '';
    try {
      await (await apiFetch(`/teams/${encodeURIComponent(id)}/mailbox/messages`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ sender_agent: agentId(), recipient_agent: to, subject, body }),
      })).json();
      sendForm.reset();
      if (toSelect.options.length > 1) toSelect.selectedIndex = 1;
      await loadMailbox();
      sendStatus.textContent = 'Message sent.';
    } catch (err) {
      sendStatus.textContent = `Could not send: ${err?.message || err}`;
    } finally {
      if (sendBtn) sendBtn.disabled = false;
    }
  });
  taskForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const id = teamId();
    const title = section.querySelector('#tmTaskTitle').value.trim();
    if (!id || !title) return;
    const taskBtn = event.target.querySelector('[type="submit"]');
    if (taskBtn?.disabled) return;
    if (taskBtn) taskBtn.disabled = true;
    boardStatus.textContent = '';
    try {
      await (await apiFetch(`/teams/${encodeURIComponent(id)}/board/tasks`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ title, owner_agent: agentId() }),
      })).json();
      taskForm.reset();
      await loadBoard();
    } catch (err) {
      boardStatus.textContent = `Could not add task: ${err?.message || err}`;
    } finally {
      if (taskBtn) taskBtn.disabled = false;
    }
  });
  section.querySelector('#tmRestart')?.addEventListener('click', async (event) => {
    const btn = event.currentTarget;
    const id = teamId();
    const aid = agentId();
    const task = section.querySelector('#tmRestartTask').value.trim();
    if (!id || !aid || !task) {
      monitorStatus.textContent = 'Pick an agent and write a restart task first.';
      return;
    }
    btn.disabled = true;
    monitorStatus.textContent = `Restarting ${aid}…`;
    try {
      const data = await (await apiFetch(`/teams/${encodeURIComponent(id)}/monitor/${encodeURIComponent(aid)}/restart`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ task }),
      })).json();
      monitorStatus.textContent = data.error ? `Restart failed: ${data.error}` : `Restarted ${aid} — new run ${data.run_id}.`;
      // P40-UI33: only the words that were sent are cleared; a newer
      // task typed while restarting stays.
      if (!data.error && section.querySelector('#tmRestartTask').value === task) {
        section.querySelector('#tmRestartTask').value = '';
      }
      await loadMonitor();
    } catch (err) {
      monitorStatus.textContent = `Could not restart: ${err?.message || err}`;
    } finally {
      btn.disabled = false;
    }
  });
  await refreshAll();
  // P40-UI33: hidden tabs do not poll (phone locked / app switched);
  // slow monitor loads never overlap.
  let monitorInFlight = false;
  pollTimer = setInterval(() => {
    if (!bodyEl.isConnected) {
      clearInterval(pollTimer);
      return;
    }
    if (document.hidden || monitorInFlight) return;
    monitorInFlight = true;
    loadMonitor().catch(() => {}).finally(() => { monitorInFlight = false; });
  }, 5000);
}

/** P3-13: team templates (ready-made rosters) + roster export/import.
 *  Import is two-step by design: Preview first (dry-run), then Import
 *  with the preview token — the server refuses an import that skipped
 *  the preview, or whose roster still has unknown entries. */
async function wireTeamRosters(bodyEl) {
  const list = bodyEl.querySelector('#teamTemplates');
  const input = bodyEl.querySelector('#teamRosterInput');
  const previewEl = bodyEl.querySelector('#teamRosterPreview');
  const importBtn = bodyEl.querySelector('#teamRosterImport');
  const dryRunBtn = bodyEl.querySelector('#teamRosterDryRun');
  if (!list || !input || !previewEl || !importBtn || !dryRunBtn) return;
  let previewToken = null;
  let previewedRoster = null;

  const renderPreview = (preview) => {
    const section = (label, rows) => (rows?.length
      ? `<p class="settings-hint">${label}: ${rows.map((r) => escapeHtml(r.name)).join(', ')}</p>`
      : `<p class="settings-hint">${label}: none</p>`);
    previewEl.innerHTML = section('Would create', preview.would_create)
      + section('Already exists', preview.already_exists)
      + section('Unknown', preview.unknown);
  };
  const resetPreview = (message) => {
    previewToken = null;
    previewedRoster = null;
    importBtn.disabled = true;
    if (message) previewEl.innerHTML = `<p class="settings-hint">${escapeHtml(message)}</p>`;
  };
  input.addEventListener('input', () => resetPreview('Roster changed — preview again before importing.'));

  try {
    const templates = await (await apiFetch('/team-templates')).json();
    if (!list.isConnected) return;
    list.innerHTML = templates.length ? templates.map((t) => `
      <div class="hub-card" data-team-template-slug="${escapeHtml(t.slug)}">
        <div class="hub-card-head"><i class="fa-solid fa-users" aria-hidden="true"></i><strong>${escapeHtml(t.name)}</strong></div>
        <p>${escapeHtml(t.description || '')}</p>
        <div class="settings-hint">${(t.members || []).map((m) => escapeHtml(m.name)).join(', ')}</div>
        <div class="hub-actions">
          <button class="btn-secondary btn-sm" data-team-template-instantiate><i class="fa-solid fa-plus" aria-hidden="true"></i> Create this team</button>
        </div>
      </div>`).join('') : '<p class="settings-hint">No team templates available.</p>';
    list.querySelectorAll('[data-team-template-instantiate]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const slug = btn.closest('[data-team-template-slug]')?.dataset.teamTemplateSlug;
        if (!slug) return;
        btn.disabled = true;
        try {
          const data = await (await apiFetch(`/team-templates/${encodeURIComponent(slug)}/instantiate`, { method: 'POST' })).json();
          showToast({ type: 'success', title: `Team "${slug}" ready`, message: `${plural(data.created.length, 'agent')} created, ${data.already_existed.length} already existed.` });
        } catch (err) {
          showToast({ type: 'error', title: 'Could not create this team', message: err?.message });
        } finally {
          btn.disabled = false;
        }
      });
    });
  } catch (err) {
    if (list.isConnected) list.innerHTML = `<p class="settings-hint">Could not load team templates: ${escapeHtml(err?.message || err)}</p>`;
  }

  bodyEl.querySelector('#teamRosterExport')?.addEventListener('click', async () => {
    try {
      const roster = await (await apiFetch('/teams/export', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ agent_ids: [] }),
      })).json();
      input.value = JSON.stringify(roster, null, 2);
      resetPreview('Exported your agents as a roster. Preview before importing it anywhere.');
      showToast({ type: 'success', title: 'Roster exported', message: `${plural((roster.agents || []).length, 'agent')} in the roster.` });
    } catch (err) {
      showToast({ type: 'error', title: 'Export failed', message: err?.message });
    }
  });

  dryRunBtn.addEventListener('click', async () => {
    let roster;
    try {
      roster = JSON.parse(input.value);
    } catch {
      resetPreview('That is not valid JSON. Fix the roster and preview again.');
      return;
    }
    try {
      const preview = await (await apiFetch('/teams/import/dry-run', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ roster }),
      })).json();
      if (!previewEl.isConnected) return;
      renderPreview(preview);
      if ((preview.unknown || []).length) {
        resetPreview('This roster has unknown entries — remove them and preview again. Nothing was created.');
        renderPreview(preview);
        return;
      }
      previewToken = preview.preview_token;
      previewedRoster = roster;
      importBtn.disabled = false;
    } catch (err) {
      resetPreview(`Preview failed: ${err?.message || err}`);
    }
  });

  importBtn.addEventListener('click', async () => {
    if (!previewToken || !previewedRoster) return;
    importBtn.disabled = true;
    try {
      const data = await (await apiFetch('/teams/import', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ roster: previewedRoster, preview_token: previewToken }),
      })).json();
      showToast({ type: 'success', title: `Roster "${data.roster_name}" imported`, message: `${plural(data.created.length, 'agent')} created, ${data.already_existed.length} already existed.` });
      resetPreview('Import complete. Paste another roster to import more.');
    } catch (err) {
      showToast({ type: 'error', title: 'Import failed', message: err?.message });
      importBtn.disabled = false;
    }
  });
}

/** SG-0010 (D-UIP2-1): frontend caller for Teams debates. The run
 * is a 202 + poll: the tab keeps its pending marker while the debate
 * runs, so the close dialog warns, and the Activity Tray job carries
 * the poll progress. P34-AUTO-AGENT: one idempotency key per debate
 * intent (scoped to topic+personas+rounds), kept while the outcome
 * is unknown (network failure, status 0) so a retry re-shows the
 * original debate instead of spending again; rotated after a
 * definitive answer. The topic draft is only cleared on success. */
let debateIntent = null;
async function wireDebate(bodyEl) {
  const form = bodyEl.querySelector('#teamsDebateForm');
  if (!form) return;
  const topicInput = form.querySelector('#teamsDebateTopic');
  const personasSelect = form.querySelector('#teamsDebatePersonas');
  const roundsInput = form.querySelector('#teamsDebateRounds');
  const runDebateBtn = form.querySelector('#teamsDebateRun');
  const status = bodyEl.querySelector('[data-debate-status]');
  const resultEl = bodyEl.querySelector('[data-debate-result]');
  let polling = null;

  try {
    const data = await (await apiFetch('/skills/personas')).json();
    const personas = Array.isArray(data?.personas) ? data.personas : [];
    personasSelect.innerHTML = personas.length
      ? personas.map((p) => `<option value="${escapeHtml(p.id)}">${escapeHtml(p.name || p.id)}</option>`).join('')
      : '<option value="">No personas available</option>';
    personasSelect.disabled = !personas.length;
  } catch (err) {
    personasSelect.innerHTML = '<option value="">Personas unavailable</option>';
    personasSelect.disabled = true;
    status.textContent = `Could not load personas: ${err?.message || err}`;
  }

  const updateDraft = () => setWorkspaceDraftStatus(form, Boolean(topicInput.value.trim()));
  topicInput.addEventListener('input', updateDraft);
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const topic = topicInput.value.trim();
    const personaIds = [...personasSelect.selectedOptions].map((o) => o.value).filter(Boolean);
    const rounds = Math.min(6, Math.max(1, Number(roundsInput.value) || 3));
    if (runDebateBtn.disabled || polling) return;
    if (!topic) {
      status.textContent = 'Give the debate a topic first.';
      markInvalid(topicInput);
      return;
    }
    if (personaIds.length < 2) {
      status.textContent = 'Pick at least two personas to debate.';
      markInvalid(personasSelect);
      return;
    }
    runDebateBtn.disabled = true;
    form.setAttribute('data-workspace-pending-action', '');
    status.textContent = `Debating “${topic}”…`;
    resultEl.innerHTML = '';
    const jobId = jobsMod.startJob({
      kind: 'debate',
      title: `Debate: ${topic.slice(0, 50)}`,
      workspaceId: bodyEl.closest('.tool-tab-body')?.id,
    });
    const finish = (outcome, error) => {
      clearTimeout(polling);
      polling = null;
      runDebateBtn.disabled = false;
      form.removeAttribute('data-workspace-pending-action');
      jobsMod.finishJob(jobId, outcome, error || null);
    };
    const intentScope = JSON.stringify([topic, personaIds, rounds]);
    if (!debateIntent || debateIntent.scope !== intentScope) {
      debateIntent = { scope: intentScope, key: globalThis.crypto?.randomUUID?.()
        || `k-${Date.now()}-${Math.random().toString(36).slice(2)}` };
    }
    try {
      const data = await (await apiPost('/teams/debate/run', {
        topic, persona_ids: personaIds, rounds,
        idempotency_key: debateIntent.key,
      })).json();
      debateIntent = null;
      if (data.deduplicated && data.detail) status.textContent = data.detail;
      const debateJobId = data.job_id;
      if (!debateJobId) throw new Error('The debate did not return a job id.');
      let debateEtag = null; // FIX49-D: conditional 2 s debate poll
      const poll = async () => {
        if (!form.isConnected) { finish('stopped'); return; }
        try {
          const res = await apiFetch(`/teams/debate/jobs/${encodeURIComponent(debateJobId)}`, {
            headers: debateEtag ? { 'X-Sangam-If-None-Match': debateEtag } : {},
          });
          if (res.status === 304) { polling = setTimeout(poll, 2000); return; }
          debateEtag = res.headers.get('etag') || debateEtag;
          const job = await res.json();
          jobsMod.updateJob(jobId, { detail: `Debate ${job.status}` });
          if (job.status === 'done' && job.result) {
            status.textContent = 'Debate finished.';
            const result = job.result;
            const transcript = Array.isArray(result.transcript) ? result.transcript : [];
            resultEl.innerHTML = `<div class="kn-mem"><span class="kn-mem-content"><strong>Synthesis</strong><br>${escapeHtml(result.synthesis || '')}</span></div>`
              + transcript.map((turn) => `<div class="kn-mem"><span class="kn-mem-content"><strong>${escapeHtml(turn.speaker || turn.persona || 'Debater')}</strong> (round ${escapeHtml(String(turn.round ?? ''))})<br>${escapeHtml(turn.content || turn.text || '')}</span></div>`).join('');
            if (topicInput.value.trim() === topic) topicInput.value = '';
            updateDraft();
            showToast({ type: 'success', title: 'Debate finished' });
            finish('done');
          } else if (job.status === 'failed') {
            status.textContent = `Debate failed: ${job.error || 'Sangam did not say why. Try again.'}`;
            showToast({ type: 'error', title: 'Debate failed', message: job.error || '' });
            finish('failed', job.error || 'Debate failed');
          } else {
            polling = setTimeout(poll, 2000);
          }
        } catch (err) {
          if (form.isConnected) status.textContent = `Could not check the debate: ${err?.message || String(err)}`;
          finish('failed', err?.message || String(err));
        }
      };
      polling = setTimeout(poll, 2000);
    } catch (err) {
      if (err?.status && err.status !== 0) debateIntent = null;
      if (form.isConnected) status.textContent = `Debate failed: ${err?.message || String(err)}`;
      showToast({ type: 'error', title: 'Debate failed', message: err?.message || String(err) });
      finish('failed', err?.message || String(err));
    }
  });
}

function cardFor(container, agentId, role) {
  let card = container.querySelector(`[data-agent="${CSS.escape(agentId)}"]`);
  if (card) return card;
  const wrap = container.querySelector('#teamsSpecialists');
  card = document.createElement('div');
  card.className = 'team-card';
  card.dataset.agent = agentId;
  card.innerHTML = `
    <div class="team-card-head">
      <strong>${escapeHtml(role || agentId)}</strong>
      <span class="team-card-status" data-status role="status">working…</span>
      <span class="team-card-actions">
        <button class="btn-secondary btn-sm" data-stop type="button" aria-label="Stop ${escapeHtml(role || agentId)}">Stop</button>
        <button class="btn-secondary btn-sm hidden" data-retry type="button" aria-label="Retry ${escapeHtml(role || agentId)}">Retry</button>
      </span>
    </div>
    <div class="team-card-body" data-body role="region" aria-label="${escapeHtml(role || agentId)} response" tabindex="0"></div>`;
  wrap.appendChild(card);
  return card;
}

function setCardStatus(card, text, cls) {
  const el = card.querySelector('[data-status]');
  el.textContent = text;
  el.className = `team-card-status ${cls || ''}`;
}

function showSpecialistError(output, message) {
  let error = output.querySelector(':scope > [data-specialist-error]');
  if (!error) {
    error = document.createElement('p');
    error.className = 'team-error';
    error.dataset.specialistError = '';
    output.append(error);
  }
  error.textContent = message;
}

// P33-AUTO-AGENT: one idempotency key per team-run intent
// (scoped to team+task), kept while the outcome is unknown
// (network failure, status 0, dropped stream) so a retry
// re-shows the original run; rotated after a definitive answer
// or a stop. Specialist retries get their own per-agent intent.
let teamIntent = null;
const retryIntents = new Map();

async function runTeam(bodyEl, teamId, task, runBtn, stopAllBtn, setAbort) {
  const root = bodyEl;
  const resultsEl = root.querySelector('#teamsResults');
  if (!teamId || !task) {
    showToast({ type: 'info', title: 'Pick a team and describe the task' });
    return;
  }

  const intentScope = JSON.stringify([teamId, task]);
  if (!teamIntent || teamIntent.scope !== intentScope) {
    teamIntent = { scope: intentScope, key: globalThis.crypto?.randomUUID?.()
      || `k-${Date.now()}-${Math.random().toString(36).slice(2)}` };
  }
  runBtn.classList.add('hidden');
  stopAllBtn.classList.remove('hidden');
  resultsEl.classList.remove('hidden');
  resultsEl.innerHTML = `
    <div class="team-synthesis hidden" id="teamsSynthesis"><h4>Synthesis</h4><div data-synth-body></div></div>
    <div class="team-specialists"><h4>Specialists</h4><div id="teamsSpecialists"></div></div>`;

  const abort = new AbortController();
  setAbort(abort);
  const jobId = jobsMod.startJob({
    kind: 'team',
    title: `${teamId}: ${task.slice(0, 50)}`,
    workspaceId: bodyEl.closest('.tool-tab-body')?.id,
    abort: () => abort.abort(),
  });

  const cards = new Map();
  const outputs = new Map(); // agentId -> full text (for retry rendering)
  let runId = null;
  let synthBuf = '';
  let doneCount = 0;
  let pendingRequests = 0;
  let interrupted = false;
  const synthBody = () => resultsEl.querySelector('[data-synth-body]');

  const updateProgress = () => {
    const total = cards.size || 1;
    jobsMod.updateJob(jobId, { progress: doneCount / total, detail: `${doneCount}/${total} specialists done` });
  };

  const submitSpecialistAction = async (button, action) => {
    if (!button.isConnected || button.disabled) return;
    pendingRequests += 1;
    button.disabled = true;
    runBtn.disabled = true;
    resultsEl.setAttribute('data-workspace-pending-action', '');
    try {
      await action();
    } finally {
      pendingRequests -= 1;
      button.disabled = false;
      runBtn.disabled = pendingRequests > 0;
      resultsEl.toggleAttribute('data-workspace-pending-action', pendingRequests > 0);
    }
  };

  const wireCardButtons = (card, agentId) => {
    const stop = card.querySelector('[data-stop]');
    const retry = card.querySelector('[data-retry]');
    const output = card.querySelector('[data-body]');
    stop.addEventListener('click', () => {
      if (!runId) return;
      return submitSpecialistAction(stop, async () => {
        setCardStatus(card, 'stopping…', '');
        try {
          const result = await (await apiPost('/teams/stop-agent', { run_id: runId, agent_id: agentId })).json();
          if (!card.isConnected || stop.classList.contains('hidden')) return;
          if (!result.stopped) {
            setCardStatus(card, 'working…', '');
            showToast({ type: 'info', title: 'Agent already finished' });
          }
        } catch (err) {
          if (!card.isConnected || stop.classList.contains('hidden')) return;
          setCardStatus(card, 'working…', '');
          showToast({ type: 'error', title: 'Stop failed', message: String(err?.message || err) });
        }
      });
    });
    retry.addEventListener('click', () => {
      const keyboardFocus = document.activeElement === retry;
      return submitSpecialistAction(retry, async () => {
        setCardStatus(card, 'retrying…', '');
        try {
          const retryScope = JSON.stringify([teamId, task, agentId]);
          if (!retryIntents.get(agentId) || retryIntents.get(agentId).scope !== retryScope) {
            retryIntents.set(agentId, { scope: retryScope, key: globalThis.crypto?.randomUUID?.()
              || `k-${Date.now()}-${Math.random().toString(36).slice(2)}` });
          }
          const r = await (await apiPost('/teams/retry-agent', { team_id: teamId, task, agent_id: agentId, idempotency_key: retryIntents.get(agentId).key })).json();
          retryIntents.delete(agentId);
          if (!card.isConnected) return;
          if (r.error || !r.output) throw new Error(r.error || 'Empty response');
          setCardStatus(card, `done (${r.elapsed_s}s)`, 'team-done');
          renderRichMarkdown(output, r.output);
          retry.classList.add('hidden');
          if (keyboardFocus && (document.activeElement === document.body || document.activeElement === retry)) {
            output.focus({ preventScroll: true });
          }
        } catch (err) {
          if (!card.isConnected) return;
          setCardStatus(card, 'failed', 'team-failed');
          showSpecialistError(output, err?.message || String(err));
        }
      });
    });
  };

  try {
    const res = await apiFetch('/teams/run/stream', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ team_id: teamId, task, idempotency_key: teamIntent.key }),
      signal: abort.signal,
    });
    if (!res.ok) throw new Error(plainApiMessage(res.status));
    const handleEvent = (ev) => {
      switch (ev.type) {
        case 'deduplicated':
          showToast({ type: 'info', title: 'Already ran — not run twice', message: ev.content || '' });
          break;
        case 'team_start':
          runId = ev.run_id || runId;
          break;
        case 'specialist_start': {
          const card = cardFor(resultsEl, ev.agent_id, ev.role);
          cards.set(ev.agent_id, card);
          outputs.set(ev.agent_id, '');
          wireCardButtons(card, ev.agent_id);
          setCardStatus(card, 'working…', '');
          updateProgress();
          break;
        }
        case 'specialist_chunk': {
          const card = cards.get(ev.agent_id);
          if (!card) break;
          if (!ev.text) break;
          const text = (outputs.get(ev.agent_id) || '') + ev.text;
          outputs.set(ev.agent_id, text);
          const body = card.querySelector('[data-body]');
          // Append as plain text during streaming for speed; render markdown on done
          const following = body.scrollHeight - body.clientHeight - body.scrollTop <= 12;
          if (body.firstChild?.nodeType === Node.TEXT_NODE) body.firstChild.appendData(ev.text);
          else body.textContent = text;
          if (following) body.scrollTop = body.scrollHeight;
          break;
        }
        case 'specialist_done': {
          const card = cards.get(ev.agent_id);
          doneCount++;
          if (card) {
            outputs.set(ev.agent_id, ev.output || outputs.get(ev.agent_id) || '');
            setCardStatus(card, `done (${ev.elapsed_s}s)`, 'team-done');
            renderRichMarkdown(card.querySelector('[data-body]'), outputs.get(ev.agent_id));
            card.querySelector('[data-stop]').classList.add('hidden');
          }
          updateProgress();
          break;
        }
        case 'specialist_error': {
          const card = cards.get(ev.agent_id);
          doneCount++;
          if (card) {
            setCardStatus(card, 'failed', 'team-failed');
            const output = card.querySelector('[data-body]');
            const partial = outputs.get(ev.agent_id);
            if (partial) renderRichMarkdown(output, partial);
            showSpecialistError(output, ev.error || 'Sangam did not say why. Try again.');
            card.querySelector('[data-stop]').classList.add('hidden');
            card.querySelector('[data-retry]').classList.remove('hidden');
          }
          updateProgress();
          break;
        }
        case 'specialist_stopped': {
          const card = cards.get(ev.agent_id);
          doneCount++;
          if (card) {
            setCardStatus(card, 'stopped', 'team-stopped');
            const partial = outputs.get(ev.agent_id);
            if (partial) renderRichMarkdown(card.querySelector('[data-body]'), partial);
            card.querySelector('[data-stop]').classList.add('hidden');
            card.querySelector('[data-retry]').classList.remove('hidden');
          }
          updateProgress();
          break;
        }
        case 'synthesis_start': {
          resultsEl.querySelector('#teamsSynthesis').classList.remove('hidden');
          jobsMod.updateJob(jobId, { detail: 'Synthesizing…' });
          break;
        }
        case 'synthesis_chunk': {
          synthBuf += ev.text || '';
          synthBody().textContent = synthBuf;
          break;
        }
        case 'synthesis_done': {
          renderRichMarkdown(synthBody(), ev.output || synthBuf);
          break;
        }
        default:
          break;
      }
    };

    let completed = false;
    for await (const { event, data } of parseSSE(res.body)) {
      if (event === 'error') throw new Error(data);
      if (!data) continue;
      const frame = JSON.parse(data);
      if (frame.type === 'error') { teamIntent = null; throw new Error(frame.error || 'Unknown team error'); }
      if (frame.type === 'team_done') {
        completed = true;
        break;
      }
      handleEvent(frame);
    }
    if (abort.signal.aborted) {
      teamIntent = null;
      jobsMod.finishJob(jobId, 'stopped');
    } else if (!completed) {
      throw new Error('The team stream ended before completion.');
    } else {
      teamIntent = null;
      jobsMod.finishJob(jobId, 'done');
      return true;
    }
  } catch (err) {
    if (abort.signal.aborted) {
      teamIntent = null;
      jobsMod.finishJob(jobId, 'stopped');
    } else {
      if (err?.status && err.status !== 0) teamIntent = null;
      interrupted = true;
      abort.abort();
      resultsEl.insertAdjacentHTML('beforeend',
        `<p class="team-error">Team run failed: ${escapeHtml(err?.message || String(err))}</p>`);
      jobsMod.finishJob(jobId, 'failed', String(err?.message || err));
    }
  } finally {
    for (const card of cards.values()) {
      const stop = card.querySelector('[data-stop]');
      if (stop.classList.contains('hidden')) continue;
      stop.classList.add('hidden');
      card.querySelector('[data-retry]').classList.remove('hidden');
      const partial = outputs.get(card.dataset.agent);
      if (partial) renderRichMarkdown(card.querySelector('[data-body]'), partial);
      setCardStatus(card, interrupted ? 'interrupted' : 'stopped', 'team-stopped');
    }
    runBtn.classList.remove('hidden');
    stopAllBtn.classList.add('hidden');
    setAbort(null);
  }
}
