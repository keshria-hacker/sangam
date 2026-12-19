"""FIX38-A after-probe (msg-More part; 38d target crashed mid-click)."""
from __future__ import annotations
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import wait_done
from probe_fix38_chat import dump, SHOTS
from playwright.sync_api import sync_playwright
def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix38e","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block")
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:160]))
        f26.login(p,furl,user="fix38e");p.wait_for_timeout(1500)
        inp=p.locator("#messageInput")
        inp.click();p.keyboard.type("Tell me about the moon please");p.keyboard.press("Enter")
        wait_done(p);p.wait_for_timeout(3000);dump(p,"reply")
        btns=p.locator(".msg .msg-actions button:visible");more=None
        for i in range(btns.count()):
            if (btns.nth(i).get_attribute("aria-label") or "").startswith("More message"):
                more=btns.nth(i);break
        more.click();p.wait_for_timeout(600);dump(p,"msgmore-open")
        msg=p.locator(".msg:visible").first;box=msg.bounding_box();print("msgbox",box)
        p.evaluate("()=>document.querySelector('.msg .msg-content,.msg .assistant-response').dispatchEvent(new PointerEvent('pointerdown',{bubbles:true}))");p.wait_for_timeout(600);dump(p,"msgmore-same-msg-click")
        more.click();p.wait_for_timeout(600);dump(p,"msgmore-reopen")
        more.click();p.wait_for_timeout(600);dump(p,"msgmore-trigger-toggle")
        more.click();p.wait_for_timeout(600)
        # click another action of same message: menu closes (copy still runs)
        btns=p.locator(".msg .msg-actions button:visible")
        for i in range(btns.count()):
            if (btns.nth(i).get_attribute("aria-label") or "").startswith("Copy message"):
                btns.nth(i).click();break
        p.wait_for_timeout(700);dump(p,"msgmore-other-action")
        more.click();p.wait_for_timeout(600)
        p.keyboard.press("Escape");p.wait_for_timeout(400);dump(p,"msgmore-esc")
        print("errs",errs);p.screenshot(path=str(SHOTS/"after-desktop.png"));c.close()
        c=browser.new_context(viewport={"width":390,"height":844},service_workers="block",has_touch=True,is_mobile=True)
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:140]))
        f26.login(p,furl,user="fix38e");p.wait_for_timeout(1800);dump(p,"phone-empty")
        print("phone errs",errs);c.close();browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS;harness.run=run;harness.main()
