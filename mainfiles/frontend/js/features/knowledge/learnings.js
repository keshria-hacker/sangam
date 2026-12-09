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
    <button type="button" class="btn-secondary btn-sm" data-supersede="${escapeHtml(row.id)}">Supersede…</button>
  </article>`;
}

export async function renderLearningsWorkspace(body) {
  body.innerHTML = `
    <section class="library">
      <h2>Learnings</h2>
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
      <div data-ln-list><p class="settings-hint">Loading learnings…</p></div>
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
      <div data-ln-overrides><p class="settings-hint">Loading overrides…</p></div>
    </section>`;

  const listEl = body.querySelector('[data-ln-list]');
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
      : '<p class="settings-hint">No learnings yet. Record the first decision above.</p>';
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

  async function refresh() {
    try {
      await loadLearnings();
      await loadOverrides();
    } catch (err) {
      listEl.innerHTML = `<p class="team-error" role="alert">Could not load learnings: ${escapeHtml(err?.message || String(err))}</p>`;
    }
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

  listEl.addEventListener('click', async (event) => {
    const button = event.target.closest('[data-supersede]');
    if (!button) return;
    const id = button.dataset.supersede;
    const title = window.prompt('Superseding decision — new title:', '');
    if (title === null) return;
    const content = window.prompt('Superseding decision — new text:', '');
    if (content === null || !content.trim()) return;
    statusEl.textContent = 'Superseding…';
    try {
      await apiPost(`/learnings/${encodeURIComponent(id)}/supersede`, { title, content });
      statusEl.textContent = 'Learning superseded (the old file is kept, marked superseded).';
      await refresh();
    } catch (err) {
      statusEl.textContent = `Could not supersede: ${err?.message || String(err)}`;
    }
  });

  await refresh();
}
