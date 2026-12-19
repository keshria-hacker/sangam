"""FIX18-UI probe: welcome/login, sidebar/tabs, composer, menus/dialogs,
messages, screens button variance. Internal shots only.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix18_ui.py
Env: F18_WIDTHS=1440,1024,768,390  F18_SHOTS=/dev/shm/s18ui/shots
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F18_SHOTS", "/dev/shm/s18ui/shots")); SHOTS.mkdir(parents=True, exist_ok=True)

GEO = r"""(sels) => {
 const out={};
 for(const [k,s] of Object.entries(sels)){
   const els=[...document.querySelectorAll(s)].filter(el=>el.checkVisibility&&el.checkVisibility());
   out[k]=els.slice(0,16).map(el=>{const r=el.getBoundingClientRect(),st=getComputedStyle(el);
     return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
       right:Math.round(r.right),bottom:Math.round(r.bottom),font:st.fontSize,lh:st.lineHeight,
       radius:st.borderRadius,pad:st.padding,op:st.opacity,bg:st.backgroundColor,color:st.color,
       border:st.borderTopWidth+' '+st.borderTopColor,shadow:st.boxShadow.slice(0,60),
       text:(el.innerText||el.getAttribute('aria-label')||el.placeholder||'').trim().replace(/\s+/g,' ').slice(0,60),
       cls:(el.className||'').toString().slice(0,50),id:el.id};});}
 out.vw=innerWidth; out.vh=innerHeight; out.overflow=document.documentElement.scrollWidth-innerWidth;
 out.theme=document.documentElement.dataset.theme;
 out.active=document.activeElement?.id||document.activeElement?.className?.toString().slice(0,40);
 return out;}"""

# All visible interactive controls: variance audit
AUDIT = r"""() => {
 const vis=el=>{try{const r=el.getBoundingClientRect();return el.checkVisibility()&&r.width>0&&r.height>0;}catch(e){return false;}};
 const ctrls=[...document.querySelectorAll('button,a[href],input,select,textarea,[role=tab],[role=menuitem]')]
  .filter(vis).map(el=>{const r=el.getBoundingClientRect(),s=getComputedStyle(el);
   return {n:(el.getAttribute('aria-label')||el.innerText||el.placeholder||el.id||'').trim().replace(/\s+/g,' ').slice(0,34),
    id:el.id,cls:(el.className||'').toString().slice(0,40),tag:el.tagName,
    x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
    right:Math.round(r.right),bottom:Math.round(r.bottom),font:s.fontSize,radius:s.borderRadius,
    op:s.opacity,bg:s.backgroundColor,color:s.color,disabled:!!el.disabled};});
 // overlaps between sibling-ish controls (intersection >30% of smaller)
 const ov=[];
 for(let i=0;i<ctrls.length;i++)for(let j=i+1;j<ctrls.length;j++){
   const a=ctrls[i],b=ctrls[j];
   const ix=Math.max(0,Math.min(a.right,b.right)-Math.max(a.x,b.x));
   const iy=Math.max(0,Math.min(a.bottom,b.bottom)-Math.max(a.y,b.y));
   if(ix*iy>0.3*Math.min(a.w*a.h,b.w*b.h)&&ix>4&&iy>4) ov.push([a.n||a.id,b.n||b.id,ix,iy]);}
 const small=ctrls.filter(c=>c.h<28&&c.tag!=='INPUT');
 const tinyFont=ctrls.filter(c=>parseFloat(c.font)<12);
 return {ctrls,overlaps:ov.slice(0,20),small,tinyFont,
   heights:[...new Set(ctrls.map(c=>c.h))].sort((a,b)=>a-b),
   fonts:[...new Set(ctrls.map(c=>c.font))],
   radii:[...new Set(ctrls.map(c=>c.radius))]};
}"""

def dump(p,label,sels=None):
    print(f"\n-- {label}")
    if sels: print(json.dumps(p.evaluate(GEO,sels)))
    a=p.evaluate(AUDIT)
    print("AUDIT heights",a["heights"],"fonts",a["fonts"],"radii",a["radii"])
    print(" small",json.dumps(a["small"]))
    print(" tinyFont",json.dumps(a["tinyFont"]))
    print(" overlaps",json.dumps(a["overlaps"]))
    return a

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix18ui","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        widths=[int(x) for x in os.environ.get("F18_WIDTHS","1440,1024,390").split(",")]
        for w in widths:
            h=900 if w>390 else 844; touch=w<=390
            c=browser.new_context(viewport={"width":w,"height":h},has_touch=touch,is_mobile=touch,service_workers="block")
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p=c.new_page(); errs=[]
            p.on("pageerror",lambda e:errs.append(str(e)[:160]))
            p.goto(furl,wait_until="domcontentloaded",timeout=60000); p.wait_for_timeout(1600)
            print(f"\n##### {w}x{h} errs={errs}")
            dump(p,f"welcome {w}",{"welcome":"[class*=welcome],#welcomeScreen,.auth-screen","h":"h1,h2","btns":"button","card":".auth-card,.welcome-card,[class*=auth] form"})
            p.screenshot(path=str(SHOTS/f"welcome-{w}.png"))
            # to login
            try:
                p.get_by_role("button",name="Begin").click(); p.wait_for_timeout(700)
            except Exception as e: print("begin err",e)
            dump(p,f"login {w}",{"card":".auth-card,[class*=auth-card],form","inputs":"input","btns":"button","labels":"label","links":"a","tabs":"[role=tab],.auth-tab"})
            p.screenshot(path=str(SHOTS/f"login-{w}.png"))
            # hover/focus login submit + input
            for sel in ["#authUsername","#authSubmit"]:
                try:
                    p.locator(sel).hover(); p.wait_for_timeout(250)
                    print("HOVER",sel,json.dumps(p.evaluate(GEO,{"el":sel})))
                    p.locator(sel).focus(); p.wait_for_timeout(250)
                    print("FOCUS",sel,json.dumps(p.evaluate(GEO,{"el":sel})))
                except Exception as e: print(sel,e)
            p.locator("#authUsername").fill("fix18ui"); p.locator("#authPassword").fill("Probe-Test-Password-123")
            p.locator("#authSubmit").click(); p.wait_for_timeout(3000)
            dump(p,f"empty-chat {w}",{
              "sidebar":"#sidebar,.sidebar","sideBtns":"#sidebar button,.sidebar button",
              "tabs":"#tabStrip,#tabStrip .tab,.tab-strip button","topbar":".top-bar,header,.chat-header",
              "topBtns":".top-bar button,header button,.chat-header button",
              "composer":"#composer","input":"#messageInput","controls":".composer-controls > *",
              "greet":"[class*=welcome] h1,.welcome-greeting","suggest":".suggestion-grid > *",
              "hint":".welcome-keyhints","profile":"#profileSection,.profile-section",
              "newChat":"#newChatBtn,[data-action=new-chat]","search":"#searchBtn,#sidebarSearch,[class*=search] button"})
            p.screenshot(path=str(SHOTS/f"empty-{w}.png"))
            print("VERIFY-edges", p.evaluate("""()=>{const g=s=>{const e=document.querySelector(s);if(!e)return null;const r=e.getBoundingClientRect();return [Math.round(r.x),Math.round(r.right),Math.round(r.width)];};
              return {composer:g('#composer'),grid:g('.suggestion-grid'),hints:g('.welcome-keyhints'),
                emptyHint:document.querySelector('.sidebar-empty-hint')?getComputedStyle(document.querySelector('.sidebar-empty-hint')).textAlign:null};}"""))
            if w==390:
                p.locator("#messageInput").click(); p.keyboard.type("hello phone"); p.wait_for_timeout(400)
                print("PHONE-typed",json.dumps(p.evaluate(GEO,{"composer":"#composer","controls":".composer-controls > *","send":"#sendBtn"})))
                print("pageerrors",errs); c.close(); continue
            # sidebar collapsed/expanded? hover sidebar rows
            for sel in ["#newChatBtn","#profileSection"]:
                try:
                    p.locator(sel).first.hover(timeout=3000); p.wait_for_timeout(300)
                    print("HOVER",sel,json.dumps(p.evaluate(GEO,{"el":sel})))
                except Exception as e: print("hover",sel,e)
            # search palette dialog
            for key in ["Control+p"]:
                try:
                    p.keyboard.press(key); p.wait_for_timeout(700)
                    dump(p,f"palette {w}",{"dlg":"[role=dialog],.palette,.search-palette,.command-palette","input":"[role=dialog] input,.palette input","rows":"[role=dialog] button,.palette button,[role=option]"})
                    p.screenshot(path=str(SHOTS/f"palette-{w}.png"))
                    p.keyboard.press("Escape"); p.wait_for_timeout(400)
                    print("palette afterEsc active",p.evaluate("()=>document.activeElement?.id||document.activeElement?.className?.toString().slice(0,40)"))
                except Exception as e: print("palette err",e)
            # composer typed + menus
            p.locator("#messageInput").click(); p.keyboard.type("Plan my day please, in detail"); p.wait_for_timeout(400)
            dump(p,f"typed {w}",{"composer":"#composer","controls":".composer-controls > *","meta":".composer-meta","metaKids":".composer-meta > *"})
            for name,sel,menu in [("more","#composerMoreBtn","#composerMore"),("model","#modelSelectorBtn","#modelDropdown"),
                                  ("attach","#attachBtn","[class*=attach][class*=menu],.attach-menu"),("sources","#sourcesBtn","#notebookSourcePicker")]:
                try:
                    p.locator(sel).click(); p.wait_for_timeout(650)
                    dump(p,f"menu-{name} {w}",{"menu":menu,"rows":menu+" button,"+menu+" label,"+menu+" [role=menuitem]","trigger":sel,"heads":menu+" h3,"+menu+" [class*=group]"})
                    p.screenshot(path=str(SHOTS/f"menu-{name}-{w}.png"))
                    p.keyboard.press("Escape"); p.wait_for_timeout(350)
                    print(f"menu-{name} afterEsc active",p.evaluate("()=>document.activeElement?.id"))
                except Exception as e: print(name,"err",e); p.keyboard.press("Escape"); p.wait_for_timeout(200)
            # format toggle if present
            try:
                loc=p.locator("[data-format-toggle]")
                if loc.count():
                    loc.first.click(); p.wait_for_timeout(600)
                    dump(p,f"format {w}",{"composer":"#composer","bar":".format-bar,.composer-format,[class*=format-bar]","btns":".format-bar button,[class*=format] button"})
                    p.screenshot(path=str(SHOTS/f"format-{w}.png"))
                    loc.first.click(); p.wait_for_timeout(300)
            except Exception as e: print("format err",e)
            # slash menu
            try:
                p.locator("#messageInput").click(); p.keyboard.press("Control+a"); p.keyboard.type("/")
                p.wait_for_timeout(800)
                dump(p,f"slash {w}",{"menu":".slash-menu,.trigger-menu","rows":".slash-item,.trigger-menu button"})
                p.screenshot(path=str(SHOTS/f"slash-{w}.png"))
                p.keyboard.press("Escape"); p.wait_for_timeout(300)
            except Exception as e: print("slash err",e)
            # send -> messages, then hover actions, scroll btn
            try:
                p.locator("#messageInput").click(); p.keyboard.press("Control+a"); p.keyboard.type("Explain photosynthesis in short, with a list and code")
                p.keyboard.press("Enter"); p.wait_for_timeout(4500)
                dump(p,f"msgs {w}",{"msg":".msg","meta":".msg-meta","metaKids":".msg-meta > *","actions":".msg-actions","actionBtns":".msg-action-btn",
                  "code":".msg pre","codeHead":".code-header,.code-block-header","composer":"#composer","followups":".chat-followups","chips":".chat-followup-chip",
                  "compare":".chat-compare-bar","compareBtns":".chat-compare-bar button","phase":".msg-phase-status","chev":".thinking-chevron","toast":".toast","toastClose":".toast-close","avatar":".msg-avatar",
                  "userBubble":".msg.user .msg-content,.msg.user .message-content","sideChats":"#sidebar .chat-item,.chat-list-item,#chatList > *"})
                p.screenshot(path=str(SHOTS/f"msgs-{w}.png"))
                print("VERIFY-msg", p.evaluate("""()=>{const c=document.querySelector('.thinking-chevron');
                  const f=document.querySelector('.chat-followups');
                  const tools=[...document.querySelectorAll('.chat-compare-bar .chat-tool-btn')].map(b=>b.innerText.trim());
                  const icons=[...document.querySelectorAll('.chat-compare-bar .chat-tool-btn i')].map(i=>getComputedStyle(i).display);
                  return {chev:c?[getComputedStyle(c).color,getComputedStyle(c).fontSize]:null,
                    followMask:f?getComputedStyle(f).maskImage.slice(0,60):null,tools,icons};}"""))
                # chat row hover -> row actions
                rows=p.locator("#sidebar .chat-item,.chat-list-item")
                if rows.count():
                    rows.first.hover(timeout=3000); p.wait_for_timeout(500)
                    dump(p,f"chatrow-hover {w}",{"row":"#sidebar .chat-item,.chat-list-item","rowBtns":"#sidebar .chat-item button,.chat-list-item button"})
                    p.screenshot(path=str(SHOTS/f"chatrow-{w}.png"))
                    # open row menu if a button exists
                    btns=rows.first.locator("button")
                    if btns.count():
                        btns.last.click(); p.wait_for_timeout(600)
                        dump(p,f"chatrow-menu {w}",{"menu":"[role=menu],.context-menu,.chat-menu,.dropdown-menu","rows":"[role=menu] button,.context-menu button,.chat-menu button"})
                        p.screenshot(path=str(SHOTS/f"chatrow-menu-{w}.png"))
                        p.keyboard.press("Escape"); p.wait_for_timeout(300)
            except Exception as e: print("msg err",e)
            if w==1440:
                # profile menu
                try:
                    p.locator("#profileSection").first.click(); p.wait_for_timeout(650)
                    dump(p,"profile 1440",{"menu":"#profilePopup","rows":"#profilePopup button","profile":"#profileSection"})
                    p.screenshot(path=str(SHOTS/"profile-1440.png"))
                    p.keyboard.press("Escape"); p.wait_for_timeout(300)
                except Exception as e: print("profile err",e)
                # tabs: open a second surface via tab strip if buttons exist, audit each tab label geometry
                print("TABS-HTML",p.evaluate("()=>document.querySelector('#tabStrip')?.outerHTML.slice(0,1200)"))
                print("SIDEBAR-HTML",p.evaluate("()=>document.querySelector('#sidebar')?.outerHTML.slice(0,1500)"))
                # tab-add menu (destinations); profile open first:
                # opening the picker must close the profile menu
                try:
                    p.locator("#profileSection").first.click(); p.wait_for_timeout(500)
                    print("PROFILE-OPEN", p.evaluate("()=>document.querySelector('#profilePopup')?.className"))
                    p.locator("#tabAdd").click(); p.wait_for_timeout(700)
                    dump(p,"tabadd 1440",{"menu":"#tabPicker,#profilePopup","rows":"#tabPicker button,#profilePopup button","heads":"#tabPicker .tab-picker-group"})
                    p.screenshot(path=str(SHOTS/"tabadd-1440.png"))
                    print("PROFILE-AFTER-TABADD", p.evaluate("()=>document.querySelector('#profilePopup')?.className"))
                    p.keyboard.press("Escape"); p.wait_for_timeout(300)
                except Exception as e: print("tabadd err",e); p.keyboard.press("Escape")
                # settings via profile
                try:
                    p.locator("#profileSection").first.click(); p.wait_for_timeout(500)
                    p.locator("#profilePopup button").filter(has_text="Settings").first.click(); p.wait_for_timeout(1500)
                    dump(p,"settings 1440",{"h":"main h1,main h2,.settings-screen h1","tabs":"#tabStrip .tab","nav":"[class*=settings] nav button,.settings-nav button","btns":"main button"})
                    p.screenshot(path=str(SHOTS/"settings-1440.png"))
                    # back to Chat tab
                    p.locator("#mainTab").click(); p.wait_for_timeout(800)
                except Exception as e: print("settings err",e)
                # delete confirm dialog via chat row menu
                try:
                    rows=p.locator("#sidebar .chat-item,.chat-list-item")
                    rows.first.hover(timeout=3000); p.wait_for_timeout(400)
                    rows.first.locator("button").last.click(); p.wait_for_timeout(500)
                    p.get_by_role("button",name="Delete").first.click(); p.wait_for_timeout(700)
                    dump(p,"confirm 1440",{"dlg":"[role=alertdialog],[role=dialog],.confirm-dialog,.modal","btns":"[role=alertdialog] button,[role=dialog] button,.confirm-dialog button"})
                    p.screenshot(path=str(SHOTS/"confirm-1440.png"))
                    p.keyboard.press("Escape"); p.wait_for_timeout(400)
                except Exception as e: print("confirm err",e); p.keyboard.press("Escape")
                # sidebar collapse
                try:
                    p.evaluate("()=>{document.querySelectorAll('button').forEach(b=>{if(/close sidebar/i.test(b.getAttribute('aria-label')||''))b.click();});}")
                    p.wait_for_timeout(700)
                    dump(p,"collapsed 1440",{"sidebar":"#sidebar","composer":"#composer","tabs":"#tabStrip .tab","toggle":"button[aria-label*=sidebar i],button[aria-label*=menu i]"})
                    p.screenshot(path=str(SHOTS/"collapsed-1440.png"))
                except Exception as e: print("collapse err",e)
                # dark
                p.evaluate("()=>{document.documentElement.dataset.theme='dark';document.body.dataset.theme='dark';}")
                p.wait_for_timeout(600)
                dump(p,"dark 1440",{"composer":"#composer","sidebar":"#sidebar","tabs":"#tabStrip .tab","msg":".msg.assistant"})
                p.screenshot(path=str(SHOTS/"dark-1440.png"))
            print("pageerrors",errs); c.close()
        browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
