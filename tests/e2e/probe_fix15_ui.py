"""FIX15-UI probe: sidebar/tabs/welcome/login/settings/documents/automation.

Angles: sibling-row height/radius/font variance (random placement),
left/right edge clusters, overlaps, clipped controls, small targets,
tiny text, contrast (light+dark), focus outline, auth error state,
profile menu, many tabs. Composer excluded (worker A).
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix15_ui.py
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
from playwright.sync_api import sync_playwright

SHOTS = Path(os.environ.get("F15_SHOTS", "/dev/shm/s15b/shots")); SHOTS.mkdir(parents=True, exist_ok=True)

MEASURE = r"""() => {
 const vis=el=>{try{const r=el.getBoundingClientRect();
   return el.checkVisibility({checkOpacity:false,checkVisibilityCSS:true})
     && r.width>0 && r.height>0 && !el.closest('[aria-hidden="true"],[inert],.sr-only');}
  catch(e){return false;}};
 const name=el=>(el.getAttribute('aria-label')||(el.innerText||'').trim()||el.value||el.placeholder||el.title||'')
   .toString().trim().replace(/\s+/g,' ').slice(0,44);
 const root=document.querySelector('.tool-tab-body:not(.hidden)')||document.body;
 const ctrls=[...root.querySelectorAll('button,input,select,textarea,a[href],summary,[role=tab],[role=switch]')]
   .filter(vis).filter(el=>!el.closest('#composer'));
 const info=ctrls.map(el=>{const r=el.getBoundingClientRect(),s=getComputedStyle(el);
   return {el,n:name(el),cls:(el.className||'').toString().slice(0,40),x:Math.round(r.x),y:Math.round(r.y),
     w:Math.round(r.width),h:Math.round(r.height),right:Math.round(r.right),bottom:Math.round(r.bottom),
     font:s.fontSize,radius:s.borderRadius,parent:el.parentElement};});
 const hist=(arr,k)=>{const m={};for(const e of arr)m[e[k]]=(m[e[k]]||0)+1;return m;};
 // sibling rows: same parent, overlapping y band, differing heights/radii/fonts
 const rows=[];
 const byParent=new Map();
 for(const e of info){if(!byParent.has(e.parent))byParent.set(e.parent,[]);byParent.get(e.parent).push(e);}
 for(const [p,kids] of byParent){
   if(kids.length<2)continue;
   const bands={};
   for(const k of kids){const b=Math.round(k.y/10)*10;(bands[b]=bands[b]||[]).push(k);}
   for(const band of Object.values(bands)){
     if(band.length<2)continue;
     const hs=[...new Set(band.map(k=>k.h))], rs=[...new Set(band.map(k=>k.radius))],
           fs=[...new Set(band.map(k=>k.font))];
     const btns=band.filter(k=>k.el.tagName==='BUTTON'||k.el.tagName==='A'||k.el.tagName==='SELECT'||k.el.tagName==='INPUT');
     if(btns.length>=2 && (hs.length>1||rs.length>1||fs.length>1))
       rows.push({parent:(p.className||p.tagName).toString().slice(0,44),
         kids:band.map(k=>k.n.slice(0,22)+' '+k.w+'x'+k.h+' r'+k.radius+' '+k.font)});
   }}
 // overlaps between controls (not ancestor/descendant)
 const overlaps=[];
 for(let i=0;i<info.length;i++)for(let j=i+1;j<info.length;j++){
   const a=info[i],b=info[j];
   if(a.el.contains(b.el)||b.el.contains(a.el))continue;
   const ox=Math.min(a.right,b.right)-Math.max(a.x,b.x), oy=Math.min(a.bottom,b.bottom)-Math.max(a.y,b.y);
   if(ox>4&&oy>4)overlaps.push(a.n.slice(0,24)+' <> '+b.n.slice(0,24)+' '+ox+'x'+oy);
 }
 const clipped=info.filter(e=>e.x<-2||e.right>innerWidth+2).map(e=>e.n+' x'+e.x+' right'+e.right+' vw'+innerWidth);
 const small=info.filter(e=>!(e.el.tagName==='INPUT'&&['checkbox','radio','range','color'].includes(e.el.type)))
   .filter(e=>e.h<36||e.w<24).map(e=>e.n.slice(0,28)+' '+e.w+'x'+e.h+' .'+e.cls.split(' ')[0]);
 const tiny=[],lowC=[],seenT=new Set(),seenC=new Set();
 const parseRgb=s=>{const m=s.match(/[\d.]+/g);if(!m)return null;const v=m.slice(0,3).map(Number);
   return v.every(x=>x<=1)?v.map(x=>x*255):v;};
 const lum=c=>{const f=v=>{v/=255;return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4);};
   return 0.2126*f(c[0])+0.7152*f(c[1])+0.0722*f(c[2]);};
 const bgOf=el=>{let n=el;while(n){const b=getComputedStyle(n).backgroundColor;
   const m=b.match(/[\d.]+/g);if(m&&(m.length<4||+m[3]>0.9))return parseRgb(b);n=n.parentElement;}
   return [255,255,255];};
 for(const el of root.querySelectorAll('*')){
   if(!vis(el)||el.closest('#composer'))continue;
   const txt=[...el.childNodes].filter(n=>n.nodeType===3).map(n=>n.textContent.trim()).join(' ');
   if(txt.length<2)continue;
   const s=getComputedStyle(el),fs=parseFloat(s.fontSize);
   if(fs<12){const k=fs+txt.slice(0,24);if(!seenT.has(k)){seenT.add(k);tiny.push(fs+'px "'+txt.slice(0,34)+'" '+(el.className||'').toString().slice(0,30));}}
   if(parseFloat(s.opacity)<0.99)continue;
   const fg=parseRgb(s.color);if(!fg)continue;
   const bg=bgOf(el),ratio=(Math.max(lum(fg),lum(bg))+0.05)/(Math.min(lum(fg),lum(bg))+0.05);
   const need=fs>=18||(fs>=14&&+s.fontWeight>=700)?3:4.5;
   if(ratio<need){const k=txt.slice(0,24)+s.color;if(!seenC.has(k)){seenC.add(k);
     lowC.push(ratio.toFixed(2)+' need'+need+' '+fs+'px '+s.color+' on rgb('+bg+') "'+txt.slice(0,34)+'"');}}
 }
 // left edges of cards/sections/toolbars
 const blocks=[...root.querySelectorAll('[class*=card],[class*=panel],[class*=toolbar],[class*=bar],section,fieldset')]
   .filter(vis).map(el=>{const r=el.getBoundingClientRect();
     return {cls:(el.className||'').toString().slice(0,36),x:Math.round(r.x),w:Math.round(r.width),right:Math.round(r.right)};})
   .filter(b=>b.w>200);
 return {vw:innerWidth,overflow:document.documentElement.scrollWidth-innerWidth,ctrlN:info.length,
   radii:hist(info,'radius'),fonts:hist(info,'font'),heights:hist(info,'h'),
   rows:rows.slice(0,10),overlaps:overlaps.slice(0,8),clipped:clipped.slice(0,8),
   small:small.slice(0,16),tiny:tiny.slice(0,12),lowC:lowC.slice(0,12),blocks:blocks.slice(0,14)};
}"""

CHROME = r"""() => {
 const B=s=>{const el=document.querySelector(s);if(!el)return null;const r=el.getBoundingClientRect(),st=getComputedStyle(el);
   if(r.width===0)return null;
   return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
     right:Math.round(r.right),font:st.fontSize,radius:st.borderRadius,
     text:(el.innerText||el.getAttribute('aria-label')||'').trim().replace(/\s+/g,' ').slice(0,40)};};
 const qa=s=>[...document.querySelectorAll(s)].filter(el=>el.checkVisibility())
   .map(el=>{const r=el.getBoundingClientRect(),st=getComputedStyle(el);
     return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
       right:Math.round(r.right),font:st.fontSize,radius:st.borderRadius,op:st.opacity,
       text:(el.innerText||el.getAttribute('aria-label')||el.title||'').trim().replace(/\s+/g,' ').slice(0,34),
       cls:(el.className||'').toString().slice(0,36)};});
 return {vw:innerWidth,overflow:document.documentElement.scrollWidth-innerWidth,
   sidebar:B('#sidebar'),brand:B('.sidebar-brand,.brand,#sidebar .logo-wrap'),newChat:B('#newChatBtn'),
   search:B('#searchChats'),searchWrap:B('.sidebar-search,.search-wrap'),
   histHead:qa('#chatHistory .history-section-label,.history-label,#chatHistory h3'),
   hist:qa('#chatHistory .chat-item').slice(0,4),profile:B('#profileSection'),
   profileBtn:B('#profileBtn,.profile-btn'),avatar:B('#profileAvatar'),
   tabStrip:B('#tabStrip'),tabs:qa('#tabStrip .tab,#toolTabList .tab'),
   tabClose:qa('#tabStrip .tab-close,#toolTabList .tab-close,.tab .tab-close'),
   tabAdd:B('#tabAdd'),toggle:B('#sidebarToggle'),
   sideBtns:qa('#sidebar button').slice(0,14)};
}"""

FEATS = ["settings", "settings.models", "create.documents", "work.automations",
         "work.workflows", "home"]

def show(page, feat, wait=1400):
    page.evaluate(f"async () => {{ const m=await import('/js/features/tabs/tabs.js'); m.showTool({json.dumps(feat)}); }}")
    page.wait_for_timeout(wait)

def report(page, tag):
    m = page.evaluate(MEASURE)
    print(f"\n=== {tag} vw={m['vw']} ovf={m['overflow']} ctrls={m['ctrlN']}")
    print(" radii", m["radii"], "fonts", m["fonts"], "heights", m["heights"])
    for k in ("rows", "overlaps", "clipped", "small", "tiny", "lowC"):
        if m[k]: print(f" {k}:", json.dumps(m[k])[:1400])
    print(" blocks", json.dumps(m["blocks"])[:900])
    return m

def run(furl, burl):
    base.api(burl, "/api/auth/register", {"username": "fix15ui", "password": "Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        # welcome/login incl. error state
        for w, h, touch in [(1440, 900, False), (800, 900, False), (390, 844, True)]:
            c = browser.new_context(viewport={"width": w, "height": h}, has_touch=touch,
                                    is_mobile=touch, service_workers="block")
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p = c.new_page(); errs = []
            p.on("pageerror", lambda e: errs.append(str(e)[:120]))
            p.goto(furl, wait_until="domcontentloaded"); p.wait_for_timeout(1300)
            print(f"\n=== WELCOME {w} errs={errs[:2]}", json.dumps(p.evaluate(CHROME))[:600])
            report(p, f"welcome {w}")
            p.screenshot(path=str(SHOTS / f"welcome-{w}.png"))
            try:
                p.get_by_role("button", name="Begin").click(); p.wait_for_timeout(600)
            except Exception as e:
                print("begin click err", e)
            print(f"=== LOGIN {w}", json.dumps(p.evaluate(r"""()=>{const qa=s=>[...document.querySelectorAll(s)]
              .filter(el=>el.checkVisibility()).map(el=>{const r=el.getBoundingClientRect(),st=getComputedStyle(el);
              return {id:el.id,cls:(el.className||'').toString().slice(0,34),x:Math.round(r.x),y:Math.round(r.y),
              w:Math.round(r.width),h:Math.round(r.height),font:st.fontSize,radius:st.borderRadius,
              text:(el.innerText||el.placeholder||el.getAttribute('aria-label')||'').trim().slice(0,44)};});
              return {card:qa('.auth-card'),ctrls:qa('.auth-card button,.auth-card input,.auth-card select,.auth-card a'),
              labels:qa('.auth-card label')};}"""))[:1800])
            report(p, f"login {w}")
            # wrong password error state
            try:
                p.fill("#authUsername", "fix15ui"); p.fill("#authPassword", "wrong-password-123")
                p.keyboard.press("Enter"); p.wait_for_timeout(1200)
                print(f"=== LOGIN-ERROR {w}", json.dumps(p.evaluate(r"""()=>{const qa=s=>[...document.querySelectorAll(s)]
                  .filter(el=>el.checkVisibility()).map(el=>{const r=el.getBoundingClientRect(),st=getComputedStyle(el);
                  return {id:el.id,cls:(el.className||'').toString().slice(0,34),x:Math.round(r.x),y:Math.round(r.y),
                  w:Math.round(r.width),h:Math.round(r.height),font:st.fontSize,color:st.color,
                  text:(el.innerText||'').trim().replace(/\s+/g,' ').slice(0,90)};});
                  return {err:qa('[class*=auth-error],[role=alert],.auth-msg,#authError'),card:qa('.auth-card'),
                  active:document.activeElement?.id};}"""))[:1200])
                p.screenshot(path=str(SHOTS / f"login-error-{w}.png"))
            except Exception as e:
                print("login error probe err", e)
            c.close()
        # logged-in chrome + surfaces
        for w, h, touch in [(1440, 900, False), (1024, 800, False), (800, 900, False), (390, 844, True)]:
            c = browser.new_context(viewport={"width": w, "height": h}, has_touch=touch,
                                    is_mobile=touch, service_workers="block")
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p = c.new_page(); errs = []
            p.on("pageerror", lambda e: errs.append(str(e)[:120]))
            base.login_ui(p, furl, "fix15ui"); p.wait_for_timeout(1000)
            print(f"\n=== CHROME {w} errs={errs[:2]}", json.dumps(p.evaluate(CHROME))[:2200])
            p.screenshot(path=str(SHOTS / f"chrome-{w}.png"))
            for feat in FEATS:
                try:
                    show(p, feat); report(p, f"{feat} {w}")
                    if w == 1440: p.screenshot(path=str(SHOTS / f"{feat.replace('.','-')}-1440.png"))
                except Exception as e:
                    print(f"\n=== {feat} {w} PROBE-ERR {e}")
            # profile menu
            try:
                show(p, "home", 900)
                p.evaluate("() => document.querySelector('#profileSection button,#profileBtn,.profile-btn,#profileAvatar')?.click()")
                p.wait_for_timeout(700)
                print(f"=== PROFILE-MENU {w}", json.dumps(p.evaluate(r"""()=>{const qa=s=>[...document.querySelectorAll(s)]
                  .filter(el=>el.checkVisibility()).map(el=>{const r=el.getBoundingClientRect(),st=getComputedStyle(el);
                  return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
                  font:st.fontSize,radius:st.borderRadius,text:(el.innerText||'').trim().replace(/\s+/g,' ').slice(0,40)};});
                  return {menu:qa('[class*=profile-menu],[class*=profile-popup],#profileMenu'),
                  items:qa('[class*=profile-menu] button,[class*=profile-popup] button,#profileMenu button')};}"""))[:1600])
                p.screenshot(path=str(SHOTS / f"profile-{w}.png"))
                p.keyboard.press("Escape"); p.wait_for_timeout(300)
            except Exception as e:
                print("profile err", e)
            # focus walk sample (desktop)
            if w == 1440:
                show(p, "settings", 1200)
                p.evaluate("() => document.body.focus()")
                seen = []
                for _ in range(28):
                    p.keyboard.press("Tab"); p.wait_for_timeout(60)
                    seen.append(p.evaluate(r"""()=>{const el=document.activeElement;if(!el)return null;
                      const r=el.getBoundingClientRect(),s=getComputedStyle(el);
                      return {id:el.id,cls:(el.className||'').toString().slice(0,30),
                      text:(el.innerText||el.getAttribute('aria-label')||el.placeholder||'').trim().slice(0,30),
                      x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
                      outline:s.outlineWidth+' '+s.outlineStyle,shadow:s.boxShadow.slice(0,40)};}"""))
                print("=== FOCUS-WALK settings 1440", json.dumps(seen)[:2600])
            print("pageerrors", errs[:4])
            c.close()
        # dark contrast on key surfaces
        c = browser.new_context(viewport={"width": 1440, "height": 900}, service_workers="block",
                                color_scheme="dark")
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p = c.new_page()
        base.login_ui(p, furl, "fix15ui"); p.wait_for_timeout(900)
        p.evaluate("() => {document.documentElement.setAttribute('data-theme','dark');}")
        p.wait_for_timeout(500)
        for feat in ["settings", "create.documents", "work.automations"]:
            show(p, feat); report(p, f"DARK {feat} 1440")
            p.screenshot(path=str(SHOTS / f"dark-{feat.replace('.','-')}.png"))
        c.close()
        browser.close()

if __name__ == "__main__":
    harness.SHOTS = SHOTS; harness.run = run; harness.main()
