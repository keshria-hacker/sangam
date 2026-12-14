"""Standalone browser probe for batch P3-44 (named review passes).

Runs impeccable's Finish commands `harden` / `clarify` / `onboard` as
named, repeatable passes (scripts/review_passes.py) over REAL renders
of Sangam surfaces in Chromium — the same static-serving harness as
tests/e2e/verify_responsive.py (surface registry, stubbed fetch, dark
theme), plus a SNAPSHOT collector. No UI surface changes in this batch,
so there is no changed surface to probe: this probe is the evidence
that the three passes run on the real app and pass, and that the new
targeted tinted-surface sampling (D-P344-2) actually samples tinted
elements on real renders.

Surfaces: chat, library.templates, work.agents, work.activity,
analytics, create.image, knowledge.files, settings.page — chosen
because the stubbed-empty renders exercise the empty states the
`onboard` pass is for (agents hub-empty, analytics-empty, image
no-results, "No ... yet" settings-hints) as well as ordinary content.

Run:
    .venv-linux/bin/python -u tests/e2e/probe_p3_44_review_passes.py
Snapshots land in test-results/p3-44-probe/ (internal verification
only; nothing is sent anywhere).
"""
from __future__ import annotations

import functools
import importlib.util
import json
import sys
import threading
from pathlib import Path

E2E = Path(__file__).resolve().parent
ROOT = E2E.parents[1]
sys.path.insert(0, str(E2E))

import verify_responsive as vr  # noqa: E402

SPEC = Path(__file__).resolve()
REVIEW_PASSES = ROOT / "scripts/review_passes.py"


def _load_review_passes():
    spec = importlib.util.spec_from_file_location("review_passes", REVIEW_PASSES)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


SNAPSHOT = r"""
() => {
  const describe = (el) => {
    const cls = String(el.className && el.className.baseVal !== undefined ? el.className.baseVal : (el.className || '')).slice(0, 60);
    return `${el.tagName}${el.id ? '#' + el.id : ''}${cls ? '.' + cls : ''} "${(el.textContent || '').trim().slice(0, 40)}"`;
  };
  const isHidden = (el) => { const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden') return true;
    const r = el.getBoundingClientRect(); return r.width === 0 && r.height === 0; };
  // Accessible name as the browser computes it, approximated in DOM
  // order: aria-label, aria-labelledby, wrapping <label> (the app's
  // dominant pattern — provider-key-input fields sit inside <label>),
  // own text, then placeholder/value for text fields.
  const controlName = (el) => {
    let name = el.getAttribute('aria-label') || '';
    if (!name && el.getAttribute('aria-labelledby')) {
      name = el.getAttribute('aria-labelledby').split(/\s+/)
        .map(id => { const t = document.getElementById(id); return t ? t.textContent.trim() : ''; })
        .filter(Boolean).join(' ');
    }
    if (!name) { const lab = el.closest('label'); if (lab) name = lab.textContent.trim(); }
    if (!name) name = (el.textContent || '').trim();
    if (!name && (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA'))
      name = el.getAttribute('placeholder') || el.value || '';
    return name;
  };
  const clipped = [], longTokens = [];
  for (const el of document.querySelectorAll('body *')) {
    if (isHidden(el)) continue;
    // .sr-only is visually hidden by design (1px box, clipped text is
    // the point) — it is not a clipped-text defect.
    if (el.closest('.sr-only')) continue;
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) continue;
    if (el.scrollWidth > el.clientWidth + 1) {
      const text = (el.textContent || '').trim();
      if (!text) continue;
      clipped.push({el: describe(el),
        detail: `scrollWidth ${el.scrollWidth} > clientWidth ${el.clientWidth}`});
      for (const tok of text.split(/\s+/)) {
        if (tok.length > 40) longTokens.push({el: describe(el), token: tok, length: tok.length});
      }
    }
  }
  const controls = [];
  for (const el of document.querySelectorAll('button, input, select, textarea, a[href]')) {
    if (isHidden(el)) continue;
    controls.push({tag: el.tagName.toLowerCase(), name: controlName(el),
      disabled: !!el.disabled || el.getAttribute('aria-disabled') === 'true',
      title: el.getAttribute('title') || '',
      describedby: !!el.getAttribute('aria-describedby')});
  }
  const headings = [];
  for (const el of document.querySelectorAll('h1, h2, h3, h4, h5, h6')) {
    if (isHidden(el)) continue;
    headings.push({level: parseInt(el.tagName.slice(1)), text: (el.textContent || '').trim()});
  }
  // Empty-state marker, grounded in the app's own markup: the
  // .hub-empty / .analytics-empty / .no-results blocks, or a
  // .settings-hint reading "No ... yet".
  const marker = document.querySelector('.hub-empty, .analytics-empty, .no-results, .empty-state, [data-empty-state]')
    || [...document.querySelectorAll('.settings-hint')].find(e => /^No .* yet/i.test(e.textContent.trim()));
  let emptyText = '', emptyActions = [], emptyStateActions = [];
  if (marker) {
    emptyText = marker.textContent.trim();
    // P-11's primary action is per-surface: the action that fills the
    // empty state may sit outside the marker's own container (e.g. a
    // Generate button above an empty grid), so actions are collected
    // surface-wide. The dead-control check, by contrast, is scoped to
    // the empty-state container itself (see review_passes.py).
    for (const el of document.querySelectorAll('button, a[href]')) {
      if (isHidden(el)) continue;
      emptyActions.push({name: controlName(el),
        disabled: !!el.disabled || el.getAttribute('aria-disabled') === 'true',
        title: el.getAttribute('title') || '', describedby: !!el.getAttribute('aria-describedby')});
    }
    const scope = marker.closest('section, div') || document.body;
    for (const el of scope.querySelectorAll('button, a[href]')) {
      if (isHidden(el)) continue;
      emptyStateActions.push({name: controlName(el),
        disabled: !!el.disabled || el.getAttribute('aria-disabled') === 'true',
        title: el.getAttribute('title') || '', describedby: !!el.getAttribute('aria-describedby')});
    }
  }
  return {text: document.body.innerText || '', controls, headings,
    clipped, longTokens, empty: !!marker, empty_text: emptyText,
    empty_actions: emptyActions, empty_state_actions: emptyStateActions};
}
"""

