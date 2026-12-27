/**
 * Formatting toolbar (P8-CHAT-1) — rich-text input, Sangam style.
 *
 * A markdown-source toolbar over the existing textarea, not a
 * contenteditable WYSIWYG: slash/@/#/$ triggers, ghost completion,
 * draft recovery and plain-text storage all keep working exactly, and
 * what you see is exactly what is sent. Hidden until the Format pill
 * (or its shortcut) opens it — the composer stays calm by default.
 */

import { replaceTextareaRange, syncRovingTabStops } from '../../shared/utils.js';
import { popOverlayHistory, pushOverlayHistory } from '../../shared/focus_trap.js';

const ACTIONS = [
  { id: 'bold', label: 'Bold', icon: 'fa-bold', hint: 'Ctrl+B' },
  { id: 'italic', label: 'Italic', icon: 'fa-italic', hint: 'Ctrl+I' },
  { id: 'strike', label: 'Strikethrough', icon: 'fa-strikethrough' },
  { id: 'code', label: 'Code', icon: 'fa-code', hint: 'Ctrl+E' },
  { id: 'code-block', label: 'Code block', icon: 'fa-file-code' },
  { id: 'link', label: 'Link', icon: 'fa-link' },
  { id: 'heading', label: 'Heading', icon: 'fa-heading' },
  { id: 'quote', label: 'Quote', icon: 'fa-quote-left' },
  { id: 'list', label: 'Bulleted list', icon: 'fa-list-ul' },
  { id: 'numbered', label: 'Numbered list', icon: 'fa-list-ol' },
  { id: 'table', label: 'Table', icon: 'fa-table' },
];

/** Pure formatter (exported for tests): returns {text, start, end}.
 * FIX7-CHAT: formatting toggles — Bold on bold text unwraps it,
 * Heading/List/Quote on already-prefixed lines removes the prefix
 * instead of stacking another, and a selected URL becomes the
 * link target, not the label. */
