/**
 * Setup presets (Phase 3 P3-45) — declarative setup presets from the
 * backend (Researcher / Coder / Writer), adapted from the winutil
 * declarative-preset idea: one reversible action that sets tools,
 * default prompts, agent defaults and settings, with a real preview
 * diff first and an undo that restores the prior state.
 *
 * This is separate from the frontend-only Workspace presets
 * (features/presets/presets.js), which only flip local settings and
 * remember the last one in localStorage. Setup presets live on the
 * server, record a snapshot, and can be undone.
 */
import { apiFetch } from '../../shared/http.js';
import { escapeHtml } from '../../shared/utils.js';
import { showToast } from '../../shared/toast.js';
import { refreshSettingsFromServer } from '../../shared/settings_store.js';
import { getFeatures, invalidateFeatureCache } from '../../shared/features.js';


function formatValue(value) {
  if (typeof value === 'boolean') return value ? 'on' : 'off';
  if (Array.isArray(value)) return value.join(', ');
  if (value === null || value === undefined) return '—';
  return String(value);
}

function groupLabel(kind) {
  return {
    features: 'Tools',
    default_prompt: 'Default prompt',
    agent_defaults: 'Agent defaults',
    settings: 'Settings',
    agent_template: 'Agent',
  }[kind] || kind;
}

function changeSummary(change) {
  if (change.kind === 'default_prompt') {
    const body = String(change.value || '');
    const excerpt = body.length > 80 ? `${body.slice(0, 80)}…` : body;
    return `${change.key}: ${excerpt}`;
  }
  if (change.kind === 'agent_template') return String(change.label || change.key || 'Agent').replace(/^Agent: /, '');
  return `${change.key}: ${formatValue(change.value)}`;
}

/** The applied setup preset ({name, label}) or null. Best-effort: null when offline. */
export async function fetchAppliedSetupPreset() {
  try {
    const data = await (await apiFetch('/presets')).json();
    if (!data || !data.applied_preset) return null;
    const preset = (data.presets || []).find((p) => p.name === data.applied_preset);
    return { name: data.applied_preset, label: preset ? preset.label : data.applied_preset };
  } catch {
    return null;
  }
}

async function refreshLocalState() {
  // P43-UI36: report whether local state really refreshed, so an
  // apply/undo whose refresh failed is not plain fake success.
  let ok = true;
  try { await refreshSettingsFromServer(); } catch { ok = false; }
  try {
    invalidateFeatureCache();
    const features = await getFeatures();
    document.dispatchEvent(new CustomEvent('sangam:features-changed', { detail: { features } }));
  } catch { ok = false; }
  return ok;
}

let setupPresetsSeq = 0;

