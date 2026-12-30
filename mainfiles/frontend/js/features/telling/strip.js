/**
 * Telling strip — P47-TELLING (REQ-C-V5 / REQ-I-16).
 *
 * Sangam tells him, calmly: a strip under the approval strip with at
 * most three needs-you/urgent tellings ("Got it" acknowledges), one
 * quiet line for finished-work updates, and nothing at all when
 * there is nothing to say or quiet hours are holding things back.
 * Approval tellings are not repeated here — the approval strip above
 * is their action surface; they still count in the spoken sentence
 * and in "what needs me?".
 *
 * On open it POSTs /telling/collect (next-open digest: fresh
 * approvals/reminders/calendar/budget are queued deterministically,
 * no model), then polls GET /telling once a minute. When the server
 * hands back a speak sentence (voice session active, or urgent +
 * his spoken-urgent opt-in), it is spoken once through the existing
 * voice controller and marked spoken so it is never repeated.
 */
import { apiFetch, apiPost } from '../../shared/http.js';
import { escapeHtml } from '../../shared/utils.js';
import { showToast } from '../../shared/toast.js';

const POLL_MS = 60000; // calm: telling must never feel like nagging
let wired = false;
let lastSignature = '';
let refreshInFlight = false;
let tellingEtag = null; // P48-UI41: conditional 60 s poll (P40 pattern)

const spokenThisSession = new Set();
// FIX46-D: bounded — one id per telling spoken this session,
// kept for the page life. The server marks spoken tellings, so
// only the recent ids can ever be re-offered; past the cap the
// oldest simply rely on that server mark again.
const SPOKEN_CAP = 512;
async function speakOnce(speak) {
  if (!speak?.text || !speak.event_ids?.length) return;
  // FIX2-CHAT: if marking spoken failed after speaking, the next
  // poll repeated the same sentence every minute. Remember ids
  // for this session so a telling is spoken at most once here.
  const fresh = speak.event_ids.filter((id) => !spokenThisSession.has(id));
  if (!fresh.length) return;
  fresh.forEach((id) => spokenThisSession.add(id));
  while (spokenThisSession.size > SPOKEN_CAP) {
    spokenThisSession.delete(spokenThisSession.values().next().value);
  }
  try {
    const { speak: speakText } = await import('../voice/controller.js');
    await speakText(speak.text);
    await apiPost('/telling/spoken', { event_ids: speak.event_ids });
  } catch { /* voice unavailable: the strip still shows it */ }
}

function itemHtml(event) {
  const urgent = event.importance === 'urgent';
  return `
    <div class="approval-strip-item" data-telling-id="${escapeHtml(event.id)}">
      <div class="approval-strip-main">
        <strong>${urgent ? 'Urgent: ' : ''}${escapeHtml(event.title)}</strong>
        ${event.body ? `<span class="settings-hint">${escapeHtml(event.body)}</span>` : ''}
        ${event.escalated ? '<span class="settings-hint">Still waiting — telling you once more.</span>' : ''}
      </div>
      <div class="approval-strip-actions">
        <button class="btn-secondary btn-sm" data-telling-ack
          aria-label="Got it: ${escapeHtml(event.title)}">Got it</button>
      </div>
    </div>`;
}

