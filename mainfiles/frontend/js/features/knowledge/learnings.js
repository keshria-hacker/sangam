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
import { showConfirmDialog } from '../../shared/confirm.js';
import { showToast } from '../../shared/toast.js';
import { popOverlayHistory, pushOverlayHistory } from '../../shared/focus_trap.js';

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
      <h3 tabindex="-1" data-ln-helpers-title>Trial helpers</h3>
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
      <p role="status" tabindex="-1" data-ln-status></p>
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
  // P32-UI25: long unbroken titles/content must not overflow phones.
  for (const el of [listEl, helpersEl, overridesEl]) el.style.overflowWrap = 'anywhere';
  let refreshSeq = 0;
  let helperBusy = false;
  const capNote = (shown, total, what) => total > shown
    ? `<p class="settings-hint">Showing the first ${shown} of ${total} ${what}.</p>` : '';

  async function loadLearnings(seq) {
    const params = new URLSearchParams();
    if (scopeFilter.value) params.set('scope', scopeFilter.value);
    if (showSuperseded.checked) params.set('include_superseded', 'true');
    const query = params.toString();
    const { learnings } = await asJson(await apiGet(`/learnings${query ? `?${query}` : ''}`));
    if (seq !== refreshSeq) return;
    const rows = Array.isArray(learnings) ? learnings : [];
    listEl.innerHTML = rows.length
      ? capNote(50, rows.length, 'learnings') + rows.slice(0, 50).map(learningCard).join('')
      : '<p class="settings-hint">No learnings yet. Record the first decision in the form below.</p>';
  }

  async function loadOverrides(seq) {
    const { overrides } = await asJson(await apiGet('/learnings/overrides'));
    if (seq !== refreshSeq) return;
    const rows = Array.isArray(overrides) ? overrides : [];
    overridesEl.innerHTML = rows.length
      ? capNote(50, rows.length, 'overrides') + `<ul>${rows.slice(0, 50).map((o) => `<li>${escapeHtml(o.title || o.learning_id)}`
          + ` — run ${escapeHtml(o.run_id || '')}`
          + (o.decided_by ? `, by ${escapeHtml(o.decided_by)}` : '')
          + (o.reason ? `: ${escapeHtml(o.reason)}` : '')
          + `</li>`).join('')}</ul>`
      : '<p class="settings-hint">No overrides recorded.</p>';
  }

  async function loadHelpers(seq) {
    const { helpers } = await asJson(await apiGet('/selfbuild/helpers'));
    if (seq !== refreshSeq) return;
    const visible = (helpers || []).filter((h) => h.status === 'trial' || h.status === 'applied');
    helpersEl.innerHTML = visible.length
      ? capNote(20, visible.length, 'helpers') + visible.slice(0, 20).map((h) => `<article class="kn-learning" data-helper-id="${escapeHtml(h.id)}">
    <h4>${escapeHtml(h.title)}</h4>
    <p class="settings-hint">${escapeHtml(h.kind)} · ${escapeHtml(h.status)}${h.schedule ? ` · schedule ${escapeHtml(h.schedule)}` : ''}</p>
    <p>${escapeHtml(h.body || '')}</p>
    ${h.status === 'trial' ? `<button type="button" class="btn-secondary btn-sm" data-helper-apply="${escapeHtml(h.id)}" aria-label="Apply helper ${escapeHtml(h.title)}">Apply</button> ` : ''}
    <button type="button" class="btn-secondary btn-sm" data-helper-undo="${escapeHtml(h.id)}" aria-label="Undo helper ${escapeHtml(h.title)}">Undo</button>
  </article>`).join('')
      : '<p class="settings-hint">No trial helpers. When the same correction recurs twice, the proposal appears here.</p>';
  }

  async function refresh(only) {
    // P18-UI11: one failing list used to leave the other two stuck on
    // "Loading…" forever. Each list now fails alone, with a retry.
    // P32-UI25: loads are sequenced — a slow earlier refresh (scope
    // toggled twice) must not overwrite the newer list — and a retry
    // reloads only its own list, keeping focus.
    const seq = ++refreshSeq;
    const jobs = [
      [loadLearnings, listEl, 'learnings'],
      [loadHelpers, helpersEl, 'helpers'],
      [loadOverrides, overridesEl, 'overrides'],
    ].filter(([, , what]) => !only || only === what);
    await Promise.all(jobs.map(async ([load, el, what]) => {
      try {
        await load(seq);
      } catch (err) {
        if (seq !== refreshSeq) return;
        el.innerHTML = `<p class="team-error" role="alert">Could not load ${what}: `
          + `${escapeHtml(err?.message || String(err))}</p>`
          + '<button type="button" class="btn-secondary btn-sm" data-ln-retry>Try again</button>';
        el.querySelector('[data-ln-retry]')?.addEventListener('click', async (event) => {
          const retry = event.currentTarget;
          retry.disabled = true;
          await refresh(what);
          if (!el.contains(document.activeElement)) {
            (el.querySelector('[data-ln-retry]') || statusEl).focus();
          }
        });
      }
    }));
  }

  // Phase 3 P3-15: the Knowledge tab re-runs this on revisit so the
  // lists never go stale (see show() in knowledge.js).
  body._refresh = refresh;

  scopeFilter.addEventListener('change', () => void refresh());
  showSuperseded.addEventListener('change', () => void refresh());

  body.querySelector('[data-ln-form]').addEventListener('submit', async (event) => {
    event.preventDefault();
    // currentTarget is only set during dispatch — capture the form
    // before the first await, or it reads null afterwards.
    const formEl = event.currentTarget;
    const saveButton = formEl.querySelector('[type="submit"]');
    if (saveButton.disabled) return;
    const titleField = formEl.elements.title;
    const contentField = formEl.elements.content;
    if (!titleField.value.trim()) {
      statusEl.textContent = 'Give the learning a title first.';
      titleField.focus();
      return;
    }
    if (!contentField.value.trim()) {
      statusEl.textContent = 'Write what was learned first.';
      contentField.focus();
      return;
    }
    const form = new FormData(formEl);
    const snapshot = JSON.stringify([...form.entries()]);
    saveButton.disabled = true;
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
      // P32-UI25: reset() wiped words typed while saving.
      const unchanged = JSON.stringify([...new FormData(formEl).entries()]) === snapshot;
      if (unchanged) formEl.reset();
      statusEl.textContent = unchanged
        ? 'Learning saved.'
        : 'Learning saved. Your newer edits are still in the form.';
      await refresh('learnings');
    } catch (err) {
      statusEl.textContent = `Could not save learning: ${err?.message || String(err)}`;
    } finally {
      saveButton.disabled = false;
    }
  });

  // Phase 3 P3-43: one-click apply / undo for trial helpers.
  helpersEl.addEventListener('click', async (event) => {
    const applyButton = event.target.closest('[data-helper-apply]');
    const undoButton = event.target.closest('[data-helper-undo]');
    const button = applyButton || undoButton;
    if (!button || helperBusy) return;
    const id = (applyButton || undoButton).dataset.helperApply || (applyButton || undoButton).dataset.helperUndo;
    const action = applyButton ? 'apply' : 'undo';
    helperBusy = true;
    const cardButtons = [...button.closest('[data-helper-id]')?.querySelectorAll('button') || []];
    cardButtons.forEach((b) => { b.disabled = true; });
    statusEl.textContent = `${action === 'apply' ? 'Applying' : 'Undoing'} helper…`;
    try {
      await apiPost(`/selfbuild/helpers/${encodeURIComponent(id)}/${action}`, {});
      statusEl.textContent = action === 'apply' ? 'Helper applied.' : 'Helper undone.';
      await refresh('helpers');
      // The re-render removed the clicked button; keep focus nearby.
      const next = helpersEl.querySelector(
        `[data-helper-apply="${CSS.escape(id)}"], [data-helper-undo="${CSS.escape(id)}"]`);
      (next || body.querySelector('[data-ln-helpers-title]')).focus();
    } catch (err) {
      statusEl.textContent = `Could not ${action} helper: ${err?.message || String(err)}`;
      cardButtons.forEach((b) => { b.disabled = false; });
      button.focus();
    } finally {
      helperBusy = false;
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
    // RX-E: phone Back is this form's Cancel, and Cancel itself no
    // longer throws typed words away silently (measured 390px:
    // Back switched tab leaving the form open unseen; dirty Cancel
    // removed it with no question). A form navigated away from
    // lets Back continue to the previous tab.
    const words = () => JSON.stringify(
      [form.elements.title.value, form.elements.content.value]);
    const dirty = () => Boolean(
      form.elements.title.value.trim() || form.elements.content.value.trim());
    const closeForm = () => {
      popOverlayHistory(backClose);
      form.remove();
      button.focus();
    };
    async function cancelForm(closer) {
      if (form.querySelector('[type="submit"]').disabled) {
        if (closer) pushOverlayHistory(closer);
        return;
      }
      if (dirty()) {
        const snapshot = words();
        const approved = await showConfirmDialog({
          title: 'Discard your replacement words?',
          message: 'The replacement you typed has not been saved and will be permanently removed.',
          confirmLabel: 'Discard changes',
        });
        if (!approved || words() !== snapshot) {
          if (approved) {
            showToast({ type: 'info', title: 'Your newer words were kept',
              message: 'The form changed while you were deciding, so nothing was discarded.' });
          }
          if (closer && form.isConnected) pushOverlayHistory(closer);
          return;
        }
      }
      closeForm();
    }
    const backClose = () => {
      if (!form.isConnected || !form.offsetParent) { history.back(); return; }
      void cancelForm(backClose);
    };
    pushOverlayHistory(backClose);
    form.querySelector('[data-supersede-cancel]')
      .addEventListener('click', () => void cancelForm(null));
    form.addEventListener('submit', async (submitEvent) => {
      submitEvent.preventDefault();
      const saveButton = form.querySelector('[type="submit"]');
      if (saveButton.disabled) return;
      const data = new FormData(form);
      const title = String(data.get('title') || '');
      const content = String(data.get('content') || '');
      if (!content.trim()) {
        statusEl.textContent = 'Type the replacement text first.';
        form.elements.content.focus();
        return;
      }
      const snapshot = JSON.stringify([...data.entries()]);
      const controls = [...form.querySelectorAll('button')];
      controls.forEach((b) => { b.disabled = true; });
      statusEl.textContent = 'Superseding…';
      try {
        await apiPost(`/learnings/${encodeURIComponent(id)}/supersede`, { title, content });
        const unchanged = JSON.stringify([...new FormData(form).entries()]) === snapshot;
        statusEl.textContent = unchanged
          ? 'Learning superseded (the old file is kept, marked superseded).'
          : 'Learning superseded. Your newer edits are still in the form — copy them before leaving this list.';
        if (!unchanged) controls.forEach((b) => { b.disabled = false; });
        if (unchanged) {
          popOverlayHistory(backClose);
          await refresh('learnings');
          const next = listEl.querySelector(`[data-supersede="${CSS.escape(id)}"]`);
          (next || statusEl).focus();
        }
      } catch (err) {
        statusEl.textContent = `Could not supersede: ${err?.message || String(err)}`;
        controls.forEach((b) => { b.disabled = false; });
        saveButton.focus();
      }
    });
  });
  await refresh();
}
