/**
 * Image generation UI — prompt dialog, style presets, attach to composer.
 *
 * Shown only when the backend `image_gen` feature flag is on. Generated
 * images are saved server-side as media attachments; their ids ride along
 * as `media_ids` on the next chat message so they persist in history.
 */

import { ApiError, apiFetch, apiPost, getApiBaseUrl } from '../../shared/http.js';
import { addPasswordShowHide } from '../../shared/password_toggle.js';
import { getFeatures } from '../../shared/features.js';
import { getSetting, getSettingsAccount } from '../../shared/settings_store.js';
import { showToast } from '../../shared/toast.js';
import {
  retryFormDraft, wireFormDraft,
} from '../../shared/inline_editor_back.js';

// P38-AUTO-AGENT: one idempotency key per user intent, scoped to
// the exact form content, kept only while the outcome is unknown
// (network failure, 409 still running) and rotated after a
// definitive answer — a deliberate re-run still runs, a lost
// response retried by hand re-shows the original instead of
// spending again. Copied per lazy module (learn.js precedent).
const intentKeys = new Map();
function intentKey(slot, scope) {
  const current = intentKeys.get(slot);
  if (!current || current.scope !== scope) {
    intentKeys.set(slot, { scope, key: globalThis.crypto?.randomUUID?.()
      || `k-${Date.now()}-${Math.random().toString(36).slice(2)}` });
  }
  return intentKeys.get(slot).key;
}
function intentSettled(slot, err) {
  if (!err || (err?.status && err.status !== 409)) intentKeys.delete(slot);
}
import { escapeHtml, setWorkspaceDraftStatus } from '../../shared/utils.js';
import { attachStudioImage } from '../chat/chat.js';
import { loadChatImage } from '../chat/message_view.js';

// P24-UI17: validation marks and focuses the blamed field (the
// toast/status words stay); typing or picking a file clears it.
function markInvalid(field) {
  if (!field) return;
  field.setAttribute('aria-invalid', 'true');
  const clear = () => field.removeAttribute('aria-invalid');
  field.addEventListener('input', clear, { once: true });
  field.addEventListener('change', clear, { once: true });
  field.focus();
}

let imageGenEnabled = false;


export async function initImage() {
  // Navigation via studio rail (core/nav.js) — no per-button wiring needed.
  const studioBtn = document.getElementById('imagesBtn');
  if (studioBtn && !studioBtn.dataset.wired) {
    studioBtn.dataset.wired = '1';
    studioBtn.addEventListener('click', openImageDialog);
  }
  // OPT-8: shared getter — one /features request for the whole startup.
  imageGenEnabled = !!(await getFeatures()).image_gen;
  window.__sangamImageGen = imageGenEnabled;
  studioBtn?.classList.toggle('hidden', !imageGenEnabled);
  return imageGenEnabled;
}

function openImageDialog() {
  // Composer image button now opens the Image tab (no popup).
  import('../tabs/tabs.js').then(({ openToolTab }) => openToolTab('images'));
  return;
  // Legacy modal image generator removed (Batch C, UI simplification):
  // it sat after an unconditional `return` above, so it could never run —
  // openImageDialog now only opens the Image tab.
}

/* ============ Image tab ============ */

const LEGACY_GALLERY_KEY = 'sangam-image-gallery';

let galleryReadFailed = false;
function getGallery(key = LEGACY_GALLERY_KEY) {
  try {
    const saved = JSON.parse(localStorage.getItem(key) || '[]');
    return Array.isArray(saved) ? saved.slice(0, 60).filter((image) => image && typeof image.id === 'string') : [];
  }
  catch { galleryReadFailed = true; return []; }
}

function addToGallery(item, key = LEGACY_GALLERY_KEY) {
  const g = getGallery(key);
  g.unshift({ ...item, ts: Date.now() });
  try { localStorage.setItem(key, JSON.stringify(g.slice(0, 60))); return true; }
  catch { return false; }
}

// RJ-D: the gallery had attach/download but no way to remove a
// card, so a wrong or private image stayed listed forever (the
// media gallery already has delete + Undo). Removal takes the
// card out of the saved lists only; the file stays, and Undo
// puts the exact entry back where it was.
function galleryEntryMatches(a, b) {
  return a.id === b.id && (a.ts || 0) === (b.ts || 0)
    && (a.url || '') === (b.url || '');
}
function removeGalleryEntry(key, img) {
  const list = getGallery(key);
  const idx = list.findIndex((entry) => galleryEntryMatches(entry, img));
  if (idx < 0) return null;
  const [removed] = list.splice(idx, 1);
  try { localStorage.setItem(key, JSON.stringify(list)); }
  catch { return null; }
  return { key, idx, removed };
}
function restoreGalleryEntry({ key, idx, removed }) {
  const list = getGallery(key);
  list.splice(Math.min(idx, list.length), 0, removed);
  try { localStorage.setItem(key, JSON.stringify(list.slice(0, 60))); }
  catch { /* the toast already offered Undo; a full browser store
             leaves the card out, which the refresh shows honestly */ }
}

function secureImageApiBase() {
  const base = getApiBaseUrl();
  try {
    const endpoint = new URL(base, window.location.href);
    if (endpoint.protocol === 'https:' || (endpoint.protocol === 'http:' &&
        ['localhost', '127.0.0.1', '[::1]'].includes(endpoint.hostname))) return base;
  } catch { /* An invalid API address cannot carry a provider key. */ }
  return null;
}

