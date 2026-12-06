/**
 * Memory settings UI — browse, search, and curate long-term memories.
 *
 * Phase 8 B2: container-scoped (the legacy modal's global IDs are gone).
 * Renders into a host element passed by the caller.
 *
 * Talks to the memory++ API:
 *   GET    /api/memory?q=&limit=      search / list
 *   DELETE /api/memory/{id}           forget one memory
 *   GET    /api/memory/stats          counts by kind
 *   POST   /api/memory/consolidate    decay + prune pass
 */

import { apiFetch, apiDelete, apiPost } from '../../shared/http.js';
import { showToast } from '../../shared/toast.js';
import { escapeHtml } from '../../shared/utils.js';
console.log('[Module] memory-ui.js loaded');

const KIND_LABEL = { episodic: 'episodic', semantic: 'semantic', procedural: 'procedural' };

/** Render the memory browser into `host`. Safe to call once per host. */
export function renderMemorySection(host) {
  if (!host || host.dataset.memWired) return;
  host.dataset.memWired = '1';
  host.innerHTML = `
    <div class="memory-stats" data-mem-stats></div>
    <div class="memory-controls" style="display:flex;gap:var(--space-4);margin:var(--space-4) 0">
      <input class="provider-key-input" data-mem-search placeholder="Search memories…" aria-label="Search memories" style="flex:1">
      <button class="btn-secondary btn-sm" type="button" data-mem-tidy>Tidy up</button>
    </div>
    <div class="memory-list" data-mem-list></div>`;

  const stats = host.querySelector('[data-mem-stats]');
  const search = host.querySelector('[data-mem-search]');
  const list = host.querySelector('[data-mem-list]');
  const tidy = host.querySelector('[data-mem-tidy]');
  let searchTimer = null;
  let listRequest = 0;
  let statsRequest = 0;
  const deletionIds = new Set();

  const updatePending = () => host.toggleAttribute(
    'data-workspace-pending-action', tidy.disabled || deletionIds.size > 0,
  );

  async function renderList(query) {
    if (!host.isConnected) return;
    const request = ++listRequest;
    const isCurrent = () => host.isConnected && listRequest === request;
    list.innerHTML = '<div class="memory-empty">Loading&hellip;</div>';
    try {
      const params = new URLSearchParams({ limit: '30' });
      if (query) params.set('q', query);
      const memories = await (await apiFetch(`/memory?${params.toString()}`)).json();
      if (!isCurrent()) return;
      if (!memories.length) {
        list.innerHTML = `<div class="memory-empty">${query ? 'No memories match.' : 'Nothing remembered yet. Sangam will remember facts, preferences, and corrections automatically.'}</div>`;
        return;
      }
      list.innerHTML = memories.map((m) => `
        <div class="memory-row" data-id="${escapeHtml(m.id)}">
          <span class="memory-kind ${escapeHtml(m.kind)}">${escapeHtml(m.kind)}</span>
          <span class="memory-text">${escapeHtml(m.content)}</span>
          <button class="memory-del" type="button" title="Forget this memory" aria-label="Forget this memory"${deletionIds.has(m.id) ? ' disabled' : ''}>&times;</button>
        </div>`).join('');
    } catch {
      if (!isCurrent()) return;
      list.innerHTML = `<div class="memory-empty" role="status">Could not load memories.
        <button type="button" class="btn-secondary btn-sm" data-mem-retry>Retry memory search</button></div>`;
    }
  }

  async function refreshStats() {
    if (!host.isConnected) return;
    const request = ++statsRequest;
    const isCurrent = () => host.isConnected && statsRequest === request;
    try {
      const data = await (await apiFetch('/memory/stats')).json();
      if (!isCurrent()) return;
      const byKind = data.by_kind || {};
      stats.innerHTML =
        `<span class="memory-stat"><strong>${data.total || 0}</strong>memories</span>` +
        Object.entries(KIND_LABEL).map(([kind]) =>
          `<span class="memory-stat"><strong>${byKind[kind] || 0}</strong>${kind}</span>`
        ).join('');
    } catch {
      if (isCurrent()) stats.innerHTML = '<span class="memory-stat">unavailable</span>';
    }
  }

  function refresh() {
    clearTimeout(searchTimer);
    refreshStats();
    renderList(search.value.trim());
  }

  list.addEventListener('click', async (event) => {
    if (event.target.closest('[data-mem-retry]')) {
      search.focus();
      renderList(search.value.trim());
      return;
    }
    const button = event.target.closest('.memory-del');
    const id = button?.closest('.memory-row')?.dataset.id;
    if (!id || deletionIds.has(id)) return;
    deletionIds.add(id);
    button.disabled = true;
    updatePending();
    try {
      await apiDelete(`/memory/${encodeURIComponent(id)}`);
      showToast({ type: 'success', title: 'Memory forgotten' });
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
        message: `${result.pruned || 0} pruned, ${result.decayed || 0} decayed.` });
      refresh();
    } catch {
      showToast({ type: 'error', title: 'Could not tidy memories' });
    } finally {
      tidy.disabled = false;
      updatePending();
    }
  });

  refresh();
}

// Back-compat shims (no-ops now that the modal is gone).
export function initMemorySettings() {}
export async function refreshMemorySection() {}
