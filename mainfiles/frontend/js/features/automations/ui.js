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
import { apiFetch, plainApiMessage } from '../../shared/http.js';
import { addPasswordShowHide } from '../../shared/password_toggle.js';
import { showToast } from '../../shared/toast.js';
import { copyTextToClipboard, escapeHtml, plural, prefersReducedMotion, setWorkspaceDraftStatus, syncRovingTabStops } from '../../shared/utils.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { popOverlayHistory, pushOverlayHistory } from '../../shared/focus_trap.js';
import { rememberedCount, rememberCount, skeletonCards } from '../../shared/surface.js';

// P25-UI18: validation marks and focuses the blamed field (the
// toast/status words stay); typing or picking clears it.
function markInvalid(field) {
  if (!field) return;
  field.setAttribute('aria-invalid', 'true');
  const clear = () => field.removeAttribute('aria-invalid');
  field.addEventListener('input', clear, { once: true });
  field.addEventListener('change', clear, { once: true });
  field.focus();
}

// G4: cards showed the raw action code ("agent" / "chat" /
// "briefing"); say what it does, like the create form does.
const ACTION_LABELS = {
  agent: 'Agent task (needs a model)',
  chat: 'Send myself a message',
  briefing: 'Daily briefing',
  backup: 'Backup my data',
};
const actionLabel = (action) => ACTION_LABELS[action] || String(action || 'Automation');

const automationMounts = new WeakMap();

// P38-UI31: trigger/integration forms share the automation form's
// honesty: typed words are never overwritten or discarded silently,
// and a confirmation never carries to words typed while it was open.
const formBaselines = new WeakMap();
const formFingerprint = (form) => JSON.stringify([...new FormData(form)]);
function wireFormDirty(form) {
  formBaselines.set(form, formFingerprint(form));
  const sync = () => {
    form.dataset.dirty = String(formFingerprint(form) !== formBaselines.get(form));
  };
  form.addEventListener('input', sync);
  form.addEventListener('change', sync);
}
async function confirmDiscardForm(wrap, label) {
  const form = wrap.querySelector('form');
  if (!form || form.dataset.dirty !== 'true') return true;
  const snapshot = formFingerprint(form);
  const approved = await showConfirmDialog({
    title: `Discard unsaved ${label} changes?`,
    message: `Your unsaved ${label} changes will be permanently removed.`,
    confirmLabel: 'Discard changes',
  });
  if (!approved) return false;
  if (form.isConnected && formFingerprint(form) !== snapshot) {
    showToast({ type: 'info', title: 'Your newer words were kept',
      message: 'The form changed while you were deciding, so nothing was discarded.' });
    return false;
  }
  return true;
}
// RV-E: phone Back is each form's Cancel — it closes only the
// form (asking about unsaved changes exactly as Cancel does, and
// staying armed while a save is in flight or the person keeps
// editing) instead of switching tab underneath and leaving the
// form open unseen (measured 390px: Back from New automation /
// trigger / connection landed on Chat). Manual closes disarm, so
// no dead Back remains.
const formBackClosers = new WeakMap();
function disarmFormBack(wrap) {
  const close = formBackClosers.get(wrap);
  if (close) { popOverlayHistory(close); formBackClosers.delete(wrap); }
}
function armFormBack(wrap, confirm, doClose) {
  disarmFormBack(wrap);
  const close = async () => {
    const form = wrap.querySelector('form');
    if (!form) return;
    if (form.getAttribute('aria-busy') === 'true') {
      pushOverlayHistory(close); return;
    }
    if (await confirm()) doClose();
    else if (wrap.querySelector('form') === form) {
      pushOverlayHistory(close);
    }
  };
  formBackClosers.set(wrap, close);
  pushOverlayHistory(close);
}
function closeFormWrap(wrap, opener) {
  disarmFormBack(wrap);
  const owned = wrap.contains(document.activeElement)
    || document.activeElement === document.body;
  wrap.innerHTML = '';
  if (owned && opener?.isConnected) opener.focus();
}
// One card action at a time: fire/toggle/edit/delete (and the
// integration equivalents) disable together, so contradictory
// siblings cannot race the same record.
function cardBusy(card, busy) {
  card.querySelectorAll('[data-act]').forEach((el) => {
    el.disabled = busy || el.dataset.stayDisabled === '1';
  });
}
// FIX13-UIAUTO: a list reload (toggle/run/test/delete) rebuilt every
// card and dropped focus to <body>. Remember which card action held
// focus and put it back on the same action of the same card.
function captureCardFocus(wrap) {
  const active = wrap?.contains(document.activeElement)
    ? document.activeElement : null;
  const card = active?.closest('.hub-card');
  return active?.dataset?.act && card?.dataset?.id
    ? { act: active.dataset.act, id: card.dataset.id } : null;
}
function restoreCardFocus(wrap, kept) {
  if (!kept || document.activeElement !== document.body) return;
  wrap.querySelector(
    `.hub-card[data-id="${CSS.escape(kept.id)}"] [data-act="${kept.act}"]`)
    ?.focus({ preventScroll: true });
}
function loadError(wrap, what, err, retry) {
  // P44-UI37: a failed refresh wiped the shown cards into a dead
  // end. Shown cards stay, labelled, with retry in place; only a
  // first failure (nothing shown yet) replaces the list.
  if (wrap.dataset.loaded === '1') {
    wrap.querySelector('[data-auto-stale]')?.remove();
    const banner = document.createElement('p');
    banner.className = 'settings-hint';
    banner.setAttribute('data-auto-stale', '');
    banner.setAttribute('role', 'alert');
    banner.innerHTML = `Could not load ${escapeHtml(what)}: ${escapeHtml(err?.message || err)} `
      + 'The list below may be out of date. '
      + '<button type="button" class="btn-secondary btn-sm" data-auto-retry>Try again</button>';
    banner.querySelector('[data-auto-retry]')
      ?.addEventListener('click', retry);
    wrap.prepend(banner);
    return;
  }
  wrap.innerHTML = `<p class="settings-hint" role="alert">Could not load ${what}: ${escapeHtml(err?.message || err)}</p>`
    + '<button type="button" class="btn-secondary btn-sm" data-auto-retry>Try again</button>';
  wrap.querySelector('[data-auto-retry]')?.addEventListener('click', retry);
}

// P32-AUTO-AGENT: one idempotency key per Run-now intent, kept
// while the outcome is unknown (a lost response retried by hand
// returns the run that already started instead of delivering /
// spending twice) and rotated after a definitive answer, so
// deliberately running it again is a new run.
const runIntentKeys = new Map();
function runIntentKey(id) {
  if (!runIntentKeys.has(id)) {
    runIntentKeys.set(id, globalThis.crypto?.randomUUID?.()
      || `k-${Date.now()}-${Math.random().toString(36).slice(2)}`);
  }
  return runIntentKeys.get(id);
}

async function getModels() {
  try {
    const data = await (await apiFetch('/models')).json();
    const entries = data.models || data;
    return Array.isArray(entries) ? entries : [];
  } catch {
    return null;
  }
}

function zoneLabel(timezone) {
  // RP-C: say the real timezone — India time is not world time
  // (the workflow list already did; this card said UTC always).
  // Chromium reports the same zone as Asia/Calcutta.
  return timezone === 'Asia/Kolkata' || timezone === 'Asia/Calcutta'
    ? 'India time (IST)'
    : timezone ? `${timezone} time` : 'world time (UTC)';
}

function endDateValue(expiresAt, timezone) {
  // RAC-E: the end date is end-of-day in the automation's own
  // timezone; slicing the UTC text showed the next day for
  // timezones behind UTC and re-saving extended it a day.
  if (!expiresAt) return '';
  try {
    return new Intl.DateTimeFormat('en-CA', {
      timeZone: timezone || 'UTC', year: 'numeric',
      month: '2-digit', day: '2-digit',
    }).format(new Date(expiresAt));
  } catch { return String(expiresAt).slice(0, 10); }
}

function localTimezone() {
  // Round R-C: a new schedule starts in the person's own timezone
  // (India time for the owner), not silently in world time (UTC).
  try { return Intl.DateTimeFormat().resolvedOptions().timeZone || ''; }
  catch { return ''; }
}

function triggerLabel(trigger, timezone) {
  if (trigger === 'hourly') return 'Every hour';
  if (trigger === 'weekly') return 'Every week';
  const day = /^(daily|weekdays|weekends)(?:@(\d{2}:\d{2}))?$/.exec(trigger || '');
  if (day) {
    const base = day[1] === 'daily' ? 'Every day' : day[1] === 'weekdays' ? 'Weekdays' : 'Weekends';
    return day[2] ? `${base} at ${day[2]} ${zoneLabel(timezone)}` : base;
  }
  return trigger; // cron expression
}

// H4: a cron code alone ("0 9 * * *") tells a beginner nothing;
// keep the code visible for the person who wrote it, but lead
// with plain words.
function scheduleLabel(trigger, timezone) {
  if (!trigger) return 'No schedule';
  if (trigger === 'hourly' || trigger === 'weekly' || isDayTrigger(trigger)) {
    return triggerLabel(trigger, timezone);
  }
  return `On your schedule code (${trigger})`
    + (timezone ? ` · ${zoneLabel(timezone)}` : '');
}

function isDayTrigger(trigger) {
  return /^(daily|weekdays|weekends)(@\d{2}:\d{2})?$/.test(trigger || '');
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

// Refine F: scheduled runs are opt-in and off by default in this
// Sangam; a switched-on row must never promise a run that the
// scheduler will not make. Run now still works when switched on.
const SCHEDULER_OFF = 'scheduled runs are off in this Sangam, so '
  + 'it will not run by itself. Turn scheduled runs on at the top '
  + 'of this Automations page. Run now still works while it is '
  + 'switched on.';

// Refine F undo visibility: deletes are journaled server-side and
// return undo_journal_id — offer Undo where the user already is.
function deletedToast(title, undoId, reload, message = '') {
  showToast({ type: 'success', title, message,
    ...(undoId ? { action: { label: 'Undo', run: async () => {
      try {
        const result = await (await apiFetch(
          `/undo/${encodeURIComponent(undoId)}`,
          { method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: '{}' })).json();
        showToast({ type: 'success', title: 'Undone',
          message: result.message || '' });
        await reload();
      } catch (err) {
        showToast({ type: 'error', title: 'Could not undo',
          message: err?.message });
      }
    } } } : {}) });
}

// Round L: scheduled runs used to be a dead end (an environment
// variable set before launch). The owner turns them on here, in
// plain words; the backend switch alone runs nothing — each
// automation/workflow/trigger must still be switched on itself,
// and send/spend/publish/delete still ask first.
async function loadScheduledRuns(bodyEl) {
  const wrap = bodyEl.querySelector('#schedRunsWrap');
  if (!wrap) return;
  try {
    const data = await (await apiFetch('/scheduled-runs')).json();
    if (!wrap.isConnected) return;
    const on = data.enabled === true;
    const envOn = data.on_from_environment === true && !data.switched_on_by_you;
    wrap.innerHTML = `<div class="hub-card" role="status">
      <div class="hub-card-head"><i class="fa-solid fa-clock" aria-hidden="true"></i>
      <strong>Scheduled runs are ${on ? 'on' : 'off'}</strong></div>
      <p class="settings-hint">${escapeHtml(data.message || '')}</p>
      ${envOn ? '<p class="settings-hint">They were turned on when Sangam was started, so this page cannot turn them off.</p>'
        : `<button class="btn-${on ? 'secondary' : 'primary'} btn-sm" data-sched-toggle>${on ? 'Turn scheduled runs off' : 'Turn scheduled runs on'}</button>`}
    </div>`;
    wrap.querySelector('[data-sched-toggle]')?.addEventListener('click', async (e) => {
      const btn = e.currentTarget;
      btn.disabled = true;
      try {
        const res = await apiFetch('/scheduled-runs', {
          method: 'PUT', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ enabled: !on }) });
        const result = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(plainApiMessage(res.status, result.detail));
        showToast({ type: 'success',
          title: result.enabled ? 'Scheduled runs are on' : 'Scheduled runs are off',
          message: result.message || '' });
        await Promise.all([loadScheduledRuns(bodyEl),
          loadAutomations(bodyEl), loadTriggers(bodyEl)]);
      } catch (err) {
        showToast({ type: 'error', title: 'Could not change scheduled runs',
          message: err?.message });
        btn.disabled = false;
      }
    });
  } catch {
    if (wrap.isConnected) {
      wrap.innerHTML = '<p class="settings-hint" role="status">Could not check scheduled runs just now. Reload this page to try again.</p>';
    }
  }
}

