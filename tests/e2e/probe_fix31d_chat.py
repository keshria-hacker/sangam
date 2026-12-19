"""FIX31-A probe d: collapsed Thinking gap + capped-menu scrolling."""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import shot, wait_done
from probe_fix31b_chat import st
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F31_SHOTS", "/tmp/s31a")); SHOTS.mkdir(parents=True, exist_ok=True)

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix31d","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block")
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page(); errs=[]; p.on("pageerror",lambda e:errs.append(str(e)[:140]))
        f26.login(p,furl,user="fix31d")
        p.wait_for_timeout(1000)
        p.locator("#messageInput").click(); p.keyboard.type("hello there")
        p.keyboard.press("Enter"); wait_done(p); p.wait_for_timeout(1500)
        print("msg layout", p.evaluate("""()=>{const m=document.querySelector('.msg.assistant');
         const r=e=>{if(!e)return null;const x=e.getBoundingClientRect();
          return {y:Math.round(x.y),h:Math.round(x.height),bottom:Math.round(x.bottom)}};
         return {msg:r(m),thinking:r(m.querySelector('.msg-thinking')),
          details:r(m.querySelector('.msg-thinking details')),
          body:r(m.querySelector('.msg-thinking-body')),
          stepsDisplay:getComputedStyle(m.querySelector('.msg-thinking-steps')).display,
          bodyDisplay:getComputedStyle(m.querySelector('.msg-thinking-body')).display,
          response:r(m.querySelector('.assistant-response')),
          actions:r(m.querySelector('.msg-actions'))}}"""))
        shot(p,"thinking-collapsed")
        # expand thinking: steps visible?
        p.locator(".msg-thinking summary").click(); p.wait_for_timeout(600)
        print("thinking open", p.evaluate("""()=>{const s=document.querySelector('.msg-thinking');
         const r=e=>{const x=e.getBoundingClientRect();return {y:Math.round(x.y),h:Math.round(x.height)}};
         return {open:s.querySelector('details').open,section:r(s),body:r(s.querySelector('.msg-thinking-body')),
          steps:[...s.querySelectorAll('.msg-thinking-steps li')].map(li=>li.innerText.trim().slice(0,40)),
          response:r(document.querySelector('.assistant-response'))}}"""))
        shot(p,"thinking-open")
        p.locator(".msg-thinking summary").click(); p.wait_for_timeout(500)
        # capped More: open Tools drill-in inside, scroll to bottom row
        p.set_viewport_size({"width":1440,"height":450}); p.wait_for_timeout(450)
        p.locator("#composerMoreBtn").click(); p.wait_for_timeout(550)
        st(p,"capped more 450")
        tools=p.locator("#toolsBtn")
        if tools.count() and tools.is_visible():
            tools.click(); p.wait_for_timeout(600); st(p,"capped more tools-open")
            shot(p,"capped-more-tools")
            p.evaluate("()=>{const m=document.querySelector('#composerMore');m.scrollTop=m.scrollHeight;}")
            p.wait_for_timeout(400)
            print("more scrolled", p.evaluate("""()=>{const m=document.querySelector('#composerMore');
             const rows=[...m.querySelectorAll('button')].filter(b=>b.offsetParent);
             const last=rows.at(-1),r=last.getBoundingClientRect(),mr=m.getBoundingClientRect();
             return {scrollTop:m.scrollTop,sh:m.scrollHeight,ch:m.clientHeight,
              lastText:(last.innerText||last.getAttribute('aria-label')||'').trim().slice(0,30),
              lastBottom:Math.round(r.bottom),menuBottom:Math.round(mr.bottom)}}"""))
        p.keyboard.press("Escape"); p.wait_for_timeout(300)
        p.keyboard.press("Escape"); p.wait_for_timeout(300)
        # capped model: selected visible, list scrolls
        p.locator("#modelSelectorBtn").click(); p.wait_for_timeout(600)
        print("capped model", p.evaluate("""()=>{const d=document.querySelector('#modelDropdown');
         const list=d.querySelector('.model-list'),sel=d.querySelector('.model-option.selected');
         const r=e=>e?{y:Math.round(e.getBoundingClientRect().y),
          bottom:Math.round(e.getBoundingClientRect().bottom)}:null;
         return {menu:r(d),list:r(list),selected:r(sel),search:r(d.querySelector('.model-dropdown-search')),
          listSh:list.scrollHeight,listCh:list.clientHeight}}"""))
        shot(p,"capped-model-450")
        p.keyboard.press("Escape"); p.wait_for_timeout(300)
        # capped slash: arrow to last, active visible inside menu
        p.set_viewport_size({"width":1280,"height":400}); p.wait_for_timeout(450)
        p.locator("#messageInput").click(); p.keyboard.type("/"); p.wait_for_timeout(600)
        for _ in range(30): p.keyboard.press("ArrowDown")
        p.wait_for_timeout(600)
        print("capped slash end", p.evaluate("""()=>{const m=document.querySelector('.slash-menu');
         const a=m.querySelector('.slash-item.active');
         const r=e=>{const x=e.getBoundingClientRect();return {y:Math.round(x.y),bottom:Math.round(x.bottom)}};
         return {menu:r(m),active:r(a),activeText:a.innerText.trim().slice(0,30),
          scrollTop:m.scrollTop,sh:m.scrollHeight,ch:m.clientHeight}}"""))
        shot(p,"capped-slash-400")
        print("pageerrors",errs); c.close(); browser.close()

if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
