/**
 * Folders on this computer (Round Z, Lane B) — Settings section.
 *
 * Plain UI to let Sangam use a folder the person chooses on their
 * own computer: type or paste the folder path (a browser cannot
 * reliably hand Sangam a native folder picker, so path entry +
 * server validation is the honest route), pick read-only or
 * read + write, see every grant, and remove a grant at any time.
 *
 * Assumed Lane A API (documented for the seam in
 * docs/planning/ROUNDZ_FOLDER_UI.md; read defensively so small
 * shape differences do not break the page):
 *   GET    /code-agent/folder-grants
 *          -> { grants: [{ id, path, mode, label?, exists?,
 *                          created_at? }] }   (array also accepted)
 *   POST   /code-agent/folder-grants/validate { path, mode }
 *          -> { ok, path, exists, is_dir, writable, warnings?,
 *               message? }
 *   POST   /code-agent/folder-grants { path, mode }
 *          mode: "read" | "read_write"  -> the created grant
 *   DELETE /code-agent/folder-grants/{id}
 * Fallback bases /agent/folder-grants and /user/folder-grants are
 * tried only when the first base answers 404 (nothing was changed
 * by a 404, so trying the next base is safe).
 *
 * Safety words shown in the UI, and enforced by Lane A: writing
 * and deleting always ask first, there is never an "Always" for
 * them, and a paired phone cannot widen folder access.
 * Lazy module: loaded only when Settings or Code opens.
 */
import { apiFetch } from '../../shared/http.js';
import { escapeHtml } from '../../shared/utils.js';
import { showToast } from '../../shared/toast.js';
import { showConfirmDialog } from '../../shared/confirm.js';

const BASES = [
  '/code-agent/folder-grants',
  '/agent/folder-grants',
  '/user/folder-grants',
];
let workingBase = null;

export const FOLDER_SAFETY_WORDS = [
  'Sangam can only use folders you add here. Every other folder stays closed.',
  'Read only means Sangam can look, but cannot change anything.',
  'Read + write still asks you before every write or delete, and shows you the change first. There is no “Always” for writing or deleting.',
  'A paired phone cannot add folders or widen this access. Only this computer can.',
  'Remove a folder here and Sangam loses access to it straight away.',
];

/** Client-side path check: instant plain feedback, server decides. */
export function validateFolderPathInput(raw) {
  const path = String(raw || '').trim();
  if (!path) {
    return { ok: false, message: 'Type or paste the folder path first — for example C:\\Users\\you\\Documents\\My project or /home/you/my-project.' };
  }
  if (path.length > 1024 || /[\0\r\n]/.test(path)) {
    return { ok: false, message: 'That path is too long or contains characters a folder path cannot have. Check it and try again.' };
  }
  const isWindows = /^[A-Za-z]:[\\/]/.test(path) || /^\\\\[^\\]+\\[^\\]+/.test(path);
  const isPosix = path.startsWith('/') || path === '~' || path.startsWith('~/');
  if (!isWindows && !isPosix) {
    return { ok: false, message: 'That looks like a partial path. Use the full path from the start — for example C:\\Users\\you\\Documents or /home/you/Documents.' };
  }
  const trimmed = path.replace(/[\\/]+$/, '');
  if (!trimmed || trimmed === '~' || /^[A-Za-z]:$/.test(trimmed)) {
    return { ok: false, message: 'That is the whole drive or your whole home folder — too much to share. Choose one specific folder inside it.' };
  }
  return { ok: true, path };
}

export function normalizeMode(value, writable) {
  const raw = String(value || '').toLowerCase().replace(/-/g, '_');
  if (raw.includes('write') || writable === true) return 'read_write';
  return 'read';
}

export function modeLabel(mode) {
  return normalizeMode(mode) === 'read_write' ? 'Read + write' : 'Read only';
}

