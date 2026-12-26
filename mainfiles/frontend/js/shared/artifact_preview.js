import { escapeHtml } from './utils.js';
import { DIAGRAM_TWEAKS_MANIFEST, normalizeTweakValues, tweakSurfaceAttributes } from './tweaks.js';

// Identical validators, defined in the light artifact_ids.js so
// first-load callers need not import this module (P38 seam).
export { validArtifactId, validArtifactRevisionId } from './artifact_ids.js';

let diagramPreviewCount = 0;

export function saveRenderedDiagram(svg, name) {
  const svgDocument = svg.cloneNode(true);
  const elements = '.cd-node, .cd-label, .cd-edge, .cd-arrow-head, .cd-edge-label';
  const rendered = svg.querySelectorAll(elements);
  for (const [index, element] of svgDocument.querySelectorAll(elements).entries()) {
    const style = getComputedStyle(rendered[index]);
    for (const property of ['fill', 'stroke', 'stroke-width', 'font-family', 'font-size', 'font-weight']) {
      element.style.setProperty(property, style.getPropertyValue(property));
    }
  }
  const [, , width, height] = svg.getAttribute('viewBox').split(' ');
  svgDocument.setAttribute('width', width);
  svgDocument.setAttribute('height', height);
  const background = svg.ownerDocument.createElementNS(svg.namespaceURI, 'rect');
  background.setAttribute('width', width);
  background.setAttribute('height', height);
  background.setAttribute('fill', getComputedStyle(svg).getPropertyValue('--bg-surface').trim() || '#fff');
  svgDocument.querySelector('defs').after(background);
  const content = new XMLSerializer().serializeToString(svgDocument);
  const url = URL.createObjectURL(new Blob([content], { type: 'image/svg+xml' }));
  const link = document.createElement('a');
  link.href = url;
  link.download = `${name.replace(/[^\p{L}\p{N}_-]+/gu, '-').slice(0, 80) || 'diagram'}.svg`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function renderCodePreview(container, content, language) {
  const code = document.createElement('code');
  const pre = document.createElement('pre');
  const syntax = typeof language === 'string' && /^[a-z0-9_+.-]+$/i.test(language) ? language : 'plaintext';
  pre.className = `language-${syntax} create-code-pre`;
  pre.tabIndex = 0;
  pre.setAttribute('role', 'region');
  pre.setAttribute('aria-label', 'Scrollable code preview');
  code.className = `language-${syntax}`;
  code.textContent = content;
  pre.append(code);
  container.replaceChildren(pre);
  // P11-PERF: highlight.js is lazy now; load it on first code preview
  // and upgrade in place. Plain source stays if the load fails.
  if (window.hljs) {
    try { window.hljs.highlightElement(code); } catch { /* Keep plain source. */ }
  } else {
    import('./markdown.js')
      .then((m) => m.ensureHighlight())
      .then(() => { if (code.isConnected) window.hljs?.highlightElement(code); })
      .catch(() => { /* Keep plain source. */ });
  }
}

function renderDiagramText(nodes, edges) {
  const nodeName = (id, label) => escapeHtml(label === id ? id : `${label} (${id})`);
  const nodesList = Array.from(nodes, ([id, { label, shape }]) =>
    `<li>${nodeName(id, label)}${shape === 'diamond' ? ', decision' : ''}</li>`
  ).join('');
  // Keep full labels in the node list and bound repeated labels for high-degree nodes.
  const describeEndpoint = (id) => {
    const { label } = nodes.get(id);
    return nodeName(id, label.length <= 80 ? label : id);
  };
  const connections = edges.map(({ from, to, label }) =>
    `<li>From ${describeEndpoint(from)} to ${describeEndpoint(to)}${label ? `, ${escapeHtml(label)}` : ''}</li>`
  ).join('');
  return `<details class="create-diagram-text"><summary>Read diagram</summary>
    <p>Nodes</p><ul>${nodesList}</ul>
    ${connections ? `<p>Connections</p><ul>${connections}</ul>` : ''}</details>`;
}

/**
 * Minimal diagram renderer. Supports a small flowchart subset, one per line:
 *   A[Label]      box        A{Label}      diamond        A(Label)      rounded
 *   A --> B       arrow      A -> B        arrow          A -- text --> B   labeled arrow
 * Anything else renders as plain text lines.
 *
 * P3-46: `tweaks` (diagram manifest values) adjust the render without
 * touching the source: `nodeSpacing` scales the layer/row gaps,
 * `edgeCurvature` scales the bezier pull (1 = the historical curve,
 * 0 = straight edges), `labelSize` / `themeAccent` ride on the wrapper
 * as a CSS custom property / data attribute (style.css maps them).
 * At manifest defaults the output is identical to the pre-tweaks render.
 */
export function renderDiagram(src, { showSyntax = true, tweaks = null } = {}) {
  const oversized = '<p class="settings-hint">This diagram exceeds the preview limit. The saved source is still available.</p>';
  if ((src || '').length > 80_000) return oversized;
  const lines = (src || '').split('\n').map((l) => l.trim()).filter(Boolean);
  const nodes = new Map(); // id -> {label, shape}
  const edges = [];        // {from, to, label}
  let ignored = 0;         // Lane D: lines not drawn must be named

  const nodeRe = /^([A-Za-z0-9_]+)\s*(?:\[([^\]]*)\]|\{([^}]*)\}|\(([^)]*)\))$/;
  const edgeRe = /^([A-Za-z0-9_]+)\s*-{1,2}\s*(?:([^-]+?)\s*-{1,2}\s*)?>\s*([A-Za-z0-9_]+)\s*$/;

  for (const line of lines) {
    let m = line.match(nodeRe);
    if (m) {
      const shape = m[2] !== undefined ? 'box' : (m[3] !== undefined ? 'diamond' : 'round');
      const label = (m[2] ?? m[3] ?? m[4] ?? '').trim() || m[1];
      nodes.set(m[1], { label, shape });
      continue;
    }
    m = line.match(edgeRe);
    if (m) {
      if (!nodes.has(m[1])) nodes.set(m[1], { label: m[1], shape: 'box' });
      if (!nodes.has(m[3])) nodes.set(m[3], { label: m[3], shape: 'box' });
      edges.push({ from: m[1], to: m[3], label: (m[2] || '').trim() });
      continue;
    }
    ignored += 1;
  }

  if (nodes.size > 500 || edges.length > 800) return oversized;
  if (!nodes.size) {
    return `<div class="create-diagram-fallback">${escapeHtml(src || 'Empty diagram — try:\nA[Start]\nB[End]\nA --> B')}</div>`;
  }

  // Layered layout: depth = longest path from a root
  const depth = new Map();
  const visiting = new Set();
  const parents = new Map();
  for (const { from, to } of edges) {
    if (!parents.has(to)) parents.set(to, []);
    parents.get(to).push(from);
  }
  function calcDepth(id) {
    if (depth.has(id)) return depth.get(id);
    if (visiting.has(id)) return 0;
    visiting.add(id);
    let d = 0;
    for (const parent of parents.get(id) || []) d = Math.max(d, calcDepth(parent) + 1);
    visiting.delete(id);
    depth.set(id, d);
    return d;
  }
  for (const id of nodes.keys()) calcDepth(id);

  const layers = new Map();
  for (const [id, d] of depth) {
    if (!layers.has(d)) layers.set(d, []);
    layers.get(d).push(id);
  }

  // P3-46: layout tweaks, normalised + clamped by the manifest. At
  // defaults (spacing 1, curvature 1) these are the historical values.
  const tweakValues = normalizeTweakValues(DIAGRAM_TWEAKS_MANIFEST, tweaks || {});
  const spacing = tweakValues.nodeSpacing;
  const curvature = tweakValues.edgeCurvature;
  const tweakAttrs = tweakSurfaceAttributes(DIAGRAM_TWEAKS_MANIFEST, tweakValues);
  const wrapperAttrs = tweakAttrs.applied
    ? ` data-tweaks-applied=""${tweakAttrs.style ? ` style="${escapeHtml(tweakAttrs.style)}"` : ''}${
      Object.entries(tweakAttrs.attrs).map(([k, v]) => ` ${k}="${escapeHtml(v)}"`).join('')}`
    : '';

  const W = 170, H = 76, GX = 200 * spacing, GY = 110 * spacing;
  const maxLayer = Math.max(...layers.keys());
  const maxRows = Math.max(...[...layers.values()].map((l) => l.length));
  const svgW = (maxLayer + 1) * GX + 40;
  const svgH = maxRows * GY + 40;
  const pos = new Map();
  for (const [d, ids] of layers) {
    ids.forEach((id, i) => pos.set(id, { x: 20 + d * GX, y: 20 + i * GY }));
  }

  const arrowId = `diagram-arrow-${++diagramPreviewCount}`;
  let svg = `<svg class="create-diagram-svg" width="${svgW}" height="${svgH}" viewBox="0 0 ${svgW} ${svgH}" role="img" aria-label="Diagram preview">
    <defs><marker id="${arrowId}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M 0 1 L 9 5 L 0 9 z" class="cd-arrow-head"/></marker></defs>`;

  for (const e of edges) {
    const a = pos.get(e.from), b = pos.get(e.to);
    if (!a || !b) continue;
    const x1 = a.x + W, y1 = a.y + H / 2, x2 = b.x, y2 = b.y + H / 2;
    const mx = (x1 + x2) / 2;
    // P3-46: the bezier control points sit at the horizontal midpoint
    // when curvature is 1 (the historical curve); 0 pulls them onto the
    // endpoints, so the edge draws straight.
    const cx1 = x1 + (mx - x1) * curvature;
    const cx2 = x2 - (x2 - mx) * curvature;
    svg += `<path d="M ${x1} ${y1} C ${cx1} ${y1}, ${cx2} ${y2}, ${x2 - 2} ${y2}" class="cd-edge" marker-end="url(#${arrowId})"/>`;
    if (e.label) svg += `<text x="${mx}" y="${(y1 + y2) / 2 - 6}" class="cd-edge-label" text-anchor="middle">${escapeHtml(e.label)}</text>`;
  }
  for (const [id, n] of nodes) {
    const p = pos.get(id);
    // Truncate long labels so they fit the fixed-size boxes
    const short = n.label.length > 22 ? n.label.slice(0, 21) + '…' : n.label;
    const label = escapeHtml(short);
    const full = escapeHtml(n.label);
    if (n.shape === 'diamond') {
      const cx = p.x + W / 2, cy = p.y + H / 2;
      svg += `<polygon points="${cx},${p.y} ${p.x + W},${cy} ${cx},${p.y + H} ${p.x},${cy}" class="cd-node"><title>${full}</title></polygon>`;
      svg += `<text x="${cx}" y="${cy + 4}" class="cd-label" text-anchor="middle">${label}</text>`;
    } else {
      const rx = n.shape === 'round' ? 18 : 8;
      svg += `<rect x="${p.x}" y="${p.y}" width="${W}" height="${H}" rx="${rx}" class="cd-node"><title>${full}</title></rect>`;
      svg += `<text x="${p.x + W / 2}" y="${p.y + H / 2 + 4}" class="cd-label" text-anchor="middle">${label}</text>`;
    }
  }
  svg += '</svg>';
  return `<div class="create-diagram-scroll" tabindex="0" role="region" aria-label="Scrollable diagram preview"${wrapperAttrs}>${svg}</div>
    ${ignored ? `<p class="settings-hint" role="status">${ignored} line${ignored === 1 ? '' : 's'} could not be read and ${ignored === 1 ? 'was' : 'were'} not drawn. Check the syntax below.</p>` : ''}
    ${renderDiagramText(nodes, edges)}
    ${showSyntax ? `<p class="settings-hint create-diagram-hint">Syntax: <code>A[Box]</code> <code>A{Choice}</code> <code>A(Round)</code> · <code>A --> B</code> · <code>A -- yes --> B</code></p>` : ''}`;
}
