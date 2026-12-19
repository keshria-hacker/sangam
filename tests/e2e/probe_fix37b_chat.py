"""FIX37-A probe2: caret-move stale menus, sources, edit-in-gen, overflow, msg-more kbd."""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import wait_done
from probe_fix37_chat import dump, clear, SHOTS
from playwright.sync_api import sync_playwright
EXTRA="""()=>{const vis=e=>e&&e.checkVisibility();
 return{srcPicker:[...document.querySelectorAll('#notebookSourcePicker')].map(e=>[e.hidden,vis(e),e.innerText.replace(/\\s+/g,' ').slice(0,120)]),
 srcExpanded:document.querySelector('#sourcesBtn')?.getAttribute('aria-expanded'),
 chips:[...document.querySelectorAll('#fileChips > *')].filter(vis).map(e=>{const r=e.getBoundingClientRect();return[Math.round(r.width),Math.round(r.height),e.innerText.replace(/\\s+/g,' ').slice(0,40)]}),
 dialogs:[...document.querySelectorAll('[role=dialog],dialog')].filter(vis).map(e=>e.innerText.replace(/\\s+/g,' ').slice(0,120)),
 codeBtns:[...document.querySelectorAll('button')].filter(vis).filter(e=>/copy/i.test(e.getAttribute('aria-label')||e.innerText)).map(e=>e.getAttribute('aria-label')||e.innerText.trim().slice(0,30)),
 think:[...document.querySelectorAll('button')].filter(vis).filter(e=>/thinking|thought/i.test(e.innerText)).map(e=>[e.innerText.trim().slice(0,40),e.getAttribute('aria-expanded')])}}"""