SURFACES = ["chat", "library.templates", "work.agents", "work.activity",
            "analytics", "create.image", "knowledge.files", "settings.page"]


def main() -> int:  # noqa: PLR0912 — one branch per probe step by design
    rp = _load_review_passes()
    out_dir = ROOT / "test-results/p3-44-probe"
    out_dir.mkdir(parents=True, exist_ok=True)
    server = vr.FrontendServer(('127.0.0.1', 0),
                               functools.partial(vr.Handler, directory=str(vr.FRONTEND)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f'http://127.0.0.1:{server.server_port}/package.json'
    by_id = {s[0]: s for s in vr.SURFACES}
    failures, passes, snapshots = [], [], []
    tinted_total = 0
    with vr.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={'width': 1280, 'height': 800})
        errors: list[str] = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.on('console', lambda m: errors.append(f"console.{m.type}: {m.text}")
                if m.type == 'error' else None)
        for sid in SURFACES:
            _, module, export = by_id[sid]
            page.goto(url)
            page.evaluate(vr.STUB)
            render_error = vr._render(page, sid, module, export, 'dark')
            if render_error:
                failures.append(f"RENDER {sid}: {render_error[:200]}")
                continue
            page.wait_for_timeout(400)
            snap = {"surface": sid, "theme": "dark", "width": 1280,
                    "console_errors": [], "overflow": [], "clipped": [],
                    "long_tokens": [], "text": "", "controls": [],
                    "headings": [], "empty": False, "empty_text": "",
                    "empty_actions": [], "empty_state_actions": []}
            for width in (1280, 390):
                page.set_viewport_size({'width': width, 'height': 800})
                page.wait_for_timeout(150)
                m = page.evaluate(vr.MEASURE)
                tinted_total += m['tinted']['sampled']
                if m['docOverflow'] > 1:
                    snap["overflow"].append({"el": "document",
                        "detail": f"scrollWidth {m['docScrollW']} exceeds viewport {width}"})
                for b in m['bad']:
                    snap["overflow"].append({"el": b['el'],
                        "detail": f"sticks out at {width}px "
                                  f"(left={b['left']}, right={b['right']})"})
                s = page.evaluate(SNAPSHOT)
                if width == 1280:
                    snap.update({k: s[k] for k in
                                 ("text", "controls", "headings", "empty",
                                  "empty_text", "empty_actions",
                                  "empty_state_actions")})
                for key, js_key in (("clipped", "clipped"),
                                    ("long_tokens", "longTokens")):
                    seen = {(e['el'], e.get('detail', '')) for e in snap[key]}
                    for e in s[js_key]:
                        if (e['el'], e.get('detail', '')) not in seen:
                            snap[key].append(e)
            snap["console_errors"] = list(errors)
            errors.clear()
            snapshots.append(snap)
            results = rp.run_passes(snap)
            for name, findings in results.items():
                if name == "onboard" and not snap["empty"]:
                    passes.append(f"SKIP onboard {sid}: surface is not empty")
                    continue
                if findings:
                    for f in findings:
                        failures.append(f"{name.upper()} {sid}: [{f['code']}] {f['message']}")
                else:
                    passes.append(f"PASS {name} {sid}")
        browser.close()
    (out_dir / "snapshots.json").write_text(json.dumps(snapshots, indent=1),
                                            encoding="utf-8")
    # The targeted tinted pass must actually sample tinted elements on
    # real renders — otherwise D-P344-2 would be unproven.
    if tinted_total == 0:
        failures.append("TINTED: zero tinted text elements sampled across "
                        "all probed surfaces — the targeted pass ran blind")
    else:
        passes.append(f"PASS tinted sampling: {tinted_total} tinted text "
                      "elements sampled across probed surfaces")
    for line in passes:
        print(line)
    if failures:
        print(f'FAIL: {len(failures)} finding(s)')
        for line in failures:
            print('  ' + line)
        return 1
    print(f'OK: {len(passes)} pass lines, 0 failures')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