export function normalizeGrants(data) {
  const rows = Array.isArray(data) ? data
    : (data?.grants || data?.folders || data?.items || data?.data || []);
  if (!Array.isArray(rows)) return [];
  return rows.filter((row) => row && typeof row === 'object').map((row) => ({
    id: String(row.id ?? row.grant_id ?? row.path ?? row.folder_path ?? ''),
    path: String(row.path ?? row.folder_path ?? row.root ?? ''),
    label: String(row.label ?? row.name ?? ''),
    mode: normalizeMode(row.mode ?? row.access ?? row.permission, row.writable),
    exists: row.exists !== false && row.missing !== true,
    createdAt: row.created_at || row.createdAt || '',
  })).filter((grant) => grant.path);
}

/** Plain words for every failure; raw server text never leads. */
export function plainFolderError(error) {
  const status = error?.status;
  const detail = typeof error?.message === 'string' ? error.message : '';
  if (status === 403) {
    return 'This cannot be changed from here. Folder access can only be added or widened on the computer Sangam is running on — a paired phone cannot widen it.';
  }
  if (status === 404) {
    return 'Folder access is not available in this copy of Sangam yet. Nothing was changed.';
  }
  if (status === 409) {
    return 'That folder is already added. Remove it first if you want to change read-only / read + write.';
  }
  if (status === 422 || status === 400) {
    // Authored server sentences are the fix the person needs.
    return detail && detail.length < 240
      ? detail
      : 'That folder could not be accepted. Check the path exists and is a folder, then try again.';
  }
  if (status === 0) return 'Cannot reach Sangam. Is it still running? Nothing was changed.';
  return detail && detail.length < 240
    ? detail
    : 'Something went wrong. Nothing was changed — try again.';
}

async function callApi(path, options = {}) {
  const bases = workingBase ? [workingBase, ...BASES.filter((b) => b !== workingBase)] : BASES;
  let lastError = null;
  for (const base of bases) {
    try {
      const res = await apiFetch(`${base}${path}`, options);
      workingBase = base;
      return res;
    } catch (error) {
      lastError = error;
      // Only a 404 (route not there, nothing changed) may fall
      // through to the next assumed base.
      if (error?.status !== 404) throw error;
    }
  }
  throw lastError;
}

async function jsonOrEmpty(res) {
  return res.json().catch(() => ({}));
}

export async function fetchFolderGrants() {
  const res = await callApi('');
  return normalizeGrants(await jsonOrEmpty(res));
}

export async function validateFolderGrant(path, mode) {
  const res = await callApi('/validate', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ path, mode }),
  });
  const data = await jsonOrEmpty(res);
  return {
    ok: data.ok !== false && data.valid !== false,
    path: data.path || data.normalized_path || path,
    exists: data.exists,
    isDir: data.is_dir ?? data.is_directory,
    writable: data.writable,
    warnings: Array.isArray(data.warnings) ? data.warnings : [],
    message: data.message || data.detail || '',
  };
}

export async function addFolderGrant(path, mode) {
  const post = (body) => callApi('', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  try {
    return await jsonOrEmpty(await post({ path, mode }));
  } catch (error) {
    // Defensive seam: a Lane A that names the field "access"
    // answers 422 to "mode"; one retry with its words, nothing
    // was created by the refused first try.
    if (error?.status !== 422) throw error;
    return jsonOrEmpty(await post({
      path,
      access: mode === 'read_write' ? 'read_write' : 'read_only',
    }));
  }
}

export async function revokeFolderGrant(id) {
  try {
    await callApi(`/${encodeURIComponent(id)}`, { method: 'DELETE' });
  } catch (error) {
    if (error?.status !== 404 && error?.status !== 405) throw error;
    await callApi(`/${encodeURIComponent(id)}/revoke`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: '{}',
    });
  }
}

function grantRowHtml(grant) {
  return `<li class="folder-grant-row" data-grant-id="${escapeHtml(grant.id)}">
    <div class="folder-grant-main">
      <strong>${escapeHtml(grant.label || grant.path)}</strong>
      ${grant.label ? `<span class="settings-hint">${escapeHtml(grant.path)}</span>` : ''}
      <span class="settings-hint">${escapeHtml(modeLabel(grant.mode))}${
        grant.exists ? '' : ' · This folder was not found just now — it may have been moved or renamed.'}</span>
    </div>
    <button type="button" class="btn-secondary btn-sm" data-revoke-grant
      aria-label="Remove access to ${escapeHtml(grant.path)}">Remove</button>
  </li>`;
}

