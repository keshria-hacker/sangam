/**
 * Settings custom sections — migrated from the deleted legacy settings modal
 * (Phase 8 B2). These render below the schema-driven rows in their category:
 *
 * - 'models'    → provider keys manager + smart gateway + routes UI
 * - 'knowledge' → memory list (delegates to memory-ui.js)
 * - 'voice'     → voice settings (delegates to voice.js)
 * - 'workspace' → feature toggles
 */
import { apiFetch, apiPost, plainApiMessage } from '../../shared/http.js';
import { addPasswordShowHide } from '../../shared/password_toggle.js';
import { getFeatures, updateFeaturesCache } from '../../shared/features.js';
import { showToast } from '../../shared/toast.js';
import { escapeHtml, prefersReducedMotion, setWorkspaceDraftStatus, webLink } from '../../shared/utils.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { PROVIDER_COLORS } from '../../shared/constants.js';
import { loadProvidersAndModels } from '../models/models.js';
import { getSetting } from '../../shared/settings_store.js';
import { RESEARCH_RECIPIENT_DISCLOSURE, wireResearchRecipient } from '../knowledge/research.js';


function markInvalid(field) {
  if (!field) return;
  field.setAttribute('aria-invalid', 'true');
  const clear = () => field.removeAttribute('aria-invalid');
  field.addEventListener('input', clear, { once: true });
  field.addEventListener('change', clear, { once: true });
  field.focus();
}

// RAE-B: Show/Hide beside each key box (sign-in passwords got
// it in RAC-B) — a beginner pasting a long key could not check
// it. Reuses the sign-in classes; stored keys are never shown.
function addKeyShowHide(input) {
  const wrap = document.createElement('span');
  wrap.className = 'auth-pw-wrap';
  input.replaceWith(wrap);
  wrap.append(input);
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'auth-pw-toggle';
  btn.textContent = 'Show';
  btn.setAttribute('aria-label', 'Show key');
  btn.setAttribute('aria-pressed', 'false');
  btn.addEventListener('click', () => {
    const show = input.type === 'password';
    input.type = show ? 'text' : 'password';
    btn.textContent = show ? 'Hide' : 'Show';
    btn.setAttribute('aria-label', show ? 'Hide key' : 'Show key');
    btn.setAttribute('aria-pressed', String(show));
    input.focus({ preventScroll: true });
  });
  wrap.append(btn);
}

// ---------------------------------------------------------------------------
// Provider keys (was: settings.js loadAndRenderProviderKeys)
// ---------------------------------------------------------------------------

export const PROVIDER_KEY_LABELS = {
  anthropic: 'Anthropic', openai: 'OpenAI', nvidia: 'NVIDIA NIM',
  together: 'Together AI', groq: 'Groq', openrouter: 'OpenRouter',
  deepseek: 'DeepSeek', mistral: 'Mistral', gemini: 'Gemini',
  gateway: 'Smart gateway', azure: 'Azure OpenAI',
};

// RQ-B: same free-first order as the setup wizard — Gemini, then
// Groq (both offer a free starter key), then the rest in their
// listed order. Settings used to follow the backend list, which
// put paid providers first and Gemini ninth, so a no-money
// beginner met ten paid key boxes before the free ones.
const FREE_STARTER_PROVIDERS = ['gemini', 'groq'];

function freeFirst(entries) {
  const rank = (pid) => {
    const i = FREE_STARTER_PROVIDERS.indexOf(pid);
    return i < 0 ? FREE_STARTER_PROVIDERS.length : i;
  };
  return entries
    .map((entry, i) => [rank(entry.provider_id), i, entry])
    .sort((a, b) => a[0] - b[0] || a[1] - b[1])
    .map(([, , entry]) => entry);
}

// RQ-B: one plain cost word per row, matching the wizard's words.
function providerKindLabel(pid) {
  return FREE_STARTER_PROVIDERS.includes(pid)
    ? 'Free starter key' : 'Paid provider';
}

function providerLabel(pid) {
  return Object.hasOwn(PROVIDER_KEY_LABELS, pid) ? PROVIDER_KEY_LABELS[pid] : pid;
}

// RL-B: where each provider gives out keys (same public pages the
// setup wizard links to). Settings used to show ten key boxes with
// no way to get a key; a beginner had to guess the address.
const PROVIDER_KEY_LINKS = {
  openai: 'https://platform.openai.com/api-keys',
  anthropic: 'https://console.anthropic.com/settings/keys',
  gemini: 'https://aistudio.google.com/app/apikey',
  deepseek: 'https://platform.deepseek.com/api_keys',
  groq: 'https://console.groq.com/keys',
  mistral: 'https://console.mistral.ai/api-keys',
  openrouter: 'https://openrouter.ai/keys',
  together: 'https://api.together.xyz/settings/api-keys',
  nvidia: 'https://build.nvidia.com/account/api-keys',
};

// RK-B: one plain sentence per key-test verdict (backend `reason`),
// shared by refresh and auto-assign so neither invents its own shrug.
function keyVerdictMessage(pid, data) {
  const name = providerLabel(pid);
  if (data?.key_invalid || data?.reason === 'key_invalid') {
    return `The saved ${name} key was rejected — paste a fresh key and try again.`;
  }
  return {
    no_credits: `The saved ${name} key has no credits left, or hit its billing limit — add credits there, or replace the key.`,
    rate_limited: `${name} is limiting requests right now — wait a moment and try again.`,
    unreachable: `Sangam couldn't reach ${name} — check your connection and try again.`,
    empty: `${name} accepted the key but lists no models for it yet.`,
  }[data?.reason] || `${name} had trouble answering — try again in a moment.`;
}

