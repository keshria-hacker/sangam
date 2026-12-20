"""P51B14-C probe: measured premium design audit.

Fold widths (280/300), phone/desktop, extreme + all-buttons looks,
contrast in every theme, settings screen, logo/taskbar surfaces held.
Run: TMPDIR=/tmp/p51b14c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b14_c_ui.py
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

AUDIT = r"""() => {
 const q = s => document.querySelector(s);
 const vis = e => e && e.checkVisibility({checkOpacity:true,checkVisibilityCSS:true}) &&
   e.getBoundingClientRect().width > 0;
 const box = s => { const e = q(s); if (!vis(e)) return null;
   const r = e.getBoundingClientRect();
   return [Math.round(r.left), Math.round(r.right), Math.round(r.top),
     Math.round(r.bottom), Math.round(r.width), Math.round(r.height)]; };
 const off = [];
 for (const e of document.querySelectorAll(
     '#composer button, #composer input, .tab-strip button')) {
   if (!vis(e)) continue; const r = e.getBoundingClientRect();
   if (r.right > innerWidth + 1 || r.left < -1)
     off.push([e.id || e.getAttribute('aria-label') || (e.className+'|'+(e.textContent||'').trim().slice(0,20)),
       Math.round(r.left), Math.round(r.right)]);
 }
 const probeEl = document.createElement('div');
 probeEl.style.display = 'none'; document.body.appendChild(probeEl);
 const parse = c => { const m = String(c).match(/[\d.]+/g);
   return m ? m.map(Number) : null; };
 const tok = n => { probeEl.style.color = '';
   probeEl.style.color = `var(${n})`;
   return parse(getComputedStyle(probeEl).color); };
 const lum = rgb => { const f = v => { v /= 255;
     return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
   return 0.2126 * f(rgb[0]) + 0.7152 * f(rgb[1]) + 0.0722 * f(rgb[2]); };
 const comp = (fg, bg) => { const a = fg.length > 3 ? fg[3] : 1;
   return [0, 1, 2].map(i => fg[i] * a + bg[i] * (1 - a)); };
 const ratio = (fg, bg) => { if (!fg || !bg) return null;
   const l1 = lum(comp(fg, bg)), l2 = lum(bg);
   return Math.round((Math.max(l1, l2) + 0.05) /
     (Math.min(l1, l2) + 0.05) * 100) / 100; };
 const bgBase = tok('--bg-base'), bgSurf = tok('--bg-surface');
 const pairs = {};
 for (const [n, fg, bg] of [
   ['text1', tok('--text-primary'), bgBase],
   ['text2', tok('--text-secondary'), bgBase],
   ['text3', tok('--text-tertiary'), bgSurf],
   ['accent', tok('--accent'), bgBase],
   ['onAccent', tok('--on-accent'), tok('--accent')],
   ['danger', tok('--danger'), bgBase],
   ['success', tok('--success'), bgBase],
   ['warning', tok('--warning'), bgBase],
   ['info', tok('--info'), bgBase],
   ['focus', tok('--focus-ring'), bgBase]])
   pairs[n] = ratio(fg, bg);
 const ta = q('#messageInput');
 if (ta) pairs.placeholder = ratio(
   parse(getComputedStyle(ta, '::placeholder').color), bgBase);
 const tiny = [];
 for (const e of document.querySelectorAll('.suggestion-card, .welcome-screen *')) {
   if (!vis(e) || e.children.length) continue;
   const t = (e.textContent || '').trim(); if (t.length < 3) continue;
   const fs = parseFloat(getComputedStyle(e).fontSize);
   if (fs < 10) tiny.push([t.slice(0, 20), fs]);
 }
 return { vw: innerWidth, vh: innerHeight,
   overflow: document.documentElement.scrollWidth - innerWidth,
   composer: box('#composer'), send: box('#sendBtn'), mic: box('#micBtn'),
   sidebarLogo: box('.sidebar-logo-mark'),
   mobileLogo: box('.mobile-logo-mark'),
   tabStrip: box('#tabStrip'), banner: box('#announcementBanner'),
   controls: [...document.querySelectorAll(
     '#composer .composer-controls > *')].filter(vis).map(e => {
       const r = e.getBoundingClientRect();
       return [e.id || e.className.toString().slice(0, 20),
         Math.round(r.left), Math.round(r.right), Math.round(r.top)]; }),
   off, pairs, tiny: tiny.slice(0, 6),
   cls: Math.round((window.__cls || 0) * 1000) / 1000 };
}"""

DEFAULT = {"theme": "light", "accentColor": "amber", "uiScale": 1,
  "fontSize": 14, "accessibilityMode": False, "density": "comfortable",
  "announcementBanner": "", "chatDirection": "auto",
  "chatBackground": "none", "sidebarWidth": 280,
  "widescreenMode": "default", "composerSize": "comfortable",
  "letterSpacing": "normal", "lineHeight": "comfortable"}
ALL_BUTTONS = {k: True for k in [
  "composerShowAttach", "composerShowSources", "composerShowMode",
  "composerShowTools", "composerShowTune", "composerShowBackground",
  "composerShowTemporary", "composerShowActivity",
  "composerShowTokenCounter"]}

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p51b14cprobe",
              "password": "Probe-Test-Password-123"})
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        ctx = browser.new_context(viewport={"width": 1280, "height": 900},
                                  service_workers="block")
        ctx.add_init_script(
            f"localStorage.setItem('sangam-api-base',"
            f"{json.dumps(burl + '/api')});")
        ctx.add_init_script(base.CLS_INIT)
        p = ctx.new_page(); p.set_default_timeout(15000)
        p.on("pageerror", lambda e: errors.append(str(e)))
        f29.login(p, furl, "p51b14cprobe"); p.wait_for_timeout(1500)
        p.evaluate(SET, DEFAULT)

        for w, h in [(1280, 900), (1024, 768), (768, 1024),
                     (390, 844), (320, 700), (300, 653), (280, 653),
                     (844, 390)]:
            p.set_viewport_size({"width": w, "height": h})
            p.wait_for_timeout(450)
            m = p.evaluate(AUDIT)
            print(f"MEASURE {w}x{h} " + json.dumps(m), flush=True)
            logo = m["sidebarLogo"] if w >= 901 else m["mobileLogo"]
            check(f"{w}x{h} overflow 0, Send+mic on-screen, logo held",
                  m["overflow"] <= 1 and not m["off"]
                  and m["send"] and m["send"][1] <= w
                  and m["send"][3] <= h and m["mic"]
                  and logo and logo[4] >= 32, str(m["off"]))

        # Contrast: every theme, weakest accents (teal light / amber dark).
        p.set_viewport_size({"width": 1280, "height": 900})
        for theme in ["light", "dark", "oled", "contrast"]:
            for accent in ["amber", "teal"]:
                p.evaluate(SET, {"theme": theme, "accentColor": accent})
                m = p.evaluate(AUDIT)
                print(f"CONTRAST {theme}/{accent} " +
                      json.dumps(m["pairs"]), flush=True)
                text = [v for k, v in m["pairs"].items() if k != "focus"]
                check(f"contrast {theme}/{accent} text>=4.5 focus>=3",
                      min(text) >= 4.5 and m["pairs"]["focus"] >= 3,
                      str(m["pairs"]))

        looks = [
          ("largest", {"theme": "dark", "uiScale": 1.5, "fontSize": 20,
            "accessibilityMode": True, "density": "roomy",
            "sidebarWidth": 420, "chatColumnWidth": 1600,
            "widescreenMode": "full", "composerSize": "roomy",
            "letterSpacing": "wider", "lineHeight": "extra"}),
          ("smallest", {"theme": "oled", "uiScale": 0.9, "fontSize": 11,
            "accessibilityMode": False, "density": "compact",
            "sidebarWidth": 220, "chatColumnWidth": 0,
            "widescreenMode": "narrow", "composerSize": "compact",
            "letterSpacing": "normal", "lineHeight": "compact"}),
          ("all-buttons", dict(DEFAULT, **ALL_BUTTONS)),
          ("banner-long", dict(DEFAULT, announcementBanner=(
            "A very long announcement that keeps going with important "
            "words for everyone using Sangam today and tomorrow"),
            announcementBannerType="warning")),
        ]
        for w, h in [(1280, 900), (390, 844), (320, 700)]:
            p.set_viewport_size({"width": w, "height": h})
            for name, kv in looks:
                p.evaluate(SET, kv); p.wait_for_timeout(300)
                m = p.evaluate(AUDIT)
                print(f"LOOK {w} {name} " + json.dumps(m), flush=True)
                check(f"{w} {name}: overflow 0, Send on-screen",
                      m["overflow"] <= 1 and not m["off"]
                      and m["send"] and m["send"][1] <= w
                      and m["send"][3] <= h, str(m["off"]))
            p.evaluate(SET, DEFAULT)
        # Settings screen, largest look, desktop.
        p.set_viewport_size({"width": 1280, "height": 900})
        p.evaluate(SET, looks[0][1])
        p.locator("#profileSection").click(); p.wait_for_timeout(500)
        p.locator("#preferencesBtn").click(); p.wait_for_timeout(1800)
        m = p.evaluate(AUDIT)
        print("SETTINGS1280-largest " + json.dumps(m), flush=True)
        check("settings largest: overflow 0, no clipped composer/tab btns",
              m["overflow"] <= 1 and not m["off"], str(m["off"]))
        browser.close()
    real = [e for e in errors if "localStorage" not in e]
    check("zero page errors", not real, "; ".join(real[:3]))
    failed = [c for c in CHECKS if not c[1]]
    print(f"\n{len(CHECKS) - len(failed)}/{len(CHECKS)} PASS")
    return 1 if failed else 0

if __name__ == "__main__":
    harness.run = run
    harness.main()
