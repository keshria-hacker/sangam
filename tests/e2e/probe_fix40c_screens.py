"""FIX40-C probe C: WCAG text-spacing, RTL, forced-colors, reduced
motion, auth error announcement."""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix11_chatbox as harness
import probe_fix29_screens as f29
import probe_fix8_uiux as base
from playwright.sync_api import sync_playwright
login, open_tool = f29.login, f29.open_tool
TOOLS = ["create.documents", "work.agents", "work.automations",
         "settings.models", "library.templates", "work.calendar",
         "create.image", "work.email"]

SPILL = r"""() => {
 const root=document.querySelector('#toolViewBody')||document.body;
 const vis=el=>{try{const r=el.getBoundingClientRect();
   return el.checkVisibility()&&r.width>0&&r.height>0;}catch(e){return false;}};
 const out={docW:document.documentElement.scrollWidth+'/'+innerWidth, spill:[], clipped:[]};
 for(const e of root.querySelectorAll('*')){
   if(!vis(e))continue; const r=e.getBoundingClientRect();
   if(r.right>innerWidth+2||r.left<-2){
     let p=e.parentElement,inScroll=false;
     while(p&&p!==root){const s=getComputedStyle(p);
       if(['auto','scroll'].includes(s.overflowX)&&p.scrollWidth>p.clientWidth+4){inScroll=true;break;}
       p=p.parentElement;}
     if(!inScroll)out.spill.push(e.tagName+'.'+(e.className||'').toString().slice(0,30)
       +' L'+Math.round(r.left)+' R'+Math.round(r.right)
       +' "'+(e.innerText||'').trim().slice(0,30)+'"');
   }
   // text clipped vertically: fixed height + overflow hidden + scrollHeight bigger
   const s=getComputedStyle(e);
   if(s.overflowY==='hidden'&&e.scrollHeight>e.clientHeight+6&&e.clientHeight>0
      &&(e.innerText||'').trim()&&!e.querySelector('button,input,select,textarea'))
     out.clipped.push(e.tagName+'.'+(e.className||'').toString().slice(0,30)
       +' '+e.clientHeight+'<'+e.scrollHeight+' "'+(e.innerText||'').trim().slice(0,34)+'"');
 }
 out.spill=[...new Set(out.spill)].slice(0,8);
 out.clipped=[...new Set(out.clipped)].slice(0,8);
 return out;
}"""

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "fix40c", "password": "Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        # auth error flow
        c = browser.new_context(viewport={"width": 390, "height": 844},
                                is_mobile=True, has_touch=True,
                                service_workers="block")
        c.add_init_script(
            f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p = c.new_page(); p.set_default_timeout(9000)
        p.goto(furl, wait_until="domcontentloaded", timeout=60000)
        p.wait_for_timeout(1500)
        try:
            p.get_by_role("button", name="Begin").click(); p.wait_for_timeout(500)
        except Exception:
            pass
        p.locator("#authUsername").fill("fix40c")
        p.locator("#authPassword").fill("Wrong-Password-999")
        p.locator("#authSubmit").click(); p.wait_for_timeout(2500)
        print("auth-error", json.dumps(p.evaluate(r"""() => {
          const u=document.querySelector('#authUsername'), pw=document.querySelector('#authPassword');
          const errs=[...document.querySelectorAll('[role=alert],[aria-live]')]
            .filter(e=>e.checkVisibility()&&(e.innerText||'').trim())
            .map(e=>(e.getAttribute('role')||e.getAttribute('aria-live'))+':'+e.innerText.trim().slice(0,80));
          return {active:document.activeElement?.id,
            userInvalid:u.getAttribute('aria-invalid'), pwInvalid:pw.getAttribute('aria-invalid'),
            userDesc:u.getAttribute('aria-describedby'), pwDesc:pw.getAttribute('aria-describedby'),
            alerts:errs.slice(0,6)};
        }""")), flush=True)
        c.close()
        for mode in ["text-spacing", "rtl", "forced-colors", "reduced-motion"]:
            kw = {}
            if mode == "forced-colors":
                kw["forced_colors"] = "active"
            if mode == "reduced-motion":
                kw["reduced_motion"] = "reduce"
            c = browser.new_context(viewport={"width": 390, "height": 844},
                                    is_mobile=True, has_touch=True,
                                    service_workers="block", **kw)
            c.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p = c.new_page(); p.set_default_timeout(9000)
            login(p, furl, user="fix40c")
            if mode == "text-spacing":
                p.add_style_tag(content="""* { line-height: 1.5 !important;
                  letter-spacing: 0.12em !important; word-spacing: 0.16em !important; }
                  p { margin-bottom: 2em !important; }""")
            if mode == "rtl":
                p.evaluate("document.documentElement.dir='rtl'")
            p.wait_for_timeout(600)
            print(f"\n### {mode} chat {json.dumps(p.evaluate(SPILL))}", flush=True)
            if mode == "reduced-motion":
                print("motion", json.dumps(p.evaluate(r"""() => {
                  const anims=document.getAnimations().filter(a=>a.playState==='running')
                    .map(a=>a.animationName||a.constructor.name);
                  return {running:[...new Set(anims)].slice(0,10),
                    scrollBehavior:getComputedStyle(document.documentElement).scrollBehavior};
                }""")), flush=True)
            if mode == "forced-colors":
                print("forced", json.dumps(p.evaluate(r"""() => {
                  const b=document.querySelector('#messageInput');
                  b?.focus();
                  const cs=b?getComputedStyle(b):null;
                  return {outline:cs?.outlineStyle+' '+cs?.outlineWidth,
                    forcedColorAdjust:getComputedStyle(document.body).forcedColorAdjust};
                }""")), flush=True)
            for tool in TOOLS:
                try:
                    if open_tool(p, tool):
                        if mode == "text-spacing":
                            p.add_style_tag(content="""* { line-height: 1.5 !important;
                              letter-spacing: 0.12em !important; word-spacing: 0.16em !important; }
                              p { margin-bottom: 2em !important; }""")
                        if mode == "rtl":
                            p.evaluate("document.documentElement.dir='rtl'")
                        p.wait_for_timeout(500)
                        r = p.evaluate(SPILL)
                        if r["spill"] or r["clipped"] or not r["docW"].startswith("390"):
                            print(f"== {mode} {tool} {json.dumps(r)}", flush=True)
                        else:
                            print(f"ok {mode} {tool}", flush=True)
                except Exception as e:
                    print("err", mode, tool, str(e)[:120], flush=True)
            c.close()
        browser.close()

if __name__ == "__main__":
    harness.run = run; harness.main()
