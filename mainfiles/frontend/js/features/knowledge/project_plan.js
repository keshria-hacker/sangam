import { apiFetch, apiGet, apiPost, apiPut } from '../../shared/http.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { showToast } from '../../shared/toast.js';
import { popOverlayHistory, pushOverlayHistory } from '../../shared/focus_trap.js';

const STATE_LABELS = { todo: 'To do', in_progress: 'In progress', done: 'Done' };

// P46-AUTO-AGENT: one idempotency key per plan-item create
// intent, kept while the outcome is unknown and rotated after
// a definitive answer (edit/delete keep their revision CAS).
const intentKeys = new Map();
function intentKey(scope) {
  if (!intentKeys.has(scope)) {
    intentKeys.set(scope, globalThis.crypto?.randomUUID?.()
      || `k-${Date.now()}-${Math.random().toString(36).slice(2)}`);
  }
  return intentKeys.get(scope);
}
function settleIntentKey(scope, error) {
  if (!error || (error.status && error.status !== 409)) intentKeys.delete(scope);
}

export function createProjectPlan(section, onDraftChanged) {
  section.innerHTML = `
    <h3>Project plan</h3>
    <p class="settings-hint">Tasks and milestones for this project, with checkpoints — the plan itself, not the conversation about it.</p>
    <p data-progress></p>
    <p role="status"></p>
    <div class="project-plan-actions">
      <button type="button" class="btn-secondary" data-add-task aria-label="Add task to project plan">Add task</button>
      <button type="button" class="btn-secondary" data-add-milestone>Add milestone</button>
      <button type="button" class="btn-secondary" data-plan-retry hidden>Reload plan</button>
    </div>
    <p data-last-completed></p>
    <div class="project-plan-actions" data-next-step hidden></div>
    <form data-plan-editor hidden>
      <label>Title <input class="provider-key-input" required maxlength="120"></label>
      <label data-plan-state>Status <select class="provider-key-input">
        <option value="todo">To do</option><option value="in_progress">In progress</option><option value="done">Done</option>
      </select></label>
      <label data-milestone>Milestone <select class="provider-key-input"></select></label>
      <label>Checkpoint <textarea class="provider-key-input" maxlength="2000" rows="3"></textarea></label>
      <div class="project-plan-actions">
        <button type="submit" class="btn-primary">Save task</button>
        <button type="button" data-cancel class="btn-secondary">Cancel</button>
        <button type="button" data-delete class="btn-secondary" hidden>Delete item</button>
      </div>
    </form>
    <div class="project-plan-lists">
      <section aria-label="Milestones"><h4>Milestones</h4><ul></ul></section>
      <section aria-label="Tasks"><h4>Tasks</h4><ul></ul></section>
    </div>`;

  const part = (name) => section.querySelector(`[data-${name}]`);
  const form = part('plan-editor');
  const title = form.querySelector('input');
  const state = part('plan-state').querySelector('select');
  const milestone = part('milestone').querySelector('select');
  const checkpoint = form.querySelector('textarea');
  const submit = form.querySelector('[type=submit]');
  const status = section.querySelector('[role=status]');
  const tasksList = section.querySelector('[aria-label=Tasks] ul');
  const milestonesList = section.querySelector('[aria-label=Milestones] ul');
  const addTask = part('add-task');
  const addMilestone = part('add-milestone');
  const retry = part('plan-retry');
  let projectId = '';
  let projectSelection = 0;
  let items = [];
  let editing;
  let baseline;
  let busy = false;
  let loading = false;
  let pendingWrites = 0;

  function path(id = projectId) {
    return `/projects/${encodeURIComponent(id)}/plan`;
  }

  function values() {
    return {
      title: title.value,
      state: state.value,
      milestone_id: milestone.value || null,
      checkpoint: checkpoint.value,
    };
  }

  function hasDraft() {
    return Boolean(editing) && baseline !== JSON.stringify(values());
  }

  function closeEditor() {
    editing = undefined;
    form.hidden = true;
    popOverlayHistory(backClose);
    onDraftChanged();
  }

  // RX-E: phone Back is the editor's Cancel — it closes only this
  // form (asking about unsaved edits exactly as Cancel does)
  // instead of switching tab underneath and leaving the form open
  // unseen (measured 390px). A form already navigated away from
  // does not swallow Back: the press continues to the previous tab.
  const backClose = () => {
    if (form.hidden || !form.offsetParent) { history.back(); return; }
    void cancelEditor(backClose);
  };

  async function cancelEditor(closer) {
    if (busy || loading) { if (closer) pushOverlayHistory(closer); return; }
    if (hasDraft()) {
      const snapshot = JSON.stringify(values());
      const approvedDiscard = await showConfirmDialog({
        title: 'Discard unsaved plan edits?',
        message: 'Your unsaved plan edits will be permanently removed.',
        confirmLabel: 'Discard changes',
      });
      if (!approvedDiscard || JSON.stringify(values()) !== snapshot) {
        if (approvedDiscard) {
          showToast({ type: 'info', title: 'Your newer words were kept',
            message: 'The plan changed while you were deciding, so nothing was discarded.' });
        }
        if (closer && !form.hidden) pushOverlayHistory(closer);
        return;
      }
    }
    const kind = editing?.kind;
    const owned = form.contains(document.activeElement)
      || document.activeElement === document.body;
    closeEditor();
    if (owned) (kind === 'milestone' ? addMilestone : addTask).focus();
  }

  function writeValues(item) {
    title.value = item.title || '';
    state.value = item.state || 'todo';
    milestone.value = item.milestone_id || '';
    if (milestone.selectedIndex < 0) milestone.value = '';
    checkpoint.value = item.checkpoint || '';
  }

  function showEditor(item) {
    editing = item;
    const isTask = item.kind === 'task';
    part('milestone').hidden = !isTask;
    milestone.replaceChildren(new Option('No milestone', ''), ...items.filter(({ kind }) => kind === 'milestone')
      .map(({ id, title }) => new Option(title, id)));
    writeValues(item);
    const kind = isTask ? 'task' : 'milestone';
    submit.textContent = `Save ${kind}`;
    part('delete').hidden = !item.id;
    part('delete').textContent = `Delete ${kind}`;
    baseline = JSON.stringify(values());
    retry.hidden = true;
    form.hidden = false;
    pushOverlayHistory(backClose);
    onDraftChanged();
  }

  async function openEditor(item) {
    if (busy || loading) return;
    if (hasDraft()) {
      const approvedDiscard = await showConfirmDialog({
        title: 'Discard unsaved plan edits?',
        message: 'Your unsaved plan edits will be permanently removed.',
        confirmLabel: 'Discard changes',
      });
      if (!approvedDiscard) return;
    }
    showEditor(item);
    status.textContent = '';
    title.focus();
  }

  function renderRow(item, summary) {
    const row = document.createElement('li');
    const button = document.createElement('button');
    button.className = 'btn-secondary';
    button.type = 'button';
    button.textContent = item.title;
    button.setAttribute('aria-label', `Edit ${item.kind} ${item.title}`);
    button.addEventListener('click', () => openEditor(item));
    const details = document.createElement('span');
    details.textContent = summary;
    row.append(button, details);
    return row;
  }

  function renderPlan(plan) {
    items = plan.items;
    const tasks = items.filter(({ kind }) => kind === 'task');
    const milestones = items.filter(({ kind }) => kind === 'milestone');
    const names = new Map(milestones.map(({ id, title }) => [id, title]));
    const milestoneCounts = new Map();
    for (const task of tasks) {
      if (!task.milestone_id) continue;
      const count = milestoneCounts.get(task.milestone_id) || { total: 0, done: 0 };
      count.total += 1;
      if (task.state === 'done') count.done += 1;
      milestoneCounts.set(task.milestone_id, count);
    }
    tasksList.replaceChildren(...tasks.map((task) => renderRow(task,
      [STATE_LABELS[task.state], names.get(task.milestone_id)].filter(Boolean).join(' · '))));
    milestonesList.replaceChildren(...milestones.map((item) => {
      const count = milestoneCounts.get(item.id);
      return renderRow(item, [STATE_LABELS[item.state], count ? `${count.done} of ${count.total} tasks done` : '']
        .filter(Boolean).join(' · '));
    }));
    part('progress').textContent = `${plan.done} of ${tasks.length} tasks done`;
    part('last-completed').textContent = plan.last_completed ? `Last completed: ${plan.last_completed.title}` : '';
    const next = part('next-step');
    next.hidden = !plan.next_task;
    next.replaceChildren();
    if (plan.next_task) {
      const task = plan.next_task;
      const label = document.createElement('strong');
      label.textContent = `Next task: ${task.title}`;
      const resume = document.createElement('button');
      resume.type = 'button';
      resume.className = 'btn-secondary';
      resume.textContent = 'Resume task';
      resume.addEventListener('click', () => openEditor(task));
      next.append(label, resume);
    }
  }

  function isCurrent(selection) {
    return projectSelection === selection && section.isConnected;
  }

  function recoverEditor() {
    const current = editing;
    if (!current?.id) return '';
    const latest = items.find(({ id }) => id === current.id);
    const local = values();
    const previous = JSON.parse(baseline);
    const edits = Object.entries(local).filter(([key, value]) => value !== previous[key]);
    if (!latest && !edits.length) {
      closeEditor();
      return 'The item was removed from the saved plan.';
    }
    showEditor(latest || { kind: current.kind });
    const saved = values();
    const revised = latest ? { ...saved, ...Object.fromEntries(edits) } : local;
    writeValues(revised);
    onDraftChanged();
    if (!latest) return 'The saved item was removed. Review your edits before saving them as a new item.';
    if (revised.milestone_id && !milestone.value) {
      return 'The selected milestone was removed. Choose a milestone before saving, or leave it unassigned.';
    }
    if (edits.some(([key, value]) => previous[key] !== saved[key] && saved[key] !== value)) {
      return 'Some of your edited fields also changed in the saved plan. Review your edits before saving.';
    }
    return 'Loaded the latest plan and kept your edits.';
  }

  async function loadPlan(message = '', keepEdits = false) {
    const selection = projectSelection;
    loading = true;
    if (keepEdits) submit.disabled = part('delete').disabled = true;
    addTask.disabled = addMilestone.disabled = retry.disabled = true;
    status.textContent = 'Loading project plan…';
    try {
      const plan = await (await apiGet(path())).json();
      if (!isCurrent(selection)) return;
      renderPlan(plan);
      status.textContent = keepEdits && editing ? recoverEditor() || message : message;
      retry.hidden = true;
      addTask.disabled = addMilestone.disabled = false;
    } catch (error) {
      if (!isCurrent(selection)) return;
      status.textContent = error.message;
      retry.textContent = keepEdits ? 'Reload plan and keep edits' : 'Retry loading plan';
      retry.hidden = false;
    } finally {
      if (isCurrent(selection)) {
        loading = retry.disabled = false;
        if (keepEdits) submit.disabled = part('delete').disabled = false;
      }
    }
  }

  async function submitChange(remove = false) {
    if (!editing || busy || loading || !projectId) return;
    const item = editing;
    const selection = projectSelection;
    const target = item.id ? `${path()}/${encodeURIComponent(item.id)}` : path();
    const payload = { ...values(), kind: item.kind };
    const scope = !remove && !item.id
      ? `plan:${projectId}:${JSON.stringify(payload)}` : null;
    busy = true;
    pendingWrites += 1;
    section.setAttribute('data-workspace-pending-action', '');
    const controls = [...form.elements];
    for (const control of controls) control.disabled = true;
    try {
      if (remove) await apiFetch(`${target}?revision=${item.revision}`, { method: 'DELETE' });
      else if (item.id) await apiPut(target, { ...payload, revision: item.revision });
      else await apiPost(target, { ...payload, idempotency_key: intentKey(scope) });
      if (scope) settleIntentKey(scope);
      if (!isCurrent(selection)) return;
      closeEditor();
      await loadPlan(remove ? 'Deleted from the project plan.' : 'Project plan saved.');
      if (isCurrent(selection)) (item.kind === 'task' ? addTask : addMilestone).focus();
    } catch (error) {
      if (scope) settleIntentKey(scope, error);
      if (isCurrent(selection)) {
        status.textContent = error.message;
        if (error.status === 409 || (error.status === 404 && item.id)) {
          retry.textContent = 'Reload plan and keep edits';
          retry.hidden = false;
        }
      }
    } finally {
      pendingWrites -= 1;
      section.toggleAttribute('data-workspace-pending-action', pendingWrites > 0);
      if (isCurrent(selection)) {
        busy = false;
        for (const control of controls) control.disabled = false;
      }
    }
  }

  addTask.addEventListener('click', () => openEditor({ kind: 'task' }));
  addMilestone.addEventListener('click', () => openEditor({ kind: 'milestone' }));
  retry.addEventListener('click', async () => {
    if (busy || loading) return;
    const selection = projectSelection;
    await loadPlan('', Boolean(editing));
    if (isCurrent(selection) && [document.body, retry].includes(document.activeElement)) {
      (retry.hidden ? (editing ? title : addTask) : retry).focus();
    }
  });
  form.addEventListener('input', onDraftChanged);
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    submitChange();
  });
  part('cancel').addEventListener('click', () => void cancelEditor(null));
  part('delete').addEventListener('click', async () => {
    if (!editing?.id) return;
    const approvedDelete = await showConfirmDialog({
      title: `Delete this ${editing.kind}?`,
      message: `This ${editing.kind} will be permanently removed.`,
      confirmLabel: 'Delete',
    });
    if (approvedDelete) submitChange(true);
  });

  return {
    hasDraft,
    selectProject(id) {
      if (id === projectId) return;
      projectId = id;
      projectSelection += 1;
      busy = false;
      loading = false;
      for (const control of form.elements) control.disabled = false;
      closeEditor();
      renderPlan({ items: [], done: 0 });
      retry.hidden = true;
      if (id) loadPlan();
    },
  };
}
