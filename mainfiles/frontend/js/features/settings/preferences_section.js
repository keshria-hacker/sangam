/**
 * P7-11b settings depth: profile editor, change password,
 * default/pinned models, retrieval tuning panel with live preview.
 * Values persist through the typed settings store / profile API.
 */
import { apiDelete, apiFetch, apiPost, apiPostForm, apiPut, plainApiMessage } from '../../shared/http.js';
import { getSetting, initSettingsAccount, setSetting } from '../../shared/settings_store.js';
import { STORAGE_KEYS } from '../../shared/constants.js';
import { showToast } from '../../shared/toast.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { escapeHtml, plural, prefersReducedMotion } from '../../shared/utils.js';
import { getChats, getModels } from '../../core/state.js';
import { getProviderInfo } from '../models/models.js';
import { getApiBaseUrl } from '../../shared/http.js';
import { hasSavedDraftsForLogout } from '../chat/draft_recovery.js';


function markInvalid(field) {
  if (!field) return;
  field.setAttribute('aria-invalid', 'true');
  const clear = () => field.removeAttribute('aria-invalid');
  field.addEventListener('input', clear, { once: true });
  field.addEventListener('change', clear, { once: true });
  field.focus();
}

function field(label, inputHtml) {
  return `<label class="settings-field"><span>${escapeHtml(label)}</span>${inputHtml}</label>`;
}

