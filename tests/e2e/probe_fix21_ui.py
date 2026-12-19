"""FIX21-UI probe: screens (welcome/login/sidebar/tabs/settings/documents/
automation/media) placement/alignment/spacing/type/contrast/focus/44px.
Real backend + Chromium; internal screenshots only.
Run: F21_SHOTS=/tmp/s21a ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix21_ui.py
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix8_customer as f8
import probe_fix11_chatbox as harness
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F21_SHOTS", "/tmp/s21a")); SHOTS.mkdir(parents=True, exist_ok=True)

# Full geometry of visible controls + headings + containers in viewport
GEO = r"""() => {
 const vis=el=>{const r=el.getBoundingClientRect(),s=getComputedStyle(el);
   return r.width>0&&r.height>0&&s.display!=='none'&&s.visibility!=='hidden'
     &&r.bottom>0&&r.top<innerHeight&&r.right>0&&r.left<innerWidth;};
 const info=el=>{const r=el.getBoundingClientRect(),s=getComputedStyle(el);
   return {tag:el.tagName.toLowerCase(),id:el.id,cls:(el.className||'').toString().slice(0,44),
    text:(el.innerText||el.getAttribute('aria-label')||el.placeholder||el.title||'').trim().replace(/\s+/g,' ').slice(0,40),
    x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
    right:Math.round(r.right),bottom:Math.round(r.bottom),
    font:s.fontSize,fw:s.fontWeight,lh:s.lineHeight,radius:s.borderRadius,pad:s.padding,
    color:s.color,bg:s.backgroundColor,border:s.borderTopWidth+'/'+s.borderTopColor,
    opacity:s.opacity};};
 const ctrls=[...document.querySelectorAll('button,input,select,textarea,a[href],[role=tab],[role=switch]')]
   .filter(vis).map(info);
 const heads=[...document.querySelectorAll('h1,h2,h3,h4')].filter(vis).map(info);
 const paras=[...document.querySelectorAll('main p, .auth-card p, [class*=welcome] p')]
   .filter(vis).slice(0,14).map(info);
 return {vw:innerWidth,overflow:document.documentElement.scrollWidth-innerWidth,
   active:document.activeElement?.id||'',ctrls,heads,paras};
}"""

def dump(p,label):
    d=p.evaluate(GEO)
    print(f"\n-- {label} vw={d['vw']} overflow={d['overflow']} active={d['active']}")
    print("HEADS",json.dumps(d['heads']))
    print("PARAS",json.dumps(d['paras']))
    for c in d['ctrls']:
        print(" C",json.dumps(c))
    return d

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix21ui","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        for w in [int(x) for x in os.environ.get("F21_WIDTHS","1440,1024,390").split(",")]:
            h=900 if w>768 else (844 if w<=390 else 1024); touch=w<=390
            c=browser.new_context(viewport={"width":w,"height":h},has_touch=touch,is_mobile=touch,service_workers="block")
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p=c.new_page(); errs=[]
            p.on("pageerror",lambda e:errs.append(str(e)[:140]))
            p.goto(furl,wait_until="domcontentloaded",timeout=60000); p.wait_for_timeout(1600)
            print(f"\n##### {w}x{h} errs={errs}")
            dump(p,f"welcome {w}"); p.screenshot(path=str(SHOTS/f"welcome-{w}.png"))
            try:
                p.get_by_role("button",name="Begin").click(); p.wait_for_timeout(700)
            except Exception as e: print("begin err",e)
            dump(p,f"login {w}"); p.screenshot(path=str(SHOTS/f"login-{w}.png"))
            # focus states: tab through login
            p.keyboard.press("Tab"); p.wait_for_timeout(250)
            print("FOCUS1",p.evaluate("""()=>{const e=document.activeElement,s=getComputedStyle(e);
              return {id:e.id,cls:e.className,outline:s.outline,shadow:s.boxShadow,border:s.borderTopColor}}"""))
            p.locator("#authUsername").fill("fix21ui")
            p.locator("#authPassword").fill("Probe-Test-Password-123")
            p.locator("#authSubmit").click(); p.wait_for_timeout(3000)
            dump(p,f"chat+sidebar+tabs {w}"); p.screenshot(path=str(SHOTS/f"chat-{w}.png"))
            if w==390:
                # phone guard: composer size
                print("PHONE composer",p.evaluate("""()=>{const r=document.querySelector('#composer')?.getBoundingClientRect();
                  return r?{w:Math.round(r.width),h:Math.round(r.height),x:Math.round(r.x)}:null}"""))
                print("pageerrors",errs); c.close(); continue
            # sidebar states: hover chat row area / collapsed
            # tab picker
            try:
                p.locator("#tabAdd").click(); p.wait_for_timeout(700)
                dump(p,f"tabpicker {w}"); p.screenshot(path=str(SHOTS/f"tabpicker-{w}.png"))
                p.keyboard.press("Escape"); p.wait_for_timeout(300)
            except Exception as e: print("tabpicker err",e)
            for dest,label in (("settings","settings"),("create.documents","documents"),
                               ("work.automations","automations"),("create.media","media")):
                try:
                    f8.show_tool(p,dest,wait=2000)
                    dump(p,f"{label} {w}"); p.screenshot(path=str(SHOTS/f"{label}-{w}.png"))
                    # scroll main pane down a bit and dump again for below-fold controls
                    p.evaluate("""()=>{for(const el of document.querySelectorAll('main *,main')){
                      if(el.scrollHeight>el.clientHeight+40&&getComputedStyle(el).overflowY!=='visible'){el.scrollTop=600;}} }""")
                    p.wait_for_timeout(500)
                    dump(p,f"{label}-scrolled {w}"); p.screenshot(path=str(SHOTS/f"{label}2-{w}.png"))
                except Exception as e: print(label,"err",e)
            if os.environ.get("F21_DEEP"):
                # settings categories
                try:
                    f8.show_tool(p,"settings",wait=1500)
                    for cat in ("Appearance","Providers & routing","Chat & Composer"):
                        p.get_by_role("button",name=cat,exact=True).last.click(); p.wait_for_timeout(900)
                        dump(p,f"settings-{cat} {w}"); p.screenshot(path=str(SHOTS/f"set-{cat.split()[0]}-{w}.png"))
                except Exception as e: print("setcat err",e)
                # documents new-blank menu + template open
                try:
                    f8.show_tool(p,"create.documents",wait=1500)
                    p.locator("#createNewBtn").click(); p.wait_for_timeout(700)
                    dump(p,f"doc-newmenu {w}"); p.screenshot(path=str(SHOTS/f"docmenu-{w}.png"))
                    p.keyboard.press("Escape"); p.wait_for_timeout(300)
                except Exception as e: print("docmenu err",e)
                # automation new form
                try:
                    f8.show_tool(p,"work.automations",wait=1500)
                    p.locator("#autoNew").click(); p.wait_for_timeout(900)
                    dump(p,f"auto-new {w}"); p.screenshot(path=str(SHOTS/f"autonew-{w}.png"))
                except Exception as e: print("autonew err",e)
                # media multi-step
                try:
                    f8.show_tool(p,"create.media",wait=1500)
                    p.get_by_role("button",name="Multi-step").click(); p.wait_for_timeout(900)
                    dump(p,f"media-multi {w}"); p.screenshot(path=str(SHOTS/f"mediamulti-{w}.png"))
                except Exception as e: print("mediamulti err",e)
                # profile menu
                try:
                    p.locator("#profileSection").first.click(); p.wait_for_timeout(700)
                    dump(p,f"profile {w}"); p.screenshot(path=str(SHOTS/f"profile-{w}.png"))
                    p.keyboard.press("Escape"); p.wait_for_timeout(300)
                except Exception as e: print("profile err",e)
                # containers geometry for tab pages
                print("CONTAINERS",p.evaluate("""()=>{const o={};
                  for(const s of ['.create-page','.work-page','.tool-tab-body','.library-tabs','.sp-page','.sp-header','.sp-actions','.auth-card']){
                    const e=document.querySelector(s); if(!e) continue; const r=e.getBoundingClientRect(),cs=getComputedStyle(e);
                    o[s]={x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),pad:cs.padding,wrap:cs.flexWrap,overflowX:cs.overflowX};}
                  return o}"""))
            # back to chat, dark check on settings
            try:
                f8.show_tool(p,"settings",wait=1500)
                p.evaluate("document.documentElement.dataset.theme='dark'"); p.wait_for_timeout(500)
                dump(p,f"settings-dark {w}"); p.screenshot(path=str(SHOTS/f"settings-dark-{w}.png"))
                p.evaluate("document.documentElement.dataset.theme='light'"); p.wait_for_timeout(300)
            except Exception as e: print("dark err",e)
            print("pageerrors",errs); c.close()
        browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
