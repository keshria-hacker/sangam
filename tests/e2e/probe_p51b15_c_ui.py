"""P51B15-C probe: measured design/customization, new surfaces.

Open menus/panels/drawer, touch floors, custom-token accent extremes,
whole-look extremes beyond B14, RTL/long words, text-spacing, focus,
CLS on switch, auth screen, logo boxes. Run:
TMPDIR=/dev/shm/p51b15c CB_SHOTS=/dev/shm/p51b15c \
  ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b15_c_ui.py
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
 const vis = e => e && e.checkVisibility({checkOpacity:true,checkVisibilityCSS:true}) &&
   e.getBoundingClientRect().width > 0 && e.getBoundingClientRect().height > 0;
 const name = e => e.id || e.getAttribute('aria-label') ||
   (e.className.toString().slice(0,24)+'|'+(e.textContent||'').trim().slice(0,24));
 const inter = [...document.querySelectorAll(
   'button,a[href],input,select,textarea,[role="button"],[role="tab"],summary')]
   .filter(e => vis(e) && !e.closest('[inert]'));
 const off = [], small24 = [], small40 = [];
 for (const e of inter) {
   const r = e.getBoundingClientRect();
   // Only flag horizontal clipping / fully offscreen vertically for
   // fixed chrome; scrolled-away list items are not defects.
   const cs = getComputedStyle(e);
   let fixed = false, n = e;
   while (n && n !== document.body) {
     if (['fixed','sticky'].includes(getComputedStyle(n).position)) { fixed = true; break; }
     n = n.parentElement;
   }
   let scrollX = false, scrollY = false; n = e.parentElement;
   while (n && n !== document.body) {
     const cs2 = getComputedStyle(n);
     if (['auto','scroll'].includes(cs2.overflowX) &&
         n.scrollWidth > n.clientWidth + 1) scrollX = true;
     if (['auto','scroll'].includes(cs2.overflowY) &&
         n.scrollHeight > n.clientHeight + 1) scrollY = true;
     n = n.parentElement;
   }
   if (((r.right > innerWidth + 1 || r.left < -1) && !scrollX) ||
       (fixed && !scrollY &&
        (r.bottom > innerHeight + 1 || r.top < -1)))
     off.push([name(e), Math.round(r.left), Math.round(r.right),
       Math.round(r.top), Math.round(r.bottom), fixed]);
   const lab0 = e.closest('label');
   const lr0 = lab0 ? lab0.getBoundingClientRect() : null;
   const effW = lr0 ? Math.max(r.width, lr0.width) : r.width;
   const effH = lr0 ? Math.max(r.height, lr0.height) : r.height;
   if (effW < 24 || effH < 24) {
     const lab = lab0;
     const lr = lr0;
     small24.push([name(e), e.tagName + ':' + (e.type || ''),
       Math.round(r.width), Math.round(r.height),
       lab ? [Math.round(lr.width), Math.round(lr.height),
              (lab.textContent || '').trim().slice(0, 30)] : null,
       e.getAttribute('aria-label')]);
   }
   if (innerWidth <= 600 && (r.width < 40 || r.height < 40) &&
       e.tagName === 'BUTTON')
     small40.push([name(e), Math.round(r.width), Math.round(r.height)]);
 }
 const box = s => { const e = document.querySelector(s); if (!vis(e)) return null;
   const r = e.getBoundingClientRect();
   return [Math.round(r.left), Math.round(r.right), Math.round(r.top),
     Math.round(r.bottom), Math.round(r.width), Math.round(r.height)]; };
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
 const bgBase = tok('--bg-base');
 const pairs = {
   text1: ratio(tok('--text-primary'), bgBase),
   accent: ratio(tok('--accent'), bgBase),
   onAccent: ratio(tok('--on-accent'), tok('--accent')),
   focus: ratio(tok('--focus-ring'), bgBase)};
 const send = document.querySelector('#sendBtn');
 const sendCs = send ? getComputedStyle(send) : null;
 return { vw: innerWidth, vh: innerHeight,
   overflow: document.documentElement.scrollWidth - innerWidth,
   composer: box('#composer'), send: box('#sendBtn'), mic: box('#micBtn'),
   sidebar: box('#sidebar'), tabStrip: box('#tabStrip'),
   more: box('#composerMore'), modelMenu: box('#modelDropdown'),
   profileMenu: box('#profilePopup') || box('.profile-popup'),
   notif: box('#notificationsPanel'),
   auth: box('#authScreen') || box('.auth-screen') || box('#welcomeScreen'),
   off: off.slice(0, 12), small24: small24.slice(0, 14),
   small40: small40.slice(0, 14), pairs,
   sendBg: sendCs && sendCs.backgroundColor, sendFg: sendCs && sendCs.color,
   cls: Math.round((window.__cls || 0) * 1000) / 1000 };
}"""