export async function renderAutomations(bodyEl) {
  automationMounts.set(bodyEl, { listRevision: 0, running: new Set(), triggersRevision: 0, integrationsRevision: 0, deliveriesRevision: 0 });
  bodyEl.innerHTML = `
    <div class="agent-hub automations">
      <div class="hub-header">
        <h3><i class="fa-solid fa-clock" aria-hidden="true"></i> Automations</h3>
        <p class="settings-hint">Set it once and Sangam repeats it at the time you pick. Only agent tasks need a model.</p>
        <button class="btn-primary btn-sm" id="autoNew"><i class="fa-solid fa-plus" aria-hidden="true"></i> New automation</button>
      </div>
      <div id="schedRunsWrap"><p class="settings-hint" role="status">Checking scheduled runs…</p></div>
      <div id="autoFormWrap"></div>
      <div class="hub-grid" id="autoList">${skeletonCards(rememberedCount('automations', 3), 'Loading automations…')}</div>
      <div id="autoDeliveries"></div>
      <div class="lib-section" id="triggerSection">
        <h4>Start automatically</h4>
        <p class="settings-hint">A trigger starts an automation or an agent task for you — on a schedule, or when another app asks Sangam to. Triggers are off by default and only run when you switch them on here; nothing starts silently.</p>
        <button class="btn-secondary btn-sm" id="trgNew"><i class="fa-solid fa-plus" aria-hidden="true"></i> New trigger</button>
        <div id="trgFormWrap"></div>
        <div class="hub-grid" id="trgList">${skeletonCards(rememberedCount('triggers', 0), 'Loading triggers…')}</div>
      </div>
      <div class="lib-section" id="intgSection">
        <h4>Send results elsewhere</h4>
        <p class="settings-hint">When an automatic run finishes, Sangam can send a short result note to Slack, GitHub or another app you connect below — never your message text. If sending fails, the run itself still counts; the failure is recorded here.</p>
        <button class="btn-secondary btn-sm" id="intgNew"><i class="fa-solid fa-plus" aria-hidden="true"></i> New connection</button>
        <div id="intgFormWrap"></div>
        <div class="hub-grid" id="intgList">${skeletonCards(rememberedCount('integrations', 0), 'Loading connections…')}</div>
      </div>
    </div>`;

  bodyEl.querySelector('#autoNew')?.addEventListener('click', () => openForm(bodyEl, null));
  bodyEl.querySelector('#trgNew')?.addEventListener('click', () => openTriggerForm(bodyEl, null));
  bodyEl.querySelector('#intgNew')?.addEventListener('click', () => openIntegrationForm(bodyEl, null));
  await Promise.all([loadScheduledRuns(bodyEl), loadAutomations(bodyEl), loadTriggers(bodyEl), loadIntegrations(bodyEl)]);
}

// P3-3 scheduled triggers: cron / webhook / API, one layer, off by
// default, visible here with enabled state, last/next fire, an
// enable toggle and Fire now. Webhook triggers show their token
// exactly once, at creation — afterwards only that a token is set.
async function loadTriggers(bodyEl) {
  const wrap = bodyEl.querySelector('#trgList');
  if (!wrap) return;
  const keptFocus = captureCardFocus(wrap);
  const mount = automationMounts.get(bodyEl);
  const revision = mount ? ++mount.triggersRevision : 0;
  const current = () => wrap.isConnected && (!mount || mount.triggersRevision === revision);
  try {
    const data = await (await apiFetch('/run-triggers')).json();
    if (!current()) return;
    const allTriggers = Array.isArray(data.triggers) ? data.triggers : [];
    wrap.dataset.loaded = '1';
    const triggers = allTriggers.slice(0, 50);
    rememberCount('triggers', triggers.length);
    if (!triggers.length) {
      wrap.innerHTML = '<p class="settings-hint">No triggers yet. Create one to start an automation or an agent task on a schedule.</p>';
      return;
    }
    wrap.innerHTML = (triggers.some((t) => t.enabled && t.kind === 'cron' && t.scheduler_enabled === false)
      ? `<p class="settings-hint" role="status">A switched-on schedule trigger below will not fire: ${SCHEDULER_OFF}</p>` : '')
      + (allTriggers.length > 50 ? `<p class="settings-hint">Showing the first 50 of ${allTriggers.length} triggers.</p>` : '') + triggers.map((t) => {
      const target = t.target_kind === 'automation'
        ? `automation “${t.target_name || 'deleted'}”` : `agent task: ${(t.task_preview || '').slice(0, 60) || '—'}`;
      const schedule = t.kind === 'cron' ? `On your schedule code (${t.cron_expr || '—'}) · ${zoneLabel(t.timezone)}`
        : t.kind === 'webhook' ? `another app calls Sangam${t.webhook_token_set ? ' · secret set' : ' · no secret yet'}` : 'a program asks (API)';
      return `
      <div class="hub-card${t.enabled ? '' : ' auto-disabled'}" data-id="${escapeHtml(t.id)}">
        <div class="hub-card-head">
          <i class="fa-solid fa-bolt" aria-hidden="true"></i>
          <strong>${escapeHtml(String(t.name || 'Untitled trigger'))}</strong>
          <label class="switch auto-toggle" title="${t.enabled ? 'Disable' : 'Enable'}">
            <input type="checkbox" data-act="toggle"${t.enabled ? ' checked' : ''} aria-label="Trigger ${escapeHtml(t.name)} on">
            <span class="switch-track"><span class="switch-thumb"></span></span>
          </label>
        </div>
        <div class="hub-tools">
          <span class="auto-badge" title="${escapeHtml(schedule)}"><i class="fa-solid fa-clock" aria-hidden="true"></i> ${escapeHtml(schedule)}</span>
          <span class="auto-badge" title="${escapeHtml(target)}"><i class="fa-solid fa-arrow-right" aria-hidden="true"></i> ${escapeHtml(target)}</span>
          <span class="auto-badge">if still running: ${escapeHtml({skip:'skip',queue:'wait in line',parallel:'run together'}[t.concurrency_policy] || 'skip')} · missed starts: ${escapeHtml({skip:'skip',once:'run once',all:'run each'}[t.catchup_policy] || 'skip')}</span>
        </div>
        <div class="auto-runs">
          <span title="Last run"><i class="fa-solid fa-clock-rotate-left" aria-hidden="true"></i> ${escapeHtml(humanizeLast(t.last_fired_at))}</span>
          <span title="Next run"><i class="fa-solid fa-clock" aria-hidden="true"></i> ${escapeHtml(t.enabled && t.kind === 'cron' && t.scheduler_enabled === false ? 'Will not run — scheduled runs are off' : humanizeNext(t.next_fire_at, t.enabled))}</span>
        </div>
        <div class="hub-actions">
          <button class="btn-secondary btn-sm" data-act="fire" data-auto-action aria-label="Run once now: trigger ${escapeHtml(t.name)}"${t.enabled ? '' : ' title="Runs it once, by hand. It stays switched off and will not run by itself."'}><i class="fa-solid fa-play" aria-hidden="true"></i> ${t.enabled ? 'Run now' : 'Run once now'}</button>
          <button class="btn-secondary btn-sm" data-act="edit" data-auto-action aria-label="Edit trigger ${escapeHtml(t.name)}"><i class="fa-solid fa-pen" aria-hidden="true"></i> Edit</button>
          <button class="btn-secondary btn-sm hub-danger" data-act="del" data-auto-action title="Delete trigger" aria-label="Delete trigger ${escapeHtml(t.name)}"><i class="fa-solid fa-trash" aria-hidden="true"></i></button>
        </div>
      </div>`;
    }).join('');
    syncRovingTabStops(wrap, '[data-auto-action]');
    restoreCardFocus(wrap, keptFocus);
    wrap.querySelectorAll('.hub-card').forEach((card) => {
      const id = card.dataset.id;
      card.querySelector('[data-act="fire"]')?.addEventListener('click', async (e) => {
        const btn = e.currentTarget;
        cardBusy(card, true);
        try {
          const fireRes = await apiFetch(`/run-triggers/${encodeURIComponent(id)}/fire`, { method: 'POST' });
          const result = await fireRes.json().catch(() => ({}));
          if (!fireRes.ok) throw new Error(plainApiMessage(fireRes.status, result.detail || result.reason));
          if (!result.fired) throw new Error(result.reason || 'The trigger did not fire.');
          showToast({ type: 'success', title: 'Trigger fired', message: `Run ${result.runs?.[0] || ''} started.` });
          await loadTriggers(bodyEl);
          // P3-29: a fire posts the finished run's result to the
          // matching integrations inline, so reload them too — the
          // attempts shown on each integration card would otherwise
          // stay stale until the tab is re-rendered.
          await loadIntegrations(bodyEl);
        } catch (err) {
          showToast({ type: 'error', title: 'Could not run it now', message: err?.message });
          if (card.isConnected) cardBusy(card, false);
        }
      });
      card.querySelector('[data-act="toggle"]')?.addEventListener('change', async (event) => {
        const toggle = event.currentTarget;
        const enabled = toggle.checked;
        cardBusy(card, true);
        try {
          // FIX48-D: list rows carry only a task preview; the
          // toggle PUTs the whole trigger, so load it whole first.
          const whole = await (await apiFetch(
            `/run-triggers/${encodeURIComponent(id)}`)).json();
          const saved = await (await apiFetch(`/run-triggers/${encodeURIComponent(id)}`, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            // RAG-E: send only editable fields — unknown
            // details now refuse instead of dropping silently.
            body: JSON.stringify({
              name: whole.name, kind: whole.kind,
              target_kind: whole.target_kind,
              target_id: whole.target_id, config: whole.config,
              cron_expr: whole.cron_expr, enabled,
              concurrency_policy: whole.concurrency_policy,
              catchup_policy: whole.catchup_policy,
            }),
          })).json().catch(() => ({}));
          showToast({ type: 'success', title: enabled ? 'Trigger enabled' : 'Trigger paused',
            message: enabled && saved.kind === 'cron' && saved.scheduler_enabled === false
              ? `But ${SCHEDULER_OFF}` : '' });
          await loadTriggers(bodyEl);
        } catch (err) {
          showToast({ type: 'error', title: 'Could not turn it on or off', message: err?.message });
          toggle.checked = !enabled;
          if (card.isConnected) cardBusy(card, false);
        }
      });
      card.querySelector('[data-act="edit"]')?.addEventListener('click', async () => {
        // FIX48-D: edit needs the whole config (the list carries a
        // preview only); if it cannot load, do not open a form
        // whose save would shrink the stored task.
        try {
          const whole = await (await apiFetch(
            `/run-triggers/${encodeURIComponent(id)}`)).json();
          void openTriggerForm(bodyEl, whole);
        } catch (err) {
          showToast({ type: 'error', title: 'Could not load this trigger to edit', message: err?.message });
        }
      });
      card.querySelector('[data-act="del"]')?.addEventListener('click', async () => {
        if (card.dataset.busy) return;
        card.dataset.busy = '1'; cardBusy(card, true);
        const approvedDelete = await showConfirmDialog({
          title: `Delete trigger "${card.querySelector('strong').textContent}"?`,
          message: 'You can undo this straight after deleting. It comes back switched off, and its old secret web address stays dead.',
          confirmLabel: 'Delete',
        });
        if (!approvedDelete) { delete card.dataset.busy; cardBusy(card, false); return; }
        try {
          const deleted = await (await apiFetch(`/run-triggers/${encodeURIComponent(id)}`, { method: 'DELETE' })).json().catch(() => ({}));
          deletedToast('Trigger deleted', deleted.undo_journal_id,
            () => loadTriggers(bodyEl));
          await loadTriggers(bodyEl);
        } catch (err) {
          showToast({ type: 'error', title: 'Delete failed', message: err?.message });
          delete card.dataset.busy; if (card.isConnected) cardBusy(card, false);
        }
      });
    });
  } catch (e) {
    if (current()) loadError(wrap, 'triggers', e, () => loadTriggers(bodyEl));
  }
}

