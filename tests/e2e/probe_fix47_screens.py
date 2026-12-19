"""FIX47-C probe: dark/oled, RTL, forced-colors, WCAG text-spacing,
required cues, vague verbs, label-in-name, aria-hidden focusables,
input semantics (type/autocomplete), live regions, transparent
previews, focus restore on dialog/menu close, target size 40/44.
Env F47_MODE=tools|dark|oled|rtl|forced|spacing|focus  F47_W=1440,768,390  F47_ONLY=
Run: TMPDIR=/dev/shm/sangam-fix47c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix47_screens.py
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
 if(!document.getElementById('f47-cv')){const st=document.createElement('style');st.id='f47-cv';
   st.textContent='*{content-visibility:visible!important}';document.head.appendChild(st);}
 const vis=el=>{try{const r=el.getBoundingClientRect();
   return el.checkVisibility({checkOpacity:false})&&r.width>0&&r.height>0
     &&!el.closest('.sr-only')&&getComputedStyle(el).visibility!=='hidden';}catch(e){return false;}};
 const name=el=>(el.getAttribute('aria-label')||el.innerText||el.value||el.title||el.placeholder||'')
   .trim().replace(/\s+/g,' ');
 const root=document.querySelector('#toolViewBody');
 const scope=(root&&root.checkVisibility()&&root.getBoundingClientRect().width>0)?root:document.body;
 const out={overflow:document.documentElement.scrollWidth-innerWidth,
   theme:document.documentElement.getAttribute('data-theme'),
   dir:document.documentElement.getAttribute('dir')};
 const add=(k,v)=>{v=[...new Set(v)]; if(v.length)out[k]=v.slice(0,12);};
 const touch=innerWidth<=900, minT=touch?44:40;
 const btns=[...scope.querySelectorAll('button,[role=button],select,summary,input:not([type=checkbox]):not([type=radio]):not([type=range]):not([type=color]):not([type=file]):not([type=hidden])')].filter(vis);
 // target size vs 40 desktop / 44 touch (height; width for icon-only)
 add('smallTargets',btns.filter(b=>{const r=b.getBoundingClientRect();
   return r.height<minT-0.5||(!(b.innerText||'').trim()&&r.width<minT-0.5);})
  .map(b=>{const r=b.getBoundingClientRect();
   return Math.round(r.width)+'x'+Math.round(r.height)+' "'+name(b).slice(0,26)+'" .'+(b.className||'').toString().slice(0,30)
     +' type='+(b.type||b.tagName)+' lab="'+((b.closest('label')?.innerText||'').trim().slice(0,26))+'" parent=.'+(b.parentElement?.className||'').toString().slice(0,26);}));
 // vague verbs alone
 const vague=/^(ok|okay|yes|no|submit|go|proceed|confirm|apply|done|continue|do it|run it|start|finish|save|update|change|set|add|create|open|view|check|try|send|make|get|use|enable|disable|allow|accept)$/i;
 add('vagueVerbs',[...scope.querySelectorAll('button')].filter(b=>vis(b)&&vague.test((b.innerText||'').trim()))
  .map(b=>'"'+(b.innerText||'').trim()+'" aria="'+(b.getAttribute('aria-label')||'')+'" .'+(b.className||'').toString().slice(0,24)));
 // label-in-name: aria-label does not contain visible text
 add('labelInName',[...scope.querySelectorAll('button,a[href],[role=button]')].filter(b=>{
   if(!vis(b))return false; const al=b.getAttribute('aria-label'), t=(b.innerText||'').trim().replace(/\s+/g,' ');
   return al&&t&&!al.toLowerCase().includes(t.toLowerCase());})
  .map(b=>'"'+(b.innerText||'').trim().slice(0,24)+'" aria="'+b.getAttribute('aria-label').slice(0,40)+'"'));
 // aria-hidden focusable / inert mismatch
 add('ariaHiddenFocusable',[...scope.querySelectorAll('[aria-hidden="true"] button,[aria-hidden="true"] a[href],[aria-hidden="true"] input,[aria-hidden="true"] select,[aria-hidden="true"] [tabindex]')]
  .filter(e=>vis(e)&&e.tabIndex>=0).map(e=>'"'+name(e).slice(0,26)+'"'));
 // role=button not keyboard reachable
 add('roleBtnNoTab',[...scope.querySelectorAll('[role=button]')].filter(e=>vis(e)&&e.tabIndex<0&&e.tagName!=='BUTTON')
  .map(e=>e.tagName+' "'+name(e).slice(0,26)+'"'));
 // required cue: required attr / aria-required but label lacks * or (required)
 const req=[];
 for(const e of scope.querySelectorAll('input,select,textarea')){
   if(!vis(e))continue;
   const isReq=e.required||e.getAttribute('aria-required')==='true';
   if(!isReq)continue;
   const lab=e.closest('label')||(e.id&&document.querySelector(`label[for="${CSS.escape(e.id)}"]`));
   const lt=lab?(lab.innerText||'').trim():'';
   const cue=lt+' '+(e.placeholder||'')+' '+(e.getAttribute('aria-label')||'');
   if(!/\*|required/i.test(cue)) req.push('"'+(lt||name(e)).slice(0,34)+'" reqAttr='+e.required+' ariaReq='+e.getAttribute('aria-required'));
 }
 add('requiredNoCue',req);
 // input semantics: email/password/url/tel/search labelled but type=text; missing autocomplete
 const sem=[];
 for(const e of scope.querySelectorAll('input')){
   if(!vis(e))continue;
   const lab=e.closest('label')||(e.id&&document.querySelector(`label[for="${CSS.escape(e.id)}"]`));
   const lt=((lab?lab.innerText:'')+' '+(e.getAttribute('aria-label')||'')+' '+(e.placeholder||'')).toLowerCase();
   const t=(e.type||'text').toLowerCase();
   if(/\be-?mail\b/.test(lt)&&t!=='email'&&t!=='checkbox') sem.push('email-as-'+t+' "'+name(e).slice(0,26)+'"');
   if(/\bpassword\b/.test(lt)&&t!=='password'&&t!=='checkbox') sem.push('password-as-'+t+' "'+name(e).slice(0,26)+'"');
   if(/\b(url|website|link)\b/.test(lt)&&t==='text'&&/url/.test(lt)) sem.push('url-as-text "'+name(e).slice(0,26)+'"');
   if((t==='email'||t==='password')&&!e.autocomplete) sem.push('no-autocomplete '+t+' "'+name(e).slice(0,26)+'"');
   if(/\bsearch\b/.test(lt)&&t==='text') sem.push('search-as-text "'+name(e).slice(0,26)+'"');
 }
 add('inputSemantics',sem);
 // disabled without reason (title/describedby) — count only, names
 add('disabledNoReason',[...scope.querySelectorAll('button:disabled,select:disabled,input:disabled,textarea:disabled')]
  .filter(e=>vis(e)&&!e.title&&!e.getAttribute('aria-describedby'))
  .map(e=>'"'+name(e).slice(0,28)+'"'));
 // live regions present in scope; status-like text not in live region
 out.liveRegions=[...scope.querySelectorAll('[aria-live],[role=status],[role=alert],[role=log]')]
   .filter(vis).length;
 add('statusNotLive',[...scope.querySelectorAll('[class*=status],[class*=toast],[class*=notice],[class*=result]')]
  .filter(e=>vis(e)&&(e.innerText||'').trim()&&!e.closest('[aria-live],[role=status],[role=alert]')
    &&!e.classList.contains('toast-container')&&!e.classList.contains('no-results')
    &&!e.classList.contains('lib-status'))
  .map(e=>'.'+(e.className||'').toString().slice(0,26)+' "'+e.innerText.trim().slice(0,34)+'"'));
 // transparent previews: preview/canvas/stage panes with alpha-0 bg
 add('transparentPreview',[...scope.querySelectorAll('[class*=preview],[class*=stage],[class*=canvas-wrap]')]
  .filter(e=>{if(!vis(e))return false;const r=e.getBoundingClientRect();
    if(r.width<120||r.height<60)return false;
    const bg=getComputedStyle(e).backgroundColor;
    return /rgba\(0, 0, 0, 0\)|transparent/.test(bg);})
  .map(e=>'.'+(e.className||'').toString().slice(0,30)+' '+Math.round(e.getBoundingClientRect().width)+'x'+Math.round(e.getBoundingClientRect().height)));
 // clipped controls beyond viewport
 add('clippedControls',btns.filter(b=>{const r=b.getBoundingClientRect();
   return r.right>innerWidth+1||r.left<-1;})
  .map(b=>{const r=b.getBoundingClientRect();
   return '"'+name(b).slice(0,24)+'" '+Math.round(r.left)+'..'+Math.round(r.right);}));
 // text clipped (overflow hidden, scroll>client) — key under text-spacing
 const clip=[];
 for(const e of scope.querySelectorAll('button,h1,h2,h3,h4,p,span,label,li,td,th,summary')){
   if(!vis(e)||e.children.length>2)continue;
   const s=getComputedStyle(e);
   if((s.overflowY==='hidden'||s.overflow==='hidden')&&e.scrollHeight>e.clientHeight+3
      &&(e.innerText||'').trim()&&s.textOverflow!=='ellipsis'&&s.webkitLineClamp==='none')
     clip.push(e.tagName+' '+e.clientHeight+'/'+e.scrollHeight+' "'+e.innerText.trim().slice(0,30)+'"');
 }
 add('textClipped',clip);
 // contrast of leaf text (skip disabled, placeholders) <4.5 small / <3 large
 const parse=c=>{const m=c.match(/[\d.]+/g);return m?m.map(Number):null;};
 const lum=c=>{const m=parse(c);if(!m)return null;
   const f=v=>{v/=255;return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4);};
   return 0.2126*f(m[0])+0.7152*f(m[1])+0.0722*f(m[2]);};
 const bgOf=e=>{let n=e;while(n){const b=getComputedStyle(n).backgroundColor;
   const m=parse(b); if(m&&(m.length<4||m[3]>0.85))return b; n=n.parentElement;}
   return 'rgb(255,255,255)';};
 const low=[];
 for(const e of scope.querySelectorAll('p,span,li,td,label,button,a,small,h3,h4,div')){
   if(!vis(e)||e.children.length)continue;
   const t=(e.innerText||'').trim(); if(t.length<3)continue;
   if(e.closest('button:disabled,[aria-disabled="true"]'))continue;
   const s=getComputedStyle(e), fs=parseFloat(s.fontSize);
   const L1=lum(s.color),L2=lum(bgOf(e)); if(L1===null||L2===null)continue;
   const ratio=(Math.max(L1,L2)+0.05)/(Math.min(L1,L2)+0.05);
   const need=(fs>=24||(fs>=18.66&&+s.fontWeight>=700))?3:4.5;
   if(ratio<need) low.push(ratio.toFixed(2)+' '+fs+'px "'+t.slice(0,30)+'" fg='+s.color);
   if(low.length>10)break;
 }
 add('lowContrast',low);
 // selected/current conveyed by background only (forced-colors risk): no border/outline/underline diff marker
 if(matchMedia('(forced-colors: active)').matches){
   out.forcedColors=true;
   add('selectedNoBorder',[...scope.querySelectorAll('[aria-selected="true"],[aria-current],[aria-pressed="true"]')]
     .filter(e=>{if(!vis(e))return false;const s=getComputedStyle(e);
       return s.borderTopWidth==='0px'&&s.outlineWidth==='0px'&&!s.textDecorationLine.includes('underline');})
     .map(e=>'"'+name(e).slice(0,26)+'"'));
   add('linkNoUnderline',[...scope.querySelectorAll('a[href]')].filter(e=>vis(e)
     &&!getComputedStyle(e).textDecorationLine.includes('underline')
     &&!(e.innerText||'').trim()==='')
     .map(e=>'"'+name(e).slice(0,26)+'"'));
 }
 // RTL: physical text-align left on blocks, controls clipped handled above
 if(document.documentElement.getAttribute('dir')==='rtl'){
   add('rtlAlignLeft',[...scope.querySelectorAll('p,h2,h3,h4,label,li')]
     .filter(e=>vis(e)&&(e.innerText||'').trim()&&getComputedStyle(e).textAlign==='left')
     .map(e=>e.tagName+'.'+(e.className||'').toString().slice(0,24)+' "'+e.innerText.trim().slice(0,26)+'"'));
 }
 // empty states without action (same panel)
 const empt=[];
 for(const e of scope.querySelectorAll('.sg-panel,section,.lib-section')){
   if(!vis(e))continue; const t=(e.innerText||'');
   if(/\bNo [a-z]+ (yet|found|connected|saved)\b|Nothing (here|yet)|not set up yet/i.test(t)
      &&!e.querySelector('button:not([disabled]),a[href]'))
     empt.push('"'+t.trim().replace(/\s+/g,' ').slice(0,56)+'"');
 }
 add('emptyNoAction',empt);
 out.disabledFields=[...scope.querySelectorAll('input:disabled,select:disabled,textarea:disabled')]
   .filter(vis).map(e=>{const c=getComputedStyle(e);
     return '"'+name(e).slice(0,22)+'" op='+c.opacity+' bg='+c.backgroundColor+' cur='+c.cursor;}).slice(0,6);
 out.primaries=[...scope.querySelectorAll('button.btn-primary')].filter(vis)
   .map(b=>{const c=getComputedStyle(b);
     return '"'+name(b).slice(0,22)+'" fg='+c.color+' bg='+c.backgroundColor+' bw='+c.borderTopWidth
       +(b.dataset.sgPrimary?' '+b.dataset.sgPrimary:'');}).slice(0,10);
 return out;
}"""

