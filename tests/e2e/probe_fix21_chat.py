"""FIX21-CHAT probe: composer/chat measured vs REFERENCE-SPECS.
Real backend + Chromium; internal screenshots only.
Run: F21_SHOTS=/tmp/s21a ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix21_chat.py
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F21_SHOTS", "/tmp/s21a")); SHOTS.mkdir(parents=True, exist_ok=True)

GEO = r"""(sels) => { const out={};
 for(const [k,s] of Object.entries(sels)){
  out[k]=[...document.querySelectorAll(s)].filter(el=>el.checkVisibility&&el.checkVisibility())
   .slice(0,20).map(el=>{const r=el.getBoundingClientRect(),st=getComputedStyle(el);
    return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
     right:Math.round(r.right),bottom:Math.round(r.bottom),font:st.fontSize,lh:st.lineHeight,radius:st.borderRadius,
     pad:st.padding,bg:st.backgroundColor,color:st.color,opacity:st.opacity,
     border:st.borderTopWidth+' '+st.borderTopColor,shadow:st.boxShadow.slice(0,60),
     disabled:el.disabled||el.getAttribute('aria-disabled')||undefined,
     text:(el.innerText||el.getAttribute('aria-label')||el.placeholder||'').trim().replace(/\s+/g,' ').slice(0,44),
     cls:(el.className||'').toString().slice(0,40),id:el.id};});}
 out.vw=innerWidth; out.overflow=document.documentElement.scrollWidth-innerWidth;
 out.active=document.activeElement?.id||document.activeElement?.className||''; return out;}"""

CORE = {"composer":"#composer","wrap":".composer-wrap","input":"#messageInput",
 "controls":".composer-controls > *:not(#composerMore)","meta":".composer-meta > *",
 "send":"#sendBtn","stop":"#stopBtn","column":".chat-column","msgs":".messages",
 "welcome":".welcome-screen","suggest":".suggestion-card,.suggestion-chip,[class*=suggest] button",
 "hints":".welcome-hints > *,.kbd-hints > *","compare":".chat-compare-bar","compareBtns":".chat-compare-bar button"}

def dump(p,label,sels=None):
    print(f"\n-- {label}")
    print(json.dumps(p.evaluate(GEO,sels or CORE)))

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix21chat","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        for w in [int(x) for x in os.environ.get("F21_WIDTHS","1440,1024,768,641,390").split(",")]:
            h=900 if w>768 else (844 if w<=390 else 1024); touch=w<=390
            c=browser.new_context(viewport={"width":w,"height":h},has_touch=touch,is_mobile=touch,service_workers="block")
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p=c.new_page(); errs=[]
            p.on("pageerror",lambda e:errs.append(str(e)[:140]))
            p.goto(furl,wait_until="domcontentloaded",timeout=60000); p.wait_for_timeout(1500)
            try:
                p.get_by_role("button",name="Begin").click(); p.wait_for_timeout(600)
            except Exception as e: print("begin err",e)
            p.locator("#authUsername").fill("fix21chat")
            p.locator("#authPassword").fill("Probe-Test-Password-123")
            p.locator("#authSubmit").click(); p.wait_for_timeout(3000)
            print(f"\n##### {w}x{h} errs={errs}")
            dump(p,f"empty {w}")
            p.screenshot(path=str(SHOTS/f"empty-{w}.png"))
            if w==390:
                p.locator("#messageInput").click(); p.keyboard.type("hello phone"); p.wait_for_timeout(400)
                dump(p,"phone typed"); p.screenshot(path=str(SHOTS/"typed-390.png"))
                print("pageerrors",errs); c.close(); continue
            # focus ring state
            p.locator("#messageInput").click(); p.wait_for_timeout(300)
            dump(p,"focused-empty")
            p.keyboard.type("Plan my day please, in detail"); p.wait_for_timeout(350)
            dump(p,"typed"); p.screenshot(path=str(SHOTS/f"typed-{w}.png"))
            for n in (3,12):
                p.evaluate("""(n)=>{const ta=document.querySelector('#messageInput');
                  ta.value=Array(n).fill('A long line of planning text for today and tomorrow').join('\\n');
                  ta.dispatchEvent(new Event('input',{bubbles:true}));}""",n); p.wait_for_timeout(450)
                dump(p,f"multiline{n}"); p.screenshot(path=str(SHOTS/f"multi{n}-{w}.png"))
            p.evaluate("""()=>{const ta=document.querySelector('#messageInput');ta.value='hi there';
              ta.dispatchEvent(new Event('input',{bubbles:true}));}"""); p.wait_for_timeout(300)
            if w not in (1440,768):
                print("pageerrors",errs); c.close(); continue
            # menus: attach / more(+subpopovers) / model / format / sources / slash
            for name,sel,menu in [("attach","#attachBtn",".attach-menu,#attachMenu,[class*=attach-pop],[class*=attach-menu]"),
                                  ("more","#composerMoreBtn","#composerMore"),
                                  ("model","#modelSelectorBtn","#modelDropdown")]:
                try:
                    p.locator(sel).first.click(); p.wait_for_timeout(700)
                    dump(p,name,{"trigger":sel,"menu":menu,"rows":menu+" button,"+menu+" label,"+menu+" [role=menuitem],"+menu+" .model-item",
                                 "composer":"#composer"})
                    p.screenshot(path=str(SHOTS/f"{name}-{w}.png"))
                    if name=="more":
                        for sub,bsel,pop in [("mode","#modeBtn","#modePopover"),("tools","#toolsBtn","#toolsPopover"),("tune","#tuneBtn","#tunePopover")]:
                            try:
                                p.locator(bsel).click(); p.wait_for_timeout(600)
                                dump(p,"more-"+sub,{"trigger":bsel,"pop":pop,"rows":pop+" button,"+pop+" label,"+pop+" input,"+pop+" select","more":"#composerMore","composer":"#composer"})
                                p.screenshot(path=str(SHOTS/f"more-{sub}-{w}.png"))
                                p.keyboard.press("Escape"); p.wait_for_timeout(350)
                                # Escape may close More too; reopen if needed
                                if not p.locator("#composerMore").is_visible():
                                    p.locator("#composerMoreBtn").click(); p.wait_for_timeout(500)
                            except Exception as e: print(sub,"err",e)
                    p.keyboard.press("Escape"); p.wait_for_timeout(300)
                    dump(p,name+"-after-esc",{"composer":"#composer","menu":menu})
                except Exception as e: print(name,"err",e); p.keyboard.press("Escape"); p.wait_for_timeout(200)
            try:
                p.locator("[data-format-toggle]").first.click(); p.wait_for_timeout(600)
                dump(p,"format",{"composer":"#composer","bar":".format-toolbar,[class*=format-bar],[data-format-bar]",
                                 "btns":".format-toolbar button,[class*=format] button"})
                p.screenshot(path=str(SHOTS/f"format-{w}.png"))
                p.locator("[data-format-toggle]").first.click(); p.wait_for_timeout(300)
            except Exception as e: print("format err",e)
            try:
                p.locator("#sourcesBtn").click(); p.wait_for_timeout(1500)
                dump(p,"sources",{"composer":"#composer","panel":"#notebookSourcePicker","kids":"#notebookSourcePicker > *","btns":"#notebookSourcePicker button,#notebookSourcePicker input"})
                p.screenshot(path=str(SHOTS/f"sources-{w}.png")); p.keyboard.press("Escape"); p.wait_for_timeout(300)
            except Exception as e: print("sources err",e)
            try:
                p.locator("#messageInput").click(); p.keyboard.press("Control+a"); p.keyboard.type("/"); p.wait_for_timeout(700)
                dump(p,"slash",{"composer":"#composer","menu":".slash-menu,[class*=slash]","rows":".slash-menu button,[class*=slash] button"})
                p.screenshot(path=str(SHOTS/f"slash-{w}.png"))
                p.keyboard.press("Escape"); p.wait_for_timeout(300)
            except Exception as e: print("slash err",e)
            # file chips
            try:
                tmp=SHOTS/"note.txt"; tmp.write_text("hello file\n")
                p.locator("#fileInput").set_input_files(str(tmp)); p.wait_for_timeout(900)
                dump(p,"filechip",{"composer":"#composer","chips":"#fileChips > *","chipBtns":"#fileChips button"})
                p.screenshot(path=str(SHOTS/f"filechip-{w}.png"))
            except Exception as e: print("file err",e)
            # send -> generating -> done; code/table request
            try:
                p.locator("#messageInput").click(); p.keyboard.press("Control+a")
                p.keyboard.type("Show a tiny code block and a small table about mornings")
                p.keyboard.press("Enter"); p.wait_for_timeout(1100)
                dump(p,"generating",{"composer":"#composer","send":"#sendBtn","stop":"#stopBtn","msg":".msg",
                     "phase":".msg-phase-status,[class*=thinking]","chips":"#fileChips > *"})
                p.screenshot(path=str(SHOTS/f"gen-{w}.png"))
                p.wait_for_timeout(10000)
                dump(p,"msgs",{"msg":".msg","meta":".msg-meta","metaKids":".msg-meta > *","content":".msg-content",
                     "actions":".msg-actions","actionBtns":".msg-action-btn","composer":"#composer",
                     "chips":".chat-followup-chip","follow":".chat-followups","bubble":".msg.user .msg-content",
                     "code":".msg-content pre","codeHead":".code-header,[class*=code-head]","table":".msg-content table",
                     "compare":".chat-compare-bar","compareBtns":".chat-compare-bar button","column":".chat-column"})
                p.screenshot(path=str(SHOTS/f"msgs-{w}.png"))
                p.locator(".msg.assistant, .msg:not(.user)").last.hover(); p.wait_for_timeout(500)
                dump(p,"msg-hover",{"actions":".msg-actions","actionBtns":".msg-action-btn","meta":".msg-meta"})
            except Exception as e: print("msg err",e)
            # dark
            try:
                p.evaluate("document.documentElement.dataset.theme='dark'"); p.wait_for_timeout(500)
                dump(p,"dark",{"composer":"#composer","input":"#messageInput","send":"#sendBtn","controls":".composer-controls > *:not(#composerMore)"})
                p.screenshot(path=str(SHOTS/f"dark-{w}.png"))
                p.evaluate("document.documentElement.dataset.theme='light'"); p.wait_for_timeout(300)
            except Exception as e: print("dark err",e)
            print("pageerrors",errs); c.close()
        browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
