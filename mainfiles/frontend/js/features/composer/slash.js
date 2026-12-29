/**
 * Composer slash-command menu (UX-refine wave).
 *
 * Type "/" at the start of the composer (or after a space) and a menu of
 * real commands appears. Every command maps to an EXISTING frontend action
 * — a composer mode, a tools toggle, an existing destination, or Settings.
 * No command invents a backend endpoint and none opens a new destination.
 *
 * Keyboard: ArrowUp/ArrowDown to move, Enter/Tab to run, Esc to close.
 * The keydown handler is registered in the capture phase and calls
 * stopImmediatePropagation() while the menu is open, so Enter runs the
 * highlighted command instead of sending the message.
 */
import { showToast } from '../../shared/toast.js';
import { escapeHtml, replaceTextareaRange, syncScrollFade } from '../../shared/utils.js';
import { modeUnavailableReason } from './popovers.js';
import { popOverlayHistory, pushOverlayHistory } from '../../shared/focus_trap.js';


const MODE_COMMANDS = [
  { cmd: 'chat', label: 'Chat', desc: 'Normal conversation mode', run: () => setMode('chat') },
  { cmd: 'think', label: 'Think', desc: 'Enable the model’s adjustable reasoning',
    unavailable: () => modeUnavailableReason('think'), run: () => setMode('think') },
  { cmd: 'agent', label: 'Agent', desc: 'Agent mode', unavailable: () => modeUnavailableReason('agent'),
    run: () => setMode('agent') },
  { cmd: 'research', label: 'Research', desc: 'Web research with citations',
    unavailable: () => modeUnavailableReason('research'), run: () => setMode('research') },
  { cmd: 'analyze', label: 'Analyze', desc: 'Look closely at the facts, the reasons, and what is still unsure', run: () => setMode('analyze') },
  { cmd: 'council', label: 'Council (one model, three views)', desc: 'The same model answers as Skeptic, Builder and Pragmatist over 3 rounds (about 9 calls, slower and costlier than one reply), then votes — one-off, not a team, not multi-model',
    unavailable: () => modeUnavailableReason('council'), run: () => setMode('council') },
  { cmd: 'search', label: 'Search the web', desc: 'Switch to Research mode',
    unavailable: () => modeUnavailableReason('research'), run: () => setMode('research') },
];

// P3-23 (#89 anatomy, SVG-only): "explain as a figure" — inserts the
// figure-mode scaffold into the composer (a prompt insert, not a mode
// switch: the user sends it in whichever mode is active, chat or
// research). The model answers by inventing a physical object whose
// working IS the concept and emitting ONE fenced ```figure block.
const FIGURE_SCAFFOLD = `Explain this as a working figure: invent a physical object whose working IS the concept (e.g. a cache key becomes a pin-tumbler lock that only turns when every pin matches), model it as a small state model, and emit ONE fenced \`\`\`figure block with the JSON model — nothing else in the block. Schema: {"kind":"figure","version":1,"title":"…","hint":"…","concept":"…","state":{"cut":{"min":1,"max":4,"default":1,"step":1}},"constants":{},"parts":[{"id":"body","shape":"box","at":[0,0,0],"size":[12,2,9],"tone":"brass","label":"Body"}],"readouts":[{"id":"pins","label":"Pins at shear line","expr":"cut==2","format":"{value}/4"}],"controls":[{"state":"cut","parts":["body"],"label":"Cut"}]}. Rules: parts are axis-aligned boxes only (a coordinate may bind a state variable as {"state":"cut","scale":1,"offset":0}); no two parts may share a 3D volume (face-touching is fine); every readout number comes from its expr over the model — never hand-write one; tones are brass/steel/pin/spring/key only; no WebGL, shaders, scripts, canvas, or external references; at most 24 parts. The figure is self-audited before delivery, so keep the model small and exact. `;

const INSERT_COMMANDS = [
  { cmd: 'figure', label: 'Explain as a figure', desc: 'Insert the figure-mode prompt: the answer comes back as an interactive isometric figure', insert: FIGURE_SCAFFOLD },
];

