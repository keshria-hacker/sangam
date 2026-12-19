"""FIX45-C probe: fresh angles vs fix44.
Duplicate ids, dangling aria refs (controls/describedby/labelledby/
owns/activedescendant/errormessage/flowto), aria-hidden focusable,
table th scope/caption, list structure, inputmode/autocomplete/
spellcheck semantics, new-tab link warning, tablist semantics,
radio/checkbox group fieldset, duplicate accessible names,
empty heading/link/button, img alt quality, switch/pressed/expanded
state vs visual class, dialog labelling, live regions, select
placeholder option, details/summary, lang, zoom reflow 320,
landscape phone, focus obscured by sticky.
Modes: tools | settings | narrow(320) | landscape(844x390)
Env F45_ONLY, F45_W, F45_MODE
Run: TMPDIR=/dev/shm/sangam-fix45c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix45_screens.py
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
 if(!document.getElementById('f45-cv')){
   const st=document.createElement('style'); st.id='f45-cv';
   st.textContent='*{content-visibility:visible!important}';
   document.head.appendChild(st);}
 const vis=el=>{try{const r=el.getBoundingClientRect();
   return el.checkVisibility({checkOpacity:false})&&r.width>0&&r.height>0
     &&!el.closest('.sr-only')&&getComputedStyle(el).visibility!=='hidden';}catch(e){return false;}};
 const root=document.querySelector('#toolViewBody');
 const scope=(root&&root.checkVisibility()&&root.getBoundingClientRect().width>0)?root:document.body;
 const name=el=>{
   const al=el.getAttribute('aria-label'); if(al) return al.trim();
   const lb=el.getAttribute('aria-labelledby');
   if(lb) return lb.split(/\s+/).map(id=>document.getElementById(id)?.innerText||'').join(' ').trim();
   if(el.labels?.length) return [...el.labels].map(l=>l.innerText).join(' ').trim();
   return (el.innerText||el.value||el.title||el.placeholder||'').trim().replace(/\s+/g,' ');};
 const out={overflow:document.documentElement.scrollWidth-innerWidth};
 const add=(k,v)=>{v=[...new Set(v)]; if(v.length)out[k]=v.slice(0,16);};

 // duplicate ids in whole document
 const ids={}; for(const e of document.querySelectorAll('[id]')) ids[e.id]=(ids[e.id]||0)+1;
 add('dupIds',Object.entries(ids).filter(([,n])=>n>1).map(([i,n])=>i+' x'+n));

 // dangling aria idrefs
 const dang=[];
 for(const e of scope.querySelectorAll('*')){
   for(const a of ['aria-controls','aria-describedby','aria-labelledby','aria-owns','aria-activedescendant','aria-errormessage','aria-flowto','aria-details']){
     const v=e.getAttribute(a); if(!v)continue;
     for(const id of v.split(/\s+/)) if(id&&!document.getElementById(id))
       dang.push(a+'->'+id+' on "'+name(e).slice(0,24)+'" '+e.tagName);
   }
   const f=e.getAttribute('for'); if(f&&e.tagName==='LABEL'&&!document.getElementById(f))
     dang.push('label for->'+f+' "'+(e.innerText||'').trim().slice(0,24)+'"');
 }
 add('danglingRefs',dang);

 // aria-hidden containing focusable / inert mismatch
 const ahf=[];
 for(const e of scope.querySelectorAll('[aria-hidden="true"]')){
   for(const f of e.querySelectorAll('button,a[href],input,select,textarea,[tabindex]'))
     if(f.tabIndex>=0&&!f.disabled&&vis(f)) ahf.push('"'+name(f).slice(0,26)+'" in .'+(e.className||'').toString().slice(0,26));
   if(e.tabIndex>=0&&vis(e)) ahf.push('self "'+name(e).slice(0,26)+'"');
 }
 add('ariaHiddenFocusable',ahf);

 // positive tabindex
 add('positiveTabindex',[...scope.querySelectorAll('[tabindex]')].filter(e=>e.tabIndex>0&&vis(e))
   .map(e=>e.tabIndex+' "'+name(e).slice(0,26)+'"'));

 // tables: th scope, caption/aria-label, td-only header row
 const tab=[];
 for(const t of scope.querySelectorAll('table')){
   if(!vis(t))continue;
   const ths=[...t.querySelectorAll('th')];
   if(!ths.length) tab.push('table no th '+t.rows.length+' rows "'+(t.innerText||'').trim().slice(0,30)+'"');
   const noscope=ths.filter(h=>!h.getAttribute('scope')&&!h.id);
   if(noscope.length&&t.rows.length>2) tab.push('th no scope x'+noscope.length+' "'+noscope[0].innerText.trim().slice(0,24)+'"');
   if(!t.querySelector('caption')&&!t.getAttribute('aria-label')&&!t.getAttribute('aria-labelledby'))
     tab.push('table no caption/name "'+(ths[0]?.innerText||'').trim().slice(0,26)+'"');
 }
 add('tableSemantics',tab);

 // list structure: ul/ol direct non-li children; role=list children
 const lists=[];
 for(const l of scope.querySelectorAll('ul,ol,[role=list]')){
   if(!vis(l))continue;
   for(const c of l.children){
     if(!['LI','SCRIPT','TEMPLATE'].includes(c.tagName)&&c.getAttribute('role')!=='listitem'&&vis(c))
       lists.push(l.tagName+'>'+c.tagName+'.'+(c.className||'').toString().slice(0,24)+' "'+(c.innerText||'').trim().slice(0,24)+'"');
   }
 }
 add('listStructure',lists);

 // input semantics: type vs label/placeholder, inputmode, autocomplete, spellcheck
 const inp=[];
 for(const e of scope.querySelectorAll('input,textarea')){
   if(!vis(e)||['hidden','checkbox','radio','range','color','file','submit','button'].includes(e.type))continue;
   const n=name(e).toLowerCase(), ph=(e.placeholder||'').toLowerCase(), blob=n+' '+ph;
   if(e.tagName==='INPUT'){
     if(/\b(email|e-mail)\b/.test(blob)&&e.type!=='email') inp.push('email as type='+e.type+' "'+name(e).slice(0,28)+'"');
     if(/\b(phone|mobile number)\b/.test(blob)&&e.type!=='tel') inp.push('phone as type='+e.type+' "'+name(e).slice(0,28)+'"');
     if(/(web address|website|url|link to)/.test(blob)&&e.type!=='url'&&e.type!=='search'&&e.getAttribute('inputmode')!=='url') inp.push('url as type='+e.type+' "'+name(e).slice(0,28)+'"');
     if(e.type==='number'&&!e.getAttribute('inputmode')) inp.push('number no inputmode "'+name(e).slice(0,28)+'"');
     if(e.type==='password'&&!e.getAttribute('autocomplete')) inp.push('password no autocomplete "'+name(e).slice(0,28)+'"');
     if(/\b(username|user name)\b/.test(blob)&&e.getAttribute('autocomplete')!=='username'&&e.getAttribute('autocomplete')!=='off')
       inp.push('username autocomplete='+(e.getAttribute('autocomplete')||'none')+' "'+name(e).slice(0,28)+'"');
     if(/(api key|token|secret|password)/.test(blob)&&e.getAttribute('spellcheck')!=='false'&&e.type!=='password')
       inp.push('secret spellcheck on "'+name(e).slice(0,28)+'"');
     if(/(^|\b)(code|json|sql|regex|command|path|folder|file name|model id|model name)(\b|$)/.test(blob)
        &&e.getAttribute('spellcheck')!=='false'&&e.type!=='password')
       inp.push('code-ish spellcheck on "'+name(e).slice(0,30)+'"');
     if(e.type==='search'&&!e.getAttribute('enterkeyhint')) inp.push('search no enterkeyhint "'+name(e).slice(0,28)+'"');
     // min/max/step sanity
     if(e.type==='number'&&e.min!==''&&e.max!==''&&+e.min>+e.max) inp.push('number min>max "'+name(e).slice(0,24)+'"');
   }
 }
 add('inputSemantics',inp);

 // links: new tab warning, vague, empty, javascript href
 const links=[];
 for(const a of scope.querySelectorAll('a[href]')){
   if(!vis(a))continue;
   const t=name(a);
   if(!t) links.push('empty link href='+(a.getAttribute('href')||'').slice(0,34));
   if(a.target==='_blank'&&!/new (tab|window)|opens/i.test(t+' '+(a.title||'')))
     links.push('new-tab no warning "'+t.slice(0,30)+'"');
   if(/^javascript:/i.test(a.getAttribute('href')||'')) links.push('javascript: href "'+t.slice(0,24)+'"');
   if(a.getAttribute('href')==='#') links.push('href=# "'+t.slice(0,24)+'"');
 }
 add('linkIssues',links);

 // tablist semantics
 const tabs=[];
 for(const tl of scope.querySelectorAll('[role=tablist]')){
   if(!vis(tl))continue;
   const ts=[...tl.querySelectorAll('[role=tab]')];
   const sel=ts.filter(t=>t.getAttribute('aria-selected')==='true');
   if(sel.length!==1) tabs.push('tablist selected='+sel.length+'/'+ts.length+' "'+(ts[0]?name(ts[0]).slice(0,20):'')+'"');
   for(const t of ts){
     if(!t.hasAttribute('aria-selected')) tabs.push('tab no aria-selected "'+name(t).slice(0,24)+'"');
     const c=t.getAttribute('aria-controls');
     if(c&&document.getElementById(c)&&document.getElementById(c).getAttribute('role')!=='tabpanel')
       tabs.push('tab controls non-tabpanel "'+name(t).slice(0,24)+'"');
   }
 }
 // tab-like buttons: aria-selected outside tablist, role=tab outside tablist
 for(const t of scope.querySelectorAll('[role=tab]'))
   if(vis(t)&&!t.closest('[role=tablist]')) tabs.push('role=tab outside tablist "'+name(t).slice(0,24)+'"');
 add('tabSemantics',tabs);

 // radio groups without fieldset/legend or group label
 const groups={};
 for(const r of scope.querySelectorAll('input[type=radio]')){
   if(!vis(r)&&!r.closest('label'))continue;
   const k=r.name||'(unnamed)'; (groups[k]=groups[k]||[]).push(r);
 }
 const grp=[];
 for(const [k,rs] of Object.entries(groups)){
   if(rs.length<2)continue;
   const fs=rs[0].closest('fieldset');
   const labelled=fs&&fs.querySelector('legend')?.innerText.trim()
     ||rs[0].closest('[role=radiogroup],[role=group]')?.getAttribute('aria-label')
     ||rs[0].closest('[role=radiogroup],[role=group]')?.getAttribute('aria-labelledby');
   if(!labelled) grp.push('radio group "'+k+'" x'+rs.length+' no fieldset/group label, first "'+name(rs[0]).slice(0,22)+'"');
   if(!rs.some(r=>r.checked)) grp.push('radio group "'+k+'" none checked');
 }
 add('radioGroups',grp);

 // duplicate accessible names for different-looking controls (same name, diff title/class context)
 const byName={};
 for(const b of scope.querySelectorAll('button,a[href],[role=button]')){
   if(!vis(b))continue; const t=name(b); if(!t)continue;
   (byName[t]=byName[t]||[]).push(b);
 }
 const dup=[];
 for(const [t,bs] of Object.entries(byName)){
   if(bs.length>=3){
     const ctx=new Set(bs.map(b=>(b.closest('section,li,tr,form,div')?.querySelector('h2,h3,h4,legend')?.innerText||'').trim()));
     dup.push('"'+t.slice(0,28)+'" x'+bs.length+' contexts='+[...ctx].slice(0,3).join('/').slice(0,60));
   }
 }
 add('duplicateNames3plus',dup);

 // empty heading/button/summary, heading with only icon
 const empty=[];
 for(const e of scope.querySelectorAll('h1,h2,h3,h4,h5,h6,button,summary')){
   if(!vis(e))continue;
   if(!name(e)&&!(e.innerText||'').trim()) empty.push(e.tagName+' empty .'+(e.className||'').toString().slice(0,28));
 }
 add('emptyNamed',empty);

 // img alt quality
 const alt=[];
 for(const i of scope.querySelectorAll('img')){
   if(!vis(i))continue; const a=i.getAttribute('alt');
   if(a===null)continue;
   if(/^(image|picture|photo|img|icon|graphic|screenshot)( of)?$/i.test(a.trim())) alt.push('generic alt "'+a+'"');
   if(/\.(png|jpe?g|gif|webp|svg)$/i.test(a.trim())) alt.push('filename alt "'+a.slice(0,34)+'"');
   if(a.trim().length>150) alt.push('alt >150 chars '+a.trim().length);
 }
 add('altQuality',alt);

 // state mismatch: visual active/selected class vs aria-pressed/selected/expanded/current
 const state=[];
 for(const e of scope.querySelectorAll('button,a[href],[role=button],[role=tab]')){
   if(!vis(e))continue;
   const cls=(e.className||'').toString();
   const visual=/\b(active|selected|is-active|is-selected|current|on)\b/.test(cls);
   const aria=e.getAttribute('aria-pressed')==='true'||e.getAttribute('aria-selected')==='true'
     ||e.getAttribute('aria-current')||e.getAttribute('aria-checked')==='true';
   if(visual&&!aria&&!e.closest('[role=tablist]')&&e.getAttribute('role')!=='tab')
     state.push('visual '+cls.slice(0,34)+' no aria state "'+name(e).slice(0,26)+'"');
   if(e.hasAttribute('aria-expanded')&&!e.getAttribute('aria-controls'))
     state.push('aria-expanded no controls "'+name(e).slice(0,26)+'"='+e.getAttribute('aria-expanded'));
   if(e.getAttribute('aria-haspopup')&&!['true','menu','listbox','tree','grid','dialog'].includes(e.getAttribute('aria-haspopup')))
     state.push('aria-haspopup bad value '+e.getAttribute('aria-haspopup'));
 }
 add('stateMismatch',state);

 // dialogs visible: labelled, modal
 const dlg=[];
 for(const d of scope.querySelectorAll('dialog,[role=dialog],[role=alertdialog]')){
   if(!vis(d))continue;
   if(!name(d)) dlg.push('dialog unlabelled .'+(d.className||'').toString().slice(0,28));
 }
 add('dialogs',dlg);

 // live regions: assertive overuse, empty status with text elsewhere
 const live=[];
 for(const e of scope.querySelectorAll('[aria-live="assertive"],[role=alert]')){
   if(vis(e)&&(e.innerText||'').trim()) live.push('assertive/alert visible "'+e.innerText.trim().slice(0,34)+'"');
 }
 add('liveAssertive',live);

 // select: first option empty selectable placeholder, no label already covered; duplicate option text diff value
 const sel=[];
 for(const s of scope.querySelectorAll('select')){
   if(!vis(s))continue;
   const opts=[...s.options];
   const seen={};
   for(const o of opts){ if(seen[o.text]!==undefined&&seen[o.text]!==o.value) sel.push('dup option text "'+o.text.slice(0,24)+'" in "'+name(s).slice(0,22)+'"'); seen[o.text]=o.value; }
   if(opts.length&&opts[0].value===''&&!opts[0].disabled&&!/choose|select|pick|all|any|none/i.test(opts[0].text))
     sel.push('empty first option selectable "'+opts[0].text.slice(0,24)+'" in "'+name(s).slice(0,22)+'"');
 }
 add('selectIssues',sel);

 // details/summary structure
 const det=[];
 for(const d of scope.querySelectorAll('details')){
   if(!vis(d))continue;
   const s=d.querySelector(':scope > summary');
   if(!s) det.push('details no summary "'+(d.innerText||'').trim().slice(0,30)+'"');
   else if(!(s.innerText||'').trim()&&!s.getAttribute('aria-label')) det.push('summary empty');
 }
 add('detailsIssues',det);

 // lang: html lang present; foreign-script text without lang attr (sample)
 if(!document.documentElement.lang) out.noHtmlLang=1;

 // sticky/fixed elements that could obscure focused content (inventory)
 const sticky=[];
 for(const e of document.querySelectorAll('body *')){
   const s=getComputedStyle(e);
   if((s.position==='sticky'||s.position==='fixed')&&vis(e)){
     const r=e.getBoundingClientRect();
     if(r.height>0&&r.width>innerWidth*0.5) sticky.push(s.position+' '+Math.round(r.width)+'x'+Math.round(r.height)+' @'+Math.round(r.top)+' .'+(e.className||'').toString().slice(0,30));
   }
 }
 add('stickyBars',sticky.slice(0,8));

 // horizontal scroll containers without keyboard access (tabindex/role)
 const hscroll=[];
 for(const e of scope.querySelectorAll('*')){
   if(!vis(e))continue;
   if(e.scrollWidth>e.clientWidth+24&&['auto','scroll'].includes(getComputedStyle(e).overflowX)){
     if(e.tabIndex<0&&!e.getAttribute('role')&&!e.getAttribute('aria-label'))
       hscroll.push(e.tagName+'.'+(e.className||'').toString().slice(0,28)+' '+e.clientWidth+'/'+e.scrollWidth+' no tabindex/label');
   }
 }
 add('hScrollNoKeyboard',hscroll);
 return out;
}"""

