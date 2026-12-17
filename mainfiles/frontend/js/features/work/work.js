/**
 * Work destination — Batch 1 UX consolidation.
 *
 * One destination for everything that *does* work: Agents (incl. Teams,
 * Compare, Automations inside the Agents page), Code, Workflows, and the
 * Runs (live runs, run history, media jobs, workflow runs, artifacts).
 * Sections are mount-once and reuse the existing page renderers,
 * so no behaviour is rewritten here — only the navigation is consolidated.
 * Old ids (agents, code, workflows, runs, teams, compare) resolve here via
 * tabs.js ALIASES; this module registers the section activator for them.
 */
import { registerSectionActivator } from '../tabs/tabs.js';
import { escapeHtml } from '../../shared/utils.js';
import { wireSectionTabs, wireMoreGroup } from '../../shared/section_tabs.js';


// P8-UI-1: grouped like Create/Knowledge — everyday sections on one
// row, the rest behind More. Plain labels; ids unchanged (deep links,
// palette and section activators keep working).
const SECTIONS = [
  { id: 'agents',    group: 'primary', label: 'Agents',    desc: 'Run agents and teams, compare models, schedule automations.' },
  { id: 'code',      group: 'primary', label: 'Code',      desc: 'Describe a coding task, then review the changes.' },
  { id: 'workflows', group: 'primary', label: 'Workflows', desc: 'Build step-by-step workflows and run them.' },
  { id: 'activity',  group: 'primary', label: 'Activity',  desc: 'What is running now, and what finished.' },
  // REF-9 (D-REF-17): Artifacts is the one canonical home for saved
  // outputs — it was a feature tab with dest 'work' but no section
  // here, so showToolSection('work','artifacts') silently fell back
  // to Agents (show() defaults unknown ids to SECTIONS[0]). Adding
  // the section makes "Work › Artifacts" literally true, the same
  // pattern as every other Work section: one renderer, reachable
  // both as a feature tab and as this destination's section.
  { id: 'artifacts', group: 'more', label: 'Saved outputs', desc: 'Browse, preview and download things Sangam made.' },
  { id: 'security',  group: 'more', label: 'Security',  desc: 'Check your own systems only: allowed sites, checks, findings, reports.' },
  { id: 'engineering', group: 'more', label: 'Engineering', desc: 'A guided build process: question, design, plan, build, review.' },
  { id: 'automations', group: 'primary', label: 'Automations', desc: 'Scheduled briefings, messages and backups — works without AI.' },
  { id: 'calendar', group: 'primary', label: 'Calendar', desc: 'Your events and reminders; import or subscribe to a calendar feed.' },
  { id: 'email', group: 'primary', label: 'Email', desc: 'Your inbox, sorted, with reply drafts. Sending always asks first.' },
  { id: 'night', group: 'more', label: 'Night work', desc: 'Queue work for while you sleep, inside caps you set; morning report in the morning.' },
  { id: 'devqa', group: 'more', label: 'Quality & checks', desc: 'Starters, writing checks, security review and service health.' },
];

const LOADERS = {
  agents: async () => (await import('../agents/hub.js')).renderAgentsPage,
  code: async () => (await import('../code-agent/code-agent.js')).renderCodePage,
  workflows: async () => (await import('../workflows/workflows.js')).renderWorkflowsTab,
  activity: async () => (await import('../runs/runs.js')).renderRunsTab,
  artifacts: async () => (await import('../runs/runs.js')).renderArtifactsTab,
  security: async () => (await import('../security/security.js')).renderSecurityPage,
  engineering: async () => (await import('./engineering.js')).renderEngineeringPage,
  automations: async () => (await import('../automations/ui.js')).renderAutomations,
  calendar: async () => (await import('../calendar/calendar.js')).renderCalendarPage,
  email: async () => (await import('../email/email.js')).renderEmailPage,
  night: async () => (await import('../night/night.js')).renderNightWork,
  devqa: async () => (await import('./devqa.js')).renderDevQaPage,
};

