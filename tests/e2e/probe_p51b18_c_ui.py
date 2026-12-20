"""P51B18-C probe: measured design/customization, next depth.

Muted/disabled/placeholder/semantic-tint contrast on every ground,
announcement banner types, forced-colors, CLS on look switch,
geometry at fold/phone/desktop extremes, owner laws. Run:
TMPDIR=/dev/shm/p51b18c CB_SHOTS=/dev/shm/p51b18c \
  ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b18_c_ui.py
"""
from __future__ import annotations
import json, sys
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

TOKENS = r"""() => {
 const parse=c=>{const m=String(c).match(/-?[\d.]+/g);return m?m.map(Number):null;};
 const lum=rgb=>{const f=v=>{v/=255;return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4);};
   return 0.2126*f(rgb[0])+0.7152*f(rgb[1])+0.0722*f(rgb[2]);};
 const comp=(fg,bg)=>{const a=fg.length>3?fg[3]:1;return [0,1,2].map(i=>fg[i]*a+bg[i]*(1-a));};
 const ratio=(fg,bg)=>{if(!fg||!bg)return null;const l1=lum(comp(fg,bg)),l2=lum(bg);
   return Math.round((Math.max(l1,l2)+0.05)/(Math.min(l1,l2)+0.05)*100)/100;};
 const el=document.createElement('div');el.style.display='none';document.body.appendChild(el);
 const tok=n=>{el.style.color='';el.style.color=`var(${n})`;return parse(getComputedStyle(el).color);};
 const grounds={base:tok('--bg-base'),surface:tok('--bg-surface'),
   elevated:tok('--bg-elevated'),elev3:tok('--bg-elevated-3'),
   code:tok('--code-block-bg'),bubble:tok('--user-bubble'),
   input:tok('--input-bg'),hover:tok('--bg-hover'),active:tok('--bg-active')};
 const out={grounds:{}};
 for(const [g,bg] of Object.entries(grounds)){
   const eff=comp(bg,grounds.base);
   out.grounds[g]={primary:ratio(tok('--text-primary'),eff),
     secondary:ratio(tok('--text-secondary'),eff),
     tertiary:ratio(tok('--text-tertiary'),eff),
     disabled:ratio(tok('--text-disabled'),eff),
     accent:ratio(tok('--accent'),eff)};}
 const base=grounds.base;
 for(const n of ['danger','success','warning','info','reasoning']){
   const soft=tok(`--${n}-soft`);
   out[n+'TextOnSoft']=soft?ratio(tok('--text-primary'),comp(soft,base)):null;
   out[n+'OnSoft']=soft?ratio(tok('--'+n),comp(soft,base)):null;
   out[n+'OnBase']=ratio(tok('--'+n),base);}
 // --accent-soft is a stronger accent TEXT colour, not a ground.
 const tint=a=>{const ac=tok('--accent');
   return comp([ac[0],ac[1],ac[2],a],base);};
 out.accentSoftOnBase=ratio(tok('--accent-soft'),base);
 out.accentSoftOnTint=ratio(tok('--accent-soft'),tint(0.14));
 out.primaryOnAccentSoft=ratio(tok('--text-primary'),tok('--accent-soft'));
 out.onAccentOnSoft=ratio(tok('--on-accent'),tok('--accent-soft'));
 for(const op of [1,0.35]){
   const g=comp([...tok('--accent-soft').slice(0,3),op],base);
   out['gradient'+op]={primary:ratio(tok('--text-primary'),g),
     secondary:ratio(tok('--text-secondary'),g)};}
 out.onDanger=ratio(tok('--on-danger'),tok('--danger'));
 out.onDangerStrong=ratio(tok('--on-danger'),tok('--danger-strong'));
 out.borderControl=ratio(tok('--border-control'),base);
 out.borderControlSurface=ratio(tok('--border-control'),comp(grounds.surface,base));
 out.borderStrong=ratio(tok('--border-strong'),base);
 out.scrollbar=ratio(tok('--scrollbar'),base);
 // rendered placeholder + disabled send + banner
 const ta=document.querySelector('#messageInput');
 if(ta){const cs=getComputedStyle(ta,'::placeholder');
   out.placeholder={color:cs.color,opacity:cs.opacity,
     ratio:ratio(parse(cs.color),comp(grounds.input,base))};}
 const send=document.querySelector('#sendBtn');
 if(send){const cs=getComputedStyle(send);
   out.send={bg:cs.backgroundColor,fg:cs.color,opacity:cs.opacity,
     disabled:send.disabled,empty:send.dataset.empty,
     ratio:ratio(parse(cs.color),comp(parse(cs.backgroundColor),base))};}
 el.remove(); return out;
}"""

