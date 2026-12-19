"""FIX31-A after-probe: short-window menus, 431-640 widths, phone guard."""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import shot, wait_done
from probe_fix31b_chat import STATE, st
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F31_SHOTS", "/tmp/s31a")); SHOTS.mkdir(parents=True, exist_ok=True)

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix31c","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        def ctx(w,h,**kw):
            c=browser.new_context(viewport={"width":w,"height":h},service_workers="block",**kw)
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p=c.new_page(); errs=[]; p.on("pageerror",lambda e:errs.append(str(e)[:140]))
            f26.login(p,furl,user="fix31c"); return c,p,errs
        c,p,errs=ctx(1440,900)
        p.wait_for_timeout(1000)
        p.locator("#messageInput").click(); p.keyboard.type("hello there")
        p.keyboard.press("Enter"); wait_done(p); p.wait_for_timeout(1500)
        st(p,"after base1440x900")
        print("thinking detail", p.evaluate("""()=>{const s=document.querySelector('.msg-thinking');
         if(!s)return null;const d=s.querySelector('details'),b=s.querySelector('.msg-thinking-body');
         const r=e=>{const x=e.getBoundingClientRect();return {y:Math.round(x.y),h:Math.round(x.height)}};
         return {open:d.open,section:r(s),body:r(b),
          steps:[...s.querySelectorAll('.msg-thinking-steps li')].map(li=>({h:Math.round(li.getBoundingClientRect().height),text:li.innerText.trim().slice(0,40)})),
          reasoningHidden:s.querySelector('.msg-reasoning-content')?.hidden}}"""))
        for w,h in [(1440,600),(1440,500),(1440,450),(1440,400),(800,500),(720,450),
                    (640,800),(560,800),(480,800),(431,800)]:
            p.set_viewport_size({"width":w,"height":h}); p.wait_for_timeout(420)
            for btn,label in [("#modelSelectorBtn","model"),("#composerMoreBtn","more")]:
                p.locator(btn).click(); p.wait_for_timeout(550)
                st(p,f"after {w}x{h} {label}-open")
                if h<=500: shot(p,f"after-{label}-{w}x{h}")
                p.keyboard.press("Escape"); p.wait_for_timeout(320)
        # resize while open, both menus
        p.set_viewport_size({"width":1440,"height":900}); p.wait_for_timeout(450)
        p.locator("#modelSelectorBtn").click(); p.wait_for_timeout(500)
        p.set_viewport_size({"width":1440,"height":480}); p.wait_for_timeout(600)
        st(p,"after model-open-resize480")
        p.set_viewport_size({"width":1440,"height":900}); p.wait_for_timeout(600)
        st(p,"after model-open-resize900")
        p.keyboard.press("Escape"); p.wait_for_timeout(300)
        p.locator("#composerMoreBtn").click(); p.wait_for_timeout(500)
        p.set_viewport_size({"width":1440,"height":480}); p.wait_for_timeout(600)
        st(p,"after more-open-resize480"); shot(p,"after-more-resize480")
        p.keyboard.press("Escape"); p.wait_for_timeout(300)
        # slash + trigger short windows
        for h in [500,450,400]:
            p.set_viewport_size({"width":1280,"height":h}); p.wait_for_timeout(420)
            p.locator("#messageInput").click(); p.keyboard.type("/"); p.wait_for_timeout(600)
            st(p,f"after 1280x{h} slash"); shot(p,f"after-slash-{h}")
            p.keyboard.press("Escape"); p.locator("#messageInput").fill("")
            p.locator("#messageInput").click(); p.keyboard.type("@"); p.wait_for_timeout(600)
            st(p,f"after 1280x{h} trigger")
            p.keyboard.press("Escape"); p.locator("#messageInput").fill("")
        p.set_viewport_size({"width":1440,"height":900}); p.wait_for_timeout(450)
        st(p,"after final1440")
        print("pageerrors",errs); c.close()
        c,p,errs=ctx(390,844,has_touch=True,is_mobile=True)
        p.wait_for_timeout(1000); st(p,"after phone390")
        p.locator("#modelSelectorBtn").click(); p.wait_for_timeout(600)
        st(p,"after phone390 model-open"); shot(p,"after-phone-model")
        p.keyboard.press("Escape"); p.wait_for_timeout(300)
        p.locator("#composerMoreBtn").click(); p.wait_for_timeout(600)
        st(p,"after phone390 more-open")
        p.keyboard.press("Escape"); p.wait_for_timeout(300)
        print("phone errors",errs); c.close(); browser.close()

if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