DEFAULT = {"theme": "light", "accentColor": "amber", "uiScale": 1,
  "fontSize": 14, "accessibilityMode": False, "density": "comfortable",
  "announcementBanner": "", "chatDirection": "auto",
  "chatBackground": "none", "sidebarWidth": 280,
  "widescreenMode": "default", "composerSize": "comfortable",
  "letterSpacing": "normal", "lineHeight": "comfortable",
  "customThemeTokens": "{}", "tabBarStyle": "transparent",
  "tabBarOpacity": 1, "composerTransparency": "solid",
  "composerTint": "none", "chatBubble": False,
  "assistantBubble": False, "cornerStyle": "soft",
  "fontFamily": "default", "messageSpacing": "comfortable"}
MAXLOOK = {"theme": "dark", "uiScale": 1.5, "fontSize": 20,
  "accessibilityMode": True, "density": "roomy", "sidebarWidth": 420,
  "chatColumnWidth": 1600, "widescreenMode": "full",
  "composerSize": "roomy", "composerDensity": "roomy",
  "composerRadius": "round", "composerTransparency": "clear",
  "composerTint": "accent", "cornerStyle": "round",
  "fontFamily": "serif", "letterSpacing": "wider",
  "lineHeight": "extra", "messageSpacing": "roomy",
  "tabBarStyle": "tint", "tabBarOpacity": 1,
  "chatBackground": "scene-lotus-dawn", "chatBackgroundOpacity": 1,
  "chatBackgroundBlur": 0, "backgroundScope": "everywhere",
  "chatBubble": True, "assistantBubble": True,
  "showMessageAvatars": True, "showMessageTimes": True,
  "messageActionsVisibility": "always",
  "messageActionLabels": "icons", "inspectorWidth": 560,
  "panelSide": "left", "panelWidth": 70}