async function openTriggerForm(bodyEl, trigger) {
  const wrap = bodyEl.querySelector('#trgFormWrap');
  if (!wrap || wrap.querySelector('[aria-busy="true"]')) return;
  if (!(await confirmDiscardForm(wrap, 'trigger'))) return;
  let editId = trigger?.id;
  let savedTriggerConfig = { ...(trigger?.config || {}) };
  const isEdit = !!trigger;
  let autos = [];
  let autosLoaded = true;
  try {
    const data = await (await apiFetch('/automations')).json();
    autos = data.automations || [];
  } catch {
    autosLoaded = false;
  }
  const t = trigger || {};
  wrap.innerHTML = `
    <form class="hub-form" id="trgForm" novalidate>
      <h4>${isEdit ? 'Edit trigger' : 'New trigger'}</h4>
      <p class="settings-hint" data-load-warning role="alert" hidden>Your automations could not be loaded, so the target list may be incomplete. A trigger aimed at an automation cannot be saved until the list loads.</p>
      <button type="button" class="btn-secondary btn-sm" data-load-retry hidden>Try loading automations again</button>
      <label>Name<input type="text" name="name" required maxlength="200" value="${escapeHtml(t.name || '')}" class="provider-key-input" placeholder="e.g. Morning brief trigger"></label>
      <label>Starts when
        <select name="kind" class="provider-key-input">
          <option value="cron"${t.kind === 'cron' ? ' selected' : ''}>On a schedule (cron)</option>
          <option value="webhook"${t.kind === 'webhook' ? ' selected' : ''}>Another app calls Sangam (webhook)</option>
          <option value="api"${t.kind === 'api' ? ' selected' : ''}>A program asks (API)</option>
        </select>
      </label>
      <label data-trg-kind="cron">Schedule code (cron, 5 parts)<input type="text" name="cron_expr" maxlength="100" value="${escapeHtml(t.cron_expr || '')}" class="provider-key-input" placeholder="0 9 * * *"><span class="settings-hint">For example, 0 9 * * * means 9am every day, in the timezone below.</span></label>
      <label data-trg-kind="cron">Timezone<input type="text" name="timezone" maxlength="64" value="${escapeHtml(isEdit ? (t.config?.timezone || '') : localTimezone())}" class="provider-key-input" placeholder="Asia/Kolkata — empty means world time (UTC)"><span class="settings-hint">The schedule code is read in this timezone. Your own timezone is filled in for a new trigger.</span></label>
      <label>What it starts
        <select name="target_kind" class="provider-key-input">
          <option value="automation"${t.target_kind !== 'agent_task' ? ' selected' : ''}>Automation</option>
          <option value="agent_task"${t.target_kind === 'agent_task' ? ' selected' : ''}>A task for an agent</option>
        </select>
      </label>
      <label data-trg-target="automation">Automation
        <select name="target_id" class="provider-key-input">
          ${t.target_id && !autos.some((a) => a.id === t.target_id) ? `<option value="${escapeHtml(t.target_id)}" selected>Current automation (not in the loaded list)</option>` : ''}
          ${autos.map((a) => `<option value="${escapeHtml(a.id)}"${t.target_id === a.id ? ' selected' : ''}>${escapeHtml(a.name)}</option>`).join('')}
        </select>
      </label>
      <label data-trg-target="agent_task">Agent task<input type="text" name="task" maxlength="500" value="${escapeHtml(t.config?.task || '')}" class="provider-key-input" placeholder="What should the agent do?"></label>
      <label>If the last run is still going
        <select name="concurrency_policy" class="provider-key-input">
          <option value="skip"${t.concurrency_policy !== 'queue' && t.concurrency_policy !== 'parallel' ? ' selected' : ''}>Skip this one</option>
          <option value="queue"${t.concurrency_policy === 'queue' ? ' selected' : ''}>Wait in line</option>
          <option value="parallel"${t.concurrency_policy === 'parallel' ? ' selected' : ''}>Run at the same time</option>
        </select>
      </label>
      <label>If a start was missed (Sangam was off)
        <select name="catchup_policy" class="provider-key-input">
          <option value="skip"${t.catchup_policy !== 'once' && t.catchup_policy !== 'all' ? ' selected' : ''}>Skip the missed ones</option>
          <option value="once"${t.catchup_policy === 'once' ? ' selected' : ''}>Run once when Sangam is back</option>
          <option value="all"${t.catchup_policy === 'all' ? ' selected' : ''}>Run each missed one (max 5)</option>
        </select>
      </label>
      <label><input type="checkbox" name="enabled"${t.enabled ? ' checked' : ''}> Switched on (off by default)</label>
      <div class="hub-actions">
        <button type="submit" class="btn-primary btn-sm">${isEdit ? 'Save trigger' : 'Create trigger'}</button>
        <button type="button" class="btn-secondary btn-sm" data-cancel>Cancel</button>
      </div>
    </form>`;
  const form = wrap.querySelector('form');
  wireFormDirty(form);
  armFormBack(wrap, () => confirmDiscardForm(wrap, 'trigger'),
    () => closeFormWrap(wrap, bodyEl.querySelector('#trgNew')));
  // Only the fields the chosen kind/target uses are shown; typed
  // values in hidden fields are kept, never discarded.
  const syncTriggerFields = () => {
    wrap.querySelectorAll('[data-trg-kind="cron"]').forEach((el) => {
      el.hidden = form.elements.kind.value !== 'cron';
    });
    wrap.querySelector('[data-trg-target="automation"]').hidden =
      form.elements.target_kind.value !== 'automation';
    wrap.querySelector('[data-trg-target="agent_task"]').hidden =
      form.elements.target_kind.value !== 'agent_task';
  };
  form.elements.kind.addEventListener('change', syncTriggerFields);
  form.elements.target_kind.addEventListener('change', syncTriggerFields);
  syncTriggerFields();
  wrap.scrollIntoView({ behavior: prefersReducedMotion() ? 'auto' : 'smooth', block: 'nearest' });
  form.elements.name.focus({ preventScroll: true });
  const warning = wrap.querySelector('[data-load-warning]');
  const loadRetry = wrap.querySelector('[data-load-retry]');
  const syncWarning = () => { warning.hidden = loadRetry.hidden = autosLoaded; };
  syncWarning();
  loadRetry.addEventListener('click', async () => {
    loadRetry.disabled = true;
    try {
      const data = await (await apiFetch('/automations')).json();
      autos = data.automations || []; autosLoaded = true;
      const sel = form.elements.target_id; const keep = sel.value;
      sel.replaceChildren(...autos.map((a) => new Option(a.name, a.id)));
      if (keep && !autos.some((a) => a.id === keep)) sel.add(new Option('Current automation (not in the loaded list)', keep));
      sel.value = keep;
    } catch { /* warning stays */ }
    loadRetry.disabled = false; syncWarning();
  });
  wrap.querySelector('[data-cancel]').addEventListener('click', async () => {
    if (await confirmDiscardForm(wrap, 'trigger')) closeFormWrap(wrap, bodyEl.querySelector('#trgNew'));
  });
  let saving = false;
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (saving) return;
    const data = Object.fromEntries(new FormData(form).entries());
    const fail = (title, field) => { showToast({ type: 'error', title }); markInvalid(field); };
    if (!(data.name || '').trim()) return fail('Give the trigger a name', form.elements.name);
    if (data.kind === 'cron' && !(data.cron_expr || '').trim()) return fail('Write the schedule code (for example 0 9 * * * means 9am every day), or pick another kind', form.elements.cron_expr);
    if (data.target_kind === 'agent_task' && !(data.task || '').trim()) return fail('Write the agent task', form.elements.task);
    if (data.target_kind === 'automation' && !autosLoaded && !(editId && data.target_id)) {
      showToast({ type: 'error', title: 'Automations could not be loaded — try loading them again before saving' });
      loadRetry.focus(); return;
    }
    if (data.target_kind === 'automation' && !data.target_id) return fail('Choose the automation this trigger fires', form.elements.target_id);
    // Refine F: keep config the form does not show (model,
    // project) — an Edit save must not silently drop it.
    const config = { ...savedTriggerConfig };
    if (data.target_kind === 'agent_task' && data.task) config.task = data.task;
    else delete config.task;
    const tzVal = (data.timezone || '').trim();
    if (data.kind === 'cron' && tzVal) config.timezone = tzVal;
    else delete config.timezone;
    const payload = {
      name: data.name.trim(), kind: data.kind, target_kind: data.target_kind,
      target_id: data.target_kind === 'automation' ? (data.target_id || null) : null,
      config, cron_expr: data.cron_expr || null,
      enabled: form.elements.enabled.checked,
      concurrency_policy: data.concurrency_policy, catchup_policy: data.catchup_policy,
    };
    const submitted = formFingerprint(form);
    const wasEdit = Boolean(editId);
    saving = true;
    form.setAttribute('aria-busy', 'true');
    form.querySelector('[type="submit"]').disabled = true;
    try {
      const path = wasEdit ? `/run-triggers/${encodeURIComponent(editId)}` : '/run-triggers';
      // P41-AUTO-AGENT: one key per create intent; a replay says
      // plainly the shown-once webhook token is not re-shown.
      const createScope = `trg-create:${submitted}`;
      const res = await apiFetch(path, {
        method: wasEdit ? 'PUT' : 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(wasEdit ? payload
          : { ...payload, idempotency_key: runIntentKey(createScope) }),
      });
      if (!wasEdit && res.ok) runIntentKeys.delete(createScope);
      const result = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(plainApiMessage(res.status, result.detail));
      if (result.id) editId = result.id;
      savedTriggerConfig = config;
      const changed = form.isConnected && formFingerprint(form) !== submitted;
      const savedTitle = wasEdit ? 'Trigger saved' : 'Trigger created';
      const savedMessage = [result.deduplicated ? 'This trigger already exists — its secret webhook code was shown once and is not shown again.' : '', result.webhook_token ? `Secret webhook code (shown once — copy it now): ${result.webhook_token}` : '',
        payload.enabled && payload.kind === 'cron' && result.scheduler_enabled === false ? `But ${SCHEDULER_OFF}` : '',
        changed ? 'Words changed while saving are still unsaved.' : ''].filter(Boolean).join(' ');
      if (result.webhook_token) {
        // RO-C: a shown-once secret in an auto-dismissing toast
        // with no Copy button was easy to lose forever (other
        // shown-once secrets get a Copy button). Keep it up
        // longer, offer Copy, and re-show it if copying fails
        // instead of letting the toast take the code with it.
        const showSecretToast = (note) => showToast({
          type: 'success', title: savedTitle, duration: 60000,
          message: note ? `${note} ${savedMessage}` : savedMessage,
          action: {
            label: 'Copy code',
            run: async () => {
              try {
                await copyTextToClipboard(result.webhook_token);
                showToast({ type: 'success', title: 'Secret code copied' });
              } catch {
                showSecretToast('Copying did not work — select the code and copy it by hand.');
              }
            },
          },
        });
        showSecretToast('');
      } else {
        showToast({ type: 'success', title: savedTitle,
          message: savedMessage });
      }
      await loadTriggers(bodyEl);
      if (!form.isConnected) return;
      if (changed) {
        formBaselines.set(form, submitted);
        form.dataset.dirty = 'true';
        form.querySelector('h4').textContent = 'Edit trigger';
        form.querySelector('[type="submit"]').textContent = 'Save trigger';
      } else closeFormWrap(wrap, bodyEl.querySelector('#trgNew'));
    } catch (err) {
      showToast({ type: 'error', title: 'Could not save trigger', message: err?.message });
      // H4: point at the blamed field, not just a toast.
      const msg = String(err?.message || '').toLowerCase();
      if (msg.includes('schedule') || msg.includes('cron')) markInvalid(form.elements.cron_expr);
      else if (msg.includes('name')) markInvalid(form.elements.name);
      else if (msg.includes('task')) markInvalid(form.elements.task);
      else if (msg.includes('automation')) markInvalid(form.elements.target_id);
    } finally {
      saving = false;
      if (form.isConnected) {
        form.removeAttribute('aria-busy');
        form.querySelector('[type="submit"]').disabled = false;
      }
    }
  });
}

