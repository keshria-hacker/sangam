"""FIX34-A after-probe: leave guard, stop holds queue, queue-send, preview focus."""
from __future__ import annotations
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import wait_done
from probe_fix34_chat import dump, SHOTS
from probe_fix34c_chat import DELAY_JS, msgtext
from probe_fix34d_chat import CONTROLS
from playwright.sync_api import sync_playwright
def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix34e","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block")
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        c.add_init_script(DELAY_JS)
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:160]))
        f26.login(p,furl,user="fix34e");p.wait_for_timeout(1500);dump(p,"empty")
        inp=p.locator("#messageInput")
        # seed a saved chat to try opening during generation
        inp.click();p.keyboard.type("First saved question about maps");p.keyboard.press("Enter")
        wait_done(p);p.wait_for_timeout(1500);dump(p,"saved-chat")
        nb=p.locator(".sidebar button:has-text('New chat'):visible");nb.first.click();p.wait_for_timeout(1000)
        dump(p,"new-empty")
        # generating first turn of a new chat
        p.evaluate("()=>localStorage.setItem('f34-delay','9000')")
        inp.click();p.keyboard.type("Explain gravity simply please");p.keyboard.press("Enter")
        p.wait_for_timeout(1200);dump(p,"generating")
        print("controls generating-empty",json.dumps(p.evaluate(CONTROLS)))
        # New chat refused
        nb.first.click();p.wait_for_timeout(800);dump(p,"newchat-refused")
        # open saved chat refused
        rows=p.locator(".chat-item:visible");print("rows",rows.count())
        if rows.count():
            rows.first.click();p.wait_for_timeout(800);dump(p,"open-refused")
        # queue-send appears with words, click it
        inp.click();p.keyboard.type("first queued words");p.wait_for_timeout(500);dump(p,"typed-while-gen")
        print("controls typed-while-gen",json.dumps(p.evaluate(CONTROLS)))
        print("send aria",p.locator("#sendBtn").get_attribute("aria-label"))
        p.locator("#sendBtn:visible").click();p.wait_for_timeout(600);dump(p,"queued-by-click")
        p.keyboard.type("second queued words");p.keyboard.press("Enter");p.wait_for_timeout(600);dump(p,"queued2")
        # Stop: queue returns to composer, nothing sends after
        p.evaluate("()=>localStorage.setItem('f34-delay','0')")
        p.locator("#stopBtn:visible").click();p.wait_for_timeout(1500);dump(p,"stopped")
        print("stopped text:",msgtext(p))
        p.wait_for_timeout(4000);dump(p,"stopped-settled")
        print("settled text:",msgtext(p))
        p.screenshot(path=str(SHOTS/"after-stopped.png"))
        # send the put-back words manually: one generation, then done
        inp.click();p.keyboard.press("Enter");wait_done(p);p.wait_for_timeout(1500);dump(p,"resent-putback")
        print("resent text:",msgtext(p))
        # preview focus: open while uploading, wait for upload, Escape
        f1=SHOTS/"preview-focus.txt";f1.write_text("preview focus body\n"*20)
        p.locator("#fileInput").set_input_files([str(f1)]);p.wait_for_timeout(700);dump(p,"attached-uploading")
        prev=p.locator(".file-chip-preview:visible")
        print("preview btn",prev.count())
        if prev.count():
            prev.first.focus();p.keyboard.press("Enter");p.wait_for_timeout(800);dump(p,"preview-open")
            p.wait_for_timeout(4000);dump(p,"preview-upload-done")
            p.keyboard.press("Escape");p.wait_for_timeout(700);dump(p,"preview-esc")
            print("active aria",p.evaluate("()=>document.activeElement?.getAttribute('aria-label')"))
        print("errs",errs);c.close()
        # phone queue-send geometry
        c=browser.new_context(viewport={"width":390,"height":844},service_workers="block",has_touch=True,is_mobile=True)
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        c.add_init_script(DELAY_JS)
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:160]))
        f26.login(p,furl,user="fix34e");p.wait_for_timeout(1500);dump(p,"phone-empty")
        print("phone controls idle",json.dumps(p.evaluate(CONTROLS)))
        p.evaluate("()=>localStorage.setItem('f34-delay','9000')")
        p.locator("#messageInput").click();p.keyboard.type("Explain gravity simply")
        p.locator("#sendBtn").click();p.wait_for_timeout(1200);dump(p,"phone-generating")
        p.locator("#messageInput").click();p.keyboard.type("phone queued words")
        p.wait_for_timeout(500);dump(p,"phone-typed-while-gen")
        print("phone controls typed",json.dumps(p.evaluate(CONTROLS)))
        print("phone send aria",p.locator("#sendBtn").get_attribute("aria-label"))
        p.screenshot(path=str(SHOTS/"phone-queue-send.png"))
        p.locator("#sendBtn:visible").click();p.wait_for_timeout(700);dump(p,"phone-queued-by-tap")
        p.evaluate("()=>localStorage.setItem('f34-delay','0')")
        p.locator("#stopBtn:visible").click();p.wait_for_timeout(1500);dump(p,"phone-stopped")
        p.wait_for_timeout(3000);dump(p,"phone-stopped-settled")
        print("phone errs",errs);c.close();browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS;harness.run=run;harness.main()
