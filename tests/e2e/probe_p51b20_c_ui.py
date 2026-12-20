"""P51B20-C probe: measured design/customization, next depth.

User-image background grounds (chat scope kept B18's 58% scrim at full
opacity while artwork got 72% at a .55 cap in B19), translucent chrome
(sidebar/tool/inspector/composer/tab bar) composited over worst-case
artwork, saved panel share + artwork painting first under a slow
settings fetch, RTL fold cluster, geometry extremes, owner laws. Run:
TMPDIR=/dev/shm/p51b20c CB_SHOTS=/dev/shm/p51b20c \
  ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b20_c_ui.py
"""
from __future__ import annotations
import json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix11_chatbox as harness
import probe_fix29_screens as f29
import probe_p51b15_c_ui as b15
import probe_p51b19_c_ui as b19
from playwright.sync_api import sync_playwright

CHECKS = []
def check(name, ok, detail=""):
    CHECKS.append((name, ok))
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}", flush=True)

SET, AUDIT, DEFAULT, BG = b15.SET, b15.AUDIT, b15.DEFAULT, b19.BG

# Worst-case (pure black / pure white image pixel) text contrast on the
# artwork ground itself and on each translucent chrome surface
# composited over that ground. Scope decides which ::before carries
# the artwork: .chat-view (chat) or body (everywhere).
STACK = r"""() => {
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
 const scope=document.body.dataset.prefBackgroundScope;
 const host=scope==='everywhere'?document.body
   :document.querySelector('.chat-view');
 const cs=getComputedStyle(host,'::before');
 const op=parseFloat(cs.opacity);
 const sm=cs.backgroundImage.match(
   /linear-gradient\(color\(srgb[^)]*\/\s*([\d.]+)\)/);
 const scrimA=sm?parseFloat(sm[1]):0;
 const ground=A=>{const layer=scrimA>0
   ?comp([...base.slice(0,3),scrimA],A):A;
   return comp([...layer,op],base);};
 const surfaces={ground:null,sidebar:'.sidebar',tool:'.tool-view',
   inspector:'.inspector-panel',composer:'.composer',
   tabStrip:'#tabStrip',mobileTop:'.mobile-topbar'};
 const out={scope,opacity:op,scrimA,bg:cs.backgroundImage.slice(0,120),
   worst:{}};
 for(const [name,sel] of Object.entries(surfaces)){
   let surf=null, layers=[];
   if(sel){const e=document.querySelector(sel);
     if(e){const cs2=getComputedStyle(e);
       const bg=cs2.backgroundColor;
       surf=parse(bg);
       if(surf&&bg.startsWith('color(srgb'))
         surf=[surf[0]*255,surf[1]*255,surf[2]*255,
               surf.length>3?surf[3]:1];
       // Gradient layers (composer/tab tint): first layer on top,
       // each gradient repeats its stop; dedupe consecutive stops.
       for(const m of cs2.backgroundImage.matchAll(
           /color\(srgb ([\d.]+) ([\d.]+) ([\d.]+)(?: \/ ([\d.]+))?\)/g)){
         const c=[+m[1]*255,+m[2]*255,+m[3]*255,
                  m[4]===undefined?1:+m[4]];
         if(!layers.length||layers[layers.length-1].join()!==c.join())
           layers.push(c);}}}
   let lo={primary:99,secondary:99,tertiary:99};
   for(const A of [[0,0,0],[255,255,255]]){
     // Chat-scope artwork sits in the chat view only: the tab strip
     // and mobile topbar stand on the page base, not the image.
     let g=(scope!=='everywhere'&&
       (name==='tabStrip'||name==='mobileTop'))?base.slice(0,3):ground(A);
     if(surf&&surf.length>3&&surf[3]<1)g=comp(surf,g);
     else if(surf&&surf.length>=3&&surf[3]!==0)g=surf.slice(0,3);
     for(const c of [...layers].reverse())g=comp(c,g);
     for(const t of ['primary','secondary','tertiary'])
       lo[t]=Math.min(lo[t],ratio(tok('--text-'+t),g));}
   out.worst[name]={...lo,surf};}
 probe.remove(); return out;
}"""

PAINT = r"""() => {
 const b=document.body, r=document.documentElement;
 const cs=getComputedStyle(b);
 const v=(s,n)=>s.getPropertyValue(n).trim();
 const ws=document.querySelector('#workspaceViews');
 return {theme:r.dataset.theme,
   panelShare:v(cs,'--panel-share'),
   wsShare:ws?ws.style.getPropertyValue('--panel-share').trim():'',
   bgImage:v(cs,'--chat-bg-image').slice(0,90),
   bgPos:v(cs,'--chat-bg-position'),
   bgPref:b.dataset.prefChatBackground,
   scope:b.dataset.prefBackgroundScope,
   inspector:v(cs,'--inspector-width')};
}"""

