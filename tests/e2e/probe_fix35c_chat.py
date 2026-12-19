"""FIX35-A probe3: slow send-start, stopped-turn persistence, menus kbd, attach draft."""
from __future__ import annotations
import json, os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import wait_done
from probe_fix34c_chat import DELAY_JS, msgtext
from probe_fix35_chat import dump2, SHOTS
from playwright.sync_api import sync_playwright
def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix35c","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block")
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        c.add_init_script(DELAY_JS)
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:160]))
        # slow the lazy send-path chunks (cold laptop first send)
        def slow(route):
            time.sleep(2.2); route.continue_()
        p.route("**/instant_commands.js", slow)
        f26.login(p,furl,user="fix35c");p.wait_for_timeout(1500)
        inp=p.locator("#messageInput")
        inp.click();p.keyboard.type("slow start question")
        p.keyboard.press("Enter");p.wait_for_timeout(700);dump2(p,"slow-send-start")
        p.keyboard.type(" plus typed more");p.wait_for_timeout(400);dump2(p,"slow-typed-during")
        p.keyboard.press("Enter");p.wait_for_timeout(500);dump2(p,"slow-enter-during")
        p.wait_for_timeout(3500);dump2(p,"slow-settled")
        print("slow text:",msgtext(p))
        p.unroute("**/instant_commands.js", slow)
        # whatever state, get to a saved chat
        if p.locator("#stopBtn:visible").count()==0 and inp.input_value().strip():
            inp.click();p.keyboard.press("End");p.keyboard.press("Enter")
        wait_done(p);p.wait_for_timeout(1500);dump2(p,"saved-chat")
        # stopped turn in saved chat, then reload
        p.evaluate("()=>localStorage.setItem('f34-delay','9000')")
        inp.click();p.keyboard.type("stopped saved question");p.keyboard.press("Enter");p.wait_for_timeout(1500);dump2(p,"gen-stopped-saved")
        p.locator("#stopBtn:visible").click();p.wait_for_timeout(1500);dump2(p,"stopped-saved")
        p.evaluate("()=>localStorage.setItem('f34-delay','0')")
        p.reload();p.wait_for_timeout(3000);dump2(p,"after-reload-stopped")
        print("reload text:",msgtext(p))
        rows=p.locator(".chat-item:visible");print("rows after reload",rows.count(),
              [rows.nth(i).inner_text().replace("\n"," ")[:50] for i in range(rows.count())])
        if rows.count():
            rows.first.click();p.wait_for_timeout(1500);dump2(p,"reopened-after-stop")
            print("reopened text:",msgtext(p))
        # More menu keyboard
        mb=p.locator("#composerMoreBtn");mb.focus();p.keyboard.press("Enter");p.wait_for_timeout(700);dump2(p,"more-kbd-open")
        p.keyboard.press("ArrowDown");p.wait_for_timeout(400);dump2(p,"more-kbd-down")
        p.keyboard.press("ArrowDown");p.wait_for_timeout(400);dump2(p,"more-kbd-down2")
        p.keyboard.press("Tab");p.wait_for_timeout(400);dump2(p,"more-kbd-tab")
        p.keyboard.press("Escape");p.wait_for_timeout(400);dump2(p,"more-kbd-esc")
        # attachment draft across chat switch
        f1=SHOTS/"draft-attach.txt";f1.write_text("draft attach body\n"*10)
        p.locator("#fileInput").set_input_files([str(f1)]);p.wait_for_timeout(3000)
        inp.click();p.keyboard.type("draft with attachment");p.wait_for_timeout(900);dump2(p,"attach-draft")
        nb=p.locator(".sidebar button:has-text('New chat'):visible");nb.first.click();p.wait_for_timeout(1200);dump2(p,"newchat-attach-draft")
        rows=p.locator(".chat-item:visible")
        if rows.count():
            rows.first.click();p.wait_for_timeout(1500);dump2(p,"back-attach-draft")
        # attach while generating + queue attempt with chip
        # first clear draft/send it
        if inp.input_value().strip():
            inp.click();p.keyboard.press("End");p.keyboard.press("Enter");wait_done(p);p.wait_for_timeout(1500);dump2(p,"attach-draft-sent")
        p.evaluate("()=>localStorage.setItem('f34-delay','9000')")
        inp.click();p.keyboard.type("generating base question");p.keyboard.press("Enter");p.wait_for_timeout(1500);dump2(p,"gen-attach")
        f2=SHOTS/"while-gen.txt";f2.write_text("while gen body\n"*10)
        p.locator("#fileInput").set_input_files([str(f2)]);p.wait_for_timeout(1200);dump2(p,"attached-while-gen")
        inp.click();p.keyboard.type("queue with file words");p.keyboard.press("Enter");p.wait_for_timeout(800);dump2(p,"queue-with-chip-enter")
        p.evaluate("()=>localStorage.setItem('f34-delay','0')")
        if p.locator("#stopBtn:visible").count(): p.locator("#stopBtn:visible").click()
        p.wait_for_timeout(2000);dump2(p,"gen-attach-stopped")
        print("final text:",msgtext(p))
        # scroll ancestors
        print("ancestors",json.dumps(p.evaluate("""()=>{let e=document.querySelector('.messages');const out=[];
          while(e&&out.length<8){const s=getComputedStyle(e);out.push({cls:e.className.toString().slice(0,36),id:e.id,oy:s.overflowY,sh:e.scrollHeight,ch:e.clientHeight});e=e.parentElement}return out}""")))
        print("errs",errs);c.close()
        # phone queue + tap outside menus
        c=browser.new_context(viewport={"width":390,"height":844},service_workers="block",has_touch=True,is_mobile=True)
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        c.add_init_script(DELAY_JS)
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:160]))
        f26.login(p,furl,user="fix35c");p.wait_for_timeout(1500);dump2(p,"phone-empty")
        p.locator("#composerMoreBtn").click();p.wait_for_timeout(700);dump2(p,"phone-more")
        p.touchscreen.tap(195,200);p.wait_for_timeout(700);dump2(p,"phone-more-tap-outside")
        p.locator("#modelSelectorBtn").click();p.wait_for_timeout(800);dump2(p,"phone-model")
        p.touchscreen.tap(195,150);p.wait_for_timeout(700);dump2(p,"phone-model-tap-outside")
        p.evaluate("()=>localStorage.setItem('f34-delay','9000')")
        p.locator("#messageInput").click();p.keyboard.type("phone generating question")
        p.locator("#sendBtn").click();p.wait_for_timeout(1500);dump2(p,"phone-gen")
        p.locator("#messageInput").click();p.keyboard.type("phone queued one")
        p.locator("#sendBtn:visible").click();p.wait_for_timeout(600);dump2(p,"phone-queued1")
        p.keyboard.type("phone queued two");p.locator("#sendBtn:visible").click();p.wait_for_timeout(600);dump2(p,"phone-queued2")
        p.screenshot(path=str(SHOTS/"phone-queued2.png"))
        p.evaluate("()=>localStorage.setItem('f34-delay','0')")
        p.locator("#stopBtn:visible").click();p.wait_for_timeout(1800);dump2(p,"phone-stopped-queue")
        print("phone errs",errs);c.close();browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS;harness.run=run;harness.main()
