"""FIX29-A probe4. Internal shots /tmp/s29a."""
from __future__ import annotations
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import shot, wait_done
from probe_fix28_chat import g
from probe_fix29_chat import act, SHOTS
from playwright.sync_api import sync_playwright

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix29d","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        def ctx(w,h,**kw):
            c=browser.new_context(viewport={"width":w,"height":h},service_workers="block",**kw)
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p=c.new_page(); errs=[]; p.on("pageerror",lambda e:errs.append(str(e)[:140]))
            f26.login(p,furl,user="fix29d"); return c,p,errs
        c,p,errs=ctx(1440,900)
        # instant command clearing
        p.locator("#messageInput").click(); p.keyboard.type("what is 2+2?")
        p.keyboard.press("Enter")
        for wait in [300,1000,2500]:
            p.wait_for_timeout(wait)
            print("instant val",repr(p.evaluate("()=>document.querySelector('#messageInput').value")),
                  "msgs",p.evaluate("()=>document.querySelectorAll('.msg').length"))
        g(p,"instant-done")
        # slow generation: queue + stop button
        p.locator("#messageInput").fill("hello ctrl enter test story please")
        p.locator("#messageInput").focus(); p.keyboard.press("Enter"); p.wait_for_timeout(1200)
        print("gen val",repr(p.evaluate("()=>document.querySelector('#messageInput').value")))
        print("gen btns", p.evaluate("""()=>['sendBtn','stopBtn'].map(id=>{const b=document.querySelector('#'+id);
          const r=b.getBoundingClientRect();return {id,label:b.getAttribute('aria-label'),hidden:b.classList.contains('hidden'),
          x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height)};})"""))
        p.keyboard.type("queued second question"); p.keyboard.press("Enter"); p.wait_for_timeout(900)
        print("queued val",repr(p.evaluate("()=>document.querySelector('#messageInput').value")))
        print("queue html", p.evaluate("()=>document.querySelector('.chat-queue')?.outerHTML.slice(0,900)"))
        g(p,"queued2"); shot(p,"queued")
        qb=p.locator(".chat-queue button")
        print("queue btns",qb.count(), p.evaluate("()=>[...document.querySelectorAll('.chat-queue button')].map(b=>b.getAttribute('aria-label')||b.innerText)"))
        if qb.count():
            qb.first.focus(); act(p,"queue-btn-focus")
            for k in ["ArrowRight","ArrowDown","End"]:
                p.keyboard.press(k); p.wait_for_timeout(200); act(p,f"queue-{k}")
        wait_done(p); p.wait_for_timeout(2000); g(p,"queue-done")
        # thinking summary size + actions size
        print("summary box", p.evaluate("""()=>[...document.querySelectorAll('.msg summary')].map(s=>{
          const r=s.getBoundingClientRect();return {text:s.innerText,w:Math.round(r.width),h:Math.round(r.height)};})"""))
        # draft: type in this chat, new chat, back via history
        p.locator("#messageInput").click(); p.keyboard.type("draft in this chat 789"); p.wait_for_timeout(1200)
        p.locator("#newChatBtn").click(); p.wait_for_timeout(1000)
        print("val newchat",repr(p.evaluate("()=>document.querySelector('#messageInput').value")))
        hist=p.locator("#chatHistory button, #chatHistory [role=button], .chat-history-item")
        print("history items",hist.count(), p.evaluate("()=>document.querySelector('#chatHistory')?.innerText.slice(0,300)"))
        if hist.count():
            hist.first.click(); p.wait_for_timeout(1500)
            print("val back in chat",repr(p.evaluate("()=>document.querySelector('#messageInput').value")))
            g(p,"draft-back")
        # reload then history
        p.reload(); p.wait_for_timeout(3000)
        print("val after reload",repr(p.evaluate("()=>document.querySelector('#messageInput')?.value")),
              "msgs",p.evaluate("()=>document.querySelectorAll('.msg').length"))
        hist=p.locator("#chatHistory button, #chatHistory [role=button], .chat-history-item")
        print("history after reload",hist.count())
        if hist.count():
            hist.first.click(); p.wait_for_timeout(1500)
            print("val reload+history",repr(p.evaluate("()=>document.querySelector('#messageInput').value")))
        print("pageerrors",errs); c.close(); browser.close()

if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
