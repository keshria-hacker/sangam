"""FIX14-UI probe: composer/sidebar/tabs/welcome/login/settings geometry.

States fix13 did not centre: attachment chips, slash menu, format row,
typed/multiline, dark, RTL, focus/hover stability, palette, shortcuts,
toast, confirm, settings row alignment, many-tab overflow, widths
1440..320. Real backend + Chromium, internal shots only.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix14_ui.py
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
from playwright.sync_api import sync_playwright

SHOTS = Path(os.environ.get("F14_SHOTS", "/tmp/fix14ui")); SHOTS.mkdir(parents=True, exist_ok=True)

BOX = r"""
window.__box = el => { if(!el) return null; const r=el.getBoundingClientRect(), s=getComputedStyle(el);
  if(r.width===0||r.height===0||s.display==='none'||s.visibility==='hidden') return null;
  return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
   right:Math.round(r.right),bottom:Math.round(r.bottom),cx:Math.round(r.x+r.width/2),
   cy:Math.round(r.y+r.height/2),font:s.fontSize,lh:s.lineHeight,radius:s.borderRadius,
   bg:s.backgroundColor,color:s.color,op:s.opacity,pad:s.padding,border:s.borderTopWidth+' '+s.borderTopColor,
   shadow:s.boxShadow.slice(0,60),outline:s.outlineWidth+' '+s.outlineStyle+' '+s.outlineColor,
   text:(el.innerText||el.getAttribute('aria-label')||el.placeholder||'').trim().replace(/\s+/g,' ').slice(0,48)}; };
