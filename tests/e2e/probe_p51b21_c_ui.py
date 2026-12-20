"""P51B21-C probe: measured design/customization, next depth.

Extended translucent-chrome stack (tertiary/accent/focus/status tokens,
every accent), gradient/dots/grid grounds, true first paint with the
app bundle delayed (saved look vs CSS defaults), geometry extremes and
owner laws. Run:
TMPDIR=/dev/shm/p51b21c CB_SHOTS=/dev/shm/p51b21c \
  ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b21_c_ui.py
"""
from __future__ import annotations
import json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix11_chatbox as harness
import probe_fix29_screens as f29
import probe_p51b15_c_ui as b15
import probe_p51b20_c_ui as b20
from playwright.sync_api import sync_playwright

CHECKS = []
def check(name, ok, detail=""):
    CHECKS.append((name, ok))
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}", flush=True)

SET, AUDIT, DEFAULT = b15.SET, b15.AUDIT, b15.DEFAULT

# B20 STACK, extended token set.
STACK = b20.STACK.replace(
    "for(const t of ['primary','secondary','tertiary'])",
    "for(const t of ['primary','secondary','tertiary'])").replace(
    "lo[t]=Math.min(lo[t],ratio(tok('--text-'+t),g));}",
    "lo[t]=Math.min(lo[t],ratio(tok('--text-'+t),g));"
    "for(const t of ['accent','focus-ring','danger','success',"
    "'warning','info','border-strong'])"
    "lo[t]=Math.min(lo[t]??99,ratio(tok('--'+t),g));}")

# Gradient/dots/grid ground: worst point of the pattern composited
# over the page base (accent .22 peak / dot colour), text ratios.
PATTERN = r"""() => {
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
 const base=tok('--bg-base').slice(0,3);
 const host=document.body.dataset.prefBackgroundScope==='everywhere'
   ?document.body:document.querySelector('.chat-view');
 const cs=getComputedStyle(host,'::before');
 const op=parseFloat(cs.opacity);
 const cols=[];
 for(const m of cs.backgroundImage.matchAll(
     /rgba?\(([\d.]+)[, ]+([\d.]+)[, ]+([\d.]+)(?:[,/ ]+([\d.]+))?\)/g))
   cols.push([+m[1],+m[2],+m[3],m[4]===undefined?1:+m[4]]);
 for(const m of cs.backgroundImage.matchAll(
     /color\(srgb ([\d.]+) ([\d.]+) ([\d.]+)(?: \/ ([\d.]+))?\)/g))
   cols.push([+m[1]*255,+m[2]*255,+m[3]*255,
              m[4]===undefined?1:+m[4]]);
 let lo={primary:99,secondary:99,tertiary:99,accent:99};
 for(const c of cols.length?cols:[[0,0,0,0]]){
   const g=comp([c[0],c[1],c[2],(c[3]??1)*op],base);
   for(const t of ['primary','secondary','tertiary'])
     lo[t]=Math.min(lo[t],ratio(tok('--text-'+t),g));
   lo.accent=Math.min(lo.accent,ratio(tok('--accent'),g));}
 probe.remove();
 return {op,bg:cs.backgroundImage.slice(0,140),cols,lo};
}"""

PAINT = r"""() => {
 const b=document.body, r=document.documentElement;
 const cs=getComputedStyle(b), rs=getComputedStyle(r);
 const v=(s,n)=>s.getPropertyValue(n).trim();
 return {theme:r.dataset.theme, accent:r.dataset.accent,
   fontFamily:r.dataset.fontFamily,
   bgOpacity:v(cs,'--chat-bg-opacity'), bgBlur:v(cs,'--chat-bg-blur'),
   tabOpacity:v(cs,'--tab-bar-opacity'),
   inspector:v(cs,'--inspector-width'), panelShare:v(cs,'--panel-share'),
   sidebarW:v(cs,'--sidebar-w'), lineHeight:v(cs,'--line-height'),
   lineProse:v(cs,'--line-height-prose'), radiusMd:v(rs,'--radius-md'),
   fontBody:v(cs,'--font-body').slice(0,40),
   reduceMotion:b.hasAttribute('data-reduce-motion'),
   codeTheme:b.dataset.codeTheme,
   bgImage:v(cs,'--chat-bg-image').slice(0,60),
   uiScale:v(cs,'--ui-scale'), fontScale:v(cs,'--font-scale')};
}"""

