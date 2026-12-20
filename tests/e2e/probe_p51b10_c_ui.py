"""P51B10-C probe: RTL mirror, language-lag, 320px row, measured.

Before: picking Hindi/Urdu left the composer placeholder in English
(and picking English back left it in Hindi/Urdu) until the next
settings change — the pack loads async and applyI18n cannot repaint
the JS-set placeholder. RTL phone drawer slid from the left while
its toggle sat on the right and the desktop sidebar sat on the
right; the RTL model menu hung left-anchored (menu right=827 vs
button right=886 at 1280px); the sidebar divider/resize handle sat
on the outer screen edge; toasts stayed over the RTL sidebar; the
resize drag/arrow keys widened the wrong way in RTL.
Run: TMPDIR=/dev/shm/p51b10c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b10_c_ui.py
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
  await new Promise(r => setTimeout(r, 650)); return true; }"""
PICK = """async (code) => { const s = await import('/js/shared/settings_store.js');
  s.setSetting('language', code);
  const i = await import('/js/shared/i18n.js'); i.setLang(code);
  await new Promise(r => setTimeout(r, 1100)); return true; }"""
RESET = {"fontSize": 14, "uiScale": 1, "density": "comfortable",
         "composerSize": "compact", "composerDensity": "comfortable",
         "accessibilityMode": False, "letterSpacing": "normal"}
MEAS = """() => { const r = e => e && e.getBoundingClientRect();
  const q = s => document.querySelector(s);
  const ctrls = [...document.querySelectorAll('.composer-controls > *')]
    .filter(e => e.checkVisibility() && r(e).width > 0);
  return { sendRight: Math.round(r(q('#sendBtn')).right),
    micRight: Math.round(r(q('#micBtn')).right),
    ctrlH: [...new Set(ctrls.map(e => Math.round(r(e).height)))],
    sidebar: [Math.round(r(q('#sidebar')).left),
              Math.round(r(q('#sidebar')).right)],
    borderL: getComputedStyle(q('#sidebar')).borderLeftWidth,
    borderR: getComputedStyle(q('#sidebar')).borderRightWidth,
    resizeLeft: q('#sidebarResize')
      ? Math.round(r(q('#sidebarResize')).left) : null,
    toastLeft: Math.round(r(q('.toast-container')).left),
    toastRight: Math.round(r(q('.toast-container')).right),
    ph: q('#messageInput').placeholder,
    dir: document.documentElement.dir,
    bodyFont: parseFloat(getComputedStyle(document.body).fontSize),
    overflow: document.documentElement.scrollWidth - innerWidth,
    cls: Math.round((window.__cls || 0) * 1000) / 1000 }; }"""
