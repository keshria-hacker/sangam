"""P51B19-C probe: measured design/customization, next depth.

Scene/god artwork grounds (chat scope), dots/grid/selection contrast,
saved-look first paint under a slow settings fetch (pre-paint coverage
of every look variable), geometry extremes, owner laws. Run:
TMPDIR=/dev/shm/p51b19c CB_SHOTS=/dev/shm/p51b19c \
  ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b19_c_ui.py
"""
from __future__ import annotations
import json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix11_chatbox as harness
import probe_fix29_screens as f29
import probe_p51b15_c_ui as b15
from playwright.sync_api import sync_playwright

CHECKS = []
def check(name, ok, detail=""):
    CHECKS.append((name, ok))
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}", flush=True)

SET, AUDIT, DEFAULT = b15.SET, b15.AUDIT, b15.DEFAULT

# Rendered chat-background layer + worst-case text contrast over it.
# Artwork pixels are unknown, so bound them: pure black and pure white
# artwork at the rendered opacity, with any scrim layer the rendered
# background-image carries (a linear-gradient of --bg-base at 58%).
BG = r"""() => {
 const parse=c=>{const m=String(c).match(/-?[\d.]+/g);
   return m?m.map(Number):null;};
 const lum=rgb=>{const f=v=>{v/=255;
   return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4);};
   return 0.2126*f(rgb[0])+0.7152*f(rgb[1])+0.0722*f(rgb[2]);};
 const comp=(fg,bg)=>{const a=fg.length>3?fg[3]:1;
   return [0,1,2].map(i=>fg[i]*a+bg[i]*(1-a));};
 const ratio=(fg,bg)=>{const l1=lum(comp(fg,bg)),l2=lum(bg);
   return Math.round((Math.max(l1,l2)+0.05)/(Math.min(l1,l2)+0.05)*100)/100;};
 const probe=document.createElement('div');probe.style.display='none';
 document.body.appendChild(probe);
 const tok=n=>{probe.style.color='';probe.style.color=`var(${n})`;
   return parse(getComputedStyle(probe).color);};
 const base=tok('--bg-base');
 const cv=document.querySelector('.chat-view');
 const cs=getComputedStyle(cv,'::before');
 const op=parseFloat(cs.opacity);
 const sm=cs.backgroundImage.match(
   /linear-gradient\(color\(srgb[^)]*\/\s*([\d.]+)\)/);
 const scrimA=sm?parseFloat(sm[1]):0;
 const scrim=scrimA>0;
 // Element pixel for artwork colour A: opacity over base; with the
 // 58% base scrim inside, the layer is .58*base+.42*A first.
 const ground=A=>{const layer=scrim?comp([...base.slice(0,3),scrimA],A):A;
   return comp([...layer,op],base);};
 const worst={};
 for(const [n,A] of [['black',[0,0,0]],['white',[255,255,255]]]){
   const g=ground(A);
   worst[n]={primary:ratio(tok('--text-primary'),g),
     secondary:ratio(tok('--text-secondary'),g)};}
 const out={bg:cs.backgroundImage.slice(0,180),opacity:op,scrim,scrimA,worst,
   patternPrimary:0, patternSecondary:0, selection:0,
   selectionSecondary:0};
 // Rendered pattern colour: first colour stop of the ::before layer.
 let pm=cs.backgroundImage.match(/color\(srgb\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)(?:\s*\/\s*([\d.]+))?\)/);
 let pc=null;
 if(pm)pc=[+pm[1]*255,+pm[2]*255,+pm[3]*255,(pm[4]===undefined?1:+pm[4])*op];
 else{pm=cs.backgroundImage.match(/rgba?\(([^)]+)\)/);
   if(pm){const v=pm[1].split(',').map(Number);
     pc=[v[0],v[1],v[2],(v.length>3?v[3]:1)*op];}}
 if(pc){const g=comp(pc,base);
   out.patternPrimary=ratio(tok('--text-primary'),g);
   out.patternSecondary=ratio(tok('--text-secondary'),g);
   out.patternColor=pc;}
 const sel=parse(getComputedStyle(document.body,'::selection')
   .backgroundColor);
 if(sel){const g=comp(sel,base);
   out.selection=ratio(tok('--text-primary'),g);
   out.selectionSecondary=ratio(tok('--text-secondary'),g);}
 probe.remove(); return out;
}"""

