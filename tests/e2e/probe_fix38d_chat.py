"""FIX38-A after-probe: italic-on-bold, link toggle, msg-More outside press."""
from __future__ import annotations
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import wait_done
from probe_fix38_chat import dump, clear, SHOTS
from playwright.sync_api import sync_playwright
def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix38d","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block")
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:160]))
        f26.login(p,furl,user="fix38d");p.wait_for_timeout(1500);dump(p,"empty")
        inp=p.locator("#messageInput")
        for label,text,key,sel in [("italic-on-bold","**bold me**","Control+i",None),
                                   ("italic-inner-bold","**bold me**","Control+i",(2,9)),
                                   ("italic-off","*ital me*","Control+i",None),
                                   ("italic-off-both","***both***","Control+i",None)]:
            inp.click();p.keyboard.insert_text(text);p.wait_for_timeout(250)
            if sel: p.evaluate(f"()=>{{const t=document.querySelector('#messageInput');t.focus();t.setSelectionRange({sel[0]},{sel[1]})}}")
            else: p.keyboard.press("Control+a")
            p.keyboard.press(key);p.wait_for_timeout(350);dump(p,label)
            p.keyboard.press(key);p.wait_for_timeout(350);dump(p,label+"-again");clear(p)
        # link on, then Link again with url span selected (its own selection)
        inp.click();p.keyboard.insert_text("click here");p.keyboard.press("Control+a")
        p.locator("[data-format-toggle]").click();p.wait_for_timeout(400)
        p.locator("[data-format-action=link]").click();p.wait_for_timeout(350);dump(p,"link-once")
        p.locator("[data-format-action=link]").click();p.wait_for_timeout(350);dump(p,"link-twice-urlsel")
        p.keyboard.press("Control+a");p.locator("[data-format-action=link]").click();p.wait_for_timeout(350);dump(p,"link-again")
        p.keyboard.press("Control+a");p.locator("[data-format-action=link]").click();p.wait_for_timeout(350);dump(p,"link-off-whole")
        p.keyboard.press("Escape");clear(p)
        # message More: outside-menu press on same message closes; trigger toggles
        inp.click();p.keyboard.type("Tell me about the moon please");p.keyboard.press("Enter")
        wait_done(p);p.wait_for_timeout(3000);dump(p,"reply")
        btns=p.locator(".msg .msg-actions button:visible")
        more=None
        for i in range(btns.count()):
            if (btns.nth(i).get_attribute("aria-label") or "").startswith("More message"):
                more=btns.nth(i);break
        more.click();p.wait_for_timeout(600);dump(p,"msgmore-open")
        msg=p.locator(".msg:visible").first;box=msg.bounding_box()
        p.mouse.click(box["x"]+80,box["y"]+20);p.wait_for_timeout(600);dump(p,"msgmore-same-msg-click")
        more.click();p.wait_for_timeout(600);dump(p,"msgmore-reopen")
        more.click();p.wait_for_timeout(600);dump(p,"msgmore-trigger-toggle")
        more.click();p.wait_for_timeout(600)
        p.keyboard.press("Escape");p.wait_for_timeout(400);dump(p,"msgmore-esc")
        print("errs",errs);p.screenshot(path=str(SHOTS/"after-desktop.png"));c.close()
        c=browser.new_context(viewport={"width":390,"height":844},service_workers="block",has_touch=True,is_mobile=True)
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:140]))
        f26.login(p,furl,user="fix38d");p.wait_for_timeout(1800);dump(p,"phone-empty")
        print("phone errs",errs);c.close();browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS;harness.run=run;harness.main()
