/** Lightweight launchers. Only a tool's own tab loads its renderer. */
import { catalogSearch } from '../../shared/catalog_search.js';
import { apiFetch } from '../../shared/http.js';
import { escapeHtml } from '../../shared/utils.js';
import { FEATURES, GROUP_LABELS, loadFeatureDescriptions, resolveFeature } from './features.js';
import { getOpenWorkspaceTabs, showTool, whenSectionReady } from './tabs.js';

const groups = {
  create: [
    ['Documents & data', 'documents', 'writing', 'data'],
    ['Visuals', 'image', 'design', 'poster'],
    ['Visual planning', 'diagrams', 'motion'],
    ['Audio & video', 'voice', 'media', 'studio'],
  ],
  work: [
    ['Organize', 'tasks', 'calendar', 'email', 'artifacts'],
    ['Build', 'code', 'spec', 'engineering', 'devqa', 'security'],
    ['Agents & models', 'agents', 'teams', 'compare', 'prompts', 'approvals'],
    ['Automate', 'workflows', 'automations', 'night', 'activity', 'history'],
  ],
};

const guideActions = {
  async save(payload) {
    const response = await apiFetch('/goals', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const { id } = await response.json();
    if (typeof id !== 'string' || !id) throw new Error('Missing goal ID');
    return id;
  },
  open(id, title) {
    whenSectionReady(showTool('work.tasks'), mount => {
      const view = mount.querySelector('.hub-tasks');
      if (!view) return false;
      view.dispatchEvent(new CustomEvent('sangam:open-goal', { detail: { id, title } }));
      return true;
    });
  },
};

async function renderDirectory(host, dest) {
  await loadFeatureDescriptions();
  if (!host.isConnected) return;
  const title = GROUP_LABELS[dest];
  const tools = new Map(FEATURES.filter(f => f.dest === dest).map(f => [f.id, f]));
  const sections = groups[dest].map(([heading, ...ids]) => {
    const entries = ids.map(id => tools.get(`${dest}.${id}`)).filter(Boolean);
    for (const entry of entries) tools.delete(entry.id);
    return [heading, entries];
  });
  if (tools.size) sections.push(['Other tools', [...tools.values()]]);
  host.innerHTML = `
    <div class="tool-directory">
      <header>
        <div class="directory-title">
          <h2>${title} tools</h2>
          <button type="button" class="btn-secondary btn-sm" data-guides aria-expanded="false"
            aria-controls="guides-${dest}"><i class="fa-solid fa-book-open" aria-hidden="true"></i>Task guides</button>
        </div>
        <label class="directory-search">
          <i class="fa-solid fa-magnifying-glass" aria-hidden="true"></i>
          <input type="search" autocomplete="off" name="filter-${dest}" aria-label="Search ${title} tools"
            placeholder="Find a tool…" spellcheck="false" enterkeyhint="search">
        </label>
      </header>
      <div class="directory-guides" id="guides-${dest}" hidden></div>
      <p role="status" class="sr-only"></p>
      <div class="directory-groups">
        ${sections.map(([heading, entries]) => `
          <section aria-label="${escapeHtml(heading)}">
            <h3>${escapeHtml(heading)}</h3>
            ${entries.map(f => `
              <button type="button" data-open-tool="${f.id}" aria-label="${escapeHtml(f.title)}"
                aria-describedby="about-${f.id}">
                <i aria-hidden="true" class="fa-solid ${f.icon}"></i>
                <span><strong>${escapeHtml(f.title)}</strong>
                  <span id="about-${f.id}">${escapeHtml(f.desc || '')}</span></span>
                <i class="fa-solid fa-arrow-right" aria-hidden="true"></i>
              </button>`).join('')}
          </section>`).join('')}
      </div>
      <div class="directory-empty" hidden>
        <p>No matching tools</p>
        <button type="button" class="btn-secondary">Clear search</button>
      </div>
    </div>`;
  const toggle = host.querySelector('[data-guides]');
  const panel = host.querySelector('.directory-guides');
  let guidesLoaded = false;
  const expand = open => {
    toggle.setAttribute('aria-expanded', String(open));
    panel.hidden = !open;
  };
  const focusGuide = event => {
    if (event.detail === 0 && !panel.hidden && document.activeElement === toggle) {
      panel.querySelector('select')?.focus();
    }
  };
  toggle.addEventListener('click', async event => {
    expand(panel.hidden);
    if (panel.hidden || panel.hasAttribute('aria-busy')) return;
    if (guidesLoaded) return focusGuide(event);
    panel.setAttribute('aria-busy', 'true');
    panel.textContent = 'Loading guides…';
    try {
      const [{ guides }, { mountTaskGuides }] = await Promise.all([
        import('./guides.js'), import('../../shared/task_guides.js'),
      ]);
      if (!panel.isConnected) return;
      panel.replaceChildren();
      mountTaskGuides(panel, guides[dest], id => resolveFeature(id).title, showTool, guideActions);
      guidesLoaded = true;
      focusGuide(event);
    } catch {
      panel.textContent = 'Could not load task guides. Close and reopen to retry.';
    } finally {
      panel.removeAttribute('aria-busy');
    }
  });
  panel.addEventListener('keydown', event => {
    if (event.key !== 'Escape' || event.isComposing) return;
    event.stopPropagation();
    expand(false);
    toggle.focus();
  });
  const search = host.querySelector('input[type="search"]');
  const empty = host.querySelector('.directory-empty');
  const status = host.querySelector('[role="status"]');
  const rows = [...host.querySelectorAll('[data-open-tool]')];
  const searchTools = catalogSearch(rows, row => {
    const tool = resolveFeature(row.dataset.openTool);
    return [tool.title, row.closest('section').getAttribute('aria-label'), tool.desc, tool.keywords];
  }, true);
  let shown = rows;
  const filter = () => {
    if (!panel.hidden) expand(false);
    shown = searchTools(search.value);
    const count = shown.length;
    const matches = new Set(shown);
    for (const row of rows) row.hidden = !matches.has(row);
    for (const group of host.querySelectorAll('section')) {
      group.hidden = !group.querySelector('button:not([hidden])');
    }
    empty.hidden = count > 0;
    status.textContent = count ? `${count} ${count === 1 ? 'tool' : 'tools'}` : 'No matching tools';
  };
  function clear() {
    search.value = '';
    filter();
    search.focus();
  }
  search.addEventListener('input', filter);
  search.addEventListener('keydown', event => {
    if (event.isComposing) return;
    const first = shown[0];
    if (event.key === 'Escape' && search.value) {
      event.preventDefault();
      event.stopPropagation();
      clear();
    } else if (event.key === 'ArrowUp') {
      event.preventDefault();
      shown.at(-1)?.focus();
    } else if (event.key === 'ArrowDown' || event.key === 'Enter') {
      event.preventDefault();
      if (event.key === 'Enter') first?.click();
      else first?.focus();
    }
  });
  host.querySelector('.directory-groups').addEventListener('keydown', event => {
    const row = event.target.closest('[data-open-tool]');
    if (!row || event.isComposing || event.altKey || event.metaKey || event.ctrlKey) return;
    const index = shown.indexOf(row);
    if (event.key === 'Escape') {
      event.stopPropagation();
      search.focus();
    } else if (event.key === 'ArrowDown') (shown[index + 1] || search).focus();
    else if (event.key === 'ArrowUp') (shown[index - 1] || search).focus();
    else if (event.key === 'Home') shown[0]?.focus();
    else if (event.key === 'End') shown.at(-1)?.focus();
    else return;
    event.preventDefault();
  });
  empty.querySelector('button').addEventListener('click', clear);
  for (const row of rows) row.addEventListener('click', () => showTool(row.dataset.openTool));
  const syncOpen = () => {
    if (host.classList.contains('hidden')) return;
    const open = new Set(getOpenWorkspaceTabs().map(tab => tab.id));
    for (const row of rows) {
      const opened = open.has(`feat-${row.dataset.openTool}`);
      row.toggleAttribute('data-open', opened);
      row.title = opened ? 'Switch to open tab' : 'Open in a new tab';
    }
  };
  syncOpen();
  document.addEventListener('sangam:workspace-visibility-changed', syncOpen);
  return () => document.removeEventListener('sangam:workspace-visibility-changed', syncOpen);
}

export const renderCreateHub = host => renderDirectory(host, 'create');
export const renderWorkPage = host => renderDirectory(host, 'work');
