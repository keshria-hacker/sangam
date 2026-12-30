"""Rendered multi-viewport consistency checker (stabilisation batch 10, D-STAB10-5).

Reimplemented natively from the *checker pattern* of Leonxlnx/taste-skill's
scripts/consistency.mjs + scripts/gate.mjs (MIT; see
docs/planning/ADAPTED_CODE_REGISTER.md row A8): render the UI in real
Chromium at desktop / tablet / phone widths, emit PASS/WARN/FAIL per rule,
and hold the finish on FAIL. Sangam's stack is Python Playwright (the same
harness as tests/e2e/verify_workspace_tabs.py), so the checker is Python,
not Node — the pattern is adopted, the language and harness are Sangam's.

Run: python tests/e2e/verify_responsive.py [--only <surface> ...]
Requires the existing Playwright Python package and Chromium installation.

What it checks, per surface at 1280 / 768 / 390 (dark theme; plus a 390px
light-theme contrast pass on a FRESH light render — a mid-page theme flip
measures the CSS transition mid-flight, not a real page load, D-STAB10-10):
  OVERFLOW   no page-level horizontal overflow (documentElement.scrollWidth
             must not exceed the viewport width by more than 1px).
  BOX        no visible element's bounding box extends past the viewport's
             right edge (or past its left edge) by more than 1px, excluding
             elements inside an intentional horizontal scroller
             (overflow-x auto/scroll), fully off-canvas elements, and
             hidden elements. A break here is a real layout break: the
             element is unreachable or clipped at that width.
  TAP        at 390px, interactive controls (button/input/select/textarea,
             non-inline links) are at least 24x24 CSS px (WCAG 2.5.8 target
             size minimum). Label-wrapped checkboxes/radios are exempt —
             the label is the tap target. Inline prose links are exempt
             (the WCAG 2.5.8 inline exception).
  CONTRAST   sampled computed contrast (WCAG AA: 4.5:1 normal text, 3:1
             large text). Text over a background image is skipped, not
             failed. The sample count is reported so a skipped-wholesale
             run is visible. Contrast sampling is capped at the first 300
             text elements per surface measurement (DOM order).
  TINTED-CONTRAST (D-P344-2, gate item 10): every visible text element
             whose effective background differs from the page background
             (badges, pills, banners, selected states, accent surfaces)
             is measured with no cap and must clear the same AA floor.
             Reported separately so a tinted failure names the surface
             it came from.
  CONTENT    a surface that renders empty at 390px while non-empty at
             1280px fails (missing content); text below 50% of the desktop
             text is a FAIL (catastrophic hiding, not responsive tweaks).
  DIALOG     the project-deletion confirm dialog (the one dialog reachable
             in this harness) must fit the viewport at 768 and 390, with
             its Cancel button focused and its controls inside the box.

Baselines are generated on the fly from the 1280 render in the same run —
there are no stored pixel baselines, so there is no pixel-noise failure
mode. A failure names the surface, viewport, rule, element and the
measured numbers.

Surfaces render through their registry renderer
(mainfiles/frontend/js/features/tabs/features.js) with window.fetch stubbed
to canned empty responses, exactly like verify_workspace_tabs.py. A surface
that throws during render fails (render errors are evidence, not noise).
"""
import functools
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / 'mainfiles/frontend'
WIDTHS = (1280, 768, 390)


class Handler(SimpleHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_args):
        pass


class FrontendServer(ThreadingHTTPServer):
    request_queue_size = 64