async function loadAutomations(bodyEl) {
  const wrap = bodyEl.querySelector('#autoList');
  const keptFocus = captureCardFocus(wrap);
  const mount = automationMounts.get(bodyEl);
  const revision = ++mount.listRevision;
  const ownsList = () => wrap.isConnected && automationMounts.get(bodyEl) === mount
    && mount.listRevision === revision;
  try {
    const data = await (await apiFetch('/automations')).json();
    if (!ownsList()) return;
    const allAutos = Array.isArray(data.automations) ? data.automations : [];
    wrap.dataset.loaded = '1';
    const autos = allAutos.slice(0, 50);
    rememberCount('automations', autos.length);
    if (!autos.length) {
      wrap.innerHTML = '<p class="settings-hint">No automations yet. Create one to run tasks on a schedule.</p>';
      return allAutos;
    }
    wrap.innerHTML = (autos.some((a) => a.enabled && a.scheduler_enabled === false)
      ? `<p class="settings-hint" role="status">A switched-on automation below will not run on its schedule: ${SCHEDULER_OFF}</p>` : '')
      + (allAutos.length > 50 ? `<p class="settings-hint">Showing the first 50 of ${allAutos.length} automations.</p>` : '') + autos.map((a) => {
      const isCron = !['hourly', 'weekly'].includes(a.trigger) && !isDayTrigger(a.trigger);
      const icon = a.action === 'agent' ? 'fa-robot' : a.action === 'briefing' ? 'fa-newspaper' : a.action === 'backup' ? 'fa-box-archive' : 'fa-comment';
      return `
      <div class="hub-card${a.enabled ? '' : ' auto-disabled'}" data-id="${escapeHtml(a.id)}">
        <div class="hub-card-head">
          <i class="fa-solid ${icon}" aria-hidden="true"></i>
          <strong>${escapeHtml(String(a.name || 'Untitled automation'))}</strong>
          <label class="switch auto-toggle" title="${a.enabled ? 'Disable' : 'Enable'}">
            <input type="checkbox" data-act="toggle"${a.enabled ? ' checked' : ''} aria-label="Automation ${escapeHtml(a.name)} on">
            <span class="switch-track"><span class="switch-thumb"></span></span>
          </label>
        </div>
        <div class="hub-tools">
          <span class="auto-badge" title="${escapeHtml(scheduleLabel(a.trigger, a.config?.timezone))}"><i class="fa-solid fa-clock" aria-hidden="true"></i> ${escapeHtml(scheduleLabel(a.trigger, a.config?.timezone))}</span>
          <span class="auto-badge"><i class="fa-solid ${icon}" aria-hidden="true"></i> ${escapeHtml(actionLabel(a.action))}</span>
          ${a.config?.check ? `<span class="auto-badge" title="Cheap check first — the action runs only on change"><i class="fa-solid fa-magnifying-glass" aria-hidden="true"></i> check first: ${escapeHtml({url:'web page',file:'file',internal:'Sangam counts'}[a.config.check.kind] || 'on change')}</span>` : ''}
          ${a.expires_at ? `<span class="auto-badge" title="End date"><i class="fa-solid fa-flag-checkered" aria-hidden="true"></i> ${a.expired ? 'expired' : 'ends'} ${escapeHtml(endDateValue(a.expires_at, a.config?.timezone))}</span>` : ''}
          <span class="auto-badge" title="Times it ran, and how many used a model">${plural(a.total_runs || 0, 'run')} · ${plural(a.model_runs || 0, 'model run')}</span>
        </div>
        ${a.check_state?.excerpt ? `<div class="auto-runs"><span title="Last checked value">Last check: ${escapeHtml(String(a.check_state.excerpt).slice(0, 80))}</span></div>` : ''}
        <div class="auto-runs">
          <span title="Last run"><i class="fa-solid fa-clock-rotate-left" aria-hidden="true"></i> ${escapeHtml(humanizeLast(a.last_run))}</span>
          <span title="Next run"><i class="fa-solid fa-clock" aria-hidden="true"></i> ${escapeHtml(a.enabled && a.scheduler_enabled === false ? 'Will not run — scheduled runs are off' : humanizeNext(a.next_run, a.enabled))}</span>
        </div>
        ${a.enabled ? '' : '<p class="settings-hint">Switched off — switch it on first, then Run now works.</p>'}
        <div class="hub-actions">
          <button class="btn-secondary btn-sm" data-act="run" data-auto-action aria-label="Run now: automation ${escapeHtml(a.name)}"${mount.running.has(a.id) || !a.enabled ? ' disabled' : ''}${a.enabled ? '' : ' data-stay-disabled="1" title="Switch it on first, then run it."'}><i class="fa-solid fa-play" aria-hidden="true"></i> Run now</button>
          ${a.action === 'briefing' ? `<button class="btn-secondary btn-sm" data-act="briefings" data-auto-action aria-label="Deliveries for ${escapeHtml(a.name)}"><i class="fa-solid fa-newspaper" aria-hidden="true"></i> Deliveries</button>` : ''}
          <button class="btn-secondary btn-sm" data-act="history" data-auto-action aria-label="History for ${escapeHtml(a.name)}"><i class="fa-solid fa-list" aria-hidden="true"></i> History</button>
          <button class="btn-secondary btn-sm" data-act="edit" data-auto-action aria-label="Edit automation ${escapeHtml(a.name)}"><i class="fa-solid fa-pen" aria-hidden="true"></i> Edit</button>
          <button class="btn-secondary btn-sm hub-danger" data-act="del" data-auto-action title="Delete automation" aria-label="Delete automation ${escapeHtml(a.name)}"><i class="fa-solid fa-trash" aria-hidden="true"></i></button>
        </div>
      </div>`;
    }).join('');

    syncRovingTabStops(wrap, '[data-auto-action]');
    restoreCardFocus(wrap, keptFocus);
    wrap.querySelectorAll('.hub-card').forEach((card) => {
      const id = card.dataset.id;
      const auto = autos.find((x) => x.id === id);
      card.querySelector('[data-act="run"]')?.addEventListener('click', async (e) => {
        if (mount.running.has(id)) return;
        mount.running.add(id);
        bodyEl.setAttribute('data-workspace-pending-action', '');
        const btn = e.currentTarget;
        cardBusy(card, true);
        try {
          const result = await (await apiFetch(`/automations/${encodeURIComponent(id)}/run`, {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ idempotency_key: runIntentKey(id) }),
          })).json();
          // A definitive answer (success or recorded refusal)
          // rotates the intent; only an unknown outcome keeps it.
          runIntentKeys.delete(id);
          if (!result.ok) throw new Error(result.error || result.detail || 'The server could not run this automation.');
          if (bodyEl.isConnected) {
            const titles = { unchanged: 'Checked — nothing changed', baseline: 'Check baseline recorded', changed: 'Change detected — automation ran', expired: 'Automation expired', capped: 'Automation hit its run cap', already_running: 'Already running — not started again' };
            showToast({ type: 'success', title: result.deduplicated ? 'Already ran — not run twice' : (titles[result.status] || (result.note ? 'Automation submitted' : 'Automation completed')), message: result.detail || result.note });
            await loadAutomations(bodyEl);
          }
        } catch (err) {
          // Network failure (status === 0): the run may already
          // have started, so the intent key stays for the retry.
          // A definitive HTTP answer rotates it.
          if (err?.status !== 0 && err?.status !== undefined) runIntentKeys.delete(id);
          if (bodyEl.isConnected) showToast({ type: 'error', title: 'Run failed', message: err?.message });
        } finally {
          mount.running.delete(id);
          if (automationMounts.get(bodyEl) === mount) {
            bodyEl.toggleAttribute('data-workspace-pending-action', mount.running.size > 0);
            const currentCard = bodyEl.querySelector(`[data-id="${CSS.escape(id)}"]`);
            if (currentCard) cardBusy(currentCard, false);
          }
        }
      });
      card.querySelector('[data-act="toggle"]')?.addEventListener('change', async (event) => {
        const toggle = event.currentTarget;
        const enabled = toggle.checked;
        cardBusy(card, true);
        try {
          const path = `/automations/${encodeURIComponent(id)}`;
          const { name, trigger, action, config, expires_at, scheduler_enabled } = await (await apiFetch(path)).json();
          if (!config || typeof config !== 'object' || Array.isArray(config)) {
            throw new Error('The automation’s settings are unavailable.');
          }
          await apiFetch(path, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name, trigger, action, config, enabled, expires_at: expires_at || null }),
          });
          showToast({ type: 'success', title: enabled ? 'Automation enabled' : 'Automation paused',
            message: enabled && scheduler_enabled === false ? `But ${SCHEDULER_OFF}` : '' });
          await loadAutomations(bodyEl);
        } catch (err) {
          showToast({ type: 'error', title: 'Could not turn it on or off', message: err?.message });
          toggle.checked = !enabled;
          if (card.isConnected) cardBusy(card, false);
        }
      });
      card.querySelector('[data-act="edit"]')?.addEventListener('click', async () => {
        // The list is light (no config); editing from it opened an
        // empty message/task and saving would wipe the stored
        // config. Load the whole automation first (PR #25 smoke).
        try {
          const whole = await (await apiFetch(`/automations/${encodeURIComponent(id)}`)).json();
          openForm(bodyEl, whole);
        } catch (err) {
          showToast({ type: 'error', title: 'Could not load this automation to edit', message: err?.message });
        }
      });
      card.querySelector('[data-act="del"]')?.addEventListener('click', async () => {
        if (card.dataset.busy || mount.running.has(id)) return;
        card.dataset.busy = '1'; cardBusy(card, true);
        const approvedDelete = await showConfirmDialog({
          title: `Delete automation "${card.querySelector('strong').textContent}"?`,
          message: 'You can undo this straight after deleting. It comes back switched off; its run history does not come back.',
          confirmLabel: 'Delete',
        });
        if (!approvedDelete) { delete card.dataset.busy; cardBusy(card, false); return; }
        try {
          const deleted = await (await apiFetch(`/automations/${encodeURIComponent(id)}`, { method: 'DELETE' })).json().catch(() => ({}));
          deletedToast('Automation deleted', deleted.undo_journal_id,
            () => loadAutomations(bodyEl));
          await loadAutomations(bodyEl);
        } catch (err) {
          showToast({ type: 'error', title: 'Delete failed', message: err?.message });
          delete card.dataset.busy; if (card.isConnected) cardBusy(card, false);
        }
      });
      card.querySelector('[data-act="briefings"]')?.addEventListener('click', () => {
        void renderBriefings(bodyEl, auto);
      });
      card.querySelector('[data-act="history"]')?.addEventListener('click', () => {
        void renderHistory(bodyEl, auto);
      });
    });
    return allAutos;
  } catch (e) {
    if (ownsList()) loadError(wrap, 'automations', e, () => loadAutomations(bodyEl));
  }
}

