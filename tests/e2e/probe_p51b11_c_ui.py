"""P51B11-C probe: top banners, RTL panel divider, whole-look escape.

Before (measured, real backend + Chromium): an announcement banner
sat in flow before the 100dvh shell, so the shell bottom was 937 on
a 900px screen and Send's bottom 871 on an 844px phone (offline
banner and phone top-bar drift pushed it further); the banner
dismiss target was 23x18. In Urdu/Arabic the side-panel divider
drag ran backwards on both panel sides (mouse +80px moved the
divider -80px; ArrowRight moved it left). chatDirection escaped
the whole look (Paper read Current with messages flipped RTL) and
Reset design left the announcement banner behind.
Run: TMPDIR=/dev/shm/p51b11c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b11_c_ui.py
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
GET = """async (keys) => { const s = await import('/js/shared/settings_store.js');
  return Object.fromEntries(keys.map(k => [k, s.getSetting(k)])); }"""
PICK = """async (code) => { const s = await import('/js/shared/settings_store.js');
  s.setSetting('language', code);
  const i = await import('/js/shared/i18n.js'); i.setLang(code);
  await new Promise(r => setTimeout(r, 1100)); return true; }"""
GEO = """() => { const r = e => e && e.getBoundingClientRect();
  const q = s => document.querySelector(s);
  const box = s => { const e = q(s); if (!e || !e.checkVisibility()) return null;
    const b = r(e); return [Math.round(b.left), Math.round(b.right),
      Math.round(b.top), Math.round(b.bottom)]; };
  const btn = q('#announcementBanner button');
  return { vw: innerWidth, vh: innerHeight, dir: document.documentElement.dir,
    overflow: document.documentElement.scrollWidth - innerWidth,
    docH: document.documentElement.scrollHeight,
    shell: box('.app-shell'), banner: box('#announcementBanner'),
    offline: box('#offlineBanner'), topbar: box('.mobile-topbar'),
    send: box('#sendBtn'), mic: box('#micBtn'),
    divider: box('#panelDivider'),
    bannerBtn: btn ? [Math.round(r(btn).width), Math.round(r(btn).height)] : null,
    bodyFont: parseFloat(getComputedStyle(document.body).fontSize),
    cls: Math.round((window.__cls || 0) * 1000) / 1000 }; }"""

def drag_divider(p, dx=80):
    g = p.evaluate(GEO)
    cx = (g["divider"][0] + g["divider"][1]) // 2
    p.mouse.move(cx, 450); p.mouse.down()
    p.mouse.move(cx + dx, 450, steps=6); p.mouse.up()
    p.wait_for_timeout(600)
    return g, p.evaluate(GEO)

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p51b11cprobe", "password": "Probe-Test-Password-123"})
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
            f29.login(p, furl, "p51b11cprobe"); p.wait_for_timeout(2000)
            p.evaluate(PICK, "en")
            p.evaluate(SET, {"announcementBanner": "", "chatDirection": "auto",
                             "panelSide": "right", "panelWidth": 50,
                             "uiScale": 1, "fontSize": 14,
                             "accessibilityMode": False})
            # Steady-state CLS: the shared probe user's settings
            # repaint on login (fresh-user 320 load CLS measured 0);
            # zero after settle and prove nothing keeps shifting.
            p.evaluate("() => { window.__cls = 0; }")
            p.wait_for_timeout(800)
            m = p.evaluate(GEO)
            print(f"MEASURE {w} default " + json.dumps(m), flush=True)
            check(f"{w} default held: shell fills screen, Send on-screen, "
                  "overflow 0, CLS<=0.05",
                  m["shell"][3] == h and m["send"][3] <= h
                  and m["send"][1] <= w - 4 and m["overflow"] <= 1
                  and m["cls"] <= 0.05, str(m))
            # Announcement banner: shell shrinks, composer stays.
            p.evaluate(SET, {"announcementBanner":
                             "Big warning banner text that is quite long "
                             "for a phone screen yes",
                             "announcementBannerType": "warning"})
            m = p.evaluate(GEO)
            print(f"MEASURE {w} banner " + json.dumps(m), flush=True)
            floor = 44 if w < 500 else 40
            check(f"{w} banner: shell bottom = screen, Send/mic on-screen, "
                  f"dismiss >={floor}px",
                  m["banner"] is not None and m["shell"][3] == h
                  and m["send"][3] <= h and m["mic"][3] <= h
                  and m["bannerBtn"][0] >= floor
                  and m["bannerBtn"][1] >= floor
                  and m["overflow"] <= 1, str(m))
            audit = p.evaluate(f29.AUDIT)
            check(f"{w} banner contrast clean, overflow 0",
                  audit["lowContrast"] == [] and m["overflow"] <= 1,
                  str(audit["lowContrast"][:2]))
            p.evaluate("() => { document.querySelector('#offlineBanner')"
                       ".hidden = false; }")
            p.wait_for_timeout(400); m = p.evaluate(GEO)
            check(f"{w} banner+offline: shell bottom = screen, Send on-screen",
                  m["offline"] is not None and m["shell"][3] == h
                  and m["send"][3] <= h, str(m))
            p.evaluate("() => { document.querySelector('#offlineBanner')"
                       ".hidden = true; }")
            p.evaluate(SET, {"announcementBanner": ""})
            m = p.evaluate(GEO)
            check(f"{w} banner cleared: shell back to full screen",
                  m["banner"] is None and m["shell"][3] == h
                  and m["shell"][2] == (m["topbar"][3] if m["topbar"] else 0),
                  str(m))
            if w == 390:
                p.evaluate(SET, {"uiScale": 1.5, "fontSize": 20,
                                 "accessibilityMode": True})
                m = p.evaluate(GEO)
                print(f"MEASURE {w} type-extreme " + json.dumps(m), flush=True)
                check("390 type extreme: shell bottom = screen, Send on-screen",
                      m["shell"][3] == h and m["send"][3] <= h
                      and m["overflow"] <= 1, str(m))
                p.evaluate(SET, {"uiScale": 1, "fontSize": 14,
                                 "accessibilityMode": False})
            if w == 1280:
                # Split view: Files beside chat.
                base.show(p, "knowledge.files", 1500)
                p.locator("#mainTab").click(); p.wait_for_timeout(600)
                p.locator("#tab-tool-knowledge").click(button="right")
                p.wait_for_timeout(600)
                p.get_by_role("menuitem",
                              name="Show beside current tab").click()
                p.wait_for_timeout(900)
                g0, g1 = drag_divider(p)
                print(f"MEASURE LTR divider {g0['divider']} -> {g1['divider']}",
                      flush=True)
                check("1280 LTR divider drag +80 follows the mouse",
                      abs((g1["divider"][0] - g0["divider"][0]) - 80) <= 3,
                      f"{g0['divider']} -> {g1['divider']}")
                p.evaluate(SET, {"panelWidth": 50}); p.wait_for_timeout(500)
                p.evaluate(PICK, "ur"); p.wait_for_timeout(400)
                g0, g1 = drag_divider(p)
                print(f"MEASURE RTL right divider {g0['divider']} -> "
                      f"{g1['divider']}", flush=True)
                check("1280 RTL panelSide=right divider drag +80 follows mouse",
                      g1["dir"] == "rtl"
                      and abs((g1["divider"][0] - g0["divider"][0]) - 80) <= 3,
                      f"{g0['divider']} -> {g1['divider']}")
                p.evaluate(SET, {"panelWidth": 50}); p.wait_for_timeout(500)
                g0 = p.evaluate(GEO)
                p.evaluate("() => document.querySelector('#panelDivider')"
                           ".focus()")
                p.keyboard.press("ArrowRight"); p.wait_for_timeout(500)
                g1 = p.evaluate(GEO)
                check("1280 RTL ArrowRight moves divider right",
                      g1["divider"][0] > g0["divider"][0],
                      f"{g0['divider']} -> {g1['divider']}")
                p.evaluate(SET, {"panelWidth": 50, "panelSide": "left"})
                p.wait_for_timeout(600)
                g0, g1 = drag_divider(p)
                print(f"MEASURE RTL left divider {g0['divider']} -> "
                      f"{g1['divider']}", flush=True)
                check("1280 RTL panelSide=left divider drag +80 follows mouse",
                      abs((g1["divider"][0] - g0["divider"][0]) - 80) <= 3,
                      f"{g0['divider']} -> {g1['divider']}")
                p.evaluate(SET, {"panelWidth": 50, "panelSide": "right"})
                p.evaluate(PICK, "en"); p.wait_for_timeout(500)
                # Whole look: chatDirection + banner vs Paper/reset.
                p.evaluate(SET, {"chatDirection": "rtl",
                                 "announcementBanner": "Hello banner",
                                 "announcementBannerType": "warning"})
                f29.open_tool(p, "settings.models"); p.wait_for_timeout(800)
                p.locator('[data-cat="appearance"]').first.click()
                p.wait_for_timeout(1400)
                pressed = p.evaluate(
                    "() => document.querySelector("
                    "'[data-theme-preset=\"paper-light\"]')"
                    "?.getAttribute('aria-pressed')")
                check("Paper not Current while message direction is flipped",
                      pressed == "false", str(pressed))
                p.evaluate("() => { const c = document.querySelector("
                           "'[data-theme-preset=\"paper-light\"]');"
                           " c.scrollIntoView(); c.click(); }")
                p.wait_for_timeout(1400)
                vals = p.evaluate(GET, ["chatDirection", "announcementBanner"])
                pressed = p.evaluate(
                    "() => document.querySelector("
                    "'[data-theme-preset=\"paper-light\"]')"
                    "?.getAttribute('aria-pressed')")
                check("Paper preset restores message direction, reads Current; "
                      "banner words kept (user's own, like placeholder)",
                      vals == {"chatDirection": "auto",
                               "announcementBanner": "Hello banner"}
                      and pressed == "true", f"{vals} pressed={pressed}")
                p.evaluate("() => { const b = document.querySelector("
                           "'[data-appearance-reset-all]');"
                           " b.scrollIntoView(); b.click(); }")
                p.wait_for_timeout(900)
                p.locator("[data-confirm-ok]").click()
                p.wait_for_timeout(1200)
                vals = p.evaluate(GET, ["announcementBanner",
                                        "announcementBannerType",
                                        "chatDirection", "theme"])
                m = p.evaluate(GEO)
                check("Reset design clears banner + direction, shell full",
                      vals == {"announcementBanner": "",
                               "announcementBannerType": "info",
                               "chatDirection": "auto", "theme": "light"}
                      and m["banner"] is None and m["shell"][3] == h,
                      f"{vals} {m['shell']}")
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
