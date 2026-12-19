"""FIX28-A after-probe. Internal shots /tmp/s28a."""
from __future__ import annotations
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import dump, shot, wait_done
from probe_fix28_chat import g, SHOTS
from probe_fix28b_chat import act
from playwright.sync_api import sync_playwright

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix28c","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        def ctx(w,h,**kw):
            c=browser.new_context(viewport={"width":w,"height":h},service_workers="block",**kw)
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p=c.new_page(); errs=[]; p.on("pageerror",lambda e:errs.append(str(e)[:140]))
            f26.login(p,furl,user="fix28c"); return c,p,errs
        c,p,errs=ctx(1440,900)
        # format Esc from inside bar
        p.locator("[data-format-toggle]").click(); p.wait_for_timeout(500)
        p.locator("#messageInput").fill("keep me"); p.locator("#messageInput").focus()
        p.keyboard.press("Shift+Tab"); p.wait_for_timeout(300); act(p,"format-in-bar")
        p.keyboard.press("Escape"); p.wait_for_timeout(500); g(p,"format-bar-esc"); act(p,"format-bar-esc-active")
        p.locator("#messageInput").fill("")
        # More trigger arrows open+walk, Home/End, wrap
        p.locator("#composerMoreBtn").focus(); p.keyboard.press("ArrowDown"); p.wait_for_timeout(600); act(p,"more-arrow-open")
        for k in ["ArrowDown","ArrowDown","ArrowUp","End","ArrowDown","Home"]:
            p.keyboard.press(k); p.wait_for_timeout(300); act(p,f"more-{k}")
        p.keyboard.press("Escape"); p.wait_for_timeout(400); act(p,"more-esc")
        p.locator("#composerMoreBtn").focus(); p.keyboard.press("ArrowUp"); p.wait_for_timeout(600); act(p,"more-arrowup-open")
        p.keyboard.press("Escape"); p.wait_for_timeout(400)
        # Tune fade bottom
        p.locator("#composerMoreBtn").click(); p.wait_for_timeout(500)
        p.locator("#tuneBtn").click(); p.wait_for_timeout(700); g(p,"tune-open")
        p.evaluate("()=>{const m=document.querySelector('#tunePopover');m.scrollTop=m.scrollHeight;}")
        p.wait_for_timeout(500); g(p,"tune-bottom")
        p.keyboard.press("Escape"); p.wait_for_timeout(400); p.keyboard.press("Escape"); p.wait_for_timeout(400)
        # model button arrow opens; list fade top/bottom/none
        p.locator("#modelSelectorBtn").focus(); p.keyboard.press("ArrowDown"); p.wait_for_timeout(900); act(p,"model-arrow-open"); g(p,"model-open")
        p.evaluate("()=>{const m=document.querySelector('.model-list');m.scrollTop=m.scrollHeight;}")
        p.wait_for_timeout(500); g(p,"model-bottom")
        si=p.locator(".model-dropdown-search input"); si.first.click(); p.keyboard.type("zzzzqqnomodel"); p.wait_for_timeout(700); g(p,"model-none")
        p.keyboard.press("Escape"); p.wait_for_timeout(400); act(p,"model-esc")
        # Alt+Enter newline, Enter still sends
        p.locator("#messageInput").click(); p.keyboard.type("first line")
        p.keyboard.press("Alt+Enter"); p.wait_for_timeout(400); g(p,"alt-enter-after")
        p.keyboard.type("second line"); p.wait_for_timeout(300)
        print("alt-val",repr(p.evaluate("()=>document.querySelector('#messageInput').value")))
        p.keyboard.press("Enter"); wait_done(p); g(p,"alt-sent")
        # slash wrap visibility
        p.locator("#messageInput").click(); p.keyboard.type("/"); p.wait_for_timeout(800)
        p.keyboard.press("ArrowUp"); p.wait_for_timeout(400)
        print("slash-wrap-up",p.evaluate("""()=>{const m=document.querySelector('#slashMenu,.slash-menu');
          const a=m.querySelector('.slash-item.active');const mr=m.getBoundingClientRect(),ar=a.getBoundingClientRect();
          return {menu:[Math.round(mr.top),Math.round(mr.bottom)],active:a.innerText.slice(0,30),
           a:[Math.round(ar.top),Math.round(ar.bottom)],scrollTop:m.scrollTop};}"""))
        p.keyboard.press("ArrowDown"); p.wait_for_timeout(400)
        print("slash-wrap-down",p.evaluate("""()=>{const m=document.querySelector('#slashMenu,.slash-menu');
          const a=m.querySelector('.slash-item.active');const mr=m.getBoundingClientRect(),ar=a.getBoundingClientRect();
          return {menu:[Math.round(mr.top),Math.round(mr.bottom)],active:a.innerText.slice(0,30),
           a:[Math.round(ar.top),Math.round(ar.bottom)],scrollTop:m.scrollTop};}"""))
        p.keyboard.press("Escape"); p.wait_for_timeout(300); p.locator("#messageInput").fill("")
        print("pageerrors",errs); c.close()
        # short More fade
        c,p,errs=ctx(1280,480)
        p.locator("#composerMoreBtn").click(); p.wait_for_timeout(700); g(p,"short-more-after"); shot(p,"short-more-after")
        p.evaluate("()=>{const m=document.querySelector('#composerMore');m.scrollTop=m.scrollHeight;}")
        p.wait_for_timeout(500); g(p,"short-more-bottom-after")
        print("short errors",errs); c.close()
        # phone guard
        c,p,errs=ctx(390,844,has_touch=True,is_mobile=True)
        dump(p,"phone390-after")
        p.locator("#modelSelectorBtn").click(); p.wait_for_timeout(800); g(p,"phone-model-after")
        p.evaluate("()=>{const m=document.querySelector('.model-list');m.scrollTop=m.scrollHeight;}")
        p.wait_for_timeout(500); g(p,"phone-model-bottom-after")
        print("phone errors",errs); c.close(); browser.close()

if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
