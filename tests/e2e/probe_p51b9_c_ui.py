"""P51B9-C probe: customization extremes fit, measured.

Before: composerDensity=roomy alone -> Send right=417 on 390px
(mic clipped; 455 with roomy density, 415 at 320px); accessibility
mode shrank phone chrome/suggestions 44->40/41px and left the
desktop composer row 40/36 ragged; density=roomy at 768px clipped
"Reset all settings" (right=778); Interface size 1.5x changed only
root font (tab/body/composer identical, --ui-scale unconsumed).
Run: TMPDIR=/tmp/p51b9c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b9_c_ui.py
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

SET = """async (kv) => { const s = await import('/js/shared/settings_store.js');
  for (const [k, v] of Object.entries(kv)) s.setSetting(k, v);
  await new Promise(r => setTimeout(r, 750)); return true; }"""
RESET = {"fontSize": 14, "uiScale": 1, "density": "comfortable",
         "composerSize": "compact", "composerDensity": "comfortable",
         "accessibilityMode": False, "letterSpacing": "normal"}
MEAS = """() => { const r = e => e && e.getBoundingClientRect();
  const q = s => document.querySelector(s);
  const ctrls = [...document.querySelectorAll('.composer-controls > *')]
    .filter(e => r(e).width > 0);
  const chrome = [...document.querySelectorAll('button')]
    .filter(e => e.checkVisibility() && r(e).width > 0
      && r(e).left >= 0 && r(e).right <= innerWidth
      && r(e).top >= 0 && r(e).bottom <= innerHeight);
  return { sendRight: Math.round(r(q('#sendBtn')).right),
    micRight: Math.round(r(q('#micBtn')).right),
    ctrlH: [...new Set(ctrls.map(e => Math.round(r(e).height)))],
    minBtnH: Math.min(...chrome.map(e => Math.round(r(e).height))),
    bodyFont: parseFloat(getComputedStyle(document.body).fontSize),
    tabFont: q('.tab') ? parseFloat(getComputedStyle(q('.tab')).fontSize) : null,
    inputFont: parseFloat(getComputedStyle(q('#messageInput')).fontSize),
    overflow: document.documentElement.scrollWidth - innerWidth,
    cls: Math.round((window.__cls || 0) * 1000) / 1000 }; }"""
CLIP = """() => [...document.querySelectorAll(
    'button,input,select,[role=button]')]
  .filter(e => e.checkVisibility() && e.getBoundingClientRect().width > 0
    && e.getBoundingClientRect().top < innerHeight
    && e.getBoundingClientRect().bottom > 0
    && e.getBoundingClientRect().left > 0
    && e.getBoundingClientRect().right > innerWidth + 1
    && !e.closest('#tabStrip')
    && ![...function*(){let n=e.parentElement;while(n){yield n;n=n.parentElement;}}()]
      .some(n => ['auto','scroll'].includes(getComputedStyle(n).overflowX)
        && n.scrollWidth > n.clientWidth + 1))
  .slice(0, 6).map(e => (e.innerText || e.getAttribute('aria-label') || '')
    .trim().slice(0, 26) + ':' + Math.round(e.getBoundingClientRect().right))"""

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p51b9cprobe", "password": "Probe-Test-Password-123"})
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h in [(1280, 900), (768, 1024), (390, 844), (320, 700)]:
            ctx = browser.new_context(
                viewport={"width": w, "height": h},
                has_touch=w < 500, is_mobile=w < 500, service_workers="block")
            ctx.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});")
            ctx.add_init_script(base.CLS_INIT)
            p = ctx.new_page(); p.set_default_timeout(15000)
            p.on("pageerror", lambda e: errors.append(str(e)))
            f29.login(p, furl, "p51b9cprobe"); p.wait_for_timeout(1000)
            p.evaluate(SET, RESET)
            m = p.evaluate(MEAS)
            print(f"MEASURE {w} default " + json.dumps(m), flush=True)
            check(f"{w} default held: send on-screen, overflow 0, body 14px",
                  m["sendRight"] <= w - 4 and m["overflow"] <= 1
                  and m["bodyFont"] == 14, str(m))
            # Interface size really scales type + spacing now.
            p.evaluate(SET, {"uiScale": 1.5})
            m = p.evaluate(MEAS)
            print(f"MEASURE {w} uiScale1.5 " + json.dumps(m), flush=True)
            check(f"{w} uiScale 1.5 grows body/tab type, send fits, overflow 0",
                  m["bodyFont"] >= 20 and m["tabFont"] >= 17
                  and m["sendRight"] <= w - 4 and m["overflow"] <= 1, str(m))
            p.evaluate(SET, {"uiScale": 0.9})
            m = p.evaluate(MEAS)
            check(f"{w} uiScale 0.9 shrinks type, input never under 16px on phone",
                  m["bodyFont"] < 14 and (w >= 500 or m["inputFont"] >= 16),
                  str(m))
            # Roomy composer density fits the phone row (mic + Send).
            p.evaluate(SET, RESET)
            p.evaluate(SET, {"composerDensity": "roomy", "density": "roomy",
                             "composerSize": "roomy"})
            m = p.evaluate(MEAS)
            print(f"MEASURE {w} roomy " + json.dumps(m), flush=True)
            check(f"{w} roomy look: mic + Send fully on-screen, overflow 0",
                  m["sendRight"] <= w - 4 and m["micRight"] <= w - 4
                  and m["overflow"] <= 1, str(m))
            # Accessibility mode never shrinks targets; one row height.
            p.evaluate(SET, RESET)
            p.evaluate(SET, {"accessibilityMode": True})
            m = p.evaluate(MEAS)
            print(f"MEASURE {w} a11y " + json.dumps(m), flush=True)
            if w < 500:
                check(f"{w} a11y phone: no visible button under 40px, composer 44/40",
                      m["minBtnH"] >= 40 and m["sendRight"] <= w - 4, str(m))
            else:
                check(f"{w} a11y desktop/tablet: composer row one height (40)",
                      m["ctrlH"] == [40], str(m))
            # Design page at the largest look: nothing clipped sideways.
            p.evaluate(SET, RESET)
            p.evaluate(SET, {"fontSize": 20, "uiScale": 1.5,
                             "density": "roomy", "accessibilityMode": True})
            f29.open_tool(p, "settings.models"); p.wait_for_timeout(500)
            p.locator('[data-cat="appearance"]').first.click()
            p.wait_for_timeout(1800)
            clip = p.evaluate(CLIP)
            audit = p.evaluate(f29.AUDIT)
            if clip:
                print("CLIPCHAIN", p.evaluate("""() => { let e =
                  document.querySelector('[data-theme-preset]'); const out = [];
                  while (e && out.length < 10) { const r = e.getBoundingClientRect();
                    out.push((e.className || e.tagName).toString().slice(0, 32)
                      + ':' + Math.round(r.x) + '+' + Math.round(r.width));
                    e = e.parentElement; } return out; }"""), flush=True)
            print(f"DESIGN {w} clip={clip} contrast={audit['lowContrast'][:3]}",
                  flush=True)
            check(f"{w} design largest look: no clipped control, contrast clean",
                  clip == [] and audit["lowContrast"] == [], str(clip))
            p.evaluate(SET, RESET)
            ctx.close()
        browser.close()
    real = [e for e in errors if "localStorage" not in e]
    check("zero page errors", not real, "; ".join(real[:3]))
    failed = [c for c in CHECKS if not c[1]]
    print(f"\n{len(CHECKS) - len(failed)}/{len(CHECKS)} PASS")
    return 1 if failed else 0

if __name__ == "__main__":
    harness.run = run
    harness.main()
