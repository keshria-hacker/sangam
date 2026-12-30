/** Lightweight launchers. Only a tool's own tab loads its renderer. */
import { escapeHtml } from '../../shared/utils.js';
import { FEATURES, GROUP_LABELS, loadFeatureDescriptions } from './features.js';
import { getOpenWorkspaceTabs, showTool } from './tabs.js';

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
        <h2>${title} tools</h2>
        <label class="directory-search">
          <i class="fa-solid fa-magnifying-glass" aria-hidden="true"></i>
          <input type="search" autocomplete="off" name="filter-${dest}" aria-label="Search ${title} tools"
            placeholder="Find a tool…" spellcheck="false" enterkeyhint="search">
        </label>
      </header>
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
  const search = host.querySelector('input');
  const empty = host.querySelector('.directory-empty');
  const status = host.querySelector('[role="status"]');
  const rows = [...host.querySelectorAll('[data-open-tool]')];
  const searchable = new Map(sections.flatMap(([heading, entries]) => entries.map(f =>
    [f.id, `${f.title} ${heading} ${f.desc || ''} ${f.keywords || ''}`.toLowerCase()])));
  const filter = () => {
    const terms = search.value.toLowerCase().trim().split(/\s+/);
    // Match tool names first so "data" does not launch the first entry
    // in Documents & data. Fall back to headings, descriptions and aliases.
    const matches = text => terms.every(term => text.includes(term));
    const named = rows.filter(row => matches(row.getAttribute('aria-label').toLowerCase()));
    let count = 0;
    for (const row of rows) {
      row.hidden = named.length ? !named.includes(row) : !matches(searchable.get(row.dataset.openTool));
      if (!row.hidden) count++;
    }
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
    const first = rows.find(row => !row.hidden);
    if (event.key === 'Escape' && search.value) {
      event.preventDefault();
      event.stopPropagation();
      clear();
    } else if (event.key === 'ArrowDown' || event.key === 'Enter') {
      event.preventDefault();
      if (event.key === 'Enter') first?.click();
      else first?.focus();
    }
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