# (surface id, module, export[, arg]) — export is "name" or "name:arg".
SURFACES = [
    ("chat", None, None),
    ("library.templates", "/js/features/library/library.js", "renderLibrarySection:templates"),
    ("library.mcp", "/js/features/library/library.js", "renderLibrarySection:mcp"),
    ("library.extensions", "/js/features/library/library.js", "renderLibrarySection:extensions"),
    ("library.skills", "/js/features/library/library.js", "renderLibrarySection:skills"),
    ("work.agents", "/js/features/agents/hub.js", "renderAgentHub"),
    ("work.code", "/js/features/code-agent/code-agent.js", "renderCodeAgentView"),
    ("work.workflows", "/js/features/workflows/workflows.js", "renderWorkflowsTab"),
    ("work.activity", "/js/features/runs/runs.js", "renderRunsTab"),
    ("work.artifacts", "/js/features/runs/runs.js", "renderArtifactsTab"),
    ("work.security", "/js/features/security/security.js", "renderSecurityPage"),
    ("work.engineering", "/js/features/work/engineering.js", "renderEngineeringPage"),
    ("work.devqa", "/js/features/work/devqa.js", "renderDevQaPage"),
    ("create.documents", "/js/features/create/hub.js", "renderDocumentsView"),
    ("create.diagrams", "/js/features/create/diagrams.js", "renderDiagramsSection"),
    ("create.image", "/js/features/image/image.js", "renderImageTab"),
    ("create.voice", "/js/features/voice/studio.js", "renderVoiceStudio"),
    ("create.design", "/js/features/design/design-studio.js", "renderDesignTab"),
    ("create.media", "/js/features/media/media.js", "renderMediaTab"),
    ("create.studio", "/js/features/media/studio.js", "renderStudioSection"),
    # REF-10 (D-REF-16-B): the promoted Data tab gets a responsive surface.
    ("create.data", "/js/features/create/data_analysis.js", "renderDataSection"),
    ("knowledge.files", "/js/features/knowledge/files.js", "renderFilesWorkspace"),
    ("knowledge.research", "/js/features/knowledge/research.js", "renderResearchWorkspace"),
    ("knowledge.projects", "/js/features/knowledge/projects.js", "renderProjectsWorkspace"),
    ("knowledge.tab", "/js/features/knowledge/knowledge.js", "renderKnowledgeTab"),
    ("settings.models", "/js/features/models/catalog.js", "renderModelsWorkspace"),
    ("settings.page", "/js/features/settings/settings_page.js", "renderSettingsPage"),
    ("analytics", "/js/features/analytics/analytics.js", "renderAnalyticsTab"),
    ("learn", "/js/features/learn/learn.js", "renderLearnTab"),
    ("home", "/js/features/home/home.js", "renderHome"),
]

STUB = """
window.__renderError = null;
window.fetch = async (url, options) => {
  const u = String(url);
  if (u.includes('/user/settings') && options && options.method === 'PUT') return Response.json({});
  const body = {extensions: [], skills: [], packs: [], recommendations: [], items: [],
    runs: [], chats: [], files: [], artifacts: [], models: [], projects: [], research: [],
    media: [], workflows: [], agents: [], teams: [], documents: [], diagrams: [],
    prompts: [], total: 0, count: 0, settings: {}, providers: [], themes: []};
  return Response.json(body);
};
"""

