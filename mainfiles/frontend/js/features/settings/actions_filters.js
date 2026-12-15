/**
 * Your actions & filters (P8-EXT-1) — declarative extensibility.
 * Message actions: your own buttons under each reply (a label + a
 * prompt template; {{CONTENT}} becomes the reply). Inlet filters:
 * redact rules applied on this machine before your messages leave
 * for a model provider. No code runs — these are settings, and the
 * per-item switches (enabled, send straight away, match kind) are
 * their valves.
 */
import { apiGet, apiPost, apiPut } from '../../shared/http.js';
import { showToast } from '../../shared/toast.js';
import { escapeHtml } from '../../shared/utils.js';

console.log('[Module] settings/actions_filters.js loaded');

async function jsonOrThrow(response) {
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.detail || 'Something went wrong. Try again.');
  return data;
}

export async function renderActionsFiltersSection(container) {
  const wrap = document.createElement('div');
  wrap.className = 'sp-custom-section';
  wrap.innerHTML = `
    <h3 class="sp-section-title"><i class="fa-solid fa-wand-magic-sparkles" aria-hidden="true"></i> Your actions &amp; filters</h3>
    <p class="settings-hint">Make Sangam yours without code. <strong>Actions</strong> are
    buttons under each reply that run a prompt you wrote. <strong>Filters</strong> hide
    text (a name, a number, a pattern) before your messages are sent to a model.
    Your saved chats keep the original text — filters only guard what leaves this machine.
    If a filter cannot run, Sangam stops and sends nothing rather than send unhidden text.</p>
    <div class="sp-section-body" data-af-body><p class="settings-hint">Loading…</p></div>
    <p role="status" data-af-status></p>`;
  container.appendChild(wrap);
  const body = wrap.querySelector('[data-af-body]');
  const status = wrap.querySelector('[data-af-status]');

  let state = { actions: [], filters: [] };
  try {
    state = await jsonOrThrow(await apiGet('/ext/actions-filters'));
  } catch (err) {
    body.innerHTML = `<p class="settings-hint">Could not load: ${escapeHtml(err.message)}</p>`;
    return;
  }
  if (!wrap.isConnected) return;

  function actionRow(action, index) {
    return `<fieldset data-af-action="${index}">
      <legend class="settings-hint">Action ${index + 1}</legend>
      <label>Button label
        <input class="provider-key-input" data-af-field="label" maxlength="40"
          value="${escapeHtml(action.label || '')}" placeholder="e.g. Make a table"></label>
      <label>Prompt (use {{CONTENT}} for the reply text)
        <textarea class="provider-key-input" data-af-field="prompt" rows="3" maxlength="4000"
          placeholder="Turn this into a table:\\n\\n{{CONTENT}}">${escapeHtml(action.prompt || '')}</textarea></label>
      <label><input type="checkbox" data-af-field="send" ${action.send ? 'checked' : ''}>
        Send straight away (off = put it in the message box first)</label>
      <label><input type="checkbox" data-af-field="enabled" ${action.enabled !== false ? 'checked' : ''}>
        Show this button</label>
      <button type="button" class="btn-secondary btn-sm" data-af-remove-action="${index}">Remove action</button>
    </fieldset>`;
  }

  function filterRow(filter, index) {
    return `<fieldset data-af-filter="${index}">
      <legend class="settings-hint">Filter ${index + 1}</legend>
      <label>Name
        <input class="provider-key-input" data-af-field="label" maxlength="40"
          value="${escapeHtml(filter.label || '')}" placeholder="e.g. My phone number"></label>
      <label>Hide this
        <input class="provider-key-input" data-af-field="pattern" maxlength="200"
          value="${escapeHtml(filter.pattern || '')}" placeholder="Exact text, or a pattern"></label>
      <label>Match
        <select class="provider-key-input" data-af-field="kind">
          <option value="literal" ${filter.kind !== 'regex' ? 'selected' : ''}>Exact text</option>
          <option value="regex" ${filter.kind === 'regex' ? 'selected' : ''}>Pattern (regular expression)</option>
        </select></label>
      <label>Replace with
        <input class="provider-key-input" data-af-field="replacement" maxlength="100"
          value="${escapeHtml(filter.replacement || '[removed]')}"></label>
      <label><input type="checkbox" data-af-field="enabled" ${filter.enabled !== false ? 'checked' : ''}>
        Filter is on</label>
      <button type="button" class="btn-secondary btn-sm" data-af-remove-filter="${index}">Remove filter</button>
    </fieldset>`;
  }

  function render() {
    body.innerHTML = `
      <h4>Reply buttons</h4>
      <div data-af-actions>${state.actions.map(actionRow).join('') ||
        '<p class="settings-hint">No actions yet. Add one and it appears under every reply.</p>'}</div>
      <button type="button" class="btn-secondary btn-sm" data-af-add-action>Add action</button>
      <h4>Privacy filters</h4>
      ${state.filters_unreadable
        ? '<p class="settings-hint" role="alert">Your saved privacy filters could not be read, so sending messages is paused rather than risk sending unhidden text. Add your filters again below and save to replace the unreadable ones.</p>'
        : ''}
      <div data-af-filters>${state.filters.map(filterRow).join('') ||
        '<p class="settings-hint">No filters yet. Add one to hide text before it is sent to a model.</p>'}</div>
      <button type="button" class="btn-secondary btn-sm" data-af-add-filter>Add filter</button>
      <details>
        <summary>Try your filters</summary>
        <label>Sample text
          <textarea class="provider-key-input" data-af-preview-text rows="3"
            placeholder="Paste text with something a filter should hide…"></textarea></label>
        <button type="button" class="btn-secondary btn-sm" data-af-preview>Preview</button>
        <p class="settings-hint" data-af-preview-out role="status"></p>
      </details>
      <div class="qp-actions">
        <button type="button" class="btn-primary btn-sm" data-af-save>Save actions &amp; filters</button>
      </div>`;
    wire();
  }

  function collect() {
    const read = (selector) => [...body.querySelectorAll(selector)].map((row) => {
      const item = {};
      for (const field of row.querySelectorAll('[data-af-field]')) {
        item[field.dataset.afField] = field.type === 'checkbox' ? field.checked : field.value;
      }
      return item;
    });
    return { actions: read('[data-af-action]'), filters: read('[data-af-filter]') };
  }

  function wire() {
    body.querySelector('[data-af-add-action]')?.addEventListener('click', () => {
      state = collect();
      state.actions.push({ label: '', prompt: '{{CONTENT}}', send: false, enabled: true });
      render();
    });
    body.querySelector('[data-af-add-filter]')?.addEventListener('click', () => {
      state = collect();
      state.filters.push({ label: '', pattern: '', kind: 'literal', replacement: '[removed]', enabled: true });
      render();
    });
    for (const btn of body.querySelectorAll('[data-af-remove-action]')) {
      btn.addEventListener('click', () => {
        state = collect();
        state.actions.splice(Number(btn.dataset.afRemoveAction), 1);
        render();
      });
    }
    for (const btn of body.querySelectorAll('[data-af-remove-filter]')) {
      btn.addEventListener('click', () => {
        state = collect();
        state.filters.splice(Number(btn.dataset.afRemoveFilter), 1);
        render();
      });
    }
    body.querySelector('[data-af-preview]')?.addEventListener('click', async () => {
      const out = body.querySelector('[data-af-preview-out]');
      const text = body.querySelector('[data-af-preview-text]').value;
      try {
        const data = await jsonOrThrow(await apiPost('/ext/filters/preview',
          { text, filters: collect().filters }));
        out.textContent = data.applied.length
          ? `Filters applied (${data.applied.join(', ')}): ${data.result}`
          : `No filter matched. Text would be sent as-is: ${data.result}`;
      } catch (err) {
        out.textContent = `Preview failed: ${err.message}`;
      }
    });
    body.querySelector('[data-af-save]')?.addEventListener('click', async () => {
      status.textContent = 'Saving…';
      try {
        state = await jsonOrThrow(await apiPut('/ext/actions-filters', collect()));
        status.textContent = 'Saved. Reply buttons appear under replies; filters guard every message sent to a model.';
        showToast({ type: 'success', title: 'Actions & filters', message: 'Saved.' });
        render();
      } catch (err) {
        status.textContent = `Could not save. ${err.message}`;
      }
    });
  }

  render();
}
