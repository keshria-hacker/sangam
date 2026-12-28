/**
 * Your lists & money (P8-LIFE-1) — private life data on the Calendar
 * page: reminders, money in/out you record yourself, shopping list,
 * saved places, health notes, plus a small calculator/converter.
 * Nothing here connects to a bank, shop or health service.
 */
import { apiDelete, apiGet, apiPatch, apiPost, apiPostForm, plainApiMessage } from '../../shared/http.js';
import { addPasswordShowHide } from '../../shared/password_toggle.js';
import { showToast } from '../../shared/toast.js';
import { copyTextToClipboard, escapeHtml, syncRovingTabStops } from '../../shared/utils.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { popOverlayHistory, pushOverlayHistory } from '../../shared/focus_trap.js';
import { wireFormDraft } from '../../shared/inline_editor_back.js';

// RX-C: phone Back is each inline editor's Cancel (life entry,
// habit rename) — it closes only the editor, asking about unsaved
// words exactly as Cancel does and staying armed while a save is
// in flight or the person keeps editing, instead of switching tab
// underneath and leaving the editor open unseen (measured 390px:
// Back from a dirty life editor landed on Chat). Navigated away
// from by tap, Back first lands back on this tab/section with the
// editor still armed ('suspend'); manual closes disarm, so no
// dead Back remains. Words typed while the discard question is
// open are never discarded under the first answer.
function inlineFormWords(form) {
  return JSON.stringify([...form.querySelectorAll('input, select, textarea')]
    .map((el) => (el.type === 'checkbox' ? el.checked : el.value)));
}
async function confirmDiscardInline(form, baseline, label) {
  if (inlineFormWords(form) === baseline) return true;
  const judged = inlineFormWords(form);
  const ok = await showConfirmDialog({
    title: `Discard your unsaved ${label} changes?`,
    message: 'What you typed has not been saved. '
      + 'Discarding loses those changes.',
    confirmLabel: 'Discard my changes',
  });
  if (ok && form.isConnected && inlineFormWords(form) !== judged) {
    showToast({ type: 'info', title: 'Your newer words were kept',
      message: 'The editor changed while you were deciding, so nothing was discarded.' });
    return false;
  }
  return ok;
}
function armInlineBack(form, handler) {
  let armed = false;
  let suspended = false;
  let dead = false;
  const rearm = () => {
    if (!dead && !armed && form.isConnected) {
      armed = true;
      pushOverlayHistory(closer);
    }
  };
  const closer = () => {
    armed = false;
    if (!form.isConnected) { history.back(); return undefined; }
    if (!form.offsetParent) {
      if (!suspended) { suspended = true; armed = true; return 'suspend'; }
      return 'pass';
    }
    suspended = false;
    return handler(rearm);
  };
  const onVisible = () => {
    if (!form.isConnected) { disarm(); return; }
    if (form.offsetParent) rearm();
  };
  // Nested section strips do not announce themselves; any tap
  // that brings the editor back into view re-arms it too.
  const onTap = () => setTimeout(onVisible, 0);
  document.addEventListener('sangam:tab-changed', onVisible);
  document.addEventListener('sangam:section-selected', onVisible);
  document.addEventListener('click', onTap, true);
  rearm();
  const disarm = () => {
    dead = true;
    document.removeEventListener('sangam:tab-changed', onVisible);
    document.removeEventListener('sangam:section-selected', onVisible);
    document.removeEventListener('click', onTap, true);
    if (armed) { armed = false; popOverlayHistory(closer); }
  };
  return disarm;
}

// RO-C: calculator/converter answers printed the raw float
// (0.1+0.2 = 0.30000000000000004, 1 km = 0.621371192237334 mi).
// Ten significant figures is more than these tools can mean,
// and it drops the binary-float tail.
function plainNumber(value) {
  const n = Number(value);
  if (!Number.isFinite(n)) return String(value);
  return String(Number(n.toPrecision(10)));
}