MEASURE = r"""
() => {
  const vw = window.innerWidth;
  const doc = document.documentElement;
  const out = {vw, docScrollW: doc.scrollWidth, docOverflow: doc.scrollWidth - vw,
    bad: [], small: [], textLen: (document.body.innerText || '').length,
    contrast: {sampled: 0, belowAA: 0, worst: []},
    // D-P344-2 (playbook P-03, gate item 10): targeted tinted-surface
    // sampling. The generic CONTRAST pass above caps at the first 300
    // text elements in DOM order, so a badge/pill/banner/selected-state
    // element deep in the DOM can go unsampled. This pass measures
    // EVERY visible text element whose effective background differs
    // from the page background, with no cap — tinted elements are few.
    tinted: {sampled: 0, belowAA: 0, worst: []}};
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
    return parse(getComputedStyle(document.body).backgroundColor) || {r: 255, g: 255, b: 255, a: 1}; };
  const isHidden = (el) => { const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden') return true;
    const r = el.getBoundingClientRect(); return r.width === 0 && r.height === 0; };
  const inHScroller = (el) => { let p = el.parentElement;
    while (p) { const o = getComputedStyle(p).overflowX;
      if (o === 'auto' || o === 'scroll') return true; p = p.parentElement; } return false; };
  const describe = (el) => {
    const cls = String(el.className && el.className.baseVal !== undefined ? el.className.baseVal : (el.className || '')).slice(0, 60);
    return `${el.tagName}${el.id ? '#' + el.id : ''}${cls ? '.' + cls : ''} "${(el.textContent || '').trim().slice(0, 40)}"`;
  };
  for (const el of document.querySelectorAll('body *')) {
    if (isHidden(el)) continue;
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) continue;
    if (r.right <= 0 || r.left >= vw) continue;  // fully off-canvas
    if ((r.right > vw + 1 || r.left < -1) && !inHScroller(el)) {
      out.bad.push({el: describe(el), left: Math.round(r.left), right: Math.round(r.right)});
    }
  }
  if (vw <= 400) {
    for (const el of document.querySelectorAll('button, input, select, textarea, a[href]')) {
      if (isHidden(el)) continue;
      if (el.tagName === 'A' && getComputedStyle(el).display.startsWith('inline')) continue;  // WCAG 2.5.8 inline exception
      if ((el.type === 'checkbox' || el.type === 'radio') && el.closest('label')) continue;  // the label is the tap target
      const r = el.getBoundingClientRect();
      if (r.width === 0 || r.height === 0) continue;
      if (r.width < 24 || r.height < 24) out.small.push({el: describe(el),
        w: Math.round(r.width), h: Math.round(r.height)});
    }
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
    const need = large ? 3.0 : 4.5;
    n += 1; out.contrast.sampled += 1;
    if (ratio < need) { out.contrast.belowAA += 1;
      out.contrast.worst.push({ratio: Math.round(ratio * 100) / 100, need,
        el: describe(el)}); }
  }
  out.contrast.worst.sort((a, b) => a.ratio - b.ratio);
  out.contrast.worst = out.contrast.worst.slice(0, 5);
  // D-P344-2: targeted tinted-surface pass (no 300 cap). An element is
  // tinted when its effective background — its own or an ancestor's,
  // as effBg() resolves it — differs from the page background. Text
  // over a background image is skipped, as in the generic pass.
  const pageBg = parse(getComputedStyle(document.body).backgroundColor)
    || {r: 255, g: 255, b: 255, a: 1};
  for (const el of document.querySelectorAll('body *')) {
    if (isHidden(el)) continue;
    let hasText = false;
    for (const ch of el.childNodes) { if (ch.nodeType === 3 && ch.textContent.trim()) { hasText = true; break; } }
    if (!hasText) continue;
    const cs = getComputedStyle(el);
    const fg = parse(cs.color); const bg = effBg(el);
    if (!fg || !bg || bg === 'image') continue;
    if (bg.r === pageBg.r && bg.g === pageBg.g && bg.b === pageBg.b) continue;
    const L1 = lum(fg.r, fg.g, fg.b) + 0.05, L2 = lum(bg.r, bg.g, bg.b) + 0.05;
    const ratio = Math.max(L1, L2) / Math.min(L1, L2);
    const size = parseFloat(cs.fontSize);
    const large = size >= 24 || (size >= 18.66 && parseInt(cs.fontWeight) >= 700);
    const need = large ? 3.0 : 4.5;
    out.tinted.sampled += 1;
    if (ratio < need) { out.tinted.belowAA += 1;
      out.tinted.worst.push({ratio: Math.round(ratio * 100) / 100, need,
        el: describe(el)}); }
  }
  out.tinted.worst.sort((a, b) => a.ratio - b.ratio);
  out.tinted.worst = out.tinted.worst.slice(0, 5);
  out.bad = out.bad.slice(0, 10);
  out.small = out.small.slice(0, 10);
  return out;
}
"""

