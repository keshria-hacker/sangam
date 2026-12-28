/**
 * Calendar — Work › Calendar (Phase 7 P7-8).
 *
 * Month / week / agenda over GET /calendar/events (expanded
 * occurrences), an inline editor (create/edit/delete, recurrence,
 * reminders, skip-one-occurrence), iCal import, subscription
 * (subscribe URL + sync) and .ics export. Sidebar unchanged: this is
 * a Work section, reachable from the feature registry / palette.
 */
import { apiFetch } from '../../shared/http.js';
import { showToast } from '../../shared/toast.js';
import { escapeHtml, syncRovingTabStops } from '../../shared/utils.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { renderLifeSection } from './life.js';
import { getSetting } from '../../shared/settings_store.js';
import { popOverlayHistory, pushOverlayHistory } from '../../shared/focus_trap.js';
import { wireFormDraft } from '../../shared/inline_editor_back.js';

// P27-UI20: mark + focus the blamed field (toast/status words stay);
// typing or picking clears it. Copied per lazy module, as rounds 17-19.
function markInvalid(field) {
  if (!field) return;
  field.setAttribute('aria-invalid', 'true');
  const clear = () => field.removeAttribute('aria-invalid');
  field.addEventListener('input', clear, { once: true });
  field.addEventListener('change', clear, { once: true });
  field.focus();
}

// One submit in flight per form: returns a release function, or
// null when this submit is a duplicate of one still running.
function guardSubmit(ev) {
  const btn = ev.target.querySelector('[type="submit"]');
  if (!btn || btn.disabled) return null;
  btn.disabled = true;
  return () => { btn.disabled = false; };
}


const TZ = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';

