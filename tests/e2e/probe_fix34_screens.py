"""FIX34-C probe: non-chat screens, NEW angles vs fix29-33.
Heading order/duplicates, broken aria refs (describedby/labelledby/
controls), placeholder-only labels, required indication, input
type/autocomplete/inputmode, truncated text w/o title, target size,
text contrast AA (light+dark), disabled w/o reason, select dup
options, button-row height misalignment, img CLS dims, visible
jargon/raw values (snake_case, undefined, NaN, (s), ISO dates),
positive tabindex, aria-hidden focusable, WCAG text-spacing +
200%-zoom-equivalent overflow/clipping, reduced-motion animations,
layout-shift (CLS) while opening tools, welcome/login unauth.
Run: TMPDIR=/dev/shm/fix34c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix34_screens.py
Env: F34_MODE=tools|welcome|zoom|dark|verify  F34_ONLY=tool,tool
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix11_chatbox as harness
import probe_fix29_screens as f29
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F34_SHOTS", "/dev/shm/fix34c/shots"))
SHOTS.mkdir(parents=True, exist_ok=True)
TOOLS = f29.TOOLS
login, open_tool = f29.login, f29.open_tool

AUDIT = r"""(arg) => {
 const forceBody = arg && arg.body;
 const vis=el=>{try{const r=el.getBoundingClientRect();
   return el.checkVisibility()&&r.width>0&&r.height>0
     &&!el.closest('[aria-hidden="true"],[inert],.sr-only,svg')
     &&getComputedStyle(el).opacity!=='0';}catch(e){return false;}};
 const nm=el=>(el.getAttribute('aria-label')||el.innerText||el.value
   ||el.placeholder||el.title||'').trim().replace(/\s+/g,' ').slice(0,44);
 const _tv=document.querySelector('#toolViewBody');
 const root=(!forceBody&&_tv&&_tv.checkVisibility()&&_tv.getBoundingClientRect().width>0)?_tv:document.body;
 const out={};
 const spill=[];
 for(const e of root.querySelectorAll('*')){
   if(!vis(e))continue; const r=e.getBoundingClientRect();
   if(r.right<=innerWidth+2&&r.left>=-2)continue;
   let n=e.parentElement,sc=false;
   while(n&&n!==root){if(['auto','scroll'].includes(getComputedStyle(n).overflowX)){sc=true;break;}n=n.parentElement;}
   if(sc)continue;
   spill.push((nm(e)||e.tagName+'.'+(e.className||'').toString().slice(0,24))+' L'+Math.round(r.left)+' R'+Math.round(r.right)+'/'+innerWidth);
   if(spill.length>6)break;}
 if(spill.length)out.spill=spill;
 if(document.documentElement.scrollWidth-innerWidth>0)
   out.overflow=document.documentElement.scrollWidth-innerWidth;
 // headings
 const heads=[...root.querySelectorAll('h1,h2,h3,h4,h5,h6')].filter(vis);
 const hIssues=[]; let prev=0; const hCount={};
 for(const h of heads){const lvl=+h.tagName[1];const t=(h.innerText||'').trim();
   if(!t)hIssues.push('empty '+h.tagName);
   if(prev&&lvl>prev+1)hIssues.push('skip h'+prev+'->h'+lvl+' "'+t.slice(0,30)+'"');
   prev=lvl; if(t)hCount[t.toLowerCase()]=(hCount[t.toLowerCase()]||0)+1;}
 for(const [t,c] of Object.entries(hCount))if(c>1)hIssues.push('dup heading "'+t.slice(0,34)+'" x'+c);
 const h1s=heads.filter(h=>h.tagName==='H1');
 if(h1s.length>1)hIssues.push('h1 x'+h1s.length+': '+h1s.map(h=>h.innerText.trim().slice(0,24)).join('|'));
 if(hIssues.length)out.headings=[...new Set(hIssues)].slice(0,8);
 // broken aria refs + positive tabindex + aria-hidden focusable
 const refIssues=[];
 for(const e of root.querySelectorAll('[aria-describedby],[aria-labelledby],[aria-controls],[aria-owns]')){
   if(!vis(e)&&e.tagName!=='BODY')continue;
   for(const at of ['aria-describedby','aria-labelledby','aria-controls','aria-owns']){
     const v=e.getAttribute(at); if(!v)continue;
     for(const id of v.split(/\s+/)) if(id&&!document.getElementById(id))
       refIssues.push(at+'->#'+id+' on "'+nm(e).slice(0,26)+'"');}}
 for(const e of root.querySelectorAll('label[for]')){
   if(vis(e)&&!document.getElementById(e.getAttribute('for')))
     refIssues.push('label for->#'+e.getAttribute('for')+' "'+nm(e).slice(0,26)+'"');}
 if(refIssues.length)out.brokenRefs=[...new Set(refIssues)].slice(0,8);
 const tabIssues=[];
 for(const e of document.querySelectorAll('[tabindex]')){
   const ti=+e.getAttribute('tabindex');
   if(ti>0&&vis(e))tabIssues.push('tabindex='+ti+' "'+nm(e).slice(0,26)+'"');}
 for(const e of document.querySelectorAll('[aria-hidden="true"] button,[aria-hidden="true"] a[href],[aria-hidden="true"] input,[aria-hidden="true"] select,[aria-hidden="true"] textarea,[aria-hidden="true"] [tabindex="0"]')){
   if(e.tabIndex>=0&&e.getBoundingClientRect().width>0&&getComputedStyle(e).visibility!=='hidden')
     tabIssues.push('aria-hidden focusable "'+nm(e).slice(0,26)+'"');}
 if(tabIssues.length)out.tabindex=[...new Set(tabIssues)].slice(0,8);
 // forms
 const formIssues=[];
 for(const e of root.querySelectorAll('input,select,textarea')){
   if(!vis(e)||e.type==='hidden')continue;
   const labelled=e.getAttribute('aria-label')||e.getAttribute('aria-labelledby')
     ||(e.id&&root.querySelector('label[for="'+CSS.escape(e.id)+'"]'))||e.closest('label');
   if(!labelled)formIssues.push('no label: '+(e.placeholder||e.id||e.type||e.tagName));
   else if(e.placeholder&&!e.getAttribute('aria-label')&&!(e.id&&root.querySelector('label[for="'+CSS.escape(e.id)+'"]'))&&!e.closest('label'))
     formIssues.push('placeholder-only: '+e.placeholder.slice(0,30));
   const hint=((e.placeholder||'')+' '+(e.getAttribute('aria-label')||'')+' '+(e.name||'')+' '+(e.id||'')).toLowerCase();
   if(e.tagName==='INPUT'){
     if(/e-?mail/.test(hint)&&e.type==='text'&&e.getAttribute('inputmode')!=='email')formIssues.push('email as type=text "'+nm(e).slice(0,26)+'"');
     if(/\burl\b|website|server address|endpoint/.test(hint)&&e.type==='text'&&e.getAttribute('inputmode')!=='url'&&!/name|title/.test(hint))
       formIssues.push('url as type=text "'+nm(e).slice(0,26)+'"');
     if(/phone|mobile number/.test(hint)&&e.type==='text')formIssues.push('phone as type=text "'+nm(e).slice(0,26)+'"');
     if(/password/.test(hint)&&e.type!=='password'&&e.type!=='checkbox')formIssues.push('password type='+e.type);
     if((e.type==='number')&&!e.getAttribute('inputmode'))formIssues.push('number no inputmode "'+nm(e).slice(0,24)+'"');
   }
   if(e.required&&e.getAttribute('aria-required')!=='true'){
     const lab=e.id?root.querySelector('label[for="'+CSS.escape(e.id)+'"]'):null;
     const lt=(lab?lab.innerText:'')+(e.getAttribute('aria-label')||'');
     if(!/required|\*/i.test(lt))formIssues.push('required not indicated "'+nm(e).slice(0,26)+'"');}
   if(e.tagName==='SELECT'){
     const opts=[...e.options].map(o=>o.text.trim().toLowerCase()).filter(Boolean);
     const dup=opts.filter((o,i)=>opts.indexOf(o)!==i);
     if(dup.length)formIssues.push('select dup options '+[...new Set(dup)].slice(0,3).join('|')+' in "'+nm(e).slice(0,24)+'"');}
 }
 if(formIssues.length)out.forms=[...new Set(formIssues)].slice(0,10);
 // truncated text without title (sighted users cannot read it)
 const trunc=[];
 for(const e of root.querySelectorAll('button,h2,h3,h4,[class*=title],[class*=name],[class*=label]')){
   if(!vis(e))continue;
   const s=getComputedStyle(e);
   if(s.textOverflow==='ellipsis'&&e.scrollWidth>e.clientWidth+3&&!e.title&&!e.getAttribute('aria-label'))
     trunc.push('"'+(e.innerText||'').trim().slice(0,34)+'" '+e.scrollWidth+'>'+e.clientWidth);
   if(trunc.length>6)break;}
 if(trunc.length)out.truncated=[...new Set(trunc)].slice(0,7);
 // target size
 const small=[];
 for(const e of root.querySelectorAll('button,a[href],input,select,[role=button],[role=tab],[role=switch],summary')){
   if(!vis(e)||e.disabled)continue;
   const r=e.getBoundingClientRect();
   if(r.height<32||(r.width<32&&r.height<44))
     small.push('"'+nm(e).slice(0,26)+'" '+Math.round(r.width)+'x'+Math.round(r.height)
       +' '+e.tagName+'.'+(e.className||'').toString().slice(0,30)+' #'+(e.id||'')
       +' parent='+(e.parentElement?.className||'').toString().slice(0,30));
   if(small.length>8)break;}
 if(small.length)out.smallTargets=[...new Set(small)].slice(0,9);
 // disabled without any reason affordance
 const dis=[];
 for(const e of root.querySelectorAll('button[disabled],input[disabled],select[disabled],[aria-disabled="true"]')){
   if(!vis(e))continue;
   if(!e.title&&!e.getAttribute('aria-describedby'))dis.push('"'+nm(e).slice(0,30)+'"');}
 if(dis.length)out.disabledNoReason=[...new Set(dis)].slice(0,8);
 // button-row height misalignment: siblings, same row top, heights differ >6
 const misalign=[];
 const parents=new Set([...root.querySelectorAll('button')].filter(vis).map(b=>b.parentElement));
 for(const par of parents){if(!par)continue;
   const btns=[...par.children].filter(c=>c.tagName==='BUTTON'&&vis(c));
   if(btns.length<2)continue;
   const rows={};
   for(const b of btns){const r=b.getBoundingClientRect();
     const key=Math.round(r.top/8);(rows[key]=rows[key]||[]).push([nm(b).slice(0,20),Math.round(r.height),Math.round(r.top)]);}
   for(const row of Object.values(rows)){
     if(row.length<2)continue;
     const hs=row.map(x=>x[1]);
     if(Math.max(...hs)-Math.min(...hs)>6&&Math.max(...hs)<90)
       misalign.push(row.map(x=>x[0]+' h'+x[1]).join(' vs '));}}
 if(misalign.length)out.rowMisalign=[...new Set(misalign)].slice(0,6);
 // images CLS dims
 const imgs=[];
 for(const e of root.querySelectorAll('img')){
   if(!vis(e))continue; const r=e.getBoundingClientRect();
   if(r.width<40)continue;
   const s=getComputedStyle(e);
   if(!e.getAttribute('width')&&!e.getAttribute('height')&&s.aspectRatio==='auto'
      &&!(e.parentElement&&getComputedStyle(e.parentElement).aspectRatio!=='auto'))
     imgs.push(Math.round(r.width)+'x'+Math.round(r.height)+' '+(e.alt||e.src.slice(-30)).slice(0,34));}
 if(imgs.length)out.imgNoDims=[...new Set(imgs)].slice(0,6);
 // contrast AA for direct-text elements
 const parse=c=>{const m=c.match(/rgba?\(([^)]+)\)/);if(!m)return null;
   const p=m[1].split(',').map(x=>parseFloat(x));return {r:p[0],g:p[1],b:p[2],a:p.length>3?p[3]:1};};
 const lum=({r,g,b})=>{const f=v=>{v/=255;return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4);};
   return 0.2126*f(r)+0.7152*f(g)+0.0722*f(b);};
 const bgOf=e=>{let n=e;while(n&&n!==document.documentElement){
   const s=getComputedStyle(n);
   if(s.backgroundImage&&s.backgroundImage!=='none')return null; // gradient/image: skip
   const c=parse(s.backgroundColor);
   if(c&&c.a>0.92)return c;
   n=n.parentElement;}
   const c=parse(getComputedStyle(document.body).backgroundColor);
   return c&&c.a>0.92?c:{r:255,g:255,b:255,a:1};};
 const contrast=[]; let checked=0;
 for(const e of root.querySelectorAll('p,span,button,a,li,td,th,label,h2,h3,h4,small,div')){
   if(checked>900)break;
   if(!vis(e))continue;
   const direct=[...e.childNodes].some(n=>n.nodeType===3&&n.textContent.trim().length>=3);
   if(!direct)continue;
   const s=getComputedStyle(e); const fg=parse(s.color); if(!fg||fg.a<0.92)continue;
   const bg=bgOf(e); if(!bg)continue; checked++;
   const L1=lum(fg),L2=lum(bg);
   const ratio=(Math.max(L1,L2)+0.05)/(Math.min(L1,L2)+0.05);
   const size=parseFloat(s.fontSize), bold=parseInt(s.fontWeight)>=700;
   const need=(size>=24||(size>=18.66&&bold))?3:4.5;
   if(ratio<need-0.05)
     contrast.push('"'+(e.innerText||'').trim().replace(/\s+/g,' ').slice(0,30)+'" '
       +ratio.toFixed(2)+':1 need '+need+' '+size+'px fg='+s.color+' bg=rgb('+bg.r+','+bg.g+','+bg.b+')');
   if(contrast.length>7)break;}
 if(contrast.length)out.contrast=[...new Set(contrast)].slice(0,8);
 // visible raw/jargon content
 const text=(root.innerText||'');
 const content=[];
 for(const [re,label] of [[/\bundefined\b/,'undefined'],[/\bNaN\b/,'NaN'],
     [/\[object Object\]/,'[object Object]'],[/\bnull\b/,'null'],
     [/\(s\)\b/,'(s) plural'],[/\blorem ipsum\b/i,'lorem'],
     [/\bTODO\b|\bFIXME\b/,'TODO/FIXME'],
     [/\b\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/,'raw ISO datetime']]){
   const m=text.match(re); if(m)content.push(label+': ...'+text.slice(Math.max(0,m.index-28),m.index+34).replace(/\s+/g,' ')+'...');}
 const snake=[...new Set((text.match(/\b[a-z]+(?:_[a-z0-9]+){1,}\b/g)||[]))]
   .filter(w=>!/^(sangam|fix)/.test(w));
 if(snake.length)content.push('snake_case: '+snake.slice(0,8).join(', '));
 const jargon=[...new Set((text.match(/\b(endpoint|payload|webhook|cron|regex|middleware|localhost|127\.0\.0\.1|api[_ ]?key|bearer|oauth|sdk|cli|json|yaml|env var\w*|backend|frontend|latency|token limit|rate limit\w*)\b/gi)||[])
   .map(w=>w.toLowerCase()))];
 if(jargon.length)content.push('jargon: '+jargon.join(', '));
 if(content.length)out.content=content.slice(0,8);
 // tiny text
 const tiny=[];
 for(const e of root.querySelectorAll('p,span,button,a,li,label,small,td')){
   if(!vis(e))continue;
   const direct=[...e.childNodes].some(n=>n.nodeType===3&&n.textContent.trim().length>=4);
   if(!direct)continue;
   const size=parseFloat(getComputedStyle(e).fontSize);
   if(size<11)tiny.push(size+'px "'+(e.innerText||'').trim().slice(0,28)+'"');
   if(tiny.length>5)break;}
 if(tiny.length)out.tinyText=[...new Set(tiny)].slice(0,6);
 return out;
}"""

CLIP = r"""() => {
 // after text-spacing injection: clipped fixed-height text + spill
 const vis=el=>{try{const r=el.getBoundingClientRect();
   return el.checkVisibility()&&r.width>0&&r.height>0
     &&!el.closest('[aria-hidden="true"],[inert],.sr-only,svg');}catch(e){return false;}};
 const root=document.querySelector('#toolViewBody')||document.body;
 const clipped=[];
 for(const e of root.querySelectorAll('button,p,span,li,label,h2,h3,h4,td,a')){
   if(!vis(e))continue; const s=getComputedStyle(e);
   if(['hidden','clip'].includes(s.overflowY)&&e.scrollHeight>e.clientHeight+5
      &&(e.innerText||'').trim())
     clipped.push('"'+(e.innerText||'').trim().replace(/\s+/g,' ').slice(0,32)+'" '
       +e.scrollHeight+'>'+e.clientHeight);
   if(clipped.length>6)break;}
 return {overflow:document.documentElement.scrollWidth-innerWidth,
   clipped:[...new Set(clipped)].slice(0,7)};
}"""

def show(label, r):
    keep = {k: v for k, v in r.items() if v not in ([], 0, None, "")}
    if keep:
        print(f"\n== {label} {json.dumps(keep)}", flush=True)

def run(furl, burl):
    import probe_fix8_uiux as base
    base.api(burl, "/api/auth/register",
             {"username": "fix34scr", "password": "Probe-Test-Password-123"})
    mode = os.environ.get("F34_MODE", "tools")
    only = os.environ.get("F34_ONLY", "")
    tools = [t for t in TOOLS if not only or t in only.split(",")]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        def ctx(w=1440, h=900, **kw):
            c = browser.new_context(viewport={"width": w, "height": h},
                                    service_workers="block", **kw)
            c.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});"
                "window.__shifts=[];try{new PerformanceObserver(l=>{"
                "for(const e of l.getEntries())if(!e.hadRecentInput)"
                "window.__shifts.push({v:e.value,t:Math.round(e.startTime)});"
                "}).observe({type:'layout-shift',buffered:true});}catch(e){}")
            return c
        if mode in ("tools", "verify", "dark"):
            widths = [(1440,900,False),(390,844,True)] if mode=="tools" else \
                [(320,700,True),(390,844,True),(1440,900,False)]
            if mode == "dark":
                widths = [(1440,900,False)]
            for w,h,touch in widths:
                kw = dict(has_touch=touch, is_mobile=touch and w<500)
                if mode == "dark":
                    kw["color_scheme"] = "dark"
                c = ctx(w,h,**kw)
                p = c.new_page(); p.set_default_timeout(9000)
                errs=[]; p.on("pageerror", lambda e: errs.append(str(e)[:120]))
                login(p, furl, "fix34scr")
                if mode == "dark":
                    for _ in range(4):
                        if p.evaluate("()=>document.documentElement.dataset.theme")=="dark": break
                        p.keyboard.press("Control+Shift+T"); p.wait_for_timeout(700)
                    print("DARK body bg/color", p.evaluate(
                        "()=>{const s=getComputedStyle(document.body);"
                        "return {bg:s.backgroundColor,color:s.color,"
                        "scheme:getComputedStyle(document.documentElement).colorScheme,"
                        "theme:document.documentElement.dataset.theme||null};}"),
                        flush=True)
                # sidebar/tabs chrome audit (body scope, chat visible)
                show(f"W{w} chrome", p.evaluate(AUDIT, {"body": True}))
                for tool in tools:
                    try:
                        p.evaluate("()=>{window.__shifts=[];}")
                        if open_tool(p, tool):
                            p.wait_for_timeout(700)
                            show(f"W{w} {tool}", p.evaluate(AUDIT, {}))
                            cls = p.evaluate(
                                "()=>Math.round(window.__shifts.reduce((a,s)=>a+s.v,0)*1000)/1000")
                            if cls and cls > 0.05:
                                print(f"== W{w} {tool} CLS={cls}", flush=True)
                    except Exception as e:
                        print("err", w, tool, str(e)[:130], flush=True)
                print(f"W{w} pageerrors", errs[:4], flush=True); c.close()
        elif mode == "welcome":
            for w,h,touch in [(1440,900,False),(390,844,True),(320,700,True)]:
                c = ctx(w,h,has_touch=touch,is_mobile=touch and w<500)
                p = c.new_page(); p.set_default_timeout(9000)
                errs=[]; p.on("pageerror", lambda e: errs.append(str(e)[:120]))
                p.goto(furl, wait_until="domcontentloaded", timeout=60000)
                p.wait_for_timeout(1600)
                show(f"WELCOME{w}", p.evaluate(AUDIT, {"body": True}))
                print(f"WELCOME{w} state", p.evaluate(r"""()=>{
                  const vis=e=>e&&e.checkVisibility();
                  return {heads:[...document.querySelectorAll('h1,h2')].filter(vis)
                      .map(e=>e.tagName+':'+e.innerText.trim().slice(0,40)),
                    btns:[...document.querySelectorAll('button,a[href]')].filter(vis)
                      .map(e=>{const r=e.getBoundingClientRect();
                        return (e.innerText||e.getAttribute('aria-label')||'').trim()
                          .replace(/\s+/g,' ').slice(0,30)+' '+Math.round(r.width)+'x'+Math.round(r.height);})
                      .slice(0,14),
                    lang:document.documentElement.lang,
                    viewport:document.querySelector('meta[name=viewport]')?.content};}"""),
                    flush=True)
                # go to login form
                try:
                    p.get_by_role("button", name="Begin").click(); p.wait_for_timeout(700)
                except Exception as e:
                    print(f"WELCOME{w} no Begin", str(e)[:80], flush=True)
                show(f"LOGIN{w}", p.evaluate(AUDIT, {"body": True}))
                print(f"LOGIN{w} fields", p.evaluate(r"""()=>{
                  return [...document.querySelectorAll('#authOverlay input,#authOverlay button,#authOverlay a')]
                    .filter(e=>e.checkVisibility()).map(e=>({
                      tag:e.tagName,type:e.type||null,id:e.id,
                      label:e.getAttribute('aria-label'),
                      autocomplete:e.getAttribute('autocomplete'),
                      inputmode:e.getAttribute('inputmode'),
                      name:(e.innerText||e.placeholder||'').trim().slice(0,30),
                      h:Math.round(e.getBoundingClientRect().height)}));}"""), flush=True)
                # wrong password: error must be announced (live region / role alert)
                try:
                    p.locator("#authUsername").fill("fix34scr")
                    p.locator("#authPassword").fill("Wrong-Password-999")
                    p.locator("#authSubmit").click(); p.wait_for_timeout(2200)
                    print(f"LOGIN{w} wrongpw", p.evaluate(r"""()=>{
                      const live=[...document.querySelectorAll('[role=alert],[aria-live]')]
                        .filter(e=>e.checkVisibility()&&(e.innerText||'').trim())
                        .map(e=>(e.getAttribute('role')||e.getAttribute('aria-live'))+':'
                          +e.innerText.trim().slice(0,70));
                      const e=document.activeElement;
                      return {live, active:(e.getAttribute&&(e.getAttribute('aria-label')||e.id))||e.tagName,
                        pwKept:document.querySelector('#authPassword')?.value.length>0,
                        userKept:document.querySelector('#authUsername')?.value};}"""), flush=True)
                except Exception as e:
                    print(f"LOGIN{w} wrongpw err", str(e)[:120], flush=True)
                print(f"WELCOME{w} pageerrors", errs[:3], flush=True); c.close()
        elif mode == "zoom":
            # 200% zoom equiv (720x450 CSS) + WCAG 1.4.12 text spacing
            c = ctx(720, 450)
            p = c.new_page(); p.set_default_timeout(9000)
            errs=[]; p.on("pageerror", lambda e: errs.append(str(e)[:120]))
            login(p, furl, "fix34scr")
            for tool in tools:
                try:
                    if open_tool(p, tool):
                        p.wait_for_timeout(600)
                        show(f"ZOOM720 {tool}", p.evaluate(AUDIT, {}))
                except Exception as e:
                    print("zoom err", tool, str(e)[:120], flush=True)
            print("ZOOM pageerrors", errs[:3], flush=True); c.close()
            c = ctx(1440, 900)
            p = c.new_page(); p.set_default_timeout(9000)
            login(p, furl, "fix34scr")
            for tool in tools:
                try:
                    if open_tool(p, tool):
                        p.wait_for_timeout(600)
                        p.add_style_tag(content="*{line-height:1.5!important;"
                            "letter-spacing:.12em!important;word-spacing:.16em!important}"
                            "p{margin-bottom:2em!important}")
                        p.wait_for_timeout(350)
                        show(f"TEXTSPACING {tool}", p.evaluate(CLIP))
                        p.reload(wait_until="domcontentloaded"); p.wait_for_timeout(1500)
                        login(p, furl, "fix34scr")
                except Exception as e:
                    print("ts err", tool, str(e)[:120], flush=True)
            c.close()
            # reduced motion: animations still running?
            c = ctx(1440, 900, reduced_motion="reduce")
            p = c.new_page(); p.set_default_timeout(9000)
            p.goto(furl, wait_until="domcontentloaded", timeout=60000)
            p.wait_for_timeout(1600)
            print("REDUCED-MOTION welcome anims", p.evaluate(
                "()=>document.getAnimations().filter(a=>a.playState==='running')"
                ".map(a=>({name:a.animationName||a.id||'?',"
                "dur:a.effect?.getTiming?.().duration,"
                "iter:a.effect?.getTiming?.().iterations})).slice(0,12)"),
                flush=True)
            login(p, furl, "fix34scr")
            print("REDUCED-MOTION app anims", p.evaluate(
                "()=>document.getAnimations().filter(a=>a.playState==='running')"
                ".map(a=>({name:a.animationName||a.id||'?',"
                "dur:a.effect?.getTiming?.().duration,"
                "iter:a.effect?.getTiming?.().iterations})).slice(0,12)"),
                flush=True)
            c.close()
        elif mode == "settings":
            for w,h,touch in [(1440,900,False),(390,844,True)]:
                c = ctx(w,h,has_touch=touch,is_mobile=touch and w<500)
                p = c.new_page(); p.set_default_timeout(9000)
                errs=[]; p.on("pageerror", lambda e: errs.append(str(e)[:120]))
                login(p, furl, "fix34scr"); p.wait_for_timeout(500)
                p.keyboard.press("Control+,"); p.wait_for_timeout(1400)
                cats = p.evaluate(r"""()=>[...document.querySelectorAll('#spCats button')]
                  .filter(e=>e.checkVisibility())
                  .map(e=>(e.innerText||'').trim().replace(/\s+/g,' ').slice(0,34))""")
                print(f"SETTINGS{w} cats={cats}", flush=True)
                for name in cats:
                    p.evaluate(r"""(n)=>{const els=[...document.querySelectorAll('#spCats button')]
                      .filter(e=>e.checkVisibility()&&(e.innerText||'').trim().replace(/\s+/g,' ').startsWith(n));
                      els[0]?.click();}""", name)
                    p.wait_for_timeout(800)
                    show(f"SETTINGS{w}:{name}", p.evaluate(AUDIT, {"body": True}))
                print(f"SETTINGS{w} pageerrors", errs[:3], flush=True); c.close()
        elif mode == "deep":
            plans = [
                ("create.documents", "New blank"),
                ("create.documents", "Monthly budget"),
                ("create.documents", "Lesson slides"),
                ("work.automations", "New automation"),
                ("knowledge.projects", "Create project"),
                ("library.templates", "New prompt"),
                ("work.calendar", "New event"),
                ("create.design", "Coffee subscription"),
                ("work.workflows", "New workflow"),
                ("work.email", "Compose"),
            ]
            for w,h,touch in [(1440,900,False),(390,844,True)]:
                c = ctx(w,h,has_touch=touch,is_mobile=touch and w<500)
                p = c.new_page(); p.set_default_timeout(9000)
                errs=[]; p.on("pageerror", lambda e: errs.append(str(e)[:120]))
                login(p, furl, "fix34scr")
                for tool, name in plans:
                    if only and tool not in only.split(","): continue
                    try:
                        if not open_tool(p, tool): continue
                        p.wait_for_timeout(700)
                        ok = p.evaluate(r"""(n)=>{const r=document.querySelector('#toolViewBody');
                          const els=[...r.querySelectorAll('button,a[href],[role=button]')]
                            .filter(e=>e.checkVisibility()
                              &&(e.innerText||'').trim().replace(/\s+/g,' ').startsWith(n));
                          if(!els.length)return false; els[0].click(); return true;}""", name)
                        print(f"DEEP{w} {tool} click {name!r} ok={ok}", flush=True)
                        if not ok: continue
                        p.wait_for_timeout(1600)
                        show(f"DEEP{w} {tool}:{name}", p.evaluate(AUDIT, {"body": True}))
                        p.keyboard.press("Escape"); p.wait_for_timeout(400)
                    except Exception as e:
                        print("deep err", w, tool, name, str(e)[:140], flush=True)
                print(f"DEEP{w} pageerrors", errs[:3], flush=True); c.close()
        browser.close()

if __name__ == "__main__":
    harness.SHOTS = SHOTS; harness.run = run; harness.main()
