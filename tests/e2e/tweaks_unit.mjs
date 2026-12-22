/**
 * Node unit test for the P3-46 tweaks module + diagram renderer.
 *
 * Pure-logic coverage (no DOM, no server): manifest validation,
 * clamping/normalisation, Mermaid flowchart mapping, renderDiagram
 * layout tweaks, and the element applier against a stub element.
 * The panel itself (needs document) and persistence (needs the
 * settings store) are covered by the browser probe
 * tests/e2e/probe_p3_46_tweaks_panel.py.
 *
 * Run: node --test tests/e2e/tweaks_unit.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

import {
  ARTIFACT_TWEAKS_MANIFEST,
  DIAGRAM_TWEAKS_MANIFEST,
  applyTweaksToElement,
  mermaidFlowchartOverrides,
  normalizeTweakValues,
  tweakDefaults,
  tweakSurfaceAttributes,
  validateTweakManifest,
} from '../../mainfiles/frontend/js/shared/tweaks.js';
import { renderDiagram } from '../../mainfiles/frontend/js/shared/artifact_preview.js';

const CHAIN = 'A[Start]\nB[End]\nA --> B';

function scrubArrowIds(html) {
  return html.replace(/diagram-arrow-\d+/g, 'diagram-arrow-N');
}

test('manifests validate clean', () => {
  assert.deepEqual(validateTweakManifest(DIAGRAM_TWEAKS_MANIFEST), []);
  assert.deepEqual(validateTweakManifest(ARTIFACT_TWEAKS_MANIFEST), []);
});

test('manifest validation rejects bad manifests', () => {
  const badApplies = JSON.parse(JSON.stringify(DIAGRAM_TWEAKS_MANIFEST));
  badApplies.tweaks[0].applies_to = 'css:--nope';
  assert.ok(validateTweakManifest(badApplies).length > 0);

  const badDefault = JSON.parse(JSON.stringify(DIAGRAM_TWEAKS_MANIFEST));
  badDefault.tweaks[0].default = 99;
  assert.ok(validateTweakManifest(badDefault).length > 0);

  const dup = JSON.parse(JSON.stringify(ARTIFACT_TWEAKS_MANIFEST));
  dup.tweaks.push({ ...dup.tweaks[0] });
  assert.ok(validateTweakManifest(dup).length > 0);

  const badSelect = JSON.parse(JSON.stringify(DIAGRAM_TWEAKS_MANIFEST));
  badSelect.tweaks[3].default = 'pink';
  assert.ok(validateTweakManifest(badSelect).length > 0);
});

test('defaults reproduce the untouched render', () => {
  assert.deepEqual(tweakDefaults(DIAGRAM_TWEAKS_MANIFEST), {
    nodeSpacing: 1, edgeCurvature: 1, labelSize: 1, themeAccent: 'default',
  });
  assert.deepEqual(tweakDefaults(ARTIFACT_TWEAKS_MANIFEST), {
    fontScale: 1, lineWidth: 1200, contrast: 1,
  });
  const plain = scrubArrowIds(renderDiagram(CHAIN));
  const withDefaults = scrubArrowIds(renderDiagram(CHAIN, {
    tweaks: tweakDefaults(DIAGRAM_TWEAKS_MANIFEST),
  }));
  assert.equal(withDefaults, plain);
  assert.ok(!plain.includes('data-tweaks-applied'));
});

test('normalize clamps out-of-range values and drops unknown ids', () => {
  const out = normalizeTweakValues(DIAGRAM_TWEAKS_MANIFEST, {
    nodeSpacing: 99, edgeCurvature: -3, labelSize: 'big',
    themeAccent: 'pink', nope: 1,
  });
  assert.deepEqual(out, {
    nodeSpacing: 2, edgeCurvature: 0, labelSize: 1, themeAccent: 'default',
  });
  // Step snapping: 1.03 on the 0.05 grid from 0.5 snaps to 1.05.
  assert.equal(
    normalizeTweakValues(DIAGRAM_TWEAKS_MANIFEST, { nodeSpacing: 1.03 }).nodeSpacing, 1.05);
  assert.equal(
    normalizeTweakValues(ARTIFACT_TWEAKS_MANIFEST, { lineWidth: 999 }).lineWidth, 1000);
});

test('nodeSpacing scales the layout gaps', () => {
  const def = renderDiagram(CHAIN);
  assert.match(def, /viewBox="0 0 440 150"/);
  assert.match(def, /<rect x="220" y="20" width="170" height="76"/);
  const wide = renderDiagram(CHAIN, { tweaks: { nodeSpacing: 2 } });
  assert.match(wide, /viewBox="0 0 840 260"/);
  assert.match(wide, /<rect x="420" y="20" width="170" height="76"/);
  // Out-of-range clamps to the declared max (2), never beyond it.
  assert.match(renderDiagram(CHAIN, { tweaks: { nodeSpacing: 99 } }), /viewBox="0 0 840 260"/);
});

test('edgeCurvature straightens edges at 0 and keeps the curve at 1', () => {
  const curved = renderDiagram(CHAIN);
  assert.match(curved, /C 205 58, 205 58, 218 58/);
  const straight = renderDiagram(CHAIN, { tweaks: { edgeCurvature: 0 } });
  assert.match(straight, /C 190 58, 220 58, 218 58/);
});

test('labelSize and themeAccent ride the wrapper, never the data', () => {
  const sized = renderDiagram(CHAIN, { tweaks: { labelSize: 1.5 } });
  assert.ok(sized.includes('data-tweaks-applied'));
  assert.ok(sized.includes('style="--tweak-label-size:1.5"'));
  const accented = renderDiagram(CHAIN, { tweaks: { themeAccent: 'blue' } });
  assert.ok(accented.includes('data-diagram-accent="blue"'));
  assert.ok(accented.includes('data-accent-swatch="blue"'));
  // The underlying diagram data is untouched by any tweak.
  for (const html of [sized, accented]) {
    assert.ok(html.includes('Start') && html.includes('End'));
    assert.ok(html.includes('From Start to End') || html.includes('Start (A)'));
  }
  assert.equal(CHAIN, 'A[Start]\nB[End]\nA --> B');
});

test('mermaid flowchart overrides stay empty at defaults', () => {
  assert.deepEqual(mermaidFlowchartOverrides({}), {});
  assert.deepEqual(mermaidFlowchartOverrides(tweakDefaults(DIAGRAM_TWEAKS_MANIFEST)), {});
  assert.deepEqual(mermaidFlowchartOverrides({ nodeSpacing: 2 }), {
    nodeSpacing: 100, rankSpacing: 100,
  });
  assert.deepEqual(mermaidFlowchartOverrides({ edgeCurvature: 0 }), { curve: 'linear' });
  assert.deepEqual(mermaidFlowchartOverrides({ edgeCurvature: 0.5 }), { curve: 'basis' });
  assert.deepEqual(mermaidFlowchartOverrides({ edgeCurvature: 0.9 }), { curve: 'step' });
  // 1 is the untouched Mermaid default: no curve key at all.
  assert.deepEqual(mermaidFlowchartOverrides({ edgeCurvature: 1 }), {});
});

class StubElement {
  constructor() {
    this._style = new Map();
    this._attrs = new Map();
    this.style = {
      setProperty: (k, v) => { this._style.set(k, v); },
      removeProperty: (k) => { this._style.delete(k); },
    };
  }

  setAttribute(k, v) { this._attrs.set(k, String(v)); }
  removeAttribute(k) { this._attrs.delete(k); }
  hasAttribute(k) { return this._attrs.has(k); }
  getAttribute(k) { return this._attrs.get(k) ?? null; }
}

test('applyTweaksToElement writes only non-default values', () => {
  const el = new StubElement();
  const applied = applyTweaksToElement(el, ARTIFACT_TWEAKS_MANIFEST, {
    fontScale: 1.2, lineWidth: 800, contrast: 1,
  });
  assert.deepEqual(applied, { fontScale: 1.2, lineWidth: 800, contrast: 1 });
  assert.equal(el._style.get('--tweak-font-scale'), '1.2');
  assert.equal(el._style.get('--tweak-line-width'), '800px');
  assert.ok(!el._style.has('--tweak-contrast'));
  assert.ok(el.hasAttribute('data-tweaks-applied'));

  // Back to defaults: everything is removed, not set to a default value.
  applyTweaksToElement(el, ARTIFACT_TWEAKS_MANIFEST, {
    fontScale: 1, lineWidth: 1200, contrast: 1,
  });
  assert.equal(el._style.size, 0);
  assert.ok(!el.hasAttribute('data-tweaks-applied'));

  const diagramEl = new StubElement();
  applyTweaksToElement(diagramEl, DIAGRAM_TWEAKS_MANIFEST, { themeAccent: 'teal' });
  assert.equal(diagramEl.getAttribute('data-diagram-accent'), 'teal');
  assert.equal(diagramEl.getAttribute('data-accent-swatch'), 'teal');
  applyTweaksToElement(diagramEl, DIAGRAM_TWEAKS_MANIFEST, { themeAccent: 'default' });
  assert.ok(!diagramEl.hasAttribute('data-diagram-accent'));
  assert.ok(!diagramEl.hasAttribute('data-accent-swatch'));
});

test('tweakSurfaceAttributes serialises only non-default tweaks', () => {
  const all = tweakSurfaceAttributes(DIAGRAM_TWEAKS_MANIFEST, {
    nodeSpacing: 1, edgeCurvature: 1, labelSize: 1.5, themeAccent: 'amber',
  });
  assert.equal(all.applied, true);
  assert.equal(all.style, '--tweak-label-size:1.5');
  assert.deepEqual(all.attrs, {
    'data-diagram-accent': 'amber', 'data-accent-swatch': 'amber',
  });
  const none = tweakSurfaceAttributes(
    DIAGRAM_TWEAKS_MANIFEST, tweakDefaults(DIAGRAM_TWEAKS_MANIFEST));
  assert.equal(none.applied, false);
  assert.equal(none.style, '');
  assert.deepEqual(none.attrs, {});
});