SPACING = """()=>{const st=document.createElement('style');st.id='f47-spacing';
 st.textContent='*{line-height:1.5!important;letter-spacing:.12em!important;word-spacing:.16em!important}'
 +'p{margin-bottom:2em!important}';document.head.appendChild(st);}"""

def show(label, r):
    keep = {k: v for k, v in r.items() if v not in ([], 0, None, "")}
    print(f"\n== {label} {json.dumps(keep)}", flush=True)

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "fix47scr", "password": "Probe-Test-Password-123"})
    mode = os.environ.get("F47_MODE", "tools")
    only = os.environ.get("F47_ONLY", "")
    tools = [t for t in TOOLS if not only or t in only.split(",")]
    sizes = [(int(x), 900 if int(x) > 500 else 844)
             for x in os.environ.get("F47_W", "1440,768,390").split(",")]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h in sizes:
            kw = {}
            if mode == "forced":
                kw["forced_colors"] = "active"
            if mode in ("dark", "oled"):
                kw["color_scheme"] = "dark"
            c = browser.new_context(viewport={"width": w, "height": h},
                                    has_touch=w <= 900, is_mobile=w < 500,
                                    service_workers="block", **kw)
            c.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            c.add_init_script(base.CLS_INIT)
            if mode in ("dark", "oled"):
                theme = "oled" if mode == "oled" else "dark"
                c.add_init_script(
                    f"localStorage.setItem('sangam-theme',{json.dumps(theme)});"
                    f"localStorage.setItem('sangam-appearance-theme',{json.dumps(theme)});")
            p = c.new_page(); p.set_default_timeout(9000)
            login(p, furl, "fix47scr")
            if mode in ("dark", "oled"):
                # apply through the app's own toggle/settings if storage key differs
                p.evaluate("""(t)=>{try{localStorage.setItem('sangam-theme',t);}catch(e){}
                  document.documentElement.setAttribute('data-theme',t);}""",
                           "oled" if mode == "oled" else "dark")
                p.wait_for_timeout(700)
            if mode == "rtl":
                p.evaluate("()=>document.documentElement.setAttribute('dir','rtl')")
                p.wait_for_timeout(400)
            print("MODE", mode, w, p.evaluate(
                "()=>[document.documentElement.getAttribute('data-theme'),"
                "document.documentElement.getAttribute('dir'),"
                "matchMedia('(forced-colors: active)').matches]"), flush=True)
            show(f"home@{w}", p.evaluate(AUDIT))
            for tool in tools:
                try:
                    if not open_tool(p, tool):
                        continue
                    # settle lazy sections (Calendar everyday tools)
                    p.evaluate("""()=>{const r=document.querySelector('#toolViewBody');
                      let n=r; while(n){n.scrollTop=n.scrollHeight;n=n.parentElement;}
                      scrollTo(0,document.body.scrollHeight);} """)
                    p.wait_for_timeout(900)
                    p.evaluate("()=>scrollTo(0,0)")
                    if mode == "rtl":
                        p.evaluate("()=>document.documentElement.setAttribute('dir','rtl')")
                        p.wait_for_timeout(250)
                    if mode == "spacing":
                        p.evaluate(SPACING); p.wait_for_timeout(350)
                    show(f"{tool}@{w}", p.evaluate(AUDIT))
                    if mode == "spacing":
                        p.evaluate("()=>document.getElementById('f47-spacing')?.remove()")
                    if mode == "focus":
                        # open first expandable/dialog trigger, Esc, check focus restore
                        trig = p.evaluate("""()=>{
                          const els=[...document.querySelectorAll(
                            '#toolViewBody button[aria-haspopup],#toolViewBody button[aria-expanded="false"]')]
                            .filter(e=>e.checkVisibility());
                          if(!els.length)return null;
                          const e=els[0]; e.focus();
                          return (e.getAttribute('aria-label')||e.innerText||'').trim().slice(0,36);}""")
                        if trig:
                            p.keyboard.press("Enter"); p.wait_for_timeout(800)
                            opened = p.evaluate("""()=>!!document.querySelector(
                              '[role=dialog],[role=menu],[aria-expanded="true"]')""")
                            p.keyboard.press("Escape"); p.wait_for_timeout(600)
                            after = p.evaluate("""()=>{const e=document.activeElement;
                              return e?((e.getAttribute&&e.getAttribute('aria-label'))||e.innerText||e.tagName||'')
                                .toString().trim().slice(0,36):'none';}""")
                            print(f"\n== focus:{tool}@{w} trigger={trig!r} opened={opened} "
                                  f"afterEsc={after!r} restored={after==trig}", flush=True)
                except Exception as e:
                    print("err", tool, w, str(e)[:130], flush=True)
            c.close()
        browser.close()

if __name__ == "__main__":
    harness.run = run
    harness.main()