export function initTellingStrip() {
  if (wired) return;
  const strip = document.getElementById('tellingStrip');
  if (!strip) return;
  wired = true;
  const listEl = strip.querySelector('[data-telling-strip-list]');
  // FIX6: if a telling strip was showing last time, reserve its
  // height from first paint until the collect settles; inserting
  // it above the conversation pushed everything down (CLS).
  try {
    const remembered = Number(localStorage.getItem('sg-telling-h'));
    if (remembered > 0) {
      strip.style.setProperty('--sg-telling-h', `${Math.min(remembered, 320)}px`);
      strip.classList.add('sg-reserve');
      strip.hidden = false;
    }
  } catch { /* private mode */ }

  function render(data) {
    const needs = (data.needs_you || []).filter((e) => e.source !== 'approval');
    const info = data.info || [];
    const signature = [
      needs.map((e) => `${e.id}:${e.escalated ? 1 : 0}`).join(','),
      info.map((e) => e.id).join(','),
      data.held_count || 0,
    ].join('|');
    if (signature === lastSignature) return;
    lastSignature = signature;
    strip.classList.remove('sg-reserve');
    if (!needs.length && !info.length) {
      strip.hidden = true;
      listEl.innerHTML = '';
      try { localStorage.removeItem('sg-telling-h'); } catch { /* private mode */ }
      return;
    }
    strip.hidden = false;
    const shown = needs.slice(0, 3);
    const moreNeeds = needs.length - shown.length;
    let html = shown.map(itemHtml).join('');
    if (moreNeeds > 0) {
      html += `<div class="approval-strip-item"><div class="approval-strip-main">
        <span class="settings-hint">And ${moreNeeds} more waiting for you.</span></div>
        <div class="approval-strip-actions">
          <button class="btn-secondary btn-sm" data-telling-view>View all</button>
        </div></div>`;
    }
    if (info.length) {
      html += `<div class="approval-strip-item"><div class="approval-strip-main">
        <span class="settings-hint">${info.length} update${info.length === 1 ? '' : 's'} finished while you were away.</span></div>
        <div class="approval-strip-actions">
          <button class="btn-secondary btn-sm" data-telling-view aria-label="View ${info.length === 1 ? 'this update' : 'these updates'}">View</button>
          <button class="btn-secondary btn-sm" data-telling-dismiss-info>Dismiss</button>
        </div></div>`;
    }
    if (data.held_count) {
      html += `<div class="approval-strip-item"><div class="approval-strip-main">
        <span class="settings-hint">${data.held_count} more held until quiet hours end.</span></div></div>`;
    }
    listEl.innerHTML = html;
    try { localStorage.setItem('sg-telling-h', String(Math.round(strip.getBoundingClientRect().height))); }
    catch { /* private mode */ }
    listEl.querySelectorAll('[data-telling-ack]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        if (btn.disabled) return;
        btn.disabled = true;
        const id = btn.closest('[data-telling-id]')?.dataset.tellingId;
        try {
          await apiPost(`/telling/${encodeURIComponent(id)}/ack`, {});
          lastSignature = '';
          tellingEtag = null; // P48 seam: ack changed the digest
          await refresh(false);
        } catch (err) {
          showToast({ type: 'error', title: 'Could not mark that done', message: err?.message || String(err) });
          btn.disabled = false;
        }
      });
    });
    listEl.querySelectorAll('[data-telling-view]').forEach((btn) => {
      btn.addEventListener('click', () => {
        import('../notifications/notifications.js')
          .then((m) => m.openNotificationsPanel())
          .catch(() => showToast({ type: 'error', title: 'Could not open notifications', message: 'Reload Sangam and try again.' }));
      });
    });
    listEl.querySelector('[data-telling-dismiss-info]')?.addEventListener('click', async (event) => {
      const btn = event.currentTarget;
      if (btn.disabled) return;
      btn.disabled = true;
      try {
        await apiPost('/telling/ack-all', { importance: 'info' });
        lastSignature = '';
        tellingEtag = null; // P48 seam: ack changed the digest
        await refresh(false);
      } catch (err) {
        showToast({ type: 'error', title: 'Could not dismiss updates', message: err?.message || String(err) });
        btn.disabled = false;
      }
    });
  }

  let refreshQueued = false;
  async function refresh(collect) {
    // FIX2-CHAT: an ack during an in-flight poll was dropped, so
    // "Got it" appeared to do nothing until the next minute poll.
    if (refreshInFlight) { refreshQueued = true; return; }
    if (document.hidden && !collect) return;
    refreshInFlight = true;
    try {
      let data;
      if (collect) {
        // RJ-D: apiPost returns the Response; treating it as the
        // digest JSON left needs_you/info undefined, so the
        // next-open strip never showed until the 60s poll.
        data = await (await apiPost('/telling/collect', {})).json();
      } else {
        const res = await apiFetch('/telling', {
          headers: tellingEtag ? { 'X-Sangam-If-None-Match': tellingEtag } : {},
        });
        if (res.status === 304) return; // unchanged: keep the strip
        tellingEtag = res.headers.get('etag') || tellingEtag;
        data = await res.json();
      }
      if (!data || data.enabled === false) {
        strip.classList.remove('sg-reserve');
        strip.hidden = true;
        // FIX2-CHAT: forget the signature too — re-enabling with
        // the same digest must show the strip again, not stay
        // hidden behind the unchanged-signature shortcut.
        lastSignature = '';
        return;
      }
      render(data);
      void speakOnce(data.speak);
    } catch { /* strip stays as-is; next poll retries */ } finally {
      refreshInFlight = false;
      if (refreshQueued) { refreshQueued = false; void refresh(false); }
    }
  }

  void refresh(true); // next-open digest
  // FIX6-SPEED: skip polls while hidden (visibilitychange above
  // refreshes on return) — a background tab was fetching every
  // minute for a strip nobody could see.
  window.setInterval(() => { if (!document.hidden) void refresh(false); }, POLL_MS);
  // FIX2-CHAT: polls skip while hidden; refresh on return instead
  // of showing a stale strip for up to another minute.
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden) void refresh(false);
  });
}
