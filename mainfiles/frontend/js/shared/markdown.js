/**
 * Markdown rendering with syntax highlighting.
 * Uses marked.js 15+ and highlight.js from CDN with DOMPurify sanitization.
 * Supports streaming incremental rendering and final enhanced render pass.
 */

import { escapeHtml } from './utils.js';
import { showToast } from './toast.js';
import { downloadCsv, downloadText } from './downloads.js';

let footnoteRenderId = 0;

function parseWithFootnotes(source) {
  if (!source.includes('[^') || !/^[ ]{0,3}\[\^[\w-]+\]:/m.test(source)) {
    return marked.parse(source);
  }
  const definitions = new Map();
  const references = new Map();
  const prefix = 'sangam-note-' + ++footnoteRenderId;
  const parser = new marked.Marked({ extensions: [
    {
      name: 'footnoteDefinition',
      level: 'block',
      start: (text) => text.search(/^[ ]{0,3}\[\^[\w-]+\]:/m),
      tokenizer(text) {
        const match = /^ {0,3}\[\^([\w-]+)\]:[ \t]*([^\n]*(?:\n(?: {4}|\t)[^\n]*)*)(?:\n|$)/.exec(text);
        if (!match) return;
        const [, label, body] = match;
        if (!definitions.has(label)) {
          definitions.set(label, body.replace(/\n(?: {4}|\t)/g, '\n'));
        }
        return { type: 'footnoteDefinition', raw: match[0] };
      },
      renderer: () => '',
    },
    {
      name: 'footnoteReference',
      level: 'inline',
      start: (text) => text.search(/\[\^[\w-]+\]/),
      tokenizer(text) {
        if (this.lexer.state.inLink || this.lexer.state.inRawBlock) return;
        const match = /^\[\^([\w-]+)\]/.exec(text);
        if (match) return { type: 'footnoteReference', raw: match[0], label: match[1] };
      },
      renderer({ raw, label }) {
        if (!definitions.has(label)) return raw;
        if (!references.has(label)) references.set(label, { number: references.size + 1, count: 0 });
        const ref = references.get(label);
        const target = prefix + '-' + ref.number;
        return '<sup><a id="' + target + '-ref-' + ++ref.count + '" href="#' + target +
          '" aria-label="Footnote ' + ref.number + '">' + ref.number + '</a></sup>';
      },
    },
  ] });
  const html = parser.parse(source);
  if (!references.size) return html;
  const notes = Array.from(references, ([label, { number, count }]) => {
    const id = prefix + '-' + number;
    const backlinks = Array.from({ length: count }, (_, i) =>
      '<a href="#' + id + '-ref-' + (i + 1) + '" aria-label="Return to footnote ' +
      number + ' reference ' + (i + 1) + '">↩</a>').join(' ');
    return '<li id="' + id + '" tabindex="-1">' + marked.parse(definitions.get(label)) + backlinks + '</li>';
  });
  return html + '<section class="markdown-footnotes" aria-label="Footnotes"><ol>' +
    notes.join('') + '</ol></section>';
}

// Language normalization map - maps common aliases to highlight.js language IDs
const LANGUAGE_ALIASES = {
  'js': 'javascript',
  'jsx': 'javascript',
  'ts': 'typescript',
  'tsx': 'typescript',
  'py': 'python',
  'rb': 'ruby',
  'sh': 'bash',
  'shell': 'bash',
  'yml': 'yaml',
  'md': 'markdown',
  'mkd': 'markdown',
  'json': 'json',
  'html': 'xml',
  'htm': 'xml',
  'vue': 'xml',
  'svelte': 'xml',
  'cs': 'csharp',
  'csharp': 'csharp',
  'cpp': 'cpp',
  'cc': 'cpp',
  'cxx': 'cpp',
  'c': 'c',
  'h': 'cpp',
  'hpp': 'cpp',
  'rs': 'rust',
  'go': 'go',
  'java': 'java',
  'kt': 'kotlin',
  'scala': 'scala',
  'swift': 'swift',
  'php': 'php',
  'sql': 'sql',
  'r': 'r',
  'dart': 'dart',
  'lua': 'lua',
  'pl': 'perl',
  'pm': 'perl',
  'vim': 'vim',
  'dockerfile': 'dockerfile',
  'docker': 'dockerfile',
  'tf': 'hcl',
  'hcl': 'hcl',
  'toml': 'toml',
  'ini': 'ini',
  'cfg': 'ini',
  'conf': 'ini',
  'text': 'plaintext',
  'txt': 'plaintext',
  'log': 'plaintext',
};

// Supported languages for highlight.js (subset of common ones)
const SUPPORTED_LANGUAGES = new Set([
  'javascript', 'typescript', 'python', 'ruby', 'bash', 'shell',
  'yaml', 'markdown', 'json', 'xml', 'html', 'css', 'scss', 'sass', 'less',
  'csharp', 'cpp', 'c', 'rust', 'go', 'java', 'kotlin', 'scala', 'swift',
  'php', 'sql', 'r', 'dart', 'lua', 'perl', 'vim', 'dockerfile',
  'hcl', 'toml', 'ini', 'plaintext', 'diff', 'nginx', 'apache',
  'graphql', 'protobuf', 'proto', 'regex', 'regexp', 'makefile', 'cmake',
]);