export async function renderProviderKeysSection(container, drafts = new Map()) {
  const wrap = document.createElement('div');
  wrap.className = 'sp-custom-section';
  wrap.innerHTML = `<h3 class="sp-section-title"><i class="fa-solid fa-key" aria-hidden="true"></i> Provider API keys</h3>
    <p class="settings-hint">Add a key only for a cloud provider you want to use — one provider is enough to start, and the rest can stay empty. Gemini and Groq are listed first: both offer a free starter key. Ollama needs no key (free, on this computer, in Local models). Saving a key does not test it; Connection check proves it works. Paste a key as you copied it — quotes, a “Bearer” word, or a NAME= line around it are cleaned off. Azure OpenAI also needs its endpoint set on the server, so a key alone cannot connect it.</p>
    <div class="sp-section-body" data-pk-list><p class="settings-hint">Loading…</p></div>`;
  container.appendChild(wrap);
  if (drafts.size) setWorkspaceDraftStatus(wrap, true);
  const list = wrap.querySelector('[data-pk-list]');

  let keys = [];
  let loadFailed = false;
  try {
    keys = await (await apiFetch('/settings/providers')).json();
    if (!Array.isArray(keys)) { keys = []; loadFailed = true; }
  } catch {
    keys = []; loadFailed = true;
    showToast({ type: 'info', title: 'Provider keys', message: 'Sangam could not load your saved keys just now — you can still type a key below.' });
  }
  if (!wrap.isConnected) return;

  // Gateway's one home is the Gateway section — listing it here too
  // was a duplicate whose Save the backend refuses (local runtime).
  const entries = freeFirst(keys.length ? keys : Object.entries(PROVIDER_KEY_LABELS)
    .filter(([pid]) => pid !== 'gateway').map(([pid, label]) => ({
      provider_id: pid, label, linked: false, masked_key: null,
    })));

  // RM-B: the free, no-key option first — it was last, under
  // ten paid-provider key boxes a beginner had to scroll past.
  const ollamaRow = `
      <div class="provider-status-row" data-provider="ollama">
        <span class="provider-dot" style="--dot-color:${PROVIDER_COLORS.ollama}"></span>
        <span class="provider-label">Ollama</span>
        <span class="settings-hint">Local · free</span>
        <span class="provider-state">No key needed — free models on this computer, when Ollama is running</span>
        <span class="settings-hint">Choose or download one in Models &amp; providers › Local models.</span>
      </div>`;
  list.innerHTML = ollamaRow + entries.map((k) => {
    const pid = k.provider_id;
    const color = PROVIDER_COLORS[pid] || '#9AA1AC';
    const linked = Boolean(k.linked);
    // A legacy row is a pre-scoping key nobody owns: it is never
    // resolved and never masked — the viewer re-enters a key to use
    // the provider. Refresh is hidden: there is no key to refresh with.
    const legacy = Boolean(k.legacy);
    const state = legacy ? 'Old key — type it again to use it'
      : linked ? `${k.masked_key || 'Key saved'} · key saved`
      : loadFailed ? 'Could not check for a saved key' : 'No key yet (optional)';
    // P7-5: the key pool — every key with its honest state. A 429
    // benches one key (cooldown), a bad/exhausted key goes terminal
    // until re-enabled or replaced; siblings keep serving.
    const pool = Array.isArray(k.keys) ? k.keys : [];
    const poolRows = pool.map((entry) => {
      const locks = Array.isArray(entry.model_lockouts) ? entry.model_lockouts : [];
      // A saved key is not a tested key: "healthy" only means
      // Sangam has not benched it, so the honest word is Saved
      // (Connection check / real use proves it works).
      // RR-A: stored state/reason words are internal shorthand
      // (disabled, auth_invalid, access_denied, provider::model) —
      // a beginner met them raw on this row. Say what happened and
      // what to do, in plain words; unknown words stay generic,
      // never raw.
      let entryState = {healthy:'Saved',cooldown:'Resting',terminal:'Stopped',disabled:'Switched off'}[entry.state] || 'Saved';
      // RK-B: compare the raw state — the mapped label never equals
      // 'cooldown'/'terminal', so the minutes and the stopped reason
      // (often "no credits") never reached the person.
      if (entry.state === 'cooldown' && entry.cooldown_seconds_remaining != null) {
        entryState = `Resting — this key hit its limit (${Math.ceil(entry.cooldown_seconds_remaining / 60)} min left)`;
      } else if (entry.state === 'terminal') {
        const stoppedWhy = {
          auth_invalid: 'the provider rejected this key',
          credits_exhausted: 'no credits left on this key',
        }[entry.terminal_reason] || 'this key cannot be used';
        entryState = `Stopped — ${stoppedWhy}. Turn it back on, or replace it with a fresh key`;
      } else if (entry.state === 'disabled') {
        entryState = 'Switched off — turn it back on to use it again';
      }
      const lockWhy = (reason) => ({
        access_denied: 'this key cannot use it',
        model_not_found: 'the provider no longer offers it',
      }[reason] || 'paused for now');
      const lockText = locks.length
        ? ` · paused for: ${locks.map((l) => `${String(l.model_id || '').split('::').pop()} (${lockWhy(l.reason)})`).join(', ')}` : '';
      const name = entry.label ? `${entry.label} · ${entry.masked_key}` : entry.masked_key;
      return `
      <div class="provider-status-row provider-pool-row" data-pool-provider="${escapeHtml(pid)}" data-key-id="${escapeHtml(entry.id)}">
        <span class="provider-label">${escapeHtml(name)}</span>
        <span class="provider-state ${entry.state === 'healthy' ? '' : 'offline'}" style="font-family:var(--font-mono);">${escapeHtml(entryState + lockText)}</span>
        ${(entry.state !== 'healthy' || locks.length) ? `<button class="btn-secondary btn-sm reenable-key-btn" data-provider="${escapeHtml(pid)}" data-key-id="${escapeHtml(entry.id)}">Turn back on</button>` : ''}
        <button class="btn-secondary btn-sm replace-pool-key-btn" title="Replace this key with the one you pasted" aria-label="Replace this ${escapeHtml(providerLabel(pid))} key with the one you pasted" data-provider="${escapeHtml(pid)}" data-key-id="${escapeHtml(entry.id)}">Replace</button>
        <button class="icon-btn remove-pool-key-btn" title="Remove this key" aria-label="Remove this ${escapeHtml(providerLabel(pid))} key" data-provider="${escapeHtml(pid)}" data-key-id="${escapeHtml(entry.id)}"><i class="fa-solid fa-trash" aria-hidden="true"></i></button>
      </div>`;
    }).join('');
    // RQ-B: the get-a-key link stays even with a saved key — a
    // rejected or empty key is exactly when a fresh one is needed.
    return `
      <div class="provider-status-row" data-provider="${escapeHtml(pid)}">
        <span class="provider-dot" style="--dot-color:${color}"></span>
        <span class="provider-label">${escapeHtml(k.label || providerLabel(pid))}</span>
        <span class="settings-hint">${providerKindLabel(pid)}</span>
        <span class="provider-state ${linked ? '' : 'offline'}" style="font-family:var(--font-mono);">${escapeHtml(state)}</span>
        <input type="password" autocomplete="off" class="provider-key-input" placeholder="${linked ? 'Paste a new key to replace it…' : 'Paste API key (optional)'}"
               data-provider="${escapeHtml(pid)}" aria-label="${escapeHtml(providerLabel(pid))} API key">
        ${PROVIDER_KEY_LINKS[pid] ? `<a class="settings-hint provider-key-link" href="${PROVIDER_KEY_LINKS[pid]}" target="_blank" rel="noopener noreferrer">Get ${/^[aeiou]/i.test(providerLabel(pid)) ? 'an' : 'a'} ${escapeHtml(providerLabel(pid))} key</a>` : ''}
        <button class="btn-secondary btn-sm save-key-btn" title="${linked ? 'Replace primary key' : 'Save key'}" aria-label="${linked ? `Replace the main ${providerLabel(pid)} key` : `Save the ${providerLabel(pid)} key`}" data-provider="${escapeHtml(pid)}">${linked ? 'Replace' : 'Save'}</button>
        ${(linked && !legacy) ? `<button class="btn-secondary btn-sm add-key-btn" title="Keep this as an extra key — Sangam switches to it when the main key hits its limit" aria-label="Add key: an extra ${escapeHtml(providerLabel(pid))} key" data-provider="${escapeHtml(pid)}">Add key</button>` : ''}
        ${linked ? `<button class="icon-btn remove-key-btn" title="Remove key" aria-label="Remove the ${escapeHtml(providerLabel(pid))} key" data-provider="${escapeHtml(pid)}"><i class="fa-solid fa-trash" aria-hidden="true"></i></button>` : ''}
        ${(linked && !legacy) ? `<button class="icon-btn refresh-models-btn" title="Ask ${escapeHtml(providerLabel(pid))} which models it offers" aria-label="Refresh ${escapeHtml(providerLabel(pid))} models" data-provider="${escapeHtml(pid)}"><i class="fa-solid fa-rotate" aria-hidden="true"></i></button>` : ''}
        ${(linked && !legacy) ? `<button class="icon-btn auto-assign-btn" title="Test this key and pick sensible default models for you" aria-label="Pick default models for ${escapeHtml(providerLabel(pid))}" data-provider="${escapeHtml(pid)}"><i class="fa-solid fa-wand-magic-sparkles" aria-hidden="true"></i></button>` : ''}
      </div>${poolRows}`;
  }).join('');
  for (const input of list.querySelectorAll('input[data-provider]')) {
    addKeyShowHide(input);
    if (drafts.has(input.dataset.provider)) input.value = drafts.get(input.dataset.provider);
  }
  drafts.clear();
  const currentDrafts = () => new Map([...list.querySelectorAll('input[data-provider]')]
    .filter((input) => input.value.trim()).map((input) => [input.dataset.provider, input.value]));
  const updateDraftMarker = () => setWorkspaceDraftStatus(wrap,
    [...list.querySelectorAll('input[data-provider]')].some((input) => input.value.trim()));
  list.addEventListener('input', updateDraftMarker);
  updateDraftMarker();
  const setPending = (pending) => {
    wrap.toggleAttribute('data-workspace-pending-action', pending);
    for (const button of list.querySelectorAll('.save-key-btn, .remove-key-btn')) button.disabled = pending;
  };
  const refreshRows = async () => {
    loadProvidersAndModels().catch(() => {});
    if (!wrap.isConnected) return;
    const remaining = currentDrafts();
    wrap.remove();
    await renderProviderKeysSection(container, remaining);
  };

  list.querySelectorAll('.save-key-btn').forEach((btn) => {
    btn.addEventListener('click', async () => {
      if (btn.disabled) return;
      const pid = btn.dataset.provider;
      const input = btn.closest('.provider-status-row').querySelector('input[data-provider]');
      const value = input.value.trim();
      if (!value) { showToast({ type: 'info', message: 'Paste a key first.' }); markInvalid(input); return; }
      btn.innerHTML = '<span class="sg-inline-loader" aria-hidden="true"></span>';
      setPending(true);
      try {
        await apiFetch(`/settings/providers/${encodeURIComponent(pid)}/key`, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ api_key: value }),
        });
        if (input.value.trim() === value) input.value = '';
        updateDraftMarker();
        showToast({ type: 'success', title: 'Key saved', message: `${providerLabel(pid)} key saved — not tested yet. Connection check proves it works.` });
        await refreshRows();
      } catch (err) {
        showToast({ type: 'error', title: 'Could not save key', message: err?.message || String(err) });
        // H5: a failed save put a check mark on the button and
        // erased its word — restore the honest label.
        btn.textContent = btn.getAttribute('aria-label')?.startsWith('Replace') ? 'Replace' : 'Save';
      } finally {
        setPending(false);
      }
    });
  });

  list.querySelectorAll('.remove-key-btn').forEach((btn) => {
    btn.addEventListener('click', async () => {
      if (btn.disabled) return;
      // SG-0384 (D-SN-2): the stored key value is unrecoverable once
      // deleted and must be re-entered, so it confirms first.
      const approvedRemove = await showConfirmDialog({
        title: `Remove the stored ${providerLabel(btn.dataset.provider)} key?`,
        message: 'The stored key will be permanently removed. You will need to enter it again to use this provider.',
        confirmLabel: 'Remove key',
      });
      if (!approvedRemove) return;
      setPending(true);
      const pid = btn.dataset.provider;
      try {
        await apiFetch(`/settings/providers/${encodeURIComponent(pid)}/key`, { method: 'DELETE' });
        showToast({ type: 'info', message: `${providerLabel(pid)} key removed.` });
        await refreshRows();
      } catch (err) {
        showToast({ type: 'error', title: 'Could not remove key', message: err?.message || String(err) });
      } finally {
        setPending(false);
      }
    });
  });


  // P7-5 pool actions: add / replace-one / re-enable / remove-one.
  const poolAction = async (btn, run, doneMessage) => {
    if (btn.disabled) return;
    // setPending only disables save/remove; disable the clicked
    // pool button too or a double-click adds the key twice.
    btn.disabled = true;
    setPending(true);
    try {
      await run();
      showToast({ type: 'success', message: doneMessage });
      await refreshRows();
    } catch (err) {
      showToast({ type: 'error', title: 'Your keys', message: err?.message || String(err) });
    } finally {
      btn.disabled = false;
      setPending(false);
    }
  };
  list.querySelectorAll('.add-key-btn').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const pid = btn.dataset.provider;
      const input = list.querySelector(`input[data-provider="${CSS.escape(pid)}"]`);
      const value = input?.value.trim();
      if (!value) { showToast({ type: 'info', message: 'Paste a key first.' }); markInvalid(input); return; }
      await poolAction(btn, async () => {
        await apiFetch(`/settings/providers/${encodeURIComponent(pid)}/keys`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ api_key: value }),
        });
        if (input.value.trim() === value) input.value = '';
      }, `${providerLabel(pid)} extra key saved — not tested yet. Connection check proves it works.`);
    });
  });
  list.querySelectorAll('.reenable-key-btn').forEach((btn) => {
    btn.addEventListener('click', () => poolAction(btn, () => apiFetch(
      `/settings/providers/${encodeURIComponent(btn.dataset.provider)}/keys/${encodeURIComponent(btn.dataset.keyId)}/reenable`,
      { method: 'POST' }), 'Key turned back on — not tested yet. Connection check proves it works.'));
  });
  list.querySelectorAll('.replace-pool-key-btn').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const pid = btn.dataset.provider;
      const input = list.querySelector(`input[data-provider="${CSS.escape(pid)}"]`);
      const value = input?.value.trim();
      if (!value) { showToast({ type: 'info', message: 'Paste the replacement key first.' }); markInvalid(input); return; }
      await poolAction(btn, async () => {
        await apiFetch(
          `/settings/providers/${encodeURIComponent(pid)}/keys/${encodeURIComponent(btn.dataset.keyId)}`,
          { method: 'PATCH', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ api_key: value }) });
        if (input.value.trim() === value) input.value = '';
      }, 'Key replaced and turned back on — not tested yet. Connection check proves it works.');
    });
  });
  list.querySelectorAll('.remove-pool-key-btn').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const approvedRemove = await showConfirmDialog({
        title: `Remove this ${providerLabel(btn.dataset.provider)} key?`,
        message: 'This extra key will be permanently removed. Your other keys keep working.',
        confirmLabel: 'Remove key',
      });
      if (!approvedRemove) return;
      await poolAction(btn, () => apiFetch(
        `/settings/providers/${encodeURIComponent(btn.dataset.provider)}/keys/${encodeURIComponent(btn.dataset.keyId)}`,
        { method: 'DELETE' }), 'Extra key removed.');
    });
  });

  list.querySelectorAll('.refresh-models-btn').forEach((btn) => {
    btn.addEventListener('click', async () => {
      if (btn.disabled) return;
      btn.disabled = true;
      const pid = btn.dataset.provider;
      btn.innerHTML = '<span class="sg-inline-loader" aria-hidden="true"></span>';
      try {
        const data = await (await apiFetch(`/settings/providers/${encodeURIComponent(pid)}/models/refresh`)).json();
        const count = data.count ?? 0;
        // RK-B: a rejected/unreachable/no-credits refresh used to
        // toast success ("Fetched 0 models") — say what happened.
        if (!data.success || !count) {
          showToast({ type: data.success ? 'info' : 'error',
            title: providerLabel(pid), message: keyVerdictMessage(pid, data) });
        } else {
          showToast({ type: 'success', title: providerLabel(pid),
            message: count === 1 ? 'Fetched 1 model from the API' : `Fetched ${count} models from the API` });
        }
        await loadProvidersAndModels();
      } catch (err) {
        showToast({ type: 'error', title: 'Could not refresh models', message: err?.message || String(err) });
      } finally {
        btn.disabled = false;
        btn.innerHTML = '<i class="fa-solid fa-rotate" aria-hidden="true"></i>';
      }
    });
  });

  // P3-28 (#31 open-notebook, ADAPT): auto-assign defaults — test the
  // linked key, then record the language/embedding role models.
  list.querySelectorAll('.auto-assign-btn').forEach((btn) => {
    btn.addEventListener('click', async () => {
      if (btn.disabled) return;
      btn.disabled = true;
      const pid = btn.dataset.provider;
      btn.innerHTML = '<span class="sg-inline-loader" aria-hidden="true"></span>';
      try {
        const data = await (await apiFetch(`/settings/providers/${encodeURIComponent(pid)}/auto-assign`, { method: 'POST' })).json();
        if (!data.success) {
          showToast({ type: 'error', title: `Could not auto-assign ${providerLabel(pid)}`,
            message: `${keyVerdictMessage(pid, data)} Nothing was assigned.` });
        } else {
          const assigned = data.assigned || {};
          const language = assigned.language_model || 'none';
          const embedding = assigned.embedding_source === 'provider' ? assigned.embedding_model : 'on this device';
          showToast({ type: 'success', title: `Defaults assigned for ${providerLabel(pid)}`,
            message: `Language: ${language}; search matching: ${embedding}.` });
        }
        await loadProvidersAndModels();
      } catch (err) {
        showToast({ type: 'error', title: 'Could not auto-assign defaults', message: err?.message || String(err) });
      } finally {
        btn.disabled = false;
        btn.innerHTML = '<i class="fa-solid fa-wand-magic-sparkles" aria-hidden="true"></i>';
      }
    });
  });
}

export async function readConnectorStatuses({ signal } = {}) {
  const data = await (await apiFetch('/connectors', { signal })).json();
  if (!Array.isArray(data.connectors)) throw new Error('Invalid connected services response');
  return data.connectors.filter((item) =>
    typeof item?.name === 'string' && item.name && typeof item.label === 'string' && item.label);
}