function renderGallery(bodyEl, hostedGallery, hostedKey = null) {
  const grid = bodyEl.querySelector('#imageGallery');
  const g = [...getGallery(), ...hostedGallery].sort((a, b) => (b.ts || 0) - (a.ts || 0)).slice(0, 60);
  if (!g.length) {
    grid.innerHTML = galleryReadFailed
      ? '<div class="no-results">Saved gallery could not be read in this browser. New images you generate will still appear here.</div>'
      : '<div class="no-results">No images yet — describe one above and press Generate image.</div>';
    return;
  }
  const totalImages = getGallery().length + hostedGallery.length;
  const label = (img) => escapeHtml((img.prompt || 'Generated image').slice(0, 80));
  grid.innerHTML = g.map((img, i) => `
    <div class="gallery-item" data-idx="${i}">
      <button type="button" class="gallery-open" aria-label="Open image: ${escapeHtml((img.prompt || 'Generated image').slice(0, 80))}"><img ${/^[a-f0-9]{12}$/.test(img.id) ? '' : `src="${escapeHtml(img.url)}"`} alt="${escapeHtml(img.prompt || 'Generated image')}"></button>
      <div class="gallery-item-actions">
        ${/^[a-f0-9]{12}$/.test(img.id) ? `<button class="icon-btn" data-act="attach" title="Attach to main Chat" aria-label="Attach to main Chat: ${escapeHtml((img.prompt || 'Generated image').slice(0, 80))}"><i class="fa-solid fa-file-arrow-up" aria-hidden="true"></i></button>` : ''}
        <button class="icon-btn" data-act="download" title="Download" aria-label="Download image: ${label(img)}"><i class="fa-solid fa-download" aria-hidden="true"></i></button>
        <button class="icon-btn" data-act="remove" title="Remove from gallery" aria-label="Remove from gallery: ${label(img)}"><i class="fa-solid fa-trash" aria-hidden="true"></i></button>
      </div>
    </div>`).join('');
  if (totalImages > g.length) {
    grid.insertAdjacentHTML('beforeend',
      `<p class="settings-hint">Showing the newest ${g.length} of ${totalImages} images.</p>`);
  }
  grid.querySelectorAll('.gallery-item').forEach((el) => {
    const img = g[+el.dataset.idx];
    const stored = /^[a-f0-9]{12}$/.test(img.id);
    if (stored) loadChatImage(el.querySelector('img'), img.id);
    // P3-36: clicking the image opens its recipe detail (Re-run / Vary).
    // P18-UI11: the image itself was click-only — a real button
    // wrapping it gives keyboard users the recipe detail too
    // (role=button on the img would hide its img role).
    el.querySelector('.gallery-open')?.addEventListener('click', () => openImageDetail(bodyEl, img));
    el.querySelector('[data-act="attach"]')?.addEventListener('click', async (event) => {
      // RAL-D: no in-flight guard, so a double-click attached
      // the same image to Chat twice (download beside it
      // already refuses the second click).
      const btn = event.currentTarget;
      if (btn.disabled) return;
      btn.disabled = true;
      try {
        const { switchTab } = await import('../tabs/tabs.js');
        if (!el.isConnected) return;
        switchTab('main');
        if (attachStudioImage(img)) showToast({ type: 'success', title: 'Image attached to main Chat' });
        else showToast({ type: 'error', title: 'Could not attach the image', message: 'Open Chat and try attaching it again.' });
      } catch {
        showToast({ type: 'error', title: 'Could not attach the image', message: 'Open Chat and try attaching it again.' });
      } finally { btn.disabled = false; }
    });
    el.querySelector('[data-act="remove"]')?.addEventListener('click', (event) => {
      const hadFocus = document.activeElement === event.currentTarget;
      const removals = [removeGalleryEntry(LEGACY_GALLERY_KEY, img),
        hostedKey ? removeGalleryEntry(hostedKey, img) : null].filter(Boolean);
      let sessionRemoval = null;
      if (!hostedKey) {
        const idx = hostedGallery.findIndex((entry) => galleryEntryMatches(entry, img));
        if (idx >= 0) sessionRemoval = { idx, removed: hostedGallery.splice(idx, 1)[0] };
      }
      if (!removals.length && !sessionRemoval) {
        showToast({ type: 'error', title: 'Could not remove it from the gallery',
          message: 'The saved gallery list could not be changed in this browser.' });
        return;
      }
      const detail = bodyEl.querySelector('#imageDetail');
      if (detail && detail.dataset.imgId === img.id) detail.hidden = true;
      const refresh = bodyEl._sangamRefreshGallery;
      if (typeof refresh === 'function') refresh();
      if (hadFocus) {
        (bodyEl.querySelector('#imageGallery .gallery-open')
          || bodyEl.querySelector('.gallery-title'))?.focus();
      }
      showToast({ type: 'success', title: 'Removed from gallery',
        message: 'Only this gallery card goes — the image file stays on this computer.',
        action: { label: 'Undo', run: () => {
          removals.forEach(restoreGalleryEntry);
          if (sessionRemoval) {
            hostedGallery.splice(Math.min(sessionRemoval.idx, hostedGallery.length),
              0, sessionRemoval.removed);
          }
          if (typeof refresh === 'function') refresh();
        } } });
    });
    el.querySelector('[data-act="download"]')?.addEventListener('click', async (event) => {
      const btn = event.currentTarget;
      if (btn.disabled) return;
      btn.disabled = true;
      try {
        // RAG-D: an error/empty reply was saved as a .png with
        // no word said. Refuse it plainly instead.
        let url = img.url;
        if (stored) {
          const res = await apiFetch(`/media/${img.id}`);
          if (!res.ok) throw new Error('That image could not be fetched from Sangam. Nothing was downloaded.');
          const blob = await res.blob();
          if (blob.size === 0) throw new Error('That image came back empty, so nothing was saved to your device. Try again.');
          // RAX-D: a 200 error page (ended sign-in behind a
          // proxy) saved as the .png itself; refuse it plainly
          // like every neighbouring download.
          // RAZ-D: a stored SVG is image/svg+xml — the +xml
          // guard refused it whole; a text/plain or
          // type-less error body saved as the picture.
          const svgName = /\.svg$/i.test(img.filename || '');
          if (blob.type.startsWith('text/html')
              || blob.type.startsWith('application/json')
              || blob.type.startsWith('application/problem+json')
              || blob.type.startsWith('application/problem+xml')
              || blob.type.startsWith('application/xhtml+xml')
              || blob.type.startsWith('application/xml')
              || blob.type.startsWith('text/xml')
              || blob.type.startsWith('text/plain')
              || blob.type === ''
              || blob.type.startsWith('text/json')  // RAX judge +json/+xml suffix error pages
              || /\+json(;|$)/.test(blob.type)
              || (/\+xml(;|$)/.test(blob.type)
                && !(svgName
                  && blob.type.startsWith('image/svg+xml')))
              || (!svgName
                && blob.type.startsWith('image/svg+xml'))) {
            throw new Error('That image came back as an error page, so nothing was saved to your device. Sign in again, then retry.');
          }
          url = URL.createObjectURL(blob);
        }
        const a = document.createElement('a');
        a.href = url;
        a.download = img.filename || 'generated.png';
        a.click();
        if (stored) setTimeout(() => URL.revokeObjectURL(url), 1000);
        // RAM-D: success was silent, unlike Attach beside it
        // and every neighbouring download.
        showToast({ type: 'success', title: `Downloaded ${a.download}` });
      } catch (error) {
        showToast({ type: 'error', title: 'Could not download the image', message: error.message });
      } finally { btn.disabled = false; }
    });
  });
}

/* ============ Recipe detail — P3-36 ============ */

function recipeRows(recipe) {
  if (!recipe || typeof recipe !== 'object') return null;
  const params = recipe.parameters && typeof recipe.parameters === 'object' ? recipe.parameters : {};
  const extra = Object.keys(params).sort()
    .filter((key) => params[key] !== null && params[key] !== undefined && key !== 'style' && key !== 'size')
    .map((key) => {
      const value = params[key];
      return `${key}: ${Array.isArray(value) ? value.join(', ') : String(value)}`;
    });
  return [
    ['Prompt', recipe.prompt || 'unknown', 'recipe-prompt'],
    ['Model', recipe.model || 'unknown', 'recipe-model'],
    ['Engine', recipe.engine || 'unknown', 'recipe-engine'],
    ['Seed', recipe.seed === null || recipe.seed === undefined ? 'unknown' : String(recipe.seed), 'recipe-seed'],
    ['Style', params.style || 'unknown', 'recipe-style'],
    ['Size', params.size || 'unknown', 'recipe-size'],
    ['Parameters', extra.length ? extra.join(', ') : 'unknown', 'recipe-parameters'],
    ...(recipe.source_media_id ? [['Derived from', recipe.source_media_id, 'recipe-source']] : []),
    ...(recipe.source_run_id ? [['Source run', recipe.source_run_id, 'recipe-run']] : []),
  ];
}