/**
 * Preprocess markdown to handle KaTeX math expressions.
 * Converts $$...$$ and $...$ to HTML spans that KaTeX can render.
 */
function preprocessKaTeX(markdown) {
  // Handle display math: $$...$$
  // We need to be careful to not match inside code blocks
  let processed = markdown;

  // Split by code blocks to avoid processing math inside them
  const codeBlockRegex = /(```[\s\S]*?(?:```|(?![\s\S])))|(`[^`]*`)/g;
  const parts = [];
  let lastIndex = 0;

  let match;
  while ((match = codeBlockRegex.exec(processed)) !== null) {
    // Add text before the code block
    parts.push(processed.slice(lastIndex, match.index));
    // Add the code block unchanged
    parts.push(match[0]);
    lastIndex = codeBlockRegex.lastIndex;
  }

  // Add remaining text after last code block
  parts.push(processed.slice(lastIndex));

  // Process each non-code part for math
  for (let i = 0; i < parts.length; i++) {
    // Skip code blocks (odd indices)
    if (i % 2 === 0) {
      let text = parts[i];

      // Process display math: $$...$$
      text = text.replace(/\$\$([\s\S]*?)\$\$/g, (match, mathContent) => {
        // Escape HTML in math content to prevent XSS
        const escaped = escapeHtml(mathContent);
        return `<span class="math-display">${escaped}</span>`;
      });

      // Process inline math: $...$
      text = text.replace(/(?<!\\)\$([^$\s](?:[^$\n]*?[^$\s])?)\$/g, (match, mathContent) => {
        // Escape HTML in math content to prevent XSS
        const escaped = escapeHtml(mathContent);
        return `<span class="math-inline">${escaped}</span>`;
      });

      parts[i] = text;
    }
  }

  return parts.join('');
}

/**
 * Preprocess markdown to handle Mermaid diagram blocks.
 * Converts ```mermaid blocks to divs that Mermaid.js can render.
 */
function preprocessMermaid(markdown) {
  // Split by code blocks to find mermaid blocks
  const codeBlockRegex = /```(\w+)?\n([\s\S]*?)```/g;
  const parts = [];
  let lastIndex = 0;

  let match;
  while ((match = codeBlockRegex.exec(markdown)) !== null) {
    // Add text before the code block
    parts.push(markdown.slice(lastIndex, match.index));

    const lang = match[1] || '';
    const content = match[2];

    // If it's a mermaid block, convert to a div
    if (lang.trim() === 'mermaid') {
      // Escape HTML in content to prevent XSS
      const escapedContent = escapeHtml(content);
      parts.push(`<div class="mermaid-diagram">${escapedContent}</div>`);
    } else {
      // Keep regular code blocks unchanged
      parts.push(match[0]);
    }

    lastIndex = codeBlockRegex.lastIndex;
  }

  // Add remaining text after last code block
  parts.push(markdown.slice(lastIndex));

  return parts.join('');
}

/**
 * Render markdown to HTML with syntax highlighting.
 * Used for final render pass after streaming completes.
 */
export function parseMarkdown(markdown) {
  // Graceful degradation: the markdown libs come from a CDN. If it failed
  // (offline/blocked), render escaped plaintext instead of throwing — a
  // missing CDN must never break the chat itself.
  if (!areMarkdownLibsLoaded()) {
    return `<p>${escapeHtml(markdown)}</p>`;
  }
  // Preprocess for KaTeX and Mermaid
  let processed = preprocessKaTeX(markdown);
  processed = preprocessMermaid(processed);

  // Convert to HTML using marked
  const html = parseWithFootnotes(processed);

  // Sanitize HTML to prevent XSS
  return DOMPurify.sanitize(html, {
    ADD_TAGS: ['math-display', 'math-inline', 'mermaid-diagram'],
    ADD_ATTR: ['class'],
  });
}

/**
 * Render markdown to HTML for streaming incremental updates.
 * Used during SSE streaming for visually stable updates.
 */
export function renderMarkdownStream(markdown) {
  if (!areMarkdownLibsLoaded()) {
    return `<p>${escapeHtml(markdown)}</p>`;
  }
  // Preprocess for KaTeX and Mermaid
  let processed = preprocessKaTeX(markdown);
  processed = preprocessMermaid(processed);

  // Convert to HTML using marked
  const html = marked.parse(processed);

  // Sanitize HTML to prevent XSS (more permissive for streaming)
  return DOMPurify.sanitize(html, {
    ADD_TAGS: ['math-display', 'math-inline', 'mermaid-diagram'],
    ADD_ATTR: ['class'],
    KEEP_CONTENT: true,
  });
}

