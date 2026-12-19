"""FIX38-C probe: screens/a11y new angles vs fix37.
Angles: WCAG 1.4.12 text-spacing override clipping/spill, reduced-motion
animations still running, heading-order skips + multiple h1, table header
semantics, required-field indication (visual vs aria), input type/
autocomplete semantics (email/url/tel as text), fine-pointer 24px AA
target size+spacing, link not-color-alone, progressbar/meter/slider
values, combobox/listbox/menu/tab ARIA wiring, dialog naming, focus
obscured by sticky/fixed chrome on Tab walk, meta viewport zoom lock,
placeholder contrast, selection/ caret, scrollable-region keyboard access
(tabindex on overflow containers), details/summary, fieldset/legend for
radio/checkbox groups.
Run: TMPDIR=/dev/shm/fix38c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix38_screens.py
Env: F38_MODE=census|spacing|motion|tabwalk  F38_ONLY=tool,tool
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
 const vis=el=>{try{const r=el.getBoundingClientRect();
   return el.checkVisibility({checkOpacity:false})&&r.width>0&&r.height>0
     &&!el.closest('[aria-hidden="true"],[inert],.sr-only')
     &&getComputedStyle(el).visibility!=='hidden';}catch(e){return false;}};
 const nm=el=>(el.getAttribute('aria-label')||el.innerText||el.value
   ||el.placeholder||el.title||'').trim().replace(/\s+/g,' ').slice(0,46);
 const root=document.querySelector('#toolViewBody');
 const scope=(root&&root.checkVisibility()&&root.getBoundingClientRect().width>0)?root:document.body;
 const out={};
 // headings order
 const heads=[...scope.querySelectorAll('h1,h2,h3,h4,h5,h6')].filter(vis)
   .map(e=>[+e.tagName[1],(e.innerText||'').trim().slice(0,30)]);
 const skips=[]; let prev=0;
 for(const [lvl,t] of heads){ if(prev&&lvl>prev+1)skips.push('h'+prev+'->h'+lvl+' "'+t+'"'); prev=lvl; }
 if(skips.length)out.headingSkips=skips.slice(0,6);
 const h1=heads.filter(h=>h[0]===1).length; if(h1>1)out.multipleH1=h1;
 // tables
 const tbl=[];
 for(const t of scope.querySelectorAll('table')){ if(!vis(t))continue;
   const ths=t.querySelectorAll('th').length, rows=t.querySelectorAll('tr').length;
   const cap=t.querySelector('caption')?.innerText||t.getAttribute('aria-label')||'';
   if(rows>1&&!ths)tbl.push('no th rows'+rows+' "'+cap.slice(0,24)+'"');
   const noscope=[...t.querySelectorAll('th')].filter(e=>!e.getAttribute('scope')&&!e.id).length;
   if(noscope)tbl.push(noscope+' th no scope/id "'+cap.slice(0,24)+'"'); }
 if(tbl.length)out.tables=[...new Set(tbl)].slice(0,6);
 // required indication
 const req=[];
 for(const e of scope.querySelectorAll('input,select,textarea')){
   if(!vis(e)||e.type==='hidden')continue;
   const lab=e.labels?.[0]?.innerText||e.getAttribute('aria-label')||'';
   const star=/\*/.test(lab);
   if(star&&!e.required&&e.getAttribute('aria-required')!=='true')
     req.push('star-no-required "'+nm(e).slice(0,30)+'"');
   if(e.required&&lab&&!/required|\*/i.test(lab)&&e.type!=='checkbox')
     req.push('required-no-visual "'+lab.trim().slice(0,34)+'"'); }
 if(req.length)out.required=[...new Set(req)].slice(0,8);
 // input semantics: email/url/tel/phone/password-ish as text, autocomplete
 const sem=[];
 for(const e of scope.querySelectorAll('input')){
   if(!vis(e))continue;
   const hint=((e.name||'')+' '+(e.id||'')+' '+(e.labels?.[0]?.innerText||'')+' '+(e.placeholder||'')).toLowerCase();
   if(/\be-?mail\b/.test(hint)&&e.type!=='email'&&e.type!=='hidden')
     sem.push('email-as-'+e.type+' "'+nm(e).slice(0,30)+'" ac='+(e.autocomplete||'-'));
   if(/\b(phone|mobile|telephone)\b/.test(hint)&&e.type==='text')
     sem.push('tel-as-text "'+nm(e).slice(0,30)+'"');
   if(/\b(url|website|link)\b/.test(hint)&&e.type==='text'&&/https?:|www\./.test(e.placeholder||''))
     sem.push('url-as-text "'+nm(e).slice(0,30)+'"');
   if(e.type==='email'&&!e.autocomplete)sem.push('email-no-autocomplete "'+nm(e).slice(0,26)+'"');
   if(/password/.test(hint)&&e.type!=='password')sem.push('password-as-'+e.type+' "'+nm(e).slice(0,26)+'"');
 }
 if(sem.length)out.inputSemantics=[...new Set(sem)].slice(0,8);
 // fine-pointer 24px AA target (visual box, no halo credit here: flag <24 both dims)
 const small=[];
 for(const e of scope.querySelectorAll('button,a[href],[role=button],input[type=checkbox],input[type=radio],summary')){
   if(!vis(e)||e.disabled||e.closest('.switch'))continue; const r=e.getBoundingClientRect();
   if(r.width<24||r.height<24)small.push('"'+nm(e).slice(0,26)+'" '+Math.round(r.width)+'x'+Math.round(r.height)
     +' .'+(e.className||'').toString().slice(0,24)); }
 for(const e of scope.querySelectorAll('.switch-track')){
   if(!vis(e))continue; const r=e.getBoundingClientRect();
   if(r.width<24||r.height<24)small.push('switch-track '+Math.round(r.width)+'x'+Math.round(r.height)); }
 if(small.length)out.targetUnder24=[...new Set(small)].slice(0,10);
 // links in prose: distinguishable beyond color?
 const links=[];
 for(const e of scope.querySelectorAll('p a[href],li a[href],td a[href]')){
   if(!vis(e))continue; const s=getComputedStyle(e);
   const deco=s.textDecorationLine;
   if(!deco||deco==='none')links.push('"'+nm(e).slice(0,30)+'" deco='+deco+' color='+s.color); }
 if(links.length)out.proseLinksNoUnderline=[...new Set(links)].slice(0,6);
 // progress/meter/slider/combobox/tab/menu/dialog wiring
 const wire=[];
 for(const e of scope.querySelectorAll('[role=progressbar],[role=meter],progress,meter')){
   if(!vis(e))continue;
   if(!e.getAttribute('aria-label')&&!e.getAttribute('aria-labelledby')&&!e.labels?.length)
     wire.push(e.tagName+'/'+(e.getAttribute('role')||'')+' unnamed'); }
 for(const e of scope.querySelectorAll('input[type=range]')){
   if(!vis(e))continue;
   if(!e.getAttribute('aria-label')&&!e.labels?.length)wire.push('range unnamed "'+(e.name||'')+'"'); }
 for(const e of scope.querySelectorAll('[role=combobox]')){
   if(!vis(e))continue;
   if(!e.getAttribute('aria-controls')&&!e.getAttribute('aria-owns'))wire.push('combobox no controls "'+nm(e).slice(0,24)+'"');
   if(e.getAttribute('aria-expanded')===null)wire.push('combobox no expanded "'+nm(e).slice(0,24)+'"'); }
 for(const e of scope.querySelectorAll('[role=tab]')){
   if(!vis(e))continue;
   if(e.getAttribute('aria-selected')===null)wire.push('tab no selected "'+nm(e).slice(0,24)+'"'); }
 for(const e of scope.querySelectorAll('dialog,[role=dialog],[role=alertdialog]')){
   if(!vis(e))continue;
   if(!e.getAttribute('aria-label')&&!e.getAttribute('aria-labelledby')&&!e.querySelector('h1,h2,h3'))
     wire.push('dialog unnamed'); }
 for(const e of scope.querySelectorAll('[aria-haspopup]')){
   if(!vis(e))continue;
   if(e.getAttribute('aria-expanded')===null&&e.getAttribute('aria-haspopup')!=='dialog')
     wire.push('haspopup='+e.getAttribute('aria-haspopup')+' no expanded "'+nm(e).slice(0,24)+'"'); }
 if(wire.length)out.ariaWiring=[...new Set(wire)].slice(0,10);
 // radio/checkbox groups without fieldset
 const grp={};
 for(const e of scope.querySelectorAll('input[type=radio]')){
   if(!vis(e)||!e.name)continue; (grp[e.name]=grp[e.name]||[]).push(e); }
 const nogroup=Object.entries(grp).filter(([,v])=>v.length>1&&!v[0].closest('fieldset,[role=radiogroup]'))
   .map(([n,v])=>'radio group "'+n+'" x'+v.length+' no fieldset');
 if(nogroup.length)out.groups=nogroup.slice(0,6);
 // scrollable regions not keyboard focusable (overflow auto/scroll, content taller, no focusable child)
 const scr=[];
 for(const e of scope.querySelectorAll('div,section,ul,pre')){
   if(!vis(e))continue; const s=getComputedStyle(e);
   if(!['auto','scroll'].includes(s.overflowY)&&!['auto','scroll'].includes(s.overflowX))continue;
   if(e.scrollHeight<=e.clientHeight+4&&e.scrollWidth<=e.clientWidth+4)continue;
   if(e.tabIndex>=0)continue;
   if(e.querySelector('button,a[href],input,select,textarea,[tabindex]'))continue;
   scr.push(e.tagName+'.'+(e.className||'').toString().slice(0,30)+' '+e.scrollWidth+'x'+e.scrollHeight
     +' in '+e.clientWidth+'x'+e.clientHeight); }
 if(scr.length)out.scrollNoKeyboard=[...new Set(scr)].slice(0,6);
 // placeholder contrast (computed ::placeholder color vs input bg)
 const lum=c=>{const f=v=>{v/=255;return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4);};
   return 0.2126*f(c[0])+0.7152*f(c[1])+0.0722*f(c[2]);};
 const parse=s=>{const m=(s||'').match(/rgba?\(([^)]+)\)/);if(!m)return null;
   const p=m[1].split(',').map(Number);return{c:p,a:p.length>3?p[3]:1};};
 const ph=[];
 for(const e of scope.querySelectorAll('input[placeholder],textarea[placeholder]')){
   if(!vis(e)||e.value)continue;
   let ps; try{ps=getComputedStyle(e,'::placeholder');}catch(_){continue;}
   const fg=parse(ps.color); if(!fg)continue;
   let bg=null,n=e; while(n){const b=parse(getComputedStyle(n).backgroundColor);
     if(b&&b.a>0.85){bg=b.c;break;} n=n.parentElement;}
   if(!bg)bg=[255,255,255];
   const op=fg.a*parseFloat(ps.opacity||1);
   const blended=fg.c.map((v,i)=>v*op+bg[i]*(1-op));
   const ratio=(Math.max(lum(blended),lum(bg))+0.05)/(Math.min(lum(blended),lum(bg))+0.05);
   if(ratio<4.5)ph.push('"'+e.placeholder.slice(0,28)+'" '+ratio.toFixed(2)+':1 fg'+ps.color+' op'+op.toFixed(2)); }
 if(ph.length)out.placeholderContrast=[...new Set(ph)].slice(0,6);
 out._viewportMeta=document.querySelector('meta[name=viewport]')?.content||'';
 return out;
}"""

