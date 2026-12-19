"""FIX44-A probe: menus/actions/code-menu measured. Internal only.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix44_a.py
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import wait_done
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F44_SHOTS", "/tmp/s44a")); SHOTS.mkdir(parents=True, exist_ok=True)

MEASURE = r"""() => {
 const r=e=>{if(!e)return null;const b=e.getBoundingClientRect();
  return{x:Math.round(b.x),y:Math.round(b.y),w:Math.round(b.width),h:Math.round(b.height),
   right:Math.round(b.right),bottom:Math.round(b.bottom),
   pos:getComputedStyle(e).position,bg:getComputedStyle(e).backgroundColor}};
 const asst=[...document.querySelectorAll('.msg.assistant')].at(-1);
 const menu=asst?.querySelector('.msg-more-menu:not(.hidden)');
 const codeMenu=document.querySelector('.code-more-menu:not([hidden])');
 const comp=document.querySelector('#composer');
 return{vw:innerWidth,overflow:document.documentElement.scrollWidth-innerWidth,
  composer:r(comp),msgs:[...document.querySelectorAll('.msg')].map(m=>r(m)),
  metas:[...document.querySelectorAll('.msg.assistant .msg-meta')].map(m=>r(m)),
  actionBtns:asst?[...asst.querySelectorAll('.msg-actions > button')].filter(b=>b.offsetParent).map(b=>({...r(b),t:(b.innerText||b.getAttribute('aria-label')||'').trim()})):[],
  actions:r(asst?.querySelector('.msg-actions')),menu:r(menu),
  menuBtns:menu?[...menu.querySelectorAll('button')].filter(b=>b.offsetParent).length:0,
  codeMenu:r(codeMenu),codeBtn:r(document.querySelector('.code-more-btn')),
  chips:[...document.querySelectorAll('.chat-followup-chip')].map(c=>c.textContent)};
}"""

def dump(p,label):
    print(f"\n-- {label}"); print(json.dumps(p.evaluate(MEASURE)),flush=True)

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix44a","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        for w,h in [(1440,900),(390,844),(320,640)]:
            touch=w<=390
            c=browser.new_context(viewport={"width":w,"height":h},has_touch=touch,
                is_mobile=touch,service_workers="block",
                permissions=["clipboard-read","clipboard-write"])
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p=c.new_page(); errs=[]
            p.on("pageerror",lambda e:errs.append(str(e)[:140]))
            f26.login(p,furl,user="fix44a"); p.wait_for_timeout(1500)
            if w==1440:
                inp=p.locator("#messageInput"); inp.click(); p.keyboard.type("hi")
                p.keyboard.press("Enter"); wait_done(p); p.wait_for_timeout(1500)
                inp.click(); inp.fill("Show code:\n\n```python\n"+"print('hello budget')\n"*8+"```")
                p.locator("#sendBtn").click()
                for _ in range(60):
                    if p.locator(".msg").count()>=4: break
                    p.wait_for_timeout(500)
                wait_done(p); p.wait_for_timeout(2000)
            else:
                p.evaluate("document.querySelector('.chat-item')?.click()")
                p.wait_for_timeout(2500)
            dump(p,f"chat {w}")
            # message More menu on last assistant
            p.evaluate("""()=>{const a=[...document.querySelectorAll('.msg.assistant')].at(-1);
              a.scrollIntoView({block:'end'});}"""); p.wait_for_timeout(400)
            p.locator(".msg.assistant").last.locator(".msg-more-btn").click()
            p.wait_for_timeout(500); dump(p,f"msg-menu {w}")
            p.screenshot(path=str(SHOTS/f"msgmenu-{w}.png"))
            p.keyboard.press("Escape"); p.wait_for_timeout(300)
            # code More menu (scroll code to bottom area first)
            if p.locator(".code-more-btn").count():
                p.evaluate("""()=>{document.querySelector('.code-block')?.scrollIntoView({block:'end'});}""")
                p.wait_for_timeout(400)
                p.locator(".code-more-btn").last.click(); p.wait_for_timeout(500)
                dump(p,f"code-menu {w}")
                p.screenshot(path=str(SHOTS/f"codemenu-{w}.png"))
            print("pageerrors",errs); c.close()
        browser.close()

if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