export async function renderFolderGrantsSection(container) {
  container.innerHTML = `
    <h3 class="sp-section-title"><i class="fa-solid fa-folder-open" aria-hidden="true"></i>
      Folders on this computer</h3>
    <p class="settings-hint">Let Sangam work in a folder you choose — for
      example your project folder — so Agent and Code can read its files,
      and, only if you allow it, change them with your approval each time.</p>
    <ul class="folder-safety-list">
      ${FOLDER_SAFETY_WORDS.map((line) => `<li>${escapeHtml(line)}</li>`).join('')}
    </ul>
    <form class="folder-grant-form" data-folder-form novalidate>
      <label class="settings-field">Folder path on this computer
        <input type="text" class="provider-key-input" data-folder-path
          autocomplete="off" spellcheck="false"
          placeholder="C:\\Users\\you\\Documents\\My project  or  /home/you/my-project"
          aria-describedby="folderGrantStatus">
      </label>
      <p class="settings-hint">A browser cannot reliably open your computer's
        folder picker for Sangam, so paste the full path. In Windows File
        Explorer, Shift + right-click the folder and choose “Copy as path”.
        Sangam checks the folder before adding it.</p>
      <fieldset class="folder-mode-fieldset">
        <legend>What may Sangam do in this folder?</legend>
        <label class="approval-option">
          <input type="radio" name="folder-mode" value="read" checked>
          Read only — look at files, change nothing (safest)
        </label>
        <label class="approval-option">
          <input type="radio" name="folder-mode" value="read_write">
          Read + write — change files only after you approve each change
        </label>
      </fieldset>
      <div class="folder-grant-actions">
        <button type="button" class="btn-secondary btn-sm" data-check-folder>Check folder</button>
        <button type="submit" class="btn-primary btn-sm" data-add-folder>Add this folder</button>
      </div>
      <p class="settings-hint" id="folderGrantStatus" role="status" data-folder-status></p>
    </form>
    <h4 class="sp-section-subtitle">Folders Sangam may use now</h4>
    <div data-grant-list><p class="settings-hint">Loading…</p></div>`;

  const form = container.querySelector('[data-folder-form]');
  const pathInput = container.querySelector('[data-folder-path]');
  const status = container.querySelector('[data-folder-status]');
  const listEl = container.querySelector('[data-grant-list]');
  const checkBtn = container.querySelector('[data-check-folder]');
  const addBtn = container.querySelector('[data-add-folder]');
  let busy = false;

  const chosenMode = () => form.querySelector(
    'input[name="folder-mode"]:checked')?.value || 'read';
  const setStatus = (text) => { status.textContent = text; };
  const setBusy = (value) => {
    busy = value;
    checkBtn.disabled = value;
    addBtn.disabled = value;
  };

  async function loadGrants() {
    try {
      const grants = await fetchFolderGrants();
      if (!container.isConnected) return;
      listEl.innerHTML = grants.length
        ? `<ul class="folder-grant-list">${grants.map(grantRowHtml).join('')}</ul>`
        : `<p class="settings-hint">No folders added yet. Sangam can only
           use its own workspace until you add one above.</p>`;
      listEl.querySelectorAll('[data-revoke-grant]').forEach((btn) => {
        btn.addEventListener('click', async () => {
          const row = btn.closest('[data-grant-id]');
          const grant = grants.find((g) => g.id === row?.dataset.grantId);
          if (!grant || busy) return;
          const sure = await showConfirmDialog({
            title: 'Remove this folder?',
            message: `Sangam will lose access to ${grant.path} straight away. Your files are not deleted.`,
            confirmLabel: 'Remove access',
          });
          if (!sure) return;
          setBusy(true);
          try {
            await revokeFolderGrant(grant.id);
            setStatus(`Removed. Sangam can no longer use ${grant.path}.`);
            showToast({ type: 'success', title: 'Folder removed.' });
            await loadGrants();
          } catch (error) {
            setStatus(plainFolderError(error));
          } finally { setBusy(false); }
        });
      });
    } catch (error) {
      if (!container.isConnected) return;
      listEl.innerHTML = `<p class="settings-hint">${escapeHtml(plainFolderError(error))}</p>
        <button type="button" class="btn-secondary btn-sm" data-retry-grants>Try again</button>`;
      listEl.querySelector('[data-retry-grants]')
        ?.addEventListener('click', loadGrants);
    }
  }

  function checkedInput() {
    const result = validateFolderPathInput(pathInput.value);
    if (!result.ok) {
      pathInput.setAttribute('aria-invalid', 'true');
      setStatus(result.message);
      pathInput.focus();
      return null;
    }
    pathInput.removeAttribute('aria-invalid');
    return result.path;
  }

  async function checkFolder() {
    const path = checkedInput();
    if (!path || busy) return null;
    setBusy(true);
    setStatus('Checking that folder…');
    try {
      const result = await validateFolderGrant(path, chosenMode());
      if (!result.ok || result.exists === false || result.isDir === false) {
        setStatus(result.message
          || 'That folder was not found, or it is a file, not a folder. Check the path and try again.');
        return null;
      }
      const warnings = result.warnings.filter(Boolean).join(' ');
      const writeNote = chosenMode() === 'read_write' && result.writable === false
        ? ' Sangam cannot write there, so read + write would not work — read only will.'
        : '';
      setStatus(`Found it: ${result.path}. ${modeLabel(chosenMode())} is fine to add.${writeNote}${warnings ? ` ${warnings}` : ''}`);
      return result;
    } catch (error) {
      if (error?.status === 404) {
        // No validate route in this build: adding still validates
        // on the server, so say that plainly instead of blocking.
        setStatus('This copy of Sangam cannot check the folder first. Adding it will check the path and refuse it if it is wrong.');
        return { ok: true, unverified: true, path };
      }
      setStatus(plainFolderError(error));
      return null;
    } finally { setBusy(false); }
  }

  checkBtn.addEventListener('click', checkFolder);
  pathInput.addEventListener('input', () => {
    pathInput.removeAttribute('aria-invalid');
  });
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const path = checkedInput();
    if (!path || busy) return;
    const checked = await checkFolder();
    if (!checked) return;
    setBusy(true);
    setStatus('Adding that folder…');
    try {
      await addFolderGrant(path, chosenMode());
      pathInput.value = '';
      setStatus(`Added: ${path} (${modeLabel(chosenMode())}). `
        + (chosenMode() === 'read_write'
          ? 'Sangam will still ask you before every write or delete.'
          : 'Sangam can read there, and cannot change anything.'));
      showToast({ type: 'success', title: 'Folder added.' });
      await loadGrants();
    } catch (error) {
      setStatus(plainFolderError(error));
    } finally { setBusy(false); }
  });

  await loadGrants();
}

/** Read-only summary for the Code page: which folders, no widening. */
export async function renderFolderGrantsSummary(container) {
  container.innerHTML = '<p class="settings-hint">Loading folders…</p>';
  try {
    const grants = await fetchFolderGrants();
    if (!container.isConnected) return;
    container.innerHTML = grants.length
      ? `<ul class="folder-grant-list">${grants.map((grant) => `
          <li class="folder-grant-row"><div class="folder-grant-main">
            <strong>${escapeHtml(grant.path)}</strong>
            <span class="settings-hint">${escapeHtml(modeLabel(grant.mode))}${
              grant.exists ? '' : ' · not found just now'}</span>
          </div></li>`).join('')}</ul>
         <p class="settings-hint">Change these in Settings → Agents &amp; Safety →
           Folders on this computer. Writing and deleting always ask you first.</p>`
      : `<p class="settings-hint">No computer folders added yet — the agent
         can only use Sangam's own workspace. Add a folder in Settings →
         Agents &amp; Safety → Folders on this computer.</p>`;
  } catch (error) {
    if (!container.isConnected) return;
    container.innerHTML = `<p class="settings-hint">${escapeHtml(plainFolderError(error))}</p>`;
  }
}
