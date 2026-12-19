/**
 * Inside-tab surface composition (P8-UI-2): one shared layer for
 * plain explanations, one primary per panel, no duplicate title,
 * designed empty/loading states, raw JSON behind a disclosure.
 * Nothing is removed; chat/composer/dialog internals untouched.
 */

import { prefersReducedMotion } from './utils.js';

const PANEL_SELECTOR = [
  '.sg-panel', '.lib-section', '.kn-section', '.sp-custom-section',
  '.routes-section', '.writing-panel', '.diagrams-section',
  '.motion-section', '.email-panel', '.calendar-panel',
].join(',');
const EMPTY_SELECTOR = [
  '.sg-empty', '.analytics-empty', '.memory-empty', '.hub-empty',
  '.kn-search-empty',
].join(',');
const PROSE_SELECTOR = '.settings-hint, .sp-setting-desc';
// P14-UI7: creation verbs only. Utility verbs (search/check/record/
// scan/watch) promoted the wrong button — Security's "Check scope"
// over step-1 "Add target", Activity's "Search runs" on a view-first
// screen, Engineering's "Record idea" — so they never lead a screen.
const MAIN_VERB = /^(create|add|new|start|run|generate|save|import|upload|connect|install|build|make|write|send|pin|apply)\b/i;
// Plain .btn is the secondary look (D-POL-1), so a main action
// authored with it is a candidate too, not only .btn-secondary.
const CANDIDATE_SELECTOR = 'button.btn-secondary, button.btn:not(.btn-primary)';
const NEVER_MAIN = /^(delete|remove|clear|reset|cancel|close|back|more|show|hide|edit|view|open|export|download|copy|refresh|retry|stop|pause)\b/i;
const PROSE_LIMIT = 180;
let nextId = 0;

function isHidden(el) {
  if (!el || el.closest('[hidden]')) return true;
  const details = el.closest('details');
  return Boolean(details && !details.open && !el.closest('summary'));
}

function buttonLabel(btn) {
  return (btn.textContent || '').replace(/\s+/g, ' ').trim();
}

function isMainCandidate(btn) {
  if (isHidden(btn) || btn.disabled) return false;
  if (btn.getAttribute('role') === 'tab' || btn.closest('[role="tablist"], .library-tabs, dialog')) return false;
  if (btn.hasAttribute('aria-haspopup') || btn.dataset.sgEmptyAction) return false;
  // P9-UI: a page-header action bar (Export / Import / Reset all
  // settings) is chrome, not the surface's main task — promoting
  // "Import" there made a data-transfer action shout beside Reset.
  if (btn.closest('.sp-actions, .sp-header')) return false;
  const label = buttonLabel(btn);
  return MAIN_VERB.test(label) && !NEVER_MAIN.test(label);
}

/**
 * Every control has a name (P9-UI): derive it from title, then
 * placeholder, then the card/panel heading. Named controls and
 * visuals are never touched.
 */
function fixLabels(root) {
  for (const btn of root.querySelectorAll('button')) {
    if (btn.getAttribute('aria-label') || btn.getAttribute('aria-labelledby')) continue;
    if (buttonLabel(btn)) continue;
    const title = (btn.getAttribute('title') || '').trim();
    if (title) btn.setAttribute('aria-label', title);
  }
  for (const field of root.querySelectorAll('input, select, textarea')) {
    if (field.getAttribute('aria-label') || field.getAttribute('aria-labelledby')) continue;
    if (field.id && root.ownerDocument.querySelector(`label[for="${CSS.escape(field.id)}"]`)) continue;
    const wrapping = field.closest('label');
    const labelText = wrapping ? buttonLabel(wrapping) : '';
    if (labelText) continue; // the wrapping label already names it
    const placeholder = (field.getAttribute('placeholder') || '').replace(/[….\s]+$/, '').trim();
    if (placeholder) { field.setAttribute('aria-label', placeholder); continue; }
    const title = (wrapping?.getAttribute('title') || field.getAttribute('title') || '').trim();
    // A switch title says Enable/Disable; add what it switches. With
    // no title at all, the nearest card/panel heading still beats an
    // unnamed field ("Instructions text" over silence).
    const heading = field.closest('.lib-card, .sg-card, .hub-card, li, tr')
      ?.querySelector('strong, h3, h4, h5')
      || field.closest('.sg-panel, .lib-section, .kn-section, .sp-custom-section, section')
        ?.querySelector('h2, h3, h4, .sg-panel-title, .sp-section-title');
    const name = heading ? buttonLabel(heading) : '';
    if (title) {
      field.setAttribute('aria-label', name && !title.includes(name) ? `${title} ${name}` : title);
    } else if (name && (field.tagName !== 'INPUT'
      || ['text', 'search', 'url', 'email', 'number', ''].includes(field.type))) {
      field.setAttribute('aria-label',
        field.tagName === 'SELECT' || field.type === 'number' ? name : `${name} text`);
    }
  }
}

