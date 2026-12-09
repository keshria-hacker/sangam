/**
 * Automations — scheduled tasks + triggers (Sangam-native, Phase 5).
 *
 * Exports renderAutomations(bodyEl). Parent wires it as a tab renderer.
 *
 * Backend: POST /api/automations, GET /api/automations,
 *          PUT /api/automations/{id}, DELETE /api/automations/{id},
 *          POST /api/automations/{id}/run
 * Triggers: 'hourly' | 'daily' | 'weekly' | cron expression (5 fields).
 * Actions: 'agent' (config: {task, model}) | 'chat' (config: {message}).
 */
import { apiFetch } from '../../shared/http.js';
import { showToast } from '../../shared/toast.js';
import { escapeHtml, prefersReducedMotion, setWorkspaceDraftStatus } from '../../shared/utils.js';
import { showConfirmDialog } from '../../shared/confirm.js';

console.log('[Module] automations/ui.js loaded');

const automationMounts = new WeakMap();

async function getModels() {
  try {
    const data = await (await apiFetch('/models')).json();
    const entries = data.models || data;
    return Array.isArray(entries) ? entries : [];
  } catch {
    return [];
  }
}

function triggerLabel(trigger) {
  if (trigger === 'hourly') return 'Every hour';
  if (trigger === 'daily') return 'Every day';
  if (trigger === 'weekly') return 'Every week';
  return trigger; // cron expression
}

/** Humanize a next-run ISO timestamp relative to now. */
function humanizeNext(iso, enabled) {
  if (!enabled) return 'Paused';
  if (!iso) return 'Not scheduled';
  const t = new Date(iso).getTime();
  if (Number.isNaN(t)) return 'Not scheduled';
  const diff = t - Date.now();
  if (diff <= 0) return 'Due now';
  const mins = Math.floor(diff / 60000);
  if (mins < 1) return 'In less than a minute';
  if (mins < 60) return `in ${mins} minute${mins === 1 ? '' : 's'}`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `in ${hours} hour${hours === 1 ? '' : 's'}`;
  const days = Math.floor(hours / 24);
  if (days === 1) return 'tomorrow';
  if (days < 7) return `in ${days} days`;
  const weeks = Math.floor(days / 7);
  if (weeks < 5) return `in ${weeks} week${weeks === 1 ? '' : 's'}`;
  const months = Math.floor(days / 30);
  return `in ${months} month${months === 1 ? '' : 's'}`;
}

