/**
 * Library view — Skills, MCP Servers, Extensions, Templates (Sangam-native, Phase 4).
 *
 * Data comes from GET /api/extensions (kinds: skill, mcp_server, tool,
 * provider, capability). Enable/disable via POST /api/extensions/{name}/enable|disable.
 * There is currently no backend install/delete endpoint, so those actions are
 * honestly unavailable (not fake buttons).
 * REF-4 (D-REF-14): capability rows are read-only status, not toggles —
 * their on/off state is enforced by feature_flags only, so the registry
 * toggle in this list could never change anything. Flag-backed
 * capabilities link to Settings → Features; the others are always on.
 */
import { apiFetch, apiGet, apiPost, apiPut, apiDelete } from '../../shared/http.js';
import { showToast } from '../../shared/toast.js';
import { getFeatures } from '../../shared/features.js';
import { escapeHtml, prefersReducedMotion, setWorkspaceDraftStatus } from '../../shared/utils.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { wireSectionTabs } from '../../shared/section_tabs.js';

console.log('[Module] library.js loaded');

const TABS = [
  { id: 'skills', label: 'Skills', icon: 'fa-wand-magic-sparkles' },
  { id: 'mcp', label: 'MCP Servers', icon: 'fa-plug' },
  { id: 'extensions', label: 'Extensions', icon: 'fa-puzzle-piece' },
  { id: 'templates', label: 'Prompts', icon: 'fa-file-lines' },
];

// DOM-owned state stays collectible when a workspace closes. Only mutation
// coordination is shared; selection, filters and previews remain local.
const libraryStates = new WeakMap();
const pendingChanges = new Map();
const confirmedChanges = new Map();
let changeRevision = 0;

function createLibraryState(activeTab) {
  return {
    activeTab, extensions: [], kindFilter: 'all', features: {},
    versionDrafts: new Map(), confirmedVersions: new Map(), pendingWrites: new Set(),
  };
}

function beginLibraryWrite(host, key) {
  const state = libraryStates.get(host);
  if (!host?.isConnected || state.pendingWrites.has(key)) return;
  state.pendingWrites.add(key);
  host.setAttribute('data-workspace-pending-action', '');
  return () => {
    state.pendingWrites.delete(key);
    host.toggleAttribute('data-workspace-pending-action', state.pendingWrites.size > 0);
  };
}

function forEachLibrary(callback) {
  document.querySelectorAll('[data-library-state]').forEach((host) => {
    const state = libraryStates.get(host);
    if (state) callback(host, state);
  });
}

function syncExtensionControls() {
  forEachLibrary((host, state) => {
    host.querySelectorAll('[data-toggle-ext], [data-mcp]').forEach((control) => {
      const name = control.dataset.toggleExt || control.dataset.mcp;
      const ext = state.extensions.find((item) => item.name === name);
      if (!ext) return;
      const pending = pendingChanges.has(name);
      const enabled = pending ? pendingChanges.get(name) : Boolean(ext.enabled);
      control.disabled = pending;
      if (control.matches('[data-toggle-ext]')) {
        control.checked = enabled;
        control.closest('label').title = enabled ? 'Disable' : 'Enable';
      } else {
        control.dataset.on = enabled ? '0' : '1';
        control.textContent = enabled ? 'Disconnect' : 'Connect';
        const status = control.closest('.lib-row').querySelector('.lib-status');
        status.textContent = pending ? 'Updating…' : enabled ? 'Connected' : 'Off';
        status.classList.toggle('on', enabled);
        status.classList.toggle('off', !enabled);
      }
    });
  });
}

async function changeExtension(host, name, enabled) {
  if (pendingChanges.has(name)) return;
  const finish = beginLibraryWrite(host, `extension:${name}`);
  if (!finish) return;
  pendingChanges.set(name, enabled);
  syncExtensionControls();
  try {
    await apiPost(`/extensions/${encodeURIComponent(name)}/${enabled ? 'enable' : 'disable'}`, {});
    confirmedChanges.set(name, { enabled, revision: ++changeRevision });
    forEachLibrary((_host, state) => {
      const ext = state.extensions.find((item) => item.name === name);
      if (ext) ext.enabled = enabled;
    });
    showToast({ type: 'success', title: `${name} ${enabled ? 'enabled' : 'disabled'}` });
  } catch (err) {
    showToast({ type: 'error', title: 'Toggle failed', message: err?.message || String(err) });
  } finally {
    pendingChanges.delete(name);
    syncExtensionControls();
    finish();
  }
}

export function renderLibrary(bodyEl) {
  const state = createLibraryState('skills');
  bodyEl.innerHTML = `
    <div class="library">
      <div class="library-tabs" role="tablist" aria-label="Library sections">
        ${TABS.map((t) => `
          <button class="library-tab${t.id === state.activeTab ? ' active' : ''}" role="tab"
            data-libtab="${t.id}" aria-selected="${t.id === state.activeTab}">
            <i class="fa-solid ${t.icon}"></i> ${t.label}
          </button>`).join('')}
      </div>
      <div data-library-panels><div class="library-body" id="libraryBody"></div></div>
    </div>`;
  const panelHost = bodyEl.querySelector('[data-library-panels]');
  const content = bodyEl.querySelector('#libraryBody');
  const tabs = wireSectionTabs(bodyEl.querySelector('[role="tablist"]'), panelHost, 'libtab', (section) => {
    tabs.select(section);
    if (state.activeTab === section) return;
    state.activeTab = section;
    tabs.panel(section).append(content);
    renderTab(bodyEl, state);
  }, { activation: 'automatic' }); // SG-0033 decision 2026-12-04: Library panels
  // render synchronously from already-fetched state (Prompts are static), so
  // arrow keys activate as well as move focus — the APG recommendation for
  // instantly-switching panels. The other wireSectionTabs tablists stay
  // manual: their panels mount asynchronously, and Create can confirm a
  // discard when leaving a dirty document.
  tabs.panel(state.activeTab).append(content);
  return loadExtensions(bodyEl, state);
}