function startOfDay(d) { const x = new Date(d); x.setHours(0, 0, 0, 0); return x; }
// H3: calendar arithmetic, not +24h — across a DST change the
// fixed-millisecond version drifted an hour and the window end
// clipped events at the boundary.
function addDays(d, n) {
  const x = new Date(d);
  x.setDate(x.getDate() + n);
  return x;
}
// H3: an all-day event's date is a date in ITS timezone, not the
// viewer's. A New York all-day Dec 28 shown in Kolkata used to
// appear on both Dec 28 and Dec 29 (plain instant overlap).
function dateKeyInZone(iso, timeZone) {
  try {
    const parts = new Intl.DateTimeFormat('en-CA', {
      timeZone: timeZone || TZ, year: 'numeric', month: '2-digit',
      day: '2-digit',
    }).formatToParts(new Date(iso));
    const get = (type) => parts.find((p) => p.type === type)?.value;
    return `${get('year')}-${get('month')}-${get('day')}`;
  } catch {
    const d = new Date(iso);
    return Number.isNaN(d.getTime()) ? '' : localDateKey(d);
  }
}
function localDateKey(d) {
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}
function dateFromKey(key) {
  const [y, m, day] = key.split('-').map(Number);
  return new Date(y, m - 1, day);
}
function reminderLabel(minutes) {
  if (minutes === 0) return 'At start';
  if (minutes % 1440 === 0) {
    const days = minutes / 1440;
    return `${days} day${days === 1 ? '' : 's'} before`;
  }
  if (minutes % 60 === 0) {
    const hours = minutes / 60;
    return `${hours} hour${hours === 1 ? '' : 's'} before`;
  }
  return `${minutes} min before`;
}
// Wall time ("2026-12-28T00:00") in a named zone -> UTC instant.
function zonedWallTimeToUtc(value, timeZone) {
  const [datePart, timePart = '00:00'] = value.split('T');
  const [y, m, day] = datePart.split('-').map(Number);
  const [hh, mm] = timePart.split(':').map(Number);
  let utc = Date.UTC(y, m - 1, day, hh, mm);
  for (let i = 0; i < 2; i += 1) {
    const parts = new Intl.DateTimeFormat('en-CA', {
      timeZone, year: 'numeric', month: '2-digit', day: '2-digit',
      hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
    }).formatToParts(new Date(utc));
    const get = (type) => Number(parts.find((p) => p.type === type)?.value);
    const seen = Date.UTC(get('year'), get('month') - 1, get('day'),
      get('hour') % 24, get('minute'));
    utc += Date.UTC(y, m - 1, day, hh, mm) - seen;
  }
  return new Date(utc).toISOString();
}
function remindersText(ev) {
  const list = Array.isArray(ev.reminder_minutes)
    ? ev.reminder_minutes : [];
  return list.length
    ? `· reminder ${list.map(reminderLabel).join(', ').toLowerCase()}`
    : '';
}
function mondayOf(d) { const x = startOfDay(d); return addDays(x, -((x.getDay() + 6) % 7)); }
function sameDay(a, b) {
  return a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth()
    && a.getDate() === b.getDate();
}
function fmtTime(iso) {
  return new Date(iso).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
}
function fmtDay(d) {
  return d.toLocaleDateString([], { weekday: 'short', month: 'short', day: 'numeric' });
}
function localInputValue(iso) {
  const d = new Date(iso);
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

// P44-UI37: one malformed row (missing title, bad dates, a non-list
// payload) used to crash the screen or read "undefined"/"Invalid
// Date". Rows are normalised; rows with no usable time are counted
// and named, never silently dropped or guessed.
function normalizeEvents(raw) {
  const rows = Array.isArray(raw) ? raw : [];
  const events = [];
  let dropped = 0;
  for (const ev of rows) {
    const start = new Date(ev?.occurrence_start);
    const end = new Date(ev?.occurrence_end);
    if (!ev || typeof ev !== 'object' || Number.isNaN(start.getTime())
        || Number.isNaN(end.getTime())) { dropped += 1; continue; }
    events.push({ ...ev,
      event_id: String(ev.event_id ?? ev.id ?? ''),
      title: String(ev.title || '(untitled event)'),
      location: String(ev.location || '') });
  }
  return { events, dropped };
}

export async function renderCalendarPage(bodyEl) {
  // P44-UI37: opening view is the user's (Settings, general).
  const defaultView = ['month', 'week', 'agenda']
    .includes(getSetting('calendarDefaultView'))
    ? getSetting('calendarDefaultView') : 'month';
  const state = { view: defaultView, anchor: startOfDay(new Date()), events: [], editing: null };
  bodyEl.innerHTML = `
    <div class="calendar-page">
      <div class="calendar-toolbar">
        <div class="calendar-nav">
          <button type="button" class="btn-secondary btn-sm" data-cal="prev" aria-label="Previous period" title="Previous period">‹</button>
          <button type="button" class="btn-secondary btn-sm" data-cal="today">Today</button>
          <button type="button" class="btn-secondary btn-sm" data-cal="next" aria-label="Next period" title="Next period">›</button>
          <h3 class="calendar-title" data-cal-title></h3>
        </div>
        <div class="calendar-nav" role="tablist" aria-label="Calendar view">
          ${['month', 'week', 'agenda'].map((v) => `
            <button type="button" role="tab" class="btn-secondary btn-sm"
              data-cal-view="${v}" aria-selected="${v === defaultView}">${v[0].toUpperCase() + v.slice(1)}</button>`).join('')}
          <button type="button" class="btn-primary btn-sm" data-cal="new">New event</button>
        </div>
      </div>
      <p class="settings-hint">Times are in your local time (${escapeHtml(TZ)}). Reminders notify in-app
        while Sangam is running (and by push when switched on in Settings).</p>
      <form class="calendar-io" data-cal-search-form>
        <input type="search" data-cal-search placeholder="Search events… (title, place or notes)"
          aria-label="Search events by title, place or notes" maxlength="200">
        <button type="submit" class="btn-secondary btn-sm" aria-label="Search events">Search events</button>
        <button type="button" class="btn-secondary btn-sm" data-cal-search-clear hidden>Clear search</button>
      </form>
      <p class="settings-hint" data-cal-search-status role="status"></p>
      <div data-cal-search-results></div>
      <p class="settings-hint" data-cal-status role="status"></p>
      <div data-cal-body><p class="settings-hint" role="status">Loading your calendar…</p></div>
      <div data-cal-editor></div>
      <section class="calendar-panel">
        <h4>Bring in or take out your calendar</h4>
        <div class="calendar-io">
          <label class="btn-secondary btn-sm">Import .ics
            <input type="file" accept=".ics,text/calendar" data-cal-import class="sr-only">
          </label>
          <button type="button" class="btn-secondary btn-sm" data-cal="export">Export .ics</button>
        </div>
        <form data-cal-subscribe class="calendar-io">
          <input type="url" name="url" placeholder="Subscribe URL (https://… or webcal://…)"
            aria-label="Subscription URL" required>
          <input type="text" name="name" placeholder="Name (optional)" aria-label="Subscription name">
          <button type="submit" class="btn-secondary btn-sm">Subscribe</button>
        </form>
        <p class="settings-hint" data-cal-sub-status role="status"></p>
        <div data-cal-subscriptions><p class="settings-hint">Loading subscriptions…</p></div>
      </section>
      <div data-life-mount></div>
    </div>`;

  const body = bodyEl.querySelector('[data-cal-body]');
  const titleEl = bodyEl.querySelector('[data-cal-title]');
  const editorEl = bodyEl.querySelector('[data-cal-editor]');

  function windowFor() {
    if (state.view === 'month') {
      const first = new Date(state.anchor.getFullYear(), state.anchor.getMonth(), 1);
      const start = mondayOf(first);
      return { start, end: addDays(start, 42) };
    }
    if (state.view === 'week') {
      const start = mondayOf(state.anchor);
      return { start, end: addDays(start, 7) };
    }
    const start = startOfDay(state.anchor);
    return { start, end: addDays(start, 30) };
  }

  function titleFor() {
    if (state.view === 'month') {
      return state.anchor.toLocaleDateString([], { month: 'long', year: 'numeric' });
    }
    const { start, end } = windowFor();
    return `${fmtDay(start)} – ${fmtDay(addDays(end, -1))}`;
  }

  function eventsOn(day) {
    const key = localDateKey(day);
    return state.events.filter((ev) => {
      if (ev.all_day) {
        // Whole dates in the event's timezone, end exclusive.
        return dateKeyInZone(ev.occurrence_start, ev.timezone) <= key
          && key < dateKeyInZone(ev.occurrence_end, ev.timezone);
      }
      const s = new Date(ev.occurrence_start);
      const e = new Date(ev.occurrence_end);
      return s < addDays(startOfDay(day), 1) && e > startOfDay(day);
    });
  }

  function eventChip(ev) {
    const color = /^#[0-9a-f]{6}$/i.test(ev.color || '') ? ev.color : '';
    const label = ev.all_day ? ev.title : `${fmtTime(ev.occurrence_start)} ${ev.title}`;
    return `<button type="button" class="calendar-chip" data-cal-event="${escapeHtml(ev.event_id)}"
      title="${escapeHtml(label)}"
      data-cal-occurrence="${escapeHtml(ev.occurrence_start)}"
      ${color ? `style="border-left-color:${color}"` : ''}>${escapeHtml(label)}</button>`;
  }

  function render() {
    titleEl.textContent = titleFor();
    bodyEl.querySelectorAll('[data-cal-view]').forEach((btn) => {
      const active = btn.dataset.calView === state.view;
      btn.setAttribute('aria-selected', String(active));
      // H3: role=tab needs the tab keyboard pattern — one Tab
      // stop, arrows/Home/End move and select.
      btn.tabIndex = active ? 0 : -1;
      btn.classList.toggle('active', active);
    });
    if (state.view === 'agenda') {
      if (!state.events.length) {
        body.innerHTML = '<p class="settings-hint">No events in the next 30 days. Create one with “New event”.</p>';
        return;
      }
      let lastDay = '';
      body.innerHTML = `<div class="calendar-agenda">${state.events.map((ev) => {
        const day = ev.all_day
          ? fmtDay(dateFromKey(dateKeyInZone(ev.occurrence_start, ev.timezone)))
          : fmtDay(new Date(ev.occurrence_start));
        const head = day !== lastDay ? `<h4>${escapeHtml(day)}</h4>` : '';
        lastDay = day;
        return `${head}<div class="calendar-agenda-row">${eventChip(ev)}
          <span class="settings-hint">${ev.all_day ? 'All day'
            : `${fmtTime(ev.occurrence_start)} – ${fmtTime(ev.occurrence_end)}`}
            ${ev.location ? `· ${escapeHtml(ev.location)}` : ''}
            ${escapeHtml(remindersText(ev))}</span></div>`;
      }).join('')}</div>`;
      syncRovingTabStops(body, '[data-cal-event]');
      return;
    }
    const { start } = windowFor();
    const days = state.view === 'month' ? 42 : 7;
    const today = new Date();
    const cells = [];
    for (let i = 0; i < days; i += 1) {
      const day = addDays(start, i);
      const inMonth = state.view !== 'month' || day.getMonth() === state.anchor.getMonth();
      const dayEvents = eventsOn(day);
      cells.push(`<div class="calendar-cell${inMonth ? '' : ' calendar-cell-dim'}${sameDay(day, today) ? ' calendar-cell-today' : ''}">
        <button type="button" class="calendar-daynum" data-cal-day="${day.toISOString()}"${sameDay(day, today) ? ' aria-current="date"' : ''}
          aria-label="New event on ${escapeHtml(fmtDay(day))}${sameDay(day, today) ? ' (today)' : ''}">${day.getDate()}</button>
        ${dayEvents.slice(0, state.view === 'month' ? 3 : 8).map(eventChip).join('')}
        ${dayEvents.length > (state.view === 'month' ? 3 : 8)
          ? `<button type="button" class="calendar-more" data-cal-more="${day.toISOString()}"
              aria-label="+${dayEvents.length - (state.view === 'month' ? 3 : 8)} more: show all ${dayEvents.length} events on ${escapeHtml(fmtDay(day))}">+${dayEvents.length - (state.view === 'month' ? 3 : 8)} more</button>` : ''}
      </div>`);
    }
    body.innerHTML = `
      <div class="calendar-weekdays">${['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
        .map((d) => `<span>${d}</span>`).join('')}</div>
      <div class="calendar-grid calendar-grid-${state.view}">${cells.join('')}</div>`;
    syncCalendarTabStops();
    syncRovingTabStops(body, '[data-cal-event]');
  }

  // P13-UI6: the month grid is ONE Tab stop, not 42. Arrow keys move
  // by day/week (the date-grid pattern), Home/End jump to the edges;
  // today (or the first day of the month) is where Tab lands. Event
  // chips stay real Tab stops — they are distinct actions.
  function syncCalendarTabStops(preferred) {
    const days = [...body.querySelectorAll('.calendar-daynum')];
    if (!days.length) return;
    let active = preferred && days.includes(preferred) ? preferred : null;
    if (!active) {
      const today = new Date();
      active = days.find((d) => sameDay(new Date(d.dataset.calDay), today))
        || days.find((d) => !d.closest('.calendar-cell-dim')) || days[0];
    }
    days.forEach((d) => { d.tabIndex = d === active ? 0 : -1; });
  }

  bodyEl.addEventListener('keydown', async (e) => {
    const tab = e.target.closest?.('[data-cal-view]');
    if (!tab) return;
    const tabs = [...bodyEl.querySelectorAll('[data-cal-view]')];
    const index = tabs.indexOf(tab);
    const rtl = getComputedStyle(bodyEl).direction === 'rtl' ? -1 : 1;
    const target = e.key === 'ArrowRight'
      ? tabs[(index + rtl + tabs.length) % tabs.length]
      : e.key === 'ArrowLeft'
        ? tabs[(index - rtl + tabs.length) % tabs.length]
        : e.key === 'Home' ? tabs[0]
          : e.key === 'End' ? tabs.at(-1) : null;
    if (!target) return;
    e.preventDefault();
    state.view = target.dataset.calView;
    await load();
    bodyEl.querySelector(`[data-cal-view="${state.view}"]`)?.focus();
  });

  body.addEventListener('keydown', (e) => {
    const current = e.target.closest?.('.calendar-daynum');
    if (!current) return;
    const days = [...body.querySelectorAll('.calendar-daynum')];
    const index = days.indexOf(current);
    // RTL: the grid mirrors, so ArrowRight moves to the day on the
    // right (the previous day), matching section_tabs.
    const rtl = getComputedStyle(body).direction === 'rtl' ? -1 : 1;
    const target = e.key === 'ArrowRight' ? days[index + rtl]
      : e.key === 'ArrowLeft' ? days[index - rtl]
      : e.key === 'ArrowDown' ? days[index + 7]
      : e.key === 'ArrowUp' ? days[index - 7]
      : e.key === 'Home' ? days[0]
      : e.key === 'End' ? days.at(-1)
      : null;
    if (!target) return;
    e.preventDefault();
    syncCalendarTabStops(target);
    target.focus();
  });

  let loadSeq = 0;
  let loadedOnce = false;
  let loadedWindow = null; // {view, anchor} the shown events belong to
  let failedWindow = null; // period the retry should ask for again
  async function load() {
    // P39-UI32: window loads were unsequenced — a slow earlier month
    // could land after a newer one and present its events under the
    // new title. A failure wiped the grid to a dead end.
    const seq = ++loadSeq;
    const { start, end } = windowFor();
    try {
      const data = await (await apiFetch(
        `/calendar/events?start=${encodeURIComponent(start.toISOString())}&end=${encodeURIComponent(end.toISOString())}`)).json();
      if (seq !== loadSeq) return;
      const norm = normalizeEvents(data.events);
      state.events = norm.events;
      loadedOnce = true;
      loadedWindow = { view: state.view, anchor: new Date(state.anchor) };
      failedWindow = null;
      bodyEl.querySelector('[data-cal-status]').textContent = norm.dropped
        ? `${norm.dropped} event${norm.dropped === 1 ? '' : 's'} could not be shown (missing time). The rest are below.`
        : '';
    } catch (err) {
      if (seq !== loadSeq) return;
      if (!loadedOnce) {
        body.innerHTML = `<p class="team-error" role="alert">Could not load events: ${escapeHtml(err?.message || String(err))}</p>
          <button type="button" class="btn-secondary btn-sm" data-cal-retry>Try again</button>`;
        titleEl.textContent = titleFor();
        return;
      }
      // P44-UI37: navigating then failing rendered the old events
      // under the new title/grid — a fake-empty new period. Go back
      // to the period the shown events belong to and say so.
      failedWindow = { view: state.view, anchor: new Date(state.anchor) };
      if (loadedWindow) {
        state.view = loadedWindow.view;
        state.anchor = new Date(loadedWindow.anchor);
      }
      const status = bodyEl.querySelector('[data-cal-status]');
      status.innerHTML = `Events could not be loaded (${escapeHtml(err?.message || String(err))}).
        The calendar below may be out of date — showing the period below, not the one you asked for.
        <button type="button" class="btn-secondary btn-sm" data-cal-retry>Try again</button>`;
    }
    render();
  }

  let editorOpener = null;
  // RT-E: phone Back is the editor's Cancel — it closes the editor
  // only (asking about unsaved changes exactly as Cancel does, and
  // staying open if the person keeps editing, or while a save is in
  // flight) instead of switching tab underneath and leaving the
  // editor open unseen with its draft.
  async function closeEditorForBack() {
    const submit = editorEl.querySelector('[data-cal-form] [type="submit"]');
    if (!submit || submit.disabled) {
      if (submit) pushOverlayHistory(closeEditorForBack);
      return;
    }
    if (await confirmDiscardEditor()) closeEditor(true);
    else pushOverlayHistory(closeEditorForBack);
  }
  function closeEditor(focusBack = false) {
    popOverlayHistory(closeEditorForBack);
    state.editing = null;
    editorEl.innerHTML = '';
    editorOpenedSnapshot = null;
    // H3: closing the editor dropped keyboard focus to <body>
    // on save, cancel and delete alike.
    if (focusBack) {
      const target = (editorOpener?.isConnected ? editorOpener : null)
        || bodyEl.querySelector('[data-cal="new"]');
      target?.focus();
    }
    editorOpener = null;
  }

  // P39-UI32: typed event edits were silently replaced by opening
  // another event/day, cancelling, or a save finishing; sibling
  // actions (save/skip/duplicate/delete) raced each other.
  let editorOpenedSnapshot = null;
  function editorSnapshot() {
    const form = editorEl.querySelector('[data-cal-form]');
    if (!form) return null;
    return JSON.stringify([...form.querySelectorAll('input, select, textarea')]
      .map((el) => (el.type === 'checkbox' ? el.checked : el.value)));
  }
  function editorDirty() {
    const now = editorSnapshot();
    return now !== null && editorOpenedSnapshot !== null
      && now !== editorOpenedSnapshot;
  }
  async function confirmDiscardEditor() {
    if (!editorDirty()) return true;
    const judged = editorSnapshot();
    const ok = await showConfirmDialog({
      title: 'Discard your unsaved event changes?',
      message: 'What you typed in the event editor has not been saved. '
        + 'Discarding loses those changes.',
      confirmLabel: 'Discard my changes',
    });
    if (ok && editorSnapshot() !== judged) return confirmDiscardEditor();
    return ok;
  }
  function setEditorBusy(busy) {
    editorEl.querySelectorAll('[data-cal-form] button')
      .forEach((b) => { b.disabled = busy; });
  }



  async function openEditor(ev, occurrenceStart, presetDay, opener) {
    if (!(await confirmDiscardEditor())) return false;
    state.editing = ev;
    editorOpener = opener || document.activeElement;
    const start = ev ? ev.starts_at
      : (presetDay ? new Date(new Date(presetDay).setHours(9, 0, 0, 0)).toISOString()
        : new Date(Date.now() + 3600000).toISOString());
    const end = ev ? ev.ends_at : new Date(new Date(start).getTime() + 3600000).toISOString();
    const rule = ev?.recurrence || {};
    // H3: an existing event keeps its own timezone. Saving used
    // to rewrite it to the viewer's zone, shifting all-day
    // dates and recurring wall times after travel/import. For
    // all-day events the editor shows the event-zone dates.
    const eventZone = ev?.timezone || TZ;
    const startValue = ev?.all_day
      ? `${dateKeyInZone(start, eventZone)}T00:00`
      : localInputValue(start);
    const endValue = ev?.all_day
      ? `${dateKeyInZone(end, eventZone)}T00:00`
      : localInputValue(end);
    const standardReminders = [0, 5, 15, 30, 60, 1440];
    const currentReminders = Array.isArray(ev?.reminder_minutes)
      ? ev.reminder_minutes : [];
    const reminderOptions = [...new Set(
      [...standardReminders, ...currentReminders])].sort((a, b) => a - b);
    editorEl.innerHTML = `
      <form class="calendar-panel calendar-editor" data-cal-form>
        <h4>${ev ? 'Edit event' : 'New event'}</h4>
        <label>Title <input name="title" required maxlength="200"
          value="${escapeHtml(ev?.title || '')}"></label>
        <div class="calendar-io">
          <label>Starts <input type="datetime-local" name="starts_at" required
            value="${startValue}"></label>
          <label>Ends <input type="datetime-local" name="ends_at" required
            value="${endValue}"></label>
          <label><input type="checkbox" name="all_day" ${ev?.all_day ? 'checked' : ''}> All day</label>
        </div>
        <p class="settings-hint" data-cal-allday-hint ${ev?.all_day ? '' : 'hidden'}>All day: “Ends” is the morning after the last day — a one-day event ends at midnight starting the next day.</p>
        ${ev && eventZone !== TZ ? `<p class="settings-hint">This event keeps its own timezone (${escapeHtml(eventZone)}). ${ev.all_day ? 'The dates above are in that timezone.' : 'Times above are in your local time; repeats follow that timezone.'}</p>` : ''}
        <div class="calendar-io">
          <label>Location <input name="location" maxlength="200"
            value="${escapeHtml(ev?.location || '')}"></label>
          <label>Colour <input type="color" name="color"
            value="${/^#[0-9a-f]{6}$/i.test(ev?.color || '') ? ev.color : '#4f7cff'}"></label>
          <label>Repeats
            <select name="freq">
              <option value="">Never</option>
              ${['daily', 'weekly', 'monthly', 'yearly'].map((f) => `
                <option value="${f}" ${rule.freq === f ? 'selected' : ''}>${f[0].toUpperCase() + f.slice(1)}</option>`).join('')}
            </select></label>
          <label>Every <input type="number" name="interval" min="1" max="366"
            value="${rule.interval || 1}"></label>
          <label>Until <input type="date" name="until" value="${escapeHtml(rule.until || '')}"></label>
        </div>
        <fieldset class="calendar-io">
          <legend>Remind me</legend>
          ${reminderOptions.map((m) => `
            <label><input type="checkbox" name="reminder" value="${m}"
              ${currentReminders.includes(m) ? 'checked' : ''}>
              ${reminderLabel(m)}</label>`).join('')}
          <span class="settings-hint">Tick none for no reminder. You can tick more than one.</span>
        </fieldset>
        <label>Description <textarea name="description" rows="2" maxlength="10000">${escapeHtml(ev?.description || '')}</textarea></label>
        <div class="calendar-io">
          <button type="submit" class="btn-primary btn-sm">${ev ? 'Save' : 'Create'}</button>
          <button type="button" class="btn-secondary btn-sm" data-cal="cancel">Cancel</button>
          ${ev && rule.freq && occurrenceStart
            ? '<button type="button" class="btn-secondary btn-sm" data-cal="skip">Skip this occurrence</button>' : ''}
          ${ev ? '<button type="button" class="btn-secondary btn-sm" data-cal="duplicate">Duplicate</button>' : ''}
          ${ev ? '<button type="button" class="btn-secondary btn-sm" data-cal="delete">Delete event</button>' : ''}
        </div>
        <p class="settings-hint" data-cal-form-status role="status"></p>
      </form>`;
    editorOpenedSnapshot = editorSnapshot();
    editorEl.querySelector('[name="all_day"]')
      ?.addEventListener('change', (e) => {
        const hint = editorEl.querySelector('[data-cal-allday-hint]');
        if (hint) hint.hidden = !e.target.checked;
      });
    pushOverlayHistory(closeEditorForBack);
    editorEl.querySelector('[name="title"]').focus();

    editorEl.querySelector('[data-cal-form]').addEventListener('submit', async (e) => {
      e.preventDefault();
      const status = editorEl.querySelector('[data-cal-form-status]');
      const titleInput = e.target.querySelector('[name="title"]');
      if (!titleInput.value.trim()) {
        status.textContent = 'Give the event a title first.';
        markInvalid(titleInput);
        return;
      }
      const startsInput = e.target.querySelector('[name="starts_at"]');
      const endsInput = e.target.querySelector('[name="ends_at"]');
      // RAB-E: a typed time inside the spring-forward gap does
      // not happen that day; the browser silently shifted it an
      // hour and the event saved at a time never typed. The
      // round-trip through localInputValue exposes the shift.
      if (e.target.querySelector('[name="all_day"]')?.checked !== true) {
        for (const [input, label] of [[startsInput, 'start'],
                                      [endsInput, 'end']]) {
          const typed = String(input.value || '').slice(0, 16);
          const parsed = new Date(input.value);
          if (typed && !Number.isNaN(parsed.getTime())
              && localInputValue(parsed.toISOString()) !== typed) {
            status.textContent = `That ${label} time does not happen `
              + 'on that day — the clocks jump forward over it. '
              + 'Pick a time before or after the jump.';
            markInvalid(input);
            return;
          }
        }
      }
      const endMs = new Date(endsInput.value).getTime();
      const startMs = new Date(startsInput.value).getTime();
      if (endMs < startMs || (endMs === startMs
          && e.target.querySelector('[name="all_day"]')?.checked !== true)) {
        status.textContent = 'The end must be after the start.';
        markInvalid(endsInput);
        return;
      }
      const freqInput = e.target.querySelector('[name="freq"]');
      const intervalInput = e.target.querySelector('[name="interval"]');
      const untilInput = e.target.querySelector('[name="until"]');
      if (freqInput.value) {
        const interval = Number(intervalInput.value);
        if (!Number.isInteger(interval) || interval < 1 || interval > 366) {
          status.textContent = 'Repeat every 1 to 366 days, weeks, months or years.';
          markInvalid(intervalInput);
          return;
        }
        if (untilInput.value
            && untilInput.value < startsInput.value.slice(0, 10)) {
          status.textContent = 'The repeat cannot end before the event starts.';
          markInvalid(untilInput);
          return;
        }
      }
      const release = guardSubmit(e);
      if (!release) return;
      setEditorBusy(true);
      const submittedSnapshot = editorSnapshot();
      const form = new FormData(e.target);
      const freq = form.get('freq');
      const allDay = form.get('all_day') === 'on';
      // H3: all-day dates are read in the event's timezone;
      // timed events keep their exact instant and zone.
      const instant = (value) => (allDay
        ? zonedWallTimeToUtc(String(value), eventZone)
        : new Date(value).toISOString());
      const payload = {
        title: String(form.get('title') || '').trim(),
        starts_at: instant(form.get('starts_at')),
        ends_at: instant(form.get('ends_at')),
        timezone: eventZone,
        all_day: allDay,
        location: form.get('location') || '',
        description: form.get('description') || '',
        color: form.get('color') || '',
        recurrence: freq ? {
          freq, interval: Number(form.get('interval') || 1),
          ...(form.get('until') ? { until: form.get('until') } : {}),
          ...(rule.by_weekday ? { by_weekday: rule.by_weekday } : {}),
          ...(rule.exdates ? { exdates: rule.exdates } : {}),
          ...(rule.count ? { count: rule.count } : {}),
        } : null,
        // H3: every ticked reminder, including ones the old
        // single-choice list could not show (saving used to
        // silently drop all but one).
        reminder_minutes: form.getAll('reminder').map(Number),
      };
      try {
        // state.editing, not the opened ev: after a save that kept
        // newer edits, this form edits the saved event — saving
        // again must update it, not create a second copy.
        const target = state.editing;
        const saved = await (await apiFetch(target ? `/calendar/events/${encodeURIComponent(target.id)}` : '/calendar/events', {
          method: target ? 'PUT' : 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        })).json().catch(() => null);
        showToast({ type: 'success',
          title: target ? 'Event saved' : 'Event created',
          ...(saved?.undo_journal_id ? { action: {
            label: 'Undo', run: async () => {
              try {
                const result = await (await apiFetch(
                  `/undo/${encodeURIComponent(saved.undo_journal_id)}`,
                  { method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: '{}' })).json();
                showToast({ type: 'success', title: 'Undone',
                  message: result.message || '' });
                await load();
              } catch (err) {
                showToast({ type: 'error', title: 'Could not undo',
                  message: err?.message || '' });
              }
            } } } : {}) });
        const keepOpen = editorSnapshot() !== submittedSnapshot;
        if (keepOpen) {
          // Edits typed while saving are newer than what was saved:
          // keep the editor open on the saved event, named unsaved.
          if (saved?.id) state.editing = saved;
          editorOpenedSnapshot = submittedSnapshot;
          status.textContent = 'Saved. Changes you typed while saving are still here, unsaved — save again to keep them.';
          setEditorBusy(false);
        } else {
          closeEditor();
        }
        await load();
        if (!keepOpen) {
          const chip = saved?.id
            ? bodyEl.querySelector(
              `[data-cal-event="${CSS.escape(saved.id)}"]`) : null;
          (chip || bodyEl.querySelector('[data-cal="new"]'))?.focus();
        }
      } catch (err) {
        status.textContent = err?.message || String(err);
        setEditorBusy(false);
      } finally {
        release();
      }
    });

    editorEl.querySelector('[data-cal="cancel"]').addEventListener('click', async () => {
      if (await confirmDiscardEditor()) closeEditor(true);
    });
    const skipBtn = editorEl.querySelector('[data-cal="skip"]');
    if (skipBtn) skipBtn.addEventListener('click', async () => {
      if (skipBtn.disabled) return;
      // P44-UI37: skipping closed the editor over unsaved edits.
      if (!(await confirmDiscardEditor())) return;
      setEditorBusy(true);
      try {
        const skipped = await (await apiFetch(
          `/calendar/events/${encodeURIComponent(ev.id)}/exceptions`, {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ occurrence_start: occurrenceStart }),
          })).json().catch(() => ({}));
        // Round Q-C: skipping journals an undo; offer it here —
        // before, a skipped occurrence could not come back.
        showToast({ type: 'success', title: 'Occurrence skipped',
          ...(skipped.undo_journal_id ? { action: {
            label: 'Undo', run: async () => {
              try {
                const result = await (await apiFetch(
                  `/undo/${encodeURIComponent(skipped.undo_journal_id)}`,
                  { method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: '{}' })).json();
                showToast({ type: 'success', title: 'Undone',
                  message: result.message || '' });
                await load();
              } catch (err) {
                showToast({ type: 'error', title: 'Could not undo',
                  message: err?.message || '' });
              }
            } } } : {}) });
        closeEditor();
        await load();
        bodyEl.querySelector('[data-cal="new"]')?.focus();
      } catch (err) {
        showToast({ type: 'error', title: 'Could not skip that occurrence',
          message: err?.message || String(err) });
        setEditorBusy(false);
      }
    });
    const duplicateBtn = editorEl.querySelector('[data-cal="duplicate"]');
    if (duplicateBtn) duplicateBtn.addEventListener('click', async () => {
      // P12-CAPABILITY: copy the saved event (not unsaved edits) so a
      // similar event next week is one click, then edit the copy.
      if (duplicateBtn.disabled) return;
      setEditorBusy(true);
      try {
        const copy = await (await apiFetch('/calendar/events', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            title: `${ev.title} (copy)`.slice(0, 200),
            starts_at: ev.starts_at, ends_at: ev.ends_at,
            timezone: ev.timezone, all_day: ev.all_day,
            location: ev.location, description: ev.description,
            color: ev.color, recurrence: ev.recurrence,
            reminder_minutes: ev.reminder_minutes,
          }),
        })).json();
        showToast({ type: 'success', title: 'Event duplicated',
          message: 'The copy is in the calendar. Change its date and save.' });
        setEditorBusy(false);
        // Unsaved edits here are asked about before the copy
        // replaces them; declining keeps both.
        await openEditor(copy, copy.starts_at);
        await load();
      } catch (err) {
        editorEl.querySelector('[data-cal-form-status]').textContent =
          err?.message || String(err);
        setEditorBusy(false);
      }
    });
    const deleteBtn = editorEl.querySelector('[data-cal="delete"]');
    if (deleteBtn) deleteBtn.addEventListener('click', async () => {
      if (deleteBtn.disabled) return;
      if (!(await confirmDiscardEditor())) return;
      setEditorBusy(true);
      const ok = await showConfirmDialog({
        title: 'Delete event?',
        message: `“${ev.title}” will be deleted. You can undo straight after deleting.`,
        confirmLabel: 'Delete',
      });
      if (!ok) { setEditorBusy(false); return; }
      try {
        const deleted = await (await apiFetch(
          `/calendar/events/${encodeURIComponent(ev.id)}`,
          { method: 'DELETE' })).json().catch(() => ({}));
        closeEditor();
        await load();
        bodyEl.querySelector('[data-cal="new"]')?.focus();
        // H3: the journal already supported Undo; the screen
        // threw the handle away.
        showToast({ type: 'success', title: 'Event deleted',
          message: deleted.undo_journal_id
            ? 'Undo brings it back.'
            : 'It was too large to keep an undo copy.',
          ...(deleted.undo_journal_id ? { action: {
            label: 'Undo', run: async () => {
              try {
                const result = await (await apiFetch(
                  `/undo/${encodeURIComponent(deleted.undo_journal_id)}`,
                  { method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: '{}' })).json();
                showToast({ type: 'success', title: 'Undone',
                  message: result.message || '' });
                await load();
              } catch (err) {
                showToast({ type: 'error', title: 'Could not undo',
                  message: err?.message || '' });
              }
            } } } : {}) });
      } catch (err) {
        showToast({ type: 'error', title: 'Could not delete that event',
          message: err?.message || String(err) });
        setEditorBusy(false);
      }
    });
  }

  let subsLoadedOnce = false;
  async function loadSubscriptions() {
    const wrap = bodyEl.querySelector('[data-cal-subscriptions]');
    try {
      const data = await (await apiFetch('/calendar/subscriptions')).json();
      const subs = (Array.isArray(data.subscriptions) ? data.subscriptions : [])
        .filter((x) => x && typeof x === 'object')
        .map((x) => ({ ...x, name: String(x.name || '(unnamed subscription)'),
          url_host: String(x.url_host || '') }));
      wrap.innerHTML = subs.length ? subs.map((s) => `
        <div class="calendar-agenda-row">
          <span><strong>${escapeHtml(s.name)}</strong>
            <span class="settings-hint">${escapeHtml(s.url_host)}
            ${s.last_synced_at ? `· synced ${escapeHtml(new Date(s.last_synced_at).toLocaleString())}` : '· not synced yet'}
            ${s.last_error ? `· error: ${escapeHtml(s.last_error)}` : ''}</span></span>
          <span>
            <button type="button" class="btn-secondary btn-sm" data-cal-sub-action data-cal-sync="${escapeHtml(s.id)}" aria-label="Sync now: ${escapeHtml(s.name)}">Sync now</button>
            <button type="button" class="btn-secondary btn-sm" data-cal-sub-action data-cal-unsub="${escapeHtml(s.id)}" aria-label="Remove subscription ${escapeHtml(s.name)}">Remove</button>
          </span>
        </div>`).join('')
        : '<p class="settings-hint">No subscriptions. Paste a private iCal link above to mirror another calendar here.</p>';
      syncRovingTabStops(wrap, '[data-cal-sub-action]');
      subsLoadedOnce = true;
      bodyEl.querySelector('[data-cal-sub-status]').textContent = '';
    } catch (err) {
      // P39-UI32: a refresh failure wiped the shown subscriptions.
      if (!subsLoadedOnce) {
        wrap.innerHTML = `<p class="team-error" role="alert">Could not load subscriptions: ${escapeHtml(err?.message || String(err))}</p>
          <button type="button" class="btn-secondary btn-sm" data-cal-sub-retry>Try again</button>`;
        return;
      }
      const status = bodyEl.querySelector('[data-cal-sub-status]');
      status.innerHTML = `Subscriptions could not be loaded (${escapeHtml(err?.message || String(err))}).
        The list below may be out of date.
        <button type="button" class="btn-secondary btn-sm" data-cal-sub-retry>Try again</button>`;
    }
  }

  let chipSeq = 0;
  bodyEl.addEventListener('click', async (e) => {
    if (e.target.closest('[data-cal-retry]')) {
      if (failedWindow) { state.view = failedWindow.view; state.anchor = new Date(failedWindow.anchor); }
      await load(); return;
    }
    if (e.target.closest('[data-cal-sub-retry]')) { await loadSubscriptions(); return; }
    const viewBtn = e.target.closest('[data-cal-view]');
    if (viewBtn) { state.view = viewBtn.dataset.calView; await load(); return; }
    const moreBtn = e.target.closest('[data-cal-more]');
    if (moreBtn) {
      // "+N more" used to be dead text — those events were unreachable
      // from month view. Open that day in agenda view instead.
      state.anchor = startOfDay(new Date(moreBtn.dataset.calMore));
      state.view = 'agenda';
      await load();
      return;
    }
    const chip = e.target.closest('[data-cal-event]');
    if (chip) {
      // P39-UI32: a slow earlier chip could replace the editor for
      // the event clicked last.
      const seq = ++chipSeq;
      try {
        const ev = await (await apiFetch(
          `/calendar/events/${encodeURIComponent(chip.dataset.calEvent)}`)).json();
        if (seq !== chipSeq) return;
        await openEditor(ev, chip.dataset.calOccurrence, null, chip);
      } catch (err) {
        showToast({ type: 'error', title: 'Could not open that event',
          message: err?.message || String(err) });
      }
      return;
    }
    const dayBtn = e.target.closest('[data-cal-day]');
    if (dayBtn) { openEditor(null, null, dayBtn.dataset.calDay, dayBtn); return; }
    const syncBtn = e.target.closest('[data-cal-sync]');
    if (syncBtn) {
      if (syncBtn.disabled) return;
      bodyEl.querySelectorAll('[data-cal-sub-action]')
        .forEach((b) => { b.disabled = true; });
      try {
        const data = await (await apiFetch(
          `/calendar/subscriptions/${encodeURIComponent(syncBtn.dataset.calSync)}/sync`,
          { method: 'POST' })).json();
        showToast(data.sync?.ok
          ? { type: 'success', title: 'Subscription synced' }
          : { type: 'error', title: 'Sync failed', message: data.sync?.error || '' });
        await Promise.all([load(), loadSubscriptions()]);
      } catch (err) {
        showToast({ type: 'error', title: 'Could not sync that subscription',
          message: err?.message || String(err) });
        bodyEl.querySelectorAll('[data-cal-sub-action]')
          .forEach((b) => { b.disabled = false; });
      }
      return;
    }
    const unsubBtn = e.target.closest('[data-cal-unsub]');
    if (unsubBtn) {
      if (unsubBtn.disabled) return;
      bodyEl.querySelectorAll('[data-cal-sub-action]')
        .forEach((b) => { b.disabled = true; });
      const subName = unsubBtn.getAttribute('aria-label')
        ?.replace('Remove subscription ', '') || 'this subscription';
      const ok = await showConfirmDialog({
        title: `Remove “${subName}”?`,
        message: 'Its mirrored events will be removed too, and Sangam '
          + 'will forget the private calendar link. There is no undo — '
          + 'to bring it back, paste the link again.',
        confirmLabel: 'Remove',
      });
      if (!ok) {
        bodyEl.querySelectorAll('[data-cal-sub-action]')
          .forEach((b) => { b.disabled = false; });
        return;
      }
      try {
        await apiFetch(`/calendar/subscriptions/${encodeURIComponent(unsubBtn.dataset.calUnsub)}`,
          { method: 'DELETE' });
        showToast({ type: 'success', title: `Removed “${subName}”`,
          message: 'Its mirrored events are gone too.' });
        await Promise.all([load(), loadSubscriptions()]);
      } catch (err) {
        showToast({ type: 'error', title: 'Could not remove that subscription',
          message: err?.message || String(err) });
        bodyEl.querySelectorAll('[data-cal-sub-action]')
          .forEach((b) => { b.disabled = false; });
      }
      return;
    }
    const action = e.target.closest('[data-cal]')?.dataset.cal;
    if (!action) return;
    if (action === 'today') state.anchor = startOfDay(new Date());
    if (action === 'prev' || action === 'next') {
      const dir = action === 'next' ? 1 : -1;
      if (state.view === 'month') {
        state.anchor = new Date(state.anchor.getFullYear(),
          state.anchor.getMonth() + dir, 1);
      } else {
        state.anchor = addDays(state.anchor, dir * (state.view === 'week' ? 7 : 30));
      }
    }
    if (action === 'new') { openEditor(null, null, null, e.target.closest('[data-cal="new"]')); return; }
    if (action === 'export') {
      // P12-STRESS: a failed export used to throw uncaught (no
      // feedback at all). Report it; never download an error body.
      const exportBtn = e.target.closest('[data-cal="export"]');
      if (exportBtn?.disabled) return;
      if (exportBtn) exportBtn.disabled = true;
      try {
        const res = await apiFetch('/calendar/export.ics');
        const blob = await res.blob();
        // RAY-D: a 200 error page (ended sign-in behind a
        // proxy) saved as the .ics itself; empty likewise.
        // RBA-D: type-less too; plain text is genuine .ics.
        if (blob.size === 0) throw new Error('The calendar export came back empty, so nothing was downloaded. Try again.');
        if (blob.type.startsWith('text/html')
            || blob.type.startsWith('application/json')
            || blob.type.startsWith('text/json')
            || /\+json(;|$)/.test(blob.type)
            || blob.type.startsWith('application/problem+json')
            || blob.type.startsWith('application/problem+xml')
            || blob.type.startsWith('application/xhtml+xml')
            || blob.type.startsWith('application/xml')
            || blob.type.startsWith('text/xml')
            || /\+xml(;|$)/.test(blob.type)
            || blob.type === '') {
          throw new Error('The calendar export came back as an error page, so nothing was downloaded. Sign in again, then retry.');
        }
        const a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = 'sangam-calendar.ics';
        a.click();
        URL.revokeObjectURL(a.href);
      } catch (err) {
        showToast({ type: 'error', title: 'Export failed',
          message: err?.message || String(err) });
      } finally {
        if (exportBtn) exportBtn.disabled = false;
      }
      return;
    }
    await load();
  });

  // P12-CAPABILITY: search across all time, not just the visible
  // window. Results reuse the agenda rows; clicking opens the editor.
  // P15-CAPABILITY: Load more pages past the first 50 matches and
  // the heading count is exact (it used to cap at 200 fetched rows).
  const searchResults = bodyEl.querySelector('[data-cal-search-results]');
  const searchClear = bodyEl.querySelector('[data-cal-search-clear]');
  let searchOffset = 0;
  let searchTerm = '';
  let searchLoading = false;
  let searchSeq = 0;
  const searchRow = (ev) => `<div class="calendar-agenda-row">${eventChip(ev)}
              <span class="settings-hint">${escapeHtml(ev.all_day
                ? fmtDay(dateFromKey(dateKeyInZone(ev.occurrence_start, ev.timezone)))
                : fmtDay(new Date(ev.occurrence_start)))}
              ${ev.all_day ? '· All day' : `· ${fmtTime(ev.occurrence_start)}`}
              ${ev.location ? `· ${escapeHtml(ev.location)}` : ''}
              ${escapeHtml(remindersText(ev))}
              ${ev.recurring ? '· repeats (next time shown)' : ''}</span></div>`;
  async function runSearch(append = false) {
    const q = append ? searchTerm
      : bodyEl.querySelector('[data-cal-search]').value.trim();
    if (!q) { searchResults.innerHTML = ''; searchClear.hidden = true; return; }
    // Load-more double-click appended the same page twice and
    // skipped the next one; a slow earlier search could also
    // overwrite a newer one.
    if (append && searchLoading) return;
    if (append) searchLoading = true;
    const seq = append ? searchSeq : ++searchSeq;
    if (!append) { searchOffset = 0; searchTerm = q; }
    try {
      const params = new URLSearchParams({
        q, limit: '50', offset: String(searchOffset),
      });
      const data = await (await apiFetch(`/calendar/events?${params}`)).json();
      if (seq !== searchSeq) return;
      bodyEl.querySelector('[data-cal-search-status]').textContent = '';
      const hits = normalizeEvents(data.events).events;
      searchClear.hidden = false;
      searchOffset += hits.length;
      if (append) {
        searchResults.querySelector('[data-cal-search-list]')
          ?.insertAdjacentHTML('beforeend', hits.map(searchRow).join(''));
      } else {
        searchResults.innerHTML = hits.length
          ? `<div class="calendar-agenda"><h4>${Number(data.total) || hits.length} match${data.total === 1 ? '' : 'es'} for “${escapeHtml(q)}”</h4><div data-cal-search-list>${
            hits.map(searchRow).join('')}</div></div>`
          : `<p class="settings-hint">No events match “${escapeHtml(q)}”.</p>`;
      }
      searchResults.querySelector('[data-cal-search-more]')?.remove();
      if (data.has_more) {
        const more = document.createElement('button');
        more.type = 'button';
        more.className = 'btn-secondary btn-sm';
        more.setAttribute('data-cal-search-more', '');
        more.textContent = `Load more matches (showing ${searchOffset} of ${Number(data.total) || searchOffset})`;
        more.addEventListener('click', () => { void runSearch(true); });
        searchResults.append(more);
      }
    } catch (err) {
      if (seq === searchSeq) {
        // P39-UI32: a failed search (or load-more) wiped the
        // results already shown. Keep them, labelled, retryable.
        const status = bodyEl.querySelector('[data-cal-search-status]');
        status.innerHTML = `Search failed (${escapeHtml(err?.message || String(err))}).
          ${searchResults.textContent.trim() ? 'The matches below may be out of date.' : ''}
          <button type="button" class="btn-secondary btn-sm" data-cal-search-retry>Try again</button>`;
        status.querySelector('[data-cal-search-retry]')
          .addEventListener('click', () => { void runSearch(append); });
      }
    } finally {
      if (append) searchLoading = false;
    }
  }
  // RY-C: search words survive Back/refresh/tab reopen, and the
  // restored words re-run so results match what the box says.
  wireFormDraft(bodyEl.querySelector('[data-cal-search-form]'),
    'calendar-search', { onRestore: () => {
      if (bodyEl.querySelector('[data-cal-search]').value.trim()) {
        searchClear.hidden = false;
        void runSearch();
      }
    } });
  bodyEl.querySelector('[data-cal-search-form]')
    .addEventListener('submit', (e) => {
      e.preventDefault();
      void runSearch();
    });
  searchClear.addEventListener('click', () => {
    // P39-UI32: clearing did not stop an in-flight search landing
    // after the clear and resurrecting the results.
    searchSeq += 1;
    bodyEl.querySelector('[data-cal-search-status]').textContent = '';
    bodyEl.querySelector('[data-cal-search]').value = '';
    // RY-C: clearing also forgets the kept search words.
    bodyEl.querySelector('[data-cal-search]')
      .dispatchEvent(new Event('input', { bubbles: true }));
    searchResults.innerHTML = '';
    searchClear.hidden = true;
    searchTerm = '';
    searchOffset = 0;
  });

  let importing = false;
  bodyEl.querySelector('[data-cal-import]').addEventListener('change', async (e) => {
    const file = e.target.files?.[0];
    if (!file || importing) { e.target.value = ''; return; }
    importing = true;
    e.target.disabled = true;
    // P12-STRESS: a refused import (too large, too many events,
    // malformed) used to throw uncaught — no toast, and the file
    // input kept the file so re-picking it did nothing.
    try {
      const text = await file.text();
      const data = await (await apiFetch('/calendar/import', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ics_text: text }),
      })).json();
      // RAF-E: parts Sangam could not use are named in plain
      // words, never dropped silently.
      const unsupported = Array.isArray(data.unsupported)
        ? data.unsupported.filter(Boolean) : [];
      showToast({
        type: 'success', title: 'Import complete',
        message: `${Number(data.imported) || 0} new, ${Number(data.updated) || 0} updated, ${Number(data.skipped) || 0} skipped`
          + (unsupported.length
            ? `. Not used: ${unsupported.join(', ')}.` : ''),
      });
      await load();
    } catch (err) {
      showToast({ type: 'error', title: 'Import failed',
        message: err?.message || String(err) });
    } finally {
      importing = false;
      e.target.disabled = false;
      e.target.value = '';
    }
  });

  wireFormDraft(bodyEl.querySelector('[data-cal-subscribe]'),
    'calendar-subscribe');
  bodyEl.querySelector('[data-cal-subscribe]').addEventListener('submit', async (e) => {
    e.preventDefault();
    const urlInput = e.target.querySelector('[name="url"]');
    if (!urlInput.value.trim()) {
      showToast({ type: 'info', title: 'Paste the calendar link first.' });
      markInvalid(urlInput);
      return;
    }
    const release = guardSubmit(e);
    if (!release) return;
    const submitted = JSON.stringify(
      [...e.target.querySelectorAll('input')].map((el) => el.value));
    const form = new FormData(e.target);
    try {
      const data = await (await apiFetch('/calendar/subscriptions', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url: form.get('url'), name: form.get('name') || '' }),
      })).json();
      showToast(data.sync?.disabled
        ? { type: 'success', title: 'Subscribed, switched off' }
        : data.sync?.ok
          ? { type: 'success', title: 'Subscribed and synced' }
          : { type: 'error', title: 'Subscribed, sync failed', message: data.sync?.error || '' });
      // P39-UI32: reset wiped a next link typed while subscribing.
      if (JSON.stringify([...e.target.querySelectorAll('input')]
          .map((el) => el.value)) === submitted) {
        e.target.reset();
      } else {
        showToast({ type: 'info', title: 'Kept what you typed while subscribing',
          message: 'It is still in the subscribe boxes, not subscribed yet.' });
      }
      await Promise.all([load(), loadSubscriptions()]);
    } catch (err) {
      showToast({ type: 'error', title: 'Could not subscribe', message: err?.message || String(err) });
    } finally {
      release();
    }
  });

  await Promise.all([load(), loadSubscriptions(),
    renderLifeSection(bodyEl.querySelector('[data-life-mount]'))]);
}
