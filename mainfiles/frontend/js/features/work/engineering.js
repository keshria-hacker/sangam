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


function markInvalid(field) {
  if (!field) return;
  field.setAttribute('aria-invalid', 'true');
  const clear = () => field.removeAttribute('aria-invalid');
  field.addEventListener('input', clear, { once: true });
  field.addEventListener('change', clear, { once: true });
  field.focus();
}

// One submit in flight per form: returns a release function, or
// null when this submit is a duplicate of one still running.
function guardSubmit(ev) {
  const btn = ev.target.querySelector('[type="submit"]');
  if (!btn || btn.disabled) return null;
  btn.disabled = true;
  return () => { btn.disabled = false; };
}

// P3-51 (D-P51-5): a pending /spec prefill from chat — { projectId,
// title }. Chat sets it (via setSpecPrefill) just before opening
// this panel; the panel consumes and clears it once the project
// list has loaded, so a /spec in chat lands on the spec form with
// the chat's project selected and the title filled in.
let pendingSpecPrefill = null;

export function setSpecPrefill(prefill) {
  pendingSpecPrefill = prefill && typeof prefill === 'object' ? prefill : null;
}

export async function renderEngineeringPage(bodyEl) {
  bodyEl.innerHTML = `
    <section class="library">
      <div class="sg-panel">
        <div class="sg-panel-head"><h3 class="sg-panel-title">Pipelines</h3></div>
        <p class="settings-hint">Challenge → brainstorm → design → plan → subagent → review → finish, in order.</p>
        <p id="engListStatus" class="settings-hint" role="status"></p>
        <button type="button" id="engReload" class="btn-secondary btn-sm hidden">Reload pipelines</button>
        <div id="engList" role="region" aria-label="Engineering pipelines"><p class="settings-hint">Loading…</p></div>
      </div>
      <details class="sg-panel sg-panel-collapse" data-eng-create>
        <summary>New pipeline</summary>
        <form id="engCreateForm" class="field-stack">
          <label>Title <input type="text" id="engTitleInput" placeholder="Feature name" aria-label="Pipeline title" required></label>
          <label>Goal <input type="text" id="engGoalInput" placeholder="What are we building?" aria-label="Pipeline goal"></label>
          <button type="submit" class="btn-primary" aria-label="Create pipeline: create an engineering pipeline">Create pipeline</button>
        </form>
      </details>
    </section>
    <section class="library" aria-labelledby="specTitle">
      <div class="sg-panel">
        <div class="sg-panel-head"><h2 class="sg-panel-title" id="specTitle">Spec workflow</h2></div>
        <p class="settings-hint">Constitution → spec → plan → tasks per project. Start one from chat with /spec.</p>
        <label>Project
          <select id="specProjectSelect" aria-label="Project for specs">
            <option value="">Choose a project…</option>
          </select>
        </label>
        <p id="specProjectStatus" class="settings-hint" role="status"></p>
        <h3>Specs in this project</h3>
        <p id="specListStatus" class="settings-hint" role="status"></p>
        <div id="specList" role="region" aria-label="Project specs"><p class="settings-hint">Choose a project first.</p></div>
      </div>
      <details class="sg-panel sg-panel-collapse" data-spec-create>
        <summary>New spec</summary>
      <form id="specCreateForm" class="field-stack">
        <label>Title <input type="text" id="specTitleInput" placeholder="Feature name" aria-label="Spec title" required></label>
        <label>Problem <input type="text" id="specProblemInput" placeholder="What problem does this solve?" aria-label="Spec problem"></label>
        <label>Principles (one per line) <textarea id="specPrinciplesInput" placeholder="Principle: every change ships with a test" aria-label="Spec principles" required></textarea></label>
        <label>Goals (one per line) <textarea id="specGoalsInput" placeholder="Log in with email and password" aria-label="Spec goals"></textarea></label>
        <label>Constraints (one per line) <textarea id="specConstraintsInput" placeholder="No new tables" aria-label="Spec constraints"></textarea></label>
        <label>Plan — research <textarea id="specPlanResearch" placeholder="What was learned; which options were considered" aria-label="Plan research"></textarea></label>
        <label>Plan — data model <textarea id="specPlanModel" placeholder="Tables / shapes this touches" aria-label="Plan data model"></textarea></label>
        <label>Plan — contracts <textarea id="specPlanContracts" placeholder="Routes / APIs this adds or changes" aria-label="Plan contracts"></textarea></label>
        <label>Plan — quickstart <textarea id="specPlanQuickstart" placeholder="How to try it once built" aria-label="Plan quickstart"></textarea></label>
        <label>Tasks (one per line: Title — files: a.py, b.py — covers: FR-001 — check: true) <textarea id="specTasksInput" placeholder="Implement login — files: src/auth.py — covers: FR-001 — check: true" aria-label="Spec tasks" required></textarea></label>
        <button type="submit" class="btn-primary" aria-label="Create spec">Create spec</button>
      </form>
      </details>
      <div class="sg-panel">
      <div class="sg-panel-head"><h3 class="sg-panel-title">Bug fix</h3></div>
      <p class="settings-hint">Assess → fix → verify. A fix runs its test command for real.</p>
      <form id="specBugForm" class="field-stack">
        <label>Pipeline
          <select id="specBugPipe" aria-label="Pipeline for the bug"></select>
        </label>
        <label>Bug title <input type="text" id="specBugTitle" aria-label="Bug title" required></label>
        <label>Symptoms <textarea id="specBugSymptoms" aria-label="Bug symptoms"></textarea></label>
        <label>Reproduction <textarea id="specBugRepro" aria-label="Bug reproduction"></textarea></label>
        <button type="submit" class="btn-secondary btn-sm" aria-label="Record bug">Record bug</button>
      </form>
      <form id="specBugFixForm" class="field-stack">
        <label>Bug
          <select id="specBugFixSelect" aria-label="Bug to fix"></select>
        </label>
        <label>Test command <input type="text" id="specBugFixCmd" placeholder="true" aria-label="Bug fix test command" required></label>
        <label>Note <input type="text" id="specBugFixNote" aria-label="Bug fix note"></label>
        <button type="submit" class="btn-secondary btn-sm" aria-label="Record fix attempt">Record fix attempt</button>
      </form>
      <form id="specBugVerifyForm" class="field-stack">
        <label>Bug
          <select id="specBugVerifySelect" aria-label="Bug to verify"></select>
        </label>
        <label>Verdict
          <select id="specBugVerdict" aria-label="Bug verdict">
            <option value="verified">verified</option>
            <option value="partial">partial</option>
            <option value="failed">failed</option>
          </select>
        </label>
        <label>Evidence <textarea id="specBugEvidence" aria-label="Bug verification evidence"></textarea></label>
        <button type="submit" class="btn-secondary btn-sm" aria-label="Record verdict">Record verdict</button>
      </form>
      <div id="specBugList" role="region" aria-label="Bugs"><p class="settings-hint">Choose a pipeline to see its bugs.</p></div>
      </div>
      <div class="sg-panel">
      <div class="sg-panel-head"><h3 class="sg-panel-title">Idea assessment</h3></div>
      <p class="settings-hint">Intake → research → define → shape → decide. A go does not auto-create a spec.</p>
      <form id="specIdeaForm" class="field-stack">
        <label>Pipeline
          <select id="specIdeaPipe" aria-label="Pipeline for the idea"></select>
        </label>
        <label>Idea title <input type="text" id="specIdeaTitle" aria-label="Idea title" required></label>
        <label>Problem <textarea id="specIdeaProblem" aria-label="Idea problem"></textarea></label>
        <button type="submit" class="btn-secondary btn-sm" aria-label="Record idea">Record idea</button>
      </form>
      <form id="specIdeaAdvanceForm" class="field-stack">
        <label>Idea
          <select id="specIdeaSelect" aria-label="Idea to advance"></select>
        </label>
        <label>Stage
          <select id="specIdeaStage" aria-label="Idea stage">
            <option value="research">research</option>
            <option value="define">define</option>
            <option value="shape">shape</option>
            <option value="decide">decide</option>
          </select>
        </label>
        <label>Stage notes <textarea id="specIdeaArtifact" aria-label="Idea stage notes"></textarea></label>
        <label>Decision (decide only)
          <select id="specIdeaDecision" aria-label="Idea decision">
            <option value="">—</option>
            <option value="go">go</option>
            <option value="needs-clarification">needs-clarification</option>
            <option value="kill">kill</option>
          </select>
        </label>
        <label>Rationale (decide only) <textarea id="specIdeaRationale" aria-label="Idea decision rationale"></textarea></label>
        <button type="submit" class="btn-secondary btn-sm" aria-label="Advance idea">Advance idea</button>
      </form>
      <div id="specIdeaList" role="region" aria-label="Ideas"><p class="settings-hint">Choose a pipeline to see its ideas.</p></div>
      </div>
      <div class="sg-panel">
      <div class="sg-panel-head"><h3 class="sg-panel-title">Grill, diagnosing-bugs &amp; handoff</h3></div>
      <p class="settings-hint">Grill the design (10-round cap), diagnose with a red reproduction first, then hand off.</p>
      <form id="grillForm" class="field-stack">
        <label>Topic <input type="text" id="grillTopicInput" placeholder="Feature or decision to grill" aria-label="Grill topic" required></label>
        <button type="submit" class="btn-secondary btn-sm" aria-label="Start grill">Start grill</button>
      </form>
      <div id="grillBox" role="region" aria-label="Grill interview" hidden>
        <p id="grillQuestion" class="settings-hint" role="status"></p>
        <form id="grillAnswerForm" class="field-stack">
          <label>Answer <textarea id="grillAnswerInput" aria-label="Grill answer" required></textarea></label>
          <label><input type="checkbox" id="grillFollowUp"> This answer was vague — ask a clarification on the same branch</label>
          <label>Define a term (one per line: Term — definition) <textarea id="grillTermsInput" aria-label="Grill terms"></textarea></label>
          <label>Decision (optional) <input type="text" id="grillDecisionInput" aria-label="Grill decision"></label>
          <button type="submit" class="btn-secondary btn-sm" aria-label="Answer grill question">Answer</button>
          <button type="button" class="btn-secondary btn-sm" id="grillFinishButton" aria-label="Finish grill — write glossary + ADR notes">Finish grill — write glossary + ADR notes</button>
        </form>
        <p id="grillStatus" class="settings-hint" role="status"></p>
      </div>
      <h3>Diagnosing bugs</h3>
      <form id="diagnoseForm" class="field-stack">
        <label>Bug <input type="text" id="diagnoseBugInput" placeholder="What goes wrong, and when" aria-label="Bug to diagnose" required></label>
        <button type="submit" class="btn-secondary btn-sm" aria-label="Start diagnosing bug">Start diagnosing</button>
      </form>
      <div id="diagnoseBox" role="region" aria-label="Diagnosing bugs" hidden>
        <p id="diagnoseStatus" class="settings-hint" role="status"></p>
        <form id="diagnoseAdvanceForm" class="field-stack">
          <label>Evidence <textarea id="diagnoseEvidenceInput" placeholder="Failing output for reproduce; observation for instrument; test result for regression" aria-label="Diagnose evidence" required></textarea></label>
          <label><input type="checkbox" id="diagnosePassedInput" checked> <span id="diagnosePassedLabel">This step went red (the failing output above proves it)</span></label>
          <button type="submit" class="btn-secondary btn-sm" aria-label="Advance phase: advance the diagnose phase">Advance phase</button>
        </form>
        <p id="diagnoseDetail" class="settings-hint" role="status"></p>
      </div>
      <h3>Handoff</h3>
      <form id="handoffForm" class="field-stack">
        <label>Goal <input type="text" id="handoffGoalInput" aria-label="Handoff goal"></label>
        <label>Done (one per line) <textarea id="handoffDoneInput" aria-label="Handoff done"></textarea></label>
        <label>Pending (one per line) <textarea id="handoffPendingInput" aria-label="Handoff pending"></textarea></label>
        <label>Decisions (one per line) <textarea id="handoffDecisionsInput" aria-label="Handoff decisions"></textarea></label>
        <label>Next step <input type="text" id="handoffNextStepInput" aria-label="Handoff next step"></label>
        <button type="submit" class="btn-secondary btn-sm" aria-label="Write handoff">Write handoff</button>
      </form>
      <p id="handoffStatus" class="settings-hint" role="status"></p>
      <pre role="region" id="handoffPreview" class="lib-skill-md" tabindex="0" aria-label="Handoff preview"></pre>
      </div>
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
  // P42-AUTO-AGENT: one idempotency key per create/advance
  // intent, scoped to the exact submitted content, kept while
  // the outcome is unknown and rotated after a definitive answer.
  const intentKeys = new Map();
  const intentKey = (scope) => {
    if (!intentKeys.has(scope)) {
      intentKeys.set(scope, globalThis.crypto?.randomUUID?.()
        || `k-${Date.now()}-${Math.random().toString(36).slice(2)}`);
    }
    return intentKeys.get(scope);
  };
  const settleIntent = (scope, err) => {
    if (!err || (err.status && err.status !== 409)) {
      intentKeys.delete(scope);
    }
  };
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
          <p class="lib-desc" title="${escapeHtml(p.goal || '')}">${escapeHtml(p.goal || '')}</p>
          <div class="eng-stages">
            ${(p.stages || []).map((s) => `
              <div class="eng-stage">
                <strong>${escapeHtml(s.stage)}</strong>
                ${s.verdict ? `<span class="lib-kind">${escapeHtml(s.verdict)}</span>` : ''}
                <span class="settings-hint">${escapeHtml(s.source || '')}</span>
                <pre class="lib-skill-md" tabindex="0" role="region" aria-label="Stage artifact">${escapeHtml((s.artifact || '').slice(0, 1000))}</pre>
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
            <button type="submit" class="btn-secondary btn-sm" aria-label="Advance: ${escapeHtml(p.next_stage)} (next pipeline stage)">Advance: ${escapeHtml(p.next_stage)}</button>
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
          const scope = `eng-advance:${pipeId}:${JSON.stringify(body)}`;
          try {
            const result = await (await apiPost(
              `/engineering/${encodeURIComponent(pipeId)}/advance`,
              { ...body, idempotency_key: intentKey(scope) })).json();
            settleIntent(scope);
            completedStages.add(key);
            stageDrafts.delete(key);
            setWorkspaceDraftStatus(listEl, stageDrafts.size > 0);
            if (!bodyEl.isConnected) return;
            showToast({ type: 'success',
              title: result.deduplicated
                ? `Already advanced to ${pipe.next_stage} — not run again`
                : `Advanced to ${pipe.next_stage}` });
            await load();
          } catch (err) {
            settleIntent(scope, err);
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
      markInvalid(titleInput);
      return;
    }
    creating = true;
    createButton.disabled = true;
    updatePending();
    const scope = `eng-create:${titleDraft.trim()}:${goalDraft.trim()}`;
    try {
      const result = await (await apiPost('/engineering', {
        title: titleDraft.trim(),
        goal: goalDraft.trim(),
        idempotency_key: intentKey(scope),
      })).json();
      settleIntent(scope);
      if (!bodyEl.isConnected) return;
      if (titleInput.value === titleDraft && goalInput.value === goalDraft) createForm.reset();
      updateCreationDraft();
      showToast({ type: 'success',
        title: result.deduplicated
          ? 'That pipeline already exists' : 'Pipeline created' });
      await load();
    } catch (err) {
      settleIntent(scope, err);
      if (bodyEl.isConnected) showToast({ type: 'error', title: 'Create failed', message: err?.message || String(err) });
    } finally {
      creating = false;
      createButton.disabled = false;
      updatePending();
    }
  });

  // ---------------------------------------------------------- spec workflow
  // P3-12: per-project spec workflow. The create form advances
  // constitution → spec → plan → tasks server-side (templates +
  // structural validation, no LLM) and publishes each stage as a
  // versioned spec artifact in the project; the converge button
  // re-runs the project's checks until the report says converged
  // (or the round cap / a stall). Bugs and ideas live on the same
  // pipeline; the selects below are fed from the chosen project's
  // specs.
  const specProjectSelect = bodyEl.querySelector('#specProjectSelect');
  const specProjectStatus = bodyEl.querySelector('#specProjectStatus');
  const specList = bodyEl.querySelector('#specList');
  const specListStatus = bodyEl.querySelector('#specListStatus');
  const specCreateForm = bodyEl.querySelector('#specCreateForm');
  const specBugPipe = bodyEl.querySelector('#specBugPipe');
  const specBugList = bodyEl.querySelector('#specBugList');
  const specBugFixSelect = bodyEl.querySelector('#specBugFixSelect');
  const specBugVerifySelect = bodyEl.querySelector('#specBugVerifySelect');
  const specIdeaPipe = bodyEl.querySelector('#specIdeaPipe');
  const specIdeaList = bodyEl.querySelector('#specIdeaList');
  const specIdeaSelect = bodyEl.querySelector('#specIdeaSelect');
  let specPipes = [];

  const splitLines = (value) => value.split('\n').map((l) => l.trim()).filter(Boolean);
  function parseSpecTasks(text) {
    return splitLines(text).map((line) => {
      const parts = line.split(' — ').map((p) => p.trim());
      const task = { title: parts[0], files: [], parallel: false, covers: [], test_command: '' };
      for (const part of parts.slice(1)) {
        if (part === '[P]') { task.parallel = true; continue; }
        const idx = part.indexOf(':');
        if (idx === -1) continue;
        const key = part.slice(0, idx).trim();
        const value = part.slice(idx + 1).trim();
        if (key === 'files') task.files = value.split(',').map((f) => f.trim()).filter(Boolean);
        else if (key === 'covers') task.covers = value.split(',').map((c) => c.trim()).filter(Boolean);
        else if (key === 'check') task.test_command = value;
      }
      return task;
    });
  }
  function fillPipeSelects() {
    const options = specPipes.map((p) => `<option value="${escapeHtml(p)}">${escapeHtml(p)}</option>`).join('');
    for (const sel of [specBugPipe, specIdeaPipe]) {
      sel.innerHTML = options || '<option value="">No specs yet</option>';
    }
  }
  async function loadBugs() {
    const pid = specBugPipe.value;
    if (!pid) { specBugList.innerHTML = '<p class="settings-hint">Choose a pipeline above to see its bugs.</p>'; return; }
    try {
      const bugs = await (await apiGet(`/engineering/${encodeURIComponent(pid)}/chain/bugs`)).json();
      specBugList.innerHTML = bugs.map((b) => `
        <div class="lib-card"><strong>${escapeHtml(b.title)}</strong>
          <span class="lib-kind">${escapeHtml(b.status)}</span>
          ${b.verdict ? `<span class="lib-kind">${escapeHtml(b.verdict)}</span>` : ''}
          <span class="settings-hint">${b.fix_attempts} fix attempt(s) · ${escapeHtml(b.id)}</span>
          ${b.artifact_id ? `<span class="settings-hint">Bugs/${escapeHtml(b.id)} artifact saved</span>` : ''}
        </div>`).join('') || '<p class="settings-hint">No bugs recorded for this pipeline.</p>';
      const bugOptions = bugs.map((b) => `<option value="${escapeHtml(b.id)}">${escapeHtml(b.title)}</option>`).join('');
      specBugFixSelect.innerHTML = bugOptions || '<option value="">No bugs yet</option>';
      specBugVerifySelect.innerHTML = bugOptions || '<option value="">No bugs yet</option>';
    } catch (err) {
      specBugList.innerHTML = `<p class="settings-hint">Could not load bugs: ${escapeHtml(err?.message || String(err))}</p>`;
    }
  }
  async function loadIdeas() {
    const pid = specIdeaPipe.value;
    if (!pid) { specIdeaList.innerHTML = '<p class="settings-hint">Choose a pipeline above to see its ideas.</p>'; return; }
    try {
      const ideas = await (await apiGet(`/engineering/${encodeURIComponent(pid)}/chain/ideas`)).json();
      specIdeaList.innerHTML = ideas.map((i) => `
        <div class="lib-card"><strong>${escapeHtml(i.title)}</strong>
          <span class="lib-kind">${escapeHtml(i.stage)}</span>
          ${i.decision ? `<span class="lib-kind">${escapeHtml(i.decision)}</span>` : ''}
          <span class="settings-hint">${escapeHtml(i.id)}</span>
          ${i.artifact_id ? `<span class="settings-hint">Ideas/${escapeHtml(i.id)} artifact saved</span>` : ''}
        </div>`).join('') || '<p class="settings-hint">No ideas recorded for this pipeline.</p>';
      specIdeaSelect.innerHTML = ideas.map((i) => `<option value="${escapeHtml(i.id)}">${escapeHtml(i.title)}</option>`).join('') || '<option value="">No ideas yet</option>';
    } catch (err) {
      specIdeaList.innerHTML = `<p class="settings-hint">Could not load ideas: ${escapeHtml(err?.message || String(err))}</p>`;
    }
  }
  async function loadSpecs() {
    const projectId = specProjectSelect.value;
    if (!projectId) {
      specList.innerHTML = '<p class="settings-hint">Choose a project first.</p>';
      specListStatus.textContent = '';
      specPipes = [];
      fillPipeSelects();
      await loadBugs();
      await loadIdeas();
      return;
    }
    specListStatus.textContent = 'Loading specs…';
    try {
      const specs = await (await apiGet(`/projects/${encodeURIComponent(projectId)}/specs`)).json();
      specListStatus.textContent = '';
      specPipes = specs.map((s) => s.pipeline_id).filter(Boolean);
      fillPipeSelects();
      specList.innerHTML = specs.map((s) => {
        const st = s.state || {};
        return `
        <div class="lib-card" data-spec-pipe="${escapeHtml(s.pipeline_id || '')}">
          <div class="lib-card-head">
            <strong>${escapeHtml(s.title || 'Spec')}</strong>
            <span class="settings-hint">${escapeHtml(st.current_stage || 'no chain yet')} · ${st.finished ? 'finished' : 'in progress'}${st.convergence ? ` · convergence: ${escapeHtml(st.convergence)}` : ''}</span>
          </div>
          <p class="settings-hint">${escapeHtml(s.pipeline_id || 'pipeline link missing — footer edited away')}</p>
          <p class="lib-desc">${(s.artifacts || []).map((a) => escapeHtml(a.title)).join(' · ') || 'No published artifacts.'}</p>
          ${s.pipeline_id ? `
          <button type="button" class="btn-secondary btn-sm" data-converge="${escapeHtml(s.pipeline_id)}" aria-label="Run convergence check">Run convergence check</button>
          <pre role="region" class="lib-skill-md" data-converge-report tabindex="0" aria-label="Convergence report"></pre>` : ''}
        </div>`;
      }).join('') || '<p class="settings-hint">No specs in this project yet.</p>';
      await loadBugs();
      await loadIdeas();
    } catch (err) {
      specListStatus.textContent = `Could not load specs: ${err?.message || String(err)}`;
    }
  }
  specProjectSelect.addEventListener('change', () => loadSpecs());
  specBugPipe.addEventListener('change', () => loadBugs());
  specIdeaPipe.addEventListener('change', () => loadIdeas());
  specList.addEventListener('click', async (ev) => {
    const button = ev.target.closest('[data-converge]');
    if (!button) return;
    const pid = button.dataset.converge;
    const card = button.closest('[data-spec-pipe]');
    const reportEl = card?.querySelector('[data-converge-report]');
    button.disabled = true;
    if (reportEl) reportEl.textContent = 'Running convergence check…';
    // P43-AUTO-AGENT: one intent key per spec action, kept while
    // the outcome is unknown so a retry cannot re-run test
    // commands or duplicate a row.
    const scope = `spec-converge:${pid}`;
    try {
      const result = await (await apiPost(`/engineering/${encodeURIComponent(pid)}/chain/converge`, { idempotency_key: intentKey(scope) })).json();
      settleIntent(scope);
      showToast({ type: 'success', title: `Convergence: ${result.status}` });
      await loadSpecs();
      // loadSpecs re-renders the list, so re-find the card and restore
      // the report into the fresh DOM — otherwise the report the user
      // just asked for vanishes on refresh.
      const freshCard = specList.querySelector(`[data-spec-pipe="${CSS.escape(pid)}"]`);
      const freshReport = freshCard?.querySelector('[data-converge-report]');
      if (freshReport) {
        const last = result.rounds?.[result.rounds.length - 1];
        freshReport.textContent = `Status: ${result.status}\n${last?.report || ''}`;
      }
    } catch (err) {
      settleIntent(scope, err);
      if (reportEl) reportEl.textContent = '';
      showToast({ type: 'error', title: 'Convergence check failed', message: err?.message || String(err) });
    } finally {
      button.disabled = false;
    }
  });
  specCreateForm.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const projectId = specProjectSelect.value;
    if (!projectId) {
      showToast({ type: 'error', title: 'Choose a project first' });
      markInvalid(specProjectSelect);
      return;
    }
    const tasks = parseSpecTasks(bodyEl.querySelector('#specTasksInput').value);
    const badTask = tasks.find((t) => !t.title || t.files.length === 0);
    if (badTask) {
      showToast({ type: 'error', title: 'Each task needs a title and files: list (Title — files: a.py)' });
      markInvalid(bodyEl.querySelector('#specTasksInput'));
      return;
    }
    const release = guardSubmit(ev);
    if (!release) return;
    const body = {
      title: bodyEl.querySelector('#specTitleInput').value.trim(),
      problem: bodyEl.querySelector('#specProblemInput').value.trim(),
      principles: splitLines(bodyEl.querySelector('#specPrinciplesInput').value),
      goals: splitLines(bodyEl.querySelector('#specGoalsInput').value),
      constraints: splitLines(bodyEl.querySelector('#specConstraintsInput').value),
      plan: {
        research: bodyEl.querySelector('#specPlanResearch').value,
        data_model: bodyEl.querySelector('#specPlanModel').value,
        contracts: bodyEl.querySelector('#specPlanContracts').value,
        quickstart: bodyEl.querySelector('#specPlanQuickstart').value,
      },
      tasks,
    };
    const scope = `spec-create:${projectId}:${JSON.stringify(body)}`;
    try {
      const result = await (await apiPost(`/projects/${encodeURIComponent(projectId)}/specs`, { ...body, idempotency_key: intentKey(scope) })).json();
      settleIntent(scope);
      showToast({ type: 'success', title: result.deduplicated ? 'That spec already exists' : 'Spec created' });
      specCreateForm.reset();
      await loadSpecs();
    } catch (err) {
      settleIntent(scope, err);
      showToast({ type: 'error', title: 'Create spec failed', message: err?.message || String(err) });
    } finally { release(); }
  });
  bodyEl.querySelector('#specBugForm').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const pid = specBugPipe.value;
    if (!pid) { showToast({ type: 'error', title: 'Create a spec first — bugs live on a pipeline' }); markInvalid(specBugPipe); return; }
    const release = guardSubmit(ev);
    if (!release) return;
    const bugBody = {
      title: bodyEl.querySelector('#specBugTitle').value.trim(),
      symptoms: bodyEl.querySelector('#specBugSymptoms').value,
      reproduction: bodyEl.querySelector('#specBugRepro').value,
    };
    const scope = `spec-bug:${pid}:${JSON.stringify(bugBody)}`;
    try {
      await apiPost(`/engineering/${encodeURIComponent(pid)}/chain/bugs`, { ...bugBody, idempotency_key: intentKey(scope) });
      settleIntent(scope);
      showToast({ type: 'success', title: 'Bug recorded' });
      ev.target.reset();
      await loadBugs();
    } catch (err) {
      settleIntent(scope, err);
      showToast({ type: 'error', title: 'Record bug failed', message: err?.message || String(err) });
    } finally { release(); }
  });
  bodyEl.querySelector('#specBugFixForm').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const pid = specBugPipe.value;
    const bugId = specBugFixSelect.value;
    if (!pid || !bugId) {
      showToast({ type: 'error', title: 'Pick a pipeline and a bug first' });
      markInvalid(pid ? specBugFixSelect : specBugPipe);
      return;
    }
    const release = guardSubmit(ev);
    if (!release) return;
    const fixBody = {
      test_command: bodyEl.querySelector('#specBugFixCmd').value.trim(),
      note: bodyEl.querySelector('#specBugFixNote').value,
    };
    const scope = `spec-bug-fix:${pid}:${bugId}:${JSON.stringify(fixBody)}`;
    try {
      const res = await (await apiPost(`/engineering/${encodeURIComponent(pid)}/chain/bugs/${encodeURIComponent(bugId)}/fix`, { ...fixBody, idempotency_key: intentKey(scope) })).json();
      settleIntent(scope);
      showToast({ type: res.test_passed ? 'success' : 'error', title: `Fix attempt ${res.fix_round}: ${res.test_passed ? 'tests passed' : 'tests failed'}` });
      ev.target.reset();
      await loadBugs();
    } catch (err) {
      settleIntent(scope, err);
      showToast({ type: 'error', title: 'Record fix failed', message: err?.message || String(err) });
    } finally { release(); }
  });
  bodyEl.querySelector('#specBugVerifyForm').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const pid = specBugPipe.value;
    const bugId = specBugVerifySelect.value;
    if (!pid || !bugId) {
      showToast({ type: 'error', title: 'Pick a pipeline and a bug first' });
      markInvalid(pid ? specBugVerifySelect : specBugPipe);
      return;
    }
    const release = guardSubmit(ev);
    if (!release) return;
    const verifyBody = {
      verdict: bodyEl.querySelector('#specBugVerdict').value,
      evidence: bodyEl.querySelector('#specBugEvidence').value,
    };
    const scope = `spec-bug-verify:${pid}:${bugId}:${JSON.stringify(verifyBody)}`;
    try {
      await apiPost(`/engineering/${encodeURIComponent(pid)}/chain/bugs/${encodeURIComponent(bugId)}/verify`, { ...verifyBody, idempotency_key: intentKey(scope) });
      settleIntent(scope);
      showToast({ type: 'success', title: 'Verdict recorded' });
      ev.target.reset();
      await loadBugs();
    } catch (err) {
      settleIntent(scope, err);
      showToast({ type: 'error', title: 'Record verdict failed', message: err?.message || String(err) });
    } finally { release(); }
  });
  bodyEl.querySelector('#specIdeaForm').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const pid = specIdeaPipe.value;
    if (!pid) { showToast({ type: 'error', title: 'Create a spec first — ideas live on a pipeline' }); markInvalid(specIdeaPipe); return; }
    const release = guardSubmit(ev);
    if (!release) return;
    const ideaBody = {
      title: bodyEl.querySelector('#specIdeaTitle').value.trim(),
      problem: bodyEl.querySelector('#specIdeaProblem').value,
    };
    const scope = `spec-idea:${pid}:${JSON.stringify(ideaBody)}`;
    try {
      await apiPost(`/engineering/${encodeURIComponent(pid)}/chain/ideas`, { ...ideaBody, idempotency_key: intentKey(scope) });
      settleIntent(scope);
      showToast({ type: 'success', title: 'Idea recorded' });
      ev.target.reset();
      await loadIdeas();
    } catch (err) {
      settleIntent(scope, err);
      showToast({ type: 'error', title: 'Record idea failed', message: err?.message || String(err) });
    } finally { release(); }
  });
  bodyEl.querySelector('#specIdeaAdvanceForm').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const pid = specIdeaPipe.value;
    const ideaId = specIdeaSelect.value;
    if (!pid || !ideaId) {
      showToast({ type: 'error', title: 'Pick a pipeline and an idea first' });
      markInvalid(pid ? specIdeaSelect : specIdeaPipe);
      return;
    }
    const release = guardSubmit(ev);
    if (!release) return;
    const advanceBody = {
      stage: bodyEl.querySelector('#specIdeaStage').value,
      artifact: bodyEl.querySelector('#specIdeaArtifact').value,
      decision: bodyEl.querySelector('#specIdeaDecision').value || null,
      rationale: bodyEl.querySelector('#specIdeaRationale').value,
    };
    const scope = `spec-idea-advance:${pid}:${ideaId}:${JSON.stringify(advanceBody)}`;
    try {
      await apiPost(`/engineering/${encodeURIComponent(pid)}/chain/ideas/${encodeURIComponent(ideaId)}/advance`, { ...advanceBody, idempotency_key: intentKey(scope) });
      settleIntent(scope);
      showToast({ type: 'success', title: 'Idea advanced' });
      ev.target.reset();
      await loadIdeas();
    } catch (err) {
      settleIntent(scope, err);
      showToast({ type: 'error', title: 'Advance idea failed', message: err?.message || String(err) });
    } finally { release(); }
  });
  // ---------------------------------------------------------- P3-54: grill / diagnose / handoff
  // mattpocock/skills failure-mode fixes, adapted. Grill: one question
  // per round over the design tree, hard 10-round cap (D-P54-1);
  // finish writes GLOSSARY.md + ADR notes as versioned artifacts.
  // Diagnose: strict phase order, red reproduction first (D-P54-3).
  // Handoff: structured doc the next run resumes from.
  let grillSession = null;
  let diagnoseSession = null;
  const grillBox = bodyEl.querySelector('#grillBox');
  const grillQuestionEl = bodyEl.querySelector('#grillQuestion');
  const grillStatus = bodyEl.querySelector('#grillStatus');
  const diagnoseBox = bodyEl.querySelector('#diagnoseBox');
  const diagnoseStatus = bodyEl.querySelector('#diagnoseStatus');
  const diagnoseDetail = bodyEl.querySelector('#diagnoseDetail');
  const diagnosePassedLabel = bodyEl.querySelector('#diagnosePassedLabel');

  function renderGrill(state) {
    grillSession = state;
    const q = state.question;
    if (q) {
      grillQuestionEl.textContent = `Round ${q.round}/${q.max_rounds} — ${q.branch}: ${q.question}${q.clarification ? ' (clarification — be concrete, pick one of the options)' : ''}`;
    } else {
      grillQuestionEl.textContent = state.status === 'capped'
        ? `Grill capped at ${state.rounds_used}/${state.max_rounds} rounds. Open branches: ${state.open_branches.join(', ') || 'none'}.`
        : 'Grill complete — every branch resolved.';
    }
    grillStatus.textContent = `Status: ${state.status} · ${state.rounds_used}/${state.max_rounds} rounds · open: ${state.open_branches.join(', ') || 'none'}`;
  }
  function parseTermLines(text) {
    return splitLines(text).map((line) => {
      const idx = line.search(/[:\u2014-]/);
      if (idx === -1) return { term: line, definition: '' };
      return { term: line.slice(0, idx).trim(), definition: line.slice(idx + 1).trim() };
    }).filter((t) => t.term && t.definition);
  }
  bodyEl.querySelector('#grillForm').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const projectId = specProjectSelect.value;
    if (!projectId) { showToast({ type: 'error', title: 'Choose a project first' }); markInvalid(specProjectSelect); return; }
    const topic = bodyEl.querySelector('#grillTopicInput').value.trim();
    if (!topic) {
      showToast({ type: 'error', title: 'Give the grill a topic first.' });
      markInvalid(bodyEl.querySelector('#grillTopicInput'));
      return;
    }
    const release = guardSubmit(ev);
    if (!release) return;
    try {
      const scope = `grill-start:${projectId}:${topic}`;
      const state = await (await apiPost(`/projects/${encodeURIComponent(projectId)}/grill`,
        { topic, idempotency_key: intentKey(scope) })).json();
      settleIntent(scope);
      grillBox.hidden = false;
      renderGrill(state);
      bodyEl.querySelector('#grillAnswerInput').focus();
    } catch (err) {
      showToast({ type: 'error', title: 'Start grill failed', message: err?.message || String(err) });
    } finally { release(); }
  });
  bodyEl.querySelector('#grillAnswerForm').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    if (!grillSession) return;
    const projectId = specProjectSelect.value;
    const answer = bodyEl.querySelector('#grillAnswerInput').value.trim();
    if (!answer) {
      showToast({ type: 'error', title: 'Write your answer first.' });
      markInvalid(bodyEl.querySelector('#grillAnswerInput'));
      return;
    }
    const release = guardSubmit(ev);
    if (!release) return;
    try {
      const state = await (await apiPost(
        `/projects/${encodeURIComponent(projectId)}/grill/${encodeURIComponent(grillSession.id)}/answer`,
        {
          answer,
          terms: parseTermLines(bodyEl.querySelector('#grillTermsInput').value),
          decision: bodyEl.querySelector('#grillDecisionInput').value.trim() || null,
          follow_up: bodyEl.querySelector('#grillFollowUp').checked,
          expected_rounds: grillSession.rounds_used,
          idempotency_key: intentKey(
            `grill-answer:${grillSession.id}:${grillSession.rounds_used}:${answer}`),
        })).json();
      settleIntent(
        `grill-answer:${grillSession.id}:${grillSession.rounds_used}:${answer}`);
      renderGrill(state);
      ev.target.reset();
    } catch (err) {
      showToast({ type: 'error', title: 'Answer failed', message: err?.message || String(err) });
    } finally { release(); }
  });
  bodyEl.querySelector('#grillFinishButton').addEventListener('click', async (ev) => {
    if (!grillSession || ev.currentTarget.disabled) return;
    ev.currentTarget.disabled = true;
    const projectId = specProjectSelect.value;
    // P46-AUTO-AGENT: one intent per finish; a retry replays
    // instead of appending another glossary + ADR version pair.
    const scope = `grill-finish:${projectId}:${grillSession.id}`;
    try {
      const result = await (await apiPost(
        `/projects/${encodeURIComponent(projectId)}/grill/${encodeURIComponent(grillSession.id)}/finish`,
        { idempotency_key: intentKey(scope) })).json();
      settleIntent(scope);
      grillStatus.textContent = result.deduplicated
        ? `Grill was already finished by the earlier request — GLOSSARY.md v${result.glossary_version} + ADR notes v${result.adr_version}.`
        : `Grill finished (${result.status}) — GLOSSARY.md v${result.glossary_version} + ADR notes v${result.adr_version} saved as project artifacts. Open branches: ${result.open_branches.join(', ') || 'none'}.`;
      showToast({ type: 'success', title: 'Grill artifacts written' });
    } catch (err) {
      settleIntent(scope, err);
      showToast({ type: 'error', title: 'Finish grill failed', message: err?.message || String(err) });
    } finally { ev.currentTarget.disabled = false; }
  });

  const DIAGNOSE_PHASE_LABELS = {
    reproduce: 'This step went red (the failing output above proves it)',
    minimise: 'This is the smallest failing case',
    hypothesise: 'Hypothesis stated before touching code',
    instrument: 'Observation recorded',
    fix: 'Fix applied after the red reproduction',
    regression: 'Regression test passed',
  };
  function renderDiagnose(state) {
    diagnoseSession = state;
    if (state.status === 'complete') {
      diagnoseStatus.textContent = 'Diagnosis complete — red reproduction, fix, and passing regression all recorded.';
      diagnosePassedLabel.textContent = 'Done';
    } else {
      const phase = state.current_phase;
      diagnoseStatus.textContent = `Phase ${state.completed.length + 1}/${state.phases.length}: ${phase} — ${state.completed.join(', ') ? `done: ${state.completed.join(', ')}` : 'start by reproducing the bug'}.`;
      diagnosePassedLabel.textContent = DIAGNOSE_PHASE_LABELS[phase] || 'Step recorded';
    }
    diagnoseDetail.textContent = `Bug: ${state.bug} · red reproduced: ${state.red_reproduced ? 'yes' : 'not yet'}`;
  }
  bodyEl.querySelector('#diagnoseForm').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const projectId = specProjectSelect.value;
    if (!projectId) { showToast({ type: 'error', title: 'Choose a project first' }); markInvalid(specProjectSelect); return; }
    const bug = bodyEl.querySelector('#diagnoseBugInput').value.trim();
    if (!bug) {
      showToast({ type: 'error', title: 'Describe the bug first.' });
      markInvalid(bodyEl.querySelector('#diagnoseBugInput'));
      return;
    }
    const release = guardSubmit(ev);
    if (!release) return;
    try {
      const scope = `diagnose-start:${projectId}:${bug}`;
      const state = await (await apiPost(`/projects/${encodeURIComponent(projectId)}/diagnose`,
        { bug, idempotency_key: intentKey(scope) })).json();
      settleIntent(scope);
      diagnoseBox.hidden = false;
      renderDiagnose(state);
    } catch (err) {
      showToast({ type: 'error', title: 'Start diagnosing failed', message: err?.message || String(err) });
    } finally { release(); }
  });
  bodyEl.querySelector('#diagnoseAdvanceForm').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    if (!diagnoseSession || diagnoseSession.status === 'complete') return;
    const projectId = specProjectSelect.value;
    const phase = diagnoseSession.current_phase;
    const text = bodyEl.querySelector('#diagnoseEvidenceInput').value.trim();
    const checked = bodyEl.querySelector('#diagnosePassedInput').checked;
    if (!text) {
      showToast({ type: 'error', title: 'Write the evidence first.' });
      markInvalid(bodyEl.querySelector('#diagnoseEvidenceInput'));
      return;
    }
    const release = guardSubmit(ev);
    if (!release) return;
    const evidence = { note: text, output: text };
    if (phase === 'reproduce') evidence.reproduced = checked;
    if (phase === 'regression') evidence.passed = checked;
    try {
      const state = await (await apiPost(
        `/projects/${encodeURIComponent(projectId)}/diagnose/${encodeURIComponent(diagnoseSession.id)}/advance`,
        { phase, evidence, expected_phase: phase,
          idempotency_key: intentKey(
            `diagnose-advance:${diagnoseSession.id}:${phase}:${text}`),
        })).json();
      settleIntent(
        `diagnose-advance:${diagnoseSession.id}:${phase}:${text}`);
      renderDiagnose(state);
      ev.target.reset();
      bodyEl.querySelector('#diagnosePassedInput').checked = true;
      showToast({ type: 'success', title: `Phase recorded: ${phase}` });
    } catch (err) {
      showToast({ type: 'error', title: 'Advance failed', message: err?.message || String(err) });
    } finally { release(); }
  });
  bodyEl.querySelector('#handoffForm').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const projectId = specProjectSelect.value;
    if (!projectId) { showToast({ type: 'error', title: 'Choose a project first' }); markInvalid(specProjectSelect); return; }
    const release = guardSubmit(ev);
    if (!release) return;
    const handoffBody = {
      goal: bodyEl.querySelector('#handoffGoalInput').value.trim(),
      done: splitLines(bodyEl.querySelector('#handoffDoneInput').value),
      pending: splitLines(bodyEl.querySelector('#handoffPendingInput').value),
      decisions: splitLines(bodyEl.querySelector('#handoffDecisionsInput').value),
      next_step: bodyEl.querySelector('#handoffNextStepInput').value.trim(),
    };
    // P46-AUTO-AGENT: one intent per handoff write.
    const scope = `handoff:${projectId}:${JSON.stringify(handoffBody)}`;
    try {
      const result = await (await apiPost(`/projects/${encodeURIComponent(projectId)}/handoff`,
        { ...handoffBody, idempotency_key: intentKey(scope) })).json();
      settleIntent(scope);
      bodyEl.querySelector('#handoffStatus').textContent = result.deduplicated
        ? `Handoff was already written by the earlier request (v${result.version}).`
        : `Handoff written (v${result.version}). A fresh run can resume from it — pending: ${(result.parsed.pending || []).join('; ') || 'none'}.`;
      bodyEl.querySelector('#handoffPreview').textContent = result.markdown;
      showToast({ type: 'success', title: 'Handoff written' });
    } catch (err) {
      settleIntent(scope, err);
      showToast({ type: 'error', title: 'Write handoff failed', message: err?.message || String(err) });
    } finally { release(); }
  });

  (async () => {
    try {
      const data = await (await apiGet('/projects')).json();
      const projects = Array.isArray(data?.projects) ? data.projects : [];
      specProjectSelect.innerHTML = '<option value="">Choose a project…</option>' + projects.map((p) => `<option value="${escapeHtml(p.id)}">${escapeHtml(p.name || p.id)}</option>`).join('');
    } catch (err) {
      specProjectStatus.textContent = `Could not load projects: ${err?.message || String(err)}`;
    }
    // P3-51: consume a pending /spec prefill from chat (set before
    // the panel opened): select the chat's project and fill the
    // spec title. A project id that is not in the list is ignored
    // — the picker stays on "Choose a project…".
    if (pendingSpecPrefill) {
      const prefill = pendingSpecPrefill;
      pendingSpecPrefill = null;
      if (prefill.projectId && [...specProjectSelect.options].some((o) => o.value === prefill.projectId)) {
        specProjectSelect.value = prefill.projectId;
        await loadSpecs();
      }
      if (prefill.title) {
        bodyEl.querySelector('[data-spec-create]')?.setAttribute('open', '');
        bodyEl.querySelector('#specTitleInput').value = prefill.title;
      }
      bodyEl.querySelector('#specTitleInput')?.focus();
    }
  })();

  await load();
}