async function loadExtensions(bodyEl, state) {
  if (state.loading) return;
  const wrap = bodyEl.querySelector('#libraryBody');
  if (!wrap) return;
  wrap.dataset.libraryState = '';
  libraryStates.set(wrap, state);
  state.loading = true;
  state.loadError = null;
  const startedRevision = changeRevision;
  const ownsHost = () => wrap.isConnected && bodyEl.querySelector('#libraryBody') === wrap
    && libraryStates.get(wrap) === state;
  renderTab(bodyEl, state);
  try {
    const data = await (await apiFetch('/extensions')).json();
    if (!ownsHost()) return;
    if (!Array.isArray(data?.extensions)) throw new Error('Invalid extensions response');
    state.extensions = data.extensions;
    // REF-4 (D-REF-14): the enforced flag map for the capability rows'
    // read-only status (the registry enabled flag is not enforcement).
    state.features = await getFeatures();
    // A snapshot requested before a confirmed toggle must not undo that toggle.
    for (const ext of state.extensions) {
      const change = confirmedChanges.get(ext.name);
      if (change && change.revision > startedRevision) ext.enabled = change.enabled;
    }
  } catch (err) {
    if (ownsHost()) state.loadError = String(err?.message || err);
  } finally {
    state.loading = false;
    // Prompts has no dependency on this request. Keep its existing DOM intact.
    if (ownsHost() && state.activeTab !== 'templates') renderTab(bodyEl, state);
  }
}

/** Feature-tab entry point: render a single Library section as its own tab.
 *  Used by tabs/features.js so Skills / MCP / Extensions / Prompts are
 *  independently openable tabs — same renderers, no duplicate logic. */
export async function renderLibrarySection(bodyEl, tabId) {
  if (!bodyEl) return;
  const allowed = new Set(TABS.map((t) => t.id));
  const section = allowed.has(tabId) ? tabId : 'skills';
  const state = createLibraryState(section);
  bodyEl.innerHTML = `
    <div class="library">
      <div class="library-body" id="libraryBody"></div>
    </div>`;
  await loadExtensions(bodyEl, state);
}

function renderTab(bodyEl, state) {
  const host = bodyEl.querySelector('#libraryBody');
  if (!host || libraryStates.get(host) !== state) return;
  const needsExtensions = state.activeTab !== 'templates';
  host.setAttribute('aria-busy', String(needsExtensions && Boolean(state.loading)));
  // Async actions retain their own section target after the user navigates.
  const wrap = document.createElement('div');
  host.replaceChildren(wrap);
  if (needsExtensions && state.loading) {
    wrap.innerHTML = '<p class="settings-hint">Loading…</p>';
  } else if (needsExtensions && state.loadError) {
    const error = document.createElement('p');
    error.className = 'settings-hint';
    error.setAttribute('role', 'alert');
    error.textContent = `Could not load extensions: ${state.loadError}`;
    const retry = document.createElement('button');
    retry.type = 'button';
    retry.className = 'btn-secondary btn-sm';
    retry.textContent = 'Retry loading extensions';
    retry.addEventListener('click', () => loadExtensions(bodyEl, state));
    wrap.append(error, retry);
  } else if (state.activeTab === 'skills') renderSkills(wrap, state);
  else if (state.activeTab === 'mcp') renderMcp(wrap, state);
  else if (state.activeTab === 'extensions') renderExtensions(wrap, state);
  else renderTemplates(wrap);
}

function kindBadge(kind) {
  return `<span class="lib-kind">${escapeHtml(kind || 'unknown')}</span>`;
}

function toggleSwitch(ext) {
  return `<label class="switch" title="${ext.enabled ? 'Disable' : 'Enable'}">
    <input type="checkbox" data-toggle-ext="${escapeHtml(ext.name)}"${ext.enabled ? ' checked' : ''}>
    <span class="switch-track"><span class="switch-thumb"></span></span>
  </label>`;
}

function wireToggles(wrap) {
  wrap.querySelectorAll('[data-toggle-ext]').forEach((cb) => {
    cb.addEventListener('change', () => changeExtension(wrap.closest('[data-library-state]'), cb.dataset.toggleExt, cb.checked));
  });
  syncExtensionControls();
}

function wireVersionEditor(edit, { key, saved, submit, label, allowEmpty = true }) {
  const host = edit.closest('[data-library-state]');
  const state = libraryStates.get(host);
  edit.dataset.versionEditor = key;
  const input = edit.querySelector('[data-version-input]');
  const baseline = () => state.confirmedVersions.get(key) ?? saved;
  const updateDraft = () => {
    if (input.value.trim() === baseline()) state.versionDrafts.delete(key);
    else state.versionDrafts.set(key, input.value);
    setWorkspaceDraftStatus(host, state.versionDrafts.size > 0);
  };
  const updateControls = () => {
    const current = host.querySelector(`[data-version-editor="${CSS.escape(key)}"]`);
    if (!current) return;
    const savedLabel = current.querySelector('[data-saved-version]');
    if (savedLabel) savedLabel.textContent = baseline() || 'none';
    current.querySelector('[data-version-input]').value = state.versionDrafts.get(key) ?? baseline();
    current.querySelectorAll('[data-version-action]').forEach((button) => {
      button.disabled = state.pendingWrites.has(key);
    });
    return current.querySelector('[data-version-status]');
  };
  updateControls();
  input.addEventListener('input', updateDraft);
  edit.querySelectorAll('[data-version-action]').forEach((button) => {
    button.addEventListener('click', async () => {
      const clear = button.dataset.versionAction === 'clear';
      const version = clear ? '' : input.value.trim();
      if (!clear && !version && !allowEmpty) return;
      const finish = beginLibraryWrite(host, key);
      if (!finish) return;
      const status = updateControls();
      status.textContent = 'Saving version…';
      let message;
      try {
        await submit(version, clear);
        state.confirmedVersions.set(key, version);
        if (state.versionDrafts.get(key)?.trim() === version) state.versionDrafts.delete(key);
        message = version ? `Pinned ${label} to v${version}.` : `Unpinned ${label}.`;
        showToast({ type: 'success', title: message });
      } catch (err) {
        message = `Could not save ${label}. ${err?.message || String(err)}`;
        showToast({ type: 'error', title: message });
      } finally {
        finish();
        const current = updateControls();
        if (current) current.textContent = message;
        if (host.isConnected) setWorkspaceDraftStatus(host, state.versionDrafts.size > 0);
      }
    });
  });
}

// --- Skills ---