/** Phase 5: OAuth connectors list (Settings > Models, under provider keys). */
export async function renderConnectorsSection(container) {
  const wrap = document.createElement('div');
  wrap.className = 'sp-custom-section';
  wrap.innerHTML = `<h3 class="sp-section-title"><i class="fa-solid fa-plug" aria-hidden="true"></i> Connected services</h3>
    <p class="settings-hint" data-email-account-guide tabindex="-1">Email account &amp; app password: connect a mailbox in the Email tool (Connect an email account) with the app password your mail provider gives you — there is no email password box in Settings. Gmail and Drive connections are below.</p>
    <p class="settings-hint" data-conn-status role="status" tabindex="-1"></p>
    <button class="btn-secondary btn-sm" type="button" data-conn-retry hidden>Retry loading services</button>
    <div class="sp-section-body" data-conn-list><p class="settings-hint">Loading…</p></div>`;
  container.appendChild(wrap);
  const list = wrap.querySelector('[data-conn-list]');
  const status = wrap.querySelector('[data-conn-status]');
  const retry = wrap.querySelector('[data-conn-retry]');
  const pending = new Set();
  let revision = 0;
  const syncActions = () => {
    wrap.toggleAttribute('data-workspace-pending-action', pending.size > 0);
    for (const button of list.querySelectorAll('button[data-name]')) button.disabled = pending.has(button.dataset.name);
  };
  async function load() {
    const request = ++revision;
    retry.hidden = true;
    list.setAttribute('aria-busy', 'true');
    const isCurrent = () => wrap.isConnected && request === revision;
    try {
      const items = await readConnectorStatuses();
      if (!isCurrent()) return;
      list.innerHTML = items.map((c) => `
        <div class="provider-status-row" data-connector="${escapeHtml(c.name)}" tabindex="-1"
             role="group" aria-label="${escapeHtml(c.label)}">
          <span class="provider-label">${escapeHtml(c.label)}</span>
          <span class="provider-state ${c.connected ? 'online' : 'offline'}">${c.connected ? 'Connected' : (c.configured ? 'Ready to connect' : 'Needs client credentials')}</span>
          ${!c.configured && c.setup_hint ? `<span class="settings-hint">${escapeHtml(c.setup_hint)}</span>` : ''}
          ${!c.configured && c.developer_setup_hint ? `<details class="sg-disclosure"><summary style="min-height:44px">Developer detail</summary><span class="settings-hint">${escapeHtml(c.developer_setup_hint)}</span></details>` : ''}
          ${c.connected ? `<span class="conn-search"><input class="provider-key-input" type="search"
              data-conn-q="${escapeHtml(c.name)}" placeholder="Search ${escapeHtml(c.label)}…"
              aria-label="Search ${escapeHtml(c.label)}">
            <button type="button" class="btn-secondary conn-search-btn" data-name="${escapeHtml(c.name)}" aria-label="Search ${escapeHtml(c.label)}">Search</button></span>
            <span data-conn-results="${escapeHtml(c.name)}"></span>` : ''}
          ${c.connected
            ? `<button type="button" class="btn-secondary conn-disconnect" data-name="${escapeHtml(c.name)}"
                       aria-label="Disconnect ${escapeHtml(c.label)}">Disconnect</button>`
            : (c.configured
              ? `<button type="button" class="btn-secondary conn-connect" data-name="${escapeHtml(c.name)}"
                         aria-label="Connect ${escapeHtml(c.label)}">Connect</button>`
              : '')}
        </div>`).join('') || '<p class="settings-hint">No connected services configured.</p>';
      syncActions();
    } catch {
      if (!isCurrent()) return;
      if (!list.querySelector('[data-connector]')) list.replaceChildren();
      status.textContent = 'Could not load connected services.';
      retry.hidden = false;
    } finally {
      if (isCurrent()) list.setAttribute('aria-busy', 'false');
    }
  }
  retry.addEventListener('click', async () => {
    status.textContent = 'Loading connected services…';
    status.focus();
    await load();
    if (retry.hidden && status.textContent === 'Loading connected services…') status.textContent = 'Connected services loaded.';
  });
  list.addEventListener('click', async (event) => {
    const importBtn = event.target.closest('button[data-conn-import]');
    if (importBtn) {
      importBtn.disabled = true;
      try {
        const data = await (await apiPost(
          `/connectors/${encodeURIComponent(importBtn.dataset.connImport)}/import`,
          { item_id: importBtn.dataset.itemId })).json();
        status.textContent = `Imported ${data.filename} into Knowledge.`;
      } catch (err) {
        status.textContent = `Import failed. ${err?.message || String(err)}`;
        importBtn.disabled = false;
      }
      return;
    }
    const searchBtn = event.target.closest('button.conn-search-btn');
    if (searchBtn) {
      const name = searchBtn.dataset.name;
      const q = list.querySelector(`[data-conn-q="${CSS.escape(name)}"]`)?.value || '';
      const box = list.querySelector(`[data-conn-results="${CSS.escape(name)}"]`);
      searchBtn.disabled = true;
      try {
        const data = await (await apiFetch(
          `/connectors/${encodeURIComponent(name)}/search?q=${encodeURIComponent(q)}`)).json();
        box.innerHTML = (data.results || []).length
          ? data.results.map((r) => `<span class="settings-hint">${escapeHtml(r.title)}
              <button type="button" class="btn-secondary btn-sm" data-conn-import="${escapeHtml(name)}"
                data-item-id="${escapeHtml(r.id)}" aria-label="Import ${escapeHtml(r.title)} into Knowledge">Import</button></span>`).join('')
          : `<span class="settings-hint">No matches for “${escapeHtml(q)}”. Check the spelling, or try fewer words.</span>`;
      } catch (err) {
        box.innerHTML = `<span class="settings-hint">Search failed. ${escapeHtml(err?.message || String(err))}</span>`;
      } finally {
        searchBtn.disabled = false;
      }
      return;
    }
    const button = event.target.closest('button[data-name]');
    const name = button?.dataset.name;
    if (!name || pending.has(name)) return;
    const disconnect = button.classList.contains('conn-disconnect');
    const label = button.closest('[data-connector]').getAttribute('aria-label');
    const restoreFocus = document.activeElement === button;
    const path = `/connectors/${encodeURIComponent(name)}`;
    pending.add(name);
    syncActions();
    status.textContent = disconnect ? `Disconnecting ${label}…` : `Opening ${label}…`;
    try {
      if (disconnect) {
        await apiFetch(path, { method: 'DELETE' });
        if (!wrap.isConnected) return;
        status.textContent = `${label} disconnected.`;
        await load();
        if (restoreFocus && document.activeElement === document.body && wrap.getClientRects().length) {
          const row = list.querySelector(`[data-connector="${CSS.escape(name)}"]`);
          (row || status).focus();
        }
      } else {
        const response = await (await apiFetch(`${path}/authorize`)).json();
        if (!wrap.isConnected) return;
        const link = webLink(response.authorize_url);
        if (!link) throw new Error('Authorization link unavailable.');
        if (wrap.getClientRects().length) window.location.assign(link);
        else status.textContent = `Select Connect to continue with ${label}.`;
      }
    } catch (err) {
      if (wrap.isConnected) status.textContent = `Could not ${disconnect ? 'disconnect' : 'connect'} ${label}. ${err?.message || String(err)}`;
    } finally {
      pending.delete(name);
      syncActions();
    }
  });
  await load();
}

export function renderWebSearchSection(container) {
  const wrap = document.createElement('div');
  wrap.className = 'sp-custom-section';
  wrap.innerHTML = `
    <h3 class="sp-section-title"><i class="fa-solid fa-globe" aria-hidden="true"></i> Test web search</h3>
    <div class="sp-section-body">
      <p class="settings-hint">Try the live search connection without leaving Settings. Results are not saved.</p>
      <form data-search-form>
        ${RESEARCH_RECIPIENT_DISCLOSURE}
        <div class="settings-search-test">
          <input class="provider-key-input" data-search-query type="search"
            placeholder="Try a current topic…" aria-label="Web search test query" maxlength="2000" required>
          <button class="btn-secondary btn-sm" type="submit" disabled aria-label="Search the web (test)" title="Checking web search first…">Search</button>
        </div>
      </form>
      <p class="settings-hint" data-search-status role="status"></p>
      <p class="settings-hint" data-search-result-label role="status"></p>
      <div class="settings-search-results" data-search-results></div>
    </div>`;
  container.appendChild(wrap);

  const form = wrap.querySelector('[data-search-form]');
  const input = wrap.querySelector('[data-search-query]');
  const status = wrap.querySelector('[data-search-status]');
  const resultLabel = wrap.querySelector('[data-search-result-label]');
  const results = wrap.querySelector('[data-search-results]');
  const recipient = wireResearchRecipient(form, { manualTest: true });
  let lastQuery = '';
  let pending = false;
  const syncDraft = () => {
    const query = input.value.trim();
    setWorkspaceDraftStatus(wrap, Boolean(query && query !== lastQuery));
    wrap.toggleAttribute('data-workspace-pending-action', pending);
  };
  input.addEventListener('input', syncDraft);

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const query = input.value.trim();
    if (!query) {
      input.focus();
      return;
    }
    const expectedProvider = recipient.read();
    if (pending || !expectedProvider) return;
    pending = true;
    recipient.setPending(true);
    status.textContent = 'Searching…';
    syncDraft();
    try {
      const params = new URLSearchParams({
        q: query,
        max_results: getSetting('webSearchMaxResults'),
        expected_search_provider: expectedProvider,
      });
      const data = await (await apiFetch(`/websearch?${params}`)).json();
      if (!wrap.isConnected) return;
      if (input.value.trim() !== query) {
        status.textContent = 'The query changed. Search again to see results for the current text.';
        return;
      }
      if (!Array.isArray(data.results)) throw new Error('Search returned an invalid result.');
      const entries = data.results.map((result) => {
        const content = `<strong>${escapeHtml(result.title)}</strong><span>${escapeHtml(result.snippet || result.url)}</span>`;
        const url = webLink(result.url);
        return url
          ? `<a class="settings-search-result" href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer">${content}</a>`
          : `<div class="settings-search-result">${content}</div>`;
      }).join('');
      lastQuery = query;
      resultLabel.textContent = `Results for “${query}”`;
      results.innerHTML = entries;
      status.textContent = results.childElementCount ? 'Search complete.' : `No results for “${query}”. Check the spelling, or try fewer words.`;
    } catch (error) {
      if (!wrap.isConnected) return;
      status.textContent = error.message || 'Search failed. Try again.';
      if (error.status === 409) await recipient.refresh();
    } finally {
      pending = false;
      recipient.setPending(false);
      syncDraft();
    }
  });
  return recipient.refresh();
}

// ---------------------------------------------------------------------------
// smart gateway (was: settings.js initGatewaySection)
// ---------------------------------------------------------------------------