function promote(btn) {
  btn.classList.remove('btn-secondary', 'btn');
  btn.classList.add('btn-primary');
  btn.dataset.sgPrimary = 'promoted';
}

function demote(btn) {
  btn.classList.remove('btn-primary');
  btn.classList.add('btn-secondary');
  btn.dataset.sgPrimary = 'demoted';
}

/** One primary per panel; repeated row/card actions stay secondary. */
function fixHierarchy(root) {
  // P13-UI6: promotion is only for a screen with no main action at
  // all. Promoting per panel undid authored hierarchy — Automations
  // showed three primaries again (New trigger / New integration were
  // deliberately demoted in P11-UI4) and Media's empty-state CTA was
  // promoted beside the identical "Create job". If any authored
  // primary is visible on the surface, secondaries stay quiet; a
  // button promoted before that primary mounted goes back to quiet.
  const rootHasPrimary = [...root.querySelectorAll('button.btn-primary')]
    .some((b) => !isHidden(b) && !b.dataset.sgEmptyAction
      && b.dataset.sgPrimary !== 'promoted');
  if (rootHasPrimary) {
    root.querySelectorAll('button[data-sg-primary="promoted"]').forEach(demote);
  }
  const panels = [...root.querySelectorAll(PANEL_SELECTOR)]
    .filter((p) => !p.parentElement?.closest(PANEL_SELECTOR));
  for (const panel of panels) {
    const primaries = [...panel.querySelectorAll('button.btn-primary')]
      .filter((b) => !isHidden(b) && !b.dataset.sgEmptyAction);
    // Primaries in distinct cards/rows are each card's own action.
    const inOwnCard = (b) => b.closest('.lib-card,.hub-card,.sg-card,li,tr');
    const loose = primaries.filter((b) => !inOwnCard(b));
    if (loose.length > 1) loose.slice(1).forEach(demote);
    if (primaries.length === 0 && !rootHasPrimary) {
      const candidates = [...panel.querySelectorAll(CANDIDATE_SELECTOR)].filter(isMainCandidate);
      if (candidates.length === 1) promote(candidates[0]);
    }
  }
  const primaries = [...root.querySelectorAll('button.btn-primary')]
    .filter((b) => !isHidden(b) && !b.dataset.sgEmptyAction);
  // Same-label primaries repeated down a list (Connect ×8) are row
  // actions, not eight main actions: keep the first, quiet the rest.
  const byLabel = new Map();
  for (const btn of primaries) {
    const label = buttonLabel(btn).toLowerCase();
    byLabel.set(label, [...(byLabel.get(label) || []), btn]);
  }
  for (const group of byLabel.values()) {
    if (group.length > 2) group.slice(1).forEach(demote);
  }
  // Catalogue cards each shouting primary ("Add X" ×9) is a wall, not
  // hierarchy: card actions go quiet, the surface's own action leads.
  const cardPrimaries = primaries.filter((b) => b.closest('.lib-card,.hub-card,.sg-card'));
  if (cardPrimaries.length > 2) cardPrimaries.forEach(demote);
  if (primaries.length === 0) {
    // P14-UI7: the rescue promotes one clear main action, never a
    // repeated row/card action (Skills' "Run checks" x5 was promoted
    // on the first card) and never a card's own button.
    const candidates = [...root.querySelectorAll(CANDIDATE_SELECTOR)]
      .filter(isMainCandidate)
      .filter((b) => !b.closest('.lib-card,.hub-card,.sg-card,li,tr'));
    const labels = candidates.map((b) => buttonLabel(b).toLowerCase());
    const uniqueCandidate = candidates.find(
      (b, i) => labels.indexOf(labels[i]) === labels.lastIndexOf(labels[i]));
    if (uniqueCandidate) promote(uniqueCandidate);
  }
}

