"""P51B87-C probe: design-token/slop/settings measured UI.

Desktop 1280x900 + phone 390x844, reduced-motion emulated.
Computed values must equal the pre-tokenisation literals exactly
(composer 16px, chevron 10px desktop, settings label 20px line,
kbd padding 2px/6px, checkbox indent 26px); reduced motion must
actually stop the Thinking shimmer (solid colour, no gradient,
no animation — the old second block lost on specificity);
mask fades still render; overflow 0; no page errors.
Run: TMPDIR=/dev/shm/p51b87c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b87_c_ui.py
"""
from __future__ import annotations
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix11_chatbox as harness
import probe_fix29_screens as f29
import probe_fix8_uiux as base
from playwright.sync_api import sync_playwright

CHECKS = []
def check(name, ok, detail=""):
    CHECKS.append((name, ok))
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}", flush=True)

MEASURE = r"""() => {
 const cs = (el) => getComputedStyle(el);
 const mk = (html) => { const d = document.createElement('div');
   d.innerHTML = html; document.body.appendChild(d); return d; };
 const ta = document.querySelector('.composer-textarea');
 const chev = document.querySelector('.composer-controls .fa-chevron-down');
 const probe = mk('<div class="assistant-response"><kbd>x</kbd>'
   + '<ul><li><input type="checkbox">t</li></ul></div>'
   + '<div class="msg-phase-status thinking"><span class="thinking-label">Thinking</span></div>'
   + '<div class="chat-followups menu-more-right">f</div>');
 const kbd = cs(probe.querySelector('kbd'));
 const li = cs(probe.querySelector('li'));
 const think = cs(probe.querySelector('.thinking-label'));
 const mask = cs(probe.querySelector('.chat-followups'));
 const out = {
   composerFont: ta ? cs(ta).fontSize : null,
   chevronFont: chev ? cs(chev).fontSize : null,
   kbdPad: kbd.paddingTop + '/' + kbd.paddingLeft,
   kbdFont: kbd.fontSize,
   liIndent: li.paddingLeft,
   thinkAnim: think.animationName,
   thinkColor: think.color,
   thinkBg: think.backgroundImage,
   mask: mask.maskImage || mask.webkitMaskImage,
   overflow: document.documentElement.scrollWidth - innerWidth,
 };
 probe.remove();
 return out;
}"""

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p51b87probe", "password": "Probe-Test-Password-123"})
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h in [(1280, 900), (390, 844)]:
            ctx = browser.new_context(viewport={"width": w, "height": h},
                has_touch=w < 500, is_mobile=w < 500, service_workers="block",
                reduced_motion="reduce")
            ctx.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});")
            p = ctx.new_page(); p.set_default_timeout(20000)
            p.on("pageerror", lambda e: errors.append(str(e)))
            f29.login(p, furl, "p51b87probe"); p.wait_for_timeout(1200)
            m = p.evaluate(MEASURE)
            check(f"{w} composer font 16px", m["composerFont"] == "16px", str(m))
            if w > 640:
                check(f"{w} chevron icon 10px", m["chevronFont"] == "10px", str(m["chevronFont"]))
            check(f"{w} kbd padding 2px/6px", m["kbdPad"] == "2px/6px", m["kbdPad"])
            check(f"{w} checkbox indent 26px", m["liIndent"] == "26px", m["liIndent"])
            check(f"{w} reduced-motion Thinking solid, no shimmer",
                  m["thinkAnim"] == "none"
                  and m["thinkColor"] != "rgba(0, 0, 0, 0)"
                  and m["thinkBg"] == "none",
                  f"anim={m['thinkAnim']} color={m['thinkColor']} bg={m['thinkBg']}")
            check(f"{w} mask fade renders", "linear-gradient" in (m["mask"] or ""), str(m["mask"]))
            check(f"{w} overflow 0", m["overflow"] <= 1, str(m["overflow"]))
            # Settings surface (surfaces.css): label rhythm unchanged.
            p.evaluate("async () => { const m = await import('/js/features/tabs/tabs.js'); m.showTool('settings'); }")
            p.wait_for_selector("#spSearchInput", timeout=15000)
            p.wait_for_timeout(1000)
            p.locator("#spCats button[data-cat='appearance']").click()
            p.wait_for_timeout(1200)
            lh = p.evaluate("""() => { const el = document.querySelector('.sp-setting-label');
              return el ? getComputedStyle(el).lineHeight : null; }""")
            check(f"{w} settings label line-height 20px", lh == "20px", str(lh))
            ctx.close()
        browser.close()
    check("no page errors", not errors, "; ".join(errors[:3]))
    failed = [n for n, ok in CHECKS if not ok]
    print(f"RESULT {len(CHECKS)-len(failed)}/{len(CHECKS)} pass", flush=True)
    if failed:
        raise SystemExit(1)

if __name__ == "__main__":
    harness.run = run
    harness.main()