// P42-UI35: vary words typed for one image are kept for that image
// when another detail opens, instead of being silently replaced.
const varyDrafts = new Map();
// FIX46-D: bounded — a draft (up to 2,000 chars) per image ever
// edited, kept for the page life. Past the cap the oldest draft
// is dropped and that image reopens with its recipe prompt.
const VARY_DRAFT_CAP = 64;
let detailBusy = false;
function setDetailBusy(detail, busy) {
  detailBusy = busy;
  detail.querySelectorAll('[data-act="rerun"], [data-act="vary-run"]')
    .forEach((button) => { button.disabled = busy; });
}

function openImageDetail(bodyEl, img) {
  const detail = bodyEl.querySelector('#imageDetail');
  if (!detail) return;
  const draft = varyDrafts.get(img.id);
  const rows = recipeRows(img.recipe);
  const stored = /^[a-f0-9]{12}$/.test(img.id);
  detail.hidden = false;
  detail.dataset.imgId = img.id;
  const canRerun = Boolean(String(img.recipe?.prompt || '').trim());
  detail.innerHTML = `
    <h3 class="gallery-title">Image detail</h3>
    <div class="image-detail-body">
      <img class="image-detail-preview" ${stored ? '' : `src="${escapeHtml(img.url)}"`} alt="${escapeHtml(img.prompt || 'Generated image')}">
      <div class="image-detail-recipe">
        <h4>Recipe</h4>
        ${rows ? rows.map(([label, value, cls]) => `
          <div class="recipe-row"><span class="recipe-label">${escapeHtml(label)}</span>
          <span class="recipe-value ${cls}">${escapeHtml(value)}</span></div>`).join('')
        : '<p class="settings-hint">Recipe unknown — this image was generated before recipe capture, or its recipe was never recorded.</p>'}
        <div class="image-gen-row">
          <button class="btn-primary btn-sm" type="button" data-act="rerun"${canRerun ? '' : ' disabled title="This image has no saved prompt to re-run. Use Vary below with your own words."'}>Re-run</button>
          ${canRerun ? '' : '<span class="settings-hint">No saved prompt, so Re-run is off — Vary below works with your own words.</span>'}
        </div>
        <div class="vary-form">
          <label for="varyPrompt">Vary the prompt</label>
          <textarea id="varyPrompt" rows="2" maxlength="2000" aria-label="Varied prompt">${escapeHtml(draft?.prompt ?? img.recipe?.prompt ?? img.prompt ?? '')}</textarea>
          <label for="varySeed">Seed (blank keeps the recipe seed)</label>
          <input id="varySeed" class="provider-key-input" type="number" inputmode="numeric" aria-label="Varied seed" value="${escapeHtml(draft?.seed ?? img.recipe?.seed ?? '')}" placeholder="Keep recipe seed">
          <button class="btn-secondary btn-sm" type="button" data-act="vary-run">Vary</button>
        </div>
        <p class="image-gen-status" id="imageDetailStatus" role="status"></p>
      </div>
    </div>`;
  const preview = detail.querySelector('.image-detail-preview');
  if (stored) loadChatImage(preview, img.id);
  const rememberDraft = () => {
    varyDrafts.delete(img.id); // refresh recency
    varyDrafts.set(img.id, {
      prompt: detail.querySelector('#varyPrompt').value,
      seed: detail.querySelector('#varySeed').value,
    });
    while (varyDrafts.size > VARY_DRAFT_CAP) {
      varyDrafts.delete(varyDrafts.keys().next().value);
    }
  };
  detail.querySelector('#varyPrompt').addEventListener('input', rememberDraft);
  detail.querySelector('#varySeed').addEventListener('input', rememberDraft);
  detail.querySelector('[data-act="rerun"]').addEventListener('click', () => rerunDetailImage(bodyEl, img, detail));
  detail.querySelector('[data-act="vary-run"]').addEventListener('click', () => varyDetailImage(bodyEl, img, detail));
  detail.scrollIntoView({ block: 'nearest' });
}

function detailKeyHeaders(bodyEl) {
  const key = bodyEl.querySelector('#studioOpenRouterKey')?.value.trim();
  return key ? { 'X-OpenRouter-API-Key': key } : {};
}

function detailStatus(detail, text) {
  const status = detail.querySelector('#imageDetailStatus');
  if (status) status.textContent = text;
}

function addDetailResult(bodyEl, res, fallbackPrompt) {
  const images = (res && res.images) || [];
  if (!images.length) throw new Error('No images returned');
  const account = getSettingsAccount();
  const hostedGalleryKey = account ? `sangam-hosted-image-gallery:${account.cacheKey}` : null;
  const items = images.map((img) => ({
    id: img.id, url: img.url, filename: img.filename, size_bytes: img.size_bytes,
    prompt: img.recipe?.prompt || fallbackPrompt, recipe: img.recipe || null,
  }));
  let saved = true;
  items.forEach((item) => {
    const ok = item.recipe?.engine === 'openrouter' && hostedGalleryKey
      ? addToGallery(item, hostedGalleryKey) : addToGallery(item);
    saved = saved && ok;
  });
  const refresh = bodyEl._sangamRefreshGallery;
  if (typeof refresh === 'function') refresh();
  return { item: items[0], saved };
}

async function rerunDetailImage(bodyEl, img, detail) {
  if (detailBusy) return;
  setDetailBusy(detail, true);
  detailStatus(detail, 'Re-running the recipe…');
  try {
    // P39: one intent key per re-run; a lost response retried by
    // hand re-shows the original instead of spending again.
    const res = await (await apiFetch(`/media/${img.id}/rerun`, {
      method: 'POST', headers: { 'Content-Type': 'application/json', ...detailKeyHeaders(bodyEl) },
      body: JSON.stringify({
        idempotency_key: intentKey(`image-rerun-${img.id}`, img.id),
      }),
    })).json();
    intentSettled(`image-rerun-${img.id}`);
    const { item, saved } = addDetailResult(bodyEl, res, img.prompt);
    detailStatus(detail, '');
    openImageDetail(bodyEl, item);
    showToast(res.deduplicated && res.detail
      ? { type: 'info', title: res.detail }
      : { type: 'success', title: 'Re-run ready',
          message: saved ? undefined : 'The gallery list could not be saved in this browser.' });
  } catch (err) {
    intentSettled(`image-rerun-${img.id}`, err);
    detailStatus(detail, err?.message || String(err));
    showToast({ type: 'error', title: 'Re-run failed', message: err?.message || String(err) });
  } finally { setDetailBusy(detail, false); }
}

