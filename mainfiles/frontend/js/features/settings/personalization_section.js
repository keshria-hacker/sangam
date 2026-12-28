/**
 * P8-PREF-1 Personalization — one calm page: your variables, your
 * words, folder defaults, task wording, search provider, browser
 * voice, engines, location, your own styling, and your data.
 * Plain labels first; developer depth behind "Show details".
 */
import { apiFetch, apiPost, apiPut, plainApiMessage } from '../../shared/http.js';
import { getSetting, setSetting } from '../../shared/settings_store.js';
import { showToast } from '../../shared/toast.js';
import { escapeHtml } from '../../shared/utils.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { FEATURES, GROUP_LABELS, featuresByGroup } from '../tabs/features.js';
import { getDefault } from '../../shared/settings_schema.js';

// P29-UI22: validation marks and focuses the blamed field.
function markInvalid(field) {
  if (!field) return;
  field.setAttribute('aria-invalid', 'true');
  const clear = () => field.removeAttribute('aria-invalid');
  field.addEventListener('input', clear, { once: true });
  field.addEventListener('change', clear, { once: true });
  field.focus();
}


// RI-A: only words Sangam really shows. Search/Home renames changed
// nothing anywhere (the home page is called Overview); Overview is
// the word the + menu and tab actually use.
const LABEL_WORDS = [
  ['new_chat', 'New chat'], ['settings', 'Settings'], ['send', 'Send'],
  ['overview', 'Overview'], ['chat', 'Chat'],
  ['knowledge', 'Knowledge'], ['library', 'Library'],
  ['message_sangam', 'Message Sangam…'],
];

function rowsToObject(text, splitOn) {
  const out = {};
  for (const line of String(text || '').split('\n')) {
    const idx = line.indexOf(splitOn);
    if (idx < 1) continue;
    out[line.slice(0, idx).trim()] = line.slice(idx + 1).trim();
  }
  return out;
}