RENDERED = r"""() => {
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
 const av=document.createElement('span');av.className='hub-avatar';
 av.dataset.avatarColor='indigo';av.textContent='A';
 document.body.appendChild(av);
 const acs=getComputedStyle(av);
 const avatar=ratio(parse(acs.color),
   comp(parse(acs.backgroundColor),base));
 const avBg=acs.backgroundColor; av.remove();
 // Gradient top-centre stop from the rendered ::before.
 const cv=document.querySelector('.chat-view');
 const cs=cv?getComputedStyle(cv,'::before'):null;
 const bgImg=cs?cs.backgroundImage:'';
 const op=cs?parseFloat(cs.opacity):1;
 let stop=null;
 let m=bgImg.match(/rgba?\(([^)]+)\)/);
 if(m){const v=m[1].split(',').map(Number);
   stop=[v[0],v[1],v[2],(v.length>3?v[3]:1)*op];}
 else{m=bgImg.match(/color\(srgb\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)(?:\s*\/\s*([\d.]+))?\)/);
   if(m)stop=[+m[1]*255,+m[2]*255,+m[3]*255,
     (m[4]===undefined?1:+m[4])*op];}
 const ground=stop?comp(stop,base):base;
 const out={avatar, avBg, bgImg:bgImg.slice(0,140), opacity:op, stop,
   gradPrimary:ratio(tok('--text-primary'),ground),
   gradSecondary:ratio(tok('--text-secondary'),ground)};
 probe.remove(); return out;
}"""