/** Long explanation → first sentence + Show details (full text kept). */
function fixProse(root) {
  for (const el of root.querySelectorAll(PROSE_SELECTOR)) {
    if (el.dataset.sgProse || el.id || el.hasAttribute('aria-live')) continue;
    if (el.closest('details, dialog, label, .lib-card, .hub-card, .sg-card')) continue;
    if (el.querySelector('a, button, input, select, textarea')) continue;
    if ([...el.children].some((c) => !['BR', 'STRONG', 'EM', 'CODE', 'I', 'SPAN'].includes(c.tagName))) continue;
    const text = (el.textContent || '').replace(/\s+/g, ' ').trim();
    if (text.length <= PROSE_LIMIT) continue;
    if (LOADING_RE.test(text)) continue;
    const sentence = text.match(/^(.{40,160}?[.!?])\s+(.+)$/);
    let lead; let rest;
    if (sentence) {
      [, lead, rest] = sentence;
    } else {
      const cut = text.lastIndexOf(' ', 140);
      if (cut < 60) continue;
      lead = `${text.slice(0, cut)}…`;
      rest = text.slice(cut + 1);
    }
    if (!rest || rest.length < 30) continue;
    const id = `sg-prose-${++nextId}`;
    const leadSpan = document.createElement('span');
    leadSpan.textContent = lead;
    const restSpan = document.createElement('span');
    restSpan.id = id;
    restSpan.hidden = true;
    restSpan.textContent = ` ${rest}`;
    const toggle = document.createElement('button');
    toggle.type = 'button';
    toggle.className = 'sg-prose-toggle';
    toggle.textContent = 'Show details';
    // FIX8-UIUX: name each toggle by the sentence it expands.
    toggle.setAttribute('aria-label',
      `Show details: ${lead.replace(/…$/, '').slice(0, 80)}`);
    toggle.setAttribute('aria-expanded', 'false');
    toggle.setAttribute('aria-controls', id);
    toggle.addEventListener('click', () => {
      const open = restSpan.hidden;
      restSpan.hidden = !open;
      toggle.textContent = open ? 'Hide details' : 'Show details';
      // FIX18-CONTENT: the name must start with the visible words
      // in both states (it kept saying "Show details" when open).
      toggle.setAttribute('aria-label',
        `${open ? 'Hide' : 'Show'} details: ${lead.replace(/…$/, '').slice(0, 80)}`);
      toggle.setAttribute('aria-expanded', String(open));
    });
    el.replaceChildren(leadSpan, document.createTextNode(' '), toggle, restSpan);
    el.dataset.sgProse = '1';
  }
}

/** Heading that only repeats the active tab / destination title. */
function fixDuplicateTitle(root) {
  const labels = new Set();
  // P10-UI: the active SUB-tab counts too — "Automations" / "Email"
  // headings repeat the sub-tab the user just tapped, not the
  // destination title, so they survived the old check.
  for (const tab of root.querySelectorAll('[aria-selected="true"], .library-tab.active')) {
    const label = buttonLabel(tab).toLowerCase();
    if (label) labels.add(label);
  }
  const title = document.querySelector('#toolViewTitle');
  if (title) labels.add(buttonLabel(title).toLowerCase());
  if (!labels.size) return;
  for (const heading of root.querySelectorAll('h2, h3, h4, .sp-section-title, .sg-panel-title, .lib-subhead')) {
    if (heading.dataset.sgDupChecked || isHidden(heading) || !heading.offsetParent) continue;
    heading.dataset.sgDupChecked = '1';
    if (heading.querySelector('button, input, select, a')) continue;
    // Icon + words: compare on the words alone.
    const words = buttonLabel(heading).toLowerCase();
    if (labels.has(words)) heading.classList.add('sg-dup-title');
  }
}

/** Designed empty states, each with the filling action in place. */
function fixEmptyStates(root) {
  for (const el of root.querySelectorAll(EMPTY_SELECTOR)) {
    if (el.dataset.sgEmptyDone) continue;
    const text = (el.textContent || '').trim();
    if (LOADING_RE.test(text)) continue;
    el.dataset.sgEmptyDone = '1';
    el.classList.add('sg-empty-designed');
    if (!el.hasAttribute('role')) el.setAttribute('role', 'status');
    if (el.querySelector('button, a')) continue;
    const scope = el.closest(PANEL_SELECTOR) || root;
    const target = [...scope.querySelectorAll('button.btn-primary, button.btn-secondary')]
      .find((b) => isMainCandidate(b) && !el.contains(b));
    if (!target) continue;
    const action = document.createElement('button');
    action.type = 'button';
    action.className = 'btn-secondary btn-sm sg-empty-action';
    action.dataset.sgEmptyAction = '1';
    action.textContent = buttonLabel(target);
    action.addEventListener('click', () => {
      target.scrollIntoView({ block: 'center', behavior: prefersReducedMotion() ? 'auto' : 'smooth' });
      target.focus({ preventScroll: true });
      target.click();
    });
    const row = document.createElement('div');
    row.className = 'sg-empty-actions';
    row.append(action);
    el.append(row);
  }
}