export function updateStreamMarkdown(container, markdown, showCursor = false) {
  const template = document.createElement('template');
  template.innerHTML = renderMarkdownStream(markdown);
  for (const code of template.content.querySelectorAll('pre > code:only-child')) {
    const pre = code.parentElement;
    describeScrollableCode(pre);
    pre.dataset.streamCode = '';
  }
  if (showCursor) {
    const cursor = document.createElement('span');
    cursor.className = 'stream-cursor';
    cursor.setAttribute('aria-hidden', 'true');
    template.content.append(cursor);
  }
  let current = container.firstChild;
  let incoming = template.content.firstChild;
  while (current && incoming && (current.isEqualNode(incoming) || extendStreamCode(current, incoming))) {
    current = current.nextSibling;
    incoming = incoming.nextSibling;
  }
  if (current) {
    const range = document.createRange();
    range.setStartBefore(current);
    range.setEnd(container, container.childNodes.length);
    range.deleteContents();
  }
  while (incoming) {
    const next = incoming.nextSibling;
    container.append(incoming);
    incoming = next;
  }
}

function describeScrollableCode(pre) {
  pre.tabIndex = 0;
  pre.setAttribute('role', 'region');
  pre.setAttribute('aria-label', 'Scrollable code sample');
}

function extendStreamCode(current, incoming) {
  if (!current.matches?.('pre[data-stream-code]') || !incoming.matches?.('pre[data-stream-code]')) return false;
  if (!current.cloneNode(false).isEqualNode(incoming.cloneNode(false))) return false;
  const before = current.firstChild;
  const after = incoming.firstChild;
  if (current.childNodes.length !== 1 || incoming.childNodes.length !== 1
    || before?.nodeName !== 'CODE' || after?.nodeName !== 'CODE'
    || !before.cloneNode(false).isEqualNode(after.cloneNode(false))) return false;
  const oldText = before.firstChild;
  const newText = after.firstChild;
  if (before.childNodes.length !== 1 || after.childNodes.length !== 1
    || oldText?.nodeType !== Node.TEXT_NODE || newText?.nodeType !== Node.TEXT_NODE) return false;
  // An unfinished fence can pick up a trailing newline from the parser.
  const prefix = newText.data.startsWith(oldText.data) ? oldText.data : oldText.data.replace(/\n$/, '');
  if (!newText.data.startsWith(prefix)) return false;
  oldText.replaceData(prefix.length, oldText.length - prefix.length, newText.data.slice(prefix.length));
  return true;
}

/**
 * Render markdown to HTML with syntax highlighting.
 * Alias for parseMarkdown for backward compatibility.
 */
export function renderMarkdown(markdown) {
  return parseMarkdown(markdown);
}

function numberedCodeLines(block) {
  const result = document.createDocumentFragment();
  const tokens = [];
  let line;
  let lineNumber = 0;
  const target = () => tokens.at(-1)?.copy || line;
  function startLine() {
    line = document.createElement('span');
    line.className = 'code-line';
    const number = document.createElement('span');
    number.className = 'code-line-number';
    number.dataset.line = String(++lineNumber);
    number.setAttribute('aria-hidden', 'true');
    line.append(number);
    let parent = line;
    for (const token of tokens) {
      token.copy = token.original.cloneNode(false);
      token.copy.removeAttribute('id');
      parent.append(token.copy);
      parent = token.copy;
    }
    result.append(line);
  }
  function append(node) {
    if (node.nodeType === Node.TEXT_NODE) {
      const parts = node.data.split('\n');
      for (const [index, text] of parts.entries()) {
        if (index) {
          const newline = document.createElement('span');
          newline.hidden = true;
          newline.textContent = '\n';
          line.append(newline);
          startLine();
        }
        if (text) target().append(text);
      }
    } else if (node.nodeType === Node.ELEMENT_NODE) {
      const copy = node.cloneNode(false);
      target().append(copy);
      tokens.push({ original: node, copy });
      for (const child of node.childNodes) append(child);
      tokens.pop();
    }
  }
  startLine();
  for (const node of block.childNodes) append(node);
  if (!line.textContent && lineNumber > 1) line.remove();
  return result;
}

/**
 * Apply syntax highlighting to code blocks in a container element.
 * Should be called after markdown rendering is complete.
 */
