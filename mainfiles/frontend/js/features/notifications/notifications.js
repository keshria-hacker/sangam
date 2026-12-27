/**
 * Notifications — header bell + popup panel for the notifications API
 * (OPT-7, D-OPT7-6).
 *
 * The API (GET /notifications, POST /notifications/{id}/read,
 * POST /notifications/reconcile) already worked; there was no UI entry
 * point. The bell lives in the sidebar footer and the mobile topbar
 * ([data-notifications-bell]); the panel is #notificationsPanel in
 * index.html, styled on the profile-popup pattern.
 */
import { apiFetch, apiPost } from '../../shared/http.js';
import { showToast } from '../../shared/toast.js';
import {
  popOverlayHistory, pushOverlayHistory,
} from '../../shared/focus_trap.js';


let wired = false;
let closePanelForBack = null; // RL-E: stable Back closer
let loadSeq = 0;
let undoLoadSeq = 0; // FIX2-CHAT: sequence undo loads like notifications
let notificationsEtag = null; // FIX2-PERF: bell reopen revalidates

// P48-UI41: a malformed row (null, id-less, a non-list payload)
// crashed renderList and read as a load failure, hiding the good
// notifications. Normalise at ingress; good rows always render.
function normalizeNotes(rows) {
  if (!Array.isArray(rows)) return [];
  return rows.filter((note) => note && typeof note === 'object' && note.id != null);
}

function setBadge(unread) {
  for (const badge of document.querySelectorAll('[data-notifications-badge]')) {
    badge.hidden = !(unread > 0);
    // The API returns at most the latest 50, so 50 means "50 or more".
    badge.textContent = unread >= 50 ? '50+' : String(unread);
  }
  // The count is visible in the badge, so it belongs in the bell's
  // name too — "Notifications" alone hid how many were waiting.
  for (const bell of document.querySelectorAll('[data-notifications-bell]')) {
    bell.setAttribute('aria-label', unread > 0
      ? `Notifications (${unread >= 50 ? '50 or more' : unread} unread)`
      : 'Notifications');
  }
}

function setExpanded(open) {
  for (const bell of document.querySelectorAll('[data-notifications-bell]')) {
    bell.setAttribute('aria-expanded', String(open));
  }
}

