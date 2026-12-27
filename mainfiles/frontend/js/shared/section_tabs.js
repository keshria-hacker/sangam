import { popOverlayHistory, pushOverlayHistory } from './focus_trap.js';

let nextSectionTabListId = 0;

/* FIX25-SCREENS: a scrolling strip must show where you are. Opening
 * Calendar/Email on a phone (or a grouped section anywhere) left the
 * active tab — and the More toggle naming it — off the right edge
 * (measured x454/x607 in a 390px strip; expanded desktop strip put
 * "Quality & checks" at x1404/1440). Reveal by scrolling ONLY the
 * strip sideways, never the page. */
function revealInStrip(tabList, tab) {
  if (!tab || tabList.scrollWidth <= tabList.clientWidth) return;
  if (tab.checkVisibility && !tab.checkVisibility()) return;
  const strip = tabList.getBoundingClientRect();
  const rect = tab.getBoundingClientRect();
  if (rect.left < strip.left + 8) tabList.scrollLeft -= strip.left + 8 - rect.left;
  else if (rect.right > strip.right - 8) tabList.scrollLeft += rect.right - (strip.right - 8);
}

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
    // P7-UI-2 grouped strips: secondary tabs live behind a "More"
    // toggle and are display:none while grouped away. Arrow keys cycle
    // only the visible tabs; a grouped-away tab is still reachable by
    // expanding the group, deep link, or palette (select() is not
    // visibility-gated).
    const visible = tabs.filter((tab) => tab.checkVisibility?.() ?? true);
    const index = visible.indexOf(event.target);
    if (index < 0) return;
    let next;
    if (event.key === 'Home') next = 0;
    else if (event.key === 'End') next = visible.length - 1;
    else if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
      const direction = getComputedStyle(tabList).direction === 'rtl' ? -1 : 1;
      const step = event.key === 'ArrowRight' ? direction : -direction;
      next = (index + step + visible.length) % visible.length;
    } else return;
    event.preventDefault();
    event.stopPropagation();
    setTabStop(visible[next]);
    visible[next].focus();
    if (automatic) activate(visible[next].dataset[key]);
  });

  tabList.addEventListener('focusout', (event) => {
    if (!tabList.contains(event.relatedTarget)) setTabStop(selected);
  });

  // FIX5-SCREENS: sections share one scroller, so a section switch
  // kept the previous section's scrollTop (clamped) — opening a
  // section landed mid-page, and returning lost your place. Save
  // each section's place; a first visit starts at its top, a return
  // restores it.
  const scrollBySection = new Map();
  // FIX42-D: one rAF was not enough — measured Library > Prompts on a
  // 390px phone with the active tab clipped at x300..405 (strip ends
  // ~370): the strip was still hidden or the icon font had not landed
  // when the frame fired, so reveal saw a narrower strip and never
  // ran again. Reveal on the frame, when fonts settle, and whenever
  // the strip first gains size — but stop once the person scrolls
  // the strip themselves, so we never fight their place.
  let stripTouched = false;
  tabList.addEventListener('pointerdown', () => { stripTouched = true; }, { passive: true });
  tabList.addEventListener('wheel', () => { stripTouched = true; }, { passive: true });
  const revealInitial = () => { if (!stripTouched) revealInStrip(tabList, selected); };
  requestAnimationFrame(revealInitial);
  document.fonts?.ready?.then(revealInitial).catch(() => {});
  if (typeof ResizeObserver === 'function') {
    // Keep watching: measured reveal ran, then the page padding
    // settled (strip 350px -> 310px) and clipped the active tab
    // again with no further frame. Resizing re-reveals the active
    // tab until the person scrolls the strip themselves.
    const ro = new ResizeObserver(revealInitial);
    ro.observe(tabList);
    if (selected) ro.observe(selected);
  }
  return {
    panel: (id) => panels.get(id),
    select(id) {
      const next = tabs.find((tab) => tab.dataset[key] === id);
      if (!next) return;
      if (next === selected) {
        setTabStop(selected);
        revealInStrip(tabList, selected);
        return;
      }
      const previous = panels.get(selected.dataset[key]);
      const moveFocus = previous.contains(document.activeElement);
      const scroller = tabList.closest('.tool-view-body');
      if (scroller) scrollBySection.set(selected.dataset[key], scroller.scrollTop);
      selected = next;
      for (const tab of tabs) {
        const active = tab === next;
        tab.classList.toggle('active', active);
        tab.setAttribute('aria-selected', String(active));
        panels.get(tab.dataset[key]).hidden = !active;
      }
      if (scroller) scroller.scrollTop = scrollBySection.get(id) || 0;
      revealInStrip(tabList, next);
      setTabStop(selected);
      if (moveFocus) selected.focus();
      // Top-level section strips name the screen (document title);
      // nested strips (Agents inside Work) must not rename it.
      const panelAncestor = tabList.closest('[role="tabpanel"]');
      if (!panelAncestor || panelAncestor.classList.contains('tool-tab-body')) {
        tabList.dispatchEvent(new CustomEvent('sangam:section-selected', {
          bubbles: true,
          detail: { id, label: next.textContent.trim().replace(/\s+/g, ' ') },
        }));
      }
    },
  };
}

