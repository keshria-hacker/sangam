"""FIX26-C probe D: Files load timing, filter dialog toggle, Design open."""
from __future__ import annotations
import json, os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_screens as p26
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F26_SHOTS", "/tmp/s26c")); SHOTS.mkdir(parents=True, exist_ok=True)

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix26scd","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block")
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page(); p.set_default_timeout(9000); errs=[]; net=[]
        p.on("pageerror",lambda e:errs.append(str(e)[:140]+" STACK:"+(e.stack or "")[:400]))
        t0=time.time()
        p.on("response",lambda r: net.append((round(time.time()-t0,1),r.status,r.url.split('/api/')[-1][:60]))
             if '/api/' in r.url else None)
        p26.login(p,furl,"fix26scd")
        # filter dialog toggle (zero-chat account: enable the gated button
        # in-page so the dialog path itself is exercised)
        print("filter before:",p.evaluate("()=>{const b=document.querySelector('#chatHistoryFilters');return {disabled:b.disabled,expanded:b.getAttribute('aria-expanded'),label:b.getAttribute('aria-label')};}"))
        p.evaluate("()=>{const b=document.querySelector('#chatHistoryFilters');b.disabled=false;b.click();}")
        p.wait_for_timeout(800)
        print("filter open:",p.evaluate("()=>{const b=document.querySelector('#chatHistoryFilters');const d=document.querySelector('dialog[open]');return {expanded:b.getAttribute('aria-expanded'),dialog:!!d,text:d?d.innerText.trim().slice(0,90):null,active:document.activeElement.textContent.trim().slice(0,30)};}"))
        p26.shot(p,"after-filter-dialog")
        p.keyboard.press("Escape"); p.wait_for_timeout(500)
        print("filter closed:",p.evaluate("()=>{const b=document.querySelector('#chatHistoryFilters');return {expanded:b.getAttribute('aria-expanded'),active:document.activeElement.id};}"))
        # files timing
        net.clear(); t0=time.time()
        if p26.open_tool(p,"knowledge.files"):
            for wait in (2000,4000,8000,16000):
                p.wait_for_timeout(wait)
                print(f"files +{wait}ms loading:",p.evaluate(
                  "()=>[...document.querySelectorAll('p')].filter(e=>e.checkVisibility()&&/^Loading/.test(e.innerText.trim())).map(e=>e.innerText.trim())"),
                  "status:",p.evaluate("()=>document.querySelector('[data-file-status]')?.innerText"))
                if not p.evaluate("()=>[...document.querySelectorAll('p')].some(e=>e.checkVisibility()&&/^Loading/.test(e.innerText.trim()))"):
                    break
            print("files net:",[n for n in net if 'files' in n[2] or 'projects' in n[2]])
            p26.shot(p,"after-files-settled")
        # design open pageerror check
        before=len(errs)
        if p26.open_tool(p,"create.design"):
            p.wait_for_timeout(3000)
            print("frames:",[(f.url[:80]) for f in p.frames])
            print("iframes:",p.evaluate("()=>[...document.querySelectorAll('iframe')].map(f=>({id:f.id,src:f.src.slice(0,80),sandbox:f.getAttribute('sandbox'),srcdoc:f.hasAttribute('srcdoc')}))"))
            print("design new errs:",errs[before:],
                  "frame srcdoc:",p.evaluate("()=>document.querySelector('#dsFrame')?.hasAttribute('srcdoc')"),
                  "active:",p.evaluate("()=>document.activeElement.id"))
            p26.shot(p,"after-design")
        print("errs",errs); c.close(); browser.close()

if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
