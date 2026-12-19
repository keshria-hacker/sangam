"""FIX34-A probe 2: streaming/queue/stop, edit/more/copy, scroll, draft, temporary, preview."""
from __future__ import annotations
import json, os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import wait_done
from probe_fix34_chat import STATE, dump, SHOTS
from playwright.sync_api import sync_playwright

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix34b","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block")
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:160]))
        delay={"on":True}
        def slow(route):
            if delay["on"]: time.sleep(7)
            route.continue_()
        p.route("**/api/chat/stream",slow)
        f26.login(p,furl,user="fix34b");p.wait_for_timeout(1500);dump(p,"empty")
        inp=p.locator("#messageInput")
        inp.click();p.keyboard.type("Explain gravity simply please")
        p.keyboard.press("Enter");p.wait_for_timeout(1500);dump(p,"generating")
        print("gen text",p.evaluate("()=>document.querySelector('.messages')?.innerText.replace(/\\s+/g,' ').slice(0,300)"))
        p.screenshot(path=str(SHOTS/"generating.png"))
        # queue two follow-ups
        inp.click();p.keyboard.type("first queued words");p.keyboard.press("Enter");p.wait_for_timeout(500);dump(p,"queued1")
        p.keyboard.type("second queued words");p.keyboard.press("Enter");p.wait_for_timeout(500);dump(p,"queued2")
        print("queue html",p.evaluate("()=>document.querySelector('.queued-followups')?.outerHTML.slice(0,600)"))
        p.screenshot(path=str(SHOTS/"queued.png"))
        qb=p.locator(".queued-followups button:visible")
        print("queue btns",qb.count(),[qb.nth(i).get_attribute("aria-label") for i in range(qb.count())],
              [qb.nth(i).bounding_box() for i in range(qb.count())])
        if qb.count()>1:
            qb.nth(1).focus();p.keyboard.press("Enter");p.wait_for_timeout(500);dump(p,"queue2-cancel-kbd")
        delay["on"]=False
        wait_done(p);p.wait_for_timeout(2500);dump(p,"after-queue-drain")
        # stop path: delay again, send, click stop by keyboard focus
        delay["on"]=True
        inp.click();p.keyboard.type("Tell me a long story about rivers")
        p.keyboard.press("Enter");p.wait_for_timeout(1500);dump(p,"generating2")
        stop=p.locator("#stopBtn:visible")
        print("stop count",stop.count(), stop.first.bounding_box() if stop.count() else None)
        if stop.count():
            stop.first.focus();p.keyboard.press("Enter");p.wait_for_timeout(1200);dump(p,"stopped-kbd")
        delay["on"]=False
        p.wait_for_timeout(8000);dump(p,"after-stop-settle")
        # edit user message
        edits=p.locator("button[aria-label='Edit message']:visible")
        print("edits",edits.count())
        if edits.count():
            edits.last.click();p.wait_for_timeout(700);dump(p,"edit-open")
            print("edit html",p.evaluate("()=>document.querySelector('.msg-edit,.message-edit,[class*=edit] textarea')?.outerHTML?.slice(0,300)"))
            p.screenshot(path=str(SHOTS/"edit.png"))
            p.keyboard.press("Escape");p.wait_for_timeout(600);dump(p,"edit-esc")
        # message More menu
        more=p.locator("button[aria-label='More message actions']:visible")
        if more.count():
            more.last.click();p.wait_for_timeout(700);dump(p,"msg-more-open")
            items=p.locator("[role='menu'] button:visible,.msg-more-menu button:visible,.message-more button:visible")
            print("more items",items.count(),[items.nth(i).inner_text().replace(chr(10),' ')[:40] for i in range(min(items.count(),25))])
            p.screenshot(path=str(SHOTS/"msg-more.png"))
            p.keyboard.press("Escape");p.wait_for_timeout(500);dump(p,"msg-more-esc")
        # copy
        copies=p.locator("button[aria-label='Copy message']:visible")
        if copies.count():
            copies.last.focus();p.keyboard.press("Enter");p.wait_for_timeout(700);dump(p,"copy-kbd")
        # many instant turns -> scroll up -> scroll-to-latest
        for i in range(6):
            inp.click();p.keyboard.type(f"What is {i}+{i}?");p.keyboard.press("Enter");p.wait_for_timeout(900)
        dump(p,"many")
        p.evaluate("()=>{const s=document.querySelector('.chat-scroll');if(s)s.scrollTop=0}")
        p.wait_for_timeout(800);dump(p,"scrolled-top")
        sb=p.locator(".scroll-bottom-btn:visible")
        print("scrollbtn",sb.count(),sb.first.bounding_box() if sb.count() else None,sb.first.get_attribute("aria-label") if sb.count() else None)
        if sb.count():
            sb.first.focus();p.keyboard.press("Enter");p.wait_for_timeout(900);dump(p,"scrollbtn-kbd")
            print("scrollTop",p.evaluate("()=>{const s=document.querySelector('.chat-scroll');return s&&[s.scrollTop,s.scrollHeight,s.clientHeight]}"))
        # draft in this chat, reload, reopen from sidebar
        inp.click();p.keyboard.type("draft inside this chat");p.wait_for_timeout(900)
        p.reload();p.wait_for_timeout(2800);dump(p,"reload")
        rows=p.locator(".chat-item:visible");print("rows",rows.count())
        if rows.count():
            rows.first.click();p.wait_for_timeout(1800);dump(p,"reopened-after-reload")
        # temporary toggle (More may be closed)
        p.locator("#composerMoreBtn").click();p.wait_for_timeout(500)
        tmp=p.locator("[data-chat-field='chatTemporaryBtn']:visible")
        print("tmp",tmp.count(),tmp.first.get_attribute("aria-pressed") if tmp.count() else None)
        if tmp.count():
            tmp.first.click();p.wait_for_timeout(1000);dump(p,"temporary-on")
            p.screenshot(path=str(SHOTS/"temporary.png"))
            print("body text head",p.evaluate("()=>document.body.innerText.replace(/\\s+/g,' ').slice(0,400)"))
        # attachment preview dialog focus/esc
        f1=SHOTS/"preview-me.txt";f1.write_text("preview body line\n"*30)
        p.locator("#fileInput").set_input_files([str(f1)]);p.wait_for_timeout(3000);dump(p,"attached")
        prev=p.locator(".file-chip-preview:visible")
        print("preview btn",prev.count())
        if prev.count():
            prev.first.focus();p.keyboard.press("Enter");p.wait_for_timeout(900);dump(p,"preview-open")
            print("dialog",p.evaluate("()=>{const d=document.querySelector('dialog[open]');return d&&[d.id,d.getBoundingClientRect().width,d.getBoundingClientRect().height,document.activeElement?.className||document.activeElement?.id]}"))
            p.screenshot(path=str(SHOTS/"preview.png"))
            p.keyboard.press("Escape");p.wait_for_timeout(700);dump(p,"preview-esc")
        # duplicate + unsupported
        p.locator("#fileInput").set_input_files([str(f1)]);p.wait_for_timeout(1500);dump(p,"attach-duplicate")
        bad=SHOTS/"evil.exe";bad.write_bytes(b"MZ1234")
        p.locator("#fileInput").set_input_files([str(bad)]);p.wait_for_timeout(1500);dump(p,"attach-unsupported")
        print("errs",errs);c.close();browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS;harness.run=run;harness.main()
