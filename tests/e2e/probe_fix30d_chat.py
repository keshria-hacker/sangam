"""FIX30-A after-probe. Internal shots /tmp/s30a."""
from __future__ import annotations
import json, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import shot, wait_done
from probe_fix29_chat import act
from probe_fix30_chat import geo, SHOTS
from probe_fix30c_chat import CTRL
from playwright.sync_api import sync_playwright

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix30d","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        def ctx(w,h,**kw):
            c=browser.new_context(viewport={"width":w,"height":h},service_workers="block",**kw)
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p=c.new_page(); errs=[]; p.on("pageerror",lambda e:errs.append(str(e)[:140]))
            f26.login(p,furl,user="fix30d"); return c,p,errs
        for w in [430,412,390]:
            c,p,errs=ctx(w,844,has_touch=True,is_mobile=True)
            print(f"phone{w}-after",p.evaluate(CTRL)); shot(p,f"phone{w}-after")
            print(" errs",errs); c.close()
        c,p,errs=ctx(1440,900)
        print("desktop1440-after",p.evaluate(CTRL))
        for w in [640,560,500,480,440,420]:
            p.set_viewport_size({"width":w,"height":900}); p.wait_for_timeout(380)
            print(f"fine{w}-after",p.evaluate(CTRL))
        p.set_viewport_size({"width":1440,"height":900}); p.wait_for_timeout(400)
        # long-token reply wraps now
        p.locator("#messageInput").click()
        p.keyboard.type("check "+"x"*180+" end"); p.keyboard.press("Enter")
        wait_done(p); p.wait_for_timeout(1200)
        print("assistant overflow after",p.evaluate("""()=>{const m=document.querySelector('.msg.assistant');
         const a=m.querySelector('.assistant-response');
         return {msgSw:m.scrollWidth,msgCw:m.clientWidth,respSw:a.scrollWidth,respCw:a.clientWidth,
          wrap:getComputedStyle(a).overflowWrap}}"""))
        geo(p,"sent-after"); shot(p,"sent-after")
        # chip focus survives upload + arrows walk
        tmp=Path(tempfile.mkdtemp()); files=[]
        for name in ["one.txt","two.txt","three.txt","four.txt"]:
            fp=tmp/name; fp.write_bytes(b"hello world "*200); files.append(str(fp))
        p.locator("input[type=file]").first.set_input_files(files)
        p.wait_for_timeout(120)
        rm=p.locator("#fileChips button[aria-label^='Remove']")
        if rm.count()>1:
            rm.nth(1).focus(); act(p,"chip-focus-early-after")
            for t in [1500,3000]:
                p.wait_for_timeout(t); act(p,f"chip-focus+{t}-after")
            for k in ["ArrowRight","ArrowRight","ArrowLeft","End","Home"]:
                p.keyboard.press(k); p.wait_for_timeout(250); act(p,f"chip-{k}-after")
            # remove still lands on next remove
            rm2=p.locator("#fileChips button[aria-label^='Remove']")
            rm2.first.focus(); p.keyboard.press("Enter"); p.wait_for_timeout(700)
            act(p,"after-remove-after")
            print("chips left",p.locator("#fileChips .file-chip").count())
        geo(p,"final-after"); shot(p,"final-after")
        print("pageerrors",errs); c.close(); browser.close()

if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