async function varyDetailImage(bodyEl, img, detail) {
  if (detailBusy) return;
  const prompt = detail.querySelector('#varyPrompt')?.value.trim();
  const seedRaw = detail.querySelector('#varySeed')?.value.trim();
  if (!prompt) {
    detailStatus(detail, 'Enter a prompt to vary with.');
    markInvalid(detail.querySelector('#varyPrompt'));
    return;
  }
  const body = { prompt };
  if (seedRaw) {
    const seed = Number(seedRaw);
    if (!Number.isInteger(seed)) {
      detailStatus(detail, 'Seed must be a whole number.');
      markInvalid(detail.querySelector('#varySeed'));
      return;
    }
    body.seed = seed;
  }
  setDetailBusy(detail, true);
  detailStatus(detail, 'Varying the recipe…');
  // P39: intent key scoped to this media + exact vary words.
  body.idempotency_key = intentKey(`image-vary-media-${img.id}`,
    `${img.id}|${prompt}|${seedRaw}`);
  try {
    const res = await (await apiFetch(`/media/${img.id}/vary`, {
      method: 'POST', headers: { 'Content-Type': 'application/json', ...detailKeyHeaders(bodyEl) },
      body: JSON.stringify(body),
    })).json();
    intentSettled(`image-vary-media-${img.id}`);
    const { item, saved } = addDetailResult(bodyEl, res, prompt);
    varyDrafts.delete(img.id);
    detailStatus(detail, '');
    openImageDetail(bodyEl, item);
    showToast(res.deduplicated && res.detail
      ? { type: 'info', title: res.detail }
      : { type: 'success', title: 'Varied image ready',
          message: saved ? undefined : 'The gallery list could not be saved in this browser.' });
  } catch (err) {
    intentSettled(`image-vary-media-${img.id}`, err);
    detailStatus(detail, err?.message || String(err));
    showToast({ type: 'error', title: 'Vary failed', message: err?.message || String(err) });
  } finally { setDetailBusy(detail, false); }
}

/**
 * Render the Image tab into a tab body.
 */
