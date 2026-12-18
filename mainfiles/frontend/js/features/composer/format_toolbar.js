/**
 * Formatting toolbar (P8-CHAT-1) — rich-text input, Sangam style.
 *
 * A markdown-source toolbar over the existing textarea, not a
 * contenteditable WYSIWYG: slash/@/#/$ triggers, ghost completion,
 * draft recovery and plain-text storage all keep working exactly, and
 * what you see is exactly what is sent. Hidden until the Format pill
 * (or its shortcut) opens it — the composer stays calm by default.
 */

import { syncRovingTabStops } from '../../shared/utils.js';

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

/** Pure formatter (exported for tests): returns {text, start, end}. */
export function applyFormat(text, start, end, action) {
  const selected = text.slice(start, end);
  const wrap = (before, after, placeholder) => {
    const body = selected || placeholder;
    const next = text.slice(0, start) + before + body + after + text.slice(end);
    return { text: next, start: start + before.length,
             end: start + before.length + body.length };
  };
  const linePrefix = (prefix) => {
    const lineStart = text.lastIndexOf('\n', start - 1) + 1;
    const block = text.slice(lineStart, end) || 'text';
    const prefixed = block.split('\n')
      .map((line, i) => (typeof prefix === 'function' ? prefix(i) : prefix) + line)
      .join('\n');
    return { text: text.slice(0, lineStart) + prefixed + text.slice(end),
             start: lineStart, end: lineStart + prefixed.length };
  };
  switch (action) {
    case 'bold': return wrap('**', '**', 'bold text');
    case 'italic': return wrap('*', '*', 'italic text');
    case 'strike': return wrap('~~', '~~', 'struck text');
    case 'code': return wrap('`', '`', 'code');
    case 'code-block': return wrap('\n```\n', '\n```\n', 'code');
    case 'link': {
      const label = selected || 'link text';
      const next = `${text.slice(0, start)}[${label}](url)${text.slice(end)}`;
      const urlStart = start + label.length + 3;
      return { text: next, start: urlStart, end: urlStart + 3 };
    }
    case 'heading': return linePrefix('## ');
    case 'quote': return linePrefix('> ');
    case 'list': return linePrefix('- ');
    case 'numbered': return linePrefix((i) => `${i + 1}. `);
    case 'table': {
      const table = '\n| Column | Column |\n| --- | --- |\n| Cell | Cell |\n';
      return { text: text.slice(0, start) + table + text.slice(end),
               start: start + 3, end: start + 9 };
    }
    default: return { text, start, end };
  }
}

export function initFormatToolbar(textarea, signal) {
  const composer = textarea?.closest('.composer');
  if (!composer || composer.querySelector('[data-format-bar]')) return;
  const bar = document.createElement('div');
  bar.className = 'format-bar';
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
  toggle.title = 'Format — bold, lists, code and links for your message';
  toggle.innerHTML = '<i class="fa-solid fa-font" aria-hidden="true"></i><span>Format</span>';
  const controls = composer.querySelector('.composer-controls');
  controls?.appendChild(toggle);

  function setOpen(open) {
    bar.hidden = !open;
    toggle.setAttribute('aria-expanded', String(open));
    if (open) textarea.focus();
  }
  toggle.addEventListener('click', () => setOpen(bar.hidden), { signal });
  composer.addEventListener('sangam:toggle-format-bar',
    () => setOpen(bar.hidden), { signal });

  function run(action) {
    const result = applyFormat(textarea.value, textarea.selectionStart,
                               textarea.selectionEnd, action);
    textarea.value = result.text;
    textarea.focus();
    textarea.setSelectionRange(result.start, result.end);
    textarea.dispatchEvent(new Event('input', { bubbles: true }));
  }

  textarea.addEventListener('keydown', (event) => {
    // FIX6-CHAT: never rewrite the textarea mid-IME-composition.
    if (event.isComposing || event.keyCode === 229) return;
    if (!(event.ctrlKey || event.metaKey) || event.altKey) return;
    const action = { b: 'bold', i: 'italic', e: 'code' }[event.key.toLowerCase()];
    if (!action) return;
    event.preventDefault();
    run(action);
  }, { signal });
}