def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix37b","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block",
                              permissions=["clipboard-read","clipboard-write"])
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:160]))
        f26.login(p,furl,user="fix37b");p.wait_for_timeout(1500);dump(p,"empty")
        inp=p.locator("#messageInput")
        # caret-move stale trigger menu: ArrowLeft then Enter
        inp.click();p.keyboard.type("hello :smile");p.wait_for_timeout(700);dump(p,"trig-open")
        p.keyboard.press("ArrowLeft");p.wait_for_timeout(300);dump(p,"trig-arrowleft")
        p.keyboard.press("Enter");p.wait_for_timeout(600);dump(p,"trig-enter-after-left")
        clear(p)
        # caret-move stale slash: click to start then Enter (should send? or run?)
        inp.click();p.keyboard.type("keep this /chat");p.wait_for_timeout(700);dump(p,"slash-open")
        p.keyboard.press("Home");p.wait_for_timeout(300);dump(p,"slash-home-is-menu-nav")
        p.keyboard.press("Control+Home");p.wait_for_timeout(300);dump(p,"slash-ctrl-home")
        p.keyboard.press("Enter");p.wait_for_timeout(800);dump(p,"slash-enter-after-ctrlhome")
        clear(p)
        # Ctrl+A with trigger open then Enter
        inp.click();p.keyboard.type("hi :heart");p.wait_for_timeout(700)
        p.keyboard.press("Control+a");p.wait_for_timeout(300);dump(p,"trig-ctrl-a")
        p.keyboard.press("Enter");p.wait_for_timeout(600);dump(p,"trig-enter-after-ctrla")
        clear(p)
        # trigger Home/End/PageDown parity
        inp.click();p.keyboard.type("x :s");p.wait_for_timeout(700);dump(p,"trig2-open")
        for k in ["End","PageDown","PageUp"]:
            p.keyboard.press(k);p.wait_for_timeout(300);dump(p,f"trig2-{k}")
        p.keyboard.press("Escape");clear(p)
        # sources picker detail
        p.locator("#sourcesBtn").click();p.wait_for_timeout(900);dump(p,"sources-open");print("extra",json.dumps(p.evaluate(EXTRA)))
        p.keyboard.press("Tab");p.wait_for_timeout(300);dump(p,"sources-tab")
        p.keyboard.press("Escape");p.wait_for_timeout(400);dump(p,"sources-esc");print("extra",json.dumps(p.evaluate(EXTRA)))
        # paste large chip geometry
        inp.click();p.keyboard.type("before ")
        p.evaluate("""()=>{const ta=document.querySelector('#messageInput');
          const dt=new DataTransfer();dt.setData('text/plain','y'.repeat(9000));
          ta.dispatchEvent(new ClipboardEvent('paste',{clipboardData:dt,bubbles:true,cancelable:true}));}""")
        p.wait_for_timeout(2500);dump(p,"paste-large-settled");print("extra",json.dumps(p.evaluate(EXTRA)))
        # preview chip dialog focus/esc
        pv=p.locator("#fileChips button[aria-label^='Preview']:visible")
        if pv.count():
            pv.first.focus();p.keyboard.press("Enter");p.wait_for_timeout(900);dump(p,"chip-preview");print("extra",json.dumps(p.evaluate(EXTRA)))
            p.keyboard.press("Escape");p.wait_for_timeout(500);dump(p,"chip-preview-esc")
        rm=p.locator("#fileChips button[aria-label^='Remove']:visible")
        if rm.count(): rm.first.click();p.wait_for_timeout(500)
        clear(p)
        # send + wait fully, code/thinking/msg-more keyboard
        inp.click();p.keyboard.type("What is the capital of France?");p.keyboard.press("Enter")
        wait_done(p);p.wait_for_timeout(4000);dump(p,"reply1");print("extra",json.dumps(p.evaluate(EXTRA)))
        more=p.locator("button[aria-label='More message actions']:visible")
        if more.count():
            more.last.focus();p.keyboard.press("Enter");p.wait_for_timeout(700);dump(p,"msgmore-open")
            for k in ["ArrowDown","ArrowDown","ArrowUp","End","Home","Tab"]:
                p.keyboard.press(k);p.wait_for_timeout(300);dump(p,f"msgmore-{k}")
            p.keyboard.press("Escape");p.wait_for_timeout(400);dump(p,"msgmore-esc")
        # edit save via Enter (hint says Enter saves) + focus after
        ed=p.locator("button[aria-label='Edit message']:visible")
        if ed.count():
            ed.first.focus();p.keyboard.press("Enter");p.wait_for_timeout(700);dump(p,"edit-open")
            p.keyboard.press("Control+a");p.keyboard.type("What is the capital of Japan?")
            p.keyboard.press("Enter");p.wait_for_timeout(1500);dump(p,"edit-enter-save")
            wait_done(p);p.wait_for_timeout(3000);dump(p,"edit-reply")
        # long word overflow
        inp.click();p.keyboard.type("see "+"a"*300+" end");p.keyboard.press("Enter")
        wait_done(p);p.wait_for_timeout(3000);dump(p,"longword")
        print("bubble",p.evaluate("""()=>[...document.querySelectorAll('.msg')].map(m=>[m.scrollWidth,m.clientWidth,m.getBoundingClientRect().width|0]).slice(-3)"""))
        # many messages then scroll up: scroll-to-bottom affordance
        for i in range(6):
            inp.click();p.keyboard.type(f"question number {i} please");p.keyboard.press("Enter")
            wait_done(p);p.wait_for_timeout(2500)
        dump(p,"many")
        print("scrollers",p.evaluate("""()=>[...document.querySelectorAll('*')].filter(e=>e.scrollHeight>e.clientHeight+200&&e.clientHeight>200).slice(0,5).map(e=>[e.id||e.className.toString().slice(0,40),e.scrollTop,e.scrollHeight,e.clientHeight])"""))
        p.evaluate("""()=>{[...document.querySelectorAll('*')].filter(e=>e.scrollHeight>e.clientHeight+200&&e.clientHeight>200).forEach(e=>{e.scrollTop=0;e.dispatchEvent(new Event('scroll',{bubbles:true}))})}""")
        p.wait_for_timeout(800);dump(p,"scrolled-top")
        print("errs",errs);p.screenshot(path=str(SHOTS/"before2-desktop.png"));c.close()
        c=browser.new_context(viewport={"width":390,"height":844},service_workers="block",has_touch=True,is_mobile=True)
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:140]))
        f26.login(p,furl,user="fix37b");p.wait_for_timeout(1500);dump(p,"phone-empty")
        inp=p.locator("#messageInput");inp.click();p.keyboard.type("see "+"b"*200)
        p.wait_for_timeout(400);dump(p,"phone-longdraft")
        print("phone errs",errs);c.close();browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS;harness.run=run;harness.main()