function renderList(panel, notes) {
  const list = panel.querySelector('[data-notifications-list]');
  const status = panel.querySelector('[data-notifications-status]');
  if (!list || !status) return;
  const unread = notes.filter((n) => !n.read).length;
  setBadge(unread);
  status.textContent = !notes.length
    ? 'No notifications yet.'
    : notes.length >= 50
      ? `Showing the latest 50 notifications · ${unread} unread in these`
      : `${notes.length} notification${notes.length === 1 ? '' : 's'} · ${unread} unread`;
  list.replaceChildren(...notes.map((note) => {
    const item = document.createElement('li');
    item.className = 'notif-item' + (note.read ? '' : ' notif-unread');
    const title = document.createElement('strong');
    title.textContent = note.title || 'Notification';
    title.style.overflowWrap = 'anywhere';
    item.append(title);
    if (note.body) {
      const body = document.createElement('p');
      body.textContent = note.body;
      body.style.overflowWrap = 'anywhere';
      item.append(body);
    }
    // RK-D: a notification that says "open the run" must open it.
    // RP-C: the same for every other kind Sangam records — a
    // background reply, calendar/life reminder, backup or agent
    // task note had no way to reach the thing it named.
    const openTarget = {
      workflow: ['work', 'workflows', 'Open workflow'],
      automation: ['work', 'automations', 'Open automation'],
      calendar: ['work', 'calendar', 'Open calendar'],
      life: ['work', 'calendar', 'Open calendar'],
      backup: ['settings', 'backups', 'Open backups'],
      agent_run: ['work', 'activity', 'Open activity'],
      // RQ-A: a routed typed decision waits with the run's approval
      // in Activity (the gate panel shows the decision there).
      decision: ['work', 'activity', 'Open activity'],
    }[note.source_type];
    const openChatId = note.source_type === 'chat' && note.source_id
      ? note.source_id : null;
    if (openTarget || openChatId) {
      const open = document.createElement('button');
      open.type = 'button';
      open.className = 'btn-secondary btn-sm';
      open.textContent = openChatId ? 'Open chat' : openTarget[2];
      open.setAttribute('aria-label', `Open: ${note.title || 'notification'}`);
      open.addEventListener('click', async () => {
        if (open.disabled) return;
        open.disabled = true;
        if (!note.read) {
          try { await apiPost(`/notifications/${encodeURIComponent(note.id)}/read`, {}); }
          catch { /* opening still works; it stays unread honestly */ }
        }
        panel.hidden = true;
        setExpanded(false);
        if (closePanelForBack) popOverlayHistory(closePanelForBack);
        try {
          if (openChatId) {
            const { openChat } = await import('../sidebar/sidebar.js');
            await openChat(openChatId);
          } else {
            const { showToolSection } = await import('../tabs/tabs.js');
            showToolSection(openTarget[0], openTarget[1]);
          }
        } catch {
          showToast({ type: 'error', title: 'Could not open it',
            message: 'Reload Sangam and try again.' });
        }
      });
      item.append(open);
    } else if (note.source_type === 'ingress') {
      // RQ-A: sent in from outside Sangam — there is no screen to
      // open for it, so say so plainly instead of a dead button.
      const hint = document.createElement('p');
      hint.className = 'settings-hint';
      const from = String(note.source_id || '').trim();
      hint.textContent = from && from !== 'api'
        ? `Sent in from outside Sangam (${from}) — nothing to open here.`
        : 'Sent in from outside Sangam — nothing to open here.';
      item.append(hint);
    }
    if (!note.read) {
      const mark = document.createElement('button');
      mark.type = 'button';
      mark.className = 'btn-secondary btn-sm';
      mark.textContent = 'Mark read';
      mark.setAttribute('aria-label', `Mark “${note.title || 'notification'}” read`);
      mark.addEventListener('click', async () => {
        // aria-disabled alone does not stop clicks.
        if (mark.disabled) return;
        mark.disabled = true;
        const hadFocus = document.activeElement === mark;
        try {
          await apiPost(`/notifications/${encodeURIComponent(note.id)}/read`, {});
          await loadNotifications(panel);
          if (hadFocus && !panel.hidden && document.activeElement === document.body) {
            const nextMark = panel.querySelector('[data-notifications-list] button');
            (nextMark || panel.querySelector('[data-notifications-close]'))?.focus();
          }
        } catch (error) {
          status.textContent = `Could not mark the notification read. ${error.message}`;
          mark.disabled = false;
        }
      });
      item.append(mark);
    }
    return item;
  }));
}

