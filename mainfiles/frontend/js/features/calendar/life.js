/**
 * Your lists & money (P8-LIFE-1) — private life data on the Calendar
 * page: reminders, money in/out you record yourself, shopping list,
 * saved places, health notes, plus a small calculator/converter.
 * Nothing here connects to a bank, shop or health service.
 */
import { apiDelete, apiGet, apiPatch, apiPost } from '../../shared/http.js';
import { showToast } from '../../shared/toast.js';
import { escapeHtml, syncRovingTabStops } from '../../shared/utils.js';

const KINDS = [
  ['reminder', 'Reminder'], ['expense', 'Money out'], ['income', 'Money in'],
  ['shopping', 'Shopping'], ['place', 'Place'], ['health', 'Health note'],
];

async function jsonOrThrow(response) {
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.detail || `Request failed (${response.status})`);
  return data;
}

function entryLine(entry) {
  const bits = [escapeHtml(entry.title)];
  if (entry.amount != null) bits.push(`${escapeHtml(entry.currency)} ${entry.amount}`);
  if (entry.category) bits.push(escapeHtml(entry.category));
  if (entry.due_at) bits.push(`due ${escapeHtml(new Date(entry.due_at).toLocaleString())}`);
  if (entry.overdue) bits.push('<strong>overdue</strong>');
  return `<li>${entry.done ? '<s>' : ''}${bits.join(' · ')}${entry.done ? '</s>' : ''}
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
      <input type="datetime-local" name="due_at" aria-label="Due (reminders)">
      <button type="submit" class="btn-primary btn-sm">Add</button>
    </form>
    <div data-life-list></div>
    <form data-life-calc class="calendar-io">
      <input type="text" name="expression" placeholder="Calculator, e.g. (1200+300)/5"
        aria-label="Calculator expression" maxlength="200">
      <button type="submit" class="btn-secondary btn-sm">Calculate</button>
      <span data-life-calc-out role="status"></span>
    </form>
    <form data-life-convert class="calendar-io">
      <input type="number" name="value" placeholder="Value" aria-label="Value" step="any" required>
      <input type="text" name="from_unit" placeholder="From (km, kg, c…)" aria-label="From unit" required maxlength="8">
      <input type="text" name="to_unit" placeholder="To (mi, lb, f…)" aria-label="To unit" required maxlength="8">
      <button type="submit" class="btn-secondary btn-sm">Convert</button>
      <span data-life-convert-out role="status"></span>
    </form>
    <p><button type="button" class="btn-secondary btn-sm" data-life-export>Export my life data (JSON)</button>
    <button type="button" class="btn-secondary btn-sm" data-life-notify>Notify me about due reminders</button></p>`;
  container.appendChild(wrap);

  const summaryEl = wrap.querySelector('[data-life-summary]');
  const listEl = wrap.querySelector('[data-life-list]');
  const fail = (err) => showToast({ type: 'error', title: 'Your lists', message: err.message });

  async function load() {
    try {
      const [summary, data] = await Promise.all([
        apiGet('/life/summary').then(jsonOrThrow),
        apiGet('/life/entries?limit=100').then(jsonOrThrow),
      ]);
      if (!wrap.isConnected) return;
      const money = summary.month_money.map((b) =>
        `${escapeHtml(b.currency)} in ${b.income} · out ${b.expense} · net ${b.net}`).join('<br>');
      summaryEl.innerHTML = `<p class="settings-hint">
        ${summary.overdue_reminders.length} overdue · ${summary.due_soon_reminders.length} due this week ·
        ${summary.open_shopping.length} shopping items open${money ? `<br>This month: ${money}` : ''}</p>`;
      listEl.innerHTML = data.entries.length
        ? `<ul>${data.entries.map(entryLine).join('')}</ul>`
        : '<p class="settings-hint">Nothing here yet. Add a reminder, a shopping item, or money in/out above.</p>';
      syncRovingTabStops(listEl, '[data-life-action]');
      listEl.querySelectorAll('[data-life-done]').forEach((btn) => {
        btn.addEventListener('click', async () => {
          try {
            await apiPatch(`/life/entries/${btn.dataset.lifeDone}`,
              { done: btn.dataset.done === '1' }).then(jsonOrThrow);
            await load();
          } catch (err) { fail(err); }
        });
      });
      listEl.querySelectorAll('[data-life-del]').forEach((btn) => {
        btn.addEventListener('click', async () => {
          try {
            await apiDelete(`/life/entries/${btn.dataset.lifeDel}`).then(jsonOrThrow);
            await load();
          } catch (err) { fail(err); }
        });
      });
    } catch (err) {
      summaryEl.innerHTML = `<p class="settings-hint" role="alert">Could not load your lists: ${escapeHtml(err.message)}</p>
        <button type="button" class="btn-secondary btn-sm" data-life-retry>Try again</button>`;
      summaryEl.querySelector('[data-life-retry]')?.addEventListener('click', load);
    }
  }

  wrap.querySelector('[data-life-add]').addEventListener('submit', async (e) => {
    e.preventDefault();
    const form = new FormData(e.target);
    const amount = form.get('amount');
    try {
      await apiPost('/life/entries', {
        kind: form.get('kind'), title: form.get('title'),
        amount: amount === '' || amount === null ? null : Number(amount),
        category: form.get('category') || '',
        due_at: form.get('due_at') ? new Date(form.get('due_at')).toISOString() : null,
      }).then(jsonOrThrow);
      e.target.reset();
      await load();
    } catch (err) { fail(err); }
  });

  wrap.querySelector('[data-life-calc]').addEventListener('submit', async (e) => {
    e.preventDefault();
    const out = wrap.querySelector('[data-life-calc-out]');
    try {
      const data = await apiPost('/life/calculate',
        { expression: new FormData(e.target).get('expression') }).then(jsonOrThrow);
      out.textContent = `= ${data.result}`;
    } catch (err) { out.textContent = err.message; }
  });

  wrap.querySelector('[data-life-convert]').addEventListener('submit', async (e) => {
    e.preventDefault();
    const out = wrap.querySelector('[data-life-convert-out]');
    const form = new FormData(e.target);
    try {
      const data = await apiPost('/life/convert', {
        value: Number(form.get('value')),
        from_unit: form.get('from_unit'), to_unit: form.get('to_unit'),
      }).then(jsonOrThrow);
      out.textContent = `= ${data.result} ${data.to_unit}`;
    } catch (err) { out.textContent = err.message; }
  });

  wrap.querySelector('[data-life-export]').addEventListener('click', async () => {
    try {
      const data = await apiGet('/life/export').then(jsonOrThrow);
      const url = URL.createObjectURL(new Blob(
        [JSON.stringify(data, null, 2)], { type: 'application/json' }));
      const a = document.createElement('a');
      a.href = url; a.download = 'sangam-life-data.json'; a.click();
      URL.revokeObjectURL(url);
    } catch (err) { fail(err); }
  });

  wrap.querySelector('[data-life-notify]').addEventListener('click', async () => {
    try {
      const data = await apiPost('/life/reminders/notify-due', {}).then(jsonOrThrow);
      showToast({ type: 'success', title: 'Reminders',
        message: `${data.due} due, ${data.notified} new notification(s).` });
    } catch (err) { fail(err); }
  });

  await load();
}
