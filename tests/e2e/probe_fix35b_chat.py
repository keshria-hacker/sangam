"""FIX35-A probe2: send-start merge, tab body, scroller, queue edit, failure."""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import wait_done
from probe_fix34_chat import dump
from probe_fix34c_chat import DELAY_JS, msgtext
from probe_fix35_chat import dump2, SHOTS
from playwright.sync_api import sync_playwright
FAIL_JS = """(()=>{const orig=window.fetch.bind(window);
 window.fetch=async (input,init={})=>{const url=typeof input==='string'?input:input.url;
  if(localStorage.getItem('f35-fail')==='1'&&url.includes('/chat/stream')){
    localStorage.setItem('f35-fail','0');
    return new Response(JSON.stringify({detail:'mock boom'}),{status:500,headers:{'Content-Type':'application/json'}});}
  return orig(input,init);};})()"""
def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix35b","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block")
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        c.add_init_script(DELAY_JS); c.add_init_script(FAIL_JS)
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:160]))
        f26.login(p,furl,user="fix35b");p.wait_for_timeout(1500)
        inp=p.locator("#messageInput")
        # --- first send: poll state every 150ms, type during window
        p.evaluate("()=>localStorage.setItem('f34-delay','8000')")
        inp.click();p.keyboard.type("first question alpha")
        import time; t0=time.time(); p.keyboard.press("Enter")
        for i in range(10):
            p.wait_for_timeout(150)
            st=p.evaluate("()=>({input:document.querySelector('#messageInput').value,msgs:document.querySelectorAll('.msg').length,stop:!!document.querySelector('#stopBtn')?.checkVisibility(),send:!!document.querySelector('#sendBtn')?.checkVisibility()})")
            print(f"t+{int((time.time()-t0)*1000)}ms",json.dumps(st),flush=True)
            if i==1:
                p.keyboard.type(" typed-during-send"); print("typed during send-start",flush=True)
        dump2(p,"after-first-send-typed-during")
        p.wait_for_timeout(3000);dump2(p,"settled-typed-during")
        print("text:",msgtext(p))
        # if nothing sent, Enter now
        if p.locator("#stopBtn:visible").count()==0:
            inp.click();p.keyboard.press("End");p.keyboard.press("Enter");p.wait_for_timeout(1500);dump2(p,"resent-after-merge")
            print("resent text:",msgtext(p))
        p.evaluate("()=>localStorage.setItem('f34-delay','0')")
        if p.locator("#stopBtn:visible").count(): p.locator("#stopBtn:visible").click()
        p.wait_for_timeout(1500);dump2(p,"stopped1")
        inp.click();p.keyboard.press("Control+a");p.keyboard.press("Backspace")
        # --- tab BODY identify + control visual order
        print("controls geom",json.dumps(p.evaluate("""()=>[...document.querySelectorAll('#composer button,#composer textarea,#composer select,#composer [tabindex]')]
          .filter(e=>e.checkVisibility()).map(e=>{const r=e.getBoundingClientRect();return{id:e.id||e.className.toString().slice(0,24),x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),tab:e.tabIndex,aria:e.getAttribute('aria-label')}})""")))
        inp.click()
        for i in range(9):
            p.keyboard.press("Tab");p.wait_for_timeout(200)
            print("tab",i,p.evaluate("()=>{const a=document.activeElement;return a.tagName+'#'+a.id+'.'+a.className.toString().slice(0,40)+' tab='+a.tabIndex}"))
        # --- queue remove individual (proper generating first)
        inp.click();p.keyboard.type("base question for queue");p.keyboard.press("Enter")
        wait_done(p);p.wait_for_timeout(1200)
        p.evaluate("()=>localStorage.setItem('f34-delay','9000')")
        inp.click();p.keyboard.type("long reply please now");p.keyboard.press("Enter");p.wait_for_timeout(1500);dump2(p,"gen2")
        p.keyboard.type("queued alpha one");p.keyboard.press("Enter");p.wait_for_timeout(400)
        p.keyboard.type("queued beta two");p.keyboard.press("Enter");p.wait_for_timeout(600);dump2(p,"queued2proper")
        qb=p.locator(".chat-queue-item button:visible")
        print("queue btns",qb.count(),[(qb.nth(i).inner_text(),qb.nth(i).get_attribute("aria-label"),qb.nth(i).bounding_box()) for i in range(qb.count())])
        if qb.count()>=2:
            qb.first.focus();p.keyboard.press("Enter");p.wait_for_timeout(600);dump2(p,"queue-first-removed")
        p.evaluate("()=>localStorage.setItem('f34-delay','0')")
        if p.locator("#stopBtn:visible").count(): p.locator("#stopBtn:visible").click()
        p.wait_for_timeout(1500);dump2(p,"queue-stop-after-remove")
        inp.click();p.keyboard.press("Control+a");p.keyboard.press("Backspace")
        # --- stream failure + retry
        p.evaluate("()=>localStorage.setItem('f35-fail','1')")
        inp.click();p.keyboard.type("failure path question");p.keyboard.press("Enter")
        p.wait_for_timeout(3500);dump2(p,"stream-failed")
        print("failed text:",msgtext(p))
        p.screenshot(path=str(SHOTS/"failed.png"))
        btns=p.locator(".messages button:visible")
        print("failed btns",[(btns.nth(i).inner_text()[:26],btns.nth(i).get_attribute("aria-label")) for i in range(min(btns.count(),14))])
        retry=p.locator("button:has-text('Retry'):visible,button:has-text('Try again'):visible,button[aria-label*='Retry']:visible")
        print("retry",retry.count())
        if retry.count():
            retry.first.click();p.wait_for_timeout(1500);dump2(p,"retry-clicked")
            wait_done(p);p.wait_for_timeout(1500);dump2(p,"retry-done")
            print("retry text:",msgtext(p))
        # --- edit save changed
        ed=p.locator("button[aria-label='Edit message']:visible")
        print("edit btns",ed.count())
        if ed.count():
            ed.last.click();p.wait_for_timeout(700);dump2(p,"edit-last-open")
            ta=p.locator(".msg-edit-textarea:visible")
            if ta.count():
                ta.first.fill("edited question about oceans");p.wait_for_timeout(300)
                sv=p.locator("button[aria-label='Save message changes']:visible")
                print("save",sv.count(),sv.first.is_disabled() if sv.count() else None)
                if sv.count(): sv.first.click()
                p.wait_for_timeout(1500);dump2(p,"edit-saved")
                wait_done(p);p.wait_for_timeout(1500);dump2(p,"edit-saved-done")
                print("edit text:",msgtext(p))
        # --- scroller identify + scroll up while streaming long history
        print("scrollers",json.dumps(p.evaluate("""()=>[...document.querySelectorAll('*')].filter(e=>e.scrollHeight>e.clientHeight+50&&e.clientHeight>200)
          .slice(0,8).map(e=>({cls:e.className.toString().slice(0,40),id:e.id,sh:e.scrollHeight,ch:e.clientHeight,st:Math.round(e.scrollTop),oy:getComputedStyle(e).overflowY}))""")))
        print("window scroll",p.evaluate("()=>[scrollY,document.documentElement.scrollHeight,innerHeight]"))
        # --- model menu no-match + select focus
        p.locator("#modelSelectorBtn").click();p.wait_for_timeout(800);dump2(p,"model-open")
        p.keyboard.type("zzzznope");p.wait_for_timeout(700);dump2(p,"model-nomatch")
        print("model menu text",p.evaluate("()=>document.querySelector('#modelDropdown')?.innerText.replace(/\\s+/g,' ').slice(0,300)"))
        p.keyboard.press("Enter");p.wait_for_timeout(600);dump2(p,"model-nomatch-enter")
        p.keyboard.press("Escape");p.wait_for_timeout(500);dump2(p,"model-esc")
        # --- More menu items
        p.locator("#composerMoreBtn").click();p.wait_for_timeout(700);dump2(p,"more-open")
        print("more items",json.dumps(p.evaluate("""()=>[...document.querySelectorAll('#composerMore button')].filter(e=>e.checkVisibility())
          .map(e=>({t:e.innerText.replace(/\\s+/g,' ').slice(0,44),dis:e.disabled,aria:e.getAttribute('aria-label'),exp:e.getAttribute('aria-expanded')}))""")))
        # resize to phone with More open
        p.set_viewport_size({"width":390,"height":844});p.wait_for_timeout(900);dump2(p,"resized-phone-more-open")
        p.screenshot(path=str(SHOTS/"resize-phone-more.png"))
        p.keyboard.press("Escape");p.wait_for_timeout(500);dump2(p,"resize-esc")
        p.set_viewport_size({"width":720,"height":900});p.wait_for_timeout(900);dump2(p,"width720")
        p.screenshot(path=str(SHOTS/"width720.png"))
        p.set_viewport_size({"width":1440,"height":900});p.wait_for_timeout(700);dump2(p,"back1440")
        print("errs",errs);c.close();browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS;harness.run=run;harness.main()
