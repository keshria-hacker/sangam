// Watched folders — Phase 3 P3-38 (#13 open-webui/open-webui, ADAPT P1).
//
// Knowledge Base incremental sync: mirror a local folder into
// Knowledge. A sync re-ingests only files whose content hash changed,
// deletes files removed from the folder, and leaves unchanged files
// alone. Sync is manual ("Sync now") plus once at creation — there is
// no background watcher in this batch. Folders must live inside the
// workspace root; repos, buckets and wikis are out of scope.
import { apiDelete, apiGet, apiPatch, apiPost } from '../../shared/http.js';
import { escapeHtml } from '../../shared/utils.js';

async function asJson(value) {
  if (value && typeof value.json === 'function') return value.json();
  return value;
}

function statusLine(source) {
  if (!source.last_synced_at) return 'Never synced yet.';
  const parts = [
    `Last sync ${source.last_synced_at}`,
    `added ${source.last_added}`,
    `changed ${source.last_changed}`,
    `removed ${source.last_removed}`,
    `unchanged ${source.last_unchanged}`,
    `skipped ${source.last_skipped}`,
  ];
  if (source.last_error) parts.push(`error: ${source.last_error}`);
  return parts.join(' · ');
}

function sourceCard(source) {
  return `<article class="kn-learning" data-wf-id="${escapeHtml(source.id)}">
    <h4>${escapeHtml(source.name || source.path)}</h4>
    <p class="settings-hint">${escapeHtml(source.path)}</p>
    <p class="settings-hint" data-wf-card-status>${escapeHtml(statusLine(source))}</p>
    <p class="settings-hint">Files mirrored: ${source.files_count ?? 0} · ${source.enabled ? 'Enabled' : 'Disabled'}</p>
    <button type="button" class="btn-secondary btn-sm" data-wf-sync="${escapeHtml(source.id)}" ${source.enabled ? '' : 'disabled'}>Sync now</button>
    <button type="button" class="btn-secondary btn-sm" data-wf-toggle="${escapeHtml(source.id)}">${source.enabled ? 'Disable' : 'Enable'}</button>
    <button type="button" class="btn-secondary btn-sm" data-wf-delete="${escapeHtml(source.id)}">Delete</button>
  </article>`;
}

export async function renderWatchedFoldersWorkspace(body) {
  body.innerHTML = `
    <section class="library">
      <h2>Watched folders</h2>
      <p class="settings-hint">Mirror a folder inside the workspace into Knowledge.
      A sync ingests only added or changed files, removes files deleted from the
      folder, and leaves unchanged files alone. Sync runs when you ask for it —
      there is no background watcher. Repositories, buckets and wikis are not
      watched in this version.</p>
      <form data-wf-form class="field-stack">
        <label>Folder path (inside the workspace)
          <input class="provider-key-input" name="path" data-wf-path maxlength="1024" required
            placeholder="e.g. notes/research"></label>
        <label>Name (optional)
          <input class="provider-key-input" name="name" data-wf-name maxlength="200"
            placeholder="Research notes"></label>
        <button type="submit" class="btn-secondary">Watch folder</button>
      </form>
      <p role="status" data-wf-status></p>
      <div data-wf-list><p class="settings-hint">Loading watched folders…</p></div>
    </section>`;

  const listEl = body.querySelector('[data-wf-list]');
  const statusEl = body.querySelector('[data-wf-status]');
  const formEl = body.querySelector('[data-wf-form]');

  async function refresh() {
    try {
      const { sources } = await asJson(await apiGet('/knowledge/watched-folders'));
      listEl.innerHTML = sources.length
        ? sources.map(sourceCard).join('')
        : '<p class="settings-hint">No watched folders yet. Add one above.</p>';
    } catch (err) {
      listEl.innerHTML = `<p class="team-error" role="alert">Could not load watched folders: ${escapeHtml(err?.message || String(err))}</p>`;
    }
  }

  // Knowledge tab re-runs this on revisit so the status rows never go
  // stale (see show() in knowledge.js).
  body._refresh = refresh;

  listEl.addEventListener('click', async (event) => {
    const syncBtn = event.target.closest('[data-wf-sync]');
    const toggleBtn = event.target.closest('[data-wf-toggle]');
    const deleteBtn = event.target.closest('[data-wf-delete]');
    if (syncBtn) {
      const id = syncBtn.dataset.wfSync;
      statusEl.textContent = 'Syncing…';
      try {
        const { source, sync } = await asJson(await apiPost(`/knowledge/watched-folders/${id}/sync`, {}));
        statusEl.textContent = `Synced ${source.name}: added ${sync.added}, changed ${sync.changed}, removed ${sync.removed}, unchanged ${sync.unchanged}, skipped ${sync.skipped}.`;
      } catch (err) {
        statusEl.textContent = `Sync failed: ${err?.message || String(err)}`;
      }
      await refresh();
      return;
    }
    if (toggleBtn) {
      const id = toggleBtn.dataset.wfToggle;
      const card = listEl.querySelector(`[data-wf-id="${CSS.escape(id)}"]`);
      const enabling = card && card.textContent.includes('Disabled');
      try {
        await apiPatch(`/knowledge/watched-folders/${id}`, { enabled: enabling });
        statusEl.textContent = enabling ? 'Watched folder enabled.' : 'Watched folder disabled.';
      } catch (err) {
        statusEl.textContent = `Could not change watched folder: ${err?.message || String(err)}`;
      }
      await refresh();
      return;
    }
    if (deleteBtn) {
      const id = deleteBtn.dataset.wfDelete;
      statusEl.textContent = 'Deleting watched folder…';
      try {
        const { files_removed } = await asJson(await apiDelete(`/knowledge/watched-folders/${id}`));
        statusEl.textContent = `Watched folder deleted; ${files_removed} mirrored file(s) removed from Knowledge.`;
      } catch (err) {
        statusEl.textContent = `Could not delete watched folder: ${err?.message || String(err)}`;
      }
      await refresh();
    }
  });

  formEl.addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const path = String(form.get('path') || '').trim();
    const name = String(form.get('name') || '').trim();
    if (!path) return;
    statusEl.textContent = 'Watching folder and running the first sync…';
    try {
      const { source, sync } = await asJson(await apiPost('/knowledge/watched-folders', { path, name }));
      statusEl.textContent = `Watching ${source.name}: added ${sync.added}, changed ${sync.changed}, removed ${sync.removed}, unchanged ${sync.unchanged}, skipped ${sync.skipped}.`;
      formEl.reset();
    } catch (err) {
      statusEl.textContent = `Could not watch folder: ${err?.message || String(err)}`;
    }
    await refresh();
  });

  await refresh();
}