RECT = """s => { const e = document.querySelector(s); if (!e) return null;
  const r = e.getBoundingClientRect();
  return [Math.round(r.left), Math.round(r.right)]; }"""

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p51b10cprobe", "password": "Probe-Test-Password-123"})
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h in [(1280, 900), (390, 844), (320, 700)]:
            ctx = browser.new_context(
                viewport={"width": w, "height": h},
                has_touch=w < 500, is_mobile=w < 500, service_workers="block")
            ctx.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});")
            ctx.add_init_script(base.CLS_INIT)
            p = ctx.new_page(); p.set_default_timeout(15000)
            p.on("pageerror", lambda e: errors.append(str(e)))
            f29.login(p, furl, "p51b10cprobe"); p.wait_for_timeout(1000)
            p.evaluate(PICK, "en"); p.evaluate(SET, RESET)
            m = p.evaluate(MEAS)
            print(f"MEASURE {w} default " + json.dumps(m), flush=True)
            check(f"{w} default held: send on-screen, overflow 0, body 14px, CLS<=0.05",
                  m["sendRight"] <= w - 4 and m["overflow"] <= 1
                  and m["bodyFont"] == 14 and m["cls"] <= 0.05, str(m))
            if w == 320:
                # Deliberate small-phone floor: 40px icons centred in
                # the 44px pill row (centres measured equal).
                check("320 composer deliberate 44/40 row, mic+Send fit",
                      m["ctrlH"] == [44, 40] and m["sendRight"] <= 316
                      and m["micRight"] <= 316, str(m))
            # Language pick repaints the JS-set placeholder at once.
            p.evaluate(PICK, "hi"); m = p.evaluate(MEAS)
            check(f"{w} Hindi pick: placeholder Hindi, not lagging English",
                  "संगम" in m["ph"] and m["dir"] == "ltr", m["ph"])
            p.evaluate(PICK, "ur"); m = p.evaluate(MEAS)
            print(f"MEASURE {w} urdu " + json.dumps(m), flush=True)
            check(f"{w} Urdu pick: placeholder Urdu + dir rtl",
                  "سنگم" in m["ph"] and m["dir"] == "rtl", m["ph"])
            audit = p.evaluate(f29.AUDIT)
            check(f"{w} RTL chat: overflow 0, contrast clean",
                  m["overflow"] <= 1 and audit["lowContrast"] == [],
                  str(audit["lowContrast"][:2]))
            if w == 1280:
                check("1280 RTL sidebar right, divider on inner (left) edge",
                      m["sidebar"] == [1000, 1280] and m["borderL"] == "1px"
                      and m["borderR"] == "0px"
                      and abs(m["resizeLeft"] - 1000) <= 2, str(m))
                check("1280 RTL toast mirrors to the left, off the sidebar",
                      m["toastLeft"] == 14, str(m))
                btn = p.evaluate(RECT, ".model-selector-btn")
                p.locator(".model-selector-btn").first.click()
                p.wait_for_timeout(700)
                menu = p.evaluate(RECT, ".model-dropdown")
                print(f"MEASURE rtl model btn={btn} menu={menu}", flush=True)
                check("1280 RTL model menu right edge = button right edge",
                      abs(menu[1] - btn[1]) <= 2 and menu[0] >= 0,
                      f"btn={btn} menu={menu}")
                p.keyboard.press("Escape"); p.wait_for_timeout(300)
                # Dragging the inner edge left widens in RTL.
                p.mouse.move(1005, 450); p.mouse.down()
                p.mouse.move(965, 450, steps=5); p.mouse.up()
                p.wait_for_timeout(500); m = p.evaluate(MEAS)
                print(f"MEASURE rtl sidebar after drag {m['sidebar']}", flush=True)
                check("1280 RTL resize drag left widens 280->320",
                      m["sidebar"] == [960, 1280], str(m["sidebar"]))
                p.evaluate(SET, {"sidebarWidth": 280}); p.wait_for_timeout(400)
            if w == 390:
                check("390 RTL drawer closed off the right edge",
                      m["sidebar"][0] >= 390, str(m["sidebar"]))
                p.evaluate("() => document.querySelector('#mobileSidebarToggle')?.click()")
                p.wait_for_timeout(700); m = p.evaluate(MEAS)
                print(f"MEASURE 390 rtl drawer open {m['sidebar']}", flush=True)
                check("390 RTL drawer opens from the right (110..390)",
                      m["sidebar"] == [110, 390], str(m["sidebar"]))
                p.keyboard.press("Escape"); p.wait_for_timeout(500)
            p.evaluate(PICK, "en"); m = p.evaluate(MEAS)
            check(f"{w} English pick back: placeholder English, dir ltr",
                  m["ph"].startswith("Message") and m["dir"] == "ltr", m["ph"])
            if w == 1280:
                btn = p.evaluate(RECT, ".model-selector-btn")
                p.locator(".model-selector-btn").first.click()
                p.wait_for_timeout(700)
                menu = p.evaluate(RECT, ".model-dropdown")
                check("1280 LTR held: model menu left = button left, toast right",
                      abs(menu[0] - btn[0]) <= 2 and m["toastRight"] == 1264,
                      f"btn={btn} menu={menu} toastRight={m['toastRight']}")
                p.keyboard.press("Escape"); p.wait_for_timeout(300)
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
