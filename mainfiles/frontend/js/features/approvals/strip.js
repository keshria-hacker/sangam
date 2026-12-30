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
import { escapeHtml, plainToolName, plainToolSubject } from '../../shared/utils.js';
import { showToast } from '../../shared/toast.js';
import { onLiveEvent } from '../../shared/live_events.js';
import { canAlwaysAllow, extractFileChange, fileChangePreviewHtml } from '../../shared/file_diff_preview.js';


const POLL_MS = 15000; // P39-MOBILE: live events push instantly; this poll is only a fallback (was 5s — 12 req/min on a phone forever)
const POLL_EMPTY_MS = 45000; // P47-UI40: nothing pending → 1.3 req/min fallback; live events still push instantly
let wired = false;
let lastSignature = '';
let stripEtag = null; // P40-PERF: conditional fallback poll
let planEtag = null;
let refreshInFlight = false; // P43-PERF: live-event bursts share one check
let refreshPending = false;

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
    : `Allow Sangam to ${escapeHtml(plainToolName(item.tool))}?`;
  // Q1-CALM: plain subject, not the raw argument preview.
  const subject = item.subject || plainToolSubject(item.args_preview);
  const context = [
    subject ? escapeHtml(subject) : '',
    item.run_title && item.run_title !== subject ? escapeHtml(item.run_title) : '',
    item.summary?.reason ? escapeHtml(item.summary.reason) : '',
    item.summary?.stage ? `stage: ${escapeHtml(item.summary.stage)}` : '',
  ].filter(Boolean).join(' · ');
  // Round Z Lane B: file write/edit/delete always asks — never
  // offer Always for it, even if a backend flag says otherwise.
  const mayAlways = canAlwaysAllow(item.tool, item.can_always);
  const actions = isQuestion
    ? `<button class="btn-primary btn-sm" data-strip-answer>Send answers</button>`
    : `<button class="btn-primary btn-sm" data-strip-decide="allow">Allow</button>
       ${mayAlways ? '<button class="btn-secondary btn-sm" data-strip-always title="Allow this and always allow this tool (revoke in Agents, Approvals)">Always</button>' : ''}
       <button class="btn-secondary btn-sm" data-strip-decide="deny">Deny</button>
       <button class="btn-secondary btn-sm" data-strip-voice title="${item.voice_sensitive
         ? 'This one needs your tap on Allow or Deny — voice alone cannot decide it'
         : 'Answer by voice: say yes or no'}">Answer by voice</button>`;
  return `
    <div class="approval-strip-item" data-strip-id="${escapeHtml(item.id)}"
         data-strip-source="${escapeHtml(item.source || 'inbox')}">
      <div class="approval-strip-main">
        <strong>${title}</strong>
        ${context ? `<span class="settings-hint">${context}</span>` : ''}
      ${isQuestion ? '' : fileChangePreviewHtml(item)}
      ${isQuestion ? '' : `<span class="settings-hint">Nothing runs until you allow it. Deny stops this step. ${mayAlways
        ? 'Allow is this one time; Always also allows future calls of this tool until you revoke it in Agents, Approvals — except recognised delete, publish, spend or send calls, which always ask.'
        : 'Allow covers this one call only — this kind always asks.'}${(item.tool === 'run_bash' || item.tool === 'execute_code')
        ? ' Commands and code are not confined to your shared folders — they run on this computer with your own permissions, so under Always an ordinary command can read or change files anywhere you can.'
        : ''}</span>`}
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

// One decision per approval: Allow/Deny/Always are siblings, so
// disabling only the clicked button let contradictory decisions
// both fire. Busy disables the whole row; failure re-enables it.
function setRowBusy(row, busy) {
  row.querySelectorAll('button, input').forEach((el) => { el.disabled = busy; });
  if (busy) row.dataset.stripBusy = '1'; else delete row.dataset.stripBusy;
}

function wireItem(row, item, refresh) {
  row.querySelectorAll('[data-strip-decide]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      if (row.dataset.stripBusy) return;
      setRowBusy(row, true);
      try {
        await decide(item, btn.dataset.stripDecide === 'allow');
        showToast({ type: 'success', title: btn.dataset.stripDecide === 'allow' ? 'Allowed.' : 'Denied.' });
        await refresh(true);
      } catch (err) {
        showToast({ type: 'error', title: 'Could not decide', message: err?.message || String(err) });
        setRowBusy(row, false);
      }
    });
  });
  row.querySelector('[data-strip-voice]')?.addEventListener('click', async () => {
    if (row.dataset.stripBusy) return;
    if (item.voice_sensitive) {
      showToast({ type: 'info', title: 'This one needs your tap',
        message: 'Voice alone cannot decide it. Tap Allow or Deny on the card.' });
      return;
    }
    const { dictateOnce } = await import('../voice/controller.js');
    // FIX6-CHAT: only promise listening once it really started.
    const started = dictateOnce(async (transcript) => {
      if (row.dataset.stripBusy) return;
      setRowBusy(row, true);
      try {
        const data = await postJson('/voice/approval-decision',
          { approval_id: item.id, transcript });
        showToast({ type: data.applied ? 'success' : 'info',
          title: data.message || (data.applied ? 'Decided.' : 'Not decided.') });
        await refresh(true);
      } catch (err) {
        showToast({ type: 'error', title: 'Could not decide by voice',
          message: err?.message || String(err) });
      } finally {
        setRowBusy(row, false);
      }
    });
    if (started) {
      showToast({ type: 'info', title: 'Listening — say yes or no',
        message: 'Tap Answer by voice again when you have finished speaking.' });
    }
  });
  row.querySelector('[data-strip-always]')?.addEventListener('click', async () => {
    if (row.dataset.stripBusy) return;
    setRowBusy(row, true);
    try {
      await postJson(`/approvals/${encodeURIComponent(item.id)}/always`, {});
      showToast({ type: 'success', title: `Always allowing ${item.tool}.`, message: 'Revoke any time in Agents, Approvals.' });
      await refresh(true);
    } catch (err) {
      showToast({ type: 'error', title: 'Could not set always-allow', message: err?.message || String(err) });
      setRowBusy(row, false);
    }
  });
  row.querySelector('[data-strip-answer]')?.addEventListener('click', async () => {
    if (row.dataset.stripBusy) return;
    const answers = {};
    for (const q of item.questions || []) {
      answers[q.id] = [...row.querySelectorAll(
        `[data-question-id="${CSS.escape(q.id)}"] input:checked`)].map((i) => i.value);
      if (!answers[q.id].length) {
        // Empty answers used to send and toast "Answers sent."
        showToast({ type: 'error', title: 'Pick an answer for each question first.' });
        const fieldset = row.querySelector(`[data-question-id="${CSS.escape(q.id)}"]`);
        fieldset?.setAttribute('aria-invalid', 'true');
        fieldset?.querySelector('input')?.focus();
        return;
      }
    }
    setRowBusy(row, true);
    try {
      await postJson(`/approvals/${encodeURIComponent(item.id)}/answer`, { answers });
      showToast({ type: 'success', title: 'Answers sent.' });
      await refresh(true);
    } catch (err) {
      showToast({ type: 'error', title: 'Could not send answers', message: err?.message || String(err) });
      setRowBusy(row, false);
    }
  });
  row.querySelectorAll('.approval-question input').forEach((input) => {
    input.addEventListener('change', () => {
      input.closest('.approval-question')?.removeAttribute('aria-invalid');
    });
  });
}

// A new approval arriving must not wipe answers already picked (or
// keyboard focus) on the rows that stay.
function preserveStripState(listEl) {
  const checked = new Set([...listEl.querySelectorAll('input:checked')]
    .map((i) => `${i.name}\u0000${i.value}`));
  const busy = new Set([...listEl.querySelectorAll('[data-strip-busy]')]
    .map((row) => row.dataset.stripId));
  const active = document.activeElement;
  const focusKey = active && listEl.contains(active)
    ? (active.name ? `input:${active.name}\u0000${active.value}`
      : active.dataset.stripDecide ? `decide:${active.closest('[data-strip-id]')?.dataset.stripId}:${active.dataset.stripDecide}`
        : active.hasAttribute('data-strip-answer') ? `answer:${active.closest('[data-strip-id]')?.dataset.stripId}`
          : active.hasAttribute('data-strip-always') ? `always:${active.closest('[data-strip-id]')?.dataset.stripId}` : '')
    : '';
  return () => {
    listEl.querySelectorAll('input').forEach((i) => {
      i.checked = checked.has(`${i.name}\u0000${i.value}`);
    });
    listEl.querySelectorAll('[data-strip-id]').forEach((row) => {
      if (busy.has(row.dataset.stripId)) setRowBusy(row, true);
    });
    if (!focusKey) return;
    const kind = focusKey.slice(0, focusKey.indexOf(':'));
    const rest = focusKey.slice(kind.length + 1);
    const [a, b] = kind === 'input' ? [rest, ''] : rest.split(':');
    const target = kind === 'input'
      ? [...listEl.querySelectorAll('input')].find((i) => `${i.name}\u0000${i.value}` === a)
      : listEl.querySelector(kind === 'decide'
        ? `[data-strip-id="${CSS.escape(a)}"] [data-strip-decide="${b}"]`
        : `[data-strip-id="${CSS.escape(a)}"] [data-strip-${kind}]`);
    // The decided row is gone: land on the next approval instead
    // of stranding keyboard focus on <body>.
    (target || listEl.querySelector('button:not([disabled]), input:not([disabled])'))?.focus();
  };
}

async function loadPlanPill(el) {
  try {
    const res = await apiFetch('/plan-usage', {
      headers: planEtag ? { 'X-Sangam-If-None-Match': planEtag } : {},
    });
    if (res.status === 304) return;
    planEtag = res.headers.get('etag') || planEtag;
    const data = await res.json();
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
  // P46-CHAT: provider counters live in the composer's quiet
  // More menu, not the chat header.
  const pillEl = document.querySelector('[data-plan-pill]');

  async function refresh(force = false, coalesce = false) {
    // P43-PERF: a burst of live events used to fire overlapping
    // checks; a slow earlier answer could re-render over a fresher
    // one. One in flight, and a forced refresh that arrives during
    // it replays exactly once after, so nothing is missed.
    // FIX7-SCREENS: the connect-time snapshot is not news — the
    // initial fetch already covers it, and replaying it fired
    // /approvals/strip twice on every reload. It coalesces instead.
    if (refreshInFlight) {
      if (!coalesce) refreshPending = refreshPending || force;
      return;
    }
    refreshInFlight = true;
    try {
      await refreshOnce(force);
    } finally {
      refreshInFlight = false;
      if (refreshPending) { refreshPending = false; void refresh(true); }
    }
  }

  async function refreshOnce(force = false) {
    if (document.hidden && !force) return;
    try {
      const res = await apiFetch('/approvals/strip', {
        headers: stripEtag ? { 'X-Sangam-If-None-Match': stripEtag } : {},
      });
      if (res.status === 304) return; // unchanged pending set
      stripEtag = res.headers.get('etag') || stripEtag;
      const data = await res.json();
      const items = data.pending || [];
      const signature = items.map((i) => {
        const change = extractFileChange(i);
        return `${i.id}:${i.can_always ? 1 : 0}:${(i.questions || []).length}`
          + `:${change ? `${change.folder}|${change.path}|${change.diff.length}` : ''}`;
      }).join(',');
      // Forced refreshes (live events) with the same items used to
      // re-render anyway: picked answers, focus, and in-flight
      // disabled state were all wiped, so a second click could
      // decide twice. Same items = nothing to redraw.
      if (signature === lastSignature) return;
      lastSignature = signature;
      strip.hidden = !items.length;
      const restore = preserveStripState(listEl);
      listEl.innerHTML = items.map(itemHtml).join('');
      for (const item of items) {
        if (!item.questions?.length) {
          document.dispatchEvent(new CustomEvent('sangam:approval-pending', {
            detail: { id: item.id, label: plainToolName(item.tool),
                      sensitive: !!item.voice_sensitive },
          }));
        }
      }
      listEl.querySelectorAll('[data-strip-id]').forEach((row, i) => {
        wireItem(row, items[i], refresh);
      });
      restore();
    } catch { /* strip stays as-is; next poll retries */ }
  }

  // P3-76: push refresh on live events; the 5s poll below is fallback.
  onLiveEvent((event) => {
    if (event?.type === 'snapshot') {
      void refresh(true, true);
    } else if (event?.type === 'approvals_changed' || event?.type === 'run_transition'
        || event?.type === 'run_created') {
      void refresh(true);
    }
  });
  if (pillEl) void loadPlanPill(pillEl);
  // P47-UI40: self-scheduling fallback — fast only while something
  // is actually pending, slow (still conditional/304) when empty.
  const schedulePoll = () => {
    window.setTimeout(async () => {
      await refresh();
      schedulePoll();
    }, lastSignature ? POLL_MS : POLL_EMPTY_MS);
  };
  void refresh(true).then(schedulePoll);
  window.setInterval(() => { if (!document.hidden && pillEl) void loadPlanPill(pillEl); }, 60000);
}
