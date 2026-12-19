"""FIX44-C probe: screens/content/buttons/a11y, fresh angles vs fix43.
Heading order/landmarks/skip-link, placeholder-only + required markers,
vague button verbs, color-only status, svg/canvas/img names,
range/progress/meter semantics, infinite animation, title-only info,
target spacing/overlap, same-row button height variance, full text
contrast AA + placeholder contrast, tiny text/line-height, truncation
without full text, form implicit-submit buttons, input name attrs.
Modes: tools (1440,390) | tablet (1024,768) | dark | spacing
(WCAG text-spacing override + pseudo-localisation +40%) | rtl |
forced (forced-colors) | motion (reduced-motion) | focus (tab walk).
Run: TMPDIR=/dev/shm/sangam-fix44c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix44_screens.py
Env: F44_ONLY=tool,.. F44_W=1440,390 F44_MODE=tools
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix11_chatbox as harness
import probe_fix29_screens as f29
import probe_fix8_uiux as base
from playwright.sync_api import sync_playwright
TOOLS = f29.TOOLS
login, open_tool = f29.login, f29.open_tool

AUDIT = r"""() => {
 // content-visibility:auto cards report empty innerText / estimated
 // rects while skipped; force visible so layout measured is true.
 if(!document.getElementById('f44-cv')){
   const st=document.createElement('style'); st.id='f44-cv';
   st.textContent='*{content-visibility:visible!important}';
   document.head.appendChild(st);
 }
 const vis=el=>{try{const r=el.getBoundingClientRect();
   return el.checkVisibility({checkOpacity:false})&&r.width>0&&r.height>0
     &&!el.closest('[inert],.sr-only')
     &&getComputedStyle(el).visibility!=='hidden';}catch(e){return false;}};
 const root=document.querySelector('#toolViewBody');
 const scope=(root&&root.checkVisibility()&&root.getBoundingClientRect().width>0)?root:document.body;
 const name=el=>{
   const al=el.getAttribute('aria-label'); if(al) return al.trim();
   const lb=el.getAttribute('aria-labelledby');
   if(lb) return lb.split(/\s+/).map(id=>document.getElementById(id)?.innerText||'').join(' ').trim();
   if(el.labels?.length) return [...el.labels].map(l=>l.innerText).join(' ').trim();
   return (el.innerText||el.value||el.title||el.placeholder||'').trim().replace(/\s+/g,' ');};
 const out={overflow:document.documentElement.scrollWidth-innerWidth};
 const add=(k,v)=>{v=[...new Set(v)]; if(v.length)out[k]=v.slice(0,14);};
 const inter=[...scope.querySelectorAll('button,a[href],[role=button],summary,input,select,textarea,[tabindex]')].filter(vis);

 // 1. heading order skips + landmarks (document level, once per screen)
 const heads=[...document.querySelectorAll('h1,h2,h3,h4,h5,h6')].filter(vis)
   .map(h=>({lv:+h.tagName[1],t:h.innerText.trim().slice(0,34)}));
 const skips=[];
 for(let i=1;i<heads.length;i++)
   if(heads[i].lv>heads[i-1].lv+1) skips.push('h'+heads[i-1].lv+'->h'+heads[i].lv+' "'+heads[i].t+'"');
 add('headingSkip',skips);
 const mains=[...document.querySelectorAll('main,[role=main]')].filter(vis);
 if(mains.length!==1) out.mainLandmarks=mains.length;
 const navs=[...document.querySelectorAll('nav,[role=navigation]')].filter(vis);
 const unnamedNav=navs.filter(n=>!n.getAttribute('aria-label')&&!n.getAttribute('aria-labelledby'));
 if(navs.length>1&&unnamedNav.length) out.unnamedNavs=unnamedNav.length+'/'+navs.length;
 const skip=[...document.querySelectorAll('a[href^="#"]')]
   .find(a=>/skip/i.test(a.innerText||a.getAttribute('aria-label')||''));
 if(!skip) out.noSkipLink=1;
 else if(!document.querySelector(skip.getAttribute('href'))) out.skipLinkBroken=skip.getAttribute('href');

 // 2. placeholder-only labels, required marker, input name, implicit submit
 const phOnly=[],req=[],noName=[],implicitSubmit=[],invalidNoDesc=[];
 for(const e of scope.querySelectorAll('input,select,textarea')){
   if(!vis(e)||['hidden','checkbox','radio','range','color','file','submit','button'].includes(e.type))continue;
   const labelled=(e.labels&&e.labels.length)||e.getAttribute('aria-label')||e.getAttribute('aria-labelledby');
   if(!labelled) phOnly.push((e.placeholder?'ph-only ':'unlabelled ')+'"'+(e.placeholder||e.id||e.type).slice(0,30)+'"');
   if(e.required){
     const lab=e.labels?.[0]?.innerText||'';
     const visibleCue=/[*]|required/i.test(lab)
       ||/required/i.test(e.placeholder||'')
       ||(e.nextElementSibling?.classList.contains('sg-required-mark'));
     if(!visibleCue&&e.getAttribute('aria-required')!=='true')
       req.push('"'+name(e).slice(0,30)+'"');
   }
   if(e.closest('form')&&!e.getAttribute('name')) noName.push('"'+name(e).slice(0,26)+'"');
   if(e.getAttribute('aria-invalid')==='true'&&!e.getAttribute('aria-describedby')
      &&!e.getAttribute('aria-errormessage'))
     invalidNoDesc.push('"'+name(e).slice(0,26)+'"');
 }
 for(const b of scope.querySelectorAll('form button')){
   if(vis(b)&&!b.getAttribute('type')) implicitSubmit.push('"'+name(b).slice(0,26)+'"');
 }
 add('placeholderOnly',phOnly); add('requiredUnmarked',req);
 add('formInputNoName',noName); add('implicitSubmitBtn',implicitSubmit);
 add('invalidNoErrorAssoc',invalidNoDesc);

 // 3. vague button/link verbs without context
 const vague=[];
 for(const b of scope.querySelectorAll('button,a[href],[role=button]')){
   if(!vis(b))continue;
   const t=name(b);
   if(/^(ok|okay|submit|click here|here|more|yes|no|go|do it|apply|save|delete|remove|open|close|edit|add|create|start|run|send|download|upload|copy|clear|reset|refresh|check|test|generate|build|convert|search|find|view|show|hide|expand|collapse|details|options|settings|back|next|continue|cancel|done|confirm|try again|retry)$/i.test(t)
      &&!b.getAttribute('aria-label')&&!b.title)
     vague.push('"'+t+'" .'+(b.className||'').toString().slice(0,26));
 }
 add('vagueVerbNoContext',vague);

 // 4. color-only status dots/badges; svg/canvas/img naming
 const colorOnly=[];
 for(const e of scope.querySelectorAll('[class*=dot],[class*=status],[class*=badge],[class*=pill],[class*=chip]')){
   if(!vis(e))continue;
   const t=(e.innerText||'').trim();
   if(!t&&!e.getAttribute('aria-label')&&!e.title&&e.getAttribute('aria-hidden')!=='true'
      &&e.getBoundingClientRect().width<=28)
     colorOnly.push('.'+(e.className||'').toString().slice(0,36)+' bg='+getComputedStyle(e).backgroundColor);
 }
 add('colorOnlyStatus',colorOnly);
 const media=[];
 for(const e of scope.querySelectorAll('img,svg,canvas,[role=img]')){
   if(!vis(e))continue;
   if(e.tagName==='IMG'&&!e.hasAttribute('alt')) media.push('img no alt '+(e.src||'').slice(-30));
   if(e.tagName==='svg'&&!e.closest('button,a,[role=button]')
      &&e.getAttribute('aria-hidden')!=='true'&&!e.querySelector('title')
      &&!e.getAttribute('aria-label')&&e.getAttribute('role')!=='presentation')
     media.push('svg unnamed .'+(e.className.baseVal||e.className||'').toString().slice(0,30));
   if(e.tagName==='CANVAS'&&!e.getAttribute('aria-label')&&e.getAttribute('role')!=='img'
      &&!(e.innerText||'').trim()&&e.getAttribute('aria-hidden')!=='true')
     media.push('canvas no fallback .'+(e.className||'').toString().slice(0,30));
   if(e.getAttribute('role')==='img'&&!name(e)) media.push('role=img unnamed '+e.tagName);
 }
 add('mediaNaming',media);

 // 5. range/progress/meter/switch semantics
 const sem=[];
 for(const e of scope.querySelectorAll('input[type=range],progress,meter,[role=progressbar],[role=slider],[role=switch],[role=meter]')){
   if(!vis(e))continue;
   if(!name(e)&&!(e.labels&&e.labels.length)) sem.push(e.tagName+'/'+(e.getAttribute('role')||e.type)+' unlabelled');
   if(e.getAttribute('role')==='switch'&&!e.hasAttribute('aria-checked'))
     sem.push('switch no aria-checked "'+name(e).slice(0,24)+'"');
   if((e.getAttribute('role')==='progressbar'||e.tagName==='PROGRESS')
      &&e.value===undefined&&!e.hasAttribute('aria-valuenow'))
     sem.push('progress no value "'+name(e).slice(0,24)+'"');
 }
 add('widgetSemantics',sem);

 // 6. infinite animation / autoplay / title-only info
 const motion=[];
 for(const e of scope.querySelectorAll('*')){
   if(!vis(e))continue;
   const s=getComputedStyle(e);
   if(s.animationName!=='none'&&s.animationIterationCount==='infinite'
      &&!e.closest('[class*=spinner],[class*=loading],[class*=skeleton],[aria-busy=true]'))
     motion.push('infinite '+s.animationName+' .'+(e.className||'').toString().slice(0,30));
   if((e.tagName==='VIDEO'||e.tagName==='AUDIO')&&e.autoplay&&!e.muted)
     motion.push('autoplay w/sound '+e.tagName);
 }
 add('motionAutoplay',motion);
 const titleOnly=[];
 for(const e of scope.querySelectorAll('[title]')){
   if(!vis(e)||e.closest('button,a,input,select,textarea,[tabindex]'))continue;
   if(e.title.trim().length>3&&!(e.innerText||'').trim())
     titleOnly.push(e.tagName+'.'+(e.className||'').toString().slice(0,28)+' "'+e.title.slice(0,34)+'"');
 }
 add('titleOnlyInfo',titleOnly);

 // 7. target spacing: overlapping interactives + cramped neighbours
 const clipRect=e=>{let r=e.getBoundingClientRect();
   let {left,top,right,bottom}=r;
   for(let n=e.parentElement;n;n=n.parentElement){
     const s=getComputedStyle(n);
     if(['auto','scroll','hidden','clip'].includes(s.overflowX)
        ||['auto','scroll','hidden','clip'].includes(s.overflowY)){
       const c=n.getBoundingClientRect();
       left=Math.max(left,c.left); right=Math.min(right,c.right);
       top=Math.max(top,c.top); bottom=Math.min(bottom,c.bottom);
     }
   }
   return {left,top,right,bottom,width:right-left,height:bottom-top};};
 const boxes=inter.filter(e=>!e.disabled&&e.tabIndex>=0&&e.type!=='checkbox'&&e.type!=='radio')
   .map(e=>({e,r:clipRect(e),full:e.getBoundingClientRect(),n:name(e).slice(0,22)}))
   .filter(b=>b.r.width>0&&b.r.height>0&&b.r.height>=b.full.height*0.8
     &&b.r.width>=b.full.width*0.8);
 const overlap=[],cramped=[];
 for(let i=0;i<boxes.length;i++)for(let j=i+1;j<boxes.length;j++){
   const a=boxes[i],b=boxes[j];
   if(a.e.contains(b.e)||b.e.contains(a.e))continue;
   const ox=Math.min(a.r.right,b.r.right)-Math.max(a.r.left,b.r.left);
   const oy=Math.min(a.r.bottom,b.r.bottom)-Math.max(a.r.top,b.r.top);
   if(ox>4&&oy>4) overlap.push('"'+a.n+'" x "'+b.n+'" '+Math.round(ox)+'x'+Math.round(oy));
   else if(oy>8&&ox>-4&&ox<=0&&(a.r.height<40||b.r.height<40))
     cramped.push('"'+a.n+'"~"'+b.n+'" gap '+Math.round(-ox)+'px h '+Math.round(a.r.height)+'/'+Math.round(b.r.height));
 }
 add('targetOverlap',overlap); add('targetCramped',cramped);

 // 8. same-row button height variance (placement, nothing random)
 const rows={};
 for(const b of boxes){
   if(b.e.tagName!=='BUTTON')continue;
   const k=Math.round(b.r.top/6)*6;
   (rows[k]=rows[k]||[]).push(b);
 }
 const rowVar=[];
 for(const [k,bs] of Object.entries(rows)){
   if(bs.length<3)continue;
   const hs=bs.map(b=>Math.round(b.r.height));
   if(Math.max(...hs)-Math.min(...hs)>=8)
     rowVar.push('row@'+k+' '+bs.map(b=>'"'+b.n+'" '+Math.round(b.r.height)).join(' | ').slice(0,150));
 }
 add('rowButtonHeightVariance',rowVar);

 // 9. text contrast AA (leaf text) + tiny text + line-height
 const parse=c=>{const m=(c||'').match(/rgba?\(([^)]+)\)/);if(!m)return null;
   const p=m[1].split(',').map(Number);return{r:p[0],g:p[1],b:p[2],a:p[3]===undefined?1:p[3]};};
 const lum=c=>{const f=v=>{v/=255;return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4);};
   return 0.2126*f(c.r)+0.7152*f(c.g)+0.0722*f(c.b);};
 const ratio=(x,y)=>{const a=lum(x),b=lum(y);return (Math.max(a,b)+0.05)/(Math.min(a,b)+0.05);};
 const effBg=el=>{let n=el,acc=null;
   while(n&&n!==document.documentElement){
     const c=parse(getComputedStyle(n).backgroundColor);
     if(c&&c.a>0){if(!acc)acc={...c};
       else acc={r:acc.r*acc.a+c.r*(1-acc.a),g:acc.g*acc.a+c.g*(1-acc.a),
                 b:acc.b*acc.a+c.b*(1-acc.a),a:acc.a+c.a*(1-acc.a)};
       if(acc.a>=0.99)return acc;}
     n=n.parentElement;}
   return acc?{r:acc.r*acc.a+255*(1-acc.a),g:acc.g*acc.a+255*(1-acc.a),b:acc.b*acc.a+255*(1-acc.a),a:1}
             :{r:255,g:255,b:255,a:1};};
 const lowC=[],tiny=[],tight=[];
 for(const e of scope.querySelectorAll('p,span,li,label,button,a,small,td,th,h1,h2,h3,h4,div,summary')){
   if(!vis(e)||e.children.length)continue;
   const t=(e.innerText||'').trim(); if(t.length<3)continue;
   if(e.closest('[disabled],[aria-disabled=true]'))continue;
   const s=getComputedStyle(e), fs=parseFloat(s.fontSize);
   if(fs<11.5) tiny.push(fs+'px "'+t.slice(0,30)+'"');
   const lh=parseFloat(s.lineHeight);
   if(e.tagName==='P'&&t.length>90&&lh&&lh/fs<1.35) tight.push((lh/fs).toFixed(2)+' "'+t.slice(0,30)+'"');
   const fg=parse(s.color); if(!fg)continue;
   const bg=effBg(e);
   const mixed={r:fg.r*fg.a+bg.r*(1-fg.a),g:fg.g*fg.a+bg.g*(1-fg.a),b:fg.b*fg.a+bg.b*(1-fg.a)};
   const large=fs>=24||(fs>=18.66&&+s.fontWeight>=700);
   const need=large?3:4.5, r=ratio(mixed,bg);
   if(r<need-0.05) lowC.push(r.toFixed(2)+':1 '+fs+'px "'+t.slice(0,32)+'" fg='+s.color);
 }
 add('textContrastAA',lowC); add('tinyText',tiny); add('tightLineHeight',tight);

 // 10. truncation hiding text with no full-text route
 const trunc=[];
 for(const e of scope.querySelectorAll('button,a,span,div,td,li,label,p')){
   if(!vis(e))continue;
   const s=getComputedStyle(e);
   if(s.textOverflow==='ellipsis'&&e.scrollWidth>e.clientWidth+4){
     const full=(e.innerText||'').trim();
     if(full&&e.title!==full&&name(e)!==full&&!e.getAttribute('aria-label'))
       trunc.push(Math.round(e.clientWidth)+'/'+e.scrollWidth+' "'+full.slice(0,40)+'"');
   }
 }
 add('truncationNoFullText',trunc);

 // 11. targets 40/44 (re-measure) + disabled reasons (re-measure)
 const minH=innerWidth<500?44:40, small=[];
 for(const e of inter){
   if(e.disabled||e.tabIndex<0)continue;
   if(e.tagName==='A'&&e.closest('p,li,td'))continue;
   if(e.type==='checkbox'||e.type==='radio'){
     const lab=e.closest('label')||(e.id&&document.querySelector('label[for="'+e.id+'"]'));
     const r=(lab||e).getBoundingClientRect();
     if(r.height<minH-0.5)small.push('choice '+Math.round(r.width)+'x'+Math.round(r.height)+' "'+name(e).slice(0,28)+'"');
     continue;}
   if(e.type==='range'||e.type==='color'||e.type==='file')continue;
   const r=e.getBoundingClientRect();
   if(r.height<minH-0.5||r.width<24)
     small.push(Math.round(r.width)+'x'+Math.round(r.height)+' "'+name(e).slice(0,28)+'" .'+(e.className||'').toString().slice(0,24));
 }
 add('smallTargets',small);
 const dis=[];
 for(const e of scope.querySelectorAll('button[disabled],input[disabled],select[disabled],textarea[disabled],[aria-disabled="true"]')){
   if(!vis(e))continue;
   if(e.title||e.getAttribute('aria-describedby'))continue;
   const par=e.closest('label,div,section,form,li');
   const hint=par?[...par.querySelectorAll('small,.hint,.field-hint,[class*=hint],[class*=note]')]
     .some(h=>vis(h)&&h.innerText.trim().length>8):false;
   if(!hint)dis.push('"'+name(e).slice(0,34)+'"');
 }
 add('disabledNoReason',dis);
 return out;
}"""

SPACING = r"""() => {
 // WCAG 1.4.12 text-spacing override, then measure clipping/overflow
 const st=document.createElement('style'); st.id='f44-spacing';
 st.textContent='*{line-height:1.5!important;letter-spacing:.12em!important;'
  +'word-spacing:.16em!important}p{margin-bottom:2em!important}';
 document.head.appendChild(st);
 const clipped=[];
 for(const e of document.querySelectorAll('#toolViewBody button,#toolViewBody label,#toolViewBody a')){
   const r=e.getBoundingClientRect(); if(!r.width||!e.checkVisibility())continue;
   const s=getComputedStyle(e);
   if(s.overflow==='hidden'&&e.scrollHeight>e.clientHeight+6&&(e.innerText||'').trim()&&r.width>4&&!e.closest('.sr-only'))
     clipped.push(e.clientHeight+'/'+e.scrollHeight+' "'+e.innerText.trim().slice(0,34)+'"');
 }
 const ov=document.documentElement.scrollWidth-innerWidth;
 st.remove();
 return {spacingOverflow:ov,spacingClipped:[...new Set(clipped)].slice(0,10)};
}"""

PSEUDO = r"""() => {
 // pseudo-localisation: +40% length on button/label/heading text
 const els=[...document.querySelectorAll('#toolViewBody button,#toolViewBody label,#toolViewBody h2,#toolViewBody h3')];
 const saved=[];
 for(const e of els){
   for(const n of e.childNodes){
     if(n.nodeType===3&&n.textContent.trim().length>2){
       saved.push([n,n.textContent]);
       n.textContent=n.textContent.trim()+' '+'x'.repeat(Math.ceil(n.textContent.trim().length*0.4));
     }
   }
 }
 const clipped=[];
 for(const e of els){
   const r=e.getBoundingClientRect(); if(!r.width||!e.checkVisibility())continue;
   if(e.scrollWidth>e.clientWidth+6&&getComputedStyle(e).overflowX==='hidden'&&r.width>4&&!e.closest('.sr-only'))
     clipped.push(e.clientWidth+'/'+e.scrollWidth+' "'+(e.innerText||'').trim().slice(0,36)+'"');
 }
 const ov=document.documentElement.scrollWidth-innerWidth;
 for(const [n,t] of saved)n.textContent=t;
 return {pseudoOverflow:ov,pseudoClipped:[...new Set(clipped)].slice(0,10)};
}"""

def show(label, r):
    keep = {k: v for k, v in r.items() if v not in ([], 0, None, "")}
    print(f"\n== {label} {json.dumps(keep)}", flush=True)

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "fix44scr", "password": "Probe-Test-Password-123"})
    mode = os.environ.get("F44_MODE", "tools")
    only = os.environ.get("F44_ONLY", "")
    tools = [t for t in TOOLS if not only or t in only.split(",")]
    widths = [int(x) for x in os.environ.get(
        "F44_W", "1024,768" if mode == "tablet" else "1440,390").split(",")]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        def ctx(w=1440, h=900, **kw):
            c = browser.new_context(viewport={"width": w, "height": h},
                                    has_touch=w < 500, is_mobile=w < 500,
                                    service_workers="block", **kw)
            c.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            c.add_init_script(base.CLS_INIT)
            return c
        kw = {}
        if mode == "dark":
            kw["color_scheme"] = "dark"
        if mode == "forced":
            kw["forced_colors"] = "active"
        if mode == "motion":
            kw["reduced_motion"] = "reduce"
        if mode == "settings":
            for w in widths:
                c = ctx(w, 900 if w > 500 else 844, **kw)
                p = c.new_page(); p.set_default_timeout(9000)
                login(p, furl, "fix44scr")
                if open_tool(p, "settings.models"):
                    cats = p.evaluate("""()=>[...document.querySelectorAll(
                      '[data-settings-cat],[data-cat],[class*=settings-nav] button,[class*=settings] [role=tab]')]
                      .filter(e=>e.checkVisibility())
                      .map(e=>e.dataset.settingsCat||e.dataset.cat||e.innerText.trim()).slice(0,30)""")
                    print("SETTINGS CATS", w, cats, flush=True)
                    show(f"settings@{w}", p.evaluate(AUDIT))
                    for cat in cats:
                        try:
                            p.evaluate("""(cat)=>{const els=[...document.querySelectorAll(
                              '[data-settings-cat],[data-cat],[class*=settings-nav] button,[class*=settings] [role=tab]')];
                              const el=els.find(e=>(e.dataset.settingsCat||e.dataset.cat||e.innerText.trim())===cat);
                              el?.click();}""", cat)
                            p.wait_for_timeout(900)
                            show(f"settings:{cat}@{w}", p.evaluate(AUDIT))
                        except Exception as e:
                            print("cat err", cat, str(e)[:120])
                c.close()
            browser.close(); return
        for w in widths:
            c = ctx(w, 900 if w > 500 else 844, **kw)
            p = c.new_page(); p.set_default_timeout(9000)
            login(p, furl, "fix44scr")
            if mode == "dark":
                p.evaluate("""()=>{document.documentElement.dataset.theme='dark';
                  localStorage.setItem('sangam-theme','dark');}""")
                p.wait_for_timeout(600)
            if mode == "rtl":
                p.evaluate("()=>{document.documentElement.dir='rtl';}")
                p.wait_for_timeout(400)
            show(f"home@{w}", p.evaluate(AUDIT))
            if mode == "focus":
                # tab walk: record focus sequence + visible indicator
                seq = []
                for _ in range(28):
                    p.keyboard.press("Tab"); p.wait_for_timeout(120)
                    seq.append(p.evaluate("""()=>{
                      const e=document.activeElement; if(!e||e===document.body)return 'BODY';
                      const s=getComputedStyle(e);
                      const ind=(s.outlineStyle!=='none'&&parseFloat(s.outlineWidth)>0)
                        ||s.boxShadow!=='none';
                      const r=e.getBoundingClientRect();
                      return e.tagName+' "'+(e.getAttribute('aria-label')||e.innerText||e.placeholder||'').trim().slice(0,26)
                        +'" @'+Math.round(r.left)+','+Math.round(r.top)
                        +(ind?'':' NO-INDICATOR')
                        +((r.bottom<0||r.top>innerHeight)?' OFFSCREEN':'');}"""))
                print(f"\n== focusWalk@{w} " + json.dumps(seq), flush=True)
            for tool in tools:
                try:
                    if open_tool(p, tool):
                        if mode == "rtl":
                            p.evaluate("()=>{document.documentElement.dir='rtl';}")
                            p.wait_for_timeout(300)
                        show(f"{tool}@{w}", p.evaluate(AUDIT))
                        if os.environ.get("F44_DEBUG"):
                            print("DEBUG", tool, w, p.evaluate("""()=>{
                              const b=document.querySelector('#secCatalog .btn');
                              if(!b)return 'no btn';
                              const s=getComputedStyle(b), r=b.getBoundingClientRect();
                              return {h:r.height,w:r.width,minH:s.minHeight,pad:s.padding,
                                fs:s.fontSize,box:s.boxSizing,density:document.body.dataset.density,
                                cls:b.className,parent:b.parentElement.className,
                                liH:b.parentElement.getBoundingClientRect().height,
                                rules:(()=>{const out=[];
                                  const walk=(rules,cond)=>{for(const r of rules){
                                    if(r.selectorText&&r.style.minHeight){
                                      try{if(b.matches(r.selectorText))
                                        out.push(cond+' '+r.selectorText+' => '+r.style.minHeight);}catch(e){}}
                                    if(r.cssRules&&r.cssRules.length)walk(r.cssRules,(cond?cond+' ':'')+(r.conditionText||''));}};
                                  for(const sh of document.styleSheets){try{walk(sh.cssRules,'');}catch(e){}}
                                  return out;})()};}"""), flush=True)
                        if mode == "spacing":
                            show(f"{tool}@{w}:spacing", p.evaluate(SPACING))
                            show(f"{tool}@{w}:pseudo", p.evaluate(PSEUDO))
                except Exception as e:
                    print("err", tool, w, str(e)[:140], flush=True)
            c.close()
        browser.close()

if __name__ == "__main__":
    harness.run = run
    harness.main()
