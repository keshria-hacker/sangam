"""P51B12-C probe: fixed toast/drawer vs real chrome height.

Before (measured, real backend + Chromium): toast and the phone
drawer used fixed top offsets (60/112px, 52px) that assume default
chrome. An announcement/offline banner or the largest type look
moves the tab strip down, so the toast landed on the tab strip /
banner and the drawer header slid under the phone top bar.
Run: TMPDIR=/tmp/p51b12c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b12_c_ui.py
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
TOAST = """async (title) => { const t = await import('/js/shared/toast.js');
  t.showToast({type: 'info', title, message: 'Measured toast.',
               duration: 30000});
  await new Promise(r => setTimeout(r, 450)); return true; }"""
GEO = """() => { const q = s => document.querySelector(s);
  const box = s => { const e = q(s); if (!e || !e.checkVisibility())
    return null; const b = e.getBoundingClientRect();
    return [Math.round(b.left), Math.round(b.right),
      Math.round(b.top), Math.round(b.bottom)]; };
  return { vw: innerWidth, vh: innerHeight,
    overflow: document.documentElement.scrollWidth - innerWidth,
    shell: box('.app-shell'), banner: box('#announcementBanner'),
    offline: box('#offlineBanner'), topbar: box('.mobile-topbar'),
    tabstrip: box('#tabStrip'), toast: box('#toastContainer .toast'),
    sidebar: box('#sidebar'), drawerClose: box('#sidebarDrawerClose'),
    send: box('#sendBtn'), mic: box('#micBtn'),
    modelBtn: box('#modelSelectorBtn'), modelMenu: box('#modelDropdown'),
    ctrlH: [...new Set([...document.querySelectorAll(
      '.composer-controls > *')].filter(e =>
      e.getBoundingClientRect().width > 0).map(e =>
      Math.round(e.getBoundingClientRect().height)))],
    bodyFont: parseFloat(getComputedStyle(document.body).fontSize),
    cls: Math.round((window.__cls || 0) * 1000) / 1000 }; }"""

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p51b12cprobe", "password": "Probe-Test-Password-123"})
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h in [(1280, 900), (390, 844), (320, 700), (844, 390)]:
            ctx = browser.new_context(
                viewport={"width": w, "height": h},
                has_touch=w < 900, is_mobile=w < 500,
                service_workers="block")
            ctx.add_init_script(
                f"localStorage.setItem('sangam-api-base',"
                f"{json.dumps(burl + '/api')});")
            ctx.add_init_script(base.CLS_INIT)
            p = ctx.new_page(); p.set_default_timeout(15000)
            p.on("pageerror", lambda e: errors.append(str(e)))
            f29.login(p, furl, "p51b12cprobe"); p.wait_for_timeout(1800)
            p.evaluate(SET, {"announcementBanner": "", "uiScale": 1,
                             "fontSize": 14, "accessibilityMode": False,
                             "theme": "light", "density": "comfortable"})
            p.evaluate("() => { window.__cls = 0; }")
            p.wait_for_timeout(700)
            p.evaluate(TOAST, f"Default {w}")
            m = p.evaluate(GEO)
            print(f"MEASURE {w}x{h} default " + json.dumps(m), flush=True)
            check(f"{w} default held: shell fills screen, toast below "
                  "tab strip, Send on-screen, overflow 0, CLS<=0.05",
                  m["shell"][3] == h and m["toast"] is not None
                  and m["toast"][2] >= m["tabstrip"][3]
                  and m["send"][3] <= h and m["send"][1] <= w - 4
                  and m["overflow"] <= 1 and m["cls"] <= 0.05, str(m))
            if w == 1280:
                # Seam-corrupted CSS had dropped the composer axis
                # rule; the model menu must anchor to its button.
                p.locator("#modelSelectorBtn").click()
                p.wait_for_timeout(700)
                m = p.evaluate(GEO)
                print(f"MEASURE {w} model menu " + json.dumps(m),
                      flush=True)
                check("1280 model menu left = button left",
                      abs(m["modelMenu"][0] - m["modelBtn"][0]) <= 2,
                      f"btn={m['modelBtn']} menu={m['modelMenu']}")
                p.keyboard.press("Escape"); p.wait_for_timeout(300)
            # Banner: toast must follow the chrome down, not cover it.
            p.evaluate(SET, {"announcementBanner":
                             "Big warning banner text that is quite long "
                             "for a phone screen yes",
                             "announcementBannerType": "warning"})
            p.evaluate(TOAST, f"Banner {w}")
            m = p.evaluate(GEO)
            print(f"MEASURE {w}x{h} banner " + json.dumps(m), flush=True)
            check(f"{w} banner: toast below tab strip, shell bottom = "
                  "screen, Send/mic on-screen",
                  m["banner"] is not None and m["shell"][3] == h
                  and m["toast"][2] >= m["tabstrip"][3]
                  and m["send"][3] <= h and m["mic"][3] <= h
                  and m["overflow"] <= 1, str(m))
            audit = p.evaluate(f29.AUDIT)
            check(f"{w} banner contrast clean, overflow 0",
                  audit["lowContrast"] == [] and m["overflow"] <= 1,
                  str(audit["lowContrast"][:2]))
            # Banner + offline banner stacked.
            p.evaluate("() => { document.querySelector('#offlineBanner')"
                       ".hidden = false; }")
            p.wait_for_timeout(500)
            p.evaluate(TOAST, f"Stacked {w}")
            m = p.evaluate(GEO)
            print(f"MEASURE {w}x{h} banner+offline " + json.dumps(m),
                  flush=True)
            check(f"{w} banner+offline: toast below tab strip, "
                  "Send on-screen",
                  m["offline"] is not None and m["shell"][3] == h
                  and m["toast"][2] >= m["tabstrip"][3]
                  and m["send"][3] <= h, str(m))
            if w < 900:
                # Drawer open under stacked banners: its top is the
                # shell top, header fully below the top bar.
                p.locator("#mobileSidebarToggle").click()
                p.wait_for_timeout(700)
                m = p.evaluate(GEO)
                print(f"MEASURE {w}x{h} drawer " + json.dumps(m),
                      flush=True)
                check(f"{w} drawer: top = shell top, close button "
                      "below top bar and on-screen",
                      m["sidebar"][2] == m["shell"][2]
                      and m["drawerClose"][2] >= m["topbar"][3]
                      and m["drawerClose"][0] >= 0
                      and m["drawerClose"][1] <= w, str(m))
                p.evaluate("() => document.querySelector('#sidebarDrawerClose').click()")
                p.wait_for_timeout(600)
            p.evaluate("() => { document.querySelector('#offlineBanner')"
                       ".hidden = true; }")
            p.evaluate(SET, {"announcementBanner": ""})
            # Largest type look: chrome grows, fixed offsets must too.
            p.evaluate(SET, {"uiScale": 1.5, "fontSize": 20,
                             "accessibilityMode": True})
            p.evaluate(TOAST, f"Largest {w}")
            m = p.evaluate(GEO)
            print(f"MEASURE {w}x{h} largest " + json.dumps(m), flush=True)
            check(f"{w} largest look: toast below tab strip, shell "
                  "bottom = screen, Send on-screen, overflow 0",
                  m["shell"][3] == h
                  and m["toast"][2] >= m["tabstrip"][3]
                  and m["send"][3] <= h and m["overflow"] <= 1, str(m))
            if w == 1280:
                check("1280 accessibility composer row one height (40)",
                      m["ctrlH"] == [40], str(m["ctrlH"]))
            if w < 900:
                p.locator("#mobileSidebarToggle").click()
                p.wait_for_timeout(700)
                m = p.evaluate(GEO)
                print(f"MEASURE {w}x{h} largest drawer " + json.dumps(m),
                      flush=True)
                check(f"{w} largest drawer: top = shell top, close "
                      "below top bar",
                      m["sidebar"][2] == m["shell"][2]
                      and m["drawerClose"][2] >= m["topbar"][3], str(m))
                p.evaluate("() => document.querySelector('#sidebarDrawerClose').click()")
                p.wait_for_timeout(600)
            p.evaluate(SET, {"uiScale": 1, "fontSize": 14,
                             "accessibilityMode": False})
            m = p.evaluate(GEO)
            check(f"{w} restored: shell full height, toast below tabs",
                  m["shell"][3] == h and m["shell"][2]
                  == (m["topbar"][3] if m["topbar"] else 0)
                  and m["toast"][2] >= m["tabstrip"][3], str(m))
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