// SG-0724: list a briefing automation's delivered briefings; each
// delivery links to the chat the digest was delivered into.
async function renderBriefings(bodyEl, auto) {
  const mount = bodyEl.querySelector('#autoDeliveries');
  if (!mount) return;
  const state = automationMounts.get(bodyEl);
  const revision = state ? ++state.deliveriesRevision : 0;
  const current = () => mount.isConnected && (!state || state.deliveriesRevision === revision);
  // P44-UI37: re-opening the same panel wiped shown deliveries to
  // Loading, then to an error on failure. Keep them, labelled.
  const deliveriesKey = `briefings:${auto.id}`;
  const keepShown = mount.dataset.deliveriesKey === deliveriesKey
    && mount.querySelector('.lib-card, [data-deliveries-empty]');
  if (!keepShown) {
    mount.dataset.deliveriesKey = deliveriesKey;
    mount.innerHTML = `<div class="lib-section"><h4>Briefing deliveries — ${escapeHtml(String(auto.name || ''))}</h4><p class="settings-hint">Loading…</p></div>`;
  }
  try {
    const data = await (await apiFetch(`/automations/${encodeURIComponent(auto.id)}/briefings`)).json();
    if (!current()) return;
    const allBriefings = (Array.isArray(data.briefings) ? data.briefings : []).filter((b) => b && typeof b === 'object');
    const briefings = allBriefings.slice(0, 20);
    mount.dataset.deliveriesKey = deliveriesKey;
    if (!briefings.length) {
      mount.innerHTML = `<div class="lib-section"><h4>Briefing deliveries — ${escapeHtml(String(auto.name || ''))}</h4><p class="settings-hint" data-deliveries-empty>No briefings delivered yet. Use Run now to deliver one.</p></div>`;
      return;
    }
    mount.innerHTML = `<div class="lib-section"><h4>Briefing deliveries — ${escapeHtml(String(auto.name || ''))}</h4>
      ${allBriefings.length > 20 ? `<p class="settings-hint">Showing the latest 20 of ${allBriefings.length} deliveries.</p>` : ''}
      <div class="lib-grid">${briefings.map((b) => `
        <div class="lib-card">
          <div class="lib-card-head"><strong>${escapeHtml(String(b?.title || '(untitled briefing)'))}</strong></div>
          <pre class="lib-template-body">${escapeHtml(String(b.content || '').slice(0, 200))}${String(b.content || '').length > 200 ? '…' : ''}</pre>
          <div class="lib-card-meta settings-hint">${escapeHtml(humanizeLast(b.created_at))}</div>
          <div class="lib-card-foot">
            ${b.chat_id ? `<button class="btn-secondary btn-sm" data-open-chat="${escapeHtml(b.chat_id)}"><i class="fa-regular fa-comment" aria-hidden="true"></i> Open briefing chat</button>` : ''}
          </div>
        </div>`).join('')}</div></div>`;
    mount.querySelectorAll('[data-open-chat]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        if (btn.disabled) return;
        btn.disabled = true;
        try {
          const { openChat } = await import('../sidebar/sidebar.js');
          await openChat(btn.dataset.openChat);
        } catch {
          showToast({ type: 'error', title: 'Could not open the briefing chat' });
          btn.disabled = false;
        }
      });
    });
  } catch (err) {
    if (!current()) return;
    if (keepShown) {
      mount.querySelector('[data-auto-stale]')?.remove();
      const banner = document.createElement('p');
      banner.className = 'settings-hint';
      banner.setAttribute('data-auto-stale', '');
      banner.setAttribute('role', 'alert');
      banner.innerHTML = `Could not load deliveries: ${escapeHtml(err?.message || err)} The deliveries below may be out of date. <button type="button" class="btn-secondary btn-sm" data-auto-retry>Try again</button>`;
      banner.querySelector('[data-auto-retry]')
        ?.addEventListener('click', () => renderBriefings(bodyEl, auto));
      mount.querySelector('.lib-section')?.prepend(banner);
      return;
    }
    mount.innerHTML = `<div class="lib-section"><h4>Briefing deliveries — ${escapeHtml(String(auto.name || ''))}</h4><p class="settings-hint" role="alert">Could not load deliveries: ${escapeHtml(err?.message || err)}</p><button type="button" class="btn-secondary btn-sm" data-auto-retry>Try again</button></div>`;
    mount.querySelector('[data-auto-retry]')?.addEventListener('click', () => renderBriefings(bodyEl, auto));
  }
}

// P7-10: run history with check state diffs — shows exactly why the
// model did or did not run on each execution.
async function renderHistory(bodyEl, auto) {
  const mount = bodyEl.querySelector('#autoDeliveries');
  if (!mount) return;
  const state = automationMounts.get(bodyEl);
  const revision = state ? ++state.deliveriesRevision : 0;
  const current = () => mount.isConnected && (!state || state.deliveriesRevision === revision);
  const deliveriesKey = `history:${auto.id}`;
  const keepShown = mount.dataset.deliveriesKey === deliveriesKey
    && mount.querySelector('.lib-card, [data-deliveries-empty]');
  if (!keepShown) {
    mount.dataset.deliveriesKey = deliveriesKey;
    mount.innerHTML = `<div class="lib-section"><h4>Run history — ${escapeHtml(String(auto.name || ''))}</h4><p class="settings-hint">Loading…</p></div>`;
  }
  try {
    const data = await (await apiFetch(`/automations/${encodeURIComponent(auto.id)}/runs`)).json();
    if (!current()) return;
    const allRuns = (Array.isArray(data.runs) ? data.runs : []).filter((r) => r && typeof r === 'object');
    const runs = allRuns.slice(0, 20);
    mount.dataset.deliveriesKey = deliveriesKey;
    if (!runs.length) {
      mount.innerHTML = `<div class="lib-section"><h4>Run history — ${escapeHtml(String(auto.name || ''))}</h4><p class="settings-hint" data-deliveries-empty>No runs yet. Use Run now, or wait for the schedule.</p></div>`;
      return;
    }
    mount.innerHTML = `<div class="lib-section"><h4>Run history — ${escapeHtml(String(auto.name || ''))}</h4>
      ${allRuns.length > 20 ? `<p class="settings-hint">Showing the latest 20 of ${allRuns.length} runs.</p>` : ''}
      <div class="lib-grid">${runs.map((r) => `
        <div class="lib-card">
          <div class="lib-card-head"><strong>${escapeHtml(String(r.status || 'unknown').replaceAll('_', ' '))}</strong>
            <span class="auto-badge">${r.model_invoked ? 'model ran' : 'no model call'}</span></div>
          ${r.detail ? `<p class="settings-hint">${escapeHtml(r.detail)}</p>` : ''}
          ${r.diff ? `<pre class="lib-template-body">${escapeHtml(String(r.diff).slice(0, 600))}</pre>` : ''}
          <div class="lib-card-meta settings-hint">${escapeHtml(humanizeLast(r.created_at))}</div>
        </div>`).join('')}</div></div>`;
  } catch (err) {
    if (!current()) return;
    if (keepShown) {
      mount.querySelector('[data-auto-stale]')?.remove();
      const banner = document.createElement('p');
      banner.className = 'settings-hint';
      banner.setAttribute('data-auto-stale', '');
      banner.setAttribute('role', 'alert');
      banner.innerHTML = `Could not load history: ${escapeHtml(err?.message || err)} The runs below may be out of date. <button type="button" class="btn-secondary btn-sm" data-auto-retry>Try again</button>`;
      banner.querySelector('[data-auto-retry]')
        ?.addEventListener('click', () => renderHistory(bodyEl, auto));
      mount.querySelector('.lib-section')?.prepend(banner);
      return;
    }
    mount.innerHTML = `<div class="lib-section"><h4>Run history — ${escapeHtml(String(auto.name || ''))}</h4><p class="settings-hint" role="alert">Could not load history: ${escapeHtml(err?.message || err)}</p><button type="button" class="btn-secondary btn-sm" data-auto-retry>Try again</button></div>`;
    mount.querySelector('[data-auto-retry]')?.addEventListener('click', () => renderHistory(bodyEl, auto));
  }
}

// P44-UI37: words typed while the discard question was open were
// discarded under the first answer (trigger/integration forms
// already re-checked; the automation form did not).
async function confirmDiscardAutomationForm(form) {
  const snapshot = formFingerprint(form);
  const approved = await showConfirmDialog({
    title: 'Discard unsaved automation changes?',
    message: 'Your unsaved automation changes will be permanently removed.',
    confirmLabel: 'Discard changes',
  });
  if (!approved) return false;
  if (form.isConnected && formFingerprint(form) !== snapshot) {
    showToast({ type: 'info', title: 'Your newer words were kept',
      message: 'The form changed while you were deciding, so nothing was discarded.' });
    return false;
  }
  return true;
}

