/**
 * Composer triggers (P7-11b): @ models/context, # knowledge/URL,
 * $ skills, : emoji. Ideas adapted from the reference checklist;
 * Sangam-native code.
 *
 * - `@model` switches the workspace model (callback), `@chat:` /
 *   `@file:` insert a context reference token the user can see/edit.
 * - `#knowledge` inserts a knowledge reference; `#https://…` offers
 *   URL ingestion via callback.
 * - `$skill` inserts the skill invocation text.
 * - `:emoji` inserts the emoji character.
 * Keyboard mirrors the slash menu: ↑↓, Enter/Tab select, Esc close.
 */
import { escapeHtml, replaceTextareaRange, syncScrollFade } from '../../shared/utils.js';
import { apiFetch } from '../../shared/http.js';
import { getModels, getProviderInfo } from '../../core/state.js';
import { popOverlayHistory, pushOverlayHistory } from '../../shared/focus_trap.js';


export const EMOJI = [
  ['smile', '😊'], ['laugh', '😂'], ['heart', '❤️'], ['thumbs-up', '👍'],
  ['thumbs-down', '👎'], ['fire', '🔥'], ['star', '⭐'], ['check', '✅'],
  ['cross', '❌'], ['warning', '⚠️'], ['idea', '💡'], ['rocket', '🚀'],
  ['eyes', '👀'], ['thinking', '🤔'], ['party', '🎉'], ['pray', '🙏'],
  ['clap', '👏'], ['wave', '👋'], ['ok', '👌'], ['100', '💯'],
  ['book', '📚'], ['code', '💻'], ['bug', '🐛'], ['sparkles', '✨'],
];

// FIX2-CHAT: caches expire and a failed load is never cached —
// before, one transient failure (or a skill/folder added later)
// left the $/# menus empty until a full reload.
const TRIGGER_CACHE_MS = 60000;
let skillsCache = null;
let skillsCacheAt = 0;
async function loadSkills() {
  if (skillsCache && Date.now() - skillsCacheAt < TRIGGER_CACHE_MS) return skillsCache;
  try {
    const data = await (await apiFetch('/skills')).json();
    const list = Array.isArray(data) ? data : (data.skills || data.items || []);
    skillsCache = list.map((s) => ({
      name: String(s.name || s.title || s.id || ''),
      desc: String(s.description || ''),
    })).filter((s) => s.name);
    skillsCacheAt = Date.now();
  } catch { return skillsCache || []; }
  return skillsCache;
}

let knowledgeCache = null;
let knowledgeCacheAt = 0;
async function loadKnowledge() {
  if (knowledgeCache && Date.now() - knowledgeCacheAt < TRIGGER_CACHE_MS) return knowledgeCache;
  try {
    const data = await (await apiFetch('/knowledge/watched-folders')).json();
    const list = Array.isArray(data) ? data : (data.folders || data.sources || []);
    knowledgeCache = list.map((f) => ({
      name: String(f.name || f.label || f.path || f.id || ''),
      desc: 'Watched knowledge folder',
    })).filter((f) => f.name);
    knowledgeCacheAt = Date.now();
  } catch { return knowledgeCache || []; }
  return knowledgeCache;
}

