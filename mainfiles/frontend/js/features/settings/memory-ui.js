/**
 * Memory settings UI — browse, search, and curate long-term memories.
 *
 * Phase 8 B2: container-scoped (the legacy modal's global IDs are gone).
 * P8-MEM-1: scope filter (personal / projects / waiting for review),
 * add-a-memory, pending approve/reject, verbatim source quote under
 * each memory, and a collapsed "More" area (summary, organisation
 * check, past-chat sweep). Plain language first; detail one click in.
 *
 * Talks to the memory API:
 *   GET    /api/memory?q=&scope=&status=&offset=   search / list (paged)
 *   POST   /api/memory                     save one yourself
 *   PUT    /api/memory/{id}                edit one in place (P13)
 *   POST   /api/memory/{id}/review         approve / reject pending
 *   DELETE /api/memory/{id}                forget one memory
 *   GET    /api/memory/stats|summary|audit counts / summary / audit
 *   POST   /api/memory/sweep               verbatim past-chat sweep
 *   POST   /api/memory/consolidate         decay + prune pass
 */

import { apiFetch, apiDelete, apiPost, apiPut } from '../../shared/http.js';
import { showToast } from '../../shared/toast.js';
import { escapeHtml, syncRovingTabStops } from '../../shared/utils.js';
import { showConfirmDialog } from '../../shared/confirm.js';

function markInvalid(field) {
  if (!field) return;
  field.setAttribute('aria-invalid', 'true');
  const clear = () => field.removeAttribute('aria-invalid');
  field.addEventListener('input', clear, { once: true });
  field.addEventListener('change', clear, { once: true });
  field.focus();
}

// RI-A: plain words, matching Knowledge and the Edit form below —
// the row chip and counts used to say episodic/semantic/procedural.
const KIND_LABEL = { episodic: 'Event', semantic: 'Fact', procedural: 'How-to' };
const KIND_LABEL_PLURAL = { episodic: 'events', semantic: 'facts', procedural: 'how-tos' };
const SCOPE_LABEL = { personal: 'Personal', project: 'Project', chat: 'One chat' };
const FILTERS = [
  { id: 'all', label: 'All' },
  { id: 'personal', label: 'Personal' },
  { id: 'project', label: 'Projects' },
  { id: 'pending', label: 'Waiting for review' },
];