const NAVIGATION_COMMANDS = [
  { cmd: 'compare', label: 'Compare models', desc: 'Open side-by-side model replies', run: async () => {
    const { showToolSub } = await import('../tabs/tabs.js');
    showToolSub('agents', 'data-agentsub', 'compare');
  } },
  { cmd: 'code', label: 'Open Code', desc: 'Open the Code workspace', run: () => openTool('work.code') },
  { cmd: 'write', label: 'Open Documents', desc: 'Draft and revise a document', run: () => openTool('create.documents') },
  { cmd: 'image', label: 'Open Image', desc: 'Generate and edit images', run: () => openTool('create.image') },
  { cmd: 'design', label: 'Open Design', desc: 'Create or edit a design', run: () => openTool('create.design') },
  { cmd: 'automations', label: 'Open Automations', desc: 'Schedule and manage recurring tasks', run: () => openTool('work.automations') },
  { cmd: 'calendar', label: 'Open Calendar', desc: 'View and plan events', run: () => openTool('work.calendar') },
  // REF-10 (D-REF-16-B): the promoted Data tab is slash-reachable too.
  { cmd: 'data', label: 'Open Data', desc: 'Analyse CSVs and tables (Create → Data)', run: () => openTool('create.data') },
  { cmd: 'runs', label: 'Open Activity', desc: 'What is running and what finished (Work → Activity)', run: () => openTool('work.activity') },
  { cmd: 'artifacts', label: 'Artifacts', desc: 'Browse and download saved outputs', run: () => openTool('work.artifacts') },
  { cmd: 'workflows', label: 'Open Workflows', desc: 'Build and run automations (Work → Workflows)', run: () => openTool('work.workflows') },
  { cmd: 'agents', label: 'Open Agents', desc: 'Agent teams and runs (Work → Agents)', run: () => openTool('work.agents') },
  { cmd: 'library', label: 'Open Library', desc: 'Skills, tools, extensions, templates', run: () => openTool('library') },
  { cmd: 'templates', label: 'Prompts', desc: 'Browse ready-to-edit prompts', run: () => openTool('library.templates') },
  { cmd: 'knowledge', label: 'Open Knowledge', desc: 'Memory, files, and retrieval', run: () => openTool('knowledge') },
  { cmd: 'files', label: 'Open Files', desc: 'Browse uploaded documents', run: () => openTool('knowledge.files') },
  { cmd: 'projects', label: 'Open Projects', desc: 'Organize conversations and files', run: () => openTool('knowledge.projects') },
  { cmd: 'create', label: 'Open Create', desc: 'Make images, audio, documents, designs', run: () => openTool('create') },
  { cmd: 'settings', label: 'Open Settings', desc: 'Providers, appearance, devices', run: () => openSettings() },
  { cmd: 'models', label: 'Open Models', desc: 'Browse connected model capabilities', run: () => openTool('settings.models') },
];

const COMMANDS = [...MODE_COMMANDS, ...INSERT_COMMANDS, ...NAVIGATION_COMMANDS];

async function setMode(mode) {
  const { setMode: apply } = await import('./popovers.js');
  return apply(mode);
}

async function openTool(tool) {
  const { openToolTab } = await import('../tabs/tabs.js');
  openToolTab(tool);
}

async function openSettings() {
  const { openSettings: open } = await import('../settings/open.js');
  open();
}


