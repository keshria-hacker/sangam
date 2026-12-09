/**
 * Engineering pipeline page (Batch 5) — Work > Engineering section.
 *
 * Renders the enforced pipeline list, stage progress, advance form and
 * artifact view. Stages advance only in order (grill -> brainstorm ->
 * design -> plan -> subagent -> review-spec -> review-quality -> finish);
 * the backend returns 422 on out-of-order advances or missing review
 * prerequisites, and that error is shown, not hidden.
 */
import { apiGet, apiPost } from '../../shared/http.js';
import { showToast } from '../../shared/toast.js';
import { escapeHtml, setWorkspaceDraftStatus } from '../../shared/utils.js';

console.log('[Module] engineering.js loaded');

export async function renderEngineeringPage(bodyEl) {
  bodyEl.innerHTML = `
    <section class="library" aria-labelledby="engTitle">
      <h2 id="engTitle">Engineering</h2>
      <p class="settings-hint">Enforced workflow: challenge the idea, brainstorm, design, plan, subagent, two-stage review, finish. The subagent stage runs a linked team run when a model is configured, otherwise it records a marked handoff brief — never fabricated output.</p>
      <h3>New pipeline</h3>
      <form id="engCreateForm" class="field-stack">
        <label>Title <input type="text" id="engTitleInput" placeholder="Feature name" aria-label="Pipeline title" required></label>
        <label>Goal <input type="text" id="engGoalInput" placeholder="What are we building?" aria-label="Pipeline goal"></label>
        <button type="submit" class="btn" aria-label="Create engineering pipeline">Create pipeline</button>
      </form>
      <h3>Pipelines</h3>
      <p id="engListStatus" class="settings-hint" role="status"></p>
      <button type="button" id="engReload" class="btn-secondary btn-sm hidden">Reload pipelines</button>
      <div id="engList" role="region" aria-label="Engineering pipelines"><p class="settings-hint">Loading…</p></div>
    </section>`;

  const listEl = bodyEl.querySelector('#engList');
  const listStatus = bodyEl.querySelector('#engListStatus');
  const reload = bodyEl.querySelector('#engReload');
  const createForm = bodyEl.querySelector('#engCreateForm');
  const titleInput = createForm.querySelector('#engTitleInput');
  const goalInput = createForm.querySelector('#engGoalInput');
  const createButton = createForm.querySelector('button');
  const stageDrafts = new Map();
  const pendingStages = new Set();
  const completedStages = new Set();
  let creating = false;
  let listRevision = 0;
  const updatePending = () => bodyEl.toggleAttribute('data-workspace-pending-action', creating || pendingStages.size > 0);
  const updateCreationDraft = () => setWorkspaceDraftStatus(createForm, Boolean(titleInput.value || goalInput.value));
  createForm.addEventListener('input', updateCreationDraft);
  reload.addEventListener('click', () => load());

  function refreshStageControls() {
    for (const form of listEl.querySelectorAll('[data-advance]')) {
      const { stageKey } = form.dataset;
      const disabled = pendingStages.has(stageKey) || completedStages.has(stageKey);
      form.querySelectorAll('textarea, select, button').forEach((control) => { control.disabled = disabled; });
    }
  }

  async function load() {
    const revision = ++listRevision;
    try {
      const data = await (await apiGet('/engineering')).json();
      if (revision !== listRevision || !bodyEl.isConnected) return;
      const pipes = Array.isArray(data) ? data : [];
      const byId = new Map(pipes.map((pipe) => [pipe.id, pipe]));
      const liveStages = new Set(pipes.map((pipe) => `${pipe.id}:${pipe.next_stage}`));
      for (const key of completedStages) if (!liveStages.has(key)) completedStages.delete(key);
      listStatus.textContent = '';
      reload.classList.add('hidden');
      listEl.innerHTML = pipes.map((p) => `
        <div class="lib-card eng-card" data-pipe="${escapeHtml(p.id)}">
          <div class="lib-card-head">
            <strong>${escapeHtml(p.title)}</strong>
            <span class="settings-hint">${escapeHtml(p.current_stage || 'not started')} → ${escapeHtml(p.next_stage || 'done')}</span>
          </div>
          <p class="settings-hint">Progress: ${(p.stages || []).length} stage(s) recorded — now: ${escapeHtml(p.current_stage || 'not started')}, next: ${escapeHtml(p.next_stage || 'done')}.</p>
          <p class="lib-desc">${escapeHtml(p.goal || '')}</p>
          <div class="eng-stages">
            ${(p.stages || []).map((s) => `
              <div class="eng-stage">
                <strong>${escapeHtml(s.stage)}</strong>
                ${s.verdict ? `<span class="lib-kind">${escapeHtml(s.verdict)}</span>` : ''}
                <span class="settings-hint">${escapeHtml(s.source || '')}</span>
                <pre class="lib-skill-md">${escapeHtml((s.artifact || '').slice(0, 1000))}</pre>
              </div>`).join('') || '<p class="settings-hint">No stages yet.</p>'}
          </div>
          ${p.next_stage ? `
          <form class="eng-advance-form" data-advance>
            <label>Advance to ${escapeHtml(p.next_stage)}
              <textarea data-artifact placeholder="Stage artifact text (for the subagent stage, a request note — the output comes from the team run or a handoff brief)" aria-label="Stage artifact"></textarea>
            </label>
            ${p.next_stage.startsWith('review') ? `
            <label>Verdict
              <select data-verdict aria-label="Review verdict">
                <option value="pass">pass</option>
                <option value="fail">fail</option>
              </select>
            </label>
            <label>Prerequisite artifact id
              <select data-prereq aria-label="Prerequisite artifact">
                ${(p.stages || []).map((s) => `<option value="${escapeHtml(s.id)}">${escapeHtml(s.stage)}</option>`).join('')}
              </select>
            </label>` : ''}
            <button type="submit" class="btn-secondary btn-sm" aria-label="Advance pipeline stage">Advance: ${escapeHtml(p.next_stage)}</button>
          </form>` : '<p class="settings-hint">Pipeline finished.</p>'}
          <p class="settings-hint" data-eng-advance-status role="status"></p>
        </div>`).join('') || '<p class="settings-hint">No pipelines yet.</p>';
      listEl.querySelectorAll('[data-advance]').forEach((form) => {
        const pipeId = form.closest('.eng-card').dataset.pipe;
        const pipe = byId.get(pipeId);
        const artifact = form.querySelector('[data-artifact]');
        const verdict = form.querySelector('[data-verdict]');
        const prerequisite = form.querySelector('[data-prereq]');
        const key = `${pipeId}:${pipe.next_stage}`;
        form.dataset.stageKey = key;
        const read = () => ({
          stage: pipe.next_stage,
          artifact: artifact.value,
          ...(verdict && { verdict: verdict.value }),
          ...(prerequisite && { prerequisite_artifact_id: prerequisite.value }),
        });
        const defaults = JSON.stringify(read());
        const draft = stageDrafts.get(key);
        if (draft) {
          artifact.value = draft.artifact;
          if (verdict) verdict.value = draft.verdict;
          if (prerequisite && Array.from(prerequisite.options).some((option) => option.value === draft.prerequisite_artifact_id)) {
            prerequisite.value = draft.prerequisite_artifact_id;
          }
        }
        const updateStageDraft = () => {
          const values = read();
          const dirty = JSON.stringify(values) !== defaults;
          if (dirty) stageDrafts.set(key, { ...values, title: pipe.title });
          else stageDrafts.delete(key);
          setWorkspaceDraftStatus(listEl, stageDrafts.size > 0);
        };
        form.addEventListener('input', updateStageDraft);
        form.addEventListener('change', updateStageDraft);
        form.addEventListener('submit', async (ev) => {
          ev.preventDefault();
          if (pendingStages.has(key) || completedStages.has(key)) return;
          const body = read();
          const statusEl = form.closest('.eng-card')?.querySelector('[data-eng-advance-status]');
          pendingStages.add(key);
          updatePending();
          refreshStageControls();
          // SG-0233: a visible status line while the advance runs —
          // the subagent stage runs a team run server-side, so the
          // wait is real and the tab must say what it is doing.
          if (statusEl) statusEl.textContent = `Advancing to ${pipe.next_stage}…`;
          try {
            await apiPost(`/engineering/${encodeURIComponent(pipeId)}/advance`, body);
            completedStages.add(key);
            stageDrafts.delete(key);
            setWorkspaceDraftStatus(listEl, stageDrafts.size > 0);
            if (!bodyEl.isConnected) return;
            showToast({ type: 'success', title: `Advanced to ${pipe.next_stage}` });
            await load();
          } catch (err) {
            if (bodyEl.isConnected) showToast({ type: 'error', title: 'Advance failed', message: err?.message || String(err) });
          } finally {
            pendingStages.delete(key);
            updatePending();
            refreshStageControls();
            if (statusEl) statusEl.textContent = '';
          }
        });
      });
      for (const [key, draft] of stageDrafts) {
        if (liveStages.has(key)) continue;
        const recovery = document.createElement('section');
        recovery.innerHTML = `<p class="settings-hint"></p><textarea class="create-ed-input" readonly></textarea>
          <button type="button" class="btn-secondary btn-sm">Discard draft</button>`;
        const label = `Draft for ${draft.title} · ${draft.stage}. This stage has changed. Copy any text you need.`;
        recovery.querySelector('p').textContent = label;
        recovery.querySelector('textarea').setAttribute('aria-label', label);
        recovery.querySelector('textarea').value = draft.artifact;
        recovery.querySelector('button').addEventListener('click', () => {
          stageDrafts.delete(key);
          recovery.remove();
          setWorkspaceDraftStatus(listEl, stageDrafts.size > 0);
        });
        listEl.append(recovery);
      }
      refreshStageControls();
    } catch (err) {
      if (revision !== listRevision || !bodyEl.isConnected) return;
      listStatus.textContent = `Could not load pipelines: ${err?.message || String(err)}`;
      reload.classList.remove('hidden');
      listEl.querySelector('p:only-child')?.remove();
    }
  }

  createForm.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    if (creating) return;
    const titleDraft = titleInput.value;
    const goalDraft = goalInput.value;
    if (!titleDraft.trim()) {
      showToast({ type: 'error', title: 'Enter a pipeline title' });
      return;
    }
    creating = true;
    createButton.disabled = true;
    updatePending();
    try {
      await apiPost('/engineering', {
        title: titleDraft.trim(),
        goal: goalDraft.trim(),
      });
      if (!bodyEl.isConnected) return;
      if (titleInput.value === titleDraft && goalInput.value === goalDraft) createForm.reset();
      updateCreationDraft();
      showToast({ type: 'success', title: 'Pipeline created' });
      await load();
    } catch (err) {
      if (bodyEl.isConnected) showToast({ type: 'error', title: 'Create failed', message: err?.message || String(err) });
    } finally {
      creating = false;
      createButton.disabled = false;
      updatePending();
    }
  });

  await load();
}
