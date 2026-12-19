"""FIX36-A probe3: feedback/restore/edit-reply/save-doc focus + duplicates."""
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
def more_item(p,text):
    more=p.locator("button[aria-label='More message actions']:visible");more.last.click();p.wait_for_timeout(600)
    b=p.locator(f"button:has-text('{text}'):visible");print(text,"btns",b.count());return b
def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix36c","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block")
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:160]))
        f26.login(p,furl,user="fix36c");p.wait_for_timeout(1500)
        inp=p.locator("#messageInput")
        inp.click();p.keyboard.type("What is the capital of France?");p.keyboard.press("Enter")
        p.wait_for_selector("button[aria-label*='Regenerate']:visible",timeout=30000);p.wait_for_timeout(1500);dump(p,"reply1")
        # feedback thumbs via More, keyboard
        more=p.locator("button[aria-label='More message actions']:visible");more.last.focus()
        p.keyboard.press("Enter");p.wait_for_timeout(600)
        th=p.locator("button[aria-label='Thumbs up']:visible");print("thumbs",th.count())
        if th.count():
            th.last.focus();p.keyboard.press("Enter");p.wait_for_timeout(900);dump(p,"thumbs-up")
            print("pressed now",p.evaluate("""()=>[...document.querySelectorAll("button[aria-label='Thumbs up']")]
              .map(e=>({p:e.getAttribute('aria-pressed'),vis:e.checkVisibility()}))"""))
        # regenerate -> version restore focus
        rg=p.locator("button[aria-label*='Regenerate']:visible")
        if rg.count():
            rg.last.click();p.wait_for_timeout(1000);p.wait_for_selector(".version-prev-btn:visible",timeout=30000);p.wait_for_timeout(1500);dump(p,"regen-done")
        prev=p.locator(".version-prev-btn:visible")
        if prev.count():
            prev.last.click();p.wait_for_timeout(700);dump(p,"version-prev-click")
            rs=p.locator(".version-restore-btn:visible");print("restore",rs.count(),
                  rs.last.inner_text() if rs.count() else "")
            if rs.count():
                rs.last.focus();p.keyboard.press("Enter");p.wait_for_timeout(600);dump(p,"restore-pressed")
                p.wait_for_timeout(2500);dump(p,"restore-settled")
        # edit reply open/cancel focus
        b=more_item(p,"Edit reply")
        if b.count():
            b.last.focus();p.keyboard.press("Enter");p.wait_for_timeout(900);dump(p,"edit-reply-open")
            print("edit-reply fields",p.evaluate("""()=>[...document.querySelectorAll('textarea,input')]
              .filter(e=>e.checkVisibility()).map(e=>({id:e.id,cls:e.className.toString().slice(0,40),v:(e.value||'').slice(0,40)}))"""))
            p.keyboard.press("Escape");p.wait_for_timeout(700);dump(p,"edit-reply-esc")
        # save as document: focus + double click duplicate?
        b=more_item(p,"Save as document")
        if b.count():
            b.last.focus();p.keyboard.press("Enter");p.wait_for_timeout(600);dump(p,"save-doc-pressed")
            p.wait_for_timeout(2500);dump(p,"save-doc-settled")
        # labels dialog focus return
        b=more_item(p,"Edit labels")
        if b.count():
            b.last.focus();p.keyboard.press("Enter");p.wait_for_timeout(900);dump(p,"labels-open")
            p.keyboard.press("Escape");p.wait_for_timeout(700);dump(p,"labels-esc")
        print("errs",errs);c.close();browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS;harness.run=run;harness.main()
