"""FIX27-C probe: ALL 30 tab tools, light+dark, contrast/aria/layout/content.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix27_screens.py
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F27_SHOTS", "/dev/shm/sangam-fix27c/shots"))
SHOTS.mkdir(parents=True, exist_ok=True)

AUDIT = r"""() => {
 const vis=el=>{try{const r=el.getBoundingClientRect();
   return el.checkVisibility()&&r.width>0&&r.height>0&&!el.closest('[aria-hidden="true"],[inert],.sr-only')
     &&getComputedStyle(el).opacity!=='0';}catch(e){return false;}};
 const name=el=>{let n=(el.getAttribute('aria-label')||'').trim();
   if(!n){const lb=el.getAttribute('aria-labelledby');
     if(lb)n=lb.split(/\s+/).map(i=>document.getElementById(i)?.innerText||'').join(' ').trim();}
   if(!n&&el.id){const l=document.querySelector(`label[for="${CSS.escape(el.id)}"]`); if(l)n=l.innerText.trim();}
   if(!n){const l=el.closest('label'); if(l)n=l.innerText.trim();}
   if(!n)n=(el.innerText||el.value||el.title||el.placeholder||'').trim();
   return n.replace(/\s+/g,' ').slice(0,48);};
 const rgb=s=>{const m=(s||'').match(/[\d.]+/g);return m?m.slice(0,4).map(Number):null;};
 const lum=c=>{const f=v=>{v/=255;return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4);};
   return 0.2126*f(c[0])+0.7152*f(c[1])+0.0722*f(c[2]);};
 const effBg=el=>{let e=el;while(e){const b=rgb(getComputedStyle(e).backgroundColor);
   if(b&&(b.length<4||b[3]>0.95))return b; e=e.parentElement;}return [255,255,255];};
 const ratio=(fg,bg)=>{const a=lum(fg),b=lum(bg);
   return Math.round(((Math.max(a,b)+.05)/(Math.min(a,b)+.05))*100)/100;};
 const under=[],unnamed=[],aria=[],phlow=[],trunc=[],posTab=[],badlink=[],
   nolabel=[],offright=[],primaries=[],btns=[];
 for(const el of document.querySelectorAll('button,input,select,textarea,a[href],[role=button],[role=tab],[role=menuitem],[role=switch],[role=checkbox]')){
   if(!vis(el)||el.closest('svg'))continue;
   const r=el.getBoundingClientRect(),st=getComputedStyle(el),nm=name(el);
   const type=(el.getAttribute('type')||'').toLowerCase();
   const d={id:el.id,cls:(el.className||'').toString().slice(0,34),text:nm,
     x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height)};
   btns.push({el,d});
   if(!['checkbox','radio','range','hidden','file','color'].includes(type)
      &&(r.height<40||r.width<24)&&!el.closest('#composer'))under.push(d);
   if(!nm&&type!=='hidden')unnamed.push(d);
   if(el.scrollWidth>el.clientWidth+2&&['hidden','clip'].includes(st.overflowX)&&nm&&!el.title)
     trunc.push({...d,sw:el.scrollWidth,cw:el.clientWidth});
   const role=el.getAttribute('role');
   if(role==='tab'&&!el.hasAttribute('aria-selected'))aria.push({...d,why:'tab no selected'});
   if(role==='switch'&&!el.hasAttribute('aria-checked'))aria.push({...d,why:'switch no checked'});
   if(el.hasAttribute('aria-haspopup')&&!el.hasAttribute('aria-expanded'))
     aria.push({...d,why:'haspopup no expanded'});
   for(const a of ['aria-controls','aria-describedby','aria-labelledby']){
     const v=el.getAttribute(a); if(!v)continue;
     for(const i of v.split(/\s+/)) if(i&&!document.getElementById(i))
       aria.push({...d,why:a+' missing '+i});}
   if(el.tabIndex>0)posTab.push({...d,tabIndex:el.tabIndex});
   if(el.tagName==='A'&&['#','javascript:void(0)',''].includes((el.getAttribute('href')||'').trim()))
     badlink.push(d);
   if(el.placeholder){const pc=rgb(getComputedStyle(el,'::placeholder').color);
     if(pc){const rr=ratio(pc,effBg(el)); if(rr<4.5)phlow.push({...d,ph:el.placeholder.slice(0,34),ratio:rr});}}
   if(['INPUT','SELECT','TEXTAREA'].includes(el.tagName)&&type!=='hidden'&&!nm)nolabel.push(d);
   if(r.right>innerWidth+2)offright.push({...d,right:Math.round(r.right)});
   if(/primary/.test(el.className||'')&&!el.disabled)primaries.push(d);
 }
 // overlapping interactive (not ancestor-related), >25% of smaller
 const overlap=[];
 for(let i=0;i<btns.length;i++)for(let j=i+1;j<btns.length;j++){
   const a=btns[i],b=btns[j];
   if(a.el.contains(b.el)||b.el.contains(a.el))continue;
   const ra=a.el.getBoundingClientRect(),rb=b.el.getBoundingClientRect();
   const ox=Math.min(ra.right,rb.right)-Math.max(ra.x,rb.x);
   const oy=Math.min(ra.bottom,rb.bottom)-Math.max(ra.y,rb.y);
   if(ox>4&&oy>4&&(ox*oy)>0.25*Math.min(ra.width*ra.height,rb.width*rb.height))
     overlap.push({a:a.d,b:b.d,ox:Math.round(ox),oy:Math.round(oy)});}
 // text contrast + tiny text on leaf-ish elements in tool view / main
 const lowc=[],tiny=[];const seenC=new Set();
 const root=document.querySelector('#toolViewBody')||document.body;
 for(const el of root.querySelectorAll('p,span,small,li,td,th,label,h1,h2,h3,h4,button,a,div')){
   if(!vis(el))continue;
   const own=[...el.childNodes].some(n=>n.nodeType===3&&n.textContent.trim());
   if(!own)continue;
   const st=getComputedStyle(el),fs=parseFloat(st.fontSize);
   const t=el.innerText.trim().replace(/\s+/g,' ').slice(0,44); if(!t)continue;
   if(fs<11)tiny.push({cls:(el.className||'').toString().slice(0,30),fs,text:t});
   const fg=rgb(st.color); if(!fg)continue;
   const rr=ratio(fg,effBg(el));
   const large=fs>=24||(fs>=18.66&&parseInt(st.fontWeight)>=700);
   const need=large?3:4.5;
   if(rr<need){const k=st.color+'|'+t;
     if(!seenC.has(k)){seenC.add(k);
       lowc.push({cls:(el.className||'').toString().slice(0,30),fs,ratio:rr,need,color:st.color,text:t});}}
 }
 const ids={};for(const el of document.querySelectorAll('[id]'))ids[el.id]=(ids[el.id]||0)+1;
 const dupIds=Object.entries(ids).filter(([k,v])=>v>1).map(([k,v])=>k+' x'+v);
 const heads=[...document.querySelectorAll('h1,h2,h3,h4,h5,h6')].filter(vis)
   .map(e=>e.tagName+':'+e.innerText.trim().replace(/\s+/g,' ').slice(0,42));
 let skip=[];let prev=0;
 for(const h of heads){const lv=+h[1];if(prev&&lv>prev+1)skip.push(prev+'->'+h);prev=lv;}
 const imgs=[...document.querySelectorAll('img')].filter(vis)
   .filter(e=>!e.hasAttribute('alt')).map(e=>e.src.slice(-50));
 const bodyText=(root.innerText||'');
 const jargon=[...new Set((bodyText.match(/\b(SANGAM_[A-Z_]+|undefined|NaN|\[object Object\]|TODO|FIXME|lorem ipsum|localhost:\d+|Traceback|stack trace|webhook|payload|endpoint|embedding|vector store|RAG|cron|MCP server|API key|base URL|JSON|backend|frontend)\b/gi)||[]))];
 const dupname={};
 for(const {el,d} of btns)if(el.tagName==='BUTTON'&&d.text)dupname[d.text]=(dupname[d.text]||0)+1;
 return {theme:document.documentElement.dataset.theme,
   overflow:document.documentElement.scrollWidth-innerWidth,
   under:under.slice(0,18),undern:under.length,unnamed:unnamed.slice(0,10),
   aria:aria.slice(0,12),phlow:phlow.slice(0,8),trunc:trunc.slice(0,10),
   posTab:posTab.slice(0,6),badlink:badlink.slice(0,6),nolabel:nolabel.slice(0,8),
   offright:offright.slice(0,8),overlap:overlap.slice(0,8),
   lowc:lowc.slice(0,14),tiny:tiny.slice(0,10),dupIds:dupIds.slice(0,10),
   heads:heads.slice(0,16),hskip:skip,imgsNoAlt:imgs.slice(0,6),jargon,
   primaries:primaries.slice(0,8),primaryn:primaries.length,
   dupButtons:Object.entries(dupname).filter(([k,v])=>v>2).map(([k,v])=>k+' x'+v).slice(0,10)};
}"""

TEXT = r"""() => {
 const vis=el=>{try{const r=el.getBoundingClientRect();
   return el.checkVisibility()&&r.width>0&&r.height>0;}catch(e){return false;}};
 const root=document.querySelector('#toolViewBody')||document.body;
 const lines=[];
 for(const el of root.querySelectorAll('h1,h2,h3,h4,p,button,label,small,li')){
   if(!vis(el))continue;
   const t=(el.innerText||'').trim().replace(/\s+/g,' ');
   if(!t||t.length>170)continue;
   const r=el.getBoundingClientRect();
   lines.push(el.tagName+'@'+Math.round(r.x)+','+Math.round(r.y)+' '
     +Math.round(r.width)+'x'+Math.round(r.height)+' '+t.slice(0,115));
 }
 return [...new Set(lines)].slice(0,55);
}"""

def audit(p,label,text=False):
    try:
        r=p.evaluate(AUDIT)
        keep={k:v for k,v in r.items() if v not in ([],0,None)}
        print(f"\n== {label} {json.dumps(keep)}")
        if text:
            for line in p.evaluate(TEXT): print("   |",line)
    except Exception as e: print(label,"audit err",str(e)[:200])

def login(p,furl,user="fix27scr"):
    p.goto(furl,wait_until="domcontentloaded",timeout=60000); p.wait_for_timeout(1300)
    if p.locator("#messageInput").is_visible() and not p.locator("#authOverlay").is_visible():
        return
    try: p.get_by_role("button",name="Begin").click(); p.wait_for_timeout(500)
    except Exception: pass
    p.locator("#authUsername").fill(user); p.locator("#authPassword").fill("Probe-Test-Password-123")
    p.locator("#authSubmit").click(); p.wait_for_timeout(2600)

TOOLS=["create.data","create.design","create.diagrams","create.documents",
 "create.image","create.media","create.poster","create.studio","create.voice",
 "knowledge.files","knowledge.projects","knowledge.research",
 "library.extensions","library.mcp","library.reference","library.skills",
 "library.templates","settings.models","work.activity","work.agents",
 "work.artifacts","work.automations","work.calendar","work.code",
 "work.devqa","work.email","work.engineering","work.night","work.security",
 "work.workflows"]

def open_tool(p,tool):
    p.locator("#tabAdd").click(); p.wait_for_timeout(600)
    if p.locator(f'[data-tab-tool="{tool}"]').count()==0:
        try: p.locator("[data-picker-all]").click(); p.wait_for_timeout(400)
        except Exception: pass
    if p.locator(f'[data-tab-tool="{tool}"]').count()==0:
        print(tool,"NOT IN PICKER"); p.keyboard.press("Escape"); p.wait_for_timeout(300); return False
    p.evaluate("(t)=>{document.querySelector(`[data-tab-tool=\"${t}\"]`)?.click();}",tool)
    p.wait_for_timeout(1600); return True

def substrips(p,label):
    """List sub-nav buttons inside tool view; click each, audit briefly."""
    subs=p.evaluate(r"""()=>{
      const root=document.querySelector('#toolViewBody'); if(!root)return [];
      const out=[];
      for(const el of root.querySelectorAll('button')){
        const r=el.getBoundingClientRect();
        if(!el.checkVisibility()||!r.width)continue;
        const cls=(el.className||'').toString();
        if(/sub|segment|chip|tab|nav/.test(cls)&&r.y<340)
          out.push({cls:cls.slice(0,40),text:(el.innerText||'').trim().slice(0,30),
            y:Math.round(r.y),h:Math.round(r.height),
            pressed:el.getAttribute('aria-pressed'),selected:el.getAttribute('aria-selected'),
            current:el.getAttribute('aria-current')});
      } return out.slice(0,24);}""")
    if subs: print(f"  substrip {label}: {json.dumps(subs)}")
    return subs

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix27scr","password":"Probe-Test-Password-123"})
    only=os.environ.get("F27_ONLY","")
    tools=[t for t in TOOLS if not only or t in only.split(",")]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block")
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page(); p.set_default_timeout(8000); errs=[]
        p.on("pageerror",lambda e:errs.append(str(e)[:140]))
        login(p,furl); print("login errs",errs)
        for tool in tools:
            try:
                if open_tool(p,tool):
                    audit(p,f"tool {tool}",text=True)
                    substrips(p,tool)
                    p.screenshot(path=str(SHOTS/("tool-"+tool.replace(".","-")+".png")))
            except Exception as e: print("tool err",tool,str(e)[:180])
        # dark theme re-audit a spread
        try:
            p.evaluate("()=>document.querySelector('[data-theme-toggle]')?.click()"); p.wait_for_timeout(700)
            print("theme now",p.evaluate("()=>document.documentElement.dataset.theme"))
            for tool in tools:
                try:
                    if open_tool(p,tool): audit(p,f"DARK {tool}")
                except Exception as e: print("dark err",tool,str(e)[:140])
        except Exception as e: print("theme err",str(e)[:160])
        print("desktop pageerrors",errs); c.close()
        # phone: remaining tools not covered round26 + dark
        c=browser.new_context(viewport={"width":390,"height":844},service_workers="block",
                              has_touch=True,is_mobile=True)
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page(); p.set_default_timeout(8000); errs=[]
        p.on("pageerror",lambda e:errs.append(str(e)[:140]))
        login(p,furl)
        for tool in tools:
            try:
                if open_tool(p,tool):
                    r=p.evaluate(AUDIT)
                    r["under44"]=[u for u in r.pop("under") if u["h"]<44]
                    keep={k:v for k,v in r.items() if v not in ([],0,None)}
                    print(f"\n== PHONE {tool} {json.dumps(keep)}")
            except Exception as e: print("phone err",tool,str(e)[:140])
        print("phone pageerrors",errs); c.close()
        browser.close()

if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