MINLOOK = {"theme": "oled", "uiScale": 0.9, "fontSize": 11,
  "accessibilityMode": False, "density": "compact",
  "sidebarWidth": 220, "chatColumnWidth": 560,
  "widescreenMode": "narrow", "composerSize": "compact",
  "composerDensity": "compact", "composerRadius": "square",
  "composerTransparency": "solid", "composerTint": "none",
  "cornerStyle": "sharp", "fontFamily": "system",
  "letterSpacing": "normal", "lineHeight": "compact",
  "messageSpacing": "compact", "tabBarStyle": "solid",
  "tabBarOpacity": 0, "chatBackground": "dots",
  "chatBackgroundOpacity": 0, "chatBackgroundBlur": 24,
  "chatBubble": False, "assistantBubble": False,
  "inspectorWidth": 240, "panelWidth": 30}

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p51b15cprobe",
              "password": "Probe-Test-Password-123"})
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        ctx = browser.new_context(viewport={"width": 390, "height": 844},
                                  service_workers="block",
                                  has_touch=True, is_mobile=True)
        ctx.add_init_script(
            f"localStorage.setItem('sangam-api-base',"
            f"{json.dumps(burl + '/api')});")
        ctx.add_init_script(base.CLS_INIT)
        p = ctx.new_page(); p.set_default_timeout(15000)
        p.on("pageerror", lambda e: errors.append(str(e)))
        # Auth/welcome surface before login, fold + phone.
        p.goto(furl); p.wait_for_timeout(1800)
        for w, h in [(390, 844), (320, 700), (280, 653)]:
            p.set_viewport_size({"width": w, "height": h})
            p.wait_for_timeout(400)
            m = p.evaluate(AUDIT)
            print(f"AUTH {w}x{h} " + json.dumps(m), flush=True)
            check(f"auth {w}: overflow 0, nothing clipped",
                  m["overflow"] <= 1 and not m["off"], str(m["off"]))
        p.set_viewport_size({"width": 390, "height": 844})
        f29.login(p, furl, "p51b15cprobe"); p.wait_for_timeout(1500)
        p.evaluate(SET, DEFAULT)
        cls0 = p.evaluate(AUDIT)["cls"]
        print(f"CLS after login {cls0}", flush=True)

        # Touch floors + overflow, chat home, phone widths.
        for w, h in [(390, 844), (360, 740), (320, 700), (280, 653)]:
            p.set_viewport_size({"width": w, "height": h})
            p.wait_for_timeout(450)
            m = p.evaluate(AUDIT)
            print(f"TOUCH {w}x{h} " + json.dumps(m), flush=True)
            check(f"{w} chat: overflow 0, no clipped control, >=24px targets",
                  m["overflow"] <= 1 and not m["off"] and not m["small24"],
                  f"off={m['off']} small24={m['small24']}")

        # Open panels at phone + fold + short landscape.
        panels = [("#composerMoreBtn", "more"), ("#modelSelectorBtn", "model"),
                  ("#tabAdd", "tabadd"),
                  ("[data-notifications-bell]", "notif")]
        for w, h in [(390, 844), (320, 700), (280, 653), (844, 390),
                     (667, 375)]:
            p.set_viewport_size({"width": w, "height": h})
            p.wait_for_timeout(400)
            for sel, nm in panels:
                try:
                    p.locator(sel).first.click(timeout=4000)
                except Exception as e:
                    print(f"PANEL {w}x{h} {nm} click-failed {e!s:.80}",
                          flush=True)
                    continue
                p.wait_for_timeout(500)
                m = p.evaluate(AUDIT)
                print(f"PANEL {w}x{h} {nm} " + json.dumps(m), flush=True)
                check(f"{w}x{h} {nm} open: overflow 0, nothing clipped",
                      m["overflow"] <= 1 and not m["off"], str(m["off"]))
                p.keyboard.press("Escape"); p.wait_for_timeout(300)
                p.mouse.click(w - 5, h - 5); p.wait_for_timeout(300)

        # Sidebar drawer open at phone widths (default + max look).
        for look_name, look in [("default", DEFAULT), ("max", MAXLOOK)]:
            p.evaluate(SET, look)
            for w, h in [(390, 844), (320, 700), (280, 653)]:
                p.set_viewport_size({"width": w, "height": h})
                p.wait_for_timeout(400)
                try:
                    p.locator("#mobileSidebarToggle").click(timeout=4000)
                except Exception as e:
                    print(f"DRAWER {look_name} {w} click-failed {e!s:.80}",
                          flush=True); continue
                p.wait_for_timeout(600)
                m = p.evaluate(AUDIT)
                print(f"DRAWER {look_name} {w}x{h} " + json.dumps(m),
                      flush=True)
                check(f"drawer {look_name} {w}: overflow 0, nothing clipped",
                      m["overflow"] <= 1 and not m["off"], str(m["off"]))
                p.keyboard.press("Escape"); p.wait_for_timeout(400)
        p.evaluate(SET, DEFAULT)

        # Whole-look extremes beyond B14 combos.
        for name, look in [("max", MAXLOOK), ("min", MINLOOK)]:
            for w, h in [(1280, 900), (768, 1024), (390, 844), (320, 700)]:
                p.set_viewport_size({"width": w, "height": h})
                p.evaluate(SET, look); p.wait_for_timeout(400)
                m = p.evaluate(AUDIT)
                print(f"LOOK {name} {w}x{h} " + json.dumps(m), flush=True)
                check(f"look {name} {w}: overflow 0, Send on-screen, "
                      "nothing clipped",
                      m["overflow"] <= 1 and not m["off"]
                      and m["send"] and m["send"][1] <= w
                      and m["send"][3] <= h, str(m["off"]))
        p.evaluate(SET, DEFAULT)

        # Custom accent token extremes (free picker): guard must keep
        # on-accent readable; accent-as-text is the user's explicit pick.
        p.set_viewport_size({"width": 1280, "height": 900})
        for hexv in ["#FFEB00", "#FFFFFF", "#000000", "#FF0000",
                     "#00FF00", "#808080"]:
            p.evaluate(SET, {"theme": "light",
                             "customThemeTokens": json.dumps(
                                 {"--accent": hexv})})
            m = p.evaluate(AUDIT)
            print(f"ACCENT {hexv} " + json.dumps(m["pairs"]) +
                  f" sendBg={m['sendBg']} sendFg={m['sendFg']}", flush=True)
            check(f"custom accent {hexv}: on-accent>=4.5 focus>=3",
                  m["pairs"]["onAccent"] >= 4.5
                  and m["pairs"]["focus"] >= 3, str(m["pairs"]))
        p.evaluate(SET, DEFAULT)

        # RTL + long unbroken words in composer; long chat title.
        p.set_viewport_size({"width": 390, "height": 844})
        p.evaluate(SET, {"chatDirection": "rtl"})
        p.locator("#messageInput").fill(
            "x" * 120 + " مرحبا بالعالم " + "y" * 80)
        p.wait_for_timeout(500)
        m = p.evaluate(AUDIT)
        print("RTL-LONG " + json.dumps(m), flush=True)
        check("rtl+long word composer: overflow 0, Send on-screen",
              m["overflow"] <= 1 and m["send"] and m["send"][1] <= 390,
              str(m["off"]))
        p.locator("#messageInput").fill("")
        p.evaluate(SET, DEFAULT)

        # WCAG text-spacing override (1.4.12) at phone + desktop.
        p.add_style_tag(content="""* { line-height:1.5 !important;
          letter-spacing:.12em !important; word-spacing:.16em !important; }
          p { margin-bottom:2em !important; }""")
        for w, h in [(390, 844), (1280, 900)]:
            p.set_viewport_size({"width": w, "height": h})
            p.wait_for_timeout(400)
            m = p.evaluate(AUDIT)
            print(f"TEXTSPACING {w} " + json.dumps(m), flush=True)
            check(f"text-spacing {w}: overflow 0, nothing clipped",
                  m["overflow"] <= 1 and not m["off"], str(m["off"]))
        p.reload(); p.wait_for_timeout(1800)
        p.evaluate(SET, DEFAULT)

        # Focus visibility: tab until Send/mic/New chat, read outline.
        p.set_viewport_size({"width": 1280, "height": 900})
        p.locator("#messageInput").click()
        seen = {}
        for _ in range(30):
            p.keyboard.press("Tab"); p.wait_for_timeout(120)
            f = p.evaluate("""() => { const e = document.activeElement;
              if (!e || !e.id) return null; const cs = getComputedStyle(e);
              return [e.id, cs.outlineStyle, cs.outlineWidth,
                cs.boxShadow.slice(0, 40)]; }""")
            if f and f[0] in ("sendBtn", "micBtn", "newChatBtn",
                              "composerMoreBtn", "attachBtn"):
                seen[f[0]] = f
        print("FOCUS " + json.dumps(seen), flush=True)
        check("keyboard focus visible on composer controls",
              len(seen) >= 3 and all(
                  v[1] != "none" or "rgb" in v[3] for v in seen.values()),
              str(seen))

        # CLS: theme switch + banner appear should not shift layout.
        before = p.evaluate(AUDIT)["cls"]
        p.evaluate(SET, {"theme": "dark"}); p.wait_for_timeout(600)
        mid = p.evaluate(AUDIT)["cls"]
        p.evaluate(SET, {"announcementBanner": "Hello everyone, "
                         "maintenance tonight at ten.",
                         "announcementBannerType": "info"})
        p.wait_for_timeout(600)
        after = p.evaluate(AUDIT)
        print(f"CLS theme {before}->{mid} banner ->{after['cls']} "
              f"bannerBox={after['composer']}", flush=True)
        check("theme switch CLS delta <=0.01", mid - before <= 0.01,
              f"{before}->{mid}")
        p.evaluate(SET, DEFAULT)

        # Settings > Appearance at phone, default + max look.
        for look_name, look in [("default", DEFAULT), ("max", MAXLOOK)]:
            p.set_viewport_size({"width": 390, "height": 844})
            p.evaluate(SET, look); p.wait_for_timeout(300)
            try:
                p.locator("#mobileSidebarToggle").click(timeout=3000)
                p.wait_for_timeout(500)
            except Exception:
                pass
            try:
                p.locator("#profileSection").click(timeout=4000)
                p.wait_for_timeout(500)
                p.locator("#preferencesBtn").click(timeout=4000)
                p.wait_for_timeout(1800)
            except Exception as e:
                print(f"SETTINGS {look_name} open-failed {e!s:.100}",
                      flush=True)
                check(f"settings {look_name} opens", False, str(e)[:100])
                continue
            m = p.evaluate(AUDIT)
            print(f"SETTINGS {look_name} 390 " + json.dumps(m), flush=True)
            check(f"settings {look_name} 390: overflow 0, nothing clipped",
                  m["overflow"] <= 1 and not m["off"], str(m["off"]))
            p.keyboard.press("Escape"); p.wait_for_timeout(400)
        # Targeted: tab picker scroll reachability, model menu at fold,
        # drawer inert, custom-accent focus in every theme.
        p.reload(); p.wait_for_timeout(1800)
        p.evaluate(SET, DEFAULT)
        for w, h in [(390, 844), (844, 390), (320, 700)]:
            p.set_viewport_size({"width": w, "height": h})
            p.wait_for_timeout(400)
            p.locator("#tabAdd").click(); p.wait_for_timeout(600)
            info = p.evaluate("""() => {
              const menu = document.querySelector('.tab-picker-menu');
              if (!menu) return null;
              const r = menu.getBoundingClientRect();
              const before = [Math.round(r.left), Math.round(r.right),
                Math.round(r.top), Math.round(r.bottom),
                menu.scrollHeight, menu.clientHeight];
              const list = menu.querySelector('.tab-picker-list');
              if (list) list.scrollTop = list.scrollHeight;
              const btns = [...menu.querySelectorAll('button')]
                .filter(e => e.checkVisibility());
              const last = btns[btns.length - 1];
              const lr = last ? last.getBoundingClientRect() : null;
              return {before, lastText: last &&
                (last.textContent || '').trim().slice(0, 30),
                lastRect: lr && [Math.round(lr.top), Math.round(lr.bottom)],
                scrollTop: list ? Math.round(list.scrollTop) : 0,
                listScroll: list && [list.scrollHeight, list.clientHeight]};
            }""")
            print(f"TABPICKER {w}x{h} " + json.dumps(info), flush=True)
            check(f"tab picker {w}x{h}: menu in viewport, last row "
                  "reachable by scroll",
                  info and info["before"][0] >= 0
                  and info["before"][1] <= w and info["before"][3] <= h
                  and info["lastRect"] and info["lastRect"][1] <= h,
                  str(info))
            p.keyboard.press("Escape"); p.wait_for_timeout(300)
        p.set_viewport_size({"width": 280, "height": 653})
        p.wait_for_timeout(400)
        p.locator("#modelSelectorBtn").click(); p.wait_for_timeout(600)
        info = p.evaluate("""() => {
          const menu = document.querySelector('#modelDropdown');
          const mr = menu.getBoundingClientRect();
          const rows = [...menu.querySelectorAll('*')]
            .filter(e => e.checkVisibility() &&
              e.getBoundingClientRect().right > innerWidth + 1)
            .slice(0, 6).map(e => {
              const r = e.getBoundingClientRect();
              return [e.tagName, e.className.toString().slice(0, 40),
                (e.textContent || '').trim().slice(0, 30),
                Math.round(r.left), Math.round(r.right),
                getComputedStyle(e).overflowX]; });
          return {menu: [Math.round(mr.left), Math.round(mr.right)],
            menuScrollW: menu.scrollWidth, menuClientW: menu.clientWidth,
            rows};
        }""")
        print("MODEL280 " + json.dumps(info), flush=True)
        check("model menu 280: no row clipped past viewport",
              not info["rows"], str(info))
        p.keyboard.press("Escape"); p.wait_for_timeout(300)
        inert = p.evaluate("""() => {
          const sb = document.querySelector('#sidebar');
          return {inert: sb.hasAttribute('inert'),
            ariaHidden: sb.getAttribute('aria-hidden')};
        }""")
        print("DRAWER-CLOSED " + json.dumps(inert), flush=True)
        check("closed phone drawer is inert", inert["inert"], str(inert))
        p.set_viewport_size({"width": 1280, "height": 900})
        for theme in ["light", "dark", "oled"]:
            for hexv in ["#FFEB00", "#FFFFFF", "#000000", "#00FF00",
                         "#1010FF"]:
                p.evaluate(SET, {"theme": theme,
                                 "customThemeTokens": json.dumps(
                                     {"--accent": hexv})})
                m = p.evaluate(AUDIT)
                print(f"ACCENT {theme} {hexv} " +
                      json.dumps(m["pairs"]), flush=True)
                check(f"custom accent {theme} {hexv}: on-accent>=4.5 "
                      "focus>=3",
                      m["pairs"]["onAccent"] >= 4.5
                      and m["pairs"]["focus"] >= 3, str(m["pairs"]))
        p.evaluate(SET, DEFAULT)
        browser.close()
    real = [e for e in errors if "localStorage" not in e]
    check("zero page errors", not real, "; ".join(real[:3]))
    failed = [c for c in CHECKS if not c[1]]
    print(f"\n{len(CHECKS) - len(failed)}/{len(CHECKS)} PASS")
    return 1 if failed else 0

if __name__ == "__main__":
    harness.run = run
    harness.main()
