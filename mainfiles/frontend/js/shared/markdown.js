/* Markdown + highlighting (marked, highlight.js, DOMPurify); streaming-safe. */

import { copyTextToClipboard, escapeHtml, syncScrollFade } from './utils.js';
import { showToast } from './toast.js';
import { popOverlayHistory, pushOverlayHistory } from './focus_trap.js';
// FIX11-PERF: download helpers load on the Download click, not
// on first load (they were eager through this module).

// OPT-8: Mermaid/KaTeX load on first use only (shared promise,
// failure clears for retry, same-origin + SRI, KaTeX CSS on demand).
const KATEX_SCRIPT_INTEGRITY = 'sha384-XjKyOOlGwcjNTAIQHIpgOno0Hl1YQqzUOEleOLALmuqehneUG+vnGctmUb0ZY0l8';
const KATEX_CSS_INTEGRITY = 'sha384-n8MVd4RsNIU0tAv4ct0nTaAbDJwPJzDEaqSD1odI+WdtXRGWt2kTvGFasHpSy3SV';

let mermaidPromise = null;
let katexPromise = null;
let highlightPromise = null;
let fontAwesomePromise = null;

function loadScript(src, { integrity } = {}) {
  return new Promise((resolve, reject) => {
    const script = document.createElement('script');
    script.src = src;
    if (integrity) {
      script.integrity = integrity;
      script.crossOrigin = 'anonymous';
    }
    script.onload = () => resolve();
    script.onerror = () => reject(new Error(`Could not load ${src}`));
    document.head.appendChild(script);
  });
}

function loadStylesheet(href, { integrity } = {}) {
  if (document.querySelector(`link[href="${href}"]`)) return Promise.resolve();
  return new Promise((resolve, reject) => {
    const link = document.createElement('link');
    link.rel = 'stylesheet';
    link.href = href;
    if (integrity) {
      link.integrity = integrity;
      link.crossOrigin = 'anonymous';
    }
    link.onload = () => resolve();
    link.onerror = () => reject(new Error(`Could not load ${href}`));
    document.head.appendChild(link);
  });
}

function vendorUrl(relativePath) {
  return new URL(relativePath, document.baseURI).href;
}

/** Load vendored Mermaid on first use; resolves once `window.mermaid` exists. */
export function ensureMermaid() {
  if (window.mermaid?.render) return Promise.resolve();
  if (!mermaidPromise) {
    mermaidPromise = loadScript(vendorUrl('js/vendor/mermaid.min.js'))
      .then(() => {
        if (!window.mermaid?.render) throw new Error('Mermaid did not initialise.');
      })
      .catch((err) => { mermaidPromise = null; throw err; });
  }
  return mermaidPromise;
}

/** Load vendored KaTeX (+ stylesheet) on first use; resolves once `window.katex` exists. */
export function ensureKaTeX() {
  if (window.katex?.render) return Promise.resolve();
  if (!katexPromise) {
    katexPromise = Promise.all([
      loadStylesheet(vendorUrl('js/vendor/katex/katex.min.css'), { integrity: KATEX_CSS_INTEGRITY }),
      loadScript(vendorUrl('js/vendor/katex/katex.min.js'), { integrity: KATEX_SCRIPT_INTEGRITY }),
    ])
      .then(() => {
        if (!window.katex?.render) throw new Error('KaTeX did not initialise.');
      })
      .catch((err) => { katexPromise = null; throw err; });
  }
  return katexPromise;
}

/** Load vendored highlight.js on first use; resolves once `window.hljs` exists.
 * P11-PERF: it was the last eager vendor script in index.html (127 KB raw /
 * 43 KB gzipped on every first load) although most first paints contain no
 * code block. Code stays plain until the load lands, and stays plain if it
 * fails — the same degradation highlightElement always had without hljs. */
export function ensureHighlight() {
  if (window.hljs?.highlightElement) return Promise.resolve();
  if (!highlightPromise) {
    highlightPromise = loadScript(vendorUrl('js/vendor/highlight.min.js'))
      .then(() => {
        if (!window.hljs?.highlightElement) throw new Error('highlight.js did not initialise.');
      })
      .catch((err) => { highlightPromise = null; throw err; });
  }
  return highlightPromise;
}

/** P12-PERF: first load ships a generated Font Awesome subset with
 * every icon Sangam's own UI names (css-subset.min.css, 4.2 KB gzipped
 * vs 21.9 KB for the full 2,465-icon sheet). P14-PERF subsets the
 * font files the same way (fa-solid 156 KB -> 16 KB on first paint);
 * the subset faces carry a unicode-range of exactly the kept
 * codepoints, so any other icon never matches them. Model/user raw
 * HTML in a message may still use any fa-* class, so the first
 * rendered message HTML that names one lazy-loads the full sheet
 * once — its full faces then cover every icon exactly as they did
 * when the full sheet was eager. Custom CSS naming Font Awesome
 * takes the same path (appearance.js). A failed load only leaves
 * those content icons blank; the subset UI is unaffected. */
export function ensureFullFontAwesomeSheet() {
  if (fontAwesomePromise) return;
  fontAwesomePromise = loadStylesheet(
    vendorUrl('assets/fontawesome/css-all.min.css'))
    .catch(() => { fontAwesomePromise = null; });
}

