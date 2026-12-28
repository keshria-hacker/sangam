/**
 * Sharing & distribution (P7-14) — Settings custom section
 * (Privacy & Data). Single-person distribution:
 *  - Publish-as-page: revocable, expiring public snapshot links for
 *    artifacts/notes (link shown once; only a hash is stored).
 *  - Embed widget: chat for your own sites, bound to a chat-scoped
 *    API token, origin allowlist + daily caps. The snippet never
 *    contains your API token.
 *  - Agent/prompt packages: export/import shareable JSON files.
 *  - Annotation eval loop: thumbs/corrections become a dataset you
 *    approve, then run against models.
 * Conventions as security.js: api* return the RAW Response.
 */
import { apiDelete, apiGet, apiPost, apiPut } from '../../shared/http.js';
import { showToast } from '../../shared/toast.js';
import { copyTextToClipboard, escapeHtml, syncRovingTabStops, plural } from '../../shared/utils.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { getSettingsAccount } from '../../shared/settings_store.js';

// P38-AUTO-AGENT: one idempotency key per user intent, scoped to
// the exact form content, kept only while the outcome is unknown
// (network failure, 409 still running) and rotated after a
// definitive answer — a deliberate re-run still runs, a lost
// response retried by hand re-shows the original instead of
// spending again. Copied per lazy module (learn.js precedent).
const intentKeys = new Map();
// RY-D/RZ-C: re-importing the same package silently duplicated
// every agent/prompt/notebook. The guard was session-only, so a
// reload duplicated again; it is now a bounded per-account
// record on this device (content hash + when + whether the file
// was exported from this account), so the ask survives reload.
// Only hashes are kept — never package contents. If storage is
// blocked, the in-memory mirror still guards this session.
const PACKAGE_RECORD_LIMIT = 50;
const packageRecordMirror = new Map();
function packageRecordKey() {
  const account = getSettingsAccount();
  return account?.cacheKey
    ? `sangam:package-imports:${account.cacheKey}` : null;
}
function readPackageRecords() {
  const key = packageRecordKey();
  if (key) {
    try {
      const parsed = JSON.parse(localStorage.getItem(key) || '[]');
      if (Array.isArray(parsed)) {
        return parsed.filter((r) => r && typeof r.hash === 'string');
      }
    } catch { /* blocked/corrupt storage: mirror below */ }
  }
  return [...packageRecordMirror.values()];
}
function writePackageRecords(records) {
  const bounded = records.slice(-PACKAGE_RECORD_LIMIT);
  packageRecordMirror.clear();
  for (const record of bounded) packageRecordMirror.set(record.hash, record);
  const key = packageRecordKey();
  if (!key) return;
  try {
    localStorage.setItem(key, JSON.stringify(bounded));
  } catch { /* storage full/blocked: mirror still guards */ }
}
function rememberPackage(hash, kind) {
  if (!hash) return;
  const records = readPackageRecords()
    .filter((r) => r.hash !== hash);
  records.push({ hash, kind, at: new Date().toISOString() });
  writePackageRecords(records);
}
function packageRecord(hash) {
  return hash
    ? readPackageRecords().find((r) => r.hash === hash) || null
    : null;
}
async function packageContentHash(pkg) {
  if (typeof pkg.checksum === 'string' && pkg.checksum) return pkg.checksum;
  // No checksum in the file: hash the items ourselves so the
  // same content is still recognised after reload.
  const stable = (value) => (Array.isArray(value)
    ? `[${value.map(stable).join(',')}]`
    : value && typeof value === 'object'
      ? `{${Object.keys(value).sort()
        .map((k) => `${JSON.stringify(k)}:${stable(value[k])}`).join(',')}}`
      : JSON.stringify(value) ?? 'null');
  const text = stable(pkg.items ?? pkg);
  try {
    const digest = await crypto.subtle.digest(
      'SHA-256', new TextEncoder().encode(text));
    return [...new Uint8Array(digest)]
      .map((b) => b.toString(16).padStart(2, '0')).join('');
  } catch {
    // Plain-HTTP LAN has no crypto.subtle; a simple content
    // hash still recognises the same file on this device.
    let hash = 5381;
    for (let i = 0; i < text.length; i += 1) {
      hash = ((hash * 33) ^ text.charCodeAt(i)) >>> 0;
    }
    return `local-${text.length}-${hash.toString(16)}`;
  }
}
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

// P27-UI20: mark + focus the blamed field (toast/status words stay);
// typing or picking clears it. Copied per lazy module, as rounds 17-19.
function markInvalid(field) {
  if (!field) return;
  field.setAttribute('aria-invalid', 'true');
  const clear = () => field.removeAttribute('aria-invalid');
  field.addEventListener('input', clear, { once: true });
  field.addEventListener('change', clear, { once: true });
  field.focus();
}

// One run in flight per button: publish/embed/eval double-clicks
// created two public links, two widgets, or two paid eval runs.
const once = async (btn, run) => {
  if (!btn || btn.disabled) return;
  btn.disabled = true;
  try { await run(); } finally { if (btn.isConnected) btn.disabled = false; }
};