export function enhanceCodeBlocks(container) {
  // Process all pre code blocks
  container.querySelectorAll('pre code').forEach((block) => {
    highlightElement(block);

    const pre = block.parentElement;
    if (!pre) return;

    // Wrap the pre element in a code-block div if not already wrapped
    let codeBlock = pre.parentElement;
    if (!codeBlock || !codeBlock.classList.contains('code-block')) {
      codeBlock = document.createElement('div');
      codeBlock.className = 'code-block';
      pre.parentNode.insertBefore(codeBlock, pre);
      codeBlock.appendChild(pre);
    }

    if (!codeBlock.querySelector('.code-block-controls')) {
      const controls = document.createElement('div');
      controls.className = 'code-block-controls';
      const source = block.textContent;
      const lineCount = source.replace(/\n$/, '').split('\n').length;
      describeScrollableCode(pre);
      const copyBtn = document.createElement('button');
      copyBtn.type = 'button';
      copyBtn.className = 'copy-code-btn';
      copyBtn.innerHTML = '<i class="fa-regular fa-copy"></i>';
      copyBtn.setAttribute('aria-label', 'Copy code');

      copyBtn.addEventListener('click', async () => {
        try {
          await navigator.clipboard.writeText(source);
          copyBtn.innerHTML = '<i class="fa-solid fa-check"></i>';
          copyBtn.setAttribute('aria-label', 'Copied!');

          setTimeout(() => {
            copyBtn.innerHTML = '<i class="fa-regular fa-copy"></i>';
            copyBtn.setAttribute('aria-label', 'Copy code');
          }, 1600);
        } catch (err) {
          copyBtn.innerHTML = '<i class="fa-solid fa-times"></i>';
          copyBtn.setAttribute('aria-label', 'Copy failed');

          setTimeout(() => {
            copyBtn.innerHTML = '<i class="fa-regular fa-copy"></i>';
            copyBtn.setAttribute('aria-label', 'Copy code');
          }, 1600);
        }
      });

      controls.append(copyBtn);
      const wrap = makeButton('Wrap', () => {
        wrap.setAttribute('aria-pressed', String(codeBlock.classList.toggle('code-wrapped')));
        checkExpandedHeight();
      });
      wrap.setAttribute('aria-pressed', 'false');
      const expand = makeButton('Expand', () => {
        const expanded = codeBlock.classList.toggle('code-expanded');
        expand.textContent = expanded ? 'Collapse' : 'Expand';
        expand.setAttribute('aria-expanded', String(expanded));
        checkExpandedHeight();
      });
      expand.setAttribute('aria-expanded', 'false');
      expand.hidden = lineCount < 15;
      function checkExpandedHeight() {
        if (!pre.clientHeight || codeBlock.classList.contains('code-expanded')) return;
        expand.hidden = pre.scrollHeight <= pre.clientHeight + 1;
      }
      const original = document.createDocumentFragment();
      const numbered = document.createDocumentFragment();
      const numbers = makeButton('Line numbers', () => {
        const enabled = numbers.getAttribute('aria-pressed') === 'true';
        if (!enabled && !numbered.hasChildNodes()) numbered.append(numberedCodeLines(block));
        const previous = enabled ? numbered : original;
        while (block.firstChild) previous.append(block.firstChild);
        block.append(enabled ? original : numbered);
        numbers.setAttribute('aria-pressed', String(!enabled));
        checkExpandedHeight();
      });
      numbers.setAttribute('aria-pressed', 'false');
      numbers.hidden = lineCount < 2;
      block.style.setProperty('--code-gutter', `${String(lineCount).length + 2}ch`);
      const language = block.className.match(/(?:^|\s)language-([a-zA-Z0-9-]+)(?:\s|$)/)?.[1]?.toLowerCase();
      const extension = ({ javascript: 'js', python: 'py', typescript: 'ts', bash: 'sh',
        js: 'js', ts: 'ts', py: 'py', sh: 'sh', json: 'json', css: 'css', sql: 'sql', yaml: 'yaml' })[language] || 'txt';
      controls.append(wrap, numbers, expand, makeButton('Download code', () => downloadText(source, `code.${extension}`)));
      codeBlock.prepend(controls);
    }
  });
}

function makeButton(text, onClick) {
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'copy-code-btn';
  button.textContent = text;
  button.addEventListener('click', onClick);
  return button;
}

// First-column values that look like data, not row labels: a row header
// announced for its whole row would be worse than leaving the column
// unscoped, so any match here disqualifies the whole table (H5/H6).
const NUMERIC_OR_DATE_LIKE = [
  /^[+-]?#?[\d,]+(\.\d+)?%?$/, // 42, 1,234, 3.14, -7, 12%, #1, 001
  /^[$€£¥]\s?[\d,]+(\.\d+)?$/, // $12, €5.00
  /^\d{4}$/, // year
  /^\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}(:\d{2})?)?$/, // 2024-01-15
  /^(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{4}$/i, // Jan 2024
  /^(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2}(?:,?\s+\d{4})?$/i, // Jan 3, Jan 3, 2024
  /^\d{1,2}\/\d{1,2}\/\d{4}$/, // 12/03/2026
  /^\d{1,2}:\d{2}(?::\d{2})?\s*(?:[AP]M)?$/i, // time
];

function isNumericOrDateLike(text) {
  return NUMERIC_OR_DATE_LIKE.some((pattern) => pattern.test(text));
}

