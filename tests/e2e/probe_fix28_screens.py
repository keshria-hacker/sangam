"""FIX28-C probe: deeper screens audit (CLS, focus, alignment, spacing,
pointer-only, live regions, reduced motion, text spacing, plain words).
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix28_screens.py
Env: F28_ONLY=tool,tool  F28_MODE=tools|chrome|motion|spacing|phone
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F28_SHOTS", "/dev/shm/sangam-fix28c/shots"))
SHOTS.mkdir(parents=True, exist_ok=True)

AUDIT = r"""() => {
 const vis=el=>{try{const r=el.getBoundingClientRect();
   return el.checkVisibility()&&r.width>0&&r.height>0
     &&!el.closest('[aria-hidden="true"],[inert],.sr-only')
     &&getComputedStyle(el).opacity!=='0';}catch(e){return false;}};
 const nm=el=>(el.getAttribute('aria-label')||el.innerText||el.value
   ||el.placeholder||el.title||'').trim().replace(/\s+/g,' ').slice(0,42);
 const root=document.querySelector('#toolViewBody')||document.body;
 const els=[...root.querySelectorAll(
   'button,input,select,textarea,a[href],summary,[role=button],[role=tab],[role=switch]')]
   .filter(e=>vis(e)&&!e.closest('svg'));
 const rows={}, tight=[], smallLabel=[], disabledNoWhy=[], caps=[], clickWord=[],
   dots=[], longBtn=[];
 for(const el of els){
   const r=el.getBoundingClientRect(), t=nm(el);
   const key=Math.round(r.y/6);
   (rows[key]=rows[key]||[]).push({el,t,x:r.x,y:r.y,w:r.width,h:r.height,
     right:r.right,bottom:r.bottom});
   const type=(el.getAttribute('type')||'').toLowerCase();
   if(['checkbox','radio'].includes(type)){
     const lab=el.closest('label')||(el.id&&document.querySelector(
       `label[for="${CSS.escape(el.id)}"]`));
     const lr=lab?lab.getBoundingClientRect():r;
     if(lr.height<40)smallLabel.push({t,h:Math.round(lr.height),
       w:Math.round(lr.width),box:Math.round(r.width)+'x'+Math.round(r.height)});
   }
   if(el.disabled&&!el.title&&!el.getAttribute('aria-describedby'))
     disabledNoWhy.push(t);
   if(el.tagName==='BUTTON'&&t.length>3&&t===t.toUpperCase()
      &&/[A-Z]{4}/.test(t))caps.push(t);
   if(/\bclick\b/i.test(t))clickWord.push(t);
   if(/\.\.\.$/.test(t))dots.push(t);
   if(el.tagName==='BUTTON'&&t.length>34)longBtn.push(t);
 }
 // same-row height mismatch + tight gaps (adjacent, overlapping y band)
 const mismatch=[];
 for(const row of Object.values(rows)){
   if(row.length<2)continue;
   const hs=[...new Set(row.map(d=>Math.round(d.h)))];
   if(hs.length>1&&Math.max(...hs)-Math.min(...hs)>=6
      &&row.every(d=>d.h>=28))
     mismatch.push({y:Math.round(row[0].y),hs,
       items:row.map(d=>d.t+' '+Math.round(d.h)).slice(0,6)});
   const s=[...row].sort((a,b)=>a.x-b.x);
   for(let i=1;i<s.length;i++){
     const gap=s[i].x-s[i-1].right;
     const yov=Math.min(s[i].bottom,s[i-1].bottom)-Math.max(s[i].y,s[i-1].y);
     if(gap>=-1&&gap<6&&yov>10&&s[i-1].w>20&&s[i].w>20)
       tight.push({a:s[i-1].t,b:s[i].t,gap:Math.round(gap*10)/10,
         y:Math.round(s[i].y)});
   }
 }
 // pointer-cursor non-interactive (mouse-only affordance)
 const pointerOnly=[];
 for(const el of root.querySelectorAll('div,span,li,td,p,img,section,article')){
   if(!vis(el)||el.closest('button,a,label,summary,[role=button]'))continue;
   if(getComputedStyle(el).cursor!=='pointer')continue;
   if(el.querySelector('button,a,input,select'))continue;
   const t=(el.innerText||el.alt||'').trim().replace(/\s+/g,' ').slice(0,40);
   pointerOnly.push({tag:el.tagName,
     cls:(el.className||'').toString().slice(0,36),t,
     tab:el.tabIndex,role:el.getAttribute('role')});
   if(pointerOnly.length>8)break;
 }
 const live=[...document.querySelectorAll('[aria-live],[role=status],[role=alert]')]
   .map(e=>({tag:e.tagName,id:e.id,cls:(e.className||'').toString().slice(0,30),
     live:e.getAttribute('aria-live'),role:e.getAttribute('role'),
     vis:vis(e),t:(e.innerText||'').trim().slice(0,40)}));
 const dialogs=[...document.querySelectorAll('dialog,[role=dialog],[role=alertdialog]')]
   .filter(vis).map(e=>({tag:e.tagName,id:e.id,
     modal:e.getAttribute('aria-modal'),
     label:e.getAttribute('aria-label')||e.getAttribute('aria-labelledby')}));
 const imgs=[...root.querySelectorAll('img')].filter(vis).map(e=>{
   const r=e.getBoundingClientRect();
   const nat=e.naturalWidth&&e.naturalHeight?e.naturalWidth/e.naturalHeight:0;
   const box=r.width/r.height;
   return {alt:e.alt.slice(0,30),w:Math.round(r.width),h:Math.round(r.height),
     distort:nat?Math.round(Math.abs(box-nat)/nat*100):0,
     fit:getComputedStyle(e).objectFit};}).filter(i=>i.distort>8&&i.fit==='fill');
 const svgFocus=[...root.querySelectorAll('svg[tabindex],svg[focusable="true"]')]
   .filter(vis).length;
 const titleOnly=els.filter(e=>!e.innerText?.trim()
   &&!e.getAttribute('aria-label')&&e.title).map(e=>e.title.slice(0,40));
 const statusText=[...root.querySelectorAll('*')].filter(e=>vis(e)
   &&/^(loading|saving|saved|error|failed|done)\b/i.test((e.innerText||'').trim())
   &&e.children.length===0&&!e.closest('[aria-live],[role=status],[role=alert]'))
   .map(e=>e.innerText.trim().slice(0,50)).slice(0,6);
 const smallSummary=els.filter(e=>e.tagName==='SUMMARY')
   .map(e=>({t:nm(e),h:Math.round(e.getBoundingClientRect().height),
     cls:(e.className||'').toString().slice(0,30)}))
   .filter(d=>d.h<40);
 return {title:document.title,lang:document.documentElement.lang,smallSummary,
   overflow:document.documentElement.scrollWidth-innerWidth,
   mismatch:mismatch.slice(0,5),tight:tight.slice(0,8),
   smallLabel:smallLabel.slice(0,8),pointerOnly,
   disabledNoWhy:disabledNoWhy.slice(0,8),caps:caps.slice(0,6),
   clickWord,dots,longBtn:longBtn.slice(0,6),
   live:live.slice(0,8),dialogs,imgs,svgFocus,titleOnly,statusText,
   cls:Math.round((window.__cls||0)*1000)/1000};
}"""

TOOLS=["create.data","create.design","create.diagrams","create.documents",
 "create.image","create.media","create.poster","create.studio","create.voice",
 "knowledge.files","knowledge.projects","knowledge.research",
 "library.extensions","library.mcp","library.reference","library.skills",
 "library.templates","settings.models","work.activity","work.agents",
 "work.artifacts","work.automations","work.calendar","work.code",
 "work.devqa","work.email","work.engineering","work.night","work.security",
 "work.workflows"]

def login(p,furl,user="fix28scr"):
    p.goto(furl,wait_until="domcontentloaded",timeout=60000)
    p.wait_for_timeout(1300)
    if p.locator("#messageInput").is_visible() and not p.locator("#authOverlay").is_visible():
        return
    try: p.get_by_role("button",name="Begin").click(); p.wait_for_timeout(500)
    except Exception: pass
    p.locator("#authUsername").fill(user)
    p.locator("#authPassword").fill("Probe-Test-Password-123")
    p.locator("#authSubmit").click(); p.wait_for_timeout(2600)

def open_tool(p,tool):
    p.locator("#tabAdd").click(); p.wait_for_timeout(550)
    if p.locator(f'[data-tab-tool="{tool}"]').count()==0:
        try: p.locator("[data-picker-all]").click(); p.wait_for_timeout(400)
        except Exception: pass
    if p.locator(f'[data-tab-tool="{tool}"]').count()==0:
        print(tool,"NOT IN PICKER"); p.keyboard.press("Escape")
        p.wait_for_timeout(300); return False
    p.evaluate("(t)=>{document.querySelector(`[data-tab-tool=\"${t}\"]`)?.click();}",tool)
    p.wait_for_timeout(1700); return True

def show(label,r):
    keep={k:v for k,v in r.items()
          if v not in ([],0,None,"") and k not in ("live","lang")}
    print(f"\n== {label} {json.dumps(keep)}")

def focus_walk(p,label,n=14):
    """Tab from body; report stops with no visible focus indicator."""
    p.evaluate("()=>{document.activeElement?.blur();}")
    stops=[]
    for _ in range(n):
        p.keyboard.press("Tab"); p.wait_for_timeout(90)
        stops.append(p.evaluate(r"""()=>{
          const el=document.activeElement;
          if(!el||el===document.body)return {body:true};
          const s=getComputedStyle(el),r=el.getBoundingClientRect();
          return {tag:el.tagName,id:el.id,
            t:(el.getAttribute('aria-label')||el.innerText||el.placeholder||'')
              .trim().replace(/\s+/g,' ').slice(0,36),
            outline:s.outlineStyle+' '+s.outlineWidth,
            shadow:s.boxShadow.slice(0,40),
            border:s.borderTopColor,bg:s.backgroundColor,
            x:Math.round(r.x),y:Math.round(r.y),
            offscreen:r.bottom<0||r.top>innerHeight||r.right<0||r.left>innerWidth};
        }"""))
    print(f"  focus {label}: {json.dumps(stops)}")

def run(furl,burl):
    base.api(burl,"/api/auth/register",
             {"username":"fix28scr","password":"Probe-Test-Password-123"})
    mode=os.environ.get("F28_MODE","tools")
    only=os.environ.get("F28_ONLY","")
    tools=[t for t in TOOLS if not only or t in only.split(",")]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        def ctx(w=1440,h=900,**kw):
            c=browser.new_context(viewport={"width":w,"height":h},
                                  service_workers="block",**kw)
            c.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            c.add_init_script(base.CLS_INIT)
            return c
        if mode=="chrome":
            c=ctx(); p=c.new_page(); p.set_default_timeout(8000); errs=[]
            p.on("pageerror",lambda e:errs.append(str(e)[:140]))
            p.goto(furl,wait_until="domcontentloaded"); p.wait_for_timeout(1600)
            print("WELCOME",json.dumps(p.evaluate(AUDIT)))
            print("welcome heads/buttons",p.evaluate(r"""()=>({
              heads:[...document.querySelectorAll('h1,h2,h3')].filter(e=>e.checkVisibility())
                .map(e=>e.tagName+':'+e.innerText.trim().slice(0,50)),
              btns:[...document.querySelectorAll('button,a[href]')].filter(e=>e.checkVisibility())
                .map(e=>{const r=e.getBoundingClientRect();
                  return (e.innerText||e.getAttribute('aria-label')||'').trim().slice(0,30)
                    +' '+Math.round(r.width)+'x'+Math.round(r.height);}),
              skip:[...document.querySelectorAll('.skip-link')].map(e=>({
                inert:e.hasAttribute('inert'),href:e.getAttribute('href'),
                vis:e.checkVisibility()})),
              cls:window.__cls})"""))
            focus_walk(p,"welcome",8)
            try: p.get_by_role("button",name="Begin").click(); p.wait_for_timeout(600)
            except Exception as e: print("begin err",e)
            print("LOGIN",json.dumps(p.evaluate(AUDIT)))
            print("auth fields",p.evaluate(r"""()=>[...document.querySelectorAll(
              '#authOverlay input,#authOverlay button,#authOverlay a')].map(e=>({
              tag:e.tagName,id:e.id,type:e.getAttribute('type'),
              autocomplete:e.getAttribute('autocomplete'),name:e.getAttribute('name'),
              required:e.required,ariaReq:e.getAttribute('aria-required'),
              invalid:e.getAttribute('aria-invalid'),
              describedby:e.getAttribute('aria-describedby'),
              t:(e.innerText||e.placeholder||'').trim().slice(0,30),
              h:Math.round(e.getBoundingClientRect().height)}))"""))
            # failed login: error association + plain words + focus
            p.locator("#authUsername").fill("fix28scr")
            p.locator("#authPassword").fill("wrong-password-xyz")
            p.locator("#authSubmit").click(); p.wait_for_timeout(1500)
            print("LOGIN-FAIL",p.evaluate(r"""()=>({
              active:document.activeElement.id||document.activeElement.tagName,
              err:[...document.querySelectorAll('#authOverlay [role=alert],#authOverlay .error,#authError')]
                .map(e=>({id:e.id,role:e.getAttribute('role'),
                  live:e.getAttribute('aria-live'),vis:e.checkVisibility(),
                  t:e.innerText.trim().slice(0,120)})),
              invalid:[...document.querySelectorAll('#authOverlay input')]
                .map(e=>e.id+':'+e.getAttribute('aria-invalid')+':'
                  +e.getAttribute('aria-describedby'))})"""))
            p.screenshot(path=str(SHOTS/"login-fail.png"))
            login(p,furl); print("after login errs",errs)
            print("CHAT-SHELL",json.dumps(p.evaluate(AUDIT)))
            print("shell buttons",p.evaluate(r"""()=>[...document.querySelectorAll(
              'button')].filter(e=>e.checkVisibility()).map(e=>{
              const r=e.getBoundingClientRect();
              return (e.id||'')+' '+(e.getAttribute('aria-label')||e.innerText||'')
                .trim().replace(/\s+/g,' ').slice(0,34)+' '
                +Math.round(r.width)+'x'+Math.round(r.height)
                +' @'+Math.round(r.x)+','+Math.round(r.y);}).slice(0,40)"""))
            focus_walk(p,"chat-shell",16)
            # picker keyboard: open, type, arrows, escape focus return
            p.locator("#tabAdd").click(); p.wait_for_timeout(700)
            print("PICKER",json.dumps(p.evaluate(AUDIT)))
            print("picker active",p.evaluate(
                "()=>document.activeElement.id||document.activeElement.className"))
            p.keyboard.press("ArrowDown"); p.wait_for_timeout(250)
            print("picker after ArrowDown active",p.evaluate(
                "()=>document.activeElement.id||(document.activeElement.innerText||'').slice(0,40)"))
            p.keyboard.press("Escape"); p.wait_for_timeout(400)
            print("picker after Escape active",p.evaluate(
                "()=>document.activeElement.id||document.activeElement.tagName"),
                "picker vis",p.evaluate(
                "()=>!!document.querySelector('[data-tab-tool]')?.checkVisibility()"))
            c.close()
        elif mode=="motion":
            c=ctx(reduced_motion="reduce"); p=c.new_page()
            p.set_default_timeout(8000)
            p.goto(furl,wait_until="domcontentloaded"); p.wait_for_timeout(1200)
            print("RM welcome anims",p.evaluate(r"""()=>document.getAnimations()
              .filter(a=>a.playState==='running').map(a=>({
                name:a.animationName||a.effect?.target?.className?.toString().slice(0,40),
                dur:a.effect?.getTiming?.().duration,
                iter:a.effect?.getTiming?.().iterations})).slice(0,20)"""))
            login(p,furl)
            for tool in tools[:8]:
                if open_tool(p,tool):
                    print("RM",tool,p.evaluate(r"""()=>document.getAnimations()
                      .filter(a=>a.playState==='running').length"""),
                      p.evaluate(r"""()=>document.getAnimations()
                      .filter(a=>a.playState==='running').map(a=>
                        (a.animationName||'')+' '+(a.effect?.getTiming?.().duration)
                        +'x'+(a.effect?.getTiming?.().iterations)).slice(0,10)"""))
            c.close()
        elif mode=="spacing":
            c=ctx(); p=c.new_page(); p.set_default_timeout(8000)
            login(p,furl)
            for tool in tools:
                if not open_tool(p,tool): continue
                p.add_style_tag(content="""* { line-height:1.5 !important;
                  letter-spacing:.12em !important; word-spacing:.16em !important; }
                  p { margin-bottom:2em !important; }""")
                p.wait_for_timeout(350)
                r=p.evaluate(AUDIT)
                clip=p.evaluate(r"""()=>{
                  const root=document.querySelector('#toolViewBody');
                  const out=[];
                  for(const el of root.querySelectorAll('button,label,h3,h4,p,li')){
                    if(!el.checkVisibility())continue;
                    const s=getComputedStyle(el);
                    if(el.scrollHeight>el.clientHeight+4
                       &&['hidden','clip'].includes(s.overflowY))
                      out.push((el.innerText||'').trim().slice(0,40)
                        +' sh'+el.scrollHeight+'/ch'+el.clientHeight);
                  } return out.slice(0,8);}""")
                print(f"SPACING {tool} overflow={r['overflow']} clip={clip}")
                p.reload(wait_until="domcontentloaded"); p.wait_for_timeout(1500)
                login(p,furl)
            c.close()
        elif mode=="phone":
            c=ctx(390,844,has_touch=True,is_mobile=True); p=c.new_page()
            p.set_default_timeout(8000); login(p,furl)
            for tool in tools:
                try:
                    if open_tool(p,tool):
                        r=p.evaluate(AUDIT); show("PHONE "+tool,r)
                except Exception as e: print("phone err",tool,str(e)[:140])
            c.close()

        elif mode=="deep":
            c=ctx(); p=c.new_page(); p.set_default_timeout(8000); errs=[]
            p.on("pageerror",lambda e:errs.append(str(e)[:140]))
            login(p,furl)
            # geometry per tool: subnav/first heading/content edge/primary
            for tool in tools:
                if not open_tool(p,tool): continue
                g=p.evaluate(r"""()=>{
                  const root=document.querySelector('#toolViewBody');
                  const vis=e=>e&&e.checkVisibility()&&e.getBoundingClientRect().width>0;
                  const box=e=>{if(!vis(e))return null;const r=e.getBoundingClientRect();
                    return {x:Math.round(r.x),y:Math.round(r.y),
                      w:Math.round(r.width),h:Math.round(r.height),
                      t:(e.innerText||e.getAttribute('aria-label')||'').trim()
                        .replace(/\s+/g,' ').slice(0,34)};};
                  const subs=[...root.querySelectorAll('button')].filter(e=>vis(e)
                    &&/sub|segment|chip/.test(e.className||''));
                  const heads=[...root.querySelectorAll('h1,h2,h3')].filter(vis);
                  const prim=[...root.querySelectorAll('.btn-primary')].filter(vis);
                  const checks=[...root.querySelectorAll(
                    'input[type=checkbox],input[type=radio]')].filter(vis).map(e=>{
                    const lab=e.closest('label');const r=(lab||e).getBoundingClientRect();
                    return Math.round(r.height);});
                  return {subnav:box(subs[0]),subn:subs.length,
                    head:heads[0]?{tag:heads[0].tagName,...box(heads[0])}:null,
                    heads:heads.slice(0,4).map(e=>e.tagName+':'
                      +e.innerText.trim().slice(0,30)),
                    primaries:prim.map(box).slice(0,4),
                    checkLabelH:[...new Set(checks)].sort((a,b)=>a-b),
                    rootBox:box(root)};}""")
                print("GEOM",tool,json.dumps(g))
            # profile popup keyboard + geometry
            p.locator("#profileSection").click(); p.wait_for_timeout(700)
            print("PROFILE",json.dumps(p.evaluate(AUDIT)))
            print("profile active/items",p.evaluate(r"""()=>({
              active:document.activeElement.id||document.activeElement.tagName,
              expanded:document.querySelector('#profileSection')
                .getAttribute('aria-expanded'),
              items:[...document.querySelectorAll('#profilePopup button,#profilePopup a')]
                .filter(e=>e.checkVisibility()).map(e=>{const r=e.getBoundingClientRect();
                  return (e.innerText||'').trim().replace(/\s+/g,' ').slice(0,36)
                    +' '+Math.round(r.width)+'x'+Math.round(r.height)
                    +' @'+Math.round(r.x)+','+Math.round(r.y);})})"""))
            focus_walk(p,"profile",10)
            p.keyboard.press("Escape"); p.wait_for_timeout(400)
            print("profile after Escape active/vis",p.evaluate(
              "()=>[document.activeElement.id,document.querySelector('#profilePopup').checkVisibility()]"))
            # notifications: find opener
            print("notif openers",p.evaluate(r"""()=>[...document.querySelectorAll('button')]
              .filter(e=>/notif/i.test((e.getAttribute('aria-label')||'')+e.id))
              .map(e=>e.id+' '+(e.getAttribute('aria-label')||'')+' vis='+e.checkVisibility())"""))
            # model dropdown state (chat tab first)
            p.evaluate("()=>document.querySelector('[data-tab-id]')?.click()")
            p.wait_for_timeout(600)
            print("model menu state",p.evaluate(r"""()=>{
              const d=document.querySelector('#modelDropdown');
              if(!d)return null;const r=d.getBoundingClientRect(),s=getComputedStyle(d);
              return {cls:d.className,display:s.display,visibility:s.visibility,
                opacity:s.opacity,w:Math.round(r.width),h:Math.round(r.height),
                checkVis:d.checkVisibility(),ariaHidden:d.getAttribute('aria-hidden'),
                inert:d.hasAttribute('inert')};}"""))
            print("toast",p.evaluate(r"""()=>[...document.querySelectorAll(
              '#toastContainer > *')].map(e=>({t:e.innerText.trim().slice(0,80),
              role:e.getAttribute('role'),
              btns:[...e.querySelectorAll('button')].map(b=>{
                const r=b.getBoundingClientRect();
                return (b.getAttribute('aria-label')||b.innerText)+' '
                  +Math.round(r.width)+'x'+Math.round(r.height);})}))"""))
            print("deep errs",errs); c.close()

        elif mode=="heights":
            c=ctx(); p=c.new_page(); p.set_default_timeout(8000)
            login(p,furl)
            for tool in tools:
                if not open_tool(p,tool): continue
                p.wait_for_timeout(2500)
                print("HEIGHTS",tool,p.evaluate(r"""()=>{
                  const root=document.querySelector('#toolViewBody');
                  const out={};
                  for(const e of root.querySelectorAll('[id]')){
                    const r=e.getBoundingClientRect();
                    if(r.height>30&&r.width>300&&e.children.length)
                      out[e.id]=Math.round(r.height);
                  }
                  return {cls:Math.round((window.__cls||0)*1000)/1000,
                    scrollH:root.scrollHeight,ids:out};}"""))
            c.close()
        else:
            c=ctx(); p=c.new_page(); p.set_default_timeout(8000); errs=[]
            p.on("pageerror",lambda e:errs.append(str(e)[:140]))
            login(p,furl); print("login errs",errs)
            for tool in tools:
                try:
                    before=p.evaluate("()=>window.__cls||0")
                    if open_tool(p,tool):
                        r=p.evaluate(AUDIT)
                        r["clsDelta"]=round(r.pop("cls")-before,3)
                        show(tool,r)
                except Exception as e: print("tool err",tool,str(e)[:160])
            print("pageerrors",errs); c.close()
        browser.close()

if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