export function applyFormat(text, start, end, action) {
  const selected = text.slice(start, end);
  const wrap = (before, after, placeholder) => {
    // FIX38-A: italic's single '*' is a prefix of bold's '**', so
    // the generic checks below read **bold** as italic-wrapped and
    // Ctrl+I stripped the bold instead of adding italic
    // (**bold me** -> *bold me*, whole selection and inner word
    // alike). Star-run parity decides: an odd run carries italic
    // (toggle it off), an even run is bold only (add italic).
    if (before === '*') {
      const lead = selected.match(/^\*+/)?.[0].length || 0;
      const trail = selected.match(/\*+$/)?.[0].length || 0;
      if (lead % 2 === 1 && trail % 2 === 1
          && selected.length > lead + trail) {
        const body = selected.slice(1, -1);
        return { text: text.slice(0, start) + body + text.slice(end),
                 start, end: start + body.length };
      }
      const runBefore = text.slice(0, start).match(/\*+$/)?.[0].length || 0;
      const runAfter = text.slice(end).match(/^\*+/)?.[0].length || 0;
      if (selected && runBefore % 2 === 1 && runAfter % 2 === 1) {
        return { text: text.slice(0, start - 1) + selected
                   + text.slice(end + 1),
                 start: start - 1, end: end - 1 };
      }
      const body = selected || placeholder;
      return { text: text.slice(0, start) + '*' + body + '*'
                 + text.slice(end),
               start: start + 1, end: start + 1 + body.length };
    }
    // Selection includes the markers: **word** selected whole.
    if (selected.length > before.length + after.length
        && selected.startsWith(before) && selected.endsWith(after)) {
      const body = selected.slice(before.length, selected.length - after.length);
      return { text: text.slice(0, start) + body + text.slice(end),
               start, end: start + body.length };
    }
    // Markers sit just outside the selection: **|word|** selected.
    if (text.slice(start - before.length, start) === before
        && text.slice(end, end + after.length) === after) {
      return { text: text.slice(0, start - before.length) + selected
                 + text.slice(end + after.length),
               start: start - before.length, end: end - before.length };
    }
    const body = selected || placeholder;
    const next = text.slice(0, start) + before + body + after + text.slice(end);
    return { text: next, start: start + before.length,
             end: start + before.length + body.length };
  };
  const linePrefix = (prefix, stripRe, keepBlank = false, toggleRe = stripRe) => {
    const lineStart = text.lastIndexOf('\n', start - 1) + 1;
    // FIX39-A: a selection ending exactly at the next line's start
    // does not include that line — it used to get the prefix too
    // (select "title\n", Heading also headed the body line).
    const blockEnd = end > lineStart && text[end - 1] === '\n'
      ? end - 1 : end;
    const block = text.slice(lineStart, blockEnd) || 'text';
    const lines = block.split('\n');
    const allPrefixed = lines.every((line) => !line.trim() || toggleRe.test(line));
    let numbered = 0;
    const prefixed = lines
      .map((line) => {
        if (allPrefixed) return line.replace(stripRe, '');
        // FIX39-A: blank lines stay blank (a numbered blank line
        // consumed a number: "1. apple / 2. / 3. banana"); quote
        // keeps ">" so the block stays one quote.
        if (!line.trim()) return keepBlank ? prefix : line;
        return (typeof prefix === 'function' ? prefix(numbered++) : prefix)
          + line.replace(stripRe, '');
      })
      .join('\n');
    return { text: text.slice(0, lineStart) + prefixed + text.slice(blockEnd),
             start: lineStart, end: lineStart + prefixed.length };
  };
  switch (action) {
    case 'bold': return wrap('**', '**', 'bold text');
    case 'italic': return wrap('*', '*', 'italic text');
    case 'strike': return wrap('~~', '~~', 'struck text');
    case 'code': {
      // FIX40-A: a selection containing a backtick broke out of
      // the single-backtick span ("a ` b" -> "`a ` b`", rendered
      // as code "a " + loose text). Use a fence one longer than
      // the longest run inside, padded when the body touches a
      // backtick; toggling recognises any fence length.
      const whole = selected.match(/^(`+)([\s\S]*?)\1$/);
      // "`x` and `y`" is two spans, not one — only a padded
      // body may itself contain the fence run.
      const padded = whole && whole[2].startsWith(' ')
        && whole[2].endsWith(' ');
      if (whole && whole[2] && !whole[2].includes('\n')
          && (padded || !whole[2].includes(whole[1]))) {
        let body = whole[2];
        if (body.length > 1 && body.startsWith(' ') && body.endsWith(' ')
            && body.trim()) body = body.slice(1, -1);
        return { text: text.slice(0, start) + body + text.slice(end),
                 start, end: start + body.length };
      }
      const runBefore = text.slice(0, start).match(/`+$/)?.[0] || '';
      const runAfter = text.slice(end).match(/^`+/)?.[0] || '';
      if (selected && runBefore && runBefore === runAfter
          && !selected.includes('\n')) {
        return { text: text.slice(0, start - runBefore.length) + selected
                   + text.slice(end + runAfter.length),
                 start: start - runBefore.length,
                 end: end - runBefore.length };
      }
      const body = selected || 'code';
      const longest = Math.max(0,
        ...(body.match(/`+/g) || []).map((r) => r.length));
      const fence = '`'.repeat(longest + 1);
      const pad = body.startsWith('`') || body.endsWith('`') ? ' ' : '';
      const next = text.slice(0, start) + fence + pad + body + pad
        + fence + text.slice(end);
      const at = start + fence.length + pad.length;
      return { text: next, start: at, end: at + body.length };
    }
    case 'code-block': {
      // FIX40-A: Code block toggles like Bold/Link — pressing it
      // on a fenced block nested a second fence around it
      // ("```\n```\ncode here\n```\n```"). Whole block, its inner
      // code, or a caret inside unwraps to the plain code.
      for (const m of text.matchAll(
          /(^|\n)(`{3,})[^\n]*\n([\s\S]*?)\n\2(?=\n|$)/g)) {
        const blockStart = m.index + m[1].length;
        const wholeEnd = blockStart + m[0].length - m[1].length;
        const innerStart = text.indexOf('\n', blockStart) + 1;
        const innerEnd = innerStart + m[3].length;
        const hit = (start >= blockStart
            && end <= wholeEnd + (text[wholeEnd] === '\n' ? 1 : 0))
          && (start < innerStart || end > innerEnd
            || (start === innerStart && end === innerEnd)
            || start === end);
        if (hit) {
          return { text: text.slice(0, blockStart) + m[3]
                     + text.slice(wholeEnd),
                   start: blockStart, end: blockStart + m[3].length };
        }
      }
      // FIX39-A: no leading blank line in an empty/at-line-start
      // draft ("\n```\ncode…" was the whole message's first line).
      // FIX40-A: a selection containing a fence gets a longer one.
      const lead = start === 0 || text[start - 1] === '\n' ? '' : '\n';
      const longest = Math.max(0,
        ...(selected.match(/`+/g) || []).map((r) => r.length));
      const fence = '`'.repeat(Math.max(3, longest + 1));
      return wrap(`${lead}${fence}\n`, `\n${fence}\n`, 'code');
    }
    case 'link': {
      // FIX38-A: Link toggles like Bold/Italic. Pressing it again
      // nested a second link — whole selection gave
      // [[click here](url)](url), and the url span Link itself
      // selects gave [click here]([url](url)). A selection that
      // is the whole link, its label, its url, or a caret inside
      // it unwraps back to the plain label.
      for (const m of text.matchAll(/\[([^\]\n]*)\]\(([^)\n]*)\)/g)) {
        const wholeEnd = m.index + m[0].length;
        const labelStart = m.index + 1;
        const labelEnd = labelStart + m[1].length;
        const urlStart = labelEnd + 2;
        const urlEnd = urlStart + m[2].length;
        const hit = (start === m.index && end === wholeEnd)
          || (start === labelStart && end === labelEnd)
          || (start === urlStart && end === urlEnd)
          || (start === end && start > m.index && start < wholeEnd);
        if (hit) {
          return { text: text.slice(0, m.index) + m[1]
                     + text.slice(wholeEnd),
                   start: m.index, end: m.index + m[1].length };
        }
      }
      // FIX7-CHAT: a selected URL is the target.
      if (/^https?:\/\/\S+$/.test(selected.trim())) {
        const url = selected.trim();
        const next = `${text.slice(0, start)}[link text](${url})${text.slice(end)}`;
        return { text: next, start: start + 1, end: start + 10 };
      }
      const label = selected || 'link text';
      const next = `${text.slice(0, start)}[${label}](url)${text.slice(end)}`;
      const urlStart = start + label.length + 3;
      return { text: next, start: urlStart, end: urlStart + 3 };
    }
    // FIX40-A: "#title" headed to "## #title" — the old hashes
    // stayed in the heading text. Strip them when applying;
    // only a real "# Title" toggles off.
    case 'heading': return linePrefix('## ', /^#{1,6}\s*/, false, /^#{1,6}(\s+|$)/);
    case 'quote': return linePrefix('> ', /^>\s?/, true);
    case 'list': return linePrefix('- ', /^[-*+]\s+/);
    case 'numbered': return linePrefix((i) => `${i + 1}. `, /^\d+[.)]\s+/);
    case 'table': {
      // FIX39-A: Table deleted the selected words (select "this
      // text", click Table, words gone) and opened an empty draft
      // with a blank first line. Keep the selection, insert after
      // it, and only add the separating newline when needed.
      const lead = end === 0 || text[end - 1] === '\n' ? '' : '\n';
      const table = `${lead}| Column | Column |\n| --- | --- |\n| Cell | Cell |\n`;
      const column = end + lead.length + 2;
      return { text: text.slice(0, end) + table + text.slice(end),
               start: column, end: column + 6 };
    }
    default: return { text, start, end };
  }
}

export function initFormatToolbar(textarea, signal) {
  const composer = textarea?.closest('.composer');
  if (!composer || composer.querySelector('[data-format-bar]')) return;
  const bar = document.createElement('div');
  bar.className = 'format-bar';
  bar.id = 'composerFormatBar';
  bar.dataset.formatBar = '';
  bar.setAttribute('role', 'toolbar');
  bar.setAttribute('aria-label', 'Formatting');
  bar.hidden = true;
  for (const action of ACTIONS) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'format-bar-btn';
    button.dataset.formatAction = action.id;
    button.title = action.hint ? `${action.label} (${action.hint})` : action.label;
    button.setAttribute('aria-label', action.label);
    button.innerHTML = `<i class="fa-solid ${action.icon}" aria-hidden="true"></i>`;
    button.addEventListener('mousedown', (event) => event.preventDefault());
    button.addEventListener('click', () => run(action.id));
    bar.appendChild(button);
  }
  syncRovingTabStops(bar, '[data-format-action]');
  const row = composer.querySelector('.composer-row');
  composer.insertBefore(bar, row);

  const toggle = document.createElement('button');
  toggle.type = 'button';
  toggle.className = 'pill-control';
  toggle.dataset.formatToggle = '';
  toggle.setAttribute('aria-expanded', 'false');
  toggle.setAttribute('aria-controls', bar.id);
  toggle.title = 'Format — bold, lists, code and links for your message';
  toggle.setAttribute('aria-label', 'Format message'); // FIX47-A: label hides on phones, name must not
  toggle.innerHTML = '<i class="fa-solid fa-font" aria-hidden="true"></i><span class="pill-label">Format</span>';
  const controls = composer.querySelector('.composer-controls');
  // FIX45-A: Format then More then Send — one deliberate right
  // cluster, same order phone and desktop (was More/Format on
  // desktop, Format/More on phone, 300px of empty middle).
  const anchor = controls?.querySelector('.composer-more-btn')
    || controls?.querySelector('.composer-meta');
  if (controls && anchor) controls.insertBefore(toggle, anchor);
  else controls?.appendChild(toggle);

  // RP-E: Back closes the format bar (like Escape), never
  // leaves Sangam; the draft and caret stay in the message box.
  const closeForBack = () => { setOpen(false); textarea.focus(); };
  function setOpen(open) {
    if (open) pushOverlayHistory(closeForBack);
    else popOverlayHistory(closeForBack);
    bar.hidden = !open;
    toggle.setAttribute('aria-expanded', String(open));
    if (open) textarea.focus();
  }
  toggle.addEventListener('click', () => setOpen(bar.hidden), { signal });
  // FIX29-A: Format is an aria-expanded toggle but arrows were dead
  // (More/model/message menus enter on arrows since FIX28-A).
  // ArrowDown opens and enters the toolbar at Bold, ArrowUp at
  // Table; click/Enter keep focusing the message box.
  toggle.addEventListener('keydown', (event) => {
    if (!['ArrowDown', 'ArrowUp'].includes(event.key)) return;
    event.preventDefault();
    if (bar.hidden) setOpen(true);
    const buttons = [...bar.querySelectorAll('[data-format-action]')];
    (event.key === 'ArrowDown' ? buttons[0] : buttons.at(-1))?.focus();
  }, { signal });
  bar.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape' || bar.hidden) return;
    event.preventDefault(); event.stopPropagation();
    setOpen(false); textarea.focus();
  }, { signal });
  // FIX32-A: opening the bar focuses the message box, so Escape
  // there must close it too (it only worked inside the bar). A
  // running reply and open menus keep their own Escape first.
  textarea.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape' || bar.hidden
        || event.isComposing || event.keyCode === 229) return;
    const stop = composer.querySelector('#stopBtn,.chat-stop-btn');
    if (stop && !stop.classList.contains('hidden')) return;
    if ([...composer.querySelectorAll('[role="menu"],[role="listbox"]')]
        .some((el) => el.checkVisibility())) return;
    event.preventDefault(); event.stopPropagation();
    setOpen(false);
  }, { signal });
  composer.addEventListener('sangam:toggle-format-bar',
    () => setOpen(bar.hidden), { signal });

  function run(action) {
    const before = textarea.value;
    const result = applyFormat(before, textarea.selectionStart,
                               textarea.selectionEnd, action);
    // FIX36-A: replace only the changed middle as a real edit so
    // Ctrl+Z unwraps the formatting instead of doing nothing.
    let head = 0;
    while (head < before.length && head < result.text.length
        && before[head] === result.text[head]) head += 1;
    let tail = 0;
    while (tail < before.length - head && tail < result.text.length - head
        && before[before.length - 1 - tail]
          === result.text[result.text.length - 1 - tail]) tail += 1;
    replaceTextareaRange(textarea, head, before.length - tail,
      result.text.slice(head, result.text.length - tail));
    textarea.focus();
    textarea.setSelectionRange(result.start, result.end);
    textarea.dispatchEvent(new Event('input', { bubbles: true }));
  }

  textarea.addEventListener('keydown', (event) => {
    // FIX6-CHAT: never rewrite the textarea mid-IME-composition.
    if (event.isComposing || event.keyCode === 229) return;
    // FIX40-A: Ctrl+Shift+B/I/E are the browser's own keys
    // (bookmarks bar / devtools) — they bolded/italicised the
    // draft instead. Only the plain Ctrl/Cmd chord formats.
    if (!(event.ctrlKey || event.metaKey) || event.altKey
        || event.shiftKey) return;
    const action = { b: 'bold', i: 'italic', e: 'code' }[event.key.toLowerCase()];
    if (!action) return;
    event.preventDefault();
    run(action);
  }, { signal });
}