PAINT = r"""() => {
 const b=document.body, r=document.documentElement;
 const cs=getComputedStyle(b), rs=getComputedStyle(r);
 const v=(s,n)=>s.getPropertyValue(n).trim();
 return {theme:r.dataset.theme, dir:r.getAttribute('dir'),
   lang:r.getAttribute('lang'),
   lineHeight:v(cs,'--line-height'), prose:v(cs,'--line-height-prose'),
   radiusMd:v(rs,'--radius-md'), radiusLg:v(rs,'--radius-lg'),
   fontBody:v(cs,'--font-body').slice(0,40),
   fontDisplay:v(cs,'--font-display').slice(0,40),
   fontMono:v(cs,'--font-mono').slice(0,40),
   inspector:v(cs,'--inspector-width'), panelShare:v(cs,'--panel-share'),
   tabOpacity:v(cs,'--tab-bar-opacity'),
   bgOpacity:v(cs,'--chat-bg-opacity'), bgBlur:v(cs,'--chat-bg-blur'),
   bgBase:v(rs,'--bg-base'), accent:v(rs,'--accent'),
   sidebarW:v(cs,'--sidebar-w'), chatCol:v(cs,'--chat-column-width'),
   fontScale:v(cs,'--font-scale'), uiScale:v(cs,'--ui-scale')};
}"""

EXOTIC = dict(DEFAULT, theme="dark", accentColor="blue",
  lineHeight="extra", cornerStyle="round",
  customFontFamily="Georgia", displayFontFamily="Verdana",
  monoFontFamily="Consolas", inspectorWidth=560, panelWidth=70,
  tabBarStyle="solid", tabBarOpacity=0.3,
  chatBackground="gradient", chatBackgroundOpacity=0.9,
  chatBackgroundBlur=12, backgroundScope="chat",
  sidebarWidth=420, chatColumnWidth=1600, fontSize=20, uiScale=1.5,
  customThemeTokens='{"--bg-base":"#123456"}', language="ur")

