/**
 * P7-11b settings depth: profile editor, change password,
 * default/pinned models, retrieval tuning panel with live preview.
 * Values persist through the typed settings store / profile API.
 */
import { apiDelete, apiFetch, apiPost, apiPostForm } from '../../shared/http.js';
import { getSetting, setSetting } from '../../shared/settings_store.js';
import { showToast } from '../../shared/toast.js';
import { escapeHtml } from '../../shared/utils.js';
import { getModels } from '../../core/state.js';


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
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    profile = await res.json();
  } catch (err) {
    // P29-UI22: a failed load must not render blank fields — Save
    // would write the blanks over the real profile. Say so, offer
    // a retry, and show no form at all.
    container.innerHTML = `<h3>Profile</h3>
      <p class="settings-note" role="alert">Your profile could not be loaded (${escapeHtml(err?.message || String(err))}), so nothing was changed. Check your connection and try again.</p>
      <button type="button" class="btn-secondary" data-profile-retry>Try again</button>`;
    container.querySelector('[data-profile-retry]').addEventListener('click', (ev) => {
      ev.currentTarget.disabled = true;
      void renderProfileSection(container, preserved);
    });
    return;
  }
  const models = getModels() || [];
  let pinned = [];
  try { pinned = JSON.parse(getSetting('pinnedModels') || '[]'); } catch { pinned = []; }
  container.innerHTML = `
    <h3>Profile</h3>
    <p class="settings-note">Signed in as <strong>${escapeHtml(profile.username || '')}</strong>.
    Your display name and avatar appear on your messages.</p>
    ${field('Display name', `<input data-profile-name maxlength="80" value="${escapeHtml(preserved?.displayName ?? profile.displayName ?? '')}" placeholder="Your name">`)}
    ${field('Avatar (emoji or initials)', `<input data-profile-avatar maxlength="8" value="${escapeHtml(preserved?.profileAvatar ?? (profile.profileAvatar === 'photo' ? '' : profile.profileAvatar || ''))}" placeholder="🙂">`)}
    ${field('Avatar photo', `<input type="file" data-avatar-photo accept="image/png,image/jpeg,image/gif,image/webp">`)}
    <p class="settings-note" data-avatar-status>${profile.profileAvatar === 'photo'
      ? 'A photo is your avatar. Upload another to replace it, or remove it to go back to emoji/initials.'
      : 'Or upload a photo (PNG, JPEG, GIF or WebP, up to 2 MB). It is only shown to you.'}</p>
    ${profile.profileAvatar === 'photo' ? '<button type="button" class="btn-secondary" data-avatar-remove>Remove photo</button>' : ''}
    ${field('Bio', `<textarea data-profile-bio rows="3" maxlength="500" placeholder="A short line about you">${escapeHtml(preserved?.profileBio ?? profile.profileBio ?? '')}</textarea>`)}
    <button type="button" class="btn-primary" data-profile-save>Save profile</button>
    <h3>Change password</h3>
    <p class="settings-note">Changing your password signs out every other session.</p>
    ${field('Current password', '<input type="password" data-pw-current autocomplete="current-password">')}
    ${field('New password', '<input type="password" data-pw-new autocomplete="new-password">')}
    <button type="button" class="btn-secondary" data-pw-save>Change password</button>
    <h3>Default &amp; pinned models</h3>
    ${field('Default model for new chats', `<select data-default-model>
      <option value="">Last used model</option>
      ${models.map((m) => `<option value="${escapeHtml(m.id)}" ${getSetting('defaultModel') === m.id ? 'selected' : ''}>${escapeHtml(m.name || m.id)}</option>`).join('')}
    </select>`)}
    <div data-pinned-models>
      ${models.filter((m, i) => i < 40 || pinned.includes(m.id)).map((m) => `<label class="settings-check">
        <input type="checkbox" data-pin-model="${escapeHtml(m.id)}" ${pinned.includes(m.id) ? 'checked' : ''}>
        Pin ${escapeHtml(m.name || m.id)}</label>`).join('') || '<p class="settings-note">No models connected yet.</p>'}
      ${models.length > 40 ? `<p class="settings-note">Showing the first 40 of ${models.length} models, plus any you already pinned. Pin from the model list in chat for the rest.</p>` : ''}
    </div>`;
  // Avatar upload/remove re-renders this section; carry unsaved
  // name/avatar/bio edits across so they are not silently lost.
  const preserveProfileEdits = () => ({
    displayName: container.querySelector('[data-profile-name]')?.value ?? '',
    profileAvatar: container.querySelector('[data-profile-avatar]')?.value ?? '',
    profileBio: container.querySelector('[data-profile-bio]')?.value ?? '',
  });
  container.querySelector('[data-profile-save]').addEventListener('click', async (ev) => {
    if (ev.currentTarget.disabled) return;
    ev.currentTarget.disabled = true;
    try {
      const res = await apiFetch('/user/profile', {
        method: 'PUT',
        body: JSON.stringify({
          displayName: container.querySelector('[data-profile-name]').value,
          profileAvatar: container.querySelector('[data-profile-avatar]').value,
          profileBio: container.querySelector('[data-profile-bio]').value,
        }),
      });
      if (!res.ok) throw new Error(`Save failed (${res.status})`);
      const saved = await res.json();
      setSetting('displayName', saved.displayName);
      setSetting('profileAvatar', saved.profileAvatar);
      setSetting('profileBio', saved.profileBio);
      showToast({ type: 'success', title: 'Profile saved' });
    } catch (err) { showToast({ type: 'error', title: 'Profile not saved', message: err.message }); }
    finally { ev.currentTarget.disabled = false; }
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
    if (ev.currentTarget.disabled) return;
    ev.currentTarget.disabled = true;
    const edits = preserveProfileEdits();
    try {
      await apiDelete('/user/profile/avatar');
      setSetting('profileAvatar', '');
      showToast({ type: 'success', title: 'Avatar photo removed' });
      await renderProfileSection(container, edits);
      container.querySelector('[data-avatar-photo]')?.focus();
    } catch (err) {
      showToast({ type: 'error', title: 'Photo not removed', message: err.message });
      ev.currentTarget.disabled = false;
    }
  });
  container.querySelector('[data-pw-save]').addEventListener('click', async (ev) => {
    if (ev.currentTarget.disabled) return;
    const currentPw = container.querySelector('[data-pw-current]');
    const newPw = container.querySelector('[data-pw-new]');
    if (!currentPw.value || !newPw.value) {
      showToast({ type: 'error', title: 'Password not changed',
        message: 'Enter your current password and a new password first.' });
      markInvalid(currentPw.value ? newPw : currentPw);
      return;
    }
    ev.currentTarget.disabled = true;
    try {
      const res = await apiPost('/auth/change-password', {
        current_password: container.querySelector('[data-pw-current]').value,
        new_password: container.querySelector('[data-pw-new]').value,
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || `Change failed (${res.status})`);
      container.querySelector('[data-pw-current]').value = '';
      container.querySelector('[data-pw-new]').value = '';
      showToast({ type: 'success', title: 'Password changed',
        message: `${data.other_sessions_revoked || 0} other session(s) signed out; `
          + 'paired devices and API tokens were revoked — re-pair your phone '
          + 'and re-create tokens you still need.' });
    } catch (err) { showToast({ type: 'error', title: 'Password not changed', message: err.message }); }
    finally { ev.currentTarget.disabled = false; }
  });
  container.querySelector('[data-default-model]').addEventListener('change', (e) => {
    setSetting('defaultModel', e.target.value);
    showToast({ type: 'success', title: 'Default model saved' });
  });
  container.querySelectorAll('[data-pin-model]').forEach((box) => {
    box.addEventListener('change', () => {
      const next = [...container.querySelectorAll('[data-pin-model]:checked')]
        .map((b) => b.dataset.pinModel);
      setSetting('pinnedModels', JSON.stringify(next));
    });
  });
}

