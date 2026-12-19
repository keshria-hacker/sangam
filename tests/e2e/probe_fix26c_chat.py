"""FIX26-A after-checks: edit lane, density rows, stale chips, phone."""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F26_SHOTS", "/tmp/s26a")); SHOTS.mkdir(parents=True, exist_ok=True)
from probe_fix26_chat import GEO, SELS, login
from probe_fix26b_chat import dump

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix26a","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block")
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page(); errs=[]; p.on("pageerror",lambda e:errs.append(str(e)[:140]))
        login(p,furl)
        for label,val in [("density-compact","compact"),("density-roomy","roomy")]:
            p.evaluate(f"document.body.dataset.prefComposerDensity='{val}'")
            p.locator("#messageInput").click(); p.keyboard.type("hi there")
            p.wait_for_timeout(500); dump(p,label+"-typed")
            p.screenshot(path=str(SHOTS/f"after-{label}.png"))
            p.locator("#messageInput").fill("")
        p.evaluate("delete document.body.dataset.prefComposerDensity")
        p.wait_for_timeout(300); dump(p,"density-default-again")
        # send + followups + edit
        p.locator("#messageInput").click()
        p.keyboard.type("Reply with a heading and a table please, in detail")
        p.keyboard.press("Enter")
        for i in range(20):
            p.wait_for_timeout(1500)
            if p.locator(".chat-followup-chip").count(): break
        dump(p,"after-reply")
        um=p.locator(".msg.user").last; um.hover(); p.wait_for_timeout(500)
        eb=um.locator("button[aria-label*='dit']")
        print("edit btns",eb.count())
        if eb.count():
            eb.first.click(); p.wait_for_timeout(700); dump(p,"edit-open-after")
            p.screenshot(path=str(SHOTS/"after-edit.png"))
            p.keyboard.press("Escape"); p.wait_for_timeout(500); dump(p,"edit-esc-after")
        # Ctrl+K stale chips
        p.keyboard.press("Control+k"); p.wait_for_timeout(1200); dump(p,"ctrlk-after")
        p.screenshot(path=str(SHOTS/"after-ctrlk.png"))
        # @ menu plain desc
        p.locator("#messageInput").click(); p.keyboard.type("@")
        p.wait_for_timeout(800); dump(p,"at-after"); p.screenshot(path=str(SHOTS/"after-at.png"))
        p.keyboard.press("Escape"); p.locator("#messageInput").fill("")
        print("1440 pageerrors",errs); c.close()
        # phone guard
        c=browser.new_context(viewport={"width":390,"height":844},service_workers="block",
                              has_touch=True,is_mobile=True)
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page(); errs=[]; p.on("pageerror",lambda e:errs.append(str(e)[:140]))
        login(p,furl); dump(p,"phone-empty-after")
        p.locator("#messageInput").click(); p.keyboard.type("hello phone")
        p.wait_for_timeout(500); dump(p,"phone-typed-after")
        p.screenshot(path=str(SHOTS/"after-phone.png"))
        print("390 pageerrors",errs); c.close(); browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
