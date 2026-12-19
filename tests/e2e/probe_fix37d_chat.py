"""FIX37-A after-probe: stale-menu guard, trigger nav parity, sources focus."""
from __future__ import annotations
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import wait_done
from probe_fix37_chat import dump, clear, SHOTS
from playwright.sync_api import sync_playwright
def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix37d","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block")
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:160]))
        f26.login(p,furl,user="fix37d");p.wait_for_timeout(1500);dump(p,"empty")
        inp=p.locator("#messageInput")
        # normal trigger select still works + undo
        inp.click();p.keyboard.type("hello :smile");p.wait_for_timeout(700);dump(p,"trig-open")
        p.keyboard.press("Enter");p.wait_for_timeout(500);dump(p,"trig-enter-normal")
        p.keyboard.press("Control+z");p.wait_for_timeout(400);dump(p,"trig-undo")
        clear(p)
        # ArrowLeft closes; Enter now sends draft as written
        inp.click();p.keyboard.type("hello :smile");p.wait_for_timeout(700)
        p.keyboard.press("ArrowLeft");p.wait_for_timeout(400);dump(p,"trig-arrowleft")
        p.keyboard.press("ArrowRight");p.wait_for_timeout(300);dump(p,"trig-arrowright-back")
        clear(p)
        inp.click();p.keyboard.type("keep /chat");p.wait_for_timeout(700)
        p.keyboard.press("ArrowLeft");p.wait_for_timeout(400);dump(p,"slash-arrowleft")
        clear(p)
        # Ctrl+A closes; Enter not swallowed by menu (selection intact before)
        inp.click();p.keyboard.type("hi :heart");p.wait_for_timeout(700)
        p.keyboard.press("Control+a");p.wait_for_timeout(400);dump(p,"trig-ctrl-a")
        clear(p)
        # click to start closes slash
        inp.click();p.keyboard.type("alpha beta /models");p.wait_for_timeout(700)
        box=inp.bounding_box();p.mouse.click(box["x"]+30,box["y"]+box["height"]/2)
        p.wait_for_timeout(400);dump(p,"slash-click-start")
        clear(p)
        # trigger Home/End/Page parity
        inp.click();p.keyboard.type("x :s");p.wait_for_timeout(700);dump(p,"trig2-open")
        for k in ["End","Home","PageDown","PageUp"]:
            p.keyboard.press(k);p.wait_for_timeout(350);dump(p,f"trig2-{k}")
        p.keyboard.press("Escape");clear(p)
        # typing continues to filter (menu stays)
        inp.click();p.keyboard.type("/");p.wait_for_timeout(500)
        p.keyboard.type("cha");p.wait_for_timeout(600);dump(p,"slash-typing-filter")
        p.keyboard.press("Backspace");p.wait_for_timeout(500);dump(p,"slash-backspace")
        p.keyboard.press("Escape");clear(p)
        # sources focus + tab flow + escape return
        p.locator("#sourcesBtn").focus();p.keyboard.press("Enter");p.wait_for_timeout(1000);dump(p,"sources-open")
        for i in range(4):
            p.keyboard.press("Tab");p.wait_for_timeout(250);dump(p,f"sources-tab{i+1}")
        p.keyboard.press("Escape");p.wait_for_timeout(400);dump(p,"sources-esc")
        # send still works end to end
        inp.click();p.keyboard.type("What is the capital of France?");p.keyboard.press("Enter")
        wait_done(p);p.wait_for_timeout(3000);dump(p,"reply1")
        print("errs",errs);p.screenshot(path=str(SHOTS/"after-desktop.png"));c.close()
        c=browser.new_context(viewport={"width":390,"height":844},service_workers="block",has_touch=True,is_mobile=True)
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:140]))
        f26.login(p,furl,user="fix37d");p.wait_for_timeout(1500);dump(p,"phone-empty")
        print("phone errs",errs);c.close();browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS;harness.run=run;harness.main()