/** Render the memory browser into `host`. Safe to call once per host. */
export function renderMemorySection(host) {
  if (!host || host.dataset.memWired) return;
  host.dataset.memWired = '1';
  host.innerHTML = `
    <div class="memory-stats" data-mem-stats></div>
    <div class="memory-controls" role="group" aria-label="Which memories to show">
      ${FILTERS.map((f) => `<button class="btn-secondary btn-sm" type="button" data-mem-filter="${f.id}" aria-pressed="${f.id === 'all'}">${f.label}</button>`).join('')}
    </div>
    <div class="memory-controls">
      <input type="search" enterkeyhint="search" class="provider-key-input flex-1" data-mem-search placeholder="Search memories…" aria-label="Search memories">
      <button class="btn-secondary btn-sm" type="button" data-mem-tidy>Tidy up</button>
    </div>
    <div class="memory-controls">
      <input class="provider-key-input flex-1" data-mem-add placeholder="Remember this…" aria-label="Remember this">
      <button class="btn-secondary btn-sm" type="button" data-mem-add-btn aria-label="Save this memory">Save</button>
    </div>
    <div class="memory-list" data-mem-list></div>
    <div class="memory-controls" data-mem-pager hidden>
      <button class="btn-secondary btn-sm" type="button" data-mem-more>Load more memories</button>
      <span class="settings-hint" data-mem-showing role="status"></span>
    </div>
    <details class="memory-more">
      <summary>More: summary, check, and past chats</summary>
      <div class="memory-controls">
        <button class="btn-secondary btn-sm" type="button" data-mem-summary>What Sangam remembers</button>
        <button class="btn-secondary btn-sm" type="button" data-mem-audit>Check organisation</button>
        <button class="btn-secondary btn-sm" type="button" data-mem-sweep>Look through past chats</button>
      </div>
      <div class="memory-empty" data-mem-more-out></div>
    </details>`;

  const stats = host.querySelector('[data-mem-stats]');
  const search = host.querySelector('[data-mem-search]');
  const list = host.querySelector('[data-mem-list]');
  const tidy = host.querySelector('[data-mem-tidy]');
  const addInput = host.querySelector('[data-mem-add]');
  const addBtn = host.querySelector('[data-mem-add-btn]');
  const moreOut = host.querySelector('[data-mem-more-out]');
  const pager = host.querySelector('[data-mem-pager]');
  const moreBtn = host.querySelector('[data-mem-more]');
  const showing = host.querySelector('[data-mem-showing]');
  let filter = 'all';
  // P16-LEFTOVERS: paging state — the list used to stop at the
  // first 30 with no way to older memories.
  let shownCount = 0;
  let totalCount = null;
  let hasMore = false;
  let searchTimer = null;
  let listRequest = 0;
  let statsRequest = 0;
  const deletionIds = new Set();
  const contentById = new Map();
  const memoryById = new Map();

  const updatePending = () => host.toggleAttribute(
    'data-workspace-pending-action', tidy.disabled || deletionIds.size > 0,
  );

  function rowHtml(m) {
    const quote = m.source_quote && m.source_quote !== m.content
      ? `<span class="memory-quote">You said: &ldquo;${escapeHtml(m.source_quote)}&rdquo;</span>` : '';
    const scope = `<span class="memory-kind">${escapeHtml(SCOPE_LABEL[m.scope] || 'Personal')}</span>`;
    const snippet = escapeHtml((m.content || '').slice(0, 60));
    const review = m.status === 'pending'
      ? `<button class="btn-secondary btn-sm" type="button" data-mem-approve data-mem-action aria-label="Use it: memory ${snippet}">Use it</button>
         <button class="btn-secondary btn-sm" type="button" data-mem-reject data-mem-action aria-label="Not this: do not use memory ${snippet}">Not this</button>` : '';
    return `
      <div class="memory-row" data-id="${escapeHtml(m.id)}">
        <span class="memory-kind ${escapeHtml(m.kind)}">${escapeHtml(KIND_LABEL[m.kind] || 'Memory')}</span>
        ${scope}
        <span class="memory-text">${escapeHtml(m.content)}${quote}</span>
        ${review}
        <button class="btn-secondary btn-sm" type="button" data-mem-edit data-mem-action aria-label="Edit memory: ${snippet}">Edit</button>
        <button class="memory-del" type="button" data-mem-action title="Forget memory: ${snippet}" aria-label="Forget memory: ${snippet}"${deletionIds.has(m.id) ? ' disabled' : ''}>&times;</button>
      </div>`;
  }

  function renderPager() {
    pager.hidden = !(hasMore || totalCount !== null);
    moreBtn.hidden = !hasMore;
    showing.textContent = totalCount !== null
      ? `Showing ${shownCount} of ${totalCount}`
      : (shownCount ? `Showing ${shownCount}` : '');
  }

  async function renderList(query, append = false) {
    if (!host.isConnected) return;
    const request = ++listRequest;
    const isCurrent = () => host.isConnected && listRequest === request;
    if (!append) {
      shownCount = 0;
      totalCount = null;
      hasMore = false;
      renderPager();
      list.innerHTML = '<div class="memory-empty" role="status">Loading memories&hellip;</div>';
    }
    moreBtn.disabled = true;
    try {
      const params = new URLSearchParams({
        limit: '30', offset: String(append ? shownCount : 0),
      });
      if (query) params.set('q', query);
      if (filter === 'pending') params.set('status', 'pending');
      else if (filter !== 'all') params.set('scope', filter);
      const resp = await apiFetch(`/memory?${params.toString()}`);
      const memories = await resp.json();
      if (!isCurrent()) return;
      const total = resp.headers.get('x-sangam-total');
      totalCount = total === null ? null : Number(total);
      hasMore = resp.headers.get('x-sangam-has-more') === 'true';
      if (!memories.length && !append) {
        shownCount = 0;
        renderPager();
        list.innerHTML = `<div class="memory-empty">${filter === 'pending'
          ? 'Nothing waiting. New memories will appear here when review-before-use is on.'
          : query ? 'No memories match.'
            : 'Nothing remembered yet. Sangam will remember facts, preferences, and corrections automatically.'}</div>`;
        return;
      }
      if (!append) {
        contentById.clear();
        memoryById.clear();
      }
      memories.forEach((m) => {
        contentById.set(m.id, m.content);
        memoryById.set(m.id, m);
      });
      const html = memories.map(rowHtml).join('');
      if (append) list.insertAdjacentHTML('beforeend', html);
      else list.innerHTML = html;
      shownCount += memories.length;
      renderPager();
      syncRovingTabStops(list, '[data-mem-action]');
    } catch {
      if (!isCurrent()) return;
      if (append) {
        showing.textContent = 'Could not load more memories.';
      } else {
        list.innerHTML = `<div class="memory-empty" role="status">Could not load memories.
          <button type="button" class="btn-secondary btn-sm" data-mem-retry>Retry memory search</button></div>`;
      }
    } finally {
      if (isCurrent()) moreBtn.disabled = false;
    }
  }

  moreBtn.addEventListener('click', () => {
    renderList(search.value.trim(), true);
  });

  async function refreshStats() {
    if (!host.isConnected) return;
    const request = ++statsRequest;
    const isCurrent = () => host.isConnected && statsRequest === request;
    try {
      const data = await (await apiFetch('/memory/stats')).json();
      if (!isCurrent()) return;
      const byKind = data.by_kind || {};
      const pending = (data.by_status || {}).pending || 0;
      const total = data.total || 0;
      stats.innerHTML =
        `<span class="memory-stat"><strong>${total}</strong> ${total === 1 ? 'memory' : 'memories'}</span>` +
        Object.entries(KIND_LABEL_PLURAL).map(([kind, label]) =>
          `<span class="memory-stat"><strong>${byKind[kind] || 0}</strong> ${label}</span>`
        ).join('') +
        (pending ? `<span class="memory-stat"><strong>${pending}</strong> waiting for review</span>` : '');
    } catch {
      if (isCurrent()) stats.innerHTML = '<span class="memory-stat">unavailable</span>';
    }
  }

  function refresh() {
    clearTimeout(searchTimer);
    refreshStats();
    renderList(search.value.trim());
  }

  host.querySelectorAll('[data-mem-filter]').forEach((btn) => {
    btn.addEventListener('click', () => {
      filter = btn.dataset.memFilter;
      host.querySelectorAll('[data-mem-filter]').forEach((b) =>
        b.setAttribute('aria-pressed', String(b === btn)));
      renderList(search.value.trim());
    });
  });

  async function saveManual() {
    if (addBtn.disabled) return;
    const content = addInput.value.trim();
    if (!content) {
      showToast({ type: 'info', title: 'Write the memory first, then save it.' });
      markInvalid(addInput);
      return;
    }
    addBtn.disabled = true;
    try {
      const resp = await apiPost('/memory', { content, scope: 'personal' });
      if (!resp.ok) {
        const body = await resp.json().catch(() => ({}));
        const message = body?.detail?.message || 'Could not save that memory.';
        showToast({ type: 'error', title: 'Not saved', message });
        return;
      }
      addInput.value = '';
      showToast({ type: 'success', title: 'Remembered' });
      refresh();
    } catch {
      showToast({ type: 'error', title: 'Could not save that memory' });
    } finally {
      addBtn.disabled = false;
    }
  }
  addBtn.addEventListener('click', saveManual);
  addInput.addEventListener('keydown', (event) => {
    if (event.key === 'Enter') saveManual();
  });

  list.addEventListener('click', async (event) => {
    if (event.target.closest('[data-mem-retry]')) {
      search.focus();
      renderList(search.value.trim());
      return;
    }
    const row = event.target.closest('.memory-row');
    const id = row?.dataset.id;
    if (!id) return;
    // P13-CAPABILITY: edit a memory in place — fixing a wrong fact
    // should not mean forget + re-teach (which loses its history).
    if (event.target.closest('[data-mem-edit]')) {
      const text = row.querySelector('.memory-text');
      if (!text || row.querySelector('[data-mem-edit-box]')) return;
      const box = document.createElement('span');
      box.className = 'memory-text';
      // P14-CAPABILITY: kind and scope are editable too, in plain
      // words. P15-CAPABILITY: "One chat" is always offered — moving
      // a memory into a chosen visible chat from Settings (the
      // backend already accepted chat_id and 404s invisible chats).
      // The chat picker searches chats server-side so an older chat
      // is findable, not only the recent page.
      const current = memoryById.get(id) || {};
      const kindOptions = [['semantic', 'Fact'], ['episodic', 'Event'],
        ['procedural', 'How-to']]
        .map(([v, label]) => `<option value="${v}"${current.kind === v ? ' selected' : ''}>${label}</option>`).join('');
      const scopeOptions = [['personal', 'Everywhere (personal)'],
        ['project', 'One project'], ['chat', 'One chat']]
        .map(([v, label]) => `<option value="${v}"${(current.scope || 'personal') === v ? ' selected' : ''}>${label}</option>`).join('');
      box.innerHTML = `<textarea class="provider-key-input" rows="2" data-mem-edit-box
          aria-label="Edit memory"></textarea>
        <label>Kind <select class="provider-key-input" data-mem-edit-kind
          aria-label="Memory kind">${kindOptions}</select></label>
        <label>Used in <select class="provider-key-input" data-mem-edit-scope
          aria-label="Memory scope">${scopeOptions}</select></label>
        <label data-mem-edit-project-wrap hidden>Project
          <select class="provider-key-input" data-mem-edit-project
            aria-label="Memory project"></select></label>
        <span data-mem-edit-chat-wrap hidden>
          <label>Chat <select class="provider-key-input" data-mem-edit-chat
            aria-label="Memory chat"></select></label>
          <input type="search" class="provider-key-input" data-mem-edit-chat-search
            placeholder="Search chats…" aria-label="Search chats" maxlength="200">
          <span class="settings-hint" data-mem-edit-chat-status role="status"></span>
        </span>
        <button class="btn-primary btn-sm" type="button" data-mem-edit-save aria-label="Save memory changes">Save</button>
        <button class="btn-secondary btn-sm" type="button" data-mem-edit-cancel>Cancel</button>`;
      const area = box.querySelector('[data-mem-edit-box]');
      area.value = contentById.get(id) || '';
      const kindSel = box.querySelector('[data-mem-edit-kind]');
      const scopeSel = box.querySelector('[data-mem-edit-scope]');
      const projectWrap = box.querySelector('[data-mem-edit-project-wrap]');
      const projectSel = box.querySelector('[data-mem-edit-project]');
      const chatWrap = box.querySelector('[data-mem-edit-chat-wrap]');
      const chatSel = box.querySelector('[data-mem-edit-chat]');
      const chatSearch = box.querySelector('[data-mem-edit-chat-search]');
      const chatStatus = box.querySelector('[data-mem-edit-chat-status]');
      let chatRequest = 0;
      let chatTimer = null;
      const loadChats = async () => {
        const request = ++chatRequest;
        const needle = chatSearch.value.trim();
        const previous = chatSel.value || current.chat_id || '';
        try {
          const path = needle
            ? `/chats?q=${encodeURIComponent(needle)}` : '/chats';
          const data = await (await apiFetch(path)).json();
          if (request !== chatRequest || !box.isConnected) return;
          const chats = Array.isArray(data) ? data : (data.chats || []);
          // Never silently point the memory at the first listed
          // chat: no choice yet shows a placeholder, and a chosen /
          // current chat missing from this page stays selected.
          const head = previous && !chats.some((c) => c.id === previous)
            ? `<option value="${escapeHtml(previous)}" selected>Current chat (search to change)</option>`
            : (previous ? '' : '<option value="" selected>Pick a chat…</option>');
          chatSel.innerHTML = head + (chats.map((c) =>
            `<option value="${escapeHtml(c.id)}"${previous === c.id ? ' selected' : ''}>${escapeHtml(c.title || 'Untitled chat')}</option>`).join('')
            || '<option value="">No chats found</option>');
          chatSel.value = previous;
          chatStatus.textContent = chats.length
            ? 'Only this chat will use the memory.'
            : (needle ? 'No chats match that search.'
              : 'No chats yet — start a chat first.');
        } catch {
          if (request !== chatRequest || !box.isConnected) return;
          chatSel.innerHTML = '<option value="">Could not load chats</option>';
          chatStatus.textContent = 'Could not load chats.';
        }
      };
      chatSearch.addEventListener('input', () => {
        clearTimeout(chatTimer);
        chatTimer = setTimeout(() => { void loadChats(); }, 250);
      });
      const syncScope = async () => {
        projectWrap.hidden = scopeSel.value !== 'project';
        chatWrap.hidden = scopeSel.value !== 'chat';
        if (!chatWrap.hidden && !chatSel.options.length) await loadChats();
        if (projectWrap.hidden || projectSel.options.length) return;
        try {
          const data = await (await apiFetch('/projects')).json();
          projectSel.innerHTML = (data.projects || []).map((pr) =>
            `<option value="${escapeHtml(pr.id)}"${current.project_id === pr.id ? ' selected' : ''}>${escapeHtml(pr.name)}</option>`).join('')
            || '<option value="">No projects yet</option>';
        } catch {
          projectSel.innerHTML = '<option value="">Could not load projects</option>';
        }
      };
      scopeSel.addEventListener('change', () => { void syncScope(); });
      text.replaceWith(box);
      void syncScope();
      area.focus();
      box.querySelector('[data-mem-edit-cancel]').addEventListener('click', () => {
        // Restore the row in place — a refetch would collapse any
        // Load-more pages the person had opened.
        box.replaceWith(text);
      });
      box.querySelector('[data-mem-edit-save]').addEventListener('click', async (ev) => {
        const content = area.value.trim();
        if (!content) {
          showToast({ type: 'error', title: 'Memory text must not be empty',
            message: 'Use Forget (×) to remove it instead.' });
          markInvalid(area);
          return;
        }
        if (scopeSel.value === 'project' && !projectSel.value) {
          showToast({ type: 'error', title: 'Pick a project first' });
          markInvalid(projectSel);
          return;
        }
        if (scopeSel.value === 'chat' && !chatSel.value) {
          showToast({ type: 'error', title: 'Pick a chat first' });
          markInvalid(chatSel);
          return;
        }
        ev.target.disabled = true;
        try {
          await apiPut(`/memory/${encodeURIComponent(id)}`, {
            content, kind: kindSel.value, scope: scopeSel.value,
            ...(scopeSel.value === 'project'
              ? { project_id: projectSel.value } : {}),
            ...(scopeSel.value === 'chat'
              ? { chat_id: chatSel.value } : {}),
          });
          showToast({ type: 'success', title: 'Memory updated' });
          refresh();
        } catch (err) {
          showToast({ type: 'error', title: 'Not saved',
            message: err?.message || 'Could not update that memory.' });
          ev.target.disabled = false;
        }
      });
      return;
    }
    const reviewBtn = event.target.closest('[data-mem-approve], [data-mem-reject]');
    if (reviewBtn) {
      reviewBtn.disabled = true;
      try {
        await apiPost(`/memory/${encodeURIComponent(id)}/review`, {
          decision: reviewBtn.hasAttribute('data-mem-approve') ? 'approve' : 'reject',
        });
        showToast({ type: 'success', title: 'Done' });
        refresh();
      } catch {
        showToast({ type: 'error', title: 'Could not update that memory' });
        reviewBtn.disabled = false;
      }
      return;
    }
    const button = event.target.closest('.memory-del');
    if (!button || deletionIds.has(id)) return;
    const ok = await showConfirmDialog({
      title: 'Forget this memory?',
      // RI-A: the delete is journaled server-side; the old
      // permanent-forget wording was untrue and the Undo handle
      // was thrown away.
      message: 'Sangam will forget it. You can undo straight after.',
      confirmLabel: 'Forget',
    });
    if (!ok) return;
    deletionIds.add(id);
    button.disabled = true;
    updatePending();
    try {
      const deleted = await (await apiDelete(
        `/memory/${encodeURIComponent(id)}`)).json().catch(() => ({}));
      showToast({ type: 'success', title: 'Memory forgotten',
        message: deleted.undo_entry_id ? 'Undo brings it back.' : '',
        ...(deleted.undo_entry_id ? { action: {
          label: 'Undo', run: async () => {
            await apiPost(`/undo/${encodeURIComponent(deleted.undo_entry_id)}`, {});
            showToast({ type: 'success', title: 'Memory restored' });
            refresh();
          } } } : {}) });
      refresh();
    } catch {
      showToast({ type: 'error', title: 'Could not delete memory' });
    } finally {
      deletionIds.delete(id);
      const current = list.querySelector(`.memory-row[data-id="${CSS.escape(id)}"] .memory-del`);
      if (current) current.disabled = false;
      updatePending();
    }
  });

  search.addEventListener('input', () => {
    clearTimeout(searchTimer);
    ++listRequest;
    searchTimer = setTimeout(() => renderList(search.value.trim()), 250);
  });
  tidy.addEventListener('click', async () => {
    if (tidy.disabled) return;
    tidy.disabled = true;
    updatePending();
    try {
      const result = await (await apiPost('/memory/consolidate', {})).json();
      showToast({ type: 'success', title: 'Memory tidied',
        message: `${result.pruned || 0} old ${result.pruned === 1 ? 'memory' : 'memories'} removed, `
          + `${result.decayed || 0} faded a little.` });
      refresh();
    } catch {
      showToast({ type: 'error', title: 'Could not tidy memories' });
    } finally {
      tidy.disabled = false;
      updatePending();
    }
  });

  host.querySelector('[data-mem-summary]').addEventListener('click', async () => {
    try {
      const data = await (await apiFetch('/memory/summary')).json();
      const scopes = Object.entries(data.by_scope || {})
        .map(([k, v]) => `${SCOPE_LABEL[k] || k}: ${v}`).join(' · ');
      moreOut.textContent = `${data.total} memories (${data.quote_backed} with your exact words). ${scopes}`;
    } catch {
      moreOut.textContent = 'Could not load the summary.';
    }
  });
  host.querySelector('[data-mem-audit]').addEventListener('click', async () => {
    try {
      const data = await (await apiFetch('/memory/audit')).json();
      moreOut.textContent = data.score === null
        ? data.note
        : `Organisation score ${Math.round(data.score * 100)}% — ${data.formula}. `
          + `${data.pending} waiting for review, ${data.expired_or_future} expired or not yet active.`;
    } catch {
      moreOut.textContent = 'Could not run the check.';
    }
  });
  host.querySelector('[data-mem-sweep]').addEventListener('click', async (event) => {
    const btn = event.currentTarget;
    btn.disabled = true;
    try {
      const dry = await (await apiPost('/memory/sweep', { dry_run: true })).json();
      if (!dry.candidates) {
        moreOut.textContent = `Looked through ${dry.scanned_messages} of your messages — nothing new worth remembering.`;
        return;
      }
      moreOut.textContent = `Found ${dry.candidates} things worth remembering in past chats. Saving…`;
      const done = await (await apiPost('/memory/sweep', { dry_run: false })).json();
      moreOut.textContent = `Saved ${done.saved} memories from past chats, with your exact words.`;
      refresh();
    } catch {
      moreOut.textContent = 'Could not look through past chats.';
    } finally {
      btn.disabled = false;
    }
  });

  refresh();
}

// Back-compat shims (no-ops now that the modal is gone).