/** P7-UI-2 de-nest: grouped tab strip. Primary tabs stay visible on one
 *  row; secondary tabs (data-tab-group="more") hide behind a More toggle
 *  in the same strip instead of wrapping to a second/third row. Every
 *  tab stays in the DOM with its data-* id, so deep links, palette
 *  actions and section activators keep clicking/selecting them exactly
 *  as before; when a grouped tab is active the toggle names it
 *  ("More · Crawl") so the current section is never invisible.
 *  Returns sync(activeId), called by the owner's show(). */
export function wireMoreGroup(tabList, moreBtn, getId) {
  const secondary = [...tabList.querySelectorAll('[data-tab-group="more"]')];
  // FIX10-UI: aria-expanded must name the grouped tabs it controls.
  for (const tab of secondary) {
    if (!tab.id) tab.id = `sg-more-tab-${++nextSectionTabListId}-${getId(tab)}`;
  }
  if (secondary.length) {
    moreBtn.setAttribute('aria-controls', secondary.map((t) => t.id).join(' '));
  }
  const label = moreBtn.querySelector('[data-more-label]') || moreBtn;
  // FIX33-C: label-in-name (WCAG 2.5.3) — when a grouped section is
  // active the button reads "More · Diagrams" but its aria-label
  // stayed "More Create sections", so saying the visible words did
  // not activate it. Keep the owner's base name and prefix the
  // visible text when it changes.
  const baseName = moreBtn.getAttribute('aria-label') || 'More sections';
  // RQ-A: expanding More is an overlay-like state (Escape already
  // closed it), so phone Back closes only the expansion and returns
  // focus to More — before, Back left the whole destination with the
  // strip still expanded. Every close path funnels through here.
  const closeForBack = () => {
    setExpanded(false);
    moreBtn.focus({ preventScroll: true });
  };
  const setExpanded = (open) => {
    tabList.dataset.expanded = String(open);
    moreBtn.setAttribute('aria-expanded', String(open));
    if (open) pushOverlayHistory(closeForBack);
    else popOverlayHistory(closeForBack);
  };
  setExpanded(false);
  moreBtn.addEventListener('click', () => {
    const open = tabList.dataset.expanded !== 'true';
    setExpanded(open);
    if (open) requestAnimationFrame(() => revealInStrip(tabList, secondary[0]));
  });
  tabList.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && tabList.dataset.expanded === 'true') {
      event.preventDefault();
      setExpanded(false);
      moreBtn.focus();
    }
  });
  for (const tab of secondary) {
    tab.addEventListener('click', () => setExpanded(false));
  }
  return {
    sync(activeId) {
      setExpanded(false);
      const active = secondary.find((tab) => getId(tab) === activeId);
      moreBtn.classList.toggle('active', Boolean(active));
      // FIX36-C: the accent colour + "More · Diagrams" words showed
      // the current section visually, but nothing told assistive
      // tech this button stands for the open section (the grouped
      // tab itself is collapsed away). aria-current carries it.
      if (active) moreBtn.setAttribute('aria-current', 'true');
      else moreBtn.removeAttribute('aria-current');
      label.textContent = active ? `More · ${active.textContent.trim()}` : 'More';
      moreBtn.setAttribute('aria-label',
        active ? `${label.textContent} (${baseName})` : baseName);
      if (active) requestAnimationFrame(() => revealInStrip(tabList, moreBtn));
    },
  };
}
