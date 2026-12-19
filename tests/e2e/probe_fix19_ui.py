"""FIX19-UI probe: premium placement measurements (1440/1024/390).

Real backend + Chromium; internal screenshots only.
Run: F19_SHOTS=/tmp/s19shots2 ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix19_ui.py
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F19_SHOTS", "/tmp/s19shots2")); SHOTS.mkdir(parents=True, exist_ok=True)

GEO = r"""(sels) => { const out={};
 for(const [k,s] of Object.entries(sels)){
  out[k]=[...document.querySelectorAll(s)].filter(el=>el.checkVisibility&&el.checkVisibility())
   .slice(0,14).map(el=>{const r=el.getBoundingClientRect(),st=getComputedStyle(el);
    return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
     right:Math.round(r.right),bottom:Math.round(r.bottom),font:st.fontSize,radius:st.borderRadius,
     pad:st.padding,bg:st.backgroundColor,color:st.color,overflow:st.overflow,
     text:(el.innerText||el.getAttribute('aria-label')||el.placeholder||'').trim().replace(/\s+/g,' ').slice(0,44),
     cls:(el.className||'').toString().slice(0,44),id:el.id};});}
 out.vw=innerWidth; out.overflow=document.documentElement.scrollWidth-innerWidth;
 out.active=document.activeElement?.id||''; return out;}"""

# Text-start x of each menu row (icon column alignment), first text node rect.
TEXTX = r"""(sel) => [...document.querySelectorAll(sel)]
 .filter(el=>el.checkVisibility&&el.checkVisibility()).map(el=>{
  const r=el.getBoundingClientRect();
  const walker=document.createTreeWalker(el,NodeFilter.SHOW_TEXT);
  let tx=null; while(walker.nextNode()){const t=walker.currentNode;
    if(t.textContent.trim()){const rg=document.createRange();rg.selectNodeContents(t);
      tx=Math.round(rg.getBoundingClientRect().x);break;}}
  const kids=[...el.children].map(c=>{const cr=c.getBoundingClientRect();
    return [c.tagName+'.'+(c.className||'').toString().slice(0,24),Math.round(cr.x),Math.round(cr.width)];});
  return {text:(el.innerText||'').trim().replace(/\s+/g,' ').slice(0,36),
    x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
    textX:tx,kids};})"""

def dump(p,label,sels=None,textsel=None):
    print(f"\n-- {label}")
    if sels: print(json.dumps(p.evaluate(GEO,sels)))
    if textsel: print("TEXTX",json.dumps(p.evaluate(TEXTX,textsel)))

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix19ui","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        for w in [int(x) for x in os.environ.get("F19_WIDTHS","1440,390").split(",")]:
            h=900 if w>390 else 844; touch=w<=390
            c=browser.new_context(viewport={"width":w,"height":h},has_touch=touch,is_mobile=touch,service_workers="block")
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p=c.new_page(); errs=[]
            p.on("pageerror",lambda e:errs.append(str(e)[:140]))
            p.goto(furl,wait_until="domcontentloaded",timeout=60000); p.wait_for_timeout(1500)
            print(f"\n##### {w}x{h} errs={errs}")
            try:
                p.get_by_role("button",name="Begin").click(); p.wait_for_timeout(700)
            except Exception as e: print("begin err",e)
            dump(p,f"login {w}",{"card":".auth-card","back":".auth-card a,.auth-card button",
                 "logo":".auth-card img,.auth-card svg,.auth-logo,[class*=auth] [class*=logo]",
                 "h":".auth-card h1","inputs":".auth-card input","submit":"#authSubmit",
                 "forgot":".auth-card a[href],.auth-forgot","note":".auth-card p"})
            p.screenshot(path=str(SHOTS/f"login-{w}.png"))
            p.locator("#authUsername").fill("fix19ui"); p.locator("#authPassword").fill("Probe-Test-Password-123")
            p.locator("#authSubmit").click(); p.wait_for_timeout(2800)
            dump(p,f"empty {w}",{"composer":"#composer","input":"#messageInput",
                 "controls":".composer-controls > *","send":"#sendBtn","tabAdd":"#tabAdd",
                 "tabs":"#tabStrip .tab","tabClose":".tab-close","toast":".toast",
                 "toastBar":".toast-progress,.toast [class*=progress]","suggest":".suggestion-card",
                 "greet":".welcome-screen h1","sidebar":"#sidebar","newChat":"#newChatBtn",
                 "profile":"#profileSection"})
            p.screenshot(path=str(SHOTS/f"empty-{w}.png"))
            if w==390:
                p.locator("#messageInput").click(); p.keyboard.type("hello phone"); p.wait_for_timeout(400)
                dump(p,"phone typed",{"composer":"#composer","controls":".composer-controls > *"})
                print("pageerrors",errs); c.close(); continue
            p.locator("#messageInput").click(); p.keyboard.type("Plan my day please, in detail"); p.wait_for_timeout(350)
            # tab picker anchoring
            try:
                p.locator("#tabAdd").click(); p.wait_for_timeout(650)
                dump(p,"tabpicker",{"trigger":"#tabAdd","menu":"#tabPicker","search":".tab-picker-search"},
                     "#tabPicker .tab-picker-list button")
                p.screenshot(path=str(SHOTS/f"tabpicker-{w}.png"))
                p.keyboard.press("Escape"); p.wait_for_timeout(300)
            except Exception as e: print("tabpicker err",e); p.keyboard.press("Escape")
            # model menu corners/dots
            try:
                p.locator("#modelSelectorBtn").click(); p.wait_for_timeout(650)
                dump(p,"modelmenu",{"trigger":"#modelSelectorBtn","menu":"#modelDropdown",
                     "search":".model-dropdown-search","rows":".model-option,.model-item,[class*=model-row]",
                     "dots":"#modelDropdown .status-dot,#modelDropdown [class*=dot]"})
                p.screenshot(path=str(SHOTS/f"model-{w}.png"))
                p.keyboard.press("Escape"); p.wait_for_timeout(300)
            except Exception as e: print("model err",e); p.keyboard.press("Escape")
            # more menu icon column
            try:
                p.locator("#composerMoreBtn").click(); p.wait_for_timeout(650)
                dump(p,"moremenu",{"trigger":"#composerMoreBtn","menu":"#composerMore",
                     "heads":".composer-more-group"},"#composerMore > button,#composerMore label")
                p.screenshot(path=str(SHOTS/f"more-{w}.png"))
                p.keyboard.press("Escape"); p.wait_for_timeout(300)
            except Exception as e: print("more err",e); p.keyboard.press("Escape")
            # sources panel
            try:
                p.locator("#sourcesBtn").click(); p.wait_for_timeout(1800)
                dump(p,"sources",{"composer":"#composer","panel":"#notebookSourcePicker",
                     "select":"#notebookSourcePicker select","btns":"#notebookSourcePicker button",
                     "search":"#notebookSourcePicker input[type=search],#notebookSourcePicker input:not([type=checkbox])"})
                p.screenshot(path=str(SHOTS/f"sources-{w}.png"))
                p.keyboard.press("Escape"); p.wait_for_timeout(300)
            except Exception as e: print("sources err",e); p.keyboard.press("Escape")
            # palette
            try:
                p.keyboard.press("Control+p"); p.wait_for_timeout(650)
                dump(p,"palette",{"dlg":".palette-modal","modes":".palette-modal > div:first-child button,.palette-modes button",
                     "search":".palette-input-wrap","rows":".palette-item","foot":".palette-hint,.palette-footer"})
                p.screenshot(path=str(SHOTS/f"palette-{w}.png"))
                p.keyboard.press("Escape"); p.wait_for_timeout(300)
            except Exception as e: print("palette err",e)
            # slash
            try:
                p.locator("#messageInput").click(); p.keyboard.press("Control+a"); p.keyboard.type("/"); p.wait_for_timeout(700)
                dump(p,"slash",{"menu":".slash-menu","rows":".slash-item"},".slash-item")
                p.screenshot(path=str(SHOTS/f"slash-{w}.png"))
                p.keyboard.press("Escape"); p.wait_for_timeout(250)
            except Exception as e: print("slash err",e)
            # send -> messages chrome
            try:
                p.locator("#messageInput").click(); p.keyboard.press("Control+a")
                p.keyboard.type("Explain photosynthesis in short"); p.keyboard.press("Enter"); p.wait_for_timeout(9000)
                dump(p,"msgs",{"tools":".chat-compare-bar","toolBtns":".chat-compare-bar button",
                     "tabbar":"#tabStrip","msg":".msg","meta":".msg-meta","metaKids":".msg-meta > *",
                     "phase":".msg-phase-status","actions":".msg-action-btn","composer":"#composer",
                     "sideChats":"#sidebar .chat-item","chips":".chat-followup-chip","follow":".chat-followups","bubble":".msg.user .msg-content"})
                p.screenshot(path=str(SHOTS/f"msgs-{w}.png"))
            except Exception as e: print("msg err",e)
            # settings header
            try:
                p.locator("#profileSection").first.click(); p.wait_for_timeout(500)
                p.locator("#profilePopup button").filter(has_text="Settings").first.click(); p.wait_for_timeout(1400)
                dump(p,"settings",{"title":"#spTitle","headBtns":".settings-head button,.sp-head button,main .btn-secondary,main .btn-danger",
                     "nav":".settings-nav button,[class*=settings-nav] button","selects":"main select",
                     "tabClose":".tab-close","tabs":"#tabStrip .tab"})
                p.screenshot(path=str(SHOTS/f"settings-{w}.png"))
            except Exception as e: print("settings err",e)
            print("pageerrors",errs); c.close()
        browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
