/**
 * Night work — P49-NIGHT surface (REQ-I): suggestions mined from
 * his own unfinished work, tonight's queue inside explicit caps,
 * and the morning report, readable in the app on desktop+mobile.
 *
 * Honesty rules carried from P48: a suggestion queues nothing and
 * spends nothing — he confirms each one and types its budget cap
 * himself (the cap box starts empty on purpose). Caps are shown
 * and editable here; cancel only ever cancels a still-queued
 * task; empty states say so plainly; a failed refresh keeps what
 * is shown and labels it possibly out of date.
 */
import { apiFetch, apiPost, apiPut } from '../../shared/http.js';
import { showToast } from '../../shared/toast.js';

const STATUS_PLAIN = {
  queued: 'Queued for tonight',
  running: 'Running now',
  done: 'Done',
  failed: 'Did not finish',
  needs_you: 'Needs you',
  cancelled: 'Cancelled',
  interrupted: 'Interrupted',
};
const KIND_PLAIN = {
  agent: 'Agent task', briefing: 'Briefing', backup: 'Backup',
  chat: 'Chat message',
};

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

function money(value) {
  const amount = Number(value);
  return Number.isFinite(amount) ? `$${amount.toFixed(2)}` : '—';
}

function whenPlain(iso) {
  if (!iso) return '';
  const date = new Date(iso.endsWith('Z') || iso.includes('+') ? iso : `${iso}Z`);
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleString();
}

function sectionError(wrap, what, error, retry) {
  const shown = wrap.dataset.loaded === '1';
  const banner = el('p', 'settings-hint',
    shown
      ? `Could not refresh ${what}: ${error.message} What is below may be out of date. `
      : `Could not load ${what}: ${error.message} `);
  banner.setAttribute('role', 'alert');
  const button = el('button', 'btn-secondary btn-sm', 'Try again');
  button.type = 'button';
  button.addEventListener('click', retry);
  banner.append(button);
  if (shown) {
    wrap.querySelector('[data-night-stale]')?.remove();
    banner.setAttribute('data-night-stale', '');
    wrap.prepend(banner);
  } else {
    wrap.replaceChildren(banner);
  }
}