async function openForm(bodyEl, auto) {
  const wrap = bodyEl.querySelector('#autoFormWrap');
  if (wrap.querySelector('[aria-busy="true"]')) return;
  const previous = wrap.querySelector('form');
  if (previous?.dataset.workspaceDraft === 'true') {
    if (!(await confirmDiscardAutomationForm(previous))) return;
  }
  if (previous) setWorkspaceDraftStatus(previous, false);
  const isEdit = !!auto;
  const cfg = auto?.config || {};
  const trigger = auto?.trigger || 'daily';
  const isCron = !['hourly', 'weekly'].includes(trigger) && !isDayTrigger(trigger);
  const dayParts = /^(daily|weekdays|weekends)(?:@(\d{2}:\d{2}))?$/.exec(trigger);
  const triggerChoice = isCron ? 'custom' : (dayParts ? dayParts[1] : trigger);
  const scheduleTime = dayParts?.[2] || '';
  const action = auto?.action || 'briefing'; // P9-EXIST: new automations start with the no-AI action
  const check = cfg.check || {};

  wrap.innerHTML = `
    <form class="hub-form" id="autoForm" novalidate>
      <h4>${isEdit ? 'Edit automation' : 'New automation'}</h4>
      <label>Name<input type="text" name="name" required maxlength="200" value="${escapeHtml(auto?.name || '')}" class="provider-key-input" placeholder="e.g. Morning brief"></label>
      <label>Trigger
        <select name="trigger" id="autoTrigger" class="provider-key-input">
          <option value="hourly"${triggerChoice === 'hourly' ? ' selected' : ''}>Hourly</option>
          <option value="daily"${triggerChoice === 'daily' ? ' selected' : ''}>Daily</option>
          <option value="weekdays"${triggerChoice === 'weekdays' ? ' selected' : ''}>Weekdays (Mon–Fri)</option>
          <option value="weekends"${triggerChoice === 'weekends' ? ' selected' : ''}>Weekends (Sat–Sun)</option>
          <option value="weekly"${triggerChoice === 'weekly' ? ' selected' : ''}>Weekly</option>
          <option value="custom"${isCron ? ' selected' : ''}>Custom schedule code</option>
        </select>
      </label>
      <label id="autoTimeWrap" class="${dayParts ? '' : 'hidden'}">Time of day (optional)
        <input type="time" name="schedule_time" value="${escapeHtml(scheduleTime)}" class="provider-key-input">
        <small class="settings-hint">For daily / weekdays / weekends. Leave empty to run at the time you create it.</small>
      </label>
      <label>Timezone<input type="text" name="timezone" value="${escapeHtml(isEdit ? (cfg.timezone || '') : localTimezone())}" class="provider-key-input" placeholder="Asia/Kolkata — empty means world time (UTC)">
        <small class="settings-hint">Times are read in this timezone. Your own timezone is filled in for a new automation; clear it for world time (UTC).</small></label>
      <label id="autoCronWrap" class="${isCron ? '' : 'hidden'}">Schedule code
        <input type="text" name="cron" value="${escapeHtml(isCron ? trigger : '')}" class="provider-key-input" placeholder="0 9 * * *" aria-label="Schedule code">
        <small class="settings-hint">5 parts: minute, hour, day of month, month, day of week — <code>0 9 * * *</code> means every day at 9am</small>
      </label>
      <label>Action
        <select name="action" id="autoAction" class="provider-key-input">
          <option value="agent"${action === 'agent' ? ' selected' : ''}>Agent task (needs a model)</option>
          <option value="chat"${action === 'chat' ? ' selected' : ''}>Send myself a message (works without AI)</option>
          <option value="briefing"${action === 'briefing' ? ' selected' : ''}>Daily briefing — calendar, email, tasks (works without AI)</option>
          <option value="backup"${action === 'backup' ? ' selected' : ''}>Backup my data (works without AI)</option>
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
          ${['calendar', 'email', 'tasks', 'workflows', 'files', 'chats'].map((section) => `
            <label class="popover-check"><input type="checkbox" name="briefing_include" value="${section}"${(cfg.include || ['calendar', 'email', 'tasks', 'workflows', 'files', 'chats']).includes(section) ? ' checked' : ''}> <span>${section === 'calendar' ? 'Today on your calendar' : section === 'email' ? 'Unread email' : section === 'tasks' ? 'Open tasks' : section === 'workflows' ? 'Workflow runs needing attention' : section === 'files' ? 'New files' : 'New chats'}</span></label>`).join('')}
        </fieldset>
        <small class="settings-hint">Delivered as a chat message and saved under Deliveries. A plain list of updates — no model-written summary.</small>
      </div>
      <div id="autoBackupFields" class="${action === 'backup' ? '' : 'hidden'}">
        <label>Destination folder<input type="text" name="backup_destination" value="${escapeHtml(cfg.destination || '')}" class="provider-key-input" placeholder="Default backup folder"></label>
        <label>Keep newest<input type="number" name="backup_retention" min="1" max="100" value="${escapeHtml(String(cfg.retention || 7))}" class="provider-key-input"></label>
        <small class="settings-hint">Saves a copy of your data and checks it can be restored. You are told if it succeeds or fails.</small>
      </div>
      <fieldset class="hub-tools-field"><legend>Check first (optional) — run only on change</legend>
        <small class="settings-hint">A cheap check runs on schedule; the action — and any model spend — happens only when the checked value changes. The first check records a baseline.</small>
        <label>Check
          <select name="check_kind" id="autoCheckKind" class="provider-key-input">
            <option value=""${!check.kind ? ' selected' : ''}>No check — run every time</option>
            <option value="url"${check.kind === 'url' ? ' selected' : ''}>Web page text (URL)</option>
            <option value="file"${check.kind === 'file' ? ' selected' : ''}>Workspace file</option>
            <option value="internal"${check.kind === 'internal' ? ' selected' : ''}>Sangam counts</option>
          </select>
        </label>
        <div id="autoCheckFields" class="${check.kind ? '' : 'hidden'}">
          <label data-check-for="url">URL<input type="url" name="check_url" value="${escapeHtml(check.url || '')}" class="provider-key-input" placeholder="https://example.com/status"></label>
          <label data-check-for="file">File path (inside workspace)<input type="text" name="check_path" value="${escapeHtml(check.path || '')}" class="provider-key-input" placeholder="notes/watch.txt"></label>
          <label data-check-for="internal">Count
            <select name="check_source" class="provider-key-input">
              ${['email_unread', 'calendar_today', 'tasks', 'chats', 'files', 'workflows'].map((src) => `<option value="${src}"${check.source === src ? ' selected' : ''}>${src === 'email_unread' ? 'Unread email (new mail)' : src === 'calendar_today' ? 'Events today' : src === 'tasks' ? 'Open tasks' : src === 'workflows' ? 'Workflow runs needing attention' : src[0].toUpperCase() + src.slice(1)}</option>`).join('')}
            </select>
          </label>
          <label>Fire when
            <select name="check_compare" class="provider-key-input">
              ${[['changed', 'Value changes'], ['contains', 'Value contains text'], ['not_contains', 'Value stops containing text'], ['gt', 'Number greater than'], ['gte', 'Number at least'], ['lt', 'Number less than'], ['lte', 'Number at most']].map(([v, label]) => `<option value="${v}"${(check.compare || 'changed') === v ? ' selected' : ''}>${label}</option>`).join('')}
            </select>
          </label>
          <label>Text / number threshold<input type="text" name="check_threshold" value="${escapeHtml(String(check.threshold ?? ''))}" class="provider-key-input" placeholder="Only for contains / number comparisons"></label>
          <label>Extract pattern (optional regex, group 1)<input type="text" name="check_extract" value="${escapeHtml(check.extract_regex || '')}" class="provider-key-input" placeholder="Price: ([0-9.]+)"></label>
          <label class="popover-check"><input type="checkbox" name="check_fire_first"${check.fire_on_first ? ' checked' : ''}> <span><strong>Run on first check too</strong><small>Otherwise the first check only records a baseline</small></span></label>
          <label class="popover-check"><input type="checkbox" name="check_notify"${check.notify_on_change !== false ? ' checked' : ''}> <span><strong>Notify on change</strong><small>Unchanged checks never notify</small></span></label>
        </div>
      </fieldset>
      <label>End date (optional)<input type="date" name="expires_at" value="${escapeHtml(endDateValue(auto?.expires_at, cfg.timezone))}" class="provider-key-input">
        <small class="settings-hint">After this date the automation disables itself instead of running.</small></label>
      <label>Max runs (optional)<input type="number" name="max_runs" min="1" max="10000" value="${escapeHtml(String(cfg.max_runs || ''))}" class="provider-key-input" placeholder="No cap"></label>
      <label>Budget per run, USD (optional)<input type="number" name="budget_usd_per_run" min="0" step="0.01" value="${escapeHtml(String(cfg.budget_usd_per_run || ''))}" class="provider-key-input" placeholder="No cap">
        <small class="settings-hint">Refused before spending if the worst-case estimate is above this.</small></label>
      <label>Max model runs per day (optional)<input type="number" name="max_model_runs_per_day" min="1" max="10000" value="${escapeHtml(String(cfg.max_model_runs_per_day || ''))}" class="provider-key-input" placeholder="No cap"></label>
      <label>Max model runs (optional)<input type="number" name="max_model_runs" min="1" max="10000" value="${escapeHtml(String(cfg.max_model_runs || ''))}" class="provider-key-input" placeholder="No cap"></label>
      <label class="popover-check"><input type="checkbox" name="enabled"${auto?.enabled ? ' checked' : ''}> <span><strong>Switched on</strong><small>Off means saved but not running — switch it on when you are ready. A new automation starts off.</small></span></label>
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
  const backupFields = wrap.querySelector('#autoBackupFields');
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
    disarmFormBack(wrap);
    const ownedFocus = form.contains(document.activeElement)
      || (document.activeElement === document.body && form.getClientRects().length > 0);
    setWorkspaceDraftStatus(form, false);
    wrap.replaceChildren();
    if (ownedFocus) bodyEl.querySelector('#autoNew').focus();
  };
  armFormBack(wrap,
    async () => fingerprint() === baseline
      || confirmDiscardAutomationForm(form),
    closeForm);
  form.addEventListener('input', syncDraft);
  form.addEventListener('change', syncDraft);
  syncDraft();
  void getModels().then((models) => {
    if (!form.isConnected) return;
    if (models === null) {
      model.add(new Option('Models could not be loaded — the default model will be used', model.value));
      return;
    }
    const selected = model.value;
    const choices = models.filter((item) => typeof item?.id === 'string' && item.id);
    model.replaceChildren(new Option('Default model', ''), ...choices.map((item) => new Option(item.name || item.id, item.id)));
    if (selected && !choices.some((item) => item.id === selected)) model.add(new Option(selected, selected));
    model.value = selected;
  });

  triggerSel?.addEventListener('change', () => {
    cronWrap.classList.toggle('hidden', triggerSel.value !== 'custom');
    wrap.querySelector('#autoTimeWrap')?.classList.toggle(
      'hidden', !['daily', 'weekdays', 'weekends'].includes(triggerSel.value));
  });
  const syncCheckFields = () => {
    const kind = wrap.querySelector('#autoCheckKind')?.value || '';
    wrap.querySelector('#autoCheckFields')?.classList.toggle('hidden', !kind);
    wrap.querySelectorAll('[data-check-for]').forEach((label) => {
      label.hidden = label.dataset.checkFor !== kind;
    });
  };
  wrap.querySelector('#autoCheckKind')?.addEventListener('change', syncCheckFields);
  syncCheckFields();
  actionSel?.addEventListener('change', () => {
    agentFields.classList.toggle('hidden', actionSel.value !== 'agent');
    chatFields.classList.toggle('hidden', actionSel.value !== 'chat');
    briefingFields.classList.toggle('hidden', actionSel.value !== 'briefing');
    backupFields.classList.toggle('hidden', actionSel.value !== 'backup');
  });
  const cancel = wrap.querySelector('#autoFormCancel');
  cancel.addEventListener('click', async () => {
    if (saving) return;
    if (fingerprint() === baseline) { closeForm(); return; }
    if (await confirmDiscardAutomationForm(form)) closeForm();
  });

  form?.addEventListener('submit', async (e) => {
    e.preventDefault();
    if (saving) return;
    const fd = new FormData(form);
    if (!(fd.get('name') || '').trim()) {
      showToast({ type: 'error', title: 'Give the automation a name' });
      markInvalid(form.elements['name']);
      return;
    }
    const triggerChoice = fd.get('trigger');
    let triggerVal = triggerChoice;
    if (triggerChoice === 'custom') {
      triggerVal = (fd.get('cron') || '').trim();
      if (!triggerVal) {
        showToast({ type: 'error', title: 'Type the schedule code first', message: 'For example, 0 9 * * * means 9am every day.' });
        markInvalid(form.elements['cron']);
        return;
      }
    } else if (['daily', 'weekdays', 'weekends'].includes(triggerChoice)) {
      const time = (fd.get('schedule_time') || '').trim();
      if (time) triggerVal = `${triggerChoice}@${time}`;
    }
    const actionVal = fd.get('action');
    const config = savedAction === actionVal ? { ...savedConfig } : {};
    if (actionVal === 'agent') {
      const task = (fd.get('task') || '').trim();
      if (!task) {
        showToast({ type: 'error', title: 'Write what the agent should do' });
        markInvalid(form.elements['task']);
        return;
      }
      config.task = task;
      config.model = fd.get('model') || null;
    } else if (actionVal === 'briefing') {
      const include = fd.getAll('briefing_include');
      if (!include.length) {
        showToast({ type: 'error', title: 'Choose at least one briefing section' });
        markInvalid(form.querySelector('[name="briefing_include"]'));
        return;
      }
      config.include = include;
    } else if (actionVal === 'backup') {
      config.destination = (fd.get('backup_destination') || '').trim();
      config.retention = Number(fd.get('backup_retention') || 7);
      config.verify = true;
    } else {
      const message = (fd.get('message') || '').trim();
      if (!message) {
        showToast({ type: 'error', title: 'Write the message it should send you' });
        markInvalid(form.elements['message']);
        return;
      }
      config.message = message;
    }
    const checkKind = fd.get('check_kind');
    if (checkKind === 'url' && !(fd.get('check_url') || '').trim()) {
      showToast({ type: 'error', title: 'Write the web page address to check' });
      markInvalid(form.elements['check_url']); return;
    }
    if (checkKind === 'file' && !(fd.get('check_path') || '').trim()) {
      showToast({ type: 'error', title: 'Write the workspace file to check' });
      markInvalid(form.elements['check_path']); return;
    }
    if (checkKind && ['gt', 'gte', 'lt', 'lte'].includes(fd.get('check_compare'))
        && !Number.isFinite(Number((fd.get('check_threshold') || '').trim() || 'x'))) {
      showToast({ type: 'error', title: 'Write the number to compare against' });
      markInvalid(form.elements['check_threshold']); return;
    }
    if (checkKind && ['contains', 'not_contains'].includes(fd.get('check_compare'))
        && !(fd.get('check_threshold') || '').trim()) {
      showToast({ type: 'error', title: 'Write the text to look for' });
      markInvalid(form.elements['check_threshold']); return;
    }
    if (checkKind) {
      const compare = fd.get('check_compare') || 'changed';
      const rawThreshold = (fd.get('check_threshold') || '').trim();
      // Refine F: keep check keys the form does not show.
      const nextCheck = {
        ...(savedConfig.check || {}),
        kind: checkKind, compare,
        fire_on_first: !!fd.get('check_fire_first'),
        notify_on_change: !!fd.get('check_notify'),
      };
      delete nextCheck.url; delete nextCheck.path;
      delete nextCheck.source; delete nextCheck.threshold;
      delete nextCheck.extract_regex;
      if (checkKind === 'url') nextCheck.url = (fd.get('check_url') || '').trim();
      if (checkKind === 'file') nextCheck.path = (fd.get('check_path') || '').trim();
      if (checkKind === 'internal') nextCheck.source = fd.get('check_source');
      if (['gt', 'gte', 'lt', 'lte'].includes(compare)) nextCheck.threshold = Number(rawThreshold);
      else if (compare !== 'changed') nextCheck.threshold = rawThreshold;
      const extract = (fd.get('check_extract') || '').trim();
      if (extract) nextCheck.extract_regex = extract;
      config.check = nextCheck;
    } else {
      delete config.check;
    }
    const tzVal = (fd.get('timezone') || '').trim();
    if (tzVal) config.timezone = tzVal; else delete config.timezone;
    for (const capKey of ['max_runs', 'max_model_runs',
                          'budget_usd_per_run', 'max_model_runs_per_day']) {
      const raw = (fd.get(capKey) || '').trim();
      if (raw) config[capKey] = Number(raw); else delete config[capKey];
    }
    const payload = {
      name: fd.get('name').trim(),
      trigger: triggerVal,
      action: actionVal,
      config,
      enabled: !!fd.get('enabled'),
      expires_at: (fd.get('expires_at') || '').trim() || null,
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
      // P40-AUTO-AGENT: one key per create intent — a lost
      // response retried by hand returns the automation already
      // created instead of a second enabled schedule.
      const createScope = `auto-create:${submitted}`;
      const response = await apiFetch(path, {
        method: updating ? 'PUT' : 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(updating ? payload
          : { ...payload, idempotency_key: runIntentKey(createScope) }),
      });
      const savedBody = await response.json().catch(() => ({}));
      if (!updating) {
        automationId = savedBody.id;
        runIntentKeys.delete(createScope);
      }
      if (!form.isConnected) return;
      savedAction = actionVal;
      savedConfig = config;
      baseline = submitted;
      const listed = await loadAutomations(bodyEl);
      const schedulerOff = listed?.some((a) => a.id === automationId
        && a.scheduler_enabled === false);
      // P51B121-H: say plainly whether it will run — a new
      // automation is saved switched off, never auto-activated.
      // Refine F: switched on is not enough when scheduled runs
      // are off; never promise a schedule that will not fire.
      // Undoing never turns it on (restored config stays off).
      deletedToast(
        updating ? 'Automation updated' : 'Automation created',
        updating ? savedBody.undo_journal_id : null,
        () => loadAutomations(bodyEl),
        !payload.enabled
          ? 'It is switched off, so it will not run. Switch it on in the list when you are ready.'
          : schedulerOff
            ? `It is switched on, but ${SCHEDULER_OFF}`
            : 'It is switched on and will run on its schedule.');
      if (!form.isConnected) return;
      if (fingerprint() === submitted) {
        closeForm();
      } else {
        form.querySelector('h4').textContent = 'Edit automation';
        submit.textContent = 'Save';
      }
    } catch (err) {
      if (form.isConnected) {
        showToast({ type: 'error', title: 'Save failed', message: err?.message });
        // H4: a server refusal named the problem but left the
        // person hunting through a long form for the field.
        const msg = String(err?.message || '').toLowerCase();
        const blame = msg.includes('time zone') || msg.includes('timezone') ? 'timezone'
          : msg.includes('end date') ? 'expires_at'
          : msg.includes('schedule') ? 'cron'
          : msg.includes('name') ? 'name'
          : msg.includes('message') ? 'message'
          : msg.includes('task') ? 'task'
          : msg.includes('briefing') ? 'briefing_include'
          : msg.includes('web page') || msg.includes('url') ? 'check_url'
          : msg.includes('file') ? 'check_path'
          : msg.includes('backup') || msg.includes('folder') ? 'backup_destination'
          : null;
        if (blame === 'cron' && form.elements.trigger.value !== 'custom') {
          markInvalid(form.elements.trigger);
        } else if (blame) {
          markInvalid(form.querySelector(`[name="${blame}"]`));
        }
      }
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

// ---------------------------------------------------------------------------
// P3-29 result integrations: Slack / GitHub / webhook-out result posting.
// A triggered run posts its bounded result (run id, status, tokens,
// cost — never message text) to each matching enabled integration.
// Secrets are stored encrypted server-side and are never returned:
// the API only says whether one is set, and the form's secret field
// is left blank on edit to keep the stored one.
async function loadIntegrations(bodyEl) {
  const wrap = bodyEl.querySelector('#intgList');
  if (!wrap) return;
  const keptFocus = captureCardFocus(wrap);
  const mount = automationMounts.get(bodyEl);
  const revision = mount ? ++mount.integrationsRevision : 0;
  const current = () => wrap.isConnected && (!mount || mount.integrationsRevision === revision);
  try {
    const data = await (await apiFetch('/automation-integrations')).json();
    if (!current()) return;
    const allIntegrations = Array.isArray(data.integrations) ? data.integrations : [];
    wrap.dataset.loaded = '1';
    const integrations = allIntegrations.slice(0, 50);
    rememberCount('integrations', integrations.length);
    if (!integrations.length) {
      wrap.innerHTML = '<p class="settings-hint">No connections yet. Add one to send automatic-run results to Slack, GitHub, or another app.</p>';
      return;
    }
    wrap.innerHTML = (allIntegrations.length > 50 ? `<p class="settings-hint">Showing the first 50 of ${allIntegrations.length} connections.</p>` : '') + integrations.map((it) => {
      const scope = it.trigger_id ? `trigger ${it.trigger_id}` : 'all triggered runs';
      const secret = it.secret_set ? 'secret set' : 'no secret';
      return `
      <div class="hub-card${it.enabled ? '' : ' auto-disabled'}" data-id="${escapeHtml(it.id)}">
        <div class="hub-card-head">
          <i class="fa-solid fa-share-nodes" aria-hidden="true"></i>
          <strong>${escapeHtml(String(it.name || 'Untitled connection'))}</strong>
          <label class="switch auto-toggle" title="${it.enabled ? 'Disable' : 'Enable'}">
            <input type="checkbox" data-act="toggle"${it.enabled ? ' checked' : ''} aria-label="Connection ${escapeHtml(it.name)} on">
            <span class="switch-track"><span class="switch-thumb"></span></span>
          </label>
        </div>
        <div class="hub-tools">
          <span class="auto-badge">${escapeHtml({ slack: 'Slack', github: 'GitHub', webhook_out: 'Another app (web address)' }[it.type] || it.type)}</span>
          <span class="auto-badge" title="${escapeHtml(it.target || '')}">${escapeHtml(it.target || '—')}</span>
          <span class="auto-badge">${escapeHtml(scope)}</span>
          <span class="auto-badge">${escapeHtml(secret)}</span>
        </div>
        <div class="auto-runs" data-attempts><p class="settings-hint">Loading attempts…</p></div>
        <div class="hub-actions">
          <button class="btn-secondary btn-sm" data-act="test" data-auto-action aria-label="Test connection ${escapeHtml(it.name)}"${it.enabled ? '' : ' disabled data-stay-disabled="1" title="Switch it on first, then test it."'}><i class="fa-solid fa-vial" aria-hidden="true"></i> Test</button>
          <button class="btn-secondary btn-sm" data-act="edit" data-auto-action aria-label="Edit connection ${escapeHtml(it.name)}"><i class="fa-solid fa-pen" aria-hidden="true"></i> Edit</button>
          <button class="btn-secondary btn-sm hub-danger" data-act="del" data-auto-action title="Delete connection" aria-label="Delete connection ${escapeHtml(it.name)}"><i class="fa-solid fa-trash" aria-hidden="true"></i></button>
        </div>
      </div>`;
    }).join('');
    syncRovingTabStops(wrap, '[data-auto-action]');
    restoreCardFocus(wrap, keptFocus);
    wrap.querySelectorAll('.hub-card').forEach((card) => {
      const id = card.dataset.id;
      const integration = integrations.find((x) => x.id === id);
      card.querySelector('[data-act="toggle"]')?.addEventListener('change', async (event) => {
        const toggle = event.currentTarget;
        const enabled = toggle.checked;
        cardBusy(card, true);
        try {
          await apiFetch(`/automation-integrations/${encodeURIComponent(id)}`, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            // RAG-E: editable fields only (see trigger toggle).
            body: JSON.stringify({
              type: integration.type, name: integration.name,
              target: integration.target,
              trigger_id: integration.trigger_id, enabled,
            }),
          });
          showToast({ type: 'success', title: enabled ? 'Connection on' : 'Connection paused' });
          await loadIntegrations(bodyEl);
        } catch (err) {
          showToast({ type: 'error', title: 'Could not turn it on or off', message: err?.message });
          toggle.checked = !enabled;
          if (card.isConnected) cardBusy(card, false);
        }
      });
      card.querySelector('[data-act="test"]')?.addEventListener('click', async (e) => {
        const btn = e.currentTarget;
        cardBusy(card, true);
        try {
          // P41-AUTO-AGENT: one test post per intent.
          const testScope = `intg-test:${id}`;
          const res = await apiFetch(`/automation-integrations/${encodeURIComponent(id)}/test`, {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ idempotency_key: runIntentKey(testScope) }),
          });
          if (res.ok) runIntentKeys.delete(testScope);
          const result = await res.json().catch(() => ({}));
          if (!res.ok) throw new Error(plainApiMessage(res.status, result.detail));
          showToast({ type: result.posted ? 'success' : 'error', title: result.deduplicated ? 'Test already posted — not posted again' : (result.posted ? 'Test posted' : 'Test failed'), message: result.error || '' });
          await loadIntegrations(bodyEl);
        } catch (err) {
          showToast({ type: 'error', title: 'Test failed', message: err?.message });
          if (card.isConnected) cardBusy(card, false);
        }
      });
      card.querySelector('[data-act="edit"]')?.addEventListener('click', () => openIntegrationForm(bodyEl, integration));
      card.querySelector('[data-act="del"]')?.addEventListener('click', async () => {
        if (card.dataset.busy) return;
        card.dataset.busy = '1'; cardBusy(card, true);
        const approvedDelete = await showConfirmDialog({
          title: `Delete connection "${card.querySelector('strong').textContent}"?`,
          message: 'You can undo this straight after deleting. It comes back switched off without its secret, and its past send attempts do not come back.',
          confirmLabel: 'Delete',
        });
        if (!approvedDelete) { delete card.dataset.busy; cardBusy(card, false); return; }
        try {
          const deleted = await (await apiFetch(`/automation-integrations/${encodeURIComponent(id)}`, { method: 'DELETE' })).json().catch(() => ({}));
          deletedToast('Connection deleted', deleted.undo_journal_id,
            () => loadIntegrations(bodyEl));
          await loadIntegrations(bodyEl);
        } catch (err) {
          showToast({ type: 'error', title: 'Delete failed', message: err?.message });
          delete card.dataset.busy; if (card.isConnected) cardBusy(card, false);
        }
      });
      loadIntegrationAttempts(card, id);
    });
  } catch (e) {
    if (current()) loadError(wrap, 'connections', e, () => loadIntegrations(bodyEl));
  }
}

async function loadIntegrationAttempts(card, integrationId) {
  const wrap = card.querySelector('[data-attempts]');
  if (!wrap) return;
  try {
    const data = await (await apiFetch(`/automation-integrations/${encodeURIComponent(integrationId)}/attempts`)).json();
    const allAttempts = (Array.isArray(data.attempts) ? data.attempts : []).filter((a) => a && typeof a === 'object');
    const attempts = allAttempts.slice(0, 5);
    if (!attempts.length) {
      wrap.innerHTML = '<span>No results sent yet — they will be listed here.</span>';
      return;
    }
    wrap.innerHTML = (allAttempts.length > 5
      ? `<span>Showing the latest 5 of ${allAttempts.length} result posts.</span>` : '')
      + attempts.map((a) => {
      const label = a.run_id ? `run ${a.run_id} · ${a.run_status || ''}` : 'test post';
      const detail = a.status === 'posted'
        ? `posted${a.http_status ? ` (HTTP ${a.http_status})` : ''}`
        : `failed after ${a.attempts} ${a.attempts === 1 ? 'try' : 'tries'}${a.http_status ? ` (HTTP ${a.http_status})` : ''}${a.error ? ` — ${a.error}` : ''}`;
      return `<span title="${escapeHtml(humanizeLast(a.created_at))}"><i class="fa-solid ${a.status === 'posted' ? 'fa-check' : 'fa-xmark'}" aria-hidden="true"></i> ${escapeHtml(label)}: ${escapeHtml(detail)}</span>`;
    }).join('');
  } catch {
    // P44-UI37: this was a dead end ("reload this tab").
    if (wrap.isConnected) {
      wrap.innerHTML = '<span>Could not load result posts. '
        + '<button type="button" class="btn-secondary btn-sm" data-attempts-retry>Try again</button></span>';
      wrap.querySelector('[data-attempts-retry]')
        ?.addEventListener('click', () => loadIntegrationAttempts(card, integrationId));
    }
  }
}

async function openIntegrationForm(bodyEl, integration) {
  const wrap = bodyEl.querySelector('#intgFormWrap');
  if (!wrap || wrap.querySelector('[aria-busy="true"]')) return;
  if (!(await confirmDiscardForm(wrap, 'connection'))) return;
  let editId = integration?.id;
  const isEdit = !!integration;
  let triggers = [];
  let triggersLoaded = true;
  try {
    const data = await (await apiFetch('/run-triggers')).json();
    triggers = data.triggers || [];
  } catch {
    triggersLoaded = false;
  }
  const it = integration || {};
  const secretHint = {
    slack: 'Incoming-webhook URL — it is the credential, stored encrypted and never shown again.',
    github: 'Personal access token (Bearer) — stored encrypted and never shown again.',
    webhook_out: 'Optional HMAC key for the X-Sangam-Signature header — leave blank for unsigned posts.',
  };
  wrap.innerHTML = `
    <form class="hub-form" id="intgForm" novalidate>
      <h4>${isEdit ? 'Edit connection' : 'New connection'}</h4>
      <p class="settings-hint" data-load-warning role="alert" hidden>Your triggers could not be loaded, so the scope list may be incomplete. Saving is held so the scope is not widened to all triggered runs by mistake.</p>
      <button type="button" class="btn-secondary btn-sm" data-load-retry hidden>Try loading triggers again</button>
      <label>Type
        <select name="type" class="provider-key-input" id="intgType">
          <option value="slack"${it.type === 'slack' ? ' selected' : ''}>Slack channel</option>
          <option value="github"${it.type === 'github' ? ' selected' : ''}>GitHub (one issue per run)</option>
          <option value="webhook_out"${it.type === 'webhook_out' ? ' selected' : ''}>Another app (web address)</option>
        </select>
      </label>
      <label>Name<input type="text" name="name" required maxlength="200" value="${escapeHtml(it.name || '')}" class="provider-key-input" placeholder="e.g. Reports channel"></label>
      <label>Where results go<input type="text" name="target" required maxlength="500" value="${escapeHtml(it.target || '')}" class="provider-key-input" placeholder="Slack: #reports · GitHub: owner/repo · Webhook: https://example.com/hook"></label>
      <label>Secret code<input type="password" name="secret" maxlength="2000" value="" class="provider-key-input" placeholder="${isEdit ? 'Leave blank to keep the stored secret' : 'Required for Slack and GitHub'}" autocomplete="off"></label>
      <p class="settings-hint" id="intgSecretHint">${escapeHtml(secretHint[it.type] || secretHint.slack)}</p>
      <label>Only for trigger
        <select name="trigger_id" class="provider-key-input">
          <option value="">All triggered runs</option>
          ${it.trigger_id && !triggers.some((t) => t.id === it.trigger_id) ? `<option value="${escapeHtml(it.trigger_id)}" selected>Current trigger (not in the loaded list)</option>` : ''}
          ${triggers.map((t) => `<option value="${escapeHtml(t.id)}"${it.trigger_id === t.id ? ' selected' : ''}>${escapeHtml(t.name)}</option>`).join('')}
        </select>
      </label>
      <label><input type="checkbox" name="enabled"${isEdit && it.enabled ? ' checked' : ''}> Switched on <span class="settings-hint">(a new connection starts off — switch it on when you are ready)</span></label>
      <div class="hub-actions">
        <button type="submit" class="btn-primary btn-sm">${isEdit ? 'Save connection' : 'Create connection'}</button>
        <button type="button" class="btn-secondary btn-sm" data-cancel>Cancel</button>
      </div>
    </form>`;
  wrap.scrollIntoView({ behavior: prefersReducedMotion() ? 'auto' : 'smooth', block: 'nearest' });
  addPasswordShowHide(wrap.querySelector('[name="secret"]'), 'secret');
  wrap.querySelector('[name="name"]')?.focus({ preventScroll: true });
  const typeSelect = wrap.querySelector('#intgType');
  typeSelect?.addEventListener('change', () => {
    const hint = wrap.querySelector('#intgSecretHint');
    if (hint) hint.textContent = secretHint[typeSelect.value] || '';
  });
  const form = wrap.querySelector('form');
  wireFormDirty(form);
  armFormBack(wrap, () => confirmDiscardForm(wrap, 'connection'),
    () => closeFormWrap(wrap, bodyEl.querySelector('#intgNew')));
  const warning = wrap.querySelector('[data-load-warning]');
  const loadRetry = wrap.querySelector('[data-load-retry]');
  const syncWarning = () => { warning.hidden = loadRetry.hidden = triggersLoaded; };
  syncWarning();
  loadRetry.addEventListener('click', async () => {
    loadRetry.disabled = true;
    try {
      const data = await (await apiFetch('/run-triggers')).json();
      triggers = data.triggers || []; triggersLoaded = true;
      const sel = form.elements.trigger_id; const keep = sel.value;
      sel.replaceChildren(new Option('All triggered runs', ''),
        ...triggers.map((t) => new Option(t.name, t.id)));
      if (keep && !triggers.some((t) => t.id === keep)) sel.add(new Option('Current trigger (not in the loaded list)', keep));
      sel.value = keep;
    } catch { /* warning stays */ }
    loadRetry.disabled = false; syncWarning();
  });
  wrap.querySelector('[data-cancel]').addEventListener('click', async () => {
    if (await confirmDiscardForm(wrap, 'connection')) closeFormWrap(wrap, bodyEl.querySelector('#intgNew'));
  });
  let saving = false;
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (saving) return;
    const data = Object.fromEntries(new FormData(form).entries());
    const fail = (title, field) => { showToast({ type: 'error', title }); markInvalid(field); };
    if (!(data.name || '').trim()) return fail('Give the connection a name', form.elements.name);
    if (!(data.target || '').trim()) return fail('Write where results should be posted', form.elements.target);
    if (!editId && data.type !== 'webhook_out' && !(data.secret || '').trim()) {
      return fail(data.type === 'slack' ? 'Paste the Slack incoming-webhook address as the secret' : 'Paste the GitHub token as the secret', form.elements.secret);
    }
    if (!triggersLoaded) {
      showToast({ type: 'error', title: 'Triggers could not be loaded — the scope was not widened; try loading them again before saving' });
      loadRetry.focus(); return;
    }
    const payload = {
      type: data.type, name: data.name.trim(), target: data.target.trim(),
      secret: (data.secret || '').trim() || null,
      trigger_id: data.trigger_id || null,
      enabled: form.elements.enabled.checked,
    };
    const submitted = formFingerprint(form);
    const wasEdit = Boolean(editId);
    saving = true;
    form.setAttribute('aria-busy', 'true');
    form.querySelector('[type="submit"]').disabled = true;
    try {
      const path = wasEdit ? `/automation-integrations/${encodeURIComponent(editId)}` : '/automation-integrations';
      // P41-AUTO-AGENT: one key per create intent (scope carries
      // no secret value).
      const createScope = `intg-create:${payload.type}:${payload.name}:${payload.target}:${payload.trigger_id || ''}`;
      const res = await apiFetch(path, {
        method: wasEdit ? 'PUT' : 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(wasEdit ? payload
          : { ...payload, idempotency_key: runIntentKey(createScope) }),
      });
      if (!wasEdit && res.ok) runIntentKeys.delete(createScope);
      const result = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(plainApiMessage(res.status, result.detail));
      if (result.id) editId = result.id;
      const changed = form.isConnected && formFingerprint(form) !== submitted;
      showToast({ type: 'success', title: wasEdit ? 'Connection saved' : 'Connection created',
        message: changed ? 'Words changed while saving are still unsaved.' : '' });
      await loadIntegrations(bodyEl);
      if (!form.isConnected) return;
      if (changed) {
        formBaselines.set(form, submitted);
        form.dataset.dirty = 'true';
        form.querySelector('h4').textContent = 'Edit connection';
        form.querySelector('[type="submit"]').textContent = 'Save connection';
        form.elements.secret.value = '';
      } else closeFormWrap(wrap, bodyEl.querySelector('#intgNew'));
    } catch (err) {
      showToast({ type: 'error', title: 'Could not save connection', message: err?.message });
      const msg = String(err?.message || '').toLowerCase();
      if (msg.includes('secret') || msg.includes('token') || msg.includes('webhook')) markInvalid(form.elements.secret);
      else if (msg.includes('target') || msg.includes('where') || msg.includes('address') || msg.includes('repo')) markInvalid(form.elements.target);
      else if (msg.includes('name')) markInvalid(form.elements.name);
    } finally {
      saving = false;
      if (form.isConnected) {
        form.removeAttribute('aria-busy');
        form.querySelector('[type="submit"]').disabled = false;
      }
    }
  });
}