// Loading semantics (P21-UI14, rationale in batch record): skeleton
// aria-hidden, placeholder not live, region aria-busy, one delayed
// coalesced summary; dedicated status lines keep role=status.
const LOADING_ANNOUNCE_MS = 700;
const LOADING_RE = /^loading\b/i;
const loadingState = new WeakMap();
const labelsOf = (root) => [...root.querySelectorAll('[data-sg-loading="1"] .sr-only')]
  .map((sr) => sr.textContent.trim()).filter(Boolean);
function reconcileLoading(root) {
  // FIX41-D: a loading hint whose panel is the surface root itself
  // (Files) set aria-busy on the root, which querySelectorAll never
  // returns — busy stuck true after settling (measured Files +
  // Settings Privacy). A skeleton left inside a closed disclosure
  // or hidden subtree also held busy forever; only visible
  // skeletons count as still loading.
  const regions = [...root.querySelectorAll('[data-sg-busy]')];
  if (root.dataset?.sgBusy) regions.push(root);
  for (const region of regions) {
    const stillLoading = [...region.querySelectorAll(
      '[data-sg-loading] .sg-skeleton-line')]
      .some((line) => !line.closest('[hidden]')
        && !line.closest('details:not([open])'));
    if (!stillLoading) {
      region.removeAttribute('aria-busy');
      delete region.dataset.sgBusy;
    }
  }
  let summary = root.querySelector(':scope > [data-sg-load-sum]');
  if (!labelsOf(root).length) {
    clearTimeout(loadingState.get(root));
    loadingState.delete(root);
    if (summary) { summary.textContent = ''; delete summary.dataset.announced; }
    return;
  }
  if (!summary) {
    summary = document.createElement('p');
    summary.className = 'sr-only';
    summary.dataset.sgLoadSum = '1';
    summary.setAttribute('role', 'status');
    root.append(summary);
  }
  if (summary.dataset.announced || loadingState.has(root)) return;
  loadingState.set(root, setTimeout(() => {
    loadingState.delete(root);
    const distinct = [...new Set(labelsOf(root))];
    if (!distinct.length || !summary.isConnected) return;
    summary.dataset.announced = '1';
    summary.textContent = distinct.length === 1 ? distinct[0] : 'Loading…';
  }, LOADING_ANNOUNCE_MS));
}
/** "Loading…" text → skeleton lines, one summary per surface. */
function fixLoading(root) {
  for (const el of root.querySelectorAll(
    '.settings-hint, .loading, .cmp-muted, .memory-empty, .kn-search-empty')) {
    const text = (el.textContent || '').replace(/\s+/g, ' ').trim();
    if (el.dataset.sgLoading) {
      if (!el.querySelector('.sg-skeleton-line') && !LOADING_RE.test(text)) {
        el.classList.remove('sg-loading');
        delete el.dataset.sgLoading;
      }
      continue;
    }
    if (!LOADING_RE.test(text) || text.length > 60) continue;
    if (el.querySelector('button, a, input')) continue;
    if (el.getAttribute('role') === 'alert') continue;
    // FIX5-SCREENS: a dedicated status line (role=status or
    // aria-live, e.g. Files "Loading projects…") keeps its plain
    // words. Skeletonising it grew the line 19px -> 62px, then it
    // settled empty and collapsed, bouncing everything below twice.
    // FIX5 seam: any role=status/aria-live line is dedicated —
    // requiring an id/data-* attribute skeletonised the revision
    // diff status (role removed, never restored), so its plain
    // error words lost their live region entirely.
    const dedicated = el.role === 'status' || el.hasAttribute('aria-live');
    if (dedicated) continue;
    el.dataset.sgLoading = '1';
    el.classList.add('sg-loading');
    el.removeAttribute('role');
    // Two lines, not three: the common settle is a one-line empty
    // state, and a 62px skeleton collapsing to 19px was a repeated
    // CLS source (Home notes, Activity ops strip, Templates).
    el.innerHTML = '<span class="sr-only"></span>'
      + '<span class="sg-skeleton sg-skeleton-inline" aria-hidden="true">'
      + '<span class="sg-skeleton-line"></span>'.repeat(2) + '</span>';
    el.querySelector('.sr-only').textContent = text;
    // FIX41-D: the region must live inside the observed surface.
    // A bare loading hint fell back to #toolViewBody (role=region,
    // outside the tab container), so reconcile never saw it and
    // aria-busy stuck true on the whole main region (Files).
    const panel = el.closest(PANEL_SELECTOR);
    const regionEl = el.closest('[role="region"]');
    const region = (panel && root.contains(panel)) ? panel
      : (regionEl && root.contains(regionEl)) ? regionEl : root;
    if (region && !region.hasAttribute('aria-busy')) {
      region.dataset.sgBusy = '1';
      region.setAttribute('aria-busy', 'true');
    }
  }
  reconcileLoading(root);
}
/** Bare raw-JSON dumps → Show details disclosure. */
function fixRawJson(root) {
  for (const pre of root.querySelectorAll('pre')) {
    if (pre.dataset.sgJson || pre.closest('details, dialog')) continue;
    const text = (pre.textContent || '').trim();
    if (text.length < 400 || !/^[[{]/.test(text)) continue;
    pre.dataset.sgJson = '1';
    const details = document.createElement('details');
    details.className = 'sg-disclosure';
    const summary = document.createElement('summary');
    summary.textContent = 'Show details: raw result';
    pre.before(details);
    details.append(summary, pre);
  }
}

/* FIX8-UIUX: phone autocapitalise/autocorrect mangle exact values
 * (code, paths, hosts, keys); prose fields stay untouched. */
const EXACT_VALUE = /(api key|token|secret|password|username|\burl\b|endpoint|host|model|\bcode\b|command|file name|path|folder|domain|websites?|web address)/i;
function fixFieldSemantics(root) {
  for (const field of root.querySelectorAll('input, textarea')) {
    if (field.dataset.sgSemantics) continue;
    const type = field.type || 'text';
    if (/^(hidden|checkbox|radio|file|color|range)$/.test(type)) continue;
    // FIX45-C: fields named only by their <label> (Research "Only
    // these websites") missed every rule below — the hint never
    // looked at the label. Include it.
    const labelText = field.labels?.[0]?.textContent || '';
    const hint = [field.placeholder, field.getAttribute('aria-label'),
      field.name, field.id, labelText].join(' ');
    if (/^(url|email|password)$/.test(type) || EXACT_VALUE.test(hint)) {
      for (const [attr, value] of [['autocapitalize', 'none'],
        ['autocorrect', 'off'], ['spellcheck', 'false']]) {
        if (!field.hasAttribute(attr)) field.setAttribute(attr, value);
      }
    }
    if (type === 'search' && !field.hasAttribute('enterkeyhint')) {
      field.setAttribute('enterkeyhint', 'search');
    }
    // FIX34-C: phone keyboards match the field (measured 30+ number
    // fields with no inputmode across tools + every Settings page;
    // type=number alone gives some phones no decimal point).
    if (!field.hasAttribute('inputmode')) {
      if (type === 'number') {
        const step = field.getAttribute('step');
        field.setAttribute('inputmode',
          step && step !== '1' ? 'decimal' : 'numeric');
      } else if (type === 'email' || type === 'url' || type === 'tel'
          || type === 'search') {
        field.setAttribute('inputmode', type);
      } else if (type === 'text' && /\burl\b|server address|websites?|web address/i.test(hint)) {
        field.setAttribute('inputmode', 'url');
      } else if (type === 'text' && /e-?mail/i.test(hint)) {
        field.setAttribute('inputmode', 'email');
      }
    }
    field.dataset.sgSemantics = '1';
  }
}

/* FIX8-UIUX: clamped card text carries its full words in title. */
const CLAMP_SELECTOR = '.lib-card p,.hub-card p,.sg-card-text,.lib-card .settings-hint,.hub-card .settings-hint,.lib-desc';
function fixClampedTitles(root) {
  for (const el of root.querySelectorAll(CLAMP_SELECTOR)) {
    if (el.title || el.dataset.sgClampTitle) continue;
    if (el.clientHeight > 0 && el.scrollHeight > el.clientHeight + 4) {
      const text = (el.textContent || '').replace(/\s+/g, ' ').trim();
      if (text) { el.title = text; el.dataset.sgClampTitle = '1'; }
    }
  }
}


/* FIX29-C: long card text rests at 6 lines with a Show more/less
 * button. Measured before: one 20,925-char tool description made a
 * 12,951px Reference/Extensions card and stretched its row mates
 * into empty cards the same height; Skills pack member lists made
 * 957px cards. Short text is untouched; the full text stays in the
 * DOM for screen readers and search. */
function fixLongCardText(root) {
  for (const el of root.querySelectorAll(CLAMP_SELECTOR)) {
    if (el.dataset.sgLongText) continue;
    if (el.closest('button, a, summary')) continue;
    if (el.querySelector('button, a, input, select, textarea')) continue;
    const text = (el.textContent || '').replace(/\s+/g, ' ').trim();
    if (text.length <= 420) continue;
    el.dataset.sgLongText = '1';
    el.classList.add('sg-clamped');
    if (!el.id) el.id = `sg-long-${Math.random().toString(36).slice(2, 9)}`;
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'sg-more-btn';
    btn.textContent = 'Show more';
    btn.setAttribute('aria-expanded', 'false');
    btn.setAttribute('aria-controls', el.id);
    // FIX33-C: measured 5 identical "Show more" buttons on Library
    // Extensions (2 on Skills) — a screen-reader button list could
    // not tell them apart. Name the card the text belongs to; the
    // visible words stay first (label-in-name).
    // (el itself often carries a *card* class, so start at its parent)
    const card = el.parentElement?.closest('article, [class*="card"], li, section');
    const heading = card?.querySelector('h2, h3, h4, strong');
    const context = (heading?.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 60);
    const name = (open) => (context
      ? `${open ? 'Show less' : 'Show more'}: ${context}`
      : (open ? 'Show less' : 'Show more'));
    btn.setAttribute('aria-label', name(false));
    btn.addEventListener('click', () => {
      const open = el.classList.toggle('sg-open');
      btn.setAttribute('aria-expanded', String(open));
      btn.textContent = open ? 'Show less' : 'Show more';
      btn.setAttribute('aria-label', name(open));
    });
    el.after(btn);
  }
}

/* FIX9-UI: DESIGN law is title + aria-label on icon-only controls;
   measured 16-18 title-less icon buttons on Skills/Extensions.
   Mirror the accessible name into title, tracking it so a toggle
   whose name flips (Disable -> Enable) never keeps a stale title. */
function fixIconTitles(root) {
  for (const el of root.querySelectorAll('button')) {
    const visibleText = [...el.childNodes]
      .filter((n) => !(n.nodeType === 1 && n.classList.contains('sr-only')))
      .map((n) => n.textContent || '').join('').trim();
    if (visibleText) continue;
    const label = el.getAttribute('aria-label');
    if (!label) continue;
    if (!el.title || el.title === el.dataset.sgIconTitle) {
      el.title = label;
      el.dataset.sgIconTitle = label;
    }
  }
}

/* FIX9-UI: links that open a new tab say so for screen readers. */
function fixNewTabNotes(root) {
  for (const el of root.querySelectorAll('a[target="_blank"]')) {
    if (el.dataset.sgNewTab) continue;
    el.dataset.sgNewTab = '1';
    if (/new tab|new window/i.test(el.textContent || '')) continue;
    const note = document.createElement('span');
    note.className = 'sr-only';
    note.textContent = ' (opens in new tab)';
    el.appendChild(note);
  }
}

/* FIX10-UI: mark required fields before submit (22 measured). */
function fixRequiredMarks(root) {
  for (const field of root.querySelectorAll(
    'input[required], select[required], textarea[required]')) {
    // FIX40-C: mark even while disabled — a field disabled at first
    // render (delegate Agent select) enables without a DOM mutation
    // the observer can see, so it stayed unmarked forever.
    if (field.dataset.sgRequiredMark) continue;
    const label = (field.id
      && root.ownerDocument.querySelector(`label[for="${CSS.escape(field.id)}"]`))
      || field.closest('label');
    if (!label) {
      // No label to mark: the name itself says required, and the
      // placeholder (or a visible star) says it to sighted users too
      // — FIX44-C measured 11 aria-only required fields (Files web
      // address, Calendar/Life forms, Settings search test) with no
      // visible required cue before submit.
      const name = field.getAttribute('aria-label') || '';
      if (name && !/required/i.test(name)) {
        field.setAttribute('aria-label', `${name} (required)`);
      }
      const placeholder = field.getAttribute('placeholder') || '';
      if (placeholder && !/required/i.test(placeholder)) {
        field.setAttribute('placeholder', `${placeholder} (required)`);
      } else if (!placeholder && field.parentElement) {
        const mark = document.createElement('span');
        mark.className = 'sg-required-mark';
        mark.setAttribute('aria-hidden', 'true');
        mark.textContent = '*';
        field.after(mark);
      }
      field.dataset.sgRequiredMark = '1';
      continue;
    }
    if (/[*]|required/i.test(label.textContent || '')) continue;
    field.dataset.sgRequiredMark = '1';
    const mark = document.createElement('span');
    mark.className = 'sg-required-mark';
    mark.setAttribute('aria-hidden', 'true');
    mark.textContent = ' *';
    const firstText = [...label.childNodes]
      .find((n) => n.nodeType === 3 && n.textContent.trim());
    if (firstText) firstText.after(mark);
    else label.prepend(mark);
  }
}

/* FIX39-C: identical records (two agents/projects/prompts with the
   same name, seeded census at 320) produced identical button names —
   a screen-reader button list could not tell Run/Edit/Delete apart.
   Suffix duplicates in DOM order ("Run X (1 of 2)"); visible words
   stay first (label-in-name) and unique names are untouched. Tabs
   and menu items keep their own group semantics. */
function fixDuplicateNames(root) {
  const els = [...root.querySelectorAll('button, a[href]')]
    .filter((el) => !el.closest('[hidden], .hidden, [aria-hidden="true"]')
      && !['tab', 'menuitem', 'option'].includes(el.getAttribute('role')));
  const baseOf = (el) => {
    const label = el.getAttribute('aria-label') || '';
    if (el.dataset.sgDupBase && label.startsWith(el.dataset.sgDupBase)) {
      return el.dataset.sgDupBase;
    }
    return (label || el.textContent || '').trim().replace(/\s+/g, ' ');
  };
  const groups = new Map();
  for (const el of els) {
    const base = baseOf(el);
    if (base.length < 3) continue;
    if (!groups.has(base)) groups.set(base, []);
    groups.get(base).push(el);
  }
  for (const [base, list] of groups) {
    list.forEach((el, i) => {
      if (list.length < 2) {
        if (el.dataset.sgDupBase) {
          delete el.dataset.sgDupBase;
          if (el.getAttribute('aria-label')?.startsWith(base)) {
            el.setAttribute('aria-label', base);
          }
        }
        return;
      }
      el.dataset.sgDupBase = base;
      const name = `${base} (${i + 1} of ${list.length})`;
      if (el.getAttribute('aria-label') !== name) {
        el.setAttribute('aria-label', name);
      }
    });
  }
}

/* FIX45-C: an invalid field said so only by a red border plus a
 * toast that fades. Measured empty-submit across tools: every
 * aria-invalid field (Design brief, New box name, Media job input,
 * Link to save from, Coding task, ...) had no aria-describedby /
 * aria-errormessage, and the mark outlived the toast — returning
 * to the tab showed a red field with no words saying why. The 44
 * local markInvalid copies all set the same attribute, so one
 * surface pass anchors a plain, persistent note to the field and
 * names it in aria-describedby + aria-errormessage. The toast
 * still carries the exact reason; the note keeps the field honest
 * after it fades, and leaves when the mark clears (first input). */
function fixInvalidNotes(root) {
  for (const note of root.querySelectorAll('.sg-field-error')) {
    const field = note._sgField;
    if (!field || !field.isConnected
        || field.getAttribute('aria-invalid') !== 'true') {
      if (field) {
        const ids = (field.getAttribute('aria-describedby') || '')
          .split(/\s+/).filter((id) => id && id !== note.id);
        if (ids.length) field.setAttribute('aria-describedby', ids.join(' '));
        else field.removeAttribute('aria-describedby');
        if (field.getAttribute('aria-errormessage') === note.id) {
          field.removeAttribute('aria-errormessage');
        }
        delete field.dataset.sgErrorNote;
      }
      note.remove();
    }
  }
  for (const field of root.querySelectorAll('[aria-invalid="true"]')) {
    if (field.dataset.sgErrorNote) continue;
    if (!/^(INPUT|SELECT|TEXTAREA)$/.test(field.tagName)) continue;
    const rawName = field.getAttribute('aria-label')
      || field.labels?.[0]?.textContent
      || field.placeholder || 'this field';
    const name = rawName.replace(/\s+/g, ' ')
      .replace(/\s*\(required\)\s*/i, '').trim().slice(0, 60)
      || 'this field';
    const empty = !String(field.value || '').trim();
    const note = document.createElement('span');
    note.className = 'sg-field-error';
    note.id = `sg-err-${++nextId}`;
    note.textContent = !empty
      ? `Check “${name}” and try again.`
      : field.tagName === 'SELECT'
        ? `Pick something for “${name}” first.`
        : `Add something in “${name}” first.`;
    note._sgField = field;
    field.dataset.sgErrorNote = note.id;
    const described = (field.getAttribute('aria-describedby') || '')
      .split(/\s+/).filter(Boolean);
    if (!described.includes(note.id)) described.push(note.id);
    field.setAttribute('aria-describedby', described.join(' '));
    field.setAttribute('aria-errormessage', note.id);
    const mark = field.nextElementSibling;
    if (mark?.classList.contains('sg-required-mark')) mark.after(note);
    else field.after(note);
  }
}

export function enhanceSurface(root) {
  if (!root || !root.querySelectorAll) return;
  fixLabels(root);
  fixRequiredMarks(root);
  fixInvalidNotes(root);
  fixFieldSemantics(root);
  fixLongCardText(root);
  fixClampedTitles(root);
  fixDuplicateNames(root);
  fixIconTitles(root);
  fixNewTabNotes(root);
  fixLoading(root);
  fixProse(root);
  fixDuplicateTitle(root);
  fixEmptyStates(root);
  fixRawJson(root);
  fixHierarchy(root);
}

const observed = new WeakSet();

/** Observe a tool container and keep its surface composed as it renders.
 * FIX5-SCREENS: enhance in the MutationObserver microtask, before the
 * browser paints the mutation. The old 60 ms debounce painted the raw
 * render first — duplicate title visible, long prose uncollapsed,
 * "Loading…" as one text line — then restructured it under the reader
 * (measured CLS Email 0.068, Night 0.057, Workflows 0.034 from that
 * one delayed pass). Composition is part of rendering, not a later
 * fix-up. takeRecords() drains the mutations the pass itself made so
 * it does not re-trigger itself. */
export function observeSurface(container) {
  if (!container || observed.has(container)) return;
  observed.add(container);
  let enhancing = false;
  const run = () => {
    if (enhancing) return;
    enhancing = true;
    try { enhanceSurface(container); } finally {
      enhancing = false;
      observer.takeRecords();
    }
  };
  const observer = new MutationObserver(run);
  // FIX45-C: aria-invalid is set by attribute, not childList —
// without this the error note would wait for an unrelated render.
  observer.observe(container, { childList: true, subtree: true,
    attributes: true, attributeFilter: ['aria-invalid'] });
  run();
}

/** FIX6-SCREENS: remembered settled shape. A filled account's
 * lists settle far taller than the empty-state reserves, so the
 * first paint bounced everything below (Home notes CLS 0.333).
 * Loaders remember how many rows settled last time and render
 * that many skeleton rows/cards on the next open; a first-ever
 * visit falls back to a small shaped skeleton, never one line. */
export function rememberedCount(key, fallback) {
  try {
    const n = Number(localStorage.getItem(`sg-shape-${key}`));
    return Number.isInteger(n) && n >= 0 && n <= 60 ? n : fallback;
  } catch { return fallback; }
}
export function rememberCount(key, n) {
  try { localStorage.setItem(`sg-shape-${key}`, String(Math.max(0, Math.min(60, n | 0)))); }
  catch { /* private mode: shape lasts for this view only */ }
}
export function skeletonRows(n, cls = 'sg-skel-row', label = 'Loading…') {
  if (!n) return `<p class="settings-hint" role="status">${label}</p>`;
  return `<span class="sr-only" role="status">${label}</span>`
    + `<div class="sg-skel-rows" aria-hidden="true">${`<div class="${cls}"></div>`.repeat(n)}</div>`;
}
export function skeletonCards(n, label = 'Loading…') {
  if (!n) return `<p class="settings-hint" role="status">${label}</p>`;
  // Cards only: the caller's grid container shapes them like the
  // settled cards (a nested grid would sit in one cell).
  return `<span class="sr-only" role="status">${label}</span>`
    + '<div class="sg-skel-card" aria-hidden="true"></div>'.repeat(n);
}