// Convert the first body column to row headers, but only when the table is
// conservatively, unambiguously label-like. A false positive (data announced
// as a header for its whole row) is worse than a false negative, so ALL of
// H1–H6 must hold; otherwise the table is left untouched. All-or-nothing
// per table: either every body row converts or none does.
function convertFirstColumnToRowHeaders(table) {
  // H1: a real single-row header (the col-scope gate above already requires it).
  const headings = table.tHead?.rows;
  if (headings?.length !== 1) return;
  const headerCells = headings[0].cells;
  const bodyRows = table.tBodies[0] ? Array.from(table.tBodies[0].rows) : [];
  // H2: at least two columns and at least two body rows. A single-row
  // key-value table stays unscoped — a known false negative.
  if (headerCells.length < 2 || bodyRows.length < 2) return;
  // H3: uniform grid, no spanning anywhere — one spanned cell disqualifies
  // the whole table.
  const allRows = Array.from(table.rows);
  if (!allRows.every((row) => row.cells.length === headerCells.length)) return;
  if (allRows.some((row) => Array.from(row.cells).some((cell) => cell.colSpan > 1 || cell.rowSpan > 1))) return;
  const firstCells = bodyRows.map((row) => row.cells[0]);
  // H4: every first-column body cell has non-empty text.
  if (firstCells.some((cell) => !cell.textContent.trim())) return;
  // H5: no first-column body cell is purely numeric or date-like.
  if (firstCells.some((cell) => isNumericOrDateLike(cell.textContent.trim()))) return;
  // H6: the first header cell is a non-empty, non-numeric label (Name/Model/Feature).
  // It keeps scope="col"; only body cells become row headers.
  const firstHeader = headerCells[0].textContent.trim();
  if (!firstHeader || isNumericOrDateLike(firstHeader)) return;
  for (const row of bodyRows) {
    const cell = row.cells[0];
    if (cell.tagName === 'TH') {
      if (!cell.hasAttribute('scope')) cell.scope = 'row';
      continue;
    }
    const header = document.createElement('th');
    for (const { name, value } of Array.from(cell.attributes)) header.setAttribute(name, value);
    if (!header.hasAttribute('scope')) header.scope = 'row';
    header.replaceChildren(...cell.childNodes);
    row.replaceChild(header, cell);
  }
}

function enhanceTables(container) {
  for (const table of container.querySelectorAll('table')) {
    if (table.closest('.table-scroll')) continue;
    const headings = table.tHead?.rows;
    if (headings?.length === 1) {
      for (const cell of headings[0].cells) {
        if (cell.tagName === 'TH' && !cell.hasAttribute('scope')) cell.scope = 'col';
      }
    }
    convertFirstColumnToRowHeaders(table);
    const wrapper = document.createElement('div');
    const scroller = document.createElement('div');
    scroller.className = 'table-scroll';
    scroller.tabIndex = 0;
    scroller.setAttribute('role', 'region');
    scroller.setAttribute('aria-label', table.caption?.textContent.trim() || 'Scrollable response table');
    const controls = document.createElement('div');
    controls.className = 'code-block-controls';
    const rows = () => Array.from(table.rows, (row) => Array.from(row.cells, (cell) => cell.textContent.trim()));
    controls.append(makeButton('Copy table', async () => {
      try {
        await navigator.clipboard.writeText(rows().map((cells) => cells.join('\t')).join('\n'));
        showToast({ type: 'success', title: 'Table copied' });
      } catch {
        showToast({ type: 'error', title: 'Could not copy the table' });
      }
    }), makeButton('Download CSV', () => downloadCsv(rows(), 'table.csv')));
    table.before(wrapper);
    wrapper.append(controls, scroller);
    scroller.append(table);
  }
}

function enhanceMath(container) {
  const equations = Array.from(container.querySelectorAll('.math-display, .math-inline'));
  for (const [index, math] of equations.entries()) {
    if (math.dataset.enhanced || math.children.length) continue;
    const source = math.textContent;
    if (!source.trim() || source.length > 4000) continue;
    math.dataset.enhanced = 'true';
    const display = math.classList.contains('math-display');
    // Equation-specific label: the index keeps identical sources distinct and
    // the truncated source identifies the equation. Display keeps the
    // established "Scrollable equation" prefix; inline uses its own prefix so
    // the two kinds never share an accessible name. KaTeX renders after
    // sanitisation, so this label describes what Sangam exposes, not a
    // screen-reader rendering of the KaTeX output itself.
    const labelSource = source.replace(/\s+/g, ' ').trim().slice(0, 60);
    const regionLabel = `${display ? 'Scrollable equation' : 'Scrollable inline equation'} ${index + 1}: ${labelSource}`;
    // Display and inline get the same treatment: a focusable scroll region.
    // Inline is not gated on measured overflow because enhanceMath runs
    // before the reply is attached to the document, when clientWidth is 0;
    // the CSS overflow rule means only a wide equation actually scrolls.
    math.tabIndex = 0;
    math.setAttribute('role', 'region');
    math.setAttribute('aria-label', regionLabel);
    if (window.katex?.render) {
      try {
        window.katex.render(source, math, {
          displayMode: display,
          trust: false,
          maxExpand: 500,
          maxSize: 20,
        });
      } catch {
        math.textContent = source;
      }
    }
    const copy = makeButton('Copy LaTeX', async () => {
      try {
        await navigator.clipboard.writeText(source);
        showToast({ type: 'success', title: 'LaTeX copied' });
      } catch {
        showToast({ type: 'error', title: 'Could not copy LaTeX' });
      }
    });
    copy.classList.add('copy-latex-btn');
    copy.setAttribute('aria-label', `Copy LaTeX for equation ${index + 1}: ${labelSource}`);
    math.after(copy);
  }
}

