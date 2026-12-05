/**
 * Agent teams UI — pick a team, describe the task, watch specialists work live.
 *
 * The backend gates the team catalog and runs with the `multi_agent` feature.
 * Uses POST /teams/run/stream (SSE): one live card per specialist with
 * per-agent Stop and Retry, then the streamed synthesis.
 * Activity Tray stays in sync via jobs.js (abort + progress updates).
 */

import { apiFetch, apiPost, parseSSE } from '../../shared/http.js';
import * as jobsMod from '../../core/jobs.js';
import { showToast } from '../../shared/toast.js';
import { escapeHtml, setWorkspaceDraftStatus } from '../../shared/utils.js';
import { renderRichMarkdown } from '../../shared/markdown.js';
console.log('[Module] teams.js loaded');

let teamsEnabled = false;

export function isTeamsEnabled() {
  return teamsEnabled;
}

export async function initTeams() {
  // Navigation via studio rail (core/nav.js) — no per-button wiring needed.
  try {
    const data = await (await apiFetch('/features')).json();
    teamsEnabled = !!(data && data.features && data.features.multi_agent);
  } catch {
    teamsEnabled = false;
  }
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
      <section class="teams-debate" aria-label="Debate">
        <h3>Debate</h3>
        <p class="settings-hint">Stage a structured debate between personas on one topic, then read the synthesis. Debates run server-side and need a configured model.</p>
        <form id="teamsDebateForm" class="kn-mem-controls">
          <input type="text" id="teamsDebateTopic" class="provider-key-input" placeholder="Debate topic" aria-label="Debate topic" style="flex:1" required>
          <select id="teamsDebatePersonas" class="provider-key-input" multiple size="4" aria-label="Debate personas"></select>
          <label class="kn-toggle">Rounds <input type="number" id="teamsDebateRounds" class="provider-key-input" value="3" min="1" max="6" aria-label="Debate rounds" style="width:4rem"></label>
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
}

/** SG-0010 (D-UIP2-1): frontend caller for Teams debates. The run
 * is a 202 + poll: the tab keeps its pending marker while the debate
 * runs, so the close dialog warns, and the Activity Tray job carries
 * the poll progress. */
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
    if (runDebateBtn.disabled || !topic || polling) return;
    if (personaIds.length < 2) {
      status.textContent = 'Pick at least two personas to debate.';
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
    try {
      const data = await (await apiPost('/teams/debate/run', {
        topic, persona_ids: personaIds, rounds,
      })).json();
      const debateJobId = data.job_id;
      if (!debateJobId) throw new Error('The debate did not return a job id.');
      const poll = async () => {
        if (!form.isConnected) { finish('stopped'); return; }
        try {
          const job = await (await apiFetch(`/teams/debate/jobs/${encodeURIComponent(debateJobId)}`)).json();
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
            status.textContent = `Debate failed: ${job.error || 'unknown error'}`;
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
        <button class="btn-secondary btn-sm" data-stop type="button">Stop</button>
        <button class="btn-secondary btn-sm hidden" data-retry type="button">Retry</button>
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

async function runTeam(bodyEl, teamId, task, runBtn, stopAllBtn, setAbort) {
  const root = bodyEl;
  const resultsEl = root.querySelector('#teamsResults');
  if (!teamId || !task) {
    showToast({ type: 'info', title: 'Pick a team and describe the task' });
    return;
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
          const r = await (await apiPost('/teams/retry-agent', { team_id: teamId, task, agent_id: agentId })).json();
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
      body: JSON.stringify({ team_id: teamId, task }),
      signal: abort.signal,
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const handleEvent = (ev) => {
      switch (ev.type) {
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
            showSpecialistError(output, ev.error || 'Unknown error');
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
      if (frame.type === 'error') throw new Error(frame.error || 'Unknown team error');
      if (frame.type === 'team_done') {
        completed = true;
        break;
      }
      handleEvent(frame);
    }
    if (abort.signal.aborted) {
      jobsMod.finishJob(jobId, 'stopped');
    } else if (!completed) {
      throw new Error('The team stream ended before completion.');
    } else {
      jobsMod.finishJob(jobId, 'done');
      return true;
    }
  } catch (err) {
    if (abort.signal.aborted) {
      jobsMod.finishJob(jobId, 'stopped');
    } else {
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
