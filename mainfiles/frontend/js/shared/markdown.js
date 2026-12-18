/**
 * Markdown rendering with syntax highlighting.
 * Uses marked.js 15+ and highlight.js from CDN with DOMPurify sanitization.
 * Supports streaming incremental rendering and final enhanced render pass.
 */

import { copyTextToClipboard, escapeHtml } from './utils.js';
import { showToast } from './toast.js';
// FIX11-PERF: download helpers load on the Download click, not
// on first load (they were eager through this module).

// ---------------------------------------------------------------------------
// OPT-8: lazy vendor loading (D-OPT8-2). Mermaid (2.9 MB) and KaTeX
// (277 KB + fonts) used to load eagerly from index.html on every first
// load, although most chats never render a diagram or an equation. Both
// are now fetched on first use only, through these loaders:
//
// - One shared in-flight promise each: concurrent renders share one fetch.
// - A failed load clears the promise, so a later render can retry instead
//   of caching the failure forever.
// - Same-origin scripts only (the page CSP is `script-src 'self'`), and the
//   KaTeX script keeps the SRI hash index.html used to carry.
// - KaTeX's stylesheet is injected on first math use; its fonts then load
//   on demand through the stylesheet, as before.
// - `auto-render.min.js` is NOT loaded: no caller of `renderMathInElement`
//   exists in app code — markdown.js calls `window.katex.render` directly.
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
  const rendered = openExternalMarkdownLinks(linkFilePaths(gateMarkdownImages(DOMPurify.sanitize(html, {
    ADD_TAGS: ['math-display', 'math-inline', 'mermaid-diagram'],
    ADD_ATTR: ['class'],
  }))));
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
  const rendered = openExternalMarkdownLinks(linkFilePaths(gateMarkdownImages(DOMPurify.sanitize(html, {
    ADD_TAGS: ['math-display', 'math-inline', 'mermaid-diagram'],
    ADD_ATTR: ['class'],
    KEEP_CONTENT: true,
  }))));
  ensureFullFontAwesome(rendered);
  return rendered;
}

