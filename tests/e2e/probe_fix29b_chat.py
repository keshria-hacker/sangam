"""FIX29-A probe2. Internal shots /tmp/s29a."""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import dump, shot, wait_done
from probe_fix28_chat import g
from probe_fix29_chat import act, SHOTS
from playwright.sync_api import sync_playwright

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix29b","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        def ctx(w,h,**kw):
            c=browser.new_context(viewport={"width":w,"height":h},service_workers="block",**kw)
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p=c.new_page(); errs=[]; p.on("pageerror",lambda e:errs.append(str(e)[:140]))
            f26.login(p,furl,user="fix29b"); return c,p,errs
        c,p,errs=ctx(1440,900)
        # Sources panel: click open, focus where, Tab path, Done focus, reopen ArrowDown
        p.locator("#sourcesBtn").click(); p.wait_for_timeout(1200); g(p,"sources-open"); act(p,"sources-open-act"); shot(p,"sources")
        print("sources panel html", p.evaluate("()=>document.querySelector('#notebookSourcePicker')?.innerHTML.slice(0,1500)"))
        for i in range(5):
            p.keyboard.press("Tab"); p.wait_for_timeout(200); act(p,f"sources-tab{i+1}")
        done=p.locator("#nbPickerDone")
        print("done count",done.count())
        if done.count():
            done.first.focus(); p.keyboard.press("Enter"); p.wait_for_timeout(500); act(p,"sources-done-enter")
        # Format button arrows + bar arrows/Home/End
        fb=p.locator("[data-format-toggle]")
        print("format toggle",fb.count(), p.evaluate("()=>document.querySelector('[data-format-toggle]')?.outerHTML.slice(0,300)"))
        if fb.count():
            fb.first.focus(); p.keyboard.press("ArrowDown"); p.wait_for_timeout(600); g(p,"format-arrowdown"); act(p,"format-arrow-act")
            p.keyboard.press("Escape"); p.wait_for_timeout(400); act(p,"format-esc2")
            fb.first.click(); p.wait_for_timeout(600)
            btns=p.locator("#composerFormatBar button")
            print("format bar btns",btns.count(), p.evaluate("()=>[...document.querySelectorAll('#composerFormatBar button')].map(b=>b.getAttribute('aria-label')||b.innerText)"))
            if btns.count():
                btns.first.focus()
                for k in ["ArrowRight","ArrowRight","ArrowLeft","End","Home","ArrowDown"]:
                    p.keyboard.press(k); p.wait_for_timeout(200); act(p,f"formatbar-{k}")
            p.keyboard.press("Escape"); p.wait_for_timeout(400); act(p,"formatbar-esc")
        # Attach via file input: chip, remove focus
        print("file inputs", p.evaluate("()=>[...document.querySelectorAll('input[type=file]')].map(i=>i.id+' accept='+i.accept)"))
        Path("/tmp/s29a-note.txt").write_text("hello attachment\n")
        try:
            p.locator("input[type=file]").first.set_input_files("/tmp/s29a-note.txt")
            p.wait_for_timeout(1000); g(p,"attach-chip"); shot(p,"chip")
            print("chips", p.evaluate("""()=>[...document.querySelectorAll('#composer [class*=chip]')].map(e=>{
              const r=e.getBoundingClientRect();return {cls:e.className.toString().slice(0,50),text:e.innerText.slice(0,60),
              x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height)};})"""))
            rm=p.locator("#composer button[aria-label*='emove'], #composer .file-chip button")
            print("chip remove",rm.count())
            if rm.count():
                rm.first.focus(); act(p,"chip-remove-focus")
                p.keyboard.press("Enter"); p.wait_for_timeout(600); act(p,"chip-removed-act"); g(p,"chip-removed")
        except Exception as e: print("attach file err",str(e)[:300])
        # Send, then thinking summary keyboard, followups, copy feedback, regenerate focus
        p.locator("#messageInput").click(); p.keyboard.type("what is 2+2?")
        p.keyboard.press("Enter"); p.wait_for_timeout(800)
        print("during gen send", p.evaluate("""()=>{const b=document.querySelector('#sendBtn');
          return {label:b.getAttribute('aria-label'),title:b.title,cls:b.className,disabled:b.disabled};}"""))
        act(p,"during-gen-act")
        # queue second message while generating
        p.keyboard.type("queued follow question"); p.keyboard.press("Enter"); p.wait_for_timeout(800)
        g(p,"queued"); print("queue html", p.evaluate("()=>document.querySelector('.chat-queue')?.outerHTML.slice(0,800)"))
        wait_done(p); p.wait_for_timeout(1000); g(p,"after-queue"); shot(p,"after")
        summ=p.locator(".msg summary")
        print("summary count",summ.count())
        if summ.count():
            summ.first.focus(); act(p,"summary-focus")
            print("summary aria", p.evaluate("()=>{const s=document.querySelector('.msg summary');return {expanded:s.getAttribute('aria-expanded'),role:s.getAttribute('role'),tabIndex:s.tabIndex,open:s.parentElement.open};}"))
            p.keyboard.press("Enter"); p.wait_for_timeout(500); act(p,"summary-enter")
            print("after enter open", p.evaluate("()=>document.querySelector('.msg details')?.open"))
            p.keyboard.press("Space"); p.wait_for_timeout(500)
            print("after space open", p.evaluate("()=>document.querySelector('.msg details')?.open"))
        chips=p.locator(".chat-followup-chip")
        print("followups",chips.count(), p.evaluate("()=>[...document.querySelectorAll('.chat-followup-chip')].map(b=>b.innerText.slice(0,50))"))
        if chips.count():
            chips.first.focus()
            for k in ["ArrowRight","ArrowDown","End","Home"]:
                p.keyboard.press(k); p.wait_for_timeout(200); act(p,f"follow-{k}")
        # Copy button feedback + focus kept
        copy=p.locator(".msg.assistant .copy-msg-btn")
        if copy.count():
            copy.first.focus(); p.keyboard.press("Enter"); p.wait_for_timeout(600); act(p,"copy-enter")
            print("copy text after", p.evaluate("()=>document.querySelector('.msg.assistant .copy-msg-btn')?.innerText"))
            print("toast", p.evaluate("()=>[...document.querySelectorAll('.toast')].map(t=>t.innerText.slice(0,80))"))
        # Edit Alt+Enter newline? and edit save focus
        edit=p.locator(".msg.user .msg-edit-btn")
        if edit.count():
            edit.last.click(); p.wait_for_timeout(600)
            ta=p.locator(".msg-edit-textarea")
            print("edit ta count",ta.count())
            if ta.count():
                ta.first.focus(); p.keyboard.press("End"); p.keyboard.press("Alt+Enter"); p.wait_for_timeout(600)
                print("edit after alt-enter ta",ta.count(), repr(p.evaluate("()=>document.querySelector('.msg-edit-textarea')?.value")))
                g(p,"edit-alt-enter")
                if ta.count():
                    p.keyboard.press("Escape"); p.wait_for_timeout(500); act(p,"edit-esc-act")
        # Draft reload restore
        p.locator("#messageInput").fill("draft survive reload 456"); p.wait_for_timeout(1000)
        p.reload(); p.wait_for_timeout(2500)
        print("draft after reload",repr(p.evaluate("()=>document.querySelector('#messageInput')?.value")))
        act(p,"after-reload-act")
        print("pageerrors",errs); c.close()
        # 720 wide (200% zoom-ish) + dark
        c,p,errs=ctx(720,900)
        g(p,"w720"); shot(p,"w720")
        print("720 errors",errs); c.close(); browser.close()

if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
