/**
 * react_artifact.js — dependency-free React-subset execution (SG-0335/0336, D-DOC-5).
 *
 * A React artifact is one `App` functional component in a documented subset:
 * JSX elements, `{expressions}`, `useState`, `onClick`, `.map`, conditionals,
 * `className`/`style`. No imports, no fetch/effects, no DOM/window access, no
 * external CDN — the backend rejects those (422) and this module transpiles
 * the component to `h()` calls that run inside a sandboxed iframe
 * (`sandbox="allow-scripts"`, no `allow-same-origin`), the same trust level
 * as the existing HTML artifact preview. Full React (other hooks, effects,
 * libraries) is out of scope.
 */
import { ARTIFACT_FRAME_CSP, artifactGuardScript, guardArtifactFrame } from './artifact_kv_bridge.js';


const RUNTIME = `
let __state = [], __si = 0;
function useState(init) {
  const i = __si++;
  if (__state[i] === undefined) __state[i] = init;
  const set = (v) => { __state[i] = (typeof v === 'function') ? v(__state[i]) : v; __render(); };
  return [__state[i], set];
}
function h(tag, props, ...children) {
  if (typeof tag === 'function') return tag(props || {});
  const el = document.createElement(tag);
  if (props) for (const [k, v] of Object.entries(props)) {
    if (v == null || v === false) continue;
    if (k === 'className' || k === 'class') el.setAttribute('class', v);
    else if (k === 'style' && typeof v === 'object') Object.assign(el.style, v);
    else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2).toLowerCase(), v);
    else if (k === 'key') { /* list key: no DOM effect */ }
    else el.setAttribute(k, v);
  }
  const push = (c) => {
    if (c == null || c === false) return;
    if (Array.isArray(c)) c.forEach(push);
    else if (c instanceof Node) el.appendChild(c);
    else el.appendChild(document.createTextNode(String(c)));
  };
  children.forEach(push);
  return el;
}
let __root = document.getElementById('root');
function __render() {
  __si = 0;
  const out = App();
  __root.replaceChildren();
  if (out instanceof Node) __root.appendChild(out);
  else if (out != null) __root.appendChild(document.createTextNode(String(out)));
}
__render();
`;

function findMatching(code, openIndex, openChar, closeChar) {
  let depth = 0;
  let inString = null;
  for (let i = openIndex; i < code.length; i += 1) {
    const ch = code[i];
    if (inString) {
      if (ch === '\\') { i += 1; continue; }
      if (ch === inString) inString = null;
      continue;
    }
    if (ch === '"' || ch === "'" || ch === '`') { inString = ch; continue; }
    if (ch === openChar) depth += 1;
    else if (ch === closeChar) {
      depth -= 1;
      if (depth === 0) return i;
    }
  }
  return -1;
}

function parseBraced(code, start) {
  // code[start] is '{'; returns {inner, end} with end just past the matching '}'.
  const end = findMatching(code, start, '{', '}');
  if (end === -1) throw new Error('Unbalanced braces in React source.');
  return { inner: code.slice(start + 1, end), end: end + 1 };
}

