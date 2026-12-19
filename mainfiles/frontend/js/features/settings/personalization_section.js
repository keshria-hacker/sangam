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
import { speechLocale } from '../../shared/i18n.js';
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


const LABEL_WORDS = [
  ['new_chat', 'New chat'], ['settings', 'Settings'], ['send', 'Send'],
  ['search', 'Search'], ['home', 'Home'], ['chat', 'Chat'],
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
    container.innerHTML = `<h3>Make Sangam yours</h3>
      <p class="settings-note" role="alert">Your personalization could not be loaded (${escapeHtml(err?.message || String(err))}), so nothing was changed. Check your connection and try again.</p>
      <button type="button" class="btn-secondary" data-p-retry>Try again</button>`;
    container.querySelector('[data-p-retry]').addEventListener('click', (ev) => {
      ev.currentTarget.disabled = true;
      void renderPersonalizationSection(container);
    });
    return;
  }
  let search = { providers: [], choice: 'auto', effective: '', note: '' };
  let searchFailed = false;
  try {
    const res = await apiFetch('/websearch/providers');
    if (!res.ok) throw new Error(plainApiMessage(res.status));
    search = await res.json();
  } catch { searchFailed = true; }
  const vars = Object.entries(data.variables || {}).map(([k, v]) => `${k} = ${v}`).join('\n');
  const folders = Object.entries(data.folder_defaults || {})
    .map(([k, v]) => `${k} | ${v.model || ''} | ${v.knowledge_notebook_id ? `notebook:${v.knowledge_notebook_id} | ` : ''}${v.instructions || ''}`).join('\n');
  const sttReady = Boolean(window.SpeechRecognition || window.webkitSpeechRecognition);
  const ttsReady = 'speechSynthesis' in window;

  container.innerHTML = `
    <h3>Make Sangam yours</h3>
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
    <p class="settings-note">Rename core buttons. Leave blank to keep the usual word.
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

    <h4>Web search</h4>
    <label class="settings-field"><span>Search provider</span>
      <select data-p-search ${searchFailed ? 'disabled aria-describedby="p-search-failed"' : ''}>
        ${searchFailed ? `<option value="${escapeHtml(data.web_search_provider || 'auto')}" selected>${escapeHtml(data.web_search_provider || 'auto')} (saved choice)</option>` : ''}
        <option value="auto" ${search.choice === 'auto' ? 'selected' : ''}>Automatic (${escapeHtml(search.configured || 'duckduckgo')})</option>
        ${(search.providers || []).map((p) => `<option value="${escapeHtml(p.id)}"
          ${search.choice === p.id ? 'selected' : ''} ${p.ready ? '' : 'disabled'}>
          ${escapeHtml(p.label)}${p.ready ? '' : ' — not set up on this Sangam'}</option>`).join('')}
      </select></label>
    ${searchFailed ? '<p class="settings-note" id="p-search-failed">Search providers could not be loaded, so this choice is locked for now — saving will not change it.</p>' : ''}
    ${search.note ? `<p class="settings-note">${escapeHtml(search.note)}</p>` : ''}

    <h4>Voice in this browser</h4>
    <p class="settings-note">Simple speak-and-listen using your browser.
    This is not a live voice conversation.</p>
    <label class="settings-check"><input type="checkbox" data-p-stt ${data.browser_voice_input ? 'checked' : ''}>
      Voice typing ${sttReady ? '' : '(this browser does not offer it)'}</label>
    <label class="settings-check"><input type="checkbox" data-p-tts ${data.browser_voice_output ? 'checked' : ''}>
      Read replies aloud ${ttsReady ? '' : '(this browser does not offer it)'}</label>
    <button type="button" class="btn-secondary" data-p-tts-test ${ttsReady ? '' : 'disabled title="This browser does not offer reading aloud"'}>Hear a test sentence</button>
    <button type="button" class="btn-secondary" data-p-stt-test ${sttReady ? '' : 'disabled title="This browser does not offer voice typing"'}>Try voice typing</button>
    <p class="settings-note" data-p-voice-out aria-live="polite"></p>

    <h4>Engines</h4>
    <label class="settings-field"><span>Default image model</span>
      <input data-p-image-model maxlength="200" placeholder="Empty uses the image studio default"
        value="${escapeHtml(data.default_image_model || '')}"></label>
    <label class="settings-field"><span>Voice engine address (your own server)</span>
      <input data-p-voice-engine maxlength="300" placeholder="http://127.0.0.1:…"
        value="${escapeHtml(getSetting('voiceEngineBaseUrl') || '')}"></label>
    <p class="settings-note">More voice choices live in Voice settings; image making lives in Create.</p>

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
    settings and personalization only.</p>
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
      date: new Date().toISOString().slice(0, 10),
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
  q('[data-p-tts-test]').addEventListener('click', () => {
    window.speechSynthesis.cancel();
    window.speechSynthesis.speak(new SpeechSynthesisUtterance('Hello from Sangam. This is your browser reading aloud.'));
  });
  q('[data-p-stt-test]').addEventListener('click', () => {
    const Rec = window.SpeechRecognition || window.webkitSpeechRecognition;
    const out = q('[data-p-voice-out]');
    if (!Rec) { out.textContent = 'This browser does not offer voice typing.'; return; }
    const rec = new Rec();
    rec.lang = speechLocale(getSetting('language') || 'en');
    out.textContent = 'Listening… speak now.';
    rec.onresult = (e) => { out.textContent = `Heard: ${e.results[0][0].transcript}`; };
    rec.onerror = (e) => { out.textContent = `Voice typing stopped: ${e.error}. Nothing was saved.`; };
    rec.start();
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
          // A failed provider load locks the select; omit the
          // field so Save cannot reset the saved choice.
          ...(searchFailed ? {} : { web_search_provider: q('[data-p-search]').value }),
          browser_voice_input: q('[data-p-stt]').checked,
          browser_voice_output: q('[data-p-tts]').checked,
          geolocation_enabled: Boolean(q('[data-p-location]').value.trim()),
          home_location: q('[data-p-location]').value,
          default_image_model: q('[data-p-image-model]').value,
      });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(plainApiMessage(res.status, body.detail));
      // Mirror into the settings store so the app applies it live.
      setSetting('userVariables', JSON.stringify(body.variables || {}));
      setSetting('labelOverrides', JSON.stringify(body.label_overrides || {}));
      setSetting('folderDefaults', JSON.stringify(body.folder_defaults || {}));
      setSetting('customCss', body.custom_css || '');
      setSetting('customCssEnabled', Boolean(body.custom_css_enabled));
      setSetting('webSearchProvider', body.web_search_provider || 'auto');
      setSetting('homeLocation', body.home_location || '');
      setSetting('voiceEngineBaseUrl', q('[data-p-voice-engine]').value.trim());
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
    if (ev.currentTarget.disabled) return;
    ev.currentTarget.disabled = true;
    try {
      const res = await apiFetch('/user/data-export');
      if (!res.ok) throw new Error(plainApiMessage(res.status));
      const blob = await res.blob();
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = 'sangam-my-data.json';
      a.click();
      URL.revokeObjectURL(a.href);
    } catch (err) { q('[data-p-data-out]').textContent = err.message; }
    finally { ev.currentTarget.disabled = false; }
  });
  q('[data-p-import]').addEventListener('change', async (e) => {
    const file = e.target.files?.[0];
    // Reset at once so re-picking the same file fires change again.
    e.target.value = '';
    const out = q('[data-p-data-out]');
    if (!file) return;
    // Import replaces current settings — ask first, plainly.
    const ok = await showConfirmDialog({
      title: 'Import this file?',
      message: `Replace your current settings with the ones in “${file.name}”? Settings in the file overwrite yours; chats are not changed.`,
      confirmLabel: 'Replace my settings', danger: false,
    });
    if (!ok) { out.textContent = 'Import cancelled. Nothing was changed.'; return; }
    try {
      const parsed = JSON.parse(await file.text());
      const res = await apiPost('/user/data-import', { settings: parsed.settings || {} });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(plainApiMessage(res.status, body.detail));
      out.textContent = `Restored: ${body.applied.join(', ') || 'nothing'}`
        + (body.skipped?.length ? `. Skipped (not importable): ${body.skipped.join(', ')}` : '');
    } catch (err) { out.textContent = `Import failed: ${err.message}`; }
  });
}