def run(furl, burl):
    import probe_fix8_uiux as base
    base.api(burl, "/api/auth/register",
             {"username": "p51b19cprobe",
              "password": "Probe-Test-Password-123"})
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        ctx = browser.new_context(viewport={"width": 1280, "height": 900},
                                  service_workers="block",
                                  has_touch=True, is_mobile=True)
        ctx.add_init_script(
            "localStorage.setItem('sangam-api-base',"
            + json.dumps(burl + '/api') + ");"
            "window.__cls=0;window.__shifts=[];"
            "try{new PerformanceObserver(l=>{"
            "for(const e of l.getEntries())if(!e.hadRecentInput){"
            "window.__cls+=e.value;"
            "window.__shifts.push([Math.round(e.value*1000)/1000,"
            "(e.sources||[]).slice(0,3).map(s=>s.node?"
            "(s.node.id||s.node.className||s.node.tagName):'?')]);}})"
            ".observe({type:'layout-shift',"
            "buffered:true});}catch(e){}")
        p = ctx.new_page(); p.set_default_timeout(15000)
        p.on("pageerror", lambda e: errors.append(str(e)))
        p.goto(furl); p.wait_for_timeout(1500)
        f29.login(p, furl, "p51b19cprobe"); p.wait_for_timeout(1500)
        p.evaluate(SET, DEFAULT)

        # 1. Scene/god artwork in chat scope at full strength: the
        #    schema promises text stays readable at every choice.
        for theme in ["light", "dark", "oled"]:
            for bgname in ["scene-lotus-dawn", "god-shiv"]:
                p.evaluate(SET, {"theme": theme, "accentColor": "amber",
                                 "customThemeTokens": "{}",
                                 "chatBackground": bgname,
                                 "chatBackgroundOpacity": 1,
                                 "chatBackgroundBlur": 0,
                                 "backgroundScope": "chat"})
                p.wait_for_timeout(400)
                r = p.evaluate(BG)
                print(f"ART {theme} {bgname} op={r['opacity']} "
                      f"scrim={r['scrim']} worst={r['worst']} "
                      f"bg={r['bg'][:90]}", flush=True)
                w = r["worst"]
                check(f"artwork {theme}/{bgname}: worst-case primary+"
                      f"secondary >=4.5 at strength 1",
                      min(w["black"]["primary"], w["white"]["primary"],
                          w["black"]["secondary"],
                          w["white"]["secondary"]) >= 4.5, str(w))
        # Everywhere scope for comparison (already scrimmed).
        p.evaluate(SET, {"theme": "light", "chatBackground": "scene-diya",
                         "chatBackgroundOpacity": 1,
                         "backgroundScope": "everywhere"})
        p.wait_for_timeout(400)
        r = p.evaluate("""() => {const cs=getComputedStyle(document.body,
          '::before'); return {bg:cs.backgroundImage.slice(0,160),
          opacity:cs.opacity};}""")
        print(f"ART-EVERYWHERE {r}", flush=True)
        check("artwork everywhere scope: 72% scrim at .55 cap "
              "(same worst-case maths as chat scope)",
              "linear-gradient" in r["bg"] and "/ 0.72" in r["bg"]
              and r["opacity"] == "0.55", str(r))

        # 2. Dots/grid grounds + text selection, all accents/themes.
        for bgname in ["dots", "grid"]:
            for theme in ["light", "dark", "oled", "contrast"]:
                p.evaluate(SET, {"theme": theme, "chatBackground": bgname,
                                 "chatBackgroundOpacity": 1,
                                 "backgroundScope": "chat",
                                 "customThemeTokens": "{}"})
                r = p.evaluate(BG)
                print(f"PATTERN {bgname} {theme} p={r['patternPrimary']}"
                      f" s={r['patternSecondary']} "
                      f"color={r.get('patternColor')}", flush=True)
                check(f"pattern {bgname}/{theme}: primary+secondary "
                      f">=4.5 on pattern colour at strength 1",
                      r["patternSecondary"] >= 4.5
                      and r["patternPrimary"] >= 4.5,
                      str(r["patternSecondary"]))
        for accent in ["amber", "blue", "teal", "leaf", "plum", "clay"]:
            for theme in ["light", "dark"]:
                p.evaluate(SET, {"theme": theme, "accentColor": accent,
                                 "chatBackground": "none",
                                 "customThemeTokens": "{}"})
                r = p.evaluate(BG)
                print(f"SELECT {theme} {accent} p={r['selection']} "
                      f"s={r['selectionSecondary']}", flush=True)
                check(f"selection {theme}/{accent}: primary+secondary "
                      f">=4.5 on accent wash",
                      r["selection"] >= 4.5
                      and r["selectionSecondary"] >= 4.5,
                      f"{r['selection']}/{r['selectionSecondary']}")
        p.evaluate(SET, DEFAULT)

        # 3. Saved look paints first: slow settings fetch on reload,
        #    sample the pre-paint state, then the settled state.
        p.evaluate(SET, EXOTIC); p.wait_for_timeout(900)
        settled = p.evaluate(PAINT)
        print(f"PAINT settled {json.dumps(settled)}", flush=True)
        delay = {"on": True}
        def slow(route):
            if delay["on"] and route.request.method == "GET":
                time.sleep(4)
            try:
                route.continue_()
            except Exception:
                pass
        p.route("**/api/user/settings*", slow)
        p.reload(wait_until="commit"); p.wait_for_timeout(1800)
        early = p.evaluate(PAINT)
        print(f"PAINT early {json.dumps(early)}", flush=True)
        delay["on"] = False
        p.wait_for_timeout(4500)
        late = p.evaluate(PAINT)
        print(f"PAINT late {json.dumps(late)}", flush=True)
        p.unroute("**/api/user/settings*", slow)
        for key in ["theme", "dir", "lineHeight", "prose", "radiusMd",
                    "fontBody", "fontDisplay", "fontMono", "inspector",
                    "tabOpacity", "bgOpacity", "bgBlur", "bgBase",
                    "sidebarW", "chatCol"]:
            check(f"first paint: {key} already at saved value",
                  early[key] == late[key],
                  f"early={early[key]!r} late={late[key]!r}")
        p.reload(); p.wait_for_timeout(3000)
        cls = p.evaluate("window.__cls")
        print(f"CLS exotic reload (normal fetch) {cls:.4f} "
              f"{p.evaluate('window.__shifts')}", flush=True)
        check("CLS exotic-look reload < 0.1", cls < 0.1, str(cls))
        p.evaluate(SET, dict(DEFAULT, language="en",
                             customThemeTokens="{}"))
        p.wait_for_timeout(2500)
        p.reload(); p.wait_for_timeout(2500)
        p.evaluate(SET, dict(DEFAULT, language="en"))
        p.evaluate("async () => { const i = await import("
                   "'/js/shared/i18n.js'); i.setLang('en'); }")
        p.wait_for_timeout(1500)
        lang = p.evaluate("document.documentElement.lang + '/' + "
                          "document.documentElement.dir")
        print(f"LANG after reset {lang}", flush=True)
        check("language reset to English LTR for geometry",
              lang.startswith("en"), lang)

        # 4. Geometry extremes + owner laws.
        for label, kv, w, h in [
                ("maxlook-fold", b15.MAXLOOK, 280, 653),
                ("maxlook-fold-land", b15.MAXLOOK, 653, 280),
                ("default-fold", DEFAULT, 280, 653),
                ("maxlook-desktop", b15.MAXLOOK, 1440, 900)]:
            p.evaluate(SET, kv)
            p.set_viewport_size({"width": w, "height": h})
            p.wait_for_timeout(500)
            m = p.evaluate(AUDIT)
            print(f"GEO {label} {w}x{h} overflow={m['overflow']} "
                  f"off={m['off'][:4]} send={m['send']} mic={m['mic']}",
                  flush=True)
            check(f"geometry {label}: overflow 0, send+mic on-screen",
                  m["overflow"] <= 1 and not m["off"] and m["send"]
                  and m["send"][1] <= w and m["send"][3] <= h
                  and m["mic"] and m["mic"][1] <= w
                  and m["mic"][3] <= h, str(m["off"][:4]))
        p.evaluate(SET, DEFAULT)
        p.set_viewport_size({"width": 1280, "height": 900})
        p.wait_for_timeout(500)
        laws = p.evaluate("""() => {
          const q=s=>document.querySelector(s);
          const box=e=>{if(!e)return null;const r=e.getBoundingClientRect();
            return [Math.round(r.left),Math.round(r.right),
                    Math.round(r.top),Math.round(r.bottom)];};
          const tabStrip=q('#tabStrip');
          return {send:box(q('#sendBtn')), mic:box(q('#micBtn')),
            tabBg:tabStrip?getComputedStyle(tabStrip).backgroundColor:null,
            tabText:(tabStrip?.textContent||'').slice(0,80),
            logo:box(q('#sidebar img, .sidebar-logo img, .brand-logo img'))};}""")
        print(f"LAWS {json.dumps(laws)}", flush=True)
        check("owner laws: mic beside send (same row, left of send)",
              laws["mic"] and laws["send"]
              and laws["mic"][1] <= laws["send"][0] + 2
              and abs(laws["mic"][2] - laws["send"][2]) <= 12, str(laws))
        check("owner laws: no 'Sangam' text in top tab row",
              "Sangam" not in (laws["tabText"] or ""), laws["tabText"])
        check("owner laws: transparent tab strip",
              laws["tabBg"] in ("rgba(0, 0, 0, 0)", "transparent"),
              str(laws["tabBg"]))

        # RTL geometry: Urdu is a supported interface language.
        p.evaluate(SET, dict(b15.MAXLOOK, language="ur"))
        p.evaluate("async () => { const i = await import("
                   "'/js/shared/i18n.js'); i.setLang('ur'); }")
        p.set_viewport_size({"width": 280, "height": 653})
        p.wait_for_timeout(700)
        m = p.evaluate(AUDIT)
        print(f"GEO rtl-maxlook-fold overflow={m['overflow']} "
              f"off={m['off'][:4]} send={m['send']} mic={m['mic']}",
              flush=True)
        check("geometry rtl maxlook fold: overflow 0, send+mic "
              "on-screen",
              m["overflow"] <= 1 and m["send"] and m["send"][0] >= 0
              and m["send"][1] <= 280 and m["mic"]
              and m["mic"][0] >= 0 and m["mic"][1] <= 280
              and abs(m["mic"][0] - m["send"][1]) <= 12,
              str(m["off"][:4]))
        p.evaluate(SET, dict(DEFAULT, language="en"))
        p.evaluate("async () => { const i = await import("
                   "'/js/shared/i18n.js'); i.setLang('en'); }")

        browser.close()
    real = [e for e in errors if "localStorage" not in e]
    check("zero page errors", not real, "; ".join(real[:3]))
    failed = [c for c in CHECKS if not c[1]]
    print(f"\n{len(CHECKS) - len(failed)}/{len(CHECKS)} PASS")
    return 1 if failed else 0

if __name__ == "__main__":
    harness.run = run
    harness.main()