/** Humanize a last-run ISO timestamp. */
function humanizeLast(iso) {
  if (!iso) return 'Never ran';
  const t = new Date(iso).getTime();
  if (Number.isNaN(t)) return '—';
  const diff = Date.now() - t;
  if (diff < 0) return 'just now';
  const mins = Math.floor(diff / 60000);
  if (mins < 1) return 'just now';
  if (mins < 60) return `${mins} minute${mins === 1 ? '' : 's'} ago`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours} hour${hours === 1 ? '' : 's'} ago`;
  const days = Math.floor(hours / 24);
  if (days === 1) return 'yesterday';
  if (days < 30) return `${days} days ago`;
  const months = Math.floor(days / 30);
  return `${months} month${months === 1 ? '' : 's'} ago`;
}

export async function renderAutomations(bodyEl) {
  automationMounts.set(bodyEl, { listRevision: 0, running: new Set() });
  bodyEl.innerHTML = `
    <div class="agent-hub automations">
      <div class="hub-header">
        <h3><i class="fa-solid fa-clock"></i> Automations</h3>
        <button class="btn-primary btn-sm" id="autoNew"><i class="fa-solid fa-plus"></i> New automation</button>
      </div>
      <div id="autoFormWrap"></div>
      <div class="hub-grid" id="autoList"><p class="settings-hint">Loading…</p></div>
      <div id="autoDeliveries"></div>
    </div>`;

  bodyEl.querySelector('#autoNew')?.addEventListener('click', () => openForm(bodyEl, null));
  await loadAutomations(bodyEl);
}

async function loadAutomations(bodyEl) {
  const wrap = bodyEl.querySelector('#autoList');
  const mount = automationMounts.get(bodyEl);
  const revision = ++mount.listRevision;
  const ownsList = () => wrap.isConnected && automationMounts.get(bodyEl) === mount
    && mount.listRevision === revision;
  try {
    const data = await (await apiFetch('/automations')).json();
    if (!ownsList()) return;
    const autos = data.automations || [];
    if (!autos.length) {
      wrap.innerHTML = '<p class="settings-hint">No automations yet. Create one to run tasks on a schedule.</p>';
      return;
    }
    wrap.innerHTML = autos.map((a) => {
      const isCron = !['hourly', 'daily', 'weekly'].includes(a.trigger);
      const icon = a.action === 'agent' ? 'fa-robot' : a.action === 'briefing' ? 'fa-newspaper' : 'fa-comment';
      return `
      <div class="hub-card${a.enabled ? '' : ' auto-disabled'}" data-id="${escapeHtml(a.id)}">
        <div class="hub-card-head">
          <i class="fa-solid ${icon}"></i>
          <strong>${escapeHtml(a.name)}</strong>
          <label class="switch auto-toggle" title="${a.enabled ? 'Disable' : 'Enable'}">
            <input type="checkbox" data-act="toggle"${a.enabled ? ' checked' : ''} aria-label="Enable automation">
            <span class="switch-track"><span class="switch-thumb"></span></span>
          </label>
        </div>
        <div class="hub-tools">
          <span class="auto-badge" title="${escapeHtml(triggerLabel(a.trigger))}"><i class="fa-solid fa-clock"></i> ${escapeHtml(isCron ? a.trigger : triggerLabel(a.trigger))}</span>
          <span class="auto-badge"><i class="fa-solid ${icon}"></i> ${escapeHtml(a.action)}</span>
        </div>
        <div class="auto-runs">
          <span title="Last run"><i class="fa-solid fa-history"></i> ${escapeHtml(humanizeLast(a.last_run))}</span>
          <span title="Next run"><i class="fa-solid fa-calendar-clock"></i> ${escapeHtml(humanizeNext(a.next_run, a.enabled))}</span>
        </div>
        <div class="hub-actions">
          <button class="btn-primary btn-sm" data-act="run"${mount.running.has(a.id) ? ' disabled' : ''}><i class="fa-solid fa-play"></i> Run now</button>
          ${a.action === 'briefing' ? '<button class="btn-secondary btn-sm" data-act="briefings"><i class="fa-solid fa-newspaper"></i> Deliveries</button>' : ''}
          <button class="btn-secondary btn-sm" data-act="edit"><i class="fa-solid fa-pen"></i> Edit</button>
          <button class="btn-secondary btn-sm hub-danger" data-act="del" aria-label="Delete"><i class="fa-solid fa-trash"></i></button>
        </div>
      </div>`;
    }).join('');

    wrap.querySelectorAll('.hub-card').forEach((card) => {
      const id = card.dataset.id;
      const auto = autos.find((x) => x.id === id);
      card.querySelector('[data-act="run"]')?.addEventListener('click', async (e) => {
        if (mount.running.has(id)) return;
        mount.running.add(id);
        bodyEl.setAttribute('data-workspace-pending-action', '');
        const btn = e.currentTarget;
        btn.disabled = true;
        try {
          const result = await (await apiFetch(`/automations/${encodeURIComponent(id)}/run`, { method: 'POST' })).json();
          if (!result.ok) throw new Error(result.error || 'The server could not run this automation.');
          if (bodyEl.isConnected) {
            showToast({ type: 'success', title: result.note ? 'Automation submitted' : 'Automation completed', message: result.note });
            await loadAutomations(bodyEl);
          }
        } catch (err) {
          if (bodyEl.isConnected) showToast({ type: 'error', title: 'Run failed', message: err?.message });
        } finally {
          mount.running.delete(id);
          if (automationMounts.get(bodyEl) === mount) {
            bodyEl.toggleAttribute('data-workspace-pending-action', mount.running.size > 0);
            const current = bodyEl.querySelector(`[data-id="${CSS.escape(id)}"] [data-act="run"]`);
            if (current) current.disabled = false;
          }
        }
      });
      card.querySelector('[data-act="toggle"]')?.addEventListener('change', async (event) => {
        const toggle = event.currentTarget;
        const enabled = toggle.checked;
        toggle.disabled = true;
        try {
          const path = `/automations/${encodeURIComponent(id)}`;
          const { name, trigger, action, config } = await (await apiFetch(path)).json();
          if (!config || typeof config !== 'object' || Array.isArray(config)) {
            throw new Error('The automation’s settings are unavailable.');
          }
          await apiFetch(path, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name, trigger, action, config, enabled }),
          });
          showToast({ type: 'success', title: enabled ? 'Automation enabled' : 'Automation paused' });
          await loadAutomations(bodyEl);
        } catch (err) {
          showToast({ type: 'error', title: 'Toggle failed', message: err?.message });
          toggle.checked = !enabled;
          toggle.disabled = false;
        }
      });
      card.querySelector('[data-act="edit"]')?.addEventListener('click', () => {
        openForm(bodyEl, auto);
      });
      card.querySelector('[data-act="del"]')?.addEventListener('click', async () => {
        const approvedDelete = await showConfirmDialog({
          title: `Delete automation "${card.querySelector('strong').textContent}"?`,
          message: 'This automation will be permanently removed.',
          confirmLabel: 'Delete',
        });
        if (!approvedDelete) return;
        try {
          await apiFetch(`/automations/${id}`, { method: 'DELETE' });
          showToast({ type: 'success', title: 'Automation deleted' });
          await loadAutomations(bodyEl);
        } catch (err) {
          showToast({ type: 'error', title: 'Delete failed', message: err?.message });
        }
      });
      card.querySelector('[data-act="briefings"]')?.addEventListener('click', () => {
        void renderBriefings(bodyEl, auto);
      });
    });
  } catch (e) {
    if (!ownsList()) return;
    wrap.innerHTML = `<p class="settings-hint">Could not load automations: ${escapeHtml(e?.message || e)}</p>`;
  }
}

// SG-0724: list a briefing automation's delivered briefings; each
// delivery links to the chat the digest was delivered into.
async function renderBriefings(bodyEl, auto) {
  const mount = bodyEl.querySelector('#autoDeliveries');
  if (!mount) return;
  mount.innerHTML = `<div class="lib-section"><h4>Briefing deliveries — ${escapeHtml(auto.name)}</h4><p class="settings-hint">Loading…</p></div>`;
  try {
    const { briefings } = await (await apiFetch(`/automations/${encodeURIComponent(auto.id)}/briefings`)).json();
    if (!briefings.length) {
      mount.innerHTML = `<div class="lib-section"><h4>Briefing deliveries — ${escapeHtml(auto.name)}</h4><p class="settings-hint">No briefings delivered yet. Use Run now to deliver one.</p></div>`;
      return;
    }
    mount.innerHTML = `<div class="lib-section"><h4>Briefing deliveries — ${escapeHtml(auto.name)}</h4>
      <div class="lib-grid">${briefings.map((b) => `
        <div class="lib-card">
          <div class="lib-card-head"><strong>${escapeHtml(b.title)}</strong></div>
          <pre class="lib-template-body">${escapeHtml((b.content || '').slice(0, 200))}${(b.content || '').length > 200 ? '…' : ''}</pre>
          <div class="lib-card-meta settings-hint">${escapeHtml(humanizeLast(b.created_at))}</div>
          <div class="lib-card-foot">
            ${b.chat_id ? `<button class="btn-secondary btn-sm" data-open-chat="${escapeHtml(b.chat_id)}"><i class="fa-regular fa-comment"></i> Open briefing chat</button>` : ''}
          </div>
        </div>`).join('')}</div></div>`;
    mount.querySelectorAll('[data-open-chat]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        try {
          const { openChat } = await import('../sidebar/sidebar.js');
          await openChat(btn.dataset.openChat);
        } catch {
          showToast({ type: 'error', title: 'Could not open the briefing chat' });
        }
      });
    });
  } catch (err) {
    mount.innerHTML = `<div class="lib-section"><h4>Briefing deliveries — ${escapeHtml(auto.name)}</h4><p class="settings-hint">Could not load deliveries: ${escapeHtml(err?.message || err)}</p></div>`;
  }
}

async function openForm(bodyEl, auto) {
  const wrap = bodyEl.querySelector('#autoFormWrap');
  if (wrap.querySelector('[aria-busy="true"]')) return;
  const previous = wrap.querySelector('form');
  if (previous?.dataset.workspaceDraft === 'true') {
    const approvedDiscard = await showConfirmDialog({
      title: 'Discard unsaved automation changes?',
      message: 'Your unsaved automation changes will be permanently removed.',
      confirmLabel: 'Discard changes',
    });
    if (!approvedDiscard) return;
  }
  if (previous) setWorkspaceDraftStatus(previous, false);
  const isEdit = !!auto;
  const cfg = auto?.config || {};
  const trigger = auto?.trigger || 'daily';
  const isCron = !['hourly', 'daily', 'weekly'].includes(trigger);
  const action = auto?.action || 'agent';

  wrap.innerHTML = `
    <form class="hub-form" id="autoForm">
      <h4>${isEdit ? 'Edit automation' : 'New automation'}</h4>
      <label>Name<input type="text" name="name" required maxlength="200" value="${escapeHtml(auto?.name || '')}" class="provider-key-input" placeholder="e.g. Morning brief"></label>
      <label>Trigger
        <select name="trigger" id="autoTrigger" class="provider-key-input">
          <option value="hourly"${trigger === 'hourly' ? ' selected' : ''}>Hourly</option>
          <option value="daily"${trigger === 'daily' ? ' selected' : ''}>Daily</option>
          <option value="weekly"${trigger === 'weekly' ? ' selected' : ''}>Weekly</option>
          <option value="custom"${isCron ? ' selected' : ''}>Custom (cron)</option>
        </select>
      </label>
      <label id="autoCronWrap" class="${isCron ? '' : 'hidden'}">Cron expression
        <input type="text" name="cron" value="${escapeHtml(isCron ? trigger : '')}" class="provider-key-input" placeholder="0 9 * * *" aria-label="Cron expression">
        <small class="settings-hint">5 fields: minute hour day-of-month month day-of-week, e.g. <code>0 9 * * *</code> = every day at 09:00</small>
      </label>
      <label>Action
        <select name="action" id="autoAction" class="provider-key-input">
          <option value="agent"${action === 'agent' ? ' selected' : ''}>Agent (run a task)</option>
          <option value="chat"${action === 'chat' ? ' selected' : ''}>Chat (send a message)</option>
          <option value="briefing"${action === 'briefing' ? ' selected' : ''}>Briefing (scheduled summary)</option>
        </select>
      </label>
      <div id="autoAgentFields" class="${action === 'agent' ? '' : 'hidden'}">
        <label>Task<textarea name="task" rows="4" class="provider-key-input" placeholder="What should the agent do?">${escapeHtml(cfg.task || '')}</textarea></label>
        <label>Model<select name="model" class="provider-key-input">
          <option value="">Default model</option>
          ${cfg.model ? `<option value="${escapeHtml(cfg.model)}" selected>${escapeHtml(cfg.model)}</option>` : ''}
        </select></label>
      </div>
      <div id="autoChatFields" class="${action === 'chat' ? '' : 'hidden'}">
        <label>Message<textarea name="message" rows="4" class="provider-key-input" placeholder="The message to send…">${escapeHtml(cfg.message || '')}</textarea></label>
      </div>
      <div id="autoBriefingFields" class="${action === 'briefing' ? '' : 'hidden'}">
        <fieldset class="hub-tools-field"><legend>Include in the briefing</legend>
          ${['tasks', 'workflows', 'files', 'chats'].map((section) => `
            <label class="popover-check"><input type="checkbox" name="briefing_include" value="${section}"${(cfg.include || ['tasks', 'workflows', 'files', 'chats']).includes(section) ? ' checked' : ''}> <span>${section === 'tasks' ? 'Open tasks' : section === 'workflows' ? 'Workflow runs needing attention' : section === 'files' ? 'New files' : 'New chats'}</span></label>`).join('')}
        </fieldset>
        <small class="settings-hint">Delivered as a chat message and saved under Deliveries. A digest of monitored updates — no model-written summary.</small>
      </div>
      <label class="popover-check"><input type="checkbox" name="enabled"${auto?.enabled ?? true ? ' checked' : ''}> <span><strong>Enabled</strong><small>Run on schedule</small></span></label>
      <div class="hub-form-actions">
        <button type="submit" class="btn-primary btn-sm">${isEdit ? 'Save' : 'Create'}</button>
        <button type="button" class="btn-secondary btn-sm" id="autoFormCancel">Cancel</button>
      </div>
    </form>`;

  const form = wrap.querySelector('#autoForm');
  const triggerSel = wrap.querySelector('#autoTrigger');
  const cronWrap = wrap.querySelector('#autoCronWrap');
  const actionSel = wrap.querySelector('#autoAction');
  const agentFields = wrap.querySelector('#autoAgentFields');
  const chatFields = wrap.querySelector('#autoChatFields');
  const briefingFields = wrap.querySelector('#autoBriefingFields');
  const name = form.elements.namedItem('name');
  const model = form.elements.namedItem('model');
  const submit = form.querySelector('[type="submit"]');
  let automationId = auto?.id;
  let savedAction = auto?.action;
  let savedConfig = cfg;

  const fingerprint = () => JSON.stringify([...new FormData(form)]);
  let baseline = fingerprint();
  let saving = false;
  const syncDraft = () => setWorkspaceDraftStatus(form, saving || fingerprint() !== baseline);
  const closeForm = () => {
    const ownedFocus = form.contains(document.activeElement)
      || (document.activeElement === document.body && form.getClientRects().length > 0);
    setWorkspaceDraftStatus(form, false);
    wrap.replaceChildren();
    if (ownedFocus) bodyEl.querySelector('#autoNew').focus();
  };
  form.addEventListener('input', syncDraft);
  form.addEventListener('change', syncDraft);
  syncDraft();
  void getModels().then((models) => {
    if (!form.isConnected) return;
    const selected = model.value;
    const choices = models.filter((item) => typeof item?.id === 'string' && item.id);
    model.replaceChildren(new Option('Default model', ''), ...choices.map((item) => new Option(item.name || item.id, item.id)));
    if (selected && !choices.some((item) => item.id === selected)) model.add(new Option(selected, selected));
    model.value = selected;
  });

  triggerSel?.addEventListener('change', () => {
    cronWrap.classList.toggle('hidden', triggerSel.value !== 'custom');
  });
  actionSel?.addEventListener('change', () => {
    agentFields.classList.toggle('hidden', actionSel.value !== 'agent');
    chatFields.classList.toggle('hidden', actionSel.value !== 'chat');
    briefingFields.classList.toggle('hidden', actionSel.value !== 'briefing');
  });
  const cancel = wrap.querySelector('#autoFormCancel');
  cancel.addEventListener('click', async () => {
    if (saving) return;
    if (fingerprint() === baseline) { closeForm(); return; }
    const approvedDiscard = await showConfirmDialog({
      title: 'Discard unsaved automation changes?',
      message: 'Your unsaved automation changes will be permanently removed.',
      confirmLabel: 'Discard changes',
    });
    if (approvedDiscard) closeForm();
  });

  form?.addEventListener('submit', async (e) => {
    e.preventDefault();
    if (saving) return;
    const fd = new FormData(form);
    const triggerChoice = fd.get('trigger');
    let triggerVal = triggerChoice;
    if (triggerChoice === 'custom') {
      triggerVal = (fd.get('cron') || '').trim();
      if (!triggerVal) {
        showToast({ type: 'error', title: 'Cron expression required' });
        return;
      }
    }
    const actionVal = fd.get('action');
    const config = savedAction === actionVal ? { ...savedConfig } : {};
    if (actionVal === 'agent') {
      const task = (fd.get('task') || '').trim();
      if (!task) {
        showToast({ type: 'error', title: 'Task required for agent action' });
        return;
      }
      config.task = task;
      config.model = fd.get('model') || null;
    } else if (actionVal === 'briefing') {
      const include = fd.getAll('briefing_include');
      if (!include.length) {
        showToast({ type: 'error', title: 'Choose at least one briefing section' });
        return;
      }
      config.include = include;
    } else {
      const message = (fd.get('message') || '').trim();
      if (!message) {
        showToast({ type: 'error', title: 'Message required for chat action' });
        return;
      }
      config.message = message;
    }
    const payload = {
      name: fd.get('name'),
      trigger: triggerVal,
      action: actionVal,
      config,
      enabled: !!fd.get('enabled'),
    };
    const submitted = fingerprint();
    const updating = Boolean(automationId);
    saving = true;
    form.setAttribute('aria-busy', 'true');
    form.setAttribute('data-workspace-pending-action', '');
    submit.disabled = cancel.disabled = true;
    syncDraft();
    try {
      const path = updating ? `/automations/${encodeURIComponent(automationId)}` : '/automations';
      const response = await apiFetch(path, {
        method: updating ? 'PUT' : 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      if (!updating) automationId = (await response.json()).id;
      if (!form.isConnected) return;
      savedAction = actionVal;
      savedConfig = config;
      baseline = submitted;
      showToast({ type: 'success', title: updating ? 'Automation updated' : 'Automation created' });
      await loadAutomations(bodyEl);
      if (!form.isConnected) return;
      if (fingerprint() === submitted) {
        closeForm();
      } else {
        form.querySelector('h4').textContent = 'Edit automation';
        submit.textContent = 'Save';
      }
    } catch (err) {
      if (form.isConnected) showToast({ type: 'error', title: 'Save failed', message: err?.message });
    } finally {
      if (form.isConnected) {
        saving = false;
        form.setAttribute('aria-busy', 'false');
        form.removeAttribute('data-workspace-pending-action');
        submit.disabled = cancel.disabled = false;
        syncDraft();
      }
    }
  });
  wrap.scrollIntoView({ behavior: prefersReducedMotion() ? 'auto' : 'smooth', block: 'nearest' });
  name.focus({ preventScroll: true });
}