// P49-UNDO: the undo journal, in plain words, under the
// notifications. Each entry undoes once; a conflict (changed
// since, already undone) is shown as the server's plain sentence,
// never swallowed. Retention is stated, not silent.
async function loadUndoList(panel) {
  const section = panel.querySelector('[data-undo-section]');
  const list = panel.querySelector('[data-undo-list]');
  const status = panel.querySelector('[data-undo-status]');
  if (!section || !list || !status) return;
  const seq = ++undoLoadSeq;
  try {
    const data = await (await apiFetch('/undo?limit=10')).json();
    // FIX2-CHAT: a slow earlier load must not overwrite the list
    // after an undo (the undone entry reappeared, clickable).
    if (seq !== undoLoadSeq || !panel.isConnected) return;
    const entries = Array.isArray(data?.entries)
      ? data.entries.filter((e) => e && e.id && e.label) : [];
    section.hidden = false;
    if (!entries.length) {
      status.textContent = 'Nothing to undo right now.';
      list.replaceChildren();
      return;
    }
    status.textContent = data.retention || '';
    list.replaceChildren(...entries.map((entry) => {
      const item = document.createElement('li');
      item.className = 'notif-item';
      const title = document.createElement('strong');
      title.textContent = entry.label;
      title.style.overflowWrap = 'anywhere';
      const undo = document.createElement('button');
      undo.type = 'button';
      undo.className = 'btn-secondary btn-sm';
      undo.textContent = 'Undo';
      undo.setAttribute('aria-label', `Undo: ${entry.label}`);
      undo.addEventListener('click', async () => {
        if (undo.disabled) return;
        undo.disabled = true;
        const hadFocus = document.activeElement === undo;
        try {
          const response = await apiPost(
            `/undo/${encodeURIComponent(entry.id)}`, {});
          const result = await response.json().catch(() => null);
          showToast({ type: 'success', title: 'Undone',
            message: result?.message || entry.label });
          await loadUndoList(panel);
          // FIX2-CHAT: the clicked button is gone after reload —
          // keep keyboard focus in the panel, not on <body>.
          if (hadFocus && !panel.hidden && document.activeElement === document.body) {
            (panel.querySelector('[data-undo-list] button')
              || panel.querySelector('[data-notifications-close]'))?.focus();
          }
        } catch (error) {
          status.textContent = error.message;
          undo.disabled = false;
        }
      });
      item.append(title, undo);
      return item;
    }));
  } catch {
    if (seq !== undoLoadSeq) return;
    // The bell still works without the undo list; hide the
    // section rather than showing a stale or broken one.
    section.hidden = true;
  }
}

async function loadNotifications(panel) {
  void loadUndoList(panel);
  const status = panel.querySelector('[data-notifications-status]');
  const list = panel.querySelector('[data-notifications-list]');
  const seq = ++loadSeq;
  const prevStatus = status?.textContent || '';
  // P31-UI24: reopening showed the previous list as if current while
  // the reload ran, and a slow earlier load could overwrite a newer
  // one. Say it is loading, mark the list busy, sequence the loads.
  if (status) status.textContent = 'Loading notifications…';
  list?.setAttribute('aria-busy', 'true');
  try {
    const res = await apiFetch('/notifications', {
      headers: notificationsEtag ? { 'X-Sangam-If-None-Match': notificationsEtag } : {},
    });
    if (!panel.isConnected || seq !== loadSeq) return;
    if (res.status === 304) {
      // Unchanged: rendered list is still exact.
      if (status) status.textContent = prevStatus;
      return;
    }
    notificationsEtag = res.headers.get('etag') || notificationsEtag;
    const data = await res.json();
    if (!panel.isConnected || seq !== loadSeq) return;
    renderList(panel, normalizeNotes(data?.notifications));
  } catch (error) {
    notificationsEtag = null; // retry must fetch in full, not revalidate
    if (!panel.isConnected || seq !== loadSeq || !status) return;
    // A failed load must not leave the stale list looking current,
    // and must offer the retry in place. P41-UI34: shown notes stay,
    // labelled possibly out of date, instead of being wiped.
    const shown = Boolean(list?.children.length);
    if (!list?.children.length) list?.replaceChildren();
    status.textContent = shown
      ? `Could not refresh notifications. ${error.message} The ones below may be out of date. `
      : `Could not load notifications. ${error.message} `;
    const retry = document.createElement('button');
    retry.type = 'button';
    retry.className = 'btn-secondary btn-sm';
    retry.setAttribute('data-notifications-retry', '');
    retry.textContent = 'Try again';
    retry.addEventListener('click', () => void loadNotifications(panel));
    status.append(retry);
  } finally {
    if (seq === loadSeq) list?.removeAttribute('aria-busy');
  }
}

