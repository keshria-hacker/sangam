let nextSectionTabListId = 0;

/** Wire tabs whose content loads on activation. Each panel keeps its own mount.
 * Manual activation is the default: arrow keys move focus only, and Enter /
 * Space / click activates — the APG recommendation when a panel is slow to
 * render or activation has side effects. Pass
 * `{ activation: 'automatic' }` only when the panels switch instantly (their
 * content is already loaded), so arrow keys both move focus and activate the
 * tab they land on. Library opts in; Work, Agents, Code Agent and Create
 * stay manual (async mounts, and Create can pop a discard-confirm when
 * leaving a dirty document). */
export function wireSectionTabs(tabList, host, key, activate, options = {}) {
  const automatic = options.activation === 'automatic';
  const tabs = Array.from(tabList.querySelectorAll(':scope > [role="tab"]'));
  const panels = new Map();
  const prefix = `section-tabs-${++nextSectionTabListId}`;
  let selected = tabs.find((tab) => tab.getAttribute('aria-selected') === 'true') || tabs[0];

  for (const [index, tab] of tabs.entries()) {
    tab.type = 'button';
    tab.id = `${prefix}-tab-${index}`;
    tab.tabIndex = tab === selected ? 0 : -1;
    const panel = document.createElement('div');
    panel.id = `${prefix}-panel-${index}`;
    panel.setAttribute('role', 'tabpanel');
    panel.setAttribute('aria-labelledby', tab.id);
    panel.tabIndex = 0;
    panel.hidden = tab !== selected;
    tab.setAttribute('aria-controls', panel.id);
    panels.set(tab.dataset[key], panel);
    host.append(panel);
    tab.addEventListener('click', () => activate(tab.dataset[key]));
  }

  function setTabStop(target) {
    for (const tab of tabs) tab.tabIndex = tab === target ? 0 : -1;
  }

  tabList.addEventListener('keydown', (event) => {
    const index = tabs.indexOf(event.target);
    if (index < 0) return;
    let next;
    if (event.key === 'Home') next = 0;
    else if (event.key === 'End') next = tabs.length - 1;
    else if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
      const direction = getComputedStyle(tabList).direction === 'rtl' ? -1 : 1;
      const step = event.key === 'ArrowRight' ? direction : -direction;
      next = (index + step + tabs.length) % tabs.length;
    } else return;
    event.preventDefault();
    event.stopPropagation();
    setTabStop(tabs[next]);
    tabs[next].focus();
    if (automatic) activate(tabs[next].dataset[key]);
  });

  tabList.addEventListener('focusout', (event) => {
    if (!tabList.contains(event.relatedTarget)) setTabStop(selected);
  });

  return {
    panel: (id) => panels.get(id),
    select(id) {
      const next = tabs.find((tab) => tab.dataset[key] === id);
      if (!next) return;
      if (next === selected) {
        setTabStop(selected);
        return;
      }
      const previous = panels.get(selected.dataset[key]);
      const moveFocus = previous.contains(document.activeElement);
      selected = next;
      for (const tab of tabs) {
        const active = tab === next;
        tab.classList.toggle('active', active);
        tab.setAttribute('aria-selected', String(active));
        panels.get(tab.dataset[key]).hidden = !active;
      }
      setTabStop(selected);
      if (moveFocus) selected.focus();
    },
  };
}