def show(label, r):
    keep = {k: v for k, v in r.items() if v not in ([], 0, None, "")}
    print(f"\n== {label} {json.dumps(keep)}", flush=True)

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "fix45scr", "password": "Probe-Test-Password-123"})
    mode = os.environ.get("F45_MODE", "tools")
    only = os.environ.get("F45_ONLY", "")
    tools = [t for t in TOOLS if not only or t in only.split(",")]
    if mode == "narrow":
        sizes = [(320, 700)]
    elif mode == "landscape":
        sizes = [(844, 390)]
    else:
        sizes = [(int(x), 900 if int(x) > 500 else 844)
                 for x in os.environ.get("F45_W", "1440,390").split(",")]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h in sizes:
            c = browser.new_context(viewport={"width": w, "height": h},
                                    has_touch=w < 500, is_mobile=w < 500,
                                    service_workers="block")
            c.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            c.add_init_script(base.CLS_INIT)
            p = c.new_page(); p.set_default_timeout(9000)
            login(p, furl, "fix45scr")
            show(f"home@{w}x{h}", p.evaluate(AUDIT))
            if mode == "settings":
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
                c.close(); continue
            if mode == "seed":
                seeded = p.evaluate(r"""async () => {
                  const base=localStorage.getItem('sangam-api-base');
                  const tok=localStorage.getItem('sangam-access-token')||'';
                  const csrf=document.cookie.split('; ').find(r=>r.startsWith('sangam_csrf='))?.split('=')[1]||'';
                  const H={'Content-Type':'application/json',...(tok?{Authorization:'Bearer '+tok}:{}),...(csrf?{'X-CSRF-Token':csrf}:{})};
                  const long='A very long name that a real user might type without stopping at all for the college demo';
                  const tries=[
                    ['/notebooks',{title:long}],['/notebooks',{title:long}],
                    ['/prompts',{title:long,body:'Write '+'detailed things '.repeat(30)}],
                    ['/projects',{name:long,description:'desc '.repeat(40)}],
                    ['/projects',{name:long+' 2',description:'x'}],
                    ['/memory',{content:'Remember '+long,kind:'fact'}],
                    ['/automations',{name:long,trigger:'manual'}],
                    ['/automations',{name:long+' 2',trigger:'manual'}],
                    ['/agents',{name:long,role:'helper'}],
                    ['/agents',{name:long+' 2',role:'helper'}],
                    ['/workflows',{name:long,definition:{nodes:[],edges:[]}}],
                    ['/calendar/events',{title:long,start_at:'2026-12-20T10:00:00',end_at:'2026-12-20T11:00:00'}],
                    ['/todos',{title:long}],['/notes',{title:long,body:'body '.repeat(50)}],
                    ['/documents',{title:long,content:'# Hi\n'+'word '.repeat(100)}],
                    ['/skills',{name:long,description:'d '.repeat(30),instructions:'do it'}],
                  ];
                  const out=[];
                  for(const [path,body] of tries){
                    try{const r=await fetch(base+path,{method:'POST',headers:H,body:JSON.stringify(body)});
                      out.push(path+' '+r.status);}catch(e){out.push(path+' ERR');}
                  }
                  return out;}""")
                print("SEEDED", seeded, flush=True)
            for tool in tools:
                try:
                    if open_tool(p, tool):
                        show(f"{tool}@{w}x{h}", p.evaluate(AUDIT))
                        if mode == "keys":
                            p.evaluate("""()=>{const e=document.querySelector(
                              '#toolViewBody button,#toolViewBody input,#toolViewBody select,#toolViewBody a[href]');
                              e?.focus();}""")
                            seq=[]
                            for _ in range(45):
                                p.keyboard.press("Tab"); p.wait_for_timeout(70)
                                seq.append(p.evaluate("""()=>{
                                  const e=document.activeElement;
                                  if(!e||e===document.body)return 'BODY';
                                  const s=getComputedStyle(e), r=e.getBoundingClientRect();
                                  const ind=(s.outlineStyle!=='none'&&parseFloat(s.outlineWidth)>0)
                                    ||s.boxShadow!=='none';
                                  const top=document.querySelector('.mobile-topbar');
                                  const tr=top&&top.checkVisibility()?top.getBoundingClientRect():null;
                                  const obscured=tr&&r.top<tr.bottom-2&&r.bottom>tr.top&&r.top>=0;
                                  const hidden=!e.checkVisibility()||r.width===0;
                                  const name=(e.getAttribute('aria-label')||e.innerText||e.placeholder||e.title||'').trim().slice(0,30);
                                  return e.tagName+' "'+name+'" @'+Math.round(r.left)+','+Math.round(r.top)
                                    +(ind?'':' NO-IND')+(obscured?' UNDER-TOPBAR':'')
                                    +(hidden?' HIDDEN-FOCUS':'')
                                    +((r.bottom<0||r.top>innerHeight)?' OFFSCREEN':'');}"""))
                            bad=[x for x in seq if any(k in x for k in
                                 ('NO-IND','UNDER-TOPBAR','HIDDEN-FOCUS','OFFSCREEN'))]
                            print(f"\n== keys:{tool}@{w} bad={json.dumps(bad)}", flush=True)
                        if mode == "formerr":
                            btns=p.evaluate("""()=>[...document.querySelectorAll('#toolViewBody button')]
                              .filter(e=>e.checkVisibility()&&!e.disabled)
                              .map(e=>(e.innerText||'').trim())
                              .filter(t=>/^(save|create|add|connect|import|run|start|build|make|send|generate)\\b/i.test(t))
                              .slice(0,4)""")
                            for bt in btns:
                                try:
                                    p.evaluate("""(t)=>{const b=[...document.querySelectorAll('#toolViewBody button')]
                                      .find(e=>e.checkVisibility()&&!e.disabled&&(e.innerText||'').trim()===t);
                                      b?.click();}""", bt)
                                    p.wait_for_timeout(900)
                                    r=p.evaluate("""()=>{
                                      const inv=[...document.querySelectorAll('#toolViewBody [aria-invalid="true"]')]
                                        .map(e=>(e.getAttribute('aria-label')||e.placeholder||e.id||e.tagName)
                                          +(e.getAttribute('aria-describedby')||e.getAttribute('aria-errormessage')
                                            ?'':' NO-DESC'));
                                      const ae=document.activeElement;
                                      const toast=[...document.querySelectorAll('.toast,[class*=toast]')]
                                        .filter(e=>e.checkVisibility()).map(e=>e.innerText.trim().slice(0,60));
                                      const alerts=[...document.querySelectorAll('#toolViewBody [role=alert],#toolViewBody [role=status]')]
                                        .filter(e=>e.checkVisibility()&&e.innerText.trim())
                                        .map(e=>e.getAttribute('role')+': '+e.innerText.trim().slice(0,60));
                                      return {notes:[...document.querySelectorAll('#toolViewBody .sg-field-error')]
                                        .filter(e=>e.checkVisibility()).map(e=>e.innerText.trim()),
                                        overflow:document.documentElement.scrollWidth-innerWidth,
                                        invalid:inv,focus:ae?(ae.tagName+' "'+(ae.getAttribute('aria-label')||ae.innerText||ae.placeholder||'').trim().slice(0,30)+'"'):'none',
                                        toast,alerts:alerts.slice(0,4)};}""")
                                    print(f"\n== formerr:{tool} click[{bt}]@{w} {json.dumps(r)}", flush=True)
                                    p.keyboard.press("Escape"); p.wait_for_timeout(300)
                                except Exception as e:
                                    print("formerr err",tool,bt,str(e)[:100])
                        if mode in ("seed", "interact"):
                            # open disclosure/menu buttons one at a time, audit open state
                            labels = p.evaluate("""()=>[...document.querySelectorAll(
                              '#toolViewBody button[aria-expanded="false"],#toolViewBody summary')]
                              .filter(e=>e.checkVisibility()).slice(0,8)
                              .map(e=>(e.getAttribute('aria-label')||e.innerText||'').trim().slice(0,40))""")
                            for i, lab in enumerate(labels):
                                try:
                                    p.evaluate("""(i)=>{const els=[...document.querySelectorAll(
                                      '#toolViewBody button[aria-expanded="false"],#toolViewBody summary')]
                                      .filter(e=>e.checkVisibility()); els[i]?.click();}""", i)
                                    p.wait_for_timeout(650)
                                    show(f"{tool}:open[{lab}]@{w}", p.evaluate(AUDIT))
                                    p.keyboard.press("Escape"); p.wait_for_timeout(250)
                                except Exception as e:
                                    print("open err", tool, lab, str(e)[:100])
                except Exception as e:
                    print("err", tool, w, str(e)[:140], flush=True)
            c.close()
        browser.close()

if __name__ == "__main__":
    harness.run = run
    harness.main()
