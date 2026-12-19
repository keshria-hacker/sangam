"""FIX20-UI probe: premium placement measurements (1440/1024/768/390).
Real backend + Chromium; internal screenshots only.
Run: F20_SHOTS=/tmp/s20a ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix20_ui.py
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F20_SHOTS", "/tmp/s20a")); SHOTS.mkdir(parents=True, exist_ok=True)

GEO = r"""(sels) => { const out={};
 for(const [k,s] of Object.entries(sels)){
  out[k]=[...document.querySelectorAll(s)].filter(el=>el.checkVisibility&&el.checkVisibility())
   .slice(0,16).map(el=>{const r=el.getBoundingClientRect(),st=getComputedStyle(el);
    return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
     right:Math.round(r.right),bottom:Math.round(r.bottom),font:st.fontSize,lh:st.lineHeight,radius:st.borderRadius,
     pad:st.padding,bg:st.backgroundColor,color:st.color,opacity:st.opacity,gap:st.gap,
     text:(el.innerText||el.getAttribute('aria-label')||el.placeholder||'').trim().replace(/\s+/g,' ').slice(0,48),
     cls:(el.className||'').toString().slice(0,48),id:el.id};});}
 out.vw=innerWidth; out.overflow=document.documentElement.scrollWidth-innerWidth;
 out.active=document.activeElement?.id||document.activeElement?.className||''; return out;}"""

# Outlier audit: every visible button/input/select in main chrome
AUDIT = r"""() => [...document.querySelectorAll('button,input,select,textarea,a[href]')]
 .filter(el=>el.checkVisibility&&el.checkVisibility())
 .map(el=>{const r=el.getBoundingClientRect(),st=getComputedStyle(el);
  return {tag:el.tagName,id:el.id,cls:(el.className||'').toString().slice(0,36),
   text:(el.innerText||el.getAttribute('aria-label')||el.placeholder||'').trim().replace(/\s+/g,' ').slice(0,32),
   x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
   font:st.fontSize,radius:st.borderRadius};})
 .filter(b=>b.w>0&&(b.h<28||b.font==='13.3333px'||b.font==='16px'&&b.tag==='BUTTON'||parseFloat(b.font)<11))"""

def dump(p,label,sels=None):
    print(f"\n-- {label}")
    if sels: print(json.dumps(p.evaluate(GEO,sels)))
    print("AUDIT",json.dumps(p.evaluate(AUDIT)))

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix20ui","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        for w in [int(x) for x in os.environ.get("F20_WIDTHS","1440,390").split(",")]:
            h=900 if w>768 else (844 if w<=390 else 1024); touch=w<=390
            c=browser.new_context(viewport={"width":w,"height":h},has_touch=touch,is_mobile=touch,service_workers="block")
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p=c.new_page(); errs=[]
            p.on("pageerror",lambda e:errs.append(str(e)[:140]))
            p.goto(furl,wait_until="domcontentloaded",timeout=60000); p.wait_for_timeout(1600)
            print(f"\n##### {w}x{h} errs={errs}")
            dump(p,f"welcome {w}",{"h":"h1,h2","btns":"button","links":"a","art":"img,svg,canvas",
                 "shloka":"[class*=shloka],[class*=verse],[class*=welcome] p","body":"body > div"})
            p.screenshot(path=str(SHOTS/f"welcome-{w}.png"))
            try:
                p.get_by_role("button",name="Begin").click(); p.wait_for_timeout(700)
            except Exception as e: print("begin err",e)
            dump(p,f"login {w}",{"card":".auth-card","cardKids":".auth-card > *","inputs":".auth-card input",
                 "labels":".auth-card label","submit":"#authSubmit","btns":".auth-card button,.auth-card a"})
            p.screenshot(path=str(SHOTS/f"login-{w}.png"))
            # wrong password state
            try:
                p.locator("#authUsername").fill("fix20ui"); p.locator("#authPassword").fill("wrong-password-1")
                p.locator("#authSubmit").click(); p.wait_for_timeout(1200)
                dump(p,f"login-error {w}",{"card":".auth-card","err":"[class*=error],[role=alert],.toast","submit":"#authSubmit"})
                p.screenshot(path=str(SHOTS/f"loginerr-{w}.png"))
            except Exception as e: print("loginerr",e)
            p.locator("#authPassword").fill("Probe-Test-Password-123")
            p.locator("#authSubmit").click(); p.wait_for_timeout(3000)
            dump(p,f"empty {w}",{"composer":"#composer","input":"#messageInput","controls":".composer-controls > *",
                 "meta":".composer-meta,.composer-meta > *","send":"#sendBtn","tabs":"#tabStrip .tab","tabAdd":"#tabAdd",
                 "tabbar":"#tabStrip","suggest":".suggestion-card","greet":".welcome-screen h1,.chat-welcome h1",
                 "hints":".welcome-hints,.kbd-hints,[class*=hint]","sidebar":"#sidebar","sideKids":"#sidebar > *",
                 "newChat":"#newChatBtn","search":"#sidebarSearchBtn,#searchChatsBtn,.sidebar-search",
                 "profile":"#profileSection","toggle":"#sidebarToggle,[class*=sidebar-toggle]"})
            p.screenshot(path=str(SHOTS/f"empty-{w}.png"))
            if w==390:
                p.locator("#messageInput").click(); p.keyboard.type("hello phone"); p.wait_for_timeout(400)
                dump(p,"phone typed",{"composer":"#composer","controls":".composer-controls > *","send":"#sendBtn"})
                print("pageerrors",errs); c.close(); continue
            # typed + multiline + long
            p.locator("#messageInput").click(); p.keyboard.type("Plan my day please, in detail"); p.wait_for_timeout(350)
            dump(p,"typed",{"composer":"#composer","input":"#messageInput","controls":".composer-controls > *","meta":".composer-meta > *"})
            p.evaluate("""()=>{const ta=document.querySelector('#messageInput');
              ta.value=Array(8).fill('A long line of planning text for today and tomorrow').join('\\n');
              ta.dispatchEvent(new Event('input',{bubbles:true}));}"""); p.wait_for_timeout(500)
            dump(p,"multiline8",{"composer":"#composer","input":"#messageInput","controls":".composer-controls > *"})
            p.screenshot(path=str(SHOTS/f"multiline-{w}.png"))
            p.evaluate("""()=>{const ta=document.querySelector('#messageInput');ta.value='hi';
              ta.dispatchEvent(new Event('input',{bubbles:true}));}"""); p.wait_for_timeout(300)
            # attach menu
            for name,sel,menu in [("attach","#attachBtn",".attach-menu,#attachMenu,[class*=attach-pop]"),
                                  ("more","#composerMoreBtn","#composerMore"),
                                  ("model","#modelSelectorBtn","#modelDropdown")]:
                try:
                    p.locator(sel).first.click(); p.wait_for_timeout(700)
                    dump(p,name,{"trigger":sel,"menu":menu,"rows":menu+" button,"+menu+" label,"+menu+" [role=menuitem]"})
                    p.screenshot(path=str(SHOTS/f"{name}-{w}.png"))
                    p.keyboard.press("Escape"); p.wait_for_timeout(300)
                except Exception as e: print(name,"err",e); p.keyboard.press("Escape"); p.wait_for_timeout(200)
            # profile menu
            try:
                p.locator("#profileSection").first.click(); p.wait_for_timeout(600)
                dump(p,"profile",{"trigger":"#profileSection","menu":"#profilePopup","rows":"#profilePopup button,#profilePopup a"})
                p.screenshot(path=str(SHOTS/f"profile-{w}.png"))
                p.keyboard.press("Escape"); p.wait_for_timeout(300)
            except Exception as e: print("profile err",e)
            # search chats
            try:
                p.keyboard.press("Control+k"); p.wait_for_timeout(700)
                dump(p,"searchk",{"dlg":".palette-modal,.search-modal,[role=dialog]","rows":".palette-item,[role=dialog] button"})
                p.screenshot(path=str(SHOTS/f"searchk-{w}.png"))
                p.keyboard.press("Escape"); p.wait_for_timeout(300)
            except Exception as e: print("searchk err",e)
            # send message, generating + done states
            try:
                p.locator("#messageInput").click(); p.keyboard.press("Control+a")
                p.keyboard.type("Write a short list about mornings"); p.keyboard.press("Enter"); p.wait_for_timeout(1200)
                dump(p,"generating",{"composer":"#composer","send":"#sendBtn","stop":"[id*=stop],[class*=stop]",
                     "msg":".msg","phase":".msg-phase-status,.thinking,[class*=thinking]"})
                p.screenshot(path=str(SHOTS/f"gen-{w}.png"))
                p.wait_for_timeout(9000)
                dump(p,"msgs",{"tools":".chat-compare-bar","toolBtns":".chat-compare-bar button","msg":".msg",
                     "meta":".msg-meta","metaKids":".msg-meta > *","content":".msg-content",
                     "actions":".msg-actions,.msg-action-btn","composer":"#composer","chips":".chat-followup-chip",
                     "follow":".chat-followups","bubble":".msg.user .msg-content","sideChats":"#sidebar .chat-item"})
                p.screenshot(path=str(SHOTS/f"msgs-{w}.png"))
                # hover assistant actions
                try:
                    p.locator(".msg.assistant, .msg:not(.user)").last.hover(); p.wait_for_timeout(500)
                    dump(p,"msg-hover",{"actions":".msg-action-btn","meta":".msg-meta"})
                except Exception as e: print("hover err",e)
            except Exception as e: print("msg err",e)

            # palette / format / sources / slash / msg-more / settings / dark
            try:
                p.keyboard.press("Control+p"); p.wait_for_timeout(700)
                dump(p,"palette",{"dlg":".palette-modal","kids":".palette-modal > *","rows":".palette-item","modes":".palette-modal button"})
                p.screenshot(path=str(SHOTS/f"palette-{w}.png")); p.keyboard.press("Escape"); p.wait_for_timeout(300)
            except Exception as e: print("palette err",e)
            try:
                p.locator("[data-format-toggle]").first.click(); p.wait_for_timeout(600)
                dump(p,"format",{"composer":"#composer","bar":".format-toolbar,[class*=format-bar],[data-format-bar]","btns":".format-toolbar button,[class*=format] button"})
                p.screenshot(path=str(SHOTS/f"format-{w}.png"))
                p.locator("[data-format-toggle]").first.click(); p.wait_for_timeout(300)
            except Exception as e: print("format err",e)
            try:
                p.locator("#sourcesBtn").click(); p.wait_for_timeout(1500)
                dump(p,"sources",{"composer":"#composer","panel":"#notebookSourcePicker","kids":"#notebookSourcePicker > *","btns":"#notebookSourcePicker button"})
                p.screenshot(path=str(SHOTS/f"sources-{w}.png")); p.keyboard.press("Escape"); p.wait_for_timeout(300)
            except Exception as e: print("sources err",e)
            try:
                p.locator(".msg.assistant .msg-more-btn,.msg .msg-more-btn").last.click(); p.wait_for_timeout(600)
                dump(p,"msgmore",{"menu":".msg-more-menu:not(.hidden)","rows":".msg-more-menu:not(.hidden) button","trigger":".msg-more-btn","composer":"#composer","actions":".msg-actions"})
                p.screenshot(path=str(SHOTS/f"msgmore-{w}.png")); p.keyboard.press("Escape"); p.wait_for_timeout(300)
            except Exception as e: print("msgmore err",e)
            try:
                p.locator("#sidebar .chat-item").first.hover(); p.wait_for_timeout(400)
                dump(p,"chatrow-hover",{"item":"#sidebar .chat-item","btns":"#sidebar .chat-item button"})
                p.locator("#sidebar .chat-item button").first.click(); p.wait_for_timeout(600)
                dump(p,"chatmenu",{"menu":".chat-context-menu","rows":".chat-context-menu button"})
                p.screenshot(path=str(SHOTS/f"chatmenu-{w}.png")); p.keyboard.press("Escape"); p.wait_for_timeout(300)
            except Exception as e: print("chatmenu err",e)
            try:
                p.locator("#profileSection").first.click(); p.wait_for_timeout(500)
                p.locator("#preferencesBtn").click(); p.wait_for_timeout(1500)
                dump(p,"settings",{"tabs":"#tabStrip .tab","heads":"main h1,main h2,.settings-head","nav":"[class*=settings] button","inputs":"main input,main select"})
                p.screenshot(path=str(SHOTS/f"settings-{w}.png"))
            except Exception as e: print("settings err",e)
            try:
                p.evaluate("document.documentElement.dataset.theme='dark'"); p.wait_for_timeout(500)
                p.screenshot(path=str(SHOTS/f"dark-{w}.png"))
                dump(p,"dark",{"composer":"#composer","sidebar":"#sidebar"})
            except Exception as e: print("dark err",e)
            # sidebar collapse
            try:
                p.locator("#sidebarToggle").first.click(); p.wait_for_timeout(700)
                dump(p,"collapsed",{"sidebar":"#sidebar","composer":"#composer","tabs":"#tabStrip .tab","toggle":"#sidebarToggle"})
                p.screenshot(path=str(SHOTS/f"collapsed-{w}.png"))
                p.locator("#sidebarToggle").first.click(); p.wait_for_timeout(700)
            except Exception as e: print("collapse err",e)
            # many tabs overflow
            try:
                for i in range(6):
                    p.locator("#tabAdd").click(); p.wait_for_timeout(450)
                    items=p.locator("#tabPicker .tab-picker-list button")
                    if items.count()>1: items.nth(1).click()
                    p.wait_for_timeout(600)
                dump(p,"manytabs",{"tabs":"#tabStrip .tab","tabbar":"#tabStrip","tabAdd":"#tabAdd","composer":"#composer"})
                p.screenshot(path=str(SHOTS/f"manytabs-{w}.png"))
            except Exception as e: print("manytabs err",e)
            print("pageerrors",errs); c.close()
        browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