/** Parse one JSX element starting at code[i] === '<'. Returns {code, end}. */
function parseElement(code, i) {
  const tagMatch = /^<([A-Za-z][A-Za-z0-9]*)/.exec(code.slice(i));
  if (!tagMatch) throw new Error('Expected a JSX element.');
  const tag = tagMatch[1];
  if (tag[0] >= 'A' && tag[0] <= 'Z') {
    throw new Error('Only the App component is supported; nested components are out of scope.');
  }
  let j = i + tagMatch[0].length;
  const props = [];
  while (j < code.length) {
    while (/\s/.test(code[j])) j += 1;
    if (code.startsWith('/>', j)) {
      return { code: `h(${JSON.stringify(tag)}, ${propsCode(props)})`, end: j + 2 };
    }
    if (code[j] === '>') {
      j += 1;
      break;
    }
    const nameMatch = /^[A-Za-z][A-Za-z0-9_-]*/.exec(code.slice(j));
    if (!nameMatch) throw new Error(`Bad JSX attribute near ${JSON.stringify(code.slice(j, j + 12))}.`);
    const name = nameMatch[0];
    j += name.length;
    while (/\s/.test(code[j])) j += 1;
    if (code[j] !== '=') { props.push([name, 'true']); continue; }
    j += 1;
    while (/\s/.test(code[j])) j += 1;
    if (code[j] === '"' || code[j] === "'") {
      const end = code.indexOf(code[j], j + 1);
      if (end === -1) throw new Error('Unterminated JSX attribute string.');
      props.push([name, JSON.stringify(code.slice(j + 1, end))]);
      j = end + 1;
    } else if (code[j] === '{') {
      const { inner, end } = parseBraced(code, j);
      props.push([name, transpileExpression(inner)]);
      j = end;
    } else {
      throw new Error(`Bad JSX attribute value near ${JSON.stringify(code.slice(j, j + 12))}.`);
    }
  }
  const children = [];
  while (j < code.length) {
    if (code.startsWith(`</${tag}>`, j)) {
      return { code: `h(${JSON.stringify(tag)}, ${propsCode(props)}${children.length ? `, ${children.join(', ')}` : ''})`, end: j + tag.length + 3 };
    }
    if (code[j] === '{') {
      const { inner, end } = parseBraced(code, j);
      children.push(transpileExpression(inner));
      j = end;
      continue;
    }
    if (code[j] === '<') {
      const child = parseElement(code, j);
      children.push(child.code);
      j = child.end;
      continue;
    }
    const nextLt = code.indexOf('<', j);
    const nextBrace = code.indexOf('{', j);
    const next = nextLt === -1 ? nextBrace : (nextBrace === -1 ? nextLt : Math.min(nextLt, nextBrace));
    const close = code.indexOf(`</${tag}>`, j);
    const stop = next === -1 ? code.length : next;
    const text = code.slice(j, stop).replace(/\s+/g, ' ');
    // Keep boundary spaces (e.g. "Count: " before {count}); skip
    // whitespace-only runs left by indentation.
    if (text.trim()) children.push(JSON.stringify(text));
    if (close !== -1 && (next === -1 || close < next)) {
      // Text ran into the closing tag without another '<' or '{'.
      j = close;
      continue;
    }
    j = stop;
    if (j >= code.length) break;
  }
  throw new Error(`Unclosed JSX element <${tag}>.`);
}

function propsCode(props) {
  if (!props.length) return 'null';
  return `{${props.map(([k, v]) => `${JSON.stringify(k)}: ${v}`).join(', ')}}`;
}

/** Transpile a JS expression, converting any JSX inside it to h() calls. */
function transpileExpression(expr) {
  let out = '';
  let i = 0;
  while (i < expr.length) {
    if (expr[i] === '<' && /[A-Za-z]/.test(expr[i + 1] || '')) {
      try {
        const el = parseElement(expr, i);
        out += el.code;
        i = el.end;
        continue;
      } catch {
        // Not JSX (e.g. a comparison like a<b) — copy the '<' literally.
      }
    }
    out += expr[i];
    i += 1;
  }
  return out;
}