SPACING = r"""() => {
 const st=document.createElement('style'); st.id='f38-spacing';
 st.textContent='*{line-height:1.5!important;letter-spacing:.12em!important;word-spacing:.16em!important} p{margin-bottom:2em!important}';
 document.head.appendChild(st);
 return true;
}"""
CLIP = r"""() => {
 const vis=el=>{try{const r=el.getBoundingClientRect();
   return el.checkVisibility({checkOpacity:false})&&r.width>0&&r.height>0
     &&!el.closest('[aria-hidden="true"],[inert],.sr-only');}catch(e){return false;}};
 const root=document.querySelector('#toolViewBody');
 const scope=(root&&root.checkVisibility()&&root.getBoundingClientRect().width>0)?root:document.body;
 const out={overflow:document.documentElement.scrollWidth-innerWidth};
 const clipped=[],spill=[];
 for(const e of scope.querySelectorAll('button,a,span,p,li,label,td,h2,h3,summary,div')){
   if(!vis(e))continue; const s=getComputedStyle(e);
   const r=e.getBoundingClientRect();
   if(r.right>innerWidth+2){let n=e.parentElement,sc=false;
     while(n&&n!==scope){if(['auto','scroll'].includes(getComputedStyle(n).overflowX)){sc=true;break;}n=n.parentElement;}
     if(!sc&&spill.length<6)spill.push('"'+(e.innerText||'').trim().slice(0,26)+'" R'+Math.round(r.right)+'/'+innerWidth
       +' .'+(e.className||'').toString().slice(0,22));}
   // fixed-height clipping: scrollHeight >> clientHeight with hidden overflow
   if(s.overflowY==='hidden'&&e.scrollHeight>e.clientHeight+6&&(e.innerText||'').trim().length>2
      &&!e.classList.contains('sr-only'))
     clipped.push('"'+(e.innerText||'').trim().slice(0,30)+'" sh'+e.scrollHeight+'>ch'+e.clientHeight
       +' .'+(e.className||'').toString().slice(0,24));
   if(clipped.length>8)break; }
 if(spill.length)out.spill=[...new Set(spill)];
 if(clipped.length)out.clipped=[...new Set(clipped)];
 return out;
}"""
MOTION = r"""() => {
 const out=[];
 for(const e of document.querySelectorAll('*')){
   const s=getComputedStyle(e);
   const an=s.animationName, dur=parseFloat(s.animationDuration)||0;
   if(an&&an!=='none'&&dur>0.01&&e.checkVisibility())
     out.push(e.tagName+'.'+(e.className||'').toString().slice(0,28)+' anim='+an+' '+s.animationDuration
       +' iter='+s.animationIterationCount);
   if(out.length>12)break; }
 return [...new Set(out)];
}"""

