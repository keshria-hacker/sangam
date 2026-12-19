"""FIX29-A probe3. Internal shots /tmp/s29a."""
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
    base.api(burl,"/api/auth/register",{"username":"fix29c","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        def ctx(w,h,**kw):
            c=browser.new_context(viewport={"width":w,"height":h},service_workers="block",**kw)
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p=c.new_page(); errs=[]; p.on("pageerror",lambda e:errs.append(str(e)[:140]))
            f26.login(p,furl,user="fix29c"); return c,p,errs
        c,p,errs=ctx(1440,900)
        # chip remove exact + preview esc focus
        Path("/tmp/s29a-note.txt").write_text("hello attachment\n")
        p.locator("#attachBtn").focus()
        p.locator("input[type=file]").first.set_input_files("/tmp/s29a-note.txt")
        p.wait_for_timeout(1500); act(p,"after-attach-act"); g(p,"chip2")
        print("chip btns", p.evaluate("()=>[...document.querySelectorAll('.file-chip button')].map(b=>b.className+'|'+(b.getAttribute('aria-label')||b.innerText))"))
        prev=p.locator(".file-chip-preview")
        if prev.count():
            prev.first.focus(); p.keyboard.press("Enter"); p.wait_for_timeout(800); act(p,"preview-open")
            p.keyboard.press("Escape"); p.wait_for_timeout(600); act(p,"preview-esc")
        rm=p.locator(".file-chip-remove")
        if rm.count():
            rm.first.focus(); act(p,"chip-remove-focus")
            p.keyboard.press("Enter"); p.wait_for_timeout(700); act(p,"chip-removed"); g(p,"chip-gone")
        # Mode/Tools drill-in arrow entry from their buttons inside More
        p.locator("#composerMoreBtn").click(); p.wait_for_timeout(600)
        for bid in ["#modeBtn","#toolsBtn","#tuneBtn"]:
            b=p.locator(bid)
            print(bid,b.count(), p.evaluate(f"()=>document.querySelector('{bid}')?.innerText"))
            if b.count():
                b.first.focus(); p.keyboard.press("ArrowDown"); p.wait_for_timeout(700)
                act(p,f"{bid}-arrowdown"); g(p,f"{bid}-open")
                for k in ["ArrowDown","ArrowDown","End","Home"]:
                    p.keyboard.press(k); p.wait_for_timeout(200); act(p,f"{bid}-{k}")
                p.keyboard.press("Escape"); p.wait_for_timeout(400); act(p,f"{bid}-esc")
                if p.locator("#composerMore").is_hidden():
                    p.locator("#composerMoreBtn").click(); p.wait_for_timeout(600)
        p.keyboard.press("Escape"); p.wait_for_timeout(300)
        # send + queue + stop states
        p.locator("#messageInput").click(); p.keyboard.type("what is 2+2?")
        p.keyboard.press("Enter"); p.wait_for_timeout(900)
        print("gen btns", p.evaluate("""()=>['sendBtn','stopBtn'].map(id=>{const b=document.querySelector('#'+id);
          const r=b.getBoundingClientRect();return {id,label:b.getAttribute('aria-label'),hidden:b.classList.contains('hidden'),
          x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height)};})"""))
        act(p,"gen-act")
        p.keyboard.type("queued follow question"); p.keyboard.press("Enter"); p.wait_for_timeout(900)
        g(p,"queued"); print("queue", p.evaluate("()=>document.querySelector('.chat-queue')?.outerHTML.slice(0,900)"))
        print("queue btns", p.evaluate("()=>[...document.querySelectorAll('.chat-queue button')].map(b=>b.getAttribute('aria-label')||b.innerText)"))
        wait_done(p); p.wait_for_timeout(1500); g(p,"after-queue"); shot(p,"after")
        summ=p.locator(".msg summary")
        print("summary",summ.count())
        if summ.count():
            summ.first.focus(); act(p,"summary-focus")
            print("summary aria", p.evaluate("()=>{const s=document.querySelector('.msg summary');return {expanded:s.getAttribute('aria-expanded'),open:s.parentElement.open};}"))
            p.keyboard.press("Enter"); p.wait_for_timeout(500)
            print("summary after enter open", p.evaluate("()=>document.querySelector('.msg details')?.open"))
            p.keyboard.press("Space"); p.wait_for_timeout(500)
            print("summary after space open", p.evaluate("()=>document.querySelector('.msg details')?.open"))
        chips=p.locator(".chat-followup-chip")
        print("followups",chips.count())
        if chips.count():
            chips.first.focus()
            for k in ["ArrowRight","ArrowDown","End","Home"]:
                p.keyboard.press(k); p.wait_for_timeout(200); act(p,f"follow-{k}")
        copy=p.locator(".msg.assistant .copy-msg-btn")
        if copy.count():
            copy.first.focus(); p.keyboard.press("Enter"); p.wait_for_timeout(600); act(p,"copy-enter")
            print("copy label", p.evaluate("()=>document.querySelector('.msg.assistant .copy-msg-btn')?.innerText"))
        edit=p.locator(".msg.user .msg-edit-btn")
        print("edit btns",edit.count())
        if edit.count():
            edit.last.click(); p.wait_for_timeout(600)
            ta=p.locator(".msg-edit-textarea")
            if ta.count():
                ta.first.focus(); p.keyboard.press("End"); p.keyboard.press("Alt+Enter"); p.wait_for_timeout(800)
                print("edit alt-enter ta count",ta.count(),"val",repr(p.evaluate("()=>document.querySelector('.msg-edit-textarea')?.value")))
                g(p,"edit-alt")
                if ta.count():
                    p.keyboard.press("Escape"); p.wait_for_timeout(500); act(p,"edit-esc")
            wait_done(p)
        # regenerate focus
        regen=p.locator(".msg.assistant button[aria-label*='egenerate']")
        print("regen",regen.count())
        if regen.count():
            regen.last.focus(); p.keyboard.press("Enter"); p.wait_for_timeout(1000); act(p,"regen-enter")
            wait_done(p); p.wait_for_timeout(800); act(p,"regen-done")
        p.locator("#messageInput").fill("draft survive reload 456"); p.wait_for_timeout(1000)
        p.reload(); p.wait_for_timeout(3000)
        print("draft after reload",repr(p.evaluate("()=>document.querySelector('#messageInput')?.value")))
        act(p,"reload-act"); g(p,"reloaded")
        print("pageerrors",errs); c.close()
        c,p,errs=ctx(720,900); g(p,"w720"); shot(p,"w720"); print("720 err",errs); c.close()
        browser.close()

if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
