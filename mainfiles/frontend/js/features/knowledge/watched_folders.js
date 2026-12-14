// Watched folders — Phase 3 P3-38 (#13 open-webui/open-webui, ADAPT P1).
//
// Knowledge Base incremental sync: mirror a local folder into
// Knowledge. A sync re-ingests only files whose content hash changed,
// deletes files removed from the folder, and leaves unchanged files
// alone. P3-76: git-repo and markdown-wiki kinds on the same diff,
// per-source opt-in auto-poll interval, and stale-marking (Check
// hashes without ingesting; stale sources offer Re-sync). Bucket
// sources are refused by the backend honestly (no live bucket source
// configured). Folders must live inside the workspace root.
import { apiDelete, apiGet, apiPatch, apiPost } from '../../shared/http.js';
import { escapeHtml, syncRovingTabStops } from '../../shared/utils.js';
import { showConfirmDialog } from '../../shared/confirm.js';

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
    <p class="settings-hint">Files mirrored: ${source.files_count ?? 0} · ${source.enabled ? 'Enabled' : 'Disabled'} · kind: ${escapeHtml(source.kind || 'folder')}${source.source_ref ? ` · ${escapeHtml(source.source_ref)}` : ''}${source.remote_path ? ` · folder: ${escapeHtml(source.remote_path)}` : ''}${source.has_token ? ' · token saved' : ''} · auto-poll: ${source.poll_interval_minutes ? `every ${source.poll_interval_minutes} min` : 'off'}</p>
    ${source.stale ? `<p class="settings-hint" data-wf-stale role="status">Stale: ${source.stale_count} file(s) added, changed or vanished since the last sync. Re-sync to update Knowledge.</p>` : ''}
    <button type="button" class="btn-secondary btn-sm" data-wf-sync="${escapeHtml(source.id)}" data-wf-action aria-label="${source.stale ? 'Re-sync' : 'Sync'} ${escapeHtml(source.name || source.path)}" ${source.enabled ? '' : 'disabled'}>${source.stale ? 'Re-sync' : 'Sync now'}</button>
    <button type="button" class="btn-secondary btn-sm" data-wf-check="${escapeHtml(source.id)}" data-wf-action aria-label="Check ${escapeHtml(source.name || source.path)} for changes">Check for changes</button>
    <button type="button" class="btn-secondary btn-sm" data-wf-toggle="${escapeHtml(source.id)}" data-wf-action aria-label="${source.enabled ? 'Disable' : 'Enable'} watched folder ${escapeHtml(source.name || source.path)}">${source.enabled ? 'Disable' : 'Enable'}</button>
    <button type="button" class="btn-secondary btn-sm" data-wf-delete="${escapeHtml(source.id)}" data-wf-action aria-label="Delete watched folder ${escapeHtml(source.name || source.path)}">Delete</button>
  </article>`;
}

export async function renderWatchedFoldersWorkspace(body) {
  body.innerHTML = `
    <section class="library">
      <p class="settings-hint">Mirror a folder, a local git repository, or a
      markdown wiki inside the workspace — or a web page, an RSS/Atom feed,
      or a GitHub repository — into Knowledge.
      A watched page is re-fetched on sync and re-ingested only when its
      text changed. A sync ingests only
      added or changed files, removes files deleted from the source, and leaves
      unchanged files alone. Set an auto-poll interval to sync in the
      background, or use Check for changes to mark a source stale without
      syncing. Bucket sources are not available — no live bucket source is
      configured.</p>
      <form data-wf-form class="field-stack">
        <label><span data-wf-path-label>Folder path (inside the workspace)</span>
          <input class="provider-key-input" name="path" data-wf-path maxlength="1024" required
            placeholder="e.g. notes/research"></label>
        <label>Name (optional)
          <input class="provider-key-input" name="name" data-wf-name maxlength="200"
            placeholder="Research notes"></label>
        <label>Source kind
          <select class="provider-key-input" name="kind" data-wf-kind>
            <option value="folder">Folder</option>
            <option value="git">Local git repository</option>
            <option value="wiki">Markdown wiki</option>
            <option value="web">Web page</option>
            <option value="feed">RSS / Atom feed</option>
            <option value="github">GitHub repository</option>
          </select></label>
        <div data-wf-github hidden>
          <label>Branch (empty = default branch)
            <input class="provider-key-input" name="branch" maxlength="200"
              placeholder="main"></label>
          <label>Folder in repo (optional)
            <input class="provider-key-input" name="remote_path" maxlength="512"
              placeholder="docs"></label>
          <label>GitHub token (optional, for private repos; stored encrypted, never shown again)
            <input class="provider-key-input" name="token" type="password"
              autocomplete="off" placeholder="Fine-grained token, read-only"></label>
        </div>
        <label>Auto-poll every (minutes, 0 = off)
          <input class="provider-key-input" name="poll_interval_minutes" data-wf-poll
            type="number" min="0" max="1440" step="5" value="0"></label>
        <button type="submit" class="btn-secondary">Watch source</button>
      </form>
      <p role="status" data-wf-status></p>
      <div data-wf-list><p class="settings-hint" role="status">Loading watched folders…</p></div>
    </section>`;

  const listEl = body.querySelector('[data-wf-list]');
  const statusEl = body.querySelector('[data-wf-status]');
  const formEl = body.querySelector('[data-wf-form]');
  const kindEl = body.querySelector('[data-wf-kind]');
  const pathEl = body.querySelector('[data-wf-path]');
  const pathLabel = body.querySelector('[data-wf-path-label]');
  const githubEl = body.querySelector('[data-wf-github]');
  kindEl?.addEventListener('change', () => {
    const labels = {
      web: ['Web page address', 'https://example.com/page'],
      feed: ['Feed address', 'https://example.com/feed.xml'],
      github: ['GitHub repository (owner/name)', 'e.g. octocat/hello-world'],
    };
    const [label, placeholder] = labels[kindEl.value]
      || ['Folder path (inside the workspace)', 'e.g. notes/research'];
    if (pathLabel) pathLabel.textContent = label;
    if (pathEl) pathEl.placeholder = placeholder;
    if (githubEl) githubEl.hidden = kindEl.value !== 'github';
  });

  async function refresh() {
    try {
      const { sources } = await asJson(await apiGet('/knowledge/watched-folders'));
      listEl.innerHTML = sources.length
        ? sources.map(sourceCard).join('')
        : '<p class="settings-hint">No watched folders yet. Add one above.</p>';
      syncRovingTabStops(listEl, '[data-wf-action]');
    } catch (err) {
      listEl.innerHTML = `<p class="team-error" role="alert">Watched folders could not be loaded just now.
        <button type="button" class="btn-secondary btn-sm" data-wf-retry>Try again</button></p>`;
      listEl.querySelector('[data-wf-retry]')?.addEventListener('click', () => refresh());
    }
  }

  // Knowledge tab re-runs this on revisit so the status rows never go
  // stale (see show() in knowledge.js).
  body._refresh = refresh;

  listEl.addEventListener('click', async (event) => {
    const syncBtn = event.target.closest('[data-wf-sync]');
    const checkBtn = event.target.closest('[data-wf-check]');
    const toggleBtn = event.target.closest('[data-wf-toggle]');
    const deleteBtn = event.target.closest('[data-wf-delete]');
    if (checkBtn) {
      const id = checkBtn.dataset.wfCheck;
      statusEl.textContent = 'Checking for changes…';
      try {
        const { stale_check } = await asJson(await apiPost(`/knowledge/watched-folders/${id}/check`, {}));
        statusEl.textContent = stale_check.stale
          ? `Stale: ${stale_check.added} added, ${stale_check.changed} changed, ${stale_check.vanished} vanished. Re-sync to update.`
          : 'Up to date — no changes since the last sync.';
      } catch (err) {
        statusEl.textContent = `Check failed: ${err?.message || String(err)}`;
      }
      await refresh();
      return;
    }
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
      const name = deleteBtn.getAttribute('aria-label').replace('Delete watched folder ', '');
      const ok = await showConfirmDialog({
        title: 'Delete watched folder?',
        message: `“${name}” stops being watched and its mirrored files are removed from Knowledge. The original folder on disk is not touched.`,
        confirmLabel: 'Delete',
      });
      if (!ok) return;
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
    const kind = String(form.get('kind') || 'folder');
    const poll = Number(form.get('poll_interval_minutes') || 0);
    if (!path) return;
    statusEl.textContent = 'Watching folder and running the first sync…';
    try {
      const payload = { path, name, kind, poll_interval_minutes: poll };
      if (kind === 'github') {
        payload.branch = String(form.get('branch') || '').trim();
        payload.remote_path = String(form.get('remote_path') || '').trim();
        const token = String(form.get('token') || '').trim();
        if (token) payload.token = token;
      }
      const { source, sync } = await asJson(await apiPost('/knowledge/watched-folders', payload));
      statusEl.textContent = `Watching ${source.name}: added ${sync.added}, changed ${sync.changed}, removed ${sync.removed}, unchanged ${sync.unchanged}, skipped ${sync.skipped}.`;
      formEl.reset();
    } catch (err) {
      statusEl.textContent = `Could not watch folder: ${err?.message || String(err)}`;
    }
    await refresh();
  });

  await refresh();
}