let diagramId = 0;

// Mermaid flowchart text view (SG-0086 Gap 3). Saved flow diagrams in
// artifact_preview.js expose nodes and labeled connections through a native
// "Read diagram" disclosure; Mermaid diagrams in rich replies had only the
// raw source, which forces a keyboard/screen-reader user to parse Mermaid
// syntax. This parses the flowchart subset only — the one Mermaid type with
// a node/edge structure analogous to the saved flow diagrams — and renders
// the same Nodes + Connections wording as renderDiagramText, so the two
// surfaces stay in parity. Anything else (sequence, class, state, ER,
// gantt, pie, journey, mindmap, git graph, quadrant, timeline, sankey, or
// an unparseable flowchart) returns null and the caller keeps the existing
// "Diagram source" disclosure: no invented nodes, no empty list.
const MERMAID_NODE_SHAPES = [
  // Longest wrappers first: ([...]) stadium, ((...)) circle, [[...]]
  // subroutine and [(...)] cylinder must win over [...] box / (...) round.
  { re: /^\(\[(.*)\]\)$/, shape: 'round' },
  { re: /^\(\((.*)\)\)$/, shape: 'round' },
  { re: /^\[\[(.*)\]\]$/, shape: 'box' },
  { re: /^\[\((.*)\)\]$/, shape: 'box' },
  { re: /^\[(.*)\]$/, shape: 'box' },
  { re: /^\{\{(.*)\}\}$/, shape: 'diamond' },
  { re: /^\{(.*)\}$/, shape: 'diamond' },
  { re: /^\((.*)\)$/, shape: 'round' },
  { re: /^\[\/(.*)\/\]$/, shape: 'box' },
  { re: /^\[\\(.*)\\\]$/, shape: 'box' },
  { re: /^\[\/(.*)\\\]$/, shape: 'box' },
  { re: /^\[\\(.*)\/\]$/, shape: 'box' },
];

function parseMermaidNode(part) {
  const match = /^([A-Za-z0-9_]+)(.*)$/s.exec(part.trim());
  if (!match) return null;
  const [, id, rest] = match;
  const shapeText = rest.trim();
  if (!shapeText) return { id, label: id, shape: null };
  for (const { re, shape } of MERMAID_NODE_SHAPES) {
    const shapeMatch = re.exec(shapeText);
    if (!shapeMatch) continue;
    let label = shapeMatch[1].trim();
    if (label.length >= 2 && label.startsWith('"') && label.endsWith('"')) {
      label = label.slice(1, -1);
    }
    return { id, label: label || id, shape };
  }
  return null;
}

// Edge operators, longest labeled forms first: "-- label -->",
// "-. label .->", "== label ==>", then the bare operators, with an
// optional "|label|" suffix on any of them. A label never contains ">",
// "[" or the operator's own dashes/dots/equals, so a bare "-->" between
// two nodes can never be swallowed as a label spanning the middle node.
// A line containing "&" joins is skipped whole: splitting it would
// invent the wrong connections.
const MERMAID_EDGE_RE = /(--\s*[^\s\-\[\]>][^-\n\[\]>]*?\s*-->|-\.\s*[^\s.\[\]>][^.\n\[\]>]*?\s*\.->|==\s*[^\s=\[\]>][^=\n\[\]>]*?\s*==>|-->|---|-\.->|==>)(?:\|([^|\n]*)\|)?/g;

function mermaidEdgeLabel(operator, pipeLabel) {
  if (pipeLabel !== undefined && pipeLabel.trim()) return pipeLabel.trim();
  const labeled = /^(?:--|-\.|==)\s*(.*?)\s*(?:-->|\.->|==>)$/.exec(operator);
  return labeled && labeled[1] ? labeled[1].trim() : '';
}