export function renderGatewaySection(container) {
  const wrap = document.createElement('div');
  wrap.className = 'sp-custom-section';
  wrap.innerHTML = `
    <h3 class="sp-section-title"><i class="fa-solid fa-cloud" aria-hidden="true"></i> Model gateway (optional)</h3>
    <div class="sp-section-body">
      <p class="settings-hint">One gateway account that reaches many providers' models — Sangam auto-discovers them. This is for models coming into Sangam; your Sangam key (Security) is for other tools reaching Sangam.</p>
      <p class="settings-hint">* Both are needed before the gateway can answer. You can save one now and add the other later.</p>
      <div class="gateway-presets">
        <span class="settings-hint">Fill in address:</span>
        <button class="btn-secondary btn-sm" type="button" data-endpoint="http://localhost:8080/v1" aria-label="Fill in a local gateway address">Local gateway</button>
        <button class="btn-secondary btn-sm" type="button" data-endpoint="https://api.openai.com/v1" aria-label="Fill in the OpenAI address">OpenAI address</button>
      </div>
      <div class="flex-row-gap-wrap">
        <label>Server address * <input class="provider-key-input gateway-endpoint-input" data-or-endpoint placeholder="https://…/v1" aria-label="Smart gateway server address (needed)"></label>
        <label>Access key * <input class="provider-key-input gateway-key-input" data-or-key type="password" autocomplete="off" placeholder="Paste access key" aria-label="Smart gateway access key (needed)"></label>
      </div>
      <div class="gateway-actions">
        <button class="btn-primary btn-sm" type="button" data-or-save aria-label="Save smart gateway settings">Save</button>
        <button class="btn-secondary btn-sm" type="button" data-or-sync>Sync models</button>
        <span class="settings-hint" data-or-status role="status"></span>
      </div>
    </div>`;
  container.appendChild(wrap);

  const endpointInput = wrap.querySelector('[data-or-endpoint]');
  const keyInput = wrap.querySelector('[data-or-key]');
  addKeyShowHide(keyInput);
  const statusLine = wrap.querySelector('[data-or-status]');
  const save = wrap.querySelector('[data-or-save]');
  const sync = wrap.querySelector('[data-or-sync]');
  let savedEndpoint = '';
  let request = 0;
  const updateDraftMarker = () => setWorkspaceDraftStatus(wrap,
    endpointInput.value.trim() !== savedEndpoint || Boolean(keyInput.value.trim()));
  const setPending = (pending) => {
    wrap.toggleAttribute('data-workspace-pending-action', pending);
    save.disabled = sync.disabled = pending;
  };

  async function loadStatus() {
    const current = ++request;
    try {
      const res = await (await apiFetch('/gateway/status')).json();
      if (current !== request || !wrap.isConnected) return;
      const editingEndpoint = endpointInput.value.trim() !== savedEndpoint;
      savedEndpoint = res.endpoint || '';
      if (!editingEndpoint) endpointInput.value = savedEndpoint;
      updateDraftMarker();
      if (!res.has_key) statusLine.textContent = 'No API key saved.';
      else if (!res.reachable) statusLine.textContent = `Key saved, gateway not reachable at ${res.endpoint}.`;
      else statusLine.textContent = `${res.model_count} models available via Smart gateway.`;
    } catch {
      if (current === request && wrap.isConnected) statusLine.textContent = 'Could not reach backend.';
    }
  }

  endpointInput.addEventListener('input', updateDraftMarker);
  keyInput.addEventListener('input', updateDraftMarker);
  wrap.querySelectorAll('.gateway-presets button').forEach((b) => {
    b.addEventListener('click', () => {
      endpointInput.value = b.dataset.endpoint;
      updateDraftMarker();
    });
  });
  save.addEventListener('click', async () => {
    if (save.disabled) return;
    const endpoint = endpointInput.value.trim();
    const apiKey = keyInput.value.trim();
    if (!endpoint && !apiKey) {
      showToast({ type: 'info', message: 'Enter a server address or an access key first.' });
      markInvalid(endpointInput);
      return;
    }
    setPending(true);
    ++request;
    statusLine.textContent = 'Saving gateway…';
    try {
      await apiPost('/gateway/config', { endpoint: endpoint || null, api_key: apiKey || null });
      if (!wrap.isConnected) return;
      if (keyInput.value.trim() === apiKey) keyInput.value = '';
      if (endpoint) savedEndpoint = endpoint;
      updateDraftMarker();
      showToast({ type: 'success', title: 'Smart gateway saved' });
      loadStatus();
    } catch (err) {
      if (wrap.isConnected) statusLine.textContent = `Could not save gateway. ${err?.message || String(err)}`;
    } finally {
      setPending(false);
    }
  });
  sync.addEventListener('click', async () => {
    if (sync.disabled) return;
    setPending(true);
    ++request;
    statusLine.textContent = 'Syncing gateway models…';
    try {
      const res = await (await apiPost('/gateway/sync', {})).json();
      showToast({ type: 'success', title: `${res.count} models synced`,
        message: 'They now appear in the model selector.' });
      if (wrap.isConnected) loadStatus();
      window.dispatchEvent(new CustomEvent('sangam:models-changed'));
    } catch (err) {
      if (wrap.isConnected) statusLine.textContent = `Could not sync models. ${err?.message || String(err)}`;
    } finally {
      setPending(false);
    }
  });

  loadStatus();
}

// ---------------------------------------------------------------------------
// Feature toggles (was: settings.js loadFeatureToggles — the old "Features" tab)
// ---------------------------------------------------------------------------

export const FEATURE_TOGGLES = [
  ['voice', 'Voice', 'Dictate messages and listen to replies. Needs a microphone and a browser voice or a local speech engine (Voice & Output).'],
  ['image_gen', 'Image generation', 'Create and edit images in Image. Needs an image model or provider connected.'],
  ['multi_agent', 'Multi-agent teams', 'Use several assistants on one task. Needs a connected model that can use tools.'],
  ['learning', 'Learning mode', 'Open interactive lessons and a tutor. Tutor replies need a connected model.'],
  ['analytics', 'Analytics', 'Show the Usage screen (requests, tokens, cost). Recording itself is the separate Usage analytics switch in Privacy & Data.'],
];

export async function renderFeatureTogglesSection(container) {
  const wrap = document.createElement('div');
  wrap.className = 'sp-custom-section';
  wrap.innerHTML = `<h3 class="sp-section-title"><i class="fa-solid fa-puzzle-piece" aria-hidden="true"></i> Features</h3>
    <div class="sp-section-body" data-ft-list><p class="settings-hint">Loading…</p></div>`;
  container.appendChild(wrap);
  const list = wrap.querySelector('[data-ft-list]');

  // OPT-8: shared getter — one /features request for the whole startup.
  const features = await getFeatures();

  list.innerHTML = FEATURE_TOGGLES.map(([name, label, desc]) => `
    <div class="sp-setting-row">
      <div class="sp-setting-info">
        <div class="sp-setting-label" id="feature-label-${name}">${escapeHtml(label)}</div>
        <div class="sp-setting-desc" id="feature-desc-${name}">${escapeHtml(desc)}</div>
      </div>
      <div class="sp-setting-right">
        <label class="switch" title="${features[name] ? 'Disable' : 'Enable'} ${escapeHtml(label)}">
          <input type="checkbox" data-feature="${name}"${features[name] ? ' checked' : ''}
                 aria-labelledby="feature-label-${name}" aria-describedby="feature-desc-${name}">
          <span class="switch-track"><span class="switch-thumb"></span></span>
        </label>
      </div>
    </div>`).join('');

  list.querySelectorAll('[data-feature]').forEach((btn) => {
    btn.addEventListener('change', async () => {
      const name = btn.dataset.feature;
      const want = btn.checked;
      btn.disabled = true;
      try {
        const res = await apiPost(`/features/${encodeURIComponent(name)}`, { enabled: want });
        const data = await res.json();
        // OPT-8: the toggle response carries the fresh map — seed the
        // shared cache from it instead of refetching.
        updateFeaturesCache(data.features);
        const on = !!data.enabled;
        btn.checked = on;
        const row = FEATURE_TOGGLES.find(([n]) => n === name);
        if (row) btn.closest('.switch')?.setAttribute('title', `${on ? 'Disable' : 'Enable'} ${row[1]}`);
        document.dispatchEvent(new CustomEvent('sangam:features-changed',
          { detail: { features: data.features || {} } }));
        const initMap = {
          voice: ['../voice/voice.js', 'initVoice'],
          image_gen: ['../image/image.js', 'initImage'],
          multi_agent: ['../teams/teams.js', 'initTeams'],
          learning: ['../learn/learn.js', 'initLearn'],
          analytics: ['../analytics/analytics.js', 'initAnalytics'],
        };
        const [modPath, fn] = initMap[name] || [];
        if (modPath) import(modPath).then((m) => m[fn]?.()).catch(() => {});
        showToast({ type: 'success', title: `Feature ${want ? 'enabled' : 'disabled'}` });
      } catch (err) {
        // P9-FUNC: put the switch back — leaving it flipped would show
        // a state the backend never accepted.
        btn.checked = !want;
        showToast({ type: 'error', title: 'Could not toggle feature', message: err?.message || String(err) });
      } finally {
        btn.disabled = false;
      }
    });
  });
}

// ---------------------------------------------------------------------------
// Memory section (delegates to memory-ui.js)
// ---------------------------------------------------------------------------

export function renderMemorySection(container) {
  const wrap = document.createElement('div');
  wrap.className = 'sp-custom-section';
  // UI-simplify: Knowledge → Memories is the one visible home for the
  // memory browser; this Settings copy is a link there plus a collapsed
  // "Browse here" for anyone who wants it without leaving Settings.
  // The underlying browser (memory-ui.js) is unchanged, just collapsed.
  wrap.innerHTML = `<h3 class="sp-section-title"><i class="fa-solid fa-brain" aria-hidden="true"></i> Memories</h3>
    <div class="sp-section-body">
      <p class="settings-hint">Your saved memories live in Knowledge → Memories.</p>
      <button class="btn-secondary btn-sm" type="button" data-mem-open>Open Memories in Knowledge</button>
      <details class="advanced-section">
        <summary>Browse memories here</summary>
        <div data-mem-body><p class="settings-hint">Loading…</p></div>
      </details>
    </div>`;
  container.appendChild(wrap);
  wrap.querySelector('[data-mem-open]').addEventListener('click', () => {
    import('../tabs/tabs.js').then((m) => {
      m.showTool('knowledge');
      // Memories is an in-page section of Knowledge; land on it.
      setTimeout(() => {
        document.querySelector('#knMemories')?.scrollIntoView({ behavior: prefersReducedMotion() ? 'auto' : 'smooth', block: 'start' });
      }, 300);
    }).catch(() => {});
  });
  import('./memory-ui.js').then((m) => {
    const body = wrap.querySelector('[data-mem-body]');
    body.innerHTML = '';
    m.renderMemorySection(body);
  }).catch(() => {
    wrap.querySelector('[data-mem-body]').innerHTML =
      '<p class="settings-hint">Memory settings unavailable.</p>';
  });
}

// ---------------------------------------------------------------------------
// Voice section (delegates to voice.js)
// ---------------------------------------------------------------------------

export function renderVoiceSection(container) {
  const wrap = document.createElement('div');
  wrap.className = 'sp-custom-section';
  wrap.innerHTML = `<h3 class="sp-section-title"><i class="fa-solid fa-microphone" aria-hidden="true"></i> Voice</h3>
    <p class="settings-hint" data-captions-guide tabindex="-1">Captions: there is no captions switch. Dictated words land as text in the message box for you to check, and replies stay as text you can read. Hearing replies read aloud is optional, in Voice.</p>
    <div class="sp-section-body" data-voice-body><p class="settings-hint">Loading…</p></div>`;
  container.appendChild(wrap);
  return import('../voice/voice.js').then((m) => {
    const body = wrap.querySelector('[data-voice-body]');
    body.innerHTML = '';
    if (m.isVoiceEnabled()) return m.renderVoiceSettings(body);
    // P51B85-C: a dead end with directions is still a dead end —
    // turn Voice on right here (same switch as Agents & Safety →
    // Features), then show the voice settings in place.
    body.innerHTML = '<p class="settings-hint">Voice is off. Turn it on to dictate messages and hear replies read aloud.</p>'
      + '<button type="button" class="btn-secondary btn-sm" data-voice-enable>Turn on Voice</button>';
    body.querySelector('[data-voice-enable]').addEventListener('click', async (event) => {
      event.target.disabled = true;
      try {
        const { apiPost } = await import('../../shared/http.js');
        const { updateFeaturesCache } = await import('../../shared/features.js');
        const data = await (await apiPost('/features/voice', { enabled: true })).json();
        updateFeaturesCache(data.features);
        document.dispatchEvent(new CustomEvent('sangam:features-changed',
          { detail: { features: data.features || {} } }));
        body.innerHTML = '';
        await m.renderVoiceSettings(body);
      } catch {
        event.target.disabled = false;
        body.querySelector('.settings-hint').textContent =
          'Could not turn on Voice. Try Agents & Safety → Features → Voice.';
      }
    });
  }).catch(() => {
    // D-POL-10 (R-38b): a dead end must name the path — the Voice
    // section failed to load, so say where voice is configured.
    wrap.querySelector('[data-voice-body]').innerHTML =
      '<p class="settings-hint">Voice settings could not load. Reopen Settings to try again — voice itself is configured under Agents &amp; Safety → Features (Voice) once it loads.</p>';
  });
}

// ---------------------------------------------------------------------------
// Phase 8 B7: merged-away tabs as Settings sub-pages.
// ---------------------------------------------------------------------------

/** Routes UI inside Settings → Models & providers. */
export function renderRoutesSection(container) {
  const wrap = document.createElement('div');
  wrap.className = 'sp-custom-section';
  wrap.innerHTML = `<h3 class="sp-section-title"><i class="fa-solid fa-route" aria-hidden="true"></i> Automatic model choice</h3>
    <div class="sp-section-body" data-routes-body><p class="settings-hint">Loading…</p></div>`;
  container.appendChild(wrap);
  return import('../routing/routes.js').then((m) => {
    const body = wrap.querySelector('[data-routes-body]');
    body.innerHTML = '';
    if (m.renderRoutesTab) return m.renderRoutesTab(body);
    else body.innerHTML = '<p class="settings-hint">Routes UI unavailable.</p>';
  }).catch(() => {
    wrap.querySelector('[data-routes-body]').innerHTML =
      '<p class="settings-hint">Routes UI unavailable.</p>';
  });
}