def run(furl, burl):
    import probe_fix8_uiux as base
    base.api(burl, "/api/auth/register",
             {"username": "p51b18cprobe",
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
        f29.login(p, furl, "p51b18cprobe"); p.wait_for_timeout(1500)
        p.evaluate(SET, DEFAULT)

        # 1. Token contrast matrix per theme.
        for theme in ["light", "dark", "oled", "contrast"]:
            p.evaluate(SET, {"theme": theme, "customThemeTokens": "{}",
                             "accentColor": "amber"})
            m = p.evaluate(TOKENS)
            print(f"TOKENS {theme} " + json.dumps(m), flush=True)
            bad = {g: v for g, v in m["grounds"].items()
                   if min(v["primary"], v["secondary"],
                          v["tertiary"]) < 4.5}
            check(f"tokens {theme}: primary/secondary/tertiary >=4.5 "
                  f"on all grounds", not bad, str(bad))
            sem = [m[k] for k in m if k.endswith("TextOnSoft")
                   and m[k] is not None]
            sem += [m[k] for k in m if k.endswith("OnSoft")
                    and m[k] is not None]
            check(f"tokens {theme}: text on semantic soft >=4.5, "
                  f"placeholder >=4.5, on-danger >=4.5",
                  min(sem) >= 4.5 and m["placeholder"]["ratio"] >= 4.5
                  and m["onDanger"] >= 4.5 and m["onDangerStrong"] >= 4.5,
                  f"sem={sem} ph={m['placeholder']} od={m['onDanger']}"
                  f"/{m['onDangerStrong']}")
            check(f"tokens {theme}: control border >=3 on base+surface",
                  m["borderControl"] >= 3
                  and m["borderControlSurface"] >= 3,
                  f"{m['borderControl']}/{m['borderControlSurface']}")
        # Accent presets: accent text on base + soft.
        for accent in ["amber", "blue", "teal", "leaf", "plum", "clay"]:
            for theme in ["light", "dark"]:
                p.evaluate(SET, {"theme": theme, "accentColor": accent,
                                 "customThemeTokens": "{}"})
                m = p.evaluate(TOKENS)
                print(f"ACCENT {theme} {accent} base="
                      f"{m['grounds']['base']['accent']} softText="
                      f"{m['accentSoftOnBase']}/{m['accentSoftOnTint']} "
                      f"avatarIndigo={m['primaryOnAccentSoft']} "
                      f"grad1={m['gradient1']} grad.35={m['gradient0.35']}",
                      flush=True)
                check(f"accent {theme}/{accent}: accent+soft text "
                      f">=4.5 base+tint",
                      m["grounds"]["base"]["accent"] >= 4.5
                      and m["accentSoftOnBase"] >= 4.5
                      and m["accentSoftOnTint"] >= 4.5,
                      f"{m['grounds']['base']['accent']}/"
                      f"{m['accentSoftOnBase']}/{m['accentSoftOnTint']}")
                pass
        # 1b. Rendered indigo avatar + gradient background (opacity 1,
        #     schema promises text readable at every strength).
        for theme in ["light", "dark", "oled"]:
            for accent in ["amber", "blue", "clay"]:
                p.evaluate(SET, {"theme": theme, "accentColor": accent,
                                 "customThemeTokens": "{}",
                                 "chatBackground": "gradient",
                                 "chatBackgroundOpacity": 1,
                                 "backgroundScope": "chat"})
                r = p.evaluate(RENDERED)
                print(f"RENDERED {theme} {accent} {r}", flush=True)
                check(f"rendered {theme}/{accent}: avatar+gradient "
                      f"text >=4.5 at opacity 1",
                      r["avatar"] >= 4.5 and r["gradPrimary"] >= 4.5
                      and r["gradSecondary"] >= 4.5, str(r))
        # Custom image background: scrim present in chat scope too.
        p.evaluate(SET, dict(DEFAULT, chatBackground="image",
                             chatBackgroundOpacity=1,
                             chatBackgroundImage="data:image/svg+xml,"
                             "%3Csvg xmlns='http://www.w3.org/2000/svg' "
                             "width='8' height='8'%3E%3Crect width='8' "
                             "height='8' fill='%23000'/%3E%3C/svg%3E"))
        img = p.evaluate("""() => {const e=document.querySelector(
          '.chat-view'); if(!e) return null;
          const cs=getComputedStyle(e,'::before');
          return {bg:cs.backgroundImage.slice(0,160),
                  opacity:cs.opacity};}""")
        print(f"IMAGEBG {img}", flush=True)
        check("image background chat scope: readability scrim layer",
              bool(img) and "linear-gradient" in img["bg"], str(img))
        p.evaluate(SET, DEFAULT)

        # 2. Announcement banner: all types, long text, fold+phone.
        for btype in ["info", "success", "warning"]:
            p.evaluate(SET, {"announcementBanner":
                             "A very long announcement that must wrap "
                             "cleanly without pushing anything off "
                             "screen on a narrow fold phone today",
                             "announcementBannerType": btype})
            for w, h in [(390, 844), (280, 653)]:
                p.set_viewport_size({"width": w, "height": h})
                p.wait_for_timeout(500)
                m = p.evaluate(AUDIT)
                ban = p.evaluate("""() => {const e=document.querySelector(
                  '.announcement-banner'); if(!e) return null;
                  const r=e.getBoundingClientRect(),cs=getComputedStyle(e);
                  return {l:r.left,r:r.right,t:r.top,b:r.bottom,
                    bg:cs.backgroundColor,fg:cs.color,type:e.dataset.type,
                    btn:!!e.querySelector('button')};}""")
                print(f"BANNER {btype} {w} {ban} off={m['off'][:3]} "
                      f"overflow={m['overflow']}", flush=True)
                check(f"banner {btype} {w}: on-screen, overflow 0",
                      ban and ban["l"] >= -1 and ban["r"] <= w + 1
                      and m["overflow"] <= 1 and not m["off"],
                      str(m["off"][:3]))
        p.evaluate(SET, dict(DEFAULT, announcementBanner=""))
        p.set_viewport_size({"width": 1280, "height": 900})
        p.wait_for_timeout(400)

        # 3. Forced colors (Windows high contrast).
        p.emulate_media(forced_colors="active")
        p.wait_for_timeout(600)
        p.keyboard.press("Tab"); p.wait_for_timeout(200)
        fc = p.evaluate("""() => {
          const q=s=>document.querySelector(s);
          const info=e=>{if(!e)return null;const cs=getComputedStyle(e);
            const r=e.getBoundingClientRect();
            return {bg:cs.backgroundColor,fg:cs.color,
              border:cs.borderTopColor+' '+cs.borderTopWidth,
              outline:cs.outlineStyle+' '+cs.outlineWidth,
              w:r.width,h:r.height,vis:e.checkVisibility()};};
          const send=q('#sendBtn'); send?.focus();
          return {send:info(send), mic:info(q('#micBtn')),
            composer:info(q('#composer')), input:info(q('#messageInput')),
            sidebar:info(q('#sidebar')), tab:info(q('.tab-item, .tab')),
            bodyBg:getComputedStyle(document.body).backgroundColor};}""")
        m = p.evaluate(AUDIT)
        print(f"FORCED {json.dumps(fc)} off={m['off'][:3]} "
              f"overflow={m['overflow']}", flush=True)
        check("forced-colors: send/mic/composer visible, overflow 0",
              fc["send"] and fc["send"]["vis"] and fc["mic"]
              and fc["mic"]["vis"] and m["overflow"] <= 1
              and not m["off"], str(m["off"][:3]))
        check("forced-colors: focused send has visible outline",
              fc["send"] and "solid" in fc["send"]["outline"]
              and not fc["send"]["outline"].startswith("none"),
              str(fc["send"]))
        p.emulate_media(forced_colors="none")
        p.wait_for_timeout(400)

        # 4. CLS: reload with saved look + theme-only switch (a look
        #    switch itself is a user-initiated layout change).
        p.evaluate(SET, DEFAULT); p.wait_for_timeout(600)
        p.reload(); p.wait_for_timeout(2500)
        cls0 = p.evaluate("window.__cls")
        print(f"CLS reload default {cls0:.4f}", flush=True)
        check("CLS reload default look < 0.1", cls0 < 0.1, str(cls0))
        p.evaluate(SET, b15.MAXLOOK); p.wait_for_timeout(600)
        p.reload(); p.wait_for_timeout(2500)
        cls = p.evaluate("window.__cls")
        print(f"CLS reload maxlook {cls:.4f} "
              f"{p.evaluate('window.__shifts')}", flush=True)
        check("CLS reload with max look < 0.1", cls < 0.1, str(cls))
        p.evaluate(SET, DEFAULT); p.wait_for_timeout(600)
        p.evaluate("window.__cls=0")
        p.evaluate(SET, {"theme": "dark"}); p.wait_for_timeout(900)
        cls = p.evaluate("window.__cls")
        print(f"CLS theme-only switch {cls:.4f}", flush=True)
        check("CLS theme-only switch < 0.1", cls < 0.1, str(cls))
        p.evaluate(SET, DEFAULT); p.wait_for_timeout(400)

        # 5. Geometry extremes + owner laws.
        for label, kv, w, h in [
                ("maxlook-fold-land", b15.MAXLOOK, 653, 280),
                ("default-fold-land", DEFAULT, 653, 280),
                ("maxlook-phone-land", b15.MAXLOOK, 844, 390),
                ("default-phone-land", DEFAULT, 844, 390),
                ("maxlook-desktop", b15.MAXLOOK, 1440, 900),
                ("minlook-desktop", b15.MINLOOK, 1440, 900)]:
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
          const msg=q('.msg.assistant .msg-body, .assistant-response');
          return {send:box(q('#sendBtn')), mic:box(q('#micBtn')),
            tabBg:tabStrip?getComputedStyle(tabStrip).backgroundColor:null,
            tabText:(tabStrip?.textContent||'').slice(0,80),
            sidebarKids:[...document.querySelectorAll(
              '#sidebar > *')].map(e=>e.id||e.className.toString().slice(0,30)),
            logo:box(q('#sidebar img, .sidebar-logo img, .brand-logo img'))};}""")
        print(f"LAWS {json.dumps(laws)}", flush=True)
        check("owner laws: mic beside send (same row, left of send)",
              laws["mic"] and laws["send"]
              and laws["mic"][1] <= laws["send"][0] + 2
              and abs(laws["mic"][2] - laws["send"][2]) <= 12, str(laws))
        check("owner laws: no 'Sangam' text in top tab row",
              "Sangam" not in (laws["tabText"] or ""), laws["tabText"])

        browser.close()
    real = [e for e in errors if "localStorage" not in e]
    check("zero page errors", not real, "; ".join(real[:3]))
    failed = [c for c in CHECKS if not c[1]]
    print(f"\n{len(CHECKS) - len(failed)}/{len(CHECKS)} PASS")
    return 1 if failed else 0

if __name__ == "__main__":
    harness.run = run
    harness.main()