function fmtDate(iso) {
  if (!iso) return 'never';
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleString();
}

async function jsonOrThrow(response) {
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.detail || 'Something went wrong. Try again.');
  return data;
}

export async function renderDistributionSection(container, notice = '', focusSelector = '') {
  const wrap = document.createElement('div');
  wrap.className = 'sp-custom-section';
  wrap.innerHTML = `
    <h3 class="sp-section-title"><i class="fa-solid fa-share-nodes" aria-hidden="true"></i> Sharing &amp; distribution</h3>
    <p class="settings-hint">Publish a page, put a chat on your own site, share agents, prompts and notebooks as files, and turn your thumbs-up/down corrections into test sets. You can turn any of these off again — nothing here exposes your account, files or memory.</p>
    <div class="sp-section-body" data-dist-body><p class="settings-hint" role="status">Loading sharing settings…</p></div>
    <p role="status" data-dist-status></p>`;
  container.appendChild(wrap);
  const body = wrap.querySelector('[data-dist-body]');
  const status = wrap.querySelector('[data-dist-status]');
  const say = (msg) => { status.textContent = msg; };
  const fail = (err) => showToast({ type: 'error', title: 'Sharing', message: err.message });

  let pages = []; let widgets = []; let datasets = [];
  let artifacts = []; let notes = []; let tokens = []; let agents = [];
  let publishTotals = { artifacts: 0, notes: 0 };
  try {
    // Round S-D: one overview answer instead of seven requests
    // across five lazily-loaded route modules — cold, the slowest
    // first-hit import (dropdown-only data) gated the whole
    // section for ~5.5 s measured in Chromium.
    const overview = await jsonOrThrow(await apiGet('/distribution/overview'));
    ({ pages, widgets, datasets, artifacts, notes, tokens, agents } = overview);
    publishTotals = overview.publish_totals
      || { artifacts: artifacts.length, notes: notes.length };
  } catch (err) {
    body.innerHTML = `<p class="settings-hint" role="alert">Could not load sharing settings: ${escapeHtml(err.message)}</p>
      <button class="btn-secondary btn-sm" type="button" data-dist-retry>Try again</button>`;
    body.querySelector('[data-dist-retry]')?.addEventListener('click', () => {
      body.innerHTML = ''; renderDistributionSection(container).then(() => wrap.remove());
    });
    return;
  }
  if (!wrap.isConnected) return;

  const chatTokens = tokens.filter((t) => !t.revoked_at
    && (t.scopes || []).includes('chat') && !(t.scopes || []).includes('admin-lite'));
  // Round Y-B: picker searches/pages every artifact+note on the
  // server (was first 100, rest unreachable). State lives here so
  // Load more appends and search replaces, honestly counted.
  let pubArtifacts = [...artifacts]; let pubNotes = [...notes];
  let pubTotals = { ...publishTotals }; let pubQuery = '';
  const sourceOptions = () => [
    ...pubArtifacts.map((a) => `<option value="artifact:${escapeHtml(a.id)}">Artifact — ${escapeHtml(a.title)}</option>`),
    ...pubNotes.map((n) => `<option value="note:${escapeHtml(n.id)}">Note — ${escapeHtml(n.title)}</option>`),
  ].join('');

  const pageRow = (p) => `
      <div class="provider-status-row">
        <span class="provider-label">${escapeHtml(p.title)}</span>
        <span class="provider-state">${p.revoked ? 'revoked' : (p.expired ? 'expired' : `live · ${p.view_count} views · expires ${escapeHtml(fmtDate(p.expires_at))}`)}</span>
        ${p.revoked ? '' : `<button class="btn-secondary btn-sm" data-dist-action data-pub-diff="${escapeHtml(p.id)}" aria-label="What changed in published page ${escapeHtml(p.title)}">What changed?</button>
        <button class="btn-secondary btn-sm" data-dist-action data-pub-republish="${escapeHtml(p.id)}" data-pub-title="${escapeHtml(p.title)}" data-pub-expires="${escapeHtml(p.expires_at || '')}" aria-label="Republish ${escapeHtml(p.title)}">Republish</button>
        <button class="btn-secondary btn-sm" data-dist-action data-pub-revoke="${escapeHtml(p.id)}" aria-label="Revoke published page ${escapeHtml(p.title)}">Revoke</button>`}
      </div>`;
  const widgetRow = (w) => `
      <div class="provider-status-row">
        <span class="provider-label">${escapeHtml(w.name)}</span>
        <span class="provider-state">${w.revoked ? 'revoked' : `${w.enabled ? 'on' : 'off'} · ${escapeHtml(w.origins.join(', '))} · today ${w.today.messages}/${w.daily_message_limit} messages`}</span>
        ${w.revoked ? '' : `<button class="btn-secondary btn-sm" data-dist-action data-emb-usage="${escapeHtml(w.id)}" aria-label="Last 7 days for widget ${escapeHtml(w.name)}">Last 7 days</button>
        <button class="btn-secondary btn-sm" data-dist-action data-emb-toggle="${escapeHtml(w.id)}" data-enabled="${w.enabled}" aria-label="Turn ${w.enabled ? 'off' : 'on'} widget ${escapeHtml(w.name)}">${w.enabled ? 'Turn off' : 'Turn on'}</button>
        <button class="btn-secondary btn-sm" data-dist-action data-emb-revoke="${escapeHtml(w.id)}" aria-label="Revoke widget ${escapeHtml(w.name)}">Revoke</button>`}
      </div>`;

  body.innerHTML = `
    <h4>Published pages</h4>
    <p class="settings-hint">A frozen snapshot behind an unguessable link. Editing the original does not change the page; republish to update (the old link dies). Links are shown once.</p>
    <div class="sp-row">
      <input data-pub-search type="search" placeholder="Search artifacts and notes to publish" aria-label="Search artifacts and notes to publish" maxlength="200" style="flex:1;min-height:var(--touch-target)">
    </div>
    <div class="sp-row">
      <select data-pub-source aria-label="Artifact or note to publish" style="min-height:var(--touch-target)">${sourceOptions() || '<option value="">No artifacts or notes yet</option>'}</select>
      <select data-pub-expiry aria-label="Link expiry" style="min-height:var(--touch-target)">
        <option value="24">Expires in 1 day</option>
        <option value="168" selected>Expires in 7 days</option>
        <option value="720">Expires in 30 days</option>
        <option value="0">Never expires</option>
      </select>
      <button class="btn-secondary btn-sm" style="min-height:var(--touch-target)" data-pub-create ${sourceOptions() ? '' : 'disabled title="Create an artifact or note first"'}>Publish</button>
    </div>
    <p class="settings-hint" role="status" data-pub-count></p>
    <p><button class="btn-secondary btn-sm" type="button" style="min-height:var(--touch-target)" data-pub-more hidden>Load more</button></p>
    <div class="sp-row">
      <input data-pub-desc placeholder="Short description shown on the page (optional)" aria-label="Page description" maxlength="300" style="flex:1;min-height:var(--touch-target)">
    </div>
    <div data-pub-result></div>
    <div data-pub-list>${pages.map(pageRow).join('') || '<p class="settings-hint">Nothing published yet.</p>'}</div>

    <div data-pub-diff-out></div>
    <p><button class="btn-secondary btn-sm" data-revoke-all>Revoke everything (all pages + widgets)</button></p>

    <h4>Embed chat on your site</h4>
    <p class="settings-hint">Uses a chat-only key from Security (delete the key and the widget stops), works only on websites you list, and has daily message and spend limits. The widget cannot reach your tools, files or memory.</p>
    <div class="sp-row">
      <input data-emb-name placeholder="Widget name" aria-label="Widget name" maxlength="100">
      <select data-emb-token aria-label="API token">${chatTokens.map((t) =>
        `<option value="${escapeHtml(t.id)}">${escapeHtml(t.name)} (${escapeHtml(t.prefix)}…)</option>`).join('')
        || '<option value="">Create a chat-only key in Security first</option>'}</select>
      <select data-emb-agent aria-label="Agent (optional)"><option value="">Plain chat (default model)</option>
        ${agents.map((a) => `<option value="${escapeHtml(a.id)}">${escapeHtml(a.name)}</option>`).join('')}</select>
    </div>
    <div class="sp-row">
      <input data-emb-origins placeholder="Websites allowed, comma-separated — https://example.com" aria-label="Websites allowed" style="flex:1">
      <input data-emb-limit type="number" value="100" min="1" aria-label="Daily message limit" title="Daily message limit">
      <input data-emb-cap type="number" value="1" min="0" step="0.1" aria-label="Daily spend cap in USD" title="Daily spend cap (USD, worst-case)">
      <button class="btn-secondary btn-sm" data-emb-create ${chatTokens.length ? '' : 'disabled aria-describedby="embCreateHint"'}>Create widget</button>
    </div>
    ${chatTokens.length ? '' : '<p class="settings-hint" id="embCreateHint">Create widget turns on after you make a chat-only key in Security.</p>'}
    <div data-emb-result></div>
    <div data-emb-list>${widgets.map(widgetRow).join('') || '<p class="settings-hint">No widgets yet.</p>'}</div>

    <h4>Agent &amp; prompt packages</h4>
    <p class="settings-hint">Export all your agents and prompts as one shareable JSON file (checksum-protected; no ids, keys or knowledge links inside). Importing never grants automatic tool approval.</p>
    <div class="sp-row">
      <button class="btn-secondary btn-sm" data-pkg-export>Export package</button>
      <label class="btn-secondary btn-sm">Import package
        <input type="file" accept="application/json,.json" data-pkg-import class="sr-only"></label>
    </div>

    <h4>Test sets from your ratings</h4>
    <p class="settings-hint">Your thumbs-up/down ratings and corrections become test cases. Build a set (a dataset), approve it — approval is what allows model spend — then run it against models.</p>
    <div class="sp-row">
      <input data-eval-name placeholder="Dataset name (optional)" aria-label="Dataset name" maxlength="120">
      <button class="btn-secondary btn-sm" data-eval-build>Build from my ratings</button>
    </div>
    <div data-eval-list>${datasets.map((d) => `
      <div class="provider-status-row">
        <span class="provider-label">${escapeHtml(d.name)}</span>
        <span class="provider-state">${d.case_count} cases · ${d.source.up || 0} up / ${d.source.down || 0} down · ${d.approved ? 'approved' : 'not approved'}</span>
        ${d.approved ? `<input data-eval-models="${escapeHtml(d.id)}" placeholder="Model IDs, comma-separated" aria-label="Models to run for dataset ${escapeHtml(d.name)}">
        <button class="btn-secondary btn-sm" data-dist-action data-eval-run="${escapeHtml(d.id)}" aria-label="Run dataset ${escapeHtml(d.name)}">Run</button>`
        : `<button class="btn-secondary btn-sm" data-dist-action data-eval-approve="${escapeHtml(d.id)}" aria-label="Approve dataset ${escapeHtml(d.name)}">Approve</button>`}
        <button class="btn-secondary btn-sm" data-dist-action data-eval-delete="${escapeHtml(d.id)}" aria-label="Delete dataset ${escapeHtml(d.name)}">Delete</button>
      </div>`).join('') || '<p class="settings-hint">No test sets yet — rate some replies first.</p>'}</div>
    <div data-eval-result></div>`;

  // P17-UI10: each named list is one Tab stop (arrows move within).
  for (const sel of ['[data-pub-list]', '[data-emb-list]', '[data-eval-list]']) {
    syncRovingTabStops(body.querySelector(sel), '[data-dist-action]');
  }
  // RU-D: refresh used to throw away the result message and the
  // keyboard focus with the old wrap — "Revoked 2 pages…" was
  // said into an element removed a moment later, so the owner
  // saw an empty status and focus fell to the page body. The
  // notice and a focus target now ride into the fresh render.
  const refresh = (message = '', focus = '') => {
    body.innerHTML = '';
    renderDistributionSection(container, message, focus).then(() => wrap.remove());
  };
  if (notice) say(notice);
  if (focusSelector) body.querySelector(focusSelector)?.focus();
  const showOnce = (selector, label, text) => {
    const host = body.querySelector(selector);
    host.innerHTML =
      `<p class="settings-hint">${escapeHtml(label)} — copy it now, it will not be shown again:</p>
       <textarea readonly rows="3" style="width:100%" aria-label="${escapeHtml(label)}">${escapeHtml(text)}</textarea>
       <button type="button" class="btn-secondary btn-sm" data-show-once-copy>Copy</button>
       <span class="settings-hint" role="status"></span>`;
    // LAN-safe helper: paired phone over plain HTTP has no
    // navigator.clipboard, and this text is shown only once.
    host.querySelector('[data-show-once-copy]').addEventListener('click', async (ev) => {
      const status = host.querySelector('[role="status"]');
      try {
        await copyTextToClipboard(text);
        status.textContent = 'Copied.';
      } catch {
        host.querySelector('textarea').select();
        status.textContent = 'Copy failed — the text is selected; copy it manually now.';
      }
      ev.currentTarget.focus();
    });
  };


  // Round S-D: after Publish / Republish / Create widget the list
  // below used to keep saying "Nothing published yet" / "No
  // widgets yet" until the section was re-entered — and a full
  // re-render would wipe the link/snippet shown only once. Refresh
  // just the list, in place.
  const refreshPages = async () => {
    try {
      const data = await jsonOrThrow(await apiGet('/distribution/pages'));
      const list = body.querySelector('[data-pub-list]');
      list.innerHTML = data.pages.map(pageRow).join('')
        || '<p class="settings-hint">Nothing published yet.</p>';
      syncRovingTabStops(list, '[data-dist-action]');
      bindPages();
    } catch { /* the shown-once link stays; list catches up on re-entry */ }
  };
  const refreshWidgets = async () => {
    try {
      const data = await jsonOrThrow(await apiGet('/distribution/embeds'));
      const list = body.querySelector('[data-emb-list]');
      list.innerHTML = data.widgets.map(widgetRow).join('')
        || '<p class="settings-hint">No widgets yet.</p>';
      syncRovingTabStops(list, '[data-dist-action]');
      bindWidgets();
    } catch { /* the shown-once snippet stays; list catches up on re-entry */ }
  };

  const pubSelect = body.querySelector('[data-pub-source]');
  const pubCreate = body.querySelector('[data-pub-create]');
  const pubMore = body.querySelector('[data-pub-more]');
  const pubCount = body.querySelector('[data-pub-count]');
  const syncPicker = (keepValue = '') => {
    const shown = pubArtifacts.length + pubNotes.length;
    const total = pubTotals.artifacts + pubTotals.notes;
    pubSelect.innerHTML = sourceOptions() || `<option value="">${pubQuery
      ? 'No matches — try another search' : 'No artifacts or notes yet'}</option>`;
    if (keepValue && [...pubSelect.options].some((o) => o.value === keepValue)) {
      pubSelect.value = keepValue;
    }
    pubCreate.disabled = !sourceOptions();
    pubCount.textContent = total
      ? `Showing ${shown} of ${total} artifacts and notes${pubQuery ? ' matching your search' : ''}.`
      : (pubQuery ? 'No artifacts or notes match your search.' : '');
    const more = pubArtifacts.length < pubTotals.artifacts
      || pubNotes.length < pubTotals.notes;
    pubMore.hidden = !more;
    pubMore.setAttribute('aria-label',
      `Load more artifacts and notes to publish, showing ${shown} of ${total}`);
  };
  syncPicker();
  let pubSeq = 0; let pubTimer = null;
  const loadPicker = async (append) => {
    const seq = ++pubSeq;
    const offset = append
      ? Math.max(pubArtifacts.length, pubNotes.length) : 0;
    pubMore.disabled = true;
    try {
      const params = new URLSearchParams({
        q: pubQuery, offset: String(offset), limit: '100' });
      const data = await jsonOrThrow(await apiGet(
        `/distribution/publish-sources?${params}`));
      if (seq !== pubSeq || !wrap.isConnected) return;
      const keep = pubSelect.value;
      if (append) {
        const seenA = new Set(pubArtifacts.map((a) => a.id));
        const seenN = new Set(pubNotes.map((n) => n.id));
        pubArtifacts.push(...data.artifacts.filter((a) => !seenA.has(a.id)));
        pubNotes.push(...data.notes.filter((n) => !seenN.has(n.id)));
      } else { pubArtifacts = data.artifacts; pubNotes = data.notes; }
      pubTotals = data.totals;
      syncPicker(keep);
      if (append) pubSelect.focus();
    } catch (err) {
      if (seq === pubSeq) {
        say('Could not load more to publish — the list above is still here. Try again.');
        fail(err);
      }
    } finally { if (seq === pubSeq) pubMore.disabled = false; }
  };
  body.querySelector('[data-pub-search]')?.addEventListener('input', (e) => {
    clearTimeout(pubTimer);
    pubTimer = setTimeout(() => {
      pubQuery = e.target.value.trim();
      loadPicker(false);
    }, 250);
  });
  pubMore?.addEventListener('click', () => loadPicker(true));

  body.querySelector('[data-pub-create]')?.addEventListener('click',
    (event) => once(event.currentTarget, async () => {
    const [kind, sourceId] = pubSelect.value.split(':');
    if (!kind || !sourceId) return;
    const label = pubSelect.selectedOptions[0]?.textContent || 'this page';
    const expiry = body.querySelector('[data-pub-expiry]').selectedOptions[0]?.textContent || '';
    // Publish always asks first (never Always): anyone with the
    // link can read this snapshot until it expires or is revoked.
    if (!await showConfirmDialog({
      title: `Publish "${label}"?`,
      message: `Anyone with the link can read this snapshot. ${expiry}. You can revoke it any time.`,
      confirmLabel: 'Publish', danger: false,
    })) return;
    try {
      const pubBody = {
        kind, source_id: sourceId,
        description: body.querySelector('[data-pub-desc]')?.value.trim() || '',
        expires_in_hours: Number(body.querySelector('[data-pub-expiry]').value),
      };
      const data = await jsonOrThrow(await apiPost('/distribution/pages', {
        ...pubBody,
        idempotency_key: intentKey('pub-create', JSON.stringify(pubBody)),
      }));
      intentSettled('pub-create');
      if (data.deduplicated) {
        say(data.detail || 'Already published — not published twice. The link was shown once; republish for a new link.');
      } else {
        showOnce('[data-pub-result]', 'Published link', data.url);
        say('Page published.');
        refreshPages();
      }
    } catch (err) { fail(err); }
    }));
  const bindPages = () => {
    body.querySelectorAll('[data-pub-revoke]').forEach((btn) =>
      btn.addEventListener('click', () => once(btn, async () => {
      if (!await showConfirmDialog({ title: 'Revoke link?', message: 'Anyone with this link will immediately lose access.', confirmLabel: 'Revoke link' })) return;
      try { await jsonOrThrow(await apiDelete(`/distribution/pages/${btn.dataset.pubRevoke}`));
        refresh('Published link revoked. Anyone with it has lost access.', '[data-revoke-all]'); }
      catch (err) { fail(err); }
      })));
    body.querySelectorAll('[data-pub-republish]').forEach((btn) =>
      btn.addEventListener('click', () => once(btn, async () => {
      // RX-D: republish kills the old link at once, so it confirms
      // like Revoke does — and it keeps the page's own expiry
      // deadline. It used to silently reset every page (even
      // "Never expires") to 7 days with no warning.
      const expiresAt = btn.dataset.pubExpires || '';
      const remainingMs = expiresAt ? Date.parse(expiresAt) - Date.now() : 0;
      const keepHours = !expiresAt ? 0
        : remainingMs > 0 ? Math.max(1, Math.ceil(remainingMs / 3600000))
        : Number(body.querySelector('[data-pub-expiry]')?.value ?? 168);
      const expiryWords = !expiresAt ? 'The new link also never expires.'
        : remainingMs > 0 ? `The new link keeps about the same expiry (${fmtDate(expiresAt)}).`
        : 'The new link uses the Link expiry choice above.';
      if (!await showConfirmDialog({
        title: `Republish "${btn.dataset.pubTitle || 'this page'}"?`,
        message: `Anyone with the old link will immediately lose access; only the new link works. ${expiryWords}`,
        confirmLabel: 'Republish', danger: false,
      })) return;
      try {
        const slot = `pub-republish-${btn.dataset.pubRepublish}`;
        const data = await jsonOrThrow(await apiPost(
          `/distribution/pages/${btn.dataset.pubRepublish}/republish`,
          { expires_in_hours: keepHours,
            idempotency_key: intentKey(slot, `${btn.dataset.pubRepublish}:${keepHours}`) }));
        intentSettled(slot);
        if (data.deduplicated) {
          say(data.detail || 'Already republished — the link from the first answer is still live.');
        } else {
          showOnce('[data-pub-result]', 'New published link (old link is dead)', data.url);
        refreshPages();
        }
      } catch (err) { fail(err); }
      })));

    body.querySelectorAll('[data-pub-diff]').forEach((btn) => btn.addEventListener('click', async () => {
      const out = body.querySelector('[data-pub-diff-out]');
      try {
        const data = await jsonOrThrow(await apiGet(`/distribution/pages/${btn.dataset.pubDiff}/diff`));
        out.innerHTML = data.source_gone
          ? `<p class="settings-hint">${escapeHtml(data.detail)}</p>`
          : (data.changed
            ? `<p class="settings-hint">Changed since publishing (${data.published_chars} → ${data.current_chars} characters). Republishing replaces the snapshot and kills the old link.</p>
               <pre style="white-space:pre-wrap;overflow-wrap:anywhere">${escapeHtml(data.diff)}</pre>`
            : '<p class="settings-hint">No changes since publishing.</p>');
      } catch (err) { fail(err); }
    }));
  };
  body.querySelector('[data-revoke-all]')?.addEventListener('click',
    (event) => once(event.currentTarget, async () => {
    if (!await showConfirmDialog({ title: 'Revoke everything?', message: 'Every published page link and embedded chat stops working immediately.', confirmLabel: 'Revoke everything' })) return;
    try {
      const data = await jsonOrThrow(await apiPost('/distribution/revoke-all', { pages: true, embeds: true }));
      refresh(`Revoked ${data.pages_revoked} ${data.pages_revoked === 1 ? 'page' : 'pages'} and ${data.embeds_revoked} ${data.embeds_revoked === 1 ? 'widget' : 'widgets'}.`,
        '[data-revoke-all]');
    } catch (err) { fail(err); }
    }));
  const bindWidgets = () => {
    body.querySelectorAll('[data-emb-usage]').forEach((btn) => btn.addEventListener('click', async () => {
      try {
        const data = await jsonOrThrow(await apiGet(`/distribution/embeds/${btn.dataset.embUsage}/usage?days=7`));
        say(`Last 7 days: ${data.total_messages} messages, about $${data.total_est_cost_usd} estimated.`);
      } catch (err) { fail(err); }
    }));
    body.querySelectorAll('[data-emb-toggle]').forEach((btn) =>
      btn.addEventListener('click', () => once(btn, async () => {
      try {
        const turningOn = btn.dataset.enabled !== 'true';
        await jsonOrThrow(await apiPut(`/distribution/embeds/${btn.dataset.embToggle}`,
          { enabled: turningOn }));
        refresh(turningOn ? 'Widget turned on.' : 'Widget turned off.',
          `[data-emb-toggle="${btn.dataset.embToggle}"]`);
      } catch (err) { fail(err); }
      })));
    body.querySelectorAll('[data-emb-revoke]').forEach((btn) =>
      btn.addEventListener('click', () => once(btn, async () => {
      if (!await showConfirmDialog({ title: 'Revoke widget?', message: 'The embedded chat will stop working everywhere immediately.', confirmLabel: 'Revoke widget' })) return;
      try { await jsonOrThrow(await apiDelete(`/distribution/embeds/${btn.dataset.embRevoke}`));
        refresh('Widget revoked. The embedded chat has stopped everywhere.', '[data-revoke-all]'); }
      catch (err) { fail(err); }
      })));
  };
  bindPages();
  bindWidgets();
  body.querySelector('[data-emb-create]')?.addEventListener('click',
    (event) => once(event.currentTarget, async () => {
    const originsInput = body.querySelector('[data-emb-origins]');
    if (!originsInput.value.split(',').some((s) => s.trim())) {
      fail(new Error('List at least one allowed origin, like https://example.com.'));
      markInvalid(originsInput);
      return;
    }
    const originList = originsInput.value.split(',').map((s) => s.trim()).filter(Boolean);
    if (originList.length > 10
        || originList.some((o) => !/^https?:\/\/(?:[a-zA-Z0-9.-]+|\[[a-fA-F0-9:]+\])(?::[0-9]{1,5})?\/?$/.test(o))) {
      fail(new Error('Websites allowed must be up to 10 addresses like https://example.com, with no page path. Nothing was created.'));
      markInvalid(originsInput);
      return;
    }
    // RX-D: a daily limit of 0 silently became 100 and a cleared
    // spend cap silently became $0 — the widget then ran with
    // limits the owner never chose. Refuse plainly, field named.
    const limitInput = body.querySelector('[data-emb-limit]');
    const limit = Number(limitInput.value);
    if (!Number.isInteger(limit) || limit < 1 || limit > 100000) {
      fail(new Error('Daily message limit must be a whole number from 1 to 100,000. Nothing was created.'));
      markInvalid(limitInput);
      return;
    }
    const capInput = body.querySelector('[data-emb-cap]');
    const cap = capInput.value.trim() === '' ? NaN : Number(capInput.value);
    if (!Number.isFinite(cap) || cap < 0 || cap > 10000) {
      fail(new Error('Daily spend cap must be from 0 to 10,000 dollars (0 means no paid models). Nothing was created.'));
      markInvalid(capInput);
      return;
    }
    try {
      const embBody = {
        name: body.querySelector('[data-emb-name]').value.trim() || 'Website chat',
        pat_id: body.querySelector('[data-emb-token]').value,
        agent_id: body.querySelector('[data-emb-agent]').value || null,
        origins: originList,
        daily_message_limit: limit,
        daily_usd_cap: cap,
      };
      const data = await jsonOrThrow(await apiPost('/distribution/embeds', {
        ...embBody,
        idempotency_key: intentKey('emb-create', JSON.stringify(embBody)),
      }));
      intentSettled('emb-create');
      if (data.deduplicated) {
        say(data.detail || 'Already created — not created twice. The snippet was shown once.');
      } else {
        showOnce('[data-emb-result]', 'Embed snippet for your site', data.snippet);
        say('Widget created.');
        refreshWidgets();
      }
    } catch (err) { fail(err); }
    }));
  body.querySelector('[data-pkg-export]').addEventListener('click',
    (event) => once(event.currentTarget, async () => {
    try {
      const response = await apiPost('/distribution/packages/export', { all: true });
      if (!response.ok) throw new Error((await response.json().catch(() => ({}))).detail || 'Export failed');
      const blob = await response.blob();
      // RAY-D: a 200 error page saved as sangam-package.json
      // (genuine application/json keeps its file); empty too.
      if (blob.size === 0) throw new Error('The package export came back empty, so nothing was downloaded. Try again.');
      if (blob.type.startsWith('text/html')
          || /\+json(;|$)/.test(blob.type)
          || blob.type.startsWith('application/problem+json')
          || blob.type.startsWith('application/problem+xml')
          || blob.type.startsWith('application/xhtml+xml')
          || blob.type.startsWith('application/xml')
          || blob.type.startsWith('text/xml')
          || /\+xml(;|$)/.test(blob.type)
          || blob.type.startsWith('text/plain')
          || blob.type === '') {
        throw new Error('The package export came back as an error page, so nothing was downloaded. Sign in again, then retry.');
      }
      // RZ-C: remember this account exported the file, so
      // importing it back here asks with own-file words instead
      // of silently doubling everything already present.
      try {
        const exported = JSON.parse(await blob.text());
        rememberPackage(await packageContentHash(exported), 'own-export');
      } catch { /* export itself still succeeds */ }
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url; link.download = 'sangam-package.json'; link.click();
      URL.revokeObjectURL(url);
      say('Package exported.');
    } catch (err) { fail(err); }
    }));
  body.querySelector('[data-pkg-import]').addEventListener('change', async (event) => {
    const file = event.target.files[0];
    if (!file) return;
    try {
      // RU-D: a wrong file here (notes, settings, my-data, theme,
      // plain text) used to surface only the sanitised generic
      // "Something went wrong in Sangam. Try again." — the parse
      // error / null deref never reached the backend's plain
      // package refusals. Name the file and its one right place,
      // like the settings/my-data importers do.
      if (!file.size || file.size > 8 * 1024 * 1024) {
        throw new Error('Choose a package file up to 8 MB — the sangam-package.json file exported here. Nothing was imported.');
      }
      let pkg;
      try { pkg = JSON.parse(await file.text()); } catch { pkg = null; }
      if (!pkg || typeof pkg !== 'object' || Array.isArray(pkg)) {
        throw new Error('That file could not be read as a Sangam package. Choose the sangam-package.json file exported here. Nothing was imported.');
      }
      if (pkg.format === 'sangam-my-data'
        || (pkg.settings && typeof pkg.settings === 'object')) {
        throw new Error('That is your my-data file, not a package. Import it in Settings, under Make Sangam yours, with “Import your data”. Nothing was imported.');
      }
      if (pkg.kind === 'sangam-theme') {
        throw new Error('That is a theme file, not a package. Import it in Settings, under Design your Sangam, with “Import theme”. Nothing was imported.');
      }
      const contentHash = await packageContentHash(pkg);
      const seen = packageRecord(contentHash);
      if (seen) {
        const when = seen.at
          ? ` on ${new Date(seen.at).toLocaleDateString()}` : '';
        const again = await showConfirmDialog(seen.kind === 'own-export'
          ? {
            title: 'Import your own package back?',
            message: `This package was exported from this account${when}, `
              + 'so its agents, prompts and notebooks are already here. '
              + 'Importing it creates a second copy of everything in it '
              + '— nothing is merged or replaced.',
            confirmLabel: 'Import anyway', danger: false,
          }
          : {
            title: 'Import this package again?',
            message: `You already imported this package${when}. `
              + 'Importing it again creates a second copy of everything '
              + 'in it — nothing is merged or replaced.',
            confirmLabel: 'Import again', danger: false,
          });
        if (!again) {
          say('Not imported again. Nothing was changed.');
          return;
        }
      }
      const data = await jsonOrThrow(await apiPost('/distribution/packages/import', {
        package: pkg,
        idempotency_key: intentKey('pkg-import', pkg.checksum || JSON.stringify(pkg)),
      }));
      intentSettled('pkg-import');
      rememberPackage(contentHash, 'imported');
      say(data.deduplicated
        ? 'Already imported — not imported twice.'
        : `Imported ${plural(data.created.length, 'item')}${data.skipped.length ? `, skipped ${data.skipped.length}` : ''}${data.checksum_verified ? ' (checksum verified)' : ''}.`);
    } catch (err) { fail(err); } finally {
      // Re-picking the same file must fire change again.
      event.target.value = '';
    }
  });

  body.querySelector('[data-eval-build]').addEventListener('click',
    (event) => once(event.currentTarget, async () => {
    try {
      const dsName = body.querySelector('[data-eval-name]').value.trim();
      const data = await jsonOrThrow(await apiPost('/distribution/eval-loop/datasets', {
        name: dsName,
        idempotency_key: intentKey('eval-build', dsName),
      }));
      intentSettled('eval-build');
      refresh(data.deduplicated
        ? 'Already built — not built twice.'
        : `Dataset built: ${data.dataset.case_count} cases. Approve it to allow model runs.`,
        '[data-eval-build]');
    } catch (err) { fail(err); }
    }));
  body.querySelectorAll('[data-eval-approve]').forEach((btn) =>
    btn.addEventListener('click', () => once(btn, async () => {
    try { await jsonOrThrow(await apiPost(`/distribution/eval-loop/datasets/${btn.dataset.evalApprove}/approve`, {}));
      refresh('Dataset approved. You can run it against models now.',
        `[data-eval-run="${btn.dataset.evalApprove}"]`); }
    catch (err) { fail(err); }
    })));
  body.querySelectorAll('[data-eval-delete]').forEach((btn) =>
    btn.addEventListener('click', () => once(btn, async () => {
    if (!await showConfirmDialog({ title: 'Delete dataset?', message: 'Its cases and results are deleted. Your ratings stay.', confirmLabel: 'Delete dataset' })) return;
    try { await jsonOrThrow(await apiDelete(`/distribution/eval-loop/datasets/${btn.dataset.evalDelete}`));
      refresh('Dataset deleted. Your ratings stay.', '[data-eval-build]'); }
    catch (err) { fail(err); }
    })));
  body.querySelectorAll('[data-eval-run]').forEach((btn) =>
    btn.addEventListener('click', () => once(btn, async () => {
    const modelsInput = body.querySelector(`[data-eval-models="${btn.dataset.evalRun}"]`);
    const models = modelsInput.value
      .split(',').map((s) => s.trim()).filter(Boolean);
    if (!models.length) {
      fail(new Error('Enter at least one model ID.'));
      markInvalid(modelsInput);
      return;
    }
    say('Running evals…');
    try {
      const slot = `eval-run-${btn.dataset.evalRun}`;
      const data = await jsonOrThrow(await apiPost(
        `/distribution/eval-loop/datasets/${btn.dataset.evalRun}/run`,
        { models, idempotency_key: intentKey(slot, models.join(',')) }));
      intentSettled(slot);
      if (data.deduplicated && data.detail) say(data.detail);
      body.querySelector('[data-eval-result]').innerHTML = data.summary.map((s) =>
        `<p class="settings-hint">${escapeHtml(s.model)}: ${s.passes}/${s.runs} passed · avg score ${s.avg_score}</p>`).join('');
      say('Eval run complete.');
    } catch (err) { intentSettled(`eval-run-${btn.dataset.evalRun}`, err); fail(err); }
    })));
}