export async function renderPersonalizationSection(container) {
  let data;
  try {
    const res = await apiFetch('/user/personalization');
    if (!res.ok) throw new Error(plainApiMessage(res.status));
    data = await res.json();
  } catch (err) {
    // P29-UI22: a failed load must not render blank fields — Save
    // would write the blanks over everything saved. No form, a
    // plain reason, and a retry instead.
    container.innerHTML = `<h3 class="sp-section-title">Make Sangam yours</h3>
      <p class="settings-note" role="alert">Your personalization could not be loaded (${escapeHtml(err?.message || String(err))}), so nothing was changed. Check your connection and try again.</p>
      <button type="button" class="btn-secondary" data-p-retry>Try again</button>`;
    container.querySelector('[data-p-retry]').addEventListener('click', (ev) => {
      ev.currentTarget.disabled = true;
      void renderPersonalizationSection(container);
    });
    return;
  }
  const vars = Object.entries(data.variables || {}).map(([k, v]) => `${k} = ${v}`).join('\n');
  const folders = Object.entries(data.folder_defaults || {})
    .map(([k, v]) => `${k} | ${v.model || ''} | ${v.knowledge_notebook_id ? `notebook:${v.knowledge_notebook_id} | ` : ''}${v.instructions || ''}`).join('\n');

  container.innerHTML = `
    <h3 class="sp-section-title">Make Sangam yours</h3>
    <p class="settings-note">Everything here is yours alone and can be undone.
    Nothing is shared, and location is only read when you press its button.</p>

    <h4>About you, in your prompts</h4>
    <p class="settings-note">One per line, like <code>city = Pune</code>. Use
    <code>{{city}}</code> in your account prompt or folder instructions.
    Built in: <code>{{name}}</code>, <code>{{location}}</code>, <code>{{date}}</code>.</p>
    <label class="settings-field"><span>Your variables</span>
      <textarea data-p-vars rows="4" placeholder="city = Pune&#10;role = teacher">${escapeHtml(vars)}</textarea></label>
    <label class="settings-field"><span>Try it</span>
      <input data-p-preview placeholder="I live in {{city}}"></label>
    <button type="button" class="btn-secondary" data-p-preview-btn>Preview</button>
    <p class="settings-note" data-p-preview-out aria-live="polite"></p>

    <h4>Your words for buttons</h4>
    <p class="settings-note">Rename core buttons and pages. Leave blank to keep the usual word.
    Send is the spoken name of the arrow button in chat.
    Language — all 22 scheduled languages of India, with honest coverage — is in Settings › Language;
    anything not translated yet stays English.</p>
    ${LABEL_WORDS.map(([key, word]) => `<label class="settings-field"><span>${escapeHtml(word)}</span>
      <input data-p-label="${key}" maxlength="40" placeholder="${escapeHtml(word)}"
        value="${escapeHtml((data.label_overrides || {})[key] || '')}"></label>`).join('')}

    <h4>Folder defaults</h4>
    <p class="settings-note">One folder per line: <code>Folder | model | instructions</code>,
    optionally <code>Folder | model | notebook:&lt;id&gt; | instructions</code> to attach
    that knowledge notebook to chats in the folder. A new chat in that folder
    starts with them. Order: your pick for the chat, then the folder, then your default model.</p>
    <label class="settings-field"><span>Folders</span>
      <textarea data-p-folders rows="3" placeholder="Work |  | Be brief and concrete.">${escapeHtml(folders)}</textarea></label>

    <h4>How Sangam words small tasks</h4>
    <label class="settings-field"><span>Follow-up suggestions</span>
      <textarea data-p-followup rows="2" maxlength="2000" placeholder="Empty uses the default wording">${escapeHtml(data.follow_up_prompt || '')}</textarea></label>
    <label class="settings-field"><span>Autocomplete while typing</span>
      <textarea data-p-autocomplete rows="2" maxlength="2000" placeholder="Use {{DRAFT}} for what you typed. Empty uses the default.">${escapeHtml(data.autocomplete_prompt || '')}</textarea></label>

    <p class="settings-note">Web search choices live in Settings › Research &amp; Web;
    voice choices live in Settings › Voice &amp; Output; the default image model
    lives in Settings › Models &amp; providers › All models.</p>

    <h4>My location</h4>
    <label class="settings-field"><span>Location text for {{location}}</span>
      <input data-p-location maxlength="120" placeholder="e.g. Pune, India"
        value="${escapeHtml(data.home_location || '')}"></label>
    <button type="button" class="btn-secondary" data-p-geo>Use this device's location once</button>
    <button type="button" class="btn-secondary" data-p-geo-clear>Clear location</button>
    <p class="settings-note" data-p-geo-out aria-live="polite">Stored coarse (about 1 km). Never read in the background.</p>

    <h4>Your + menu</h4>
    <p class="settings-note">The menu behind the + button at the top.
    Choose the everyday jobs named first under Start here, in your order,
    and hide features you do not use. Hidden features stay reachable from
    Pages and Ctrl+P — hiding never removes anything. Changes here apply
    right away; no Save needed.</p>
    <div data-p-picker></div>

    <details>
      <summary>Show details: your own styling (CSS)</summary>
      <p class="settings-note">For people who like to tinker. Your styling only changes
      your screen. Anything that loads, sends, or runs is removed before saving,
      and the page tells you what was removed. Turn it off any time.</p>
      <label class="settings-check"><input type="checkbox" data-p-css-on ${data.custom_css_enabled ? 'checked' : ''}>
        Use my styling</label>
      <label class="settings-field"><span>CSS</span>
        <textarea data-p-css rows="5" maxlength="20000" placeholder="body { letter-spacing: .01em; }">${escapeHtml(data.custom_css || '')}</textarea></label>
      <button type="button" class="btn-secondary" data-p-css-reset>Remove my styling</button>
      <p class="settings-note" data-p-css-out aria-live="polite"></p>
    </details>

    <p><button type="button" class="btn-primary" data-p-save>Save personalization</button></p>

    <h4>Your data</h4>
    <p class="settings-note">Download your settings and your chats as one file.
    Passwords and provider keys are never included. Importing restores
    settings and personalization only. (Export settings at the top of
    Settings copies settings only; Backups saves a copy to a folder.)</p>
    <button type="button" class="btn-secondary" data-p-export>Download my data</button>
    <label class="settings-field"><span>Import a my-data file</span>
      <input type="file" accept="application/json" data-p-import></label>
    <p class="settings-note" data-p-data-out aria-live="polite"></p>`;

  const q = (sel) => container.querySelector(sel);

  // P39-UI32-CUSTOM: Your + menu editor. Start-here order/choice and
  // hidden features are per-user settings (pickerStartHere /
  // pickerHiddenFeatures), applied by the picker in tabs.js. Every
  // change writes through setSetting at once and re-renders only
  // this block, restoring focus to the control that was used.
  const pickerEl = q('[data-p-picker]');
  const pickerIds = (key) => {
    try {
      const parsed = JSON.parse(getSetting(key) || '[]');
      return Array.isArray(parsed)
        ? [...new Set(parsed.filter((id) => FEATURES.some((f) => f.id === id)))]
        : [];
    } catch { return []; }
  };
  const featureTitle = (id) => FEATURES.find((f) => f.id === id)?.title || id;
  function renderPickerEditor(focusSel) {
    const start = pickerIds('pickerStartHere');
    const hidden = new Set(pickerIds('pickerHiddenFeatures'));
    const addable = FEATURES.filter((f) => !start.includes(f.id) && !hidden.has(f.id));
    pickerEl.innerHTML = `
      <p class="settings-note"><strong>Start here</strong> (${start.length} of 10)</p>
      ${start.length ? start.map((id, i) => `
        <div class="calendar-agenda-row">
          <span>${escapeHtml(featureTitle(id))}${hidden.has(id)
            ? ' <span class="settings-note">(hidden below, so not shown)</span>' : ''}</span>
          <span>
            <button type="button" class="btn-secondary btn-sm" data-p-picker-up="${id}"
              ${i === 0 ? 'disabled' : ''} aria-label="Move up: ${escapeHtml(featureTitle(id))}">Move up</button>
            <button type="button" class="btn-secondary btn-sm" data-p-picker-down="${id}"
              ${i === start.length - 1 ? 'disabled' : ''} aria-label="Move down: ${escapeHtml(featureTitle(id))}">Move down</button>
            <button type="button" class="btn-secondary btn-sm" data-p-picker-remove="${id}"
              aria-label="Remove ${escapeHtml(featureTitle(id))} from Start here">Remove</button>
          </span>
        </div>`).join('')
        : '<p class="settings-note">Nothing in Start here. The + menu opens with Chat and Pages.</p>'}
      <label class="settings-field"><span>Add to Start here</span>
        <select data-p-picker-add ${start.length >= 10 || !addable.length ? 'disabled' : ''}>
          ${addable.map((f) => `<option value="${f.id}">${escapeHtml(f.title)} (${escapeHtml(GROUP_LABELS[f.dest] || f.dest)})</option>`).join('')}
        </select></label>
      <button type="button" class="btn-secondary" data-p-picker-add-btn
        ${start.length >= 10 ? 'disabled title="Start here holds 10 at most — remove one first"'
          : !addable.length ? 'disabled title="Every feature is already in Start here"' : ''}>Add to Start here</button>
      ${start.length >= 10 ? '<p class="settings-note">Start here holds 10 at most, so the menu stays calm. Remove one to add another.</p>' : ''}
      <details>
        <summary>Hide features from the + menu (${hidden.size} hidden)</summary>
        ${featuresByGroup().map(({ dest, feats }) => `
          <p class="settings-note"><strong>${escapeHtml(GROUP_LABELS[dest] || dest)}</strong></p>
          ${feats.map((f) => `<label class="settings-check">
            <input type="checkbox" data-p-picker-hide="${f.id}" ${hidden.has(f.id) ? 'checked' : ''}>
            Hide ${escapeHtml(f.title)}</label>`).join('')}`).join('')}
      </details>
      <p><button type="button" class="btn-secondary" data-p-picker-reset>Reset + menu to the usual choices</button></p>`;
    const writeStart = (next, focus) => {
      setSetting('pickerStartHere', JSON.stringify(next));
      renderPickerEditor(focus);
    };
    pickerEl.querySelectorAll('[data-p-picker-up]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const next = [...start];
        const i = next.indexOf(btn.dataset.pPickerUp);
        [next[i - 1], next[i]] = [next[i], next[i - 1]];
        writeStart(next, `[data-p-picker-up="${btn.dataset.pPickerUp}"]`);
      });
    });
    pickerEl.querySelectorAll('[data-p-picker-down]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const next = [...start];
        const i = next.indexOf(btn.dataset.pPickerDown);
        [next[i + 1], next[i]] = [next[i], next[i + 1]];
        writeStart(next, `[data-p-picker-down="${btn.dataset.pPickerDown}"]`);
      });
    });
    pickerEl.querySelectorAll('[data-p-picker-remove]').forEach((btn) => {
      btn.addEventListener('click', () => {
        writeStart(start.filter((id) => id !== btn.dataset.pPickerRemove),
          '[data-p-picker-add-btn]');
      });
    });
    pickerEl.querySelector('[data-p-picker-add-btn]')?.addEventListener('click', () => {
      const pick = pickerEl.querySelector('[data-p-picker-add]')?.value;
      if (pick) writeStart([...start, pick], `[data-p-picker-remove="${pick}"]`);
    });
    pickerEl.querySelectorAll('[data-p-picker-hide]').forEach((box) => {
      box.addEventListener('change', () => {
        const next = new Set(hidden);
        if (box.checked) next.add(box.dataset.pPickerHide);
        else next.delete(box.dataset.pPickerHide);
        setSetting('pickerHiddenFeatures', JSON.stringify([...next]));
        renderPickerEditor(`[data-p-picker-hide="${box.dataset.pPickerHide}"]`);
        // Re-render closed the details; reopen so ticking several
        // features is one calm pass, focus already restored inside.
        pickerEl.querySelector('details')?.setAttribute('open', '');
      });
    });
    pickerEl.querySelector('[data-p-picker-reset]').addEventListener('click', () => {
      setSetting('pickerStartHere', getDefault('pickerStartHere'));
      setSetting('pickerHiddenFeatures', getDefault('pickerHiddenFeatures'));
      renderPickerEditor('[data-p-picker-reset]');
      showToast({ type: 'success', title: '+ menu reset to the usual choices' });
    });
    if (focusSel) pickerEl.querySelector(focusSel)?.focus();
  }
  renderPickerEditor();

  q('[data-p-preview-btn]').addEventListener('click', () => {
    // P29-UI22: the server preview renders SAVED variables, so
    // unsaved edits previewed as if they did nothing. Render what
    // is typed here, mirroring the server's rules (lowercase
    // identifier names, unknown names stay visible and are named).
    const out = q('[data-p-preview-out]');
    const typed = {};
    for (const [k, v] of Object.entries(rowsToObject(q('[data-p-vars]').value, '='))) {
      const key = k.trim().toLowerCase();
      if (/^[a-z][a-z0-9_]{0,31}$/.test(key) && !(key in typed)) typed[key] = v.slice(0, 500);
    }
    const values = {
      name: getSetting('displayName') || '',
      location: q('[data-p-location]').value.trim(),
      // RI-A: the person's own calendar day (IST after midnight is
      // already tomorrow in UTC) — the UTC date previewed yesterday.
      date: (() => { const d = new Date(); const pad = (n) => String(n).padStart(2, '0');
        return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`; })(),
      ...typed,
    };
    const missing = [];
    const rendered = (q('[data-p-preview]').value || 'Hello {{name}}')
      .replace(/\{\{\s*([a-z][a-z0-9_]*)\s*\}\}/gi, (whole, rawKey) => {
        const key = rawKey.toLowerCase();
        if (values[key]) return values[key];
        if (!missing.includes(key)) missing.push(key);
        return whole;
      });
    out.textContent = `Preview of what you typed: ${rendered}`
      + (missing.length ? `  (not set yet: ${missing.join(', ')})` : '');
  });
  q('[data-p-geo]').addEventListener('click', () => {
    const out = q('[data-p-geo-out]');
    if (!navigator.geolocation) { out.textContent = 'This browser has no location.'; return; }
    out.textContent = 'Asking your browser…';
    navigator.geolocation.getCurrentPosition((pos) => {
      const lat = pos.coords.latitude.toFixed(2);
      const lon = pos.coords.longitude.toFixed(2);
      q('[data-p-location]').value = `${lat}, ${lon}`;
      out.textContent = 'Coarse location filled in. Press Save to keep it.';
    }, () => { out.textContent = 'Location was not shared. Nothing changed.'; },
    { timeout: 10000, maximumAge: 600000 });
  });
  q('[data-p-geo-clear]').addEventListener('click', () => {
    q('[data-p-location]').value = '';
    q('[data-p-geo-out]').textContent = 'Cleared. Press Save to keep it cleared.';
  });
  q('[data-p-css-reset]').addEventListener('click', () => {
    q('[data-p-css]').value = '';
    q('[data-p-css-on]').checked = false;
    q('[data-p-css-out]').textContent = 'Styling cleared. Press Save to apply.';
  });
  q('[data-p-save]').addEventListener('click', async (ev) => {
    const saveBtn = ev.currentTarget;
    if (saveBtn.disabled) return;
    // Lines that cannot be read used to vanish silently on save
    // (and duplicates silently overwrote). Name them, mark the
    // box, and save nothing until they are fixed or removed.
    const badVarLines = [];
    const seenVars = new Set();
    q('[data-p-vars]').value.split('\n').forEach((line, i) => {
      if (!line.trim()) return;
      const idx = line.indexOf('=');
      const name = idx > 0 ? line.slice(0, idx).trim().toLowerCase() : '';
      if (!/^[a-z][a-z0-9_]{0,31}$/.test(name) || seenVars.has(name)) badVarLines.push(i + 1);
      else seenVars.add(name);
    });
    if (badVarLines.length || seenVars.size > 32) {
      showToast({ type: 'error', title: 'Not saved', message: badVarLines.length
        ? `${badVarLines.length === 1 ? 'Variable line' : 'Variable lines'} ${badVarLines.join(', ')} could not be read — use one name = value per line, each name once.`
        : 'At most 32 variables can be saved. Remove some lines first.' });
      markInvalid(q('[data-p-vars]'));
      return;
    }
    const badFolderLines = [];
    const seenFolders = new Set();
    q('[data-p-folders]').value.split('\n').forEach((line, i) => {
      if (!line.trim()) return;
      const name = line.split('|')[0].trim();
      if (!name || !line.includes('|') || seenFolders.has(name)) badFolderLines.push(i + 1);
      else seenFolders.add(name);
    });
    if (badFolderLines.length || seenFolders.size > 32) {
      showToast({ type: 'error', title: 'Not saved', message: badFolderLines.length
        ? `${badFolderLines.length === 1 ? 'Folder line' : 'Folder lines'} ${badFolderLines.join(', ')} could not be read — use Folder | model | instructions, each folder once.`
        : 'At most 32 folders can be saved. Remove some lines first.' });
      markInvalid(q('[data-p-folders]'));
      return;
    }
    saveBtn.disabled = true;
    const labels = {};
    container.querySelectorAll('[data-p-label]').forEach((input) => {
      if (input.value.trim()) labels[input.dataset.pLabel] = input.value.trim();
    });
    const folderDefaults = {};
    for (const line of q('[data-p-folders]').value.split('\n')) {
      const [name, model, ...rest] = line.split('|').map((x) => x.trim());
      let notebook = '';
      if (rest[0]?.startsWith('notebook:')) notebook = rest.shift().slice(9).trim();
      if (name) folderDefaults[name] = { model: model || '', instructions: rest.join('|'),
        ...(notebook ? { knowledge_notebook_id: notebook } : {}) };
    }
    try {
      const res = await apiPut('/user/personalization', {
          variables: rowsToObject(q('[data-p-vars]').value, '='),
          label_overrides: labels,
          folder_defaults: folderDefaults,
          custom_css: q('[data-p-css]').value,
          custom_css_enabled: q('[data-p-css-on]').checked,
          follow_up_prompt: q('[data-p-followup]').value,
          autocomplete_prompt: q('[data-p-autocomplete]').value,
          // P51B84-SETTINGS: web-search provider, browser voice and
          // default image model are edited in their own categories
          // now; omitting them here leaves them unchanged.
          geolocation_enabled: Boolean(q('[data-p-location]').value.trim()),
          home_location: q('[data-p-location]').value,
      });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(plainApiMessage(res.status, body.detail));
      // Mirror into the settings store so the app applies it live.
      setSetting('userVariables', JSON.stringify(body.variables || {}));
      setSetting('labelOverrides', JSON.stringify(body.label_overrides || {}));
      setSetting('folderDefaults', JSON.stringify(body.folder_defaults || {}));
      setSetting('customCss', body.custom_css || '');
      setSetting('customCssEnabled', Boolean(body.custom_css_enabled));
      setSetting('homeLocation', body.home_location || '');
      setSetting('followUpPrompt', body.follow_up_prompt || '');
      setSetting('autocompletePrompt', body.autocomplete_prompt || '');
      if (body.css_removed?.length) {
        q('[data-p-css-out]').textContent =
          `Saved. Removed from your CSS (it can load/send/run): ${body.css_removed.join(', ')}`;
      }
      showToast({ type: 'success', title: 'Personalization saved' });
    } catch (err) {
      showToast({ type: 'error', title: 'Not saved', message: err.message });
    } finally { saveBtn.disabled = false; }
  });
  q('[data-p-export]').addEventListener('click', async (ev) => {
    const btn = ev.currentTarget;
    if (btn.disabled) return;
    btn.disabled = true;
    const out = q('[data-p-data-out]');
    // P51B105-D: plain states — a successful download used to say
    // nothing (and leave any old error standing), so the owner
    // could not tell whether the file was saved.
    out.textContent = 'Preparing your download…';
    try {
      const res = await apiFetch('/user/data-export');
      if (!res.ok) throw new Error(plainApiMessage(res.status));
      const blob = await res.blob();
      if (!blob.size) throw new Error('Sangam sent an empty file.');
      // RAY-D: a 200 error page saved as sangam-my-data.json
      // and reported downloaded (genuine JSON keeps its file).
      if (blob.type.startsWith('text/html')
          || /\+json(;|$)/.test(blob.type)
          || blob.type.startsWith('application/problem+json')
          || blob.type.startsWith('application/problem+xml')
          || blob.type.startsWith('application/xhtml+xml')
          || blob.type.startsWith('application/xml')
          || blob.type.startsWith('text/xml')
          || /\+xml(;|$)/.test(blob.type)) {
        throw new Error('Your data came back as an error page. Sign in again, then retry.');
      }
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = 'sangam-my-data.json';
      a.click();
      URL.revokeObjectURL(a.href);
      out.textContent = 'Downloaded sangam-my-data.json — your settings and chats, '
        + 'with no passwords or provider keys. Keep it somewhere safe.';
    } catch (err) {
      out.textContent = `Download failed: ${err.message} Nothing was downloaded.`;
    } finally { btn.disabled = false; }
  });
  let importingData = false;
  q('[data-p-import]').addEventListener('change', async (e) => {
    const file = e.target.files?.[0];
    // Reset at once so re-picking the same file fires change again.
    e.target.value = '';
    const out = q('[data-p-data-out]');
    if (!file || importingData) return;
    // P51B105-D: read and check the file BEFORE asking to replace
    // anything. A wrong file (theme, chat export, not JSON) used
    // to be confirmed first, then either fail with a raw parser
    // message or "succeed" with “Restored: nothing”.
    const notMyData = 'That file is not a Sangam my-data file. Choose the '
      + 'sangam-my-data.json file you downloaded here. Nothing was changed.';
    if (!file.size || file.size > 32 * 1024 * 1024) {
      out.textContent = 'Choose a my-data file up to 32 MB. Nothing was changed.';
      return;
    }
    let parsed = null;
    try { parsed = JSON.parse(await file.text()); } catch { parsed = null; }
    const settings = (parsed && typeof parsed === 'object' && !Array.isArray(parsed)
      && (parsed.format === undefined || parsed.format === 'sangam-my-data')
      && parsed.settings && typeof parsed.settings === 'object'
      && !Array.isArray(parsed.settings)) ? parsed.settings : null;
    if (!settings) { out.textContent = notMyData; return; }
    if (typeof parsed.version === 'number' && parsed.version > 1) {
      out.textContent = 'That file was made by a newer Sangam. Update '
        + 'Sangam first, then import it. Nothing was changed.';
      return;
    }
    const count = Object.keys(settings).length;
    if (!count) {
      // RY-D: a fresh account's own my-data file has empty
      // settings (defaults are not stored), so importing the
      // file Sangam just made read as a refusal. Say what the
      // file really holds and where its chats go.
      const chatCount = Array.isArray(parsed.chats) ? parsed.chats.length : 0;
      out.textContent = chatCount
        ? `That file has no settings to restore, but it holds ${chatCount} `
          + `chat${chatCount === 1 ? '' : 's'}. Bring those back with `
          + '“Import conversations” in the chat sidebar. Nothing was changed here.'
        : 'That file has no settings to restore — it is a Sangam my-data '
          + 'file, but no settings or chats were saved in it yet. '
          + 'Nothing was changed.';
      return;
    }
    // Import replaces current settings — ask first, plainly.
    const ok = await showConfirmDialog({
      title: 'Import this file?',
      message: `Restore the settings in “${file.name}” (${count} setting${count === 1 ? '' : 's'} in the file)? The settings Sangam can restore will overwrite yours; chats are not changed.`,
      confirmLabel: 'Replace my settings', danger: false,
    });
    if (!ok) { out.textContent = 'Import cancelled. Nothing was changed.'; return; }
    importingData = true;
    out.textContent = 'Restoring your settings…';
    try {
      const res = await apiPost('/user/data-import', { settings });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(plainApiMessage(res.status, body.detail));
      const applied = Array.isArray(body.applied) ? body.applied : [];
      const skipped = Array.isArray(body.skipped) ? body.skipped : [];
      // P51B120-D: plain counts, not raw setting names
      // ("Restored 3 settings: displayName, pinnedModels…").
      out.textContent = applied.length
        ? `Restored ${applied.length} setting${applied.length === 1 ? '' : 's'}.`
          + (skipped.length
            ? ` ${skipped.length} setting${skipped.length === 1 ? '' : 's'} in the file could not be restored here and ${skipped.length === 1 ? 'was' : 'were'} skipped.`
            : '')
        : 'Nothing was restored — none of the settings in that file can be '
          + 'imported here. Your current settings are unchanged.';
    } catch (err) {
      // A plain refusal already says nothing was changed.
      out.textContent = /nothing was changed/i.test(err.message)
        ? err.message : `Import failed: ${err.message}`;
    } finally { importingData = false; }
  });
}