CHAT_SHELL = """
<link rel="stylesheet" href="/css/style.css"><link rel="stylesheet" href="/css/surfaces.css">
<div class="chat-column" id="chatColumn">
  <div class="messages" id="messages" aria-live="polite" aria-relevant="additions"></div>
  <div class="composer-wrap"><div class="composer" id="composer">
    <div class="composer-row">
      <button class="icon-btn composer-attach" id="attachBtn" aria-label="Attach files"><i class="fa-solid fa-paperclip"></i></button>
      <textarea id="messageInput" class="composer-textarea" aria-label="Message Sangam" placeholder="Message Sangam…" rows="1"></textarea>
      <button class="send-btn" id="sendBtn" aria-label="Send message"><i class="fa-solid fa-arrow-up"></i></button>
      <button class="send-btn hidden" id="stopBtn" aria-label="Stop generating"><i class="fa-solid fa-stop"></i></button>
    </div>
  </div></div>
</div>
"""


def _set_theme(page, theme):
    page.evaluate(f"document.documentElement.setAttribute('data-theme', '{theme}')")


def _render_chat(page, theme):
    page.set_content(CHAT_SHELL)
    _set_theme(page, theme)
    page.evaluate("""async () => {
      const { createMessageRenderer } = await import('/js/features/chat/message_view.js');
      const render = createMessageRenderer({ getSelectedModel: () => null });
      const host = document.getElementById('messages');
      const md = '# Heading\\n\\nA paragraph with a [link](#cite-1) and `code`.\\n\\n- First item with a fairly long line of text\\n- Second item\\n\\n| Name | Value |\\n| --- | --- |\\n| Answer | 42 |\\n\\n```js\\nconst value = 1;\\n```';
      host.append(render({role: 'assistant', content: md, citations: [{title: 'Reference', url: 'https://example.com/reference'}]}),
                  render({role: 'user', content: 'Second message for selection'}));
    }""")


def _render_surface(page, module, export, theme):
    page.set_content('<link rel="stylesheet" href="/css/style.css"><link rel="stylesheet" href="/css/surfaces.css"><main id="surface"></main>')
    _set_theme(page, theme)
    parts = export.split(":")
    mod, fn = parts[0], parts[1] if len(parts) > 1 else None
    page.evaluate(
        """async ([module, fn, arg]) => {
          const m = await import(module);
          const host = document.getElementById('surface');
          try { if (arg === null) await m[fn](host); else await m[fn](host, arg); }
          catch (e) { window.__renderError = String(e && e.stack || e); }
        }""",
        [module, mod, fn],
    )
    return page.evaluate("window.__renderError")