const TUNING_FIELDS = [
  ['retrievalTopK', 'TopK (chunks fetched)', 1, 50, 1],
  ['retrievalRerankerTopK', 'Reranker TopK (kept)', 1, 50, 1],
  ['retrievalRelevanceThreshold', 'Relevance threshold', 0, 1, 0.05],
  ['retrievalBm25Weight', 'Keyword (BM25) weight', 0, 1, 0.05],
  ['retrievalFullTextThreshold', 'Full-text threshold (chars)', 0, 100000, 500],
  ['chunkSize', 'Chunk size (chars)', 200, 8000, 100],
  ['chunkOverlap', 'Chunk overlap (chars)', 0, 2000, 50],
];

export async function renderRetrievalTuningSection(container) {
  container.innerHTML = `
    <h3>Retrieval tuning</h3>
    <p class="settings-note">How knowledge retrieval ranks chunks. Preview scores
    sample documents with these values before you save.</p>
    ${TUNING_FIELDS.map(([key, label, min, max, step]) => field(label,
      `<input type="number" data-tuning="${key}" min="${min}" max="${max}" step="${step}"
        value="${escapeHtml(String(getSetting(key) ?? ''))}">`)).join('')}
    <label class="settings-check"><input type="checkbox" data-tuning-hybrid
      ${getSetting('retrievalHybrid') !== false ? 'checked' : ''}> Hybrid retrieval (keyword + vector)</label>
    ${field('Retrieval prompt template ({{CONTEXT}} / {{QUERY}})',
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
          message: 'One value was not accepted. Check the fields and try again.' });
        return;
      }
    }
    if (!setSetting('ragTemplate', container.querySelector('[data-rag-template]').value)) {
      showToast({ type: 'error', title: 'Tuning not saved',
        message: 'The prompt template was not accepted (it may be too long).' });
      markInvalid(container.querySelector('[data-rag-template]'));
      return;
    }
    showToast({ type: 'success', title: 'Retrieval tuning saved' });
  });
  container.querySelector('[data-preview-run]').addEventListener('click', async (ev) => {
    if (ev.currentTarget.disabled) return;
    const out = container.querySelector('[data-preview-results]');
    const queryInput = container.querySelector('[data-preview-query]');
    if (!queryInput.value.trim()) {
      out.textContent = 'Type a preview query first.';
      markInvalid(queryInput);
      return;
    }
    ev.currentTarget.disabled = true;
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
        : '<p>No documents passed the relevance threshold.</p>';
    } catch (err) { out.textContent = `Preview failed: ${err.message}`; }
    finally { ev.currentTarget.disabled = false; }
  });
}