def run(furl, burl):
    import probe_fix8_uiux as base
    base.api(burl, "/api/auth/register",
             {"username": "p51b20cprobe",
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
        f29.login(p, furl, "p51b20cprobe"); p.wait_for_timeout(1500)
        p.evaluate(SET, DEFAULT)

        # 1. User image at strength 1, both scopes, every theme: the
        #    schema promises text stays readable at every choice.
        img = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFAAH/q842iQAAAABJRU5ErkJggg=="
        for scope in ["chat", "everywhere"]:
            for theme in ["light", "dark", "oled", "contrast"]:
                p.evaluate(SET, {"theme": theme, "accentColor": "amber",
                                 "customThemeTokens": "{}",
                                 "chatBackground": "image",
                                 "chatBackgroundImage": img,
                                 "chatBackgroundOpacity": 1,
                                 "chatBackgroundBlur": 0,
                                 "backgroundScope": scope,
                                 "composerTransparency": "clear",
                                 "composerTint": "accent",
                                 "tabBarStyle": "tint",
                                 "tabBarOpacity": 1})
                p.wait_for_timeout(350)
                r = p.evaluate(STACK)
                w = r["worst"]
                print(f"IMG {scope} {theme} op={r['opacity']} "
                      f"scrim={r['scrimA']} ground={w['ground']} "
                      f"composer={w['composer']} sidebar={w['sidebar']} "
                      f"tool={w['tool']} insp={w['inspector']} "
                      f"tab={w['tabStrip']}", flush=True)
                check(f"user image {scope}/{theme}: worst-case "
                      f"primary+secondary >=4.5 on ground at strength 1",
                      w["ground"]["primary"] >= 4.5
                      and w["ground"]["secondary"] >= 4.5, str(w["ground"]))
                for surf in ["sidebar", "tool", "inspector", "composer",
                             "tabStrip"]:
                    check(f"user image {scope}/{theme}: {surf} "
                          f"primary+secondary >=4.5 over worst image",
                          w[surf]["primary"] >= 4.5
                          and w[surf]["secondary"] >= 4.5, str(w[surf]))

        # 2. Artwork everywhere: translucent chrome over worst pixel.
        for theme in ["light", "dark", "oled"]:
            p.evaluate(SET, {"theme": theme, "chatBackground": "god-shiv",
                             "chatBackgroundOpacity": 1,
                             "backgroundScope": "everywhere"})
            p.wait_for_timeout(350)
            r = p.evaluate(STACK)
            w = r["worst"]
            print(f"ART-EVERY {theme} op={r['opacity']} "
                  f"scrim={r['scrimA']} sidebar={w['sidebar']} "
                  f"tool={w['tool']} insp={w['inspector']} "
                  f"composer={w['composer']} tab={w['tabStrip']}",
                  flush=True)
            for surf in ["sidebar", "tool", "inspector", "composer",
                         "tabStrip"]:
                check(f"artwork everywhere/{theme}: {surf} "
                      f"primary+secondary >=4.5 over worst pixel",
                      w[surf]["primary"] >= 4.5
                      and w[surf]["secondary"] >= 4.5, str(w[surf]))

        # 3. Saved panel share + artwork paint first: slow settings
        #    fetch on reload, sample early vs settled.
        p.evaluate(SET, dict(DEFAULT, theme="dark", panelWidth=70,
                             panelSide="left",
                             chatBackground="scene-lotus-dawn",
                             chatBackgroundOpacity=0.9,
                             backgroundScope="everywhere",
                             inspectorWidth=560))
        p.wait_for_timeout(900)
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
        for key in ["theme", "bgImage", "bgPos",
                    "bgPref", "scope", "inspector"]:
            check(f"first paint: {key} already at saved value",
                  early[key] == late[key] and late[key] != "",
                  f"early={early[key]!r} late={late[key]!r}")
        check("first paint: panel share already at saved 70%",
              (early["panelShare"] or early["wsShare"]) == "70%",
              f"early body={early['panelShare']!r} ws={early['wsShare']!r}")
        p.reload(); p.wait_for_timeout(3000)
        cls = p.evaluate("window.__cls")
        print(f"CLS artwork/panel reload {cls:.4f} "
              f"{p.evaluate('window.__shifts')}", flush=True)
        check("CLS artwork/panel reload < 0.1", cls < 0.1, str(cls))

        # 4. Geometry extremes + owner laws + RTL fold cluster.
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
        check("owner laws: sidebar logo 40x40 box",
              laws["logo"] and laws["logo"][1] - laws["logo"][0] == 40
              and laws["logo"][3] - laws["logo"][2] == 40, str(laws["logo"]))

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
              "on-screen and adjacent",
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
