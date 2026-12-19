"""FIX23-UI probe: composer states + popovers + chips measured.
Run: F23_SHOTS=/tmp/s23a ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix23_ui.py
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F23_SHOTS", "/tmp/s23a")); SHOTS.mkdir(parents=True, exist_ok=True)
GEO = r"""(sels) => { const out={};
 for(const [k,s] of Object.entries(sels)){
  out[k]=[...document.querySelectorAll(s)].filter(el=>el.checkVisibility&&el.checkVisibility())
   .slice(0,30).map(el=>{const r=el.getBoundingClientRect(),st=getComputedStyle(el);
    return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
     right:Math.round(r.right),bottom:Math.round(r.bottom),
     font:st.fontSize,lh:st.lineHeight,radius:st.borderRadius,pad:st.padding,
     bg:st.backgroundColor,color:st.color,opacity:st.opacity,
     overflowY:st.overflowY,scrollH:el.scrollHeight,clientH:el.clientHeight,
     text:(el.innerText||el.getAttribute('aria-label')||el.placeholder||'').trim().replace(/\s+/g,' ').slice(0,50),
     cls:(el.className||'').toString().slice(0,44),id:el.id,
     ariaExp:el.getAttribute('aria-expanded'),ariaPressed:el.getAttribute('aria-pressed')};});}
 out.vw=innerWidth; out.vh=innerHeight; out.overflow=document.documentElement.scrollWidth-innerWidth;
 out.active=document.activeElement?.id||(document.activeElement?.className||'').toString().slice(0,40); return out;}"""
def dump(p,label,sels):
    print(f"\n-- {label}"); print(json.dumps(p.evaluate(GEO,sels)))
COMP={"composer":"#composer","input":"#messageInput","controls":".composer-controls > *",
 "ctrlBtns":".composer-controls button","send":"#sendBtn","meta":".composer-meta > *",
 "chips":"#fileChips > *","fileChips":"#fileChips","sources":"#notebookSourcePicker",
 "sourcesKids":"#notebookSourcePicker > *,#notebookSourcePicker label,#notebookSourcePicker input,#notebookSourcePicker button",
 "more":"#composerMore","moreKids":"#composerMore > *","moreBtns":"#composerMore button,#composerMore label,#composerMore select",
 "popover":".composer-popover:not(.hidden)","popKids":".composer-popover:not(.hidden) > *, .composer-popover:not(.hidden) button, .composer-popover:not(.hidden) label, .composer-popover:not(.hidden) input, .composer-popover:not(.hidden) select",
 "model":"#modelDropdown","modelRows":"#modelList > *","welcome":".welcome-screen","msgs":".msg",
 "msgKids":".msg-meta,.msg-content,.msg-actions,.msg-action-btn","followups":".chat-followups > *, .chat-followup-chip"}

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix23ui","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        for w in [int(x) for x in os.environ.get("F23_WIDTHS","1440,1024,390").split(",")]:
            h=900 if w>768 else 844; touch=w<=390
            c=browser.new_context(viewport={"width":w,"height":h},has_touch=touch,is_mobile=touch,service_workers="block",
                                  reduced_motion="reduce" if os.environ.get("F23_RM") else "no-preference")
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p=c.new_page(); errs=[]
            p.on("pageerror",lambda e:errs.append(str(e)[:140]))
            p.goto(furl,wait_until="domcontentloaded",timeout=60000); p.wait_for_timeout(1500)
            try: p.get_by_role("button",name="Begin").click(); p.wait_for_timeout(600)
            except Exception as e: print("begin err",e)
            p.locator("#authUsername").fill("fix23ui"); p.locator("#authPassword").fill("Probe-Test-Password-123")
            p.locator("#authSubmit").click(); p.wait_for_timeout(3000)
            print(f"\n##### {w}x{h} errs={errs}")
            dump(p,f"empty {w}",COMP); p.screenshot(path=str(SHOTS/f"empty-{w}.png"))
            if w==390:
                # phone guard only: typed + multiline heights
                p.locator("#messageInput").click(); p.keyboard.type("hello phone"); p.wait_for_timeout(300)
                dump(p,"phone typed",COMP)
                print("pageerrors",errs); c.close(); continue
            # empty send click: does anything shake/move/error?
            p.locator("#sendBtn").click(); p.wait_for_timeout(500); dump(p,"empty-send-click",COMP)
            # multiline growth: 2,5,12 lines
            p.locator("#messageInput").click()
            for n in (2,5,12,30):
                p.keyboard.press("Control+a")
                p.keyboard.type("\n".join(f"line {i} of my plan" for i in range(n)))
                p.wait_for_timeout(350); dump(p,f"multiline-{n}",COMP)
            p.screenshot(path=str(SHOTS/f"multiline-{w}.png"))
            # long unbroken word + long paste
            p.keyboard.press("Control+a"); p.keyboard.type("x"*400); p.wait_for_timeout(350)
            dump(p,"longword",COMP)
            p.keyboard.press("Control+a"); p.keyboard.type("word "*600); p.wait_for_timeout(400)
            dump(p,"longpaste",COMP); p.screenshot(path=str(SHOTS/f"longpaste-{w}.png"))
            # token counter dialog
            try:
                if p.locator("#tokenCounter").is_visible():
                    p.locator("#tokenCounter").click(); p.wait_for_timeout(700)
                    dump(p,"token-dialog",{"dlg":"dialog,.modal","kids":"dialog > *,dialog button,dialog p,dialog li"})
                    p.screenshot(path=str(SHOTS/f"token-{w}.png"))
                    p.keyboard.press("Escape"); p.wait_for_timeout(400)
                    print("after token esc active", p.evaluate("document.activeElement.id"))
            except Exception as e: print("token err",e)
            p.locator("#messageInput").click(); p.keyboard.press("Control+a"); p.keyboard.press("Backspace"); p.wait_for_timeout(300)
            # attach two files -> chips
            try:
                f1=SHOTS/"notes.txt"; f1.write_text("hello notes "*50)
                f2=SHOTS/"a-very-long-file-name-for-a-quarterly-planning-document-final-v2.txt"; f2.write_text("x"*200)
                p.locator("#fileInput").set_input_files([str(f1),str(f2)]); p.wait_for_timeout(1200)
                dump(p,"attach-chips",COMP); p.screenshot(path=str(SHOTS/f"chips-{w}.png"))
                # chip remove buttons geometry + focus
                dump(p,"chip-btns",{"btns":"#fileChips button"})
            except Exception as e: print("attach err",e)
            # sources panel
            try:
                p.locator("#sourcesBtn").click(); p.wait_for_timeout(900)
                dump(p,"sources-open",COMP); p.screenshot(path=str(SHOTS/f"sources-{w}.png"))
                p.keyboard.press("Escape"); p.wait_for_timeout(400)
                print("after sources esc active/expanded", p.evaluate("document.activeElement.id+'/'+document.querySelector('#sourcesBtn').getAttribute('aria-expanded')"))
            except Exception as e: print("sources err",e)
            # More + each popover
            try:
                p.locator("#composerMoreBtn").click(); p.wait_for_timeout(700)
                dump(p,"more-open",COMP); p.screenshot(path=str(SHOTS/f"more-{w}.png"))
                for name,sel in [("mode","#modeBtn"),("tools","#toolsBtn"),("tune","#tuneBtn")]:
                    try:
                        p.locator(sel).click(); p.wait_for_timeout(700)
                        dump(p,"pop-"+name,COMP); p.screenshot(path=str(SHOTS/f"pop-{name}-{w}.png"))
                        p.keyboard.press("Escape"); p.wait_for_timeout(400)
                        print(f"after {name} esc active", p.evaluate("document.activeElement.id"),
                              "moreHidden", p.evaluate("document.querySelector('#composerMore').hidden"))
                        if p.evaluate("document.querySelector('#composerMore').hidden"):
                            p.locator("#composerMoreBtn").click(); p.wait_for_timeout(500)
                    except Exception as e: print(name,"err",e)
                p.keyboard.press("Escape"); p.wait_for_timeout(400)
                print("after more esc active", p.evaluate("document.activeElement.id"))
            except Exception as e: print("more err",e)
            # model dropdown at this width + search typing
            try:
                p.locator("#modelSelectorBtn").click(); p.wait_for_timeout(900)
                dump(p,"model-open",COMP); p.screenshot(path=str(SHOTS/f"model-{w}.png"))
                p.locator("#modelSearch").fill("zzz-no-match"); p.wait_for_timeout(600)
                dump(p,"model-nomatch",{**COMP,"listKids":"#modelList > *,#modelList p"})
                p.screenshot(path=str(SHOTS/f"model-nomatch-{w}.png"))
                p.keyboard.press("Escape"); p.wait_for_timeout(400)
                print("after model esc active", p.evaluate("document.activeElement.id"))
            except Exception as e: print("model err",e)
            if w!=1440:
                print("pageerrors",errs); c.close(); continue
            # send a message, message chrome hover/focus, followups
            try:
                # remove chips first if present
                for _ in range(3):
                    b=p.locator("#fileChips .file-chip-remove").first
                    if b.count() and b.is_visible(): b.click(); p.wait_for_timeout(400)
                    else: break
                p.locator("#messageInput").click(); p.keyboard.type("Say hello in one short line")
                p.keyboard.press("Enter"); p.wait_for_timeout(10000)
                dump(p,"msgs",COMP); p.screenshot(path=str(SHOTS/"msgs.png"))
                # hover assistant msg, tab to actions
                msgs=p.locator(".msg")
                if msgs.count()>1:
                    msgs.nth(1).hover(); p.wait_for_timeout(500); dump(p,"msg-hover",COMP)
                    p.screenshot(path=str(SHOTS/"msg-hover.png"))
            except Exception as e: print("msg err",e)
            # dark composer states
            try:
                p.evaluate("document.documentElement.dataset.theme='dark'"); p.wait_for_timeout(500)
                p.locator("#messageInput").click(); p.keyboard.type("dark typed"); p.wait_for_timeout(300)
                dump(p,"dark",COMP); p.screenshot(path=str(SHOTS/"dark.png"))
                p.locator("#composerMoreBtn").click(); p.wait_for_timeout(600)
                dump(p,"dark-more",COMP); p.screenshot(path=str(SHOTS/"dark-more.png"))
                p.keyboard.press("Escape")
            except Exception as e: print("dark err",e)
            print("pageerrors",errs); c.close()
        browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