/** Doctor inside Settings → Models & providers. */
export function renderDoctorSection(container) {
  const wrap = document.createElement('div');
  wrap.className = 'sp-custom-section';
  wrap.innerHTML = `<h3 class="sp-section-title"><i class="fa-solid fa-stethoscope" aria-hidden="true"></i> Connection check</h3>
    <p class="settings-hint">Checks your setup and shows a fix for each failure.</p>
    <div class="sp-section-body" data-doctor-body><p class="settings-hint">Loading…</p></div>`;
  container.appendChild(wrap);
  return import('../home/home.js').then((m) => {
    const body = wrap.querySelector('[data-doctor-body]');
    body.innerHTML = '';
    if (m.renderDoctor) return m.renderDoctor(body, { embedded: true });
    else body.innerHTML = '<p class="settings-hint">Doctor unavailable.</p>';
  }).catch(() => {
    wrap.querySelector('[data-doctor-body]').innerHTML =
      '<p class="settings-hint">Doctor unavailable.</p>';
  });
}

/** Learn mode as a Settings sub-page. */

/** Analytics as a Settings sub-page. */
/**
 * SG-0173 (D-DOC2-2): About Sangam — version, changelog, documentation and
 * support links, served from GET /api/about. Documents open in-app via
 * GET /api/about/doc/{id}; the only outbound link is the project
 * repository, which the endpoint returns (never hard-coded here).
 */
export function renderAboutSection(container) {
  const wrap = document.createElement('div');
  wrap.className = 'sp-custom-section';
  wrap.innerHTML = `
    <h3 class="sp-section-title">About Sangam</h3>
    <div class="sp-section-body" data-about-body><p class="settings-hint">Loading…</p></div>`;
  container.appendChild(wrap);
  const body = wrap.querySelector('[data-about-body]');
  return apiFetch('/about').then((response) => response.json()).then((data) => {
    const version = typeof data?.version === 'string' ? data.version : 'unknown';
    const update = data?.update_available && typeof data?.latest_version === 'string'
      ? ` Version ${data.latest_version} is available.` : '';
    const entries = Array.isArray(data?.changelog) ? data.changelog : [];
    const docs = Array.isArray(data?.documents) ? data.documents : [];
    const support = data?.support && typeof data.support === 'object' ? data.support : {};
    const repo = webLink(support.repository_url);
    body.innerHTML = `
      <p class="settings-hint" data-about-version>Sangam ${escapeHtml(version)}.${escapeHtml(update)}</p>
      <h4>Changelog</h4>
      <div data-about-changelog>${entries.length ? entries.map((entry) => `
        <details class="about-changelog-entry">
          <summary>${escapeHtml(entry.title || 'Untitled')}</summary>
          <p class="settings-hint" style="white-space:pre-wrap">${escapeHtml(entry.body || '')}</p>
        </details>`).join('') : `<p class="settings-hint">${data?.changelog_available === false ? 'No changelog is included in this copy of Sangam.' : 'No changelog entries available.'}</p>`}</div>
      <h4>Documentation</h4>
      <ul data-about-docs>${docs.map((doc) => `
        <li><button type="button" class="btn-secondary btn-sm" data-about-doc="${escapeHtml(doc.id)}">${escapeHtml(doc.title || doc.id)}</button>
        </li>`).join('')}</ul>
      <details class="about-doc-view" data-about-doc-view hidden>
        <summary data-about-doc-title>Document</summary>
        <pre data-about-doc-text style="white-space:pre-wrap"></pre>
      </details>
      <h4>Credits</h4>
      <p class="settings-hint" data-about-credits>Third-party notices, adapted-code credits and licences: <button type="button" class="btn-secondary btn-sm" data-about-credits-open>Open Third-party notices</button></p>
      <h4>Support</h4>
      <p class="settings-hint" data-about-support>${escapeHtml(support.note || 'Sangam is self-hosted. Support is the in-app documentation above and the project repository.')}</p>
      ${repo ? `<p><a class="btn-secondary btn-sm" href="${escapeHtml(repo)}" target="_blank" rel="noopener noreferrer" aria-label="Project repository (opens in a new tab)">Project repository</a></p>` : ''}`;
    // D-POL-2 (R-56): the Credits button opens the same document as the
    // "Third-party notices" entry in the Documentation list above — it
    // must not duplicate that button's data-about-doc hook (the About
    // probe clicks the hook and expects exactly one match).
    body.querySelector('[data-about-credits-open]')?.addEventListener('click', () => {
      body.querySelector('[data-about-doc="credits"]')?.click();
    });
    body.querySelectorAll('[data-about-doc]').forEach((button) => {
      button.addEventListener('click', async () => {
        const view = body.querySelector('[data-about-doc-view]');
        const title = body.querySelector('[data-about-doc-title]');
        const text = body.querySelector('[data-about-doc-text]');
        title.textContent = button.textContent;
        text.textContent = 'Loading this document…';
        view.hidden = false;
        view.open = true;
        try {
          const response = await apiFetch(`/about/doc/${encodeURIComponent(button.dataset.aboutDoc)}`, {}, false);
          text.textContent = response.ok ? await response.text() : 'Could not load this document.';
        } catch {
          text.textContent = 'Could not load this document.';
        }
      });
    });
  }).catch(() => {
    body.innerHTML = '<p class="settings-hint">Could not load About information.</p>';
  });
}

export function renderInsightsSection(container) {
  const wrap = document.createElement('div');
  wrap.className = 'sp-custom-section';
  wrap.innerHTML = `<div class="sp-section-body" data-insights-body><p class="settings-hint">Loading…</p></div>`;
  container.appendChild(wrap);
  return import('../analytics/analytics.js').then((m) => {
    const body = wrap.querySelector('[data-insights-body]');
    body.innerHTML = '';
    if (m.renderAnalyticsTab) return m.renderAnalyticsTab(body);
    else body.innerHTML = '<p class="settings-hint">Analytics unavailable.</p>';
  }).catch(() => {
    wrap.querySelector('[data-insights-body]').innerHTML =
      '<p class="settings-hint">Analytics unavailable.</p>';
  });
}

/**
 * D3: quality / de-slop preview (POST /quality/preview had no frontend).
 * Lives in Settings → Output style & Quality.
 */
export function renderQualityPreview(container) {
  const wrap = document.createElement('div');
  wrap.className = 'sp-custom-section';
  wrap.innerHTML = `
    <h3 class="sp-section-title"><i class="fa-solid fa-wand-magic-sparkles" aria-hidden="true"></i> Writing cleanup</h3>
    <div class="sp-section-body">
      <textarea class="provider-key-input w-full" data-qp-input rows="5"
        placeholder="Paste AI-generated text here…" aria-label="Text to preview"></textarea>
      <div class="qp-actions">
        <select class="provider-key-input" data-qp-mode aria-label="Preview mode">
          <option value="edit">Preview edits</option>
          <option value="detect">Find repeated phrases</option>
        </select>
        <button class="btn-primary btn-sm" type="button" data-qp-run>Preview cleanup</button>
        <button class="btn-secondary btn-sm" type="button" data-qp-lint>Lint text</button>
      </div>
      <p role="status" data-qp-status></p>
      <button class="btn-secondary btn-sm" type="button" data-qp-retry hidden>Retry check</button>
      <div data-qp-out style="margin-top:var(--space-4)"></div>
    </div>`;
  container.appendChild(wrap);
  const input = wrap.querySelector('[data-qp-input]');
  const modeControl = wrap.querySelector('[data-qp-mode]');
  const preview = wrap.querySelector('[data-qp-run]');
  const lint = wrap.querySelector('[data-qp-lint]');
  const status = wrap.querySelector('[data-qp-status]');
  const retry = wrap.querySelector('[data-qp-retry]');
  const out = wrap.querySelector('[data-qp-out]');
  let request = null;
  let retryKind = '';

  function invalidate() {
    request?.controller.abort();
    request = null;
    setWorkspaceDraftStatus(wrap, Boolean(input.value || modeControl.value !== 'edit'));
    retry.hidden = true;
    retry.removeAttribute('aria-disabled');
    status.textContent = '';
    out.removeAttribute('aria-busy');
    out.replaceChildren();
  }

  async function check(kind) {
    if (request?.kind === kind) return;
    const text = input.value;
    if (!text.trim()) {
      status.textContent = 'Enter text to check.';
      input.focus();
      return;
    }
    request?.controller.abort();
    const active = { controller: new AbortController(), kind };
    const { signal } = active.controller;
    request = active;
    const mode = modeControl.value;
    const linting = kind === 'lint';
    status.textContent = linting ? 'Checking text…' : 'Preparing preview…';
    retry.setAttribute('aria-disabled', 'true');
    out.setAttribute('aria-busy', 'true');
    out.replaceChildren();
    try {
      const data = await (await apiFetch(`/quality/${kind}`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(linting ? { text } : { text, mode }), signal,
      })).json();
      if (signal.aborted || !wrap.isConnected) return;
      if (linting) {
        const issues = data.issues || [];
        out.innerHTML = issues.length
          ? `<ul>${issues.map((i) => `<li>${escapeHtml(i.rule)} (line ${escapeHtml(String(i.line))}) “${escapeHtml(i.quote)}”${i.suggestion ? ` — ${escapeHtml(i.suggestion)}` : ''}</li>`).join('')}</ul>`
          : '';
        status.textContent = issues.length === 1 ? 'One possible lint issue found.'
          : issues.length ? `${issues.length} possible lint issues found.` : 'No lint issues found.';
      } else if (mode === 'detect') {
        const dets = data.detections || [];
        out.innerHTML = dets.length
          ? `<ul>${dets.map((d) => `<li>${escapeHtml(d.pattern)} (line ${escapeHtml(String(d.line))}) “${escapeHtml(d.quote)}”</li>`).join('')}</ul>`
          : '';
        status.textContent = dets.length === 1 ? 'One pattern found.'
          : dets.length ? `${dets.length} patterns found.` : 'No repeated phrases found.';
      } else {
        const cleaned = data.cleaned ?? text;
        const what = (data.what_changed || []).map((change) => `<li>${escapeHtml(change.pattern)} “${escapeHtml(change.before)}” → “${escapeHtml(change.after || '(removed)')}”</li>`).join('');
        const changed = cleaned !== text;
        out.innerHTML = changed
          ? `<h4>Preview</h4><pre role="region" class="lib-skill-md" tabindex="0" aria-label="Preview text">${escapeHtml(cleaned)}</pre>${what ? `<h4>Suggested changes</h4><ul>${what}</ul>` : ''}`
          : '';
        status.textContent = changed ? 'Preview ready.' : 'No edits suggested.';
      }
      if (document.activeElement === retry) (linting ? lint : preview).focus();
      retry.hidden = true;
    } catch (error) {
      if (signal.aborted || !wrap.isConnected) return;
      status.textContent = `Could not check text. ${error.message}`;
      retryKind = kind;
      retry.hidden = false;
    } finally {
      if (request === active) {
        request = null;
        out.removeAttribute('aria-busy');
        retry.removeAttribute('aria-disabled');
      }
    }
  }
  input.addEventListener('input', invalidate);
  modeControl.addEventListener('change', invalidate);
  preview.addEventListener('click', () => check('preview'));
  lint.addEventListener('click', () => check('lint'));
  retry.addEventListener('click', () => {
    if (!request && retryKind) check(retryKind);
  });
}

/**
 * B8: workspace presets (features/presets/presets.js was unimported).
 * One-click configurations, wired into Settings → General.
 */
