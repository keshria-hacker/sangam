import { apiDelete, apiFetch, apiPatch, apiPost, apiPostForm, apiPut, getApiBaseUrl } from '../../shared/http.js';
import { originalFileDownload } from '../../shared/downloads.js';
import { getSetting, getSettingsAccount } from '../../shared/settings_store.js';
import { formatBytes, setWorkspaceDraftStatus } from '../../shared/utils.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { showToast } from '../../shared/toast.js';
import { SEARCH_MIN_LENGTH, SEARCH_MIN_LENGTH_PROMPT, searchNoResults } from '../../shared/search.js';

let nextFilesWorkspace = 0;

export async function renderFilesWorkspace(body) {
  const account = getSettingsAccount();
  const accountSignal = account?.signal;
  // P23-RAG-EXTRACT: a paused search-index refresh survives closing
  // the tab. The storage key rides the settings cache key, which is
  // already scoped to this server + account, so another account on
  // this browser never inherits the cursor (resuming from it would
  // silently skip their earlier files).
  const reindexKey = account?.cacheKey
    ? `sangam:reindex-resume:${account.cacheKey}` : null;
  const destinationHintId = `files-destination-${++nextFilesWorkspace}`;
  body.innerHTML = `
    <section class="library files-workspace">
      <div class="artifact-pages">
        <label>File scope
          <select class="provider-key-input" data-file-scope><option value="">All uploads</option></select>
        </label>
        <label>Kind
          <select class="provider-key-input" data-file-kind>
            <option value="">All kinds</option>
            <option value="documents">Documents</option>
            <option value="images">Images</option>
            <option value="code">Code</option>
            <option value="data">Data (CSV, Excel, JSON)</option>
          </select>
        </label>
        <label>Sort by
          <select class="provider-key-input" data-file-sort>
            <option value="newest">Newest first</option>
            <option value="oldest">Oldest first</option>
            <option value="name">Name (A to Z)</option>
            <option value="name_desc">Name (Z to A)</option>
            <option value="largest">Largest first</option>
            <option value="smallest">Smallest first</option>
          </select>
        </label>
        <button class="btn-secondary" type="button" data-project-refresh>Refresh files</button>
      </div>
      <p class="settings-hint" aria-live="polite" data-project-status></p>
      <form class="artifact-pages" data-file-search>
        <label>Search files <input class="provider-key-input" type="search" maxlength="150" placeholder="Search files…" aria-label="Search files"></label>
        <button class="btn-secondary" type="submit" aria-label="Search files now">Search</button>
      </form>
      <p class="settings-hint">Searches filenames and file text.</p>
      <details>
        <summary>Upload files</summary>
        <form class="artifact-pages" data-file-upload>
          <label>Choose files <input type="file" required multiple
            accept=".pdf,.docx,.txt,.csv,.xlsx,.pptx,.odt,.ods,.odp,.json,.html,.xml,.py,.java,.js,.c,.cpp,.cs,.go,.rs,.php,.sql,.r,.md,.png,.jpg,.jpeg,.gif,.webp"></label>
          <label>Upload destination
            <select class="provider-key-input" data-upload-project aria-describedby="${destinationHintId}">
              <option value="">No project</option>
            </select>
          </label>
          <button class="btn-secondary" type="submit" disabled title="Choose files first" aria-label="Upload the chosen files">Upload</button>
        </form>
        <p id="${destinationHintId}" class="settings-hint" data-upload-destination aria-live="polite"></p>
        <p aria-live="polite" data-upload-status></p>
      </details>
      <details data-search-index>
        <summary>How files are prepared for search</summary>
        <p class="settings-hint">Sangam splits your files into small pieces so search and chat can find the right part. Refreshing prepares them again with your current settings; a file that fails keeps its old pieces.</p>
        <p aria-live="polite" data-index-summary>Open to check how your files are prepared.</p>
        <div class="artifact-pages">
          <button class="btn-secondary" type="button" data-index-refresh-needed disabled title="Checking your files first…">Refresh files that need it</button>
          <button class="btn-secondary" type="button" data-index-refresh-all disabled title="Checking your files first…">Refresh all files</button>
          <button class="btn-secondary" type="button" data-index-stop hidden aria-label="Stop adding files to search">Stop</button>
          <button class="btn-secondary" type="button" data-index-resume hidden>Resume refreshing</button>
          <button class="btn-secondary" type="button" data-index-retry-failed hidden>Retry failed files</button>
        </div>
        <progress data-index-progress hidden aria-label="Preparing files for search again"></progress>
        <p aria-live="polite" data-index-status></p>
      </details>
      <p role="status" data-file-status></p>
      <p aria-live="polite" data-file-action-status></p>
      <button class="btn-secondary" type="button" data-file-retry hidden>Retry loading files</button>
      <ul aria-label="Uploaded files"></ul>
      <nav class="artifact-pages" aria-label="File pages" hidden>
        <button class="btn-secondary" type="button" data-previous disabled title="You are on the first page">Previous files</button>
        <button class="btn-secondary" type="button" data-next disabled title="No more files after this page">Next files</button>
      </nav>
    </section>`;
  const section = body.querySelector('section');
  const form = body.querySelector('[data-file-search]');
  const input = form.querySelector('input');
  const scope = body.querySelector('[data-file-scope]');
  const kind = body.querySelector('[data-file-kind]');
  const sort = body.querySelector('[data-file-sort]');
  const projectStatus = body.querySelector('[data-project-status]');
  const fileRefresh = body.querySelector('[data-project-refresh]');
  const upload = body.querySelector('[data-file-upload]');
  const fileInput = upload.querySelector('input');
  const uploadProject = upload.querySelector('select');
  const uploadButton = upload.querySelector('button');
  const uploadStatus = body.querySelector('[data-upload-status]');
  const destination = body.querySelector('[data-upload-destination]');
  const list = body.querySelector('ul');
  const status = body.querySelector('[data-file-status]');
  const actionStatus = body.querySelector('[data-file-action-status]');
  const fileRetry = body.querySelector('[data-file-retry]');
  const previous = body.querySelector('[data-previous]');
  const next = body.querySelector('[data-next]');
  // P45-UI38: opening sort is the user's setting; the select on
  // the screen still changes it for that visit.
  if (['newest', 'oldest', 'name', 'name_desc', 'largest', 'smallest']
    .includes(getSetting('filesDefaultSort'))) {
    sort.value = getSetting('filesDefaultSort');
  }
  const projectNames = new Map();
  const linkDrafts = new Map();
  const pendingLinks = new Set();
  const pendingDeletions = new Set();
  const linkControls = new Map();
  let uploadTarget = null;
  let uploading = false;
  let reindexRunning = false;
  let activeQuery = '';
  let confirmedPage = 0;
  let requestedPage = 0;
  let hasNextPage = false;
  const pageStarts = [null];
  let load;
  // P45-SEAM2: keyboard focus stranded by a load — the file id of
  // the row that held focus when the list went inert, or that the
  // pager held it when browse() disabled it. Kept across a
  // superseded load (focus is already on <body> by then, so the
  // newer load cannot re-capture it) and consumed when a load
  // settles; see showFiles.
  let strandedRowFocusId = null;
  let strandedPagerFocus = false;

  function syncWorkspace() {
    setWorkspaceDraftStatus(section, Boolean(fileInput.files.length || linkDrafts.size));
    section.toggleAttribute('data-workspace-pending-action', uploading || reindexRunning || pendingLinks.size > 0 || pendingDeletions.size > 0);
    fileInput.disabled = uploading;
    uploadProject.disabled = uploading;
    const targetId = uploadTarget?.id ?? scope.value;
    const missing = targetId !== '' && !projectNames.has(targetId);
    uploadButton.disabled = uploading || missing || !fileInput.files.length;
    uploadButton.title = uploading ? 'Uploading is already running'
      : missing ? 'Choose an upload destination first'
      : !fileInput.files.length ? 'Choose files first' : '';
    uploadProject.value = targetId;
    if (missing) uploadProject.setAttribute('aria-invalid', 'true');
    else uploadProject.removeAttribute('aria-invalid');
    destination.textContent = missing ? 'The selected project is unavailable. Choose an upload destination.' : '';
  }

  function fillProjectOptions(select, placeholder) {
    const selected = select.value;
    select.replaceChildren(new Option(placeholder, ''), ...Array.from(projectNames,
      ([id, name]) => new Option(name, id)));
    select.value = projectNames.has(selected) ? selected : '';
  }

  function refreshUploadOptions() {
    fillProjectOptions(uploadProject, 'No project');
    if (uploadTarget?.id && !projectNames.has(uploadTarget.id)) {
      const unavailable = new Option(`${uploadTarget.name} (unavailable)`, uploadTarget.id);
      unavailable.disabled = true;
      uploadProject.append(unavailable);
    }
  }

  async function loadProjects() {
    if (fileRefresh.getAttribute('aria-disabled') === 'true') return;
    fileRefresh.setAttribute('aria-disabled', 'true');
    fileRefresh.title = 'Loading projects…';
    projectStatus.textContent = 'Loading projects…';
    try {
      const { projects } = await (await apiFetch('/projects')).json();
      if (!section.isConnected) return;
      // P45-UI38: a malformed answer must not wipe the project
      // options already shown; it reads as a load failure instead.
      if (!Array.isArray(projects)) throw new Error('The project list came back unreadable.');
      const selected = scope.value;
      projectNames.clear();
      for (const project of projects) {
        if (project && project.id != null) {
          projectNames.set(String(project.id), String(project.name || '(unnamed project)'));
        }
      }
      fillProjectOptions(scope, 'All uploads');
      refreshUploadOptions();
      for (const [fileId, projectId] of linkDrafts) {
        if (!projectNames.has(projectId)) linkDrafts.delete(fileId);
      }
      for (const sync of linkControls.values()) sync(true);
      projectStatus.textContent = '';
      fileRefresh.textContent = 'Refresh files';
      syncWorkspace();
      if (selected !== scope.value) {
        browse();
      }
    } catch (error) {
      projectStatus.textContent = `Could not load projects. ${error.message}`;
      fileRefresh.textContent = 'Refresh files';
    } finally {
      fileRefresh.removeAttribute('aria-disabled');
      fileRefresh.title = '';
    }
  }

  function fileRow(file, projectId) {
    const item = document.createElement('li');
    // P45-SEAM2: row identity, so focus stranded by a reload can
    // return to the same file's row in the fresh list.
    item.dataset.fileId = String(file.id);
    const details = document.createElement('details');
    const name = document.createElement('summary');
    // P45-UI38: malformed rows render plainly, never "undefined"/NaN.
    file.filename = String(file.filename || '(unnamed file)');
    name.title = file.filename;
    const nameText = document.createElement('span');
    nameText.className = 'file-row-name';
    nameText.textContent = file.filename;
    const sizeText = document.createElement('span');
    sizeText.className = 'file-row-size';
    sizeText.textContent = ` (${formatBytes(Number(file.size_bytes) || 0)})`;
    name.append(nameText, sizeText);
    // G2: a content search match shows the matched window under
    // the filename — filename alone never said why it was listed.
    if (file.match_snippet) {
      const snippet = document.createElement('span');
      snippet.className = 'file-row-snippet';
      snippet.textContent = file.match_snippet;
      name.append(snippet);
    }
    const deleteButton = document.createElement('button');
    deleteButton.className = 'btn-secondary';
    deleteButton.type = 'button';
    function labelDeletion() {
      const label = file.deletion_pending ? 'Retry deleting' : 'Delete';
      deleteButton.textContent = `${label} file`;
      deleteButton.setAttribute('aria-label', `${label} ${file.filename}`);
    }
    function syncDeletionButton() {
      if (pendingDeletions.has(file.id) || pendingLinks.has(file.id)) deleteButton.setAttribute('aria-disabled', 'true');
      else deleteButton.removeAttribute('aria-disabled');
    }
    labelDeletion();
    deleteButton.addEventListener('click', async () => {
      if (pendingDeletions.has(file.id) || pendingLinks.has(file.id) || accountSignal?.aborted) return;
      // G2: delete is journaled now (Undo brings the file back),
      // except files too large for the undo snapshot — those stay
      // permanent and the wording must say so honestly.
      const undoable = !file.deletion_pending
        && (Number(file.size_bytes) || 0) <= 1200000;
      const title = file.deletion_pending ? 'Continue deleting'
        : undoable ? 'Delete' : 'Permanently delete';
      const approvedDelete = await showConfirmDialog({
        title: `${title} “${file.filename}”?`,
        message: 'This removes the original file, its search index and its project and notebook links. Text already saved in chats stays in those chats.'
          + (undoable
            ? ' You can undo this straight after deleting, or from the undo list in Notifications. Undo restores the file, not its project or notebook links.'
            : file.deletion_pending ? ''
            : ' This file is too large for undo, so deleting it cannot be undone.'),
        confirmLabel: title,
      });
      if (!approvedDelete) return;
      const hadFocus = document.activeElement === deleteButton;
      pendingDeletions.add(file.id);
      linkControls.get(file.id)?.();
      syncWorkspace();
      actionStatus.textContent = 'Deleting the file…';
      try {
        const response = await apiDelete(`/files/${encodeURIComponent(file.id)}`);
        if (!section.isConnected || accountSignal?.aborted) return;
        if (hadFocus && (document.activeElement === deleteButton || document.activeElement === document.body)) input.focus();
        item.remove();
        linkDrafts.delete(file.id);
        actionStatus.textContent = `${file.filename} deleted.`;
        // G2: the old "… uploaded." line stayed beside "… deleted."
        uploadStatus.textContent = '';
        window.dispatchEvent(new CustomEvent('sangam:files-changed'));
        const undoEntryId = response?.headers?.get('X-Sangam-Undo-Entry');
        if (undoEntryId) {
          showToast({ type: 'success', message: `${file.filename} deleted.`,
            action: { label: 'Undo', run: async () => {
              try {
                await apiFetch(`/undo/${encodeURIComponent(undoEntryId)}`,
                  { method: 'POST', headers: { 'Content-Type': 'application/json' },
                    body: '{}' });
                showToast({ type: 'success', message: `${file.filename} is back.` });
                // RI-C: the "… deleted." line stayed beside the
                // restored file; say what is true now.
                actionStatus.textContent = `${file.filename} is back.`;
                window.dispatchEvent(new CustomEvent('sangam:files-changed'));
                void showFiles();
              } catch (err) {
                showToast({ type: 'error', title: 'Could not undo',
                  message: err.message });
              }
            } } });
        }
        void showFiles();
      } catch (error) {
        if (!section.isConnected || accountSignal?.aborted) return;
        actionStatus.textContent = error.message || 'Could not delete this file. Try again.';
        if (error.status === 503 && error.detail?.code === 'file_cleanup_pending' && item.isConnected) {
          const restoreFocus = hadFocus && (document.activeElement === deleteButton || document.activeElement === document.body);
          file.deletion_pending = true;
          linkDrafts.delete(file.id);
          showPendingDeletion();
          if (restoreFocus) deleteButton.focus();
        }
      } finally {
        pendingDeletions.delete(file.id);
        linkControls.get(file.id)?.();
        syncWorkspace();
      }
    });

    function showPendingDeletion() {
      labelDeletion();
      const explanatory = document.createElement('p');
      explanatory.textContent = 'Deletion is pending. Retry to finish removing this file.';
      details.replaceChildren(name, explanatory, deleteButton);
    }
    if (file.deletion_pending) {
      showPendingDeletion();
      syncDeletionButton();
      linkControls.set(file.id, syncDeletionButton);
      item.append(details);
      return item;
    }

    // OPT-7 (D-OPT7-1): rendered previews. PDFs render in the browser's
    // native viewer (iframe to the inline /view endpoint) and images as
    // <img>; every other type keeps the extracted-text <pre>.
    const isPdf = file.extension === 'pdf';
    const isImage = ['png', 'jpg', 'jpeg', 'gif', 'webp'].includes(file.extension);
    const viewUrl = `${getApiBaseUrl()}/files/${encodeURIComponent(file.id)}/view`;
    const preview = document.createElement('pre');
    preview.className = 'lib-skill-md';
    preview.tabIndex = 0;
    preview.setAttribute('role', 'region');
    preview.setAttribute('aria-label', 'File preview text');
    preview.hidden = true;
    const viewer = document.createElement('div');
    viewer.hidden = true;
    const previewStatus = document.createElement('p');
    previewStatus.setAttribute('aria-live', 'polite');
    const retry = document.createElement('button');
    retry.className = 'btn-secondary';
    retry.type = 'button';
    retry.textContent = 'Retry preview';
    retry.hidden = true;
    let downloadAdded = false;
    function addDownload(fileInfo) {
      if (downloadAdded || !fileInfo.original_download_available) return;
      downloadAdded = true;
      retry.after(originalFileDownload(fileInfo, { signal: accountSignal }));
    }
    async function loadPreview() {
      if (preview.dataset.loaded || viewer.dataset.loaded || preview.hasAttribute('aria-busy')) return;
      preview.setAttribute('aria-busy', 'true');
      previewStatus.textContent = isPdf ? 'Loading PDF…' : isImage ? 'Loading image…' : 'Loading extracted text…';
      retry.setAttribute('aria-disabled', 'true');
      try {
        const fileInfo = await (await apiFetch(`/files/${encodeURIComponent(file.id)}/preview`)).json();
        if (!details.isConnected || accountSignal?.aborted) return;
        if (isPdf) {
          const frame = document.createElement('iframe');
          frame.src = viewUrl;
          frame.title = `PDF preview of ${file.filename}`;
          frame.className = 'file-preview-frame';
          viewer.replaceChildren(frame);
          viewer.hidden = false;
          viewer.dataset.loaded = 'true';
        } else if (isImage) {
          const img = document.createElement('img');
          img.alt = file.filename;
          img.className = 'file-preview-image';
          await new Promise((resolve, reject) => {
            img.onload = resolve;
            img.onerror = () => reject(new Error('Could not load the image.'));
            img.src = viewUrl;
          });
          if (!details.isConnected || accountSignal?.aborted) return;
          viewer.replaceChildren(img);
          viewer.hidden = false;
          viewer.dataset.loaded = 'true';
        } else {
          preview.textContent = fileInfo.preview || 'No extracted text is available.';
          preview.hidden = false;
          if (fileInfo.preview) {
            preview.tabIndex = 0;
            preview.setAttribute('aria-label', 'Extracted text');
          }
          preview.dataset.loaded = 'true';
        }
        addDownload(fileInfo);
        previewStatus.textContent = '';
        if (document.activeElement === retry) name.focus();
        retry.hidden = true;
      } catch (error) {
        previewStatus.textContent = `Could not open preview. ${error.message}`;
        retry.hidden = false;
      } finally {
        preview.removeAttribute('aria-busy');
        retry.removeAttribute('aria-disabled');
      }
    }
    details.addEventListener('toggle', () => { if (details.open) loadPreview(); });
    retry.addEventListener('click', loadPreview);

    const link = document.createElement('form');
    link.className = 'artifact-pages';
    const project = document.createElement('select');
    project.className = 'provider-key-input';
    project.setAttribute('aria-label', 'Project for this file');
    const submit = document.createElement('button');
    submit.className = 'btn-secondary';
    submit.textContent = projectId ? 'Remove from project' : 'Add to project';
    const result = document.createElement('p');
    result.setAttribute('aria-live', 'polite');
    function syncLink(refreshOptions = false) {
      if (refreshOptions && !projectId) fillProjectOptions(project, 'Choose a project');
      if (!pendingLinks.has(file.id)) project.value = linkDrafts.get(file.id) || '';
      const busy = pendingLinks.has(file.id) || pendingDeletions.has(file.id);
      project.disabled = busy || projectNames.size === 0;
      submit.disabled = busy || !(projectId || project.value);
      syncDeletionButton();
    }
    project.addEventListener('change', () => {
      if (project.value) linkDrafts.set(file.id, project.value);
      else linkDrafts.delete(file.id);
      syncLink();
      syncWorkspace();
    });
    if (!projectId) {
      link.append(project);
    }
    link.append(submit);
    syncLink(true);
    linkControls.set(file.id, syncLink);
    link.addEventListener('submit', async (event) => {
      event.preventDefault();
      const id = projectId || project.value;
      if (!id || pendingLinks.has(file.id) || pendingDeletions.has(file.id)) return;
      const include = !projectId;
      pendingLinks.add(file.id);
      syncLink();
      syncWorkspace();
      result.textContent = include ? 'Adding file…' : 'Removing link…';
      try {
        await apiPut(`/projects/${encodeURIComponent(id)}/files/${encodeURIComponent(file.id)}`, { include });
        if (include && linkDrafts.get(file.id) === id) linkDrafts.delete(file.id);
        if (!section.isConnected) return;
        if (scope.value === id) {
          if (document.activeElement === submit || document.activeElement === document.body) scope.focus();
          showFiles();
        } else if (item.isConnected) {
          result.textContent = include ? `File added to ${projectNames.get(id) || 'project'}.` : 'Project link removed.';
        }
      } catch (error) {
        if (item.isConnected) result.textContent = error.message;
      } finally {
        pendingLinks.delete(file.id);
        linkControls.get(file.id)?.();
        syncWorkspace();
      }
    });
    details.append(name, previewStatus, preview, viewer, retry, link, result);
    // OPT-7 (D-OPT7-2): rename + move. Owner-only (same gate as the
    // delete button): the APIs are owner-only and a legacy file shown
    // to a non-owner has can_delete false.
    if (file.can_delete) {
      const pendingRenames = new Set();
      const pendingMoves = new Set();
      const renameForm = document.createElement('form');
      renameForm.className = 'artifact-pages';
      const renameInput = document.createElement('input');
      renameInput.className = 'provider-key-input';
      renameInput.value = file.filename;
      renameInput.setAttribute('aria-label', `Rename ${file.filename}`);
      renameInput.maxLength = 255;
      const renameButton = document.createElement('button');
      renameButton.className = 'btn-secondary';
      renameButton.type = 'submit';
      renameButton.textContent = 'Rename';
      const renameStatus = document.createElement('p');
      renameStatus.setAttribute('aria-live', 'polite');
      renameForm.append(renameInput, renameButton);
      renameForm.addEventListener('submit', async (event) => {
        event.preventDefault();
        const next = renameInput.value.trim();
        if (!next || next === file.filename || pendingRenames.has(file.id)) return;
        pendingRenames.add(file.id);
        syncRowControls();
        renameStatus.textContent = 'Renaming…';
        try {
          const updated = await (await apiPatch(`/files/${encodeURIComponent(file.id)}`, { filename: next })).json();
          if (!section.isConnected || accountSignal?.aborted) return;
          file.filename = updated.filename;
          nameText.textContent = file.filename;
          sizeText.textContent = ` (${formatBytes(Number(file.size_bytes) || 0)})`;
          renameInput.value = file.filename;
          renameInput.setAttribute('aria-label', `Rename ${file.filename}`);
          renameStatus.textContent = `Renamed to ${file.filename}.`;
        } catch (error) {
          if (section.isConnected && !accountSignal?.aborted) renameStatus.textContent = error.message;
        } finally {
          pendingRenames.delete(file.id);
          syncRowControls();
        }
      });
      const moveForm = document.createElement('form');
      moveForm.className = 'artifact-pages';
      const moveSelect = document.createElement('select');
      moveSelect.className = 'provider-key-input';
      moveSelect.setAttribute('aria-label', `Move ${file.filename} to project`);
      const moveButton = document.createElement('button');
      moveButton.className = 'btn-secondary';
      moveButton.type = 'submit';
      moveButton.textContent = 'Move';
      const moveStatus = document.createElement('p');
      moveStatus.setAttribute('aria-live', 'polite');
      moveForm.append(moveSelect, moveButton);
      function syncMoveOptions() {
        fillProjectOptions(moveSelect, 'No project (unlink from all)');
      }
      syncMoveOptions();
      moveForm.addEventListener('submit', async (event) => {
        event.preventDefault();
        if (pendingMoves.has(file.id)) return;
        pendingMoves.add(file.id);
        syncRowControls();
        const targetId = moveSelect.value || null;
        moveStatus.textContent = targetId ? 'Moving…' : 'Unlinking from projects…';
        try {
          await apiPost(`/files/${encodeURIComponent(file.id)}/move`, { project_id: targetId });
          if (!section.isConnected || accountSignal?.aborted) return;
          moveStatus.textContent = targetId
            ? `Moved to ${projectNames.get(targetId) || 'project'}.`
            : 'Removed from all projects.';
          if (projectId) showFiles();
        } catch (error) {
          if (section.isConnected && !accountSignal?.aborted) moveStatus.textContent = error.message;
        } finally {
          pendingMoves.delete(file.id);
          syncRowControls();
        }
      });
      function syncRowControls() {
        const busy = pendingLinks.has(file.id) || pendingDeletions.has(file.id)
          || pendingRenames.has(file.id) || pendingMoves.has(file.id);
        renameButton.disabled = busy;
        renameInput.disabled = busy;
        moveButton.disabled = busy;
        moveSelect.disabled = busy;
        syncDeletionButton();
      }
      linkControls.set(`${file.id}:rename-move`, () => { syncMoveOptions(); syncRowControls(); });
      details.append(renameForm, renameStatus, moveForm, moveStatus);
    }
    if (file.can_delete) details.append(deleteButton);
    item.append(details);
    return item;
  }

  async function showFiles({ retrying = false } = {}) {
    load?.abort();
    const request = new AbortController();
    load = request;
    const signal = accountSignal ? AbortSignal.any([accountSignal, request.signal]) : request.signal;
    const page = requestedPage;
    const projectId = scope.value;
    const params = new URLSearchParams({ q: activeQuery });
    // P13-CAPABILITY: cursor paging is newest-only; other sorts page
    // by offset (50 per page, the server page size).
    if (sort.value !== 'newest') {
      params.set('sort', sort.value);
      params.set('offset', String(page * 50));
    } else if (page > 0) {
      const { created_at, id } = pageStarts[page];
      params.set('cursor_created_at', created_at);
      params.set('cursor_id', id);
    } else params.set('offset', '0');
    if (projectId) params.set('project_id', projectId);
    if (kind.value) params.set('kind', kind.value);
    previous.setAttribute('aria-disabled', 'true');
    next.setAttribute('aria-disabled', 'true');
    fileRetry.setAttribute('aria-disabled', 'true');
    status.textContent = 'Loading files…';
    list.setAttribute('aria-busy', 'true');
    // P45-SEAM2: making the list inert drops keyboard focus from
    // a focused row to <body>; remember which row held it so the
    // settle below can put focus back on the same file (or, on
    // failure, on the labelled stale row). Focus deliberately
    // elsewhere clears any stranded record; focus already on
    // <body> keeps one left by a superseded load / browse().
    const activeAtStart = document.activeElement;
    if (activeAtStart && list.contains(activeAtStart)) {
      strandedRowFocusId = activeAtStart.closest('li')?.dataset.fileId ?? '';
      strandedPagerFocus = false;
    } else if (activeAtStart && activeAtStart !== document.body) {
      strandedRowFocusId = null;
      strandedPagerFocus = false;
    }
    let focusAfterLoad = null;
    // P45-SEAM: the shown files stay visible while the new view
    // loads (P45-UI38), but they are the old view: freeze them
    // until the swap, so an expand/click/draft made on a stale
    // row is not silently discarded (or acted on under the new
    // scope) when the fresh rows replace it. Released in the
    // finally below, so a failed load leaves the labelled
    // stale list usable again.
    list.inert = true;
    try {
      const data = await (await apiFetch(`/files?${params}`, { signal })).json();
      if (signal.aborted || !list.isConnected) return;
      if (!Array.isArray(data.files)) throw new Error('The file list came back unreadable.');
      data.files = data.files.filter((file) => file && file.id != null);
      if (!data.files.length && page > 0) {
        requestedPage = page - 1;
        await showFiles({ retrying });
        return;
      }
      const active = document.activeElement;
      const boundary = data.files.at(-1);
      pageStarts.length = page + 1;
      if (data.has_more && boundary?.created_at && boundary.id) {
        pageStarts.push({ created_at: boundary.created_at, id: boundary.id });
      }
      confirmedPage = page;
      if (retrying && (document.activeElement === fileRetry || document.activeElement === document.body)) input.focus();
      fileRetry.hidden = true;
      linkControls.clear();
      list.replaceChildren(...data.files.map((file) => fileRow(file, projectId)));
      const count = data.files.length;
      status.textContent = count ? `Page ${page + 1} · ${count} ${count === 1 ? 'file' : 'files'}`
        // REF-8 (D-REF-18): one empty-state wording across the overlapping
        // searches. The scope ("Searches filenames and file text.") stays
        // as the hint under the search form, not in the empty state.
        : activeQuery ? searchNoResults(activeQuery) : projectId ? 'No files linked to this project.' : 'No uploaded files.';
      hasNextPage = Boolean(data.has_more);
      previous.disabled = page === 0;
      previous.title = page === 0 ? 'You are on the first page' : '';
      next.disabled = sort.value === 'newest' ? !pageStarts[page + 1] : !hasNextPage;
      next.title = next.disabled ? 'No more files after this page' : '';
      // R-55: no pager for an empty list.
      // D-P4-A3 (F-P2-17): no pager on a single page either — page 0
      // with no next page known. Later pages keep Previous; a next page
      // keeps Next.
      previous.closest('nav').hidden = count === 0 || (page === 0 && next.disabled);
      // P45-SEAM2: restore focus this load stranded — the pager
      // button just disabled under the user's focus (or disabled
      // by browse()), or the row the inert list dropped. The
      // restore itself waits for the finally: focus() on a row
      // inside the still-inert list is a no-op, which is exactly
      // how focus used to be lost to <body> here. Judged from
      // `active` at settle (disabling a focused button does not
      // move focus to <body> synchronously): focus still on the
      // pager, or on <body> after a stranded record, means the
      // user has not moved it elsewhere during the load.
      if ((active === previous && previous.disabled)
        || (active === next && next.disabled)
        || (strandedPagerFocus && active === document.body)) {
        focusAfterLoad = list.querySelector('summary') || input;
      } else if (strandedRowFocusId !== null && active === document.body) {
        focusAfterLoad = (strandedRowFocusId
          && list.querySelector(`li[data-file-id="${CSS.escape(strandedRowFocusId)}"] summary`))
          || list.querySelector('summary') || input;
      }
      strandedRowFocusId = null;
      strandedPagerFocus = false;
    } catch (error) {
      if (!signal.aborted && list.isConnected) {
        // P45-UI38: shown files stay, labelled as not the view
        // asked for, instead of vanishing into a fake-empty list.
        // The pager pauses until a load succeeds, so it cannot
        // page the old list under the new search/sort.
        const shown = list.children.length > 0;
        const active = document.activeElement;
        status.textContent = shown
          ? `Could not load files. ${error.message} — showing the files below from before; they may be out of date and are not the view you asked for.`
          : `Could not load files. ${error.message}`;
        if (shown) { previous.disabled = true; next.disabled = true; }
        fileRetry.hidden = false;
        // P45-SEAM2: same stranded-focus restore as the success
        // path — back to the labelled stale row the inert list
        // dropped, or to Retry when the pager was disabled under
        // the user's focus. Applied in the finally, after inert
        // is released; never over focus the user moved elsewhere.
        if (strandedRowFocusId !== null && active === document.body) {
          focusAfterLoad = (strandedRowFocusId
            && list.querySelector(`li[data-file-id="${CSS.escape(strandedRowFocusId)}"] summary`))
            || list.querySelector('summary') || fileRetry;
        } else if ((shown && (active === previous || active === next))
          || (strandedPagerFocus && active === document.body)) {
          focusAfterLoad = fileRetry;
        }
        strandedRowFocusId = null;
        strandedPagerFocus = false;
      }
    } finally {
      if (load === request) {
        previous.removeAttribute('aria-disabled');
        next.removeAttribute('aria-disabled');
        fileRetry.removeAttribute('aria-disabled');
        list.removeAttribute('aria-busy');
        list.inert = false;
        // P45-SEAM2: only now can a row actually take focus.
        // Focus may still sit on the just-disabled pager (the
        // browser moves it to <body> asynchronously) or already
        // be on <body>; anything else is the user's own move
        // (or the retry path's input focus) and is left alone.
        if (signal.aborted) {
          strandedRowFocusId = null;
          strandedPagerFocus = false;
        } else if (focusAfterLoad?.isConnected
          && (document.activeElement === document.body
            || document.activeElement === previous
            || document.activeElement === next)) {
          focusAfterLoad.focus();
        }
      }
    }
  }

  function browse() {
    // P45-UI38: the shown files stay until the new view loads; a
    // failure keeps them, labelled (see showFiles), rather than
    // wiping to a fake-empty list.
    pageStarts.length = 1;
    requestedPage = 0;
    // P45-SEAM2: disabling the pager under the user's focus
    // strands it on <body>; record it for showFiles to restore.
    if (document.activeElement === previous || document.activeElement === next) {
      strandedPagerFocus = true;
    }
    previous.disabled = next.disabled = true;
    return showFiles();
  }
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const query = input.value.trim();
    // REF-8: one minimum-length rule across the overlapping searches — an
    // empty query still lists all files; a 1-character query prompts
    // instead of searching.
    if (query && query.length < SEARCH_MIN_LENGTH) {
      status.textContent = SEARCH_MIN_LENGTH_PROMPT;
      return;
    }
    activeQuery = query;
    browse();
  });
  scope.addEventListener('change', () => {
    syncWorkspace();
    browse();
  });
  kind.addEventListener('change', () => browse());
  sort.addEventListener('change', () => browse());
  upload.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (uploadButton.disabled || accountSignal?.aborted) return;
    // P12-CAPABILITY: upload every chosen file, one by one, and say
    // plainly which ones failed — before, only the first file went up
    // and the rest were silently ignored.
    const chosen = [...fileInput.files];
    const id = uploadProject.value;
    const projectName = projectNames.get(id);
    uploadTarget = { id, name: projectName };
    uploading = true;
    syncWorkspace();
    const done = [];
    const failed = [];
    let projectGone = false;
    for (const [index, chosenFile] of chosen.entries()) {
      uploadStatus.textContent = chosen.length > 1
        ? `Uploading ${index + 1} of ${chosen.length}: ${chosenFile.name}…`
        : `Uploading ${chosenFile.name}…`;
      const data = new FormData();
      data.set('file', chosenFile);
      try {
        const path = id ? `/files?project_id=${encodeURIComponent(id)}` : '/files';
        const file = await (await apiPostForm(path, data)).json();
        done.push(file.filename);
      } catch (error) {
        failed.push(`${chosenFile.name} (${error.message || 'failed'})`);
        if (id && error.status === 404) { projectGone = true; break; }
      }
      if (accountSignal?.aborted) return;
    }
    const restoreFocus = document.activeElement === uploadButton || document.activeElement === document.body;
    uploading = false;
    if (!failed.length) {
      upload.reset();
      uploadTarget = null;
      refreshUploadOptions();
    }
    uploadStatus.textContent = [
      done.length ? `${done.join(', ')} uploaded${id ? ` to ${projectName}` : ''}.` : '',
      failed.length ? `Could not upload: ${failed.join('; ')}.` : '',
    ].filter(Boolean).join(' ');
    syncWorkspace();
    if (restoreFocus && !failed.length) {
      fileInput.disabled = false;
      fileInput.focus();
    }
    if (done.length) window.dispatchEvent(new CustomEvent('sangam:files-changed'));
    if (done.length && (!scope.value || scope.value === id) && requestedPage === 0) showFiles();
    if (projectGone) await loadProjects();
  });
  fileInput.addEventListener('change', () => {
    if (fileInput.files.length && !uploadTarget) {
      const id = uploadProject.value;
      uploadTarget = { id, name: projectNames.get(id) };
    }
    uploadStatus.textContent = '';
    syncWorkspace();
  });
  uploadProject.addEventListener('change', () => {
    const id = uploadProject.value;
    uploadTarget = { id, name: projectNames.get(id) };
    uploadStatus.textContent = '';
    syncWorkspace();
  });
  fileRefresh.addEventListener('click', async () => { await loadProjects(); browse(); });
  fileRetry.addEventListener('click', () => {
    if (fileRetry.getAttribute('aria-disabled') !== 'true') showFiles({ retrying: true });
  });
  previous.addEventListener('click', () => {
    if (list.hasAttribute('aria-busy') || !confirmedPage) return;
    requestedPage = confirmedPage - 1;
    void showFiles();
  });
  next.addEventListener('click', () => {
    if (list.hasAttribute('aria-busy') || next.disabled) return;
    requestedPage = confirmedPage + 1;
    void showFiles();
  });
  // P22-RAG-EXTRACT: search-index status + resumable refresh. The
  // server processes a few files per request and returns a cursor;
  // stopping (or a failed request) keeps the cursor so Resume
  // continues where it left off instead of starting over.
  // P23-RAG-EXTRACT: the cursor (and the failed list) is also
  // checkpointed to browser storage after every batch, so closing
  // the tab mid-refresh no longer loses it.
  const indexPanel = body.querySelector('[data-search-index]');
  const indexSummary = body.querySelector('[data-index-summary]');
  const indexStatus = body.querySelector('[data-index-status]');
  const indexProgress = body.querySelector('[data-index-progress]');
  const refreshNeeded = body.querySelector('[data-index-refresh-needed]');
  const refreshAll = body.querySelector('[data-index-refresh-all]');
  const indexStop = body.querySelector('[data-index-stop]');
  const indexResume = body.querySelector('[data-index-resume]');
  const indexRetryFailed = body.querySelector('[data-index-retry-failed]');
  let indexLoaded = false;
  let reindexStopRequested = false;
  let reindexResumeState = null;
  let reindexFailed = [];

  function syncIndexButtons(needsWork = null) {
    refreshNeeded.disabled = reindexRunning || needsWork === 0;
    // FIX34-C: a disabled button says why (hover + tooltip).
    refreshNeeded.title = reindexRunning
      ? 'Refreshing is already running'
      : needsWork === 0 ? 'Every file is already up to date' : '';
    refreshAll.disabled = reindexRunning;
    refreshAll.title = reindexRunning ? 'Refreshing is already running' : '';
    indexStop.hidden = !reindexRunning;
    indexResume.hidden = reindexRunning || !reindexResumeState;
    indexRetryFailed.hidden = reindexRunning || !reindexFailed.length;
  }

  function saveReindexState() {
    if (!reindexKey) return;
    try {
      if (!reindexResumeState && !reindexFailed.length) {
        localStorage.removeItem(reindexKey);
      } else {
        localStorage.setItem(reindexKey, JSON.stringify(
          { resume: reindexResumeState, failed: reindexFailed }));
      }
    } catch { /* storage unavailable: panel-local state still works */ }
  }

  // Restore a paused refresh from a previous visit. Saved state is
  // validated field by field before it can drive a resume; anything
  // unreadable is ignored and the panel starts fresh.
  (function restoreReindexState() {
    if (!reindexKey) return;
    try {
      const saved = JSON.parse(localStorage.getItem(reindexKey) || 'null');
      const validFile = (f) => f && typeof f.file_id === 'string'
        && f.file_id.length <= 200 && typeof f.filename === 'string'
        && f.filename.length <= 500;
      if (Array.isArray(saved?.failed)) {
        reindexFailed = saved.failed.filter(validFile).slice(0, 200);
      }
      const r = saved?.resume;
      if (r && typeof r.after === 'string' && r.after.length <= 200
          && typeof r.onlyOutdated === 'boolean'
          && Number.isSafeInteger(r.processed) && r.processed >= 0
          && Array.isArray(r.failed)) {
        reindexResumeState = {
          after: r.after, onlyOutdated: r.onlyOutdated,
          processed: r.processed,
          failed: r.failed.filter(validFile).slice(0, 200),
        };
        indexStatus.textContent = `A refresh was paused after ${r.processed} ${r.processed === 1 ? 'file' : 'files'}. Resume continues from there — finished files are not redone.`;
      }
      indexResume.hidden = !reindexResumeState;
      indexRetryFailed.hidden = !reindexFailed.length;
    } catch { /* unreadable saved state: start fresh */ }
  })();

  async function loadIndexStatus() {
    try {
      const data = await (await apiFetch('/knowledge/kb-status')).json();
      if (!section.isConnected || accountSignal?.aborted) return;
      indexLoaded = true;
      const needsWork = (data.outdated_files || 0)
        + (data.unindexed_count || 0);
      const parts = [
        `${data.files} ${data.files === 1 ? 'file' : 'files'}`,
        `${data.indexed_files} searchable`,
        `${data.total_chunks} search ${data.total_chunks === 1 ? 'entry' : 'entries'}`,
      ];
      if (data.outdated_files) {
        parts.push(`${data.outdated_files} using an older split — refresh recommended`);
      }
      if (data.unindexed_count) {
        parts.push(`${data.unindexed_count} not searchable yet`);
      }
      indexSummary.textContent = `${parts.join(' · ')}.`;
      refreshNeeded.textContent = needsWork
        ? `Refresh files that need it (${needsWork})`
        : 'Refresh files that need it';
      syncIndexButtons(needsWork);
    } catch (error) {
      if (!section.isConnected || accountSignal?.aborted) return;
      indexSummary.textContent = `Could not check the search index. ${error.message}`;
      syncIndexButtons();
    }
  }

  async function runReindex(state) {
    if (reindexRunning || accountSignal?.aborted) return;
    reindexRunning = true;
    reindexStopRequested = false;
    reindexResumeState = null;
    saveReindexState();
    syncIndexButtons();
    syncWorkspace();
    let { after, onlyOutdated, processed, failed } = state;
    indexProgress.hidden = false;
    try {
      for (;;) {
        const params = new URLSearchParams({ limit: '5' });
        if (after) params.set('after', after);
        if (onlyOutdated) params.set('only_outdated', 'true');
        const data = await (await apiPost(
          `/knowledge/reindex?${params}`, {})).json();
        if (!section.isConnected || accountSignal?.aborted) return;
        processed += data.outcomes.length;
        failed = failed.concat(
          data.outcomes.filter((o) => o.status === 'failed'));
        after = data.next_after || after;
        indexProgress.max = Math.max(processed + data.remaining, 1);
        indexProgress.value = processed;
        if (data.done) {
          indexStatus.textContent = failed.length
            ? `Refreshing finished. ${failed.length} ${failed.length === 1 ? 'file' : 'files'} could not be refreshed and kept the old search entries: ${failed.map((f) => f.filename).join(', ')}.`
            : `Refreshing finished. ${processed} ${processed === 1 ? 'file' : 'files'} checked.`;
          reindexFailed = failed;
          reindexResumeState = null;
          saveReindexState();
          break;
        }
        // Checkpoint after every batch: closing the tab now still
        // resumes from here on the next visit.
        reindexResumeState = { after, onlyOutdated, processed, failed };
        saveReindexState();
        indexStatus.textContent = `Refreshing… ${processed} of ${processed + data.remaining} files.`;
        if (reindexStopRequested) {
          indexStatus.textContent = `Stopped after ${processed} files. Resume continues from there — finished files are not redone.`;
          break;
        }
      }
    } catch (error) {
      if (!section.isConnected || accountSignal?.aborted) return;
      reindexResumeState = { after, onlyOutdated, processed, failed };
      saveReindexState();
      indexStatus.textContent = `Refreshing paused: ${error.message} Files already done stay refreshed; resume continues from there.`;
    } finally {
      reindexRunning = false;
      syncIndexButtons();
      syncWorkspace();
      if (section.isConnected && !accountSignal?.aborted) loadIndexStatus();
    }
  }

  indexPanel.addEventListener('toggle', () => {
    if (indexPanel.open && !indexLoaded) loadIndexStatus();
  });
  refreshNeeded.addEventListener('click', () => runReindex(
    { after: '', onlyOutdated: true, processed: 0, failed: [] }));
  refreshAll.addEventListener('click', () => runReindex(
    { after: '', onlyOutdated: false, processed: 0, failed: [] }));
  indexStop.addEventListener('click', () => {
    reindexStopRequested = true;
    indexStatus.textContent = 'Stopping after the current files…';
  });
  indexResume.addEventListener('click', () => {
    if (reindexResumeState) runReindex(reindexResumeState);
  });
  indexRetryFailed.addEventListener('click', async () => {
    if (reindexRunning || accountSignal?.aborted) return;
    const retrying = reindexFailed;
    reindexFailed = [];
    reindexRunning = true;
    syncIndexButtons();
    syncWorkspace();
    const stillFailed = [];
    let retryAt = 0;
    try {
      for (const [index, file] of retrying.entries()) {
        retryAt = index;
        indexStatus.textContent = `Retrying ${index + 1} of ${retrying.length}: ${file.filename}…`;
        const data = await (await apiPost(
          `/knowledge/reindex?file_id=${encodeURIComponent(file.file_id)}`,
          {})).json();
        if (data.failed) stillFailed.push(file);
        // Checkpoint the remaining retry list per file.
        reindexFailed = stillFailed.concat(retrying.slice(index + 1));
        saveReindexState();
      }
      reindexFailed = stillFailed;
      saveReindexState();
      indexStatus.textContent = stillFailed.length
        ? `Still could not refresh: ${stillFailed.map((f) => f.filename).join(', ')}. Their old search entries are unchanged.`
        : 'All failed files refreshed.';
    } catch (error) {
      reindexFailed = stillFailed.concat(retrying.slice(retryAt));
      saveReindexState();
      indexStatus.textContent = `Retry paused: ${error.message}`;
    } finally {
      reindexRunning = false;
      syncIndexButtons();
      syncWorkspace();
      if (section.isConnected && !accountSignal?.aborted) loadIndexStatus();
    }
  });

  syncWorkspace();
  await Promise.all([showFiles(), loadProjects()]);
}
