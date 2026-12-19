"""FIX36-A after-probe: undoable composer edits, version/branch focus."""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix36_chat import dump, clear, SHOTS
from playwright.sync_api import sync_playwright
def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix36d","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block")
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:160]))
        f26.login(p,furl,user="fix36d");p.wait_for_timeout(1500);dump(p,"empty")
        inp=p.locator("#messageInput")
        inp.click();p.keyboard.type("hello :smile");p.wait_for_timeout(700)
        p.keyboard.press("Enter");p.wait_for_timeout(400);dump(p,"emoji-inserted")
        p.keyboard.press("Control+z");p.wait_for_timeout(400);dump(p,"emoji-undo")
        p.keyboard.press("Control+Shift+z");p.wait_for_timeout(400);dump(p,"emoji-redo")
        clear(p)
        inp.click();p.keyboard.type("make this bold please");p.keyboard.press("Control+a")
        p.keyboard.press("Control+b");p.wait_for_timeout(400);dump(p,"ctrl-b")
        p.keyboard.press("Control+z");p.wait_for_timeout(400);dump(p,"ctrl-b-undo")
        clear(p)
        inp.click();p.keyboard.type("line one");p.keyboard.press("Alt+Enter")
        p.wait_for_timeout(300);dump(p,"alt-enter")
        p.keyboard.press("Control+z");p.wait_for_timeout(300);dump(p,"alt-enter-undo")
        clear(p)
        inp.click();p.keyboard.type("draw /figure");p.wait_for_timeout(700)
        p.keyboard.press("Enter");p.wait_for_timeout(600)
        print("figure len",len(inp.input_value()))
        p.keyboard.press("Control+z");p.wait_for_timeout(400);dump(p,"figure-undo")
        clear(p)
        # slash action token removal undo (/chat runs, token removed)
        inp.click();p.keyboard.type("keep words /chat");p.wait_for_timeout(700);dump(p,"slash-chat-menu")
        p.keyboard.press("Enter");p.wait_for_timeout(900);dump(p,"slash-chat-ran")
        p.keyboard.press("Control+z");p.wait_for_timeout(400);dump(p,"slash-chat-undo")
        clear(p)
        inp.click();p.keyboard.type("What is the capital of France?");p.keyboard.press("Enter")
        p.wait_for_selector("button[aria-label*='Regenerate']:visible",timeout=30000)
        p.wait_for_timeout(1500);dump(p,"reply1")
        # quote undo
        inp.click();p.keyboard.type("my own draft words");p.wait_for_timeout(300)
        more=p.locator("button[aria-label='More message actions']:visible");more.last.click();p.wait_for_timeout(600)
        q=p.locator("button:has-text('Quote in draft'):visible");q.last.click();p.wait_for_timeout(700);dump(p,"quoted")
        p.keyboard.press("Control+z");p.wait_for_timeout(400);dump(p,"quote-undo")
        clear(p)
        # version pager focus both ends + restore
        rg=p.locator("button[aria-label*='Regenerate']:visible");rg.last.click()
        p.wait_for_selector(".version-prev-btn:visible",timeout=30000);p.wait_for_timeout(1500);dump(p,"regen-done")
        prev=p.locator(".version-prev-btn:visible");prev.last.focus();p.keyboard.press("Enter")
        p.wait_for_timeout(700);dump(p,"version-prev")
        nxt=p.locator(".version-next-btn:visible");nxt.last.focus();p.keyboard.press("Enter")
        p.wait_for_timeout(700);dump(p,"version-next")
        prev=p.locator(".version-prev-btn:visible");prev.last.click();p.wait_for_timeout(700);dump(p,"version-prev-click")
        rs=p.locator(".version-restore-btn:visible");rs.last.focus();p.keyboard.press("Enter")
        p.wait_for_timeout(600);dump(p,"restore-pressed");p.wait_for_timeout(2500);dump(p,"restore-settled")
        # branch focus
        more=p.locator("button[aria-label='More message actions']:visible");more.last.focus()
        p.keyboard.press("Enter");p.wait_for_timeout(700)
        br=p.locator("button:has-text('Branch from here'):visible");br.first.focus()
        p.keyboard.press("Enter");p.wait_for_timeout(500);dump(p,"branch-pressed")
        for _ in range(20):
            p.wait_for_timeout(1000)
            if p.evaluate("()=>document.activeElement.id")=="messageInput": break
        dump(p,"branch-settled")
        rows=p.locator(".chat-item:visible");print("rows",[rows.nth(i).inner_text().replace(chr(10)," ")[:50] for i in range(min(rows.count(),4))])
        print("errs",errs);p.screenshot(path=str(SHOTS/"after-desktop.png"));c.close()
        c=browser.new_context(viewport={"width":390,"height":844},service_workers="block",has_touch=True,is_mobile=True)
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:140]))
        f26.login(p,furl,user="fix36d");p.wait_for_timeout(1500);dump(p,"phone-empty")
        print("phone errs",errs);c.close();browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS;harness.run=run;harness.main()
