"""FIX22-UI probe: premium placement/buttons/chatbox measured.
Real backend + Chromium; internal screenshots only.
Run: F22_SHOTS=/tmp/s22a ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix22_ui.py
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F22_SHOTS", "/tmp/s22a")); SHOTS.mkdir(parents=True, exist_ok=True)

GEO = r"""(sels) => { const out={};
 for(const [k,s] of Object.entries(sels)){
  out[k]=[...document.querySelectorAll(s)].filter(el=>el.checkVisibility&&el.checkVisibility())
   .slice(0,24).map(el=>{const r=el.getBoundingClientRect(),st=getComputedStyle(el);
    const ic=el.querySelector('i,svg'); const ir=ic?ic.getBoundingClientRect():null;
    return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
     right:Math.round(r.right),bottom:Math.round(r.bottom),cy:Math.round(r.y+r.height/2),
     font:st.fontSize,fw:st.fontWeight,lh:st.lineHeight,radius:st.borderRadius,pad:st.padding,
     bg:st.backgroundColor,color:st.color,opacity:st.opacity,border:st.borderTopWidth+' '+st.borderTopColor,
     outline:st.outlineWidth+' '+st.outlineStyle+' '+st.outlineColor,shadow:st.boxShadow.slice(0,50),
     trans:st.transitionDuration,icon:ir?Math.round(ir.width)+'x'+Math.round(ir.height):undefined,
     disabled:el.disabled||undefined,
     text:(el.innerText||el.getAttribute('aria-label')||el.placeholder||'').trim().replace(/\s+/g,' ').slice(0,40),
     cls:(el.className||'').toString().slice(0,44),id:el.id};});}
 out.vw=innerWidth; out.overflow=document.documentElement.scrollWidth-innerWidth;
 out.active=document.activeElement?.id||(document.activeElement?.className||'').toString().slice(0,40); return out;}"""

def dump(p,label,sels):
    print(f"\n-- {label}"); print(json.dumps(p.evaluate(GEO,sels)))

CHAT={"composer":"#composer","input":"#messageInput","controls":".composer-controls > *",
 "ctrlBtns":".composer-controls button","meta":".composer-meta > *","send":"#sendBtn",
 "tabs":".tab-bar button,.top-tabs button,[class*=tab-strip] button",
 "sidebarBtns":".sidebar button","brand":".sidebar-brand,.brand",
 "welcome":".welcome-screen","greet":".welcome-greeting,.welcome-screen h1,.welcome-screen h2",
 "suggest":".suggestion-card,.suggestion-chip,[class*=suggest] button,[class*=starter] button",
 "hints":".welcome-hints > *","header":".chat-header,.topbar,header",
 "histItems":".history-item,.chat-history-item,[class*=history] [class*=item]"}

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix22ui","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        for w in [int(x) for x in os.environ.get("F22_WIDTHS","1440,1024,768,390").split(",")]:
            h=900 if w>768 else (844 if w<=390 else 1024); touch=w<=390
            c=browser.new_context(viewport={"width":w,"height":h},has_touch=touch,is_mobile=touch,service_workers="block")
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p=c.new_page(); errs=[]
            p.on("pageerror",lambda e:errs.append(str(e)[:140]))
            p.goto(furl,wait_until="domcontentloaded",timeout=60000); p.wait_for_timeout(1500)
            dump(p,f"welcome-screen {w}",{"card":".welcome-card,.welcome-screen","btns":"button","inputs":"input"})
            p.screenshot(path=str(SHOTS/f"welcome-{w}.png"))
            try: p.get_by_role("button",name="Begin").click(); p.wait_for_timeout(600)
            except Exception as e: print("begin err",e)
            dump(p,f"login {w}",{"card":".auth-card,[class*=auth]","btns":"button","inputs":"input","links":"a"})
            p.locator("#authUsername").fill("fix22ui"); p.locator("#authPassword").fill("Probe-Test-Password-123")
            p.locator("#authSubmit").click(); p.wait_for_timeout(3000)
            print(f"\n##### {w}x{h} errs={errs}")
            dump(p,f"chat-empty {w}",CHAT); p.screenshot(path=str(SHOTS/f"chat-{w}.png"))
            if w==390:
                p.locator("#messageInput").click(); p.keyboard.type("hello phone"); p.wait_for_timeout(400)
                dump(p,"phone typed",{"composer":"#composer","ctrlBtns":".composer-controls button","send":"#sendBtn"})
                print("pageerrors",errs); c.close(); continue
            # hover each composer control: state + layout shift of neighbours
            for sel in ["#modelSelectorBtn","#attachBtn","#sourcesBtn","#composerMoreBtn","#sendBtn"]:
                try:
                    before=p.evaluate("()=>{const r=document.querySelector('#composer').getBoundingClientRect();return [r.x,r.y,r.width,r.height]}")
                    p.locator(sel).first.hover(); p.wait_for_timeout(350)
                    dump(p,f"hover {sel}",{"el":sel,"composer":"#composer"})
                    after=p.evaluate("()=>{const r=document.querySelector('#composer').getBoundingClientRect();return [r.x,r.y,r.width,r.height]}")
                    print("composer shift",before,"->",after)
                except Exception as e: print("hover err",sel,e)
            p.mouse.move(10,10); p.wait_for_timeout(300)
            # keyboard tab walk from composer input
            p.locator("#messageInput").click(); p.wait_for_timeout(200)
            for i in range(10):
                p.keyboard.press("Tab"); p.wait_for_timeout(180)
                print("tab",i,json.dumps(p.evaluate("""()=>{const el=document.activeElement,r=el.getBoundingClientRect(),st=getComputedStyle(el);
                  return {id:el.id,cls:(el.className||'').toString().slice(0,40),text:(el.innerText||el.getAttribute('aria-label')||'').trim().slice(0,30),
                  x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
                  outline:st.outlineWidth+' '+st.outlineStyle,shadow:st.boxShadow.slice(0,60),bg:st.backgroundColor}}""")))
            # typed -> send enabled state; selection/scrollbar
            p.locator("#messageInput").click(); p.keyboard.type("Plan my day"); p.wait_for_timeout(350)
            dump(p,"typed",{"composer":"#composer","ctrlBtns":".composer-controls button","meta":".composer-meta > *","send":"#sendBtn"})
            print("selection",p.evaluate("()=>{const s=getComputedStyle(document.querySelector('#messageInput'),'::selection');return s.backgroundColor+' '+s.color}"))
            if w!=1440:
                print("pageerrors",errs); c.close(); continue
            # command palette
            try:
                p.keyboard.press("Control+p"); p.wait_for_timeout(800)
                dump(p,"palette",{"box":".command-palette,[class*=palette]","input":".command-palette input,[class*=palette] input",
                     "rows":".command-palette button,[class*=palette] [role=option],[class*=palette-item]"})
                p.screenshot(path=str(SHOTS/"palette.png")); p.keyboard.press("Escape"); p.wait_for_timeout(400)
            except Exception as e: print("palette err",e)
            # profile menu
            try:
                p.locator(".user-profile,.profile-btn,[class*=profile]").first.click(); p.wait_for_timeout(700)
                dump(p,"profile",{"menu":".profile-menu,[class*=profile-menu],[class*=user-menu]",
                     "rows":".profile-menu button,.profile-menu a,[class*=profile-menu] button"})
                p.screenshot(path=str(SHOTS/"profile.png")); p.keyboard.press("Escape"); p.wait_for_timeout(400)
            except Exception as e: print("profile err",e)
            # send message, inspect message chrome + history item hover actions
            try:
                p.locator("#messageInput").click(); p.keyboard.press("Control+a")
                p.keyboard.type("Show a tiny code block and a small table about mornings")
                p.keyboard.press("Enter"); p.wait_for_timeout(12000)
                dump(p,"msgs",{"msg":".msg","meta":".msg-meta","content":".msg-content","actions":".msg-actions",
                     "actionBtns":".msg-action-btn","composer":"#composer","chips":".chat-followup-chip",
                     "bubble":".msg.user .msg-content","code":".msg-content pre","hist":".history-item,[class*=history-item]"})
                p.screenshot(path=str(SHOTS/"msgs.png"))
                hist=p.locator(".history-item,[class*=history-item]").first
                if hist.count():
                    hist.hover(); p.wait_for_timeout(500)
                    dump(p,"hist-hover",{"hist":".history-item,[class*=history-item]","histBtns":".history-item button,[class*=history-item] button"})
                    p.screenshot(path=str(SHOTS/"hist.png"))
            except Exception as e: print("msg err",e)
            # chat tools row + dialogs
            dump(p,"chat-tools",{"tools":".chat-tool-btn","bar":".chat-tools,.chat-compare-bar,[class*=chat-tool]"})
            for name,sel in [("find","#chatFindBtn"),("instructions","#chatInstructionsBtn"),("branches","#chatBranchesBtn"),("compare","#chatCompareBtn"),("histfilter","#chatHistoryFilters"),("tabpicker","#tabAdd"),("more","#composerMoreBtn"),("model","#modelSelectorBtn")]:
                try:
                    p.locator(sel).first.click(); p.wait_for_timeout(900)
                    dump(p,"open-"+name,{"dlg":"dialog,.modal,.palette,.tab-picker,#composerMore,#modelDropdown","dlgKids":"dialog > *,dialog label,dialog form,dialog fieldset,dialog ol,dialog p",
                         "dlgBtns":"dialog button,.modal button,.palette button,.tab-picker button,#composerMore button,#modelDropdown button",
                         "dlgInputs":"dialog input,dialog select,dialog textarea,.palette input,.tab-picker input,#modelDropdown input",
                         "heads":"[role=dialog] h2,[role=dialog] h3,.modal h2,.palette h2"})
                    p.screenshot(path=str(SHOTS/f"open-{name}.png"))
                    p.keyboard.press("Escape"); p.wait_for_timeout(500)
                except Exception as e: print(name,"err",e); p.keyboard.press("Escape"); p.wait_for_timeout(300)
            # settings via profile
            try:
                p.locator("#profileSection").click(); p.wait_for_timeout(700)
                dump(p,"profile2",{"menu":"[class*=profile] [class*=menu],.account-menu,#accountMenu","rows":"#accountMenu button,.account-menu button,[class*=account] button"})
                p.locator("#accountSettingsBtn").click(); p.wait_for_timeout(1800)
                dump(p,"settings",{"btns":"main button,.settings-page button,[class*=settings] button",
                     "inputs":"main input,main select,[class*=settings] input","heads":"main h1,main h2,main h3"})
                p.screenshot(path=str(SHOTS/"settings.png"))
            except Exception as e: print("settings err",e)
            # dark chat
            try:
                p.evaluate("document.documentElement.dataset.theme='dark'"); p.wait_for_timeout(600)
                p.screenshot(path=str(SHOTS/"dark-settings.png"))
                dump(p,"dark",{"composer":"#composer","btns":"main button"})
            except Exception as e: print("dark err",e)
            print("pageerrors",errs); c.close()
        browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