let slashMenuSeq = 0;
export function initSlashMenu(textarea, signal, { workspaceCommands } = {}) {
  if (!textarea?.isConnected || signal?.aborted || textarea.dataset.slashInit === '1') return;
  textarea.dataset.slashInit = '1';
  const commands = workspaceCommands ? [...workspaceCommands, ...NAVIGATION_COMMANDS] : COMMANDS;

  const composer = textarea.closest('.composer') || textarea.parentElement;
  const menu = document.createElement('div');
  menu.className = 'slash-menu hidden';
  menu.id = `slashMenu-${++slashMenuSeq}`;
  menu.setAttribute('role', 'listbox');
  menu.setAttribute('aria-label', 'Slash commands');
  composer.appendChild(menu);
  signal?.addEventListener('abort', () => {
    close();
    menu.remove();
    delete textarea.dataset.slashInit;
  }, { once: true });

  let items = [];
  let active = 0;
  let tokenStart = -1; // index in the textarea value where the "/" token starts
  let tokenEnd = -1; // caret index the token ends at; any other caret is stale

  function close() {
    popOverlayHistory(close); // RP-E: Back closes the menu only
    menu.classList.add('hidden');
    menu.innerHTML = '';
    items = [];
    tokenStart = -1;
    tokenEnd = -1;
    // FIX11-UI: hand the textarea its plain name back.
    if (textarea.getAttribute('aria-controls') === menu.id) {
      textarea.removeAttribute('aria-controls');
      textarea.removeAttribute('aria-activedescendant');
    }
  }

  function syncFade() {
    syncScrollFade(menu);
  }
  menu.addEventListener('scroll', syncFade, { passive: true, signal });

  // FIX40-A: a disabled hint row is never the active option.
  // It used to render highlighted with aria-activedescendant
  // pointing at it, so Enter looked ready and did nothing.
  // active is -1 when only the hint exists; arrows skip it.
  const selectable = (c) => !c.disabled;
  function moveActive(delta) {
    if (!items.some(selectable)) { active = -1; return; }
    let next = active;
    do { next = (next + delta + items.length) % items.length; }
    while (!selectable(items[next]));
    active = next;
  }
  // Only a new query needs new rows. Moving through the list should
  // preserve the option nodes and avoid rechecking model capabilities.
  function render(scroll = true) {
    const previous = menu.querySelector('.slash-item.active');
    const next = active >= 0 ? menu.children[active] : null;
    if (previous !== next) {
      previous?.classList.remove('active');
      previous?.setAttribute('aria-selected', 'false');
      next?.classList.add('active');
      next?.setAttribute('aria-selected', 'true');
    }
    if (next) textarea.setAttribute('aria-activedescendant', next.id);
    else textarea.removeAttribute('aria-activedescendant');
    if (scroll) next?.scrollIntoView({ block: 'nearest' });
  }
  function renderItems() {
    if (!items.length) { close(); return; }
    if (active >= items.length) active = items.length - 1;
    if (active >= 0 && !selectable(items[active])) moveActive(1);
    menu.innerHTML = items.map((c, i) => `
      <button type="button" class="slash-item${i === active ? ' active' : ''}" role="option" tabindex="-1"
        id="${menu.id}-option-${i}"${c.disabled || c.unavailable?.() ? ' aria-disabled="true"' : ''}
        aria-selected="${i === active}" data-cmd="${escapeHtml(c.cmd)}">
        <span><strong>/${escapeHtml(c.cmd)}</strong><small>${escapeHtml(c.unavailable?.() || c.desc)}</small></span>
        <span class="slash-item-label">${escapeHtml(c.label)}</span>
      </button>`).join('') +
      `<div class="slash-hint">↑↓ navigate · Enter or Tab select · Esc close</div>`;
    menu.classList.remove('hidden');
    pushOverlayHistory(close);
    menu.style.maxHeight = `${Math.max(120, Math.min(320,
      composer.getBoundingClientRect().top - 16))}px`;
    textarea.setAttribute('aria-controls', menu.id);
    render();
    syncFade();
    menu.querySelectorAll('.slash-item').forEach((btn, i) => {
      // FIX40-A: hover moves the one highlight (this menu had
      // no hover style at all — the row under the mouse stayed
      // transparent while /chat stayed lit, and Enter ran the
      // lit row, not the pointed one). Sync in place, no
      // re-render under the cursor.
      btn.addEventListener('mouseenter', () => {
        if (!selectable(items[i]) || active === i) return;
        active = i;
        render(false);
      });
      btn.addEventListener('mousedown', (e) => {
        // mousedown, not click: the textarea would lose focus (and the
        // menu close) before a click fires.
        e.preventDefault();
        runCommand(items.find((c) => c.cmd === btn.dataset.cmd));
      });
    });
  }

  async function runCommand(command) {
    // FIX27-A: the hint explains; Enter on it must not send.
    if (!command || command.disabled) return;
    // FIX7-CHAT: the caret may have moved since the menu opened
    // (click / arrows). Slicing from the stale token start to the
    // new caret deleted the draft between them — refuse instead.
    const caret = textarea.selectionStart ?? textarea.value.length;
    // FIX37-A: the token must end exactly at a collapsed caret.
    // ArrowLeft/click/selection left the menu open and Enter ran
    // the command on a truncated token ("keep /chat" -> "keep t").
    if (caret !== tokenEnd || textarea.selectionEnd !== caret) {
      close();
      return;
    }
    const token = tokenStart >= 0 ? textarea.value.slice(tokenStart, caret) : '';
    if (!/^\/[a-zA-Z0-9-]*$/.test(token)
        || (tokenStart > 0 && !/\s/.test(textarea.value[tokenStart - 1]))) {
      close();
      return;
    }
    const unavailable = command.unavailable?.();
    if (unavailable) {
      // FIX19-CONTENT: the command used to vanish from the menu (or
      // close it silently), so /think looked broken. Say why, and
      // keep both the draft and the menu.
      showToast({ type: 'info', title: `/${command.cmd} is not available yet`, message: unavailable });
      return;
    }
    const caretPos = textarea.selectionStart ?? textarea.value.length;
    const tokenFrom = tokenStart >= 0 ? tokenStart : caretPos;
    // P3-23: prompt-insert commands (e.g. /figure) replace the "/token"
    // with their scaffold text at the cursor instead of running an action.
    if (typeof command.insert === 'string') {
      replaceTextareaRange(textarea, tokenFrom, caretPos, command.insert);
      textarea.dispatchEvent(new Event('input', { bubbles: true }));
      close();
      textarea.focus();
      return;
    }
    replaceTextareaRange(textarea, tokenFrom, caretPos, '');
    textarea.dispatchEvent(new Event('input', { bubbles: true }));
    close();
    textarea.focus();
    try {
      await command.run();
    } catch {
      showToast({ type: 'error', title: `/${command.cmd} could not finish`, message: 'Try again in a moment. Your message is kept.' });
    }
  }

  textarea.addEventListener('input', () => {
    const pos = textarea.selectionStart ?? textarea.value.length;
    const beforeCursor = textarea.value.slice(0, pos);
    // FIX7-CHAT: capitals count too — /Image closed the menu.
    const match = /(?:^|\s)\/([a-zA-Z0-9-]*)$/.exec(beforeCursor);
    if (!match) { close(); return; }
    tokenStart = pos - match[1].length - 1;
    tokenEnd = pos;
    const query = match[1].toLowerCase();
    items = commands.filter((c) => c.cmd.startsWith(query));
    // FIX27-A: no match closed silently and Enter sent "/zzzz";
    // a hint row (like $) keeps the state visible.
    if (!items.length) {
      items = [{ cmd: query, label: 'No matching command', disabled: true,
        desc: 'Esc closes — Enter then sends your message as written' }];
    }
    // Land on the first command that can actually run; if none
    // can, the first selectable row (Enter explains why), and
    // -1 when only the disabled hint exists (FIX40-A).
    active = items.findIndex((c) => selectable(c) && !c.unavailable?.());
    if (active < 0) active = items.findIndex(selectable);
    menu.scrollTop = 0;
    renderItems();
  }, { signal });

  // FIX37-A: moving the caret/selection away from the token end
  // (arrows, click, Ctrl+A, Home) closes the menu at once, so a
  // later Enter sends the draft instead of running a stale command
  // or being swallowed. Typing keeps the caret at tokenEnd.
  document.addEventListener('selectionchange', () => {
    if (menu.classList.contains('hidden')) return;
    if (document.activeElement !== textarea
        || textarea.selectionStart !== tokenEnd
        || textarea.selectionEnd !== tokenEnd) close();
  }, { signal });

  textarea.addEventListener('keydown', (e) => {
    // FIX6-CHAT: keyCode 229 = IME candidate key on browsers where
    // isComposing is already false; Enter there confirms the
    // candidate, it does not run a slash command.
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
      runCommand(items[active]);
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