// ---------------------------------------------------------------------------
// SG-0086 Markdown images.
//
// Threat model (decided 2026-12-04 by delegation; full record in RESUME.md
// and CODEX_PROGRESS.md): the Markdown author can be anyone but the viewer
// — model output (a prompt-injection via tool outputs, retrieved documents
// or a crawled web page can plant an image URL the model reproduces), a
// shared chat from another account, or an imported artifact — and a rendered
// <img src="https://tracker…"> is a GET the viewer's browser makes
// automatically (IP, user-agent, timing, Referer, a per-message unique URL:
// the classic tracking pixel). DOMPurify 3.2.4 with the default URI policy
// keeps remote srcs, protocol-relative srcs, raw-HTML <img> srcs, srcset and
// data: URIs, and the page CSP has no img-src directive, so the renderer
// itself must classify every image by src — uniformly, with no per-caller
// trust flag (the renderer cannot know the author).
//
//   auto   — same-origin URLs under the two known image-serving prefixes
//            (GET /media/{id} is owner-required, private/no-store; the chat
//            attachment route is chat-scoped) and small raster data: URIs.
//            No third party learns anything; these load directly.
//   gated  — everything else with a usable src: remote http(s), any other
//            same-origin URL, non-raster data: URIs, oversized raster data:
//            URIs. Rendered as a native button naming the image and its
//            host; nothing is fetched until the user clicks it.
//   blocked — no usable src after sanitisation (javascript:/file: stripped
//            by DOMPurify). Rendered as plain text; there is nothing to load.
//
// srcset is stripped from every image: DOMPurify keeps it on raw-HTML <img>
// and a srcset URL would otherwise bypass the classification.
//
// Alt text is non-negotiable: an auto-loaded image gets a native
// "Image description" disclosure beside it (the citation-preview /
// Read-diagram precedent); a gated button carries the alt text in its
// accessible name and gains the same disclosure once loaded; the blocked
// marker's text IS the alt text. A failed load becomes plain error text.
//
// No server-side image proxy (a new SSRF surface for a problem click-to-load
// solves client-side) and no CSP img-src tightening (a meta CSP cannot
// express per-image user consent, and blob: URLs from the existing stored
// image path need img-src blob:). DOMPurify stays the XSS layer.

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
// SG-0094 Third-party links (D-OWN2-2, decided 2026-12-06 by delegation).
//
// Marked's default link renderer emits <a href="..."> with no target, so
// clicking a third-party link in a rendered reply navigates the whole app
// tab away to that site — replacing Chat, exactly what SG-0094 forbids.
// (The citation links in message_view.js already carry target="_blank";
// the Markdown body links did not, and no global click handler intercepts
// them.) This post-sanitise DOM pass — the same pattern as
// gateMarkdownImages, applied identically in parseMarkdown and
// renderMarkdownStream so final and streaming renders cannot drift —
// retargets only external links: an <a> whose href is http(s) and whose
// origin differs from location.origin always gets target="_blank" plus
// rel="noopener noreferrer" (rel tokens merged when already present).
// The target is forced, not honoured when the author set one: the
// renderer is the enforcement point and model output / imported
// artifacts are untrusted authors, so an author-set target="_self" on
// an external link would still replace Chat. Same-origin links,
// #fragment links (including footnotes) and non-http(s) schemes
// (mailto:, and javascript:/file: which DOMPurify already strips) are
// untouched: they are Sangam's own URL space, in-page anchors, or
// non-navigations — not third-party URLs. Client-side only: no fetch,
// no leak (noopener + noreferrer), no per-caller trust flag — the
// renderer cannot know the author (the SG-0086 reasoning). Research
// (plain <pre>) and Notebook notes (escaped text) have no Markdown
// link path and are untouched.
export function openExternalMarkdownLinks(html) {
  if (typeof document === 'undefined') return html;
  const template = document.createElement('template');
  template.innerHTML = html;
  for (const link of template.content.querySelectorAll('a[href]')) {
    const href = link.getAttribute('href');
    if (!href) continue;
    let url;
    try {
      url = new URL(href, location.href);
    } catch {
      continue;
    }
    if (url.protocol !== 'http:' && url.protocol !== 'https:') continue;
    if (url.origin === location.origin) continue;
    link.setAttribute('target', '_blank');
    const rel = new Set((link.getAttribute('rel') || '').split(/\s+/).filter(Boolean));
    rel.add('noopener');
    rel.add('noreferrer');
    link.setAttribute('rel', [...rel].join(' '));
    // FIX9-UI: a new tab must not surprise screen-reader users.
    if (!/new tab|new window/i.test(link.textContent || '')) {
      const note = document.createElement('span');
      note.className = 'sr-only';
      note.textContent = ' (opens in new tab)';
      link.appendChild(note);
    }
  }
  return template.innerHTML;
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
      copyBtn.className = 'copy-code-btn';
      copyBtn.innerHTML = '<i class="fa-regular fa-copy" aria-hidden="true"></i>';
      copyBtn.setAttribute('aria-label', 'Copy code');

      copyBtn.addEventListener('click', async () => {
        try {
          await copyTextToClipboard(source);
          copyBtn.innerHTML = '<i class="fa-solid fa-check" aria-hidden="true"></i>';
          copyBtn.setAttribute('aria-label', 'Copied!');

          setTimeout(() => {
            copyBtn.innerHTML = '<i class="fa-regular fa-copy" aria-hidden="true"></i>';
            copyBtn.setAttribute('aria-label', 'Copy code');
          }, 1600);
        } catch (err) {
          copyBtn.innerHTML = '<i class="fa-solid fa-xmark" aria-hidden="true"></i>';
          copyBtn.setAttribute('aria-label', 'Copy failed');

          setTimeout(() => {
            copyBtn.innerHTML = '<i class="fa-regular fa-copy" aria-hidden="true"></i>';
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
      controls.append(wrap, numbers, expand, makeButton('Download code', () => { void import('./downloads.js').then(({ downloadText }) => downloadText(source, `code.${extension}`)); }));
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
    controls.className = 'code-block-controls';
    const rows = () => Array.from(table.rows, (row) => Array.from(row.cells, (cell) => cell.textContent.trim()));
    controls.append(makeButton('Copy table', async () => {
      try {
        await copyTextToClipboard(rows().map((cells) => cells.join('\t')).join('\n'));
        showToast({ type: 'success', title: 'Table copied' });
      } catch {
        showToast({ type: 'error', title: 'Could not copy the table' });
      }
    }), makeButton('Download CSV', () => { void import('./downloads.js').then(({ downloadCsv }) => downloadCsv(rows(), 'table.csv')); }));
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

// Shared helpers for the non-flowchart Mermaid text views (SG-0086).
// Every parser below follows the flowchart precedent: it restates the
// source, caps at 500 items / 800 links, skips unparseable lines whole,
// invents nothing, and returns null when nothing parseable remains.
// Entries (participants, classes, states, entities, slices, tasks, ...)
// count as items; relationships, transitions, messages and flows count
// as links. A parser that only has entries applies the 500 cap to them.
const MERMAID_TEXT_ITEM_CAP = 500;
const MERMAID_TEXT_LINK_CAP = 800;

function mermaidSourceLines(source) {
  return String(source || '')
    .split('\n')
    .map((line) => line.split('%%')[0].trim())
    .filter(Boolean);
}

// Mindmap depth lives in leading whitespace, so its parser needs lines
// with indentation preserved (comments still stripped).
function mermaidRawLines(source) {
  return String(source || '')
    .split('\n')
    .map((line) => line.split('%%')[0])
    .filter((line) => line.trim());
}

function mermaidUnquote(text) {
  const trimmed = String(text || '').trim();
  if (trimmed.length >= 2 && trimmed.startsWith('"') && trimmed.endsWith('"')) {
    return trimmed.slice(1, -1);
  }
  return trimmed;
}

function mermaidOverCap(items, links) {
  return items > MERMAID_TEXT_ITEM_CAP || links > MERMAID_TEXT_LINK_CAP;
}

// SG-0086: the author's own accessible description, surfaced verbatim in
// the text view. Mermaid accepts `accDescr: <text>` and the multi-line
// `accDescr { ... }` block; Mermaid itself renders it as the SVG <desc>,
// but every text-view parser skips the line, so the keyboard view drops
// it. First non-empty description wins; an empty one renders nothing.
// Lines are the parsers' comment-stripped, trimmed lines, so a blank
// line inside a block is dropped and indentation is not preserved.
function mermaidAccDescr(source) {
  const lines = mermaidSourceLines(source);
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const single = /^accDescr\s*:\s*(.+)$/.exec(line);
    if (single) return single[1].trim();
    const open = /^accDescr\s*\{(.*)$/.exec(line);
    if (!open) continue;
    const parts = [];
    let rest = open[1];
    for (;;) {
      const close = /^(.*?)\}\s*$/.exec(rest);
      if (close) {
        if (close[1].trim()) parts.push(close[1].trim());
        break;
      }
      if (rest.trim()) parts.push(rest.trim());
      i++;
      if (i >= lines.length) break;
      rest = lines[i];
    }
    const text = parts.join('\n');
    if (text) return text;
  }
  return '';
}

// Same outer shell as the flowchart view: a native "Read diagram"
// disclosure; sections are <p> headings over <ul> (or <ol> when the
// order is the content, as in a git history). Sections with no items
// are omitted, so no empty list ever renders.
function mermaidTextView(title, sections, description) {
  const body = sections
    .filter(({ items }) => items && items.length)
    .map(({ heading, items, ordered }) => {
      const tag = ordered ? 'ol' : 'ul';
      return `<p>${escapeHtml(heading)}</p><${tag}>${items.join('')}</${tag}>`;
    })
    .join('');
  if (!body) return '';
  return `<details class="create-diagram-text mermaid-diagram-text"><summary>Read diagram</summary>\n`
    + `${description ? `<p class="mermaid-diagram-descr">Description: ${escapeHtml(description)}</p>` : ''}${title ? `<p>${escapeHtml(title)}</p>` : ''}${body}</details>`;
}

// `Label (id)` in lists, the id alone in links when the label is long —
// the flowchart rule, shared by the parsers that name endpoints.
function mermaidEndpointName(known, id, label) {
  const text = label ?? known.get(id) ?? id;
  if (text === id) return escapeHtml(id);
  return escapeHtml(text.length <= 80 ? `${text} (${id})` : id);
}

// sequenceDiagram: participants + messages in source order. Dotted
// arrows (-->>/--x) are Mermaid's return-message form, named ", reply";
// activate/deactivate/autonumber are lifeline presentation and are
// skipped — the messages already convey the conversation.
function parseMermaidSequence(source) {
  const lines = mermaidSourceLines(source);
  if (!lines.length || lines[0] !== 'sequenceDiagram') return null;
  const participants = new Map(); // id -> label
  const messages = []; // <li> strings, in source order
  const remember = (id, label) => {
    if (!participants.has(id)) participants.set(id, label || id);
    else if (label && label !== id) participants.set(id, label);
  };
  const BLOCK_LABEL = {
    loop: 'Loop', alt: 'Alt', opt: 'Option', par: 'Parallel',
    critical: 'Critical', break: 'Break', else: 'Else', and: 'And', box: 'Group',
  };
  for (const line of lines.slice(1)) {
    if (/^(direction|accTitle|accDescr|autonumber|activate|deactivate|end$|rect\b)/.test(line)) continue;
    const participant = /^(actor|participant)\s+([A-Za-z0-9_]+)(?:\s+as\s+(.+))?$/.exec(line);
    if (participant) {
      remember(participant[2], mermaidUnquote(participant[3] || participant[2]));
      continue;
    }
    const note = /^Note\s+(left of|right of|over)\s+([^:]+):\s*(.+)$/.exec(line);
    if (note) {
      const actors = note[2].split(',').map((actor) => actor.trim()).filter(Boolean).join(', ');
      messages.push(`<li>Note (${escapeHtml(actors)}): ${escapeHtml(note[3].trim())}</li>`);
      continue;
    }
    const block = /^(loop|alt|opt|par|critical|break|else|and|box)\b\s*(.*)$/.exec(line);
    if (block) {
      messages.push(`<li>${BLOCK_LABEL[block[1]]}${block[2] ? `: ${escapeHtml(block[2].trim())}` : ''}</li>`);
      continue;
    }
    const message = /^([A-Za-z0-9_]+)\s*(-->>|->>|-->|->|--x|-x)([+-]?)\s*([A-Za-z0-9_]+)\s*:\s*(.*)$/.exec(line);
    if (message) {
      const [, from, arrow, , to, text] = message;
      remember(from);
      remember(to);
      const reply = arrow === '-->>' || arrow === '--x' ? ', reply' : '';
      messages.push(`<li>From ${mermaidEndpointName(participants, from)} to ${mermaidEndpointName(participants, to)}: ${escapeHtml(text.trim())}${reply}</li>`);
      continue;
    }
    // Anything else (including malformed lines) is skipped whole.
  }
  if (mermaidOverCap(participants.size, messages.length)) return null;
  const participantItems = Array.from(participants, ([id, label]) =>
    `<li>${escapeHtml(label === id ? id : `${label} (${id})`)}</li>`);
  return {
    title: '',
    sections: [
      { heading: 'Participants', items: participantItems },
      { heading: 'Messages', items: messages },
    ],
  };
}

// classDiagram: classes with members + relationships. The eight
// documented operators (and their reversed forms) map to kind words;
// a relationship line with any other operator is skipped whole.
const MERMAID_CLASS_KINDS = {
  '<|--': 'inheritance', '--|>': 'inheritance',
  '*--': 'composition', '--*': 'composition',
  'o--': 'aggregation', '--o': 'aggregation',
  '-->': 'association', '<--': 'association',
  '..>': 'dependency', '<..': 'dependency',
  '..|>': 'realization', '<|..': 'realization',
  '--': 'link', '..': 'dashed link',
};
const MERMAID_CLASS_REL_RE = /^([A-Za-z0-9_~.]+)\s*(?:"([^"]*)"\s*)?(\<\|--|--\|>|\*--|--\*|o--|--o|-->|<--|\<\|..|\.\.\|>|\<\.\.|\.\.>|--|..)\s*(?:"([^"]*)"\s*)?([A-Za-z0-9_~.]+)(?:\s*:\s*(.*))?$/;

function parseMermaidClass(source) {
  const lines = mermaidSourceLines(source);
  if (!lines.length || lines[0] !== 'classDiagram') return null;
  const classes = new Map(); // name -> members[]
  const relationships = [];
  let currentClass = null;
  const remember = (name) => {
    if (!classes.has(name)) classes.set(name, []);
  };
  for (const line of lines.slice(1)) {
    if (/^(direction|accTitle|accDescr|cssClass|link|click)\b/.test(line)) continue;
    if (line === '}' || line === 'end') { currentClass = null; continue; }
    if (line.startsWith('namespace ')) continue;
    const blockOpen = /^class\s+([A-Za-z0-9_~.]+)\s*\{(.*)$/.exec(line);
    if (blockOpen) {
      remember(blockOpen[1]);
      const rest = blockOpen[2].trim();
      if (rest.includes('}')) {
        // Single-line block: members between the braces, ';'-separated.
        for (const member of rest.slice(0, rest.indexOf('}')).split(';')) {
          const text = member.trim();
          if (text) classes.get(blockOpen[1]).push(text);
        }
        currentClass = null;
      } else {
        currentClass = blockOpen[1];
        if (rest) classes.get(blockOpen[1]).push(rest);
      }
      continue;
    }
    if (currentClass) {
      classes.get(currentClass).push(line);
      continue;
    }
    const relation = MERMAID_CLASS_REL_RE.exec(line);
    if (relation) {
      const [, from, leftCard, operator, rightCard, to, label] = relation;
      remember(from);
      remember(to);
      const kind = MERMAID_CLASS_KINDS[operator];
      const cards = [leftCard, rightCard].filter(Boolean);
      relationships.push(`<li>From ${escapeHtml(from)} to ${escapeHtml(to)}, ${kind}`
        + `${label ? `, ${escapeHtml(mermaidUnquote(label))}` : ''}`
        + `${cards.length ? `, ${cards.map(escapeHtml).join(' to ')}` : ''}</li>`);
      continue;
    }
    const bare = /^class\s+([A-Za-z0-9_~.]+)$/.exec(line);
    if (bare) { remember(bare[1]); continue; }
    const member = /^([A-Za-z0-9_~.]+)\s*:\s*(.+)$/.exec(line);
    if (member) {
      remember(member[1]);
      classes.get(member[1]).push(member[2].trim());
      continue;
    }
    // Anything else (including css-class applications such as
    // `class Order myStyle`) is skipped whole.
  }
  if (mermaidOverCap(classes.size, relationships.length)) return null;
  const classItems = Array.from(classes, ([name, members]) =>
    members.length
      ? `<li>${escapeHtml(name)}<ul>${members.map((member) => `<li>${escapeHtml(member)}</li>`).join('')}</ul></li>`
      : `<li>${escapeHtml(name)}</li>`);
  return {
    title: '',
    sections: [
      { heading: 'Classes', items: classItems },
      { heading: 'Relationships', items: relationships },
    ],
  };
}

// stateDiagram / stateDiagram-v2: states + transitions. [*] is Start as
// a source and End as a target. Composite `state X {` blocks flatten —
// inner transitions still list. A `state X : description` line labels a
// state that has no label yet. Multi-line notes are skipped whole.
function parseMermaidState(source) {
  const lines = mermaidSourceLines(source);
  if (!lines.length || !/^stateDiagram(-v2)?\b/.test(lines[0])) return null;
  const states = new Map(); // id -> {label, marker}
  const transitions = [];
  const notes = [];
  let inNote = false;
  const remember = (id, label, marker) => {
    if (states.has(id)) {
      const previous = states.get(id);
      states.set(id, {
        label: label && label !== id ? label : previous.label,
        marker: marker ?? previous.marker,
      });
    } else {
      states.set(id, { label: label || id, marker: marker ?? null });
    }
  };
  const endpoint = (id) => {
    if (id === '[*]') return null; // handled by the caller (Start/End)
    return mermaidEndpointName(new Map(Array.from(states, ([key, { label }]) => [key, label])), id);
  };
  for (const line of lines.slice(1)) {
    if (inNote) {
      if (line === 'end note') inNote = false;
      continue;
    }
    if (/^(direction|accTitle|accDescr)\b/.test(line) || line === '}' || line === 'end note') continue;
    const noteStart = /^note\s+(right|left)\s+of\s+(\S+)$/.exec(line);
    if (noteStart) { inNote = true; continue; }
    const note = /^note\s+(right|left)\s+of\s+(\S+)\s*:\s*(.+)$/.exec(line);
    if (note) {
      notes.push(`<li>Note (${escapeHtml(note[2])}): ${escapeHtml(note[3].trim())}</li>`);
      continue;
    }
    const definition = /^state\s+(?:"([^"]+)"\s+as\s+)?([A-Za-z0-9_]+)\s*(<<\s*(fork|join|choice)\s*>>)?\s*\{?$/.exec(line);
    if (definition) {
      remember(definition[2], definition[1] || definition[2], definition[4] || null);
      continue;
    }
    const description = /^state\s+([A-Za-z0-9_]+)\s*:\s*(.+)$/.exec(line);
    if (description) {
      if (!states.has(description[1])) remember(description[1], description[2].trim());
      else if (states.get(description[1]).label === description[1]) {
        states.get(description[1]).label = description[2].trim();
      }
      continue;
    }
    const transition = /^(\[\*\]|[A-Za-z0-9_]+)\s*-->\s*(\[\*\]|[A-Za-z0-9_]+)(?:\s*:\s*(.*))?$/.exec(line);
    if (transition) {
      const [, from, to, label] = transition;
      if (from !== '[*]') remember(from);
      if (to !== '[*]') remember(to);
      const fromText = from === '[*]' ? 'Start' : endpoint(from);
      const toText = to === '[*]' ? 'End' : endpoint(to);
      transitions.push(`<li>From ${fromText} to ${toText}${label ? `, ${escapeHtml(label.trim())}` : ''}</li>`);
      continue;
    }
    // Anything else is skipped whole.
  }
  if (mermaidOverCap(states.size, transitions.length)) return null;
  const stateItems = Array.from(states, ([id, { label, marker }]) =>
    `<li>${escapeHtml(label === id ? id : `${label} (${id})`)}${marker ? `, ${marker}` : ''}</li>`);
  return {
    title: '',
    sections: [
      { heading: 'States', items: stateItems },
      { heading: 'Transitions', items: transitions },
      { heading: 'Notes', items: notes },
    ],
  };
}

// erDiagram: entities with attributes + relationships. Cardinality is
// crow's-foot tokens rendered in words (an unrecognised token is shown
// verbatim, never re-mapped); the `--`/`..` middle names whether the
// relationship is identifying. Word-form cardinalities
// (`only one to zero or more ORDER`) are accepted too.
const MERMAID_ER_CARDINALITY = {
  '||': 'exactly one', '|o': 'zero or one', 'o|': 'zero or one',
  '}o': 'zero or more', 'o{': 'zero or more',
  '}|': 'one or more', '|{': 'one or more',
  'only one': 'exactly one', '1': 'exactly one',
  'zero or one': 'zero or one', 'one or zero': 'zero or one',
  'zero or more': 'zero or more', 'zero or many': 'zero or more', '0+': 'zero or more',
  'one or more': 'one or more', 'one or many': 'one or more', '1+': 'one or more',
};
const MERMAID_ER_WORD = 'only one|zero or one|zero or more|one or more|1|0\\+|1\\+';
const MERMAID_ER_REL_RE = new RegExp(
  `^([A-Za-z0-9_-]+)\\s+(?:([|o}{]{2})(--|..)([|o}{]{2})|(${MERMAID_ER_WORD})\\s+(to|optionally to)\\s+(${MERMAID_ER_WORD}))\\s+([A-Za-z0-9_-]+)\\s*:\\s*(.*)$`,
);

function parseMermaidEr(source) {
  const lines = mermaidSourceLines(source);
  if (!lines.length || lines[0] !== 'erDiagram') return null;
  const entities = new Map(); // name -> attributes[]
  const relationships = [];
  let currentEntity = null;
  const remember = (name) => {
    if (!entities.has(name)) entities.set(name, []);
  };
  for (const line of lines.slice(1)) {
    if (/^(accTitle|accDescr)\b/.test(line)) continue;
    if (line === '}') { currentEntity = null; continue; }
    if (currentEntity) {
      if (line.endsWith('}')) {
        const attribute = line.slice(0, -1).trim();
        if (attribute) entities.get(currentEntity).push(attribute);
        currentEntity = null;
      } else {
        entities.get(currentEntity).push(line);
      }
      continue;
    }
    const blockOpen = /^([A-Za-z0-9_-]+)\s*\{(.*)$/.exec(line);
    if (blockOpen) {
      remember(blockOpen[1]);
      const rest = blockOpen[2].trim();
      if (rest.includes('}')) {
        const attribute = rest.slice(0, rest.indexOf('}')).trim();
        if (attribute) entities.get(blockOpen[1]).push(attribute);
      } else {
        currentEntity = blockOpen[1];
        if (rest) entities.get(blockOpen[1]).push(rest);
      }
      continue;
    }
    const relation = MERMAID_ER_REL_RE.exec(line);
    if (relation) {
      const [, from, leftTok, middle, rightTok, leftWord, wordMiddle, rightWord, to, label] = relation;
      remember(from);
      remember(to);
      const left = MERMAID_ER_CARDINALITY[leftTok || leftWord] || (leftTok || leftWord);
      const right = MERMAID_ER_CARDINALITY[rightTok || rightWord] || (rightTok || rightWord);
      const identifying = (middle || wordMiddle) === '--' || (middle || wordMiddle) === 'to'
        ? 'identifying' : 'non-identifying';
      relationships.push(`<li>From ${escapeHtml(from)} to ${escapeHtml(to)}`
        + `${label ? `, ${escapeHtml(mermaidUnquote(label))}` : ''}`
        + ` (${escapeHtml(left)} to ${escapeHtml(right)}, ${identifying})</li>`);
      continue;
    }
    // A bare entity name with no block and no relationship is an entity
    // with no attributes; anything else is skipped whole.
    if (/^[A-Za-z0-9_-]+$/.test(line)) remember(line);
  }
  if (mermaidOverCap(entities.size, relationships.length)) return null;
  const entityItems = Array.from(entities, ([name, attributes]) =>
    attributes.length
      ? `<li>${escapeHtml(name)}<ul>${attributes.map((attr) => `<li>${escapeHtml(attr)}</li>`).join('')}</ul></li>`
      : `<li>${escapeHtml(name)}</li>`);
  return {
    title: '',
    sections: [
      { heading: 'Entities', items: entityItems },
      { heading: 'Relationships', items: relationships },
    ],
  };
}

// Gantt / journey / timeline share the shape: an optional title, named
// sections, and colon-separated entries. Entry specs are verbatim.
function parseMermaidTitledSections(source, header, entryRe, renderEntry) {
  const lines = mermaidSourceLines(source);
  if (!lines.length || lines[0] !== header) return null;
  let title = '';
  const sections = [];
  let current = null;
  const ensureSection = (name) => {
    if (!current || current.name !== name) {
      current = { name, items: [] };
      sections.push(current);
    }
    return current;
  };
  for (const line of lines.slice(1)) {
    if (/^(accTitle|accDescr)\b/.test(line)) continue;
    const titleMatch = /^title\s+(.+)$/.exec(line);
    if (titleMatch) { title = titleMatch[1].trim(); continue; }
    const section = /^section\s+(.+)$/.exec(line);
    if (section) { ensureSection(section[1].trim()); continue; }
    const entry = entryRe.exec(line);
    if (entry) {
      ensureSection(current ? current.name : null);
      const rendered = renderEntry(entry);
      current.items.push(...(Array.isArray(rendered) ? rendered : [rendered]));
      continue;
    }
    // Config lines (dateFormat, axisFormat, includes, excludes,
    // todayMarker, click) and anything else are skipped whole.
  }
  const total = sections.reduce((sum, section) => sum + section.items.length, 0);
  if (mermaidOverCap(total, 0)) return null;
  return {
    title,
    sections: sections.map(({ name, items }) => ({
      heading: name || 'Tasks',
      items,
    })),
  };
}

function parseMermaidGantt(source) {
  const parsed = parseMermaidTitledSections(
    source,
    'gantt',
    /^([^:]+?)\s*:\s*(.+)$/,
    ([, name, spec]) => `<li>${escapeHtml(name.trim())} : ${escapeHtml(spec.trim())}</li>`,
  );
  if (!parsed || !parsed.sections.some(({ items }) => items.length)) return null;
  return parsed;
}

function parseMermaidJourney(source) {
  const parsed = parseMermaidTitledSections(
    source,
    'journey',
    /^(.+?)\s*:\s*([0-9]+(?:\.[0-9]+)?)\s*:\s*(.+)$/,
    ([, name, score, actors]) =>
      `<li>${escapeHtml(name.trim())}: ${escapeHtml(score)}, ${escapeHtml(actors.trim())}</li>`,
  );
  if (!parsed || !parsed.sections.some(({ items }) => items.length)) return null;
  return parsed;
}

function parseMermaidTimeline(source) {
  const parsed = parseMermaidTitledSections(
    source,
    'timeline',
    /^(.+?)\s*:\s*(.+)$/,
    ([, period, rest]) => rest.split(':').map((event) => event.trim()).filter(Boolean)
      .map((event) => `<li>${escapeHtml(period.trim())}: ${escapeHtml(event)}</li>`),
  );
  if (!parsed) return null;
  // Timeline entries expand to one item per event, so flatten the
  // per-section items into a single chronological list.
  const items = parsed.sections.flatMap(({ items: sectionItems }) => sectionItems);
  if (!items.length || mermaidOverCap(items.length, 0)) return null;
  return {
    title: parsed.title,
    sections: [{ heading: 'Events', items }],
  };
}

// pie: slices with value and the share computed from the source's own
// values (the same information the SVG encodes as slice size).
function parseMermaidPie(source) {
  const lines = mermaidSourceLines(source);
  if (!lines.length || !/^pie\b/.test(lines[0])) return null;
  let title = lines[0].replace(/^pie\b/, '').replace(/\bshowData\b/, '').trim();
  if (/^title\s+/i.test(title)) title = title.replace(/^title\s+/i, '').trim();
  const slices = [];
  for (const line of lines.slice(1)) {
    if (/^(accTitle|accDescr|showData)\b/.test(line)) continue;
    const slice = /^"([^"]+)"\s*:\s*([0-9]+(?:\.[0-9]+)?)$/.exec(line)
      || /^([^:"]+?)\s*:\s*([0-9]+(?:\.[0-9]+)?)$/.exec(line);
    if (!slice) continue;
    slices.push({ label: slice[1].trim(), value: slice[2] });
  }
  if (!slices.length || mermaidOverCap(slices.length, 0)) return null;
  const total = slices.reduce((sum, { value }) => sum + parseFloat(value), 0);
  const fmt = (n) => (Number.isInteger(n) ? String(n) : n.toFixed(1));
  const items = slices.map(({ label, value }) =>
    `<li>${escapeHtml(label)}: ${escapeHtml(value)} (${((parseFloat(value) / total) * 100).toFixed(1)}%)</li>`);
  return {
    title,
    sections: [{ heading: `Slices (total ${fmt(total)})`, items }],
  };
}

// gitGraph: an ordered history — order is the content, so the view is
// an <ol>. The current branch is tracked through the log.
function parseMermaidGitArgs(text) {
  const attrs = {};
  const re = /(\w+):\s*"([^"]*)"|(\w+):\s*([A-Za-z0-9_.-]+)/g;
  let match;
  while ((match = re.exec(text || '')) !== null) {
    attrs[match[1] || match[3]] = match[2] ?? match[4];
  }
  return attrs;
}

function mermaidGitAttrsText(attrs) {
  const parts = [];
  if (attrs.id) parts.push(`id ${attrs.id}`);
  if (attrs.tag) parts.push(`tag ${attrs.tag}`);
  if (attrs.type && attrs.type !== 'NORMAL') parts.push(`type ${attrs.type}`);
  return parts.length ? ` (${parts.map(escapeHtml).join(', ')})` : '';
}

function parseMermaidGit(source) {
  const lines = mermaidSourceLines(source);
  if (!lines.length || lines[0] !== 'gitGraph') return null;
  let branch = 'main';
  const ops = [];
  for (const line of lines.slice(1)) {
    if (/^(accTitle|accDescr)\b/.test(line)) continue;
    const commit = /^commit\b\s*(.*)$/.exec(line);
    if (commit) {
      ops.push(`<li>Commit on ${escapeHtml(branch)}${mermaidGitAttrsText(parseMermaidGitArgs(commit[1]))}</li>`);
      continue;
    }
    const branchLine = /^branch\s+(.+?)\s*$/.exec(line);
    if (branchLine) {
      branch = branchLine[1].trim();
      ops.push(`<li>Branch ${escapeHtml(branch)}</li>`);
      continue;
    }
    const checkout = /^checkout\s+(.+?)\s*$/.exec(line);
    if (checkout) {
      branch = checkout[1].trim();
      ops.push(`<li>Checkout ${escapeHtml(branch)}</li>`);
      continue;
    }
    const merge = /^merge\s+([^\s]+)\s*(.*)$/.exec(line);
    if (merge) {
      ops.push(`<li>Merge ${escapeHtml(merge[1])} into ${escapeHtml(branch)}${mermaidGitAttrsText(parseMermaidGitArgs(merge[2]))}</li>`);
      continue;
    }
    const cherryPick = /^cherry-pick\s+id:\s*"?([^"\s]+)"?\s*$/.exec(line);
    if (cherryPick) {
      ops.push(`<li>Cherry-pick ${escapeHtml(cherryPick[1])} onto ${escapeHtml(branch)}</li>`);
      continue;
    }
    // Anything else is skipped whole.
  }
  if (!ops.length || mermaidOverCap(ops.length, 0)) return null;
  return { title: '', sections: [{ heading: 'History', items: ops, ordered: true }] };
}

// mindmap: a nested list by indentation (stack-based depth, so any
// consistent indent width works). Shape wrappers reduce to the label;
// an id is split off only when a shape follows it — otherwise the whole
// line is the label. ::icon(...) tokens are decorative and stripped.
const MERMAID_MINDMAP_SHAPES = [
  /^\(\((.*)\)\)$/, // circle
  /^\)\)(.*)\(\($/, // cloud
  /^\{\{(.*)\}\}$/, // hexagon
  /^\[(.*)\]$/, // square
  /^\((.*)\)$/, // rounded
  /^\)(.*)\($/, // bang
];

function parseMindmapNode(text) {
  const cleaned = text.replace(/::icon\([^)]*\)/g, '').trim();
  if (!cleaned) return null;
  for (const re of MERMAID_MINDMAP_SHAPES) {
    const match = re.exec(cleaned);
    if (match) return match[1].trim() || null;
  }
  // An id is split off only when a shape follows it — `root((Topic))`
  // has no space between the id and the shape, while a bare label such
  // as `Idea one` keeps its first word.
  const withId = /^([A-Za-z0-9_]+)\s*(.+)$/.exec(cleaned);
  if (withId) {
    for (const re of MERMAID_MINDMAP_SHAPES) {
      const match = re.exec(withId[2]);
      if (match) return match[1].trim() || null;
    }
  }
  return cleaned;
}

function parseMermaidMindmap(source) {
  const lines = mermaidRawLines(source);
  if (!lines.length || lines[0].trim() !== 'mindmap') return null;
  const roots = [];
  const stack = []; // {indent, node}
  let count = 0;
  for (const raw of lines.slice(1)) {
    const indent = /^(\s*)/.exec(raw)[1].length;
    const label = parseMindmapNode(raw);
    if (!label) continue;
    const node = { label, children: [] };
    count += 1;
    while (stack.length && stack[stack.length - 1].indent >= indent) stack.pop();
    if (stack.length) stack[stack.length - 1].node.children.push(node);
    else roots.push(node);
    stack.push({ indent, node });
  }
  if (!roots.length || mermaidOverCap(count, 0)) return null;
  const render = (nodes) =>
    nodes.map(({ label, children }) =>
      `<li>${escapeHtml(label)}${children.length ? `<ul>${render(children)}</ul>` : ''}</li>`).join('');
  return { title: '', sections: [{ heading: 'Topics', items: [render(roots)] }] };
}

// quadrantChart: axes + quadrant labels + points with coordinates
// verbatim. Points are never assigned to quadrants — that
// classification is not stated in the source.
function parseMermaidQuadrant(source) {
  const lines = mermaidSourceLines(source);
  if (!lines.length || lines[0] !== 'quadrantChart') return null;
  let title = '';
  const axes = [];
  const quadrants = [];
  const points = [];
  for (const line of lines.slice(1)) {
    if (/^(accTitle|accDescr)\b/.test(line)) continue;
    const titleMatch = /^title\s+(.+)$/.exec(line);
    if (titleMatch) { title = titleMatch[1].trim(); continue; }
    const axis = /^([xy])-axis\s+(.+)$/.exec(line);
    if (axis) {
      axes.push(`<li>${axis[1].toUpperCase()} axis: ${escapeHtml(axis[2].trim())}</li>`);
      continue;
    }
    const quadrant = /^quadrant-([1-4])\s+(.+)$/.exec(line);
    if (quadrant) {
      quadrants.push(`<li>Quadrant ${quadrant[1]}: ${escapeHtml(quadrant[2].trim())}</li>`);
      continue;
    }
    const point = /^"([^"]+)"\s*:\s*\[([^\]]+)\]$/.exec(line)
      || /^([^:]+?)\s*:\s*\[([^\]]+)\]$/.exec(line);
    if (point) {
      points.push(`<li>${escapeHtml(point[1].trim())} (${escapeHtml(point[2].trim())})</li>`);
      continue;
    }
    // Anything else is skipped whole.
  }
  if (mermaidOverCap(points.length, 0)) return null;
  return {
    title,
    sections: [
      { heading: 'Axes', items: axes },
      { heading: 'Quadrants', items: quadrants },
      { heading: 'Points', items: points },
    ],
  };
}