export function renderPresetsSection(container) {
  const wrap = document.createElement('div');
  wrap.className = 'sp-custom-section';
  wrap.innerHTML = `
    <h3 class="sp-section-title"><i class="fa-solid fa-layer-group" aria-hidden="true"></i> Settings presets</h3>
    <p role="status" data-preset-status></p>
    <div class="sp-section-body" data-presets-body><p class="settings-hint">Loading…</p></div>`;
  container.appendChild(wrap);
  const load = () => import('../presets/presets.js').then((m) => {
    const body = wrap.querySelector('[data-presets-body]');
    const status = wrap.querySelector('[data-preset-status]');
    const lastApplied = m.getLastAppliedPreset();
    body.innerHTML = `<div class="lib-grid">${Object.entries(m.PRESETS).map(([id, p]) => `
      <div class="lib-card">
        <div class="lib-card-head">
          <i class="fa-solid ${escapeHtml(p.icon)}" aria-hidden="true"></i>
          <strong>${escapeHtml(p.label)}</strong>
          <span class="sp-cat-badge" data-current-preset="${id}" ${id === lastApplied ? '' : 'hidden'}>${id === lastApplied ? 'Last applied' : ''}</span>
        </div>
        <p class="lib-desc" title="${escapeHtml(p.desc)}">${escapeHtml(p.desc)}</p>
        <div class="lib-card-foot">
          <button class="btn-secondary btn-sm" type="button" data-preset="${id}"
                  aria-label="Apply ${escapeHtml(p.label)} preset">Apply</button>
        </div>
      </div>`).join('')}</div>`;
    const buttons = [...body.querySelectorAll('[data-preset]')];
    let applying = false;
    buttons.forEach((btn) => {
      btn.addEventListener('click', async () => {
        if (applying) return;
        const id = btn.dataset.preset;
        const { label } = m.PRESETS[id];
        applying = true;
        wrap.setAttribute('data-workspace-pending-action', '');
        // P43-UI36: really disable (aria-disabled alone left controls
        // focusable that silently did nothing).
        for (const button of buttons) button.disabled = true;
        status.textContent = `Applying ${label}…`;
        try {
          let error = '';
          const applied = await m.applyPreset(id, { reportError: (message) => { error = message; } });
          if (!wrap.isConnected) return;
          if (applied) {
            for (const badge of body.querySelectorAll('[data-current-preset]')) {
              badge.hidden = badge.dataset.currentPreset !== id;
              badge.textContent = badge.hidden ? '' : 'Last applied';
            }
            status.textContent = `${label} preset applied.`;
          } else {
            status.textContent = error ? `Could not apply ${label}. ${error}` : `Could not apply ${label}. Sign in and try again.`;
          }
        } finally {
          applying = false;
          wrap.removeAttribute('data-workspace-pending-action');
          for (const button of buttons) button.disabled = false;
        }
      });
    });
  }).catch(() => {
    // P43-UI36: named failure with retry in place, not a dead end.
    const body = wrap.querySelector('[data-presets-body]');
    if (!body) return;
    body.innerHTML = '<p class="settings-hint" role="alert">Settings presets could not load. '
      + '<button type="button" class="btn-secondary btn-sm" data-workspace-presets-retry>Try again</button></p>';
    const retry = body.querySelector('[data-workspace-presets-retry]');
    retry?.addEventListener('click', () => {
      if (retry.disabled) return;
      retry.disabled = true;
      body.innerHTML = '<p class="settings-hint">Loading…</p>';
      void load();
    });
  });
  return load();
}

/**
 * P3-45: setup presets (features/setup-presets/setup_presets.js).
 * Server-side declarative presets (Researcher / Coder / Writer) with a
 * real Preview diff, Apply, and Undo. Separate from the Workspace
 * presets above, which only flip local settings.
 * One-click configurations, wired into Settings → General.
 */
export function renderSetupPresetsSection(container) {
  const wrap = document.createElement('div');
  wrap.className = 'sp-custom-section';
  wrap.innerHTML = `
    <h3 class="sp-section-title"><i class="fa-solid fa-sliders" aria-hidden="true"></i> Setup presets</h3>
    <p class="settings-hint">Apply a whole working setup at once — tools, default prompt, agent defaults and settings — as one reversible action. Preview shows exactly what would change; Undo restores the previous state.</p>
    <p role="status" data-setup-preset-status></p>
    <div class="sp-section-body" data-setup-presets-body><p class="settings-hint">Loading…</p></div>`;
  container.appendChild(wrap);
  return import('../setup-presets/setup_presets.js').then((m) => {
    const body = wrap.querySelector('[data-setup-presets-body]');
    const status = wrap.querySelector('[data-setup-preset-status]');
    return m.renderSetupPresets(body).then(() => {
      // The applied preset name is shown on its card; also surface it
      // here so a screen reader user hears it without opening the card.
      if (!wrap.isConnected) return;
      const applied = body.querySelector('[data-applied-badge]:not([hidden])');
      status.textContent = applied
        ? `Applied setup preset: ${applied.closest('[data-setup-preset]').querySelector('strong').textContent}.`
        : '';
    });
  }).catch(() => {
    wrap.querySelector('[data-setup-presets-body]').innerHTML =
      '<p class="settings-hint">Setup presets unavailable.</p>';
  });
}

/**
 * P3-66: Gotify push notifications — opt-in channel to the user's own
 * Gotify server (Settings → General). Server URL + application token +
 * per-event toggles; the token is never shown in full (the API returns
 * only a masked fragment) and a pasted token replaces the stored one.
 * Test sends a real test message and reports the honest outcome;
 * recent delivery attempts show status + HTTP status + error, never a
 * token. No Gotify branding in Sangam — this is the push pattern, not
 * the product.
 */
export const GOTIFY_EVENT_LABELS = {
  run_finished: 'Run finished',
  run_failed: 'Run failed',
  agent_needs_input: 'Agent needs input',
  backup_succeeded: 'Backup succeeded',
  backup_failed: 'Backup failed',
  scheduled_task_done: 'Scheduled task done',
  system_alert: 'System alert',
  calendar_reminder: 'Calendar reminder',
};

export async function renderGotifySection(container) {
  const wrap = document.createElement('div');
  wrap.className = 'sp-custom-section';
  wrap.innerHTML = `
    <h3 class="sp-section-title"><i class="fa-solid fa-bell" aria-hidden="true"></i> Push notifications</h3>
    <p class="settings-hint">Send run alerts to your phone via your own Gotify server. Opt-in — nothing is sent until you save a server and token and switch an event on. In-app notifications keep working either way.</p>
    <div class="sp-section-body" data-gotify-body><p class="settings-hint">Loading…</p></div>
    <p role="status" data-gotify-status></p>`;
  container.appendChild(wrap);
  const body = wrap.querySelector('[data-gotify-body]');
  const status = wrap.querySelector('[data-gotify-status]');

  let settings = null;
  try {
    settings = await (await apiFetch('/notifications/gotify')).json();
  } catch {
    settings = null;
  }
  if (!wrap.isConnected) return;
  if (!settings || typeof settings !== 'object') {
    body.innerHTML = '<p class="settings-hint">Could not load push notification settings.</p>';
    return;
  }

  const events = settings.events && typeof settings.events === 'object' ? settings.events : {};
  body.innerHTML = `
    <div class="provider-status-row" data-gotify-row>
      <label for="gotify-server">Server URL</label>
      <input type="url" id="gotify-server" class="provider-key-input" data-gotify-server
             placeholder="https://gotify.example.com" autocomplete="off"
             value="${escapeHtml(settings.server_url || '')}" aria-label="Gotify server URL">
    </div>
    <div class="provider-status-row" data-gotify-row>
      <label for="gotify-token">Application token</label>
      <input type="password" id="gotify-token" class="provider-key-input" data-gotify-token
             placeholder="${settings.token_set ? 'Paste a new token to replace it…' : 'Paste application token…'}"
             autocomplete="off" aria-label="Gotify application token">
      <span class="provider-state ${settings.token_set ? '' : 'offline'}" data-gotify-token-state style="font-family:var(--font-mono);">${escapeHtml(settings.token_set ? (settings.token_masked || 'Token saved') : 'No token saved')}</span>
    </div>
    ${settings.auto_disabled ? `<p class="settings-hint" data-gotify-disabled role="alert">${escapeHtml(settings.disabled_reason || 'This channel was auto-disabled after repeated failed deliveries. Save settings or send a successful test to re-enable it.')}</p>` : ''}
    <fieldset data-gotify-events>
      <legend class="settings-hint">Send a push when…</legend>
      ${Object.entries(GOTIFY_EVENT_LABELS).map(([event, label]) => `
        <label><input type="checkbox" data-gotify-event="${escapeHtml(event)}" ${events[event] ? 'checked' : ''}> ${escapeHtml(label)}</label>`).join('')}
    </fieldset>
    <div class="qp-actions">
      <button class="btn-primary btn-sm" type="button" data-gotify-save aria-label="Save Gotify push settings">Save</button>
      <button class="btn-secondary btn-sm" type="button" data-gotify-test ${settings.configured ? '' : 'disabled'}>Send test</button>
      ${settings.configured ? '<button class="btn-secondary btn-sm" type="button" data-gotify-remove>Remove channel</button>' : ''}
    </div>
    <h4>Recent deliveries</h4>
    <div data-gotify-deliveries><p class="settings-hint">Loading…</p></div>`;
  const serverInput = body.querySelector('[data-gotify-server]');
  const tokenInput = body.querySelector('[data-gotify-token]');
  addPasswordShowHide(tokenInput, 'token');

  const loadDeliveries = async () => {
    const list = body.querySelector('[data-gotify-deliveries]');
    if (!list) return;
    try {
      const data = await (await apiFetch('/notifications/gotify/deliveries?limit=10')).json();
      const rows = Array.isArray(data.deliveries) ? data.deliveries : [];
      if (!list.isConnected) return;
      list.innerHTML = rows.length ? `<ul>${rows.map((row) => `
        <li><strong>${escapeHtml(row.status === 'sent' ? 'Sent' : 'Failed')}</strong>
        — ${escapeHtml((data.event_labels && data.event_labels[row.event_type]) || row.event_type || 'event')}
        ${row.http_status != null ? `(HTTP ${escapeHtml(String(row.http_status))})` : ''}
        ${row.error_summary ? `— ${escapeHtml(row.error_summary)}` : ''}
        <span class="settings-hint">${escapeHtml(row.attempted_at || '')}</span></li>`).join('')}</ul>`
        : '<p class="settings-hint">No delivery attempts yet.</p>';
    } catch {
      if (list.isConnected) list.innerHTML = '<p class="settings-hint">Could not load delivery attempts.</p>';
    }
  };
  void loadDeliveries();

  const setPending = (pending) => {
    wrap.toggleAttribute('data-workspace-pending-action', pending);
    for (const button of body.querySelectorAll('[data-gotify-save], [data-gotify-test], [data-gotify-remove]')) button.disabled = pending;
  };

  body.querySelector('[data-gotify-save]')?.addEventListener('click', async () => {
    const serverUrl = serverInput.value.trim();
    const token = tokenInput.value.trim();
    if (!serverUrl) { status.textContent = 'Enter the Gotify server URL first.'; serverInput.focus(); return; }
    if (!settings.configured && !token) { status.textContent = 'Paste the application token first.'; tokenInput.focus(); return; }
    const payloadEvents = {};
    for (const box of body.querySelectorAll('[data-gotify-event]')) payloadEvents[box.dataset.gotifyEvent] = box.checked;
    setPending(true);
    status.textContent = 'Saving…';
    try {
      const response = await apiFetch('/notifications/gotify', {
        method: 'PUT', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ server_url: serverUrl, token: token || null, events: payloadEvents }),
      }, false);
      const data = await response.json().catch(() => ({}));
      if (!wrap.isConnected) return;
      if (!response.ok) {
        status.textContent = `Could not save. ${data.detail || 'Check the server URL and token.'}`;
        return;
      }
      settings = data;
      tokenInput.value = '';
      // Phase 3 P3-65-F1: the save response carries token_set /
      // token_masked, so update the token-state span in place — the
      // same text a re-render would show — instead of leaving it on
      // "No token saved" until the section reloads.
      const tokenState = body.querySelector('[data-gotify-token-state]');
      if (tokenState) {
        tokenState.textContent = data.token_set ? (data.token_masked || 'Token saved') : 'No token saved';
        tokenState.classList.toggle('online', Boolean(data.token_set));
        tokenState.classList.toggle('offline', !data.token_set);
      }
      status.textContent = 'Push notification settings saved. Nothing is sent until an event above is switched on.';
      showToast({ type: 'success', title: 'Push notifications', message: 'Settings saved.' });
      const testButton = body.querySelector('[data-gotify-test]');
      if (testButton) testButton.disabled = false;
      void loadDeliveries();
    } catch (error) {
      if (wrap.isConnected) status.textContent = `Could not save. ${error.message}`;
    } finally {
      setPending(false);
    }
  });

  body.querySelector('[data-gotify-test]')?.addEventListener('click', async () => {
    setPending(true);
    status.textContent = 'Sending test notification…';
    try {
      const data = await (await apiPost('/notifications/gotify/test', {})).json();
      if (!wrap.isConnected) return;
      status.textContent = data.ok
        ? `Test notification sent (HTTP ${data.http_status}). Check your phone.`
        : `Test failed: ${data.error || 'Sangam did not say why. Check the settings and try again.'}`;
      void loadDeliveries();
    } catch (error) {
      if (wrap.isConnected) status.textContent = `Test failed: ${error.message}`;
    } finally {
      setPending(false);
    }
  });

  body.querySelector('[data-gotify-remove]')?.addEventListener('click', async () => {
    const confirmed = await showConfirmDialog({
      title: 'Remove push channel?',
      message: 'This deletes the saved Gotify server and token. Delivery history is kept.',
      confirmLabel: 'Remove',
    });
    if (!confirmed) return;
    setPending(true);
    try {
      await apiFetch('/notifications/gotify', { method: 'DELETE' });
      if (!wrap.isConnected) return;
      wrap.remove();
      await renderGotifySection(container);
    } catch (error) {
      if (wrap.isConnected) status.textContent = `Could not remove. ${error.message}`;
    } finally {
      setPending(false);
    }
  });
}

