"""FIX36-A probe2: undo techniques, draft reload, branch/quote focus, more items."""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import wait_done
from probe_fix36_chat import dump, clear, SHOTS
from playwright.sync_api import sync_playwright
def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix36b","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block")
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:160]))
        f26.login(p,furl,user="fix36b");p.wait_for_timeout(1500);dump(p,"empty")
        inp=p.locator("#messageInput")
        # Alt+Enter (setRangeText) undo?
        inp.click();p.keyboard.type("line one");p.keyboard.press("Alt+Enter");p.keyboard.type("line two")
        p.wait_for_timeout(300);dump(p,"alt-enter")
        p.keyboard.press("Control+z");p.wait_for_timeout(300);dump(p,"alt-enter-undo1")
        p.keyboard.press("Control+z");p.wait_for_timeout(300);dump(p,"alt-enter-undo2")
        clear(p)
        # technique check: setRangeText vs execCommand insertText
        inp.click();p.keyboard.type("hello world");p.wait_for_timeout(200)
        p.evaluate("""()=>{const t=document.querySelector('#messageInput');t.focus();
          t.setRangeText('HELLO',0,5,'end');t.dispatchEvent(new Event('input',{bubbles:true}));}""")
        dump(p,"setRangeText");p.keyboard.press("Control+z");p.wait_for_timeout(300);dump(p,"setRangeText-undo")
        clear(p);inp.click();p.keyboard.type("hello world");p.wait_for_timeout(200)
        print("exec ok",p.evaluate("""()=>{const t=document.querySelector('#messageInput');t.focus();
          t.setSelectionRange(0,5);return document.execCommand('insertText',false,'HELLO')}"""))
        dump(p,"execInsert");p.keyboard.press("Control+z");p.wait_for_timeout(300);dump(p,"execInsert-undo")
        p.keyboard.press("Control+Shift+z");p.wait_for_timeout(300);dump(p,"execInsert-redo")
        clear(p)
        # slash insert undo (/figure)
        inp.click();p.keyboard.type("draw /figure");p.wait_for_timeout(700);dump(p,"figure-menu")
        p.keyboard.press("Enter");p.wait_for_timeout(600);dump(p,"figure-inserted")
        p.keyboard.press("Control+z");p.wait_for_timeout(300);dump(p,"figure-undo")
        clear(p)
        # reply, then Quote in draft undo + focus; branch via More; more empty items
        inp.click();p.keyboard.type("What is the capital of France?");p.keyboard.press("Enter")
        wait_done(p);p.wait_for_timeout(1800);dump(p,"reply1")
        inp.click();p.keyboard.type("my own draft words");p.wait_for_timeout(400)
        more=p.locator("button[aria-label='More message actions']:visible");more.last.click();p.wait_for_timeout(700)
        print("more all",json.dumps(p.evaluate("""()=>[...document.querySelectorAll('[role=menu] button,.msg-more-menu button')]
          .filter(e=>e.checkVisibility()).map(e=>({t:e.innerText.trim().slice(0,30),aria:e.getAttribute('aria-label'),
          cls:e.className.toString().slice(0,40),pressed:e.getAttribute('aria-pressed')}))""")))
        q=p.locator("button:has-text('Quote in draft'):visible")
        print("quote btns",q.count())
        if q.count():
            q.last.click();p.wait_for_timeout(700);dump(p,"quoted")
            p.keyboard.press("Control+z");p.wait_for_timeout(400);dump(p,"quote-undo")
        # branch via More (keyboard)
        more=p.locator("button[aria-label='More message actions']:visible")
        if more.count():
            more.last.focus();p.keyboard.press("Enter");p.wait_for_timeout(700);dump(p,"more-again")
            br=p.locator("button:has-text('Branch from here'):visible")
            print("branch in more",br.count())
            if br.count():
                br.first.focus();p.keyboard.press("Enter");p.wait_for_timeout(500);dump(p,"branch-pressed")
                p.wait_for_timeout(3000);dump(p,"branch-settled")
        # draft reload proper (Shift+Enter), then reopen chat if needed
        clear(p);inp.click();p.keyboard.type("draft line one");p.keyboard.press("Shift+Enter")
        p.keyboard.type("second line here");p.wait_for_timeout(1500);dump(p,"draft-before-reload")
        p.reload(wait_until="domcontentloaded");p.wait_for_timeout(3500);dump(p,"after-reload")
        rows=p.locator(".chat-item:visible");print("chat rows",rows.count(),
              [rows.nth(i).inner_text().replace("\n"," ")[:50] for i in range(min(rows.count(),5))])
        if rows.count():
            rows.first.click();p.wait_for_timeout(2000);dump(p,"reopened-chat")
        print("errs",errs);c.close();browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS;harness.run=run;harness.main()