def run(furl, burl):
    import probe_fix8_uiux as base
    base.api(burl, "/api/auth/register",
             {"username": "p51b21cprobe",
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
        f29.login(p, furl, "p51b21cprobe"); p.wait_for_timeout(1500)
        p.evaluate(SET, DEFAULT)

        # 1. Extended stack: user image everywhere, strength 1, clear
        #    composer + accent tint, tinted tab bar, every accent.
        img = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFAAH/q842iQAAAABJRU5ErkJggg=="
        for theme in ["light", "dark", "oled", "contrast"]:
            for accent in ["amber", "blue", "teal", "leaf", "plum",
                           "clay"]:
                p.evaluate(SET, {"theme": theme, "accentColor": accent,
                                 "customThemeTokens": "{}",
                                 "chatBackground": "image",
                                 "chatBackgroundImage": img,
                                 "chatBackgroundOpacity": 1,
                                 "chatBackgroundBlur": 0,
                                 "backgroundScope": "everywhere",
                                 "composerTransparency": "clear",
                                 "composerTint": "accent",
                                 "tabBarStyle": "tint",
                                 "tabBarOpacity": 1})
                p.wait_for_timeout(300)
                r = p.evaluate(STACK)
                w = r["worst"]
                print(f"STACK {theme}/{accent} ground={w['ground']} "
                      f"composer={w['composer']} tab={w['tabStrip']} "
                      f"sidebar={w['sidebar']}", flush=True)
                for surf in ["ground", "sidebar", "tool", "inspector",
                             "composer", "tabStrip"]:
                    check(f"stack {theme}/{accent}: {surf} "
                          f"primary+secondary >=4.5",
                          w[surf]["primary"] >= 4.5
                          and w[surf]["secondary"] >= 4.5, str(w[surf]))
                check(f"stack {theme}/{accent}: composer tertiary "
                      f">=4.5 (placeholder/icons)",
                      w["composer"]["tertiary"] >= 4.5,
                      str(w["composer"]["tertiary"]))
                check(f"stack {theme}/{accent}: ground focus-ring "
                      f">=3 (non-text)",
                      w["ground"]["focus-ring"] >= 3,
                      str(w["ground"]["focus-ring"]))

        # Composer row carries no second accent layer (was .09 over
        # the tinted clear composer: secondary 4.04 dark/teal).
        row_bg = p.evaluate(
            "getComputedStyle(document.querySelector('.composer-row'))"
            ".backgroundColor")
        check("composer row: no double accent tint",
              row_bg in ("rgba(0, 0, 0, 0)", "transparent"), row_bg)

        # 2. Gradient/dots/grid grounds at strength 1, both scopes.
        for bg in ["gradient", "dots", "grid"]:
            for scope in ["chat", "everywhere"]:
                for theme in ["light", "dark", "oled"]:
                    for accent in ["amber", "leaf", "teal"]:
                        p.evaluate(SET, {
                            "theme": theme, "accentColor": accent,
                            "chatBackground": bg,
                            "chatBackgroundOpacity": 1,
                            "backgroundScope": scope,
                            "composerTransparency": "clear",
                            "composerTint": "accent",
                            "tabBarStyle": "tint", "tabBarOpacity": 1})
                        p.wait_for_timeout(280)
                        r = p.evaluate(PATTERN)
                        print(f"PATTERN {bg} {scope} {theme}/{accent} "
                              f"op={r['op']} lo={r['lo']} "
                              f"cols={r['cols']}", flush=True)
                        check(f"pattern {bg}/{scope}/{theme}/{accent}: "
                              f"primary+secondary >=4.5 at peak",
                              r["lo"]["primary"] >= 4.5
                              and r["lo"]["secondary"] >= 4.5, str(r["lo"]))

        # 3. True first paint: delay the app bundle, sample the saved
        #    look before any app JS runs, compare with settled.
        p.evaluate(SET, dict(DEFAULT, theme="dark", accentColor="teal",
                             chatBackground="image",
                             chatBackgroundImage=img,
                             chatBackgroundOpacity=0.85,
                             chatBackgroundBlur=18,
                             backgroundScope="everywhere",
                             tabBarStyle="tint", tabBarOpacity=0.25,
                             inspectorWidth=560, panelWidth=70,
                             sidebarWidth=400, lineHeight="extra",
                             cornerStyle="round", reduceMotion=True,
                             uiScale=1.25, fontSize=18))
        p.wait_for_timeout(900)
        settled = p.evaluate(PAINT)
        print(f"PAINT settled {json.dumps(settled)}", flush=True)
        delay = {"on": True}
        def slow_js(route):
            if delay["on"] and "/js/app.js" in route.request.url:
                time.sleep(4)
            try:
                route.continue_()
            except Exception:
                pass
        p.route("**/js/app.js*", slow_js)
        p.reload(wait_until="commit"); p.wait_for_timeout(1600)
        early = p.evaluate(PAINT)
        print(f"PAINT early(no app js) {json.dumps(early)}", flush=True)
        delay["on"] = False
        p.wait_for_timeout(5000)
        late = p.evaluate(PAINT)
        print(f"PAINT late {json.dumps(late)}", flush=True)
        p.unroute("**/js/app.js*", slow_js)
        for key in ["theme", "accent", "bgOpacity", "bgBlur",
                    "tabOpacity", "inspector", "panelShare", "sidebarW",
                    "lineHeight", "lineProse", "radiusMd", "reduceMotion",
                    "uiScale", "fontScale", "bgImage"]:
            check(f"first paint: {key} already at saved value",
                  str(early[key]) == str(late[key]),
                  f"early={early[key]!r} late={late[key]!r}")

        # Corner/line-height presets are CSS now: live switch works,
        # and a custom radius token still wins over the preset.
        p.evaluate(SET, {"cornerStyle": "round",
                         "customThemeTokens": '{"--radius-md":"7px"}',
                         "lineHeight": "compact"})
        p.wait_for_timeout(400)
        m = p.evaluate(PAINT)
        check("custom radius token wins over round preset",
              m["radiusMd"] == "7px", m["radiusMd"])
        check("line-height compact live", m["lineHeight"] == "1.4",
              m["lineHeight"])
        p.evaluate(SET, {"customThemeTokens": "{}",
                         "cornerStyle": "sharp",
                         "lineHeight": "comfortable"})
        p.wait_for_timeout(400)
        m = p.evaluate(PAINT)
        check("corner sharp live after token clear",
              m["radiusMd"] == "4px", m["radiusMd"])
        check("line-height comfortable is the shipped default",
              m["lineHeight"] == "1.55" and m["lineProse"] == "1.7",
              f"{m['lineHeight']}/{m['lineProse']}")

        # 4. Geometry extremes + owner laws (regression guard).
        for label, kv, w, h in [
                ("maxlook-fold", b15.MAXLOOK, 280, 653),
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
        check("owner laws: sidebar logo 40x40 box",
              laws["logo"] and laws["logo"][1] - laws["logo"][0] == 40
              and laws["logo"][3] - laws["logo"][2] == 40, str(laws["logo"]))
        browser.close()
    real = [e for e in errors if "localStorage" not in e]
    check("zero page errors", not real, "; ".join(real[:3]))
    failed = [c for c in CHECKS if not c[1]]
    print(f"\n{len(CHECKS) - len(failed)}/{len(CHECKS)} PASS")
    return 1 if failed else 0

if __name__ == "__main__":
    harness.run = run
    harness.main()
