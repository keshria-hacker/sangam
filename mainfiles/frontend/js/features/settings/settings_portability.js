import { downloadText } from '../../shared/downloads.js';
import { SETTINGS_SCHEMA } from '../../shared/settings_schema.js';
import { getSetting, getSettingsAccount, setSetting, validateSettingValue } from '../../shared/settings_store.js';
import { showToast } from '../../shared/toast.js';

const MAX_IMPORT_BYTES = 256 * 1024;
const DEFINITIONS = new Map(SETTINGS_SCHEMA.map((setting) => [setting.key, setting]));
const equivalent = (left, right) => JSON.stringify(left) === JSON.stringify(right);

function displayValue(definition, value) {
  const optionLabel = (entry) => definition.options?.find((option) => option.v === entry)?.l ?? entry;
  if (typeof value === 'boolean') return value ? 'On' : 'Off';
  if (Array.isArray(value)) return value.map(optionLabel).join(', ') || 'None';
  const text = String(optionLabel(value) ?? '');
  return text.length > 160 ? `${text.slice(0, 159)}…` : text || 'Empty';
}

function importSummary(changes, skipped) {
  const counts = `${changes.length} ${changes.length === 1 ? 'preference' : 'preferences'} will change.`;
  return skipped ? `${counts} Skipped ${skipped} unknown or invalid ${skipped === 1 ? 'value' : 'values'}.` : counts;
}

function reviewImport(changes, skipped, trigger, signal, refresh) {
  const dialog = document.createElement('dialog');
  dialog.className = 'file-preview-dialog settings-import-dialog';
  dialog.setAttribute('aria-labelledby', 'settingsImportTitle');
  dialog.innerHTML = `
    <h2 id="settingsImportTitle">Review settings import</h2>
    <p data-import-count></p>
    <div class="settings-import-changes" role="region" aria-label="Preferences to change" tabindex="0">
      <ul data-import-changes></ul>
    </div>
    <p role="status" data-import-status></p>
    <div class="confirm-actions">
      <button type="button" class="btn-secondary" data-cancel>Cancel</button>
      <button type="button" class="btn-primary" data-apply>Apply settings</button>
    </div>`;
  const close = () => { if (dialog.open) dialog.close(); };
  const count = dialog.querySelector('[data-import-count]');
  const list = dialog.querySelector('[data-import-changes]');
  const cancel = dialog.querySelector('[data-cancel]');
  const apply = dialog.querySelector('[data-apply]');
  count.textContent = importSummary(changes, skipped);
  for (const { definition, before, after } of changes) {
    const row = document.createElement('li');
    const title = document.createElement('strong');
    title.textContent = definition.label;
    const values = document.createElement('span');
    values.textContent = `Current ${displayValue(definition, before)}. Imported ${displayValue(definition, after)}.`;
    row.append(title, values);
    list.append(row);
  }
  cancel.addEventListener('click', close);
  apply.addEventListener('click', () => {
    if (signal?.aborted) return close();
    if (changes.some(({ definition, before }) => !equivalent(getSetting(definition.key), before))) {
      dialog.querySelector('[data-import-status]').textContent = 'Some preferences changed while this review was open. Close it and choose the file again.';
      cancel.focus();
      apply.disabled = true;
      return;
    }
    for (const { definition, after } of changes) setSetting(definition.key, after);
    close();
    refresh();
    showToast({ type: 'success', title: 'Settings imported' });
  });
  dialog.addEventListener('close', () => {
    signal?.removeEventListener('abort', close);
    dialog.remove();
    if (trigger.isConnected && !signal?.aborted) trigger.focus();
  });
  document.body.append(dialog);
  dialog.showModal();
  signal?.addEventListener('abort', close, { once: true });
  cancel.focus();
}

export function wireSettingsPortability(body, refresh) {
  const importButton = body.querySelector('#spImportBtn');
  const fileInput = body.querySelector('#spImportFile');
  let read = 0;
  body.querySelector('#spExport').addEventListener('click', () => {
    const preferences = Object.fromEntries(SETTINGS_SCHEMA.map(({ key }) => [key, getSetting(key)]));
    downloadText(JSON.stringify(preferences, null, 2), 'sangam-settings.json', 'application/json');
    showToast({ type: 'success', title: 'Settings downloaded' });
  });
  importButton.addEventListener('click', () => fileInput.click());
  fileInput.addEventListener('change', async () => {
    const file = fileInput.files?.[0];
    if (!file) return;
    const signal = getSettingsAccount()?.signal;
    const request = ++read;
    fileInput.value = '';
    const current = () => request === read && !signal?.aborted && importButton.getClientRects().length > 0;
    try {
      if (file.size > MAX_IMPORT_BYTES) throw new Error('Choose a settings JSON file under 256 KB.');
      let values;
      try { values = JSON.parse(await file.text()); }
      catch { throw new Error('That file could not be read. Choose the sangam-settings.json file you exported from here. Nothing was changed.'); }
      if (!values || typeof values !== 'object' || Array.isArray(values)) throw new Error('That file is not a settings file. Choose the sangam-settings.json file you exported from here. Nothing was changed.');
      // RU-D: an empty {} used to read as the calm info toast
      // "No settings to change. 0 preferences will change." and a
      // my-data file without its chats key as "no Sangam settings"
      // — both name the real problem below instead.
      // RQ-E: the other Sangam files people pick here by mistake
      // used to read as "No settings to change. Skipped 4 unknown
      // values." Name the file and the one place it belongs.
      if (values.format === 'sangam-my-data'
        || (values.settings && typeof values.settings === 'object'
          && !Array.isArray(values.settings))) {
        throw new Error('That is your my-data file, not a settings file. Import it in Settings, under Make Sangam yours, with “Import your data”. Nothing was changed.');
      }
      if (values.kind === 'sangam-theme') {
        throw new Error('That is a theme file, not a settings file. Import it in Settings, under Design your Sangam, with “Import theme”. Nothing was changed.');
      }
      if (!current()) return;
      let skipped = 0;
      const changes = [];
      for (const [key, after] of Object.entries(values)) {
        const definition = DEFINITIONS.get(key);
        const outOfRange = definition?.type === 'number' &&
          (!Number.isFinite(after) || after < (definition.min ?? -Infinity) || after > (definition.max ?? Infinity));
        if (!definition || outOfRange || !validateSettingValue(key, after)) { skipped += 1; continue; }
        const before = getSetting(key);
        if (!equivalent(before, after)) changes.push({ definition, before, after });
      }
      if (changes.length) reviewImport(changes, skipped, importButton, signal, refresh);
      else if (!Object.keys(values).length
        || (skipped && skipped === Object.keys(values).length)) {
        // Nothing in the file is a Sangam setting at all — say so
        // plainly instead of implying it was read and matched.
        showToast({ type: 'error', title: 'Could not import settings',
          message: 'That file has no Sangam settings in it. Choose the sangam-settings.json file you exported from here. Nothing was changed.' });
      } else showToast({ type: 'info', title: 'No settings to change', message: importSummary(changes, skipped) });
    } catch (error) {
      if (current()) showToast({ type: 'error', title: 'Could not import settings', message: error.message });
    }
  });
}
