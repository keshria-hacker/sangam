"""FIX48-C probe: fresh angles — 320px, checkbox/radio/switch/link/range
targets (excluded in FIX47), placeholder + input-border contrast,
focus-visible indicator, tablist semantics, table/img/svg semantics,
aria-expanded sync, reduced-motion, settings page (Ctrl+,), dialogs.
Env F48_MODE=tools|focus|dialog|motion|settings F48_W=320,390,1440 F48_ONLY=
Run: TMPDIR=/dev/shm/s48c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix48_screens.py
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix11_chatbox as harness
import probe_fix29_screens as f29
import probe_fix8_uiux as base
from playwright.sync_api import sync_playwright
TOOLS, login, open_tool = f29.TOOLS, f29.login, f29.open_tool

AUDIT = r"""() => {
 if(!document.getElementById('f48-cv')){const st=document.createElement('style');st.id='f48-cv';
   st.textContent='*{content-visibility:visible!important}';document.head.appendChild(st);}
 const vis=el=>{try{const r=el.getBoundingClientRect();
   return el.checkVisibility({checkOpacity:false})&&r.width>0&&r.height>0
     &&!el.closest('.sr-only')&&getComputedStyle(el).visibility!=='hidden';}catch(e){return false;}};
 const name=el=>(el.getAttribute('aria-label')||el.innerText||el.value||el.title||el.placeholder||'')
   .trim().replace(/\s+/g,' ');
 const root=document.querySelector('#toolViewBody');
 const scope=(root&&root.checkVisibility()&&root.getBoundingClientRect().width>0)?root:document.body;
 const out={overflow:document.documentElement.scrollWidth-innerWidth,
   theme:document.documentElement.getAttribute('data-theme')};
 const add=(k,v)=>{v=[...new Set(v)]; if(v.length)out[k]=v.slice(0,12);};
 const touch=innerWidth<=900, minT=touch?44:40;
 // checkbox/radio/switch: effective target = wrapping label if any
 add('smallCheckRadio',[...scope.querySelectorAll(
   'input[type=checkbox],input[type=radio],[role=switch],[role=checkbox],[role=radio]')]
  .filter(vis).filter(e=>{
    const lab=e.closest('label'); const t=lab&&vis(lab)?lab:e;
    const r=t.getBoundingClientRect();
    return r.height<minT-0.5||r.width<24;})
  .map(e=>{const lab=e.closest('label');const t=lab&&vis(lab)?lab:e;
    const r=t.getBoundingClientRect();
    return Math.round(r.width)+'x'+Math.round(r.height)+' "'+name(lab||e).slice(0,30)+'" '
      +(e.type||e.getAttribute('role'))+' lab='+(lab?'y':'n');}));
 // links as targets (inline text links in prose exempt-ish: report only
 // links that look like controls: in nav/toolbars/cards or with padding/border)
 add('smallLinks',[...scope.querySelectorAll('a[href]')].filter(vis).filter(a=>{
    const r=a.getBoundingClientRect(), s=getComputedStyle(a);
    const control=s.display!=='inline'||a.closest('nav,[role=tablist],.sg-panel header');
    return control&&r.height<minT-0.5;})
  .map(a=>{const r=a.getBoundingClientRect();
    return Math.round(r.width)+'x'+Math.round(r.height)+' "'+name(a).slice(0,28)+'" .'
      +(a.className||'').toString().slice(0,26);}));
 // range/color/file heights
 add('smallRangeColorFile',[...scope.querySelectorAll(
   'input[type=range],input[type=color],input[type=file]')].filter(vis)
  .filter(e=>e.getBoundingClientRect().height<minT-0.5)
  .map(e=>Math.round(e.getBoundingClientRect().width)+'x'
    +Math.round(e.getBoundingClientRect().height)+' '+e.type+' "'+name(e).slice(0,26)+'"'));
 // all controls at this width (320 focus): height<minT
 add('smallTargets',[...scope.querySelectorAll(
   'button,[role=button],select,summary,textarea,input:not([type=checkbox]):not([type=radio]):not([type=range]):not([type=color]):not([type=file]):not([type=hidden])')]
  .filter(vis).filter(b=>{const r=b.getBoundingClientRect();
    return r.height<minT-0.5||(!(b.innerText||'').trim()&&r.width<minT-0.5);})
  .map(b=>{const r=b.getBoundingClientRect();
    return Math.round(r.width)+'x'+Math.round(r.height)+' "'+name(b).slice(0,26)+'" .'
      +(b.className||'').toString().slice(0,28);}));
 // squeezed text fields: too narrow to read what you typed
 add('squeezedInputs',[...scope.querySelectorAll(
   'input:not([type=checkbox]):not([type=radio]):not([type=range]):not([type=color]):not([type=file]):not([type=hidden]):not([type=number]),textarea,select')]
  .filter(vis).filter(e=>e.getBoundingClientRect().width<110)
  .map(e=>Math.round(e.getBoundingClientRect().width)+'x'
    +Math.round(e.getBoundingClientRect().height)+' "'+name(e).slice(0,30)+'" .'
    +(e.className||'').toString().slice(0,26)));
 // clipped controls beyond viewport
 add('clipped',[...scope.querySelectorAll('button,a[href],input,select,textarea,summary')]
  .filter(vis).filter(b=>{const r=b.getBoundingClientRect();
    return r.right>innerWidth+1||r.left<-1;})
  .map(b=>{const r=b.getBoundingClientRect();
    return '"'+name(b).slice(0,24)+'" '+Math.round(r.left)+'..'+Math.round(r.right);}));
 // placeholder contrast (<4.5) + input border contrast (<3 vs page bg)
 const parse=c=>{const m=c.match(/[\d.]+/g);return m?m.map(Number):null;};
 const lum=c=>{const m=parse(c);if(!m)return null;
   const f=v=>{v/=255;return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4);};
   return 0.2126*f(m[0])+0.7152*f(m[1])+0.0722*f(m[2]);};
 const ratio=(a,b)=>{const x=lum(a),y=lum(b);
   return (x===null||y===null)?null:(Math.max(x,y)+0.05)/(Math.min(x,y)+0.05);};
 const bgOf=e=>{let n=e;while(n){const b=getComputedStyle(n).backgroundColor;
   const m=parse(b); if(m&&(m.length<4||m[3]>0.85))return b; n=n.parentElement;}
   return 'rgb(255,255,255)';};
 const ph=[],bd=[];
 for(const e of scope.querySelectorAll('input,textarea')){
   if(!vis(e)||e.disabled)continue;
   const bg=bgOf(e);
   if(e.placeholder){const pc=getComputedStyle(e,'::placeholder').color;
     const r=ratio(pc,bg); if(r&&r<4.5)ph.push(r.toFixed(2)+' "'+e.placeholder.slice(0,28)+'" '+pc);}
   const s=getComputedStyle(e);
   if(parseFloat(s.borderTopWidth)>0&&s.borderTopStyle!=='none'){
     // border vs surrounding (parent bg), skip if shadow defines boundary
     const outer=bgOf(e.parentElement||e);
     const r=ratio(s.borderTopColor,outer);
     if(r&&r<3&&s.boxShadow==='none')
       bd.push(r.toFixed(2)+' "'+name(e).slice(0,24)+'" '+s.borderTopColor+' on '+outer);}
 }
 add('placeholderContrast',ph); add('inputBorderContrast',bd);
 // tablist semantics
 const tabs=[...scope.querySelectorAll('[role=tab]')].filter(vis);
 if(tabs.length){
   out.tabs=tabs.length;
   add('tabIssues',tabs.filter(t=>t.getAttribute('aria-selected')===null
       ||!t.closest('[role=tablist]'))
     .map(t=>'"'+name(t).slice(0,24)+'" sel='+t.getAttribute('aria-selected')
       +' inList='+!!t.closest('[role=tablist]')));
   const sel=tabs.filter(t=>t.getAttribute('aria-selected')==='true');
   if(sel.length!==1)out.tabSelectedCount=sel.length;
 }
 // aria-expanded sync: controls target visibility matches state
 add('expandedDesync',[...scope.querySelectorAll('[aria-expanded][aria-controls]')]
  .filter(vis).filter(e=>{
    const ids=e.getAttribute('aria-controls').split(/\s+/).filter(Boolean);
    return ids.some(id=>!document.getElementById(id));})
  .map(e=>'"'+name(e).slice(0,26)+'" exp='+e.getAttribute('aria-expanded')
    +' controls='+e.getAttribute('aria-controls')));
 // tables: th scope / caption; img alt; svg semantics
 add('tableIssues',[...scope.querySelectorAll('table')].filter(vis)
   .filter(t=>!t.querySelector('th')||[...t.querySelectorAll('th')].some(h=>!h.getAttribute('scope')))
   .map(t=>'rows='+t.rows.length+' th='+t.querySelectorAll('th').length
     +' scoped='+t.querySelectorAll('th[scope]').length+' cap='+!!t.caption));
 add('imgNoAlt',[...scope.querySelectorAll('img')].filter(vis)
   .filter(i=>!i.hasAttribute('alt')).map(i=>i.src.slice(-40)));
 add('svgNoSemantics',[...scope.querySelectorAll('svg')].filter(vis)
   .filter(s=>s.getAttribute('aria-hidden')!=='true'&&!s.getAttribute('aria-label')
     &&s.getAttribute('role')!=='img'&&!s.querySelector('title')
     &&!s.closest('button,a,[aria-label]'))
   .map(s=>'.'+(s.className.baseVal||'').toString().slice(0,26)
     +' '+Math.round(s.getBoundingClientRect().width)+'x'+Math.round(s.getBoundingClientRect().height)));
 // headings: multiple h1 in scope, empty headings
 const heads=[...scope.querySelectorAll('h1,h2,h3,h4,h5,h6')].filter(vis);
 const h1=heads.filter(h=>h.tagName==='H1');
 if(scope!==document.body&&h1.length>1)out.h1Count=h1.map(h=>h.innerText.trim().slice(0,26));
 add('emptyHeadings',heads.filter(h=>!(h.innerText||'').trim())
   .map(h=>h.tagName+'.'+(h.className||'').toString().slice(0,24)));
 // interactive nested in interactive
 add('nestedInteractive',[...scope.querySelectorAll(
   'button button,button a[href],a[href] button,[role=button] button,label button')]
  .filter(vis).map(e=>'"'+name(e).slice(0,26)+'" in '+e.parentElement.tagName));
 // inputmode / numeric: number-ish labels with type=text no inputmode
 add('numericNoInputmode',[...scope.querySelectorAll('input[type=text],input:not([type])')]
  .filter(vis).filter(e=>{const lab=e.closest('label');
    const lt=((lab?lab.innerText:'')+' '+(e.getAttribute('aria-label')||'')).toLowerCase();
    return /\b(count|number|amount|price|age|year|days|minutes|seconds|width|height|size|limit|budget|tokens?)\b/.test(lt)
      &&!e.inputMode&&!/\b(name|title|text|search|query|url|path|key)\b/.test(lt);})
  .map(e=>'"'+name(e).slice(0,30)+'"'));
 // autocomplete invalid tokens
 const okAutoRe=/^(on|off|name|given-name|family-name|email|username|current-password|new-password|one-time-code|tel|url|street-address|postal-code|country|organization|bday|cc-number)/;
 add('badAutocomplete',[...scope.querySelectorAll('input[autocomplete]')].filter(vis)
   .filter(e=>e.autocomplete&&!okAutoRe.test(e.autocomplete))
   .map(e=>e.autocomplete+' "'+name(e).slice(0,24)+'"'));
 // reduced motion: running animations
 if(matchMedia('(prefers-reduced-motion: reduce)').matches){
   out.reducedMotion=true;
   add('motionStillRunning',[...scope.querySelectorAll('*')].filter(vis)
     .filter(e=>{const s=getComputedStyle(e);
       return (s.animationName!=='none'&&parseFloat(s.animationDuration)>0.01
         &&s.animationIterationCount==='infinite');})
     .map(e=>e.tagName+'.'+(e.className||'').toString().slice(0,26)+' '
       +getComputedStyle(e).animationName+' '+getComputedStyle(e).animationDuration));
 }
 return out;
}"""

FOCUS = r"""() => {
 const root=document.querySelector('#toolViewBody');
 const scope=(root&&root.checkVisibility()&&root.getBoundingClientRect().width>0)?root:document.body;
 const els=[...scope.querySelectorAll(
   'button,a[href],input,select,textarea,summary,[tabindex]')]
   .filter(e=>{try{const r=e.getBoundingClientRect();
     return e.checkVisibility()&&r.width>0&&r.height>0&&e.tabIndex>=0&&!e.disabled
       &&!e.closest('.sr-only');}catch(x){return false;}});
 const bad=[];
 for(const e of els.slice(0,90)){
   const before=getComputedStyle(e);
   const bSig=before.outlineWidth+'|'+before.outlineStyle+'|'+before.boxShadow+'|'+before.borderTopColor;
   e.focus();
   const s=getComputedStyle(e);
   const sig=s.outlineWidth+'|'+s.outlineStyle+'|'+s.boxShadow+'|'+s.borderTopColor;
   const hasOutline=parseFloat(s.outlineWidth)>0&&s.outlineStyle!=='none';
   if(document.activeElement!==e) continue;
   if(!hasOutline&&sig===bSig)
     bad.push('"'+(e.getAttribute('aria-label')||e.innerText||e.placeholder||e.tagName)
       .trim().replace(/\s+/g,' ').slice(0,28)+'" .'+(e.className||'').toString().slice(0,26)
       +' outline='+s.outlineWidth+'/'+s.outlineStyle);
 }
 return {focusable:els.length,noVisibleFocus:[...new Set(bad)].slice(0,14)};
}"""

def show(label, r):
    keep = {k: v for k, v in r.items() if v not in ([], 0, None, "")}
    print(f"\n== {label} {json.dumps(keep)}", flush=True)

def settle(p):
    p.evaluate("""()=>{const r=document.querySelector('#toolViewBody');
      let n=r; while(n){n.scrollTop=n.scrollHeight;n=n.parentElement;}
      scrollTo(0,document.body.scrollHeight);}""")
    p.wait_for_timeout(800)
    p.evaluate("()=>scrollTo(0,0)")

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "fix48scr", "password": "Probe-Test-Password-123"})
    mode = os.environ.get("F48_MODE", "tools")
    only = os.environ.get("F48_ONLY", "")
    tools = [t for t in TOOLS if not only or t in only.split(",")]
    hh = int(os.environ.get("F48_H", "0"))
    sizes = [(int(x), hh or (900 if int(x) > 500 else 700))
             for x in os.environ.get("F48_W", "320,390,1440").split(",")]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h in sizes:
            kw = {}
            if mode == "motion":
                kw["reduced_motion"] = "reduce"
            if mode == "dark" or os.environ.get("F48_THEME"):
                kw["color_scheme"] = "dark"
            if os.environ.get("F48_FORCED"):
                kw["forced_colors"] = "active"
            c = browser.new_context(viewport={"width": w, "height": h},
                                    has_touch=w <= 900, is_mobile=w < 500,
                                    service_workers="block", **kw)
            c.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            c.add_init_script(base.CLS_INIT)
            theme = os.environ.get("F48_THEME") or ("dark" if mode == "dark" else "")
            if theme:
                c.add_init_script(
                    f"localStorage.setItem('sangam-theme',{json.dumps(theme)});")
            p = c.new_page(); p.set_default_timeout(9000)
            if mode == "auth":
                p.goto(furl, wait_until="domcontentloaded", timeout=60000)
                p.wait_for_timeout(1800)
                if theme:
                    p.evaluate("(t)=>document.documentElement.setAttribute('data-theme',t)", theme)
                if os.environ.get("F48_RTL"):
                    p.evaluate("()=>document.documentElement.setAttribute('dir','rtl')")
                p.wait_for_timeout(400)
                show(f"welcome@{w}", p.evaluate(AUDIT))
                try:
                    p.get_by_role("button", name="Begin").click(); p.wait_for_timeout(700)
                except Exception as e:
                    print("begin err", str(e)[:100], flush=True)
                show(f"login@{w}", p.evaluate(AUDIT))
                # wrong password submit -> error association + focus
                try:
                    p.locator("#authUsername").fill("fix48scr")
                    p.locator("#authPassword").fill("wrong-password-xyz")
                    p.locator("#authSubmit").click(); p.wait_for_timeout(1800)
                    show(f"login-error@{w}", p.evaluate(AUDIT))
                    print("AUTHERR", w, p.evaluate(r"""()=>{
                      const ae=document.activeElement;
                      const errs=[...document.querySelectorAll('[role=alert],[aria-live],.auth-error,[class*=error]')]
                        .filter(e=>e.checkVisibility()&&(e.innerText||'').trim())
                        .map(e=>({t:e.innerText.trim().slice(0,80),role:e.getAttribute('role'),
                          live:e.getAttribute('aria-live'),id:e.id}));
                      const pw=document.querySelector('#authPassword');
                      return {errs,focus:ae?(ae.id||ae.tagName):'none',
                        pwInvalid:pw&&pw.getAttribute('aria-invalid'),
                        pwDescribedby:pw&&pw.getAttribute('aria-describedby'),
                        pwValueKept:!!(pw&&pw.value)};} """), flush=True)
                except Exception as e:
                    print("autherr err", str(e)[:120], flush=True)
                c.close(); continue
            login(p, furl, "fix48scr")
            if mode == "overlay":
                for label, key in [("palette", "Control+p"), ("shortcuts", "Control+/")]:
                    p.keyboard.press(key); p.wait_for_timeout(1100)
                    show(f"{label}@{w}", p.evaluate(AUDIT))
                    print("OVERLAY", label, w, p.evaluate(r"""()=>{
                      const ae=document.activeElement;
                      const dlg=[...document.querySelectorAll('[role=dialog],dialog[open]')]
                        .filter(e=>e.checkVisibility());
                      return {dialogs:dlg.map(d=>({label:d.getAttribute('aria-label'),
                        labelledby:d.getAttribute('aria-labelledby'),
                        modal:d.getAttribute('aria-modal')})),
                        focus:ae?((ae.getAttribute&&ae.getAttribute('aria-label'))
                          ||ae.placeholder||ae.id||ae.tagName):'none'};} """), flush=True)
                    p.keyboard.press("Escape"); p.wait_for_timeout(700)
                    print("OVERLAY-ESC", label, w, p.evaluate(
                        "()=>document.activeElement?(document.activeElement.id||document.activeElement.tagName):'none'"),
                        flush=True)
                c.close(); continue
            if theme:
                p.evaluate("(t)=>document.documentElement.setAttribute('data-theme',t)", theme)
                p.wait_for_timeout(600)
            if os.environ.get("F48_RTL"):
                p.evaluate("()=>document.documentElement.setAttribute('dir','rtl')")
                p.wait_for_timeout(400)
            print("MODE", mode, w, flush=True)
            if mode == "settingscats":
                p.keyboard.press("Control+,"); p.wait_for_timeout(1800)
                cats=p.evaluate("""()=>[...document.querySelectorAll('.sp-cat')]
                  .filter(e=>e.checkVisibility()).map(e=>e.innerText.trim())""")
                print("CATS",cats,flush=True)
                for cat in cats:
                    try:
                        p.evaluate("""(t)=>{const e=[...document.querySelectorAll('.sp-cat')]
                          .find(x=>x.innerText.trim()===t); e&&e.click();}""",cat)
                        p.wait_for_timeout(1200); settle(p)
                        show(f"settings:{cat}@{w}",p.evaluate(AUDIT))
                    except Exception as e:
                        print("err cat",cat,str(e)[:120],flush=True)
                c.close(); continue
            if mode == "settings":
                p.keyboard.press("Control+,"); p.wait_for_timeout(1800)
                settle(p); show(f"settings@{w}", p.evaluate(AUDIT))
                show(f"settings-focus@{w}", p.evaluate(FOCUS))
                c.close(); continue
            show(f"home@{w}", p.evaluate(AUDIT))
            for tool in tools:
                try:
                    if not open_tool(p, tool):
                        continue
                    settle(p)
                    if mode == "subtabs":
                        tabs=p.evaluate(r"""()=>{
                          const more=document.querySelector('#toolViewBody .sg-tab-more');
                          if(more&&more.getAttribute('aria-expanded')!=='true')more.click();
                          return [...document.querySelectorAll('#toolViewBody [role=tab]')]
                            .map(t=>(t.innerText||'').trim().replace(/\s+/g,' '));}""")
                        p.wait_for_timeout(400)
                        for tab in tabs:
                            try:
                                ok=p.evaluate(r"""(t)=>{const e=[...document.querySelectorAll(
                                  '#toolViewBody [role=tab]')].find(x=>(x.innerText||'')
                                  .trim().replace(/\s+/g,' ')===t);
                                  if(!e)return false; e.click(); return true;}""",tab)
                                if not ok: continue
                                p.wait_for_timeout(1100); settle(p)
                                show(f"{tool}>{tab}@{w}",p.evaluate(AUDIT))
                            except Exception as e:
                                print("err subtab",tool,tab,str(e)[:120],flush=True)
                    elif mode == "tabfocus":
                        p.evaluate("()=>{document.body.focus&&document.body.focus();}")
                        seen=[]
                        for _ in range(45):
                            p.keyboard.press("Tab"); p.wait_for_timeout(90)
                            seen.append(p.evaluate(r"""()=>{const e=document.activeElement;
                              if(!e||e===document.body)return null;
                              const s=getComputedStyle(e);
                              return {n:((e.getAttribute&&e.getAttribute('aria-label'))
                                ||e.innerText||e.placeholder||e.tagName||'').toString()
                                .trim().replace(/\s+/g,' ').slice(0,30),
                                o:s.outlineWidth+'/'+s.outlineStyle,
                                sh:s.boxShadow!=='none',
                                inTool:!!e.closest('#toolViewBody')};}"""))
                        bad=[x for x in seen if x and x['inTool']
                             and not (x['o'].split('/')[1] not in ('none','') or x['sh'])]
                        print(f"\n== tabfocus:{tool}@{w} stops={len([x for x in seen if x])} "
                              f"inTool={len([x for x in seen if x and x['inTool']])} "
                              f"noIndicator={json.dumps(bad[:8])}",flush=True)
                    elif mode == "focus":
                        show(f"focus:{tool}@{w}", p.evaluate(FOCUS))
                    elif mode == "dialog":
                        # click first dialog-opening trigger, audit dialog, Esc
                        trig = p.evaluate("""()=>{
                          const els=[...document.querySelectorAll('#toolViewBody button')]
                            .filter(e=>e.checkVisibility()&&!e.disabled);
                          const t=els.find(e=>e.getAttribute('aria-haspopup')==='dialog')
                            ||els.find(e=>/^(new|create|add|compose|import|upload|connect)\\b/i
                              .test((e.innerText||'').trim()));
                          if(!t)return null; t.focus();
                          const nm=(t.getAttribute('aria-label')||t.innerText||'').trim().slice(0,36);
                          t.click(); return nm;}""")
                        if trig:
                            p.wait_for_timeout(1100)
                            dlg = p.evaluate("""()=>{
                              const d=[...document.querySelectorAll('[role=dialog],[role=alertdialog],dialog[open],.confirm-overlay')]
                                .find(e=>e.checkVisibility()&&e.getBoundingClientRect().width>0);
                              const vis=!!d;
                              if(!vis)return {open:false};
                              const ae=document.activeElement;
                              return {open:true,role:d.getAttribute('role'),
                                modal:d.getAttribute('aria-modal'),
                                label:(d.getAttribute('aria-label')||'').slice(0,40),
                                labelledby:d.getAttribute('aria-labelledby'),
                                focusInside:d.contains(ae),
                                focusName:((ae&&ae.getAttribute&&ae.getAttribute('aria-label'))
                                  ||(ae&&ae.innerText)||(ae&&ae.tagName)||'').toString().trim().slice(0,36),
                                w:Math.round(d.getBoundingClientRect().width),
                                overflow:document.documentElement.scrollWidth-innerWidth};}""")
                            p.keyboard.press("Escape"); p.wait_for_timeout(700)
                            after = p.evaluate("""()=>{const e=document.activeElement;
                              return e?((e.getAttribute&&e.getAttribute('aria-label'))||e.innerText||e.tagName||'')
                                .toString().trim().slice(0,36):'none';}""")
                            still = p.evaluate("""()=>[...document.querySelectorAll(
                              '[role=dialog],[role=alertdialog],dialog[open],.confirm-overlay')]
                              .some(d=>d.checkVisibility()&&d.getBoundingClientRect().width>0)""")
                            print(f"\n== dialog:{tool}@{w} trig={trig!r} {json.dumps(dlg)} "
                                  f"afterEsc={after!r} stillOpen={still}", flush=True)
                    else:
                        show(f"{tool}@{w}", p.evaluate(AUDIT))
                except Exception as e:
                    print("err", tool, w, str(e)[:130], flush=True)
            c.close()
        browser.close()

if __name__ == "__main__":
    harness.run = run
    harness.main()