function renderSkills(wrap, state) {
  const skills = state.extensions.filter((e) => e.kind === 'skill');
  wrap.innerHTML = `
    <div class="lib-grid">
      ${skills.map((s) => `
        <div class="lib-card" data-skill="${escapeHtml(s.id || s.name)}">
          <div class="lib-card-head">
            <strong>${escapeHtml((s.name || '').replace(/^(skill-pack|skill):/, ''))}</strong>
            ${kindBadge(s.kind)}
          </div>
          <p class="lib-desc">${escapeHtml(s.description || 'No description.')}</p>
          <div class="lib-card-foot">
            <span class="settings-hint">v${escapeHtml(s.version || '?')}</span>
            <button class="btn-secondary btn-sm" data-preview type="button" aria-expanded="false">Preview</button>
            ${toggleSwitch(s)}
          </div>
          <div class="lib-skill-detail hidden" data-detail></div>
        </div>`).join('') || '<p class="settings-hint">No skills registered.</p><p><button class="btn-secondary btn-sm" type="button" data-lib-scan>Check for skills on this page</button></p>'}
    </div>
    <div class="lib-section">
      <h4><i class="fa-solid fa-file-import"></i> Imported drafts</h4>
      <div id="libDrafts" class="lib-grid"></div>
    </div>
    <div class="lib-section" id="libSkillsV2">
      <h4><i class="fa-solid fa-wand-magic-sparkles"></i> Skills — check for updates, saved sets, and suggestions</h4>
      <div id="libRecommend" class="lib-section"><p class="settings-hint">Loading recommendations…</p></div>
      <details class="advanced-section" data-lib-advanced>
        <summary>Advanced skill tools</summary>
        <div id="libPacksV2" class="lib-section"><p class="settings-hint">Loading packs…</p></div>
        <div id="libIndividualSkills" class="lib-section"><p class="settings-hint">Loading skills…</p></div>
        <div id="libDiscovery" class="lib-section"><p class="settings-hint">Loading discovered skills…</p></div>
        <div class="lib-section">
          <h5>Install dry-run preview</h5>
          <p class="settings-hint">Preview a local skill directory (server path) without writing anything.</p>
          <input class="provider-key-input" id="libDryRunSource" placeholder="Server path to a skill directory" aria-label="Dry-run source path">
          <button class="btn-secondary btn-sm" id="libDryRunBtn" type="button">Dry-run preview</button>
          <div id="libDryRunResult"></div>
        </div>
      </details>
    </div>`;
  wireToggles(wrap);
  renderDrafts(wrap);
  loadSkillsV2(wrap);
  // Guided empty state: the one link goes to the scan tools on this page.
  wrap.querySelector('[data-lib-scan]')?.addEventListener('click', () => {
    const advanced = wrap.querySelector('[data-lib-advanced]');
    if (advanced) advanced.open = true;
    wrap.querySelector('#libSkillsV2')?.scrollIntoView({ behavior: prefersReducedMotion() ? 'auto' : 'smooth', block: 'start' });
  });
  // Phase 7: SKILL.md preview + risk scan + version pin
  wrap.querySelectorAll('[data-preview]').forEach((btn) => {
    btn.addEventListener('click', () => previewSkill(wrap, btn));
  });
}

/** Phase 7: Show SKILL.md preview with risk scan and version pin. */
async function previewSkill(wrap, btn) {
  const card = btn.closest('.lib-card');
  const detail = card.querySelector('[data-detail]');
  const skillId = card.dataset.skill;
  if (!detail.classList.contains('hidden')) {
    detail.classList.add('hidden');
    btn.textContent = 'Preview';
    btn.setAttribute('aria-expanded', 'false');
    return;
  }
  btn.textContent = 'Hide';
  btn.setAttribute('aria-expanded', 'true');
  detail.classList.remove('hidden');
  if (detail.dataset.loaded || detail.getAttribute('aria-busy') === 'true') return;
  detail.setAttribute('aria-busy', 'true');
  detail.innerHTML = '<p class="settings-hint">Loading…</p>';
  try {
    const data = await (await apiFetch(`/skills/${encodeURIComponent(skillId)}`)).json();
    if (!detail.isConnected) return;
    const skillMd = data.skill_md || data.content || 'No SKILL.md available.';
    // Simple risk scan: look for dangerous patterns
    const risks = scanSkillRisks(skillMd);
    detail.innerHTML = `
      <div class="lib-preview">
        ${skillMetadata(data)}
        <h5>SKILL.md</h5>
        <pre class="lib-skill-md">${escapeHtml(skillMd.slice(0, 3000))}${skillMd.length > 3000 ? '\n…(truncated)' : ''}</pre>
        <h5>Risk scan (client-side, kept as-is)</h5>
        ${risks.length ? `
          <ul class="lib-risks">
            ${risks.map((r) => `<li class="lib-risk-${r.level}"><i class="fa-solid fa-triangle-exclamation"></i> ${escapeHtml(r.msg)}</li>`).join('')}
          </ul>` : '<p class="settings-hint">No risks detected.</p>'}
        <h5>Server-side scan</h5>
        <div data-server-scan><p class="settings-hint">Loading server scan…</p></div>
        <h5>Version pin</h5>
        <div class="lib-version-pin">
          <input class="provider-key-input" data-pin-version data-version-input placeholder="Pin version (e.g. 1.2.0)" aria-label="Skill pin version">
          <button class="btn-secondary btn-sm" data-pin-save data-version-action="save" type="button">Pin</button>
        </div>
        <p class="settings-hint" role="status" data-version-status></p>
      </div>`;
    detail.dataset.loaded = '';
    wireVersionEditor(detail, {
      key: `skill:${skillId}`, saved: data.pinned_version || '', label: skillId,
      submit: (version) => apiPost(`/skills/${encodeURIComponent(skillId)}/pin`, { version: version || null }),
    });
    const scanEl = detail.querySelector('[data-server-scan]');
    try {
      const scan = await (await apiPost(`/skills/${encodeURIComponent(skillId)}/scan`, {})).json();
      if (!scanEl.isConnected) return;
      scanEl.innerHTML = renderScan(scan);
    } catch (err) {
      if (scanEl.isConnected) scanEl.textContent = `Server scan unavailable. ${err?.message || String(err)}`;
    }
  } catch (err) {
    if (detail.isConnected) detail.innerHTML = `<p class="team-error">Preview failed: ${escapeHtml(err?.message || String(err))}</p>`;
  } finally {
    detail.setAttribute('aria-busy', 'false');
  }
}