export async function renderProfileSection(container, preserved = null) {
  let profile;
  try {
    const res = await apiFetch('/user/profile');
    if (!res.ok) throw new Error(plainApiMessage(res.status));
    profile = await res.json();
  } catch (err) {
    // P29-UI22: a failed load must not render blank fields — Save
    // would write the blanks over the real profile. Say so, offer
    // a retry, and show no form at all.
    container.innerHTML = `<h3 class="sp-section-title">Profile &amp; password</h3>
      <p class="settings-note" role="alert">Your profile could not be loaded (${escapeHtml(err?.message || String(err))}), so nothing was changed. Check your connection and try again.</p>
      <button type="button" class="btn-secondary" data-profile-retry>Try again</button>`;
    container.querySelector('[data-profile-retry]').addEventListener('click', (ev) => {
      ev.currentTarget.disabled = true;
      void renderProfileSection(container, preserved);
    });
    return;
  }
  const avatarText = preserved?.profileAvatar
    ?? (profile.profileAvatar === 'photo' ? '' : profile.profileAvatar || '');
  const previewInner = profile.profileAvatar === 'photo'
    ? `<img src="${escapeHtml(getApiBaseUrl())}/user/profile/avatar" alt="">`
    : escapeHtml(avatarText || (profile.displayName || profile.username || '?').slice(0, 1).toUpperCase());
  container.innerHTML = `
    <h3 class="sp-section-title">Profile &amp; password</h3>
    <nav class="sp-jump-links" aria-label="In this section">
      <button type="button" class="btn-secondary btn-sm" data-profile-jump="sp-change-password" aria-label="Go to Change password">Change password</button>
      <button type="button" class="btn-secondary btn-sm" data-profile-jump="sp-sign-out" aria-label="Go to Sign out">Sign out</button>
      <button type="button" class="btn-secondary btn-sm" data-profile-jump="sp-delete-account" aria-label="Go to Delete account">Delete account</button>
    </nav>
    <div class="sp-profile-head">
      <span class="sp-profile-avatar" data-avatar-preview aria-hidden="true">${previewInner}</span>
      <p class="settings-note">Signed in as <strong>${escapeHtml(profile.username || '')}</strong>.<br>
      Your display name and avatar appear on your messages.</p>
    </div>
    <div class="sp-profile-grid">
    ${field('Display name', `<input data-profile-name maxlength="80" autocomplete="name" value="${escapeHtml(preserved?.displayName ?? profile.displayName ?? '')}" placeholder="Your name">`)}
    ${field('Avatar (emoji or initials)', `<input data-profile-avatar maxlength="8" value="${escapeHtml(avatarText)}" placeholder="🙂">`)}
    </div>
    ${field('Avatar photo', `<input type="file" data-avatar-photo accept="image/png,image/jpeg,image/gif,image/webp" aria-describedby="sp-avatar-note">`)}
    <p class="settings-note" id="sp-avatar-note" data-avatar-status role="status">${profile.profileAvatar === 'photo'
      ? 'A photo is your avatar. Upload another to replace it, or remove it to go back to emoji/initials.'
      : 'Or upload a photo (PNG, JPEG, GIF or WebP, up to 2 MB). It is only shown to you.'}</p>
    ${profile.profileAvatar === 'photo' ? '<button type="button" class="btn-secondary" data-avatar-remove>Remove photo</button>' : ''}
    ${field('Bio', `<textarea data-profile-bio rows="3" maxlength="500" placeholder="A short line about you">${escapeHtml(preserved?.profileBio ?? profile.profileBio ?? '')}</textarea>`)}
    <div class="sp-form-actions"><button type="button" class="btn-primary" data-profile-save>Save profile</button></div>
    <h3 class="sp-subhead" id="sp-change-password" tabindex="-1">Change password</h3>
    <p class="settings-note">Changing your password signs out every other session, unpairs phones and revokes API tokens.</p>
    <div class="sp-profile-grid">
    ${field('Current password *', '<input type="password" data-pw-current autocomplete="current-password" aria-required="true">')}
    ${field('New password *', '<input type="password" data-pw-new autocomplete="new-password" aria-describedby="sp-pw-note" aria-required="true">')}
    ${field('New password again *', '<input type="password" data-pw-confirm autocomplete="new-password" aria-required="true">')}
    </div>
    <p class="settings-note" id="sp-pw-note">10+ characters, with uppercase, lowercase, and a digit. Type the new password twice so a typing mistake cannot lock you out.</p>
    <div class="sp-form-actions"><button type="button" class="btn-secondary" data-pw-save>Change password</button></div>
    <p class="settings-note">Your default and pinned models live in Settings › Models &amp; providers › All models.</p>
    <h3 class="sp-subhead" id="sp-sign-out" tabindex="-1">Sign out</h3>
    <p class="settings-note">Sign out of Sangam on this device. Your chats and settings stay saved.</p>
    <div class="sp-form-actions"><button type="button" class="btn-secondary" data-profile-signout>Sign out</button></div>
    <h3 class="sp-subhead" id="sp-delete-account" tabindex="-1">Delete account</h3>
    <p class="settings-note" role="note"><strong>This cannot be undone.</strong>
    Deleting your account permanently deletes your chats, settings, provider keys,
    API tokens, paired phones and the other data this account owns, and signs you
    out everywhere. Backups or exports you made yourself are not deleted.
    Consider exporting your data first (Settings › Make Sangam yours).</p>
    <div class="sp-profile-grid">
    ${field('Your password *', '<input type="password" data-delete-account-password autocomplete="current-password" aria-required="true">')}
    ${field(`Type your username (${profile.username || ''}) to confirm *`, '<input data-delete-account-confirm autocomplete="off" autocapitalize="none" spellcheck="false" aria-required="true">')}
    </div>
    <p class="settings-note" data-delete-account-status role="status"></p>
    <div class="sp-form-actions"><button type="button" class="btn-danger" data-delete-account disabled>Delete my account permanently</button></div>
`;
  // RAD-B: Show/Hide on every password box here too (sign-in got
  // it in RAC-B; changing/deleting stayed blind typing, twice).
  container.querySelectorAll('input[type="password"]').forEach((input) => {
    const wrap = document.createElement('span');
    wrap.className = 'auth-pw-wrap';
    input.replaceWith(wrap);
    wrap.append(input);
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'auth-pw-toggle';
    btn.textContent = 'Show';
    btn.setAttribute('aria-label', 'Show password');
    btn.setAttribute('aria-pressed', 'false');
    btn.addEventListener('click', () => {
      const show = input.type === 'password';
      input.type = show ? 'text' : 'password';
      btn.textContent = show ? 'Hide' : 'Show';
      btn.setAttribute('aria-label', show ? 'Hide password' : 'Show password');
      btn.setAttribute('aria-pressed', String(show));
      input.focus({ preventScroll: true });
    });
    wrap.append(btn);
    // RAQ-B: Caps Lock hint here too (sign-in got it in
    // RAF-B) — changing/deleting typed capitals silently.
    const capsNote = document.createElement('p');
    capsNote.className = 'auth-note hidden';
    capsNote.setAttribute('role', 'status');
    capsNote.textContent = 'Caps Lock is on — letters you type '
      + 'will be capitals, so the password may not match.';
    wrap.after(capsNote);
    const paintCaps = (event) => {
      const on = Boolean(event.getModifierState?.('CapsLock'));
      capsNote.classList.toggle('hidden', !on);
    };
    input.addEventListener('keydown', paintCaps);
    input.addEventListener('keyup', paintCaps);
    input.addEventListener('blur',
      () => capsNote.classList.add('hidden'));
  });
  // Avatar upload/remove re-renders this section; carry unsaved
  // name/avatar/bio edits across so they are not silently lost.
  const preserveProfileEdits = () => ({
    displayName: container.querySelector('[data-profile-name]')?.value ?? '',
    profileAvatar: container.querySelector('[data-profile-avatar]')?.value ?? '',
    profileBio: container.querySelector('[data-profile-bio]')?.value ?? '',
  });
  container.querySelectorAll('[data-profile-jump]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const target = container.querySelector(`#${btn.dataset.profileJump}`);
      target?.scrollIntoView({ block: 'start',
        behavior: prefersReducedMotion() ? 'auto' : 'smooth' });
      target?.focus({ preventScroll: true });
    });
  });
  container.querySelector('[data-profile-save]').addEventListener('click', async (ev) => {
    const btn = ev.currentTarget;
    if (btn.disabled) return;
    btn.disabled = true;
    try {
      // P51B110-C: apiFetch with a JSON body but no Content-Type
      // made every profile save fail with 422 (measured); apiPut
      // sends the header. The button is captured above because
      // ev.currentTarget is null after the first await.
      const sent = {
        displayName: container.querySelector('[data-profile-name]').value,
        profileAvatar: container.querySelector('[data-profile-avatar]').value,
        profileBio: container.querySelector('[data-profile-bio]').value,
      };
      const res = await apiPut('/user/profile', sent);
      if (!res.ok) throw new Error(plainApiMessage(res.status));
      const saved = await res.json();
      setSetting('displayName', saved.displayName);
      setSetting('profileAvatar', saved.profileAvatar);
      setSetting('profileBio', saved.profileBio);
      showToast({ type: 'success', title: 'Profile saved' });
      // P51B125-C: show what was actually saved (the server trims
      // spaces) — but never overwrite words typed during the save.
      for (const [key, sel] of [['displayName', '[data-profile-name]'],
          ['profileAvatar', '[data-profile-avatar]'],
          ['profileBio', '[data-profile-bio]']]) {
        const el = container.querySelector(sel);
        if (el && el.value === sent[key] && saved[key] != null
            && saved[key] !== 'photo') el.value = saved[key];
      }
    } catch (err) { showToast({ type: 'error', title: 'Profile not saved', message: err.message }); }
    finally { btn.disabled = false; }
  });
  container.querySelector('[data-avatar-photo]').addEventListener('change', async (e) => {
    const file = e.target.files?.[0];
    // Reset at once: re-picking the same file (e.g. after a failure)
    // must fire change again instead of doing nothing.
    e.target.value = '';
    if (!file) return;
    const status = container.querySelector('[data-avatar-status]');
    if (!['image/png', 'image/jpeg', 'image/gif', 'image/webp'].includes(file.type)) {
      status.textContent = 'That file is not a PNG, JPEG, GIF or WebP image. Nothing was changed.';
      markInvalid(e.target);
      return;
    }
    if (file.size > 2 * 1024 * 1024) {
      status.textContent = 'That photo is over 2 MB. Pick a smaller one — nothing was changed.';
      markInvalid(e.target);
      return;
    }
    const edits = preserveProfileEdits();
    const form = new FormData();
    form.append('file', file);
    try {
      await apiPostForm('/user/profile/avatar', form);
      setSetting('profileAvatar', 'photo');
      showToast({ type: 'success', title: 'Avatar photo saved' });
      await renderProfileSection(container, edits);
      container.querySelector('[data-avatar-photo]')?.focus();
    } catch (err) {
      showToast({ type: 'error', title: 'Photo not saved', message: err.message });
    }
  });
  container.querySelector('[data-avatar-remove]')?.addEventListener('click', async (ev) => {
    const btn = ev.currentTarget;
    if (btn.disabled) return;
    btn.disabled = true;
    const edits = preserveProfileEdits();
    try {
      await apiDelete('/user/profile/avatar');
      setSetting('profileAvatar', '');
      showToast({ type: 'success', title: 'Avatar photo removed' });
      await renderProfileSection(container, edits);
      container.querySelector('[data-avatar-photo]')?.focus();
    } catch (err) {
      showToast({ type: 'error', title: 'Photo not removed', message: err.message });
      btn.disabled = false;
    }
  });
  container.querySelector('[data-pw-save]').addEventListener('click', async (ev) => {
    const btn = ev.currentTarget;
    if (btn.disabled) return;
    const currentPw = container.querySelector('[data-pw-current]');
    const newPw = container.querySelector('[data-pw-new]');
    if (!currentPw.value || !newPw.value) {
      showToast({ type: 'error', title: 'Password not changed',
        message: 'Enter your current password and a new password first.' });
      markInvalid(currentPw.value ? newPw : currentPw);
      return;
    }
    // RAI-B: invisible-inside / wrapped paste traps like edge space.
    if (/[\u200b-\u200d\ufeff\u2060\u00ad\u200e\u200f\u202a-\u202e\u2066-\u2069\u00a0\u2009\u200a\u202f\u205f\u3000\t\n\r\x00\x07\x1b\x7f]/.test(newPw.value)
        || /^(\*\*|__|~~)[\s\S]+(\*\*|__|~~)$/.test(newPw.value)
        || (newPw.value.length >= 2
          && ({ '"': '"', "'": "'", '`': '`', '\u201c': '\u201d',
                '\u2018': '\u2019', '(': ')', '[': ']', '{': '}',
                '<': '>', '*': '*', '_': '_' })[newPw.value[0]]
            === newPw.value[newPw.value.length - 1])) {
      showToast({ type: 'error', title: 'Password not changed',
        message: 'Your new password has an invisible character in '
          + 'it, or looks wrapped in quotes from copying it. '
          + 'Type it by hand and try again.' });
      markInvalid(newPw);
      return;
    }
    // RAH-B: a pasted edge space would trap the new password.
    if (newPw.value !== newPw.value.trim()) {
      showToast({ type: 'error', title: 'Password not changed',
        message: 'Your new password starts or ends with a space. '
          + 'That space is easy to miss when you sign in later — '
          + 'remove it and try again.' });
      markInvalid(newPw);
      return;
    }
    const confirmPw = container.querySelector('[data-pw-confirm]');
    if (confirmPw && confirmPw.value !== newPw.value) {
      showToast({ type: 'error', title: 'Password not changed',
        message: 'The two new passwords do not match. Type them again.' });
      markInvalid(confirmPw);
      return;
    }
    btn.disabled = true;
    try {
      const res = await apiPost('/auth/change-password', {
        current_password: container.querySelector('[data-pw-current]').value,
        new_password: container.querySelector('[data-pw-new]').value,
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(plainApiMessage(res.status, data.detail));
      container.querySelector('[data-pw-current]').value = '';
      container.querySelector('[data-pw-new]').value = '';
      const confirmEl = container.querySelector('[data-pw-confirm]');
      if (confirmEl) confirmEl.value = '';
      showToast({ type: 'success', title: 'Password changed',
        message: `${plural(data.other_sessions_revoked, 'other session')} signed out; `
          + 'paired devices and API tokens were revoked — re-pair your phone '
          + 'and re-create tokens you still need.' });
    } catch (err) { showToast({ type: 'error', title: 'Password not changed', message: err.message }); }
    finally { btn.disabled = false; }
  });
  // P51B88-C: sign out also lives here — settings search for
  // "logout"/"sign out" used to dead-end (it was only in the
  // profile popup). Same confirm words as the popup.
  container.querySelector('[data-profile-signout]').addEventListener('click', async () => {
    const approved = await showConfirmDialog({
      title: 'Sign out?',
      // RAC-B: same draft warning as the profile popup.
      message: 'You will need to sign in again to use Sangam on this device.'
        + (document.getElementById('messageInput')?.value.trim()
          ? ' Your unsent message in the box will be cleared.'
          : hasSavedDraftsForLogout()
            ? ' Your unsent saved message(s) will be cleared.' : ''),
      confirmLabel: 'Sign out',
      danger: false,
    });
    if (!approved) return;
    const { logout } = await import('../auth/auth.js');
    await logout();
  });
  // Defect 13: delete account. The button stays disabled until the
  // password is typed and the username matches exactly; a danger
  // confirm (approval style) is the last step. The server checks
  // both again -- this gating is only to prevent accidents.
  const deleteBtn = container.querySelector('[data-delete-account]');
  const deletePw = container.querySelector('[data-delete-account-password]');
  const deleteConfirm = container.querySelector('[data-delete-account-confirm]');
  const deleteStatus = container.querySelector('[data-delete-account-status]');
  const syncDeleteBtn = () => {
    // A disabled danger button must say why it is disabled, in
    // plain words, instead of leaving the person guessing.
    const username = profile.username || '';
    const ready = Boolean(username && deletePw.value
      && deleteConfirm.value.trim() === username);
    deleteBtn.disabled = !ready;
    deleteStatus.textContent = ready
      ? 'Ready. Pressing the button asks one last time before anything is deleted.'
      : !deletePw.value && !deleteConfirm.value
        ? 'Enter your password and type your username to enable the delete button.'
        : !deletePw.value
          ? 'Enter your password to enable the delete button.'
          : deleteConfirm.value.trim() !== username
            ? 'The username does not match yet. Type it exactly as shown above.'
            : '';
  };
  deletePw.addEventListener('input', syncDeleteBtn);
  deleteConfirm.addEventListener('input', syncDeleteBtn);
  syncDeleteBtn();
  deleteBtn.addEventListener('click', async () => {
    if (deleteBtn.disabled) return;
    const approved = await showConfirmDialog({
      title: 'Delete your account permanently?',
      message: 'Your chats, settings, keys, tokens and paired phones '
        + 'will be deleted and cannot be brought back. '
        + 'This is the last step.',
      confirmLabel: 'Delete my account',
      danger: true,
    });
    if (!approved) return;
    deleteBtn.disabled = true;
    deleteStatus.textContent = 'Deleting your account…';
    try {
      const res = await apiPost('/auth/delete-account', {
        password: deletePw.value,
        confirmation: deleteConfirm.value.trim(),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(plainApiMessage(res.status, data.detail));
      // Same local cleanup as sign out, then back to the welcome
      // screen (registration reopens when no account remains).
      initSettingsAccount(null);
      try {
        const drafts = await import('../chat/draft_recovery.js');
        drafts.clearDraftRecoveryForLogout();
        const docs = await import('../create/document_drafts.js');
        docs.clearDocumentDraftsForLogout();
      } catch { /* reload still lands signed out */ }
      localStorage.removeItem(STORAGE_KEYS.ACCESS_TOKEN);
      // Device caches keyed to the deleted account must go too:
      // the per-username settings cache would otherwise hydrate a
      // fresh same-name account with the deleted one's settings,
      // and dictation words / pinned chat ids are personal traces.
      // Other accounts' caches and pins stay untouched.
      try {
        const suffix = `:${encodeURIComponent(profile.username || '')}`;
        for (const key of Object.keys(localStorage)) {
          if (key.startsWith('sangam:settings-cache:')
              && key.endsWith(suffix)) localStorage.removeItem(key);
        }
        localStorage.removeItem('sangam.dictation.words');
        const mine = new Set(getChats().map((c) => c.id));
        const pinned = JSON.parse(
          localStorage.getItem('sangam-pinned-chats') || '[]');
        if (Array.isArray(pinned)) {
          localStorage.setItem('sangam-pinned-chats', JSON.stringify(
            pinned.filter((id) => !mine.has(id))));
        }
      } catch { /* reload still lands signed out */ }
      window.location.reload();
    } catch (err) {
      syncDeleteBtn();
      deleteStatus.textContent = `Account not deleted: ${err.message}`;
      showToast({ type: 'error', title: 'Account not deleted', message: err.message });
      if (err.status === 401) markInvalid(deletePw);
      else if (err.status === 422) markInvalid(deleteConfirm);
    }
  });
  // Live avatar preview: what you type is what your messages show.
  const avatarInput = container.querySelector('[data-profile-avatar]');
  const preview = container.querySelector('[data-avatar-preview]');
  avatarInput?.addEventListener('input', () => {
    if (!preview || profile.profileAvatar === 'photo') return;
    preview.textContent = avatarInput.value
      || (container.querySelector('[data-profile-name]')?.value || profile.username || '?').slice(0, 1).toUpperCase();
  });
}


// P51B84-SETTINGS: default/pinned models lived inside Profile
// (General › You) while every other model choice lives under
// Models & providers — the place a person looks. One home now:
// Models › All models. Same keys, same controls.
export function renderDefaultModelsSection(container) {
  const models = getModels() || [];
  let pinned = [];
  try { pinned = JSON.parse(getSetting('pinnedModels') || '[]'); } catch { pinned = []; }
  const savedDefault = getSetting('defaultModel') || '';
  const defaultMissing = savedDefault && !models.some((m) => m.id === savedDefault);
  container.innerHTML = `
    <h3 class="sp-section-title">Default &amp; pinned models</h3>
    ${field('Default model for new chats', `<select data-default-model>
      <option value="">Last used model</option>
      ${defaultMissing ? `<option value="${escapeHtml(savedDefault)}" selected>Unavailable: ${escapeHtml(savedDefault)} — choose another</option>` : ''}
      ${models.map((m) => `<option value="${escapeHtml(m.id)}" ${savedDefault === m.id ? 'selected' : ''}>${escapeHtml(m.name || m.id)} (${escapeHtml(m.provider === 'ollama' ? 'Ollama · on this computer' : getProviderInfo(m.provider).label)})</option>`).join('')}
    </select>`)}
    ${defaultMissing ? '<p class="settings-note" role="alert">Your saved default model is not listed now, so new chats cannot use it until its provider reconnects. Choose another above to change it.</p>' : ''}
    ${models.length ? '' : '<p class="settings-note">No models connected yet. Add a key in Keys, or start Ollama in Local models — it needs no key.</p>'}
    <p class="settings-note" id="sp-pinned-note">Pinned models sort first in the model picker. <span data-pinned-count></span></p>
    ${models.length > 40 ? '<label class="settings-field"><span>Search models to pin</span><input type="search" data-pin-search placeholder="Type a model or provider name"></label>' : ''}
    <div data-pinned-models class="sp-pinned-models" role="group" aria-label="Pinned models" aria-describedby="sp-pinned-note"></div>
    <p class="settings-note" data-pin-showing></p>`;
  container.querySelector('[data-default-model]').addEventListener('change', (e) => {
    setSetting('defaultModel', e.target.value);
    // Not "saved" yet: the settings save line above reports the truth.
    showToast({ type: 'info', title: 'Default model chosen', message: 'Saving…' });
  });
  const pinnedCount = container.querySelector('[data-pinned-count]');
  const pinHost = container.querySelector('[data-pinned-models]');
  const pinShowing = container.querySelector('[data-pin-showing]');
  const syncPinnedCount = () => {
    pinnedCount.textContent = pinned.length ? `${pinned.length} pinned.` : 'None pinned yet.';
  };
  const renderPins = (term = '') => {
    const q = term.trim().toLowerCase();
    const matches = models.filter((m) => pinned.includes(m.id)
      || !q || `${m.name || ''} ${m.id} ${m.provider}`.toLowerCase().includes(q));
    const shown = matches.slice(0, 40);
    pinHost.innerHTML = shown.map((m) => `<label class="settings-check">
        <input type="checkbox" data-pin-model="${escapeHtml(m.id)}" ${pinned.includes(m.id) ? 'checked' : ''}>
        Pin ${escapeHtml(m.name || m.id)} (${escapeHtml(m.provider === 'ollama' ? 'Ollama' : getProviderInfo(m.provider).label)})</label>`).join('')
      || (models.length && q
        ? '<p class="settings-note">No models match that search.</p>' : '');
    pinShowing.textContent = models.length > 40
      ? `Showing ${shown.length} of ${matches.length} matching models (${models.length} connected). Search to pin any of them.` : '';
    pinHost.querySelectorAll('[data-pin-model]').forEach((box) => {
      box.addEventListener('change', () => {
        pinned = box.checked
          ? [...new Set([...pinned, box.dataset.pinModel])]
          : pinned.filter((id) => id !== box.dataset.pinModel);
        setSetting('pinnedModels', JSON.stringify(pinned));
        syncPinnedCount();
      });
    });
  };
  syncPinnedCount();
  renderPins();
  container.querySelector('[data-pin-search]')?.addEventListener('input', (e) => renderPins(e.target.value));
}

const TUNING_FIELDS = [
  ['retrievalTopK', 'Passages fetched (TopK)', 1, 50, 1],
  ['retrievalRerankerTopK', 'Passages kept after re-ranking', 1, 50, 1],
  ['retrievalRelevanceThreshold', 'Passage relevance cut-off (0–1)', 0, 1, 0.05],
  ['retrievalBm25Weight', 'Keyword vs meaning balance (0–1)', 0, 1, 0.05],
  ['retrievalFullTextThreshold', 'Send whole document up to (characters)', 0, 100000, 500],
  ['chunkSize', 'Passage size (characters)', 200, 8000, 100],
  ['chunkOverlap', 'Passage overlap (characters)', 0, 2000, 50],
];

export async function renderRetrievalTuningSection(container) {
  container.innerHTML = `
    <h3 class="sp-section-title">Search tuning</h3>
    <p class="settings-note">How Sangam finds and ranks passages in your files. Preview scores
    sample documents with these values before you save.</p>
    ${TUNING_FIELDS.map(([key, label, min, max, step]) => field(label,
      `<input type="number" data-tuning="${key}" min="${min}" max="${max}" step="${step}"
        value="${escapeHtml(String(getSetting(key) ?? ''))}">`)).join('')}
    <label class="settings-check"><input type="checkbox" data-tuning-hybrid
      ${getSetting('retrievalHybrid') !== false ? 'checked' : ''}> Keyword + meaning search (hybrid retrieval)</label>
    ${field('How documents are split', `<select data-chunk-mode>
      ${[['paragraph', 'Paragraphs'], ['sentence', 'Sentences'], ['heading', 'Headings / topics'], ['separator', 'Separator pattern']]
        .map(([v, l]) => `<option value="${v}" ${getSetting('chunkMode') === v ? 'selected' : ''}>${l}</option>`).join('')}
    </select>`)}
    ${field('Separator pattern (only for separator splitting)',
      `<input data-chunk-separator value="${escapeHtml(getSetting('chunkSeparator') || '')}" placeholder="A line of dashes, for example">`)}
    <p class="settings-note">Splitting applies to new indexing and reindexing.</p>
    ${field('Passage prompt template ({{CONTEXT}} / {{QUERY}})',
      `<textarea data-rag-template rows="4" placeholder="Answer using this context:\\n{{CONTEXT}}\\n\\nQuestion: {{QUERY}}">${escapeHtml(getSetting('ragTemplate') || '')}</textarea>`)}
    <button type="button" class="btn-primary" data-tuning-save>Save tuning</button>
    <h4>Preview</h4>
    ${field('Preview query', '<input data-preview-query value="how does retrieval ranking work">')}
    <button type="button" class="btn-secondary" data-preview-run>Score sample documents</button>
    <div data-preview-results aria-live="polite"></div>`;
  const readTuning = () => {
    const tuning = {};
    container.querySelectorAll('[data-tuning]').forEach((input) => {
      tuning[input.dataset.tuning] = Number(input.value);
    });
    tuning.retrievalHybrid = container.querySelector('[data-tuning-hybrid]').checked;
    return tuning;
  };
  container.querySelector('[data-tuning-save]').addEventListener('click', () => {
    // P29-UI22: empty/out-of-range numbers became NaN or were
    // refused by setSetting, yet success was toasted. Validate
    // against the field's own min/max and mark the blamed field.
    for (const input of container.querySelectorAll('[data-tuning]')) {
      const value = Number(input.value);
      if (input.value.trim() === '' || !Number.isFinite(value)
        || value < Number(input.min) || value > Number(input.max)) {
        showToast({ type: 'error', title: 'Tuning not saved',
          message: `Enter a number from ${input.min} to ${input.max} in the marked field.` });
        markInvalid(input);
        return;
      }
    }
    for (const [key, value] of Object.entries(readTuning())) {
      if (!setSetting(key, value)) {
        showToast({ type: 'error', title: 'Tuning not saved',
          message: 'One value was not accepted. Check it and try again.' });
        return;
      }
    }
    setSetting('chunkMode', container.querySelector('[data-chunk-mode]').value);
    setSetting('chunkSeparator', container.querySelector('[data-chunk-separator]').value);
    if (!setSetting('ragTemplate', container.querySelector('[data-rag-template]').value)) {
      showToast({ type: 'error', title: 'Tuning not saved',
        message: 'The prompt template was not accepted (it may be too long).' });
      markInvalid(container.querySelector('[data-rag-template]'));
      return;
    }
    showToast({ type: 'success', title: 'Search tuning saved' });
  });
  container.querySelector('[data-preview-run]').addEventListener('click', async (ev) => {
    const btn = ev.currentTarget;
    if (btn.disabled) return;
    const out = container.querySelector('[data-preview-results]');
    const queryInput = container.querySelector('[data-preview-query]');
    if (!queryInput.value.trim()) {
      out.textContent = 'Type a preview query first.';
      markInvalid(queryInput);
      return;
    }
    btn.disabled = true;
    try {
      const res = await apiPost('/knowledge/retrieval-preview', {
        query: container.querySelector('[data-preview-query]').value,
        tuning: readTuning(),
        documents: [
          { id: 'a', title: 'Ranking guide', text: 'Retrieval ranking blends keyword BM25 scores with vector similarity, then reranks the top chunks by relevance.' },
          { id: 'b', title: 'Cooking notes', text: 'Boil pasta in salted water for nine minutes and reserve a cup of the cooking water.' },
          { id: 'c', title: 'Chunking', text: 'Chunk size and overlap decide how documents are split before embedding and retrieval.' },
        ],
      });
      const data = await res.json();
      out.innerHTML = data.results?.length
        ? `<ul>${data.results.map((r) => `<li><strong>${escapeHtml(r.title)}</strong>
            score ${r.score} · coverage ${r.coverage} · ${escapeHtml(r.mode)}</li>`).join('')}</ul>`
        : '<p>No documents passed the relevance cut-off.</p>';
    } catch (err) { out.textContent = `Preview failed: ${err.message}`; }
    finally { btn.disabled = false; }
  });
}