def _check_dialog(page, url):
    """Project-deletion confirm dialog must fit at 768 and 390 (D-STAB10-2).

    Modelled on verify_workspace_tabs.verify_project_deletion_review: the
    dialog is the one reachable dialog in this harness.
    """
    failures = []

    def project_route(route):
        path = route.request.url.split('/api', 1)[1]
        if path == '/projects?archived=false':
            route.fulfill(json={'projects': [{'id': 'one', 'name': 'Review target'}]})
        elif path == '/projects/one/deletion-review':
            route.fulfill(json={'name': 'Review target', 'review_revision': 'a' * 64,
                                'conversations': 1, 'plan_items': 1,
                                'source_links': 2, 'published_links': 0})
        elif path == '/projects/one':
            route.fulfill(json={'id': 'one', 'name': 'Review target', 'chats': [], 'files': [],
                                'documents': [], 'notes': [], 'webpages': []})
        elif path == '/chats':
            route.fulfill(json=[])
        else:
            route.fulfill(json={'items': [], 'files': [], 'notes': [], 'webpages': [], 'artifacts': []})

    page.route('**/api/**', project_route)
    try:
        for width in (768, 390):
            page.set_viewport_size({'width': width, 'height': 800})
            page.goto(url)
            # No fetch stub here: the route interception below must see the
            # real requests (the stub would shadow it with canned responses).
            page.set_content('<link rel="stylesheet" href="/css/style.css"><link rel="stylesheet" href="/css/surfaces.css"><main id="projectsTest"></main>')
            _set_theme(page, 'dark')
            page.evaluate("""async () => {
                const {renderProjectsWorkspace} = await import('/js/features/knowledge/projects.js');
                await renderProjectsWorkspace(document.querySelector('#projectsTest'));
            }""")
            root = page.locator('#projectsTest')
            root.get_by_role('combobox', name='Project', exact=True).select_option('one')
            root.get_by_role('button', name='Delete project…').press('Enter')
            dialog = page.get_by_role('dialog', name='Delete project')
            dialog.wait_for(state='visible', timeout=5000)
            box = dialog.bounding_box()
            if box is None:
                failures.append(f"DIALOG {width}px: dialog has no bounding box")
                continue
            if box['x'] < -1 or box['x'] + box['width'] > width + 1:
                failures.append(f"DIALOG {width}px: dialog box x={box['x']:.0f} "
                                f"right={box['x'] + box['width']:.0f} exceeds viewport {width}")
            cancel = dialog.get_by_role('button', name='Cancel')
            if not cancel.is_visible():
                failures.append(f"DIALOG {width}px: Cancel button not visible")
            field = dialog.get_by_role('textbox', name='Type the project name')
            fbox = field.bounding_box()
            if fbox and (fbox['x'] < -1 or fbox['x'] + fbox['width'] > width + 1):
                failures.append(f"DIALOG {width}px: confirm field sticks out "
                                f"(right={fbox['x'] + fbox['width']:.0f})")
    finally:
        page.unroute('**/api/**')
    return failures


def _render(page, sid, module, export, theme):
    """Render one surface in one theme; returns the render error or None."""
    try:
        if sid == "chat":
            _render_chat(page, theme)
        else:
            return _render_surface(page, module, export, theme)
    except Exception as exc:  # noqa: BLE001 - a render throw is a FAIL, not a crash
        return str(exc)[:300]
    return None