export async function renderSetupPresets(body, focusPreset = null) {
  const seq = ++setupPresetsSeq;
  let data;
  try {
    data = await (await apiFetch('/presets')).json();
    if (seq !== setupPresetsSeq || !body.isConnected) return;
  } catch {
    if (seq !== setupPresetsSeq || !body.isConnected) return;
    // P31-UI24: a failed load was a dead end with no way forward.
    body.innerHTML = '<p class="settings-hint" role="alert">Setup presets could not be loaded. '
      + '<button type="button" class="btn-secondary btn-sm" data-presets-retry>Try again</button></p>';
    body.querySelector('[data-presets-retry]')?.addEventListener('click', () => void renderSetupPresets(body));
    return;
  }
  if (!Array.isArray(data.presets) || !data.presets.length) {
    body.innerHTML = '<p class="settings-hint">No setup presets are available.</p>';
    return;
  }
  const applied = data.applied_preset || null;
  const presets = data.presets || [];
  body.innerHTML = `<div class="lib-grid">${presets.map((preset) => {
    const groups = {};
    for (const change of preset.change_list || []) {
      (groups[change.kind] ||= []).push(change);
    }
    const order = ['features', 'default_prompt', 'agent_defaults', 'settings', 'agent_template'];
    const list = order.filter((kind) => groups[kind]).map((kind) => `
      <div class="lib-card-meta"><strong>${escapeHtml(groupLabel(kind))}:</strong>
        ${groups[kind].map((c) => `<span>${escapeHtml(changeSummary(c))}</span>`).join(' · ')}
      </div>`).join('');
    return `
      <div class="lib-card" data-setup-preset="${escapeHtml(preset.name)}">
        <div class="lib-card-head">
          <i class="fa-solid fa-layer-group" aria-hidden="true"></i>
          <strong>${escapeHtml(preset.label)}</strong>
          <span class="sp-cat-badge" data-applied-badge ${preset.name === applied ? '' : 'hidden'}>Applied</span>
        </div>
        <p class="lib-desc" title="${escapeHtml(preset.description)}">${escapeHtml(preset.description)}</p>
        <div class="lib-card-meta-list">${list}</div>
        <div data-preview-region></div>
        <div class="lib-card-foot">
          <button class="btn-secondary btn-sm" type="button" data-preview="${escapeHtml(preset.name)}" aria-label="Preview preset ${escapeHtml(preset.label)}">Preview</button>
          <button class="btn-secondary btn-sm" type="button" data-undo="${escapeHtml(preset.name)}" aria-label="Undo preset ${escapeHtml(preset.label)}"
                  ${preset.name === applied ? '' : 'hidden'}>Undo</button>
        </div>
      </div>`;
  }).join('')}</div>`;

  let busy = false;
  const setBusy = (on) => {
    busy = on;
    // P31-UI24: aria-disabled alone still let keyboard/AT users land
    // on controls that silently did nothing; disable for real, and
    // restore only the buttons this busy period disabled.
    body.querySelectorAll('button').forEach((b) => {
      if (on && !b.disabled) { b.disabled = true; b.dataset.presetBusyDisabled = '1'; }
      else if (!on && b.dataset.presetBusyDisabled) { b.disabled = false; delete b.dataset.presetBusyDisabled; }
    });
  };
  const restorePresetFocus = (name) => {
    const card = body.querySelector(`[data-setup-preset="${CSS.escape(name)}"]`);
    const target = card?.querySelector('[data-undo]:not([hidden])')
      || card?.querySelector('[data-preview]');
    target?.focus();
  };

  body.querySelectorAll('[data-preview]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      if (busy) return;
      const name = btn.dataset.preview;
      const card = body.querySelector(`[data-setup-preset="${name}"]`);
      const region = card.querySelector('[data-preview-region]');
      const hadFocus = document.activeElement === btn;
      const loadPreview = async () => {
      setBusy(true);
      try {
        const preview = await (await apiFetch(`/presets/${encodeURIComponent(name)}/preview`, { method: 'POST' })).json();
        if (!Array.isArray(preview.changes)) throw new Error('Preview came back in an unexpected shape.');
        const changed = preview.changes.filter((c) => c.changed);
        const unchanged = preview.changes.filter((c) => !c.changed);
        region.innerHTML = `
          <div class="lib-card-meta-list">
            <p class="settings-hint" role="status">${changed.length
              ? `${changed.length} change${changed.length === 1 ? '' : 's'} would apply:`
              : 'Already applied — nothing would change.'}</p>
            ${changed.slice(0, 12).map((c) => `
              <div class="lib-card-meta"><strong>${escapeHtml(c.label)}:</strong>
                ${escapeHtml(formatValue(c.previous))} → ${escapeHtml(formatValue(c.next))}
              </div>`).join('')}
            ${changed.length > 12 ? `<p class="settings-hint">Showing the first 12 of ${changed.length} changes.</p>` : ''}
            ${unchanged.length ? `<p class="settings-hint">${unchanged.length} already set.</p>` : ''}
          </div>
          <div class="lib-card-foot">
            <button class="btn-primary btn-sm" type="button" data-apply="${escapeHtml(name)}"
                    ${changed.length ? '' : 'disabled'}>Apply ${escapeHtml(name)}</button>
          </div>`;
        region.dataset.hasPreview = '1';
        region.querySelector('[data-apply]').addEventListener('click', async () => {
          if (busy) return;
          setBusy(true);
          try {
            await apiFetch(`/presets/${encodeURIComponent(name)}/apply`, { method: 'POST' });
            const refreshed = await refreshLocalState();
            document.dispatchEvent(new CustomEvent('sangam:setup-preset-applied',
              { detail: { preset: name } }));
            showToast({ type: 'success', title: `Setup preset applied: ${name}`,
              message: refreshed ? undefined : 'Applied, but this screen may show old settings. Reload Sangam to see them.' });
            await renderSetupPresets(body, name);
          } catch (error) {
            showToast({ type: 'error', title: `Could not apply ${name}`, message: String(error?.message || error) });
          } finally {
            setBusy(false);
          }
        });
      } catch (error) {
        // P43-UI36: a failed re-preview keeps the earlier preview
        // (labelled) instead of wiping it; retry in place either way.
        const note = document.createElement('p');
        note.className = 'settings-hint';
        note.setAttribute('role', 'alert');
        note.textContent = region.dataset.hasPreview
          ? 'Preview could not refresh — the preview above may be out of date. '
          : `Preview unavailable: ${String(error?.message || error)} `;
        const retry = document.createElement('button');
        retry.type = 'button';
        retry.className = 'btn-secondary btn-sm';
        retry.setAttribute('data-preview-retry', '');
        retry.textContent = 'Try again';
        retry.addEventListener('click', () => {
          if (busy || retry.disabled) return;
          retry.disabled = true;
          note.remove();
          void loadPreview();
        });
        note.append(retry);
        region.querySelector('[data-preview-note]')?.remove();
        note.setAttribute('data-preview-note', '');
        region.append(note);
        showToast({ type: 'error', title: 'Preview failed', message: String(error?.message || error) });
      } finally {
        setBusy(false);
        if (hadFocus && document.activeElement === document.body) {
          (region.querySelector('[data-apply]:not([disabled])') || btn).focus();
        }
      }
      };
      await loadPreview();
    });
  });

  body.querySelectorAll('[data-undo]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      if (busy) return;
      const name = btn.dataset.undo;
      setBusy(true);
      try {
        const result = await (await apiFetch(`/presets/${encodeURIComponent(name)}/undo`, { method: 'POST' })).json();
        const refreshed = await refreshLocalState();
        document.dispatchEvent(new CustomEvent('sangam:setup-preset-applied',
          { detail: { preset: null } }));
        const kept = (result.retained_modified || []).length;
        showToast({
          type: 'success',
          title: `Setup preset undone: ${name}`,
          message: [kept ? `${kept} item${kept === 1 ? '' : 's'} you edited were kept as-is.` : '',
            refreshed ? '' : 'Undone, but this screen may show old settings. Reload Sangam to see them.']
            .filter(Boolean).join(' ') || undefined,
        });
        await renderSetupPresets(body, name);
      } catch (error) {
        showToast({ type: 'error', title: `Could not undo ${name}`, message: String(error?.message || error) });
      } finally {
        setBusy(false);
      }
    });
  });
  if (focusPreset) restorePresetFocus(focusPreset);
}
