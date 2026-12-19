/**
 * Shared utility + DOM helper functions.
 * This is the single source of truth for shared helpers (utils.js and the
 * former dom.js were merged to remove duplicated exports like $, $$,
 * createEl, debounce, trapFocus and the class helpers).
 */
export function webLink(value) {
  if (typeof value !== 'string') return '';
  try {
    const url = new URL(value);
    return ['https:', 'http:'].includes(url.protocol) && !url.username && !url.password ? url.href : '';
  } catch {
    return '';
  }
}


import { FILE_ICON_MAP, SUPPORTED_FILE_EXTENSIONS, NON_CHAT_MARKERS } from './constants.js';

/**
 * Shorthand for document.querySelector
 */
export const $ = (selector) => document.querySelector(selector);


/**
 * Escape HTML special characters to prevent XSS.
 */
/** "1 file" / "3 files" — never the lazy "file(s)" in user copy. */
export function plural(count, one, many = `${one}s`) {
  const n = Number(count) || 0;
  return `${n.toLocaleString('en-IN')} ${n === 1 ? one : many}`;
}

export function escapeHtml(str) {
  return String(str ?? '').replace(/[&<>"']/g, (c) => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  }[c]));
}

/**
 * Copy text, including on a phone paired over plain-HTTP LAN where
 * navigator.clipboard does not exist (insecure context) — every
 * Copy button in chat used to fail there. Falls back to a hidden
 * textarea + execCommand, restoring focus and any selection.
 * Throws only when both routes fail, so callers keep their honest
 * "could not copy" message.
 */
export async function copyTextToClipboard(text) {
  const value = String(text ?? '');
  if (navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(value);
      return;
    } catch { /* permission denied: try the fallback below */ }
  }
  const area = document.createElement('textarea');
  area.value = value;
  area.setAttribute('readonly', '');
  area.style.position = 'fixed';
  area.style.opacity = '0';
  const selection = document.getSelection();
  const ranges = selection
    ? Array.from({ length: selection.rangeCount }, (_, i) => selection.getRangeAt(i))
    : [];
  const focused = document.activeElement;
  document.body.appendChild(area);
  try {
    area.focus({ preventScroll: true });
    area.select();
    area.setSelectionRange(0, value.length);
    if (!document.execCommand('copy')) throw new Error('Clipboard unavailable');
  } finally {
    area.remove();
    if (selection && ranges.length) {
      selection.removeAllRanges();
      for (const range of ranges) selection.addRange(range);
    }
    if (focused?.isConnected && focused !== document.body) {
      focused.focus({ preventScroll: true });
    }
  }
}

/**
 * FIX36-A: replace a textarea range as a real edit, so Ctrl+Z
 * undoes it. Assigning .value (and setRangeText) silently killed
 * the undo stack: an emoji/slash/format/quote insertion could not
 * be undone and earlier typing was no longer undoable either.
 * execCommand('insertText') is the one route browsers record in
 * the native undo history (verified Chromium: undo+redo restore
 * text and selection); fall back to setRangeText where it fails.
 * Fires 'input' natively on the execCommand route; callers that
 * also dispatch it are idempotent (resize/draft-save).
 */
export function replaceTextareaRange(textarea, start, end, text) {
  const value = String(text ?? '');
  textarea.focus({ preventScroll: true });
  textarea.setSelectionRange(start, end);
  let done = false;
  try {
    done = value
      ? document.execCommand('insertText', false, value)
      : document.execCommand('delete', false, null);
  } catch { done = false; }
  if (!done || textarea.value.slice(start, start + value.length) !== value) {
    textarea.setRangeText(value, start, end, 'end');
  }
  const caret = start + value.length;
  textarea.setSelectionRange(caret, caret);
}

/**
 * Plain words for a tool name (owner law: plain language first,
 * developer depth one click deeper). Approval prompts and the agent
 * run log showed raw names like "create_automation" to beginners;
 * the technical name stays available as a title/tooltip.
 */
const PLAIN_TOOL_NAMES = {
  create_note: 'create a note',
  update_note: 'update your note',
  delete_note: 'delete your note',
  create_automation: 'set up an automation draft',
  set_automation_enabled: 'turn an automation on or off',
  delete_automation: 'delete an automation',
  create_workflow: 'set up a workflow draft',
  update_workflow: 'update your workflow',
  set_workflow_enabled: 'turn a workflow on or off',
  delete_workflow: 'delete a workflow',
  run_workflow: 'run your workflow',
  test_workflow_node: 'test one workflow step',
  delegate_to_agent: 'hand this task to your agent',
  cancel_delegation: 'stop the delegated task',
  create_artifact: 'create it for you',
  update_artifact: 'update your saved work',
  delete_artifact: 'delete your saved work',
  publish_artifact: 'publish your page',
  email_create_draft: 'draft an email (not sent)',
  calendar_create_event: 'create a calendar event',
  calendar_delete_event: 'delete a calendar event',
  memory_save: 'save this to memory',
  create_task: 'add a task',
  create_goal: 'set a goal',
  create_project: 'create a project',
  delete_life_entry: 'delete a life entry',
  add_life_entry: 'add a life entry',
};

export function plainToolName(name) {
  const raw = String(name || '').trim();
  if (!raw) return 'do this';
  return PLAIN_TOOL_NAMES[raw] || raw.replace(/[_-]+/g, ' ');
}

/**
 * Q1-CALM: one plain line naming what a tool call is about — the
 * title/name/path/query a person recognises — or '' when the
 * arguments carry nothing recognisable. Raw JSON arguments are
 * developer depth and belong one click deeper (details), never in
 * the main transcript flow. Accepts the args object, or text that
 * embeds JSON (approval previews, recorded steps).
 */
export function plainToolSubject(args) {
  let obj = args;
  if (typeof args === 'string') {
    const match = args.match(/\{[\s\S]*\}/);
    if (!match) return '';
    try { obj = JSON.parse(match[0]); } catch {
      // Python-repr previews ({'title': 'x'}) from the tray.
      const found = match[0].match(
        /'(?:title|name|path|query|task)'\s*:\s*'([^']{1,80})'/);
      return found ? found[1] : '';
    }
  }
  if (!obj || typeof obj !== 'object') return '';
  for (const key of ['title', 'name', 'path', 'query', 'task', 'subject']) {
    const value = obj[key];
    if (typeof value === 'string' && value.trim()) {
      return value.trim().slice(0, 80);
    }
  }
  return '';
}

