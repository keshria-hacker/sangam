"""FIX29-C probe: new angles — contrast, broken ARIA refs, dup ids,
placeholder-only labels, truncation w/o title, overlap, tiny text,
tabindex>0, heading order, form button types, 200% zoom, seeded lists.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix29_screens.py
Env: F29_MODE=tools|zoom|seed|chrome  F29_ONLY=tool,tool
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F29_SHOTS", "/dev/shm/s29c/shots"))
SHOTS.mkdir(parents=True, exist_ok=True)

AUDIT = r"""() => {
 const vis=el=>{try{const r=el.getBoundingClientRect();
   return el.checkVisibility()&&r.width>0&&r.height>0
     &&!el.closest('[aria-hidden="true"],[inert],.sr-only')
     &&getComputedStyle(el).opacity!=='0';}catch(e){return false;}};
 const nm=el=>(el.getAttribute('aria-label')||el.innerText||el.value
   ||el.placeholder||el.title||'').trim().replace(/\s+/g,' ').slice(0,42);
 const root=document.querySelector('#toolViewBody')||document.body;
 // duplicate ids (whole doc)
 const ids={},dupIds=[];
 for(const e of document.querySelectorAll('[id]')){
   if(ids[e.id]&&vis(e))dupIds.push(e.id); ids[e.id]=1;}
 // broken aria refs + label-for
 const brokenRef=[];
 for(const e of root.querySelectorAll('[aria-labelledby],[aria-describedby],[aria-controls]')){
   if(!vis(e))continue;
   for(const a of ['aria-labelledby','aria-describedby','aria-controls']){
     const v=e.getAttribute(a); if(!v)continue;
     for(const id of v.split(/\s+/)) if(id&&!document.getElementById(id))
       brokenRef.push(nm(e)+' '+a+'->'+id);
   }}
 for(const e of root.querySelectorAll('label[for]')){
   if(vis(e)&&!document.getElementById(e.getAttribute('for')))
     brokenRef.push('label for='+e.getAttribute('for')+' '+(e.innerText||'').trim().slice(0,30));}
 // placeholder-only / unlabelled inputs
 const noLabel=[],phOnly=[];
 for(const e of root.querySelectorAll('input,select,textarea')){
   if(!vis(e))continue;
   const type=(e.getAttribute('type')||'').toLowerCase();
   if(['hidden','checkbox','radio','file','range','color'].includes(type))continue;
   const lab=e.closest('label')||(e.id&&document.querySelector(
     `label[for="${CSS.escape(e.id)}"]`));
   const aria=e.getAttribute('aria-label')||e.getAttribute('aria-labelledby');
   if(!lab&&!aria){ (e.placeholder?phOnly:noLabel).push(
     (e.placeholder||e.id||type||e.tagName).slice(0,40)); }
 }
 // tabindex > 0
 const tabPos=[...root.querySelectorAll('[tabindex]')].filter(vis)
   .filter(e=>e.tabIndex>0).map(e=>nm(e)+' ti='+e.tabIndex);
 // heading order
 const heads=[...root.querySelectorAll('h1,h2,h3,h4,h5,h6')].filter(vis)
   .map(e=>({lv:+e.tagName[1],t:e.innerText.trim().slice(0,34)}));
 const headSkip=[];
 for(let i=1;i<heads.length;i++)
   if(heads[i].lv>heads[i-1].lv+1)headSkip.push(heads[i-1].lv+'->'+heads[i].lv+' '+heads[i].t);
 const h1s=heads.filter(h=>h.lv===1).length;
 // truncated text without title/aria (ellipsis or hidden overflow, scroll>client)
 const trunc=[];
 for(const e of root.querySelectorAll('button,a,span,div,p,li,td,h3,h4,label')){
   if(!vis(e)||e.children.length>2)continue;
   const s=getComputedStyle(e);
   if(e.scrollWidth>e.clientWidth+3&&['hidden','clip'].includes(s.overflowX)
      &&!e.title&&!e.getAttribute('aria-label')){
     const t=(e.innerText||'').trim().replace(/\s+/g,' ');
     if(t.length>4)trunc.push(t.slice(0,44)+' sw'+e.scrollWidth+'/cw'+e.clientWidth);
     if(trunc.length>7)break;
   }}
 // tiny text + tight line-height (leaf text nodes)
 const tiny=[],tightLH=[];
 for(const e of root.querySelectorAll('p,span,li,td,label,button,a,small,div')){
   if(!vis(e)||e.children.length)continue;
   const t=(e.innerText||'').trim(); if(t.length<3)continue;
   const s=getComputedStyle(e),fs=parseFloat(s.fontSize);
   if(fs<11.5)tiny.push(t.slice(0,34)+' '+fs+'px');
   const lh=parseFloat(s.lineHeight);
   if(lh&&fs>=12&&lh/fs<1.15&&t.length>40)tightLH.push(t.slice(0,34)+' lh'+(lh/fs).toFixed(2));
   if(tiny.length>7&&tightLH.length>5)break;
 }
 // contrast: leaf text vs effective bg (walk up for non-transparent)
 const lum=c=>{const f=v=>{v/=255;return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4);};
   return 0.2126*f(c[0])+0.7152*f(c[1])+0.0722*f(c[2]);};
 const parse=s=>{const m=s.match(/rgba?\(([^)]+)\)/);if(!m)return null;
   const p=m[1].split(',').map(Number);return {c:p,a:p.length>3?p[3]:1};};
 const effBg=e=>{let n=e;while(n){const b=parse(getComputedStyle(n).backgroundColor);
   if(b&&b.a>0.85)return b.c;n=n.parentElement;}return [255,255,255];};
 const lowContrast=[];
 for(const e of root.querySelectorAll('p,span,li,td,label,button,a,small,h3,h4,div')){
   if(!vis(e)||e.children.length)continue;
   const t=(e.innerText||'').trim(); if(t.length<3)continue;
   const s=getComputedStyle(e),fg=parse(s.color); if(!fg)continue;
   const bg=effBg(e),L1=lum(fg.c),L2=lum(bg);
   const ratio=(Math.max(L1,L2)+0.05)/(Math.min(L1,L2)+0.05);
   const fs=parseFloat(s.fontSize),bold=+s.fontWeight>=700;
   const need=(fs>=24||(fs>=18.66&&bold))?3:4.5;
   if(ratio<need)lowContrast.push({t:t.slice(0,36),ratio:Math.round(ratio*100)/100,
     fs,fg:s.color,bg:'rgb('+bg.join(',')+')',
     dis:!!e.closest('[disabled],[aria-disabled="true"]')});
   if(lowContrast.length>10)break;
 }
 // overlapping interactive elements
 const els=[...root.querySelectorAll(
   'button,input,select,textarea,a[href],summary,[role=button],[role=tab]')]
   .filter(e=>vis(e)&&!e.closest('svg'));
 const overlap=[];
 for(let i=0;i<els.length;i++)for(let j=i+1;j<els.length;j++){
   const a=els[i].getBoundingClientRect(),b=els[j].getBoundingClientRect();
   if(els[i].contains(els[j])||els[j].contains(els[i]))continue;
   const ox=Math.min(a.right,b.right)-Math.max(a.left,b.left);
   const oy=Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top);
   if(ox>6&&oy>6)overlap.push(nm(els[i])+' <> '+nm(els[j])+' '+Math.round(ox)+'x'+Math.round(oy));
   if(overlap.length>6)break;
 }
 // buttons in forms without type (accidental submit), img alt
 const formBtnNoType=[...root.querySelectorAll('form button')].filter(vis)
   .filter(e=>!e.getAttribute('type')).map(nm);
 const imgNoAlt=[...root.querySelectorAll('img')].filter(vis)
   .filter(e=>e.getAttribute('alt')===null).map(e=>(e.src||'').slice(-40));
 // aria-expanded pointing at hidden/visible mismatch; expanded w/o controls
 const expNoControls=[...root.querySelectorAll('[aria-expanded]')].filter(vis)
   .filter(e=>!e.getAttribute('aria-controls')).map(nm);
 // select with no accessible name already covered; empty option labels
 const emptyOpt=[...root.querySelectorAll('select')].filter(vis)
   .filter(e=>[...e.options].some(o=>!o.text.trim()&&o.value)).map(nm);
 // required fields without visible marker or aria-required
 const reqUnmarked=[...root.querySelectorAll('input[required],select[required],textarea[required]')]
   .filter(vis).map(e=>nm(e)||e.id);
 return {title:document.title,overflow:document.documentElement.scrollWidth-innerWidth,
   dupIds:[...new Set(dupIds)].slice(0,6),brokenRef:brokenRef.slice(0,8),
   noLabel:noLabel.slice(0,8),phOnly:phOnly.slice(0,8),tabPos:tabPos.slice(0,6),
   headSkip,h1s,heads:heads.slice(0,5).map(h=>h.lv+':'+h.t),
   trunc,tiny:tiny.slice(0,8),tightLH:tightLH.slice(0,6),
   lowContrast,overlap,formBtnNoType:formBtnNoType.slice(0,6),
   imgNoAlt,expNoControls:expNoControls.slice(0,6),emptyOpt,reqUnmarked};
}"""

TOOLS=["create.data","create.design","create.diagrams","create.documents",
 "create.image","create.media","create.poster","create.studio","create.voice",
 "knowledge.files","knowledge.projects","knowledge.research",
 "library.extensions","library.mcp","library.reference","library.skills",
 "library.templates","settings.models","work.activity","work.agents",
 "work.artifacts","work.automations","work.calendar","work.code",
 "work.devqa","work.email","work.engineering","work.night","work.security",
 "work.workflows"]

def login(p,furl,user="fix29scr"):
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
    keep={k:v for k,v in r.items() if v not in ([],0,None,"") and k!="heads"}
    print(f"\n== {label} {json.dumps(keep)}")

def run(furl,burl):
    base.api(burl,"/api/auth/register",
             {"username":"fix29scr","password":"Probe-Test-Password-123"})
    mode=os.environ.get("F29_MODE","tools")
    only=os.environ.get("F29_ONLY","")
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
        if mode=="zoom":  # 200% zoom equivalent + narrow desktop
            for (w,h) in [(720,450),(1024,700)]:
                c=ctx(w,h); p=c.new_page(); p.set_default_timeout(8000)
                login(p,furl)
                print(f"\nZOOM {w}x{h} chat",json.dumps(p.evaluate(AUDIT)))
                for tool in tools:
                    try:
                        if open_tool(p,tool):
                            r=p.evaluate(AUDIT); show(f"ZOOM{w} "+tool,r)
                    except Exception as e: print("zoom err",tool,str(e)[:140])
                c.close()
        elif mode=="geom720":
            for w in (720,900,1100):
                c=ctx(w,700); p=c.new_page(); p.set_default_timeout(8000)
                login(p,furl)
                for tool in ("library.skills","settings.models","library.reference"):
                    if not open_tool(p,tool): continue
                    p.wait_for_timeout(800)
                    print(f"GEOM{w}",tool,p.evaluate(r"""()=>{
                      const root=document.querySelector('#toolViewBody');
                      const cards=[...root.querySelectorAll('.lib-card,.sg-card')]
                        .slice(0,6).map(e=>{const r=e.getBoundingClientRect();
                          return Math.round(r.width)+'x'+Math.round(r.height)
                            +'@'+Math.round(r.x)+','+Math.round(r.y)
                            +' cv='+getComputedStyle(e).contentVisibility;});
                      const btns=[...root.querySelectorAll('button')].filter(
                        e=>e.checkVisibility()).slice(0,14).map(e=>{
                          const r=e.getBoundingClientRect();
                          return (e.innerText||'').trim().replace(/\s+/g,' ').slice(0,26)
                            +' '+Math.round(r.width)+'x'+Math.round(r.height)
                            +'@'+Math.round(r.x)+','+Math.round(r.y)
                            +' .'+(e.className||'').toString().slice(0,30);});
                      const nav=root.querySelector('[class*=nav],[class*=sidebar],[class*=rail]');
                      const nr=nav?nav.getBoundingClientRect():null;
                      return {cards,btns,navCls:nav?nav.className.toString().slice(0,60):null,
                        navBox:nr?Math.round(nr.width)+'x'+Math.round(nr.height)+'@'
                          +Math.round(nr.x)+','+Math.round(nr.y):null,
                        rootW:Math.round(root.getBoundingClientRect().width),
                        scrollH:root.scrollHeight};}"""))
                c.close()
        elif mode=="cards":
            for w in (1440,720,390):
                c=ctx(w,900); p=c.new_page(); p.set_default_timeout(8000)
                login(p,furl)
                for tool in ("library.skills","library.reference","library.extensions"):
                    if not open_tool(p,tool): continue
                    # scroll through to render all cv cards, collect heights
                    hs=p.evaluate(r"""async()=>{
                      const root=document.querySelector('#toolViewBody');
                      const seen=new Map();
                      for(let y=0;y<=root.scrollHeight;y+=500){
                        root.scrollTop=y;
                        await new Promise(r=>setTimeout(r,120));
                        for(const e of root.querySelectorAll('.lib-card,.sg-card')){
                          const r=e.getBoundingClientRect();
                          if(r.height>0)seen.set(e,Math.round(r.height));}
                      }
                      root.scrollTop=0;
                      return [...seen.values()].sort((a,b)=>a-b);}""")
                    if hs:
                        print(f"CARDS{w}",tool,"n",len(hs),"min",hs[0],
                              "med",hs[len(hs)//2],"p90",hs[int(len(hs)*0.9)],"max",hs[-1])
                c.close()
        elif mode=="cardmax":
            c=ctx(); p=c.new_page(); p.set_default_timeout(8000)
            login(p,furl)
            for tool in ("library.reference","library.extensions","library.skills"):
                if not open_tool(p,tool): continue
                print("CARDMAX",tool,p.evaluate(r"""async()=>{
                  const root=document.querySelector('#toolViewBody');
                  const seen=new Map();
                  for(let y=0;y<=root.scrollHeight;y+=600){
                    root.scrollTop=y; await new Promise(r=>setTimeout(r,90));
                    for(const e of root.querySelectorAll('.lib-card,.sg-card')){
                      const r=e.getBoundingClientRect();
                      if(r.height>0)seen.set(e,Math.round(r.height));}}
                  const top=[...seen.entries()].sort((a,b)=>b[1]-a[1]).slice(0,5)
                    .map(([e,h])=>({h,head:(e.querySelector('strong,h3,h4')?.textContent||'').trim().slice(0,50),
                      textLen:(e.textContent||'').trim().length,
                      descLen:(e.querySelector('.lib-desc,.sg-card-text,p')?.textContent||'').trim().length, childH:[...e.children].map(c=>Math.round(c.getBoundingClientRect().height)),
                      cls:e.className.toString().slice(0,40)}));
                  const rows={};
                  for(const [e,h] of seen){const y=Math.round(e.getBoundingClientRect().y+root.scrollTop);
                    (rows[y]=rows[y]||[]).push(h);}
                  return {top,scrollH:root.scrollHeight,n:seen.size};}"""))
            c.close()
        elif mode=="verify":
            for w in (1440,720,390):
                c=ctx(w,900); p=c.new_page(); p.set_default_timeout(8000)
                login(p,furl)
                if open_tool(p,"settings.models"):
                    p.wait_for_timeout(600)
                    show(f"VERIFY{w} models",p.evaluate(AUDIT))
                    print(f"VERIFY{w} sp",p.evaluate(r"""()=>{
                      const pg=document.querySelector('.sp-page');
                      const sb=document.querySelector('.sp-sidebar');
                      const mn=document.querySelector('.sp-main');
                      const b=e=>{const r=e.getBoundingClientRect();
                        return Math.round(r.width)+'x'+Math.round(r.height)
                          +'@'+Math.round(r.x)+','+Math.round(r.y);};
                      return {page:b(pg),sidebar:b(sb),main:b(mn),
                        overflow:document.documentElement.scrollWidth-innerWidth};}"""))
                if open_tool(p,"library.skills"):
                    show(f"VERIFY{w} skills",p.evaluate(AUDIT))
                if w==1440 and open_tool(p,"library.reference"):
                    # scroll to a Show more, click, check expand + collapse
                    r=p.evaluate(r"""async()=>{
                      const root=document.querySelector('#toolViewBody');
                      for(let y=0;y<=root.scrollHeight;y+=600){
                        root.scrollTop=y; await new Promise(r=>setTimeout(r,80));
                        const btn=[...root.querySelectorAll('.sg-more-btn')]
                          .find(b=>b.checkVisibility());
                        if(btn){btn.scrollIntoView({block:'center'});
                          await new Promise(r=>setTimeout(r,150));
                          const el=btn.previousElementSibling;
                          const before={h:Math.round(el.getBoundingClientRect().height),
                            exp:btn.getAttribute('aria-expanded'),t:btn.textContent,
                            btnH:Math.round(btn.getBoundingClientRect().height)};
                          btn.click(); await new Promise(r=>setTimeout(r,150));
                          const mid={h:Math.round(el.getBoundingClientRect().height),
                            exp:btn.getAttribute('aria-expanded'),t:btn.textContent};
                          btn.click(); await new Promise(r=>setTimeout(r,150));
                          const after={h:Math.round(el.getBoundingClientRect().height),
                            exp:btn.getAttribute('aria-expanded'),t:btn.textContent};
                          return {before,mid,after,
                            moreBtns:root.querySelectorAll('.sg-more-btn').length};}}
                      return {none:true};}""")
                    print("VERIFY show-more",r)
                if open_tool(p,"create.poster"):
                    p.wait_for_timeout(500)
                    print(f"VERIFY{w} poster labels",p.evaluate(r"""()=>{
                      const root=document.querySelector('#toolViewBody');
                      return [...root.querySelectorAll('.poster-artwork span')]
                        .slice(0,4).map(e=>({t:e.textContent.trim().slice(0,40),
                          sw:e.scrollWidth,cw:e.clientWidth,
                          sh:e.scrollHeight,ch:e.clientHeight}));}"""))
                c.close()
        elif mode=="phoneoverlap":
            c=ctx(390,844); p=c.new_page(); p.set_default_timeout(8000)
            login(p,furl)
            if open_tool(p,"library.skills"):
                p.wait_for_timeout(800)
                print("PHONEOVERLAP",p.evaluate(r"""()=>{
                  const root=document.querySelector('#toolViewBody');
                  const out=[];
                  for(const e of root.querySelectorAll('button,input,summary,label.switch')){
                    if(!e.checkVisibility())continue;
                    const t=(e.getAttribute('aria-label')||e.innerText||'').trim()
                      .replace(/\s+/g,' ').slice(0,40);
                    if(/engineering|Advanced/.test(t)){
                      const r=e.getBoundingClientRect();
                      out.push({t,tag:e.tagName,cls:(e.className||'').toString().slice(0,40),
                        box:Math.round(r.width)+'x'+Math.round(r.height)+'@'
                          +Math.round(r.x)+','+Math.round(r.y),
                        card:(()=>{const c=e.closest('.lib-card,.sg-card');
                          if(!c)return null;const cr=c.getBoundingClientRect();
                          return Math.round(cr.height)+'@'+Math.round(cr.y);})()});}}
                  return {out,scrollTop:root.scrollTop,scrollH:root.scrollHeight};}"""))
            c.close()
        elif mode=="dark":
            c=ctx(color_scheme="dark"); p=c.new_page(); p.set_default_timeout(8000)
            login(p,furl)
            # try theme toggle if present
            print("theme state",p.evaluate(
              "()=>({cls:document.documentElement.className,ds:document.documentElement.dataset.theme||'',body:getComputedStyle(document.body).backgroundColor})"))
            print("DARK chat",json.dumps(p.evaluate(AUDIT)))
            for tool in tools:
                try:
                    if open_tool(p,tool): show("DARK "+tool,p.evaluate(AUDIT))
                except Exception as e: print("dark err",tool,str(e)[:140])
            c.close()
        elif mode=="seed":
            # seed long-named items through API, then audit list screens
            tok=base.api(burl,"/api/auth/login",
                {"username":"fix29scr","password":"Probe-Test-Password-123"})
            print("login resp keys",list(tok.keys()) if isinstance(tok,dict) else tok)
            c=ctx(); p=c.new_page(); p.set_default_timeout(8000)
            login(p,furl)
            seeded=p.evaluate(r"""async () => {
              const base=localStorage.getItem('sangam-api-base');
              const tok=localStorage.getItem('sangam-access-token')||'';
              const csrf=document.cookie.split('; ').find(r=>r.startsWith('sangam_csrf='))?.split('=')[1]||'';
              const H={'Content-Type':'application/json',...(tok?{Authorization:'Bearer '+tok}:{}),...(csrf?{'X-CSRF-Token':csrf}:{})};
              const tries=[
                ['/notebooks',{title:'A very long notebook title that keeps going and going to test truncation in list rows everywhere'}],
                ['/prompts',{title:'A very long saved prompt title that a real user might type without stopping at all',body:'Write a summary of '+ 'very detailed things '.repeat(30)}],
                ['/projects',{name:'An extremely long project name for the college submission demo with many words in it',description:'desc '.repeat(40)}],
                ['/memory',{content:'Remember that the extremely long fact about the college submission demo and everything around it matters a lot',kind:'fact'}],
                ['/automations',{name:'My very long automation name that describes everything it does in one line',trigger:'manual'}],
                ['/agents',{name:'A very long agent name for research and writing help every single day',role:'helper'}],
              ];
              const out=[];
              for(const [path,body] of tries){
                try{const r=await fetch(base+path,{method:'POST',headers:H,body:JSON.stringify(body)});
                  out.push(path+' '+r.status+' '+(await r.text()).slice(0,90));}
                catch(e){out.push(path+' ERR '+e.message);}
              }
              return out;}""")
            print("SEEDED",json.dumps(seeded,indent=1))
            for tool in tools:
                try:
                    if open_tool(p,tool): show("SEED "+tool,p.evaluate(AUDIT))
                except Exception as e: print("seed err",tool,str(e)[:140])
            c.close()
        elif mode=="subs":
            c=ctx(); p=c.new_page(); p.set_default_timeout(8000); errs=[]
            p.on("pageerror",lambda e:errs.append(str(e)[:140]))
            login(p,furl)
            for tool in tools:
                try:
                    if not open_tool(p,tool): continue
                    # open all disclosures, audit expanded state
                    n=p.evaluate(r"""()=>{let n=0;
                      for(const d of document.querySelectorAll('#toolViewBody details:not([open])')){
                        d.open=true;n++;} return n;}""")
                    if n:
                        p.wait_for_timeout(500)
                        show(f"{tool} details-open({n})",p.evaluate(AUDIT))
                    # sub-views: segment/subnav/tab buttons, click each by text
                    labels=p.evaluate(r"""()=>{
                      const root=document.querySelector('#toolViewBody');
                      const out=[];
                      for(const e of root.querySelectorAll(
                        'button,[role=tab]')){
                        if(!e.checkVisibility())continue;
                        const cls=(e.className||'').toString();
                        if(!/segment|subnav|sub-tab|tool-tab|view-tab|chip/.test(cls)
                           &&e.getAttribute('role')!=='tab')continue;
                        const t=(e.innerText||'').trim().replace(/\s+/g,' ');
                        if(t&&t.length<40&&!out.includes(t))out.push(t);
                      } return out.slice(0,14);}""")
                    for lab in labels:
                        clicked=p.evaluate(r"""(lab)=>{
                          const root=document.querySelector('#toolViewBody');
                          for(const e of root.querySelectorAll('button,[role=tab]')){
                            if(!e.checkVisibility())continue;
                            const cls=(e.className||'').toString();
                            if(!/segment|subnav|sub-tab|tool-tab|view-tab|chip/.test(cls)
                               &&e.getAttribute('role')!=='tab')continue;
                            if((e.innerText||'').trim().replace(/\s+/g,' ')===lab){
                              e.click();return true;}}
                          return false;}""",lab)
                        if not clicked: continue
                        p.wait_for_timeout(900)
                        show(f"{tool} [{lab}]",p.evaluate(AUDIT))
                except Exception as e: print("subs err",tool,str(e)[:160])
            print("pageerrors",errs); c.close()
        else:
            c=ctx(); p=c.new_page(); p.set_default_timeout(8000); errs=[]
            p.on("pageerror",lambda e:errs.append(str(e)[:140]))
            p.goto(furl,wait_until="domcontentloaded"); p.wait_for_timeout(1500)
            show("WELCOME",p.evaluate(AUDIT))
            login(p,furl); print("login errs",errs)
            show("CHAT",p.evaluate(AUDIT))
            for tool in tools:
                try:
                    if open_tool(p,tool): show(tool,p.evaluate(AUDIT))
                except Exception as e: print("tool err",tool,str(e)[:160])
            print("pageerrors",errs); c.close()
        browser.close()

if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