/**
 * P3-74 (#55): Telegram / Discord / Slack / email channels + backups.
 * Each channel: encrypted secret (masked only), per-event toggles grouped
 * by area (runs / backups / scheduled tasks / system), send-test,
 * delivery log, auto-disable banner after repeated failures. Opt-in —
 * nothing is sent until a channel is saved and an event switched on.
 */
const CHANNEL_FIELDS = {
  telegram: [
    { key: 'target', label: 'Chat id', type: 'text', placeholder: '123456789 or @channel' },
    { key: 'secret', label: 'Bot token', type: 'password', placeholder: 'Paste bot token…' },
  ],
  discord: [{ key: 'secret', label: 'Webhook URL', type: 'password', placeholder: 'Paste webhook URL…' }],
  slack: [{ key: 'secret', label: 'Webhook URL', type: 'password', placeholder: 'Paste webhook URL…' }],
  ntfy: [
    { key: 'config.server_url', label: 'Your server URL', type: 'url', placeholder: 'https://push.example.com' },
    { key: 'target', label: 'Topic', type: 'text', placeholder: 'sangam-alerts' },
    { key: 'secret', label: 'Access token (optional)', type: 'password', placeholder: 'Paste access token if your server needs one…' },
  ],
  webhook: [
    { key: 'target', label: 'Webhook address', type: 'url', placeholder: 'https://example.com/sangam-events' },
    { key: 'secret', label: 'Signing secret (optional)', type: 'password', placeholder: 'Shared secret for the X-Sangam-Signature header…' },
  ],
  email: [
    { key: 'target', label: 'Recipient', type: 'email', placeholder: 'you@example.com' },
    { key: 'config.host', label: 'SMTP host', type: 'text', placeholder: 'smtp.example.com' },
    { key: 'config.port', label: 'SMTP port', type: 'number', placeholder: '587' },
    { key: 'config.from', label: 'From', type: 'email', placeholder: 'sangam@example.com' },
    { key: 'secret', label: 'SMTP password', type: 'password', placeholder: 'Paste SMTP password…' },
  ],
};
const EVENT_GROUP_LABELS = { runs: 'Runs', backups: 'Backups', scheduled_tasks: 'Scheduled tasks', system: 'System' };

export async function renderNotifyChannelsSection(container) {
  const wrap = document.createElement('div');
  wrap.className = 'sp-custom-section';
  wrap.innerHTML = `
    <h3 class="sp-section-title"><i class="fa-solid fa-paper-plane" aria-hidden="true"></i> Notification channels</h3>
    <p class="settings-hint">Send alerts to Telegram, Discord, Slack, email, your own topic-push server, or any webhook address you control (Sangam POSTs signed JSON events there). Each channel picks its own events; nothing is sent until you save a channel and switch an event on. A channel that fails 3 deliveries in a row is switched off automatically.</p>
    <div class="sp-section-body" data-channels-body><p class="settings-hint">Loading…</p></div>
    <p role="status" data-channels-status></p>`;
  container.appendChild(wrap);
  const body = wrap.querySelector('[data-channels-body]');
  const status = wrap.querySelector('[data-channels-status]');
  let data = null;
  try { data = await (await apiFetch('/notifications/channels')).json(); } catch { data = null; }
  if (!wrap.isConnected) return;
  const channels = Array.isArray(data?.channels) ? data.channels : null;
  if (!channels) { body.innerHTML = '<p class="settings-hint">Could not load notification channels.</p>'; return; }

  body.innerHTML = channels.map((ch) => `
    <section data-channel="${escapeHtml(ch.channel)}" aria-label="${escapeHtml(ch.label)} channel">
      <h4>${escapeHtml(ch.label)}${ch.configured ? '' : ' <span class="settings-hint">(not configured)</span>'}</h4>
      ${ch.auto_disabled ? `<p class="settings-hint" role="alert" data-channel-disabled>${escapeHtml(ch.disabled_reason || 'Auto-disabled after repeated failed deliveries.')}</p>` : ''}
      ${(CHANNEL_FIELDS[ch.channel] || []).map((f) => {
        const value = f.key === 'target' ? (ch.target || '')
          : f.key.startsWith('config.') ? (ch.config?.[f.key.slice(7)] ?? '') : '';
        const secretState = f.key === 'secret'
          ? ` <span class="provider-state ${ch.secret_set ? '' : 'offline'}" style="font-family:var(--font-mono);">${escapeHtml(ch.secret_set ? (ch.secret_masked || 'Saved') : 'Not saved')}</span>` : '';
        return `<div class="provider-status-row"><label>${escapeHtml(f.label)}
          <input type="${f.type}" class="provider-key-input" data-field="${escapeHtml(f.key)}"
                 placeholder="${escapeHtml(f.placeholder)}" autocomplete="off"
                 value="${escapeHtml(String(value))}" aria-label="${escapeHtml(ch.label)} ${escapeHtml(f.label)}"></label>${secretState}</div>`;
      }).join('')}
      ${Object.entries(ch.event_groups || {}).map(([group, events]) => `
        <fieldset><legend class="settings-hint">${escapeHtml(EVENT_GROUP_LABELS[group] || group)}</legend>
        ${events.map((event) => `<label><input type="checkbox" data-channel-event="${escapeHtml(event)}" ${ch.events?.[event] ? 'checked' : ''}> ${escapeHtml(ch.event_labels?.[event] || event)}</label>`).join('')}
        </fieldset>`).join('')}
      <div class="qp-actions">
        <button class="btn-primary btn-sm" type="button" data-channel-save aria-label="Save ${escapeHtml(ch.label)} channel settings">Save</button>
        <button class="btn-secondary btn-sm" type="button" data-channel-test ${ch.configured ? '' : 'disabled'}>Send test</button>
        ${ch.configured ? '<button class="btn-secondary btn-sm" type="button" data-channel-remove>Remove channel</button>' : ''}
      </div>
      <div data-channel-deliveries><p class="settings-hint">Loading deliveries…</p></div>
    </section>`).join('');

  body.querySelectorAll('input[type="password"]')
    .forEach((input) => addPasswordShowHide(input, 'secret'));
  for (const section of body.querySelectorAll('[data-channel]')) {
    const channel = section.dataset.channel;
    const loadDeliveries = async () => {
      const list = section.querySelector('[data-channel-deliveries]');
      try {
        const d = await (await apiFetch(`/notifications/channels/${channel}/deliveries?limit=5`)).json();
        const rows = Array.isArray(d.deliveries) ? d.deliveries : [];
        if (!list.isConnected) return;
        list.innerHTML = rows.length ? `<ul>${rows.map((r) => `<li><strong>${escapeHtml(r.status === 'sent' ? 'Sent' : 'Failed')}</strong> — ${escapeHtml(r.event_type || 'event')}${r.http_status != null ? ` (HTTP ${escapeHtml(String(r.http_status))})` : ''}${r.error_summary ? ` — ${escapeHtml(r.error_summary)}` : ''} <span class="settings-hint">${escapeHtml(r.attempted_at || '')}</span></li>`).join('')}</ul>`
          : '<p class="settings-hint">No delivery attempts yet.</p>';
      } catch { if (list.isConnected) list.innerHTML = '<p class="settings-hint">Could not load deliveries.</p>'; }
    };
    void loadDeliveries();
    section.querySelector('[data-channel-save]')?.addEventListener('click', async () => {
      const payload = { target: '', config: {}, events: {} };
      for (const input of section.querySelectorAll('[data-field]')) {
        const value = input.value.trim();
        if (input.dataset.field === 'target') payload.target = value;
        else if (input.dataset.field === 'secret') { if (value) payload.secret = value; }
        else if (input.dataset.field.startsWith('config.')) {
          const key = input.dataset.field.slice(7);
          payload.config[key] = key === 'port' ? Number(value || 587) : value;
        }
      }
      for (const box of section.querySelectorAll('[data-channel-event]')) payload.events[box.dataset.channelEvent] = box.checked;
      status.textContent = `Saving ${channel}…`;
      try {
        const response = await apiFetch(`/notifications/channels/${channel}`, {
          method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
        });
        const saved = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(plainApiMessage(response.status, saved.detail));
        showToast({ type: 'success', title: 'Notification channels', message: `${channel} settings saved.` });
        wrap.remove();
        await renderNotifyChannelsSection(container);
        const freshStatus = container.querySelector('[data-channels-status]');
        if (freshStatus) freshStatus.textContent = `${channel} saved. Nothing is sent until an event above is switched on.`;
      } catch (error) { if (wrap.isConnected) status.textContent = `Could not save ${channel}. ${error.message}`; }
    });
    section.querySelector('[data-channel-test]')?.addEventListener('click', async () => {
      status.textContent = `Sending ${channel} test…`;
      try {
        const d = await (await apiPost(`/notifications/channels/${channel}/test`, {})).json();
        if (!wrap.isConnected) return;
        status.textContent = d.ok ? `${channel} test sent${d.http_status != null ? ` (HTTP ${d.http_status})` : ''}.`
          : `${channel} test failed: ${d.error || 'Sangam did not say why. Check the settings and try again.'}`;
        void loadDeliveries();
      } catch (error) { if (wrap.isConnected) status.textContent = `${channel} test failed: ${error.message}`; }
    });
    section.querySelector('[data-channel-remove]')?.addEventListener('click', async () => {
      const confirmed = await showConfirmDialog({
        title: `Remove ${channel} channel?`,
        message: 'This deletes the saved secret and settings. Delivery history is kept.',
        confirmLabel: 'Remove',
      });
      if (!confirmed) return;
      await apiFetch(`/notifications/channels/${channel}`, { method: 'DELETE' });
      if (!wrap.isConnected) return;
      wrap.remove();
      await renderNotifyChannelsSection(container);
    });
  }
}

