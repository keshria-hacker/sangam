/**
 * Email — Work › Email (Phase 7 P7-9).
 *
 * Connect an IMAP account with an app password (encrypted, never shown
 * again), sync a bounded inbox, search, AI/rules triage badges, read
 * as plain text (never HTML), reply/compose drafts, and send ONLY via
 * an explicit confirm dialog. Nothing here auto-sends.
 */
import { apiFetch } from '../../shared/http.js';
import { showToast } from '../../shared/toast.js';
import { escapeHtml, syncRovingTabStops } from '../../shared/utils.js';
import { showConfirmDialog } from '../../shared/confirm.js';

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
  return d.toLocaleDateString([], { month: 'short', day: 'numeric' })
    + ' ' + d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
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
    sendingDrafts: new Set(), loadingMore: false,
  };
  bodyEl.innerHTML = `
    <div class="email-page">
      <div class="email-toolbar">
        <h3 class="email-title">Email</h3>
        <div class="email-nav">
          <select data-email-account aria-label="Account"></select>
          <button type="button" class="btn-secondary btn-sm" data-email="sync">Sync</button>
          <button type="button" class="btn-secondary btn-sm" data-email="triage-all">Triage inbox</button>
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
            <select data-email-folder aria-label="Folder"></select>
            <input type="search" data-email-q placeholder="Search mail… (from:, subject:, unseen)"
              aria-label="Search mail">
            <button type="button" class="btn-secondary btn-sm" data-email="server-search"
              title="Ask the mail server, including older mail not synced yet">Search server</button>
            <select data-email-category aria-label="Triage category">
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
          <div data-email-list><p class="settings-hint">Loading…</p></div>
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
        <div data-email-drafts><p class="settings-hint" role="status">Loading drafts…</p></div>
        <div data-email-editor></div>
      </section>
    </div>`;

  const $ = (sel) => bodyEl.querySelector(sel);

  async function loadAccounts() {
    const data = await json('/email/accounts');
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
      if (btn) btn.disabled = !hasAccount;
    }
    for (const sel of ['[data-email-folder]', '[data-email-q]', '[data-email-category]', '[data-email-unread]']) {
      const el = bodyEl.querySelector(sel);
      if (el) el.disabled = !hasAccount;
    }
    const connectBtn = bodyEl.querySelector('[data-email="connect"]');
    const composeBtn = bodyEl.querySelector('[data-email="compose"]');
    if (connectBtn && composeBtn) {
      connectBtn.className = `${hasAccount ? 'btn-secondary' : 'btn-primary'} btn-sm`;
      composeBtn.className = `${hasAccount ? 'btn-primary' : 'btn-secondary'} btn-sm`;
    }
    $('[data-email-account]').innerHTML = state.accounts.length
      ? state.accounts.map((a) => `<option value="${a.id}"
          ${a.id === state.accountId ? 'selected' : ''}>${
          escapeHtml(a.label || a.email_address)}</option>`).join('')
      : '<option value="">No account connected</option>';
  }

  async function loadFolders() {
    const qs = state.accountId
      ? `?account_id=${encodeURIComponent(state.accountId)}` : '';
    const data = await json(`/email/folders${qs}`);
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
    if (!append) state.checked.clear();
    const params = new URLSearchParams({ limit: '50', offset: String(offset) });
    if (state.accountId) params.set('account_id', state.accountId);
    if (state.folder) params.set('folder', state.folder);
    if (state.q) params.set('q', state.q);
    if (state.category) params.set('category', state.category);
    if (state.unreadOnly) params.set('unread', 'true');
    const data = await json(`/email/messages?${params}`);
    if (seq !== messageSeq) return;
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
        : 'No messages. Press Sync to fetch the latest mail.'}</p>`;
      countEl.textContent = '';
      moreBtn.hidden = true;
      return;
    }
    list.innerHTML = state.messages.map((m) => `
      <div class="email-row-wrap">
        <input type="checkbox" data-email-check="${m.id}"
          ${state.checked.has(m.id) ? 'checked' : ''}
          aria-label="Select message: ${escapeHtml(m.subject || '(no subject)')}">
        <button type="button" class="email-row${m.seen ? '' : ' email-unread'}"
          data-email-open="${m.id}">
          <span class="email-row-top">
            <strong>${escapeHtml(m.sender_name || m.sender || '(unknown)')}</strong>
            <span class="settings-hint">${escapeHtml(fmtDate(m.date_at))}</span>
          </span>
          <span class="email-row-subject">${escapeHtml(m.subject || '(no subject)')}</span>
          <span class="email-row-snippet">${escapeHtml(m.triage?.summary || m.snippet || '')}</span>
          ${m.triage?.category ? `<span class="email-badge email-badge-${escapeHtml(m.triage.priority || 'normal')}">${
            escapeHtml(m.triage.category.replace('_', ' '))} · ${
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
        escapeHtml(m.triage.category.replace('_', ' '))} · ${
        escapeHtml(m.triage.priority || '')} (${escapeHtml(m.triage.source || '')})</span>
        ${escapeHtml(m.triage.summary || '')}</p>` : ''}
      <pre class="email-body">${escapeHtml(m.body_text || '(no body text)')}</pre>
      ${m.body_truncated ? '<p class="settings-hint">Body truncated for local storage.</p>' : ''}
      ${(m.attachments || []).length ? `<div class="email-attachments">
        <strong>Attachments</strong>
        ${m.attachments.map((a) => a.stored
          ? `<button type="button" class="btn-secondary btn-sm"
              data-email-att="${a.id}">${escapeHtml(a.filename)}
              (${Math.ceil(a.size / 1024)} KB)</button>`
          : `<span class="settings-hint">${escapeHtml(a.filename)}
              (${Math.ceil(a.size / 1024)} KB, too large to store)</span>`).join(' ')}
      </div>` : ''}
      <div class="email-nav">
        <button type="button" class="btn-primary btn-sm" data-email="reply">Reply draft</button>
        <button type="button" class="btn-secondary btn-sm" data-email="ai-reply">AI reply draft</button>
        <button type="button" class="btn-secondary btn-sm" data-email="ai-triage">AI triage</button>
        <button type="button" class="btn-secondary btn-sm" data-email="toggle-seen">${m.seen ? 'Mark unread' : 'Mark read'}</button>
      </div>
      <p class="settings-hint" data-email-reader-status></p>`;
    reader.querySelectorAll('[data-email-att]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        if (btn.disabled) return;
        btn.disabled = true;
        try {
          const res = await apiFetch(
            `/email/messages/${encodeURIComponent(m.id)}/attachments/${encodeURIComponent(btn.dataset.emailAtt)}`);
          const blob = await res.blob();
          const url = URL.createObjectURL(blob);
          const a = document.createElement('a');
          a.href = url;
          a.download = btn.textContent.trim().split(' (')[0];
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
    reader.querySelector('[data-email="reply"]').addEventListener('click',
      (event) => replyDraft(false, event.currentTarget));
    reader.querySelector('[data-email="ai-reply"]').addEventListener('click',
      (event) => replyDraft(true, event.currentTarget));
    reader.querySelector('[data-email="ai-triage"]').addEventListener('click',
      async (event) => {
        const btn = event.currentTarget;
        if (btn.disabled) return;
        btn.disabled = true;
        try {
          const out = await post(
            `/email/messages/${encodeURIComponent(m.id)}/triage`,
            { use_model: true });
          showToast({ type: 'success',
            title: `Triaged: ${out.triage.category} (${out.triage.source})` });
          if (out.triage.note) {
            reader.querySelector('[data-email-reader-status]').textContent =
              out.triage.note;
          }
          await loadMessages();
          await openMessage(m.id);
        } catch (err) {
          showToast({ type: 'error', title: 'Could not triage that message',
            message: err?.message || String(err) });
          btn.disabled = false;
        }
      });
    reader.querySelector('[data-email="toggle-seen"]').addEventListener('click',
      async (event) => {
        const btn = event.currentTarget;
        if (btn.disabled) return;
        btn.disabled = true;
        try {
          await post(`/email/messages/${encodeURIComponent(m.id)}/flags`,
            { seen: !m.seen });
          await loadMessages();
          await openMessage(m.id);
        } catch (err) {
          showToast({ type: 'error', title: 'Could not update that message',
            message: err?.message || String(err) });
          btn.disabled = false;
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

  async function replyDraft(useModel, btn) {
    const m = state.selected;
    if (!m || btn.disabled) return;
    btn.disabled = true;
    try {
      const draft = await post(
        `/email/messages/${encodeURIComponent(m.id)}/reply-draft`,
        { use_model: useModel });
      showToast({ type: 'success', title: 'Reply draft created' });
      if (draft.note) {
        $('[data-email-reader-status]').textContent = draft.note;
      }
      await loadDrafts();
      openEditor(draft);
    } catch (err) {
      showToast({ type: 'error', title: 'Could not create the reply draft',
        message: err?.message || String(err) });
    } finally {
      btn.disabled = false;
    }
  }

  async function loadDrafts() {
    // P14-CAPABILITY: search drafts by subject, text, or recipient.
    const q = ($('[data-draft-search]')?.value || '').trim();
    const wrap = $('[data-email-drafts]');
    let data;
    try {
      const params = new URLSearchParams({ limit: String(state.draftLimit) });
      if (q) params.set('q', q);
      data = await json(`/email/drafts?${params}`);
    } catch {
      if (wrap) {
        wrap.innerHTML = `<p class="settings-hint" role="alert">Drafts could not be loaded just now.
          <button type="button" class="btn-secondary btn-sm" data-draft-retry>Try again</button></p>`;
        wrap.querySelector('[data-draft-retry]')?.addEventListener('click', () => loadDrafts());
      }
      return;
    }
    state.drafts = data.drafts || [];
    wrap.innerHTML = state.drafts.length ? state.drafts.map((d) => `
      <div class="email-draft-row">
        <span><strong>${escapeHtml(d.subject || '(no subject)')}</strong>
          <span class="settings-hint">to ${escapeHtml((d.to || []).join(', ') || '—')}
          · ${escapeHtml(d.status)} · ${escapeHtml(d.source)}</span></span>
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
        : 'No drafts yet. Compose or reply to create one.'}</p>`;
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
          state.draftLimit += 50; loadDrafts();
        });
        wrap.appendChild(more);
      }
    }
    syncRovingTabStops(wrap, '[data-draft-action]');
    wrap.querySelectorAll('[data-draft-edit]').forEach((btn) => {
      btn.addEventListener('click', () => openEditor(
        state.drafts.find((d) => d.id === btn.dataset.draftEdit)));
    });
    wrap.querySelectorAll('[data-draft-send]').forEach((btn) => {
      btn.addEventListener('click', () => sendDraft(
        state.drafts.find((d) => d.id === btn.dataset.draftSend), btn));
    });
    wrap.querySelectorAll('[data-draft-duplicate]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        // P13-CAPABILITY: copy to reuse — the copy is a fresh draft,
        // never sent; open it so it can be edited right away.
        btn.disabled = true;
        try {
          const copy = await post(
            `/email/drafts/${encodeURIComponent(btn.dataset.draftDuplicate)}/duplicate`, {});
          showToast({ type: 'success', title: 'Draft copied',
            message: 'The copy is a new draft. Nothing was sent.' });
          await loadDrafts();
          openEditor(copy);
        } catch (err) {
          showToast({ type: 'error', title: err?.message || String(err) });
          btn.disabled = false;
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
          message: `“${subject}” will be permanently deleted. Nothing is sent.`,
          confirmLabel: 'Delete',
        });
        if (!ok) { btn.disabled = false; return; }
        try {
          await apiFetch(`/email/drafts/${encodeURIComponent(btn.dataset.draftDelete)}`,
            { method: 'DELETE' });
          await loadDrafts();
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
    state.sendingDrafts.add(draft.id);
    if (btn) btn.disabled = true;
    try {
    const ok = await showConfirmDialog({
      title: 'Send this email?',
      message: `“${draft.subject || '(no subject)'}” will be sent to `
        + `${(draft.to || []).join(', ')} now. This cannot be undone.`,
      confirmLabel: 'Send now',
    });
    if (!ok) return;
    try {
      await post(`/email/drafts/${encodeURIComponent(draft.id)}/send`,
        { confirm: true });
      showToast({ type: 'success', title: 'Email sent' });
    } catch (err) {
      showToast({ type: 'error', title: err?.message || String(err) });
    }
    await loadDrafts();
    } finally {
      state.sendingDrafts.delete(draft.id);
      if (btn && btn.isConnected) btn.disabled = false;
    }
  }

  function openEditor(draft) {
    state.editingDraft = draft || null;
    const editor = $('[data-email-editor]');
    editor.innerHTML = `
      <form data-email-draft-form class="email-editor">
        <h4>${draft ? 'Edit draft' : 'Compose'}</h4>
        <label>From account
          <select name="account_id">
            ${state.accounts.map((a) => `<option value="${a.id}"
              ${(draft?.account_id || state.accountId) === a.id ? 'selected' : ''}>${
              escapeHtml(a.email_address)}${a.smtp_configured ? '' : ' (no SMTP)'}</option>`).join('')}
          </select></label>
        <label>To <input name="to" required
          value="${escapeHtml((draft?.to || []).join(', '))}"
          placeholder="name@example.com, …"></label>
        <label>Cc <input name="cc"
          value="${escapeHtml((draft?.cc || []).join(', '))}"></label>
        <label>Subject <input name="subject"
          value="${escapeHtml(draft?.subject || '')}"></label>
        <label>Body <textarea name="body" rows="10">${
          escapeHtml(draft?.body || '')}</textarea></label>
        <label>Attachments (max 3 MB total)
          <input type="file" name="files" multiple></label>
        <div class="email-nav">
          <button type="submit" class="btn-primary btn-sm">Save draft</button>
          <button type="button" class="btn-secondary btn-sm" data-email="cancel-editor">Cancel</button>
        </div>
        <p class="settings-hint" data-email-editor-status></p>
      </form>`;
    editor.querySelector('[data-email="cancel-editor"]')
      .addEventListener('click', () => { editor.innerHTML = ''; });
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
        try {
        const form = new FormData(event.target);
        const files = [...event.target.querySelector('[name="files"]').files];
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
        };
        try {
          if (state.editingDraft) {
            await json(`/email/drafts/${encodeURIComponent(state.editingDraft.id)}`, {
              method: 'PUT',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify(payload),
            });
          } else {
            await post('/email/drafts', payload);
          }
          showToast({ type: 'success', title: 'Draft saved' });
          editor.innerHTML = '';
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
  }

  function openConnect() {
    const wrap = $('[data-email-connect]');
    wrap.innerHTML = `
      <form data-email-connect-form class="email-panel email-editor">
        <h4>Connect an email account</h4>
        <p class="settings-hint">${escapeHtml(state.guidance)}</p>
        <label>Email address <input name="email_address" type="email" required
          placeholder="you@example.com"></label>
        <label>App password <input name="password" type="password" required
          autocomplete="off" placeholder="App password (stored encrypted)"></label>
        <label>IMAP host <input name="imap_host" required
          placeholder="imap.example.com"></label>
        <div class="email-nav">
          <label>IMAP port <select name="imap_port">
            <option value="993" selected>993</option>
            <option value="143">143</option></select></label>
          <label>IMAP security <select name="imap_security">
            <option value="ssl" selected>SSL/TLS</option>
            <option value="starttls">STARTTLS</option></select></label>
        </div>
        <label>SMTP host (for sending; optional)
          <input name="smtp_host" placeholder="smtp.example.com"></label>
        <div class="email-nav">
          <label>SMTP port <select name="smtp_port">
            <option value="587" selected>587</option>
            <option value="465">465</option>
            <option value="2525">2525</option>
            <option value="25">25</option></select></label>
          <label>SMTP security <select name="smtp_security">
            <option value="starttls" selected>STARTTLS</option>
            <option value="ssl">SSL/TLS</option></select></label>
        </div>
        <label>Label (optional) <input name="label" placeholder="Personal"></label>
        <div class="email-nav">
          <button type="submit" class="btn-primary btn-sm">Connect</button>
          <button type="button" class="btn-secondary btn-sm" data-email="cancel-connect">Cancel</button>
        </div>
        <p class="settings-hint" data-email-connect-status></p>
      </form>`;
    wrap.querySelector('[data-email="cancel-connect"]')
      .addEventListener('click', () => { wrap.innerHTML = ''; });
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
        status.textContent = 'Connecting…';
        try {
          const acct = await post('/email/accounts', {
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
          state.accountId = acct.id;
          const test = await post(
            `/email/accounts/${encodeURIComponent(acct.id)}/test`, {});
          status.textContent = `Connected. Folders: ${(test.folders || []).join(', ')}`;
          showToast({ type: 'success', title: 'Email account connected' });
          wrap.innerHTML = '';
          await refresh();
        } catch (err) {
          status.textContent = err?.message || String(err);
        } finally {
          release();
        }
      });
  }

  async function refresh() {
    await loadAccounts();
    await loadFolders();
    await loadMessages();
    await loadDrafts();
  }

  $('[data-email-account]').addEventListener('change', async (e) => {
    state.accountId = e.target.value;
    state.folder = 'INBOX';
    await loadFolders();
    await loadMessages();
  });
  $('[data-email-folder]').addEventListener('change', async (e) => {
    state.folder = e.target.value;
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
  bodyEl.querySelector('[data-email="sync"]')
    .addEventListener('click', async (event) => {
      const btn = event.currentTarget;
      if (!state.accountId) {
        showToast({ type: 'error', title: 'Connect an account first' });
        return;
      }
      if (btn.disabled) return;
      btn.disabled = true;
      try {
        const out = await post(
          `/email/accounts/${encodeURIComponent(state.accountId)}/sync`,
          { limit: 100 });
        showToast({ type: 'success',
          title: `Synced ${out.fetched} messages (${out.created} new)` });
        await loadFolders();
        await loadMessages();
      } catch (err) {
        showToast({ type: 'error', title: err?.message || String(err) });
      } finally {
        btn.disabled = false;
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
      btn.disabled = true;
      try {
        const out = await post(
          `/email/accounts/${encodeURIComponent(state.accountId)}/search`,
          { query, folder: state.folder, limit: 100 });
        showToast({ type: 'success',
          title: `Server found ${out.matched} message(s), ${out.created} newly saved` });
        state.q = '';
        $('[data-email-q]').value = '';
        await loadFolders();
        await loadMessages();
      } catch (err) {
        showToast({ type: 'error', title: err?.message || String(err) });
      } finally {
        btn.disabled = false;
      }
    });
  bodyEl.querySelector('[data-email="triage-all"]')
    .addEventListener('click', async (event) => {
      const btn = event.currentTarget;
      if (btn.disabled) return;
      btn.disabled = true;
      try {
        const out = await post('/email/triage',
          { account_id: state.accountId || null, all: true });
        showToast({ type: 'success', title: `Triaged ${out.triaged} messages` });
        await loadMessages();
      } catch (err) {
        showToast({ type: 'error', title: 'Triage failed',
          message: err?.message || String(err) });
      } finally {
        btn.disabled = false;
      }
    });

  try {
    await refresh();
  } catch (err) {
    const list = $('[data-email-list]');
    list.innerHTML = `<p class="settings-hint" role="alert">Could not load your mail: ${escapeHtml(err?.message || String(err))}</p>
      <button type="button" class="btn-secondary btn-sm" data-email-retry>Try again</button>`;
    list.querySelector('[data-email-retry]').addEventListener('click',
      () => renderEmailPage(bodyEl));
  }
}
