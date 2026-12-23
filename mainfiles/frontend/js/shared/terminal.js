/**
 * Terminal viewer — shared scrollable execution-output viewer (Sangam-native).
 *
 * SG-0255 (inspection of terminal output and error logs) / SG-0259
 * (clean terminal-output formatting): a dedicated viewer for the raw
 * command output behind an agent run — separate from the run log's
 * thought/tool steps. Lines are formatted by formatTerminalLine
 * (ANSI + control characters stripped, never rendered as markup;
 * long lines wrap; error-looking lines are highlighted) and the
 * viewer adds search/filter, copy of the visible lines, clear,
 * follow-on-append unless the user scrolled up, and a line cap.
 */
import { showToast } from './toast.js';
import { copyTextToClipboard } from './utils.js';


export const TERMINAL_MAX_LINES = 2000;

// CSI sequences (colours, cursor moves), OSC sequences, and the
// remaining two-character escapes.
const ANSI_CSI = /\x1B\[[0-9;?]*[A-Za-z]/g;
const ANSI_OSC = /\x1B\][^\x07]*\x07/g;
const ANSI_OTHER = /\x1B[@-Z\\-_]/g;
// C0 controls except \n and \t, plus DEL — never renderable text.
const CONTROL_CHARS = /[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]/g;

/** Strip ANSI escapes and control characters from one output line. */
export function stripAnsi(text) {
  return String(text ?? '')
    .replace(ANSI_CSI, '').replace(ANSI_OSC, '').replace(ANSI_OTHER, '')
    .replace(CONTROL_CHARS, '');
}

const ERROR_LINE = /error|failed|Traceback|Exception|panic:|fatal:/i;

/**
 * Format one raw output line for display.
 * Returns { text, kind } with kind 'err' for error-looking lines.
 * The text is plain text: the viewer renders it via textContent,
 * so no part of the output can become markup.
 */
export function formatTerminalLine(text) {
  const clean = stripAnsi(text);
  return { text: clean, kind: ERROR_LINE.test(clean) ? 'err' : 'out' };
}

/**
 * Build the viewer inside `container` (emptied first).
 * Returns { appendLine, appendText, clear, lineCount }.
 */
export function createTerminalViewer(container) {
  container.innerHTML = `
    <div class="term-toolbar">
      <label class="term-search-label">Filter terminal output
        <input type="search" class="term-search" aria-label="Filter terminal output"
          placeholder="Filter lines…">
      </label>
      <span class="term-count settings-hint" role="status"></span>
      <button type="button" class="btn-secondary btn-sm term-copy">Copy visible</button>
      <button type="button" class="btn-secondary btn-sm term-clear" aria-label="Clear terminal output">Clear</button>
    </div>
    <div class="term-log" tabindex="0" role="log" aria-label="Terminal output"></div>`;
  const logEl = container.querySelector('.term-log');
  const searchEl = container.querySelector('.term-search');
  const countEl = container.querySelector('.term-count');
  const copyBtn = container.querySelector('.term-copy');
  const clearBtn = container.querySelector('.term-clear');

  const lines = []; // { text, kind, el }
  let dropped = 0;
  let follow = true;
  let filter = '';

  function syncCount() {
    const visible = lines.filter((line) => !line.el.hidden).length;
    const base = dropped ? `${lines.length} lines (${dropped} earlier dropped)` : `${lines.length} lines`;
    countEl.textContent = filter ? `${visible} of ${base} match` : base;
  }

  function applyFilter() {
    filter = searchEl.value.trim().toLowerCase();
    for (const line of lines) {
      line.el.hidden = Boolean(filter) && !line.text.toLowerCase().includes(filter);
    }
    syncCount();
  }

  logEl.addEventListener('scroll', () => {
    follow = logEl.scrollTop + logEl.clientHeight >= logEl.scrollHeight - 4;
  });
  searchEl.addEventListener('input', applyFilter);

  function appendLine(raw) {
    const { text, kind } = formatTerminalLine(raw);
    const el = document.createElement('div');
    el.className = `term-line term-${kind}`;
    el.textContent = text || ' ';
    el.hidden = Boolean(filter) && !text.toLowerCase().includes(filter);
    logEl.appendChild(el);
    lines.push({ text, kind, el });
    if (lines.length > TERMINAL_MAX_LINES) {
      const old = lines.shift();
      old.el.remove();
      dropped += 1;
    }
    if (follow) logEl.scrollTop = logEl.scrollHeight;
    syncCount();
  }

  function appendText(text) {
    for (const line of String(text ?? '').split('\n')) appendLine(line);
  }

  copyBtn.addEventListener('click', async () => {
    const visible = lines.filter((line) => !line.el.hidden).map((line) => line.text).join('\n');
    try {
      await copyTextToClipboard(visible);
      showToast({ type: 'success', title: 'Terminal output copied' });
    } catch {
      showToast({ type: 'error', title: 'Could not copy terminal output' });
    }
  });
  clearBtn.addEventListener('click', () => {
    lines.length = 0;
    dropped = 0;
    logEl.innerHTML = '';
    syncCount();
  });
  syncCount();
  return {
    appendLine,
    appendText,
    clear: () => clearBtn.click(),
    lineCount: () => lines.length,
  };
}
