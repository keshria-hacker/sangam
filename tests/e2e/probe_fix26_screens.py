"""FIX26-C probe: non-chat screens deeper audit (44px/focus/aria/content).
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix26_screens.py
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F26_SHOTS", "/tmp/s26c")); SHOTS.mkdir(parents=True, exist_ok=True)

AUDIT = r"""() => {
 const vis=el=>{try{const r=el.getBoundingClientRect();
   return el.checkVisibility()&&r.width>0&&r.height>0&&!el.closest('[aria-hidden="true"],[inert],.sr-only')
     &&getComputedStyle(el).opacity!=='0';}catch(e){return false;}};
 const name=el=>{let n=(el.getAttribute('aria-label')||'').trim();
   if(!n&&el.id){const l=document.querySelector(`label[for="${CSS.escape(el.id)}"]`); if(l)n=l.innerText.trim();}
   if(!n){const l=el.closest('label'); if(l)n=l.innerText.trim();}
   if(!n)n=(el.innerText||el.value||el.title||'').trim();
   return n.replace(/\s+/g,' ').slice(0,44);};
 const rgb=s=>{const m=(s||'').match(/[\d.]+/g);return m?m.slice(0,4).map(Number):null;};
 const lum=c=>{const f=v=>{v/=255;return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4);};
   return 0.2126*f(c[0])+0.7152*f(c[1])+0.0722*f(c[2]);};
 const effBg=el=>{let e=el;while(e){const b=rgb(getComputedStyle(e).backgroundColor);
   if(b&&(b.length<4||b[3]>0.95))return b; e=e.parentElement;}return [255,255,255];};
 const ratio=(fg,bg)=>{const a=lum(fg),b=lum(bg);return Math.round(((Math.max(a,b)+.05)/(Math.min(a,b)+.05))*100)/100;};
 const under44=[],trunc=[],aria=[],phlow=[],dupname={},badlink=[],noauto=[],posTab=[];
 for(const el of document.querySelectorAll('button,input,select,textarea,a[href],[role=button],[role=tab],[role=menuitem],[role=switch]')){
   if(!vis(el)||el.closest('svg'))continue;
   const r=el.getBoundingClientRect(),st=getComputedStyle(el),nm=name(el);
   const type=(el.getAttribute('type')||'').toLowerCase();
   const d={id:el.id,cls:(el.className||'').toString().slice(0,30),text:nm,
     x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height)};
   if(!['checkbox','radio','range','hidden','file'].includes(type)&&(r.height<44||r.width<44)
      &&!el.closest('#composer')) under44.push(d);
   if(el.scrollWidth>el.clientWidth+2&&['hidden','clip'].includes(st.overflowX)&&nm&&!el.title)
     trunc.push({...d,sw:el.scrollWidth,cw:el.clientWidth});
   const role=el.getAttribute('role');
   if(role==='tab'&&!el.hasAttribute('aria-selected'))aria.push({...d,why:'tab no aria-selected'});
   if(role==='switch'&&!el.hasAttribute('aria-checked'))aria.push({...d,why:'switch no aria-checked'});
   if(el.hasAttribute('aria-haspopup')&&!el.hasAttribute('aria-expanded'))
     aria.push({...d,why:'haspopup no expanded'});
   if(el.hasAttribute('aria-controls')&&!document.getElementById(el.getAttribute('aria-controls')))
     aria.push({...d,why:'aria-controls missing target '+el.getAttribute('aria-controls')});
   if(el.getAttribute('aria-describedby'))for(const i of el.getAttribute('aria-describedby').split(/\s+/))
     if(i&&!document.getElementById(i))aria.push({...d,why:'describedby missing '+i});
   if(el.tabIndex>0)posTab.push({...d,tabIndex:el.tabIndex});
   if(el.tagName==='A'&&['#','javascript:void(0)'].includes((el.getAttribute('href')||'').trim()))
     badlink.push(d);
   if(el.placeholder){const pc=rgb(getComputedStyle(el,'::placeholder').color);
     if(pc){const rr=ratio(pc,effBg(el)); if(rr<4.5)phlow.push({...d,ph:el.placeholder.slice(0,34),ratio:rr});}}
   if(['INPUT'].includes(el.tagName)&&['text','password','email','tel','search'].includes(type||'text')){
     const hint=(el.id+' '+nm+' '+(el.placeholder||'')).toLowerCase();
     if(/user|password|e-?mail|phone|full name/.test(hint)&&!el.autocomplete)
       noauto.push({...d,type,ph:el.placeholder||''});}
   if(nm&&el.tagName==='BUTTON')dupname[nm]=(dupname[nm]||0)+1;
 }
 for(const el of document.querySelectorAll('[role=dialog],[role=alertdialog]')){
   if(vis(el)&&!el.getAttribute('aria-label')&&!el.getAttribute('aria-labelledby'))
     aria.push({cls:(el.className||'').toString().slice(0,30),why:'dialog no label',text:name(el)});
 }
 const heads=[...document.querySelectorAll('h1,h2,h3,h4')].filter(vis)
   .map(e=>e.tagName+':'+e.innerText.trim().replace(/\s+/g,' ').slice(0,40));
 const bodyText=(document.body.innerText||'');
 const jargon=[...new Set((bodyText.match(/\b(SANGAM_[A-Z_]+|undefined|null|NaN|\[object Object\]|TODO|FIXME|lorem ipsum|localhost:\d+|Traceback|stack trace)\b/g)||[]))];
 const dupButtons=Object.entries(dupname).filter(([k,v])=>v>1).map(([k,v])=>k+' x'+v);
 return {under44:under44.slice(0,26),under44n:under44.length,trunc:trunc.slice(0,14),
   aria:aria.slice(0,16),phlow:phlow.slice(0,12),noauto:noauto.slice(0,12),
   posTab:posTab.slice(0,8),badlink:badlink.slice(0,8),heads:heads.slice(0,18),
   h1:heads.filter(h=>h.startsWith('H1')).length,
   landmarks:{main:document.querySelectorAll('main,[role=main]').length,
     nav:[...document.querySelectorAll('nav,[role=navigation]')].filter(vis).length},
   jargon,dupButtons:dupButtons.slice(0,14),
   overflow:document.documentElement.scrollWidth-innerWidth};
}"""

TEXT = r"""() => {
 const vis=el=>{try{const r=el.getBoundingClientRect();
   return el.checkVisibility()&&r.width>0&&r.height>0;}catch(e){return false;}};
 const root=document.querySelector('#toolViewBody')||document.querySelector('main')||document.body;
 const lines=[];
 for(const el of root.querySelectorAll('h1,h2,h3,h4,p,button,label,small,li,td,th')){
   if(!vis(el))continue;
   const t=(el.innerText||'').trim().replace(/\s+/g,' ');
   if(!t||t.length>160)continue;
   const r=el.getBoundingClientRect();
   lines.push(el.tagName+'@'+Math.round(r.x)+','+Math.round(r.y)+' '+Math.round(r.width)+'x'+Math.round(r.height)+' '+t.slice(0,110));
 }
 return [...new Set(lines)].slice(0,70);
}"""

def audit(p,label,text=False):
    try:
        r=p.evaluate(AUDIT)
        print(f"\n== {label} overflow={r.pop('overflow')} under44n={r.pop('under44n')}")
        for k,v in r.items():
            if v: print(f"  {k}: {json.dumps(v)}")
        if text:
            for line in p.evaluate(TEXT): print("   |",line)
    except Exception as e: print(label,"audit err",str(e)[:180])

def shot(p,name):
    try: p.screenshot(path=str(SHOTS/f"{name}.png"))
    except Exception as e: print("shot err",name,str(e)[:80])

def focus_walk(p,label,n=22):
    p.evaluate("()=>{document.body.focus&&document.body.focus();}")
    seen=[]
    for _ in range(n):
        p.keyboard.press("Tab"); p.wait_for_timeout(90)
        info=p.evaluate(r"""()=>{const e=document.activeElement;if(!e||e===document.body)return null;
          const s=getComputedStyle(e),r=e.getBoundingClientRect();
          return {id:e.id,tag:e.tagName,text:(e.getAttribute('aria-label')||e.innerText||e.placeholder||'').trim().replace(/\s+/g,' ').slice(0,34),
            w:Math.round(r.width),h:Math.round(r.height),
            outline:s.outlineStyle+' '+s.outlineWidth,shadow:s.boxShadow.slice(0,44),
            border:s.borderTopColor,visible:!!(r.width&&r.height&&e.checkVisibility())};}""")
        if not info: seen.append("BODY"); continue
        key=info["id"] or info["text"]
        if key in [s.split(" ")[0] for s in seen if s!="BODY"]: pass
        seen.append(f"{key} {info['w']}x{info['h']} out={info['outline']} sh={info['shadow']} vis={info['visible']}")
    print(f"\n-- focus {label}")
    for s in seen: print("   ",s)

def login(p,furl,user="fix26scr"):
    p.goto(furl,wait_until="domcontentloaded",timeout=60000); p.wait_for_timeout(1400)
    if p.locator("#messageInput").is_visible() and not p.locator("#authOverlay").is_visible():
        return
    try: p.get_by_role("button",name="Begin").click(); p.wait_for_timeout(500)
    except Exception: pass
    p.locator("#authUsername").fill(user); p.locator("#authPassword").fill("Probe-Test-Password-123")
    p.locator("#authSubmit").click(); p.wait_for_timeout(2800)

TOOLS=["work.agents","work.activity","work.artifacts","knowledge.files",
       "create.documents","work.automations","create.media","create.design",
       "create.image","work.calendar","library.skills","settings.models"]

def open_tool(p,tool):
    p.locator("#tabAdd").click(); p.wait_for_timeout(650)
    item=p.locator(f'[data-tab-tool="{tool}"]')
    if item.count()==0:
        # may be under All features / already open tab
        try:
            p.locator("[data-picker-all]").click(); p.wait_for_timeout(400)
        except Exception: pass
    if p.locator(f'[data-tab-tool="{tool}"]').count()==0:
        print(tool,"not in picker"); p.keyboard.press("Escape"); p.wait_for_timeout(300); return False
    p.evaluate("(t)=>{document.querySelector(`[data-tab-tool=\"${t}\"]`)?.click();}",tool)
    p.wait_for_timeout(1700); return True

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix26scr","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block")
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page(); p.set_default_timeout(8000); errs=[]
        p.on("pageerror",lambda e:errs.append(str(e)[:140]))
        p.goto(furl,wait_until="domcontentloaded",timeout=60000); p.wait_for_timeout(1600)
        audit(p,"welcome",text=True); shot(p,"welcome"); focus_walk(p,"welcome",10)
        try:
            p.get_by_role("button",name="Begin").click(); p.wait_for_timeout(600)
            audit(p,"login",text=True); shot(p,"login"); focus_walk(p,"login",14)
            # wrong password error state
            p.locator("#authUsername").fill("fix26scr"); p.locator("#authPassword").fill("wrong-password-1")
            p.locator("#authSubmit").click(); p.wait_for_timeout(1600)
            audit(p,"login-error",text=True); shot(p,"login-error")
            print("login error aria:",p.evaluate(r"""()=>{const out=[];
              for(const e of document.querySelectorAll('#authOverlay [role=alert],#authOverlay [aria-live],#authOverlay .error,#authOverlay [class*=error]'))
                if(e.checkVisibility())out.push({id:e.id,cls:e.className,role:e.getAttribute('role'),live:e.getAttribute('aria-live'),text:e.innerText.trim().slice(0,90)});
              const u=document.querySelector('#authUsername'),pw=document.querySelector('#authPassword');
              return {alerts:out,active:document.activeElement.id,
                userInvalid:u.getAttribute('aria-invalid'),pwInvalid:pw.getAttribute('aria-invalid'),
                userDesc:u.getAttribute('aria-describedby'),pwDesc:pw.getAttribute('aria-describedby'),
                userAuto:u.autocomplete,pwAuto:pw.autocomplete};}"""))
        except Exception as e: print("auth err",str(e)[:200])
        login(p,furl); print("after login errs",errs)
        audit(p,"sidebar+tabs (chat empty)"); shot(p,"home")
        # tab picker keyboard
        try:
            p.locator("#tabAdd").click(); p.wait_for_timeout(700)
            audit(p,"tab-picker"); shot(p,"tab-picker"); focus_walk(p,"tab-picker",12)
            p.keyboard.press("Escape"); p.wait_for_timeout(400)
            print("picker esc active:",p.evaluate("()=>document.activeElement.id||document.activeElement.className"))
        except Exception as e: print("picker err",str(e)[:160])
        for tool in TOOLS:
            try:
                if open_tool(p,tool):
                    audit(p,f"tool {tool}",text=True); shot(p,"tool-"+tool.replace(".","-"))
            except Exception as e: print("tool err",tool,str(e)[:160])
        # settings
        try:
            p.locator("#profileSection").click(); p.wait_for_timeout(700)
            audit(p,"profile"); shot(p,"profile")
            p.locator("#preferencesBtn").click(); p.wait_for_timeout(1600)
            audit(p,"settings",text=True); shot(p,"settings"); focus_walk(p,"settings",18)
            p.keyboard.press("Escape"); p.wait_for_timeout(500)
            print("settings esc active:",p.evaluate("()=>document.activeElement.id||document.activeElement.className"))
        except Exception as e: print("settings err",str(e)[:200])
        print("desktop pageerrors",errs); c.close()
        # phone 390 + 320
        for w,h in [(390,844),(320,640)]:
            c=browser.new_context(viewport={"width":w,"height":h},service_workers="block",has_touch=True,is_mobile=True)
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p=c.new_page(); p.set_default_timeout(8000); errs=[]
            p.on("pageerror",lambda e:errs.append(str(e)[:140]))
            p.goto(furl,wait_until="domcontentloaded",timeout=60000); p.wait_for_timeout(1500)
            audit(p,f"phone{w} welcome"); shot(p,f"phone{w}-welcome")
            login(p,furl); audit(p,f"phone{w} home"); shot(p,f"phone{w}-home")
            for tool in ["create.documents","work.automations","create.media","knowledge.files","work.agents"]:
                try:
                    if open_tool(p,tool):
                        audit(p,f"phone{w} {tool}"); shot(p,f"phone{w}-"+tool.replace(".","-"))
                except Exception as e: print("phone tool err",tool,str(e)[:140])
            print(f"phone{w} pageerrors",errs); c.close()
        browser.close()

if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