/** Pure matcher (exported for tests): trigger char + query at cursor. */
export function matchTrigger(beforeCursor) {
  const match = /(?:^|\s)([@#$:])([a-zA-Z0-9._\-/]*)$/.exec(beforeCursor || '');
  if (!match) return null;
  // ':' only for emoji words (avoid times/URLs), '$' not for prices.
  if (match[1] === ':' && !/^[a-z][a-z0-9-]*$/.test(match[2])) return null;
  if (match[1] === '$' && /^[0-9]/.test(match[2])) return null;
  return { trigger: match[1], query: match[2].toLowerCase(),
           start: beforeCursor.length - match[2].length - 1 };
}

// Same plain lines as the model menu (models.js AUTO_PLAIN).
const AUTO_PLAIN = {
  auto: 'Best balance for each message',
  'auto/cheap': 'Lowest cost — free and local first',
  'auto/fast': 'Fastest replies',
  'auto/coding': 'Best for code',
  'auto/thrifty': 'Free or on this computer only',
};

let triggerMenuSeq = 0;
export function initComposerTriggers(textarea, signal, {
  onModel, onUrl, onReference,
} = {}) {
  if (!textarea?.isConnected || signal?.aborted || textarea.dataset.triggersInit === '1') return;
  textarea.dataset.triggersInit = '1';
  const composer = textarea.closest('.composer') || textarea.parentElement;
  const menu = document.createElement('div');
  menu.className = 'trigger-menu hidden';
  menu.id = `triggerMenu-${++triggerMenuSeq}`;
  menu.setAttribute('role', 'listbox');
  menu.setAttribute('aria-label', 'Composer triggers');
  composer.appendChild(menu);
  signal?.addEventListener('abort', () => {
    close();
    menu.remove(); delete textarea.dataset.triggersInit;
  }, { once: true });

  let items = [];
  let active = 0;
  let current = null;

  function close() {
    popOverlayHistory(close); // RP-E: Back closes the menu only
    menu.classList.add('hidden'); menu.innerHTML = ''; items = []; current = null;
    if (textarea.getAttribute('aria-controls') === menu.id) {
      textarea.removeAttribute('aria-controls');
      textarea.removeAttribute('aria-activedescendant');
    }
  }
  function syncFade() {
    syncScrollFade(menu);
  }
  menu.addEventListener('scroll', syncFade, { passive: true, signal });

  // FIX40-A: a disabled hint row is never the active option
  // (see slash.js) — "#https://…" rendered highlighted and
  // aria-activedescendant named it, yet Enter did nothing.
  const selectable = (item) => !item.disabled;
  function moveActive(delta) {
    if (!items.some(selectable)) { active = -1; return; }
    let next = active;
    do { next = (next + delta + items.length) % items.length; }
    while (!selectable(items[next]));
    active = next;
  }
  function render() {
    if (!items.length) { close(); return; }
    if (active >= items.length) active = items.length - 1;
    if (active >= 0 && !selectable(items[active])) moveActive(1);
    menu.innerHTML = items.map((item, i) => `
      <button type="button" class="slash-item${i === active ? ' active' : ''}" role="option" tabindex="-1"
        id="${menu.id}-option-${i}"${item.disabled ? ' aria-disabled="true"' : ''}
        aria-selected="${i === active}" data-idx="${i}">
        <span><strong>${escapeHtml(item.label)}</strong><small>${escapeHtml(item.desc || '')}</small></span>
        <span class="slash-item-label">${escapeHtml(item.kind)}</span>
      </button>`).join('')
      + '<div class="slash-hint">↑↓ navigate · Enter or Tab select · Esc close</div>';
    menu.classList.remove('hidden');
    pushOverlayHistory(close);
    menu.style.maxHeight = `${Math.max(120, Math.min(320,
      composer.getBoundingClientRect().top - 16))}px`;
    menu.querySelector('.slash-item.active')?.scrollIntoView({ block: 'nearest' });
    syncFade();
    textarea.setAttribute('aria-controls', menu.id);
    if (active >= 0) {
      textarea.setAttribute('aria-activedescendant', `${menu.id}-option-${active}`);
    } else textarea.removeAttribute('aria-activedescendant');
    menu.querySelectorAll('.slash-item').forEach((btn, i) => {
      // FIX40-A: hover moves the one highlight (see slash.js —
      // no hover style existed, Enter ran the lit row instead
      // of the pointed one). Disabled hints never light up.
      btn.addEventListener('mouseenter', () => {
        if (!selectable(items[i]) || active === i) return;
        active = i;
        menu.querySelectorAll('.slash-item').forEach((el, j) => {
          el.classList.toggle('active', j === active);
          el.setAttribute('aria-selected', String(j === active));
        });
        textarea.setAttribute('aria-activedescendant',
          `${menu.id}-option-${active}`);
      });
      btn.addEventListener('mousedown', (e) => {
        e.preventDefault(); run(items[Number(btn.dataset.idx)]);
      });
    });
  }

  function replaceToken(text) {
    const value = textarea.value;
    const pos = textarea.selectionStart ?? value.length;
    // FIX7-CHAT: stale caret guard, same as the slash menu — the
    // token must still end at the caret or nothing is replaced.
    const found = matchTrigger(value.slice(0, pos));
    // FIX37-A: exact token end at a collapsed caret only —
    // ArrowLeft then Enter replaced ":smil" and left "hello 😊e".
    if (!found || !current || found.start !== current.start
        || found.trigger !== current.trigger
        || pos !== current.start + 1 + current.query.length
        || textarea.selectionEnd !== pos) {
      close();
      return false;
    }
    // FIX36-A: undoable edit, not a .value assignment.
    replaceTextareaRange(textarea, current.start, pos, text);
    textarea.dispatchEvent(new Event('input', { bubbles: true }));
    textarea.focus();
    return true;
  }

  function run(item) {
    // FIX19-CONTENT: hint rows ("No skills found", "#https://…")
    // were selectable and inserted nonsense ("Use the skill
    // skill: ", "[knowledge: url]"). They explain; they do not run.
    if (!item || !current || item.disabled) return;
    const trigger = current.trigger;
    let replaced;
    if (item.kind === 'model' && onModel) { replaced = replaceToken(''); if (replaced) onModel(item.id); }
    else if (item.kind === 'url' && onUrl) { replaced = replaceToken(''); if (replaced) onUrl(item.id); }
    else if (trigger === ':') replaced = replaceToken(item.id);
    else if (trigger === '$') replaced = replaceToken(`Use the ${item.id} skill: `);
    else if (trigger === '#') replaced = replaceToken(`[knowledge: ${item.id}] `);
    else replaced = replaceToken(`@${item.id} `);
    if (!replaced) return;
    if (onReference && item.kind !== 'model') onReference(item);
    close();
  }

  async function buildItems(trigger, query) {
    const q = query.toLowerCase();
    const hit = (name) => !q || name.toLowerCase().includes(q);
    if (trigger === '@') {
      const models = (getModels() || [])
        .filter((m) => hit(m.id) || hit(m.name || ''))
        .slice(0, 8)
        // FIX26-A: plain words, not raw model ids.
        .map((m) => ({ id: m.id, label: `@${m.name || m.id}`,
          desc: AUTO_PLAIN[m.id] || getProviderInfo(m.provider).label,
          kind: 'model' }));
      const found = [...models,
        { id: 'chat', label: '@chat', desc: 'Adds @chat — then type which chat you mean', kind: 'context' },
        { id: 'file', label: '@file', desc: 'Adds @file — then type which file you mean', kind: 'context' }]
        .filter((i) => hit(i.id) || i.kind === 'model');
      // FIX27-A: no match closed silently, Enter sent "@token".
      return found.length ? found
        : [{ id: 'none', label: 'No matching model', kind: 'model', disabled: true,
             desc: 'Esc closes — Enter then sends your message as written' }];
    }
    if (trigger === '#') {
      const folders = (await loadKnowledge()).filter((f) => hit(f.name)).slice(0, 8)
        .map((f) => ({ id: f.name, label: `#${f.name}`, desc: f.desc, kind: 'knowledge' }));
      const urlItem = /^https?:/.test(query)
        ? [{ id: query, label: `#${query}`, desc: 'Save this web page into Knowledge', kind: 'url' }]
        : [{ id: 'url', label: '#https://…', desc: 'Type a web address after # to save that page', kind: 'knowledge', disabled: true }];
      return [...folders, ...urlItem];
    }
    if (trigger === '$') {
      const skills = (await loadSkills()).filter((s) => hit(s.name)).slice(0, 10)
        .map((s) => ({ id: s.name, label: `$${s.name}`, desc: s.desc, kind: 'skill' }));
      return skills.length ? skills
        : [{ id: 'skill', label: '$skill', desc: 'No skills found — add one in Library', kind: 'skill', disabled: true }];
    }
    const emoji = EMOJI.filter(([name]) => hit(name)).slice(0, 10)
      .map(([name, char]) => ({ id: char, label: `${char} :${name}:`, desc: name, kind: 'emoji' }));
    return emoji.length ? emoji
      : [{ id: 'none', label: 'No matching emoji', kind: 'emoji', disabled: true,
           desc: 'Esc closes — Enter then sends your message as written' }];
  }

  textarea.addEventListener('input', async () => {
    const pos = textarea.selectionStart ?? textarea.value.length;
    const found = matchTrigger(textarea.value.slice(0, pos));
    if (!found) { close(); return; }
    current = found;
    items = await buildItems(found.trigger, found.query);
    if (current !== found) return; // superseded while loading
    // FIX40-A: -1 when only a disabled hint exists.
    active = items.findIndex(selectable);
    menu.scrollTop = 0;
    render();
  }, { signal });

  // FIX37-A: caret/selection leaving the token end closes the
  // menu at once (see slash.js) instead of corrupting the draft
  // or swallowing Enter on a stale token.
  document.addEventListener('selectionchange', () => {
    if (menu.classList.contains('hidden') || !current) return;
    const end = current.start + 1 + current.query.length;
    if (document.activeElement !== textarea
        || textarea.selectionStart !== end
        || textarea.selectionEnd !== end) close();
  }, { signal });

  textarea.addEventListener('keydown', (e) => {
    if (e.isComposing || e.keyCode === 229 || menu.classList.contains('hidden')) return;
    // FIX39-A: only plain keys drive the menu. Shift+Enter is the
    // newline/send key, Ctrl+Enter sends, Shift+Tab moves focus
    // back, Shift/Ctrl+arrows/Home/End edit the selection — the
    // menu used to swallow all of them and run/insert instead
    // ("keep /chat" + Shift+Enter ran /chat, deleting the token).
    if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
    if (e.key === 'ArrowDown') {
      e.preventDefault(); e.stopImmediatePropagation();
      moveActive(1); render(); // FIX40-A: skip disabled hints
    } else if (e.key === 'ArrowUp') {
      e.preventDefault(); e.stopImmediatePropagation();
      moveActive(-1); render();
    } else if (['Home', 'End', 'PageDown', 'PageUp'].includes(e.key)) {
      // FIX37-A: parity with the slash/model/More menus — these
      // were no-ops or moved the caret out from under the menu.
      e.preventDefault(); e.stopImmediatePropagation();
      const page = Math.max(1, Math.floor(menu.clientHeight / 48));
      // FIX40-A: Home/End/Page land on selectable rows only.
      if (e.key === 'Home') active = items.findIndex(selectable);
      else if (e.key === 'End') {
        active = items.length - 1
          - [...items].reverse().findIndex(selectable);
        if (!items.some(selectable)) active = -1;
      } else {
        const dir = e.key === 'PageDown' ? 1 : -1;
        active = Math.max(0, Math.min(items.length - 1,
          Math.max(active, 0) + dir * page));
        if (!selectable(items[active])) moveActive(dir);
      }
      render();
    } else if (e.key === 'Enter' || e.key === 'Tab') {
      e.preventDefault(); e.stopImmediatePropagation();
      run(items[active]);
    } else if (e.key === 'Escape') {
      e.preventDefault(); e.stopImmediatePropagation();
      close();
    }
  }, { capture: true, signal });

  // FIX39-A: focus leaving the composer (Shift+Tab, Tab, click
  // into another control) closes the menu — selectionchange does
  // not fire when the selection itself is unchanged, so the menu
  // hung open over the page. Menu mousedown preventDefaults, so
  // mouse selection never blurs first.
  textarea.addEventListener('blur', close, { signal });

  document.addEventListener('click', (e) => {
    if (!menu.classList.contains('hidden') && !menu.contains(e.target) && e.target !== textarea) close();
  }, { signal });
}
