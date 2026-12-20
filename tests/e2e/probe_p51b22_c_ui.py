"""P51B22-C probe: measured design/customization, next depth.

Unaudited customization combos over worst-case artwork (warm composer
tint, soft composer, solid/tint tab bar at partial strength, banner /
user-bubble / suggestion surfaces, accent + status text on chrome,
ground tertiary), status-soft token pairs, true first paint for the
rest of the saved look (code theme, browser theme-color, custom
fonts/tokens/CSS, announcement banner, scene artwork), geometry with
a long banner and density extremes, owner laws. Run:
TMPDIR=/dev/shm/p51b22c CB_SHOTS=/dev/shm/p51b22c \
  ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b22_c_ui.py
"""
from __future__ import annotations
import json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix11_chatbox as harness
import probe_fix29_screens as f29
import probe_p51b15_c_ui as b15
import probe_p51b21_c_ui as b21
from playwright.sync_api import sync_playwright

CHECKS = []
def check(name, ok, detail=""):
    CHECKS.append((name, ok))
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}", flush=True)

SET, AUDIT, DEFAULT = b15.SET, b15.AUDIT, b15.DEFAULT

# B21 extended STACK + banner/bubble/chip/code surfaces (temp elements
# the probe plants before measuring).
STACK = b21.STACK.replace(
    "'accent','focus-ring'", "'accent-soft','focus-ring'").replace(
    "tabStrip:'#tabStrip',mobileTop:'.mobile-topbar'}",
    "tabStrip:'#tabStrip',mobileTop:'.mobile-topbar',"
    "banner:'#probeBanner',bubble:'#probeBubble',"
    "chip:'#probeChip',code:'#probeCode'}")

PLANT = r"""() => {
 for (const id of ['probeBanner','probeBubble','probeChip','probeCode'])
   document.getElementById(id)?.remove();
 const mk = (id, cls, parent) => { const e = document.createElement('div');
   e.id = id; e.className = cls; (parent || document.body).appendChild(e);
   return e; };
 mk('probeBanner', 'announcement-banner');
 const msg = mk('', 'msg user'); msg.id = 'probeMsg';
 mk('probeBubble', 'msg-content', msg);
 mk('probeChip', 'suggestion-card');
 mk('probeCode', 'code-block');
 return true;
}"""

# Token pairs on opaque soft grounds (badges/banners/toasts) and the
# selection wash over the page base.
PAIRS = r"""() => {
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
 const out={};
 for(const t of ['danger','success','warning','info']){
   const soft=comp(tok('--'+t+'-soft'),base);
   out[t+'OnSoft']=ratio(tok('--'+t),soft);
   out['primaryOn'+t+'Soft']=ratio(tok('--text-primary'),soft);
   out['secondaryOn'+t+'Soft']=ratio(tok('--text-secondary'),soft);}
 out.onAccent=ratio(tok('--on-accent'),tok('--accent').slice(0,3));
 out.onAccentOnSoft=ratio(tok('--on-accent'),
   comp(tok('--accent-soft'),base));
 out.linkOnBase=ratio(tok('--accent-soft'),base);
 const sel=comp(tok('--accent').slice(0,3).concat([.16]),base);
 out.selectionPrimary=ratio(tok('--text-primary'),sel);
 out.accentOnBase=ratio(tok('--accent'),base);
 out.tertiaryOnBase=ratio(tok('--text-tertiary'),base);
 probe.remove(); return out;
}"""

PAINT = r"""() => {
 const b=document.body, r=document.documentElement;
 const cs=getComputedStyle(b), rs=getComputedStyle(r);
 const v=(s,n)=>s.getPropertyValue(n).trim();
 const banner=document.getElementById('announcementBanner');
 return {theme:r.dataset.theme,
   metaTheme:document.querySelector('meta[name="theme-color"]')?.content,
   hljs:(document.getElementById('hljs-theme')?.getAttribute('href')||''),
   codeTheme:b.dataset.codeTheme||'',
   fontBody:v(cs,'--font-body').slice(0,50),
   fontDisplay:v(cs,'--font-display').slice(0,50),
   fontMono:v(cs,'--font-mono').slice(0,50),
   accentTok:v(rs,'--accent'),
   banner:banner?banner.textContent.replace('✕','').slice(0,40):'',
   bannerButtons:banner?banner.querySelectorAll('button').length:0,
   bgImage:v(cs,'--chat-bg-image').slice(0,90),
   customCss:!!document.getElementById('sangam-custom-css'),
   composerBorder:getComputedStyle(document.querySelector('.composer'))
     .borderTopWidth};
}"""

IMG = ("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJ"
       "AAAADUlEQVR42mP8z8DwHwAFAAH/q842iQAAAABJRU5ErkJggg==")
