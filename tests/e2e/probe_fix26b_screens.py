"""FIX26-C probe B: settled states + targeted checks."""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_screens as p26
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F26_SHOTS", "/tmp/s26c")); SHOTS.mkdir(parents=True, exist_ok=True)

DETAIL = r"""() => {
 const vis=el=>{try{const r=el.getBoundingClientRect();
   return el.checkVisibility()&&r.width>0&&r.height>0;}catch(e){return false;}};
 const box=el=>{if(!el)return null;const r=el.getBoundingClientRect();
   return {tag:el.tagName,id:el.id,cls:(el.className||'').toString().slice(0,40),
     x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
     text:(el.innerText||el.getAttribute('aria-label')||'').trim().replace(/\s+/g,' ').slice(0,80),
     tabindex:el.getAttribute('tabindex'),role:el.getAttribute('role'),
     ariaLabel:el.getAttribute('aria-label'),haspopup:el.getAttribute('aria-haspopup'),
     expanded:el.getAttribute('aria-expanded')};};
 const loading=[...document.querySelectorAll('p,span,div')].filter(e=>vis(e)
   &&/^(Loading|Checking)/.test((e.innerText||'').trim())&&(e.innerText||'').trim().length<60)
   .map(e=>e.innerText.trim());
 const summaries=[...document.querySelectorAll('summary')].filter(vis).map(box);
 const panels=[...document.querySelectorAll('.sg-panel')].filter(vis).map(e=>{
   const r=e.getBoundingClientRect();
   const head=e.querySelector('h3,summary')?.innerText.trim().slice(0,34);
   return {head,y:Math.round(r.y),h:Math.round(r.height)};});
 const more=document.querySelector('.sg-tab-more');
 const controls=more?(more.getAttribute('aria-controls')||'').split(/\s+/).filter(Boolean)
   .map(id=>({id,exists:!!document.getElementById(id),
     vis:document.getElementById(id)?vis(document.getElementById(id)):false})):[];
 return {title:box(document.querySelector('#toolViewTitle')),
   toolBody:box(document.querySelector('#toolViewBody')),
   resize:box(document.querySelector('#sidebarResize')),
   filter:box(document.querySelector('#chatHistoryFilters')),
   loading:[...new Set(loading)],summaries,panels,moreControls:controls,
   active:document.activeElement.id||document.activeElement.className};
}"""

def detail(p,label):
    print(f"\n== {label}"); print(json.dumps(p.evaluate(DETAIL),indent=1))

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix26scb","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block")
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page(); p.set_default_timeout(9000); errs=[]
        p.on("pageerror",lambda e:errs.append(str(e)[:160]))
        p26.login(p,furl,"fix26scb")
        detail(p,"home settled")
        # sidebar filter popup behaviour
        try:
            p.locator("#chatHistoryFilters").click(); p.wait_for_timeout(700)
            detail(p,"filter clicked"); p26.audit(p,"filter-open"); p26.shot(p,"filter-open")
            p.keyboard.press("Escape"); p.wait_for_timeout(400)
            print("filter esc active:",p.evaluate("()=>document.activeElement.id"))
        except Exception as e: print("filter err",str(e)[:160])
        for tool in ["work.activity","work.artifacts","knowledge.files","work.automations","create.media","create.design"]:
            before=len(errs)
            if p26.open_tool(p,tool):
                p.wait_for_timeout(3500)
                detail(p,f"{tool} settled+3.5s")
                p26.audit(p,f"{tool} settled")
                print(tool,"new pageerrors",errs[before:])
        # settings escape / focus restore
        try:
            p.locator("#profileSection").click(); p.wait_for_timeout(600)
            p26.audit(p,"profile menu"); p26.shot(p,"profile-menu")
            print("profile menu:",p.evaluate(r"""()=>[...document.querySelectorAll('button')].filter(e=>e.checkVisibility()).map(e=>(e.innerText||e.getAttribute('aria-label')||'').trim().replace(/\s+/g,' ').slice(0,40)).filter(Boolean)"""))
            p.locator("#preferencesBtn").click(); p.wait_for_timeout(1500)
            print("settings open active:",p.evaluate("()=>document.activeElement.id||document.activeElement.className"))
            p.keyboard.press("Escape"); p.wait_for_timeout(600)
            print("settings esc1 active:",p.evaluate("()=>document.activeElement.id||document.activeElement.className"),
                  "settings visible:",p.evaluate("()=>!!document.querySelector('.sp-layout')?.checkVisibility()"))
        except Exception as e: print("settings err",str(e)[:200])
        print("desktop errs",errs); c.close()
        # phone calendar + settings + sidebar drawer
        c=browser.new_context(viewport={"width":390,"height":844},service_workers="block",has_touch=True,is_mobile=True)
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page(); p.set_default_timeout(9000); errs=[]
        p.on("pageerror",lambda e:errs.append(str(e)[:140]))
        p26.login(p,furl,"fix26scb")
        for tool in ["work.calendar","create.documents"]:
            if p26.open_tool(p,tool):
                p.wait_for_timeout(2500); p26.audit(p,f"phone {tool} settled"); detail(p,f"phone {tool}")
                p26.shot(p,"phone-"+tool.replace(".","-")+"-settled")
        print("phone errs",errs); c.close(); browser.close()

if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
