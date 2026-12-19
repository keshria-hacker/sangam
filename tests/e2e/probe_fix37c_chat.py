"""FIX37-A probe3: slash caret corruption, upload settle, sources tab order."""
from __future__ import annotations
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix37_chat import dump, clear, SHOTS
from playwright.sync_api import sync_playwright
def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix37c","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block")
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:160]))
        p.on("response",lambda r: print("RESP",r.status,r.url.split('/api/')[-1][:80],flush=True) if '/api/' in r.url and r.request.method!='GET' else None)
        f26.login(p,furl,user="fix37c");p.wait_for_timeout(1500)
        inp=p.locator("#messageInput")
        inp.click();p.keyboard.type("keep /chat");p.wait_for_timeout(700);dump(p,"slash-open")
        p.keyboard.press("ArrowLeft");p.wait_for_timeout(300);dump(p,"slash-left")
        p.keyboard.press("Enter");p.wait_for_timeout(800);dump(p,"slash-enter-after-left")
        clear(p)
        # shift+left selection with trigger
        inp.click();p.keyboard.type("hi :fire");p.wait_for_timeout(700)
        p.keyboard.press("Shift+ArrowLeft");p.wait_for_timeout(300);dump(p,"trig-shift-left")
        p.keyboard.press("Enter");p.wait_for_timeout(600);dump(p,"trig-enter-shift-left")
        clear(p)
        # click caret to middle with slash open
        inp.click();p.keyboard.type("alpha beta /models");p.wait_for_timeout(700);dump(p,"slash2-open")
        box=inp.bounding_box();p.mouse.click(box["x"]+30,box["y"]+box["height"]/2);p.wait_for_timeout(400);dump(p,"slash2-click-start")
        p.keyboard.press("Enter");p.wait_for_timeout(800);dump(p,"slash2-enter-after-click")
        clear(p)
        # sources tab order from button, 8 tabs
        p.locator("#sourcesBtn").focus();p.keyboard.press("Enter");p.wait_for_timeout(1000);dump(p,"sources-kbd-open")
        for i in range(8):
            p.keyboard.press("Tab");p.wait_for_timeout(250);dump(p,f"sources-tab{i+1}")
        p.keyboard.press("Escape");p.wait_for_timeout(400);dump(p,"sources-esc")
        # upload settle long wait
        inp.click();p.keyboard.type("before ")
        p.evaluate("""()=>{const ta=document.querySelector('#messageInput');
          const dt=new DataTransfer();dt.setData('text/plain','z'.repeat(9000));
          ta.dispatchEvent(new ClipboardEvent('paste',{clipboardData:dt,bubbles:true,cancelable:true}));}""")
        for i in range(6):
            p.wait_for_timeout(5000);dump(p,f"upload-wait{(i+1)*5}s")
            if "Uploading" not in str(p.evaluate("()=>document.querySelector('#fileChips')?.innerText")): break
        print("errs",errs);c.close();browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS;harness.run=run;harness.main()