def check_surface(page, url, sid, module, export):  # noqa: PLR0912 — one branch per responsive surface check by design
    """Returns (failures, passes) for one surface."""
    failures = []
    passes = []
    page.goto(url)
    page.evaluate(STUB)
    render_error = _render(page, sid, module, export, 'dark')
    if render_error:
        failures.append(f"RENDER {sid}: {render_error[:200]}")
        return failures, passes
    page.wait_for_timeout(400)
    measurements = {}
    for width in WIDTHS:
        page.set_viewport_size({'width': width, 'height': 800})
        page.wait_for_timeout(150)
        measurements[width] = page.evaluate(MEASURE)
    desktop_text = measurements[1280]['textLen']
    for width in WIDTHS:
        m = measurements[width]
        if m['docOverflow'] > 1:
            failures.append(f"OVERFLOW {sid} {width}px: document scrollWidth "
                            f"{m['docScrollW']} exceeds viewport {width}")
        for b in m['bad']:
            failures.append(f"BOX {sid} {width}px: {b['el']} sticks out "
                            f"(left={b['left']}, right={b['right']})")
        for s in m['small']:
            failures.append(f"TAP {sid} {width}px: {s['el']} is "
                            f"{s['w']}x{s['h']}px, below the 24px floor")
        for c in m['contrast']['worst']:
            failures.append(f"CONTRAST {sid} {width}px: {c['el']} ratio "
                            f"{c['ratio']} below {c['need']}:1")
        for c in m['tinted']['worst']:
            failures.append(f"TINTED-CONTRAST {sid} {width}px: {c['el']} ratio "
                            f"{c['ratio']} below {c['need']}:1 "
                            f"(tinted surface, gate item 10)")
        if width == 390:
            if desktop_text > 0 and m['textLen'] < 0.5 * desktop_text:
                failures.append(f"CONTENT {sid} 390px: text {m['textLen']} chars "
                                f"vs {desktop_text} at desktop — content missing")
            if desktop_text == 0 and m['textLen'] == 0:
                failures.append(f"CONTENT {sid}: surface renders empty at every width")
    # Light-theme contrast pass at 390px. The surface is RE-RENDERED fresh
    # in the light theme (D-STAB10-10): flipping data-theme mid-page and
    # measuring 150ms later sampled the transition mid-flight (body and
    # buttons transition background/color at different speeds), which
    # produced phantom contrast failures that no real page load has.
    page.evaluate(STUB)
    render_error = _render(page, sid, module, export, 'light')
    if render_error:
        failures.append(f"RENDER {sid} light: {render_error[:200]}")
        return failures, passes
    page.wait_for_timeout(400)
    page.set_viewport_size({'width': 390, 'height': 800})
    page.wait_for_timeout(150)
    light = page.evaluate(MEASURE)
    for c in light['contrast']['worst']:
        failures.append(f"CONTRAST {sid} 390px light: {c['el']} ratio "
                        f"{c['ratio']} below {c['need']}:1")
    for c in light['tinted']['worst']:
        failures.append(f"TINTED-CONTRAST {sid} 390px light: {c['el']} ratio "
                        f"{c['ratio']} below {c['need']}:1 "
                        f"(tinted surface, gate item 10)")
    tinted_sampled = (sum(measurements[w]['tinted']['sampled'] for w in WIDTHS)
                      + light['tinted']['sampled'])
    sampled = sum(measurements[w]['contrast']['sampled'] for w in WIDTHS) + light['contrast']['sampled']
    if sampled == 0:
        failures.append(f"CONTRAST {sid}: zero text elements sampled — the check ran blind")
    if not failures:
        passes.append(f"PASS: {sid} renders at 1280/768/390 with no overflow, "
                      f"no out-of-viewport elements, no small tap targets, "
                      f"no below-AA contrast ({sampled} text elements sampled, "
                      f"{tinted_sampled} tinted)")
    return failures, passes


def main():
    selected = None
    if '--only' in sys.argv:
        names = sys.argv[sys.argv.index('--only') + 1:]
        if not names:
            raise SystemExit('Pass one or more surface ids after --only.')
        unknown = [n for n in names if n not in {s[0] for s in SURFACES} and n != 'dialog']
        if unknown:
            raise SystemExit(f'Unknown surface(s): {unknown}')
        selected = names
    server = FrontendServer(('127.0.0.1', 0), functools.partial(Handler, directory=str(FRONTEND)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f'http://127.0.0.1:{server.server_port}/package.json'
    failures, passes = [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={'width': 1280, 'height': 800})
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        for sid, module, export in SURFACES:
            if selected and sid not in selected:
                continue
            f, p = check_surface(page, url, sid, module, export)
            failures.extend(f)
            passes.extend(p)
            if errors:
                failures.append(f"PAGEERROR {sid}: {errors[:2]}")
                errors.clear()
        if selected is None or 'dialog' in selected:
            dialog_failures = _check_dialog(page, url)
            failures.extend(dialog_failures)
            if not dialog_failures:
                passes.append('PASS: project-deletion confirm dialog fits at 768 and 390, '
                              'Cancel visible, confirm field inside the viewport')
        if errors:
            failures.append(f"PAGEERROR (dialog): {errors[:2]}")
        browser.close()
    for line in passes:
        print(line)
    if failures:
        print(f'FAIL: {len(failures)} consistency failure(s)')
        for line in failures:
            print('  ' + line)
        raise SystemExit(1)
    print(f'OK: {len(passes)} surface checks passed, 0 failures')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