function parseMermaidFlowchart(source) {
  const lines = String(source || '')
    .split('\n')
    .flatMap((line) => line.split(';'))
    .map((line) => line.split('%%')[0].trim())
    .filter(Boolean);
  if (!lines.length || !/^(graph|flowchart)\b/.test(lines[0])) return null;
  const nodes = new Map(); // id -> {label, shape}
  const edges = []; // {from, to, label}
  const remember = ({ id, label, shape }) => {
    if (nodes.has(id)) {
      const previous = nodes.get(id);
      // A bare re-reference (label === id, no shape) keeps the earlier
      // definition: it must not clobber a decision shape or a real label.
      nodes.set(id, {
        label: label === id ? previous.label : label,
        shape: shape ?? previous.shape,
      });
    } else {
      nodes.set(id, { label, shape: shape ?? 'box' });
    }
  };
  const SKIP_LINE = /^(direction\s+(TD|TB|BT|RL|LR)|subgraph\b|end$|classDef\b|class\b|style\b|linkStyle\b|click\b|accTitle\b|accDescr\b)/;
  for (const line of lines.slice(1)) {
    if (SKIP_LINE.test(line) || line.includes('&')) continue;
    const parts = [];
    const operators = [];
    let lastIndex = 0;
    let match;
    MERMAID_EDGE_RE.lastIndex = 0;
    while ((match = MERMAID_EDGE_RE.exec(line)) !== null) {
      parts.push(line.slice(lastIndex, match.index));
      operators.push(mermaidEdgeLabel(match[1], match[2]));
      lastIndex = match.index + match[0].length;
    }
    parts.push(line.slice(lastIndex));
    const parsed = parts.map((part) => parseMermaidNode(part));
    if (parsed.some((node) => node === null)) continue;
    if (parsed.length === 1) {
      remember(parsed[0]);
    } else {
      for (const node of parsed) remember(node);
      for (let i = 0; i + 1 < parsed.length; i++) {
        edges.push({ from: parsed[i].id, to: parsed[i + 1].id, label: operators[i] || '' });
      }
    }
    if (nodes.size > 500 || edges.length > 800) return null;
  }
  if (!nodes.size) return null;
  return { nodes, edges };
}

// Structured text view for one Mermaid flowchart source, or '' when the
// source is not a parseable flowchart. Same wording as the saved flow
// diagrams: full labels in the node list (decision nodes marked), the node
// id in a connection when its label is longer than 80 characters.
export function mermaidDiagramText(source) {
  const parsed = parseMermaidFlowchart(source);
  if (!parsed) return '';
  const { nodes, edges } = parsed;
  const nodeName = (id, label) => escapeHtml(label === id ? id : `${label} (${id})`);
  const nodesList = Array.from(nodes, ([id, { label, shape }]) =>
    `<li>${nodeName(id, label)}${shape === 'diamond' ? ', decision' : ''}</li>`
  ).join('');
  const describeEndpoint = (id) => {
    const { label } = nodes.get(id);
    return nodeName(id, label.length <= 80 ? label : id);
  };
  const connections = edges.map(({ from, to, label }) =>
    `<li>From ${describeEndpoint(from)} to ${describeEndpoint(to)}${label ? `, ${escapeHtml(label)}` : ''}</li>`
  ).join('');
  return `<details class="create-diagram-text mermaid-diagram-text"><summary>Read diagram</summary>
    <p>Nodes</p><ul>${nodesList}</ul>
    ${connections ? `<p>Connections</p><ul>${connections}</ul>` : ''}</details>`;
}

