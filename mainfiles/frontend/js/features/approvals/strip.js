/**
 * Approval strip — Phase F P3-72 (#53 C1+C2+C12).
 *
 * Pending approvals stay visible wherever the user is: a strip under
 * the tab strip (not the sidebar — that stays minimal), fed by
 * GET /approvals/strip, pushed live over the run-event stream (P3-76)
 * with the 5s poll as fallback, so a
 * fresh approval appears without a manual Refresh. Allow / Deny /
 * Always act inline; multi-choice questions (up to 4) are answered
 * inline. The plan-usage pill renders only when a provider actually
 * exposes quota — unknown renders nothing, never an invented number.
 */
import { apiFetch } from '../../shared/http.js';
import { escapeHtml } from '../../shared/utils.js';
import { showToast } from '../../shared/toast.js';
import { onLiveEvent } from '../../shared/live_events.js';

console.log('[Module] approvals/strip.js loaded');

const POLL_MS = 5000; // same interval as the live run board
let wired = false;
let lastSignature = '';

async function postJson(url, body) {
  const res = await apiFetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body || {}),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || 'Something went wrong. Try again.');
  }
  return res.json().catch(() => ({}));
}

function questionHtml(item) {
  return (item.questions || []).map((q) => `
    <fieldset class="approval-question" data-question-id="${escapeHtml(q.id)}">
      <legend>${escapeHtml(q.question)}</legend>
      ${(q.options || []).map((option) => `
        <label class="approval-option">
          <input type="${q.multi_select ? 'checkbox' : 'radio'}"
            name="q-${escapeHtml(item.id)}-${escapeHtml(q.id)}"
            value="${escapeHtml(option)}">
          ${escapeHtml(option)}
        </label>`).join('')}
    </fieldset>`).join('');
}

function itemHtml(item) {
  const isQuestion = Array.isArray(item.questions) && item.questions.length;
  const title = isQuestion
    ? 'A run has questions for you'
    : `Approve ${escapeHtml(item.tool || 'tool call')}?`;
  const context = [
    item.run_title ? escapeHtml(item.run_title) : '',
    item.args_preview ? escapeHtml(item.args_preview) : '',
    item.summary?.reason ? escapeHtml(item.summary.reason) : '',
    item.summary?.stage ? `stage: ${escapeHtml(item.summary.stage)}` : '',
  ].filter(Boolean).join(' · ');
  const actions = isQuestion
    ? `<button class="btn-primary btn-sm" data-strip-answer>Send answers</button>`
    : `<button class="btn-primary btn-sm" data-strip-decide="allow">Allow</button>
       ${item.can_always ? '<button class="btn-secondary btn-sm" data-strip-always title="Allow this and always allow this tool (revoke in Agents, Approvals)">Always</button>' : ''}
       <button class="btn-secondary btn-sm" data-strip-decide="deny">Deny</button>`;
  return `
    <div class="approval-strip-item" data-strip-id="${escapeHtml(item.id)}"
         data-strip-source="${escapeHtml(item.source || 'inbox')}">
      <div class="approval-strip-main">
        <strong>${title}</strong>
        ${context ? `<span class="settings-hint">${context}</span>` : ''}
        ${isQuestion ? questionHtml(item) : ''}
      </div>
      <div class="approval-strip-actions">${actions}</div>
    </div>`;
}

async function decide(item, approved) {
  if (item.source === 'tray') {
    await postJson(`/agent/runtime/approvals/${encodeURIComponent(item.id)}/decide`,
      { approved, source: 'chat' });
  } else {
    await postJson(`/approvals/${encodeURIComponent(item.id)}/decide`, { approved });
  }
}

function wireItem(row, item, refresh) {
  row.querySelectorAll('[data-strip-decide]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      btn.disabled = true;
      try {
        await decide(item, btn.dataset.stripDecide === 'allow');
        showToast({ type: 'success', title: btn.dataset.stripDecide === 'allow' ? 'Allowed.' : 'Denied.' });
        await refresh(true);
      } catch (err) {
        showToast({ type: 'error', title: 'Could not decide', message: err?.message || String(err) });
        btn.disabled = false;
      }
    });
  });
  row.querySelector('[data-strip-always]')?.addEventListener('click', async (e) => {
    e.currentTarget.disabled = true;
    try {
      await postJson(`/approvals/${encodeURIComponent(item.id)}/always`, {});
      showToast({ type: 'success', title: `Always allowing ${item.tool}.`, message: 'Revoke any time in Agents, Approvals.' });
      await refresh(true);
    } catch (err) {
      showToast({ type: 'error', title: 'Could not set always-allow', message: err?.message || String(err) });
      e.currentTarget.disabled = false;
    }
  });
  row.querySelector('[data-strip-answer]')?.addEventListener('click', async (e) => {
    const answers = {};
    for (const q of item.questions || []) {
      answers[q.id] = [...row.querySelectorAll(
        `[data-question-id="${CSS.escape(q.id)}"] input:checked`)].map((i) => i.value);
    }
    e.currentTarget.disabled = true;
    try {
      await postJson(`/approvals/${encodeURIComponent(item.id)}/answer`, { answers });
      showToast({ type: 'success', title: 'Answers sent.' });
      await refresh(true);
    } catch (err) {
      showToast({ type: 'error', title: 'Could not send answers', message: err?.message || String(err) });
      e.currentTarget.disabled = false;
    }
  });
}

async function loadPlanPill(el) {
  try {
    const data = await (await apiFetch('/plan-usage')).json();
    const known = (data.providers || []).filter((p) => p.known);
    if (!known.length) { el.hidden = true; el.innerHTML = ''; return; }
    el.hidden = false;
    el.innerHTML = known.map((p) => {
      const quota = p.limit != null
        ? `${escapeHtml(String(p.used ?? '?'))}/${escapeHtml(String(p.limit))}`
        : `${escapeHtml(String(p.remaining ?? '?'))} left`;
      return `<span class="plan-pill" title="Requests counted by Sangam in the last hour, against its hourly cap">${escapeHtml(p.provider)} ${quota}</span>`;
    }).join('');
  } catch { el.hidden = true; }
}

export function initApprovalStrip() {
  if (wired) return;
  const strip = document.getElementById('approvalStrip');
  if (!strip) return;
  wired = true;
  const listEl = strip.querySelector('[data-approval-strip-list]');
  const pillEl = strip.querySelector('[data-plan-pill]');

  async function refresh(force = false) {
    if (document.hidden && !force) return;
    try {
      const data = await (await apiFetch('/approvals/strip')).json();
      const items = data.pending || [];
      const signature = items.map((i) => i.id).join(',');
      if (!force && signature === lastSignature) return;
      lastSignature = signature;
      strip.hidden = !items.length && pillEl.hidden;
      listEl.innerHTML = items.map(itemHtml).join('');
      listEl.querySelectorAll('[data-strip-id]').forEach((row, i) => {
        wireItem(row, items[i], refresh);
      });
    } catch { /* strip stays as-is; next poll retries */ }
  }

  // P3-76: push refresh on live events; the 5s poll below is fallback.
  onLiveEvent((event) => {
    if (event?.type === 'approvals_changed' || event?.type === 'run_transition'
        || event?.type === 'run_created' || event?.type === 'snapshot') {
      void refresh(true);
    }
  });
  void refresh(true);
  void loadPlanPill(pillEl).then(() => {
    if (!pillEl.hidden) strip.hidden = false;
  });
  window.setInterval(() => { void refresh(); }, POLL_MS);
  window.setInterval(() => { void loadPlanPill(pillEl); }, 60000);
}
