/**
 * Email — Work › Email (Phase 7 P7-9).
 *
 * Connect an IMAP account with an app password (encrypted, never shown
 * again), sync a bounded inbox, search, AI/rules triage badges, read
 * as plain text (never HTML), reply/compose drafts, and send ONLY via
 * an explicit confirm dialog. Nothing here auto-sends.
 */
import { apiFetch } from '../../shared/http.js';
import { addPasswordShowHide } from '../../shared/password_toggle.js';
import { showToast } from '../../shared/toast.js';
import { escapeHtml, syncRovingTabStops, plural } from '../../shared/utils.js';
import { showConfirmDialog } from '../../shared/confirm.js';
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


const CATEGORIES = ['urgent', 'action_needed', 'finance', 'travel',
  'receipt', 'newsletter', 'social', 'spam_suspect', 'personal', 'other'];

function fmtDate(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  return d.toLocaleDateString('en-IN', { month: 'short', day: 'numeric' })
    + ' ' + d.toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' });
}

async function json(path, options) {
  const res = await apiFetch(path, options);
  return res.json();
}

function post(path, payload) {
  return json(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload || {}),
  });
}

export async function renderEmailPage(bodyEl) {
  const state = {
    accounts: [], guidance: '', folders: [], messages: [],
    accountId: '', folder: 'INBOX', q: '', category: '',
    selected: null, drafts: [], editingDraft: null, draftLimit: 50,
    total: 0, unreadOnly: false, checked: new Set(),
    sendingDrafts: new Set(), loadingMore: false, loadingDrafts: false,
  };
  bodyEl.innerHTML = `
    <div class="email-page">
      <div class="email-toolbar">
        <h3 class="email-title">Email</h3>
        <div class="email-nav">
          <select data-email-account aria-label="Account: no account connected"></select>
          <button type="button" class="btn-secondary btn-sm" data-email="sync">Get new mail</button>
          <button type="button" class="btn-secondary btn-sm" data-email="triage-all" title="Sort your inbox into urgent, action needed, money, travel and more">Sort inbox</button>
          <button type="button" class="btn-primary btn-sm" data-email="compose">Compose</button>
          <button type="button" class="btn-secondary btn-sm" data-email="connect">Connect account</button>
        </div>
      </div>
      <p class="settings-hint">Drafts are never auto-sent — sending always
        asks you first. Message bodies are shown as plain text.</p>
      <div data-email-connect></div>
      <div class="email-layout">
        <section class="email-list-panel" aria-label="Messages">
          <div class="email-filters">
            <select data-email-folder data-no-form-draft aria-label="Folder: INBOX"></select>
            <input type="search" data-email-q placeholder="Search mail by sender, subject or words…"
              aria-label="Search mail">
            <button type="button" class="btn-secondary btn-sm" data-email="server-search"
              title="Ask the mail server, including older mail not synced yet">Search server</button>
            <select data-email-category aria-label="Sort category">
              <option value="">All categories</option>
              ${CATEGORIES.map((c) => `<option value="${c}">${c.replace('_', ' ')}</option>`).join('')}
            </select>
            <label class="settings-hint"><input type="checkbox"
              data-email-unread> Unread only</label>
          </div>
          <div class="email-filters" data-email-bulk hidden>
            <span class="settings-hint" data-email-bulk-count></span>
            <button type="button" class="btn-secondary btn-sm"
              data-email-bulk-read>Mark read</button>
            <button type="button" class="btn-secondary btn-sm"
              data-email-bulk-unread>Mark unread</button>
            <button type="button" class="btn-secondary btn-sm"
              data-email-bulk-clear>Clear selection</button>
          </div>
          <p class="settings-hint" data-email-list-status role="status"></p>
          <div data-email-list><p class="settings-hint" role="status">Loading your mail…</p></div>
          <p class="settings-hint" data-email-count></p>
          <button type="button" class="btn-secondary btn-sm"
            data-email="load-more" hidden>Load more messages</button>
        </section>
        <section class="email-reader" data-email-reader aria-label="Message">
          <p class="settings-hint">Select a message to read it.</p>
        </section>
      </div>
      <section class="email-panel">
        <h4>Drafts</h4>
        <label>Search drafts <input type="search" class="provider-key-input"
          data-draft-search maxlength="200"
          placeholder="Search subject, text, or recipient…"></label>
        <p class="settings-hint" data-email-drafts-status role="status"></p>
        <div data-email-drafts><p class="settings-hint" role="status">Loading drafts…</p></div>
        <div data-email-editor></div>
      </section>
    </div>`;

  const $ = (sel) => bodyEl.querySelector(sel);

  // RY-C: always-visible search/filter words survive Back,
  // refresh and tab reopen (per-account device draft). Restored
  // words sync state before the first load; a late restore (the
  // account scope arriving after render) reloads the lists.
  // The folder picker is server-driven and never restored.
  let emailReady = false;
  wireFormDraft(bodyEl.querySelector('.email-filters'), 'email-filters', {
    onRestore: () => {
      state.q = $('[data-email-q]').value.trim();
      state.category = $('[data-email-category]').value;
      state.unreadOnly = $('[data-email-unread]').checked;
      if (emailReady) void loadMessages();
    },
  });
  wireFormDraft($('[data-draft-search]').closest('label'),
    'email-draft-search', {
      onRestore: () => { if (emailReady) void loadDrafts(); },
    });

  async function loadAccounts() {
    // FIX8-UIUX: this had no catch, so one failed accounts request
    // aborted refresh() — folders/messages never loaded and Drafts
    // sat on "Loading drafts…" forever, though drafts work without
    // an account. Say so plainly and let the rest load.
    let data;
    try {
      data = await json('/email/accounts');
    } catch (err) {
      showToast({ type: 'error', title: 'Your mail account could not be loaded',
        message: `${err?.message || String(err)} Drafts below still work.` });
      data = { accounts: [] };
    }
    state.accounts = data.accounts || [];
    state.guidance = data.app_password_guidance || '';
    if (!state.accountId && state.accounts.length) {
      state.accountId = state.accounts[0].id;
    }
    // P11-UI4: with no account, the one useful action is Connect —
    // Sync/Triage/Search only toast "connect first", so they start
    // disabled and Connect carries the primary style until an
    // account exists (Compose drafts still work without one).
    const hasAccount = state.accounts.length > 0;
    for (const action of ['sync', 'triage-all', 'server-search']) {
      const btn = bodyEl.querySelector(`[data-email="${action}"]`);
      if (btn) { btn.disabled = !hasAccount; btn.title = hasAccount ? (btn.dataset.email === 'triage-all' ? 'Sort your inbox into urgent, action needed, money, travel and more' : '') : 'Connect a mail account first'; }
    }
    for (const sel of ['[data-email-folder]', '[data-email-q]', '[data-email-category]', '[data-email-unread]']) {
      const el = bodyEl.querySelector(sel);
      if (el) { el.disabled = !hasAccount; el.title = hasAccount ? '' : 'Connect a mail account first'; }
    }
    const connectBtn = bodyEl.querySelector('[data-email="connect"]');
    const composeBtn = bodyEl.querySelector('[data-email="compose"]');
    if (connectBtn && composeBtn) {
      connectBtn.className = `${hasAccount ? 'btn-secondary' : 'btn-primary'} btn-sm`;
      composeBtn.className = `${hasAccount ? 'btn-primary' : 'btn-secondary'} btn-sm`;
    }
    const accountSel = $('[data-email-account]');
    accountSel.innerHTML = state.accounts.length
      ? state.accounts.map((a) => `<option value="${a.id}"
          ${a.id === state.accountId ? 'selected' : ''}>${
          escapeHtml(a.label || a.email_address)}</option>`).join('')
      : '<option value="">No account connected</option>';
    // FIX25: a long address still clips in the select — the full
    // words ride in its title; with no account the reader must not
    // say "Select a message" when there is nothing to select.
    accountSel.title = accountSel.selectedOptions[0]?.textContent || '';
    // FIX49-C: the name carries the visible value, so voice control
    // ("click No account connected") and screen readers agree.
    accountSel.setAttribute('aria-label',
      `Account: ${accountSel.selectedOptions[0]?.textContent || 'none'}`);
    // FIX45-C: with no account this select stayed enabled showing
    // only "No account connected" — a control that opens to
    // nothing. Poster/Agent pickers already disable theirs.
    accountSel.disabled = !state.accounts.length;
    if (!state.accounts.length) {
      accountSel.title = 'No account connected — connect one to pick it here';
    }
    if (!hasAccount && !state.selected) {
      $('[data-email-reader]').innerHTML = '<p class="settings-hint">'
        + 'Connect an account to read mail here. '
        + 'Drafts below work without one.</p>';
    }
  }

  async function loadFolders() {
    const qs = state.accountId
      ? `?account_id=${encodeURIComponent(state.accountId)}` : '';
    let data;
    try {
      data = await json(`/email/folders${qs}`);
    } catch (err) {
      // P39-UI32: a failed folder load was an unhandled rejection
      // and the old counts stood as if current. Keep them, say so.
      showToast({ type: 'error', title: 'Folders could not be loaded',
        message: `${err?.message || String(err)} The folder list shown may be out of date.` });
      return;
    }
    state.folders = data.folders || [];
    if (!state.folders.some((f) => f.folder === state.folder)
        && state.folders.length) {
      state.folder = state.folders[0].folder;
    }
    $('[data-email-folder]').innerHTML = state.folders.length
      ? state.folders.map((f) => `<option value="${escapeHtml(f.folder)}"
          ${f.folder === state.folder ? 'selected' : ''}>${
          escapeHtml(f.folder)} (${f.count}${f.unread ? `, ${f.unread} unread` : ''})</option>`).join('')
      : '<option value="INBOX">INBOX</option>';
    $('[data-email-folder]').setAttribute('aria-label', `Folder: ${state.folder}`);
  }

  // P12-CAPABILITY: the list used to stop at the newest 50 with no
  // way further, no unread-only view, and no bulk mark read/unread.
  // The API already returned total/offset and an unread filter.
  function syncBulkBar() {
    const bar = $('[data-email-bulk]');
    bar.hidden = state.checked.size === 0;
    $('[data-email-bulk-count]').textContent =
      `${state.checked.size} selected`;
  }

  let messageSeq = 0;
  async function loadMessages({ append = false } = {}) {
    // A double-click on Load more fetched the same page twice and
    // appended duplicates; a slow earlier search could also land
    // after a newer one and overwrite it.
    if (append && state.loadingMore) return;
    if (append) state.loadingMore = true;
    const seq = append ? messageSeq : ++messageSeq;
    try {
    const offset = append ? state.messages.length : 0;
    const params = new URLSearchParams({ limit: '50', offset: String(offset) });
    if (state.accountId) params.set('account_id', state.accountId);
    if (state.folder) params.set('folder', state.folder);
    if (state.q) params.set('q', state.q);
    if (state.category) params.set('category', state.category);
    if (state.unreadOnly) params.set('unread', 'true');
    const data = await json(`/email/messages?${params}`);
    if (seq !== messageSeq) return;
    // P39-UI32: selection clears only once the new list is really
    // here — a failed load used to eat it and keep the stale list
    // standing as if current.
    if (!append) state.checked.clear();
    $('[data-email-list-status]').textContent = '';
    state.total = data.total || 0;
    state.messages = append
      ? [...state.messages, ...(data.messages || [])]
      : (data.messages || []);
    const list = $('[data-email-list]');
    const countEl = $('[data-email-count]');
    const moreBtn = bodyEl.querySelector('[data-email="load-more"]');
    syncBulkBar();
    if (!state.accounts.length) {
      list.innerHTML = `<p class="settings-hint">Connect an account to
        see your inbox here.</p>`;
      countEl.textContent = '';
      moreBtn.hidden = true;
      return;
    }
    if (!state.messages.length) {
      list.innerHTML = `<p class="settings-hint">${state.unreadOnly
        ? 'No unread messages here.'
        : 'No messages yet. Press Get new mail to fetch the latest.'}</p>`;
      countEl.textContent = '';
      moreBtn.hidden = true;
      return;
    }
    list.innerHTML = state.messages.map((m) => `
      <div class="email-row-wrap">
        <label class="email-check"><input type="checkbox" data-email-check="${m.id}"
          ${state.checked.has(m.id) ? 'checked' : ''}
          aria-label="Select message: ${escapeHtml(m.subject || '(no subject)')}"></label>
        <button type="button" class="email-row${m.seen ? '' : ' email-unread'}"
          data-email-open="${m.id}">
          <span class="email-row-top">
            <strong>${escapeHtml(m.sender_name || m.sender || '(unknown)')}</strong>
            <span class="settings-hint">${escapeHtml(fmtDate(m.date_at))}</span>
          </span>
          <span class="email-row-subject">${escapeHtml(m.subject || '(no subject)')}</span>
          <span class="email-row-snippet">${escapeHtml(m.triage?.summary || m.snippet || '')}</span>
          ${m.triage?.category ? `<span class="email-badge email-badge-${escapeHtml(m.triage.priority || 'normal')}">${
            escapeHtml(String(m.triage.category).replace('_', ' '))} · ${
            escapeHtml(m.triage.priority || '')} · ${
            escapeHtml(m.triage.source || '')}</span>` : ''}
        </button>
      </div>`).join('');
    list.querySelectorAll('[data-email-open]').forEach((btn) => {
      btn.addEventListener('click', () => openMessage(btn.dataset.emailOpen));
    });
    list.querySelectorAll('[data-email-check]').forEach((box) => {
      box.addEventListener('change', () => {
        if (box.checked) state.checked.add(box.dataset.emailCheck);
        else state.checked.delete(box.dataset.emailCheck);
        syncBulkBar();
      });
    });
    countEl.textContent =
      `Showing ${state.messages.length} of ${state.total} messages`;
    moreBtn.hidden = state.messages.length >= state.total;
    } catch (err) {
      if (seq !== messageSeq) return;
      const status = $('[data-email-list-status]');
      status.innerHTML = `Messages could not be loaded (${escapeHtml(err?.message || String(err))}).
        ${state.messages.length ? 'The list below may be out of date.' : ''}
        <button type="button" class="btn-secondary btn-sm" data-email-list-retry>Try again</button>`;
      status.querySelector('[data-email-list-retry]')
        .addEventListener('click', () => loadMessages({ append }));
    } finally {
      if (append) state.loadingMore = false;
    }
  }

  async function bulkSetSeen(seen, btn) {
    const ids = [...state.checked];
    if (!ids.length || btn.disabled) return;
    const bulkBtns = bodyEl.querySelectorAll(
      '[data-email-bulk-read], [data-email-bulk-unread]');
    bulkBtns.forEach((b) => { b.disabled = true; });
    try {
    let done = 0;
    for (const id of ids) {
      try {
        await post(`/email/messages/${encodeURIComponent(id)}/flags`,
          { seen });
        done += 1;
      } catch { /* counted below; one failure must not stop the rest */ }
    }
    showToast(done === ids.length
      ? { type: 'success',
          title: `${done} message${done === 1 ? '' : 's'} marked ${seen ? 'read' : 'unread'}` }
      : { type: 'error',
          title: `Only ${done} of ${ids.length} could be updated` });
    await loadFolders();
    await loadMessages();
    } finally {
      bulkBtns.forEach((b) => { b.disabled = false; });
    }
  }

  let openSeq = 0;
  async function openMessage(id) {
    const seq = ++openSeq;
    let m;
    try {
      m = await json(`/email/messages/${encodeURIComponent(id)}`);
    } catch (err) {
      if (seq !== openSeq) return;
      showToast({ type: 'error', title: 'Could not open that message',
        message: err?.message || String(err) });
      return;
    }
    if (seq !== openSeq) return;
    state.selected = m;
    const reader = $('[data-email-reader]');
    reader.innerHTML = `
      <h4 class="email-reader-subject">${escapeHtml(m.subject || '(no subject)')}</h4>
      <p class="settings-hint">From ${escapeHtml(m.sender_name || '')}
        &lt;${escapeHtml(m.sender)}&gt; · ${escapeHtml(fmtDate(m.date_at))}
        · ${escapeHtml(m.folder)}</p>
      ${m.triage?.category ? `<p><span class="email-badge email-badge-${escapeHtml(m.triage.priority || 'normal')}">${
        escapeHtml(String(m.triage.category).replace('_', ' '))} · ${
        escapeHtml(m.triage.priority || '')} (${escapeHtml(m.triage.source || '')})</span>
        ${escapeHtml(m.triage.summary || '')}</p>` : ''}
      <pre class="email-body">${escapeHtml(m.body_text || '(no body text)')}</pre>
      ${m.body_truncated ? '<p class="settings-hint">Body truncated for local storage.</p>' : ''}
      ${(Array.isArray(m.attachments) ? m.attachments : []).length ? `<div class="email-attachments">
        <strong>Attachments</strong>
        ${(Array.isArray(m.attachments) ? m.attachments : []).map((a) => a?.stored
          ? `<button type="button" class="btn-secondary btn-sm"
              data-email-att="${a.id}" data-email-att-name="${escapeHtml(String(a?.filename || 'attachment'))}">${escapeHtml(String(a?.filename || 'attachment'))}
              (${Math.ceil((Number(a?.size) || 0) / 1024)} KB)</button>`
          : `<span class="settings-hint">${escapeHtml(String(a?.filename || 'attachment'))}
              (${Math.ceil((Number(a?.size) || 0) / 1024)} KB, too large to store)</span>`).join(' ')}
      </div>` : ''}
      <div class="email-nav">
        <button type="button" class="btn-primary btn-sm" data-email="reply">Reply draft</button>
        <button type="button" class="btn-secondary btn-sm" data-email="ai-reply">AI reply draft</button>
        <button type="button" class="btn-secondary btn-sm" data-email="ai-triage">Sort with AI</button>
        <button type="button" class="btn-secondary btn-sm" data-email="toggle-seen">${m.seen ? 'Mark unread' : 'Mark read'}</button>
      </div>
      <p class="settings-hint" data-email-reader-status role="status"></p>`;
    reader.querySelectorAll('[data-email-att]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        if (btn.disabled) return;
        btn.disabled = true;
        try {
          const res = await apiFetch(
            `/email/messages/${encodeURIComponent(m.id)}/attachments/${encodeURIComponent(btn.dataset.emailAtt)}`);
          const blob = await res.blob();
          // RAY-D: a 200 error page saved as the attachment;
          // cross-type like shared/downloads.js — a genuine
          // .html/.json/.xml/.svg attachment keeps its file.
          if (blob.size === 0) throw new Error('That attachment came back empty, so nothing was downloaded. Try again.');
          const ext = (btn.dataset.emailAttName || '')
            .split('.').pop()?.toLowerCase();
          if ((blob.type.startsWith('text/html')
                && ext !== 'html' && ext !== 'htm')
              || ((blob.type.startsWith('application/json')
                || blob.type.startsWith('text/json')
                || /\+json(;|$)/.test(blob.type)
                || blob.type.startsWith('application/problem+json'))
                && ext !== 'json')
              || blob.type.startsWith('application/problem+xml')
              || ((blob.type.startsWith('application/xhtml+xml')
                || blob.type.startsWith('application/xml')
                || blob.type.startsWith('text/xml')
                || /\+xml(;|$)/.test(blob.type))
                && ext !== 'xml' && ext !== 'svg'
                && ext !== 'html' && ext !== 'htm')
              || ((blob.type.startsWith('text/plain')
                || !blob.type)
                && /^(pdf|png|jpe?g|gif|webp|avif|zip|docx|xlsx|pptx|mp[34]|wav|ogg|webm|mov|epub|ics|json|html?|svg|xml)$/.test(ext || ''))) {
            throw new Error('That attachment came back as an error page, so nothing was downloaded. Sign in again, then retry.');
          }
          const url = URL.createObjectURL(blob);
          const a = document.createElement('a');
          a.href = url;
          a.download = btn.dataset.emailAttName || 'attachment';
          a.click();
          URL.revokeObjectURL(url);
        } catch (err) {
          showToast({ type: 'error', title: 'Could not download that attachment',
            message: err?.message || String(err) });
        } finally {
          btn.disabled = false;
        }
      });
    });
    // P39-UI32: reader actions are siblings — reply/AI-reply/triage/
    // mark-seen each guarded only themselves, so they could race and
    // re-render the reader under each other. One at a time now.
    const readerBtns = [...reader.querySelectorAll('.email-nav button')];
    const setReaderBusy = (busy) => readerBtns.forEach((b) => { b.disabled = busy; });
    reader.querySelector('[data-email="reply"]').addEventListener('click',
      (event) => replyDraft(false, event.currentTarget, setReaderBusy));
    reader.querySelector('[data-email="ai-reply"]').addEventListener('click',
      (event) => replyDraft(true, event.currentTarget, setReaderBusy));
    reader.querySelector('[data-email="ai-triage"]').addEventListener('click',
      async (event) => {
        const btn = event.currentTarget;
        if (btn.disabled) return;
        setReaderBusy(true);
        try {
          const out = await post(
            `/email/messages/${encodeURIComponent(m.id)}/triage`,
            { use_model: true });
          showToast({ type: 'success',
            title: out.triage?.category
              ? `Sorted: ${String(out.triage.category).replaceAll('_', ' ')}`
              : 'Triaged' });
          if (out.triage?.note) {
            reader.querySelector('[data-email-reader-status]').textContent =
              out.triage.note;
          }
          await loadMessages();
          await openMessage(m.id);
        } catch (err) {
          showToast({ type: 'error', title: 'Could not triage that message',
            message: err?.message || String(err) });
          setReaderBusy(false);
        }
      });
    reader.querySelector('[data-email="toggle-seen"]').addEventListener('click',
      async (event) => {
        const btn = event.currentTarget;
        if (btn.disabled) return;
        setReaderBusy(true);
        try {
          await post(`/email/messages/${encodeURIComponent(m.id)}/flags`,
            { seen: !m.seen });
          await loadMessages();
          await openMessage(m.id);
        } catch (err) {
          showToast({ type: 'error', title: 'Could not update that message',
            message: err?.message || String(err) });
          setReaderBusy(false);
        }
      });
    if (!m.seen) {
      try {
        await post(`/email/messages/${encodeURIComponent(m.id)}/flags`,
          { seen: true });
        await loadMessages();
      } catch { /* the message is open; the unread flag is cosmetic */ }
    }
  }

  async function replyDraft(useModel, btn, setBusy) {
    const m = state.selected;
    if (!m || btn.disabled) return;
    if (setBusy) setBusy(true); else btn.disabled = true;
    try {
      const draft = await post(
        `/email/messages/${encodeURIComponent(m.id)}/reply-draft`,
        { use_model: useModel });
      showToast({ type: 'success', title: 'Reply draft created' });
      if (draft.note && state.selected?.id === m.id) {
        const st = $('[data-email-reader-status]');
        if (st) st.textContent = draft.note;
      }
      await loadDrafts();
      // The reply draft exists either way; if the editor holds
      // unsaved words, ask before replacing them (declining keeps
      // both — the reply waits in the drafts list).
      await openEditor(draft);
    } catch (err) {
      showToast({ type: 'error', title: 'Could not create the reply draft',
        message: err?.message || String(err) });
    } finally {
      if (setBusy) setBusy(false); else btn.disabled = false;
    }
  }

  let draftSeq = 0;
  async function loadDrafts() {
    // P14-CAPABILITY: search drafts by subject, text, or recipient.
    // P39-UI32: sequenced — a slow earlier search could overwrite a
    // newer one; a failure wiped the shown drafts to an alert.
    const seq = ++draftSeq;
    const q = ($('[data-draft-search]')?.value || '').trim();
    const wrap = $('[data-email-drafts]');
    let data;
    try {
      const params = new URLSearchParams({ limit: String(state.draftLimit) });
      if (q) params.set('q', q);
      data = await json(`/email/drafts?${params}`);
    } catch {
      if (seq !== draftSeq) return;
      const status = $('[data-email-drafts-status]');
      status.innerHTML = `Drafts could not be loaded just now.
        ${state.drafts.length ? 'The drafts below may be out of date.' : ''}
        <button type="button" class="btn-secondary btn-sm" data-draft-retry>Try again</button>`;
      status.querySelector('[data-draft-retry]')
        ?.addEventListener('click', () => loadDrafts());
      if (!state.drafts.length) {
        wrap.innerHTML = '<p class="settings-hint">No drafts shown — try again above.</p>';
      }
      return;
    }
    if (seq !== draftSeq) return;
    $('[data-email-drafts-status]').textContent = '';
    state.drafts = data.drafts || [];
    wrap.innerHTML = state.drafts.length ? state.drafts.map((d) => `
      <div class="email-draft-row">
        <span><strong>${escapeHtml(d.subject || '(no subject)')}</strong>
          <span class="settings-hint">to ${escapeHtml((Array.isArray(d.to) ? d.to : []).join(', ') || '—')}
          · ${escapeHtml(d.status === 'sent' ? 'Sent'
            : d.status === 'sending' ? 'Sending…'
            : d.status === 'failed' ? 'Not sent — sending failed, you can try again'
            : 'Draft — not sent')}
          · ${escapeHtml(d.source === 'ai_reply'
            ? 'AI draft — check it before sending'
            : d.source === 'template'
              ? 'starter template — finish it before sending'
              : 'written by you')}${(Array.isArray(d.attachment_names)
              && d.attachment_names.length)
              ? ` · attached: ${escapeHtml(d.attachment_names.join(', '))}`
              : ''}${(Array.isArray(d.attachment_missing_names)
              && d.attachment_missing_names.length)
              ? ` · attachment missing its file: ${escapeHtml(d.attachment_missing_names.join(', '))} — edit to remove it or attach the file again`
              : ''}</span></span>
        <span class="email-nav">
          ${d.status !== 'sent' && d.status !== 'sending' ? `<button type="button" class="btn-secondary btn-sm" data-draft-action
            data-draft-edit="${d.id}" aria-label="Edit draft ${escapeHtml(d.subject || '(no subject)')}">Edit</button>
          <button type="button" class="btn-secondary btn-sm" data-draft-action
            data-draft-send="${d.id}" aria-label="Send draft ${escapeHtml(d.subject || '(no subject)')}">Send…</button>` : ''}
          <button type="button" class="btn-secondary btn-sm" data-draft-action
            data-draft-duplicate="${d.id}" aria-label="Copy draft ${escapeHtml(d.subject || '(no subject)')}">Copy</button>
          ${d.status !== 'sending' ? `<button type="button" class="btn-secondary btn-sm" data-draft-action
            data-draft-delete="${d.id}" aria-label="Delete draft ${escapeHtml(d.subject || '(no subject)')}">Delete</button>` : ''}
        </span>
      </div>`).join('')
      : `<p class="settings-hint">${($('[data-draft-search]')?.value || '').trim()
        ? 'No drafts match that search.'
        : 'No drafts yet. Compose or reply to create one.'}</p>${($('[data-draft-search]')?.value || '').trim()
        ? '' : '<button type="button" class="btn-secondary btn-sm sg-empty-action" data-draft-compose>Compose an email</button>'}`;
    if (state.drafts.length) {
      // P19-EVERYDAY: exact total + a way past the first page.
      const foot = document.createElement('p');
      foot.className = 'settings-hint';
      foot.textContent = `Showing ${state.drafts.length} of ${data.total ?? state.drafts.length} drafts.`;
      wrap.appendChild(foot);
      if (data.has_more) {
        const more = document.createElement('button');
        more.type = 'button';
        more.className = 'btn-secondary btn-sm';
        more.textContent = 'Show more drafts';
        more.addEventListener('click', () => {
          if (state.loadingDrafts) return;
          state.loadingDrafts = true;
          more.disabled = true;
          state.draftLimit += 50;
          loadDrafts().finally(() => { state.loadingDrafts = false; });
        });
        wrap.appendChild(more);
      }
    }
    wrap.querySelector('[data-draft-compose]')?.addEventListener('click', () => {
      bodyEl.querySelector('[data-email="compose"]')?.click();
    });
    syncRovingTabStops(wrap, '[data-draft-action]');
    wrap.querySelectorAll('[data-draft-edit]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        // FIX42-E: list rows are light (no body); load the
        // whole draft before editing — opening the light row
        // would show an empty body and saving would wipe it.
        if (btn.disabled) return;
        btn.disabled = true;
        try {
          const whole = await json(
            `/email/drafts/${encodeURIComponent(btn.dataset.draftEdit)}`);
          await openEditor(whole);
        } catch (err) {
          showToast({ type: 'error', title: 'Could not open draft', message: err?.message || String(err) });
        } finally {
          if (btn.isConnected) btn.disabled = false;
        }
      });
    });
    wrap.querySelectorAll('[data-draft-send]').forEach((btn) => {
      btn.addEventListener('click', () => sendDraft(
        state.drafts.find((d) => d.id === btn.dataset.draftSend), btn));
    });
    const rowBusy = (btn, busy) => btn.closest('.email-draft-row')
      ?.querySelectorAll('[data-draft-action]')
      .forEach((b) => { b.disabled = busy; });
    wrap.querySelectorAll('[data-draft-duplicate]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        // P13-CAPABILITY: copy to reuse — the copy is a fresh draft,
        // never sent; open it so it can be edited right away.
        if (btn.disabled) return;
        rowBusy(btn, true);
        try {
          const copy = await post(
            `/email/drafts/${encodeURIComponent(btn.dataset.draftDuplicate)}/duplicate`, {});
          showToast({ type: 'success', title: 'Draft copied',
            message: 'The copy is a new draft. Nothing was sent.' });
          await loadDrafts();
          await openEditor(copy);
        } catch (err) {
          showToast({ type: 'error', title: err?.message || String(err) });
          if (btn.isConnected) rowBusy(btn, false);
        }
      });
    });
    wrap.querySelectorAll('[data-draft-delete]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        if (btn.disabled) return;
        btn.disabled = true;
        const subject = btn.getAttribute('aria-label').replace('Delete draft ', '');
        const ok = await showConfirmDialog({
          title: 'Delete this draft?',
          message: `“${subject}” will be deleted. You can undo straight after deleting. Nothing is sent.`,
          confirmLabel: 'Delete',
        });
        if (!ok) { btn.disabled = false; return; }
        try {
          const deleted = await (await apiFetch(
            `/email/drafts/${encodeURIComponent(btn.dataset.draftDelete)}`,
            { method: 'DELETE' })).json().catch(() => ({}));
          // P39-UI32: deleting the draft open in the editor left the
          // editor editing a ghost — Save then failed against a
          // deleted id. Close it and say so.
          const wasOpen = state.editingDraft?.id === btn.dataset.draftDelete;
          if (wasOpen) {
            state.editingDraft = null;
            $('[data-email-editor]').innerHTML = '';
          }
          await loadDrafts();
          // Round P-D: the delete journals an undo (draft +
          // attachments); offer it like calendar/life deletes.
          showToast({ type: 'success', title: 'Draft deleted',
            message: deleted.undo_journal_id
              ? `Undo brings it back.${wasOpen ? ' It was open in the editor, so the editor closed too.' : ''}`
              : 'It was too large to keep an undo copy.',
            ...(deleted.undo_journal_id ? { action: {
              label: 'Undo', run: async () => {
                try {
                  const result = await post(
                    `/undo/${encodeURIComponent(deleted.undo_journal_id)}`, {});
                  showToast({ type: 'success', title: 'Undone',
                    message: result.message || '' });
                  await loadDrafts();
                } catch (err) {
                  showToast({ type: 'error', title: 'Could not undo',
                    message: err?.message || String(err) });
                }
              } } } : {}) });
        } catch (err) {
          showToast({ type: 'error', title: 'Draft could not be deleted',
            message: err?.message || String(err) });
          btn.disabled = false;
        }
      });
    });
  }

  async function sendDraft(draft, btn) {
    // One confirm and one send per draft: a double-click used to
    // open two confirms, and confirming both sent the mail twice.
    if (!draft || state.sendingDrafts.has(draft.id)) return;
    // P39-UI32: the editor may hold newer unsaved edits to this
    // very draft — sending now would send the older saved words
    // while the screen shows different ones. Hold the send.
    if (state.editingDraft?.id === draft.id && editorDirty()) {
      showToast({ type: 'error', title: 'Save your changes first',
        message: 'The editor has unsaved edits to this draft. Sending now would send the older saved words.' });
      $('[data-email-editor] [name="body"]')?.focus();
      return;
    }
    // Round U-C: approval must judge the saved draft as it is
    // now, not a possibly stale row — and a stored attachment
    // whose file content is missing refuses plainly BEFORE the
    // confirmation, never approved as if the file were there.
    let fresh = draft;
    try {
      fresh = await json(`/email/drafts/${encodeURIComponent(draft.id)}`);
    } catch (err) {
      showToast({ type: 'error', title: 'Could not check this draft',
        message: `${err?.message || String(err)} Nothing was sent.` });
      return;
    }
    const missingFiles = (Array.isArray(fresh.attachments)
      ? fresh.attachments : [])
      .filter((a) => a?.missing_content)
      .map((a) => a.filename || 'attachment');
    if (missingFiles.length) {
      showToast({ type: 'error',
        title: `Attachment missing its file: ${missingFiles.join(', ')}`,
        message: 'That file content is not in Sangam, so this draft cannot be sent with it. Edit the draft to remove it or attach the file again. Nothing was sent and your draft is unchanged.' });
      return;
    }
    draft = { ...draft, ...fresh,
      attachment_names: (Array.isArray(fresh.attachments)
        ? fresh.attachments : []).map((a) => a.filename).filter(Boolean) };
    // G3 approval clarity: never ask "Send now?" for a draft
    // that cannot send yet (no account / no sending account
    // chosen) and only fail after the user approved.
    const fromAccount = state.accounts.find((a) => a.id === draft.account_id);
    if (!fromAccount) {
      showToast({ type: 'error',
        title: state.accounts.length
          ? 'Choose a sending account first'
          : 'Connect an email account first',
        message: state.accounts.length
          ? 'Edit this draft and pick the From account, then send. Nothing was sent.'
          : 'This draft is saved safely. Connect an account above, edit the draft to pick it, then send. Nothing was sent.' });
      return;
    }
    if (!fromAccount.smtp_configured) {
      showToast({ type: 'error', title: 'Sending is not set up for this account',
        message: `“${fromAccount.email_address}” has no outgoing (SMTP) server saved, so this draft cannot be sent yet. Nothing was sent.` });
      return;
    }
    state.sendingDrafts.add(draft.id);
    if (btn) btn.disabled = true;
    try {
    const cc = (Array.isArray(draft.cc) ? draft.cc : []).filter(Boolean);
    // RO-C: approval must name every file leaving the device,
    // not just the people — attachments were invisible here.
    const attached = (Array.isArray(draft.attachment_names)
      ? draft.attachment_names : []).filter(Boolean);
    const ok = await showConfirmDialog({
      title: 'Send this email?',
      message: `“${draft.subject || '(no subject)'}” will be sent from `
        + `${fromAccount.email_address} to `
        + `${(Array.isArray(draft.to) ? draft.to : []).join(', ')}`
        + `${cc.length ? `, copy to ${cc.join(', ')}` : ''} now. `
        + `${attached.length
          ? `Attached: ${attached.join(', ')}. ` : ''}`
        + 'This cannot be undone.',
      confirmLabel: 'Send now', danger: false,
    });
    if (!ok) return;
    try {
      await post(`/email/drafts/${encodeURIComponent(draft.id)}/send`,
        { confirm: true });
      showToast({ type: 'success', title: 'Email sent' });
      if (state.editingDraft?.id === draft.id) {
        state.editingDraft = null;
        $('[data-email-editor]').innerHTML = '';
      }
    } catch (err) {
      showToast({ type: 'error', title: err?.message || String(err) });
    }
    await loadDrafts();
    } finally {
      state.sendingDrafts.delete(draft.id);
      if (btn && btn.isConnected) btn.disabled = false;
    }
  }


  // P39-UI32: typed words in the draft editor (and connect form)
  // were silently replaced by opening another draft, cancelling, or
  // a save finishing. Snapshot the fields; dirty means "different
  // from what was opened/last saved".
  let editorOpenedSnapshot = null;
  // RO-C: indexes of stored attachments the person removed in
  // the editor; part of the dirty snapshot like typed words.
  let editorRemovedAttachments = new Set();
  function editorSnapshot() {
    const form = $('[data-email-draft-form]');
    if (!form) return null;
    const val = (name) => form.querySelector(`[name="${name}"]`)?.value ?? '';
    const files = form.querySelector('[name="files"]')?.files;
    return JSON.stringify([val('account_id'), val('to'), val('cc'),
      val('subject'), val('body'),
      [...(files || [])].map((f) => `${f.name}:${f.size}`),
      [...editorRemovedAttachments].sort((a, b) => a - b)]);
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
      title: 'Discard your unsaved draft changes?',
      message: 'What you typed in the draft editor has not been saved. '
        + 'Discarding loses those words. Nothing is sent either way.',
      confirmLabel: 'Discard my changes',
    });
    // Words typed while the dialog was open are newer than the
    // words judged: ask again rather than discarding them under
    // the first answer.
    if (ok && editorSnapshot() !== judged) return confirmDiscardEditor();
    return ok;
  }

  // RV-E: phone Back is the editor's Cancel — it closes only the
  // editor (asking about unsaved changes exactly as Cancel does,
  // staying armed while a save is in flight or the person keeps
  // editing) instead of switching tab underneath and leaving the
  // draft open unseen (measured 390px: Back from Compose landed
  // on Chat). Manual closes disarm, so no dead Back remains.
  function closeEditor(focusBack = false) {
    popOverlayHistory(closeEditorForBack);
    const editor = $('[data-email-editor]');
    const owned = editor.contains(document.activeElement)
      || document.activeElement === document.body;
    editor.innerHTML = '';
    state.editingDraft = null;
    editorOpenedSnapshot = null;
    if (focusBack && owned) {
      bodyEl.querySelector('[data-email="compose"]')?.focus();
    }
  }
  async function closeEditorForBack() {
    const submit = $('[data-email-draft-form] [type="submit"]');
    if (!submit) return;
    if (submit.disabled) { pushOverlayHistory(closeEditorForBack); return; }
    if (await confirmDiscardEditor()) closeEditor(true);
    else if ($('[data-email-draft-form]')) {
      pushOverlayHistory(closeEditorForBack);
    }
  }

  async function openEditor(draft) {
    if (!(await confirmDiscardEditor())) return false;
    state.editingDraft = draft || null;
    const editor = $('[data-email-editor]');
    editor.innerHTML = `
      <form data-email-draft-form class="email-editor">
        <h4>${draft ? 'Edit draft' : 'Compose'}</h4>
        <p class="settings-hint">Saving a draft never sends it. Sending is a
          separate step and always asks you first.${state.accounts.length ? ''
            : ' No account is connected yet, so this can only be saved as a draft for now.'}</p>
        <label>From account
          <select name="account_id">
            ${state.accounts.length ? state.accounts.map((a) => `<option value="${a.id}"
              ${(draft?.account_id || state.accountId) === a.id ? 'selected' : ''}>${
              escapeHtml(a.email_address)}${a.smtp_configured ? '' : ' (sending not set up)'}</option>`).join('')
              : '<option value="">No account connected — draft only</option>'}
          </select></label>
        <label>To <input name="to" required
          value="${escapeHtml((draft?.to || []).join(', '))}"
          placeholder="name@example.com, …"></label>
        <label>Cc (send a copy to) <input name="cc"
          value="${escapeHtml((draft?.cc || []).join(', '))}"></label>
        <label>Subject <input name="subject"
          value="${escapeHtml(draft?.subject || '')}"></label>
        <label>Body <textarea name="body" rows="10">${
          escapeHtml(draft?.body || '')}</textarea></label>
        <div data-existing-attachments></div>
        <label>${draft?.attachments?.length
          ? 'Add more attachments (max 3 MB total, kept with the ones above)'
          : 'Attachments (max 3 MB total)'}
          <input type="file" name="files" multiple></label>
        <div class="email-nav">
          <button type="submit" class="btn-primary btn-sm">Save draft</button>
          <button type="button" class="btn-secondary btn-sm" data-email="cancel-editor">Cancel</button>
        </div>
        <p class="settings-hint" data-email-editor-status role="status"></p>
      </form>`;
    // RO-C: stored attachments are named in the editor with a
    // Remove each — they used to be invisible, and adding a
    // file silently replaced them all on save.
    editorRemovedAttachments = new Set();
    let existingAttachments = Array.isArray(draft?.attachments)
      ? draft.attachments : [];
    const renderExistingAttachments = () => {
      const wrap = editor.querySelector('[data-existing-attachments]');
      if (!wrap) return;
      const kept = existingAttachments
        .map((a, i) => ({ a, i }))
        .filter(({ i }) => !editorRemovedAttachments.has(i));
      wrap.innerHTML = kept.length
        ? `<p class="settings-hint">Already attached (kept when you save):</p>`
          + kept.map(({ a, i }) => `<p class="settings-hint">`
            + `${escapeHtml(a.filename || 'attachment')}${a.missing_content
              ? ' — missing its file in Sangam; remove it or attach the file again before sending' : ''} `
            + `<button type="button" class="btn-secondary btn-sm" `
            + `data-remove-attachment="${i}" `
            + `aria-label="Remove attachment ${escapeHtml(a.filename || 'attachment')}">Remove</button></p>`).join('')
        : '';
      wrap.querySelectorAll('[data-remove-attachment]').forEach((btn) => {
        btn.addEventListener('click', () => {
          editorRemovedAttachments.add(Number(btn.dataset.removeAttachment));
          renderExistingAttachments();
        });
      });
    };
    renderExistingAttachments();
    editorOpenedSnapshot = editorSnapshot();
    pushOverlayHistory(closeEditorForBack);
    editor.querySelector('[data-email="cancel-editor"]')
      .addEventListener('click', async () => {
        if (!(await confirmDiscardEditor())) return;
        closeEditor(true);
      });
    editor.querySelector('[data-email-draft-form]')
      .addEventListener('submit', async (event) => {
        event.preventDefault();
        const toInput = event.target.querySelector('[name="to"]');
        if (!toInput.value.split(',').some((s) => s.trim())) {
          editor.querySelector('[data-email-editor-status]').textContent =
            'Write who this draft is to first.';
          markInvalid(toInput);
          return;
        }
        const release = guardSubmit(event);
        if (!release) return;
        const submittedSnapshot = editorSnapshot();
        // RAM judge: what this save holds, remembered so a file
        // picked or an attachment removed while saving is kept
        // unsaved instead of silently dropped/reverted below.
        const submittedRemoved = [...editorRemovedAttachments];
        try {
        const form = new FormData(event.target);
        const files = [...event.target.querySelector('[name="files"]').files];
        const submittedFileSig = files
          .map((f) => `${f.name}:${f.size}`).join('|');
        const emptyFile = files.find((f) => !f.size);
        if (emptyFile) {
          editor.querySelector('[data-email-editor-status]').textContent =
            `The attachment “${emptyFile.name}” is empty, so there is no file content to save or send. Remove it or pick the file again. Your draft words are still here and nothing was sent.`;
          return;
        }
        const attachments = [];
        for (const file of files) {
          const buf = new Uint8Array(await file.arrayBuffer());
          let binary = '';
          buf.forEach((b) => { binary += String.fromCharCode(b); });
          attachments.push({
            filename: file.name, content_type: file.type
              || 'application/octet-stream',
            content_b64: btoa(binary),
          });
        }
        const payload = {
          account_id: form.get('account_id') || null,
          to: String(form.get('to') || '').split(',').map((s) => s.trim()).filter(Boolean),
          cc: String(form.get('cc') || '').split(',').map((s) => s.trim()).filter(Boolean),
          subject: form.get('subject'), body: form.get('body'),
          ...(attachments.length ? { attachments } : {}),
          // RO-C: editing appends new files to the kept stored
          // ones and removes only the named indexes — never a
          // silent replace-all.
          ...(state.editingDraft ? {
            attachments_mode: 'append',
            remove_attachment_indexes: submittedRemoved,
          } : {}),
        };
        try {
          let saved = null;
          if (state.editingDraft) {
            saved = await json(`/email/drafts/${encodeURIComponent(state.editingDraft.id)}`, {
              method: 'PUT',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify(payload),
            });
          } else {
            saved = await post('/email/drafts', payload);
          }
          // Round Q-C: an edit save journals its undo (previous
          // draft + attachments); offer it like the delete does.
          // Words typed while saving stay in the editor either way.
          showToast({ type: 'success', title: 'Draft saved',
            ...(saved?.undo_journal_id ? { action: {
              label: 'Undo', run: async () => {
                try {
                  const result = await post(
                    `/undo/${encodeURIComponent(saved.undo_journal_id)}`, {});
                  showToast({ type: 'success', title: 'Undone',
                    message: result.message || '' });
                  await loadDrafts();
                } catch (err) {
                  showToast({ type: 'error', title: 'Could not undo',
                    message: err?.message || String(err) });
                }
              } } } : {}) });
          if (editorSnapshot() !== submittedSnapshot) {
            // Words typed while saving are newer than what was
            // saved: keep the editor open on the saved draft and
            // name them unsaved instead of wiping them.
            if (saved?.id) state.editingDraft = saved;
            // The stored set changed under the open editor:
            // re-name it from the saved draft so a later Remove
            // points at the right file.
            existingAttachments = Array.isArray(saved?.attachments)
              ? saved.attachments : existingAttachments;
            // RAM judge: a removal made while saving was not
            // in this save — keep it, re-pointed at the saved
            // set (submitted removals shift later indexes).
            const mapped = [...editorRemovedAttachments]
              .filter((i) => !submittedRemoved.includes(i))
              .map((i) => i
                - submittedRemoved.filter((j) => j < i).length);
            editorRemovedAttachments = new Set(mapped);
            renderExistingAttachments();
            // Picked files are stored now; clear the picker so
            // saving the newer words does not append them twice
            // — unless a different file was picked meanwhile,
            // which is not stored yet and must stay picked.
            const picker = editor.querySelector('[name="files"]');
            if (picker && [...picker.files]
              .map((f) => `${f.name}:${f.size}`).join('|')
              === submittedFileSig) picker.value = '';
            editorOpenedSnapshot = submittedSnapshot;
            editor.querySelector('[data-email-editor-status]').textContent =
              'Saved. Changes you made while saving are still here, unsaved — save again to keep them.';
          } else {
            closeEditor(true);
          }
          await loadDrafts();
        } catch (err) {
          editor.querySelector('[data-email-editor-status]').textContent =
            err?.message || String(err);
        }
        } finally {
          release();
        }
      });
    editor.scrollIntoView({ block: 'nearest' });
    // FIX48-C: Compose scrolled the editor into view but left focus
    // on the Compose button, off-screen (measured focusY -843 at
    // 320). Land on the first field that still needs words.
    const toField = editor.querySelector('[name="to"]');
    const subjectField = editor.querySelector('[name="subject"]');
    const bodyField = editor.querySelector('[name="body"]');
    (toField?.value.trim() ? (subjectField?.value.trim() ? bodyField : subjectField)
      : toField)?.focus({ preventScroll: true });
    return true;
  }

  let connectOpenedSnapshot = null;
  function connectSnapshot() {
    const form = $('[data-email-connect-form]');
    if (!form) return null;
    return JSON.stringify([...form.querySelectorAll('input, select')]
      .map((el) => el.value));
  }
  async function confirmDiscardConnect() {
    const now = connectSnapshot();
    if (now === null || now === connectOpenedSnapshot) return true;
    const ok = await showConfirmDialog({
      title: 'Discard the account details you typed?',
      message: 'The connect form has details that were not saved. '
        + 'Discarding clears them, including the app password.',
      confirmLabel: 'Discard them',
    });
    if (ok && connectSnapshot() !== now) return confirmDiscardConnect();
    return ok;
  }

  // P44-UI37: the account can be saved and only its connection test
  // fail; pressing Connect again then created a second account.
  let createdAccountId = null;
  let createdForSnapshot = null;
  function closeConnect(focusBack = false) {
    popOverlayHistory(closeConnectForBack);
    const wrap = $('[data-email-connect]');
    const owned = wrap.contains(document.activeElement)
      || document.activeElement === document.body;
    wrap.innerHTML = '';
    connectOpenedSnapshot = null;
    if (focusBack && owned) {
      bodyEl.querySelector('[data-email="connect"]')?.focus();
    }
  }
  async function closeConnectForBack() {
    const submit = $('[data-email-connect-form] [type="submit"]');
    if (!submit) return;
    if (submit.disabled) { pushOverlayHistory(closeConnectForBack); return; }
    if (await confirmDiscardConnect()) closeConnect(true);
    else if ($('[data-email-connect-form]')) {
      pushOverlayHistory(closeConnectForBack);
    }
  }

  async function openConnect() {
    if (!(await confirmDiscardConnect())) return;
    createdAccountId = null; createdForSnapshot = null;
    const wrap = $('[data-email-connect]');
    wrap.innerHTML = `
      <form data-email-connect-form class="email-panel email-editor">
        <h4>Connect an email account</h4>
        <p class="settings-hint">${escapeHtml(state.guidance)}</p>
        <label>Email address <input name="email_address" type="email" required
          autocomplete="email" placeholder="you@example.com"></label>
        <label>App password <input name="password" type="password" required
          autocomplete="off" placeholder="App password (stored encrypted)"></label>
        <label>Incoming mail server (IMAP host) <input name="imap_host" required
          placeholder="imap.example.com"></label>
        <div class="email-nav">
          <label>Incoming port (IMAP) <select name="imap_port">
            <option value="993" selected>993</option>
            <option value="143">143</option></select></label>
          <label>Incoming security (IMAP) <select name="imap_security">
            <option value="ssl" selected>SSL/TLS</option>
            <option value="starttls">STARTTLS</option></select></label>
        </div>
        <label>Outgoing mail server for sending (SMTP host, optional)
          <input name="smtp_host" placeholder="smtp.example.com"></label>
        <div class="email-nav">
          <label>Outgoing port (SMTP) <select name="smtp_port">
            <option value="587" selected>587</option>
            <option value="465">465</option>
            <option value="2525">2525</option>
            <option value="25">25</option></select></label>
          <label>Outgoing security (SMTP) <select name="smtp_security">
            <option value="starttls" selected>STARTTLS</option>
            <option value="ssl">SSL/TLS</option></select></label>
        </div>
        <label>Label (optional) <input name="label" placeholder="Personal"></label>
        <div class="email-nav">
          <button type="submit" class="btn-primary btn-sm">Connect</button>
          <button type="button" class="btn-secondary btn-sm" data-email="cancel-connect">Cancel</button>
        </div>
        <p class="settings-hint" data-email-connect-status role="status"></p>
      </form>`;
    connectOpenedSnapshot = connectSnapshot();
    pushOverlayHistory(closeConnectForBack);
    // FIX48-C: same lost-focus gap as Compose — bring the form and
    // the keyboard to the first field.
    wrap.scrollIntoView({ block: 'nearest' });
    addPasswordShowHide(wrap.querySelector('[name="password"]'), 'app password');
    wrap.querySelector('[name="email_address"]')?.focus({ preventScroll: true });
    wrap.querySelector('[data-email="cancel-connect"]')
      .addEventListener('click', async () => {
        if (!(await confirmDiscardConnect())) return;
        closeConnect(true);
      });
    wrap.querySelector('[data-email-connect-form]')
      .addEventListener('submit', async (event) => {
        event.preventDefault();
        const status = wrap.querySelector('[data-email-connect-status]');
        const blank = ['email_address', 'password', 'imap_host']
          .map((name) => event.target.querySelector(`[name="${name}"]`))
          .find((input) => !input.value.trim());
        if (blank) {
          status.textContent = 'Fill in the marked box first.';
          markInvalid(blank);
          return;
        }
        const release = guardSubmit(event);
        if (!release) return;
        const form = new FormData(event.target);
        const submittedSnapshot = connectSnapshot();
        status.textContent = 'Connecting…';
        try {
          const acct = (createdAccountId
              && createdForSnapshot === submittedSnapshot)
            ? { id: createdAccountId }
            : await post('/email/accounts', {
              email_address: form.get('email_address'),
              password: form.get('password'),
              imap_host: form.get('imap_host'),
              imap_port: Number(form.get('imap_port')),
              imap_security: form.get('imap_security'),
              smtp_host: form.get('smtp_host') || '',
              smtp_port: Number(form.get('smtp_port')),
              smtp_security: form.get('smtp_security'),
              label: form.get('label') || '',
            });
          createdAccountId = acct.id;
          createdForSnapshot = submittedSnapshot;
          state.accountId = acct.id;
          const test = await post(
            `/email/accounts/${encodeURIComponent(acct.id)}/test`, {});
          status.textContent = `Connected. Folders: ${(Array.isArray(test.folders) ? test.folders : []).join(', ')}`;
          showToast({ type: 'success', title: 'Email account connected' });
          closeConnect(true);
          createdAccountId = null; createdForSnapshot = null;
          await refresh();
        } catch (err) {
          status.textContent = createdAccountId
            && createdForSnapshot === submittedSnapshot
            ? `Your account was saved, but the connection test failed: ${err?.message || String(err)} Check the details and press Connect again — it will retest the saved account and will not create a second account.`
            : (err?.message || String(err));
        } finally {
          release();
        }
      });
  }

  async function refresh() {
    // Drafts are local and independent of the account: load them
    // alongside, not after three account requests in a row.
    const drafts = loadDrafts();
    await loadAccounts();
    await loadFolders();
    await loadMessages();
    await drafts;
  }

  // P39-UI32: switching account/folder left the previous message
  // in the reader, still reply-able as if it belonged here.
  function clearReader() {
    state.selected = null;
    $('[data-email-reader]').innerHTML = `<p class="settings-hint">${
      state.accounts.length
        ? 'Select a message to read it.'
        : 'Connect an account to read mail here. Drafts below work without one.'
    }</p>`;
  }
  $('[data-email-account]').addEventListener('change', async (e) => {
    state.accountId = e.target.value;
    state.folder = 'INBOX';
    clearReader();
    await loadFolders();
    await loadMessages();
  });
  $('[data-email-folder]').addEventListener('change', async (e) => {
    state.folder = e.target.value;
    e.target.setAttribute('aria-label', `Folder: ${state.folder}`);
    clearReader();
    await loadMessages();
  });
  let searchTimer = null;
  $('[data-email-q]').addEventListener('input', (e) => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(async () => {
      state.q = e.target.value.trim();
      await loadMessages();
    }, 300);
  });
  let draftSearchTimer = null;
  $('[data-draft-search]').addEventListener('input', () => {
    state.draftLimit = 50;
    clearTimeout(draftSearchTimer);
    draftSearchTimer = setTimeout(() => { void loadDrafts(); }, 300);
  });
  $('[data-email-category]').addEventListener('change', async (e) => {
    state.category = e.target.value;
    await loadMessages();
  });
  $('[data-email-unread]').addEventListener('change', async (e) => {
    state.unreadOnly = e.target.checked;
    await loadMessages();
  });
  bodyEl.querySelector('[data-email="load-more"]')
    .addEventListener('click', () => loadMessages({ append: true }));
  $('[data-email-bulk-read]').addEventListener('click',
    (event) => bulkSetSeen(true, event.currentTarget));
  $('[data-email-bulk-unread]').addEventListener('click',
    (event) => bulkSetSeen(false, event.currentTarget));
  $('[data-email-bulk-clear]').addEventListener('click', () => {
    state.checked.clear();
    bodyEl.querySelectorAll('[data-email-check]').forEach((box) => {
      box.checked = false;
    });
    syncBulkBar();
  });
  bodyEl.querySelector('[data-email="connect"]')
    .addEventListener('click', openConnect);
  bodyEl.querySelector('[data-email="compose"]')
    .addEventListener('click', () => openEditor(null));
  // P44-UI37: sync, server search and triage each guarded only
  // themselves, so they could race (and triage spend) together.
  const toolbarBtns = ['sync', 'server-search', 'triage-all']
    .map((a) => bodyEl.querySelector(`[data-email="${a}"]`)).filter(Boolean);
  const setToolbarBusy = (busy) => toolbarBtns.forEach((b) => {
    b.disabled = busy || !state.accounts.length;
  });
  bodyEl.querySelector('[data-email="sync"]')
    .addEventListener('click', async (event) => {
      const btn = event.currentTarget;
      if (!state.accountId) {
        showToast({ type: 'error', title: 'Connect an account first' });
        return;
      }
      if (btn.disabled) return;
      setToolbarBusy(true);
      try {
        const out = await post(
          `/email/accounts/${encodeURIComponent(state.accountId)}/sync`,
          { limit: 100 });
        showToast({ type: 'success',
          title: `Synced ${Number(out.fetched) || 0} messages (${Number(out.created) || 0} new)` });
        await loadFolders();
        await loadMessages();
      } catch (err) {
        showToast({ type: 'error', title: err?.message || String(err) });
      } finally {
        setToolbarBusy(false);
      }
    });
  bodyEl.querySelector('[data-email="server-search"]')
    .addEventListener('click', async (event) => {
      const btn = event.currentTarget;
      if (!state.accountId) {
        showToast({ type: 'error', title: 'Connect an account first' });
        return;
      }
      const searchInput = $('[data-email-q]');
      const query = searchInput.value.trim();
      if (!query) {
        showToast({ type: 'info',
          title: 'Type a search first — try from:, subject: or unseen' });
        markInvalid(searchInput);
        return;
      }
      if (btn.disabled) return;
      setToolbarBusy(true);
      try {
        const out = await post(
          `/email/accounts/${encodeURIComponent(state.accountId)}/search`,
          { query, folder: state.folder, limit: 100 });
        showToast({ type: 'success',
          title: `Server found ${plural(out.matched, 'message')}, ${Number(out.created) || 0} newly saved`,
          message: 'Your search words stay in the box; the list below is filtered by them.' });
        // P39-UI32: the typed query (and anything typed while the
        // server searched) used to be wiped here.
        state.q = searchInput.value.trim();
        await loadFolders();
        await loadMessages();
      } catch (err) {
        showToast({ type: 'error', title: err?.message || String(err) });
      } finally {
        setToolbarBusy(false);
      }
    });
  bodyEl.querySelector('[data-email="triage-all"]')
    .addEventListener('click', async (event) => {
      const btn = event.currentTarget;
      if (btn.disabled) return;
      setToolbarBusy(true);
      try {
        const out = await post('/email/triage',
          { account_id: state.accountId || null, all: true });
        showToast({ type: 'success', title: `Triaged ${Number(out.triaged) || 0} messages` });
        await loadMessages();
      } catch (err) {
        showToast({ type: 'error', title: 'Triage failed',
          message: err?.message || String(err) });
      } finally {
        setToolbarBusy(false);
      }
    });

  try {
    await refresh();
    emailReady = true;
  } catch (err) {
    const list = $('[data-email-list]');
    list.innerHTML = `<p class="settings-hint" role="alert">Could not load your mail: ${escapeHtml(err?.message || String(err))}</p>
      <button type="button" class="btn-secondary btn-sm" data-email-retry>Try again</button>`;
    list.querySelector('[data-email-retry]').addEventListener('click',
      () => renderEmailPage(bodyEl));
  }
}
