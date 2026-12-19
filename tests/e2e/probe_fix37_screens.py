"""FIX37-C probe: screens/content/buttons/a11y, new angles vs fix36.
Angles: filled/long-content lists (dup Edit/Delete names, truncation,
raw dates), form validation errors (focus/aria-invalid/describedby/
preserved input), density compact/roomy + font-size max + Hindi/Urdu
(RTL) variants, hover-only + title-only info, opacity-blended AA
contrast, non-text contrast (borders/icons/switch), iOS 16px input
font, range/color/file/drag/sort semantics, toast + destructive
confirm, copy patterns (Submit/OK/Please/!/ellipsis).
Run: TMPDIR=/dev/shm/fix37c ~/workspace/sangam/.venv-linux/bin/python \
  -u tests/e2e/probe_fix37_screens.py
Env: F37_MODE=census|filled|forms|variants|interact F37_ONLY=tool,tool
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix11_chatbox as harness
import probe_fix29_screens as f29
import probe_fix8_uiux as base
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F37_SHOTS", "/dev/shm/fix37c/shots"))
SHOTS.mkdir(parents=True, exist_ok=True)
TOOLS = f29.TOOLS
login, open_tool = f29.login, f29.open_tool

AUDIT = r"""() => {
 const vis=el=>{try{const r=el.getBoundingClientRect();
   return el.checkVisibility({checkOpacity:false})&&r.width>0&&r.height>0
     &&!el.closest('[aria-hidden="true"],[inert],.sr-only')
     &&getComputedStyle(el).visibility!=='hidden';}catch(e){return false;}};
 const nm=el=>(el.getAttribute('aria-label')||el.innerText||el.value
   ||el.placeholder||el.title||'').trim().replace(/\s+/g,' ').slice(0,46);
 const root=document.querySelector('#toolViewBody');
 const scope=(root&&root.checkVisibility()&&root.getBoundingClientRect().width>0)
   ?root:document.body;
 const out={};
 // spill
 const spill=[];
 for(const e of scope.querySelectorAll('*')){
   if(!vis(e))continue; const r=e.getBoundingClientRect();
   if(r.right<=innerWidth+2&&r.left>=-2)continue;
   let n=e.parentElement,sc=false;
   while(n&&n!==scope){if(['auto','scroll'].includes(
     getComputedStyle(n).overflowX)){sc=true;break;}n=n.parentElement;}
   if(sc)continue;
   spill.push((nm(e)||e.tagName+'.'+(e.className||'').toString().slice(0,24))
     +' L'+Math.round(r.left)+' R'+Math.round(r.right)+'/'+innerWidth);
   if(spill.length>5)break;}
 if(spill.length)out.spill=[...new Set(spill)];
 out.overflow=document.documentElement.scrollWidth-innerWidth;
 if(!out.overflow)delete out.overflow;
 // duplicate accessible names (buttons/links), exact
 const counts={};
 for(const e of scope.querySelectorAll('button,a[href],[role=button]')){
   if(!vis(e)||parseFloat(getComputedStyle(e).opacity)<0.05)continue;
   const n=nm(e); if(n.length<2)continue;
   (counts[n]=counts[n]||[]).push((e.className||'').toString().slice(0,24));}
 const dup=Object.entries(counts).filter(([,v])=>v.length>1)
   .map(([n,v])=>'"'+n+'" x'+v.length+' .'+v[0]);
 if(dup.length)out.dupNames=dup.slice(0,10);
 // hover-only interactive (invisible but focusable/tappable box)
 const hov=[];
 for(const e of scope.querySelectorAll('button,a[href],[role=button],input,select')){
   if(!vis(e)||e.disabled||e.closest('.switch'))continue;
   let op=1; for(let n=e;n&&n!==scope;n=n.parentElement)
     op*=parseFloat(getComputedStyle(n).opacity);
   if(op<0.08)hov.push('"'+nm(e).slice(0,28)+'" op'+op.toFixed(2)
     +' .'+(e.className||'').toString().slice(0,28));}
 if(hov.length)out.hoverOnly=[...new Set(hov)].slice(0,8);
 // title-only info on non-focusable elements
 const tit=[];
 for(const e of scope.querySelectorAll('[title]')){
   if(!vis(e))continue;
   if(e.matches('button,a[href],input,select,textarea,[tabindex],summary'))continue;
   if((e.innerText||'').trim()===e.title.trim())continue;
   tit.push(e.tagName+'.'+(e.className||'').toString().slice(0,24)
     +' title="'+e.title.slice(0,36)+'" text="'
     +(e.innerText||'').trim().slice(0,24)+'"');
   if(tit.length>6)break;}
 if(tit.length)out.titleOnly=[...new Set(tit)];
 // opacity-blended AA contrast (leaf text)
 const lum=c=>{const f=v=>{v/=255;return v<=0.03928?v/12.92
   :Math.pow((v+0.055)/1.055,2.4);};
   return 0.2126*f(c[0])+0.7152*f(c[1])+0.0722*f(c[2]);};
 const parse=s=>{const m=(s||'').match(/rgba?\(([^)]+)\)/);if(!m)return null;
   const p=m[1].split(',').map(Number);return{c:p,a:p.length>3?p[3]:1};};
 const effBg=e=>{let n=e;while(n){const b=parse(getComputedStyle(n).backgroundColor);
   if(b&&b.a>0.85)return b.c;n=n.parentElement;}return[255,255,255];};
 const low=[];
 for(const e of scope.querySelectorAll('p,span,li,td,label,button,a,small,h2,h3,h4,div,summary')){
   if(!vis(e)||e.children.length)continue;
   const t=(e.innerText||'').trim(); if(t.length<3)continue;
   const s=getComputedStyle(e),fg=parse(s.color); if(!fg)continue;
   let op=fg.a; for(let n=e;n&&n!==scope;n=n.parentElement)
     op*=parseFloat(getComputedStyle(n).opacity);
   if(op<0.08)continue;
   const bg=effBg(e);
   const blended=fg.c.map((v,i)=>v*op+bg[i]*(1-op));
   const L1=lum(blended),L2=lum(bg);
   const ratio=(Math.max(L1,L2)+0.05)/(Math.min(L1,L2)+0.05);
   const fs=parseFloat(s.fontSize),bold=+s.fontWeight>=700;
   const need=(fs>=24||(fs>=18.66&&bold))?3:4.5;
   if(ratio<need)low.push('"'+t.slice(0,30)+'" '+ratio.toFixed(2)+':1 fs'+fs
     +' op'+op.toFixed(2)+' fg'+s.color+' bg rgb('+bg.join(',')+')'
     +(e.closest('[disabled],[aria-disabled="true"]')?' DISABLED':''));
   if(low.length>8)break;}
 if(low.length)out.lowContrastAA=[...new Set(low)];
 // non-text: input/select/textarea border vs adjacent bg (<3:1 flag)
 const nb=[];
 for(const e of scope.querySelectorAll('input,select,textarea')){
   if(!vis(e))continue; const s=getComputedStyle(e);
   const bw=parseFloat(s.borderTopWidth); if(!bw)continue;
   const bc=parse(s.borderTopColor); if(!bc||bc.a<0.1)continue;
   const bg=effBg(e.parentElement||e);
   const L1=lum(bc.c),L2=lum(bg);
   const ratio=(Math.max(L1,L2)+0.05)/(Math.min(L1,L2)+0.05);
   if(ratio<3)nb.push('"'+nm(e).slice(0,24)+'" border '+ratio.toFixed(2)
     +':1 '+s.borderTopColor+' on rgb('+bg.join(',')+')');
   if(nb.length>5)break;}
 if(nb.length)out.borderContrast=[...new Set(nb)];
 // iOS zoom: input font <16 on coarse
 if(matchMedia('(pointer:coarse)').matches){
   const small=[];
   for(const e of scope.querySelectorAll('input,select,textarea')){
     if(!vis(e)||['checkbox','radio','color','file','range','hidden'].includes(e.type))continue;
     const fs=parseFloat(getComputedStyle(e).fontSize);
     if(fs<16)small.push('"'+nm(e).slice(0,24)+'" '+fs+'px type='
       +(e.type||e.tagName));}
   if(small.length)out.iosZoomFont=[...new Set(small)].slice(0,8);
   // 44 targets (height+width, halo-aware like fix36)
   const narrow=[];
   for(const e of scope.querySelectorAll(
     'button,a[href],select,[role=button],[role=tab],[role=switch],summary,input[type=checkbox],input[type=radio]')){
     if(!vis(e)||e.disabled||e.closest('.switch'))continue;
     const lab=e.closest('label');
     if(lab&&(e.type==='checkbox'||e.type==='radio')){const lr=lab.getBoundingClientRect(); if(lr.height>=44&&lr.width>=44)continue;}
     const r=e.getBoundingClientRect();
     if(r.width>=44&&r.height>=44)continue;
     if(e.tagName==='A'&&e.parentElement&&
        /^(P|LI|SPAN|TD|SMALL|DIV)$/.test(e.parentElement.tagName)&&
        (e.parentElement.innerText||'').trim().length>(e.innerText||'').trim().length+12)
       continue;
     const cx=r.left+r.width/2,cy=r.top+r.height/2;
     const hit=(x,y)=>{const t=document.elementFromPoint(x,y);
       return t&&(t===e||e.contains(t)||t.contains(e));};
     const wOk=r.width>=44||(hit(r.left-4,cy)&&hit(r.right+4,cy)&&r.width>=28);
     const hOk=r.height>=44||(hit(cx,r.top-4)&&hit(cx,r.bottom+4)&&r.height>=28);
     if(wOk&&hOk)continue;
     narrow.push(e.tagName+' "'+nm(e).slice(0,24)+'" '+Math.round(r.width)
       +'x'+Math.round(r.height)+' .'+(e.className||'').toString().slice(0,28));
     if(narrow.length>8)break;}
   if(narrow.length)out.target44=[...new Set(narrow)];}
 // range/color/file/drag/sort semantics
 const sem=[];
 for(const e of scope.querySelectorAll('input[type=range]')){
   if(!vis(e))continue;
   if(!e.getAttribute('aria-valuetext')&&!e.getAttribute('aria-label')
      &&!e.closest('label')&&!(e.id&&document.querySelector(`label[for="${e.id}"]`)))
     sem.push('range no name "'+(e.id||e.className)+' "');
   else if(!e.getAttribute('aria-valuetext'))
     sem.push('range no valuetext "'+nm(e).slice(0,26)+'" val='+e.value);}
 for(const e of scope.querySelectorAll('input[type=color],input[type=file]')){
   if(!vis(e))continue;
   const lab=e.closest('label')||(e.id&&document.querySelector(`label[for="${e.id}"]`));
   if(!lab&&!e.getAttribute('aria-label'))
     sem.push(e.type+' no label .'+(e.className||'').toString().slice(0,24));}
 for(const e of scope.querySelectorAll('[draggable="true"]')){
   if(!vis(e))continue;
   if(e.tabIndex<0&&!e.querySelector('button,[tabindex]'))
     sem.push('draggable no keyboard "'+nm(e).slice(0,26)+'"');}
 for(const e of scope.querySelectorAll('th')){
   if(!vis(e))continue;
   const click=e.querySelector('button')||e.onclick||e.style.cursor==='pointer';
   if(click&&!e.getAttribute('aria-sort'))
     sem.push('sortable th no aria-sort "'+(e.innerText||'').trim().slice(0,24)+'"');}
 if(sem.length)out.semantics=[...new Set(sem)].slice(0,10);
 // copy patterns in buttons
 const copy=[];
 for(const e of scope.querySelectorAll('button,a[href]')){
   if(!vis(e))continue; const t=(e.innerText||'').trim().replace(/\s+/g,' ');
   if(!t)continue;
   if(/^(submit|ok|click here|here|go|yes|no)$/i.test(t))
     copy.push('vague "'+t+'"');
   if(/\bplease\b/i.test(t))copy.push('please "'+t.slice(0,32)+'"');
   if(t.endsWith('!'))copy.push('bang "'+t.slice(0,32)+'"');
   if(/^(add|create) new\b/i.test(t))copy.push('redundant-new "'+t.slice(0,32)+'"');
   if(t===t.toUpperCase()&&/[A-Z]{4,}/.test(t)&&t.length>4)
     copy.push('shouting "'+t.slice(0,32)+'"');
   if(copy.length>8)break;}
 const text=(scope.innerText||'');
 for(const [re,label] of [[/\bOops\b/,'Oops'],[/\bSuccessfully\b/,'Successfully'],
     [/\bPlease (enter|select|choose|try|wait)\b/,'Please-verb'],
     [/\b1 (items|files|results|chats|models|days|hours|minutes)\b/,'1-plural'],
     [/\b0 (item|file|result|chat|model)\b/,'0-singular'],
     [/\b\d+ (item|file|result|chat|model|day|hour|minute)\b/,'N-singular']]){
   const m=text.match(re);
   if(m)copy.push(label+': ...'+text.slice(Math.max(0,m.index-24),
     m.index+36).replace(/\s+/g,' ')+'...');}
 if(copy.length)out.copy=[...new Set(copy)];
 // truncated long content without title
 const trunc=[];
 for(const e of scope.querySelectorAll('button,a,span,div,p,li,td,h3,h4,label')){
   if(!vis(e)||e.children.length>2)continue;
   const s=getComputedStyle(e);
   if(e.scrollWidth>e.clientWidth+3&&['hidden','clip'].includes(s.overflowX)
      &&!e.title&&!e.getAttribute('aria-label')&&!e.closest('[title]')){
     const t=(e.innerText||'').trim().replace(/\s+/g,' ');
     if(t.length>8)trunc.push('"'+t.slice(0,40)+'" sw'+e.scrollWidth+'/cw'+e.clientWidth);
     if(trunc.length>6)break;}}
 if(trunc.length)out.truncNoTitle=[...new Set(trunc)];
 out._title=document.title;
 out._lang=document.documentElement.lang;
 out._dir=document.documentElement.dir||document.body.dir||'';
 return out;
}"""

def show(label, r):
    keep = {k: v for k, v in r.items()
            if v not in ([], 0, None, "") and not k.startswith("_")}
    if keep:
        print(f"\n== {label} {json.dumps(keep)}", flush=True)
    return keep

def run(furl, burl):
    st, reg = base.api(burl, "/api/auth/register",
                       {"username": "fix37scr", "password": "Probe-Test-Password-123"})
    token = reg.get("token") or reg.get("access_token") or ""
    if not token:
        st, reg = base.api(burl, "/api/auth/login",
                           {"username": "fix37scr", "password": "Probe-Test-Password-123"})
        token = reg.get("token") or reg.get("access_token") or ""
    print("auth", st, "token?", bool(token), list(reg)[:6], flush=True)
    mode = os.environ.get("F37_MODE", "census")
    only = os.environ.get("F37_ONLY", "")
    tools = [t for t in TOOLS if not only or t in only.split(",")]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        def ctx(w=1440, h=900, **kw):
            c = browser.new_context(viewport={"width": w, "height": h},
                                    service_workers="block", **kw)
            c.add_init_script(
                f"localStorage.setItem('sangam-api-base',"
                f"{json.dumps(burl + '/api')});")
            return c
        if mode in ("census", "verify"):
            for w, h, touch in [(390, 844, True), (1440, 900, False)]:
                c = ctx(w, h, has_touch=touch, is_mobile=touch)
                p = c.new_page(); p.set_default_timeout(9000)
                errs = []; p.on("pageerror", lambda e: errs.append(str(e)[:120]))
                login(p, furl, "fix37scr"); p.wait_for_timeout(700)
                show(f"W{w} chrome", p.evaluate(AUDIT))
                for tool in tools:
                    try:
                        if open_tool(p, tool):
                            p.wait_for_timeout(650)
                            show(f"W{w} {tool}", p.evaluate(AUDIT))
                    except Exception as e:
                        print("err", w, tool, str(e)[:130], flush=True)
                print(f"W{w} pageerrors", errs[:4], flush=True); c.close()
        if mode in ("filled", "verify"):
            # Seed long-content records through the real API where cheap.
            LONG = "Quarterly planning notes for the whole family and the shop today"
            NOSPACE = "SupercalifragilisticexpialidociousLongWordWithoutAnySpacesAtAll123456789"
            seeds = [
                ("/api/prompts", {"title": LONG, "body": "Hello {{name}}", "category": "general"}),
                ("/api/prompts", {"title": NOSPACE, "body": "x", "category": "general"}),
                ("/api/calendar/events", {"title": LONG,
                    "starts_at": "2026-12-20T10:00:00", "ends_at": "2026-12-20T11:00:00"}),
                ("/api/calendar/events", {"title": NOSPACE,
                    "starts_at": "2026-12-21T10:00:00", "ends_at": "2026-12-21T11:00:00"}),
                ("/api/projects", {"name": LONG, "instructions": LONG}),
                ("/api/projects", {"name": NOSPACE}),
                ("/api/automations", {"name": LONG, "trigger": "schedule", "action": "notify", "config": {"cron": "0 9 * * *", "message": "Hi"}, "enabled": False}),
                ("/api/agents", {"name": LONG, "instructions": "Help."}),
                ("/api/agents", {"name": NOSPACE, "instructions": "Help."}),
                ("/api/documents", {"title": LONG, "content": "Body text."}),
                ("/api/documents", {"title": NOSPACE, "content": "Body."}),
                ("/api/workflows", {"name": LONG}),
                ("/api/notes", {"title": LONG, "content": "Note body."}),
            ]
            for path, data in seeds:
                st, r = base.api(burl, path, data, token=token or None)
                print("seed", path, st, str(r)[:90], flush=True)
            for w, h, touch in [(390, 844, True), (320, 640, True), (1440, 900, False)]:
                c = ctx(w, h, has_touch=touch, is_mobile=touch)
                p = c.new_page(); p.set_default_timeout(9000)
                errs = []; p.on("pageerror", lambda e: errs.append(str(e)[:120]))
                login(p, furl, "fix37scr")
                show(f"FILL{w} chrome", p.evaluate(AUDIT))
                for tool in tools:
                    try:
                        if open_tool(p, tool):
                            p.wait_for_timeout(800)
                            show(f"FILL{w} {tool}", p.evaluate(AUDIT))
                    except Exception as e:
                        print("fill err", w, tool, str(e)[:130], flush=True)
                print(f"FILL{w} pageerrors", errs[:4], flush=True); c.close()
        if mode in ("forms", "verify"):
            # Submit empty/invalid create forms; inspect error handling.
            plans = [
                ("work.calendar", "New event"),
                ("work.automations", "New automation"),
                ("library.templates", "New prompt"),
                ("work.workflows", "New workflow"),
                ("work.email", "Compose"),
                ("knowledge.projects", "New project"),
                ("work.agents", "New agent"),
            ]
            for w, h in [(1440, 900), (390, 844)]:
                c = ctx(w, h, has_touch=w < 500, is_mobile=w < 500)
                p = c.new_page(); p.set_default_timeout(9000)
                errs = []; p.on("pageerror", lambda e: errs.append(str(e)[:120]))
                login(p, furl, "fix37scr")
                for tool, name in plans:
                    if only and tool not in only.split(","): continue
                    try:
                        if not open_tool(p, tool): continue
                        p.wait_for_timeout(700)
                        ok = p.evaluate(r"""(n)=>{const r=document
                          .querySelector('#toolViewBody');
                          const els=[...r.querySelectorAll('button,a[href]')]
                            .filter(e=>e.checkVisibility()
                              &&(e.innerText||'').trim().replace(/\s+/g,' ')
                              .startsWith(n));
                          if(!els.length)return false;
                          els[0].click(); return true;}""", name)
                        p.wait_for_timeout(1200)
                        # find primary submit-ish button in the open form
                        sub = p.evaluate(r"""()=>{
                          const r=document.querySelector('#toolViewBody');
                          const btns=[...document.querySelectorAll('button')]
                            .filter(e=>e.checkVisibility());
                          const cand=btns.filter(e=>/^(save|create|add|send|schedule|done|confirm)\b/i
                            .test((e.innerText||'').trim())
                            && e.closest('#toolViewBody,[role=dialog],.modal,[class*=modal],[class*=dialog]'));
                          return cand.map(e=>(e.innerText||'').trim()
                            .replace(/\s+/g,' ').slice(0,32)
                            +' dis='+e.disabled
                            +' desc='+(e.getAttribute('aria-describedby')||'-')
                            +' title='+(e.title||'-')); }""")
                        print(f"\nFORM{w} {tool} open={ok} submits={sub}", flush=True)
                        clicked = p.evaluate(r"""()=>{
                          const btns=[...document.querySelectorAll('button')]
                            .filter(e=>e.checkVisibility()&&!e.disabled);
                          const cand=btns.filter(e=>/^(save|create|add|send|schedule|done|confirm)\b/i
                            .test((e.innerText||'').trim())
                            && e.closest('#toolViewBody,[role=dialog],.modal,[class*=modal],[class*=dialog]'));
                          if(!cand.length)return null;
                          const t=(cand[cand.length-1].innerText||'').trim();
                          cand[cand.length-1].click(); return t;}""")
                        p.wait_for_timeout(1100)
                        print(f"FORM{w} {tool} clicked={clicked!r}", p.evaluate(r"""()=>{
                          const ae=document.activeElement;
                          const alerts=[...document.querySelectorAll(
                            '[role=alert],[aria-live],.toast,[class*=toast],[class*=error]')]
                            .filter(e=>e.checkVisibility()&&(e.innerText||'').trim())
                            .map(e=>(e.getAttribute('role')||e.className.toString().slice(0,24))
                              +': '+(e.innerText||'').trim().replace(/\s+/g,' ').slice(0,70));
                          const invalid=[...document.querySelectorAll('[aria-invalid="true"]')]
                            .filter(e=>e.checkVisibility()).map(e=>
                              (e.getAttribute('aria-label')||e.placeholder||e.id||e.tagName)
                              +' desc='+(e.getAttribute('aria-describedby')||'-'));
                          return {focus:ae.tagName+' "'
                              +(ae.getAttribute('aria-label')||ae.innerText||ae.placeholder||'')
                              .trim().replace(/\s+/g,' ').slice(0,34)+'"',
                            alerts:alerts.slice(0,5),invalid};}"""), flush=True)
                        show(f"FORM{w} {tool} after", p.evaluate(AUDIT))
                        p.keyboard.press("Escape"); p.wait_for_timeout(400)
                    except Exception as e:
                        print("form err", w, tool, str(e)[:140], flush=True)
                print(f"FORM{w} pageerrors", errs[:3], flush=True); c.close()
        if mode in ("variants", "verify"):
            # density / font-size / language variants via settings storage.
            variants = [
                ("compact", "document.body.dataset.density='compact';"),
                ("roomy", "document.body.dataset.density='roomy';"),
                ("font18", "document.documentElement.style.fontSize='18px';"
                           "document.body.style.setProperty('--font-scale','1.2');"),
                ("font12", "document.documentElement.style.fontSize='13px';"
                           "document.body.style.setProperty('--font-scale','0.8');"),
            ]
            subset = [t for t in ("create.documents", "work.calendar",
                      "work.automations", "settings.models", "library.skills",
                      "work.agents", "create.image", "work.email")
                      if not only or t in only.split(",")]
            for label, js in variants:
                for w, h, touch in [(390, 844, True), (1440, 900, False)]:
                    c = ctx(w, h, has_touch=touch, is_mobile=touch)
                    p = c.new_page(); p.set_default_timeout(9000)
                    errs = []; p.on("pageerror", lambda e: errs.append(str(e)[:100]))
                    login(p, furl, "fix37scr"); p.wait_for_timeout(600)
                    p.evaluate(f"()=>{{{js}}}")
                    p.wait_for_timeout(400)
                    show(f"VAR {label} W{w} chrome", p.evaluate(AUDIT))
                    for tool in subset:
                        try:
                            if open_tool(p, tool):
                                p.wait_for_timeout(600)
                                p.evaluate(f"()=>{{{js}}}")
                                p.wait_for_timeout(350)
                                show(f"VAR {label} W{w} {tool}", p.evaluate(AUDIT))
                        except Exception as e:
                            print("var err", label, w, tool, str(e)[:120], flush=True)
                    print(f"VAR {label} W{w} pageerrors", errs[:3], flush=True)
                    c.close()
            # language: Hindi + Urdu (RTL) through the real setting if present
            for lang in ("hi", "ur"):
                c = ctx(390, 844, has_touch=True, is_mobile=True)
                p = c.new_page(); p.set_default_timeout(9000)
                login(p, furl, "fix37scr"); p.wait_for_timeout(700)
                print(f"\nLANG {lang} set:", p.evaluate(r"""(lang)=>{
                  const keys=Object.keys(localStorage);
                  return {keys:keys.slice(0,14),
                    lang:document.documentElement.lang,
                    dir:document.documentElement.dir};}""", lang), flush=True)
                c.close()
        if mode in ("interact", "verify"):
            LONG="Quarterly planning notes for the whole family and the shop today"
            for path,data in [("/api/prompts",{"title":LONG,"body":"Hi","category":"general"}),("/api/calendar/events",{"title":LONG,"starts_at":"2026-12-20T10:00:00","ends_at":"2026-12-20T11:00:00"}),("/api/projects",{"name":LONG}),("/api/automations",{"name":LONG,"trigger":"schedule","action":"notify","config":{"cron":"0 9 * * *","message":"Hi"},"enabled":False})]:
                print("iseed",path,base.api(burl,path,data,token=token or None)[0],flush=True)
            for w, h in [(1440, 900), (390, 844)]:
                c = ctx(w, h, has_touch=w < 500, is_mobile=w < 500)
                p = c.new_page(); p.set_default_timeout(9000)
                errs = []; p.on("pageerror", lambda e: errs.append(str(e)[:120]))
                login(p, furl, "fix37scr"); p.wait_for_timeout(800)
                # toast: trigger via a copy/save-ish action if present; else
                # inspect toast container semantics statically in DOM
                print(f"\nINT{w} toastHost", p.evaluate(r"""()=>{
                  const hosts=[...document.querySelectorAll(
                    '[class*=toast],[id*=toast]')].slice(0,6).map(e=>({
                    cls:e.className.toString().slice(0,36),id:e.id,
                    role:e.getAttribute('role'),
                    live:e.getAttribute('aria-live'),
                    vis:e.checkVisibility()}));
                  return hosts;}"""), flush=True)
                # destructive confirm: templates delete if seeded, else
                # any Delete button in a few tools
                for tool in ("library.templates", "work.calendar",
                             "knowledge.projects", "work.automations"):
                    if only and tool not in only.split(","): continue
                    try:
                        if not open_tool(p, tool): continue
                        p.wait_for_timeout(800)
                        p.evaluate(r"""()=>{const r=document.querySelector('#toolViewBody');
                          const els=[...r.querySelectorAll('button,a[href],[role=button]')]
                            .filter(e=>e.checkVisibility()
                              &&(e.innerText||'').includes('Quarterly planning'));
                          els[0]?.click();}""")
                        p.wait_for_timeout(900)
                        clicked = p.evaluate(r"""()=>{
                          const r=document.querySelector('#toolViewBody');
                          const els=[...r.querySelectorAll('button')]
                            .filter(e=>e.checkVisibility()
                              &&/delete|remove/i.test(
                                (e.getAttribute('aria-label')||e.innerText||'')));
                          if(!els.length)return null;
                          const n=(els[0].getAttribute('aria-label')
                            ||els[0].innerText||'').trim();
                          els[0].focus(); els[0].click(); return n;}""")
                        p.wait_for_timeout(900)
                        print(f"INT{w} {tool} deleteClicked={clicked!r}",
                              p.evaluate(r"""()=>{
                          const dlg=[...document.querySelectorAll(
                            '[role=dialog],[role=alertdialog],dialog,.modal,[class*=modal],[class*=confirm]')]
                            .filter(e=>e.checkVisibility()).map(e=>({
                              role:e.getAttribute('role')||e.tagName,
                              label:e.getAttribute('aria-label')
                                ||e.getAttribute('aria-labelledby'),
                              modal:e.getAttribute('aria-modal'),
                              text:(e.innerText||'').trim()
                                .replace(/\s+/g,' ').slice(0,140),
                              btns:[...e.querySelectorAll('button')]
                                .filter(b=>b.checkVisibility())
                                .map(b=>(b.innerText||'').trim()
                                  .replace(/\s+/g,' ').slice(0,28)
                                  +(document.activeElement===b?' [FOCUS]':''))}));
                          const ae=document.activeElement;
                          return {dlg:dlg.slice(0,3),
                            focus:ae.tagName+' "'
                              +(ae.getAttribute('aria-label')||ae.innerText||'')
                              .trim().replace(/\s+/g,' ').slice(0,34)+'"'};}"""),
                              flush=True)
                        if clicked:
                            show(f"INT{w} {tool} confirm", p.evaluate(AUDIT))
                            p.keyboard.press("Escape"); p.wait_for_timeout(500)
                            print(f"INT{w} {tool} afterEscape focus=",
                                  p.evaluate(r"""()=>{const e=document.activeElement;
                                    return e.tagName+' "'
                                      +(e.getAttribute('aria-label')||e.innerText||'')
                                      .trim().replace(/\s+/g,' ').slice(0,40)+'"';}"""),
                                  flush=True)
                    except Exception as e:
                        print("int err", w, tool, str(e)[:140], flush=True)
                print(f"INT{w} pageerrors", errs[:3], flush=True); c.close()
        browser.close()

if __name__ == "__main__":
    harness.SHOTS = SHOTS; harness.run = run; harness.main()