export function initNotifications() {
  if (wired) return;
  wired = true;
  const panel = document.getElementById('notificationsPanel');
  if (!panel) return;
  const bells = [...document.querySelectorAll('[data-notifications-bell]')];
  if (!bells.length) return;

  const close = () => {
    popOverlayHistory(close);
    const hadFocus = panel.contains(document.activeElement);
    panel.hidden = true;
    setExpanded(false);
    if (hadFocus) restoreFocus();
  };
  const restoreFocus = () => {
    // P51B124-H: on desktop the bell is hidden; focusing it (or
    // nothing) stranded keyboard focus. Land on the Chat tab.
    const bell = bells.find((b) => b.checkVisibility());
    (bell || document.getElementById('mainTab'))?.focus();
  };
  closePanelForBack = close;
  const toggle = () => {
    const willOpen = panel.hidden;
    panel.hidden = !willOpen;
    setExpanded(willOpen);
    if (willOpen) {
      pushOverlayHistory(close); // RL-E: Back closes it
      void loadNotifications(panel);
    } else {
      popOverlayHistory(close);
    }
  };
  for (const bell of bells) bell.addEventListener('click', toggle);
  panel.querySelector('[data-notifications-close]')?.addEventListener('click', close);
  // FIN-5 (M-P53): inbox cross-link — briefings live in Work ›
  // Automations, where each briefing automation has its Deliveries list.
  // FIX26-C: that is the one Automations home; the Agents page no
  // longer carries a second copy of the same screen.
  panel.querySelector('[data-notifications-briefings]')?.addEventListener('click', () => {
    close();
    import('../tabs/tabs.js').then(({ showToolSection }) =>
      showToolSection('work', 'automations'))
      .catch(() => showToast({ type: 'error', title: 'Could not open briefing deliveries', message: 'Reload Sangam and try again.' }));
  });
  // P3-66: push-channel cross-link — opens Settings (General, where the
  // Push notifications section renders); no deep-link plumbing exists
  // for a settings section, so the section itself is the landing spot.
  panel.querySelector('[data-notifications-push]')?.addEventListener('click', () => {
    close();
    import('../settings/open.js').then(({ openSettings }) => openSettings())
      .catch(() => showToast({ type: 'error', title: 'Could not open push notification settings', message: 'Reload Sangam and try again.' }));
  });
  panel.querySelector('[data-notifications-reconcile]')?.addEventListener('click', async (event) => {
    const button = event.currentTarget;
    const status = panel.querySelector('[data-notifications-status]');
    if (button.disabled) return;
    button.disabled = true;
    try {
      await apiPost('/notifications/reconcile', {});
      await loadNotifications(panel);
    } catch (error) {
      if (status) status.textContent = `Could not check notifications again. ${error.message}`;
    } finally {
      button.disabled = false;
    }
  });
  document.addEventListener('click', (event) => {
    if (!panel.hidden && !panel.contains(event.target)
      && !event.target.closest('[data-notifications-bell]')) close();
  });
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && !panel.hidden) close();
  });
  // Badge count on load (quiet failure: a badge that cannot load stays hidden).
  apiFetch('/notifications?unread_only=true').then((r) => r.json()).then((data) => {
    if (panel.isConnected) setBadge(normalizeNotes(data?.notifications).length);
  }).catch(() => {});
}

/** D-SB-14: the sidebar bell is gone, so the command palette is the
 *  desktop entry point to the inbox ("Open notifications"). Opens the
 *  panel and loads it, whether or not any bell is visible — the mobile
 *  topbar bell still exists, so `initNotifications` stays wired. */
export function openNotificationsPanel() {
  const panel = document.getElementById('notificationsPanel');
  if (!panel) return;
  const wasHidden = panel.hidden;
  panel.hidden = false;
  setExpanded(true);
  if (wasHidden && closePanelForBack) {
    pushOverlayHistory(closePanelForBack); // RL-E: Back closes it
  }
  // P51B124-H: opened from Ctrl+P, focus stayed on the Chat tab
  // behind the panel; move it to the panel's Close button.
  panel.querySelector('[data-notifications-close]')?.focus();
  void loadNotifications(panel);
}