// Round P-D: money printed raw (INR 1234.5, net -1234.5) —
// no grouping, no paise. Money reads grouped with two
// decimals in the person's own locale (1,234.50).
function plainMoney(value) {
  const n = Number(value);
  if (!Number.isFinite(n)) return String(value);
  return n.toLocaleString(undefined, {
    minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

const KINDS = [
  ['reminder', 'Reminder'], ['expense', 'Money out'], ['income', 'Money in'],
  ['shopping', 'Shopping'], ['place', 'Place'], ['health', 'Health note'],
];

// Validation marks and focuses the blamed field (UI rounds 17-20).
function markInvalid(field) {
  if (!field) return;
  field.setAttribute('aria-invalid', 'true');
  const clear = () => field.removeAttribute('aria-invalid');
  field.addEventListener('input', clear, { once: true });
  field.addEventListener('change', clear, { once: true });
  field.focus();
}

// One submit in flight per form. The dataset flag also stops
// Enter-key resubmits while the button is disabled. Returns a
// release function, or null for a duplicate submit.
function guardSubmit(e) {
  const form = e.target;
  if (form.dataset.busy) return null;
  form.dataset.busy = '1';
  const btn = form.querySelector('[type="submit"]');
  if (btn) btn.disabled = true;
  return () => {
    delete form.dataset.busy;
    if (btn?.isConnected) btn.disabled = false;
  };
}

// One run in flight per button (toggles, deletes, downloads).
async function onceBtn(btn, run) {
  if (!btn || btn.disabled) return;
  btn.disabled = true;
  try { await run(); } finally {
    if (btn.isConnected) btn.disabled = false;
  }
}

function undoAction(undoId, reload) {
  return undoId ? { action: { label: 'Undo', run: async () => {
    try {
      const result = await apiPost(
        `/undo/${encodeURIComponent(undoId)}`, {}).then(jsonOrThrow);
      showToast({ type: 'success', title: 'Undone',
        message: result.message || '' });
      await reload();
    } catch (err) {
      showToast({ type: 'error', title: 'Could not undo',
        message: err.message });
    }
  } } } : {};
}

async function jsonOrThrow(response) {
  const data = await response.json().catch(() => ({}));
  // RV-B: never show a bare machine code from detail verbatim.
  if (!response.ok) throw new Error(plainApiMessage(
    response.status, data.detail, response.statusText, null,
    data.error?.message));
  return data;
}

// G3: the device's own calendar day (IST after midnight is
// already tomorrow in UTC terms) for habit ticks/streaks.
function localToday() {
  const d = new Date();
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}
function localInputValue(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}
const KIND_LABEL = Object.fromEntries(KINDS);

function entryLine(entry) {
  // G3: rows never said what kind they were (money in vs out
  // looked identical) and could not be edited at all — fixing a
  // typo or amount meant delete + recreate.
  const bits = [`<strong>${escapeHtml(KIND_LABEL[entry.kind] || entry.kind)}</strong>`,
    escapeHtml(entry.title)];
  if (entry.amount != null) bits.push(`${escapeHtml(entry.currency)} ${plainMoney(entry.amount)}`);
  if (entry.category) bits.push(escapeHtml(entry.category));
  if (entry.note) bits.push(escapeHtml(entry.note));
  // H3: the due label was hardcoded to one locale; use the
  // person's own, with the weekday so "due" reads plainly.
  if (entry.due_at) bits.push(`due ${escapeHtml(new Date(entry.due_at).toLocaleString([], { weekday: 'short', day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' }))}`);
  if (entry.overdue) bits.push('<strong>overdue</strong>');
  return `<li>${entry.done ? '<s>' : ''}${bits.join(' · ')}${entry.done ? '</s>' : ''}
    <button type="button" class="btn-secondary btn-sm" data-life-action data-life-edit="${escapeHtml(entry.id)}"
      aria-label="Edit ${escapeHtml(entry.title)}">Edit</button>
    <button type="button" class="btn-secondary btn-sm" data-life-action data-life-done="${escapeHtml(entry.id)}"
      data-done="${entry.done ? '0' : '1'}" aria-label="Mark ${escapeHtml(entry.title)} ${entry.done ? 'not done' : 'done'}">${entry.done ? 'Reopen' : 'Done'}</button>
    <button type="button" class="btn-secondary btn-sm" data-life-action data-life-del="${escapeHtml(entry.id)}" aria-label="Delete ${escapeHtml(entry.title)}">Delete</button></li>`;
}

export async function renderLifeSection(container) {
  const wrap = document.createElement('section');
  wrap.className = 'calendar-panel';
  wrap.innerHTML = `
    <h4>Your lists &amp; money</h4>
    <p class="settings-hint">Private to your account. Money is what you record
      yourself — Sangam does not connect to your bank, shops or health services.</p>
    <div data-life-summary><p class="settings-hint" role="status">Loading your lists…</p></div>
    <form data-life-add class="calendar-io">
      <select name="kind" aria-label="Kind">
        ${KINDS.map(([v, l]) => `<option value="${v}">${l}</option>`).join('')}
      </select>
      <input type="text" name="title" placeholder="What is it?" aria-label="Title" required maxlength="200">
      <input type="number" name="amount" placeholder="Amount (money only)" aria-label="Amount" step="0.01" min="0">
      <input type="text" name="category" placeholder="Category (optional)" aria-label="Category" maxlength="60">
      <input type="text" name="note" placeholder="Note (optional)" aria-label="Note (optional)" maxlength="2000">
      <input type="datetime-local" name="due_at" aria-label="Due (reminders)">
      <button type="submit" class="btn-primary btn-sm" >Add to list</button>
    </form>
    <div class="sg-prompt-row">
      <input type="search" data-life-search class="provider-key-input"
        placeholder="Search your lists…" aria-label="Search your lists" maxlength="200">
      <select data-life-sort class="provider-key-input" aria-label="Sort your lists">
        <option value="newest">Newest first</option>
        <option value="oldest">Oldest first</option>
        <option value="due">Due soonest</option>
        <option value="title">Title A–Z</option>
      </select>
    </div>
    <div data-life-list></div>
    <div data-life-editor></div>
    <form data-life-calc class="calendar-io">
      <input type="text" name="expression" placeholder="Calculator, e.g. (1200+300)/5"
        aria-label="Calculator expression" maxlength="200">
      <button type="submit" class="btn-secondary btn-sm">Calculate</button>
      <span data-life-calc-out role="status"></span>
    </form>
    <form data-life-convert class="calendar-io">
      <input type="number" name="value" placeholder="Value" aria-label="Value" step="any" required>
      <input type="text" name="from_unit" placeholder="From (km, acre, gb, cup…)" aria-label="From unit" required maxlength="8">
      <input type="text" name="to_unit" placeholder="To (mi, lb, f…)" aria-label="To unit" required maxlength="8">
      <button type="submit" class="btn-secondary btn-sm" aria-label="Convert units">Convert</button>
      <span data-life-convert-out role="status"></span>
    </form>
    <p><button type="button" class="btn-secondary btn-sm" data-life-export>Export my life data (JSON)</button>
    <label class="btn-secondary btn-sm">Import my life data
      <input type="file" data-life-import accept="application/json,.json" class="sr-only"></label>
    <button type="button" class="btn-secondary btn-sm" data-life-notify>Notify me about due reminders</button></p>
    <p class="settings-hint">Due reminders also notify you in-app automatically
      while Sangam is running; the button above checks right now.</p>`;
  container.appendChild(wrap);

  // RY-C: always-visible forms keep their words across Back,
  // refresh and tab close/reopen (per-account device draft;
  // a successful Add resets and forgets them).
  wireFormDraft(wrap.querySelector('[data-life-add]'), 'life-add');
  wireFormDraft(wrap.querySelector('[data-life-search]').closest('.sg-prompt-row'),
    'life-search', { onRestore: () => wrap.querySelector('[data-life-search]')
      .dispatchEvent(new Event('input', { bubbles: true })) });
  wireFormDraft(wrap.querySelector('[data-life-calc]'), 'life-calc');
  wireFormDraft(wrap.querySelector('[data-life-convert]'), 'life-convert');
  const summaryEl = wrap.querySelector('[data-life-summary]');
  const listEl = wrap.querySelector('[data-life-list]');
  const fail = (err) => showToast({ type: 'error', title: 'Your lists', message: err.message });

  // P19-EVERYDAY: search + sort + Show more over exact totals —
  // entries past the old 100 cap are reachable, not just mentioned.
  let lifeLimit = 50;
  let lifeLoadSeq = 0;
  let entriesById = new Map();
  const editorEl = wrap.querySelector('[data-life-editor]');

  // G3: edit in place (the PATCH API always supported it; the
  // page never offered it). Kind stays fixed and is named, so a
  // money-out entry cannot silently become money-in.
  let editorDisarm = null;
  let editorBaseline = null;
  async function openEditor(entry) {
    // RX-C: opening another entry used to silently replace typed
    // words; ask first, and never while a save is in flight.
    const open = editorEl.querySelector('[data-life-edit-form]');
    if (open) {
      if (open.dataset.busy) return;
      if (!await confirmDiscardInline(open, editorBaseline, 'entry')) return;
      editorDisarm?.();
      editorDisarm = null;
    }
    const moneyKind = ['expense', 'income'].includes(entry.kind);
    editorEl.innerHTML = `
      <form data-life-edit-form class="calendar-io">
        <strong>Edit ${escapeHtml(KIND_LABEL[entry.kind] || entry.kind)}</strong>
        <input type="text" name="title" aria-label="Title" required maxlength="200"
          value="${escapeHtml(entry.title)}">
        ${moneyKind ? `<input type="number" name="amount" aria-label="Amount"
          step="0.01" min="0" required value="${entry.amount ?? ''}">` : ''}
        <input type="text" name="category" placeholder="Category (optional)"
          aria-label="Category" maxlength="60" value="${escapeHtml(entry.category || '')}">
        <input type="text" name="note" placeholder="Note (optional)"
          aria-label="Note (optional)" maxlength="2000" value="${escapeHtml(entry.note || '')}">
        <input type="datetime-local" name="due_at" aria-label="Due (reminders)"
          value="${localInputValue(entry.due_at)}">
        <button type="submit" class="btn-primary btn-sm">Save changes</button>
        <button type="button" class="btn-secondary btn-sm" data-life-edit-cancel>Cancel</button>
        <span data-life-edit-status role="status"></span>
      </form>`;
    const form = editorEl.querySelector('[data-life-edit-form]');
    editorBaseline = inlineFormWords(form);
    const closeEditor = () => {
      editorDisarm?.();
      editorDisarm = null;
      editorBaseline = null;
      editorEl.innerHTML = '';
      listEl.querySelector(`[data-life-edit="${CSS.escape(entry.id)}"]`)?.focus();
    };
    const cancelEditor = async (rearm) => {
      if (form.dataset.busy) { rearm?.(); return; }
      if (await confirmDiscardInline(form, editorBaseline, 'entry')) {
        closeEditor();
      } else if (form.isConnected) rearm?.();
    };
    editorDisarm = armInlineBack(form, cancelEditor);
    form.elements.title.focus();
    form.querySelector('[data-life-edit-cancel]')
      .addEventListener('click', () => void cancelEditor(null));
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      const release = guardSubmit(e);
      if (!release) return;
      const status = form.querySelector('[data-life-edit-status]');
      try {
        const title = form.elements.title.value.trim();
        if (!title) {
          status.textContent = 'Write what it is first.';
          markInvalid(form.elements.title);
          return;
        }
        const payload = {
          title,
          category: form.elements.category.value,
          note: form.elements.note.value,
          due_at: form.elements.due_at.value
            ? new Date(form.elements.due_at.value).toISOString() : '',
        };
        if (moneyKind) {
          const amount = Number(form.elements.amount.value);
          if (form.elements.amount.value === ''
              || !Number.isFinite(amount) || amount < 0) {
            status.textContent = 'Money entries need an amount of zero or more.';
            markInvalid(form.elements.amount);
            return;
          }
          payload.amount = amount;
        }
        const saved = await apiPatch(
          `/life/entries/${entry.id}`, payload).then(jsonOrThrow);
        editorDisarm?.();
        editorDisarm = null;
        editorBaseline = null;
        editorEl.innerHTML = '';
        showToast({ type: 'success', title: 'Entry saved',
          ...undoAction(saved.undo_journal_id, load) });
        await load();
        listEl.querySelector(`[data-life-edit="${CSS.escape(entry.id)}"]`)?.focus();
      } catch (err) {
        status.textContent = err.message;
      } finally { release(); }
    });
    form.scrollIntoView({ block: 'nearest' });
  }
  async function load() {
    const seq = ++lifeLoadSeq;
    try {
      const query = wrap.querySelector('[data-life-search]').value.trim();
      const sort = wrap.querySelector('[data-life-sort]').value;
      const params = new URLSearchParams(
        { limit: String(lifeLimit), sort });
      if (query) params.set('q', query);
      const [summary, data] = await Promise.all([
        apiGet(`/life/summary?tz_offset_minutes=${-new Date().getTimezoneOffset()}`).then(jsonOrThrow),
        apiGet(`/life/entries?${params}`).then(jsonOrThrow),
      ]);
      if (!wrap.isConnected || seq !== lifeLoadSeq) return;
      const money = summary.month_money.map((b) =>
        `${escapeHtml(b.currency)} in ${plainMoney(b.income)} · out ${plainMoney(b.expense)} · net ${plainMoney(b.net)}`).join('<br>');
      summaryEl.innerHTML = `<p class="settings-hint">
        ${summary.overdue_total ?? summary.overdue_reminders.length} overdue · ${summary.due_soon_total ?? summary.due_soon_reminders.length} due this week ·
        ${summary.open_shopping_total ?? summary.open_shopping.length} shopping item${(summary.open_shopping_total ?? summary.open_shopping.length) === 1 ? '' : 's'} open${money ? `<br>This month: ${money}` : ''}</p>`;
      const total = data.total ?? data.entries.length;
      listEl.innerHTML = data.entries.length
        ? `<ul>${data.entries.map(entryLine).join('')}</ul>`
          + `<p class="settings-hint">Showing ${data.entries.length} of ${total} entries.</p>`
          + (data.has_more
            ? '<button type="button" class="btn-secondary btn-sm" '
              + 'data-life-more>Show more entries</button>' : '')
        : `<p class="settings-hint">${query
          ? 'Nothing matches that search.'
          : 'Nothing here yet. Add a reminder, a shopping item, or money in/out above.'}</p>`;
      listEl.querySelector('[data-life-more]')?.addEventListener(
        'click', (event) => {
          void onceBtn(event.currentTarget, async () => {
            lifeLimit += 50;
            await load();
          });
        });
      entriesById = new Map(data.entries.map((entry) => [entry.id, entry]));
      syncRovingTabStops(listEl, '[data-life-action]');
      listEl.querySelectorAll('[data-life-edit]').forEach((btn) => {
        btn.addEventListener('click', () => {
          const entry = entriesById.get(btn.dataset.lifeEdit);
          if (entry) openEditor(entry);
        });
      });
      listEl.querySelectorAll('[data-life-done]').forEach((btn) => {
        btn.addEventListener('click', () => {
          void onceBtn(btn, async () => {
            try {
              await apiPatch(`/life/entries/${btn.dataset.lifeDone}`,
                { done: btn.dataset.done === '1' }).then(jsonOrThrow);
              await load();
            } catch (err) { fail(err); }
          });
        });
      });
      listEl.querySelectorAll('[data-life-del]').forEach((btn) => {
        btn.addEventListener('click', () => {
          // Disabled through the confirm too: double-click used to
          // stack two confirms and the second delete errored.
          void onceBtn(btn, async () => {
            // P18-UI11: one click used to delete for good, no way back.
            const name = btn.getAttribute('aria-label')?.replace(/^Delete /, '') || 'this entry';
            if (!await showConfirmDialog({
              title: 'Delete this entry?',
              message: `"${name}" will be removed. You can undo straight after deleting.`,
              confirmLabel: 'Delete',
            })) return;
            try {
              const deleted = await apiDelete(
                `/life/entries/${btn.dataset.lifeDel}`).then(jsonOrThrow);
              await load();
              (listEl.querySelector('[data-life-del]')
                || wrap.querySelector('[data-life-search]'))?.focus();
              // H3: the delete already journaled an undo; the
              // screen threw the handle away.
              showToast({ type: 'success', title: 'Entry deleted',
                message: deleted.undo_journal_id
                  ? 'Undo brings it back.'
                  : 'It was too large to keep an undo copy.',
                ...(deleted.undo_journal_id ? { action: {
                  label: 'Undo', run: async () => {
                    try {
                      const result = await apiPost(
                        `/undo/${encodeURIComponent(deleted.undo_journal_id)}`,
                        {}).then(jsonOrThrow);
                      showToast({ type: 'success', title: 'Undone',
                        message: result.message || '' });
                      await load();
                    } catch (err) {
                      showToast({ type: 'error',
                        title: 'Could not undo', message: err.message });
                    }
                  } } } : {}) });
            } catch (err) { fail(err); }
          });
        });
      });
    } catch (err) {
      if (!wrap.isConnected || seq !== lifeLoadSeq) return;
      summaryEl.innerHTML = `<p class="settings-hint" role="alert">Could not load your lists: ${escapeHtml(err.message)}</p>
        <button type="button" class="btn-secondary btn-sm" data-life-retry>Try again</button>`;
      summaryEl.querySelector('[data-life-retry]')?.addEventListener(
        'click', (event) => { void onceBtn(event.currentTarget, load); });
    }
  }

  wrap.querySelector('[data-life-add]').addEventListener('submit', async (e) => {
    e.preventDefault();
    const release = guardSubmit(e);
    if (!release) return;
    try {
      const form = new FormData(e.target);
      const titleInput = e.target.elements.title;
      const amountInput = e.target.elements.amount;
      const amount = form.get('amount');
      if (!String(form.get('title') || '').trim()) {
        showToast({ type: 'error', title: 'Your lists', message: 'Write what it is first.' });
        markInvalid(titleInput);
        return;
      }
      const moneyKind = ['expense', 'income'].includes(form.get('kind'));
      if ((moneyKind && (amount === '' || amount === null))
          || (amount !== '' && amount !== null
            && (!Number.isFinite(Number(amount)) || Number(amount) < 0))) {
        showToast({ type: 'error', title: 'Your lists',
          message: moneyKind && (amount === '' || amount === null)
            ? 'Money entries need an amount.'
            : 'Amount must be zero or more.' });
        markInvalid(amountInput);
        return;
      }
      const submittedWords = inlineFormWords(e.target);
      await apiPost('/life/entries', {
        kind: form.get('kind'), title: String(form.get('title')).trim(),
        amount: amount === '' || amount === null ? null : Number(amount),
        category: form.get('category') || '',
        note: form.get('note') || '',
        due_at: form.get('due_at') ? new Date(form.get('due_at')).toISOString() : null,
      }).then(jsonOrThrow);
      // RY-C: reset used to wipe a next entry typed while saving.
      if (inlineFormWords(e.target) === submittedWords) {
        e.target.reset();
      } else {
        showToast({ type: 'info', title: 'Kept what you typed while saving',
          message: 'It is still in the boxes above, not added yet.' });
      }
      await load();
      titleInput.focus();
    } catch (err) { fail(err); } finally { release(); }
  });

  wrap.querySelector('[data-life-calc]').addEventListener('submit', async (e) => {
    e.preventDefault();
    const release = guardSubmit(e);
    if (!release) return;
    const out = wrap.querySelector('[data-life-calc-out]');
    try {
      const expressionInput = e.target.elements.expression;
      if (!expressionInput.value.trim()) {
        out.textContent = 'Type a sum first, like (1200+300)/5.';
        markInvalid(expressionInput);
        return;
      }
      const data = await apiPost('/life/calculate',
        { expression: expressionInput.value.trim() }).then(jsonOrThrow);
      out.textContent = `= ${plainNumber(data.result)}`;
    } catch (err) { out.textContent = err.message; } finally { release(); }
  });
  wrap.querySelector('[data-life-calc]').addEventListener('input', () => {
    wrap.querySelector('[data-life-calc-out]').textContent = '';
  });

  wrap.querySelector('[data-life-convert]').addEventListener('submit', async (e) => {
    e.preventDefault();
    const release = guardSubmit(e);
    if (!release) return;
    const out = wrap.querySelector('[data-life-convert-out]');
    const form = new FormData(e.target);
    try {
      for (const [field, words] of [
        ['from_unit', 'Say what unit you are converting from, like km.'],
        ['to_unit', 'Say what unit you want, like mi.'],
      ]) {
        if (!String(form.get(field) || '').trim()) {
          out.textContent = words;
          markInvalid(e.target.elements[field]);
          return;
        }
      }
      const data = await apiPost('/life/convert', {
        value: Number(form.get('value')),
        from_unit: String(form.get('from_unit')).trim(),
        to_unit: String(form.get('to_unit')).trim(),
      }).then(jsonOrThrow);
      out.textContent = `= ${plainNumber(data.result)} ${data.to_unit}`;
    } catch (err) { out.textContent = err.message; } finally { release(); }
  });
  wrap.querySelector('[data-life-convert]').addEventListener('input', () => {
    wrap.querySelector('[data-life-convert-out]').textContent = '';
  });

  let lifeSearchTimer = null;
  wrap.querySelector('[data-life-search]').addEventListener('input', () => {
    clearTimeout(lifeSearchTimer);
    lifeSearchTimer = setTimeout(() => { lifeLimit = 50; load(); }, 300);
  });
  wrap.querySelector('[data-life-sort]').addEventListener('change', () => {
    lifeLimit = 50; load();
  });
  wrap.querySelector('[data-life-import]').addEventListener(
    'change', async (event) => {
      const file = event.target.files?.[0];
      event.target.value = '';
      if (!file) return;
      if (!await showConfirmDialog({
        title: 'Import your life data?',
        message: 'Entries from this file will be added to your lists. '
          + 'Anything already here stays, and entries already present '
          + 'are skipped — nothing is deleted or replaced.',
        confirmLabel: 'Import', danger: false,
      })) return;
      try {
        const payload = JSON.parse(await file.text());
        const result = await apiPost('/life/import', payload).then(jsonOrThrow);
        showToast({ type: 'success', title: 'Life data imported',
          message: `${result.imported} added, `
            + `${result.skipped_duplicates} already here, `
            + `${result.skipped_invalid} could not be read.` });
        lifeLimit = 50;
        await load();
      } catch (err) { fail(err); }
    });

  wrap.querySelector('[data-life-export]').addEventListener('click', (event) => {
    void onceBtn(event.currentTarget, async () => {
    try {
      const data = await apiGet('/life/export').then(jsonOrThrow);
      const url = URL.createObjectURL(new Blob(
        [JSON.stringify(data, null, 2)], { type: 'application/json' }));
      const a = document.createElement('a');
      a.href = url; a.download = 'sangam-life-data.json'; a.click();
      URL.revokeObjectURL(url);
    } catch (err) { fail(err); }
    });
  });

  wrap.querySelector('[data-life-notify]').addEventListener('click', (event) => {
    void onceBtn(event.currentTarget, async () => {
    try {
      const data = await apiPost('/life/reminders/notify-due', {}).then(jsonOrThrow);
      showToast({ type: 'success', title: 'Reminders',
        message: `${data.due} due, ${data.notified} new ${data.notified === 1 ? 'notification' : 'notifications'}.` });
    } catch (err) { fail(err); }
    });
  });

  await load();
  renderEverydaySection(container);
}

/**
 * Everyday tools (P17-CAPABILITY) — the weekly jobs, no AI needed:
 * PDF merge/split/rotate/shrink, tidy-or-check JSON/CSV/XML, password
 * maker, QR code for any text/link/Wi-Fi, split a bill, habits with
 * streaks, and a focus timer. Files and text are processed on this
 * device and not stored; habits are private to your account.
 */
function downloadBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url; a.download = filename; a.click();
  URL.revokeObjectURL(url);
}

