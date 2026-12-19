"""FIX29-A after-probe. Internal shots /tmp/s29a."""
from __future__ import annotations
import json, sys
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
    base.api(burl,"/api/auth/register",{"username":"fix29e","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        def ctx(w,h,**kw):
            c=browser.new_context(viewport={"width":w,"height":h},service_workers="block",**kw)
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p=c.new_page(); errs=[]; p.on("pageerror",lambda e:errs.append(str(e)[:140]))
            f26.login(p,furl,user="fix29e"); return c,p,errs
        c,p,errs=ctx(1440,900)
        g(p,"empty-after")
        # Sources arrows + Done focus
        p.locator("#sourcesBtn").focus(); p.keyboard.press("ArrowDown"); p.wait_for_timeout(1200); act(p,"sources-arrowdown-after"); g(p,"sources-after")
        p.keyboard.press("Escape"); p.wait_for_timeout(400); act(p,"sources-esc-after")
        p.locator("#sourcesBtn").focus(); p.keyboard.press("ArrowUp"); p.wait_for_timeout(900); act(p,"sources-arrowup-after")
        p.keyboard.press("Enter"); p.wait_for_timeout(500); act(p,"sources-done-after")
        # Format arrows
        fb=p.locator("[data-format-toggle]"); fb.first.focus()
        p.keyboard.press("ArrowDown"); p.wait_for_timeout(600); act(p,"format-arrowdown-after")
        p.keyboard.press("Escape"); p.wait_for_timeout(400); act(p,"format-esc-after")
        fb.first.focus(); p.keyboard.press("ArrowUp"); p.wait_for_timeout(600); act(p,"format-arrowup-after")
        p.keyboard.press("Escape"); p.wait_for_timeout(400)
        # Mode/Tools/Tune ArrowRight in, ArrowLeft back
        p.locator("#composerMoreBtn").click(); p.wait_for_timeout(600)
        for bid in ["#modeBtn","#toolsBtn","#tuneBtn"]:
            p.locator(bid).focus(); p.keyboard.press("ArrowRight"); p.wait_for_timeout(800)
            act(p,f"{bid}-arrowright-after"); g(p,f"{bid}-after")
            # ArrowLeft from a button inside (mode option / back row)
            p.keyboard.press("ArrowLeft"); p.wait_for_timeout(500); act(p,f"{bid}-arrowleft-after")
            if p.locator("#composerMore").is_hidden():
                p.locator("#composerMoreBtn").click(); p.wait_for_timeout(600)
        p.keyboard.press("Escape"); p.wait_for_timeout(300)
        # send, actions arrows, followups arrows, summary size, edit alt-enter + save focus
        p.locator("#messageInput").click(); p.keyboard.type("hello ctrl enter test story")
        p.keyboard.press("Enter"); wait_done(p); p.wait_for_timeout(1200); g(p,"sent-after"); shot(p,"sent-after")
        print("summary box after", p.evaluate("""()=>[...document.querySelectorAll('.msg summary')].map(s=>{
          const r=s.getBoundingClientRect();return {text:s.innerText,w:Math.round(r.width),h:Math.round(r.height)};})"""))
        btns=p.locator(".msg.user .msg-actions > button")
        btns.first.focus()
        for k in ["ArrowRight","ArrowRight","ArrowRight","ArrowLeft","End","Home"]:
            p.keyboard.press(k); p.wait_for_timeout(200); act(p,f"action-{k}-after")
        chips=p.locator(".chat-followup-chip")
        print("followups",chips.count())
        if chips.count():
            chips.first.focus()
            for k in ["ArrowRight","ArrowRight","End","Home","ArrowLeft"]:
                p.keyboard.press(k); p.wait_for_timeout(250); act(p,f"follow-{k}-after")
        edit=p.locator(".msg.user .msg-edit-btn")
        edit.first.click(); p.wait_for_timeout(600)
        ta=p.locator(".msg-edit-textarea")
        ta.first.focus(); p.keyboard.press("End"); p.keyboard.press("Alt+Enter"); p.wait_for_timeout(400)
        print("edit alt-enter val",repr(p.evaluate("()=>document.querySelector('.msg-edit-textarea')?.value")))
        p.keyboard.type("more words"); p.keyboard.press("Enter"); p.wait_for_timeout(1000)
        act(p,"edit-save-act"); wait_done(p); p.wait_for_timeout(800); act(p,"edit-save-done-act"); g(p,"edit-saved-after")
        print("pageerrors",errs); c.close()
        c,p,errs=ctx(390,844,has_touch=True,is_mobile=True)
        dump(p,"phone390-after")
        print("phone errors",errs); c.close(); browser.close()

if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