export async function renderMermaidSvg(source) {
  if (!window.mermaid?.render || typeof DOMPurify === 'undefined') {
    throw new Error('Diagram preview is unavailable.');
  }
  if (source.length > 20_000 || /%%\s*\{|^\s*---/m.test(source)) {
    throw new Error('Diagram source is too long or contains configuration overrides.');
  }
  window.mermaid.initialize({ startOnLoad: false, securityLevel: 'strict', flowchart: { htmlLabels: false } });
  const { svg } = await window.mermaid.render(`sangam-diagram-${++diagramId}`, source);
  return DOMPurify.sanitize(svg, {
    USE_PROFILES: { svg: true, svgFilters: true },
    FORBID_TAGS: ['a', 'image', 'foreignObject', 'style'],
    FORBID_ATTR: ['href', 'xlink:href'],
  });
}

function enhanceDiagrams(container) {
  for (const diagram of container.querySelectorAll('.mermaid-diagram')) {
    if (diagram.querySelector('details')) continue;
    const source = diagram.textContent;
    const details = document.createElement('details');
    const summary = document.createElement('summary');
    summary.textContent = 'Diagram source';
    const pre = document.createElement('pre');
    pre.textContent = source;
    details.append(summary, pre);
    diagram.replaceChildren(details);
    // Structured text view, derived from the same source as the preview so
    // the two cannot drift apart. Flowcharts only: other Mermaid types keep
    // the "Diagram source" disclosure above and no text view is rendered.
    let textView = null;
    const textHtml = mermaidDiagramText(source);
    if (textHtml) {
      const template = document.createElement('template');
      template.innerHTML = textHtml;
      textView = template.content.firstElementChild;
    }
    const preview = document.createElement('div');
    preview.className = 'diagrams-preview';
    preview.hidden = true;
    preview.id = `sangam-diagram-preview-${++diagramId}`;
    preview.tabIndex = 0;
    preview.setAttribute('role', 'region');
    preview.setAttribute('aria-label', 'Scrollable diagram preview');
    const status = document.createElement('p');
    status.className = 'settings-hint';
    status.setAttribute('role', 'status');
    const setPreviewOpen = (open) => {
      preview.hidden = !open;
      button.textContent = open ? 'Hide diagram preview' : 'Preview diagram';
      button.setAttribute('aria-expanded', String(open));
    };
    const button = makeButton('Preview diagram', async () => {
      if (button.getAttribute('aria-disabled') === 'true') return;
      if (preview.firstElementChild) {
        setPreviewOpen(preview.hidden);
        return;
      }
      button.setAttribute('aria-disabled', 'true');
      status.textContent = 'Rendering diagram…';
      try {
        preview.innerHTML = await renderMermaidSvg(source);
        const svg = preview.querySelector('svg');
        if (!svg) throw new Error('Diagram did not render.');
        const width = svg.viewBox.baseVal.width;
        if (width > 0) svg.style.inlineSize = `${Math.min(2400, Math.ceil(width))}px`;
        status.textContent = '';
        setPreviewOpen(true);
      } catch {
        preview.replaceChildren();
        status.textContent = 'Could not preview this diagram. You can retry or read its source.';
        details.open = true;
      } finally {
        button.removeAttribute('aria-disabled');
      }
    });
    button.setAttribute('aria-controls', preview.id);
    button.setAttribute('aria-expanded', 'false');
    diagram.prepend(button, status, preview, ...(textView ? [textView] : []));
  }
}

/**
 * Apply syntax highlighting to a single code block element.
 */
export function highlightElement(element) {
  // Get the language class from the parent <pre> element
  const pre = element.parentElement;
  if (!pre) return;

  // Extract language from class (e.g., "language-javascript" -> "javascript")
  const languageMatch = (element.className + ' ' + pre.className).match(/language-(\w+)/);
  if (!languageMatch) return;

  const language = languageMatch[1];
  const normalizedLanguage = LANGUAGE_ALIASES[language] || language;

  // Only highlight if the language is supported by highlight.js
  if (SUPPORTED_LANGUAGES.has(normalizedLanguage)) {
    // Use highlight.js to highlight the code block
    if (typeof window !== 'undefined' && window.hljs && !element.dataset.highlighted) {
      element.classList.add(`language-${normalizedLanguage}`);
      window.hljs.highlightElement(element);
    }
  }
}

/**
 * Finalize markdown rendering after streaming completes.
 * Applies syntax highlighting and other final enhancements to rendered markdown.
 * @param {HTMLElement} container - The container element containing rendered markdown
 */
export function finalizeMarkdownRender(container) {
  enhanceCodeBlocks(container);
  enhanceTables(container);
  enhanceMath(container);
  enhanceDiagrams(container);
}

export function renderRichMarkdown(container, markdown) {
  const ready = areMarkdownLibsLoaded();
  container.classList.toggle('assistant-response', ready);
  container.innerHTML = renderMarkdown(markdown);
  if (ready) finalizeMarkdownRender(container);
}

export function addResponseOutline(response) {
  const headings = [...response.querySelectorAll('h1, h2, h3, h4, h5, h6')].slice(0, 50);
  if (headings.length < 3) return;
  const outline = document.createElement('details');
  outline.className = 'response-outline';
  const summary = document.createElement('summary');
  summary.textContent = 'Response outline';
  const list = document.createElement('ul');
  for (const heading of headings) {
    const item = document.createElement('li');
    const jump = makeButton(heading.textContent.trim().slice(0, 120) || 'Heading', () => {
      heading.tabIndex = -1;
      heading.focus();
    });
    item.append(jump);
    list.append(item);
  }
  outline.append(summary, list);
  response.before(outline);
}

/**
 * Clear the streaming markdown cache.
 * Called before starting a new generation to ensure clean state.
 */
export function clearStreamCache() {
  // No cache to clear for now, but keeping the function for compatibility
}

/**
 * Apply the code theme by swapping the highlight.js stylesheet.
 * @param {string} theme - 'dark' | 'light'
 */
export function setCodeTheme(theme) {
  const link = document.getElementById('hljs-theme');
  if (!link) return;
  const base = 'https://cdnjs.cloudflare.com/ajax/libs/highlight.js/11.11.0/styles/';
  link.href = theme === 'light' ? `${base}github.min.css` : `${base}github-dark.min.css`;
}

/**
 * True when marked + DOMPurify are available on the page.
 */
export function areMarkdownLibsLoaded() {
  return typeof marked !== 'undefined' && typeof DOMPurify !== 'undefined';
}

/**
 * Build a CSP directive string suitable for the markdown pipeline
 * (CDN scripts + inline styles used by highlight.js / KaTeX output).
 */
export function getMarkdownCSP() {
  return [
    "script-src 'self' 'unsafe-inline' https://cdnjs.cloudflare.com https://cdn.jsdelivr.net",
    "style-src 'self' 'unsafe-inline' https://cdnjs.cloudflare.com https://cdn.jsdelivr.net",
    "font-src 'self' data: https://cdnjs.cloudflare.com https://cdn.jsdelivr.net",
  ].join('; ');
}

/**
 * Relax the page CSP so CDN markdown libraries and their output can load.
 * Called once at app boot, before the first render.
 */
export function injectMarkdownCSP() {
  let meta = document.querySelector('meta[http-equiv="Content-Security-Policy"]');
  if (!meta) {
    meta = document.createElement('meta');
    meta.setAttribute('http-equiv', 'Content-Security-Policy');
    document.head.appendChild(meta);
  }
  meta.setAttribute('content', getMarkdownCSP());
}