let qrLoadPromise = null;
function ensureQrLibrary() {
  if (window.SangamQR) return Promise.resolve(true);
  if (!qrLoadPromise) {
    qrLoadPromise = new Promise((resolve) => {
      const script = document.createElement('script');
      script.src = 'js/vendor/qrcode.min.js';
      script.onload = () => resolve(!!window.SangamQR);
      script.onerror = () => { qrLoadPromise = null; resolve(false); };
      document.head.appendChild(script);
    });
  }
  return qrLoadPromise;
}

export function renderEverydaySection(container) {
  const wrap = document.createElement('section');
  wrap.className = 'calendar-panel';
  wrap.innerHTML = `
    <h4>Everyday tools</h4>
    <p class="settings-hint">No AI, no internet needed. Files and text are
      handled on this device and not stored. Habits are private to your account.</p>

    <h5>PDF tools</h5>
    <form data-ev-pdf class="calendar-io">
      <select name="operation" aria-label="PDF job">
        <option value="merge">Merge PDFs into one</option>
        <option value="split">Keep only some pages</option>
        <option value="rotate">Rotate pages</option>
        <option value="compress">Shrink file size</option>
      </select>
      <input type="file" name="files" accept="application/pdf,.pdf" multiple
        aria-label="PDF files" required>
      <input type="text" name="pages" placeholder="Pages, e.g. 1,3-5 (blank = all)"
        aria-label="Pages" maxlength="100">
      <select name="angle" aria-label="Rotate by">
        <option value="90">90°</option><option value="180">180°</option>
        <option value="270">270°</option>
      </select>
      <button type="submit" class="btn-primary btn-sm" aria-label="Do it &amp; download: do this PDF job and download the result">Do it &amp; download</button>
      <span data-ev-pdf-out role="status"></span>
    </form>

    <h5>Tidy or check data</h5>
    <form data-ev-format>
      <div class="calendar-io">
        <select name="kind" aria-label="Data kind">
          <option value="json">JSON</option><option value="csv">CSV</option>
          <option value="xml">XML</option>
        </select>
        <select name="action" aria-label="What to do">
          <option value="pretty">Tidy up</option>
          <option value="minify">Make smallest</option>
          <option value="validate">Check only</option>
          <option value="to_json">CSV → JSON</option>
          <option value="to_csv">JSON → CSV</option>
        </select>
        <button type="submit" class="btn-secondary btn-sm">Tidy / check</button>
        <button type="button" class="btn-secondary btn-sm" data-ev-format-copy>Copy result</button>
        <span data-ev-format-out role="status"></span>
      </div>
      <textarea name="text" rows="6" spellcheck="false" autocapitalize="off" aria-label="Data to tidy or check"
        placeholder="Paste your data here (JSON, CSV or XML)"></textarea>
      <textarea data-ev-format-result rows="6" readonly spellcheck="false" aria-label="Result"
        placeholder="Result appears here"></textarea>
    </form>

    <h5>Password maker</h5>
    <form data-ev-password class="calendar-io">
      <label>Length <input type="number" name="length" value="16" min="8" max="128"
        aria-label="Password length"></label>
      <label><input type="checkbox" name="symbols" checked> Symbols</label>
      <label><input type="checkbox" name="avoid_ambiguous"> Avoid look-alike letters</label>
      <button type="submit" class="btn-secondary btn-sm">Make a password</button>
      <input type="password" data-ev-password-out readonly autocomplete="off" spellcheck="false" aria-label="New password (hidden until you press Show)"
        placeholder="New password appears here, hidden">
      <button type="button" class="btn-secondary btn-sm" data-ev-password-show aria-pressed="false">Show</button>
      <button type="button" class="btn-secondary btn-sm" data-ev-password-copy >Copy password</button>
      <span data-ev-password-note role="status"></span>
    </form>
    <p class="settings-hint">Made on this device, never stored or sent anywhere.
      Save it in your password manager.</p>

    <h5>QR code</h5>
    <form data-ev-qr class="calendar-io">
      <select name="qr_kind" aria-label="QR kind">
        <option value="text">Text or link</option>
        <option value="wifi">Wi-Fi joining code</option>
      </select>
      <input type="text" name="qr_text" placeholder="Text, link, or Wi-Fi name"
        aria-label="QR text or Wi-Fi name" maxlength="500" required>
      <input type="password" name="qr_password" autocomplete="off" placeholder="Wi-Fi password (Wi-Fi only)"
        aria-label="Wi-Fi password" maxlength="200">
      <button type="submit" class="btn-secondary btn-sm">Make QR code</button>
      <button type="button" class="btn-secondary btn-sm" data-ev-qr-download>Download picture</button>
      <span data-ev-qr-out role="status"></span>
    </form>
    <div class="qr-wrap"><canvas data-ev-qr-canvas width="220" height="220" role="img"
      aria-label="No QR code yet. Make one above and it appears here."></canvas></div>

    <h5>Split a bill</h5>
    <form data-ev-split>
      <div class="calendar-io">
        <input type="text" name="people" placeholder="People, e.g. Asha, Ravi, Meera"
          aria-label="People" required maxlength="500">
        <button type="submit" class="btn-secondary btn-sm">Work out who pays whom</button>
        <span data-ev-split-out role="status"></span>
      </div>
      <textarea name="expenses" rows="4" aria-label="Expenses"
        placeholder="One expense per line: Asha 900&#10;Ravi 300 for Ravi, Meera"></textarea>
      <div data-ev-split-result></div>
    </form>

    <h5>Habits</h5>
    <form data-ev-habit-add class="calendar-io">
      <input type="text" name="title" placeholder="New habit, e.g. Morning walk"
        aria-label="New habit" required maxlength="120">
      <button type="submit" class="btn-secondary btn-sm">Add habit</button>
    </form>
    <div data-ev-habits><p class="settings-hint" role="status">Loading habits…</p></div>


    <h5>Loan &amp; money maths</h5>
    <form data-ev-money class="calendar-io">
      <select name="money_action" aria-label="Money job">
        <option value="loan">Loan monthly payment (EMI)</option>
        <option value="sip">Monthly saving estimate (SIP)</option>
        <option value="interest">Interest on savings</option>
        <option value="gst_add">Add GST / tax</option>
        <option value="gst_remove">Remove GST / tax</option>
        <option value="discount">Discount</option>
        <option value="currency">Currency at a rate you enter</option>
      </select>
      <input type="number" name="amount" placeholder="Amount" aria-label="Amount" step="any" required>
      <input type="number" name="rate_percent" placeholder="Rate % a year" aria-label="Rate percent" step="any">
      <input type="number" name="months" placeholder="Months (loan)" aria-label="Months" step="1">
      <input type="number" name="rate" placeholder="Exchange rate (currency)" aria-label="Exchange rate" step="any">
      <button type="submit" class="btn-secondary btn-sm" aria-label="Work it out: the money answer">Work it out</button>
      <span data-ev-money-out role="status"></span>
    </form>
    <p class="settings-hint">Currency uses only the rate you enter — Sangam
      has no live rate feed and will not invent one.</p>

    <h5>Dates &amp; age</h5>
    <form data-ev-dates class="calendar-io">
      <select name="date_action" aria-label="Date job">
        <option value="between">Days between / age</option>
        <option value="add">Add days to a date</option>
        <option value="add_working">Add working days (skip weekends)</option>
      </select>
      <input type="date" name="start" aria-label="Start date" required>
      <input type="date" name="end" aria-label="End date">
      <input type="number" name="days" placeholder="Days to add" aria-label="Days to add" step="1">
      <button type="submit" class="btn-secondary btn-sm" aria-label="Work it out: the date answer">Work it out</button>
      <span data-ev-dates-out role="status"></span>
    </form>

    <h5>Text tools</h5>
    <form data-ev-text>
      <div class="calendar-io">
        <select name="text_action" aria-label="Text job">
          <option value="count">Count words</option>
          <option value="case">Change case</option>
          <option value="lines">Tidy lines</option>
          <option value="slug">Make a link name</option>
          <option value="markdown_table">Make a table (from commas)</option>
          <option value="encode">Encode</option>
          <option value="decode">Decode</option>
          <option value="hash">Fingerprint (hash)</option>
          <option value="compare">Compare two texts</option>
          <option value="speakable">Clean for reading aloud</option>
          <option value="transcript">Tidy a transcript</option>
          <option value="extract">Pull out emails, links &amp; phone numbers</option>
          <option value="subtitles">Make subtitles (.srt)</option>
          <option value="subtitle_shift">Move subtitles earlier/later</option>
          <option value="units">Convert units (5 km to miles)</option>
          <option value="number_words">Amount in words (₹5000.25)</option>
          <option value="percent">Percent (15% of 2400)</option>
          <option value="subtitle_check">Check subtitles (.srt)</option>
          <option value="ratio">Ratio / picture size (1920x1080)</option>
          <option value="roman">Roman numerals (2026)</option>
          <option value="time_calc">Time between / add time (9:30 to 17:45)</option>
          <option value="fraction">Fractions (3/4 + 1/6)</option>
          <option value="fuel">Fuel &amp; mileage (450 km in 15 litres)</option>
          <option value="electricity">Electricity (250 units at ₹7.50)</option>
          <option value="marks">Marks &amp; attendance (450/500)</option>
          <option value="recipe">Recipe scaling (serves 4 to 6)</option>
          <option value="home">Paint &amp; tiles (room 12 ft x 10 ft)</option>
          <option value="travel">Travel speed &amp; time (120 km in 2 hours)</option>
          <option value="pay">Pay (₹6,00,000 a year)</option>
          <option value="tip">Tip &amp; split (₹1,250 bill, 10% tip, split 4)</option>
          <option value="subtitle_convert">Convert subtitles (.srt to .vtt)</option>
          <option value="print_size">Print size (3000x2000 pixels at 300 dpi)</option>
          <option value="fabric">Curtain fabric (window 6 ft wide, 7 ft drop)</option>
          <option value="knitting">Knitting gauge (20 stitches per 10 cm)</option>
          <option value="garden">Garden bed (bed 10 ft x 4 ft, spacing 12 inch)</option>
          <option value="tempo">Music tempo (120 bpm, 32 bars)</option>
          <option value="tank">Water tank (tank 4 ft x 3 ft x 3 ft)</option>
          <option value="unit_price">Unit price (₹99 for 400 g vs ₹230 for 1 kg)</option>
          <option value="shop">Shop margin &amp; break-even (cost ₹80, sell ₹100)</option>
          <option value="cash">Cash change (bill ₹763, paid ₹2,000)</option>
          <option value="inverter">Inverter battery (150 Ah, 12 V, load 200 W)</option>
          <option value="download">Download time (2 GB at 50 Mbps)</option>
          <option value="bricks">Bricks for a wall (wall 10 ft long, 9 ft high)</option>
          <option value="wallpaper">Wallpaper rolls (wall 12 ft wide, 9 ft high)</option>
          <option value="concrete">Concrete mix (10 ft x 9 ft x 4 inch, mix 1:2:3)</option>
          <option value="solar">Solar panel (1 kW, 5 sun hours)</option>
          <option value="appliance">Appliance cost (75 W, 10 hours a day, 30 days)</option>
          <option value="field">Seed &amp; fertiliser (10 kg per acre, field 2 acre)</option>
          <option value="list_total">Shopping list total (rice 2 x ₹60, dal ₹120)</option>
          <option value="numbers">Number summary (4, 8, 15, 16, 23, 42)</option>
          <option value="music">Music scale &amp; chord (C major scale)</option>
          <option value="rainwater">Rainwater from roof (rain 50 mm on roof 10 ft x 12 ft)</option>
          <option value="lpg">LPG cylinder days (lpg 14.2 kg, use 300 g a day)</option>
          <option value="stairs">Stair steps (stairs rise 3 m, step height 17 cm)</option>
          <option value="powerbank">Power bank charges (power bank 20000 mAh, 3.7 V)</option>
          <option value="video_size">Video file size (video 8 Mbps, 10 minutes)</option>
          <option value="typing">Typing speed (typed 1500 characters in 5 minutes)</option>
          <option value="rent_rise">Rent rise (rent ₹15000 a month, rise 5% a year, 3 years)</option>
          <option value="slab_bill">Slab bill (bill 250 units, slabs 100 at ₹3, rest at ₹7)</option>
          <option value="cgpa">CGPA (cgpa 9 for 4 credits, 8 for 3 credits)</option>
          <option value="steel_rod">Steel rod weight (steel rod 12 mm, length 12 m)</option>
          <option value="plaster">Plaster cement &amp; sand (plaster wall 10 ft x 9 ft, thickness 12 mm, mix 1:4)</option>
          <option value="ev_charge">EV charging (ev battery 40 kWh, from 20% to 80%)</option>
          <option value="recharge">Recharge cost a day (recharge ₹299, 28 days, 1.5 GB a day)</option>
          <option value="grain_sale">Grain sale (grain 12 quintal 35 kg, ₹2275 per quintal)</option>
          <option value="dilution">Mix dilution (mix 1 part concentrate with 9 parts water, make 5 litres)</option>
          <option value="gold_price">Gold price (gold 10 g, 22 karat, ₹7000 per gram)</option>
          <option value="daily_wage">Daily wage (wage ₹600 a day, 26 days)</option>
          <option value="printing_cost">Printing cost (print 120 pages, 2 copies, ₹3 a page)</option>
          <option value="milk_bill">Milk bill (milk 1.5 litres a day, ₹62 per litre, 30 days)</option>
          <option value="sheet_cut">Sheet cutting (sheet 8 ft x 4 ft, pieces 2 ft x 1.5 ft, need 10 pieces)</option>
          <option value="yarn_balls">Yarn balls (yarn need 850 m, 120 m a ball)</option>
          <option value="pump_fill">Pump fill time (pump 20 litres a minute, tank 1000 litres, from 25% to 100%)</option>
          <option value="bus_pass">Bus pass or tickets (bus ₹30 a trip, 2 trips a day, 22 days, pass ₹900)</option>
          <option value="auto_fare">Auto fare (auto ₹30 first 1.5 km, ₹15 per km, trip 7 km)</option>
          <option value="parcel_charge">Parcel charge (parcel 2.5 kg, ₹80 first 500 g, ₹40 each extra 500 g)</option>
          <option value="catering_plates">Catering plates (catering 200 plates, ₹350 a plate, extra 10%)</option>
          <option value="fees_instalments">Fees instalments (fees ₹48000, 4 instalments, admission ₹5000)</option>
          <option value="frame_moulding">Frame moulding (frame picture 12 inch x 18 inch, border 2 inch, ₹150 per foot)</option>
          <option value="timelapse">Timelapse (timelapse 2 hours, photo every 5 seconds, each photo 8 MB, video 24 fps)</option>
          <option value="voiceover_time">Voiceover time (voiceover 900 words, 140 words a minute)</option>
          <option value="chmod_calc">Chmod permissions (chmod 750 or chmod rwxr-x---)</option>
          <option value="newspaper_bill">Newspaper bill (newspaper 26 regular days at ₹6, 4 sundays at ₹10, delivery ₹50)</option>
          <option value="parking_charge">Parking charge (parking 5 hours, ₹40 first 2 hours, ₹20 each extra hour, daily cap ₹150)</option>
          <option value="cricket_run_rate">Cricket run rate (cricket score 180 for 3, overs 32.3 of 50, target 287)</option>
          <option value="sms_segments">SMS segments (sms: your message — Hindi and emoji fit fewer a segment)</option>
          <option value="candle_batch">Candle batch (candles 12 jars, 200 g wax each, fragrance 8%)</option>
          <option value="baker_hydration">Bread hydration (bread flour 500 g, water 350 g, salt 10 g, yeast 5 g)</option>
          <option value="slow_motion">Slow motion (slow motion 10 seconds at 240 fps, play at 24 fps)</option>
          <option value="subnet_calc">Subnet (subnet 192.168.1.10/24)</option>
          <option value="tiffin_bill">Tiffin bill (tiffin 26 days, 2 meals a day at ₹70, skipped 3 meals, delivery ₹300)</option>
          <option value="coffee_brew">Coffee brew (coffee 500 ml water, ratio 1:15)</option>
          <option value="resin_mix">Resin mix (resin 600 ml total, ratio 2:1)</option>
          <option value="drip_irrigation">Drip irrigation (drip 200 plants, 2 emitters each, 4 litres an hour each, run 45 minutes)</option>
          <option value="library_fine">Library fine (library book 12 days late, ₹5 a day, grace 3 days, cap ₹200)</option>
          <option value="excess_baggage">Excess baggage (baggage 23 kg allowed, bag 27.5 kg, ₹400 per extra kg)</option>
          <option value="barcode_check">Barcode check (barcode 9780306406157)</option>
          <option value="cron_explain">Explain a schedule code (cron 30 9 * * 1-5)</option>
          <option value="room_rent_split">Room rent split (room rent ₹9000, stayed 30, 20, 10 days)</option>
          <option value="maid_wage">Maid/cook wage (maid ₹4000 a month, 26 working days, absent 3 days)</option>
          <option value="water_tanker">Water tanker (tanker 5000 litres at ₹800, need 12000 litres)</option>
          <option value="spray_mix">Spray mix (spray tank 15 litres, dose 2 ml per litre, spray 200 litres)</option>
          <option value="poultry_feed">Poultry feed (poultry 500 birds, 110 g feed a bird a day, 30 days, bag 50 kg at ₹1800)</option>
          <option value="tailor_cloth">Tailor cloth (tailor 4 kurtas, 2.5 m cloth each, cloth ₹180 per metre, stitching ₹600 each)</option>
          <option value="biogas_yield">Biogas (biogas 40 kg dung a day, yield 0.04 cubic metres per kg)</option>
          <option value="chit_fund">Chit fund (chit ₹100000, 20 members, auction discount ₹18000)</option>
          <option value="laundry_bill">Laundry bill (laundry 5 kg at ₹60 per kg, iron 20 clothes at ₹10 each)</option>
          <option value="generator_fuel">Generator fuel (generator 2 litres an hour, run 6 hours, diesel ₹95 per litre)</option>
          <option value="tent_hire">Tent hire (tent hire 200 chairs at ₹15 each, 20 tables at ₹100 each, 2 days)</option>
          <option value="crochet_blanket">Crochet blanket (crochet blanket 10 squares wide, 12 squares long, 15 g yarn a square)</option>
          <option value="pickle_jars">Pickle jars (pickle 5 kg ready, 250 g a jar, sell ₹150 a jar)</option>
          <option value="tractor_hire">Tractor hire (tractor 5 acres, 1.5 hours an acre, ₹900 an hour)</option>
          <option value="flour_mill">Flour mill (flour mill 50 kg wheat, grinding ₹4 per kg, loss 2%)</option>
          <option value="borewell_cost">Borewell cost (borewell 300 feet at ₹90 per foot, casing 100 feet at ₹250 per foot)</option>
          <option value="water_can">Water can (water can 20 litres at ₹40, 15 cans a month, deposit ₹150)</option>
          <option value="meter_units">Meter units (meter reading 12345 to 12595, ₹7 per unit)</option>
          <option value="mandi_sale">Mandi sale (mandi sale ₹50000, commission 2%, transport ₹1500)</option>
          <option value="flower_garland">Flower garland (garland 12 garlands, 80 flowers each, waste 10%)</option>
          <option value="bead_necklace">Bead necklace (bead necklace 45 cm long, bead 8 mm, strand 40 cm at ₹120)</option>
          <option value="flex_banner">Flex banner (flex banner 6 ft x 3 ft, ₹25 per sq ft, 4 banners)</option>
          <option value="nursery_trays">Nursery trays (nursery 1000 seedlings, 98 cells a tray, extra 10%)</option>
          <option value="screen_printing">Screen printing (screen printing 100 shirts, ₹80 a shirt, screen ₹500)</option>
          <option value="egg_tray">Egg tray (eggs 10 trays, 30 eggs a tray, ₹180 a tray, broken 12 eggs)</option>
          <option value="tuition_classes">Tuition classes (tuition 16 classes a month at ₹500 a class, missed 2 classes)</option>
          <option value="coconut_sale">Coconut sale (coconut 500 nuts at ₹18 each, spoilt 20 nuts, transport ₹1000)</option>
          <option value="rangoli_powder">Rangoli powder (rangoli 3 ft x 3 ft, powder 50 g per sq ft, colours 5)</option>
          <option value="mehndi_cones">Mehndi cones (mehndi 1000 g powder, 30 g a cone, sell ₹25 a cone)</option>
          <option value="agarbatti_packs">Agarbatti packs (agarbatti 1000 sticks, 20 sticks a pack, sell ₹40 a pack)</option>
          <option value="diya_batch">Diya batch (diyas 200 diyas, clay 100 g each, clay ₹20 per kg)</option>
          <option value="sugarcane_juice">Sugarcane juice (sugarcane juice 100 glasses, 250 ml a glass, ₹30 a glass)</option>
          <option value="banana_bunch">Banana dozen (banana 20 dozen, ₹60 a dozen, spoilt 15 bananas)</option>
          <option value="papad_packs">Papad packs (papad 500 papads, 10 papads a pack, sell ₹60 a pack)</option>
          <option value="idli_plates">Idli plates (idli 5 litres batter, 50 ml an idli, 4 idlis a plate)</option>
          <option value="panipuri_plates">Panipuri plates (panipuri 600 puris, 6 puris a plate, ₹30 a plate)</option>
          <option value="masala_packets">Masala packets (masala 5 kg, 100 g a packet, sell ₹45 a packet)</option>
          <option value="rakhi_batch">Rakhi batch (rakhi 200 rakhis, thread 30 cm each, sell ₹20 each)</option>
          <option value="bangle_sets">Bangle sets (bangles 576 bangles, 12 bangles a set, sell ₹120 a set)</option>
          <option value="mango_crate">Mango crate (mango 10 crates, 10 kg a crate, ₹80 per kg)</option>
          <option value="samosa_batch">Samosa batch (samosa 10 kg dough, 50 g dough a samosa, sell ₹15 each)</option>
          <option value="kite_batch">Kite batch (kite 50 sheets, 4 kites a sheet, sell ₹15 each)</option>
          <option value="leaf_plates">Leaf plates (leaf plates 1000 leaves, 5 leaves a plate, sell ₹3 a plate)</option>
          <option value="broom_batch">Broom batch (broom 20 kg grass, 250 g a broom, sell ₹60 each)</option>
          <option value="cotton_wicks">Cotton wicks (wicks 500 g cotton, 2 g a wick, 100 wicks a pack)</option>
          <option value="jute_bags">Jute bags (jute bags 30 metres cloth, 0.5 metres a bag, sell ₹120 each)</option>
          <option value="metro_card">Metro card (metro card ₹500, ₹30 a trip, 2 trips a day)</option>
          <option value="filter_candle">Filter candle (filter candle ₹450, lasts 6 months, 3 years)</option>
          <option value="roti_batch">Roti batch (roti 5 kg flour, 40 g flour a roti, sell ₹10 each)</option>
          <option value="chai_cups">Chai cups (chai 10 litres milk, 100 ml milk a cup, sell ₹20 a cup)</option>
          <option value="paneer_batch">Paneer batch (paneer 20 litres milk, yield 180 g per litre, sell ₹400 per kg)</option>
          <option value="dung_cakes">Dung cakes (dung cakes 50 kg dung, 500 g a cake, 10 cakes a pack)</option>
          <option value="handloom_sarees">Handloom sarees (handloom 60 metres cloth, 6 metres a saree, sell ₹2500 each)</option>
          <option value="ration_kit">Ration kit (ration 5 people, rice 5 kg a person at ₹3 per kg)</option>
          <option value="cooler_water">Cooler water (cooler tank 40 litres, uses 5 litres an hour, run 12 hours)</option>
          <option value="dry_fruit_boxes">Dry-fruit boxes (dry fruit 10 kg, 250 g a box, sell ₹600 a box)</option>
          <option value="clay_pot_batch">Clay pots (clay pots 100 kg clay, 4 kg clay a pot, sell ₹250 each)</option>
          <option value="notebook_bundle">Notebook bundle (notebooks 40 students, 6 notebooks a student at ₹45 each)</option>
          <option value="cycle_repair">Cycle repair (cycle repair parts ₹450, labour ₹200, discount 10 percent)</option>
          <option value="milk_packets">Milk packets (milk packets 2 a day, 500 ml a packet, ₹30 a packet, 30 days)</option>
          <option value="invitation_cards">Invitation cards (invitations 500 cards at ₹25 a card, envelopes ₹5 each)</option>
          <option value="seed_packets">Seed packets (seed packets 20 packets, 400 seeds a packet, sprout 75 percent)</option>
          <option value="vegetable_crates">Vegetable crates (vegetables 20 crates, 15 kg a crate, cost ₹600 a crate, sell ₹60 per kg)</option>
          <option value="soap_bars">Soap bars (soap 5 kg base, 100 g a bar, sell ₹60 a bar)</option>
          <option value="bamboo_baskets">Bamboo baskets (bamboo baskets 20 poles, 2 baskets a pole, sell ₹180 each)</option>
          <option value="scrap_sale">Scrap sale (scrap paper 45 kg at ₹14 per kg, plastic 8 kg at ₹10 per kg)</option>
          <option value="steel_utensils">Steel utensils (steel utensils 12.5 kg at ₹450 per kg, making ₹800)</option>
          <option value="kulfi_batch">Kulfi batch (kulfi 4.8 litres mix, 80 ml a kulfi, sell ₹30 each)</option>
          <option value="mushroom_bags">Mushroom bags (mushroom 40 bags, harvest 2 kg a bag, sell ₹180 per kg)</option>
          <option value="saplings">Sapling plantation (saplings 200 saplings at ₹40 each, guards ₹60 each)</option>
          <option value="purifier_service">Purifier service (purifier service 4 visits a year at ₹800 a visit)</option>
          <option value="umbrella_stock">Umbrella stock (umbrellas 50 umbrellas, cost ₹220 each, sell ₹350 each)</option>
          <option value="mustard_oil">Mustard oil (mustard oil 100 kg seed, 0.35 litre a kg, sell ₹180 per litre)</option>
          <option value="vermicompost">Vermicompost (vermicompost 10 beds, 200 kg a bed, sell ₹8 per kg)</option>
          <option value="beehive_honey">Beehive honey (beehives 20 boxes, 12 kg honey a box, sell ₹400 per kg)</option>
          <option value="silk_cocoons">Silk cocoons (silk cocoons 50 trays, 8 kg a tray, sell ₹450 per kg)</option>
          <option value="cold_storage">Cold storage (cold storage 200 bags, 6 months, rent ₹120 a bag a month)</option>
          <option value="paan_leaves">Paan leaves (paan 40 bundles, 100 leaves a bundle, sell ₹2 a leaf)</option>
          <option value="rice_milling">Rice milling (rice milling 100 quintal paddy, 67 kg rice per quintal)</option>
          <option value="gym_members">Gym members (gym 120 members, fee ₹800 a month)</option>
          <option value="jaggery_making">Jaggery (jaggery 10 tonne cane, 100 kg jaggery per tonne, sell ₹60 per kg)</option>
          <option value="cashew_kernels">Cashew kernels (cashew 500 kg raw nuts, 24 kg kernel per 100 kg, sell ₹700 per kg)</option>
          <option value="rubber_tapping">Rubber tapping (rubber 400 trees, 0.4 kg latex a tree a month, 10 months)</option>
          <option value="tea_plucking">Tea plucking (tea plucking 20 workers, 25 kg green leaf a worker a day, 26 days)</option>
          <option value="fish_pond">Fish pond (fish pond 5000 fingerlings, survived 4000 fish, 0.8 kg a fish)</option>
          <option value="coir_rope">Coir rope (coir rope 100 kg fibre, 12 metres rope a kg, sell ₹8 per metre)</option>
          <option value="turmeric_drying">Turmeric drying (turmeric 20 quintal fresh, 18 kg dry per quintal, sell ₹150 per kg)</option>
          <option value="goat_milk">Goat milk (goat milk 15 goats, 1.2 litre a goat a day, 30 days, sell ₹60 per litre)</option>
          <option value="onion_storage">Onion storage (onion storage 50 quintal stored, loss 12 kg per quintal, sell ₹25 per kg)</option>
          <option value="groundnut_oil">Groundnut oil (groundnut oil 20 quintal pods, 28 litre oil per quintal, sell ₹160 per litre)</option>
          <option value="arecanut_harvest">Arecanut (arecanut 200 trees, 8 kg dry nut a tree, sell ₹450 per kg)</option>
          <option value="cardamom_drying">Cardamom (cardamom 500 kg fresh capsules, 20 kg dry per 100 kg, sell ₹1800 per kg)</option>
          <option value="cotton_ginning">Cotton ginning (cotton ginning 100 quintal seed cotton, 34 kg lint per quintal, sell ₹160 per kg)</option>
          <option value="buffalo_milk">Buffalo milk (buffalo milk 10 buffaloes, 6 litre a buffalo a day, 30 days, sell ₹70 per litre)</option>
          <option value="vanilla_curing">Vanilla (vanilla 200 kg green pods, 18 kg cured per 100 kg, sell ₹25000 per kg)</option>
          <option value="saffron_harvest">Saffron (saffron 50000 flowers, 6 gram per 1000 flowers, sell ₹250 per gram)</option>
          <option value="black_pepper">Black pepper (black pepper 500 vines, 2.5 kg dry pepper a vine, sell ₹600 per kg)</option>
          <option value="sesame_oil">Sesame oil (sesame oil 10 quintal seed, 42 litre oil per quintal, sell ₹280 per litre)</option>
          <option value="raisin_drying">Raisin drying (raisins 1000 kg fresh grapes, 25 kg raisin per 100 kg, sell ₹220 per kg)</option>
          <option value="tamarind_pulp">Tamarind pulp (tamarind 800 kg pods, 55 kg pulp per 100 kg pods, sell ₹180 per kg)</option>
          <option value="wool_shearing">Wool shearing (wool 200 sheep, 1.8 kg wool a sheep, sell ₹90 per kg)</option>
          <option value="prawn_pond">Prawn pond (prawn pond 3 ponds, 800 kg prawns a pond, sell ₹450 per kg)</option>
          <option value="drumstick">Drumstick (drumstick 300 trees, 18 kg pods a tree, sell ₹60 per kg)</option>
          <option value="tendu_leaves">Tendu leaves (tendu leaves 40 collectors, 25 bundles a collector a day, 20 days, sell ₹8 per bundle)</option>
          <option value="clove_harvest">Clove (clove 200 trees, 4 kg dry clove a tree, sell ₹900 per kg)</option>
          <option value="cocoa_beans">Cocoa beans (cocoa 300 trees, 40 pods a tree, 35 gram dry beans a pod, sell ₹250 per kg)</option>
          <option value="mahua_flowers">Mahua flowers (mahua 30 collectors, 12 kg flowers a collector a day, 25 days, sell ₹40 per kg)</option>
          <option value="duck_eggs">Duck eggs (duck eggs 200 ducks, 0.8 eggs a duck a day, 90 days, sell ₹7 per egg)</option>
          <option value="spirulina">Spirulina (spirulina 10 tanks, 80 gram a tank a day, 60 days, sell ₹1200 per kg)</option>
          <option value="moringa_powder">Moringa powder (moringa 500 kg fresh leaves, 18 kg powder per 100 kg, sell ₹400 per kg)</option>
          <option value="chironji">Chironji (chironji 1000 kg fruit, 8 kg kernels per 100 kg fruit, sell ₹900 per kg)</option>
          <option value="camel_milk">Camel milk (camel milk 20 camels, 5 litre a camel a day, 60 days, sell ₹80 per litre)</option>
          <option value="regex">Test a text pattern (regex)</option>
        </select>
        <select name="mode" aria-label="How">
          <option value="title">Title Case</option>
          <option value="upper">UPPER</option>
          <option value="lower">lower</option>
          <option value="sentence">Sentence case</option>
          <option value="sort_unique">Sort lines, remove repeats</option>
          <option value="sort">Sort lines</option>
          <option value="unique">Remove repeated lines</option>
          <option value="remove_blank">Remove blank lines</option>
          <option value="base64">Base64</option>
          <option value="url">Link (URL)</option>
          <option value="hex">Hex</option>
          <option value="sha256">SHA-256</option>
          <option value="sha1">SHA-1</option>
          <option value="md5">MD5</option>
          <option value="all">Emails, links &amp; phones</option>
          <option value="emails">Emails only</option>
          <option value="links">Links only</option>
          <option value="phones">Phone numbers only</option>
          <option value="i">Pattern: ignore capital/lower case</option>
          <option value="vtt">Subtitles: WebVTT (.vtt) instead</option>
          <option value="srt">Subtitles: .srt instead</option>
        </select>
        <button type="submit" class="btn-secondary btn-sm">Tidy text</button>
        <span data-ev-text-out role="status"></span>
      </div>
      <textarea name="text" rows="4" aria-label="Your text"
        placeholder="Paste text here"></textarea>
      <textarea name="other" rows="4" aria-label="Second text"
        placeholder="Second text (Compare), the pattern to test, or seconds to move subtitles (+2.5)"></textarea>
      <textarea data-ev-text-result rows="4" readonly aria-label="Text result"
        placeholder="Result appears here"></textarea>
    </form>

    <h5>Colour checker &amp; palette</h5>
    <form data-ev-colour class="calendar-io">
      <input type="color" name="picker" value="#b45309" aria-label="Pick a colour">
      <input type="text" name="colour" placeholder="#b45309" aria-label="Colour" maxlength="40">
      <input type="text" name="background" placeholder="On background #ffffff" aria-label="Background colour" maxlength="40">
      <button type="submit" class="btn-secondary btn-sm">Check colour</button>
      <span data-ev-colour-out role="status"></span>
    </form>

    <h5>Photo shrinker</h5>
    <form data-ev-image class="calendar-io">
      <input type="file" name="file" accept="image/*" aria-label="Photo" required>
      <select name="format" aria-label="Save as">
        <option value="jpg">JPG</option><option value="png">PNG</option>
        <option value="webp">WebP</option>
      </select>
      <input type="number" name="max_width" placeholder="Widest (pixels)" aria-label="Maximum width" step="1">
      <input type="number" name="target_kb" placeholder="Under size (KB, for forms)" aria-label="Target size in KB" step="1">
      <button type="submit" class="btn-primary btn-sm">Shrink &amp; download</button>
      <button type="button" class="btn-secondary btn-sm" data-ev-palette>Colours from this photo</button>
      <button type="button" class="btn-secondary btn-sm" data-ev-details>Check photo details</button>
      <span data-ev-image-out role="status"></span>
    </form>
    <p class="settings-hint">For form uploads that ask for a small photo.
      Location and camera details are removed; the photo is not stored.</p>

    <h5>Focus timer</h5>
    <div class="calendar-io" data-ev-focus>
      <select data-ev-focus-minutes aria-label="Focus minutes">
        <option value="5">5 minutes</option>
        <option value="15">15 minutes</option>
        <option value="25" selected>25 minutes focus</option>
        <option value="50">50 minutes</option>
      </select>
      <!-- P18-UI11: no aria-live here — it announced every second. -->
      <strong data-ev-focus-clock role="timer" aria-label="Time left">25:00</strong>
      <button type="button" class="btn-primary btn-sm" data-ev-focus-start>Start timer</button>
      <button type="button" class="btn-secondary btn-sm" data-ev-focus-reset aria-label="Reset timer: the focus timer">Reset timer</button>
      <span data-ev-focus-out role="status"></span>
    </div>
    <p class="settings-hint">A calm timer for one thing at a time. It beeps
      softly when the time is done; nothing is recorded.</p>`;
  container.appendChild(wrap);
  const fail = (err) => showToast(
    { type: 'error', title: 'Everyday tools', message: err.message });
  const $ = (sel) => wrap.querySelector(sel);

  // ---- PDF
  // P18-UI11: pages/angle only apply to some jobs — grey the rest out
  // so a beginner does not wonder what to type there.
  const pdfForm = $('[data-ev-pdf]');
  const syncPdfFields = () => {
    const op = pdfForm.elements.operation.value;
    pdfForm.elements.angle.disabled = op !== 'rotate';
    pdfForm.elements.angle.title = op === 'rotate' ? '' : 'Only used when you rotate pages';
    pdfForm.elements.pages.disabled = op === 'merge';
    pdfForm.elements.pages.title = op === 'merge' ? 'Merging uses every page' : '';
    pdfForm.elements.pages.placeholder = op === 'merge'
      ? 'All pages are merged' : 'Pages, e.g. 1,3-5 (blank = all)';
  };
  pdfForm.elements.operation.addEventListener('change', syncPdfFields);
  syncPdfFields();
  pdfForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    const release = guardSubmit(e);
    if (!release) return;
    const out = $('[data-ev-pdf-out]');
    const form = new FormData(e.target);
    out.textContent = 'Working…';
    try {
      const response = await apiPostForm('/everyday/pdf', form);
      const blob = await response.blob();
      // RAQ judge: an empty reply is not a download.
      if (!blob.size) throw new Error(
        'The PDF came back empty, so nothing was downloaded. '
        + 'Try again, or choose a different PDF.');
      // RAY-D: a 200 error page saved as sangam-pdf.pdf.
      if (blob.type.startsWith('text/html')
          || blob.type.startsWith('application/json')
          || blob.type.startsWith('text/json')
          || /\+json(;|$)/.test(blob.type)
          || blob.type.startsWith('application/problem+json')
          || blob.type.startsWith('application/problem+xml')
          || blob.type.startsWith('application/xhtml+xml')
          || blob.type.startsWith('application/xml')
          || blob.type.startsWith('text/xml')
          || /\+xml(;|$)/.test(blob.type)) {
        throw new Error('The PDF came back as an error page, so nothing was downloaded. Sign in again, then retry.');
      }
      const pages = response.headers.get('X-Sangam-Pages');
      const before = Number(response.headers.get('X-Sangam-Size-Before') || 0);
      const after = Number(response.headers.get('X-Sangam-Size-After') || blob.size);
      downloadBlob(blob, 'sangam-pdf.pdf');
      out.textContent = form.get('operation') === 'compress' && after >= before
        ? 'It was already as small as it gets — original downloaded.'
        : `Done: ${pages} ${pages === 1 ? 'page' : 'pages'}, downloaded.`;
    } catch (err) { out.textContent = err.message; } finally { release(); }
  });
  pdfForm.addEventListener('change', () => { $('[data-ev-pdf-out]').textContent = ''; });

  // ---- Format
  $('[data-ev-format]').addEventListener('submit', async (e) => {
    e.preventDefault();
    const release = guardSubmit(e);
    if (!release) return;
    const form = new FormData(e.target);
    const out = $('[data-ev-format-out]');
    try {
      if (!String(form.get('text') || '').trim()) {
        out.textContent = 'Paste the data first.';
        markInvalid(e.target.elements.text);
        return;
      }
      const data = await apiPost('/everyday/format', {
        kind: form.get('kind'), action: form.get('action'),
        text: form.get('text'),
      }).then(jsonOrThrow);
      if (data.ok) {
        const result = $('[data-ev-format-result]');
        result.value = data.output || '';
        delete result.dataset.stale;
        out.textContent = data.note || 'Done.';
      } else {
        out.textContent = data.error;
      }
    } catch (err) { out.textContent = err.message; } finally { release(); }
  });
  // Editing after a run makes the result stale; copying it as if
  // current would quietly copy the wrong data.
  $('[data-ev-format]').addEventListener('input', (event) => {
    if (event.target.hasAttribute('data-ev-format-result')) return;
    const result = $('[data-ev-format-result]');
    if (result.value && !result.dataset.stale) {
      result.dataset.stale = '1';
      $('[data-ev-format-out]').textContent = 'Changed since the last run — tidy or check again before copying.';
    }
  });
  $('[data-ev-format-copy]').addEventListener('click', async (event) => {
    const result = $('[data-ev-format-result]');
    const value = result.value;
    const out = $('[data-ev-format-out]');
    if (!value) { out.textContent = 'Nothing to copy yet — tidy or check something first.'; return; }
    if (result.dataset.stale) {
      out.textContent = 'That result is from before your edit — tidy or check again, then copy.';
      return;
    }
    void onceBtn(event.currentTarget, async () => {
    try {
      await copyTextToClipboard(value);
      out.textContent = 'Result copied.';
    } catch { out.textContent = 'Copy did not work here — select the result and copy it.'; }
    });
  });

  // ---- Password
  $('[data-ev-password]').addEventListener('submit', async (e) => {
    e.preventDefault();
    const release = guardSubmit(e);
    if (!release) return;
    const form = new FormData(e.target);
    try {
      const length = Number(form.get('length'));
      if (!Number.isInteger(length) || length < 8 || length > 128) {
        $('[data-ev-password-note]').textContent = 'Length must be a whole number, 8 to 128.';
        markInvalid(e.target.elements.length);
        return;
      }
      const data = await apiPost('/everyday/password', {
        length: Number(form.get('length') || 16),
        symbols: form.get('symbols') === 'on',
        avoid_ambiguous: form.get('avoid_ambiguous') === 'on',
      }).then(jsonOrThrow);
      const out = $('[data-ev-password-out]');
      out.value = data.password;
      // FIX49-C: a fresh password starts hidden again, even if the
      // last one was shown — shoulder-surfing is the default risk.
      out.type = 'password';
      const showBtn = $('[data-ev-password-show]');
      showBtn.textContent = 'Show';
      showBtn.setAttribute('aria-pressed', 'false');
      const bits = Math.round(data.entropy_bits);
      $('[data-ev-password-note]').textContent =
        `${bits >= 80 ? 'Very strong' : bits >= 60 ? 'Strong' : 'Fair'} `
        + `password (about ${bits} bits of strength).`;
    } catch (err) { fail(err); } finally { release(); }
  });
  addPasswordShowHide($('[name="qr_password"]'), 'Wi-Fi password');
  $('[data-ev-password-show]').addEventListener('click', (event) => {
    const out = $('[data-ev-password-out]');
    const show = out.type === 'password';
    out.type = show ? 'text' : 'password';
    event.currentTarget.textContent = show ? 'Hide' : 'Show';
    event.currentTarget.setAttribute('aria-pressed', String(show));
  });
  $('[data-ev-password-copy]').addEventListener('click', async (event) => {
    const value = $('[data-ev-password-out]').value;
    const note = $('[data-ev-password-note]');
    if (!value) { note.textContent = 'Make a password first, then copy it.'; return; }
    await onceBtn(event.currentTarget, async () => {
    try {
      await copyTextToClipboard(value);
      note.textContent = 'Password copied. Paste it into your password manager.';
    } catch { note.textContent = 'Copy did not work here — press Show, select the password and copy it.'; }
    });
  });

  // ---- QR (client-side; the text never leaves the device)
  $('[data-ev-qr]').addEventListener('submit', async (e) => {
    e.preventDefault();
    const release = guardSubmit(e);
    if (!release) return;
    const form = new FormData(e.target);
    const out = $('[data-ev-qr-out]');
    try {
    let payload = String(form.get('qr_text') || '');
    if (!payload.trim()) {
      out.textContent = form.get('qr_kind') === 'wifi'
        ? 'Type the Wi-Fi name first.' : 'Type the text or link first.';
      markInvalid(e.target.elements.qr_text);
      return;
    }
    payload = payload.trim();
    if (form.get('qr_kind') === 'wifi') {
      const esc = (s) => String(s).replace(/([\\;,:"])/g, '\\$1');
      const password = String(form.get('qr_password') || '');
      payload = `WIFI:T:${password ? 'WPA' : 'nopass'};S:${esc(payload)};`
        + (password ? `P:${esc(password)};` : '') + ';';
    }
    const ok = await ensureQrLibrary();
    const canvas = $('[data-ev-qr-canvas]');
    if (ok && window.SangamQR?.drawToCanvas(canvas, payload, 4)) {
      canvas.dataset.evQrReady = '1';
      canvas.setAttribute('aria-label',
        `QR code for ${form.get('qr_kind') === 'wifi' ? 'joining Wi-Fi' : payload}`);
      out.textContent = 'Scan it with a phone camera.';
    } else {
      delete canvas.dataset.evQrReady;
      out.textContent = 'That text is too long for a QR code, or the '
        + 'QR maker could not load.';
    }
    } finally { release(); }
  });
  // Editing the text after making a code must not leave Download
  // saving the old code as if it were the new one.
  $('[data-ev-qr]').addEventListener('input', () => {
    const canvas = $('[data-ev-qr-canvas]');
    if (canvas.dataset.evQrReady) {
      delete canvas.dataset.evQrReady;
      canvas.setAttribute('aria-label', 'QR code is out of date. Make it again.');
      $('[data-ev-qr-out]').textContent = 'Changed — make the QR code again before downloading.';
    }
  });
  $('[data-ev-qr-download]').addEventListener('click', () => {
    const canvas = $('[data-ev-qr-canvas]');
    // P18-UI11: downloading before making one saved a blank picture.
    if (!canvas.dataset.evQrReady) {
      $('[data-ev-qr-out]').textContent = 'Make the QR code first, then download it.';
      return;
    }
    canvas.toBlob(
      (blob) => { if (blob) downloadBlob(blob, 'qr-code.png'); });
  });

  // ---- Split a bill
  $('[data-ev-split]').addEventListener('submit', async (e) => {
    e.preventDefault();
    const release = guardSubmit(e);
    if (!release) return;
    const form = new FormData(e.target);
    const people = String(form.get('people') || '')
      .split(',').map((s) => s.trim()).filter(Boolean);
    const expenses = [];
    const skipped = [];
    for (const line of String(form.get('expenses') || '').split('\n')) {
      if (!line.trim()) continue;
      const match = line.trim().match(/^(.+?)\s+([\d.]+)(?:\s+for\s+(.+))?$/i);
      // P18-UI11: a line that does not parse used to vanish, so the
      // total was quietly wrong. Name it instead.
      if (!match) { skipped.push(line.trim()); continue; }
      expenses.push({
        payer: match[1].trim(), amount: Number(match[2]),
        among: match[3]
          ? match[3].split(',').map((s) => s.trim()).filter(Boolean)
          : people,
      });
    }
    const out = $('[data-ev-split-out]');
    try {
      if (people.length < 2) {
        out.textContent = 'Name at least two people, separated by commas.';
        markInvalid(e.target.elements.people);
        return;
      }
      if (!expenses.length) {
        // RO-C: every line unreadable used to fall through to
        // the server's "Add at least one expense" even though
        // the person had written expenses — name the lines.
        out.textContent = skipped.length
          ? `No expense could be read: ${skipped.map((s) => `"${s}"`).join(', ')}. Write each as: Name amount, like Asha 900.`
          : 'Add at least one expense, like: Asha 900.';
        markInvalid(e.target.elements.expenses);
        return;
      }
      const data = await apiPost('/everyday/split',
        { people, expenses }).then(jsonOrThrow);
      out.textContent = `Total ${data.currency} ${plainMoney(data.total)}.`
        + (skipped.length
          ? ` ${skipped.length} ${skipped.length === 1 ? 'line' : 'lines'} could not be read and ${skipped.length === 1 ? 'was' : 'were'} left out: `
            + skipped.map((s) => `"${s}"`).join(', ')
            + '. Write each as: Name amount.' : '');
      $('[data-ev-split-result]').innerHTML = data.transfers.length
        ? `<ul>${data.transfers.map((t) =>
          `<li>${escapeHtml(t.from)} pays ${escapeHtml(t.to)} `
          + `${escapeHtml(data.currency)} ${plainMoney(t.amount)}</li>`).join('')}</ul>`
        : '<p class="settings-hint">All even — nobody owes anything.</p>';
    } catch (err) { out.textContent = err.message; } finally { release(); }
  });
  $('[data-ev-split]').addEventListener('input', () => {
    if ($('[data-ev-split-result]').innerHTML) {
      $('[data-ev-split-out]').textContent = 'Changed since the last working-out — work it out again.';
      $('[data-ev-split-result]').innerHTML = '';
    }
  });

  // ---- Habits
  const habitsEl = $('[data-ev-habits]');
  let habitsSeq = 0;
  const renameDisarms = new Map();
  async function loadHabits() {
    const seq = ++habitsSeq;
    try {
      const data = await apiGet(
        `/everyday/habits?today=${localToday()}`).then(jsonOrThrow);
      if (!wrap.isConnected || seq !== habitsSeq) return;
      // RX-C: a list reload (tick, add, delete) used to destroy an
      // open rename form and its typed words; carry it over.
      const openRenames = [...habitsEl.querySelectorAll(
        '[data-ev-habit-rename-form]')];
      habitsEl.innerHTML = data.habits.length
        ? `<ul>${data.habits.map((habit) => `<li>
            <button type="button" class="btn-secondary btn-sm"
              data-ev-habit-check="${escapeHtml(habit.id)}"
              aria-pressed="${habit.checked_today ? 'true' : 'false'}"
              aria-label="Tick ${escapeHtml(habit.title)} for today">
              ${habit.checked_today ? 'Done today ✓' : 'Tick today'}</button>
            ${escapeHtml(habit.title)} · ${habit.streak} day streak
            · <span role="img" aria-label="Last 7 days: ${habit.last7.filter(Boolean).length} of 7 done">last 7 days <span aria-hidden="true">${habit.last7.map((d) => (d ? '●' : '○')).join(' ')}</span></span>
            <button type="button" class="btn-secondary btn-sm"
              data-ev-habit-rename="${escapeHtml(habit.id)}"
              data-habit-title="${escapeHtml(habit.title)}"
              aria-label="Rename habit ${escapeHtml(habit.title)}">Rename</button>
            <button type="button" class="btn-secondary btn-sm"
              data-ev-habit-del="${escapeHtml(habit.id)}"
              aria-label="Delete habit ${escapeHtml(habit.title)}">Delete</button>
          </li>`).join('')}</ul>${data.has_more
            // RAM judge: the API states the exact total beside
            // its cap (RAM-E); the screen must name the cut.
            ? `<p class="settings-hint">Showing ${data.habits.length} of ${data.total} habits.</p>`
            : ''}`
        : '<p class="settings-hint">No habits yet. Add one small thing '
          + 'you want to do daily.</p>';
      habitsEl.querySelectorAll('[data-ev-habit-check]').forEach((btn) => {
        btn.addEventListener('click', () => {
          // Check is a toggle: a double-click ticked, then
          // un-ticked, looking like nothing happened.
          void onceBtn(btn, async () => {
            try {
              await apiPost(
                `/everyday/habits/${btn.dataset.evHabitCheck}/check`,
                { day: localToday() }).then(jsonOrThrow);
              await loadHabits();
            } catch (err) { fail(err); }
          });
        });
      });
      habitsEl.querySelectorAll('[data-ev-habit-rename]').forEach((btn) => {
        btn.addEventListener('click', () => {
          // G3: rename in place — streak and tick history stay.
          const row = btn.closest('li');
          if (!row || row.querySelector('[data-ev-habit-rename-form]')) return;
          const form = document.createElement('form');
          form.className = 'calendar-io';
          form.setAttribute('data-ev-habit-rename-form', '');
          form.innerHTML = `<input type="text" name="title" required maxlength="120"
              aria-label="New habit name" value="${escapeHtml(btn.dataset.habitTitle || '')}">
            <button type="submit" class="btn-primary btn-sm">Save name</button>
            <button type="button" class="btn-secondary btn-sm"
              data-ev-habit-rename-cancel>Cancel</button>
            <span role="status"></span>`;
          form.dataset.habitId = btn.dataset.evHabitRename;
          row.appendChild(form);
          const baseline = inlineFormWords(form);
          const closeRename = () => {
            renameDisarms.get(btn.dataset.evHabitRename)?.();
            renameDisarms.delete(btn.dataset.evHabitRename);
            form.remove();
            habitsEl.querySelector(
              `[data-ev-habit-rename="${CSS.escape(btn.dataset.evHabitRename)}"]`)
              ?.focus();
          };
          const cancelRename = async (rearm) => {
            if (form.dataset.busy) { rearm?.(); return; }
            if (await confirmDiscardInline(form, baseline, 'habit name')) {
              closeRename();
            } else if (form.isConnected) rearm?.();
          };
          renameDisarms.set(btn.dataset.evHabitRename,
            armInlineBack(form, cancelRename));
          form.elements.title.focus();
          form.elements.title.select();
          form.querySelector('[data-ev-habit-rename-cancel]')
            .addEventListener('click', () => void cancelRename(null));
          form.addEventListener('submit', async (e) => {
            e.preventDefault();
            const release = guardSubmit(e);
            if (!release) return;
            try {
              const title = form.elements.title.value.trim();
              if (!title) {
                form.querySelector('[role="status"]').textContent =
                  'Name the habit first.';
                markInvalid(form.elements.title);
                return;
              }
              const saved = await apiPatch(
                `/everyday/habits/${btn.dataset.evHabitRename}?today=${localToday()}`,
                { title }).then(jsonOrThrow);
              showToast({ type: 'success', title: 'Habit renamed',
                message: 'Your streak and tick history stayed.',
                ...undoAction(saved.undo_journal_id, loadHabits) });
              renameDisarms.get(btn.dataset.evHabitRename)?.();
              renameDisarms.delete(btn.dataset.evHabitRename);
              form.remove();
              await loadHabits();
              habitsEl.querySelector(
                `[data-ev-habit-rename="${CSS.escape(btn.dataset.evHabitRename)}"]`)?.focus();
            } catch (err) {
              form.querySelector('[role="status"]').textContent = err.message;
            } finally { release(); }
          });
        });
      });
      habitsEl.querySelectorAll('[data-ev-habit-del]').forEach((btn) => {
        btn.addEventListener('click', () => {
          void onceBtn(btn, async () => {
            const name = btn.getAttribute('aria-label')?.replace(/^Delete habit /, '') || 'this habit';
            if (!await showConfirmDialog({
              title: 'Delete this habit?',
              message: `"${name}" and its tick history will be removed. You can undo straight after deleting.`,
              confirmLabel: 'Delete',
            })) return;
            try {
              const deleted = await apiDelete(
                `/everyday/habits/${btn.dataset.evHabitDel}`)
                .then(jsonOrThrow);
              await loadHabits();
              (habitsEl.querySelector('[data-ev-habit-del]')
                || $('[data-ev-habit-add]').elements.title)?.focus();
              // RJ-F: the delete journals an undo (habit + ticks);
              // offer it like life entries already do.
              showToast({ type: 'success', title: 'Habit deleted',
                message: deleted.undo_journal_id
                  ? 'Undo brings it back with its tick history.'
                  : 'It was too large to keep an undo copy.',
                ...(deleted.undo_journal_id ? { action: {
                  label: 'Undo', run: async () => {
                    try {
                      const result = await apiPost(
                        `/undo/${encodeURIComponent(deleted.undo_journal_id)}`,
                        {}).then(jsonOrThrow);
                      showToast({ type: 'success', title: 'Undone',
                        message: result.message || '' });
                      await loadHabits();
                    } catch (err) {
                      showToast({ type: 'error',
                        title: 'Could not undo', message: err.message });
                    }
                  } } } : {}) });
            } catch (err) { fail(err); }
          });
        });
      });
      for (const form of openRenames) {
        const row = habitsEl.querySelector(
          `[data-ev-habit-rename="${CSS.escape(form.dataset.habitId || '')}"]`)
          ?.closest('li');
        if (row) row.appendChild(form);
        else {
          renameDisarms.get(form.dataset.habitId)?.();
          renameDisarms.delete(form.dataset.habitId);
        }
      }
    } catch (err) {
      if (!wrap.isConnected || seq !== habitsSeq) return;
      renameDisarms.forEach((disarm) => disarm());
      renameDisarms.clear();
      habitsEl.innerHTML = `<p class="settings-hint" role="alert">Could not load habits: `
        + `${escapeHtml(err.message)}</p>`
        + '<button type="button" class="btn-secondary btn-sm" data-ev-habits-retry>Try again</button>';
      habitsEl.querySelector('[data-ev-habits-retry]')
        ?.addEventListener('click', (event) => {
          void onceBtn(event.currentTarget, loadHabits);
        });
    }
  }
  wireFormDraft($('[data-ev-habit-add]'), 'habit-add');
  $('[data-ev-habit-add]').addEventListener('submit', async (e) => {
    e.preventDefault();
    const release = guardSubmit(e);
    if (!release) return;
    try {
      const habitTitleInput = e.target.elements.title;
      if (!habitTitleInput.value.trim()) {
        showToast({ type: 'error', title: 'Everyday tools', message: 'Name the habit first.' });
        markInvalid(habitTitleInput);
        return;
      }
      const submittedHabit = habitTitleInput.value;
      await apiPost('/everyday/habits',
        { title: habitTitleInput.value.trim() }).then(jsonOrThrow);
      if (habitTitleInput.value === submittedHabit) {
        e.target.reset();
      } else {
        showToast({ type: 'info', title: 'Kept what you typed while saving',
          message: 'It is still in the habit box, not added yet.' });
      }
      await loadHabits();
      habitTitleInput.focus();
    } catch (err) { fail(err); } finally { release(); }
  });
  loadHabits();


  // ---- P18: money / dates / text / colour / photo (stateless)
  $('[data-ev-money]').addEventListener('submit', async (e) => {
    e.preventDefault();
    const release = guardSubmit(e);
    if (!release) return;
    const form = new FormData(e.target);
    const out = $('[data-ev-money-out]');
    try {
      const action = form.get('money_action');
      const rateInput = e.target.elements.rate_percent;
      const monthsInput = e.target.elements.months;
      const exchangeInput = e.target.elements.rate;
      // Blank used to become 0% / 12 months / rate 0 silently, so
      // the answer looked real but was for numbers nobody entered.
      if (['loan', 'sip', 'interest', 'gst_add', 'gst_remove', 'discount'].includes(action)
          && !String(form.get('rate_percent') || '').trim()) {
        out.textContent = 'Enter the rate % a year (0 is allowed if you type it).';
        markInvalid(rateInput);
        return;
      }
      if (['loan', 'sip'].includes(action)
          && !String(form.get('months') || '').trim()) {
        out.textContent = 'Enter how many months.';
        markInvalid(monthsInput);
        return;
      }
      if (action === 'currency' && !(Number(form.get('rate')) > 0)) {
        out.textContent = 'Enter the exchange rate yourself — Sangam has no live rate feed.';
        markInvalid(exchangeInput);
        return;
      }
      const data = await apiPost('/everyday/money', {
        action,
        amount: Number(form.get('amount') || 0),
        rate_percent: Number(form.get('rate_percent') || 0),
        months: Number(form.get('months') || 12),
        rate: Number(form.get('rate') || 0),
      }).then(jsonOrThrow);
      out.textContent = data.monthly_payment != null
        ? `Pay ${plainMoney(data.monthly_payment)} a month for ${data.months} months `
          + `(total ${plainMoney(data.total_paid)}, interest ${plainMoney(data.total_interest)}).`
        : `Result: ${plainMoney(data.total)}`
          + (data.tax != null ? ` (tax ${plainMoney(data.tax)})` : '')
          + (data.saved != null ? ` (you save ${plainMoney(data.saved)})` : '')
          + (data.note ? ` ${data.note}` : '');
    } catch (err) { out.textContent = err.message; } finally { release(); }
  });
  $('[data-ev-money]').addEventListener('input', () => {
    $('[data-ev-money-out]').textContent = '';
  });

  $('[data-ev-dates]').addEventListener('submit', async (e) => {
    e.preventDefault();
    const release = guardSubmit(e);
    if (!release) return;
    const form = new FormData(e.target);
    const out = $('[data-ev-dates-out]');
    try {
      if (form.get('date_action') === 'between' && !form.get('end')) {
        out.textContent = 'Pick the end date too.';
        markInvalid(e.target.elements.end);
        return;
      }
      if (form.get('date_action') !== 'between'
          && !String(form.get('days') || '').trim()) {
        out.textContent = 'Enter how many days to add (0 is allowed if you type it).';
        markInvalid(e.target.elements.days);
        return;
      }
      const data = await apiPost('/everyday/dates', {
        action: form.get('date_action'), start: form.get('start'),
        end: form.get('end') || '', days: Number(form.get('days') || 0),
      }).then(jsonOrThrow);
      out.textContent = data.result
        ? `${data.result} (${data.weekday}).`
        : `${data.days} days (${data.weeks} weeks, ${data.extra_days} extra; `
          + `${data.working_days} working days)`
          + (data.age ? `; age ${data.age.years} years, ${data.age.months} `
            + `months, ${data.age.days} days.` : '.');
    } catch (err) { out.textContent = err.message; } finally { release(); }
  });
  $('[data-ev-dates]').addEventListener('input', () => {
    $('[data-ev-dates-out]').textContent = '';
  });

  $('[data-ev-text]').addEventListener('submit', async (e) => {
    e.preventDefault();
    const release = guardSubmit(e);
    if (!release) return;
    const form = new FormData(e.target);
    const out = $('[data-ev-text-out]');
    try {
      if (!String(form.get('text') || '').trim()) {
        out.textContent = 'Paste your text first.';
        markInvalid(e.target.elements.text);
        return;
      }
      if (['compare', 'regex', 'subtitle_shift'].includes(form.get('text_action'))
          && !String(form.get('other') || '').trim()) {
        out.textContent = form.get('text_action') === 'compare'
          ? 'Paste the second text to compare with.'
          : form.get('text_action') === 'regex'
            ? 'Type the pattern to test in the second box.'
            : 'Type how many seconds to move subtitles in the second box.';
        markInvalid(e.target.elements.other);
        return;
      }
      const data = await apiPost('/everyday/text', {
        action: form.get('text_action'), text: form.get('text'),
        mode: form.get('mode'), other: form.get('other') || '',
      }).then(jsonOrThrow);
      if (data.output != null) {
        const result = $('[data-ev-text-result]');
        result.value = data.output;
        delete result.dataset.stale;
        out.textContent = data.note || 'Done.';
      } else {
        out.textContent = `${data.words} words, ${data.characters} characters, `
          + `${data.sentences} sentences, about ${data.reading_minutes} `
          + 'minutes to read.'
          + (data.reading_ease != null
            ? ` Reading ease ${data.reading_ease}/100 — ${data.readability}`
            : '');
      }
    } catch (err) { out.textContent = err.message; } finally { release(); }
  });
  $('[data-ev-text]').addEventListener('input', (event) => {
    if (event.target.hasAttribute('data-ev-text-result')) return;
    const result = $('[data-ev-text-result]');
    if (result.value && !result.dataset.stale) {
      result.dataset.stale = '1';
      $('[data-ev-text-out]').textContent = 'Changed since the last run — tidy the text again.';
    }
  });

  $('[data-ev-colour]').addEventListener('submit', async (e) => {
    e.preventDefault();
    const release = guardSubmit(e);
    if (!release) return;
    const form = new FormData(e.target);
    const out = $('[data-ev-colour-out]');
    try {
      const data = await apiPost('/everyday/colour', {
        colour: form.get('colour') || form.get('picker'),
        background: form.get('background') || '#ffffff',
      }).then(jsonOrThrow);
      const pal = data.palette || {};
      out.textContent = `${data.hex} · ${data.rgb} · ${data.hsl} · contrast `
        + `${data.contrast}:1 on ${data.background} — `
        + (data.passes_aa ? 'readable (passes AA).'
          : data.passes_aa_large ? 'only for large headings.'
          : 'too faint to read.')
        + (data.gradient
          ? ` Steps to the background: ${data.gradient.join(' ')}.`
          : '')
        + (data.colour_vision
          ? ` With red-green colour vision differences it reads `
            + `${data.colour_vision.deuteranopia.contrast}:1 `
            + `(${data.colour_vision.deuteranopia.readable
              ? 'still readable' : 'hard to tell apart'}).`
          : '')
        + (pal.complementary
          ? ` Colours that go with it: opposite ${pal.complementary}, `
            + `neighbours ${(pal.analogous || []).join(' ')}, `
            + `tints ${(pal.tints || []).join(' ')}, `
            + `shades ${(pal.shades || []).join(' ')}. `
            + `Best text on it: ${data.best_text_colour} `
            + `(${data.best_text_contrast}:1).`
          : '');
    } catch (err) { out.textContent = err.message; } finally { release(); }
  });
  $('[data-ev-colour]').addEventListener('input', () => {
    $('[data-ev-colour-out]').textContent = '';
  });

  $('[data-ev-image]').addEventListener('submit', async (e) => {
    e.preventDefault();
    const release = guardSubmit(e);
    if (!release) return;
    const out = $('[data-ev-image-out]');
    out.textContent = 'Working…';
    try {
      const response = await apiPostForm(
        '/everyday/image', new FormData(e.target));
      const blob = await response.blob();
      // RAQ judge: an empty reply is not a download.
      if (!blob.size) throw new Error(
        'The photo came back empty, so nothing was downloaded. '
        + 'Try again, or choose a different photo.');
      // RAY-D: a 200 error page was named sangam-photo.jpg.
      if (!blob.type.startsWith('image/')) throw new Error(
        'The photo came back as an error page, so nothing was downloaded. Sign in again, then retry.');
      const ext = { 'image/jpeg': 'jpg', 'image/png': 'png',
        'image/webp': 'webp' }[blob.type] || 'jpg';
      downloadBlob(blob, `sangam-photo.${ext}`);
      const kb = Math.max(1, Math.round(blob.size / 1024));
      out.textContent = response.headers.get('X-Sangam-Under-Target') === '1'
        ? `Done: ${kb} KB, downloaded.`
        : `Done: ${kb} KB, downloaded.`;
    } catch (err) { out.textContent = err.message; } finally { release(); }
  });
  $('[data-ev-image]').addEventListener('change', () => {
    $('[data-ev-image-out]').textContent = '';
  });

  // P21-CREATIVE-EVERYDAY: main colours of the chosen photo, for
  // matching a poster/design to it. Same stateless upload, JSON back.
  $('[data-ev-palette]').addEventListener('click', (event) => {
    void onceBtn(event.currentTarget, async () => {
    const out = $('[data-ev-image-out]');
    const fileInput = $('[data-ev-image]').elements.file;
    const file = fileInput.files?.[0];
    if (!file) {
      out.textContent = 'Choose a photo first.';
      markInvalid(fileInput);
      return;
    }
    out.textContent = 'Picking colours…';
    try {
      const form = new FormData();
      form.append('file', file);
      form.append('job', 'palette');
      const data = await apiPostForm('/everyday/image', form)
        .then(jsonOrThrow);
      out.textContent = 'Colours from this photo: '
        + data.colours.map((c) => `${c.hex} (${c.share_percent}%)`)
          .join(' · ') + '. The photo was not stored.';
    } catch (err) { out.textContent = err.message; }
    });
  });

  // P22-CREATIVE-EVERYDAY: check hidden photo details before
  // sharing. Presence only — the values are never shown or stored.
  $('[data-ev-details]').addEventListener('click', (event) => {
    void onceBtn(event.currentTarget, async () => {
    const out = $('[data-ev-image-out]');
    const fileInput = $('[data-ev-image]').elements.file;
    const file = fileInput.files?.[0];
    if (!file) {
      out.textContent = 'Choose a photo first.';
      markInvalid(fileInput);
      return;
    }
    out.textContent = 'Checking photo…';
    try {
      const form = new FormData();
      form.append('file', file);
      form.append('job', 'details');
      const data = await apiPostForm('/everyday/image', form)
        .then(jsonOrThrow);
      out.textContent = `${data.format} photo, ${data.width}×`
        + `${data.height}, ${Math.max(1, Math.round(data.size_bytes / 1024))} KB. `
        + data.note;
    } catch (err) { out.textContent = err.message; }
    });
  });

  // ---- Focus timer (client-side only)
  const clock = $('[data-ev-focus-clock]');
  const startBtn = $('[data-ev-focus-start]');
  const minutesSel = $('[data-ev-focus-minutes]');
  let remaining = Number(minutesSel.value) * 60;
  let timer = null;
  const showClock = () => {
    clock.textContent = `${String(Math.floor(remaining / 60)).padStart(2, '0')}:`
      + `${String(remaining % 60).padStart(2, '0')}`;
  };
  const stopTimer = (label) => {
    if (timer) clearInterval(timer);
    timer = null;
    startBtn.textContent = label;
  };
  minutesSel.addEventListener('change', () => {
    stopTimer('Start timer');
    remaining = Number(minutesSel.value) * 60;
    showClock();
  });
  startBtn.addEventListener('click', () => {
    if (timer) { stopTimer('Resume timer'); return; }
    if (remaining <= 0) remaining = Number(minutesSel.value) * 60;
    startBtn.textContent = 'Pause timer';
    $('[data-ev-focus-out]').textContent = '';
    timer = setInterval(() => {
      if (!wrap.isConnected) { stopTimer('Start timer'); return; }
      remaining -= 1;
      showClock();
      if (remaining <= 0) {
        stopTimer('Start timer again');
        $('[data-ev-focus-out]').textContent =
          'Time done. Take a short break.';
        try {
          const ctx = new (window.AudioContext
            || window.webkitAudioContext)();
          const osc = ctx.createOscillator();
          osc.frequency.value = 660;
          osc.connect(ctx.destination);
          osc.start();
          osc.stop(ctx.currentTime + 0.6);
        } catch { /* sound is a nicety, never an error */ }
      }
    }, 1000);
  });
  $('[data-ev-focus-reset]').addEventListener('click', () => {
    stopTimer('Start timer');
    remaining = Number(minutesSel.value) * 60;
    showClock();
  });
  showClock();
}
