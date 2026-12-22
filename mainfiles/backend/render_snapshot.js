// render_snapshot.js — snapshot collector for the P3-53 render checker
// (Phase 3 batch P3-55, #29 taste-skill).
//
// Ported verbatim from tests/e2e/probe_p3_53_render_check.py (SNAPSHOT_JS),
// which proved it in the real browser: given a page whose content is a
// generated HTML document, evaluate this function and get one snapshot
// dict per width (see backend/render_check.py for the shape). Loaded at
// runtime by backend/render_browser.py; kept as a .js file (not an
// inline Python string) so the collector stays readable and editable
// as JavaScript. No upstream code is copied — the collector is
// Sangam's own, written for the P3-53 rule set.
//

() => {
  const vw = window.innerWidth;
  const describe = (el) => {
    const cls = String(el.className && el.className.baseVal !== undefined ? el.className.baseVal : (el.className || '')).slice(0, 60);
    return `${el.tagName}${el.id ? '#' + el.id : ''}${cls ? '.' + cls : ''} "${(el.textContent || '').trim().slice(0, 40)}"`;
  };
  const isHidden = (el) => { const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden') return true;
    const r = el.getBoundingClientRect(); return r.width === 0 && r.height === 0; };
  const lum = (r, g, b) => {
    const f = (c) => { c /= 255; return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4); };
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
  };
  const parse = (s) => { const m = s && s.match(/rgba?\(([^)]+)\)/); if (!m) return null;
    const p = m[1].split(',').map(Number); return {r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1}; };
  const effBg = (el) => { let n = el;
    while (n && n !== document.documentElement) { const cs = getComputedStyle(n);
      if (cs.backgroundImage && cs.backgroundImage !== 'none') return 'image';
      const c = parse(cs.backgroundColor); if (c && c.a > 0) return c; n = n.parentElement; }
    // A standalone generated page usually sets no body background: the
    // canvas behind a transparent body is the browser default (white),
    // not black — treating transparent as black measured 1.00:1 on the
    // HTML starter (black text on default white) and failed it.
    const bodyBg = parse(getComputedStyle(document.body).backgroundColor);
    return (bodyBg && bodyBg.a > 0) ? bodyBg : {r: 255, g: 255, b: 255, a: 1}; };
  const out = {width: vw, text: (document.body.innerText || ''),
    visuals: [], shaders: [], text_samples: [], content_column: null,
    stats: [], page_errors: [], headings: [], forms: []};
  // P16-REF reflex-tier tells: eyebrow labels, one accent word, fake forms.
  for (const h of document.querySelectorAll('h1,h2,h3')) {
    if (isHidden(h)) continue;
    const prev = h.previousElementSibling;
    let eyebrow = false;
    if (prev && !isHidden(prev)) {
      const cs = getComputedStyle(prev);
      const t = (prev.innerText || '').trim();
      eyebrow = t.length > 0 && t.length <= 40 && t === t.toUpperCase()
        && /[A-Z]/.test(t) && parseFloat(cs.letterSpacing) >= 1;
    }
    const base = getComputedStyle(h).color;
    let accent = 0;
    for (const s of h.querySelectorAll('span,em,strong')) {
      if (getComputedStyle(s).color !== base
          && (s.innerText || '').trim().split(/\s+/).length === 1) accent += 1;
    }
    out.headings.push({el: describe(h), eyebrow_before: eyebrow, accent_words: accent});
  }
  for (const f of document.querySelectorAll('form')) {
    if (isHidden(f)) continue;
    out.forms.push({el: describe(f),
      has_action: Boolean(f.getAttribute('action')),
      has_handler: Boolean(f.onsubmit)});
  }
  for (const img of document.querySelectorAll('img')) {
    if (isHidden(img)) continue;
    const r = img.getBoundingClientRect();
    out.visuals.push({el: describe(img), rendered_w: Math.round(r.width),
      rendered_h: Math.round(r.height), natural_w: img.naturalWidth,
      natural_h: img.naturalHeight,
      has_fallback: Boolean(img.dataset.fallback) || Boolean(img.closest('[data-fallback]')),
      blank: false});
  }
  for (const cv of document.querySelectorAll('canvas')) {
    if (isHidden(cv)) continue;
    const r = cv.getBoundingClientRect();
    let blank = false;
    try { const ctx = cv.getContext('2d');
      if (ctx && cv.width > 0 && cv.height > 0) {
        const d = ctx.getImageData(0, 0, Math.min(cv.width, 8), Math.min(cv.height, 8)).data;
        const seen = new Set();
        for (let i = 0; i < d.length; i += 4) seen.add(d[i] + ',' + d[i + 1] + ',' + d[i + 2] + ',' + d[i + 3]);
        blank = seen.size <= 1;
      }
    } catch (e) { /* unreadable canvas is not blank evidence */ }
    out.visuals.push({el: describe(cv), rendered_w: Math.round(r.width),
      rendered_h: Math.round(r.height), natural_w: cv.width, natural_h: cv.height,
      has_fallback: false, blank});
  }
  for (const el of document.querySelectorAll('[data-visual]')) {
    if (isHidden(el)) continue;
    const r = el.getBoundingClientRect();
    const hasContent = (el.innerText || '').trim() !== '' || el.querySelector('img,canvas,svg');
    out.visuals.push({el: describe(el), rendered_w: Math.round(r.width),
      rendered_h: Math.round(r.height), natural_w: Math.round(r.width),
      natural_h: Math.round(r.height), has_fallback: false, blank: !hasContent});
  }
  const shaderErrors = (window.__shaderErrors || []).slice();
  for (const cv of document.querySelectorAll('canvas')) {
    let kind = 'canvas2d'; const errors = [];
    try { const gl = cv.getContext('webgl2') || cv.getContext('webgl');
      if (gl) { kind = 'webgl'; const err = gl.getError();
        if (err !== 0) errors.push('WebGL error 0x' + err.toString(16)); }
    } catch (e) { errors.push(String(e)); }
    if (kind === 'webgl' || errors.length || shaderErrors.length) {
      out.shaders.push({el: describe(cv), kind, errors: errors.concat(shaderErrors),
        context_failed: false, blank: false});
    }
  }
  if (window.__webglFailed) {
    out.shaders.push({el: 'CANVAS', kind: 'webgl', errors: [],
      context_failed: true, blank: false});
  }
  let n = 0;
  for (const el of document.querySelectorAll('body *')) {
    if (n >= 300) break;
    if (isHidden(el)) continue;
    let hasText = false;
    for (const ch of el.childNodes) { if (ch.nodeType === 3 && ch.textContent.trim()) { hasText = true; break; } }
    if (!hasText) continue;
    const cs = getComputedStyle(el);
    const fg = parse(cs.color); const bg = effBg(el);
    if (!fg || !bg || bg === 'image') continue;
    const L1 = lum(fg.r, fg.g, fg.b) + 0.05, L2 = lum(bg.r, bg.g, bg.b) + 0.05;
    const ratio = Math.max(L1, L2) / Math.min(L1, L2);
    const size = parseFloat(cs.fontSize);
    const large = size >= 24 || (size >= 18.66 && parseInt(cs.fontWeight) >= 700);
    n += 1;
    out.text_samples.push({el: describe(el), ratio: Math.round(ratio * 100) / 100,
      need: large ? 3.0 : 4.5});
  }
  let col = document.querySelector('main') || document.querySelector('[data-content-column]');
  if (!col) { let best = null, bestLen = 0;
    for (const ch of document.body.children) { const len = (ch.innerText || '').length;
      if (len > bestLen) { bestLen = len; best = ch; } }
    col = best; }
  if (col) { const r = col.getBoundingClientRect();
    out.content_column = {left: Math.round(r.left), right: Math.round(r.right), viewport: vw}; }
  for (const el of document.querySelectorAll('[data-stat]')) {
    out.stats.push({el: describe(el), value: (el.textContent || '').trim()});
  }
  return out;
}