ART = {"chatBackground": "image", "chatBackgroundImage": IMG,
       "chatBackgroundOpacity": 1, "chatBackgroundBlur": 0,
       "backgroundScope": "everywhere", "customThemeTokens": "{}"}

def run(furl, burl):
    import probe_fix8_uiux as base
    base.api(burl, "/api/auth/register",
             {"username": "p51b22cprobe",
              "password": "Probe-Test-Password-123"})
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        ctx = browser.new_context(viewport={"width": 1280, "height": 900},
                                  service_workers="block",
                                  has_touch=True, is_mobile=True)
        ctx.add_init_script(
            "localStorage.setItem('sangam-api-base',"
            + json.dumps(burl + '/api') + ");")
        p = ctx.new_page(); p.set_default_timeout(15000)
        p.on("pageerror", lambda e: errors.append(str(e)))
        p.goto(furl); p.wait_for_timeout(1500)
        f29.login(p, furl, "p51b22cprobe"); p.wait_for_timeout(1500)
        p.evaluate(SET, DEFAULT)

        # 1. Warm tint + tint tab at half strength, every accent/theme:
        #    ground tertiary, accent text and status text on chrome.
        for theme in ["light", "dark", "oled", "contrast"]:
            for accent in ["amber", "blue", "teal", "leaf", "plum",
                           "clay"]:
                p.evaluate(SET, dict(ART, theme=theme, accentColor=accent,
                                     composerTransparency="clear",
                                     composerTint="warm",
                                     tabBarStyle="tint", tabBarOpacity=0.5,
                                     chatBubble=True))
                p.evaluate(PLANT)
                p.wait_for_timeout(250)
                w = p.evaluate(STACK)["worst"]
                print(f"WARM {theme}/{accent} ground={w['ground']} "
                      f"composer={w['composer']} tab={w['tabStrip']} "
                      f"banner={w['banner']} bubble={w['bubble']} "
                      f"chip={w['chip']} code={w['code']}", flush=True)
                check(f"warm {theme}/{accent}: ground tertiary >=4.5",
                      w["ground"]["tertiary"] >= 4.5,
                      str(w["ground"]["tertiary"]))
                check(f"warm {theme}/{accent}: composer tertiary >=4.5",
                      w["composer"]["tertiary"] >= 4.5,
                      str(w["composer"]["tertiary"]))
                check(f"warm {theme}/{accent}: tab secondary >=4.5 "
                      f"at half strength",
                      w["tabStrip"]["secondary"] >= 4.5,
                      str(w["tabStrip"]["secondary"]))
                for surf in ["ground", "sidebar", "composer", "tabStrip"]:
                    check(f"warm {theme}/{accent}: link (accent-soft) "
                          f"text on {surf} >=4.5",
                          w[surf]["accent-soft"] >= 4.5,
                          str(w[surf]["accent-soft"]))
                for tok in ["danger", "success", "warning", "info"]:
                    check(f"warm {theme}/{accent}: {tok} text on "
                          f"ground >=4.5",
                          w["ground"][tok] >= 4.5, str(w["ground"][tok]))
                check(f"warm {theme}/{accent}: banner primary >=4.5, "
                      f"focus-ring >=3",
                      w["banner"]["primary"] >= 4.5
                      and w["banner"]["focus-ring"] >= 3,
                      str(w["banner"]))
                for surf in ["bubble", "chip", "code"]:
                    check(f"warm {theme}/{accent}: {surf} "
                          f"primary+secondary >=4.5",
                          w[surf]["primary"] >= 4.5
                          and w[surf]["secondary"] >= 4.5, str(w[surf]))

        # 2. Remaining chrome combos on the known-worst accents.
        for label, kv in [
                ("solid-tab-quarter", {"tabBarStyle": "solid",
                                       "tabBarOpacity": 0.25,
                                       "composerTransparency": "clear",
                                       "composerTint": "none"}),
                ("soft-composer-accent", {"tabBarStyle": "transparent",
                                          "composerTransparency": "soft",
                                          "composerTint": "accent"}),
                ("clear-composer-none", {"tabBarStyle": "solid",
                                         "tabBarOpacity": 0,
                                         "composerTransparency": "clear",
                                         "composerTint": "none"})]:
            for theme, accent in [("dark", "teal"), ("light", "plum"),
                                  ("dark", "amber"), ("light", "teal"),
                                  ("oled", "leaf"), ("contrast", "clay")]:
                p.evaluate(SET, dict(ART, theme=theme, accentColor=accent,
                                     chatBubble=True, **kv))
                p.evaluate(PLANT)
                p.wait_for_timeout(250)
                w = p.evaluate(STACK)["worst"]
                print(f"COMBO {label} {theme}/{accent} "
                      f"composer={w['composer']} tab={w['tabStrip']}",
                      flush=True)
                check(f"{label} {theme}/{accent}: composer "
                      f"secondary+tertiary >=4.5",
                      w["composer"]["secondary"] >= 4.5
                      and w["composer"]["tertiary"] >= 4.5,
                      str(w["composer"]))
                check(f"{label} {theme}/{accent}: tab secondary >=4.5",
                      w["tabStrip"]["secondary"] >= 4.5,
                      str(w["tabStrip"]["secondary"]))

        # 3. Status/accent soft pairs + selection, every theme/accent.
        for theme in ["light", "dark", "oled", "contrast"]:
            for accent in ["amber", "teal", "plum"]:
                p.evaluate(SET, {"theme": theme, "accentColor": accent,
                                 "chatBackground": "none",
                                 "customThemeTokens": "{}"})
                p.wait_for_timeout(250)
                r = p.evaluate(PAIRS)
                print(f"PAIRS {theme}/{accent} {r}", flush=True)
                for k, v in r.items():
                    check(f"pairs {theme}/{accent}: {k} >=4.5",
                          v >= 4.5, str(v))

        # 4. True first paint, rest of the saved look: light theme +
        #    auto code theme, custom fonts/tokens/CSS, banner, scene.
        p.evaluate(SET, dict(DEFAULT, theme="light", accentColor="teal",
                             codeTheme="auto",
                             customFontFamily="Georgia",
                             displayFontFamily="Verdana",
                             monoFontFamily="Courier New",
                             customThemeTokens='{"--accent":"#0B5563"}',
                             customCssEnabled=True,
                             customCss=".composer{border-top-width:5px}",
                             announcementBanner="B22 first paint banner",
                             announcementBannerType="warning",
                             chatBackground="scene-diya",
                             chatBackgroundOpacity=0.85,
                             backgroundScope="everywhere"))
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
        for key in ["metaTheme", "hljs", "fontBody", "fontDisplay",
                    "fontMono", "accentTok", "banner", "bgImage",
                    "customCss", "composerBorder"]:
            check(f"first paint: {key} already at saved value",
                  str(early[key]) == str(late[key]),
                  f"early={early[key]!r} late={late[key]!r}")
        check("banner: exactly one dismiss button after boot",
              late["bannerButtons"] == 1, str(late["bannerButtons"]))

        # Dark saved look: browser chrome colour + code theme first.
        p.evaluate(SET, {"theme": "dark", "codeTheme": "auto",
                         "announcementBanner": ""})
        p.wait_for_timeout(900)
        p.route("**/js/app.js*", slow_js)
        delay["on"] = True
        p.reload(wait_until="commit"); p.wait_for_timeout(1600)
        early = p.evaluate(PAINT)
        print(f"PAINT dark early {json.dumps(early)}", flush=True)
        delay["on"] = False
        p.wait_for_timeout(5000)
        p.unroute("**/js/app.js*", slow_js)
        check("first paint dark: meta theme-color already dark",
              early["metaTheme"] == "#1C1A17", str(early["metaTheme"]))
        check("first paint dark: hljs already github-dark",
              early["hljs"].endswith("github-dark.min.css"),
              early["hljs"])

        # 5. Geometry: long banner + max look at fold, density
        #    extremes at fold, owner laws.
        p.evaluate(SET, dict(b15.MAXLOOK,
                             announcementBanner="Long announcement " * 12,
                             announcementBannerType="info"))
        p.set_viewport_size({"width": 280, "height": 653})
        p.wait_for_timeout(600)
        m = p.evaluate(AUDIT)
        print(f"GEO banner-maxlook-fold overflow={m['overflow']} "
              f"off={m['off'][:4]} send={m['send']} mic={m['mic']}",
              flush=True)
        check("geometry long banner maxlook fold: overflow 0, "
              "send+mic on-screen",
              m["overflow"] <= 1 and not m["off"] and m["send"]
              and m["send"][1] <= 280 and m["send"][3] <= 653
              and m["mic"] and m["mic"][1] <= 280
              and m["mic"][3] <= 653, str(m["off"][:4]))
        for density in ["compact", "roomy"]:
            p.evaluate(SET, dict(DEFAULT, density=density,
                                 announcementBanner=""))
            p.wait_for_timeout(500)
            m = p.evaluate(AUDIT)
            print(f"GEO density-{density}-fold overflow={m['overflow']} "
                  f"off={m['off'][:4]} send={m['send']} mic={m['mic']}",
                  flush=True)
            check(f"geometry density {density} fold: overflow 0, "
                  f"send+mic on-screen",
                  m["overflow"] <= 1 and not m["off"] and m["send"]
                  and m["send"][1] <= 280 and m["mic"]
                  and m["mic"][1] <= 280, str(m["off"][:4]))
        p.evaluate(SET, dict(DEFAULT, announcementBanner="",
                             customCssEnabled=False, customCss="",
                             customFontFamily="", displayFontFamily="",
                             monoFontFamily=""))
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
