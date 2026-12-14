// Learnings workspace — Phase 3 P3-15 (Trail-Code idea-level adaptation).
//
// Recorded decisions as files: list learnings (scope filter), save one,
// supersede one, and list the overrides recorded against them. The next
// run starts from these (injected into its context), and a change that
// contradicts one is held by the decision check until an override is
// recorded — so the list here is the guard's source of truth, not a
// report of it.
import { apiGet, apiPost } from '../../shared/http.js';
import { escapeHtml } from '../../shared/utils.js';

const KINDS = ['decision', 'gotcha', 'ruled-out'];
const SCOPES = ['personal', 'project', 'team'];

async function asJson(value) {
  if (value && typeof value.json === 'function') return value.json();
  return value;
}

function splitList(text) {
  return String(text || '').split(',').map((s) => s.trim()).filter(Boolean);
}

function learningCard(row) {
  const meta = [`${row.kind}`, `${row.scope}${row.scope_id ? ` · ${row.scope_id}` : ''}`];
  if (row.decided_by) meta.push(`decided by ${row.decided_by}`);
  if (row.decided_at) meta.push(row.decided_at);
  if (row.superseded) meta.push('superseded');
  return `<article class="kn-learning" data-learning-id="${escapeHtml(row.id)}">
    <h4>${escapeHtml(row.title)}</h4>
    <p class="settings-hint">${escapeHtml(meta.join(' · '))}</p>
    <p>${escapeHtml(row.content || '')}</p>
    ${row.reason ? `<p class="settings-hint">Why: ${escapeHtml(row.reason)}</p>` : ''}
    ${row.applies_to?.length ? `<p class="settings-hint">Applies to: ${escapeHtml(row.applies_to.join(', '))}</p>` : ''}
    ${row.contradicts?.length ? `<p class="settings-hint">Contradicts: ${escapeHtml(row.contradicts.join(', '))}</p>` : ''}
    ${row.supersedes ? `<p class="settings-hint">Supersedes: ${escapeHtml(row.supersedes)}</p>` : ''}
    <button type="button" class="btn-secondary btn-sm" data-supersede="${escapeHtml(row.id)}"
      aria-label="Supersede ${escapeHtml(row.title)}">Supersede…</button>
    <div data-supersede-slot></div>
  </article>`;
}