export function ensureFullFontAwesome(html) {
  if (!/class="[^"]*\bfa-/.test(html || '')) return;
  ensureFullFontAwesomeSheet();
}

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
  // FIX8-CHAT: protect link destinations, indented/long-fence
  // code, reference definitions and autolinks from maths.
  const protectedRegex = new RegExp([
    // Fenced code, any fence length (closing fence must match).
    String.raw`^[ ]{0,3}(\`{3,}|~{3,})[^\n]*\n[\s\S]*?(?:^[ ]{0,3}\1[^\n]*(?:\n|$)|(?![\s\S]))`,
    // Indented code after a blank line.
    String.raw`(?:^|\n\n)(?:(?: {4}|\t)[^\n]*(?:\n|$))+`,
    // Link/image destination and reference definitions.
    String.raw`\]\((?:[^()]|\([^()]*\))*\)`,
    String.raw`^[ ]{0,3}\[[^\]]+\]:[^\n]*`,
    // Autolinks.
    String.raw`<https?:\/\/[^>\s]+>`,
    // Inline code, any backtick run, not across a blank line.
    String.raw`(\`+)(?:[^\n]|\n(?!\n))*?\2`,
  ].join('|'), 'gm');
  const parts = [];
  let lastIndex = 0;
  let match;
  while ((match = protectedRegex.exec(markdown)) !== null) {
    if (match.index > lastIndex) {
      parts.push({ text: markdown.slice(lastIndex, match.index) });
    }
    parts.push({ text: match[0], keep: true });
    lastIndex = protectedRegex.lastIndex;
    if (match[0] === '') protectedRegex.lastIndex += 1;
  }
  if (lastIndex < markdown.length) {
    parts.push({ text: markdown.slice(lastIndex) });
  }

  for (const part of parts) {
    if (part.keep) continue;
    let text = part.text;
    // Display math $$...$$ ($$$y$$$ is one equation).
    text = text.replace(/(?<!\\)\$\$\$?([\s\S]*?)\$\$\$?/g,
      (whole, mathContent) => {
        if (!mathContent.trim()) return whole;
        return `<span class="math-display">${escapeHtml(mathContent)}</span>`;
      });
    // Inline math: $...$
    text = text.replace(/(?<!\\)\$([^$\s](?:[^$\n]*?[^$\s])?)\$/g,
      (whole, mathContent, offset, all) => {
        // FIX6-CHAT: currency is not maths — '$5 and $10' rendered
        // '5 and' as KaTeX. A closing $ immediately followed by a
        // digit is the next amount's opening $, not a maths close.
        if (/\d/.test(all[offset + whole.length] || '')) return whole;
        if (/^\d[\d,.]*\s+(?:and|or|to)\b/.test(mathContent)) return whole;
        return `<span class="math-inline">${escapeHtml(mathContent)}</span>`;
      });
    part.text = text;
  }
  return parts.map((part) => part.text).join('');
}

/**
 * Preprocess markdown to handle Mermaid diagram blocks.
 * Converts ```mermaid blocks to divs that Mermaid.js can render.
 */