function extractAppBody(source) {
  const fn = /(?:export\s+default\s+)?function\s+App\s*\([^)]*\)\s*\{/.exec(source)
    || /const\s+App\s*=\s*(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>\s*\{/.exec(source);
  if (!fn) throw new Error('A React artifact must define an `App` functional component.');
  const open = source.indexOf('{', fn.index);
  const close = findMatching(source, open, '{', '}');
  if (close === -1) throw new Error('Unbalanced braces in the App component.');
  return source.slice(open + 1, close);
}

function transpileAppBody(body) {
  const ret = /\breturn\b/.exec(body);
  if (!ret) throw new Error('The App component must return JSX.');
  let i = ret.index + ret[0].length;
  while (/\s/.test(body[i])) i += 1;
  let expr = '';
  if (body[i] === '(') {
    const close = findMatching(body, i, '(', ')');
    if (close === -1) throw new Error('Unbalanced parentheses in the App return.');
    expr = body.slice(i + 1, close);
    const rest = body.slice(close + 1);
    // Parenthesised return: ASI would end a bare `return` at the newline.
    return `${body.slice(0, ret.index)}return (${transpileExpression(expr)});${rest}`;
  }
  // Bare return up to the terminating semicolon at depth 0.
  let depth = 0;
  let inString = null;
  let j = i;
  for (; j < body.length; j += 1) {
    const ch = body[j];
    if (inString) {
      if (ch === '\\') { j += 1; continue; }
      if (ch === inString) inString = null;
      continue;
    }
    if (ch === '"' || ch === "'" || ch === '`') { inString = ch; continue; }
    if (ch === '(' || ch === '{' || ch === '[') depth += 1;
    else if (ch === ')' || ch === '}' || ch === ']') depth -= 1;
    else if (ch === ';' && depth === 0) {
      // Only the return's own semicolon: it is followed by nothing but
      // whitespace/closing braces (a ';' inside JSX text is not).
      const rest = body.slice(j + 1).trim();
      if (!rest || rest.startsWith('}')) break;
    }
  }
  expr = body.slice(i, j);
  return `${body.slice(0, ret.index)}return (${transpileExpression(expr)});${body.slice(j + 1)}`;
}

/**
 * Transpile a React artifact source into a plain `function App(){...}` body
 * of `h()` calls. Throws on unsupported constructs.
 */
export function transpileReact(source) {
  if (typeof source !== 'string' || !source.trim()) {
    throw new Error('A React artifact needs component source.');
  }
  if (/\bimport\b|\brequire\s*\(|\bfetch\s*\(|XMLHttpRequest|\bdocument\s*\.|\bwindow\s*\.|\blocalStorage\b|\bsessionStorage\b|\beval\s*\(|\bFunction\s*\(|<script\b/.test(source)) {
    throw new Error('React artifacts run in a sandboxed subset: no imports, fetch, or DOM/window access.');
  }
  if (/\buseEffect\b|\buseRef\b|\buseMemo\b|\buseCallback\b|\buseContext\b/.test(source)) {
    throw new Error('Only useState is supported in React artifacts; other hooks are out of scope.');
  }
  const body = extractAppBody(source);
  const transpiled = transpileAppBody(body);
  return {
    code: `function App() {${transpiled}}`,
    usesState: source.includes('useState'),
    hasClick: source.includes('onClick'),
  };
}

/** Build the sandboxed iframe document that executes a React artifact. */
export function reactArtifactDocument(source) {
  const { code } = transpileReact(source);
  const script = `${code}\n${RUNTIME}`.replace(/<\/script/gi, '<\\/script');
  return `<!DOCTYPE html><html><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="${ARTIFACT_FRAME_CSP}">${artifactGuardScript()}<style>body{font-family:system-ui,sans-serif;margin:0;padding:12px}</style></head><body><div id="root"></div><script>${script}</script></body></html>`;
}

/**
 * Render a React artifact into `container` inside a sandboxed iframe.
 * Returns the iframe, or null (with an error message in the container)
 * when the source cannot be transpiled.
 */
export function renderReactArtifact(container, source) {
  container.replaceChildren();
  let doc;
  try {
    doc = reactArtifactDocument(source);
  } catch (err) {
    const p = document.createElement('p');
    p.className = 'settings-hint';
    p.textContent = `React preview error: ${err?.message || String(err)}`;
    container.append(p);
    return null;
  }
  const frame = document.createElement('iframe');
  frame.className = 'create-react-frame';
  frame.setAttribute('sandbox', 'allow-scripts');
  frame.setAttribute('title', 'React artifact preview');
  frame.srcdoc = doc;
  container.append(frame);
  guardArtifactFrame(frame);
  return frame;
}