export async function renderNightWork(bodyEl) {
  bodyEl.innerHTML = `
    <div class="agent-hub night-work">
      <div class="hub-header">
        <h3><i class="fa-solid fa-moon" aria-hidden="true"></i> Night work</h3>
        <p class="settings-hint">Inside the spending limits you set, Sangam suggests ideas from your own unfinished work — a suggestion queues nothing and spends nothing until you confirm it and type its limit yourself. Nothing is published, sent or turned on at night; a step that needs you waits for your approval in the morning report.</p>
        <p class="settings-hint" data-night-scheduler role="status"></p>
      </div>
      <div class="lib-section">
        <h4>Your limits</h4>
        <div data-night-caps><p class="settings-hint" role="status">Loading your limits…</p></div>
      </div>
      <div class="lib-section">
        <h4>Suggested for tonight</h4>
        <p class="settings-hint">From your open tasks, goals, notes and your own chat marker lines (TODO / Idea / Next / unchecked boxes), last 21 days. Mined on this machine, no model call.</p>
        <div data-night-suggestions><p class="settings-hint" role="status">Looking through your unfinished work…</p></div>
      </div>
      <div class="lib-section">
        <h4>Queue your own task</h4>
        <div data-night-own></div>
      </div>
      <div class="lib-section">
        <h4>Tonight's queue</h4>
        <div data-night-queue><p class="settings-hint" role="status">Loading the queue…</p></div>
      </div>
      <div class="lib-section">
        <h4>Morning report</h4>
        <div data-night-report><p class="settings-hint" role="status">Loading the morning report…</p></div>
      </div>
    </div>`;

  const capsWrap = bodyEl.querySelector('[data-night-caps]');
  const suggWrap = bodyEl.querySelector('[data-night-suggestions]');
  const ownWrap = bodyEl.querySelector('[data-night-own]');
  const queueWrap = bodyEl.querySelector('[data-night-queue]');
  const reportWrap = bodyEl.querySelector('[data-night-report]');
  const schedulerLine = bodyEl.querySelector('[data-night-scheduler]');
  let caps = null;

  function noteScheduler(enabled) {
    schedulerLine.textContent = enabled
      ? 'Scheduled runs are on, so queued tasks start at their time while Sangam is open.'
      : 'Scheduled runs are off, so queued tasks only run when you press “Run due tasks now” while Sangam is open. Turn scheduled runs on at the top of the Automations page to let them start by themselves.';
  }

  async function queueTask({ title, task, capInput, button, dedupeKey }) {
    const cap = Number(capInput.value);
    if (!Number.isFinite(cap) || cap <= 0) {
      capInput.setAttribute('aria-invalid', 'true');
      capInput.focus();
      showToast({ type: 'warning', title: 'Type a budget cap first',
        message: 'Sangam never queues a night agent task without a cap you chose. Nothing was queued.' });
      return false;
    }
    capInput.removeAttribute('aria-invalid');
    if (button.disabled) return false;
    button.disabled = true;
    try {
      const data = await apiPost('/night/queue', {
        kind: 'agent', title, task, budget_usd_cap: cap,
        dedupe_key: dedupeKey || '',
      });
      showToast({ type: 'success', title: 'Queued for tonight',
        message: data.note || `Inside your limits (limit ${money(cap)}).` });
      await Promise.all([loadQueue(), loadSuggestions()]);
      return true;
    } catch (error) {
      showToast({ type: 'error', title: 'Could not queue that task',
        message: error.message });
      return false;
    } finally {
      button.disabled = false;
    }
  }

  function capField(labelText) {
    const label = el('label', 'settings-hint', `${labelText} `);
    const input = el('input', 'provider-key-input');
    input.type = 'number';
    input.min = '0.01';
    input.step = '0.01';
    input.inputMode = 'decimal';
    input.placeholder = caps
      ? `up to ${money(caps.max_budget_usd_per_item)}`
      : 'e.g. 0.50';
    input.setAttribute('aria-label', labelText);
    label.append(input);
    return { label, input };
  }

  async function loadCaps() {
    try {
      const data = await (await apiFetch('/night/settings')).json();
      caps = data.settings || {};
      noteScheduler(Boolean(data.scheduler_enabled));
      capsWrap.dataset.loaded = '1';
      const form = el('form', 'hub-form');
      const enabledLabel = el('label', 'settings-hint');
      const enabled = el('input');
      enabled.type = 'checkbox';
      enabled.checked = caps.enabled !== false;
      enabledLabel.append(enabled, document.createTextNode(' Night work on'));
      form.append(enabledLabel);
      const fields = {};
      for (const [key, labelText, step] of [
        ['max_items_per_night', 'Most tasks in one night', '1'],
        ['max_budget_usd_per_item', 'Most one task may spend ($)', '0.01'],
        ['max_budget_usd_per_night', 'Most one night may spend ($)', '0.01'],
      ]) {
        const label = el('label', 'settings-hint', `${labelText} `);
        const input = el('input', 'provider-key-input');
        input.type = 'number';
        input.min = '0';
        input.step = step;
        input.value = caps[key] ?? '';
        input.setAttribute('aria-label', labelText);
        label.append(input);
        fields[key] = input;
        form.append(label);
      }
      const save = el('button', 'btn-primary btn-sm', 'Save limits');
      save.type = 'submit';
      form.append(save);
      form.append(el('p', 'settings-hint',
        'Limits are ceilings checked before any model call, never after. Lowering a limit parks work that no longer fits as “needs you” instead of spending.'));
      form.addEventListener('submit', async (event) => {
        event.preventDefault();
        if (save.disabled) return;
        save.disabled = true;
        try {
          const saved = await apiPut('/night/settings', { settings: {
            enabled: enabled.checked,
            max_items_per_night: Number(fields.max_items_per_night.value),
            max_budget_usd_per_item: Number(fields.max_budget_usd_per_item.value),
            max_budget_usd_per_night: Number(fields.max_budget_usd_per_night.value),
          } });
          caps = saved.settings;
          showToast({ type: 'success', title: 'Limits saved',
            message: 'Night work stays inside these limits.' });
          await loadSuggestions();
        } catch (error) {
          showToast({ type: 'error', title: 'Limits not saved',
            message: error.message });
        } finally {
          save.disabled = false;
        }
      });
      capsWrap.replaceChildren(form);
    } catch (error) {
      sectionError(capsWrap, 'your limits', error, () => void loadCaps());
    }
  }

  async function loadSuggestions() {
    try {
      const data = await (await apiFetch('/night/suggestions')).json();
      noteScheduler(Boolean(data.scheduler_enabled));
      if (data.caps) caps = { ...caps, ...data.caps };
      suggWrap.dataset.loaded = '1';
      const rows = Array.isArray(data.suggestions)
        ? data.suggestions.filter((s) => s && s.title) : [];
      if (!rows.length) {
        suggWrap.replaceChildren(el('p', 'settings-hint',
          'No suggestions right now — no open tasks, goals or unfinished marker lines were found in the last 21 days. Queue your own task below, or mark something TODO / Idea / Next in a note and it will show here.'));
        return;
      }
      const grid = el('div', 'hub-grid');
      for (const suggestion of rows) {
        const card = el('div', 'hub-card');
        const head = el('div', 'hub-card-head');
        head.append(el('strong', '', suggestion.title));
        card.append(head);
        const reasons = Array.isArray(suggestion.reasons)
          ? suggestion.reasons : [];
        card.append(el('p', '', `Why: ${reasons.join('; ') || 'unfinished work of yours'}.`));
        if (suggestion.snippet && suggestion.snippet !== suggestion.title) {
          card.append(el('p', 'settings-hint', `“${suggestion.snippet}”`));
        }
        const { label, input } = capField('Budget cap for this task ($)');
        const actions = el('div', 'hub-actions');
        const queue = el('button', 'btn-primary btn-sm', 'Queue for tonight');
        queue.type = 'button';
        queue.setAttribute('aria-label',
          `Queue “${suggestion.title}” for tonight with the cap you typed`);
        queue.addEventListener('click', () => void queueTask({
          title: suggestion.title, task: suggestion.task || suggestion.title,
          capInput: input, button: queue,
          dedupeKey: `suggestion:${suggestion.id || suggestion.title}`,
        }));
        const hide = el('button', 'btn-secondary btn-sm', 'Not tonight');
        hide.type = 'button';
        hide.setAttribute('aria-label',
          `Hide the suggestion “${suggestion.title}” for this visit`);
        hide.addEventListener('click', () => {
          card.remove();
          if (!grid.children.length) {
            suggWrap.replaceChildren(el('p', 'settings-hint',
              'All suggestions hidden for this visit. Nothing was queued. Reload to see them again.'));
          }
        });
        actions.append(queue, hide);
        card.append(label, actions);
        grid.append(card);
      }
      suggWrap.replaceChildren(grid,
        el('p', 'settings-hint', data.note || ''));
    } catch (error) {
      sectionError(suggWrap, 'suggestions', error,
        () => void loadSuggestions());
    }
  }

  function renderOwnForm() {
    const form = el('form', 'hub-form');
    const titleLabel = el('label', 'settings-hint', 'Title ');
    const title = el('input', 'provider-key-input');
    title.maxLength = 200;
    title.setAttribute('aria-label', 'Title of your night task');
    titleLabel.append(title);
    const taskLabel = el('label', 'settings-hint', 'What should Sangam do? ');
    const task = el('textarea', 'provider-key-input');
    task.rows = 3;
    task.setAttribute('aria-label', 'What Sangam should do tonight');
    taskLabel.append(task);
    const { label: capLabel, input: capInput } =
      capField('Budget cap for this task ($)');
    const queue = el('button', 'btn-primary btn-sm', 'Queue for tonight');
    queue.type = 'submit';
    form.append(titleLabel, taskLabel, capLabel, queue);
    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      if (!title.value.trim()) { title.focus(); return; }
      if (!task.value.trim()) { task.focus(); return; }
      const queued = await queueTask({
        title: title.value.trim(), task: task.value.trim(),
        capInput, button: queue,
      });
      if (queued) { title.value = ''; task.value = ''; capInput.value = ''; }
    });
    ownWrap.replaceChildren(form);
  }

  async function loadQueue() {
    try {
      const data = await (await apiFetch('/night/queue?limit=50')).json();
      noteScheduler(Boolean(data.scheduler_enabled));
      queueWrap.dataset.loaded = '1';
      const items = Array.isArray(data.items)
        ? data.items.filter((i) => i && i.id) : [];
      const runDue = el('button', 'btn-secondary btn-sm', 'Run due tasks now');
      runDue.type = 'button';
      runDue.addEventListener('click', async () => {
        if (runDue.disabled) return;
        runDue.disabled = true;
        try {
          const result = await apiPost('/night/run-due', { force: true });
          const ran = Array.isArray(result.ran) ? result.ran.length : 0;
          showToast({ type: 'info', title: 'Night queue checked',
            message: ran
              ? `${ran} due task${ran === 1 ? '' : 's'} ran, inside your limits.`
              : 'No due tasks to run right now.' });
          await Promise.all([loadQueue(), loadReport()]);
        } catch (error) {
          showToast({ type: 'error', title: 'Could not run due tasks',
            message: error.message });
        } finally {
          runDue.disabled = false;
        }
      });
      if (!items.length) {
        queueWrap.replaceChildren(
          el('p', 'settings-hint',
            'Nothing queued. Confirm a suggestion above or queue your own task — nothing runs at night until you do.'),
          runDue);
        return;
      }
      const grid = el('div', 'hub-grid');
      for (const item of items) {
        const card = el('div', 'hub-card');
        const head = el('div', 'hub-card-head');
        head.append(el('strong', '', item.title || 'Night task'));
        card.append(head);
        const bits = [
          STATUS_PLAIN[item.status] || item.status,
          KIND_PLAIN[item.kind] || item.kind,
          item.kind === 'agent' ? `cap ${money(item.budget_usd_cap)}` : 'spends nothing',
          item.night_date ? `night of ${item.night_date}` : '',
          item.run_after ? `starts ${whenPlain(item.run_after)}` : '',
        ].filter(Boolean);
        card.append(el('p', '', bits.join(' · ')));
        if (item.detail) card.append(el('p', 'settings-hint', item.detail));
        if (item.status === 'queued') {
          const cancel = el('button', 'btn-secondary btn-sm hub-danger',
            'Cancel this task');
          cancel.type = 'button';
          cancel.setAttribute('aria-label',
            `Cancel the queued night task “${item.title}”`);
          cancel.addEventListener('click', async () => {
            if (cancel.disabled) return;
            cancel.disabled = true;
            const hadFocus = document.activeElement === cancel;
            try {
              await apiPost(
                `/night/queue/${encodeURIComponent(item.id)}/cancel`, {});
              showToast({ type: 'success', title: 'Cancelled',
                message: 'It will not run tonight. You can queue it again any time.' });
              await Promise.all([loadQueue(), loadSuggestions()]);
              if (hadFocus && document.activeElement === document.body) {
                queueWrap.querySelector('button')?.focus();
              }
            } catch (error) {
              showToast({ type: 'error', title: 'Could not cancel',
                message: error.message });
              cancel.disabled = false;
            }
          });
          card.append(cancel);
        }
        grid.append(card);
      }
      queueWrap.replaceChildren(grid, runDue);
    } catch (error) {
      sectionError(queueWrap, "tonight's queue", error,
        () => void loadQueue());
    }
  }

  function reportList(titleText, rows) {
    const wrap = el('div');
    wrap.append(el('h4', '', titleText));
    if (!rows.length) {
      wrap.append(el('p', 'settings-hint', `Nothing ${titleText.toLowerCase()} from last night.`));
      return wrap;
    }
    const list = el('ul');
    for (const row of rows) {
      const item = el('li', '',
        row.detail ? `${row.title} — ${row.detail}` : row.title);
      item.style.overflowWrap = 'anywhere';
      list.append(item);
    }
    wrap.append(list);
    return wrap;
  }

  async function loadReport() {
    try {
      const data = await (await apiFetch('/night/report')).json();
      const report = data.report || {};
      reportWrap.dataset.loaded = '1';
      const counts = report.counts || {};
      const total = Object.values(counts)
        .reduce((sum, n) => sum + (Number(n) || 0), 0);
      if (!total) {
        reportWrap.replaceChildren(el('p', 'settings-hint',
          'No morning report yet — nothing has been queued for a night so far. After a night with queued work, Sangam tells you here what finished, what needs you, and what limits were committed.'));
        return;
      }
      const parts = [el('p', '', report.summary || 'Morning report.')];
      const budget = report.budget || {};
      parts.push(el('p', 'settings-hint',
        `Limits committed by started agent tasks: ${money(budget.cap_committed_usd)} `
        + `(${budget.agent_items_started || 0} started, `
        + `${budget.model_invoked_items || 0} called a model). `
        + (budget.note || '')));
      if (report.scheduler_note) {
        parts.push(el('p', 'settings-hint', report.scheduler_note));
      }
      parts.push(reportList('Needs you / did not finish',
        Array.isArray(report.needs_you) ? report.needs_you : []));
      parts.push(reportList('Done',
        Array.isArray(report.done) ? report.done : []));
      parts.push(reportList('Still queued',
        Array.isArray(report.still_queued) ? report.still_queued : []));
      parts.push(reportList('Cancelled',
        Array.isArray(report.cancelled) ? report.cancelled : []));
      reportWrap.replaceChildren(...parts);
    } catch (error) {
      sectionError(reportWrap, 'the morning report', error,
        () => void loadReport());
    }
  }

  renderOwnForm();
  await Promise.all([loadCaps(), loadSuggestions(), loadQueue(), loadReport()]);
  renderOwnForm(); // caps now known: refresh the cap hint
}