export async function renderWorkPage(bodyEl) {
  bodyEl.innerHTML = `
    <div class="work-page">
      <div class="library-tabs sg-tabs-grouped" role="tablist" aria-label="Work sections">
        ${SECTIONS.filter((s) => s.group === 'primary').map((s, i) => `
          <button class="library-tab${i === 0 ? ' active' : ''}" role="tab"
            data-worksection="${s.id}" data-tab-group="primary" aria-selected="${i === 0}">
            ${escapeHtml(s.label)}
          </button>`).join('')}
        <button class="library-tab sg-tab-more" type="button" data-work-more
          aria-expanded="false" aria-label="More Work sections">
          <span data-more-label>More</span> <i class="fa-solid fa-chevron-down" aria-hidden="true"></i>
        </button>
        ${SECTIONS.filter((s) => s.group === 'more').map((s) => `
          <button class="library-tab" role="tab"
            data-worksection="${s.id}" data-tab-group="more" aria-selected="false">
            ${escapeHtml(s.label)}
          </button>`).join('')}
      </div>
      <p class="settings-hint" id="workSectionDesc">${escapeHtml(SECTIONS[0].desc)}</p>
      <div class="work-subbody" id="workSubBody"></div>
    </div>`;
  const subBody = bodyEl.querySelector('#workSubBody');
  const descEl = bodyEl.querySelector('#workSectionDesc');
  const mounted = new Set();
  const failedSections = new Set();
  const disposers = new Set();
  const tabs = wireSectionTabs(bodyEl.querySelector('[role="tablist"]'), subBody, 'worksection', show);
  const moreGroup = wireMoreGroup(bodyEl.querySelector('[role="tablist"]'),
    bodyEl.querySelector('[data-work-more]'), (tab) => tab.dataset.worksection);

  async function loadSection(container, section, { focusAfter = false } = {}) {
    container.setAttribute('aria-busy', 'true');
    const loading = document.createElement('p');
    loading.className = 'settings-hint';
    loading.textContent = `Loading ${section.label}…`;
    container.replaceChildren(loading);
    try {
      const render = await LOADERS[section.id]();
      if (!container.isConnected) return;
      const dispose = await render(container);
      failedSections.delete(section.id);
      if (typeof dispose === 'function') {
        if (container.isConnected) disposers.add(dispose);
        else dispose();
      }
      // P32-UI25: the retry click removed itself; keep focus in the
      // panel instead of dropping it to <body>.
      if (focusAfter && container.isConnected
          && !container.contains(document.activeElement)) container.focus();
    } catch (err) {
      if (!container.isConnected) return;
      failedSections.add(section.id);
      const error = document.createElement('p');
      error.className = 'team-error';
      error.setAttribute('role', 'alert');
      error.textContent = `Could not load ${section.label}: ${err?.message || String(err)}`;
      const retry = document.createElement('button');
      retry.type = 'button';
      retry.className = 'btn-secondary btn-sm';
      retry.textContent = `Retry ${section.label}`;
      retry.addEventListener('click', () => loadSection(container, section, { focusAfter: true }));
      container.replaceChildren(error, retry);
      if (focusAfter) retry.focus();
    } finally {
      container.setAttribute('aria-busy', 'false');
    }
  }

  async function show(id) {
    const section = SECTIONS.find((s) => s.id === id) || SECTIONS[0];
    tabs.select(section.id);
    moreGroup.sync(section.id);
    descEl.textContent = section.desc;
    // P32-UI25: a failed section stayed "mounted", so switching
    // away and back never retried the load.
    if (mounted.has(section.id) && !failedSections.has(section.id)) return;
    mounted.add(section.id);
    const container = tabs.panel(section.id);
    container.className = 'work-section-body';
    container.dataset.workPanel = section.id;
    await loadSection(container, section);
  }

  registerSectionActivator('work', bodyEl, (section) => show(section));
  await show('agents');
  return () => {
    for (const dispose of disposers) dispose();
    disposers.clear();
  };
}
