"""FIX33-C probe: non-chat screens, NEW angles vs fix29-32.
label-in-name (WCAG 2.5.3), duplicate accessible names, table semantics,
link safety (_blank rel, href=#, vague link text), non-semantic clickables,
keyboard-unreachable scroll regions, media/canvas/iframe labels,
ARIA role completeness (tab/switch/menu/dialog/progressbar),
deep inner states (doc editor, sheet, slides, automation builder),
long user content. Composer untouched.
Run: TMPDIR=/dev/shm/s33c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix33_screens.py
Env: F33_MODE=tools|deep|focus|verify  F33_ONLY=tool,tool
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix29_screens as f29
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F33_SHOTS", "/dev/shm/s33c/shots"))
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
   ||el.placeholder||el.title||'').trim().replace(/\s+/g,' ').slice(0,46);
 const _tv=document.querySelector('#toolViewBody');
 const root=(!forceBody&&_tv&&_tv.checkVisibility()&&_tv.getBoundingClientRect().width>0)?_tv:document.body;
 const spill=[];
 for(const e of root.querySelectorAll('*')){
   if(!vis(e))continue; const r=e.getBoundingClientRect();
   if(r.right<=innerWidth+2&&r.left>=-2)continue;
   let n=e.parentElement,sc=false;
   while(n&&n!==root){if(['auto','scroll'].includes(getComputedStyle(n).overflowX)){sc=true;break;}n=n.parentElement;}
   if(sc)continue;
   spill.push((nm(e)||e.tagName+'.'+(e.className||'').toString().slice(0,26))+' L'+Math.round(r.left)+' R'+Math.round(r.right)+'/'+innerWidth);
   if(spill.length>7)break;}
 // label-in-name: visible text not contained in aria-label
 const labelInName=[];
 for(const e of root.querySelectorAll('button,a[href],[role=button],[role=tab],[role=switch],[role=checkbox],[role=menuitem]')){
   if(!vis(e))continue;
   const aria=(e.getAttribute('aria-label')||'').trim().toLowerCase();
   const txt=(e.innerText||'').trim().replace(/\s+/g,' ').toLowerCase();
   if(aria&&txt&&txt.length>=2&&!aria.includes(txt.replace(/[^a-z0-9 ]/g,'').trim().slice(0,24)))
     labelInName.push('"'+txt.slice(0,30)+'" vs aria "'+aria.slice(0,40)+'"');
 }
 // duplicate accessible names among buttons (same name, likely diff action)
 const nameCount={};
 for(const e of root.querySelectorAll('button,[role=button]')){
   if(!vis(e))continue; const n=nm(e).toLowerCase();
   if(n)nameCount[n]=(nameCount[n]||0)+1;
 }
 const dupNames=Object.entries(nameCount).filter(([n,c])=>c>1&&!/^(close|remove|delete|edit|open|copy|download|more|options|menu|dismiss|expand|collapse)/.test(n))
   .map(([n,c])=>n.slice(0,34)+' x'+c);
 // icon-only buttons: no visible text, check title tooltip for sighted users
 const iconNoTitle=[];
 for(const e of root.querySelectorAll('button,[role=button]')){
   if(!vis(e))continue;
   const txt=(e.innerText||'').trim();
   if(!txt&&!e.title)iconNoTitle.push(nm(e)||e.className.toString().slice(0,26));
 }
 // tables
 const tableIssues=[];
 for(const t of root.querySelectorAll('table')){
   if(!vis(t))continue;
   const rows=t.querySelectorAll('tr').length, ths=t.querySelectorAll('th');
   const cap=t.querySelector('caption');
   if(rows>1&&ths.length===0)tableIssues.push('no th rows='+rows+' first='+(t.innerText||'').trim().slice(0,30));
   else if(ths.length>1&&[...ths].some(h=>!h.getAttribute('scope')))
     tableIssues.push('th no scope x'+ths.length+' first='+(ths[0].innerText||'').trim().slice(0,24));
   if(rows>2&&!cap&&!t.getAttribute('aria-label')&&!t.getAttribute('aria-labelledby'))
     tableIssues.push('no caption/label rows='+rows+' first='+(t.innerText||'').trim().slice(0,30));
 }
 // links
 const linkIssues=[];
 for(const a of root.querySelectorAll('a')){
   if(!vis(a))continue;
   const href=a.getAttribute('href')||'';
   const txt=(a.innerText||'').trim().replace(/\s+/g,' ');
   if(a.target==='_blank'&&!/\b(noopener|noreferrer)\b/.test(a.rel||''))
     linkIssues.push('_blank no rel: '+txt.slice(0,28)+' '+href.slice(0,40));
   if(href==='#'||href.startsWith('javascript:'))
     linkIssues.push('dead href: '+txt.slice(0,28));
   if(/^(learn more|click here|here|more|read more|details|link|this|go)$/i.test(txt)&&!a.getAttribute('aria-label'))
     linkIssues.push('vague link: '+txt);
   if(!txt&&!a.getAttribute('aria-label')&&!a.title&&!a.querySelector('img[alt]:not([alt=""])'))
     linkIssues.push('nameless link: '+href.slice(0,44));
 }
 // non-semantic clickables + tabindex misuse
 const clickIssues=[];
 for(const e of root.querySelectorAll('[onclick]')){
   if(!vis(e))continue;
   if(!/^(BUTTON|A|INPUT|SELECT|TEXTAREA|SUMMARY|LABEL)$/.test(e.tagName)
      &&!e.getAttribute('role'))
     clickIssues.push('onclick '+e.tagName+'.'+(e.className||'').toString().slice(0,24)+' "'+nm(e).slice(0,26)+'"');
 }
 for(const e of root.querySelectorAll('[role=button],[role=tab],[role=menuitem],[role=switch],[role=checkbox],[role=option]')){
   if(!vis(e)||/^(BUTTON|A|INPUT)$/.test(e.tagName))continue;
   if(e.tabIndex<0&&!e.closest('[role=tablist],[role=menu],[role=listbox]'))
     clickIssues.push('role='+e.getAttribute('role')+' not focusable "'+nm(e).slice(0,26)+'"');
 }
 for(const e of root.querySelectorAll('[tabindex="0"]')){
   if(!vis(e))continue;
   if(/^(DIV|SPAN|P|LI|SECTION|ARTICLE)$/.test(e.tagName)&&!e.getAttribute('role')
      &&!e.getAttribute('aria-label')&&!/scroll|region|panel|list|grid|editor|canvas|preview/i.test(e.className||''))
     clickIssues.push('tabindex0 bare '+e.tagName+'.'+(e.className||'').toString().slice(0,24)+' "'+nm(e).slice(0,26)+'"');
 }
 // scroll regions keyboard-unreachable
 const scrollIssues=[];
 for(const e of root.querySelectorAll('*')){
   if(!vis(e))continue;
   const s=getComputedStyle(e);
   const canY=['auto','scroll'].includes(s.overflowY)&&e.scrollHeight>e.clientHeight+24;
   const canX=['auto','scroll'].includes(s.overflowX)&&e.scrollWidth>e.clientWidth+24;
   if(!canY&&!canX)continue;
   if(e===root||e.id==='toolViewBody')continue;
   // if it contains focusable children, keyboard users can tab through content
   const focusable=e.querySelector('button,a[href],input,select,textarea,[tabindex="0"]');
   if(e.tabIndex>=0||focusable)continue;
   scrollIssues.push((e.className||e.tagName).toString().slice(0,30)+' '+(canX?'X':'')+(canY?'Y':'')
     +' "'+(e.innerText||'').trim().slice(0,26)+'"');
   if(scrollIssues.length>6)break;
 }
 // media labels
 const mediaIssues=[];
 for(const e of root.querySelectorAll('video,audio')){
   if(!vis(e))continue;
   if(!e.getAttribute('aria-label')&&!e.getAttribute('aria-labelledby')&&!e.title)
     mediaIssues.push(e.tagName+' no label controls='+e.controls);
 }
 for(const e of root.querySelectorAll('canvas')){
   if(!vis(e))continue;
   const r=e.getBoundingClientRect();
   if(r.width<40||r.height<40)continue;
   if(e.getAttribute('role')!=='img'&&!e.getAttribute('aria-label')&&!(e.textContent||'').trim()
      &&e.getAttribute('aria-hidden')!=='true')
     mediaIssues.push('canvas '+Math.round(r.width)+'x'+Math.round(r.height)+' .'+(e.className||'').toString().slice(0,24)+' no role/label/fallback');
 }
 for(const e of root.querySelectorAll('iframe')){
   if(!vis(e))continue;
   if(!e.title)mediaIssues.push('iframe no title '+(e.src||'').slice(0,44));
 }
 for(const e of root.querySelectorAll('img')){
   if(!vis(e))continue;
   if(e.alt===null)mediaIssues.push('img no alt '+(e.src||'').slice(-36));
 }
 // ARIA role completeness
 const ariaIssues=[];
 for(const e of root.querySelectorAll('[role=tab]')){
   if(!vis(e))continue;
   if(e.getAttribute('aria-selected')===null)ariaIssues.push('tab no aria-selected "'+nm(e).slice(0,26)+'"');
 }
 for(const e of root.querySelectorAll('[role=switch],[role=checkbox],[role=radio]')){
   if(!vis(e)||e.tagName==='INPUT')continue;
   if(e.getAttribute('aria-checked')===null)ariaIssues.push(e.getAttribute('role')+' no aria-checked "'+nm(e).slice(0,26)+'"');
 }
 for(const e of root.querySelectorAll('[role=progressbar]')){
   if(!vis(e))continue;
   if(e.getAttribute('aria-valuenow')===null&&e.getAttribute('aria-valuetext')===null)
     ariaIssues.push('progressbar no valuenow "'+nm(e).slice(0,26)+'"');
 }
 for(const e of root.querySelectorAll('[role=dialog],[role=alertdialog]')){
   if(!vis(e))continue;
   if(!e.getAttribute('aria-label')&&!e.getAttribute('aria-labelledby'))
     ariaIssues.push('dialog no label .'+(e.className||'').toString().slice(0,24));
 }
 for(const e of root.querySelectorAll('[aria-haspopup]')){
   if(!vis(e))continue;
   if(e.getAttribute('aria-expanded')===null)
     ariaIssues.push('haspopup no expanded "'+nm(e).slice(0,26)+'"');
 }
 for(const e of root.querySelectorAll('[role=menuitem]')){
   if(!vis(e))continue;
   if(!e.closest('[role=menu],[role=menubar]'))ariaIssues.push('menuitem outside menu "'+nm(e).slice(0,26)+'"');
 }
 // status dots: tiny colored element, no text/aria, not aria-hidden
 const dotIssues=[];
 for(const e of root.querySelectorAll('[class*=dot],[class*=status]')){
   if(!vis(e)||e.children.length)continue;
   const r=e.getBoundingClientRect();
   const txt=(e.innerText||'').trim();
   if(r.width<=14&&r.height<=14&&!txt&&!e.getAttribute('aria-label')&&!e.title
      &&e.getAttribute('aria-hidden')!=='true'){
     const par=e.parentElement, ptxt=par?(par.innerText||'').trim():'';
     if(ptxt.length<3)dotIssues.push('.'+(e.className||'').toString().slice(0,28)+' parent:"'+ptxt.slice(0,20)+'"');
   }
   if(dotIssues.length>5)break;
 }
 return {overflow:document.documentElement.scrollWidth-innerWidth,spill,
   labelInName:[...new Set(labelInName)].slice(0,8),dupNames:dupNames.slice(0,8),
   iconNoTitle:[...new Set(iconNoTitle)].slice(0,10),
   tableIssues:[...new Set(tableIssues)].slice(0,8),
   linkIssues:[...new Set(linkIssues)].slice(0,8),
   clickIssues:[...new Set(clickIssues)].slice(0,10),
   scrollIssues,mediaIssues:[...new Set(mediaIssues)].slice(0,8),
   ariaIssues:[...new Set(ariaIssues)].slice(0,10),dotIssues};
}"""

