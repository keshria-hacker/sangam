"""P51B13-C probe: premium design measured + logo presence.

Owner decision: 1st/current detailed logo, inner mark enlarged.
This probe measures the in-app surfaces the icon ladder cannot:
rendered logo boxes (sidebar/mobile/welcome), composer/message
shared edge vs the reference specs (docs/planning/fix13), Send/mic
presence and size, overflow/CLS at default and extreme looks, and
the manifest icons a browser/PWA taskbar actually receives.
Run: TMPDIR=/tmp/p51b13c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b13_c_ui.py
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
GEO = """() => { const q = s => document.querySelector(s);
  const box = s => { const e = q(s); if (!e || !e.checkVisibility())
    return null; const b = e.getBoundingClientRect();
    return [Math.round(b.left), Math.round(b.right),
      Math.round(b.top), Math.round(b.bottom)]; };
  const composer = q('#composer') || q('.composer');
  return { vw: innerWidth, vh: innerHeight,
    overflow: document.documentElement.scrollWidth - innerWidth,
    sidebarLogo: box('.sidebar-logo-mark'), mobileLogo: box('.mobile-logo-mark'),
    welcomeLogo: box('.welcome-logo-mark'),
    composer: composer ? (() => { const b = composer.getBoundingClientRect();
      return [Math.round(b.left), Math.round(b.right), Math.round(b.top),
              Math.round(b.bottom)]; })() : null,
    messages: box('#messages'), send: box('#sendBtn'), mic: box('#micBtn'),
    input: box('#messageInput') || box('textarea'),
    logoFilter: (() => { const e = q('.sidebar-logo-mark .app-logo');
      return e ? getComputedStyle(e).filter : null; })(),
    cls: Math.round((window.__cls || 0) * 1000) / 1000 }; }"""
MANIFEST = """async () => { const r = await fetch('manifest.json');
  const m = await r.json(); const out = [];
  for (const icon of m.icons) { const ir = await fetch(icon.src);
    out.push({src: icon.src, sizes: icon.sizes, purpose: icon.purpose,
              status: ir.status, bytes: (await ir.arrayBuffer()).byteLength}); }
  const fav = [...document.querySelectorAll('link[rel="icon"]')]
    .map(e => e.getAttribute('href') + '|' + (e.getAttribute('media') || ''));
  return {icons: out, favicons: fav}; }"""

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p51b13cprobe", "password": "Probe-Test-Password-123"})
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h in [(1280, 900), (390, 844), (320, 700)]:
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
            f29.login(p, furl, "p51b13cprobe"); p.wait_for_timeout(1800)
            p.evaluate(SET, {"theme": "light", "uiScale": 1, "fontSize": 14,
                             "accessibilityMode": False,
                             "density": "comfortable"})
            p.evaluate("() => { window.__cls = 0; }")
            p.wait_for_timeout(700)
            m = p.evaluate(GEO)
            print(f"MEASURE {w}x{h} default " + json.dumps(m), flush=True)
            logo = m["sidebarLogo"] if w >= 900 else m["mobileLogo"]
            check(f"{w} logo mark box present >=32px, overflow 0, "
                  "Send+mic visible on-screen",
                  logo is not None and logo[1] - logo[0] >= 32
                  and m["overflow"] <= 1 and m["send"] is not None
                  and m["mic"] is not None and m["send"][1] <= w
                  and m["send"][3] <= h, str(m))
            if w == 1280:
                man = p.evaluate(MANIFEST)
                print("MEASURE manifest " + json.dumps(man), flush=True)
                check("manifest icons all fetch 200 with bytes",
                      all(i["status"] == 200 and i["bytes"] > 1000
                          for i in man["icons"]), str(man))
                check("manifest has a 512 any-purpose icon (PWA taskbar)",
                      any(i["sizes"] == "512x512" and i["purpose"] == "any"
                          for i in man["icons"]), str(man))
                # Extreme looks: largest type/scale + dark, then smallest.
                for name, kv in [
                        ("largest-dark", {"theme": "dark", "uiScale": 1.5,
                                          "fontSize": 20,
                                          "accessibilityMode": True}),
                        ("smallest-oled", {"theme": "oled", "uiScale": 0.9,
                                           "fontSize": 11,
                                           "accessibilityMode": False}),
                        ("contrast", {"theme": "contrast", "uiScale": 1,
                                      "fontSize": 14})]:
                    p.evaluate(SET, kv); p.wait_for_timeout(400)
                    m = p.evaluate(GEO)
                    print(f"MEASURE 1280 {name} " + json.dumps(m),
                          flush=True)
                    check(f"1280 {name}: overflow 0, Send on-screen, "
                          "logo filter set",
                          m["overflow"] <= 1 and m["send"] is not None
                          and m["send"][1] <= 1280
                          and bool(m["logoFilter"]), str(m))
                p.evaluate(SET, {"theme": "light", "uiScale": 1,
                                 "fontSize": 14,
                                 "accessibilityMode": False})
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