function preprocessMermaid(markdown) {
  // Split by code blocks to find mermaid blocks.
  // FIX7-CHAT: CRLF replies, ```Mermaid capitals and ~~~ fences
  // rendered as plain code instead of a diagram.
  // FIX8-CHAT: info strings / longer fences still diagrams.
  const codeBlockRegex = /(`{3,}|~{3,})[ \t]*(\w+)?(?:[ \t][^\n]*)?\r?\n([\s\S]*?)\1/g;
  const parts = [];
  let lastIndex = 0;

  let match;
  while ((match = codeBlockRegex.exec(markdown)) !== null) {
    // Add text before the code block
    parts.push(markdown.slice(lastIndex, match.index));

    const lang = match[2] || '';
    const content = match[3];

    // If it's a mermaid block, convert to a div
    if (lang.trim().toLowerCase() === 'mermaid') {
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
 *
 * SG-0086 Markdown images (decided 2026-12-04 by delegation; see
 * RESUME.md / CODEX_PROGRESS.md): the sanitised HTML passes through
 * gateMarkdownImages below before it is returned, so the same
 * classification applies to the final and the streaming render.
 */
// SAFE-0 blind-approval: DOMPurify defaults allow form/input/button
// + action/method — raw HTML in a reply (untrusted author) rendered
// as a working credential form inside Sangam's chrome. Forbid the
// form family, auto-loading media/embeds, style (fake overlays) and
// form/ping attrs; neutralise surviving inputs (task-list checkbox
// stays disabled, other fields become a plain marker). Both renders.
const MD_SANITIZE = {
  ADD_TAGS: ['math-display', 'math-inline', 'mermaid-diagram'],
  ADD_ATTR: ['class'], KEEP_CONTENT: true,
  FORBID_TAGS: ('form button select textarea label fieldset legend '
    + 'datalist output keygen object embed iframe video audio source '
    + 'track base meta link title style').split(' '),
  FORBID_ATTR: ('style action formaction ping background poster '
    + 'formmethod formenctype formtarget formnovalidate').split(' '),
};
function neutralizeMarkdownForms(root) {
  for (const el of root.querySelectorAll(
    'form,button,select,textarea,label,fieldset,legend,datalist,output')) {
    el.replaceWith(...el.childNodes);
  }
  for (const input of root.querySelectorAll('input')) {
    const type = (input.getAttribute('type') || 'text').toLowerCase();
    if (type === 'checkbox') {
      input.setAttribute('disabled', '');
      for (const a of ['name', 'value', 'form', 'formaction']) input.removeAttribute(a);
      continue;
    }
    const marker = document.createElement('span');
    marker.className = 'md-form-removed';
    marker.textContent = type === 'password'
      ? '[Password field removed — a reply can never ask for your password]'
      : '[Form field removed — replies cannot collect what you type]';
    input.replaceWith(marker);
  }
}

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

  // Sanitize HTML to prevent XSS, then classify every rendered image
  // (auto-load, click-to-load, or text marker — see gateMarkdownImages),
  // then link known workspace file paths (SG-0249), then retarget
  // third-party links to a new tab (SG-0094, D-OWN2-2).
  const rendered = linkFilePaths(gateMarkdownImages(
    DOMPurify.sanitize(html, MD_SANITIZE)));
  ensureFullFontAwesome(rendered);
  return rendered;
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

  // Convert to HTML using marked. FIX7-CHAT: footnotes render
  // during streaming too — raw [^1] swapping to a footnote at the
  // final render jumped the layout.
  const html = parseWithFootnotes(processed);

  // Sanitize HTML to prevent XSS (more permissive for streaming), then
  // classify every rendered image exactly as parseMarkdown does, then
  // link known workspace file paths (SG-0249), then retarget third-party
  // links to a new tab (SG-0094, D-OWN2-2) — the same chain, so the
  // streaming renderer cannot drift from the final renderer.
  const rendered = linkFilePaths(gateMarkdownImages(
    DOMPurify.sanitize(html, MD_SANITIZE)));
  ensureFullFontAwesome(rendered);
  return rendered;
}

// ---------------------------------------------------------------------------
// SG-0086 Markdown images (decided 2026-12-04 by delegation).
// The author can be anyone but the viewer (model output, shared
// chat, imported artifact), so a remote <img> is a tracking-pixel
// GET. The renderer classifies every image by src, no per-caller
// trust flag: auto = own media/attachment prefixes + small raster
// data: URIs; gated = everything else usable (click-to-load button
// naming image + host, nothing fetched first); blocked = no usable
// src (plain text). srcset is stripped (it would bypass this).
// Alt text always survives (disclosure / button name / marker).
// No image proxy (SSRF surface), no CSP img-src tightening.
const MD_IMAGE_DATA_RASTER = /^data:image\/(png|jpeg|gif|webp);base64,/i;
const MD_IMAGE_DATA_CAP = 2_000_000;
const MD_IMAGE_OWN_MEDIA = /^(?:\/api)?\/media\/[a-f0-9]{12}$/;
const MD_IMAGE_OWN_ATTACHMENT =
  /^(?:\/api)?\/chats\/[a-f0-9]{12}\/messages\/[a-f0-9]{12}\/attachments\/[a-f0-9]{12}$/;

// Exact src strings the user has approved in this page session only.
// Never persisted (no localStorage, no server state). Keyed by full src so
// approving one per-message tracking pixel approves only that URL, and so a
// click-loaded image survives the updateStreamMarkdown re-render that the
// next streamed token triggers (without it the diff would revert the image
// to its placeholder).
const approvedMarkdownImageSrcs = new Set();
// FIX44-D: bounded — every approval kept its full src string for
// the whole session (a gated data: image is >2 MB of text).
// Oldest approvals fall out past the cap and simply gate again.
const MAX_APPROVED_MARKDOWN_IMAGES = 128;

function markdownImageAlt(img) {
  const alt = img.getAttribute('alt');
  return alt && alt.trim() ? alt.trim() : '';
}

function markdownImageAltOrFallback(alt) {
  return alt || 'image with no description';
}

function markdownImageSourceLabel(src) {
  if (src.startsWith('data:')) return 'embedded image';
  try {
    const url = new URL(src, location.href);
    return url.origin === location.origin ? 'this site' : url.host;
  } catch {
    return 'this site';
  }
}

function classifyMarkdownImageSrc(src) {
  if (!src) return 'blocked';
  if (approvedMarkdownImageSrcs.has(src)) return 'auto';
  if (MD_IMAGE_DATA_RASTER.test(src)) {
    return src.length > MD_IMAGE_DATA_CAP ? 'gated' : 'auto';
  }
  let url;
  try {
    url = new URL(src, location.href);
  } catch {
    return 'blocked';
  }
  if (url.origin !== location.origin) return 'gated';
  if (MD_IMAGE_OWN_MEDIA.test(url.pathname) || MD_IMAGE_OWN_ATTACHMENT.test(url.pathname)) return 'auto';
  return 'gated';
}

function makeAltDisclosure(alt) {
  const details = document.createElement('details');
  details.className = 'md-image-alt';
  const summary = document.createElement('summary');
  summary.textContent = 'Image description';
  const text = document.createElement('p');
  text.textContent = markdownImageAltOrFallback(alt);
  details.append(summary, text);
  return details;
}

function makeLoadedMarkdownImage(src, alt) {
  const img = document.createElement('img');
  img.setAttribute('src', src);
  img.setAttribute('alt', alt);
  img.setAttribute('loading', 'lazy');
  img.setAttribute('decoding', 'async');
  img.setAttribute('referrerpolicy', 'no-referrer');
  return img;
}

function makeMarkdownImageFigure(img) {
  // A <div>, not a <span>: the figure holds a <details>, which is flow
  // content — a <span> figure serialises as <p><span><details>, and the
  // parser hoists the <details> out of the figure (and the paragraph) when
  // the caller sets innerHTML. A <div> figure closes the paragraph cleanly
  // instead and stays intact on re-parse.
  const figure = document.createElement('div');
  figure.className = 'md-image';
  figure.append(img, makeAltDisclosure(img.getAttribute('alt') || ''));
  return figure;
}

// Wrap an img already in the document: the figure must take the img's place
// BEFORE the img moves into it — appending first would detach the img and
// leave the figure with nowhere to go.
function wrapMarkdownImage(img) {
  const figure = document.createElement('div');
  figure.className = 'md-image';
  img.replaceWith(figure);
  figure.append(img, makeAltDisclosure(img.getAttribute('alt') || ''));
  return figure;
}

let markdownImageWiringInstalled = false;

function ensureMarkdownImageWiring() {
  if (markdownImageWiringInstalled || typeof document === 'undefined') return;
  markdownImageWiringInstalled = true;
  // Document-level delegation: it covers streaming content and every caller
  // of parseMarkdown / renderMarkdownStream with no per-container wiring.
  // The click handler calls preventDefault so a gated button inside a link
  // (<a><img></a>, common in model output) loads the image instead of
  // navigating away.
  document.addEventListener('click', (event) => {
    const button = event.target?.closest?.('.md-image-load');
    if (!button || !button.isConnected) return;
    const src = button.dataset.mdImageSrc;
    if (!src) return;
    event.preventDefault();
    approvedMarkdownImageSrcs.add(src);
    while (approvedMarkdownImageSrcs.size > MAX_APPROVED_MARKDOWN_IMAGES) {
      approvedMarkdownImageSrcs.delete(
        approvedMarkdownImageSrcs.values().next().value);
    }
    const alt = button.dataset.mdImageAlt || '';
    const figure = makeMarkdownImageFigure(makeLoadedMarkdownImage(src, alt));
    button.replaceWith(figure);
  });
  // 'error' does not bubble, so this listens in the capture phase. Scoped
  // to rendered Markdown images only — other images are untouched.
  document.addEventListener('error', (event) => {
    const img = event.target;
    if (!img?.matches?.('.md-image img') || !img.isConnected) return;
    const figure = img.closest('.md-image');
    if (!figure) return;
    const error = document.createElement('p');
    error.className = 'md-image-error';
    error.setAttribute('role', 'status');
    error.textContent = `Image could not be loaded: ${markdownImageAltOrFallback(img.getAttribute('alt') || '')}`;
    figure.replaceWith(error);
  }, true);
}

export function gateMarkdownImages(html) {
  ensureMarkdownImageWiring();
  if (typeof document === 'undefined') return html;
  const template = document.createElement('template');
  template.innerHTML = html;
  neutralizeMarkdownForms(template.content);
  annotateMarkdownLinks(template.content);
  for (const img of template.content.querySelectorAll('img')) {
    // A srcset URL must never bypass the classification (DOMPurify keeps
    // srcset on raw-HTML <img>); rendered images load from src only.
    img.removeAttribute('srcset');
    const src = img.getAttribute('src');
    const alt = markdownImageAlt(img);
    const kind = classifyMarkdownImageSrc(src);
    if (kind === 'blocked') {
      // A <span>, not a <p>: the marker usually sits inside marked's
      // paragraph, and a <p> inside a <p> is re-parsed into siblings.
      const marker = document.createElement('span');
      marker.className = 'md-image-blocked';
      marker.textContent = `Image not loaded: ${markdownImageAltOrFallback(alt)}`;
      img.replaceWith(marker);
      continue;
    }
    if (kind === 'auto') {
      img.setAttribute('alt', alt);
      img.setAttribute('loading', 'lazy');
      img.setAttribute('decoding', 'async');
      img.setAttribute('referrerpolicy', 'no-referrer');
      // A lone image in its own paragraph: the figure replaces the whole
      // paragraph, so no empty <p> is left behind when the parser closes
      // it around the <div> figure. An image inline with text keeps the
      // paragraph (the parser closes it around the figure instead).
      const parent = img.parentElement;
      const soleInParagraph = parent?.tagName === 'P' && parent.childElementCount === 1
        && !Array.from(parent.childNodes).some(
          (node) => node.nodeType === Node.TEXT_NODE && node.data.trim(),
        );
      if (soleInParagraph) {
        const figure = document.createElement('div');
        figure.className = 'md-image';
        parent.replaceWith(figure);
        figure.append(img, makeAltDisclosure(alt));
      } else {
        wrapMarkdownImage(img);
      }
      continue;
    }
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'md-image-load';
    button.dataset.mdImageSrc = src;
    button.dataset.mdImageAlt = alt;
    const labelAlt = alt.length > 200 ? `${alt.slice(0, 200)}…` : alt;
    button.textContent =
      `Load image: ${markdownImageAltOrFallback(labelAlt)} from ${markdownImageSourceLabel(src)}`;
    img.replaceWith(button);
  }
  return template.innerHTML;
}

// ---------------------------------------------------------------------------
// SG-0094 + SAFE-0 links: external http(s) links are forced to a
// new tab (author target never honoured — untrusted authors) with
// noopener/noreferrer, and every link's destination is plainly
// shown (visible host + title; userinfo/punycode/http/numeric
// warned). Runs inside gateMarkdownImages' pass, identically for
// final and streaming renders. #fragment/file links are skipped.
export function linkWarnings(url) {
  const warn = [];
  if (url.username || url.password) warn.push(
    `check the address: the real site is ${url.host}, the part before @ is not the site`);
  if (url.hostname.includes('xn--')) warn.push('look-alike name possible (punycode)');
  if (/^[\d.]+$/.test(url.hostname) || url.hostname.includes(':')) {
    warn.push('a numeric address, not a named site');
  }
  if (url.protocol === 'http:'
      && !['localhost', '127.0.0.1', '::1'].includes(url.hostname)) {
    warn.push('not secure (http)');
  }
  return warn;
}
function annotateMarkdownLinks(root) {
  const show = (link, label) => {
    const span = document.createElement('span');
    span.className = 'md-link-host'; span.textContent = ` (${label})`;
    link.appendChild(span);
  };
  for (const link of root.querySelectorAll('a[href]')) {
    const href = link.getAttribute('href');
    if (!href || href.startsWith('#')) continue;
    let url;
    try { url = new URL(href, location.href); } catch { continue; }
    // SAFE-0: destination never hidden — plain title (hover/
    // long-press) plus visible host when the text does not name it
    // (tap has no hover); userinfo/punycode/http/numeric warned.
    const text = link.textContent || '', warn = [];
    let destination;
    if (url.protocol === 'mailto:' || url.protocol === 'tel:') {
      const who = decodeURIComponent(url.pathname);
      destination = url.protocol === 'mailto:'
        ? `Opens your mail app for ${who}` : `Calls ${who}`;
      if (who && !text.includes(who)) show(link, who);
    } else if (url.protocol === 'http:' || url.protocol === 'https:') {
      const external = url.origin !== location.origin;
      warn.push(...linkWarnings(url));
      destination = external ? `Goes to ${url.host} (opens in new tab)`
        : `Goes to ${url.pathname} in Sangam`;
      if (external && !text.toLowerCase().includes(url.host.toLowerCase())) {
        show(link, url.host + (warn.length ? ' — check address' : ''));
      }
      link.removeAttribute('ping');
      if (external) {
        link.setAttribute('target', '_blank');
        const rel = new Set((link.getAttribute('rel') || '').split(/\s+/).filter(Boolean));
        rel.add('noopener'); rel.add('noreferrer');
        link.setAttribute('rel', [...rel].join(' '));
        if (!/new tab|new window/i.test(text)) {
          const note = document.createElement('span');
          note.className = 'sr-only'; note.textContent = ' (opens in new tab)';
          link.appendChild(note);
        }
      }
    } else continue;
    if (warn.length) link.classList.add('md-link-warn');
    const plain = destination + (warn.length ? ` — warning: ${warn.join('; ')}` : '');
    const author = link.getAttribute('title');
    link.setAttribute('title',
      author && !author.includes(destination) ? `${author} — ${plain}` : plain);
  }
}

// ---------------------------------------------------------------------------
// SG-0249 File-path references.
//
// Generated file mentions in model replies (e.g. "I updated
// mainfiles/backend/code_graph.py") render as links to the actual
// files. The linkifier runs as a post-sanitize DOM pass over the
// rendered Markdown HTML — the same pattern as gateMarkdownImages —
// so it covers every surface that renders model text through this
// module (Chat final + streaming, Compare, Learn, Teams, Runs,
// Create hub) with no per-caller wiring.
//
// A path links ONLY when it is in the known-files registry: the
// workspace file list from the code graph. An empty registry links
// nothing — a path is never linked on a guess, and a path the graph
// does not index (docs, config, non-source files) stays plain text.
// Paths inside code fences / inline code are never linked (they are
// code, not references), and existing links are left alone.
//
// Clicking a file link opens the Knowledge tab on the file's first
// code-graph symbol (see openCodeFile in knowledge.js); a file with
// no symbols still opens Knowledge with code included and reports that.

const GRAPH_FILE_EXTENSIONS = ['py', 'js', 'jsx', 'mjs', 'cjs', 'ts', 'tsx'];

// A workspace-relative path with a graph-indexed extension: at least
// one directory segment (a bare filename is ambiguous — which file?),
// an optional leading ./, and a trailing boundary so sentence
// punctuation (".", ",", ":") is never swallowed into the link.
const FILE_PATH_PATTERN = new RegExp(
  `(^|[\\s("'\\[{])((?:\\./)?[A-Za-z0-9_.$-]+(?:/[A-Za-z0-9_.$-]+)+`
  + `\\.(?:${GRAPH_FILE_EXTENSIONS.join('|')}))(?=[\\s).,;:"'\\]})]|$)`, 'g');

// Workspace files the renderer may link, as graph rel paths
// ("app/core.py"). Populated from the code graph (see
// setKnownWorkspaceFiles / ensureKnownWorkspaceFiles); empty until
// then, and an empty registry links nothing.
const knownWorkspaceFiles = new Set();
let knownWorkspaceFilesPromise = null;

export function setKnownWorkspaceFiles(paths) {
  knownWorkspaceFiles.clear();
  for (const path of paths || []) {
    if (typeof path === 'string' && path) knownWorkspaceFiles.add(path.replace(/\\/g, '/'));
  }
}


export function ensureKnownWorkspaceFiles() {
  if (knownWorkspaceFilesPromise) return knownWorkspaceFilesPromise;
  knownWorkspaceFilesPromise = (async () => {
    try {
      const { apiFetch } = await import('./http.js');
      // OPT-1 (D-OPT1-3): the file list is a lightweight endpoint
      // (~25 KB). The old call fetched the whole 7.3 MB graph export
      // on every chat render just for these names — and a cold build
      // wedged the backend for ~100 s behind it.
      const data = await (await apiFetch('/code-graph/files')).json();
      if (data.status === 'building') {
        // No graph yet: the server is building it in the background.
        // Best-effort as before — reset so a later render retries and
        // picks the links up then, never a broken render now.
        knownWorkspaceFilesPromise = null;
        return knownWorkspaceFiles;
      }
      setKnownWorkspaceFiles(data.files || []);
    } catch {
      // The graph is best-effort for linking: an unavailable graph
      // means no links, never a broken render.
      knownWorkspaceFilesPromise = null;
    }
    return knownWorkspaceFiles;
  })();
  return knownWorkspaceFilesPromise;
}

let fileLinkWiringInstalled = false;

function ensureFileLinkWiring() {
  if (fileLinkWiringInstalled || typeof document === 'undefined') return;
  fileLinkWiringInstalled = true;
  // Document-level delegation, like the gated-image wiring: it covers
  // streaming content and every caller of parseMarkdown /
  // renderMarkdownStream with no per-container wiring.
  document.addEventListener('click', async (event) => {
    const link = event.target?.closest?.('.md-file-link');
    if (!link || !link.isConnected) return;
    const path = link.dataset.filePath;
    if (!path) return;
    event.preventDefault();
    try {
      const { openToolTab } = await import('../features/tabs/tabs.js');
      openToolTab('knowledge');
      const { openCodeFile } = await import('../features/knowledge/knowledge.js');
      await openCodeFile(path);
    } catch {
      showToast({ type: 'error', title: 'Could not open the file in Knowledge.' });
    }
  });
}

export function linkFilePaths(html, knownFiles = knownWorkspaceFiles) {
  ensureFileLinkWiring();
  if (typeof document === 'undefined') return html;
  if (!knownFiles || !knownFiles.size) return html;
  const template = document.createElement('template');
  template.innerHTML = html;
  const walker = document.createTreeWalker(template.content, NodeFilter.SHOW_TEXT, {
    acceptNode(node) {
      if (!node.nodeValue || !node.nodeValue.includes('.')) return NodeFilter.FILTER_REJECT;
      let parent = node.parentElement;
      while (parent) {
        const tag = parent.tagName;
        if (tag === 'CODE' || tag === 'PRE' || tag === 'A' || tag === 'SCRIPT' || tag === 'STYLE') {
          return NodeFilter.FILTER_REJECT;
        }
        parent = parent.parentElement;
      }
      return NodeFilter.FILTER_ACCEPT;
    },
  });
  const textNodes = [];
  while (walker.nextNode()) textNodes.push(walker.currentNode);
  for (const node of textNodes) {
    const text = node.nodeValue;
    FILE_PATH_PATTERN.lastIndex = 0;
    const matches = [];
    let match;
    while ((match = FILE_PATH_PATTERN.exec(text)) !== null) {
      const raw = match[2];
      const rel = raw.startsWith('./') ? raw.slice(2) : raw;
      if (knownFiles.has(rel)) {
        matches.push({ start: match.index + match[1].length, end: match.index + match[1].length + raw.length, rel });
      }
    }
    if (!matches.length) continue;
    const fragment = document.createDocumentFragment();
    let cursor = 0;
    for (const { start, end, rel } of matches) {
      if (start > cursor) fragment.append(text.slice(cursor, start));
      const link = document.createElement('a');
      link.className = 'md-file-link';
      link.href = '#';
      link.dataset.filePath = rel;
      link.textContent = text.slice(start, end);
      fragment.append(link);
      cursor = end;
    }
    if (cursor < text.length) fragment.append(text.slice(cursor));
    node.replaceWith(fragment);
  }
  return template.innerHTML;
}

export function updateStreamMarkdown(container, markdown, showCursor = false) {
  // FIX6-CHAT: a growing table/code block is replaced on each paint;
  // keep a reader's sideways scroll instead of yanking to the start.
  const scrolls = [...container.querySelectorAll('pre, .table-scroll')]
    .map((el) => ({ left: el.scrollLeft, top: el.scrollTop,
      head: el.textContent.slice(0, 60) }));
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
  container.querySelectorAll('pre').forEach((pre) => syncScrollFade(pre));
  if (scrolls.some(({ left, top }) => left || top)) {
    const now = [...container.querySelectorAll('pre, .table-scroll')];
    scrolls.forEach(({ left, top, head }, index) => {
      const el = now[index];
      if (!el || !(left || top)) return;
      if (head && !el.textContent.startsWith(head.slice(0, 30))) return;
      el.scrollLeft = left;
      el.scrollTop = top;
    });
  }
}

function describeScrollableCode(pre) {
  // PPT10: code fades at whichever edge hides more lines.
  if (!pre.dataset.fadeWired) {
    pre.dataset.fadeWired = '1';
    pre.addEventListener('scroll', () => syncScrollFade(pre),
      { passive: true });
  }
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
  const pendingHighlight = [];
  // Process all pre code blocks
  container.querySelectorAll('pre code').forEach((block) => {
    if (highlightElement(block) === 'pending') pendingHighlight.push(block);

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
      copyBtn.className = 'copy-code-btn copy-code-word-btn';
      copyBtn.innerHTML = '<i class="fa-regular fa-copy" aria-hidden="true"></i><span>Copy</span>';
      copyBtn.setAttribute('aria-label', 'Copy code');
      copyBtn.title = 'Copy code';

      copyBtn.addEventListener('click', async () => {
        try {
          await copyTextToClipboard(source);
          copyBtn.innerHTML = '<i class="fa-solid fa-check" aria-hidden="true"></i><span>Copied</span>';
          copyBtn.classList.add('copied');
          copyBtn.setAttribute('aria-label', 'Copied!');

          setTimeout(() => {
            copyBtn.classList.remove('copied');
            copyBtn.innerHTML = '<i class="fa-regular fa-copy" aria-hidden="true"></i><span>Copy</span>';
            copyBtn.setAttribute('aria-label', 'Copy code');
          }, 1600);
        } catch (err) {
          copyBtn.innerHTML = '<i class="fa-solid fa-xmark" aria-hidden="true"></i><span>Copy failed</span>';
          copyBtn.classList.add('copy-failed');
          copyBtn.setAttribute('aria-label',
            'Copy failed — select the code and copy it manually');
          copyBtn.title = 'Copy failed — select the code and copy it manually';

          setTimeout(() => {
            copyBtn.classList.remove('copy-failed');
            copyBtn.innerHTML = '<i class="fa-regular fa-copy" aria-hidden="true"></i><span>Copy</span>';
            copyBtn.setAttribute('aria-label', 'Copy code');
            copyBtn.title = 'Copy code';
          }, 1600);
        }
      });

      // FIX41-A: Copy/Run visible; rest in one More menu.
      const moreWrap = document.createElement('span');
      moreWrap.className = 'code-more-wrap';
      const moreBtn = document.createElement('button');
      moreBtn.type = 'button';
      moreBtn.className = 'copy-code-btn code-more-btn';
      moreBtn.innerHTML = '<i class="fa-solid fa-ellipsis" aria-hidden="true"></i>';
      moreBtn.setAttribute('aria-label', 'More code actions');
      moreBtn.title = 'More code actions';
      moreBtn.setAttribute('aria-haspopup', 'true');
      moreBtn.setAttribute('aria-expanded', 'false');
      const moreMenu = document.createElement('span');
      moreMenu.className = 'code-more-menu';
      moreMenu.hidden = true;
      moreMenu.setAttribute('role', 'group');
      moreMenu.setAttribute('aria-label', 'More code actions');
      // FIX43-A: the outside-click handler lives only while the
      const onDocumentClick = (event) => {
        if (!moreMenu.hidden && !moreWrap.contains(event.target)) {
          setMoreOpen(false);
        }
      };
      const closeMoreForBack = () => { setMoreOpen(false); moreBtn.focus(); };
      const setMoreOpen = (open) => {
        moreMenu.hidden = !open;
        if (open) pushOverlayHistory(closeMoreForBack); // RR-E: Back = Escape
        else popOverlayHistory(closeMoreForBack);
        if (open) { // FIX44-A: flip above composer
          const bound = moreWrap.closest('.chat-view')
            ?.querySelector('.composer')?.getBoundingClientRect().top
            ?? window.innerHeight;
          moreMenu.classList.toggle('code-more-menu-up',
            moreBtn.getBoundingClientRect().bottom + moreMenu.offsetHeight + 14 > bound);
        }
        moreBtn.setAttribute('aria-expanded', String(open));
        if (open) document.addEventListener('click', onDocumentClick);
        else document.removeEventListener('click', onDocumentClick);
      };
      moreBtn.addEventListener('click', () => setMoreOpen(moreMenu.hidden));
      moreMenu.addEventListener('click', (event) => {
        const btn = event.target.closest('button');
        // Toggles (Wrap/Line numbers) stay open so their new state
        // is visible; one-shot actions close the menu.
        if (btn && !btn.hasAttribute('aria-pressed')) setMoreOpen(false);
      });
      moreWrap.addEventListener('keydown', (event) => {
        if (event.key !== 'Escape' || moreMenu.hidden) return;
        event.preventDefault(); setMoreOpen(false); moreBtn.focus();
      });
      moreWrap.addEventListener('focusout', (event) => {
        if (!moreWrap.contains(event.relatedTarget)) setMoreOpen(false);
      });
      moreWrap.append(moreBtn, moreMenu);
      controls.append(copyBtn);
      const wrap = makeButton('Wrap', () => {
        wrap.setAttribute('aria-pressed', String(codeBlock.classList.toggle('code-wrapped')));
        checkExpandedHeight();
      });
      wrap.setAttribute('aria-pressed', 'false');
      // FIX45-A: Expand in More, only when a full line is hidden;
      // near-fit blocks expand silently (no 9px scrollbar).
      const expand = makeButton('Expand code', () => {
        const expanded = codeBlock.classList.toggle('code-expanded');
        expand.textContent = expanded ? 'Collapse code' : 'Expand code';
        expand.setAttribute('aria-expanded', String(expanded));
        checkExpandedHeight();
      });
      expand.setAttribute('aria-expanded', 'false');
      expand.hidden = true;
      function checkExpandedHeight() {
        syncScrollFade(pre);
        if (!pre.clientHeight || codeBlock.classList.contains('code-expanded')) return;
        const overflow = pre.scrollHeight - pre.clientHeight;
        if (overflow > 0 && overflow <= 28) {
          codeBlock.classList.add('code-expanded');
          expand.hidden = true;
          return;
        }
        expand.hidden = overflow <= 28;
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
      const language = block.className.match(/(?:^|\s)language-([a-zA-Z0-9+#.-]+)(?:\s|$)/)?.[1]?.toLowerCase();
      const extension = ({ javascript: 'js', python: 'py', typescript: 'ts', bash: 'sh',
        js: 'js', ts: 'ts', py: 'py', sh: 'sh', json: 'json', css: 'css', sql: 'sql', yaml: 'yaml',
        'c++': 'cpp', cpp: 'cpp', c: 'c', 'c#': 'cs', csharp: 'cs', 'f#': 'fs', html: 'html',
        jsx: 'jsx', tsx: 'tsx', java: 'java', kotlin: 'kt', swift: 'swift', rust: 'rs', go: 'go',
        ruby: 'rb', php: 'php', markdown: 'md', md: 'md', toml: 'toml', xml: 'xml' })[language] || 'txt';
      moreMenu.append(wrap, numbers, expand, makeButton('Download code', () => { void import('./downloads.js').then(({ downloadText }) => downloadText(source, `code.${extension}`)); }));
      controls.append(moreWrap);
      // Measure once laid out (the node may not be inserted yet).
      requestAnimationFrame(() => {
        checkExpandedHeight();
        if (!pre.clientHeight) setTimeout(checkExpandedHeight, 350);
      });
      // FIX42-A: the block never said what language it was — a
      // right-aligned icon row over anonymous code. One slim
      // header: language on the left, actions on the right.
      const langLabel = document.createElement('span');
      langLabel.className = 'code-lang';
      langLabel.textContent = language || 'Code';
      controls.prepend(langLabel);
      codeBlock.prepend(controls);
    }
  });
  if (pendingHighlight.length) {
    // highlight.js loads on first code block (P11-PERF): upgrade in place
    // once it lands. A failed load leaves plain code — the old fallback.
    // A block the reader already switched to line numbers is left alone:
    // highlighting would flatten the numbered lines they asked for.
    ensureHighlight().then(() => {
      for (const block of pendingHighlight) {
        if (block.isConnected && !block.querySelector('.code-line')) {
          highlightElement(block);
        }
      }
    }).catch(() => {});
  }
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
    controls.className = 'code-block-controls table-controls';
    // FIX45-A: quiet icon actions, no Table word-strip.
    const rows = () => Array.from(table.rows, (row) => Array.from(row.cells, (cell) => cell.textContent.trim()));
    const iconButton = (label, icon, onClick) => {
      const button = makeButton('', onClick);
      button.innerHTML = `<i class="fa-solid ${icon}" aria-hidden="true"></i>`;
      button.setAttribute('aria-label', label);
      button.title = label;
      return button;
    };
    controls.append(iconButton('Copy table', 'fa-copy', async () => {
      try {
        await copyTextToClipboard(rows().map((cells) => cells.join('\t')).join('\n'));
        showToast({ type: 'success', title: 'Table copied' });
      } catch {
        showToast({ type: 'error', title: 'Could not copy the table' });
      }
    }), iconButton('Download CSV', 'fa-download', () => { void import('./downloads.js').then(({ downloadCsv }) => downloadCsv(rows(), 'table.csv')); }));
    table.before(wrapper);
    wrapper.append(controls, scroller);
    scroller.append(table);
  }
}

function renderEquation(math, source, display) {
  if (!window.katex?.render) return false;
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
  return true;
}

function enhanceMath(container) {
  const equations = Array.from(container.querySelectorAll('.math-display, .math-inline'));
  // Equations KaTeX has not rendered yet (the lib loads on first use).
  const pending = [];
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
    // OPT-8: KaTeX loads on first use. When it is already loaded the render
    // is synchronous, as before; otherwise the equation is queued and
    // upgraded in place once the load lands (the source text stays visible
    // until then, and stays as the fallback if the load fails).
    if (!renderEquation(math, source, display)) pending.push([math, source, display]);
    const copy = makeButton('Copy LaTeX', async () => {
      try {
        await copyTextToClipboard(source);
        showToast({ type: 'success', title: 'LaTeX copied' });
      } catch {
        showToast({ type: 'error', title: 'Could not copy LaTeX' });
      }
    });
    copy.classList.add('copy-latex-btn');
    copy.setAttribute('aria-label', `Copy LaTeX for equation ${index + 1}: ${labelSource}`);
    math.after(copy);
  }
  if (pending.length) {
    // KaTeX loads on first use (OPT-8): upgrade the queued equations in
    // place once it lands. A failed load leaves the source text visible —
    // the same degradation as a missing library.
    ensureKaTeX().then(() => {
      for (const [math, source, display] of pending) {
        if (math.isConnected) renderEquation(math, source, display);
      }
    }).catch(() => {});
  }
}

let diagramId = 0;


export async function renderMermaidSvg(source, { flowchart = null } = {}) {
  if (typeof DOMPurify === 'undefined') {
    throw new Error('Diagram preview is unavailable.');
  }
  // OPT-8: Mermaid loads on first use — the preview button / diagram editor
  // is the first use, so the 2.9 MB lib is never fetched for plain chats.
  await ensureMermaid();
  // D-FIN-5-J: only the `%%{init ...}%%` directive is allowed through.
  // Mermaid itself denies directive overrides of its secure keys
  // (securityLevel/startOnLoad/maxTextSize/secure, plus __-prefixed keys),
  // so an init block cannot weaken the strict level set below, and the
  // DOMPurify pass after render still strips any markup a directive
  // re-enables. The shipped diagram catalogue prefixes every template
  // with an init block (theme + accent/font variables), so rejecting all
  // `%%{` made every shipped template fail its preview. Frontmatter and
  // any other directive are still rejected.
  // D-FIN-5-J, second layer: the shipped catalogue's init blocks carry
  // the brand slots __ACCENT__ / __FONT__, which Mermaid parses as
  // colours and rejects ("Unsupported color format"). The render copy
  // fills them with the guide defaults (backend diagrams.py
  // DEFAULT_ACCENT / DEFAULT_FONT) — inside init-directive lines only,
  // so a label that literally says __ACCENT__ is left alone, and the
  // caller's source keeps its slots for brand application.
  const rendered = source.split('\n').map((line) =>
    /^\s*%%\{init:/.test(line)
      ? line.replaceAll('__ACCENT__', '#3A7BD5').replaceAll('__FONT__', 'Inter, system-ui, sans-serif')
      : line).join('\n');
  if (rendered.length > 20_000 || /%%\s*\{(?!\s*init\b)|^\s*---/m.test(rendered)) {
    throw new Error('Diagram source is too long or contains configuration overrides.');
  }
  // P3-46: `flowchart` carries Mermaid flowchart overrides (nodeSpacing,
  // rankSpacing, curve) from the diagram tweaks panel. Only the keys the
  // caller passes are set — an absent key keeps Mermaid's own default,
  // so a call without overrides renders exactly as before.
  const flowchartOverrides = flowchart && typeof flowchart === 'object' ? flowchart : {};
  // RZ-D: suppressErrorRendering stops Mermaid painting its own
  // giant "Syntax error in text" bomb into <body>, where it stuck
  // across every tab (seen at 390px). The caller shows plain words.
  window.mermaid.initialize({ startOnLoad: false, securityLevel: 'strict', suppressErrorRendering: true, flowchart: { htmlLabels: false, ...flowchartOverrides } });
  const renderId = `sangam-diagram-${++diagramId}`;
  let svg;
  try {
    ({ svg } = await window.mermaid.render(renderId, rendered));
  } finally {
    // Belt and braces for older bundles: Mermaid appends its work
    // node to <body>; never leave one behind after a failure.
    document.getElementById(renderId)?.remove();
    document.getElementById(`d${renderId}`)?.remove();
  }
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
    // Fallback text alternative for every diagram whose source has no
    // parsed view (and a verbatim companion for the ones that do): the
    // source itself as a focusable named scroll region, the Research
    // cited-report precedent, so long lines scroll by keyboard at 320px.
    pre.tabIndex = 0;
    pre.setAttribute('role', 'region');
    pre.setAttribute('aria-label', 'Scrollable diagram source');
    details.append(summary, pre);
    diagram.replaceChildren(details);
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
        svg.setAttribute('aria-hidden', 'true'); // FIX40-C: region label + source carry it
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
    diagram.prepend(button, status, preview);
    // Structured text view, derived from the same source as the preview so
    // the two cannot drift apart. Sources with no parsed view (info,
    // unknown types, over-cap or unparseable sources) keep the
    // "Diagram source" disclosure above — now a focusable named scroll
    // region — and no text view is rendered. FIX31-C: the parsers live
    // in mermaid_text.js and load only when a diagram exists (the
    // enhanceFigures precedent); the view lands in the same position
    // (after the preview, before the source disclosure) a tick later,
    // and a failed load keeps the source disclosure, as before.
    import('./mermaid_text.js').then(({ mermaidDiagramText }) => {
      // Finalize can run before the reply is attached, so connectedness
      // is not required — only that this diagram still holds the preview.
      if (preview.parentElement !== diagram) return;
      const textHtml = mermaidDiagramText(source);
      if (!textHtml) return;
      const template = document.createElement('template');
      template.innerHTML = textHtml;
      const textView = template.content.firstElementChild;
      if (textView) preview.after(textView);
    }).catch(() => {});
  }
}

/**
 * Apply syntax highlighting to a single code block element.
 */
export function highlightElement(element) {
  // Returns 'pending' when the block is highlightable but highlight.js
  // has not loaded yet (P11-PERF lazy load); undefined otherwise.
  // Get the language class from the parent <pre> element
  const pre = element.parentElement;
  if (!pre) return undefined;

  // Extract language from class (e.g., "language-javascript" -> "javascript")
  const languageMatch = (element.className + ' ' + pre.className).match(/language-(\w+)/);
  if (!languageMatch) return undefined;

  const language = languageMatch[1];
  const normalizedLanguage = LANGUAGE_ALIASES[language] || language;

  // Only highlight if the language is supported by highlight.js
  if (SUPPORTED_LANGUAGES.has(normalizedLanguage)
      && !element.dataset.highlighted) {
    if (typeof window !== 'undefined' && window.hljs) {
      element.classList.add(`language-${normalizedLanguage}`);
      window.hljs.highlightElement(element);
    } else {
      return 'pending';
    }
  }
  return undefined;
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
  enhanceFigures(container);
}

// P3-23 (#89 anatomy, SVG-only): fenced ```figure blocks become
// interactive isometric figures inline. Fire-and-forget dynamic import
// (the renderer is only needed when a figure block exists); blocks
// that do not parse yet — e.g. mid-stream — stay as source and are
// retried on the next finalize pass.
function enhanceFigures(container) {
  if (!container.querySelector('pre > code[class*="language-figure"]')) return;
  import('./figure_artifact.js').then((mod) => {
    if (container.isConnected) mod.enhanceFigureBlocks(container);
  }).catch(() => {});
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
 * True when marked + DOMPurify are available on the page.
 */
export function areMarkdownLibsLoaded() {
  return typeof marked !== 'undefined' && typeof DOMPurify !== 'undefined';
}

/**
 * Build a CSP directive string suitable for the markdown pipeline
 * (vendored scripts + inline styles used by highlight.js / KaTeX output).
 * Stabilisation batch 8: no CDN origin remains — all libraries are vendored
 * under js/vendor/, so 'self' covers them.
 */
export function getMarkdownCSP() {
  return [
    "script-src 'self' 'unsafe-inline'",
    "style-src 'self' 'unsafe-inline'",
    "font-src 'self' data:",
  ].join('; ');
}

/**
 * Relax the page CSP so vendored markdown libraries and their output can load.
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
