/**
 * Library view — Skills, MCP Servers, Extensions, Templates, Reference (Sangam-native, Phase 4).
 *
 * Data comes from GET /api/extensions (kinds: skill, mcp_server, tool,
 * provider, capability). Enable/disable via POST /api/extensions/{name}/enable|disable.
 * There is currently no backend install/delete endpoint, so those actions are
 * honestly unavailable (not fake buttons).
 * REF-4 (D-REF-14): capability rows are read-only status, not toggles —
 * their on/off state is enforced by feature_flags only, so the registry
 * toggle in this list could never change anything. Flag-backed
 * capabilities link to Settings → Features; the others are always on.
 * D-TAB-4: Reference is the catalogue that used to live in Knowledge —
 * reference entries for MCP servers and AI app patterns (GET
 * /api/knowledge/catalogue). It is reference documentation, not the
 * user's own material, so Library is its home now.
 */
import { apiFetch, apiGet, apiPost, apiPut, apiDelete } from '../../shared/http.js';
import { addPasswordShowHide } from '../../shared/password_toggle.js';
import { showToast } from '../../shared/toast.js';
import { getFeatures } from '../../shared/features.js';
import { copyTextToClipboard, escapeHtml, prefersReducedMotion, setWorkspaceDraftStatus, syncRovingTabStops, plural } from '../../shared/utils.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { wireSectionTabs } from '../../shared/section_tabs.js';
import { fillPromptVariables, renderPromptVariables } from '../../shared/prompt_variables.js';
import { rememberedCount, rememberCount, skeletonCards } from '../../shared/surface.js';
import { searchNoResults } from '../../shared/search.js';
import { popOverlayHistory, pushOverlayHistory } from '../../shared/focus_trap.js';

// P25-UI18: validation marks and focuses the blamed field (the
// toast/status words stay); typing or picking clears it.
function markInvalid(field) {
  if (!field) return;
  field.setAttribute('aria-invalid', 'true');
  const clear = () => field.removeAttribute('aria-invalid');
  field.addEventListener('input', clear, { once: true });
  field.addEventListener('change', clear, { once: true });
  field.focus();
}


const TABS = [
  { id: 'skills', label: 'Skills', icon: 'fa-wand-magic-sparkles' },
  { id: 'mcp', label: 'Tool servers', icon: 'fa-plug' },
  { id: 'extensions', label: 'Extensions', icon: 'fa-puzzle-piece' },
  { id: 'templates', label: 'Prompts', icon: 'fa-file-lines' },
  // D-TAB-4: moved here from Knowledge — reference entries for MCP
  // servers and AI app patterns, with risk notes and the Sangam feature
  // that already covers each pattern. Reference only; nothing installs.
  { id: 'reference', label: 'Reference', icon: 'fa-book-open' },
];

// DOM-owned state stays collectible when a workspace closes. Only mutation
// coordination is shared; selection, filters and previews remain local.
const libraryStates = new WeakMap();
const pendingChanges = new Map();
const confirmedChanges = new Map();
let changeRevision = 0;