// sankey-beta: flows as quote-aware comma triples.
function splitMermaidCsv(line) {
  const fields = [];
  let current = '';
  let inQuotes = false;
  for (const ch of line) {
    if (ch === '"') { inQuotes = !inQuotes; current += ch; }
    else if (ch === ',' && !inQuotes) { fields.push(current.trim()); current = ''; }
    else current += ch;
  }
  fields.push(current.trim());
  return fields.map(mermaidUnquote);
}

function parseMermaidSankey(source) {
  const lines = mermaidSourceLines(source);
  if (!lines.length || lines[0] !== 'sankey-beta') return null;
  const flows = [];
  for (const line of lines.slice(1)) {
    if (/^(accTitle|accDescr)\b/.test(line)) continue;
    const fields = splitMermaidCsv(line);
    if (fields.length !== 3 || !fields[0] || !fields[1]
      || !/^-?[0-9]+(?:\.[0-9]+)?$/.test(fields[2])) continue;
    flows.push(`<li>From ${escapeHtml(fields[0])} to ${escapeHtml(fields[1])}: ${escapeHtml(fields[2])}</li>`);
  }
  if (!flows.length || mermaidOverCap(0, flows.length)) return null;
  return { title: '', sections: [{ heading: 'Flows', items: flows }] };
}

