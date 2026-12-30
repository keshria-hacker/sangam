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
import { addPasswordShowHide } from '../../shared/password_toggle.js';
import { escapeHtml, syncRovingTabStops, plural } from '../../shared/utils.js';
import { showConfirmDialog } from '../../shared/confirm.js';

// P30-UI23: validation marks and focuses the blamed field.
function markInvalid(field) {
  if (!field) return;
  field.setAttribute('aria-invalid', 'true');
  const clear = () => field.removeAttribute('aria-invalid');
  field.addEventListener('input', clear, { once: true });
  field.addEventListener('change', clear, { once: true });
  field.focus();
}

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
    <p class="settings-hint">${source.files_count ?? 0} files copied in · ${source.enabled ? 'On' : 'Off'} · ${escapeHtml(source.kind || 'folder')}${source.source_ref ? ` · ${escapeHtml(source.source_ref)}` : ''}${source.remote_path ? ` · folder: ${escapeHtml(source.remote_path)}` : ''}${source.has_token ? ' · access key saved' : ''} · checks for changes: ${source.poll_interval_minutes ? `every ${source.poll_interval_minutes} minutes` : 'only when you ask'}</p>
    ${source.stale ? `<p class="settings-hint" data-wf-stale role="status">Out of date: ${plural(source.stale_count, 'file')} ${source.stale_count === 1 ? 'was' : 'were'} added, changed or removed since the last copy. Re-sync to update Knowledge.</p>` : ''}
    <button type="button" class="btn-secondary btn-sm" data-wf-sync="${escapeHtml(source.id)}" data-wf-action aria-label="${source.stale ? 'Re-sync' : 'Sync now'}: ${escapeHtml(source.name || source.path)}" ${source.enabled ? '' : 'disabled'}>${source.stale ? 'Re-sync' : 'Sync now'}</button>
    <button type="button" class="btn-secondary btn-sm" data-wf-check="${escapeHtml(source.id)}" data-wf-action aria-label="Check for changes: ${escapeHtml(source.name || source.path)}">Check for changes</button>
    <button type="button" class="btn-secondary btn-sm" data-wf-toggle="${escapeHtml(source.id)}" data-wf-enabled="${source.enabled ? '1' : '0'}" data-wf-action aria-label="${source.enabled ? 'Disable' : 'Enable'} watched folder ${escapeHtml(source.name || source.path)}">${source.enabled ? 'Disable' : 'Enable'}</button>
    <button type="button" class="btn-secondary btn-sm" data-wf-delete="${escapeHtml(source.id)}" data-wf-action aria-label="Delete watched folder ${escapeHtml(source.name || source.path)}">Delete</button>
  </article>`;
}

export async function renderWatchedFoldersWorkspace(body) {
  body.innerHTML = `
    <section class="library">
      <p class="settings-hint">Mirror a folder, a local git repository, or a
      markdown wiki inside the workspace — or a web page, an RSS/Atom feed,
      or a GitHub repository — into Knowledge.
      A watched page is read again when you sync, and saved again only when
      its words changed. A sync reads only
      added or changed files, removes files deleted from the source, and leaves
      unchanged files alone. Set how often Sangam should check by itself in the
      background, or use Check for changes to mark a source as out of date
      without syncing. Cloud bucket sources are not available — none is
      connected.</p>
      <form data-wf-form class="field-stack" novalidate>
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
  addPasswordShowHide(body.querySelector('[name="token"]'), 'token');
  const syncKindFields = () => {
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
  };
  kindEl?.addEventListener('change', syncKindFields);

  let refreshSeq = 0;
  let busy = false;
  const setBusy = (on) => {
    busy = on;
    // Every write control disables together, so nothing looks
    // live while its click would be ignored.
    body.querySelectorAll('[data-wf-action], [data-wf-form] [type="submit"]')
      .forEach((b) => { b.disabled = on || (b.hasAttribute('data-wf-sync') && b.closest('[data-wf-id]')?.querySelector('[data-wf-enabled="0"]')); });
  };
  async function refresh(restoreFocus = null) {
    const seq = ++refreshSeq;
    try {
      const { sources } = await asJson(await apiGet('/knowledge/watched-folders'));
      if (seq !== refreshSeq) return;
      listEl.innerHTML = sources.length
        ? sources.map(sourceCard).join('')
        : '<p class="settings-hint">No watched folders yet. Add one above.</p>';
      syncRovingTabStops(listEl, '[data-wf-action]');
    } catch (err) {
      if (seq !== refreshSeq) return;
      listEl.innerHTML = `<p class="team-error" role="alert">Watched folders could not be loaded just now. This does not mean none are watched.
        <button type="button" class="btn-secondary btn-sm" data-wf-retry>Try again</button></p>`;
      listEl.querySelector('[data-wf-retry]')?.addEventListener('click', () => refresh('[data-wf-retry]'));
    }
    if (busy) setBusy(true);
    // Re-rendering the list dropped keyboard focus to <body>.
    if (restoreFocus && document.activeElement === document.body) {
      listEl.querySelector(restoreFocus)?.focus();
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
    const clicked = checkBtn || syncBtn || toggleBtn || deleteBtn;
    if (!clicked || busy) return;
    setBusy(true);
    const focusSel = `[data-wf-id="${CSS.escape(clicked.dataset.wfCheck || clicked.dataset.wfSync || clicked.dataset.wfToggle || clicked.dataset.wfDelete)}"] [data-wf-action]`;
    try {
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
      await refresh(focusSel);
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
      await refresh(focusSel);
      return;
    }
    if (toggleBtn) {
      const id = toggleBtn.dataset.wfToggle;
      // State comes from the data attribute, never rendered text:
      // a folder named "Disabled notes" used to read as disabled.
      const enabling = toggleBtn.dataset.wfEnabled !== '1';
      try {
        await apiPatch(`/knowledge/watched-folders/${id}`, { enabled: enabling });
        statusEl.textContent = enabling ? 'Watched folder enabled.' : 'Watched folder disabled.';
      } catch (err) {
        statusEl.textContent = `Could not change watched folder: ${err?.message || String(err)}`;
      }
      await refresh(focusSel);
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
        statusEl.textContent = `Watched folder deleted; ${plural(files_removed, 'mirrored file')} removed from Knowledge.`;
      } catch (err) {
        statusEl.textContent = `Could not delete watched folder: ${err?.message || String(err)}`;
      }
      await refresh('[data-wf-action]');
    }
    } finally {
      setBusy(false);
    }
  });

  formEl.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (busy) return;
    const form = new FormData(event.currentTarget);
    const path = String(form.get('path') || '').trim();
    const name = String(form.get('name') || '').trim();
    const kind = String(form.get('kind') || 'folder');
    const poll = Number(form.get('poll_interval_minutes') || 0);
    if (!path) {
      statusEl.textContent = 'Type the folder path or address first.';
      markInvalid(pathEl);
      return;
    }
    const pollEl = body.querySelector('[data-wf-poll]');
    if (!Number.isInteger(poll) || (poll !== 0 && (poll < 5 || poll > 1440))) {
      statusEl.textContent = 'Auto-poll must be 0 for off, or 5 to 1440 minutes.';
      markInvalid(pollEl);
      return;
    }
    setBusy(true);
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
      syncKindFields();
    } catch (err) {
      statusEl.textContent = `Could not watch folder: ${err?.message || String(err)}`;
    } finally {
      setBusy(false);
    }
    await refresh();
  });

  await refresh();
}