def show(label, r):
    keep = {k: v for k, v in r.items() if v not in ([], 0, None, "") and not k.startswith("_")}
    if keep:
        print(f"\n== {label} {json.dumps(keep)}", flush=True)
    return keep

def run(furl, burl):
    st, reg = base.api(burl, "/api/auth/register",
                       {"username": "fix38scr", "password": "Probe-Test-Password-123"})
    token = reg.get("token") or reg.get("access_token")
    if not token:
        st, reg = base.api(burl, "/api/auth/login",
                           {"username": "fix38scr", "password": "Probe-Test-Password-123"})
        token = reg.get("token") or reg.get("access_token")
    print("auth", st, "token?", bool(token), flush=True)
    mode = os.environ.get("F38_MODE", "census")
    only = os.environ.get("F38_ONLY", "")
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
            for w, h, touch in [(1440, 900, False), (390, 844, True)]:
                c = ctx(w, h, has_touch=touch, is_mobile=touch)
                p = c.new_page(); p.set_default_timeout(9000)
                errs = []; p.on("pageerror", lambda e: errs.append(str(e)[:120]))
                login(p, furl, "fix38scr"); p.wait_for_timeout(700)
                r = p.evaluate(AUDIT); print("viewportMeta", r.get("_viewportMeta"))
                show(f"W{w} chrome", r)
                for tool in tools:
                    try:
                        if open_tool(p, tool):
                            p.wait_for_timeout(600)
                            show(f"W{w} {tool}", p.evaluate(AUDIT))
                    except Exception as e:
                        print("err", w, tool, str(e)[:130], flush=True)
                print(f"W{w} pageerrors", errs[:4], flush=True); c.close()
        if mode in ("spacing", "verify"):
            for w, h in [(390, 844), (1440, 900)]:
                c = ctx(w, h, has_touch=w < 600, is_mobile=w < 600)
                p = c.new_page(); p.set_default_timeout(9000)
                login(p, furl, "fix38scr"); p.wait_for_timeout(700)
                p.evaluate(SPACING); p.wait_for_timeout(300)
                show(f"SPACING W{w} chrome", p.evaluate(CLIP))
                for tool in tools:
                    try:
                        if open_tool(p, tool):
                            p.wait_for_timeout(500)
                            show(f"SPACING W{w} {tool}", p.evaluate(CLIP))
                    except Exception as e:
                        print("err spacing", w, tool, str(e)[:120], flush=True)
                c.close()
        if mode in ("motion", "verify"):
            c = ctx(1440, 900, reduced_motion="reduce")
            p = c.new_page(); p.set_default_timeout(9000)
            login(p, furl, "fix38scr"); p.wait_for_timeout(900)
            print("MOTION chrome", json.dumps(p.evaluate(MOTION)), flush=True)
            for tool in tools:
                try:
                    if open_tool(p, tool):
                        p.wait_for_timeout(600)
                        m = p.evaluate(MOTION)
                        if m: print(f"MOTION {tool}", json.dumps(m), flush=True)
                except Exception as e:
                    print("err motion", tool, str(e)[:120], flush=True)
            c.close()
        if mode in ("tabwalk", "verify"):
            # Focus obscured: Tab through chrome+2 tools, check focused rect
            # centre hit-tests to itself/descendant (not covered by sticky).
            c = ctx(390, 844, has_touch=True, is_mobile=True)
            p = c.new_page(); p.set_default_timeout(9000)
            login(p, furl, "fix38scr"); p.wait_for_timeout(700)
            for label, tool in [("chrome", None), ("calendar", "work.calendar"),
                                ("settings.models", "settings.models")]:
                if tool and not open_tool(p, tool):
                    continue
                p.wait_for_timeout(500)
                p.evaluate("()=>{document.body.focus();}")
                obscured = []
                for i in range(60):
                    p.keyboard.press("Tab"); p.wait_for_timeout(60)
                    r = p.evaluate(r"""() => {
                      const e=document.activeElement;
                      if(!e||e===document.body)return null;
                      const b=e.getBoundingClientRect();
                      if(b.width===0)return {name:'zero-size '+(e.className||''),bad:1};
                      const cx=Math.min(Math.max(b.left+b.width/2,1),innerWidth-1);
                      const cy=Math.min(Math.max(b.top+b.height/2,1),innerHeight-1);
                      const hit=document.elementFromPoint(cx,cy);
                      const ok=hit&&(hit===e||e.contains(hit)||hit.contains(e));
                      return {name:(e.getAttribute('aria-label')||e.innerText||e.placeholder||e.tagName).trim().slice(0,34),
                        rect:[Math.round(b.left),Math.round(b.top),Math.round(b.width),Math.round(b.height)],
                        hit:hit?hit.tagName+'.'+(hit.className||'').toString().slice(0,26):'none',
                        bad:ok?0:1, off:(b.bottom<0||b.top>innerHeight||b.right<0||b.left>innerWidth)?1:0};
                    }""")
                    if r and (r["bad"] or r.get("off")):
                        obscured.append(r)
                print(f"TABWALK {label} obscured/offscreen:", json.dumps(obscured[:10]), flush=True)
            c.close()
        browser.close()

if __name__ == "__main__":
    harness.run = run; harness.main()