/**
 * Format bytes to human-readable string.
 */
export function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

/**
 * Extract file extension from filename.
 */
export function extOf(filename) {
  const parts = filename.split('.');
  return parts.length > 1 ? parts.pop().toLowerCase() : '';
}


/**
 * Format ISO timestamp to local time string (HH:MM).
 */
export function formatTime(iso) {
  if (!iso) return '';
  try {
    const date = new Date(iso.endsWith('Z') ? iso : iso + 'Z');
    return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  } catch {
    return '';
  }
}

/**
 * Get current time as HH:MM string.
 */
export function nowTime() {
  return new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

/**
 * Bucket an ISO date string into a human-readable category.
 */
export function bucketFor(isoDate) {
  const d = new Date(isoDate.endsWith('Z') ? isoDate : isoDate + 'Z');
  const now = new Date();
  const diffDays = Math.floor((now - d) / 86400000);

  if (diffDays <= 0) return 'Today';
  if (diffDays === 1) return 'Yesterday';
  if (diffDays <= 7) return 'Previous 7 days';
  if (diffDays <= 30) return 'Previous 30 days';
  return 'Older';
}

/**
 * Debounce function execution.
 */
export function debounce(fn, delay) {
  let timeoutId;
  return (...args) => {
    clearTimeout(timeoutId);
    timeoutId = setTimeout(() => fn(...args), delay);
  };
}

let workspaceDraftUnloadWired = false;

export function setWorkspaceDraftStatus(root, dirty, { warnOnUnload = true } = {}) {
  root.toggleAttribute('data-workspace-own-unload', !warnOnUnload);
  const value = String(dirty);
  if (root.dataset.workspaceDraft === value) return;
  root.dataset.workspaceDraft = value;
  root.dispatchEvent(new Event('sangam:workspace-draft-changed', { bubbles: true }));
  if (!workspaceDraftUnloadWired) {
    workspaceDraftUnloadWired = true;
    window.addEventListener('beforeunload', (event) => {
      if (!document.querySelector('[data-workspace-draft="true"]:not([data-workspace-own-unload])')) return;
      event.preventDefault();
      event.returnValue = '';
    });
  }
}


/**
 * Generate a random ID string.
 */
export function generateId(prefix = '') {
  return `${prefix}${Math.random().toString(36).slice(2, 9)}`;
}


/**
 * Check if value is a plain object.
 */
export function isPlainObject(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}


/**
 * Sleep for specified milliseconds.
 */
export function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

/**
 * Retry a promise-returning function with exponential backoff.
 */
export async function retry(fn, options = {}) {
  const {
    retries = 3,
    baseDelay = 1000,
    maxDelay = 10000,
    shouldRetry = () => true,
  } = options;

  let lastError;
  for (let attempt = 0; attempt <= retries; attempt++) {
    try {
      return await fn();
    } catch (error) {
      lastError = error;
      if (attempt === retries || !shouldRetry(error)) break;

      const delay = Math.min(baseDelay * Math.pow(2, attempt), maxDelay);
      await sleep(delay);
    }
  }
  throw lastError;
}


/**
 * Trap focus within an element (for modals).
 */
export function trapFocus(element) {
  const focusable = element.querySelectorAll(
    'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"]):not([disabled])'
  );

  const first = focusable[0];
  const last = focusable[focusable.length - 1];

  function handleTab(e) {
    if (e.key !== 'Tab') return;

    if (e.shiftKey) {
      if (document.activeElement === first) {
        e.preventDefault();
        last.focus();
      }
    } else {
      if (document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    }
  }

  element.addEventListener('keydown', handleTab);
  return () => element.removeEventListener('keydown', handleTab);
}

/**
 * Whether smooth scrolling should be suppressed (SG-0033).
 *
 * CSS `@media (prefers-reduced-motion: reduce)` only governs the CSS
 * `scroll-behavior` property — it does NOT change a JS
 * `scrollIntoView({ behavior: 'smooth' })` call. Callers that scroll
 * from JS must ask here and use 'auto' when this returns true.
 * True when the OS preference is reduce OR the user turned on the
 * in-app reduce-motion setting (appearance.js mirrors it onto
 * `data-reduce-motion` on <body>).
 */
export function prefersReducedMotion() {
  try {
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return true;
  } catch { /* matchMedia unavailable (non-browser env) — fall through. */ }
  return typeof document !== 'undefined' && !!document.body?.hasAttribute('data-reduce-motion');
}

/**
 * Create an element with attributes and children.
 * @param {string} tag - Tag name
 * @param {Object} props - Properties: class, id, dataset, style, etc.
 * @param {string|Node|Array} children - HTML string, node, or array of nodes
 * @returns {HTMLElement}
 */
export function createEl(tag, props = {}, children = '') {
  const el = document.createElement(tag);

  Object.entries(props).forEach(([key, value]) => {
    if (key === 'class') el.className = value;
    else if (key === 'dataset') Object.assign(el.dataset, value);
    else if (key === 'style') Object.assign(el.style, value);
    else if (key.startsWith('on') && typeof value === 'function') {
      el.addEventListener(key.slice(2).toLowerCase(), value);
    } else {
      el.setAttribute(key, value);
    }
  });

  if (typeof children === 'string') {
    el.insertAdjacentHTML('beforeend', children);
  } else if (children instanceof Node) {
    el.appendChild(children);
  } else if (Array.isArray(children)) {
    children.forEach((child) => {
      if (child instanceof Node) el.appendChild(child);
      else el.insertAdjacentHTML('beforeend', child);
    });
  }

  return el;
}

/**
 * Add class(es) to element.
 */
export function addClass(el, ...classes) {
  if (el) el.classList.add(...classes);
}

/**
 * Remove class(es) from element.
 */
export function removeClass(el, ...classes) {
  if (el) el.classList.remove(...classes);
}

/**
 * Toggle class on element.
 */
export function toggleClass(el, className, force) {
  if (el) el.classList.toggle(className, force);
}

/**
 * Check if element has class.
 */
export function hasClass(el, className) {
  return el?.classList.contains(className) ?? false;
}

/**
 * Remove all children from an element.
 */
export function empty(el) {
  if (!el) return;
  while (el.firstChild) {
    el.removeChild(el.firstChild);
  }
}


/**
 * Get data attribute value.
 */
export function getData(el, key) {
  return el?.dataset[key];
}

/**
 * Set data attribute.
 */
export function setData(el, key, value) {
  if (!el) return;
  el.dataset[key] = value;
}

/**
 * Show element (removes hidden state).
 */
export function show(el, display = '') {
  if (!el) return;
  el.style.display = display || (el.tagName === 'TR' ? 'table-row' : el.tagName === 'TD' ? 'table-cell' : '');
  el.classList.remove('hidden');
}

/**
 * Hide element (adds hidden state).
 */
export function hide(el) {
  if (!el) return;
  el.style.display = 'none';
  el.classList.add('hidden');
}

/**
 * Toggle element visibility.
 */
export function toggle(el, force) {
  if (!el) return;
  const hidden = el.classList.contains('hidden');
  if (force === undefined) force = hidden;
  if (force) show(el); else hide(el);
}

/**
 * Lock/unlock body scroll (for modals) using a reference counter so nested
 * overlays don't unlock the page early.
 */
let _scrollLockCount = 0;
export function lockBodyScroll() {
  _scrollLockCount++;
  if (_scrollLockCount === 1) {
    document.body.style.overflow = 'hidden';
  }
}

export function unlockBodyScroll() {
  _scrollLockCount = Math.max(0, _scrollLockCount - 1);
  if (_scrollLockCount === 0) {
    document.body.style.overflow = '';
  }
}

/**
 * P15-UI8: a repeated card wall (skill-card buttons, template grids,
 * saved-prompt actions) is ONE Tab stop, not one per card — the same
 * pattern the switch list (P13-UI6) and Extensions card links
 * (P14-UI7) already use, shared so every wall behaves identically.
 * Arrow keys move within the group (Right/Down forward, Left/Up
 * back), Home/End jump, Enter/Space still activate the focused
 * control, and every control stays clickable. Clicking or focusing a
 * control makes it the Tab stop, so Tab returns there. Hidden
 * (filtered-out) and disabled controls never join the group; call
 * again after re-rendering or filtering to re-sync.
 */
const _rovingGroups = new WeakMap();
export function syncRovingTabStops(container, selector, preferred) {
  if (!container) return;
  const items = () => [...container.querySelectorAll(selector)]
    .filter((el) => !el.disabled && el.getClientRects().length > 0);
  const visible = items();
  // P16-UI9: a list can render while its panel is still hidden
  // (notebooks load before the section shows). Bailing then left
  // every action a Tab stop once shown. Assign stops from all
  // enabled matches in that case — hidden controls are not tabbable
  // anyway — and still wire the listeners below.
  const list = visible.length ? visible
    : [...container.querySelectorAll(selector)].filter((el) => !el.disabled);
  if (!list.length) return;
  const active = preferred && list.includes(preferred) ? preferred : list[0];
  list.forEach((el) => { el.tabIndex = el === active ? 0 : -1; });
  let wired = _rovingGroups.get(container);
  if (!wired) { wired = new Set(); _rovingGroups.set(container, wired); }
  if (wired.has(selector)) return;
  wired.add(selector);
  container.addEventListener('keydown', (e) => {
    const current = e.target.closest?.(selector);
    if (!current || !container.contains(current)) return;
    const group = items();
    const index = group.indexOf(current);
    if (index < 0) return;
    const target = (e.key === 'ArrowDown' || e.key === 'ArrowRight') ? group[index + 1]
      : (e.key === 'ArrowUp' || e.key === 'ArrowLeft') ? group[index - 1]
      : e.key === 'Home' ? group[0]
      : e.key === 'End' ? group.at(-1)
      : null;
    if (!target) return;
    e.preventDefault();
    syncRovingTabStops(container, selector, target);
    target.focus();
  });
  container.addEventListener('focusin', (e) => {
    const current = e.target.closest?.(selector);
    if (current && container.contains(current)) {
      syncRovingTabStops(container, selector, current);
    }
  });
}