window.__qa = s => [...document.querySelectorAll(s)];
window.__vis = el => !!window.__box(el);
"""

MEASURE = r"""() => { const q=s=>document.querySelector(s), B=window.__box, qa=window.__qa;
 const ctrls=qa('#composer .composer-controls > *, #composer .composer-actions > *').filter(window.__vis)
   .map(el=>({id:el.id||el.className.toString().slice(0,26),...B(el)}));
 return {vw:innerWidth,vh:innerHeight,overflow:document.documentElement.scrollWidth-innerWidth,
  theme:document.documentElement.getAttribute('data-theme'),dir:document.documentElement.dir,
  sidebar:B(q('#sidebar')),newChat:B(q('#newChatBtn')),search:B(q('#searchChats')),
  searchWrap:B(q('.sidebar-search, .search-wrap')),hist:qa('#chatHistory > *').filter(window.__vis).slice(0,3).map(B),
  profile:B(q('#profileSection')),profileAvatar:B(q('#profileAvatar')),
  tabStrip:B(q('#tabStrip')),tabs:qa('#tabStrip .tab, #toolTabList .tab').filter(window.__vis).map(B),
  tabAdd:B(q('#tabAdd')),toggle:B(q('#sidebarToggle')),
  welcome:B(q('#welcomeScreen')),composer:B(q('#composer')),wrap:B(q('.composer-wrap')),
  column:B(q('#chatColumn')),messages:B(q('#messages')),ta:B(q('#messageInput')),
  ctrls,fileChips:B(q('#fileChips')),chips:qa('#fileChips > *').filter(window.__vis).map(B),
  send:B(q('#sendBtn')),stop:B(q('#stopBtn')),scrollBtn:B(q('#scrollBottomBtn')),
  slash:B(q('.slash-menu, [class*=slash]')),formatRow:B(q('.format-toolbar, .composer-format, [class*=format-bar]')),
  active:document.activeElement?.id||document.activeElement?.className?.toString().slice(0,30),
  cls:Math.round((window.__cls||0)*1000)/1000}; }"""

SETTINGS = r"""() => { const q=s=>document.querySelector(s), B=window.__box, qa=window.__qa;
 const root=q('#toolViewBody')||document.body;
 const rows=qa('.setting-row, .settings-row, [class*=setting-item]').filter(window.__vis);
 const heads=qa('#toolViewBody h1,#toolViewBody h2,#toolViewBody h3').filter(window.__vis).slice(0,10).map(B);
 const nav=qa('.settings-nav button, .settings-nav a, [class*=settings-nav] button').filter(window.__vis);
 const inputs=qa('#toolViewBody input, #toolViewBody select, #toolViewBody textarea').filter(window.__vis);
 const btns=qa('#toolViewBody button').filter(window.__vis);
 const hist=(arr,key)=>{const m={};for(const e of arr){const v=e[key];m[v]=(m[v]||0)+1}return m};
 const rowInfo=rows.slice(0,14).map(el=>{const ctrl=el.querySelector('input,select,textarea,button,.switch,.toggle');
   return {row:B(el),ctrl:B(ctrl)};});
 return {overflow:document.documentElement.scrollWidth-innerWidth,
  title:B(q('#toolViewTitle')),body:B(q('#toolViewBody')),heads,
  navN:nav.length,nav:nav.slice(0,8).map(B),
  rowN:rows.length,rows:rowInfo,
  inputN:inputs.length,inputH:hist(inputs.map(B).filter(Boolean),'h'),
  inputRadius:hist(inputs.map(B).filter(Boolean),'radius'),
  inputFont:hist(inputs.map(B).filter(Boolean),'font'),
  btnN:btns.length,btnH:hist(btns.map(B).filter(Boolean),'h'),
  btnRadius:hist(btns.map(B).filter(Boolean),'radius'),
  btnFont:hist(btns.map(B).filter(Boolean),'font'),
  smallBtns:btns.map(B).filter(b=>b&&b.h<32).slice(0,10),
  tinyText:qa('#toolViewBody *').filter(el=>window.__vis(el)&&[...el.childNodes].some(n=>n.nodeType===3&&n.textContent.trim().length>2)
    &&parseFloat(getComputedStyle(el).fontSize)<12).slice(0,10)
    .map(el=>getComputedStyle(el).fontSize+' '+(el.innerText||'').trim().slice(0,30)+' '+(el.className||'').toString().slice(0,30))}; }"""

GENERIC = r"""(sel) => { const B=window.__box, qa=window.__qa;
 const root=document.querySelector(sel)||document.body;
 const els=[...root.querySelectorAll('button,a,input,select,textarea,[role=button],[role=tab],[role=switch]')]
   .filter(window.__vis).map(el=>({id:el.id||el.className.toString().slice(0,26),...B(el)}));
 const radii={},fonts={},heights={};
 for(const e of els){radii[e.radius]=(radii[e.radius]||0)+1;fonts[e.font]=(fonts[e.font]||0)+1;heights[e.h]=(heights[e.h]||0)+1;}
 return {n:els.length,radii,fonts,heights,
  small:els.filter(e=>e.h<36||e.w<24).slice(0,14),
  overflow:document.documentElement.scrollWidth-innerWidth}; }"""

def show_m(p, tag):
    m = p.evaluate(MEASURE)
    print(f"\n== {tag} {m['vw']}x{m['vh']} ovf={m['overflow']} cls={m['cls']} theme={m['theme']} dir={m['dir']} active={m['active']}")
    for k in ["sidebar","toggle","newChat","search","profile","tabStrip","tabAdd","welcome",
              "column","messages","composer","wrap","ta","fileChips","send","stop","scrollBtn","slash","formatRow"]:
        if m.get(k): print(f"  {k}: {m[k]}")
    if m["tabs"]: print("  tabs:", [(t["x"],t["y"],t["w"],t["h"],t["text"][:18]) for t in m["tabs"]])
    if m["ctrls"]: print("  ctrls:", [(c["id"],c["x"],c["y"],c["w"],c["h"],c["cy"],c["radius"],c["font"],c["text"][:20]) for c in m["ctrls"]])
    if m["chips"]: print("  chips:", m["chips"])
    if m["hist"]: print("  hist:", [(h["x"],h["y"],h["w"],h["h"],h["text"][:24]) for h in m["hist"]])
    return m

def run(furl, burl):
    base.api(burl, "/api/auth/register", {"username": "fix14ui", "password": "Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        def ctx(w,h,touch=False,**kw):
            c=browser.new_context(viewport={"width":w,"height":h},has_touch=touch,is_mobile=touch,
                                  service_workers="block",**kw)
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            c.add_init_script(base.CLS_INIT); c.add_init_script(BOX); return c

        # welcome + login geometry at desktop/phone
        for w,h in [(1280,900),(390,844)]:
            c=ctx(w,h,touch=w<500); p=c.new_page(); errs=[]
            p.on("pageerror",lambda e:errs.append(str(e)[:100]))
            p.goto(furl,wait_until="domcontentloaded"); p.wait_for_timeout(1200)
            print(f"\n== WELCOME {w}x{h} errs={errs[:2]}",
                  p.evaluate(r"""()=>{const B=window.__box,q=s=>document.querySelector(s);
                   return {ovf:document.documentElement.scrollWidth-innerWidth,card:B(q('.auth-card')),
                    begin:B(q('#authBegin')),lang:B(q('#authWelcomeLang')),greet:B(q('#authWelcomeGreeting')),
                    art:B(q('#authWelcomeFrame')),hint:B(q('#authWelcomeHint'))}}"""))
            p.screenshot(path=str(SHOTS/f"welcome-{w}.png"))
            p.get_by_role("button",name="Begin").click(); p.wait_for_timeout(500)
            print(f"== LOGIN {w}x{h}",
                  p.evaluate(r"""()=>{const B=window.__box,q=s=>document.querySelector(s);
                   return {ovf:document.documentElement.scrollWidth-innerWidth,card:B(q('.auth-card')),
                    user:B(q('#authUsername')),pass:B(q('#authPassword')),submit:B(q('#authSubmit')),
                    forgot:B(q('#authForgotLink')),back:B(q('#authBackToWelcome')),title:B(q('#authTitle'))}}"""))
            p.screenshot(path=str(SHOTS/f"login-{w}.png")); c.close()

        c=ctx(1280,900); p=c.new_page(); errs=[]
        p.on("pageerror",lambda e:errs.append(str(e)[:100]))
        base.login_ui(p,furl,"fix14ui"); p.wait_for_timeout(1200)
        print("login errs",errs[:3])
        show_m(p,"CHAT EMPTY")
        p.screenshot(path=str(SHOTS/"chat-empty.png"))

        # hover stability: composer controls + sidebar rows + tabs
        before=p.evaluate(MEASURE)
        for sel in ["#attachBtn","#composerMoreBtn","#sendBtn","#newChatBtn","#tabAdd"]:
            try:
                p.locator(sel).first.hover(); p.wait_for_timeout(350)
                after=p.evaluate(MEASURE)
                b={x["id"]:(x["x"],x["y"],x["w"],x["h"]) for x in before["ctrls"]}
                a={x["id"]:(x["x"],x["y"],x["w"],x["h"]) for x in after["ctrls"]}
                moved={k:(b.get(k),a.get(k)) for k in a if b.get(k)!=a.get(k)}
                hov=p.evaluate(f"()=>window.__box(document.querySelector({json.dumps(sel)}))")
                print(f"HOVER {sel}: moved={moved} composerH {before['composer']['h']}->{after['composer']['h']} el={hov}")
            except Exception as e: print("hover",sel,"err",str(e)[:90])
        p.mouse.move(640,300); p.wait_for_timeout(300)

        # focus-visible walk from composer
        p.locator("#messageInput").click(); p.wait_for_timeout(300)
        print("FOCUS ta",p.evaluate("()=>window.__box(document.querySelector('#composer'))"),
              p.evaluate("()=>window.__box(document.querySelector('#messageInput'))"))
        seen=[]
        for i in range(14):
            p.keyboard.press("Tab"); p.wait_for_timeout(180)
            seen.append(p.evaluate(r"""()=>{const el=document.activeElement,B=window.__box;
              return {id:el.id||el.className.toString().slice(0,24),box:B(el),
               name:(el.getAttribute('aria-label')||el.innerText||'').trim().slice(0,24)}}"""))
        print("TAB WALK",json.dumps(seen))

        # typed + token counter + send state
        p.locator("#messageInput").fill("Plan a two day Jaipur trip under 8000 rupees")
        p.wait_for_timeout(500); show_m(p,"TYPED")
        # multiline growth + internal scroll
        p.locator("#messageInput").fill("\n".join(f"line {i} of a long draft that keeps going" for i in range(14)))
        p.wait_for_timeout(500); m=show_m(p,"MULTILINE 14")
        print(" ta scroll",p.evaluate("()=>{const t=document.querySelector('#messageInput');return {sh:t.scrollHeight,ch:t.clientHeight,oy:getComputedStyle(t).overflowY}}"))
        p.screenshot(path=str(SHOTS/"multiline.png"))
        p.locator("#messageInput").fill(""); p.wait_for_timeout(400)

        # slash menu
        p.locator("#messageInput").click(); p.keyboard.type("/"); p.wait_for_timeout(700)
        show_m(p,"SLASH")
        print(" slash dom",p.evaluate(r"""()=>window.__qa('[class*=slash],[role=listbox],[role=menu]')
          .filter(window.__vis).map(el=>({cls:el.className.toString().slice(0,40),...window.__box(el),
           items:[...el.querySelectorAll('button,[role=option],li')].filter(window.__vis).slice(0,6).map(window.__box)}))"""))
        p.screenshot(path=str(SHOTS/"slash.png"))
        p.keyboard.press("Escape"); p.wait_for_timeout(300)
        print(" slash after esc active/value",p.evaluate("()=>({a:document.activeElement.id,v:document.querySelector('#messageInput').value})"))
        p.locator("#messageInput").fill(""); p.wait_for_timeout(300)

        # attachment chips via real file input
        att=Path("/tmp/fix14-note.txt"); att.write_text("hello sangam\n")
        att2=Path("/tmp/fix14-a-very-long-attachment-file-name-for-overflow-checking.pdf"); att2.write_bytes(b"%PDF-1.4 fake")
        try:
            p.locator("#fileInput").set_input_files([str(att),str(att2)]); p.wait_for_timeout(900)
            show_m(p,"ATTACHMENTS")
            p.screenshot(path=str(SHOTS/"attachments.png"))
        except Exception as e: print("attach err",str(e)[:140])

        # format toggle if present in More/row
        print(" format candidates",p.evaluate(r"""()=>window.__qa('button').filter(window.__vis)
          .filter(b=>/format/i.test(b.getAttribute('aria-label')||b.innerText||''))
          .map(b=>({id:b.id,...window.__box(b)}))"""))

        # palette + shortcuts + notifications-ish overlays
        for name,keys in [("PALETTE","Control+k"),("SHORTCUTS","Control+/")]:
            try:
                p.keyboard.press(keys); p.wait_for_timeout(700)
                print(name,p.evaluate(r"""()=>window.__qa('[class*=palette],[id*=palette],#shortcutsOverlay,[role=dialog]')
                  .filter(window.__vis).map(el=>({id:el.id,cls:el.className.toString().slice(0,36),...window.__box(el)}))"""),
                  "active",p.evaluate("()=>document.activeElement.id||document.activeElement.className.toString().slice(0,30)"))
                p.screenshot(path=str(SHOTS/f"{name.lower()}.png"))
                p.keyboard.press("Escape"); p.wait_for_timeout(400)
                print(name,"after esc active",p.evaluate("()=>document.activeElement.id||document.activeElement.tagName"))
            except Exception as e: print(name,"err",str(e)[:100])

        # toast geometry (real toast module if reachable)
        print("TOAST",p.evaluate(r"""async()=>{try{const m=await import('/js/shared/toast.js');
          (m.showToast||m.toast||m.default)?.('Saved your settings and preferences for this workspace','success');
          }catch(e){return 'err '+e.message} return 'called'}"""))
        p.wait_for_timeout(600)
        print(" toast dom",p.evaluate(r"""()=>window.__qa('#toastContainer > *, .toast').filter(window.__vis).map(window.__box)"""))
        p.screenshot(path=str(SHOTS/"toast.png"))

        # dark mode (set attribute like appearance.js does, then measure)
        p.evaluate("()=>{document.documentElement.setAttribute('data-theme','dark')}")
        p.wait_for_timeout(500); show_m(p,"DARK CHAT")
        p.screenshot(path=str(SHOTS/"dark.png"))
        p.evaluate("()=>{document.documentElement.setAttribute('data-theme','light')}")
        p.wait_for_timeout(400)

        # RTL composer
        p.evaluate("()=>{document.documentElement.dir='rtl'}"); p.wait_for_timeout(500)
        show_m(p,"RTL CHAT"); p.screenshot(path=str(SHOTS/"rtl.png"))
        p.evaluate("()=>{document.documentElement.dir='ltr'}"); p.wait_for_timeout(400)

        # settings surface
        base.show(p,"settings",1600)
        print("\n== SETTINGS",json.dumps(p.evaluate(SETTINGS),indent=1)[:6000])
        print(" settings generic",p.evaluate(GENERIC,"#toolViewBody"))
        p.screenshot(path=str(SHOTS/"settings.png"))
        # settings sub-pages if nav exists
        nav=p.evaluate(r"""()=>window.__qa('.settings-nav button,[class*=settings-nav] button')
          .filter(window.__vis).map(b=>(b.innerText||'').trim().slice(0,24))""")
        print(" settings nav labels",nav)
        for feat in ["settings.models"]:
            try:
                base.show(p,feat,1500)
                print(f"\n== {feat}",json.dumps(p.evaluate(SETTINGS),indent=1)[:3500])
                p.screenshot(path=str(SHOTS/"settings-models.png"))
            except Exception as e: print(feat,"err",str(e)[:100])

        # back to chat, many tabs overflow
        base.show(p,"home",1200)
        for feat in ["work","create","knowledge","library","settings","work.agents","work.code","work.workflows"]:
            try: base.show(p,feat,700)
            except Exception as e: print("tab",feat,str(e)[:80])
        show_m(p,"MANY TABS")
        p.screenshot(path=str(SHOTS/"many-tabs.png"))
        c.close()

        # widths sweep on chat
        for w,h,touch in [(1440,900,False),(1024,768,False),(800,700,False),(720,450,False),
                          (641,800,False),(640,800,True),(390,844,True),(320,640,True)]:
            c=ctx(w,h,touch=touch); p=c.new_page()
            base.login_ui(p,furl,"fix14ui"); p.wait_for_timeout(1000)
            show_m(p,f"WIDTH {w}")
            print("  generic composer/sidebar",p.evaluate(GENERIC,"#composer"))
            p.screenshot(path=str(SHOTS/f"width-{w}.png")); c.close()
        browser.close()

if __name__ == "__main__":
    base.run = run
    base.main()
