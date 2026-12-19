"""FIX35-A after-probe: send-start isolation, focus, queue cap, label truth."""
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
from probe_fix35b_chat import FAIL_JS
from playwright.sync_api import sync_playwright
def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix35d","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block")
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        c.add_init_script(DELAY_JS); c.add_init_script(FAIL_JS)
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:160]))
        def slow(route):
            time.sleep(2.2); route.continue_()
        p.route("**/instant_commands.js", slow)
        f26.login(p,furl,user="fix35d");p.wait_for_timeout(1500);dump2(p,"empty")
        inp=p.locator("#messageInput")
        inp.click();p.keyboard.type("slow start question")
        p.keyboard.press("Enter");p.wait_for_timeout(700);dump2(p,"slow-send-start")
        print("send aria busy",p.locator("#sendBtn").get_attribute("aria-label"),
              p.evaluate("()=>document.querySelector('#composer').getAttribute('aria-busy')"))
        p.keyboard.type(" plus typed more");p.wait_for_timeout(400);dump2(p,"slow-typed-during")
        p.wait_for_timeout(3000);dump2(p,"slow-settled")
        print("slow text:",msgtext(p))
        p.unroute("**/instant_commands.js", slow)
        wait_done(p);p.wait_for_timeout(1500);dump2(p,"slow-done-draft-kept")
        # send the preserved suffix as its own turn
        if inp.input_value().strip():
            inp.click();p.keyboard.press("End");p.keyboard.press("Enter")
            wait_done(p);p.wait_for_timeout(1500);dump2(p,"suffix-sent")
            print("suffix text:",msgtext(p))
        # stream failure -> Retry focus
        p.evaluate("()=>localStorage.setItem('f35-fail','1')")
        inp.click();p.keyboard.type("failure focus question");p.keyboard.press("Enter")
        p.wait_for_timeout(3500);dump2(p,"stream-failed")
        retry=p.locator("button:has-text('Retry'):visible")
        print("retry",retry.count())
        if retry.count():
            retry.first.focus();p.keyboard.press("Enter");p.wait_for_timeout(1200);dump2(p,"retry-enter")
            wait_done(p);p.wait_for_timeout(1500);dump2(p,"retry-done")
        # edit save focus during branch
        ed=p.locator("button[aria-label='Edit message']:visible")
        if ed.count():
            ed.last.click();p.wait_for_timeout(700)
            ta=p.locator(".msg-edit-textarea:visible")
            if ta.count():
                ta.first.fill("edited focus question");p.wait_for_timeout(300)
                sv=p.locator("button[aria-label='Save message changes']:visible")
                sv.first.focus();p.keyboard.press("Enter");p.wait_for_timeout(600);dump2(p,"edit-saving")
                p.wait_for_timeout(1500);dump2(p,"edit-saved-mid")
                wait_done(p);p.wait_for_timeout(2000);dump2(p,"edit-saved-done")
                print("edit text:",msgtext(p))
        # attachments-wait label while generating with chip+text
        p.evaluate("()=>localStorage.setItem('f34-delay','9000')")
        inp.click();p.keyboard.type("generating label question");p.keyboard.press("Enter");p.wait_for_timeout(1500)
        f1=SHOTS/"label-chip.txt";f1.write_text("label body\n"*10)
        p.locator("#fileInput").set_input_files([str(f1)]);p.wait_for_timeout(1500)
        inp.click();p.keyboard.type("words with chip");p.wait_for_timeout(600);dump2(p,"chip-typed-generating")
        print("send aria chip",p.locator("#sendBtn").get_attribute("aria-label"))
        p.evaluate("()=>localStorage.setItem('f34-delay','0')")
        if p.locator("#stopBtn:visible").count(): p.locator("#stopBtn:visible").click()
        p.wait_for_timeout(1800);dump2(p,"label-stopped")
        print("errs",errs);c.close()
        # phone queue cap: 5 queued
        c=browser.new_context(viewport={"width":390,"height":844},service_workers="block",has_touch=True,is_mobile=True)
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        c.add_init_script(DELAY_JS)
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:160]))
        f26.login(p,furl,user="fix35d");p.wait_for_timeout(1500);dump2(p,"phone-empty")
        p.evaluate("()=>localStorage.setItem('f34-delay','12000')")
        p.locator("#messageInput").click();p.keyboard.type("phone generating question")
        p.locator("#sendBtn").click();p.wait_for_timeout(1500);dump2(p,"phone-gen")
        for i in range(5):
            p.locator("#messageInput").click();p.keyboard.type(f"phone queued {i+1}")
            p.locator("#sendBtn:visible").click();p.wait_for_timeout(500)
        dump2(p,"phone-queued5")
        print("queue geom",json.dumps(p.evaluate("""()=>{const q=document.querySelector('.chat-queue');
          const r=q.getBoundingClientRect();return{h:Math.round(r.height),sh:q.scrollHeight,ch:q.clientHeight}}""")))
        p.screenshot(path=str(SHOTS/"phone-queued5.png"))
        p.evaluate("()=>localStorage.setItem('f34-delay','0')")
        p.locator("#stopBtn:visible").click();p.wait_for_timeout(2000);dump2(p,"phone-stopped5")
        print("phone errs",errs);c.close();browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS;harness.run=run;harness.main()