export async function renderImageTab(bodyEl) {
  const account = getSettingsAccount();
  const hostedGalleryKey = account ? `sangam-hosted-image-gallery:${account.cacheKey}` : null;
  const sessionImages = [];
  const refreshGallery = () => renderGallery(
    bodyEl, account?.signal.aborted ? [] : hostedGalleryKey ? getGallery(hostedGalleryKey) : sessionImages,
    account?.signal.aborted ? null : hostedGalleryKey,
  );
  bodyEl._sangamRefreshGallery = refreshGallery;
  bodyEl.innerHTML = `
    <div class="image-studio">
      <div class="image-studio-form">
        <textarea id="studioPrompt" name="prompt" rows="3" maxlength="2000" placeholder="Describe the image…" aria-label="Image prompt"></textarea>
        <div class="image-gen-row image-gen-controls">
        <select id="studioEngine" name="image-engine" class="provider-key-input" aria-label="Where the image is made" disabled aria-describedby="studioAvailability" title="Checking if image making is ready…">
          <option value="configured">Sangam's image maker</option>
          <option value="openrouter">OpenRouter</option>
        </select>
          <select id="studioStyle" name="image-style" class="provider-key-input" aria-label="Style" disabled aria-busy="true" title="Loading styles…"><option value="none">Loading styles…</option></select>
          <select id="studioSize" name="image-size" class="provider-key-input" aria-label="Size">
            <option value="1024x1024">Square 1024</option>
            <option value="1792x1024">Wide 1792×1024</option>
            <option value="1024x1792">Tall 1024×1792</option>
          </select>
          <button class="btn-primary" id="studioGenerate" type="button" disabled aria-describedby="studioAvailability" >Generate image</button>
        </div>
        <div id="studioHosted" hidden>
          <div class="image-gen-row">
            <input id="studioOpenRouterKey" class="provider-key-input" type="password" autocomplete="off"
                   maxlength="512" aria-describedby="studioHostedHint" aria-label="OpenRouter API key for this tab"
                   placeholder="OpenRouter API key for this tab">
            <button id="studioLoadModels" class="btn-secondary btn-sm" type="button" disabled>Load models</button>
          </div>
          <p id="studioHostedHint" class="settings-hint">Sangam keeps your key in this tab and sends it to OpenRouter when loading models or generating. Generation sends your prompt and may use credits.</p>
          <div class="image-gen-row">
            <select id="studioOpenRouterModel" name="image-model" class="provider-key-input" aria-label="OpenRouter image model" disabled>
              <option value="">Choose an image model</option>
            </select>
          </div>
          <p id="studioHostedStatus" class="settings-hint" role="status"></p>
        </div>
        <div class="image-gen-status hidden" id="studioStatus" role="status">Generating… this can take a minute.</div>
        <div class="image-gen-row image-avail-row">
          <p class="settings-hint" id="studioAvailability" role="status">Checking if image making is ready…</p>
          <button class="btn-secondary btn-sm" id="studioStatusRetry" type="button" hidden>Check again</button>
        </div>
      </div>
      <details class="advanced-section"><summary>Edit a photo — rotate, flip, resize (works without AI)</summary>
      <div class="image-ops">
        <p class="settings-hint">Pick a source image file, then run an operation. If an edit cannot be done here, Sangam says so plainly — never a fake image. Making a picture bigger on this device is a plain resize, not AI sharpening.</p>
        <div class="image-ops-files">
          <label>Source image <input type="file" id="opsSource" accept="image/*" aria-label="Source image"></label>
          <label>Mask (area to repaint) <input type="file" id="opsMask" accept="image/png" aria-label="Mask image"></label>
          <label>Extra references (image prompt) <input type="file" id="opsRefs" accept="image/*" multiple aria-label="Reference images"></label>
          <label>Second photo (compare) <input type="file" id="opsOther" accept="image/*" aria-label="Second photo"></label>
        </div>
        <p class="settings-hint">Remove background uses your provider when it offers it; otherwise it removes a solid backdrop colour locally — it is not AI segmentation. Erase an object with Inpaint: paint a mask over it and describe what should be there instead.</p>
        <div class="image-gen-row">
          <input type="text" id="opsPrompt" name="ops-prompt" class="provider-key-input" placeholder="Prompt, or words to write on the photo" aria-label="Image operation prompt">
        </div>
        <div class="image-gen-row">
          <select id="opsVaryStrength" name="ops-vary-strength" class="provider-key-input" aria-label="Vary strength">
            <option value="subtle">Vary subtle</option>
            <option value="strong">Vary strong</option>
          </select>
          <select id="opsUpscaleFactor" name="ops-upscale-factor" class="provider-key-input" aria-label="Make bigger size">
            <option value="1.5">Make bigger 1.5×</option>
            <option value="2">Make bigger 2×</option>
          </select>
        </div>
        <div class="image-gen-row">
          <button class="btn-secondary btn-sm" type="button" id="opsVary" aria-label="Vary — make a similar version of this photo">Vary</button>
          <button class="btn-secondary btn-sm" type="button" id="opsUpscale" aria-label="Make bigger: this photo" title="Uses your image engine when it can sharpen as it enlarges; otherwise a plain resize on this device — Sangam says which in the result.">Make bigger</button>
          <button class="btn-secondary btn-sm" type="button" id="opsInpaint" aria-label="Inpaint — repaint the masked area">Inpaint</button>
          <button class="btn-secondary btn-sm" type="button" id="opsOutpaint" aria-label="Outpaint — extend the photo edges">Outpaint</button>
          <button class="btn-secondary btn-sm" type="button" id="opsImagePrompt" aria-label="Image prompt — write a prompt from this photo">Image prompt</button>
          <button class="btn-secondary btn-sm" type="button" id="opsDescribe" aria-label="Describe this photo">Describe</button>
          <button class="btn-secondary btn-sm" type="button" id="opsRemoveBg">Remove background</button>
          <button class="btn-secondary btn-sm" type="button" id="opsCompare">Compare two photos</button>
        </div>
        <p class="settings-hint">These run on this device — no AI or key needed:</p>
        <div class="image-ops-group" role="group" aria-label="Turn, size and finish">
          <h4 class="image-ops-group-title">Turn, size and finish</h4>
          <div class="image-gen-row">
            <button class="btn-secondary btn-sm" type="button" id="opsRotate">Rotate 90°</button>
            <button class="btn-secondary btn-sm" type="button" id="opsFlip">Flip sideways</button>
            <button class="btn-secondary btn-sm" type="button" id="opsResize">Resize to 800×600</button>
            <button class="btn-secondary btn-sm" type="button" id="opsSquare">Square crop</button>
            <button class="btn-secondary btn-sm" type="button" id="opsFitSquare">Fit square (no crop)</button>
            <button class="btn-secondary btn-sm" type="button" id="opsPassport">Passport size</button>
            <button class="btn-secondary btn-sm" type="button" id="opsTrim">Trim plain edges</button>
            <button class="btn-secondary btn-sm" type="button" id="opsBorder">White border</button>
            <button class="btn-secondary btn-sm" type="button" id="opsRounded">Rounded corners</button>
            <button class="btn-secondary btn-sm" type="button" id="opsJpg">Smaller JPG</button>
            <button class="btn-secondary btn-sm" type="button" id="opsWatermark">Add text to photo</button>
          </div>
        </div>
        <div class="image-ops-group" role="group" aria-label="Colour and light">
          <h4 class="image-ops-group-title">Colour and light</h4>
          <div class="image-gen-row">
            <button class="btn-secondary btn-sm" type="button" id="opsGray">Black and white</button>
            <button class="btn-secondary btn-sm" type="button" id="opsBrighter">Brighter</button>
            <button class="btn-secondary btn-sm" type="button" id="opsContrast">More contrast</button>
            <button class="btn-secondary btn-sm" type="button" id="opsVivid">Vivid colour</button>
            <button class="btn-secondary btn-sm" type="button" id="opsSharpen">Sharpen</button>
            <button class="btn-secondary btn-sm" type="button" id="opsBlur">Blur a little</button>
            <button class="btn-secondary btn-sm" type="button" id="opsSepia">Sepia</button>
            <button class="btn-secondary btn-sm" type="button" id="opsInvert">Invert colours</button>
            <button class="btn-secondary btn-sm" type="button" id="opsDuotone">Duotone</button>
            <button class="btn-secondary btn-sm" type="button" id="opsVignette">Vignette</button>
            <button class="btn-secondary btn-sm" type="button" id="opsWarmer">Warmer</button>
            <button class="btn-secondary btn-sm" type="button" id="opsCooler">Cooler</button>
            <button class="btn-secondary btn-sm" type="button" id="opsFixDull">Fix dull photo</button>
            <button class="btn-secondary btn-sm" type="button" id="opsScan">Scan look</button>
          </div>
        </div>
        <div class="image-ops-group" role="group" aria-label="Looks and patterns">
          <h4 class="image-ops-group-title">Looks and patterns</h4>
          <div class="image-gen-row">
            <button class="btn-secondary btn-sm" type="button" id="opsPixel">Pixel art</button>
            <button class="btn-secondary btn-sm" type="button" id="opsSketch">Pencil sketch</button>
            <button class="btn-secondary btn-sm" type="button" id="opsPoster">Poster colours</button>
            <button class="btn-secondary btn-sm" type="button" id="opsMirror">Mirror art</button>
            <button class="btn-secondary btn-sm" type="button" id="opsHalftone">Newspaper dots</button>
            <button class="btn-secondary btn-sm" type="button" id="opsGrid">Drawing grid</button>
            <button class="btn-secondary btn-sm" type="button" id="opsContact">Contact sheet copies</button>
          </div>
        </div>
        <p class="settings-hint">Smaller JPG converts to JPG (clear areas become white) so the file is easier to share. Phone photos are turned the right way up automatically.</p>
        <div class="image-gen-status hidden" id="opsStatus" role="status"></div>
        <div id="opsDescribeOut"></div>
      </div>
      </details>
      <h3 class="gallery-title" tabindex="-1">Gallery</h3>
      <div class="image-gallery" id="imageGallery"></div>
      <div id="imageDetail" class="image-detail" hidden></div>
    </div>`;

  const promptEl = bodyEl.querySelector('#studioPrompt');
  const styleEl = bodyEl.querySelector('#studioStyle');
  const sizeEl = bodyEl.querySelector('#studioSize');
  const engineEl = bodyEl.querySelector('#studioEngine');
  const hostedPanel = bodyEl.querySelector('#studioHosted');
  const keyEl = bodyEl.querySelector('#studioOpenRouterKey');
  addPasswordShowHide(keyEl, 'key');
  const modelEl = bodyEl.querySelector('#studioOpenRouterModel');
  const loadModelsBtn = bodyEl.querySelector('#studioLoadModels');
  const hostedStatus = bodyEl.querySelector('#studioHostedStatus');
  const goBtn = bodyEl.querySelector('#studioGenerate');
  const statusEl = bodyEl.querySelector('#studioStatus');
  const availability = bodyEl.querySelector('#studioAvailability');
  const retryStatus = bodyEl.querySelector('#studioStatusRetry');
  const opButtons = bodyEl.querySelectorAll('.image-ops button');
  const sourceInput = bodyEl.querySelector('#opsSource');
  const maskInput = bodyEl.querySelector('#opsMask');
  const opsPrompt = bodyEl.querySelector('#opsPrompt');
  const opsStrength = bodyEl.querySelector('#opsVaryStrength');
  const opsFactor = bodyEl.querySelector('#opsUpscaleFactor');
  let available = false;
  let studioEnabled = false;
  let catalogRequest = null;
  let catalogBase = null;
  let catalogKey = null;
  let opsEnabled = false;
  let generating = false;
  let checkingStatus = true;
  let operationPending = false;
  let operationSubmitted = false;
  const usesOpenRouter = () => engineEl.value === 'openrouter';
  const generationDraft = () => [promptEl.value, styleEl.value || 'none', sizeEl.value, engineEl.value, modelEl.value];
  const operationDraft = () => [sourceInput.files[0], maskInput.files[0], opsPrompt.value, opsStrength.value, opsFactor.value];
  const differs = (current, submitted) => current.some((value, i) => value !== submitted[i]);
  let savedGeneration = generationDraft();
  let savedOperation = operationDraft();
  const updateDraft = () => setWorkspaceDraftStatus(bodyEl,
    differs(generationDraft(), savedGeneration) || differs(operationDraft(), savedOperation));
  bodyEl.querySelector('.image-studio-form').addEventListener('input', updateDraft);
  bodyEl.querySelector('.image-studio-form').addEventListener('change', updateDraft);
  bodyEl.querySelector('.image-ops').addEventListener('input', updateDraft);
  bodyEl.querySelector('.image-ops').addEventListener('change', updateDraft);
  const updatePending = () => bodyEl.toggleAttribute('data-workspace-pending-action', generating || operationSubmitted);
  const updateOpsButtons = () => opButtons.forEach((button) => { button.disabled = !opsEnabled || operationPending; });
  const canGenerate = () => usesOpenRouter()
    ? studioEnabled && !catalogRequest && catalogBase && catalogBase === secureImageApiBase()
      && catalogKey === keyEl.value.trim() && Boolean(modelEl.value)
    : available;
  function updateGenerationControls() {
    const hosted = usesOpenRouter();
    const safeBase = secureImageApiBase();
    hostedPanel.hidden = !hosted;
    styleEl.hidden = sizeEl.hidden = availability.hidden = hosted;
    retryStatus.hidden = hosted || available || checkingStatus;
    engineEl.disabled = !studioEnabled;
    engineEl.title = studioEnabled ? '' : 'Image making is not ready yet — see the note below';
    loadModelsBtn.disabled = !studioEnabled || !safeBase || !keyEl.value.trim() || Boolean(catalogRequest);
    loadModelsBtn.textContent = catalogBase === safeBase && catalogKey ? 'Refresh models' : 'Load models';
    keyEl.disabled = !safeBase;
    modelEl.disabled = !catalogBase || catalogBase !== safeBase || Boolean(catalogRequest);
    goBtn.disabled = !canGenerate() || generating;
    // Lane D: a disabled Generate must say why on the button itself.
    goBtn.title = generating ? 'Generating…'
      : canGenerate() ? ''
      : hosted ? 'Choose an image model first'
      : checkingStatus ? 'Checking if image making is ready…'
      : 'No image engine connected — connect one in Settings, or use “Edit a photo” below';
    goBtn.textContent = hosted ? 'Generate with OpenRouter' : 'Generate image';
    if (hosted && !safeBase) hostedStatus.textContent = 'Use HTTPS or a local Sangam server to enter an OpenRouter API key.';
  }

  // RAAD: the image prompt vanished on reload with no warning
  // (measured in Chromium). Keep the prompt words on this
  // device, account-scoped like chat drafts — the API-key field
  // in the same form is a password and is never stored. RAE-D:
  // engine/style/size/model and photo-edit words/picks reset
  // beside the kept prompt (measured desktop + 390px); keep
  // them too. Style/model options load later, so those picks
  // are held pending and re-applied when the options arrive.
  wireFormDraft(bodyEl, 'image-prompt', {
    only: '#studioPrompt, #studioEngine, #studioStyle, '
      + '#studioSize, #studioOpenRouterModel, #opsPrompt, '
      + '#opsVaryStrength, #opsUpscaleFactor',
    onRestore: () => { updateGenerationControls(); updateDraft(); },
  });

  function clearCatalog() {
    catalogBase = null;
    catalogKey = null;
    modelEl.replaceChildren(new Option('Choose an image model', ''));
    hostedStatus.textContent = '';
    updateDraft();
  }

  engineEl.addEventListener('change', updateGenerationControls);
  modelEl.addEventListener('change', updateGenerationControls);
  keyEl.addEventListener('input', () => {
    catalogRequest?.abort();
    catalogRequest = null;
    clearCatalog();
    updateGenerationControls();
  });
  account?.signal.addEventListener('abort', () => {
    catalogRequest?.abort();
    catalogRequest = null;
    keyEl.value = '';
    clearCatalog();
    updateGenerationControls();
    if (bodyEl.isConnected) refreshGallery();
  }, { once: true });
  loadModelsBtn.addEventListener('click', async () => {
    const key = keyEl.value.trim();
    const base = secureImageApiBase();
    if (!studioEnabled || !key || !base || catalogRequest) return;
    const retainCatalog = catalogBase === base && catalogKey === key;
    const selectedModel = retainCatalog ? modelEl.value : '';
    if (!retainCatalog) clearCatalog();
    const controller = new AbortController();
    catalogRequest = controller;
    hostedStatus.textContent = 'Loading OpenRouter image models…';
    updateGenerationControls();
    try {
      const data = await (await apiFetch('/image/status', {
        headers: { 'X-OpenRouter-API-Key': key }, cache: 'no-store', redirect: 'error', signal: controller.signal,
      })).json();
      if (catalogRequest !== controller || !bodyEl.isConnected) return;
      const entries = Array.isArray(data.openrouter_image_models) ? data.openrouter_image_models : [];
      const options = entries.map(({ id, name }) => {
        const label = id.endsWith(':free') ? `${name} (${id})` : name;
        return new Option(label, id);
      });
      modelEl.replaceChildren(new Option('Choose an image model', ''), ...options);
      if (entries.some(({ id }) => id === selectedModel)) modelEl.value = selectedModel;
      retryFormDraft(bodyEl);
      // P8-GAP-2: preselect the saved default image model when the
      // loaded catalogue offers it (never invent an unavailable one).
      if (!modelEl.value) {
        const preferred = getSetting('defaultImageModel');
        if (preferred && entries.some(({ id }) => id === preferred)) {
          modelEl.value = preferred;
        }
      }
      catalogBase = entries.length ? base : null;
      catalogKey = entries.length ? key : null;
      hostedStatus.textContent = modelEl.value ? 'OpenRouter image models refreshed.'
        : entries.length ? 'Choose an OpenRouter image model.' : 'No compatible text-to-image models are available.';
      updateDraft();
    } catch (error) {
      if (catalogRequest === controller && bodyEl.isConnected) {
        hostedStatus.textContent = retainCatalog ? `${error.message} The previous model list is still shown.` : error.message;
      }
    } finally {
      if (catalogRequest === controller) {
        catalogRequest = null;
        updateGenerationControls();
      }
    }
  });

  async function refreshStatus() {
    checkingStatus = true;
    retryStatus.disabled = true;
    studioEnabled = opsEnabled = false;
    updateOpsButtons();
    availability.textContent = 'Checking if image making is ready…';
    available = false;
    updateGenerationControls();
    try {
      const status = await (await apiFetch('/image/status')).json();
      const enabled = status.enabled === true;
      studioEnabled = opsEnabled = enabled;
      available = enabled && Boolean(status.engine && status.engine !== 'none');
      const styles = Array.isArray(status.styles) ? status.styles : [];
      const previousStyle = styleEl.value;
      styleEl.replaceChildren(...(styles.length ? styles.map((style) => new Option(style.name, style.id))
        : [new Option('No style', 'none')]));
      styleEl.disabled = false;
      styleEl.removeAttribute('aria-busy');
      styleEl.title = '';
      if (Array.from(styleEl.options).some((choice) => choice.value === previousStyle)) styleEl.value = previousStyle;
      if (previousStyle === savedGeneration[1]) savedGeneration[1] = styleEl.value;
      retryFormDraft(bodyEl);
      updateDraft();
      availability.textContent = available ? '' : 'No image engine connected — generation needs one (Settings), but “Edit a photo” below works without AI.';
    } catch (error) {
      const previousStyle = styleEl.value;
      styleEl.replaceChildren(new Option('No style', 'none'));
      styleEl.disabled = false;
      styleEl.removeAttribute('aria-busy');
      styleEl.title = '';
      if (previousStyle === savedGeneration[1]) savedGeneration[1] = styleEl.value;
      updateDraft();
      availability.textContent = error instanceof ApiError && error.status === 404
        ? 'Image generation is disabled. Enable it in Settings and check again.'
        : 'Could not check the image engine. Check again to retry.';
    } finally {
      checkingStatus = false;
      retryStatus.disabled = false;
      updateGenerationControls();
      updateOpsButtons();
    }
  }
  retryStatus.addEventListener('click', refreshStatus);
  refreshStatus();
  refreshGallery();

  goBtn.addEventListener('click', async () => {
    const submitted = generationDraft();
    const [draft, style, size, engine, model] = submitted;
    const hosted = engine === 'openrouter';
    const prompt = draft.trim();
    if (!canGenerate() || generating || account?.signal.aborted) return;
    if (!prompt) { showToast({ type: 'info', title: 'Describe the image first' }); markInvalid(promptEl); return; }
    generating = true;
    updatePending();
    goBtn.disabled = true;
    statusEl.classList.remove('hidden');
    // P39: one intent key per generation, scoped to the exact
    // form; kept only while the outcome is unknown.
    const genKey = intentKey('image-generate',
      [prompt, style, size, engine, model].join('|'));
    try {
      const response = await (hosted ? apiFetch('/image/generate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-OpenRouter-API-Key': keyEl.value.trim() },
        body: JSON.stringify({ prompt, openrouter_model: model, idempotency_key: genKey }),
        redirect: 'error',
        signal: account?.signal,
      }) : apiPost('/image/generate',
        { prompt, style, size, n: 1, idempotency_key: genKey }));
      const res = await response.json();
      intentSettled('image-generate');
      if (res.deduplicated && res.detail) {
        showToast({ type: 'info', title: res.detail });
      }
      const images = (res && res.images) || [];
      if (!images.length) throw new Error('No images returned');
      if (account?.signal.aborted) return;
      savedGeneration = submitted;
      updateDraft();
      let gallerySaved = true;
      images.forEach((img) => {
        // P3-36: the generation recipe rides with the gallery item so
        // the detail panel can show it (and re-run / vary from it)
        // without another fetch.
        const item = { id: img.id, url: img.url, filename: img.filename, size_bytes: img.size_bytes, prompt, recipe: img.recipe || null };
        if (!hosted) gallerySaved = addToGallery(item) && gallerySaved;
        else if (hostedGalleryKey) gallerySaved = addToGallery(item, hostedGalleryKey) && gallerySaved;
        else sessionImages.unshift({ ...item, ts: Date.now() });
      });
      if (!bodyEl.isConnected) return;
      refreshGallery();
      const cost = res.sidecar?.cost_usd;
      const message = hosted && typeof cost === 'number'
        ? `OpenRouter reported ${cost.toLocaleString(undefined, { style: 'currency', currency: 'USD', maximumFractionDigits: 6 })}.`
        : undefined;
      showToast({ type: 'success', title: 'Image ready',
        message: gallerySaved ? message
          : 'The gallery list could not be saved in this browser.' });
    } catch (err) {
      intentSettled('image-generate', err);
      if (bodyEl.isConnected && !account?.signal.aborted) {
        showToast({ type: 'error', title: 'Generation failed', message: err?.message || String(err) });
      }
    } finally {
      generating = false;
      updatePending();
      updateGenerationControls();
      statusEl.classList.add('hidden');
    }
  });
  // ---- Batch 7 image ops (vary / upscale / inpaint / outpaint / image-prompt / describe) ----
  const opsStatus = bodyEl.querySelector('#opsStatus');
  const opsDescribeOut = bodyEl.querySelector('#opsDescribeOut');
  function fileToB64(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result).split(',')[1] || '');
      reader.onerror = () => reject(new Error('Could not read file'));
      reader.readAsDataURL(file);
    });
  }
  function bindOperation(selector, action, { requiresPrompt = false, usesMask = false, fields, extraFields } = {}) {
    bodyEl.querySelector(selector).addEventListener('click', async () => {
      if (!opsEnabled || operationPending) return;
      const submitted = operationDraft();
      const [source, mask, draft, strength, factor] = submitted;
      if (!source) { showToast({ type: 'info', title: 'Pick a source image first' }); markInvalid(sourceInput); return; }
      const prompt = draft.trim();
      if (requiresPrompt && !prompt) { showToast({ type: 'info', title: 'Enter an operation prompt' }); markInvalid(opsPrompt); return; }
      operationPending = true;
      updateOpsButtons();
      opsStatus.textContent = 'Working…';
      opsStatus.classList.remove('hidden');
      let slot = `image-${action}`;
      try {
        const image_b64 = await fileToB64(source);
        const mask_b64 = usesMask && mask ? await fileToB64(mask) : null;
        if (!bodyEl.isConnected) return;
        operationSubmitted = true;
        updatePending();
        const body = { image_b64, ...fields?.({ prompt, strength, factor }),
          ...(usesMask && { mask_b64 }), ...(extraFields ? await extraFields() : {}) };
        // P38/P39: every op except deterministic compare spends
        // or saves per tap; one intent key scoped to the action,
        // its exact fields and the source file identity (never
        // the image bytes) replays instead of re-spending. Edit
        // buttons share one action, so the instruction is part
        // of both slot and scope.
        const keyed = action !== 'compare';
        slot = `image-${action}-${body.instruction || ''}`;
        if (keyed) {
          const fieldsScope = Object.entries(body)
            .filter(([name]) => !name.endsWith('_b64'))
            .map(([name, value]) => `${name}=${value}`).join('|');
          body.idempotency_key = intentKey(slot,
            `${action}|${fieldsScope}|${source.name}|${source.size}|${source.lastModified}`);
        }
        const res = await (await apiPost(`/image/${action}`, body)).json();
        if (keyed) intentSettled(slot);
        if (res.deduplicated && res.detail) {
          showToast({ type: 'info', title: res.detail });
        }
        if (action === 'compare') {
          opsDescribeOut.innerHTML = `<p>${res.identical_pixels ? 'The two photos are pixel-identical.'
            : `${Math.round((res.changed_pixel_share || 0) * 100)}% of pixels changed (average difference ${escapeHtml(String(res.mean_abs_diff))}).`}</p><p class="settings-hint">${escapeHtml(res.note || '')}${res.second_resized_for_compare ? ' The second photo was resized to match for the comparison.' : ''}</p>`;
          opsStatus.classList.add('hidden');
        } else if (action === 'describe') {
          opsDescribeOut.innerHTML = `<p>${escapeHtml(res.description || '')}</p><p class="settings-hint">Model: ${escapeHtml(res.model_id || '')}</p>`;
          opsStatus.classList.add('hidden');
        } else {
          const images = res.images || [];
          if (!images.length) throw new Error('No images returned');
          let gallerySaved = true;
          images.forEach((img) => { gallerySaved = addToGallery({ id: img.id, url: img.url, filename: img.filename, size_bytes: img.size_bytes, prompt: body.prompt || '' }) && gallerySaved; });
          if (bodyEl.isConnected) refreshGallery();
          opsStatus.textContent = (res.method ? `Done via ${res.method}.` : 'Done.')
            + (gallerySaved ? '' : ' The gallery list could not be saved in this browser.');
        }
        const [, savedMask, savedPrompt, savedStrength, savedFactor] = savedOperation;
        savedOperation = [
          source,
          usesMask ? mask : savedMask,
          Object.hasOwn(body, 'prompt') ? draft : savedPrompt,
          Object.hasOwn(body, 'strength') ? strength : savedStrength,
          Object.hasOwn(body, 'factor') ? factor : savedFactor,
        ];
        updateDraft();
      } catch (err) {
        intentSettled(slot, err);
        opsStatus.textContent = err?.message || String(err);
        if (bodyEl.isConnected) showToast({ type: 'error', title: 'Image operation failed', message: err?.message || String(err) });
      } finally {
        operationPending = operationSubmitted = false;
        updatePending();
        updateOpsButtons();
      }
    });
  }
  bindOperation('#opsVary', 'vary', { fields: ({ strength }) => ({ strength }) });
  bindOperation('#opsUpscale', 'upscale', { fields: ({ factor }) => ({ factor: Number(factor) }) });
  const maskedPrompt = { requiresPrompt: true, usesMask: true, fields: ({ prompt }) => ({ prompt }) };
  bindOperation('#opsInpaint', 'inpaint', maskedPrompt);
  bindOperation('#opsOutpaint', 'outpaint', maskedPrompt);
  bindOperation('#opsImagePrompt', 'image-prompt', { requiresPrompt: true, fields: ({ prompt }) => ({ prompt }),
    extraFields: async () => {
      const refs = [...(bodyEl.querySelector('#opsRefs')?.files || [])].slice(0, 4);
      return refs.length ? { references_b64: await Promise.all(refs.map(fileToB64)) } : {};
    } });
  bindOperation('#opsRemoveBg', 'remove-background', {});
  bindOperation('#opsCompare', 'compare', {
    extraFields: async () => {
      const other = bodyEl.querySelector('#opsOther')?.files?.[0];
      if (!other) throw new Error('Pick a second photo to compare');
      return { other_b64: await fileToB64(other) };
    } });
  bindOperation('#opsDescribe', 'describe', { fields: ({ prompt }) => ({ prompt: prompt || null }) });
  // P9-EXIST local photo edits (Pillow, provider-free).
  bindOperation('#opsRotate', 'edit', { fields: () => ({ instruction: 'rotate 90 degrees' }) });
  bindOperation('#opsFlip', 'edit', { fields: () => ({ instruction: 'flip horizontal' }) });
  bindOperation('#opsGray', 'edit', { fields: () => ({ instruction: 'black and white' }) });
  bindOperation('#opsResize', 'edit', { fields: () => ({ instruction: 'resize to 800x600' }) });
  // P15-CREATIVE local finishing (same provider-free edit route).
  bindOperation('#opsBrighter', 'edit', { fields: () => ({ instruction: 'brighter' }) });
  bindOperation('#opsContrast', 'edit', { fields: () => ({ instruction: 'more contrast' }) });
  bindOperation('#opsVivid', 'edit', { fields: () => ({ instruction: 'vivid colour' }) });
  bindOperation('#opsSharpen', 'edit', { fields: () => ({ instruction: 'sharpen' }) });
  bindOperation('#opsBlur', 'edit', { fields: () => ({ instruction: 'blur a little' }) });
  bindOperation('#opsSquare', 'edit', { fields: () => ({ instruction: 'crop to square' }) });
  bindOperation('#opsPixel', 'edit', { fields: () => ({ instruction: 'pixel art' }) });
  bindOperation('#opsSepia', 'edit', { fields: () => ({ instruction: 'sepia' }) });
  bindOperation('#opsInvert', 'edit', { fields: () => ({ instruction: 'invert colours' }) });
  bindOperation('#opsBorder', 'edit', { fields: () => ({ instruction: 'add white border' }) });
  bindOperation('#opsRounded', 'edit', { fields: () => ({ instruction: 'rounded corners' }) });
  bindOperation('#opsFitSquare', 'edit', { fields: () => ({ instruction: 'fit square' }) });
  bindOperation('#opsJpg', 'edit', { fields: () => ({ instruction: 'convert to jpg quality 80' }) });
  // P23-CREATIVE-EVERYDAY: duotone poster look + vignette.
  bindOperation('#opsDuotone', 'edit', { fields: () => ({ instruction: 'duotone' }) });
  bindOperation('#opsVignette', 'edit', { fields: () => ({ instruction: 'vignette' }) });
  // P24-CREATIVE-EVERYDAY: pencil sketch + posterize.
  bindOperation('#opsSketch', 'edit', { fields: () => ({ instruction: 'pencil sketch' }) });
  bindOperation('#opsPoster', 'edit', { fields: () => ({ instruction: 'posterize' }) });
  // P25-CREATIVE-EVERYDAY: fix dull photo + trim plain edges.
  bindOperation('#opsFixDull', 'edit', { fields: () => ({ instruction: 'fix dull photo' }) });
  bindOperation('#opsTrim', 'edit', { fields: () => ({ instruction: 'trim plain edges' }) });
  // P26-CREATIVE-EVERYDAY: warmer/cooler colour balance.
  bindOperation('#opsWarmer', 'edit', { fields: () => ({ instruction: 'warmer' }) });
  bindOperation('#opsCooler', 'edit', { fields: () => ({ instruction: 'cooler' }) });
  // P27-CREATIVE-EVERYDAY: scan look for notes/receipts.
  bindOperation('#opsScan', 'edit', { fields: () => ({ instruction: 'scan look' }) });
  // P28-CREATIVE-EVERYDAY: passport-size photo (centre crop).
  bindOperation('#opsPassport', 'edit', { fields: () => ({ instruction: 'passport size' }) });
  // P29-CREATIVE-EVERYDAY: mirror-half symmetry art.
  bindOperation('#opsMirror', 'edit', { fields: () => ({ instruction: 'mirror art' }) });
  // P30-CREATIVE-EVERYDAY: halftone newspaper dots.
  bindOperation('#opsHalftone', 'edit', { fields: () => ({ instruction: 'halftone' }) });
  // P31-CREATIVE-EVERYDAY: drawing grid over a photo.
  bindOperation('#opsGrid', 'edit', { fields: () => ({ instruction: 'drawing grid' }) });
  // P32-CREATIVE-EVERYDAY: copies of the photo on one sheet.
  bindOperation('#opsContact', 'edit', { fields: () => ({ instruction: 'contact sheet' }) });
  // P22-CREATIVE-EVERYDAY: name/date watermark from the prompt box.
  bindOperation('#opsWatermark', 'edit', { requiresPrompt: true,
    fields: ({ prompt }) => ({ instruction: `add text "${String(prompt || '').replace(/"/g, '')}"` }) });

  // FIX2-SCREENS: auto-focus only with a fine pointer — on a phone
  // it pops the keyboard over the screen the person just opened.
  setTimeout(() => { if (matchMedia('(pointer:fine)').matches && promptEl.getClientRects().length) promptEl.focus(); }, 0);
}

// Back-compat: composer image button now opens the studio tab