function createLibraryState(activeTab) {
  return {
    activeTab, extensions: [], kindFilter: 'all', extQuery: '', features: {},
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
    showToast({ type: 'error', title: 'Could not turn it on or off', message: err?.message || String(err) });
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
            <i class="fa-solid ${t.icon}" aria-hidden="true"></i> ${t.label}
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
 *  Used by tabs/features.js so Skills / MCP / Extensions / Prompts /
 *  Reference are independently openable tabs — same renderers, no duplicate logic. */
export async function renderLibrarySection(bodyEl, tabId) {
  if (!bodyEl) return;
  const allowed = new Set(TABS.map((t) => t.id));
  const section = allowed.has(tabId) ? tabId : 'skills';
  const state = createLibraryState(section);
  // D-POL-4 (R-13): a standalone Library section shows the same tablist
  // renderLibrary shows, so the other four sections are one click away
  // instead of needing a palette round-trip. Same wireSectionTabs wiring
  // (automatic activation — Library panels render synchronously).
  bodyEl.innerHTML = `
    <div class="library">
      <div class="library-tabs" role="tablist" aria-label="Library sections">
        ${TABS.map((t) => `
          <button class="library-tab${t.id === state.activeTab ? ' active' : ''}" role="tab"
            data-libtab="${t.id}" aria-selected="${t.id === state.activeTab}">
            <i class="fa-solid ${t.icon}" aria-hidden="true"></i> ${t.label}
          </button>`).join('')}
      </div>
      <div data-library-panels><div class="library-body" id="libraryBody"></div></div>
    </div>`;
  const panelHost = bodyEl.querySelector('[data-library-panels]');
  const content = bodyEl.querySelector('#libraryBody');
  const tabs = wireSectionTabs(bodyEl.querySelector('[role="tablist"]'), panelHost, 'libtab', (next) => {
    tabs.select(next);
    if (state.activeTab === next) return;
    state.activeTab = next;
    tabs.panel(next).append(content);
    renderTab(bodyEl, state);
  }, { activation: 'automatic' });
  tabs.panel(state.activeTab).append(content);
  await loadExtensions(bodyEl, state);
}

function renderTab(bodyEl, state) {
  const host = bodyEl.querySelector('#libraryBody');
  if (!host || libraryStates.get(host) !== state) return;
  // D-TAB-4: Prompts and Reference need no extensions data — they render
  // from static content / their own endpoint, like templates always did.
  const needsExtensions = !['templates', 'reference'].includes(state.activeTab);
  host.setAttribute('aria-busy', String(needsExtensions && Boolean(state.loading)));
  // Async actions retain their own section target after the user navigates.
  const wrap = document.createElement('div');
  host.replaceChildren(wrap);
  if (needsExtensions && state.loading) {
    wrap.innerHTML = '<p class="settings-hint" role="status">Loading the library…</p>';
  } else if (needsExtensions && state.loadError) {
    const error = document.createElement('p');
    error.className = 'settings-hint';
    error.setAttribute('role', 'alert');
    // FIX2-SCREENS: name the section the person opened — Skills and
    // Tool servers share this load, and "extensions" on those tabs
    // read as the wrong screen failing. Plain words first; the
    // server detail stays one line deeper in the title.
    const sectionLabel = TABS.find((t) => t.id === state.activeTab)?.label || 'Library';
    error.textContent = `Could not load ${sectionLabel} just now. Your saved work is safe — try again.`;
    error.title = state.loadError;
    const retry = document.createElement('button');
    retry.type = 'button';
    retry.className = 'btn-secondary btn-sm';
    retry.textContent = 'Try again';
    retry.addEventListener('click', () => loadExtensions(bodyEl, state));
    wrap.append(error, retry);
  } else if (state.activeTab === 'skills') renderSkills(wrap, state);
  else if (state.activeTab === 'mcp') renderMcp(wrap, state);
  else if (state.activeTab === 'extensions') renderExtensions(wrap, state);
  else if (state.activeTab === 'reference') renderReference(wrap, state);
  else renderTemplates(wrap);
  syncSwitchTabStops(wrap);
}

// P13-UI6: a long switch list is ONE Tab stop, not one per row
// (Extensions alone had 123). Arrow keys move between switches,
// Home/End jump; Space still toggles the focused switch, and every
// switch stays clickable. Same pattern as the chat history (P12-UI5).
function syncSwitchTabStops(el, preferred) {
  // Skills switches arrive asynchronously after renderTab; wireToggles
  // re-syncs from wherever it was called, rooted at the library body.
  const wrap = el.closest?.('#libraryBody') || el;
  const switches = [...wrap.querySelectorAll('.switch input[type="checkbox"]')]
    .filter((input) => !input.disabled);
  if (!switches.length) return;
  const active = preferred && switches.includes(preferred) ? preferred : switches[0];
  switches.forEach((input) => { input.tabIndex = input === active ? 0 : -1; });
  if (!wrap.dataset.switchKeys) {
    wrap.dataset.switchKeys = '1';
    wrap.addEventListener('keydown', (e) => {
      const current = e.target.closest?.('.switch input[type="checkbox"]');
      if (!current) return;
      const list = [...wrap.querySelectorAll('.switch input[type="checkbox"]')]
        .filter((input) => !input.disabled);
      const index = list.indexOf(current);
      const target = e.key === 'ArrowDown' ? list[index + 1]
        : e.key === 'ArrowUp' ? list[index - 1]
        : e.key === 'Home' ? list[0]
        : e.key === 'End' ? list.at(-1)
        : null;
      if (!target) return;
      e.preventDefault();
      syncSwitchTabStops(wrap, target);
      target.focus();
    });
    // Clicking a switch makes it the Tab stop, so Tab returns here.
    wrap.addEventListener('focusin', (e) => {
      const current = e.target.closest?.('.switch input[type="checkbox"]');
      if (current) syncSwitchTabStops(wrap, current);
    });
  }
}

/**
 * P10-UI: plain name first. Registry names read like
 * "tool:calendar_list_events" — a beginner should see "Calendar list
 * events"; the exact name stays on the card, one line deeper, and
 * search still matches it.
 */
function plainExtensionName(name) {
  const bare = String(name || '')
    .replace(/^(?:[a-z][a-z_-]*|skill[-_ ]pack|tool[-_ ]pack)\s*:\s*/i, '')
    .replace(/[_-]+/g, ' ').trim();
  return bare ? bare[0].toUpperCase() + bare.slice(1) : String(name || '');
}

/* FIX31-D: plain kind words — the badge and filter showed the raw
 * registry kind (mcp_server) while Reference already said
 * "Tool server". Stored values unchanged. */
const KIND_LABELS = {
  tool: 'Tool', skill: 'Skill', provider: 'Provider',
  capability: 'Capability', mcp_server: 'Tool server',
};
function kindLabel(kind) {
  return KIND_LABELS[kind] || plainExtensionName(kind || 'unknown');
}

function kindBadge(kind) {
  return `<span class="lib-kind">${escapeHtml(kindLabel(kind))}</span>`;
}

function toggleSwitch(ext) {
  return `<label class="switch" title="${ext.enabled ? 'Disable' : 'Enable'}">
    <input type="checkbox" data-toggle-ext="${escapeHtml(ext.name)}" aria-label="${escapeHtml(plainExtensionName(ext.name))} on"${ext.enabled ? ' checked' : ''}>
    <span class="switch-track"><span class="switch-thumb"></span></span>
  </label>`;
}

function wireToggles(wrap) {
  wrap.querySelectorAll('[data-toggle-ext]').forEach((cb) => {
    cb.addEventListener('change', () => changeExtension(wrap.closest('[data-library-state]'), cb.dataset.toggleExt, cb.checked));
  });
  syncExtensionControls();
  syncSwitchTabStops(wrap);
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

// REF-7 (M-P09, M-P27): ONE skills list. Each skill appears once, under its
// display name, with one control set (enable + Preview + Skill details /
// Server scan / Run checks in one card). Packs are cards too; their members
// are named in the pack card, never re-listed as cards. The sections that
// used to re-list the same skills ("Skill packs", "Individual skills",
// "Discovered in this repository") are gone as card lists — the repository
// inventory survives as a totals line plus rows only for entries that are
// neither a listed skill nor a member of a listed pack (today: none in
// production; the workspace-tabs fixture's pack-less entries exercise them).
function renderSkills(wrap, state) {
  // P7-UI-1: catalogue first; creation collapses below the list.
  wrap.innerHTML = `
    <h3 class="sr-only">Skills</h3>
    <p class="settings-hint">Reusable instructions agents can follow. Enable a pack to load its skills.</p>
    <div class="lib-toolbar">
      <label>Search skills <input type="search" class="provider-key-input" data-search-skills placeholder="Search skills…" aria-label="Search skills"></label>
      <span class="settings-hint" role="status" data-search-status></span>
    </div>
    <div class="lib-grid" id="libSkillList"><p class="settings-hint" role="status">Loading skills…</p></div>
    <details class="sg-panel sg-panel-collapse" id="libNewSkill">
      <summary>New skill</summary>
      <div class="field-stack">
        <p class="settings-hint">Drafts a SKILL.md (name + description). Nothing installs until you install it.</p>
        <label>Skill name (lowercase, hyphens instead of spaces) <input class="provider-key-input" id="libScaffoldName" placeholder="my-skill" aria-label="New skill name"></label>
        <label>Description <input class="provider-key-input" id="libScaffoldDesc" placeholder="What this skill does and when to use it" aria-label="New skill description"></label>
        <button class="btn-primary btn-sm" id="libScaffoldBtn" type="button">Create skill draft</button>
        <p class="settings-hint" role="status" id="libScaffoldStatus"></p>
        <pre class="lib-skill-md hidden" id="libScaffoldPreview" tabindex="0" role="region" aria-label="Skill draft preview"></pre>
      </div>
    </details>
    <div class="lib-section" id="libSkillProposals">
      <h3><i class="fa-solid fa-lightbulb" aria-hidden="true"></i> Extracted skill proposals</h3>
      <p class="settings-hint">Patterns proposed from finished team runs. Approving only drafts the skill file.</p>
      <div id="libProposalList"><p class="settings-hint" role="status">Loading proposals…</p></div>
    </div>
    <div class="lib-section">
      <h3><i class="fa-solid fa-file-import" aria-hidden="true"></i> Imported drafts</h3>
      <div id="libDrafts" class="lib-grid"></div>
    </div>
    <div class="lib-section" id="libSkillsV2">
      <h3><i class="fa-solid fa-wand-magic-sparkles" aria-hidden="true"></i> Skill recommendations and repository inventory</h3>
      <div id="libRecommend" class="lib-section"><p class="settings-hint" role="status">Loading recommendations…</p></div>
      <div id="libStackSuggest" class="lib-section">
        <h4>Suggested skills for this workspace</h4>
        <p class="settings-hint">Suggest-only — nothing installs until you choose Install.</p>
        <button class="btn-secondary btn-sm" id="libStackDetectBtn" type="button">Check my tools</button>
        <div id="libStackResult" role="status"></div>
      </div>
      <div id="libDiscovery" class="lib-section"><p class="settings-hint" role="status">Loading discovered skills…</p></div>
      <details class="advanced-section" data-lib-advanced>
        <summary>Advanced skill tools</summary>
        <div class="lib-section">
          <h4>Preview an install first</h4>
          <p class="settings-hint">Look at a skill folder on this computer before installing — nothing is written.</p>
          <input class="provider-key-input" id="libDryRunSource" placeholder="Folder path on this computer" aria-label="Skill folder to preview">
          <button class="btn-secondary btn-sm" id="libDryRunBtn" type="button">Preview first (nothing installed)</button>
          <div id="libDryRunResult"></div>
        </div>
      </details>
    </div>`;
  const search = wrap.querySelector('[data-search-skills]');
  const status = wrap.querySelector('[data-search-status]');
  search.addEventListener('input', () => {
    const term = search.value.trim().toLowerCase();
    const cards = [...wrap.querySelectorAll('#libSkillList [data-skill-search]')];
    for (const card of cards) card.hidden = !card.dataset.skillSearch.includes(term);
    const count = cards.filter((card) => !card.hidden).length;
    // G2: "0 matching skills" above a page still full of unfiltered
    // sections read as broken search. One empty-state wording, right
    // grammar, and the unfiltered sections below step aside while
    // searching (they return when the search clears).
    status.textContent = !term ? ''
      : count ? `${count} matching skill${count === 1 ? '' : 's'}`
      : searchNoResults(search.value.trim());
    for (const section of wrap.querySelectorAll(
        '#libNewSkill, #libSkillProposals, #libSkillsV2')) {
      section.hidden = Boolean(term);
    }
    const drafts = wrap.querySelector('#libDrafts')?.closest('.lib-section');
    if (drafts) drafts.hidden = Boolean(term);
    // P15-UI8: filtered-out cards leave the roving group.
    syncRovingTabStops(wrap, '[data-skill-action]');
  });
  renderDrafts(wrap);
  wireScaffold(wrap);
  wireStackSuggest(wrap, state);
  loadSkillsUnified(wrap, state);
  loadSkillProposals(wrap);
}

/** P3-65: extracted skill proposals from finished team runs. Lists
 * proposed (unapproved) proposals with an Approve action per item;
 * approval only drafts the skill file — nothing installs here. When
 * teams are disabled the endpoint 404s and the section keeps its
 * loading hint replaced by an honest note. */
async function loadSkillProposals(wrap) {
  const list = wrap.querySelector('#libProposalList');
  if (!list) return;
  let data;
  try {
    data = await (await apiGet('/teams/pipeline/skill-proposals?status=proposed')).json();
  } catch (err) {
    // Only a 404 means teams are off; any other failure used to
    // claim that too, hiding a real load problem.
    if (err?.status === 404) {
      list.innerHTML = '<p class="settings-hint">Skill proposals unavailable (teams are not enabled).</p>';
    } else {
      list.innerHTML = `<p class="settings-hint" role="alert">Skill proposals could not be loaded just now.
        <button type="button" class="btn-secondary btn-sm" data-proposal-retry>Try again</button></p>`;
      list.querySelector('[data-proposal-retry]')?.addEventListener('click', () => loadSkillProposals(wrap));
    }
    return;
  }
  const proposals = Array.isArray(data?.proposals) ? data.proposals : [];
  if (!proposals.length) {
    list.innerHTML = '<p class="settings-hint">No skill proposals yet — finish a team run and recurring patterns will be proposed here.</p>';
    return;
  }
  list.innerHTML = `<ol>${proposals.map((p) => `<li><strong>${escapeHtml(String(p?.name || ''))}</strong> — ${escapeHtml(String(p?.scope || '').slice(0, 200))}<br><span class="settings-hint">${escapeHtml(String(p?.trigger || '').slice(0, 200))} · from run ${escapeHtml(String(p?.run_ref || ''))}</span><br><button type="button" class="btn-secondary btn-sm" data-proposal-approve="${escapeHtml(String(p?.id || ''))}">Approve proposal</button> <span class="settings-hint" role="status" data-proposal-status="${escapeHtml(String(p?.id || ''))}"></span></li>`).join('')}</ol>`;
  for (const button of list.querySelectorAll('[data-proposal-approve]')) {
    button.addEventListener('click', async () => {
      const status = list.querySelector(`[data-proposal-status="${button.dataset.proposalApprove}"]`);
      button.disabled = true;
      if (status) status.textContent = 'Approving…';
      try {
        const approved = await (await apiPost(`/teams/pipeline/skill-proposals/${encodeURIComponent(button.dataset.proposalApprove)}/approve`, {})).json();
        if (status) status.textContent = approved?.skill_draft ? 'Approved — skill draft ready (draft only, nothing installed).' : 'Approved.';
        button.remove();
        status?.setAttribute('tabindex', '-1');
        status?.focus();
      } catch (err) {
        if (status) status.textContent = `Approval failed: ${err?.message || err}`;
        button.disabled = false;
      }
    });
  }
}

/** P3-52: "New skill" scaffold — POST /api/skills/scaffold renders a
 * spec-conforming SKILL.md from the Agent Skills template and reports
 * its conformance verdict in the status line, with the scaffolded
 * text in the preview below. Draft only: install it to publish. */
function wireScaffold(wrap) {
  const btn = wrap.querySelector('#libScaffoldBtn');
  if (!btn) return;
  btn.addEventListener('click', async () => {
    if (btn.disabled) return;
    const nameInput = wrap.querySelector('#libScaffoldName');
    const descInput = wrap.querySelector('#libScaffoldDesc');
    const name = nameInput.value.trim();
    const desc = descInput.value.trim();
    const status = wrap.querySelector('#libScaffoldStatus');
    const preview = wrap.querySelector('#libScaffoldPreview');
    if (!name || !desc) {
      status.textContent = 'Give the skill a name and a description first.';
      markInvalid(!name ? nameInput : descInput);
      return;
    }
    btn.disabled = true;
    status.textContent = 'Creating draft…';
    preview.classList.add('hidden');
    try {
      const data = await (await apiPost('/skills/scaffold', { name, description: desc })).json();
      const conf = data.conformance || {};
      status.textContent = conf.conformant
        ? `Scaffolded draft "${data.draft}" — Agent Skills conformance passed (${conf.passed} checks). Draft only: install it to publish.`
        : `Scaffolded draft "${data.draft}" — conformance FAILED (${conf.failed} checks). See the preview below.`;
      preview.textContent = data.skill_md || '';
      preview.classList.remove('hidden');
    } catch (err) {
      status.textContent = `Scaffold failed: ${err?.message || err}`;
    } finally {
      btn.disabled = false;
    }
  });
}

/** P3-57: stack detection → skill suggestion/install. Click-triggered
 * only (no auto-fetch, so mocked environments never see the call):
 * Detect stack posts the workspace to POST /skills/stack-suggest and
 * renders each suggestion with its install action and dry-run preview;
 * Install posts to POST /skills/stack-install — one explicit click per
 * skill, never a bulk install — then refreshes the unified skill list.
 * A tampered pack is refused by the server (409) and the refusal is
 * shown in place of a success, never silently installed. */
function wireStackSuggest(wrap, state) {
  const btn = wrap.querySelector('#libStackDetectBtn');
  const out = wrap.querySelector('#libStackResult');
  if (!btn || !out) return;
  btn.addEventListener('click', async () => {
    btn.disabled = true;
    out.innerHTML = '<p class="settings-hint">Detecting stack…</p>';
    try {
      const data = await (await apiPost('/skills/stack-suggest', {})).json();
      const stack = (data.detected_stack || []).join(', ') || 'none';
      const unmapped = (data.unmapped_stack || []).join(', ');
      const rows = (data.suggestions || []).map((s) => {
        const action = s.action === 'enable-pack'
          ? `Enable pack ${s.pack}`
          : s.action === 'none' ? 'Already loaded' : 'Unavailable';
        return `<li>${escapeHtml(s.name)} — ${escapeHtml(action)}${s.installed ? ' (installed)' : ''}<br><span class="settings-hint">${escapeHtml(s.dry_run?.detail || '')}</span>${s.action === 'enable-pack' ? ` <button class="btn-secondary btn-sm" type="button" data-stack-install="${escapeHtml(s.name)}">Install</button>` : ''}<span class="settings-hint" role="status" data-stack-install-status="${escapeHtml(s.name)}"></span></li>`;
      }).join('');
      out.innerHTML = `
        <p class="settings-hint">Detected stack: ${escapeHtml(stack)}${unmapped ? ` · No registry skill for: ${escapeHtml(unmapped)}` : ''}</p>
        <ul class="lib-risks">${rows || '<li class="settings-hint">No suggestions for this stack.</li>'}</ul>`;
      for (const installBtn of out.querySelectorAll('[data-stack-install]')) {
        installBtn.addEventListener('click', async () => {
          const name = installBtn.dataset.stackInstall;
          const status = out.querySelector(`[data-stack-install-status="${CSS.escape(name)}"]`);
          installBtn.disabled = true;
          try {
            const result = await (await apiPost('/skills/stack-install', { skill: name })).json();
            if (status) status.textContent = result.already_loaded ? 'Already loaded.' : `Installed via pack ${result.pack || ''}.`;
            loadSkillsUnified(wrap, state);
          } catch (err) {
            installBtn.disabled = false;
            if (status) status.textContent = `Install refused: ${err?.message || String(err)}`;
          }
        });
      }
    } catch (err) {
      out.innerHTML = `<p class="team-error">Stack detection failed: ${escapeHtml(err?.message || String(err))}</p>`;
    } finally {
      btn.disabled = false;
    }
  });
}

/** REF-7: one control set per skill card. Preview + Skill details +
 * Server scan + Run checks share one detail area and one revision counter,
 * so a stale response can never clobber a newer one (the workspace-tabs
 * fixture pins this: a 503 Skill-details response arriving after Run checks
 * must leave the checks result visible). The Phase 7 preview body (SKILL.md
 * + client risk scan + server scan + version pin) is unchanged. */
function wireSkillCardActions(card, skillId) {
  const detail = card.querySelector('[data-detail]');
  // FIX10-UI: Preview aria-expanded names the detail area.
  if (detail && !detail.id) detail.id = `lib-skill-detail-${skillId}`;
  const previewCtl = card.querySelector('[data-preview]');
  if (detail && previewCtl) previewCtl.setAttribute('aria-controls', detail.id);
  const path = `/skills/${encodeURIComponent(skillId)}`;
  let revision = 0;
  const previewBtn = card.querySelector('[data-preview]');
  previewBtn.addEventListener('click', async () => {
    if (!detail.classList.contains('hidden')) {
      detail.classList.add('hidden');
      previewBtn.textContent = 'Preview';
      previewBtn.setAttribute('aria-label', `Preview ${card.dataset.lockName || skillId}`);
      previewBtn.setAttribute('aria-expanded', 'false');
      return;
    }
    previewBtn.textContent = 'Hide';
    previewBtn.setAttribute('aria-label', `Hide preview of ${card.dataset.lockName || skillId}`);
    previewBtn.setAttribute('aria-expanded', 'true');
    detail.classList.remove('hidden');
    if (detail.dataset.loaded || detail.getAttribute('aria-busy') === 'true') return;
    const selected = ++revision;
    const isCurrent = () => detail.isConnected && selected === revision;
    detail.setAttribute('aria-busy', 'true');
    detail.innerHTML = '<p class="settings-hint" role="status">Loading details…</p>';
    try {
      const data = await (await apiFetch(path)).json();
      if (!isCurrent()) return;
      const skillMd = data.skill_md || data.content || 'No SKILL.md available.';
      // Simple risk scan: look for dangerous patterns
      const risks = scanSkillRisks(skillMd);
      detail.innerHTML = `
        <div class="lib-preview">
          ${skillMetadata(data)}
          <h4>SKILL.md</h4>
          <pre class="lib-skill-md" tabindex="0" role="region" aria-label="SKILL.md preview">${escapeHtml(skillMd.slice(0, 3000))}${skillMd.length > 3000 ? '\n…(truncated)' : ''}</pre>
          <h4>Risk scan (client-side, kept as-is)</h4>
          ${risks.length ? `
            <ul class="lib-risks">
              ${risks.map((r) => `<li class="lib-risk-${r.level}"><i class="fa-solid fa-triangle-exclamation" aria-hidden="true"></i> ${escapeHtml(r.msg)}</li>`).join('')}
            </ul>` : '<p class="settings-hint">No risks detected.</p>'}
          <h4>Server-side scan</h4>
          <div data-server-scan><p class="settings-hint" role="status">Checking this skill on the server…</p></div>
          <h4>Version pin</h4>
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
        const scan = await (await apiPost(`${path}/scan`, {})).json();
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
  });
  function wire(selector, loading, error, request, render) {
    const button = card.querySelector(selector);
    button.addEventListener('click', async () => {
      if (button.disabled) return;
      const selected = ++revision;
      const isCurrent = () => detail.isConnected && selected === revision;
      button.disabled = true;
      // A different action's content is stale once this one runs; clear the
      // Preview-loaded flag so a later Preview re-fetches instead of
      // re-showing this action's output.
      delete detail.dataset.loaded;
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

/** REF-7 (A-REF-7-1): the pack card's enable switch drives the real pack
 * endpoint (`POST /skills/packs/{pack}/enable|disable`), which reloads the
 * skill registry — the extensions-registry toggle it replaces only flipped
 * a display flag and loaded nothing. After a successful toggle the unified
 * list reloads so member statuses and the discovery totals follow. */
async function changePackEnabled(host, packName, enabled, refresh) {
  const card = host.querySelector(`[data-pack="${CSS.escape(packName)}"]`);
  const toggle = card?.querySelector('[data-pack-toggle]');
  if (!card || !toggle || toggle.disabled) return;
  toggle.disabled = true;
  try {
    const data = await (await apiPost(`/skills/packs/${encodeURIComponent(packName)}/${enabled ? 'enable' : 'disable'}`, {})).json();
    const count = data.skills?.length ?? data.skill_count ?? 0;
    showToast({ type: 'success', title: enabled ? `Pack ${packName} enabled — ${count} skill${count === 1 ? '' : 's'} loaded.` : `Pack ${packName} disabled.` });
    refresh();
  } catch (err) {
    toggle.checked = !enabled;
    showToast({ type: 'error', title: 'Pack toggle failed', message: err?.message || String(err) });
    toggle.disabled = false;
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

/** REF-7: the import pointer targets the real Learn home (REF-6's
 * `knowledge` → `learn` tab). 'study' stays a legacy alias in knowledge.js
 * for old deep links, but nothing in Library uses it any more. */
function openStudyImport() {
  import('../tabs/tabs.js').then((m) => m.showToolSection('knowledge', 'learn')).catch(() => {});
}

function wireImportLinks(el) {
  el?.querySelectorAll('[data-lib-import]').forEach((btn) => {
    btn.addEventListener('click', openStudyImport);
  });
}

/** REF-7: one list, loaded once. Registry skills (`GET /api/skills`), packs
 * (`GET /api/skills/packs`) and the repository inventory
 * (`GET /api/skills/discover`) are fetched in parallel; the grid renders
 * from the first three, the lock status and the recommendations arrive
 * independently and never gate the list (the workspace-tabs fixture holds
 * both pending while it asserts the loading states). A skill that belongs
 * to a pack is never rendered as a skill card — it is named in its pack
 * card — so enabling a pack cannot re-list its members as cards. */
function loadSkillsUnified(wrap, state) {
  const listEl = wrap.querySelector('#libSkillList');
  const discEl = wrap.querySelector('#libDiscovery');
  const recEl = wrap.querySelector('#libRecommend');
  if (!listEl) return;
  if (recEl) loadSkillRecommendations(recEl);
  wireDryRunPreview(wrap);
  const lockP = apiGet('/skills/lock').then((response) => response.json())
    .then((lock) => new Map((lock.skills || []).map((item) => [item.name, item.status])))
    .catch(() => null);
  // The lock fetch and the grid render race: whichever lands second applies
  // the statuses (a single .then on the fetch alone could run before any
  // card exists and the "Loading lock status…" line would stick forever).
  let lockMap = null;
  let lockDone = false;
  const applyLock = () => {
    if (!lockDone || !wrap.isConnected) return;
    for (const card of wrap.querySelectorAll('#libSkillList [data-skill]')) {
      const value = lockMap?.get(card.dataset.skill) || lockMap?.get(card.dataset.lockName) || 'unlocked';
      const el = card.querySelector('[data-lock-status]');
      if (el) {
        el.textContent = lockMap ? `Lock status ${value}` : 'Lock status unavailable.';
        // D-P4-A2-6 (F-P1-13): "unlocked" is the uniform case — showing it
        // on every card is noise. The line appears only when the lock
        // state actually differs (matched / locked / unavailable).
        el.hidden = Boolean(lockMap) && value === 'unlocked';
      }
    }
  };
  lockP.then((map) => { lockMap = map; lockDone = true; applyLock(); });
  const asList = (data) => (Array.isArray(data) ? data : []);
  // P30-UI23: a failed load is not an empty list. Each fetch
  // reports whether it landed; failures render as failures with a
  // retry, never as "No skills registered" / "0 skills found".
  const settle = (promise, fallback) => promise
    .then((value) => ({ ok: true, value }))
    .catch(() => ({ ok: false, value: fallback }));
  const skillsP = settle(apiGet('/skills').then((response) => response.json()).then(asList), []);
  const packsP = settle(apiGet('/skills/packs').then((response) => response.json()).then(asList), []);
  const discP = settle(apiGet('/skills/discover').then((response) => response.json())
    .then((data) => (data && Array.isArray(data.skills) ? data : { skills: [] })), { skills: [] });
  Promise.all([skillsP, packsP, discP]).then(([skillsR, packsR, discR]) => {
    if (!listEl.isConnected) return;
    const failures = [
      ...(skillsR.ok ? [] : ['skills']),
      ...(packsR.ok ? [] : ['skill packs']),
    ];
    renderUnifiedSkillList(wrap, state, {
      skills: skillsR.value || [], packs: packsR.value || [],
      discovery: discR.value || { skills: [] }, failures,
      retry: () => loadSkillsUnified(wrap, state),
    });
    renderDiscoverySummary(discEl, {
      skills: skillsR.value || [], packs: packsR.value || [],
      discovery: discR.value || { skills: [] }, discoveryFailed: !discR.ok,
    }, () => loadSkillsUnified(wrap, state));
    applyLock();
  });
}

function renderUnifiedSkillList(wrap, state, { skills, packs, discovery, failures = [], retry = null }) {
  const listEl = wrap.querySelector('#libSkillList');
  if (!listEl) return;
  const extByName = new Map(state.extensions.map((e) => [e.name, e]));
  const packMemberIds = new Set(packs.flatMap((p) => p.skills || []));
  const discoverById = new Map((discovery.skills || []).map((s) => [s.id, s]));
  const seen = new Set();
  const skillCards = [];
  for (const s of skills) {
    if (packMemberIds.has(s.id) || seen.has(s.id)) continue;
    seen.add(s.id);
    skillCards.push({ id: s.id, name: s.name || s.id, desc: s.desc || '', cat: s.cat || null, tags: s.tags || [], version: s.version || null, ext: extByName.get(`skill:${s.id}`) || null });
  }
  // Extensions-only skills (in the registry projection but not in /skills):
  // still one card, titled by id — there is no display name anywhere else.
  for (const e of state.extensions.filter((x) => x.kind === 'skill' && x.name.startsWith('skill:'))) {
    const id = e.name.slice('skill:'.length);
    if (seen.has(id) || packMemberIds.has(id)) continue;
    seen.add(id);
    skillCards.push({ id, name: id, desc: e.description || '', cat: null, tags: [], version: e.version || null, ext: e });
  }
  const packSeen = new Set();
  const packCards = [];
  for (const p of packs) {
    packSeen.add(p.name);
    packCards.push({ pack: p, ext: extByName.get(`skill-pack:${p.name}`) || null, real: true });
  }
  for (const e of state.extensions.filter((x) => x.kind === 'skill' && x.name.startsWith('skill-pack:'))) {
    const name = e.name.slice('skill-pack:'.length);
    if (packSeen.has(name)) continue;
    packSeen.add(name);
    packCards.push({ pack: { name, description: e.description || '', version: e.version || null, skills: [] }, ext: e, real: false });
  }
  const cardsHtml = skillCards.map((c) => skillCardHtml(c, discoverById)).join('')
    + packCards.map(({ pack, ext, real }) => packCardHtml(pack, ext, real, discoverById)).join('');
  const failureHtml = failures.length
    ? `<p class="settings-hint" role="alert">Some skills could not be loaded just now (${escapeHtml(failures.join(' and '))}) — this list may be incomplete, and it does not mean no skills exist.
        <button class="btn-secondary btn-sm" type="button" data-lib-skills-retry>Try again</button></p>`
    : '';
  listEl.innerHTML = failureHtml + (cardsHtml
    || (failures.length ? '' : '<p class="settings-hint">No skills registered.</p><p><button class="btn-secondary btn-sm" type="button" data-lib-scan>Check for skills on this page</button></p>'));
  listEl.querySelector('[data-lib-skills-retry]')?.addEventListener('click', () => retry?.());
  // Guided empty state: the one link goes to the scan tools on this page.
  listEl.querySelector('[data-lib-scan]')?.addEventListener('click', () => {
    const advanced = wrap.querySelector('[data-lib-advanced]');
    if (advanced) advanced.open = true;
    wrap.querySelector('#libSkillsV2')?.scrollIntoView({ behavior: prefersReducedMotion() ? 'auto' : 'smooth', block: 'start' });
  });
  wireToggles(listEl);
  for (const card of listEl.querySelectorAll('[data-skill]')) {
    wireSkillCardActions(card, card.dataset.skill);
  }
  const host = listEl.closest('[data-library-state]');
  for (const card of listEl.querySelectorAll('[data-pack]')) {
    const pack = packCards.find(({ pack: p }) => p.name === card.dataset.pack);
    if (pack?.real) {
      wireVersionEditor(card, {
        key: `pack:${pack.pack.name}`, label: pack.pack.name, saved: pack.pack.pinned_version || '', allowEmpty: false,
        submit: (version, clear) => clear
          ? apiDelete(`/skills/packs/${encodeURIComponent(pack.pack.name)}/pin`)
          : apiPost(`/skills/packs/${encodeURIComponent(pack.pack.name)}/pin`, { version }),
      });
      card.querySelector('[data-pack-toggle]')?.addEventListener('change', (event) => {
        changePackEnabled(host, pack.pack.name, event.target.checked, () => loadSkillsUnified(wrap, state));
      });
    } else if (pack?.ext) {
      // No pack record behind this row (projection only): keep the
      // registry toggle, as before — there is no real endpoint to drive.
      card.querySelector('[data-pack-toggle]')?.addEventListener('change', (event) => {
        changeExtension(host, pack.ext.name, event.target.checked);
      });
    }
  }
  // A refresh (e.g. after a pack toggle) must not clear the user's filter.
  const search = wrap.querySelector('[data-search-skills]');
  if (search?.value.trim()) search.dispatchEvent(new Event('input'));
  // P15-UI8: the skill-card button wall is one Tab stop (arrows move).
  syncRovingTabStops(wrap, '[data-skill-action]');
}

/** One skill card: display name, description, status, and one control set.
 * A-REF-7-2, stated honestly: the switch only marks the skill enabled in
 * the extension list; no backend path consults that flag, so the skill
 * stays loaded and usable either way — that sentence lives ONCE in the
 * intro above, not on every card. */
// The license every bundled Sangam skill carries; cards omit it.
const BUNDLED_SKILL_LICENSE = 'MIT (Sangam project LICENSE)';
function skillCardHtml(c, discoverById) {
  const disc = discoverById.get(c.id);
  const searchHay = [c.name, c.id, c.desc, ...(c.tags || [])].filter(Boolean).join(' ').toLowerCase();
  // P3-57: audit state from GET /skills/discover (null when no ingest
  // review has been recorded — shown as nothing, never invented).
  const auditLine = disc?.audit?.verdict
    ? ` · Audit: ${escapeHtml(disc.audit.verdict)}`
    : '';
  const licenseLine = disc?.license && disc.license !== BUNDLED_SKILL_LICENSE
    ? ` · License: ${escapeHtml(disc.license)}`
    : '';
  const statusLine = disc
    ? `<p class="settings-hint">${escapeHtml(disc.status === 'loaded' ? 'Loaded' : disc.status === 'unparseable' ? `Unparseable: ${disc.reason || 'registry parser rejected the file'}` : `Available — not loaded`)}${licenseLine}${auditLine}</p>`
    : '';
  return `
    <div class="lib-card" data-skill="${escapeHtml(c.id)}" data-lock-name="${escapeHtml(c.name)}"
      data-skill-search="${escapeHtml(searchHay)}">
      <div class="lib-card-head"><strong>${escapeHtml(c.name)}</strong>${kindBadge(c.cat || 'skill')}</div>
      <p class="lib-desc" title="${escapeHtml(c.desc || '')}">${escapeHtml(c.desc || 'No description.')}</p>
      ${statusLine}
      <p class="settings-hint" data-lock-status role="status">Checking which skills are locked…</p>
      <div class="lib-card-foot">
        <span class="settings-hint">v${escapeHtml(c.ext?.version || c.version || '?')}</span>
        <button class="btn-secondary btn-sm" data-preview data-skill-action type="button" aria-expanded="false" aria-label="Preview ${escapeHtml(c.name)}">Preview</button>
        <button class="btn-secondary btn-sm" data-skill-metadata data-skill-action type="button" aria-label="Skill details for ${escapeHtml(c.name)}">Skill details</button>
        <button class="btn-secondary btn-sm" data-skill-scan data-skill-action type="button" aria-label="Server scan for ${escapeHtml(c.name)}">Server scan</button>
        <button class="btn-secondary btn-sm" data-skill-checks data-skill-action type="button" aria-label="Run checks for ${escapeHtml(c.name)}">Run checks</button>
        ${c.ext ? toggleSwitch(c.ext) : ''}
      </div>
      <div class="lib-skill-detail hidden" data-detail></div>
    </div>`;
}

/** One pack card: members are named here, never re-listed as cards. The
 * switch drives the real pack endpoint (A-REF-7-1), so its effect line is
 * literally true: on loads the member skills, off unloads them. */
function packCardHtml(p, ext, real, discoverById) {
  const members = p.skills || [];
  const memberText = members.map((id) => {
    const d = discoverById.get(id);
    const name = d?.name || id;
    if (!d) return name;
    return d.status === 'loaded' ? `${name} (Loaded)` : `${name} (Available — enable the pack to load)`;
  }).join(', ');
  const searchHay = [p.name, p.description, ...members, ...members.map((id) => discoverById.get(id)?.name || '')].filter(Boolean).join(' ').toLowerCase();
  return `
    <div class="lib-card" data-pack="${escapeHtml(p.name)}" data-skill-search="${escapeHtml(searchHay)}">
      <div class="lib-card-head"><strong>${escapeHtml(p.name)}</strong><span class="lib-kind">pack</span></div>
      <p class="lib-desc" title="${escapeHtml(p.description || '')}">${escapeHtml(p.description || '')}</p>
      <p class="lib-effect">Turning this on loads the pack's ${members.length} skill${members.length === 1 ? '' : 's'} so agents can use ${members.length === 1 ? 'it' : 'them'}; turning it off unloads ${members.length === 1 ? 'it' : 'them'}.</p>
      <p class="settings-hint">Available v${escapeHtml(p.available_version || p.version || '?')} · Pinned <span data-saved-version></span>${members.length ? ` · Members (${members.length}): ${escapeHtml(memberText)}` : ''}</p>
      <div class="lib-card-foot">
        <label class="switch" title="${p.enabled ? 'Disable' : 'Enable'}">
          <input type="checkbox" data-pack-toggle="${escapeHtml(p.name)}" aria-label="${escapeHtml(p.name)} skill pack on"${p.enabled ? ' checked' : ''}>
          <span class="switch-track"><span class="switch-thumb"></span></span>
        </label>
        <span class="settings-hint">${p.enabled ? 'Enabled — skills loaded' : 'Disabled'}</span>
      </div>
      <div class="lib-version-pin">
        <input class="provider-key-input" data-pack-pin data-version-input placeholder="Pin version" aria-label="Pin version for ${escapeHtml(p.name)} pack">
        <button class="btn-secondary btn-sm" data-pack-pin-save data-version-action="save" type="button" aria-label="Pin ${escapeHtml(p.name)} pack version">Pin</button>
        <button class="btn-secondary btn-sm" data-pack-unpin data-version-action="clear" type="button" aria-label="Unpin ${escapeHtml(p.name)} pack">Unpin</button>
      </div>
      <p class="settings-hint" role="status" data-version-status></p>
    </div>`;
}

/** The repository inventory, without re-listing anything: a totals line, the
 * cooking-workspace record, and rows ONLY for discovered entries that are
 * neither a listed skill nor a member of a listed pack (unparseable files,
 * pack-less entries — the workspace-tabs fixture exercises these rows). */
function renderDiscoverySummary(discEl, { skills, packs, discovery, discoveryFailed = false }, refresh) {
  if (!discEl) return;
  if (discoveryFailed) {
    discEl.innerHTML = `<h4>Discovered in this repository</h4>
      <p class="settings-hint" role="alert">The repository inventory could not be loaded just now — the totals are unknown, not zero.
      <button class="btn-secondary btn-sm" type="button" data-lib-discovery-retry>Try again</button></p>`;
    discEl.querySelector('[data-lib-discovery-retry]')?.addEventListener('click', refresh);
    return;
  }
  const list = discovery.skills || [];
  const totals = discovery.totals || {};
  const cooking = discovery.cooking || {};
  const packMemberIds = new Set(packs.flatMap((p) => p.skills || []));
  const skillIds = new Set(skills.map((s) => s.id));
  const orphans = list.filter((s) => !skillIds.has(s.id) && !packMemberIds.has(s.id));
  const statusLabel = (s) => {
    if (s.status === 'loaded') return 'Loaded';
    if (s.status === 'unparseable') return `Could not be read: ${s.reason || 'the file is not in a form Sangam can use'}`;
    return s.pack ? `In the ${s.pack} pack — enable the pack to use it` : 'Available — not switched on';
  };
  discEl.innerHTML = `
    <h4>Discovered in this repository</h4>
    <p class="settings-hint">${escapeHtml(String(totals.total ?? list.length))} skills found in this repository — ${escapeHtml(String(totals.loaded ?? 0))} loaded, ${escapeHtml(String(totals.discovered ?? 0))} available, ${escapeHtml(String(totals.unparseable ?? 0))} unparseable.</p>
    ${orphans.length ? `<div class="lib-grid">
      ${orphans.map((s) => `
        <div class="lib-card" data-discovered-skill="${escapeHtml(s.id)}">
          <div class="lib-card-head"><strong>${escapeHtml(s.name || s.id)}</strong><span class="lib-kind">${escapeHtml(s.status || '')}</span></div>
          <p class="lib-desc" title="${escapeHtml(s.description || '')}">${escapeHtml(s.description || '')}</p>
          <p class="settings-hint">${escapeHtml(s.origin === 'pack' ? `Pack: ${s.pack || ''}` : s.origin === 'cooking' ? 'External cooking workspace' : 'Built-in')}</p>
          <p class="settings-hint">${escapeHtml(statusLabel(s))}</p>
          <p class="settings-hint">Licence: ${escapeHtml(s.license || 'not stated')}</p>
          <div class="lib-card-foot">
            ${s.status === 'discovered' && s.pack ? `<button class="btn-secondary btn-sm" type="button" data-discover-enable="${escapeHtml(s.pack)}" aria-label="Enable pack ${escapeHtml(s.pack)}">Enable pack ${escapeHtml(s.pack)}</button>` : ''}
          </div>
        </div>`).join('')}
    </div>` : ''}
    <p class="settings-hint">External cooking reference workspace ${escapeHtml(cooking.identified_as || 'D:/projects/cooking')}: ${cooking.present ? `${escapeHtml(String(cooking.scanned ?? 0))} skills scanned.` : 'not present in this checkout — 0 skills scanned.'}</p>`;
  for (const btn of discEl.querySelectorAll('[data-discover-enable]')) {
    btn.addEventListener('click', async () => {
      btn.disabled = true;
      try {
        await apiPost(`/skills/packs/${encodeURIComponent(btn.dataset.discoverEnable)}/enable`, {});
        refresh();
      } catch (err) {
        btn.disabled = false;
        btn.textContent = `Enable failed: ${err?.message || String(err)}`;
      }
    });
  }
}

/** SG-0099/SG-0109 (D-SK2-3, D-SK2-5): repository skill discovery.
 * Lists every SKILL.md found in the repo (loaded, available in a disabled
 * pack, or unparseable) with its provenance license, plus the external
 * cooking reference workspace record. Enabling a pack reloads this
 * section so the skill's status flips to Loaded. */
async function loadSkillRecommendations(recEl) {
  try {
    const rec = await (await apiPost('/skills/recommend', {})).json();
    if (!recEl.isConnected) return;
    recEl.innerHTML = `
      <h4>Stack-aware recommendations</h4>
      <p class="settings-hint">Detected stack: ${escapeHtml((rec.detected_stack || []).join(', ') || 'none')}</p>
      <ul class="lib-risks">
        ${(rec.recommended || []).map((r) => `<li>${escapeHtml(r.name)} — ${r.installed ? 'installed' : 'not installed'}</li>`).join('') || '<li class="settings-hint">No recommendations.</li><li><button class="btn-secondary btn-sm" type="button" data-lib-import>Import a skill in Knowledge → Learn</button></li>'}
      </ul>`;
    wireImportLinks(recEl);
  } catch (err) {
    if (recEl.isConnected) recEl.textContent = `Recommendations unavailable. ${err?.message || String(err)}`;
  }
}

function renderScan(scan) {
  return scan.findings.length
    ? `<ul class="lib-risks">${scan.findings.map((finding) => `<li class="lib-risk-${escapeHtml(finding.severity)}">
      ${escapeHtml(finding.severity)} · ${escapeHtml(finding.file)} · ${escapeHtml(finding.message)}</li>`).join('')}</ul>`
    : '<p class="settings-hint">Server scan found no issues.</p>';
}

function wireDryRunPreview(wrap) {
  wrap.querySelector('#libDryRunBtn')?.addEventListener('click', async (event) => {
    const btn = event.currentTarget;
    if (btn.disabled) return;
    const sourceInput = wrap.querySelector('#libDryRunSource');
    const source = sourceInput.value.trim();
    const out = wrap.querySelector('#libDryRunResult');
    if (!source) {
      out.innerHTML = '<p class="settings-hint">Type the path to a skill folder first.</p>';
      markInvalid(sourceInput);
      return;
    }
    btn.disabled = true;
    out.innerHTML = '<p class="settings-hint">Previewing…</p>';
    try {
      const data = await (await apiPost('/skills/install/dry-run', { source })).json();
      out.innerHTML = `<p class="settings-hint">Would install ${escapeHtml(data.name)} (${data.file_count} files) to ${escapeHtml(data.destination)} — nothing written.</p>
        <ul class="lib-risks">${data.files.map((f) => `<li>${escapeHtml(f.path)} — ${escapeHtml(String(f.sha256).slice(0, 12))}… (${f.size} bytes)</li>`).join('')}</ul>`;
    } catch (err) {
      out.innerHTML = `<p class="team-error">Preview failed: ${escapeHtml(err?.message || String(err))}</p>`;
    } finally {
      btn.disabled = false;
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
        <button class="btn-secondary btn-sm" data-draft-action data-del-draft="${escapeHtml(d.name)}" aria-label="Delete skill draft ${escapeHtml(d.name)}">Delete</button>
      </div>
    </div>`).join('') || '<p class="settings-hint">No drafts. <button class="btn-secondary btn-sm" type="button" data-lib-import>Use Learn → Import skill</button></p>';
  syncRovingTabStops(el, '[data-draft-action]');
  wireImportLinks(el);
  el.querySelectorAll('[data-del-draft]').forEach((b) => {
    b.addEventListener('click', async () => {
      try {
        const key = 'sangam:skill-drafts';
        const rest = JSON.parse(localStorage.getItem(key) || '[]').filter((d) => d.name !== b.dataset.delDraft);
        localStorage.setItem(key, JSON.stringify(rest));
      } catch {
        // The draft is still there; say so instead of re-rendering
        // it back with no explanation.
        showToast({ type: 'error', title: 'Draft not deleted', message: 'Sangam could not update the saved drafts on this device.' });
        return;
      }
      await renderDrafts(wrap);
      el.querySelector('[data-del-draft], [data-lib-import]')?.focus();
    });
  });
}

// --- MCP Servers (P8-BIG-1 catalogue) ---
// Local curated catalogue + custom servers. Adding never runs
// anything: a server starts disabled, and connecting requires
// approving the exact command/address that will run.

async function mcpJson(promise) {
  const res = await promise;
  return res?.json ? res.json() : res;
}

function renderMcp(wrap, state) {
  const envServers = state.extensions.filter((e) => e.kind === 'mcp_server');
  wrap.innerHTML = `
    <p class="settings-hint">Tool servers give agents extra tools — files, web pages, search and more. (Developers call them MCP servers.)
    Pick one below, or add your own. Nothing runs until you approve exactly what will run on this machine.</p>
    <div data-mcp-mine><p class="settings-hint" role="status">Loading your servers…</p></div>
    <h3 class="lib-subhead">Add a tool server</h3>
    <div data-mcp-catalogue><p class="settings-hint" role="status">Loading tool servers…</p></div>
    <details class="lib-details">
      <summary>Add a custom tool server</summary>
      <form data-mcp-custom class="lib-form" novalidate>
        <label>Name <input name="name" required maxlength="48" placeholder="my-server"></label>
        <label>How it runs
          <select name="transport">
            <option value="stdio">Local command on this machine</option>
            <option value="http">Web address (https)</option>
          </select></label>
        <label data-mcp-command-row>Command <input name="command" placeholder="npx -y @modelcontextprotocol/server-memory@2.2.4"></label>
        <label data-mcp-url-row hidden>Address <input name="url" placeholder="https://example.com/mcp"></label>
        <p class="settings-hint">Local commands may only start with npx, uvx, python, python3 or node.
        Keys or tokens the server needs can be added after — they are stored encrypted and never shown back.</p>
        <button class="btn-secondary btn-sm" type="submit">Add (stays off until you approve)</button>
        <span class="settings-hint" role="status" data-mcp-custom-status></span>
      </form>
    </details>
    ${envServers.length ? `<h3 class="lib-subhead">From server configuration</h3>
    <div class="lib-list">${envServers.map((srv) => `
      <div class="lib-row">
        <i class="fa-solid fa-plug lib-row-icon" aria-hidden="true"></i>
        <div class="lib-row-main"><strong>${escapeHtml(srv.name)}</strong>
        <span class="settings-hint">Set in MCP_SERVERS_JSON — managed outside Sangam. It starts off unless that setting says enabled: true.</span></div>
        <span class="lib-status ${srv.enabled ? 'on' : 'off'}">${srv.enabled ? 'Connected' : 'Off'}</span>
      </div>`).join('')}</div>` : ''}`;

  const mine = wrap.querySelector('[data-mcp-mine]');
  const catalogueEl = wrap.querySelector('[data-mcp-catalogue]');

  async function refreshMine() {
    try {
      const data = await mcpJson(apiGet('/mcp-servers'));
      const servers = data.servers || [];
      mine.innerHTML = servers.length ? `<h3 class="lib-subhead">Your tool servers</h3>
        <div class="lib-list">${servers.map((srv) => `
        <div class="lib-row" data-mcp-row="${escapeHtml(srv.id)}">
          <i class="fa-solid fa-plug lib-row-icon" aria-hidden="true"></i>
          <div class="lib-row-main">
            <strong>${escapeHtml(srv.name)}</strong>
            <span class="settings-hint"><code>${escapeHtml(srv.approval_target)}</code></span>
            ${srv.env_keys?.length ? `<span class="settings-hint">Keys stored: ${srv.env_keys.map(escapeHtml).join(', ')}</span>` : ''}
            ${srv.last_error ? `<span class="settings-hint">Last error: ${escapeHtml(srv.last_error)}</span>` : ''}
          </div>
          <span class="lib-status ${srv.connected ? 'on' : 'off'}">${srv.connected ? `Connected · ${srv.tool_count} tools` : srv.enabled ? 'On, not connected' : 'Off'}</span>
          ${srv.enabled
            ? `<button class="btn-secondary btn-sm" data-mcp-action data-mcp-disable="${escapeHtml(srv.id)}" aria-label="Turn off tool server ${escapeHtml(srv.name)}">Turn off</button>`
            : `<button class="btn-secondary btn-sm" data-mcp-action data-mcp-enable="${escapeHtml(srv.id)}" aria-label="Approve &amp; connect: tool server ${escapeHtml(srv.name)}">Approve &amp; connect</button>`}
          <button class="btn-secondary btn-sm" data-mcp-action data-mcp-delete="${escapeHtml(srv.id)}" aria-label="Remove tool server ${escapeHtml(srv.name)}">Remove</button>
        </div>`).join('')}</div>`
        : '<p class="settings-hint">No tool servers added yet.</p>';
      syncRovingTabStops(mine, '[data-mcp-action]');
      mine.querySelectorAll('[data-mcp-enable]').forEach((b) => b.addEventListener('click', async () => {
        if (b.disabled) return;
        b.disabled = true;
        const srv = servers.find((x) => x.id === b.dataset.mcpEnable);
        const ok = await showConfirmDialog({
          title: `Connect ${srv.name}?`,
          message: `This will run on this machine:\n${srv.approval_target}\n\nIts tools become available to your agents. You can turn it off any time.`,
          confirmLabel: 'Approve & connect', danger: false,
        });
        if (!ok) { b.disabled = false; return; }
        try {
          await mcpJson(apiPost(`/mcp-servers/${srv.id}/enable`, { confirm: srv.approval_target }));
          showToast({ type: 'success', title: `${srv.name} connected` });
        } catch (err) {
          b.disabled = false;
          showToast({ type: 'error', title: 'Could not connect', message: err?.message || String(err) });
        }
        refreshMine();
      }));
      mine.querySelectorAll('[data-mcp-disable]').forEach((b) => b.addEventListener('click', async () => {
        if (b.disabled) return;
        b.disabled = true;
        try {
          await mcpJson(apiPost(`/mcp-servers/${b.dataset.mcpDisable}/disable`, {}));
        } catch (err) {
          b.disabled = false;
          showToast({ type: 'error', title: 'Could not turn that server off',
            message: err?.message || String(err) });
        }
        refreshMine();
      }));
      mine.querySelectorAll('[data-mcp-delete]').forEach((b) => b.addEventListener('click', async () => {
        if (b.disabled) return;
        b.disabled = true;
        const srv = servers.find((x) => x.id === b.dataset.mcpDelete);
        const ok = await showConfirmDialog({
          title: `Remove ${srv.name}?`,
          message: 'The server and its stored keys will be permanently removed.',
          confirmLabel: 'Remove',
        });
        if (!ok) { b.disabled = false; return; }
        try {
          await apiDelete(`/mcp-servers/${srv.id}`);
        } catch (err) {
          b.disabled = false;
          showToast({ type: 'error', title: 'Could not remove that server',
            message: err?.message || String(err) });
        }
        refreshMine();
      }));
    } catch (err) {
      mine.innerHTML = `<p class="settings-hint" role="alert">Could not load your servers: ${escapeHtml(err?.message || String(err))}</p>
        <button class="btn-secondary btn-sm" type="button" data-mcp-mine-retry>Try again</button>`;
      mine.querySelector('[data-mcp-mine-retry]')?.addEventListener('click', refreshMine);
    }
  }

  async function refreshCatalogue() {
    try {
      const data = await mcpJson(apiGet('/mcp-catalogue'));
      catalogueEl.innerHTML = `<div class="lib-list">${(data.catalogue || []).map((entry) => `
        <div class="lib-row">
          <i class="fa-solid fa-plug lib-row-icon" aria-hidden="true"></i>
          <div class="lib-row-main">
            <strong>${escapeHtml(entry.name)}</strong>
            <span class="settings-hint">${escapeHtml(entry.description)}</span>
            <span class="settings-hint"><code>${escapeHtml((entry.command || []).join(' '))}</code></span>
          </div>
          <button class="btn-secondary btn-sm" data-mcp-action data-mcp-add="${escapeHtml(entry.id)}" aria-label="Add ${escapeHtml(entry.name)}">Add</button>
        </div>
        <form class="lib-form" data-mcp-add-form="${escapeHtml(entry.id)}" novalidate hidden>
          ${(entry.placeholders || []).map((ph) => `
            <label>${escapeHtml(ph.label)} <input name="value:${escapeHtml(ph.key)}" required placeholder="${escapeHtml(ph.placeholder || '')}"></label>`).join('')}
          ${(entry.env_keys || []).map((key) => `
            <label>${escapeHtml(key)} <input name="env:${escapeHtml(key)}" type="password" autocomplete="off" placeholder="Stored encrypted, never shown back"></label>`).join('')}
          <button class="btn-primary btn-sm" type="submit">Add ${escapeHtml(entry.name)} (stays off)</button>
          <span class="settings-hint" role="status"></span>
        </form>`).join('')}</div>`;
      syncRovingTabStops(catalogueEl, '[data-mcp-action]');
      catalogueEl.querySelectorAll('input[type="password"]')
        .forEach((input) => addPasswordShowHide(input, 'secret'));
      catalogueEl.querySelectorAll('[data-mcp-add]').forEach((b) => b.addEventListener('click', () => {
        const form = catalogueEl.querySelector(`[data-mcp-add-form="${CSS.escape(b.dataset.mcpAdd)}"]`);
        if (form) form.hidden = !form.hidden;
      }));
      catalogueEl.querySelectorAll('[data-mcp-add-form]').forEach((form) => form.addEventListener('submit', async (ev) => {
        ev.preventDefault();
        const submitBtn = form.querySelector('[type="submit"]');
        if (submitBtn?.disabled) return;
        const values = {}; const env = {};
        for (const [k, v] of new FormData(form).entries()) {
          if (k.startsWith('value:')) values[k.slice(6)] = v;
          if (k.startsWith('env:') && v) env[k.slice(4)] = v;
        }
        const status = form.querySelector('[role="status"]');
        const blank = [...form.querySelectorAll('input[required]')]
          .find((input) => !input.value.trim());
        if (blank) {
          status.textContent = 'Fill in every field first.';
          markInvalid(blank);
          return;
        }
        if (submitBtn) submitBtn.disabled = true;
        try {
          await mcpJson(apiPost('/mcp-servers/from-catalogue', {
            catalogue_id: form.dataset.mcpAddForm, values, env,
          }));
          // Clear typed keys/secrets; reopening must not show them.
          form.reset();
          form.hidden = true;
          showToast({ type: 'success', title: 'Added — approve it above to connect' });
          refreshMine();
        } catch (err) {
          status.textContent = err?.message || String(err);
        } finally {
          if (submitBtn) submitBtn.disabled = false;
        }
      }));
    } catch (err) {
      catalogueEl.innerHTML = `<p class="settings-hint" role="alert">Could not load the catalogue: ${escapeHtml(err?.message || String(err))}</p>
        <button class="btn-secondary btn-sm" type="button" data-mcp-cat-retry>Try again</button>`;
      catalogueEl.querySelector('[data-mcp-cat-retry]')?.addEventListener('click', refreshCatalogue);
    }
  }

  const custom = wrap.querySelector('[data-mcp-custom]');
  const syncTransportRows = () => {
    const http = custom.querySelector('[name="transport"]').value === 'http';
    custom.querySelector('[data-mcp-command-row]').hidden = http;
    custom.querySelector('[data-mcp-url-row]').hidden = !http;
  };
  custom?.querySelector('[name="transport"]')?.addEventListener('change', syncTransportRows);
  custom?.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const submitBtn = custom.querySelector('[type="submit"]');
    if (submitBtn?.disabled) return;
    const fd = new FormData(custom);
    const status = custom.querySelector('[data-mcp-custom-status]');
    const transport = fd.get('transport');
    const nameInput = custom.querySelector('[name="name"]');
    const commandInput = custom.querySelector('[name="command"]');
    const urlInput = custom.querySelector('[name="url"]');
    const missing = !String(fd.get('name') || '').trim() ? nameInput
      : transport === 'http'
        ? (!String(fd.get('url') || '').trim() ? urlInput : null)
        : (!String(fd.get('command') || '').trim() ? commandInput : null);
    if (missing) {
      status.textContent = transport === 'http' && missing === urlInput
        ? 'Type the server address first.'
        : missing === commandInput ? 'Type the command first.' : 'Give the server a name first.';
      markInvalid(missing);
      return;
    }
    const body = { name: String(fd.get('name')).trim(), transport, env: {} };
    if (transport === 'http') body.url = String(fd.get('url')).trim();
    else body.command = String(fd.get('command') || '').trim().split(/\s+/).filter(Boolean);
    if (submitBtn) submitBtn.disabled = true;
    try {
      await mcpJson(apiPost('/mcp-servers', body));
      status.textContent = 'Added — approve it above to connect.';
      custom.reset();
      // reset() returns transport to stdio; the rows must follow,
      // or the address field shows for a command server.
      syncTransportRows();
      refreshMine();
    } catch (err) {
      status.textContent = err?.message || String(err);
    } finally {
      if (submitBtn) submitBtn.disabled = false;
    }
  });

  refreshMine();
  refreshCatalogue();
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
      <button type="button" class="btn-secondary btn-sm" data-lib-features-link data-card-link aria-label="Settings → Features: manage ${escapeHtml(plainExtensionName(ext.name))}">Settings → Features</button>`;
  }
  return `<span class="lib-status on">Always on</span>
    <span class="settings-hint">Always available</span>`;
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

/** REF-7: a skill row in Extensions is a link to its one home (Skills),
 * never a second toggle. */
function skillListLink(ext) {
  return `<button type="button" class="btn-secondary btn-sm" data-lib-skills-link data-card-link aria-label="View in Skills: ${escapeHtml(plainExtensionName(ext.name))}">View in Skills</button>`;
}

// P14-UI7: repeated card links (View in Skills x12, Settings ->
// Features x5) are one Tab stop with arrow keys, like the switch
// list (P13-UI6) — Extensions measured 94 Tab stops before this.
function syncCardLinkTabStops(wrap, preferred) {
  const links = [...wrap.querySelectorAll('[data-card-link]')].filter((b) => !b.disabled);
  if (!links.length) return;
  const active = preferred && links.includes(preferred) ? preferred : links[0];
  links.forEach((b) => { b.tabIndex = b === active ? 0 : -1; });
  if (!wrap.dataset.cardLinkKeys) {
    wrap.dataset.cardLinkKeys = '1';
    wrap.addEventListener('keydown', (e) => {
      const current = e.target.closest?.('[data-card-link]');
      if (!current) return;
      const list = [...wrap.querySelectorAll('[data-card-link]')].filter((b) => !b.disabled);
      const index = list.indexOf(current);
      const target = e.key === 'ArrowDown' ? list[index + 1]
        : e.key === 'ArrowUp' ? list[index - 1]
        : e.key === 'Home' ? list[0]
        : e.key === 'End' ? list.at(-1)
        : null;
      if (!target) return;
      e.preventDefault();
      syncCardLinkTabStops(wrap, target);
      target.focus();
    });
    wrap.addEventListener('focusin', (e) => {
      const current = e.target.closest?.('[data-card-link]');
      if (current) syncCardLinkTabStops(wrap, current);
    });
  }
}

function renderExtensions(wrap, state) {
  const { extensions, kindFilter } = state;
  const kinds = [...new Set(extensions.map((e) => e.kind).filter(Boolean))];
  const q = (state.extQuery || '').trim().toLowerCase();
  const shown = extensions.filter((e) => (kindFilter === 'all' || e.kind === kindFilter)
    && (!q || `${e.name} ${e.kind} ${e.description || ''}`.toLowerCase().includes(q)));
  wrap.innerHTML = `
    <h3>Extensions</h3>
    <p class="settings-hint">Extra abilities Sangam can use. Switch one off and it stops being offered; nothing is deleted.</p>
    <div class="sg-toolbar">
      <input type="search" class="provider-key-input flex-1" data-ext-search
        placeholder="Search extensions…" aria-label="Search extensions"
        value="${escapeHtml(state.extQuery || '')}">
      <select id="libKindFilter" class="provider-key-input" aria-label="Filter by kind">
        ${KIND_OPTIONS.filter((k) => k === 'all' || kinds.includes(k)).map((k) =>
          `<option value="${k}"${k === kindFilter ? ' selected' : ''}>${k === 'all' ? 'All kinds' : escapeHtml(kindLabel(k))}</option>`).join('')}
      </select>
      <span class="settings-hint">${shown.length} of ${extensions.length}</span>
    </div>
    <div class="sg-card-grid">
      ${shown.map((e) => `
        <article class="sg-card">
          <div class="sg-card-head"><strong>${escapeHtml(plainExtensionName(e.name))}</strong>${kindBadge(e.kind)}</div>
          <div class="lib-exact-name">${escapeHtml(e.name)}</div>
          <p class="sg-card-text" title="${escapeHtml(e.description || '')}">${escapeHtml(e.description || 'No description.')}</p>
          <div class="sg-card-foot">
            <span class="settings-hint">Version ${escapeHtml(e.version || '?')}</span>
            ${e.kind === 'capability' ? capabilityControl(e, state) : e.kind === 'skill' ? skillListLink(e) : toggleSwitch(e)}
          </div>
        </article>`).join('')
        || '<div class="sg-empty"><p>No extensions match. Clear the search or pick another kind.</p></div>'}
    </div>`;
  const search = wrap.querySelector('[data-ext-search]');
  search?.addEventListener('input', () => {
    state.extQuery = search.value;
    const pos = search.selectionStart;
    renderExtensions(wrap, state);
    const next = wrap.querySelector('[data-ext-search]');
    next?.focus();
    next?.setSelectionRange(pos, pos);
  });
  wrap.querySelector('#libKindFilter')?.addEventListener('change', (ev) => {
    state.kindFilter = ev.target.value;
    renderExtensions(wrap, state);
  });
  wrap.querySelectorAll('[data-lib-features-link]').forEach((b) => {
    b.addEventListener('click', () => {
      import('../tabs/tabs.js').then((m) => m.showToolSection('settings', 'features')).catch(() => {});
    });
  });
  // REF-7: skill rows are links to the one Skills list, not a second set of
  // toggles (A-REF-7-1/2 — the toggle here flipped a registry flag nothing
  // enforces, and the pack toggle loaded nothing).
  wrap.querySelectorAll('[data-lib-skills-link]').forEach((b) => {
    b.addEventListener('click', () => {
      import('../tabs/tabs.js').then((m) => m.showToolSection('library', 'skills')).catch(() => {});
    });
  });
  wireToggles(wrap);
  syncCardLinkTabStops(wrap);
  refreshCapabilityStatuses(wrap, state);
  // P7-12: Tools panel (programmatic calling + OpenAPI import) lives
  // under the Extensions list — same destination, no new tab.
  const toolsHost = document.createElement('div');
  wrap.append(toolsHost);
  import('./tools.js').then((m) => {
    if (toolsHost.isConnected) m.renderToolsPanel(toolsHost);
  }).catch(() => {
    if (toolsHost.isConnected) toolsHost.innerHTML = '<p class="settings-hint" role="alert">Tool servers could not load. Reload Sangam to try again.</p>';
  });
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

// P45-UI38: malformed rows render plainly instead of crashing the
// list or reading "undefined" (body.slice / tags.join on bad rows).
function normalizePrompts(raw) {
  if (!Array.isArray(raw)) return null;
  return raw.filter((p) => p && p.id != null).map((p) => ({
    ...p,
    id: String(p.id),
    title: String(p.title || '(untitled prompt)'),
    body: String(p.body || ''),
    category: String(p.category || 'general'),
    tags: Array.isArray(p.tags) ? p.tags.map(String) : [],
    variables: Array.isArray(p.variables)
      ? p.variables.filter((v) => v && v.name != null).map((v) => ({ name: String(v.name) }))
      : [],
    use_count: Number(p.use_count) || 0,
  }));
}

function normalizeCatalogueEntries(raw) {
  if (!Array.isArray(raw)) return null;
  return raw.filter((e) => e && typeof e === 'object').map((e) => ({
    name: String(e.name || '(unnamed entry)'),
    kind: String(e.kind || 'reference_note'),
    description: String(e.description || ''),
    risk: String(e.risk || 'Not recorded.'),
    sangam_equivalent: e.sangam_equivalent ? String(e.sangam_equivalent) : '',
  }));
}

function normalizeToolCatalog(raw) {
  if (!Array.isArray(raw)) return null;
  return raw.filter((t) => t && typeof t === 'object').map((t) => ({
    name: String(t.name || '(unnamed tool)'),
    category: String(t.category || 'general'),
    description: String(t.description || ''),
    inputs: Array.isArray(t.inputs) ? t.inputs.map(String) : [],
    read_only: Boolean(t.read_only),
    safety_level: String(t.safety_level || 'unknown'),
    cost_tier: String(t.cost_tier || 'unknown'),
    limitations: t.limitations ? String(t.limitations) : '',
  }));
}

async function loadMyPrompts(container) {
  if (!container) return;
  const state = { q: '', category: '', editing: null };
  const knownCategories = new Set();
  let promptsSeq = 0;
  // FIX6: keep the "My prompts" heading (the loader used to
  // replace it, so the section lost its name and shrank 29px).
  container.innerHTML = `
    <h3>My prompts</h3>
    <div class="lib-prompt-controls">
      <input type="search" class="provider-key-input" data-prompt-search placeholder="Search my prompts…" aria-label="Search my prompts">
      <select class="provider-key-input" data-prompt-category aria-label="Filter by category">
        <option value="">All categories</option>
      </select>
      <button type="button" class="btn-primary btn-sm" data-prompt-new>New prompt</button>
    </div>
    <form class="hub-form" data-prompt-form novalidate hidden>
      <h4 data-prompt-form-title>New prompt</h4>
      <label>Title<input type="text" name="title" required maxlength="200" class="provider-key-input"></label>
      <label>Category<input type="text" name="category" maxlength="64" class="provider-key-input" placeholder="general"></label>
      <label>Tags (comma-separated)<input type="text" name="tags" class="provider-key-input" placeholder="review, code"></label>
      <label>Prompt<textarea name="body" rows="4" required class="provider-key-input" placeholder="Use {{variable}} or {{variable=default}} — you will be asked to fill them in when you use the prompt."></textarea></label>
      <div class="hub-form-actions">
        <button type="submit" class="btn-primary btn-sm">Save prompt</button>
        <button type="button" class="btn-secondary btn-sm" data-prompt-cancel>Cancel</button>
      </div>
    </form>
    <div class="lib-grid" data-prompt-list>${skeletonCards(rememberedCount('my-prompts', 0), 'Loading your prompts…')}</div>`;

  const search = container.querySelector('[data-prompt-search]');
  const categorySel = container.querySelector('[data-prompt-category]');
  const list = container.querySelector('[data-prompt-list]');
  const form = container.querySelector('[data-prompt-form]');
  // RW-E: dirty means changed from how the form opened — an
  // unchanged Edit used to ask "discard?" on Cancel because its
  // fields were non-empty. Baseline is set on every open.
  const formWords = () => [...form.elements].map((el) => el.value || '').join('\u0000');
  let formBaseline = formWords();
  const formDirty = () => !form.hidden && formWords() !== formBaseline;
  // P45-UI38: Cancel discarded typed words with no question, and
  // words typed while the question was open were discarded under
  // the first answer. One helper for New/Edit/Cancel, re-checked.
  async function confirmDiscardPromptForm() {
    if (!formDirty()) return true;
    const asked = formWords();
    const approved = await showConfirmDialog({
      title: 'Discard the prompt you are writing?',
      message: 'The unsaved words in the form will be lost.',
      confirmLabel: 'Discard',
    });
    if (!approved) return false;
    if (formWords() !== asked) {
      showToast({ type: 'info', title: 'Kept your newer words', message: 'You typed more while the question was open, so nothing was discarded.' });
      return false;
    }
    return true;
  }

  // RW-E: phone Back is the prompt form's Cancel (the RV-E
  // automations pattern) instead of switching tab underneath and
  // leaving the form open unseen (measured 390px: Back from a
  // dirty New prompt landed on Work). A form already navigated
  // away from does not swallow Back. Manual closes disarm, focus
  // returns to New prompt, and a save in flight refuses Back.
  const newPromptBtn = container.querySelector('[data-prompt-new]');
  function closePromptForm() {
    popOverlayHistory(closePromptForBack);
    form.hidden = true;
    form.reset();
    state.editing = null;
    formBaseline = formWords();
    if (form.contains(document.activeElement)
        || document.activeElement === document.body) {
      newPromptBtn?.focus();
    }
  }
  async function closePromptForBack() {
    if (form.hidden) return;
    if (!form.offsetParent) { history.back(); return; }
    const submitBtn = form.querySelector('[type="submit"]');
    if (submitBtn?.disabled) { pushOverlayHistory(closePromptForBack); return; }
    if (await confirmDiscardPromptForm()) closePromptForm();
    else if (!form.hidden) pushOverlayHistory(closePromptForBack);
  }
  function openPromptForm() {
    form.hidden = false;
    formBaseline = formWords();
    pushOverlayHistory(closePromptForBack);
    form.elements.title.focus();
  }

  async function refresh() {
    const seq = ++promptsSeq;
    try {
      const params = new URLSearchParams();
      if (state.q) params.set('q', state.q);
      if (state.category) params.set('category', state.category);
      const query = params.toString();
      const data = await (await apiGet(`/prompts${query ? `?${query}` : ''}`)).json();
      if (seq !== promptsSeq) return;
      const prompts = normalizePrompts(data.prompts);
      if (!prompts) throw new Error('The prompt list came back unreadable.');
      // Categories accumulate: rebuilding from the filtered list
      // made every other category vanish once one was picked.
      for (const p of prompts) knownCategories.add(p.category || 'general');
      const categories = [...knownCategories].sort();
      const current = state.category;
      categorySel.replaceChildren(
        new Option('All categories', ''),
        ...categories.map((c) => new Option(c, c)),
      );
      categorySel.value = current;
      if (!state.q && !state.category) rememberCount('my-prompts', Math.min(prompts.length, 9));
      if (!prompts.length) {
        list.innerHTML = (state.q || state.category)
          ? '<p class="settings-hint">No prompts match that search or category. Clear them to see all your prompts.</p>'
          : '<p class="settings-hint">No saved prompts yet — save one from Chat or create one here.</p>';
        return;
      }
      list.innerHTML = prompts.map((p) => `
        <div class="lib-card" data-id="${escapeHtml(p.id)}">
          <div class="lib-card-head">
            <strong>${escapeHtml(p.title)}</strong>
            <span class="lib-kind">${escapeHtml(p.category || 'general')}</span>
          </div>
          <pre class="lib-template-body">${escapeHtml(p.body.slice(0, 160))}${p.body.length > 160 ? '…' : ''}</pre>
          <div class="lib-card-meta settings-hint">Used ${Number(p.use_count || 0)}×${(p.tags || []).length ? ` · ${escapeHtml(p.tags.join(', '))}` : ''}${(p.variables || []).length ? ` · variables: ${escapeHtml(p.variables.map((v) => v.name).join(', '))}` : ''}</div>
          <div class="lib-card-foot">
            <button class="btn-secondary btn-sm" data-prompt-use data-prompt-action aria-label="Use in chat: prompt ${escapeHtml(p.title)}">Use in chat</button>
            <button class="btn-secondary btn-sm" data-prompt-copy data-prompt-action aria-label="Copy prompt ${escapeHtml(p.title)}">Copy</button>
            <button class="btn-secondary btn-sm" data-prompt-edit data-prompt-action aria-label="Edit prompt ${escapeHtml(p.title)}">Edit</button>
            <button class="btn-secondary btn-sm hub-danger" data-prompt-del data-prompt-action title="Delete prompt" aria-label="Delete prompt ${escapeHtml(p.title)}"><i class="fa-solid fa-trash" aria-hidden="true"></i></button>
          </div>
        </div>`).join('');
      syncRovingTabStops(list, '[data-prompt-action]');
      list.querySelectorAll('.lib-card').forEach((card) => {
        const prompt = prompts.find((x) => x.id === card.dataset.id);
        if (!prompt) return;
        card.querySelector('[data-prompt-use]')?.addEventListener('click', async (event) => {
          const btn = event.currentTarget;
          if (btn.disabled) return;
          btn.disabled = true;
          try {
            // FIX42-E: list rows are previews; load the whole
            // prompt before filling variables (a preview would
            // miss variables past char 160).
            const whole = await (await apiGet(
              `/prompts/${encodeURIComponent(prompt.id)}`)).json();
            // P7-11: fill {{variables}} first; cancel = no use counted.
            const values = await fillPromptVariables(whole.title, whole.body);
            if (values === null) return;
            const used = await (await apiPost(
              `/prompts/${encodeURIComponent(prompt.id)}/use`, { values })).json();
            const tabs = await import('../tabs/tabs.js');
            tabs.switchTab('main');
            const chat = await import('../chat/chat.js');
            await chat.startNewChatWithText(used.body);
          } catch (err) {
            showToast({ type: 'error', title: 'Could not open chat', message: err?.message });
          } finally { btn.disabled = false; }
        });
        card.querySelector('[data-prompt-copy]')?.addEventListener('click', async () => {
          try {
            // FIX42-E: copy the whole prompt, never the preview.
            const whole = await (await apiGet(
              `/prompts/${encodeURIComponent(prompt.id)}`)).json();
            await copyTextToClipboard(whole.body);
            showToast({ type: 'success', title: `Copied: ${prompt.title}` });
          } catch {
            showToast({ type: 'error', title: 'Copy failed' });
          }
        });
        card.querySelector('[data-prompt-edit]')?.addEventListener('click', async () => {
          if (state.editing?.id !== prompt.id && !await confirmDiscardPromptForm()) return;
          // FIX42-E: edit the whole prompt, never the preview —
          // saving a preview would silently cut the prompt.
          let whole;
          try {
            whole = await (await apiGet(
              `/prompts/${encodeURIComponent(prompt.id)}`)).json();
          } catch (err) {
            showToast({ type: 'error', title: 'Could not open prompt', message: err?.message });
            return;
          }
          state.editing = whole;
          form.querySelector('[data-prompt-form-title]').textContent = 'Edit prompt';
          form.elements.title.value = whole.title;
          form.elements.category.value = whole.category || '';
          form.elements.tags.value = (whole.tags || []).join(', ');
          form.elements.body.value = whole.body;
          openPromptForm();
        });
        card.querySelector('[data-prompt-del]')?.addEventListener('click', async (event) => {
          const btn = event.currentTarget;
          if (btn.disabled) return;
          btn.disabled = true;
          const approvedDelete = await showConfirmDialog({
            title: `Delete prompt "${prompt.title}"?`,
            message: 'This prompt will be permanently removed.',
            confirmLabel: 'Delete',
          });
          if (!approvedDelete) { btn.disabled = false; return; }
          try {
            await apiDelete(`/prompts/${encodeURIComponent(prompt.id)}`);
            showToast({ type: 'success', title: 'Prompt deleted' });
            await refresh();
          } catch (err) {
            btn.disabled = false;
            showToast({ type: 'error', title: 'Delete failed', message: err?.message });
          }
        });
      });
    } catch (err) {
      if (seq !== promptsSeq) return;
      // P45-UI38: shown prompt cards stay, labelled, on a failed
      // refresh/search; only a first failure replaces the list.
      // P15-UI8: an error state needs a way forward, not just words.
      const shown = list.querySelector('.lib-card');
      const note = `<p class="settings-hint" role="alert" data-prompt-stale>Could not load prompts: ${escapeHtml(err?.message || err)}${shown ? ' — the prompts below are from before and may be out of date.' : ''}</p>
        <p><button class="btn-secondary btn-sm" type="button" data-prompt-retry>Try again</button></p>`;
      if (shown) {
        list.querySelector('[data-prompt-stale]')?.remove();
        list.querySelector('[data-prompt-retry]')?.closest('p')?.remove();
        list.insertAdjacentHTML('afterbegin', note);
      } else {
        list.innerHTML = note;
      }
      list.querySelector('[data-prompt-retry]')?.addEventListener('click', () => { void refresh(); });
    }
  }

  // FIX42-E: debounce — every keystroke used to refetch the
  // whole prompt list.
  let promptSearchTimer = 0;
  search.addEventListener('input', () => {
    state.q = search.value.trim();
    window.clearTimeout(promptSearchTimer);
    promptSearchTimer = window.setTimeout(() => { void refresh(); }, 250);
  });
  categorySel.addEventListener('change', () => {
    state.category = categorySel.value;
    void refresh();
  });
  container.querySelector('[data-prompt-new]')?.addEventListener('click', async () => {
    if (!await confirmDiscardPromptForm()) return;
    state.editing = null;
    form.querySelector('[data-prompt-form-title]').textContent = 'New prompt';
    form.reset();
    openPromptForm();
  });
  container.querySelector('[data-prompt-cancel]')?.addEventListener('click', async () => {
    if (!await confirmDiscardPromptForm()) return;
    closePromptForm();
  });
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const submitBtn = form.querySelector('[type="submit"]');
    if (submitBtn?.disabled) return;
    const fd = new FormData(form);
    const payload = {
      title: (fd.get('title') || '').trim(),
      body: fd.get('body') || '',
      category: (fd.get('category') || '').trim() || 'general',
      tags: String(fd.get('tags') || '').split(',').map((t) => t.trim()).filter(Boolean),
    };
    if (!payload.title || !payload.body.trim()) {
      showToast({ type: 'error', title: 'Title and prompt text are required' });
      if (!payload.title) markInvalid(form.elements.title);
      else markInvalid(form.elements.body);
      return;
    }
    if (submitBtn) submitBtn.disabled = true;
    try {
      if (state.editing) {
        await apiPut(`/prompts/${encodeURIComponent(state.editing.id)}`, payload);
        showToast({ type: 'success', title: 'Prompt updated' });
      } else {
        await apiPost('/prompts', payload);
        showToast({ type: 'success', title: 'Prompt saved' });
      }
      closePromptForm();
      await refresh();
    } catch (err) {
      showToast({ type: 'error', title: 'Save failed', message: err?.message });
    } finally {
      if (submitBtn) submitBtn.disabled = false;
    }
  });
  await refresh();
}

// D-TAB-4: Reference catalogue, moved here from Knowledge
// (knowledge.js loadCatalogue). Same endpoint
// (GET /api/knowledge/catalogue), same row shape — only the home changed:
// these are reference entries for MCP servers and AI app patterns, with
// risk notes and the Sangam feature that already covers each pattern.
// Entries are reference only — they never install themselves.
function renderReference(wrap, state) {
  wrap.innerHTML = `
    <h3>Reference catalogue</h3>
    <p class="settings-hint">Extra tool servers and AI patterns other people use, with risk notes and what Sangam already does instead. Reference only — nothing installs.</p>
    <div class="sg-toolbar">
      <input type="search" class="provider-key-input flex-1" data-ref-q
        placeholder="Search the catalogue…" aria-label="Catalogue search">
      <span class="sg-segmented" role="group" aria-label="Catalogue kind">
        <button type="button" class="sg-segment" data-ref-kind="all" aria-pressed="true" aria-label="Catalogue kind: All">All</button>
        <button type="button" class="sg-segment" data-ref-kind="mcp_server" aria-pressed="false" aria-label="Catalogue kind: Tool servers">Tool servers</button>
        <button type="button" class="sg-segment" data-ref-kind="llm_pattern" aria-pressed="false" aria-label="Catalogue kind: AI patterns">AI patterns</button>
        <button type="button" class="sg-segment" data-ref-kind="reference_note" aria-pressed="false" aria-label="Catalogue kind: Notes">Notes</button>
      </span>
    </div>
    <div class="sg-card-grid" data-ref-list></div>`;
  const list = wrap.querySelector('[data-ref-list]');
  const input = wrap.querySelector('[data-ref-q]');
  let kind = 'all';
  let items = [];
  let emptyState = '';
  const draw = () => {
    const shown = items.filter((e) => kind === 'all' || e.kind === kind);
    if (!shown.length) {
      list.innerHTML = `<div class="sg-empty"><p>${escapeHtml(emptyState || 'No catalogue entries match.')}</p></div>`;
      return;
    }
    list.innerHTML = shown.map((e) => `
      <article class="sg-card">
        <div class="sg-card-head"><strong>${escapeHtml(e.name)}</strong>
          <span class="kn-chip">${escapeHtml({ mcp_server: 'Tool server', llm_pattern: 'AI pattern', reference_note: 'Note' }[e.kind] || e.kind)}</span></div>
        <p class="sg-card-text" title="${escapeHtml(e.description)}">${escapeHtml(e.description)}</p>
        <dl class="sg-card-meta">
          <dt>Risk</dt><dd>${escapeHtml(e.risk)}</dd>
          ${e.sangam_equivalent ? `<dt>In Sangam</dt><dd>${escapeHtml(e.sangam_equivalent)}</dd>` : ''}
        </dl>
      </article>`).join('');
  };
  let timer = null;
  let catalogueSeq = 0;
  let loadedOnce = false;
  const load = async () => {
    const seq = ++catalogueSeq;
    const q = input.value.trim();
    // P45-UI38: shown entries stay while reloading; blanking to
    // Loading then failing read as an empty catalogue.
    if (!loadedOnce) list.innerHTML = '<p class="settings-hint" role="status">Loading the catalogue…</p>';
    try {
      const data = await (await apiFetch(`/knowledge/catalogue?q=${encodeURIComponent(q)}`)).json();
      if (!wrap.isConnected || seq !== catalogueSeq) return;
      const entries = normalizeCatalogueEntries(data.entries);
      if (!entries) throw new Error('unreadable catalogue');
      items = entries;
      emptyState = String(data.empty_state || '');
      loadedOnce = true;
      draw();
    } catch {
      if (!wrap.isConnected || seq !== catalogueSeq) return;
      const note = `<p class="settings-hint" role="alert" data-ref-stale>Could not load the catalogue just now.${loadedOnce ? ' The entries below are from before and may be out of date.' : ''}
        <button type="button" class="btn-secondary btn-sm" data-ref-retry>Try again</button></p>`;
      if (loadedOnce) {
        list.querySelector('[data-ref-stale]')?.remove();
        list.insertAdjacentHTML('afterbegin', note);
      } else {
        list.innerHTML = note;
      }
      list.querySelector('[data-ref-retry]')?.addEventListener('click', load);
    }
  };
  input.addEventListener('input', () => {
    clearTimeout(timer);
    timer = setTimeout(load, 250);
  });
  wrap.querySelectorAll('[data-ref-kind]').forEach((btn) => {
    btn.addEventListener('click', () => {
      kind = btn.dataset.refKind;
      wrap.querySelectorAll('[data-ref-kind]').forEach((b) =>
        b.setAttribute('aria-pressed', String(b === btn)));
      draw();
    });
  });
  void load();
  renderToolCatalog(wrap);
}

/** P3-73: generated tool catalog — built on read from the live tool
 * registry + result schemas + agent contracts/prompts, so it cannot
 * rot. Fingerprint shown so change is visible. */
function renderToolCatalog(wrap) {
  const section = document.createElement('div');
  section.className = 'lib-section';
  section.innerHTML = `
    <h3>Tool catalog</h3>
    <p class="settings-hint" data-catalog-meta role="status">Loading the catalogue…</p>
    <div class="kn-mem-controls">
      <input type="search" enterkeyhint="search" class="provider-key-input flex-1" data-catalog-q
        placeholder="Search tools…" aria-label="Tool catalog search">
    </div>
    <div class="sg-card-grid" data-catalog-list></div>
    <p class="settings-hint" data-fixtures-meta></p>`;
  wrap.appendChild(section);
  const list = section.querySelector('[data-catalog-list]');
  const meta = section.querySelector('[data-catalog-meta]');
  const input = section.querySelector('[data-catalog-q]');
  let tools = [];
  let catalogLoaded = false;
  const draw = () => {
    if (!catalogLoaded) {
      list.innerHTML = '<p class="settings-hint" role="status">Loading the catalogue…</p>';
      return;
    }
    const q = input.value.trim().toLowerCase();
    const shown = tools.filter((tool) => !q
      || `${tool.name} ${tool.description} ${tool.category}`.toLowerCase().includes(q));
    list.innerHTML = shown.length ? shown.map((tool) => `
      <article class="sg-card">
        <div class="sg-card-head"><strong>${escapeHtml(tool.name)}</strong>
          <span class="kn-chip">${escapeHtml(tool.category)}</span></div>
        <p class="sg-card-text" title="${escapeHtml(tool.description)}">${escapeHtml(tool.description)}</p>
        <dl class="sg-card-meta">
          <dt>Inputs</dt><dd>${escapeHtml((tool.inputs || []).join(', ') || 'none')}</dd>
          <dt>Access</dt><dd>${tool.read_only ? 'read-only' : 'writes'} · safety ${escapeHtml(tool.safety_level)} · cost ${escapeHtml(tool.cost_tier)}</dd>
          ${tool.limitations ? `<dt>Limits</dt><dd>${escapeHtml(tool.limitations)}</dd>` : ''}
        </dl>
      </article>`).join('')
      : '<p class="settings-hint">No tools match.</p>';
  };
  input.addEventListener('input', draw);
  const loadCatalog = async () => {
    try {
      const data = await (await apiFetch('/library/tool-catalog')).json();
      if (!wrap.isConnected) return;
      const normalized = normalizeToolCatalog(data.tools);
      if (!normalized) throw new Error('unreadable tool catalog');
      tools = normalized;
      catalogLoaded = true;
      meta.textContent = `${Number(data.tool_count) || tools.length} tools from the live registry · ${(Array.isArray(data.contracts) ? data.contracts : []).length} agent contracts.`;
      draw();
    } catch {
      if (!wrap.isConnected) return;
      // P45-UI38: shown tools stay, labelled, on a failed reload.
      meta.innerHTML = `<span data-catalog-stale>Could not load the tool catalog just now.${catalogLoaded ? ' The tools below are from before and may be out of date.' : ''}</span>
        <button type="button" class="btn-secondary btn-sm" data-catalog-retry>Try again</button>`;
      meta.querySelector('[data-catalog-retry]')?.addEventListener('click', loadCatalog);
    }
  };
  void (async () => {
    await loadCatalog();
    try {
      const fx = await (await apiFetch('/library/practice-fixtures')).json();
      if (!wrap.isConnected) return;
      section.querySelector('[data-fixtures-meta]').textContent =
        `Practice fixtures from recorded verified sessions: ${fx.fixture_count ?? (fx.fixtures || []).length}`
        + ((fx.skipped || []).length ? ` (${plural(fx.skipped.length, 'recording')} skipped)` : '');
    } catch { /* fixtures line is best-effort */ }
  })();
}

function renderTemplates(wrap) {
  // UI-simplify: "Use in chat" reuses chat.js startNewChatWithText
  // (new chat, composer prefilled, not sent); Copy stays as well.
  const card = (t) => `
    <div class="lib-card">
      <div class="lib-card-head">
        <strong>${escapeHtml(t.name)}</strong>
        ${t.icon ? `<i class="fa-solid ${t.icon}" aria-hidden="true"></i>` : ''}
      </div>
      <pre class="lib-template-body">${escapeHtml(t.body.slice(0, 160))}${t.body.length > 160 ? '…' : ''}</pre>
      <div class="lib-card-foot">
        <button class="btn-secondary btn-sm" data-copy-tpl="${escapeHtml(t.name)}" data-tpl-action aria-label="Copy template ${escapeHtml(t.name)}">
          <i class="fa-regular fa-copy" aria-hidden="true"></i> Copy
        </button>
        <button class="btn-secondary btn-sm" data-use-tpl="${escapeHtml(t.name)}" data-tpl-action aria-label="Use in chat: template ${escapeHtml(t.name)}">
          <i class="fa-regular fa-comment" aria-hidden="true"></i> Use in chat
        </button>
      </div>
    </div>`;
  wrap.innerHTML = `
    <div class="lib-section" id="libMyPrompts"><h3>My prompts</h3><div class="loading" role="status">Loading your prompts…</div></div>
    <div class="lib-section"><h3>Document templates</h3>
      <div class="lib-grid">${ARTIFACT_TEMPLATES.map(card).join('')}</div></div>
    <div class="lib-section"><h3>Prompt templates</h3>
      <div class="lib-grid">${PROMPT_TEMPLATES.map(card).join('')}</div></div>`;
  loadMyPrompts(wrap.querySelector('#libMyPrompts'));
  syncRovingTabStops(wrap, '[data-tpl-action]');
  const all = [...ARTIFACT_TEMPLATES, ...PROMPT_TEMPLATES];
  wrap.querySelectorAll('[data-use-tpl]').forEach((b) => {
    b.addEventListener('click', async () => {
      const t = all.find((x) => x.name === b.dataset.useTpl);
      if (!t) return;
      try {
        const values = await fillPromptVariables(t.name, t.body);
        if (values === null) return;
        const { text } = renderPromptVariables(t.body, values);
        const tabs = await import('../tabs/tabs.js');
        tabs.switchTab('main');
        const chat = await import('../chat/chat.js');
        await chat.startNewChatWithText(text);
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
        await copyTextToClipboard(t.body);
        showToast({ type: 'success', title: `Copied: ${t.name}` });
      } catch {
        showToast({ type: 'error', title: 'Copy failed' });
      }
    });
  });
}