export async function renderBackupsSection(container, keep = {}) {
  const wrap = document.createElement('div');
  wrap.className = 'sp-custom-section';
  wrap.innerHTML = `
    <h3 class="sp-section-title"><i class="fa-solid fa-box-archive" aria-hidden="true"></i> Backups</h3>
    <p class="settings-hint">Save a copy of your data into a folder, then check it can be restored.</p>
    <p class="settings-hint">Schedule it with a Backup automation, or run one now here. Older copies beyond the number you keep are removed (only Sangam backup folders).</p>
    <details class="sg-disclosure" data-backup-restore-guide>
      <summary>How to restore a backup by hand</summary>
      <p class="settings-hint">Restoring is not a button here yet. To restore by hand:</p>
      <ol class="settings-hint">
        <li>Close Sangam fully.</li>
        <li>Find your current database file — it is sangam.db inside the history folder of Sangam's data folder (SangamData/history/sangam.db for the desktop app) — and move it aside as your safety copy, along with sangam.db-wal and sangam.db-shm if they sit beside it.</li>
        <li>Copy the backup folder's sangam.db into that history folder, and do not leave old sangam.db-wal or sangam.db-shm files beside it — they can replay newer data over the restored copy.</li>
        <li>Start Sangam again.</li>
      </ol>
      <p class="settings-hint">Anything created after the backup was taken will not be in the restored copy; it stays in the safety copy you moved aside. When you restore a copy, connections that can send, sync or spend come back switched off until you review and turn them on again — your saved keys are kept. Public links you published are revoked and public embed widgets come back switched off, and paired phones and personal API tokens are revoked, so nothing old can reach Sangam again until you deliberately set it up or turn it back on.</p>
    </details>
    <div class="sp-section-body" data-backups-body><p class="settings-hint">Loading…</p></div>
    <p role="status" data-backups-status></p>`;
  container.appendChild(wrap);
  const body = wrap.querySelector('[data-backups-body]');
  const status = wrap.querySelector('[data-backups-status]');
  let data = null;
  let loadError = '';
  // RU-D: the list used to fetch 10 and say nothing about the
  // rest — older copies simply looked gone. Page honestly.
  const shown = Math.min(100, Math.max(10, Number(keep.shown) || 10));
  try { data = await (await apiFetch(`/backups?limit=${shown}`)).json(); }
  catch (error) { loadError = error.message || ''; }
  if (!wrap.isConnected) return;
  if (!data || !Array.isArray(data.backups)) {
    // P51B105-D: plain error + retry (DESIGN.md), not a dead end
    // that silently swallowed why loading failed.
    body.innerHTML = `<p class="settings-hint">Could not load backups${loadError ? `: ${escapeHtml(loadError)}` : '.'} Your backups are not changed.</p>
      <div class="qp-actions"><button class="btn-secondary btn-sm" type="button" data-backups-retry>Try again</button></div>`;
    body.querySelector('[data-backups-retry]')?.addEventListener('click', async () => {
      wrap.remove();
      await renderBackupsSection(container);
    });
    return;
  }
  const fmtSize = (n) => n >= 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`;
  // P51B105-D: plain list states — no raw "succeeded", no ISO
  // timestamp, no "1 KB · not verified" for a failed backup that
  // saved nothing.
  const statusLabel = (b) => b.status === 'succeeded' ? 'Backup complete'
    : b.status === 'running' ? 'Backing up…' : 'Backup failed';
  // P51B120-D: list truth after a re-check. A backup whose
  // restore check just failed still read "restore not checked"
  // (or kept claiming "restore verified" from before), because
  // the list never refreshed and the label ignored the result.
  const verifyLabel = (b) => b.verified ? ' · restore verified'
    : (b.verify_detail && !/not checked|disabled/i.test(b.verify_detail)
      ? ' · restore check failed' : ' · restore not checked');
  const fmtWhen = (iso) => {
    const when = iso ? new Date(iso) : null;
    return when && !Number.isNaN(when.getTime())
      ? when.toLocaleString() : (iso || '');
  };
  body.innerHTML = `
    <div class="provider-status-row"><label>Destination folder
      <input type="text" class="provider-key-input" data-backup-destination autocomplete="off"
             value="${escapeHtml(keep.destination || '')}"
             placeholder="${escapeHtml(data.default_destination || '')}" aria-label="Backup destination folder"></label></div>
    <div class="provider-status-row"><label>Keep newest
      <input type="number" class="provider-key-input" data-backup-retention min="1" max="100" value="${escapeHtml(keep.retention || '7')}" aria-label="Backup retention count"></label></div>
    <div class="qp-actions"><button class="btn-primary btn-sm" type="button" data-backup-run>Back up now</button></div>
    <p class="settings-hint">Leave Destination folder blank to use Sangam's own backup folder, or type the full path of a folder. “Keep newest” is how many backup copies to keep.</p>
    <h4>Recent backups</h4>
    ${data.backups.length ? `<p class="settings-hint">Showing ${data.backups.length} of ${Number(data.total) || data.backups.length} backups, newest first.</p>
    <ul>${data.backups.map((b) => `<li>
      <strong>${escapeHtml(statusLabel(b))}</strong>${b.status === 'succeeded' ? verifyLabel(b) : ''}
      ${b.size_bytes ? `· ${escapeHtml(fmtSize(b.size_bytes))}` : ''} · <span class="settings-hint">${escapeHtml(fmtWhen(b.created_at))}</span>
      ${b.path ? `<br><span style="font-family:var(--font-mono);overflow-wrap:anywhere;">${escapeHtml(b.path)}</span>` : ''}
      ${b.error ? `<br>${escapeHtml(b.error)}` : ''}
      ${b.path ? ` <button class="btn-secondary btn-sm" type="button" data-backup-verify="${escapeHtml(b.id)}">Verify restore</button>` : ''}
    </li>`).join('')}</ul>
    ${data.backups.length < (Number(data.total) || 0) && shown < 100
      ? '<div class="qp-actions"><button class="btn-secondary btn-sm" type="button" data-backups-more>Show older backups</button></div>'
      : (Number(data.total) || 0) > 100
        ? '<p class="settings-hint">Only the newest 100 backups are listed here; older copies stay in the destination folder.</p>' : ''}`
    : '<p class="settings-hint">No backups yet. Use “Back up now” above to save your first copy.</p>'}`;
  body.querySelector('[data-backups-more]')?.addEventListener('click', async () => {
    const keep = {
      destination: body.querySelector('[data-backup-destination]')?.value || '',
      retention: body.querySelector('[data-backup-retention]')?.value || '7',
      shown: shown + 10,
    };
    wrap.remove();
    await renderBackupsSection(container, keep);
    // Focus stays with the list controls, never the page body.
    (container.querySelector('[data-backups-more]')
      || container.querySelector('[data-backup-run]'))?.focus();
  });
  body.querySelector('[data-backup-run]')?.addEventListener('click', async (event) => {
    const runButton = event.currentTarget;
    const retentionInput = body.querySelector('[data-backup-retention]');
    const retention = Number(retentionInput.value);
    if (!Number.isInteger(retention) || retention < 1 || retention > 100) {
      // Plain, in the label's own words, before anything runs.
      status.textContent = '“Keep newest” must be a whole number from 1 to 100. Nothing was backed up.';
      retentionInput.setAttribute('aria-invalid', 'true');
      retentionInput.addEventListener('input', () =>
        retentionInput.removeAttribute('aria-invalid'), { once: true });
      retentionInput.focus();
      return;
    }
    runButton.disabled = true;
    status.textContent = 'Backing up and verifying the restore…';
    try {
      const response = await apiFetch('/backups/run', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          destination: body.querySelector('[data-backup-destination]').value.trim(),
          retention,
          verify: true,
        }),
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(plainApiMessage(response.status, result.detail));
      const message = result.ok
        ? `Backup complete${result.verified ? ' and restore verified' : ''}: ${result.path}`
        : (result.error || 'Backup failed. Sangam did not say why. Try again.');
      const keep = {
        destination: body.querySelector('[data-backup-destination]').value,
        retention: retentionInput.value,
        shown,
      };
      wrap.remove();
      await renderBackupsSection(container, keep);
      const freshStatus = container.querySelector('[data-backups-status]');
      if (freshStatus) freshStatus.textContent = message;
      // RU-D: focus used to fall to the page body on re-render.
      container.querySelector('[data-backup-run]')?.focus();
    } catch (error) {
      // P51B105-D: a failed run used to leave “Back up now”
      // disabled forever — no retry without leaving Settings.
      if (wrap.isConnected) {
        // A refused destination never started a backup; the
        // plain reason already says nothing was backed up.
        status.textContent = /nothing was backed up/i.test(error.message)
          ? `${error.message} You can try again.`
          : `Backup failed: ${error.message} You can try again.`;
        runButton.disabled = false;
      }
    }
  });
  for (const button of body.querySelectorAll('[data-backup-verify]')) {
    button.addEventListener('click', async () => {
      if (button.disabled) return;
      button.disabled = true;
      status.textContent = 'Checking that this backup can be restored…';
      try {
        const d = await (await apiPost(`/backups/${encodeURIComponent(button.dataset.backupVerify)}/verify`, {})).json();
        const message = d.ok
          ? (d.detail || 'Restore verified.')
          : `Restore check failed: ${d.detail || 'Sangam did not say why. Run a new backup.'}`;
        if (!wrap.isConnected) return;
        // Refresh the list so its verified/failed label matches
        // this result; typed destination/keep values survive.
        const keep = {
          destination: body.querySelector('[data-backup-destination]')?.value || '',
          retention: body.querySelector('[data-backup-retention]')?.value || '7',
          shown,
        };
        const verifyId = button.dataset.backupVerify;
        wrap.remove();
        await renderBackupsSection(container, keep);
        const freshStatus = container.querySelector('[data-backups-status]');
        if (freshStatus) freshStatus.textContent = message;
        (container.querySelector(`[data-backup-verify="${verifyId}"]`)
          || container.querySelector('[data-backup-run]'))?.focus();
      } catch (error) {
        if (wrap.isConnected) {
          status.textContent = `Restore check failed: ${error.message}`;
          button.disabled = false;
        }
      }
    });
  }
}

// ---------------------------------------------------------------------------
// P47-TELLING: proactive telling settings — quiet hours, per-source
// toggles, spoken-urgent opt-in. Plain words first; Sangam tells him
// what finished, what failed and what needs him, and never nags.
// ---------------------------------------------------------------------------

export async function renderTellingSection(container) {
  const wrap = document.createElement('div');
  wrap.className = 'sp-custom-section';
  wrap.innerHTML = `
    <h3 class="sp-section-title"><i class="fa-solid fa-bell" aria-hidden="true"></i> Telling you things</h3>
    <p class="settings-hint">Sangam tells you when work finishes or fails, an approval is waiting, a reminder is due, something is starting soon, or your budget needs attention. Quiet hours hold everything except urgent things until morning.</p>
    <div class="sp-section-body" data-telling-body><p class="settings-hint">Loading…</p></div>
    <p role="status" data-telling-status></p>`;
  container.appendChild(wrap);
  const body = wrap.querySelector('[data-telling-body]');
  const status = wrap.querySelector('[data-telling-status]');

  let data = null;
  try {
    data = await (await apiFetch('/telling/settings')).json();
  } catch { data = null; }
  if (!wrap.isConnected) return;
  if (!data?.settings) {
    body.innerHTML = '<p class="settings-hint">Could not load telling settings.</p>';
    return;
  }
  const settings = data.settings;
  const labels = data.source_labels || {};
  const localZone = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';
  const switchRow = (key, label, desc, checked) => `
    <div class="sp-setting-row">
      <div class="sp-setting-info">
        <div class="sp-setting-label" id="telling-label-${key}">${escapeHtml(label)}</div>
        <div class="sp-setting-desc" id="telling-desc-${key}">${escapeHtml(desc)}</div>
      </div>
      <div class="sp-setting-right">
        <label class="switch" title="${checked ? 'Switch off' : 'Switch on'} ${escapeHtml(label)}">
          <input type="checkbox" data-telling="${key}"${checked ? ' checked' : ''}
                 aria-labelledby="telling-label-${key}" aria-describedby="telling-desc-${key}">
          <span class="switch-track"><span class="switch-thumb"></span></span>
        </label>
      </div>
    </div>`;

  body.innerHTML = `
    ${switchRow('enabled', 'Tell me things', 'The calm strip and digest. Off means Sangam never proactively tells you.', settings.enabled)}
    <div class="sp-setting-row">
      <div class="sp-setting-info">
        <div class="sp-setting-label">Quiet hours</div>
        <div class="sp-setting-desc">Hold non-urgent tellings between these times. Leave both empty for no quiet hours.</div>
      </div>
      <div class="sp-setting-right">
        <label>From <input type="time" data-telling-quiet-start value="${escapeHtml(settings.quiet_start || '')}"></label>
        <label>to <input type="time" data-telling-quiet-end value="${escapeHtml(settings.quiet_end || '')}"></label>
      </div>
    </div>
    <div class="sp-setting-row">
      <div class="sp-setting-info">
        <div class="sp-setting-label">Timezone</div>
        <div class="sp-setting-desc">Quiet hours use this timezone. Yours looks like ${escapeHtml(localZone)}.</div>
      </div>
      <div class="sp-setting-right">
        <input type="text" data-telling-timezone value="${escapeHtml(settings.timezone || localZone)}"
               aria-label="Timezone for quiet hours" autocomplete="off">
      </div>
    </div>
    ${switchRow('speak_urgent', 'Speak urgent things aloud', 'Even in quiet hours. Needs-you things are spoken only while voice replies are on.', settings.speak_urgent)}
    ${Object.entries(labels).map(([source, label]) =>
      switchRow(`source-${source}`, label, '', settings.sources?.[source] !== false)).join('')}
    <button class="btn-primary btn-sm" data-telling-save>Save telling settings</button>`;

  body.querySelector('[data-telling-save]').addEventListener('click', async (event) => {
    const btn = event.currentTarget;
    if (btn.disabled) return;
    btn.disabled = true;
    const quietStart = body.querySelector('[data-telling-quiet-start]').value || null;
    const quietEnd = body.querySelector('[data-telling-quiet-end]').value || null;
    const payload = {
      enabled: body.querySelector('[data-telling="enabled"]').checked,
      quiet_start: quietStart,
      quiet_end: quietEnd,
      timezone: body.querySelector('[data-telling-timezone]').value.trim() || localZone,
      speak_urgent: body.querySelector('[data-telling="speak_urgent"]').checked,
      sources: Object.fromEntries(Object.keys(labels).map((source) => [
        source, body.querySelector(`[data-telling="source-${source}"]`).checked,
      ])),
    };
    try {
      const res = await apiFetch('/telling/settings', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ settings: payload }),
      });
      const result = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(result.detail || 'Could not save telling settings.');
      status.textContent = 'Telling settings saved.';
      showToast({ type: 'success', title: 'Telling settings saved' });
    } catch (err) {
      status.textContent = err?.message || String(err);
    } finally {
      btn.disabled = false;
    }
  });
}
