"""FIX25b: section tabs, create-forms, dark theme, noname identification."""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix25_screens as a
from playwright.sync_api import sync_playwright
SHOTS=a.SHOTS

NONAME=r"""()=>[...document.querySelectorAll('button,input,select,textarea,a[href],[role=button]')]
 .filter(el=>{const r=el.getBoundingClientRect();return el.checkVisibility()&&r.width>0&&r.height>0
   &&!(el.getAttribute('aria-label')||el.innerText||el.value||el.title||'').trim();})
 .map(el=>({html:el.outerHTML.slice(0,260),parent:el.parentElement?.className?.toString().slice(0,60),
   gp:el.parentElement?.parentElement?.className?.toString().slice(0,60)}))"""

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix25scr","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block")
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page(); p.set_default_timeout(8000); errs=[]
        p.on("pageerror",lambda e:errs.append(str(e)[:140]))
        a.login(p,furl)
        print("NONAME empty-chat",json.dumps(p.evaluate(NONAME)))
        # Overview/home via picker start?
        # open each group, enumerate section tabs, click each
        for tool in ['work.agents','create.documents','knowledge.files','settings.models','library.skills']:
            try:
                p.locator("#tabAdd").click(); p.wait_for_timeout(500)
                p.evaluate("(t)=>document.querySelector(`[data-tab-tool=\"${t}\"]`)?.click()",tool)
                p.wait_for_timeout(1300)
            except Exception as e: print("open err",tool,str(e)[:120]); continue
            tabs=p.locator(".library-tab")
            names=[tabs.nth(i).inner_text().strip().replace("\n"," ")[:34] for i in range(tabs.count())]
            print(f"\nSECTIONS {tool}: {names}")
            for i,name in enumerate(names):
                if name.startswith("More "): continue
                try:
                    t=p.locator(".library-tab").nth(i)
                    t.scroll_into_view_if_needed(timeout=3000); t.click(timeout=5000); p.wait_for_timeout(1200)
                    a.audit(p,f"section {tool} > {name}")
                    # primary create-ish button -> form/dialog audit
                    btns=p.locator("#toolViewBody button, .tool-view button, main button")
                    clicked=None
                    for j in range(min(btns.count(),60)):
                        try:
                            bt=btns.nth(j).inner_text(timeout=400).strip()
                        except Exception: continue
                        if any(k in bt for k in ["New ","Create","Add ","Import","Upload","Build in"]) and btns.nth(j).is_visible() and btns.nth(j).is_enabled():
                            # skip destructive-ish / send
                            if any(k in bt for k in ["Delete","Send","Remove"]): continue
                            try:
                                btns.nth(j).scroll_into_view_if_needed(timeout=2500)
                                btns.nth(j).click(timeout=4000); p.wait_for_timeout(1100)
                                clicked=bt[:40]; break
                            except Exception: continue
                    if clicked:
                        a.audit(p,f"  after '{clicked}' in {name}")
                        print("  NONAME after",clicked,json.dumps(p.evaluate(NONAME))[:600])
                        a.shot(p,f"form-{tool}-{i}")
                        p.keyboard.press("Escape"); p.wait_for_timeout(500)
                        # cancel/close buttons if dialog remains
                        for label in ["Cancel","Close","Back"]:
                            try:
                                b=p.get_by_role("button",name=label).first
                                if b.is_visible(): b.click(timeout=2500); p.wait_for_timeout(500); break
                            except Exception: pass
                except Exception as e: print("section err",tool,name,str(e)[:140])
        # dark theme: set via settings appearance? try localStorage keys discovery
        print("LS keys",p.evaluate("()=>Object.keys(localStorage)"))
        print("html attrs",p.evaluate("()=>document.documentElement.outerHTML.slice(0,300)"))
        print("body attrs",p.evaluate("()=>document.body.outerHTML.slice(0,300)"))
        print("desktop errs",errs); c.close()
        # phone strip geometry
        c=browser.new_context(viewport={"width":390,"height":844},service_workers="block",has_touch=True,is_mobile=True)
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page(); p.set_default_timeout(8000)
        a.login(p,furl)
        print("PHONE NONAME",json.dumps(p.evaluate(NONAME)))
        a.shot(p,"phone-empty2")
        try:
            p.locator("#tabAdd").click(); p.wait_for_timeout(600)
            p.evaluate("()=>document.querySelector('[data-tab-tool=\"work.agents\"]')?.click()")
            p.wait_for_timeout(1300)
            print("PHONE STRIP",json.dumps(p.evaluate(r"""()=>{
              const strip=document.querySelector('.library-tab')?.parentElement;
              const more=document.querySelector('.sg-tab-more');
              const cs=strip?getComputedStyle(strip):null;
              return {stripCls:strip?.className,overflowX:cs?.overflowX,scrollW:strip?.scrollWidth,clientW:strip?.clientWidth,
                moreX:more?Math.round(more.getBoundingClientRect().x):null,
                moreText:more?.innerText,stripRect:strip?Math.round(strip.getBoundingClientRect().width):null};}""")))
        except Exception as e: print("phone strip err",str(e)[:160])
        c.close(); browser.close()

if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