export async function renderLearningsWorkspace(body) {
  body.innerHTML = `
    <section class="library">
      <p class="settings-hint">Decisions, gotchas, and ruled-out approaches from earlier
      sessions, saved as files. The next run starts from these, and a change that
      contradicts one is held until an override is recorded.</p>
      <label>Scope
        <select class="provider-key-input" data-ln-scope-filter>
          <option value="">All scopes</option>
          ${SCOPES.map((s) => `<option value="${s}">${s}</option>`).join('')}
        </select>
      </label>
      <label><input type="checkbox" data-ln-show-superseded> Show superseded</label>
      <div data-ln-list><p class="settings-hint" role="status">Loading learnings…</p></div>
      <h3>Trial helpers</h3>
      <p class="settings-hint">When the same correction recurs twice, Sangam proposes the smallest helper that removes the repetition — a memory note, a saved prompt, or a routine — on trial. Nothing is applied until you approve it; Undo withdraws a trial helper or reverses an applied one.</p>
      <div data-ln-helpers><p class="settings-hint" role="status">Loading helpers…</p></div>
      <h3>Record a learning</h3>
      <form data-ln-form class="field-stack">
        <label>Title <input class="provider-key-input" name="title" maxlength="200" required></label>
        <label>Kind
          <select class="provider-key-input" name="kind">
            ${KINDS.map((k) => `<option value="${k}">${k}</option>`).join('')}
          </select>
        </label>
        <label>Scope
          <select class="provider-key-input" name="scope">
            ${SCOPES.map((s) => `<option value="${s}">${s}</option>`).join('')}
          </select>
        </label>
        <label>Scope id (project or team id; blank = your account)
          <input class="provider-key-input" name="scope_id" maxlength="200"></label>
        <label>Decision / what was learned
          <textarea class="provider-key-input" name="content" rows="4" maxlength="8000" required></textarea></label>
        <label>Why (reason)
          <input class="provider-key-input" name="reason" maxlength="1000"></label>
        <label>Applies to (file globs / symbol names, comma-separated)
          <input class="provider-key-input" name="applies_to" maxlength="1000"
            placeholder="e.g. mainfiles/backend/*.py, write_file"></label>
        <label>Contradicts (keywords, comma-separated)
          <input class="provider-key-input" name="contradicts" maxlength="1000"
            placeholder="e.g. delete, force-push"></label>
        <button type="submit" class="btn-primary">Save learning</button>
      </form>
      <p role="status" data-ln-status></p>
      <h3>Overrides</h3>
      <p class="settings-hint">Explicit overrides of a learning for one run — never silent.</p>
      <div data-ln-overrides><p class="settings-hint" role="status">Loading overrides…</p></div>
    </section>`;

  const listEl = body.querySelector('[data-ln-list]');
  const helpersEl = body.querySelector('[data-ln-helpers]');
  const overridesEl = body.querySelector('[data-ln-overrides]');
  const statusEl = body.querySelector('[data-ln-status]');
  const scopeFilter = body.querySelector('[data-ln-scope-filter]');
  const showSuperseded = body.querySelector('[data-ln-show-superseded]');

  async function loadLearnings() {
    const params = new URLSearchParams();
    if (scopeFilter.value) params.set('scope', scopeFilter.value);
    if (showSuperseded.checked) params.set('include_superseded', 'true');
    const query = params.toString();
    const { learnings } = await asJson(await apiGet(`/learnings${query ? `?${query}` : ''}`));
    listEl.innerHTML = learnings.length
      ? learnings.map(learningCard).join('')
      : '<p class="settings-hint">No learnings yet. Record the first decision in the form below.</p>';
  }

  async function loadOverrides() {
    const { overrides } = await asJson(await apiGet('/learnings/overrides'));
    overridesEl.innerHTML = overrides.length
      ? `<ul>${overrides.map((o) => `<li>${escapeHtml(o.title || o.learning_id)}`
          + ` — run ${escapeHtml(o.run_id || '')}`
          + (o.decided_by ? `, by ${escapeHtml(o.decided_by)}` : '')
          + (o.reason ? `: ${escapeHtml(o.reason)}` : '')
          + `</li>`).join('')}</ul>`
      : '<p class="settings-hint">No overrides recorded.</p>';
  }

  async function loadHelpers() {
    const { helpers } = await asJson(await apiGet('/selfbuild/helpers'));
    const visible = (helpers || []).filter((h) => h.status === 'trial' || h.status === 'applied');
    helpersEl.innerHTML = visible.length
      ? visible.map((h) => `<article class="kn-learning" data-helper-id="${escapeHtml(h.id)}">
    <h4>${escapeHtml(h.title)}</h4>
    <p class="settings-hint">${escapeHtml(h.kind)} · ${escapeHtml(h.status)}${h.schedule ? ` · schedule ${escapeHtml(h.schedule)}` : ''}</p>
    <p>${escapeHtml(h.body || '')}</p>
    ${h.status === 'trial' ? `<button type="button" class="btn-secondary btn-sm" data-helper-apply="${escapeHtml(h.id)}" aria-label="Apply helper ${escapeHtml(h.title)}">Apply</button> ` : ''}
    <button type="button" class="btn-secondary btn-sm" data-helper-undo="${escapeHtml(h.id)}" aria-label="Undo helper ${escapeHtml(h.title)}">Undo</button>
  </article>`).join('')
      : '<p class="settings-hint">No trial helpers. When the same correction recurs twice, the proposal appears here.</p>';
  }

  async function refresh() {
    // P18-UI11: one failing list used to leave the other two stuck on
    // "Loading…" forever. Each list now fails alone, with a retry.
    const jobs = [
      [loadLearnings, listEl, 'learnings'],
      [loadHelpers, helpersEl, 'helpers'],
      [loadOverrides, overridesEl, 'overrides'],
    ];
    await Promise.all(jobs.map(async ([load, el, what]) => {
      try {
        await load();
      } catch (err) {
        el.innerHTML = `<p class="team-error" role="alert">Could not load ${what}: `
          + `${escapeHtml(err?.message || String(err))}</p>`
          + '<button type="button" class="btn-secondary btn-sm" data-ln-retry>Try again</button>';
        el.querySelector('[data-ln-retry]')?.addEventListener('click', refresh);
      }
    }));
  }

  // Phase 3 P3-15: the Knowledge tab re-runs this on revisit so the
  // lists never go stale (see show() in knowledge.js).
  body._refresh = refresh;

  scopeFilter.addEventListener('change', refresh);
  showSuperseded.addEventListener('change', refresh);

  body.querySelector('[data-ln-form]').addEventListener('submit', async (event) => {
    event.preventDefault();
    // currentTarget is only set during dispatch — capture the form
    // before the first await, or it reads null afterwards.
    const formEl = event.currentTarget;
    const form = new FormData(formEl);
    statusEl.textContent = 'Saving…';
    try {
      await apiPost('/learnings', {
        title: form.get('title'),
        content: form.get('content'),
        kind: form.get('kind'),
        scope: form.get('scope'),
        scope_id: form.get('scope_id') || '',
        applies_to: splitList(form.get('applies_to')),
        contradicts: splitList(form.get('contradicts')),
        reason: form.get('reason') || '',
      });
      formEl.reset();
      statusEl.textContent = 'Learning saved.';
      await refresh();
    } catch (err) {
      statusEl.textContent = `Could not save learning: ${err?.message || String(err)}`;
    }
  });

  // Phase 3 P3-43: one-click apply / undo for trial helpers.
  helpersEl.addEventListener('click', async (event) => {
    const applyButton = event.target.closest('[data-helper-apply]');
    const undoButton = event.target.closest('[data-helper-undo]');
    const button = applyButton || undoButton;
    if (!button) return;
    const id = (applyButton || undoButton).dataset.helperApply || (applyButton || undoButton).dataset.helperUndo;
    const action = applyButton ? 'apply' : 'undo';
    statusEl.textContent = `${action === 'apply' ? 'Applying' : 'Undoing'} helper…`;
    try {
      await apiPost(`/selfbuild/helpers/${encodeURIComponent(id)}/${action}`, {});
      statusEl.textContent = action === 'apply' ? 'Helper applied.' : 'Helper undone.';
      await refresh();
    } catch (err) {
      statusEl.textContent = `Could not ${action} helper: ${err?.message || String(err)}`;
    }
  });

  // P18-UI11: superseding used two native browser prompt boxes —
  // unstyled, unlabelled, and the typed text was lost on cancel.
  // It is an inline form in the card now, like every other form.
  listEl.addEventListener('click', (event) => {
    const button = event.target.closest('[data-supersede]');
    if (!button) return;
    const id = button.dataset.supersede;
    const slot = button.closest('[data-learning-id]')
      ?.querySelector('[data-supersede-slot]');
    if (!slot || slot.firstChild) { slot?.querySelector('input')?.focus(); return; }
    const form = document.createElement('form');
    form.className = 'field-stack';
    form.innerHTML = `
      <label>New title <input class="provider-key-input" name="title" maxlength="200"></label>
      <label>New text
        <textarea class="provider-key-input" name="content" rows="3" maxlength="8000" required></textarea></label>
      <p class="settings-hint">The old learning is kept, marked superseded.</p>
      <button type="submit" class="btn-primary btn-sm">Save replacement</button>
      <button type="button" class="btn-secondary btn-sm" data-supersede-cancel>Cancel</button>`;
    slot.append(form);
    form.querySelector('input').focus();
    form.querySelector('[data-supersede-cancel]').addEventListener('click', () => {
      form.remove();
      button.focus();
    });
    form.addEventListener('submit', async (submitEvent) => {
      submitEvent.preventDefault();
      const data = new FormData(form);
      const title = String(data.get('title') || '');
      const content = String(data.get('content') || '');
      if (!content.trim()) return;
      statusEl.textContent = 'Superseding…';
      try {
        await apiPost(`/learnings/${encodeURIComponent(id)}/supersede`, { title, content });
        statusEl.textContent = 'Learning superseded (the old file is kept, marked superseded).';
        await refresh();
      } catch (err) {
        statusEl.textContent = `Could not supersede: ${err?.message || String(err)}`;
      }
    });
  });
  await refresh();
}