/** Phase 7: Simple heuristic risk scan for SKILL.md content. */
function scanSkillRisks(content) {
  const risks = [];
  const lower = content.toLowerCase();
  if (/rm\s+-rf|del\s+\/[sq]|format\s+c:/i.test(content)) {
    risks.push({ level: 'high', msg: 'Contains potentially destructive file deletion commands' });
  }
  if (/curl.*\|\s*(bash|sh)|wget.*\|\s*(bash|sh)/i.test(content)) {
    risks.push({ level: 'high', msg: 'Downloads and executes remote scripts' });
  }
  if (/eval\(|exec\(|__import__|subprocess|os\.system/i.test(content)) {
    risks.push({ level: 'medium', msg: 'Contains code execution patterns' });
  }
  if (/api[_-]?key|password|token|secret/i.test(content) && /send|post|upload|transmit/i.test(content)) {
    risks.push({ level: 'medium', msg: 'May transmit credentials' });
  }
  if (/\.env|credentials|id_rsa|\.pem/i.test(content)) {
    risks.push({ level: 'low', msg: 'References sensitive files' });
  }
  return risks;
}

/** Guided empty states: the one link goes to Knowledge → Learn → Import
 * skill (cross-link only; knowledge files untouched). */
function openStudyImport() {
  import('../tabs/tabs.js').then((m) => m.showToolSection('knowledge', 'study')).catch(() => {});
}

function wireImportLinks(el) {
  el?.querySelectorAll('[data-lib-import]').forEach((btn) => {
    btn.addEventListener('click', openStudyImport);
  });
}

/** Batch 5: server-side scan findings, lockfile status, per-skill checks,
 * pack pins, stack-aware recommendations, and a dry-run install preview.
 * The client-side risk scan in previewSkill is kept as-is. */
function loadSkillsV2(wrap) {
  const recEl = wrap.querySelector('#libRecommend');
  const packsEl = wrap.querySelector('#libPacksV2');
  const skillsEl = wrap.querySelector('#libIndividualSkills');
  const discEl = wrap.querySelector('#libDiscovery');
  if (!recEl || !packsEl || !skillsEl) return;
  loadSkillRecommendations(recEl);
  loadPackPins(packsEl);
  loadIndividualSkills(skillsEl);
  if (discEl) loadSkillDiscovery(discEl);
  wireDryRunPreview(wrap);
}

/** SG-0099/SG-0109 (D-SK2-3, D-SK2-5): repository skill discovery.
 * Lists every SKILL.md found in the repo (loaded, available in a disabled
 * pack, or unparseable) with its provenance license, plus the external
 * cooking reference workspace record. Enabling a pack reloads this
 * section so the skill's status flips to Loaded. */
async function loadSkillDiscovery(discEl) {
  try {
    const data = await (await apiGet('/skills/discover')).json();
    if (!discEl.isConnected) return;
    const skills = data.skills || [];
    const totals = data.totals || {};
    const cooking = data.cooking || {};
    const statusLabel = (s) => {
      if (s.status === 'loaded') return 'Loaded';
      if (s.status === 'unparseable') return `Unparseable: ${s.reason || 'registry parser rejected the file'}`;
      return s.pack ? `Available in pack ${s.pack} — enable to load` : 'Available — not loaded';
    };
    discEl.innerHTML = `
      <h5>Discovered in this repository</h5>
      <p class="settings-hint">${escapeHtml(String(totals.total ?? skills.length))} skills found in this repository — ${escapeHtml(String(totals.loaded ?? 0))} loaded, ${escapeHtml(String(totals.discovered ?? 0))} available, ${escapeHtml(String(totals.unparseable ?? 0))} unparseable.</p>
      <div class="lib-grid">
        ${skills.map((s) => `
          <div class="lib-card" data-discovered-skill="${escapeHtml(s.id)}">
            <div class="lib-card-head"><strong>${escapeHtml(s.name || s.id)}</strong><span class="lib-kind">${escapeHtml(s.status || '')}</span></div>
            <p class="lib-desc">${escapeHtml(s.description || '')}</p>
            <p class="settings-hint">${escapeHtml(s.origin === 'pack' ? `Pack: ${s.pack || ''}` : s.origin === 'cooking' ? 'External cooking workspace' : 'Built-in')}</p>
            <p class="settings-hint">${escapeHtml(statusLabel(s))}</p>
            <p class="settings-hint">License: ${escapeHtml(s.license || 'UNKNOWN')}</p>
            <div class="lib-card-foot">
              ${s.status === 'discovered' && s.pack ? `<button class="btn-secondary btn-sm" type="button" data-discover-enable="${escapeHtml(s.pack)}">Enable pack ${escapeHtml(s.pack)}</button>` : ''}
            </div>
          </div>`).join('') || '<p class="settings-hint">No skills discovered.</p>'}
      </div>
      <p class="settings-hint">External cooking reference workspace ${escapeHtml(cooking.identified_as || 'D:/projects/cooking')}: ${cooking.present ? `${escapeHtml(String(cooking.scanned ?? 0))} skills scanned.` : 'not present in this checkout — 0 skills scanned.'}</p>`;
    for (const btn of discEl.querySelectorAll('[data-discover-enable]')) {
      btn.addEventListener('click', async () => {
        btn.disabled = true;
        try {
          await apiPost(`/skills/packs/${encodeURIComponent(btn.dataset.discoverEnable)}/enable`, {});
          await loadSkillDiscovery(discEl);
        } catch (err) {
          btn.disabled = false;
          btn.textContent = `Enable failed: ${err?.message || String(err)}`;
        }
      });
    }
  } catch (err) {
    if (discEl.isConnected) discEl.textContent = `Discovered skills unavailable. ${err?.message || String(err)}`;
  }
}

async function loadSkillRecommendations(recEl) {
  try {
    const rec = await (await apiPost('/skills/recommend', {})).json();
    if (!recEl.isConnected) return;
    recEl.innerHTML = `
      <h5>Stack-aware recommendations</h5>
      <p class="settings-hint">Detected stack: ${escapeHtml((rec.detected_stack || []).join(', ') || 'none')}</p>
      <ul class="lib-risks">
        ${(rec.recommended || []).map((r) => `<li>${escapeHtml(r.name)} — ${r.installed ? 'installed' : 'not installed'}</li>`).join('') || '<li class="settings-hint">No recommendations.</li><li><button class="btn-secondary btn-sm" type="button" data-lib-import>Import a skill in Knowledge → Learn</button></li>'}
      </ul>`;
    wireImportLinks(recEl);
  } catch (err) {
    if (recEl.isConnected) recEl.textContent = `Recommendations unavailable. ${err?.message || String(err)}`;
  }
}

async function loadPackPins(packsEl) {
  try {
    const packs = await (await apiGet('/skills/packs')).json();
    if (!packsEl.isConnected) return;
    packsEl.innerHTML = `
      <h5>Skill packs</h5>
      <div class="lib-grid">
        ${packs.map((p) => `
          <div class="lib-card" data-pack="${escapeHtml(p.name)}">
            <div class="lib-card-head"><strong>${escapeHtml(p.name)}</strong><span class="lib-kind">pack</span></div>
            <p class="lib-desc">${escapeHtml(p.description || '')}</p>
            <p class="settings-hint">Available v${escapeHtml(p.available_version || p.version || '?')} · Pinned <span data-saved-version></span> · ${escapeHtml((p.skills || []).join(', '))}</p>
            <div class="lib-version-pin">
              <input class="provider-key-input" data-pack-pin data-version-input placeholder="Pin version" aria-label="Pack pin version">
              <button class="btn-secondary btn-sm" data-pack-pin-save data-version-action="save" type="button">Pin</button>
              <button class="btn-secondary btn-sm" data-pack-unpin data-version-action="clear" type="button">Unpin</button>
            </div>
            <p class="settings-hint" role="status" data-version-status></p>
          </div>`).join('') || '<p class="settings-hint">No packs.</p><p><button class="btn-secondary btn-sm" type="button" data-lib-import>Import a skill in Knowledge → Learn</button></p>'}
      </div>`;
    wireImportLinks(packsEl);
    const packByName = new Map(packs.map((pack) => [pack.name, pack]));
    for (const card of packsEl.querySelectorAll('[data-pack]')) {
      const pack = packByName.get(card.dataset.pack);
      const path = `/skills/packs/${encodeURIComponent(pack.name)}/pin`;
      wireVersionEditor(card, {
        key: `pack:${pack.name}`, label: pack.name, saved: pack.pinned_version || '', allowEmpty: false,
        submit: (version, clear) => clear ? apiDelete(path) : apiPost(path, { version }),
      });
    }
  } catch (err) {
    if (packsEl.isConnected) packsEl.textContent = `Packs unavailable. ${err?.message || String(err)}`;
  }
}

async function loadIndividualSkills(skillsEl) {
  const locks = apiGet('/skills/lock').then((response) => response.json())
    .then((lock) => new Map((lock.skills || []).map((item) => [item.name, item.status])))
    .catch(() => null);
  try {
    const skills = await (await apiGet('/skills')).json();
    if (!skillsEl.isConnected) return;
    skillsEl.innerHTML = `
      <h5>Individual skills</h5>
      <label>Search individual skills <input type="search" class="provider-key-input" data-search-skills></label>
      <p class="settings-hint" role="status"></p>
      <div class="lib-grid">
        ${skills.map((s) => `
          <div class="lib-card" data-ind-skill="${escapeHtml(s.id)}" data-lock-name="${escapeHtml(s.name)}"
            data-skill-search="${escapeHtml([s.name, s.desc, ...(s.tags || [])].filter(Boolean).join(' ').toLowerCase())}">
            <div class="lib-card-head"><strong>${escapeHtml(s.name)}</strong>${kindBadge(s.cat)}</div>
            <p class="lib-desc">${escapeHtml(s.desc || '')}</p>
            <p class="settings-hint" data-lock-status>Loading lock status…</p>
            <div class="lib-card-foot">
              <button class="btn-secondary btn-sm" data-skill-metadata type="button">Skill details</button>
              <button class="btn-secondary btn-sm" data-skill-scan type="button">Server scan</button>
              <button class="btn-secondary btn-sm" data-skill-checks type="button">Run checks</button>
            </div>
            <div class="lib-skill-detail hidden" data-ind-detail></div>
          </div>`).join('') || '<p class="settings-hint">No individual skills.</p><p><button class="btn-secondary btn-sm" type="button" data-lib-import>Import a skill in Knowledge → Learn</button></p>'}
      </div>`;
    const search = skillsEl.querySelector('[data-search-skills]');
    if (!search) return;
    search.addEventListener('input', () => {
      const term = search.value.trim().toLowerCase();
      const cards = [...skillsEl.querySelectorAll('[data-ind-skill]')];
      for (const card of cards) card.hidden = !card.dataset.skillSearch.includes(term);
      const count = cards.filter((card) => !card.hidden).length;
      skillsEl.querySelector('[role="status"]').textContent = term ? `${count} matching skills` : '';
    });
    wireImportLinks(skillsEl);
    const cards = [...skillsEl.querySelectorAll('[data-ind-skill]')];
    cards.forEach(wireIndividualSkillActions);
    const lockMap = await locks;
    if (!skillsEl.isConnected) return;
    for (const card of cards) {
      const value = lockMap?.get(card.dataset.indSkill) || lockMap?.get(card.dataset.lockName) || 'unlocked';
      card.querySelector('[data-lock-status]').textContent = lockMap ? `Lock status ${value}` : 'Lock status unavailable.';
    }
  } catch (err) {
    if (skillsEl.isConnected) skillsEl.textContent = `Skills unavailable. ${err?.message || String(err)}`;
  }
}

function wireIndividualSkillActions(card) {
  const detail = card.querySelector('[data-ind-detail]');
  const path = `/skills/${encodeURIComponent(card.dataset.indSkill)}`;
  let revision = 0;
  function wire(selector, loading, error, request, render) {
    const button = card.querySelector(selector);
    button.addEventListener('click', async () => {
      if (button.disabled) return;
      const selected = ++revision;
      const isCurrent = () => detail.isConnected && selected === revision;
      button.disabled = true;
      detail.classList.remove('hidden');
      detail.setAttribute('aria-busy', 'true');
      detail.textContent = loading;
      try {
        const data = await (await request()).json();
        if (isCurrent()) detail.innerHTML = render(data);
      } catch (err) {
        if (isCurrent()) detail.textContent = `${error}. ${err?.message || String(err)}`;
      } finally {
        button.disabled = false;
        if (isCurrent()) detail.setAttribute('aria-busy', 'false');
      }
    });
  }
  wire('[data-skill-metadata]', 'Loading skill details…', 'Skill details unavailable', () => apiGet(path), skillMetadata);
  wire('[data-skill-scan]', 'Scanning…', 'Scan failed', () => apiPost(`${path}/scan`, {}), renderScan);
  wire('[data-skill-checks]', 'Checking…', 'Checks failed', () => apiGet(`${path}/checks`), (data) => `
    <p class="settings-hint">Passed ${Number(data.passed)} · Failed ${Number(data.failed)} · Skipped ${Number(data.skipped)}</p>
    <ul class="lib-risks">${data.checks.map((check) => `<li>${escapeHtml(check.check)} · ${escapeHtml(check.status)}
      ${check.detail ? ` — ${escapeHtml(check.detail)}` : ''}</li>`).join('')}</ul>`);
}

function renderScan(scan) {
  return scan.findings.length
    ? `<ul class="lib-risks">${scan.findings.map((finding) => `<li class="lib-risk-${escapeHtml(finding.severity)}">
      ${escapeHtml(finding.severity)} · ${escapeHtml(finding.file)} · ${escapeHtml(finding.message)}</li>`).join('')}</ul>`
    : '<p class="settings-hint">Server scan found no issues.</p>';
}

function wireDryRunPreview(wrap) {
  wrap.querySelector('#libDryRunBtn')?.addEventListener('click', async () => {
    const source = wrap.querySelector('#libDryRunSource').value.trim();
    const out = wrap.querySelector('#libDryRunResult');
    if (!source) return;
    out.innerHTML = '<p class="settings-hint">Previewing…</p>';
    try {
      const data = await (await apiPost('/skills/install/dry-run', { source })).json();
      out.innerHTML = `<p class="settings-hint">Would install ${escapeHtml(data.name)} (${data.file_count} files) to ${escapeHtml(data.destination)} — nothing written.</p>
        <ul class="lib-risks">${data.files.map((f) => `<li>${escapeHtml(f.path)} — ${escapeHtml(String(f.sha256).slice(0, 12))}… (${f.size} bytes)</li>`).join('')}</ul>`;
    } catch (err) {
      out.innerHTML = `<p class="team-error">Dry-run failed: ${escapeHtml(err?.message || String(err))}</p>`;
    }
  });
}

async function renderDrafts(wrap) {
  const el = wrap.querySelector('#libDrafts');
  if (!el) return;
  let drafts = [];
  try {
    const { getSkillDrafts } = await import('../learn/learn.js');
    drafts = getSkillDrafts();
  } catch { /* learn module unavailable */ }
  el.innerHTML = drafts.map((d) => `
    <div class="lib-card lib-draft">
      <div class="lib-card-head"><strong>${escapeHtml(d.name)}</strong><span class="lib-kind">draft</span></div>
      <p class="lib-desc">${escapeHtml((d.content || '').slice(0, 120))}…</p>
      <div class="lib-card-foot">
        <span class="settings-hint">${escapeHtml((d.savedAt || '').slice(0, 10))}</span>
        <button class="btn-secondary btn-sm" data-del-draft="${escapeHtml(d.name)}">Delete</button>
      </div>
    </div>`).join('') || '<p class="settings-hint">No drafts. Use Learn → Import skill.</p>';
  el.querySelectorAll('[data-del-draft]').forEach((b) => {
    b.addEventListener('click', () => {
      try {
        const key = 'sangam:skill-drafts';
        const rest = JSON.parse(localStorage.getItem(key) || '[]').filter((d) => d.name !== b.dataset.delDraft);
        localStorage.setItem(key, JSON.stringify(rest));
      } catch {}
      renderDrafts(wrap);
    });
  });
}

// --- MCP Servers ---

function renderMcp(wrap, state) {
  const servers = state.extensions.filter((e) => e.kind === 'mcp_server');
  wrap.innerHTML = `
    <p class="settings-hint">MCP servers expose tools to agents automatically once connected.</p>
    <div class="lib-list">
      ${servers.map((s) => `
        <div class="lib-row">
          <i class="fa-solid fa-plug lib-row-icon"></i>
          <div class="lib-row-main">
            <strong>${escapeHtml(s.name)}</strong>
            <span class="settings-hint">${escapeHtml(s.description || '')}</span>
          </div>
          <span class="lib-status ${s.enabled ? 'on' : 'off'}">${s.enabled ? 'Connected' : 'Off'}</span>
          <button class="btn-secondary btn-sm" data-mcp="${escapeHtml(s.name)}" data-on="${s.enabled ? '0' : '1'}">
            ${s.enabled ? 'Disconnect' : 'Connect'}
          </button>
        </div>`).join('') || '<p class="settings-hint">No MCP servers configured.</p>'}
    </div>`;
  wrap.querySelectorAll('[data-mcp]').forEach((b) => {
    b.addEventListener('click', () => changeExtension(wrap.closest('[data-library-state]'), b.dataset.mcp, b.dataset.on === '1'));
  });
  syncExtensionControls();
}

// --- Extensions ---

const KIND_OPTIONS = ['all', 'tool', 'skill', 'provider', 'capability', 'mcp_server'];

// REF-4 (D-REF-14): capability extensions whose on/off state is enforced
// by feature_flags and toggled in Settings → Features — the only place a
// capability toggle has an effect. The remaining capabilities
// (memory, response_quality) have no flag-backed toggle: their code runs
// unconditionally (memory extraction, response post-processing), so they
// are always on and not toggleable anywhere.
const FEATURE_MANAGED_CAPABILITIES = new Set(['voice', 'image_gen', 'multi_agent', 'learning', 'analytics']);

/**
 * Read-only status for a capability row: the *enforced* state, never the
 * extension registry's enabled flag (nothing enforces that flag, so a
 * toggle here used to flip a value with no observable effect — M-P06).
 * Flag-backed capabilities show On/Off from /features plus a link to the
 * one place that manages them; the rest are always on.
 */
function capabilityControl(ext, state) {
  const flag = ext.name.replace(/^capability:/, '');
  if (FEATURE_MANAGED_CAPABILITIES.has(flag)) {
    const on = Boolean(state.features?.[flag]);
    return `<span class="lib-status ${on ? 'on' : 'off'}" data-capability-flag="${escapeHtml(flag)}">${on ? 'On' : 'Off'}</span>
      <button type="button" class="btn-secondary btn-sm" data-lib-features-link>Managed in Settings → Features</button>`;
  }
  return `<span class="lib-status on">Always on</span>
    <span class="settings-hint">Not toggleable</span>`;
}

/** Re-read the enforced flag state into the visible capability statuses. */
function refreshCapabilityStatuses(wrap, state) {
  getFeatures().then((features) => {
    if (!wrap.isConnected) return;
    state.features = features;
    wrap.querySelectorAll('[data-capability-flag]').forEach((el) => {
      const on = Boolean(features[el.dataset.capabilityFlag]);
      el.textContent = on ? 'On' : 'Off';
      el.classList.toggle('on', on);
      el.classList.toggle('off', !on);
    });
  });
}

function renderExtensions(wrap, state) {
  const { extensions, kindFilter } = state;
  const kinds = [...new Set(extensions.map((e) => e.kind).filter(Boolean))];
  const shown = extensions.filter((e) => kindFilter === 'all' || e.kind === kindFilter);
  wrap.innerHTML = `
    <div class="lib-toolbar">
      <label class="settings-hint">Kind:</label>
      <select id="libKindFilter" class="provider-key-input" aria-label="Filter by kind">
        ${KIND_OPTIONS.filter((k) => k === 'all' || kinds.includes(k)).map((k) =>
          `<option value="${k}"${k === kindFilter ? ' selected' : ''}>${k}</option>`).join('')}
      </select>
      <span class="settings-hint">${shown.length} of ${extensions.length}</span>
    </div>
    <div class="lib-list">
      ${shown.map((e) => `
        <div class="lib-row">
          <div class="lib-row-main">
            <strong>${escapeHtml(e.name)}</strong> ${kindBadge(e.kind)}
            <span class="settings-hint">${escapeHtml(e.description || '')}</span>
          </div>
          <span class="settings-hint">v${escapeHtml(e.version || '?')}</span>
          ${e.kind === 'capability' ? capabilityControl(e, state) : toggleSwitch(e)}
        </div>`).join('') || '<p class="settings-hint">No extensions.</p>'}
    </div>`;
  wrap.querySelector('#libKindFilter')?.addEventListener('change', (ev) => {
    state.kindFilter = ev.target.value;
    renderExtensions(wrap, state);
  });
  wrap.querySelectorAll('[data-lib-features-link]').forEach((b) => {
    b.addEventListener('click', () => {
      import('../tabs/tabs.js').then((m) => m.showToolSection('settings', 'features')).catch(() => {});
    });
  });
  wireToggles(wrap);
  refreshCapabilityStatuses(wrap, state);
}

// --- Templates ---

const ARTIFACT_TEMPLATES = [
  { name: 'Python script', icon: 'fa-brands fa-python', body: '#!/usr/bin/env python3\n"""{{description}}"""\n\ndef main():\n    pass\n\nif __name__ == "__main__":\n    main()\n' },
  { name: 'Bash script', icon: 'fa-solid fa-terminal', body: '#!/usr/bin/env bash\nset -euo pipefail\n# {{description}}\n' },
  { name: 'Markdown doc', icon: 'fa-brands fa-markdown', body: '# {{title}}\n\n## Overview\n\n## Details\n' },
  { name: 'HTML prototype', icon: 'fa-brands fa-html5', body: '<!DOCTYPE html>\n<html>\n<head><meta charset="utf-8"><title>{{title}}</title></head>\n<body>\n\n</body>\n</html>\n' },
];

const PROMPT_TEMPLATES = [
  { name: 'Code review', body: 'Review the following code for bugs, style, and performance. Be specific:\n\n```\n{{code}}\n```' },
  { name: 'Explain simply', body: 'Explain the following like I\'m a beginner, with a concrete example:\n\n{{topic}}' },
  { name: 'Test plan', body: 'Write a test plan for:\n\n{{feature}}\n\nCover happy path, edge cases, and failure modes.' },
  { name: 'Commit message', body: 'Write a conventional commit message for these changes:\n\n{{diff}}' },
];

function skillMetadata(skill) {
  const values = [
    ['Version', skill.version],
    ['Source', skill.src],
    ['Compatibility', skill.compatibility || 'Undeclared'],
    ['Model invocation', skill.model_invocation === false ? 'Disabled' : 'Follows the skill and application policy'],
    ['Declared tools', (skill.allowed_tools || []).join(', ') || 'None declared'],
    ['Dependencies', (skill.deps || []).join(', ') || 'None declared'],
    ['Inputs', (skill.params || []).map((param) => `${param.n} (${param.t}${param.r ? ', required' : ''})`).join(', ') || 'None declared'],
  ];
  return '<dl>' + values.filter(([, value]) => value).map(([label, value]) =>
    `<dt>${label}</dt><dd>${escapeHtml(String(value))}</dd>`).join('') + '</dl>';
}

// --- Personal prompt library (SG-0722) ---
//
// The caller's own saved prompts: search, category filter, save, edit,
// delete, and "Use in chat" (prefills a new chat and bumps use_count).
// The static PROMPT_TEMPLATES above stay as starter templates.

async function loadMyPrompts(container) {
  if (!container) return;
  const state = { q: '', category: '', editing: null };
  container.innerHTML = `
    <div class="lib-prompt-controls">
      <input type="search" class="provider-key-input" data-prompt-search placeholder="Search my prompts…" aria-label="Search my prompts">
      <select class="provider-key-input" data-prompt-category aria-label="Filter by category">
        <option value="">All categories</option>
      </select>
      <button type="button" class="btn-secondary btn-sm" data-prompt-new>New prompt</button>
    </div>
    <form class="hub-form" data-prompt-form hidden>
      <h4 data-prompt-form-title>New prompt</h4>
      <label>Title<input type="text" name="title" required maxlength="200" class="provider-key-input"></label>
      <label>Category<input type="text" name="category" maxlength="64" class="provider-key-input" placeholder="general"></label>
      <label>Tags (comma-separated)<input type="text" name="tags" class="provider-key-input" placeholder="review, code"></label>
      <label>Prompt<textarea name="body" rows="4" required class="provider-key-input"></textarea></label>
      <div class="hub-form-actions">
        <button type="submit" class="btn-primary btn-sm">Save prompt</button>
        <button type="button" class="btn-secondary btn-sm" data-prompt-cancel>Cancel</button>
      </div>
    </form>
    <div class="lib-grid" data-prompt-list><p class="settings-hint">Loading…</p></div>`;

  const search = container.querySelector('[data-prompt-search]');
  const categorySel = container.querySelector('[data-prompt-category]');
  const list = container.querySelector('[data-prompt-list]');
  const form = container.querySelector('[data-prompt-form]');

  async function refresh() {
    try {
      const params = new URLSearchParams();
      if (state.q) params.set('q', state.q);
      if (state.category) params.set('category', state.category);
      const query = params.toString();
      const { prompts } = await (await apiGet(`/prompts${query ? `?${query}` : ''}`)).json();
      const categories = [...new Set(prompts.map((p) => p.category || 'general'))].sort();
      const current = state.category;
      categorySel.replaceChildren(
        new Option('All categories', ''),
        ...categories.map((c) => new Option(c, c)),
      );
      categorySel.value = current;
      if (!prompts.length) {
        list.innerHTML = '<p class="settings-hint">No saved prompts yet — save one from Chat or create one here.</p>';
        return;
      }
      list.innerHTML = prompts.map((p) => `
        <div class="lib-card" data-id="${escapeHtml(p.id)}">
          <div class="lib-card-head">
            <strong>${escapeHtml(p.title)}</strong>
            <span class="lib-kind">${escapeHtml(p.category || 'general')}</span>
          </div>
          <pre class="lib-template-body">${escapeHtml(p.body.slice(0, 160))}${p.body.length > 160 ? '…' : ''}</pre>
          <div class="lib-card-meta settings-hint">Used ${Number(p.use_count || 0)}×${(p.tags || []).length ? ` · ${escapeHtml(p.tags.join(', '))}` : ''}</div>
          <div class="lib-card-foot">
            <button class="btn-secondary btn-sm" data-prompt-use><i class="fa-regular fa-comment"></i> Use in chat</button>
            <button class="btn-secondary btn-sm" data-prompt-copy><i class="fa-regular fa-copy"></i> Copy</button>
            <button class="btn-secondary btn-sm" data-prompt-edit>Edit</button>
            <button class="btn-secondary btn-sm hub-danger" data-prompt-del aria-label="Delete prompt"><i class="fa-solid fa-trash"></i></button>
          </div>
        </div>`).join('');
      list.querySelectorAll('.lib-card').forEach((card) => {
        const prompt = prompts.find((x) => x.id === card.dataset.id);
        if (!prompt) return;
        card.querySelector('[data-prompt-use]')?.addEventListener('click', async () => {
          try {
            await apiPost(`/prompts/${encodeURIComponent(prompt.id)}/use`, {});
            const tabs = await import('../tabs/tabs.js');
            tabs.switchTab('main');
            const chat = await import('../chat/chat.js');
            await chat.startNewChatWithText(prompt.body);
          } catch {
            showToast({ type: 'error', title: 'Could not open chat' });
          }
        });
        card.querySelector('[data-prompt-copy]')?.addEventListener('click', async () => {
          try {
            await navigator.clipboard.writeText(prompt.body);
            showToast({ type: 'success', title: `Copied: ${prompt.title}` });
          } catch {
            showToast({ type: 'error', title: 'Copy failed' });
          }
        });
        card.querySelector('[data-prompt-edit]')?.addEventListener('click', () => {
          state.editing = prompt;
          form.hidden = false;
          form.querySelector('[data-prompt-form-title]').textContent = 'Edit prompt';
          form.elements.title.value = prompt.title;
          form.elements.category.value = prompt.category || '';
          form.elements.tags.value = (prompt.tags || []).join(', ');
          form.elements.body.value = prompt.body;
          form.elements.title.focus();
        });
        card.querySelector('[data-prompt-del]')?.addEventListener('click', async () => {
          const approvedDelete = await showConfirmDialog({
            title: `Delete prompt "${prompt.title}"?`,
            message: 'This prompt will be permanently removed.',
            confirmLabel: 'Delete',
          });
          if (!approvedDelete) return;
          try {
            await apiDelete(`/prompts/${encodeURIComponent(prompt.id)}`);
            showToast({ type: 'success', title: 'Prompt deleted' });
            await refresh();
          } catch (err) {
            showToast({ type: 'error', title: 'Delete failed', message: err?.message });
          }
        });
      });
    } catch (err) {
      list.innerHTML = `<p class="settings-hint">Could not load prompts: ${escapeHtml(err?.message || err)}</p>`;
    }
  }

  search.addEventListener('input', () => {
    state.q = search.value.trim();
    void refresh();
  });
  categorySel.addEventListener('change', () => {
    state.category = categorySel.value;
    void refresh();
  });
  container.querySelector('[data-prompt-new]')?.addEventListener('click', () => {
    state.editing = null;
    form.hidden = false;
    form.querySelector('[data-prompt-form-title]').textContent = 'New prompt';
    form.reset();
    form.elements.title.focus();
  });
  container.querySelector('[data-prompt-cancel]')?.addEventListener('click', () => {
    form.hidden = true;
    form.reset();
    state.editing = null;
  });
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const fd = new FormData(form);
    const payload = {
      title: (fd.get('title') || '').trim(),
      body: fd.get('body') || '',
      category: (fd.get('category') || '').trim() || 'general',
      tags: String(fd.get('tags') || '').split(',').map((t) => t.trim()).filter(Boolean),
    };
    if (!payload.title || !payload.body.trim()) {
      showToast({ type: 'error', title: 'Title and prompt text are required' });
      return;
    }
    try {
      if (state.editing) {
        await apiPut(`/prompts/${encodeURIComponent(state.editing.id)}`, payload);
        showToast({ type: 'success', title: 'Prompt updated' });
      } else {
        await apiPost('/prompts', payload);
        showToast({ type: 'success', title: 'Prompt saved' });
      }
      form.hidden = true;
      form.reset();
      state.editing = null;
      await refresh();
    } catch (err) {
      showToast({ type: 'error', title: 'Save failed', message: err?.message });
    }
  });
  await refresh();
}