// requirementDiagram: requirement blocks with their fields, element
// blocks, and - satisfies/traces/contains/verifies/refines -
// relationships. Fields are rendered in source order, verbatim.
const MERMAID_REQUIREMENT_TYPES = new Set([
  'requirement', 'functionalRequirement', 'performanceRequirement',
  'interfaceRequirement', 'physicalRequirement', 'designConstraint',
]);

function parseMermaidRequirement(source) {
  const lines = mermaidSourceLines(source);
  if (!lines.length || lines[0] !== 'requirementDiagram') return null;
  const requirements = [];
  const elements = [];
  const relationships = [];
  let current = null; // {kind, type, name, fields: []}
  const closeBlock = () => {
    if (!current) return;
    if (current.kind === 'requirement') requirements.push(current);
    else elements.push(current);
    current = null;
  };
  const addFields = (text) => {
    if (!current) return;
    for (const fragment of String(text).split(';')) {
      const field = /^([A-Za-z0-9_]+)\s*:\s*(.+)$/.exec(fragment.trim());
      if (field) current.fields.push([field[1], mermaidUnquote(field[2].trim())]);
    }
  };
  for (const line of lines.slice(1)) {
    if (/^(accTitle|accDescr)\b/.test(line)) continue;
    const reqOpen = /^(requirement|functionalRequirement|performanceRequirement|interfaceRequirement|physicalRequirement|designConstraint)\s+([A-Za-z0-9_]+)\s*\{$/.exec(line);
    if (reqOpen) {
      closeBlock();
      current = { kind: 'requirement', type: reqOpen[1], name: reqOpen[2], fields: [] };
      continue;
    }
    const elOpen = /^element\s+([A-Za-z0-9_]+)\s*\{$/.exec(line);
    if (elOpen) {
      closeBlock();
      current = { kind: 'element', type: 'element', name: elOpen[1], fields: [] };
      continue;
    }
    if (current) {
      if (line === '}') { closeBlock(); continue; }
      if (line.endsWith('}')) {
        addFields(line.slice(0, -1));
        closeBlock();
        continue;
      }
      addFields(line);
      continue;
    }
    const relation = /^([A-Za-z0-9_]+)\s*-\s*(satisfies|traces|contains|verifies|refines)\s*->\s*([A-Za-z0-9_]+)$/.exec(line);
    if (relation) {
      relationships.push(`<li>From ${escapeHtml(relation[1])} to ${escapeHtml(relation[3])}, ${relation[2]}</li>`);
      continue;
    }
    // Anything else is skipped whole.
  }
  closeBlock();
  if (mermaidOverCap(requirements.length + elements.length, relationships.length)) return null;
  const fieldText = ({ fields }) => fields.map(([key, value]) => `, ${escapeHtml(key)}: ${escapeHtml(value)}`).join('');
  return {
    title: '',
    sections: [
      {
        heading: 'Requirements',
        items: requirements.map(({ type, name, fields }) =>
          `<li>${escapeHtml(name)} (${escapeHtml(type)})${fieldText({ fields })}</li>`),
      },
      {
        heading: 'Elements',
        items: elements.map(({ name, fields }) =>
          `<li>${escapeHtml(name)}${fieldText({ fields })}</li>`),
      },
      { heading: 'Relationships', items: relationships },
    ],
  };
}

// C4 diagrams (C4Context/C4Container/C4Component/C4Dynamic/
// C4Deployment): elements + relationships, split on commas outside
// quotes. Container/Component take (alias, label, technology,
// description); Person/System take (alias, label, description).
// Boundaries are section markers; their inner elements still list.
// UpdateRelStyle/UpdateLayoutConfig are layout, not content.
const MERMAID_C4_ELEMENTS = new Set([
  'Person', 'Person_Ext', 'System', 'System_Ext', 'SystemDb', 'SystemQueue',
  'Container', 'ContainerDb', 'ContainerQueue', 'Container_Ext',
  'Component', 'ComponentDb', 'ComponentQueue', 'Component_Ext',
]);
const MERMAID_C4_RELATIONS = new Set([
  'Rel', 'Rel_U', 'Rel_D', 'Rel_L', 'Rel_R', 'BiRel', 'Rel_Back', 'Rel_Neighbor',
]);

function splitMermaidArgs(text) {
  const args = [];
  let current = '';
  let inQuotes = false;
  for (let i = 0; i < text.length; i += 1) {
    const ch = text[i];
    if (ch === '"' && text[i - 1] !== '\\') { inQuotes = !inQuotes; current += ch; }
    else if (ch === ',' && !inQuotes) { args.push(current.trim()); current = ''; }
    else current += ch;
  }
  args.push(current.trim());
  return args;
}

function parseMermaidC4(source) {
  const lines = mermaidSourceLines(source);
  if (!lines.length || !/^C4(Context|Container|Component|Dynamic|Deployment)\b/.test(lines[0])) return null;
  const elements = new Map(); // alias -> {kind, label, tech, descr}
  const items = [];
  const relationships = [];
  for (const line of lines.slice(1)) {
    if (/^(accTitle|accDescr|UpdateRelStyle|UpdateLayoutConfig)\b/.test(line) || line === '}') continue;
    const call = /^([A-Za-z_]+)\s*\((.*)\)\s*\{?$/.exec(line);
    if (!call) continue;
    const [, keyword, argText] = call;
    const args = splitMermaidArgs(argText).map(mermaidUnquote);
    if (MERMAID_C4_ELEMENTS.has(keyword)) {
      const [alias, label, third, fourth] = args;
      if (!alias || !label) continue;
      const isContainer = keyword.startsWith('Container') || keyword.startsWith('Component');
      elements.set(alias, {
        kind: keyword,
        label,
        tech: isContainer ? (third || '') : '',
        descr: isContainer ? (fourth || '') : (third || ''),
      });
      const element = elements.get(alias);
      items.push(`<li>${escapeHtml(element.kind)}: ${escapeHtml(element.label)} (${escapeHtml(alias)})`
        + `${element.tech ? `, ${escapeHtml(element.tech)}` : ''}`
        + `${element.descr ? `, ${escapeHtml(element.descr)}` : ''}</li>`);
      continue;
    }
    if (keyword === 'Boundary' || keyword.endsWith('_Boundary') || keyword === 'Deployment_Node') {
      const label = args[1] || args[0];
      if (!label) continue;
      items.push(`<li>${keyword === 'Deployment_Node' ? 'Deployment node' : 'Boundary'}: ${escapeHtml(label)}</li>`);
      continue;
    }
    if (MERMAID_C4_RELATIONS.has(keyword)) {
      const [from, to, label, tech, descr] = args;
      if (!from || !to) continue;
      const fromText = mermaidEndpointName(new Map(Array.from(elements, ([alias, el]) => [alias, el.label])), from);
      const toText = mermaidEndpointName(new Map(Array.from(elements, ([alias, el]) => [alias, el.label])), to);
      relationships.push(`<li>From ${fromText} to ${toText}`
        + `${label ? `, ${escapeHtml(label)}` : ''}`
        + `${tech ? ` (${escapeHtml(tech)})` : ''}`
        + `${descr ? `, ${escapeHtml(descr)}` : ''}`
        + `${keyword === 'BiRel' ? ', both directions' : ''}</li>`);
      continue;
    }
    // Any other call is skipped whole.
  }
  if (mermaidOverCap(elements.size, relationships.length)) return null;
  return {
    title: '',
    sections: [
      { heading: 'Elements', items },
      { heading: 'Relationships', items: relationships },
    ],
  };
}

// xychart-beta: title + x-axis categories + y-axis + one line per
// series, each restated on its own. Series values and categories are
// never paired by position — that join lives across separate lines,
// and a mis-pair would silently mislabel data.
function parseMermaidXychart(source) {
  const lines = mermaidSourceLines(source);
  if (!lines.length || lines[0] !== 'xychart-beta') return null;
  let title = '';
  const categories = [];
  const yAxis = [];
  const series = [];
  for (const line of lines.slice(1)) {
    if (/^(accTitle|accDescr)\b/.test(line)) continue;
    const titleMatch = /^title\s+(.+)$/.exec(line);
    if (titleMatch) { title = titleMatch[1].trim(); continue; }
    const xAxis = /^x-axis\s+(.+)$/.exec(line);
    if (xAxis) {
      const rest = xAxis[1].trim();
      if (rest.startsWith('[')) {
        const inner = rest.slice(1, rest.indexOf(']') === -1 ? undefined : rest.indexOf(']'));
        for (const category of splitMermaidCsv(inner)) {
          if (category) categories.push(`<li>${escapeHtml(category)}</li>`);
        }
      } else {
        const quoted = Array.from(rest.matchAll(/"([^"]*)"/g), ([, text]) => text);
        const parts = quoted.length ? quoted : rest.split(/\s+/);
        for (const category of parts) {
          if (category) categories.push(`<li>${escapeHtml(category)}</li>`);
        }
      }
      continue;
    }
    const yAxisMatch = /^y-axis\s+(.+)$/.exec(line);
    if (yAxisMatch) {
      yAxis.push(`<li>${escapeHtml(yAxisMatch[1].trim())}</li>`);
      continue;
    }
    const seriesMatch = /^(bar|line)\s+\[([^\]]*)\]$/.exec(line);
    if (seriesMatch) {
      const values = seriesMatch[2].split(',').map((value) => value.trim()).filter(Boolean);
      if (values.length) {
        series.push(`<li>${seriesMatch[1] === 'bar' ? 'Bar' : 'Line'}: ${values.map(escapeHtml).join(', ')}</li>`);
      }
      continue;
    }
    // Anything else is skipped whole.
  }
  const valueCount = categories.length + series.reduce((sum, item) => sum + (item.match(/,/g) || []).length + 1, 0);
  if (mermaidOverCap(valueCount, 0)) return null;
  return {
    title,
    sections: [
      { heading: 'X axis', items: categories },
      { heading: 'Y axis', items: yAxis },
      { heading: 'Series', items: series },
    ],
  };
}

// Structured text view for one Mermaid source, or '' when the source
// has no parseable text view. Same wording as the saved flow diagrams:
// full labels in the node list (decision nodes marked), the node id in
// a connection when its label is longer than 80 characters. Flowcharts
// go through parseMermaidFlowchart; the other types through the parsers
// above, dispatched on the first line. `info`, unknown types and the
// Mermaid 11.x types the pinned 10.6.1 build cannot render keep the
// "Diagram source" disclosure only — the fallback in enhanceDiagrams.
export function mermaidDiagramText(source) {
  const first = mermaidSourceLines(source)[0] || '';
  // SG-0086: the author's accessible description, surfaced verbatim in
  // the text view when one exists. It does not count toward the caps
  // (author metadata, not a parsed item or link), and sources with no
  // parsed view keep the fallback — their source disclosure already
  // shows the raw accDescr line.
  const description = mermaidAccDescr(source);
  if (/^(graph|flowchart)\b/.test(first)) {
    const parsed = parseMermaidFlowchart(source);
    if (!parsed) return '';
    const { nodes, edges } = parsed;
    const nodeName = (id, label) => escapeHtml(label === id ? id : `${label} (${id})`);
    const nodesList = Array.from(nodes, ([id, { label, shape }]) =>
      `<li>${nodeName(id, label)}${shape === 'diamond' ? ', decision' : ''}</li>`);
    const describeEndpoint = (id) => {
      const { label } = nodes.get(id);
      return nodeName(id, label.length <= 80 ? label : id);
    };
    const connections = edges.map(({ from, to, label }) =>
      `<li>From ${describeEndpoint(from)} to ${describeEndpoint(to)}${label ? `, ${escapeHtml(label)}` : ''}</li>`);
    return mermaidTextView('', [
      { heading: 'Nodes', items: nodesList },
      { heading: 'Connections', items: connections },
    ], description);
  }
  const keyword = first.split(/\s+/)[0];
  const parserFor = {
    sequenceDiagram: parseMermaidSequence,
    classDiagram: parseMermaidClass,
    stateDiagram: parseMermaidState,
    'stateDiagram-v2': parseMermaidState,
    erDiagram: parseMermaidEr,
    gantt: parseMermaidGantt,
    pie: parseMermaidPie,
    gitGraph: parseMermaidGit,
    journey: parseMermaidJourney,
    mindmap: parseMermaidMindmap,
    timeline: parseMermaidTimeline,
    quadrantChart: parseMermaidQuadrant,
    'sankey-beta': parseMermaidSankey,
    requirementDiagram: parseMermaidRequirement,
    C4Context: parseMermaidC4,
    C4Container: parseMermaidC4,
    C4Component: parseMermaidC4,
    C4Dynamic: parseMermaidC4,
    C4Deployment: parseMermaidC4,
    'xychart-beta': parseMermaidXychart,
  };
  const parser = parserFor[keyword];
  if (!parser) return '';
  const parsed = parser(source);
  if (!parsed) return '';
  return mermaidTextView(parsed.title || '', parsed.sections, description);
}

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
  window.mermaid.initialize({ startOnLoad: false, securityLevel: 'strict', flowchart: { htmlLabels: false, ...flowchartOverrides } });
  const { svg } = await window.mermaid.render(`sangam-diagram-${++diagramId}`, rendered);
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
    // Structured text view, derived from the same source as the preview so
    // the two cannot drift apart. Sources with no parsed view (info,
    // unknown types, over-cap or unparseable sources) keep the
    // "Diagram source" disclosure above — now a focusable named scroll
    // region — and no text view is rendered.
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