def show(label, r):
    keep = {k: v for k, v in r.items() if v not in ([], 0, None, "")}
    if keep:
        print(f"\n== {label} {json.dumps(keep)}", flush=True)

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "fix33scr", "password": "Probe-Test-Password-123"})
    mode = os.environ.get("F33_MODE", "tools")
    only = os.environ.get("F33_ONLY", "")
    tools = [t for t in TOOLS if not only or t in only.split(",")]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        def ctx(w=1440, h=900, **kw):
            c = browser.new_context(viewport={"width": w, "height": h},
                                    service_workers="block", **kw)
            c.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            return c
        if mode in ("tools", "verify"):
            widths = [(1440,900,False),(390,844,True)] if mode=="tools" else \
                [(320,700,True),(390,844,True),(1440,900,False)]
            for w,h,touch in widths:
                c = ctx(w,h,has_touch=touch,is_mobile=touch and w<500)
                p = c.new_page(); p.set_default_timeout(9000)
                errs=[]; p.on("pageerror", lambda e: errs.append(str(e)[:120]))
                login(p, furl, "fix33scr")
                for tool in tools:
                    try:
                        if open_tool(p, tool):
                            p.wait_for_timeout(600)
                            show(f"W{w} {tool}", p.evaluate(AUDIT, {}))
                    except Exception as e:
                        print("err", w, tool, str(e)[:130], flush=True)
                print(f"W{w} pageerrors", errs[:4]); c.close()
        elif mode == "deep":
            # inner editor/builder states: click primary create/open controls
            plans = [
                ("create.documents", ["New document","New","Create","Blank document","Write"]),
                ("create.data", ["New spreadsheet","New sheet","New","Create","Blank"]),
                ("create.design", ["New design","New","Create","Blank"]),
                ("create.diagrams", ["New diagram","New","Create"]),
                ("create.poster", ["New poster","New","Create"]),
                ("create.media", ["New","Create","Record","Edit"]),
                ("create.image", ["Generate","Create"]),
                ("create.voice", ["Record","New","Create"]),
                ("work.automations", ["New automation","Create automation","New","Create"]),
                ("work.workflows", ["New workflow","New","Create"]),
                ("knowledge.projects", ["New project","New","Create"]),
                ("knowledge.files", ["Upload","New","Create"]),
                ("library.templates", []),
                ("work.calendar", ["New event","Add event","New","Add"]),
                ("work.email", ["Compose","New","Write"]),
                ("create.studio", ["New","Create"]),
            ]
            for w,h,touch in [(1440,900,False),(390,844,True)]:
                c = ctx(w,h,has_touch=touch,is_mobile=touch and w<500)
                p = c.new_page(); p.set_default_timeout(9000)
                errs=[]; p.on("pageerror", lambda e: errs.append(str(e)[:120]))
                login(p, furl, "fix33scr")
                for tool, names in plans:
                    if only and tool not in only.split(","): continue
                    try:
                        if not open_tool(p, tool): continue
                        p.wait_for_timeout(600)
                        # list primary buttons for the record
                        btns = p.evaluate(r"""()=>{const r=document.querySelector('#toolViewBody');
                          return [...r.querySelectorAll('button')].filter(e=>e.checkVisibility())
                            .map(e=>(e.innerText||e.getAttribute('aria-label')||'').trim().replace(/\s+/g,' ').slice(0,34))
                            .filter(Boolean).slice(0,26);}""")
                        print(f"DEEP{w} {tool} buttons={btns}", flush=True)
                        clicked = None
                        for name in names:
                            ok = p.evaluate(r"""(n)=>{const r=document.querySelector('#toolViewBody');
                              const els=[...r.querySelectorAll('button,a[href],[role=button]')]
                                .filter(e=>e.checkVisibility()
                                  &&((e.innerText||'').trim().replace(/\s+/g,' ')===n
                                     ||(e.innerText||'').trim().replace(/\s+/g,' ').startsWith(n+' ')));
                              if(!els.length)return false; els[0].click(); return true;}""", name)
                            if ok: clicked = name; break
                        if clicked:
                            p.wait_for_timeout(1400)
                            print(f"DEEP{w} {tool} clicked={clicked!r}", flush=True)
                            show(f"DEEP{w} {tool}:inner", p.evaluate(AUDIT, {"body": True}))
                            # any dialog that opened: check focus inside + Escape return
                            print(f"DEEP{w} {tool} focus", p.evaluate(r"""()=>{const e=document.activeElement;
                              const dlg=document.querySelector('[role=dialog],[role=alertdialog],dialog[open]');
                              return {active:(e.getAttribute&& (e.getAttribute('aria-label')||e.id))||e.tagName,
                                dialog: dlg?{label:dlg.getAttribute('aria-label'),
                                  labelledby:dlg.getAttribute('aria-labelledby'),
                                  modal:dlg.getAttribute('aria-modal'),
                                  containsFocus:dlg.contains(e)}:null};}"""), flush=True)
                            p.keyboard.press("Escape"); p.wait_for_timeout(500)
                    except Exception as e:
                        print("deep err", w, tool, str(e)[:140], flush=True)
                print(f"DEEP{w} pageerrors", errs[:4]); c.close()
        elif mode == "deep2":
            plans = [
                ("create.documents", "New blank"),
                ("create.documents", "Monthly budget"),
                ("create.documents", "Lesson slides"),
                ("create.documents", "Diagram starter"),
                ("work.automations", "New automation"),
                ("knowledge.projects", "Create project"),
                ("library.templates", "New prompt"),
                ("work.calendar", "New event"),
                ("create.design", "Coffee subscription"),
            ]
            for w,h,touch in [(1440,900,False),(390,844,True)]:
                c = ctx(w,h,has_touch=touch,is_mobile=touch and w<500)
                p = c.new_page(); p.set_default_timeout(9000)
                errs=[]; p.on("pageerror", lambda e: errs.append(str(e)[:120]))
                login(p, furl, "fix33scr")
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
                        print(f"DEEP2-{w} {tool} click {name!r} ok={ok}", flush=True)
                        if not ok: continue
                        p.wait_for_timeout(1600)
                        show(f"DEEP2-{w} {tool}:{name}", p.evaluate(AUDIT, {"body": True}))
                        print(f"DEEP2-{w} {tool}:{name} state", p.evaluate(r"""()=>{
                          const e=document.activeElement;
                          const heads=[...document.querySelectorAll('#toolViewBody h2,#toolViewBody h3')]
                            .filter(x=>x.checkVisibility()).map(x=>x.innerText.trim().slice(0,34)).slice(0,5);
                          const inputs=[...document.querySelectorAll('#toolViewBody input,#toolViewBody textarea,#toolViewBody select,[contenteditable=true]')]
                            .filter(x=>x.checkVisibility()).length;
                          return {active:(e.getAttribute&&(e.getAttribute('aria-label')||e.placeholder||e.id))||e.tagName,
                            heads, inputs};}"""), flush=True)
                        p.keyboard.press("Escape"); p.wait_for_timeout(400)
                    except Exception as e:
                        print("deep2 err", w, tool, name, str(e)[:140], flush=True)
                # settings: every category with new audit
                try:
                    p.keyboard.press("Control+,"); p.wait_for_timeout(1400)
                    cats = p.evaluate(r"""()=>[...document.querySelectorAll('#spCats button')]
                      .filter(e=>e.checkVisibility())
                      .map(e=>(e.innerText||'').trim().replace(/\s+/g,' ').slice(0,34))""")
                    print(f"DEEP2-{w} settings cats={cats}", flush=True)
                    for name in cats:
                        p.evaluate(r"""(n)=>{const els=[...document.querySelectorAll('#spCats button')]
                          .filter(e=>e.checkVisibility()&&(e.innerText||'').trim().replace(/\s+/g,' ').startsWith(n));
                          els[0]?.click();}""", name)
                        p.wait_for_timeout(750)
                        show(f"DEEP2-{w} settings:{name}", p.evaluate(AUDIT, {"body": True}))
                    p.keyboard.press("Escape"); p.wait_for_timeout(400)
                except Exception as e:
                    print("settings err", w, str(e)[:140], flush=True)
                print(f"DEEP2-{w} pageerrors", errs[:4]); c.close()
        elif mode == "check":
            c = ctx(1440,900); p = c.new_page(); p.set_default_timeout(9000)
            errs=[]; p.on("pageerror", lambda e: errs.append(str(e)[:120]))
            login(p, furl, "fix33scr")
            # verify fixes + contexts
            if open_tool(p, "create.diagrams"):
                p.wait_for_timeout(600)
                print("CHECK diagrams more", p.evaluate(r"""()=>[...document.querySelectorAll('#toolViewBody button')]
                  .filter(e=>e.checkVisibility()&&(e.innerText||'').includes('More'))
                  .map(e=>({t:e.innerText.trim(),aria:e.getAttribute('aria-label')}))"""), flush=True)
            if open_tool(p, "library.extensions"):
                p.wait_for_timeout(900)
                print("CHECK extensions showmore", p.evaluate(r"""()=>[...document.querySelectorAll('.sg-more-btn')]
                  .map(e=>({t:e.innerText.trim(),aria:e.getAttribute('aria-label'),
                    vis:e.checkVisibility(),h:Math.round(e.getBoundingClientRect().height)}))"""), flush=True)
                print("CHECK extensions iconbtns", p.evaluate(r"""()=>[...document.querySelectorAll('#toolViewBody button')]
                  .filter(e=>!(e.innerText||'').trim()).slice(0,8)
                  .map(e=>({aria:e.getAttribute('aria-label'),title:e.title,
                    text:(e.textContent||'').trim().slice(0,30),vis:e.checkVisibility(),
                    h:Math.round(e.getBoundingClientRect().height),
                    cv:getComputedStyle(e).contentVisibility}))"""), flush=True)
            if open_tool(p, "library.reference"):
                p.wait_for_timeout(700)
                print("CHECK reference segments", p.evaluate(r"""()=>[...document.querySelectorAll('[data-ref-kind]')]
                  .map(e=>({t:e.innerText.trim(),aria:e.getAttribute('aria-label')}))"""), flush=True)
            if open_tool(p, "work.agents"):
                p.wait_for_timeout(900)
                print("CHECK agents tabs", p.evaluate(r"""()=>[...document.querySelectorAll('#toolViewBody [role=tab]')]
                  .filter(e=>e.checkVisibility()).map(e=>e.innerText.trim())"""), flush=True)
            # documents editor via New blank menu
            if open_tool(p, "create.documents"):
                p.wait_for_timeout(700)
                p.evaluate("()=>document.querySelector('#createNewBtn')?.click()")
                p.wait_for_timeout(600)
                print("CHECK newblank menu", p.evaluate(r"""()=>[...document.querySelectorAll('#createNewMenu [role=menuitem],#createNewMenu button')]
                  .filter(e=>e.checkVisibility()).map(e=>e.innerText.trim().slice(0,34))"""), flush=True)
                p.evaluate(r"""()=>{const els=[...document.querySelectorAll('#createNewMenu [role=menuitem],#createNewMenu button')]
                  .filter(e=>e.checkVisibility()); els[0]?.click();}""")
                p.wait_for_timeout(1800)
                show("CHECK doc-editor", p.evaluate(AUDIT, {"body": True}))
                print("CHECK doc-editor state", p.evaluate(r"""()=>{
                  const e=document.activeElement;
                  return {active:(e.getAttribute&&(e.getAttribute('aria-label')||e.placeholder||e.id))||e.tagName,
                    heads:[...document.querySelectorAll('#toolViewBody h2,#toolViewBody h3')]
                      .filter(x=>x.checkVisibility()).map(x=>x.innerText.trim().slice(0,34)).slice(0,6),
                    btns:[...document.querySelectorAll('#toolViewBody button')]
                      .filter(x=>x.checkVisibility())
                      .map(x=>(x.innerText||x.getAttribute('aria-label')||'').trim().replace(/\s+/g,' ').slice(0,30))
                      .filter(Boolean).slice(0,30)};}"""), flush=True)
            # activity offscreen focus recheck
            if open_tool(p, "work.activity"):
                p.wait_for_timeout(900)
                print("CHECK activity focus", p.evaluate(r"""async()=>{
                  const els=[...document.querySelectorAll('#toolViewBody button,#toolViewBody a[href]')]
                    .filter(e=>e.checkVisibility()&&(e.innerText||'').includes('See saved outputs'));
                  if(!els.length)return 'not found';
                  els[0].focus();
                  await new Promise(r=>setTimeout(r,2600));
                  const r=els[0].getBoundingClientRect();
                  const chain=[]; let n=els[0];
                  while(n&&n!==document.body){const s=getComputedStyle(n);
                    chain.push((n.id||n.className||n.tagName).toString().slice(0,28)
                      +' ovY='+s.overflowY+' cv='+s.contentVisibility
                      +' sh='+n.scrollHeight+' ch='+n.clientHeight+' st='+Math.round(n.scrollTop));
                    n=n.parentElement;}
                  return {top:Math.round(r.top),bottom:Math.round(r.bottom),vh:innerHeight,
                    active:document.activeElement===els[0],chain};}"""), flush=True)
                print("CHECK activity heights", p.evaluate(r"""()=>{
                  const root=[...document.querySelectorAll('#toolViewBody .library')].find(e=>e.getBoundingClientRect().height>0);
                  if(!root)return null;
                  return [...root.children].map(e=>({cls:(e.className||e.tagName).toString().slice(0,30),
                    id:e.id,h:Math.round(e.getBoundingClientRect().height),
                    head:(e.querySelector('h3')?.innerText||'').slice(0,30)}));}"""), flush=True)
                print("CHECK quality heights", p.evaluate(r"""()=>{
                  const q=document.querySelector('#qualityLoop');
                  if(!q)return null;
                  return [...q.children].map(e=>({tag:e.tagName,cls:(e.className||'').toString().slice(0,26),
                    h:Math.round(e.getBoundingClientRect().height),
                    t:(e.innerText||'').trim().slice(0,44)}));}"""), flush=True)
                # extensions card structure for Show more context
                if open_tool(p, "library.extensions"):
                    p.wait_for_timeout(800)
                    print("CHECK ext card", p.evaluate(r"""()=>{const b=document.querySelector('.sg-more-btn');
                      if(!b)return null; const chain=[];let n=b;
                      while(n&&n.id!=='toolViewBody'){chain.push(n.tagName+'.'+(n.className||'').toString().slice(0,34));n=n.parentElement;}
                      const card=b.closest('[class*="card"]');
                      return {chain,cardHead:card?[...card.querySelectorAll('h2,h3,h4,strong')]
                        .map(e=>e.textContent.trim().slice(0,40)):null,
                        prevText:(b.previousElementSibling?.textContent||'').trim().slice(0,60)};}"""), flush=True)
            print("CHECK pageerrors", errs[:3]); c.close()
            # settings 390 notifications dup context
            c = ctx(390,844,has_touch=True,is_mobile=True)
            p = c.new_page(); p.set_default_timeout(9000)
            login(p, furl, "fix33scr"); p.wait_for_timeout(600)
            p.keyboard.press("Control+,"); p.wait_for_timeout(1400)
            print("CHECK settings390 notifications", p.evaluate(r"""()=>[...document.querySelectorAll('button')]
              .filter(e=>e.checkVisibility()&&((e.getAttribute('aria-label')||e.innerText||'').trim().toLowerCase()==='notifications'))
              .map(e=>({cls:e.className.toString().slice(0,40),
                parent:(e.parentElement.className||'').toString().slice(0,40),
                rect:(()=>{const r=e.getBoundingClientRect();return [Math.round(r.left),Math.round(r.top),Math.round(r.width),Math.round(r.height)];})()}))"""), flush=True)
            c.close()
        elif mode == "focus":
            # tab walk per tool: focused element must show a visible ring
            for w,h,touch in [(1440,900,False)]:
                c = ctx(w,h)
                p = c.new_page(); p.set_default_timeout(9000)
                login(p, furl, "fix33scr")
                for tool in tools:
                    try:
                        if not open_tool(p, tool): continue
                        p.wait_for_timeout(500)
                        p.evaluate("()=>{document.querySelector('#toolViewBody')?.focus?.();}")
                        bad=[]; seen=[]
                        for i in range(28):
                            p.keyboard.press("Tab"); p.wait_for_timeout(90)
                            r = p.evaluate(r"""()=>{const e=document.activeElement;
                              if(!e||e===document.body)return null;
                              const s=getComputedStyle(e);
                              const ring=(s.outlineStyle!=='none'&&parseFloat(s.outlineWidth)>0)
                                ||s.boxShadow!=='none';
                              const rect=e.getBoundingClientRect();
                              return {name:(e.getAttribute('aria-label')||e.innerText||e.placeholder||e.id||e.tagName)
                                  .toString().trim().replace(/\s+/g,' ').slice(0,34),
                                ring, outline:s.outlineStyle+'/'+s.outlineWidth,
                                inTool:!!e.closest('#toolViewBody'),
                                offscreen:rect.bottom<0||rect.top>innerHeight};}""")
                            if not r: continue
                            seen.append(r["name"])
                            if r["inTool"] and not r["ring"]:
                                bad.append(r["name"]+" outline="+r["outline"])
                            if r["offscreen"]:
                                bad.append("OFFSCREEN "+r["name"])
                        if bad:
                            print(f"\n== FOCUS {tool} no-ring={list(dict.fromkeys(bad))[:10]}", flush=True)
                        else:
                            print(f"FOCUS {tool} ok stops={len(seen)}", flush=True)
                    except Exception as e:
                        print("focus err", tool, str(e)[:130], flush=True)
                c.close()
        browser.close()

if __name__ == "__main__":
    harness.SHOTS = SHOTS; harness.run = run; harness.main()