function renderTemplates(wrap) {
  // UI-simplify: "Use in chat" reuses chat.js startNewChatWithText
  // (new chat, composer prefilled, not sent); Copy stays as well.
  const card = (t) => `
    <div class="lib-card">
      <div class="lib-card-head">
        <strong>${escapeHtml(t.name)}</strong>
        ${t.icon ? `<i class="fa-solid ${t.icon}"></i>` : ''}
      </div>
      <pre class="lib-template-body">${escapeHtml(t.body.slice(0, 160))}${t.body.length > 160 ? '…' : ''}</pre>
      <div class="lib-card-foot">
        <button class="btn-secondary btn-sm" data-copy-tpl="${escapeHtml(t.name)}">
          <i class="fa-regular fa-copy"></i> Copy
        </button>
        <button class="btn-secondary btn-sm" data-use-tpl="${escapeHtml(t.name)}">
          <i class="fa-regular fa-comment"></i> Use in chat
        </button>
      </div>
    </div>`;
  wrap.innerHTML = `
    <div class="lib-section" id="libMyPrompts"><h4>My prompts</h4><div class="loading">Loading…</div></div>
    <div class="lib-section"><h4>Document templates</h4>
      <div class="lib-grid">${ARTIFACT_TEMPLATES.map(card).join('')}</div></div>
    <div class="lib-section"><h4>Prompt templates</h4>
      <div class="lib-grid">${PROMPT_TEMPLATES.map(card).join('')}</div></div>`;
  loadMyPrompts(wrap.querySelector('#libMyPrompts'));
  const all = [...ARTIFACT_TEMPLATES, ...PROMPT_TEMPLATES];
  wrap.querySelectorAll('[data-use-tpl]').forEach((b) => {
    b.addEventListener('click', async () => {
      const t = all.find((x) => x.name === b.dataset.useTpl);
      if (!t) return;
      try {
        const tabs = await import('../tabs/tabs.js');
        tabs.switchTab('main');
        const chat = await import('../chat/chat.js');
        await chat.startNewChatWithText(t.body);
      } catch {
        showToast({ type: 'error', title: 'Could not open chat' });
      }
    });
  });
  wrap.querySelectorAll('[data-copy-tpl]').forEach((b) => {
    b.addEventListener('click', async () => {
      const t = all.find((x) => x.name === b.dataset.copyTpl);
      if (!t) return;
      try {
        await navigator.clipboard.writeText(t.body);
        showToast({ type: 'success', title: `Copied: ${t.name}` });
      } catch {
        showToast({ type: 'error', title: 'Copy failed' });
      }
    });
  });
}
